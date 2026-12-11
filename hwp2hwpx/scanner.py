"""HWP 파일 탐색: 시스템/프로그램 폴더를 제외하고 .hwp 파일 목록을 만든다."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Iterator

# 폴더 이름(대소문자 무시)이 이 중 하나면 하위 전체를 건너뛴다.
EXCLUDED_DIR_NAMES = frozenset(
    name.lower()
    for name in (
        "Windows",
        "Program Files",
        "Program Files (x86)",
        "ProgramData",
        "AppData",
        "$Recycle.Bin",
        "System Volume Information",
        "HNC",
        ".git",
        "node_modules",
    )
)


def _is_lock_file(name: str) -> bool:
    return name.startswith("~$") or name.startswith(".~")


def iter_hwp_files(roots: list[Path], extra_excludes: list[Path] | None = None) -> Iterator[Path]:
    """roots 아래의 .hwp 파일을 하나씩 돌려준다. extra_excludes 경로(예: 아카이브)는 건너뛴다."""
    excluded_paths = {os.path.normcase(str(p.resolve())) for p in (extra_excludes or [])}
    seen: set[str] = set()  # 겹치는 폴더(예: C:\ 와 C:\자료)를 함께 골라도 한 번만
    for root in roots:
        for dirpath, dirnames, filenames in os.walk(root, onerror=lambda e: None):
            dirnames[:] = [
                d
                for d in dirnames
                if d.lower() not in EXCLUDED_DIR_NAMES
                and os.path.normcase(os.path.join(dirpath, d)) not in excluded_paths
            ]
            for name in filenames:
                if name.lower().endswith(".hwp") and not _is_lock_file(name):
                    path = Path(dirpath) / name
                    key = os.path.normcase(os.path.abspath(path))
                    if key not in seen:
                        seen.add(key)
                        yield path
