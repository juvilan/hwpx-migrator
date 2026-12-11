"""HWP -> HWPX 일괄 변환기 (CLI).

예)
  python main.py scan  --root "G:/내 드라이브" --list hwp_list.txt
  python main.py run   --list hwp_list.txt --limit 10 --log log.csv
  python main.py run   --list hwp_list.txt --archive "C:/HWP_원본보관" --log log.csv
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from hwp2hwpx.convert import Result
from hwp2hwpx.runner import done_sources, run_batch
from hwp2hwpx.scanner import iter_hwp_files


def cmd_scan(args: argparse.Namespace) -> int:
    roots = [Path(r) for r in args.root]
    excludes = [Path(args.archive)] if args.archive else []
    count = 0
    with open(args.list, "w", encoding="utf-8") as f:
        for p in iter_hwp_files(roots, excludes):
            f.write(f"{p}\n")
            count += 1
    print(f"찾은 HWP 파일: {count}개 -> {args.list}")
    return 0


def _print_progress(i: int, total: int, result: Result) -> None:
    print(f"[{i}/{total}] {result.status:15} {Path(result.source).name} {result.error}", flush=True)


def cmd_run(args: argparse.Namespace) -> int:
    log_path = Path(args.log)
    done = done_sources(log_path)
    sources = [
        Path(line.strip())
        for line in Path(args.list).read_text(encoding="utf-8-sig").splitlines()  # 메모장·PowerShell BOM 허용
        if line.strip() and os.path.normcase(line.strip()) not in done
    ]
    if args.limit:
        sources = sources[: args.limit]
    archive_root = Path(args.archive) if args.archive else None
    run_batch(sources, log_path, archive_root, _print_progress, visible=args.visible,
              on_notice=lambda m: print("※ " + m, flush=True))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="HWP -> HWPX 일괄 변환기")
    sub = p.add_subparsers(dest="cmd", required=True)
    sc = sub.add_parser("scan", help="HWP 파일 목록 만들기")
    sc.add_argument("--root", action="append", required=True, help="검색할 폴더(여러 번 지정 가능)")
    sc.add_argument("--list", required=True, help="목록 저장 파일")
    sc.add_argument("--archive", help="검색에서 제외할 아카이브 폴더")
    rn = sub.add_parser("run", help="목록의 파일 변환")
    rn.add_argument("--list", required=True)
    rn.add_argument("--log", required=True, help="결과 CSV")
    rn.add_argument("--archive", help="검증 통과한 원본을 옮길 폴더(없으면 원본 유지)")
    rn.add_argument("--limit", type=int, default=0)
    rn.add_argument("--visible", action="store_true", help="한글 창 보이기")
    return p


def main(argv: list[str] | None = None) -> int:
    # 한국어 Windows 명령창(cp949)에 없는 글자(파일 이름의 특수문자 등)가 있어도 멈추지 않게 함
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    args = build_parser().parse_args(argv)
    return cmd_scan(args) if args.cmd == "scan" else cmd_run(args)


if __name__ == "__main__":
    sys.exit(main())
