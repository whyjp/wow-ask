"""서비스 제어 파일(`control.json`, docs/36c 11.4). 표준 라이브러리만.

트레이(다른 프로세스)가 서비스에 "멈춤", "다시 시작", "종료"를 전하는 길이다. 서비스 코드의 대시보드 서버는 읽기 전용이라(쓰기는 페르소나 하나) 그 서버에
쓰기 길을 더하지 않고, 서비스가 시작할 때 정한 상태 파일 옆의 파일 하나로 전한다. 서비스가 실행 루프에서 가끔 읽는다.

규칙: 쓰는 쪽은 `service.json` 의 `started`(서비스 실행 하나를 가리키는 값)를 함께 적는다. 읽는 쪽(서비스)은 자기 `started` 와 같은 파일만 받고,
이미 받은 `seq` 이하는 다시 실행하지 않는다. 그래서 이전 실행이 남긴 파일이나 같은 명령의 재처리가 새 서비스를 멈추지 못한다.
쓰기 위치는 같은 사용자의 폴더라 프로세스 사이의 신뢰 경계를 새로 만들지 않는다(다른 사용자·다른 사이트는 이 파일에 닿지 못한다).
그래도 이 파일의 어떤 내용도(깊이 중첩된 JSON, 거대한 파일, 깨진 글자, NaN, 형식 오류) 서비스를 죽이면 안 된다: 읽기는 크기 상한을 두고 모든 파싱
오류를 "받을 명령 없음"으로 바꾸며, 서비스 루프도 읽기 예외를 막는다.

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
MAX_BYTES = 64 * 1024          # 제어 파일은 수백 바이트다. 이보다 크면 읽지 않고 무시한다
SEQ_MAX = 2 ** 53              # seq 는 0 이상 이 값 이하의 정수만 받는다(거대한 값이 이후의 정상 명령을 가리지 못하게). 쓸 때는 마이크로초 시각을 쓴다
REPLACE_TRIES = 5              # 수신자가 읽는 순간 os.replace 가 PermissionError 일 수 있다(Windows 공유 위반)
REPLACE_WAIT_S = 0.02


def control_path(paths) -> Path:
    """제어 파일 위치: 락 파일 옆(`service.json` 과 같은 폴더)."""
    return Path(paths.lock).with_name(FILE_NAME)


def send(paths, cmd: str, started: float, *, now=time.time, sleep=time.sleep) -> Path:
    """명령을 원자적으로 쓴다(임시 파일 뒤 교체, 수신자가 읽는 순간의 공유 위반은 짧게 다시 시도). `started` 는 대상 서비스의 `service.json` 의 값이다.
    모르는 명령은 ValueError."""
    if cmd not in COMMANDS:
        raise ValueError(f"알 수 없는 제어 명령: {cmd}")
    path = control_path(paths)
    prev = _read(path)
    t = now()
    prev_seq = prev["seq"] if prev and prev["seq"] < SEQ_MAX else -1      # 상한에 닿은 앞 값은 이어 가지 않는다(올리면 수신자가 거절하는 값이 된다)
    seq = max(time.time_ns() // 1000, prev_seq + 1)
    body = {"schema": SCHEMA, "started": started, "seq": seq, "cmd": cmd, "t": t}
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{FILE_NAME}.{os.getpid()}.tmp")
    try:
        tmp.write_text(json.dumps(body, ensure_ascii=False) + "\n", encoding="utf-8")
        for attempt in range(REPLACE_TRIES):
            try:
                os.replace(tmp, path)
                break
            except PermissionError:
                if attempt == REPLACE_TRIES - 1:
                    raise
                sleep(REPLACE_WAIT_S)
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass
    return path


class _Unreadable(Exception):
    """파일을 지금은 읽지 못했다(공유 위반 등 일시적일 수 있다). 형식이 틀린 경우(None 을 돌려줌)와 구분한다."""


def _load(path: Path) -> "dict | None":
    """파일을 읽어 검증한다. 일시적으로 읽지 못하면 `_Unreadable`, 읽었지만 형식이 틀리거나 너무 크거나 JSON 이 아니면 None.
    깊이 중첩된 JSON(`RecursionError`)과 큰 수(`OverflowError`)도 형식 오류로 본다."""
    try:
        if Path(path).stat().st_size > MAX_BYTES:
            return None
        text = Path(path).read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return None
    except OSError as ex:
        raise _Unreadable(str(ex)) from ex
    try:
        d = json.loads(text)
    except (ValueError, RecursionError, OverflowError):
        return None
    if not (isinstance(d, dict) and d.get("schema") == SCHEMA and isinstance(d.get("seq"), int) and not isinstance(d.get("seq"), bool)
            and 0 <= d["seq"] <= SEQ_MAX):
        return None
    return d


def _read(path: Path) -> "dict | None":
    try:
        return _load(path)
    except _Unreadable:
        return None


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
        try:
            d = _load(self.path)
        except _Unreadable:
            return None          # 일시적으로 읽지 못했다: 서명을 저장하지 않아 다음 확인에서 같은 파일을 다시 읽는다(명령이 유실되지 않는다)
        self._sig = sig          # 읽었다(형식이 틀렸어도): 같은 파일을 다시 읽지 않는다
        if d is None or d.get("started") != self.started or d["seq"] <= self._last_seq or d.get("cmd") not in COMMANDS:
            return None
        self._last_seq = d["seq"]
        return d["cmd"]
