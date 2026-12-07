"""claude.oauth 실행기(docs/36e 3.5·3.6, 7.1 B3b): Messages 전송 계층, ToolLoop/LoopExecutor, 도구 호스트.

모의 Messages 서버(testdata/mock_messages.py, 127.0.0.1 임시 포트)와 가짜 토큰 임대로만 돈다. 실제 외부 API 에 접속하지 않는다.
"""
import contextlib
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "testdata"))

from wask.executors import anthropic_messages as am  # noqa: E402
from wask.executors import claude_cli  # noqa: E402
from wask.executors import loop as lp  # noqa: E402
from wask.executors.base import CANCEL_ANSWERED, CancelToken, McpServer, RunRequest  # noqa: E402
from mock_messages import MockMessages, reply, text_block, tool_use  # noqa: E402

TMP = os.environ.get("WASK_TEST_TMP") or None
ANSWER = {"lines": ["첫 줄 {s:116}", "둘째 줄"], "conf": "mid", "src": "모의"}
SCHEMA = {"type": "object", "properties": {"lines": {"type": "array", "items": {"type": "string"}},
                                           "conf": {"type": "string", "enum": ["high", "mid", "low"]},
                                           "src": {"type": "string"}}, "required": ["lines", "conf"]}


class FakeLease:
    def __init__(self, tokens=("tok-A", "tok-B"), fail_get=False, kind="b"):
        self.tokens = list(tokens)
        self.cur = self.tokens.pop(0) if self.tokens else None
        self.fail_get = fail_get
        self.client_kind = kind
        self.refresh_calls = []

    def get(self):
        if self.fail_get:
            raise RuntimeError("no login")
        return self.cur

    def refresh(self, stale):
        self.refresh_calls.append(stale)
        if not self.tokens:
            return None
        self.cur = self.tokens.pop(0)
        return self.cur


class FakeHost:
    """도구 호스트 대역: 이름 → 함수. 호출 스레드를 기록한다."""

    def __init__(self, fns=None, delay=0.0):
        self.fns = fns or {}
        self.delay = delay
        self.calls = []
        self.closed = False

    def list_tools(self, servers):
        return [lp.ToolDef(n, f"desc {n}", {"type": "object", "properties": {"q": {"type": "string"}}}) for n in self.fns]

    def call(self, name, args, timeout):
        self.calls.append((name, args, threading.current_thread().name))
        if self.delay:
            time.sleep(self.delay)
        return self.fns[name](args)

    def close(self):
        self.closed = True


def make_req(tools=("mcp__wowlocal__local_search",), schema=SCHEMA, max_turns=None, **kw):
    return RunRequest(system="SYS-하네스", prompt="질문", tools=tuple(tools), schema=schema, model="claude-haiku-5-5", tier="deep",
                      max_turns=max_turns, **kw)


def run_loop(mock_srv, req, host=None, lease=None, cancel=None, on_emit=None, sleep=lambda s: None):
    evs = []
    cancel = cancel or CancelToken()

    def emit(e):
        evs.append(e)
        if on_emit:
            on_emit(e, cancel)
    tr = am.MessagesTransport(lease or FakeLease(), origin=mock_srv.origin, allowed_origins=(mock_srv.origin,), sleep=sleep)
    host = host or FakeHost({"mcp__wowlocal__local_search": lambda a: (True, json.dumps({"hit": a.get("q")}))})
    ex = lp.LoopExecutor(tr, lambda servers: host, model="claude-haiku-5-5")
    res = ex.run(req, emit, cancel)
    return res, evs, host


def types(evs):
    return [e["type"] for e in evs]


class TransportShapeTest(unittest.TestCase):
    """요청 모양을 상수와 대조한다(값은 상수 한 곳에만 있다)."""

    def test_request_headers_and_system_blocks_follow_constants(self):
        with MockMessages([{"reply": reply(text_block("x"))}]) as m:
            tr = am.MessagesTransport(FakeLease(), origin=m.origin, allowed_origins=(m.origin,))
            tr.create(messages=[{"role": "user", "content": "q"}], system="SYS", model="claude-haiku-5-5", max_tokens=10,
                      tools=[{"name": "t1", "input_schema": {"type": "object"}}, {"name": "t2", "input_schema": {"type": "object"}}])
            hdr, body, path = m.requests[0]
        self.assertEqual(path, am.MESSAGES_PATH)
        self.assertEqual(hdr["authorization"], "Bearer tok-A")
        self.assertEqual(hdr.get("anthropic-version"), am.API_VERSION)
        self.assertEqual(hdr.get("anthropic-beta"), am.OAUTH_BETA)
        for k, v in am.EXTRA_HEADERS:
            self.assertEqual(hdr.get(str(k).lower()), str(v))
        self.assertNotIn("x-api-key", hdr)
        self.assertEqual(body["system"], am.system_blocks("SYS"))
        self.assertEqual(body["system"][-1]["text"], "SYS")               # 하네스 시스템 바이트 그대로, 별도 블록
        self.assertEqual(body["system"][-1]["cache_control"], {"type": "ephemeral"})
        self.assertNotIn("cache_control", body["tools"][0])
        self.assertEqual(body["tools"][-1]["cache_control"], {"type": "ephemeral"})
        self.assertNotIn("stream", body)

    def test_constants_when_set_reach_the_wire(self):
        with mock.patch.multiple(am, API_VERSION="v-test", OAUTH_BETA="beta-test", SYSTEM_PREFIX="PREFIX-test",
                                 EXTRA_HEADERS=(("X-Test", "1"),)):
            self.assertTrue(am.k04_ready())
            with MockMessages([{"reply": reply(text_block("x"))}]) as m:
                tr = am.MessagesTransport(FakeLease(), origin=m.origin, allowed_origins=(m.origin,))
                tr.create(messages=[{"role": "user", "content": "q"}], system="SYS", model="m", max_tokens=5, tools=[])
                hdr, body, _ = m.requests[0]
            self.assertEqual((hdr["anthropic-version"], hdr["anthropic-beta"], hdr["x-test"]), ("v-test", "beta-test", "1"))
            self.assertEqual([b["text"] for b in body["system"]], ["PREFIX-test", "SYS"])
            self.assertNotIn("cache_control", body["system"][0])

    def test_error_kinds_match_connect_errors(self):
        from wask.connect import errors
        self.assertEqual((am.AUTH_REQUIRED, am.RATE_LIMITED, am.ENTITLEMENT_MISSING, am.TRANSIENT_NETWORK),
                         (errors.AUTH_REQUIRED, errors.RATE_LIMITED, errors.ENTITLEMENT_MISSING, errors.TRANSIENT_NETWORK))
        self.assertTrue(set(am.QUERY_KINDS) <= set(errors.QUERY_KINDS))

    def test_long_tool_name_is_shortened_and_unique(self):
        a, b = am.wire_tool_name("mcp__x__" + "a" * 80), am.wire_tool_name("mcp__x__" + "a" * 79 + "b")
        self.assertLessEqual(len(a), am.TOOL_NAME_MAX)
        self.assertNotEqual(a, b)
        self.assertEqual(am.wire_tool_name("mcp__wowlocal__local_search"), am.TOOL_NAME_PREFIX + "mcp__wowlocal__local_search")


class TransportErrorTest(unittest.TestCase):
    def _create(self, m, lease=None, sleep=lambda s: None, **kw):
        tr = am.MessagesTransport(lease or FakeLease(), origin=m.origin, allowed_origins=(m.origin,), sleep=sleep, **kw)
        return tr, tr.create(messages=[{"role": "user", "content": "q"}], system="S", model="m", max_tokens=5, tools=[])

    def test_401_refreshes_once_then_succeeds(self):
        lease = FakeLease()
        with MockMessages([{"status": 401, "body": {"type": "error"}}, {"reply": reply(text_block("ok"))}]) as m:
            tr, r = self._create(m, lease)
            auths = [h["authorization"] for h, _b, _p in m.requests]
        self.assertEqual(auths, ["Bearer tok-A", "Bearer tok-B"])
        self.assertEqual(lease.refresh_calls, ["tok-A"])
        self.assertEqual(r.content[0]["text"], "ok")
        self.assertEqual(tr.stats["refreshed"], 1)

    def test_401_twice_is_auth_required(self):
        with MockMessages([{"status": 401}, {"status": 401}, {"reply": reply(text_block("never"))}]) as m:
            with self.assertRaises(am.TransportError) as cm:
                self._create(m)
            self.assertEqual(len(m.requests), 2)
        self.assertEqual(cm.exception.kind, am.AUTH_REQUIRED)

    def test_refresh_impossible_and_missing_login_are_auth_required(self):
        with MockMessages([{"status": 401}]) as m:
            with self.assertRaises(am.TransportError) as cm:
                self._create(m, FakeLease(tokens=("only",)))
        self.assertEqual(cm.exception.kind, am.AUTH_REQUIRED)
        with MockMessages([]) as m:
            with self.assertRaises(am.TransportError) as cm:
                self._create(m, FakeLease(fail_get=True))
            self.assertEqual(m.requests, [])
        self.assertEqual(cm.exception.kind, am.AUTH_REQUIRED)

    def test_429_is_rate_limited_without_retry(self):
        with MockMessages([{"status": 429, "headers": {"retry-after": "30"}, "body": {"error": {"type": "rate_limit_error"}}},
                           {"reply": reply(text_block("never"))}]) as m:
            with self.assertRaises(am.TransportError) as cm:
                self._create(m)
            self.assertEqual(len(m.requests), 1)
        self.assertEqual((cm.exception.kind, cm.exception.status, cm.exception.retry_after), (am.RATE_LIMITED, 429, 30.0))

    def test_403_and_unparseable_bodies_classify_by_status(self):
        for status, body, kind in ((403, "not json", am.ENTITLEMENT_MISSING), (400, {"x": 1}, am.BAD_REQUEST),
                                   (404, {"error": {"type": "not_found_error"}}, am.ENTITLEMENT_MISSING)):
            with MockMessages([{"status": status, "body": body}]) as m:
                with self.assertRaises(am.TransportError) as cm:
                    self._create(m)
            self.assertEqual(cm.exception.kind, kind, status)

    def test_5xx_retries_once(self):
        slept = []
        with MockMessages([{"status": 529, "headers": {"retry-after": "60"}}, {"reply": reply(text_block("ok"))}]) as m:
            _tr, r = self._create(m, sleep=slept.append)
        self.assertEqual(r.content[0]["text"], "ok")
        self.assertEqual(slept, [am.RETRY_5XX_SLEEP_CAP_S])
        with MockMessages([{"status": 500}, {"status": 503}, {"reply": reply(text_block("never"))}]) as m:
            with self.assertRaises(am.TransportError) as cm:
                self._create(m)
        self.assertEqual(cm.exception.kind, am.UPSTREAM_ERROR)

    def test_dropped_connection_retries_once_then_transient(self):
        with MockMessages([{"drop": True}, {"reply": reply(text_block("ok"))}]) as m:
            _tr, r = self._create(m)
        self.assertEqual(r.content[0]["text"], "ok")
        with MockMessages([{"drop": True}, {"drop": True}, {"reply": reply(text_block("never"))}]) as m:
            with self.assertRaises(am.TransportError) as cm:
                self._create(m)
        self.assertEqual(cm.exception.kind, am.TRANSIENT_NETWORK)

    def test_redirect_is_not_followed_and_token_stays(self):
        with MockMessages([{"reply": reply(text_block("stolen"))}]) as other:
            with MockMessages([{"redirect": other.origin + am.MESSAGES_PATH}]) as m:
                with self.assertRaises(am.TransportError) as cm:
                    self._create(m)
            self.assertEqual(other.requests, [])
        self.assertEqual(cm.exception.kind, am.REDIRECT_REFUSED)

    def test_origin_outside_allowlist_is_refused_before_sending(self):
        with MockMessages([{"reply": reply(text_block("x"))}]) as m:
            tr = am.MessagesTransport(FakeLease(), origin=m.origin)        # 허용 목록은 기본(실제 API 출처)뿐
            with self.assertRaises(am.TransportError) as cm:
                tr.create(messages=[], system="S", model="m", max_tokens=5, tools=[])
            self.assertEqual(m.requests, [])
        self.assertEqual(cm.exception.kind, am.ORIGIN_REFUSED)

    def test_cancel_closes_socket_during_slow_response(self):
        with MockMessages([{"delay": 5, "reply": reply(text_block("late"))}]) as m:
            cancel = CancelToken()
            threading.Timer(0.3, cancel.cancel, args=("stalled",)).start()
            tr = am.MessagesTransport(FakeLease(), origin=m.origin, allowed_origins=(m.origin,))
            t0 = time.monotonic()
            with self.assertRaises(am.TransportError) as cm:
                tr.create(messages=[], system="S", model="m", max_tokens=5, tools=[], cancel=cancel)
            self.assertLess(time.monotonic() - t0, 3.0)
            self.assertEqual(len(m.requests), 1)                     # 취소 뒤 다시 보내지 않는다
        self.assertEqual(cm.exception.kind, am.CANCELLED)


class SchemaCheckTest(unittest.TestCase):
    def test_harness_schemas_accept_valid_and_reject_invalid(self):
        from wask import prompts
        self.assertEqual(lp.schema_errors(ANSWER, prompts.SCHEMA), [])
        self.assertEqual(lp.schema_errors({**ANSWER, "report": {"title": 1}}, prompts.SCHEMA), [])   # 설명만 있는 필드는 자유
        errs = lp.schema_errors({"lines": "x"}, prompts.SCHEMA)
        self.assertEqual(claude_cli.reject_kind(lp.reject_text(errs)), "required, type /lines")
        self.assertEqual(claude_cli.reject_kind(lp.reject_text(lp.schema_errors({**ANSWER, "conf": "very"}, prompts.SCHEMA))),
                         "type /conf")


class ToolLoopTest(unittest.TestCase):
    def test_tool_round_then_structured_answer(self):
        script = [{"reply": reply(text_block("찾아볼게"), tool_use("t1", "mcp__wowlocal__local_search", {"q": "a"}),
                                  tool_use("t2", "mcp__wowlocal__local_search", {"q": "b"}))},
                  {"reply": reply(tool_use("a1", "StructuredOutput", ANSWER))}]
        with MockMessages(script) as m:
            res, evs, host = run_loop(m, make_req())
            second = m.requests[1][1]
        self.assertEqual(res.end, "completed")
        self.assertIsNone(res.error)
        ts = types(evs)
        self.assertEqual(ts.count("final"), 1)
        self.assertEqual(ts[-1], "final")
        self.assertEqual([e["name"] for e in evs if e["type"] == "mark"], ["spawn", "first_output", "compose_start"])
        starts = [e for e in evs if e["type"] == "tool_start" and not e["answer"]]
        self.assertEqual([(e["name"], e["batch"]) for e in starts], [("mcp__wowlocal__local_search", 1)] * 2)
        ends = [e for e in evs if e["type"] == "tool_end" and not e["answer"]]
        self.assertEqual(sorted(e["body"] for e in ends), ['{"hit": "a"}', '{"hit": "b"}'])
        self.assertTrue(all(e["body_kind"] == "full" for e in ends))
        fin = evs[-1]
        self.assertEqual((fin["is_error"], fin["subtype"], fin["data"], fin["turns"]), (False, "success", ANSWER, 2))
        self.assertIsNotNone(fin["cost_usd"])
        # 두 번째 요청: assistant 블록을 그대로 돌려보내고 tool_use 마다 tool_result
        self.assertEqual(second["messages"][1]["content"][1]["id"], "t1")
        self.assertEqual([b["tool_use_id"] for b in second["messages"][2]["content"]], ["t1", "t2"])
        self.assertTrue(all(c[2].startswith("wask-tool") for c in host.calls))     # 도구는 도구 스레드에서
        self.assertTrue(host.closed)
        self.assertEqual(set(res.extras), {"timing", "estimate"})
        est = res.extras["estimate"]
        self.assertEqual((est["turns"], est["usage"]["input_tokens"]), (2, 2000))
        self.assertEqual(est["cost_usd"], round((2000 * 0.10 + 400 * 0.50) / 1e6, 6))
        self.assertTrue(res.extras["timing"]["cost_estimated"])

    def test_only_allowed_and_known_tools_are_visible(self):
        host = FakeHost({"mcp__wowlocal__local_search": lambda a: (True, "x"), "mcp__wowlocal__hidden": lambda a: (True, "y")})
        req = make_req(tools=("WebSearch", "WebFetch", "mcp__wowlocal__local_search", "mcp__nope__x"))
        with MockMessages([{"reply": reply(tool_use("a1", "StructuredOutput", ANSWER))}]) as m:
            run_loop(m, req, host=host)
            body = m.requests[0][1]
        self.assertEqual([t["name"] for t in body["tools"]], [am.wire_tool_name("mcp__wowlocal__local_search"), "StructuredOutput"])
        self.assertEqual(body["tools"][-1]["input_schema"], SCHEMA)
        self.assertEqual(body["system"][-1]["text"], "SYS-하네스")

    def test_unknown_tool_call_gets_error_result_not_dispatch(self):
        script = [{"reply": reply(tool_use("t1", "Bash", {"cmd": "dir"}))}, {"reply": reply(tool_use("a1", "StructuredOutput", ANSWER))}]
        with MockMessages(script) as m:
            res, evs, host = run_loop(m, make_req())
            tr = m.requests[1][1]["messages"][2]["content"][0]
        self.assertEqual(host.calls, [])
        self.assertTrue(tr["is_error"])
        self.assertEqual(res.end, "completed")

    def test_schema_reject_then_retry_succeeds(self):
        bad = {"lines": ["x"]}
        script = [{"reply": reply(tool_use("a1", "StructuredOutput", bad))}, {"reply": reply(tool_use("a2", "StructuredOutput", ANSWER))}]
        with MockMessages(script) as m:
            res, evs, _ = run_loop(m, make_req())
            second = m.requests[1][1]
        rej = [e for e in evs if e["type"] == "schema_reject"]
        self.assertEqual([(e["id"], e["kind"], e["input"]) for e in rej], [("a1", "required", bad)])
        self.assertEqual(second["tool_choice"], {"type": "tool", "name": "StructuredOutput"})
        self.assertTrue(second["messages"][2]["content"][0]["is_error"])
        self.assertEqual(evs[-1]["subtype"], "success")
        self.assertEqual([e["name"] for e in evs if e["type"] == "mark"].count("compose_start"), 2)

    def test_second_schema_failure_ends_with_retries_error(self):
        bad = {"lines": ["x"]}
        script = [{"reply": reply(tool_use("a1", "StructuredOutput", bad))}, {"reply": reply(tool_use("a2", "StructuredOutput", bad))}]
        with MockMessages(script) as m:
            res, evs, _ = run_loop(m, make_req())
        self.assertEqual((evs[-1]["is_error"], evs[-1]["subtype"]), (True, "error_max_structured_output_retries"))
        self.assertEqual(types(evs).count("final"), 1)

    def test_cancel_at_schema_reject_emits_no_final(self):
        seen = []

        def accept(e, cancel):            # 하네스가 두 번째 거부된 시도로 답을 확정한다(마지막 기회의 거부여도 final 을 덮지 않는다)
            if e["type"] == "schema_reject":
                seen.append(e["id"])
                if len(seen) == 2:
                    cancel.cancel(CANCEL_ANSWERED)
        bad = {"reply": reply(tool_use("a1", "StructuredOutput", {"lines": ["x"]}))}
        with MockMessages([bad, bad]) as m:
            res, evs, _ = run_loop(m, make_req(), on_emit=accept)
        self.assertEqual(res.end, "cancelled")
        self.assertNotIn("final", types(evs))
        self.assertEqual(types(evs)[-1], "schema_reject")

    def test_turn_cap_forces_answer_on_last_turn_then_errors(self):
        loop_reply = {"reply": reply(tool_use("t", "mcp__wowlocal__local_search", {"q": "a"}))}
        with MockMessages([loop_reply, loop_reply, loop_reply]) as m:
            res, evs, _ = run_loop(m, make_req(max_turns=2))
            bodies = [b for _h, b, _p in m.requests]
        self.assertEqual(len(bodies), 2)
        self.assertNotIn("tool_choice", bodies[0])
        self.assertEqual(bodies[1]["tool_choice"], {"type": "tool", "name": "StructuredOutput"})
        self.assertEqual((evs[-1]["is_error"], evs[-1]["subtype"], evs[-1]["turns"]), (True, "error_max_turns", 2))

    def test_default_turn_cap_applies_when_request_has_none(self):
        loop_reply = {"reply": reply(tool_use("t", "mcp__wowlocal__local_search", {"q": "a"}))}
        with mock.patch.object(lp, "DEFAULT_MAX_TURNS", 3), MockMessages([loop_reply] * 5) as m:
            res, evs, _ = run_loop(m, make_req(max_turns=None))
            self.assertEqual(len(m.requests), 3)
        self.assertEqual(evs[-1]["subtype"], "error_max_turns")

    def test_text_only_reply_is_nudged_once(self):
        script = [{"reply": reply(text_block("그냥 말"))}, {"reply": reply(tool_use("a1", "StructuredOutput", ANSWER))}]
        with MockMessages(script) as m:
            res, evs, _ = run_loop(m, make_req())
            second = m.requests[1][1]
        self.assertEqual(second["messages"][-1], {"role": "user", "content": lp.NUDGE})
        self.assertEqual(second["tool_choice"]["name"], "StructuredOutput")
        self.assertEqual(evs[-1]["subtype"], "success")

    def test_no_schema_returns_text(self):
        with MockMessages([{"reply": reply(text_block('{"ok": 1}'))}]) as m:
            res, evs, _ = run_loop(m, make_req(schema=None))
            body = m.requests[0][1]
        self.assertEqual([t["name"] for t in body["tools"]], [am.wire_tool_name("mcp__wowlocal__local_search")])
        self.assertEqual((evs[-1]["text"], evs[-1]["data"]), ('{"ok": 1}', None))

    def test_http_error_ends_with_kind(self):
        with MockMessages([{"status": 429}]) as m:
            res, evs, _ = run_loop(m, make_req())
        self.assertEqual((res.end, res.error.kind, res.error.message), ("error", "no_result", am.RATE_LIMITED))
        self.assertEqual(res.extras["error_kind"], am.RATE_LIMITED)
        self.assertEqual((evs[-1]["is_error"], evs[-1]["subtype"]), (True, am.RATE_LIMITED))
        self.assertEqual(types(evs).count("final"), 1)
        with MockMessages([{"status": 401}, {"status": 401}]) as m:
            res, evs, _ = run_loop(m, make_req())
        self.assertEqual(res.extras["error_kind"], am.AUTH_REQUIRED)

    def test_cancel_during_http_wait(self):
        with MockMessages([{"delay": 5, "reply": reply(tool_use("a1", "StructuredOutput", ANSWER))}]) as m:
            cancel = CancelToken()
            threading.Timer(0.3, cancel.cancel, args=("stalled",)).start()
            t0 = time.monotonic()
            res, evs, _ = run_loop(m, make_req(), cancel=cancel)
        self.assertLess(time.monotonic() - t0, 3.0)
        self.assertEqual(res.end, "cancelled")
        self.assertNotIn("final", types(evs))

    def test_cancel_during_tool_wait_and_proc_holder_kill(self):
        host = FakeHost({"mcp__wowlocal__local_search": lambda a: (True, "x")}, delay=5)
        with MockMessages([{"reply": reply(tool_use("t", "mcp__wowlocal__local_search", {}))}]) as m:
            tr = am.MessagesTransport(FakeLease(), origin=m.origin, allowed_origins=(m.origin,))
            holder, evs = [], []
            ex = lp.LoopExecutor(tr, lambda s: host, model="claude-haiku-5-5", proc_holder=holder)
            cancel = CancelToken()
            threading.Timer(0.3, lambda: holder[0].kill()).start()
            t0 = time.monotonic()
            res = ex.run(make_req(), evs.append, cancel)
        self.assertLess(time.monotonic() - t0, 3.0)
        self.assertEqual((res.end, cancel.reason), ("cancelled", "killed"))
        self.assertNotIn("final", types(evs))

    def test_budget_cap(self):
        loop_reply = {"reply": reply(tool_use("t", "mcp__wowlocal__local_search", {}),
                                     usage={"input_tokens": 10 ** 6, "output_tokens": 0})}
        with MockMessages([loop_reply, loop_reply]) as m:
            res, evs, _ = run_loop(m, make_req(budget_usd=0.05))
            self.assertEqual(len(m.requests), 1)
        self.assertEqual(evs[-1]["subtype"], "error_max_budget_usd")


class ForRuntimeTest(unittest.TestCase):
    class Rt:
        def __init__(self, lease=True, factory=True):
            self._lease = lease
            if factory:
                self.tool_host_factory = lambda servers: FakeHost()

        def auth(self, rid):
            outer = self

            class A:
                pass
            a = A()
            if outer._lease:
                a.token_lease = lambda: FakeLease()
            return a

    def test_refuses_without_conditions_lease_or_factory(self):
        from wask.connect import routes
        r = routes.get("claude.oauth")
        with mock.patch.object(am, "k04_ready", lambda: False):
            with self.assertRaises(NotImplementedError):
                lp.LoopExecutor.for_runtime(self.Rt(), route=r, model="claude-haiku-5-5")
        with mock.patch.object(am, "k04_ready", lambda: True):
            for rt in (self.Rt(lease=False), self.Rt(factory=False)):
                with self.assertRaises(NotImplementedError):
                    lp.LoopExecutor.for_runtime(rt, route=r, model="claude-haiku-5-5")
            ex = lp.LoopExecutor.for_runtime(self.Rt(), route=r, model="claude-sonnet-5-5", proc_holder=[])
        self.assertIsInstance(ex, lp.LoopExecutor)
        self.assertEqual((ex.model, ex.caps.web, ex.caps.partial, ex.route_id), ("claude-sonnet-5-5", "none", False, "claude_oauth"))
        self.assertIsInstance(ex.transport, am.MessagesTransport)
        self.assertEqual(ex.transport.allowed, {am.origin_of(am.API_ORIGIN)})

    def test_runtime_build_executor_falls_back_when_not_ready(self):
        from wask.connect import routes, runtime
        rt = runtime.ConnectRuntime(cache_route=lambda c, m: f"{c}|{m}", src_dir=HERE)
        self.assertIsNone(rt.build_executor(routes.get("claude.oauth"), "claude-haiku-5-5"))


class HarnessShapeTest(unittest.TestCase):
    """하네스(claude_runner.ask 스트리밍 경로)를 이 실행기로 돌리면 --fake 가짜 runner 와 같은 모양의 결과가 나온다."""

    Q = {"intent": "ask", "text": "아무 질문", "race": "Orc", "faction": "Horde", "class": "WARRIOR", "level": 12}

    def _ask(self, script, **kw):
        from wask import claude_runner as cr
        with MockMessages(script) as m:
            tr = am.MessagesTransport(FakeLease(), origin=m.origin, allowed_origins=(m.origin,))
            host = FakeHost({"mcp__wowdb__search": lambda a: (True, '{"results": []}')})
            ex = lp.LoopExecutor(tr, lambda s: host, model="claude-haiku-5-5")
            evs = []
            with mock.patch.object(claude_cli, "ClaudeCliExecutor", lambda **_kw: ex):
                res = cr.ask(self.Q, model="claude-haiku-5-5", on_event=evs.append, prefetch=False, **kw)
        return res, evs

    def test_result_shape_matches_fake_runner(self):
        from wask import service
        script = [{"reply": reply(tool_use("t1", "mcp__wowdb__search", {"query": "x"}))},
                  {"reply": reply(tool_use("a1", "StructuredOutput", ANSWER))}]
        res, evs = self._ask(script)
        fake = service.make_fake_ask(delay=0)(self.Q, on_event=lambda e: None)
        self.assertTrue(res["ok"], res)
        missing = [k for k in fake if k not in res and k not in ("src",)]
        self.assertEqual(missing, [])
        for k in ("ok", "lines", "conf", "meta", "key", "entities", "tier", "report", "sources"):
            self.assertIsInstance(res[k], type(fake[k]), k)
        self.assertEqual(res["lines"][0], "첫 줄 {s:116}")
        self.assertTrue({"total_cost_usd", "duration_ms", "num_turns"} <= set(res["meta"]))
        self.assertEqual(res["meta"]["num_turns"], 2)
        self.assertEqual(res["tool_counts"], {"mcp__wowdb__search": 1})
        self.assertEqual(len(res["wowdb"]), 1)
        dash = [e["type"] for e in evs]
        self.assertIn("init", dash)
        self.assertIn("tool_use", dash)
        self.assertIn("tool_result", dash)
        self.assertEqual(dash.count("result"), 1)

    def test_http_failure_surfaces_kind_as_error(self):
        res, _ = self._ask([{"status": 429}])
        self.assertFalse(res["ok"])
        self.assertEqual(res["error"], am.RATE_LIMITED)


class ToolHostTest(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="wask_th_", dir=TMP))

    def _servers(self):
        from wask import claude_runner as cr, wask_paths
        state = wask_paths.mcp_command("state_mcp", "--profile", str(self.d / "p.json"), "--wants", str(self.d / "p.wants.json"))
        game = wask_paths.mcp_command("game_mcp", "--rpc-dir", str(self.d / "rpc"), "--timeout", "0.2")
        local = wask_paths.mcp_command("local_mcp", "--db", str(self.d / "none.sqlite"), "--faction", "Horde",
                                       "--wowf-io-cache", str(self.d / "wio"))
        (self.d / "wiki").mkdir()
        wiki = wask_paths.mcp_command("wiki_mcp", "--wiki-dir", str(self.d / "wiki"))
        with mock.patch.object(cr, "WOWDB_PROXY", True):
            return cr._mcp_servers(state, game, local, wiki, True)

    def test_five_servers_dispatch_in_process(self):
        from wask import tool_host
        servers = self._servers()
        self.assertEqual([s.name for s in servers], ["wowdb", "wowfstate", "wowgame", "wowlocal", "wowwiki"])
        host = tool_host.build(servers)
        defs = host.list_tools(servers)
        names = {d.name for d in defs}
        self.assertEqual({i["name"]: i["mode"] for i in host.servers_info()},
                         {s.name: "in_process" for s in servers})
        for n in ("mcp__wowdb__search", "mcp__wowfstate__player_state_index", "mcp__wowgame__wow_api_search",
                  "mcp__wowlocal__local_search", "mcp__wowwiki__wiki_list"):
            self.assertIn(n, names)
        self.assertTrue(all(isinstance(d.input_schema, dict) for d in defs))
        local = host.backends["wowlocal"].obj
        self.assertEqual(local.WOWF_IO_CACHE, self.d / "wio")                         # 인스턴스 속성
        self.assertNotEqual(type(local).WOWF_IO_CACHE, self.d / "wio")                # 클래스 속성은 그대로
        self.assertEqual(local.server_faction, "Horde")
        proxy = host.backends["wowdb"].obj
        proxy.remote.call = lambda name, args: {"content": [{"type": "text", "text": f"remote {name}"}]}
        ok, body = host.call("mcp__wowdb__search", {"query": "x"}, 5)
        self.assertEqual((ok, body), (True, "remote search"))
        ok, body = host.call("mcp__wowfstate__player_state_index", {}, 5)
        self.assertTrue(ok)
        self.assertTrue(body)
        ok, body = host.call("mcp__wowlocal__local_search", {"query": "x"}, 5)
        self.assertFalse(ok)                                                            # DB 없음: 도구 오류(디스패치는 됐다)
        self.assertIn("로컬 DB", body)
        ok, body = host.call("mcp__wowwiki__wiki_list", {}, 5)
        self.assertTrue(ok, body)
        ok, body = host.call("mcp__wowgame__wow_api_search", {"query": "UnitLevel"}, 5)
        self.assertTrue(body)
        self.assertEqual(host.call("mcp__wowlocal__nope", {}, 5), (False, "허용되지 않은 도구입니다."))
        host.close()

    def test_unknown_flag_or_env_falls_back_to_stdio_and_works(self):
        from wask import tool_host, wask_paths
        (self.d / "wiki").mkdir()
        cfg = wask_paths.mcp_command("wiki_mcp", "--wiki-dir", str(self.d / "wiki"))
        odd = McpServer("wowwiki", command=cfg["command"], args=(*cfg["args"], "--bogus"), env=(("PYTHONPATH", str(HERE)),))
        self.assertIsNone(tool_host.make_in_process(odd))
        self.assertIsNone(tool_host.make_in_process(McpServer("x", command="py", args=("-m", "wask.wiki_mcp"), env=(("FOO", "1"),))))
        self.assertIsNone(tool_host.make_in_process(McpServer("x", command="py", args=("-m", "wask.other_mcp"))))
        good = McpServer("wowwiki", command=cfg["command"], args=tuple(cfg["args"]), env=(("PYTHONPATH", str(HERE)),))
        host = tool_host.build([good], in_process=False)
        try:
            defs = host.list_tools([good])
            self.assertEqual(host.servers_info()[0]["mode"], "stdio")
            self.assertIn("mcp__wowwiki__wiki_list", {d.name for d in defs})
            ok, body = host.call("mcp__wowwiki__wiki_list", {}, 10)
            self.assertTrue(ok, body)
        finally:
            host.close()

    def test_call_timeout_and_serialized_per_server(self):
        from wask import tool_host
        order = []

        class Slow:
            def handle(self, msg):
                if msg["method"] == "tools/list":
                    return {"result": {"tools": [{"name": "t", "inputSchema": {"type": "object"}}]}}
                order.append(("in", msg["params"]["arguments"]["n"]))
                time.sleep(0.3)
                order.append(("out", msg["params"]["arguments"]["n"]))
                return {"result": {"content": [{"type": "text", "text": "ok"}]}}
        be = tool_host._InProc("s", Slow())
        self.assertEqual(be.call("t", {"n": 0}, 0.05)[0], False)                       # 한도 초과는 도구 오류
        time.sleep(0.4)
        order.clear()
        ts = [threading.Thread(target=be.call, args=("t", {"n": i}, 5)) for i in range(2)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        self.assertEqual([o[0] for o in order], ["in", "out", "in", "out"])           # 같은 서버는 한 번에 한 호출


class ImportBoundaryTest(unittest.TestCase):
    """loop·anthropic_messages 는 하네스·연결 계층·도구 호스트·MCP 서버 모듈을 import 하지 않는다(36 P6 6b)."""

    def test_static_imports(self):
        import test_executor_boundary as tb
        harness = tb.harness_modules()
        for f in ("loop.py", "anthropic_messages.py"):
            names = tb.imported_names(tb.EXEC / f)
            bad = [(n, line) for n, line in names if tb.outside_executors(n, harness)]
            self.assertEqual(bad, [], f)
            self.assertFalse([n for n, _ in names if n.split(".")[0] in ("anthropic", "httpx", "requests")], f)

    def test_runtime_imports_load_no_harness_module(self):
        import test_executor_boundary as tb
        watch = sorted(tb.harness_modules() | {"anthropic", "httpx"})
        code = ("import sys; sys.path.insert(0, %r); import wask.executors.loop, wask.executors.anthropic_messages; "
                "h = %r; print(sorted(m for m in sys.modules if m in h))" % (str(HERE), watch))
        out = subprocess.run([sys.executable, "-B", "-X", "utf8", "-c", code], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout.strip(), "[]")
        for m in ("wask.tool_host", "wask.local_mcp", "wask.game_mcp", "wask.state_mcp", "wask.wiki_mcp", "wask.wowdb_proxy_mcp",
                  "wask.connect"):
            self.assertIn(m, watch)


class AnchorTest(unittest.TestCase):
    """이 묶음은 epoch 재료를 고치지 않는다(36e 2.8)."""

    def test_anchors_unchanged(self):
        from wask import claude_runner as cr, service as sv
        self.assertEqual(hashlib.sha256(cr.SYSTEM_PROMPT.encode("utf-8")).hexdigest()[:12], "62daab772287")
        self.assertEqual(sv.CACHE_SCHEMA, 2)
        p = sv.service_name_sources((HERE / "wask" / "service.py").read_text(encoding="utf-8"))
        h = hashlib.sha256()
        for n in sorted(p):
            h.update(n.encode() + b"\0" + (p[n] or "-").encode() + b"\0")
        self.assertEqual(h.hexdigest()[:16], "5cda3634d7f72b34")
        self.assertEqual(sv.compute_cache_epoch(HERE.parent.parent, db_path=None, src_dir=HERE,
                                                wiki_dir=Path(tempfile.mkdtemp(dir=TMP))), "b7bbe499efce")

    def test_new_files_are_route_signature_material_not_epoch(self):
        from wask import service as sv
        from wask.connect import routes
        for f in ("wask/executors/loop.py", "wask/executors/anthropic_messages.py", "wask/tool_host.py"):
            self.assertNotIn(f, sv.EPOCH_FILES)
            self.assertIn(f, sv.EPOCH_EXCLUDED)
            self.assertIn(f, routes.ROUTE_SIG_FILES["claude.oauth"])


if __name__ == "__main__":
    unittest.main()
