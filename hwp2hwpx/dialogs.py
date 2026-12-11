"""한글 질문 창 감지: 변환 중 한글이 질문 창을 띄우면 그 파일은 건너뛰고 '확인 필요'로 모은다."""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt

user32 = ctypes.windll.user32
GW_OWNER = 4
_ENUM = ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)


def _text(hwnd: int) -> str:
    n = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value.strip()


def _child_texts(hwnd: int) -> list[str]:
    texts: list[str] = []

    def child(h, _):
        label = _text(h)
        if label and user32.IsWindowVisible(h):
            texts.append(label)
        return True

    user32.EnumChildWindows(hwnd, _ENUM(child), 0)
    return texts


def find_dialogs(pids: frozenset[int]) -> list[int]:
    """해당 한글 프로세스가 띄운, 화면에 보이는 대화상자(소유 창이 있는 최상위 창).

    창 종류(클래스)로 거르지 않는다: 한글 2024의 질문 창은 WPF 창(HwndWrapper[Hwp.exe;…])이라
    표준 대화상자(#32770)도 아니고 Win32 버튼도 없다(실측). 잠깐 뜨는 진행 창은 runner의
    DIALOG_GRACE(3초)로 걸러지며, 잘못 걸려도 그 파일만 '확인 필요'로 빠지고 원본은 안전하다.
    """
    found: list[int] = []

    def top(h, _):
        pid = wt.DWORD()
        user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
        if pid.value in pids and user32.IsWindowVisible(h) and user32.GetWindow(h, GW_OWNER):
            found.append(h)
        return True

    if pids:
        user32.EnumWindows(_ENUM(top), 0)
    return found


def describe(hwnd: int) -> str:
    """기록용 설명: 창 제목과 (읽을 수 있으면) 문구."""
    parts = [_text(hwnd)] + _child_texts(hwnd)
    summary = " / ".join(p.replace("\n", " ") for p in parts if p)
    return summary[:200] or "(내용을 읽을 수 없는 창)"
