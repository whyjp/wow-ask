"""쓰기 API 보안 시험 (docs/22 5.2 W1~W7, docs/36 P5 5a). 실제 ThreadingHTTPServer 를 임시 포트로 띄운다. 게임·claude 실행 없음.

- SecurityCases: testdata/security_cases.json 의 표(메서드·헤더 조합 → 기대 상태 코드)를 쓰기 경로 세 개에 모두 적용한다.
- RateLimit, CsrfToken, Audit, SettingsStore, SettingsApi, Frontend: 표로 못 하는 것(시간, 상태, 파일).
변이 시험은 이 모듈이 실패하는지로 판정한다(보고서 참고).
"""
import os as _os_agy
_os_agy.environ.setdefault("WASK_ENABLE_AGY", "1")   # agy 경로는 기본 꺼짐(routes.OPT_IN). 시험은 켠 상태에서 돈다
import http.client
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import wask.dashboard_server as ds  # noqa: E402
import wask.write_guard as wg  # noqa: E402
from wask.audit_log import AuditLog, FIELDS, code_of  # noqa: E402
from wask.settings_store import Invalid, RevConflict, SaveFailed, SettingsError, SettingsStore, defaults  # noqa: E402

CASES = json.loads((HERE / "testdata" / "security_cases.json").read_text(encoding="utf-8"))
SENTINEL = "비밀문장SENTINEL"


class StubSvc:
    """대시보드가 부르는 페르소나 쓰기만 흉내 낸다. 호출 기록으로 쓰기가 닿았는지 본다."""
    service_name = "WowAskService"

    def __init__(self):
        self.calls = []

    def state(self):
        return {"ok": True}

    def persona_view(self):
        return {"persona": {}}

    def persona_put(self, name, style):
        self.calls.append(("put", name, style))
        return 200, {"persona": {"name": name, "style": style}}

    def persona_delete(self):
        self.calls.append(("delete",))
        return 200, {"persona": {}}


class FakeClock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def request(port, method, path, headers, body=None):
    """원시에 가깝게 보낸다(헤더 중복, 잘못된 길이, 본문 없는 PUT 이 가능). 응답 (r, 본문 bytes)."""
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    c.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
    for k, v in headers:
        try:
            v.encode("latin-1")
        except UnicodeEncodeError:
            v = v.encode("utf-8")
        c.putheader(k, v)
    c.endheaders()
    if body:
        try:
            c.send(body)
        except OSError:
            pass
    r = c.getresponse()
    out = r.read()
    c.close()
    return r, out


class Env:
    def __init__(self, rate=(10000, 60.0), rate_clock=None, replace=None):
        self.tmp = Path(tempfile.mkdtemp(prefix="wowf_wsec_"))
        self.svc = StubSvc()
        self.rate, self.rate_clock, self.replace = rate, rate_clock, replace
        self.srv = ds.start(self.svc, 0, tick=0.02, rate_global=rate, **({"rate_clock": rate_clock} if rate_clock else {}))
        self.port = self.srv.port
        self.reset()

    def reset(self):
        """사례마다 쓰기 상태를 처음으로(토큰과 서버는 그대로)."""
        for p in self.tmp.iterdir():
            p.unlink()
        self.svc.calls.clear()
        kw = {"replace": self.replace} if self.replace else {}
        self.srv.settings = SettingsStore(self.tmp / "settings.json", **kw)
        self.srv.audit = AuditLog(self.tmp / "audit.jsonl")
        self.srv.guard.limiter = wg.RateLimiter(self.rate_clock or __import__("time").monotonic)

    @property
    def settings_rev(self) -> int:
        assert self.srv.settings is not None
        return self.srv.settings.rev

    @property
    def token(self):
        return self.srv.guard.token

    @property
    def origin(self):
        return f"http://127.0.0.1:{self.port}"

    def good_headers(self):
        return [("Host", f"127.0.0.1:{self.port}"), ("Origin", self.origin), ("Sec-Fetch-Site", "same-origin"),
                ("X-Wowf-Token", self.token), ("Content-Type", "application/json")]

    def write(self, method, path, body=None, drop=(), **over):
        """정상 헤더로 쓰기 요청 하나. over 로 헤더를 덮어쓰고(None 이면 뺀다), drop 으로 뺀다."""
        hdr = dict(self.good_headers())
        for k in drop:
            hdr.pop(k, None)
        hdr.update(over)
        data = body if isinstance(body, bytes) else (json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None)
        if data is not None:
            hdr.setdefault("Content-Length", str(len(data)))
        return request(self.port, method, path, [(k, v) for k, v in hdr.items() if v is not None], data)

    def get(self, path, **hdr):
        h = {"Host": f"127.0.0.1:{self.port}", **hdr}
        return request(self.port, "GET", path, list(h.items()))

    def audit_rows(self):
        assert self.srv.audit is not None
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


def no_cors(testcase, r):
    bad = [k for k, _ in r.getheaders() if k.lower().startswith("access-control-")]
    testcase.assertEqual(bad, [], "CORS 응답 헤더를 보내면 안 된다")


class SecurityCases(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = Env()
        cls.old_token = wg.WriteGuard(["127.0.0.1:1"]).token      # 다른 서버 객체가 만든 토큰

    @classmethod
    def tearDownClass(cls):
        cls.e.close()

    def subst(self, v):
        e = self.e
        t = e.token
        for a, b in (("$TOKEN_PREFIX", t[:20]), ("$TOKEN_PLUS", t + "x"), ("$OLD_TOKEN", self.old_token), ("$TOKEN", t),
                     ("$ORIGIN", e.origin), ("$PORT", str(e.port))):
            v = v.replace(a, b)
        return v

    def build(self, case, name):
        t = CASES["targets"][name]
        method = case.get("method", t["method"])
        path = case.get("path", t["path"]) + self.subst(case.get("query", ""))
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
        elif t["body"] is not None:
            data = json.dumps(t["body"], ensure_ascii=False).encode("utf-8")
            if "pad_bytes" in case:
                data += b" " * case["pad_bytes"]
            if "pad_over_max" in case:
                data += b" " * (t["body_max"] + 1 - len(data))
        else:
            data = None
        if data is not None and not any(k.lower() == "content-length" for k in hdr):
            hdr["Content-Length"] = str(len(data))
        items = list(hdr.items()) + [(k, self.subst(v)) for k, v in (case.get("extra_headers") or [])]
        return method, path, items, data

    def test_matrix(self):
        ran = 0
        for case in CASES["cases"]:
            targets = list(CASES["targets"]) if case["targets"] == "all" else case["targets"]
            for name in targets:
                with self.subTest(case=case["id"], target=name):
                    self.e.reset()
                    method, path, items, data = self.build(case, name)
                    r, out = request(self.e.port, method, path, items, data)
                    ran += 1
                    exp = case["expect"]
                    want = exp["status"] if isinstance(exp["status"], list) else [exp["status"]]
                    self.assertIn(r.status, want, out[:200])
                    no_cors(self, r)
                    if "error" in exp:
                        self.assertEqual(json.loads(out)["error"], exp["error"])
                    allow = exp.get("allow")
                    if case.get("allow_from_route"):
                        allow = {"/api/persona": "GET, PUT, DELETE", "/api/settings": "GET, PUT"}[CASES["targets"][name]["path"]]
                    if allow is not None:
                        self.assertEqual(r.getheader("Allow"), allow)
                    if case.get("noeffect"):
                        self.assertEqual(self.e.svc.calls, [], "쓰기가 서비스에 닿았다")
                        self.assertEqual(self.e.settings_rev, 0, "설정이 바뀌었다")
                        self.assertFalse((self.e.tmp / "settings.json").exists(), "설정 파일이 만들어졌다")
                    elif r.status == 200:
                        if name.startswith("persona"):
                            self.assertEqual(len(self.e.svc.calls), 1)
                        else:
                            self.assertEqual(self.e.settings_rev, 1)
                    if "audit" in exp:
                        rows = self.e.audit_rows()
                        self.assertEqual([(x["action"], x["result"]) for x in rows], [(name, exp["audit"])])
                    for row in self.e.audit_rows():
                        self.assertLessEqual(set(row), set(FIELDS))
        self.assertGreaterEqual(ran, 150)

    def test_csrf_cases(self):
        for case in CASES["csrf_cases"]:
            with self.subTest(case=case["id"]):
                hdr = {"Host": f"127.0.0.1:{self.e.port}"}
                for k, v in case["headers"].items():
                    if v is None:
                        hdr.pop(k, None)
                    else:
                        hdr[k] = self.subst(v)
                items = list(hdr.items()) + [(k, self.subst(v)) for k, v in (case.get("extra_headers") or [])]
                r, out = request(self.e.port, "GET", "/api/csrf", items)
                no_cors(self, r)
                exp = case["expect"]
                self.assertEqual(r.status, exp["status"])
                if "error" in exp:
                    d = json.loads(out)
                    self.assertEqual(d["error"], exp["error"])
                    self.assertNotIn(self.e.token, out.decode("utf-8"))
                if exp.get("token"):
                    self.assertEqual(json.loads(out)["token"], self.e.token)
                    self.assertEqual(r.getheader("Cache-Control"), "no-store")

    def test_other_methods_on_csrf_are_405(self):
        for m in ("POST", "PUT", "DELETE", "PATCH", "OPTIONS"):
            r, _ = request(self.e.port, m, "/api/csrf", [("Host", f"127.0.0.1:{self.e.port}"), ("Sec-Fetch-Site", "same-origin")])
            self.assertEqual(r.status, 405, m)


class RateLimit(unittest.TestCase):
    def test_limit_counts_only_authenticated_requests_and_recovers(self):
        clock = FakeClock()
        e = Env(rate=(3, 60.0), rate_clock=clock)
        try:
            for _ in range(10):                                   # 토큰 없는 요청은 한도를 쓰지 않는다
                r, _ = e.write("PUT", "/api/persona", {"name": "형"}, **{"X-Wowf-Token": "x"})
                self.assertEqual(r.status, 403)
            for _ in range(3):
                r, _ = e.write("PUT", "/api/persona", {"name": "형"})
                self.assertEqual(r.status, 200)
            r, out = e.write("PUT", "/api/persona", {"name": "형"})
            self.assertEqual(r.status, 429)
            self.assertEqual(json.loads(out)["error"], "rate_limited")
            self.assertEqual(int(r.getheader("Retry-After") or 0), 60)
            self.assertEqual(len(e.svc.calls), 3)
            r, _ = e.write("DELETE", "/api/persona")               # 전역 한도라 경로가 달라도 같다
            self.assertEqual(r.status, 429)
            self.assertEqual(e.get("/api/state")[0].status, 200)   # 읽기는 세지 않는다
            self.assertEqual(e.get("/api/csrf", **{"Sec-Fetch-Site": "same-origin"})[0].status, 200)
            clock.t += 61
            r, _ = e.write("PUT", "/api/persona", {"name": "형"})
            self.assertEqual(r.status, 200)
            self.assertEqual([x["result"] for x in e.audit_rows()].count("rate_limited"), 2)
        finally:
            e.close()

    def test_per_key_rule_and_key_table_is_bounded(self):
        clock = FakeClock()
        g = wg.WriteGuard(["127.0.0.1:1"], rate_global=(100, 60.0), clock=clock)
        self.assertIsNone(g.check_rate("login_start", (3, 60.0)))
        self.assertIsNone(g.check_rate("login_start", (3, 60.0)))
        self.assertIsNone(g.check_rate("login_start", (3, 60.0)))
        rej = g.check_rate("login_start", (3, 60.0))
        assert rej is not None
        self.assertEqual((rej.status, rej.code), (429, "rate_limited"))
        self.assertIsNone(g.check_rate("check", (3, 60.0)))        # 다른 키는 따로 센다
        for i in range(200):
            g.limiter.allow(f"k{i}", 5, 60.0)
        self.assertLessEqual(len(g.limiter.hits), wg.RATE_KEYS_MAX)

    def test_default_global_rule_is_documented_value(self):
        self.assertEqual(wg.RATE_GLOBAL, (60, 60.0))
        self.assertEqual(wg.BODY_MAX, 16 * 1024)


class CsrfToken(unittest.TestCase):
    def test_token_is_per_server_256bit_and_not_stored(self):
        a, b = Env(), Env()
        try:
            ta = json.loads(a.get("/api/csrf", **{"Sec-Fetch-Site": "same-origin"})[1])["token"]
            self.assertEqual(ta, a.token)
            self.assertEqual(ta, json.loads(a.get("/api/csrf", **{"Sec-Fetch-Site": "same-origin"})[1])["token"])
            self.assertNotEqual(ta, b.token)
            self.assertGreaterEqual(len(ta), 43)                    # token_urlsafe(32)
            r, _ = b.write("PUT", "/api/persona", {"name": "형"}, **{"X-Wowf-Token": ta})   # 다른 서버의 토큰은 통하지 않는다
            self.assertEqual(r.status, 403)
            a.write("PUT", "/api/persona", {"name": SENTINEL})
            for p in list(a.tmp.glob("*")) + list(b.tmp.glob("*")):
                self.assertNotIn(ta, p.read_text(encoding="utf-8", errors="replace"), p.name)
            for path in ("/api/state", "/api/settings", "/api/audit"):
                self.assertNotIn(ta, a.get(path)[1].decode("utf-8"), path)
        finally:
            a.close()
            b.close()

    def test_token_comparison_is_constant_time_api(self):
        import inspect
        self.assertIn("compare_digest", inspect.getsource(wg.WriteGuard.check_token))


class Audit(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wowf_audit_"))
        self.path = self.tmp / "audit.jsonl"

    def tearDown(self):
        for p in self.tmp.glob("*"):
            p.unlink()
        self.tmp.rmdir()

    def test_fields_are_filtered_and_values_cannot_enter(self):
        a = AuditLog(self.path)
        a.record("settings_put", "ok", provider="claude", rev=3, changed_keys=["tiers.deep", "limits"], req_id="0123abcd")
        a.record("settings_put\nx", "rev conflict with text", provider="http://evil", rev="9", changed_keys=[SENTINEL, "ok_key", {"a": 1}])
        a.record("persona_put", "ok", changed_keys=["name"])
        rows = [json.loads(x) for x in self.path.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0], {"ts": rows[0]["ts"], "req_id": "0123abcd", "action": "settings_put", "provider": "claude",
                                   "result": "ok", "rev": 3, "changed_keys": ["limits", "tiers.deep"]})
        self.assertEqual((rows[1]["action"], rows[1]["result"], rows[1]["provider"]), ("invalid", "invalid", "invalid"))
        self.assertNotIn("rev", rows[1])
        self.assertEqual(rows[1]["changed_keys"], ["ok_key"])
        self.assertNotIn(SENTINEL, self.path.read_text(encoding="utf-8"))
        for r in rows:
            self.assertLessEqual(set(r), set(FIELDS))
            self.assertRegex(r["req_id"], r"^[0-9a-f]{8}$")

    def test_code_of(self):
        self.assertEqual(code_of("bad json"), "bad_json")
        self.assertEqual(code_of("persona_rejected"), "persona_rejected")
        self.assertEqual(code_of("한글만"), "invalid")

    def test_rotation_prune_tail_and_write_failure(self):
        clock = FakeClock()
        clock.t = 1_800_000_000.0
        a = AuditLog(self.path, clock=clock, max_bytes=300, days=90)
        for i in range(12):
            a.record("persona_put", "ok", req_id=f"{i:08x}")
        self.assertTrue(self.path.with_name("audit.jsonl.1").is_file())
        self.assertLessEqual(self.path.stat().st_size, 300 + 200)
        self.assertEqual([r["req_id"] for r in a.tail(3)], ["00000009", "0000000a", "0000000b"])
        self.assertEqual(len(a.tail(10_000)), len(self.path.read_text(encoding="utf-8").splitlines()))
        clock.t += 91 * 86400
        gone = a.prune()
        self.assertGreater(gone, 0)
        self.assertEqual(a.tail(50), [])
        self.assertFalse(any(p.read_text(encoding="utf-8").strip() for p in self.tmp.glob("audit.jsonl*")))
        bad = AuditLog(self.tmp)                                   # 파일 자리가 폴더면 쓰기 실패는 세기만 한다
        bad.record("persona_put", "ok")
        self.assertEqual(bad.failed, 1)

    def test_http_writes_leave_audit_without_values_or_headers(self):
        e = Env()
        try:
            r, _ = e.write("PUT", "/api/persona", {"name": SENTINEL, "style": "차분하게"})
            self.assertEqual(r.status, 200)
            e.write("DELETE", "/api/persona")
            e.write("PUT", "/api/persona", {"name": "형"}, **{"X-Wowf-Token": "wrong-" + e.token})
            e.write("PUT", "/api/settings", {"rev": 0, "default_provider": "codex"})
            e.write("PUT", "/api/settings", {"rev": 0})                                       # rev_conflict
            e.write("PUT", "/api/settings", {"rev": 1, "default_provider": SENTINEL})          # invalid
            raw = (e.tmp / "audit.jsonl").read_text(encoding="utf-8")
            for secret in (SENTINEL, "차분하게", e.token, "wrong-", "codex", "127.0.0.1", "Origin"):
                self.assertNotIn(secret, raw, secret)
            rows = [json.loads(x) for x in raw.splitlines()]
            self.assertEqual([(x["action"], x["result"]) for x in rows],
                             [("persona_put", "ok"), ("persona_delete", "ok"), ("persona_put", "bad_token"),
                              ("settings_put", "ok"), ("settings_put", "rev_conflict"), ("settings_put", "invalid")])
            self.assertEqual(rows[0]["changed_keys"], ["name", "style"])
            self.assertEqual((rows[3]["rev"], rows[3]["changed_keys"]), (1, ["default_provider"]))
            api = json.loads(e.get("/api/audit?limit=3")[1])
            self.assertEqual([x["result"] for x in api], ["ok", "rev_conflict", "invalid"])
            self.assertEqual(len(json.loads(e.get("/api/audit?limit=abc")[1])), 6)
            self.assertEqual(len(json.loads(e.get("/api/audit?limit=99999")[1])), 6)
        finally:
            e.close()

    def test_audit_and_settings_routes_are_404_without_stores(self):
        svc = StubSvc()
        srv = ds.start(svc, 0, tick=0.02)
        try:
            for path in ("/api/settings", "/api/audit"):
                r, _ = request(srv.port, "GET", path, [("Host", f"127.0.0.1:{srv.port}")])
                self.assertEqual(r.status, 404, path)
            hdr = [("Host", f"127.0.0.1:{srv.port}"), ("Origin", f"http://127.0.0.1:{srv.port}"), ("X-Wowf-Token", srv.guard.token),
                   ("Content-Type", "application/json"), ("Content-Length", "2")]
            r, _ = request(srv.port, "PUT", "/api/settings", hdr, b"{}")
            self.assertEqual(r.status, 404)
            r, _ = request(srv.port, "PUT", "/api/persona", hdr, b"{}")        # 감사 저장소가 없어도 쓰기 자체는 된다
            self.assertEqual(r.status, 200)
        finally:
            ds.stop(srv)


class SettingsStoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wowf_settings_"))
        self.path = self.tmp / "settings.json"

    def tearDown(self):
        for p in self.tmp.glob("*"):
            p.unlink()
        self.tmp.rmdir()

    def test_defaults_and_first_put(self):
        s = SettingsStore(self.path)
        self.assertEqual(s.snapshot(), defaults())
        self.assertFalse(self.path.exists())
        doc, changed = s.put({"rev": 0, "default_provider": "codex"})
        self.assertEqual((doc["rev"], doc["default_provider"], changed), (1, "codex", ["default_provider"]))
        self.assertGreater(doc["updated_at"], 0)
        again = SettingsStore(self.path)
        self.assertEqual(again.snapshot(), doc)
        self.assertEqual(list(self.tmp.glob("*.tmp")), [])

    def test_rev_conflict_and_monotonic(self):
        s = SettingsStore(self.path)
        s.put({"rev": 0})
        s.put({"rev": 1})
        with self.assertRaises(RevConflict) as cm:
            s.put({"rev": 1, "default_provider": "gemini"})
        self.assertEqual(cm.exception.current, 2)
        self.assertEqual(s.snapshot()["default_provider"], "claude")
        for bad in ({}, {"rev": "2"}, {"rev": True}, {"rev": 2.0}):
            with self.assertRaises(Invalid):
                s.put(bad)
        self.assertEqual(SettingsStore(self.path).rev, 2)

    def test_only_one_of_concurrent_writers_wins(self):
        s = SettingsStore(self.path)
        results = []

        def go(i):
            try:
                s.put({"rev": 0, "default_provider": ("claude", "codex", "gemini")[i % 3]})
                results.append("ok")
            except RevConflict:
                results.append("conflict")
        ts = [threading.Thread(target=go, args=(i,)) for i in range(9)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual((results.count("ok"), results.count("conflict")), (1, 8))
        self.assertEqual(s.rev, 1)
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8"))["rev"], 1)

    def test_validation_table(self):
        s = SettingsStore(self.path)
        good = {"rev": 0, "tiers": {"deep": {"provider": "claude", "model": "m-1.2:x"}, "salvage": {"same_as_deep": True}},
                "limits": {"daily_usd": 5, "daily_tokens": None}}
        bad = [
            ({"default_provider": "evil"}, "default_provider"), ({"default_provider": 3}, "default_provider"),
            ({"tiers": []}, "tiers"), ({"tiers": {"other": {}}}, "tiers"),
            ({"tiers": {"deep": {"same_as_deep": True}}}, "tiers.deep"),
            ({"tiers": {"deep": {"provider": "claude"}}}, "tiers.deep"),
            ({"tiers": {"deep": {"provider": "claude", "model": "a b"}}}, "tiers.deep.model"),
            ({"tiers": {"deep": {"provider": "claude", "model": "x" * 65}}}, "tiers.deep.model"),
            ({"tiers": {"deep": {"provider": "nope", "model": "m"}}}, "tiers.deep.provider"),
            ({"tiers": {"deep": {"provider": "claude", "model": "m", "key": "sk-secret"}}}, "tiers.deep"),
            ({"tiers": {"salvage": {"same_as_deep": False}}}, "tiers.salvage.same_as_deep"),
            ({"fallback": {"enabled": True, "provider": "codex"}}, "fallback.enabled"),
            ({"fallback": {"enabled": False}}, "fallback"), ({"fallback": {"enabled": False, "provider": "evil"}}, "fallback.provider"),
            ({"limits": {"daily_usd": -1, "daily_tokens": None}}, "limits.daily_usd"),
            ({"limits": {"daily_usd": True, "daily_tokens": None}}, "limits.daily_usd"),
            ({"limits": {"daily_usd": None, "daily_tokens": 1.5}}, "limits.daily_tokens"),
            ({"limits": {"daily_usd": None, "daily_tokens": 10 ** 13}}, "limits.daily_tokens"),
            ({"limits": {"daily_usd": None}}, "limits"),
            ({"ack": {"codex": {"version": "9.8-v1", "at": 1}}}, "ack"),
            ({"schema": 2}, "schema"), ({"api_key": "sk-secret"}, "body"),
        ]
        for patch, field in bad:
            with self.subTest(patch=patch):
                with self.assertRaises(Invalid) as cm:
                    s.put({"rev": 0, **patch})
                self.assertEqual(cm.exception.field, field)
                self.assertNotIn("sk-secret", str(cm.exception))
        with self.assertRaises(Invalid):
            s.put([1])
        self.assertEqual((s.rev, self.path.exists()), (0, False))
        doc, changed = s.put(good)
        self.assertEqual(sorted(changed), ["limits.daily_usd", "tiers.deep", "tiers.salvage"])
        self.assertEqual(doc["tiers"]["salvage"], {"same_as_deep": True})

    def test_unknown_top_level_keys_are_preserved(self):
        self.path.write_text(json.dumps({**defaults(), "rev": 4, "future": {"a": [1, 2]}, "session": {"policy": "x"}}), encoding="utf-8")
        s = SettingsStore(self.path)
        self.assertEqual(s.snapshot()["future"], {"a": [1, 2]})
        doc, _ = s.put({"rev": 4, "default_provider": "gemini"})                 # 알 수 없는 키를 빼고 보내도 유지
        self.assertEqual(doc["future"], {"a": [1, 2]})
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8"))["session"], {"policy": "x"})
        s.put({**doc, "future": {"a": [1, 2]}})                                  # 받은 문서를 그대로 돌려보내도 된다
        with self.assertRaises(Invalid):
            s.put({"rev": 6, "future": {"a": "changed"}})
        with self.assertRaises(Invalid):
            s.put({"rev": 6, "brand_new_key": 1})
        self.assertEqual(SettingsStore(self.path).snapshot()["future"], {"a": [1, 2]})

    def test_broken_file_is_moved_aside_never_overwritten(self):
        s = SettingsStore(self.path)
        for i, content in enumerate(("{not json", json.dumps({"schema": 9, "rev": 1}), json.dumps([1]),
                                     json.dumps({**defaults(), "default_provider": "evil"}),
                                     json.dumps({**defaults(), "fallback": {"enabled": True, "provider": "codex"}}))):
            self.path.write_text(content, encoding="utf-8")
            s = SettingsStore(self.path)
            self.assertEqual(s.snapshot(), defaults(), content)
            name = "settings.json.bad" if i == 0 else f"settings.json.bad.{i}"
            self.assertEqual((self.tmp / name).read_text(encoding="utf-8"), content)
            self.assertEqual(s.bad_moved, self.tmp / name)
            self.assertFalse(self.path.exists())
        s.put({"rev": 0})
        self.assertEqual(SettingsStore(self.path).rev, 1)

    def test_failed_write_keeps_old_value_and_leaves_no_temp(self):
        s = SettingsStore(self.path)
        s.put({"rev": 0, "default_provider": "codex"})
        before = self.path.read_text(encoding="utf-8")

        def boom(a, b):
            raise OSError("disk full")
        s.replace = boom
        with self.assertRaises(SaveFailed):
            s.put({"rev": 1, "default_provider": "gemini"})
        self.assertEqual((s.snapshot()["default_provider"], s.rev), ("codex", 1))
        self.assertEqual(self.path.read_text(encoding="utf-8"), before)
        self.assertEqual(list(self.tmp.glob("*.tmp")), [])

    def test_permission_error_is_retried(self):
        calls = []

        def flaky(a, b):
            calls.append(1)
            if len(calls) < 3:
                raise PermissionError("sharing violation")
            os.replace(a, b)
        s = SettingsStore(self.path, sleep=lambda _s: None, replace=flaky)
        s.put({"rev": 0, "default_provider": "codex"})
        self.assertEqual(len(calls), 3)
        self.assertEqual(SettingsStore(self.path).snapshot()["default_provider"], "codex")
        s2 = SettingsStore(self.tmp / "b.json", sleep=lambda _s: None, replace=lambda a, b: (_ for _ in ()).throw(PermissionError("x")))
        with self.assertRaises(SaveFailed):
            s2.put({"rev": 0})

    def test_crash_between_temp_write_and_replace_keeps_the_original(self):
        s = SettingsStore(self.path)
        s.put({"rev": 0, "default_provider": "codex"})
        before = self.path.read_bytes()
        code = (f"import os, sys\nsys.path.insert(0, {str(HERE)!r})\nfrom wask.settings_store import SettingsStore\n"
                f"st = SettingsStore({str(self.path)!r}, replace=lambda a, b: os._exit(3))\n"
                "st.put({'rev': 1, 'default_provider': 'gemini'})\nos._exit(0)\n")
        p = subprocess.run([sys.executable, "-X", "utf8", "-I", "-c", code], capture_output=True, timeout=60)
        self.assertEqual(p.returncode, 3, p.stderr)
        self.assertEqual(self.path.read_bytes(), before)
        again = SettingsStore(self.path)
        self.assertEqual((again.rev, again.snapshot()["default_provider"]), (1, "codex"))
        self.assertIsNone(again.bad_moved)
        self.assertEqual(len(list(self.tmp.glob("*.tmp"))), 1)                  # 임시 파일은 남을 수 있다. 다음 쓰기가 같은 이름을 덮어쓴다
        again.put({"rev": 1, "default_provider": "gemini"})
        self.assertEqual(list(self.tmp.glob("*.tmp")), [])

    def test_file_has_no_secret_looking_fields(self):
        s = SettingsStore(self.path)
        s.put({"rev": 0, "tiers": {"deep": {"provider": "claude", "model": "m"}}})
        text = self.path.read_text(encoding="utf-8")
        keys = set()

        def walk(o):
            if isinstance(o, dict):
                for k, v in o.items():
                    keys.add(k)
                    walk(v)
        walk(json.loads(text))
        keys.discard("daily_tokens")                      # 토큰 수 한도(숫자)
        for word in ("token", "secret", "password", "key", "email", "code", "cred"):
            self.assertEqual([k for k in keys if word in k.lower()], [], word)


class NoPathAndExtension(unittest.TestCase):
    """경로가 None(메모리만)일 때와, 키를 더하는 법(SECTIONS 한 줄)이 호환되는지."""

    def test_stores_without_a_path_work_in_memory_and_touch_no_file(self):
        s = SettingsStore(None)
        doc, changed = s.put({"rev": 0, "default_provider": "codex"})
        self.assertEqual((doc["rev"], changed, s.snapshot()["default_provider"]), (1, ["default_provider"], "codex"))
        s.patch({"limits": {"daily_usd": 1, "daily_tokens": None}})
        self.assertEqual(s.rev, 2)
        a = AuditLog(None)
        a.record("persona_put", "ok")
        self.assertEqual((a.tail(5), a.prune(), a.failed), ([], 0, 0))

    def test_patch_is_server_side_update_without_rev(self):
        tmp = Path(tempfile.mkdtemp(prefix="wowf_patch_"))
        try:
            s = SettingsStore(tmp / "settings.json")
            s.put({"rev": 0})
            doc, changed = s.patch({"default_provider": "gemini"})
            self.assertEqual((doc["rev"], changed), (2, ["default_provider"]))
            for bad in ({"rev": 9}, {"ack": {}}, {"schema": 1}, {"updated_at": 1}, {"future": 1}, [1]):
                with self.assertRaises(Invalid):
                    s.patch(bad)  # type: ignore[arg-type]
            with self.assertRaises(Invalid):
                s.patch({"default_provider": "evil"})
            self.assertEqual(SettingsStore(tmp / "settings.json").snapshot()["default_provider"], "gemini")
        finally:
            for p in tmp.glob("*"):
                p.unlink()
            tmp.rmdir()

    def test_adding_a_section_is_one_line_and_compatible_both_ways(self):
        import wask.settings_store as ss
        tmp = Path(tempfile.mkdtemp(prefix="wowf_ext_"))
        path = tmp / "settings.json"
        try:
            old_code = SettingsStore(path)
            old_code.put({"rev": 0, "default_provider": "codex"})                 # 키가 더해지기 전 코드가 쓴 파일
            sec = ss.Section(lambda: {"done": False}, lambda v: {"done": bool(v["done"])} if isinstance(v, dict) and set(v) == {"done"} else (_ for _ in ()).throw(Invalid("onboarding", "type")))
            ss.SECTIONS["onboarding"] = sec
            ss.KNOWN_KEYS = ss.SERVER_KEYS + tuple(ss.SECTIONS)
            try:
                new_code = SettingsStore(path)                                      # 새 코드가 옛 파일을 읽으면 기본값
                self.assertEqual(new_code.snapshot()["onboarding"], {"done": False})
                self.assertEqual(new_code.rev, 1)
                new_code.patch({"onboarding": {"done": True}})
                with self.assertRaises(Invalid):
                    new_code.put({"rev": 2, "onboarding": {"done": 1, "x": 1}})
            finally:
                del ss.SECTIONS["onboarding"]
                ss.KNOWN_KEYS = ss.SERVER_KEYS + tuple(ss.SECTIONS)
            older = SettingsStore(path)                                             # 키를 모르는 코드는 새 파일을 읽고 그 키를 보존한다
            self.assertEqual(older.snapshot()["onboarding"], {"done": True})
            older.put({"rev": 2, "default_provider": "gemini"})
            self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["onboarding"], {"done": True})
            self.assertEqual(older.snapshot()["schema"], 1)
        finally:
            for p in tmp.glob("*"):
                p.unlink()
            tmp.rmdir()


class AuditRetentionAndDenyCollapse(unittest.TestCase):
    """감사 로그: 회전·하루 경과 때의 보관 정리(M3)와 인증 전 거부의 묶음 기록(m1)."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wowf_audit2_"))
        self.path = self.tmp / "audit.jsonl"
        self.clock = FakeClock()
        self.clock.t = 1_800_000_000.0

    def tearDown(self):
        for p in self.tmp.glob("*"):
            p.unlink()
        self.tmp.rmdir()

    def ids(self, p):
        return [json.loads(x)["req_id"] for x in p.read_text(encoding="utf-8").splitlines()] if p.is_file() else []

    def test_rotation_prunes_old_lines_moved_to_dot_one(self):
        a = AuditLog(self.path, clock=self.clock, max_bytes=300, days=0.1)       # 보관 2.4 시간
        n = 0
        while not self.path.is_file() or self.path.stat().st_size < 300:
            a.record("persona_put", "ok", req_id=f"{n:08x}")
            n += 1
        self.assertFalse(self.path.with_name("audit.jsonl.1").exists())
        self.clock.t += 3 * 3600                                                    # 하루가 안 지났으니 정리 주기는 아니다
        a.record("persona_put", "ok", req_id="ffffffff")                            # 이 쓰기가 회전을 일으킨다
        self.assertEqual(self.ids(self.path), ["ffffffff"])
        self.assertEqual(self.ids(self.path.with_name("audit.jsonl.1")), [])        # 옮겨진 옛 줄도 지워진다

    def test_old_lines_are_pruned_a_day_after_the_last_prune_without_restart(self):
        a = AuditLog(self.path, clock=self.clock, days=1)
        a.record("persona_put", "ok", req_id="00000001")
        self.clock.t += 3600
        a.record("persona_put", "ok", req_id="00000002")
        self.clock.t += 23 * 3600 - 1
        a.record("persona_put", "ok", req_id="00000003")                            # 마지막 정리(시작)로부터 24시간 미만
        self.assertEqual(self.ids(self.path), ["00000001", "00000002", "00000003"])
        self.clock.t += 2 * 86400
        a.record("persona_put", "ok", req_id="00000004")                            # 하루 넘음: 쓰기 전에 정리
        self.assertEqual(self.ids(self.path), ["00000004"])

    def test_denied_lines_collapse_per_action_and_code_with_a_summary(self):
        a = AuditLog(self.path, clock=self.clock)
        for _ in range(500):
            a.record_denied("settings_put", "bad_token")
        a.record_denied("settings_put", "forbidden_origin")                          # 코드가 다르면 따로
        a.record_denied("persona_put", "bad_token")                                  # 액션이 다르면 따로
        a.record("settings_put", "ok", rev=1, req_id="0000000a")                      # 인증 뒤 쓰기는 줄이지 않는다
        a.record("settings_put", "ok", rev=2, req_id="0000000b")
        rows = a.tail(50)
        self.assertEqual([(r["action"], r["result"]) for r in rows],
                         [("settings_put", "bad_token"), ("settings_put", "forbidden_origin"), ("persona_put", "bad_token"),
                          ("settings_put", "ok"), ("settings_put", "ok")])
        self.assertTrue(all("count" not in r for r in rows))
        self.clock.t += 59
        a.record_denied("settings_put", "bad_token")                                 # 창 안: 아직 센다
        self.assertEqual(len(a.tail(50)), 5)
        self.clock.t += 2                                                            # 창이 끝남: 요약 한 줄 + 새 첫 건
        a.record_denied("settings_put", "bad_token")
        rows = a.tail(50)
        summary = [r for r in rows if "count" in r]
        self.assertEqual([(r["action"], r["result"], r["count"]) for r in summary], [("settings_put", "bad_token", 500)])
        self.assertEqual(len(rows), 7)                                                # 5 + 요약 + 새 첫 건
        self.assertLess(self.path.stat().st_size, 2000)                               # 500건이 파일을 키우지 않는다

    def test_summary_is_written_by_tail_after_the_window_even_without_new_events(self):
        a = AuditLog(self.path, clock=self.clock)
        for _ in range(7):
            a.record_denied("persona_put", "bad_token")
        self.assertEqual([r.get("count") for r in a.tail(10)], [None])
        self.clock.t += 61
        self.assertEqual([r.get("count") for r in a.tail(10)], [None, 6])
        self.assertEqual([r.get("count") for r in a.tail(10)], [None, 6])            # 두 번 쓰이지 않는다

    def test_count_field_is_validated(self):
        a = AuditLog(self.path, clock=self.clock)
        a._append(a._row("persona_put", "bad_token", count="9"))
        a._append(a._row("persona_put", "bad_token", count=True))
        a._append(a._row("persona_put", "bad_token", count=0))
        self.assertTrue(all("count" not in r for r in a.tail(10)))

    def test_http_flood_before_auth_cannot_push_out_authenticated_records(self):
        e = Env()
        try:
            e.write("PUT", "/api/persona", {"name": "형"})
            for _ in range(300):
                e.write("PUT", "/api/persona", {"name": "형"}, **{"X-Wowf-Token": "x"})
                e.write("PUT", "/api/settings", {"rev": 0}, Origin="http://evil.example")
            e.write("PUT", "/api/settings", {"rev": 0})
            rows = e.audit_rows()
            self.assertEqual([(r["action"], r["result"]) for r in rows],
                             [("persona_put", "ok"), ("persona_put", "bad_token"), ("settings_put", "forbidden_origin"),
                              ("settings_put", "ok")])
            self.assertLess((e.tmp / "audit.jsonl").stat().st_size, 1000)
            for _ in range(5):                                                       # 인증 뒤 거부(형식 오류)는 줄이지 않는다
                e.write("PUT", "/api/settings", b"{", )
            self.assertEqual([r["result"] for r in e.audit_rows()].count("bad_json"), 5)
        finally:
            e.close()


class RevAndRateBoundaries(unittest.TestCase):
    """검수에서 살아남은 변이를 잡는 경계 시험: 미래 rev 거부, 속도 제한 창 길이."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wowf_bound_"))

    def tearDown(self):
        for p in self.tmp.glob("*"):
            p.unlink()
        self.tmp.rmdir()

    def test_future_rev_is_a_conflict_and_changes_nothing(self):
        path = self.tmp / "settings.json"
        s = SettingsStore(path)
        s.put({"rev": 0, "default_provider": "codex"})
        before = path.read_bytes()
        for rev in (2, 6, 10**6):
            with self.assertRaises(RevConflict) as cm:
                s.put({"rev": rev, "default_provider": "gemini"})
            self.assertEqual(cm.exception.current, 1)
        self.assertEqual((s.rev, s.snapshot()["default_provider"], path.read_bytes()), (1, "codex", before))

    def test_future_rev_over_http_is_409(self):
        e = Env()
        try:
            r, out = e.write("PUT", "/api/settings", {"rev": 5, "default_provider": "codex"})
            d = json.loads(out)
            self.assertEqual((r.status, d["error"], d["rev"]), (409, "rev_conflict", 0))
            self.assertEqual(e.settings_rev, 0)
            self.assertFalse((e.tmp / "settings.json").exists())
            self.assertEqual([x["result"] for x in e.audit_rows()], ["rev_conflict"])
        finally:
            e.close()

    def test_rate_window_has_the_full_length(self):
        clock = FakeClock()
        lim = wg.RateLimiter(clock)
        for _ in range(3):
            self.assertIsNone(lim.allow("k", 3, 60.0))
        t0 = clock.t
        for dt in (0.5, 29.9, 30.0, 59.0, 59.99):                                    # 창의 절반이 지나도 막혀 있다
            clock.t = t0 + dt
            wait = lim.allow("k", 3, 60.0)
            self.assertIsNotNone(wait, dt)
            self.assertGreaterEqual(wait, 1)
            self.assertLessEqual(wait, 60)
        clock.t = t0 + 59.99
        self.assertEqual(lim.allow("k", 3, 60.0), 1)                                  # 올림: 0.01초 남아도 1초
        clock.t = t0 + 60.0
        self.assertIsNone(lim.allow("k", 3, 60.0))                                    # 창이 끝나면 풀린다

    def test_rate_window_over_http(self):
        clock = FakeClock()
        e = Env(rate=(2, 60.0), rate_clock=clock)
        try:
            t0 = clock.t
            for _ in range(2):
                self.assertEqual(e.write("PUT", "/api/persona", {"name": "형"})[0].status, 200)
            clock.t = t0 + 30
            r, _ = e.write("PUT", "/api/persona", {"name": "형"})
            self.assertEqual(r.status, 429)
            self.assertEqual(int(r.getheader("Retry-After") or 0), 30)
            clock.t = t0 + 59.99
            self.assertEqual(e.write("PUT", "/api/persona", {"name": "형"})[0].status, 429)
            clock.t = t0 + 60
            self.assertEqual(e.write("PUT", "/api/persona", {"name": "형"})[0].status, 200)
        finally:
            e.close()

    def test_check_token_has_no_plain_comparison(self):
        src = (HERE / "wask" / "write_guard.py").read_text(encoding="utf-8")
        body = src[src.index("def check_token"):]
        body = body[:body.index("\n    def ", 10)] if "\n    def " in body[10:] else body
        self.assertIn("compare_digest", body)
        self.assertNotRegex(body.replace("len(values) != 1", ""), r"==|!=")          # 토큰을 일반 비교(==, !=)로 견주지 않는다


class RequestTimeout(unittest.TestCase):
    """요청을 읽다 멈춘 연결은 스레드를 붙잡지 않는다(소켓 제한 시간)."""

    def test_handler_has_a_socket_timeout(self):
        self.assertEqual(ds.Handler.timeout, ds.REQUEST_TIMEOUT_S)
        self.assertTrue(0 < ds.REQUEST_TIMEOUT_S <= 60)

    def test_stalled_body_is_audited_and_the_connection_is_closed(self):
        import socket
        with mock.patch.object(ds.Handler, "timeout", 0.5):
            e = Env()
            try:
                s = socket.create_connection(("127.0.0.1", e.port), timeout=5)
                head = "".join(f"{k}: {v}\r\n" for k, v in e.good_headers())
                s.sendall(f"PUT /api/settings HTTP/1.1\r\n{head}Content-Length: 50\r\n\r\n{{\"rev\"".encode())
                s.settimeout(5)
                self.assertEqual(s.recv(4096), b"")                                     # 서버가 먼저 닫는다(응답 없음)
                s.close()
                self.assertEqual([(x["action"], x["result"]) for x in e.audit_rows()], [("settings_put", "read_timeout")])
                self.assertEqual(e.settings_rev, 0)
            finally:
                e.close()

    def test_stalled_headers_close_the_connection(self):
        import socket
        with mock.patch.object(ds.Handler, "timeout", 0.5):
            e = Env()
            try:
                s = socket.create_connection(("127.0.0.1", e.port), timeout=5)
                s.sendall(b"PUT /api/settings HTTP/1.1\r\nHost: 127.0.0.1\r\n")
                s.settimeout(5)
                self.assertEqual(s.recv(4096), b"")
                s.close()
            finally:
                e.close()


class AfterAuthRejectionsAndDrain(unittest.TestCase):
    """인증 뒤 거부는 줄이지 않고 모두 남는다. 거부한 요청의 본문 읽어 버리기와 연결 전체 마감. 깊이 경계. 묶음 표의 한도."""

    def test_every_post_auth_rejection_leaves_one_line(self):
        e = Env()
        try:
            for _ in range(3):
                r, _o = e.write("PUT", "/api/settings", {"rev": 0}, **{"Content-Type": "text/plain"})
                self.assertEqual(r.status, 415)
            for _ in range(2):
                r, _o = e.write("PUT", "/api/settings", b"x" * (16 * 1024 + 1))
                self.assertEqual(r.status, 413)
            r, _o = e.write("PUT", "/api/settings", {"rev": 0}, **{"Content-Length": None})
            self.assertEqual(r.status, 411)
            self.assertEqual([x["result"] for x in e.audit_rows()],
                             ["unsupported_media_type"] * 3 + ["body_too_large"] * 2 + ["length_required"])
            self.assertTrue(all("count" not in x for x in e.audit_rows()))
        finally:
            e.close()

    def test_every_rate_limited_request_leaves_one_line(self):
        clock = FakeClock()
        e = Env(rate=(1, 60.0), rate_clock=clock)
        try:
            self.assertEqual(e.write("PUT", "/api/persona", {"name": "형"})[0].status, 200)
            for _ in range(4):
                self.assertEqual(e.write("PUT", "/api/persona", {"name": "형"})[0].status, 429)
            self.assertEqual([x["result"] for x in e.audit_rows()], ["ok"] + ["rate_limited"] * 4)
        finally:
            e.close()

    @staticmethod
    def raw(port, headers_extra, cl, first=b""):
        import socket
        s = socket.create_connection(("127.0.0.1", port), timeout=5)
        head = (f"PUT /api/settings HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nOrigin: http://127.0.0.1:{port}\r\n"
                f"X-Wowf-Token: bad\r\nContent-Type: application/json\r\nContent-Length: {cl}\r\n{headers_extra}\r\n").encode()
        s.sendall(head + first)
        return s

    def test_rejected_body_is_read_and_discarded_then_the_connection_closes(self):
        import time
        e = Env()
        try:
            body = b"x" * 3000
            s = self.raw(e.port, "", len(body), body[:10])                       # 본문의 일부만 먼저 보낸다
            s.settimeout(5)
            t0 = time.monotonic()
            data = b""
            while b"\r\n\r\n" not in data:
                data += s.recv(4096)
            self.assertTrue(data.startswith(b"HTTP/1.1 403"), data[:60])
            time.sleep(0.2)                                                       # 서버는 나머지 본문을 기다리며 읽어 버린다
            s.sendall(body[10:])                                                  # 안 읽고 닫았다면 여기서 연결이 끊긴다
            while True:
                chunk = s.recv(4096)                                              # 끊김 없이 EOF 까지
                if not chunk:
                    break
                data += chunk
            self.assertIn(b"bad_token", data)
            self.assertLess(time.monotonic() - t0, 2.0)
            s.close()
        finally:
            e.close()

    def test_slow_trickle_cannot_hold_the_connection_past_the_overall_deadline(self):
        import socket
        import time
        with mock.patch.object(ds, "DRAIN_TIMEOUT_S", 0.6):
            e = Env()
            try:
                s = self.raw(e.port, "", 5000)                                    # 본문을 약속만 하고 천천히 보낸다
                s.settimeout(0.2)
                t0 = time.monotonic()
                closed = None
                while time.monotonic() - t0 < 4:
                    try:
                        s.sendall(b"x")
                    except OSError:
                        closed = time.monotonic() - t0
                        break
                    try:
                        if s.recv(4096) == b"":                                   # 서버가 닫았다
                            closed = time.monotonic() - t0
                            break
                    except socket.timeout:
                        pass
                    except OSError:
                        closed = time.monotonic() - t0
                        break
                    time.sleep(0.15)
                s.close()
                self.assertIsNotNone(closed, "서버가 마감 뒤에도 연결을 붙잡고 있다")
                self.assertLess(closed, 2.0)                                      # 한 바이트가 0.15초마다 와도 0.6초 마감 + 여유
            finally:
                e.close()

    def test_deadline_is_a_single_overall_limit_in_the_source(self):
        src = (HERE / "wask" / "dashboard_server.py").read_text(encoding="utf-8")
        body = src[src.index("def _drain_unread"):src.index("def _reject_unread")]
        self.assertIn("time.monotonic()", body)
        self.assertNotIn("settimeout(DRAIN_TIMEOUT_S)", body)

    def test_depth_limit_boundary_32_ok_33_rejected(self):
        from wask.settings_store import DEPTH_MAX, _depth_ok

        def nest(d):                       # 깊이 d 인 중첩 리스트(d=1 은 빈 리스트)
            v = []
            for _ in range(d - 1):
                v = [v]
            return v
        self.assertEqual(DEPTH_MAX, 32)
        self.assertTrue(_depth_ok(nest(32)))
        self.assertFalse(_depth_ok(nest(33)))
        self.assertTrue(_depth_ok({"a": {"b": [1, 2]}}))
        tmp = Path(tempfile.mkdtemp(prefix="wowf_depth_"))
        try:
            s = SettingsStore(tmp / "settings.json")
            with self.assertRaises(Invalid) as cm:
                s.put({"rev": 0, "future": nest(31)})                            # 본문 전체 깊이 32: 깊이 검사는 통과(모르는 키라 거절)
            self.assertEqual((cm.exception.field, cm.exception.reason), ("body", "unknown_key"))
            with self.assertRaises(Invalid) as cm:
                s.put({"rev": 0, "future": nest(32)})                            # 33
            self.assertEqual((cm.exception.field, cm.exception.reason), ("body", "too_deep"))
            self.assertEqual(s.rev, 0)
            with self.assertRaises(Invalid):
                s.patch({"future": nest(40)})
        finally:
            for p in tmp.glob("*"):
                p.unlink()
            tmp.rmdir()

    def test_pending_table_is_bounded_and_flushes_summaries(self):
        import wask.audit_log as al
        clock = FakeClock()
        clock.t = 1_800_000_000.0
        self.assertEqual(al.PENDING_MAX, 64)
        tmp = Path(tempfile.mkdtemp(prefix="wowf_pend_"))
        try:
            a = AuditLog(tmp / "audit.jsonl", clock=clock)
            for i in range(al.PENDING_MAX):
                a.record_denied(f"act{i}", "bad_token")
                a.record_denied(f"act{i}", "bad_token")                           # 하나씩 센다
            self.assertEqual(len(a.pending), al.PENDING_MAX)
            a.record_denied("overflow", "bad_token")                              # 표가 가득: 요약을 먼저 쓰고 비운다
            self.assertEqual(list(a.pending), [("overflow", "bad_token")])
            rows = a.tail(500)
            self.assertEqual(sum(1 for r in rows if r.get("count") == 1), al.PENDING_MAX)
            self.assertEqual(len(rows), al.PENDING_MAX * 2 + 1)
        finally:
            for p in tmp.glob("*"):
                p.unlink()
            tmp.rmdir()


class DeepJsonAndUnreadableFile(unittest.TestCase):
    """깊게 중첩된 JSON(RecursionError)과 읽기 오류(정상 파일을 .bad 로 옮기지 않는다)."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wowf_robust_"))
        self.path = self.tmp / "settings.json"

    def tearDown(self):
        for p in self.tmp.glob("*"):
            if p.is_dir():
                p.rmdir()
            else:
                p.unlink()
        self.tmp.rmdir()

    # ---------- M1: 깊은 중첩 ----------
    def test_deeply_nested_request_body_is_400_bad_json_and_audited(self):
        e = Env()
        try:
            deep = ("[" * 8000 + "]" * 8000).encode()
            r, out = e.write("PUT", "/api/settings", deep)
            self.assertEqual((r.status, json.loads(out)["error"]), (400, "bad json"))
            self.assertEqual([(x["action"], x["result"]) for x in e.audit_rows()], [("settings_put", "bad_json")])
            self.assertEqual(e.settings_rev, 0)
            r, _ = e.write("PUT", "/api/settings", {"rev": 0})            # 서버는 살아 있다
            self.assertEqual(r.status, 200)
            obj = ('{"a":' * 150 + "1" + "}" * 150).encode()               # 파싱은 되지만 너무 깊다
            r, out = e.write("PUT", "/api/settings", b'{"rev":1,"future":' + obj + b"}")
            d = json.loads(out)
            self.assertEqual((r.status, d["error"], d["reason"]), (422, "invalid", "too_deep"))
            self.assertEqual(e.settings_rev, 1)
        finally:
            e.close()

    def test_deeply_nested_settings_file_is_moved_aside(self):
        for i, text in enumerate(("[" * 100000 + "]" * 100000, '{"schema":1,"rev":1,"future":' + '{"a":' * 500 + "1" + "}" * 500 + "}")):
            self.path.write_text(text, encoding="utf-8")
            s = SettingsStore(self.path)
            self.assertEqual(s.snapshot(), defaults())
            self.assertFalse(s.read_only)
            self.assertEqual(s.bad_moved, self.tmp / ("settings.json.bad" if i == 0 else f"settings.json.bad.{i}"))
            self.assertFalse(self.path.exists())
        s.put({"rev": 0})

    def test_deeply_nested_audit_lines_are_skipped_not_fatal(self):
        a = AuditLog(self.tmp / "audit.jsonl")
        a.record("persona_put", "ok", req_id="00000001")
        with open(self.tmp / "audit.jsonl", "a", encoding="utf-8") as f:
            f.write("[" * 100000 + "]" * 100000 + "\n")
        a.record("persona_put", "ok", req_id="00000002")
        self.assertEqual([r["req_id"] for r in a.tail(10)], ["00000001", "00000002"])
        a.days = 90
        self.assertEqual(a.prune(), 1)                                      # 읽을 수 없는 줄은 지운다(깨진 줄과 같다)
        self.assertEqual([r["req_id"] for r in a.tail(10)], ["00000001", "00000002"])

    # ---------- M2: 읽기 오류 ----------
    def test_read_error_is_retried_then_raised_and_never_moves_the_file(self):
        SettingsStore(self.path).put({"rev": 0, "default_provider": "codex"})
        before = self.path.read_bytes()
        real = Path.read_bytes
        calls = []

        def flaky(p):
            if p == self.path and len(calls) < 2:
                calls.append(1)
                raise PermissionError("locked")
            return real(p)
        with mock.patch.object(Path, "read_bytes", flaky):                  # 두 번 실패한 뒤 읽힌다
            s = SettingsStore(self.path, sleep=lambda _s: None)
        self.assertEqual((len(calls), s.snapshot()["default_provider"]), (2, "codex"))
        with mock.patch.object(Path, "read_bytes", side_effect=PermissionError("locked")) as m:
            with self.assertRaises(SettingsError) as cm:
                SettingsStore(self.path, sleep=lambda _s: None)
        self.assertEqual((cm.exception.args, m.call_count), (("read_failed",), 3))
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(list(self.tmp.glob("*.bad*")), [])

    def test_directory_in_place_of_the_file_is_a_read_error(self):
        self.path.mkdir()
        with self.assertRaises(SettingsError):
            SettingsStore(self.path, sleep=lambda _s: None)
        self.assertTrue(self.path.is_dir())

    def test_missing_file_is_defaults_not_an_error(self):
        self.assertEqual(SettingsStore(self.path).snapshot(), defaults())

    def test_unmovable_broken_file_makes_the_store_read_only(self):
        self.path.write_text("{not json", encoding="utf-8")
        with mock.patch("wask.settings_store.os.replace", side_effect=OSError("denied")):
            s = SettingsStore(self.path)
        self.assertTrue(s.read_only)
        self.assertEqual(s.snapshot(), defaults())
        for call in (lambda: s.put({"rev": 0}), lambda: s.patch({"default_provider": "codex"})):
            with self.assertRaises(SaveFailed):
                call()
        self.assertEqual(self.path.read_text(encoding="utf-8"), "{not json")       # 깨진 원본은 그대로

    def test_all_bad_names_taken_makes_the_store_read_only(self):
        names = ["settings.json.bad"] + [f"settings.json.bad.{i}" for i in range(1, 100)]
        for n in names:
            (self.tmp / n).write_text(n, encoding="utf-8")
        self.path.write_text('{"schema": 9, "rev": 1}', encoding="utf-8")
        s = SettingsStore(self.path)
        self.assertTrue(s.read_only)
        with self.assertRaises(SaveFailed):
            s.put({"rev": 0})
        self.assertEqual(self.path.read_text(encoding="utf-8"), '{"schema": 9, "rev": 1}')
        self.assertTrue(all((self.tmp / n).read_text(encoding="utf-8") == n for n in names))

    def test_http_put_on_read_only_store_is_500_and_audited(self):
        self.path.write_text("{not json", encoding="utf-8")
        with mock.patch("wask.settings_store.os.replace", side_effect=OSError("denied")):
            store = SettingsStore(self.path)
        e = Env()
        try:
            e.srv.settings = store
            r, out = e.write("PUT", "/api/settings", {"rev": 0})
            self.assertEqual((r.status, json.loads(out)["error"]), (500, "settings_save_failed"))
            self.assertEqual([x["result"] for x in e.audit_rows()], ["settings_save_failed"])
        finally:
            e.close()

    def test_service_starts_without_settings_api_when_the_file_cannot_be_read(self):
        data = self.tmp / "data"
        (data / "ask" / "settings.json").mkdir(parents=True)                 # 파일 자리의 폴더: 읽기 오류
        game = self.tmp / "game"
        (game / "Logs").mkdir(parents=True)
        (game / "Logs" / "General.log").write_text("", encoding="utf-8")
        env = {**os.environ, "PYTHONUTF8": "1", "PYTHONPATH": str(HERE)}
        for k in ("SSLKEYLOGFILE", "WASK_RESOURCE_DIR", "WASK_DATA_DIR"):
            env.pop(k, None)
        env["WASK_NO_DIALOG"] = "1"
        r = subprocess.run([sys.executable, "-B", "-X", "utf8", "-m", "wask.service", "--fake", "--data-dir", str(data),
                            "--game-root", str(game), "--dashboard-port", "0", "--max-seconds", "2", "--no-collect",
                            "--no-icon-fetch"], cwd=str(HERE), env=env, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout[-800:] + r.stderr[-800:])
        self.assertIn("설정 파일을 읽지 못함", r.stdout)
        self.assertIn("설정 API 없이 계속", r.stdout)
        self.assertIn("대시보드: http://127.0.0.1:", r.stdout)               # 대시보드는 올라온다
        shutil_rm = (data / "ask" / "settings.json")
        self.assertTrue(shutil_rm.is_dir())
        shutil_rm.rmdir()
        for p in sorted(data.rglob("*"), reverse=True):
            p.rmdir() if p.is_dir() else p.unlink()
        data.rmdir()
        for p in sorted(game.rglob("*"), reverse=True):
            p.rmdir() if p.is_dir() else p.unlink()
        game.rmdir()


class SettingsApi(unittest.TestCase):
    def setUp(self):
        self.e = Env()

    def tearDown(self):
        self.e.close()

    def test_get_put_roundtrip_and_conflict(self):
        e = self.e
        r, out = e.get("/api/settings")
        self.assertEqual((r.status, json.loads(out)["rev"]), (200, 0))
        self.assertEqual(r.getheader("Cache-Control"), "no-store")
        doc = json.loads(out)
        doc["default_provider"] = "codex"
        r, out = e.write("PUT", "/api/settings", doc)
        self.assertEqual((r.status, json.loads(out)["rev"]), (200, 1))
        r, out = e.write("PUT", "/api/settings", doc)                  # 같은 rev 로 다시
        d = json.loads(out)
        self.assertEqual((r.status, d["error"], d["rev"]), (409, "rev_conflict", 1))
        self.assertEqual(json.loads(e.get("/api/settings")[1])["default_provider"], "codex")
        self.assertEqual(json.loads((e.tmp / "settings.json").read_text(encoding="utf-8"))["rev"], 1)

    def test_invalid_is_422_and_does_not_echo_values(self):
        r, out = self.e.write("PUT", "/api/settings", {"rev": 0, "default_provider": SENTINEL})
        d = json.loads(out)
        self.assertEqual((r.status, d["error"], d["field"], d["reason"]), (422, "invalid", "default_provider", "unknown_provider"))
        self.assertNotIn(SENTINEL, out.decode("utf-8"))
        r, out = self.e.write("PUT", "/api/settings", {"rev": 0, SENTINEL: 1})
        self.assertEqual(r.status, 422)
        self.assertNotIn(SENTINEL, out.decode("utf-8"))
        r, out = self.e.write("PUT", "/api/settings", {"rev": 0, "tiers": {SENTINEL: {}}})
        self.assertEqual(r.status, 422)
        self.assertNotIn(SENTINEL, out.decode("utf-8"))
        self.assertEqual(self.e.settings_rev, 0)

    def test_save_failure_is_500_without_path_and_keeps_state(self):
        e = self.e
        e.srv.settings = SettingsStore(e.tmp / "settings.json", replace=lambda a, b: (_ for _ in ()).throw(OSError("full")))
        r, out = e.write("PUT", "/api/settings", {"rev": 0, "default_provider": "codex"})
        d = json.loads(out)
        self.assertEqual((r.status, d["error"]), (500, "settings_save_failed"))
        self.assertNotIn(str(e.tmp), out.decode("utf-8"))
        self.assertEqual(e.settings_rev, 0)
        self.assertEqual([x["result"] for x in e.audit_rows()], ["settings_save_failed"])
        self.assertEqual(list(e.tmp.glob("settings.json*")), [])

    def test_keep_alive_connection_survives_a_good_write_and_closes_after_a_rejected_one(self):
        e = self.e
        c = http.client.HTTPConnection("127.0.0.1", e.port, timeout=5)
        body = json.dumps({"rev": 0}).encode()
        hdr = dict(e.good_headers())
        hdr["Content-Length"] = str(len(body))
        c.request("PUT", "/api/settings", body=body, headers=hdr)
        r = c.getresponse()
        r.read()
        self.assertEqual(r.status, 200)
        hdr["X-Wowf-Token"] = "bad"
        c.request("PUT", "/api/settings", body=body, headers=hdr)
        r = c.getresponse()
        r.read()
        self.assertEqual((r.status, r.getheader("Connection")), (403, "close"))
        c.close()


class Frontend(unittest.TestCase):
    """app.js 의 쓰기 요청은 모두 writeFetch 를 거쳐 X-Wowf-Token 을 싣는다."""

    @classmethod
    def setUpClass(cls):
        cls.js = (HERE / "dashboard" / "app.js").read_text(encoding="utf-8")

    def test_every_write_goes_through_write_fetch(self):
        js = self.js
        self.assertEqual(js.count("'X-Wowf-Token'"), 1)
        self.assertIn("writeFetch('/api/persona', init)", js)
        self.assertNotIn("fetch('/api/persona'", js.replace("writeFetch('/api/persona'", ""))
        self.assertIn("'/api/csrf'", js)
        for m in re.finditer(r"method\s*[:,]", js):                 # 메서드를 지정하는 fetch 는 psSend 의 init 하나뿐
            self.assertIn("psSend", js[max(0, m.start() - 400):m.start() + 100])

    def test_token_is_not_persisted(self):
        for line in self.js.splitlines():
            if "csrfToken" in line:
                for word in ("localStorage", "sessionStorage", "document.cookie", "indexedDB"):
                    self.assertNotIn(word, line)

    def test_dev_mock_follows_the_same_flow(self):
        mock = (HERE / "dashboard" / "dev_mock.py").read_text(encoding="utf-8")
        self.assertIn('"/api/csrf"', mock)
        self.assertIn("X-Wowf-Token", mock)


class WriteFetchRetry(unittest.TestCase):
    """app.js 의 writeFetch 를 node 로 돌린다(node 가 없으면 건너뜀): 토큰 거부(403 bad_token) 뒤에는 토큰을 새로 받아 한 번만 다시 보낸다."""

    @classmethod
    def setUpClass(cls):
        import shutil
        cls.node = shutil.which("node")
        js = (HERE / "dashboard" / "app.js").read_text(encoding="utf-8")
        cls.src = js[js.index("// <write-fetch>"):js.index("// </write-fetch>")]

    def run_js(self, script: str):
        if not self.node:
            self.skipTest("node 없음")
        prelude = r"""
const log = { csrf: 0, writes: [] };
let current = 'T1';
let plan = [];
globalThis.fetch = async (url, init = {}) => {
  if (url === '/api/csrf') { log.csrf += 1; return new Response(JSON.stringify({ token: current }), { status: 200 }); }
  const tok = (init.headers || {})['X-Wowf-Token'];
  log.writes.push(tok);
  const step = plan.shift() || { status: 200, body: {} };
  return new Response(JSON.stringify(step.body === 'token' ? { error: 'bad_token' } : step.body || {}), { status: step.status });
};
"""
        out = subprocess.run([self.node, "-e", prelude + self.src + script], capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)

    def test_source_has_the_bad_token_branch(self):
        self.assertIn("d.error !== 'bad_token'", self.src)
        self.assertIn("i < 2", self.src)

    def test_stale_token_is_refreshed_once_and_resent(self):
        r = self.run_js("""
(async () => {
  await writeFetch('/w', {});                                   // T1 을 받아 둔다
  current = 'T2'; plan = [{ status: 403, body: 'token' }, { status: 200 }];
  const res = await writeFetch('/w', {});
  console.log(JSON.stringify({ status: res.status, csrf: log.csrf, writes: log.writes }));
})();""")
        self.assertEqual(r, {"status": 200, "csrf": 2, "writes": ["T1", "T1", "T2"]})

    def test_second_bad_token_is_not_retried_again(self):
        r = self.run_js("""
(async () => {
  plan = [{ status: 403, body: 'token' }, { status: 403, body: 'token' }, { status: 200 }];
  const res = await writeFetch('/w', {});
  console.log(JSON.stringify({ status: res.status, csrf: log.csrf, writes: log.writes }));
})();""")
        self.assertEqual(r, {"status": 403, "csrf": 2, "writes": ["T1", "T1"]})

    def test_other_403_is_not_retried(self):
        r = self.run_js("""
(async () => {
  plan = [{ status: 403, body: { error: 'forbidden_origin' } }, { status: 200 }];
  const res = await writeFetch('/w', {});
  console.log(JSON.stringify({ status: res.status, csrf: log.csrf, writes: log.writes }));
})();""")
        self.assertEqual(r, {"status": 403, "csrf": 1, "writes": ["T1"]})

    def test_non_json_403_is_not_retried(self):
        r = self.run_js("""
(async () => {
  plan = [{ status: 403, body: null }, { status: 200 }];
  const res = await writeFetch('/w', {});
  console.log(JSON.stringify({ status: res.status, csrf: log.csrf, writes: log.writes }));
})();""")
        self.assertEqual((r["status"], r["csrf"], len(r["writes"])), (403, 1, 1))

    def test_success_sends_once(self):
        r = self.run_js("""
(async () => {
  const res = await writeFetch('/w', { headers: { 'Content-Type': 'application/json' } });
  console.log(JSON.stringify({ status: res.status, csrf: log.csrf, writes: log.writes }));
})();""")
        self.assertEqual(r, {"status": 200, "csrf": 1, "writes": ["T1"]})


if __name__ == "__main__":
    unittest.main()
