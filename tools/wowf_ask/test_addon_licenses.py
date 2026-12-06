"""인게임 설정 > 라이선스 탭 데이터(docs/11 39절) 시험. NOTICE.md 와 tools/addon_licenses.json, 생성 파일 LicenseData.lua 가 어긋나지 않는지 본다(게임 실행 없음)."""
import copy
import importlib.util
import json
import re
import subprocess
import sys
import tempfile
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


def mutate(text: str, old: str, new: str) -> str:
    assert text.count(old) == 1, (old, text.count(old))
    return text.replace(old, new)


class AddonLicensesTest(unittest.TestCase):
    def setUp(self):
        self.data = GEN.load()
        self.by = {e["id"]: e for e in self.data["entries"]}

    def errs(self, data=None, notice=None):
        return GEN.validate(data if data is not None else self.data, notice if notice is not None else NOTICE)

    def test_check_command_passes(self):
        r = subprocess.run([sys.executable, "-X", "utf8", str(SCRIPT), "--check"], capture_output=True, text=True, encoding="utf-8", timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(r.stdout.startswith("OK "), r.stdout)

    def test_script_and_this_file_have_no_invalid_escapes(self):
        for p in (SCRIPT, Path(__file__)):
            r = subprocess.run([sys.executable, "-W", "error", "-c", f"import ast,sys; ast.parse(open(sys.argv[1], encoding='utf-8').read())", str(p)],
                               capture_output=True, text=True, encoding="utf-8", timeout=60)
            self.assertEqual(r.returncode, 0, p.name + ": " + r.stderr)

    def test_every_notice_section_has_an_entry(self):
        secs = GEN.sections(NOTICE)
        used = {e["section"] for e in self.data["entries"]}
        missing = [h for h in secs if h != GEN.PREAMBLE and h not in GEN.META_SECTIONS and h not in used]
        self.assertEqual(missing, [], "NOTICE.md 의 절에 대응하는 인게임 항목이 없다")
        self.assertEqual([s for s in used if s not in secs], [], "항목이 가리키는 NOTICE.md 절이 없다")

    def test_required_entries_and_facts(self):
        for k in GEN.REQUIRED_IDS:
            self.assertIn(k, self.by)
        self.assertEqual(self.by["wanted-sans"]["license"], "SIL OFL 1.1")
        self.assertIn("SIL Open Font License 1.1", NOTICE)
        self.assertIn("All Rights Reserved", self.by["leatrix"]["license"])
        self.assertTrue(self.by["leatrix"]["check"] and "확인 필요" in self.by["leatrix"]["cond"])
        self.assertIn("GPL", self.by["wask"]["license"])
        self.assertIn("BLIZZARD", (ROOT / "licenses/Blizzard-WagoDB2.txt").read_text(encoding="utf-8").upper())
        self.assertEqual(len(self.by), len(self.data["entries"]))
        self.assertEqual(len(self.data["entries"]), 12)   # NOTICE.md 의 `##` 절(요약, 한계 제외) 하나에 항목 하나

    def test_trimmed_entries_are_gone(self):
        # 설계 참고, 조사만 한 원천, LLM 위키 출처, 갓존슨 항목은 라이선스 목록에 두지 않는다(12개)
        gone = ("wow-ai", "wow-forever-codex", "llm-wiki", "godjohnson", "research")
        self.assertEqual(len(self.data["entries"]), 12)
        for k in gone:
            self.assertNotIn(k, self.by)
        self.assertEqual(self.data["entries"][0]["id"], "wask")
        self.assertEqual(self.data["entries"][-1]["id"], "wowf-io")
        secs = GEN.sections(NOTICE)
        for h in ("wow-ai", "wow-forever-codex", "LLM 위키(`wiki/`)의 출처", "갓존슨(GodJohnson) 통합 애드온", "조사만 한 원천"):
            self.assertNotIn(h, secs)
        used = {e["section"] for e in self.data["entries"]}
        self.assertEqual(sorted(h for h in secs if h != GEN.PREAMBLE and h not in GEN.META_SECTIONS), sorted(used - {GEN.PREAMBLE}))
        lua = (ADDON / "Core" / "LicenseData.lua").read_text(encoding="utf-8")
        for k in gone:
            self.assertNotIn(f'id = "{k}"', lua)
        self.assertEqual(lua.count("  { id = "), 12)

    def test_wiki_fact_source_rows_stay_in_the_summary(self):
        # 위키 사실의 출처 3행은 탭 항목 없이 요약 표에만 남는다(begchi.com 은 CC BY-NC-ND 라 저작자 표시가 필요하다)
        rows = [ln for ln in GEN.sections(NOTICE)["요약"].splitlines() if ln.startswith("|")]
        for key, lic in (("begchi.com", "CC BY-NC-ND"), ("games.gg", "각 작성자 권리"), ("Blizzard 뉴스", "Blizzard 권리")):
            hit = [ln for ln in rows if key in ln.split("|")[1]]
            self.assertEqual(len(hit), 1, key)
            self.assertIn(lic, hit[0].split("|")[4], key)

    def test_generated_file_matches_source(self):
        self.assertEqual((ADDON / "Core" / "LicenseData.lua").read_bytes().decode("utf-8"), GEN.render(self.data))

    def test_toc_loads_data_before_settings(self):
        toc = (ADDON / "WowfAsk.toc").read_text(encoding="utf-8").splitlines()
        i = toc.index("Core\\LicenseData.lua")
        self.assertLess(i, toc.index("UI\\Settings.lua"))
        self.assertLess(toc.index("UI\\License.lua"), toc.index("UI\\Settings.lua"))

    def test_notice_points_to_the_license_tab(self):
        sec = GEN.sections(NOTICE)["Wanted Sans (대시보드·인게임 글꼴)"]
        self.assertIn("설정 > 라이선스 탭", sec)

    def test_files_are_real_and_urls_are_in_notice(self):
        for e in self.data["entries"]:
            for p in e["files"]:
                self.assertTrue((ROOT / p).is_file(), p)
            if e["src"].startswith("http"):
                self.assertIn(e["src"], NOTICE)

    def test_user_text_has_no_dated_or_trailing_noise(self):
        for e in self.data["entries"]:
            for k in ("name", "use", "license", "cond", "src", "tip"):
                v = e[k]
                self.assertEqual(v, v.strip(), f"{e['id']}.{k}: 앞뒤 공백")
                self.assertNotIn("--", v)
                self.assertNotIn("사용자 결정", v, f"{e['id']}.{k}: 게임 안 문구에는 '프로젝트 결정'")
                self.assertIsNone(re.search(r"20\d\d-\d\d-\d\d", v), f"{e['id']}.{k}: 날짜")

    # ---- 값 대조(NOTICE 와 JSON 이 어긋나면 --check 가 실패해야 한다) ----
    def test_validate_catches_drift(self):
        self.assertEqual(self.errs(), [])
        d = copy.deepcopy(self.data)
        d["entries"] = [e for e in d["entries"] if e["id"] != "wanted-sans"]
        self.assertTrue(any("필수 항목 없음: wanted-sans" in x for x in self.errs(d)))
        self.assertTrue(any("대응 항목이 없다" in x for x in self.errs(d)))
        d = copy.deepcopy(self.data)
        d["entries"][1]["terms"] = ["이 문구는 NOTICE 에 없다"]
        self.assertTrue(any("한 줄 안에 문구가 없다" in x for x in self.errs(d)))
        d = copy.deepcopy(self.data)
        d["entries"][1]["cond"] = "아주 " * 20 + "긴 조건 문구"
        self.assertTrue(any("폭" in x for x in self.errs(d)))
        d = copy.deepcopy(self.data)
        for e in d["entries"]:
            if e["id"] == "leatrix":
                e["check"] = False
        self.assertTrue(any("leatrix" in x for x in self.errs(d)))
        d = copy.deepcopy(self.data)
        d["entries"][0]["tip"] = "파이프 | 금지"
        self.assertTrue(any("'|'" in x for x in self.errs(d)))
        self.assertTrue(any("NOTICE.md 에 절이 없다" in x for x in self.errs(notice=NOTICE.replace("## azeroth.wiki (구 wowdb.wiki)\n", "## azeroth.wiki2\n"))))

    def test_license_value_mutations_in_notice_fail(self):
        # NOTICE 의 `- 라이선스:` 줄 값을 바꾸면(절 안의 MIT 전문 같은 다른 줄이 남아 있어도) 실패해야 한다
        for old, new, eid in (
            ("- 라이선스: MIT, `Copyright (c) 2022 wowsims team`", "- 라이선스: GPL-2.0, `Copyright (c) 2022 wowsims team`", "wowsims"),
            ("- 라이선스: MIT, `Copyright (c) 2019`", "- 라이선스: GPL-2.0, `Copyright (c) 2019`", "whatstraining"),
            ("- 라이선스: forever-db 는 병합 데이터 전체를 GPL-3.0으로 배포한다고 표기한다.", "- 라이선스: forever-db 는 병합 데이터 전체를 GPL-2.0으로 배포한다고 표기한다.", "foreverdb"),
            ("- 라이선스: MIT, `Copyright (c) 2026 OpenMap contributors`", "- 라이선스: GPL-2.0, `Copyright (c) 2026 OpenMap contributors`", "openmap"),
            ("- 라이선스: SIL Open Font License 1.1", "- 라이선스: CC0", "wanted-sans"),
        ):
            errs = self.errs(notice=mutate(NOTICE, old, new))
            self.assertTrue(any(x.startswith(eid + ":") for x in errs), f"{eid}: 변이가 통과함 {errs}")

    def test_license_value_mutations_in_json_fail(self):
        for eid, new in (("wowsims", "GPL-2.0"), ("openmap", "GPL-3.0"), ("wanted-sans", "MIT"), ("leatrix", "MIT"), ("wask", "MIT"), ("foreverdb", "MIT")):
            d = copy.deepcopy(self.data)
            for e in d["entries"]:
                if e["id"] == eid:
                    e["license"] = new
            errs = self.errs(d)
            self.assertTrue(any(x.startswith(eid + ":") and "표시 라이선스" in x for x in errs), f"{eid}: 변이가 통과함 {errs}")

    def test_check_command_fails_on_mutated_notice_copy(self):
        mutated = mutate(NOTICE, "- 라이선스: MIT, `Copyright (c) 2022 wowsims team`", "- 라이선스: GPL-2.0, `Copyright (c) 2022 wowsims team`")
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "NOTICE.md"
            p.write_text(mutated, encoding="utf-8")
            r = subprocess.run([sys.executable, "-X", "utf8", str(SCRIPT), "--check", "--notice", str(p)], capture_output=True, text=True, encoding="utf-8", timeout=120)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("wowsims", r.stdout)

    def test_check_flag_requires_a_notice_caveat(self):
        # check 항목은 NOTICE 절에 [미검증]/미확인/[추정] 단서가 있어야 한다. wago 의 단서를 지우면 실패
        sec = "wago.tools DB2 (Blizzard 게임 데이터)"
        body = GEN.sections(NOTICE)[sec]
        self.assertIn("[미검증]", body)
        self.assertTrue(self.by["wago"]["check"])
        self.assertIn("확인 필요", self.by["wago"]["cond"])
        self.assertNotIn("개인 사용", self.by["wago"]["cond"] + self.by["wago"]["tip"])
        self.assertIn("재배포 허락은 확인하지 못했", self.by["wago"]["tip"])      # 허락을 받았다고 쓰지 않는다
        self.assertIn("데이터 팩에 포함해 배포", self.by["wago"]["tip"])
        errs = self.errs(notice=NOTICE.replace("- 배포 단서 `[미검증]`:", "- 배포 단서:"))
        self.assertTrue(any(x.startswith("wago:") for x in errs), errs)

    def test_wago_and_wask_facts(self):
        wago = self.by["wago"]
        self.assertNotIn("저장소에 없음", wago["cond"])
        self.assertIn("데이터 팩", wago["tip"])
        self.assertNotIn("Data_*.lua", wago["tip"])   # 게임 AddOns 에 데이터 파일을 두지 않는다
        self.assertIn("Leatrix", self.by["wask"]["tip"])
        self.assertIn("아래 항목", self.by["wask"]["cond"])
        self.assertIn("Leatrix", NOTICE)

    def test_split_files(self):
        inst, repo = GEN.split_files(["LICENSE", "dev/WowfAsk/Fonts/OFL.txt", "licenses/GPL-3.0.md", "licenses/x.txt", "docs/a.md"])
        self.assertEqual(inst, ["WowfAsk/Fonts/OFL.txt"])   # licenses/ 는 게임 AddOns 에 연결하지 않는다: 저장소 경로
        self.assertEqual(repo, ["LICENSE", "licenses/GPL-3.0.md", "licenses/x.txt", "docs/a.md"])
        lua = (ADDON / "Core" / "LicenseData.lua").read_text(encoding="utf-8")
        self.assertNotIn('"dev/WowfAsk/', lua)               # 게임 폴더 안 파일은 dev/ 를 뗀 경로
        self.assertIn('repo = { "licenses/', lua)           # 데이터 고지 전문은 저장소 경로로만

    def test_leatrix_docs_agree_with_the_repository(self):
        # NOTICE.md 는 추출 값을 저장소에 포함한다고 적는다: 실제 파일이 있어야 하고 docs/27 이 '제외'로 말하지 않는다
        self.assertTrue((ROOT / "tools/wowf_db/vendor/leatrix/leatrix_extract.json").is_file())
        doc27 = (ROOT / "docs/27-forever-db-import.md").read_text(encoding="utf-8")
        self.assertNotIn("Leatrix(All Rights Reserved)와 갓존슨 D류는 계속 제외", doc27)

    def test_lua_escape(self):
        bs = chr(92)
        self.assertEqual(GEN.lua_str('a"b' + bs + 'c'), '"a' + bs + '"b' + bs + bs + 'c"')

    def test_generated_text_has_no_lua_comment_marker(self):
        for e in self.data["entries"]:
            for k in ("name", "use", "license", "cond", "src", "tip"):
                self.assertNotIn("--", e[k])


if __name__ == "__main__":
    unittest.main()
