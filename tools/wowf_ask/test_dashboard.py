"""대시보드 서버 테스트 (docs/12 5절). 실제 ThreadingHTTPServer를 임시 포트로 띄운다. 게임·claude 실행 없음."""
import os as _os_agy
_os_agy.environ.setdefault("WASK_ENABLE_AGY", "1")   # agy 경로는 기본 꺼짐(routes.OPT_IN). 시험은 켠 상태에서 돈다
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

import wask.dashboard_server as ds  # noqa: E402
import wask.service as sv  # noqa: E402
import wask.slots as sl  # noqa: E402

SID = "AbCd1234"
QC = "K7R4XQ"   # 질의 ID 스레드 코드(계약 28절): 시험 질의 ID 는 f"{QC}-001" 모양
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
        self.css = self.tmp / "css"     # 와스크 CSS 원천 자리(실제는 저장소 css/)
        if static:
            self.static.mkdir()
            (self.static / "index.html").write_text("<!doctype html><title>t</title>", encoding="utf-8")
            (self.static / "app.js").write_text("console.log(1)", encoding="utf-8")
            (self.static / "wask-icon.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'/>", encoding="utf-8")
            (self.static / "stale.css").write_text("body{color:red}", encoding="utf-8")   # dashboard/ 의 CSS 는 서빙하지 않는다
            (self.css / "assets" / "fonts").mkdir(parents=True)
            (self.css / "dashboard.css").write_text("body{}", encoding="utf-8")
            (self.css / "assets" / "divider.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'/>", encoding="utf-8")
            (self.css / "assets" / "fonts" / "F.subset.woff2").write_bytes(b"wOF2")
        (self.tmp / "secret.txt").write_text("SECRET-FILE", encoding="utf-8")
        self.out = []
        self.svc = sv.AskService(self.tmp / "game", self.store, sv.Cache(self.tmp / "cache.json"),
                                 sv.CostLog(self.tmp / "costs.jsonl"), ask_fn=sv.make_fake_ask(delay=delay, cost=0.02),
                                 log=self.out.append,
                                 history_path=(self.tmp / "history.jsonl") if history else None)
        self.svc.start()
        self.svc.poll_once()
        self.clock = FakeClock()
        self.srv = ds.start(self.svc, 0, static_dir=self.static, css_dir=self.css, clock=self.clock, tick=0.02)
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
        self.run_q(qid=f"{QC}-001", slot="7", zone=ZONE)
        r, b = self.e.get("/api/queries?limit=50")
        lst = json.loads(b)
        self.assertEqual(len(lst), 1)
        s = lst[0]
        self.assertEqual((s["qid"], s["n"], s["status"], s["intent"], s["zone"], s["level"], s["class"]),
                         ("K7R4XQ-001", 1, "done", "hunt", ZONE, 12, "HUNTER"))
        self.assertTrue(s["headline"] and s["lines"] and s["cost_usd"] == 0.02)
        d = json.loads(self.e.get("/api/query/K7R4XQ-001")[1])
        self.assertEqual([x["name"] for x in d["stages"]], ["queued", "research", "compose", "done"])
        self.assertEqual(d["tools"], {"wowdb.search": 2, "wowdb.get_entity": 1, "WebSearch": 1, "WebFetch": 1})
        self.assertEqual((d["slots"]["start"], d["slots"]["end"]), (7, 18))
        self.assertEqual(len(d["key_hash"]), 10)
        self.assertIn("table", d["report"])
        self.assertTrue(d["sources"][0]["url"].startswith("https://"))
        self.assertIn(ZONE, d["context"])
        # report/sources는 게임 슬롯에 들어가지 않는다
        slot = (self.e.store.root / "WowAskSlot007" / "Data.lua").read_text(encoding="utf-8")
        self.assertNotIn("headline", slot)
        self.assertNotIn("https://", slot)
        self.assertEqual(self.e.get("/api/query/nope-1")[0].status, 404)
        # 캐시 적중에도 report 표시
        self.run_q(qid=f"{QC}-002", slot="19", zone=ZONE)
        d2 = json.loads(self.e.get("/api/query/K7R4XQ-002")[1])
        self.assertTrue(d2["cached"])
        self.assertEqual(d2["report"], d["report"])
        self.assertEqual([x["name"] for x in d2["stages"]], ["queued", "done"])
        lst = json.loads(self.e.get("/api/queries?limit=1")[1])
        self.assertEqual([x["qid"] for x in lst], ["K7R4XQ-002"])  # 최신순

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
        r, b = self.e.get("/static/dashboard.css")   # CSS 는 css 원천 폴더에서
        self.assertEqual((r.status, r.getheader("Content-Type"), b), (200, "text/css; charset=utf-8", b"body{}"))
        self.assertEqual(self.e.get("/static/stale.css")[0].status, 404)   # dashboard/ 에 둔 CSS 는 서빙하지 않는다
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

    def test_static_cache_headers_and_304(self):
        """화면 코드는 ETag 재검증(no-cache), 글꼴·에셋은 1시간 캐시, 같은 ETag 로 다시 물으면 304(탭 전환마다 재다운로드하지 않음)."""
        r, _ = self.e.get("/static/app.js")
        self.assertEqual(r.getheader("Cache-Control"), "no-cache")
        self.assertTrue(r.getheader("ETag"))
        r, _ = self.e.get("/static/assets/fonts/F.subset.woff2")
        self.assertEqual(r.getheader("Cache-Control"), "max-age=3600")
        etag = r.getheader("ETag")
        c = http.client.HTTPConnection("127.0.0.1", self.e.port, timeout=5)
        c.putrequest("GET", "/static/assets/fonts/F.subset.woff2", skip_host=True, skip_accept_encoding=True)
        c.putheader("Host", f"127.0.0.1:{self.e.port}")
        c.putheader("If-None-Match", etag)
        c.endheaders()
        r2 = c.getresponse()
        self.assertEqual((r2.status, r2.read()), (304, b""))
        c.close()

    def test_real_static_links_resolve(self):
        """index.html 이 가리키는 /static/ 파일과 CSS 의 상대 url() 이 실제 폴더(dashboard/, css/)에 있고 서버 이름 규칙을 통과한다."""
        import re
        root, css_dir = ds.STATIC_DIR, ds.CSS_DIR
        self.assertEqual(css_dir, Path(__file__).resolve().parents[2] / "css")   # 저장소의 와스크 CSS 원천을 읽는다
        html = (root / "index.html").read_text(encoding="utf-8")
        sheets = re.findall(r'<link rel="stylesheet" href="/static/([^"]+)">', html)
        self.assertEqual(sheets, ["fonts.css", "wow.css", "dashboard.css", "dashboard-providers.css", "dashboard-playground.css", "dashboard-usage.css", "faction-horde.css"])
        self.assertEqual(list(root.glob("*.css")), [], "dashboard/ 에 CSS 사본을 두지 않는다(원천은 css/)")
        refs = set(re.findall(r"/static/([A-Za-z0-9_./-]+)", html))
        for f in sheets:  # CSS 안의 상대 url() 은 /static/ 기준으로 풀린다
            text = (css_dir / f).read_text(encoding="utf-8")
            refs.update(u for u in re.findall(r'url\("([^"]+)"\)', text) if not u.startswith("data:"))
        self.assertTrue(any(r.startswith("assets/") for r in refs))
        for name in sorted(refs):
            sub, _, base = name.rpartition("/")
            self.assertTrue(ds._STATIC_NAME.match(base), name)
            self.assertIn(sub, ("", "assets", "assets/fonts"), name)
            here = css_dir if (sub or name.endswith(".css")) else root
            self.assertTrue((here / name).is_file(), name)
            self.assertIn(Path(name).suffix, ds.CTYPES, name)
        for f in sheets:  # 외부 주소·@import 금지(오프라인, CSP style-src 'self')
            text = re.sub(r"/\*.*?\*/", "", (css_dir / f).read_text(encoding="utf-8"), flags=re.S)   # 주석의 출처 표기는 제외
            self.assertNotRegex(text, r"https?://")
            self.assertNotIn("@import", text)
            self.assertNotIn("/static/", text)   # 상대 경로만(랜딩도 같은 파일을 쓴다)
        css = (css_dir / "fonts.css").read_text(encoding="utf-8")
        self.assertIn("@font-face", css)
        self.assertEqual(len(re.findall(r"font-display:\s*swap", css)), len(re.findall(r"@font-face", css)))
        root = css_dir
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
            e.frame("Q", **Q, qid=f"{QC}-001", slot="1")
            e.settle()
            c = SSE(e.port)
            txt = c.read_until(lambda t: "event: state" in t)
            self.assertIn("text/event-stream", txt.split("\r\n\r\n")[0])
            self.assertIn("Cache-Control: no-cache", txt.split("\r\n\r\n")[0])
            evs = c.events()
            self.assertEqual(evs[0][0], "query")  # 연결 직후 스냅샷
            self.assertEqual(evs[0][1]["qid"], "K7R4XQ-001")
            self.assertEqual(evs[-1][0], "state")
            e.frame("Q", **{**Q, "intent": "ask"}, text=SECRET, zone=ZONE, quests=QUEST, qid=f"{QC}-002", slot="13")
            e.svc.poll_once()
            c.read_until(lambda t: "event: answer" in t, timeout=5)
            evs = c.events()
            kinds = [k for k, _ in evs]
            for k in ("query", "stage", "answer", "log"):
                self.assertIn(k, kinds)
            st = [d for k, d in evs if k == "query" and d["qid"] == "K7R4XQ-002"]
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
            e.frame("Q", **{**Q, "intent": "ask"}, text=SECRET, qid=f"{QC}-001", slot="1")
            e.settle()
            self.assertFalse(list(e.tmp.glob("**/history.jsonl")))
            self.assertIsNone(e.svc.history_path)
        finally:
            e.close()
        e = Env(history=True)
        try:
            e.frame("Q", **{**Q, "intent": "ask"}, text=SECRET, qid=f"{QC}-001", slot="1")
            e.settle()
            rows = [json.loads(x) for x in (e.tmp / "history.jsonl").read_text(encoding="utf-8").splitlines()]
            self.assertEqual(rows[0]["question"], SECRET)
            self.assertIn("report", rows[0])
        finally:
            e.close()


class DashboardTextTest(unittest.TestCase):
    """화면 문구: 용어집, 메모리 카테고리 한국어 매핑, 영어 키 노출 금지."""

    @classmethod
    def setUpClass(cls):
        cls.root = ds.STATIC_DIR
        cls.js = (cls.root / "app.js").read_text(encoding="utf-8")
        cls.html = (cls.root / "index.html").read_text(encoding="utf-8")
        cls.css = (ds.CSS_DIR / "wow.css").read_text(encoding="utf-8") + (ds.CSS_DIR / "dashboard.css").read_text(encoding="utf-8")
        cls.readme = (cls.root / "README.md").read_text(encoding="utf-8")
        cls.pjs = ((cls.root / "providers.js").read_text(encoding="utf-8") + (ds.CSS_DIR / "dashboard-providers.css").read_text(encoding="utf-8")
                   + (cls.root / "playground.js").read_text(encoding="utf-8") + (ds.CSS_DIR / "dashboard-playground.css").read_text(encoding="utf-8"))

    def test_glossary_terms_are_on_screen(self):
        import re
        sec = self.readme.split("## 용어집", 1)[1].split("\n## ", 1)[0]
        rows = [l for l in sec.splitlines() if l.startswith("| ") and not l.startswith("| ---") and not l.startswith("| 개념")]
        self.assertGreater(len(rows), 20)
        hay = self.js + self.html + self.css + self.pjs
        for row in rows:
            cells = [c.strip() for c in row.strip("|").split("|")]
            for term in re.findall(r"`([^`]+)`", cells[2]):
                if term in ("CAT_NAME", "CAT_DESC") or term.startswith("앱 상단"):
                    continue
                self.assertIn(term, hay, f"용어집 화면 표기가 화면 코드에 없음: {term} ({cells[0]})")

    def test_memory_category_names_cover_backend(self):
        import re
        import wask.profiles as pf
        def keys(block):
            m = re.search(r"const %s = \{(.*?)\n  \};" % block, self.js, re.S)
            self.assertIsNotNone(m, block)
            return set(re.findall(r"^\s*(?:[a-z_]+: '[^']*',?\s*)*", m.group(1), re.M)) and set(re.findall(r"([a-z_0-9]+): '", m.group(1)))
        names, descs = keys("CAT_NAME"), keys("CAT_DESC")
        want = set(pf.CATEGORIES)
        self.assertEqual(want - names, set(), "CAT_NAME 에 없는 카테고리 키")
        self.assertEqual(want - descs, set(), "CAT_DESC 에 없는 카테고리 키")
        m = re.search(r"const FIELD_NAME = \{(.*?)\n  \};", self.js, re.S)
        fields = set(re.findall(r"([A-Za-z_0-9]+): '", m.group(1)))
        need = {f for cat in pf._SCHEMA.values() for (f, _t, _r) in cat}
        self.assertEqual(need - fields, set(), "FIELD_NAME 에 없는 필드 키")

    def test_no_internal_keys_as_labels(self):
        """이름 사전의 값은 모두 한국어이고, 모르는 키는 `자료 종류(키)` 처럼 설명을 붙여 보인다."""
        import re
        for name in ("CAT_NAME", "CAT_DESC", "TOOL", "POI_SRC", "STAGE", "INTENT", "TIER", "LEVEL"):
            m = re.search(r"const %s = \{(.*?)\};" % name, self.js, re.S)
            self.assertIsNotNone(m, name)
            vals = re.findall(r":\s*'([^']+)'", m.group(1))
            self.assertTrue(vals, name)
            for v in vals:
                self.assertRegex(v, "[가-힣]", f"{name} 값에 한국어가 없음: {v}")
        for term in ("quest_pois", "자료 종류(", "상태 미상(", "질문 유형 미상(", "(내부 키:", "출처 미상("):
            self.assertIn(term, self.js)


class ProvidersViewTest(unittest.TestCase):
    """모델 선택 보기(docs/36e 5절): 등록부, 가드, 상태·오류 문구 범위, 목업의 API 모양. 브라우저 없이 코드와 목업 함수로 본다."""

    @classmethod
    def setUpClass(cls):
        cls.root = ds.STATIC_DIR
        cls.app = (cls.root / "app.js").read_text(encoding="utf-8")
        cls.pjs = (cls.root / "providers.js").read_text(encoding="utf-8")
        cls.css = (ds.CSS_DIR / "dashboard-providers.css").read_text(encoding="utf-8")
        cls.html = (cls.root / "index.html").read_text(encoding="utf-8")
        sys.path.insert(0, str(cls.root))
        import dev_mock
        cls.mock = dev_mock

    @classmethod
    def tearDownClass(cls):
        sys.path.remove(str(cls.root))

    def test_new_files_follow_the_csp_rules(self):
        """HTML 문자열 삽입, 문자열 코드 실행, 인라인 스타일, 외부 주소가 없다. 화면 글에 `칩` 이 없다(버튼으로 쓴다)."""
        import re
        for name, text in (("providers.js", self.pjs), ("dashboard-providers.css", self.css)):
            for bad in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function", "setAttribute('style'", ".style.", "cssText"):
                self.assertNotIn(bad, text, f"{name}: {bad}")
            self.assertNotIn("칩", text, name)
            self.assertIsNone(re.search(r"https?://", text), name)
            self.assertNotIn("@import", text)
        self.assertNotIn("<style", self.pjs)
        self.assertNotIn("칩", self.app.split("ERRORS", 1)[1][:2500])

    def test_model_and_depth_controls_only_in_dev_mode(self):
        """개발 모드가 꺼지면 모델 단계·추론 깊이 컨트롤은 그리지 않고 지금 적용되는 값만 읽기 전용으로 보인다. 경로 선택·로그인 컨트롤은 그대로다."""
        js = self.pjs
        self.assertIn("const devOn = () => !!(window.WaskDash.dev && window.WaskDash.dev.isOn());", js)
        effort = js.split("function effortRow(r) {", 1)[1].split("function modelRow(r)", 1)[0]
        self.assertTrue(effort.lstrip().startswith("if (!devOn()) return null;"))
        model = js.split("function modelRow(r) {", 1)[1].split("function gateLine(r)", 1)[0]
        self.assertLess(model.index("if (!devOn()) return appliedRow(r);"), model.index("type: 'radio'"))             # 라디오를 만들기 전에 끝난다
        self.assertNotIn("type: 'radio'", js.split("function appliedRow(r)", 1)[1].split("function effortRow(r)", 1)[0])
        self.assertIn("'data-applied': r.id", js)
        # 꺼짐에서는 화면에서 고른 값(P.pick, P.pickEffort)을 무시하고 서비스가 기억한 값을 쓴다
        self.assertIn("devOn() && Object.prototype.hasOwnProperty.call(P.pick, r.id)", js)
        self.assertIn("devOn() && Object.prototype.hasOwnProperty.call(P.pickEffort, r.id)", js)
        self.assertIn("window.WaskDash.dev.subscribe(", js)
        self.assertIn("const sig = JSON.stringify([devOn(), P.data,", js)                 # 전환하면 조용한 다시 그리기도 서명이 달라 실제로 다시 그린다
        # 경로 선택(라디오)과 로그인 버튼은 개발 모드와 무관하다
        self.assertNotIn("devOn", js.split("function useRadio(r, active)", 1)[1].split("function loginButton(r)", 1)[0])
        pg = (ds.STATIC_DIR / "playground.js").read_text(encoding="utf-8")
        self.assertIn("e.modelPick.hidden = !dev;", pg)
        self.assertIn("e.effortPick.hidden = !(dev && hasEffort);", pg)
        self.assertIn("devMode: devOn()", pg)
        self.assertNotIn("pg-route", pg.split("e.modelPick.hidden", 1)[1].split("e.effortPick.hidden", 1)[0])

    def test_mock_providers_carry_resolved_values_for_the_read_only_line(self):
        r = self.mock._mock_resolve("codex.cli", "light")
        self.assertEqual(r.label, "예시 모델 (light)")

    def test_registry_guard_and_wiring(self):
        self.assertIn("window.WaskDash = Object.freeze({ registerView, writeFetch, onSse, dev: DEV })", self.app)
        self.assertIn("window.WaskDash.registerView('providers'", self.pjs)
        self.assertIn("['providers', '모델 선택']", self.app)
        self.assertIn("providers: '모델 선택'", self.app)
        self.assertIn("providers: () => {}", self.app)                       # mark() 가 던지지 않는다
        self.assertIn('<script src="/static/providers.js" defer></script>', self.html)
        self.assertLess(self.html.index("/static/app.js"), self.html.index("/static/providers.js"))   # 등록부가 먼저
        self.assertLess(self.html.index("/static/usage.js"), self.html.index("/static/providers.js"))   # 사용량 읽기가 보기보다 먼저
        self.assertEqual(self.html.count("<script"), 4)                      # app.js, usage.js, providers.js, playground.js
        # 쓰기는 P5a 의 writeFetch 로만(fetch 직접 POST 없음)
        self.assertEqual(self.pjs.count("fetch("), 1)                       # 직접 fetch 는 읽기(jget) 하나뿐
        self.assertIn("window.WaskDash.writeFetch(url, {", self.pjs)
        self.assertIn("SETUP_LATER_KEY = 'wowf-setup-later'", self.app)
        self.assertIn("SETUP_LATER_KEY = 'wowf-setup-later'", self.pjs)
        # 가드: 모델 선택 보기와 새 창 보기에서는 보내지 않고, /api/providers 실패는 건너뛴다
        guard = self.app.split("async function guardSetup()", 1)[1].split("async function bootstrap()", 1)[0]
        self.assertIn("VIEW === 'providers' || window.opener", guard)
        self.assertIn("ok: r.ok", guard)                                       # 실패 응답은 판정 쪽(guardTarget)이 건너뛴다
        self.assertIn("location.replace(", guard)

    def test_every_status_state_badge_and_error_code_has_screen_text(self):
        import re
        import wask.connect.errors as er
        import wask.connect.routes as ro
        import wask.connect.status as stt
        state_text = self.pjs.split("function stateText(r)", 1)[1].split("// ----", 1)[0]
        for state in stt.STATES + ("rate_limited",):
            self.assertIn(f"case '{state}'", state_text, state)
        for b in (ro.BADGE_EXPERIMENTAL, ro.BADGE_RECOMMENDED, ro.BADGE_ACTIVE):
            self.assertIn(f"{b}: [", self.pjs, b)
        self.assertNotIn("unverified", self.pjs.split("const BADGE = {", 1)[1].split("};", 1)[0])    # 확인 전 배지는 없다
        errors = self.app.split("const ERRORS = [", 1)[1].split("];", 1)[0]
        for code in er.QUERY_KINDS + er.LOGIN_KINDS:
            self.assertIn(f"['{code}',", errors, code)
        self.assertLess(errors.index("['login_timeout'"), errors.index("['timeout'"))   # 부분 일치에서 짧은 코드가 먼저 걸리지 않는다
        for code in ("rev_conflict", "not_eligible", "policy_blocked", "invalid", "not_installed", "login_in_progress", "unknown_route",
                     "version_mismatch", "bad_state", "bad_code"):
            self.assertIn(f"{code}:", self.pjs.split("const API_ERR = {", 1)[1].split("};", 1)[0], code)
        reasons = self.pjs.split("const REASON = {", 1)[1].split("};", 1)[0]
        for reason in ("no_selection", "notice_required", "not_installed", "version_unsupported", "policy_blocked", "logged_out", "expired"):
            self.assertIn(f"{reason}:", reasons, reason)
            self.assertIn(f"{reason}:", self.app.split("const SETUP_REASON = {", 1)[1].split("};", 1)[0], reason)

    def test_screen_text_has_no_secret_fields(self):
        """토큰·승인 코드·계정 정보를 그리는 곳이 없다: 코드 입력은 password 칸이고, API 응답의 허용 필드만 읽는다."""
        self.assertIn("type: 'password'", self.pjs)
        for bad in ("access_token", "refresh_token", "email", "account", "organization", "localStorage", "console.log"):
            self.assertNotIn(bad, self.pjs, bad)

    def test_mock_matches_the_api_contract(self):
        m = self.mock
        views = {}
        for sc in ("first", "ready", "oauth", "allok"):
            m.prov_reset(sc)
            v = m.prov_view()
            views[sc] = v
            self.assertEqual(set(v), {"schema", "rev", "selection", "ready", "setup", "routes", "notices", "tiers_ignored"})
            want = ["claude.oauth", "claude.cli", "gemini.agy", "codex.cli", "openai.siwc"]               # 사용자 지시 순서
            self.assertEqual([r["id"] for r in v["routes"]], want if sc in ("oauth", "allok") else want[1:])   # 숨긴 경로는 어댑터가 있는 시나리오에서만
            for r in v["routes"]:
                self.assertEqual(set(r), {"id", "provider", "label", "auth", "policy", "selectable", "badges", "status", "gate", "models", "model", "efforts", "effort", "login", "notice"})
                self.assertEqual(set(r["status"]), {"state", "version", "expires_at", "checked_at", "env_keys", "reason", "message", "notes"})
        self.assertEqual(views["first"]["setup"], {"needed": True, "reason": "no_selection"})
        self.assertEqual(views["ready"]["setup"], {"needed": False, "reason": None})
        self.assertEqual(views["oauth"]["setup"], {"needed": False, "reason": None})
        m.prov_reset("ready", {"set": ["claude.cli:expired"]})
        self.assertEqual(m.prov_connect(), {"route": "claude.cli", "ready": False, "reason": "expired"})

    def test_mock_efforts_follow_the_api_shape_and_select_validates_them(self):
        m = self.mock
        m.prov_reset("allok")
        by = {r["id"]: r for r in m.prov_view()["routes"]}
        self.assertEqual([e["id"] for e in by["codex.cli"]["efforts"]], ["default", "low", "medium", "high", "xhigh"])
        self.assertEqual(set(by["codex.cli"]["efforts"][0]), {"id", "label", "default", "resolved"})
        self.assertEqual([e["id"] for e in by["claude.cli"]["efforts"]], ["default", "low", "medium", "high", "xhigh"])
        self.assertEqual(by["claude.oauth"]["efforts"], [])                                                # 깊이 축이 없는 경로
        self.assertEqual(by["codex.cli"]["effort"], "default")
        rev = m.prov_view()["rev"]
        code, res = m.prov_post("/api/providers/select", {"route": "claude.cli", "model": "default", "effort": "max", "rev": rev})
        self.assertEqual((code, res["error"]), (422, "invalid"))
        code, res = m.prov_post("/api/providers/select", {"route": "claude.cli", "model": "default", "rev": rev})                   # 깊이를 주지 않으면 기억된 값
        self.assertEqual((code, res["selection"]), (200, {"route": "claude.cli", "model": "default", "effort": "default"}))
        code, res = m.prov_post("/api/providers/select", {"route": "claude.cli", "model": "high", "effort": "xhigh", "rev": rev + 1})
        self.assertEqual((code, res["selection"]), (200, {"route": "claude.cli", "model": "high", "effort": "xhigh"}))

    def test_mock_selectable_follows_link_state(self):
        """목업의 selectable 도 서비스 규칙(어댑터 있음, 매니페스트 허용, 연동 상태)과 같다."""
        m = self.mock
        m.prov_reset("first", {"adapter": ["1"]})
        got = {r["id"]: (r["status"]["state"], r["selectable"]) for r in m.prov_view()["routes"]}
        for rid, (state, sel) in got.items():
            self.assertEqual(sel, state in ("logged_in", "expiring", "rate_limited"), (rid, state))
        self.assertTrue(any(sel for _, sel in got.values()) and not all(sel for _, sel in got.values()))
        m.prov_reset("allok")
        rows = m.prov_view()["routes"]
        self.assertTrue(all(r["selectable"] for r in rows if r["status"]["state"] != "unavailable"))
        self.assertEqual([r["id"] for r in rows if r["status"]["state"] == "unavailable"], [])           # 어댑터가 없는 경로는 목록에서 빠져 있다(claude.oauth)

    def test_gate_line_speaks_only_for_policy_refusals(self):
        """안내 줄(gateLine)은 Gate 거부(gate.passed=false)일 때만 보인다. 연동 전 이유는 pickState 의 why 가 말한다."""
        body = self.pjs.split("function gateLine(r) {", 1)[1].split("function urlHint", 1)[0]
        self.assertIn("if (g.passed === false)", body)
        self.assertNotIn("selectable", body)
        self.assertNotIn("unverified", body)

    def test_mock_oauth_adapter_missing_is_unavailable(self):
        """어댑터가 없는 빌드: claude.oauth 는 목록에 없고 쓰기는 모두 409. adapter=1 이면 목록에 올라와 이전 흐름(로그아웃 상태)이다."""
        m = self.mock
        card = lambda: next((r for r in m.prov_view()["routes"] if r["id"] == "claude.oauth"), None)       # noqa: E731
        for sc in ("first", "ready"):
            m.prov_reset(sc)
            self.assertIsNone(card())
            rev = m.prov_view()["rev"]
            for path, body in (("/api/providers/select", {"route": "claude.oauth", "model": "light", "rev": rev}),
                               ("/api/providers/claude.oauth/login", {}), ("/api/providers/claude.oauth/check", {}), ("/api/providers/claude.oauth/logout", {})):
                code, res = m.prov_post(path, body)
                self.assertEqual((code, res["error"]), (409, "adapter_missing"), path)
        for sc in ("oauth", "allok"):
            m.prov_reset(sc)
            self.assertEqual(card()["status"]["state"], "logged_in")
        m.prov_reset("first", {"adapter": ["1"]})
        self.assertEqual(card()["status"]["state"], "logged_out")
        m.prov_reset("ready", {"adapter": ["0"]})
        self.assertIsNone(card())

    def test_mock_write_flow_follows_the_documented_errors(self):
        m = self.mock
        m.prov_reset("first", {"adapter": ["1"]})
        rev = m.prov_view()["rev"]
        code, body = m.prov_post("/api/providers/select", {"route": "claude.oauth", "model": "light", "rev": rev})
        self.assertEqual((code, body["error"], body["group"]), (409, "notice_required", "notice"))
        self.assertEqual(m.prov_post("/api/providers/claude.oauth/ack", {"group": "notice", "version": "old"})[0], 422)
        self.assertEqual(m.prov_post("/api/providers/claude.oauth/ack", {"group": "notice", "version": body["version"]})[0], 200)
        rev = m.prov_view()["rev"]
        self.assertEqual(m.prov_post("/api/providers/select", {"route": "claude.oauth", "model": "light", "rev": rev - 1})[1]["error"], "rev_conflict")
        self.assertEqual(m.prov_post("/api/providers/select", {"route": "gemini.agy", "model": "default", "rev": rev})[1]["error"], "notice_required")   # 전송 고지 확인 전
        self.assertEqual(m.prov_post("/api/providers/select", {"route": "claude.oauth", "model": "nope", "rev": rev})[0], 422)
        code, body = m.prov_post("/api/providers/select", {"route": "claude.oauth", "model": "light", "rev": rev})
        self.assertEqual((code, body["selection"]["route"]), (200, "claude.oauth"))
        self.assertEqual(m.prov_view()["setup"], {"needed": True, "reason": "logged_out"})     # 로그인이 남았다
        code, body = m.prov_post("/api/providers/claude.cli/login", {})                  # claude 로그인은 웹(창 없는 자식)
        self.assertEqual((code, body["kind"], body["receive"]), (202, "browser", "loopback"))
        code, body = m.prov_post("/api/providers/gemini.agy/login", {})                  # agy 기본 로그인은 자동(ACP): 주소·코드 칸 없음
        self.assertEqual((code, body["kind"], body["receive"], body["url"]), (202, "browser", "acp", None))
        m.prov_post(f"/api/providers/gemini.agy/login/{body['login_id']}/cancel", {})
        code, body = m.prov_post("/api/providers/gemini.agy/login", {"mode": "code"})    # 보조: 창 없는 로그인 + 승인 코드 붙여 넣기
        self.assertEqual((code, body["kind"], body["receive"]), (202, "browser", "paste"))
        self.assertTrue(body["url"].startswith("https://accounts.google.com/"))

    def test_mock_agy_paste_login_flow(self):
        m = self.mock
        for code_text, want, err in (("4/0Agood", "succeeded", None), ("bad", "failed", "invalid_code"), ("tokenfail", "failed", "token_exchange_failed")):
            with self.subTest(code_text):
                m.prov_reset("ready")
                body = m.prov_post("/api/providers/gemini.agy/login", {"mode": "code"})[1]
                lid = body["login_id"]
                self.assertEqual(m.prov_login_state("gemini.agy", lid)[1]["state"], "awaiting_code")
                self.assertEqual(m.prov_post(f"/api/providers/gemini.agy/login/{lid}/code", {"code": code_text}), (200, {"schema": 1, "state": "exchanging"}))
                m.PROV["logins"][lid]["t0"] -= 5
                st = m.prov_login_state("gemini.agy", lid)[1]
                self.assertEqual((st["state"], st.get("error_code")), (want, err))
                self.assertEqual(next(r for r in m.prov_view()["routes"] if r["id"] == "gemini.agy")["status"]["state"] == "logged_in", want == "succeeded")
        m.prov_reset("ready", {"agyurl": ["0"]})                                          # CLI 가 주소를 내지 않는 경우(화면은 수동 로그인 안내)
        body = m.prov_post("/api/providers/gemini.agy/login", {"mode": "code"})[1]
        self.assertNotIn("url", body)
        self.assertNotIn("url", m.prov_login_state("gemini.agy", body["login_id"])[1])

    def test_mock_agy_auto_login_outcomes(self):
        """agy 기본 로그인(자동, receive=acp): 3초 뒤 시나리오 `agy` 값대로 끝난다. 주소는 시작·진행 응답 어디에도 없다. 방식 이름은 agy 의 code 만 받는다."""
        m = self.mock
        for agy, want, err in (("ok", "succeeded", None), ("unsupported", "failed", "acp_unsupported"), ("fail", "failed", "auth_failed"),
                               ("denied", "failed", "cancelled"), ("timeout", "timeout", None), ("hold", "awaiting_browser", None)):
            with self.subTest(agy):
                m.prov_reset("ready", {"agy": [agy], "agyurl": ["1"]})
                code, body = m.prov_post("/api/providers/gemini.agy/login", {})
                self.assertEqual((code, body["receive"], body["url"]), (202, "acp", None))
                lid = body["login_id"]
                self.assertEqual(m.prov_login_state("gemini.agy", lid)[1], {"schema": 1, "state": "awaiting_browser"})
                m.PROV["logins"][lid]["t0"] -= 5
                st = m.prov_login_state("gemini.agy", lid)[1]
                self.assertEqual((st["state"], st.get("error_code")), (want, err))
                self.assertNotIn("url", st)
                self.assertEqual(next(r for r in m.prov_view()["routes"] if r["id"] == "gemini.agy")["status"]["state"] == "logged_in", want == "succeeded")
                self.assertEqual(m.prov_post(f"/api/providers/gemini.agy/login/{lid}/code", {"code": "4/0Agood"})[1]["error"], "bad_state")
        m.prov_reset("ready")
        self.assertEqual(m.prov_post("/api/providers/gemini.agy/login", {"mode": "x"})[0], 422)
        self.assertEqual(m.prov_post("/api/providers/claude.cli/login", {"mode": "code"})[0], 422)

    def test_mock_login_url_and_web_options(self):
        m = self.mock
        m.prov_reset("allok", {"url": ["1"]})
        code, body = m.prov_post("/api/providers/codex.cli/login", {})      # codex·claude 는 웹 로그인(kind=browser)
        self.assertEqual((code, body["kind"], body["url"].startswith("https://")), (202, "browser", True))
        self.assertTrue(body["login_id"])
        self.assertTrue(m.prov_login_state("codex.cli", body["login_id"])[1]["url"].startswith("https://"))   # 진행 응답에도 주소가 있다
        self.assertEqual(m.prov_view()["routes"][3]["status"]["state"], "logged_in")        # 웹 로그인은 상태를 logging_in 으로 바꾸지 않는다
        m.prov_reset("allok", {"url": ["1"]})
        code, body = m.prov_post("/api/providers/claude.cli/login", {})
        self.assertEqual((code, body["kind"], body["url"].startswith("https://")), (202, "browser", True))
        self.assertEqual(m.prov_post("/api/providers/claude.cli/logout", {}), (200, {"schema": 1, "kind": "cli"}))      # 창 없이 직접 로그아웃
        self.assertEqual(m.prov_view()["routes"][1]["status"]["state"], "logged_out")
        m.prov_reset("allok", {"urlkind": ["http"]})
        self.assertTrue(m.prov_post("/api/providers/codex.cli/login", {})[1]["url"].startswith("http://"))
        m.prov_reset("allok")
        body = m.prov_post("/api/providers/codex.cli/login", {})[1]
        self.assertNotIn("url", body)
        self.assertNotIn("url", m.prov_login_state("codex.cli", body["login_id"])[1])
        m.prov_reset("allok")
        self.assertEqual(m.prov_post("/api/providers/codex.cli/logout", {})[0], 202)      # codex 로그아웃은 터미널
        self.assertEqual(m.prov_view()["routes"][3]["status"]["state"], "logged_out")
        code, body = m.prov_post("/api/providers/gemini.agy/logout", {})                  # agy 는 로그아웃 하위 명령이 없다(대화형 /logout 뿐)
        self.assertEqual((code, body["error"]), (501, "not_implemented"))

    def test_mock_not_installed_check_and_install_after(self):
        """설치 안 됨 경로: 로그인·연결 확인이 409 not_installed. install_after 를 주면 그 뒤 연결 확인이 설치를 확인하고(logged_out) 로그인이 열린다."""
        m = self.mock
        m.prov_reset("first")
        for act in ("login", "check"):
            code, body = m.prov_post(f"/api/providers/codex.cli/{act}", {})
            self.assertEqual((code, body["error"]), (409, "not_installed"), act)
        m.prov_reset("first", {"install_after": ["0"]})
        self.assertEqual(m.prov_post("/api/providers/codex.cli/login", {})[1]["error"], "not_installed")   # 연결 확인 전의 로그인은 캐시 상태로 거절
        code, body = m.prov_post("/api/providers/codex.cli/check", {})
        self.assertEqual((code, body["status"]["state"]), (200, "logged_out"))
        code, body = m.prov_post("/api/providers/codex.cli/login", {})
        self.assertEqual((code, body["kind"]), (202, "browser"))
        m.prov_reset("ready")
        m.prov_post("/api/providers/gemini.agy/login", {})
        self.assertEqual(next(r for r in m.prov_view()["routes"] if r["id"] == "gemini.agy")["status"]["state"], "unknown")   # 상태 명령이 없는 경로는 터미널을 열어도 확인 안 됨으로 남는다(logging_in 을 두지 않는다)
        self.assertEqual(m.prov_post("/api/providers/gemini.agy/check", {})[1]["status"]["state"], "logged_in")     # 사용자의 `연결 확인` 이 상태를 정한다
        m.prov_reset("ready")
        m.prov_post("/api/providers/claude.cli/login", {})
        self.assertEqual(next(r for r in m.prov_view()["routes"] if r["id"] == "claude.cli")["status"]["state"], "logged_in")      # 웹 로그인은 상태를 logging_in 으로 바꾸지 않는다(login_state 로 진행을 본다)


class ViewRegistryNodeTests(unittest.TestCase):
    """app.js·providers.js 의 `@pure-start` 구간(첫 실행 가드 판정, 보기 등록부, 쓰기 요청, 안내 확인 규칙)을 node 로 실행해 동작을 단언한다.
    node 가 없으면 건너뜀(ThemeLogicNodeTests 와 같은 관례). 호출 자리(start() 에서 guardSetup, renderTopbar 에서 배지)는 문자열로만 확인한다."""

    @classmethod
    def setUpClass(cls):
        import re
        import shutil as _sh
        cls.node = _sh.which("node")
        cls.app = (ds.STATIC_DIR / "app.js").read_text(encoding="utf-8")
        cls.pjs = (ds.STATIC_DIR / "providers.js").read_text(encoding="utf-8")
        pat = r"// @pure-start (\w+)[^\n]*\n(.*?)// @pure-end \1"
        cls.blocks = {m.group(1): m.group(2) for m in re.finditer(pat, cls.app, re.S)}
        cls.pblocks = {m.group(1): m.group(2) for m in re.finditer(pat, cls.pjs, re.S)}

    def _run(self, names, body):
        """names: 이어 붙일 구간 이름(app.js 의 것은 그대로, providers.js 의 것은 'p:이름'). body: async 함수 본문(return 값을 JSON 으로 받는다)."""
        import subprocess
        if not self.node:
            self.skipTest("node 없음")
        code = "\n".join(self.pblocks[n[2:]] if n.startswith("p:") else self.blocks[n] for n in names)
        script = code + "\n(async () => {\n" + body + "\n})().then((v) => process.stdout.write(JSON.stringify(v)), (e) => { console.error(e); process.exit(1); });\n"
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "case.js"
            f.write_text(script, encoding="utf-8")
            r = subprocess.run([self.node, str(f)], cwd=d, capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_guard_decision(self):
        """첫 실행 가드: 준비 안 됨이면 모델 선택으로 보낸다. 모델 선택 보기·새 창·실패 응답·준비됨·같은 rev 의 `나중에` 는 보내지 않는다."""
        r = self._run(["guard"], """
          const base = { view: '', opener: false, ok: true, data: { rev: 7, setup: { needed: true, reason: 'no_selection' } }, later: null };
          const t = (o) => guardTarget({ ...base, ...o });
          return {
            go: t({}), back: t({ view: 'report' }), backEnc: t({ view: 'a b' }),
            providers: t({ view: 'providers' }), opener: t({ opener: true }), notOk: t({ ok: false }),
            ready: t({ data: { rev: 7, setup: { needed: false } } }), noSetup: t({ data: { rev: 7 } }), noData: t({ data: null }),
            laterSame: t({ later: '7' }), laterOld: t({ later: '6' }), laterEmpty: t({ later: '' }),
          };""")
        self.assertEqual(r["go"], "?view=providers&from=setup")
        self.assertEqual(r["back"], "?view=providers&from=setup&back=report")
        self.assertEqual(r["backEnc"], "?view=providers&from=setup&back=a%20b")
        for k in ("providers", "opener", "notOk", "ready", "noSetup", "noData", "laterSame"):
            self.assertIsNone(r[k], k)
        self.assertEqual(r["laterOld"], r["go"])      # 설정이 바뀌면(rev 가 다르면) 다시 안내한다
        self.assertEqual(r["laterEmpty"], r["go"])

    def test_onboard_model(self):
        """시작 안내 카드(docs/36e 5.2a): 연결된 모델이 하나도 없으면 보이고, 하나라도 연동되면 사라진다. 닫으면 숨고 `시작 안내 보기`(force)로 다시 연다."""
        r = self._run(["p:rows", "p:onboard"], """
          const row = (id, state) => ({ id, status: { state } });
          const D = (o) => ({ ready: false, selection: { route: null }, routes: [row('claude.cli', 'logged_out'), row('codex.cli', 'not_installed')], ...o });
          const m = (d, ui) => onboardModel(d, ui);
          const sum = (x) => ({ v: x.visible, linked: x.linked, now: x.now, done: x.steps.map((s) => s.done) });
          return {
            first: sum(m(D({}))),
            picked: sum(m(D({ selection: { route: 'claude.cli' } }))),
            linked: sum(m(D({ selection: { route: 'claude.cli' }, routes: [row('claude.cli', 'logged_in')], ready: true }))),
            expiring: m(D({ routes: [row('a.b', 'expiring')] })).linked,
            limited: m(D({ routes: [row('a.b', 'rate_limited')] })).linked,
            expired: m(D({ routes: [row('a.b', 'expired')] })).linked,
            unknown: m(D({ routes: [row('a.b', 'unknown')] })).linked,
            closed: m(D({}), { closed: true }).visible,
            force: m(D({ routes: [row('claude.cli', 'logged_in')], ready: true }), { force: true }).visible,
            forceClosed: m(D({}), { force: true, closed: true }).visible,
            noData: m(null, { force: true }).visible, noRoutes: sum(m({ ready: false })),
            texts: m(D({})).steps.map((s) => s.text),
          };""")
        self.assertEqual(r["first"], {"v": True, "linked": False, "now": 1, "done": [False, False, False]})
        self.assertEqual(r["picked"], {"v": True, "linked": False, "now": 2, "done": [True, False, False]})       # 고르기만 했고 로그인 전
        self.assertEqual(r["linked"], {"v": False, "linked": True, "now": 0, "done": [True, True, True]})        # 모델이 연결되면 저절로 사라진다
        self.assertTrue(r["expiring"] and r["limited"])           # 만료 임박·한도 도달은 연동된 상태
        self.assertFalse(r["expired"] or r["unknown"])            # 만료됨·확인 안 됨은 연결된 모델이 아니다
        self.assertFalse(r["closed"])                             # 사용자가 닫으면 숨는다
        self.assertTrue(r["force"])                               # `시작 안내 보기` 는 연결 뒤에도 연다
        self.assertTrue(r["forceClosed"])                         # force 가 closed 보다 앞선다
        self.assertFalse(r["noData"])                             # 데이터를 받기 전에는 보이지 않는다
        self.assertEqual(r["noRoutes"], {"v": True, "linked": False, "now": 1, "done": [False, False, False]})
        self.assertEqual(r["texts"], ["사용할 구독을 고르세요.", "로그인하세요.", "연결이 확인되면 게임에서 질문하세요."])

    def test_onboard_wiring_and_dev_mode_independence(self):
        """안내 카드의 배선: 닫기·다시 열기, 저장 키, 카드와 구독 선택·로그인은 개발 모드(devOn)에 매이지 않는다(모델 단계·깊이 컨트롤만 매인다)."""
        p = self.pjs
        self.assertIn("GUIDE_CLOSED_KEY = 'wowf-onboard-closed'", p)
        self.assertIn("'data-fk': 'guide-close'", p)
        self.assertIn("'data-fk': 'guide-open'", p)
        self.assertIn("text: '시작 안내 보기'", p)
        banner = p.split("function bannerEl()", 1)[1].split("function footEl()", 1)[0]
        self.assertIn("onboardModel(d, { closed: P.guideShut || guideClosed(), force: P.guideForce })", banner)
        self.assertLess(banner.index("guideEl(gm)"), banner.index("pv-lead"))          # 카드는 안내 줄 위
        self.assertIn("P.guideForce, P.guideShut", p.split("function render(quiet)", 1)[1].split("P.sig = sig", 1)[0])   # 다시 그리기 서명에 들어 있다
        self.assertNotIn("devOn", banner)                                                  # 카드를 보일지는 개발 모드와 무관
        guide_code = p.split("function guideClosed()", 1)[1].split("function bannerEl()", 1)[0]
        pure = self.pblocks["onboard"]
        for name, code in (("카드", guide_code), ("순수 구간", pure)):
            self.assertNotIn("devOn", code, name)
        for fn, nxt in (("useRadio(r, active)", "function loginButton"), ("loginButton(r)", "function ")):
            body = p.split("function " + fn, 1)[1].split(nxt, 1)[0]
            self.assertNotIn("devOn()", body, fn)                                          # 구독 라디오·로그인 버튼은 개발 모드와 무관
        for fn in ("modelRow(r)", "effortRow(r)"):
            self.assertIn("devOn()", p.split("function " + fn, 1)[1][:200], fn)           # 모델·깊이 컨트롤만 개발 모드가 정한다
        self.assertNotIn("모델 단계", guide_code)
        self.assertNotIn("추론 깊이", pure)
        css = (ds.CSS_DIR / "dashboard-providers.css").read_text(encoding="utf-8")
        for cls in (".pv-guide ", ".pv-guide-steps", ".pv-guide-step.pv-now", ".pv-guide-step.pv-done"):
            self.assertIn(cls, css, cls)

    def test_registry_register_mount_and_sse(self):
        r = self._run(["registry"], """
          const log = [];
          const panels = { a: { body: 'A' }, b: { body: 'B' } };
          let src = null;
          const reg = createRegistry({ panels: () => panels, src: () => src, attach: (s, n, f) => log.push(['attach', s, n, typeof f]), fail: (b) => log.push(['fail', b]) });
          reg.registerView('a', (b) => log.push(['mountA', b]));
          reg.registerView('a', (b) => log.push(['mountA2', b]));          // 같은 보기는 한 번만
          reg.registerView('b', () => { throw new Error('boom'); });          // 던져도 화면은 안 무너진다
          reg.registerView('late', (b) => log.push(['late', b]));             // 패널이 아직 없다
          reg.registerView('late', (b) => log.push(['lateDup', b]));          // 먼저 등록한 것이 이긴다
          reg.registerView(1, () => {}); reg.registerView('x', null);         // 잘못된 인자는 무시
          const before = log.slice();
          panels.late = { body: 'L' }; reg.mountAll(); reg.mountAll();
          const afterAll = log.slice(before.length);
          const sseLog = [];
          log.length = 0;
          reg.onSse('pg', () => {}); reg.onSse('pg2', () => {}); reg.onSse(5, () => {}); reg.onSse('bad', null);
          const noSrc = log.length;                                           // 연결 전에는 붙지 않는다
          reg.attachAll('S1'); const first = log.slice(); log.length = 0;
          reg.attachAll('S2'); const second = log.slice(); log.length = 0;    // 재연결: 새 연결에 다시 붙는다
          src = 'S3'; reg.onSse('pg3', () => {}); const live = log.slice();   // 연결 뒤 구독은 바로 붙는다
          return { before, afterAll, noSrc, first, second, live };""")
        self.assertEqual(r["before"], [["mountA", "A"], ["fail", "B"]])
        self.assertEqual(r["afterAll"], [["late", "L"]])
        self.assertEqual(r["noSrc"], 0)
        self.assertEqual(r["first"], [["attach", "S1", "pg", "function"], ["attach", "S1", "pg2", "function"]])
        self.assertEqual(r["second"], [["attach", "S2", "pg", "function"], ["attach", "S2", "pg2", "function"]])
        self.assertEqual(r["live"], [["attach", "S3", "pg3", "function"]])

    def test_write_fetch_works_without_init_and_retries_bad_token_once(self):
        r = self._run(["write"], """
          const calls = [];
          let tokens = 0;
          const res = (status, body) => ({ status, ok: status < 400, json: async () => body, clone() { return this; } });
          const mk = (script) => makeWriteFetch(async (url, init) => {
            calls.push([url, (init.headers || {})['X-Wowf-Token'] || null, init.method || null]);
            return script(url, init);
          });
          const csrfOk = () => res(200, { token: 'T' + (++tokens) });
          // 1) init 없이 부른다
          const w1 = mk((u) => (u === '/api/csrf' ? csrfOk() : res(200, {})));
          const r1 = await w1('/api/x');
          // 2) bad_token 403 -> 토큰을 다시 받아 한 번만 재시도
          calls.length = 0; tokens = 0;
          let n = 0;
          const w2 = mk((u) => (u === '/api/csrf' ? csrfOk() : (++n === 1 ? res(403, { error: 'bad_token' }) : res(200, {}))));
          const r2 = await w2('/api/y', { method: 'POST' });
          const c2 = calls.slice();
          // 3) 다른 403 은 재시도하지 않는다
          calls.length = 0; tokens = 0;
          const w3 = mk((u) => (u === '/api/csrf' ? csrfOk() : res(403, { error: 'origin' })));
          const r3 = await w3('/api/z', { method: 'POST' });
          return { s1: r1.status, s2: r2.status, c2, s3: r3.status, c3: calls.slice() };""")
        self.assertEqual(r["s1"], 200)
        self.assertEqual(r["s2"], 200)
        self.assertEqual(r["c2"], [["/api/csrf", None, None], ["/api/y", "T1", "POST"], ["/api/csrf", None, None], ["/api/y", "T2", "POST"]])
        self.assertEqual((r["s3"], len(r["c3"])), (403, 2))

    def test_ack_policy_by_intent(self):
        """선택은 확인 전 안내가 있으면 필요, 로그인은 위험 안내(notice)만 필요(전송 안내는 선택 때 받는다)."""
        r = self._run(["p:ackpolicy"], """
          const n = (group, acked) => ({ notice: { group, acked } });
          const out = {};
          for (const [k, rt] of Object.entries({ none: {}, risk: n('notice', false), riskAcked: n('notice', true), transfer: n('transfer', false), transferAcked: n('transfer', true) })) {
            out[k] = [needsAck(rt, 'select'), needsAck(rt, 'login')];
          }
          out.nul = needsAck(null, 'select');
          return out;""")
        self.assertEqual(r, {"none": [False, False], "risk": [True, True], "riskAcked": [False, False], "transfer": [True, False],
                             "transferAcked": [False, False], "nul": False})

    def test_call_sites_are_wired(self):
        """호출 자리는 문자열로만 본다: start() 가 가드를 부르고, 상단 띠가 배지를 그리고, 보기 파일이 안내 규칙을 쓴다."""
        import re
        start = self.app[self.app.index("  function start() {"):]
        self.assertRegex(start[:start.index("bootstrap();")], r"guardSetup\(\);")
        top = self.app[self.app.index("function renderTopbar()"):]
        self.assertIn("renderSetupBadge();", top[:top.index("\n  }\n")])
        self.assertIn("REG.attachAll(es);", self.app)
        self.assertIn("REG.mountAll();", self.app)
        self.assertRegex(self.app, r"guardTarget\(\{ view: VIEW, opener: !!window\.opener, ok: r\.ok, data, later \}\)")
        self.assertIn("needsAck(r, 'select') && !(await ensureAck(r))", self.pjs)
        self.assertIn("needsAck(r, 'login') && !(await ensureAck(r))", self.pjs)
        self.assertIn("window.WaskDash = Object.freeze({ registerView, writeFetch, onSse, dev: DEV });", self.app)
        # 행 그리기: 질문에 쓸 경로는 모든 행이 한 묶음인 라디오다. 연동 전·선택 불가 경로는 pickState 판정으로 꺼지고, 이미 고른 경로를 다시 누르는 것도 받는다(click)
        use = self.pjs.split("function useRadio(r, active)", 1)[1].split("function loginButton(r)", 1)[0]
        for frag in ("const ps = pickState(r);", "type: 'radio'", "name: 'pv-route'", "checked: active", "disabled: !!P.busy[r.id] || !ps.enabled",
                     "'aria-label': `${r.label} 질문에 사용`", "`pv-st-${r.id}`", "`pv-why-${r.id}`", "`pv-gate-${r.id}`", "'data-fk': `use:${r.id}`",
                     "on: { click: () => { if (!same) useRoute(r); } }"):
            self.assertIn(frag, use, frag)
        self.assertNotIn("change:", use)                                       # change 는 이미 고른 라디오를 다시 누를 때 오지 않는다
        row = self.pjs.split("function row(r)", 1)[1].split("// ------", 1)[0]
        for frag in ("useRadio(r, active)", "id: `pv-why-${r.id}`", "id: `pv-gate-${r.id}`", "loginButton(r)", "id: `pv-st-${r.id}`"):
            self.assertIn(frag, row, frag)
        self.assertIn("|| isUnavailable(r);", self.pjs.split("function modelRow(r)", 1)[1].split("return h('div', { class: 'pv-models', role: 'radiogroup'", 1)[0])
        self.assertIn("str(st.message) ||", self.pjs.split("function stateText(r)", 1)[1].split("// ----", 1)[0])

    def test_connected_states_and_pick_state(self):
        """연결됨(만료 포함)은 메뉴·로그인 버튼의 기준이고, 질문에 쓸 경로 라디오는 서비스가 준 selectable 만 본다. 서비스의 selectable 은
        연동이 끝난 경로(routes.LINKED_STATES, 만료 제외)만 참이고 화면의 isLinked 와 같은 집합이다. 꺼진 이유는 상태별 문구다."""
        from wask.connect import routes as croutes
        linked_py = sorted(croutes.LINKED_STATES)
        r = self._run(["p:rows"], """
          const SERVER_LINKED = __LINKED__;
          const R = (id, state, extra) => ({ id, label: id, selectable: SERVER_LINKED.includes(state), gate: { passed: true }, status: { state }, ...(extra || {}) });
          const all = ['logged_in', 'expiring', 'expired', 'rate_limited', 'logged_out', 'logging_in', 'unknown', 'not_installed', 'version_unsupported', 'policy_blocked', 'unavailable', 'weird'];
          const states = {}, picks = {};
          for (const s of all) { states[s] = isConnected(R('x', s)); picks[s] = pickState(R('x', s)); }
          return {
            states, picks, nullC: isConnected(null), nullP: pickState(null),
            gated: pickState(R('codex.cli', 'logged_in', { selectable: false })),
            gateFail: pickState(R('codex.cli', 'logged_in', { gate: { passed: false, reason: 'not_eligible' } })),
            noGate: pickState(R('codex.cli', 'logged_in', { gate: undefined })),
            noStatus: pickState({ id: 'a', selectable: true }),
            linkedButNotSelectable: pickState(R('a', 'logged_in', { selectable: false })),
            proto: pickState(R('a', 'constructor')).why,
            linked: all.filter((s) => isLinked(R('x', s))), linkedNull: isLinked(null),
          };""".replace("__LINKED__", json.dumps(linked_py)))
        self.assertEqual(sorted(r["linked"]), linked_py)                          # 화면 isLinked 와 서비스 LINKED_STATES 가 같은 집합
        self.assertEqual(r["states"], {"logged_in": True, "expiring": True, "expired": True, "rate_limited": True, "logged_out": False, "logging_in": False,
                                       "unknown": False, "not_installed": False, "version_unsupported": False, "policy_blocked": False, "unavailable": False,
                                       "weird": False})
        self.assertFalse(r["nullC"])
        self.assertEqual((r["linked"], r["linkedNull"]), (["logged_in", "expiring", "rate_limited"], False))
        on = {k for k, v in r["picks"].items() if v["enabled"]}
        self.assertEqual(on, {"logged_in", "expiring", "rate_limited"})          # 만료됨은 다시 로그인해야 고른다
        for k in on:
            self.assertEqual(r["picks"][k]["why"], "", k)
        self.assertEqual(r["picks"]["logged_out"]["why"], "로그인하면 질문에 쓸 수 있습니다.")
        self.assertEqual(r["picks"]["expired"]["why"], "다시 로그인하면 질문에 쓸 수 있습니다.")
        self.assertEqual(r["picks"]["logging_in"]["why"], "로그인을 마치면 질문에 쓸 수 있습니다.")
        self.assertEqual(r["picks"]["unknown"]["why"], "`연결 확인` 으로 로그인을 확인하면 질문에 쓸 수 있습니다.")
        self.assertEqual(r["picks"]["not_installed"]["why"], "CLI 를 설치하고 `연결 확인` 을 누르면 질문에 쓸 수 있습니다.")
        self.assertIn("업데이트", r["picks"]["version_unsupported"]["why"])
        self.assertEqual(r["picks"]["weird"]["why"], "`연결 확인` 으로 연결을 확인하면 질문에 쓸 수 있습니다.")   # 모르는 상태도 꺼지고 이유가 있다
        self.assertEqual(r["proto"], r["picks"]["weird"]["why"])                 # 객체 기본 속성 이름은 문구 표에 걸리지 않는다
        # 어댑터 없음·차단·정책 거부는 상태 줄과 안내 줄이 이유를 말하므로 why 가 비고, 로그인돼 있어도 꺼진다
        for k in ("unavailable", "policy_blocked"):
            self.assertEqual(r["picks"][k], {"enabled": False, "why": ""}, k)
        for k in ("gated", "gateFail", "nullP", "linkedButNotSelectable"):
            self.assertFalse(r[k]["enabled"], k)
        self.assertEqual((r["gated"]["why"], r["gateFail"]["why"], r["linkedButNotSelectable"]["why"]), ("", "", ""))
        self.assertTrue(r["noGate"]["enabled"])                                  # gate 필드가 없으면 selectable 만 본다
        self.assertTrue(r["noStatus"]["enabled"])                                # 켜짐은 서비스가 준 selectable 하나로 정한다

    def test_menu_model_and_keyboard_helpers(self):
        """`⋯` 메뉴는 재인증(로그인 호출)과 연결 해제(로그아웃 호출) 둘뿐이고 순서가 고정이다. 확인은 활성 경로를 해제할 때만. 키 이동은 순환한다."""
        r = self._run(["p:rows"], """
          const R = (id, state) => ({ id, status: { state } });
          const m = (id, state, active, flow) => menuModel(R(id, state), active, flow).map((i) => [i.id, i.label, i.danger, i.disabled, i.confirm]);
          return {
            ok: m('a', 'logged_in', 'b', false), active: m('a', 'logged_in', 'a', false), expired: m('a', 'expired', null, false),
            out: m('a', 'logged_out', 'a', false), gone: m('a', 'unavailable', null, false), flow: m('a', 'logged_in', null, true),
            nocli: m('a', 'not_installed', null, false), logging: m('a', 'logging_in', null, false), blockedState: m('a', 'policy_blocked', null, false),
            unk: m('a', 'unknown', null, false), unkActive: m('a', 'unknown', 'a', false), unkFlow: m('a', 'unknown', null, true),
            step: [stepIndex(0, 3, 'ArrowDown'), stepIndex(2, 3, 'ArrowDown'), stepIndex(0, 3, 'ArrowUp'), stepIndex(1, 3, 'Home'), stepIndex(0, 3, 'End'), stepIndex(0, 3, 'x'), stepIndex(0, 0, 'ArrowDown')],
            cyc: [cycleIndex(0, 3, false), cycleIndex(2, 3, false), cycleIndex(0, 3, true), cycleIndex(2, 3, true), cycleIndex(-1, 3, false), cycleIndex(-1, 3, true), cycleIndex(0, 0, false)],
          };""")
        self.assertEqual(r["ok"], [["reauth", "재인증", False, False, False], ["disconnect", "연결 해제", True, False, False]])
        self.assertEqual(r["active"][1], ["disconnect", "연결 해제", True, False, True])
        self.assertEqual(r["expired"], [["reauth", "재인증", False, False, False], ["disconnect", "연결 해제", True, False, False]])   # 만료됨도 해제할 수 있다
        self.assertEqual(r["out"], [["reauth", "로그인", False, False, False], ["disconnect", "연결 해제", True, True, True]])      # 연결 안 된 활성 경로는 로그인만
        self.assertEqual([x[3] for x in r["gone"]], [True, True])
        self.assertEqual([x[3] for x in r["flow"]], [True, False])
        self.assertEqual([x[3] for x in r["nocli"]], [True, True])
        self.assertEqual([x[3] for x in r["logging"]], [True, True])
        self.assertEqual([x[3] for x in r["blockedState"]], [True, True])
        # 상태가 확인 안 됨(상태 명령이 없는 agy): 로그인 정보가 있는지 모르므로 연결 해제를 막지 않는다. 활성 경로면 확인을 받는다
        self.assertEqual(r["unk"], [["reauth", "로그인", False, False, False], ["disconnect", "연결 해제", True, False, False]])
        self.assertEqual(r["unkActive"][1], ["disconnect", "연결 해제", True, False, True])
        self.assertEqual([x[3] for x in r["unkFlow"]], [True, False])
        self.assertEqual(r["step"], [1, 0, 2, 0, 2, None, None])
        self.assertEqual(r["cyc"], [1, 0, 2, 1, 0, 2, None])

    def test_menu_disconnect_off_for_route_without_logout(self):
        """서버가 로그아웃을 지원하지 않는 경로(gemini.agy, 501 not_implemented)는 연결 해제가 사유와 함께 꺼진다. 다른 경로는 그대로."""
        r = self._run(["p:rows"], """
          const R = (id, state) => ({ id, status: { state } });
          const d = (id, state, active) => { const i = menuModel(R(id, state), active, false)[1]; return [i.disabled, i.confirm, i.hint]; };
          return { agyUnk: d('gemini.agy', 'unknown', null), agyIn: d('gemini.agy', 'logged_in', 'gemini.agy'), agyOut: d('gemini.agy', 'logged_out', null),
                   agyReauth: menuModel(R('gemini.agy', 'logged_in'), null, false)[0].disabled,
                   codex: d('codex.cli', 'logged_in', null), cli: d('claude.cli', 'unknown', null), proto: d('constructor', 'logged_in', null) };""")
        hint = "Antigravity 는 와스크에서 로그아웃할 수 없습니다. agy 를 실행해 /logout 을 입력하세요."
        self.assertEqual(r["agyUnk"], [True, False, hint])
        self.assertEqual(r["agyIn"], [True, True, hint])           # 연결돼 있어도(로그인됨) 끈다
        self.assertEqual(r["agyOut"], [True, False, hint])
        self.assertFalse(r["agyReauth"])                           # 로그인(재인증)은 그대로 열려 있다
        self.assertEqual(r["codex"], [False, False, ""])           # codex 로그아웃은 터미널(`codex logout`)로 가능
        self.assertEqual(r["cli"], [False, False, ""])
        self.assertEqual(r["proto"], [False, False, ""])           # 객체 기본 속성 이름은 목록에 걸리지 않는다
        js = self.pjs
        self.assertIn("disabled: it.disabled", js)
        self.assertIn("pv-mi-note", js)
        self.assertIn("if (item.disabled) return;", js.split("async function disconnect(r)", 1)[1].split("const MENU_ACTIONS", 1)[0])
        logout = js.split("async function logout(r)", 1)[1].split("async function copyCommand", 1)[0]
        self.assertIn("errLine(res, LOGOUT_ERR)", logout)           # 로그아웃 문맥의 501 은 로그인용 문구를 쓰지 않는다
        self.assertIn("res.ok && b.kind === 'cli'", logout)          # 창 없이 로그아웃한 CLI 경로(claude)는 oauth 의 "보관한 로그인 정보를 지웠습니다" 문구를 쓰지 않는다
        self.assertNotIn("TERMINAL_LOGIN_NOTE", js)                    # agy 로그인은 터미널이 아니다(창 없는 로그인 + 승인 코드)
        for shown in ("Antigravity CLI 를 실행합니다", "Antigravity CLI(`agy`)를 설치하고", "이 Antigravity 는 자동 로그인을", "'gemini.agy': 'Antigravity 는 와스크에서 로그아웃할 수 없습니다."):
            self.assertIn(shown, js)                                   # 화면에 보이는 이름은 제품 이름 전체
        for gone in ("agy CLI 를 실행", "이 agy 는", "'gemini.agy': 'agy 는"):
            self.assertNotIn(gone, js)
        self.assertIn("'gemini.agy': '창 없는 로그인이 되지 않으면 터미널에서 `agy` 를 실행해 Google 계정으로 로그인한 뒤 `연결 확인` 버튼을 누르세요.", js)   # 수동 로그인 안내
        hint = js.split("function manualHint(r, f)", 1)[1].split("function flowBox", 1)[0]
        self.assertIn("['failed', 'timeout'].includes(f.state)", hint)
        self.assertIn("f.receive === 'paste' && f.state === 'awaiting_code' && !f.url", hint)
        for code in ("invalid_code", "token_exchange_failed", "cancelled"):
            self.assertRegex(js.split("const LOGIN_ERR = {", 1)[1].split("};", 1)[0], code + ": '")
        self.assertRegex(js, r"LOGOUT_ERR = \{\s*not_implemented: '이 경로는 와스크에서 로그아웃할 수 없습니다\.")

    def test_first_enabled_and_outside_click(self):
        """메뉴는 첫 활성 항목에 포커스한다. 바깥 클릭만 닫는다."""
        r = self._run(["p:rows"], """
          const it = (...d) => d.map((x) => ({ disabled: x }));
          return {
            first: [firstEnabled(it(false, false), false), firstEnabled(it(true, false), false), firstEnabled(it(true, true), false), firstEnabled(it(false, false), true), firstEnabled(null, false)],
            outside: [closesOnOutsideClick('r1', false), closesOnOutsideClick('r1', true), closesOnOutsideClick(null, false), closesOnOutsideClick(false, false)],
          };""")
        self.assertEqual(r["first"], [0, 1, -1, -1, -1])
        self.assertEqual(r["outside"], [True, False, False, False])

    def test_login_response_classification_and_give_up_notes(self):
        """로그인 응답이 화면 동작으로 나뉜다: 설치 안 됨 거절은 행으로 올리는 분기이고, 기다림 포기 문구는 흐름 종류별로 정해져 있다."""
        r = self._run(["p:loginflow"], """
          const c = (s, b, i) => classifyLogin(s, b, i === undefined ? true : i);
          return {
            terminal: c(202, { kind: 'terminal', command: 'x' }), browser: c(202, { kind: 'browser', login_id: 'L1' }),
            web: c(202, { kind: 'browser', url: 'https://a.example.invalid/' }), webNull: c(202, { kind: 'browser', url: null }),
            manual: c(501, { error: 'terminal_unavailable', command: 'x' }), notImpl: c(501, { error: 'not_implemented' }),
            notInstalled: c(409, { error: 'not_installed' }), notInstalledNoGuide: c(409, { error: 'not_installed' }, false),
            other: c(409, { error: 'login_in_progress' }), empty: c(500, null), nobody: c(202, null),
            give: [giveUpNote('terminal'), giveUpNote('web'), giveUpNote('browser'), giveUpNote(undefined)],
          };""")
        self.assertEqual((r["terminal"], r["browser"], r["web"], r["webNull"]), ("terminal", "browser", "web", "web"))
        self.assertEqual((r["manual"], r["notImpl"]), ("manual", "error"))
        self.assertEqual((r["notInstalled"], r["notInstalledNoGuide"]), ("not_installed", "error"))
        self.assertEqual((r["other"], r["empty"], r["nobody"]), ("error", "error", "web"))
        self.assertEqual(r["give"], ["기다리는 시간이 지났습니다. 터미널에서 마친 뒤 `연결 확인`을 누르세요.", "기다리는 시간이 지났습니다. 다시 로그인하세요.", "", ""])

    def test_auto_login_helpers(self):
        """로그인 본문·받기 방식·`코드로 로그인` 버튼 판정(순수 함수)."""
        r = self._run(["p:rows", "p:loginflow"], """
          const f = (receive, state) => ({ kind: 'browser', receive, state });
          return {
            body: [loginBody(), loginBody('code'), loginBody(''), loginBody(3)],
            recv: [receiveOf({ receive: 'acp' }), receiveOf({ receive: 'paste' }), receiveOf({ receive: 'loopback' }), receiveOf({ receive: 'x' }), receiveOf(null)],
            show: ['awaiting_browser', 'failed', 'timeout', 'cancelled', 'succeeded', 'exchanging'].map((s) => showCodeLogin(f('acp', s))),
            other: [showCodeLogin(f('paste', 'awaiting_code')), showCodeLogin(f('loopback', 'awaiting_browser')), showCodeLogin({ kind: 'terminal', receive: 'acp', state: 'failed' }), showCodeLogin(null)],
          };""")
        self.assertEqual(r["body"], [{}, {"mode": "code"}, {}, {}])
        self.assertEqual(r["recv"], ["acp", "paste", "loopback", "loopback", "loopback"])
        self.assertEqual(r["show"], [True, True, True, True, False, False])
        self.assertEqual(r["other"], [False, False, False, False])
        pjs = self.pjs
        line = pjs.split("function flowLine(f)", 1)[1].split("const flowOpen", 1)[0]
        self.assertIn("브라우저 창에서 Google 로그인을 마쳐 주세요.", line)
        self.assertIn("LOGIN_ERR_ACP[f.errorCode]", line)
        code = pjs.split("async function codeLogin(r)", 1)[1].split("async function logout", 1)[0]
        self.assertLess(code.index("/cancel`"), code.index("await login(r, 'code')"))         # 진행 중인 자동 로그인을 먼저 취소한다
        box = pjs.split("function flowBox(r)", 1)[1].split("function installBox", 1)[0]
        for frag in ("showCodeLogin(f) ? h('button'", "text: '코드로 로그인'", "on: { click: () => codeLogin(r) }",
                     "const m = f.receive === 'paste' ? 'code' : undefined;", "브라우저 창이 열리지 않으면"):
            self.assertIn(frag, box, frag)
        self.assertIn("loginBody(mode)", pjs.split("async function login(r, mode)", 1)[1][:600])
        self.assertIn("acp_unsupported:", pjs)
        self.assertIn("auth_failed:", pjs)

    def test_provider_icons_are_the_vendor_logo_files(self):
        """경로의 공급사 값마다 로고 파일을 쓰고, 모르는 값은 글자 아이콘으로 둔다. 로고 파일은 스크립트·외부 참조 없는 SVG 다."""
        r = self._run(["p:rows", "p:loginflow"], """
          return { a: logoFor('anthropic'), o: logoFor('openai'), g: logoFor('google'), none: logoFor('x'), proto: logoFor('constructor'), nul: logoFor(null) };""")
        self.assertEqual((r["a"], r["o"], r["g"]), ("logo-claude.svg", "logo-openai.svg", "logo-gemini.svg"))
        self.assertEqual((r["none"], r["proto"], r["nul"]), (None, None, None))
        for name in (r["a"], r["o"], r["g"]):
            svg = (Path(__file__).resolve().parent / "dashboard" / name).read_text(encoding="utf-8")
            self.assertTrue(svg.lstrip().startswith("<svg"), name)
            for bad in ("<script", "javascript:", "http://", "https://", "<image", "onload", "<foreignObject", "style="):
                if bad == "http://":      # xmlns 선언 하나만 허용
                    self.assertEqual(svg.count(bad), 1, name)
                else:
                    self.assertNotIn(bad, svg, (name, bad))

    def test_poll_login_takes_the_auth_url_that_appears_later(self):
        """login_state 응답의 url 을 진행 흐름이 받는다(시작 응답에는 null 이었다가 나중에 나온 주소). https 가 아니면 이전 값을 둔다."""
        r = self._run(["p:rows", "p:loginflow"], """
          return {
            later: polledUrl('', { state: 'awaiting_browser', url: 'https://auth.example.invalid/oauth?x=1' }),
            keep: polledUrl('https://a.example.invalid/', { state: 'awaiting_browser' }),
            http: polledUrl('', { url: 'http://auth.example.invalid/x' }), httpKeep: polledUrl('https://a.example.invalid/', { url: 'javascript:alert(1)' }),
            userinfo: polledUrl('', { url: 'https://u:p@auth.example.invalid/x' }), nul: polledUrl(null, null), nulUrl: polledUrl(undefined, { url: null }),
          };""")
        self.assertEqual(r["later"], "https://auth.example.invalid/oauth?x=1")
        self.assertEqual((r["keep"], r["httpKeep"]), ("https://a.example.invalid/", "https://a.example.invalid/"))
        self.assertEqual((r["http"], r["userinfo"], r["nul"], r["nulUrl"]), ("", "", "", ""))
        poll = self.pjs.split("function pollLogin(id)", 1)[1][:1500]
        self.assertIn("f.url = polledUrl(f.url, res.body)", poll)

    def test_login_wiring_rows_and_overlays_follow_helpers(self):
        """문자열로 보는 배선: 로그인 응답은 분류 함수를 거치고, 설치 안 됨 거절은 설치 안내 문구를 보이고, 모든 경로가 행이며, 포기 문구·바깥 클릭·메뉴 포커스는 순수 함수를 쓴다."""
        pjs = self.pjs
        login = pjs.split("async function login(r, mode)", 1)[1].split("function stopLoginPoll", 1)[0]
        self.assertIn("classifyLogin(res.status, b, !!INSTALL[r.id])", login)
        nb = login.split("kind === 'not_installed') {", 1)[1].split("} else {", 1)[0]
        self.assertIn("note(r.id, INSTALL[r.id], 'warn')", nb)
        # 행 목록은 서비스가 준 경로 전부(거르지 않는다). 추가 팝오버·고정 행·행 밖 문구는 없다
        render = pjs.split("function render(quiet)", 1)[1].split("// ------", 1)[0]
        self.assertIn("const rows = arr(P.data && P.data.routes);", render)
        self.assertIn("rows.map((r) => row(r))", render)
        for gone in ("P.pinned", "P.adding", "P.addq", "addItems", "isRow", "heldRoutes", "addEl", "looseNote", "pv-add", "pv-loose", "+ 추가", "목록에서 빼기", "useButton", "aria-pressed"):
            self.assertNotIn(gone, pjs, gone)
        poll = pjs.split("function startStatusPoll()", 1)[1].split("function stopStatusPoll", 1)[0]
        self.assertIn("giveUpNote(P.flow[id].kind)", poll)
        self.assertIn("note(id, text, 'warn')", poll)
        reg = pjs.split("window.WaskDash.registerView('providers'", 1)[1]
        click = reg.split("document.addEventListener('click'", 1)[1].split("});", 1)[0]
        for frag in ("closesOnOutsideClick(P.menu,", "e.target.closest('.pv-menu')", "closeOverlays(null)"):
            self.assertIn(frag, click, frag)
        om = pjs.split("function openMenu(r)", 1)[1].split("function pickMenu", 1)[0]
        for frag in ("firstEnabled(menuItems(r), !!P.busy[r.id])", "`mi:${r.id}:${first}`", "`menu:${r.id}`"):
            self.assertIn(frag, om, frag)
        self.assertIn("const items = menuItems(r);", pjs.split("function menuEl(r)", 1)[1])
        # 행의 `로그인` 버튼: 연동이 끝난 경로에는 없고(만료됨이면 `재인증` 으로 보인다), 켜짐 판정은 `⋯` 메뉴의 첫 항목(menuModel)과 같으며 로그인 호출로 이어진다
        lb = pjs.split("function loginButton(r)", 1)[1].split("function usageBlock", 1)[0]
        for frag in ("if (isLinked(r)) return null;", "const it = menuItems(r)[0];", "if (it.disabled) return null;", "text: it.label",
                     "disabled: !!P.busy[r.id]", "'data-fk': `login:${r.id}`", "on: { click: () => login(r) }"):
            self.assertIn(frag, lb, frag)
        # 대화상자를 닫으면 연 컨트롤(예: 방향키로 고른 경로 라디오)로 포커스를 돌린다(연 뒤 다시 그려 원래 요소가 없어도 data-fk 로 찾는다)
        dlg = pjs.split("function openDialog(build)", 1)[1].split("// @pure-start ackpolicy", 1)[0]
        self.assertIn("const back = P.pendingFk || (ae && ae.getAttribute && ae.getAttribute('data-fk'));", dlg)
        self.assertIn("if (back) P.pendingFk = back;", dlg)
        # 누른 버튼이 사라지거나 잠기면 같은 행의 `⋯` 로 포커스를 옮긴다
        self.assertIn("if (!el || el.disabled) {", render)
        css = (Path(__file__).resolve().parents[2] / "css" / "dashboard-providers.css").read_text(encoding="utf-8")
        for gone in (".pv-add", ".pv-ai", ".pv-loose", "aria-pressed"):
            self.assertNotIn(gone, css, gone)
        for frag in (".pv-use {", ".pv-use:disabled", ".pv-use:focus-visible", ".pv-why {"):
            self.assertIn(frag, css, frag)

    def test_auth_url_is_a_link_only_when_https(self):
        r = self._run(["p:rows"], """
          const u = ['https://auth.example.invalid/x?a=1&b=2', 'http://auth.example.invalid/x', 'javascript:alert(1)', 'https://user:pw@auth.example.invalid/', 'data:text/html,x', '//auth.example.invalid/', '', null, 5,
                     'https://a.example.invalid/' + 'x'.repeat(2100)];
          return u.map(safeHttpsUrl);""")
        self.assertEqual(r[0], "https://auth.example.invalid/x?a=1&b=2")
        self.assertEqual(r[1:], [""] * 9)

    def test_row_wiring_menu_and_url_link(self):
        """DOM 쪽 배선은 문자열로 본다: 메뉴 항목과 호출 연결, 연결 해제 확인, 키 조작, 링크 속성."""
        pjs = self.pjs
        self.assertIn("const MENU_ACTIONS = { reauth: (r) => login(r), disconnect: (r) => disconnect(r) };", pjs)
        self.assertIn("return MENU_ACTIONS[item.id](r);", pjs)
        dis = pjs.split("async function disconnect(r)", 1)[1].split("const MENU_ACTIONS", 1)[0]
        self.assertIn("menuModel(r, activeId(), false)[1]", dis)
        self.assertIn("if (item.confirm && !(await confirmDisconnect(r))) return;", dis)
        self.assertLess(dis.index("confirmDisconnect"), dis.index("await logout(r)"))
        keys = pjs.split("function overlayKeys(", 1)[1].split("function menuEl", 1)[0]
        for frag in ("e.key === 'Escape'", "closeOverlays(closeKey)", "cycleIndex(i, list.length, e.shiftKey)", "stepIndex(i, list.length, e.key)"):
            self.assertIn(frag, keys, frag)
        close = pjs.split("function closeOverlays(focusKey)", 1)[1].split("function openMenu", 1)[0]
        self.assertIn("P.forceFk = focusKey", close)                         # 닫으면 포커스를 열었던 단추로 돌린다
        menu = pjs.split("function menuEl(r)", 1)[1].split("// ----- 행", 1)[0]
        for frag in ("role: 'menu'", "role: 'menuitem'", "'aria-haspopup': 'menu'", "'aria-expanded': String(open)", "closeOverlays(`menu:${r.id}`)", "`menu:${r.id}`"):
            self.assertIn(frag, menu, frag)
        link = pjs.split("function urlHint(r, f)", 1)[1].split("function flowBox", 1)[0]
        for frag in ("target: '_blank'", "rel: 'noopener noreferrer'", "브라우저가 열리지 않으면"):
            self.assertIn(frag, link, frag)
        self.assertEqual(pjs.count("safeHttpsUrl(b.url)"), 1)                   # 응답 주소는 한 곳에서만 받고 https 만 통과
        # 터미널 안내 문구는 터미널 방식의 흐름에서만
        login = pjs.split("async function login(r, mode)", 1)[1].split("function stopLoginPoll", 1)[0]
        term = login.split("kind === 'terminal') {", 1)[1].split("} else if", 1)[0]
        self.assertIn("터미널 창에서 로그인을 마친 뒤", term)
        self.assertNotIn("터미널 창에서 로그인을 마친 뒤", login.split("kind === 'terminal') {", 1)[1].split("} else if", 1)[1])
        # 연결 확인은 모델 호출이 차감되는 경로의 보조 동작으로 남고 문구를 함께 보인다
        self.assertIn("'gemini.agy': '연결 확인은 모델 호출 1회가 한도에서 차감됩니다.'", pjs)
        self.assertIn("연결 확인(호출 1회)", pjs)


class LayoutStabilityTest(unittest.TestCase):
    """브라우저가 있으면 6개 보기 전환 시 헤더, 탭 줄, 본문 틀의 위치와 폭이 같은지 본다(없으면 건너뜀)."""

    def test_layout_stable_across_views(self):
        try:
            import playwright  # noqa: F401
        except ImportError:
            self.skipTest("playwright 없음")
        sys.path.insert(0, str(ds.STATIC_DIR))
        try:
            import check_layout_stability as cls
            for theme in ("dark", "light"):
                try:
                    _res, problems = cls.run(theme, widths=(1280, 900, 700))
                except Exception as e:
                    self.skipTest(f"브라우저를 실행하지 못함: {e}")
                self.assertEqual(problems, [], theme)
        finally:
            sys.path.remove(str(ds.STATIC_DIR))


class ThemeLogicNodeTests(unittest.TestCase):
    """app.js 의 `@pure-start ... @pure-end` 구간(DOM 을 쓰지 않는 라벨 해석, 모드 전이)을 node 로 실행해 값을 단언한다. node 가 없으면 건너뜀."""

    @classmethod
    def setUpClass(cls):
        import re
        import shutil as _sh
        cls.node = _sh.which("node")
        cls.js = (ds.STATIC_DIR / "app.js").read_text(encoding="utf-8")
        cls.blocks = {m.group(1): m.group(2) for m in re.finditer(r"// @pure-start (\w+)[^\n]*\n(.*?)// @pure-end \1", cls.js, re.S)}

    def _run(self, store, expr):
        """store: localStorage 가짜 내용. expr: 구간 코드 뒤에 평가할 JS 식. 결과를 JSON 으로 돌려받는다."""
        import subprocess
        if not self.node:
            self.skipTest("node 없음")
        self.assertEqual(set(self.blocks), {"color", "devmode", "brand", "addonlink", "mode", "question", "detail", "write", "registry", "guard"})
        script = (
            "const store = %s;\n"
            "const localStorage = { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); }, removeItem: (k) => { delete store[k]; } };\n"
            "%s\n%s\n"
            "process.stdout.write(JSON.stringify(%s));\n"
        ) % (json.dumps(store), self.blocks["color"], self.blocks["mode"], expr)
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "case.js"
            f.write_text(script, encoding="utf-8")
            r = subprocess.run([self.node, str(f)], cwd=d, capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_auto_label_shows_faction_auto_would_pick(self):
        """`자동` 라벨은 현재 적용된 진영이 아니라 자동이 고를 진영(종족 -> 진영 -> 얼라이언스)을 보인다."""
        cases = [
            ({"wowf-faction": "alliance", "wowf-race-seen": "orc"}, "alliance", "자동 (호드)"),    # 수동 얼라이언스여도 자동이면 호드
            ({"wowf-faction": "horde", "wowf-faction-seen": "alliance"}, "horde", "자동 (얼라이언스)"),
            ({"wowf-faction-seen": "horde"}, "auto", "자동 (호드)"),
            ({"wowf-race-seen": "human", "wowf-faction-seen": "horde"}, "auto", "자동 (얼라이언스)"),   # 종족이 진영보다 먼저
            ({"wowf-race-seen": "undead"}, "auto", "자동 (호드)"),
            ({"wowf-race-seen": "skyborne"}, "auto", "자동 (얼라이언스)"),   # 표에 없는 종족은 무시, 진영도 없으면 얼라이언스
            ({}, "auto", "자동 (얼라이언스)"),
            ({"wowf-faction": "bogus"}, "bogus", "자동 (얼라이언스)"),
        ]
        for store, choice, auto_text in cases:
            items = self._run(store, f"colorItems({json.dumps(choice)})")
            self.assertEqual([i["key"] for i in items], ["auto", "horde", "alliance"], store)   # 정확히 셋, 이 순서
            self.assertEqual(items[0]["text"], auto_text, store)
            self.assertEqual([i["text"] for i in items[1:]], ["호드", "얼라이언스"])
            self.assertEqual([i["key"] for i in items if i["checked"]], [choice] if choice in ("auto", "horde", "alliance") else [], store)

    def test_stored_choice_roundtrip_and_resolution(self):
        """colorChoice 는 알 수 없는 저장값을 auto 로 보고, resolveColor 는 수동 선택이면 종족을 쓰지 않는다(기존 동작 그대로)."""
        r = self._run({"wowf-faction": "horde", "wowf-race-seen": "human"}, "[colorChoice(), resolveColor('horde'), resolveColor('auto')]")
        self.assertEqual(r[0], "horde")
        self.assertEqual(r[1], {"faction": "horde", "race": None})
        self.assertEqual(r[2], {"faction": "alliance", "race": "human"})
        self.assertEqual(self._run({"wowf-faction": "zzz"}, "colorChoice()"), "auto")
        self.assertEqual(self._run({}, "(lsSet('wowf-faction', 'horde'), colorChoice())"), "horde")

    def _detail(self, body):
        """detail 구간(makeDetailFetcher)을 가짜 fetch·시계·타이머로 실행한다. body: async 함수 본문(JS), 결과를 return."""
        import subprocess
        if not self.node:
            self.skipTest("node 없음")
        script = (self.blocks["detail"] + "\n"
                  "const clock = { t: 100000 }; const timers = []; const calls = [];\n"
                  "let respond = () => ({ status: 500, ok: false, json: async () => ({}) });\n"
                  "const st = { details: new Map(), queries: new Map(), inflight: new Set(), fail: new Map(), timers: new Set() };\n"
                  "const ev = { body: 0, settled: 0, retry: 0 };\n"
                  "const ensure = makeDetailFetcher(Object.assign(st, {\n"
                  "  fetch: async (u) => { calls.push(u); return respond(); }, now: () => clock.t,\n"
                  "  setTimer: (fn, ms) => timers.push({ at: clock.t + ms, fn }),\n"
                  "  onBody: () => { ev.body++; }, onSettled: () => { ev.settled++; }, onRetry: () => { ev.retry++; } }));\n"
                  "const fire = () => { const due = timers.filter((x) => x.at <= clock.t); for (const x of due) { timers.splice(timers.indexOf(x), 1); x.fn(); } };\n"
                  "(async () => { const out = await (async () => {" + body + "})();\n"
                  "process.stdout.write(JSON.stringify(out)); })().catch((e) => { console.error(e); process.exit(1); });\n")
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "case.js"
            p.write_text(script, encoding="utf-8")
            r = subprocess.run([self.node, str(p)], cwd=d, capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_detail_failure_is_throttled_without_detail(self):
        """상세가 없을 때 500·연결 끊김·깨진 JSON: 5초 안에는 다시 요청하지 않고, 재시도 예약은 하나뿐, 5초 뒤 다시 요청한다."""
        for kind in ("500", "throw", "badjson"):
            resp = {"500": "() => ({ status: 500, ok: false, json: async () => ({}) })",
                    "throw": "() => { throw new Error('net'); }",
                    "badjson": "() => ({ status: 200, ok: true, json: async () => { throw new SyntaxError('bad'); } })"}[kind]
            out = self._detail(f"""
              respond = {resp};
              st.queries.set('A-1', {{ qid: 'A-1', status: 'done', answers: [] }});
              await ensure('A-1');
              for (let i = 0; i < 20; i++) {{ clock.t += 200; await ensure('A-1'); }}   // 4초 동안 다시 그리기 20번
              const before = calls.length, timersBefore = timers.length, failed = st.fail.has('A-1');
              clock.t += 1100; fire();                                                 // 5초 지남: 재시도 예약이 다시 그리기를 부른다
              await ensure('A-1');
              return {{ before, timersBefore, failed, after: calls.length, retry: ev.retry, detail: st.details.has('A-1') }};""")
            self.assertEqual(out["before"], 1, kind)          # 실패 직후 반복 요청 없음
            self.assertEqual(out["timersBefore"], 1, kind)    # 재시도 예약은 하나
            self.assertTrue(out["failed"], kind)              # 깨진 JSON 도 실패로 남는다(ok 가 먼저 켜지지 않음)
            self.assertEqual((out["after"], out["retry"], out["detail"]), (2, 1, False), kind)

    def test_detail_failure_is_throttled_with_existing_detail(self):
        """진행 중 상세를 받은 뒤 SSE 로 답이 늘어(moreAnswers) 다시 받아야 할 때 실패해도 5초 안에 반복 요청하지 않는다."""
        out = self._detail("""
          st.queries.set('A-1', { qid: 'A-1', status: 'running', answers: [{ n: 1 }, { n: 2 }] });
          st.details.set('A-1', { qid: 'A-1', status: 'running', answers: [{ n: 1 }] });
          await ensure('A-1');
          for (let i = 0; i < 20; i++) { clock.t += 200; await ensure('A-1'); }
          const before = calls.length, timersBefore = timers.length;
          clock.t += 1100; fire();
          respond = () => ({ status: 200, ok: true, json: async () => ({ qid: 'A-1', status: 'running', answers: [{ n: 1 }, { n: 2 }] }) });
          await ensure('A-1');
          return { before, timersBefore, after: calls.length, body: ev.body, failed: st.fail.has('A-1'), n: st.details.get('A-1').answers.length };""")
        self.assertEqual((out["before"], out["timersBefore"]), (1, 1))
        self.assertEqual((out["after"], out["body"], out["failed"], out["n"]), (2, 1, False, 2))   # 성공하면 실패 기록을 지운다

    def test_detail_404_is_missing_not_failure(self):
        out = self._detail("""
          respond = () => ({ status: 404, ok: false, json: async () => ({}) });
          await ensure('A-9'); await ensure('A-9');
          return { calls: calls.length, missing: !!(st.details.get('A-9') || {}).missing, failed: st.fail.has('A-9'), timers: timers.length };""")
        self.assertEqual(out, {"calls": 1, "missing": True, "failed": False, "timers": 0})

    def test_restored_note_text(self):
        """재시작 전 기록 안내문(질문 블록의 '원문 없음' 과 모순되지 않게 보관 목록에 질문을 넣지 않는다)."""
        self.assertEqual(self._q("RESTORED_NOTE"),
                         "서비스 재시작 전 기록입니다. 보고서 본문은 보관하지 않고 줄, 구간, 비용, 로그를 남깁니다. "
                         "질문 원문은 기록에 있을 때만 보입니다.")
        self.assertIn("RESTORED_NOTE));", self.js)   # 화면이 이 상수를 쓴다

    def _q(self, expr):
        """question 구간만 실행한다(다른 구간과 독립)."""
        import subprocess
        if not self.node:
            self.skipTest("node 없음")
        script = "%s\nprocess.stdout.write(JSON.stringify(%s));\n" % (self.blocks["question"], expr)
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "case.js"
            f.write_text(script, encoding="utf-8")
            r = subprocess.run([self.node, str(f)], cwd=d, capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_question_view_states(self):
        """질문 상세 맨 위 블록: 원문 있음/버튼 질문/상세 받기 전/원문 없음(질문 필드 없는 기록, 상세 없음)."""
        qv = lambda rec, loaded=True, missing=False, failed=False: self._q(  # noqa: E731
            f"questionView({json.dumps(rec)}, {json.dumps(loaded)}, {json.dumps(missing)}, {json.dumps(failed)})")
        v = qv({"intent": "ask", "has_text": True, "question": "장의사의 신부 퀘는 내가 했어?"})
        self.assertEqual((v["kind"], v["text"], v["src"], v["fold"]), ("text", "장의사의 신부 퀘는 내가 했어?", "record", False))
        v = qv({"intent": "ask", "has_text": True, "question": "다음 퀘는?", "restored": True})   # 재시작 전 기록도 레코드의 원문
        self.assertEqual((v["kind"], v["src"]), ("text", "record"))
        self.assertEqual(qv({"intent": "hunt", "has_text": False, "question": ""})["text"], "추천 사냥터")
        self.assertEqual(qv({"intent": "growth", "has_text": False}, loaded=False)["kind"], "preset")   # 버튼 질문은 상세 전에도 이름을 안다
        self.assertEqual(qv({"intent": "ask", "has_text": True}, loaded=False)["kind"], "loading")      # 받기 전에는 "원문 없음"을 띄우지 않는다
        v = qv({"intent": "ask", "has_text": True}, loaded=False, failed=True)                           # 500·연결 끊김: 불러오는 중에 머물지 않는다
        self.assertEqual((v["kind"], v["text"]), ("failed", "질문을 불러오지 못했습니다. 잠시 뒤 다시 시도합니다."))
        self.assertEqual(qv({"intent": "ask", "has_text": True, "question": "있음"}, loaded=False, failed=True)["kind"], "text")
        self.assertEqual(qv({"intent": "ask", "has_text": True, "question": ""}, loaded=True, failed=True)["kind"], "missing")
        v = qv({"intent": "ask", "has_text": True, "question": None, "restored": True})
        self.assertEqual(v["kind"], "missing")
        self.assertEqual(v["text"], "이 질의는 원문이 저장되지 않았습니다.")
        v = qv({"intent": "ask", "has_text": True, "question": "복원된 원문", "restored": True})   # 재시작 뒤에도 원문이 있으면 그대로
        self.assertEqual((v["kind"], v["text"], v["src"]), ("text", "복원된 원문", "record"))
        self.assertEqual(qv({"intent": "ask", "has_text": True, "question": ""})["text"], "이 질의는 원문이 저장되지 않았습니다.")
        self.assertIn("상세가 남아 있지 않아", qv({"intent": "ask"}, missing=True)["text"])
        self.assertEqual(qv({"intent": "ask", "question": "   "})["kind"], "missing")   # 공백뿐인 원문은 없음으로

    def test_question_view_text_kept_verbatim_and_folds(self):
        """원문은 바꾸지 않는다(HTML 문자 그대로, 줄바꿈 보존, \\r\\n 정규화). 4줄 초과나 240자 초과면 접는다."""
        html = "<script>alert(1)</script> & <b>굵게</b>"
        v = self._q(f"questionView({json.dumps({'question': html})}, true, false)")
        self.assertEqual(v["text"], html)   # 이스케이프는 DOM 텍스트 노드가 한다. 문자열을 고치지 않는다
        v = self._q(f"questionView({json.dumps({'question': 'a' + chr(13) + chr(10) + 'b' + chr(10) + 'c'})}, true, false)")
        self.assertEqual((v["text"], v["fold"]), ("a\nb\nc", False))
        four = "\n".join(["줄"] * 4)
        five = "\n".join(["줄"] * 5)
        self.assertFalse(self._q(f"questionView({json.dumps({'question': four})}, true, false).fold"))
        self.assertTrue(self._q(f"questionView({json.dumps({'question': five})}, true, false).fold"))
        self.assertFalse(self._q(f"questionView({json.dumps({'question': '가' * 240})}, true, false).fold"))
        v = self._q(f"questionView({json.dumps({'question': '가' * 5000})}, true, false)")
        self.assertEqual((len(v["text"]), v["fold"]), (5000, True))   # 접어도 원문은 자르지 않는다("더 보기"로 전부)

    def test_same_question_ignores_spacing_and_punctuation(self):
        self.assertEqual(self._q("[sameQuestion('추천 사냥터', '추천사냥터'), sameQuestion('장의사의 신부 완료 여부', '장의사의 신부 퀘는 내가 했어?'), "
                                 "sameQuestion('', ''), sameQuestion('어디야?', '어디야')]"), [True, False, False, True])

    def _run_dev(self, store, expr):
        """devmode 구간(color 구간의 lsGet/lsSet 를 쓴다)을 가짜 localStorage 로 실행한다."""
        import subprocess
        if not self.node:
            self.skipTest("node 없음")
        script = ("const store = %s;\n"
                  "const localStorage = { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); }, removeItem: (k) => { delete store[k]; } };\n"
                  "%s\n%s\nprocess.stdout.write(JSON.stringify(%s));\n") % (json.dumps(store), self.blocks["color"], self.blocks["devmode"], expr)
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "case.js"
            f.write_text(script, encoding="utf-8")
            r = subprocess.run([self.node, str(f)], cwd=d, capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def _link(self, state):
        import subprocess
        if not self.node:
            self.skipTest("node 없음")
        script = "%s\nprocess.stdout.write(JSON.stringify(addonLinkModel(%s)));\n" % (self.blocks["addonlink"], json.dumps(state))
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "case.js"
            f.write_text(script, encoding="utf-8")
            r = subprocess.run([self.node, str(f)], cwd=d, capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_addon_link_model(self):
        """게임 애드온 연결 표시: 신호가 한동안 없어도 세션을 알면 끊김이 아니고, 신호가 한 번도 없으면 경고, 짝이 아닌 애드온 신호는 알려 준다."""
        base = {"state": "linked", "via": "hello", "variant": "prod", "pair": "WowAsk", "since_s": 125.0, "last_frame_age_s": 3.0, "version": "0.1.1", "foreign": None}
        live = self._link({"addon": base, "game": {"connected": True}})
        self.assertEqual((live["cls"], live["label"]), ("on", "게임 연결됨"))
        self.assertIn(["짝 애드온", "WowAsk 0.1.1"], live["rows"])
        self.assertIn(["세션 시작", "2분 전 (게임이 시작 신호(HELLO)를 보냄)"], live["rows"])
        idle = self._link({"addon": dict(base, last_frame_age_s=548.3), "game": {"connected": False}})
        self.assertEqual(idle["cls"], "")                                  # 경고가 아니다
        self.assertEqual(idle["label"], "게임 세션 있음 · 마지막 신호 9분 전")
        late = self._link({"addon": dict(base, via="late_join"), "game": {"connected": True}})
        self.assertIn("서비스가 게임보다 늦게 켜져 중간에 합류", dict(late["rows"])["세션 시작"])
        wait = self._link({"addon": {"state": "waiting", "via": None, "variant": "prod", "pair": "WowAsk", "since_s": None, "last_frame_age_s": None, "foreign": {"WowAsk-dev": 2.0}},
                           "game": {"connected": False}})
        self.assertEqual((wait["cls"], wait["label"]), ("warn", "게임 신호 없음"))
        self.assertIn("WowAsk-dev 애드온의 신호가 보입니다", wait["hint"])
        self.assertIn("짝은 WowAsk 입니다", wait["hint"])
        old = self._link({"game": {"connected": False}})                    # addon 요약이 없는 옛 서비스
        self.assertEqual((old["cls"], old["label"], old["rows"]), ("warn", "게임 응답 없음", []))
        self.assertEqual(self._link(None)["label"], "게임 응답 없음")

    def test_devmode_switch_defaults_off_and_footer_model(self):
        """개발 모드는 브라우저별 localStorage `wask.devmode` 가 '1' 일 때만 켜짐(기본·알 수 없는 값은 꺼짐). 하단 줄 문구는 현재 상태를 말한다."""
        self.assertEqual(self._run_dev({}, "devOn()"), False)
        self.assertEqual(self._run_dev({"wask.devmode": "1"}, "devOn()"), True)
        for bad in ("0", "true", "", "on"):
            self.assertEqual(self._run_dev({"wask.devmode": bad}, "devOn()"), False, bad)
        self.assertEqual(self._run_dev({}, "(lsSet(DEV_KEY, '1'), devOn())"), True)
        self.assertEqual(self._run_dev({}, "DEV_KEY"), "wask.devmode")
        off = self._run_dev({}, "footerModel({ version: '0.0.1' }, false)")
        on = self._run_dev({}, "footerModel({ version: '0.0.1' }, true)")
        self.assertEqual((off["version"], off["devLabel"], off["dev"]), ("버전 0.0.1", "개발 모드: 꺼짐", False))
        self.assertEqual((on["devLabel"], on["dev"]), ("개발 모드: 켜짐", True))
        self.assertEqual((off["mail"], off["mailHref"]), ("whyj.park@gmail.com", "mailto:whyj.park@gmail.com"))
        for st in (None, {}, {"version": ""}, {"version": 3}):
            self.assertEqual(self._run_dev({}, "footerModel(%s, false)" % json.dumps(st))["version"], "버전 확인 중", st)

    def _brand_page(self, state, view=None):
        """brand 구간과 renderBrand 를 가짜 DOM(헤더의 (dev) 요소, 탭 제목)으로 두 번 돌려 결과를 읽는다."""
        import re
        import subprocess
        if not self.node:
            self.skipTest("node 없음")
        fn = re.search(r"  function renderBrand\(\) \{.*?\n  \}\n", self.js, re.S).group(0)
        titles = re.search(r"  const PANEL_TITLE = \{[^\n]*\};\n", self.js).group(0)
        script = ("const S = { state: %s };\nconst VIEW = %s;\n%s\nconst el = { hidden: true };\nconst document = { title: '' };\n"
                  "const $ = (id) => (id === 'brand-dev' ? el : null);\n%s\n%s\nrenderBrand(); renderBrand();\n"
                  "process.stdout.write(JSON.stringify({ title: document.title, devHidden: el.hidden, name: brandName(S.state) }));\n"
                  ) % (json.dumps(state), json.dumps(view), titles, self.blocks["brand"], fn)
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "case.js"
            f.write_text(script, encoding="utf-8")
            r = subprocess.run([self.node, str(f)], cwd=d, capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_dev_variant_shows_dev_tag_next_to_name_and_in_title(self):
        """서비스 변형이 dev 일 때만 헤더 이름 옆과 탭 제목에 (dev) 가 붙는다. 정식과 상태를 못 받았을 때는 아무것도 붙지 않는다."""
        prod_title = "와스크 대시보드 (와우 애스크 · Wow Ask)"
        for st in ({"variant": "prod", "service": "WowAskService"}, None, {}, {"version": "0.0.4"}, {"variant": "DEV"}, {"variant": " dev"}, {"variant": ["dev"]}):
            got = self._brand_page(st)
            self.assertEqual(got, {"title": prod_title, "devHidden": True, "name": "와스크"}, st)
        dev = self._brand_page({"variant": "dev", "service": "WowAskService-dev"})
        self.assertEqual(dev, {"title": "와스크 (dev) 대시보드 (와우 애스크 · Wow Ask)", "devHidden": False, "name": "와스크 (dev)"})
        # 패널 하나만 여는 창의 탭 제목
        self.assertEqual(self._brand_page({"variant": "prod"}, "stats")["title"], "통계 - 와스크")
        self.assertEqual(self._brand_page({"variant": "dev"}, "stats")["title"], "통계 - 와스크 (dev)")
        self.assertEqual(self._brand_page({"variant": "dev"}, "providers")["title"], "모델 선택 - 와스크 (dev)")

    def test_dev_tag_wiring_and_markup(self):
        html = (ds.STATIC_DIR / "index.html").read_text(encoding="utf-8")
        self.assertIn('<span class="brand-name">와스크<span id="brand-dev" hidden> (dev)</span></span>', html)   # 처음에는 숨김. 정식에서는 계속 숨김
        self.assertNotIn("(dev)", html.split("</title>", 1)[0], "정적 제목에는 변형을 쓰지 않는다")
        self.assertEqual(html.count("(dev)"), 1)
        self.assertEqual(self.js.count("document.title ="), 1, "탭 제목은 renderBrand 한 곳에서만 정한다")
        self.assertIn("renderBrand();", self.js.split("function renderTopbar()", 1)[1].split("function renderBrand()", 1)[0])
        self.assertIn("renderBrand();", self.js.split("function buildLayout()", 1)[1].split("const followBtn", 1)[0])
        self.assertEqual(self.js.count("variant === 'dev'"), 1, "변형 판정은 한 곳")

    def test_mock_state_carries_variant_and_product_version(self):
        sys.path.insert(0, str(ds.STATIC_DIR))
        try:
            import dev_mock
        finally:
            sys.path.remove(str(ds.STATIC_DIR))
        import wask
        keep = dev_mock.VARIANT
        self.addCleanup(setattr, dev_mock, "VARIANT", keep)
        self.assertEqual(dev_mock.VARIANT, "prod")
        st = dev_mock.MOCK.state()
        self.assertEqual((st["variant"], st["service"], st["version"]), ("prod", "WowAskService", wask.__version__))
        dev_mock.VARIANT = "dev"
        st = dev_mock.MOCK.state()
        self.assertEqual((st["variant"], st["service"]), ("dev", "WowAskService-dev"))

    def test_footer_markup_and_single_contact_constant(self):
        html = (ds.STATIC_DIR / "index.html").read_text(encoding="utf-8")
        css = (ds.CSS_DIR / "dashboard.css").read_text(encoding="utf-8")
        self.assertIn('<footer class="foot" id="foot"', html)
        for ident in ("foot-ver", "foot-mail", "dev-toggle", "dev-flag"):
            self.assertIn(f'id="{ident}"', html)
        self.assertIn('<button type="button" class="btn btn-ghost btn-sm" id="dev-toggle" aria-pressed="false">', html)    # 키보드로 누르는 진짜 버튼
        self.assertLess(html.index('<main id="main"'), html.index('<footer class="foot"'))                              # 본문 아래, 모든 보기 공통
        self.assertEqual(self.js.count("whyj.park@gmail.com"), 1)                                                        # 문의 메일은 한 곳 상수
        self.assertNotIn("whyj.park@gmail.com", html)
        self.assertIn("const CONTACT_EMAIL = ", self.js)
        self.assertIn("renderFooter();", self.js.split("function renderTopbar()", 1)[1].split("function renderFooter()", 1)[0])
        self.assertIn("--foot-h", css)                                                                                   # 본문 최소 높이가 하단 줄 높이를 뺀다
        self.assertIn("var(--foot-h)", css.split(".main { min-height:", 1)[1].split("\n", 1)[0])

    def test_mode_transitions(self):
        """아이콘 버튼 누름 결과: 보이는 모드의 반대로 가되, 시스템 설정과 같은 쪽이면 auto 로 돌아간다."""
        for t, system, want_mode, want_next in [
            ("auto", "dark", "dark", "light"), ("auto", "light", "light", "dark"),
            ("light", "dark", "light", "auto"), ("dark", "light", "dark", "auto"),
            ("light", "light", "light", "dark"), ("dark", "dark", "dark", "light"),
        ]:
            r = self._run({}, f"[modeState('{t}', '{system}').mode, nextTheme('{t}', '{system}')]")
            self.assertEqual(r, [want_mode, want_next], (t, system))
        # 연속 클릭: 시스템 다크에서 auto -> light -> auto -> light
        seq = self._run({}, "(() => { let c = 'auto'; const out = []; for (let i = 0; i < 3; i++) { c = nextTheme(c, 'dark'); out.push(c); } return out; })()")
        self.assertEqual(seq, ["light", "auto", "light"])
        # 시스템 라이트에서 auto -> dark -> auto
        self.assertEqual(self._run({}, "(() => { let c = 'auto'; const out = []; for (let i = 0; i < 2; i++) { c = nextTheme(c, 'light'); out.push(c); } return out; })()"), ["dark", "auto"])

    def test_mode_label_names_target_and_state(self):
        for t, system, want in [
            ("auto", "dark", "라이트 모드로 전환 (시스템 설정을 따름)"),
            ("auto", "light", "다크 모드로 전환 (시스템 설정을 따름)"),
            ("light", "dark", "다크 모드로 전환 (라이트로 고정)"),
            ("dark", "light", "라이트 모드로 전환 (다크로 고정)"),
        ]:
            self.assertEqual(self._run({}, f"modeState('{t}', '{system}').label"), want)


class FactionThemeTests(unittest.TestCase):
    """진영 색(호드) 변형: 기본(속성 없음)은 얼라이언스 그대로, 호드 CSS 의 토큰 누락·대비·자산 경로 검사."""

    # wow.css 토큰 중 호드가 일부러 덮지 않는 것(진영과 무관한 값: 인게임 품질 색, 게임 상자, 글꼴, 치수, 그림자 등)
    KEEP_DARK = {"edge", "active-bg", "head-shadow", "drop", "bar-ok", "text-shadow", "q-poor", "q-common", "q-uncommon", "q-rare",
                 "q-epic", "q-legend", "q-rare-t", "q-epic-t", "hunt", "growth", "game-bg", "game-edge", "game-ink", "game-num",
                 "radius-s", "radius-m", "inset-shade", "font-title", "font", "font-mono", "top-h"}
    # 라이트에서 덮지 않는 것: active-bg 는 var() 로 --tex 를 따라가고, top-ink 는 테마와 무관한 호드 다크 값이 쓰인다
    KEEP_LIGHT = {"active-bg", "top-ink"}

    @staticmethod
    def _tokens(block):
        import re
        return dict(re.findall(r"--([a-z0-9-]+):\s*([^;]+);", block))

    @classmethod
    def setUpClass(cls):
        import re
        cls.root = ds.STATIC_DIR
        cls.wow = (ds.CSS_DIR / "wow.css").read_text(encoding="utf-8")
        cls.horde = (ds.CSS_DIR / "faction-horde.css").read_text(encoding="utf-8")
        cls.js = (cls.root / "app.js").read_text(encoding="utf-8")
        cls.html = (cls.root / "index.html").read_text(encoding="utf-8")
        cls.base = cls._tokens(re.search(r"\n:root \{(.*?)\n\}", cls.wow, re.S).group(1))
        cls.alli_light = cls._tokens(re.search(r':root\[data-theme="light"\] \{(.*?)\n\}', cls.wow, re.S).group(1))
        cls.h_dark = cls._tokens(re.search(r'\n:root\[data-faction="horde"\] \{(.*?)\n\}', cls.horde, re.S).group(1))
        cls.h_light = cls._tokens(re.search(r'\n:root\[data-faction="horde"\]\[data-theme="light"\] \{(.*?)\n\}', cls.horde, re.S).group(1))
        cls.h_light_media = cls._tokens(re.search(
            r':root\[data-faction="horde"\]:not\(\[data-theme="dark"\]\) \{(.*?)\n  \}', cls.horde, re.S).group(1))
        # 실제 캐스케이드 순서: 기본 -> 얼라이언스 라이트 -> 호드 다크(같은 명시도, 뒤에 읽힘) -> 호드 라이트(명시도 높음)
        cls.dark = {**cls.base, **cls.h_dark}
        cls.light = {**cls.base, **cls.alli_light, **cls.h_dark, **cls.h_light}

    def test_default_has_no_faction_attribute(self):
        """속성이 없으면 얼라이언스 그대로: HTML 에 data-faction 이 없고, 호드 CSS 의 모든 규칙이 [data-faction="horde"] 안에 있다."""
        import re
        self.assertNotIn("data-faction", self.html)
        self.assertNotIn("data-race", self.html)
        self.assertIn('href="/static/faction-horde.css"', self.html)
        self.assertIn('src="/static/wask-icon.svg"', self.html)           # 기본 로고는 얼라이언스
        self.assertIn('href="/static/wask-icon.svg"', self.html)          # 기본 파비콘도
        self.assertNotIn("data-faction", self.wow)
        # 규칙 선택자마다 호드 속성이 들어 있다(미디어 블록 안의 것 포함)
        body = re.sub(r"/\*.*?\*/", "", self.horde, flags=re.S)
        body = re.sub(r'url\("data:[^"]*"\)', "url()", body)
        for sel in re.findall(r"(?m)^\s*([^{}@\n][^{}]*?)\s*\{", body):
            for part in sel.split(","):
                self.assertIn('[data-faction="horde"]', part, f"호드 CSS 에 속성 없는 규칙: {part.strip()}")
        # JS: 진영 속성은 항상 달고(alliance|horde) CSS 는 horde 만 정의한다. 종족 속성은 종족을 알 때만 달고 지운다
        self.assertIn("root.setAttribute('data-faction', faction)", self.js)
        self.assertIn("root.setAttribute('data-race', race); else root.removeAttribute('data-race')", self.js)
        self.assertNotRegex(self.horde, r'data-faction="alliance"|data-race')   # 얼라이언스·종족 CSS 는 아직 없다
        # 자동의 마지막 폴백은 얼라이언스
        self.assertIn("seen === 'horde' ? 'horde' : 'alliance'", self.js)

    def test_faction_ui_and_storage(self):
        import re
        self.assertIn('id="faction"', self.html)
        for label in ("자동", "얼라이언스", "호드"):
            self.assertIn(f"'{label}'", self.js)
        self.assertIn("COLOR_KEY = 'wowf-faction'", self.js)
        # localStorage 직접 접근은 try/catch 래퍼(lsGet/lsSet/lsDel) 안에만 있다
        direct = re.findall(r"localStorage\.(?:get|set|remove)Item", self.js)
        wrappers = re.findall(r"try \{[^}]*localStorage\.(?:get|set|remove)Item", self.js)
        self.assertGreaterEqual(len(wrappers), 5)   # 테마 읽기/쓰기, 색 읽기/쓰기/지우기
        self.assertEqual(len(direct), len(wrappers))
        # 저장하는 키는 선택값, 마지막에 본 진영, 종족 토큰뿐(캐릭터명, 질문 내용 없음)
        self.assertEqual(sorted(set(re.findall(r"lsSet\((\w+_KEY)", self.js))), ["COLOR_KEY", "DEV_KEY", "FACTION_SEEN_KEY", "RACE_SEEN_KEY"])   # DEV_KEY: 개발 모드 UI 스위치(진영 색과 별개)
        # 종족 판별은 한 함수, 자동 판별은 질문 상세(detail)만 본다
        self.assertEqual(self.js.count("function resolveRaceTheme("), 1)
        self.assertIn("noteColor(d)", self.js)
        # 첫 그림 전에 적용: 적용 호출이 IIFE 맨 위(상수·사전 앞)
        self.assertLess(self.js.index("applyColor(colorChoice());"), self.js.index("const VIEWS = ["))

    def test_theme_control_markup(self):
        """상단 바: `테마` 라벨의 라디오 그룹(자동, 호드, 얼라이언스 순, 정확히 셋)과 라이트/다크 아이콘 버튼. 글자 버튼(색상/테마)은 없다."""
        import re
        h = self.html
        self.assertRegex(h, r'<span class="ctl-label" id="theme-label">테마</span>')
        m = re.search(r'<div class="seg" id="faction" role="radiogroup" aria-labelledby="theme-label">(.*?)</div>', h, re.S)
        self.assertIsNotNone(m)
        radios = re.findall(r'<button type="button" class="seg-btn" role="radio" aria-checked="false" tabindex="-1" data-choice="(\w+)">([^<]+)</button>', m.group(1))
        self.assertEqual(radios, [("auto", "자동"), ("horde", "호드"), ("alliance", "얼라이언스")])
        self.assertEqual(h.count('class="seg-btn"'), 3)
        mode = re.search(r'<button type="button" class="mode-btn" id="mode"[^>]*>(.*?)</button>', h, re.S)
        self.assertIsNotNone(mode)
        tag = mode.group(0)
        self.assertIn('aria-label="라이트 모드로 전환 (시스템 설정을 따름)"', tag)
        self.assertIn('title="라이트 모드로 전환 (시스템 설정을 따름)"', tag)
        self.assertEqual(len(re.findall(r'<svg class="mode-(?:sun|moon)"[^>]*aria-hidden="true"', tag)), 2)   # 해, 달 아이콘
        self.assertNotRegex(re.sub(r"<svg.*?</svg>", "", mode.group(1), flags=re.S).strip(), r"\S")   # 버튼 안에 글자 없음
        self.assertNotIn(">색상<", h)
        self.assertNotIn('id="theme"', h)
        self.assertNotIn("style=", h)   # CSP style-src 'self'
        # 표시 값은 JS 가 넣는다: 라벨/aria/title 문구, 해석된 진영 표시
        self.assertIn("COLOR_CHOICES = [['auto', '자동'], ['horde', '호드'], ['alliance', '얼라이언스']]", self.js)
        self.assertIn("`${label} (${FACTION_NAME[autoFaction]})`", self.js)   # "자동 (호드)": 자동이 고를 진영
        self.assertIn("const autoFaction = resolveColor('auto').faction;", self.js)
        self.assertIn("b.setAttribute('aria-checked', it.checked ? 'true' : 'false')", self.js)
        self.assertIn("b.tabIndex = it.checked ? 0 : -1", self.js)
        self.assertIn("b.textContent = it.text", self.js)
        self.assertNotRegex(self.js, r"b\.setAttribute\('aria-label'")   # 접근 가능한 이름은 보이는 글자 그대로(WCAG 2.5.3)
        for k in ("ArrowRight", "ArrowLeft", "ArrowDown", "ArrowUp", "Home", "End"):
            self.assertIn(f"'{k}'", self.js)
        self.assertIn("`${next} 모드로 전환 (${state})`", self.js)
        self.assertNotIn("눌러서 바꿉니다", self.js)

    def test_mode_button_keeps_saved_theme_semantics(self):
        """라이트/다크 저장값(wowf-theme)은 auto|light|dark 그대로. 누르면 반대 모드, 시스템 설정과 같아지면 auto 로 돌아간다."""
        js = self.js
        self.assertEqual(js.count("localStorage.setItem('wowf-theme', cur)"), 1)
        self.assertIn("const THEME_KEYS = ['auto', 'light', 'dark']", js)
        self.assertIn("cur = nextTheme(cur, systemMode());", js)
        self.assertIn("window.matchMedia('(prefers-color-scheme: light)')", js)
        self.assertIn("if (t === 'auto') root.removeAttribute('data-theme'); else root.setAttribute('data-theme', t);", js)
        self.assertIn("if (!THEME_KEYS.includes(cur)) cur = 'auto';", js)   # 알 수 없는 저장값은 auto
        # 색 선택 저장값 키와 값은 그대로(wowf-faction: auto|alliance|horde)
        self.assertIn("COLOR_KEY = 'wowf-faction'", js)
        self.assertIn("COLOR_CHOICES.some(([k]) => k === v) ? v : 'auto'", js)

    def test_theme_control_css(self):
        """아이콘 버튼은 해/달 중 현재 모드 하나만 보이고, 세그먼트의 고른 항목은 두 진영 모두 글자 4.5:1 이상, 호드는 토글과 같은 구리 색."""
        import re
        self.assertIn('.mode-btn[data-mode="dark"] .mode-sun, .mode-btn[data-mode="light"] .mode-moon { display: none; }', self.wow)
        self.assertNotIn("data-faction", self.wow)
        self.assertRegex(self.wow, r"\.seg-btn:first-child \{[^}]*\bwidth: 116px;")   # 고정 폭(min-width 아님): 자동 (얼라이언스) 약 110px 가 들어간다
        self.assertRegex(self.wow, r"\.seg-btn:focus-visible \{ outline: 2px dotted #fff3b0;")   # 상단 바 위 밝은 포커스 링
        self.assertNotIn(".icon-btn", self.wow + self.horde)   # 쓰이지 않는 선택자 잔재 없음
        sel = re.search(r'\.seg-btn\[aria-checked="true"\] \{ background: linear-gradient\((#\w+), (#\w+)\); color: (#\w+);', self.wow)
        hov = re.search(r'\.seg-btn\[aria-checked="true"\]:hover \{ background: linear-gradient\((#\w+), (#\w+)\)', self.wow)
        self.assertIsNotNone(sel)
        self.assertIsNotNone(hov)
        for bg in (sel.group(1), sel.group(2), hov.group(1), hov.group(2)):
            self.assertGreaterEqual(self._cr(sel.group(3), bg), 4.5, f"얼라이언스 고른 항목 {bg}")
        # 호드: 고른 항목은 --tog-* (COMMON_PAIRS 의 tog-ink 대비 검사가 이미 지킨다), 호드 규칙은 모두 호드 속성 안
        self.assertIn(':root[data-faction="horde"] .seg-btn[aria-checked="true"] { background: linear-gradient(var(--tog-hi), var(--tog-lo)); color: var(--tog-ink); }', self.horde)
        # 안 고른 항목과 아이콘 버튼은 상단 바 위: 글자(top-ink, top-title)가 바탕(검은 38% 덧칠한 top-hi/top-lo)에서 4.5:1 이상
        for tokens, name in ((self.dark, "horde"), (self.base, "alliance")):
            for fg in ("top-ink", "top-title", "top-muted"):
                for bg in ("top-hi", "top-lo"):
                    self.assertGreaterEqual(self._cr(tokens[fg], tokens[bg]), 4.5, f"{name} {fg}/{bg}")

    def test_dark_tokens_cover_wow_css(self):
        missing = set(self.base) - set(self.h_dark) - self.KEEP_DARK
        self.assertEqual(sorted(missing), [], "호드 다크가 덮지 않은 wow.css 토큰(의도면 KEEP_DARK 에 추가)")
        self.assertTrue(self.KEEP_DARK <= set(self.base), "KEEP_DARK 에 wow.css 에 없는 토큰이 있음")

    def test_light_tokens_cover_wow_css(self):
        missing = set(self.alli_light) - set(self.h_light) - self.KEEP_LIGHT
        self.assertEqual(sorted(missing), [], "호드 라이트가 덮지 않은 얼라이언스 라이트 토큰")
        # 시스템 라이트용 블록과 수동 라이트 블록은 같은 값
        self.assertEqual(self.h_light_media, self.h_light)

    def test_divider_is_copper_token(self):
        """구분선(.panel-head 와 .headline 아래 선)이 같은 --divider 토큰으로 호드 구리색이 된다."""
        self.assertIn("divider", self.h_dark)
        self.assertTrue(self.h_dark["divider"].startswith('url("data:image/svg+xml,'))
        self.assertNotEqual(self.h_dark["divider"], self.base["divider"])
        css = (ds.CSS_DIR / "dashboard.css").read_text(encoding="utf-8")
        self.assertIn("background: var(--divider)", css)   # .headline
        self.assertIn("background: var(--divider)", self.wow)   # .panel-head

    def test_game_box_npc_fallback_icon_contrast(self):
        """게임 상자 안 NPC 아이콘 자리표시: 호드 CSS 가 바탕을 상자색으로 바로잡아 #ffb070 글자가 4.5:1 이상."""
        self.assertRegex(self.horde, r'\.game-box \.ic-fallback\.ic-g \{ background: (#15120c);')
        style = (ds.CSS_DIR / "dashboard.css").read_text(encoding="utf-8")
        self.assertIn(".game-box .ic-fallback.ic-g { color: #ffb070; }", style)
        self.assertGreaterEqual(self._cr("#ffb070", "#15120c"), 4.5)

    def test_note_color_called_only_from_live_answer_and_latest_lookup(self):
        """자동 색 갱신은 SSE answer 와 시작할 때 최근 질문 조회에서만. 오래된 질문 상세(ensureDetail)에서는 저장값을 바꾸지 않는다."""
        js = self.js
        self.assertEqual(js.count("noteColor("), 3)   # 정의 1 + 호출 2
        def body(start, end):
            i = js.index(start)
            return js[i:js.index(end, i)]
        self.assertNotIn("noteColor", body("async function ensureDetail(", "// ------------------------------------------------------------------ 렌더 스케줄"))
        self.assertIn("noteColor(d)", body("function onAnswer(", "function onState("))
        self.assertIn("noteColor(await r.json())", body("async function colorFromLatest(", "function initColor("))
        # 시작 조회가 SSE 로 이미 정해진 색을 덮지 않고, 이력 프리패치(ensureDetail)로 최근 질문을 읽지 않는다
        self.assertIn("!colorLive", js)
        boot = body("async function bootstrap(", "// ------------------------------------------------------------------ 테마")
        self.assertIn("colorFromLatest(last.qid)", boot)
        self.assertNotIn("ensureDetail(last.qid)", boot)

    def test_race_table_has_undead_alias(self):
        self.assertIn("scourge: 'horde', undead: 'horde'", self.js)
        for tok in ("human", "dwarf", "nightelf", "gnome", "orc", "scourge", "undead", "tauren", "troll"):
            self.assertRegex(self.js, rf"\b{tok}: '(alliance|horde)'")

    def test_hardcoded_color_patches_use_defined_tokens(self):
        import re
        used = set(re.findall(r"var\(--([a-z0-9-]+)", self.horde))
        defined = set(self.h_dark) | set(self.h_light) | set(self.base)
        self.assertEqual(sorted(used - defined), [])
        # 호드 CSS 가 칠하는 토큰은 hex/rgba/url 값뿐이고 반경 규칙(4px 이하)과 보라 계열을 쓰지 않는다
        for name, val in {**self.h_dark, **self.h_light}.items():
            if val.startswith("#"):
                r, g, b = (int(val[i:i + 2], 16) for i in (1, 3, 5))
                if name in ("q-epic", "q-epic-t"):   # 인게임 영웅 품질 색(의미 색)은 진영과 무관하게 유지
                    continue
                self.assertFalse(b > r + 40 and b > g + 40 and r > 90, f"보라/남색 계열 금지: --{name} {val}")
        self.assertNotRegex(self.horde, r"border-radius|linear-gradient\([^)]*(?:#[0-9a-f]*[0-9a-f]{2}ff|purple|indigo|violet)")

    def test_assets_exist_and_are_local(self):
        import re
        for name in ("wask-icon.svg", "wask-icon-horde.svg"):
            self.assertTrue((self.root / name).is_file(), name)
        self.assertTrue((ds.CSS_DIR / "faction-horde.css").is_file())
        for name in re.findall(r"/static/([A-Za-z0-9_./-]+)", self.js):
            if "." in name:
                self.assertTrue((self.root / name).is_file(), name)
        self.assertNotRegex(self.horde, r"https?://|@import|@font-face")
        uris = re.findall(r'url\("([^"]*)"\)', self.horde)
        self.assertGreaterEqual(len(uris), 8)
        for u in uris:
            self.assertTrue(u.startswith("data:image/svg+xml,"), "호드 CSS 는 data URI 만 쓴다")
        # 바깥 url( 은 전부 위 모양(큰따옴표 data URI). 내장 SVG 안의 url(#id) 는 퍼센트 인코딩된 채라 따로 센다
        self.assertEqual(re.sub(r'url\("[^"]*"\)', "", self.horde).count("url("), 0)
        # 서버가 두 파일을 실제로 서빙(이름 규칙, 형식)
        for name in ("faction-horde.css", "wask-icon-horde.svg"):
            self.assertTrue(ds._STATIC_NAME.match(name))
            self.assertIn(Path(name).suffix, ds.CTYPES)

    def test_horde_logo_same_shape_as_master(self):
        """호드 로고는 말풍선, W, 물음표 도형(path 의 d 와 선 굵기)이 같고 색만 다르다. 문장·도끼 같은 도안을 더하지 않았다."""
        import re
        a = (self.root / "wask-icon.svg").read_text(encoding="utf-8")
        h = (self.root / "wask-icon-horde.svg").read_text(encoding="utf-8")
        shape = lambda s: re.findall(r'<(path|circle)\b[^>]*?\b(?:d|cx)="([^"]+)"', s)
        self.assertEqual(shape(a), shape(h))
        strip_color = lambda s: re.sub(r'#[0-9a-fA-F]{6}', '#', s)
        self.assertEqual(strip_color(a), strip_color(h))
        self.assertGreaterEqual(len(re.findall(r"<(?:path|circle|rect|polygon|ellipse|line|polyline)\b", h)), 4)
        self.assertNotIn("#1d3470", h)
        # docs/brand 마스터와 대시보드 사본이 같은 내용
        brand = ds.STATIC_DIR.parents[2] / "docs" / "brand" / "wask-icon-horde.svg"
        self.assertEqual(brand.read_text(encoding="utf-8"), h)

    # ---- 대비 (WCAG 2.x 상대 휘도). 실제로 글자가 놓이는 쌍만. 도구: contrast 계산은 이 파일 안에서 끝낸다.
    @staticmethod
    def _lum(h):
        def f(v):
            v /= 255
            return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
        r, g, b = (int(h.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
        return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)

    @classmethod
    def _cr(cls, a, b):
        la, lb = sorted((cls._lum(a), cls._lum(b)), reverse=True)
        return (la + 0.05) / (lb + 0.05)

    TEXT_PAIRS = [
        ("ink", "bg"), ("ink", "surface"), ("ink", "surface-2"), ("ink", "surface-3"), ("ink", "tip-bg"), ("ink", "main-bg"),
        ("ink", "head-bg"), ("ink", "sel-bg"), ("ink", "accent-soft"),
        ("muted", "surface"), ("muted", "surface-2"), ("muted", "tip-bg"), ("muted", "main-bg"), ("muted", "head-bg"),
        ("title", "surface"), ("title", "surface-2"), ("title", "main-bg"), ("title", "tip-bg"), ("title", "tab-bg"), ("title", "accent-soft"),
        ("head-ink", "head-bg"), ("head-ink", "surface-2"), ("head-ink", "surface"),
        ("link", "surface"), ("link", "surface-2"), ("link", "tip-bg"), ("link", "main-bg"),
        ("tab-ink", "tab-bg"), ("accent", "accent-soft"), ("accent", "surface"), ("em", "surface-2"),
        ("q-uncommon", "high-bg"), ("q-rare-t", "mid-bg"), ("q-poor", "low-bg"),
        ("high", "high-bg"), ("mid", "mid-bg"), ("low", "low-bg"), ("warn", "warn-bg"), ("err", "err-bg"),
        ("high", "surface"), ("err", "surface"), ("warn", "surface"),
        ("ref-s", "ref-s-bg"), ("ref-q", "ref-q-bg"), ("ref-i", "ref-i-bg"), ("ref-g", "ref-g-bg"), ("ref-m", "ref-m-bg"),
        # 토큰 쌍만으로는 놓치기 쉬운 실제 칸(검수에서 라이트 4.5 미만이던 곳): 목록 행 호버/선택 탭(surface-3) 위 글자,
        # 출처 버튼(.chip.fsrc-local 등, 패인 면 위 참조 색 글자), 아이콘 자리표시(.ic-fallback: 참조 색 칸 위 패널색 글자)
        ("title", "surface-3"), ("accent", "surface-3"), ("ink", "surface-3"), ("muted", "surface-3"), ("link", "surface-3"),
        ("ref-s", "surface-2"), ("ref-q", "surface-2"), ("ref-i", "surface-2"), ("ref-g", "surface-2"), ("ref-m", "surface-2"),
        ("surface", "ref-s"), ("surface", "ref-q"), ("surface", "ref-i"), ("surface", "ref-g"), ("surface", "ref-m"),
    ]
    COMMON_PAIRS = [  # 테마와 무관(상단 바, 버튼). 그라데이션은 양끝 모두
        ("top-ink", "top-hi"), ("top-ink", "top-lo"), ("top-muted", "top-hi"), ("top-muted", "top-lo"),
        ("top-title", "top-hi"), ("top-title", "top-lo"),
        ("btn-ink", "btn-hi"), ("btn-ink", "btn-lo"), ("btn-ink", "btn-hov-hi"), ("btn-ink", "btn-hov-lo"), ("btn-ink", "btn-act"),
        ("step-ink", "btn-hi"),
        ("ghost-ink", "ghost-hi"), ("ghost-ink", "ghost-lo"), ("ghost-ink", "ghost-hov-hi"), ("ghost-ink", "ghost-hov-lo"),
        ("tog-ink", "tog-hi"), ("tog-ink", "tog-lo"), ("tog-ink", "tog-hov-hi"), ("tog-ink", "tog-hov-lo"),
    ]

    def _check_pairs(self, tokens, pairs, name):
        n = 0
        for fg, bg in pairs:
            self.assertIn(fg, tokens, f"{name}: 토큰 없음 {fg}")
            self.assertIn(bg, tokens, f"{name}: 토큰 없음 {bg}")
            ratio = self._cr(tokens[fg], tokens[bg])
            self.assertGreaterEqual(ratio, 4.5, f"{name}: {fg} {tokens[fg]} on {bg} {tokens[bg]} = {ratio:.2f}")
            n += 1
        return n

    def test_contrast_dark(self):
        self.assertGreater(self._check_pairs(self.dark, self.TEXT_PAIRS + self.COMMON_PAIRS, "horde-dark"), 60)

    def test_contrast_light(self):
        self.assertGreater(self._check_pairs(self.light, self.TEXT_PAIRS, "horde-light"), 40)
        # 상단 바와 버튼은 라이트에서도 호드 다크 값(테마 공통)이다
        self._check_pairs(self.light, self.COMMON_PAIRS, "horde-light-common")

    def test_logo_visible_on_top_bar(self):
        """상단 바(호드) 위에서 로고 테두리가 바 그라데이션 양끝과 3:1 이상(비텍스트 대비), W 는 말풍선 바탕과 3:1, 물음표는 4.5:1 이상."""
        import re
        svg = (self.root / "wask-icon-horde.svg").read_text(encoding="utf-8")
        def grad_stops(gid):
            m = re.search(rf'id="{gid}"[^>]*>(.*?)</(?:linear|radial)Gradient>', svg, flags=re.S)
            self.assertIsNotNone(m, f"그라데이션 없음: {gid}")
            return re.findall(r'stop-color="(#[0-9a-f]{6})"', m.group(1))
        bg_stops = grad_stops("wbg")   # hi, top, bot
        ed_stops = grad_stops("wed")   # hi, mid, lo
        wl_stops = grad_stops("wwl")   # w_hi, w_mid
        wd_stops = grad_stops("wwd")   # w_lo, w_deep
        qm_stops = grad_stops("wqm")   # cream_hi, cream, cream_lo
        edge = ed_stops[1]
        cream = qm_stops[1]
        for end in ("top-hi", "top-lo"):
            self.assertGreaterEqual(self._cr(edge, self.dark[end]), 3.0, f"로고 테두리/{end}")
        for glyph, need in ((wl_stops[1], 3.0), (wd_stops[0], 3.0), (cream, 4.5)):
            for bgc in (bg_stops[1], bg_stops[2]):
                self.assertGreaterEqual(self._cr(glyph, bgc), need, f"로고 {glyph} / 바탕 {bgc}")


class PlaygroundViewTest(unittest.TestCase):
    """playground 보기(docs/36f 4절): 등록 배선, CSP·문구 규칙, 목업의 API 규칙. 브라우저 없이 코드와 목업 함수로 본다."""

    @classmethod
    def setUpClass(cls):
        cls.root = ds.STATIC_DIR
        cls.app = (cls.root / "app.js").read_text(encoding="utf-8")
        cls.js = (cls.root / "playground.js").read_text(encoding="utf-8")
        cls.css = (ds.CSS_DIR / "dashboard-playground.css").read_text(encoding="utf-8")
        cls.html = (cls.root / "index.html").read_text(encoding="utf-8")
        cls.readme = (cls.root / "README.md").read_text(encoding="utf-8")
        sys.path.insert(0, str(cls.root))
        import dev_mock
        cls.mock = dev_mock

    @classmethod
    def tearDownClass(cls):
        sys.path.remove(str(cls.root))

    def test_new_files_follow_the_csp_rules(self):
        """HTML 문자열 삽입, 문자열 코드 실행, 인라인 스타일, 외부 주소, 자체 EventSource 가 없다. 화면 글과 문서에 `칩`·이력 표현이 없다."""
        import re
        for name, text in (("playground.js", self.js), ("dashboard-playground.css", self.css)):
            for bad in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function", "setAttribute('style'", ".style.", "cssText", "EventSource"):
                self.assertNotIn(bad, text, f"{name}: {bad}")
            self.assertNotIn("칩", text, name)
            self.assertIsNone(re.search(r"https?://", text), name)
            self.assertNotIn("@import", text)
            for old in ("예전에는", "이제 "):
                self.assertNotIn(old, text, name)
        self.assertNotIn("<style", self.js)

    def test_script_parses(self):
        """파일 전체가 문법 오류 없이 읽힌다(순수 구간 시험은 나머지를 실행하지 않는다)."""
        import shutil as _sh
        import subprocess
        node = _sh.which("node")
        if not node:
            self.skipTest("node 없음")
        r = subprocess.run([node, "--check", str(self.root / "playground.js")], capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_registry_and_wiring(self):
        self.assertIn("window.WaskDash.registerView('playground'", self.js)
        self.assertIn("['playground', 'playground']", self.app)
        self.assertIn("playground: 'playground'", self.app)
        self.assertIn("playground: () => {}", self.app)                       # mark() 가 던지지 않는다
        for tag in ('<script src="/static/providers.js" defer></script>', '<script src="/static/playground.js" defer></script>'):
            self.assertIn(tag, self.html)
        self.assertLess(self.html.index("/static/app.js"), self.html.index("/static/providers.js"))
        self.assertLess(self.html.index("/static/providers.js"), self.html.index("/static/playground.js"))
        self.assertLess(self.html.index("dashboard-providers.css"), self.html.index("dashboard-playground.css"))
        self.assertLess(self.html.index("dashboard-playground.css"), self.html.index("faction-horde.css"))
        # 쓰기는 P5a 의 writeFetch 로만(보내기와 중지 두 곳), 직접 fetch 는 읽기(jget) 하나, SSE 는 등록부(onSse)로만
        self.assertEqual(self.js.count("fetch("), 1)
        self.assertEqual(self.js.count("window.WaskDash.writeFetch("), 1)                       # 쓰기는 post() 한 곳으로만 나간다
        self.assertEqual(self.js.count("post('/api/playground/"), 2)
        reg = self.js.split("window.WaskDash.registerView('playground'", 1)[1]
        for name in ("query", "stage", "progress", "part", "answer"):
            self.assertIn(f"'{name}'", reg)
        self.assertNotIn("pg_trace", self.js)
        # 질문 이력과 질문 상세의 playground 배지(P-20)
        self.assertIn("PL0[2-9ACDEFGHJKMNPQRTWXY]{3}-", self.app)
        self.assertEqual(self.app.count("pgBadge("), 2)                       # 질문 상세 머리와 질문 이력 표에서 쓴다
        self.assertEqual(self.app.count("const pgBadge ="), 1)

    def test_removed_features_are_gone(self):
        """가정 캐릭터·트레이스·세션 이력·질문 상세 링크·컨텍스트·옵션 버튼은 코드와 CSS 와 문서에 없다. 질문 본문 외의 값은 보내지 않는다."""
        for gone in ("가정 캐릭터", "트레이스", "ctxBody", "ctxLabel", "ctx:", "/api/playground/sessions", "/api/playground/trace", "?view=report", "wowf-pg-cache",
                     "cache_read", "cache_write", "persona", "followup", "localStorage"):
            self.assertNotIn(gone, self.js, gone)
        for gone in (".pg-cols", ".pg-trace", ".pg-ctx", ".pg-stages", ".pg-table", ".pg-raw", ".pg-intent"):
            self.assertNotIn(gone, self.css, gone)
        row = [l for l in self.readme.splitlines() if l.startswith("| `/?view=playground`")][0]
        for gone in ("가정 캐릭터(", "트레이스", "pg_trace"):
            self.assertNotIn(gone, row)

    def test_mock_ask_follows_the_real_entrance_rules(self):
        m = self.mock
        m.pg_reset({})
        ok = {"intent": "ask", "text": "질문", "options": {}}
        self.assertEqual(m.pg_ask({**ok, "text": ""})[1]["field"], "text")
        self.assertEqual(m.pg_ask({**ok, "extra": 1})[1]["field"], "extra")
        self.assertEqual(m.pg_ask({**ok, "options": {"cache_x": True}})[1]["field"], "options.cache_x")
        m.pg_reset({"g6": ["0"]})                      # 경로 지정을 못 받는 서비스
        self.assertEqual(m.pg_ask({**ok, "options": {"route": "claude.cli", "model": "haiku"}})[:2],
                         (400, {"error": "bad_query", "message": "질문 형식이 올바르지 않습니다: options.route", "field": "options.route"}))
        m.pg_reset({})
        # local_data 는 toggle 을 켜 준 서비스만 받는다
        self.assertEqual(m.pg_ask({**ok, "options": {"local_data": False}})[1]["field"], "options.local_data")
        m.pg_reset({"ld": ["toggle"]})
        self.assertEqual(m.pg_ask({**ok, "options": {"local_data": "x"}})[1]["field"], "options.local_data")
        m.pg_reset({})
        # 경로 지정 거부는 409 와 코드(+route, notice)
        m.prov_reset("first")
        code, out, _ = m.pg_ask({**ok, "options": {"route": "claude.oauth", "model": None}})
        self.assertEqual((code, out["error"], out["route"]), (409, "adapter_missing", "claude.oauth"))
        code, out, _ = m.pg_ask({**ok, "options": {"route": "gemini.agy", "model": None}})
        self.assertEqual((code, out["error"]), (409, "notice_required"))           # 실제 입구와 같이 전송 고지 확인 전
        m.prov_reset("allok")
        code, out, _ = m.pg_ask({**ok, "options": {"route": "claude.oauth", "model": None}})
        self.assertEqual((code, out["error"], sorted(out["notice"])), (409, "notice_required", ["group", "key", "version"]))
        code, out, _ = m.pg_ask({**ok, "options": {"route": "nope", "model": None}})
        self.assertEqual((code, out["error"], out["field"]), (400, "invalid", "options.route"))
        code, out, _ = m.pg_ask({**ok, "options": {"route": "claude.cli", "model": "nope"}})
        self.assertEqual((code, out["error"], out["field"]), (409, "invalid", "options.model"))
        self.assertEqual(m.pg_ask({**ok, "options": {"model": "haiku"}})[1]["field"], "options.model")      # 모델은 경로와 함께만
        # 한 건 거절 스위치
        for err, status in (("adapter_missing", 409), ("policy_blocked", 409), ("notice_required", 409), ("cli_missing", 409), ("cli_version_unsupported", 409),
                            ("auth_required", 409), ("route_unsupported", 409), ("setup_required", 409), ("invalid", 400)):
            m.pg_reset({"fail": [err]})
            code, out, _ = m.pg_ask(ok)
            self.assertEqual((code, out["error"]), (status, err), err)
            if err == "notice_required":
                self.assertEqual(sorted(out["notice"]), ["group", "key", "version"])
            if err == "setup_required":
                self.assertIn("reason", out)
            self.assertEqual(m.PGM["fail"], "")        # 한 건만
        m.pg_reset({"fail": ["rate"]})
        code, out, hdr = m.pg_ask(ok)
        self.assertEqual((code, hdr), (429, {"Retry-After": "7"}))
        self.assertEqual(m.pg_cancel({"qid": "PL0XXX-001"})[1]["result"], "unknown")
        self.assertEqual(m.pg_cancel({"qid": "x"})[1]["field"], "qid")
        self.assertEqual(m.pg_cancel({"qid": "PL0XXX-001", "a": 1})[1]["field"], "body")
        m.pg_reset({})

    def test_mock_accepts_a_question_without_character_values(self):
        import time as _t
        m = self.mock
        m.prov_reset("ready")
        m.pg_reset({"ld": ["toggle"], "slow": ["0.2"]})
        code, out, _ = m.pg_ask({"intent": "ask", "text": "경매장은?", "options": {"route": "claude.cli", "model": "haiku", "local_data": False}})
        self.assertEqual(code, 202, out)
        self.assertEqual(m.PGM["last"]["options"], {"route": "claude.cli", "model": "haiku", "local_data": False})
        self.assertFalse(m.PGM["last"]["has_ctx"])
        qid = out["qid"]
        for _ in range(100):
            if m.MOCK.records[qid]["status"] in ("done", "error"):
                break
            _t.sleep(0.1)
        rec = m.MOCK.records[qid]
        self.assertEqual(rec["status"], "done")
        self.assertIn("로컬 데이터를 뺐습니다", " ".join(rec["lines"]))
        self.assertNotIn("wowlocal", rec["tools"])          # 로컬 데이터를 뺀 질문은 로컬 DB 를 부르지 않는다
        m.pg_reset({})

    def test_mock_profile_option_follows_the_real_entrance(self):
        """목업도 options.profile 의 형식은 실제 입구(`_options`)로 보고, 없는 프로필은 400, 저장소가 없으면 409."""
        m = self.mock
        m.prov_reset("ready")
        m.pg_reset({"slow": ["0.1"]})
        pid = sorted(m.PROFILES)[0]
        ok = {"intent": "ask", "text": "질문", "options": {"profile": pid}}
        code, out, _ = m.pg_ask(ok)
        self.assertEqual(code, 202, out)
        self.assertEqual(out["profile"], {"used": True, "id6": pid[:6]})
        self.assertTrue({t["name"]: t for t in out["tools"]}["wowfstate"]["active"])
        self.assertEqual(m.MOCK.records[out["qid"]]["profile"], {"used": True, "id6": pid[:6]})
        code, out, _ = m.pg_ask({**ok, "session": out["session"]})
        self.assertIn(code, (202, 409))
        m.pg_reset({})
        for v in ("../../x", "ABCDEF12", 5):
            code, out, _ = m.pg_ask({**ok, "options": {"profile": v}})
            self.assertEqual((code, out["error"], out["field"]), (400, "bad_query", "options.profile"), v)
        code, out, _ = m.pg_ask({**ok, "options": {"profile": "fffffff0"}})
        self.assertEqual((code, out["error"]), (400, "profile_not_found"))
        m.pg_reset({"prof": ["0"]})
        self.assertEqual(m.pg_caps()["profile"]["available"], False)
        self.assertEqual({t["name"]: t for t in m.pg_caps()["tools"]}["wowfstate"]["reason"], m._pg.PROFILE_NONE)
        code, out, _ = m.pg_ask(ok)
        self.assertEqual((code, out["error"]), (409, "profile_unavailable"))
        m.pg_reset({})

    def test_mock_capabilities_shape(self):
        m = self.mock
        m.prov_reset("ready")
        m.pg_reset({})
        caps = m.pg_caps()
        self.assertEqual(set(caps), {"executor", "game", "tools", "grounding", "limits", "profile"})          # connect·local_data 는 시나리오에서만
        self.assertEqual(caps["profile"], {"available": True, "reason": None})
        self.assertEqual([t["name"] for t in caps["tools"]], ["wowdb", "wowlocal", "wowwiki", "wowfstate", "wowgame", "web"])
        m.pg_reset({"connect": ["1"], "ld": ["toggle"]})
        caps = m.pg_caps()
        self.assertEqual(caps["local_data"], {"present": True, "reason": "", "toggle": True})
        self.assertEqual(set(caps["connect"]), {"ready", "setup", "routes"})
        self.assertEqual(set(caps["connect"]["routes"][0]), {"id", "label", "ready", "reason", "web"})
        m.pg_reset({"ld": ["absent"]})
        self.assertEqual(m.pg_caps()["local_data"]["present"], False)
        self.assertTrue(m.pg_caps()["local_data"]["reason"])
        m.pg_reset({})


class UsageViewTest(unittest.TestCase):
    """구독 사용량(docs/36h 7절) 화면: usage.js 의 순수 구간(node), CSP·문구 규칙, 배선, 목업 /api/usage."""

    NAMES = ("usage",)

    @classmethod
    def setUpClass(cls):
        import re
        import shutil as _sh
        cls.node = _sh.which("node")
        cls.root = ds.STATIC_DIR
        cls.js = (cls.root / "usage.js").read_text(encoding="utf-8")
        cls.css = (ds.CSS_DIR / "dashboard-usage.css").read_text(encoding="utf-8")
        cls.html = (cls.root / "index.html").read_text(encoding="utf-8")
        cls.pjs = (cls.root / "providers.js").read_text(encoding="utf-8")
        cls.pg = (cls.root / "playground.js").read_text(encoding="utf-8")
        cls.blocks = {m.group(1): m.group(2) for m in re.finditer(r"// @pure-start (\w+)[^\n]*\n(.*?)// @pure-end \1", cls.js, re.S)}
        sys.path.insert(0, str(cls.root))
        import dev_mock
        cls.mock = dev_mock

    @classmethod
    def tearDownClass(cls):
        sys.path.remove(str(cls.root))

    def _run(self, body):
        import subprocess
        if not self.node:
            self.skipTest("node 없음")
        self.assertEqual(set(self.blocks), set(self.NAMES))
        script = self.blocks["usage"] + "\nprocess.stdout.write(JSON.stringify((() => {\n" + body + "\n})()));\n"
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "case.js"
            f.write_text(script, encoding="utf-8")
            r = subprocess.run([self.node, str(f)], cwd=d, capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    # ---- 순수 구간
    def test_level_boundaries(self):
        r = self._run("""
          const L = (p, s) => levelOf(p, s);
          return { a: [L(0), L(69), L(70), L(89), L(90), L(100), L(null)],
                   fallback: [L(null, 'warn'), L(null, 'full'), L(null, 'ok'), L(null, null), L(undefined, 'full')],
                   pctWins: L(50, 'full'),
                   txt: [pctText(42.4, 'ok'), pctText(100, 'full'), pctText(null, 'full'), pctText(null, 'warn'), pctText(null, null), pctText(130, null), pctText(-3, null)],
                   bar: [barValue(42.4), barValue(null, 'full'), barValue(null, 'warn'), barValue(null, null), barValue(250), barValue(-4)] };""")
        self.assertEqual(r["a"], ["ok", "ok", "warn", "warn", "danger", "danger", "none"])          # 70 은 주의, 90 은 위험, 모르면 없음
        self.assertEqual(r["fallback"], ["warn", "danger", "ok", "none", "danger"])                 # 퍼센트를 모르면 창 상태로
        self.assertEqual(r["pctWins"], "ok")                                                         # 퍼센트가 있으면 퍼센트가 이긴다
        self.assertEqual(r["txt"], ["42%", "100%", "한도 도달", "주의", "—", "100%", "0%"])
        self.assertEqual(r["bar"], [42, 100, 70, 0, 100, 0])

    def test_time_text(self):
        r = self._run("""
          const now = 1000000;
          return { remain: [fmtRemain(now + 2 * 3600 + 13 * 60, now), fmtRemain(now + 3 * 3600, now), fmtRemain(now + 5 * 60 + 30, now), fmtRemain(now + 20, now),
                            fmtRemain(now + 4 * 86400 + 3600, now), fmtRemain(now + 2 * 86400, now), fmtRemain(now - 1, now), fmtRemain(now, now), fmtRemain(null, now), fmtRemain(now + 5, null)],
                   ago: [fmtAgo(now - 12 * 60, now), fmtAgo(now - 3600, now), fmtAgo(now - 3600 - 5 * 60, now), fmtAgo(now - 10, now), fmtAgo(now + 100, now), fmtAgo(now - 2 * 86400, now), fmtAgo(null, now)] };""")
        self.assertEqual(r["remain"], ["2시간 13분 뒤", "3시간 뒤", "5분 뒤", "1분 안에 리셋", "4일 1시간 뒤", "2일 뒤", "리셋됨(확인 전)", "리셋됨(확인 전)", "", ""])
        self.assertEqual(r["ago"], ["12분 전 값", "1시간 전 값", "1시간 5분 전 값", "방금 받은 값", "방금 받은 값", "2일 전 값", ""])

    def test_reset_passed_and_ordering(self):
        r = self._run("""
          const now = 1000000;
          const v = { route: 'codex.cli', state: 'ok', provider: 'Codex', binding: 'week', as_of: now - 200, source: 'command', stale: false,
            windows: [ { id: '5h', label: '5시간', used_pct: 95, resets_at: now - 60, status: 'warn', reset_passed: true, scope: null },
                       { id: 'week', label: '주간', used_pct: 31, resets_at: now + 5 * 86400, status: 'ok', reset_passed: false, scope: null } ] };
          const m = viewModel(v, now);
          const allPassed = viewModel({ route: 'codex.cli', state: 'ok', provider: 'Codex', binding: null, windows: [v.windows[0]], pct: null }, now);
          const order = orderWindows([{ id: 'a' }, { id: 'b' }, { id: 'c' }, null, 5]).map((w) => w.id);
          return { main: m.main && m.main.id, mainPct: m.text, ids: m.windows.map((w) => w.id), passed: m.windows[0].passed, passedLevel: m.windows[0].level,
                   passedText: [m.windows[0].pctText, m.windows[0].remain, m.windows[0].value], summary: summaryText(v, now), title: titleText(v, now),
                   allPassed: [allPassed.main, allPassed.message, summaryText({ route: 'codex.cli', state: 'ok', provider: 'Codex', binding: null, windows: [v.windows[0]] }, now)],
                   order, orderNone: orderWindows(null), basis: m.windows.map((w) => w.basis) };""")
        self.assertEqual(r["main"], "week")                      # 리셋 지난 창은 binding 이 아니다(서비스가 binding 에서 뺀다)
        self.assertEqual(r["mainPct"], "31%")
        self.assertEqual(r["ids"], ["5h", "week"])               # 서비스가 준 순서 그대로(막대 창은 기준 표시로 알린다)
        self.assertEqual(r["basis"], [False, True])
        self.assertTrue(r["passed"])
        self.assertEqual(r["passedLevel"], "none")               # 마지막 값(95%)을 위험으로 칠하지 않는다
        self.assertEqual(r["passedText"], ["—", "리셋됨(확인 전)", 0])
        self.assertEqual(r["summary"], "Codex · 31%")
        self.assertRegex(r["title"], r"주간 31% 사용 · 69% 남음 · 5일 뒤 \(\d{1,2}/\d{1,2} \d{2}:\d{2}\) · 기준")
        self.assertIn("5시간 — · 리셋됨(확인 전)", r["title"])
        self.assertIn("3분 전 값", r["title"])
        self.assertEqual(r["allPassed"], [None, "모든 창이 리셋됐습니다(새 값을 받기 전)", ""])
        self.assertEqual(r["order"], ["a", "b", "c"])
        self.assertEqual(r["orderNone"], [])

    def test_binding_is_taken_from_service_and_warn_badge(self):
        r = self._run("""
          const now = 1000000;
          const W = (id, label, pct, ro, extra) => Object.assign({ id, label, used_pct: pct, resets_at: now + ro, status: null, reset_passed: false, scope: null }, extra || {});
          // 5시간 20%(리셋 이름), 주간 91%: 막대는 서비스가 정한 5시간, 퍼센트가 큰 주간을 고르지 않는다
          const v = { route: 'claude.cli', state: 'ok', provider: 'Claude', binding: '5h', warn: true, level: 'ok', pct: 20, source: 'event', as_of: now - 30,
                      windows: [W('5h', '5시간', 20, 7000), W('week', '주간', 91, 300000), W('seven_day_fable_5', 'seven_day_fable_5', 25, 300000)] };
          const m = viewModel(v, now);
          const noWarn = viewModel(Object.assign({}, v, { warn: false }), now);
          const wrongWarn = viewModel(Object.assign({}, v, { warn: 'yes', binding: null }), now);
          return { main: m.main.id, text: m.text, level: m.level, warn: m.warn, noWarn: noWarn.warn, wrongWarn: wrongWarn.warn,
                   basis: m.windows.map((w) => w.basis), labels: m.windows.map((w) => w.label), pcts: m.windows.map((w) => w.pctText),
                   levels: m.windows.map((w) => w.level), summary: summaryText(v, now), summaryNo: summaryText(Object.assign({}, v, { warn: false }), now),
                   title: titleText(v, now).split('\\n') };""")
        self.assertEqual((r["main"], r["text"], r["level"]), ("5h", "20%", "ok"))     # 막대 색은 막대에 보이는 창의 퍼센트
        self.assertTrue(r["warn"])
        self.assertFalse(r["noWarn"])
        self.assertFalse(r["wrongWarn"])                                             # true 만 경고(문자열·막대 창 없음은 아니다)
        self.assertEqual(r["basis"], [True, False, False])
        self.assertEqual(r["labels"], ["5시간", "주간", "seven_day_fable_5"])        # 모르는 창 종류는 원문 라벨 그대로
        self.assertEqual(r["pcts"], ["20%", "91%", "25%"])
        self.assertEqual(r["levels"], ["ok", "danger", "ok"])                        # 창마다 자기 퍼센트로 색
        self.assertEqual(r["summary"], "Claude · 20% !")
        self.assertEqual(r["summaryNo"], "Claude · 20%")
        self.assertIn("다른 창이 90% 이상입니다", r["title"])
        self.assertTrue(r["title"][0].endswith("기준"))
        self.assertFalse(any(t.endswith("기준") for t in r["title"][1:3]))

    def test_variable_window_count_and_unknown_pct(self):
        r = self._run("""
          const now = 1000000;
          const mk = (n) => ({ route: 'codex.cli', state: 'ok', provider: 'Codex', binding: 'w0', warn: false, windows: Array.from({ length: n }, (_, i) =>
            ({ id: 'w' + i, label: i === 1 ? '3시간' : '창' + i, used_pct: i === 2 ? null : 10 * i, resets_at: now + 100 * (i + 1), status: null, reset_passed: false, scope: null })) });
          const counts = [1, 2, 3, 6].map((n) => viewModel(mk(n), now).windows.length);
          const m = viewModel(mk(3), now);
          const bare = viewModel({ route: 'x', state: 'ok', binding: 'a', windows: [{ id: 'a' }, { id: 'b', used_pct: null }] }, now);
          return { counts, labels: m.windows.map((w) => w.label), pcts: m.windows.map((w) => w.pctText), levels: m.windows.map((w) => w.level),
                   bare: [bare.main && bare.main.pctText, bare.windows.map((w) => w.label), bare.windows.map((w) => w.remain)] };""")
        self.assertEqual(r["counts"], [1, 2, 3, 6])
        self.assertEqual(r["labels"], ["창0", "3시간", "창2"])
        self.assertEqual(r["pcts"], ["0%", "10%", "—"])                              # 사용량을 모르는 창은 줄표(가득 찬 것으로 그리지 않는다)
        self.assertEqual(r["levels"], ["ok", "ok", "none"])
        self.assertEqual(r["bare"], ["—", ["a", "b"], ["", ""]])                     # 필드가 빠진 창도 오류 없이

    def test_used_remaining_detail_and_reset_with_date(self):
        r = self._run("""
          const now = 1700000000;
          const W = (o) => Object.assign({ id: '5h', label: '5시간', used_pct: 42, resets_at: now + 7980, status: 'ok', reset_passed: false, scope: null }, o);
          const m = (w) => winModel(w, now, null);
          const far = m(W({ resets_at: now + 2 * 86400 + 3600 }));
          const edge = m(W({ resets_at: now + 86400 }));
          const over = m(W({ resets_at: now + 86400 + 60 }));
          const d = new Date((now + 2 * 86400 + 3600) * 1000);
          const z = (n) => String(n).padStart(2, '0');
          return { det: m(W()).detail, remain: m(W()).remain, zero: m(W({ used_pct: 0 })).detail, full100: m(W({ used_pct: 100 })).detail,
                   unk: m(W({ used_pct: null, status: null })).detail, unkFull: m(W({ used_pct: null, status: 'full' })).detail,
                   passed: m(W({ used_pct: null, status: null, reset_passed: true })).detail, passedRemain: m(W({ reset_passed: true, used_pct: null })).remain,
                   far: far.remain, farDate: `${d.getMonth() + 1}/${d.getDate()} ${z(d.getHours())}:${z(d.getMinutes())}`, edge: edge.remain, over: over.remain,
                   fmtDate: fmtDate(now + 2 * 86400 + 3600) === `${d.getMonth() + 1}/${d.getDate()} ${z(d.getHours())}:${z(d.getMinutes())}`, none: [fmtDate(null), fmtReset(null, now), fmtReset(now + 10, null)] };""")
        self.assertEqual(r["det"], "42% 사용 · 58% 남음")
        self.assertEqual(r["remain"], "2시간 13분 뒤")
        self.assertEqual((r["zero"], r["full100"]), ("0% 사용 · 100% 남음", "100% 사용 · 0% 남음"))
        self.assertEqual((r["unk"], r["unkFull"]), ("—", "한도 도달"))
        self.assertEqual((r["passed"], r["passedRemain"]), ("—", "리셋됨(확인 전)"))
        self.assertEqual(r["far"], f"2일 1시간 뒤 ({r['farDate']})")                    # 하루 넘게 남으면 날짜 병기
        self.assertEqual(r["edge"], "1일 뒤")                                           # 정확히 24시간은 날짜 없음
        self.assertRegex(r["over"], r"^1일 뒤 \(\d{1,2}/\d{1,2} \d{2}:\d{2}\)$")
        self.assertTrue(r["fmtDate"])
        self.assertEqual(r["none"], ["", "", ""])

    def test_limit_text_replaces_bar(self):
        r = self._run("""
          const now = 1700000000;
          const base = { route: 'codex.cli', state: 'ok', provider: 'Codex', binding: '5h', source: 'command', as_of: now - 30, stale: false };
          const lim = (o) => Object.assign({ id: '5h', label: '5시간', used_pct: 100, resets_at: now + 2 * 3600 + 13 * 60, status: 'full', reset_passed: false, scope: null }, o);
          const a = viewModel(Object.assign({}, base, { windows: [lim()], pct: 100, level: 'danger' }), now);
          const b = viewModel(Object.assign({}, base, { windows: [lim({ used_pct: null })] }), now);
          const c = viewModel(Object.assign({}, base, { windows: [lim({ resets_at: null })] }), now);
          const day = viewModel(Object.assign({}, base, { windows: [lim({ resets_at: now + 3 * 86400 })] }), now);
          const soon = viewModel(Object.assign({}, base, { windows: [lim({ resets_at: now + 20 })] }), now);
          const under = viewModel(Object.assign({}, base, { windows: [lim({ used_pct: 99, status: 'ok' })] }), now);
          return { a: [a.limit, a.text, a.level, a.main.atLimit], summary: summaryText(Object.assign({}, base, { windows: [lim()] }), now), b: [b.limit, b.text], c: [c.limit, c.text],
                   day: day.text, soon: soon.text, under: [under.limit, under.text], title: titleText(Object.assign({}, base, { windows: [lim()] }), now) };""")
        self.assertEqual(r["a"], [True, "한도 도달, 2시간 13분 뒤 리셋", "danger", True])
        self.assertEqual(r["summary"], "Codex · 한도 도달, 2시간 13분 뒤 리셋")
        self.assertEqual(r["b"], [True, "한도 도달, 2시간 13분 뒤 리셋"])              # 퍼센트를 몰라도 상태가 full 이면 한도 도달
        self.assertEqual(r["c"], [True, "한도 도달"])                                  # 리셋을 모르면 문구만
        self.assertRegex(r["day"], r"^한도 도달, 3일 뒤 리셋 \(\d{1,2}/\d{1,2} \d{2}:\d{2}\)$")
        self.assertEqual(r["soon"], "한도 도달, 1분 안에 리셋")
        self.assertEqual(r["under"], [False, "99%"])                                    # 99% 는 막대
        self.assertIn("5시간 100% 사용 · 0% 남음", r["title"])

    def test_exhaust_and_extra_lines(self):
        r = self._run("""
          const now = 1700000000;
          const W = (id, label, pct, ex) => ({ id, label, used_pct: pct, resets_at: now + 4 * 3600, status: null, reset_passed: false, scope: null, exhaust: ex });
          const v = { route: 'claude.cli', state: 'ok', provider: 'Claude', binding: '5h', source: 'event', as_of: now - 90000, stale: false, extra: true, warn: false,
                      windows: [W('5h', '5시간', 40, true), W('week', '주간', 10, false)] };
          const m = viewModel(v, now);
          const plain = viewModel(Object.assign({}, v, { extra: false, windows: [W('5h', '5시간', 40, 'yes')] }), now);
          const passed = viewModel({ route: 'x', state: 'ok', binding: 'b', windows: [Object.assign(W('a', 'A', null, true), { reset_passed: true }), W('b', 'B', 5, false)] }, now);
          return { ex: m.windows.map((w) => w.exhaust), extra: m.extra, level: m.level, text: m.text, title: titleText(v, now).split('\\n'),
                   plainEx: plain.windows[0].exhaust, plainExtra: plain.extra, passedEx: passed.windows[0].exhaust, stale: m.stale, asOf: m.asOf };""")
        self.assertEqual(r["ex"], [True, False])
        self.assertTrue(r["extra"])
        self.assertEqual((r["level"], r["text"]), ("ok", "40%"))                       # 소진 예상은 막대 색·글자를 바꾸지 않는다
        self.assertIn("5시간: 이 속도면 리셋 전 소진 예상", r["title"])
        self.assertNotIn("주간: 이 속도면 리셋 전 소진 예상", r["title"])
        self.assertIn("추가 사용량 사용 중", r["title"])
        self.assertFalse(r["plainEx"])                                                  # true 만 인정(문자열은 아니다)
        self.assertFalse(r["plainExtra"])
        self.assertFalse(r["passedEx"])                                                 # 리셋이 지난 창은 예상하지 않는다
        self.assertFalse(r["stale"])                                                    # 이벤트 값은 나이로 흐려지지 않는다(나이 글만)
        self.assertEqual(r["asOf"], "1일 전 값")

    def test_state_messages_and_stale(self):
        r = self._run("""
          const now = 1000000;
          const M = (o) => viewModel(Object.assign({ route: 'claude.cli', provider: 'Claude', windows: [], binding: null }, o), now);
          return { unsupported: M({ route: 'claude.oauth', state: 'unsupported' }).message, notReady: M({ route: 'gemini.agy', state: 'not_ready' }).message,
                   emptyEvent: M({ state: 'empty', source: 'event' }).message, emptyCmd: M({ route: 'codex.cli', state: 'empty', source: 'command' }).message,
                   emptyAgy: M({ route: 'gemini.agy', state: 'empty' }).message, okNoWin: M({ state: 'ok' }).message,
                   sumEmpty: summaryText({ route: 'claude.cli', state: 'empty' }, now), sumUnsup: summaryText({ route: 'claude.oauth', state: 'unsupported' }, now),
                   stale: M({ state: 'ok', stale: true, as_of: now - 2400, source: 'event', binding: '5h', windows: [{ id: '5h', label: '5시간', used_pct: 42, resets_at: now + 600, status: 'ok' }] }),
                   titleMsg: titleText({ route: 'claude.cli', state: 'empty', source: 'event' }, now), nullV: viewModel(null, now).state, pick: [pickRoute({ routes: [{ route: 'a' }, { route: 'b' }] }, 'b'), pickRoute({ routes: [] }, 'x'), pickRoute(null, 'x')] };""")
        self.assertEqual(r["unsupported"], "이 경로는 사용량을 알 수 없습니다")
        self.assertEqual(r["notReady"], "로그인하면 사용량을 보입니다")
        self.assertEqual(r["emptyEvent"], "아직 받은 값이 없습니다. 질문을 한 번 하면 채워집니다")
        self.assertEqual(r["emptyCmd"], "곧 받아옵니다")
        self.assertEqual(r["emptyAgy"], "곧 받아옵니다")
        self.assertEqual(r["okNoWin"], "받은 창이 없습니다")
        self.assertEqual((r["sumEmpty"], r["sumUnsup"]), ("", ""))
        st = r["stale"]
        self.assertTrue(st["stale"])
        self.assertEqual((st["asOf"], st["level"], st["text"]), ("40분 전 값", "ok", "42%"))
        self.assertIn("질문 중에 받은 값", st["eventNote"])
        self.assertEqual(r["titleMsg"], "아직 받은 값이 없습니다. 질문을 한 번 하면 채워집니다")
        self.assertEqual(r["nullV"], "")
        self.assertEqual(r["pick"], [{"route": "b"}, None, None])

    # ---- 규칙·배선
    def test_files_follow_the_csp_rules(self):
        import re
        for name, text in (("usage.js", self.js), ("dashboard-usage.css", self.css)):
            for bad in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function", "setAttribute('style'", ".style.", "cssText", "EventSource"):
                self.assertNotIn(bad, text, f"{name}: {bad}")
            self.assertNotIn("칩", text, name)
            self.assertIsNone(re.search(r"https?://", text), name)
            self.assertNotIn("@import", text)
            for old in ("예전에는", "이제 "):
                self.assertNotIn(old, text, name)
        self.assertNotIn("style:", self.js)                                  # h() 속성으로 인라인 스타일을 넣지 않는다
        self.assertEqual(self.js.count("fetch("), 1)                       # 읽기 한 곳(GET /api/usage)
        self.assertNotIn("writeFetch", self.js)
        self.assertNotIn("<style", self.js)
        for tok in ("계정", "이메일", "토큰"):                             # 화면에는 계정·플랜·토큰 값을 쓰지 않는다
            self.assertNotIn(tok, self.js.split("// @pure-end usage", 1)[1], tok)

    def test_script_parses(self):
        import shutil as _sh
        import subprocess
        node = _sh.which("node")
        if not node:
            self.skipTest("node 없음")
        for name in ("usage.js", "providers.js", "playground.js"):
            r = subprocess.run([node, "--check", str(self.root / name)], capture_output=True, text=True, encoding="utf-8", timeout=30)
            self.assertEqual(r.returncode, 0, f"{name}: {r.stderr}")

    def test_wiring(self):
        self.assertIn('<script src="/static/usage.js" defer></script>', self.html)
        self.assertLess(self.html.index("/static/app.js"), self.html.index("/static/usage.js"))
        self.assertLess(self.html.index("/static/usage.js"), self.html.index("/static/providers.js"))
        self.assertLess(self.html.index("/static/usage.js"), self.html.index("/static/playground.js"))
        self.assertLess(self.html.index("dashboard-playground.css"), self.html.index("dashboard-usage.css"))
        self.assertLess(self.html.index("dashboard-usage.css"), self.html.index("faction-horde.css"))
        self.assertIn('id="usage-line"', self.html)
        self.assertLess(self.html.index('id="game"'), self.html.index('id="usage-line"'))
        self.assertLess(self.html.index('id="usage-line"'), self.html.index('id="running"'))
        self.assertEqual(self.js.count("POLL_MS = 20000"), 1)
        self.assertIn("document.hidden", self.js)                              # 보이지 않는 동안은 읽지 않는다
        self.assertIn("window.WaskUsage = Object.freeze(", self.js)
        for fn in ("subscribe", "unsubscribe", "get:"):
            self.assertIn(fn, self.js.split("window.WaskUsage = Object.freeze(", 1)[1])
        # 카드와 playground 는 usage.js 가 없어도 그려진다(전역 확인 뒤에만 쓴다), 서명에 사용량이 들어간다
        self.assertIn("window.WaskUsage", self.pjs)
        self.assertIn("P.usage && [P.usage.routes", self.pjs)
        self.assertIn("usageBlock(r),", self.pjs)
        self.assertIn("e.usage", self.pg)
        self.assertIn("function renderUsage()", self.pg)
        self.assertEqual(self.pjs.count("fetch("), 1)                          # 사용량 읽기는 usage.js 한 곳, 카드는 직접 읽지 않는다
        self.assertEqual(self.pg.count("fetch("), 1)

    def test_css_uses_tokens_only(self):
        import re
        self.assertIsNone(re.search(r"#[0-9a-fA-F]{3,8}\b", self.css), "색 값은 토큰만")
        self.assertNotIn("rgb(", self.css)
        for tok in ("--bar-ok", "--warn", "--err", "--muted", "--line"):
            self.assertIn(tok, self.css)
        self.assertIn("#usage-line[hidden]", self.css)
        self.assertIn(".us-warn", self.css)
        self.assertIn(".us-win-basis", self.css)
        for cls in (".us-limit", ".us-win-ex", ".us-note", ".us-win-detail"):
            self.assertIn(cls, self.css)
        self.assertIn(".pg-usage[hidden]", self.css)

    # ---- 목업
    def test_mock_usage_covers_every_state(self):
        m = self.mock
        m.USAGE["scenario"] = "ok"
        v = m.usage_view()
        self.assertEqual(v["schema"], 1)
        self.assertEqual([r["route"] for r in v["routes"]], ["claude.cli", "gemini.agy", "codex.cli"])
        by = {r["route"]: r for r in v["routes"]}
        cc = by["claude.cli"]
        self.assertEqual((cc["state"], cc["source"], cc["binding"]), ("ok", "event", "5h"))
        self.assertEqual([w["id"] for w in cc["windows"]][:2], ["5h", "week"])
        self.assertEqual((cc["pct"], cc["level"], cc["warn"]), (20, "ok", True))        # 막대는 가까운 5시간 20%, 주간 91% 는 경고 표시
        self.assertIn("seven_day_fable_5", [w["id"] for w in cc["windows"]])
        self.assertTrue(by["gemini.agy"]["stale"])
        self.assertEqual(len(by["gemini.agy"]["windows"]), 4)
        self.assertIn(None, [w["used_pct"] for w in by["gemini.agy"]["windows"]])        # 사용량 모름 창
        self.assertFalse(by["gemini.agy"]["warn"])
        self.assertTrue(any(w["reset_passed"] for w in by["codex.cli"]["windows"]))
        self.assertEqual(len(by["codex.cli"]["windows"]), 3)
        self.assertEqual(by["codex.cli"]["binding"], "m180")                             # 리셋이 지난 창은 빼고 가장 이른 창
        m.USAGE["scenario"] = "empty"
        e = {r["route"]: r for r in m.usage_view()["routes"]}
        self.assertEqual((e["claude.cli"]["state"], e["codex.cli"]["state"], e["gemini.agy"]["state"]), ("empty", "empty", "not_ready"))
        m.USAGE["scenario"] = "state"
        s = {r["route"]: r for r in m.usage_view()["routes"]}
        self.assertEqual((s["claude.cli"]["pct"], s["claude.cli"]["level"]), (None, "warn"))
        self.assertEqual((s["codex.cli"]["pct"], s["codex.cli"]["level"], s["codex.cli"]["binding"]), (100, "danger", "5h"))
        self.assertEqual((s["gemini.agy"]["binding"], s["gemini.agy"]["level"], s["gemini.agy"]["warn"]), ("week", "danger", False))     # 한도에 닿은 창이 이긴다(막대 창이 그 창이라 경고 표시는 없다)
        m.USAGE["scenario"] = "ok"
        for r in v["routes"]:                                                    # 응답 모양: 계정·토큰 필드 없음
            self.assertEqual(set(r), {"route", "provider", "model", "tier", "tier_label", "effort", "effort_label", "as_of", "source", "stale", "state", "windows", "binding", "pct", "level", "warn", "extra"})
            for w in r["windows"]:
                self.assertEqual(set(w), {"id", "label", "used_pct", "resets_at", "status", "reset_passed", "scope", "exhaust"})

    def test_mock_rules_scenario(self):
        m = self.mock
        try:
            m.USAGE["scenario"] = "rules"
            by = {r["route"]: r for r in m.usage_view()["routes"]}
        finally:
            m.USAGE["scenario"] = "ok"
        cc = by["claude.cli"]
        self.assertEqual((cc["binding"], cc["pct"], cc["level"], cc["extra"]), ("5h", 100, "danger", True))
        self.assertEqual(cc["windows"][0]["status"], "full")
        self.assertFalse(cc["stale"])                                                    # 이벤트 값은 나이로 오래됨이 아니다
        cx = by["codex.cli"]
        self.assertTrue([w for w in cx["windows"] if w["id"] == "5h"][0]["exhaust"])
        passed = [w for w in cx["windows"] if w["reset_passed"]]
        self.assertEqual([(w["id"], w["used_pct"], w["status"]) for w in passed], [("m180", None, None)])     # 리셋 지난 창은 퍼센트가 없다
        self.assertFalse(by["gemini.agy"]["extra"])
        self.assertTrue(any(w["resets_at"] - by["gemini.agy"]["as_of"] > 86400 for w in by["gemini.agy"]["windows"]))

    def test_mock_serves_usage_and_static(self):
        import re
        src = (self.root / "dev_mock.py").read_text(encoding="utf-8")
        self.assertIn('"usage.js": "text/javascript; charset=utf-8"', src)
        self.assertIn('"dashboard-usage.css"', src)
        self.assertIn('if p == "/api/usage":', src)
        self.assertIn("/api/__mock/usage", src)
        self.assertIsNotNone(re.search(r'CSS_FILES = \(.*"dashboard-playground\.css", "dashboard-usage\.css", "faction-horde\.css"\)', src))


class PlaygroundNodeTests(unittest.TestCase):
    """playground.js 의 `@pure-start` 구간(요청 본문, 키 동작, 경로 선택, 로컬 데이터, 오류 문구, 질문 상태)을 node 로 실행해 값을 단언한다."""

    NAMES = ("pgbase", "pgreq", "pgroute", "pglocal", "pgprof", "pgerr", "pgturn")

    @classmethod
    def setUpClass(cls):
        import re
        import shutil as _sh
        cls.node = _sh.which("node")
        cls.src = (ds.STATIC_DIR / "playground.js").read_text(encoding="utf-8")
        cls.blocks = {m.group(1): m.group(2) for m in re.finditer(r"// @pure-start (\w+)[^\n]*\n(.*?)// @pure-end \1", cls.src, re.S)}

    def _run(self, body):
        import subprocess
        if not self.node:
            self.skipTest("node 없음")
        self.assertEqual(set(self.blocks), set(self.NAMES))
        code = "\n".join(self.blocks[n] for n in self.NAMES)
        script = code + "\nprocess.stdout.write(JSON.stringify((() => {\n" + body + "\n})()));\n"
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "case.js"
            f.write_text(script, encoding="utf-8")
            r = subprocess.run([self.node, str(f)], cwd=d, capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_ask_body_sends_only_the_question_and_chosen_options(self):
        """기본 경로는 options 에 route·model 키가 없다. 캐릭터(ctx)와 옛 옵션 키는 보내지 않는다. local_data 는 toggle 이 켜진 때만 보낸다."""
        r = self._run("""
          const base = { text: '  경매장?  ', session: null, route: '', model: null, localToggle: false, localOn: true, devMode: true };
          const d = askBody(base);
          const s = askBody(Object.assign({}, base, { session: 'PL0K7Q', route: 'claude.cli', model: 'sonnet' }));
          const n = askBody(Object.assign({}, base, { route: 'codex.cli', model: null })).options;
          const e = askBody(Object.assign({}, base, { route: 'codex.cli', model: '' })).options;
          const lt = askBody(Object.assign({}, base, { localToggle: true, localOn: true })).options;
          const lf = askBody(Object.assign({}, base, { localToggle: true, localOn: false })).options;
          const lo = askBody(Object.assign({}, base, { localToggle: false, localOn: false })).options;
          const lu = askBody(Object.assign({}, base, { localToggle: undefined, localOn: false })).options;
          const both = askBody(Object.assign({}, base, { route: 'claude.cli', model: 'haiku', localToggle: true, localOn: false })).options;
          const off = askBody(Object.assign({}, base, { devMode: false, route: 'claude.cli', model: 'sonnet', effort: 'high' })).options;
          const unset = askBody(Object.assign({}, base, { devMode: undefined, route: 'claude.cli', model: 'sonnet', effort: 'high' })).options;
          return { d, dkeys: Object.keys(d).sort(), s, n, e, lt, lf, lo, lu, both, off, unset };""")
        self.assertEqual(r["d"], {"intent": "ask", "text": "경매장?", "options": {}})
        self.assertEqual(r["dkeys"], ["intent", "options", "text"])
        self.assertEqual(r["s"], {"intent": "ask", "text": "경매장?", "options": {"route": "claude.cli", "model": "sonnet"}, "session": "PL0K7Q"})
        self.assertEqual(r["n"], {"route": "codex.cli", "model": None})
        self.assertEqual(r["e"], {"route": "codex.cli", "model": None})
        self.assertEqual((r["lt"], r["lf"]), ({"local_data": True}, {"local_data": False}))
        self.assertEqual((r["lo"], r["lu"]), ({}, {}))
        self.assertEqual(r["both"], {"route": "claude.cli", "model": "haiku", "local_data": False})
        self.assertEqual(r["off"], {"route": "claude.cli"})        # 개발 모드가 꺼지면 화면에 남은 모델·깊이 선택은 보내지 않는다(서비스가 그 경로에 기억한 값)
        self.assertEqual(r["unset"], {"route": "claude.cli"})      # 스위치 값을 모르면 꺼짐으로 본다

    def test_web_off_note_follows_the_route_flag_from_the_server(self):
        """connect.routes[].web 가 false 인 경로(지정한 경로, 없으면 기본 경로)에서만 웹 검색 불가 한 줄을 보인다. 서버가 안 알려 주면(null) 말하지 않는다."""
        r = self._run(self.PROV + """
          const conn = (web) => ({ ready: true, setup: { needed: false, reason: null }, routes: [
            { id: 'claude.cli', label: 'c', ready: true, reason: null, web: web.cli }, { id: 'claude.oauth', label: 'o', ready: true, reason: null, web: web.oauth },
            { id: 'codex.cli', label: 'x', ready: true, reason: null, web: web.codex }] });
          const mk = (web) => routeChoices(prov, conn(web));
          const on = mk({ cli: true, oauth: false, codex: true });
          const unknown = routeChoices(prov, { ready: true, routes: [{ id: 'claude.oauth', label: 'o', ready: true, reason: null }] });
          const only = routeChoices(null, { ready: true, routes: [{ id: 'claude.oauth', label: 'o', ready: true, reason: null, web: false }, { id: 'claude.cli', label: 'c', ready: true, reason: null, web: true }] });
          return {
            flags: on.map((c) => [c.id, c.web]).filter((x) => ['claude.cli', 'claude.oauth', 'codex.cli', 'gemini.agy'].indexOf(x[0]) >= 0),
            chosenOff: routeWebOff(on, 'claude.oauth', prov), chosenOn: routeWebOff(on, 'claude.cli', prov),
            defaultOn: routeWebOff(on, '', prov),
            defaultOff: routeWebOff(on, '', Object.assign({}, prov, { selection: { route: 'claude.oauth', model: null } })),
            noSelection: routeWebOff(on, '', Object.assign({}, prov, { selection: { route: null } })), noProv: routeWebOff(on, '', null),
            unknownOauth: routeWebOff(unknown, 'claude.oauth', prov), unknownMissing: routeWebOff(unknown, 'nope', prov),
            onlyOff: routeWebOff(only, 'claude.oauth', null), onlyOn: routeWebOff(only, 'claude.cli', null),
            note: WEB_OFF_NOTE,
          };""")
        self.assertEqual(r["flags"], [["claude.oauth", False], ["claude.cli", True], ["gemini.agy", None], ["codex.cli", True]])
        self.assertEqual((r["chosenOff"], r["chosenOn"]), (True, False))
        self.assertEqual((r["defaultOn"], r["defaultOff"], r["noSelection"], r["noProv"]), (False, True, False, False))
        self.assertEqual((r["unknownOauth"], r["unknownMissing"]), (False, False))
        self.assertEqual((r["onlyOff"], r["onlyOn"]), (True, False))
        self.assertEqual(r["note"], "이 경로는 웹 검색을 쓸 수 없습니다.")

    def test_key_actions(self):
        r = self._run("""
          const k = (o) => keyAction(Object.assign({ key: 'Enter', shiftKey: false, isComposing: false, keyCode: 13, active: false, canSend: true }, o));
          return {
            send: k({}), shift: k({ shiftKey: true }), composing: k({ isComposing: true }), ime: k({ keyCode: 229 }), empty: k({ canSend: false }),
            activeEnter: k({ active: true }), escActive: k({ key: 'Escape', active: true }), escIdle: k({ key: 'Escape' }), a: k({ key: 'a' }),
            shiftEsc: k({ key: 'Escape', shiftKey: true, active: true }),
          };""")
        self.assertEqual(r["send"], "send")
        self.assertEqual((r["shift"], r["composing"], r["ime"]), ("pass", "pass", "pass"))            # 줄바꿈, 한글 조합 중에는 보내지 않는다
        self.assertEqual((r["empty"], r["activeEnter"]), ("none", "none"))                              # 빈 입력, 진행 중에는 막기만
        self.assertEqual((r["escActive"], r["escIdle"], r["a"], r["shiftEsc"]), ("stop", "pass", "pass", "stop"))

    PROV = """
          const prov = { selection: { route: 'claude.cli', model: 'default' }, ready: true, setup: { needed: false, reason: null }, routes: [
            { id: 'claude.oauth', label: 'Claude · 구독 로그인(OAuth)', selectable: true, status: { state: 'logged_in' }, gate: { passed: true, reason: null },
              models: [{ id: 'default', label: '기본', default: true }, { id: 'high', label: '하이', default: false }] },
            { id: 'claude.cli', label: 'Claude · 로컬 CLI', selectable: true, status: { state: 'logged_in', version: '2.1.3' }, gate: { passed: true, reason: null },
              models: [{ id: 'default', label: '기본', default: true }, { id: 'medium', label: '미디엄', default: false }] },
            { id: 'gemini.agy', label: 'Gemini · Antigravity', selectable: false, status: { state: 'unknown' }, gate: { passed: true, reason: null },
              models: [{ id: 'default', label: '기본', default: true, resolved: { model: null, label: null, source: 'default', stale: false } },
                       { id: 'light', label: '라이트', default: false, resolved: { model: 'm-1', label: 'M One', source: 'live', stale: false } },
                       { id: 'high', label: '하이', default: false, resolved: { model: null, label: null, source: 'fallback', stale: true } }] },
            { id: 'codex.cli', label: 'OpenAI · Codex', selectable: true, status: { state: 'rate_limited' }, gate: { passed: true, reason: null }, models: [{ id: 'default', label: '기본', default: true }] },
            { id: 'x.pol', label: '매니페스트 거부', selectable: false, status: { state: 'logged_in' }, gate: { passed: false, reason: 'not_eligible' }, models: [] },
            { id: 'x.none', label: '없는 어댑터', selectable: false, status: { state: 'unavailable' }, gate: { passed: false, reason: 'adapter_missing' }, models: [] },
            { id: 'x.out', label: '만료', selectable: false, status: { state: 'logged_in' }, gate: { passed: true, reason: null }, models: [] },
          ] };
          const ch = routeChoices(prov, null);
          const by = (id) => ch.find((c) => c.id === id);"""

    def test_resolved_text_shows_the_server_fallback_label_when_no_model_runs(self):
        r = self._run("""
          return [resolvedText({ source: 'fallback', model: null, label: '제공자 기본 모델의 낮은 깊이' }),
                  resolvedText({ source: 'default', model: null, label: null }), resolvedText({ source: 'fallback', model: null }),
                  resolvedText({ source: 'live', model: 'm-1', label: 'M One' })];""")
        self.assertEqual(r, ["제공자 기본 모델의 낮은 깊이", "제공자 기본", "제공자 기본", "M One"])   # agy 는 모델 없이 --effort low 로 돈다

    def test_route_choices_follow_selectable_and_show_reasons(self):
        r = self._run(self.PROV + """
          const conn = { ready: false, setup: { needed: true, reason: 'logged_out' }, routes: [
            { id: 'claude.cli', label: 'Claude · 로컬 CLI', ready: false, reason: 'logged_out' }, { id: 'claude.oauth', label: 'x', ready: true, reason: null }] };
          const withConn = routeChoices(prov, conn);
          const cby = (id) => withConn.find((c) => c.id === id);
          const onlyConn = routeChoices(null, { ready: true, routes: [{ id: 'claude.cli', label: 'Claude · 로컬 CLI', ready: true, reason: null }, { id: 'gemini.agy', label: 'Gemini · Antigravity', ready: false, reason: 'not_eligible' }] });
          return {
            en: ch.map((c) => [c.id, c.enabled]),
            agy: by('gemini.agy').reason, codex: by('codex.cli').reason, none: by('x.none').reason, ok: by('claude.cli').reason, out: by('x.out').reason, pol: by('x.pol').reason,
            warnCodex: by('codex.cli').warn, warnOk: by('claude.cli').warn, warnAgy: by('gemini.agy').warn,
            models: by('gemini.agy').models, def: defaultModel(by('claude.cli')), defNull: defaultModel(by('codex.cli')),
            connNo: cby('claude.cli').reason, connNoWarn: cby('claude.cli').warn, connYes: cby('claude.oauth').reason, connEn: cby('claude.cli').enabled,
            only: onlyConn.map((c) => [c.id, c.enabled, c.reason, c.models.length]), empty: [routeChoices(null, null), routeChoices({}, {})],
          };""")
        self.assertEqual(r["en"], [["claude.oauth", True], ["claude.cli", True], ["gemini.agy", False], ["codex.cli", True], ["x.pol", False], ["x.none", False], ["x.out", False]])
        self.assertEqual(r["ok"], "로그인됨")
        self.assertEqual(r["agy"], "확인 안 됨 · 고를 수 없음")                              # 연동 전: 서버 selectable 이 거짓
        self.assertEqual(r["codex"], "사용 한도에 도달함")
        self.assertEqual(r["pol"], "로그인됨 · 활성 경로로 고를 수 없음 · 고를 수 없음")
        self.assertIn("이 빌드에는 연결 어댑터가 없음", r["none"])
        self.assertTrue(r["out"].endswith("고를 수 없음"))
        self.assertIn("한도 안내만", r["warnCodex"])                                        # 한도 도달은 고를 수 있고 경고만 붙는다
        self.assertEqual((r["warnOk"], r["warnAgy"]), ("", ""))
        self.assertEqual(r["models"], [{"id": "default", "label": "기본", "def": True, "res": "제공자 기본"},
                                       {"id": "light", "label": "라이트", "def": False, "res": "M One"},
                                       {"id": "high", "label": "하이", "def": False, "res": "제공자 기본"}])         # 해석된 모델 이름(없으면 제공자 기본)
        self.assertEqual((r["def"], r["defNull"]), ("default", "default"))
        # capabilities.connect 가 있으면 준비 여부와 사유가 덧붙지만, 고를 수 있는지는 여전히 selectable
        self.assertEqual(r["connNo"], "로그인됨 · 준비 안 됨: 고른 경로에 로그인하지 않았습니다.")
        self.assertIn("거부할 수 있습니다", r["connNoWarn"])
        self.assertEqual(r["connYes"], "로그인됨 · 준비됨")
        self.assertTrue(r["connEn"])
        # providers 가 없으면 connect 의 ready 로 대신하고, 둘 다 없으면 빈 목록
        self.assertEqual(r["only"], [["claude.cli", True, "준비됨", 0], ["gemini.agy", False, "준비 안 됨: 고른 경로는 아직 활성 경로로 쓸 수 없습니다.", 0]])
        self.assertEqual(r["empty"], [[], []])

    def test_effort_choices_selection_body_and_note(self):
        r = self._run("""
          const prov = { selection: { route: 'codex.cli', model: 'light', effort: 'high' }, routes: [
            { id: 'codex.cli', label: 'OpenAI · Codex', model: 'light', effort: 'high', selectable: true, status: { state: 'logged_in' }, gate: { passed: true, reason: null },
              models: [{ id: 'default', label: '기본', default: true }, { id: 'light', label: '라이트', default: false, resolved: { model: 'm-9', label: '예시 모델 (light)', source: 'live', effort: 'high', stale: false } }],
              efforts: [{ id: 'default', label: '기본', default: true, resolved: { value: null, source: 'default', stale: false } },
                        { id: 'high', label: '높음', default: false, resolved: { value: 'high', source: 'live', stale: false } },
                        { id: 'xhigh', label: '최고', default: false, resolved: { value: null, source: 'fallback', stale: false } }] },
            { id: 'claude.oauth', label: 'Claude · 구독 로그인(OAuth)', selectable: true, status: { state: 'logged_in' }, gate: { passed: true, reason: null },
              models: [{ id: 'default', label: '기본', default: true }], efforts: [] },
            { id: 'bad', label: '이상', selectable: true, models: [], efforts: [null, 3, { id: 7 }, { id: 'low' }] },
          ] };
          const ch = routeChoices(prov, null);
          const by = (id) => ch.find((c) => c.id === id);
          return {
            list: by('codex.cli').efforts, none: by('claude.oauth').efforts, bad: by('bad').efforts.map((e) => e.id), noField: routeChoices({ routes: [{ id: 'a.b', selectable: true }] }, null)[0].efforts,
            keep: routeSelection(ch, 'codex.cli', 'light', 'xhigh'), badEff: routeSelection(ch, 'codex.cli', 'light', 'nope'), noEff: routeSelection(ch, 'codex.cli', 'light', null),
            oauth: routeSelection(ch, 'claude.oauth', 'default', 'high'),
            body: askBody({ text: 'q', route: 'codex.cli', model: 'light', effort: 'high', devMode: true }).options, bodyNull: askBody({ text: 'q', route: 'codex.cli', model: 'light', effort: null, devMode: true }).options,
            bodyOff: askBody({ text: 'q', route: 'codex.cli', model: 'light', effort: 'high' }).options,
            bodyDefaultRoute: askBody({ text: 'q', route: '', model: null, effort: 'high', devMode: true }).options,
            note: routeNote(ch, 'codex.cli', 'light', prov, 'high'), noteDef: routeNote(ch, 'codex.cli', 'light', prov, 'default'), noteNone: routeNote(ch, 'codex.cli', 'light', prov),
            noteOff: routeNote(ch, 'codex.cli', 'ignored', prov, 'low', false), noteOffDefault: routeNote(ch, '', null, prov, null, false), noteOffOauth: routeNote(ch, 'claude.oauth', 'high', prov, null, false),
            dfltOff: defaultRouteDetail(prov, false), dfltOn: defaultRouteDetail(prov, true), applied: appliedText(by('codex.cli').models, by('codex.cli').efforts, 'light', 'high'),
          };""")
        self.assertEqual(r["list"], [{"id": "default", "label": "기본", "def": True, "res": ""}, {"id": "high", "label": "높음", "def": False, "res": ""},
                                     {"id": "xhigh", "label": "최고", "def": False, "res": "적용 안 됨"}])
        self.assertEqual((r["none"], r["noField"], r["bad"]), ([], [], ["low"]))
        self.assertEqual(r["keep"], {"route": "codex.cli", "model": "light", "effort": "xhigh"})
        self.assertEqual(r["badEff"]["effort"], "default")                                    # 목록에 없는 깊이는 기본
        self.assertEqual(r["noEff"]["effort"], "default")
        self.assertEqual(r["oauth"], {"route": "claude.oauth", "model": "default", "effort": None})
        self.assertEqual(r["body"], {"route": "codex.cli", "model": "light", "effort": "high"})
        self.assertEqual(r["bodyNull"], {"route": "codex.cli", "model": "light"})              # 깊이가 없으면 키를 넣지 않는다
        self.assertEqual(r["bodyOff"], {"route": "codex.cli"})
        self.assertEqual(r["bodyDefaultRoute"], {})                                            # 기본 경로는 route·model·effort 키가 없다
        self.assertEqual(r["note"], "이 질문은 OpenAI · Codex · 라이트 · 추론 높음 경로로 보냅니다.")
        self.assertEqual((r["noteDef"], r["noteNone"]), ("이 질문은 OpenAI · Codex · 라이트 경로로 보냅니다.",) * 2)
        # 개발 모드 꺼짐: 질문마다 고른 단계·깊이(인자)는 무시하고 그 경로에 기억된 값이 서버가 푼 이름으로 읽기 전용으로 보인다
        self.assertEqual(r["noteOff"], "이 질문은 OpenAI · Codex · 예시 모델 (light) · 높음 경로로 보냅니다.")
        self.assertEqual(r["noteOffDefault"], "기본 경로로 보냅니다: OpenAI · Codex · 예시 모델 (light) · 높음.")
        self.assertEqual(r["noteOffOauth"], "이 질문은 Claude · 구독 로그인(OAuth) · 기본 경로로 보냅니다.")
        self.assertEqual((r["dfltOff"], r["dfltOn"], r["applied"]), ("OpenAI · Codex · 예시 모델 (light) · 높음", "OpenAI · Codex · 라이트", "예시 모델 (light) · 높음"))

    def test_route_selection_note_and_readiness(self):
        r = self._run(self.PROV + """
          return {
            keep: routeSelection(ch, 'claude.cli', 'medium'), badModel: routeSelection(ch, 'claude.cli', 'nope'), noModel: routeSelection(ch, 'claude.oauth', null),
            disabled: routeSelection(ch, 'gemini.agy', null), unknown: routeSelection(ch, 'nope', 'x'), empty: routeSelection(ch, '', 'medium'),
            linked: routeSelection(ch, 'codex.cli', null),
            dflt: defaultRouteDetail(prov), none: defaultRouteDetail({ selection: { route: null } }), label: DEFAULT_ROUTE_LABEL,
            noteDef: routeNote(ch, '', null, prov), noteNoProv: routeNote([], '', null, null), noteSel: routeNote(ch, 'claude.cli', 'medium', prov), noteNoModel: routeNote(ch, 'codex.cli', 'default', prov),
            rConn: defaultReady(prov, { ready: false, setup: { reason: 'logged_out' } }), rProv: defaultReady(prov, null), rNone: defaultReady(null, null),
            rBadConn: defaultReady({ ready: false, setup: { reason: 'no_selection' } }, { routes: [] }),
            setup: setupText('logged_out'), setupUnk: setupText('zzz'), setupNone: setupText(undefined),
          };""")
        self.assertEqual(r["keep"], {"route": "claude.cli", "model": "medium", "effort": None})          # 깊이를 못 고르는 경로는 effort 가 null
        self.assertEqual(r["badModel"], {"route": "claude.cli", "model": "default", "effort": None})        # 목록에 없는 단계는 기본 단계로
        self.assertEqual(r["noModel"], {"route": "claude.oauth", "model": "default", "effort": None})
        for k in ("disabled", "unknown", "empty"):
            self.assertEqual(r[k], {"route": "", "model": None, "effort": None}, k)                        # 고를 수 없는 경로는 기본 경로로
        self.assertEqual(r["linked"], {"route": "codex.cli", "model": "default", "effort": None})
        self.assertEqual(r["dflt"], "Claude · 로컬 CLI · 기본")
        self.assertEqual(r["none"], "설정에서 고른 경로가 없습니다")
        self.assertEqual(r["label"], "기본 경로(설정에서 고른 경로)")
        self.assertEqual(r["noteDef"], "기본 경로로 보냅니다: Claude · 로컬 CLI · 기본.")
        self.assertEqual(r["noteNoProv"], "기본 경로로 보냅니다.")
        self.assertEqual(r["noteSel"], "이 질문은 Claude · 로컬 CLI · 미디엄 경로로 보냅니다.")
        self.assertEqual(r["noteNoModel"], "이 질문은 OpenAI · Codex · 기본 경로로 보냅니다.")
        self.assertEqual(r["rConn"], {"ready": False, "reason": "logged_out"})
        self.assertEqual(r["rProv"], {"ready": True, "reason": None})
        self.assertEqual(r["rNone"]["ready"], None)                                         # 모르면 막지 않는다
        self.assertEqual(r["rBadConn"], {"ready": False, "reason": "no_selection"})         # connect 에 ready 가 없으면 providers 를 본다
        self.assertEqual(r["setup"], "고른 경로에 로그인하지 않았습니다. 모델 선택에서 경로를 준비한 뒤 보내세요.")
        self.assertIn("모델 경로가 준비되지 않았습니다.", r["setupUnk"])
        self.assertIn("모델 경로가 준비되지 않았습니다.", r["setupNone"])

    def test_local_data_line(self):
        r = self._run("""
          const st = (c) => localDataState(c);
          const tool = (active, reason) => ({ tools: [{ name: 'wowdb', active: true }, { name: 'wowlocal', active, reason }] });
          const a = st({ local_data: { present: true, reason: '', toggle: true } });
          const b = st({ local_data: { present: false, reason: '데이터 팩이 풀리지 않았습니다(wask install)' } });
          const c = st({ local_data: { present: true }, tools: [{ name: 'wowlocal', active: false, reason: 'x' }] });     // local_data 가 우선
          const d = st(tool(true, '')); const e = st(tool(false, '로컬 DB 도구를 띄울 수 없습니다'));
          const f = st({ tools: [{ name: 'wowdb', active: true }] }); const g = st(null); const h = st({ local_data: { toggle: true }, tools: [] });
          const t = localDataText;
          return { a, b, c, d, e, f: f.known, g: g.known, h: h.known,
            ta: t(a, true), taOff: t(a, false), tb: t(b, true), td: t(d, false), te: t(e, true), tf: t(f, true), tg: t(g, true),
            noReason: t({ known: true, present: false, reason: '', toggle: false }, true), toggleAbsent: t({ known: true, present: false, reason: 'x', toggle: true }, false) };""")
        self.assertEqual(r["a"], {"known": True, "present": True, "reason": "", "toggle": True})
        self.assertEqual((r["b"]["present"], r["b"]["toggle"]), (False, False))
        self.assertEqual((r["c"]["present"], r["c"]["toggle"]), (True, False))             # local_data 가 있으면 tools 보다 우선, toggle 이 true 가 아니면 스위치 없음
        self.assertEqual((r["d"]["present"], r["d"]["toggle"]), (True, False))
        self.assertEqual((r["e"]["present"], r["e"]["reason"]), (False, "로컬 DB 도구를 띄울 수 없습니다"))
        self.assertEqual((r["f"], r["g"], r["h"]), (False, False, False))
        self.assertEqual(r["ta"], "로컬 데이터: 포함됨")
        self.assertEqual(r["taOff"], "로컬 데이터: 사용 안 함")
        self.assertEqual(r["tb"], "로컬 데이터: 없음(데이터 팩이 풀리지 않았습니다(wask install))")
        self.assertEqual(r["td"], "로컬 데이터: 포함됨")                                       # 스위치가 없으면 꺼도 표시는 그대로
        self.assertEqual(r["te"], "로컬 데이터: 없음(로컬 DB 도구를 띄울 수 없습니다)")
        self.assertEqual((r["tf"], r["tg"]), ("로컬 데이터: 확인하지 못함", "로컬 데이터: 확인하지 못함"))
        self.assertEqual(r["noReason"], "로컬 데이터: 없음")
        self.assertEqual(r["toggleAbsent"], "로컬 데이터: 없음(x)")                              # 데이터가 없으면 스위치 값과 상관없이 없음

    def test_profile_choice_body_and_note(self):
        """사용자 정보: 목록 라벨(id 앞 6자리·종류 수·갱신), 서버가 받을 때만 보내는 options.profile, 제공자 안내."""
        r = self._run("""
          const rows = [{ pid: '0a1b2c3d', pid4: '0a1b', updated: 1000, cats: 5 }, { pid: '../x', updated: 1, cats: 1 }, { pid: 'ABCDEF12' }, null,
                        { pid: 'ffffffff', updated: null, cats: null }];
          const ch = profileChoices(rows, 1000 + 7200);
          const base = { text: 'q', route: '', model: null };
          const prov = { selection: { route: 'codex.cli', model: null } };
          return {
            ch, empty: profileChoices(null, 0),
            keep: profileSelection(ch, '0a1b2c3d', true), gone: profileSelection(ch, '12345678', true), off: profileSelection(ch, '0a1b2c3d', false),
            on: askBody(Object.assign({}, base, { profileOk: true, profile: '0a1b2c3d' })).options,
            notOk: askBody(Object.assign({}, base, { profileOk: false, profile: '0a1b2c3d' })).options,
            none: askBody(Object.assign({}, base, { profileOk: true, profile: '' })).options,
            bad: askBody(Object.assign({}, base, { profileOk: true, profile: '../../etc' })).options,
            avail: [profileAvailable({ profile: { available: true } }), profileAvailable({ profile: { available: false } }), profileAvailable({}), profileAvailable(null)],
            noteRoute: profileNote('0a1b2c3d', 'gemini.agy', prov), noteDefault: profileNote('0a1b2c3d', '', prov),
            noteClaude: profileNote('0a1b2c3d', 'claude.cli', null), noteUnknown: profileNote('0a1b2c3d', '', null), noteNone: profileNote('', 'claude.cli', null),
            ago: [agoText(5), agoText(125), agoText(7300), agoText(90000), agoText(-1), agoText(null)],
            field: fieldName('options.profile'),
            e1: askError(400, { error: 'profile_not_found', field: 'options.profile' }).text,
            e2: askError(409, { error: 'profile_unavailable' }).text,
            e3: askError(400, { error: 'bad_query', field: 'options.profile' }).text,
          };""")
        self.assertEqual(r["ch"], [{"id": "0a1b2c3d", "label": "프로필 0a1b2c · 정보 5종 · 갱신 2시간 전"},
                                   {"id": "ffffffff", "label": "프로필 ffffff · 정보 ?종 · 갱신 시각 모름"}])
        self.assertEqual(r["empty"], [])
        self.assertEqual((r["keep"], r["gone"], r["off"]), ("0a1b2c3d", "", ""))
        self.assertEqual(r["on"], {"profile": "0a1b2c3d"})
        self.assertEqual((r["notOk"], r["none"], r["bad"]), ({}, {}, {}))
        self.assertEqual(r["avail"], [True, False, False, False])
        self.assertIn("제공자(Google)로 전달됩니다", r["noteRoute"])
        self.assertIn("제공자(OpenAI)로 전달됩니다", r["noteDefault"])               # 기본 경로는 설정에서 고른 경로의 제공자
        self.assertIn("제공자(Anthropic)로 전달됩니다", r["noteClaude"])
        self.assertIn("제공자(Anthropic, OpenAI, Google)로 전달됩니다", r["noteUnknown"])
        self.assertTrue(r["noteRoute"].startswith("사용자 정보: 프로필 0a1b2c의 저장 상태"))
        self.assertEqual(r["noteNone"], "")
        self.assertEqual(r["ago"], ["방금", "2분 전", "2시간 전", "1일 전", "시각 모름", "시각 모름"])
        self.assertEqual(r["field"], "사용자 정보")
        self.assertIn("찾지 못했습니다", r["e1"])
        self.assertIn("저장소가 없습니다", r["e2"])
        self.assertIn("사용자 정보 선택을 서비스가 받지 못했습니다", r["e3"])

    def test_error_text_tables(self):
        r = self._run("""
          const a = askError;
          const codes = ['adapter_missing', 'policy_blocked', 'notice_required', 'cli_missing', 'cli_version_unsupported', 'auth_required', 'route_unsupported'];
          return {
            route: a(400, { error: 'bad_query', field: 'options.route' }), model: a(400, { error: 'bad_query', field: 'options.model' }), local: a(400, { error: 'bad_query', field: 'options.local_data' }),
            text: a(400, { error: 'bad_query', field: 'text' }), unk: a(400, { error: 'bad_query', field: 'zz' }),
            codes: codes.map((c) => a(409, { error: c, route: 'claude.cli' })),
            invalid400: a(400, { error: 'invalid', field: 'options.route' }), invalid409: a(409, { error: 'invalid', field: 'options.model', route: 'claude.cli' }),
            setup: a(409, { error: 'setup_required', reason: 'logged_out' }), setup2: a(409, { error: 'setup_required' }),
            paused: a(409, { error: 'paused' }), busy: a(409, { error: 'busy' }), full: a(409, { error: 'queue_full' }), other409: a(409, { error: 'zz', message: '서버 문구' }),
            rate: a(429, { error: 'rate_limited' }, '7'), rate0: a(429, null, null), big: a(413, null), mt: a(415, null),
            tok: a(403, { error: 'bad_token' }), f403: a(403, { error: 'origin' }), h421: a(421, null), nf: a(404, { error: 'not found' }), internal: a(500, { error: 'internal' }),
            msg: a(418, { message: '서버 문구' }), none: a(0, null),
            rec: ['bad_query', 'slots', 'giveup', 'error_max_budget_usd', 'daily_budget', 'auth_required', 'weird', '', 'login_timeout'].map(recErrorText),
            cancel: ['skipped', 'suppressed', 'finished', 'unknown', 'zz'].map(cancelText),
          };""")
        self.assertEqual(r["route"], {"text": "이 서비스는 질문마다 경로를 지정받지 못합니다. 경로를 기본 경로로 두고 보내세요.", "link": ""})
        self.assertEqual(r["route"], r["model"])
        self.assertIn("로컬 데이터 선택을 받지 못합니다", r["local"]["text"])
        self.assertEqual(r["text"]["text"], "질문 형식이 올바르지 않습니다: 질문")
        self.assertEqual(r["unk"]["text"], "질문 형식이 올바르지 않습니다: zz")
        texts = [c["text"] for c in r["codes"]]
        self.assertEqual(len(set(texts)), 7)                                                # 코드마다 다른 문구
        self.assertEqual([c["link"] for c in r["codes"]], ["providers", "providers", "notice", "providers", "providers", "providers", ""])
        self.assertIn("전송 안내", r["codes"][2]["text"])
        self.assertIn("어댑터", r["codes"][0]["text"])
        self.assertIn("CLI 를 찾지 못했습니다", r["codes"][3]["text"])
        self.assertIn("버전", r["codes"][4]["text"])
        self.assertIn("로그인", r["codes"][5]["text"])
        self.assertIn("경로를 지정한 질문을 받지 못합니다", r["codes"][6]["text"])
        self.assertEqual((r["invalid400"]["text"], r["invalid409"]["text"]), ("고른 경로나 모델이 맞지 않습니다. 목록에서 다시 고르세요.",) * 2)
        self.assertEqual(r["setup"], {"text": "고른 경로에 로그인하지 않았습니다. 모델 선택에서 경로를 준비한 뒤 보내세요.", "link": "providers"})
        self.assertIn("모델 경로가 준비되지 않았습니다.", r["setup2"]["text"])
        self.assertIn("트레이에서 다시 시작", r["paused"]["text"])
        self.assertIn("앞 질문이 아직 끝나지 않았습니다", r["busy"]["text"])
        self.assertIn("대기 중인 질문이 많습니다", r["full"]["text"])
        self.assertEqual(r["other409"]["text"], "서버 문구")
        self.assertEqual(r["rate"]["text"], "요청이 너무 잦습니다. 7초 뒤 다시 보내세요.")
        self.assertEqual(r["rate0"]["text"], "요청이 너무 잦습니다. 잠시 뒤 다시 보내세요.")
        self.assertIn("너무 깁니다", r["big"]["text"])
        self.assertIn("415", r["mt"]["text"])
        self.assertIn("토큰", r["tok"]["text"])
        self.assertIn("403", r["f403"]["text"])
        self.assertIn("421", r["h421"]["text"])
        self.assertIn("playground 가 없습니다", r["nf"]["text"])
        self.assertIn("서비스 로그", r["internal"]["text"])
        self.assertEqual(r["msg"]["text"], "서버 문구")
        self.assertEqual(r["none"]["text"], "보내지 못했습니다(연결 실패).")
        bq, slots, giveup, budget, daily, auth, weird, empty, lt = r["rec"]
        self.assertNotIn("애드온", bq)                                                     # B6
        self.assertIn("질문 형식이 올바르지 않아", bq)
        self.assertIn("playground 에는 해당 없는", slots)                                   # B7
        self.assertNotIn("게임이 답을 받을", slots)
        self.assertIn("중지했습니다", giveup)
        self.assertIn("요청당 예산", budget)                                               # 부분 일치
        self.assertIn("오늘 쓸 수 있는 예산", daily)
        self.assertIn("로그인이 필요합니다", auth)
        self.assertEqual((weird, empty), ("오류(weird)", ""))
        self.assertIn("로그인 시간이 지나", lt)                                                # login_timeout 이 부분 일치 timeout 보다 먼저 걸린다
        self.assertEqual(r["cancel"][0], "중지했습니다. 조사를 시작하기 전이라 비용이 들지 않았습니다.")
        self.assertEqual(r["cancel"][1], "중지했습니다. 이미 시작한 조사는 끝날 때까지 돌고 결과는 보이지 않습니다.")
        self.assertIn("이미 끝난 질문", r["cancel"][2])
        self.assertIn("중지할 수 없습니다", r["cancel"][3])
        self.assertIn("(zz)", r["cancel"][4])

    def test_turn_events_and_answer_flags(self):
        r = self._run("""
          const t = newTurn({ qid: 'PL0K7Q-001', session: 'PL0K7Q', status: 'queued' }, '질문');
          const o = {};
          o.other = applyEvent(t, 'query', { qid: 'PL0K7Q-002', status: 'done' });
          o.bad = [applyEvent(t, 'query', null), applyEvent(null, 'query', {}), applyEvent(t, 'zzz', { qid: t.qid }), applyEvent(t, 'pg_trace', { qid: t.qid, seq: 1 })];
          o.q = applyEvent(t, 'query', { qid: t.qid, status: 'running' }); o.s1 = t.status;
          applyEvent(t, 'stage', { qid: t.qid, stage: 'research', tools: { wowdb: 2 } }); o.stage = [t.stage, t.tools];
          applyEvent(t, 'progress', { qid: t.qid, stage: 'research', label: '웹 DB 조회', n: 1, ms: 5, facts: [{ text: '사실 A' }, { text: '사실 A' }, { text: '사실 B' }] }); o.facts = t.facts; o.prog = t.progress;
          o.partNoLines = applyEvent(t, 'part', { qid: t.qid, final: false });
          o.part = applyEvent(t, 'part', { qid: t.qid, final: false, lines: ['빠른 답 {q:7777}', '둘째'] }); o.partState = [t.status, turnLines(t), turnActive(t)];
          o.active1 = turnActive(t);
          const ents = { 'q:7777': { ko: '디딤돌', n: 'Stepping' } };
          applyEvent(t, 'answer', { qid: t.qid, status: 'done', lines: ['{q:7777} 진행', '{i:99} 모으기', '{m:센티넬 언덕@56.3,47.5}'], tools: { wowdb: 2 }, calls: [{ name: 'wowdb' }], entities: ents, cached: false });
          o.done = [t.status, turnActive(t)]; o.noTool1 = noToolAnswer(t);
          o.lines = turnLines(t).map((l) => lineText(l, ents));
          const u = newTurn({ qid: 'PL0K7Q-003', session: 'PL0K7Q', status: 'queued' }, '');
          applyEvent(u, 'answer', { qid: u.qid, status: 'done', lines: ['a'], tools: {}, calls: [], cached: false }); o.noTool2 = noToolAnswer(u);
          const v = newTurn({ qid: 'PL0K7Q-004', session: 'PL0K7Q', status: 'done' }, '');
          applyEvent(v, 'answer', { qid: v.qid, status: 'done', lines: ['a'], tools: {}, calls: [], cached: true }); o.noTool3 = noToolAnswer(v);
          const w = newTurn({ qid: 'PL0K7Q-005', session: 'PL0K7Q', status: 'queued' }, '');
          applyEvent(w, 'query', { qid: w.qid, status: 'error', err: 'giveup' }); o.err = [w.status, w.err, noToolAnswer(w), turnActive(w)];
          // 중지: 받아들여진 결과면 화면은 더 기다리지 않는다
          const x = newTurn({ qid: 'PL0K7Q-006', session: 'PL0K7Q', status: 'running' }, '');
          o.stop = {};
          for (const c of ['skipped', 'suppressed', 'unknown', 'finished', '']) { x.cancel = c; o.stop[c || 'none'] = [turnStopped(x), turnActive(x)]; }
          o.ids = [isPgQid('PL0K7Q-001'), isPgQid('PL0K7Q-1'), isPgQid('K7R4XQ-001'), isPgQid('PL0K7L-001'), isPgQid(null)];
          return o;""")
        self.assertFalse(r["other"])
        self.assertEqual(r["bad"], [False, False, False, False])                          # 트레이스 이벤트는 받지 않는다
        self.assertTrue(r["q"])
        self.assertEqual(r["s1"], "running")
        self.assertEqual(r["stage"], ["research", {"wowdb": 2}])
        self.assertEqual(r["facts"], ["사실 A", "사실 B"])
        self.assertEqual(r["prog"]["label"], "웹 DB 조회")
        self.assertFalse(r["partNoLines"])
        self.assertTrue(r["part"])
        self.assertEqual(r["partState"], ["part", ["빠른 답 {q:7777}", "둘째"], True])         # 빠른 답이 먼저 채워지고 아직 진행 중
        self.assertTrue(r["active1"])
        self.assertEqual(r["done"], ["done", False])
        self.assertFalse(r["noTool1"])
        self.assertEqual(r["lines"], ["디딤돌 진행", "아이템 99 모으기", "센티넬 언덕 (56.3, 47.5)"])   # 최종 답이 빠른 답을 대신한다
        self.assertTrue(r["noTool2"])                                                     # 도구를 쓰지 않은 답
        self.assertFalse(r["noTool3"])                                                    # 캐시 적중은 해당 없음
        self.assertEqual(r["err"], ["error", "giveup", False, False])
        self.assertEqual(r["stop"], {"skipped": [True, False], "suppressed": [True, False], "unknown": [True, False], "finished": [False, True], "none": [False, True]})
        self.assertEqual(r["ids"], [True, False, False, False, False])

    def test_send_block_rules(self):
        r = self._run("""
          const base = { noService: false, text: '질문', textMax: 200, route: '', ready: true, reason: null, routeBlocked: '' };
          const b = (o) => sendBlock(Object.assign({}, base, o));
          return {
            ok: b({}), noSvc: b({ noService: true, ready: false }), empty: b({ text: '' }), long: b({ text: 'a'.repeat(201) }), edge: b({ text: 'a'.repeat(200) }),
            notReady: b({ ready: false, reason: 'logged_out' }), notReadyRoute: b({ ready: false, route: 'claude.cli' }), nullReady: b({ ready: null }),
            routeBad: b({ route: 'claude.cli', routeBlocked: '쓸 수 없음' }), routeOkDefault: b({ route: '', routeBlocked: '쓸 수 없음' }),
          };""")
        self.assertIsNone(r["ok"])
        self.assertIn("playground 가 없습니다", r["noSvc"]["text"])                            # 서비스 없음이 가장 먼저
        self.assertIsNone(r["empty"])
        self.assertEqual(r["long"], {"text": "질문은 200자까지입니다.", "link": ""})
        self.assertIsNone(r["edge"])
        self.assertEqual(r["notReady"]["link"], "providers")                                # 기본 경로가 준비 안 됨이면 막고 모델 선택으로 안내
        self.assertIn("고른 경로에 로그인하지 않았습니다.", r["notReady"]["text"])
        self.assertIsNone(r["notReadyRoute"])                                             # 경로를 지정하면 기본 경로 준비 여부는 상관없다
        self.assertIsNone(r["nullReady"])                                                 # 상태를 모르면(404) 막지 않는다
        self.assertEqual(r["routeBad"], {"text": "쓸 수 없음", "link": "providers"})
        self.assertIsNone(r["routeOkDefault"])

    def test_display_values(self):
        r = self._run("""
          return { ms: [fmtMs(2900), fmtMs(850.4), fmtMs(null)], tool: [toolLabel('mcp__wowdb__search'), toolLabel('wowdb.search'), toolLabel('WebSearch'), toolLabel('')],
            stage: [stageName('research'), stageName('zz')], ex: EXAMPLES.length, exok: EXAMPLES.every((e) => e.length > 5 && e.length <= 60) };""")
        self.assertEqual(r["ms"], ["2.9초", "850ms", "-"])
        self.assertEqual(r["tool"], ["웹 DB", "웹 DB", "웹 검색", "-"])
        self.assertEqual(r["stage"], ["조사 중", "zz"])
        self.assertEqual(r["ex"], 3)
        self.assertTrue(r["exok"])


if __name__ == "__main__":
    unittest.main()
