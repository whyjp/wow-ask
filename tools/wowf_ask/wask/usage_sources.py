"""구독 사용량 수집기(docs/36h 2절): 제공자별 파서(순수 함수)와 수집 어댑터. 표준 라이브러리만.

- claude.cli: 질의 중 stream-json 에 오는 `rate_limit_event`. 실행기·러너를 고치지 않고, 연결 계층이 질의에 넘기는 `popen` 이 돌려준 프로세스의
  `stdout` 을 줄 중계기(`TeeLines`)로 바꿔 그 줄만 읽는다. 원래 줄은 그대로 흘러가고 파서 오류는 밖으로 나가지 않는다.
- codex.cli: `codex app-server` 의 `account/rateLimits/read`(표준 입출력 JSON-RPC, 모델 호출 아님). 응답의 계정 id·플랜·크레딧은 읽는 즉시 버린다.
- gemini.agy: `agy usage --json`(모델 호출 아님). 응답의 대화 id·본문 문장은 버린다.
파서는 허용 키를 이름으로 골라 읽는다(나머지를 훑어 저장하지 않는다). 모르는 모양은 빈 목록이다.
"""
from __future__ import annotations

import json
import queue
import re
import threading
import time
from datetime import datetime, timezone

from wask import usage as U
from wask.executors import limits

CLAUDE_TYPES = {"five_hour": ("5h", None), "seven_day": ("week", None), "seven_day_opus": ("week_opus", "opus"),
                "seven_day_sonnet": ("week_sonnet", "sonnet")}      # 라벨이 확정된 종류의 id·범위(라벨은 usage.WINDOW_LABELS). 그 밖의 종류(`seven_day_overage_included`, `overage` 등)는 원문을 id·라벨로 쓴다. 플랜(Pro·Max 등)을 가정하지 않는다
CLAUDE_STATUS = {"allowed": "ok", "allowed_warning": "warn", "rejected": "full"}
EVENT_MARK = '"rate_limit_event"'
RESULT_MARK = '"result"'                 # result 줄(한도 문구 판정은 is_error 인 줄만)
RPC_TIMEOUT_S = 15.0
CMD_TIMEOUT_S = 20.0


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v else None


def _slug(s) -> str:
    return re.sub(r"[^A-Za-z0-9_.\-]+", "-", str(s or "")).strip("-")[:40]


# ------------------------------------------------------------------ claude
def _claude_window(wid: str, scope, d: dict, label=None) -> dict:
    status = CLAUDE_STATUS.get(d.get("status"))
    u = _num(d.get("utilization"))
    pct = U.pct_int(u * 100) if u is not None and u >= 0 else None      # 이 이벤트의 utilization 은 0~1 비율(한도를 넘으면 1 초과 → 100 으로 자른다)
    if pct is None and status == "full":
        pct = 100
    w = {"id": wid, "used_pct": pct, "resets_at": U.epoch_s(_num(d.get("resetsAt"))), "status": status, "scope": scope}
    if label:
        w["label"] = label
    return w


def _claude_kind(raw):
    """rateLimitType 값 → (창 id, 범위, 라벨). 모르는 종류는 원문을 id·라벨로 그대로 쓴다(버리지 않는다)."""
    if not isinstance(raw, str) or not raw.strip():
        return None
    known = CLAUDE_TYPES.get(raw)
    if known:
        return known[0], known[1], None
    wid = _slug(raw)
    return (wid, None, U.clean_label(raw)) if wid else None


def parse_claude_extra(ev):
    """추가 사용량을 쓰는 중인가(`isUsingOverage` 또는 `overageInUse`). 불리언 하나만 읽고 모르면 None."""
    info = ev.get("rate_limit_info") if isinstance(ev, dict) else None
    if not isinstance(info, dict):
        return None
    for k in ("isUsingOverage", "overageInUse"):
        if isinstance(info.get(k), bool):
            return info[k]
    return None


def parse_claude_event(ev) -> list:
    """`rate_limit_event` 줄(dict) → 창 목록. 이벤트 하나는 보통 창 하나(`rateLimitType`)다. 창별 맵은 `unifiedWindows`(Claude Code 2.1.340 의 실제 모양: 퍼센트는 여기 창 안에만 온다)와
    `windows` 두 이름을 읽는다. 맵의 창이 최상위와 같은 id 면 맵의 값이 이기되, 맵에 없는 항목(예: 상태)은 최상위 값으로 채운다."""
    info = ev.get("rate_limit_info") if isinstance(ev, dict) and ev.get("type") == "rate_limit_event" else None
    if not isinstance(info, dict):
        return []
    out: dict = {}
    top = _claude_kind(info.get("rateLimitType"))
    if top and any(k in info for k in ("utilization", "status")):
        out[top[0]] = _claude_window(top[0], top[1], info, top[2])
    items = []
    for name in ("windows", "unifiedWindows"):
        wm = info.get(name)
        if isinstance(wm, dict):
            items += [(k, v) for k, v in wm.items() if isinstance(v, dict)]
        elif isinstance(wm, list):
            items += [(v.get("rateLimitType") or v.get("type") or v.get("window"), v) for v in wm if isinstance(v, dict)]
    for key, d in items:
        k = _claude_kind(key)
        if k:
            w = _claude_window(k[0], k[1], d, k[2])
            prev = out.get(k[0])
            if prev:
                w = {**w, **{f: prev[f] for f in ("used_pct", "resets_at", "status") if w[f] is None and prev[f] is not None}}
            out[k[0]] = w
    return list(out.values())


class TeeLines:
    """텍스트 스트림을 감싸 줄을 그대로 흘리면서 `rate_limit_event` 줄만 `sink(창 목록, 추가 사용량 여부)` 에 넘긴다(sink 가 None 이면 넘기지 않는다).
    `on_limit` 이 있으면 한도 신호(`limits.from_claude_event`: rejected 이벤트, 오류 result 의 한도 문구)를 `on_limit(Limit)` 으로 넘긴다. 어떤 오류도 읽는 쪽에 번지지 않는다."""

    def __init__(self, stream, sink, on_limit=None):
        self._f = stream
        self._sink = sink
        self._on_limit = on_limit

    def _tap(self, line) -> None:
        try:
            if not isinstance(line, str):
                return
            ev = None
            if EVENT_MARK in line:
                ev = json.loads(line)
                ws = parse_claude_event(ev) if self._sink is not None else None
                if ws:
                    self._sink(ws, parse_claude_extra(ev))
            if self._on_limit is not None and (ev is not None or (RESULT_MARK in line and '"is_error"' in line)):
                ev = json.loads(line) if ev is None else ev
                lim = limits.from_claude_event(ev)
                if lim is not None:
                    self._on_limit(lim)
        except Exception:
            pass

    def __iter__(self):
        return self

    def __next__(self):
        line = next(self._f)
        self._tap(line)
        return line

    def readline(self, *a):
        line = self._f.readline(*a)
        self._tap(line)
        return line

    def __enter__(self):
        self._f.__enter__()
        return self

    def __exit__(self, *a):
        return self._f.__exit__(*a)

    def __getattr__(self, name):
        return getattr(self._f, name)


def wrap_popen(inner, sink, on_limit=None):
    """질의용 `popen` 을 감싼다: stream-json 인자로 띄운 프로세스의 stdout 만 중계기로 바꾼다. 인자·환경·반환 객체는 그대로."""
    def popen(cmd, *a, **kw):
        proc = inner(cmd, *a, **kw)
        try:
            if isinstance(cmd, (list, tuple)) and "stream-json" in [str(c) for c in cmd] and getattr(proc, "stdout", None) is not None:
                proc.stdout = TeeLines(proc.stdout, sink, on_limit)
        except Exception:
            pass
        return proc
    return popen


# ------------------------------------------------------------------ codex
def _codex_window(d, fallback_id: str):
    if not isinstance(d, dict):
        return None
    pct = U.pct_strict(_num(d.get("usedPercent")))        # 0~100 단위 고정(101 까지 허용, 그 밖은 다른 단위가 샌 값이라 버린다)
    if pct is None:
        return None
    mins = d.get("windowDurationMins")
    wid = U.minutes_id(mins) if isinstance(mins, int) else None
    return {"id": wid or fallback_id, "used_pct": pct, "resets_at": U.epoch_s(_num(d.get("resetsAt"))),
            "status": "full" if pct >= 100 else None, "scope": None}


def _codex_snapshot(snap, prefix: str = "", name=None, blocked=False) -> list:
    """RateLimitSnapshot → 창 목록(primary·secondary 가운데 있는 것만. 창 길이는 서비스가 알려 주는 대로). prefix 가 있으면 id·라벨에 버킷 이름을 붙인다.
    한도에 닿은 표시(`rateLimitReachedType`, 호출자가 넘기는 blocked)가 있으면 가장 많이 찬 창을 한도 도달로 올린다."""
    if not isinstance(snap, dict):
        return []
    out, seen = [], set()
    for key in ("primary", "secondary"):
        w = _codex_window(snap.get(key), key)
        if w is None:
            continue
        if prefix:
            lab = U.label_for(w)
            w["id"] = _slug(f"{prefix}.{w['id']}")
            w["label"] = U.clean_label(f"{name or prefix} {lab}")
        if w["id"] not in seen:
            seen.add(w["id"])
            out.append(w)
    if (blocked or isinstance(snap.get("rateLimitReachedType"), str)) and out:
        top = max(out, key=lambda w: w["used_pct"])
        top["status"] = "full"
    return out


def parse_codex_rate_limits(result) -> list:
    """`account/rateLimits/read` 의 result → 창 목록. 창 이름은 primary/secondary 가 아니라 `windowDurationMins` 로 정한다(표에 없는 길이는 N시간·N일).
    기본 버킷("codex", 없으면 단일 `rateLimits`)이 먼저고, 다른 버킷(`rateLimitsByLimitId`, 모델별 한도)은 버킷 이름을 붙여 뒤에 둔다.
    계정 id·플랜·크레딧은 읽지 않는다. `ordinaryUsageAllowed` 가 false 이면 기본 버킷에서 가장 많이 찬 창을 한도 도달로 본다."""
    if not isinstance(result, dict):
        return []
    by = result.get("rateLimitsByLimitId")
    by = by if isinstance(by, dict) else {}
    base = by.get("codex") if isinstance(by.get("codex"), dict) else result.get("rateLimits")
    out = _codex_snapshot(base, blocked=result.get("ordinaryUsageAllowed") is False)
    seen = {w["id"] for w in out}
    for lid, snap in by.items():
        if snap is base or lid == "codex" or not isinstance(snap, dict):
            continue
        for w in _codex_snapshot(snap, prefix=_slug(lid) or "limit", name=snap.get("limitName") if isinstance(snap.get("limitName"), str) else None):
            if w["id"] not in seen:
                seen.add(w["id"])
                out.append(w)
    return out[:U.MAX_WINDOWS]


class CodexCollector:
    """`codex app-server` 를 15초 제한으로 띄워 한도를 한 번 읽고 끝낸다. open_proc() 은 stdin·stdout 파이프의 Popen 비슷한 객체를 돌려준다."""
    kind = "command"

    def __init__(self, open_proc, timeout: float = RPC_TIMEOUT_S):
        self.open_proc = open_proc
        self.timeout = timeout

    def collect(self):
        proc = self.open_proc()
        if proc is None:
            return None
        q: queue.Queue = queue.Queue()

        def reader():
            try:
                for line in proc.stdout:
                    q.put(line)
            except Exception:
                pass
            q.put(None)
        threading.Thread(target=reader, daemon=True, name="wask-usage-codex-rd").start()
        end = time.monotonic() + self.timeout

        def send(o):
            proc.stdin.write(json.dumps(o) + "\n")
            proc.stdin.flush()

        def wait_for(rid):
            while True:
                left = end - time.monotonic()
                if left <= 0:
                    return None
                try:
                    line = q.get(timeout=left)
                except queue.Empty:
                    return None
                if line is None:
                    return None
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if isinstance(d, dict) and d.get("id") == rid:
                    return d
        try:
            send({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                  "params": {"clientInfo": {"name": "wask-usage", "title": None, "version": "0"}, "capabilities": None}})
            if wait_for(1) is None:
                return None
            send({"method": "initialized"})
            send({"jsonrpc": "2.0", "id": 2, "method": "account/rateLimits/read", "params": None})
            resp = wait_for(2)
            res = resp.get("result") if isinstance(resp, dict) else None
            ws = parse_codex_rate_limits(res)
            return ws or None
        except Exception:
            return None
        finally:
            for fn in (getattr(proc, "kill", None),):
                try:
                    if fn:
                        fn()
                except Exception:
                    pass
            for st in (getattr(proc, "stdin", None),):
                try:
                    if st:
                        st.close()
                except Exception:
                    pass


# ------------------------------------------------------------------ agy
def _iso_epoch(s):
    if not isinstance(s, str):
        return None
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        return U.epoch_s(d.timestamp())
    except ValueError:
        return None


def _pick(d: dict, *keys):
    for k in keys:
        if k in d:
            return d[k]
    return None


def _agy_kind(*texts) -> str | None:
    """버킷의 창 주기 문자열(window, bucket id, 이름)에서 창 id. 모르면 None."""
    t = " ".join(str(x).lower() for x in texts if isinstance(x, str))
    if re.search(r"five[-_ ]?hour|(?<![a-z0-9])5[-_ ]?h(?![a-z])|5시간", t):
        return "5h"
    if re.search(r"week", t):
        return "week"
    if re.search(r"month", t):
        return "month"
    if re.search(r"daily|(?<![a-z])day(?![a-z])", t):
        return "day"
    return None


def _agy_scope(group_name):
    """모델 묶음 이름 → 계열(지금 쓰는 모델의 묶음만 막대에 쓴다). 모르면 None."""
    t = group_name.lower() if isinstance(group_name, str) else ""
    if "gemini" in t:
        return "gemini"
    return "claude_gpt" if ("claude" in t or "gpt" in t) else None


def _agy_remaining(b: dict):
    r = _pick(b, "remaining_fraction", "remainingFraction")
    if r is None and isinstance(b.get("remaining"), dict):
        r = _pick(b["remaining"], "remaining_fraction", "remainingFraction", "value")
    return _num(r)


def parse_agy_usage(text) -> list:
    """`agy usage --json` 출력 → 창 목록. 값은 남은 비율(0~1)이고 사용률은 (1-남은 비율)*100 이다. 남은 비율이 없는 버킷은 사용량 모름(퍼센트 없음, 가득 찬 것으로 그리지 않는다).
    창 주기는 `window`·버킷 id·이름에서 알아낸다(플랜에 따라 5시간 창이 없을 수 있다). 버킷이 하나뿐이면 창 이름으로, 여럿이면 버킷 id 와 묶음 이름으로 나눈다."""
    try:
        d = json.loads(text) if isinstance(text, str) else None
    except ValueError:
        return []
    cmd = d.get("command") if isinstance(d, dict) else None
    data = cmd.get("data") if isinstance(cmd, dict) else None
    groups = data.get("groups") if isinstance(data, dict) else None
    if not isinstance(d, dict) or d.get("status") != "SUCCESS" or not isinstance(groups, list):
        return []
    buckets = []
    for g in groups:
        bs = g.get("buckets") if isinstance(g, dict) else None
        for b in bs if isinstance(bs, list) else []:
            if isinstance(b, dict) and not b.get("disabled"):
                buckets.append((_pick(g, "name", "displayName", "display_name"), b))
    out = []
    for gname, b in buckets:
        rem = _agy_remaining(b)
        pct = U.pct_int((1 - rem) * 100) if rem is not None and -0.01 <= rem <= 1.01 else None      # 남은 비율은 0~1 로 고정
        bid = _pick(b, "id", "bucketId", "bucket_id")
        win = _agy_kind(b.get("window"), bid, _pick(b, "name", "displayName", "display_name"))     # 버킷 이름("Five Hour Limit Remaining")도 주기를 알려 준다 [관찰 2026-12-09]
        if len(buckets) == 1 and win:
            wid, label = win, None
        else:
            wid = _slug(bid) or _slug(f"{_agy_scope(gname) or gname or 'bucket'}-{win or len(out)}")      # id 가 없으면 묶음과 주기로(두 묶음의 주간이 같은 id 가 되지 않게)
            label = U.clean_label(f"{gname or ''} {U.WINDOW_LABELS.get(win, '')}".strip()) if gname else None
        out.append({"id": wid, "used_pct": pct, "resets_at": _iso_epoch(_pick(b, "reset_time", "resetTime")),      # 1970-01-01(epoch 0, 미사용 묶음) → None
                    "status": "full" if pct is not None and pct >= 100 else None, "scope": _agy_scope(gname),
                    **({"label": label} if label else {})})
    return out[:U.MAX_WINDOWS]


class AgyCollector:
    """`agy usage --json` 를 한 번 돌린다. run() 은 (종료 코드, stdout) 을 돌려주는 함수(시험은 가짜를 준다)."""
    kind = "command"

    def __init__(self, run):
        self.run = run

    def collect(self):
        rc, out = self.run()
        if rc != 0:
            return None
        return parse_agy_usage(out) or None


class EventCollector:
    """claude.cli: 값은 질의 중에 줄 중계기가 넣는다(수집 명령 없음)."""
    kind = "event"


# ------------------------------------------------------------------ 런타임 연결
def default_collectors(rt) -> dict:
    """연결 계층의 찾기·자식 환경·Job Object 로 codex·agy 를 실행하는 수집기. claude.oauth 와 SIWC 는 없다(미지원)."""
    from wask.connect import routes

    def located(route_id):
        a = rt.auth(route_id)
        loc = getattr(a, "locator", None)
        return (loc.find() if loc is not None else None), getattr(a, "spawner", None)       # 그 경로의 인증 공급자가 가진 찾기·생성 래퍼(질의·상태 확인과 같은 규칙)

    def codex_open():
        loc, sp = located("codex.cli")
        if loc is None or sp is None or not getattr(loc, "query_ok", False):
            return None
        return sp.open_pipe(loc, ["app-server", "--stdio"])

    def agy_run():
        loc, sp = located("gemini.agy")
        if loc is None or sp is None or not getattr(loc, "query_ok", False):
            return 1, ""
        p = sp.probe(loc, ["usage", "--json"], timeout=CMD_TIMEOUT_S)
        return (p.returncode if p.returncode is not None else 1), p.stdout
    cols = {"claude.cli": EventCollector(), "codex.cli": CodexCollector(codex_open), "gemini.agy": AgyCollector(agy_run)}
    return {r: c for r, c in cols.items() if routes.get(r) is not None and not routes.adapter_missing(r)}
