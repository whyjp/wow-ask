"""대시보드 `/api/icon?f=|i=|s=` (fileID 아이콘) 테스트. 실제 ThreadingHTTPServer 를 임시 포트로, 네트워크 없음."""
import http.client
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wask.dashboard_server as ds  # noqa: E402
import wask.iconstore as ist  # noqa: E402
import wask.service as sv  # noqa: E402
from test_iconstore import FakeClock, blp_dxt1  # noqa: E402


class FakeLocal:
    def entity(self, k, ident):
        return {("i", 25): {"k": "i", "id": 25, "ic": 135274}, ("s", 133): {"k": "s", "id": 133, "ic": 135812},
                ("i", 9): {"k": "i", "id": 9}}.get((k, ident))


class IconEndpointTest(unittest.TestCase):
    network = True

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wowf_iconep_"))
        self.calls = []
        self.reply = blp_dxt1()
        clock = FakeClock()

        def fetch(url):
            self.calls.append(url)
            return self.reply

        class Svc:
            bus = sv.EventBus()
            local = FakeLocal()
        self.store = ist.IconStore(self.tmp / "icons", fetch=fetch, network=self.network, clock=clock,
                                   sleep=clock.sleep)
        self.srv = ds.start(Svc(), 0, static_dir=self.tmp / "none", icons_dir=self.tmp / "icons",
                            icon_store=self.store)

    def tearDown(self):
        ds.stop(self.srv)
        self.store.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def req(self, path, method="GET", host=None):
        c = http.client.HTTPConnection("127.0.0.1", self.srv.port, timeout=15)
        c.request(method, path, headers={"Host": host or f"127.0.0.1:{self.srv.port}"})
        r = c.getresponse()
        b = r.read()
        c.close()
        return r, b


class FetchModeTest(IconEndpointTest):
    def test_fetch_then_cache(self):
        r, b = self.req("/api/icon?f=135274")
        self.assertEqual((r.status, r.getheader("Content-Type")), (200, "image/png"))
        self.assertEqual(b[:8], ist.PNG_MAGIC)
        self.assertEqual(r.getheader("Cache-Control"), "max-age=31536000, immutable")
        self.assertEqual(r.getheader("Content-Security-Policy"), ds.CSP)
        self.assertIn("img-src 'self'", ds.CSP)
        self.assertEqual(r.getheader("X-Content-Type-Options"), "nosniff")
        self.assertEqual(self.calls, ["https://wago.tools/api/casc/135274?version=1.60.1.71139"])
        self.assertTrue((self.tmp / "icons" / "f135274.png").is_file())
        r2, b2 = self.req("/api/icon?f=135274")
        self.assertEqual((r2.status, b2, len(self.calls)), (200, b, 1))

    def test_item_and_spell_resolve_through_local_db(self):
        self.assertEqual(self.req("/api/icon?i=25")[0].status, 200)
        self.assertEqual(self.req("/api/icon?s=133")[0].status, 200)
        self.assertEqual([u.split("?")[0].rsplit("/", 1)[1] for u in self.calls], ["135274", "135812"])
        for p in ("/api/icon?i=9", "/api/icon?i=404", "/api/icon?s=25"):   # fileID 없음 / 행 없음
            self.assertEqual(self.req(p)[0].status, 404, p)
        self.assertEqual(len(self.calls), 2)

    def test_failure_is_404_no_store(self):
        self.reply = b"<html>nope</html>"
        r, _ = self.req("/api/icon?f=4242")
        self.assertEqual((r.status, r.getheader("Cache-Control")), (404, "no-store"))
        self.assertEqual(self.req("/api/icon?f=4242")[0].status, 404)    # 음성 캐시: 다시 받지 않는다
        self.assertEqual(len(self.calls), 1)

    def test_range_and_query_rejected(self):
        for q in ("f=0", "f=-1", "f=10000001", "f=01", "f=1.5", "f=abc", "f=", "f=1&f=2", "f=1&p=x", "f=1&x=2",
                  "i=0", "s=99999999", "", "f=%31%00", "f=1%20"):
            r, _ = self.req(f"/api/icon?{q}")
            self.assertEqual(r.status, 400, q)
        self.assertEqual(self.calls, [])
        self.assertEqual(self.req("/api/icon?f=10000000")[0].status, 200)   # 상한 포함

    def test_host_and_method(self):
        r, _ = self.req("/api/icon?f=1", host="evil.example")
        self.assertEqual(r.status, 421)
        r, _ = self.req("/api/icon?f=1", host=f"evil.example:{self.srv.port}")
        self.assertEqual(r.status, 421)
        for m in ("POST", "PUT", "DELETE", "HEAD"):
            r, _ = self.req("/api/icon?f=1", method=m)
            self.assertEqual((r.status, r.getheader("Allow")), (405, "GET"), m)
        self.assertEqual(self.calls, [])

    def test_p_still_works_separately(self):
        r, _ = self.req("/api/icon?p=/assets/forever/icons/../x.webp")
        self.assertEqual(r.status, 404)
        self.assertEqual(self.calls, [])

    def test_slow_fetch_releases_thread(self):
        """캐시 미스가 대기 한도를 넘으면 404 로 먼저 답하고, 받기는 계속되어 다음 요청은 디스크에서."""
        import threading
        gate = threading.Event()
        orig = self.store.fetch

        def slow(url):
            gate.wait(5)
            return orig(url)
        self.store.fetch = slow
        old = ds.ICON_F_WAIT
        ds.ICON_F_WAIT = 0.2
        try:
            t0 = time.monotonic()
            self.assertEqual(self.req("/api/icon?f=31")[0].status, 404)
            self.assertLess(time.monotonic() - t0, 3)
        finally:
            ds.ICON_F_WAIT = old
        gate.set()
        deadline = time.time() + 5
        while not (self.tmp / "icons" / "f31.png").is_file() and time.time() < deadline:
            time.sleep(0.02)
        self.assertEqual(self.req("/api/icon?f=31")[0].status, 200)
        self.assertEqual(len(self.calls), 1)


class NoFetchModeTest(IconEndpointTest):
    """--no-icon-fetch: 디스크 캐시만."""
    network = False

    def test_disk_only(self):
        self.assertEqual(self.req("/api/icon?f=135274")[0].status, 404)
        self.assertEqual(self.calls, [])
        (self.tmp / "icons").mkdir(exist_ok=True)
        (self.tmp / "icons" / "f135274.png").write_bytes(ist.to_png(blp_dxt1(), use_pillow=False))
        r, b = self.req("/api/icon?f=135274")
        self.assertEqual((r.status, b[:8]), (200, ist.PNG_MAGIC))
        self.assertEqual(self.calls, [])


class ServiceOptionTest(unittest.TestCase):
    def test_server_builds_store_from_flag(self):
        tmp = Path(tempfile.mkdtemp(prefix="wowf_iconopt_"))
        try:
            class Svc:
                bus = sv.EventBus()
            for flag in (True, False):
                srv = ds.start(Svc(), 0, static_dir=tmp / "none", icons_dir=tmp / "icons", icon_fetch=flag)
                try:
                    self.assertEqual(srv.icon_store.network, flag)
                    self.assertEqual(srv.icon_store.dir, tmp / "icons")
                finally:
                    ds.stop(srv)
            srv = ds.start(Svc(), 0, static_dir=tmp / "none")
            try:
                self.assertIsNone(srv.icon_store)
            finally:
                ds.stop(srv)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_service_flag_passed(self):
        src = (Path(__file__).resolve().parent / "wask" / "service.py").read_text(encoding="utf-8")
        self.assertIn('"--no-icon-fetch"', src)
        self.assertIn("icon_fetch=not a.no_icon_fetch", src)


if __name__ == "__main__":
    unittest.main()
