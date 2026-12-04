"""아이템 세트(wago ItemSet·ItemSetSpell) 변환 결정적 시험."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wago as W  # noqa: E402
import wago_transform as WT  # noqa: E402


class FakeL:
    def __init__(self, tables, missing=False):
        self.t, self.missing = tables, missing

    def by_id(self, table, locale="enUS"):
        if self.missing:
            raise W.WagoError("캐시 없음")
        return self.t[(table, locale)]


def row(i, name, items):
    r = {"ID": str(i), "Name_lang": name, "RequiredSkill": "0", "RequiredSkillRank": "0"}
    r.update({f"ItemID_{n}": str(items[n]) if n < len(items) else "0" for n in range(17)})
    return r


class TestItemSets(unittest.TestCase):
    def test_parse(self):
        L = FakeL({("ItemSet", "enUS"): {1: row(1, "The Gladiator", [11729, 11726])},
                   ("ItemSet", "koKR"): {1: row(1, "검투사", [11729, 11726])},
                   ("ItemSetSpell", "enUS"): {10: {"ID": "10", "SpellID": "21618", "Threshold": "2", "ItemSetID": "1"},
                                              11: {"ID": "11", "SpellID": "0", "Threshold": "3", "ItemSetID": "1"}}})
        sets, spells = WT.item_sets(L)
        self.assertEqual((sets[0]["name_ko"], sets[0]["name_en"], json.loads(sets[0]["items"])), ("검투사", "The Gladiator", [11729, 11726]))
        self.assertEqual(spells, [{"set_id": 1, "spell_id": 21618, "threshold": 2}])          # 주문 0 은 뺀다

    def test_old_lock(self):
        self.assertEqual(WT.item_sets(FakeL({}, missing=True)), ([], []))


if __name__ == "__main__":
    unittest.main()
