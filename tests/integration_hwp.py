"""실제 한글로 돌리는 통합 시험(수동 실행). 사용: python tests/integration_hwp.py <작업폴더> <시험HWP폴더>

시험HWP폴더에는 f11.hwp(질문 창), f183.hwp(매크로), plain.hwp(일반)이 있어야 한다.
  A: 정상 경로 — 모두 보관, 임시 파일 없음
  B: 자동 응답 끔 — f11·f183은 '확인 필요', plain은 보관
  C: 보관 충돌 — 이미 보관된 같은 이름 파일을 덮어쓰지 않음
"""
from __future__ import annotations

import csv
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from hwp2hwpx import hwp_com  # noqa: E402
from hwp2hwpx.convert import archive_target  # noqa: E402
from hwp2hwpx.runner import run_batch  # noqa: E402

NAMES = ("f11.hwp", "f183.hwp", "plain.hwp")


def _prepare(work: Path, samples: Path, case: str) -> tuple[Path, Path]:
    src = work / case / "src"
    arch = work / case / "arch"
    shutil.rmtree(work / case, ignore_errors=True)
    src.mkdir(parents=True)
    for n in NAMES:
        shutil.copy2(samples / n, src / n)
    return src, arch


def _run(src: Path, arch: Path) -> dict[str, dict]:
    log = src.parent / "log.csv"
    run_batch([src / n for n in NAMES], log, arch, lambda i, t, r: print(f"  [{i}/{t}] {r.status} {Path(r.source).name} {r.error}"))
    with open(log, encoding="utf-8-sig", newline="") as f:
        return {Path(row["source"]).name: row for row in csv.DictReader(f)}


def _check(label: str, ok: bool) -> bool:
    print(f"{'PASS' if ok else 'FAIL'}  {label}")
    return ok


def case_a(work: Path, samples: Path) -> bool:
    src, arch = _prepare(work, samples, "A")
    rows = _run(src, arch)
    leftovers = list(src.glob("~h2x_*"))
    return all([
        # f11은 본문 글자가 없는 문서라 변환만 하고 원본은 보관하지 않는 것이 정상
        _check("A f11 converted(본문 없음→원본 유지)", rows["f11.hwp"]["status"] == "converted"
               and (src / "f11.hwp").exists()),
        _check("A f183·plain archived", all(rows[n]["status"] == "archived" for n in ("f183.hwp", "plain.hwp"))),
        _check("A HWPX 3개 생성", all((src / n).with_suffix(".hwpx").exists() for n in NAMES)),
        _check("A 임시 파일 없음", not leftovers),
    ])


def case_b(work: Path, samples: Path) -> bool:
    src, arch = _prepare(work, samples, "B")
    original = hwp_com.MESSAGEBOX_METHOD
    hwp_com.MESSAGEBOX_METHOD = "NoSuchMethodForTest"
    try:
        rows = _run(src, arch)
    finally:
        hwp_com.MESSAGEBOX_METHOD = original
    return all([
        _check("B f11 needs_review", rows["f11.hwp"]["status"] == "needs_review"),
        _check("B f183 needs_review", rows["f183.hwp"]["status"] == "needs_review"),
        _check("B plain archived", rows["plain.hwp"]["status"] == "archived"),
        _check("B 확인필요 원본 유지", (src / "f11.hwp").exists() and (src / "f183.hwp").exists()),
        _check("B 정식/임시 HWPX 없음", not (src / "f11.hwpx").exists() and not list(src.glob("~h2x_*"))),
    ])


def case_c(work: Path, samples: Path) -> bool:
    src, arch = _prepare(work, samples, "C")
    old = archive_target(src / "plain.hwp", arch)
    old.parent.mkdir(parents=True)
    old.write_bytes(b"OLD")
    rows = _run(src, arch)
    return all([
        _check("C 기존 보관본 보존", old.read_bytes() == b"OLD"),
        _check("C 새 보관본은 (2)", rows["plain.hwp"]["archive_path"].endswith("plain (2).hwp")),
    ])


if __name__ == "__main__":
    work_dir, sample_dir = Path(sys.argv[1]), Path(sys.argv[2])
    results = [case(work_dir, sample_dir) for case in (case_a, case_b, case_c)]
    print("ALL PASS" if all(results) else "SOME FAILED")
    sys.exit(0 if all(results) else 1)
