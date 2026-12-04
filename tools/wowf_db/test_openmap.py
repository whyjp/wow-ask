"""openmap.py 시험: 합성 표본(OpenMap 형식의 작은 Lua 문자열)으로 파서·좌표 변환·이름 맞춤·SQLite 적용. 네트워크 없음."""
import json
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import build as B  # noqa: E402
import openmap as OM  # noqa: E402

LEVELS = """-- Zone level ranges: [uiMapID] = { min, max }.
local _, ns = ...

ns.MapLevels = {
	-- Eastern Kingdoms
	[1429] = { 1, 10 },    -- Elwynn Forest
	[1436] = { 10, 20 },   -- Westfall
	[2548] = { 35, 45 },   -- Riverglades (warcraft.wiki.gg/wiki/Riverglades)
	[9999] = { 5, 3 },     -- 최소가 최대보다 큼: 건너뜀
	[9998] = { 5 },        -- 형식 아님: 건너뜀
	[9997] = { 1, 10 },    -- areas 에 없는 uimap: 이름 NULL, 보고
}
"""

PLACES = """-- Places on the map
local _, ns = ...

ns.MapPlaces = {
	instances = {
		{ 0, -11207.8, 1681.2, { { 36, "Deadmines", false, 17, 26 } } },
		{ 0, 2892.2, -811.3, { { 189, "Scarlet Monastery - Graveyard", false, 30, 38 }, { 189, "Scarlet Monastery - Library", false, 33, 41 } } },
		{ 1, -6790.6, -2891.3, { { 209, "Zul'Farrak", false, 44, 54 } } },
		{ nil, 0.085, 0.593, { { 2959, "City of Dalaran", false, 28, 35 } }, map = 1416 },
		{ nil, 0.375, 0.373, { { 3039, "Krol'dok Stronghold", false, 40, 47 } }, map = 2548 },
		{ 0, 1, 2, "형식 아님" },
	},
	unplaced = {
		{ 0, "Mystery Dungeon", false, 20, 30 },
	},
	bosses = {
		[36] = { "Sneed" },
	},
	transports = {
		{ "boat", "A", 0, 1, 2, 1, 3, 4 },
	},
}
"""

QDUNGEONS = '''---@type table<AreaId, DungeonZoneEntry>
local dungeons = {
    [209] = {"Shadowfang Keep",{10014,10015,10016,10017,10018,10019},130,{{130, 44.8, 67.8}}}, -- removed
    [1176] = {"Zul'Farrak",{978},440,{{440, 38.7, 20.1}}}, -- quests are 978
    [1337] = {"Uldaman",{1517,10033},3,{{3, 44.6, 12.1},{3, 65.2, 43.5}}},
    [2597] = {"Alterac Valley",nil,36,{(isHorde and {36, 39.5, 80.2}) or {36, 63.6, 58.8}}},
    [2011] = {"Scholomance",{10011,10012,10013},28,{{28, 69.7, 73.2}}},
}
'''

# 존 지도 두 개가 한 점을 함께 덮는다(통곡의 동굴처럼). Region_0/3 = X(남북), Region_1/4 = Y(동서).
ASSIGN = [
    {"UiMapID": "1434", "MapID": "1", "Region_0": "-1000", "Region_1": "-4000", "Region_3": "1000", "Region_4": "0"},
    {"UiMapID": "1435", "MapID": "1", "Region_0": "-2000", "Region_1": "-3000", "Region_3": "500", "Region_4": "1000"},
    {"UiMapID": "1436", "MapID": "0", "Region_0": "-12000", "Region_1": "0", "Region_3": "-10000", "Region_4": "3000"},
    {"UiMapID": "947", "MapID": "0", "Region_0": "-20000", "Region_1": "-20000", "Region_3": "20000", "Region_4": "20000"},
    {"UiMapID": "1449", "MapID": "1", "Region_0": "x", "Region_1": "0", "Region_3": "0", "Region_4": "0"},
]
UIMAP = [{"ID": "1434", "Type": "3"}, {"ID": "1435", "Type": "3"}, {"ID": "1436", "Type": "3"},
         {"ID": "947", "Type": "1"}, {"ID": "1449", "Type": "3"}]

AREAS = [
    {"kind": "uimap", "id": 1429, "name_ko": "엘윈 숲", "name_en": "Elwynn Forest", "parent_id": None, "exploration_level": None,
     "faction_group_mask": None},
    {"kind": "uimap", "id": 1436, "name_ko": "서부 몰락지대", "name_en": "Westfall", "parent_id": None, "exploration_level": None,
     "faction_group_mask": None},
    {"kind": "uimap", "id": 2548, "name_ko": None, "name_en": "Riverglades", "parent_id": None, "exploration_level": None,
     "faction_group_mask": None},
    {"kind": "uimap", "id": 1416, "name_ko": "알터랙 산맥", "name_en": "Alterac Mountains", "parent_id": None,
     "exploration_level": None, "faction_group_mask": None},
    {"kind": "area", "id": 12, "name_ko": "엘윈 숲", "name_en": "Elwynn Forest", "parent_id": None, "exploration_level": 0,
     "faction_group_mask": 2},
    {"kind": "area", "id": 40, "name_ko": "서부 몰락지대", "name_en": "Westfall", "parent_id": None, "exploration_level": 0,
     "faction_group_mask": 0},
    {"kind": "area", "id": 108, "name_ko": "황금 수확지", "name_en": "Sunrock", "parent_id": 40, "exploration_level": 9,
     "faction_group_mask": 0},
    {"kind": "area", "id": 109, "name_ko": "높은 곳", "name_en": "High Place", "parent_id": 40, "exploration_level": 25,
     "faction_group_mask": 0},
    {"kind": "area", "id": 13, "name_ko": "엘윈 하위", "name_en": "Elwynn Sub", "parent_id": 12, "exploration_level": 3,
     "faction_group_mask": 0},
]
ZONE_MAP = {12: {"ui": 1429, "how": "direct", "note": ""}, 40: {"ui": 1436, "how": "direct", "note": ""},
            50: {"ui": 1436, "how": "ancestor", "note": ""}}
DUNGEONS = [
    {"id": 5, "name_ko": "죽음의 폐광", "name_en": "Deadmines", "map_id": 36, "map_ko": "죽음의 폐광", "max_players": 10,
     "level_min": None, "level_max": None},
    {"id": 17, "name_ko": "붉은십자군 수도원", "name_en": "Scarlet Monastery", "map_id": 189, "map_ko": "붉은십자군 수도원",
     "max_players": 10, "level_min": None, "level_max": None},
    {"id": 23, "name_ko": "줄파락", "name_en": "Zul'Farak", "map_id": None, "map_ko": None, "max_players": None,
     "level_min": None, "level_max": None},
    {"id": 3273, "name_ko": "영주의 전당", "name_en": "Hall of Thanes", "map_id": 3065, "map_ko": None, "max_players": None,
     "level_min": 13, "level_max": 21},
    {"id": 3271, "name_ko": "달라란", "name_en": "City of Dalaran", "map_id": 2959, "map_ko": "달라란", "max_players": 0,
     "level_min": None, "level_max": None},
]


class TestParse(unittest.TestCase):
    def test_levels(self):
        lv, bad = OM.parse_levels(LEVELS)
        self.assertEqual(lv, {1429: (1, 10), 1436: (10, 20), 2548: (35, 45), 9997: (1, 10)})
        self.assertEqual(sorted(x.split(":")[0] for x in bad), ["9998", "9999"])

    def test_places_nil_first_row_with_map_key(self):
        groups, unplaced, bad = OM.parse_places(PLACES)
        by = {g["entries"][0]["name_en"]: g for g in groups}
        d = by["City of Dalaran"]                       # { nil, x, y, {...}, map = 1416 }: 위치 밀림이 없어야 한다
        self.assertEqual((d["ui_map"], d["continent"], d["x"], d["y"]), (1416, None, 0.085, 0.593))
        self.assertEqual(d["entries"][0], {"map_id": 2959, "name_en": "City of Dalaran", "raid": False,
                                          "level_min": 28, "level_max": 35})
        k = by["Krol'dok Stronghold"]
        self.assertEqual((k["ui_map"], k["x"], k["y"]), (2548, 0.375, 0.373))
        dm = by["Deadmines"]
        self.assertEqual((dm["continent"], dm["ui_map"], dm["x"], dm["y"]), (0, None, -11207.8, 1681.2))
        sm = by["Scarlet Monastery - Graveyard"]
        self.assertEqual([e["name_en"] for e in sm["entries"]],
                         ["Scarlet Monastery - Graveyard", "Scarlet Monastery - Library"])
        self.assertEqual([u["name_en"] for u in unplaced], ["Mystery Dungeon"])
        self.assertEqual(len(bad), 1)                      # 형식 아닌 행 하나만 건너뜀
        self.assertEqual(len(groups), 5)                   # 수송·보스는 읽지 않는다

    def test_no_code_execution(self):
        evil = "local _, ns = ...\nns.MapLevels = { [1] = { os.exit(), 2 } }"
        with self.assertRaises(OM.OpenMapError):
            OM.parse_levels(evil)
        with self.assertRaises(OM.OpenMapError):
            OM.parse_levels("local x = 1")

    def test_questie_entrances_regex(self):
        pts = OM.parse_questie_entrances(QDUNGEONS)
        self.assertIn((130, 44.8, 67.8), pts)
        self.assertIn((3, 65.2, 43.5), pts)
        self.assertIn((36, 63.6, 58.8), pts)               # `(isHorde and {..}) or {..}` 도 좌표 쌍만
        self.assertNotIn(10011, [p[0] for p in pts])       # 대체 areaID 목록은 좌표로 읽지 않는다
        self.assertEqual(len(pts), 7)


class TestCoords(unittest.TestCase):
    def test_regions_only_zone_type_and_bad_rows_skipped(self):
        reg = OM.zone_regions(ASSIGN, UIMAP)
        self.assertEqual(sorted(r["ui"] for r in reg), [1434, 1435, 1436])     # 대륙 947 과 깨진 행 제외

    def test_candidates_and_pick(self):
        reg = OM.zone_regions(ASSIGN, UIMAP)
        cands = OM.candidates_ui(reg, 1, -100.0, -500.0)
        self.assertEqual({c[0] for c in cands}, {1434, 1435})
        c34 = next(c for c in cands if c[0] == 1434)
        self.assertEqual((c34[1], c34[2]), (12.5, 55.0))   # x=(Ymax-wy)/(Ymax-Ymin)=500/4000, y=(Xmax-wx)/(Xmax-Xmin)=1100/2000
        # QuestieDB 참고점이 1435 에 가까우면 그쪽, 먼 쪽(>10)이면 고르지 못함
        c35 = next(c for c in cands if c[0] == 1435)
        near = [(1435, c35[1] + 2, c35[2] - 1)]
        got = OM.pick_ui(cands, near)
        self.assertEqual(got[0], 1435)
        self.assertEqual(got[3], round((2 ** 2 + 1 ** 2) ** 0.5, 1))
        self.assertIsNone(OM.pick_ui(cands, [(1435, c35[1] + 30, c35[2])]))     # 허용 거리 밖
        self.assertIsNone(OM.pick_ui(cands, []))                                # 근거 없이 여럿 중 고르지 않음
        one = OM.candidates_ui(reg, 0, -11207.8, 1681.2)
        self.assertEqual(len(one), 1)
        self.assertEqual(OM.pick_ui(one, [])[0], 1436)                          # 후보 하나면 근거 없이도 채택
        self.assertIsNone(OM.pick_ui(one, [(1436, 0.0, 0.0)]))                  # 같은 존 참고점이 너무 멀면 버림
        self.assertEqual(OM.candidates_ui(reg, 0, 99999.0, 0.0), [])            # 어느 존에도 안 들어감

    def test_known_formula_matches_wago_row(self):
        # 실제 UiMapAssignment 의 실버파인 숲 경계로 계산한 값이 QuestieDB 입구(44.8, 67.8)와 0.1 이내
        reg = [{"ui": 1421, "map_id": 0, "x0": -1133.33, "x1": 1666.67, "y0": -750.0, "y1": 3450.0}]
        c = OM.candidates_ui(reg, 0, -231.0, 1571.6)[0]
        self.assertAlmostEqual(c[1], 44.7, delta=0.2)
        self.assertAlmostEqual(c[2], 67.8, delta=0.2)


class TestMatch(unittest.TestCase):
    def test_norm(self):
        self.assertEqual(OM.norm_name("The Shaper's Terrace"), OM.norm_name("Shaper's Terrace"))
        self.assertEqual(OM.norm_name("Stormwind Stockade"), "stormwind stockade")

    def test_match_methods(self):
        e = lambda n, m: {"name_en": n, "map_id": m}  # noqa: E731
        self.assertEqual(OM.match_dungeon(e("Deadmines", 36), DUNGEONS)[1], "name_en")
        d, how = OM.match_dungeon(e("Scarlet Monastery - Library", 189), DUNGEONS)
        self.assertEqual((d["id"], how), (17, "map_id"))                    # 날개: 인스턴스 수준 일치만
        self.assertEqual(OM.match_dungeon(e("Zul'Farrak", 209), DUNGEONS), (None, None))   # 철자 다름, map_id 없음
        self.assertEqual(OM.match_dungeon(e("Nothing", 0), DUNGEONS), (None, None))
        dup = DUNGEONS + [dict(DUNGEONS[1], id=18)]                          # 같은 map_id 둘이면 쓰지 않는다
        self.assertEqual(OM.match_dungeon(e("Scarlet Monastery - Library", 189), dup), (None, None))


class TestBuildRows(unittest.TestCase):
    def setUp(self):
        lv, _ = OM.parse_levels(LEVELS)
        g, u, _ = OM.parse_places(PLACES)
        self.res = OM.build_rows(lv, g, u, AREAS, DUNGEONS, ZONE_MAP, OM.zone_regions(ASSIGN, UIMAP), "openmap@abc1234",
                                 [(40, 44.0, 62.0)])

    def test_zone_levels_names_and_report(self):
        z = {r["ui_map_id"]: r for r in self.res["zone_levels"]}
        self.assertEqual((z[1429]["name_ko"], z[1429]["area_id"], z[1429]["faction"]), ("엘윈 숲", 12, "Alliance"))
        self.assertIsNone(z[2548]["name_ko"])                                # 한국어 이름을 지어내지 않는다
        self.assertEqual(z[2548]["name_en"], "Riverglades")
        self.assertIsNone(z[9997]["name_en"])
        self.assertIsNone(z[1436]["faction"])                                # 마스크 0: 진영 근거 없음
        self.assertEqual(z[1436]["source"], "openmap@abc1234")
        rep = self.res["report"]
        self.assertEqual(rep["unmatched_zone_names"], [9997])
        self.assertEqual(rep["area_none"], [2548, 9997])
        self.assertEqual((rep["zones"], rep["zone_ko"]), (4, 2))

    def test_entrances(self):
        e = {r["name_en"]: r for r in self.res["dungeon_entrances"]}
        self.assertEqual(len(e), 7)
        dm = e["Deadmines"]
        self.assertEqual((dm["name_ko"], dm["dungeon_id"], dm["max_players"], dm["coord_method"], dm["ui_map_id"]),
                         ("죽음의 폐광", 5, 10, "derived_yards", 1436))
        self.assertEqual(dm["coord_dist"], round(((dm["x"] - 44.0) ** 2 + (dm["y"] - 62.0) ** 2) ** 0.5, 1))
        lib = e["Scarlet Monastery - Library"]
        self.assertIsNone(lib["name_ko"])                                    # 날개 한국어 이름은 비움
        self.assertEqual(lib["map_name_ko"], "붉은십자군 수도원")             # 인스턴스 이름만
        self.assertEqual(lib["entrance_group"], e["Scarlet Monastery - Graveyard"]["entrance_group"])
        self.assertIsNone(e["Zul'Farrak"]["name_ko"])                        # 이름 맞춤 실패: NULL
        self.assertIsNone(e["Zul'Farrak"]["ui_map_id"])                      # 후보가 없으니 좌표 없음(월드 좌표는 남김)
        self.assertEqual((e["Zul'Farrak"]["continent_id"], e["Zul'Farrak"]["world_x"]), (1, -6790.6))
        da = e["City of Dalaran"]
        self.assertEqual((da["coord_method"], da["x"], da["y"], da["ui_map_id"], da["ui_map_name_ko"]),
                         ("openmap_uimap", 8.5, 59.3, 1416, "알터랙 산맥"))   # map= 행은 0..1 → 0..100
        self.assertEqual(e["Krol'dok Stronghold"]["ui_map_name_en"], "Riverglades")
        self.assertIsNone(e["Krol'dok Stronghold"]["ui_map_name_ko"])
        my = e["Mystery Dungeon"]
        self.assertEqual((my["placed"], my["ui_map_id"], my["instance_map_id"]), (0, None, None))
        rep = self.res["report"]
        self.assertEqual(rep["entrances"], 7)
        self.assertEqual(rep["entrance_ko"], 2)
        self.assertEqual(set(rep["unmatched_dungeon_ko"]), {"Scarlet Monastery - Graveyard", "Scarlet Monastery - Library",
                                                            "Zul'Farrak", "Mystery Dungeon", "Krol'dok Stronghold"})
        self.assertEqual(rep["coord_methods"], {"openmap_uimap": 2, "derived_yards": 1})   # 야드 행은 통곡/폐광만 후보가 있음

    def test_compare_shows_both_values(self):
        c = self.res["report"]["level_compare"]
        self.assertEqual(c["zones_compared"], 2)                             # 서부 몰락지대, 엘윈 숲(하위 지역 값)
        mis = {m["name_en"]: m for m in c["zones_mismatch"]}
        self.assertEqual(mis["Westfall"]["openmap"], [10, 20])
        self.assertEqual(mis["Westfall"]["areas.exploration_level"], [9, 25])
        self.assertEqual(mis["Westfall"]["outside"], "2/2")                  # 9 와 25 모두 10~20 밖
        self.assertNotIn("Elwynn Forest", mis)                               # 3 은 1~10 안
        self.assertEqual(c["dungeons_compared"], 0)                          # 비교할 레벨이 DB 에 없는 던전은 세지 않음
        self.assertEqual(c["dungeons_mismatch"], [])

    def test_dungeon_level_mismatch_listed(self):
        lv, _ = OM.parse_levels(LEVELS)
        g, u, _ = OM.parse_places(PLACES.replace("Krol'dok Stronghold", "Hall of Thanes").replace("3039", "3065"))
        d2 = [dict(d) for d in DUNGEONS]
        res = OM.build_rows(lv, g, u, AREAS, d2, ZONE_MAP, [], "openmap@abc1234")
        c = res["report"]["level_compare"]
        self.assertEqual(c["dungeons_compared"], 1)
        self.assertEqual(c["dungeons_mismatch"], [{"name_en": "Hall of Thanes", "openmap": [40, 47], "dungeons": [13, 21]}])
        # 지도 경계가 없으면 야드 입구는 좌표 없이 월드 좌표만 저장한다
        dm = next(r for r in res["dungeon_entrances"] if r["name_en"] == "Deadmines")
        self.assertEqual((dm["ui_map_id"], dm["world_x"]), (None, -11207.8))


class TestApply(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="wowf_om_"))
        self.db = self.dir / "local.sqlite"
        con = sqlite3.connect(self.db)
        con.executescript("""
            CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
            CREATE TABLE areas(kind TEXT, id INTEGER, name_ko TEXT, name_en TEXT, parent_id INTEGER, continent_id INTEGER,
              exploration_level INTEGER, faction_group_mask INTEGER, flags INTEGER, PRIMARY KEY(kind, id));
            CREATE TABLE dungeons(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, description_ko TEXT, type_id INTEGER,
              faction TEXT, map_id INTEGER, map_ko TEXT, map_en TEXT, instance_type INTEGER, max_players INTEGER,
              level_min INTEGER, level_max INTEGER, encounters TEXT, map_area_id INTEGER);
        """)
        for a in AREAS:
            con.execute("INSERT INTO areas(kind,id,name_ko,name_en,parent_id,exploration_level,faction_group_mask) "
                        "VALUES(?,?,?,?,?,?,?)", (a["kind"], a["id"], a["name_ko"], a["name_en"], a["parent_id"],
                                                  a["exploration_level"], a["faction_group_mask"]))
        for d in DUNGEONS:
            con.execute("INSERT INTO dungeons(id,name_ko,name_en,map_id,map_ko,max_players,level_min,level_max) "
                        "VALUES(?,?,?,?,?,?,?,?)", (d["id"], d["name_ko"], d["name_en"], d["map_id"], d["map_ko"],
                                                    d["max_players"], d["level_min"], d["level_max"]))
        con.commit()
        con.close()

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_apply_replaces_tables_and_writes_meta(self):
        msgs = []
        reg = OM.zone_regions(ASSIGN, UIMAP)
        r = OM.apply(self.db, LEVELS, PLACES, ZONE_MAP, reg, "0123456789abcdef", msgs.append, [(40, 44.0, 62.0)])
        self.assertEqual((r["zone_levels"], r["dungeon_entrances"]), (4, 7))
        r2 = OM.apply(self.db, LEVELS, PLACES, ZONE_MAP, reg, "0123456789abcdef", msgs.append, [(40, 44.0, 62.0)])
        self.assertEqual((r2["zone_levels"], r2["dungeon_entrances"]), (4, 7))            # 다시 실행해도 같다(교체)
        con = sqlite3.connect(self.db)
        try:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM dungeon_entrances").fetchone()[0], 7)
            self.assertEqual(con.execute("SELECT source FROM zone_levels LIMIT 1").fetchone()[0], "openmap@0123456")
            m = dict(con.execute("SELECT key, value FROM meta"))
            self.assertEqual(m["openmap_sha"], "0123456789abcdef")
            rep = json.loads(m["openmap_report"])
            self.assertIn("level_compare", rep)
            self.assertEqual(OM.counts(con), {"zone_levels": 4, "dungeon_entrances": 7})
        finally:
            con.close()
        self.assertTrue(any("unmatched_dungeon_ko" in x for x in msgs))                   # 매칭 실패 목록을 로그에 남김

    def test_skips_without_base_tables_or_db(self):
        self.assertIn("skipped", OM.apply(self.dir / "none.sqlite", LEVELS, PLACES, {}, [], "abc"))
        con = sqlite3.connect(self.dir / "bare.sqlite")
        con.execute("CREATE TABLE meta(key TEXT, value TEXT)")
        con.commit()
        con.close()
        self.assertIn("skipped", OM.apply(self.dir / "bare.sqlite", LEVELS, PLACES, {}, [], "abc"))

    def test_bad_source_raises_and_keeps_old_tables(self):
        OM.apply(self.db, LEVELS, PLACES, ZONE_MAP, [], "abc1234")
        with self.assertRaises(OM.OpenMapError):
            OM.apply(self.db, "garbage", PLACES, ZONE_MAP, [], "abc1234")
        con = sqlite3.connect(self.db)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM zone_levels").fetchone()[0], 4)
        con.close()


BOSSES = """-- Where each boss is on its dungeon's map
local _, ns = ...

ns.MapDungeonBosses = {
	[36] = { -- Deadmines
		["Rhahk'Zor"] = { 1, 0.3653, 0.6123 }, -- retail's journal
		["Edwin VanCleef"] = { 2, 0.6076, 0.4489 },
		["Nobody Here"] = { 2, 0.5, 0.5 },     -- DungeonEncounter 에 없는 보스: 표에는 넣고 보고만 한다
		["Bad Floor"] = { 0, 0.5, 0.5 },       -- 층 0: 건너뜀
		["Out Of Range"] = { 1, 1.5, 0.5 },    -- 비율 범위 밖: 건너뜀
	},
	["Some Name"] = { ["X"] = { 1, 0.1, 0.1 } },   -- 숫자 mapID 가 아님: 건너뜀
	[429] = { -- Dire Maul
		["The Prince"] = { 6, 0.5, 0.25 },
	},
}
"""


class TestBossPlaces(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="wowf_om_boss_"))
        self.db = self.dir / "a.sqlite"
        con = sqlite3.connect(self.db)
        con.execute("CREATE TABLE dungeons(id INTEGER PRIMARY KEY, name_en TEXT, map_id INTEGER, encounters TEXT)")
        enc = json.dumps([{"name_en": "Rhahk'Zor"}, {"name_en": "Edwin VanCleef"}, {"name_en": "Other Boss"}])
        con.execute("INSERT INTO dungeons VALUES(5, 'Deadmines', 36, ?)", (enc,))
        con.execute("INSERT INTO dungeons VALUES(33, 'Dire Maul', 429, 'not json')")
        con.commit()
        con.close()

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_parse_bosses_keeps_valid_rows_and_reports_bad(self):
        rows, bad = OM.parse_bosses(BOSSES)
        self.assertEqual({(r["instance_map_id"], r["boss_key"]): (r["floor"], r["x"], r["y"]) for r in rows},
                         {(36, "rhahkzor"): (1, 0.3653, 0.6123), (36, "edwin vancleef"): (2, 0.6076, 0.4489),
                          (36, "nobody here"): (2, 0.5, 0.5), (429, "prince"): (6, 0.5, 0.25)})
        self.assertEqual(len(bad), 3)                                    # 층 0, 비율 범위 밖, 숫자 아닌 키
        with self.assertRaises(OM.OpenMapError):
            OM.parse_bosses("local _, ns = ...\nns.Other = {}")

    def test_apply_replaces_table_and_reports_unmatched(self):
        msgs = []
        rep = OM.apply_boss_places(self.db, BOSSES, "0123456789abcdef", msgs.append)
        self.assertEqual((rep["rows"], rep["maps"]), (4, 2))
        self.assertEqual(rep["not_in_encounters"], ["36/Nobody Here"])    # 인코딩 목록이 있는 던전만 비교한다(깨진 JSON 던전은 비교 제외)
        OM.apply_boss_places(self.db, BOSSES, "0123456789abcdef", msgs.append)    # 다시 실행해도 같다(교체)
        con = sqlite3.connect(self.db)
        try:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM dungeon_boss_places").fetchone()[0], 4)
            self.assertEqual(con.execute("SELECT source FROM dungeon_boss_places LIMIT 1").fetchone()[0], "openmap@0123456")
            self.assertEqual(con.execute("SELECT value FROM meta WHERE key='openmap_boss_places_sha'").fetchone()[0], "0123456789abcdef")
        finally:
            con.close()

    def test_skips_without_db_and_bad_source_keeps_old_table(self):
        self.assertIn("skipped", OM.apply_boss_places(self.dir / "none.sqlite", BOSSES, "abc"))
        OM.apply_boss_places(self.db, BOSSES, "abc1234")
        with self.assertRaises(OM.OpenMapError):
            OM.apply_boss_places(self.db, "garbage", "abc1234")
        con = sqlite3.connect(self.db)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM dungeon_boss_places").fetchone()[0], 4)
        con.close()


class TestApplyOpenmapCache(unittest.TestCase):
    """build.apply_openmap: 보스 위치 파일만 캐시에 없어도 지역 레벨대·던전 입구 표는 만들어진다(다른 작업 폴더의 옛 캐시 호환)."""

    def setUp(self):
        TestApply.setUp(self)                                    # 합성 areas/dungeons 가 든 self.db, self.dir
        self.raw = self.dir / "raw"
        qsha, osha = "q" * 40, "o" * 40
        files = {(B.QDB_REPO, qsha, "support/Forever/Zones/areaIdToUiMapId.lua"): "",
                 (B.QDB_REPO, qsha, "support/Forever/Zones/dungeons.lua"): "",
                 (OM.OM_REPO, osha, OM.OM_LEVELS): LEVELS, (OM.OM_REPO, osha, OM.OM_PLACES): PLACES}
        for (repo, sha, path), txt in files.items():
            f = B.raw_path(repo, sha, path, self.raw)
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(txt, encoding="utf-8")
        self.lock = {"sources": [{"repo": B.QDB_REPO, "sha": qsha, "files": []},
                                 {"repo": OM.OM_REPO, "sha": osha, "files": [{"path": p} for p in OM.OM_FILES]}], "wago": {"build": "x"}}
        self.bosses = B.raw_path(OM.OM_REPO, osha, OM.OM_BOSSES, self.raw)

    def tearDown(self):
        TestApply.tearDown(self)

    def test_missing_boss_file_skips_only_boss_places(self):
        res = B.apply_openmap(self.lock, self.raw, self.db, lambda *a: None)
        self.assertEqual(res["zone_levels"], 4)
        self.assertEqual(res["dungeon_entrances"], 7)
        self.assertIn("skipped", res["boss_places"])
        con = sqlite3.connect(self.db)
        try:
            self.assertEqual(OM.counts(con), {"zone_levels": 4, "dungeon_entrances": 7})
        finally:
            con.close()

    def test_boss_file_present_fills_boss_places(self):
        self.bosses.parent.mkdir(parents=True, exist_ok=True)
        self.bosses.write_text(BOSSES, encoding="utf-8")
        res = B.apply_openmap(self.lock, self.raw, self.db, lambda *a: None)
        self.assertEqual(res["boss_places"]["rows"], 4)
        con = sqlite3.connect(self.db)
        try:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM dungeon_boss_places").fetchone()[0], 4)
        finally:
            con.close()


class TestLockWiring(unittest.TestCase):
    def test_openmap_files_and_pin(self):
        self.assertEqual(OM.OM_FILES, ["LICENSE", "OpenMap/Data/Forever/Levels.lua", "OpenMap/Data/Forever/Places.lua",
                                       "OpenMap/Data/Forever/DungeonBosses.lua"])
        self.assertEqual(len(OM.OM_PIN), 40)
        lock = B.load_lock()
        om = B.openmap_source(lock)
        self.assertEqual(om["sha"], OM.OM_PIN)
        self.assertEqual([f["path"] for f in om["files"]], OM.OM_FILES)
        self.assertEqual(lock["sources"][0]["repo"], "Questie/QuestieDB")            # 기존 인덱스 규약 유지
        self.assertEqual(lock["sources"][1]["repo"], "Questie/Questie")

    def test_update_lock_keeps_openmap(self):
        d = Path(tempfile.mkdtemp(prefix="wowf_om_lock_"))
        try:
            p = d / "lock.json"
            B.write_json(p, B.load_lock())
            orig = B.resolve_source
            B.resolve_source = lambda repo, ref, files, role, log=print: {
                "repo": repo, "ref": ref, "sha": "f" * 40, "commit_date": "x", "role": role,
                "files": [{"path": f, "blob_sha": "0" * 40, "size": 1} for f in files]}
            try:
                lock = B.update_lock(p, log=lambda *a: None)
            finally:
                B.resolve_source = orig
            self.assertEqual([s["repo"] for s in lock["sources"]],
                             ["Questie/QuestieDB", "Questie/Questie", OM.OM_REPO, "wowsims/forever",
                              "fusionpit/WhatsTraining", "foreverfraddons/forever-db"])   # wowsims, What's Training, forever-db 도 유지
            self.assertEqual(B.openmap_source(lock)["sha"], OM.OM_PIN)           # --update 는 OpenMap 을 움직이지 않는다
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_apply_openmap_skips_when_not_locked(self):
        r = B.apply_openmap({"sources": []}, Path("."), Path("x.sqlite"))
        self.assertIn("skipped", r)


if __name__ == "__main__":
    unittest.main()
