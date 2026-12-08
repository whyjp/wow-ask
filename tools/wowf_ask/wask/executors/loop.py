"""ToolLoop·LoopExecutor(docs/36e 3.6): Messages 전송 위에서 도구 루프를 직접 돈다. 경로 서명 재료.

실행기 계약은 `wask.executors.base.Executor`(이 패키지는 연결 계층·하네스·도구 호스트 모듈을 import 하지 않는다).
runtime 은 `LoopExecutor.for_runtime(rt, *, route, model, proc_holder)` 로 실행기를 만들고 `claude_runner.ask(executor=…)` 에 넘긴다.
`for_runtime` 이 runtime 에서 받는 것(덕 타이핑): `rt.auth(route.id).credential_provider()` → `(credentials, refresh)`
(전송 계층의 인증 헤더 함수와 401 갱신 콜백), `rt.tool_host_factory(servers)`(도구 호스트). 어느 하나가 없으면
NotImplementedError 로 거절한다(runtime 이 unsupported_capability 로 끝낸다).

루프(`ToolLoop.run`):
1. 도구 호스트가 아는 도구와 `req.tools` 의 교집합만 모델에 보인다(웹 도구는 없다). 이벤트의 도구 이름은 정규 이름 `mcp__<서버>__<도구>`.
2. 구조화 답은 `StructuredOutput` 도구(입력 스키마 = `req.schema`)로 받는다. 검사 전에 원 스키마 기준으로 선택 속성의 null 을 지운다(`strip_nulls`).
   스키마 위반이면 `schema_reject` 를 내고 한 번 더 기회를 준다.
3. 한 응답의 도구 호출은 스레드(최대 4)로 병렬 실행한다. 인자가 객체로 풀리지 않으면 부르지 않고 도구 오류 본문을 돌려준다(`tool_args`). 이벤트는 모두 실행 스레드에서 차례로 낸다(`RunCollector` 계약).
4. 턴 상한을 직접 집행한다(마지막 턴은 답 도구를 강제). 넘으면 `final(is_error, subtype="error_max_turns")`.
5. 취소면 `final` 없이 `end="cancelled"`(하네스가 거부된 시도로 답을 확정했을 수 있다. 그 final 을 덮지 않는다).
6. 비용은 단가표(`claude_cli.PRICE_PER_MTOK`) 추정이다. `RunResult.extras` 에 `timing`·`estimate` 를 채운다.
HTTP 오류는 `final(is_error=True, subtype=<분류>)` 와 `RunResult("error", ErrorInfo("no_result", <분류>))` 로 끝난다. 429·529 이면 전송 계층이 정규화한
한도 신호(`limits.Limit`)를 `extras["timing"]["limit"]` 에 싣는다.
"""
from __future__ import annotations

import json
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import dataclass

from wask.executors import anthropic_messages as am
from wask.executors import limits
from wask.executors.base import Capabilities, ErrorInfo, RunResult
from wask.executors.claude_cli import ANSWER_TOOL, PRICE_PER_MTOK, reject_kind
from wask.executors.codex_cli import strip_nulls

DEFAULT_MAX_TURNS = 24          # req.max_turns 가 없을 때의 안전 상한(모델 요청 수)
TOOL_TIMEOUT_S = 18.0           # 도구 호출 하나의 한도(CLI 경로의 MCP_TOOL_TIMEOUT_MS 와 같은 값)
TOOL_WORKERS = 4
SCHEMA_RETRIES = 1              # 스키마 위반 뒤 다시 주는 기회
MAX_TOKENS = {"deep": 8192, "fast": 2048, "salvage": 4096, "verify": 1024, "judge": 2048}
ANSWER_OK_BODY = "Structured output provided successfully"
NUDGE = "StructuredOutput 도구로 답을 내라."
UNKNOWN_TOOL_BODY = "허용되지 않은 도구입니다."
BAD_ARGS_JSON_BODY = "도구 호출 실패: arguments JSON 파싱 실패. 인자를 JSON 객체로 다시 보낸다."
BAD_ARGS_TYPE_BODY = "도구 호출 실패: arguments 는 JSON 객체여야 한다."
ROUTE_ID = "claude_oauth"
CAPS = Capabilities(owns_tool_loop=False, structured="schema", partial=False, tool_events=True, web="none",
                    hard_isolation=True, cost="tokens")
USAGE_KEYS = ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")


@dataclass(frozen=True)
class ToolDef:
    """도구 호스트가 아는 도구 하나. name 은 정규 이름 `mcp__<서버>__<도구>`."""
    name: str
    description: str
    input_schema: dict


# ---------------------------------------------------------------- 구조화 답 스키마 검사(하네스 스키마가 쓰는 부분집합)
_TYPES = {"object": lambda v: isinstance(v, dict), "array": lambda v: isinstance(v, list), "string": lambda v: isinstance(v, str),
          "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
          "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
          "boolean": lambda v: isinstance(v, bool), "null": lambda v: v is None}


def schema_errors(value, schema, path: str = "") -> list:
    """(경로, 문구) 목록. 비면 통과. type·properties·required·additionalProperties·items·enum·min/maxItems·maxLength 만 본다."""
    if not isinstance(schema, dict):
        return []
    p = path or "/"
    t = schema.get("type")
    if t is not None:
        ts = t if isinstance(t, list) else [t]
        if not any(_TYPES.get(x, lambda _v: True)(value) for x in ts):
            return [(p, f"must be {'/'.join(map(str, ts))}")]
    out = []
    if "enum" in schema and value not in schema["enum"]:
        out.append((p, "must be equal to one of the allowed values"))
    if isinstance(value, dict):
        props = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
        for k in schema.get("required") or ():
            if k not in value:
                out.append((p, f"must have required property '{k}'"))
        for k, v in value.items():
            if k in props:
                out += schema_errors(v, props[k], f"{path}/{k}")
            elif schema.get("additionalProperties") is False:
                out.append((p, "must NOT have additional properties"))
    if isinstance(value, list):
        if isinstance(schema.get("maxItems"), int) and len(value) > schema["maxItems"]:
            out.append((p, f"must NOT have more than {schema['maxItems']} items"))
        if isinstance(schema.get("minItems"), int) and len(value) < schema["minItems"]:
            out.append((p, f"must NOT have fewer than {schema['minItems']} items"))
        if isinstance(schema.get("items"), dict):
            for i, v in enumerate(value):
                out += schema_errors(v, schema["items"], f"{path}/{i}")
    if isinstance(value, str) and isinstance(schema.get("maxLength"), int) and len(value) > schema["maxLength"]:
        out.append((p, f"must NOT be longer than {schema['maxLength']} characters"))
    return out


def reject_text(errs: list) -> str:
    """CLI 의 구조화 출력 거부 문구와 같은 모양(reject_kind 가 같은 종류·경로를 뽑는다)."""
    return "Output does not match required schema: " + ", ".join(f"{p}: {m}" for p, m in errs[:8])


# ---------------------------------------------------------------- 비용 추정(A-28)
class Usage:
    def __init__(self):
        self.msgs: list = []
        self.model = ""

    def add(self, usage: dict, model: str) -> None:
        self.model = model or self.model
        self.msgs.append({k: int(usage.get(k) or 0) if isinstance(usage.get(k), int) else 0 for k in USAGE_KEYS})

    def totals(self) -> dict:
        return {k: sum(m[k] for m in self.msgs) for k in USAGE_KEYS}

    def cost(self) -> float | None:
        price = next((p for name, p in PRICE_PER_MTOK.items() if self.model.startswith(name)), None)
        if price is None or not self.msgs:
            return None
        t, (pin, pout) = self.totals(), price
        usd = (t["input_tokens"] * pin + t["cache_creation_input_tokens"] * pin * 1.25
               + t["cache_read_input_tokens"] * pin * 0.1 + t["output_tokens"] * pout) / 1e6
        return round(usd, 6)


def tool_args(raw):
    """도구 호출 인자 → (객체, None) 또는 (None, 도구 오류 본문). 없음(None)은 빈 객체, 객체는 그대로, 문자열은 JSON 으로 풀어 객체일 때만 쓴다.
    풀 수 없거나 객체가 아니면 도구를 부르지 않고 그 본문을 도구 결과로 돌려준다(빈 객체로 바꿔 부르지 않는다)."""
    if raw is None:
        return {}, None
    if isinstance(raw, dict):
        return raw, None
    if isinstance(raw, str):
        try:
            v = json.loads(raw) if raw.strip() else {}
        except ValueError:
            return None, BAD_ARGS_JSON_BODY
        return (v, None) if isinstance(v, dict) else (None, BAD_ARGS_TYPE_BODY)
    return None, BAD_ARGS_TYPE_BODY


def _answer_input(v):
    """StructuredOutput 입력. 문자열로 온 JSON 객체는 풀어서 본다."""
    if isinstance(v, str):
        try:
            d = json.loads(v)
        except ValueError:
            return v
        return d if isinstance(d, dict) else v
    return v


class ToolLoop:
    def __init__(self, transport, host, *, model: str | None, clock=time.monotonic, tool_workers: int = TOOL_WORKERS):
        self.transport, self.host, self.model, self.clock = transport, host, model, clock
        self.tool_workers = tool_workers

    # ---- 이벤트 도우미
    def _final(self, emit, *, is_error: bool, subtype: str, data=None, text=None) -> None:
        emit({"type": "final", "is_error": is_error, "subtype": subtype, "data": data, "text": text,
              "cost_usd": self.usage.cost(), "ms": int((self.clock() - self.t0) * 1000), "turns": len(self.usage.msgs)})

    def _extras(self) -> dict:
        tot = self.usage.totals()
        timing = {"init_ms": None, "result_ms": self.result_ms, "first_out_ms": self.first_out_ms,
                  "msg_start_ms": list(self.msg_start_ms[:16]), "msgs": len(self.usage.msgs), "mcp": list(self.mcp),
                  "mcp_failed": sum(1 for m in self.mcp if m.get("status") != "connected"), "boot_stalled": False,
                  "http_ms": list(self.http_ms[:16]), "http_requests": self.transport.stats.get("requests", 0),
                  "http_retries": self.transport.stats.get("retries", 0),
                  "token_refreshed": self.transport.stats.get("refreshed", 0), "cost_estimated": True}
        if self.usage.msgs:
            timing["usage"] = tot
        return {"timing": timing, "estimate": {"cost_usd": self.usage.cost(), "turns": len(self.usage.msgs), "usage": tot}}

    def _result(self, end: str, err: str | None = None) -> RunResult:
        ex = self._extras()
        if err in am.QUERY_KINDS:
            ex["error_kind"] = err
        return RunResult(end, ErrorInfo("no_result", err) if err is not None else None, ex)

    # ---- 실행
    def run(self, req, emit, cancel) -> RunResult:
        self.t0 = self.clock()
        self.usage = Usage()
        self.first_out_ms = self.result_ms = None
        self.msg_start_ms, self.http_ms, self.mcp = [], [], []
        model = req.model or self.model or ""
        emit({"type": "mark", "name": "spawn"})
        try:
            defs = list(self.host.list_tools(req.mcp_servers))
        except Exception:
            defs = []
        info = getattr(self.host, "servers_info", None)
        if callable(info):
            try:
                self.mcp = [dict(x) for x in info()][:8]
            except Exception:
                self.mcp = []
        order = {n: i for i, n in enumerate(req.tools)}
        visible = sorted((d for d in defs if d.name in order), key=lambda d: order[d.name])
        known = {d.name for d in visible}
        api_tools = []
        for d in visible:
            api_tools.append({"name": d.name, "description": d.description or "", "input_schema": d.input_schema or {"type": "object"}})
        if req.schema is not None:
            api_tools.append({"name": ANSWER_TOOL, "description": "Deliver the final structured answer. Call this exactly once.",
                              "input_schema": req.schema})
        emit({"type": "session", "model": model, "n_tools": len(api_tools)})
        max_turns = req.max_turns if isinstance(req.max_turns, int) and req.max_turns > 0 else DEFAULT_MAX_TURNS
        max_tokens = MAX_TOKENS.get(req.tier, MAX_TOKENS["deep"])
        timeout = float(req.tool_timeout_s or TOOL_TIMEOUT_S)
        messages = [{"role": "user", "content": req.prompt}]
        schema_fail, nudged, force, batch_no = 0, False, False, 0
        pool = ThreadPoolExecutor(max_workers=self.tool_workers, thread_name_prefix="wask-tool")
        try:
            while True:
                if cancel.cancelled:
                    return self._result("cancelled")
                if len(self.usage.msgs) >= max_turns:
                    self._final(emit, is_error=True, subtype="error_max_turns")
                    return self._result("completed")
                cost = self.usage.cost()
                if req.budget_usd is not None and cost is not None and cost >= float(req.budget_usd):
                    self._final(emit, is_error=True, subtype="error_max_budget_usd")
                    return self._result("completed")
                last = len(self.usage.msgs) == max_turns - 1
                choice = {"type": "tool", "name": ANSWER_TOOL} if req.schema is not None and (force or last) else None
                self.msg_start_ms.append(int((self.clock() - self.t0) * 1000))
                try:
                    reply = self.transport.create(messages=messages, system=req.system, tools=api_tools, model=model,
                                                  max_tokens=max_tokens, tool_choice=choice, cancel=cancel)
                except am.TransportError as e:
                    if cancel.cancelled or e.kind == am.CANCELLED:
                        return self._result("cancelled")
                    self._final(emit, is_error=True, subtype=e.kind)
                    res = self._result("error", e.kind)
                    limits.attach(res.extras, getattr(e, "limit", None))      # 429·529 의 사유·리셋 시각(헤더 값 원문은 싣지 않는다)
                    return res
                if cancel.cancelled:
                    return self._result("cancelled")
                self.usage.add(reply.usage, reply.model)
                self.http_ms.append(reply.http_ms)
                if self.first_out_ms is None:
                    self.first_out_ms = int((self.clock() - self.t0) * 1000)
                    emit({"type": "mark", "name": "first_output"})
                messages.append({"role": "assistant", "content": reply.content})
                calls, answers = [], []
                for b in reply.content:
                    if not isinstance(b, dict):
                        continue
                    k = b.get("type")
                    if k == "text":
                        emit({"type": "text", "text": b.get("text", "")})
                    elif k in ("thinking", "redacted_thinking"):
                        emit({"type": "thinking"})
                    elif k == "tool_use":
                        (answers if b.get("name") == ANSWER_TOOL and req.schema is not None else calls).append(b)
                if not calls and not answers:
                    if req.schema is None:
                        text = "".join(str(b.get("text", "")) for b in reply.content if isinstance(b, dict) and b.get("type") == "text")
                        self.result_ms = int((self.clock() - self.t0) * 1000)
                        self._final(emit, is_error=False, subtype="success", text=text)
                        return self._result("completed")
                    if nudged:
                        self._final(emit, is_error=True, subtype="error_no_structured_output")
                        return self._result("completed")
                    nudged = force = True
                    messages.append({"role": "user", "content": NUDGE})
                    continue
                results: dict = {}
                for i, b in enumerate(answers):
                    tid = str(b.get("id"))
                    # strict 변환 스키마(선택 속성을 널 허용으로 바꾼 꼴)로 낸 답의 null 은 원 스키마 기준으로 지운 뒤 검사한다(codex 경로와 같은 규칙)
                    inp = strip_nulls(_answer_input(b.get("input")), req.schema)
                    emit({"type": "mark", "name": "compose_start"})
                    emit({"type": "tool_start", "id": tid, "name": ANSWER_TOOL, "input": inp, "batch": None, "answer": True})
                    errs = schema_errors(inp, req.schema) if i == 0 else [("/", "must be called once")]
                    if not errs:
                        emit({"type": "tool_end", "id": tid, "name": ANSWER_TOOL, "ok": True, "body": ANSWER_OK_BODY,
                              "body_kind": "full", "answer": True})
                        self.result_ms = int((self.clock() - self.t0) * 1000)
                        self._final(emit, is_error=False, subtype="success", data=inp)
                        return self._result("completed")
                    msg = reject_text(errs)
                    emit({"type": "schema_reject", "id": tid, "kind": reject_kind(msg), "input": inp})
                    if cancel.cancelled:          # 하네스가 거부된 시도로 답을 확정했다
                        return self._result("cancelled")
                    emit({"type": "tool_end", "id": tid, "name": ANSWER_TOOL, "ok": False, "body": msg, "body_kind": "full",
                          "answer": True})
                    results[tid] = (False, msg)
                if answers:
                    schema_fail += 1
                    if schema_fail > SCHEMA_RETRIES:
                        self._final(emit, is_error=True, subtype="error_max_structured_output_retries")
                        return self._result("completed")
                    force = True
                if calls:
                    batch_no += 1
                    futs = {}
                    for b in calls:
                        tid, name = str(b.get("id")), str(b.get("name") or "")
                        emit({"type": "tool_start", "id": tid, "name": name, "input": b.get("input"), "batch": batch_no,
                              "answer": False})
                        args, bad = tool_args(b.get("input"))
                        if name not in known:
                            f = pool.submit(lambda: (False, UNKNOWN_TOOL_BODY))
                        elif bad is not None:
                            f = pool.submit(lambda bad=bad: (False, bad))
                        else:
                            f = pool.submit(self._call, name, args, timeout)
                        futs[f] = (tid, name)
                    pending = set(futs)
                    while pending:
                        done, pending = wait(pending, timeout=0.1, return_when=FIRST_COMPLETED)
                        for f in done:
                            tid, name = futs[f]
                            try:
                                ok, body = f.result()
                            except Exception as e:
                                ok, body = False, f"도구 호출 실패({type(e).__name__})"
                            results[tid] = (bool(ok), str(body if body is not None else ""))
                            emit({"type": "tool_end", "id": tid, "name": name, "ok": bool(ok), "body": results[tid][1],
                                  "body_kind": "full", "answer": False})
                        if cancel.cancelled:
                            return self._result("cancelled")
                blocks = []
                for b in reply.content:
                    if isinstance(b, dict) and b.get("type") == "tool_use":
                        ok, body = results.get(str(b.get("id")), (False, UNKNOWN_TOOL_BODY))
                        r = {"type": "tool_result", "tool_use_id": b.get("id"), "content": body}
                        if not ok:
                            r["is_error"] = True
                        blocks.append(r)
                messages.append({"role": "user", "content": blocks})
        finally:
            pool.shutdown(wait=False, cancel_futures=True)

    def _call(self, name: str, args: dict, timeout: float):
        return self.host.call(name, args, timeout)


class _RunHandle:
    """proc_holder 항목: 서비스가 다른 경로가 먼저 끝났을 때 kill() 로 이 실행을 끊는다."""

    def __init__(self, cancel):
        self.cancel = cancel

    def kill(self):
        self.cancel.cancel("killed")


class LoopExecutor:
    """route_id·caps 는 생성자 인자다(기본은 claude.oauth 의 값). 같은 루프를 다른 전송·경로가 쓰면 그 값을 넣는다."""

    def __init__(self, transport, tool_host_factory, *, model: str | None = None, clock=time.monotonic,
                 proc_holder: list | None = None, route_id: str = ROUTE_ID, caps: Capabilities = CAPS):
        self.route_id = route_id
        self.caps = caps
        self.transport = transport
        self.tool_host_factory = tool_host_factory      # servers(McpServer 튜플) → 도구 호스트(list_tools, call, close)
        self.model = model
        self.clock = clock
        self.proc_holder = proc_holder

    def run(self, req, emit, cancel) -> RunResult:
        if self.proc_holder is not None:
            self.proc_holder.append(_RunHandle(cancel))
        host = self.tool_host_factory(req.mcp_servers)
        try:
            return ToolLoop(self.transport, host, model=self.model, clock=self.clock).run(req, emit, cancel)
        finally:
            close = getattr(host, "close", None)
            if callable(close):
                try:
                    close()
                except Exception:
                    pass

    @classmethod
    def for_runtime(cls, rt, *, route, model, proc_holder=None):
        factory = getattr(rt, "tool_host_factory", None)
        try:
            provider = getattr(rt.auth(route.id), "credential_provider", None)
        except Exception:
            provider = None
        if not callable(factory) or not callable(provider):
            raise NotImplementedError("credential provider or tool host unavailable")
        try:
            credentials, refresh = provider()
        except Exception:                     # 공급자 내부 값이 메시지로 새지 않게 원인을 버린다. 실행은 auth_required 로 끝난다
            credentials, refresh = _no_credentials, None
        if not callable(credentials):
            credentials, refresh = _no_credentials, None
        return cls(am.MessagesTransport(credentials, refresh), factory, model=model, proc_holder=proc_holder)


def _no_credentials():
    raise RuntimeError("credentials unavailable")
