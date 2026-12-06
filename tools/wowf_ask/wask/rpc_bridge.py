"""게임 API 프록시 서비스 브리지 (docs/11 18.1, 18.4). 표준 라이브러리만.

wowgame MCP 서버(game_mcp.py, F)가 질의별 폴더 `rpc/<qid>/` 에 `<callid>.req.json` 을 쓰면
1) 캐시(pid별, `api:<api>:<args 해시>`, TTL) 적중 → 즉시 `<callid>.res.json`
2) 아니면 150ms 모아 한 묶음(최대 12개)으로 질의 윈도우 슬롯에 `status="call"` 레코드를 쓴다
3) 애드온의 `RPC` 프레임 조각을 모아 `res.json` 을 쓰고 캐시에 저장한다.

요청 {"id","api","args","ttl","round","batch_id"}, 응답 {"id","ok","ms","data"|"err","cached"[, "trunc"]}.
로그에는 건수만 남긴다(API 이름·인자·결과 내용 금지).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import threading
import time
from pathlib import Path

SCAN_SEC = 0.1          # rpc 폴더 감시 주기
BATCH_WAIT = 0.15       # 한 슬롯에 묶기 위해 기다리는 시간
BATCH_MAX = 12          # 슬롯 레코드 calls 최대
CALL_TIMEOUT = 15.0     # 호출당 대기 한도
PARTS_MAX = 40
CACHE_MAX = 2000
TTL_BY_CLASS = {"static": 86400, "character": 300, "volatile": 0}
DEFAULT_TTL_CLASS = "volatile"
# RPC 모드 애드온 폴링 시점(질의 후 초, 18.1)
RPC_POLL_SCHEDULE = (2, 5, 8, 11, 14, 16, 20, 24, 28, 32, 36, 42, 50, 60)
CALL_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
API_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)?$")
SAFE_DIR_RE = re.compile(r"[^A-Za-z0-9_-]")
# 임의 코드 실행 경로는 카탈로그 없이도 항상 거부 (18.2)
FORBIDDEN_PARTS = frozenset({"_G", "loadstring", "load", "RunScript", "getfenv", "setfenv", "rawget", "rawset",
                             "setmetatable", "getmetatable", "pcall", "xpcall", "securecall", "hooksecurefunc"})


def args_hash(args) -> str:
    return hashlib.sha1(json.dumps(args, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
                        .encode("utf-8")).hexdigest()[:12]


def _write_json_atomic(path: Path, obj) -> None:
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
    for _ in range(20):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            time.sleep(0.01)
    os.replace(tmp, path)


def args_summary(args, n: int = 60) -> str:
    s = json.dumps(args if args is not None else [], ensure_ascii=False, separators=(",", ":"))
    return s if len(s) <= n else s[: n - 1] + "…"


class RpcCache:
    """pid별 게임 API 결과 캐시. 키 `<pid>|api:<api>:<args 해시>`. 원자적 저장, 2000개 상한."""

    def __init__(self, path: Path | None, cap: int = CACHE_MAX, clock=time.time):
        self.path = Path(path) if path else None
        self.cap, self.clock = cap, clock
        self.lock = threading.Lock()
        self.data: dict = {}
        if self.path and self.path.exists():
            try:
                d = json.loads(self.path.read_text(encoding="utf-8"))
                self.data = d if isinstance(d, dict) else {}
            except (OSError, ValueError):
                self.data = {}

    @staticmethod
    def key(pid: str, api: str, args) -> str:
        return f"{pid or '-'}|api:{api}:{args_hash(args)}"

    def get(self, pid, api, args):
        with self.lock:
            e = self.data.get(self.key(pid, api, args))
        if not e or self.clock() - e.get("t", 0) >= e.get("ttl", 0):
            return None
        return e

    def prune(self) -> int:
        """TTL 지난 항목을 삭제한다(계약 26.4 retention). 지운 건수를 돌려준다."""
        now = self.clock()
        with self.lock:
            dead = [k for k, e in self.data.items() if now - e.get("t", 0) >= e.get("ttl", 0)]
            for k in dead:
                self.data.pop(k, None)
            if dead and self.path:
                _write_json_atomic(self.path, self.data)
        return len(dead)

    def forget_pid(self, pid: str) -> int:
        with self.lock:
            dead = [k for k in self.data if k.startswith(f"{pid}|")]
            for k in dead:
                self.data.pop(k, None)
            if dead and self.path:
                _write_json_atomic(self.path, self.data)
        return len(dead)

    def put(self, pid, api, args, data, ttl: float, trunc: bool = False) -> None:
        if not ttl or ttl <= 0:
            return
        k = self.key(pid, api, args)
        with self.lock:
            self.data.pop(k, None)
            self.data[k] = {"t": self.clock(), "ttl": ttl, "data": data, "trunc": bool(trunc)}
            while len(self.data) > self.cap:
                self.data.pop(next(iter(self.data)))
            if self.path:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                _write_json_atomic(self.path, self.data)


class Session:
    def __init__(self, qid, sid, pid, slot, rpc_on, path: Path, t0: float):
        self.qid, self.sid, self.pid, self.slot, self.rpc_on = qid, sid, pid, slot, rpc_on
        self.path = path
        self.t0 = t0                    # 질의 수신(monotonic)
        self.seen: set = set()          # 처리한 callid
        self.pending: list = []         # [(req, t_arrive)]
        self.outstanding: dict = {}     # callid → (req, t_sent)
        self.parts: dict = {}           # callid → {n, parts{}, meta}
        self.batches = 0
        self.items: list = []           # 대시보드 rpc 목록
        self.n_calls = 0
        self.n_cached = 0
        self.last_scan = 0.0
        self.flush_now = False


class RpcBridge:
    def __init__(self, root: Path, cache: RpcCache, write_calls, catalog=None, check=None,
                 publish=None, clock=time.monotonic):
        """write_calls(session, record) → 윈도우 슬롯에 call 레코드 쓰기.
        catalog: api_catalog.lookup 에 쓸 카탈로그(dict 또는 경로) 또는 None. check(api, entry, args) → (ok, reason)."""
        self.root = Path(root)
        self.cache = cache
        self.write_calls = write_calls
        self.catalog = catalog
        self.check = check
        self.publish = publish or (lambda ev, data: None)
        self.clock = clock
        self.lock = threading.RLock()
        self.sessions: dict = {}        # qid → Session
        self.by_sid: dict = {}          # sid → qid (진행 중 질의)

    # ---------- 수명 ----------
    def open(self, qid, sid, pid, slot, rpc_on: bool) -> Path:
        d = self.root / SAFE_DIR_RE.sub("_", qid)
        if d.exists():
            shutil.rmtree(d, ignore_errors=True)
        d.mkdir(parents=True, exist_ok=True)
        with self.lock:
            self.sessions[qid] = Session(qid, sid, pid, slot, rpc_on, d, self.clock())
            self.by_sid[sid] = qid
        return d

    def close(self, qid) -> Session | None:
        with self.lock:
            s = self.sessions.pop(qid, None)
            if s and self.by_sid.get(s.sid) == qid:
                self.by_sid.pop(s.sid, None)
        if s:
            shutil.rmtree(s.path, ignore_errors=True)
        return s

    def get(self, qid) -> Session | None:
        with self.lock:
            return self.sessions.get(qid)

    def window_exhausted(self, s: Session, window: int) -> bool:
        """애드온이 윈도우를 다 읽었을 것으로 보이면 True (폴링 스케줄 추정 + 호출 처리 뒤 당겨진 폴링 최대 3회)."""
        el = self.clock() - s.t0
        polls = sum(1 for x in RPC_POLL_SCHEDULE if x <= el) + min(3, s.batches)
        return polls >= window

    # ---------- 응답 ----------
    def _ttl(self, req, entry) -> float:
        t = req.get("ttl")
        if isinstance(t, (int, float)) and not isinstance(t, bool) and t >= 0:
            return float(t)
        cls = (entry or {}).get("ttl_class") or DEFAULT_TTL_CLASS
        return float(TTL_BY_CLASS.get(cls, 0))

    def _entry(self, api):
        if self.catalog is None:
            return None
        try:
            import wask.api_catalog as api_catalog
            return api_catalog.lookup(api, self.catalog)
        except Exception:
            return None

    def _respond(self, s: Session, req, ok: bool, *, data=None, err=None, ms=0, cached=False, trunc=False):
        cid = req["id"]
        res = {"id": cid, "ok": bool(ok), "ms": int(ms), "cached": bool(cached)}
        if ok:
            res["data"] = data
            if trunc:
                res["trunc"] = True
        else:
            res["err"] = str(err or "error")[:40]
        try:
            _write_json_atomic(s.path / f"{cid}.res.json", res)
        except OSError:
            pass
        item = {"api": req.get("api", ""), "args": args_summary(req.get("args")), "ok": bool(ok),
                "ms": int(ms), "bytes": len(json.dumps(data, ensure_ascii=False).encode("utf-8")) if ok else 0,
                "cached": bool(cached), "err": None if ok else res["err"]}
        s.items.append(item)
        self.publish("rpc", {"qid": s.qid, **item})
        return res

    # ---------- 감시 ----------
    def tick(self, now: float | None = None) -> None:
        now = self.clock() if now is None else now
        with self.lock:
            sessions = list(self.sessions.values())
        for s in sessions:
            if now - s.last_scan >= SCAN_SEC:
                s.last_scan = now
                self._scan(s, now)
            self._timeouts(s, now)
            self._flush(s, now)

    def _scan(self, s: Session, now: float) -> None:
        try:
            files = sorted(p for p in s.path.glob("*.req.json"))
        except OSError:
            return
        for p in files:
            cid = p.name[: -len(".req.json")]
            if cid in s.seen:
                continue
            try:
                req = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue  # 아직 쓰는 중일 수 있음(원자적 쓰기가 아니면) → 다음 스캔
            s.seen.add(cid)
            if not isinstance(req, dict) or not CALL_ID_RE.match(str(req.get("id", ""))) or req.get("id") != cid:
                req = {"id": cid if CALL_ID_RE.match(cid) else "bad", "api": "", "args": []}
                self._respond(s, req, False, err="badreq")
                continue
            api, args = str(req.get("api", "")), req.get("args")
            if args is None:
                args = []
            req["args"] = args
            s.n_calls += 1
            if not s.rpc_on:
                self._respond(s, req, False, err="rpc_off")
                continue
            if not API_RE.match(api) or not isinstance(args, list):
                self._respond(s, req, False, err="badargs")
                continue
            if any(part in FORBIDDEN_PARTS for part in api.split(".")):
                self._respond(s, req, False, err="denied")
                continue
            entry = self._entry(api)
            if self.check is not None:
                try:
                    ok, _why = self.check(api, entry, args)
                except Exception:
                    ok = False
                if not ok:
                    self._respond(s, req, False, err="denied")
                    continue
            hit = self.cache.get(s.pid, api, args)
            if hit is not None:
                s.n_cached += 1
                self._respond(s, req, True, data=hit.get("data"), cached=True, trunc=hit.get("trunc", False))
                continue
            req["_ttl"] = self._ttl(req, entry)
            s.pending.append((req, now))

    def _flush(self, s: Session, now: float) -> None:
        """이전 묶음이 끝났고 대기 요청이 있으면 150ms 모은 뒤 한 슬롯 묶음으로 쓴다."""
        if s.outstanding or not s.pending:
            return
        if not s.flush_now and len(s.pending) < BATCH_MAX and now - s.pending[0][1] < BATCH_WAIT:
            return
        s.flush_now = False
        batch, s.pending = s.pending[:BATCH_MAX], s.pending[BATCH_MAX:]
        rec = {"status": "call", "qid": s.qid, "t": int(time.time()),
               "calls": [{"id": r["id"], "api": r["api"], "args": r["args"]} for r, _ in batch]}
        try:
            self.write_calls(s, rec)
        except Exception:
            for r, _ in batch:
                self._respond(s, r, False, err="slots")
            return
        s.batches += 1
        for r, _ in batch:
            s.outstanding[r["id"]] = (r, now)

    def _timeouts(self, s: Session, now: float) -> None:
        expired = False
        for cid, (r, t) in list(s.outstanding.items()):
            if now - t >= CALL_TIMEOUT:
                s.outstanding.pop(cid, None)
                s.parts.pop(cid, None)
                self._respond(s, r, False, err="timeout", ms=(now - t) * 1000)
                expired = True
        if expired and not s.outstanding:
            self._settle(s)

    def _settle(self, s: Session) -> None:
        """묶음이 끝나면 윈도우의 call 레코드를 empty 로 되돌린다. 애드온이 다음 슬롯에서 같은 호출을
        다시 실행하지 않게 한다(다음 묶음이나 최종 답이 곧 덮어쓴다)."""
        if s.pending:
            s.flush_now = True  # 남은 요청은 이미 모인 것이므로 기다리지 않고 바로 다음 묶음으로 덮어쓴다
            return
        try:
            self.write_calls(s, {"status": "empty", "qid": s.qid})
        except Exception:
            pass

    # ---------- RPC 프레임 ----------
    def on_frame(self, sid: str, payload: dict) -> str | None:
        """애드온 결과 조각을 받는다. 완료되면 'done', 조각이면 'part', 모르는 호출이면 None."""
        cid = str(payload.get("id", ""))
        with self.lock:
            s = self.sessions.get(self.by_sid.get(sid, ""))
            if s is None:  # sid 가 바뀌었으면 callid 로 찾는다
                s = next((x for x in self.sessions.values() if cid in x.outstanding), None)
        if s is None or cid not in s.outstanding:
            return None
        req, _ = s.outstanding[cid]
        if payload.get("ok") != "1":
            s.outstanding.pop(cid, None)
            s.parts.pop(cid, None)
            self._respond(s, req, False, err=payload.get("err") or "error", ms=_int(payload.get("ms")))
            if not s.outstanding:
                self._settle(s)
            return "done"
        try:
            i, n = (int(x) for x in str(payload.get("part", "1/1")).split("/", 1))
        except ValueError:
            return None
        if not 1 <= i <= n <= PARTS_MAX:
            return None
        buf = s.parts.setdefault(cid, {"n": n, "parts": {}})
        if buf["n"] != n:
            buf = s.parts[cid] = {"n": n, "parts": {}}
        buf["parts"][i] = payload.get("data", "")
        if len(buf["parts"]) < n:
            return "part"
        s.parts.pop(cid, None)
        s.outstanding.pop(cid, None)
        text = "".join(buf["parts"][j] for j in range(1, n + 1))
        try:
            data = json.loads(text)
        except ValueError:
            data = text  # 잘린 JSON 은 문자열 그대로
        trunc = payload.get("trunc") == "1"
        self._respond(s, req, True, data=data, ms=_int(payload.get("ms")), trunc=trunc)
        self.cache.put(s.pid, req["api"], req["args"], data, req.get("_ttl", 0), trunc)
        if not s.outstanding:
            self._settle(s)
        return "done"


def _int(v) -> int:
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return 0


class CollectChannel:
    """백엔드 → 애드온 COLLECT 전송 (계약 27.3). 일반 RPC 와 같은 슬롯 규칙을 따른다.

    - 슬롯은 1회용이고 애드온이 읽을 때만 전달된다. 애드온이 CP 프레임에 담아 보낸 `slot` 부터 WINDOW 칸에 응답 레코드를 1회 쓴다.
    - 질문이 우선이다: 질문 RPC 세션이 열려 있거나 busy() 가 참이면 question_active() 가 참이라 수집 요청은 쓰지 않는다.
    - 일반 RPC 허용 규칙(is_allowed)과 무관한 별도 동사다. 일반 호출로 Request* 를 실행할 수 없다는 점은 그대로다.
    """
    WINDOW = 3

    def __init__(self, bridge: "RpcBridge | None", write_window, busy=None):
        """write_window(start, count, record) → (written 슬롯 번호 목록, 오류 목록). busy() → 질문 처리 중이면 True."""
        self.bridge, self.write_window, self.busy = bridge, write_window, busy or (lambda: False)

    def question_active(self) -> bool:
        if self.bridge is not None:
            with self.bridge.lock:
                if self.bridge.sessions:
                    return True
        try:
            return bool(self.busy())
        except Exception:
            return True       # 판단할 수 없으면 질문이 있다고 보고 수집을 미룬다

    def reply(self, slot: int, record: dict) -> list:
        written, _errs = self.write_window(slot, self.WINDOW, record)
        return list(written)

