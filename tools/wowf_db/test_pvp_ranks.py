"""명예 계급 이름(클라이언트 업적 'Rank N' 문장) → pvp_ranks 결정적 시험."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wago_transform as WT  # noqa: E402

EN = {
    64053: {"Title_lang": "Hidden: Rank 1", "Description_lang": "Reach the rank of Private or Scout in the Player vs. Player Honor System."},
    62041: {"Title_lang": "Rank 3", "Description_lang": "Reach the rank of Sergeant in the Player vs. Player Honor System."},
    64048: {"Title_lang": "Hidden: Rank 3", "Description_lang": "Reach the rank of Sergeant in the Player vs. Player Honor System."},
    62044: {"Title_lang": "Rank 13", "Description_lang": "Reach the rank of Field Marshal or Warlord in the Player vs. Player Honor System."},
    1: {"Title_lang": "Rank Up", "Description_lang": "Something else."},
}
KO = {
    64053: {"Description_lang": "플레이어 간 전투 명예 시스템에서 정찰병 또는 척후병 등급 달성"},
    62041: {"Description_lang": "플레이어 간 전투 명예 시스템에서 근위병 등급 달성"},
    62044: {"Description_lang": "플레이어 간 전투 명예 시스템에서 야전사령관 또는 장군 등급을 달성해야 합니다."},
}


class TestPvpRanks(unittest.TestCase):
    def test_parse(self):
        rows = {r["rank"]: r for r in WT.pvp_ranks(EN, KO)}
        self.assertEqual(sorted(rows), [1, 3, 13])                                   # 같은 계급은 앞(작은 id) 하나
        self.assertEqual((rows[1]["alliance_en"], rows[1]["horde_en"], rows[1]["alliance_ko"], rows[1]["horde_ko"]),
                         ("Private", "Scout", "정찰병", "척후병"))
        # 한국어 문장에 이름이 하나뿐: 어느 진영 이름인지 몰라 둘 다 비우고 ko_single_name 에만 둔다
        self.assertEqual((rows[3]["alliance_en"], rows[3]["horde_en"], rows[3]["alliance_ko"], rows[3]["horde_ko"],
                          rows[3]["ko_single_name"]), ("Sergeant", "Sergeant", None, None, "근위병"))
        self.assertEqual((rows[1]["alliance_ko_basis"], rows[1]["ko_single_name"]), ("achievement", None))
        self.assertEqual((rows[13]["horde_ko"], rows[13]["item_rank_value"], rows[13]["achievement_id"]), ("장군", 17, 62044))

    def test_ko_from_items(self):
        import sqlite3
        con = sqlite3.connect(":memory:")
        con.execute("CREATE TABLE pvp_ranks(rank INTEGER PRIMARY KEY, item_rank_value INTEGER, alliance_en TEXT, horde_en TEXT, "
                    "alliance_ko TEXT, horde_ko TEXT, alliance_ko_basis TEXT, horde_ko_basis TEXT, ko_single_name TEXT, achievement_id INTEGER)")
        con.executemany("INSERT INTO pvp_ranks VALUES(?,?,?,?,?,?,?,?,?,?)", [
            (3, 7, "Sergeant", "Sergeant", None, None, None, None, "근위병", 62041),
            (10, 14, "Lieutenant-Commander", "Champion", None, None, None, None, "부사령관", 62043),
            (13, 17, "Field Marshal", "Warlord", "야전사령관", "장군", "achievement", "achievement", None, 62044)])
        con.execute("CREATE TABLE npcs(id INTEGER PRIMARY KEY, friendly_to TEXT)")
        con.executemany("INSERT INTO npcs VALUES(?,?)", [(1, "A"), (2, "H"), (3, "AH")])
        con.execute("CREATE TABLE items(id INTEGER PRIMARY KEY, name_en TEXT, name_ko TEXT, required_pvp_rank INTEGER, vendors TEXT)")
        con.executemany("INSERT INTO items VALUES(?,?,?,?,?)", [
            (16341, "Sergeant's Cloak", "수호병의 망토", 7, "[2]"), (16342, "Sergeant's Cape", "근위병의 단망토", 7, "[3, 1]"),
            (99, "Sergeant's Both", "애매의 물건", 7, "[3]"),                                 # 양 진영 상인: 근거 아님
            (16415, "Lieutenant Commander's Silk Spaulders", "부사령관의 비단 어깨갑옷", 14, "[]"),
            (16489, "Champion's Silk Hood", "부사령관의 비단 두건", 14, "[]"),
            (17000, "Warlord's Plate", "엉뚱의 판금", 17, "[2]")])                             # 두 이름 계급은 건드리지 않음
        self.assertEqual(WT.pvp_rank_ko_from_items(con), {"filled_from_items": 4})
        q = lambda r: con.execute("SELECT alliance_ko, horde_ko, alliance_ko_basis, horde_ko_basis FROM pvp_ranks WHERE rank=?",
                                  (r,)).fetchone()
        self.assertEqual(q(3)[:2], ("근위병", "수호병"))
        self.assertIn("16341", q(3)[3])
        self.assertEqual(q(10)[:2], ("부사령관", "부사령관"))                                   # 하이픈 대 공백
        self.assertEqual(q(13), ("야전사령관", "장군", "achievement", "achievement"))
        con.execute("DELETE FROM items WHERE id=16342")
        con.execute("UPDATE pvp_ranks SET alliance_ko=NULL, horde_ko=NULL WHERE rank=3")
        WT.pvp_rank_ko_from_items(con)
        self.assertEqual(q(3)[:2], (None, "수호병"))                                          # 근거 없는 쪽은 비워 둔다

    def test_missing_korean(self):
        rows = WT.pvp_ranks({64053: EN[64053]}, {})
        self.assertIsNone(rows[0]["alliance_ko"])


if __name__ == "__main__":
    unittest.main()
