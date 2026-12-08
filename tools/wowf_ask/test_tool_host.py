"""도구 호스트(claude.oauth)와 ToolLoop 의 하드닝 시험: 시간 초과 뒤 유령 실행 차단, stdio 자식 창 없음, 도구 인자 파싱 실패, null 섞인 구조화 답.

- 유령 실행(D:/work-github/tmp/tool-audit/lock_timeout.py 의 회귀 시험): 같은 서버의 앞 호출이 잠금을 쥔 동안 한도가 지난 호출은 실행하지 않았다고 알리고,
  잠금이 풀린 뒤에도 실행하지 않는다. 기다림은 시험이 쥔 Event 로 정한다(시간에 기대지 않는다).
- 실제 쓰기 도구(wowfstate remember)와 게임 도구(wowgame wow_call)로도 같은 성질을 고정한다.
"""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "testdata"))

from wask import prompts, tool_host  # noqa: E402
from wask.executors import loop as lp  # noqa: E402
from wask.executors.base import CancelToken, McpServer, RunRequest  # noqa: E402
from wask.executors.codex_cli import to_strict  # noqa: E402
from mock_messages import MockMessages, reply, tool_use  # noqa: E402

TMP = os.environ.get("WASK_TEST_TMP") or None


class Blocker:
    """tools/call 의 n 번 호출: start 를 기록하고 gates[n] 이 열릴 때까지 기다린 뒤 done 을 기록한다(gate 가 없으면 바로 끝난다)."""

    def __init__(self):
        self.log = []
        self.gates = {}
        self.started = {}

    def handle(self, msg):
        if msg["method"] == "tools/list":
            return {"result": {"tools": [{"name": "t", "inputSchema": {"type": "object"}}]}}
        n = msg["params"]["arguments"]["n"]
        self.log.append(("start", n))
        self.started.setdefault(n, threading.Event()).set()
        g = self.gates.get(n)
        if g is not None:
            g.wait(10)
        self.log.append(("done", n))
        return {"result": {"content": [{"type": "text", "text": f"ok{n}"}]}}


def _wait_no_waiter(name: str, limit: float = 2.0) -> bool:
    end = time.monotonic() + limit
    while time.monotonic() < end:
        if not any(t.name == f"wask-tool-{name}" and t.is_alive() for t in threading.enumerate()):
            return True
        time.sleep(0.02)
    return False


class GhostExecutionTest(unittest.TestCase):
    def test_call_timed_out_while_waiting_for_lock_never_runs(self):
        srv = Blocker()
        srv.gates[0] = threading.Event()
        srv.started[0] = threading.Event()
        be = tool_host._InProc("ghost", srv)
        first = {}
        t0 = threading.Thread(target=lambda: first.update(r=be.call("t", {"n": 0}, 10)))
        t0.start()
        self.assertTrue(srv.started[0].wait(5))
        ok, body = be.call("t", {"n": 1}, 0.2)                        # 잠금을 기다리다 한도가 지난다
        self.assertFalse(ok)
        self.assertEqual(body, tool_host.TIMEOUT_NOT_RUN.format(t=0.2))
        srv.gates[0].set()                                             # 앞 호출이 끝나 잠금이 풀린다
        t0.join(5)
        self.assertEqual(first["r"], (True, "ok0"))
        self.assertTrue(_wait_no_waiter("ghost"))                     # 버려진 호출은 잠금을 잡지 않고 끝난다
        self.assertNotIn(("start", 1), srv.log)
        self.assertEqual(be.call("t", {"n": 2}, 5), (True, "ok2"))      # 잠금이 남지 않았다
        self.assertEqual(srv.log, [("start", 0), ("done", 0), ("start", 2), ("done", 2)])

    def test_call_timed_out_while_running_says_result_unknown(self):
        srv = Blocker()
        srv.gates[0] = threading.Event()
        be = tool_host._InProc("running", srv)
        ok, body = be.call("t", {"n": 0}, 0.2)
        self.assertFalse(ok)
        self.assertEqual(body, tool_host.TIMEOUT_RUNNING.format(t=0.2))
        srv.gates[0].set()
        self.assertTrue(_wait_no_waiter("running"))
        self.assertEqual(be.call("t", {"n": 1}, 5), (True, "ok1"))

    def test_three_parallel_calls_like_audit_repro(self):
        """감사 재현과 같은 모양(한 호출이 길고 둘이 기다린다): 실패로 보고한 호출은 서버에서 시작되지 않는다."""
        srv = Blocker()
        srv.gates[0] = threading.Event()
        srv.started[0] = threading.Event()
        be = tool_host._InProc("three", srv)
        res = {}
        ts = [threading.Thread(target=lambda i=i: res.update({i: be.call("t", {"n": i}, 10 if i == 0 else 0.3)})) for i in range(3)]
        ts[0].start()
        self.assertTrue(srv.started[0].wait(5))
        for t in ts[1:]:
            t.start()
        for t in ts[1:]:
            t.join(5)
        srv.gates[0].set()
        ts[0].join(5)
        self.assertTrue(_wait_no_waiter("three"))
        failed = [i for i, r in res.items() if not r[0]]
        self.assertEqual(sorted(failed), [1, 2])
        self.assertEqual([n for k, n in srv.log if k == "start"], [0])

    def test_write_tool_reported_as_timeout_is_not_saved_later(self):
        d = Path(tempfile.mkdtemp(prefix="wask_ghost_", dir=TMP))
        prof = d / "p.json"
        obj = tool_host.FACTORIES["state_mcp"](["--profile", str(prof)])
        be = tool_host._InProc("wowfstate", obj)
        self.assertTrue(be.call("remember", {"note": "첫 메모"}, 5)[0])
        be.lock.acquire()                                              # 앞 호출이 잠금을 쥐고 있는 상태
        try:
            ok, body = be.call("remember", {"note": "늦은 메모"}, 0.2)
        finally:
            be.lock.release()
        self.assertEqual((ok, body), (False, tool_host.TIMEOUT_NOT_RUN.format(t=0.2)))
        self.assertTrue(_wait_no_waiter("wowfstate"))
        ok, notes = be.call("player_notes", {}, 5)
        self.assertTrue(ok)
        self.assertIn("첫 메모", notes)
        self.assertNotIn("늦은 메모", notes)

    def test_game_call_reported_as_timeout_writes_no_request(self):
        d = Path(tempfile.mkdtemp(prefix="wask_ghost_", dir=TMP))
        rpc = d / "rpc"
        obj = tool_host.FACTORIES["game_mcp"](["--rpc-dir", str(rpc), "--timeout", "0.1"])
        be = tool_host._InProc("wowgame", obj)
        be.call("wow_call", {"api": "UnitLevel", "args": ["player"]}, 5)
        reqs = sorted(p.name for p in rpc.glob("*.req.json"))
        self.assertEqual(reqs, ["c1.req.json"])                         # 양성 대조: 잠금이 비면 요청 파일을 쓴다
        be.lock.acquire()
        try:
            ok, body = be.call("wow_call", {"api": "UnitLevel", "args": ["player"]}, 0.2)
        finally:
            be.lock.release()
        self.assertEqual((ok, body), (False, tool_host.TIMEOUT_NOT_RUN.format(t=0.2)))
        self.assertTrue(_wait_no_waiter("wowgame"))
        self.assertEqual(sorted(p.name for p in rpc.glob("*.req.json")), ["c1.req.json"])


class StdioWindowTest(unittest.TestCase):
    def test_popen_kw_by_platform(self):
        self.assertEqual(tool_host.stdio_popen_kw("nt"), {"creationflags": 0x08000000})
        self.assertEqual(tool_host.stdio_popen_kw("posix"), {})

    def test_stdio_child_gets_creationflags_from_host(self):
        d = Path(tempfile.mkdtemp(prefix="wask_th_", dir=TMP))
        (d / "wiki").mkdir()
        from wask import wask_paths
        cfg = wask_paths.mcp_command("wiki_mcp", "--wiki-dir", str(d / "wiki"))
        srv = McpServer("wowwiki", command=cfg["command"], args=tuple(cfg["args"]), env=(("PYTHONPATH", str(HERE)),))
        seen = {}

        def popen(cmd, **kw):
            seen.update(kw)
            return subprocess.Popen(cmd, **kw)
        host = tool_host.build([srv], in_process=False, popen=popen)
        try:
            defs = host.list_tools([srv])
            self.assertIn("mcp__wowwiki__wiki_list", {x.name for x in defs})
        finally:
            host.close()
        if os.name == "nt":
            self.assertEqual(seen.get("creationflags"), 0x08000000)
        else:
            self.assertNotIn("creationflags", seen)


class ToolArgsTest(unittest.TestCase):
    def test_tool_args_rules(self):
        self.assertEqual(lp.tool_args(None), ({}, None))
        self.assertEqual(lp.tool_args({"q": 1}), ({"q": 1}, None))
        self.assertEqual(lp.tool_args('{"q": 1}'), ({"q": 1}, None))
        self.assertEqual(lp.tool_args(""), ({}, None))
        self.assertEqual(lp.tool_args('{"q": '), (None, lp.BAD_ARGS_JSON_BODY))
        self.assertEqual(lp.tool_args("[1]"), (None, lp.BAD_ARGS_TYPE_BODY))
        self.assertEqual(lp.tool_args([1]), (None, lp.BAD_ARGS_TYPE_BODY))

    def test_host_refuses_bad_args_without_dispatch(self):
        srv = Blocker()
        host = tool_host.ToolHost()
        be = tool_host._InProc("s", srv)
        host.backends["s"] = be
        host.routes["mcp__s__t"] = (be, "t")
        self.assertEqual(host.call("mcp__s__t", '{"n": ', 5), (False, lp.BAD_ARGS_JSON_BODY))
        self.assertEqual(host.call("mcp__s__t", 7, 5), (False, lp.BAD_ARGS_TYPE_BODY))
        self.assertEqual(host.call("mcp__s__t", '{"n": 3}', 5), (True, "ok3"))
        self.assertEqual(srv.log, [("start", 3), ("done", 3)])


class _Host:
    def __init__(self):
        self.calls = []

    def list_tools(self, servers):
        return [lp.ToolDef("mcp__wowlocal__local_search", "d", {"type": "object"})]

    def call(self, name, args, timeout):
        self.calls.append(args)
        return True, "ok"

    def close(self):
        pass


def _run(script, schema, tools=("mcp__wowlocal__local_search",)):
    from test_loop_executor import transport
    evs = []
    host = _Host()
    req = RunRequest(system="S", prompt="q", tools=tuple(tools), schema=schema, model="claude-haiku-5-5", tier="deep")
    with MockMessages(script) as m:
        tr = transport(origin=m.origin, allowed_origins=(m.origin,), sleep=lambda s: None)
        res = lp.LoopExecutor(tr, lambda s: host).run(req, evs.append, CancelToken())
        sent = list(m.requests)
    return res, evs, host, sent


class LoopHardeningTest(unittest.TestCase):
    def test_bad_json_args_return_error_body_and_skip_dispatch(self):
        ans = {"lines": ["x"], "conf": "mid"}
        script = [{"reply": reply(tool_use("t1", "mcp__wowlocal__local_search", '{"q": '))},
                  {"reply": reply(tool_use("a1", "StructuredOutput", ans))}]
        res, evs, host, sent = _run(script, prompts.FAST_SCHEMA)
        self.assertEqual(host.calls, [])
        tr = sent[1][1]["messages"][2]["content"][0]
        self.assertTrue(tr["is_error"])
        self.assertEqual(tr["content"], lp.BAD_ARGS_JSON_BODY)
        ends = [e for e in evs if e["type"] == "tool_end" and not e["answer"]]
        self.assertEqual([(e["ok"], e["body"]) for e in ends], [(False, lp.BAD_ARGS_JSON_BODY)])

    def test_json_string_args_are_parsed(self):
        ans = {"lines": ["x"], "conf": "mid"}
        script = [{"reply": reply(tool_use("t1", "mcp__wowlocal__local_search", '{"q": "a"}'))},
                  {"reply": reply(tool_use("a1", "StructuredOutput", ans))}]
        _res, _evs, host, _sent = _run(script, prompts.FAST_SCHEMA)
        self.assertEqual(host.calls, [{"q": "a"}])

    def test_strict_shaped_answer_with_nulls_passes_original_schema(self):
        for name in ("FAST_SCHEMA", "SCHEMA", "SALVAGE_SCHEMA", "VERIFY_SCHEMA"):
            schema = getattr(prompts, name)
            strict = to_strict(schema)
            req_keys = set(schema.get("required") or ())
            opt = [k for k in schema["properties"] if k not in req_keys]
            if not opt:
                continue
            base = {k: v for k, v in self._valid(schema).items()}
            ans = dict(base, **{k: None for k in opt})                 # strict 스키마가 허용하는 꼴: 선택 속성은 null
            self.assertEqual(set(ans), set(strict["properties"]), name)
            self.assertTrue(lp.schema_errors(ans, schema), f"{name}: null 이 원 스키마에서 거부돼야 시험이 의미 있다")
            res, evs, _h, _s = _run([{"reply": reply(tool_use("a1", "StructuredOutput", ans))}], schema)
            fin = evs[-1]
            self.assertEqual((fin["is_error"], fin["subtype"]), (False, "success"), name)
            self.assertEqual(fin["data"], base, name)                    # 최종 data 는 null 을 지운 값
            self.assertNotIn("schema_reject", [e["type"] for e in evs], name)

    @staticmethod
    def _valid(schema):
        def sample(s):
            t = s.get("type")
            if "enum" in s:
                return s["enum"][0]
            if t == "object":
                return {k: sample(v) for k, v in (s.get("properties") or {}).items() if k in (s.get("required") or ())}
            return {"array": [], "string": "x", "integer": 1, "number": 1, "boolean": False}.get(t, "x")
        return sample(schema)

    def test_route_id_and_caps_are_constructor_args(self):
        ex = lp.LoopExecutor(None, lambda s: None)
        self.assertEqual((ex.route_id, ex.caps), ("claude_oauth", lp.CAPS))
        caps = lp.CAPS.__class__(**{**lp.CAPS.__dict__, "web": "client"})
        ex2 = lp.LoopExecutor(None, lambda s: None, route_id="other", caps=caps)
        self.assertEqual((ex2.route_id, ex2.caps.web), ("other", "client"))
        self.assertEqual(ex.caps.web, "none")


if __name__ == "__main__":
    unittest.main()
