"""local_item(F1 속성, wowsims 능력치)과 local_dungeon(빌드가 이은 레벨, 클라이언트 레벨) 새 필드 시험. 합성 DB, 네트워크 없음."""
from __future__ import annotations

import json
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
DB_TOOLS = HERE.parent / "wowf_db"
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(DB_TOOLS))

import wask.local_mcp as LM  # noqa: E402
import openmap as OM  # noqa: E402
import overrides as OV  # noqa: E402
import wago_transform as WT  # noqa: E402

ITEMS = ("CREATE TABLE items(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, quality INTEGER, item_level INTEGER,"
         " npc_drops TEXT, object_drops TEXT, item_drops TEXT, vendors TEXT, quest_rewards TEXT, start_quest INTEGER")


def make_db(path: Path, new_schema: bool = True) -> None:
    con = sqlite3.connect(path)
    extra = "".join(f", {c} INTEGER" for c in WT.ITEM_NEW_COLS) + (
        ", stats TEXT, weapon_min_damage REAL, weapon_max_damage REAL, weapon_dps REAL, weapon_speed REAL,"
        " random_suffix INTEGER, item_set_name TEXT, stats_source TEXT") if new_schema else ""
    con.executescript(ITEMS + extra + ");" + WT.WAGO_SCHEMA + OM.SCHEMA +
                      "CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);"
                      "INSERT INTO meta VALUES('source_sha', 'abcdef0123'), ('openmap_sha', '0c8c81273e45');")
    if new_schema:
        con.execute("INSERT INTO items(id, name_en, quality, sell_price, bonding, inventory_type, stackable, weapon_delay_ms,"
                    " damage_type, stats, weapon_min_damage, weapon_max_damage, weapon_speed, stats_source)"
                    " VALUES(3041, 'Blunderbuss', 2, 3769, 2, 26, 1, 2800, 0, '{\"Agility\": 4}', 24, 46, 2.8, 'wowsims@6d9f826:db')")
        con.execute("INSERT INTO items(id, name_en, quality, sell_price, bonding, inventory_type)"
                    " VALUES(6948, 'Hearthstone', 1, 0, 1, 0)")
    con.execute("INSERT INTO items(id, name_en) VALUES(9, 'No Quality')")
    if new_schema:                                   # ItemSparse 에 없고 Item.InventoryType 만 있는 무기(판매가 NULL)
        con.execute("INSERT INTO items(id, name_en, quality, inventory_type) VALUES(647, 'Destiny', 4, 17)")
        con.execute("INSERT INTO items(id, name_en, quality, sell_price, bonding, min_faction_id, min_reputation,"
                    " required_pvp_rank) VALUES(19030, 'Stormpike Battle Charger', 4, 0, 1, 730, 7, NULL)")
        con.execute("INSERT INTO factions(id, name_ko, name_en) VALUES(730, '스톰파이크 경비대', 'Stormpike Guard')")
        con.execute(OV.SCHEMA)
        con.executemany("INSERT INTO value_overrides VALUES(?,?,?,?,?,?,?,?,?,?)", [
            ("items", 3041, "required_level", "25", "QuestieDB(base+delta 계층)", "26", "wago:ItemSparse@71139",
             "item_required_level_client_wins", "b", None),
            ("items", 3041, "itemLevel", "30", "QuestieDB 앞 계층", "31", "QuestieDB delta 계층", "questie_delta_layers", "b", None),
            ("items", 3041, "itemLevel", "31", "QuestieDB 앞 계층", "32", "QuestieDB fixes 계층", "questie_delta_layers", "b", None),
            ("items", 6948, "item_level", "60", "QuestieDB(base+delta 계층)", "1", "wago:ItemSparse@71139",
             "item_level_client_wins", "b", OV.SUSPECT)])
    d = ("INSERT INTO dungeons(id, name_ko, name_en, map_id, instance_kind, level_min, level_max, level_source, encounters,"
         " content_tuning_level, entry_level, faction) VALUES(?,?,?,?,?,?,?,?, '[]', ?, ?, 'both')")
    con.executemany(d, [(31, "검은바위 첨탑 하층", "Lower Blackrock Spire", 229, "dungeon", 55, 60, "openmap@0c8c812:entrance", 53, 48),
                        (43, "검은바위 첨탑 상층", "Upper Blackrock Spire", 229, "dungeon", 59, 60, "openmap@0c8c812:entrance", 53, 48),
                        (67, "저습지", "Wetlands", None, "zone", 20, 30, "openmap@0c8c812:zone", None, None),
                        (51, "알터랙 계곡", "Alterac Valley", 30, "battleground", None, None, None, None, None)])
    e = ("INSERT INTO dungeon_entrances(id, name_en, name_ko, instance_map_id, dungeon_id, raid, level_min, level_max,"
         " placed, source) VALUES(?,?,?,?,?,0,?,?,1,'openmap@0c8c812')")
    con.executemany(e, [(1, "Lower Blackrock Spire", "검은바위 첨탑 하층", 229, 31, 55, 60),
                        (2, "Upper Blackrock Spire", "검은바위 첨탑 상층", 229, 43, 59, 60),
                        (3, "Excavation Site: Wetlands", "발굴 현장: 저습지", 2998, None, 26, 33)])
    con.commit()
    con.close()


class TestLocalItems(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp(prefix="wowf_li_"))
        cls.db, cls.old = cls.dir / "new.sqlite", cls.dir / "old.sqlite"
        make_db(cls.db)
        make_db(cls.old, new_schema=False)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def item(self, iid, db=None):
        return json.loads(LM.LocalServer(db or self.db).local_item({"id": iid}))

    def dungeon(self, **args):
        return json.loads(LM.LocalServer(self.db).local_dungeon(args))

    def test_item_attrs_and_stats(self):
        it = self.item(3041)
        self.assertEqual((it["quality"], it["sell_price"], it["bonding"], it["inventory_type"]), (2, 3769, 2, 26))
        self.assertEqual((it["bonding_ko"], it["slot_ko"], it["sell_price_text"]), ("착용 시 귀속", "원거리(총·석궁·마법봉)", "37실버 69코퍼"))
        self.assertEqual(it["stats"], {"Agility": 4})                 # JSON 문자열이 아니라 객체
        self.assertEqual(it["damage_school_ko"], "물리")
        self.assertIn("wowsims/forever", it["stats_note"])
        self.assertNotIn("stats_source", it)
        self.assertNotIn("note", it)                                  # 품질이 있으면 '없다' 안내를 달지 않는다

    def test_zero_price_and_missing_quality(self):
        it = self.item(6948)
        self.assertEqual((it["sell_price"], it["sell_price_text"], it["bonding_ko"]), (0, "팔 수 없음", "획득 시 귀속"))
        self.assertNotIn("slot_ko", it)                               # 0 = 착용 불가: 부위 이름 없음
        self.assertNotIn("damage_school_ko", it)
        self.assertIn("품질은 로컬 DB", self.item(9)["note"])
        it = self.item(647)
        self.assertEqual(it["slot_ko"], "양손")                       # 판매가가 없어도 부위 이름은 준다
        self.assertNotIn("sell_price_text", it)

    def test_repeatable_quest(self):
        con = sqlite3.connect(self.db)
        try:
            con.executescript("CREATE TABLE IF NOT EXISTS quests(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, level INTEGER,"
                              " min_level INTEGER, max_level INTEGER, race_mask INTEGER, class_mask INTEGER, zone_id INTEGER,"
                              " ui_map_id INTEGER, starters TEXT, enders TEXT, objectives_ko TEXT, objectives_en TEXT,"
                              " pre_quest_group TEXT, pre_quest_single TEXT, next_quest INTEGER, reward_items TEXT,"
                              " repeatable INTEGER);"
                              "CREATE TABLE IF NOT EXISTS locations(kind TEXT, id INTEGER, role TEXT, area_id INTEGER, ui_map_id INTEGER,"
                              " x REAL, y REAL, zone_name_ko TEXT, status TEXT, origin TEXT);"
                              "INSERT OR REPLACE INTO quests(id, name_en, level, repeatable) VALUES(8001, 'Again', 10, 1), (8002, 'Once', 10, NULL);")
            con.commit()
        finally:
            con.close()
        s = LM.LocalServer(self.db)
        q = json.loads(s.local_quest({"id": 8001}))
        self.assertTrue(q["repeatable"])
        self.assertIn("일일·주간", q["repeatable_note"])
        self.assertNotIn("repeatable", json.loads(s.local_quest({"id": 8002})))

    def test_required_reputation(self):
        it = self.item(19030)
        self.assertEqual(it["required_reputation"], {"faction_id": 730, "faction_ko": "스톰파이크 경비대",
                                                     "faction_en": "Stormpike Guard",
                                                     "standing_ko": "확고한 동맹"})
        it = self.item(19030)
        self.assertEqual(it["min_reputation"], 7)                        # TOOLS 설명이 약속한 필드는 유지하고, 이름과 note 를 함께 준다
        self.assertIn("standing_ko", it["min_reputation_note"])
        g = json.loads(LM.LocalServer(self.db).local_get({"kind": "item", "id": 19030}))["data"]
        self.assertEqual(g["required_reputation"]["standing_ko"], "확고한 동맹")   # local_get 도 숫자만 내지 않는다
        self.assertEqual((g["min_reputation"], g["required_reputation"]["faction_id"]), (7, 730))
        self.assertIn("min_reputation_note", g)
        self.assertNotIn("required_reputation", json.loads(LM.LocalServer(self.db).local_get({"kind": "item", "id": 3041}))["data"])
        self.assertNotIn("required_reputation", self.item(3041))
        self.assertIn("required_pvp_rank", LM.TOOLS[[t["name"] for t in LM.TOOLS].index("local_item")]["description"])

    def test_overridden(self):
        ov = self.item(3041)["overridden"]
        self.assertEqual(ov["required_level"], {"source_value": "25", "source": "QuestieDB(base+delta 계층)",
                                                "winner": "wago:ItemSparse@71139"})
        self.assertEqual(ov["itemLevel"]["source_value"], "30")       # 여러 번 바뀐 필드는 맨 처음 원본
        self.assertEqual(self.item(6948)["overridden"]["item_level"]["note"], OV.SUSPECT)
        self.assertNotIn("overridden", self.item(647))
        self.assertNotIn("overridden", self.item(9, self.old))       # 감사 표 없는 예전 DB

    def test_old_schema_still_works(self):
        it = self.item(9, self.old)
        self.assertEqual(it["name_en"], "No Quality")
        self.assertNotIn("bonding_ko", it)

    def test_money(self):
        self.assertEqual(LM._money_ko(1234567), "123골드 45실버 67코퍼")
        self.assertEqual(LM._money_ko(10000), "1골드")
        self.assertIsNone(LM._money_ko(0))

    def test_wing_rows_do_not_merge(self):
        d = self.dungeon(id=31)
        self.assertEqual(d["level_range"]["min"], 55)                 # 같은 지도(229)의 상층 59~60 을 섞지 않음
        self.assertEqual([e["name_en"] for e in d["entrances"]], ["Lower Blackrock Spire"])
        self.assertEqual((d["instance_kind"], d["content_tuning_level"], d["entry_level"]), ("dungeon", 53, 48))
        self.assertIn("content_tuning_level", d["client_levels_note"])
        for k in ("level_min", "level_max", "level_source", "map_match"):
            self.assertNotIn(k, d)

    def test_zone_row_uses_built_level(self):
        d = self.dungeon(name="Wetlands")                             # 이름이 걸린 '발굴 현장: 저습지' 입구로 대신하지 않음
        self.assertEqual(d["instance_kind"], "zone")
        self.assertEqual((d["level_range"]["min"], d["level_range"]["max"]), (20, 30))
        self.assertEqual(d["level_range"]["source"], "openmap@0c8c812")
        self.assertNotIn("entrances", d)

    def test_battleground_note(self):
        d = self.dungeon(id=51)
        self.assertNotIn("level_range", d)
        self.assertIn("전장", d["level_note"])

    def test_tool_descriptions_name_new_fields(self):
        desc = {t["name"]: t["description"] for t in LM.TOOLS}
        for f in ("sell_price", "bonding", "inventory_type", "stackable", "stats", "weapon_min_damage"):
            self.assertIn(f, desc["local_item"])
        for f in ("instance_kind", "content_tuning_level", "entry_level"):
            self.assertIn(f, desc["local_dungeon"])


if __name__ == "__main__":
    unittest.main()
