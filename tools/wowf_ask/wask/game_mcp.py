"""계약 18.3: 에이전트용 MCP 서버 `wowgame` (stdio, 줄 단위 JSON-RPC 2.0).

    python -X utf8 -m wask.game_mcp --rpc-dir data/ask/rpc/<qid> --catalog data/ask/api/catalog.json
        [--max-rounds 2] [--max-calls 24] [--timeout 15]

네트워크를 쓰지 않는다. 읽는 것은 카탈로그 파일과 --rpc-dir 폴더뿐이고, 쓰는 것은 --rpc-dir 안의
`c<번호>.req.json` 뿐이다. 응답 `c<번호>.res.json`은 서비스(B)가 쓴다. 형식은 GAME_MCP.md.
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys
import time
from pathlib import Path

import wask.api_catalog as ac  # noqa: E402

PROTOCOL = "2025-03-26"
SERVER_INFO = {"name": "wowgame", "version": "0.0.1"}
MAX_BATCH = 12
MAX_BODY = 12 * 1024  # 도구 결과 본문 한도(UTF-8 바이트)
POLL = 0.05
CALLID_RE = re.compile(r"^c[1-9][0-9]{0,5}$")
REQ_RE = re.compile(r"^(c[1-9][0-9]{0,5})\.req\.json$")

LATENCY_NOTE = ("게임 호출은 애드온이 다음 폴링 때 실행하므로 캐시 적중이 아니면 한 번에 3~8초 걸린다. "
                "질문 하나당 최대 2라운드, 호출 24개까지이며 wow_call 한 번도 1라운드를 쓴다. "
                "필요한 호출을 미리 정해 wow_batch 한 번으로 묶어라. "
                "결과는 서비스가 프로필에 캐시한다(ttl 초, 기본은 분류별 static 1일, character 5분, volatile 0).")

# 위치 인자 하나의 모양(api_catalog.is_allowed 가 받는 값). items 없는 array 는 OpenAI·Gemini 함수 선언이 거부하므로 채운다
ARG_ITEM = {"anyOf": [{"type": "string"}, {"type": "number"}, {"type": "boolean"}, {"type": "null"},
                      {"type": "array", "items": {"type": "number"}}]}

# 도구 주석(MCP tools/list 의 annotations). 모델에 가는 도구 정의(TOOLS)와 따로 두고 tools/list 응답에만 붙인다(프롬프트 해시 불변).
# 판정과 근거는 docs/36a 6.3 표. 표에 없는 도구는 ANN_READ(읽기 전용, 파괴 없음, 같은 인자면 같은 결과, 이 PC 밖과 통신 없음)
ANN_READ = {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False}
_ANN_GAME = {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False, "openWorldHint": True}   # 게임 클라이언트에서 실행, 라운드·호출 한도를 쓴다
ANNOTATIONS = {"wow_call": _ANN_GAME, "wow_batch": _ANN_GAME}

TOOLS = [
    {"name": "wow_api_search",
     "description": "WoW 클라이언트 공식 API 카탈로그에서 호출이 허용된 읽기 전용 함수를 이름·설명 키워드로 찾는다. "
                    "게임 안의 현재 값을 알아야 하는데 어떤 함수를 불러야 할지 모를 때 먼저 쓴다. 게임 호출이 아니라서 "
                    "즉시 답하고 한도를 쓰지 않는다. 결과는 한 줄 서명(예: C_QuestLog.GetInfo(questLogIndex) → info).",
     "inputSchema": {"type": "object", "properties": {
         "query": {"type": "string", "description": "영어 키워드(예: quest waypoint, quest location, map position, currency)"},
         "namespace": {"type": "string", "description": "네임스페이스 제한(예: C_Map). 전역 함수는 빈 문자열"},
         "limit": {"type": "integer", "minimum": 1, "maximum": 20}},
         "required": ["query"]}},
    {"name": "wow_api_info",
     "description": "함수 하나의 인자·반환 필드(문서 값, 구조체는 필드까지), 호출 가능 여부와 거부 이유, 캐시 분류를 보여준다. "
                    "즉시 답하고 한도를 쓰지 않는다. wow_call/wow_batch 전에 인자 순서를 확인할 때 쓴다.",
     "inputSchema": {"type": "object", "properties": {
         "api": {"type": "string", "description": "C_Map.GetMapInfo 또는 전역 함수 이름"}},
         "required": ["api"]}},
    {"name": "wow_call",
     "description": "게임 API 하나를 플레이어의 게임 클라이언트에서 실행해 결과를 받는다. " + LATENCY_NOTE +
                    " 호출이 여러 개면 이 도구 대신 wow_batch를 써라. 자기 캐릭터('player','pet')만 유닛 인자로 쓸 수 있고 "
                    "다른 플레이어·대상 정보, 이름, 채팅, 길드, 우편, 경매는 거부된다. 전투 중이면 err=combat.",
     "inputSchema": {"type": "object", "properties": {
         "api": {"type": "string"},
         "args": {"type": "array", "items": ARG_ITEM, "description": "위치 인자. 문자열(80자), 숫자, 불리언, null, 숫자 배열(20개)만"},
         "ttl": {"type": "integer", "minimum": 0, "description": "캐시 허용 초. 0이면 캐시 안 씀"}},
         "required": ["api"]}},
    {"name": "wow_batch",
     "description": "게임 API 최대 12개를 한 번(1라운드)에 묶어 실행한다. 가장 권장하는 게임 조회 방법이다. " + LATENCY_NOTE +
                    " 허용 규칙에 걸린 항목은 실행하지 않고 그 항목만 오류로 돌려준다.",
     "inputSchema": {"type": "object", "properties": {
         "calls": {"type": "array", "maxItems": MAX_BATCH, "items": {"type": "object", "properties": {
             "api": {"type": "string"}, "args": {"type": "array", "items": ARG_ITEM}, "ttl": {"type": "integer", "minimum": 0}},
             "required": ["api"]}}},
         "required": ["calls"]}},
]


class ToolError(Exception):
    pass


def safe_call_path(rpc_dir: Path, callid: str, suffix: str) -> Path:
    """callid는 c<번호>만. 결과 경로가 rpc_dir 바로 아래가 아니면 거부."""
    if not isinstance(callid, str) or not CALLID_RE.match(callid) or suffix not in (".req.json", ".res.json"):
        raise ToolError("bad_callid")
    p = (rpc_dir / (callid + suffix)).resolve()
    if p.parent != rpc_dir.resolve():
        raise ToolError("bad_callid")
    return p


def _dumps(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def fit_data(data, budget: int):
    """data를 JSON 텍스트 budget 바이트 이하로. 넘으면 잘린 JSON 텍스트 문자열과 trunc=True."""
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    raw = text.encode("utf-8")
    if len(raw) <= budget:
        return data, False
    cut = max(0, budget)
    while True:  # 다시 JSON 문자열로 감쌀 때의 이스케이프(\" 등)까지 budget 안에 들도록 줄인다
        s = raw[:cut].decode("utf-8", "ignore")
        over = len(json.dumps(s, ensure_ascii=False).encode("utf-8")) - budget
        if over <= 0 or cut == 0:
            return s, True
        cut = max(0, cut - over)


class GameServer:
    def __init__(self, rpc_dir, catalog_path=None, max_rounds=2, max_calls=24, timeout=15.0):
        self.rpc_dir = Path(rpc_dir).resolve()
        self.rpc_dir.mkdir(parents=True, exist_ok=True)
        self.catalog_path = catalog_path
        self.max_rounds, self.max_calls, self.timeout = int(max_rounds), int(max_calls), float(timeout)
        # 서버가 재시작돼도 같은 질의 폴더의 사용량을 이어서 센다
        self.rounds, self.calls, self.next_id = 0, 0, 1
        for f in self.rpc_dir.iterdir():
            m = REQ_RE.match(f.name)
            if not m:
                continue
            n = int(m.group(1)[1:])
            self.next_id = max(self.next_id, n + 1)
            self.calls += 1
            try:
                self.rounds = max(self.rounds, int(json.loads(f.read_text(encoding="utf-8")).get("round", 0)))
            except (OSError, ValueError, AttributeError):
                pass

    # -- 카탈로그
    def catalog(self):
        if not self.catalog_path:
            return None
        try:
            return ac.load_catalog(self.catalog_path)
        except (OSError, ValueError):
            return None

    def entry(self, api):
        cat = self.catalog()
        return cat["_index"].get(api) if cat and isinstance(api, str) else None

    # -- 도구
    def t_search(self, a):
        cat = self.catalog()
        if cat is None:
            raise ToolError("catalog_missing: api_catalog.py build 필요")
        q = a.get("query")
        if not isinstance(q, str):
            raise ToolError("query는 문자열")
        ns = a.get("namespace")
        res = ac.search(q, ns if isinstance(ns, str) and ns else None, a.get("limit") or 20, cat)
        return {"count": len(res), "results": [{"sig": r["sig"], "doc": r["doc"], "ttl_class": r["ttl_class"]}
                                               for r in res]}

    def t_info(self, a):
        api = a.get("api")
        e = self.entry(api)
        ok, why = ac.is_allowed(api, e)
        if not e:
            return {"api": api, "in_catalog": False, "allowed": ok, "reason": why,
                    "note": "카탈로그에 없는 함수다(클라이언트 고유일 수 있음). 인자 정보 없음"}
        tables = (self.catalog() or {}).get("tables", {})

        def expand(fields):
            out = []
            for f in fields:
                g = dict(f)
                t = tables.get(f.get("inner") or f.get("type"))
                if t and t.get("type") == "Structure":
                    g["fields"] = t.get("fields", [])
                out.append(g)
            return out
        return {"api": e["full"], "in_catalog": True, "sig": ac.signature(e), "allowed": ok, "reason": why,
                "ttl_class": e["ttl_class"], "default_ttl": ac.TTL_SECONDS[e["ttl_class"]],
                "args": expand(e.get("args", [])), "returns": expand(e.get("returns", [])),
                "flags": e.get("flags", {}), "doc": e.get("doc", "")}

    def t_call(self, a):
        res = self.run_batch([{"api": a.get("api"), "args": a.get("args"), "ttl": a.get("ttl")}])
        r = res["results"][0]
        r.update({k: res[k] for k in ("round", "rounds_left", "calls_left")})
        return r

    def t_batch(self, a):
        calls = a.get("calls")
        if not isinstance(calls, list) or not calls:
            raise ToolError("calls는 비어 있지 않은 배열")
        if len(calls) > MAX_BATCH:
            raise ToolError(f"batch_too_large: 최대 {MAX_BATCH}개")
        return self.run_batch(calls)

    # -- 실행
    def _prepare(self, c):
        if not isinstance(c, dict):
            return None, "badargs"
        api, args, ttl = c.get("api"), c.get("args"), c.get("ttl")
        if args is None:
            args = []
        if not isinstance(args, list):
            return None, "badargs:args_not_list"
        e = self.entry(api)
        ok, why = ac.is_allowed(api, e, args)
        if not ok:
            return None, "denied:" + why
        if ttl is None:
            ttl = ac.TTL_SECONDS[e["ttl_class"]] if e else 0
        if isinstance(ttl, bool) or not isinstance(ttl, (int, float)):
            return None, "badargs:ttl"
        ttl = int(max(0, min(ttl, 86400)))
        return {"api": api, "args": args, "ttl": ttl}, None

    def run_batch(self, calls):
        prepared = [self._prepare(c) for c in calls]
        n_ok = sum(1 for p, _ in prepared if p)
        if n_ok:
            if self.rounds + 1 > self.max_rounds:
                raise ToolError(f"rounds_exceeded: 질문당 {self.max_rounds}라운드 한도를 다 썼다. 지금까지의 정보로 답하라")
            if self.calls + n_ok > self.max_calls:
                raise ToolError(f"calls_exceeded: 질문당 호출 {self.max_calls}개 중 {self.max_calls - self.calls}개 남음")
        results, pending = [], {}
        rnd = None
        if n_ok:
            self.rounds += 1
            rnd = self.rounds
            batch_id = f"b{rnd}"
        for (p, err), c in zip(prepared, calls):
            api = c.get("api") if isinstance(c, dict) else None
            if not p:
                results.append({"api": api, "ok": False, "err": err})
                continue
            cid = f"c{self.next_id}"
            self.next_id += 1
            self.calls += 1
            req = {"id": cid, "api": p["api"], "args": p["args"], "ttl": p["ttl"], "round": rnd, "batch_id": batch_id}
            path = safe_call_path(self.rpc_dir, cid, ".req.json")
            tmp = path.with_name(path.name + ".tmp")
            tmp.write_text(json.dumps(req, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, path)
            r = {"id": cid, "api": p["api"], "args": p["args"]}  # 인자 반향: 결과를 questID 등과 짝짓는다(계약 21)
            results.append(r)
            pending[cid] = r
        deadline = time.monotonic() + self.timeout
        while pending:
            for cid in list(pending):
                got = self._read_res(cid)
                if got is not None:
                    pending.pop(cid).update(got)
            if not pending or time.monotonic() >= deadline:
                break
            time.sleep(POLL)
        for r in pending.values():
            r.update({"ok": False, "err": "timeout"})
        out = {"round": rnd, "rounds_left": self.max_rounds - self.rounds,
               "calls_left": self.max_calls - self.calls, "results": results}
        with_data = [r for r in results if "data" in r]
        if with_data and len(_dumps(out).encode("utf-8")) > MAX_BODY - 120:
            # 봉투(데이터 외 부분, trunc 표시 포함) 크기를 실제로 재서 남는 바이트를 데이터 항목에 나눈다
            saved = [(r.pop("data"), r.get("trunc", False)) for r in with_data]
            for r in with_data:
                r["data"], r["trunc"] = "", True
            envelope = len(_dumps(out).encode("utf-8")) - 2 * len(with_data)  # 빈 문자열 "" 몫 제외
            budget = max(0, (MAX_BODY - 120 - envelope) // len(with_data))  # 120: wow_call이 붙이는 필드 여유
            for r, (d, was_trunc) in zip(with_data, saved):
                r["data"], tr = fit_data(d, budget)
                if not (tr or was_trunc):
                    r.pop("trunc")
        return out

    def _read_res(self, cid):
        path = safe_call_path(self.rpc_dir, cid, ".res.json")
        try:
            d = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        except (OSError, ValueError):  # 쓰는 중(PermissionError, 잘린 JSON)
            return None
        if not isinstance(d, dict) or d.get("id") != cid:
            return {"ok": False, "err": "bad_response"}
        out = {"ok": bool(d.get("ok")), "ms": d.get("ms"), "cached": bool(d.get("cached", False))}
        if out["ok"]:
            out["data"] = d.get("data")
        else:
            out["err"] = str(d.get("err") or "error")[:200]
        if d.get("trunc"):
            out["trunc"] = True
        return out

    # -- JSON-RPC
    HANDLERS = {"wow_api_search": "t_search", "wow_api_info": "t_info", "wow_call": "t_call", "wow_batch": "t_batch"}

    def handle(self, msg):
        if not isinstance(msg, dict):
            return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "invalid request"}}
        mid, method = msg.get("id"), msg.get("method")
        if "id" not in msg:  # 알림(notifications/initialized 등)
            return None
        if method == "initialize":
            return self._ok(mid, {"protocolVersion": PROTOCOL, "capabilities": {"tools": {}},
                                  "serverInfo": SERVER_INFO})
        if method == "ping":
            return self._ok(mid, {})
        if method == "tools/list":
            return self._ok(mid, {"tools": [{**t, "annotations": ANNOTATIONS.get(t["name"], ANN_READ)} for t in TOOLS]})
        if method == "tools/call":
            params = msg.get("params") or {}
            name, args = params.get("name"), params.get("arguments") or {}
            if name not in self.HANDLERS:
                return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32602, "message": f"unknown tool {name}"}}
            if not isinstance(args, dict):
                return self._ok(mid, self._content({"error": "arguments는 객체"}, True))
            args = {k: v for k, v in args.items() if v is not None}   # 선택 인자의 null 은 미지정으로 받는다(엄격 함수 도구는 선택 인자를 null 로 채운다)
            try:
                out = getattr(self, self.HANDLERS[name])(args)
                return self._ok(mid, self._content(out, False))
            except ToolError as ex:
                return self._ok(mid, self._content({"error": str(ex)}, True))
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"method not found: {method}"}}

    @staticmethod
    def _ok(mid, result):
        return {"jsonrpc": "2.0", "id": mid, "result": result}

    @staticmethod
    def _content(obj, is_error):
        text = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
        b = text.encode("utf-8")
        if len(b) > MAX_BODY:  # 마지막 안전망
            text = json.dumps({"trunc": True, "text": b[:MAX_BODY - 200].decode("utf-8", "ignore")}, ensure_ascii=False)
        return {"content": [{"type": "text", "text": text}], "isError": is_error}


def serve(server: GameServer, stdin, stdout):
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}
        else:
            resp = server.handle(msg)
        if resp is not None:
            stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            stdout.flush()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="wowgame MCP 서버 (계약 18.3)")
    ap.add_argument("--rpc-dir", required=True)
    ap.add_argument("--catalog", default=str(ac.DEFAULT_CATALOG))
    ap.add_argument("--max-rounds", type=int, default=2)
    ap.add_argument("--max-calls", type=int, default=24)
    ap.add_argument("--timeout", type=float, default=15.0)
    a = ap.parse_args(argv)
    stdin = io.TextIOWrapper(sys.stdin.buffer, encoding="utf-8", errors="replace")
    stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", newline="\n")
    serve(GameServer(a.rpc_dir, a.catalog, a.max_rounds, a.max_calls, a.timeout), stdin, stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
