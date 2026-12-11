"""포터블 실행기 진입점: 인자가 scan/run이면 명령줄, 아니면 창 화면."""
from __future__ import annotations


def main(argv: list[str]) -> int:
    if argv and argv[0] in ("scan", "run"):
        from main import main as cli_main

        return cli_main(argv)
    from gui import App

    App().mainloop()
    return 0
