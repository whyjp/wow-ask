"""gemini.agy 어댑터(docs/36e B6): 인증 공급자(연결 확인, 질의 결과로 상태 갱신), 실행기(이벤트, 격리, salvage 끔), 런타임 연결, 선택 거부.

python -X utf8 -m unittest test_agy_adapter   (tools/wowf_ask 폴더에서. 실제 agy·gemini·claude 를 부르지 않는다: 모든 CLI 는 testdata/fake_cli 의 가짜)
실제 터미널 창을 열지 않는다(열기 함수는 늘 가짜). 환경 변수 값은 가짜 센티널이다.
"""
import test_support_guard as testguard

testguard.install()       # 실제 벤더 CLI 실행 시도를 막는다(단독 실행에서도)
import hashlib
import inspect
import json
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

import wask.claude_runner as cr  # noqa: E402
import wask.service as sv  # noqa: E402
from wask.connect import agy_auth, auth_url, cli_locate, errors, jobobj, notices, routes, selection, spawn  # noqa: E402
from wask.connect.agy_auth import AGY, AgyAuth, AgyLocator  # noqa: E402
from wask.connect.errors import ConnectError  # noqa: E402
from wask.connect.runtime import ConnectRuntime  # noqa: E402
from wask.connect.selection import GateRejected  # noqa: E402
from wask.connect.status import AuthContext, RouteStatus, StatusCache  # noqa: E402
from wask.executors import agy_cli  # noqa: E402
from wask.executors.agy_cli import AgyCliExecutor  # noqa: E402
from wask.executors.base import CancelToken, McpServer, RunRequest  # noqa: E402
from wask.settings_store import SettingsStore  # noqa: E402

FAKE_AGY = HERE / "testdata" / "fake_cli" / "fake_agy.py"
FAKE_CLAUDE = HERE / "testdata" / "fake_cli" / "fake_cli.py"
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

    def runtime(self, settings=None, clock=time.time):
        self.ctx.status_cache = None                                       # runtime 이 자기 상태 캐시를 컨텍스트에 연결한다
        rt = ConnectRuntime(settings, None, cache_route=sv.cache_route, environ=self.env, auth_context=self.ctx, src_dir=HERE,
                            clock=clock, status=StatusCache(clock=clock))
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
        self.assertEqual(agy_cli.argv_for(req, mcp_path="M", settings_path="S"),
                         ["agy", "-p", "[시스템 지침]\nSYS\n\n[요청]\nQ", "--output-format", "stream-json", "--json-schema", '{"type": "object"}',
                          "--print-timeout", "180s", "--sandbox", "--settings", "S", "--mcp-config", "M", "--model", "m"])
        bare = RunRequest(system="", prompt="Q", model=None)
        self.assertEqual(agy_cli.argv_for(bare), ["agy", "-p", "Q", "--output-format", "stream-json", "--print-timeout", "180s", "--sandbox"])

    def test_model_flag_only_when_a_model_is_given(self):
        for m, want in ((None, False), ("", False), ("gem", True)):
            argv = agy_cli.argv_for(RunRequest(system="s", prompt="p", model=m))
            self.assertEqual(agy_cli.FLAG_MODEL in argv, want)

    def test_check_argv_is_the_shortest_call_with_the_same_safety_flags(self):
        with tempfile.TemporaryDirectory(dir=TMP_ROOT) as d:
            argv = agy_cli.check_argv(d)
            self.assertEqual(argv[:6], ["agy", "-p", agy_cli.CHECK_PROMPT, "--output-format", "json", "--print-timeout"])
            self.assertIn("--sandbox", argv)
            self.assertEqual(json.loads(Path(argv[argv.index("--settings") + 1]).read_text(encoding="utf-8")),
                             {"permissions": {"deny": ["command(*)"]}})

    def test_allowed_names_need_the_server_prefix(self):
        a = agy_cli.allowed_names((LOOKUP, "WebSearch"))
        for ok in (LOOKUP, "wowlocal__lookup", "wowlocal.lookup", "wowlocal/lookup", "wowlocal:lookup", "WebSearch"):
            self.assertIn(ok, a)
        for bad in ("lookup", "run_command", "wowother.lookup", ""):
            self.assertNotIn(bad, a)

    def test_step_tool_identity(self):
        self.assertEqual(agy_cli.step_tool({"tool": "x"}), "x")
        self.assertEqual(agy_cli.step_tool({"tool_name": "y"}), "y")
        self.assertEqual(agy_cli.step_tool({"tool": {"name": "z"}}), "z")
        self.assertEqual(agy_cli.step_tool({"type": "run_command"}), "run_command")
        self.assertEqual(agy_cli.step_tool({"kind": "Bash"}), "Bash")
        for plain in ({"type": "thinking"}, {"type": "model_response"}, {}, None, "x", {"tool": 5}):
            self.assertIsNone(agy_cli.step_tool(plain), plain)

    def test_result_state_table(self):
        ok = {"status": "success", "response": "hi"}
        rows = [(ok, "ok"), ({"status": "completed", "structured_output": {"lines": ["a"]}}, "ok"), ({**ok, "status": "SUCCESS"}, "ok"),
                ({**ok, "error": "boom"}, "error"), ({"status": "failed"}, "error"), ({"status": "success"}, "error"),
                ({"status": "success", "response": "  "}, "error"), ({"status": "success", "structured_output": {}}, "error"),
                ({"status": 1, "response": "x"}, "error"), ({"status": "error", "error": "Authentication required"}, "auth"),
                ({"status": "x", "error": {"code": "auth_required"}}, "auth"), (None, "error"), ("x", "error")]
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
        self.assertEqual((c.owns_tool_loop, c.structured, c.web, c.hard_isolation), (True, "schema", "none", False))
        self.assertEqual(AgyCliExecutor.route_id, routes.get(ROUTE).cache_id)


class ExecutorRunTest(unittest.TestCase):
    def test_ok_run_maps_events_and_results(self):
        rig = Rig(self, "ok_tool")
        out = []
        res, ev = rig.run(tools=(LOOKUP,), outcomes=out)
        self.assertEqual(res.end, "completed")
        self.assertIsNone(res.error)
        self.assertEqual(out, ["ok"])
        t = types(ev)
        self.assertEqual(t[0], "mark")
        for need in ("session", "tool_start", "tool_end", "final", "heartbeat"):
            self.assertIn(need, t)
        start = next(e for e in ev if e["type"] == "tool_start")
        end = next(e for e in ev if e["type"] == "tool_end")
        self.assertEqual((start["name"], start["id"], start["answer"], start["batch"]), (LOOKUP, "t1", False, 1))
        self.assertEqual((end["ok"], end["body"], end["body_kind"]), (True, "found: x", "full"))
        final = next(e for e in ev if e["type"] == "final")
        self.assertEqual((final["is_error"], final["data"]["lines"], final["turns"]), (False, ["가짜 agy 답"], 2))
        self.assertEqual(sum(1 for e in ev if e["type"] == "final"), 1)
        self.assertEqual(set(res.extras), {"timing", "estimate", "exit_code"})
        self.assertEqual(res.extras["estimate"]["usage"]["input_tokens"], 11)
        self.assertEqual(res.extras["timing"]["usage"]["output_tokens"], 7)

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
        self.assertEqual(sorted(row["cwd_files"]), ["mcp.json", "settings.json"])
        self.assertEqual(row["settings"], {"permissions": {"deny": ["command(*)"]}})
        self.assertEqual(row["mcp_servers"], ["wowlocal"])
        self.assertEqual(row["output_format"], "stream-json")
        self.assertEqual(row["model"], "gem-x")
        for flag in ("--sandbox", "--print-timeout", "--json-schema", "--settings", "--mcp-config"):
            self.assertIn(flag, row["flags"])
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
        self.assertNotIn("--model", row["flags"])
        self.assertIsNone(row["model"])
        self.assertNotIn("--mcp-config", row["flags"])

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
        for scenario in ("agy_shell", "agy_shell_type", "agy_web", "agy_unlisted_tool"):
            with self.subTest(scenario):
                rig = Rig(self, scenario)
                out = []
                res, ev = rig.run(tools=(LOOKUP,), outcomes=out)
                self.assertEqual((res.end, res.error.message), ("error", "isolation_violation"))
                self.assertNotIn("final", types(ev), "버려야 할 결과가 하네스에 나갔다")
                self.assertNotIn("tool_start", types(ev), "허용 밖 도구가 이벤트로 나갔다")
                self.assertEqual(out, ["isolation_violation"])
                self.assertEqual(errors.classify({"ok": False, "error": res.error.message}), errors.ISOLATION_VIOLATION)
                self.assertEqual(set(res.extras), {"timing", "estimate", "exit_code"})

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
        self.assertEqual((res.end, final["is_error"], final["subtype"]), ("completed", True, "failed"))
        rig = Rig(self, "no_result_exit0")
        res, ev = rig.run()
        self.assertEqual((res.end, res.error.kind, res.error.message), ("error", "no_result", "no result (exit 0)"))
        self.assertNotIn("final", types(ev))

    def test_garbage_lines_become_heartbeats(self):
        rig = Rig(self, "garbage_lines")
        res, ev = rig.run(tools=(LOOKUP,))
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
            self.assertTrue(wait_for(lambda: not jobobj.pid_alive(pids["grandchild"]), 10), "손자 프로세스가 남았다")
            self.assertFalse(jobobj.pid_alive(pids["child"]))
        finally:
            for pid in pids.values():
                if jobobj.pid_alive(pid):
                    subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, creationflags=jobobj.CREATE_NO_WINDOW)

    def tmp_file(self):
        d = Path(tempfile.mkdtemp(dir=TMP_ROOT))
        self.addCleanup(shutil.rmtree, str(d), True)
        return d / "pids.json"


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
        self.assertEqual((only_wrapper.find().argv, only_wrapper.find().query_ok), (("C:/w/agy.CMD",), False))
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
    """로그인은 웹 OAuth 다: 창 없는 자식 프로세스가 브라우저 OAuth 를 하고, 와스크는 주소만 FE 에 넘긴다. 터미널을 열지 않는다."""

    def rig(self, scenario="login_ok", more=(), **kw):
        d = Path(tempfile.mkdtemp(dir=TMP_ROOT))
        self.addCleanup(shutil.rmtree, str(d), True)
        gate = d / "gate"
        rig = Rig(self, scenario, extra=("--login-gate", str(gate), *more), **kw)
        rig.gate = gate
        rig.dir = d
        self.addCleanup(self.end, rig)
        return rig

    def grandchild(self, scenario, **kw):
        """자손(브라우저 대역)을 띄우는 가짜 로그인. pid 파일이 생길 때까지 기다린 뒤 (rig, pid) 를 돌려준다. 시험이 끝나면 자손을 끝낸다."""
        pidfile = Path(tempfile.mkdtemp(dir=TMP_ROOT)) / "pids.json"
        self.addCleanup(shutil.rmtree, str(pidfile.parent), True)
        rig = self.rig(scenario, more=("--pidfile", str(pidfile)), **kw)
        rig.pidfile = pidfile
        rig.pid = lambda: json.loads(pidfile.read_text(encoding="utf-8"))["grandchild"]
        self.addCleanup(lambda: pidfile.exists() and jobobj.taskkill_tree(rig.pid()))
        return rig

    @staticmethod
    def end(rig):
        rig.gate.touch()
        lg = rig.auth._login
        if lg is not None and lg.proc.poll() is None:
            wait_for(lambda: lg.proc.poll() is not None, 10.0) or lg.proc.kill()

    @staticmethod
    def finish(rig, timeout=30.0):
        rig.gate.touch()
        return wait_for(lambda: not rig.auth.in_progress(), timeout)

    def test_login_runs_a_windowless_child_and_returns_the_address_without_opening_anything(self):
        rig = self.rig(env={**os.environ, "GEMINI_API_KEY": SENTINEL}, clock=lambda: 1000.0)
        plain = rig.auth._login_spawner()
        with mock.patch.object(plain, "popen", wraps=plain.popen) as popen:
            out = rig.auth.login()
        self.assertEqual(set(out), {"kind", "login_id", "receive", "expires_at", "url"})          # 터미널 안내용 command 는 없다
        self.assertEqual((out["kind"], out["receive"], out["url"]), ("browser", "loopback", FAKE_LOGIN_URL))
        self.assertRegex(out["login_id"], LOGIN_ID_RE)
        self.assertEqual(out["expires_at"], 1000 + int(agy_auth.LOGIN_TIMEOUT_S))
        (call,) = popen.call_args_list
        self.assertEqual(call.args[0], ["agy", *agy_auth.LOGIN_ARGS])
        kw = call.kwargs
        self.assertIs(kw["stdin"], subprocess.DEVNULL)
        self.assertTrue(kw["creationflags"] & jobobj.CREATE_NO_WINDOW)
        self.assertNotIsInstance(rig.auth._login.proc, jobobj.JobPopen)          # job 에 넣지 않는다(정상 종료 때 브라우저를 닫지 않는다)
        (row,) = rig.rows("login")
        self.assertEqual(row["stdin"], "eof")
        self.assertEqual(row["flags"], [])
        self.assertNotIn("GEMINI_API_KEY", {n.upper() for n in row["env_names"]})
        self.assertNotEqual(Path(row["cwd"]).resolve(), Path(cr.sandbox_dir()).resolve())
        self.assertTrue(rig.auth.in_progress())
        self.assertEqual(rig.auth.login_state(out["login_id"]), {"state": "awaiting_browser", "url": FAKE_LOGIN_URL})
        self.assertEqual(rig.rows("p"), [])                                  # 로그인 중에는 모델 호출이 없다
        self.assertEqual(rig.auth.login_state("no-such-login"), None)
        with self.assertRaises(ConnectError) as cm:
            rig.auth.login()
        self.assertEqual((cm.exception.status, cm.exception.code), (409, "login_in_progress"))

    def test_success_runs_one_connection_check_and_settles_the_status(self):
        rig = self.rig(clock=lambda: 1000.0)
        out = rig.auth.login()
        self.assertEqual(rig.cache.get(ROUTE).state, "unknown")
        self.assertTrue(self.finish(rig))
        self.assertEqual(rig.auth.login_state(out["login_id"])["state"], "succeeded")
        self.assertNotIn("error_code", rig.auth.login_state(out["login_id"]))
        self.assertEqual(len(rig.rows("p")), 1)                              # 성공 종료 뒤 연결 확인 한 번
        (check,) = rig.rows("p")
        self.assertEqual(check["output_format"], "json")
        self.assertEqual((rig.cache.get(ROUTE).state, rig.cache.get(ROUTE).version), ("logged_in", "1.5.25"))
        self.assertFalse(rig.auth.in_progress())
        self.assertEqual(len(rig.rows("p")), 1)

    def test_failed_exit_makes_no_check_and_keeps_the_status(self):
        rig = self.rig("login_fail", clock=lambda: 1000.0)
        out = rig.auth.login()
        self.assertTrue(self.finish(rig))
        self.assertEqual(rig.auth.login_state(out["login_id"]), {"state": "failed", "error_code": "login_failed", "url": FAKE_LOGIN_URL})
        self.assertEqual(rig.rows("p"), [])
        self.assertEqual(rig.cache.get(ROUTE).state, "unknown")
        self.assertFalse(rig.auth.in_progress())

    def test_success_exit_with_a_logged_out_check_is_a_failure(self):
        rig = self.rig("login_ok_but_logged_out", clock=lambda: 1000.0)
        out = rig.auth.login()
        self.assertTrue(self.finish(rig))
        st = rig.auth.login_state(out["login_id"])
        self.assertEqual((st["state"], st["error_code"]), ("failed", "auth_required"))
        self.assertEqual(rig.cache.get(ROUTE).state, "logged_out")
        self.assertEqual(len(rig.rows("p")), 1)

    def test_the_end_of_the_process_releases_logging_in(self):
        for scenario in ("login_fail", "login_ok_but_logged_out"):
            with self.subTest(scenario):
                rig = self.rig(scenario, clock=lambda: 1000.0)
                rig.cache.set(ROUTE, RouteStatus("logging_in", "1.5.25", checked_at=999.0))
                rig.auth.login()
                self.assertTrue(self.finish(rig))
                self.assertNotEqual(rig.cache.get(ROUTE).state, "logging_in")
        rig = self.rig("login_fail", clock=lambda: 1000.0)
        rig.cache.set(ROUTE, RouteStatus("logging_in", "1.5.25", checked_at=999.0))
        rig.auth.login()
        self.assertTrue(self.finish(rig))
        self.assertEqual((rig.cache.get(ROUTE).state, rig.cache.get(ROUTE).version), ("unknown", "1.5.25"))

    def test_cancel_ends_the_child_tree_and_makes_no_model_call(self):
        rig = self.rig()
        out = rig.auth.login()
        lg = rig.auth._login
        self.assertEqual(rig.auth.login_cancel(out["login_id"]), {"state": "cancelled"})
        self.assertEqual(rig.auth.login_state(out["login_id"]), {"state": "cancelled", "error_code": "login_cancelled", "url": FAKE_LOGIN_URL})
        self.assertFalse(rig.auth.in_progress())
        self.assertTrue(wait_for(lambda: lg.proc.poll() is not None), "취소했는데 로그인 프로세스가 살아 있다")
        self.assertTrue(wait_for(lambda: lg.exited.is_set()))
        self.assertEqual(rig.auth.login_cancel(out["login_id"]), {"state": "cancelled"})
        self.assertEqual(rig.rows("p"), [])
        self.assertEqual(rig.cache.get(ROUTE).state, "unknown")
        with self.assertRaises(ConnectError) as cm:
            rig.auth.login_cancel("no-such-login")
        self.assertEqual((cm.exception.status, cm.exception.code), (404, "not_found"))
        again = rig.auth.login()                                              # 취소 뒤 다시 시작할 수 있다
        self.assertNotEqual(again["login_id"], out["login_id"])
        self.assertTrue(self.finish(rig))

    def test_timeout_ends_the_child_and_reports_timeout(self):
        rig = self.rig()
        with mock.patch.object(agy_auth, "LOGIN_TIMEOUT_S", 1.0):
            out = rig.auth.login()
            lg = rig.auth._login
            self.assertTrue(wait_for(lambda: rig.auth.login_state(out["login_id"])["state"] == "timeout", 10.0))
        self.assertEqual(rig.auth.login_state(out["login_id"])["error_code"], "login_timeout")
        self.assertTrue(wait_for(lambda: lg.proc.poll() is not None), "시간이 지났는데 로그인 프로세스가 살아 있다")
        self.assertFalse(rig.auth.in_progress())
        self.assertEqual(rig.rows("p"), [])

    def test_addresses_that_fail_validation_are_never_passed_on(self):
        for scenario in ("login_bad_urls", "login_no_url"):
            with self.subTest(scenario):
                rig = self.rig(scenario)
                with mock.patch.object(agy_auth, "LOGIN_URL_WAIT_S", 0.5):
                    out = rig.auth.login()
                self.assertIn("url", out)
                self.assertIsNone(out["url"])
                self.assertNotIn("command", out)
                self.assertNotIn("url", rig.auth.login_state(out["login_id"]))
                self.assertTrue(self.finish(rig))

    def test_normal_exit_leaves_the_browser_child_alive_but_cancel_and_timeout_end_it(self):
        rig = self.grandchild("login_browser_child")
        rig.auth.login()
        self.assertTrue(wait_for(rig.pidfile.exists), "가짜 로그인이 자손을 띄우지 않았다")
        pid = rig.pid()
        self.assertTrue(jobobj.pid_alive(pid))
        self.assertTrue(self.finish(rig))                                      # 종료 코드 0 → 확인 → succeeded
        self.assertEqual(rig.auth.login_state(rig.auth._login.id)["state"], "succeeded")
        time.sleep(0.5)
        self.assertTrue(jobobj.pid_alive(pid), "정상 종료인데 CLI 가 연 브라우저(자손)가 같이 끝났다")
        rig = self.grandchild("login_browser_child")
        out = rig.auth.login()
        self.assertTrue(wait_for(rig.pidfile.exists))
        pid = rig.pid()
        self.assertEqual(rig.auth.login_cancel(out["login_id"]), {"state": "cancelled"})
        self.assertTrue(wait_for(lambda: not jobobj.pid_alive(pid), 10.0), "취소했는데 자손이 남았다")
        rig = self.grandchild("login_browser_child")
        with mock.patch.object(agy_auth, "LOGIN_TIMEOUT_S", 1.0):
            out = rig.auth.login()
            self.assertTrue(wait_for(rig.pidfile.exists))
            pid = rig.pid()
            self.assertTrue(wait_for(lambda: rig.auth.login_state(out["login_id"])["state"] == "timeout", 10.0))
        self.assertTrue(wait_for(lambda: not jobobj.pid_alive(pid), 10.0), "제한 시간이 지났는데 자손이 남았다")

    def test_a_grandchild_holding_stdout_does_not_hold_the_login_open(self):
        rig = self.grandchild("login_holds_stdout", clock=lambda: 1000.0)
        out = rig.auth.login()
        self.assertTrue(wait_for(rig.pidfile.exists))
        pid = rig.pid()
        t0 = time.monotonic()
        rig.gate.touch()                                                       # 자식은 종료 코드 0 으로 끝나고 손자는 출력 파이프를 쥔 채 산다
        self.assertTrue(wait_for(lambda: rig.auth.login_state(out["login_id"])["state"] == "succeeded", 20.0), rig.auth.login_state(out["login_id"]))
        self.assertLess(time.monotonic() - t0, agy_auth.DRAIN_WAIT_S + 15.0)
        self.assertTrue(jobobj.pid_alive(pid))                                 # 손자는 그대로 산다(건드리지 않는다)
        self.assertEqual(rig.cache.get(ROUTE).state, "logged_in")
        self.assertEqual(len(rig.rows("p")), 1)
        self.assertFalse(rig.auth.in_progress())

    def test_a_check_that_could_not_decide_still_ends_in_succeeded(self):
        rig = self.rig("login_ok_check_unknown", clock=lambda: 1000.0)
        out = rig.auth.login()
        self.assertTrue(self.finish(rig))
        self.assertEqual(rig.auth.login_state(out["login_id"])["state"], "succeeded")
        self.assertEqual(rig.cache.get(ROUTE).state, "unknown")
        self.assertEqual(len(rig.rows("p")), 1)

    def test_a_failure_while_recording_the_check_does_not_leave_exchanging(self):
        rig = self.rig(clock=lambda: 1000.0)

        def boom(*a, **k):
            raise RuntimeError("cache down")
        rig.cache.set = boom
        out = rig.auth.login()
        self.assertTrue(self.finish(rig))
        st = rig.auth.login_state(out["login_id"])
        self.assertEqual((st["state"], st["error_code"]), ("failed", "login_failed"))
        self.assertFalse(rig.auth.in_progress())
        rig.gate.touch()
        again = rig.auth.login()                                                # 막히지 않고 다시 시작할 수 있다
        self.assertNotEqual(again["login_id"], out["login_id"])
        self.assertTrue(self.finish(rig))

    def test_the_address_may_come_on_stderr(self):
        rig = self.rig("login_url_on_stderr")
        out = rig.auth.login()
        self.assertEqual(out["url"], FAKE_LOGIN_URL)
        self.assertTrue(self.finish(rig))

    def test_a_docs_line_before_the_sign_in_line_does_not_win(self):
        rig = self.rig("login_docs_first")
        t0 = time.monotonic()
        out = rig.auth.login()
        self.assertEqual(out["url"], FAKE_LOGIN_URL)
        self.assertLess(time.monotonic() - t0, agy_auth.LOGIN_URL_WAIT_S - 1.0)
        self.assertEqual(rig.auth.login_state(out["login_id"])["url"], FAKE_LOGIN_URL)
        self.assertTrue(self.finish(rig))
        rig = self.rig("login_docs_only")
        with mock.patch.object(agy_auth, "LOGIN_URL_WAIT_S", 0.5):
            out = rig.auth.login()
        self.assertEqual(out["url"], "https://antigravity.google/docs/help")        # 단서가 있는 주소가 없으면 첫 유효 주소
        self.assertTrue(self.finish(rig))

    def test_the_first_of_two_auth_addresses_is_kept(self):
        rig = self.rig("login_two_auth")
        out = rig.auth.login()
        self.assertEqual(out["url"], FAKE_LOGIN_URL)
        time.sleep(0.6)                                                          # 두 번째 주소 줄도 읽혔을 때
        self.assertEqual(rig.auth.login_state(out["login_id"])["url"], FAKE_LOGIN_URL)
        self.assertTrue(self.finish(rig))
        self.assertEqual(rig.auth.login_state(out["login_id"])["url"], FAKE_LOGIN_URL)

    def test_login_returns_as_soon_as_the_address_is_known(self):
        rig = self.rig()
        t0 = time.monotonic()
        out = rig.auth.login()
        self.assertEqual(out["url"], FAKE_LOGIN_URL)
        self.assertLess(time.monotonic() - t0, agy_auth.LOGIN_URL_WAIT_S - 1.0)

    def test_cancel_after_success_or_while_checking_does_not_overwrite_the_state(self):
        rig = self.rig("login_ok_slow_check", clock=lambda: 1000.0)
        out = rig.auth.login()
        rig.gate.touch()
        self.assertTrue(wait_for(lambda: rig.auth.login_state(out["login_id"])["state"] == "exchanging", 10.0))
        self.assertEqual(rig.auth.login_cancel(out["login_id"]), {"state": "exchanging"})
        self.assertEqual(rig.auth.login_state(out["login_id"])["state"], "exchanging")
        self.assertTrue(self.finish(rig))
        self.assertEqual(rig.auth.login_state(out["login_id"])["state"], "succeeded")
        self.assertEqual(rig.auth.login_cancel(out["login_id"]), {"state": "succeeded"})
        st = rig.auth.login_state(out["login_id"])
        self.assertEqual(st["state"], "succeeded")
        self.assertNotIn("error_code", st)
        self.assertEqual(rig.cache.get(ROUTE).state, "logged_in")

    def test_the_login_run_folder_is_removed_when_the_login_ends(self):
        rig = self.rig(clock=lambda: 1000.0)
        rig.auth.login()
        (row,) = rig.rows("login")
        cwd = Path(row["cwd"])
        self.assertTrue(cwd.is_dir())
        self.assertTrue(self.finish(rig))
        self.assertTrue(wait_for(lambda: not cwd.exists(), 10.0), "성공 종료 뒤 실행 폴더가 남았다")
        rig = self.rig()
        out = rig.auth.login()
        cwd = Path(rig.rows("login")[0]["cwd"])
        rig.auth.login_cancel(out["login_id"])
        self.assertTrue(wait_for(lambda: not cwd.exists(), 10.0), "취소 뒤 실행 폴더가 남았다")
        rig = self.rig("login_fail")
        rig.auth.login()
        cwd = Path(rig.rows("login")[0]["cwd"])
        self.assertTrue(self.finish(rig))
        self.assertTrue(wait_for(lambda: not cwd.exists(), 10.0), "실패 종료 뒤 실행 폴더가 남았다")

    def test_service_exit_ends_open_login_trees_only(self):
        rig = self.grandchild("login_browser_child")
        rig.auth.login()
        self.assertTrue(wait_for(rig.pidfile.exists))
        lg, pid = rig.auth._login, rig.pid()
        agy_auth._end_live_logins()
        self.assertTrue(wait_for(lambda: lg.proc.poll() is not None and not jobobj.pid_alive(pid), 10.0))
        rig = self.grandchild("login_browser_child")
        rig.auth.login()
        self.assertTrue(wait_for(rig.pidfile.exists))
        self.assertTrue(self.finish(rig))
        pid = rig.pid()
        agy_auth._end_live_logins()                                              # 이미 끝난 로그인의 자손은 건드리지 않는다
        self.assertTrue(jobobj.pid_alive(pid))

    def test_the_login_state_carries_the_same_address_as_the_response(self):
        rig = self.rig()
        out = rig.auth.login()
        self.assertEqual(rig.auth.login_state(out["login_id"])["url"], out["url"])

    def test_start_problems(self):
        rig = Rig(self, custom=["D:/nonexistent-agy-dir/agy.exe"])
        with self.assertRaises(ConnectError) as cm:
            rig.auth.login()
        self.assertEqual((cm.exception.status, cm.exception.code), (409, "not_installed"))
        d = Path(tempfile.mkdtemp(dir=TMP_ROOT))
        self.addCleanup(shutil.rmtree, str(d), True)
        shim = d / "agy.cmd"
        shim.write_text("@echo off", encoding="ascii")                       # 래퍼 설치는 실행하지 않는다
        rig = Rig(self, custom=[str(shim)])
        with self.assertRaises(ConnectError) as cm:
            rig.auth.login()
        self.assertEqual((cm.exception.status, cm.exception.code), (409, "cli_unsupported_install"))
        self.assertFalse(rig.auth.in_progress())

        class Boom:
            def __init__(self):
                self.locator = AgyLocator(AGY, environ={}, custom="C:/n/agy.exe", is_file=lambda p: True)

            def popen(self, *a, **k):
                raise PermissionError("denied")
        auth = AgyAuth(AuthContext(clock=lambda: 7.0, environ={}), spawner=Boom(), login_spawner=Boom())
        with self.assertRaises(ConnectError) as cm:
            auth.login()
        self.assertEqual((cm.exception.status, cm.exception.code), (502, "login_start_failed"))
        self.assertFalse(auth.in_progress())
        unwired = AgyAuth(AuthContext(clock=lambda: 5.0, environ={}))
        with self.assertRaises(ConnectError) as cm:
            unwired.login()
        self.assertEqual(cm.exception.code, "not_implemented")

    def test_no_terminal_is_ever_opened(self):
        opened = []
        rig = self.rig(terminal_fn=lambda argv, display=None: opened.append(argv))
        rig.auth.login()
        self.assertTrue(self.finish(rig))
        self.assertEqual(opened, [])
        self.assertNotIn("terminal", inspect.getsource(agy_auth.AgyAuth.login))

    def test_logout_is_not_implemented_because_the_command_name_is_unverified(self):
        rig = Rig(self, "ok")
        with self.assertRaises(ConnectError) as cm:
            rig.auth.logout()
        self.assertEqual((cm.exception.status, cm.exception.code), (501, "not_implemented"))

    def test_the_card_kind_is_browser_for_this_route_only(self):
        kinds = {r.id: routes.login_kind(r) for r in routes.ROUTES}
        self.assertEqual((kinds["claude.oauth"], kinds["claude.cli"], kinds["gemini.agy"]), ("browser", "terminal", "browser"))


class RuntimeWiringTest(unittest.TestCase):
    def rt(self, scenario, clock=time.time, **kw):
        rig = Rig(self, scenario, clock=clock, **kw)
        tmp = tempfile.mkdtemp(dir=TMP_ROOT)
        self.addCleanup(shutil.rmtree, tmp, True)
        return rig, rig.runtime(acked_store(tmp), clock)

    def test_query_success_through_the_runtime_updates_the_status(self):
        rig, rt = self.rt("ok")
        self.assertEqual(rt.status.get(ROUTE).state, "unknown")
        res = rt.resolve(ROUTE).ask_fn(GOOD, wowdb=False, timeout=60)
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["lines"], ["가짜 agy 답"])
        self.assertEqual(rt.status.get(ROUTE).state, "logged_in")
        self.assertEqual(len(rig.rows("p")), 1)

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
        self.assertEqual(rig.rows(), [])
        st = rt.check(ROUTE)
        self.assertEqual(st.state, "logged_in")
        self.assertEqual(len(rig.rows("p")), 1)
        rt.providers_view()
        self.assertEqual(len(rig.rows("p")), 1)
        self.assertEqual(rt.providers_view()["routes"][2]["status"]["state"], "logged_in")

    def test_login_through_the_runtime_is_a_web_flow_and_settles_the_status(self):
        d = Path(tempfile.mkdtemp(dir=TMP_ROOT))
        self.addCleanup(shutil.rmtree, str(d), True)
        gate = d / "gate"
        opened = []
        rig, rt = self.rt("login_ok", extra=("--login-gate", str(gate)), terminal_fn=lambda argv, display=None: opened.append(display))
        self.addCleanup(gate.touch)
        self.assertEqual(rt.providers_view()["routes"][2]["login"], {"kind": "browser", "in_progress": False})
        out = rt.login(ROUTE)
        self.assertEqual((out["kind"], out["receive"], out["url"]), ("browser", "loopback", FAKE_LOGIN_URL))
        self.assertEqual(rt.status.get(ROUTE).state, "unknown")              # 터미널 흐름이 아니라 logging_in 으로 두지 않는다
        self.assertEqual(rt.providers_view()["routes"][2]["login"], {"kind": "browser", "in_progress": True})
        self.assertEqual(rt.login_state(ROUTE, out["login_id"]), {"state": "awaiting_browser", "url": FAKE_LOGIN_URL})
        with self.assertRaises(ConnectError) as cm:
            rt.login(ROUTE)
        self.assertEqual(cm.exception.code, "login_in_progress")
        with self.assertRaises(ConnectError) as cm:
            rt.logout(ROUTE)
        self.assertEqual(cm.exception.code, "not_implemented")
        with self.assertRaises(ConnectError) as cm:
            rt.login_code(ROUTE, out["login_id"], "x")
        self.assertEqual(cm.exception.code, "not_implemented")
        self.assertEqual(rig.rows("p"), [])
        gate.touch()
        self.assertTrue(wait_for(lambda: rt.login_state(ROUTE, out["login_id"])["state"] == "succeeded", 30.0))
        self.assertEqual(rt.status.get(ROUTE).state, "logged_in")             # 연결 확인 결과가 서비스의 상태 캐시에 들어갔다
        self.assertEqual(rt.providers_view()["routes"][2]["login"], {"kind": "browser", "in_progress": False})
        self.assertEqual(len(rig.rows("p")), 1)
        self.assertEqual(opened, [])

    def test_cancel_through_the_runtime(self):
        d = Path(tempfile.mkdtemp(dir=TMP_ROOT))
        self.addCleanup(shutil.rmtree, str(d), True)
        rig, rt = self.rt("login_ok", extra=("--login-gate", str(d / "gate")))
        out = rt.login(ROUTE)
        self.assertEqual(rt.login_cancel(ROUTE, out["login_id"]), {"state": "cancelled"})
        self.assertEqual(rt.providers_view()["routes"][2]["login"], {"kind": "browser", "in_progress": False})
        self.assertEqual(rt.status.get(ROUTE).state, "unknown")
        self.assertEqual(rig.rows("p"), [])
        with self.assertRaises(ConnectError) as cm:
            rt.login_state(ROUTE, "no-such-login")
        self.assertEqual(cm.exception.status, 404)

    def test_connect_check_is_still_the_only_model_call_besides_a_login_that_ended_well(self):
        rig, rt = self.rt("ok")
        rt.providers_view()
        self.assertEqual(rig.rows(), [])
        self.assertEqual(rt.check(ROUTE).state, "logged_in")
        self.assertEqual(len(rig.rows("p")), 1)


def connect_skip_salvage(res):
    return errors.skip_salvage(res)


class SelectionRefusedTest(unittest.TestCase):
    """GATE 행이 None 인 동안(유료 관문 전) 활성 경로로 고를 수 없다. 명시 경로(playground)는 된다(A-17)."""

    def test_gate_row_is_empty_and_the_route_is_not_selectable(self):
        self.assertIsNone(routes.GATE[ROUTE])
        r = routes.get(ROUTE)
        self.assertFalse(routes.selectable(r))
        self.assertIn(routes.BADGE_UNVERIFIED, routes.badges(r, False))
        self.assertFalse(r.hard_isolation)
        self.assertEqual((r.auth, r.provider, r.notice, r.cache_id), ("cli_web", "google", "transfer", "gemini_agy"))

    def test_select_is_refused_and_an_active_selection_does_not_run(self):
        tmp = tempfile.mkdtemp(dir=TMP_ROOT)
        self.addCleanup(shutil.rmtree, tmp, True)
        st = acked_store(tmp)
        rig = Rig(self, "ok")
        rt = rig.runtime(st)
        with self.assertRaises(GateRejected) as cm:
            rt.select(ROUTE, None, st.snapshot()["rev"])
        self.assertEqual(cm.exception.result.reason, "not_eligible")
        st.update(st.snapshot()["rev"], {"selection": {"route": ROUTE, "models": {}}})       # 손으로 고친 설정
        snap = rt.snapshot()
        self.assertEqual((snap.route.id, snap.gate.passed, snap.gate.reason), (ROUTE, False, "policy_blocked"))
        self.assertEqual(snap.ask_fn(GOOD)["error_kind"], "policy_blocked")
        self.assertEqual(rig.rows(), [])
        self.assertTrue(rt.resolve(ROUTE).gate.passed)             # 명시 경로(playground)는 관문 전에도 된다
        self.assertEqual(rt.providers_view()["setup"]["reason"], "not_eligible")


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
        self.assertEqual(sv.CACHE_SCHEMA, 2)
        parts = sv.service_name_sources((HERE / "wask" / "service.py").read_text(encoding="utf-8"))
        h = hashlib.sha256()
        for n in sorted(parts):
            h.update(n.encode() + b"\0" + (parts[n] or "-").encode() + b"\0")
        self.assertEqual(h.hexdigest()[:16], "5cda3634d7f72b34")
        self.assertEqual(sv.compute_cache_epoch(HERE.parent.parent, db_path=None, src_dir=HERE,
                                                wiki_dir=Path(tempfile.mkdtemp(dir=TMP_ROOT))), "8260843b4b69")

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
