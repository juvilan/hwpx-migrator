"""한글(HWPFrame.HwpObject) COM 래퍼: 열기, HWPX 저장, 쪽수·본문 텍스트 읽기.

일부 PC에서는 같은 한글 버전인데도 COM '이름 조회(GetIDsOfNames)'가 일부 기능에서 실패한다
(실측: SetMessageBoxMode → AttributeError). 그래서 모든 호출은 이름 조회가 실패하면
한글의 형식 정보(TypeInfo)에서 기능 번호(DISPID)를 찾아 직접 호출한다.
"""
from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pythoncom
import win32com.client

PROGID = "HWPFrame.HwpObject"
SECURITY_MODULE = "FilePathCheckerModule"
OPEN_OPTIONS = "forceopen:true;versionwarning:false;suspendpassword:true"
# 숨은 확인 창 때문에 멈추지 않도록 자동 응답: 확인(OK)·아니요(No)
# 0x1=MB_OK→확인, 0x10=OKCANCEL→확인, 0x2000=YESNOCANCEL→아니요, 0x20000=YESNO→아니요
# ※ '예'로 답하면 매크로 문서에서 "스크립트 매크로 보안 설정" 창이 열려 멈춘다(실측).
MESSAGEBOX_AUTO_ANSWER = 0x1 | 0x10 | 0x2000 | 0x20000
# 보안 모듈을 못 쓰는 PC에서는 한글이 파일마다 "접근을 허용할까요?"(예/아니요)를 묻는다.
# 이때 '아니요'로 답하면 모든 파일이 열기 실패가 되므로 YESNO만 '예'(0x10000)로 답한다.
# 매크로 문서는 보안 설정 창이 열리지만, 감시 기능이 그 파일만 '확인 필요'로 넘긴다.
MESSAGEBOX_AUTO_ANSWER_NO_MODULE = 0x1 | 0x10 | 0x2000 | 0x10000
# 형식 정보 조회까지 실패하는 PC용 기능 번호(DISPID). 한글 2024(13.0.0.4049)에서 추출한 고정값.
KNOWN_DISPIDS = {
    "PageCount": 6, "Open": 10000, "SaveAs": 10002, "GetTextFile": 10023, "Clear": 10035,
    "RegisterModule": 10036, "XHwpWindows": 20003, "Version": 20101, "Quit": 30000,
    "SetMessageBoxMode": 30099,
}
MESSAGEBOX_METHOD = "SetMessageBoxMode"
REGISTER_METHOD = "RegisterModule"
_WS = re.compile(r"\s+")
_NO_WINDOW = 0x08000000  # CREATE_NO_WINDOW: 창 모드 실행 시 콘솔 창 깜빡임 방지


def _hwp_pids() -> set[int]:
    out = subprocess.run(
        ["tasklist", "/FI", "IMAGENAME eq Hwp.exe", "/FO", "CSV", "/NH"],
        capture_output=True, text=True, encoding="mbcs", errors="ignore", creationflags=_NO_WINDOW,
    ).stdout
    return {
        int(line.split(",")[1].strip('"'))
        for line in out.splitlines()
        if line.lower().startswith('"hwp.exe"')
    }


def _is_automation(pid: int) -> bool | None:
    """COM이 띄운 한글(-Embedding)인지. 확인할 수 없으면 None."""
    try:
        wmi = win32com.client.GetObject("winmgmts:")
        for proc in wmi.ExecQuery(f"SELECT CommandLine FROM Win32_Process WHERE ProcessId = {int(pid)}"):
            return "-embedding" in (proc.CommandLine or "").lower()
    except Exception:
        return None
    return False


def _own_pids(new: set[int]) -> frozenset[int]:
    """새로 생긴 Hwp 중 이 프로그램이 띄운 것만. 그사이 사용자가 연 한글은 제외한다."""
    checked = {pid: _is_automation(pid) for pid in new}
    if any(v is None for v in checked.values()):
        return frozenset(new) if len(new) == 1 else frozenset()
    return frozenset(pid for pid, ok in checked.items() if ok)


class HwpError(RuntimeError):
    """한글 작업 실패."""


class HwpUnavailableError(HwpError):
    """한글 자동화 구성요소(COM)를 띄울 수 없음."""


@dataclass(frozen=True)
class DocSnapshot:
    pages: int
    text: str  # 공백을 모두 제거한 본문 텍스트(비교용)


class HwpSession:
    """한글 프로세스 하나를 띄워 여러 파일을 처리한다. with 문으로 사용."""

    def __init__(self, visible: bool = False) -> None:
        self._visible = visible
        self.hwp = None
        self.pids: frozenset[int] = frozenset()  # 이 세션이 띄운 Hwp.exe (질문 창 감지·강제 종료용)
        self.security_ok = False  # 파일 접근 자동 허용 모듈 사용 여부
        self.auto_answer_ok = False  # 질문 창 자동 응답 사용 여부
        self._dispids: dict[str, int] = {}

    def __enter__(self) -> "HwpSession":
        before = _hwp_pids()
        try:
            self.hwp = win32com.client.Dispatch(PROGID)
        except Exception as e:
            raise HwpUnavailableError(
                "한글 자동화 구성요소를 실행할 수 없습니다.\n"
                "· 한글을 한 번 직접 실행했다가 닫은 뒤 다시 시도하세요.\n"
                "· 그래도 안 되면 [설정 → 앱]에서 한컴오피스를 '수정/복구'하세요.\n"
                f"(상세: {e})"
            ) from e
        self.pids = _own_pids(_hwp_pids() - before)
        self.security_ok = bool(self._optional(REGISTER_METHOD, "FilePathCheckDLL", SECURITY_MODULE))
        answer = MESSAGEBOX_AUTO_ANSWER if self.security_ok else MESSAGEBOX_AUTO_ANSWER_NO_MODULE
        self.auto_answer_ok = self._optional(MESSAGEBOX_METHOD, answer) is not None
        self._set_visible(self._visible)
        return self

    # ---------- 이름 조회 실패에도 견디는 COM 호출 ----------
    def _dispid(self, name: str) -> int:
        if name not in self._dispids:
            try:
                self._dispids[name] = self._dispid_from_typeinfo(name)
            except Exception:  # '라이브러리가 등록되지 않았습니다' 등
                if name not in KNOWN_DISPIDS:
                    raise
                self._dispids[name] = KNOWN_DISPIDS[name]
        return self._dispids[name]

    def _dispid_from_typeinfo(self, name: str) -> int:
        info = self.hwp._oleobj_.GetTypeInfo()
        attr = info.GetTypeAttr()
        memids = [info.GetFuncDesc(i).memid for i in range(attr.cFuncs)]
        memids += [info.GetVarDesc(i).memid for i in range(attr.cVars)]  # 속성으로만 노출된 경우
        for memid in memids:
            if info.GetNames(memid)[0] == name:
                return memid
        raise AttributeError(f"한글 기능을 찾을 수 없음: {name}")

    def call(self, name: str, *args):
        try:
            method = getattr(self.hwp, name)
        except AttributeError:
            return self.hwp._oleobj_.Invoke(self._dispid(name), 0, pythoncom.DISPATCH_METHOD, True, *args)
        return method(*args)

    def get(self, name: str):
        try:
            return getattr(self.hwp, name)
        except AttributeError:
            return self.hwp._oleobj_.Invoke(self._dispid(name), 0, pythoncom.DISPATCH_PROPERTYGET, True)

    def _optional(self, name: str, *args):
        """없어도 되는 기능 호출. 실패하면 None."""
        try:
            result = self.call(name, *args)
        except Exception:
            return None
        return True if result is None else result

    def _set_visible(self, visible: bool) -> None:
        try:
            windows = win32com.client.Dispatch(self.get("XHwpWindows"))
            windows.Item(0).Visible = visible
        except Exception:
            pass

    # ---------- 세션 관리 ----------
    def kill(self) -> None:
        """이 세션이 띄운 한글만 강제 종료(사용자가 쓰던 한글 창은 건드리지 않음)."""
        for pid in self.pids:
            subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True, creationflags=_NO_WINDOW)

    def alive(self) -> bool:
        try:
            self.get("Version")
            return True
        except Exception:
            return False

    def clear(self) -> None:
        try:
            self.call("Clear", 1)
        except Exception:
            pass

    def __exit__(self, *exc) -> None:
        if self.hwp is not None:
            self.clear()
            try:
                self.call("Quit")
            except Exception:  # 종료 실패는 무시(이미 죽은 프로세스 등)
                pass
            self.hwp = None

    # ---------- 문서 작업 ----------
    def open(self, path: Path, fmt: str) -> None:
        self.clear()
        if not self.call("Open", str(path), fmt, OPEN_OPTIONS):
            raise HwpError(f"열기 실패(암호/손상 가능): {path}")

    def snapshot(self) -> DocSnapshot:
        text = self.call("GetTextFile", "TEXT", "") or ""
        return DocSnapshot(pages=int(self.get("PageCount")), text=_WS.sub("", text))

    def save_hwpx(self, out_path: Path) -> None:
        if not self.call("SaveAs", str(out_path), "HWPX", ""):
            raise HwpError(f"HWPX 저장 실패: {out_path}")
        if not out_path.exists() or out_path.stat().st_size == 0:
            raise HwpError(f"HWPX 파일이 만들어지지 않음: {out_path}")
