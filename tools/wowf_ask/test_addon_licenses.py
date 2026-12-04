"""인게임 설정 > 라이선스 탭 데이터(docs/11 39절) 시험. NOTICE.md 와 tools/addon_licenses.json, 생성 파일 LicenseData.lua 가 어긋나지 않는지 본다(게임 실행 없음)."""
import copy
import importlib.util
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "tools" / "gen_addon_licenses.py"
ADDON = ROOT / "dev" / "WowfAsk"

_spec = importlib.util.spec_from_file_location("gen_addon_licenses", SCRIPT)
GEN = importlib.util.module_from_spec(_spec)
sys.modules["gen_addon_licenses"] = GEN
_spec.loader.exec_module(GEN)

NOTICE = (ROOT / "NOTICE.md").read_text(encoding="utf-8")


class AddonLicensesTest(unittest.TestCase):
    def setUp(self):
        self.data = GEN.load()

    def test_check_command_passes(self):
        r = subprocess.run([sys.executable, "-X", "utf8", str(SCRIPT), "--check"], capture_output=True, text=True, encoding="utf-8", timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(r.stdout.startswith("OK "), r.stdout)

    def test_every_notice_section_has_an_entry(self):
        secs = GEN.sections(NOTICE)
        used = {e["section"] for e in self.data["entries"]}
        missing = [h for h in secs if h != GEN.PREAMBLE and h not in GEN.META_SECTIONS and h not in used]
        self.assertEqual(missing, [], "NOTICE.md 의 절에 대응하는 인게임 항목이 없다")
        self.assertEqual([s for s in used if s not in secs], [], "항목이 가리키는 NOTICE.md 절이 없다")

    def test_required_entries_and_facts(self):
        by = {e["id"]: e for e in self.data["entries"]}
        for k in GEN.REQUIRED_IDS:
            self.assertIn(k, by)
        self.assertEqual(by["wanted-sans"]["license"], "SIL OFL 1.1")
        self.assertIn("SIL Open Font License 1.1", NOTICE)
        self.assertIn("All Rights Reserved", by["leatrix"]["license"])
        self.assertTrue(by["leatrix"]["check"] and "확인 필요" in by["leatrix"]["cond"])
        self.assertIn("GPL", by["wask"]["license"])
        self.assertIn("BLIZZARD", (ROOT / "dev/WowfAskData/Licenses/Blizzard-WagoDB2.txt").read_text(encoding="utf-8").upper())
        self.assertEqual(len(by), len(self.data["entries"]))
        self.assertEqual(len(self.data["entries"]), 16)

    def test_research_only_entry_is_last_and_marked(self):
        last = self.data["entries"][-1]
        self.assertEqual(last["id"], "research")
        self.assertIn("사용 안 함", last["name"])

    def test_generated_file_matches_source(self):
        self.assertEqual((ADDON / "Core" / "LicenseData.lua").read_bytes().decode("utf-8"), GEN.render(self.data))

    def test_toc_loads_data_before_settings(self):
        toc = (ADDON / "WowfAsk.toc").read_text(encoding="utf-8").splitlines()
        i = toc.index("Core\LicenseData.lua")
        self.assertLess(i, toc.index("UI\Settings.lua"))
        self.assertLess(toc.index("UI\License.lua"), toc.index("UI\Settings.lua"))

    def test_notice_points_to_the_license_tab(self):
        sec = GEN.sections(NOTICE)["Wanted Sans (대시보드·인게임 글꼴)"]
        self.assertIn("설정 > 라이선스 탭", sec)

    def test_files_are_real_and_urls_are_in_notice(self):
        for e in self.data["entries"]:
            for p in e["files"]:
                self.assertTrue((ROOT / p).is_file(), p)
            if e["src"].startswith("http"):
                self.assertIn(e["src"], NOTICE)

    def test_validate_catches_drift(self):
        good = GEN.validate(self.data, NOTICE)
        self.assertEqual(good, [])
        d = copy.deepcopy(self.data)
        d["entries"] = [e for e in d["entries"] if e["id"] != "wanted-sans"]
        self.assertTrue(any("필수 항목 없음: wanted-sans" in x for x in GEN.validate(d, NOTICE)))
        self.assertTrue(any("대응 항목이 없다" in x for x in GEN.validate(d, NOTICE)))
        d = copy.deepcopy(self.data)
        d["entries"][1]["terms"] = ["이 문구는 NOTICE 에 없다"]
        self.assertTrue(any("절 '" in x and "문구가 없다" in x for x in GEN.validate(d, NOTICE)))
        d = copy.deepcopy(self.data)
        d["entries"][1]["cond"] = "아주 " * 20 + "긴 조건 문구"
        self.assertTrue(any("폭" in x for x in GEN.validate(d, NOTICE)))
        d = copy.deepcopy(self.data)
        for e in d["entries"]:
            if e["id"] == "leatrix":
                e["check"] = False
        self.assertTrue(any("leatrix" in x for x in GEN.validate(d, NOTICE)))
        d = copy.deepcopy(self.data)
        d["entries"][0]["tip"] = "파이프 | 금지"
        self.assertTrue(any("'|'" in x for x in GEN.validate(d, NOTICE)))
        self.assertTrue(any("NOTICE.md 에 절이 없다" in x for x in GEN.validate(self.data, NOTICE.replace("## wow-ai\n", "## wow-ai2\n"))))

    def test_lua_escape(self):
        bs = chr(92)
        self.assertEqual(GEN.lua_str('a"b' + bs + 'c'), '"a' + bs + '"b' + bs + bs + 'c"')

    def test_generated_text_has_no_lua_comment_marker(self):
        for e in self.data["entries"]:
            for k in ("name", "use", "license", "cond", "src", "tip"):
                self.assertNotIn("--", e[k])


if __name__ == "__main__":
    unittest.main()
