"""평판 할인 계산(REP_DISCOUNT_PCT, discounted)과 NPC 진영 연결(FactionTemplate → Faction) 결정적 시험. 합성 DB."""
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

import local_mcp as LM  # noqa: E402

SCHEMA = """
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT); INSERT INTO meta VALUES('source_sha','abcdef0');
CREATE TABLE npcs(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, subname_ko TEXT, subname_en TEXT, level_min INTEGER,
  level_max INTEGER, rank INTEGER, zone_id INTEGER, ui_map_id INTEGER, friendly_to TEXT, npc_flags INTEGER, quest_starts TEXT,
  quest_ends TEXT, origin TEXT, layers TEXT, faction_template INTEGER);
CREATE TABLE items(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, quality INTEGER, required_level INTEGER, npc_drops TEXT,
  vendors TEXT, buy_price INTEGER, inventory_type INTEGER);
CREATE TABLE locations(kind TEXT, id INTEGER, role TEXT, area_id INTEGER, ui_map_id INTEGER, x REAL, y REAL, status TEXT);
CREATE TABLE fdb_vendor_items(item_id INTEGER, npc_id INTEGER, price INTEGER, stack INTEGER, requirements TEXT, in_local INTEGER);
CREATE TABLE factions(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, reputation_index INTEGER);
CREATE TABLE faction_templates(id INTEGER PRIMARY KEY, faction_id INTEGER, faction_group INTEGER, friend_group INTEGER,
  enemy_group INTEGER);
INSERT INTO factions VALUES(72, '스톰윈드', 'Stormwind', 19), (31, '아군', 'Friendly', -1);
INSERT INTO faction_templates VALUES(12, 72, 3, 2, 12), (35, 31, 0, 0, 0);
INSERT INTO npcs(id, name_ko, name_en, friendly_to, npc_flags, faction_template) VALUES
  (1, '스톰윈드 상인', 'SW Vendor', 'A', 4, 12), (2, '스톰윈드 교관', 'SW Trainer', 'A', 16, 12),
  (3, '승마 교관', 'Riding Trainer', 'AH', 16, 35);
INSERT INTO items VALUES(10, '비싼 물건', 'Big', 1, 0, NULL, '[1]', 1000000, 0), (11, '싼 물건', 'Cheap', 1, 0, NULL, '[1]', 99, 0),
  (12, '관측 물건', 'Observed', 1, 0, NULL, NULL, 50000, 0);
INSERT INTO fdb_vendor_items VALUES(12, 1, 47500, NULL, NULL, 1);
"""


class Discount(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp(prefix="wowf_rep_"))
        cls.db = cls.dir / "a.sqlite"
        con = sqlite3.connect(cls.db)
        con.executescript(SCHEMA)
        con.commit()
        con.close()
        cls.prof = cls.dir / "p.json"
        cls.prof.write_text(json.dumps({"cats": {"reputation": {"data": [{"factionID": 72, "standing": 6, "value": 100}]}}}),
                            encoding="utf-8")                                    # standing 6(GetFactionInfo) = 우호

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def call(self, name, args, **kw):
        r = LM.LocalServer(self.db, **kw).handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                                  "params": {"name": name, "arguments": args}})["result"]
        t = r["content"][0]["text"]
        return r["isError"], (t if r["isError"] else json.loads(t))

    def test_rounding(self):
        self.assertEqual([LM.discounted(1000000, p) for p in (0, 5, 10, 15, 20)], [1000000, 950000, 900000, 850000, 800000])
        self.assertEqual(LM.discounted(99, 5), 94)                                  # 94.05 → 94(내림)
        self.assertEqual(LM.discounted(19, 15), 16)                                 # 16.15 → 16
        self.assertEqual(LM.discounted(1, 20), 0)
        self.assertEqual(LM.REP_DISCOUNT_PCT, {3: 0, 4: 5, 5: 10, 6: 15, 7: 20})

    def test_vendor_sells(self):
        err, d = self.call("local_npc", {"id": 1})
        self.assertFalse(err)
        self.assertEqual(d["rep_discount"]["faction"], {"id": 72, "name": "스톰윈드"})
        by = {x["id"]: x for x in d["sells"]}
        self.assertEqual(by[10]["price_by_standing"]["확고한 동맹"], LM._money_ko(800000))
        self.assertNotIn("price_by_standing", by[11])                             # 1골드 미만은 표 생략
        self.assertNotIn("price_by_standing", by[12])                             # 관측가는 이미 할인됐을 수 있다
        self.assertEqual(by[12]["price_basis"], "observed")
        self.assertNotIn("viewer_standing_ko", d["rep_discount"])
        conf = d["rep_discount"]["confidence_by_standing"]
        self.assertEqual(conf, {"약간 우호": "conflicting", "우호": "web_agreed", "매우 우호": "conflicting", "확고한 동맹": "conflicting"})
        self.assertIn("우호(Honored) 10%", d["rep_discount"]["note"])                # 값은 그대로, 문구만 웹 조사 결과로 정밀화
        self.assertEqual(d["rep_discount"]["discount_pct_by_standing"]["확고한 동맹"], 20)

    def test_viewer_standing_from_profile(self):
        err, d = self.call("local_npc", {"id": 1}, profile=self.prof)
        self.assertEqual((d["rep_discount"]["viewer_standing_ko"], d["rep_discount"]["viewer_discount_pct"]), ("우호", 10))
        by = {x["id"]: x for x in d["sells"]}
        self.assertEqual(by[10]["price_viewer_text"], LM._money_ko(900000))
        self.assertEqual(by[11]["price_viewer_text"], LM._money_ko(89))             # 99 x 0.9 = 89.1 → 89

    def test_trainer_and_generic_faction(self):
        err, d = self.call("local_npc", {"id": 2})
        self.assertEqual(d["rep_discount"]["faction"]["id"], 72)
        self.assertIn("훈련", d["rep_discount"]["applies_to"])
        err, d = self.call("local_npc", {"id": 3})                                   # 평판 없는 진영(아군): 대상 진영을 정하지 못함
        self.assertNotIn("rep_discount", d)


if __name__ == "__main__":
    unittest.main()
