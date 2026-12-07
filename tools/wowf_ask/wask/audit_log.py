"""쓰기 API 감사 로그(docs/22 4.7). 한 줄 JSON(`audit.jsonl`), 표준 라이브러리만.

한 줄의 필드는 정해져 있다: `ts`(초), `req_id`(요청마다 무작위 8자 16진), `action`, `provider`, `result`(`ok` 또는 오류 코드),
`rev`(설정이 바뀐 요청), `changed_keys`(바뀐 키의 **이름**만). 값, 헤더, 토큰, 코드, URL, 출력 원문, 이메일은 받는 자리가 없다.
각 필드는 정규식으로 거른다(맞지 않으면 `invalid`). 호출하는 쪽이 값을 실수로 넘겨도 문장이 파일에 들어가지 않는다.

크기: 파일이 `max_bytes` 를 넘으면 `.1` 로 옮기고(이전 `.1` 은 지운다) 새로 쓴다. 보관: 시작할 때, 옮길 때(옮겨진 `.1` 포함), 마지막 정리 뒤
하루가 지난 뒤 처음 쓸 때 `days` 일보다 오래된 줄을 지운다. 쓰기에 실패하면 요청을 막지 않고 `failed` 만 센다.

인증 전 거부(`record_denied`)는 (action, result) 별로 창(`DENY_WINDOW_S`) 안의 첫 건만 한 줄로 남기고, 같은 창의 나머지는 세었다가 창이 끝난 뒤
처음 오는 기록이나 `tail` 에서 `count`(더 있던 건수)를 단 요약 한 줄로 남긴다. 인증 전에는 누구나 보낼 수 있어서 이 줄이 기록을 밀어내지 못하게 한다.
인증 뒤의 쓰기는 모두 한 줄씩 남는다.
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
FIELDS = ("ts", "req_id", "action", "provider", "result", "rev", "changed_keys", "count")
DENY_WINDOW_S = 60.0            # 인증 전 거부를 같은 코드끼리 묶는 창 [추정]
PRUNE_EVERY_S = 86400.0
PENDING_MAX = 64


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
        self.deny_window = DENY_WINDOW_S
        self.pending: dict = {}         # (action, result) → [창 시작, 창 안에서 줄이지 않고 센 건수]
        self.prune()
        self.last_prune = self.clock()

    def _row(self, action, result, provider=None, rev=None, changed_keys=None, req_id=None, count=None) -> dict:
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
        if isinstance(count, int) and not isinstance(count, bool) and count >= 1:
            row["count"] = count
        return row

    def record(self, action: str, result: str, *, provider=None, rev=None, changed_keys=None, req_id=None) -> None:
        """한 줄을 남긴다(인증을 통과한 쓰기: 줄이지 않는다)."""
        row = self._row(action, result, provider, rev, changed_keys, req_id)
        with self.lock:
            self._flush_expired()
            self._append(row)

    def record_denied(self, action: str, result: str, *, req_id=None) -> None:
        """인증 전 거부. 같은 (action, result) 는 창 안에서 첫 건만 한 줄로 남기고 나머지는 센다."""
        key = (action, result)
        with self.lock:
            self._flush_expired()
            ent = self.pending.get(key)
            if ent is not None:
                ent[1] += 1
                return
            if len(self.pending) >= PENDING_MAX:
                self._flush_expired(force=True)
            self.pending[key] = [self.clock(), 0]
            self._append(self._row(action, result, req_id=req_id))

    def _flush_expired(self, force: bool = False) -> None:
        """창이 끝난 묶음을 정리한다. 센 건수가 있으면 요약 줄(`count`)을 쓴다. 잠금을 쥔 채 부른다."""
        now = self.clock()
        for key in [k for k, (t0, _n) in self.pending.items() if force or now - t0 >= self.deny_window]:
            n = self.pending.pop(key)[1]
            if n:
                self._append(self._row(key[0], key[1], count=n))

    def _append(self, row: dict) -> None:
        if self.path is None:
            return
        line = json.dumps(row, ensure_ascii=True, separators=(",", ":")) + "\n"
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            if self.path.is_file() and self.path.stat().st_size >= self.max_bytes:
                self._rotate(self.path)
                self._prune_file(self.path.with_name(self.path.name + ".1"))
            elif self.clock() - self.last_prune >= PRUNE_EVERY_S:
                self._prune_locked()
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
            self._flush_expired()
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
        with self.lock:
            return self._prune_locked()

    def _prune_locked(self) -> int:
        path = self.path
        if path is None:
            return 0
        self.last_prune = self.clock()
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
