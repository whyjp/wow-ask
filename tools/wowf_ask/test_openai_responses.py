"""openai.siwc 실행기(docs/36g 6절 W1·W2·W5): Responses 전송 계층, SiwcLoopExecutor, WebFetch 별칭.

모의 Responses 서버(testdata/mock_responses.py, 127.0.0.1 임시 포트)와 가짜 credential provider 로만 돈다.
네트워크 가드(testdata/net_guard.py)가 루프백 밖 이름 해석·접속을 막는다(실제 OpenAI 호출 0회의 근거).
"""
import json
import os
import sys
import threading
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "testdata"))

import net_guard  # noqa: E402
from wask.executors import anthropic_messages as am  # noqa: E402
from wask.executors import loop as lp  # noqa: E402
from wask.executors import openai_responses as orr  # noqa: E402
from wask.executors.base import CancelToken, McpServer, RunRequest  # noqa: E402
from mock_responses import (MockResponses, call_item, completed, failed, incomplete, msg_item,  # noqa: E402
                            reasoning_item)

ANSWER = {"lines": ["첫 줄", "둘째 줄"], "conf": "mid"}
SCHEMA = {"type": "object", "properties": {"lines": {"type": "array", "items": {"type": "string"}},
                                           "conf": {"type": "string", "enum": ["high", "mid", "low"]},
                                           "src": {"type": "string"}}, "required": ["lines", "conf"]}
TOOL = "mcp__wowlocal__local_search"


def setUpModule():
    net_guard.install()


def tearDownModule():
    net_guard.uninstall()


class FakeCreds:
    def __init__(self, tokens=("tok-A", "tok-B")):
        self.tokens = list(tokens)
        self.cur = self.tokens.pop(0)
        self.refresh_calls = 0

    def credentials(self):
        return {"Authorization": f"Bearer {self.cur}"}

    def refresh(self):
        self.refresh_calls += 1
        if not self.tokens:
            return False
        self.cur = self.tokens.pop(0)
        return True


def transport(m, creds=None, **kw):
    c = creds or FakeCreds()
    return orr.ResponsesTransport(c.credentials, c.refresh, origin=m.origin, allowed_origins=(m.origin,), sleep=lambda s: None, **kw)


def create(tr, messages=None, tools=(), choice=None, cancel=None):
    return tr.create(messages=messages or [{"role": "user", "content": "질문"}], system="SYS-하네스", tools=list(tools),
                     model="gpt-test-sol", max_tokens=999, tool_choice=choice, cancel=cancel)


API_TOOLS = [{"name": TOOL, "description": "로컬 찾기", "input_schema": {"type": "object", "properties": {"q": {"type": "string"}}}},
             {"name": "StructuredOutput", "description": "답", "input_schema": SCHEMA}]


class FakeHost:
    def __init__(self, fns=None):
        self.fns = fns or {}
        self.calls, self.servers, self.closed = [], None, False

    def list_tools(self, servers):
        self.servers = tuple(servers)
        return [lp.ToolDef(n, f"desc {n}", {"type": "object", "properties": {"q": {"type": "string"}}}) for n in self.fns]

    def call(self, name, args, timeout):
        self.calls.append((name, args))
        return self.fns[name](args)

    def close(self):
        self.closed = True


def make_req(tools=(TOOL,), schema=SCHEMA, **kw):
    return RunRequest(system="SYS-하네스", prompt="질문", tools=tuple(tools), schema=schema, model="gpt-test-sol", tier="deep", **kw)


def run_exec(m, req, host=None, creds=None, web_mcp=None, cancel=None):
    evs = []
    tr = transport(m, creds)
    host = host or FakeHost({TOOL: lambda a: (True, json.dumps({"hit": a.get("q")}))})
    ex = orr.SiwcLoopExecutor(tr, lambda servers: host, model="gpt-test-sol", web_mcp=web_mcp)
    res = ex.run(req, evs.append, cancel or CancelToken())
    return res, evs, host


class BodyShapeTest(unittest.TestCase):
    def test_required_fields_and_no_unsupported(self):
        with MockResponses([{"events": completed(msg_item("ok"))}]) as m:
            r = create(transport(m), tools=API_TOOLS)
            hdr, body, path = m.requests[0]
        self.assertEqual(path, orr.RESPONSES_PATH)
        self.assertEqual(hdr["authorization"], "Bearer tok-A")
        self.assertEqual(hdr["accept"], "text/event-stream")
        self.assertIs(body["store"], False)
        self.assertIs(body["stream"], True)
        self.assertEqual(body["include"], ["reasoning.encrypted_content"])
        self.assertEqual(body["instructions"], "SYS-하네스")
        for f in orr.UNSUPPORTED_FIELDS:
            self.assertNotIn(f, body)
        self.assertNotIn("tool_choice", body)
        self.assertNotIn("reasoning", body)
        self.assertFalse(any(isinstance(x, dict) and x.get("role") == "system" for x in body["input"]))
        self.assertEqual(body["input"], [{"type": "message", "role": "user", "content": "질문"}])
        ns = body["tools"]
        self.assertEqual([t["type"] for t in ns], ["namespace"])
        fns = ns[0]["tools"]
        self.assertEqual([f["name"] for f in fns], [TOOL, "StructuredOutput"])
        self.assertIs(fns[0]["strict"], False)
        self.assertEqual(fns[0]["parameters"], API_TOOLS[0]["input_schema"])      # 도구 스키마는 원본 그대로
        self.assertIs(fns[1]["strict"], True)
        self.assertEqual(fns[1]["parameters"]["required"], ["lines", "conf", "src"])  # 답 스키마만 엄격 변환
        self.assertEqual(r.content[0]["text"], "ok")

    def test_effort_and_modes(self):
        with MockResponses([{"events": completed(msg_item("ok"))}] * 3) as m:
            create(transport(m, effort="high", config=orr.WireConfig(system="developer", tools="additional_tools")), tools=API_TOOLS)
            create(transport(m, config=orr.WireConfig(tools="flat")), tools=API_TOOLS)
            create(transport(m, config=orr.WireConfig(prompt_cache_key=True)), tools=API_TOOLS)
            b1, b2, b3 = (b for _h, b, _p in m.requests)
        self.assertEqual(b1["reasoning"], {"effort": "high"})
        self.assertNotIn("instructions", b1)
        self.assertNotIn("tools", b1)
        self.assertEqual(b1["input"][0]["type"], "additional_tools")
        self.assertEqual(b1["input"][0]["tools"][0]["type"], "namespace")
        self.assertEqual(b1["input"][1], {"type": "message", "role": "developer", "content": "SYS-하네스"})
        self.assertEqual([t["type"] for t in b2["tools"]], ["function", "function"])
        self.assertTrue(b3["prompt_cache_key"].startswith("wask-"))

    def test_forced_answer(self):
        choice = {"type": "tool", "name": "StructuredOutput"}
        with MockResponses([{"events": completed(msg_item("ok"))}] * 2) as m:
            create(transport(m), tools=API_TOOLS, choice=choice)
            create(transport(m, config=orr.WireConfig(force="named")), tools=API_TOOLS, choice=choice)
            b1, b2 = (b for _h, b, _p in m.requests)
        self.assertEqual([f["name"] for f in b1["tools"][0]["tools"]], ["StructuredOutput"])
        self.assertEqual(b1["tool_choice"], "required")
        self.assertEqual(len(b2["tools"][0]["tools"]), 2)
        self.assertEqual(b2["tool_choice"], {"type": "function", "name": "StructuredOutput"})

    def test_reserved_name_alias_round_trip(self):
        tools = [{"name": "web_search", "description": "x", "input_schema": {"type": "object"}}]
        with MockResponses([{"events": completed(call_item("c1", "wask_web_search", {}))}]) as m:
            r = create(transport(m), tools=tools)
            body = m.requests[0][1]
        self.assertEqual(body["tools"][0]["tools"][0]["name"], "wask_web_search")
        self.assertEqual(r.content[0]["name"], "web_search")

    def test_namespace_prefixed_call_name(self):
        with MockResponses([{"events": completed(call_item("c1", "wask." + TOOL, {"q": "a"}))}]) as m:
            r = create(transport(m), tools=API_TOOLS)
        self.assertEqual(r.content[0]["name"], TOOL)


class ReplyTest(unittest.TestCase):
    def test_blocks_usage_model(self):
        items = (reasoning_item(), msg_item("찾아볼게"), call_item("call_9", TOOL, {"q": "a"}, fid="fc_x"))
        with MockResponses([{"events": completed(*items, model="gpt-6.9-sol")}]) as m:
            r = create(transport(m), tools=API_TOOLS)
        self.assertEqual([b["type"] for b in r.content], ["thinking", "text", "tool_use"])
        self.assertEqual(r.content[2]["id"], "call_9")              # call_id 가 짝짓는 값이다(항목 id 아님)
        self.assertEqual(r.content[2]["input"], {"q": "a"})
        self.assertEqual(r.usage, {"input_tokens": 1000, "output_tokens": 300, "cache_creation_input_tokens": 0,
                                   "cache_read_input_tokens": 200})
        self.assertEqual(r.model, "gpt-6.9-sol")
        self.assertEqual(r.stop_reason, "completed")

    def test_assembles_from_done_items(self):
        with MockResponses([{"events": completed(msg_item("a"), call_item("c1", TOOL, {"q": 1}), with_output=False)}]) as m:
            r = create(transport(m), tools=API_TOOLS)
        self.assertEqual([b["type"] for b in r.content], ["text", "tool_use"])

    def test_bad_arguments_kept_raw(self):
        with MockResponses([{"events": completed(call_item("c1", TOOL, "{not json"))}, {"events": completed(call_item("c2", TOOL, "[1]"))}]) as m:
            r1 = create(transport(m), tools=API_TOOLS)
            r2 = create(transport(m), tools=API_TOOLS)
        self.assertEqual(r1.content[0]["input"], "{not json")
        self.assertEqual(lp.tool_args(r1.content[0]["input"]), (None, lp.BAD_ARGS_JSON_BODY))
        self.assertEqual(lp.tool_args(r2.content[0]["input"]), (None, lp.BAD_ARGS_TYPE_BODY))

    def test_history_round_trip(self):
        items = (reasoning_item("ENC-7"), reasoning_item(None, "rs_2"), call_item("call_1", TOOL, {"q": "a"}, fid="fc_1",
                                                                                   namespace="wask"))
        with MockResponses([{"events": completed(*items)}, {"events": completed(msg_item("끝"))}]) as m:
            tr = transport(m)
            r = create(tr, tools=API_TOOLS)
            hist = [{"role": "user", "content": "질문"}, {"role": "assistant", "content": r.content},
                    {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "call_1", "content": "본문", "is_error": True}]},
                    {"role": "user", "content": "StructuredOutput 도구로 답을 내라."}]
            create(tr, messages=hist, tools=API_TOOLS)
            inp = m.requests[1][1]["input"]
        self.assertEqual(inp[0], {"type": "message", "role": "user", "content": "질문"})
        self.assertEqual(inp[1], {"type": "reasoning", "summary": [], "encrypted_content": "ENC-7"})   # id 를 빼고 되돌린다
        self.assertEqual(inp[2]["type"], "function_call")                                            # 암호 없는 추론은 버린다
        self.assertNotIn("id", inp[2])
        self.assertEqual((inp[2]["call_id"], inp[2]["namespace"]), ("call_1", "wask"))
        self.assertEqual(inp[3], {"type": "function_call_output", "call_id": "call_1", "output": orr.ERROR_MARK + "본문"})
        self.assertEqual(inp[4]["role"], "user")

    def test_keep_ids_config(self):
        with MockResponses([{"events": completed(call_item("c1", TOOL, {}, fid="fc_k"))}, {"events": completed(msg_item("x"))}]) as m:
            tr = transport(m, config=orr.WireConfig(strip_ids=False))
            r = create(tr, tools=API_TOOLS)
            create(tr, messages=[{"role": "user", "content": "q"}, {"role": "assistant", "content": r.content}], tools=API_TOOLS)
        self.assertEqual(m.requests[1][1]["input"][1]["id"], "fc_k")


class ErrorTest(unittest.TestCase):
    def expect(self, m, kind, tools=API_TOOLS, creds=None, **kw):
        with self.assertRaises(am.TransportError) as cm:
            create(transport(m, creds, **kw), tools=tools)
        self.assertEqual(cm.exception.kind, kind)
        return cm.exception

    def test_401_refresh_once(self):
        with MockResponses([{"status": 401, "body": {"error": {"code": "x"}}}, {"events": completed(msg_item("ok"))}]) as m:
            c = FakeCreds()
            tr = transport(m, c)
            r = create(tr)
            auths = [h["authorization"] for h, _b, _p in m.requests]
        self.assertEqual(r.content[0]["text"], "ok")
        self.assertEqual(auths, ["Bearer tok-A", "Bearer tok-B"])
        self.assertEqual((c.refresh_calls, tr.stats["refreshed"]), (1, 1))
        with MockResponses([{"status": 401}] * 3) as m:
            self.expect(m, am.AUTH_REQUIRED)
            self.assertEqual(len(m.requests), 2)

    def test_usage_limit_429_not_retried(self):
        body = {"error": {"code": orr.USAGE_LIMIT, "message": "limit", "param": None}}
        with MockResponses([{"status": 429, "body": body, "headers": {"retry-after": "30"}}, {"events": completed(msg_item("x"))}]) as m:
            e = self.expect(m, am.RATE_LIMITED)
            self.assertEqual(len(m.requests), 1)
        self.assertEqual(e.code, orr.USAGE_LIMIT)
        self.assertEqual(e.limit.view(), {"reason": "quota_exhausted", "resets_at": None, "scope": None, "source": "siwc.http.usage_limit"})
        with MockResponses([{"status": 429, "body": {"detail": "slow down"}}]) as m:
            e = self.expect(m, am.RATE_LIMITED)
        self.assertEqual(e.limit.reason, "rate_limited")

    def test_code_table(self):
        cases = ((403, {"error": {"code": "subscription_sharing_user_not_eligible"}}, am.ENTITLEMENT_MISSING),
                 (403, {"detail": "region"}, am.ENTITLEMENT_MISSING),
                 (400, {"error": {"code": "subscription_sharing_unsupported_capability", "param": "tools[0].type"}}, "unsupported_capability"),
                 (400, {"error": {"code": "invalid_value"}}, am.BAD_REQUEST),
                 (401, {"error": {"code": "subscription_sharing_invalid_user"}}, am.AUTH_REQUIRED))
        for status, body, kind in cases:
            with MockResponses([{"status": status, "body": body}] * 2) as m:
                e = self.expect(m, kind, creds=FakeCreds(("only",)))
                self.assertIsNone(e.limit)
        with MockResponses([{"status": 400, "body": cases[2][1]}]) as m:
            e = self.expect(m, "unsupported_capability")
        self.assertEqual(e.param, "tools[0].type")

    def test_5xx_retry_once(self):
        with MockResponses([{"status": 503, "body": {"error": {"code": orr.USAGE_UNAVAILABLE}}}, {"events": completed(msg_item("ok"))}]) as m:
            r = create(transport(m))
        self.assertEqual(r.content[0]["text"], "ok")
        with MockResponses([{"status": 500}, {"status": 502}, {"events": completed(msg_item("never"))}]) as m:
            self.expect(m, am.UPSTREAM_ERROR)
            self.assertEqual(len(m.requests), 2)

    def test_failed_mid_stream(self):
        with MockResponses([{"events": failed(orr.USAGE_LIMIT, partial=(msg_item("부분"),))}]) as m:
            e = self.expect(m, am.RATE_LIMITED)
            self.assertEqual(len(m.requests), 1)
        self.assertEqual(e.limit.source, "siwc.stream.usage_limit")
        with MockResponses([{"events": failed("server_error")}]) as m:
            e = self.expect(m, orr.RESPONSE_FAILED)
        self.assertIsNone(e.limit)
        err_ev = [("response.created", {"type": "response.created", "response": {"model": "m"}}),
                  ("error", {"type": "error", "code": orr.USAGE_UNAVAILABLE, "message": "x"})]
        with MockResponses([{"events": err_ev}]) as m:
            self.expect(m, am.UPSTREAM_ERROR)

    def test_incomplete(self):
        with MockResponses([{"events": incomplete(reasoning_item())}]) as m:
            self.expect(m, orr.INCOMPLETE)
        with MockResponses([{"events": incomplete(call_item("c1", "StructuredOutput", ANSWER))}]) as m:
            r = create(transport(m), tools=API_TOOLS)
        self.assertEqual(r.stop_reason, "incomplete:max_output_tokens")
        self.assertEqual(r.content[0]["input"], ANSWER)

    def test_stream_without_terminal_event(self):
        ev = completed(msg_item("x"))[:-1]
        with MockResponses([{"events": ev}, {"events": completed(msg_item("never"))}]) as m:
            self.expect(m, am.TRANSIENT_NETWORK)
            self.assertEqual(len(m.requests), 1)

    def test_idle_timeout(self):
        ev = completed(msg_item("x"))[:1]
        with MockResponses([{"events": ev, "stall": 3}, {"events": completed(msg_item("never"))}]) as m:
            t0 = time.monotonic()
            self.expect(m, am.TRANSIENT_NETWORK, config=orr.WireConfig(idle_timeout_s=0.5))
            self.assertLess(time.monotonic() - t0, 2.5)
            self.assertEqual(len(m.requests), 1)

    def test_redirect_and_origin_refused(self):
        with MockResponses([{"events": completed(msg_item("stolen"))}]) as other:
            with MockResponses([{"redirect": other.origin + orr.RESPONSES_PATH}]) as m:
                self.expect(m, am.REDIRECT_REFUSED)
            self.assertEqual(other.requests, [])
        with MockResponses([{"events": completed(msg_item("x"))}]) as m:
            tr = orr.ResponsesTransport(FakeCreds().credentials, origin=m.origin)   # 허용 출처는 기본(api.openai.com)
            with self.assertRaises(am.TransportError) as cm:
                create(tr)
            self.assertEqual(cm.exception.kind, am.ORIGIN_REFUSED)
            self.assertEqual(m.requests, [])

    def test_cancel_closes(self):
        with MockResponses([{"delay": 5, "events": completed(msg_item("late"))}]) as m:
            cancel = CancelToken()
            threading.Timer(0.3, lambda: cancel.cancel("killed")).start()
            t0 = time.monotonic()
            with self.assertRaises(am.TransportError) as cm:
                create(transport(m), cancel=cancel)
            self.assertLess(time.monotonic() - t0, 3)
            self.assertEqual(len(m.requests), 1)
        self.assertEqual(cm.exception.kind, am.CANCELLED)

    def test_progress_called(self):
        beats = []
        ev = completed(msg_item("x"))
        with MockResponses([{"events": ev, "gap": 0.3}]) as m:
            tr = transport(m)
            tr.progress = lambda: beats.append(threading.current_thread().name)
            create(tr)
        self.assertGreaterEqual(len(beats), 1)
        self.assertNotIn("wask-http", beats)                       # 실행 스레드에서 부른다

    def test_sse_parser(self):
        lines = [b"event: a\n", b"data: {\"x\":1}\n", b"\n", b": ping\n", b"data: [DONE]\n", b"\n", b"data: tail"]
        it = iter(lines + [b""])
        got = list(orr.iter_sse(lambda: next(it)))
        self.assertEqual(got, [("a", '{"x":1}'), ("", None), ("", "[DONE]"), ("", "tail")])

    def test_wire_config_parse(self):
        c = orr.WireConfig.parse("tools=additional_tools, system=developer,force=named,strip_ids=0,answer_strict=0,bogus=1,tools=zzz")
        self.assertEqual((c.tools, c.system, c.force, c.strip_ids, c.answer_strict), ("additional_tools", "developer", "named", False, False))
        self.assertEqual(orr.WireConfig.parse(""), orr.WireConfig())


class ExecutorTest(unittest.TestCase):
    def test_tool_loop_round_trip(self):
        script = [{"events": completed(msg_item("찾아볼게"), call_item("call_1", TOOL, {"q": "a"}), call_item("call_2", TOOL, "{bad"))},
                  {"events": completed(call_item("call_3", "StructuredOutput", dict(ANSWER, src=None)))}]
        with MockResponses(script) as m:
            res, evs, host = run_exec(m, make_req())
            second = m.requests[1][1]["input"]
        self.assertEqual(res.end, "completed")
        fin = [e for e in evs if e["type"] == "final"][0]
        self.assertEqual((fin["is_error"], fin["data"]), (False, ANSWER))        # strip_nulls 로 선택 속성의 null 을 지운다
        self.assertIsNone(fin["cost_usd"])                                       # 단가표에 없는 모델: 토큰만 센다
        starts = [(e["id"], e["name"]) for e in evs if e["type"] == "tool_start"]
        self.assertEqual(starts, [("call_1", TOOL), ("call_2", TOOL), ("call_3", "StructuredOutput")])
        self.assertEqual(host.calls, [(TOOL, {"q": "a"})])                       # 풀지 못한 인자는 부르지 않는다
        outs = [x for x in second if x.get("type") == "function_call_output"]
        self.assertEqual([o["call_id"] for o in outs], ["call_1", "call_2"])
        self.assertTrue(outs[1]["output"].startswith(orr.ERROR_MARK))
        self.assertEqual(res.extras["estimate"]["usage"]["cache_read_input_tokens"], 400)
        self.assertTrue(host.closed)

    def test_web_fetch_alias(self):
        web = McpServer("wowweb", command="py", args=("-m", "wask.wowweb_mcp"))
        host = FakeHost({TOOL: lambda a: (True, "x"), orr.WebAliasHost.RAW: lambda a: (True, "페이지 " + a["url"])})
        script = [{"events": completed(call_item("w1", "WebFetch", {"url": "https://example.org/"}))},
                  {"events": completed(call_item("a1", "StructuredOutput", ANSWER))}]
        with MockResponses(script) as m:
            res, evs, host = run_exec(m, make_req(tools=(TOOL, "WebFetch", "WebSearch")), host=host, web_mcp=web)
            names = [f["name"] for f in m.requests[0][1]["tools"][0]["tools"]]
        self.assertEqual(names, [TOOL, "WebFetch", "StructuredOutput"])         # WebSearch 는 제공하지 않는다
        self.assertEqual(host.servers[-1].name, "wowweb")
        self.assertEqual(host.calls, [(orr.WebAliasHost.RAW, {"url": "https://example.org/"})])
        self.assertEqual([e["name"] for e in evs if e["type"] == "tool_end"], ["WebFetch", "StructuredOutput"])
        with MockResponses([{"events": completed(call_item("a1", "StructuredOutput", ANSWER))}]) as m:
            _res, _evs, host2 = run_exec(m, make_req(tools=(TOOL,)), host=FakeHost({TOOL: lambda a: (True, "x")}), web_mcp=web)
        self.assertEqual(host2.servers, ())                                      # WebFetch 를 요청하지 않으면 붙이지 않는다

    def test_raw_web_name_refused(self):
        inner = FakeHost({orr.WebAliasHost.RAW: lambda a: (True, "x")})
        self.assertEqual(orr.WebAliasHost(inner).call(orr.WebAliasHost.RAW, {}, 1), (False, "허용되지 않은 도구입니다."))
        self.assertEqual(inner.calls, [])

    def test_limit_attached(self):
        body = {"error": {"code": orr.USAGE_LIMIT}}
        with MockResponses([{"status": 429, "body": body}]) as m:
            res, evs, _h = run_exec(m, make_req())
        self.assertEqual((res.end, res.error.message), ("error", am.RATE_LIMITED))
        self.assertEqual(res.extras["error_kind"], am.RATE_LIMITED)
        self.assertEqual(res.extras["timing"]["limit"]["reason"], "quota_exhausted")
        self.assertEqual([e["subtype"] for e in evs if e["type"] == "final"], [am.RATE_LIMITED])

    def test_heartbeat_events(self):
        with MockResponses([{"events": completed(call_item("a1", "StructuredOutput", ANSWER)), "gap": 0.25}]) as m:
            _res, evs, _h = run_exec(m, make_req())
        self.assertIn("heartbeat", [e["type"] for e in evs])

    def test_caps_and_route(self):
        self.assertEqual(orr.SiwcLoopExecutor.caps.web, "client")
        self.assertEqual((orr.SiwcLoopExecutor.route_id, orr.SiwcLoopExecutor.caps.cost), ("openai_siwc", "tokens"))
        self.assertFalse(orr.SiwcLoopExecutor.caps.owns_tool_loop)

    def test_for_runtime(self):
        class Auth:
            def credential_provider(self):
                return (lambda: {"Authorization": "Bearer t"}), (lambda: False)

        class Paths:
            def mcp_command(self, name):
                return {"command": "py", "args": ["-m", "wask." + name], "env": {}}

        class Rt:
            environ = {orr.WIRE_ENV: "tools=flat"}
            paths = Paths()

            def auth(self, rid):
                return Auth()

            def tool_host_factory(self, servers):
                return FakeHost()

        class Route:
            id = "openai.siwc"
        ex = orr.SiwcLoopExecutor.for_runtime(Rt(), route=Route(), model="gpt-x", effort="low")
        self.assertEqual((ex.transport.effort, ex.transport.cfg.tools, ex.model, ex.web_mcp.name), ("low", "flat", "gpt-x", "wowweb"))
        self.assertEqual(ex.transport.url, orr.API_ORIGIN + orr.RESPONSES_PATH)
        self.assertEqual(ex.transport.allowed, {am.origin_of(orr.API_ORIGIN)})

        class NoAuth(Rt):
            def auth(self, rid):
                return object()
        with self.assertRaises(NotImplementedError):
            orr.SiwcLoopExecutor.for_runtime(NoAuth(), route=Route(), model=None)

    def test_boundary_imports(self):
        src = (HERE / "wask" / "executors" / "openai_responses.py").read_text(encoding="utf-8")
        for bad in ("wask.connect", "wask.tool_host", "wask.claude_runner", "wask.service", "wask.prompts"):
            self.assertNotIn(bad, src)


class InProcessWebTest(unittest.TestCase):
    """W5: 도구 호스트가 wowweb 을 프로세스 안에서 만들고 같은 차단 규칙을 쓴다(사설·루프백·메타데이터 주소, 자격 증명 URL, 허용 밖 포트)."""

    def test_block_rules_through_host(self):
        from wask import tool_host
        web = McpServer("wowweb", command="py", args=("-m", "wask.wowweb_mcp"))
        host = orr.WebAliasHost(tool_host.build(), (web,))
        defs = host.list_tools(())
        self.assertEqual([d.name for d in defs], ["WebFetch"])
        self.assertEqual(host.inner.servers_info()[0]["mode"], "in_process")
        for url in ("http://127.0.0.1/", "http://10.0.0.5/", "http://169.254.169.254/latest", "http://user:pw@8.8.8.8/"):
            ok, body = host.call("WebFetch", {"url": url}, 5)
            self.assertFalse(ok, url)
            self.assertRegex(body, r"^web_fetch 실패: (blocked_target|invalid_url)$", url)
        self.assertEqual(host.call("WebFetch", {"url": "http://8.8.8.8:22/"}, 5), (False, "web_fetch 실패: too_many_calls"))  # 질의당 4회
        host.close()
        host = orr.WebAliasHost(tool_host.build(), (web,))
        host.list_tools(())
        for url in ("http://8.8.8.8:22/", "ftp://8.8.8.8/", "http://localhost/"):
            ok, body = host.call("WebFetch", {"url": url}, 5)
            self.assertRegex(body, r"^web_fetch 실패: (blocked_target|invalid_url)$", url)
        self.assertEqual(host.call("WebFetch", {"url": "http://127.0.0.1/", "x": 1}, 5), (False, "web_fetch 실패: invalid_url"))
        host.close()

    def test_factory_rejects_args(self):
        from wask import tool_host
        self.assertIsNone(tool_host.make_in_process(McpServer("wowweb", command="py", args=("-m", "wask.wowweb_mcp", "--x"))))
        self.assertIsNotNone(tool_host.make_in_process(McpServer("wowweb", command="py", args=("-m", "wask.wowweb_mcp"))))


class NetGuardTest(unittest.TestCase):
    def test_guard_blocks_external(self):
        import socket
        with self.assertRaises(OSError):
            socket.getaddrinfo("api.openai.com", 443)
        self.assertIn("api.openai.com", net_guard.blocked)


if __name__ == "__main__":
    unittest.main()
