"""명예 계급(pvp_ranks) 노출 결정적 시험: local_list kind=pvp_rank, 아이템 required_pvp_rank 값 → 계급 이름. 합성 DB."""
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
CREATE TABLE items(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, quality INTEGER, item_level INTEGER, inventory_type INTEGER,
  required_pvp_rank INTEGER);
CREATE TABLE pvp_ranks(rank INTEGER PRIMARY KEY, item_rank_value INTEGER, alliance_en TEXT, horde_en TEXT, alliance_ko TEXT,
  horde_ko TEXT, alliance_ko_basis TEXT, horde_ko_basis TEXT, ko_single_name TEXT, achievement_id INTEGER);
INSERT INTO pvp_ranks VALUES(3, 7, 'Sergeant', 'Sergeant', '근위병', '수호병', 'items:16342', 'items:16341', '근위병', 62041),
  (10, 14, 'Lieutenant-Commander', 'Champion', '부사령관', '부사령관', 'items:16415', 'items:16489', '부사령관', 62043),
  (12, 16, 'Marshal', 'General', '작전사령관', '전투사령관', 'achievement', 'achievement', NULL, 64061),
  (13, 17, 'Field Marshal', 'Warlord', '야전사령관', '장군', 'achievement', 'achievement', NULL, 62044);
INSERT INTO items VALUES(1, '장군의 판금 갑옷', 'Warlord''s Plate Armor', 4, 74, 5, 17), (2, '장군의 투구', 'Warlord''s Helm', 4, 74, 1, 17),
  (3, '전투사령관의 장화', 'General''s Boots', 3, 71, 8, 16), (4, '평범한 검', 'Sword', 2, 20, 13, NULL);
"""


class PvpRank(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp(prefix="wowf_pvp_"))
        cls.db = cls.dir / "a.sqlite"
        con = sqlite3.connect(cls.db)
        con.executescript(SCHEMA)
        con.commit()
        con.close()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def call(self, args, **kw):
        r = LM.LocalServer(self.db, **kw).handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                                  "params": {"name": "local_list", "arguments": args}})["result"]
        t = r["content"][0]["text"]
        return r["isError"], (t if r["isError"] else json.loads(t))

    def test_list(self):
        err, d = self.call({"kind": "pvp_rank"})
        self.assertFalse(err)
        by = {x["rank"]: x for x in d["ranks"]}
        self.assertEqual((by[13]["horde_ko"], by[13]["reward_items_count"]), ("장군", 2))
        self.assertEqual(by[12]["reward_examples"][0]["id"], 3)
        self.assertTrue(by[10]["ko_one_name"])                                      # 한국어 이름이 하나뿐
        self.assertTrue(by[3]["ko_one_name"])                                       # 영어도 하나인 3계급에도 표지
        self.assertEqual((by[3]["alliance_ko"], by[3]["horde_ko"], by[3]["ko_basis"]["horde"]), ("근위병", "수호병", "items:16341"))
        self.assertNotIn("ko_one_name", by[13])
        self.assertIn("미검증", d["note"])
        self.assertIn("13계급", d["note"])

    def test_item_rank_value(self):
        srv = LM.LocalServer(self.db, faction="Horde")
        srv._begin({})                                                              # 도구 호출 때처럼 진영을 정한다
        self.assertEqual(srv._pvp_rank(17), {"rank": 13, "name_ko": "장군", "name_en": "Warlord"})
        srv = LM.LocalServer(self.db)
        srv._begin({})
        self.assertEqual(srv._pvp_rank(16)["alliance_ko"], "작전사령관")              # 진영 모름: 두 진영 이름
        self.assertIsNone(srv._pvp_rank(99))
        self.assertIsNone(srv._pvp_rank(None))

    def test_schema_last_tool_only(self):
        names = [t["name"] for t in LM.TOOLS]
        self.assertEqual(names[-6:], ["local_list", "local_zone_xp", "local_npc_absent", "local_recipe_range",
                                      "local_quest_series", "wowf_io_lookup"])        # local_zone_xp(docs/14 31절), local_npc_absent(33절), local_recipe_range(34절), local_quest_series(36절), wowf_io_lookup(37절)이 맨 끝에 붙었다
        lst = LM.TOOLS[names.index("local_list")]
        self.assertIn("pvp_rank", lst["inputSchema"]["properties"]["kind"]["enum"])
        self.assertLess(len(lst["description"]), 220)


if __name__ == "__main__":
    unittest.main()
