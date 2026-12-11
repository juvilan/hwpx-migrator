"""한글 설치 진단: COM 등록, 실행 파일 위치·비트, 보안 모듈 DLL 비트 확인."""
from __future__ import annotations

import struct
import winreg
from dataclasses import dataclass
from pathlib import Path

PROGID = "HWPFrame.HwpObject"
_MACHINE = {0x14C: "32bit", 0x8664: "64bit", 0xAA64: "ARM64"}


@dataclass(frozen=True)
class HwpInstall:
    registered: bool
    exe_path: str = ""
    exe_bits: str = ""


def pe_bits(path: Path) -> str:
    """실행 파일/DLL이 32비트인지 64비트인지(PE 헤더)."""
    try:
        with open(path, "rb") as f:
            head = f.read(4096)
        offset = struct.unpack_from("<I", head, 0x3C)[0]
        machine = struct.unpack_from("<H", head, offset + 4)[0]
        return _MACHINE.get(machine, hex(machine))
    except (OSError, struct.error):
        return ""


def file_version(path: str) -> str:
    """실행 파일 버전(예: 13.0.0.1234 → 한글 2024). 확인 못 하면 빈 문자열."""
    try:
        import win32api

        info = win32api.GetFileVersionInfo(path, "\\")
        ms, ls = info["FileVersionMS"], info["FileVersionLS"]
        return f"{ms >> 16}.{ms & 0xFFFF}.{ls >> 16}.{ls & 0xFFFF}"
    except Exception:
        return ""


def _clsid() -> str | None:
    try:
        return winreg.QueryValue(winreg.HKEY_CLASSES_ROOT, PROGID + "\\CLSID")
    except OSError:
        return None


def _server_path(clsid: str) -> str:
    sub = "SOFTWARE\\Classes\\CLSID\\" + clsid + "\\LocalServer32"
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
            try:
                with winreg.OpenKey(hive, sub, 0, winreg.KEY_READ | view) as key:
                    value = winreg.QueryValueEx(key, "")[0]
            except OSError:
                continue
            exe = value.split('"')[1] if value.startswith('"') else value.split(" -")[0]
            return exe.strip()
    return ""


def write_report(error: BaseException | None = None) -> Path:
    """문제 해결용 진단 기록을 문서 폴더에 남긴다(개인 문서 내용은 기록하지 않음)."""
    import platform
    import traceback
    from datetime import datetime

    from .security import bundled_dll, registered_path
    from .typelib import registered_path as typelib_path

    install = find_hwp()
    reg = registered_path() or ""
    lines = [
        f"시각: {datetime.now():%Y-%m-%d %H:%M:%S}",
        f"Windows: {platform.platform()}",
        f"한글 COM 등록: {install.registered}",
        f"한글 실행 파일: {install.exe_path} ({install.exe_bits}, 버전 {file_version(install.exe_path)})",
        f"등록된 보안 모듈: {reg} ({pe_bits(Path(reg)) if reg else '-'})",
        f"형식 라이브러리(HwpObject.tlb) 등록: {typelib_path() or '없음'}",
        f"맞는 동봉 보안 모듈: {bundled_dll(install.exe_bits) or '없음'}",
    ]
    if error is not None:
        lines += ["", "오류:", "".join(traceback.format_exception(error))]
    out = Path.home() / "Documents" / "HWPX변환_진단.txt"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines), encoding="utf-8-sig")
    return out


def find_hwp() -> HwpInstall:
    clsid = _clsid()
    if not clsid:
        return HwpInstall(registered=False)
    exe = _server_path(clsid)
    return HwpInstall(registered=True, exe_path=exe, exe_bits=pe_bits(Path(exe)) if exe else "")
