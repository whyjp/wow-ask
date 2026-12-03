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
        self.assertEqual((rows[3]["alliance_en"], rows[3]["horde_en"], rows[3]["horde_ko"]), ("Sergeant", "Sergeant", "근위병"))
        self.assertEqual((rows[13]["horde_ko"], rows[13]["item_rank_value"], rows[13]["achievement_id"]), ("장군", 17, 62044))

    def test_missing_korean(self):
        rows = WT.pvp_ranks({64053: EN[64053]}, {})
        self.assertIsNone(rows[0]["alliance_ko"])


if __name__ == "__main__":
    unittest.main()
