"""대시보드 서버 테스트 (docs/12 5절). 실제 ThreadingHTTPServer를 임시 포트로 띄운다. 게임·claude 실행 없음."""
import http.client
import json
import shutil
import socket
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import dashboard_server as ds  # noqa: E402
import service as sv  # noqa: E402
import slots as sl  # noqa: E402

SID = "AbCd1234"
Q = {"intent": "hunt", "race": "Human", "faction": "Alliance", "class": "HUNTER", "level": "12", "locale": "koKR"}
SECRET = "비밀질문텍스트XYZ"
ZONE = "엘윈 숲"
QUEST = "비밀퀘스트제목"


def ts():
    t = time.time()
    lt = time.localtime(t)
    return f"{lt.tm_mon}/{lt.tm_mday} {time.strftime('%H:%M:%S', lt)}.{int(t * 1000) % 1000:03d}"


class FakeClock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class Env:
    def __init__(self, static=True, history=False, delay=0.05):
        self.tmp = Path(tempfile.mkdtemp(prefix="wowf_dash_test_"))
        self.log_path = self.tmp / "game" / "Logs" / "General.log"
        self.log_path.parent.mkdir(parents=True)
        self.log_path.write_text("", encoding="utf-8")
        self.store = sl.SlotStore(self.tmp / "slots")
        self.store.init()
        self.static = self.tmp / "dashboard"
        if static:
            self.static.mkdir()
            (self.static / "index.html").write_text("<!doctype html><title>t</title>", encoding="utf-8")
            (self.static / "app.js").write_text("console.log(1)", encoding="utf-8")
            (self.static / "style.css").write_text("body{}", encoding="utf-8")
            (self.static / "wask-icon.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'/>", encoding="utf-8")
            (self.static / "assets").mkdir()
            (self.static / "assets" / "divider.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'/>", encoding="utf-8")
            (self.static / "assets" / "fonts").mkdir()
            (self.static / "assets" / "fonts" / "F.subset.woff2").write_bytes(b"wOF2")
        (self.tmp / "secret.txt").write_text("SECRET-FILE", encoding="utf-8")
        self.out = []
        self.svc = sv.AskService(self.tmp / "game", self.store, sv.Cache(self.tmp / "cache.json"),
                                 sv.CostLog(self.tmp / "costs.jsonl"), ask_fn=sv.make_fake_ask(delay=delay, cost=0.02),
                                 log=self.out.append,
                                 history_path=(self.tmp / "history.jsonl") if history else None)
        self.svc.start()
        self.svc.poll_once()
        self.clock = FakeClock()
        self.srv = ds.start(self.svc, 0, static_dir=self.static, clock=self.clock, tick=0.02)
        self.port = self.srv.port
        self.seq = 0

    def frame(self, kind, sid=SID, **fields):
        self.seq += 1
        with open(self.log_path, "ab") as f:
            f.write(f"{ts()}  [N][Lua] {sv.encode_frame(sid, self.seq, kind, fields)}\n".encode("utf-8"))

    def settle(self):
        self.svc.poll_once()
        self.svc.jobs.join()

    def get(self, path, host=None, method="GET"):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        c.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
        c.putheader("Host", f"127.0.0.1:{self.port}" if host is None else host)
        c.endheaders()
        r = c.getresponse()
        body = r.read()
        c.close()
        return r, body

    def close(self):
        ds.stop(self.srv)
        self.svc.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)


class SSE:
    """원시 소켓 SSE 리더."""

    def __init__(self, port, host=None):
        self.s = socket.create_connection(("127.0.0.1", port), timeout=5)
        self.s.sendall(f"GET /api/stream HTTP/1.1\r\nHost: {host or f'127.0.0.1:{port}'}\r\n\r\n".encode())
        self.buf = b""

    def read_until(self, pred, timeout=5.0) -> str:
        end = time.time() + timeout
        while time.time() < end:
            txt = self.buf.decode("utf-8", "replace")
            if pred(txt):
                return txt
            self.s.settimeout(max(0.05, end - time.time()))
            try:
                chunk = self.s.recv(65536)
            except socket.timeout:
                continue
            if not chunk:
                break
            self.buf += chunk
        return self.buf.decode("utf-8", "replace")

    def events(self) -> list:
        txt = self.buf.decode("utf-8", "replace").split("\r\n\r\n", 1)[-1]
        out = []
        for block in txt.split("\n\n"):
            ev, data = None, None
            for ln in block.split("\n"):
                if ln.startswith("event: "):
                    ev = ln[7:]
                elif ln.startswith("data: "):
                    data = json.loads(ln[6:])
            if ev:
                out.append((ev, data))
        return out

    def close(self):
        self.s.close()


class ApiTest(unittest.TestCase):
    def setUp(self):
        self.e = Env()

    def tearDown(self):
        self.e.close()

    def run_q(self, **kw):
        self.e.frame("Q", **{**Q, **kw})
        self.e.settle()

    def test_state(self):
        r, b = self.e.get("/api/state")
        self.assertEqual(r.status, 200)
        st = json.loads(b)
        for k in ("version", "started_at", "uptime_s", "session", "queue", "cost", "cache", "log", "game"):
            self.assertIn(k, st)
        self.assertFalse(st["game"]["connected"])
        self.e.frame("HELLO", build="71139", slots="64")
        self.e.settle()
        st = json.loads(self.e.get("/api/state")[1])
        self.assertTrue(st["game"]["connected"])
        self.assertEqual(st["session"], {**st["session"], "sid6": SID[:6], "build": "71139", "slots_total": 256})
        self.assertNotIn(SID, json.dumps(st))

    def test_queries_and_detail(self):
        self.run_q(qid=f"{SID}-1", slot="7", zone=ZONE)
        r, b = self.e.get("/api/queries?limit=50")
        lst = json.loads(b)
        self.assertEqual(len(lst), 1)
        s = lst[0]
        self.assertEqual((s["qid"], s["n"], s["status"], s["intent"], s["zone"], s["level"], s["class"]),
                         ("AbCd12-1", 1, "done", "hunt", ZONE, 12, "HUNTER"))
        self.assertTrue(s["headline"] and s["lines"] and s["cost_usd"] == 0.02)
        d = json.loads(self.e.get("/api/query/AbCd12-1")[1])
        self.assertEqual([x["name"] for x in d["stages"]], ["queued", "research", "compose", "done"])
        self.assertEqual(d["tools"], {"wowdb.search": 2, "wowdb.get_entity": 1, "WebSearch": 1, "WebFetch": 1})
        self.assertEqual((d["slots"]["start"], d["slots"]["end"]), (7, 18))
        self.assertEqual(len(d["key_hash"]), 10)
        self.assertIn("table", d["report"])
        self.assertTrue(d["sources"][0]["url"].startswith("https://"))
        self.assertIn(ZONE, d["context"])
        # report/sources는 게임 슬롯에 들어가지 않는다
        slot = (self.e.store.root / "WowfAskSlot007" / "Data.lua").read_text(encoding="utf-8")
        self.assertNotIn("headline", slot)
        self.assertNotIn("https://", slot)
        self.assertEqual(self.e.get("/api/query/nope-1")[0].status, 404)
        # 캐시 적중에도 report 표시
        self.run_q(qid=f"{SID}-2", slot="19", zone=ZONE)
        d2 = json.loads(self.e.get("/api/query/AbCd12-2")[1])
        self.assertTrue(d2["cached"])
        self.assertEqual(d2["report"], d["report"])
        self.assertEqual([x["name"] for x in d2["stages"]], ["queued", "done"])
        lst = json.loads(self.e.get("/api/queries?limit=1")[1])
        self.assertEqual([x["qid"] for x in lst], ["AbCd12-2"])  # 최신순

    def test_405_421_404(self):
        r, _ = self.e.get("/api/state", method="POST")
        self.assertEqual(r.status, 405)
        self.assertEqual(r.getheader("Allow"), "GET")
        self.assertEqual(self.e.get("/api/state", method="DELETE")[0].status, 405)
        for bad in ("evil.example:%d", "127.0.0.1", "127.0.0.1.nip.io:%d", ""):
            host = bad % self.e.port if "%d" in bad else bad
            self.assertEqual(self.e.get("/api/state", host=host)[0].status, 421, host)
        self.assertEqual(self.e.get("/api/state", host=f"localhost:{self.e.port}")[0].status, 200)
        self.assertEqual(self.e.get("/nope")[0].status, 404)

    def test_static_and_traversal(self):
        r, b = self.e.get("/")
        self.assertEqual((r.status, r.getheader("Content-Type")), (200, "text/html; charset=utf-8"))
        self.assertEqual(self.e.get("/static/app.js")[0].getheader("Content-Type"), "text/javascript; charset=utf-8")
        self.assertEqual(self.e.get("/static/style.css")[0].status, 200)
        self.assertEqual(self.e.get("/static/wask-icon.svg")[0].getheader("Content-Type"), "image/svg+xml")
        for p in ("/static/../secret.txt", "/static/..%2Fsecret.txt", "/static/%2e%2e%5csecret.txt",
                  "/static/..\\secret.txt", "/static/sub/app.js", "/static/C:%5CWindows%5Cwin.ini",
                  "/static/", "/static/missing.js"):
            r, b = self.e.get(p)
            self.assertEqual(r.status, 404, p)
            self.assertNotIn(b"SECRET-FILE", b)

    def test_static_assets_subfolder(self):
        """assets/ 한 단계만 서빙(SVG). 더 깊은 경로·상위 경로·없는 파일은 404."""
        r, b = self.e.get("/static/assets/divider.svg")
        self.assertEqual((r.status, r.getheader("Content-Type")), (200, "image/svg+xml"))
        r, b = self.e.get("/static/assets/fonts/F.subset.woff2")
        self.assertEqual((r.status, r.getheader("Content-Type")), (200, "font/woff2"))
        self.assertIn("font-src 'self'", r.getheader("Content-Security-Policy"))
        for p in ("/static/assets/fonts/", "/static/assets/fonts/missing.woff2", "/static/assets/fonts/../app.js",
                  "/static/assets/fonts/%2e%2e/app.js", "/static/assets/fonts/..%5Capp.js", "/static/assets/fonts/x/F.subset.woff2",
                  "/static/assets/%2e%2e/fonts/F.subset.woff2"):
            self.assertEqual(self.e.get(p)[0].status, 404, p)
        for p in ("/static/assets/", "/static/assets/missing.svg", "/static/assets/../app.js", "/static/assets/%2e%2e/app.js",
                  "/static/assets/sub/divider.svg", "/static/assets/..%5Capp.js", "/static/assets%2Fdivider.svg/x"):
            self.assertEqual(self.e.get(p)[0].status, 404, p)

    def test_real_static_links_resolve(self):
        """index.html·CSS 가 가리키는 /static/ 파일이 실제 dashboard/ 에 있고 서버 이름 규칙을 통과한다."""
        import re
        root = ds.STATIC_DIR
        files = ["index.html", "wow.css", "style.css"]
        refs = set()
        for f in files:
            text = (root / f).read_text(encoding="utf-8")
            refs.update(re.findall(r"/static/([A-Za-z0-9_./-]+)", text))
        self.assertIn("wow.css", refs)
        self.assertTrue(any(r.startswith("assets/") for r in refs))
        for name in sorted(refs):
            sub, _, base = name.rpartition("/")
            self.assertTrue(ds._STATIC_NAME.match(base), name)
            self.assertIn(sub, ("", "assets", "assets/fonts"), name)
            self.assertTrue((root / name).is_file(), name)
            self.assertIn(Path(name).suffix, ds.CTYPES, name)
        for f in files[1:]:  # 외부 주소·인라인 스타일 금지(오프라인, CSP style-src 'self')
            text = (root / f).read_text(encoding="utf-8")
            self.assertNotRegex(text, r"https?://")
            self.assertNotIn("@import", text)
        css = (root / "wow.css").read_text(encoding="utf-8")
        self.assertIn("@font-face", css)
        self.assertEqual(len(re.findall(r"font-display:\s*swap", css)), len(re.findall(r"@font-face", css)))
        fonts = list((root / "assets" / "fonts").glob("*.woff2"))
        self.assertTrue(fonts)
        self.assertLess(sum(f.stat().st_size for f in fonts), 1_500_000)
        self.assertTrue(all(f.stat().st_size < 1_000_000 for f in fonts))
        self.assertTrue((root / "assets" / "fonts" / "OFL.txt").is_file())

    def test_real_static_has_brand_icon(self):
        """실제 dashboard/ 에 로고 SVG 가 있고 index.html 이 파비콘과 헤더 로고로 가리킨다."""
        html = (ds.STATIC_DIR / "index.html").read_text(encoding="utf-8")
        self.assertTrue((ds.STATIC_DIR / "wask-icon.svg").is_file())
        self.assertIn('rel="icon" type="image/svg+xml" href="/static/wask-icon.svg"', html)
        self.assertIn('class="brand-logo" src="/static/wask-icon.svg"', html)
        self.assertIn("와스크", html)

    def test_security_headers(self):
        for p in ("/", "/api/state", "/nope"):
            r, _ = self.e.get(p)
            self.assertEqual(r.getheader("Content-Security-Policy"), ds.CSP)
            self.assertEqual(r.getheader("X-Content-Type-Options"), "nosniff")
            self.assertEqual(r.getheader("Referrer-Policy"), "no-referrer")
        self.assertEqual(self.e.get("/api/state")[0].getheader("Cache-Control"), "no-store")
        self.assertIn("frame-ancestors 'none'", ds.CSP)

    def test_bound_to_loopback(self):
        self.assertEqual(self.e.srv.server_address[0], "127.0.0.1")


class NoStaticTest(unittest.TestCase):
    def test_missing_dashboard_dir(self):
        e = Env(static=False)
        try:
            self.assertEqual(e.get("/")[0].status, 404)
            self.assertEqual(e.get("/static/app.js")[0].status, 404)
            self.assertEqual(e.get("/api/state")[0].status, 200)
        finally:
            e.close()


class SseTest(unittest.TestCase):
    def test_stream_flow_and_keepalive(self):
        e = Env(delay=0.2)
        try:
            e.frame("Q", **Q, qid=f"{SID}-1", slot="1")
            e.settle()
            c = SSE(e.port)
            txt = c.read_until(lambda t: "event: state" in t)
            self.assertIn("text/event-stream", txt.split("\r\n\r\n")[0])
            self.assertIn("Cache-Control: no-cache", txt.split("\r\n\r\n")[0])
            evs = c.events()
            self.assertEqual(evs[0][0], "query")  # 연결 직후 스냅샷
            self.assertEqual(evs[0][1]["qid"], "AbCd12-1")
            self.assertEqual(evs[-1][0], "state")
            e.frame("Q", **{**Q, "intent": "ask"}, text=SECRET, zone=ZONE, quests=QUEST, qid=f"{SID}-2", slot="13")
            e.svc.poll_once()
            c.read_until(lambda t: "event: answer" in t, timeout=5)
            evs = c.events()
            kinds = [k for k, _ in evs]
            for k in ("query", "stage", "answer", "log"):
                self.assertIn(k, kinds)
            st = [d for k, d in evs if k == "query" and d["qid"] == "AbCd12-2"]
            seq = [x["status"] for x in st]
            seq = [s for i, s in enumerate(seq) if i == 0 or s != seq[i - 1]]   # 하트비트 재전송(계약 25.5)은 같은 상태 반복
            self.assertEqual(seq[:2], ["queued", "running"])
            self.assertEqual(st[-1]["status"], "done")
            stages = [d["stage"] for k, d in evs if k == "stage"]
            self.assertIn("research", stages)
            self.assertIn("compose", stages)
            ans = [d for k, d in evs if k == "answer"][-1]
            self.assertEqual(ans["question"], SECRET)  # 상세(본인 화면)에는 질문이 있다
            logs = json.dumps([d for k, d in evs if k == "log"], ensure_ascii=False)
            for leak in (SECRET, ZONE, QUEST, "HUNTER", SID):
                self.assertNotIn(leak, logs)
            self.assertIn(f"질문 {len(SECRET)}자", logs)
            # keepalive: 시간 주입
            self.assertNotIn(": keepalive", c.buf.decode("utf-8", "replace"))
            e.clock.t += 16
            txt = c.read_until(lambda t: ": keepalive" in t, timeout=3)
            self.assertIn(": keepalive", txt)
            n_state = txt.count("event: state")
            self.assertGreaterEqual(n_state, 2)  # 5초 주기 state도 같은 시계
            c.close()
            time.sleep(0.1)
            e.svc.bus.publish("log", {"t": 0, "level": "info", "msg": "x"})  # 끊긴 구독은 정리됨
            deadline = time.time() + 2
            while e.svc.bus.subs and time.time() < deadline:
                e.svc.bus.publish("log", {"t": 0, "level": "info", "msg": "x"})
                time.sleep(0.05)
            self.assertEqual(len(e.svc.bus.subs), 0)
        finally:
            e.close()

    def test_bad_host_stream(self):
        e = Env()
        try:
            c = SSE(e.port, host="evil.example")
            self.assertIn("421", c.read_until(lambda t: "\r\n\r\n" in t).split("\r\n")[0])
            c.close()
        finally:
            e.close()


class BusTest(unittest.TestCase):
    def test_slow_client_queue_cap(self):
        bus = sv.EventBus()
        sub = bus.subscribe()
        for i in range(500):
            bus.publish("log", {"i": i})
        items = sub.get_all(0.01)
        self.assertEqual(len(items), 200)
        self.assertEqual(items[0][1]["i"], 300)  # 오래된 것부터 버림
        self.assertEqual(sub.dropped, 300)

    def test_store_ring_buffer(self):
        st = sv.QueryStore(maxlen=200)
        for i in range(250):
            st.add({"qid": f"x-{i}", "n": i})
        self.assertIsNone(st.get("x-0"))
        self.assertEqual(st.latest(3)[0]["n"], 249)
        self.assertEqual(len(st.latest(500)), 200)


class HistoryTest(unittest.TestCase):
    def test_keep_history_default_off(self):
        import argparse  # noqa: F401
        e = Env()
        try:
            e.frame("Q", **{**Q, "intent": "ask"}, text=SECRET, qid=f"{SID}-1", slot="1")
            e.settle()
            self.assertFalse(list(e.tmp.glob("**/history.jsonl")))
            self.assertIsNone(e.svc.history_path)
        finally:
            e.close()
        e = Env(history=True)
        try:
            e.frame("Q", **{**Q, "intent": "ask"}, text=SECRET, qid=f"{SID}-1", slot="1")
            e.settle()
            rows = [json.loads(x) for x in (e.tmp / "history.jsonl").read_text(encoding="utf-8").splitlines()]
            self.assertEqual(rows[0]["question"], SECRET)
            self.assertIn("report", rows[0])
        finally:
            e.close()


if __name__ == "__main__":
    unittest.main()
