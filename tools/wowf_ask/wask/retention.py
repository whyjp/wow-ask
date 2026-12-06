"""보관 정책 정리 (계약 26.4). 서비스 시작 시 1회 + 6시간마다 + 스레드 쓰기 직후(스레드 범위만).

- 스레드: 마지막 사용 후 `days`(기본 30)일 지나면 삭제, 최근 사용한 THREAD_MAX(15)개 상한(LRU 안전망: 넘으면 가장 오래
  사용하지 않은 것부터, 진행 중 질의의 스레드는 제외. 애드온이 THREAD del 로 먼저 정리한다), 총 4MB 상한.
- 응답 캐시: 만료 항목 정리(기존 TTL).
- 게임 호출 캐시: TTL 지난 항목 정리(상한 2000은 RpcCache 가 이미 지킨다).
- 프로필: 갱신 없이 180일 지난 `profiles/<pid>*.json` 삭제.
- 질의 이력 파일(--keep-history): 30일 지난 줄 삭제.
로그·상태에는 건수와 용량만 남긴다(내용 금지). 외부로 아무것도 보내지 않는다.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path

from wask.memory import THREADS_MAX as THREAD_MAX   # 계약 24.2/26.4: 최근 사용한 스레드 수 상한(LRU). 값은 memory.py 한 곳

THREAD_DAYS = 30
THREAD_BYTES_MAX = 4 * 1024 * 1024
PROFILE_DAYS = 180
HISTORY_DAYS = 30
INTERVAL_SEC = 6 * 3600
CATS = ("threads", "cache", "rpc", "profiles", "history")
_PID_FILE = re.compile(r"^[0-9a-f]{8}([._].*)?\.json$")


class Retention:
    def __init__(self, threads=None, cache=None, rpc_cache=None, profiles_dir: Path | None = None,
                 history_path: Path | None = None, days: float = THREAD_DAYS, enabled: bool = True,
                 thread_max: int = THREAD_MAX, thread_bytes: int = THREAD_BYTES_MAX,
                 profile_days: float = PROFILE_DAYS, history_days: float = HISTORY_DAYS, clock=time.time):
        self.threads, self.cache, self.rpc_cache = threads, cache, rpc_cache
        self.profiles_dir = Path(profiles_dir) if profiles_dir else None
        self.history_path = Path(history_path) if history_path else None
        self.days, self.enabled = float(days), bool(enabled)
        self.thread_max, self.thread_bytes = thread_max, thread_bytes
        self.profile_days, self.history_days = profile_days, history_days
        self.clock = clock
        self.busy = lambda: set()   # 진행 중 질의의 tid(서비스가 넣는다): LRU 삭제에서 제외
        self.lock = threading.Lock()
        self.deleted = {c: 0 for c in CATS}
        self.last_run: float | None = None
        self._next = 0.0

    # ---------- 범주별 ----------
    def prune_threads(self) -> int:
        st = self.threads
        if st is None:
            return 0
        now = self.clock()
        try:
            busy = set(self.busy() or ())
        except Exception:
            busy = set()
        rows = []
        n = 0
        for tid in st.tids():
            upd, size = st.updated_of(tid)
            if tid in busy:
                rows.append((float("inf"), size, tid))   # 진행 중: 가장 최근으로 취급(지우지 않음)
            elif upd and now - upd > self.days * 86400:
                n += st.delete(tid)
            else:
                rows.append((upd, size, tid))
        rows.sort()   # 오래 사용하지 않은 것부터(LRU)
        total = sum(r[1] for r in rows)
        while rows and (len(rows) > self.thread_max or total > self.thread_bytes):
            upd, size, tid = rows.pop(0)
            if tid in busy:
                break
            if st.delete(tid):
                n += 1
            total -= size
        if hasattr(st, "prune_other_files"):   # 이름이 스레드 코드 모양이 아닌 파일: 같은 일수를 파일 수정 시각으로(계약 28.3)
            n += st.prune_other_files(now - self.days * 86400)
        return n

    def prune_cache(self) -> int:
        c = self.cache
        if c is None or not hasattr(c, "prune"):
            return 0
        return c.prune(self.clock())

    def prune_rpc(self) -> int:
        c = self.rpc_cache
        if c is None or not hasattr(c, "prune"):
            return 0
        return c.prune()

    def prune_profiles(self) -> int:
        d = self.profiles_dir
        if d is None or not d.is_dir():
            return 0
        lim = self.clock() - self.profile_days * 86400
        newest: dict = {}
        files: dict = {}
        for p in d.iterdir():
            if not p.is_file() or not _PID_FILE.match(p.name):
                continue
            pid = p.name[:8]
            try:
                m = p.stat().st_mtime
            except OSError:
                continue
            newest[pid] = max(newest.get(pid, 0.0), m)
            files.setdefault(pid, []).append(p)
        n = 0
        for pid, m in newest.items():
            if m >= lim:
                continue
            gone = 0
            for p in files[pid]:
                try:
                    p.unlink()
                    gone = 1
                except OSError:      # 읽는 중이면 건너뜀
                    pass
            n += gone
        return n

    def prune_history(self) -> int:
        p = self.history_path
        if p is None or not p.is_file():
            return 0
        lim = self.clock() - self.history_days * 86400
        try:
            lines = p.read_text(encoding="utf-8").splitlines()
        except OSError:
            return 0
        keep = []
        for ln in lines:
            try:
                t = float(json.loads(ln).get("t") or 0)
            except (ValueError, AttributeError, TypeError):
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

    # ---------- 실행 ----------
    def run(self, scope: str = "all") -> dict:
        """scope: all | threads. 이번 실행의 삭제 건수를 돌려준다."""
        if not self.enabled:
            return {}
        with self.lock:
            got = {"threads": self._safe(self.prune_threads)}
            if scope == "all":
                got.update(cache=self._safe(self.prune_cache), rpc=self._safe(self.prune_rpc),
                           profiles=self._safe(self.prune_profiles), history=self._safe(self.prune_history))
            for k, v in got.items():
                self.deleted[k] += v
            self.last_run = self.clock()
            if scope == "all":
                self._next = self.last_run + INTERVAL_SEC
            return got

    @staticmethod
    def _safe(fn) -> int:
        try:
            return int(fn() or 0)
        except Exception:
            return 0

    def due(self) -> bool:
        return self.enabled and self.clock() >= self._next

    def size_bytes(self) -> int:
        total = self.threads.size_bytes() if self.threads is not None else 0
        for p in (getattr(self.cache, "path", None), getattr(self.rpc_cache, "path", None), self.history_path):
            try:
                if p:
                    total += Path(p).stat().st_size
            except OSError:
                pass
        if self.profiles_dir and self.profiles_dir.is_dir():
            for p in self.profiles_dir.iterdir():
                try:
                    total += p.stat().st_size if p.is_file() else 0
                except OSError:
                    pass
        return total

    def state(self) -> dict:
        """/api/state.retention 모양(D): {last_run, enabled, size_bytes, deleted:{threads,cache,rpc,profiles,history}, days}."""
        return {"last_run": self.last_run, "enabled": self.enabled, "size_bytes": self.size_bytes(),
                "deleted": dict(self.deleted), "days": self.days}
