"""gemini.agy 어댑터(docs/36e B6): 인증 공급자(연결 확인, 질의 결과로 상태 갱신, 창 없는 로그인과 승인 코드 붙여 넣기), 실행기(이벤트, 격리, salvage 끔), 런타임 연결, 선택 거부.

python -X utf8 -m unittest test_agy_adapter   (tools/wowf_ask 폴더에서. 실제 agy·gemini·claude 를 부르지 않는다: 모든 CLI 는 testdata/fake_cli 의 가짜)
실제 터미널 창을 열지 않고(열기 함수는 늘 가짜) 실제 로그인을 하지 않는다(가짜 `acp --login`). 환경 변수 값은 가짜 센티널이다.
"""
import os as _os_agy
_os_agy.environ.setdefault("WASK_ENABLE_AGY", "1")   # agy 경로는 기본 꺼짐(routes.OPT_IN). 시험은 켠 상태에서 돈다
import test_support_guard as testguard

testguard.install()       # 실제 벤더 CLI 실행 시도를 막는다(단독 실행에서도)
import hashlib
import inspect
import json
import logging
import os
import re
import shutil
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

from test_support_login_processes import kill_owned, read_pids, wait_gone  # noqa: E402
import wask.claude_runner as cr  # noqa: E402
import wask.service as sv  # noqa: E402
from wask.connect import acp_login, agy_auth, auth_url, cli_locate, errors, jobobj, model_directory, notices, routes, selection, spawn, web_login  # noqa: E402
from wask.connect.agy_auth import AGY, AgyAuth, AgyLocator  # noqa: E402
from wask.connect.errors import ConnectError  # noqa: E402
from wask.connect.runtime import ConnectRuntime  # noqa: E402
from wask.connect.status import AuthContext, RouteStatus, StatusCache  # noqa: E402
from wask.executors import agy_cli  # noqa: E402
from wask.executors.agy_cli import AgyCliExecutor  # noqa: E402
from wask.executors.base import CancelToken, McpServer, RunRequest  # noqa: E402
from wask.settings_store import SettingsStore  # noqa: E402

FAKE_AGY = HERE / "testdata" / "fake_cli" / "fake_agy.py"
FAKE_CLAUDE = HERE / "testdata" / "fake_cli" / "fake_cli.py"
AGY_GOOD_CODE = "4/0AfakeGOODcode"         # 가짜 agy 의 `acp --login` 이 받는 맞는 코드(fake_agy.GOOD_CODE)
GOOD = {"intent": "hunt", "race": "Human", "faction": "Alliance", "class": "HUNTER", "level": 12, "locale": "koKR"}
SENTINEL = "sk-test-SENTINEL-not-a-real-key"
TMP_ROOT = os.environ.get("WASK_TEST_TMP") or None
SCHEMA = {"type": "object", "properties": {"lines": {"type": "array"}, "conf": {"type": "string"}}, "required": ["lines", "conf"]}
LOOKUP = "mcp__wowlocal__lookup"
ROUTE = "gemini.agy"


def fake_argv(scenario, *extra):
    return [sys.executable, str(FAKE_AGY), "--scenario", scenario, *extra]


def no_terminal(*a, **k):
    raise AssertionError("실제 터미널을 열면 안 된다")


def wait_for(pred, timeout=15.0):
    end = time.time() + timeout
    while time.time() < end:
        if pred():
            return True
        time.sleep(0.05)
    return False


class Rig:
    """가짜 agy 하나와 그것을 가리키는 찾기·생성 래퍼·인증 공급자. 가짜가 호출마다 기록 파일에 한 줄을 덧붙인다."""

    def __init__(self, test, scenario="ok", *, env=None, extra=(), terminal_fn=None, custom=None, clock=None):
        self.tmp = Path(tempfile.mkdtemp(dir=TMP_ROOT))
        test.addCleanup(shutil.rmtree, str(self.tmp), True)
        self.rec = self.tmp / "rec.jsonl"
        self.env = dict(os.environ if env is None else env)
        argv = custom if custom is not None else fake_argv(scenario, "--record", str(self.rec), *extra)
        self.loc = AgyLocator(AGY, environ=self.env, custom=argv)
        self.sp = spawn.ChildSpawner(self.loc, environ=self.env)
        claude_loc = cli_locate.CliLocator(cli_locate.CLAUDE, environ=self.env,
                                           custom=[sys.executable, str(FAKE_CLAUDE), "--scenario", "logged_in"])    # claude 쪽도 가짜(실제 PATH 를 뒤지지 않는다)
        self.ctx = spawn.build_auth_context(environ=self.env, locator=claude_loc, spawner=spawn.ChildSpawner(claude_loc, environ=self.env),
                                            terminal_fn=terminal_fn or no_terminal, clock=clock)
        self.cache = StatusCache(clock=clock or time.time)
        self.ctx.status_cache = self.cache
        self.auth = AgyAuth(self.ctx, locator=self.loc, spawner=self.sp)

    def rows(self, kind=None):
        if not self.rec.exists():
            return []
        rows = [json.loads(x) for x in self.rec.read_text(encoding="utf-8").splitlines() if x.strip()]
        return [r for r in rows if kind is None or r["kind"] == kind]

    def req(self, tools=(), tier="deep", mcp=(), model=None, workdir=None):
        return RunRequest(system="SYS", prompt="질문", tools=tuple(tools), mcp_servers=tuple(mcp), schema=SCHEMA, model=model, tier=tier,
                          workdir=workdir)

    def run(self, tools=(), tier="deep", mcp=(), model=None, cancel=None, blocked=None, outcomes=None, workdir=None):
        ex = AgyCliExecutor(self.auth.popen, on_outcome=outcomes.append if outcomes is not None else None, is_blocked=blocked)
        events = []
        res = ex.run(self.req(tools, tier, mcp, model, workdir), events.append, cancel or CancelToken())
        return res, events

    def runtime(self, settings=None, clock=time.time, model_dir=None):
        self.ctx.status_cache = None                                       # runtime 이 자기 상태 캐시를 컨텍스트에 연결한다
        rt = ConnectRuntime(settings, None, cache_route=sv.cache_route, environ=self.env, auth_context=self.ctx, src_dir=HERE,
                            clock=clock, status=StatusCache(clock=clock),
                            model_dir=model_dir or model_directory.ModelDirectory(None))    # 목록 조회 없음(가짜 agy 에 models 가 없다)
        rt.poll_s = 0.05
        rt._auth[ROUTE] = self.auth
        self.auth._cache = None
        return rt


def acked_store(tmp):
    st = SettingsStore(Path(tmp) / "settings.json", validators={"selection": selection.normalize})
    st.set_ack("transfer", "google", notices.current("transfer", "google")["version"])
    return st


def types(events):
    return [e["type"] for e in events]


class PureFunctionTest(unittest.TestCase):
    def test_argv_golden(self):
        req = RunRequest(system="SYS", prompt="Q", tools=(LOOKUP,), mcp_servers=(McpServer("wowlocal", command="py", args=("a",)),),
                         schema={"type": "object"}, model="m", tier="deep")
        argv = agy_cli.argv_for(req, settings_path="S")
        self.assertEqual(argv, ["agy", "-p", f"[시스템 지침]\nSYS\n\n{agy_cli.MCP_NOTE}\n\n{agy_cli.NO_BUILTIN_NOTE}\n\n{agy_cli.TOOL_NOTE}\n\n[요청]\nQ",
                                "--output-format", "stream-json",
                                "--json-schema", '{"type": "object"}', "--print-timeout", "180s", "--sandbox", "--settings", "S", "--model", "m"])
        self.assertNotIn("--mcp-config", argv, "agy 1.5.26 에는 --mcp-config 가 없다(미정의 플래그는 exit 2)")
        plain = RunRequest(system="SYS", prompt="Q", model=None)          # 웹 도구가 없으면 내장 도구 금지 안내만 붙인다
        self.assertEqual(agy_cli.compose_prompt(plain), f"[시스템 지침]\nSYS\n\n{agy_cli.NO_BUILTIN_NOTE}\n\n[요청]\nQ")
        bare = RunRequest(system="", prompt="Q", model=None)                # 모델을 풀지 못했으면 제공자 기본(Neon High) 대신 깊이 low 로 낮춘다
        self.assertEqual(agy_cli.argv_for(bare), ["agy", "-p", "Q", "--output-format", "stream-json", "--print-timeout", "180s", "--sandbox",
                                                  "--effort", "low"])

    def test_tool_note_is_the_last_instruction_only_when_tools_are_attached(self):
        srv = (McpServer("wowlocal", command="py", args=("a",)),)
        self.assertEqual(agy_cli.TOOL_NOTE, (
            "[도구 규칙] 사전 조회 결과에 있는 정보는 같은 도구로 다시 확인하지 않고, 같은 도구를 같은 인자로 두 번 부르지 않는다. "
            "셸 명령·파일 검색·파일 쓰기·브라우저 도구는 쓰지 않는다(쓰면 답이 버려진다). 도구 결과가 파일로 넘어오면 그 파일은 read_file 로만 읽는다."))
        web = McpServer("wowweb", command="py", args=("w",))
        with_web = RunRequest(system="SYS", prompt="Q", tools=(LOOKUP, "WebSearch", "WebFetch"), mcp_servers=srv)
        got = agy_cli.compose_prompt(with_web, web)
        self.assertTrue(got.endswith(f"{agy_cli.web_note(with_web, web)}\n\n{agy_cli.TOOL_NOTE}\n\n[요청]\nQ"), got[-300:])
        self.assertTrue(got.startswith("[시스템 지침]\nSYS\n\n"), "시스템 프롬프트 바이트는 앞에 그대로")
        self.assertEqual(agy_cli.tool_note(RunRequest(system="SYS", prompt="Q")), "")
        self.assertNotIn(agy_cli.TOOL_NOTE, agy_cli.compose_prompt(RunRequest(system="SYS", prompt="Q")))
        self.assertEqual(agy_cli.compose_prompt(RunRequest(system="", prompt="Q", mcp_servers=srv)), "Q", "지침이 없으면 덧붙이지 않는다")

    def test_model_flag_only_when_a_model_is_given(self):
        for m, want in ((None, False), ("", False), ("gem", True)):
            argv = agy_cli.argv_for(RunRequest(system="s", prompt="p", model=m))
            self.assertEqual(agy_cli.FLAG_MODEL in argv, want)
            self.assertEqual(agy_cli.FLAG_EFFORT in argv, not want, "모델이 없을 때만 깊이를 낮춘다(모델 id 의 접미사와 겹치지 않게)")
            if not want:
                self.assertEqual(argv[-2:], ["--effort", "low"])
        self.assertEqual(agy_cli.FALLBACK_EFFORT, "low", "제공자 기본(Neon High)으로 두지 않는다")

    def test_check_argv_is_the_shortest_call_with_the_same_safety_flags(self):
        with tempfile.TemporaryDirectory(dir=TMP_ROOT) as d:
            argv = agy_cli.check_argv(d)
            self.assertEqual(argv[:6], ["agy", "-p", agy_cli.CHECK_PROMPT, "--output-format", "json", "--print-timeout"])
            self.assertIn("--sandbox", argv)
            self.assertEqual(argv[argv.index("--print-timeout") + 1], "60s")
            self.assertEqual(json.loads(Path(argv[argv.index("--settings") + 1]).read_text(encoding="utf-8")),
                             {"permissions": {"deny": ["command(*)"]}})

    def test_allowed_names_are_the_canonical_names_as_given(self):
        a = agy_cli.allowed_names((LOOKUP, "WebSearch"))
        self.assertEqual(a, frozenset({LOOKUP, "WebSearch"}))
        for bad in ("lookup", "run_command", "wowlocal__lookup", "wowlocal.lookup", "call_mcp_tool", ""):
            self.assertNotIn(bad, a)

    def test_allow_rules_are_exact_per_tool_with_the_plugin_prefix(self):
        tools = (LOOKUP, "mcp__wowdb__search", LOOKUP, "WebSearch", "mcp__bad name__x", "mcp__wowdb__a)b", "mcp__wowdb")
        self.assertEqual(agy_cli.allow_rules(tools), ["mcp(wask_wowlocal/lookup)", "mcp(wask_wowdb/search)"])
        self.assertEqual(agy_cli.settings_doc(()), {"permissions": {"deny": ["command(*)"]}})
        doc = agy_cli.settings_doc((LOOKUP,))
        self.assertEqual(doc, {"permissions": {"deny": ["command(*)"], "allow": ["mcp(wask_wowlocal/lookup)"]}})
        self.assertEqual(agy_cli.PERMISSIONS, {"permissions": {"deny": ["command(*)"]}})           # 상수는 호출 사이에 바뀌지 않는다
        for rule in agy_cli.allow_rules(("mcp__x__y",)):
            self.assertNotIn("*", rule)

    def test_plugin_config_has_only_the_allowed_keys(self):
        servers = (McpServer("wowdb", command="py", args=("a", 1), env=(("K", "v"),)), McpServer("remote", url="https://example.invalid/mcp"),
                   McpServer("bad name", command="x"))
        doc = agy_cli.mcp_servers_doc(servers)
        self.assertEqual(doc, {"mcpServers": {"wowdb": {"command": "py", "args": ["a", "1"], "env": {"K": "v"}},
                                              "remote": {"url": "https://example.invalid/mcp"}}})
        self.assertEqual(list(doc["mcpServers"]), ["wowdb", "remote"])
        self.assertNotIn("type", json.dumps(doc), "agy 설정에 확인하지 않은 type 키를 쓰지 않는다")

    def test_step_tool_identity(self):
        def mcp(server, tool_name):
            return {"step_type": "tool", "tool_name": "call_mcp_tool",
                    "tool_info": {"name": "call_mcp_tool", "parameters": {"ServerName": server, "ToolName": tool_name}}}
        self.assertEqual(agy_cli.step_tool(mcp("wask_wowlocal", "lookup")), LOOKUP)
        self.assertEqual(agy_cli.step_tool(mcp("wask_wow_db", "a__b")), "mcp__wow_db__a__b")
        self.assertNotEqual(agy_cli.step_tool(mcp("wowlocal", "lookup")), LOOKUP)          # 사용자 전역 서버는 같은 이름이어도 우리 도구가 아니다
        self.assertEqual(agy_cli.step_tool(mcp("wask_", "lookup")), "agy_mcp:wask_/lookup")
        for bare in ({"step_type": "tool", "tool_name": "call_mcp_tool"},
                     {"step_type": "tool", "tool_name": "call_mcp_tool", "tool_info": {"parameters": {"ServerName": "wask_x"}}},
                     {"step_type": "tool", "tool_info": {"name": "call_mcp_tool", "parameters": {"ToolName": "t"}}}):
            self.assertEqual(agy_cli.step_tool(bare), "call_mcp_tool", bare)
        self.assertEqual(agy_cli.step_tool({"step_type": "tool", "tool_name": "run_command"}), "run_command")
        self.assertEqual(agy_cli.step_tool({"tool_info": {"name": "search_web"}}), "search_web")
        self.assertEqual(agy_cli.step_tool({"step_type": "tool"}), "tool")                  # 이름 없는 도구 단계는 허용 밖 이름이다
        for plain in ({"step_type": "agent_response"}, {"step_type": "error_message"}, {"step_type": "finish"}, {}, None, "x", {"tool_name": 5}):
            self.assertIsNone(agy_cli.step_tool(plain), plain)

    def test_schema_read_is_narrow(self):
        def rd(path, name="read_file"):
            return {"step_type": "tool", "tool_name": name, "tool_info": {"name": name, "parameters": {"Path": path}}}
        good = "C:\\Users\\u\\.gemini\\antigravity-cli\\mcp\\wask_wowlocal\\lookup.json"
        srv = frozenset({"wowlocal"})
        self.assertTrue(agy_cli.schema_read_ok(rd(good), srv))
        self.assertTrue(agy_cli.schema_read_ok(rd(good.replace("\\", "/")), srv))
        self.assertTrue(agy_cli.schema_read_ok(rd(good, "view_file"), srv))
        for bad in (good.replace("wask_wowlocal", "wask_wowother"), good.replace("wask_wowlocal", "wowlocal"),
                    good.replace("antigravity-cli", "other"), good.replace(".json", ".txt"), good.replace("lookup.json", "..\\..\\x.json"),
                    "C:\\Users\\u\\.gemini\\settings.json", "mcp\\wask_wowlocal\\lookup.json", "",
                    "C:\\Users\\u\\..\\v\\.gemini\\antigravity-cli\\mcp\\wask_wowlocal\\lookup.json"):     # 앞쪽 어디에든 `..` 이 있으면 거절
            self.assertFalse(agy_cli.schema_read_ok(rd(bad), srv), bad)
        self.assertFalse(agy_cli.schema_read_ok(rd(good, "write_to_file"), srv))
        self.assertFalse(agy_cli.schema_read_ok(rd(good, "run_command"), srv))
        self.assertFalse(agy_cli.schema_read_ok(rd(good), frozenset()))
        self.assertFalse(agy_cli.schema_read_ok({"tool_name": "read_file", "tool_info": {"parameters": {}}}, srv))

    def test_event_shape_is_the_real_one(self):
        ev = {"event": "step_update", "step_update": {"step_index": 4, "state": "ACTIVE", "step_type": "agent_response"}}
        self.assertEqual((agy_cli.event_kind(ev), agy_cli.event_payload(ev)["step_index"]), ("step_update", 4))
        res = {"event": "result", "result": {"status": "SUCCESS", "response": "x"}}
        self.assertEqual(agy_cli.event_payload(res), {"status": "SUCCESS", "response": "x"})
        self.assertEqual(agy_cli.event_payload({"type": "result", "status": "success"}), {"type": "result", "status": "success"})   # 평평한 줄도 읽는다
        for junk in (None, 5, "x", [1], {}):
            self.assertIsNone(agy_cli.event_kind(junk))
        self.assertIsNone(agy_cli.event_payload("x"))

    def test_parser_maps_the_real_lines_and_tolerates_the_state_spelling(self):
        def su(**kw):
            return {"event": "step_update", "step_update": {"conversation_id": "c", "step_index": 7, "step_type": "tool", "tool_name": "call_mcp_tool", **kw}}
        info = {"name": "call_mcp_tool", "parameters": {"Arguments": {"q": "x"}, "ServerName": "wask_wowlocal", "ToolName": "lookup"}}
        pr = agy_cli.RawEventParser(agy_cli.allowed_names((LOOKUP,)))
        self.assertEqual(pr.feed({"event": "init", "init": {"model": "m", "tools": []}}), [{"type": "session", "model": "m", "n_tools": 0}])
        self.assertEqual(pr.feed({"event": "init", "init": {"tools": []}})[0]["model"], None)
        self.assertEqual(pr.feed({"event": "step_update", "step_update": {"step_index": 1, "state": "DONE", "step_type": "agent_response"}}),
                         [{"type": "heartbeat"}])
        for other in ("error_message", "finish", "user_input"):
            self.assertEqual(pr.feed({"event": "step_update", "step_update": {"step_index": 2, "state": "DONE", "step_type": other}}), [{"type": "heartbeat"}])
        (start,) = pr.feed(su(state="active", tool_info=info))
        self.assertEqual((start["type"], start["id"], start["name"], start["input"]), ("tool_start", "7", LOOKUP, {"q": "x"}))
        (end,) = pr.feed(su(state="Done", tool_info={**info, "output": "pong"}))
        self.assertEqual((end["type"], end["ok"], end["body"]), ("tool_end", True, "pong"))
        self.assertEqual(pr.feed(su(state="DONE", tool_info={**info, "output": "again"})), [{"type": "heartbeat"}])      # 끝난 단계는 한 번만
        self.assertEqual((pr.violation, pr.n_tools), (None, 1))
        for junk in (None, 5, "x", [], {}, {"event": "unknown"}, {"event": "step_update"}, {"event": "step_update", "step_update": 5}):
            self.assertEqual(pr.feed(junk), [{"type": "heartbeat"}], junk)
        self.assertIsNone(pr.violation)
        pr.feed(su(step_index=8, state="ACTIVE", tool_name="run_command", tool_info={"name": "run_command"}))
        self.assertEqual(pr.violation, "run_command")

    def test_result_state_table(self):
        ok = {"status": "success", "response": "hi"}
        rows = [(ok, "ok"), ({"status": "completed", "structured_output": {"lines": ["a"]}}, "ok"), ({**ok, "status": "SUCCESS"}, "ok"),
                ({**ok, "error": "boom"}, "error"), ({"status": "failed"}, "error"), ({"status": "success"}, "error"),
                ({"status": "success", "response": "  "}, "error"), ({"status": "success", "structured_output": {}}, "error"),
                ({"status": 1, "response": "x"}, "error"), ({"status": "error", "error": "Authentication required"}, "auth"),
                ({"status": "x", "error": {"code": "auth_required"}}, "auth"), (None, "error"), ("x", "error"),
                ({"status": "ERROR", "response": "", "error": "print timeout after 30s with the turn still in progress"}, "error"),
                ({"status": "SUCCESS", "response": "", "denied_actions": [{"action": "mcp"}]}, "error")]
        for doc, want in rows:
            self.assertEqual(agy_cli.result_state(doc), want, doc)
        self.assertEqual(agy_cli.result_state(None, "agy: authentication required"), "auth")
        self.assertEqual(agy_cli.result_state(ok, "authentication required"), "ok")      # 결과가 있으면 stderr 로 뒤집지 않는다

    def test_parse_json_output(self):
        self.assertEqual(agy_cli.parse_json_output('{"a": 1}'), {"a": 1})
        self.assertEqual(agy_cli.parse_json_output('noise\n{"a": 1}\n'), {"a": 1})
        for bad in ("", "  ", "[1]", "nope", None, 5):
            self.assertIsNone(agy_cli.parse_json_output(bad), bad)

    def test_final_fields(self):
        f = agy_cli.final_fields({"status": "success", "response": "t", "structured_output": {"lines": ["a"]}, "duration_seconds": 1.5, "num_turns": 3})
        self.assertEqual((f["is_error"], f["subtype"], f["data"], f["text"], f["ms"], f["turns"], f["cost_usd"]),
                         (False, "success", {"lines": ["a"]}, "t", 1500, 3, None))
        e = agy_cli.final_fields({"status": "success", "response": ""})
        self.assertEqual((e["is_error"], e["subtype"]), (True, "empty_result"))
        self.assertTrue(agy_cli.final_fields({"status": "failed", "error": "x"})["is_error"])
        d = agy_cli.final_fields({"status": "SUCCESS", "response": "", "denied_actions": [{"action": "mcp"}]})      # 허용 규칙이 없어 자동 거부된 결과
        self.assertEqual((d["is_error"], d["subtype"]), (True, "permission_denied"))

    def test_usage_reads_the_real_field_names(self):
        u = agy_cli._usage({"usage": {"input_tokens": 9, "output_tokens": 2, "thinking_tokens": 4, "cache_read_tokens": 6, "total_tokens": 15}})
        self.assertEqual(u, {"input_tokens": 9, "output_tokens": 2, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 6})
        self.assertEqual(agy_cli._usage({"usage": {"cache_read_input_tokens": 3}})["cache_read_input_tokens"], 3)
        self.assertEqual(agy_cli._usage(None), {k: 0 for k in agy_cli.USAGE_KEYS})

    def test_numeric_conversion_never_raises(self):
        for v in (float("nan"), float("inf"), float("-inf"), True, "7", None, [1]):
            self.assertEqual(agy_cli._int(v, -1), -1, v)
        self.assertEqual((agy_cli._int(7.9), agy_cli._int(3, None)), (7, 3))
        for dur in (float("nan"), float("inf"), "1", None, True):
            f = agy_cli.final_fields({"type": "result", "status": "success", "response": "x", "structured_output": {"a": 1}, "duration_seconds": dur,
                                      "num_turns": dur})
            self.assertIsNone(f["ms"], dur)
            self.assertIsNone(f["turns"], dur)
        self.assertEqual(agy_cli.final_fields({"type": "result", "status": "success", "response": "x", "duration_seconds": 1.5})["ms"], 1500)

    def test_capabilities(self):
        c = agy_cli.CAPS
        self.assertEqual((c.owns_tool_loop, c.structured, c.web, c.hard_isolation), (True, "schema", "client", False))
        self.assertEqual(AgyCliExecutor.route_id, routes.get(ROUTE).cache_id)


class ExecutorRunTest(unittest.TestCase):
    def test_ok_run_maps_events_and_results(self):
        rig = Rig(self, "ok_tool")
        out = []
        res, ev = rig.run(tools=(LOOKUP,), mcp=(McpServer("wowlocal", command="py"),), outcomes=out)
        self.assertEqual(res.end, "completed")
        self.assertIsNone(res.error)
        self.assertEqual(out, ["ok"])
        t = types(ev)
        self.assertEqual(t[0], "mark")
        for need in ("session", "tool_start", "tool_end", "final", "heartbeat"):
            self.assertIn(need, t)
        start = next(e for e in ev if e["type"] == "tool_start")
        end = next(e for e in ev if e["type"] == "tool_end")
        self.assertEqual((start["name"], start["id"], start["answer"], start["batch"]), (LOOKUP, "3", False, 1))
        self.assertEqual((end["ok"], end["body"], end["body_kind"], end["id"]), (True, "found: x", "full", "3"))
        self.assertEqual(sum(1 for e in ev if e["type"] == "tool_start"), 1, "스키마 파일 읽기가 도구 이벤트로 나갔다")
        final = next(e for e in ev if e["type"] == "final")
        self.assertEqual((final["is_error"], final["data"]["lines"], final["turns"]), (False, ["가짜 agy 답"], 2))
        self.assertEqual(sum(1 for e in ev if e["type"] == "final"), 1)
        self.assertEqual(set(res.extras), {"timing", "estimate", "exit_code"})
        self.assertEqual(res.extras["estimate"]["usage"]["input_tokens"], 11)
        self.assertEqual(res.extras["timing"]["usage"]["output_tokens"], 7)
        self.assertEqual(res.extras["timing"]["usage"]["cache_read_input_tokens"], 5)       # agy 의 필드 이름은 cache_read_tokens 다
        self.assertIsNotNone(res.extras["timing"]["init_ms"])                                  # init 줄을 읽었다
        self.assertIsNotNone(res.extras["timing"]["result_ms"])

    @unittest.skipUnless(os.name == "nt", "창 없음 플래그는 Windows 에서만 의미가 있다")
    def test_query_process_is_spawned_without_a_console_window(self):
        rig = Rig(self, "ok")
        seen = []

        def popen(*a, **kw):
            seen.append(kw.get("creationflags", 0))
            return rig.auth.popen(*a, **kw)

        ex = AgyCliExecutor(popen)
        res = ex.run(rig.req(), lambda e: None, CancelToken())
        self.assertEqual(res.end, "completed")
        self.assertEqual(len(seen), 1)
        self.assertTrue(seen[0] & 0x08000000, "agy 는 콘솔 앱이라 CREATE_NO_WINDOW 없이 띄우면 질의마다 창이 뜬다")

    def test_run_uses_a_fresh_empty_folder_and_the_safety_flags(self):
        rig = Rig(self, "ok", env={**os.environ, "ANTHROPIC_API_KEY": SENTINEL, "GEMINI_API_KEY": SENTINEL, "OPENAI_API_KEY": SENTINEL})
        servers = (McpServer("wowlocal", command="py", args=("a",)),)
        shared = rig.tmp / "shared-sandbox"                                   # 하네스가 주는 작업 폴더(claude 가 쓰는 곳): 쓰지 않는다
        shared.mkdir()
        res, _ = rig.run(tools=(LOOKUP,), mcp=servers, model="gem-x", workdir=shared)
        self.assertEqual(res.end, "completed")
        (row,) = rig.rows("p")
        self.assertNotEqual(Path(row["cwd"]).resolve(), shared.resolve())
        self.assertEqual(list(shared.iterdir()), [])
        self.assertEqual(sorted(row["cwd_files"]), [".agents", "settings.json"])
        self.assertEqual(row["plugin_files"], ["mcp_config.json", "plugin.json"])
        self.assertEqual(row["plugin_json"], {"name": "wask"})
        self.assertEqual(row["mcp_config"], {"mcpServers": {"wowlocal": {"command": "py", "args": ["a"]}}})
        self.assertEqual(row["settings"], {"permissions": {"deny": ["command(*)"], "allow": ["mcp(wask_wowlocal/lookup)"]}})
        self.assertEqual(row["mcp_servers"], ["wowlocal"])
        self.assertEqual(row["output_format"], "stream-json")
        self.assertEqual(row["model"], "gem-x")
        for flag in ("--sandbox", "--print-timeout", "--json-schema", "--settings"):
            self.assertIn(flag, row["flags"])
        self.assertNotIn("--mcp-config", row["flags"])
        names = {n.upper() for n in row["env_names"]}
        for bad in ("ANTHROPIC_API_KEY", "GEMINI_API_KEY", "OPENAI_API_KEY"):
            self.assertNotIn(bad, names)
        self.assertNotIn(SENTINEL, self.rig_text(rig))
        self.assertFalse(Path(row["cwd"]).exists(), "실행이 끝났는데 실행 폴더가 남았다")
        sandbox = Path(cr.sandbox_dir()).resolve()
        self.assertNotEqual(Path(row["cwd"]).resolve(), sandbox)             # claude 가 쓰는 폴더가 아니다

    @staticmethod
    def rig_text(rig):
        return rig.rec.read_text(encoding="utf-8")

    def test_child_stdin_is_the_null_device(self):
        rig = Rig(self, "ok")
        seen = []

        def popen(argv, **kw):
            seen.append(kw)
            return rig.auth.popen(argv, **kw)
        res = AgyCliExecutor(popen).run(rig.req(), lambda e: None, CancelToken())
        self.assertEqual(res.end, "completed")
        self.assertIs(seen[0]["stdin"], subprocess.DEVNULL)            # 호출 인자
        (row,) = rig.rows("p")
        self.assertEqual(row["stdin"], "eof")                           # 자식이 실제로 본 것: 읽자마자 빈 값

    def test_odd_numbers_in_the_result_do_not_break_the_run(self):
        for scenario in ("nan_duration", "inf_duration"):
            with self.subTest(scenario):
                rig = Rig(self, scenario)
                out = []
                res, ev = rig.run(outcomes=out)
                self.assertEqual((res.end, res.error), ("completed", None))
                self.assertEqual(out, ["ok"])
                final = next(e for e in ev if e["type"] == "final")
                self.assertEqual((final["is_error"], final["ms"]), (False, None))

    def test_an_exception_while_reading_still_kills_the_child(self):
        rig = Rig(self, "slow")                                         # init 한 줄을 낸 뒤 600초 잔다
        holder = []

        def emit(ev):
            if ev["type"] == "session":
                raise RuntimeError("emit failed")
        ex = AgyCliExecutor(rig.auth.popen, proc_holder=holder, kill_grace=1.0)
        self.addCleanup(lambda: [p.kill() for p in holder if p.poll() is None])
        with self.assertRaises(RuntimeError):
            ex.run(rig.req(), emit, CancelToken())
        self.assertEqual(len(holder), 1)
        self.assertIsNotNone(holder[0].poll(), "예외가 난 뒤에도 자식이 살아 있다")

    def test_no_model_flag_and_no_mcp_file_by_default(self):
        rig = Rig(self, "ok")
        rig.run()
        (row,) = rig.rows("p")
        self.assertEqual(row["cwd_files"], ["settings.json"])
        self.assertEqual(row["plugin_files"], [])
        self.assertNotIn("--model", row["flags"])
        self.assertIsNone(row["model"])
        self.assertEqual(row["settings"], {"permissions": {"deny": ["command(*)"]}})

    def test_auth_failure_in_the_result_emits_no_final_and_is_classified(self):
        for scenario in ("auth_fail", "auth_fail_stderr"):
            with self.subTest(scenario):
                rig = Rig(self, scenario)
                out = []
                res, ev = rig.run(outcomes=out)
                self.assertEqual((res.end, res.error.kind, res.error.message), ("error", "no_result", "auth_required"))
                self.assertNotIn("final", types(ev))
                self.assertEqual(out, ["auth_required"])
                self.assertEqual(errors.classify({"ok": False, "error": res.error.message}), errors.AUTH_REQUIRED)
                self.assertIn(errors.AUTH_REQUIRED, errors.SALVAGE_SKIP)

    def test_every_disallowed_tool_step_discards_the_result_and_kills_the_process(self):
        for scenario in ("agy_shell", "agy_shell_type", "agy_web", "agy_unlisted_tool", "agy_unprefixed_server", "agy_bare_mcp", "agy_resources",
                         "agy_read_other", "agy_read_other_server", "agy_read_dotdot"):
            with self.subTest(scenario):
                rig = Rig(self, scenario)
                out = []
                res, ev = rig.run(tools=(LOOKUP,), mcp=(McpServer("wowlocal", command="py"),), outcomes=out)
                self.assertEqual((res.end, res.error.message), ("error", "isolation_violation"))
                self.assertNotIn("final", types(ev), "버려야 할 결과가 하네스에 나갔다")
                self.assertNotIn("tool_start", types(ev), "허용 밖 도구가 이벤트로 나갔다")
                self.assertEqual(out, ["isolation_violation"])
                self.assertEqual(errors.classify({"ok": False, "error": res.error.message}), errors.ISOLATION_VIOLATION)
                self.assertEqual(set(res.extras), {"timing", "estimate", "exit_code"})

    def test_the_schema_file_read_alone_is_not_a_violation_and_not_a_tool(self):
        rig = Rig(self, "schema_read")
        res, ev = rig.run(tools=(LOOKUP,), mcp=(McpServer("wowlocal", command="py"),))
        self.assertEqual((res.end, res.error), ("completed", None))
        self.assertNotIn("tool_start", types(ev))
        self.assertIn("final", types(ev))
        rig = Rig(self, "schema_read")                                   # 허용 서버가 없으면 같은 읽기도 허용하지 않는다
        res, _ = rig.run(tools=(), mcp=())
        self.assertEqual(res.error.message, "isolation_violation")

    def test_a_tool_error_is_reported_as_a_failed_tool_end_and_the_run_goes_on(self):
        rig = Rig(self, "mcp_tool_error")
        res, ev = rig.run(tools=(LOOKUP,), mcp=(McpServer("wowlocal", command="py"),))
        self.assertEqual(res.end, "completed")
        end = next(e for e in ev if e["type"] == "tool_end")
        self.assertEqual((end["ok"], end["name"]), (False, LOOKUP))
        self.assertIn("boom", end["body"])

    def test_a_tool_outside_the_request_is_a_violation_even_when_its_server_is_attached(self):
        rig = Rig(self, "ok_tool")
        out = []
        res, ev = rig.run(tools=(), mcp=(McpServer("wowlocal", command="py"),), outcomes=out)
        self.assertEqual(res.error.message, "isolation_violation")        # 허용 목록에 없는 도구를 부르려 했다
        rig = Rig(self, "ok_tool")
        res, ev = rig.run(tools=("mcp__wowlocal__other",), mcp=(McpServer("wowlocal", command="py"),))
        self.assertEqual(res.error.message, "isolation_violation")        # 이 호출의 allow 규칙에 없는 도구

    def test_the_tool_is_denied_by_agy_when_the_settings_lack_its_rule(self):
        """가짜 agy 는 allow 규칙이 없으면 실제 agy 처럼 자동 거부한다: 어댑터가 규칙을 쓰지 않으면 이 시험이 깨진다."""
        rig = Rig(self, "ok_tool")
        with mock.patch.object(agy_cli, "allow_rules", return_value=[]):
            out = []
            res, ev = rig.run(tools=(LOOKUP,), mcp=(McpServer("wowlocal", command="py"),), outcomes=out)
        self.assertEqual(res.end, "completed")
        final = next(e for e in ev if e["type"] == "final")
        self.assertEqual((final["is_error"], final["subtype"]), (True, "permission_denied"))
        self.assertEqual(out, [])
        self.assertTrue([e for e in ev if e["type"] == "tool_end" and not e["ok"]])

    def test_without_the_plugin_file_the_server_is_not_ready(self):
        rig = Rig(self, "ok_tool")
        res, ev = rig.run(tools=(LOOKUP,), mcp=())                        # 서버 설정 없이 도구를 부르려 하면 가짜가 "not ready" 로 응답한다
        end = next(e for e in ev if e["type"] == "tool_end")
        self.assertFalse(end["ok"])
        self.assertIn("not ready", end["body"])

    def test_the_fake_rejects_flags_real_agy_does_not_define(self):
        r = subprocess.run([sys.executable, str(FAKE_AGY), "-p", "x", "--mcp-config", "m.json"], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 2)
        self.assertIn("flags provided but not defined", r.stderr)

    def test_a_listed_tool_with_a_bare_name_is_a_violation(self):
        rig = Rig(self, "ok_tool")
        res, ev = rig.run(tools=("mcp__wowother__lookup",))          # 도구 이름이 허용 목록에 없다
        self.assertEqual(res.error.message, "isolation_violation")

    def test_tool_step_without_any_allowed_tool_is_a_violation(self):
        rig = Rig(self, "ok_tool")
        res, _ = rig.run(tools=())
        self.assertEqual(res.error.message, "isolation_violation")

    def test_soft_deny_exit_zero_with_empty_result_is_an_error_not_a_success(self):
        rig = Rig(self, "soft_deny_empty")
        out = []
        res, ev = rig.run(outcomes=out)
        self.assertEqual(res.end, "completed")
        final = next(e for e in ev if e["type"] == "final")
        self.assertEqual((final["is_error"], final["subtype"]), (True, "empty_result"))
        self.assertEqual(out, [])
        self.assertEqual(res.extras["exit_code"], 0)                  # 종료 코드는 0 이지만 성공이 아니다

    def test_failed_result_and_no_result_runs(self):
        rig = Rig(self, "failed_result")
        res, ev = rig.run()
        final = next(e for e in ev if e["type"] == "final")
        self.assertEqual((res.end, final["is_error"], final["subtype"]), ("completed", True, "error"))
        rig = Rig(self, "no_result_exit0")
        res, ev = rig.run()
        self.assertEqual((res.end, res.error.kind, res.error.message), ("error", "no_result", "no result (exit 0)"))
        self.assertNotIn("final", types(ev))

    def test_garbage_lines_become_heartbeats(self):
        rig = Rig(self, "garbage_lines")
        res, ev = rig.run(tools=(LOOKUP,), mcp=(McpServer("wowlocal", command="py"),))
        self.assertEqual(res.end, "completed")
        self.assertGreaterEqual(types(ev).count("heartbeat"), 3)

    def test_stderr_flood_does_not_block_the_child(self):
        rig = Rig(self, "stderr_flood")
        res, _ = rig.run()
        self.assertEqual(res.end, "completed")

    def test_single_shot_tiers_never_spawn(self):
        for tier in ("salvage", "verify", "judge"):
            with self.subTest(tier):
                rig = Rig(self, "ok")
                made = []
                ex = AgyCliExecutor(lambda *a, **k: made.append(a), on_outcome=lambda c: made.append(c))
                res = ex.run(rig.req(tier=tier), lambda e: made.append(e), CancelToken())
                self.assertEqual((res.end, res.error.kind, res.error.message), ("error", "no_result", "single_shot_disabled"))
                self.assertEqual(made, [])
                self.assertEqual(rig.rows(), [])
                self.assertEqual(set(res.extras), {"timing", "estimate", "exit_code"})        # claude_runner 가 키를 늘 읽는다

    def test_blocked_route_never_spawns(self):
        rig = Rig(self, "ok")
        res, ev = rig.run(blocked=lambda: True)
        self.assertEqual(res.error.message, "policy_blocked")
        self.assertEqual(rig.rows(), [])
        self.assertEqual(ev, [])

    def test_a_missing_executable_is_refused_without_a_process(self):
        rig = Rig(self, custom=["D:/nonexistent-agy-dir/agy.exe"])
        res, _ = rig.run()
        self.assertEqual((res.error.kind, res.error.message), ("not_found", "cli_missing"))

    @unittest.skipUnless(os.name == "nt", ".cmd 래퍼 거부와 CreateProcess 명령줄 상한은 Windows 규칙이다(다른 OS 의 질의 경로는 찾은 파일을 그대로 실행한다)")
    def test_spawn_refusals_are_classified_without_a_process(self):
        rig = Rig(self, custom=["D:/nonexistent-agy-dir/agy.exe"])
        res, _ = rig.run()
        self.assertEqual((res.error.kind, res.error.message), ("not_found", "cli_missing"))
        d = Path(tempfile.mkdtemp(dir=TMP_ROOT))
        self.addCleanup(shutil.rmtree, str(d), True)
        shim = d / "agy.cmd"
        shim.write_text("@echo off", encoding="ascii")               # 질의 경로는 이 파일을 실행하지 않는다(거부)
        rig = Rig(self, custom=[str(shim)])
        res, _ = rig.run()
        self.assertEqual((res.error.kind, res.error.message), ("not_found", "cli_unsupported_install"))
        rig = Rig(self, "ok")
        big = RunRequest(system="x" * 40000, prompt="q", model=None)
        ex = AgyCliExecutor(rig.auth.popen)
        res = ex.run(big, lambda e: None, CancelToken())
        self.assertEqual((res.error.kind, res.error.message), ("not_found", "cmdline_too_long"))
        for m in (errors.CLI_MISSING, errors.CLI_UNSUPPORTED_INSTALL, errors.CMDLINE_TOO_LONG):
            self.assertEqual(errors.classify({"ok": False, "error": m}), m)

    def test_proc_holder_receives_the_process(self):
        rig = Rig(self, "ok")
        holder = []
        ex = AgyCliExecutor(rig.auth.popen, proc_holder=holder)
        ex.run(rig.req(), lambda e: None, CancelToken())
        self.assertEqual(len(holder), 1)

    def test_cancel_kills_the_process_tree(self):
        pidfile = self.tmp_file()
        rig = Rig(self, "grandchild", extra=("--pidfile", str(pidfile)))
        cancel, box = CancelToken(), {}
        th = threading.Thread(target=lambda: box.update(res=rig.run(cancel=cancel)[0]), daemon=True)
        th.start()
        self.assertTrue(wait_for(pidfile.exists), "가짜 agy 가 손자를 띄우지 않았다")
        time.sleep(0.2)
        pids = json.loads(pidfile.read_text(encoding="utf-8"))
        try:
            cancel.cancel("test")
            th.join(20)
            self.assertFalse(th.is_alive(), "취소했는데 실행기가 끝나지 않았다")
            self.assertEqual(box["res"].end, "cancelled")
            self.assertTrue(wait_for(lambda: not jobobj.pid_running(pids["grandchild"]), 10), "손자 프로세스가 남았다")
            self.assertFalse(jobobj.pid_running(pids["child"]))
        finally:
            for pid in pids.values():
                if jobobj.pid_running(pid):
                    if os.name == "nt":
                        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, creationflags=jobobj.CREATE_NO_WINDOW)
                    else:
                        try:
                            os.kill(pid, 9)
                        except OSError:
                            pass

    def tmp_file(self):
        d = Path(tempfile.mkdtemp(dir=TMP_ROOT))
        self.addCleanup(shutil.rmtree, str(d), True)
        return d / "pids.json"


HB_THREAD = "wask-agy-heartbeat"


def heartbeat_threads():
    return [t for t in threading.enumerate() if t.name == HB_THREAD]


class Tap:
    """emit 로 쓰는 기록기. 어느 스레드가 냈는지 남겨 하트비트 스레드가 낸 것(beats)과 줄을 읽다 나온 것을 가른다."""

    def __init__(self, inner=None):
        self.events, self.inner = [], inner

    def __call__(self, ev):
        self.events.append((ev["type"], threading.current_thread().name == HB_THREAD))
        if self.inner is not None:
            self.inner(ev)

    @property
    def types(self):
        return [t for t, _ in self.events]

    @property
    def beats(self):
        return sum(1 for t, hb in self.events if hb and t == "heartbeat")

    def __len__(self):
        return len(self.events)

    @staticmethod
    def chain(tap, emit):
        tap.inner = emit
        return tap


class SilentGapTest(unittest.TestCase):
    """agy 는 도구 호출 뒤 줄이 하나도 오지 않는 구간이 60~75초 이어져도 성공한다[관찰]. 하네스는 partial 이 없는 실행기의 모델 무이벤트 한도를 60초로 두므로,
    실행기가 자식이 살아 있는 동안 heartbeat 를 낸다. 시험은 시계를 SCALE 배로 돌려(실제 1초가 60초) 실제로 오래 기다리지 않는다."""
    SCALE = 60.0

    def clock(self):
        t0 = time.monotonic()
        return lambda: (time.monotonic() - t0) * self.SCALE

    def stream(self, scenario, heartbeat_s, timeout=180):
        """하네스(ask_stream)까지 거쳐 실행한다. 반환: (결과, 실행기가 낸 정규 이벤트 목록)."""
        rig = Rig(self, scenario)
        seen = Tap()
        ex = AgyCliExecutor(rig.auth.popen, heartbeat_s=heartbeat_s, kill_grace=1.0)
        run = ex.run
        ex.run = lambda req, emit, cancel: run(req, Tap.chain(seen, emit), cancel)
        res = cr.ask_stream(GOOD, lambda _e: None, timeout=timeout, wowdb=False, prefetch=False, executor=ex, clock=self.clock(), watch_poll=0.02)
        return res, seen

    def test_the_interval_stays_far_below_the_harness_stall_limit_and_the_caps_are_untouched(self):
        self.assertEqual(cr.NO_PARTIAL_MODEL_STALL_S, 60.0)
        self.assertLessEqual(agy_cli.HEARTBEAT_S * 3, cr.NO_PARTIAL_MODEL_STALL_S)
        self.assertEqual(AgyCliExecutor(lambda *a, **k: None).heartbeat_s, agy_cli.HEARTBEAT_S)
        req = RunRequest(system="S", prompt="p", tools=(), mcp_servers=(), schema=SCHEMA, tier="deep")
        _req, limits = cr.apply_caps(req, agy_cli.CAPS, None)
        self.assertEqual(limits, {"model": cr.NO_PARTIAL_MODEL_STALL_S})                     # 하트비트는 한도 계산을 바꾸지 않는다

    def test_a_silent_child_gets_heartbeats_while_it_lives(self):
        rig = Rig(self, "silent_gap")
        events = Tap()
        res = AgyCliExecutor(rig.auth.popen, heartbeat_s=0.1).run(rig.req(), events, CancelToken())
        self.assertEqual(res.end, "completed")
        self.assertGreaterEqual(events.beats, 5, events.types)
        self.assertEqual(events.types[-1], "final")                                          # 결과 뒤에는 하트비트가 없다

    def test_no_heartbeat_thread_is_left_and_nothing_is_emitted_after_the_run(self):
        rig = Rig(self, "silent_gap")
        events = Tap()
        AgyCliExecutor(rig.auth.popen, heartbeat_s=0.05).run(rig.req(), events, CancelToken())
        n = len(events)
        time.sleep(0.4)
        self.assertEqual(len(events), n)
        self.assertEqual(heartbeat_threads(), [])

    def test_cancel_stops_the_heartbeats_and_the_thread(self):
        rig = Rig(self, "silent_gap_long")
        events, cancel, box = Tap(), CancelToken(), {}
        ex = AgyCliExecutor(rig.auth.popen, heartbeat_s=0.05, kill_grace=1.0)
        th = threading.Thread(target=lambda: box.update(res=ex.run(rig.req(), events, cancel)), daemon=True)
        th.start()
        self.assertTrue(wait_for(lambda: events.beats >= 2))
        cancel.cancel("test")
        th.join(20)
        self.assertFalse(th.is_alive())
        self.assertEqual(box["res"].end, "cancelled")
        n = len(events)
        time.sleep(0.3)
        self.assertEqual(len(events), n)
        self.assertEqual(heartbeat_threads(), [])

    def test_an_emit_exception_still_cleans_up_the_thread_and_the_child(self):
        rig = Rig(self, "silent_gap_long")
        holder = []

        def emit(ev):
            if ev["type"] == "session":
                raise RuntimeError("emit failed")
        ex = AgyCliExecutor(rig.auth.popen, proc_holder=holder, heartbeat_s=30.0, kill_grace=1.0)    # 간격이 길어 stop() 만 스레드를 끝낼 수 있다
        self.addCleanup(lambda: [p.kill() for p in holder if p.poll() is None])
        with self.assertRaises(RuntimeError):
            ex.run(rig.req(), emit, CancelToken())
        self.assertIsNotNone(holder[0].poll())
        self.assertEqual(heartbeat_threads(), [])

    def test_the_thread_is_stopped_by_the_run_itself_not_by_the_interval(self):
        rig = Rig(self, "silent_gap")
        res = AgyCliExecutor(rig.auth.popen, heartbeat_s=30.0).run(rig.req(), lambda e: None, CancelToken())
        self.assertEqual(res.end, "completed")
        self.assertEqual(heartbeat_threads(), [])

    def test_no_heartbeat_follows_the_final_event(self):
        rig = Rig(self, "silent_gap")
        events = Tap()

        def emit(ev):
            events(ev)
            if ev["type"] == "final":
                time.sleep(0.4)                      # 결과를 처리하는 동안 하트비트 스레드가 자물쇠를 기다린다
        AgyCliExecutor(rig.auth.popen, heartbeat_s=0.05).run(rig.req(), emit, CancelToken())
        self.assertEqual(events.types[-1], "final")

    def test_the_heartbeat_unit_stops_when_the_child_ended_or_the_run_is_cancelled(self):
        class Proc:
            def __init__(self, code):
                self.code = code

            def poll(self):
                return self.code
        for name, proc, cancel in (("child ended", Proc(0), CancelToken()), ("cancelled", Proc(None), CancelToken())):
            with self.subTest(name):
                if name == "cancelled":
                    cancel.cancel("test")
                got = []
                hb = agy_cli._Heartbeat(proc, got.append, cancel, 0.02)
                hb.start()
                time.sleep(0.2)
                hb.stop()
                self.assertEqual(got, [])
        got = []
        alive = agy_cli._Heartbeat(Proc(None), got.append, CancelToken(), 0.02)
        alive.start()
        wait_for(lambda: len(got) >= 3, 5)
        alive.stop()
        self.assertGreaterEqual(len(got), 3)
        self.assertEqual({e["type"] for e in got}, {"heartbeat"})
        n = len(got)
        time.sleep(0.15)
        self.assertEqual(len(got), n)
        self.assertEqual(agy_cli._Heartbeat(Proc(None), got.append, CancelToken(), None).every, None)         # 간격이 없으면 스레드를 만들지 않는다
        self.assertEqual(agy_cli._Heartbeat(Proc(None), got.append, CancelToken(), 0).every, None)

    def test_a_failing_consumer_during_a_heartbeat_does_not_break_the_run(self):
        rig = Rig(self, "silent_gap")
        events = Tap()

        def emit(ev):
            events(ev)
            if threading.current_thread().name == HB_THREAD:
                raise RuntimeError("consumer failed")
        res = AgyCliExecutor(rig.auth.popen, heartbeat_s=0.05).run(rig.req(), emit, CancelToken())
        self.assertEqual((res.end, events.types[-1]), ("completed", "final"))
        self.assertEqual(heartbeat_threads(), [])

    def test_emits_from_the_two_threads_never_overlap(self):
        rig = Rig(self, "silent_gap")
        depth, worst, lock = [0], [0], threading.Lock()

        def emit(ev):
            with lock:
                depth[0] += 1
                worst[0] = max(worst[0], depth[0])
            time.sleep(0.02)
            with lock:
                depth[0] -= 1
        AgyCliExecutor(rig.auth.popen, heartbeat_s=0.01).run(rig.req(), emit, CancelToken())
        self.assertEqual(worst[0], 1)                                                         # 수집기는 이벤트를 차례로 받는다

    def test_a_long_silent_gap_does_not_stall_the_harness_with_heartbeats(self):
        res, seen = self.stream("silent_gap", heartbeat_s=10.0 / self.SCALE)                  # 1.5초 = 90초: 한도 60초를 넘는다
        self.assertTrue(res["ok"], res)
        self.assertNotIn("stalled", res)
        self.assertGreaterEqual(seen.beats, 3)

    def test_without_heartbeats_the_same_gap_is_cut_as_a_model_stall(self):
        res, seen = self.stream("silent_gap", heartbeat_s=None)                               # 하트비트가 없으면 같은 구간이 멈춤으로 끊긴다(회귀 방지)
        self.assertFalse(res["ok"], res)
        self.assertEqual((res["error"], res["stalled"]["phase"], res["stalled"]["limit_s"]), ("stalled", "model", cr.NO_PARTIAL_MODEL_STALL_S))
        self.assertEqual(seen.beats, 0)

    def test_the_hard_cap_still_ends_a_silent_child_that_keeps_sending_heartbeats(self):
        res, seen = self.stream("silent_gap_long", heartbeat_s=10.0 / self.SCALE, timeout=120)   # 120초 = 실제 2초
        self.assertFalse(res["ok"], res)
        self.assertEqual((res["error"], res["stalled"]["phase"]), ("timeout", "hard_cap"))
        self.assertGreaterEqual(seen.beats, 3)                                                # 하트비트는 계속 나갔다
        self.assertEqual(heartbeat_threads(), [])

    def test_heartbeats_do_not_reset_the_stage_limit_of_a_running_tool(self):
        from wask.watchdog import Watchdog
        now = [0.0]
        wd = Watchdog({"_default": 25.0, "_model": 60.0}, hard_cap=180, clock=lambda: now[0])
        wd.on_event({"type": "tool_start", "id": "t1", "name": "mcp__wowlocal__lookup", "batch": "m1"})
        for t in range(10, 40, 10):
            now[0] = float(t)
            wd.on_event({"type": "heartbeat"})
        now[0] = 40.0
        st = wd.check()
        self.assertEqual((st["phase"], st["tool"]), ("tool", "mcp__wowlocal__lookup"))


class FakeSelfCheck(unittest.TestCase):
    """가짜 agy 가 실제 이름을 쓰지 않고 실제 CLI 를 대신 부르지 않는다."""

    def test_fake_is_a_python_script_not_a_vendor_cli(self):
        self.assertIsNone(testguard.is_vendor_cli(fake_argv("ok", "--record", "r")))
        self.assertTrue(FAKE_AGY.is_file())
        scen = json.loads((FAKE_AGY.parent / "scenarios_agy.json").read_text(encoding="utf-8"))
        self.assertIn("agy_shell", scen)


class LocatorTest(unittest.TestCase):
    def test_spec_and_known_dir(self):
        self.assertEqual((AGY.name, AGY.exe_names), ("agy", ("agy",)))
        env = {"LOCALAPPDATA": "C:/lad", "PATH": ""}
        want = os.path.normpath("C:/lad/agy/bin/agy.exe")
        loc = AgyLocator(AGY, environ=env, which=lambda *a, **k: None, is_file=lambda p: os.path.normpath(p) == want)
        got = loc.find()
        if sys.platform == "win32":
            self.assertEqual((os.path.normpath(got.argv[0]), got.source, got.query_ok), (want, "known", True))

    def test_exe_beats_a_path_wrapper_and_custom_path_has_no_fallthrough(self):
        env = {"LOCALAPPDATA": "C:/lad", "PATH": "x"}
        known = os.path.normpath("C:/lad/agy/bin/agy.exe")
        which = lambda n, path=None: "C:/w/agy.CMD" if n == "agy" else None      # noqa: E731
        loc = AgyLocator(AGY, environ=env, which=which, is_file=lambda p: os.path.normpath(p) == known)
        if sys.platform == "win32":
            self.assertEqual(os.path.normpath(loc.find().argv[0]), known)
        only_wrapper = AgyLocator(AGY, environ=env, which=which, is_file=lambda p: False)
        self.assertEqual((only_wrapper.find().argv, only_wrapper.find().query_ok), (("C:/w/agy.CMD",), os.name != "nt"))     # 래퍼 질의 불가는 Windows 규칙
        custom = AgyLocator(AGY, environ=env, custom="C:/none/agy.exe", which=which, is_file=lambda p: False)
        self.assertIsNone(custom.find())

    def test_known_dir_never_falls_back_to_the_real_home(self):
        home = Path(tempfile.mkdtemp(dir=TMP_ROOT))
        self.addCleanup(shutil.rmtree, str(home), True)
        exe = home / "AppData" / "Local" / "agy" / "bin" / "agy.exe"
        exe.parent.mkdir(parents=True)
        exe.write_text("", encoding="ascii")                           # 실행하지 않는 빈 파일
        with mock.patch.dict(os.environ, {"USERPROFILE": str(home), "HOME": str(home), "HOMEDRIVE": "", "HOMEPATH": str(home)}):
            self.assertEqual(Path.home().resolve(), home.resolve())    # 이 PC 의 홈이 가짜 홈으로 바뀌었다
            self.assertEqual(agy_auth.known_dirs({}), [])
            self.assertIsNone(AgyLocator(AGY, environ={}, which=lambda n, path=None: None).find())
            self.assertIsNone(AgyLocator(AGY, environ={"LOCALAPPDATA": ""}, which=lambda n, path=None: None).find())
            if sys.platform == "win32":
                lad = str(home / "AppData" / "Local")
                self.assertEqual(agy_auth.known_dirs({"LOCALAPPDATA": lad}), [str(Path(lad) / "agy" / "bin")])
                self.assertEqual(AgyLocator(AGY, environ={"LOCALAPPDATA": lad}, which=lambda n, path=None: None).find().argv, (str(exe),))

    def test_environment_without_path_never_uses_the_process_path(self):
        loc = AgyLocator(AGY, environ={}, which=lambda n, path=None: "C:/real/agy.exe" if path is None else None, is_file=lambda p: False)
        self.assertIsNone(loc.find())

    def test_custom_path_comes_from_settings_as_a_string_only(self):
        class Doc:
            def __init__(self, v):
                self.v = v

            def snapshot(self):
                return {"cli_paths": {"agy": self.v}}
        with mock.patch.object(agy_auth, "known_dirs", lambda env: []):
            for value, want in ((sys.executable, (sys.executable,)), ([sys.executable, "--x"], None), (5, None), (None, None)):
                ctx = spawn.build_auth_context(settings=Doc(value), environ={"PATH": ""}, terminal_fn=no_terminal)
                got = AgyAuth(ctx)._loc.find()
                self.assertEqual(got.argv if got else None, want, value)

    def test_unwired_context_makes_no_locator_and_spawns_nothing(self):
        auth = AgyAuth(AuthContext(clock=lambda: 5.0, environ={}))
        self.assertIsNone(auth.popen)
        self.assertEqual(auth.status().state, "unknown")
        with self.assertRaises(ConnectError) as cm:
            auth.login()
        self.assertEqual(cm.exception.code, "not_implemented")


class ConnectionCheckTest(unittest.TestCase):
    """`status()` 는 연결 확인이다: --version 한 번(모델 호출 아님)과 가장 짧은 agy -p 한 번."""

    def test_success_is_one_model_call(self):
        rig = Rig(self, "ok", clock=lambda: 1000.0)
        st = rig.auth.status()
        self.assertEqual((st.state, st.version), ("logged_in", "1.5.25"))
        self.assertEqual(len(rig.rows("p")), 1)
        self.assertEqual(len(rig.rows("version")), 1)
        (row,) = rig.rows("p")
        self.assertEqual(row["output_format"], "json")
        self.assertEqual(row["settings"], {"permissions": {"deny": ["command(*)"]}})
        self.assertEqual(row["cwd_files"], ["settings.json"])
        self.assertFalse(Path(row["cwd"]).exists())

    def test_concurrent_checks_share_one_call(self):
        rig = Rig(self, "pause_ok", clock=lambda: 1000.0)
        out = []
        ths = [threading.Thread(target=lambda: out.append(rig.auth.status().state)) for _ in range(5)]
        for t in ths:
            t.start()
        for t in ths:
            t.join(60)
        self.assertEqual(out, ["logged_in"] * 5)
        self.assertEqual(len(rig.rows("p")), 1)

    def test_each_sequential_check_makes_its_own_model_call(self):
        rig = Rig(self, "ok", clock=lambda: 1000.0)
        for n in (1, 2, 3):
            self.assertEqual(rig.auth.status().state, "logged_in")
            self.assertEqual(len(rig.rows("p")), n)                    # 끝난 확인의 결과를 다음 호출이 재사용하지 않는다

    def test_check_call_has_a_null_stdin(self):
        rig = Rig(self, "ok", clock=lambda: 1000.0)
        with mock.patch.object(rig.sp, "run", wraps=rig.sp.run) as run:
            self.assertEqual(rig.auth.status().state, "logged_in")
        self.assertIs(run.call_args.kwargs["stdin"], subprocess.DEVNULL)
        (row,) = rig.rows("p")
        self.assertEqual(row["stdin"], "eof")

    def test_spawn_errors_in_the_check_map_to_states(self):
        class Stub:
            def __init__(self, refusal):
                self.refusal = refusal
                self.locator = AgyLocator(AGY, environ={}, custom="C:/n/agy.exe", is_file=lambda p: True)

            def probe(self, located, args, timeout=None):
                return spawn.Probe(0, "1.5.25")

            def run(self, *a, **k):
                raise FileNotFoundError("refused")

            def take_refusal(self):
                return self.refusal
        for refusal, state, notes in ((errors.CLI_MISSING, "not_installed", ()),
                                      (errors.CLI_UNSUPPORTED_INSTALL, "unknown", ("cli_unsupported_install",)),
                                      (None, "unknown", ("check_failed",))):
            with self.subTest(refusal):
                st = AgyAuth(AuthContext(clock=lambda: 7.0, environ={"GEMINI_API_KEY": SENTINEL}), spawner=Stub(refusal)).status()
                self.assertEqual((st.state, st.notes), (state, notes))
                self.assertEqual(st.checked_at, 7.0)
                self.assertEqual(st.env_keys, ("GEMINI_API_KEY",))
                self.assertNotIn(SENTINEL, json.dumps(st.view()))

    def test_verdicts_come_from_the_result_not_the_exit_code(self):
        for scenario, want in (("ok", "logged_in"), ("auth_fail", "logged_out"), ("auth_fail_stderr", "logged_out"),
                               ("failed_result", "unknown"), ("soft_deny_empty", "unknown"), ("no_result_exit0", "unknown")):
            with self.subTest(scenario):
                rig = Rig(self, scenario, clock=lambda: 1000.0)
                st = rig.auth.status()
                self.assertEqual(st.state, want)
                self.assertEqual(st.checked_at, 1000.0)
                self.assertEqual(len(rig.rows("p")), 1)
                if want == "unknown":
                    self.assertIn("check_failed", st.notes)

    def test_timeout_kills_the_check_and_stays_unknown(self):
        rig = Rig(self, "check_slow", clock=lambda: 1000.0)
        with mock.patch.object(agy_auth, "CHECK_TIMEOUT_S", 1.0):
            st = rig.auth.status()
        self.assertEqual((st.state, st.notes), ("unknown", ("check_timeout",)))

    def test_not_installed_and_version_problems_make_no_model_call(self):
        rig = Rig(self, custom=["D:/nonexistent-agy-dir/agy.exe"])
        self.assertEqual(rig.auth.status().state, "not_installed")
        for scenario, state, notes in (("version_low", "version_unsupported", ()), ("version_garbage", "unknown", ("version_unreadable",))):
            with self.subTest(scenario):
                rig = Rig(self, scenario)
                st = rig.auth.status()
                self.assertEqual((st.state, st.notes), (state, notes))
                self.assertEqual(rig.rows("p"), [])

    def test_version_above_tested_warns_and_still_checks(self):
        rig = Rig(self, "version_high")
        st = rig.auth.status()
        self.assertEqual((st.state, st.notes), ("logged_in", ("version_above_tested",)))

    @unittest.skipUnless(os.name == "nt", ".cmd 래퍼는 Windows 에서만 질의 불가 설치다(query_ok). 다른 OS 에는 cmd.exe 를 거치는 설치가 없다")
    def test_wrapper_install_is_not_checked(self):
        class Stub:
            """찾은 설치가 .cmd 래퍼인 경우: 질의 경로가 쓸 수 없으므로 모델 호출을 만들지 않는다."""
            def __init__(self):
                self.calls = []
                self.locator = AgyLocator(AGY, environ={}, custom="C:/n/agy.cmd", is_file=lambda p: True)

            def probe(self, located, args, timeout=None):
                self.calls.append(("probe", args))
                return spawn.Probe(0, "1.5.25")

            def run(self, *a, **k):
                self.calls.append(("run",))
                raise AssertionError("래퍼 설치로 질의 경로를 부르면 안 된다")
        sp = Stub()
        auth = AgyAuth(AuthContext(clock=lambda: 7.0, environ={}), spawner=sp)
        st = auth.status()
        self.assertEqual((st.state, st.notes), ("unknown", ("cli_unsupported_install",)))
        self.assertEqual(sp.calls, [("probe", ("--version",))])

    def test_env_key_names_are_reported_without_values(self):
        rig = Rig(self, "ok", env={**os.environ, "GEMINI_API_KEY": SENTINEL})
        st = rig.auth.status()
        self.assertIn("GEMINI_API_KEY", st.env_keys)
        self.assertNotIn(SENTINEL, json.dumps(st.view()))
        names = {n.upper() for n in rig.rows("p")[0]["env_names"]}
        self.assertNotIn("GEMINI_API_KEY", names)

    def test_a_check_does_not_clear_a_block(self):
        rig = Rig(self, "ok")
        rig.auth.outcome_sink(StatusCache())("isolation_violation")
        st = rig.auth.status()
        self.assertEqual((st.state, st.reason), ("policy_blocked", "isolation_violation"))
        self.assertEqual(rig.rows(), [])


class StatusFromQueryResultTest(unittest.TestCase):
    def test_sink_table(self):
        clock = [100.0]
        rig = Rig(self, "ok", clock=lambda: clock[0])
        cache = StatusCache(clock=lambda: clock[0])
        sink = rig.auth.outcome_sink(cache)
        self.assertEqual(cache.get(ROUTE).state, "unknown")
        sink("ok")
        self.assertEqual((cache.get(ROUTE).state, cache.get(ROUTE).checked_at), ("logged_in", 100.0))
        clock[0] = 150.0
        sink("auth_required")
        self.assertEqual((cache.get(ROUTE).state, cache.get(ROUTE).checked_at), ("logged_out", 150.0))
        sink("ok")
        self.assertEqual(cache.get(ROUTE).state, "logged_in")
        sink("something_else")
        self.assertEqual(cache.get(ROUTE).state, "logged_in")
        sink("isolation_violation")
        self.assertEqual((cache.get(ROUTE).state, cache.get(ROUTE).reason), ("policy_blocked", "isolation_violation"))
        sink("ok")                                             # 차단은 다른 결과로 풀리지 않는다
        self.assertEqual(cache.get(ROUTE).state, "policy_blocked")
        clock[0] += 100000
        self.assertEqual(cache.get(ROUTE).state, "policy_blocked")           # 상태 캐시의 TTL 도 이 값을 지우지 않는다
        self.assertEqual(rig.auth.blocked, "isolation_violation")

    def test_sink_keeps_the_notes_and_reports_the_current_env_key_names(self):
        rig = Rig(self, "ok", env={**os.environ, "GEMINI_API_KEY": SENTINEL}, clock=lambda: 100.0)
        for code, want in (("ok", "logged_in"), ("auth_required", "logged_out")):
            with self.subTest(code):
                cache = StatusCache(clock=lambda: 100.0)
                cache.set(ROUTE, RouteStatus("unknown", "1.5.25", checked_at=99.0, env_keys=("STALE_KEY",), notes=("version_above_tested",)))
                rig.auth.outcome_sink(cache)(code)
                got = cache.get(ROUTE)
                self.assertEqual((got.state, got.version, got.notes), (want, "1.5.25", ("version_above_tested",)))
                self.assertIn("GEMINI_API_KEY", got.env_keys)
                self.assertNotIn("STALE_KEY", got.env_keys)
                self.assertNotIn(SENTINEL, json.dumps(got.view()))

    def test_ok_keeps_the_version(self):
        rig = Rig(self, "ok", clock=lambda: 10.0)
        cache = StatusCache(clock=lambda: 10.0)
        cache.set(ROUTE, RouteStatus("logging_in", "1.5.25", checked_at=9.0))
        rig.auth.outcome_sink(cache)("ok")
        self.assertEqual((cache.get(ROUTE).state, cache.get(ROUTE).version), ("logged_in", "1.5.25"))


FAKE_LOGIN_URL = "https://accounts.example.test/o/oauth2/auth?client_id=fake&state=s1"
LOGIN_ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")          # api.py 의 _LID


class LoginUrlTest(unittest.TestCase):
    def test_only_a_well_formed_https_address_passes(self):
        good = ("https://accounts.example.test/o/oauth2/auth?client_id=x&state=y", "https://a.example.test:443/p", "https://a.example.test/p",
                "https://xn--e1afmkfd.xn--p1ai/p", "https://a.b.example.test")
        for u in good:
            self.assertEqual(auth_url.auth_url(u), u, u)
        self.assertEqual(auth_url.auth_url("HTTPS://A.EXAMPLE.TEST/p"), "https://A.EXAMPLE.TEST/p")      # 스킴은 소문자로 고쳐 낸다
        self.assertEqual(auth_url.auth_url("Https://a.example.test/P?Q=1"), "https://a.example.test/P?Q=1")
        bad = ("http://accounts.example.test/x", "https://u:pw@accounts.example.test/x", "https://127.0.0.1/x", "https://[::1]/x",
               "https://localhost/x", "https://a.example.test:8443/x", "javascript:alert(1)", "ftp://a.example.test/x",
               "https://a.example.test/has space", "https://a.example.test/\u00e9", "https://a.example.test/\\x", "https://a.example.test/\x07",
               "https://" + "a" * 2100 + ".test/", "", None, 5, "https://nodot/x", "https:///x", "//a.example.test/x",
               "https://a.example\u3002test/x", "https://%61.example.test/x", "https://a.example.test:/x", "https://a.example.test:0443/x",
               "https://a.example.test\n", "https://[::1]:443/x", "https://[2001:db8::1]/x")
        for u in bad:
            self.assertIsNone(auth_url.auth_url(u), u)

    def test_host_spellings_that_reach_local_or_numeric_addresses_are_refused(self):
        for u in ("https://0x7f.0.0.1/x", "https://0177.0.0.1/x", "https://127.1/x", "https://2130706433/x", "https://0x7f.0x0.0x0.0x1/x",
                  "https://10.0.0.1/x", "https://192.168.1.1:443/x", "https://app.localhost/x", "https://a.b.localhost/x", "https://LOCALHOST/x",
                  "https://a.example.123/x", "https://a.example.0x1/x", "https://a.example.a1/x", "https://example.t/x", "https://a.example.test:/x",
                  "https://a.example.test:/", "https://a.example.test:8443/x"):
            self.assertIsNone(auth_url.auth_url(u), u)

    def test_length_limit_is_exactly_the_cap(self):
        head = "https://a.example.test/"
        at_cap = head + "a" * (auth_url.URL_MAX - len(head))
        self.assertEqual(len(at_cap), auth_url.URL_MAX)
        self.assertEqual(auth_url.auth_url(at_cap), at_cap)
        self.assertIsNone(auth_url.auth_url(at_cap + "a"))
        self.assertIsNone(auth_url.auth_url(at_cap + "a" * 2000))

    def test_an_address_with_auth_hints_beats_a_docs_address(self):
        docs, auth = "https://antigravity.google/docs/help", "https://accounts.example.test/o/oauth2/auth?client_id=x"
        self.assertEqual(auth_url.find_auth_url(f"Docs: {docs} Sign in: {auth}"), auth)
        self.assertEqual(auth_url.find_auth_url(f"Docs: {docs} and {docs}/more"), docs)           # 단서가 없으면 첫 유효 후보
        self.assertEqual(auth_url.find_auth_url(f"first http://bad.example.test/x then {docs}"), docs)
        self.assertEqual(auth_url.find_auth_urls(f"{docs} {auth}"), [docs, auth])
        for hint in ("https://h.example.test/login", "https://h.example.test/x?redirect_uri=y", "https://h.example.test/authorize",
                     "https://h.example.test/x?client_id=1", "https://h.example.test/signin"):
            self.assertEqual(auth_url.find_auth_url(f"{docs} {hint}"), hint, hint)

    def test_the_first_valid_address_in_a_line_is_found_and_the_rest_is_ignored(self):
        esc = chr(27)
        line = f"{esc}[1mOpen{esc}[0m http://bad.example.test/x or ({esc}[4mhttps://accounts.example.test/auth?a=1&b=2{esc}[0m)."
        self.assertEqual(auth_url.find_auth_url(line), "https://accounts.example.test/auth?a=1&b=2")
        self.assertIsNone(auth_url.find_auth_url("nothing here"))
        self.assertIsNone(auth_url.find_auth_url("http://accounts.example.test/x"))
        self.assertIsNone(auth_url.find_auth_url(None))


class LoginTest(unittest.TestCase):
    """보조 로그인(`코드로 로그인`, `login("code")`)은 창 없는 `agy acp --login` 에 승인 코드를 붙여 넣는 방식이다(공용 흐름 web_login, receive=paste).
    터미널 창을 열지 않는다. 성공 확인은 `agy usage --json` 한 번이다(모델 호출 아님). 가짜 agy 만 쓴다(실제 로그인·키링을 건드리지 않는다)."""
    GOOD = AGY_GOOD_CODE

    def setUp(self):
        self.auths = []

    def tearDown(self):
        for a in self.auths:
            f = a._flow
            if f is not None and not f.finished():
                f.cancelled.set()
                f.close_stdin()
                web_login.end(f.proc)
                f.done.wait(5)

    def rig(self, scenario="login_ok", **kw):
        pdir = tempfile.mkdtemp(dir=TMP_ROOT)
        self.addCleanup(shutil.rmtree, pdir, True)
        rig = Rig(self, scenario, extra=("--pidfile", str(Path(pdir) / "pids.json")), **kw)
        rig.auth.url_wait_s = 10.0
        self.auths.append(rig.auth)
        return rig

    def wait_state(self, a, lid, want, timeout=20.0):
        end = time.time() + timeout
        st = None
        while time.time() < end:
            st = a.login_state(lid)
            if st and st["state"] in want:
                return st
            time.sleep(0.05)
        self.fail(f"상태가 {want} 가 되지 않았다: {st}")

    def test_login_starts_a_windowless_child_with_a_pipe_and_returns_the_google_address_for_pasting(self):
        seen = {}
        real = spawn.ChildSpawner.popen

        def spy(self_, cmd, **kw):
            seen.update(kw, cmd=list(cmd), popen_cls=self_._popen_cls)
            return real(self_, cmd, **kw)
        with mock.patch.object(spawn.ChildSpawner, "popen", spy):
            rig = self.rig()
            out = rig.auth.login("code")
        self.assertEqual(set(out), {"kind", "login_id", "receive", "expires_at", "url"})
        self.assertEqual((out["kind"], out["receive"]), ("browser", "paste"))
        self.assertTrue(out["url"].startswith("https://accounts.google.com/o/oauth2/auth?"), out["url"])
        self.assertIn("redirect_uri=https%3A%2F%2Fantigravity.google%2Foauth-callback", out["url"])
        self.assertEqual(seen["cmd"], ["agy", "acp", "--login"])
        self.assertIs(seen["stdin"], subprocess.PIPE)
        if os.name == "nt":
            self.assertTrue(seen["creationflags"] & jobobj.CREATE_NO_WINDOW)
        else:
            self.assertNotIn("creationflags", seen)
        self.assertIs(seen["popen_cls"], subprocess.Popen)
        self.assertEqual(rig.auth.login_state(out["login_id"]), {"state": "awaiting_code", "url": out["url"]})
        self.assertTrue(rig.auth.in_progress())
        with self.assertRaises(ConnectError) as cm:
            rig.auth.login("code")
        self.assertEqual((cm.exception.status, cm.exception.code), (409, "login_in_progress"))

    def test_the_right_code_succeeds_with_one_usage_read_and_no_model_call(self):
        rig = self.rig()
        lid = rig.auth.login("code")["login_id"]
        self.assertEqual(rig.auth.login_code(lid, self.GOOD), {"state": "exchanging"})
        self.assertTrue(rig.auth._flow.proc.stdin.closed)                  # 코드는 한 번만 넘기고 바로 닫는다
        self.assertEqual(self.wait_state(rig.auth, lid, ("succeeded", "failed"))["state"], "succeeded")
        self.assertEqual(rig.cache.get(ROUTE).state, "logged_in")
        self.assertFalse(rig.auth.in_progress())
        self.assertEqual(rig.rows("p"), [])                                # 연결 확인(`agy -p`)을 부르지 않는다
        self.assertEqual(len(rig.rows("usage")), 1)
        (row,) = rig.rows("login")
        self.assertEqual((row["got_code"], row["code_ok"], row["code_len"]), (True, True, len(self.GOOD)))
        self.assertIn(row["line_end"], ("crlf", "lf"))                     # 한 줄로 끝난다(Windows 텍스트 모드는 crlf)

    def test_spaces_control_characters_and_a_landing_address_are_accepted(self):
        for code in (" \t" + self.GOOD[:5] + "\n" + self.GOOD[5:] + "\x00 \r\n",
                     "https://antigravity.google/oauth-callback?state=fakeSTATE123&code=" + self.GOOD.replace("/", "%2F") + "&scope=email"):
            with self.subTest(code=code[:20]):
                rig = self.rig()
                lid = rig.auth.login("code")["login_id"]
                rig.auth.login_code(lid, code)
                self.assertEqual(self.wait_state(rig.auth, lid, ("succeeded", "failed"))["state"], "succeeded")
                self.assertEqual(len(rig.rows("login")), 1)

    def test_failure_reasons_come_from_the_cli_output(self):
        for scenario, code, want in (("login_ok", "4/0AwrongCODE", "invalid_code"), ("login_token_fail", self.GOOD, "token_exchange_failed")):
            with self.subTest(scenario):
                rig = self.rig(scenario)
                lid = rig.auth.login("code")["login_id"]
                rig.auth.login_code(lid, code)
                st = self.wait_state(rig.auth, lid, ("succeeded", "failed"))
                self.assertEqual((st["state"], st["error_code"]), ("failed", want))
                self.assertEqual(rig.rows("usage"), [])
                self.assertNotEqual(rig.cache.get(ROUTE).state, "logged_in")
                self.assertFalse(rig.auth.in_progress())

    def test_stdin_closed_without_a_code_is_the_cli_cancelled_reason(self):
        rig = self.rig()
        lid = rig.auth.login("code")["login_id"]
        rig.auth._flow.close_stdin()
        st = self.wait_state(rig.auth, lid, ("succeeded", "failed"))
        self.assertEqual((st["state"], st["error_code"]), ("failed", "cancelled"))

    def test_bad_codes_are_refused_before_reaching_the_cli_and_the_flow_keeps_waiting(self):
        rig = self.rig()
        lid = rig.auth.login("code")["login_id"]
        for bad in ("", "   \n\t", "x" * (web_login.CODE_MAX + 1), "코드", "\x00\x01", None, 123):
            with self.assertRaises(ConnectError) as cm:
                rig.auth.login_code(lid, bad)
            self.assertEqual((cm.exception.status, cm.exception.code), (422, "bad_code"), repr(bad)[:20])
        self.assertEqual(rig.auth.login_state(lid)["state"], "awaiting_code")
        self.assertEqual(rig.rows("login"), [])                            # CLI 는 아직 아무것도 받지 않았다
        rig.auth.login_code(lid, "x" * web_login.CODE_MAX)                 # 상한 그대로는 받는다(틀린 코드라 실패)
        st = self.wait_state(rig.auth, lid, ("succeeded", "failed"))
        self.assertEqual((st["state"], st["error_code"]), ("failed", "invalid_code"))

    def test_a_code_is_taken_once_and_only_for_a_known_waiting_flow(self):
        rig = self.rig()
        with self.assertRaises(ConnectError) as cm:
            rig.auth.login_code("nope-nope-nope", self.GOOD)
        self.assertEqual((cm.exception.status, cm.exception.code), (404, "not_found"))
        lid = rig.auth.login("code")["login_id"]
        with self.assertRaises(ConnectError) as cm:
            rig.auth.login_code("wrong-id-123", self.GOOD)
        self.assertEqual(cm.exception.code, "not_found")
        rig.auth.login_code(lid, self.GOOD)
        with self.assertRaises(ConnectError) as cm:
            rig.auth.login_code(lid, self.GOOD)
        self.assertEqual((cm.exception.status, cm.exception.code), (409, "bad_state"))
        self.wait_state(rig.auth, lid, ("succeeded",))
        with self.assertRaises(ConnectError) as cm:
            rig.auth.login_code(lid, self.GOOD)
        self.assertEqual(cm.exception.code, "bad_state")
        self.assertEqual(len(rig.rows("login")), 1)

    def test_cancel_closes_stdin_and_ends_the_child(self):
        rig = self.rig()
        out = rig.auth.login("code")
        proc = rig.auth._flow.proc
        self.assertIsNone(proc.poll())
        self.assertEqual(rig.auth.login_cancel(out["login_id"]), {"state": "cancelled"})
        self.assertIsNotNone(proc.poll())
        self.assertTrue(proc.stdin.closed)
        self.assertFalse(rig.auth.in_progress())
        with self.assertRaises(ConnectError) as cm:
            rig.auth.login_code(out["login_id"], self.GOOD)
        self.assertEqual(cm.exception.code, "bad_state")
        self.assertEqual(rig.rows("login"), [])

    def test_cancel_kills_the_grandchild(self):
        rig = self.rig("login_grandchild")
        out = rig.auth.login("code")
        pids = read_pids(rig_pidfile(rig))
        if pids is None:
            self.fail("가짜 agy 가 손자를 띄우지 않았다")
        owned = (pids["child"], pids["grandchild"])
        try:
            self.assertTrue(all(jobobj.pid_running(pid) for pid in owned), owned)
            self.assertEqual(rig.auth.login_cancel(out["login_id"])["state"], "cancelled")
            self.assertTrue(wait_gone(pids["child"]), "로그인 CLI 가 남았다")
            self.assertTrue(wait_gone(pids["grandchild"]), "로그인 손자가 남았다")
        finally:
            kill_owned(owned)

    def test_timeout_ends_a_silent_child(self):
        rig = self.rig("login_silent")
        rig.auth.login_timeout_s = 1.0
        rig.auth.url_wait_s = 0.2
        out = rig.auth.login("code")
        self.assertIsNone(out["url"])
        proc = rig.auth._flow.proc
        self.assertEqual(self.wait_state(rig.auth, out["login_id"], ("timeout",), timeout=15)["state"], "timeout")
        self.assertIsNotNone(proc.poll())
        self.assertFalse(rig.auth.in_progress())
        self.assertEqual(web_login.LOGIN_TIMEOUT_S, 300.0)                 # 기본 한도는 5분

    def test_no_address_waits_for_a_code_and_an_immediate_exit_is_confirmed_by_usage(self):
        rig = self.rig("login_no_url")
        rig.auth.url_wait_s = 0.5
        out = rig.auth.login("code")
        self.assertIsNone(out["url"])
        self.assertEqual(rig.auth.login_state(out["login_id"]), {"state": "awaiting_code"})
        rig.auth.login_cancel(out["login_id"])
        rig = self.rig("login_exit_now")                                   # 주소 없이 곧바로 0(이미 로그인된 경우의 모양 `[미검증]`)
        rig.auth.url_wait_s = 0.5
        lid = rig.auth.login("code")["login_id"]
        self.assertEqual(self.wait_state(rig.auth, lid, ("succeeded", "failed"))["state"], "succeeded")
        self.assertEqual(len(rig.rows("usage")), 1)

    def test_exit_zero_is_not_enough_when_usage_does_not_confirm(self):
        for scenario in ("login_ok_usage_auth", "login_ok_usage_garbage"):
            with self.subTest(scenario):
                rig = self.rig(scenario)
                lid = rig.auth.login("code")["login_id"]
                rig.auth.login_code(lid, self.GOOD)
                st = self.wait_state(rig.auth, lid, ("succeeded", "failed"))
                self.assertEqual((st["state"], st["error_code"]), ("failed", "login_failed"))
                self.assertNotEqual(rig.cache.get(ROUTE).state, "logged_in")
                self.assertEqual(rig.rows("p"), [])

    def test_a_login_does_not_clear_an_isolation_block(self):
        rig = self.rig()
        rig.auth.outcome_sink(rig.cache)(errors.ISOLATION_VIOLATION)
        lid = rig.auth.login("code")["login_id"]
        rig.auth.login_code(lid, self.GOOD)
        st = self.wait_state(rig.auth, lid, ("succeeded", "failed"))
        self.assertEqual((st["state"], st["error_code"]), ("failed", "login_failed"))
        self.assertEqual(rig.cache.get(ROUTE).state, "policy_blocked")
        self.assertEqual(rig.auth.blocked, errors.ISOLATION_VIOLATION)

    def test_the_code_is_never_kept_logged_recorded_or_put_in_an_error(self):
        leak = "4/0AsentinelLEAKcheck" + "Q" * 12
        rig = self.rig(env={**os.environ, "GEMINI_API_KEY": SENTINEL})
        with self.assertLogs(level="DEBUG") as logs:
            logging.getLogger().debug("시작")
            lid = rig.auth.login("code")["login_id"]
            for bad in (leak + "é", leak * 40):
                with self.assertRaises(ConnectError) as cm:
                    rig.auth.login_code(lid, bad)
                self.assertNotIn(leak, str(cm.exception) + repr(cm.exception.extra) + repr(cm.exception.args))
            rig.auth.login_code(lid, leak)
            st = self.wait_state(rig.auth, lid, ("succeeded", "failed"))
        self.assertEqual(st["error_code"], "invalid_code")
        flow = rig.auth._flow
        dump = repr(vars(flow)) + json.dumps(rig.auth.login_state(lid)) + rig.rec.read_text(encoding="utf-8") + "\n".join(logs.output) \
            + repr(vars(rig.auth)) + json.dumps(rig.cache.get(ROUTE).view())
        self.assertNotIn(leak, dump)
        self.assertNotIn("invalid_grant", dump)                             # 출력 원문도 남기지 않는다(사유 코드만)
        (row,) = rig.rows("login")
        self.assertNotIn("GEMINI_API_KEY", {n.upper() for n in row["env_names"]})

    def test_start_problems_and_logout(self):
        rig = Rig(self, custom=["D:/nonexistent-agy-dir/agy.exe"])
        with self.assertRaises(ConnectError) as cm:
            rig.auth.login("code")
        self.assertEqual((cm.exception.status, cm.exception.code), (409, "not_installed"))
        self.assertFalse(rig.auth.in_progress())
        unwired = AgyAuth(AuthContext(clock=lambda: 5.0, environ={}))
        with self.assertRaises(ConnectError) as cm:
            unwired.login("code")
        self.assertEqual(cm.exception.code, "not_implemented")
        with self.assertRaises(ConnectError) as cm:
            Rig(self, "ok").auth.logout()                                   # 로그아웃 하위 명령이 없다(대화형 `/logout` 뿐)
        self.assertEqual((cm.exception.status, cm.exception.code), (501, "not_implemented"))

    def test_no_terminal_login_code_remains(self):
        src = inspect.getsource(agy_auth)
        for gone in ("ctx.terminal", "LOGIN_WINDOW_S", "DISPLAY_LOGIN", "_login_at", '"auth", "login"'):
            self.assertNotIn(gone, src, gone)

    def test_every_route_logs_in_through_the_browser_card(self):
        kinds = {r.id: routes.login_kind(r) for r in routes.ROUTES}
        self.assertEqual(set(kinds.values()), {"browser"})
        self.assertEqual(routes.get(ROUTE).auth, "cli_web")


class _Sink:
    """자식 stdin 대신 쓰인 바이트를 모은다."""

    def __init__(self):
        self.data, self.closed = b"", False

    def write(self, b):
        if self.closed:
            raise ValueError("closed")
        self.data += b

    def flush(self):
        pass

    def close(self):
        self.closed = True

    def sent(self):
        return [json.loads(x) for x in self.data.decode("utf-8").splitlines() if x.strip()]


class _Pipe:
    """읽기 쪽은 Channel 이, 쓰기 쪽은 시험이 쓴다(EOF 는 close)."""

    def __init__(self):
        r, w = os.pipe()
        self.r, self.w = os.fdopen(r, "rb"), os.fdopen(w, "wb")

    def line(self, doc):
        self.w.write((doc if isinstance(doc, bytes) else json.dumps(doc).encode()) + b"\n")
        self.w.flush()

    def eof(self):
        self.w.close()


class AcpChannelTest(unittest.TestCase):
    """ACP 통로(acp_login.Channel)와 결과 판정(authenticate). 프로세스 없이 파이프로 본다."""

    def chan(self):
        pipe, sink = _Pipe(), _Sink()
        ch = acp_login.Channel(sink, pipe.r)
        ch.start()
        self.addCleanup(lambda: (pipe.w.closed or pipe.eof(), ch.reader.join(2), pipe.r.close()))
        return ch, pipe, sink

    def test_replies_are_matched_by_id_once_and_other_ids_are_dropped(self):
        ch, pipe, sink = self.chan()
        a = ch.request("initialize", {"x": 1})
        b = ch.request("authenticate", {"methodId": "oauth-personal"})
        self.assertEqual([m["id"] for m in sink.sent()], [a, b])
        self.assertEqual([m["method"] for m in sink.sent()], ["initialize", "authenticate"])
        pipe.line({"jsonrpc": "2.0", "id": 77, "result": {"ok": 1}})                # 보내지 않은 id
        pipe.line({"jsonrpc": "2.0", "id": b, "error": {"code": -32000, "message": "nope"}})
        pipe.line({"jsonrpc": "2.0", "id": b, "result": {}})                        # 같은 id 의 두 번째 응답은 버린다
        pipe.line({"jsonrpc": "2.0", "id": a, "result": {"v": 2}})
        stop = threading.Event()
        got_a = ch.wait(a, time.monotonic() + 5, stop)
        got_b = ch.wait(b, time.monotonic() + 5, stop)
        self.assertEqual((got_a.ok, got_a.result), (True, {"v": 2}))
        self.assertEqual((got_b.ok, got_b.error_code), (False, -32000))
        self.assertEqual(ch.wait(77, time.monotonic() + 0.2, stop), acp_login.TIMEOUT)

    def test_garbage_truncated_and_oversized_lines_are_skipped(self):
        ch, pipe, sink = self.chan()
        rid = ch.request("initialize", {})
        pipe.line(b"not json")
        pipe.line(b'{"jsonrpc":"2.0","id":%d,"result":{"auth' % rid)
        pipe.line(b'{"jsonrpc":"2.0","id":%d,"result":"' % rid + b"y" * (acp_login.LINE_MAX + 10) + b'"}')
        pipe.line(b"[1,2]")
        pipe.line(b'\xff\xfe')
        pipe.line({"jsonrpc": "2.0", "id": True, "result": {}})                     # bool id 는 요청 id 가 아니다
        pipe.line({"jsonrpc": "2.0", "id": rid, "result": {"ok": True}})
        got = ch.wait(rid, time.monotonic() + 5, threading.Event())
        self.assertEqual((got.ok, got.result), (True, {"ok": True}))

    def test_agent_requests_get_method_not_found_and_notifications_are_ignored(self):
        ch, pipe, sink = self.chan()
        rid = ch.request("authenticate", {})
        pipe.line({"jsonrpc": "2.0", "method": "session/update", "params": {}})
        pipe.line({"jsonrpc": "2.0", "id": "agent-7", "method": "fs/read_text_file", "params": {"path": "x"}})
        pipe.line({"jsonrpc": "2.0", "id": rid, "result": {}})
        self.assertTrue(ch.wait(rid, time.monotonic() + 5, threading.Event()).ok)
        replies = [m for m in sink.sent() if "method" not in m]
        self.assertEqual(replies, [{"jsonrpc": "2.0", "id": "agent-7", "error": {"code": -32601, "message": "method not found"}}])
        self.assertEqual(ch.answered, 1)

    def test_eof_is_exited_stop_beats_eof_and_reply_and_the_deadline_holds(self):
        ch, pipe, sink = self.chan()
        rid = ch.request("authenticate", {})
        t0 = time.monotonic()
        self.assertEqual(ch.wait(rid, t0 + 0.3, threading.Event()), acp_login.TIMEOUT)
        self.assertGreaterEqual(time.monotonic() - t0, 0.25)
        pipe.line({"jsonrpc": "2.0", "id": rid, "result": {}})
        stop = threading.Event()
        stop.set()
        time.sleep(0.2)
        self.assertEqual(ch.wait(rid, time.monotonic() + 5, stop), acp_login.STOPPED)       # 취소가 응답보다 먼저다
        pipe.eof()
        ch.reader.join(2)
        self.assertEqual(ch.wait(rid, time.monotonic() + 5, stop), acp_login.STOPPED)       # 취소가 EOF 보다 먼저다
        self.assertEqual(ch.wait(rid + 1, time.monotonic() + 5, threading.Event()), acp_login.EXITED)

    def test_error_replies_keep_only_a_code_and_a_cancel_bit(self):
        r = acp_login._error_reply({"code": -32000, "message": "token exchange failed for someone@example.com"})
        self.assertEqual((r.ok, r.error_code, r.cancel_like), (False, -32000, False))
        self.assertEqual(set(acp_login.Reply.__slots__), {"ok", "result", "error_code", "cancel_like"})
        self.assertTrue(acp_login._error_reply({"code": 1, "message": "Authentication cancelled: access_denied"}).cancel_like)
        self.assertTrue(acp_login._error_reply({"code": 1, "message": "x", "data": "user denied"}).cancel_like)
        self.assertEqual(acp_login._error_reply("garbage").error_code, None)
        self.assertEqual(acp_login._error_reply({"code": True}).error_code, None)

    def test_offers_oauth(self):
        self.assertTrue(acp_login.offers_oauth({"authMethods": [{"id": "gemini-api-key"}, {"id": "oauth-personal"}]}))
        for bad in ({"authMethods": [{"id": "gemini-api-key"}, {"id": "oauth-business"}]}, {"authMethods": "oauth-personal"}, {}, None, []):
            self.assertFalse(acp_login.offers_oauth(bad), bad)


class _Script:
    """authenticate() 판정 시험용 통로: 요청을 적고 정해 둔 응답을 차례로 돌려준다."""

    def __init__(self, *answers):
        self.answers, self.sent, self.waits = list(answers), [], []

    def request(self, method, params):
        self.sent.append((method, params))
        return len(self.sent)

    def wait(self, rid, until, stop):
        self.waits.append(until)
        return self.answers.pop(0)


class AcpOutcomeTest(unittest.TestCase):
    OAUTH = acp_login.Reply(True, result={"authMethods": [{"id": "gemini-api-key"}, {"id": "oauth-personal"}]})

    def run_script(self, *answers, deadline_in=60.0, init_timeout=5.0):
        s = _Script(*answers)
        got = acp_login.authenticate(s, deadline=time.monotonic() + deadline_in, stop=threading.Event(), init_timeout=init_timeout)
        return got, s

    def test_the_only_requests_are_initialize_and_authenticate_with_oauth_personal(self):
        got, s = self.run_script(self.OAUTH, acp_login.Reply(True, result={}))
        self.assertEqual(got, acp_login.OK)
        self.assertEqual(s.sent, [("initialize", {"protocolVersion": 1, "clientCapabilities": {}}), ("authenticate", {"methodId": "oauth-personal"})])
        self.assertLess(s.waits[0], s.waits[1])                             # initialize 는 짧은 한도, authenticate 는 전체 한도

    def test_outcome_table(self):
        R = acp_login.Reply
        cases = (
            ((self.OAUTH, R(False, error_code=-32000)), acp_login.AUTH_FAILED),
            ((self.OAUTH, R(False, error_code=-32000, cancel_like=True)), acp_login.DENIED),
            ((self.OAUTH, acp_login.EXITED), acp_login.EXITED),
            ((self.OAUTH, acp_login.STOPPED), acp_login.STOPPED),
            ((self.OAUTH, acp_login.TIMEOUT), acp_login.TIMEOUT),
            ((R(True, result={"authMethods": [{"id": "gemini-api-key"}]}),), acp_login.ACP_UNSUPPORTED),
            ((R(False, error_code=-32603),), acp_login.ACP_UNSUPPORTED),
            ((acp_login.EXITED,), acp_login.ACP_UNSUPPORTED),
            ((acp_login.TIMEOUT,), acp_login.ACP_UNSUPPORTED),
            ((acp_login.STOPPED,), acp_login.STOPPED),
        )
        for answers, want in cases:
            with self.subTest(want=want, n=len(answers)):
                got, s = self.run_script(*answers)
                self.assertEqual(got, want)
                self.assertEqual(len(s.sent), len(answers))                 # 실패한 initialize 뒤에는 authenticate 를 보내지 않는다

    def test_an_init_wait_that_reaches_the_overall_deadline_is_a_timeout(self):
        got, _ = self.run_script(acp_login.TIMEOUT, deadline_in=-1.0)
        self.assertEqual(got, acp_login.TIMEOUT)


class AcpLoginTest(unittest.TestCase):
    """기본 로그인(`login()`)은 `agy acp` 에 ACP `initialize` → `authenticate(oauth-personal)` 를 보낸다. agy 가 브라우저를 열고 로컬 콜백으로 끝낸다.
    와스크는 주소·코드를 받지 않는다. 성공 확인은 `agy usage --json` 한 번이다. 가짜 agy 만 쓴다."""

    def setUp(self):
        self.auths = []

    def tearDown(self):
        for a in self.auths:
            f = a._flow
            if f is not None and not f.finished():
                f.cancelled.set()
                web_login.end(f.proc)
                f.close_stdin()
                f.done.wait(5)

    def rig(self, scenario="acp_ok", **kw):
        pdir = tempfile.mkdtemp(dir=TMP_ROOT)
        self.addCleanup(shutil.rmtree, pdir, True)
        rig = Rig(self, scenario, extra=("--pidfile", str(Path(pdir) / "pids.json")), **kw)
        rig.auth.acp_init_timeout_s = 5.0
        self.auths.append(rig.auth)
        return rig

    def wait_done(self, a, lid, timeout=20.0):
        end = time.time() + timeout
        st = None
        while time.time() < end:
            st = a.login_state(lid)
            if st and st["state"] not in ("awaiting_browser",):
                return st
            time.sleep(0.05)
        self.fail(f"로그인이 끝나지 않았다: {st}")

    def acp_rows(self, rig, key="method"):
        return [r[key] for r in rig.rows("acp") if r.get(key) is not None]

    def test_login_starts_agy_acp_windowless_with_pipes_and_stderr_apart_and_returns_no_url(self):
        seen = {}
        real = spawn.ChildSpawner.popen

        def spy(self_, cmd, **kw):
            seen.update(kw, cmd=list(cmd), popen_cls=self_._popen_cls)
            return real(self_, cmd, **kw)
        with mock.patch.object(spawn.ChildSpawner, "popen", spy):
            rig = self.rig("acp_silent")
            out = rig.auth.login()
        self.assertEqual(set(out), {"kind", "login_id", "receive", "expires_at", "url"})
        self.assertEqual((out["kind"], out["receive"], out["url"]), ("browser", "acp", None))
        self.assertEqual(seen["cmd"], ["agy", "acp"])                       # `--login`·`--gemini-dir` 없음: 사용자의 기본 저장소에 로그인한다
        self.assertIs(seen["stdin"], subprocess.PIPE)
        self.assertIs(seen["stdout"], subprocess.PIPE)
        self.assertIs(seen["stderr"], subprocess.DEVNULL)                   # stdout 은 JSON-RPC 만(stderr 를 섞지 않는다)
        self.assertNotIn("text", seen)                                      # 바이너리 파이프
        if os.name == "nt":
            self.assertTrue(seen["creationflags"] & jobobj.CREATE_NO_WINDOW)
        else:
            self.assertNotIn("creationflags", seen)
        self.assertIs(seen["popen_cls"], subprocess.Popen)                  # 잡 오브젝트 없음(성공 때 브라우저를 닫지 않는다)
        self.assertTrue(wait_for(lambda: self.acp_rows(rig) == ["initialize", "authenticate"]))
        self.assertEqual(rig.auth.login_state(out["login_id"]), {"state": "awaiting_browser"})
        self.assertTrue(rig.auth.in_progress())
        with self.assertRaises(ConnectError) as cm:
            rig.auth.login()
        self.assertEqual((cm.exception.status, cm.exception.code), (409, "login_in_progress"))
        with self.assertRaises(ConnectError) as cm:
            rig.auth.login_code(out["login_id"], AGY_GOOD_CODE)             # 자동 로그인에는 코드 칸이 없다
        self.assertEqual((cm.exception.status, cm.exception.code), (409, "bad_state"))

    def test_success_is_confirmed_by_one_usage_read_and_agy_ends_on_its_own(self):
        rig = self.rig("acp_ok")
        with mock.patch.object(jobobj, "taskkill_tree", side_effect=AssertionError("성공 뒤에 트리를 끝내면 안 된다")):
            lid = rig.auth.login()["login_id"]
            st = self.wait_done(rig.auth, lid)
        self.assertEqual(st, {"state": "succeeded"})
        self.assertEqual(rig.cache.get(ROUTE).state, "logged_in")
        self.assertFalse(rig.auth.in_progress())
        self.assertEqual(len(rig.rows("usage")), 1)
        self.assertEqual(rig.rows("p"), [])                                 # 모델 호출 없음
        rows = rig.rows("acp")
        self.assertEqual(rows[0]["params"], {"protocolVersion": 1, "clientCapabilities": {}})
        self.assertEqual(self.acp_rows(rig, "method_id"), ["oauth-personal"])
        self.assertEqual(self.acp_rows(rig, "event"), ["eof"])              # stdin 을 닫아 agy 가 스스로 끝났다
        self.assertEqual(rig.auth._flow.proc.poll(), 0)

    def test_exit_without_a_response(self):
        rig = self.rig("acp_exit0")                                         # 응답 없이 0: usage 로 확인한다
        st = self.wait_done(rig.auth, rig.auth.login()["login_id"])
        self.assertEqual(st, {"state": "succeeded"})
        self.assertEqual(len(rig.rows("usage")), 1)
        rig = self.rig("acp_exit1")
        st = self.wait_done(rig.auth, rig.auth.login()["login_id"])
        self.assertEqual(st, {"state": "failed", "error_code": "auth_failed"})
        self.assertEqual(rig.rows("usage"), [])

    def test_failure_reasons(self):
        for scenario, want, auth_sent in (("acp_error", "auth_failed", True), ("acp_stray_error", "auth_failed", True),
                                          ("acp_denied", "cancelled", True), ("acp_no_oauth", "acp_unsupported", False),
                                          ("acp_init_error", "acp_unsupported", False), ("acp_noinit", "acp_unsupported", False),
                                          ("acp_ok_usage_auth", "login_failed", True)):
            with self.subTest(scenario):
                rig = self.rig(scenario)
                rig.auth.acp_init_timeout_s = 0.5
                with mock.patch.object(jobobj, "taskkill_tree", side_effect=AssertionError("실패 응답 뒤에도 트리를 끝내지 않는다")):
                    st = self.wait_done(rig.auth, rig.auth.login()["login_id"])
                self.assertEqual(st, {"state": "failed", "error_code": want})
                self.assertNotEqual(rig.cache.get(ROUTE).state, "logged_in")
                self.assertFalse(rig.auth.in_progress())
                self.assertEqual("authenticate" in self.acp_rows(rig), auth_sent)
                self.assertEqual(len(rig.rows("usage")), 1 if scenario == "acp_ok_usage_auth" else 0)
                self.assertIsNotNone(rig.auth._flow.proc.poll())

    def test_agent_requests_are_answered_and_noise_is_skipped(self):
        rig = self.rig("acp_ask")
        self.assertEqual(self.wait_done(rig.auth, rig.auth.login()["login_id"]), {"state": "succeeded"})
        (row,) = [r for r in rig.rows("acp") if r.get("event") == "client_reply"]
        self.assertEqual((row["error_code"], row["reply_id"]), (-32601, "agent-1"))
        rig = self.rig("acp_noisy")
        self.assertEqual(self.wait_done(rig.auth, rig.auth.login()["login_id"]), {"state": "succeeded"})

    def test_cancel_is_cancelled_and_ends_the_child(self):
        for i in range(5):                                                  # 취소가 만든 EOF 를 종료(실패)로 읽지 않는다
            with self.subTest(i=i):
                rig = self.rig("acp_silent")
                out = rig.auth.login()
                self.assertTrue(wait_for(lambda: "authenticate" in self.acp_rows(rig)))
                proc = rig.auth._flow.proc
                self.assertEqual(rig.auth.login_cancel(out["login_id"]), {"state": "cancelled"})
                self.assertIsNotNone(proc.poll())
                self.assertEqual(rig.auth.login_state(out["login_id"]), {"state": "cancelled"})
                self.assertFalse(rig.auth.in_progress())
                self.assertEqual(rig.rows("usage"), [])

    def test_cancel_kills_the_grandchild(self):
        rig = self.rig("acp_grandchild")
        out = rig.auth.login()
        pids = read_pids(rig_pidfile(rig))
        if pids is None:
            self.fail("가짜 agy 가 손자를 띄우지 않았다")
        owned = (pids["child"], pids["grandchild"])
        try:
            self.assertTrue(all(jobobj.pid_running(pid) for pid in owned), owned)
            self.assertEqual(rig.auth.login_cancel(out["login_id"])["state"], "cancelled")
            self.assertTrue(wait_gone(pids["child"]), "로그인 CLI 가 남았다")
            self.assertTrue(wait_gone(pids["grandchild"]), "로그인 손자가 남았다")
        finally:
            kill_owned(owned)

    def test_timeout_ends_a_silent_child(self):
        rig = self.rig("acp_silent")
        rig.auth.login_timeout_s = 1.0
        out = rig.auth.login()
        proc = rig.auth._flow.proc
        self.assertEqual(self.wait_done(rig.auth, out["login_id"], 15), {"state": "timeout"})
        self.assertIsNotNone(proc.poll())
        self.assertFalse(rig.auth.in_progress())
        self.assertEqual(out["expires_at"] - rig.auth._flow.started, 1.0)
        self.assertEqual(web_login.LOGIN_TIMEOUT_S, 300.0)                 # 기본 한도는 5분

    def test_switching_to_the_code_login_and_unknown_modes(self):
        rig = self.rig("acp_silent")
        out = rig.auth.login()
        with self.assertRaises(ConnectError) as cm:
            rig.auth.login("code")                                          # 진행 중이면 먼저 취소해야 한다
        self.assertEqual(cm.exception.code, "login_in_progress")
        rig.auth.login_cancel(out["login_id"])
        with self.assertRaises(ConnectError) as cm:
            rig.auth.login("terminal")
        self.assertEqual((cm.exception.status, cm.exception.code), (422, "invalid"))
        rig.auth.url_wait_s = 10.0
        out = rig.auth.login("code")                                       # 가짜의 `acp --login`(기본 login=ok) 이 주소를 낸다
        self.assertEqual((out["receive"], rig.auth.login_state(out["login_id"])["state"]), ("paste", "awaiting_code"))
        self.assertTrue(out["url"].startswith("https://accounts.google.com/"))
        self.assertEqual(AgyAuth.login_modes, ("code",))

    def test_a_login_does_not_clear_an_isolation_block(self):
        rig = self.rig("acp_ok")
        rig.auth.outcome_sink(rig.cache)(errors.ISOLATION_VIOLATION)
        st = self.wait_done(rig.auth, rig.auth.login()["login_id"])
        self.assertEqual(st, {"state": "failed", "error_code": "login_failed"})
        self.assertEqual(rig.cache.get(ROUTE).state, "policy_blocked")

    def test_no_raw_reply_text_is_kept_and_auth_variables_are_removed(self):
        rig = self.rig("acp_error", env={**os.environ, "GEMINI_API_KEY": SENTINEL})
        with self.assertLogs(level="DEBUG") as logs:
            logging.getLogger().debug("시작")
            lid = rig.auth.login()["login_id"]
            st = self.wait_done(rig.auth, lid)
        self.assertEqual(st["error_code"], "auth_failed")
        dump = repr(vars(rig.auth._flow)) + json.dumps(rig.auth.login_state(lid)) + "\n".join(logs.output) + repr(vars(rig.auth)) \
            + json.dumps(rig.cache.get(ROUTE).view())
        for raw in ("token exchange failed", "Authentication failed", "Antigravity ACP Server", "authMethods"):
            self.assertNotIn(raw, dump)
        names = {n.upper() for r in rig.rows("acp") for n in r["env_names"]}
        self.assertNotIn("GEMINI_API_KEY", names)

    def test_unwired_and_missing(self):
        rig = Rig(self, custom=["D:/nonexistent-agy-dir/agy.exe"])
        with self.assertRaises(ConnectError) as cm:
            rig.auth.login()
        self.assertEqual((cm.exception.status, cm.exception.code), (409, "not_installed"))
        self.assertFalse(rig.auth.in_progress())
        with self.assertRaises(ConnectError) as cm:
            AgyAuth(AuthContext(clock=lambda: 5.0, environ={})).login()
        self.assertEqual(cm.exception.code, "not_implemented")


def rig_pidfile(rig):
    argv = rig.loc._custom_value()
    return argv[argv.index("--pidfile") + 1]


class RuntimeWiringTest(unittest.TestCase):
    def rt(self, scenario, clock=time.time, model_dir=None, **kw):
        rig = Rig(self, scenario, clock=clock, **kw)
        tmp = tempfile.mkdtemp(dir=TMP_ROOT)
        self.addCleanup(shutil.rmtree, tmp, True)
        return rig, rig.runtime(acked_store(tmp), clock, model_dir)

    def test_query_success_through_the_runtime_updates_the_status(self):
        rig, rt = self.rt("ok")
        self.assertEqual(rt.status.get(ROUTE).state, "unknown")
        res = rt.resolve(ROUTE).ask_fn(GOOD, wowdb=False, timeout=60)
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["lines"], ["가짜 agy 답"])
        self.assertEqual(rt.status.get(ROUTE).state, "logged_in")
        self.assertEqual(len(rig.rows("p")), 1)

    def test_the_harness_request_reaches_agy_with_the_default_model_the_plugin_and_exact_allow_rules(self):
        rig, rt = self.rt("ok")
        res = rt.resolve(ROUTE).ask_fn(GOOD, wowdb=True, timeout=60)
        self.assertTrue(res["ok"], res)
        (row,) = rig.rows("p")
        self.assertIsNone(row["model"])                                                   # 선택에 모델이 없으면 기본 단계: `--model` 을 붙이지 않는다
        self.assertIn("wowdb", row["mcp_servers"])
        allow = row["settings"]["permissions"]["allow"]
        self.assertIn("mcp(wask_wowdb/search)", allow)
        self.assertTrue(all(r.startswith("mcp(wask_") and "*" not in r for r in allow), allow)
        self.assertEqual(row["settings"]["permissions"]["deny"], ["command(*)"])
        self.assertNotIn("--mcp-config", row["flags"])
        self.assertEqual(sorted(row["plugin_files"]), ["mcp_config.json", "plugin.json"])

    def test_query_auth_failure_is_classified_and_blocks_the_next_query_at_the_gate(self):
        rig, rt = self.rt("auth_fail")
        res = rt.resolve(ROUTE).ask_fn(GOOD, wowdb=False, timeout=60)
        self.assertEqual((res["ok"], res["error_kind"]), (False, "auth_required"))
        self.assertEqual(rt.status.get(ROUTE).state, "logged_out")
        self.assertTrue(connect_skip_salvage(res))
        again = rt.resolve(ROUTE)
        self.assertEqual((again.gate.passed, again.gate.reason), (False, "auth_required"))
        self.assertEqual(len(rig.rows("p")), 1)

    def test_isolation_violation_blocks_the_route_even_after_the_cache_expires(self):
        clock = [1000.0]
        rig, rt = self.rt("agy_shell", clock=lambda: clock[0])
        res = rt.resolve(ROUTE).ask_fn(GOOD, wowdb=False, timeout=60)
        self.assertEqual((res["ok"], res["error_kind"]), (False, "isolation_violation"))
        self.assertEqual(rt.status.get(ROUTE).state, "policy_blocked")
        self.assertEqual(rt.resolve(ROUTE).gate.reason, "policy_blocked")
        st = rt.check(ROUTE)                                  # 연결 확인이 차단을 지우지 못한다(모델 호출도 없다)
        self.assertEqual(st.state, "policy_blocked")
        clock[0] += 10 * 3600                                 # 상태 캐시는 연결 확인이 시각을 붙인 뒤 TTL 로 사라진다
        self.assertEqual(rt.status.get(ROUTE).state, "unknown")
        self.assertTrue(rt.resolve(ROUTE).gate.passed)
        again = rt.resolve(ROUTE).ask_fn(GOOD, wowdb=False, timeout=60)      # 그래도 실행기가 실행 전에 막는다(서비스를 다시 시작할 때까지)
        self.assertEqual((again["ok"], again["error_kind"]), (False, "policy_blocked"))
        self.assertEqual(len(rig.rows("p")), 1)

    def test_salvage_is_off_for_this_route_and_spawns_nothing(self):
        rig, rt = self.rt("ok")
        res = rt.resolve(ROUTE).ask_fn(GOOD, tier="salvage", evidence="- x: y", timeout=30)
        self.assertFalse(res["ok"])
        self.assertEqual(rig.rows(), [])

    def test_connect_check_is_exactly_one_call_and_nothing_else_makes_one(self):
        rig, rt = self.rt("ok")
        rt.providers_view()
        rt.state_summary()
        checked = []
        with mock.patch.object(rt.status, "check", lambda rid, a, force=False: checked.append(rid)):
            rt.start_background_checks().join(10)
        self.assertNotIn(ROUTE, checked)
        self.assertEqual([r["kind"] for r in rig.rows()], ["usage"])    # 시작 때 모델 호출 없는 무료 읽기(agy usage) 한 번만
        self.assertEqual(rig.rows("p"), [])
        st = rt.check(ROUTE)
        self.assertEqual(st.state, "logged_in")
        self.assertEqual(len(rig.rows("p")), 1)
        rt.providers_view()
        self.assertEqual(len(rig.rows("p")), 1)
        self.assertEqual(next(r for r in rt.providers_view()["routes"] if r["id"] == "gemini.agy")["status"]["state"], "logged_in")

    def test_login_through_the_runtime_is_a_paste_flow_and_makes_no_model_call(self):
        rig, rt = self.rt("login_ok")
        rig.auth.url_wait_s = 10.0
        card = lambda: next(r for r in rt.providers_view()["routes"] if r["id"] == "gemini.agy")      # noqa: E731
        self.assertEqual(card()["login"], {"kind": "browser", "in_progress": False})
        out = rt.login(ROUTE, "code")
        self.addCleanup(lambda: rig.auth._flow.finished() or rt.login_cancel(ROUTE, out["login_id"]))
        self.assertEqual((out["kind"], out["receive"]), ("browser", "paste"))
        self.assertEqual(rt.login_state(ROUTE, out["login_id"])["state"], "awaiting_code")
        self.assertEqual(card()["login"], {"kind": "browser", "in_progress": True})
        self.assertEqual(rt.status.get(ROUTE).state, "unknown")              # 웹 로그인은 상태를 logging_in 으로 두지 않는다
        with self.assertRaises(ConnectError) as cm:
            rt.login(ROUTE)
        self.assertEqual(cm.exception.code, "login_in_progress")
        self.assertEqual(rt.login_code(ROUTE, out["login_id"], LoginTest.GOOD), {"state": "exchanging"})
        end = time.time() + 20
        while time.time() < end and rt.login_state(ROUTE, out["login_id"])["state"] == "exchanging":
            time.sleep(0.05)
        self.assertEqual(rt.login_state(ROUTE, out["login_id"])["state"], "succeeded")
        self.assertEqual(card()["status"]["state"], "logged_in")
        self.assertEqual(card()["login"], {"kind": "browser", "in_progress": False})
        self.assertEqual(rig.rows("p"), [])                                  # 로그인·확인·보기 어디서도 모델 호출이 없다
        self.assertEqual(len(rig.rows("usage")), 1)
        with self.assertRaises(ConnectError) as cm:
            rt.logout(ROUTE)
        self.assertEqual(cm.exception.code, "not_implemented")

    def test_default_login_through_the_runtime_is_acp_and_modes_are_checked(self):
        rig, rt = self.rt("acp_ok")
        card = lambda: next(r for r in rt.providers_view()["routes"] if r["id"] == "gemini.agy")      # noqa: E731
        for route_id, mode in ((ROUTE, "terminal"), ("claude.cli", "code")):
            with self.assertRaises(ConnectError) as cm:
                rt.login(route_id, mode)
            self.assertEqual((cm.exception.status, cm.exception.code), (422, "invalid"))
        self.assertEqual(rig.rows(), [])                                     # 거부된 방식은 프로세스를 띄우지 않는다
        out = rt.login(ROUTE)
        self.assertEqual((out["kind"], out["receive"], out["url"]), ("browser", "acp", None))
        self.assertTrue(wait_for(lambda: rt.login_state(ROUTE, out["login_id"])["state"] != "awaiting_browser", 20))
        self.assertEqual(rt.login_state(ROUTE, out["login_id"]), {"state": "succeeded"})
        self.assertEqual(card()["status"]["state"], "logged_in")
        self.assertEqual(rig.rows("p"), [])
        self.assertEqual(len(rig.rows("usage")), 1)

    def test_connect_check_is_the_only_model_call(self):
        rig, rt = self.rt("ok")
        rt.providers_view()
        self.assertEqual(rig.rows(), [])
        self.assertEqual(rt.check(ROUTE).state, "logged_in")
        self.assertEqual(len(rig.rows("p")), 1)


def connect_skip_salvage(res):
    return errors.skip_salvage(res)


class ModelCatalogTest(unittest.TestCase):
    """선택지는 모델 단계(기본·라이트·미디엄·하이)와 추론 깊이(기본·낮음·중간·높음·최고)이고, 실제 모델은 `agy models` 목록에서 푼다. 계열이 크기이고 접미사가 깊이다
    (지금은 계열이 하나라 모든 크기가 그 계열). 모델 id 는 `--model` 로 그대로 넘어가고 답 캐시 서명에 들어간다."""
    IDS = ["gemini-4-hydrogen-low", "gemini-4-hydrogen-medium", "gemini-4-hydrogen-high", "gemini-4-hydrogen-xhigh"]
    LISTING = "Fetching available models...\n" + "".join(f"{i}\t{i}\n" for i in IDS)

    def test_catalog_lists_the_four_tiers(self):
        from wask.connect import models
        v = models.view(ROUTE)
        self.assertEqual([m["id"] for m in v], ["default", "light", "medium", "high"])
        self.assertEqual([m["label"] for m in v], ["기본", "라이트", "미디엄", "하이"])
        self.assertEqual([m["class"] for m in v], ["cli_default", "fast", "standard", "deep"])
        self.assertEqual([m["default"] for m in v], [True, False, False, False])
        self.assertEqual(models.default_model(ROUTE), "default")
        for t in ("default", "light", "medium", "high"):
            self.assertTrue(models.valid_model(ROUTE, t))
        for bad in (None, "", "gemini-4-hydrogen-low", "xhigh", "no-such-model"):
            self.assertFalse(models.valid_model(ROUTE, bad), bad)

    def test_stored_legacy_values_move_to_tiers_and_unknown_ones_are_dropped(self):
        lenient = selection.lenient({"route": ROUTE, "models": {ROUTE: "gemini-4-hydrogen-medium", "claude.cli": "sonnet", "codex.cli": None}})
        self.assertEqual(lenient["models"], {ROUTE: "default", "claude.cli": "medium", "codex.cli": "default"})       # 예전 모델 id: 크기는 기본, 깊이는 접미사
        self.assertEqual(lenient["efforts"], {ROUTE: "medium"})
        for old in (None, "gemini-4-hydrogen", "no-such"):
            self.assertEqual(selection.lenient({"route": ROUTE, "models": {ROUTE: old}})["models"], {}, old)             # 버리면 기본 단계로 돌아간다
        self.assertEqual(selection.model_for({"selection": {"route": ROUTE, "models": {ROUTE: None}}}, ROUTE), "default")
        for bad in (None, "gemini-4-hydrogen-low"):
            with self.assertRaises(selection.SelectionInvalid):
                selection.normalize({"route": ROUTE, "models": {ROUTE: bad}})
        self.assertEqual(selection.normalize({"route": ROUTE, "models": {ROUTE: "high"}})["models"], {ROUTE: "high"})

    def test_a_tier_runs_the_listed_model_and_an_unlisted_directory_runs_without_the_flag(self):
        d = model_directory.ModelDirectory(lambda rid, args: self.LISTING)
        self.assertTrue(d.refresh(ROUTE))
        tier_default = {"light": "gemini-4-hydrogen-low", "medium": "gemini-4-hydrogen-low", "high": "gemini-4-hydrogen-high"}   # 깊이 기본 = 단계별 접미사
        for eff, want in (("default", None), ("low", "gemini-4-hydrogen-low"), ("high", "gemini-4-hydrogen-high"), ("xhigh", "gemini-4-hydrogen-xhigh")):
            for tier in ("light", "medium", "high"):                                  # 계열이 하나라 크기는 가르지 않는다
                want = tier_default[tier] if eff == "default" else want
                with self.subTest(tier=tier, effort=eff):
                    rig = Rig(self, "ok")
                    rt = rig.runtime(None, model_dir=d)
                    r = rt.resolve(ROUTE, tier, eff)
                    self.assertEqual((r.tier, r.model, r.resolution["source"], r.effort), (tier, want, "live", eff))
                    self.assertTrue(r.cache_route.endswith("|" + want + ("" if eff == "default" else "+" + eff)))          # 깊이를 정했으면 서명에 `+깊이`
        rig = Rig(self, "ok")
        r = rig.runtime(None).resolve(ROUTE, "high")                                  # 목록이 없다: 예외 없이 모델 인자 없음
        self.assertEqual((r.model, r.resolution["source"], r.cache_route.rsplit("|", 1)[1]), (None, "fallback", "~default"))

    def test_the_cache_signature_differs_per_model(self):
        sigs = {sv.cache_route("gemini_agy", m) for m in self.IDS}
        self.assertEqual(len(sigs), 4)

    def test_the_model_id_reaches_agy_as_the_model_flag(self):
        for model in self.IDS:
            with self.subTest(model):
                rig = Rig(self, "ok")
                res, ev = rig.run(model=model)
                self.assertEqual(res.end, "completed")
                (row,) = rig.rows("p")
                self.assertEqual(row["model"], model)
                self.assertEqual(next(e for e in ev if e["type"] == "session")["model"], model)


class SelectionTest(unittest.TestCase):
    """gemini.agy 는 매니페스트상 고를 수 있다. 선택은 전송 고지 확인 뒤 저장되고 활성 경로로 실행된다."""

    def test_route_is_selectable_by_manifest(self):
        r = routes.get(ROUTE)
        self.assertTrue(routes.selectable(r))
        self.assertEqual(routes.badges(r, False), [])
        self.assertFalse(r.hard_isolation)
        self.assertEqual((r.auth, r.provider, r.notice, r.cache_id), ("cli_web", "google", "transfer", "gemini_agy"))

    def test_select_is_saved_and_the_active_selection_passes(self):
        tmp = tempfile.mkdtemp(dir=TMP_ROOT)
        self.addCleanup(shutil.rmtree, tmp, True)
        st = acked_store(tmp)
        rig = Rig(self, "ok")
        rt = rig.runtime(st)
        self.assertEqual(rt.select(ROUTE, None, st.snapshot()["rev"])["selection"]["route"], ROUTE)
        snap = rt.snapshot()
        self.assertEqual((snap.route.id, snap.gate.passed), (ROUTE, True))
        self.assertTrue(rt.resolve(ROUTE).gate.passed)
        self.assertEqual(rig.rows(), [])                            # 선택과 스냅샷은 실행하지 않는다


class BoundaryAndAnchorTest(unittest.TestCase):
    def test_agy_cli_imports_no_harness_or_connect_module(self):
        import test_executor_boundary as tb
        harness = tb.harness_modules()
        names = tb.imported_names(tb.EXEC / "agy_cli.py")
        self.assertEqual([(n, ln) for n, ln in names if tb.outside_executors(n, harness)], [])
        src = (tb.EXEC / "agy_cli.py").read_text(encoding="utf-8")
        self.assertNotIn("__import__", src)
        self.assertNotIn("import_module", src)
        code = ("import sys; sys.path.insert(0, %r); import wask.executors.agy_cli; h = %r; print(sorted(m for m in sys.modules if m in h))"
                % (str(HERE), sorted(harness)))
        out = subprocess.run([sys.executable, "-B", "-X", "utf8", "-c", code], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout.strip(), "[]")

    def test_anchors_unchanged(self):
        self.assertEqual(hashlib.sha256(cr.SYSTEM_PROMPT.encode("utf-8")).hexdigest()[:12], "62daab772287")
        self.assertEqual(sv.CACHE_SCHEMA, 3)
        parts = sv.service_name_sources((HERE / "wask" / "service.py").read_text(encoding="utf-8"))
        h = hashlib.sha256()
        for n in sorted(parts):
            h.update(n.encode() + b"\0" + (parts[n] or "-").encode() + b"\0")
        self.assertEqual(h.hexdigest()[:16], "39dd3875000d451e")
        self.assertEqual(sv.compute_cache_epoch(HERE.parent.parent, db_path=None, src_dir=HERE,
                                                wiki_dir=Path(tempfile.mkdtemp(dir=TMP_ROOT))), "ad5a778760cc")

    def test_files_are_route_signature_material_not_epoch(self):
        self.assertIn("wask/executors/agy_cli.py", routes.ROUTE_SIG_FILES[ROUTE])
        for f in ("wask/executors/agy_cli.py", "wask/connect/agy_auth.py"):
            self.assertNotIn(f, sv.EPOCH_FILES)
            self.assertIn(f, sv.EPOCH_EXCLUDED)

    def test_changing_the_adapter_changes_only_its_own_cache_id(self):
        rig = Rig(self, "ok")
        rt = rig.runtime()
        a = rt.cache_id(routes.get(ROUTE))
        self.assertRegex(a, r"^gemini_agy\.[0-9a-f]{8}$")
        self.assertEqual(rt.cache_id(routes.get("claude.cli")), "claude_cli")
        fresh = rig.runtime()
        with tempfile.TemporaryDirectory(dir=TMP_ROOT) as d:
            for name in routes.ROUTE_SIG_FILES[ROUTE]:
                p = Path(d) / name
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes((HERE / name).read_bytes())
            same = ConnectRuntime(None, None, cache_route=sv.cache_route, environ={}, src_dir=Path(d), auth_context=rig.ctx)
            self.assertEqual(same.cache_id(routes.get(ROUTE)), a)
            (Path(d) / "wask/executors/agy_cli.py").write_bytes((HERE / "wask/executors/agy_cli.py").read_bytes() + b"\n# x\n")
            changed = ConnectRuntime(None, None, cache_route=sv.cache_route, environ={}, src_dir=Path(d), auth_context=rig.ctx)
            self.assertNotEqual(changed.cache_id(routes.get(ROUTE)), a)
        self.assertEqual(fresh.cache_id(routes.get(ROUTE)), a)


if __name__ == "__main__":
    unittest.main()
