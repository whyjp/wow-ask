"""claude.cli 웹 로그인(docs/36e 4.2, 36b 5절): `claude auth login --claudeai` 를 창 없는 자식으로 돌려 인증 주소를 `url` 로 돌려준다.
가짜 CLI(testdata/fake_cli/fake_cli.py)로만 돈다. 실제 claude 를 부르지 않고 터미널 창도 열지 않는다.

python -X utf8 -m unittest test_claude_login   (tools/wowf_ask 폴더에서)
공용 흐름(`wask/connect/web_login.py`)은 codex 쪽 시험(test_codex_auth)도 같은 코드를 지난다. 이 파일은 claude 쪽 연결(인자·성공 판정·로그아웃·runtime)을 본다.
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

import wask.service as sv  # noqa: E402
from wask.connect import claude_cli_auth, cli_locate, jobobj, routes, spawn, web_login  # noqa: E402
from wask.connect.errors import ConnectError  # noqa: E402
from wask.connect.runtime import ConnectRuntime  # noqa: E402
from wask.connect.model_directory import ModelDirectory  # noqa: E402
from wask.connect.status import RouteStatus, StatusCache  # noqa: E402

TMP_ROOT = os.environ.get("WASK_TEST_TMP") or None
FAKE = HERE / "testdata" / "fake_cli" / "fake_cli.py"
SENTINEL = "sk-test-SENTINEL-not-a-real-key"
URL = "https://auth.example.invalid/oauth/authorize?client_id=x&state=abc123"


def no_terminal(*a, **k):
    raise AssertionError("실제 터미널을 열면 안 된다")


def make(scenario="login_ok", *, env=None, extra=(), custom=None):
    env = dict(os.environ if env is None else env)
    loc = cli_locate.CliLocator(cli_locate.CLAUDE, environ=env, custom=custom if custom is not None else [sys.executable, str(FAKE), "--scenario", scenario, *extra])
    sp = spawn.ChildSpawner(loc, environ=env)
    ctx = spawn.build_auth_context(environ=env, locator=loc, spawner=sp, terminal_fn=no_terminal)
    return claude_cli_auth.ClaudeCliAuth(ctx), ctx


class WebLoginTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="wowf_claude_login_", dir=TMP_ROOT)
        self.autos = []
        self.addCleanup(self.cleanup_flows)

    def cleanup_flows(self):
        for a in self.autos:
            f = a._flow
            if f is not None and not f.finished():
                f.cancelled.set()
                web_login.end(f.proc)
                f.done.wait(5)

    def login_auth(self, scenario, *, record=False, env=None):
        extra = ("--record", str(Path(self.tmp) / "login_record.json")) if record else ()
        extra += ("--pidfile", str(Path(self.tmp) / "pids.json"))
        a, ctx = make(scenario, extra=extra, env=env)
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

    # ---- 응답과 자식 프로세스
    def test_response_shape_and_the_constant_arguments(self):
        seen = {}
        real = spawn.ChildSpawner.popen

        def spy(self_, cmd, **kw):
            seen.update(kw, cmd=list(cmd), popen_cls=self_._popen_cls)
            return real(self_, cmd, **kw)
        with mock.patch.object(spawn.ChildSpawner, "popen", spy):
            a = self.login_auth("login_ok", record=True, env={**os.environ, "ANTHROPIC_API_KEY": SENTINEL})
            out = a.login()
            self.wait_state(a, out["login_id"], ("succeeded", "failed"))
        self.assertEqual(set(out), {"kind", "login_id", "receive", "expires_at", "url"})
        self.assertEqual((out["kind"], out["receive"], out["url"]), ("browser", "loopback", URL))
        self.assertGreater(out["expires_at"], time.time())
        self.assertEqual(seen["cmd"], ["claude", "auth", "login", "--claudeai"])
        self.assertIs(seen["stdin"], subprocess.DEVNULL)
        self.assertIs(seen["stderr"], subprocess.STDOUT)
        self.assertTrue(seen["creationflags"] & jobobj.CREATE_NO_WINDOW)
        self.assertIs(seen["popen_cls"], subprocess.Popen)                      # 잡 오브젝트 없음
        rec = json.loads((Path(self.tmp) / "login_record.json.login").read_text(encoding="utf-8"))
        self.assertTrue(rec["stdin_empty"])
        self.assertFalse(rec["env_has_auth"])                                    # 자식 환경에서 인증 변수를 뺐다
        self.assertEqual(rec["args"], ["auth", "login", "--claudeai"])

    def test_success_needs_exit_zero_and_a_logged_in_status(self):
        a = self.login_auth("login_ok")
        lid = a.login()["login_id"]
        self.assertEqual(self.wait_state(a, lid, ("succeeded", "failed"))["state"], "succeeded")
        self.assertFalse(a.in_progress())
        a2 = self.login_auth("login_ok_status_out")                 # 종료 코드 0 이어도 상태 명령이 로그인됨이 아니면 성공이 아니다
        st = self.wait_state(a2, a2.login()["login_id"], ("succeeded", "failed"))
        self.assertEqual((st["state"], st["error_code"]), ("failed", "login_failed"))
        a3 = self.login_auth("login_ok_expiring")                   # 만료가 가까워도(expiring) 방금 한 로그인은 성공이다
        self.assertEqual(self.wait_state(a3, a3.login()["login_id"], ("succeeded", "failed"))["state"], "succeeded")

    def test_nonzero_exit_fails_and_does_not_even_ask_the_status_command(self):
        calls = []
        real = spawn.ChildSpawner.probe

        def spy(self_, located, args, timeout=None):
            if tuple(args) == claude_cli_auth.STATUS_ARGS:
                calls.append(1)
            return real(self_, located, args, timeout)
        with mock.patch.object(spawn.ChildSpawner, "probe", spy):
            a = self.login_auth("login_fail_logged_in")             # 이미 로그인된 사용자의 로그인 프로세스가 비정상 종료해도 성공이 아니다
            cache = StatusCache()
            a.ctx.status_cache = cache
            st = self.wait_state(a, a.login()["login_id"], ("succeeded", "failed"))
        self.assertEqual((st["state"], st["error_code"]), ("failed", "login_failed"))
        self.assertEqual(calls, [])
        self.assertEqual(cache.get("claude.cli").state, "unknown")

    def test_success_checks_the_status_command_once_and_writes_the_status_cache(self):
        calls = []
        real = spawn.ChildSpawner.probe

        def spy(self_, located, args, timeout=None):
            if tuple(args) == claude_cli_auth.STATUS_ARGS:
                calls.append(1)
            return real(self_, located, args, timeout)
        with mock.patch.object(spawn.ChildSpawner, "probe", spy):
            a = self.login_auth("login_ok")
            cache = StatusCache()
            cache.set("claude.cli", RouteStatus("logged_out", checked_at=time.time() - 5))
            a.ctx.status_cache = cache
            lid = a.login()["login_id"]
            self.assertEqual(self.wait_state(a, lid, ("succeeded", "failed"))["state"], "succeeded")
        self.assertEqual(len(calls), 1)
        st = cache.get("claude.cli")
        self.assertEqual((st.state, st.version), ("logged_in", "2.1.337"))
        self.assertGreater(st.checked_at, time.time() - 30)

    def test_a_failed_confirmation_ends_the_flow_as_failed(self):
        class Boom(StatusCache):
            def set(self, route_id, st):
                raise RuntimeError("cache down")
        a = self.login_auth("login_ok")
        a.ctx.status_cache = Boom()
        st = self.wait_state(a, a.login()["login_id"], ("succeeded", "failed"))
        self.assertEqual((st["state"], st["error_code"]), ("failed", "login_failed"))
        self.assertFalse(a.in_progress())

    # ---- 취소·시간 초과·중복
    def test_cancel_ends_the_child_and_frees_the_slot(self):
        a = self.login_auth("login_hang")
        out = a.login()
        proc = a._flow.proc
        self.assertIsNone(proc.poll())
        self.assertEqual(a.login_cancel(out["login_id"]), {"state": "cancelled"})
        self.assertIsNotNone(proc.poll())
        self.assertFalse(a.in_progress())
        self.assertEqual(a.login_cancel(out["login_id"]), {"state": "cancelled"})
        self.assertIsNotNone(a.login()["login_id"])                              # 새 로그인을 시작할 수 있다
        with self.assertRaises(ConnectError) as cm:
            a.login_cancel("nope")
        self.assertEqual((cm.exception.status, cm.exception.code), (404, "not_found"))
        self.assertIsNone(a.login_state("wrong-id"))

    def test_timeout_kills_the_child(self):
        a = self.login_auth("login_hang")
        a.login_timeout_s = 1.0
        out = a.login()
        proc = a._flow.proc
        self.assertEqual(self.wait_state(a, out["login_id"], ("timeout",), timeout=15)["state"], "timeout")
        self.assertIsNotNone(proc.poll())
        self.assertFalse(a.in_progress())

    def test_a_second_login_is_refused_and_concurrent_logins_start_one_process(self):
        calls, lock = [], threading.Lock()
        real = spawn.ChildSpawner.popen

        def spy(self_, cmd, **kw):
            with lock:
                calls.append(list(cmd))
            return real(self_, cmd, **kw)
        with mock.patch.object(spawn.ChildSpawner, "popen", spy):
            a = self.login_auth("login_hang")
            a.url_wait_s = 0.5
            n, barrier, results, errs = 8, threading.Barrier(8), [], []

            def go():
                barrier.wait()
                try:
                    results.append(a.login())
                except ConnectError as e:
                    errs.append((e.status, e.code))
            ts = [threading.Thread(target=go) for _ in range(n)]
            for t in ts:
                t.start()
            for t in ts:
                t.join(30)
        self.assertEqual(len(results), 1)
        self.assertEqual(errs, [(409, "login_in_progress")] * (n - 1))
        self.assertEqual(len(calls), 1)
        self.assertTrue(a.in_progress())

    def test_cancel_kills_the_grandchild_and_a_normal_exit_does_not_kill_anything(self):
        a = self.login_auth("login_grandchild")
        out = a.login()
        pids, end = None, time.time() + 15
        while time.time() < end and pids is None:
            try:
                pids = json.loads((Path(self.tmp) / "pids.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                time.sleep(0.05)
        self.assertIsNotNone(pids, "가짜 claude 가 손자를 띄우지 않았다")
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
        killed = []
        with mock.patch.object(web_login, "end", lambda proc: killed.append(proc.pid)):
            b = self.login_auth("login_ok")
            self.wait_state(b, b.login()["login_id"], ("succeeded", "failed"))
        self.assertEqual(killed, [])                                              # 정상 종료 뒤에는 정리하지 않는다(브라우저를 닫지 않는다)

    # ---- 인증 주소
    def test_url_selection_and_validation(self):
        a = self.login_auth("login_two_urls")
        self.assertEqual(a.login()["url"], URL)                                   # 단서 있는 주소가 앞의 문서 주소를 이긴다
        a = self.login_auth("login_url_then_docs")
        out = a.login()
        time.sleep(0.5)
        self.assertEqual(a.login_state(out["login_id"])["url"], URL)              # 나중 문서 주소가 덮지 못한다
        a = self.login_auth("login_docs_only")
        a.url_wait_s = 1.0
        self.assertEqual(a.login()["url"], "https://docs.example.invalid/help")   # 단서가 없으면 처음 유효한 것
        for scenario in ("login_http_url", "login_bad_urls", "login_no_url"):
            a = self.login_auth(scenario)
            a.url_wait_s = 1.0
            out = a.login()
            self.assertIsNone(out["url"], scenario)
            self.assertNotIn("url", a.login_state(out["login_id"]), scenario)
        self.assertEqual(self.login_auth("login_ansi_url").login()["url"], "https://auth.example.invalid/ansi?a=1&b=2")

    def test_output_is_never_kept_beyond_the_url(self):
        a = self.login_auth("login_flood")
        out = a.login()
        self.wait_state(a, out["login_id"], ("succeeded", "failed"))
        self.assertNotIn("yyyy", repr(vars(a._flow).keys()) + json.dumps(a.login_state(out["login_id"])))
        self.assertEqual(a.login_state(out["login_id"])["state"], "succeeded")

    # ---- 거부
    def test_not_installed_unwired_and_wrapper_installs(self):
        a, ctx = make(custom=["C:/definitely/not/here/claude.exe"])
        with self.assertRaises(ConnectError) as cm:
            a.login()
        self.assertEqual((cm.exception.status, cm.exception.code), (409, "not_installed"))
        self.assertFalse(a.in_progress())
        from wask.connect.status import AuthContext
        with mock.patch("subprocess.Popen", side_effect=AssertionError("연결되지 않은 컨텍스트는 프로세스를 만들지 않는다")):
            with self.assertRaises(ConnectError) as cm:
                claude_cli_auth.ClaudeCliAuth(AuthContext(environ={})).login()
        self.assertEqual(cm.exception.code, "not_implemented")
        if os.name == "nt":
            wrapper = Path(self.tmp) / "claude.cmd"
            wrapper.write_text("@echo off\r\n", encoding="utf-8")
            a, ctx = make(custom=[str(wrapper)])
            with self.assertRaises(ConnectError) as cm:
                a.login()
            self.assertEqual((cm.exception.status, cm.exception.code), (409, "cli_unsupported_install"))
            self.assertIn("claude.exe", cm.exception.message)
            self.assertFalse(a.in_progress())

    def test_a_failed_spawn_and_a_thread_start_failure_free_the_slot(self):
        a = self.login_auth("login_hang")
        for exc, want in ((OSError("no"), (500, "login_failed")), (FileNotFoundError("gone"), (409, "not_installed"))):
            with mock.patch.object(spawn.ChildSpawner, "popen", side_effect=exc):
                with self.assertRaises(ConnectError) as cm:
                    a.login()
            self.assertEqual((cm.exception.status, cm.exception.code), want)
            self.assertFalse(a.in_progress())
        real = threading.Thread.start

        def start(self_):
            if self_.name == "wask-claude-login-out":
                raise RuntimeError("can't start new thread")
            return real(self_)
        with mock.patch.object(threading.Thread, "start", start):
            with self.assertRaises(ConnectError) as cm:
                a.login()
        flow = a._flow
        self.assertEqual((cm.exception.status, cm.exception.code), (500, "login_failed"))
        self.assertTrue(flow.finished())
        self.assertIsNotNone(flow.proc.poll())
        self.assertFalse(a.in_progress())


class RuntimeTest(unittest.TestCase):
    """실제 runtime 경로: 카드의 로그인 종류·진행 표시·성공이 카드 상태를 바꾸는 길, 로그아웃 뒤 상태 재확인."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="wowf_claude_route_", dir=TMP_ROOT)

    def runtime(self, scenario):
        a, ctx = make(scenario, extra=("--pidfile", str(Path(self.tmp) / "p.json")))
        rt = ConnectRuntime(None, None, cache_route=sv.cache_route, environ=ctx.environ, auth_context=ctx, model_dir=ModelDirectory(None))
        return rt, rt.auth("claude.cli")

    def card(self, rt):
        return [r for r in rt.providers_view()["routes"] if r["id"] == "claude.cli"][0]

    def wait(self, rt, lid):
        end = time.time() + 20
        while time.time() < end and rt.login_state("claude.cli", lid)["state"] == "awaiting_browser":
            time.sleep(0.05)
        return rt.login_state("claude.cli", lid)["state"]

    def test_the_route_is_a_web_login(self):
        self.assertEqual(routes.get("claude.cli").auth, "cli_web")
        self.assertEqual(routes.login_kind(routes.get("claude.cli")), "browser")
        rt, auth = self.runtime("login_ok")
        self.assertEqual(self.card(rt)["login"]["kind"], "browser")

    def test_login_success_turns_the_card_to_logged_in_without_a_terminal(self):
        rt, auth = self.runtime("login_ok")
        rt.ctx.terminal = None                                          # 터미널 열기가 없어도 로그인이 된다(열지 않는다)
        auth.url_wait_s = 10.0
        auth_status = auth.status
        auth.status = lambda: RouteStatus("logged_out", checked_at=time.time())    # 서비스 시작 때의 확인이 남긴 캐시
        rt.check("claude.cli")
        self.assertEqual(rt.status.get("claude.cli").state, "logged_out")
        auth.status = auth_status
        out = rt.login("claude.cli")
        self.assertEqual((out["kind"], out["url"]), ("browser", URL))
        self.assertTrue(self.card(rt)["login"]["in_progress"])
        with self.assertRaises(ConnectError) as cm:
            rt.login("claude.cli")
        self.assertEqual(cm.exception.code, "login_in_progress")
        self.assertEqual(self.wait(rt, out["login_id"]), "succeeded")
        card = self.card(rt)
        self.assertEqual(card["status"]["state"], "logged_in")
        self.assertFalse(card["login"]["in_progress"])
        with self.assertRaises(ConnectError) as cm:
            rt.login_state("claude.cli", "nope")
        self.assertEqual(cm.exception.status, 404)

    def test_login_cancel_through_the_runtime(self):
        rt, auth = self.runtime("login_hang")
        auth.url_wait_s = 10.0
        out = rt.login("claude.cli")
        self.assertEqual(rt.login_cancel("claude.cli", out["login_id"]), {"state": "cancelled"})
        self.assertFalse(auth.in_progress())
        self.assertFalse(self.card(rt)["login"]["in_progress"])

    def test_logout_through_the_runtime_rechecks_the_status(self):
        rt, auth = self.runtime("logged_in")
        rt.check("claude.cli")
        states = iter([RouteStatus("logged_out", checked_at=time.time())])
        real = auth.status
        auth.status = lambda: next(states, None) or real()
        out = rt.logout("claude.cli")
        self.assertEqual(out, {"kind": "cli"})
        self.assertEqual(rt.status.get("claude.cli").state, "logged_out")      # 캐시를 비우고 바로 다시 확인했다(폴링 없음)

    def test_a_failed_logout_command_still_refreshes_the_card_and_raises(self):
        rt, auth = self.runtime("logout_fail")
        rt.check("claude.cli")
        with self.assertRaises(ConnectError) as cm:
            rt.logout("claude.cli")
        self.assertEqual((cm.exception.status, cm.exception.code), (502, "logout_failed"))


if __name__ == "__main__":
    unittest.main()
