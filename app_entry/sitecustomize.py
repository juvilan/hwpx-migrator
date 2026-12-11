"""포터블 배포용 자동 시작.

전자서명된 공식 pythonw.exe/python.exe를 HwpxConverter.exe / HwpxConverterCLI.exe로 이름만 바꿔 쓴다.
(새 실행 파일을 만들지 않으므로 스마트 앱 컨트롤·백신의 '서명 없는 exe' 차단을 피한다.)
파이썬이 시작될 때 site가 이 파일을 불러오면, 실행 파일 이름을 보고 변환기를 바로 실행한다.
"""
import os
import sys

_LAUNCHERS = {"hwpxconverter", "hwpxconvertercli"}


def _show_error(text: str) -> None:
    import ctypes

    ctypes.windll.user32.MessageBoxW(None, text, "HWP → HWPX 변환기 오류", 0x10)


def _run() -> int:
    import pywin32_bootstrap  # noqa: F401  pywin32 DLL 경로 등록
    import hwpx_launch

    sys.argv = [sys.executable] + list(sys.orig_argv[1:])
    return hwpx_launch.main(sys.argv[1:])


_name = os.path.splitext(os.path.basename(sys.executable))[0].lower()
if _name in _LAUNCHERS:
    code = 1
    try:
        code = _run() or 0
    except SystemExit as e:
        code = e.code if isinstance(e.code, int) else 0
    except BaseException:
        import traceback

        log = os.path.join(os.path.dirname(sys.executable), "error_log.txt")
        try:
            with open(log, "w", encoding="utf-8") as f:
                traceback.print_exc(file=f)
        except OSError:
            pass
        _show_error(f"실행 중 오류가 났습니다.\n자세한 내용: {log}")
    finally:
        try:
            sys.stdout and sys.stdout.flush()
        except Exception:
            pass
    os._exit(code)
