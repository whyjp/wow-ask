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
INSERT INTO objects VALUES(2040, '미스릴 광맥', 'Mithril Deposit');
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


if __name__ == "__main__":
    unittest.main()
