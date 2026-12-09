"""`/api/providers*`(docs/36e 6.1)의 HTTP 동작과 쓰기 보안 W1~W7.

- ProviderSecurityCases: P5a 의 부정 시험 표(testdata/security_cases.json)의 사례를 새 쓰기 경로 일곱에 적용한다
  (표 파일은 P5a 소유라 고치지 않고, 대상과 성공 상태만 이 파일이 정한다. docs/36e 수용 기준 (6)).
- ProviderApiTest: 선택·고지·로그인·상태 확인·로그아웃 흐름, 오류 코드, 감사 로그, `PUT /api/settings` 로 선택을 못 바꾸는 것.

python -X utf8 -m unittest test_connect_api   (tools/wowf_ask 폴더에서. 로그인 시도·CLI 실행 없음: 인증 공급자는 가짜)"""
import os as _os_agy
_os_agy.environ.setdefault("WASK_ENABLE_AGY", "1")   # agy 경로는 기본 꺼짐(routes.OPT_IN). 시험은 켠 상태에서 돈다
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import wask.dashboard_server as ds  # noqa: E402
import wask.service as sv  # noqa: E402
import wask.connect.spawn  # noqa: E402,F401  (모듈 안에서 subprocess.Popen 을 가드 함수로 바꾸기 전에 jobobj 가 진짜 Popen 을 상속하도록 먼저 불러 둔다)
import wask.write_guard as wg  # noqa: E402
from wask.audit_log import FIELDS, AuditLog  # noqa: E402
from wask.connect import notices, selection  # noqa: E402
from wask.connect.api import ConnectApi  # noqa: E402
from wask.connect.errors import ConnectError  # noqa: E402
from wask.connect.runtime import ConnectRuntime  # noqa: E402
from wask.connect.status import BaseAuth, RouteStatus  # noqa: E402
from wask.settings_store import SettingsStore  # noqa: E402
from test_write_security import CASES, StubSvc, no_cors, request  # noqa: E402
import test_connect as tc  # noqa: E402
from wask.connect import routes  # noqa: E402

_ADAPTER = routes.ADAPTERS.get("claude.oauth")


def setUpModule():
    """벤더 CLI 실행 가드(test_connect 와 같은 것)와, 어댑터가 붙은 빌드 흉내(이 파일의 흐름 시험은 claude.oauth 를 쓴다).
    어댑터가 없는 빌드의 동작은 AdapterMissingApiTest 가 그 값을 되돌려 본다. 전역 값은 모듈 정리로 늘 되돌린다(setUpModule 이 중간에 실패해도)."""
    unittest.addModuleCleanup(routes.ADAPTERS.__setitem__, "claude.oauth", _ADAPTER)
    unittest.addModuleCleanup(tc.remove_spawn_guard)
    tc.install_spawn_guard()
    routes.ADAPTERS["claude.oauth"] = True
    unittest.enterModuleContext(tc.route_listed("claude.oauth"))


def tearDownModule():
    assert not tc.SPAWNED, f"벤더 CLI 실행 시도: {tc.SPAWNED}"

RISK_V = notices.current("notice", "claude.oauth")["version"]
LID = "abcdefgh12"


class FakeAuth(BaseAuth):
    """가짜 인증 공급자: 호출을 기록하고 정해진 모양을 돌려준다(CLI·브라우저를 열지 않는다)."""
    calls: list = []

    def status(self):
        FakeAuth.calls.append(("status", self.route_id))
        return RouteStatus("logged_in", version="2.1.400")

    def login(self):
        FakeAuth.calls.append(("login", self.route_id))
        if self.route_id == "claude.oauth":
            return {"kind": "browser", "login_id": LID, "receive": "paste", "expires_at": 1}
        return {"kind": "terminal", "command": "claude auth login"}

    def login_state(self, login_id):
        return {"state": "awaiting_code"} if login_id == LID else None

    def login_code(self, login_id, code):
        FakeAuth.calls.append(("code", self.route_id))
        if login_id != LID:
            raise ConnectError(409, "bad_state")
        return {"state": "exchanging"}

    def login_cancel(self, login_id):
        FakeAuth.calls.append(("cancel", self.route_id))
        return {"state": "cancelled"}

    def logout(self):
        FakeAuth.calls.append(("logout", self.route_id))
        if self.route_id == "claude.oauth":
            return {"revoked": None, "deleted": True}
        return {"kind": "terminal", "command": "claude auth logout"}


class Env:
    def __init__(self, with_connect=True):
        self.tmp = Path(tempfile.mkdtemp(prefix="wowf_capi_"))
        self.svc = StubSvc()
        self.srv = ds.start(self.svc, 0, tick=0.02, rate_global=(10000, 60.0))
        self.port = self.srv.port
        self.with_connect = with_connect
        self.reset()

    def reset(self, ack_risk=True):
        for p in self.tmp.iterdir():
            p.unlink()
        FakeAuth.calls.clear()
        self.store = SettingsStore(self.tmp / "settings.json", validators={"selection": selection.normalize})
        self.srv.settings = self.store
        self.srv.audit = AuditLog(self.tmp / "audit.jsonl")
        self.srv.guard.limiter = wg.RateLimiter(__import__("time").monotonic)
        self.rt = ConnectRuntime(self.store, None, cache_route=sv.cache_route, environ={}, runner=tc.GuardRunner(), model_dir=tc.oauth_dir())
        self.rt.poll_max_s = 0          # 터미널 로그인 뒤 폴링 스레드를 띄우지 않는다(공유 기록 FakeAuth.calls 가 다른 사례로 새지 않게)
        for rid in ("claude.cli", "claude.oauth"):
            a = FakeAuth(self.rt.ctx)
            a.route_id = rid
            self.rt._auth[rid] = a
        self.srv.connect = ConnectApi(self.rt) if self.with_connect else None

    def headers(self, **over):
        h = {"Host": f"127.0.0.1:{self.port}", "Origin": f"http://127.0.0.1:{self.port}", "Sec-Fetch-Site": "same-origin",
             "X-Wowf-Token": self.srv.guard.token, "Content-Type": "application/json"}
        h.update(over)
        return h

    def post(self, path, body, **over):
        data = json.dumps(body).encode("utf-8")
        h = self.headers(**over)
        h["Content-Length"] = str(len(data))
        r, out = request(self.port, "POST", path, [(k, v) for k, v in h.items() if v is not None], data)
        return r.status, json.loads(out or b"{}")

    def get(self, path):
        r, out = request(self.port, "GET", path, [("Host", f"127.0.0.1:{self.port}")])
        return r.status, json.loads(out or b"{}")

    def audit_rows(self):
        return self.srv.audit.tail(200)

    def close(self):
        ds.stop(self.srv)
        for p in self.tmp.glob("*"):
            try:
                p.unlink()
            except OSError:
                pass
        try:
            self.tmp.rmdir()
        except OSError:
            pass


# 새 쓰기 경로 일곱: (경로, 정상 본문, 본문 상한, 성공 상태)
TARGETS = {
    "provider_select": ("/api/providers/select", {"route": "claude.cli", "model": "haiku", "rev": 0}, 1024, 200),
    "provider_check": ("/api/providers/claude.cli/check", {}, 256, 200),
    "provider_login": ("/api/providers/claude.cli/login", {}, 256, 202),
    "provider_logout": ("/api/providers/claude.cli/logout", {}, 256, 202),
    "provider_ack": ("/api/providers/claude.oauth/ack", {"group": "notice", "version": RISK_V}, 1024, 200),
    "provider_login_code": (f"/api/providers/claude.oauth/login/{LID}/code", {"code": "abc"}, 1024 + 64, 200),
    "provider_login_cancel": (f"/api/providers/claude.oauth/login/{LID}/cancel", {}, 256, 200),
}


def applies(case) -> bool:
    """표의 사례가 POST JSON 쓰기 경로에 해당하는가. 대상 목록이 persona_put 을 포함하면 JSON 본문 사례다.
    settings 전용(DELETE 허용 헤더)·persona_delete 전용 사례와, 메서드가 POST 인 W1 사례(이 경로들에서는 정상 메서드)는 뺀다."""
    if case.get("method") == "POST" and case["id"].startswith("W1-"):
        return False
    t = case["targets"]
    return t == "all" or "persona_put" in t


class ProviderSecurityCases(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = Env()
        cls.old_token = wg.WriteGuard(["127.0.0.1:1"]).token

    @classmethod
    def tearDownClass(cls):
        cls.e.close()

    def subst(self, v):
        e = self.e
        t = e.srv.guard.token
        for a, b in (("$TOKEN_PREFIX", t[:20]), ("$TOKEN_PLUS", t + "x"), ("$OLD_TOKEN", self.old_token), ("$TOKEN", t),
                     ("$ORIGIN", f"http://127.0.0.1:{e.port}"), ("$PORT", str(e.port))):
            v = v.replace(a, b)
        return v

    def build(self, case, name):
        path0, body, body_max, _ = TARGETS[name]
        method = case.get("method", "POST")
        path = case.get("path", path0) + self.subst(case.get("query", ""))
        hdr = dict(CASES["base_headers"])
        for k, v in (case.get("headers") or {}).items():
            if v is None:
                hdr.pop(k, None)
            else:
                hdr[k] = v
        hdr = {k: self.subst(v) for k, v in hdr.items()}
        for old, new in (case.get("rename") or {}).items():
            if old in hdr:
                hdr[new] = hdr.pop(old)
        if "raw" in case:
            data = case["raw"].encode("utf-8")
        elif "raw_bytes_hex" in case:
            data = bytes.fromhex(case["raw_bytes_hex"])
        else:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            if "pad_bytes" in case:
                data += b" " * case["pad_bytes"]
            if "pad_over_max" in case:
                data += b" " * (body_max + 1 - len(data))
        if not any(k.lower() == "content-length" for k in hdr):
            hdr["Content-Length"] = str(len(data))
        items = list(hdr.items()) + [(k, self.subst(v)) for k, v in (case.get("extra_headers") or [])]
        return method, path, items, data

    def test_matrix(self):
        ran = 0
        for case in CASES["cases"]:
            if not applies(case):
                continue
            for name in TARGETS:
                with self.subTest(case=case["id"], target=name):
                    self.e.reset()
                    method, path, items, data = self.build(case, name)
                    r, out = request(self.e.port, method, path, items, data)
                    ran += 1
                    exp = dict(case["expect"])
                    want = exp["status"] if isinstance(exp["status"], list) else [exp["status"]]
                    want = [TARGETS[name][3] if s == 200 else s for s in want]
                    self.assertIn(r.status, want, out[:200])
                    no_cors(self, r)
                    if "error" in exp:
                        self.assertEqual(json.loads(out)["error"], exp["error"])
                    allow = "GET, POST" if case.get("allow_from_route") else exp.get("allow")
                    if allow is not None:
                        self.assertEqual(r.getheader("Allow"), allow)
                    if case.get("noeffect") or r.status >= 400:
                        self.assertEqual(FakeAuth.calls, [], "쓰기가 인증 공급자에 닿았다")
                        self.assertEqual(self.e.store.rev, 0, "설정이 바뀌었다")
                    if "audit" in exp:
                        self.assertEqual([(x["action"], x["result"]) for x in self.e.audit_rows()], [(name, exp["audit"])])
                    for row in self.e.audit_rows():
                        self.assertLessEqual(set(row), set(FIELDS))
        self.assertGreaterEqual(ran, 7 * 50)


class ProviderApiTest(unittest.TestCase):
    def setUp(self):
        self.e = Env()
        self.addCleanup(self.e.close)

    def test_get_view(self):
        code, v = self.e.get("/api/providers")
        self.assertEqual((code, v["schema"], v["ready"], v["setup"]["reason"]), (200, 1, False, "no_selection"))
        self.assertEqual([r["id"] for r in v["routes"]], ["claude.oauth", "claude.cli", "gemini.agy", "codex.cli", "openai.siwc"])
        self.assertEqual(FakeAuth.calls, [], "GET 은 상태 명령을 부르지 않는다")
        self.assertEqual(self.e.get("/api/providers?x=1")[0], 404)
        self.assertEqual(self.e.get("/api/providers/claude.oauth/login/zzzzzzzz99")[0], 404)
        self.assertEqual(self.e.get(f"/api/providers/claude.oauth/login/{LID}"), (200, {"schema": 1, "state": "awaiting_code"}))

    def test_select_flow_and_errors(self):
        e = self.e
        code, out = e.post("/api/providers/select", {"route": "claude.oauth", "model": None, "rev": 0})
        self.assertEqual((code, out["error"], out["group"], out["version"]), (409, "notice_required", "notice", RISK_V))
        self.assertEqual(e.post("/api/providers/claude.oauth/ack", {"group": "notice", "version": "old"})[1]["error"], "version_mismatch")
        self.assertEqual(e.post("/api/providers/claude.oauth/ack", {"group": "transfer", "version": RISK_V})[0], 422)
        self.assertEqual(e.post("/api/providers/claude.cli/ack", {"group": "notice", "version": RISK_V})[0], 422)   # 고지 없는 경로
        code, out = e.post("/api/providers/claude.oauth/ack", {"group": "notice", "version": RISK_V})
        self.assertEqual((code, out["rev"], out["ack"]["version"]), (200, 1, RISK_V))
        self.assertEqual(e.post("/api/providers/select", {"route": "claude.oauth", "model": None, "rev": 0})[1]["error"], "rev_conflict")
        code, out = e.post("/api/providers/select", {"route": "claude.oauth", "model": None, "rev": 1})
        self.assertEqual((code, out["selection"], out["rev"]), (200, {"route": "claude.oauth", "model": "default", "effort": "default"}, 2))
        self.assertEqual(e.store.snapshot()["default_provider"], "claude")
        for body, want in (({"route": "claude.cli", "model": "gpt", "rev": 2}, (422, "invalid")),
                           ({"route": "nope.x", "model": None, "rev": 2}, (422, "invalid")),
                           ({"route": "codex.cli", "model": None, "rev": 2}, (409, "notice_required")),        # 전송 고지 확인 전
                           ({"route": "claude.cli", "rev": 2, "extra": 1}, (422, "invalid")),
                           ({"route": "claude.oauth", "effort": "high", "rev": 2}, (422, "invalid")),         # 깊이 축이 없는 Route
                           ({"route": "claude.cli", "effort": 3, "rev": 2}, (422, "invalid")),
                           ({"route": "claude.cli", "rev": "2"}, (422, "invalid"))):
            with self.subTest(body=body):
                code, out = e.post("/api/providers/select", body)
                self.assertEqual((code, out["error"]), want)
        code, v = e.get("/api/providers")
        self.assertEqual((v["selection"]["route"], v["ready"]), ("claude.oauth", True))
        rows = e.audit_rows()
        self.assertIn(("provider_select", "ok", "claude.oauth"), [(r["action"], r["result"], r.get("provider")) for r in rows])
        text = (e.tmp / "audit.jsonl").read_text(encoding="utf-8")
        for value in ("default", RISK_V):
            self.assertNotIn(value, text)                     # 값은 감사에 남지 않는다(이름만)

    def test_ack_on_read_only_store_is_500(self):
        e = self.e
        e.store.read_only = True                              # 깨진 파일을 옮기지 못한 저장소(P5a)
        code, out = e.post("/api/providers/claude.oauth/ack", {"group": "notice", "version": RISK_V})
        self.assertEqual((code, out["error"]), (500, "settings_save_failed"))
        self.assertEqual(e.store.rev, 0)

    def test_settings_put_cannot_change_selection(self):
        e = self.e
        data = json.dumps({"rev": 0, "selection": {"route": "claude.cli", "models": {}}}).encode()
        r, out = request(e.port, "PUT", "/api/settings", [*e.headers().items(), ("Content-Length", str(len(data)))], data)
        self.assertEqual(r.status, 422, out)
        self.assertEqual(json.loads(out)["field"], "selection")
        self.assertEqual(e.get("/api/settings")[1]["selection"], {"route": None, "models": {}})

    def test_login_logout_check(self):
        e = self.e
        self.assertEqual(e.post("/api/providers/claude.cli/login", {}), (202, {"schema": 1, "kind": "terminal", "command": "claude auth login"}))
        self.assertEqual(e.get("/api/providers")[1]["routes"][1]["status"]["state"], "logging_in")
        self.assertEqual(e.post("/api/providers/claude.oauth/login", {})[1]["error"], "notice_required")   # 위험 고지 전
        self.assertEqual(e.post("/api/providers/claude.cli/logout", {})[0], 202)
        code, out = e.post("/api/providers/claude.cli/check", {})
        self.assertEqual((code, out["status"]["state"]), (200, "logged_in"))
        self.assertEqual(e.post("/api/providers/claude.cli/check", {})[0], 429)          # Route 당 10초 1회
        self.assertEqual(e.post("/api/providers/claude.oauth/check", {})[0], 200)        # 다른 Route 는 따로 센다
        self.assertEqual(e.post("/api/providers/claude.cli/login", {"x": 1})[0], 422)
        self.assertEqual(e.post(f"/api/providers/claude.oauth/login/{LID}/code", {"code": ""})[1]["error"], "bad_code")
        self.assertEqual(e.post(f"/api/providers/claude.oauth/login/{LID}/code", {"code": "x" * 1025})[1]["error"], "bad_code")
        code, out = e.post("/api/providers/gemini.agy/login", {})                       # agy 공급자는 있고, 환경이 비어 있어(PATH 없음) 설치를 찾지 못한다(창 없는 로그인을 시작하지 않는다)
        self.assertEqual((code, out["error"]), (409, "not_installed"))
        code, out = e.post("/api/providers/gemini.agy/logout", {})                      # agy 에는 로그아웃 하위 명령이 없다(대화형 `/logout` 뿐)
        self.assertEqual((code, out["error"]), (501, "not_implemented"))

    def test_agy_auto_login_through_the_api(self):
        """gemini.agy 기본 로그인(본문 `{}`): `agy acp`(가짜)에 ACP authenticate → 링크·코드 칸 없이 succeeded. 보조 방식 이름은 공급자가 밝힌 것만 받는다."""
        import os
        import time
        from wask.connect import spawn
        from wask.connect.agy_auth import AGY, AgyAuth, AgyLocator
        e = self.e
        fake = Path(__file__).resolve().parent / "testdata" / "fake_cli" / "fake_agy.py"
        rec = e.tmp / "agy_acp_rec.jsonl"
        env = dict(os.environ)
        loc = AgyLocator(AGY, environ=env, custom=[sys.executable, str(fake), "--scenario", "acp_ok", "--record", str(rec)])
        e.rt._auth["gemini.agy"] = AgyAuth(e.rt.ctx, locator=loc, spawner=spawn.ChildSpawner(loc, environ=env))
        for bad in ({"mode": "terminal"}, {"mode": "code", "x": 1}, {"mode": 1}, {"mode": ""}):     # 로그인 시작은 Route 당 60초 3회라 사례마다 비운다
            e.srv.guard.limiter = wg.RateLimiter(time.monotonic)
            self.assertEqual(e.post("/api/providers/gemini.agy/login", bad)[1]["error"], "invalid", bad)
        self.assertEqual(e.post("/api/providers/claude.cli/login", {"mode": "code"})[1]["error"], "invalid")    # 보조 방식이 없는 경로
        e.srv.guard.limiter = wg.RateLimiter(time.monotonic)                # 로그인 시작은 Route 당 60초 3회: 앞의 거부가 센 것을 비운다
        e2 = e
        st, out = e2.post("/api/providers/gemini.agy/login", {})
        self.assertEqual((st, out["kind"], out["receive"], out["url"]), (202, "browser", "acp", None), out)
        lid = out["login_id"]
        end = time.time() + 20
        while time.time() < end:
            st, out = e2.get(f"/api/providers/gemini.agy/login/{lid}")
            if out.get("state") != "awaiting_browser":
                break
            time.sleep(0.05)
        self.assertEqual(out, {"schema": 1, "state": "succeeded"})
        self.assertEqual(e2.get("/api/providers")[1]["routes"][2]["status"]["state"], "logged_in")
        rows = [json.loads(x) for x in rec.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([r.get("method") for r in rows if r["kind"] == "acp" and r.get("method")], ["initialize", "authenticate"])

    def test_agy_paste_login_through_the_api_never_keeps_the_code(self):
        """gemini.agy 보조 로그인(`{"mode": "code"}`): 창 없는 `agy acp --login`(가짜) → 승인 코드 붙여 넣기 → 결과. 코드 값은 응답·감사·로그 어디에도 없다."""
        import logging
        import os
        import time
        from wask.connect import cli_locate, spawn
        from wask.connect.agy_auth import AGY, AgyAuth, AgyLocator
        e = self.e
        fake = Path(__file__).resolve().parent / "testdata" / "fake_cli" / "fake_agy.py"
        rec = e.tmp / "agy_rec.jsonl"
        env = dict(os.environ)
        loc = AgyLocator(AGY, environ=env, custom=[sys.executable, str(fake), "--scenario", "login_ok", "--record", str(rec)])
        a = AgyAuth(e.rt.ctx, locator=loc, spawner=spawn.ChildSpawner(loc, environ=env))
        a.url_wait_s = 10.0
        e.rt._auth["gemini.agy"] = a
        leak = "4/0AsentinelAPIleak" + "Z" * 10
        bodies = []

        def run(code_text):
            st, out = e.post("/api/providers/gemini.agy/login", {"mode": "code"})
            bodies.append(out)
            self.assertEqual((st, out["kind"], out["receive"]), (202, "browser", "paste"), out)
            self.assertTrue(out["url"].startswith("https://accounts.google.com/"))
            lid = out["login_id"]
            st, out = e.post(f"/api/providers/gemini.agy/login/{lid}/code", {"code": code_text})
            bodies.append(out)
            self.assertEqual((st, out), (200, {"schema": 1, "state": "exchanging"}))
            end = time.time() + 20
            while time.time() < end:
                st, out = e.get(f"/api/providers/gemini.agy/login/{lid}")
                bodies.append(out)
                if out.get("state") not in ("awaiting_code", "exchanging"):
                    return out
                time.sleep(0.05)
            self.fail("로그인이 끝나지 않았다")
        with self.assertLogs(level="DEBUG") as logs:
            logging.getLogger().debug("시작")
            out = run(leak)
            self.assertEqual((out["state"], out["error_code"]), ("failed", "invalid_code"))
            st, out = e.post(f"/api/providers/gemini.agy/login/{LID}/code", {"code": leak})       # 모르는 흐름
            bodies.append(out)
            self.assertEqual((st, out["error"]), (404, "not_found"))
            out = run("4/0AfakeGOODcode")
            self.assertEqual(out["state"], "succeeded")
        self.assertEqual(e.get("/api/providers")[1]["routes"][2]["status"]["state"], "logged_in")
        dump = json.dumps(bodies) + json.dumps(e.audit_rows()) + " ".join(logs.output) + rec.read_text(encoding="utf-8")
        for f in e.tmp.glob("*"):
            if f.is_file():
                dump += f.read_text(encoding="utf-8", errors="replace")
        self.assertNotIn(leak, dump)
        self.assertNotIn("GOODcode", dump.replace(str(fake), ""))
        kinds = [json.loads(x)["kind"] for x in rec.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(kinds.count("p"), 0)                       # 모델 호출 없음
        self.assertEqual(kinds.count("usage"), 1)                   # 성공 확인 한 번

    def test_unknown_route_is_404_only_after_security(self):
        e = self.e
        self.assertEqual(e.post("/api/providers/nope.route/login", {}, **{"X-Wowf-Token": None})[0], 403)
        self.assertEqual(e.post("/api/providers/nope.route/login", {}), (404, {"schema": 1, "error": "unknown_route",
                                                                           "message": "알 수 없는 경로입니다."}))
        self.assertEqual(e.post("/api/providers/Bad/login", {})[0], 405)                  # 경로 모양이 틀리면 쓰기 경로가 아니다
        self.assertEqual(e.post("/api/providers", {})[0], 405)

    def test_without_connect_everything_is_404(self):
        e = Env(with_connect=False)
        self.addCleanup(e.close)
        self.assertEqual(e.get("/api/providers")[0], 404)
        self.assertEqual(e.post("/api/providers/select", {"route": "claude.cli", "model": None, "rev": 0})[0], 404)
        self.assertEqual(e.audit_rows(), [])                 # 확장이 없으면 보안 판정·감사 전에 404(available 이 먼저)


class ExtensionPointTest(unittest.TestCase):
    """dashboard_server.API_EXTENSIONS(docs/36e 6.1 위임 지점): 새 확장 모듈 한 줄로 쓰기·읽기가 W1~W7 판정 뒤에 넘어온다(36f 가 쓴다)."""

    def test_dummy_extension_gets_requests_only_after_security(self):
        import types
        seen = []

        def handle(handler, method, path, body, req_id):
            if not path.startswith("/api/dummy"):
                return False
            seen.append((method, path, body))
            if method == "GET":
                handler.send_json(200, {"ok": 1})
            else:
                handler.finish_write("dummy_go", req_id, 202, {"queued": 1}, {})
            return True
        mod = types.SimpleNamespace(
            write_route=lambda path, method: ("dummy_go", "json", 256, (2, 60.0)) if (path, method) == ("/api/dummy/go", "POST") else None,
            methods_for=lambda path: ["POST"] if path == "/api/dummy/go" else [],
            available=lambda server: True, handle=handle)
        ds.API_EXTENSIONS.append(mod)
        self.addCleanup(ds.API_EXTENSIONS.remove, mod)
        e = Env()
        self.addCleanup(e.close)
        self.assertEqual(e.post("/api/dummy/go", {"a": 1}, **{"X-Wowf-Token": None})[0], 403)
        self.assertEqual(e.post("/api/dummy/go", {"a": 1}, Origin="http://evil")[0], 403)
        self.assertEqual(seen, [])
        self.assertEqual(e.post("/api/dummy/go", {"a": 1}), (202, {"queued": 1}))
        self.assertEqual(seen, [("POST", "/api/dummy/go", {"a": 1})])
        e.post("/api/dummy/go", {"a": 1})
        self.assertEqual(e.post("/api/dummy/go", {"a": 1})[0], 429)                  # 모듈의 속도 규칙(키는 action)
        self.assertEqual(e.get("/api/dummy/x"), (200, {"ok": 1}))
        self.assertEqual([(r["action"], r["result"]) for r in e.audit_rows()][-2:], [("dummy_go", "ok"), ("dummy_go", "rate_limited")])


class AdapterMissingApiTest(unittest.TestCase):
    """어댑터가 없는 빌드: claude.oauth 로 가는 select·login·check·logout 은 409 adapter_missing, 보기는 unavailable."""

    def setUp(self):
        routes.ADAPTERS["claude.oauth"] = False
        self.addCleanup(routes.ADAPTERS.__setitem__, "claude.oauth", True)
        self.e = Env()
        self.addCleanup(self.e.close)

    def test_409_and_view(self):
        e = self.e
        self.assertEqual(e.post("/api/providers/claude.oauth/ack", {"group": "notice", "version": RISK_V})[0], 200)
        for path, body in (("/api/providers/select", {"route": "claude.oauth", "model": None, "rev": 1}),
                           ("/api/providers/claude.oauth/login", {}), ("/api/providers/claude.oauth/check", {}),
                           ("/api/providers/claude.oauth/logout", {})):
            with self.subTest(path=path):
                code, out = e.post(path, body)
                self.assertEqual((code, out["error"], out["message"]), (409, "adapter_missing", "이 빌드에는 이 경로의 연결 어댑터가 없습니다."))
        self.assertEqual(FakeAuth.calls, [])
        self.assertIsNone(e.store.snapshot()["selection"]["route"])
        card = next(x for x in e.get("/api/providers")[1]["routes"] if x["id"] == "claude.oauth")
        self.assertEqual((card["selectable"], card["status"]["state"], card["status"]["reason"]), (False, "unavailable", "adapter_missing"))


class ReadDoesNotWriteTest(unittest.TestCase):
    def test_get_leaves_settings_untouched(self):
        e = Env()
        self.addCleanup(e.close)
        e.post("/api/providers/select", {"route": "claude.cli", "model": "haiku", "rev": 0})
        p = e.tmp / "settings.json"
        before, rev = p.read_bytes(), e.store.rev
        for _ in range(3):
            self.assertEqual(e.get("/api/providers")[0], 200)
            e.get(f"/api/providers/claude.oauth/login/{LID}")
        self.assertEqual((p.read_bytes(), e.store.rev), (before, rev))


if __name__ == "__main__":
    unittest.main()
