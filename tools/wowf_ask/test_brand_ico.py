"""아이콘 생성기(`tools/brand/make_icons.py`)의 `.ico` 출력과 커밋된 `.ico` 파일의 시험(docs/36c 8절 "검사").

- 커밋된 `.ico`(docs/brand/wask.ico 와 wheel 에 실리는 대시보드 폴더의 사본)가 같고, 16·24·32·48·64·128·256 의 7크기를 PNG 로 담았는지 컨테이너를 직접 읽어 본다(표준 라이브러리만).
- Pillow 가 있으면 생성기를 다시 돌려 크기별 그림이 커밋된 것과 같은지 본다(Pillow 가 없으면 건너뛴다. 생성기도 Pillow 가 없으면 PNG/TGA/ICO 를 건너뛴다).

python -X utf8 -m unittest tools/wowf_ask/test_brand_ico.py
"""
import os as _os_agy
_os_agy.environ.setdefault("WASK_ENABLE_AGY", "1")   # agy 경로는 기본 꺼짐(routes.OPT_IN). 시험은 켠 상태에서 돈다
import importlib.util
import io
import struct
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
BRAND_ICO = REPO / "docs" / "brand" / "wask.ico"
DASH_ICO = HERE / "dashboard" / "wask.ico"
SIZES = (16, 24, 32, 48, 64, 128, 256)
BYTES_VERIFIED_WITH_PILLOW = "13.0.0"       # 커밋된 파일과 바이트까지 같음을 확인한 Pillow 버전(다른 버전은 그림 비교만 한다)


def load_generator():
    spec = importlib.util.spec_from_file_location("make_icons_under_test", REPO / "tools" / "brand" / "make_icons.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def parse_ico(data: bytes) -> list:
    """[(크기, 비트 수, 데이터)]. 컨테이너가 맞지 않으면 AssertionError."""
    reserved, kind, n = struct.unpack("<HHH", data[:6])
    assert (reserved, kind) == (0, 1), "ICO 머리가 아니다"
    out, end = [], 6 + 16 * n
    for i in range(n):
        w, h, colors, res, planes, bpp, size, off = struct.unpack("<BBBBHHII", data[6 + 16 * i:22 + 16 * i])
        assert w == h and res == 0 and planes == 1
        assert off >= end and off + size <= len(data), "항목이 파일 밖이다"
        out.append((w or 256, bpp, data[off:off + size]))
    return out


def png_header(png: bytes) -> tuple:
    assert png[:8] == b"\x89PNG\r\n\x1a\n" and png[12:16] == b"IHDR"
    w, h, depth, ctype = struct.unpack(">IIBB", png[16:26])
    return w, h, depth, ctype


class BadgeTgaTest(unittest.TestCase):
    """실행 아이콘 배지 원 텍스처(dev/WowAsk/Media/wask-badge.tga): 커밋된 파일이 생성기 출력과 바이트까지 같고 32x32 32비트 TGA 다(Pillow 불필요)."""

    def test_committed_badge_tga_matches_the_generator(self):
        path = REPO / "dev" / "WowAsk" / "Media" / "wask-badge.tga"
        data = path.read_bytes()
        self.assertEqual(data, load_generator().badge_tga_bytes(), "`python -X utf8 tools/brand/make_icons.py` 로 다시 만들어 커밋")
        typ, w, h, bpp = data[2], *struct.unpack("<HH", data[12:16]), data[16]
        self.assertEqual((typ, w, h, bpp, len(data)), (2, 32, 32, 32, 18 + 32 * 32 * 4))
        alpha = data[18 + 3::4]
        self.assertEqual((alpha[0], alpha[16 * 32 + 16], alpha[-1]), (0, 255, 0), "모서리는 투명, 가운데는 불투명")


class VendorTgaTest(unittest.TestCase):
    """공급사 로고 텍스처(dev/WowAsk/Media/wask-vendor-*.tga): 원본은 대시보드의 logo-*.svg 이고 생성기(표준 라이브러리만)가 SVG path 를 직접 채워 만든다.
    커밋된 파일은 생성기 출력과 바이트까지 같고, 32x32 32비트 TGA, 모든 화소 흰색 + 알파(색은 게임에서 SetVertexColor 로 입힌다)다."""

    NAMES = ("claude", "openai", "gemini")

    @classmethod
    def setUpClass(cls):
        cls.gen = load_generator()
        cls.files = cls.gen.vendor_tga_files()

    def alpha_at(self, data, x, y):
        """위에서 y 행, 왼쪽에서 x 열 화소의 알파(TGA 는 하단 원점)."""
        return data[18 + ((31 - y) * 32 + x) * 4 + 3]

    def test_committed_files_match_the_generator(self):
        self.assertEqual(sorted(self.files), sorted("wask-vendor-%s.tga" % n for n in self.NAMES))
        for fname, data in self.files.items():
            path = REPO / "dev" / "WowAsk" / "Media" / fname
            self.assertEqual(path.read_bytes(), data, fname + ": `python -X utf8 tools/brand/make_icons.py` 로 다시 만들어 커밋")

    def test_header_size_and_white_rgb(self):
        for fname, data in self.files.items():
            typ, w, h, bpp, desc = data[2], *struct.unpack("<HH", data[12:16]), data[16], data[17]
            self.assertEqual((typ, w, h, bpp, desc, len(data)), (2, 32, 32, 32, 0x08, 18 + 32 * 32 * 4), fname)
            px = data[18:]
            self.assertTrue(all(px[i] == 255 and px[i + 1] == 255 and px[i + 2] == 255 for i in range(0, len(px), 4)), fname + ": 색은 전부 흰색(알파만 모양)")
            self.assertEqual(self.alpha_at(data, 0, 0), 0, fname + ": 모서리는 투명")
            self.assertEqual(self.alpha_at(data, 31, 31), 0)
            self.assertTrue(any(0 < px[i + 3] < 255 for i in range(0, len(px), 4)), fname + ": 가장자리는 알파로 부드럽다")

    def test_shapes(self):
        c, o, g = (self.files["wask-vendor-%s.tga" % n] for n in self.NAMES)
        self.assertEqual(self.alpha_at(c, 16, 16), 255, "Claude 중심은 채워짐")
        self.assertEqual(self.alpha_at(g, 16, 16), 255, "Gemini 중심은 채워짐")
        self.assertEqual(self.alpha_at(g, 16, 6), 255, "Gemini 별의 위 꼭짓점 근처는 채워짐")
        self.assertEqual(self.alpha_at(g, 2, 2), 0, "Gemini 모서리 쪽은 비어 있음(별 모양)")
        self.assertEqual(self.alpha_at(o, 16, 16), 0, "OpenAI 중심은 육각형 구멍(evenodd 가 루트 svg 에 있다)")
        opaque = lambda d: sum(1 for i in range(3, len(d) - 18, 4) if d[18 + i] > 127)
        self.assertGreater(opaque(c), 200)
        self.assertGreater(opaque(o), 200)
        self.assertLess(opaque(o), 32 * 32 * 0.6, "OpenAI 는 구멍이 있어 절반 남짓만 채워진다")

    def test_fill_rule_read_from_root_svg(self):
        d, eo = self.gen._first_path('<svg fill-rule="evenodd" viewBox="0 0 24 24"><title>t</title><path d="M0 0H1V1Z"></path></svg>')
        self.assertEqual((d, eo), ("M0 0H1V1Z", True))
        self.assertFalse(self.gen._first_path('<svg viewBox="0 0 24 24"><path d="M0 0H1V1Z" fill-rule="nonzero"></path></svg>')[1])
        self.assertTrue(self.gen._first_path('<svg><path fill-rule="evenodd" d="M0 0H1V1Z"/></svg>')[1])

    def test_path_parser(self):
        polys = self.gen.svg_path_polys("M1 2L3 4h2v-1z m10 10 5 0 0 5z")     # 상대 명령, 닫힌 뒤의 m 은 직전 시작점 기준
        self.assertEqual(polys[0], [(1, 2), (3, 4), (5, 4), (5, 3)])
        self.assertEqual(polys[1], [(11, 12), (16, 12), (16, 17)])           # m 뒤의 짝은 상대 선 긋기
        arc = self.gen.svg_path_polys("M0 0a1 1 0 01-.5.5L1 1z")[0]          # 플래그 `01` 은 숫자가 아니라 두 플래그, 뒤 `-.5.5` 는 두 숫자
        self.assertEqual(arc[-1], (1.0, 1.0))
        self.assertAlmostEqual(arc[-2][0], -0.5)
        self.assertAlmostEqual(arc[-2][1], 0.5)
        with self.assertRaises(ValueError):
            self.gen.svg_path_polys("M0 0X1 1")

    def test_scanline_fill_rules(self):
        sq = lambda a, b: [(a, a), (b, a), (b, b), (a, b)]                    # 같은 방향의 두 겹 사각형
        for eo, hole in ((False, 255), (True, 0)):
            cov = self.gen.raster_coverage([sq(0, 24), sq(8, 16)], 24.0, 24, 24, 4, eo)
            self.assertEqual(round(cov[12][12] * 255), hole, "evenodd=%s 일 때 안쪽 사각형" % eo)
            self.assertEqual(round(cov[2][2] * 255), 255)
        half = self.gen.raster_coverage([[(0, 0), (12, 0), (12, 24), (0, 24)]], 24.0, 24, 24, 4, False)
        self.assertEqual((half[5][11], half[5][12]), (1.0, 0.0))
        frac = self.gen.raster_coverage([[(0, 0), (0.5, 0), (0.5, 24), (0, 24)]], 24.0, 24, 24, 4, False)
        self.assertAlmostEqual(frac[7][0], 0.5)                                # 가로는 정확한 겹침 길이

    def test_media_files_are_binary_for_git(self):
        import subprocess
        for n in self.NAMES:
            r = subprocess.run(["git", "check-attr", "binary", "dev/WowAsk/Media/wask-vendor-%s.tga" % n], cwd=REPO, capture_output=True, text=True)
            self.assertIn("binary: set", r.stdout)


class CommittedIcoTest(unittest.TestCase):
    def test_both_copies_exist_and_are_identical(self):
        self.assertTrue(BRAND_ICO.is_file() and DASH_ICO.is_file())
        self.assertEqual(BRAND_ICO.read_bytes(), DASH_ICO.read_bytes())

    def test_has_the_seven_sizes_as_rgba_png(self):
        entries = parse_ico(DASH_ICO.read_bytes())
        self.assertEqual(tuple(e[0] for e in entries), SIZES)
        for size, bpp, png in entries:
            self.assertEqual(bpp, 32)
            self.assertEqual(png_header(png), (size, size, 8, 6), size)                 # 폭, 높이, 깊이 8, RGBA

    def test_is_not_gitignored(self):
        import subprocess
        masters = (REPO / "docs" / "brand" / "wask-icon-512.png", REPO / "docs" / "brand" / "wask-icon-horde-512.png")
        for p in masters:
            self.assertTrue(p.is_file(), f"래스터 마스터 없음: {p}")
            self.assertEqual(png_header(p.read_bytes()), (512, 512, 8, 6), p.name)
        for p in (BRAND_ICO, DASH_ICO, *masters):
            r = subprocess.run(["git", "check-ignore", "-q", str(p)], cwd=REPO)
            self.assertEqual(r.returncode, 1, f"{p} 가 .gitignore 에 걸린다")


class ContainerTest(unittest.TestCase):
    def test_write_ico_bytes_needs_no_pillow(self):
        gen = load_generator()
        images = {n: bytes([n % 256]) * (10 + n) for n in SIZES}
        data = gen.write_ico_bytes(images)
        entries = parse_ico(data)
        self.assertEqual([e[0] for e in entries], list(SIZES))
        self.assertEqual({e[0]: e[2] for e in entries}, images)
        self.assertEqual(data[6 + 16 * 6], 0)                    # 256 은 폭을 0 으로 적는다
        self.assertEqual(gen.write_ico_bytes(dict(reversed(list(images.items())))), data)        # 입력 순서와 무관하게 같다


@unittest.skipUnless(importlib.util.find_spec("PIL"), "Pillow 가 없어 생성기를 다시 돌리지 않는다")
class GeneratorMatchesCommittedTest(unittest.TestCase):
    def test_regenerated_pictures_equal_the_committed_ones(self):
        from PIL import Image, ImageChops
        gen = load_generator()
        big = gen.render_icon_raster()
        fresh = gen.ico_images(big)
        self.assertEqual(sorted(fresh), list(SIZES))
        committed = {s: png for s, _, png in parse_ico(DASH_ICO.read_bytes())}
        for size in SIZES:
            a = Image.open(io.BytesIO(fresh[size])).convert("RGBA")
            b = Image.open(io.BytesIO(committed[size])).convert("RGBA")
            self.assertEqual(a.size, b.size)
            diff = ImageChops.difference(a, b)
            self.assertIsNone(diff.getbbox(), f"{size}px 그림이 생성기 출력과 다르다(`python -X utf8 tools/brand/make_icons.py` 로 다시 만들어 커밋)")
        # 컨테이너 구성(크기 목록, 비트 수)은 어느 Pillow 에서나 같다. 파일 전체 바이트는 PNG 압축(zlib)에 묶여 있어, 확인한 Pillow 에서만 비교한다
        import PIL
        self.assertEqual([(s, b) for s, b, _ in parse_ico(gen.write_ico_bytes(fresh))], [(s, b) for s, b, _ in parse_ico(DASH_ICO.read_bytes())])
        if PIL.__version__ == BYTES_VERIFIED_WITH_PILLOW:
            self.assertEqual(gen.write_ico_bytes(fresh), DASH_ICO.read_bytes())


if __name__ == "__main__":
    unittest.main()
