"""아이콘 생성기(`tools/brand/make_icons.py`)의 `.ico` 출력과 커밋된 `.ico` 파일의 시험(docs/36c 8절 "검사").

- 커밋된 `.ico`(docs/brand/wask.ico 와 wheel 에 실리는 대시보드 폴더의 사본)가 같고, 16·24·32·48·64·128·256 의 7크기를 PNG 로 담았는지 컨테이너를 직접 읽어 본다(표준 라이브러리만).
- Pillow 가 있으면 생성기를 다시 돌려 크기별 그림이 커밋된 것과 같은지 본다(Pillow 가 없으면 건너뛴다. 생성기도 Pillow 가 없으면 PNG/TGA/ICO 를 건너뛴다).

python -X utf8 -m unittest tools/wowf_ask/test_brand_ico.py
"""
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
