"""한글 자동화 보안 모듈(FilePathCheckerModule) 등록. 관리자 권한 없이 HKCU에만 기록한다.

보안 모듈 DLL은 한글(Hwp.exe)과 비트가 같아야 로드된다.
  resources/FilePathCheckerModule.dll      → 32비트 한글용
  resources/x64/FilePathCheckerModule.dll  → 64비트 한글용(있을 때만)
"""
from __future__ import annotations

import sys
import winreg
from pathlib import Path

from .diagnose import pe_bits

KEY_PATH = r"Software\HNC\HwpAutomation\Modules"
VALUE_NAME = "FilePathCheckerModule"
DLL_NAME = "FilePathCheckerModule.dll"


def resource_dir() -> Path:
    """빌드본(PyInstaller)과 소스·포터블 실행 모두에서 resources 폴더 위치."""
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return Path(base) / "resources"
    return Path(__file__).resolve().parent.parent / "resources"


def bundled_dll(hwp_bits: str) -> Path | None:
    """한글 비트에 맞는 동봉 DLL. 없으면 None."""
    for candidate in (resource_dir() / DLL_NAME, resource_dir() / "x64" / DLL_NAME):
        if candidate.exists() and pe_bits(candidate) == hwp_bits:
            return candidate
    return None


def registered_path() -> str | None:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY_PATH) as key:
            value, _ = winreg.QueryValueEx(key, VALUE_NAME)
    except FileNotFoundError:
        return None
    return value if value and Path(value).exists() else None


def ensure_registered(hwp_bits: str = "32bit") -> str | None:
    """한글 비트에 맞는 DLL이 등록돼 있게 한다. 등록된(쓸 수 있는) 경로 또는 None.

    이 프로그램에 들어 있는 DLL을 항상 우선 등록한다. 예전 버전 폴더를 가리키는 등록이
    남아 있으면(폴더를 지웠거나 옮긴 경우) 모듈이 동작하지 않기 때문이다.
    """
    dll = bundled_dll(hwp_bits)
    if dll is None:
        return registered_path()  # 맞는 동봉 DLL이 없으면 기존 등록을 그대로 쓴다
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, KEY_PATH) as key:
        winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, str(dll))
    return str(dll)


def failure_reason(hwp_bits: str) -> str:
    """보안 모듈이 동작하지 않을 때 사용자에게 보여 줄 원인 설명."""
    if not (resource_dir() / DLL_NAME).exists():
        return ("프로그램 폴더의 보안 모듈 파일(app\\resources\\FilePathCheckerModule.dll)이 없습니다. "
                "백신이 격리했을 수 있습니다. 백신 검역소에서 복원하거나 전산 담당자에게 예외 등록을 요청하세요.")
    if bundled_dll(hwp_bits) is None:
        return (f"이 PC의 한글은 {hwp_bits or '비트 확인 불가'}인데, 동봉 보안 모듈은 32비트용입니다. "
                "64비트 한글용 모듈이 필요합니다(제작자에게 문의).")
    return ("보안 모듈 파일은 있지만 한글이 불러오지 못했습니다. "
            "학교 보안 프로그램이 서명 없는 DLL을 막았을 수 있습니다. 전산 담당자에게 이 폴더의 예외 등록을 요청하세요.")
