"""'내 PC 전체' 선택 시 사용할 로컬 고정 디스크 목록."""
from __future__ import annotations

import ctypes
import string
from pathlib import Path

DRIVE_FIXED = 3


def fixed_drives() -> list[Path]:
    """네트워크·USB·CD를 제외한 로컬 하드디스크(C:, D: 등)만 돌려준다."""
    mask = ctypes.windll.kernel32.GetLogicalDrives()
    drives = []
    for i, letter in enumerate(string.ascii_uppercase):
        if mask & (1 << i):
            root = f"{letter}:\\"
            if ctypes.windll.kernel32.GetDriveTypeW(root) == DRIVE_FIXED:
                drives.append(Path(root))
    return drives
