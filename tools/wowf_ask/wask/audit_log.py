"""쓰기 API 감사 로그(docs/22 4.7). 한 줄 JSON(`audit.jsonl`), 표준 라이브러리만.

한 줄의 필드는 정해져 있다: `ts`(초), `req_id`(요청마다 무작위 8자 16진), `action`, `provider`, `result`(`ok` 또는 오류 코드),
`rev`(설정이 바뀐 요청), `changed_keys`(바뀐 키의 **이름**만). 값, 헤더, 토큰, 코드, URL, 출력 원문, 이메일은 받는 자리가 없다.
각 필드는 정규식으로 거른다(맞지 않으면 `invalid`). 호출하는 쪽이 값을 실수로 넘겨도 문장이 파일에 들어가지 않는다.

크기: 파일이 `max_bytes` 를 넘으면 `.1` 로 옮기고(이전 `.1` 은 지운다) 새로 쓴다. 보관: 시작할 때와 옮길 때 `days` 일보다 오래된 줄을 지운다.
쓰기에 실패하면 요청을 막지 않고 `failed` 만 센다.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import threading
import time
from pathlib import Path

MAX_BYTES = 1024 * 1024
KEEP_DAYS = 90                  # [추정]
LIST_MAX = 200
_CODE = re.compile(r"^[a-z0-9_]{1,40}$")
_PROVIDER = re.compile(r"^[a-z][a-z0-9_.-]{0,31}$")
_KEY = re.compile(r"^[a-z_][a-z0-9_.]{0,39}$")
KEYS_MAX = 32
FIELDS = ("ts", "req_id", "action", "provider", "result", "rev", "changed_keys")


def new_req_id() -> str:
    return secrets.token_hex(4)


def code_of(text) -> str:
    """오류 문구를 감사용 코드로: 소문자 영숫자와 밑줄만 남긴다(`bad json` → `bad_json`)."""
    s = re.sub(r"[^a-z0-9]+", "_", str(text).lower()).strip("_")[:40]
    return s if _CODE.match(s) else "invalid"


class AuditLog:
    def __init__(self, path, clock=time.time, max_bytes: int = MAX_BYTES, days: float = KEEP_DAYS):
        self.path = Path(path) if path is not None else None
        self.clock = clock
        self.max_bytes = max_bytes
        self.days = float(days)
        self.lock = threading.Lock()
        self.failed = 0
        self.prune()

    def record(self, action: str, result: str, *, provider=None, rev=None, changed_keys=None, req_id=None) -> None:
        row = {"ts": int(self.clock()),
               "req_id": req_id if isinstance(req_id, str) and re.fullmatch(r"[0-9a-f]{8}", req_id) else new_req_id(),
               "action": action if isinstance(action, str) and _CODE.match(action) else "invalid"}
        if provider is not None:
            row["provider"] = provider if isinstance(provider, str) and _PROVIDER.match(provider) else "invalid"
        row["result"] = result if isinstance(result, str) and _CODE.match(result) else "invalid"
        if isinstance(rev, int) and not isinstance(rev, bool) and rev >= 0:
            row["rev"] = rev
        if changed_keys:
            keys = [k for k in changed_keys if isinstance(k, str) and _KEY.match(k)]
            row["changed_keys"] = sorted(set(keys))[:KEYS_MAX]
        if self.path is None:
            return
        line = json.dumps(row, ensure_ascii=True, separators=(",", ":")) + "\n"
        with self.lock:
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                if self.path.is_file() and self.path.stat().st_size >= self.max_bytes:
                    self._rotate(self.path)
                with open(self.path, "a", encoding="utf-8", newline="\n") as f:
                    f.write(line)
            except OSError:
                self.failed += 1

    @staticmethod
    def _rotate(path: Path) -> None:
        os.replace(path, path.with_name(path.name + ".1"))

    def tail(self, limit: int = 50) -> list:
        """가장 최근 limit 줄(오래된 것부터). 읽을 수 없거나 깨진 줄은 건너뛴다."""
        limit = max(1, min(int(limit), LIST_MAX))
        if self.path is None:
            return []
        with self.lock:
            try:
                lines = self.path.read_text(encoding="utf-8").splitlines()
            except OSError:
                return []
        out = []
        for ln in lines[-limit:]:
            try:
                d = json.loads(ln)
            except (ValueError, RecursionError):      # 깊게 중첩된 줄은 건너뛴다
                continue
            if isinstance(d, dict):
                out.append({k: d[k] for k in FIELDS if k in d})
        return out

    def prune(self) -> int:
        """`days` 일보다 오래된 줄을 현재 파일과 `.1` 에서 지운다. 지운 줄 수."""
        path = self.path
        if path is None:
            return 0
        with self.lock:
            return sum(self._prune_file(p) for p in (path, path.with_name(path.name + ".1")))

    def _prune_file(self, p: Path) -> int:
        if not p.is_file():
            return 0
        lim = self.clock() - self.days * 86400
        try:
            lines = p.read_text(encoding="utf-8").splitlines()
        except OSError:
            return 0
        keep = []
        for ln in lines:
            try:
                t = float(json.loads(ln).get("ts") or 0)
            except (ValueError, AttributeError, TypeError, RecursionError):
                t = 0
            if t >= lim:
                keep.append(ln)
        n = len(lines) - len(keep)
        if n:
            tmp = p.with_name(p.name + ".tmp")
            try:
                tmp.write_text("".join(x + "\n" for x in keep), encoding="utf-8")
                os.replace(tmp, p)
            except OSError:
                return 0
        return n
