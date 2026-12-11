"""서명된 공식 Python 바이너리로 포터블 배포 폴더를 조립한다.

  python build/portable_build.py
결과: dist/HwpxConverter/  (HwpxConverter.exe = 이름만 바꾼 pythonw.exe)
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "dist" / "HwpxConverter"
PY = Path(sys.base_prefix)
SITE = PY / "Lib" / "site-packages"

LIB_SKIP = {"test", "idlelib", "ensurepip", "site-packages", "turtledemo", "pydoc_data",
            "__pycache__", "venv", "lib2to3", "tests"}
PYWIN32_ITEMS = ["win32", "win32com", "pywin32_system32", "pythoncom.py",
                 "olefile"]  # olefile: 사전 진단(HWP FileHeader 읽기), BSD 라이선스
PYWIN32_SKIP = {"test", "Demos", "demos", "include", "libs", "scripts", "__pycache__"}
PTH = "\n".join(["Lib", "DLLs", "Lib/site-packages", "Lib/site-packages/win32",
                 "Lib/site-packages/win32/lib", "app", "import site", ""])


def _ignore(skip: set[str]):
    return lambda d, names: [n for n in names if n in skip]


def build() -> None:
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    shutil.copy2(PY / "pythonw.exe", OUT / "HwpxConverter.exe")
    shutil.copy2(PY / "python.exe", OUT / "HwpxConverterCLI.exe")
    for dll in ("python314.dll", "python3.dll", "vcruntime140.dll", "vcruntime140_1.dll"):
        shutil.copy2(PY / dll, OUT / dll)
    for name in ("HwpxConverter._pth", "HwpxConverterCLI._pth"):
        (OUT / name).write_text(PTH, encoding="utf-8")
    shutil.copytree(PY / "DLLs", OUT / "DLLs", ignore=_ignore({"__pycache__"}))
    shutil.copytree(PY / "Lib", OUT / "Lib", ignore=_ignore(LIB_SKIP))
    site_out = OUT / "Lib" / "site-packages"
    site_out.mkdir()
    for item in PYWIN32_ITEMS:
        src = SITE / item
        if src.is_dir():
            shutil.copytree(src, site_out / item, ignore=_ignore(PYWIN32_SKIP))
        else:
            shutil.copy2(src, site_out / item)
    app = OUT / "app"
    shutil.copytree(ROOT / "hwp2hwpx", app / "hwp2hwpx", ignore=_ignore({"__pycache__"}))
    shutil.copytree(ROOT / "resources", app / "resources")
    for f in ("gui.py", "main.py"):
        shutil.copy2(ROOT / f, app / f)
    for f in ("hwpx_launch.py", "sitecustomize.py"):
        shutil.copy2(ROOT / "app_entry" / f, app / f)
    shutil.copy2(ROOT / "README.txt", OUT / "README.txt")
    print(f"built: {OUT}")


if __name__ == "__main__":
    build()
