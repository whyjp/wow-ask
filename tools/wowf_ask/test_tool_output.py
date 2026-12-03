"""도구 응답 확장(m1 진단 B 유형) 결정적 시험. 합성 소형 DB, 네트워크 없음, LLM 없음."""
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

import local_mcp as LM  # noqa: E402

SCHEMA = """
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT); INSERT INTO meta VALUES('source_sha','abcdef0');
CREATE TABLE npcs(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, subname_ko TEXT, subname_en TEXT, level_min INTEGER,
  level_max INTEGER, rank INTEGER, zone_id INTEGER, ui_map_id INTEGER, friendly_to TEXT, npc_flags INTEGER, quest_starts TEXT,
  quest_ends TEXT, origin TEXT, layers TEXT, ko_source TEXT);
CREATE TABLE objects(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT);
CREATE TABLE items(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, quality INTEGER, item_level INTEGER, required_level INTEGER,
  class_id INTEGER, subclass_id INTEGER, npc_drops TEXT, object_drops TEXT, vendors TEXT, quest_rewards TEXT, buy_price INTEGER,
  inventory_type INTEGER, min_faction_id INTEGER, min_reputation INTEGER, allowable_class INTEGER, stats TEXT, weapon_dps REAL);
CREATE TABLE locations(kind TEXT, id INTEGER, role TEXT, area_id INTEGER, ui_map_id INTEGER, x REAL, y REAL, zone_name_ko TEXT,
  status TEXT, origin TEXT);
CREATE TABLE areas(kind TEXT, id INTEGER, name_ko TEXT, name_en TEXT, parent_id INTEGER);
CREATE TABLE fdb_vendor_items(item_id INTEGER, npc_id INTEGER, price INTEGER, stack INTEGER, requirements TEXT, in_local INTEGER);
CREATE TABLE factions(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, side TEXT);
INSERT INTO objects VALUES(2040, '미스릴 광맥', 'Mithril Deposit');
INSERT INTO npcs(id, name_ko, name_en, friendly_to, npc_flags) VALUES(500, '병참장교', 'Quartermaster', 'A', 4);
INSERT INTO factions VALUES(730, '스톰파이크 경비대', 'Stormpike Guard', 'Alliance');
INSERT INTO items(id, name_ko, name_en, quality, required_level, vendors, buy_price, inventory_type, min_faction_id, min_reputation)
  VALUES(10, '반지', 'Ring', 3, 60, '[500]', 120000, 11, 730, 7), (11, '물', 'Water', 1, 0, NULL, 25, 0, NULL, NULL),
        (12, '빵', 'Bread', 1, 5, '[501, 500]', 50, 0, NULL, NULL);
INSERT INTO fdb_vendor_items VALUES(11, 500, 20, 5, NULL, 1), (12, 500, NULL, NULL, '["Requires Level 5"]', 1);
INSERT INTO areas VALUES('uimap', 1417, '아라시 고원', 'Arathi Highlands', NULL), ('uimap', 1445, '먼지진흙 습지대', 'Dustwallow Marsh', NULL);
"""


def make_db(path: Path) -> None:
    con = sqlite3.connect(path)
    con.executescript(SCHEMA)
    rows = [("object", 2040, "spawn", 1417, 10 + i * 0.1, 20.0, "ok") for i in range(30)]      # 앞쪽 30개는 한 지도
    rows += [("object", 2040, "spawn", 1445, 38.84 + i, 67.61, "ok") for i in range(6)]          # 뒤쪽 6개가 다른 지도
    con.executemany("INSERT INTO locations(kind, id, role, ui_map_id, x, y, status) VALUES (?,?,?,?,?,?,?)", rows)
    con.commit()
    con.close()


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp(prefix="wowf_to_"))
        cls.db = cls.dir / "a.sqlite"
        make_db(cls.db)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def call(self, name, args, **kw):
        r = LM.LocalServer(self.db, **kw).handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                                  "params": {"name": name, "arguments": args}})["result"]
        t = r["content"][0]["text"]
        return r["isError"], (t if r["isError"] else json.loads(t))


class Locations(Base):
    def test_summary_keeps_every_map(self):
        err, d = self.call("local_get", {"kind": "object", "id": 2040})
        self.assertFalse(err)
        data = d["data"]
        self.assertEqual(data["locations_total"], 36)
        self.assertEqual(len(data["locations"]), LM.MAX_LOCS)
        self.assertIn(1445, {p["ui_map_id"] for p in data["locations"]})       # 앞에서 자르면 빠지던 지도
        by = {m["ui_map_id"]: m for m in data["locations_by_map"]}
        self.assertEqual((by[1417]["count"], by[1445]["count"]), (30, 6))
        self.assertEqual(by[1445]["map_name"], "먼지진흙 습지대")
        self.assertEqual((by[1445]["x"], by[1445]["y"]), (38.84, 67.61))


class Sells(Base):
    def test_npc_sells_union_and_prices(self):
        err, d = self.call("local_npc", {"id": 500})
        self.assertFalse(err)
        self.assertEqual(d["sells_count"], 3)
        by = {x["id"]: x for x in d["sells"]}
        self.assertEqual(by[11]["price_basis"], "observed")                       # 상점 관측가가 클라이언트 값보다 먼저
        self.assertEqual(by[11]["price_text"], LM._money_ko(20))
        self.assertEqual(by[10]["price_basis"], "client")
        self.assertEqual(by[10]["required_reputation"], {"faction": "스톰파이크 경비대", "standing_ko": "확고한 동맹"})
        self.assertEqual(by[12]["requirements"], ["Requires Level 5"])            # QuestieDB와 forever-db 양쪽
        self.assertEqual([x["id"] for x in d["sells"]], [11, 12, 10])            # 요구 레벨 순


if __name__ == "__main__":
    unittest.main()
