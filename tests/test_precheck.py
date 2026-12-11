"""사전 진단(precheck) 테스트: 한글을 띄우기 전에 변환 불가 파일을 이유별로 가려낸다."""
from __future__ import annotations

import shutil
from pathlib import Path

import olefile
import pytest

from hwp2hwpx.convert import convert_one
from hwp2hwpx.precheck import inspect
from hwp2hwpx.runner import done_sources

FIXTURE = Path(__file__).parent / "fixtures" / "plain.hwp"
OLE_MAGIC = bytes.fromhex("D0CF11E0A1B11AE1")


def _variant(tmp_path: Path, name: str, set_bits: int = 0, signature: bytes | None = None) -> Path:
    """견본 HWP의 FileHeader 속성 비트·서명만 바꾼 사본 (스트림 크기는 그대로)."""
    path = tmp_path / name
    shutil.copy2(FIXTURE, path)
    with olefile.OleFileIO(str(path), write_mode=True) as ole:
        header = bytearray(ole.openstream("FileHeader").read())
        prop = int.from_bytes(header[36:40], "little") | set_bits
        header[36:40] = prop.to_bytes(4, "little")
        if signature is not None:
            header[: len(signature)] = signature
        ole.write_stream("FileHeader", bytes(header))
    return path


def test_plain_hwp_is_convertible():
    assert inspect(FIXTURE).blocked is False


def test_encrypted_is_blocked(tmp_path: Path):
    result = inspect(_variant(tmp_path, "암호.hwp", set_bits=0b10))
    assert result.blocked and result.kind == "encrypted"


def test_distribution_is_blocked(tmp_path: Path):
    result = inspect(_variant(tmp_path, "배포.hwp", set_bits=0b100))
    assert result.blocked and result.kind == "distribution"


def test_bad_signature_is_blocked_as_damaged(tmp_path: Path):
    result = inspect(_variant(tmp_path, "깨짐.hwp", signature=b"XXXXXXXXXXXXXXXXX"))
    assert result.blocked and result.kind == "damaged"


def test_ole_without_fileheader_is_damaged(tmp_path: Path):
    path = tmp_path / "잘림.hwp"
    path.write_bytes(OLE_MAGIC + b"\0" * 100)  # OLE 서명만 있고 구조가 없음
    result = inspect(path)
    assert result.blocked and result.kind == "damaged"


def test_empty_and_missing_are_blocked(tmp_path: Path):
    empty = tmp_path / "빈.hwp"
    empty.write_bytes(b"")
    assert inspect(empty).kind == "empty" and inspect(empty).blocked
    missing = inspect(tmp_path / "없음.hwp")
    assert missing.kind == "missing" and missing.blocked


@pytest.mark.parametrize("data", [
    b"PK\x03\x04mimetype",                              # 이름만 .hwp인 HWPX
    b"HWP Document File V3.00 \x1a\x01\x02",            # HWP 3.x
    b'\xef\xbb\xbf<?xml version="1.0"?><HWPML>',        # HWPML
    b"garbage",                                          # 모르는 형식은 한글에 맡김
])
def test_other_formats_go_to_hangul(tmp_path: Path, data: bytes):
    path = tmp_path / "x.hwp"
    path.write_bytes(data)
    assert inspect(path).blocked is False


def test_convert_one_skips_blocked_without_touching_hangul(tmp_path: Path):
    class NoSession:  # 한글을 부르면 테스트 실패
        def __getattr__(self, name):
            raise AssertionError(f"한글 호출됨: {name}")

    path = _variant(tmp_path, "암호.hwp", set_bits=0b10)
    result = convert_one(NoSession(), path, archive_root=None)
    assert result.status == "blocked"
    assert "암호" in result.error
    assert path.exists() and not path.with_suffix(".hwpx").exists()


def test_blocked_files_are_retried_next_run(tmp_path: Path):
    log = tmp_path / "log.csv"
    log.write_text("source,status\nC:\\a.hwp,blocked\nC:\\b.hwp,archived\n", encoding="utf-8-sig")
    done = done_sources(log)
    assert "c:\\a.hwp" not in done and "c:\\b.hwp" in done
