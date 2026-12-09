"""claude.cli 상태·로그인·환경(docs/36e B2): 자식 환경 거부 목록, CLI 찾기, 상태 판정, 생성 래퍼, Job Object, 터미널, 가짜 CLI 시나리오(8.1).

python -X utf8 -m unittest test_connect_cli   (tools/wowf_ask 폴더에서. 실제 claude 를 부르지 않는다: 모든 CLI 는 testdata/fake_cli/fake_cli.py)
실제 터미널 창을 열지 않는다(열기 함수는 늘 가짜). 환경 변수 값은 가짜 센티널이고 어디에도 쓰지 않는다.
"""
import os as _os_agy
_os_agy.environ.setdefault("WASK_ENABLE_AGY", "1")   # agy 경로는 기본 꺼짐(routes.OPT_IN). 시험은 켠 상태에서 돈다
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
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import wask.claude_runner as cr  # noqa: E402
import wask.service as sv  # noqa: E402
from wask.connect import child_env, claude_cli_auth, cli_locate, errors, jobobj, spawn, terminal  # noqa: E402
from wask.connect.errors import ConnectError  # noqa: E402
from wask.connect.runtime import ConnectRuntime  # noqa: E402
from wask.connect.model_directory import ModelDirectory  # noqa: E402
from wask.connect.status import AuthContext, RouteStatus, StatusCache  # noqa: E402
from wask.executors.base import CancelToken  # noqa: E402
from wask.executors.claude_cli import ClaudeCliExecutor, join_reapers  # noqa: E402

FAKE = HERE / "testdata" / "fake_cli" / "fake_cli.py"
GOOD = {"intent": "hunt", "race": "Human", "faction": "Alliance", "class": "HUNTER", "level": 12, "locale": "koKR"}
SENTINEL = "sk-test-SENTINEL-not-a-real-key"
TMP_ROOT = os.environ.get("WASK_TEST_TMP") or None
WIN = os.name == "nt"


def fake_argv(scenario, *extra):
    return [sys.executable, str(FAKE), "--scenario", scenario, *extra]


def no_terminal(*a, **k):
    raise AssertionError("실제 터미널을 열면 안 된다")


def make(scenario="logged_in", *, env=None, extra=(), terminal_fn=no_terminal, custom=None):
    env = dict(os.environ if env is None else env)
    loc = cli_locate.CliLocator(cli_locate.CLAUDE, environ=env, custom=custom if custom is not None else fake_argv(scenario, *extra))
    sp = spawn.ChildSpawner(loc, environ=env)
    ctx = spawn.build_auth_context(environ=env, locator=loc, spawner=sp, terminal_fn=terminal_fn)
    return claude_cli_auth.ClaudeCliAuth(ctx), ctx


def keyed_env(**more):
    env = dict(os.environ)
    env["ANTHROPIC_API_KEY"] = SENTINEL
    env.update(more)
    return env


class ChildEnvTest(unittest.TestCase):
    def test_deny_list_removes_auth_vars_case_insensitively(self):
        base = {"PATH": "p", "anthropic_api_key": "x", "ANTHROPIC_AUTH_TOKEN": "x", "ANTHROPIC_BASE_URL": "u",
                "CLAUDE_CODE_OAUTH_TOKEN": "x", "OPENAI_API_KEY": "x", "Codex_Api_Key": "x", "GEMINI_API_KEY": "x",
                "GOOGLE_API_KEY": "x", "CLAUDE_CODE_USE_BEDROCK": "1", "AWS_BEARER_TOKEN_BEDROCK": "x",
                "CODEX_HOME": "h", "CLAUDE_CONFIG_DIR": "c", "MCP_TOOL_TIMEOUT": "18000"}
        ce = child_env.build(base, cli="claude")
        self.assertEqual(set(ce.env), {"PATH", "CODEX_HOME", "CLAUDE_CONFIG_DIR", "MCP_TOOL_TIMEOUT", "DISABLE_AUTOUPDATER"})   # claude 고정 값(자동 갱신 끔)
        self.assertEqual(ce.env["MCP_TOOL_TIMEOUT"], "18000")          # claude_env() 가 더한 값은 남는다
        self.assertIn("anthropic_api_key", ce.stripped)
        self.assertIn("CODEX_API_KEY".lower(), [n.lower() for n in ce.stripped])

    def test_feature_switches_with_similar_names_are_kept(self):
        env = child_env.build({"CLAUDE_CODE_USE_POWERSHELL_TOOL": "1", "CLAUDE_CODE_GIT_BASH_PATH": "x"}).env
        self.assertEqual(set(env), {"CLAUDE_CODE_USE_POWERSHELL_TOOL", "CLAUDE_CODE_GIT_BASH_PATH"})

    def test_names_only_and_never_values(self):
        names = child_env.denied_names({"ANTHROPIC_API_KEY": SENTINEL, "PATH": "x", "bad name!": "x", "OPENAI_API_KEY": "y"})
        self.assertEqual(names, ("ANTHROPIC_API_KEY", "OPENAI_API_KEY"))
        self.assertNotIn(SENTINEL, repr(child_env.build({"ANTHROPIC_API_KEY": SENTINEL}).stripped))

    def test_unsafe_names_are_not_reported(self):
        ce = child_env.build({"ANTHROPIC_X Y": "v", "ANTHROPIC_" + "A" * 80: "v"})
        self.assertEqual(ce.stripped, ())                  # 이름 모양이 안전하지 않으면 뺄 뿐 되돌려 주지 않는다
        self.assertEqual(ce.env, {})

    def test_allowlist_is_off_by_default_and_denies_on_top(self):
        base = {"PATH": "p", "FOO": "bar", "ANTHROPIC_API_KEY": "x", "CLAUDE_CONFIG_DIR": "c"}
        self.assertIn("FOO", child_env.build(base, cli="claude").env)                 # 허용 목록은 켜지 않았다
        self.assertFalse(any(child_env.ALLOWLIST_VERIFIED.values()))
        on = child_env.build(base, cli="claude", allowlist=True).env
        self.assertEqual(set(on), {"PATH", "CLAUDE_CONFIG_DIR", "DISABLE_AUTOUPDATER"})
        ce = child_env.build({"PROGRAMFILES(X86)": "y", "ANTHROPIC_API_KEY": "x"}, allowlist=True)
        self.assertEqual(set(ce.env), {"PROGRAMFILES(X86)"})

    def test_extra_cannot_inject_auth_vars(self):
        env = child_env.build({"PATH": "p"}, extra={"MCP_TOOL_TIMEOUT": "1", "ANTHROPIC_API_KEY": "x"}).env
        self.assertEqual(env, {"PATH": "p", "MCP_TOOL_TIMEOUT": "1"})

    def test_does_not_mutate_input(self):
        base = {"ANTHROPIC_API_KEY": "x", "PATH": "p"}
        child_env.build(base)
        self.assertEqual(base, {"ANTHROPIC_API_KEY": "x", "PATH": "p"})


class LocatorTest(unittest.TestCase):
    def test_parse_version(self):
        self.assertEqual(cli_locate.parse_version("2.1.337 (Claude Code)"), (2, 1, 337))
        self.assertEqual(cli_locate.parse_version("claude 10.20.30\n"), (10, 20, 30))
        self.assertIsNone(cli_locate.parse_version("v2.1"))
        self.assertIsNone(cli_locate.parse_version(None))
        self.assertEqual(cli_locate.version_str((2, 1, 337)), "2.1.337")

    def test_environment_without_path_never_falls_back_to_the_process_path(self):
        # 실제 shutil.which 로: 주입한 환경에 PATH 가 없으면 이 PC 에 설치된 CLI 를 찾아서는 안 된다(연결 계층 시험이 실제 CLI 를 부르지 않게)
        for env in ({}, {"PATH": ""}, {"UNRELATED": "x"}):
            self.assertIsNone(cli_locate.CliLocator(environ=env).find(), env)
            self.assertIsNone(spawn.build_auth_context(environ=env).locate.find(), env)

    def test_custom_path_wins_over_path_and_known_dirs(self):
        loc = cli_locate.CliLocator(environ={"PATH": "x", "USERPROFILE": "C:/u"}, custom=[sys.executable, "--scenario", "a"],
                                    which=lambda *a, **k: "C:/real/claude.exe", is_file=lambda p: True)
        got = loc.find()
        self.assertEqual((got.argv[0], got.source), (sys.executable, "custom"))
        self.assertEqual(got.argv[1:], ("--scenario", "a"))

    def test_custom_path_missing_means_not_installed_not_fallthrough(self):
        loc = cli_locate.CliLocator(environ={}, custom="C:/nope/claude.exe", which=lambda *a, **k: "C:/real/claude.exe",
                                    is_file=lambda p: False)
        self.assertIsNone(loc.find())

    def test_path_then_known_dirs(self):
        loc = cli_locate.CliLocator(environ={"PATH": "x", "USERPROFILE": "C:/u", "APPDATA": "C:/a"},
                                    which=lambda n, path=None: "C:/on/path/claude.EXE", is_file=lambda p: False)
        self.assertEqual((loc.find().argv, loc.find().source), (("C:/on/path/claude.EXE",), "path"))
        want = os.path.join(str(Path("C:/u") / ".local" / "bin"), "claude.exe")
        loc = cli_locate.CliLocator(environ={"USERPROFILE": "C:/u", "APPDATA": "C:/a"}, which=lambda *a, **k: None,
                                    is_file=lambda p: p == want)
        self.assertEqual((loc.find().argv, loc.find().source), ((want,), "known"))
        loc = cli_locate.CliLocator(environ={}, which=lambda *a, **k: None, is_file=lambda p: False)
        self.assertIsNone(loc.find())

    def test_custom_from_callable_settings(self):
        box = {"v": None}
        loc = cli_locate.CliLocator(environ={}, custom=lambda: box["v"], which=lambda *a, **k: None, is_file=lambda p: True)
        self.assertIsNone(loc.find())
        box["v"] = "C:/x/claude.exe"
        self.assertEqual(loc.find().argv, ("C:/x/claude.exe",))
        box["v"] = {"bad": 1}
        self.assertIsNone(loc.find())

    def test_inspect_versions(self):
        loc = cli_locate.CliLocator(environ={}, custom="x.exe", which=lambda *a, **k: None, is_file=lambda p: True)

        def probe_with(text, rc=0):
            return lambda located, args: spawn.Probe(rc, text)
        self.assertEqual(loc.inspect(probe_with("2.1.318 (Claude Code)")).state, "ok")
        self.assertEqual(loc.inspect(probe_with("2.1.317 (Claude Code)")).state, "version_unsupported")
        hi = loc.inspect(probe_with("2.1.338 (Claude Code)"))
        self.assertEqual((hi.state, hi.above_tested, hi.version), ("ok", True, "2.1.338"))
        self.assertFalse(loc.inspect(probe_with("2.1.337 (Claude Code)")).above_tested)
        self.assertEqual(loc.inspect(probe_with("garbage")).state, "unknown")
        self.assertEqual(loc.inspect(probe_with("2.1.400", rc=1)).state, "unknown")
        self.assertEqual(cli_locate.CLAUDE.min_version, (2, 1, 318))


class ParseStatusTest(unittest.TestCase):
    NOW = 1_800_000_000

    def p(self, rc, doc, now=None):
        return claude_cli_auth.parse_status(rc, doc if isinstance(doc, str) else json.dumps(doc), now or self.NOW)

    def test_table(self):
        n = self.NOW
        self.assertEqual(self.p(1, {"authMethod": "none"}), ("logged_out", None))
        self.assertEqual(self.p(1, {}), ("logged_out", None))
        self.assertEqual(self.p(0, {"authMethod": "none"}), ("logged_out", None))
        self.assertEqual(self.p(0, {"authMethod": "claude.ai"}), ("logged_in", None))
        self.assertEqual(self.p(0, {"authMethod": "claude.ai", "loginExpiresAt": n + 40 * 86400}), ("logged_in", n + 40 * 86400))
        self.assertEqual(self.p(0, {"authMethod": "claude.ai", "loginExpiresAt": n + 2 * 86400})[0], "expiring")
        self.assertEqual(self.p(0, {"authMethod": "claude.ai", "loginExpiresAt": n + 3 * 86400})[0], "expiring")
        self.assertEqual(self.p(0, {"authMethod": "claude.ai", "loginExpiresAt": n + 3 * 86400 + 1})[0], "logged_in")
        self.assertEqual(self.p(0, {"authMethod": "claude.ai", "loginExpiresAt": n - 1})[0], "expired")
        for m in ("api_key", "api_key_helper", "oauth_token", "third_party"):
            self.assertEqual(self.p(0, {"authMethod": m}), ("policy_blocked", None), m)
        self.assertEqual(self.p(0, {"authMethod": "something_new"})[0], "unknown")
        self.assertEqual(self.p(0, {"loginExpiresAt": 1})[0], "unknown")

    def test_unparseable_and_odd_exit_codes_are_unknown(self):
        self.assertEqual(self.p(0, "not json")[0], "unknown")
        self.assertEqual(self.p(0, "")[0], "unknown")
        self.assertEqual(self.p(0, "[1,2]")[0], "unknown")
        self.assertEqual(self.p(1, "boom")[0], "unknown")             # 종료 코드 1 이어도 JSON 이 아니면 로그아웃으로 단정하지 않는다
        self.assertEqual(self.p(2, {"authMethod": "claude.ai"})[0], "unknown")
        self.assertEqual(self.p(None, {"authMethod": "claude.ai"})[0], "unknown")
        self.assertEqual(self.p(1, {"authMethod": "claude.ai"})[0], "unknown")
        self.assertEqual(self.p(0, {"authMethod": "x" * 99})[0], "unknown")

    def test_expiry_formats(self):
        n = self.NOW + 40 * 86400
        ex = claude_cli_auth.parse_expiry
        self.assertEqual(ex(n), n)
        self.assertEqual(ex(n * 1000), n)
        self.assertEqual(ex(str(n)), n)
        self.assertEqual(ex("2027-01-15T00:00:00Z"), 1799971200)
        self.assertEqual(ex("2027-01-15T09:00:00+09:00"), ex("2027-01-15T00:00:00Z"))
        self.assertEqual(ex("2027-01-15T00:00:00"), ex("2027-01-15T00:00:00Z"))      # 시간대 없음은 UTC 로 본다
        for bad in (None, True, "soon", "", -5, float("nan"), {}, [], "2027-13-45"):
            self.assertIsNone(ex(bad), bad)


class FakeCliStatusTest(unittest.TestCase):
    """가짜 CLI 시나리오(36e 8.1). 실제 자식 프로세스(가짜 CLI)를 상태 명령으로 돌린다."""

    def st(self, scenario, **kw):
        a, ctx = make(scenario, **kw)
        return a.status()

    def test_logged_out(self):
        s = self.st("logged_out")
        self.assertEqual((s.state, s.version, s.expires_at), ("logged_out", "2.1.337", None))

    def test_logged_in_with_expiry(self):
        s = self.st("logged_in")
        self.assertEqual(s.state, "logged_in")
        self.assertAlmostEqual((s.expires_at - time.time()) / 86400, 40, delta=0.1)

    def test_expiring_and_expired(self):
        self.assertEqual(self.st("expiring").state, "expiring")
        self.assertEqual(self.st("expired").state, "expired")

    def test_expiry_number_formats_from_the_cli(self):
        for scen in ("expires_epoch_s", "expires_epoch_ms"):
            s = self.st(scen)
            self.assertEqual(s.state, "logged_in", scen)
            self.assertAlmostEqual((s.expires_at - time.time()) / 86400, 40, delta=0.1)

    def test_api_key_method_is_policy_blocked(self):
        self.assertEqual(self.st("api_key").state, "policy_blocked")

    def test_env_key_is_removed_for_the_child_and_only_the_name_is_reported(self):
        s = self.st("env_key", env=keyed_env())
        self.assertEqual(s.state, "logged_in")                       # 자식 환경에 키가 없어서 구독 로그인으로 보인다
        self.assertIn("ANTHROPIC_API_KEY", s.env_keys)
        self.assertNotIn(SENTINEL, json.dumps(s.view()))
        self.assertNotIn(SENTINEL, repr(s))

    def test_env_key_scenario_would_be_blocked_without_the_deny_list(self):
        # 가짜 CLI 는 환경에 키가 있으면 api_key 로 답한다. 거부 목록이 없으면 이 시험이 policy_blocked 가 된다(변이 시험의 근거)
        a, ctx = make("env_key", env=keyed_env())
        with mock.patch.object(child_env, "is_auth_var", lambda name: False):
            self.assertEqual(a.status().state, "policy_blocked")

    def test_status_commands_succeed_in_the_allowlist_environment(self):
        # 36b 7: 허용 목록은 "그 환경에서 --version 과 상태 명령이 성공한다"를 확인한 뒤에 켠다. 가짜 CLI 로 그 확인을 한다(코드의 켬 표시는 False 그대로)
        self.assertFalse(child_env.ALLOWLIST_VERIFIED["claude"])
        a, ctx = make("env_key", env=keyed_env(UNRELATED_SETTING="x"))
        with mock.patch.dict(child_env.ALLOWLIST_VERIFIED, {"claude": True}):
            s = a.status()
            seen = child_env.build(ctx.environ, cli="claude").env
        self.assertEqual((s.state, s.version), ("logged_in", "2.1.337"))
        self.assertNotIn("UNRELATED_SETTING", seen)          # 허용 목록이 실제로 적용됐다
        self.assertNotIn("ANTHROPIC_API_KEY", seen)
        self.assertFalse(child_env.ALLOWLIST_VERIFIED["claude"])

    def test_version_low_blocks_and_version_high_only_warns(self):
        s = self.st("version_low")
        self.assertEqual((s.state, s.version), ("version_unsupported", "2.1.100"))
        s = self.st("version_high")
        self.assertEqual((s.state, s.version), ("logged_in", "2.9.0"))
        if "notes" in RouteStatus.__dataclass_fields__:
            self.assertEqual(s.notes, ("version_above_tested",))

    def test_not_installed(self):
        a, ctx = make(custom=["C:/definitely/not/here/claude.exe"])
        s = a.status()
        self.assertEqual(s.state, "not_installed")
        self.assertIsNone(s.version)

    def test_garbage_is_unknown_and_nothing_leaks(self):
        s = self.st("status_garbage")
        self.assertEqual(s.state, "unknown")
        text = repr(s) + json.dumps(s.view())
        for leak in ("example.com", "SECRETNAME", "not json"):
            self.assertNotIn(leak, text)
        self.assertEqual(self.st("unknown_method").state, "unknown")

    def test_logged_in_output_fields_are_never_kept(self):
        s = self.st("logged_in")
        text = repr(s) + json.dumps(s.view())
        for leak in ("someone@", "SECRETNAME", "configDirectory", "email"):
            self.assertNotIn(leak, text)

    def test_slow_status_command_times_out_to_unknown(self):
        a, ctx = make("status_slow")
        t = time.time()
        with mock.patch.object(spawn, "PROBE_TIMEOUT_S", 1.0):
            s = a.status()
        self.assertEqual(s.state, "unknown")
        self.assertLess(time.time() - t, 20)

    def test_context_without_wiring_does_not_spawn(self):
        a = claude_cli_auth.ClaudeCliAuth(AuthContext(environ={}))
        self.assertEqual(a.status().state, "unknown")
        with self.assertRaises(ConnectError) as cm:
            a.login()
        self.assertEqual(cm.exception.code, "not_implemented")

    def test_status_cache_integration(self):
        a, ctx = make("logged_in")
        c = StatusCache()
        self.assertEqual(c.check("claude.cli", a).state, "logged_in")
        self.assertEqual(c.get("claude.cli").state, "logged_in")


class LoginLogoutTest(unittest.TestCase):
    """로그인은 웹(창 없는 `claude auth login --claudeai`), 로그아웃은 창 없는 `claude auth logout`. 터미널은 어느 쪽에서도 열지 않는다(상세 흐름은 test_claude_login)."""

    def test_login_is_a_windowless_child_with_constant_args_and_never_opens_a_terminal(self):
        seen = {}
        real = spawn.ChildSpawner.popen

        def spy(self_, cmd, **kw):
            seen.update(kw, cmd=list(cmd), popen_cls=self_._popen_cls)
            return real(self_, cmd, **kw)
        a, ctx = make("login_ok", terminal_fn=no_terminal)
        with mock.patch.object(spawn.ChildSpawner, "popen", spy):
            out = a.login()
        self.addCleanup(lambda: a._flow.done.wait(10))
        self.assertEqual((out["kind"], out["receive"]), ("browser", "loopback"))
        self.assertNotIn("command", out)
        self.assertEqual(seen["cmd"], ["claude", "auth", "login", "--claudeai"])
        self.assertIs(seen["stdin"], subprocess.DEVNULL)
        self.assertIs(seen["popen_cls"], subprocess.Popen)                  # 잡 오브젝트 없음
        self.assertTrue(seen["creationflags"] & jobobj.CREATE_NO_WINDOW)
        self.assertTrue(a.in_progress())

    def test_logout_runs_the_short_command_directly(self):
        calls = []
        real = spawn.ChildSpawner.probe

        def spy(self_, located, args, timeout=None):
            calls.append(tuple(args))
            return real(self_, located, args, timeout)
        a, ctx = make("logged_in", terminal_fn=no_terminal)
        with mock.patch.object(spawn.ChildSpawner, "probe", spy):
            self.assertEqual(a.logout(), {"kind": "cli"})
        self.assertEqual(calls, [("auth", "logout")])
        self.assertFalse(a.in_progress())

    def test_logout_failure_is_a_502_and_not_installed_is_409(self):
        a, ctx = make("logout_fail", terminal_fn=no_terminal)
        with self.assertRaises(ConnectError) as cm:
            a.logout()
        self.assertEqual((cm.exception.status, cm.exception.code), (502, "logout_failed"))
        a, ctx = make(custom=["C:/nope/claude.exe"], terminal_fn=no_terminal)
        for fn in (a.login, a.logout):
            with self.assertRaises(ConnectError) as cm:
                fn()
            self.assertEqual((cm.exception.status, cm.exception.code), (409, "not_installed"))

    def test_logout_during_a_login_is_refused(self):
        a, ctx = make("login_hang", terminal_fn=no_terminal)
        a.url_wait_s = 0.5
        out = a.login()
        self.addCleanup(lambda: a.login_cancel(out["login_id"]))
        with self.assertRaises(ConnectError) as cm:
            a.logout()
        self.assertEqual((cm.exception.status, cm.exception.code), (409, "login_in_progress"))


class FailureRecheckTest(unittest.TestCase):
    def fail_result(self, scenario):
        a, ctx = make(scenario)
        with tempfile.TemporaryDirectory(dir=TMP_ROOT) as d, mock.patch.dict(os.environ, {"LOCALAPPDATA": d}):
            res = cr.ask(GOOD, on_event=lambda e: None, popen=ctx.spawn.popen)
        return a, ctx, res

    def test_should_recheck_only_unclassified_exit_failures(self):
        s = claude_cli_auth.ClaudeCliAuth.should_recheck
        self.assertTrue(s({"ok": False, "error": "no result (exit 1) boom"}))
        self.assertTrue(s({"ok": False, "error": "exit 2: boom"}))
        self.assertFalse(s({"ok": False, "error": "timeout"}))
        self.assertFalse(s({"ok": False, "error": "stalled"}))
        self.assertFalse(s({"ok": False, "error": "exit 1", "error_kind": "auth_required"}))
        self.assertFalse(s({"ok": True, "error": "exit 1"}))
        self.assertFalse(s(None))

    def test_classify_table(self):
        c = claude_cli_auth.ClaudeCliAuth.classify_failure
        self.assertEqual(c({}, RouteStatus("logged_out")), {"error_kind": "auth_required"})
        self.assertEqual(c({}, RouteStatus("expired")), {"error_kind": "auth_required"})
        self.assertEqual(c({}, RouteStatus("policy_blocked")), {"error_kind": "policy_blocked"})
        self.assertEqual(c({}, RouteStatus("logged_in")), {"hint": "bare_default_suspected"})
        self.assertEqual(c({}, RouteStatus("expiring")), {"hint": "bare_default_suspected"})
        self.assertEqual(c({}, RouteStatus("unknown")), {})
        self.assertEqual(c({}, RouteStatus("not_installed")), {})

    def test_rate_limit_scenario_stays_an_unknown_run_error_and_salvage_runs(self):
        a, ctx, res = self.fail_result("rate_limit")
        self.assertFalse(res["ok"])
        self.assertTrue(a.should_recheck(res), res.get("error"))
        st = StatusCache().check("claude.cli", a)             # 상태 캐시를 거쳐 다시 확인한다(runtime 의 호출 모양)
        self.assertEqual(st.state, "logged_in")
        res.update(a.classify_failure(res, st))
        self.assertNotIn("error_kind", res)
        self.assertEqual(res["hint"], "bare_default_suspected")
        self.assertFalse(errors.skip_salvage(res))

    def test_auth_fail_scenario_becomes_auth_required_and_skips_salvage(self):
        a, ctx, res = self.fail_result("auth_fail")
        self.assertTrue(a.should_recheck(res))
        st = StatusCache().check("claude.cli", a)
        self.assertEqual(st.state, "logged_out")
        res.update(a.classify_failure(res, st))
        self.assertEqual(res["error_kind"], errors.AUTH_REQUIRED)
        self.assertTrue(errors.skip_salvage(res))


class SpawnTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=TMP_ROOT)
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        p = mock.patch.dict(os.environ, {"LOCALAPPDATA": str(self.dir)})
        p.start()
        self.addCleanup(p.stop)

    def rec(self, name="rec.json"):
        return self.dir / name

    def test_rewrites_only_the_exact_cli_name_and_replaces_env(self):
        seen = []

        class FakePopen:
            def __init__(self, cmd, **kw):
                seen.append((cmd, kw))
        loc = cli_locate.CliLocator(environ={}, custom=[sys.executable, "--x"], is_file=lambda p: True)
        sp = spawn.ChildSpawner(loc, environ={"PATH": "p", "ANTHROPIC_API_KEY": "k"}, popen_cls=FakePopen)
        sp.popen(["claude", "-p", "hi"], cwd="c", env={"A": "1", "ANTHROPIC_AUTH_TOKEN": "t", "MCP_TOOL_TIMEOUT": "18000"})
        sp.popen([sys.executable, "-p"], env=None)
        sp.popen(["other", "claude"])
        sp.popen("python -c pass", env={})                  # 벤더 이름이 없는 문자열 명령은 건드리지 않는다
        for refused in (["claude.exe", "-p"], "claude -p hi"):      # 벤더 이름의 다른 파일·문자열 명령은 거부한다(VendorNameRefusalTest)
            with self.assertRaises(spawn.SpawnRefused):
                sp.popen(refused, env={})
        (c0, k0), (c1, k1), (c2, k2), (c3, k3) = seen
        self.assertEqual(c0, [sys.executable, "--x", "-p", "hi"])
        self.assertEqual(k0["cwd"], "c")
        self.assertEqual(k0["env"], {"A": "1", "MCP_TOOL_TIMEOUT": "18000", "DISABLE_AUTOUPDATER": "1"})
        self.assertEqual(c1, [sys.executable, "-p"])
        self.assertEqual(k1["env"], {"PATH": "p", "DISABLE_AUTOUPDATER": "1"})          # env 를 주지 않으면 서비스 환경에서 뺀다
        self.assertEqual(c2, ["other", "claude"])
        self.assertEqual(c3, "python -c pass")
        for _, kw in seen:
            self.assertNotIn("stdin", kw)
            self.assertNotIn("creationflags", kw)           # 질의 경로는 환경·경로·job 만 바꾼다

    def test_locator_miss_raises_file_not_found_and_never_reaches_the_os(self):
        reached = []

        class Boom:
            def __init__(self, *a, **k):
                reached.append(a)
        loc = cli_locate.CliLocator(environ={"PATH": ""}, which=lambda *a, **k: None, is_file=lambda p: False)
        sp = spawn.ChildSpawner(loc, environ={}, popen_cls=Boom)     # 이름만 남기면 운영체제가 이 프로세스의 PATH 로 실제 claude 를 찾는다
        with self.assertRaises(FileNotFoundError):
            sp.popen(["claude", "-p", "x"])
        res = cr.ask(GOOD, on_event=lambda e: None, popen=sp.popen)
        self.assertEqual(res["error"], "claude CLI not found")
        self.assertEqual(errors.classify(res), errors.CLI_MISSING)
        res = cr.ask(GOOD, runner=sp.run)
        self.assertEqual(res["error"], "claude CLI not found")
        self.assertEqual(reached, [])

    def test_stream_path_runs_the_fake_cli_with_a_clean_env(self):
        rec = self.rec()
        a, ctx = make("logged_in", env=keyed_env(**{"anthropic_auth_token": SENTINEL, "OPENAI_API_KEY": SENTINEL}),
                      extra=("--record", str(rec)))
        # 실행기는 claude_env()(이 프로세스의 환경 복사본)를 env= 로 넘긴다: 인증 변수가 거기에 있어도 자식에게 가면 안 된다
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": SENTINEL, "OPENAI_API_KEY": SENTINEL, "ANTHROPIC_AUTH_TOKEN": SENTINEL}):
            res = cr.ask(GOOD, on_event=lambda e: None, popen=ctx.spawn.popen)
        join_reapers(10)
        self.assertTrue(res["ok"], res)
        got = json.loads(rec.read_text(encoding="utf-8"))
        names = {n.upper() for n in got["env_names"]}
        self.assertFalse({"ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "OPENAI_API_KEY"} & names)
        self.assertEqual(got["mcp_tool_timeout"], str(cr.MCP_TOOL_TIMEOUT_MS))   # claude_env() 가 정한 값은 그대로
        self.assertEqual(got["args"][0], "-p")
        self.assertIn("PATH", names)

    def test_runner_path_runs_the_fake_cli_with_a_clean_env(self):
        rec = self.rec()
        a, ctx = make("logged_in", env=keyed_env(), extra=("--record", str(rec)))
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": SENTINEL}):
            res = cr.ask(GOOD, runner=ctx.spawn.run)
        self.assertTrue(res["ok"], res)
        names = {n.upper() for n in json.loads(rec.read_text(encoding="utf-8"))["env_names"]}
        self.assertNotIn("ANTHROPIC_API_KEY", names)

    def test_run_has_subprocess_run_semantics(self):
        loc = cli_locate.CliLocator(environ={}, custom=sys.executable)
        sp = spawn.ChildSpawner(loc, environ=dict(os.environ))
        cp = sp.run([sys.executable, "-c", "print('hi'); import sys; sys.exit(3)"], capture_output=True, text=True, timeout=30)
        self.assertEqual((cp.returncode, cp.stdout.strip()), (3, "hi"))
        with self.assertRaises(subprocess.CalledProcessError):
            sp.run([sys.executable, "-c", "import sys; sys.exit(2)"], check=True, timeout=30)
        t = time.time()
        with self.assertRaises(subprocess.TimeoutExpired):
            sp.run([sys.executable, "-c", "import time; time.sleep(60)"], capture_output=True, timeout=0.7)
        self.assertLess(time.time() - t, 15)

    def test_probe_is_windowless_has_no_stdin_and_reports_error_class_only(self):
        seen = []

        class FakePopen:
            def __init__(self, cmd, **kw):
                seen.append(kw)
                raise OSError("secret path C:/Users/NAME")
        loc = cli_locate.CliLocator(environ={}, custom=[sys.executable])
        sp = spawn.ChildSpawner(loc, environ={"PATH": "p", "ANTHROPIC_API_KEY": "k"}, popen_cls=FakePopen)
        pr = sp.probe(loc.find(), ("auth", "status"))
        self.assertEqual((pr.returncode, pr.error, pr.stdout), (None, "OSError", ""))
        kw = seen[0]
        self.assertEqual(kw["creationflags"], jobobj.CREATE_NO_WINDOW)
        self.assertEqual(kw["stdin"], subprocess.DEVNULL)
        self.assertEqual(kw["env"], {"PATH": "p", "DISABLE_AUTOUPDATER": "1"})


@unittest.skipUnless(WIN, "Job Object 는 Windows 전용")
class JobObjectTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=TMP_ROOT)
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def wait_for(self, pred, timeout=15.0):
        end = time.time() + timeout
        while time.time() < end:
            if pred():
                return True
            time.sleep(0.05)
        return False

    def run_cancelled_grandchild(self):
        """실제 실행기 + 취소 토큰 경로. 가짜 CLI(grandchild)가 손자를 띄운 뒤 취소한다. 돌려주는 값: (손자 pid, 자식 pid, 실행기 결과, 스레드 종료 여부)."""
        pidfile = self.dir / "pids.json"
        a, ctx = make("grandchild", extra=("--pidfile", str(pidfile)))
        req = cr.build_request("hi", tier="deep", wowdb=False)
        req = dataclasses.replace(req, workdir=self.dir)
        cancel, out = CancelToken(), {}
        ex = ClaudeCliExecutor(popen=ctx.spawn.popen, early_return=False)

        def work():
            out["res"] = ex.run(req, lambda e: None, cancel)
        th = threading.Thread(target=work, daemon=True)
        th.start()
        self.assertTrue(self.wait_for(pidfile.exists), "가짜 CLI 가 손자를 띄우지 않았다")
        time.sleep(0.2)
        pids = json.loads(pidfile.read_text(encoding="utf-8"))
        cancel.cancel("test")
        th.join(15)
        return pids, out.get("res"), not th.is_alive()

    def kill_quietly(self, pids):
        for pid in pids.values():
            if jobobj.pid_alive(pid):
                subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, creationflags=jobobj.CREATE_NO_WINDOW)

    def test_cancel_kills_the_grandchild_through_the_job_alone(self):
        called = []
        with mock.patch.object(jobobj, "taskkill_tree", lambda pid: called.append(pid)):
            pids, res, finished = self.run_cancelled_grandchild()
        try:
            self.assertTrue(finished, "취소했는데 실행기가 끝나지 않았다(손자가 파이프를 잡고 있다)")
            self.assertEqual(res.end, "cancelled")
            self.assertEqual(called, [], "job 이 있는데 taskkill 로 내려갔다")
            self.assertTrue(self.wait_for(lambda: not jobobj.pid_alive(pids["grandchild"]), 10), "손자 프로세스가 남았다")
            self.assertFalse(jobobj.pid_alive(pids["child"]))
        finally:
            self.kill_quietly(pids)

    def test_falls_back_to_taskkill_when_the_process_cannot_join_a_job(self):
        with mock.patch.object(jobobj.Job, "assign", lambda self, pid: False):
            pids, res, finished = self.run_cancelled_grandchild()
        try:
            self.assertTrue(finished)
            self.assertTrue(self.wait_for(lambda: not jobobj.pid_alive(pids["grandchild"]), 10), "taskkill 대체가 손자를 남겼다")
        finally:
            self.kill_quietly(pids)

    def test_job_stays_open_while_running_and_closes_after_exit(self):
        loc = cli_locate.CliLocator(environ={}, custom=sys.executable)
        sp = spawn.ChildSpawner(loc, environ=dict(os.environ))
        p = sp.popen([sys.executable, "-c", "import time; time.sleep(1.5)"])
        self.assertIsNotNone(p.job)
        self.assertIsNone(p.poll())
        self.assertIsNotNone(p.job)                    # 끝난 것을 보기 전에는 닫지 않는다(결과를 받고 먼저 돌아온 실행기가 살아 있는 CLI 를 죽이면 안 된다)
        self.assertEqual(p.job.active_count(), 1)
        p.wait()
        self.assertIsNone(p.job)

    def test_leftover_grandchild_dies_when_the_parent_has_exited(self):
        pidfile = self.dir / "gc.txt"
        code = ("import subprocess,sys; g=subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)'], "
                f"stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); open(r'{pidfile}','w').write(str(g.pid))")
        loc = cli_locate.CliLocator(environ={}, custom=sys.executable)
        sp = spawn.ChildSpawner(loc, environ=dict(os.environ))
        p = sp.popen([sys.executable, "-c", code])
        p.wait()
        gpid = int(pidfile.read_text())
        try:
            self.assertTrue(self.wait_for(lambda: not jobobj.pid_alive(gpid), 10), "부모가 끝난 뒤 손자가 남았다")
        finally:
            if jobobj.pid_alive(gpid):
                subprocess.run(["taskkill", "/PID", str(gpid), "/F"], capture_output=True, creationflags=jobobj.CREATE_NO_WINDOW)

    def test_kill_of_an_exited_process_touches_nothing(self):
        called = []
        loc = cli_locate.CliLocator(environ={}, custom=sys.executable)
        sp = spawn.ChildSpawner(loc, environ=dict(os.environ))
        p = sp.popen([sys.executable, "-c", "pass"])
        p.wait()
        with mock.patch.object(jobobj, "taskkill_tree", lambda pid: called.append(pid)):
            p.kill()
            p.terminate()
        self.assertEqual(called, [])

    def test_pid_alive_helper(self):
        self.assertTrue(jobobj.pid_alive(os.getpid()))
        self.assertFalse(jobobj.pid_alive(0))
        self.assertFalse(jobobj.pid_alive(-1))


class TerminalTest(unittest.TestCase):
    EXE = "C:\\Users\\tester\\.local\\bin\\claude.exe"

    def opener(self, wt=None, fail_flags=()):
        calls = []

        def popen(cmd, **kw):
            calls.append((cmd, kw))
            if kw["creationflags"] & jobobj.CREATE_BREAKAWAY_FROM_JOB and "breakaway" in fail_flags:
                raise PermissionError("breakaway denied")
        return calls, popen, (lambda name: wt if name in ("wt.exe",) else None)

    @unittest.skipUnless(WIN, "Windows 전용")
    def test_wt_when_present_and_no_spaces(self):
        calls, popen, which = self.opener(wt="C:\\wt.exe")
        shown = terminal.open_terminal((self.EXE, "auth", "login"), "claude auth login", environ={"PATH": "p", "ANTHROPIC_API_KEY": "k"},
                                       which=which, popen=popen)
        self.assertEqual(shown, "claude auth login")
        cmd, kw = calls[0]
        self.assertEqual(cmd, ["C:\\wt.exe", "cmd.exe", "/d", "/k", self.EXE, "auth", "login"])
        self.assertEqual(kw["env"], {"PATH": "p", "DISABLE_AUTOUPDATER": "1"})     # claude 터미널도 자동 갱신을 끈다
        self.assertTrue(kw["creationflags"] & jobobj.CREATE_BREAKAWAY_FROM_JOB)

    @unittest.skipUnless(WIN, "Windows 전용")
    def test_cmd_start_when_no_wt_or_path_has_spaces(self):
        spaced = "C:\\Users\\홍 길동\\.local\\bin\\claude.exe"
        for wt, exe in ((None, self.EXE), ("C:\\wt.exe", spaced)):
            calls, popen, which = self.opener(wt=wt)
            terminal.open_terminal((exe, "auth", "login"), "claude auth login", environ={}, which=which, popen=popen)
            cmd, kw = calls[0]
            self.assertEqual(cmd, f'cmd.exe /d /c start "" cmd.exe /d /k ""{exe}" auth login"')
            self.assertTrue(kw["creationflags"] & jobobj.CREATE_NO_WINDOW)

    @unittest.skipUnless(WIN, "Windows 전용")
    def test_breakaway_denied_retries_without_the_flag(self):
        calls, popen, which = self.opener(fail_flags=("breakaway",))
        terminal.open_terminal((self.EXE, "auth", "login"), "x", environ={}, which=which, popen=popen)
        self.assertEqual(len(calls), 2)
        self.assertTrue(calls[0][1]["creationflags"] & jobobj.CREATE_BREAKAWAY_FROM_JOB)
        self.assertFalse(calls[1][1]["creationflags"] & jobobj.CREATE_BREAKAWAY_FROM_JOB)

    def test_unavailable_when_cannot_open_or_unsafe(self):
        def always_fail(cmd, **kw):
            raise OSError("no")
        for argv in ((self.EXE, "auth", "login"), ("C:\\a&b\\claude.exe", "auth", "login"), ("C:\\a\\claude.exe", "auth;login"),
                     ("C:\\a\\100%\\claude.exe", "auth"), ("C:\\a\"b\\claude.exe", "auth"), ("", "auth"), ("C:\\a\\c.exe", "a b")):
            with self.subTest(argv=argv):
                with self.assertRaises(ConnectError) as cm:
                    terminal.open_terminal(argv, "claude auth login", environ={}, which=lambda n: None, popen=always_fail)
                self.assertEqual((cm.exception.status, cm.exception.code, cm.exception.extra), (501, "terminal_unavailable", {"command": "claude auth login"}))

    @unittest.skipUnless(WIN, "Windows 전용")
    def test_inner_quoting_runs_through_real_cmd_with_a_spaced_path(self):
        with tempfile.TemporaryDirectory(dir=TMP_ROOT) as d:
            sub = Path(d) / "dir with space (x86)"
            sub.mkdir()
            out = Path(d) / "out.txt"
            bat = sub / "tool.bat"
            bat.write_text(f'@echo off\r\necho %1 %2 > "{out}"\r\n', encoding="ascii")
            line = terminal.inner_cmdline((str(bat), "auth", "login"), keep=False)
            self.assertTrue(line.startswith('cmd.exe /d /c ""'))
            subprocess.run(line, creationflags=jobobj.CREATE_NO_WINDOW, timeout=30, stdin=subprocess.DEVNULL, capture_output=True)
            self.assertEqual(out.read_text().split(), ["auth", "login"])
            self.assertTrue(terminal.safe_exe_path(str(bat)))


class RuntimeWiringTest(unittest.TestCase):
    """runtime 이 build_auth_context 로 만든 컨텍스트를 쓰면 질의 경로와 상태 경로가 모두 거부 목록과 job 을 지난다."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=TMP_ROOT)
        self.addCleanup(self.tmp.cleanup)
        p = mock.patch.dict(os.environ, {"LOCALAPPDATA": self.tmp.name})
        p.start()
        self.addCleanup(p.stop)

    def runtime(self, scenario, env=None, extra=()):
        a, ctx = make(scenario, env=env, extra=extra)
        return ConnectRuntime(None, None, cache_route=sv.cache_route, environ=ctx.environ, auth_context=ctx, model_dir=ModelDirectory(None)), ctx

    def test_spawn_kw_is_filled_from_the_built_context(self):
        rt, ctx = self.runtime("logged_in")
        kw = rt.spawn_kw()
        self.assertEqual(set(kw), {"popen", "runner"})
        self.assertIsNotNone(ctx.locate)
        self.assertIsNotNone(ctx.spawn)
        self.assertTrue(callable(ctx.terminal))

    def test_default_built_context_has_all_three_parts(self):
        ctx = spawn.build_auth_context(environ={"PATH": ""})
        self.assertIsNotNone(ctx.locate)
        self.assertIsInstance(ctx.spawn, spawn.ChildSpawner)
        self.assertTrue(callable(ctx.terminal))
        self.assertEqual(set(ctx.spawn.runner_kw()), {"popen", "runner"})

    def test_check_and_providers_view_through_the_runtime(self):
        rt, ctx = self.runtime("env_key", env=keyed_env())
        st = rt.check("claude.cli")
        self.assertEqual(st.state, "logged_in")
        card = [r for r in rt.providers_view()["routes"] if r["id"] == "claude.cli"][0]
        self.assertEqual(card["status"]["state"], "logged_in")
        self.assertEqual(card["status"]["env_keys"], ["ANTHROPIC_API_KEY"])
        self.assertNotIn(SENTINEL, json.dumps(rt.providers_view()))

    def test_login_through_the_runtime_is_a_web_flow_started_once(self):
        a, ctx = make("login_hang", terminal_fn=no_terminal)
        rt = ConnectRuntime(None, None, cache_route=sv.cache_route, environ=ctx.environ, auth_context=ctx, model_dir=ModelDirectory(None))
        card = lambda: [r for r in rt.providers_view()["routes"] if r["id"] == "claude.cli"][0]   # noqa: E731
        self.assertEqual(card()["login"]["kind"], "browser")
        auth = rt.auth("claude.cli")
        auth.url_wait_s = 0.5
        out = rt.login("claude.cli")
        self.addCleanup(lambda: rt.login_cancel("claude.cli", out["login_id"]))
        self.assertEqual(out["kind"], "browser")
        self.assertTrue(card()["login"]["in_progress"])
        with self.assertRaises(ConnectError) as cm:
            rt.login("claude.cli")
        self.assertEqual(cm.exception.code, "login_in_progress")
        self.assertNotEqual(rt.status.get("claude.cli").state, "logging_in")      # 터미널 방식의 임시 상태를 쓰지 않는다

    def test_query_through_the_runtime_ask_function_uses_the_wrapper(self):
        rec = Path(self.tmp.name) / "rec.json"
        rt, ctx = self.runtime("logged_in", env=keyed_env(), extra=("--record", str(rec)))
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": SENTINEL}):
            res = rt.snapshot().ask_fn({**GOOD})
        join_reapers(10)
        self.assertTrue(res["ok"], res)
        names = {n.upper() for n in json.loads(rec.read_text(encoding="utf-8"))["env_names"]}
        self.assertNotIn("ANTHROPIC_API_KEY", names)


class Boom:
    """운영체제까지 가면 안 되는 popen 대역: 만들어지면 기록한다."""
    made = []

    def __init__(self, *a, **k):
        Boom.made.append(a)


def spawner_for(custom, *, popen_cls=Boom, is_file=lambda p: True, which=lambda *a, **k: None):
    loc = cli_locate.CliLocator(environ={}, custom=custom, is_file=is_file, which=which)
    return spawn.ChildSpawner(loc, environ={}, popen_cls=popen_cls), loc


@unittest.skipUnless(WIN, "Windows 전용(실행 파일 확장자 규칙)")
class UnsupportedInstallTest(unittest.TestCase):
    """F1: npm 설치의 claude.cmd 는 cmd.exe 를 거쳐 프롬프트가 명령으로 해석된다. 질의 경로는 .exe 만 실행한다."""

    def setUp(self):
        Boom.made.clear()

    def test_locator_prefers_exe_and_reports_wrappers_as_not_query_ok(self):
        calls = {"claude.exe": "C:/b/claude.exe", "claude": "C:/a/claude.CMD"}
        loc = cli_locate.CliLocator(environ={"PATH": "x"}, which=lambda n, path=None: calls.get(n), is_file=lambda p: False)
        self.assertEqual((loc.find().argv, loc.find().query_ok), (("C:/b/claude.exe",), True))
        only_cmd = cli_locate.CliLocator(environ={"PATH": "x"}, which=lambda n, path=None: calls.get(n) if n == "claude" else None, is_file=lambda p: False)
        self.assertEqual((only_cmd.find().argv, only_cmd.find().query_ok), (("C:/a/claude.CMD",), False))
        known = {"C:/u/.local/bin/claude.cmd", "C:/u/.local/bin/claude"}
        env = {"USERPROFILE": "C:/u", "PATH": ""}
        loc = cli_locate.CliLocator(environ=env, which=lambda *a, **k: None, is_file=lambda p: p.replace("\\", "/") in known)
        self.assertFalse(loc.find().query_ok)
        known.add("C:/u/.local/bin/claude.exe")
        self.assertEqual(loc.find().argv[0].replace("\\", "/"), "C:/u/.local/bin/claude.exe")
        self.assertTrue(loc.find().query_ok)

    def test_cmd_install_is_refused_for_the_three_reproductions(self):
        prompts = ['hello "&echo INJECTED&" x', "line one\nline two", "x" * 9000]
        for custom in ("C:/n/claude.cmd", "C:/n/claude.BAT", "C:/n/claude"):             # 사용자 지정 경로에도 같은 규칙
            sp, loc = spawner_for(custom)
            for p in prompts:
                with self.subTest(custom=custom, prompt=p[:12]):
                    with self.assertRaises(spawn.SpawnRefused):
                        sp.popen(["claude", "-p", p], stdout=subprocess.PIPE)
                    self.assertEqual(sp.take_refusal(), "cli_unsupported_install")
                    self.assertIsNone(sp.take_refusal())             # 한 번 읽으면 지워진다
        self.assertEqual(Boom.made, [])

    def test_a_real_cmd_file_is_never_executed_by_the_query_path(self):
        with tempfile.TemporaryDirectory(dir=TMP_ROOT) as d:
            marker = Path(d) / "ran.txt"
            shim = Path(d) / "claude.cmd"
            shim.write_text(f'@echo off\r\necho ran > "{marker}"\r\n', encoding="ascii")
            loc = cli_locate.CliLocator(environ={}, custom=str(shim))
            sp = spawn.ChildSpawner(loc, environ={})                     # 진짜 JobPopen: 거부가 빠지면 안전장치(test_support_guard)가 막는다
            with self.assertRaises(spawn.SpawnRefused):
                sp.popen(["claude", "-p", 'hello "&echo INJECTED&" x'], stdout=subprocess.PIPE)
            with self.assertRaises(spawn.SpawnRefused):
                sp.run(["claude", "-p", "x"], capture_output=True)
            self.assertFalse(marker.exists())

    def test_executor_sees_not_found_and_the_reason_is_available_to_the_wrapper(self):
        sp, loc = spawner_for("C:/n/claude.cmd")
        res = cr.ask(GOOD, on_event=lambda e: None, popen=sp.popen)
        self.assertEqual(res["error"], "claude CLI not found")
        self.assertEqual(sp.take_refusal(), "cli_unsupported_install")
        self.assertEqual(Boom.made, [])

    def test_status_still_works_and_carries_the_reason(self):
        @dataclasses.dataclass(frozen=True)
        class StatusWithNotes(RouteStatus):          # 이 브랜치의 RouteStatus 에는 notes 가 없으므로 B1 의 모양(notes 필드)을 흉내 낸다
            notes: tuple = ()

        class Stub:
            def probe(self, located, args, timeout=None):
                if args == ("--version",):
                    return spawn.Probe(0, "2.1.337 (Claude Code)")
                return spawn.Probe(0, json.dumps({"authMethod": "claude.ai"}))

        def status_of(custom):
            loc = cli_locate.CliLocator(environ={}, custom=custom, is_file=lambda p: True)
            ctx = AuthContext(clock=lambda: 1000.0, environ={}, locate=loc, spawn=Stub())
            return claude_cli_auth.ClaudeCliAuth(ctx).status(), loc
        with mock.patch.object(claude_cli_auth, "RouteStatus", StatusWithNotes):
            for wrapper in ("C:/n/claude.cmd", "C:/n/claude.BAT", "C:/n/claude"):
                s, loc = status_of(wrapper)
                self.assertEqual(s.state, "logged_in", wrapper)              # 상태·로그인은 래퍼로도 된다
                self.assertIn("cli_unsupported_install", s.notes, wrapper)
                self.assertTrue(loc.inspect(Stub().probe).unsupported_install)
            s, loc = status_of("C:/n/claude.exe")
            self.assertEqual((s.state, s.notes), ("logged_in", ()))
            self.assertFalse(loc.inspect(Stub().probe).unsupported_install)
        s, _ = status_of("C:/n/claude.cmd")                                  # notes 필드가 없는 모양에서도 상태는 같다
        self.assertEqual(s.state, "logged_in")


class VendorNameRefusalTest(unittest.TestCase):
    """F2: locator 가 없거나 locator 가 찾은 파일이 아니면 벤더 CLI 를 질의 경로로 실행하지 않는다."""

    def setUp(self):
        Boom.made.clear()

    def test_without_a_locator_nothing_vendor_runs(self):
        sp = spawn.ChildSpawner(None, environ={}, popen_cls=Boom)
        for cmd in (["claude", "-p", "x"], ["claude.exe"], ["C:/x/CLAUDE.EXE", "-p"], ["codex"], ["agy.cmd"], ["/usr/bin/gemini"],
                    "claude -p x", 'cmd /c "C:/a b/claude.exe" -p x', ("claude",)):
            with self.subTest(cmd=cmd):
                with self.assertRaises(spawn.SpawnRefused):
                    sp.popen(cmd)
                self.assertEqual(sp.take_refusal(), "cli_missing")
        self.assertEqual(Boom.made, [])

    def test_direct_exe_path_only_when_the_locator_gave_it(self):
        sp, loc = spawner_for("C:/real/claude.exe")
        with self.assertRaises(spawn.SpawnRefused):
            sp.popen(["C:/other/claude.exe", "-p", "x"])
        with self.assertRaises(spawn.SpawnRefused):
            sp.popen(["codex", "x"])
        self.assertEqual(Boom.made, [])
        sp.popen(["C:/real/claude.exe", "-p", "x"])                     # 찾은 그 파일은 된다
        sp.popen(["claude", "-p", "x"])
        self.assertEqual([m[0][0] for m in Boom.made], ["C:/real/claude.exe", "C:/real/claude.exe"])

    def test_launcher_interpreter_and_short_name_forms_are_refused(self):
        for sp in (spawn.ChildSpawner(None, environ={}, popen_cls=Boom), spawner_for("C:/real/claude.exe")[0]):
            for cmd in (["cmd.exe", "/c", "claude", "-p", "x"], ["wt", "claude"], ["powershell", "-c", "claude -p x"],
                        ["pwsh", "-Command", '& "C:\a b\\claude.exe" auth status'], ["bash", "-c", "codex login"],
                        ["node", "C:\n\node_modules\\@anthropic-ai\\claude-code\\cli.js", "-p", "x"],
                        ["npx", "claude-code"], ["claude~1.exe", "-p"], ["C:\\PROGRA~1\\CLAUDE~1.EXE", "-p"]):
                with self.subTest(cmd=cmd):
                    with self.assertRaises(spawn.SpawnRefused):
                        sp.popen(cmd)
                    self.assertEqual(sp.take_refusal(), "cli_missing")
        self.assertEqual(Boom.made, [])

    def test_launchers_without_a_vendor_and_the_ordinary_forms_still_run(self):
        sp, loc = spawner_for("C:/real/claude.exe")
        for cmd in (["cmd.exe", "/c", "dir"], ["powershell", "-c", "Get-Date"], ["node", "app.js"], ["python", "claude_runner.py"]):
            sp.popen(cmd)
        self.assertEqual(len(Boom.made), 4)

    def test_other_programs_are_untouched(self):
        sp, loc = spawner_for("C:/real/claude.exe")
        sp.popen([sys.executable, "-c", "pass"])
        self.assertEqual(Boom.made[0][0][0], sys.executable)


@unittest.skipUnless(WIN, "Windows 전용(CreateProcess 명령줄 상한)")
class CmdlineLengthTest(unittest.TestCase):
    """F3: 명령줄이 상한을 넘으면 운영체제 오류 206(FileNotFoundError) 대신 사유가 있는 거부로 낸다."""

    def setUp(self):
        Boom.made.clear()

    def test_over_the_limit_is_refused_before_the_os_and_under_it_is_not(self):
        sp, loc = spawner_for("C:/real/claude.exe")
        base = len(subprocess.list2cmdline(["C:/real/claude.exe", "-p", "x"])) - 1      # 글자 하나를 뺀 길이
        fits = ["claude", "-p", "x" * (spawn.CMDLINE_LIMIT - 1 - base)]
        sp.popen(fits)
        self.assertEqual(len(Boom.made), 1)
        self.assertIsNone(sp.take_refusal())
        over = ["claude", "-p", "x" * (spawn.CMDLINE_LIMIT - base)]
        with self.assertRaises(spawn.SpawnRefused):
            sp.popen(over)
        self.assertEqual(sp.take_refusal(), "cmdline_too_long")
        self.assertEqual(len(Boom.made), 1)

    def test_os_error_206_is_mapped_to_the_same_reason(self):
        class TooLong:
            def __init__(self, *a, **k):
                e = OSError("too long")
                e.winerror = 206
                raise e
        sp, loc = spawner_for("C:/real/claude.exe", popen_cls=TooLong)
        with self.assertRaises(spawn.SpawnRefused):
            sp.popen(["claude", "-p", "x"])
        self.assertEqual(sp.take_refusal(), "cmdline_too_long")

    def test_runner_path_and_a_real_process_over_the_limit(self):
        loc = cli_locate.CliLocator(environ={}, custom=fake_argv("logged_in"))
        sp = spawn.ChildSpawner(loc, environ={})
        with self.assertRaises(spawn.SpawnRefused):
            sp.run(["claude", "-p", "x" * 40000], capture_output=True)
        self.assertEqual(sp.take_refusal(), "cmdline_too_long")
        res = sp.run(["claude", "-p", "x" * 2000, "--output-format", "json"], capture_output=True, text=True)    # 상한 안은 진짜로 돈다
        self.assertEqual(res.returncode, 0)
        self.assertIsNone(sp.take_refusal())

    def test_executor_gets_a_refusal_not_a_crash(self):
        sp, loc = spawner_for("C:/real/claude.exe")
        with mock.patch.object(spawn, "CMDLINE_LIMIT", 100):
            res = cr.ask(GOOD, on_event=lambda e: None, popen=sp.popen)
        self.assertEqual(res["error"], "claude CLI not found")           # 동결 실행기의 말. 사유는 take_refusal 로 갈린다
        self.assertEqual(sp.take_refusal(), "cmdline_too_long")


class FollowUpGapsTest(unittest.TestCase):
    """검수가 짚은 살아남은 변이와 빠진 시나리오."""

    def test_unsafe_terminal_arguments_never_reach_popen(self):
        calls = []

        def popen(cmd, **kw):
            calls.append(cmd)
        unsafe = (("C:\\a&b\\claude.exe", "auth", "login"), ("C:\\a\\claude.exe", "auth&login"), ("C:\\a\\claude.exe", "auth|login"),
                  ("C:\\a\\claude.exe", "a^b"), ("C:\\a\\cl%PATH%.exe", "auth"), ("C:\\a\\claude.exe", "auth!"), ("C:\\a\\claude.exe", "auth\nx"),
                  ("C:\\a\\claude.exe;x", "auth"), ("C:\\a\\claude.exe", "<in"), ("C:\\a\\claude.exe", ">out"), ("C:\\a\\claude.exe", 'a"b'))
        for argv in unsafe:
            with self.subTest(argv=argv):
                with self.assertRaises(ConnectError):
                    terminal.open_terminal(argv, "claude auth login", environ={}, which=lambda n: "C:\\wt.exe", popen=popen)
        self.assertEqual(calls, [])

    def test_status_json_with_a_stderr_warning_is_still_read(self):
        a, ctx = make("logged_in_stderr_warning")
        s = a.status()
        self.assertEqual((s.state, s.version), ("logged_in", "2.1.337"))
        self.assertNotIn("deprecated", repr(s))

    def test_status_garbage_on_stdout_plus_warning_stays_unknown(self):
        a, ctx = make("status_garbage_stderr_warning")
        self.assertEqual(a.status().state, "unknown")


class SettingsPathTest(unittest.TestCase):
    def test_custom_path_from_settings_accepts_a_string_only(self):
        class Doc:
            def __init__(self, v):
                self.v = v

            def snapshot(self):
                return {"cli_paths": {"claude": self.v}}
        for value, want in ((sys.executable, (sys.executable,)), ([sys.executable, "--x"], None), (5, None), (None, None)):
            ctx = spawn.build_auth_context(settings=Doc(value), environ={"PATH": ""}, terminal_fn=no_terminal)
            got = ctx.locate.find()
            self.assertEqual(got.argv if got else None, want, value)


class AnchorTest(unittest.TestCase):
    """이 묶음은 프롬프트·하네스·실행기를 건드리지 않는다: 답 캐시 앵커가 그대로다(epoch 값은 실행기 주입 커밋이 기록한다)."""

    def test_prompt_and_service_anchors(self):
        import hashlib
        self.assertEqual(hashlib.sha256(cr.SYSTEM_PROMPT.encode("utf-8")).hexdigest()[:12], "62daab772287")
        self.assertEqual(sv.CACHE_SCHEMA, 3)
        parts = sv.service_name_sources((HERE / "wask" / "service.py").read_text(encoding="utf-8"))
        h = hashlib.sha256()
        for n in sorted(parts):
            h.update(n.encode() + b"\0" + (parts[n] or "-").encode() + b"\0")
        self.assertEqual(h.hexdigest()[:16], "39dd3875000d451e")

    def test_connect_cli_files_are_not_epoch_material(self):
        for name in ("child_env", "cli_locate", "jobobj", "spawn", "terminal", "claude_cli_auth", "web_login"):
            self.assertNotIn(f"wask/connect/{name}.py", sv.EPOCH_FILES)
            self.assertIn(f"wask/connect/{name}.py", sv.EPOCH_EXCLUDED)


if __name__ == "__main__":
    unittest.main()
