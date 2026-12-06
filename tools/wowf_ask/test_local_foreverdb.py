"""local_item(drop_rates, vendor_prices, sold_by_extra)과 local_npc(gold_per_kill)의 forever-db 필드 시험. 합성 DB."""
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
sys.path.insert(0, str(HERE.parent / "wowf_db"))

import foreverdb as FDB  # noqa: E402
import wask.local_mcp as LM  # noqa: E402

BASE = """
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
INSERT INTO meta VALUES('source_sha','abcdef0'),('foreverdb_version','2026.12.03.70');
CREATE TABLE items(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, quality INTEGER, npc_drops TEXT, object_drops TEXT,
  item_drops TEXT, vendors TEXT, quest_rewards TEXT, start_quest INTEGER, origin TEXT);
CREATE TABLE npcs(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, level_min INTEGER, level_max INTEGER, friendly_to TEXT,
  quest_starts TEXT, quest_ends TEXT, origin TEXT);
CREATE TABLE objects(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT);
CREATE TABLE quests(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, race_mask INTEGER);
CREATE TABLE locations(kind TEXT, id INTEGER, role TEXT, area_id INTEGER, ui_map_id INTEGER, x REAL, y REAL, zone_name_ko TEXT,
  status TEXT, origin TEXT);
INSERT INTO items(id, name_ko, name_en, quality, origin) VALUES(4338, '마법 옷감', 'Mageweave Cloth', 1, 'base');
INSERT INTO npcs(id, name_ko, name_en, origin) VALUES(10, '몹', 'Mob', 'base'), (20, '상인', 'Vendor', 'base'),
  (21, '다른 상인', 'Vendor 2', 'base');
INSERT INTO objects VALUES(5, '상자', 'Chest');
"""


def make_db(path: Path, fdb: bool = True) -> None:
    con = sqlite3.connect(path)
    con.executescript(BASE)
    if fdb:
        con.executescript(FDB.SCHEMA)
        con.execute("INSERT INTO fdb_drop_rates VALUES(4338, 'npc', '[[10,2500],[99,10]]', 2, 2)")
        con.execute("INSERT INTO fdb_drop_rates VALUES(4338, 'object', '[[5,9000]]', 1, 1)")
        con.execute("INSERT INTO fdb_vendor_items VALUES(4338, 20, 1000, 1, NULL, 1), (4338, 21, NULL, NULL, NULL, NULL)")
        con.execute("INSERT INTO fdb_npc_gold VALUES(10, 12345, 100, 30000, 25)")
    con.commit()
    con.close()


class TestForeverDbFields(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp(prefix="wowf_lfdb_"))
        cls.db, cls.old = cls.dir / "new.sqlite", cls.dir / "old.sqlite"
        make_db(cls.db)
        make_db(cls.old, fdb=False)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def test_item(self):
        it = json.loads(LM.LocalServer(self.db).local_item({"id": 4338}))
        self.assertEqual([(r["kind"], r["id"], r["chance_pct"], r["via"]) for r in it["drop_rates"]],
                         [("object", 5, 90.0, "object"), ("npc", 10, 25.0, "npc"), ("npc", 99, 0.1, "npc")])
        self.assertTrue(it["drop_rates"][2].get("missing"))           # 우리 DB 에 없는 NPC 는 missing 표시
        self.assertEqual([(v["id"], v["price_text"]) for v in it["vendor_prices"]], [(20, "10실버")])
        self.assertEqual([v["id"] for v in it["sold_by_extra"]], [21])
        self.assertIn("forever-db 2026.12.03.70", it["drop_rates_note"])

    def test_npc_gold(self):
        n = json.loads(LM.LocalServer(self.db).local_npc({"id": 10}))
        self.assertEqual((n["gold_per_kill"]["avg_text"], n["gold_per_kill"]["kills"]), ("1골드 23실버 45코퍼", 25))

    def test_old_db(self):
        it = json.loads(LM.LocalServer(self.old).local_item({"id": 4338}))
        for k in ("drop_rates", "vendor_prices", "sold_by_extra"):
            self.assertNotIn(k, it)
        self.assertNotIn("gold_per_kill", json.loads(LM.LocalServer(self.old).local_npc({"id": 10})))

    def test_descriptions(self):
        d = {t["name"]: t["description"] for t in LM.TOOLS}
        for f in ("drop_rates", "vendor_prices", "sold_by_extra"):
            self.assertIn(f, d["local_item"])
        self.assertIn("gold_per_kill", d["local_npc"])


if __name__ == "__main__":
    unittest.main()
