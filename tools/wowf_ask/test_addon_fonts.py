"""와스크 인게임 글꼴(docs/11 35절) 시험. 커밋된 TTF 만 검사한다(원본 OTF 불필요, 게임 실행 없음)."""
import re
import subprocess
import sys
import unittest
from pathlib import Path

try:
    import fontTools  # noqa: F401
    HAVE_FONTTOOLS = True
except ImportError:
    HAVE_FONTTOOLS = False

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "tools" / "gen_addon_fonts.py"
ADDON = ROOT / "dev" / "WowAsk"
FONTS = ADDON / "Fonts"
MAX_BYTES = 3 * 1024 * 1024
SYMBOL_ONLY = {"◀", "▶", "▼"}   # Wanted Sans 에 없는 기호. Kit.makeText 의 symbol=true(게임 글꼴) 칸에서만 쓴다


@unittest.skipUnless(HAVE_FONTTOOLS, "fonttools 가 없다 (python -m pip install fonttools)")
class AddonFontTest(unittest.TestCase):
    def test_check_command_passes(self):
        r = subprocess.run([sys.executable, "-X", "utf8", str(SCRIPT), "--check"], capture_output=True, text=True, encoding="utf-8", timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(r.stdout.startswith("OK "), r.stdout)

    def test_files_and_size(self):
        for name in ("WantedSans-Regular.ttf", "OFL.txt", "NOTICE.txt"):
            self.assertTrue((FONTS / name).is_file(), name)
        self.assertLessEqual((FONTS / "WantedSans-Regular.ttf").stat().st_size, MAX_BYTES)
        self.assertFalse(list(FONTS.glob("*.otf")), "원본 OTF 를 저장소에 넣지 않는다")
        self.assertFalse(list(FONTS.glob("*Bold*")), "애드온은 굵은 글씨를 쓰지 않는다")

    def test_license_text(self):
        ofl = (FONTS / "OFL.txt").read_text(encoding="utf-8")
        self.assertIn("SIL OPEN FONT LICENSE Version 1.1", ofl)
        self.assertTrue(ofl.startswith("Copyright 2024 The Wanted Sans Project Authors"))
        notice = (FONTS / "NOTICE.txt").read_text(encoding="utf-8")
        self.assertIn("Open Font License 1.1", notice)
        self.assertIn("1944767d948318570793eda00986d463e07017d9dcc7cef3bd7e77fe032fd2fb", notice)
        root_notice = (ROOT / "NOTICE.md").read_text(encoding="utf-8")
        self.assertIn("1944767d948318570793eda00986d463e07017d9dcc7cef3bd7e77fe032fd2fb", root_notice)
        self.assertIn("dev/WowAsk/Fonts", root_notice)

    def test_common_symbols_are_in_the_font(self):
        from fontTools.ttLib import TTFont
        cmap = TTFont(str(FONTS / "WantedSans-Regular.ttf"), recalcTimestamp=False).getBestCmap()
        for ch in "★☆♥⚠✓✗①❶™€℃ĀŁ":
            self.assertIn(ord(ch), cmap, ch)

    def test_toc_does_not_list_fonts(self):
        toc = (ADDON / "WowAsk.toc").read_text(encoding="utf-8")
        self.assertNotRegex(toc, r"(?i)\.ttf|\.otf|Fonts[\\/]")

    def test_kit_path_matches_file(self):
        kit = (ADDON / "UI" / "Kit.lua").read_text(encoding="utf-8")
        m = re.search(r'A\.FONT_WASK = A\.ADDON_PATH \.\. "([^"]+)"', kit)   # 폴더 경로는 Core.lua 가 애드온 이름으로 정한다
        self.assertIsNotNone(m)
        core = (ADDON / "Core" / "Core.lua").read_text(encoding="utf-8")
        self.assertIn('A.ADDON_PATH = "Interface\\\\AddOns\\\\" .. ADDON .. "\\\\"', core)
        rel = ("Interface\\\\AddOns\\\\" + ADDON.name + "\\\\" + m.group(1)).replace("\\\\", "/")
        self.assertEqual(rel, "Interface/AddOns/WowAsk/Fonts/WantedSans-Regular.ttf")
        self.assertTrue((ADDON / rel.split("WowAsk/", 1)[1]).is_file())

    def test_addon_text_is_covered_by_the_font(self):
        """코드 안의 비 ASCII 글자(주석 제외)가 글꼴에 있다. 없는 기호는 허용 목록(게임 글꼴 칸)만."""
        from fontTools.ttLib import TTFont
        cmap = TTFont(str(FONTS / "WantedSans-Regular.ttf"), recalcTimestamp=False).getBestCmap()
        missing = {}
        for p in ADDON.rglob("*.lua"):
            if "tests" in p.parts:
                continue
            for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
                code = re.sub(r"--.*$", "", line)
                for ch in code:
                    if ord(ch) > 0x7E and ord(ch) not in cmap and ch not in SYMBOL_ONLY:
                        missing.setdefault(ch, []).append(f"{p.name}:{n}")
        self.assertFalse(missing, {hex(ord(k)): v[:3] for k, v in missing.items()})


if __name__ == "__main__":
    unittest.main()
