"""local_catalog(탈것, 직업 퀘스트, 교관) 시험. 합성 DB, 네트워크 없음."""
from __future__ import annotations

import json
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import wask.local_mcp as LM  # noqa: E402

SCHEMA = """
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT); INSERT INTO meta VALUES('source_sha','abcdef0');
CREATE TABLE items(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, quality INTEGER, required_level INTEGER, class_id INTEGER,
  subclass_id INTEGER, vendors TEXT, buy_price INTEGER, min_faction_id INTEGER, min_reputation INTEGER, required_pvp_rank INTEGER);
CREATE TABLE npcs(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, subname_ko TEXT, subname_en TEXT, friendly_to TEXT);
CREATE TABLE quests(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, level INTEGER, min_level INTEGER, race_mask INTEGER,
  class_mask INTEGER, zone_id INTEGER, repeatable INTEGER);
CREATE TABLE areas(kind TEXT, id INTEGER, name_ko TEXT, name_en TEXT);
CREATE TABLE factions(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT);
CREATE TABLE skill_lines(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT);
CREATE TABLE locations(kind TEXT, id INTEGER, role TEXT, area_id INTEGER, ui_map_id INTEGER, x REAL, y REAL, zone_name_ko TEXT,
  status TEXT, origin TEXT);
INSERT INTO items VALUES(1, '흑마 마구', 'Black Stallion Bridle', 1, 40, 15, 5, '[10]', 200000, NULL, NULL, NULL),
  (2, '늑대 뿔피리', 'Horn of the Wolf', 1, 40, 15, 5, '[20]', 200000, NULL, NULL, NULL),
  (3, '서리군마 고삐', 'Reins of the Frostsaber', 4, 60, 15, 5, NULL, 1000000, 589, 7, NULL),
  (4, '전투군마', 'War Steed', 4, 60, 15, 5, NULL, NULL, NULL, NULL, 11),
  (5, '검', 'Sword', 2, 10, 2, 7, NULL, NULL, NULL, NULL, NULL);
INSERT INTO npcs VALUES(10, '말 상인', 'Horse Vendor', NULL, 'Horse Breeder', 'A'), (20, '늑대 상인', 'Wolf Vendor', NULL, NULL, 'H'),
  (30, '요리사', 'Cook A', '요리 전문가', 'Cooking Trainer', 'A'), (31, '요리사2', 'Cook H', NULL, 'Cooking Trainer', 'H'),
  (32, NULL, '[UNUSED] Old Cook', NULL, 'Cooking Trainer', 'AH'), (33, '공급자', 'Supplier', NULL, 'Cooking Supplier', 'A'),
  (40, '전사 교관', 'War Trainer', NULL, 'Warrior Trainer', 'A');
INSERT INTO locations(kind, id, role, ui_map_id, x, y, status) VALUES('npc', 30, 'spawn', 1429, 44.3, 66.0, 'ok');
INSERT INTO quests VALUES(100, '전사의 길', 'Way', 10, 10, 0, 1, 12, NULL), (101, '마법사의 길', 'Mage', 10, 10, 0, 128, 12, 1),
  (102, '호드 전사', 'HWar', 12, 10, 178, 1, 14, NULL), (103, '전사 반복', 'Rep', 15, 12, 0, 1, 12, 1), (104, '고레벨', 'High', 50, 48, 0, 1, 12, NULL);
INSERT INTO areas VALUES('area', 12, '엘윈 숲', 'Elwynn Forest'), ('area', 14, '듀로타', 'Durotar');
INSERT INTO factions VALUES(589, '여명의 설원 서리호랑이 조련사', 'Wintersaber Trainers');
INSERT INTO skill_lines VALUES(185, '요리', 'Cooking');
"""


class TestCatalog(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp(prefix="wowf_cat_"))
        cls.db = cls.dir / "local.sqlite"
        con = sqlite3.connect(cls.db)
        con.executescript(SCHEMA)
        con.commit()
        con.close()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def call(self, args, **kw):
        r = LM.LocalServer(self.db, **kw).handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                                  "params": {"name": "local_catalog", "arguments": args}})["result"]
        return r["isError"], (r["content"][0]["text"] if r["isError"] else json.loads(r["content"][0]["text"]))

    def test_mounts(self):
        err, d = self.call({"kind": "mount"}, faction="Alliance")
        self.assertFalse(err)
        ids = [m["id"] for m in d["mounts"]]
        self.assertEqual(ids, [1, 3, 4])                              # 늑대(판매 NPC 가 호드뿐)는 빠짐, 검은 탈것 아님
        self.assertEqual(d["faction_filtered_items"], 1)
        by = {m["id"]: m for m in d["mounts"]}
        self.assertEqual(by[1]["price_text"], "20골드")
        self.assertEqual(by[1]["sold_by"][0]["id"], 10)
        self.assertEqual(by[3]["required_reputation"], {"faction": "여명의 설원 서리호랑이 조련사", "standing_ko": "확고한 동맹"})
        self.assertEqual(by[4]["required_pvp_rank"], 11)
        err, d = self.call({"kind": "mount", "level_max": 40})
        self.assertEqual([m["id"] for m in d["mounts"]], [1, 2])

    def test_class_quests(self):
        err, d = self.call({"kind": "class_quests", "class": "WARRIOR", "level_max": 20}, faction="Alliance")
        self.assertFalse(err)
        self.assertEqual([q["id"] for q in d["quests"]], [100, 103])  # 마법사(101), 호드 전용(102), 레벨 밖(104) 제외
        self.assertTrue(d["quests"][1]["repeatable"])
        self.assertEqual(d["quests"][0]["zone"], "엘윈 숲")
        err, msg = self.call({"kind": "class_quests"})
        self.assertTrue(err)

    def test_trainers(self):
        err, d = self.call({"kind": "trainer", "profession": "요리"}, faction="Alliance")
        self.assertFalse(err)
        self.assertEqual([t["id"] for t in d["trainers"]], [30])     # 호드(31), [UNUSED](32), 공급자(33) 제외
        self.assertEqual((d["trainer_of"], d["trainers"][0]["title"]), ("Cooking", "요리 전문가"))
        self.assertEqual(d["trainers"][0]["loc"][0]["ui_map_id"], 1429)
        err, d = self.call({"kind": "trainer"}, klass="WARRIOR", faction="Alliance")
        self.assertEqual([t["id"] for t in d["trainers"]], [40])
        err, d = self.call({"kind": "trainer", "profession": "없는기술"})
        self.assertEqual(d["count"], 0)
        self.assertIn("note", d)

    def test_description_short(self):
        t = next(x for x in LM.TOOLS if x["name"] == "local_catalog")
        self.assertLess(len(t["description"]), 220)
        self.assertEqual(t["inputSchema"]["required"], ["kind"])


if __name__ == "__main__":
    unittest.main()
