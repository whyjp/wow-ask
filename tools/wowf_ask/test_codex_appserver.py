"""CodexAppServerExecutor(docs/36a 4.3, 36b 6.2): JSON-RPC 클라이언트, 공유 프로세스, 이벤트 대응, 격리, 서버 요청 응답, 취소·재시작, 한도, 동적 도구,
전송 선택과 서명. 가짜 app-server(testdata/fake_cli/fake_codex_appserver.py)로만 돈다.

python -X utf8 -m unittest test_codex_appserver   (tools/wowf_ask 폴더에서. 실제 codex 를 부르지 않는다)
"""
import os as _os_agy
_os_agy.environ.setdefault("WASK_ENABLE_AGY", "1")   # agy 경로는 기본 꺼짐(routes.OPT_IN). 시험은 켠 상태에서 돈다
import test_support_guard as testguard

testguard.install()       # 실제 벤더 CLI 실행 시도를 막는다(단독 실행에서도)
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import wask.claude_runner as cr  # noqa: E402
import wask.service as sv  # noqa: E402
from wask.connect import codex_auth, errors, routes  # noqa: E402
from wask.connect.status import AuthContext  # noqa: E402
from wask.executors import codex_appserver as ap  # noqa: E402
from wask.executors import codex_cli as cx  # noqa: E402
from wask.executors.base import CancelToken, McpServer, RunRequest, RunResult  # noqa: E402
from wask.executors.loop import ToolDef  # noqa: E402
from test_codex_route import acked, runtime, store  # noqa: E402
from test_service import BASE_Q  # noqa: E402

FAKE = HERE / "testdata" / "fake_cli" / "fake_codex_appserver.py"
FAKE_EXEC = HERE / "testdata" / "fake_cli" / "fake_codex.py"
TMP_ROOT = os.environ.get("WASK_TEST_TMP") or None
SENTINEL = "sk-test-SENTINEL-not-a-real-key"
LEAKS = ("someone@", "example.com", "SECRETNAME", "secret.txt", "SECRET-CONTENT")
SCHEMA = {"type": "object", "properties": {"lines": {"type": "array", "items": {"type": "string"}}, "conf": {"type": "string", "enum": ["high", "mid", "low"]},
                                           "src": {"type": "string"}}, "required": ["lines", "conf"]}
DEEP_SCHEMA = {"type": "object", "properties": {**SCHEMA["properties"], "report": {"type": "object", "properties": {"title": {"type": "string"}}}},
               "required": ["lines", "conf"]}
SYSTEM = "시스템 프롬프트 \"따옴표\" \\ 역슬래시\r\n둘째 줄\t탭 ✓"
PROMPT = "[캐릭터] 인간\n[질문] 어디서 구하나요?"
TOOLS = ("mcp__wowlocal__local_place", "mcp__wowlocal__local_npc", "mcp__wowwiki__wiki_get")
SERVERS = (McpServer("wowlocal", "python", ("-X", "utf8", "-m", "wask.local_mcp", "--db", "D:/데이터 폴더/local.sqlite"), env=(("WOWF_X", "한글 값"),)),
           McpServer("wowwiki", "python", ("-m", "wask.wiki_mcp")),
           McpServer("wowgame", "python", ("g.py",)))


def fake_argv(scenario, *extra):
    return [sys.executable, str(FAKE), "--scenario", scenario, *extra]


class FakeHost:
    def __init__(self):
        self.calls = []
        self.closed = False

    def list_tools(self, servers):
        return [ToolDef("mcp__wowlocal__local_place", "장소", {"type": "object", "properties": {"name": {"type": "string"}}}),
                ToolDef("mcp__wowgame__game_cmd", "게임", {"type": "object"})]

    def call(self, name, args, timeout=None):
        self.calls.append((name, args))
        return True, "tool body"

    def close(self):
        self.closed = True


class Rig:
    def __init__(self, test, scenario, *, env=None, custom=None, tools=TOOLS, servers=SERVERS, schema=SCHEMA, model=None, system=SYSTEM, blocked=None,
                 dynamic=False, effort=None, workdir=True, web_mcp=None, interrupt_wait=None, fallback=None):
        self.tmpdir = tempfile.TemporaryDirectory(dir=TMP_ROOT, ignore_cleanup_errors=True)
        test.addCleanup(self.tmpdir.cleanup)
        test.addCleanup(ap.shutdown_all)
        root = Path(self.tmpdir.name)
        self.work = root / "작업 폴더"
        self.work.mkdir()
        self.record = root / "record.jsonl"
        self.pidfile = root / "pids.txt"
        env = dict(os.environ if env is None else env)
        loc = codex_auth.CodexLocator(environ=env, custom=custom if custom is not None else
                                      fake_argv(scenario, "--record", str(self.record), "--pidfile", str(self.pidfile)))
        self.spawner = codex_auth.CodexSpawner(loc, environ=env)
        self.holder, self.violations, self.events, self.rates = [], [], [], []
        self.host = FakeHost()
        kw = {} if interrupt_wait is None else {"interrupt_wait": interrupt_wait}
        kw["fallback"] = fallback
        self.executor = ap.CodexAppServerExecutor(popen=self.spawner.popen, take_refusal=self.spawner.take_refusal, proc_holder=self.holder,
                                                  blocked=blocked, on_violation=self.violations.append, dynamic=dynamic, effort=effort,
                                                  tool_host_factory=lambda servers: self.host, on_rate_limits=self.rates.append, web_mcp=web_mcp, **kw)
        self.req = RunRequest(system=system, prompt=PROMPT, tools=tuple(tools), mcp_servers=tuple(servers), schema=schema, model=model, tier="deep",
                              workdir=self.work if workdir else None)
        self.cancel = CancelToken()

    def run(self, cancel=None):
        self.events = []
        self.result = self.executor.run(self.req, self.events.append, cancel or self.cancel)
        return self.result

    def recorded(self) -> list:
        if not self.record.exists():
            return []
        return [json.loads(x) for x in self.record.read_text(encoding="utf-8").splitlines() if x.strip()]

    def sent(self, method) -> list:
        return [r["params"] for r in self.recorded() if r.get("method") == method]

    def replies(self) -> dict:
        return {r["reply_to"]: r["reply"] for r in self.recorded() if "reply_to" in r}

    def pids(self) -> list:
        return self.pidfile.read_text(encoding="utf-8").split() if self.pidfile.exists() else []

    def types(self):
        return [e["type"] for e in self.events]

    def finals(self):
        return [e for e in self.events if e["type"] == "final"]

    def everything(self) -> str:
        return json.dumps(self.events, ensure_ascii=False) + repr(self.result) + repr(self.violations)


def pid_alive(pid: int) -> bool:
    if sys.platform == "win32":
        import ctypes
        h = ctypes.windll.kernel32.OpenProcess(0x1000 | 0x00100000, False, pid)      # QUERY_LIMITED_INFORMATION | SYNCHRONIZE
        if not h:
            return False
        try:
            return ctypes.windll.kernel32.WaitForSingleObject(h, 0) == 0x102     # WAIT_TIMEOUT: 아직 살아 있다
        finally:
            ctypes.windll.kernel32.CloseHandle(h)
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def wait_dead(pid: int, limit: float = 10.0) -> bool:
    end = time.time() + limit
    while time.time() < end:
        if not pid_alive(pid):
            return True
        time.sleep(0.05)
    return False


class ProtocolTest(unittest.TestCase):
    def test_success_maps_events_partial_and_usage(self):
        r = Rig(self, "ok")
        res = r.run()
        self.assertEqual(res.end, "completed", r.everything())
        t = r.types()
        self.assertEqual([x for x in t if x != "mark"][0], "session")
        self.assertIn("tool_start", t)
        self.assertIn("thinking", t)
        i = t.index("final")
        marks = [e for e in r.events if e["type"] == "mark"]
        self.assertEqual([m["name"] for m in marks], ["spawn", "first_output", "compose_start"])
        self.assertLess(t.index("tool_end"), [n for n, e in enumerate(r.events) if e.get("name") == "compose_start"][0])
        parts = "".join(e["delta"] for e in r.events if e["type"] == "partial")
        self.assertEqual(json.loads(parts), {"lines": ["fake answer"], "conf": "high"})
        self.assertEqual(r.events[i]["data"], {"lines": ["fake answer"], "conf": "high"})
        ts = [e for e in r.events if e["type"] == "tool_start"][0]
        self.assertEqual((ts["name"], ts["input"], ts["batch"]), ("mcp__wowlocal__local_place", {"name": "x"}, 1))
        te = [e for e in r.events if e["type"] == "tool_end"][0]
        self.assertEqual((te["ok"], te["body"]), (True, '{"found":true}'))
        tm = res.extras["timing"]
        self.assertEqual(tm["usage"], {"input_tokens": 1000, "output_tokens": 50, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 400,
                                       "reasoning_tokens": 10})
        self.assertEqual(tm["transport"], "appserver")
        self.assertEqual(sorted(m["name"] for m in tm["mcp"]), ["wowlocal", "wowwiki"])
        self.assertTrue(all(m["status"] == "connected" for m in tm["mcp"]))
        self.assertEqual(tm["mcp_failed"], 0)
        self.assertNotIn("tool_lost", tm)
        self.assertIsNone(res.extras["estimate"]["cost_usd"])
        self.assertTrue(ap.CodexAppServerExecutor.caps.partial)

    def test_process_argv_and_initialize(self):
        r = Rig(self, "ok")
        r.run()
        argv = [x for x in r.recorded() if "argv" in x][0]["argv"]
        self.assertEqual(argv[-3:], ["app-server", "--listen", "stdio://"])
        cs = [argv[i + 1] for i, a in enumerate(argv[:-1]) if a == "-c"]
        for key in cx.QUIET_KEYS:
            self.assertIn(f"{key}=false", cs)
        self.assertIn("features.shell_tool=false", cs)
        self.assertIn('approval_policy="never"', cs)
        self.assertIn(f"thread_unload_delay_secs={ap.UNLOAD_DELAY_S}", cs)
        init = r.sent("initialize")[0]
        self.assertTrue(init["capabilities"]["experimentalApi"])
        self.assertEqual(sorted(init["capabilities"]["optOutNotificationMethods"]), sorted(ap.OPT_OUT))
        self.assertEqual(len(r.sent("model/list")), 1)
        cwd = [x for x in r.recorded() if "argv" in x][0]["cwd"]
        self.assertNotEqual(os.path.normcase(cwd), os.path.normcase(os.getcwd()))      # 프로세스 작업 폴더는 빈 임시 폴더

    def test_thread_and_turn_params(self):
        r = Rig(self, "ok", schema=DEEP_SCHEMA)
        r.req = r.req.__class__(**{**r.req.__dict__, "schema": {**DEEP_SCHEMA, "properties": {**DEEP_SCHEMA["properties"],
                                                                                               "lines": {"type": "array", "items": {"type": "string"}}}}})
        r.run()
        th = r.sent("thread/start")[0]
        self.assertEqual((th["ephemeral"], th["sandbox"], th["approvalPolicy"]), (True, "read-only", "never"))
        self.assertEqual(os.path.normcase(th["cwd"]), os.path.normcase(str(r.work)))
        self.assertEqual(th["baseInstructions"], SYSTEM + cx.SHAPE_NOTE)
        self.assertEqual(th["model"], "gpt-9-sol")                                   # 요청에 모델이 없으면 model/list 의 기본 모델
        cfg = th["config"]
        self.assertEqual(cfg["web_search"], "disabled")
        self.assertEqual(sorted(k for k in cfg if k.startswith("mcp_servers.")), ["mcp_servers.wowlocal", "mcp_servers.wowwiki"])
        loc = cfg["mcp_servers.wowlocal"]
        self.assertEqual(loc["enabled_tools"], ["local_place", "local_npc"])
        self.assertEqual(loc["default_tools_approval_mode"], "approve")
        self.assertEqual(loc["env"], {"WOWF_X": "한글 값"})
        self.assertEqual(loc["args"][-1], "D:/데이터 폴더/local.sqlite")
        self.assertNotIn("dynamicTools", th)
        tu = r.sent("turn/start")[0]
        self.assertEqual(tu["input"], [{"type": "text", "text": PROMPT}])
        self.assertEqual(tu["effort"], "low")                                       # 기본 모델의 기본 깊이
        self.assertFalse(tu["outputSchema"]["additionalProperties"])
        self.assertEqual(sorted(tu["outputSchema"]["required"]), sorted(tu["outputSchema"]["properties"]))
        self.assertEqual(r.sent("thread/unsubscribe"), [{"threadId": "thr_1"}])

    def test_explicit_model_and_effort_win(self):
        r = Rig(self, "ok", model="gpt-9-luna", effort="high")
        r.run()
        self.assertEqual(r.sent("thread/start")[0]["model"], "gpt-9-luna")
        self.assertEqual(r.sent("turn/start")[0]["effort"], "high")

    def test_model_list_failure_leaves_model_unset(self):
        r = Rig(self, "no_model_list")
        self.assertEqual(r.run().end, "completed")
        self.assertNotIn("model", r.sent("thread/start")[0])
        self.assertNotIn("effort", r.sent("turn/start")[0])

    def test_web_search_live_only_when_requested(self):
        r = Rig(self, "web", tools=(*TOOLS, "WebSearch", "WebFetch"))
        self.assertEqual(r.run().end, "completed", r.everything())
        self.assertEqual(r.sent("thread/start")[0]["config"]["web_search"], "live")
        names = [(e["name"], e["input"]) for e in r.events if e["type"] == "tool_start"]
        self.assertEqual(names, [("WebSearch", {"query": "q"}), ("WebFetch", {"url": "https://example.org/a"})])

    def test_web_search_item_without_request_is_a_violation(self):
        r = Rig(self, "web")
        res = r.run()
        self.assertEqual(res.error.message, errors.ISOLATION_VIOLATION)
        self.assertEqual(res.extras["timing"]["err_detail"], "item:webSearch")

    def test_wowweb_server_only_with_webfetch(self):
        web = McpServer("wowweb", "python", ("-m", "wask.wowweb_mcp"))
        r = Rig(self, "ok", tools=(*TOOLS, "WebFetch"), web_mcp=web)
        r.run()
        cfg = r.sent("thread/start")[0]["config"]
        self.assertEqual(cfg["mcp_servers.wowweb"]["enabled_tools"], ["web_fetch"])
        self.assertIn("[웹 도구]", r.sent("thread/start")[0]["baseInstructions"])
        r2 = Rig(self, "ok", web_mcp=web)
        r2.run()
        self.assertNotIn("mcp_servers.wowweb", r2.sent("thread/start")[0]["config"])

    def test_commentary_message_is_not_partial(self):
        r = Rig(self, "commentary_then_answer")
        self.assertEqual(r.run().end, "completed", r.everything())
        self.assertEqual([e["name"] for e in r.events if e["type"] == "mark"].count("compose_start"), 1)
        parts = "".join(e["delta"] for e in r.events if e["type"] == "partial")
        self.assertEqual(json.loads(parts)["lines"], ["fake answer"])
        self.assertEqual(r.finals()[0]["data"]["lines"], ["fake answer"])

    def test_text_answer_without_schema(self):
        r = Rig(self, "text_answer", schema=None)
        self.assertEqual(r.run().end, "completed")
        self.assertNotIn("partial", r.types())
        self.assertEqual(r.finals()[0]["text"], "plain text answer")
        self.assertNotIn("outputSchema", r.sent("turn/start")[0])

    def test_nulls_are_stripped_and_bad_output_is_error(self):
        r = Rig(self, "nulls")
        r.run()
        self.assertEqual(r.finals()[0]["data"], {"lines": ["fake answer"], "conf": "high"})
        r2 = Rig(self, "bad_output")
        r2.run()
        self.assertEqual((r2.finals()[0]["is_error"], r2.finals()[0]["subtype"]), (True, "bad_output"))

    def test_malformed_lines_and_unknown_notifications_are_skipped(self):
        for scen in ("malformed", "unknown_notes"):
            r = Rig(self, scen)
            self.assertEqual(r.run().end, "completed", (scen, r.everything()))
            self.assertFalse(r.finals()[0]["is_error"], scen)

    def test_schema_unsupported_refuses_before_spawn(self):
        r = Rig(self, "ok", schema={"type": "object", "properties": {"x": {"description": "타입 없음"}}})
        res = r.run()
        self.assertEqual(res.error.message, cx.E_SCHEMA_UNSUPPORTED)
        self.assertEqual(r.pids(), [])

    def test_no_workdir_uses_an_empty_temp_folder(self):
        r = Rig(self, "ok", workdir=False)
        self.assertEqual(r.run().end, "completed")
        cwd = r.sent("thread/start")[0]["cwd"]
        self.assertTrue(cwd)
        self.assertFalse(os.path.exists(cwd))           # 끝나면 지운다


class ProcessTest(unittest.TestCase):
    def test_process_is_reused_between_queries(self):
        r = Rig(self, "ok")
        r.run()
        r.run()
        self.assertEqual(len(r.pids()), 1)
        self.assertEqual(len(r.sent("thread/start")), 2)
        self.assertEqual(len(r.sent("initialize")), 1)
        self.assertEqual(r.sent("thread/unsubscribe"), [{"threadId": "thr_1"}, {"threadId": "thr_2"}])

    def test_concurrent_queries_share_one_process(self):
        r = Rig(self, "ok")
        out = []

        def one():
            ev = []
            out.append((r.executor.run(r.req, ev.append, CancelToken()), ev))
        ths = [threading.Thread(target=one) for _ in range(3)]
        for t in ths:
            t.start()
        for t in ths:
            t.join(30)
        self.assertEqual(len(out), 3)
        for res, ev in out:
            self.assertEqual(res.end, "completed")
            self.assertEqual([e for e in ev if e["type"] == "final"][0]["data"]["lines"], ["fake answer"])
            self.assertEqual(sum(1 for e in ev if e["type"] == "session"), 1)    # 자기 thread 의 이벤트만 받는다
        self.assertEqual(len(r.pids()), 1)

    def test_dead_process_ends_the_query_and_restarts_next_time(self):
        r = Rig(self, "die")
        res = r.run()
        self.assertEqual(res.end, "error")
        self.assertTrue(res.error.message.startswith("no result"), res.error)
        self.assertNotIn("final", r.types())
        r.run()
        self.assertEqual(len(r.pids()), 2)

    def test_init_failure_is_no_result(self):
        r = Rig(self, "init_fail")
        res = r.run()
        self.assertEqual((res.end, res.error.message), ("error", "no result (app-server start failed)"))
        self.assertTrue(wait_dead(int(r.pids()[0])))

    def test_missing_cli_is_not_found(self):
        r = Rig(self, "ok", env={"PATH": ""}, custom="")
        res = r.run()
        self.assertEqual((res.end, res.error.kind, res.error.message), ("error", "not_found", errors.CLI_MISSING))

    def test_blocked_route_does_not_spawn(self):
        r = Rig(self, "ok", blocked=lambda: "isolation_violation")
        res = r.run()
        self.assertEqual(res.error.message, errors.ISOLATION_VIOLATION)
        self.assertEqual(r.pids(), [])

    def test_idle_server_is_closed(self):
        r = Rig(self, "ok")
        r.executor.idle_s = 0.0
        r.run()
        pid = int(r.pids()[0])
        ap._reap_idle()
        self.assertTrue(wait_dead(pid))
        r.run()
        self.assertEqual(len(r.pids()), 2)

    def test_shutdown_all_kills_the_process(self):
        r = Rig(self, "ok")
        r.run()
        pid = int(r.pids()[0])
        ap.shutdown_all()
        self.assertTrue(wait_dead(pid))

    def test_child_environment_has_no_auth_variables(self):
        env = dict(os.environ)
        env.update(OPENAI_API_KEY=SENTINEL, CODEX_API_KEY=SENTINEL, ANTHROPIC_API_KEY=SENTINEL)
        r = Rig(self, "ok", env=env)
        r.run()
        names = [x for x in r.recorded() if "env_names" in x][0]["env_names"]
        for k in ("OPENAI_API_KEY", "CODEX_API_KEY", "ANTHROPIC_API_KEY"):
            self.assertNotIn(k, names)
        self.assertNotIn(SENTINEL, json.dumps(r.recorded()))


class CancelTest(unittest.TestCase):
    def test_cancel_sends_turn_interrupt_and_keeps_the_process(self):
        r = Rig(self, "hang")
        threading.Timer(1.0, lambda: r.cancel.cancel("stalled")).start()
        res = r.run()
        self.assertEqual(res.end, "cancelled", r.everything())
        self.assertEqual(len(r.sent("turn/interrupt")), 1)
        self.assertNotIn("final", r.types())
        self.assertTrue(res.extras["timing"]["exit"]["killed"] is False)
        self.assertTrue(pid_alive(int(r.pids()[0])))

    def test_proc_holder_gets_a_query_handle_not_the_process(self):
        r = Rig(self, "hang")
        threading.Timer(1.0, lambda: r.holder[0].kill()).start()
        res = r.run()
        self.assertEqual(res.end, "cancelled")
        self.assertEqual(len(r.holder), 1)
        self.assertIsInstance(r.holder[0], ap._QueryHandle)
        self.assertTrue(pid_alive(int(r.pids()[0])))

    def test_interrupt_without_answer_gives_up_after_the_wait(self):
        r = Rig(self, "hang", interrupt_wait=0.5)
        r.executor.interrupt_wait = 0.5
        orig = ap.AppServer.notify_request
        ap.AppServer.notify_request = lambda self, m, p: None if m == "turn/interrupt" else orig(self, m, p)
        try:
            threading.Timer(0.5, lambda: r.cancel.cancel("hard_cap")).start()
            t0 = time.time()
            res = r.run()
        finally:
            ap.AppServer.notify_request = orig
        self.assertEqual(res.end, "cancelled")
        self.assertLess(time.time() - t0, 8)


class IsolationTest(unittest.TestCase):
    def check_violation(self, scen, detail, **kw):
        r = Rig(self, scen, **kw)
        res = r.run()
        self.assertEqual((res.end, res.error.message), ("error", errors.ISOLATION_VIOLATION), r.everything())
        self.assertEqual(res.extras["timing"]["err_detail"], detail)
        self.assertNotIn("final", r.types())
        self.assertNotIn("fake answer", r.everything())
        self.assertEqual(r.violations, [errors.ISOLATION_VIOLATION])
        for leak in LEAKS:
            self.assertNotIn(leak, r.everything(), leak)
        self.assertTrue(wait_dead(int(r.pids()[0])))          # 위반이면 공유 프로세스를 끝낸다
        return r

    def test_command_execution_item(self):
        self.check_violation("shell", "item:commandExecution")

    def test_file_change_item(self):
        self.check_violation("file_change", "item:fileChange")

    def test_tool_outside_allowlist(self):
        self.check_violation("tool_outside", "item:tool_outside_allowlist")

    def test_command_approval_request_is_declined(self):
        r = self.check_violation("approval_cmd", "item:commandExecution")
        self.assertEqual(r.replies().get("item/commandExecution/requestApproval"), {"decision": "decline"})

    def test_dynamic_call_outside_allowlist(self):
        self.check_violation("dynamic_outside", "item:tool_outside_allowlist", dynamic=True)

    def test_dynamic_item_without_dynamic_mode(self):
        self.check_violation("dynamic", "item:dynamicToolCall")

    def test_other_server_requests_are_answered(self):
        r = Rig(self, "requests")
        self.assertEqual(r.run().end, "completed", r.everything())
        rep = r.replies()
        self.assertEqual(rep["item/permissions/requestApproval"], {"permissions": {}, "scope": "turn"})
        self.assertEqual(rep["item/tool/requestUserInput"], {"answers": {}})
        self.assertEqual(rep["future/unknownRequest"]["error"]["code"], -32601)
        el = [x["reply"] for x in r.recorded() if x.get("reply_to") == "mcpServer/elicitation/request"]
        self.assertEqual([e["action"] for e in el], ["accept", "decline"])      # 허용 서버(wowlocal)만 수락


class ErrorTest(unittest.TestCase):
    def test_usage_limit_gives_limit_structure_and_feeds_usage(self):
        r = Rig(self, "rate_limited")
        res = r.run()
        f = r.finals()[0]
        self.assertEqual((f["is_error"], f["subtype"]), (True, errors.RATE_LIMITED))
        lim = res.extras["timing"]["limit"]
        self.assertEqual((lim["reason"], lim["scope"], lim["source"]), ("quota_exhausted", "personal", "codex.appserver"))
        self.assertGreater(lim["resets_at"], time.time())
        self.assertEqual(len(r.rates), 1)
        self.assertEqual(r.rates[0]["rateLimits"]["primary"]["usedPercent"], 100)

    def test_rate_limit_notification_reaches_the_sink_on_success(self):
        r = Rig(self, "ok_rate")
        self.assertEqual(r.run().end, "completed")
        self.assertEqual(len(r.rates), 1)
        self.assertNotIn("limit", r.result.extras["timing"])

    def test_retried_error_does_not_fail(self):
        r = Rig(self, "retry_then_ok")
        r.run()
        self.assertFalse(r.finals()[0]["is_error"])

    def test_classified_failures(self):
        for scen, code in (("auth_failed", errors.AUTH_REQUIRED), ("net_failed", errors.TRANSIENT_NETWORK), ("schema_rejected", cx.E_ADAPTER_SCHEMA)):
            r = Rig(self, scen)
            r.run()
            self.assertEqual(r.finals()[0]["subtype"], code, scen)
            self.assertNotIn("limit", r.result.extras["timing"], scen)

    def test_mcp_startup_failure_is_reported_as_tool_lost(self):
        r = Rig(self, "mcp_fail")
        res = r.run()
        self.assertEqual(res.end, "completed")
        tm = res.extras["timing"]
        self.assertEqual(tm["mcp_failed"], 1)
        self.assertEqual(tm["tool_lost"], {"code": "mcp_startup_failed", "servers": ["wowwiki"]})
        self.assertIn({"name": "wowwiki", "status": "failed"}, tm["mcp"])
        for leak in LEAKS:
            self.assertNotIn(leak, json.dumps(tm), leak)


class UnitTest(unittest.TestCase):
    def test_limit_view(self):
        now = 1_000_000
        snap = {"rateLimits": {"limitId": "codex", "primary": {"usedPercent": 30, "resetsAt": now + 100},
                               "secondary": {"usedPercent": 100, "resetsAt": now + 5000}}}
        self.assertEqual(ap.limit_view("usageLimitExceeded", snap, now),
                         {"reason": "quota_exhausted", "resets_at": now + 5000, "scope": "personal", "source": "codex.appserver"})
        self.assertEqual(ap.limit_view("rateLimitExceeded", None, now)["reason"], "rate_limited")
        self.assertEqual(ap.limit_view("serverOverloaded", None, now)["reason"], "overloaded")
        self.assertIsNone(ap.limit_view("unauthorized", snap, now))
        self.assertIsNone(ap.limit_view({"httpConnectionFailed": {"httpStatusCode": 429}}, snap, now))
        other = {"rateLimits": {"limitId": "gpt-x", "primary": {"usedPercent": 100, "resetsAt": now - 600}}}
        self.assertEqual(ap.limit_view("usageLimitExceeded", other, now), {"reason": "quota_exhausted", "resets_at": None, "scope": "model_group",
                                                                           "source": "codex.appserver"})

    def test_classify_error(self):
        self.assertEqual(ap.classify_error({"codexErrorInfo": "usageLimitExceeded"}), errors.RATE_LIMITED)
        self.assertEqual(ap.classify_error({"codexErrorInfo": {"responseStreamDisconnected": {"httpStatusCode": None}}}), errors.TRANSIENT_NETWORK)
        self.assertEqual(ap.classify_error({"codexErrorInfo": "unauthorized"}), errors.AUTH_REQUIRED)
        self.assertEqual(ap.classify_error({"message": "too many requests"}), errors.RATE_LIMITED)
        self.assertEqual(ap.classify_error(None), "turn_failed")

    def test_process_argv_has_no_user_values(self):
        argv = ap.process_argv()
        self.assertEqual(argv[0], "codex")
        self.assertNotIn("--ignore-user-config", argv)        # app-server 에는 없는 인자다(모델·깊이를 늘 인자로 준다)


class DynamicTest(unittest.TestCase):
    def test_dynamic_tools_dispatch_to_the_tool_host(self):
        r = Rig(self, "dynamic", dynamic=True)
        res = r.run()
        self.assertEqual(res.end, "completed", r.everything())
        th = r.sent("thread/start")[0]
        self.assertEqual([d["name"] for d in th["dynamicTools"]], ["wowlocal__local_place"])     # 요청에 없는 도구는 주지 않는다(이름에 mcp__ 를 쓰지 않는다)
        self.assertFalse([k for k in th["config"] if k.startswith("mcp_servers.")])
        self.assertEqual(r.host.calls, [("mcp__wowlocal__local_place", {"name": "x"})])
        self.assertEqual(r.replies()["item/tool/call"], {"contentItems": [{"type": "inputText", "text": "tool body"}], "success": True})
        te = [e for e in r.events if e["type"] == "tool_end"][0]
        self.assertEqual((te["name"], te["ok"], te["body"]), ("mcp__wowlocal__local_place", True, "tool body"))
        self.assertTrue(r.host.closed)

    def test_dynamic_call_budget(self):
        r = Rig(self, "dynamic", dynamic=True)
        r.req = RunRequest(**{**r.req.__dict__, "max_turns": 1})
        orig = r.executor._server_request
        r.executor._server_request = lambda srv, msg, parser, host, used, cap: orig(srv, msg, parser, host, 1, cap)
        r.run()
        self.assertEqual(r.host.calls, [])
        self.assertFalse(r.replies()["item/tool/call"]["success"])

    def test_dynamic_names(self):
        self.assertEqual(ap.dynamic_name("mcp__wowlocal__local_place"), "wowlocal__local_place")
        self.assertEqual(ap.canon_name("wowlocal__local_place"), "mcp__wowlocal__local_place")
        self.assertEqual(ap.canon_name("local_place", "wowlocal"), "mcp__wowlocal__local_place")
        self.assertEqual(ap.canon_name(None), "")

    def test_env_switch(self):
        self.assertTrue(ap.dynamic_enabled({ap.DYNAMIC_ENV: "1"}))
        self.assertFalse(ap.dynamic_enabled({}))
        self.assertFalse(ap.dynamic_enabled({ap.DYNAMIC_ENV: "true"}))

    def test_dynamic_without_tool_host_is_unsupported(self):
        r = Rig(self, "dynamic", dynamic=True)
        r.executor.tool_host_factory = None
        self.assertEqual(r.run().error.message, cx.E_UNSUPPORTED)


class TransportTest(unittest.TestCase):
    def test_transport_switch(self):
        rt_route = routes.get("codex.cli")
        exec_env = {routes.CODEX_TRANSPORT_ENV: "exec"}
        self.assertEqual(routes.codex_transport({}), "appserver")                                     # 기본은 app-server
        self.assertEqual(routes.codex_transport({routes.CODEX_TRANSPORT_ENV: "AppServer"}), "appserver")
        self.assertEqual(routes.codex_transport({routes.CODEX_TRANSPORT_ENV: " EXEC "}), "exec")
        self.assertEqual(routes.codex_transport({routes.CODEX_TRANSPORT_ENV: "bogus"}), "appserver")
        self.assertEqual(routes.executor_impl(rt_route, {}), routes.CODEX_APPSERVER_IMPL)
        self.assertEqual(routes.executor_impl(rt_route, exec_env), rt_route.executor_impl)
        self.assertEqual(routes.executor_impl(routes.get("gemini.agy"), {}), routes.get("gemini.agy").executor_impl)
        self.assertEqual(routes.sig_variant("codex.cli", {}), "")
        self.assertEqual(routes.sig_variant("codex.cli", exec_env), "exec")
        self.assertEqual(routes.sig_variant("gemini.agy", exec_env), "")

    def test_cache_id_depends_on_transport(self):
        tmp = tempfile.mkdtemp(dir=TMP_ROOT)
        rt = runtime(store(tmp))
        old = os.environ.pop(routes.CODEX_TRANSPORT_ENV, None)
        try:
            a = rt.cache_id(routes.get("codex.cli"))
            os.environ[routes.CODEX_TRANSPORT_ENV] = "exec"
            b = rt.cache_id(routes.get("codex.cli"))
            g = rt.cache_id(routes.get("gemini.agy"))
        finally:
            os.environ.pop(routes.CODEX_TRANSPORT_ENV, None)
            if old is not None:
                os.environ[routes.CODEX_TRANSPORT_ENV] = old
        self.assertRegex(a, r"^codex_cli\.[0-9a-f]{8}$")
        self.assertRegex(b, r"^codex_cli\.[0-9a-f]{8}$")
        self.assertNotEqual(a, b)
        self.assertEqual(g, rt.cache_id(routes.get("gemini.agy")))
        self.assertIn("wask/executors/codex_appserver.py", routes.ROUTE_SIG_FILES["codex.cli"])

    def test_runtime_builds_the_appserver_executor_by_default_and_exec_when_switched(self):
        tmp = tempfile.mkdtemp(dir=TMP_ROOT)
        rt = runtime(acked(store(tmp)))
        loc = codex_auth.CodexLocator(environ={"PATH": ""}, custom=fake_argv("ok"))
        rt._auth["codex.cli"] = codex_auth.CodexAuth(rt.ctx, locator=loc, spawner=codex_auth.CodexSpawner(loc, environ={"PATH": ""}))
        old = os.environ.pop(routes.CODEX_TRANSPORT_ENV, None)
        try:
            ex = rt.build_executor(routes.get("codex.cli"), "gpt-9-luna", effort="high")
            os.environ[routes.CODEX_TRANSPORT_ENV] = "exec"
            self.assertEqual(type(rt.build_executor(routes.get("codex.cli"), None)).__name__, "CodexCliExecutor")
        finally:
            os.environ.pop(routes.CODEX_TRANSPORT_ENV, None)
            if old is not None:
                os.environ[routes.CODEX_TRANSPORT_ENV] = old
        self.assertIsInstance(ex, ap.CodexAppServerExecutor)
        self.assertEqual((ex.model, ex.effort), ("gpt-9-luna", "high"))
        self.assertTrue(callable(ex.on_rate_limits))
        self.assertTrue(callable(ex.tool_host_factory))
        self.assertTrue(callable(ex.fallback))
        self.assertEqual(type(ex.fallback()).__name__, "CodexCliExecutor")

    def test_rate_limit_sink_feeds_the_usage_store(self):
        tmp = tempfile.mkdtemp(dir=TMP_ROOT)
        rt = runtime(store(tmp))
        got = []
        rt.usage.feed_event = lambda route, ws, extra=None: got.append((route, ws))
        rt.usage.enabled = True
        rt.codex_rate_limit_sink()({"rateLimits": {"limitId": "codex", "primary": {"usedPercent": 42, "windowDurationMins": 300, "resetsAt": 2_000_000_000}}})
        self.assertEqual(got[0][0], "codex.cli")
        self.assertEqual(got[0][1][0]["used_pct"], 42)
        rt.codex_rate_limit_sink()({"rateLimits": None})
        self.assertEqual(len(got), 1)


class HarnessTest(unittest.TestCase):
    """하네스(ask_stream) → app-server 실행기 → 가짜 app-server: 답 조각으로 줄 먼저 쓰기가 일어난다."""

    def test_lines_first_fire_from_partial(self):
        r = Rig(self, "answer_only")
        lines = []
        res = cr.ask(sv.query_input(BASE_Q), tier="deep", on_event=lambda e: None, executor=r.executor,
                     on_lines=lambda ls, conf, src: lines.append((ls, conf)), prefetch=False)
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["lines"], ["fake answer"])
        self.assertEqual(lines, [(["fake answer"], "high")])
        self.assertIsNotNone(res["timing"]["lines_ms"])
        self.assertEqual(res["timing"]["transport"], "appserver")

    def test_whole_route_takes_the_appserver_by_default(self):
        tmp = tempfile.mkdtemp(dir=TMP_ROOT)
        rt = runtime(acked(store(tmp)))
        loc = codex_auth.CodexLocator(environ={"PATH": ""}, custom=fake_argv("answer_only"))
        rt._auth["codex.cli"] = codex_auth.CodexAuth(rt.ctx, locator=loc, spawner=codex_auth.CodexSpawner(loc, environ={"PATH": ""}))
        self.addCleanup(ap.shutdown_all)
        old = os.environ.pop(routes.CODEX_TRANSPORT_ENV, None)
        try:
            res = rt.resolve("codex.cli").ask_fn(sv.query_input(BASE_Q), on_event=lambda e: None, tier="deep")
        finally:
            os.environ.pop(routes.CODEX_TRANSPORT_ENV, None)
            if old is not None:
                os.environ[routes.CODEX_TRANSPORT_ENV] = old
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["lines"], ["fake answer"])
        self.assertEqual(res["timing"]["transport"], "appserver")                  # 환경 변수 없이도 app-server 를 탄다
        self.assertNotIn("fallback", res["timing"])


class StubExec:
    """폴백 실행기 자리: 불린 횟수와 받은 요청을 기록하고 정해진 결과를 돌려준다."""

    def __init__(self):
        self.runs = []

    def run(self, req, emit, cancel):
        self.runs.append(req)
        emit({"type": "final", "data": {"lines": ["from exec"], "conf": "high"}})
        return RunResult("completed", None, {"timing": {"transport": "exec_stub"}})


class FallbackTest(unittest.TestCase):
    """app-server 를 시작하지 못하거나 거절하면 그 질의는 exec 실행기로 돈다. 시작된 뒤의 실패·취소·분류된 오류는 폴백하지 않는다."""

    def rig(self, scenario, **kw):
        self.stub = StubExec()
        made = []
        r = Rig(self, scenario, fallback=lambda: made.append(1) or self.stub, **kw)
        self.made = made
        return r

    def assert_fell_back(self, r, reason):
        res = r.result
        self.assertEqual(res.end, "completed")
        self.assertEqual(len(self.stub.runs), 1)
        self.assertIs(self.stub.runs[0], r.req)                                       # 같은 질의 그대로
        self.assertEqual(res.extras["timing"]["transport"], "exec")                  # 폴백했다는 표시(요청 기록에 남는다)
        self.assertEqual(res.extras["timing"]["fallback"], {"from": "appserver", "reason": reason})
        self.assertEqual([e["data"]["lines"] for e in r.finals()], [["from exec"]])

    def test_start_failure_falls_back(self):
        r = self.rig("init_fail")
        r.run()
        self.assert_fell_back(r, "no result (app-server start failed)")

    def test_rejected_thread_start_falls_back(self):
        r = self.rig("thread_fail")
        r.run()
        self.assert_fell_back(r, "no result (app-server rejected)")

    def test_process_exit_at_thread_start_falls_back(self):
        r = self.rig("thread_die")
        r.run()
        self.assert_fell_back(r, "no result (app-server exited)")

    def test_process_exit_before_the_turn_starts_falls_back(self):
        r = self.rig("ok", custom=[sys.executable, "-c", "pass"])
        r.run()
        self.assert_fell_back(r, "no result (app-server start failed)")

    def test_failure_after_the_turn_started_does_not_fall_back(self):
        r = self.rig("die")
        res = r.run()
        self.assertEqual((res.end, self.stub.runs, self.made), ("error", [], []))
        self.assertTrue(res.error.message.startswith("no result"), res.error)

    def test_cancelled_query_does_not_fall_back(self):
        r = self.rig("init_fail")
        c = CancelToken()
        c.cancel("user")
        res = r.run(cancel=c)
        self.assertEqual((res.end, self.stub.runs), ("error", []))

    def test_missing_cli_and_blocked_route_do_not_fall_back(self):
        r = self.rig("ok", env={"PATH": ""}, custom="")
        res = r.run()
        self.assertEqual((res.error.kind, res.error.message, self.stub.runs), ("not_found", errors.CLI_MISSING, []))
        r = self.rig("ok", blocked=lambda: "isolation_violation")
        self.assertEqual((r.run().error.message, self.stub.runs), (errors.ISOLATION_VIOLATION, []))

    def test_without_a_fallback_the_error_is_returned(self):
        r = Rig(self, "init_fail")
        res = r.run()
        self.assertEqual((res.end, res.error.message), ("error", "no result (app-server start failed)"))

    def test_fallback_factory_failure_returns_the_original_error(self):
        def broken():
            raise NotImplementedError("codex spawner unavailable")
        r = Rig(self, "init_fail", fallback=broken)
        res = r.run()
        self.assertEqual((res.end, res.error.message), ("error", "no result (app-server start failed)"))

    def test_whole_route_falls_back_to_the_exec_cli(self):
        """기본 전송(app-server)을 말하지 못하는 codex(exec 만 아는 가짜)에서도 같은 질의가 exec 로 끝난다."""
        tmp = tempfile.mkdtemp(dir=TMP_ROOT)
        rt = runtime(acked(store(tmp)))
        loc = codex_auth.CodexLocator(environ={"PATH": ""}, custom=[sys.executable, str(FAKE_EXEC), "--scenario", "answer_no_tools"])
        rt._auth["codex.cli"] = codex_auth.CodexAuth(rt.ctx, locator=loc, spawner=codex_auth.CodexSpawner(loc, environ={"PATH": ""}))
        self.addCleanup(ap.shutdown_all)
        old = os.environ.pop(routes.CODEX_TRANSPORT_ENV, None)
        try:
            res = rt.resolve("codex.cli").ask_fn(sv.query_input(BASE_Q), on_event=lambda e: None, tier="deep")
        finally:
            if old is not None:
                os.environ[routes.CODEX_TRANSPORT_ENV] = old
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["lines"], ["fake answer"])
        self.assertEqual(res["timing"]["transport"], "exec")
        self.assertEqual(res["timing"]["fallback"]["from"], "appserver")


class SourceHygieneTest(unittest.TestCase):
    def test_no_history_phrases_or_chip_word(self):
        for rel in ("wask/executors/codex_appserver.py", "testdata/fake_cli/fake_codex_appserver.py", "test_codex_appserver.py"):
            text = (HERE / rel).read_text(encoding="utf-8")
            for bad in ("예전" + "에는", "제거되어 " + "이제", chr(0xce69)):
                self.assertNotIn(bad, text, (rel, bad))


if __name__ == "__main__":
    unittest.main()
