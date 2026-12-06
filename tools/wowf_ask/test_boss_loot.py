"""던전 보스별 대표 드롭(_add_boss_loot) 결정적 시험. 보스 ↔ NPC 는 영어 이름 근사. 합성 DB."""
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

ENC = [{"id": 1, "name_ko": "보스 갑", "name_en": "Boss A", "order": 0}, {"id": 2, "name_ko": "보스 을", "name_en": "Boss B", "order": 1},
       {"id": 3, "name_ko": "없는 보스", "name_en": "Nobody", "order": 2},
       {"id": 4, "name_ko": "빈손 보스", "name_en": "Empty Boss", "order": 3}]
SCHEMA = f"""
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT); INSERT INTO meta VALUES('source_sha','abcdef0');
CREATE TABLE dungeons(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, faction TEXT, instance_kind TEXT, max_players INTEGER,
  level_min INTEGER, level_max INTEGER, encounters TEXT, map_id INTEGER);
INSERT INTO dungeons VALUES(1, '시험 던전', 'Test Dungeon', 'both', 'dungeon', 5, 20, 30, '{json.dumps(ENC, ensure_ascii=False)}', 99);
CREATE TABLE npcs(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT);
INSERT INTO npcs VALUES(10, '보스 갑', 'Boss A'), (11, '보스 갑(포에버)', 'Boss A'), (20, '보스 을', 'Boss B'),
  (30, '빈손 보스', 'Empty Boss');
CREATE TABLE items(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, quality INTEGER, item_level INTEGER, npc_drops TEXT);
INSERT INTO items VALUES(100, '푸른 검', 'Blue Sword', 3, 25, '[10]'), (101, '초록 반지', 'Green Ring', 2, 24, '[11]'),
  (102, '잡동사니', 'Junk', 0, 1, '[10]'), (103, '보라 투구', 'Epic Helm', 4, 30, '[20]'), (104, '다른 몹 물건', 'Other', 3, 20, '[110]'),
  (105, '확률만 있는 물건', 'Rate Only', 3, 26, NULL), (106, '월드 드롭 푸른 물건', 'World Blue', 3, 40, '[10]');
CREATE TABLE fdb_drop_rates(item_id INTEGER, source_kind TEXT, sources TEXT, kept INTEGER, total_with_rate INTEGER);
INSERT INTO fdb_drop_rates VALUES(100, 'npc', '[[10, 1500]]', 1, 1), (105, 'npc', '[[10, 2500], [77, 100]]', 1, 1),
  (104, 'npc', '[[110, 9000]]', 1, 1);
"""


class BossLoot(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp(prefix="wowf_loot_"))
        cls.db = cls.dir / "a.sqlite"
        con = sqlite3.connect(cls.db)
        con.executescript(SCHEMA)
        con.commit()
        con.close()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def test_loot_per_boss(self):
        r = LM.LocalServer(self.db).handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                            "params": {"name": "local_dungeon", "arguments": {"id": 1}}})["result"]
        self.assertFalse(r["isError"], r["content"][0]["text"])
        d = json.loads(r["content"][0]["text"])
        enc = {e["name_en"]: e for e in d["encounters"]}
        a = enc["Boss A"]
        self.assertEqual(a["npc_ids"], [10, 11])                                    # 같은 영어 이름 NPC 모두(포에버 사본 포함)
        # 품질 > 확률 있는 것 먼저(106 은 템렙이 높아도 확률이 없어 뒤로) > 확률, 잡동사니(0) 제외, 104(%[110,) 오탐 없음
        self.assertEqual([x.get("id") for x in a["loot"]], [105, 100, 106, 101])
        self.assertEqual((a["loot"][0]["chance_pct"], a["loot"][1]["chance_pct"]), (25.0, 15.0))
        self.assertEqual(enc["Boss B"]["loot"][0]["id"], 103)
        self.assertIn("loot_note", enc["Nobody"])
        self.assertNotIn("loot", enc["Nobody"])
        self.assertIn("4명 중 3명", d["loot_note"])
        self.assertIn("드롭 기록이 없다", enc["Empty Boss"]["loot_note"])               # 맞췄는데 드롭이 없는 보스도 표시
        self.assertIn("근사", d["loot_note"])

    def test_cap_shrinks_with_many_bosses(self):
        srv = LM.LocalServer(self.db)
        loot = srv._boss_loot_items([10], cap=1)
        self.assertEqual(loot, [{"id": 105, "name_ko": "확률만 있는 물건", "name_en": "Rate Only", "quality": 3, "chance_pct": 25.0},
                                {"more": 2}])


if __name__ == "__main__":
    unittest.main()
