"""한글 없이 돌릴 수 있는 순수 로직 테스트."""
from __future__ import annotations

import csv
import os
import zipfile
from pathlib import Path

from hwp2hwpx.convert import _archive, _is_valid_hwpx_zip, _unique, archive_target, open_format, temp_target
from hwp2hwpx.runner import done_sources
from hwp2hwpx.scanner import iter_hwp_files


def test_archive_target_keeps_drive_and_folders():
    dest = archive_target(Path(r"G:\내 드라이브\a\b.hwp"), Path(r"C:\보관"))
    assert dest == Path(r"C:\보관\G\내 드라이브\a\b.hwp")


def test_archive_target_unc_goes_under_unc_folder():
    dest = archive_target(Path(r"\\nas\share\a\b.hwp"), Path(r"C:\보관"))
    assert dest == Path(r"C:\보관\UNC\nas\share\a\b.hwp")


def test_unique_avoids_existing(tmp_path: Path):
    first = tmp_path / "x.hwp"
    first.write_text("old")
    (tmp_path / "x (2).hwp").write_text("old2")
    assert _unique(first) == tmp_path / "x (3).hwp"


def test_archive_never_overwrites(tmp_path: Path):
    src = tmp_path / "src" / "b.hwp"
    src.parent.mkdir()
    src.write_text("NEW")
    root = tmp_path / "arch"
    existing = archive_target(src, root)
    existing.parent.mkdir(parents=True)
    existing.write_text("OLD")
    moved = _archive(src, root)
    assert existing.read_text() == "OLD"
    assert moved.read_text() == "NEW" and moved.name == "b (2).hwp"
    assert not src.exists()


def test_temp_target_name():
    assert temp_target(Path(r"C:\a\시험.hwp")) == Path(r"C:\a\~h2x_시험.hwpx")


def _make_zip(path: Path, names: list[str]) -> None:
    with zipfile.ZipFile(path, "w") as zf:
        for n in names:
            zf.writestr(n, "x")


def test_valid_hwpx_zip(tmp_path: Path):
    good, bad = tmp_path / "g.hwpx", tmp_path / "b.hwpx"
    _make_zip(good, ["mimetype", "Contents/section0.xml"])
    _make_zip(bad, ["Contents/section0.xml", "mimetype"])
    assert _is_valid_hwpx_zip(good)
    assert not _is_valid_hwpx_zip(bad)
    assert not _is_valid_hwpx_zip(tmp_path / "없음.hwpx")  # OSError도 False로


def test_scanner_dedupes_overlapping_roots_and_excludes(tmp_path: Path):
    (tmp_path / "a").mkdir()
    (tmp_path / "보관").mkdir()
    (tmp_path / "a" / "x.hwp").write_text("")
    (tmp_path / "a" / "~$x.hwp").write_text("")
    (tmp_path / "보관" / "y.hwp").write_text("")
    found = list(iter_hwp_files([tmp_path, tmp_path / "a"], [tmp_path / "보관"]))
    assert [p.name for p in found] == ["x.hwp"]


def test_done_sources_case_insensitive(tmp_path: Path):
    log = tmp_path / "log.csv"
    with open(log, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["source", "status"])
        w.writeheader()
        w.writerow({"source": r"C:\A\B.hwp", "status": "archived"})
        w.writerow({"source": r"C:\A\F.hwp", "status": "failed"})
    done = done_sources(log)
    assert os.path.normcase(r"c:\a\b.HWP") in done
    assert os.path.normcase(r"C:\A\F.hwp") not in done


def test_open_format_detects_real_file_type(tmp_path: Path):
    """확장자는 .hwp여도 실제 내용(앞부분)으로 형식을 고른다."""
    cases = {
        "ole.hwp": (bytes.fromhex("D0CF11E0A1B11AE1") + b"\0" * 24, "HWP"),
        "hwpx.hwp": (b"PK\x03\x04mimetype", "HWPX"),
        "xml.hwp": (b'\xef\xbb\xbf<?xml version="1.0"?>\n<HWPML Version="2.1">', "HWPML2X"),
        "v3.hwp": (b"HWP Document File V3.00 \x1a\x01\x02", ""),
        "unknown.hwp": (b"garbage", "HWP"),
        "empty.hwp": (b"", "HWP"),
    }
    for name, (data, expected) in cases.items():
        p = tmp_path / name
        p.write_bytes(data)
        assert open_format(p) == expected, name
    assert open_format(tmp_path / "missing.hwp") == "HWP"
