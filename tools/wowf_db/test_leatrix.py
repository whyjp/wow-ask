"""leatrix.py 시험. **실제 Leatrix 코드/데이터는 쓰지 않는다**: 구조만 흉내 낸 합성 Lua 문자열(임의 지도 번호/이름)로 시험한다."""
import json
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
sys.path.insert(0, str(HERE))

import build as B  # noqa: E402
import leatrix as LX  # noqa: E402
import openmap as OM  # noqa: E402
import test_openmap as TO  # noqa: E402

TOC = "## Interface: 16001\n## Title: Fake Maps\n## Version: 9.9.1\n## Author: Someone\n"

# 합성: 함수 안의 지역 레벨 표(레벨 없는 도시 행, 주석 행 포함)
ZONES = """
local function Other() end
		local function SetupZoneLevels()
			local mapTable = {
				-- Fake Continent
				--[[Alpha Vale]]		[9001] = {minLevel = 5, 	maxLevel = 15,		minFish = "1",},
				--[[Beta Hills]]		[9002] = {minLevel = 20, 	maxLevel = 30},
				--[[Gamma City]]		[9003] = {minFish = "1",},
				-- [9004] = {minLevel = 1, maxLevel = 2},
				--[[Bad Range]]		[9005] = {minLevel = 40, 	maxLevel = 30},
			}
			local function AreaLabelOnUpdate() end
		end
		[9999] = {minLevel = 1, maxLevel = 99},
"""

# 합성: 지도별 지점 표. 한 줄에 여러 항목, 이어 붙인 이름, 주석 처리된 항목, 문자열 안의 쉼표/중괄호
ICONS = '''
	local L = Fake.L
	Fake["Icons"] = {
		--[[Alpha Vale]] [9001] = {
			{"Dungeon", 10.5, 20.5, L["Fake Dungeon"], L["Dungeon"], dnTex, 11, 14},
			{"Spirit", 48.7, 55.5, L["Spirit Healer"], nil, spTex, nil, nil},
			-- {"Spirit", 1.0, 2.0, L["Hidden Healer"], nil, spTex},
			{"TravelA", 12.8, 51.2, L["Boat to"] .. " " .. L["Faraway Isle"], nil, fATex, nil, nil, nil, nil, nil, 0, 9100},
			{"FlightA", 45.8, 46.1, L["Flight Camp"] .. ", " .. L["Alpha"], nil, tATex, nil, nil},
			{"Arrow", 80.7, 34.2, L["Beta Hills"], nil, arTex, nil, nil, nil, nil, nil, 0, 9002},
		},
		--[[Beta Hills]] [9002] = {
			{"Raid", 33.7, 20.7, L["Fake Raid"], L["Raid"], rdTex, 60, 60}, {"Dungeon", 43.6, 19.5, L["Fake, Dungeon {Gate}"], L["Dungeon"], dnTex, 58, 60},
			{"Dunraid", 34.8, 85.3, L["Fake Mountain"], L["Fake A"] .. ", " .. L["Fake B"] .. ", |n" .. L["Fake C"], dnTex, 52, 60},
			{"PortalA", 12.0, 56.2, L["Portal to"] .. " " .. L["Fake City"], nil, fATex, nil, nil, nil, nil, nil, 0, 9003},
			{"TravelH", 5.0, 6.0, L["Zeppelin to"] .. " " .. L["Faraway Isle"], nil, fHTex, nil, nil, nil, nil, nil, 0, 9100},
			{"Weird", 1.0, 1.0, SomeFunction(), nil},
		},
	}
'''


class TestParse(unittest.TestCase):
    def test_toc_version(self):
        self.assertEqual(LX.toc_version(TOC), "9.9.1")
        self.assertIsNone(LX.toc_version("## Title: x"))

    def test_zone_levels(self):
        lv, skipped = LX.parse_zone_levels(ZONES)
        self.assertEqual(lv, {9001: (5, 15), 9002: (20, 30)})        # 주석 행, 레벨 없는 도시, 잘못된 범위, 함수 밖 행은 제외
        self.assertEqual(sorted(skipped), ["9003", "9005"])
        self.assertEqual(LX.parse_zone_levels("nothing")[0], {})

    def test_eval_name_is_literal_only(self):
        self.assertEqual(LX.eval_name('L["A"] .. ", " .. L["B"]'), "A, B")
        self.assertIsNone(LX.eval_name("nil"))
        for bad in ('Foo()', 'L["A"] .. os.exit()', "x"):
            with self.assertRaises(ValueError):
                LX.eval_name(bad)

    def test_pois(self):
        pois, bad = LX.parse_pois(ICONS)
        by = {(p["ui_map_id"], p["name_en"]): p for p in pois}
        d = by[(9001, "Fake Dungeon")]
        self.assertEqual((d["kind"], d["x"], d["y"], d["level_min"], d["level_max"]), ("dungeon", 10.5, 20.5, 11, 14))
        self.assertEqual(by[(9001, "Spirit Healer")]["kind"], "spirit")
        self.assertNotIn((9001, "Hidden Healer"), by)                                  # 주석 처리된 항목
        t = by[(9001, "Boat to Faraway Isle")]
        self.assertEqual((t["kind"], t["subkind"], t["faction"], t["target_map_id"]), ("transport", "boat", "Alliance", 9100))
        self.assertEqual(by[(9002, "Zeppelin to Faraway Isle")]["subkind"], "zeppelin")
        self.assertEqual(by[(9002, "Zeppelin to Faraway Isle")]["faction"], "Horde")
        self.assertEqual(by[(9001, "Flight Camp, Alpha")]["kind"], "flight")
        self.assertEqual(by[(9001, "Beta Hills")]["kind"], "crossing")
        self.assertEqual(by[(9002, "Fake Raid")]["kind"], "raid")
        self.assertIn((9002, "Fake, Dungeon {Gate}"), by)                              # 문자열 속 쉼표/중괄호, 한 줄 두 항목
        c = by[(9002, "Fake Mountain")]
        self.assertEqual((c["kind"], c["level_min"], c["detail_en"]), ("dungeon_complex", 52, "Fake A, Fake B, |nFake C"))
        self.assertEqual(by[(9002, "Portal to Fake City")]["kind"], "portal")
        self.assertEqual(len(bad), 1)                                                  # SomeFunction() 항목은 실패로 센다
        self.assertEqual(len(pois), 10)


class TestExtractAndApply(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="wowf_lx_"))
        self.addon = self.dir / "game" / "Interface" / "AddOns" / "Leatrix_Maps"
        self.addon.mkdir(parents=True)
        (self.addon / LX.TOC).write_text(TOC, encoding="utf-8")
        (self.addon / LX.LEVELS_FILE).write_text(ZONES, encoding="utf-8")
        (self.addon / LX.ICONS_FILE).write_text(ICONS, encoding="utf-8")
        self.extract = self.dir / "vendor" / "leatrix_extract.json"

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def make_db(self):
        db = self.dir / "local.sqlite"
        con = sqlite3.connect(db)
        con.executescript("""
            CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
            CREATE TABLE areas(kind TEXT, id INTEGER, name_ko TEXT, name_en TEXT, parent_id INTEGER, continent_id INTEGER,
              exploration_level INTEGER, faction_group_mask INTEGER, flags INTEGER, PRIMARY KEY(kind, id));
            CREATE TABLE dungeons(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, map_id INTEGER, map_ko TEXT,
              max_players INTEGER, level_min INTEGER, level_max INTEGER);
            CREATE TABLE npcs(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT);
        """)
        con.executemany("INSERT INTO areas(kind,id,name_ko,name_en) VALUES('uimap',?,?,?)",
                        [(9001, "알파 계곡", "Alpha Vale"), (9002, "베타 언덕", "Beta Hills"), (9100, "먼 섬", "Faraway Isle")])
        con.execute("INSERT INTO dungeons VALUES(1,'가짜 던전','Fake Dungeon',5,'가짜',5,NULL,NULL)")
        con.execute("INSERT INTO npcs VALUES(1,'영혼의 치유사','Spirit Healer')")
        con.executescript(OM.SCHEMA)
        con.execute("INSERT INTO zone_levels VALUES(9001,1,'Alpha Vale','알파 계곡',5,15,NULL,NULL,'openmap@abc1234')")
        con.execute("INSERT INTO zone_levels VALUES(9002,2,'Beta Hills','베타 언덕',22,30,NULL,NULL,'openmap@abc1234')")
        con.commit()
        con.close()
        return db

    def test_extract_is_minimal_and_attributed(self):
        r = LX.update_extract(self.dir / "game", self.extract)
        self.assertEqual((r["version"], r["zone_levels"]), ("9.9.1", 2))
        raw = self.extract.read_text(encoding="utf-8")
        self.assertTrue(raw.startswith('{\n"_attribution"'))                              # 출처 고지가 맨 앞
        d = json.loads(raw)
        for k in LX.ATTRIBUTION_REQUIRED:
            self.assertTrue(d["_attribution"][k], k)
        self.assertEqual(d["_attribution"]["author"], "Leatrix")
        self.assertIn("All Rights Reserved", d["_attribution"]["license"])
        self.assertIn("미확인", d["_attribution"]["permission"])
        kinds = {p["kind"] for p in d["pois"]}
        self.assertEqual(kinds, {"dungeon", "raid", "dungeon_complex", "spirit", "portal", "transport"})   # 비행/화살표 제외
        self.assertTrue(all("detail_en" not in p for p in d["pois"]))
        self.assertNotIn("Fake A", raw)                                                    # 부제(문장) 미포함
        self.assertNotIn("SomeFunction", raw)

    def test_no_install_changes_nothing(self):
        self.assertEqual(LX.find_install(self.dir / "empty"), None)
        r = LX.update_extract(self.dir / "empty", self.extract)
        self.assertIn("skipped", r)
        self.assertFalse(self.extract.exists())

    def test_apply_from_extract_separate_rows_and_ko(self):
        LX.update_extract(self.dir / "game", self.extract)
        db = self.make_db()
        r = LX.apply(db, self.extract)
        self.assertEqual((r["zone_levels"], r["map_pois"], r["version"]), (2, 8, "9.9.1"))
        con = sqlite3.connect(db)
        try:
            rows = con.execute("SELECT ui_map_id, source, level_min, level_max FROM zone_levels ORDER BY ui_map_id, source").fetchall()
            self.assertEqual(rows, [(9001, "leatrix@9.9.1", 5, 15), (9001, "openmap@abc1234", 5, 15),
                                    (9002, "leatrix@9.9.1", 20, 30), (9002, "openmap@abc1234", 22, 30)])   # 덮어쓰지 않는다
            ko = dict(con.execute("SELECT name_en, name_ko FROM map_pois"))
            self.assertEqual(ko["Spirit Healer"], "영혼의 치유사")                          # npcs name_en 정확 일치
            self.assertEqual(ko["Fake Dungeon"], "가짜 던전")
            self.assertIsNone(ko["Boat to Faraway Isle"])                                   # 못 맞추면 NULL(지어내지 않음)
            self.assertTrue(all(s.startswith("leatrix@") for (s,) in con.execute("SELECT DISTINCT source FROM map_pois")))
            m = dict(con.execute("SELECT key, value FROM meta"))
            summ = json.loads(m["leatrix_summary"])
            self.assertEqual(summ["compare"]["zones_both"], 2)
            self.assertEqual(summ["compare"]["zones_equal"], 1)
            self.assertEqual(r["_report"]["zones_diff"][0]["openmap"], [22, 30])             # 불일치는 두 값 모두 보인다
        finally:
            con.close()

    def test_apply_is_idempotent_and_removal_clears_rows(self):
        LX.update_extract(self.dir / "game", self.extract)
        db = self.make_db()
        LX.apply(db, self.extract)
        LX.apply(db, self.extract)
        con = sqlite3.connect(db)
        n = con.execute("SELECT COUNT(*) FROM zone_levels WHERE source LIKE 'leatrix@%'").fetchone()[0]
        con.close()
        self.assertEqual(n, 2)
        for kw in ({"enabled": False}, {"extract_path": self.dir / "gone.json"}):          # --no-leatrix / 파일 제거
            args = {"extract_path": self.extract, **kw}
            r = LX.apply(db, **args)
            self.assertIn("skipped", r)
            con = sqlite3.connect(db)
            try:
                self.assertEqual(con.execute("SELECT COUNT(*) FROM zone_levels WHERE source LIKE 'leatrix@%'").fetchone()[0], 0)
                self.assertEqual(con.execute("SELECT COUNT(*) FROM zone_levels WHERE source LIKE 'openmap@%'").fetchone()[0], 2)
                self.assertIsNone(con.execute("SELECT 1 FROM sqlite_master WHERE name='map_pois'").fetchone())
                self.assertEqual(con.execute("SELECT COUNT(*) FROM meta WHERE key LIKE 'leatrix_%'").fetchone()[0], 0)
            finally:
                con.close()
            LX.apply(db, self.extract)                                                      # 다시 넣어 다음 반복에 대비

    def test_extract_without_attribution_is_refused(self):
        LX.update_extract(self.dir / "game", self.extract)
        d = json.loads(self.extract.read_text(encoding="utf-8"))
        del d["_attribution"]["permission"]
        self.extract.write_text(json.dumps(d), encoding="utf-8")
        self.assertIsNone(LX.load_extract(self.extract))                                    # 출처 표기 없는 데이터는 쓰지 않는다
        self.assertIsNone(LX.load_extract(self.dir / "missing.json"))

    def test_default_build_does_not_rewrite_repo_file(self):
        before = LX.EXTRACT_PATH.read_bytes() if LX.EXTRACT_PATH.exists() else None
        db = self.make_db()
        out = B.apply_leatrix(db, False, self.dir / "game", True)                           # update=False: 설치본을 읽지 않는다
        self.assertNotIn("extract", out)
        after = LX.EXTRACT_PATH.read_bytes() if LX.EXTRACT_PATH.exists() else None
        self.assertEqual(before, after)


class TestLeatrixAttribution(unittest.TestCase):
    """위험 관리 장치: 추출 파일, README, NOTICE, 공개 전환 점검표가 함께 있어야 한다."""

    def test_leatrix_attribution(self):
        d = LX.EXTRACT_DIR
        if not (d / "leatrix_extract.json").exists():
            self.skipTest("추출 파일이 없다(제거된 상태)")
        raw = (d / "leatrix_extract.json").read_text(encoding="utf-8")
        self.assertTrue(raw.startswith('{\n"_attribution"'), "출처 고지가 파일 맨 앞이어야 한다")
        data = LX.load_extract(d / "leatrix_extract.json")
        self.assertIsNotNone(data, "_attribution 필수 필드 누락")
        at = data["_attribution"]
        self.assertEqual(at["author"], "Leatrix")
        self.assertIn("curseforge.com/wow/addons/leatrix-maps", at["url"])
        self.assertIn("All Rights Reserved", at["license"])
        self.assertTrue((d / "README.md").is_file())
        self.assertTrue((d / "NOTICE.txt").is_file())
        notice = (REPO / "NOTICE.md").read_text(encoding="utf-8")
        self.assertIn("Leatrix Maps", notice)
        self.assertIn("All Rights Reserved", notice)
        self.assertIn("미확인", notice)
        audit = (REPO / "docs" / "release-audit.md").read_text(encoding="utf-8")
        self.assertIn("tools/wowf_db/vendor/leatrix", audit)
        self.assertTrue((REPO / "docs" / "results" / "leatrix-permission-request.md").is_file())

    def test_only_minimal_kinds_in_repo_file(self):
        p = LX.EXTRACT_PATH
        if not p.exists():
            self.skipTest("추출 파일이 없다")
        d = json.loads(p.read_text(encoding="utf-8"))
        self.assertLessEqual({x["kind"] for x in d["pois"]}, set(LX.KEEP_KINDS))
        self.assertLessEqual(set(d), {"_attribution", "schema", "zone_levels", "pois"})
        self.assertLess(p.stat().st_size, 200_000)


if __name__ == "__main__":
    unittest.main()
