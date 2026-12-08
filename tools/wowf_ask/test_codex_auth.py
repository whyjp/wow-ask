"""codex.cli 상태·로그인·찾기(docs/36e B5): 가짜 Codex(testdata/fake_cli/fake_codex.py)로만 돈다. 실제 codex 를 부르지 않는다.

python -X utf8 -m unittest test_codex_auth   (tools/wowf_ask 폴더에서)
실제 터미널 창을 열지 않는다(열기 함수는 늘 가짜). 환경 변수 값은 가짜 센티널이고 어디에도 쓰지 않는다.
"""
import test_support_guard as testguard

testguard.install()       # 실제 벤더 CLI 실행 시도를 막는다(단독 실행에서도)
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

from wask.connect import auth_url, child_env, cli_locate, codex_auth, errors, jobobj, spawn, web_login  # noqa: E402
from wask.connect.errors import ConnectError  # noqa: E402
from wask.connect.status import AuthContext, RouteStatus, StatusCache  # noqa: E402

TMP_ROOT = os.environ.get("WASK_TEST_TMP") or None
FAKE = HERE / "testdata" / "fake_cli" / "fake_codex.py"
SENTINEL = "sk-test-SENTINEL-not-a-real-key"
LEAKS = ("someone@", "example.com", "SECRETNAME", "secret.txt")


def fake_argv(scenario, *extra):
    return [sys.executable, str(FAKE), "--scenario", scenario, *extra]


def no_terminal(*a, **k):
    raise AssertionError("실제 터미널을 열면 안 된다")


def make(scenario="logged_in", *, env=None, extra=(), terminal_fn=no_terminal, custom=None, clock=time.time):
    env = dict(os.environ if env is None else env)
    loc = codex_auth.CodexLocator(environ=env, custom=custom if custom is not None else fake_argv(scenario, *extra))
    sp = codex_auth.CodexSpawner(loc, environ=env)
    ctx = AuthContext(environ=env, terminal=terminal_fn, clock=clock)
    return codex_auth.CodexAuth(ctx, locator=loc, spawner=sp), ctx


def keyed_env(**more):
    env = dict(os.environ)
    env["OPENAI_API_KEY"] = SENTINEL
    env["CODEX_API_KEY"] = SENTINEL
    env.update(more)
    return env


class ParseStatusTest(unittest.TestCase):
    def test_table(self):
        P = codex_auth.parse_status
        cases = [
            ((0, "Logged in using ChatGPT\n"), "logged_in"),
            ((0, "logged in using chatgpt"), "logged_in"),
            ((0, "Logged in using an API key"), "policy_blocked"),
            ((0, "Logged in using API-key"), "policy_blocked"),
            ((0, "Logged in using an api_key"), "policy_blocked"),
            ((1, "Not logged in"), "logged_out"),
            ((0, "Not logged in"), "logged_out"),
            ((1, "not logged in. Run codex login"), "logged_out"),
            ((1, ""), "unknown"),
            ((1, "something else"), "unknown"),
            ((0, ""), "unknown"),
            ((0, "Logged in using something new"), "unknown"),
            ((1, "Logged in using ChatGPT"), "unknown"),             # 종료 코드가 0 이 아니면 로그인됨으로 보지 않는다
            ((2, "Logged in using ChatGPT"), "unknown"),
            ((None, "Logged in using ChatGPT"), "unknown"),
            ((0, None), "unknown"),
            ((2, "Not logged in"), "unknown"),                       # 종료 코드는 0·1 만 읽는다: 그 밖은 문구가 무엇이든 unknown
            ((3, "Not logged in"), "unknown"),
            ((255, "Not logged in"), "unknown"),
            ((-1, "Not logged in"), "unknown"),
            ((2, "Logged in using an API key"), "unknown"),
            ((7, "Logged in using an API key"), "unknown"),
        ]
        for (rc, text), want in cases:
            self.assertEqual(P(rc, text), want, (rc, text))

    def test_only_the_head_of_the_output_is_read(self):
        text = "Logged in using ChatGPT" + " " * 10000 + "Not logged in"
        self.assertEqual(codex_auth.parse_status(0, text), "logged_in")


class FakeStatusTest(unittest.TestCase):
    def st(self, scenario, **kw):
        a, ctx = make(scenario, **kw)
        return a.status()

    def test_logged_in(self):
        s = self.st("logged_in")
        self.assertEqual((s.state, s.version, s.expires_at), ("logged_in", "0.172.0", None))
        self.assertEqual(s.notes, ())

    def test_logged_out(self):
        s = self.st("logged_out")
        self.assertEqual((s.state, s.version), ("logged_out", "0.172.0"))

    def test_api_key_login_is_policy_blocked(self):
        self.assertEqual(self.st("api_key").state, "policy_blocked")

    def test_status_text_on_stderr_is_read_too(self):
        self.assertEqual(self.st("status_stderr").state, "logged_in")
        self.assertEqual(self.st("status_stderr_logged_out").state, "logged_out")

    def test_garbage_and_odd_exit_codes_are_unknown(self):
        self.assertEqual(self.st("status_garbage").state, "unknown")
        self.assertEqual(self.st("status_garbage_exit").state, "unknown")

    def test_env_key_is_removed_for_the_child_and_only_names_are_reported(self):
        s = self.st("env_key", env=keyed_env())
        self.assertEqual(s.state, "logged_in")                       # 자식 환경에 키가 없어서 구독 로그인으로 보인다
        self.assertIn("OPENAI_API_KEY", s.env_keys)
        self.assertIn("CODEX_API_KEY", s.env_keys)
        self.assertNotIn(SENTINEL, json.dumps(s.view()))
        self.assertNotIn(SENTINEL, repr(s))

    def test_env_key_scenario_would_be_blocked_without_the_deny_list(self):
        # 가짜 CLI 는 환경에 키가 있으면 API 키 로그인으로 답한다. 거부 목록이 없으면 이 시험이 policy_blocked 가 된다(변이 시험의 근거)
        a, ctx = make("env_key", env=keyed_env())
        with mock.patch.object(child_env, "is_auth_var", lambda name: False):
            self.assertEqual(a.status().state, "policy_blocked")

    def test_version_low_blocks_and_version_high_only_warns(self):
        s = self.st("version_low")
        self.assertEqual((s.state, s.version), ("version_unsupported", "0.100.0"))
        s = self.st("version_high")
        self.assertEqual((s.state, s.version, s.notes), ("logged_in", "0.999.0", ("version_above_tested",)))

    def test_not_installed(self):
        a, ctx = make(custom=["C:/definitely/not/here/codex.exe"])
        s = a.status()
        self.assertEqual((s.state, s.version), ("not_installed", None))

    def test_nothing_from_the_output_is_kept(self):
        for scenario in ("logged_in", "logged_out", "api_key", "status_garbage", "status_stderr"):
            s = self.st(scenario)
            text = repr(s) + json.dumps(s.view())
            for leak in LEAKS:
                self.assertNotIn(leak, text, scenario)

    def test_slow_status_command_times_out_to_unknown(self):
        a, ctx = make("status_slow")
        t = time.time()
        with mock.patch.object(spawn, "PROBE_TIMEOUT_S", 1.0):
            s = a.status()
        self.assertEqual(s.state, "unknown")
        self.assertLess(time.time() - t, 20)

    def test_status_cache_integration(self):
        a, ctx = make("logged_in")
        c = StatusCache()
        self.assertEqual(c.check("codex.cli", a).state, "logged_in")
        self.assertEqual(c.get("codex.cli").state, "logged_in")

    def test_the_status_command_runs_with_the_codex_spec_name(self):
        a, ctx = make("logged_in")
        self.assertEqual(a.spawner.cli, "codex")
        self.assertEqual(a.locator.spec.name, "codex")


class UnwiredContextTest(unittest.TestCase):
    def test_context_without_locate_and_spawn_does_not_spawn(self):
        a = codex_auth.CodexAuth(AuthContext(environ={}))
        with mock.patch("subprocess.Popen", side_effect=AssertionError("프로세스를 만들면 안 된다")):
            self.assertEqual(a.status().state, "unknown")
        self.assertIsNone(a.locator)
        self.assertIsNone(a.spawner)
        with self.assertRaises(ConnectError) as cm:
            a.login()
        self.assertEqual(cm.exception.code, "not_implemented")

    def test_default_context_with_an_empty_path_finds_nothing(self):
        # 기본 build_auth_context 의 컨텍스트: Claude 용 locate·spawn 이 있어야 Codex 가 자기 locator 를 만든다. 주입한 환경에 PATH 가 없으면 이 PC 의 실제 codex 를 찾지 않는다
        ctx = spawn.build_auth_context(environ={"PATH": ""}, terminal_fn=no_terminal)
        a = codex_auth.CodexAuth(ctx)
        self.assertIsNone(a.locator.find())
        self.assertEqual(a.status().state, "not_installed")
        self.assertIsInstance(a.locator, codex_auth.CodexLocator)
        self.assertIsInstance(a.spawner, codex_auth.CodexSpawner)

    def test_custom_path_from_settings_accepts_a_string_only(self):
        class Doc:
            def __init__(self, v):
                self.v = v

            def snapshot(self):
                return {"cli_paths": {"codex": self.v, "claude": "x"}}
        for value, want in ((sys.executable, (sys.executable,)), ([sys.executable, "--x"], None), (5, None), (None, None)):
            ctx = spawn.build_auth_context(settings=Doc(value), environ={"PATH": ""}, terminal_fn=no_terminal)
            a = codex_auth.CodexAuth(ctx)
            got = a.locator.find()
            self.assertEqual(got.argv if got else None, want, value)


class LocatorTest(unittest.TestCase):
    ENV = {"PATH": "p", "LOCALAPPDATA": "C:/l", "APPDATA": "C:/a"}

    def test_known_dirs(self):
        d = codex_auth.known_dirs(self.ENV)
        self.assertEqual(d, [os.path.join("C:/l", "Programs", "OpenAI", "Codex", "bin"), os.path.join("C:/a", "npm")])
        self.assertEqual(codex_auth.known_dirs({}), [])

    def test_path_exe_wins_then_known_dir_exe(self):
        loc = codex_auth.CodexLocator(environ=self.ENV, which=lambda n, path=None: "C:/on/path/codex.EXE" if n == "codex.exe" else None,
                                      is_file=lambda p: False)
        self.assertEqual((loc.find().argv, loc.find().source), (("C:/on/path/codex.EXE",), "path"))
        want = os.path.join("C:/l", "Programs", "OpenAI", "Codex", "bin", "codex.exe")
        loc = codex_auth.CodexLocator(environ=self.ENV, which=lambda *a, **k: None, is_file=lambda p: p == want)
        got = loc.find()
        self.assertEqual((got.argv, got.source, got.query_ok), ((want,), "known", True))

    def test_exe_in_a_known_dir_beats_a_wrapper_on_path(self):
        want = os.path.join("C:/l", "Programs", "OpenAI", "Codex", "bin", "codex.exe")
        loc = codex_auth.CodexLocator(environ=self.ENV, which=lambda n, path=None: "C:/a/npm/codex.cmd" if n == "codex" else None,
                                      is_file=lambda p: p == want)
        self.assertEqual(loc.find().argv, (want,))

    def test_wrapper_only_installs_are_found_but_not_for_queries(self):
        wrapper = os.path.join("C:/a", "npm", "codex.cmd")
        loc = codex_auth.CodexLocator(environ=self.ENV, which=lambda *a, **k: None, is_file=lambda p: p == wrapper)
        got = loc.find()
        self.assertEqual(got.argv, (wrapper,))
        self.assertFalse(got.query_ok if os.name == "nt" else False)

    def test_custom_path_wins_and_missing_custom_is_not_a_fallthrough(self):
        loc = codex_auth.CodexLocator(environ=self.ENV, custom=[sys.executable, "--scenario", "a"], which=lambda *a, **k: "C:/real/codex.exe",
                                      is_file=lambda p: True)
        self.assertEqual((loc.find().argv[0], loc.find().source), (sys.executable, "custom"))
        loc = codex_auth.CodexLocator(environ=self.ENV, custom="C:/nope/codex.exe", which=lambda *a, **k: "C:/real/codex.exe",
                                      is_file=lambda p: p != "C:/nope/codex.exe")
        self.assertIsNone(loc.find())

    def test_unsupported_install_is_a_note_on_the_status(self):
        if os.name != "nt":
            self.skipTest("Windows 전용 규칙")
        a, ctx = make(custom=[str(FAKE) + ".cmd"])
        with mock.patch.object(cli_locate.CliLocator, "inspect", lambda self, probe: cli_locate.Inspect("ok", cli_locate.Located((str(FAKE) + ".cmd",), "known"), "0.172.0")):
            with mock.patch.object(spawn.ChildSpawner, "probe", lambda self, located, args, timeout=None: spawn.Probe(0, "Logged in using ChatGPT")), \
                    mock.patch.object(codex_auth.CodexSpawner, "probe", lambda self, located, args, timeout=None: spawn.Probe(0, "Logged in using ChatGPT")):
                s = a.status()
        self.assertIn("cli_unsupported_install", s.notes)

    def test_version_spec(self):
        self.assertEqual(codex_auth.CODEX.min_version, (0, 172, 0))
        self.assertLessEqual(codex_auth.CODEX.min_version, codex_auth.CODEX.tested_max)
        self.assertEqual(cli_locate.parse_version("codex-cli 0.172.0"), (0, 172, 0))


class LogoutTest(unittest.TestCase):
    def test_logout_is_a_terminal_command(self):
        calls = []
        a, ctx = make("logged_in", terminal_fn=lambda argv, display=None: calls.append((tuple(argv[-1:]), display)))
        self.assertEqual(a.logout(), {"kind": "terminal", "command": "codex logout"})
        self.assertEqual(calls, [(("logout",), "codex logout")])

    def test_logout_not_installed_and_unavailable_terminal(self):
        a, ctx = make(custom=["C:/definitely/not/here/codex.exe"], terminal_fn=no_terminal)
        with self.assertRaises(ConnectError) as cm:
            a.logout()
        self.assertEqual((cm.exception.status, cm.exception.code), (409, "not_installed"))
        a, ctx = make("logged_in", terminal_fn=None)
        with self.assertRaises(ConnectError) as cm:
            a.logout()
        self.assertEqual((cm.exception.status, cm.exception.code), (501, "terminal_unavailable"))


class UrlTest(unittest.TestCase):
    def test_valid_and_invalid_addresses(self):
        F = auth_url.find_auth_url
        ok = {
            "Open this URL: https://auth.example.invalid/oauth/authorize?client_id=x&state=a%20b": "https://auth.example.invalid/oauth/authorize?client_id=x&state=a%20b",
            "(https://auth.example.invalid/a?b=1).": "https://auth.example.invalid/a?b=1",
            "\x1b[4mhttps://auth.example.invalid:443/p\x1b[0m": "https://auth.example.invalid:443/p",
        }
        for line, want in ok.items():
            self.assertEqual(F(line), want, line)
        bad = ["https://", "http://auth.example.invalid/x", "javascript:alert(1)", "https://u:p@evil.example.invalid/x", "https://exa mple.invalid/x",
               "https://localhost/x", "https://127.0.0.1/x", "https://1.2.3.4/x", "https://auth.example.invalid/a\x07b", "https://a.b:99999/x",
               "https://auth.example.invalid/한글", "https://-.-/x" if False else "ftp://auth.example.invalid/x", "https://" + "a" * 3000 + ".example.invalid/x", "", None, 5]
        for line in bad:
            self.assertIsNone(F(line), line)

    def test_validator_alone(self):
        V = auth_url.valid_auth_url
        self.assertTrue(V("https://auth.example.invalid/x"))
        for u in ("http://auth.example.invalid/x", "https://u@auth.example.invalid/x", "https://auth.example.invalid/ x", "https://auth", None):
            self.assertFalse(V(u), u)

    def test_host_forms_that_look_like_addresses_or_local_names_are_refused(self):
        V = auth_url.valid_auth_url
        for u in ("https://0x7f.0.0.1/a", "https://0177.0.0.1/a", "https://127.1/a", "https://2130706433/x", "https://1.2.3.4.5/x", "https://256.1.1.1/x",
                  "https://foo.localhost/a", "https://a.b.localhost/a", "https://FOO.LOCALHOST/a", "https://localhost/a",
                  "https://a.1/x", "https://a.123/x", "https://auth.example.invalid1/x", "https://a.0x7f/x", "https://a.b.0x7f/x",
                  "https://auth.example.invalid:/a", "https://auth.example.invalid:/", "https://auth.example.invalid:x/a",
                  "https://-a.com/x", "https://a-.com/x", "https://a.-b.com/x", "https://a.b-.com/x", "https://a..com/x", "https://a.com./x", "https://.a.com/x",
                  "https://[::1]/x", "https://[2001:db8::1]/x", "https://a.b.c/x"):
            self.assertFalse(V(u), u)
        for u in ("https://a-b.example.invalid/x", "https://a1.b2.example.invalid/x", "https://xn--80ak6aa92e.com/x", "https://auth.example.invalid/x",
                  "https://a.example.localhost.invalid/x", "https://localhost.example.invalid/x"):
            self.assertTrue(V(u), u)

    def test_port_range(self):
        """공통 검증기(auth_url.py): 포트는 없거나 443 만 받는다(인증 주소는 표준 https 포트). 빈 포트·0·`0443` 표기·그 밖의 포트는 거부."""
        V = auth_url.valid_auth_url
        for port, want in ((0, False), (1, False), (443, True), (8443, False), (65535, False), (65536, False), (99999, False), (100000, False), ("00000", False),
                           ("0443", False)):
            self.assertEqual(V(f"https://auth.example.invalid:{port}/x"), want, port)
        self.assertTrue(V("https://auth.example.invalid/x"))

    def test_trailing_punctuation_is_stripped_but_balanced_brackets_stay(self):
        F = auth_url.find_auth_url
        cases = {
            "https://auth.example.invalid/a(b)": "https://auth.example.invalid/a(b)",
            "see https://auth.example.invalid/a(b).": "https://auth.example.invalid/a(b)",
            "(https://auth.example.invalid/a(b)).": "https://auth.example.invalid/a(b)",
            "https://auth.example.invalid/a(b))": "https://auth.example.invalid/a(b)",
            "https://auth.example.invalid/a[1]": "https://auth.example.invalid/a[1]",
            "[https://auth.example.invalid/a]": "https://auth.example.invalid/a",
            "https://auth.example.invalid/a?b=1,": "https://auth.example.invalid/a?b=1",
            "<https://auth.example.invalid/a>": "https://auth.example.invalid/a",
            "'https://auth.example.invalid/a'.": "https://auth.example.invalid/a",
        }
        for line, want in cases.items():
            self.assertEqual(F(line), want, line)

    def test_an_address_with_an_auth_hint_beats_an_earlier_one_without(self):
        F = auth_url.find_auth_url
        docs, signin = "https://docs.example.invalid/help", "https://auth.example.invalid/oauth/authorize?client_id=x"
        self.assertEqual(F(f"Docs: {docs} and Sign in: {signin}"), signin)
        self.assertEqual(F(f"Sign in: {signin} Docs: {docs}"), signin)
        self.assertEqual(F(f"Docs: {docs} and more: https://other.example.invalid/x"), docs)         # 단서가 없으면 처음 유효한 것
        self.assertEqual(F("https://auth.example.invalid/docs https://h.example.invalid/x"), "https://auth.example.invalid/docs")   # 호스트 이름의 단서는 세지 않는다
        self.assertEqual(F(f"{docs} http://bad.example.invalid/oauth {signin}"), signin)
        self.assertEqual(F(f"{docs} https://localhost/oauth"), docs)                                  # 단서가 있어도 검증을 못 넘으면 후보가 아니다
        for hint in ("accounts", "login", "client_id=1", "redirect_uri=x"):
            self.assertEqual(F(f"{docs} https://h.example.invalid/p/{hint}"), f"https://h.example.invalid/p/{hint}", hint)
            self.assertEqual(F(f"{docs} https://h.example.invalid/p?{hint}"), f"https://h.example.invalid/p?{hint}", hint)
        self.assertEqual(F("https://a.example.invalid/x#frag https://b.example.invalid/x"), "https://a.example.invalid/x#frag")


class WebLoginTest(unittest.TestCase):
    """로그인은 웹 OAuth: 터미널을 열지 않고 `codex login` 을 창 없는 자식 프로세스로 돌려 인증 주소를 url 로 돌려준다."""
    URL = "https://auth.example.invalid/oauth/authorize?client_id=x&state=abc123"

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="wowf_codex_login_", dir=TMP_ROOT)
        self.addCleanup(self.cleanup_flows)
        self.autos = []

    def cleanup_flows(self):
        for a in self.autos:
            f = a._flow
            if f is not None and not f.finished():
                f.cancelled.set()
                web_login.end(f.proc)
                f.done.wait(5)

    def login_auth(self, scenario, *, record=False, **kw):
        extra = ("--record", str(Path(self.tmp) / "login_record.json")) if record else ()
        extra += ("--pidfile", str(Path(self.tmp) / "pids.json"))
        a, ctx = make(scenario, extra=extra, **kw)
        a.url_wait_s = 10.0
        self.autos.append(a)
        return a

    def wait_state(self, a, lid, want, timeout=20.0):
        end = time.time() + timeout
        st = None
        while time.time() < end:
            st = a.login_state(lid)
            if st and st["state"] in want:
                return st
            time.sleep(0.05)
        self.fail(f"상태가 {want} 가 되지 않았다: {st}")

    def test_login_returns_browser_response_with_url_and_never_opens_a_terminal(self):
        a = self.login_auth("login_ok", terminal_fn=no_terminal)
        out = a.login()
        self.assertEqual(set(out), {"kind", "login_id", "receive", "expires_at", "url"})
        self.assertEqual((out["kind"], out["receive"], out["url"]), ("browser", "loopback", self.URL))
        self.assertNotIn("command", out)
        self.assertGreater(out["expires_at"], time.time())
        self.assertTrue(a.in_progress())
        self.assertEqual(a.login_state(out["login_id"])["url"], self.URL)

    def test_success_needs_exit_zero_and_a_logged_in_status(self):
        a = self.login_auth("login_ok")
        lid = a.login()["login_id"]
        self.assertEqual(self.wait_state(a, lid, ("succeeded", "failed"))["state"], "succeeded")
        self.assertFalse(a.in_progress())
        a2 = self.login_auth("login_ok_status_out")                 # 종료 코드 0 이어도 상태 명령이 로그인됨이 아니면 성공이 아니다
        lid = a2.login()["login_id"]
        st = self.wait_state(a2, lid, ("succeeded", "failed"))
        self.assertEqual((st["state"], st["error_code"]), ("failed", "login_failed"))

    def test_nonzero_exit_is_failed(self):
        a = self.login_auth("login_fail")
        lid = a.login()["login_id"]
        st = self.wait_state(a, lid, ("succeeded", "failed"))
        self.assertEqual((st["state"], st["error_code"]), ("failed", "login_failed"))
        self.assertFalse(a.in_progress())

    def test_cancel_ends_the_child_and_frees_the_slot(self):
        a = self.login_auth("login_hang")
        out = a.login()
        proc = a._flow.proc
        self.assertIsNone(proc.poll())
        self.assertEqual(a.login_cancel(out["login_id"]), {"state": "cancelled"})
        self.assertIsNotNone(proc.poll())
        self.assertFalse(a.in_progress())
        self.assertEqual(a.login_state(out["login_id"])["state"], "cancelled")
        self.assertEqual(a.login_cancel(out["login_id"]), {"state": "cancelled"})      # 되풀이해도 같다
        self.assertIsNotNone(a.login()["login_id"])                                     # 새 로그인을 시작할 수 있다

    def test_cancel_unknown_id(self):
        a = self.login_auth("login_hang")
        with self.assertRaises(ConnectError) as cm:
            a.login_cancel("nope")
        self.assertEqual((cm.exception.status, cm.exception.code), (404, "not_found"))
        a.login()
        with self.assertRaises(ConnectError):
            a.login_cancel("wrong-id")
        self.assertIsNone(a.login_state("wrong-id"))
        self.assertIsNone(a.login_state(None))

    def test_timeout_kills_the_child(self):
        a = self.login_auth("login_hang")
        a.login_timeout_s = 1.0
        out = a.login()
        proc = a._flow.proc
        st = self.wait_state(a, out["login_id"], ("timeout",), timeout=15)
        self.assertEqual(st["state"], "timeout")
        self.assertIsNotNone(proc.poll())
        self.assertFalse(a.in_progress())

    def test_second_login_while_one_is_running_is_refused(self):
        a = self.login_auth("login_hang")
        a.login()
        with self.assertRaises(ConnectError) as cm:
            a.login()
        self.assertEqual((cm.exception.status, cm.exception.code), (409, "login_in_progress"))

    def test_no_url_printed_gives_null_url_without_failing(self):
        a = self.login_auth("login_no_url")
        a.url_wait_s = 1.0
        out = a.login()
        self.assertIsNone(out["url"])
        self.assertEqual(a.login_state(out["login_id"]), {"state": "awaiting_browser"})

    def test_only_valid_https_urls_are_passed_on(self):
        for scenario in ("login_http_url", "login_bad_urls"):
            a = self.login_auth(scenario)
            a.url_wait_s = 1.0
            out = a.login()
            self.assertIsNone(out["url"], scenario)
            self.assertNotIn("url", a.login_state(out["login_id"]), scenario)
        a = self.login_auth("login_ansi_url")
        self.assertEqual(a.login()["url"], "https://auth.example.invalid/ansi?a=1&b=2")

    def test_child_gets_no_stdin_no_window_no_auth_variables_and_no_job(self):
        seen = {}
        real = codex_auth.CodexSpawner.popen

        def spy(self_, cmd, **kw):
            seen.update(kw, cmd=list(cmd), popen_cls=self_._popen_cls)
            return real(self_, cmd, **kw)
        with mock.patch.object(codex_auth.CodexSpawner, "popen", spy):
            a = self.login_auth("login_ok", record=True, env=keyed_env())
            out = a.login()
            self.wait_state(a, out["login_id"], ("succeeded", "failed"))
        self.assertEqual(seen["cmd"], ["codex", "login"])
        self.assertIs(seen["stdin"], subprocess.DEVNULL)
        self.assertTrue(seen["creationflags"] & jobobj.CREATE_NO_WINDOW)
        self.assertIs(seen["popen_cls"], subprocess.Popen)
        rec = json.loads((Path(self.tmp) / "login_record.json").read_text(encoding="utf-8"))
        self.assertTrue(rec["stdin_empty"])
        self.assertFalse(rec["env_has_auth"])

    def test_output_is_never_kept_beyond_the_url(self):
        a = self.login_auth("login_flood")
        out = a.login()
        self.wait_state(a, out["login_id"], ("succeeded", "failed"))
        text = repr(vars(a._flow).copy().keys()) + json.dumps(a.login_state(out["login_id"]))
        self.assertNotIn("yyyy", text)
        self.assertEqual(a.login_state(out["login_id"])["state"], "succeeded")

    def test_not_installed_and_unwired(self):
        a, ctx = make(custom=["C:/definitely/not/here/codex.exe"], terminal_fn=no_terminal)
        with self.assertRaises(ConnectError) as cm:
            a.login()
        self.assertEqual((cm.exception.status, cm.exception.code), (409, "not_installed"))
        self.assertFalse(a.in_progress())

    def test_cancel_kills_the_grandchild(self):
        a = self.login_auth("login_grandchild")
        out = a.login()
        pids = None
        end = time.time() + 15
        while time.time() < end and pids is None:
            try:
                pids = json.loads((Path(self.tmp) / "pids.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                time.sleep(0.05)
        self.assertIsNotNone(pids, "가짜 codex 가 손자를 띄우지 않았다")
        try:
            a.login_cancel(out["login_id"])
            end = time.time() + 10
            while time.time() < end and jobobj.pid_alive(pids["grandchild"]):
                time.sleep(0.1)
            self.assertFalse(jobobj.pid_alive(pids["grandchild"]))
        finally:
            for pid in pids.values():
                if jobobj.pid_alive(pid):
                    subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, creationflags=jobobj.CREATE_NO_WINDOW)

    def test_normal_exit_does_not_kill_descendants(self):
        # 정상 종료한 CLI 뒤에는 정리하지 않는다(CLI 가 연 브라우저를 닫지 않는다)
        killed = []
        with mock.patch.object(web_login, "end", lambda proc: killed.append(proc.pid)):
            a = self.login_auth("login_ok")
            out = a.login()
            self.wait_state(a, out["login_id"], ("succeeded", "failed"))
        self.assertEqual(killed, [])

    def test_in_progress_view_through_the_runtime_card(self):
        a = self.login_auth("login_hang")
        self.assertFalse(a.in_progress())
        a.login()
        self.assertTrue(a.in_progress())

    # ---- 성공 판정
    def spy_status_calls(self):
        calls = []
        real = codex_auth.CodexSpawner.probe

        def spy(self_, located, args, timeout=None):
            if tuple(args) == codex_auth.STATUS_ARGS:
                calls.append(1)
            return real(self_, located, args, timeout)
        p = mock.patch.object(codex_auth.CodexSpawner, "probe", spy)
        p.start()
        self.addCleanup(p.stop)
        return calls

    def test_success_checks_the_status_command_exactly_once(self):
        calls = self.spy_status_calls()
        a = self.login_auth("login_ok")
        lid = a.login()["login_id"]
        self.assertEqual(self.wait_state(a, lid, ("succeeded", "failed"))["state"], "succeeded")
        self.assertEqual(len(calls), 1)

    def test_nonzero_exit_fails_even_when_the_status_says_logged_in(self):
        # 이미 로그인된 사용자의 로그인 프로세스가 비정상 종료해도 성공이 아니다. 상태 명령도 부르지 않는다
        calls = self.spy_status_calls()
        a = self.login_auth("login_fail_logged_in")
        cache = StatusCache()
        a.ctx.status_cache = cache
        lid = a.login()["login_id"]
        st = self.wait_state(a, lid, ("succeeded", "failed"))
        self.assertEqual((st["state"], st["error_code"]), ("failed", "login_failed"))
        self.assertEqual(calls, [])
        self.assertEqual(cache.get("codex.cli").state, "unknown")           # 캐시는 건드리지 않는다
        self.assertEqual(a.status().state, "logged_in")                     # 상태 명령 자체는 로그인됨이다(위 판정이 종료 코드에서 갈린다)

    def test_login_id_is_long_random_and_url_safe(self):
        import re
        ids = {web_login.Flow(None, 0.0, 1.0, 1.0).id for _ in range(300)}
        self.assertEqual(len(ids), 300)
        for i in ids:
            self.assertRegex(i, r"^[A-Za-z0-9_-]{16,}$")
        a = self.login_auth("login_hang")
        lid = a.login()["login_id"]
        self.assertIsNotNone(re.fullmatch(r"[A-Za-z0-9_-]{16,}", lid))
        self.assertEqual(lid, a._flow.id)

    # ---- 상태 캐시
    def test_success_writes_the_logged_in_status_to_the_status_cache(self):
        a = self.login_auth("login_ok")
        cache = StatusCache()
        cache.set("codex.cli", RouteStatus("logged_out", checked_at=time.time() - 5))      # 서비스 시작 때의 확인 결과
        a.ctx.status_cache = cache
        lid = a.login()["login_id"]
        self.assertEqual(cache.get("codex.cli").state, "logged_out")
        self.assertEqual(self.wait_state(a, lid, ("succeeded", "failed"))["state"], "succeeded")
        st = cache.get("codex.cli")
        self.assertEqual((st.state, st.version), ("logged_in", "0.172.0"))
        self.assertIsNotNone(st.checked_at)
        self.assertGreater(st.checked_at, time.time() - 30)

    def test_a_status_that_is_not_logged_in_is_written_too_and_the_flow_fails(self):
        a = self.login_auth("login_ok_status_out")
        cache = StatusCache()
        a.ctx.status_cache = cache
        lid = a.login()["login_id"]
        self.assertEqual(self.wait_state(a, lid, ("succeeded", "failed"))["state"], "failed")
        self.assertEqual(cache.get("codex.cli").state, "logged_out")

    def test_without_a_status_cache_the_login_still_succeeds(self):
        for value in ("absent", None):
            a = self.login_auth("login_ok")
            if value is None:
                a.ctx.status_cache = None
            self.assertFalse(hasattr(a.ctx, "status_cache") and a.ctx.status_cache is not None)
            lid = a.login()["login_id"]
            self.assertEqual(self.wait_state(a, lid, ("succeeded", "failed"))["state"], "succeeded", value)
            self.assertFalse(a.in_progress())

    def test_an_error_while_confirming_ends_the_flow_as_failed(self):
        class Boom(StatusCache):
            def set(self, route_id, st):
                raise RuntimeError("cache down")
        a = self.login_auth("login_ok")
        a.ctx.status_cache = Boom()
        lid = a.login()["login_id"]
        st = self.wait_state(a, lid, ("succeeded", "failed"))
        self.assertEqual((st["state"], st["error_code"]), ("failed", "login_failed"))
        self.assertFalse(a.in_progress())
        b = self.login_auth("login_ok")
        with mock.patch.object(b, "status", side_effect=RuntimeError("probe down")):
            lid = b.login()["login_id"]
            st = self.wait_state(b, lid, ("succeeded", "failed"))
        self.assertEqual((st["state"], st["error_code"]), ("failed", "login_failed"))
        self.assertFalse(b.in_progress())

    # ---- 중복 방지
    def spy_popen(self):
        calls, lock = [], threading.Lock()
        real = codex_auth.CodexSpawner.popen

        def spy(self_, cmd, **kw):
            with lock:
                calls.append(list(cmd))
            return real(self_, cmd, **kw)
        p = mock.patch.object(codex_auth.CodexSpawner, "popen", spy)
        p.start()
        self.addCleanup(p.stop)
        return calls

    def test_concurrent_logins_start_exactly_one_process(self):
        calls = self.spy_popen()
        a = self.login_auth("login_hang")
        a.url_wait_s = 0.5
        n = 8
        barrier = threading.Barrier(n)
        results, errors_ = [], []

        def go():
            barrier.wait()
            try:
                results.append(a.login())
            except ConnectError as e:
                errors_.append((e.status, e.code))
        ts = [threading.Thread(target=go) for _ in range(n)]
        for t in ts:
            t.start()
        for t in ts:
            t.join(30)
        self.assertEqual(len(results), 1)
        self.assertEqual(errors_, [(409, "login_in_progress")] * (n - 1))
        self.assertEqual(len(calls), 1)
        self.assertTrue(a.in_progress())

    def test_a_failed_spawn_frees_the_slot(self):
        a = self.login_auth("login_hang")
        for exc, want in ((OSError("no"), (500, "login_failed")), (FileNotFoundError("gone"), (409, "not_installed"))):
            with mock.patch.object(codex_auth.CodexSpawner, "popen", side_effect=exc):
                with self.assertRaises(ConnectError) as cm:
                    a.login()
            self.assertEqual((cm.exception.status, cm.exception.code), want)
            self.assertFalse(a.in_progress())
        out = a.login()                                                          # 실패 뒤 새 로그인을 시작할 수 있다
        self.assertTrue(a.in_progress())
        self.assertEqual(a.login_state(out["login_id"])["state"], "awaiting_browser")

    def test_a_thread_start_failure_ends_the_flow_and_the_process(self):
        a = self.login_auth("login_hang")
        real = threading.Thread.start

        def start(self_):
            if self_.name == "wask-codex-login-out":
                raise RuntimeError("can't start new thread")
            return real(self_)
        with mock.patch.object(threading.Thread, "start", start):
            with self.assertRaises(ConnectError) as cm:
                a.login()
        self.assertEqual((cm.exception.status, cm.exception.code), (500, "login_failed"))
        flow = a._flow
        self.assertTrue(flow.finished())
        self.assertEqual(flow.view(), {"state": "failed", "error_code": "login_failed"})
        self.assertFalse(a.in_progress())                                        # 영구히 진행 중으로 남지 않는다
        self.assertIsNotNone(flow.proc.poll())                                   # 만든 프로세스도 끝났다
        out = a.login()                                                          # 새 로그인이 된다
        self.assertTrue(a.in_progress())
        self.assertNotEqual(out["login_id"], flow.id)

    def test_the_watch_thread_start_failure_ends_the_flow_too(self):
        a = self.login_auth("login_hang")
        real = threading.Thread.start

        def start(self_):
            if self_.name == "wask-codex-login-watch":
                raise RuntimeError("can't start new thread")
            return real(self_)
        with mock.patch.object(threading.Thread, "start", start):
            with self.assertRaises(ConnectError):
                a.login()
        flow = a._flow
        self.assertTrue(flow.finished())
        self.assertFalse(a.in_progress())
        self.assertIsNotNone(flow.proc.poll())

    # ---- 인증 주소 선택
    def test_an_address_with_an_auth_hint_wins_over_an_earlier_docs_address(self):
        a = self.login_auth("login_two_urls")
        out = a.login()
        self.assertEqual(out["url"], self.URL)
        self.assertEqual(a.login_state(out["login_id"])["url"], self.URL)

    def test_a_later_docs_address_does_not_replace_the_auth_address(self):
        a = self.login_auth("login_url_then_docs")
        out = a.login()
        self.assertEqual(out["url"], self.URL)
        time.sleep(0.5)
        self.assertEqual(a.login_state(out["login_id"])["url"], self.URL)

    def test_without_any_hint_the_first_valid_address_is_used_after_the_wait(self):
        a = self.login_auth("login_docs_only")
        a.url_wait_s = 1.0
        t = time.time()
        out = a.login()
        self.assertGreaterEqual(time.time() - t, 0.9)                               # 단서 있는 주소를 기다린다
        self.assertEqual(out["url"], "https://docs.example.invalid/help")
        self.assertEqual(a.login_state(out["login_id"])["url"], "https://docs.example.invalid/help")

    # ---- 설치 형태
    def test_a_cmd_wrapper_install_is_refused_with_its_own_code(self):
        if os.name != "nt":
            self.skipTest("Windows 전용 규칙")
        wrapper = Path(self.tmp) / "codex.cmd"
        wrapper.write_text("@echo off\r\n", encoding="utf-8")
        a, ctx = make(custom=[str(wrapper)])
        self.autos.append(a)
        self.assertEqual(a.locator.find().query_ok, False)
        with self.assertRaises(ConnectError) as cm:
            a.login()
        self.assertEqual((cm.exception.status, cm.exception.code), (409, "cli_unsupported_install"))
        self.assertIn("codex.exe", cm.exception.message)
        self.assertFalse(a.in_progress())


class KnownDirsDoNotLeakTest(unittest.TestCase):
    def test_injected_environ_never_falls_back_to_the_real_home(self):
        home = Path(tempfile.mkdtemp(prefix="wowf_codex_home_", dir=TMP_ROOT))
        marker = home / "AppData" / "Local" / "Programs" / "OpenAI" / "Codex" / "bin" / "codex.exe"
        marker.parent.mkdir(parents=True)
        marker.write_bytes(b"MZ")
        npm = home / "AppData" / "Roaming" / "npm"
        npm.mkdir(parents=True)
        (npm / "codex.cmd").write_text("@echo off\n", encoding="utf-8")
        old = {k: os.environ.get(k) for k in ("USERPROFILE", "HOME", "LOCALAPPDATA", "APPDATA")}
        try:
            os.environ.update(USERPROFILE=str(home), HOME=str(home))
            os.environ.pop("LOCALAPPDATA", None)
            os.environ.pop("APPDATA", None)
            self.assertEqual(codex_auth.known_dirs({}), [])
            self.assertEqual(codex_auth.known_dirs({"USERPROFILE": str(home), "HOME": str(home)}), [])
            loc = codex_auth.CodexLocator(environ={})
            self.assertIsNone(loc.find())
            a = codex_auth.CodexAuth(spawn.build_auth_context(environ={}, terminal_fn=no_terminal))
            self.assertEqual(a.status().state, "not_installed")
        finally:
            for k, v in old.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

    def test_only_the_injected_variables_are_used(self):
        env = {"LOCALAPPDATA": "C:/injected/local", "APPDATA": "C:/injected/roaming"}
        self.assertEqual(codex_auth.known_dirs(env), [os.path.join("C:/injected/local", "Programs", "OpenAI", "Codex", "bin"),
                                                      os.path.join("C:/injected/roaming", "npm")])


class FailureRecheckTest(unittest.TestCase):
    def test_should_recheck_targets_unclassified_failures_only(self):
        S = codex_auth.CodexAuth.should_recheck
        self.assertTrue(S({"ok": False, "error": "no result (exit 1)"}))
        self.assertTrue(S({"ok": False, "error": "exit 3: x"}))
        self.assertTrue(S({"ok": False, "error": "turn_failed"}))
        self.assertFalse(S({"ok": False, "error": "rate_limited"}))
        self.assertFalse(S({"ok": False, "error": "no result (exit 1)", "error_kind": "auth_required"}))
        self.assertFalse(S({"ok": True}))
        self.assertFalse(S(None))

    def test_classify_failure(self):
        C = codex_auth.CodexAuth.classify_failure
        self.assertEqual(C({}, RouteStatus("logged_out")), {"error_kind": errors.AUTH_REQUIRED})
        self.assertEqual(C({}, RouteStatus("expired")), {"error_kind": errors.AUTH_REQUIRED})
        self.assertEqual(C({}, RouteStatus("policy_blocked")), {"error_kind": errors.POLICY_BLOCKED})
        self.assertEqual(C({}, RouteStatus("logged_in")), {})
        self.assertEqual(C({}, RouteStatus("unknown")), {})


class BlockTest(unittest.TestCase):
    def test_block_is_sticky_and_skips_the_process(self):
        a, ctx = make("logged_in")
        self.assertIsNone(a.blocked)
        a.block("isolation_violation")
        with mock.patch("subprocess.Popen", side_effect=AssertionError("차단 중에는 상태 명령도 돌리지 않는다")):
            s = a.status()
        self.assertEqual((s.state, s.reason), ("policy_blocked", "isolation_violation"))
        self.assertEqual(s.message, errors.MESSAGES[errors.ISOLATION_VIOLATION])
        self.assertEqual(a.blocked, "isolation_violation")
        self.assertEqual(a.status().state, "policy_blocked")          # 다시 확인해도 풀리지 않는다

    def test_blocked_status_view_has_names_only(self):
        a, ctx = make("logged_in", env=keyed_env())
        a.block()
        v = a.blocked_status().view()
        self.assertEqual(v["state"], "policy_blocked")
        self.assertIn("OPENAI_API_KEY", v["env_keys"])
        self.assertNotIn(SENTINEL, json.dumps(v))


class ErrorCodesTest(unittest.TestCase):
    def test_executor_codes_equal_connect_errors(self):
        from wask.executors import codex_cli as cx
        self.assertEqual((cx.E_CLI_MISSING, cx.E_AUTH_REQUIRED, cx.E_RATE_LIMITED, cx.E_TRANSIENT_NETWORK, cx.E_ISOLATION_VIOLATION,
                          cx.E_UNSUPPORTED),
                         (errors.CLI_MISSING, errors.AUTH_REQUIRED, errors.RATE_LIMITED, errors.TRANSIENT_NETWORK, errors.ISOLATION_VIOLATION,
                          errors.UNSUPPORTED_CAPABILITY))
        for code in cx.SPAWN_REFUSALS:
            self.assertIn(code, errors.QUERY_KINDS)


if __name__ == "__main__":
    unittest.main()
