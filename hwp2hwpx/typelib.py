"""한글 자동화 형식 라이브러리(HwpObject.tlb) 등록 확인·복구.

일부 PC는 이 등록이 빠졌거나 지워진 경로를 가리켜, 한글 기능 이름 조회가
'라이브러리가 등록되지 않았습니다(-2147319779)'로 실패한다(실측).
Windows의 RegisterTypeLibForUser로 관리자 권한 없이 사용자 영역(HKCU)에 다시 등록한다.
"""
from __future__ import annotations

import ctypes
import winreg
from pathlib import Path

TYPELIB_GUID = "{7D2B6F3C-1D95-4E0C-BF5A-5EE564186FBC}"  # HwpObjectLib 1.0
TYPELIB_VERSION = "1.0"
TLB_NAME = "HwpObject.tlb"
_REGKIND_NONE = 2


def registered_path() -> str | None:
    """32비트용(win32) 등록 경로. 등록이 없거나 파일이 없으면 None."""
    sub = rf"TypeLib\{TYPELIB_GUID}\{TYPELIB_VERSION}\0\win32"
    try:
        value = winreg.QueryValue(winreg.HKEY_CLASSES_ROOT, sub)
    except OSError:
        return None
    return value if value and Path(value).exists() else None


def _register_for_user(tlb: Path) -> None:
    oleaut32 = ctypes.oledll.oleaut32  # 실패 HRESULT는 OSError로 올라온다
    ptlib = ctypes.c_void_p()
    oleaut32.LoadTypeLibEx(ctypes.c_wchar_p(str(tlb)), _REGKIND_NONE, ctypes.byref(ptlib))
    try:
        oleaut32.RegisterTypeLibForUser(ptlib, ctypes.c_wchar_p(str(tlb)), ctypes.c_wchar_p(str(tlb.parent)))
    finally:
        release = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(
            ctypes.cast(ptlib, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0][2]
        )
        release(ptlib)


def _pick_tlb(hwp_exe: str) -> Path | None:
    """한글 설치 폴더의 파일(그 PC 버전에 정확히 맞음) → 없으면 프로그램 동봉 파일."""
    from .security import resource_dir

    candidates = [Path(hwp_exe).parent / TLB_NAME] if hwp_exe else []
    candidates.append(resource_dir() / TLB_NAME)
    return next((c for c in candidates if c.exists()), None)


def ensure_typelib(hwp_exe: str) -> str:
    """등록 상태를 확인하고 필요하면 복구한다. 결과 설명(진단 기록용)을 돌려준다."""
    current = registered_path()
    if current:
        return f"정상({current})"
    tlb = _pick_tlb(hwp_exe)
    if tlb is None:
        return f"등록 없음, 복구 불가({TLB_NAME}을 찾지 못함)"
    try:
        _register_for_user(tlb)
    except OSError as e:
        return f"등록 없음, 사용자 영역 등록 실패({e})"
    return f"사용자 영역에 다시 등록함({registered_path() or tlb})"
