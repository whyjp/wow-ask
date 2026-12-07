"""local_item 아이템 세트(item_set: 구성품·세트 효과) 결정적 시험. 합성 DB."""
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
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE items(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, quality INTEGER, icon_file_id INTEGER, item_set_id INTEGER);
CREATE TABLE spells(id INTEGER PRIMARY KEY, name_ko TEXT, description_ko TEXT, description_resolved_ko TEXT);
CREATE TABLE item_sets(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, items TEXT, required_skill INTEGER, required_skill_rank INTEGER);
CREATE TABLE item_set_spells(set_id INTEGER, spell_id INTEGER, threshold INTEGER);
INSERT INTO items VALUES(1, '검투사 투구', 'Gladiator Helm', 3, 5, 1), (2, '검투사 장화', 'Gladiator Boots', 3, 6, NULL),
  (3, '무관한 물건', 'Other', 1, NULL, NULL), (11, '십일번', 'Eleven', 1, NULL, NULL);
INSERT INTO item_sets VALUES(1, '검투사', 'The Gladiator', '[1, 2, 999]', NULL, NULL), (2, '열하나', 'Eleven Set', '[11]', NULL, NULL),
  (3, '두 번째 세트', 'Second Set', '[2, 11]', NULL, NULL);
INSERT INTO spells VALUES(100, '공포 감소', '$s1% 감소', '공포 효과 8% 감소'), (101, '전투력', '전투력 +20', NULL),
  (102, '치환 실패', '$1293733s2 증가', '${$SPA*$m1/100} 증가');
INSERT INTO item_set_spells VALUES(1, 101, 3), (1, 100, 2), (3, 102, 2), (3, 447284, 4);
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
        st = srv._item_sets(1, 1)[0]
        self.assertEqual((st["name_ko"], [p["id"] for p in st["pieces"]]), ("검투사", [1, 2, 999]))
        self.assertTrue(st["pieces"][2]["missing"])                                  # 우리 DB 에 없는 구성품은 표시만
        self.assertNotIn("icon_file_id", st["pieces"][0])
        self.assertEqual([(b["pieces"], b["effect_ko"]) for b in st["bonuses"]], [(2, "공포 효과 8% 감소"), (3, "전투력 +20")])
        self.assertEqual([x["id"] for x in srv._item_sets(2, None)], [1, 3])          # item_set_id 가 비어도 구성품 목록으로, 여러 세트 모두
        self.assertEqual(srv._item_sets(3, None), [])
        self.assertEqual(srv._item_sets(1, None)[0]["id"], 1)                           # '%1%' 가 [11] 에 걸려도 정확히 거른다
        self.assertEqual([x["id"] for x in srv._item_sets(11, 3)], [3, 2])           # 아이템의 세트 ID 가 앞

    def test_unresolved_and_missing_effects(self):
        st = LM.LocalServer(self.db)._item_sets(2, 3)[0]
        b = {x["spell_id"]: x for x in st["bonuses"]}
        self.assertEqual(b[102]["effect_note"], LM.LocalServer.SET_EFFECT_UNRESOLVED)
        self.assertNotIn("effect_ko", b[102])                                       # 템플릿 문자열을 내보내지 않는다
        self.assertEqual(b[447284]["effect_note"], LM.LocalServer.SET_EFFECT_MISSING)
        self.assertNotIn("$", json.dumps(st, ensure_ascii=False))

    def test_local_item_other_sets(self):
        r = LM.LocalServer(self.db)._item_sets(2, None)
        self.assertEqual(len(r), 2)


class ItemSetRealDb(unittest.TestCase):
    def test_no_template_in_any_set(self):
        sys.path.insert(0, str(HERE / "bench"))
        import eval_common as C
        db = C.default_db()
        if not Path(db).is_file():
            self.skipTest("local.sqlite 없음")
        srv = LM.LocalServer(db)
        if not srv._has("item_sets"):
            self.skipTest("item_sets 없음(build --wago 전)")
        con = sqlite3.connect(f"file:{Path(db).as_posix()}?mode=ro", uri=True)
        try:
            rows = con.execute("SELECT id, items FROM item_sets").fetchall()
        finally:
            con.close()
        notes = 0
        for sid, items in rows:                                                     # 세트 전수: 응답에 $ 템플릿이 남지 않는다
            st = srv._set_detail({"id": sid, "items": items, "name_ko": None, "name_en": None})
            self.assertNotIn("$", json.dumps(st.get("bonuses") or [], ensure_ascii=False), sid)
            notes += sum(1 for b in st.get("bonuses") or [] if "effect_note" in b)
        self.assertGreater(len(rows), 500)
        self.assertGreater(notes, 0)


if __name__ == "__main__":
    unittest.main()
