"""`wask` 명령의 진입점(`pyproject.toml` 의 `[project.scripts]`, `python -m wask`). 지금은 버전 표시뿐이다.

`doctor`, `serve`, `install`, `update` 같은 하위 명령은 P3b 이후 단계가 더한다(docs/36c 7절).
"""
from __future__ import annotations

import argparse
import sys

from wask import __version__


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="wask", description="와스크(Wask, Wow Ask): WoW Forever 인게임 질문 도우미")
    p.add_argument("--version", action="version", version=f"wask {__version__}")
    return p


def main(argv: list | None = None) -> int:
    parser = build_parser()
    parser.parse_args(sys.argv[1:] if argv is None else argv)
    parser.print_help()
    return 0
