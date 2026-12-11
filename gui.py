"""HWP → HWPX 일괄 변환기 (교사용 창 화면)."""
from __future__ import annotations

import os
import queue
import threading
import tkinter as tk
from collections import Counter
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from hwp2hwpx.diagnose import write_report
from hwp2hwpx.drives import fixed_drives
from hwp2hwpx.hwp_com import HwpUnavailableError
from hwp2hwpx.precheck import inspect
from hwp2hwpx.runner import run_batch
from hwp2hwpx.scanner import iter_hwp_files

APP_TITLE = "HWP → HWPX 일괄 변환기"
DEFAULT_ARCHIVE = Path.home() / "Documents" / "HWP_원본보관"
STATUS_LABELS = {
    "archived": "변환+보관",
    "converted": "변환(원본 유지)",
    "skipped_exists": "건너뜀(HWPX 있음)",
    "blocked": "변환 불가(사전 진단)",
    "verify_failed": "검증 실패(원본 유지)",
    "failed": "실패(원본 유지)",
    "needs_review": "확인 필요(질문 창, 원본 유지)",
}


class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(APP_TITLE)
        self.geometry("720x620")
        self.minsize(640, 560)
        self.events: queue.Queue = queue.Queue()
        self.sources: list[Path] = []
        self.stop_event = threading.Event()
        self.counts: Counter = Counter()
        self.review: list[str] = []
        self.blocked: list[tuple[str, str]] = []  # (이유, 경로)
        self.log_path: Path | None = None
        self.worker: threading.Thread | None = None
        self._build_folder_frame()
        self._build_option_frame()
        self._build_action_frame()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(150, self._drain_events)

    # ---------- 화면 구성 ----------
    def _build_folder_frame(self) -> None:
        frame = ttk.LabelFrame(self, text="1. 변환할 폴더 (하위 폴더 포함)")
        frame.pack(fill="x", padx=12, pady=(12, 6))
        self.folder_list = tk.Listbox(frame, height=5)
        self.folder_list.pack(side="left", fill="both", expand=True, padx=8, pady=8)
        buttons = ttk.Frame(frame)
        buttons.pack(side="right", padx=8)
        ttk.Button(buttons, text="폴더 추가", command=self._add_folder).pack(fill="x", pady=2)
        ttk.Button(buttons, text="내 PC 전체", command=self._add_all_drives).pack(fill="x", pady=2)
        ttk.Button(buttons, text="선택 제거", command=self._remove_folder).pack(fill="x", pady=2)

    def _build_option_frame(self) -> None:
        frame = ttk.LabelFrame(self, text="2. 원본 HWP 처리")
        frame.pack(fill="x", padx=12, pady=6)
        self.keep_mode = tk.StringVar(value="archive")
        ttk.Radiobutton(frame, text="검증 통과한 원본을 보관 폴더로 이동 (권장)",
                        variable=self.keep_mode, value="archive").pack(anchor="w", padx=8, pady=(6, 0))
        row = ttk.Frame(frame)
        row.pack(fill="x", padx=28, pady=4)
        self.archive_var = tk.StringVar(value=str(DEFAULT_ARCHIVE))
        self.archive_var.trace_add("write", lambda *_: self._reset_scan())
        ttk.Entry(row, textvariable=self.archive_var).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="찾아보기", command=self._pick_archive).pack(side="left", padx=4)
        ttk.Radiobutton(frame, text="원본을 그대로 두기 (HWPX만 옆에 생성)",
                        variable=self.keep_mode, value="keep").pack(anchor="w", padx=8, pady=(0, 6))

    def _build_action_frame(self) -> None:
        frame = ttk.LabelFrame(self, text="3. 실행")
        frame.pack(fill="both", expand=True, padx=12, pady=(6, 12))
        row = ttk.Frame(frame)
        row.pack(fill="x", padx=8, pady=6)
        self.scan_btn = ttk.Button(row, text="파일 찾기", command=self._start_scan)
        self.scan_btn.pack(side="left")
        self.run_btn = ttk.Button(row, text="변환 시작", command=self._start_run, state="disabled")
        self.run_btn.pack(side="left", padx=6)
        self.stop_btn = ttk.Button(row, text="중지", command=self._stop, state="disabled")
        self.stop_btn.pack(side="left")
        self.log_btn = ttk.Button(row, text="결과 기록 열기", command=self._open_log, state="disabled")
        self.log_btn.pack(side="right")
        self.progress = ttk.Progressbar(frame, mode="determinate")
        self.progress.pack(fill="x", padx=8)
        self.status_var = tk.StringVar(value="폴더를 추가한 뒤 [파일 찾기]를 누르세요.")
        ttk.Label(frame, textvariable=self.status_var, wraplength=660).pack(anchor="w", padx=8, pady=4)
        self.output = tk.Text(frame, height=12, state="disabled", wrap="none")
        self.output.pack(fill="both", expand=True, padx=8, pady=(0, 8))

    # ---------- 폴더 선택 ----------
    def _add_folder(self) -> None:
        path = filedialog.askdirectory(title="변환할 폴더 선택")
        if path and path not in self.folder_list.get(0, "end"):
            self.folder_list.insert("end", path)
            self._reset_scan()

    def _add_all_drives(self) -> None:
        current = set(self.folder_list.get(0, "end"))
        for d in fixed_drives():
            if str(d) not in current:
                self.folder_list.insert("end", str(d))
        self._write("※ 내 PC 전체: Windows·Program Files·AppData·휴지통·한글 설치 폴더는 자동 제외됩니다.")
        self._reset_scan()

    def _remove_folder(self) -> None:
        for idx in reversed(self.folder_list.curselection()):
            self.folder_list.delete(idx)
        self._reset_scan()

    def _pick_archive(self) -> None:
        path = filedialog.askdirectory(title="원본 보관 폴더 선택")
        if path:
            self.archive_var.set(path)

    def _reset_scan(self) -> None:
        self.sources = []
        if hasattr(self, "run_btn"):
            self.run_btn.configure(state="disabled")

    def _archive_root(self) -> Path | None:
        """보관 폴더(절대 경로). 비었거나 상대 경로면 None."""
        text = self.archive_var.get().strip()
        path = Path(text) if text else None
        return path if path is not None and path.is_absolute() else None

    # ---------- 찾기 ----------
    def _start_scan(self) -> None:
        roots = [Path(p) for p in self.folder_list.get(0, "end")]
        if not roots:
            messagebox.showinfo(APP_TITLE, "먼저 [폴더 추가]로 변환할 폴더를 고르세요.")
            return
        archive = self._archive_root()
        if self.keep_mode.get() == "archive" and archive is None:
            messagebox.showwarning(APP_TITLE, "보관 폴더 경로를 [찾아보기]로 지정하세요. (예: C:\\HWP_원본보관)")
            return
        self.scan_btn.configure(state="disabled")
        self.status_var.set("HWP 파일을 찾는 중입니다… (폴더가 크면 몇 분 걸릴 수 있습니다)")
        excludes = [archive] if archive else []
        threading.Thread(target=self._scan_worker, args=(roots, excludes), daemon=True).start()

    def _scan_worker(self, roots: list[Path], excludes: list[Path]) -> None:
        try:
            found = list(iter_hwp_files(roots, excludes))
            blocked = Counter()
            for p in found:
                if not p.with_suffix(".hwpx").exists():
                    check = inspect(p)
                    if check.blocked:
                        blocked[check.reason] += 1
            self.events.put(("scan_done", (found, blocked)))
        except Exception as e:
            self.events.put(("error", f"파일 찾기 실패: {e}"))

    def _on_scan_done(self, found: list[Path], blocked: Counter) -> None:
        self.scan_btn.configure(state="normal")
        existing = [p for p in found if p.with_suffix(".hwpx").exists()]
        self.sources = found
        by_folder = Counter(str(p.parent) for p in found).most_common(15)
        self._clear_output()
        for folder, n in by_folder:
            self._write(f"{n:>6}개  {folder}")
        if len(by_folder) == 15:
            self._write("   … (상위 15개 폴더만 표시)")
        n_blocked = sum(blocked.values())
        if n_blocked:
            self._write(f"\n[사전 진단] 변환할 수 없는 파일 {n_blocked}개 (한글을 띄우지 않고 건너뜀)")
            for reason, n in blocked.most_common():
                self._write(f"{n:>6}개  {reason}")
        self.status_var.set(
            f"HWP {len(found)}개를 찾았습니다. 같은 이름의 HWPX가 이미 있는 {len(existing)}개, "
            f"변환 불가 {n_blocked}개는 건너뜁니다."
        )
        self.run_btn.configure(state="normal" if found else "disabled")

    # ---------- 변환 ----------
    def _start_run(self) -> None:
        archive = self._archive_root() if self.keep_mode.get() == "archive" else None
        if self.keep_mode.get() == "archive" and archive is None:
            messagebox.showwarning(APP_TITLE, "보관 폴더 경로를 [찾아보기]로 지정하세요.")
            return
        what = f"원본은 '{archive}'로 옮깁니다." if archive else "원본은 그대로 둡니다."
        if archive:
            what += self._cross_drive_warning(archive)
        if not messagebox.askyesno(APP_TITLE, f"HWP {len(self.sources)}개를 변환합니다.\n{what}\n\n"
                                   "변환 중에는 한글 프로그램을 쓰지 마세요. 시작할까요?"):
            return
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        log_dir = archive or (Path.home() / "Documents")
        self.log_path = log_dir / f"HWPX변환기록_{stamp}.csv"
        self.counts = Counter()
        self.review = []
        self.blocked = []
        self.stop_event.clear()
        self.progress.configure(maximum=len(self.sources), value=0)
        for b, s in ((self.scan_btn, "disabled"), (self.run_btn, "disabled"), (self.stop_btn, "normal")):
            b.configure(state=s)
        self._clear_output()
        args = (list(self.sources), self.log_path, archive)
        self.worker = threading.Thread(target=self._run_worker, args=args, daemon=True)
        self.worker.start()

    def _cross_drive_warning(self, archive: Path) -> str:
        """보관 폴더와 다른 드라이브(구글 드라이브·네트워크 등)의 원본은 그 드라이브에서 사라짐을 알린다."""
        archive_drive = archive.drive.upper()
        others = sorted({p.drive.upper() for p in self.sources if p.drive.upper() != archive_drive})
        if not others:
            return ""
        return (f"\n\n⚠ 원본이 있는 {', '.join(others)} 드라이브와 보관 폴더({archive_drive})가 다릅니다.\n"
                "구글 드라이브·공유 폴더의 원본은 그곳에서 사라지고(다른 사람에게도 안 보임)\n"
                "이 PC의 보관 폴더에만 남습니다. 원치 않으면 [아니요] 후 '원본 그대로 두기'를 고르세요.")

    def _run_worker(self, sources: list[Path], log_path: Path, archive: Path | None) -> None:
        try:
            run_batch(sources, log_path, archive,
                      lambda i, t, r: self.events.put(("progress", (i, t, r))), self.stop_event,
                      on_notice=lambda m: self.events.put(("notice", m)))
            self.events.put(("run_done", None))
        except HwpUnavailableError as e:
            self.events.put(("error", f"{e}\n\n진단 기록: {write_report(e)}"))
        except Exception as e:
            self.events.put(("error", f"변환이 중단됐습니다.\n({type(e).__name__}: {e})\n\n"
                                      f"진단 기록: {write_report(e)}"))

    def _on_progress(self, i: int, total: int, result) -> None:
        self.counts[result.status] += 1
        self.progress.configure(value=i)
        summary = " · ".join(f"{STATUS_LABELS[k]} {v}" for k, v in self.counts.items())
        self.status_var.set(f"[{i}/{total}] {Path(result.source).name}\n{summary}")
        if result.status in ("failed", "verify_failed"):
            self._write(f"✗ {result.source}  ({result.error})")
        elif result.status == "needs_review":
            self.review.append(result.source)
            self._write(f"△ 확인 필요: {result.source}")
        elif result.status == "blocked":
            self.blocked.append((result.error, result.source))
            self._write(f"− 변환 불가: {result.source}  ({result.error})")
        elif result.error:
            self._write(f"※ {result.source}  ({result.error})")

    def _on_run_done(self) -> None:
        for b, s in ((self.scan_btn, "normal"), (self.stop_btn, "disabled"), (self.log_btn, "normal")):
            b.configure(state=s)
        self.sources = []
        word = "중지됨" if self.stop_event.is_set() else "완료"
        summary = "\n".join(f"{STATUS_LABELS[k]}: {v}개" for k, v in self.counts.items())
        extra = ""
        if self.review and self.log_path:
            review_file = self.log_path.with_name(self.log_path.stem + "_확인필요목록.txt")
            review_file.write_text("\n".join(self.review) + "\n", encoding="utf-8-sig")
            extra = (f"\n\n질문 창이 떠서 건너뛴 파일 목록: {review_file}\n"
                     "(한글에서 직접 열어 [다른 이름으로 저장 → HWPX]로 바꾸시면 됩니다)")
        if self.blocked and self.log_path:
            blocked_file = self.log_path.with_name(self.log_path.stem + "_변환불가목록.txt")
            lines = []
            for reason in sorted({r for r, _ in self.blocked}):
                paths = [p for r, p in self.blocked if r == reason]
                lines += [f"[{reason}] {len(paths)}개", *paths, ""]
            blocked_file.write_text("\n".join(lines), encoding="utf-8-sig")
            extra += f"\n\n변환할 수 없는 파일 목록(이유별): {blocked_file}"
        messagebox.showinfo(APP_TITLE, f"변환 {word}\n\n{summary}\n\n기록: {self.log_path}{extra}")

    def _stop(self) -> None:
        self.stop_event.set()
        self.stop_btn.configure(state="disabled")
        self.status_var.set("현재 파일까지 처리한 뒤 멈춥니다…")

    def _on_close(self) -> None:
        """변환 중 창을 닫으면 현재 파일을 마무리한 뒤 종료한다(만들다 만 파일·멈춘 한글 방지)."""
        if self.worker is None or not self.worker.is_alive():
            self.destroy()
            return
        if not messagebox.askyesno(APP_TITLE, "변환 중입니다. 현재 파일까지 처리하고 종료할까요?"):
            return
        self._stop()
        self.status_var.set("현재 파일을 마무리하고 종료합니다…")
        self._close_when_done()

    def _close_when_done(self) -> None:
        if self.worker is not None and self.worker.is_alive():
            self.after(300, self._close_when_done)
        else:
            self.destroy()

    def _open_log(self) -> None:
        if self.log_path and self.log_path.exists():
            os.startfile(self.log_path)

    # ---------- 공통 ----------
    def _drain_events(self) -> None:
        try:
            while True:
                kind, payload = self.events.get_nowait()
                if kind == "scan_done":
                    self._on_scan_done(*payload)
                elif kind == "progress":
                    self._on_progress(*payload)
                elif kind == "run_done":
                    self._on_run_done()
                elif kind == "notice":
                    self._write("※ " + payload.replace("\n\n", " ").replace("\n", " "))
                elif kind == "error":
                    self.scan_btn.configure(state="normal")
                    self.stop_btn.configure(state="disabled")
                    messagebox.showerror(APP_TITLE, payload)
        except queue.Empty:
            pass
        finally:
            self.after(150, self._drain_events)

    def _write(self, line: str) -> None:
        self.output.configure(state="normal")
        self.output.insert("end", line + "\n")
        self.output.see("end")
        self.output.configure(state="disabled")

    def _clear_output(self) -> None:
        self.output.configure(state="normal")
        self.output.delete("1.0", "end")
        self.output.configure(state="disabled")


if __name__ == "__main__":
    import sys

    if len(sys.argv) > 1 and sys.argv[1] in ("scan", "run"):
        # 명령줄 모드(전산 담당자 일괄 실행용): HwpxConverter.exe run --list ... --log ...
        from main import main as cli_main

        sys.exit(cli_main(sys.argv[1:]))
    App().mainloop()
