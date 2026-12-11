"""파일 1개 변환 + 검증 + (선택) 원본 아카이브.

HWPX는 먼저 임시 이름(~h2x_*.hwpx)으로 저장하고, 검증을 통과한 뒤에만 정식 이름으로 바꾼다.
그래서 중간에 멈춰도 '만들다 만 HWPX'가 정식 이름으로 남아 다음 실행에서 건너뛰어지는 일이 없다.
"""
from __future__ import annotations

import os
import shutil
import zipfile
from dataclasses import dataclass, replace
from pathlib import Path

from .hwp_com import HwpError, HwpSession
from .precheck import inspect

TEMP_PREFIX = "~h2x_"
MIN_TEXT_FOR_ARCHIVE = 1  # 본문 글자가 이보다 적으면(그림만 있는 문서 등) 검증이 약하므로 원본을 옮기지 않음


@dataclass(frozen=True)
class Result:
    source: str
    status: str  # converted | archived | skipped_exists | blocked | failed | verify_failed | needs_review
    pages_src: int | None = None
    pages_dst: int | None = None
    text_match: bool | None = None
    archive_path: str = ""
    error: str = ""


def open_format(source: Path) -> str:
    """확장자가 .hwp여도 실제 내용으로 한글 열기 형식을 고른다.

    실측: 이름만 .hwp인 HWPX(ZIP)·한글 XML(HWPML)과 HWP 3.x 파일은 'HWP'로 열면 실패한다.
    HWP 3.x는 빈 형식("")으로 열어야 한글이 스스로 판별한다.
    """
    try:
        with open(source, "rb") as f:
            head = f.read(64)
    except OSError:
        return "HWP"
    if head.startswith(b"PK"):
        return "HWPX"
    if head.startswith(b"HWP Document File"):
        return ""
    if head.lstrip(b"\xef\xbb\xbf \t\r\n").startswith(b"<"):
        return "HWPML2X"
    return "HWP"


def temp_target(source: Path) -> Path:
    return source.with_name(f"{TEMP_PREFIX}{source.stem}.hwpx")


def _is_valid_hwpx_zip(path: Path) -> bool:
    try:
        with zipfile.ZipFile(path) as zf:
            names = zf.namelist()
            structure_ok = bool(names) and names[0] == "mimetype" and any(
                n.startswith("Contents/section") for n in names
            )
            return structure_ok and zf.testzip() is None
    except (zipfile.BadZipFile, OSError, ValueError):
        return False


def remove_quietly(path: Path) -> None:
    try:
        if path.exists():
            path.unlink()
    except OSError:
        pass


def _discard(session: HwpSession, temp: Path) -> None:
    """실패 시 이번에 만든 임시 HWPX를 지운다. 원본은 건드리지 않음."""
    session.clear()
    remove_quietly(temp)


def archive_target(source: Path, archive_root: Path) -> Path:
    """원래 폴더 구조를 유지한 보관 경로.

    G:/내 드라이브/a/b.hwp      -> 아카이브/G/내 드라이브/a/b.hwp
    //server/share/a/b.hwp     -> 아카이브/UNC/server/share/a/b.hwp
    """
    resolved = source.resolve()
    drive = resolved.drive
    if drive.startswith("\\\\"):
        head = Path("UNC", *[p for p in drive.split("\\") if p])
    else:
        head = Path(drive.rstrip(":") or "root")
    return archive_root / head / Path(*resolved.parts[1:])


def _unique(dest: Path) -> Path:
    """이미 보관된 같은 이름 파일이 있으면 덮어쓰지 않고 '이름 (2).hwp' 식으로 피한다."""
    candidate, n = dest, 2
    while candidate.exists():
        candidate = dest.with_name(f"{dest.stem} ({n}){dest.suffix}")
        n += 1
    return candidate


def _archive(source: Path, archive_root: Path) -> Path:
    dest = archive_target(source, archive_root)
    if os.path.normcase(str(dest)) == os.path.normcase(str(source.resolve())):
        raise OSError("보관 경로가 원본 경로와 같음")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest = _unique(dest)
    shutil.move(str(source), str(dest))
    return dest


def convert_one(session: HwpSession, source: Path, archive_root: Path | None) -> Result:
    target = source.with_suffix(".hwpx")
    temp = temp_target(source)
    base = Result(source=str(source), status="failed")
    if target.exists():
        return replace(base, status="skipped_exists", error="같은 이름의 .hwpx가 이미 있음")
    check = inspect(source)
    if check.blocked:
        return replace(base, status="blocked", error=check.reason)
    remove_quietly(temp)  # 지난 실행에서 남은 임시 파일
    try:
        session.open(source, open_format(source))
        before = session.snapshot()
        session.save_hwpx(temp)
        session.open(temp, "HWPX")
        after = session.snapshot()
    except Exception as e:  # HwpError, COM 예외 등
        _discard(session, temp)
        message = str(e) if isinstance(e, HwpError) else f"{type(e).__name__}: {e}"
        return replace(base, error=message)
    session.clear()

    checked = replace(base, pages_src=before.pages, pages_dst=after.pages, text_match=before.text == after.text)
    if not (checked.text_match and before.pages == after.pages and _is_valid_hwpx_zip(temp)):
        _discard(session, temp)
        return replace(checked, status="verify_failed", error="쪽수/본문 불일치 또는 HWPX 구조 이상 (원본 유지)")
    try:
        os.rename(temp, target)  # 정식 이름이 그 사이 생겼으면 실패(덮어쓰지 않음)
    except OSError as e:
        remove_quietly(temp)
        return replace(checked, error=f"HWPX 이름 바꾸기 실패: {e}")

    if archive_root is None:
        return replace(checked, status="converted")
    if len(before.text) < MIN_TEXT_FOR_ARCHIVE:
        return replace(checked, status="converted", error="본문 글자가 없어(그림 위주) 원본은 그대로 둠(직접 확인 권장)")
    try:
        dest = _archive(source, archive_root)
    except OSError as e:
        return replace(checked, status="converted", error=f"아카이브 이동 실패: {e}")
    return replace(checked, status="archived", archive_path=str(dest))
