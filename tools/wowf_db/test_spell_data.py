"""spell_data 단계 시험: test_wago 의 소형 CSV 표본으로 build --wago 를 돌려 수치 열·효과 표·풀린 설명을 확인한다(네트워크 없음).

    python -X utf8 -m unittest discover -s tools/wowf_db -p "test_*.py"
"""
import json
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import spell_data as SPD  # noqa: E402
import test_wago as TW  # noqa: E402
import wago as W  # noqa: E402


class TestSpellData(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp(prefix="wowf_spd_"))
        cls.db = TW.make_wago_db(cls.dir)
        cls.con = sqlite3.connect(cls.db)
        cls.con.row_factory = sqlite3.Row

    @classmethod
    def tearDownClass(cls):
        cls.con.close()
        shutil.rmtree(cls.dir, ignore_errors=True)

    def spell(self, sid):
        return dict(self.con.execute("SELECT * FROM spells WHERE id=?", (sid,)).fetchone())

    def test_tables_are_fetched_and_locked(self):
        names = {t for t, _ in W.WAGO_TABLES}
        self.assertTrue(set(SPD.SPELL_TABLES) <= names)
        lock = json.loads((self.dir / "SOURCES.lock.json").read_text(encoding="utf-8"))
        locked = {f["table"] for f in lock["wago"]["files"]}
        self.assertTrue(set(SPD.SPELL_TABLES) <= locked)

    def test_numbers(self):
        s = self.spell(116)
        self.assertEqual((s["gcd_ms"], s["duration_ms"], s["cast_time_ms"], s["range_max"], s["cooldown_ms"]),
                         (1500, 5000, 1500, 30.0, None))
        self.assertEqual(json.loads(s["costs"]), [{"type": "mana", "type_ko": "마나", "amount": 25}])
        self.assertIsNone(s["proc_chance"])                                   # 101 은 모든 오라의 기본값이라 싣지 않는다
        c = self.spell(100)
        self.assertEqual((c["cooldown_ms"], c["category_cooldown_ms"], c["charges"], c["charge_cooldown_ms"]),
                         (15000, 15000, 2, 20000))                            # CategoryRecoveryTime 도 재사용 대기시간
        self.assertEqual(json.loads(c["costs"])[0]["amount"], 15)            # 분노는 10 으로 나눔

    def test_descriptions(self):
        s = self.spell(116)
        self.assertEqual(s["description_ko"], "$s1의 냉기 피해")             # 원문 보존
        self.assertEqual(s["description_resolved_ko"], "40의 냉기 피해")
        self.assertIsNone(s["desc_unresolved"])                               # 설명은 다 풀림
        self.assertEqual(json.loads(s["aura_desc_unresolved"]), ["w"])        # 오라 실시간 값은 따로 표시
        t = self.spell(205)                                                   # 효과 행이 없는 랭크: 원문 + 표시
        self.assertEqual((t["description_resolved_ko"], json.loads(t["desc_unresolved"])),
                         ("$s1의 냉기 피해", ["missing_effect"]))

    def test_effects_table(self):
        rows = [dict(r) for r in self.con.execute("SELECT * FROM spell_effects WHERE spell_id=116 ORDER BY idx")]
        self.assertEqual([(r["idx"], r["base_points"], r["variance"]) for r in rows],
                         [(0, -40.0, None), (1, 19.0, 0.10526315868)])       # DifficultyID 1 행은 빠짐
        self.assertAlmostEqual(rows[1]["points_per_level"], 0.2)

    def test_talent_and_item_text(self):
        d = self.con.execute("SELECT desc_ko, desc_resolved_ko FROM talent_entries WHERE spell_id=70004").fetchone()
        self.assertEqual(tuple(d), ("얼음창 설명 $s1", "얼음창 설명 7"))
        it = self.con.execute("SELECT effect_ko, effect_resolved_ko FROM items WHERE id=6454").fetchone()
        self.assertEqual(tuple(it), ("붕대 $3275s1개를 만듭니다.", "붕대 1개를 만듭니다."))

    def test_constants_match_wago_transform(self):
        import wago_transform as WT
        self.assertEqual(SPD.ITEM_EFFECT_TRIGGERS, WT.ITEM_EFFECT_TRIGGERS)
        self.assertEqual(SPD.DESC_MAX, WT.DESC_MAX)

    def test_rerun_is_idempotent(self):
        before = self.con.execute("SELECT count(*) FROM spell_effects").fetchone()[0]
        rep = SPD.apply(self.dir / "raw", self.db, log=lambda *a: None)
        self.assertEqual(self.con.execute("SELECT count(*) FROM spell_effects").fetchone()[0], before)
        self.assertEqual(rep["with_vars"], rep["fully_resolved"] + rep["still_unresolved"])
        self.assertEqual(rep["items"]["skipped_assembly_mismatch"], 0)        # effect_text 조립 규칙과 같다


if __name__ == "__main__":
    unittest.main()
