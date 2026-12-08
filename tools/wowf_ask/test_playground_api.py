"""playground HTTP·SSE·트레이스(docs/36f 5.1·6.4, 묶음 G2) 시험. 실제 ThreadingHTTPServer 를 임시 포트로 띄우고 가짜 실행기로 질의를 흘린다.
실제 벤더 CLI 실행·로그인·유료 호출 없음(시험 안전장치 test_support_guard 를 켠다).

- ApiSecurityCases: testdata/security_cases.json 의 표(P5a 소유, 고치지 않는다)를 `/api/playground/ask`·`/cancel` 에 적용한다(W1~W7).
- PlaygroundApiTest: 질의 접수·읽기 경로·SSE 이벤트 순서·취소·세션 격리·감사·속도 제한·마스킹·경로 스냅샷의 tap.
- TraceStoreTest, MaskTest, TapTest, PromptSummaryTest: 저장소·마스킹·tap 의 단위 동작.

python -X utf8 -m unittest test_playground_api   (tools/wowf_ask 폴더에서)"""
import collections
import http.client
import inspect
import json
import shutil
import sys
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import test_support_guard as testguard  # noqa: E402

testguard.install()

import wask.dashboard_server as ds  # noqa: E402
import wask.playground as pg  # noqa: E402
import wask.playground_api as papi  # noqa: E402
import wask.playground_trace as ptr  # noqa: E402
import wask.service as sv  # noqa: E402
import wask.write_guard as wg  # noqa: E402
from wask.audit_log import FIELDS, AuditLog  # noqa: E402
from wask.connect.runtime import Resolved  # noqa: E402
from test_playground import Capture, CountingCache, CountingStore, ack_route, make_runtime, tmpdir  # noqa: E402
from wask.connect.api import ConnectApi  # noqa: E402
from wask.connect.status import RouteStatus  # noqa: E402
from test_write_security import CASES, StubSvc, no_cors, request  # noqa: E402

WAIT = 10.0
SENTINEL = "비밀문장SENTINEL"
FAKE_TYPES = [k for k, _ in sv.FAKE_STEPS]


def tearDownModule():
    assert not testguard.VIOLATIONS, f"벤더 CLI 실행 시도: {testguard.VIOLATIONS}"


class Sse:
    """`GET /api/stream` 구독자: 이벤트를 (이름, 데이터) 로 모은다."""

    def __init__(self, port):
        self.events: list = []
        self.cond = threading.Condition()
        self.conn = http.client.HTTPConnection("127.0.0.1", port, timeout=WAIT)
        self.conn.putrequest("GET", "/api/stream", skip_host=True, skip_accept_encoding=True)
        self.conn.putheader("Host", f"127.0.0.1:{port}")
        self.conn.endheaders()
        self.resp = self.conn.getresponse()
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        name = None
        try:
            while True:
                line = self.resp.fp.readline()
                if not line:
                    return
                line = line.decode("utf-8").rstrip("\r\n")
                if line.startswith("event: "):
                    name = line[7:]
                elif line.startswith("data: ") and name:
                    with self.cond:
                        self.events.append((name, json.loads(line[6:])))
                        self.cond.notify_all()
                    name = None
        except (OSError, ValueError, AttributeError):    # 닫힌 연결
            return

    def wait(self, pred, timeout=WAIT):
        end = time.monotonic() + timeout
        with self.cond:
            while True:
                if any(pred(e) for e in self.events):
                    return True
                left = end - time.monotonic()
                if left <= 0:
                    return False
                self.cond.wait(left)

    def snapshot(self):
        with self.cond:
            return list(self.events)

    def close(self):
        for c in (self.resp, self.conn):
            try:
                c.close()
            except OSError:
                pass


class Env:
    def __init__(self, *, ask=None, router=None, **svc_kw):
        self.tmp = tmpdir()
        store = CountingStore(self.tmp / "slots", variant="dev")
        store.init()
        self.store = store
        self.cache = CountingCache(None)
        self.ask = ask or Capture(0.0)
        kw = dict(svc_kw)
        if router is not None:
            kw["router"] = router
        self.svc = sv.AskService(self.tmp / "no-game", store, self.cache, sv.CostLog(None), ask_fn=self.ask,
                                 log=lambda m: None, route_id="fake", model="haiku", **kw)
        self.entrance = pg.install(self.svc)
        self.svc.start()
        self.audit_path = self.tmp / "audit.jsonl"
        self.srv = ds.start(self.svc, 0, tick=0.02, rate_global=(10000, 60.0), audit=AuditLog(self.audit_path))
        self.port = self.srv.port
        self.sses: list = []

    def wait_idle(self):
        end = time.monotonic() + WAIT
        while self.entrance.pending() and time.monotonic() < end:
            time.sleep(0.01)

    def reset(self):
        """사례마다 쓰기 상태를 처음으로(서버·토큰은 그대로): 대기 질의가 끝나길 기다리고, 속도 제한·감사 로그를 비운다."""
        self.wait_idle()
        self.srv.audit = AuditLog(self.audit_path.with_name(f"audit{time.monotonic_ns()}.jsonl"))
        self.srv.guard.limiter = wg.RateLimiter(time.monotonic)

    def fresh_limiter(self):
        self.srv.guard.limiter = wg.RateLimiter(time.monotonic)

    def headers(self, **over):
        h = {"Host": f"127.0.0.1:{self.port}", "Origin": f"http://127.0.0.1:{self.port}", "Sec-Fetch-Site": "same-origin",
             "X-Wowf-Token": self.srv.guard.token, "Content-Type": "application/json"}
        h.update(over)
        return h

    def post(self, path, body, raw=False, **over):
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        h = self.headers(**over)
        h["Content-Length"] = str(len(data))
        r, out = request(self.port, "POST", path, [(k, v) for k, v in h.items() if v is not None], data)
        return (r, out) if raw else (r.status, json.loads(out or b"{}"))

    def ask_post(self, text="오그리마 경매장 어디야?", raw=False, **kw):
        return self.post("/api/playground/ask", {"intent": "ask", "text": text, **kw}, raw=raw)

    def cancel_post(self, qid):
        return self.post("/api/playground/cancel", {"qid": qid})

    def get(self, path, raw=False):
        r, out = request(self.port, "GET", path, [("Host", f"127.0.0.1:{self.port}")])
        return (r, out) if raw else (r.status, json.loads(out or b"{}"))

    def audit_rows(self):
        return self.srv.audit.tail(200)

    def sse(self):
        s = Sse(self.port)
        self.sses.append(s)
        assert s.wait(lambda e: e[0] == "state"), "SSE 구독이 시작되지 않음"
        return s

    def wait_done(self, qid):
        rec = self.entrance.wait(qid, WAIT)
        assert rec is not None, "시간 안에 끝나지 않음"
        return rec

    def close(self):
        for s in self.sses:
            s.close()
        if getattr(self.ask, "gate", None) is not None:
            self.ask.gate.set()
        ds.stop(self.srv)
        self.svc.stop()
        shutil.rmtree(self.tmp, True)


# 쓰기 경로 둘: (경로, 정상 본문, 본문 상한, 성공 상태). 키가 감사 action 이다
TARGETS = {
    "playground_ask": ("/api/playground/ask", {"intent": "ask", "text": "경매장 어디야?"}, papi.ASK_BODY, 202),
    "playground_cancel": ("/api/playground/cancel", {"qid": "PL0AAA-001"}, papi.CANCEL_BODY, 200),
}


def applies(case) -> bool:
    """표의 사례가 POST JSON 쓰기 경로에 해당하는가(provider 시험과 같은 규칙)."""
    if case.get("method") == "POST" and case["id"].startswith("W1-"):
        return False
    t = case["targets"]
    return t == "all" or "persona_put" in t


class ApiSecurityCases(unittest.TestCase):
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
        e = self.e
        for case in CASES["cases"]:
            if not applies(case):
                continue
            for name in TARGETS:
                with self.subTest(case=case["id"], target=name):
                    e.reset()
                    calls0, recs0 = len(e.ask.calls), len(e.svc._recs)
                    method, path, items, data = self.build(case, name)
                    r, out = request(e.port, method, path, items, data)
                    ran += 1
                    exp = dict(case["expect"])
                    want = exp["status"] if isinstance(exp["status"], list) else [exp["status"]]
                    want = [TARGETS[name][3] if s == 200 else s for s in want]
                    self.assertIn(r.status, want, out[:200])
                    no_cors(self, r)
                    if "error" in exp:
                        self.assertEqual(json.loads(out)["error"], exp["error"])
                    allow = "POST" if case.get("allow_from_route") else exp.get("allow")
                    if allow is not None:
                        self.assertEqual(r.getheader("Allow"), allow)
                    if case.get("noeffect") or r.status >= 400:
                        e.wait_idle()
                        self.assertEqual(len(e.ask.calls), calls0, "쓰기가 실행기에 닿았다")
                        self.assertEqual(len(e.svc._recs), recs0, "질의 기록이 생겼다")
                        self.assertEqual(e.entrance.pending(), 0)
                    if "audit" in exp:
                        self.assertEqual([(x["action"], x["result"]) for x in e.audit_rows()], [(name, exp["audit"])])
                    for row in e.audit_rows():
                        self.assertLessEqual(set(row), set(FIELDS))
        self.assertGreaterEqual(ran, 2 * 50)

    def test_methods_other_than_post_are_405_with_allow(self):
        e = self.e
        for name, (path, body, _, _) in TARGETS.items():
            for method in ("PUT", "DELETE", "PATCH"):
                with self.subTest(target=name, method=method):
                    e.reset()
                    h = e.headers()
                    data = json.dumps(body).encode()
                    h["Content-Length"] = str(len(data))
                    r, _ = request(e.port, method, path, list(h.items()), data)
                    self.assertEqual(r.status, 405)
                    self.assertEqual(r.getheader("Allow"), "POST", "GET 은 쓰기 경로에서 404 이므로 Allow 에 없다")
            r, _ = e.get(path, raw=True)
            self.assertEqual(r.status, 404, "GET 은 쓰기 경로가 아니다: 읽기 분기에서 404")
        for path in ("/api/playground/capabilities", "/api/playground/sessions", "/api/playground/trace/PL0AAA-001"):
            with self.subTest(read_path=path):
                r, _ = request(e.port, "PUT", path, [("Host", f"127.0.0.1:{e.port}")], b"")
                self.assertEqual((r.status, r.getheader("Allow")), (405, "GET"), "읽기 경로는 GET 만 허용한다")
        self.assertEqual(e.audit_rows(), [])

    def test_rejections_happen_before_the_handler(self):
        """W1~W7 중 하나라도 걸리면 입구(`submit`)가 불리지 않는다: 잘못된 본문이어도 거부 코드가 입구의 코드(400 bad_query)보다 먼저다."""
        e = self.e
        e.reset()
        calls = []
        orig = e.entrance.submit
        e.entrance.submit = lambda body: calls.append(body) or orig(body)
        try:
            for over, status in (({"Origin": "http://evil.example"}, 403), ({"X-Wowf-Token": "x"}, 403),
                                 ({"Sec-Fetch-Site": "cross-site"}, 403), ({"Content-Type": "text/plain"}, 415),
                                 ({"Host": "evil.example"}, 421)):
                with self.subTest(over=over):
                    self.assertEqual(e.post("/api/playground/ask", {"intent": "nope"}, **over)[0], status)
            self.assertEqual(calls, [])
            self.assertEqual(e.post("/api/playground/ask", {"intent": "nope"})[0], 400)   # 판정을 모두 지나면 입구가 불린다
            self.assertEqual(len(calls), 1)
        finally:
            e.entrance.submit = orig


class PlaygroundApiTest(unittest.TestCase):
    def setUp(self):
        self.e = Env()
        self.addCleanup(self.e.close)

    # ---------- 읽기 ----------
    def test_capabilities_and_sessions(self):
        e = self.e
        code, caps = e.get("/api/playground/capabilities")
        self.assertEqual(code, 200)
        self.assertEqual(caps, json.loads(json.dumps(pg.capabilities(e.svc))))
        self.assertTrue(caps["executor"]["fake"])
        self.assertEqual(e.get("/api/playground/sessions"), (200, []))
        code, r = e.ask_post()
        self.assertEqual(code, 202)
        e.wait_done(r["qid"])
        code, rows = e.get("/api/playground/sessions")
        self.assertEqual((code, [x["session"] for x in rows], rows[0]["last_qid"]), (200, [r["session"]], r["qid"]))
        self.assertNotIn("오그리마", json.dumps(rows, ensure_ascii=False), "세션 목록에 질문 원문이 없다")
        for path in ("/api/playground/capabilities?x=1", "/api/playground/sessions?x=1", "/api/playground/nothing",
                     "/api/playground/trace", "/api/playground/"):
            with self.subTest(path=path):
                self.assertEqual(e.get(path)[0], 404)

    def test_extension_absent_means_404_everywhere(self):
        """입구가 없는 서비스(대시보드만 쓰는 시험 서비스)는 읽기·쓰기 모두 404."""
        srv = ds.start(StubSvc(), 0, tick=0.02, audit=None)
        self.addCleanup(ds.stop, srv)
        h = [("Host", f"127.0.0.1:{srv.port}")]
        self.assertEqual(request(srv.port, "GET", "/api/playground/capabilities", h)[0].status, 404)
        data = b"{}"
        wh = [("Host", f"127.0.0.1:{srv.port}"), ("Origin", f"http://127.0.0.1:{srv.port}"), ("Sec-Fetch-Site", "same-origin"),
              ("X-Wowf-Token", srv.guard.token), ("Content-Type", "application/json"), ("Content-Length", str(len(data)))]
        self.assertEqual(request(srv.port, "POST", "/api/playground/ask", wh, data)[0].status, 404)

    # ---------- 접수와 SSE ----------
    def test_ask_response_shape_and_record(self):
        e = self.e
        code, r = e.ask_post(options={"followup": False})
        self.assertEqual(code, 202)
        self.assertEqual(set(r), {"qid", "session", "status", "queue", "ctx_label", "tools", "profile"})
        self.assertTrue(pg.QID_RE.match(r["qid"]) and pg.SESSION_RE.match(r["session"]))
        self.assertIsNone(r["ctx_label"])
        self.assertEqual({t["name"] for t in r["tools"]}, set(pg.TOOL_LABELS))
        rec = e.wait_done(r["qid"])
        self.assertEqual(rec["status"], "done")
        code, d = e.get(f"/api/query/{r['qid']}")
        self.assertEqual((code, d["status"]), (200, "done"))

    def test_sse_event_order(self):
        """pg_trace 는 실행기가 낸 순서·seq 순이고, 같은 호출의 stage·answer 이벤트보다 앞선다."""
        e = self.e
        sse = e.sse()
        code, r = e.ask_post()
        self.assertEqual(code, 202)
        qid = r["qid"]
        self.assertTrue(sse.wait(lambda ev: ev[0] == "answer" and ev[1].get("qid") == qid))
        evs = sse.snapshot()
        trace = [(i, d) for i, (n, d) in enumerate(evs) if n == "pg_trace" and d["qid"] == qid]
        self.assertEqual([d["type"] for _, d in trace], FAKE_TYPES)
        self.assertEqual([d["seq"] for _, d in trace], list(range(1, len(FAKE_TYPES) + 1)))
        self.assertEqual([d.get("name") for _, d in trace if d["type"] == "tool_use"],
                         [n for k, n in sv.FAKE_STEPS if k == "tool_use"])
        for _, d in trace:
            self.assertTrue(set(d) <= {"qid", "seq", "t", "type", "tier", "name", "ok", "bytes", "ms", "pf_ms", "prefetch",
                                       "subtype", "cost_usd", "turns", "model", "tools", "text"}, d)
            self.assertNotIn("input", d)
            self.assertNotIn("body", d)
        i_first_use = next(i for i, d in trace if d["type"] == "tool_use")
        i_stage = next(i for i, (n, d) in enumerate(evs) if n == "stage" and d["qid"] == qid and d["stage"] == "research")
        i_answer = next(i for i, (n, d) in enumerate(evs) if n == "answer" and d.get("qid") == qid)
        self.assertLess(i_first_use, i_stage, "tap 이 원래 on_event 보다 먼저 낸다")
        self.assertLess(trace[-1][0], i_answer)
        self.assertEqual(trace[-1][1]["type"], "result")

    def test_trace_endpoint_summary_and_raw(self):
        e = self.e
        code, r = e.ask_post()
        qid = r["qid"]
        e.wait_done(qid)
        code, t = e.get(f"/api/playground/trace/{qid}")
        self.assertEqual(code, 200)
        self.assertEqual(set(t), {"qid", "prompt", "events", "truncated", "dropped"})
        self.assertEqual([x["type"] for x in t["events"]], FAKE_TYPES)
        self.assertFalse(t["truncated"])
        self.assertTrue(all("input" not in x and "body" not in x and "qid" not in x for x in t["events"]))
        p = t["prompt"]
        self.assertEqual(p["system_sha12"], "62daab772287")
        self.assertIn("[캐릭터]", p["head"])
        self.assertGreater(p["len"], 0)
        self.assertEqual(len(p["sha12"]), 12)
        self.assertIn("web", p["tools"])
        self.assertNotIn("wowgame", p["tools"])
        code, raw = e.get(f"/api/playground/trace/{qid}?raw=1")
        self.assertEqual(code, 200)
        uses = [x for x in raw["events"] if x["type"] == "tool_use"]
        self.assertTrue(uses and all(x["input"] == "(가짜)" for x in uses))
        self.assertEqual(e.get(f"/api/playground/trace/{qid}?raw=0")[1], t)
        # 이벤트가 쌓이는 중에도(질의 직후) 항목이 있다: 빈 목록
        self.assertEqual(e.get("/api/playground/trace/" + qid)[0], 200)

    def test_trace_lookup_rules(self):
        e = self.e
        code, r = e.ask_post()
        qid = r["qid"]
        e.wait_done(qid)
        # 저장소에 있어도 입구가 낸 질의 ID 모양이 아니면 읽지 못한다
        e.entrance.tracer.begin("K7QWXY-001", None)
        e.entrance.tracer.add("K7QWXY-001", {"type": "text", "text": "x"})
        for qq in ("K7QWXY-001", "PL0AAA-999", "PL0AAA-12", "pl0aaa-001", "PL0AAA-001%0a", "..%2f..%2fetc", "PL0LLL-001"):
            with self.subTest(qid=qq):
                self.assertEqual(e.get("/api/playground/trace/" + qq)[0], 404)
        for q in ("?raw=2", "?raw=", "?x=1", "?raw=1&raw=0", "?raw=1&x=1"):
            with self.subTest(query=q):
                code, out = e.get(f"/api/playground/trace/{qid}{q}")
                self.assertEqual((code, out["error"], out["field"]), (400, "bad_query", "raw"))

    # ---------- 오류 응답·감사 ----------
    def test_error_bodies_never_echo_the_question_and_audit_has_codes_only(self):
        e = self.e
        cases = [({"intent": "ask", "text": SENTINEL, "session": "XXXXXX"}, 400, "bad_query"),
                 ({"intent": "ask", "text": SENTINEL, "ctx": {"level": 500}}, 400, "bad_query"),
                 ({"intent": "ask", "text": SENTINEL, "options": {"route": 5}}, 400, "bad_query"),
                 ({"intent": "ask", "text": SENTINEL, "options": {"route": "no.such"}}, 400, "invalid"),
                 ({"intent": "ask", "text": SENTINEL, "options": {"route": "claude.cli"}}, 409, "route_unsupported"),
                 ({"intent": "ask", "text": SENTINEL, "extra": 1}, 400, "bad_query"),
                 ({"intent": "ask", "text": SENTINEL * 40}, 400, "bad_query")]
        for body, status, err in cases:
            with self.subTest(body=list(body)):
                e.fresh_limiter()
                code, out = e.post("/api/playground/ask", body)
                self.assertEqual((code, out["error"]), (status, err))
                self.assertEqual(set(out) - {"field"}, {"error", "message"})
                self.assertNotIn(SENTINEL, json.dumps(out, ensure_ascii=False))
        e.fresh_limiter()
        code, out = e.post("/api/playground/ask", [1])
        self.assertEqual((code, out["error"], out["field"]), (400, "bad_query", "body"))
        e.fresh_limiter()
        e.svc.paused = True
        code, out = e.ask_post(SENTINEL)
        self.assertEqual((code, out["error"]), (409, "paused"))
        e.svc.paused = False
        code, r = e.ask_post(SENTINEL)
        self.assertEqual(code, 202)
        e.wait_done(r["qid"])
        text = e.srv.audit.path.read_text(encoding="utf-8")
        self.assertNotIn(SENTINEL, text)
        self.assertNotIn(r["qid"], text)
        self.assertNotIn(r["session"], text)
        rows = e.audit_rows()
        self.assertTrue(rows and all(set(x) <= set(FIELDS) and x["action"] == "playground_ask" for x in rows))
        self.assertEqual([x["result"] for x in rows][-2:], ["paused", "ok"])
        self.assertIn("bad_query", {x["result"] for x in rows})

    def test_busy_and_queue_full_and_internal(self):
        e = self.e
        e.ask.gate = threading.Event()
        code, a = e.ask_post("첫 질문")
        self.assertTrue(e.ask.started.wait(WAIT))
        code, out = e.ask_post("같은 세션", session=a["session"])
        self.assertEqual((code, out["error"]), (409, "busy"))
        sessions = [a["session"]]
        for i in range(pg.PENDING_TOTAL - 1):
            code, r = e.ask_post(f"다른 세션 {i}")
            self.assertEqual(code, 202)
            sessions.append(r["session"])
        e.fresh_limiter()
        code, out = e.ask_post("넘침")
        self.assertEqual((code, out["error"]), (409, "queue_full"))
        orig = e.entrance.submit
        e.entrance.submit = lambda body: (_ for _ in ()).throw(RuntimeError("boom " + SENTINEL))
        try:
            code, out = e.ask_post("내부 오류")
        finally:
            e.entrance.submit = orig
        self.assertEqual((code, out["error"]), (500, "internal"))
        self.assertNotIn(SENTINEL, json.dumps(out, ensure_ascii=False))
        e.ask.gate.set()
        results = [x["result"] for x in e.audit_rows()]
        self.assertIn("busy", results)
        self.assertIn("queue_full", results)
        self.assertEqual(results[-2:], ["queue_full", "internal"])

    def test_rate_limit_on_ask_key_only(self):
        e = self.e
        e.reset()
        e.ask.gate = threading.Event()
        statuses = [e.ask_post(f"질문 {i}")[0] for i in range(papi.ASK_RATE[0])]
        self.assertTrue(set(statuses) <= {202, 409}, statuses)
        r, out = e.ask_post("일곱째", raw=True)
        self.assertEqual(r.status, 429)
        self.assertEqual(json.loads(out)["error"], "rate_limited")
        self.assertTrue(int(r.getheader("Retry-After")) >= 1)
        self.assertEqual(e.audit_rows()[-1]["result"], "rate_limited")
        self.assertEqual(e.cancel_post("PL0AAA-001")[0], 200, "취소는 ask 키 한도를 받지 않는다")

    # ---------- 취소 ----------
    def test_cancel_over_http(self):
        e = self.e
        e.ask.gate = threading.Event()
        code, a = e.ask_post("첫 질문", options={"cache_write": True})
        self.assertTrue(e.ask.started.wait(WAIT))
        code, b = e.ask_post("둘째 질문", options={"cache_write": True})
        self.assertEqual((code, e.cancel_post(b["qid"])), (202, (200, {"qid": b["qid"], "result": "skipped"})))
        code, c = e.ask_post("같은 세션 다시", session=b["session"])
        self.assertEqual(code, 202, "시작 전 취소는 세션을 바로 푼다")
        self.assertEqual(e.cancel_post(a["qid"]), (200, {"qid": a["qid"], "result": "suppressed"}))
        e.ask.gate.set()
        rec_b = e.wait_done(b["qid"])
        self.assertEqual((rec_b["status"], rec_b["err"]), ("error", "giveup"))
        e.wait_done(a["qid"])
        e.wait_done(c["qid"])
        self.assertEqual(e.cancel_post(a["qid"])[1]["result"], "finished")
        self.assertEqual(e.cancel_post("K7QWXY-001")[0], 400, "입구가 낸 질의 ID 모양이 아니면 거부")
        self.assertEqual(e.cancel_post("PL0AAA-001"), (200, {"qid": "PL0AAA-001", "result": "unknown"}))
        for body in ({}, {"qid": "PL0AAA-001", "x": 1}, {"qid": 1}, {"qid": None}, [], "PL0AAA-001"):
            with self.subTest(body=body):
                code, out = e.post("/api/playground/cancel", body)
                self.assertEqual((code, out["error"]), (400, "bad_query"))
        self.assertNotIn("둘째 질문", [c_["q"].get("text") for c_ in e.ask.calls])
        self.assertEqual(e.cache.puts, 0, "쓰기를 켠 질의도 취소하면 캐시에 쓰지 않는다(a 억제, b 건너뜀, c 는 쓰기 꺼짐)")
        self.assertEqual([x["action"] for x in e.audit_rows()].count("playground_cancel"), 11)

    # ---------- 세션 격리 ----------
    def test_session_isolation(self):
        e = self.e
        code, a1 = e.ask_post("A 첫 질문")
        e.wait_done(a1["qid"])
        code, b1 = e.ask_post("B 첫 질문")
        e.wait_done(b1["qid"])
        self.assertNotEqual(a1["session"], b1["session"])
        code, a2 = e.ask_post("A 둘째 질문", session=a1["session"])
        e.wait_done(a2["qid"])
        code, b2 = e.ask_post("B 둘째 질문", session=b1["session"])
        e.wait_done(b2["qid"])
        by_text = {c["q"].get("text"): c["q"] for c in e.ask.calls}
        self.assertNotIn("history", by_text["A 첫 질문"])
        self.assertNotIn("history", by_text["B 첫 질문"])
        self.assertEqual([t["q"] for t in by_text["A 둘째 질문"]["history"]], ["A 첫 질문"])
        self.assertEqual([t["q"] for t in by_text["B 둘째 질문"]["history"]], ["B 첫 질문"])
        for r in (a1, a2, b1, b2):
            code, t = e.get(f"/api/playground/trace/{r['qid']}?raw=1")
            self.assertEqual(code, 200)
            self.assertEqual([x["seq"] for x in t["events"]], list(range(1, len(FAKE_TYPES) + 1)), "질의마다 seq 가 1부터")
        ta = e.get(f"/api/playground/trace/{a2['qid']}")[1]["prompt"]["head"]
        self.assertNotIn("B 첫 질문", ta)
        self.assertIn("A 첫 질문", ta, "같은 세션의 이력은 프롬프트에 들어간다")
        rows = {x["session"]: x for x in e.get("/api/playground/sessions")[1]}
        self.assertEqual((rows[a1["session"]]["last_qid"], rows[b1["session"]]["last_qid"]), (a2["qid"], b2["qid"]))

    # ---------- 마스킹 ----------
    def test_secrets_paths_and_user_names_never_leave(self):
        e = self.e
        e.entrance.tracer.set_user_names(["zzuser"])
        inner = sv.make_fake_ask(0)
        secrets_ = ["sk-ant-api03-AAAAAAAAAAAAAAAAAAAAAAAA", "abcdef0123456789abcdefXYZ", "hunter2hunter2", "SECRETVALUE123",
                    "someone", "fileserver", "work/private", "AAAAAAAAAAAAAAAAAAAAAAAA", "abcdef0123456789"]

        def leaky(query, on_event=None, tier="deep", **_kw):
            on_event({"type": "tool_use", "id": "t1", "name": "wowdb.search",
                      "input": 'q=Bearer abcdef0123456789abcdefXYZ token=hunter2hunter2 user zzuser'})
            on_event({"type": "tool_result", "id": "t1", "ok": True, "bytes": 9, "name": "wowdb.search",
                      "body": r"file C:\Users\someone\Documents\a.txt and \\fileserver\share\x and /home/someone/y "
                              r"and D:/work/private/z.log; key sk-ant-api03-AAAAAAAAAAAAAAAAAAAAAAAA owner zzuser"})
            on_event({"type": "text", "text": 'api_key="SECRETVALUE123" 끝', "secret_field": "zzuser"})
            return inner(query, on_event=None, tier=tier)

        e.svc._snapshot_route = lambda: Resolved(None, None, e.svc.cache_route, leaky, None)
        sse = e.sse()
        code, r = e.ask_post()
        qid = r["qid"]
        e.wait_done(qid)
        self.assertTrue(sse.wait(lambda ev: ev[0] == "answer" and ev[1].get("qid") == qid))
        blobs = [json.dumps(sse.snapshot(), ensure_ascii=False)]
        for q in ("", "?raw=1"):
            code, out = e.get(f"/api/playground/trace/{qid}{q}", raw=True)
            blobs.append(out.decode("utf-8"))
        blobs.append(e.srv.audit.path.read_text(encoding="utf-8") if e.srv.audit.path.exists() else "")
        for blob in blobs:
            for s in secrets_:
                self.assertNotIn(s, blob)
        raw = json.loads(blobs[2])
        body = next(x["body"] for x in raw["events"] if x["type"] == "tool_result")
        self.assertIn("<경로>", body)
        self.assertIn("<사용자>", body)
        self.assertIn("***", body)
        self.assertTrue(all("secret_field" not in x for x in raw["events"]), "허용 목록 밖 필드는 저장하지 않는다")

    # ---------- 경로 스냅샷의 tap ----------
    def test_tap_follows_the_route_snapshot_not_svc_ask_fn(self):
        """연결 계층이 있으면 실행 함수는 `Resolved.ask_fn` 이다(svc.ask_fn 이 아니다): tap 은 Job.route 에 붙어야 닿는다."""
        used = []
        inner = sv.make_fake_ask(0)

        def routed(query, on_event=None, tier="deep", proc_holder=None, timeout=None, **_kw):
            used.append("routed")
            return inner(query, on_event=on_event, tier=tier, proc_holder=proc_holder, timeout=timeout)

        class Router:
            def snapshot(self):
                return Resolved(None, None, "fake|haiku", routed, None)

        e = Env(router=Router())
        self.addCleanup(e.close)
        code, r = e.ask_post()
        e.wait_done(r["qid"])
        self.assertEqual(used, ["routed"])
        self.assertEqual(e.ask.calls, [], "svc.ask_fn 은 불리지 않는다")
        code, t = e.get(f"/api/playground/trace/{r['qid']}")
        self.assertEqual([x["type"] for x in t["events"]], FAKE_TYPES)

    def _raw_post(self, path, body_bytes):
        e = self.e
        h = e.headers()
        h["Content-Length"] = str(len(body_bytes))
        return request(e.port, "POST", path, list(h.items()), body_bytes)

    def test_limits_are_the_documented_constants(self):
        """문서 6.4 의 수치(ask 본문 4KB, 취소 본문 256B, ask 키 6회/60초)를 상수 참조 없이 바이트·횟수로 고정한다."""
        e = self.e
        self.assertEqual((papi.ASK_BODY, papi.CANCEL_BODY, papi.ASK_RATE), (4096, 256, (6, 60.0)))
        base = json.dumps({"intent": "ask", "text": "경매장 어디야?"}, ensure_ascii=False).encode("utf-8")
        e.reset()
        e.ask.gate = threading.Event()
        r, _ = self._raw_post("/api/playground/ask", base + b" " * (4096 - len(base)))
        self.assertEqual(r.status, 202, "정확히 4096 바이트는 받는다")
        r, out = self._raw_post("/api/playground/ask", base + b" " * (4097 - len(base)))
        self.assertEqual((r.status, json.loads(out)["error"]), (413, "body_too_large"), "4097 바이트부터 413")
        cancel = json.dumps({"qid": "PL0AAA-001"}).encode("utf-8")
        r, _ = self._raw_post("/api/playground/cancel", cancel + b" " * (256 - len(cancel)))
        self.assertEqual(r.status, 200)
        r, _ = self._raw_post("/api/playground/cancel", cancel + b" " * (257 - len(cancel)))
        self.assertEqual(r.status, 413, "취소 본문은 257 바이트부터 413")
        e.reset()
        codes = [e.ask_post(f"질문 {i}")[0] for i in range(6)]
        self.assertTrue(set(codes) <= {202, 409}, codes)
        self.assertEqual(e.ask_post("일곱 번째")[0], 429, "60초에 7번째 ask 는 429")

    def test_answer_cache_signature_follows_the_route_snapshot(self):
        """연결 계층이 있으면 답 캐시 조회 서명의 앞부분은 접수 시점 스냅샷의 cache_route 다(svc.cache_route 가 아니다)."""
        seen = []
        real = sv.answer_sig

        def spy(cache_route, q):
            seen.append(cache_route)
            return real(cache_route, q)

        class Router:
            def snapshot(self):
                return Resolved(None, None, "routed|haiku", sv.make_fake_ask(0), None)

        e = Env(router=Router())
        self.addCleanup(e.close)
        self.assertEqual(e.svc.cache_route, "fake|haiku")
        with mock.patch.object(sv, "answer_sig", spy):
            code, r = e.ask_post(options={"cache_read": True})
            e.wait_done(r["qid"])
        self.assertEqual(code, 202)
        self.assertTrue(seen and set(seen) == {"routed|haiku"}, seen)

    def test_addon_queries_are_not_traced(self):
        e = self.e
        fields = {"qid": "K7QWXY-001", "slot": "1", "intent": "ask", "race": "Orc", "faction": "Horde", "class": "WARRIOR",
                  "level": "20", "locale": "koKR", "text": "애드온 질문"}
        self.assertTrue(e.svc.handle_line(sv.encode_frame("AdD0n123", 1, "Q", fields, variant="dev")))
        end = time.monotonic() + WAIT
        while e.svc._recs["K7QWXY-001"]["status"] not in ("done", "error") and time.monotonic() < end:
            time.sleep(0.02)
        code, r = e.ask_post()
        e.wait_done(r["qid"])
        self.assertEqual(list(e.entrance.tracer._entries), [r["qid"]])
        self.assertEqual(e.get("/api/playground/trace/K7QWXY-001")[0], 404)
        self.assertEqual(len(e.ask.calls), 2)


class PinnedRouteApiTest(unittest.TestCase):
    """질의 단위 경로 지정(묶음 G6)의 HTTP 계약: 요청 `options.route`·`options.model`, 오류 코드, 감사, capabilities 와 `/api/providers` 의 일치."""

    def setUp(self):
        self.tmp = tmpdir()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.rt = make_runtime(self.tmp, status={"claude.cli": "logged_in", "codex.cli": "logged_in"})
        self.e = Env(router=self.rt)
        self.e.srv.connect = ConnectApi(self.rt)
        self.addCleanup(self.e.close)

    def pin(self, route, model=None, text="오그리마 경매장 어디야?", **kw):
        return self.e.ask_post(text, options={"route": route, "model": model}, **kw)

    def test_accepts_route_and_model_and_runs_on_them(self):
        e = self.e
        code, r = self.pin("claude.cli", "sonnet")
        self.assertEqual(code, 202, r)
        self.assertEqual(set(r), {"qid", "session", "status", "queue", "ctx_label", "tools", "profile"})
        rec = e.wait_done(r["qid"])
        self.assertEqual(rec["status"], "done")
        self.assertEqual([(c.route_id, c.model) for c in self.rt.made if c.calls], [("claude.cli", "sonnet")])
        code, t = e.get(f"/api/playground/trace/{r['qid']}")
        self.assertEqual((t["prompt"]["route"], t["prompt"]["model"]), ("claude.cli", "sonnet"))

    def test_rejections_over_http(self):
        e = self.e
        cases = [(("claude.oauth", None), 409, "adapter_missing"),
                 (("codex.cli", None), 409, "notice_required"),
                 (("claude.cli", "nope"), 409, "invalid"),
                 (("no.such", None), 400, "invalid")]
        for (route, model), status, err in cases:
            with self.subTest(route=route, model=model):
                e.fresh_limiter()
                code, out = self.pin(route, model, text=SENTINEL)
                self.assertEqual((code, out["error"]), (status, err), out)
                self.assertEqual(set(out) - {"field", "route", "notice"}, {"error", "message"})
                self.assertNotIn(SENTINEL, json.dumps(out, ensure_ascii=False))
        ack_route(self.rt, "codex.cli")
        for state, err in (("logged_out", "auth_required"), ("not_installed", "cli_missing")):
            self.rt.status.set("codex.cli", RouteStatus(state))
            e.fresh_limiter()
            code, out = self.pin("codex.cli")
            self.assertEqual((code, out["error"], out["route"]), (409, err, "codex.cli"))
        e.fresh_limiter()
        e.svc.paused = False
        code, out = self.e.ask_post(options={"route": "claude.cli", "model": None, "cache_read": 1})
        self.assertEqual((code, out["error"], out["field"]), (400, "bad_query", "options.cache_read"))
        self.assertEqual(e.entrance.sessions(), [], "거부된 질의가 세션을 만들었다")
        self.assertEqual(e.ask.calls, [])
        self.assertFalse([c for c in self.rt.made if c.calls], "거부된 질의가 실행기를 불렀다")

    def test_audit_records_route_id_and_codes_only(self):
        e = self.e
        e.fresh_limiter()
        code, ok = self.pin("claude.cli", "sonnet", text=SENTINEL)
        e.wait_done(ok["qid"])
        e.fresh_limiter()
        self.pin("claude.oauth", None, text=SENTINEL)
        e.fresh_limiter()
        self.pin("claude.cli", "nope", text=SENTINEL)
        e.fresh_limiter()
        self.pin("no.such", None, text=SENTINEL)
        e.fresh_limiter()
        e.ask_post(SENTINEL, options={"route": {"x": SENTINEL}})
        text = e.srv.audit.path.read_text(encoding="utf-8")
        for secret in (SENTINEL, ok["qid"], ok["session"], "sonnet"):
            self.assertNotIn(secret, text)
        rows = e.audit_rows()
        self.assertTrue(all(set(x) <= set(FIELDS) for x in rows))
        got = [(x.get("provider"), x["result"]) for x in rows]
        self.assertEqual(got, [("claude.cli", "ok"), ("claude.oauth", "adapter_missing"), ("claude.cli", "invalid"),
                               (None, "invalid"), (None, "bad_query")])

    def test_unpinned_requests_keep_working_and_leave_provider_out_of_audit(self):
        e = self.e
        code, r = e.ask_post()
        self.assertEqual(code, 202)
        e.wait_done(r["qid"])
        self.assertEqual([(c.route_id, c.model) for c in self.rt.made if c.calls], [("claude.cli", "haiku")])
        self.assertNotIn("provider", e.audit_rows()[-1])

    def test_setup_required_over_http(self):
        e = self.e
        self.rt.select("claude.cli", None, self.rt.settings.snapshot()["rev"])
        self.rt.status.set("claude.cli", RouteStatus("logged_out"))
        for opts in ({}, {"route": "claude.cli", "model": None}):
            e.fresh_limiter()
            code, out = e.ask_post(options=opts)
            self.assertEqual((code, out["error"], out["reason"]), (409, "setup_required", "logged_out"), out)

    def test_fresh_install_without_selection_keeps_reason_over_http(self):
        """선택이 하나도 없는 새 설치: 화면이 모델 선택 안내를 낼 수 있게 409 본문에 `reason` 이 남는다."""
        sub = self.tmp / "fresh"
        sub.mkdir()
        rt = make_runtime(sub, select=None)
        e = Env(router=rt)
        self.addCleanup(e.close)
        code, out = e.ask_post()
        self.assertEqual(code, 409, out)
        self.assertEqual((out["error"], out["reason"]), ("setup_required", "no_selection"), out)
        self.assertEqual(e.entrance.sessions(), [])

    def test_capabilities_connect_equals_providers(self):
        e = self.e
        code, cap = e.get("/api/playground/capabilities")
        code2, prov = e.get("/api/providers")
        self.assertEqual((code, code2), (200, 200))
        c = cap["connect"]
        self.assertEqual((c["ready"], c["setup"]), (prov["ready"], prov["setup"]))
        ok_states = {"unknown", "logged_in", "expiring", "logging_in", "rate_limited"}
        by_id = {x["id"]: x for x in c["routes"]}
        self.assertEqual(list(by_id), [x["id"] for x in prov["routes"]])
        for card in prov["routes"]:
            want = card["status"]["state"] in ok_states and (card["notice"] is None or card["notice"]["acked"])
            self.assertEqual(by_id[card["id"]]["ready"], want, card["id"])
        self.assertEqual({k: by_id["claude.oauth"][k] for k in ("ready", "reason")}, {"ready": False, "reason": "adapter_missing"})
        # 상태가 바뀌면 두 응답이 같이 바뀐다
        self.rt.status.set("claude.cli", RouteStatus("logged_out"))
        _, cap = e.get("/api/playground/capabilities")
        _, prov = e.get("/api/providers")
        self.assertEqual((cap["connect"]["ready"], cap["connect"]["setup"]), (False, prov["setup"]))
        self.assertEqual(prov["setup"]["reason"], "logged_out")
        self.assertEqual({x["id"]: x["ready"] for x in cap["connect"]["routes"]}["claude.cli"], False)


class LocalDataApiTest(unittest.TestCase):
    """ctx 없는 질의와 `options.local_data` 의 HTTP 계약."""

    def setUp(self):
        local = types.SimpleNamespace(summary=lambda: {"present": True}, path=None, chain_names=lambda f: [])
        self.e = Env(local=local, local_mcp={"command": "x", "args": ["--db", "d.sqlite"]})
        self.addCleanup(self.e.close)

    def test_capabilities_local_data_shape_and_equals_entrance(self):
        code, caps = self.e.get("/api/playground/capabilities")
        self.assertEqual(code, 200)
        self.assertEqual(caps["local_data"], {"present": True, "reason": None, "toggle": True})
        self.assertEqual(caps["local_data"], pg.capabilities(self.e.svc)["local_data"])
        self.assertTrue({t["name"]: t for t in caps["tools"]}["wowlocal"]["active"])

    def test_capabilities_local_data_absent_pack(self):
        e = Env()
        self.addCleanup(e.close)
        code, caps = e.get("/api/playground/capabilities")
        self.assertEqual((caps["local_data"]["present"], caps["local_data"]["toggle"]), (False, True))
        self.assertIn("데이터 팩", caps["local_data"]["reason"])
        self.assertEqual(caps["local_data"]["reason"], {t["name"]: t for t in caps["tools"]}["wowlocal"]["reason"])

    def test_local_data_option_over_http(self):
        e = self.e
        code, r = e.ask_post(options={"local_data": False})
        self.assertEqual(code, 202, r)
        self.assertFalse({t["name"]: t for t in r["tools"]}["wowlocal"]["active"])
        e.wait_done(r["qid"])
        self.assertNotIn("local_mcp", e.ask.calls[-1]["kw"])
        e.fresh_limiter()
        code, r = e.ask_post()
        e.wait_done(r["qid"])
        cfg = e.ask.calls[-1]["kw"]["local_mcp"]
        self.assertEqual(cfg["args"], ["--db", "d.sqlite"])

    def test_local_data_option_must_be_boolean(self):
        code, out = self.e.ask_post(options={"local_data": "false"})
        self.assertEqual((code, out["error"], out["field"]), (400, "bad_query", "options.local_data"))

    def test_no_ctx_response_has_no_character_and_secrets_stay_out(self):
        e = self.e
        code, r = e.ask_post(SENTINEL)
        self.assertEqual(code, 202)
        self.assertIsNone(r["ctx_label"])
        rec = e.wait_done(r["qid"])
        q = e.ask.calls[-1]["q"]
        self.assertEqual(q["race"], pg.BARE["race"])
        self.assertNotIn("가정", json.dumps(r, ensure_ascii=False))
        e.fresh_limiter()
        code, r2 = e.ask_post(ctx={"race": "Orc", "class": "SHAMAN", "level": 20})
        self.assertTrue(r2["ctx_label"].startswith(pg.CTX_LABEL_HEAD))
        e.wait_done(r2["qid"])
        for row in e.audit_rows():
            self.assertNotIn(SENTINEL, json.dumps(row, ensure_ascii=False))


class ProfileApiTest(unittest.TestCase):
    """`options.profile` 의 HTTP 계약: 목록은 기존 `GET /api/profiles`, 거부는 분류된 코드, 감사 로그에 프로필 id 가 없다."""

    def setUp(self):
        from test_playground import PID, make_profiles
        self.pid = PID
        self.tmp = tmpdir()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.e = Env(profiles=make_profiles(self.tmp / "data" / "profiles"))
        self.addCleanup(self.e.close)

    def test_list_capabilities_and_profile_query(self):
        e = self.e
        code, rows = e.get("/api/profiles")
        self.assertEqual((code, [r["pid"] for r in rows]), (200, [self.pid]))
        code, caps = e.get("/api/playground/capabilities")
        self.assertEqual(caps["profile"], {"available": True, "reason": None})
        code, r = e.ask_post(options={"profile": self.pid})
        self.assertEqual(code, 202, r)
        self.assertEqual(r["profile"], {"used": True, "id6": self.pid[:6]})
        self.assertTrue({t["name"]: t for t in r["tools"]}["wowfstate"]["active"])
        e.wait_done(r["qid"])
        self.assertIn("state_mcp", e.ask.calls[-1]["kw"])
        code, rec = e.get(f"/api/query/{r['qid']}")
        self.assertEqual(rec["profile"], {"used": True, "id6": self.pid[:6]})
        for row in e.audit_rows():
            self.assertNotIn(self.pid, json.dumps(row, ensure_ascii=False))

    def test_rejections(self):
        e = self.e
        for v, want in (("../../etc", (400, "bad_query")), ("0A1B2C3D", (400, "bad_query")), (1, (400, "bad_query")),
                        ("ffffffff", (400, "profile_not_found"))):
            with self.subTest(v=v):
                e.fresh_limiter()
                code, out = e.ask_post(options={"profile": v})
                self.assertEqual((code, out["error"], out["field"]), (*want, "options.profile"))
                self.assertNotIn("../", json.dumps(out))
        e2 = Env()
        self.addCleanup(e2.close)
        code, out = e2.ask_post(options={"profile": self.pid})
        self.assertEqual((code, out["error"]), (409, "profile_unavailable"))
        self.assertEqual(e2.get("/api/playground/capabilities")[1]["profile"]["available"], False)


class TraceStoreTest(unittest.TestCase):
    def make(self, **kw):
        self.out = []
        return ptr.TraceStore(lambda ev, d: self.out.append((ev, d)), user_names=[], **kw)

    def test_publish_shape_and_seq(self):
        s = self.make()
        s.begin("PL0AAA-001")
        m = s.add("PL0AAA-001", {"type": "tool_use", "id": "x", "name": "wowdb.search", "input": "i" * 1000}, "deep")
        s.add("PL0AAA-001", {"type": "tool_result", "id": "x", "ok": True, "bytes": 12, "body": "b" * 100})
        self.assertEqual([d["seq"] for _, d in self.out], [1, 2])
        self.assertEqual({ev for ev, _ in self.out}, {"pg_trace"})
        self.assertEqual(m["text"], "i" * ptr.HEAD_CHARS)
        self.assertEqual((m["tier"], m["name"], m["qid"]), ("deep", "wowdb.search", "PL0AAA-001"))
        self.assertEqual(len(s.get("PL0AAA-001", raw=True)["events"][0]["input"]), 1000)

    def test_unknown_query_and_bad_events_are_ignored(self):
        s = self.make()
        self.assertIsNone(s.add("PL0AAA-001", {"type": "text"}))
        s.begin("PL0AAA-001")
        for bad in (None, "x", 3, []):
            self.assertIsNone(s.add("PL0AAA-001", bad))
        self.assertEqual(s.get("PL0AAA-001")["events"], [])
        self.assertEqual(self.out, [])
        self.assertIsNone(s.get("PL0AAA-002"))

    def test_allow_list_of_fields(self):
        s = self.make()
        s.begin("PL0AAA-001")
        s.add("PL0AAA-001", {"type": "tool_result", "ok": True, "bytes": 3, "evil": "zzz", "ok2": 1, "cost_usd": True,
                             "turns": "9", "ms": 5})
        ev = s.get("PL0AAA-001", raw=True)["events"][0]
        self.assertEqual(set(ev) - {"t"}, {"seq", "type", "ok", "bytes", "ms"})

    def test_lru_over_queries_and_event_cap_keeps_result(self):
        s = self.make(max_queries=3, max_events=4)
        for i in range(5):
            s.begin(f"PL0AAA-{i:03d}")
        self.assertEqual([s.has(f"PL0AAA-{i:03d}") for i in range(5)], [False, False, True, True, True])
        for i in range(10):
            s.add("PL0AAA-004", {"type": "text", "text": str(i)})
        s.add("PL0AAA-004", {"type": "result", "ok": True})
        t = s.get("PL0AAA-004")
        self.assertEqual(len(t["events"]), 5)
        self.assertEqual((t["events"][-1]["type"], t["dropped"], t["truncated"]), ("result", 6, True))
        self.assertEqual(t["events"][-1]["seq"], 11, "버린 이벤트도 seq 를 쓴다(빠진 번호로 알 수 있다)")
        self.assertEqual(len([d for _, d in self.out if d["qid"] == "PL0AAA-004"]), 5, "버린 이벤트는 내지 않는다")

    def test_body_cut_after_masking_and_flag(self):
        s = self.make(body_max=100)
        s.begin("PL0AAA-001")
        s.add("PL0AAA-001", {"type": "tool_result", "body": "x" * 90 + " sk-" + "A" * 40 + " tail" * 10})
        t = s.get("PL0AAA-001", raw=True)
        self.assertTrue(t["truncated"])
        body = t["events"][0]["body"]
        self.assertLessEqual(len(body), 100)
        self.assertNotIn("sk-", body, "마스킹이 자르기보다 먼저다(잘린 토큰 앞부분이 남지 않는다)")

    def test_total_chars_per_query_are_capped(self):
        s = self.make(body_max=100, query_chars_max=250)
        s.begin("PL0AAA-001")
        s.begin("PL0AAA-002")
        for _ in range(5):
            s.add("PL0AAA-001", {"type": "tool_result", "body": "b" * 100})
        s.add("PL0AAA-002", {"type": "tool_result", "body": "b" * 100})
        t = s.get("PL0AAA-001", raw=True)
        self.assertEqual([len(e.get("body", "")) for e in t["events"]], [100, 100, 50, 0, 0])
        self.assertTrue(t["truncated"])
        self.assertEqual(len(t["events"]), 5, "본문만 비우고 이벤트(종류·이름·크기)는 남긴다")
        self.assertEqual(len(s.get("PL0AAA-002", raw=True)["events"][0]["body"]), 100, "상한은 질의마다 따로 센다")

    def test_huge_body_cut_never_leaves_a_token_prefix(self):
        s = self.make(body_max=10 * ptr.RAW_CAP)      # 마스킹 뒤 길이가 자르기 상한에 걸리지 않게
        s.begin("PL0AAA-001")
        text = ("sk-" + "A" * 20 + " ") * 3000           # 24자씩: 사전 줄이기 상한(RAW_CAP)이 토큰 한가운데에 떨어진다
        self.assertNotEqual(ptr.RAW_CAP % 24, 0)
        s.add("PL0AAA-001", {"type": "tool_result", "body": text})
        t = s.get("PL0AAA-001", raw=True)
        self.assertTrue(t["truncated"])
        self.assertNotIn("sk-", t["events"][0]["body"], "상한에서 잘린 토큰 앞부분이 남지 않는다")

    def test_publish_errors_do_not_break_add(self):
        s = ptr.TraceStore(lambda *_: 1 / 0, user_names=[])
        s.begin("PL0AAA-001")
        self.assertIsNotNone(s.add("PL0AAA-001", {"type": "text", "text": "x"}))
        self.assertEqual(len(s.get("PL0AAA-001")["events"]), 1)

    def test_concurrent_adds_keep_unique_seq(self):
        s = self.make()
        s.begin("PL0AAA-001")

        def work():
            for _ in range(50):
                s.add("PL0AAA-001", {"type": "text", "text": "x"})
        ts = [threading.Thread(target=work) for _ in range(4)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        seqs = [e["seq"] for e in s.get("PL0AAA-001")["events"]]
        self.assertEqual(sorted(seqs), list(range(1, 201)))


    def _guarded(self, s):
        """저장소의 잠금과 항목 표를 감시용으로 바꾼다: 표를 만지는 모든 곳이 잠금 안에 있어야 한다."""
        owner = {"t": None}
        raw = threading.Lock()

        class Lock:
            def __enter__(self_):
                raw.acquire()
                owner["t"] = threading.get_ident()
                return self_

            def __exit__(self_, *a):
                owner["t"] = None
                raw.release()

        def check():
            if owner["t"] != threading.get_ident():
                raise AssertionError("항목 표를 잠금 밖에서 만졌다")

        class Entries(collections.OrderedDict):
            pass

        for name in ("get", "__getitem__", "__setitem__", "__contains__", "move_to_end", "popitem", "__len__", "setdefault"):
            def make(name):
                base = getattr(collections.OrderedDict, name)

                def f(self_, *a, **k):
                    check()
                    return base(self_, *a, **k)
                return f
            setattr(Entries, name, make(name))
        s._lock, s._entries = Lock(), Entries()
        return owner

    def test_masking_runs_outside_the_lock_and_the_table_is_touched_under_it(self):
        s = self.make()
        owner = self._guarded(s)
        real, calls = s.mask, []

        def spy(text):
            calls.append(len(text))
            self.assertIsNone(owner["t"], "마스킹을 잠금 안에서 했다")
            return real(text)
        s.mask = spy
        s.begin("PL0AAA-001")
        s.add("PL0AAA-001", {"type": "tool_use", "id": "x1", "name": "wowdb.search", "input": "i", "body": "b", "text": "t"})
        self.assertGreaterEqual(len(calls), 5, "문자열 필드(id·name)와 본문 셋을 모두 마스킹한다")
        self.assertEqual(len(s.get("PL0AAA-001")["events"]), 1)

    def test_a_slow_mask_does_not_block_other_queries(self):
        s = self.make()
        s.begin("PL0AAA-001")
        entered, release, real = threading.Event(), threading.Event(), s.mask

        def slow(text):
            if text == "slow":
                entered.set()
                release.wait(WAIT)
            return real(text)
        s.mask = slow
        adder = threading.Thread(target=lambda: s.add("PL0AAA-001", {"type": "tool_result", "body": "slow"}))
        adder.start()
        try:
            self.assertTrue(entered.wait(WAIT))
            done = threading.Event()

            def other():
                s.begin("PL0BBB-001")                 # POST ask 경로가 부르는 호출
                s.add("PL0BBB-001", {"type": "text", "text": "x"})
                s.get("PL0AAA-001")
                s.has("PL0BBB-001")
                done.set()
            threading.Thread(target=other, daemon=True).start()
            self.assertTrue(done.wait(2.0), "마스킹 중인 질의가 다른 질의의 begin·add·get 을 막는다")
        finally:
            release.set()
            adder.join(WAIT)
        self.assertEqual([e["type"] for e in s.get("PL0AAA-001")["events"]], ["tool_result"])

    def test_events_finishing_out_of_order_keep_seq_order_and_evicted_queries_are_not_revived(self):
        s = self.make(max_queries=2)
        s.begin("PL0AAA-001")
        entered, release, real = threading.Event(), threading.Event(), s.mask

        def slow(text):
            if text == "slow":
                entered.set()
                release.wait(WAIT)
            return real(text)
        s.mask = slow
        first = threading.Thread(target=lambda: s.add("PL0AAA-001", {"type": "text", "text": "slow"}))
        first.start()
        self.assertTrue(entered.wait(WAIT))
        s.add("PL0AAA-001", {"type": "text", "text": "fast"})          # 번호 2 가 먼저 저장된다
        release.set()
        first.join(WAIT)
        self.assertEqual([(e["seq"], e["text"]) for e in s.get("PL0AAA-001", raw=True)["events"]], [(1, "slow"), (2, "fast")])
        release.clear()
        entered.clear()
        late = []
        t = threading.Thread(target=lambda: late.append(s.add("PL0AAA-001", {"type": "text", "text": "slow"})))
        t.start()
        self.assertTrue(entered.wait(WAIT))
        s.begin("PL0BBB-001")
        s.begin("PL0CCC-001")                                           # 마스킹하는 사이 PL0AAA-001 이 밀려난다
        release.set()
        t.join(WAIT)
        self.assertEqual(late, [None])
        self.assertFalse(s.has("PL0AAA-001"))

    def test_string_fields_are_masked_and_cut_before_masking(self):
        s = self.make()
        s.begin("PL0AAA-001")
        spied, real = [], s.mask
        s.mask = lambda text: spied.append(len(text)) or real(text)
        s.add("PL0AAA-001", {"type": "tool_use", "id": "sk-" + "A" * 40, "name": "password=hunter2xyz " + "n" * 100000})
        ev = s.get("PL0AAA-001", raw=True)["events"][0]
        self.assertEqual(ev["id"], "***")
        self.assertNotIn("hunter2xyz", ev["name"])
        self.assertTrue(spied and max(spied) <= ptr.STR_RAW, spied)
        self.assertNotIn("hunter2xyz", json.dumps(s.get("PL0AAA-001")))
        self.assertNotIn("sk-", json.dumps(self.out))

    def test_masked_characters_per_event_are_bounded(self):
        s = self.make()
        s.begin("PL0AAA-001")
        spied, real = [], s.mask
        s.mask = lambda text: spied.append(len(text)) or real(text)
        big = "word " * 40000
        s.add("PL0AAA-001", {"type": "tool_result", "input": big, "body": big, "text": big})
        self.assertLessEqual(max(spied), 8 * 1024)
        self.assertLessEqual(sum(spied), 12 * 1024, "이벤트 하나에서 마스킹하는 글자는 12KB 까지")
        self.assertTrue(s.get("PL0AAA-001")["truncated"])

    def test_adversarial_event_is_bounded_in_time(self):
        s = self.make()
        s.begin("PL0AAA-001")
        adv = (("a_" * 499) + " ") * 17
        t0 = time.monotonic()
        s.add("PL0AAA-001", {"type": "tool_result", "input": adv, "body": adv, "text": adv, "name": adv, "id": adv})
        self.assertLess(time.monotonic() - t0, 3.0)


class MaskTest(unittest.TestCase):
    def test_paths_urls_and_users(self):
        u = ptr._name_re(["zzuser"])
        cases = {
            r"C:\Users\x\a.txt": "<경로>", "d:/work/a b": "<경로> b", r"see \\srv\share\f ok": "see <경로> ok",
            "in /home/bob/x and /Users/bob/y": "in <경로> and <경로>", "https://azeroth.wiki/a/b": "https://azeroth.wiki/a/b",
            "ratio 3:4 and a:b": "ratio 3:4 and a:b", "ZZUSER 와 zzuser님 zzusers xzzuser": "<사용자> 와 <사용자>님 zzusers xzzuser",
            "": "", None: "", 5: "",
        }
        for src, want in cases.items():
            with self.subTest(src=src):
                self.assertEqual(ptr.mask(src, u), want)

    def test_secret_straddling_a_piece_boundary_is_still_masked(self):
        """조각(MASK_INPUT_MAX 자)의 경계가 이름과 값 사이에 떨어지는 모든 위치를 훑는다."""
        for tail in ("api_key = ZZSECRET99 more", "Bearer ZZSECRET99abc more", "password: ZZSECRET99 more", "token=ZZSECRET99 more"):
            for pad in range(ptr.secret_mask.MASK_INPUT_MAX - 40, ptr.secret_mask.MASK_INPUT_MAX + 4):
                with self.subTest(tail=tail, pad=pad):
                    text = ("w " * pad)[:pad] + " " + tail
                    self.assertNotIn("ZZSECRET99", ptr.mask(text))

    def test_quoted_secret_with_spaces_straddling_a_piece_boundary_is_masked(self):
        """공백이 든 따옴표 값이 조각 경계에 걸리는 모든 위치를 훑는다(이름 종류·따옴표 종류·JSON 안의 JSON)."""
        width = ptr.secret_mask.MASK_INPUT_MAX
        value = "correct horse battery staple Zebra7"
        shapes = [(k, sep, q) for k in ("password", "token", "api_key", "Authorization")
                  for sep, q in (('="', '"'), (': "', '"'), ("='", "'"))]
        for key, sep, q in shapes:
            for pad in range(width - 70, width + 6, 3):
                with self.subTest(key=key, sep=sep, pad=pad):
                    out = ptr.mask(("x " * (pad // 2)) + key + sep + value + q + " tail")
                    for part in ("horse", "battery", "staple", "Zebra7"):
                        self.assertNotIn(part, out)
                    self.assertTrue(out.endswith(q + " tail"), out[-20:])
        b = chr(92)
        for pad in range(width - 70, width + 6, 3):
            with self.subTest(escaped=pad):
                out = ptr.mask(("x " * (pad // 2)) + "{" + b + '"password' + b + '": ' + b + '"' + value + b + '" tail}')
                self.assertNotIn("horse", out)
                self.assertNotIn("Zebra7", out)
        long_value = ("wxyz " * 600).strip()           # 닫는 따옴표가 두 조각 뒤에 있다
        out = ptr.mask('password="' + long_value + '" after')
        self.assertNotIn("wxyz", out)
        self.assertTrue(out.endswith('" after'), out[-20:])

    def test_unclosed_quote_masks_the_rest_and_closed_ones_are_untouched(self):
        self.assertEqual(ptr.mask('token="a b c'), 'token="***')
        self.assertEqual(ptr.mask("password='a b' ok 'c d'"), "password='***' ok 'c d'")
        self.assertEqual(ptr.mask('he said \'a b\' and "c d"'), 'he said \'a b\' and "c d"')
        self.assertEqual(ptr.mask("ratio 3:4 token: expired"), "ratio 3:4 token: expired")

    def test_profile_paths_with_a_space_in_the_user_name_are_masked_whole(self):
        b = chr(92)
        for src, want in {f"open C:{b}Users{b}John Smith{b}x.txt now": "open <경로> now",
                          "/home/Jane Doe/x y": "<경로> y",
                          "c:/users/Jo Lee/docs/a.md": "<경로>",
                          f"C:{b}Users{b}bob": "<경로>",
                          "in /home/bob and /usr/lib": "in <경로> and /usr/lib"}.items():
            with self.subTest(src=src):
                self.assertEqual(ptr.mask(src), want)

    def test_long_adversarial_input_is_fast_and_unbroken_runs_are_masked(self):
        b = chr(92)
        cases = ["a-" * (ptr.RAW_CAP // 2), ("password=" + b + '"x ') * 1300, 'password="' + ("a" + b + '"') * 7000, "QUJD" * 4000]
        for text in cases:
            with self.subTest(head=text[:12]):
                t0 = time.monotonic()
                out = ptr.mask(text[:ptr.RAW_CAP])
                self.assertLess(time.monotonic() - t0, 2.0)
                self.assertIn("***", out)
        self.assertEqual(ptr.mask_secrets_long("QUJD" * 600)[:3], "***", "구분 글자 없이 이어진 긴 덩어리는 조각째 가린다")
        self.assertEqual(ptr.mask_secrets_long("짧은 글 token=abc12345"), "짧은 글 token=***")
        self.assertEqual(ptr.mask_secrets_long(""), "")

    def test_short_user_names_are_not_used(self):
        self.assertIsNone(ptr._name_re(["a", "", None, 5]))
        self.assertIsNotNone(ptr._name_re(["ab"]))

    def test_login_names_come_from_the_environment(self):
        import os
        old = {k: os.environ.get(k) for k in ("USERNAME", "USER")}
        os.environ["USERNAME"], os.environ["USER"] = "envuser1", ""
        try:
            self.assertIn("envuser1", ptr._login_names())
        finally:
            for k, v in old.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v


class TapTest(unittest.TestCase):
    def test_signature_is_kept_and_events_forwarded_in_order(self):
        seen = []

        def ask(q, on_event=None, state_mcp=None, tier="deep", proc_holder=None, timeout=None, **kw):
            on_event({"type": "init"})
            on_event({"type": "result", "ok": True})
            return {"ok": True}

        s = ptr.TraceStore(user_names=[])
        s.begin("PL0AAA-001")
        tapped = s.tap("PL0AAA-001", ask)
        self.assertEqual(inspect.signature(tapped), inspect.signature(ask))
        self.assertEqual(tapped({}, on_event=seen.append, tier="fast"), {"ok": True})
        self.assertEqual([e["type"] for e in seen], ["init", "result"])
        t = s.get("PL0AAA-001")
        self.assertEqual([(e["type"], e["tier"]) for e in t["events"]], [("init", "fast"), ("result", "fast")])

    def test_no_on_event_is_not_injected(self):
        got = {}

        def ask(q, **kw):
            got.update(kw)
            return {"ok": True}

        s = ptr.TraceStore(user_names=[])
        s.begin("PL0AAA-001")
        s.tap("PL0AAA-001", ask)({}, tier="deep")
        self.assertNotIn("on_event", got, "없던 on_event 를 만들면 실행기의 스트리밍 여부가 바뀐다")
        self.assertEqual(s.get("PL0AAA-001")["events"], [])

    def test_store_failure_does_not_break_the_query(self):
        seen = []

        def ask(q, on_event=None, **kw):
            on_event({"type": "init"})
            return {"ok": True}

        s = ptr.TraceStore(user_names=[])
        s.add = lambda *a, **k: 1 / 0
        self.assertEqual(s.tap("PL0AAA-001", ask)({}, on_event=seen.append), {"ok": True})
        self.assertEqual(len(seen), 1)

    def test_exceptions_from_the_original_on_event_pass_through(self):
        """원래 on_event 가 던진 예외(실행 중단 신호)는 tap 이 삼키지 않는다. 저장소 쪽 오류만 삼킨다."""
        class Stop(Exception):
            pass

        def stop(ev):
            raise Stop

        def ask(q, on_event=None, **kw):
            on_event({"type": "init"})
            return {"ok": True}

        s = ptr.TraceStore(user_names=[])
        s.begin("PL0AAA-001")
        with self.assertRaises(Stop):
            s.tap("PL0AAA-001", ask)({}, on_event=stop)
        self.assertEqual(len(s.get("PL0AAA-001")["events"]), 1, "예외가 나기 전에 사본은 저장했다")

    def test_original_exceptions_pass_through(self):
        def ask(q, **kw):
            raise ValueError("x")

        with self.assertRaises(ValueError):
            ptr.TraceStore(user_names=[]).tap("PL0AAA-001", ask)({})


class PromptSummaryTest(unittest.TestCase):
    def test_summary_fields(self):
        import wask.claude_runner as cr
        q = cr.validate_query({"intent": "ask", "text": "오그리마 경매장 어디야?", "race": "Orc", "faction": "Horde",
                               "class": "WARRIOR", "level": 20, "locale": "koKR", "meta": {}})
        s = ptr.prompt_summary(q, ["web", "wowdb"], ptr._name_re(["Orc"]))
        self.assertEqual(set(s), {"len", "sha12", "head", "categories", "mode", "system_sha12", "tools"})
        self.assertEqual(s["len"], len(cr.build_prompt(q)))
        self.assertEqual(s["system_sha12"], "62daab772287")
        self.assertEqual(s["tools"], ["web", "wowdb"])
        self.assertNotIn("Orc", s["head"], "사용자 이름 마스킹이 프롬프트 요약에도 적용된다")
        self.assertLessEqual(len(s["head"]), ptr.PROMPT_HEAD_CHARS)
        self.assertEqual(s, ptr.prompt_summary(q, ["web", "wowdb"], ptr._name_re(["Orc"])), "같은 입력은 같은 요약")


if __name__ == "__main__":
    unittest.main()
