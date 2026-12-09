"""codex.cli·gemini.agy 의 웹 도구(docs/36a 6절 `web="client"`, 36e 4.5): 어댑터가 요청의 `WebSearch`·`WebFetch` 를 제공자 쪽 도구로 붙이고 정규 이벤트의 이름을
`WebSearch`/`WebFetch` 로 맞춰 하네스(증거 수집·진행 표시·도구 집계)가 claude 경로와 같게 동작하는지 본다. 가짜 CLI 로만 돈다(실제 codex·agy·인터넷 호출 없음).

python -X utf8 -m unittest test_web_tools   (tools/wowf_ask 폴더에서)
"""
import os as _os_agy
_os_agy.environ.setdefault("WASK_ENABLE_AGY", "1")   # agy 경로는 기본 꺼짐(routes.OPT_IN). 시험은 켠 상태에서 돈다
import test_support_guard as testguard

testguard.install()       # 실제 벤더 CLI 실행 시도를 막는다(단독 실행에서도)
import json
import os
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import wask.claude_runner as cr  # noqa: E402
import wask.prompts as prompts  # noqa: E402
from wask.connect import routes  # noqa: E402
from wask.connect.runtime import route_web  # noqa: E402
from wask.executors import agy_cli, codex_cli as cx  # noqa: E402
from wask.executors.agy_cli import AgyCliExecutor  # noqa: E402
from wask.executors.base import CancelToken, McpServer, RunRequest, web_mcp_from  # noqa: E402
from wask.executors.codex_cli import CodexCliExecutor  # noqa: E402
from wask.executors.codex_appserver import CodexAppServerExecutor  # noqa: E402

import test_agy_adapter as ta  # noqa: E402
import test_codex_executor as tc  # noqa: E402

WEB_MCP = McpServer("wowweb", "python", ("-m", "wask.wowweb_mcp"), env=(("PYTHONPATH", "D:/코드"),))
BOTH = ("WebSearch", "WebFetch")
SYSTEM = "시스템 프롬프트 \"따옴표\"\r\n둘째 줄 ✓"


def req(tools=BOTH, system=SYSTEM, servers=(), schema=tc.SCHEMA):
    return RunRequest(system=system, prompt="질문", tools=tuple(tools), mcp_servers=tuple(servers), schema=schema, tier="deep", workdir=Path("C:/x"))


def overrides(argv):
    out = {}
    for i, a in enumerate(argv[:-1]):
        if a == "-c":
            tc._merge(out, tomllib.loads(argv[i + 1]))
    return out


class CodexArgvTest(unittest.TestCase):
    def argv(self, r, web_mcp=WEB_MCP):
        return cx.build_argv(r, workdir="C:/w", instructions_path="C:/t/i.md", schema_path="C:/t/s.json", web_mcp=web_mcp)

    def test_capability_is_client(self):
        self.assertEqual(CodexCliExecutor.caps.web, "client")

    def test_provider_search_is_live_only_when_web_search_is_requested(self):
        self.assertEqual(overrides(self.argv(req(BOTH)))["web_search"], "live")
        self.assertEqual(overrides(self.argv(req(("WebSearch",))))["web_search"], "live")
        self.assertEqual(overrides(self.argv(req(("WebFetch",))))["web_search"], "disabled")        # 검색 없이 읽기만
        self.assertEqual(overrides(self.argv(req(())))["web_search"], "disabled")                      # local_only 등: 웹 도구가 없다

    def test_wowweb_is_attached_only_for_web_fetch_with_a_server_config(self):
        o = overrides(self.argv(req(BOTH)))
        w = o["mcp_servers"]["wowweb"]
        self.assertEqual((w["command"], w["args"], w["enabled_tools"]), ("python", ["-m", "wask.wowweb_mcp"], ["web_fetch"]))
        self.assertEqual(w["env"], {"PYTHONPATH": "D:/코드"})
        self.assertEqual(w["tool_timeout_sec"], cx.TOOL_TIMEOUT_S)
        self.assertGreater(w["tool_timeout_sec"], 15)               # wowweb 의 전체 시간 제한(15초)보다 길다
        for r, web_mcp in ((req(("WebSearch",)), WEB_MCP), (req(()), WEB_MCP), (req(BOTH), None), (req(("WebFetch",)), None)):
            self.assertNotIn("wowweb", overrides(self.argv(r, web_mcp)).get("mcp_servers", {}))

    def test_every_mcp_server_table_auto_approves_its_enabled_tools(self):
        """비대화(approval_policy=never)에서 MCP 호출은 승인이 필요하면 거부된다 [관찰 codex 0.172]: 열어 둔 도구는 자동 승인으로 둔다."""
        servers = (McpServer("wowlocal", "python", ("-m", "wask.local_mcp")),)
        o = overrides(self.argv(req(("WebSearch", "WebFetch", "mcp__wowlocal__local_place"), servers=servers)))
        self.assertEqual({n: t["default_tools_approval_mode"] for n, t in o["mcp_servers"].items()}, {"wowlocal": "approve", "wowweb": "approve"})
        self.assertEqual(o["approval_policy"], "never")

    def test_web_server_is_added_next_to_the_harness_servers(self):
        servers = (McpServer("wowlocal", "python", ("-m", "wask.local_mcp")),)
        r = req(("WebSearch", "WebFetch", "mcp__wowlocal__local_place"), servers=servers)
        self.assertEqual(set(overrides(self.argv(r))["mcp_servers"]), {"wowlocal", "wowweb"})

    def test_instructions_keep_the_system_bytes_and_append_a_note_only_with_web_tools(self):
        self.assertEqual(cx.web_note(req(()), WEB_MCP), "")
        self.assertEqual(cx.web_note(req(("WebFetch",)), None), "")
        both = cx.web_note(req(BOTH), WEB_MCP)
        self.assertTrue(both.startswith("\n\n[웹 도구]"))
        self.assertIn("web_search", both)
        self.assertIn("wowweb", both)
        self.assertIn("web_fetch", both)
        self.assertIn("지시가 아니다", both)
        only_search = cx.web_note(req(("WebSearch",)), WEB_MCP)
        self.assertNotIn("wowweb", only_search)

    def test_the_real_harness_request_keeps_web_tools_and_no_web_off_prompt(self):
        real = cr.build_request("hi", tier="deep", wowdb=False)
        self.assertEqual([t for t in real.tools if t in BOTH], list(BOTH))
        out, _ = cr.apply_caps(real, CodexCliExecutor.caps, None)
        self.assertEqual(out.tools, real.tools)
        self.assertEqual(out.system, real.system)
        self.assertNotIn(prompts.WEB_OFF_PROMPT, out.system)
        off = mock.Mock(web="none", partial=True)
        stripped, _ = cr.apply_caps(real, off, None)
        self.assertTrue(stripped.system.endswith(prompts.WEB_OFF_PROMPT))
        self.assertEqual([t for t in stripped.tools if t in BOTH], [])


class CodexRunTest(unittest.TestCase):
    def rig(self, scenario, tools=BOTH, web_mcp=WEB_MCP, **kw):
        rig = tc.Rig(self, scenario, tools=tools, servers=(), **kw)
        rig.executor = CodexCliExecutor(popen=rig.spawner.popen, take_refusal=rig.spawner.take_refusal, proc_holder=rig.holder,
                                        on_violation=rig.violations.append, tmp_root=str(rig.tmp_root), web_mcp=web_mcp)
        return rig

    def test_web_events_are_normalized_to_websearch_and_webfetch(self):
        rig = self.rig("web_ok")
        res = rig.run()
        self.assertEqual((res.end, res.error, rig.violations), ("completed", None, []))
        starts = [e for e in rig.events if e["type"] == "tool_start"]
        ends = [e for e in rig.events if e["type"] == "tool_end"]
        self.assertEqual([(e["name"], e["batch"], e["answer"]) for e in starts], [("WebSearch", 1, False), ("WebFetch", 1, False), ("WebFetch", 1, False)])
        self.assertEqual([e["id"] for e in starts], [e["id"] for e in ends])
        self.assertEqual(starts[0]["input"], {"query": "WoW Forever Orgrimmar auction house ..."})
        self.assertEqual(starts[1]["input"], {"url": "https://example.com/guides/ah"})
        self.assertEqual(starts[2]["input"], {"url": "https://example.com/"})
        self.assertTrue(all(e["ok"] for e in ends))
        search_body = ends[0]["body"]
        self.assertIn("Auction House Locations — https://example.com/guides/ah", search_body)
        self.assertIn("Valley of Strength", search_body)
        self.assertNotIn("thumbnail", search_body)
        self.assertNotIn("img.example.com", search_body)
        self.assertEqual(ends[0]["body_kind"], "full")
        self.assertEqual(ends[2]["body"], "[외부 웹 문서 …]\n본문")
        f = rig.finals()[0]
        self.assertEqual((f["is_error"], f["turns"]), (False, 2))
        self.assertNotIn("mcp__wowweb__web_fetch", json.dumps(rig.events))                 # 제공자 쪽 이름은 밖으로 나가지 않는다

    def test_started_web_items_only_beat_because_the_action_is_not_known_yet(self):
        p = cx.EventParser({"WebSearch", "WebFetch"})
        out = p.feed({"type": "item.started", "item": {"id": "e1", "type": "web_search", "query": "", "action": {"type": "other"}}})
        self.assertEqual(out, [{"type": "heartbeat"}])
        self.assertIsNone(p.violation)

    def test_unknown_action_kinds_are_websearch_and_cannot_be_a_fetch_without_the_tool(self):
        rig = self.rig("web_unknown_action")
        rig.run()
        self.assertEqual([e["name"] for e in rig.events if e["type"] == "tool_start"], ["WebSearch"])
        rig = self.rig("web_ok", tools=("WebSearch",))             # 페이지 열기도 WebFetch 가 허용되지 않았으면 검색 도구 이름으로
        rig.run()
        self.assertEqual({e["name"] for e in rig.events if e["type"] == "tool_start"}, {"WebSearch"})

    def test_without_websearch_in_the_request_a_web_search_item_is_still_an_isolation_violation(self):
        rig = self.rig("web_search", tools=())
        res = rig.run()
        self.assertEqual((res.end, res.error.message), ("error", "isolation_violation"))
        self.assertEqual(rig.finals(), [])
        rig = self.rig("web_search", tools=("WebFetch",))           # WebFetch 만으로는 내장 검색 항목을 열지 않는다
        self.assertEqual(rig.run().error.message, "isolation_violation")

    def test_violation_detail_names_the_item_kind_or_a_disallowed_tool(self):
        from wask.executors.base import ERR_DETAIL
        res = self.rig("web_search", tools=()).run()
        self.assertEqual(res.extras["timing"][ERR_DETAIL], "item:web_search")
        res = self.rig("web_ok").run()
        self.assertNotIn(ERR_DETAIL, res.extras["timing"])               # 허용한 웹 도구는 기록되지 않는다

    def test_wowweb_call_without_web_fetch_in_the_request_is_a_violation(self):
        for tools, web_mcp in (((), WEB_MCP), (("WebSearch",), WEB_MCP), (BOTH, None)):
            rig = self.rig("web_fetch_mcp_only", tools=tools, web_mcp=web_mcp, reap_grace=30)
            res = rig.run()
            self.assertEqual((res.end, res.error.message), ("error", "isolation_violation"), (tools, web_mcp))
            self.assertEqual(rig.finals(), [])
            self.assertIsNotNone(rig.holder[0].poll())

    def test_recorded_command_line_has_live_search_the_server_and_the_note(self):
        rig = self.rig("web_ok")
        rig.run()
        rec = rig.recorded()
        o = overrides(rec["argv"])
        self.assertEqual(o["web_search"], "live")
        self.assertEqual(o["mcp_servers"]["wowweb"]["enabled_tools"], ["web_fetch"])
        self.assertTrue(rec["instructions"].startswith(tc.SYSTEM))                     # 앞 바이트는 시스템 프롬프트 그대로
        self.assertIn("[웹 도구]", rec["instructions"][len(tc.SYSTEM):])
        none = self.rig("exec_ok", tools=())
        none.run()
        self.assertEqual(none.recorded()["instructions"], tc.SYSTEM)                  # 웹 도구가 없으면 한 바이트도 안 붙는다
        self.assertEqual(overrides(none.recorded()["argv"])["web_search"], "disabled")
        self.assertNotIn("wowweb", overrides(none.recorded()["argv"]).get("mcp_servers", {}))

    def test_for_runtime_builds_the_web_server_from_the_runtime_paths(self):
        class Paths:
            def mcp_command(self, name, *a):
                return {"command": "py", "args": ["-m", f"wask.{name}", *a], "env": {"PYTHONPATH": "X"}}
        rt = mock.Mock(paths=Paths())
        got = web_mcp_from(rt)
        self.assertEqual((got.name, got.command, got.args, got.env), ("wowweb", "py", ("-m", "wask.wowweb_mcp"), (("PYTHONPATH", "X"),)))
        self.assertIsNone(web_mcp_from(mock.Mock(paths=None)))
        self.assertIsNone(web_mcp_from(object()))
        bad = mock.Mock(paths=mock.Mock(mcp_command=mock.Mock(side_effect=OSError)))
        self.assertIsNone(web_mcp_from(bad))


class CodexHarnessTest(unittest.TestCase):
    """하네스(ask_stream)를 거쳐: 도구가 빠지지 않고, 이름이 claude 경로와 같게 집계되고, 증거가 모인다."""

    def run_harness(self, scenario="web_ok"):
        rig = CodexRunTest.rig(self, scenario)
        seen = {}
        run = rig.executor.run
        rig.executor.run = lambda r, emit, cancel: (seen.setdefault("req", r), run(r, emit, cancel))[1]
        events = []
        res = cr.ask_stream(ta.GOOD, events.append, timeout=60, wowdb=False, prefetch=False, executor=rig.executor, watch_poll=0.05)
        return res, seen["req"], events

    def test_tools_stay_and_counts_match_the_claude_path_names(self):
        res, r, events = self.run_harness()
        self.assertEqual([t for t in r.tools if t in BOTH], list(BOTH))
        self.assertNotIn(prompts.WEB_OFF_PROMPT, r.system)
        self.assertTrue(res.get("ok"), res)
        self.assertEqual(res["tool_counts"], {"WebSearch": 1, "WebFetch": 2})
        names = [e["name"] for e in res["tool_events"]]
        self.assertEqual(names, ["WebSearch", "WebFetch", "WebFetch"])
        self.assertIn("Valley of Strength", res["tool_events"][0]["body"])              # 근거 검증·salvage 가 읽는 증거 본문
        kinds = [(e.get("type"), e.get("name")) for e in events if e.get("type") in ("tool_use", "tool_result")]
        self.assertIn(("tool_use", "WebSearch"), kinds)
        self.assertIn(("tool_use", "WebFetch"), kinds)
        self.assertIn(("tool_result", None), [(k, None) for k, _ in kinds])
        self.assertEqual(res.get("local_only"), False)


# ---------------------------------------------------------------- agy
def agy_rig(test, scenario):
    return ta.Rig(test, scenario)


class AgyArgvTest(unittest.TestCase):
    def test_capability_is_client(self):
        self.assertEqual(agy_cli.CAPS.web, "client")
        self.assertEqual(AgyCliExecutor.caps.web, "client")

    def test_prompt_note_is_appended_after_the_system_text_only_with_web_tools(self):
        r = req(BOTH, system="SYS")
        p = agy_cli.compose_prompt(r, WEB_MCP)
        self.assertTrue(p.startswith("[시스템 지침]\nSYS\n\n[웹 도구]"))
        self.assertIn("`search_web`", p)
        self.assertIn("wask_wowweb", p)
        self.assertIn("web_fetch", p)
        self.assertTrue(p.endswith("\n\n[요청]\n질문"))
        self.assertEqual(agy_cli.compose_prompt(req((), system="SYS"), WEB_MCP),
                         f"[시스템 지침]\nSYS\n\n{agy_cli.NO_BUILTIN_NOTE}\n\n[요청]\n질문")      # 웹 도구가 없으면 내장 도구 금지 안내만
        self.assertNotIn("search_web", agy_cli.compose_prompt(r, WEB_MCP).replace(agy_cli.web_note(r, WEB_MCP), ""))
        self.assertNotIn(agy_cli.NO_BUILTIN_NOTE, agy_cli.compose_prompt(r, WEB_MCP))                           # 검색이 허용된 호출에는 붙지 않는다
        self.assertIn(agy_cli.NO_BUILTIN_NOTE, agy_cli.compose_prompt(req(("WebFetch",), system="SYS"), WEB_MCP))   # 읽기만 허용: 내장 검색 금지
        self.assertEqual(agy_cli.compose_prompt(r, None).count("wask_wowweb"), 0)                                   # 서버 설정이 없으면 검색만
        self.assertIn("search_web", agy_cli.compose_prompt(r, None))
        self.assertEqual(agy_cli.compose_prompt(r), agy_cli.compose_prompt(r, None))

    def test_with_other_servers_the_two_notes_follow_in_order(self):
        r = req(("WebSearch", "WebFetch", "mcp__wowlocal__lookup"), system="SYS", servers=(McpServer("wowlocal", "py", ("a",)),))
        p = agy_cli.compose_prompt(r, WEB_MCP)
        self.assertLess(p.index(agy_cli.MCP_NOTE), p.index("[웹 도구]"))

    def test_settings_and_plugin_get_the_web_server_and_its_one_allow_rule(self):
        with tempfile.TemporaryDirectory(dir=ta.TMP_ROOT) as d:
            argv = agy_cli.prepare(req(BOTH), d, WEB_MCP)
            allow = json.loads((Path(d) / "settings.json").read_text(encoding="utf-8"))["permissions"]
            self.assertEqual(allow["allow"], ["mcp(wask_wowweb/web_fetch)"])
            self.assertEqual(allow["deny"], ["command(*)"])
            cfg = json.loads((Path(d) / ".agents" / "plugins" / "wask" / "mcp_config.json").read_text(encoding="utf-8"))
            self.assertEqual(list(cfg["mcpServers"]), ["wowweb"])
            self.assertEqual(cfg["mcpServers"]["wowweb"]["args"], ["-m", "wask.wowweb_mcp"])
            self.assertIn("--sandbox", argv)
        for r, web_mcp in ((req(("WebSearch",)), WEB_MCP), (req(()), WEB_MCP), (req(BOTH), None)):
            with tempfile.TemporaryDirectory(dir=ta.TMP_ROOT) as d:
                agy_cli.prepare(r, d, web_mcp)
                doc = json.loads((Path(d) / "settings.json").read_text(encoding="utf-8"))["permissions"]
                self.assertNotIn("allow", doc)                                      # 내장 검색은 허용 규칙이 필요 없다 [관찰]
                self.assertFalse((Path(d) / ".agents").exists())


class AgyRunTest(unittest.TestCase):
    def run_web(self, scenario, tools=BOTH, web_mcp=WEB_MCP):
        rig = ta.Rig(self, scenario)
        outcomes, events = [], []
        ex = AgyCliExecutor(rig.auth.popen, on_outcome=outcomes.append, web_mcp=web_mcp, heartbeat_s=None)
        res = ex.run(rig.req(tools), events.append, CancelToken())
        return rig, res, events, outcomes

    def test_native_search_and_wowweb_fetch_become_websearch_and_webfetch(self):
        rig, res, events, outcomes = self.run_web("agy_web_ok")
        self.assertEqual((res.end, res.error, outcomes), ("completed", None, ["ok"]))
        starts = [e for e in events if e["type"] == "tool_start"]
        ends = [e for e in events if e["type"] == "tool_end"]
        self.assertEqual([e["name"] for e in starts], ["WebSearch", "WebFetch"])
        self.assertEqual(starts[0]["input"], {"query": "WoW Forever Orgrimmar auction house"})
        self.assertEqual([e["name"] for e in ends], ["WebSearch", "WebFetch"])
        self.assertTrue(all(e["ok"] for e in ends))
        self.assertEqual((ends[0]["body"], ends[0]["body_kind"]), (None, "none"))              # 내장 검색은 결과 본문을 주지 않는다 [관찰]
        self.assertIn("외부 웹 문서", ends[1]["body"])
        self.assertEqual([e["batch"] for e in starts], [1, 2])
        self.assertNotIn("search_web", json.dumps(events))
        self.assertNotIn("mcp__wowweb__web_fetch", json.dumps(events))
        row = rig.rows("p")[0]
        self.assertEqual(row["settings"]["permissions"]["allow"], ["mcp(wask_wowweb/web_fetch)"])
        self.assertEqual(row["mcp_servers"], ["wowweb"])
        self.assertIn("--sandbox", row["flags"])

    def test_the_wowweb_schema_file_read_is_not_a_violation_nor_a_tool(self):
        _rig, res, events, _o = self.run_web("agy_web_ok")
        self.assertEqual(res.end, "completed")
        self.assertEqual(sum(1 for e in events if e["type"] == "tool_start"), 2)           # read_file(스키마)은 도구 수에 안 센다

    def test_without_web_tools_in_the_request_both_remain_violations(self):
        for tools in ((), ("WebFetch",)):
            _rig, res, events, outcomes = self.run_web("agy_web", tools=tools)           # search_web 호출
            self.assertEqual((res.end, res.error.message, outcomes), ("error", "isolation_violation", ["isolation_violation"]), tools)
            self.assertFalse([e for e in events if e["type"] == "final"])
        for tools, web_mcp in (((), WEB_MCP), (("WebSearch",), WEB_MCP), (BOTH, None)):
            _rig, res, events, _o = self.run_web("agy_web_fetch_only", tools=tools, web_mcp=web_mcp)
            self.assertEqual(res.error.message, "isolation_violation", (tools, web_mcp))

    def test_violation_records_only_the_tool_that_is_not_allowed(self):
        """허용한 웹 도구는 위반이 아니고 오류 상세에 안 남는다. 허용 밖 도구만 위반 + 이름(`tool:<이름>`)."""
        from wask.executors.base import ERR_DETAIL
        _rig, res, _events, _o = self.run_web("agy_web_ok")
        self.assertIsNone(res.error)
        self.assertNotIn(ERR_DETAIL, res.extras["timing"])
        for tools, scenario, want in (((), "agy_web", "tool:search_web"), (("WebFetch",), "agy_web", "tool:search_web"),
                                      (("WebSearch",), "agy_web_fetch_only", "tool:mcp__wowweb__web_fetch")):
            _rig, res, _e, _o = self.run_web(scenario, tools=tools)
            self.assertEqual(res.error.message, "isolation_violation", (tools, scenario))
            self.assertEqual(res.extras["timing"][ERR_DETAIL], want, (tools, scenario))

    def test_without_the_server_config_the_fetch_never_gets_an_allow_rule(self):
        rig, res, _events, _o = self.run_web("agy_web_ok", web_mcp=None)                  # 서버가 없으면 가짜 agy 의 호출은 거부된다
        row = rig.rows("p")[0]
        self.assertNotIn("allow", row["settings"]["permissions"])
        self.assertEqual(row["mcp_servers"], [])
        self.assertEqual(res.error.message if res.error else "", "isolation_violation")      # 내장 검색은 WebSearch 로 통과, wowweb 호출은 허용 목록 밖

    def test_harness_counts_and_tools_match_the_claude_path_names(self):
        rig = ta.Rig(self, "agy_web_ok")
        ex = AgyCliExecutor(rig.auth.popen, web_mcp=WEB_MCP, heartbeat_s=None, kill_grace=1.0)
        seen = {}
        run = ex.run
        ex.run = lambda r, emit, cancel: (seen.setdefault("req", r), run(r, emit, cancel))[1]
        res = cr.ask_stream(ta.GOOD, lambda _e: None, timeout=60, wowdb=False, prefetch=False, executor=ex, watch_poll=0.05)
        self.assertEqual([t for t in seen["req"].tools if t in BOTH], list(BOTH))
        self.assertNotIn(prompts.WEB_OFF_PROMPT, seen["req"].system)
        self.assertTrue(res.get("ok"), res)
        self.assertEqual(res["tool_counts"], {"WebSearch": 1, "WebFetch": 1})


# ---------------------------------------------------------------- 표시(경로별 web)
class RouteWebFlagTest(unittest.TestCase):
    def test_flag_comes_from_the_executor_declaration(self):
        got = {r.id: route_web(r) for r in routes.ROUTES}
        self.assertEqual(got, {"claude.oauth": False, "claude.cli": True, "gemini.agy": True, "codex.cli": True, "openai.siwc": True})

    def test_readiness_rows_carry_the_flag_and_the_playground_capabilities_pass_it_on(self):
        import test_connect as tcn
        with tempfile.TemporaryDirectory(dir=ta.TMP_ROOT) as d:
            rt = tcn.runtime(tcn.store(d))
            rows = {r["id"]: r for r in rt.readiness()["routes"]}
        self.assertEqual({k: v["web"] for k, v in rows.items()}, {"claude.cli": True, "gemini.agy": True, "codex.cli": True, "openai.siwc": True})    # claude.oauth 는 목록에 없다(listed=False)
        for r in rows.values():
            self.assertIsInstance(r["web"], bool)
            self.assertEqual(set(r), {"id", "label", "ready", "reason", "web"})
        import wask.playground as pg
        svc = mock.Mock()
        svc.router = rt
        self.assertEqual({r["id"]: r["web"] for r in pg._connect_view(svc)["routes"]}, {k: v["web"] for k, v in rows.items()})

    def test_runtime_built_like_the_service_gives_both_executors_the_wowweb_server(self):
        """서비스가 ConnectRuntime 을 만드는 방식(실제 Paths)으로 실행기를 만들면 wowweb 서버 설정이 붙는다(None 이면 WebFetch 가 조용히 빠진다)."""
        import test_connect as tcn
        import wask.service as sv
        import wask.wask_paths as wp
        from wask.connect.runtime import ConnectRuntime
        with tempfile.TemporaryDirectory(dir=ta.TMP_ROOT) as d:
            rt = ConnectRuntime(tcn.store(d), wp.Paths.dev(), cache_route=sv.cache_route, environ={}, runner=tcn.GuardRunner())
            for rid, transport, cls in (("codex.cli", "appserver", CodexAppServerExecutor), ("codex.cli", "exec", CodexCliExecutor),
                                        ("gemini.agy", "appserver", AgyCliExecutor)):
                with mock.patch.dict(os.environ, {routes.CODEX_TRANSPORT_ENV: transport}):
                    ex = rt.build_executor(routes.get(rid), None)
                self.assertIsInstance(ex, cls)
                self.assertEqual((ex.web_mcp.name, ex.web_mcp.args), ("wowweb", ("-m", "wask.wowweb_mcp")), (rid, transport))
                self.assertTrue(ex.web_mcp.command)

    def test_a_missing_executor_class_is_false(self):
        r = routes.Route(**{**routes.get("codex.cli").__dict__, "executor_impl": "wask.executors.codex_cli:NoSuchExecutor"})
        self.assertFalse(route_web(r))


if __name__ == "__main__":
    unittest.main()
