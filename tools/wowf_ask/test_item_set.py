"""local_item 아이템 세트(item_set: 구성품·세트 효과) 결정적 시험. 합성 DB."""
from __future__ import annotations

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
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE items(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, quality INTEGER, icon_file_id INTEGER, item_set_id INTEGER);
CREATE TABLE spells(id INTEGER PRIMARY KEY, name_ko TEXT, description_ko TEXT, description_resolved_ko TEXT);
CREATE TABLE item_sets(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, items TEXT, required_skill INTEGER, required_skill_rank INTEGER);
CREATE TABLE item_set_spells(set_id INTEGER, spell_id INTEGER, threshold INTEGER);
INSERT INTO items VALUES(1, '검투사 투구', 'Gladiator Helm', 3, 5, 1), (2, '검투사 장화', 'Gladiator Boots', 3, 6, NULL),
  (3, '무관한 물건', 'Other', 1, NULL, NULL), (11, '십일번', 'Eleven', 1, NULL, NULL);
INSERT INTO item_sets VALUES(1, '검투사', 'The Gladiator', '[1, 2, 999]', NULL, NULL), (2, '열하나', 'Eleven Set', '[11]', NULL, NULL);
INSERT INTO spells VALUES(100, '공포 감소', '$s1% 감소', '공포 효과 8% 감소'), (101, '전투력', '전투력 +20', NULL);
INSERT INTO item_set_spells VALUES(1, 101, 3), (1, 100, 2);
"""


class ItemSet(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp(prefix="wowf_set_"))
        cls.db = cls.dir / "a.sqlite"
        con = sqlite3.connect(cls.db)
        con.executescript(SCHEMA)
        con.commit()
        con.close()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def test_by_set_id_and_reverse(self):
        srv = LM.LocalServer(self.db)
        st = srv._item_set(1, 1)
        self.assertEqual((st["name_ko"], [p["id"] for p in st["pieces"]]), ("검투사", [1, 2, 999]))
        self.assertTrue(st["pieces"][2]["missing"])                                  # 우리 DB 에 없는 구성품은 표시만
        self.assertNotIn("icon_file_id", st["pieces"][0])
        self.assertEqual([(b["pieces"], b["effect_ko"]) for b in st["bonuses"]], [(2, "공포 효과 8% 감소"), (3, "전투력 +20")])
        self.assertEqual(srv._item_set(2, None)["id"], 1)                           # item_set_id 가 비어도 구성품 목록으로 찾는다
        self.assertIsNone(srv._item_set(3, None))
        self.assertEqual(srv._item_set(1, None)["id"], 1)                           # '%1%' 가 [11] 에 걸려도 정확히 거른다


if __name__ == "__main__":
    unittest.main()
