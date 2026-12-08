"""openai.siwc 인증(docs/36g 6절 W3·W4, 36e 3.2~3.4): PKCE·루프백 받기·동적 등록·DPAPI vault·갱신·폐기·모델 목록, Route 등록과 개발 스위치.

모의 인증 서버(testdata/mock_oauth.py, 127.0.0.1)와 가짜 브라우저(승인 주소를 읽고 콜백 주소로 바로 GET)로만 돈다.
네트워크 가드(testdata/net_guard.py)가 루프백 밖 이름 해석·접속을 막는다(auth.openai.com·api.openai.com 호출 0회의 근거).
"""
import dataclasses
import hashlib
import http.client
import json
import os
import socket
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from urllib.parse import parse_qs, urlencode, urlsplit

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "testdata"))

import net_guard  # noqa: E402
from wask.connect import errors, gate, model_tiers, routes  # noqa: E402
from wask.connect import siwc_auth as sa  # noqa: E402
from wask.connect.errors import ConnectError  # noqa: E402
from wask.connect.oauth import adapters, pkce, receive, refresh, vault  # noqa: E402
from wask.connect.status import AuthContext, StatusCache  # noqa: E402
from mock_oauth import MODELS, REVOKE, SCOPE, TOKEN, MockOAuth, id_token, token_body  # noqa: E402

TMP = os.environ.get("WASK_TEST_TMP") or None
DPAPI = sys.platform == "win32"      # Windows 면 DPAPI 가 있어야 한다(없으면 시험이 실패해야지 건너뛰면 안 된다)
ISSUED = "oaiapp_test_1"


def setUpModule():
    net_guard.install()


def tearDownModule():
    net_guard.uninstall()


def get(url: str):
    u = urlsplit(url)
    c = http.client.HTTPConnection(u.hostname, u.port, timeout=5)
    try:
        c.request("GET", u.path + ("?" + u.query if u.query else ""))
        r = c.getresponse()
        return r.status, r.read()
    finally:
        c.close()


class Browser:
    """가짜 브라우저: 승인 주소의 값을 기록하고 `answer(params) -> 콜백 쿼리 dict | None` 대로 콜백 주소를 연다."""

    def __init__(self, answer):
        self.answer = answer
        self.params = None

    def __call__(self, url):
        self.url = url
        self.params = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
        q = self.answer(self.params)
        if q is not None:
            threading.Thread(target=get, args=(self.params["redirect_uri"] + "?" + urlencode(q),), daemon=True).start()


def ok_callback(client_id=ISSUED):
    def answer(p):
        q = {"code": "code-1", "state": p["state"], "scope": SCOPE}
        if client_id is not None:
            q["client_id"] = client_id
        return q
    return answer


@unittest.skipUnless(DPAPI, "DPAPI 필요(Windows)")
class SiwcAuthTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(dir=TMP))
        self.srv = MockOAuth()
        self.srv.__enter__()
        self.addCleanup(self.srv.__exit__)
        o = self.srv.origin
        self.adapter = dataclasses.replace(adapters.SIWC, authorize_url=o + "/api/accounts/authorize", token_url=o + TOKEN,
                                           revoke_url=o + REVOKE, models_url=o + MODELS)
        self.now = [time.time()]
        self.status_cache = StatusCache()

    def auth(self, browser=None, **kw):
        ctx = AuthContext(paths=SimpleNamespace(shell_dir=self.tmp), clock=lambda: self.now[0], environ={}, status_cache=self.status_cache)
        return sa.SiwcAuth(ctx, adapter=self.adapter, open_browser=browser, receive_timeout_s=kw.pop("timeout", 10), **kw)

    def token_hook(self, browser, access="acc-1", refresh_tok="ref-1", scope=SCOPE, status=200, nonce=None, aud=None, sub="user-sub-1"):
        def hook(form):
            if status != 200:
                return {"status": status, "body": {"error": "invalid_grant"}}
            idt = id_token(aud or form["client_id"], nonce or browser.params["nonce"], sub=sub)
            return {"status": 200, "body": token_body(access, refresh_tok, idt, scope)}
        self.srv.hooks[TOKEN] = hook

    def wait_done(self, a, lid, limit=8.0):
        t0 = time.monotonic()
        while time.monotonic() - t0 < limit:
            st = a.login_state(lid)
            if st["state"] not in sa.ACTIVE:
                return st
            time.sleep(0.02)
        self.fail("login did not finish")

    def login_ok(self, a=None, browser=None):
        browser = browser or Browser(ok_callback())
        a = a or self.auth(browser)
        a._open = browser
        self.token_hook(browser)
        out = a.login()
        return a, browser, out, self.wait_done(a, out["login_id"])

    # ---- 로그인
    def test_new_registration_happy_path(self):
        a, b, out, st = self.login_ok()
        self.assertEqual(st, {"state": "succeeded"})
        self.assertEqual((out["kind"], out["receive"]), ("browser", "loopback"))
        p = b.params
        self.assertEqual(p["client_id"], "dynamic_agent_client")
        self.assertEqual(p["agent_name_hint"], adapters.SIWC.agent_name_hint)
        self.assertTrue(p["ext_agent_host_id"].startswith("urn:uuid:"))
        self.assertRegex(p["redirect_uri"], r"^http://127\.0\.0\.1:\d+/auth/callback$")
        self.assertEqual(p["scope"].split(), list(adapters.SIWC.scopes))
        self.assertEqual((p["resource"], p["response_type"], p["code_challenge_method"]), ("https://api.openai.com/v1", "code", "S256"))
        self.assertNotIn("id_token_hint", p)
        form = self.srv.of(TOKEN)[0][3]
        self.assertEqual(form["grant_type"], "authorization_code")
        self.assertEqual(form["client_id"], ISSUED)                     # 발급 client_id 로 교환한다
        self.assertEqual(form["redirect_uri"], p["redirect_uri"])
        self.assertEqual(form["resource"], "https://api.openai.com/v1")
        self.assertEqual(pkce.challenge(form["code_verifier"]), p["code_challenge"])
        st = a.status()
        self.assertEqual(st.state, "logged_in")
        rec = a.vault.read(sa.VAULT_KEY)
        self.assertEqual((rec["client_id"], rec["subject"], rec["plan"]), (ISSUED, "user-sub-1", True))
        raw = a.vault.path(sa.VAULT_KEY).read_bytes()
        for secret in (b"acc-1", b"ref-1", ISSUED.encode()):
            self.assertNotIn(secret, raw)                                # 평문이 아니다
        self.assertEqual(self.status_cache.get(sa.ROUTE).state, "logged_in")
        self.assertEqual(a.host_id(), self.auth().host_id())             # 설치별 id 는 고정
        # 재로그인: 발급 client_id, 앱 이름 없음
        b2 = Browser(ok_callback(None))
        a2, b2, _o, st2 = self.login_ok(self.auth(), b2)
        self.assertEqual(st2["state"], "succeeded")
        self.assertEqual(b2.params["client_id"], ISSUED)
        self.assertNotIn("agent_name_hint", b2.params)
        self.assertEqual(b2.params["ext_agent_host_id"], p["ext_agent_host_id"])

    def test_registration_saved_before_exchange(self):
        b = Browser(ok_callback())
        a = self.auth(b)
        self.token_hook(b, status=400)
        st = self.wait_done(a, a.login()["login_id"])
        self.assertEqual(st, {"state": "failed", "error_code": "code_expired"})
        rec = a.vault.read(sa.VAULT_KEY)
        self.assertEqual((rec["client_id"], rec["state"]), (ISSUED, "registered"))
        self.assertNotIn("access_token", rec)
        self.assertEqual(a.status().state, "logged_out")
        b2 = Browser(lambda p: None)
        a._open = b2
        out = a.login()
        self.assertEqual(b2.params["client_id"], ISSUED)                # 다시 등록하지 않는다
        a.login_cancel(out["login_id"])

    def test_state_mismatch_no_exchange(self):
        b = Browser(lambda p: {"code": "c", "state": "other", "client_id": ISSUED})
        a = self.auth(b)
        st = self.wait_done(a, a.login()["login_id"])
        self.assertEqual(st, {"state": "failed", "error_code": errors.LOGIN_STATE_MISMATCH})
        self.assertEqual(self.srv.of(TOKEN), [])
        self.assertIsNone(a.vault.read(sa.VAULT_KEY))

    def test_registration_incomplete(self):
        for cid in (None, "dynamic_agent_client"):
            b = Browser(ok_callback(cid))
            a = self.auth(b)
            st = self.wait_done(a, a.login()["login_id"])
            self.assertEqual(st, {"state": "failed", "error_code": "registration_incomplete"}, cid)
        self.assertEqual(self.srv.of(TOKEN), [])
        self.assertIsNone(a.vault.read(sa.VAULT_KEY))                   # 진입점 값은 저장하지 않는다

    def test_reauth_client_mismatch(self):
        a, _b, _o, _st = self.login_ok()
        n = len(self.srv.of(TOKEN))
        b = Browser(ok_callback("oaiapp_other"))
        a._open = b
        st = self.wait_done(a, a.login()["login_id"])
        self.assertEqual(st, {"state": "failed", "error_code": "client_mismatch"})
        self.assertEqual(len(self.srv.of(TOKEN)), n)
        self.assertEqual(a.vault.read(sa.VAULT_KEY)["client_id"], ISSUED)

    def test_account_mismatch_on_reauth(self):
        a, _b, _o, _st = self.login_ok()
        b = Browser(ok_callback(None))
        a._open = b
        self.token_hook(b, sub="someone-else")
        st = self.wait_done(a, a.login()["login_id"])
        self.assertEqual(st["error_code"], "account_mismatch")
        self.assertEqual(a.vault.read(sa.VAULT_KEY)["access_token"], "acc-1")

    def test_id_token_checks(self):
        for kw in ({"nonce": "wrong"}, {"aud": "oaiapp_x"}):
            b = Browser(ok_callback())
            a = self.auth(b)
            self.token_hook(b, **kw)
            st = self.wait_done(a, a.login()["login_id"])
            self.assertEqual(st["error_code"], "id_token_invalid", kw)
            self.assertNotIn("access_token", a.vault.read(sa.VAULT_KEY))
        self.assertIsNone(sa.check_id_token(id_token("c", "n", exp=time.time() - 10), issuer=adapters.SIWC.issuer, client_id="c",
                                            nonce="n", now=time.time()))
        self.assertIsNone(sa.check_id_token(id_token("c", "n", iss="https://evil.test"), issuer=adapters.SIWC.issuer, client_id="c",
                                            nonce="n", now=time.time()))
        self.assertIsNotNone(sa.check_id_token(id_token("c", "n"), issuer=adapters.SIWC.issuer, client_id="c", nonce="n", now=time.time()))

    def test_plan_scope_missing(self):
        b = Browser(ok_callback())
        a = self.auth(b)
        self.token_hook(b, scope="openid profile email offline_access")
        st = self.wait_done(a, a.login()["login_id"])
        self.assertEqual(st["error_code"], "plan_usage_disabled")
        s = a.status()
        self.assertEqual((s.state, s.reason), ("expired", "plan_usage_disabled"))
        creds, _r = a.credential_provider()
        with self.assertRaises(PermissionError):
            creds()
        g = gate.check_infer(sa.ROUTE, {"ack": {"transfer": {"openai": {"version": "36d-7.2-1"}}}}, status=s)
        self.assertEqual((g.passed, g.reason), (False, errors.AUTH_REQUIRED))
        self.assertTrue(gate.check_login(sa.ROUTE, {}, status=s).passed)       # 다시 로그인할 수 있다

    def test_access_denied_and_cancel_and_timeout(self):
        b = Browser(lambda p: {"error": "access_denied", "state": p["state"]})
        a = self.auth(b)
        self.assertEqual(self.wait_done(a, a.login()["login_id"])["error_code"], "access_denied")
        a2 = self.auth(Browser(lambda p: None))
        out = a2.login()
        self.assertTrue(a2.in_progress())
        with self.assertRaises(ConnectError) as cm:
            a2.login()
        self.assertEqual(cm.exception.code, "login_in_progress")
        self.assertEqual(a2.login_cancel(out["login_id"]), {"state": "cancelled"})
        self.assertFalse(a2.in_progress())
        a3 = self.auth(Browser(lambda p: None), timeout=0.3)
        st = self.wait_done(a3, a3.login()["login_id"])
        self.assertEqual(st, {"state": "timeout", "error_code": errors.LOGIN_TIMEOUT})
        self.assertEqual(self.srv.of(TOKEN), [])

    def test_disabled_before_exchange(self):
        b = Browser(ok_callback())
        a = self.auth(b)
        a.ctx.environ = {gate.DISABLE_ENV: sa.ROUTE}
        self.token_hook(b)
        st = self.wait_done(a, a.login()["login_id"])
        self.assertEqual(st["error_code"], "policy_blocked")
        self.assertEqual(self.srv.of(TOKEN), [])

    def test_port_occupied(self):
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        s.listen(1)
        self.addCleanup(s.close)
        busy = s.getsockname()[1]
        r = receive.LoopbackReceiver("/auth/callback", (busy, 0), timeout_s=1)
        self.assertNotEqual(r.port, busy)
        r.close()
        with self.assertRaises(receive.PortUnavailable):
            receive.LoopbackReceiver("/auth/callback", (busy,), timeout_s=1)
        self.adapter = dataclasses.replace(self.adapter, ports=(busy,))
        with self.assertRaises(ConnectError) as cm:
            self.auth(Browser(lambda p: None)).login()
        self.assertEqual((cm.exception.status, cm.exception.code), (503, "port_unavailable"))

    def test_receiver_ignores_other_paths(self):
        r = receive.LoopbackReceiver("/auth/callback", (0,), timeout_s=3)
        self.assertEqual(get(f"http://127.0.0.1:{r.port}/other?code=x")[0], 404)
        threading.Timer(0.1, lambda: get(r.redirect_uri + "?code=c&state=s")).start()
        self.assertEqual(r.wait(), {"code": "c", "state": "s"})
        with self.assertRaises(OSError):
            get(r.redirect_uri + "?code=again")                          # 한 번 받으면 닫는다

    # ---- 갱신
    def _logged_in(self):
        a, _b, _o, _st = self.login_ok()
        return a

    def test_refresh_near_expiry_rotates_and_persists(self):
        a = self._logged_in()
        self.srv.hooks[TOKEN] = lambda form: {"status": 200, "body": token_body("acc-2", "ref-2", None)}
        creds, _r = a.credential_provider()
        self.assertEqual(creds(), {"Authorization": "Bearer acc-1"})     # 만료까지 1시간: 갱신하지 않는다
        self.assertEqual(len(self.srv.of(TOKEN)), 1)
        self.now[0] += 3600 - 200                                        # 만료 5분 안
        self.assertEqual(creds(), {"Authorization": "Bearer acc-2"})
        form = self.srv.of(TOKEN)[1][3]
        self.assertEqual(form, {"grant_type": "refresh_token", "client_id": ISSUED, "refresh_token": "ref-1",
                                "resource": "https://api.openai.com/v1"})   # scope 를 보내지 않는다
        rec = a.vault.read(sa.VAULT_KEY)
        self.assertEqual((rec["access_token"], rec["refresh_token"]), ("acc-2", "ref-2"))

    def test_force_refresh_cas_and_single_run(self):
        a = self._logged_in()
        calls = []

        def hook(form):
            calls.append(form["refresh_token"])
            time.sleep(0.2)
            return {"status": 200, "body": token_body(f"acc-{len(calls) + 1}", f"ref-{len(calls) + 1}", None)}
        self.srv.hooks[TOKEN] = hook
        _c, refresh_fn = a.credential_provider()
        c1, r1 = a.credential_provider()
        c1()
        c2, r2 = a.credential_provider()
        c2()
        ts = [threading.Thread(target=r1), threading.Thread(target=r2)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        self.assertEqual(calls, ["ref-1"])                               # 같은 실패 토큰의 갱신은 한 번(잠금 뒤 다시 읽기)
        self.assertEqual(a.vault.read(sa.VAULT_KEY)["access_token"], "acc-2")

    def test_invalid_grant_expires(self):
        a = self._logged_in()
        self.srv.hooks[TOKEN] = lambda form: {"status": 400, "body": {"error": "invalid_grant"}}
        creds, refresh_fn = a.credential_provider()
        creds()
        self.assertFalse(refresh_fn())
        rec = a.vault.read(sa.VAULT_KEY)
        self.assertEqual(rec["state"], "expired")
        for k in ("access_token", "refresh_token", "id_token"):
            self.assertNotIn(k, rec)
        self.assertEqual(rec["client_id"], ISSUED)
        self.assertEqual(a.status().state, "expired")
        with self.assertRaises(refresh.Expired):
            creds()
        self.assertEqual(self.status_cache.get(sa.ROUTE).state, "expired")

    def test_transient_refresh_keeps_tokens(self):
        a = self._logged_in()
        self.srv.hooks[TOKEN] = lambda form: {"status": 503, "body": {"error": "temporarily_unavailable"}}
        _c, refresh_fn = a.credential_provider()
        self.assertFalse(refresh_fn())
        self.assertEqual(a.vault.read(sa.VAULT_KEY)["refresh_token"], "ref-1")

    # ---- 로그아웃
    def test_logout_revokes_and_keeps_registration(self):
        a = self._logged_in()
        self.srv.hooks[REVOKE] = lambda form: {"status": 200, "body": ""}
        self.assertEqual(a.logout(), {"revoked": True, "deleted": True})
        form = self.srv.of(REVOKE)[0][3]
        self.assertEqual(form, {"token": "ref-1", "token_type_hint": "refresh_token", "client_id": ISSUED})
        rec = a.vault.read(sa.VAULT_KEY)
        self.assertNotIn("access_token", rec)
        self.assertEqual((rec["client_id"], rec["subject"]), (ISSUED, "user-sub-1"))
        self.assertEqual(a.status().state, "logged_out")

    def test_logout_revoke_failure(self):
        a = self._logged_in()
        self.srv.hooks[REVOKE] = lambda form: {"status": 502, "body": ""}
        self.assertEqual(a.logout(), {"revoked": False, "deleted": True})
        self.assertEqual(len(self.srv.of(REVOKE)), 2)                    # 5xx 는 한 번 더
        self.assertNotIn("refresh_token", a.vault.read(sa.VAULT_KEY))
        self.assertEqual(self.auth().logout(), {"revoked": None, "deleted": True})

    # ---- 모델 목록(W4)
    def test_list_models(self):
        a = self._logged_in()
        body = {"models": [{"slug": "gpt-9.1-sol", "display_name": "GPT-9.1 Sol", "visibility": "list", "supported_in_api": True,
                            "supported_reasoning_levels": [{"effort": "low"}, {"effort": "high"}]},
                           {"slug": "gpt-9.0-luna", "display_name": "GPT-9 Luna", "visibility": "list"},
                           {"slug": "gpt-9.2-sol", "display_name": "hidden", "visibility": "hide"},
                           {"slug": "gpt-9.3-astra", "display_name": "no api", "visibility": "list", "supported_in_api": False}]}
        self.srv.scripts[MODELS] = [{"status": 401, "body": {}}, {"status": 200, "body": body}]
        self.srv.hooks.pop(TOKEN, None)
        self.srv.scripts[TOKEN] = [{"status": 200, "body": token_body("acc-9", "ref-9", None)}]
        text = a.list_models(5)
        got = self.srv.of(MODELS)
        self.assertEqual([r[2]["authorization"] for r in got], ["Bearer acc-1", "Bearer acc-9"])   # 401 이면 갱신 한 번
        entries = model_tiers.parse_listing("openai.siwc", text)
        self.assertEqual([e.id for e in entries], ["gpt-9.1-sol", "gpt-9.0-luna"])
        self.srv.scripts[MODELS] = [{"status": 500, "body": {}}]
        self.assertIsNone(a.list_models(5))

    def test_vault_unavailable_no_plaintext(self):
        def boom(_b):
            raise vault.VaultUnavailable("dpapi")
        v = vault.Vault(self.tmp / "vault", protect=boom, unprotect=boom)
        a = self.auth(Browser(lambda p: None), vault=v)
        a.vault.root.mkdir(parents=True, exist_ok=True)
        with self.assertRaises(vault.VaultUnavailable):
            v.write(sa.VAULT_KEY, {"access_token": "x"})
        self.assertEqual(list(v.root.iterdir()), [])
        a.vault.path(sa.VAULT_KEY).write_bytes(b'{"access_token":"plain"}')
        st = a.status()
        self.assertEqual((st.state, st.reason), ("policy_blocked", "vault_unavailable"))
        self.assertTrue(gate.check_login(sa.ROUTE, {}, status=st).reason == "policy_blocked")
        with self.assertRaises(ConnectError):
            a.login()


class DpapiTest(unittest.TestCase):
    @unittest.skipUnless(DPAPI, "Windows 전용")
    def test_protect_is_not_plaintext(self):
        self.assertTrue(vault.available())
        out = vault.dpapi_protect(b"secret-token-x")
        self.assertNotIn(b"secret-token-x", out)
        self.assertEqual(vault.dpapi_unprotect(out), b"secret-token-x")
        v = vault.Vault(Path(tempfile.mkdtemp(dir=TMP)))
        v.write("k", {"access_token": "secret-token-y"})
        self.assertNotIn(b"secret-token-y", v.path("k").read_bytes())
        self.assertEqual(v.read("k"), {"access_token": "secret-token-y"})

    def test_non_windows_refuses(self):
        with mock.patch.object(vault.sys, "platform", "linux"):
            with self.assertRaises(vault.VaultUnavailable):
                vault.dpapi_protect(b"x")
            self.assertFalse(vault.available())


class NoVaultTest(unittest.TestCase):
    def test_no_paths_is_policy_blocked(self):
        a = sa.SiwcAuth(AuthContext(paths=None, environ={}))
        self.assertEqual(a.status().state, "policy_blocked")
        with self.assertRaises(ConnectError) as cm:
            a.login()
        self.assertEqual(cm.exception.code, "policy_blocked")

    def test_http_refuses_plain_remote(self):
        for url in ("http://auth.openai.com/x", "ftp://127.0.0.1/x", "http://localhost:1/x"):
            with self.assertRaises(sa.HttpError):
                sa.http_call("GET", url)

    def test_http_does_not_follow_redirect(self):
        with MockOAuth({"/r": [{"status": 302, "location": "http://127.0.0.1:9/stolen", "body": ""}]}) as m:
            status, _b = sa.http_call("POST", m.origin + "/r", form={"token": "t"})
        self.assertEqual(status, 302)

    def test_production_constants(self):
        a = adapters.SIWC
        for u in (a.authorize_url, a.token_url, a.revoke_url, a.models_url):
            self.assertTrue(u.startswith("https://auth.openai.com/") or u.startswith("https://api.openai.com/"), u)
        self.assertEqual(a.redirect_path, "/auth/callback")
        self.assertIn(a.plan_scope, a.scopes)
        self.assertEqual(sa.SiwcAuth(AuthContext(paths=None)).receiver_factory.__class__.__name__, "function")


class RouteGateTest(unittest.TestCase):
    """Route 등록과 개발 스위치: 스위치가 없으면 선택·로그인·추론 모두 adapter_missing, 있으면 열린다(관문 기록은 여전히 없음)."""

    def unavailable(self):
        return frozenset(r.id for r in routes.ROUTES if routes.adapter_missing(r.id))

    def test_manifest(self):
        r = routes.get("openai.siwc")
        self.assertEqual((r.provider, r.auth, r.notice, r.label), ("openai", "oauth_pkce", "transfer", "OpenAI · ChatGPT 로그인(SIWC)"))
        self.assertEqual(routes.ROUTE_SIG_FILES["openai.siwc"][:4], ("wask/executors/loop.py", "wask/executors/openai_responses.py",
                                                                    "wask/tool_host.py", "wask/connect/oauth/adapters.py"))
        self.assertIsNone(routes.GATE["openai.siwc"])
        self.assertEqual(routes.login_kind(r), "browser")
        from wask.connect import runtime
        self.assertTrue(runtime.route_web(r))                            # 실행기 클래스의 caps.web
        self.assertTrue(isinstance(runtime._load(r.auth_impl), type))

    def test_dev_switch_matrix(self):
        ack = {"ack": {"transfer": {"openai": {"version": "36d-7.2-1"}}}}
        with mock.patch.dict(os.environ, {routes.DEV_UNGATED_ENV: ""}):
            un = self.unavailable()
            self.assertIn("openai.siwc", un)
            self.assertEqual(gate.check_select("openai.siwc", "default", ack, unavailable=un).reason, errors.ADAPTER_MISSING)
            self.assertEqual(gate.check_login("openai.siwc", ack, unavailable=un).reason, errors.ADAPTER_MISSING)
            self.assertEqual(gate.check_infer("openai.siwc", ack, unavailable=un).reason, errors.ADAPTER_MISSING)
            self.assertIn(routes.BADGE_UNVERIFIED, routes.badges(routes.get("openai.siwc"), False))
        with mock.patch.dict(os.environ, {routes.DEV_UNGATED_ENV: "openai.siwc"}):
            un = self.unavailable()
            self.assertNotIn("openai.siwc", un)
            self.assertTrue(gate.check_select("openai.siwc", "default", ack, unavailable=un).passed)
            self.assertEqual(gate.check_select("openai.siwc", "default", {}, unavailable=un).reason, "notice_required")
            self.assertTrue(gate.check_login("openai.siwc", ack, unavailable=un).passed)
            self.assertTrue(gate.check_infer("openai.siwc", ack, unavailable=un).passed)
            self.assertIn(routes.BADGE_UNVERIFIED, routes.badges(routes.get("openai.siwc"), False))
        with mock.patch.dict(os.environ, {routes.DEV_UNGATED_ENV: "codex.cli"}):
            self.assertIn("openai.siwc", self.unavailable())
            self.assertFalse(routes.adapter_missing("codex.cli"))
        self.assertTrue(routes.adapter_missing("claude.oauth"))


class UsageLinkTest(unittest.TestCase):
    def test_manage_usage_link(self):
        from wask import usage
        from wask.executors import openai_responses as orr
        self.assertEqual(usage.MANAGE_LINKS["openai.siwc"], orr.MANAGE_USAGE_URL)
        self.assertEqual(usage.PROVIDER_SHORT["openai.siwc"], "ChatGPT")

        class Store(usage.UsageHub):
            def __init__(self):
                self.collectors, self.store, self.clock = {}, usage.UsageStore(), time.time

            def describe(self, route):
                return {}

            def ready(self, route):
                return True
        v = Store().view("openai.siwc")
        self.assertEqual((v["state"], v["source"], v["manage_url"]), ("unsupported", "none", orr.MANAGE_USAGE_URL))
        self.assertNotIn("manage_url", Store().view("codex.cli"))


class ModelTierTest(unittest.TestCase):
    """W4: SIWC 목록 → 단계·깊이. 모델 id 를 코드에 두지 않고 계열(luna·sol·astra)과 supported_reasoning_levels 로 푼다."""
    LIST = json.dumps({"models": [
        {"slug": "gpt-9.1-sol", "display_name": "Sol 9.1", "visibility": "list", "supported_reasoning_levels": [{"effort": "low"}, {"effort": "high"}]},
        {"slug": "gpt-9.2-sol", "display_name": "Sol 9.2", "visibility": "list", "supported_reasoning_levels": [{"effort": "medium"}]},
        {"slug": "gpt-9.0-luna", "display_name": "Luna", "visibility": "list", "supported_in_api": True},
        {"slug": "gpt-9.9-astra", "display_name": "Astra", "visibility": "list", "supported_in_api": False}]})

    def test_resolve(self):
        e = model_tiers.parse_listing("openai.siwc", self.LIST)
        self.assertEqual([x.id for x in e], ["gpt-9.1-sol", "gpt-9.2-sol", "gpt-9.0-luna"])
        rp = lambda t, eff="default": model_tiers.resolve_pair("openai.siwc", t, eff, e)   # noqa: E731
        self.assertEqual(rp("default")[:3], ("gpt-9.2-sol", "Sol 9.2", "listed"))          # 기본은 미디엄 단계
        self.assertEqual(rp("light")[0], "gpt-9.0-luna")
        self.assertEqual(rp("high")[:3], (None, None, model_tiers.SRC_UNRESOLVED))         # api 밖 항목은 쓰지 않는다
        self.assertEqual(rp("medium", "medium")[3:], ("medium", "applied"))
        self.assertEqual(rp("medium", "high")[3:], (None, "fallback"))                     # 고른 모델이 지원하지 않는 깊이
        self.assertEqual(model_tiers.resolve_pair("openai.siwc", "medium", "default", None)[2], model_tiers.SRC_UNRESOLVED)
        self.assertIsNone(model_tiers.parse_listing("openai.siwc", '{"models": []}'))
        self.assertTrue(model_tiers.RULES["openai.siwc"].requires_model)


if __name__ == "__main__":
    unittest.main()
