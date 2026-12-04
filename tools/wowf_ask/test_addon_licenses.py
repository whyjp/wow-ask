"""인게임 설정 > 라이선스 탭 데이터(docs/11 39절) 시험. NOTICE.md 와 tools/addon_licenses.json, 생성 파일 LicenseData.lua 가 어긋나지 않는지 본다(게임 실행 없음)."""
import copy
import importlib.util
import json
import re
import subprocess
import sys
import tempfile
import unittest
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "tools" / "gen_addon_licenses.py"
ADDON = ROOT / "dev" / "WowfAsk"

_spec = importlib.util.spec_from_file_location("gen_addon_licenses", SCRIPT)
GEN = importlib.util.module_from_spec(_spec)
sys.modules["gen_addon_licenses"] = GEN
_spec.loader.exec_module(GEN)

NOTICE = (ROOT / "NOTICE.md").read_text(encoding="utf-8")
WIKI_SEC = "LLM 위키(`wiki/`)의 출처"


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
        self.assertIn("BLIZZARD", (ROOT / "dev/WowfAskData/Licenses/Blizzard-WagoDB2.txt").read_text(encoding="utf-8").upper())
        self.assertEqual(len(self.by), len(self.data["entries"]))
        self.assertEqual(len(self.data["entries"]), 17)   # NOTICE.md 의 `##` 절(요약, 한계 제외) 하나에 항목 하나

    def test_research_only_entry_is_last_and_marked(self):
        last = self.data["entries"][-1]
        self.assertEqual(last["id"], "research")
        self.assertIn("사용 안 함", last["name"])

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
        self.assertTrue(any("NOTICE.md 에 절이 없다" in x for x in self.errs(notice=NOTICE.replace("## wow-ai\n", "## wow-ai2\n"))))

    def test_license_value_mutations_in_notice_fail(self):
        # NOTICE 의 `- 라이선스:` 줄 값을 바꾸면(절 안의 MIT 전문 같은 다른 줄이 남아 있어도) 실패해야 한다
        for old, new, eid in (
            ("- 라이선스: MIT, `Copyright (c) 2022 wowsims team`", "- 라이선스: GPL-2.0, `Copyright (c) 2022 wowsims team`", "wowsims"),
            ("- 라이선스: MIT, `Copyright (c) 2019`", "- 라이선스: GPL-2.0, `Copyright (c) 2019`", "whatstraining"),
            ("- 라이선스: MIT, `Copyright (c) 2026 chelinho139`", "- 라이선스: GPL-2.0, `Copyright (c) 2026 chelinho139`", "wow-ai"),
            ("- 라이선스: MIT, `Copyright (c) 2026 OpenMap contributors`", "- 라이선스: GPL-2.0, `Copyright (c) 2026 OpenMap contributors`", "openmap"),
            ("- 라이선스: SIL Open Font License 1.1", "- 라이선스: CC0", "wanted-sans"),
        ):
            errs = self.errs(notice=mutate(NOTICE, old, new))
            self.assertTrue(any(x.startswith(eid + ":") for x in errs), f"{eid}: 변이가 통과함 {errs}")

    def test_license_value_mutations_in_json_fail(self):
        for eid, new in (("wowsims", "GPL-2.0"), ("wow-ai", "GPL-3.0"), ("wanted-sans", "MIT"), ("leatrix", "MIT"), ("wask", "MIT"), ("foreverdb", "MIT")):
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
        self.assertIn("개인 사용 목적", self.by["wago"]["cond"] + self.by["wago"]["tip"])
        errs = self.errs(notice=NOTICE.replace("- 배포 단서 `[미검증]`:", "- 배포 단서:"))
        self.assertTrue(any(x.startswith("wago:") for x in errs), errs)

    def test_wago_and_wask_facts(self):
        wago = self.by["wago"]
        self.assertNotIn("저장소에 없음", wago["cond"])   # 사용자 PC 의 WowfAskData 에는 생성 Data_*.lua 가 있다
        self.assertIn("Data_*.lua", wago["tip"])
        self.assertIn("Leatrix", self.by["wask"]["tip"])
        self.assertIn("아래 항목", self.by["wask"]["cond"])
        self.assertIn("Leatrix", NOTICE)

    # ---- LLM 위키 출처: wiki frontmatter 의 도메인이 NOTICE 절에 있어야 한다 ----
    def test_wiki_frontmatter_domains_are_listed_in_notice(self):
        sec = GEN.sections(NOTICE)[WIKI_SEC]
        hosts = set()
        for f in (ROOT / "wiki").rglob("*.md"):
            m = re.match(r"---\n(.*?)\n---", f.read_text(encoding="utf-8"), re.S)
            if not m:
                continue
            for u in re.findall(r"https?://[^\s'\",)\]>]+", m.group(1)):
                hosts.add((urllib.parse.urlparse(u).netloc, u))
        self.assertTrue(hosts)
        missing = []
        for host, url in sorted(hosts):
            if host == "github.com":
                if url not in NOTICE:   # forever-db, QuestieDB 는 데이터 원천 절에 이미 있다
                    missing.append(url)
                continue
            if host.removeprefix("www.") not in sec:
                missing.append(host)
        self.assertEqual(missing, [], "wiki frontmatter 의 출처 사이트가 NOTICE.md 의 LLM 위키 절에 없다")

    def test_llm_wiki_entry_names_the_real_sources(self):
        tip = self.by["llm-wiki"]["tip"]
        for k in ("디시인사이드", "게임메카", "wow.gg", "Warcraft Tavern", "Blizzard 뉴스", "Wowhead", "WCLBox", "Forever Campfire", "games.gg", "인벤", "티스토리", "Warcraft Wiki", "azeroth.wiki", "비공식센터", "wowf.io", "공식 사이트"):
            self.assertIn(k, tip)
        sec = GEN.sections(NOTICE)[WIKI_SEC]
        for k in self.by["llm-wiki"]["terms"]:
            self.assertIn(k, sec)

    def test_split_files(self):
        inst, repo = GEN.split_files(["LICENSE", "dev/WowfAsk/Fonts/OFL.txt", "dev/WowfAskData/Licenses/GPL-3.0.md", "tools/wowf_db/licenses/x.txt", "docs/a.md"])
        self.assertEqual(inst, ["WowfAsk/Fonts/OFL.txt", "WowfAskData/Licenses/GPL-3.0.md"])
        self.assertEqual(repo, ["LICENSE", "tools/wowf_db/licenses/x.txt", "docs/a.md"])
        lua = (ADDON / "Core" / "LicenseData.lua").read_text(encoding="utf-8")
        self.assertNotIn('"dev/', lua)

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
