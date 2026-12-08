"""CodexCliExecutor(docs/36e B5): 인자 조립, JSONL → 정규 이벤트, 오류 분류, 격리 위반 폐기, 취소, 환경. 가짜 Codex(testdata/fake_cli/fake_codex.py)로만 돈다.

python -X utf8 -m unittest test_codex_executor   (tools/wowf_ask 폴더에서. 실제 codex 를 부르지 않는다)
"""
import test_support_guard as testguard

testguard.install()       # 실제 벤더 CLI 실행 시도를 막는다(단독 실행에서도)
import dataclasses
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import tomllib
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import wask.claude_runner as cr  # noqa: E402
import wask.prompts as prompts  # noqa: E402
from wask.connect import child_env, codex_auth, errors, jobobj  # noqa: E402
from wask.connect.status import AuthContext, BaseAuth  # noqa: E402
from wask.executors import codex_cli as cx  # noqa: E402
from wask.executors.base import CancelToken, McpServer, RunRequest  # noqa: E402
from wask.executors.codex_cli import CodexCliExecutor  # noqa: E402

FAKE = HERE / "testdata" / "fake_cli" / "fake_codex.py"
TMP_ROOT = os.environ.get("WASK_TEST_TMP") or None
SENTINEL = "sk-test-SENTINEL-not-a-real-key"
LEAKS = ("someone@", "example.com", "SECRETNAME", "secret.txt", "SECRET-CONTENT", "secret query")
SCHEMA = {"type": "object", "properties": {"lines": {"type": "array", "items": {"type": "string"}}, "conf": {"type": "string", "enum": ["high", "mid", "low"]},
                                           "src": {"type": "string"}}, "required": ["lines", "conf"]}
SYSTEM = "시스템 프롬프트 \"따옴표\" \\ 역슬래시\r\n둘째 줄\t탭 ✓ 😀"
PROMPT = "[캐릭터] 인간\n[질문] 어디서 구하나요?\n둘째 줄"
TOOLS = ("mcp__wowlocal__local_place", "mcp__wowlocal__local_npc", "mcp__wowwiki__wiki_get")
SERVERS = (McpServer("wowlocal", "python", ("-X", "utf8", "-m", "wask.local_mcp", "--db", "D:/데이터 폴더/local.sqlite"), env=(("WOWF_X", "한글 값"),)),
           McpServer("wowwiki", "python", ("-m", "wask.wiki_mcp")),
           McpServer("wowgame", "python", ("g.py",)))      # 허용 도구가 없는 서버: 붙이지 않는다


def fake_argv(scenario, *extra):
    return [sys.executable, str(FAKE), "--scenario", scenario, *extra]


class Rig:
    """가짜 Codex 한 번의 실행에 필요한 것을 묶는다: 임시 폴더, 인증 공급자(가짜 locator), 실행기, 이벤트 목록."""

    def __init__(self, test, scenario, *, env=None, custom=None, record=True, blocked=None, tools=TOOLS, servers=SERVERS, schema=SCHEMA, model=None,
                 system=SYSTEM, prompt=PROMPT, extra=(), reap_grace=None):
        self.tmpdir = tempfile.TemporaryDirectory(dir=TMP_ROOT, ignore_cleanup_errors=True)
        test.addCleanup(self.tmpdir.cleanup)
        root = Path(self.tmpdir.name)
        self.root = root
        self.work = root / "작업 폴더"
        self.work.mkdir()
        self.tmp_root = root / "임시 폴더"
        self.tmp_root.mkdir()
        self.record = root / "record.json" if record else None
        self.pidfile = root / "pids.json"
        env = dict(os.environ if env is None else env)
        more = [*(["--record", str(self.record)] if record else []), "--pidfile", str(self.pidfile), *extra]
        loc = codex_auth.CodexLocator(environ=env, custom=custom if custom is not None else fake_argv(scenario, *more))
        self.spawner = codex_auth.CodexSpawner(loc, environ=env)
        self.auth = codex_auth.CodexAuth(AuthContext(environ=env), locator=loc, spawner=self.spawner)
        self.holder, self.violations, self.events = [], [], []
        self.executor = CodexCliExecutor(popen=self.spawner.popen, take_refusal=self.spawner.take_refusal, proc_holder=self.holder,
                                         blocked=blocked, on_violation=self.violations.append, tmp_root=str(self.tmp_root), reap_grace=reap_grace)
        self.req = RunRequest(system=system, prompt=prompt, tools=tuple(tools), mcp_servers=tuple(servers), schema=schema, model=model, tier="deep",
                              workdir=self.work)
        self.cancel = CancelToken()

    def run(self):
        self.result = self.executor.run(self.req, self.events.append, self.cancel)
        return self.result

    def recorded(self):
        return json.loads(self.record.read_text(encoding="utf-8"))

    def types(self):
        return [e["type"] for e in self.events]

    def finals(self):
        return [e for e in self.events if e["type"] == "final"]

    def everything(self) -> str:
        return json.dumps(self.events, ensure_ascii=False) + repr(self.result) + repr(self.violations)


class TomlTest(unittest.TestCase):
    def test_round_trip_through_a_real_toml_parser(self):
        samples = ["", "plain", 'quo"te', "back\\slash", "C:\\Users\\x\\y z\\f.md", "줄\n바꿈\r\n탭\t", "한글 😀 emoji", "ctl\x00\x01\x1f\x7f", "\u2028\u2029", "{}[]=#,'",
                   'a"""b', "'''", "\\u0041", "mixed \"\\\"\\ ✓"]
        for s in samples:
            got = tomllib.loads("k=" + cx.toml_str(s))["k"]
            self.assertEqual(got, s, repr(s))

    def test_lone_surrogates_are_replaced(self):
        self.assertEqual(tomllib.loads("k=" + cx.toml_str("a\ud800b"))["k"], "a\ufffdb")

    def test_values_and_keys(self):
        v = {"command": "python", "args": ["-m", "x y"], "env": {"A_B": "1", "weird key": "2"}, "n": 18, "f": 1.5, "b": True, "e": []}
        got = tomllib.loads("t=" + cx.toml_value(v))["t"]
        self.assertEqual(got, v)
        self.assertEqual(cx.toml_key("ok-key_1"), "ok-key_1")
        self.assertEqual(cx.toml_key("a.b"), '"a.b"')


class ArgvTest(unittest.TestCase):
    def run_ok(self, **kw):
        rig = Rig(self, "exec_ok", **kw)
        rig.run()
        return rig, rig.recorded()

    def overrides(self, argv):
        out = {}
        for i, a in enumerate(argv[:-1]):
            if a == "-c":
                d = tomllib.loads(argv[i + 1])           # 모든 -c 값은 TOML 로 읽혀야 한다
                _merge(out, d)
        return out

    def test_fixed_flags_and_stdin_marker(self):
        rig, rec = self.run_ok()
        argv = rec["argv"]
        self.assertEqual(argv[:9], ["exec", "--json", "--ephemeral", "--skip-git-repo-check", "--ignore-user-config", "--ignore-rules", "-s", "read-only", "-C"])
        self.assertTrue(os.path.samefile(argv[9], rig.work))
        self.assertEqual(argv[-1], "-")
        self.assertIn("--output-schema", argv)
        self.assertNotIn("-m", argv)                   # 모델이 없으면 CLI 기본

    def test_model_flag_only_when_given(self):
        rig, rec = self.run_ok(model="gpt-test")
        self.assertEqual(rec["argv"][rec["argv"].index("-m") + 1], "gpt-test")

    def test_prompt_and_system_are_not_in_argv(self):
        rig, rec = self.run_ok()
        text = json.dumps(rec["argv"], ensure_ascii=False)
        self.assertNotIn("어디서 구하나요", text)
        self.assertNotIn("시스템 프롬프트", text)

    def test_overrides_are_valid_toml_with_the_policy_values(self):
        rig, rec = self.run_ok()
        o = self.overrides(rec["argv"])
        self.assertEqual(o["web_search"], "disabled")
        self.assertEqual(o["features"]["shell_tool"], False)
        self.assertEqual(o["approval_policy"], "never")
        self.assertTrue(o["model_instructions_file"].endswith("instructions.md"))

    def test_mcp_servers_have_allowlists_timeouts_and_env(self):
        rig, rec = self.run_ok()
        servers = self.overrides(rec["argv"])["mcp_servers"]
        self.assertEqual(set(servers), {"wowlocal", "wowwiki"})             # 허용 도구가 없는 wowgame 은 붙이지 않는다
        w = servers["wowlocal"]
        self.assertEqual(w["command"], "python")
        self.assertEqual(w["args"], ["-X", "utf8", "-m", "wask.local_mcp", "--db", "D:/데이터 폴더/local.sqlite"])
        self.assertEqual(w["env"], {"WOWF_X": "한글 값"})
        self.assertEqual(w["enabled_tools"], ["local_place", "local_npc"])
        self.assertEqual(servers["wowwiki"]["enabled_tools"], ["wiki_get"])
        for s in servers.values():
            self.assertEqual(s["tool_timeout_sec"], 18)
            self.assertEqual(s["startup_timeout_sec"], cx.MCP_STARTUP_S)
        self.assertNotIn("env", servers["wowwiki"])

    def test_http_server_and_custom_tool_timeout(self):
        servers = (McpServer("wowdb", url="https://example.invalid/mcp"),)
        rig = Rig(self, "exec_ok", tools=("mcp__wowdb__query",), servers=servers)
        rig.req = dataclasses.replace(rig.req, tool_timeout_s=7.5)
        rig.run()
        t = self.overrides(rig.recorded()["argv"])["mcp_servers"]["wowdb"]
        self.assertEqual((t["url"], t["enabled_tools"], t["tool_timeout_sec"]), ("https://example.invalid/mcp", ["query"], 7.5))
        self.assertNotIn("command", t)

    def test_no_mcp_tools_means_no_mcp_override(self):
        rig = Rig(self, "exec_no_schema_text", tools=(), servers=SERVERS)
        rig.run()
        self.assertNotIn("mcp_servers", self.overrides(rig.recorded()["argv"]))

    def test_unsafe_server_name_is_refused_before_any_process(self):
        servers = (McpServer("bad name=x", "python", ()),)
        rig = Rig(self, "exec_ok", tools=("mcp__bad name=x__t",), servers=servers)
        res = rig.run()
        self.assertEqual((res.end, res.error.message), ("error", "unsupported_capability"))
        self.assertEqual(rig.holder, [])
        self.assertFalse(rig.record.exists())

    def test_prompt_arrives_on_stdin_byte_exact(self):
        rig, rec = self.run_ok()
        self.assertEqual(rec["stdin"], PROMPT)
        self.assertFalse(rec["stdin_hex_has_cr"])           # 텍스트 모드의 \n → \r\n 변환이 없다

    def test_instructions_file_is_the_system_prompt_byte_for_byte(self):
        rig, rec = self.run_ok()
        self.assertEqual(rec["instructions"], SYSTEM)       # \r\n 과 따옴표, 이모지까지 그대로
        self.assertTrue(rec["instructions_exists_at_run"])

    def test_real_harness_system_prompt_is_unchanged(self):
        req = cr.build_request("hi", tier="deep", wowdb=False)
        rig = Rig(self, "exec_no_schema_text", tools=(), servers=(), system=req.system)
        rig.run()
        self.assertEqual(rig.recorded()["instructions"], req.system)

    def test_schema_file_is_the_strict_conversion_of_the_request_schema(self):
        rig, rec = self.run_ok()
        self.assertEqual(rec["schema"], json.dumps(cx.to_strict(SCHEMA), ensure_ascii=False))
        self.assertNotEqual(json.loads(rec["schema"]), SCHEMA)
        for name in ("SCHEMA", "FAST_SCHEMA", "SALVAGE_SCHEMA", "VERIFY_SCHEMA"):
            orig = getattr(prompts, name)
            rig = Rig(self, "exec_ok", schema=orig)
            rig.run()
            self.assertEqual(json.loads(rig.recorded()["schema"]), cx.to_strict(orig), name)
            self.assertEqual(rig.finals()[0]["subtype"] in ("success", "bad_output"), True, name)   # 가짜 Codex 의 엄격 검사를 통과했다(turn.failed 아님)

    def test_no_schema_no_flag_and_no_instructions_no_override(self):
        rig = Rig(self, "exec_no_schema_text", schema=None, system="", tools=(), servers=())
        rig.run()
        rec = rig.recorded()
        self.assertNotIn("--output-schema", rec["argv"])
        self.assertNotIn("model_instructions_file", self.overrides(rec["argv"]))
        self.assertIsNone(rec["schema"])

    def test_runs_in_the_given_empty_workdir_and_temp_files_are_removed(self):
        rig, rec = self.run_ok()
        self.assertTrue(os.path.samefile(rec["cwd"], rig.work))
        self.assertEqual(rec["cwd_listing"], [])                      # 임시 파일은 작업 폴더 밖
        self.assertEqual(os.listdir(rig.tmp_root), [])                # 끝나면 지운다
        self.assertEqual(os.listdir(rig.work), [])

    def test_temp_files_are_removed_on_error_paths_too(self):
        for scenario in ("codex_shell", "exec_rate_limit", "exec_no_terminal"):
            rig = Rig(self, scenario)
            rig.run()
            self.assertEqual(os.listdir(rig.tmp_root), [], scenario)

    def test_realistic_command_line_is_far_below_the_windows_limit(self):
        servers = tuple(McpServer(n, "python", ("-X", "utf8", "-m", f"wask.{n}", "--db", "C:/Users/someone/AppData/Local/wowf_ask/data/local.sqlite",
                                                "--faction", "Alliance")) for n in ("wowlocal", "wowwiki", "wowfstate", "wowgame", "wowdb"))
        tools = tuple(f"mcp__{s.name}__tool_{i:02d}_with_a_longish_name" for s in servers for i in range(30))
        req = RunRequest(system="s", prompt="p", tools=tools, mcp_servers=servers, schema=prompts.SCHEMA, model="m", workdir=Path("C:/x"))
        argv = cx.build_argv(req, workdir="C:/x", instructions_path="C:/t/instructions.md", schema_path="C:/t/schema.json")
        self.assertLess(len(subprocess.list2cmdline(argv)), int(32767 * 0.5))
        real = cr.build_request("hi", tier="deep", local_mcp={"command": "python", "args": ["-m", "wask.local_mcp"]},
                                wiki_mcp={"command": "python", "args": ["-m", "wask.wiki_mcp"]}, state_mcp={"command": "python", "args": ["s.py"]},
                                game_mcp={"command": "python", "args": ["g.py"]})
        req2, _ = cr.apply_caps(real, cx.CodexCliExecutor.caps, None)
        argv2 = cx.build_argv(req2, workdir="C:/x", instructions_path="C:/t/instructions.md", schema_path="C:/t/schema.json")
        self.assertLess(len(subprocess.list2cmdline(argv2)), 8000)


class QuietAndShapeTest(unittest.TestCase):
    """부가 developer 블록·사용자 계층 끄기(QUIET_KEYS)와 깊은 답의 형태 꼬리 문장(shape_note). docs/36e 4.3."""
    # codex 0.172 에서 확인한 키(렌더 차이: apps·plugins·skills·collaboration_mode·agents, `codex features list`: multi_agent·hooks·memories).
    # codex 는 모르는 키를 조용히 무시하므로 철자가 바뀌면 효과만 사라진다: 이 표가 유일한 잠금이다.
    QUIET = ("features.apps", "features.plugins", "skills.include_instructions", "include_collaboration_mode_instructions",
             "agents.enabled", "features.multi_agent", "features.hooks", "features.memories")
    ARGV_GOLDEN = ["codex", "exec", "--json", "--ephemeral", "--skip-git-repo-check", "--ignore-user-config", "--ignore-rules",
                   "-s", "read-only", "-C", "C:/w", "--output-schema", "C:/t/s.json", "-c", 'model_instructions_file="C:/t/i.md"',
                   "-c", 'web_search="disabled"', "-c", "features.shell_tool=false", "-c", 'approval_policy="never"',
                   "-c", "features.apps=false", "-c", "features.plugins=false", "-c", "skills.include_instructions=false",
                   "-c", "include_collaboration_mode_instructions=false", "-c", "agents.enabled=false", "-c", "features.multi_agent=false",
                   "-c", "features.hooks=false", "-c", "features.memories=false",
                   "-c", 'mcp_servers.wowwiki={command="python", args=["-m", "wask.wiki_mcp"], enabled_tools=["wiki_get"], startup_timeout_sec=20, '
                         'tool_timeout_sec=18, default_tools_approval_mode="approve"}', "-"]
    SHAPE = ("\n\n[답 형태] 위 지침의 lines 와 report 규칙을 끝까지 지킨다. lines 는 첫 줄에 질문의 핵심 답을 쓰고, 이어서 조회 결과로 확인된 항목을 "
             "빠뜨리지 말고 한 줄에 하나씩 적는다. report 는 비워 두지 말고 headline 과 sections 를 채우며, 불확실하거나 확인하지 못한 부분이 있으면 caveats 에 적는다.")

    def req(self, schema=None, tools=("mcp__wowwiki__wiki_get",)):
        return RunRequest(system="s", prompt="p", tools=tools, mcp_servers=SERVERS, schema=schema, tier="deep")

    def test_argv_golden_order_and_values(self):
        argv = cx.build_argv(self.req(SCHEMA), workdir="C:/w", instructions_path="C:/t/i.md", schema_path="C:/t/s.json")
        self.assertEqual(argv, self.ARGV_GOLDEN)

    def test_quiet_keys_are_the_checked_names_and_every_value_is_toml_false(self):
        self.assertEqual(cx.QUIET_KEYS, self.QUIET)
        argv = cx.build_argv(self.req(), workdir="C:/w")
        o = {}
        for i, a in enumerate(argv[:-1]):
            if a == "-c":
                _merge(o, tomllib.loads(argv[i + 1]))
        for key in self.QUIET:          # 값 타입이 틀리면 codex 가 실행 전체를 거부한다(관찰): 진짜 불리언 false 여야 한다
            node = o
            for part in key.split("."):
                node = node[part]
            self.assertIs(node, False, key)
        self.assertIs(o["features"]["shell_tool"], False)

    def test_quiet_keys_come_after_the_policy_and_before_mcp_servers_on_every_request(self):
        for tools in ((), ("WebSearch",), TOOLS):
            argv = cx.build_argv(self.req(SCHEMA, tools), workdir="C:/w")
            cs = [argv[i + 1] for i, a in enumerate(argv[:-1]) if a == "-c"]
            pol = cs.index('approval_policy="never"')
            self.assertEqual(cs[pol + 1:pol + 1 + len(self.QUIET)], [f"{k}=false" for k in self.QUIET], tools)
            self.assertFalse(any(c.startswith("mcp_servers.") for c in cs[:pol]), tools)

    def test_shape_note_text_is_category_neutral(self):
        self.assertEqual(cx.SHAPE_NOTE, self.SHAPE)
        for word in ("NPC", "좌표", "진영", "퀘스트", "아이템", "기술", "경매", "{g:", "{m:"):     # 범주 채점 항목을 말하지 않는다
            self.assertNotIn(word, cx.SHAPE_NOTE, word)

    def test_shape_note_only_for_schemas_with_lines_and_report(self):
        self.assertEqual(cx.shape_note(self.req(prompts.SCHEMA)), self.SHAPE)
        for name in ("FAST_SCHEMA", "SALVAGE_SCHEMA", "VERIFY_SCHEMA"):
            self.assertEqual(cx.shape_note(self.req(getattr(prompts, name))), "", name)
        for schema in (None, SCHEMA, {"type": "object", "properties": {"report": {}}}, {"type": "object"}, "x"):
            self.assertEqual(cx.shape_note(self.req(schema)), "", repr(schema))

    def test_real_harness_requests_deep_gets_the_note_fast_does_not(self):
        deep, _ = cr.apply_caps(cr.build_request("hi", tier="deep", wowdb=False), CodexCliExecutor.caps, None)
        fast, _ = cr.apply_caps(cr.build_request("hi", tier="fast"), CodexCliExecutor.caps, None)
        self.assertEqual(cx.shape_note(deep), self.SHAPE)
        self.assertEqual(cx.shape_note(fast), "")

    def test_instructions_file_keeps_the_system_bytes_and_ends_with_the_note(self):
        rig = Rig(self, "exec_ok", schema=prompts.SCHEMA)
        rig.run()
        self.assertEqual(rig.recorded()["instructions"], SYSTEM + self.SHAPE)       # 본문 바이트 그대로, 꼬리 문장은 맨 끝

    def test_note_follows_the_web_note_so_it_is_last(self):
        web = McpServer("wowweb", "python", ("-m", "wask.wowweb_mcp"))
        rig = Rig(self, "exec_ok", schema=prompts.SCHEMA, tools=TOOLS + ("WebSearch", "WebFetch"))
        rig.executor.web_mcp = web
        rig.run()
        got = rig.recorded()["instructions"]
        note = cx.web_note(rig.req, web)
        self.assertTrue(note)
        self.assertEqual(got, SYSTEM + note + self.SHAPE)

    def test_real_deep_harness_instructions_are_system_then_note(self):
        req = cr.build_request("hi", tier="deep", wowdb=False)
        rig = Rig(self, "exec_ok", tools=(), servers=(), system=req.system, schema=req.schema)
        rig.run()
        got = rig.recorded()["instructions"]
        self.assertTrue(got.startswith(req.system))
        self.assertEqual(got, req.system + self.SHAPE)


def _merge(dst, src):
    for k, v in src.items():
        if isinstance(v, dict) and isinstance(dst.get(k), dict):
            _merge(dst[k], v)
        else:
            dst[k] = v


class EventTest(unittest.TestCase):
    def test_ok_flow_maps_to_canonical_events(self):
        rig = Rig(self, "exec_ok")
        res = rig.run()
        self.assertEqual((res.end, res.error), ("completed", None))
        self.assertEqual(rig.types(), ["mark", "mark", "session", "heartbeat", "tool_start", "tool_end", "thinking", "heartbeat", "final"])
        self.assertEqual([e["name"] for e in rig.events if e["type"] == "mark"], ["spawn", "first_output"])
        ts = next(e for e in rig.events if e["type"] == "tool_start")
        self.assertEqual((ts["id"], ts["name"], ts["input"], ts["batch"], ts["answer"]),
                         ("item_1", "mcp__wowlocal__local_place", {"name": "x"}, 1, False))
        te = next(e for e in rig.events if e["type"] == "tool_end")
        self.assertEqual((te["id"], te["name"], te["ok"], te["body"], te["body_kind"], te["answer"]),
                         ("item_1", "mcp__wowlocal__local_place", True, '{"found":true}', "full", False))
        fin = rig.finals()
        self.assertEqual(len(fin), 1)
        f = fin[0]
        self.assertEqual((f["is_error"], f["subtype"], f["data"], f["text"], f["cost_usd"], f["turns"]),
                         (False, "success", {"lines": ["fake answer"], "conf": "high"}, None, None, 2))
        self.assertIsInstance(f["ms"], int)

    def test_session_event_has_requested_model_and_tool_count(self):
        rig = Rig(self, "exec_ok", model="gpt-test")
        rig.run()
        s = next(e for e in rig.events if e["type"] == "session")
        self.assertEqual((s["model"], s["n_tools"]), ("gpt-test", len(TOOLS)))

    def test_extras_carry_timing_and_estimate_with_token_usage_only(self):
        rig = Rig(self, "exec_ok")
        res = rig.run()
        t, est = res.extras["timing"], res.extras["estimate"]
        for k in ("init_ms", "result_ms", "first_out_ms", "msg_start_ms", "msgs", "mcp", "mcp_failed", "boot_stalled", "usage", "exit"):
            self.assertIn(k, t)
        self.assertEqual(t["usage"], {"input_tokens": 1000, "output_tokens": 50, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 400,
                                      "reasoning_tokens": 10})
        self.assertEqual((est["cost_usd"], est["turns"], est["usage"]), (None, 2, t["usage"]))
        self.assertEqual(res.extras["exit_code"], 0)
        self.assertFalse(t["boot_stalled"])
        self.assertIsNotNone(t["init_ms"])

    def test_batches_split_after_a_model_message(self):
        rig = Rig(self, "exec_two_batches", tools=(*TOOLS, "mcp__wowlocal__a"))
        rig.run()
        starts = [(e["id"], e["batch"]) for e in rig.events if e["type"] == "tool_start"]
        self.assertEqual(starts, [("a", 1), ("b", 1), ("c", 2)])
        ends = {e["id"]: e for e in rig.events if e["type"] == "tool_end"}
        self.assertTrue(ends["a"]["ok"])
        self.assertFalse(ends["c"]["ok"])
        self.assertEqual(ends["c"]["body"], "tool failed")
        self.assertEqual(rig.finals()[0]["turns"], 3)

    def test_agent_message_text_is_never_a_text_event(self):
        rig = Rig(self, "exec_two_batches")
        rig.run()
        self.assertNotIn("text", rig.types())
        self.assertNotIn("thinking aloud", json.dumps(rig.events))

    def test_no_schema_returns_text(self):
        rig = Rig(self, "exec_no_schema_text", schema=None)
        res = rig.run()
        f = rig.finals()[0]
        self.assertEqual((res.end, f["is_error"], f["data"], f["text"]), ("completed", False, None, "plain text answer"))

    def test_unparsable_structured_answer_is_bad_output(self):
        rig = Rig(self, "exec_bad_output")
        res = rig.run()
        f = rig.finals()[0]
        self.assertEqual((res.end, f["is_error"], f["subtype"]), ("completed", True, "bad_output"))

    def test_turn_failed_is_classified_without_keeping_the_text(self):
        for scenario, want in (("exec_rate_limit", "rate_limited"), ("exec_auth_failed", "auth_required"),
                               ("exec_network_failed", "transient_network"), ("exec_other_failed", "turn_failed")):
            rig = Rig(self, scenario)
            res = rig.run()
            f = rig.finals()[0]
            self.assertEqual((res.end, f["is_error"], f["subtype"], f["data"]), ("completed", True, want, None), scenario)
            self.assertNotIn("usage limit", json.dumps(rig.events))
            self.assertNotIn("Reconnecting", json.dumps(rig.events))

    def test_malformed_and_unknown_lines_only_count_as_output(self):
        for scenario in ("exec_malformed_line", "exec_unknown_events"):
            rig = Rig(self, scenario)
            res = rig.run()
            self.assertEqual(res.end, "completed", scenario)
            self.assertEqual(rig.finals()[0]["data"], {"lines": ["fake answer"], "conf": "high"}, scenario)
            self.assertIn("heartbeat", rig.types())

    def test_no_terminal_event_is_no_result_with_exit_code_and_no_stderr_text(self):
        rig = Rig(self, "exec_no_terminal")
        res = rig.run()
        self.assertEqual((res.end, res.error.kind, res.error.message), ("error", "no_result", "no result (exit 1)"))
        self.assertEqual(rig.finals(), [])
        for leak in LEAKS + ("boom",):
            self.assertNotIn(leak, rig.everything())
        self.assertGreater(res.extras["timing"]["stderr_len"], 0)
        self.assertIn("timing", res.extras)
        self.assertIn("estimate", res.extras)

    def test_logged_out_stderr_becomes_the_classification(self):
        rig = Rig(self, "exec_no_terminal_logged_out")
        res = rig.run()
        self.assertEqual((res.end, res.error.message), ("error", "auth_required"))
        self.assertNotIn("codex login", rig.everything())

    def test_huge_stderr_does_not_block_the_child(self):
        rig = Rig(self, "stderr_flood")
        t = time.time()
        res = rig.run()
        self.assertEqual(res.end, "completed")
        self.assertLess(time.time() - t, 30)
        self.assertGreaterEqual(res.extras["timing"]["stderr_len"], 3_000_000)

    def test_capabilities(self):
        c = CodexCliExecutor.caps
        self.assertEqual((c.owns_tool_loop, c.structured, c.partial, c.web, c.hard_isolation, c.cost), (True, "schema", False, "client", False, "tokens"))
        self.assertEqual(CodexCliExecutor.route_id, "codex_cli")


class IsolationViolationTest(unittest.TestCase):
    CASES = ("codex_shell", "codex_shell_then_complete", "file_change", "web_search", "collab_call", "tool_outside_allowlist", "tool_not_in_req_tools",
             "unknown_item", "item_failed_command")

    def test_every_forbidden_event_discards_the_result_and_kills_the_process(self):
        for scenario in self.CASES:
            rig = Rig(self, scenario, reap_grace=60)       # 스스로 끝나기를 오래 기다리는 설정에서도 위반은 바로 끝낸다(프로세스를 먼저 끝내야 한다)
            t = time.time()
            with mock.patch.object(cx, "KILL_WAIT_S", 60.0):   # 끝내는 호출을 빼먹으면 이 대기 시간만큼 걸려 아래 상한을 넘는다
                res = rig.run()
            self.assertLess(time.time() - t, 20, scenario)
            self.assertEqual((res.end, res.error.kind, res.error.message), ("error", "no_result", "isolation_violation"), scenario)
            self.assertEqual(rig.finals(), [], scenario)                         # final 은 한 번도 나가지 않는다
            self.assertNotIn("final", rig.types(), scenario)
            self.assertIsNotNone(rig.holder[0].poll(), scenario)                  # 프로세스가 끝났다(hang 시나리오도)
            self.assertEqual(rig.violations, ["isolation_violation"], scenario)
            self.assertIn("timing", res.extras)
            self.assertIn("estimate", res.extras)
            self.assertTrue(res.extras["timing"]["exit"]["killed"], scenario)

    def test_nothing_from_the_forbidden_event_is_kept_anywhere(self):
        for scenario in self.CASES:
            rig = Rig(self, scenario)
            rig.run()
            text = rig.everything()
            for leak in LEAKS:
                self.assertNotIn(leak, text, (scenario, leak))
            self.assertNotIn("fake answer", text, scenario)                      # 뒤따르는 답도 읽지 않는다

    def test_allowed_events_before_the_violation_were_already_emitted(self):
        rig = Rig(self, "codex_shell")
        rig.run()
        self.assertIn("tool_start", rig.types())
        self.assertIn("tool_end", rig.types())

    def test_late_turn_completed_after_a_violation_is_never_read(self):
        rig = Rig(self, "codex_shell_then_complete")
        res = rig.run()
        self.assertEqual(res.error.message, "isolation_violation")
        self.assertIsNone(res.extras["timing"]["usage"] if "usage" in res.extras["timing"] else None)

    def test_blocked_executor_refuses_before_spawning(self):
        rig = Rig(self, "exec_ok", blocked=lambda: "isolation_violation")
        res = rig.run()
        self.assertEqual((res.end, res.error.message), ("error", "isolation_violation"))
        self.assertEqual(rig.holder, [])
        self.assertFalse(rig.record.exists())
        self.assertEqual(rig.events, [])
        self.assertEqual(os.listdir(rig.tmp_root), [])

    def test_not_blocked_when_the_callback_says_none(self):
        rig = Rig(self, "exec_ok", blocked=lambda: None)
        self.assertEqual(rig.run().end, "completed")


class ParserTest(unittest.TestCase):
    """EventParser 단독: 위반 줄은 이벤트를 하나도 내지 않고 내용 필드를 읽지 않는다."""

    def feed(self, ev, allowed=("mcp__wowlocal__local_place",)):
        p = cx.EventParser(allowed)
        return p, p.feed(ev)

    def test_forbidden_items_yield_no_events_and_no_content(self):
        secret = "SECRETNAME someone@example.com"
        items = [{"type": "command_execution", "command": secret, "aggregated_output": secret},
                 {"type": "file_change", "changes": [{"path": secret}]},
                 {"type": "web_search", "query": secret},
                 {"type": "collab_tool_call", "prompt": secret}]
        for item in items:
            for phase in ("item.started", "item.updated", "item.completed"):
                p, out = self.feed({"type": phase, "item": item})
                self.assertEqual((out, p.violation), ([], item["type"]), (phase, item["type"]))
                self.assertNotIn("SECRETNAME", repr(vars(p)))

    def test_mcp_call_outside_the_allowlist_is_a_violation(self):
        item = {"id": "a", "type": "mcp_tool_call", "server": "wowlocal", "tool": "other", "arguments": {"q": "SECRETNAME"}}
        p, out = self.feed({"type": "item.started", "item": item})
        self.assertEqual((out, p.violation), ([], "tool_outside_allowlist"))
        self.assertNotIn("SECRETNAME", repr(vars(p)))
        for bad in ({"type": "mcp_tool_call"}, {"type": "mcp_tool_call", "server": 1, "tool": 2}):
            p, out = self.feed({"type": "item.started", "item": bad})
            self.assertEqual((out, p.violation), ([], "tool_outside_allowlist"))
        for odd in ("x", None, {"type": "future"}):                    # 허용 밖(모르는) 항목 형식은 모두 위반이다
            p, out = self.feed({"type": "item.started", "item": odd})
            self.assertEqual((out, p.violation is not None), ([], True), odd)

    UNKNOWN_KINDS = ("Command_Execution", "COMMAND_EXECUTION", " file_change ", "local_shell_call", "function_call", "custom_tool_call", "patch_apply",
                     "web_fetch", "exec_command", "web_search", "collab_tool_call", "future_tool", "", 5, None, ["agent_message"])
    PHASES = ("item.started", "item.updated", "item.completed", "item.failed", "item.cancelled", "Item.Failed", " ITEM.CANCELLED ", "item.whatever")

    def test_any_item_type_outside_the_allowlist_is_a_violation_in_every_phase(self):
        for kind in self.UNKNOWN_KINDS:
            for phase in self.PHASES:
                p, out = self.feed({"type": phase, "item": {"id": "z", "type": kind, "command": "SECRETNAME"}})
                self.assertEqual((out, p.violation is not None), ([], True), (kind, phase))
                self.assertNotIn("SECRETNAME", repr(vars(p)))
        p, out = self.feed({"type": "item.failed", "item": "command_execution"})
        self.assertEqual((out, p.violation), ([], "unknown_item"))
        p, out = self.feed({"type": "item.failed"})
        self.assertEqual((out, p.violation), ([], "unknown_item"))
        p, out = self.feed({"type": "item.completed", "item": {"type": "Command_Execution"}})
        self.assertEqual(p.violation, "command_execution")                  # 이름은 정규화해 남긴다
        p, out = self.feed({"type": "item.completed", "item": {"type": "x" * 200 + chr(10)}})
        self.assertEqual(p.violation, "unknown_item")                       # 이상한 이름은 그대로 남기지 않는다

    def test_allowed_item_types_are_not_violations_in_any_phase(self):
        for kind in ("agent_message", "reasoning", "todo_list", "error", "Agent_Message", "REASONING"):
            for phase in self.PHASES[:5]:
                p, out = self.feed({"type": phase, "item": {"id": "z", "type": kind, "text": "t"}})
                self.assertIsNone(p.violation, (kind, phase))
                self.assertTrue(out, (kind, phase))                                  # 출력이 왔다는 신호는 낸다

    def test_failed_or_cancelled_allowed_tool_call_ends_the_tool_without_a_violation(self):
        base = {"id": "a", "type": "mcp_tool_call", "server": "wowlocal", "tool": "local_place", "arguments": {}, "status": "failed", "error": {"message": "x"}}
        for phase in ("item.failed", "item.cancelled"):
            p = cx.EventParser(("mcp__wowlocal__local_place",))
            out = p.feed({"type": phase, "item": base})
            self.assertIsNone(p.violation, phase)
            self.assertEqual([e["type"] for e in out], ["tool_start", "tool_end"], phase)
            self.assertFalse(out[1]["ok"], phase)

    def test_prefix_or_near_matches_of_an_allowed_tool_name_are_violations(self):
        allowed = ("mcp__wowlocal__local_place",)
        near = [("wowlocal", "local_place_evil"), ("wowlocal", "local_plac"), ("wowlocal", "local_place2"), ("wowlocal", "local_place "),
                ("wowlocal", "Local_Place"), ("wowlocal", "local_place__x"), ("wowlocal2", "local_place"), ("wowloca", "local_place"),
                ("wowlocal", ""), ("", "local_place"), ("wowlocal__local_place", "")]
        for server, tool in near:
            for phase in ("item.started", "item.completed", "item.failed"):
                p, out = self.feed({"type": phase, "item": {"id": "a", "type": "mcp_tool_call", "server": server, "tool": tool}}, allowed)
                self.assertEqual((out, p.violation), ([], "tool_outside_allowlist"), (server, tool, phase))
        p, out = self.feed({"type": "item.started", "item": {"id": "a", "type": "mcp_tool_call", "server": "wowlocal", "tool": "local_place"}}, allowed)
        self.assertIsNone(p.violation)
        self.assertEqual(out[0]["type"], "tool_start")

    def test_usage_and_failure_lines(self):
        p, out = self.feed({"type": "turn.completed", "usage": {"input_tokens": 3, "output_tokens": True, "cached_input_tokens": "x"}})
        self.assertEqual((out, p.completed, p.usage["input_tokens"], p.usage["output_tokens"], p.usage["cache_read_input_tokens"]), ([], True, 3, 0, 0))
        p, out = self.feed({"type": "turn.failed", "error": "not a dict"})
        self.assertEqual((out, p.failed), ([], "turn_failed"))
        self.assertEqual(self.feed(["list"])[1], [{"type": "heartbeat"}])


class ClassifyMessageTest(unittest.TestCase):
    def test_every_keyword_maps_to_its_class(self):
        C = cx.classify_message
        table = {
            cx.E_RATE_LIMITED: ("usage limit", "Rate limit reached", "rate_limit_exceeded", "Too Many Requests", "quota exceeded", "HTTP 429", "error 429: slow down"),
            cx.E_AUTH_REQUIRED: ("not logged in", "please log in again", "login required", "sign in first", "Unauthorized", "HTTP 401", "authentication failed",
                                 "token expired"),
            cx.E_TRANSIENT_NETWORK: ("network down", "connection reset", "timed out", "request timeout", "stream disconnected", "dns failure", "HTTP 502", "HTTP 503"),
            cx.E_ADAPTER_SCHEMA: ("Invalid schema for response_format 'codex_output_schema': 'schema.additionalProperties' is required",
                                  '{"error":{"message":"x","code":"invalid_json_schema"},"status":400}'),
            "turn_failed": ("", None, "something odd happened", "HTTP 500", 42),
        }
        for want, texts in table.items():
            for text in texts:
                self.assertEqual(C(text), want, text)

    def test_rate_limit_wins_over_auth_and_network_words(self):
        self.assertEqual(cx.classify_message("429 unauthorized connection"), cx.E_RATE_LIMITED)
        self.assertEqual(cx.classify_message("401 network"), cx.E_AUTH_REQUIRED)

    def test_schema_rejection_is_not_folded_into_other_classes(self):
        # 문구에 401·429·network 같은 단어가 섞여 있어도 어댑터 결함으로 가른다
        self.assertEqual(cx.classify_message('invalid_json_schema status 400 401 429 network login'), cx.E_ADAPTER_SCHEMA)
        self.assertNotEqual(cx.E_ADAPTER_SCHEMA, "turn_failed")

    def test_only_the_head_of_the_text_is_read(self):
        self.assertEqual(cx.classify_message("x" * 2000 + "usage limit"), "turn_failed")


class SpawnFailureTest(unittest.TestCase):
    def test_missing_cli_is_cli_missing(self):
        rig = Rig(self, "exec_ok", custom=["C:/definitely/not/here/codex.exe"])
        res = rig.run()
        self.assertEqual((res.end, res.error.kind, res.error.message), ("error", "not_found", "cli_missing"))
        self.assertEqual(rig.events, [])
        self.assertEqual(os.listdir(rig.tmp_root), [])

    def test_unsupported_install_is_reported_with_its_own_code(self):
        if os.name != "nt":
            self.skipTest("Windows 전용 규칙")
        wrapper = Path(tempfile.mkdtemp(dir=TMP_ROOT)) / "codex.cmd"
        wrapper.write_text("@echo off\n", encoding="utf-8")
        self.addCleanup(lambda: wrapper.unlink(missing_ok=True))
        rig = Rig(self, "exec_ok", custom=[str(wrapper)])
        res = rig.run()
        self.assertEqual((res.error.kind, res.error.message), ("not_found", "cli_unsupported_install"))

    def test_other_os_errors_are_a_no_result(self):
        ex = CodexCliExecutor(popen=mock.Mock(side_effect=PermissionError("x")), tmp_root=TMP_ROOT)
        req = RunRequest(system="s", prompt="p", workdir=Path(tempfile.gettempdir()))
        res = ex.run(req, lambda e: None, CancelToken())
        self.assertEqual((res.end, res.error.kind), ("error", "no_result"))


class EnvTest(unittest.TestCase):
    def test_auth_variables_never_reach_the_child(self):
        env = dict(os.environ)
        env.update(OPENAI_API_KEY=SENTINEL, CODEX_API_KEY=SENTINEL, ANTHROPIC_API_KEY=SENTINEL, GEMINI_API_KEY=SENTINEL, CODEX_HOME="C:/somewhere/codex-home")
        rig = Rig(self, "exec_ok", env=env)
        rig.run()
        rec = rig.recorded()
        names = {n.upper() for n in rec["env_names"]}
        for n in ("OPENAI_API_KEY", "CODEX_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY"):
            self.assertNotIn(n, names)
        self.assertIn("CODEX_HOME", names)                     # 로그인 위치는 남긴다
        self.assertFalse(rec["env_has_auth"])
        self.assertNotIn(SENTINEL, json.dumps(rec))

    def test_without_the_deny_list_the_keys_would_reach_the_child(self):
        env = dict(os.environ)
        env["OPENAI_API_KEY"] = SENTINEL
        rig = Rig(self, "exec_ok", env=env)
        with mock.patch.object(child_env, "is_auth_var", lambda name: False):
            rig.run()
        self.assertTrue(rig.recorded()["env_has_auth"])


class CancelTest(unittest.TestCase):
    def wait_for(self, pred, timeout=15.0):
        end = time.time() + timeout
        while time.time() < end:
            if pred():
                return True
            time.sleep(0.05)
        return False

    def run_in_thread(self, rig):
        out = {}

        def work():
            out["res"] = rig.run()
        th = threading.Thread(target=work, daemon=True)
        th.start()
        return th, out

    def test_cancel_kills_the_process_and_returns_cancelled(self):
        rig = Rig(self, "hang_after_start")
        th, out = self.run_in_thread(rig)
        self.assertTrue(self.wait_for(lambda: "session" in rig.types()), "가짜 Codex 가 시작하지 않았다")
        rig.cancel.cancel("test")
        th.join(20)
        self.assertFalse(th.is_alive(), "취소했는데 실행기가 끝나지 않았다")
        res = out["res"]
        self.assertEqual((res.end, res.error), ("cancelled", None))
        self.assertEqual(rig.finals(), [])
        self.assertIsNotNone(rig.holder[0].poll())
        self.assertEqual(rig.violations, [])

    def test_cancel_before_start_never_leaves_a_process(self):
        rig = Rig(self, "hang_after_start")
        rig.cancel.cancel("early")
        res = rig.run()
        self.assertEqual(res.end, "cancelled")
        self.assertIsNotNone(rig.holder[0].poll())

    def test_cancel_kills_the_grandchild_through_the_job(self):
        rig = Rig(self, "grandchild")
        th, out = self.run_in_thread(rig)
        self.assertTrue(self.wait_for(rig.pidfile.exists), "가짜 Codex 가 손자를 띄우지 않았다")
        time.sleep(0.2)
        pids = json.loads(rig.pidfile.read_text(encoding="utf-8"))
        rig.cancel.cancel("test")
        th.join(20)
        try:
            self.assertFalse(th.is_alive(), "손자가 파이프를 잡고 있어 실행기가 끝나지 않았다")
            self.assertEqual(out["res"].end, "cancelled")
            self.assertTrue(self.wait_for(lambda: not jobobj.pid_alive(pids["grandchild"]), 10), "손자 프로세스가 남았다")
            self.assertFalse(jobobj.pid_alive(pids["child"]))
        finally:
            for pid in pids.values():
                if jobobj.pid_alive(pid):
                    subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, creationflags=jobobj.CREATE_NO_WINDOW)

    def test_proc_holder_kill_ends_the_run(self):
        rig = Rig(self, "hang_after_start")
        th, out = self.run_in_thread(rig)
        self.assertTrue(self.wait_for(lambda: bool(rig.holder) and "session" in rig.types()))
        rig.holder[0].kill()                                   # 서비스가 다른 경로가 먼저 끝났을 때 하는 일
        th.join(20)
        self.assertFalse(th.is_alive())
        self.assertEqual(out["res"].end, "error")              # 종료 이벤트 없이 끝났다
        self.assertTrue(out["res"].error.message.startswith("no result"))

    def test_hard_cap_cancel_before_init_marks_boot_stalled(self):
        rig = Rig(self, "lingering", record=False)               # 이벤트가 하나도 오지 않는다
        th, out = self.run_in_thread(rig)
        self.assertTrue(self.wait_for(lambda: bool(rig.holder)))
        time.sleep(0.3)
        rig.cancel.cancel("hard_cap")
        th.join(20)
        self.assertFalse(th.is_alive())
        self.assertTrue(out["res"].extras["timing"]["boot_stalled"])
        self.assertEqual(out["res"].end, "cancelled")


class CleanupOnExceptionTest(unittest.TestCase):
    def test_exception_in_the_event_callback_never_leaves_a_process(self):
        rig = Rig(self, "hang_after_start")

        def boom(ev):
            if ev.get("type") == "session":
                raise RuntimeError("callback failed")
        rig.events = type("E", (), {"append": staticmethod(boom)})()
        with self.assertRaises(RuntimeError):
            rig.run()
        self.assertEqual(len(rig.holder), 1)
        try:
            rig.holder[0].wait(10)          # 끝내기는 비동기라 끝났다고 알려질 때까지 잠깐 기다린다
        except subprocess.TimeoutExpired:
            self.fail("예외가 나도 자식 프로세스가 끝나지 않았다")
        self.assertEqual(os.listdir(rig.tmp_root), [])

    def test_child_gets_a_stdin_pipe_only_for_the_prompt_and_no_window(self):
        seen = {}
        real = codex_auth.CodexSpawner.popen

        def spy(self_, cmd, **kw):
            seen.update(kw)
            return real(self_, cmd, **kw)
        with mock.patch.object(codex_auth.CodexSpawner, "popen", spy):
            rig = Rig(self, "exec_ok")
            rig.executor.popen = rig.spawner.popen
            rig.run()
        self.assertIs(seen["stdin"], subprocess.PIPE)           # 프롬프트 전달 전용(그 뒤 바로 닫는다)
        self.assertTrue(seen["creationflags"] & 0x08000000)


class ForRuntimeTest(unittest.TestCase):
    class FakeRt:
        def __init__(self, auth):
            self._auth = auth
            self.status = mock.Mock()

        def auth(self, route_id):
            return self._auth

    ROUTE = mock.Mock(id="codex.cli")

    def test_without_a_spawner_it_is_not_implemented(self):
        with self.assertRaises(NotImplementedError):
            CodexCliExecutor.for_runtime(self.FakeRt(BaseAuth(AuthContext(environ={}))), route=self.ROUTE, model=None)
        with self.assertRaises(NotImplementedError):                          # 연결되지 않은 컨텍스트의 CodexAuth: 만들 것이 없다
            CodexCliExecutor.for_runtime(self.FakeRt(codex_auth.CodexAuth(AuthContext(environ={}))), route=self.ROUTE, model=None)

    def test_wires_popen_block_and_status(self):
        rig = Rig(self, "codex_shell")
        rt = self.FakeRt(rig.auth)
        holder = []
        ex = CodexCliExecutor.for_runtime(rt, route=self.ROUTE, model="m", proc_holder=holder)
        self.assertEqual((ex.model, ex.proc_holder is holder), ("m", True))
        self.assertIsNone(ex.blocked())
        rig.executor = ex
        res = rig.run()
        self.assertEqual(res.error.message, "isolation_violation")
        self.assertEqual(rig.auth.blocked, "isolation_violation")
        self.assertEqual(ex.blocked(), "isolation_violation")
        (rid, st), _ = rt.status.set.call_args
        self.assertEqual((rid, st.state, st.reason), ("codex.cli", "policy_blocked", "isolation_violation"))
        self.assertEqual(len(holder), 1)


if __name__ == "__main__":
    unittest.main()
