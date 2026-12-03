"""F1(ItemSparse 속성)과 던전 지도·레벨 연결 단위 시험. 작은 합성 입력만 쓴다(실제 CSV·네트워크 없음)."""
from __future__ import annotations

import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import openmap as OM  # noqa: E402
import wago_transform as WT  # noqa: E402


def isp_row(**kw) -> dict:
    """ItemSparse 행(문자열 값, CSV 처럼). 지정하지 않은 열은 0."""
    r = {c: "0" for c in WT.REQ["ItemSparse"]}
    r.update({k: str(v) for k, v in kw.items()})
    return r


class TestItemAttrs(unittest.TestCase):
    def test_weapon_row(self):
        # docs/24 표본: 아이템 3041 은 Bonding 2, SellPrice 3769 (원본 CSV 값)
        d = WT.item_attrs(3041, isp_row(SellPrice=3769, BuyPrice=18846, Bonding=2, Stackable=1, InventoryType=26,
                                        ItemDelay=2800, DamageType=0, OverallQualityID=2, ItemLevel=31,
                                        RequiredLevel=26, AllowableClass=-1))
        self.assertEqual((d["sell_price"], d["bonding"], d["inventory_type"], d["weapon_delay_ms"]), (3769, 2, 26, 2800))
        self.assertEqual(d["damage_type"], 0)                 # 무기면 0(물리)도 값이다
        self.assertIsNone(d["allowable_class"])               # -1 = 모든 직업
        self.assertEqual((d["quality"], d["item_level"], d["required_level"]), (2, 31, 26))
        self.assertEqual(set(WT.ITEM_NEW_COLS) - set(d), set())

    def test_reputation_and_pvp_rank(self):
        d = WT.item_attrs(19030, isp_row(MinFactionID=730, MinReputation=7, RequiredPVPRank=0))
        self.assertEqual((d["min_faction_id"], d["min_reputation"], d["required_pvp_rank"]), (730, 7, None))
        d = WT.item_attrs(5, isp_row(MinFactionID=0, MinReputation=3, RequiredPVPRank=8))
        self.assertEqual((d["min_faction_id"], d["min_reputation"], d["required_pvp_rank"]), (None, None, 8))   # 진영 없으면 단계 무의미

    def test_non_weapon_keeps_zero_price(self):
        d = WT.item_attrs(5, isp_row(SellPrice=0, Stackable=20, DamageType=0, ItemSet=0, RequiredSkill=129,
                                     RequiredSkillRank=80, AllowableClass=32767))
        self.assertEqual(d["sell_price"], 0)                  # 0 = 팔 수 없음(NULL 과 다름)
        self.assertIsNone(d["weapon_delay_ms"])
        self.assertIsNone(d["damage_type"])                   # 무기가 아니면 피해 유형 없음
        self.assertIsNone(d["item_set_id"])
        self.assertEqual((d["required_skill"], d["required_skill_rank"], d["allowable_class"]), (129, 80, 32767))


def _maps(*rows):
    maps = {m: {"ID": str(m), "InstanceType": str(t)} for m, _, t in rows}
    m_en = {m: n for m, n, _ in rows}
    return maps, m_en


class TestDungeonLinks(unittest.TestCase):
    def setUp(self):
        self.maps, self.m_en = _maps((34, "Stormwind Stockade", 1), (229, "Blackrock Spire", 1),
                                     (249, "Onyxia's Lair", 2), (409, "Molten Core", 2), (30, "Alterac Valley", 3),
                                     (36, "Deadmines", 1), (0, "Eastern Kingdoms", 0), (3065, "The Hall of Thanes", 1))
        self.md = [{"ID": "8", "MapID": "34", "DifficultyID": "1", "ContentTuningID": "5250",
                    "Message_lang": "You must be at least level 15 to enter."},
                   {"ID": "24", "MapID": "229", "DifficultyID": "1", "ContentTuningID": "5239",
                    "Message_lang": "You must be at least level 48 to enter."},
                   {"ID": "40", "MapID": "409", "DifficultyID": "9", "ContentTuningID": "4509", "Message_lang": ""},
                   {"ID": "41", "MapID": "36", "DifficultyID": "1", "ContentTuningID": "4509", "Message_lang": ""}]
        self.ct = [{"ID": "5250", "MinLevelSquish": "23", "MaxLevelSquish": "23"},
                   {"ID": "5239", "MinLevelSquish": "53", "MaxLevelSquish": "53"},
                   {"ID": "4509", "MinLevelSquish": "60", "MaxLevelSquish": "60"},
                   {"ID": "5146", "MinLevelSquish": "0", "MaxLevelSquish": "0"}]

    def lfg(self, k, name, tid=0, ct=0, mid=0):
        return {"ID": str(k), "Name_lang": name, "TypeID": str(tid), "ContentTuningID": str(ct), "MapID": str(mid)}

    def test_methods(self):
        rows = [self.lfg(5, "Deadmines", ct=4509), self.lfg(11, "Stormwind Stockades", ct=5250),
                self.lfg(31, "Lower Blackrock Spire", ct=5239), self.lfg(45, "Onyxia", ct=4509),
                self.lfg(51, "Alterac Valley", tid=5, ct=5146), self.lfg(57, "Elwynn Forest", tid=4, ct=5146),
                self.lfg(3273, "Hall of Thanes"), self.lfg(99, "Nowhere Keep", ct=4509), self.lfg(7, "X", mid=36)]
        got = WT.dungeon_map_links(rows, self.maps, self.m_en, self.md, self.ct)
        self.assertEqual((got[5]["map_id"], got[5]["how"]), (36, "name_en"))          # 정확 이름이 먼저
        self.assertEqual((got[11]["map_id"], got[11]["how"]), (34, "content_tuning"))  # 복수형 이름 대신 조율 ID
        self.assertEqual((got[11]["tuning_level"], got[11]["entry_level"]), (23, 15))
        self.assertEqual((got[31]["map_id"], got[31]["how"], got[31]["entry_level"]), (229, "content_tuning", 48))
        self.assertEqual((got[45]["map_id"], got[45]["how"]), (249, "name_prefix"))     # 4509 는 지도 둘이라 안 씀
        self.assertEqual((got[51]["map_id"], got[51]["how"]), (30, "name_en"))          # 전장 지도
        self.assertIsNone(got[51]["tuning_level"])                                       # 조율 레벨 0 → NULL
        self.assertEqual((got[57]["map_id"], got[57]["how"]), (None, None))              # 지역 찾기 행은 잇지 않음
        self.assertEqual((got[3273]["map_id"], got[3273]["how"]), (3065, "name_norm"))   # 앞 The 무시
        self.assertEqual(got[99]["map_id"], None)                                        # 모호하면 비움
        self.assertEqual(got[99]["tuning_level"], 60)                                    # 조율 레벨은 LFG 의 값
        self.assertEqual((got[7]["map_id"], got[7]["how"]), (36, "lfg_map_id"))

    def test_kind_and_norm(self):
        self.assertEqual(WT.dungeon_kind(4, None), "zone")
        self.assertEqual(WT.dungeon_kind(5, 3), "battleground")
        self.assertEqual(WT.dungeon_kind(0, 2), "raid")
        self.assertEqual(WT.dungeon_kind(0, 1), "dungeon")
        self.assertEqual(WT._dnorm("The Stormwind Stockades"), WT._dnorm("Stormwind Stockade"))
        self.assertEqual(WT._dnorm("Onyxia's Lair"), "onyxia lair")
        self.assertNotEqual(WT._dnorm("Zul'Farak"), WT._dnorm("Zul'Farrak"))            # 철자 차이는 이름으로 잇지 않는다


def _empty_tables() -> dict:
    names = ("spells", "skill_lines", "abilities", "recipes", "talent_tabs", "talents", "traits_raw", "talent_trees",
             "talent_nodes", "talent_entries", "talent_edges", "enchants", "achievements", "factions",
             "faction_templates", "races", "classes", "dungeons", "areas")
    return {n: [] for n in names}


class TestWriteItems(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="wowf_items_"))
        self.db = self.dir / "local.sqlite"
        con = sqlite3.connect(self.db)
        con.executescript(
            "CREATE TABLE items(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, quality INTEGER, icon_file_id INTEGER,"
            " item_level INTEGER, required_level INTEGER, class_id INTEGER, subclass_id INTEGER, start_quest INTEGER,"
            " npc_drops TEXT, object_drops TEXT, item_drops TEXT, vendors TEXT, quest_rewards TEXT, teaches_spell INTEGER);"
            "CREATE TABLE sources(entity_kind TEXT NOT NULL, entity_id INTEGER NOT NULL, source TEXT, sha TEXT,"
            " license TEXT, PRIMARY KEY(entity_kind, entity_id));"
            "INSERT INTO items(id, name_en) VALUES(3041, 'Blunderbuss'), (951, 'Tome (TEST)'), (500, 'Only Item');"
            "INSERT INTO sources VALUES('item', 951, 'QuestieDB@x', 'x', 'GPL');")
        con.commit()
        con.close()

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_attrs_fill_existing_rows_only(self):
        t = _empty_tables()
        t["items_wago"] = [{"id": 3041, "name_ko": None, "name_en": "Blunderbuss", "quality": 2, "icon_file_id": None,
                            "item_level": 31, "required_level": 26, "description_ko": None, "effect_ko": None}]
        t["items_icon_only"] = [{"id": 500, "icon_file_id": 1, "inventory_type": 13}]
        t["items_attrs"] = [WT.item_attrs(3041, isp_row(SellPrice=3769, Bonding=2, OverallQualityID=2, ItemLevel=31)),
                            WT.item_attrs(951, isp_row(SellPrice=1, OverallQualityID=1, ItemLevel=5)),   # 걸러낸 행
                            WT.item_attrs(7777, isp_row(SellPrice=9, OverallQualityID=4))]               # DB 에 없는 행
        st = WT.write(self.db, {"tables": t, "report": {}}, {"files": []})
        con = sqlite3.connect(self.db)
        try:
            row = dict(zip(("sell_price", "bonding", "quality"),
                           con.execute("SELECT sell_price, bonding, quality FROM items WHERE id=3041").fetchone()))
            self.assertEqual(row, {"sell_price": 3769, "bonding": 2, "quality": 2})
            self.assertEqual(con.execute("SELECT quality, sell_price FROM items WHERE id=951").fetchone(), (1, 1))
            self.assertIn("wago:ItemSparse@", con.execute("SELECT source FROM sources WHERE entity_id=951").fetchone()[0])
            self.assertIsNone(con.execute("SELECT 1 FROM items WHERE id=7777").fetchone())    # 새 행을 만들지 않음
            self.assertEqual(con.execute("SELECT inventory_type FROM items WHERE id=500").fetchone()[0], 13)
        finally:
            con.close()
        self.assertEqual(st["items_attrs_updated"], 2)
        self.assertEqual((st["quality_null_before_attrs"], st["quality_null_after_attrs"]), (2, 1))


class TestRepeatable(unittest.TestCase):
    def test_special_flags(self):
        import build as B
        fq = {"name": 1, "specialFlags": 3}
        self.assertEqual(B.repeatable(["q", None, 1], fq), 1)
        self.assertEqual(B.repeatable(["q", None, 3], fq), 1)          # 다른 비트와 함께
        self.assertIsNone(B.repeatable(["q", None, 2], fq))
        self.assertIsNone(B.repeatable(["q", None, None], fq))
        self.assertIsNone(B.repeatable(["q"], {"name": 1}))             # 필드 순서에 없음

    def test_delta_layer_reads_special_flags(self):
        import delta as DL
        self.assertIn("specialFlags", DL.USED["quest"])                # 포에버 fixes 의 REPEATABLE 정정을 반영


class TestLinkDungeonLevels(unittest.TestCase):
    def setUp(self):
        self.con = sqlite3.connect(":memory:")
        self.con.executescript(WT.WAGO_SCHEMA + OM.SCHEMA)
        ins = "INSERT INTO dungeons(id, name_en, map_id, instance_kind, level_min) VALUES(?,?,?,?,?)"
        self.con.executemany(ins, [(31, "Lower Blackrock Spire", 229, "dungeon", 1), (43, "Upper Blackrock Spire", 229, "dungeon", None),
                                   (11, "Stormwind Stockades", 34, "dungeon", None), (51, "Alterac Valley", 30, "battleground", None),
                                   (125, "Ashenvale Forest", None, "zone", None), (87, "Hinterlands", None, "zone", None)])
        de = "INSERT INTO dungeon_entrances(id, name_en, instance_map_id, dungeon_id, level_min, level_max, placed, source) VALUES(?,?,?,?,?,?,1,'openmap@x')"
        self.con.executemany(de, [(1, "Lower Blackrock Spire", 229, 31, 55, 60), (2, "Upper Blackrock Spire", 229, 43, 59, 60),
                                  (3, "Stormwind Stockade", 34, None, 24, 32)])
        zl = "INSERT INTO zone_levels(ui_map_id, name_en, level_min, level_max, source) VALUES(?,?,?,?,?)"
        self.con.executemany(zl, [(1440, "Ashenvale", 18, 30, "openmap@x"), (1425, "The Hinterlands", 40, 50, "openmap@x"),
                                  (1, "Hinterlands", 1, 2, "leatrix@1")])

    def tearDown(self):
        self.con.close()

    def test_link(self):
        rep = OM.link_dungeon_levels(self.con, "openmap@x")
        got = {r[0]: r[1:] for r in self.con.execute("SELECT id, level_min, level_max, level_source FROM dungeons")}
        self.assertEqual(got[31], (55, 60, "openmap@x:entrance"))         # 날개별 입구만(상층 59-60 과 섞지 않음)
        self.assertEqual(got[43], (59, 60, "openmap@x:entrance"))
        self.assertEqual(got[11], (24, 32, "openmap@x:entrance_map"))     # 다른 행에 묶이지 않은 같은 지도 입구
        self.assertEqual(got[125], (18, 30, "openmap@x:zone"))            # 단어 접두 일치
        self.assertEqual(got[87], (40, 50, "openmap@x:zone"))             # 앞 The 무시, leatrix 행은 안 씀
        self.assertEqual(got[51], (None, None, None))                     # 전장: 원천 없음
        self.assertEqual((rep["filled"], rep["none"]), (5, ["Alterac Valley"]))

    def test_old_schema_skips(self):
        con = sqlite3.connect(":memory:")
        con.execute("CREATE TABLE dungeons(id INTEGER, name_en TEXT)")
        self.assertIn("skipped", OM.link_dungeon_levels(con, "openmap@x"))
        con.close()


if __name__ == "__main__":
    unittest.main()
