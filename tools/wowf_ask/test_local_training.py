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

import wask.local_mcp as LM  # noqa: E402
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

    def _ranked(self, level=None):
        """같은 이름 '시험 치유' 5행(레벨 0 중복 사본 1 + 랭크 4)에 교관 비용과 수치/설명 열을 가진 DB 로 호출한다."""
        db = self.dir / "ranked.sqlite"
        if not db.exists():
            make_db(db)
            con = sqlite3.connect(db)
            con.execute("ALTER TABLE spells ADD COLUMN description_resolved_ko TEXT")
            con.execute("ALTER TABLE spells ADD COLUMN cast_time_ms INTEGER")
            rows = [(9001, 0), (9002, 4), (9003, 10), (9004, 20), (9005, 30)]
            for sid, lv in rows:
                con.execute("INSERT INTO spells(id, name_ko, name_en, description_resolved_ko, cast_time_ms) VALUES(?,?,?,?,?)",
                            (sid, "시험 치유", "Test Heal", f"{sid} 회복", 1500))
                con.execute("INSERT INTO abilities(id, spell_id, name_ko, name_en, rank_ko, learn_level, skill_line, skill_line_ko,"
                            " category, class_mask, is_talent) VALUES(?,?,?,?,?,?,6,'신성',7,128,0)",
                            (100 + sid, sid, "시험 치유", "Test Heal", f"{max(sid - 9001, 1)} 레벨", lv))
            con.executemany("INSERT INTO trainer_spells VALUES('MAGE',?,?,?,NULL,NULL,NULL,NULL,NULL,NULL,'whatstraining@59763c2')",
                            [(9002, 4, 100), (9003, 10, 300), (9004, 20, 900), (9005, 30, 2000)])
            con.commit()
            con.close()
        s = LM.LocalServer(db, klass="MAGE", level=level)
        a = {"name": "시험 치유"}
        s._begin(a)
        return json.loads(s.local_ability(a))

    def test_training_with_level_filter_and_dedupe(self):
        for level in (None, 12):
            d = self._ranked(level)
            self.assertEqual([r["spell_id"] for r in d["ranks"]], [9002, 9003, 9004, 9005])      # 레벨 0 사본 제외
            self.assertEqual([r["train_cost"] for r in d["ranks"]], [100, 300, 900, 2000])       # 교관 비용은 모든 랭크에 남는다
            self.assertEqual([r["train_level"] for r in d["ranks"]], [4, 10, 20, 30])
            self.assertEqual(d["train_cost_total"], 3300)                                         # 사본(비용 없음)은 합계에 영향 없음
            self.assertIn("train_source", d)
        full = self._ranked(None)["ranks"]
        self.assertTrue(all("stats" in r and "desc" in r for r in full))
        near = {r["spell_id"]: r for r in self._ranked(12)["ranks"]}
        self.assertEqual(sorted(i for i, r in near.items() if "stats" in r), [9003, 9004])        # 10레벨(현재) + 20레벨(다음)
        self.assertEqual(sorted(i for i, r in near.items() if "desc" in r), [9003, 9004])

    def test_level0_row_with_trainer_is_kept_and_counted(self):
        """맹독형: 습득 레벨 0 인 진짜 1랭크(교관 행 있음)와 교관 행이 있는 사본은 남고 train_cost_total 에 들어간다."""
        db = self.dir / "poison.sqlite"
        make_db(db)
        con = sqlite3.connect(db)
        ab = ("INSERT INTO abilities(id, spell_id, name_ko, name_en, rank_ko, learn_level, skill_line, skill_line_ko, category,"
              " class_mask, is_talent) VALUES(?,?,?,?,?,?,6,'독',7,128,0)")
        con.executemany(ab, [(201, 8001, "시험 독", "T", "1 레벨", 0), (202, 8002, "시험 독", "T", None, 30),
                             (203, 8003, "시험 독", "T", "2 레벨", 40), (204, 8004, "시험 독", "T", "2 레벨", 0),     # 8004: 사본
                             (205, 8005, "시험 독", "T", "2 레벨", 0)])                                              # 8005: 사본 + 교관 행
        con.executemany("INSERT INTO trainer_spells VALUES('MAGE',?,?,?,NULL,NULL,NULL,NULL,NULL,NULL,'whatstraining@59763c2')",
                        [(8001, 4, 9000), (8002, 30, 5000), (8005, 40, 100)])
        con.commit()
        con.close()
        s = LM.LocalServer(db, klass="MAGE")
        a = {"name": "시험 독"}
        s._begin(a)
        d = json.loads(s.local_ability(a))
        self.assertEqual([r["spell_id"] for r in d["ranks"]], [8001, 8005, 8002, 8003])      # 레벨순. 8004(교관 없는 사본)만 빠진다
        self.assertEqual(d["train_cost_total"], 14100)                                        # 9000 + 5000 + 100

    def test_old_db_without_tables(self):
        d = self.call({"level_min": 20, "level_max": 20}, klass="MAGE", db=self.old)
        self.assertNotIn("train_cost", d["abilities"][0])
        self.assertNotIn("train_source", d)

    def test_description(self):
        desc = {t["name"]: t["description"] for t in LM.TOOLS}["local_ability"]
        for f in ("train_cost", "train_level", "learned_by_quest"):
            self.assertIn(f, desc)


class TestRealDbLevel0(unittest.TestCase):
    """이 PC 의 실제 local.sqlite 로 본 레벨 0 행 처리 반례(없으면 건너뛴다). DB 를 다시 빌드해 id 가 바뀌면 메시지로 원인을 본다."""

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(HERE / "bench"))
        import eval_common as C
        cls.db = C.default_db()
        if not cls.db.is_file():
            raise unittest.SkipTest("local.sqlite 없음")

    def ab(self, name, klass, level=None):
        s = LM.LocalServer(self.db, klass=klass, level=level)
        a = {"name": name}
        s._begin(a)
        return json.loads(s.local_ability(a))

    def test_real_cases(self):
        d = self.ab("맹독", "ROGUE", 30)
        ids = {r["spell_id"]: r for r in d["ranks"]}
        self.assertIn(2835, ids, "맹독 1랭크(2835, 레벨 0, 교관 행 있음)가 사라졌다")
        self.assertEqual((ids[2835].get("train_cost"), d.get("train_cost_total")), (9000, 9000), "맹독 교관 비용 합계가 달라졌다")
        self.assertIn(468766, {r["spell_id"] for r in self.ab("음료 창조", "MAGE")["ranks"]}, "음료 창조 8 레벨(468766)이 사라졌다")
        f = self.ab("Frost", "MAGE", 30)
        self.assertEqual(f["count"], len(f["ranks"]), "부분 일치(Frost)에서 이름이 다른 레벨 0 행이 삭제됐다")
        p = self.ab("보호막", "PRIEST", 20)
        by = {r["spell_id"]: r for r in p["ranks"]}
        self.assertIn(14748, by, "learn_level NULL 인 보호막 연마(14748)가 삭제됐다")
        self.assertIn("stats", by[2947], "화염 보호막(2947)의 현재 랭크 상세가 없다(계열별 계산이 아니다)")
        self.assertIn("stats", by[600], "신의 권능: 보호막 3 레벨(600)의 상세가 없다")
        r = self.ab("소생", "PRIEST", 20)
        self.assertFalse({x["spell_id"] for x in r["ranks"]} & set(range(425268, 425278)), "소생 레벨 0 사본이 남았다")


if __name__ == "__main__":
    unittest.main()
