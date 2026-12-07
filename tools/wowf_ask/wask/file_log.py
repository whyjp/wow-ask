"""파일 로그와 창 없는 프로세스의 표준 입출력 대체(docs/36c 10절 "표준 입출력과 로그"). 표준 라이브러리만.

창 없는 시작 파일(`waskw`, 콘솔이 없는 `pythonw`)로 뜬 프로세스는 `sys.stdout`·`sys.stderr`·`sys.stdin` 이 모두 `None` 이다 `[관찰 P4-0]`.
그대로 두면 `print()` 는 조용히 사라지고 `sys.stdout.write`·`flush` 는 `AttributeError` 로 끝난다. 진입 직후 `ensure_stdio` 로
로그 파일(`<앱 폴더>/logs/…`, UTF-8, 한 줄씩 기록)을 끼워 넣어 이후의 출력과 예외가 파일에 남게 한다.
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

MAX_BYTES = 2_000_000          # 이 크기를 넘은 로그는 열 때 `<이름>.1` 로 넘기고 새로 시작한다(한 세대만 둔다)


def rotate(path: Path, max_bytes: int = MAX_BYTES) -> None:
    """`path` 가 `max_bytes` 보다 크면 `<이름>.1` 로 바꾼다(이전 세대는 덮어쓴다). 실패해도 조용히 넘어간다(로그가 시작을 막지 않는다)."""
    try:
        if path.is_file() and path.stat().st_size > max_bytes:
            os.replace(path, path.with_name(path.name + ".1"))
    except OSError:
        pass


def open_log(path: Path, *, max_bytes: int = MAX_BYTES):
    """로그 파일을 이어쓰기로 연다(UTF-8, 못 쓰는 글자는 바꿔 쓴다, 줄마다 비운다). 폴더가 없으면 만든다."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    rotate(path, max_bytes)
    return open(path, "a", encoding="utf-8", errors="replace", buffering=1)


def stamp(msg: str, now: "float | None" = None) -> str:
    """`2026-12-07 09:30:12 msg` 모양의 한 줄."""
    t = time.localtime(time.time() if now is None else now)
    return f"{time.strftime('%Y-%m-%d %H:%M:%S', t)} {msg}"


def ensure_stdio(log_path: Path) -> "list[str]":
    """표준 입출력이 `None` 이면 대체한다: `stdout`·`stderr` 는 `log_path`(둘이 같은 파일), `stdin` 은 빈 입력(`os.devnull`).
    바꾼 스트림 이름 목록을 돌려준다(없으면 빈 목록, 콘솔이 있는 실행은 아무것도 건드리지 않는다).
    파일을 열 수 없으면 `os.devnull` 로 대신해 `print` 가 죽지 않게 한다."""
    changed: list = []
    out = None
    if sys.stdout is None or sys.stderr is None:
        try:
            out = open_log(log_path)
        except OSError:
            out = open(os.devnull, "w", encoding="utf-8")
        if sys.stdout is None:
            sys.stdout = out
            changed.append("stdout")
        if sys.stderr is None:
            sys.stderr = out
            changed.append("stderr")
    if sys.stdin is None:
        sys.stdin = open(os.devnull, "r", encoding="utf-8")
        changed.append("stdin")
    return changed


def say(msg: str) -> None:
    """앱 셸의 진행 줄. 표준 출력(콘솔이면 화면, 창 없는 실행이면 `ensure_stdio` 가 끼운 로그 파일)에 쓴다. 쓸 곳이 없으면 버린다."""
    out = sys.stdout
    if out is None:
        return
    try:
        out.write(stamp(f"[wask-app] {msg}") + "\n")
        out.flush()
    except (OSError, ValueError):
        pass
