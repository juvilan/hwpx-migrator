"""여러 파일 일괄 처리: 결과 CSV 기록, 진행 콜백, 중지, 질문 창 파일 건너뛰기, 한글 재시작."""
from __future__ import annotations

import csv
import os
import threading
import time
from dataclasses import asdict, dataclass, fields, replace
from pathlib import Path
from typing import Callable

import pythoncom

from .convert import Result, convert_one, remove_quietly, temp_target
from .diagnose import find_hwp, write_report
from .dialogs import describe, find_dialogs
from .hwp_com import HwpSession, HwpUnavailableError
from .security import ensure_registered, failure_reason
from .typelib import ensure_typelib

ProgressFn = Callable[[int, int, Result], None]
NoticeFn = Callable[[str], None]
DEFAULT_TIMEOUT = 180.0  # 파일 1개 처리 제한 시간(초). 큰 교과서 파일도 보통 30초 이내.
DIALOG_GRACE = 3.0  # 질문 창이 이 시간(초) 넘게 떠 있으면 그 파일은 '확인 필요'로 건너뜀
POLL = 0.5
NO_SECURITY_NOTICE = (
    "(참고) 한글 '파일 접근 자동 허용' 모듈을 쓸 수 없어 이 모듈 없이 계속 변환합니다.\n"
    "한글 2024 등에서는 모듈 없이도 대부분 정상 변환됩니다. "
    "혹시 접근 확인 창이 뜨는 파일은 '확인 필요'로 따로 모아 둡니다."
)
LOG_COLUMNS = [f.name for f in fields(Result)]


def done_sources(log_path: Path) -> set[str]:
    """이미 처리한 파일(재실행 시 건너뛰기). 실패·변환 불가 파일은 다시 시도한다(암호를 풀었을 수 있음)."""
    if not log_path.exists():
        return set()
    with open(log_path, encoding="utf-8-sig", newline="") as f:
        return {os.path.normcase(row["source"]) for row in csv.DictReader(f)
                if row.get("status") not in ("failed", "blocked")}


@dataclass
class _Watch:
    finished: threading.Event
    lock: threading.Lock
    timed_out: bool = False
    dialog: str = ""


def _kill_if_running(session: HwpSession, watch: _Watch) -> bool:
    """처리가 아직 안 끝났을 때만 종료(끝난 직후 다음 파일의 한글을 죽이는 일 방지)."""
    with watch.lock:
        if watch.finished.is_set():
            return False
        session.kill()
        return True


def _watch(session: HwpSession, watch: _Watch, timeout: float) -> None:
    """처리 중 감시: 질문 창이 떠 있거나 시간이 초과되면 이 세션의 한글을 종료한다."""
    start = time.monotonic()
    seen_since: float | None = None
    while not watch.finished.wait(POLL):
        now = time.monotonic()
        if now - start > timeout:
            watch.timed_out = _kill_if_running(session, watch)
            return
        dialogs = find_dialogs(session.pids)
        seen_since = (seen_since or now) if dialogs else None
        if seen_since is not None and now - seen_since >= DIALOG_GRACE:
            text = describe(dialogs[0])
            if _kill_if_running(session, watch):
                watch.dialog = text
            return


def _process(session: HwpSession, src: Path, archive_root: Path | None, timeout: float) -> Result:
    if not src.exists():
        return Result(source=str(src), status="failed", error="파일 없음")
    watch = _Watch(finished=threading.Event(), lock=threading.Lock())
    watcher = threading.Thread(target=_watch, args=(session, watch, timeout), daemon=True)
    watcher.start()
    try:
        result = convert_one(session, src, archive_root)
    except Exception as e:  # 예상 못 한 오류도 이 파일만 실패로 기록하고 계속
        result = Result(source=str(src), status="failed", error=f"{type(e).__name__}: {e}")
    finally:
        with watch.lock:
            watch.finished.set()
        watcher.join()
    if result.status not in ("failed", "verify_failed"):
        return result
    if watch.dialog:
        remove_quietly(temp_target(src))
        return replace(result, status="needs_review", error=f"질문 창: {watch.dialog}")
    if watch.timed_out:
        remove_quietly(temp_target(src))
        return replace(result, status="failed", error=f"시간 초과({int(timeout)}초): 한글 응답 없음")
    return result


def run_batch(
    sources: list[Path],
    log_path: Path,
    archive_root: Path | None,
    on_progress: ProgressFn,
    stop: threading.Event | None = None,
    visible: bool = False,
    timeout: float = DEFAULT_TIMEOUT,
    on_notice: NoticeFn | None = None,
) -> None:
    """sources를 차례로 변환. 별도 스레드에서 호출해도 되도록 COM을 초기화한다."""
    install = find_hwp()
    if not install.registered:
        raise HwpUnavailableError(
            "이 PC에서 한글 자동화 구성요소를 찾지 못했습니다.\n"
            "· 한컴오피스 '한글'(뷰어가 아닌 정품)이 설치돼 있는지 확인하세요.\n"
            "· 설치돼 있다면 한글을 한 번 실행했다 닫거나, [설정 → 앱]에서 '수정/복구'를 해 보세요."
        )
    pythoncom.CoInitialize()
    try:
        ensure_registered(install.exe_bits)
        ensure_typelib(install.exe_path or "")
        ctx = _Context(archive_root, on_progress, stop, visible, timeout, on_notice or (lambda _m: None),
                       install.exe_bits)
        _run(sources, log_path, ctx)
    finally:
        pythoncom.CoUninitialize()


@dataclass(frozen=True)
class _Context:
    archive_root: Path | None
    on_progress: ProgressFn
    stop: threading.Event | None
    visible: bool
    timeout: float
    on_notice: NoticeFn
    hwp_bits: str = ""


def _run(sources: list[Path], log_path: Path, ctx: _Context) -> None:
    new_log = not log_path.exists()
    log_path.parent.mkdir(parents=True, exist_ok=True)
    total = len(sources)
    session = HwpSession(ctx.visible).__enter__()
    if not session.security_ok:
        reason = failure_reason(ctx.hwp_bits)
        try:
            report = write_report(RuntimeError("보안 모듈 등록 실패: " + reason))
        except OSError:
            report = None
        extra = f"\n진단 기록: {report}" if report else ""
        ctx.on_notice(f"{NO_SECURITY_NOTICE}\n원인: {reason}{extra}")
    try:
        with open(log_path, "a", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=LOG_COLUMNS)
            if new_log:
                writer.writeheader()
            reported = False
            for i, src in enumerate(sources, 1):
                if ctx.stop is not None and ctx.stop.is_set():
                    break
                result = _process(session, src, ctx.archive_root, ctx.timeout)
                if result.status in ("failed", "needs_review") and not session.alive():
                    session.__exit__(None, None, None)
                    session = HwpSession(ctx.visible).__enter__()
                if result.status == "failed" and "com_error" in result.error and not reported:
                    reported = True
                    ctx.on_notice(f"한글 기능 호출 오류가 있습니다. 진단 기록: {_safe_report(result.error)}")
                writer.writerow(asdict(result))
                f.flush()
                ctx.on_progress(i, total, result)
    finally:
        session.__exit__(None, None, None)


def _safe_report(message: str) -> str:
    try:
        return str(write_report(RuntimeError(message)))
    except OSError:
        return "(기록 실패)"
