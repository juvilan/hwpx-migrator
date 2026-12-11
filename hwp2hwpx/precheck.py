"""사전 진단: 한글을 띄우기 전에 파일 머리만 읽어, 확실히 변환할 수 없는 파일을 이유별로 가려낸다.

막는 것은 확실한 경우뿐이다(빈 파일·없는 파일·암호·배포용·FileHeader 손상). 이름만 .hwp인 HWPX·HWPML·HWP 3.x와
모르는 형식은 지금처럼 한글에 맡긴다. 실측(2026-12): 한글로 변환에 성공한 5,364개 중 암호·배포용 문서는 0개였다.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import olefile

OLE_MAGIC = bytes.fromhex("D0CF11E0A1B11AE1")
HWP_SIGNATURE = b"HWP Document File"
PROP_OFFSET = 36  # FileHeader: 서명 32바이트 + 버전 4바이트 뒤 속성 u32
PROP_ENCRYPTED = 1 << 1
PROP_DISTRIBUTION = 1 << 2

REASONS = {
    "ok": "",
    "missing": "파일 없음(옮겨졌거나 삭제됨)",
    "unreadable": "파일을 읽을 수 없음(권한·동기화 문제 가능)",
    "empty": "빈 파일(0바이트)",
    "encrypted": "암호가 걸린 문서",
    "distribution": "배포용 문서(한글 자동 변환 불가)",
    "damaged": "손상 의심(HWP 머리 정보가 깨짐)",
}


@dataclass(frozen=True)
class Precheck:
    kind: str

    @property
    def blocked(self) -> bool:
        return self.kind != "ok"

    @property
    def reason(self) -> str:
        return REASONS[self.kind]


def _ole_kind(path: Path) -> str:
    try:
        with olefile.OleFileIO(str(path)) as ole:
            header = ole.openstream("FileHeader").read()
    except Exception:  # 구조가 깨지면 olefile이 OSError·IndexError 등 여러 예외를 낸다
        return "damaged"
    if len(header) < PROP_OFFSET + 4 or not header.startswith(HWP_SIGNATURE):
        return "damaged"
    prop = int.from_bytes(header[PROP_OFFSET:PROP_OFFSET + 4], "little")
    if prop & PROP_ENCRYPTED:
        return "encrypted"
    if prop & PROP_DISTRIBUTION:
        return "distribution"
    return "ok"


def inspect(path: Path) -> Precheck:
    """파일 머리를 읽어 변환 가능 여부를 판정한다. 파일은 바꾸지 않는다."""
    try:
        with open(path, "rb") as f:
            head = f.read(len(OLE_MAGIC))
    except FileNotFoundError:
        return Precheck("missing")
    except OSError:
        return Precheck("unreadable")
    if not head:
        return Precheck("empty")
    if head != OLE_MAGIC:
        return Precheck("ok")  # HWPX·HWPML·HWP 3.x·모르는 형식은 한글이 판단
    return Precheck(_ole_kind(path))
