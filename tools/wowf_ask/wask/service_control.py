"""서비스 제어 파일(`control.json`, docs/36c 11.3). 표준 라이브러리만.

트레이(다른 프로세스)가 서비스에 "멈춤", "다시 시작", "종료"를 전하는 길이다. 서비스 코드의 대시보드 서버는 읽기 전용이라(쓰기는 페르소나 하나) 그 서버에
쓰기 길을 더하지 않고, 서비스가 시작할 때 정한 상태 파일 옆의 파일 하나로 전한다. 서비스가 실행 루프에서 가끔 읽는다.

규칙: 쓰는 쪽은 `service.json` 의 `started`(서비스 실행 하나를 가리키는 값)를 함께 적는다. 읽는 쪽(서비스)은 자기 `started` 와 같은 파일만 받고,
이미 받은 `seq` 이하는 다시 실행하지 않는다. 그래서 이전 실행이 남긴 파일이나 같은 명령의 재처리가 새 서비스를 멈추지 못한다.
쓰기 위치는 같은 사용자의 폴더라 프로세스 사이의 신뢰 경계를 새로 만들지 않는다(다른 사용자·다른 사이트는 이 파일에 닿지 못한다).

스키마 1: schema, started, seq(정수, 쓸 때마다 커짐), cmd(`pause`·`resume`·`stop`), t(쓴 시각).
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

SCHEMA = 1
FILE_NAME = "control.json"
COMMANDS = ("pause", "resume", "stop")
CHECK_EVERY_S = 0.25           # 서비스 루프는 0.02초마다 돈다. 파일은 이 간격보다 자주 보지 않는다


def control_path(paths) -> Path:
    """제어 파일 위치: 락 파일 옆(`service.json` 과 같은 폴더)."""
    return Path(paths.lock).with_name(FILE_NAME)


def send(paths, cmd: str, started: float, *, now=time.time) -> Path:
    """명령을 원자적으로 쓴다(임시 파일 뒤 교체). `started` 는 대상 서비스의 `service.json` 의 값이다. 모르는 명령은 ValueError."""
    if cmd not in COMMANDS:
        raise ValueError(f"알 수 없는 제어 명령: {cmd}")
    path = control_path(paths)
    prev = _read(path)
    t = now()
    seq = max(time.time_ns(), (prev["seq"] + 1) if prev else 0)
    body = {"schema": SCHEMA, "started": started, "seq": seq, "cmd": cmd, "t": t}
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{FILE_NAME}.{os.getpid()}.tmp")
    try:
        tmp.write_text(json.dumps(body, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(tmp, path)
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass
    return path


def _read(path: Path) -> "dict | None":
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not (isinstance(d, dict) and d.get("schema") == SCHEMA and isinstance(d.get("seq"), int) and not isinstance(d.get("seq"), bool)):
        return None
    return d


class Receiver:
    """서비스 쪽 읽기. `poll()` 을 루프에서 불러 새 명령 하나를 받는다(없으면 None)."""

    def __init__(self, path: Path, started: float, *, clock=time.monotonic):
        self.path, self.started, self._clock = Path(path), started, clock
        self._last_seq = -1
        self._next = 0.0
        self._sig = None

    def poll(self) -> "str | None":
        now = self._clock()
        if now < self._next:
            return None
        self._next = now + CHECK_EVERY_S
        try:
            st = self.path.stat()
        except OSError:
            return None
        sig = (st.st_mtime_ns, st.st_size)
        if sig == self._sig:
            return None
        self._sig = sig
        d = _read(self.path)
        if d is None or d.get("started") != self.started or d["seq"] <= self._last_seq or d.get("cmd") not in COMMANDS:
            return None
        self._last_seq = d["seq"]
        return d["cmd"]
