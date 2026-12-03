"""local_ability 의 교관 비용(trainer_spells)과 퀘스트 습득(quest_spells) 필드 시험. 합성 DB, 네트워크 없음."""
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
import wago_transform as WT  # noqa: E402
import whatstraining as T  # noqa: E402


def make_db(path: Path, training: bool = True) -> None:
    con = sqlite3.connect(path)
    con.executescript(WT.WAGO_SCHEMA + "CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);"
                      "INSERT INTO meta VALUES('source_sha','abcdef0'),('whatstraining_sha','59763c2105428ccf');")
    ab = ("INSERT INTO abilities(id, spell_id, name_ko, name_en, learn_level, skill_line, skill_line_ko, category, class_mask,"
          " is_talent) VALUES(?,?,?,?,?,?,?,7,?,0)")
    con.executemany(ab, [(1, 7301, "냉기 갑옷", "Frost Armor", 20, 6, "냉기", 128), (2, 10, "눈보라", "Blizzard", 20, 6, "냉기", 128),
                         (3, 71, "방어 태세", "Defensive Stance", 10, 257, "방어", 1)])
    if training:
        con.executescript(T.SCHEMA)
        con.executemany("INSERT INTO trainer_spells VALUES(?,?,?,?,NULL,NULL,NULL,NULL,NULL,NULL,'whatstraining@59763c2')",
                        [("MAGE", 7301, 20, 2100), ("MAGE", 10, 20, 2100)])
        con.execute("INSERT INTO quest_spells VALUES('WARRIOR', 71, '[1]', 10, '[1519]', '[1665]', NULL, NULL, 'whatstraining@59763c2')")
    con.commit()
    con.close()


class TestTraining(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp(prefix="wowf_tr_"))
        cls.db, cls.old = cls.dir / "new.sqlite", cls.dir / "old.sqlite"
        make_db(cls.db)
        make_db(cls.old, training=False)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def call(self, args, klass=None, db=None):
        s = LM.LocalServer(db or self.db, klass=klass)
        s._begin(args)
        return json.loads(s.local_ability(args))

    def test_level_list_costs(self):
        d = self.call({"level_min": 20, "level_max": 20}, klass="MAGE")
        self.assertEqual([(a["spell_id"], a["train_cost"], a["train_cost_text"], a["train_level"]) for a in d["abilities"]],
                         [(7301, 2100, "21실버", 20), (10, 2100, "21실버", 20)])   # 이름순(냉기 갑옷, 눈보라)
        self.assertEqual((d["train_cost_total"], d["train_cost_total_text"]), (4200, "42실버"))
        self.assertIn("평판 할인 미반영", d["train_source"])

    def test_rank_quest_learned(self):
        d = self.call({"name": "방어 태세"}, klass="WARRIOR")
        self.assertEqual(d["ranks"][0]["learned_by_quest"], [{"level": 10, "quests": [1665]}])
        self.assertNotIn("train_cost_total", d)                        # 교관 행이 없으면 합계도 없음

    def test_old_db_without_tables(self):
        d = self.call({"level_min": 20, "level_max": 20}, klass="MAGE", db=self.old)
        self.assertNotIn("train_cost", d["abilities"][0])
        self.assertNotIn("train_source", d)

    def test_description(self):
        desc = {t["name"]: t["description"] for t in LM.TOOLS}["local_ability"]
        for f in ("train_cost", "train_level", "learned_by_quest"):
            self.assertIn(f, desc)


if __name__ == "__main__":
    unittest.main()
