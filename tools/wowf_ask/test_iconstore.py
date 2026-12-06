"""iconstore(아이콘 fileID → PNG)와 iconstore_blp(BLP2 디코더, PNG 인코더) 테스트. 네트워크 없음(가짜 fetch)."""
import http.server
import io
import shutil
import sqlite3
import struct
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
import zlib
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wask.iconstore as ist  # noqa: E402
import wask.iconstore_blp as blp  # noqa: E402

try:
    from PIL import Image
except ImportError:  # pragma: no cover
    Image = None


# ---------------------------------------------------------------- 합성 BLP2 / PNG 해독
def make_blp(w, h, comp, depth, atype, mip0: bytes, palette: bytes = b"\x00" * 1024, typ=1, mips=0) -> bytes:
    head = b"BLP2" + struct.pack("<IBBBBII", typ, comp, depth, atype, mips, w, h)
    off = 148 + 1024
    offs = [off] + [0] * 15
    sizes = [len(mip0)] + [0] * 15
    return head + struct.pack("<16I", *offs) + struct.pack("<16I", *sizes) + palette + mip0


def idx_bits(seq):
    return sum((v & 3) << (2 * i) for i, v in enumerate(seq))


RED, BLUE, GREEN, WHITE = 0xF800, 0x001F, 0x07E0, 0xFFFF
# 4x4 블록 둘(8x4): 왼쪽 4색 모드(red>blue), 오른쪽 3색+투명 모드(green<white)
DXT1_PIX = struct.pack("<HHI", RED, BLUE, idx_bits([i % 4 for i in range(16)])) + \
    struct.pack("<HHI", GREEN, WHITE, idx_bits([i % 4 for i in range(16)]))


def blp_dxt1(depth=0):
    return make_blp(8, 4, 2, depth, 0, DXT1_PIX)


def read_png(png: bytes):
    """이 모듈의 encode_png 출력(필터 0, RGBA8) 해독 → (w, h, rgba)."""
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    pos, idat, w, h = 8, b"", 0, 0
    while pos < len(png):
        n, tag = struct.unpack(">I4s", png[pos:pos + 8])
        body = png[pos + 8:pos + 8 + n]
        crc = struct.unpack(">I", png[pos + 8 + n:pos + 12 + n])[0]
        assert crc == zlib.crc32(tag + body) & 0xFFFFFFFF
        if tag == b"IHDR":
            w, h, bd, ct = struct.unpack(">IIBB", body[:10])
            assert (bd, ct) == (8, 6)
        elif tag == b"IDAT":
            idat += body
        pos += 12 + n
    raw = zlib.decompress(idat)
    out = b""
    for y in range(h):
        row = raw[y * (w * 4 + 1):(y + 1) * (w * 4 + 1)]
        assert row[0] == 0
        out += row[1:]
    return w, h, out


def px(rgba, w, x, y):
    return tuple(rgba[(y * w + x) * 4:(y * w + x) * 4 + 4])


class BlpDecodeTest(unittest.TestCase):
    def test_dxt1_four_color(self):
        w, h, rgba = blp.decode_blp(blp_dxt1())
        self.assertEqual((w, h), (8, 4))
        self.assertEqual(px(rgba, w, 0, 0), (255, 0, 0, 255))      # 인덱스 0 = c0(red)
        self.assertEqual(px(rgba, w, 1, 0), (0, 0, 255, 255))      # 인덱스 1 = c1(blue)
        self.assertEqual(px(rgba, w, 2, 0), (170, 0, 85, 255))     # (2c0+c1)/3
        self.assertEqual(px(rgba, w, 3, 0), (85, 0, 170, 255))     # (c0+2c1)/3
        self.assertEqual(px(rgba, w, 1, 3), (0, 0, 255, 255))      # 13번째 픽셀(13%4=1)

    def test_dxt1_three_color_alpha(self):
        _, _, opaque = blp.decode_blp(blp_dxt1(depth=0))
        _, _, alpha = blp.decode_blp(blp_dxt1(depth=1))
        self.assertEqual(px(opaque, 8, 4, 0), (0, 255, 0, 255))
        self.assertEqual(px(opaque, 8, 6, 0), (127, 255, 127, 255))  # (c0+c1)/2
        self.assertEqual(px(opaque, 8, 7, 0), (0, 0, 0, 255))        # 알파 0비트: 투명 인덱스도 불투명 검정
        self.assertEqual(px(alpha, 8, 7, 0), (0, 0, 0, 0))           # 알파 1비트: 투명

    def test_dxt3_dxt5(self):
        color = struct.pack("<HHI", GREEN, WHITE, 0)              # DXT3/5 는 항상 4색 모드: 인덱스 0 = green
        a3 = sum(((i % 16) & 0xF) << (4 * i) for i in range(16)).to_bytes(8, "little")
        _, _, r3 = blp.decode_blp(make_blp(4, 4, 2, 8, 1, a3 + color))
        self.assertEqual([px(r3, 4, i % 4, i // 4)[3] for i in range(16)], [i * 17 for i in range(16)])
        self.assertEqual(px(r3, 4, 0, 0)[:3], (0, 255, 0))
        bits = sum((i % 8) << (3 * i) for i in range(16)).to_bytes(6, "little")
        _, _, r5 = blp.decode_blp(make_blp(4, 4, 2, 8, 7, bytes([210, 0]) + bits + color))
        self.assertEqual([px(r5, 4, i, 0)[3] for i in range(4)], [210, 0, 180, 150])  # a0>a1: (7-i)a0+i*a1 / 7
        _, _, r5b = blp.decode_blp(make_blp(4, 4, 2, 8, 7, bytes([0, 100]) + bits + color))
        self.assertEqual([px(r5b, 4, i % 4, i // 4)[3] for i in range(4, 8)], [60, 80, 0, 255])  # a0<=a1: 0, 255

    def test_palette_and_raw(self):
        pal = bytearray(1024)
        pal[4:8] = bytes((10, 20, 30, 0))                        # 인덱스 1 = BGRA(10,20,30) → RGB(30,20,10)
        idx = bytes([1, 0, 1, 0])
        _, _, r8 = blp.decode_blp(make_blp(2, 2, 1, 8, 8, idx + bytes([255, 128, 0, 7]), bytes(pal)))
        self.assertEqual(px(r8, 2, 0, 0), (30, 20, 10, 255))
        self.assertEqual(px(r8, 2, 1, 1)[3], 7)
        _, _, r1 = blp.decode_blp(make_blp(2, 2, 1, 1, 0, idx + bytes([0b0101]), bytes(pal)))
        self.assertEqual([px(r1, 2, i % 2, i // 2)[3] for i in range(4)], [255, 0, 255, 0])
        _, _, r4 = blp.decode_blp(make_blp(2, 2, 1, 4, 0, idx + bytes([0x2F, 0x00]), bytes(pal)))
        self.assertEqual([px(r4, 2, i % 2, i // 2)[3] for i in range(2)], [255, 34])
        _, _, raw = blp.decode_blp(make_blp(1, 1, 3, 8, 0, bytes((1, 2, 3, 4))))
        self.assertEqual(px(raw, 1, 0, 0), (3, 2, 1, 4))

    def test_odd_size_and_rejects(self):
        w, h, r = blp.decode_blp(make_blp(5, 3, 2, 0, 0, DXT1_PIX))   # 2x1 블록, 바깥쪽은 잘린다
        self.assertEqual((w, h, len(r)), (5, 3, 60))
        bad = [b"", b"BLP1" + b"\x00" * 200, blp_dxt1()[:-1], make_blp(8, 4, 2, 0, 0, DXT1_PIX, typ=0),
               make_blp(4096, 4, 2, 0, 0, DXT1_PIX), make_blp(8, 4, 9, 0, 0, DXT1_PIX),
               make_blp(8, 4, 2, 0, 5, DXT1_PIX), make_blp(8, 4, 1, 3, 0, b"\x00" * 64)]
        broken = bytearray(blp_dxt1())
        struct.pack_into("<I", broken, 20, 10 ** 6)               # mip 오프셋이 파일 밖
        bad.append(bytes(broken))
        for b in bad:
            self.assertIsNone(blp.decode_blp(b))
            self.assertIsNone(ist.to_png(b, use_pillow=False))

    def test_png_roundtrip(self):
        png = blp.blp_to_png(blp_dxt1(depth=1))
        w, h, rgba = read_png(png)
        self.assertEqual((w, h), (8, 4))
        self.assertEqual(rgba, blp.decode_blp(blp_dxt1(depth=1))[2])

    @unittest.skipIf(Image is None, "Pillow 없음")
    def test_pillow_and_pure_agree(self):
        """두 경로 모두 시험한다. Pillow 는 RGB565 를 비트 복제 없이 펼쳐 채널당 최대 7 차이가 난다."""
        b = blp_dxt1()
        pure = ist.to_png(b, use_pillow=False)
        pil = ist.to_png(b, use_pillow=True)
        a = Image.open(io.BytesIO(pure)).convert("RGBA").tobytes()
        c = Image.open(io.BytesIO(pil)).convert("RGBA").tobytes()
        self.assertLessEqual(max(abs(x - y) for x, y in zip(a, c)), 8)

    def test_without_pillow_falls_back(self):
        with mock.patch.dict(sys.modules, {"PIL": None}):
            png = ist.to_png(blp_dxt1(), use_pillow=True)
        self.assertEqual(read_png(png)[2], blp.decode_blp(blp_dxt1())[2])
        self.assertEqual(ist.to_png(b"\x89PNG\r\n\x1a\nxxxx"), b"\x89PNG\r\n\x1a\nxxxx")   # PNG 는 그대로
        self.assertIsNone(ist.to_png(b"<html>"))
        with mock.patch.object(ist, "_pillow_png", return_value=None):      # Pillow 가 못 읽으면 순수 경로
            self.assertEqual(read_png(ist.to_png(blp_dxt1()))[2], blp.decode_blp(blp_dxt1())[2])


# ---------------------------------------------------------------- 저장소
class FakeClock:
    def __init__(self):
        self.t = 1000.0
        self.sleeps = []
        self.lock = threading.Lock()

    def __call__(self):
        return self.t

    def sleep(self, s):
        with self.lock:
            self.sleeps.append(round(s, 6))
            self.t += s


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wowf_iconstore_"))
        self.clock = FakeClock()
        self.calls = []
        self.inflight = 0
        self.max_inflight = 0
        self.reply = blp_dxt1()
        self.gate = None

    def tearDown(self):
        if getattr(self, "store", None):
            self.store.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def fetch(self, url):
        self.inflight += 1
        self.max_inflight = max(self.max_inflight, self.inflight)
        self.calls.append((url, self.clock()))
        if self.gate is not None:
            self.gate.wait(5)
        time.sleep(0.005)
        self.inflight -= 1
        return self.reply(url) if callable(self.reply) else self.reply

    def make(self, **kw):
        self.store = ist.IconStore(self.tmp / "icons", fetch=self.fetch, clock=self.clock, sleep=self.clock.sleep, **kw)
        return self.store

    def test_url_fixed(self):
        s = self.make()
        self.assertEqual(s.url(135274), "https://wago.tools/api/casc/135274?version=1.60.1.71139")
        self.assertEqual(ist.USER_AGENT, "wowf-db/1.0 (personal use)")
        self.assertGreaterEqual(ist.MIN_INTERVAL, 1.2)
        self.assertEqual(ist.MAX_BYTES, 512 * 1024)

    def test_disk_hit_no_request(self):
        s = self.make()
        (self.tmp / "icons").mkdir()
        png = blp.blp_to_png(blp_dxt1())
        (self.tmp / "icons" / "f42.png").write_bytes(png)
        self.assertEqual(s.get_icon(42), (png, "image/png"))
        self.assertEqual(s.get_icon("42"), (png, "image/png"))
        self.assertEqual(self.calls, [])
        (self.tmp / "icons" / "f43.png").write_bytes(b"garbage")    # PNG 가 아닌 캐시 파일은 무시하고 다시 받는다
        self.assertIsNotNone(s.get_icon(43))
        self.assertEqual(len(self.calls), 1)

    def test_fetch_convert_and_cache(self):
        s = self.make()
        data, ctype = s.get_icon(135274)
        self.assertEqual(ctype, "image/png")
        self.assertEqual(data[:8], ist.PNG_MAGIC)
        if Image is not None:
            self.assertEqual(Image.open(io.BytesIO(data)).size, (8, 4))
        self.assertTrue((self.tmp / "icons" / "f135274.png").is_file())
        self.assertEqual(s.get_icon(135274)[0], data)
        self.assertEqual(len(self.calls), 1)                         # 두 번째는 디스크
        self.assertFalse(list((self.tmp / "icons").glob("*.tmp")))

    def test_bad_fids_rejected(self):
        s = self.make()
        for bad in (0, -1, 10_000_001, "01", "1e3", " 5", "5 ", "+5", True, 1.5, None, "abc", "", "１２"):
            self.assertIsNone(s.get_icon(bad), bad)
        self.assertEqual(self.calls, [])
        self.assertEqual(ist.parse_fid(10_000_000), 10_000_000)
        self.assertEqual(ist.parse_fid("1"), 1)

    def test_size_cap_magic_and_negative_cache(self):
        s = self.make()
        self.reply = b"BLP2" + b"\x00" * ist.MAX_BYTES              # 상한 초과
        self.assertIsNone(s.get_icon(7))
        self.reply = b"<html>not an image</html>"                    # 매직 바이트 불일치
        self.assertIsNone(s.get_icon(8))
        self.reply = None                                            # HTTP 실패
        self.assertIsNone(s.get_icon(9))
        self.reply = b"BLP2" + b"\x01" * 300                         # BLP 인데 변환 실패
        self.assertIsNone(s.get_icon(10))
        self.assertEqual(len(self.calls), 4)
        self.reply = blp_dxt1()
        for f in (7, 8, 9, 10):
            self.assertIsNone(s.get_icon(f))                         # 10분 음성 캐시: 요청 없음
        self.assertEqual(len(self.calls), 4)
        self.clock.t += ist.NEG_TTL + 1
        self.assertIsNotNone(s.get_icon(7))                          # 만료 뒤 다시 받는다
        self.assertEqual(len(self.calls), 5)
        self.assertFalse((self.tmp / "icons" / "f8.png").exists())

    def test_serial_queue_and_interval(self):
        s = self.make()
        self.gate = threading.Event()
        res = {}
        fids = [101, 102, 103, 101, 104]                             # 101 은 두 번 요청 → 한 번만 받는다

        def worker(f, i):
            res[i] = s.get_icon(f, timeout=10)
        ths = []
        for i, f in enumerate(fids):
            t = threading.Thread(target=worker, args=(f, i))
            t.start()
            ths.append(t)
            time.sleep(0.02)                                         # 도착 순서를 고정
        self.gate.set()
        for t in ths:
            t.join(10)
        self.assertTrue(all(res[i] for i in range(len(fids))))
        self.assertEqual([u.split("/")[-1].split("?")[0] for u, _ in self.calls], ["101", "102", "103", "104"])
        self.assertEqual(self.max_inflight, 1)                       # 동시 1건
        times = [t for _, t in self.calls]
        self.assertTrue(all(b - a >= ist.MIN_INTERVAL - 1e-9 for a, b in zip(times, times[1:])), times)
        self.assertEqual(self.clock.sleeps, [ist.MIN_INTERVAL] * 3)

    def test_timeout_is_not_failure(self):
        s = self.make()
        self.gate = threading.Event()
        self.assertIsNone(s.get_icon(55, timeout=0.05))             # 받는 중: 호출자만 포기
        self.assertEqual(s.stats["timeouts"], 1)
        self.gate.set()
        deadline = time.time() + 5
        while not (self.tmp / "icons" / "f55.png").is_file() and time.time() < deadline:
            time.sleep(0.01)
        self.assertIsNotNone(s.get_icon(55, timeout=0.05))
        self.assertEqual(len(self.calls), 1)
        self.assertNotIn(55, s.neg)

    def test_no_network_mode(self):
        s = self.make(network=False)
        self.assertIsNone(s.get_icon(77))
        self.assertEqual(self.calls, [])
        (self.tmp / "icons").mkdir()
        (self.tmp / "icons" / "f77.png").write_bytes(blp.blp_to_png(blp_dxt1()))
        self.assertIsNotNone(s.get_icon(77))
        self.assertEqual(self.calls, [])

    def test_pending_limit(self):
        s = self.make(max_pending=1)
        self.gate = threading.Event()
        threading.Thread(target=s.get_icon, args=(1,), daemon=True).start()
        time.sleep(0.05)                                             # 1 은 작업자가 받는 중(큐에서 빠짐)
        threading.Thread(target=s.get_icon, args=(2,), daemon=True).start()
        time.sleep(0.05)                                             # 2 가 큐를 채운다
        self.assertIsNone(s.get_icon(3, timeout=1))
        self.assertEqual(s.stats["dropped"], 1)
        self.assertNotIn(3, s.neg)
        self.gate.set()


class FetchTest(unittest.TestCase):
    """default_fetch: 상한과 리다이렉트(같은 호스트만). 로컬 HTTP 서버만 쓴다."""

    @classmethod
    def setUpClass(cls):
        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                if self.path == "/big":
                    body = b"B" * (ist.MAX_BYTES + 10)
                elif self.path == "/redir":
                    self.send_response(302)
                    self.send_header("Location", "http://evil.example/x")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                else:
                    body = b"BLP2small"
                cls.ua = self.headers.get("User-Agent")
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
        cls.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.httpd.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def test_small_big_redirect(self):
        self.assertEqual(ist.default_fetch(self.base + "/ok"), b"BLP2small")
        self.assertEqual(self.ua, ist.USER_AGENT)
        self.assertIsNone(ist.default_fetch(self.base + "/big"))
        self.assertIsNone(ist.default_fetch(self.base + "/redir"))

    def test_redirect_handler(self):
        hd = ist._SameHostRedirect()
        req = urllib.request.Request("https://wago.tools/api/casc/1?version=1.60.1.71139")
        self.assertIsNone(hd.redirect_request(req, None, 302, "Found", {}, "https://evil.example/x"))
        self.assertIsNone(hd.redirect_request(req, None, 302, "Found", {}, "http://wago.tools/x"))
        self.assertIsNone(hd.redirect_request(req, None, 302, "Found", {}, "https://wago.tools.evil.example/x"))
        self.assertIsNotNone(hd.redirect_request(req, None, 302, "Found", {}, "https://wago.tools/api/casc/2"))


class WarmTest(unittest.TestCase):
    def test_profile_file_ids(self):
        tmp = Path(tempfile.mkdtemp(prefix="wowf_warm_"))
        try:
            db = tmp / "local.sqlite"
            con = sqlite3.connect(db)
            con.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, icon_file_id INTEGER)")
            con.execute("CREATE TABLE spells (id INTEGER PRIMARY KEY, icon_file_id INTEGER)")
            con.executemany("INSERT INTO items VALUES (?, ?)", [(25, 135274), (117, 133972), (2589, 132889), (9, None)])
            con.executemany("INSERT INTO spells VALUES (?, ?)", [(133, 135812), (116, 135846)])
            con.commit()
            con.close()
            prof = {"cats": {"equipment": {"data": [{"slot": 16, "itemID": 25}, {"slot": 1, "itemID": 9}]},
                             "bags": {"data": [{"itemID": 2589, "count": 3}, {"itemID": 25}]},
                             "spells": {"data": [{"id": 133}, {"id": 116}, {"id": 404}]},
                             "quests": {"data": [{"id": 117}]}}}
            self.assertEqual(ist.profile_file_ids(prof, db), [135274, 132889, 135812, 135846])
            self.assertEqual(ist.profile_file_ids(prof, db, limit=2), [135274, 132889])
            self.assertEqual(ist.profile_file_ids({}, db), [])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
