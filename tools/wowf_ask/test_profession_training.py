"""전문기술 숙련 단계·제조법 습득 비용(profession_spells, What's Training Camelot) 노출 결정적 시험. 합성 소형 DB, 네트워크 없음."""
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
CREATE TABLE recipes(spell_id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, skill_line INTEGER, profession_ko TEXT,
  profession_en TEXT, min_skill_line_rank INTEGER, trivial_low INTEGER, trivial_high INTEGER, acquire_method INTEGER,
  product_item_id INTEGER, product_count REAL, reagents TEXT, taught_by_items TEXT, learn_skill_rank INTEGER);
CREATE TABLE items(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, quality INTEGER, icon_file_id INTEGER);
CREATE TABLE npcs(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, subname_ko TEXT, subname_en TEXT, friendly_to TEXT);
CREATE TABLE quests(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, race_mask INTEGER);
CREATE TABLE locations(kind TEXT, id INTEGER, role TEXT, area_id INTEGER, ui_map_id INTEGER, x REAL, y REAL, status TEXT);
CREATE TABLE skill_lines(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT);
CREATE TABLE profession_spells(skill_line INTEGER NOT NULL, spell_id INTEGER NOT NULL, required_skill INTEGER, rank_name TEXT,
  level INTEGER, cost INTEGER, sources TEXT, creates_item INTEGER, creates_count INTEGER, teach_item INTEGER, bound INTEGER,
  reputation TEXT, quests TEXT, vendors TEXT, name_ko TEXT, name_en TEXT, source TEXT NOT NULL, PRIMARY KEY(skill_line, spell_id));
INSERT INTO skill_lines VALUES(185, '요리', 'Cooking'), (414, '가죽', 'Leather'), (165, '가죽세공', 'Leatherworking'),
  (202, '기계공학', 'Engineering');
INSERT INTO recipes VALUES(2540, '구운 멧돼지 고기', 'Roasted Boar Meat', 185, '요리', 'Cooking', 1, 10, 50, 0, 2681, 1, '[[769, 1]]', '[]', NULL),
  (6417, '양념 늑대 꼬치', 'Spiced Wolf Meat', 185, '요리', 'Cooking', 1, 50, 90, 0, 2680, 1, '[[2672, 1]]', '[]', NULL),
  (3102, '요리', 'Cooking', 185, '요리', 'Cooking', 1, 0, 0, 0, NULL, NULL, '[]', '[]', NULL),
  (2149, '가죽 장화', 'Leather Boots', 165, '가죽세공', 'Leatherworking', 1, 1, 1, 0, NULL, NULL, '[]', '[]', NULL),
  (3922, '톱니', 'Gear', 202, '기계공학', 'Engineering', 1, 1, 1, 0, NULL, NULL, '[]', '[]', NULL);
INSERT INTO items(id, name_ko, name_en, quality) VALUES(2681, '구운 멧돼지 고기', 'Roasted Boar Meat', 1), (2680, '양념 늑대 꼬치', 'Spiced Wolf Meat', 1),
  (769, '멧돼지 살점', 'Chunk of Boar Meat', 1), (2672, '질긴 늑대 고기', 'Stringy Wolf Meat', 1), (16072, '고급 요리책', 'Expert Cookbook', 1),
  (2697, '조리법: 양념 늑대 꼬치', 'Recipe: Spiced Wolf Meat', 1);
INSERT INTO npcs VALUES(1, '얼라이언스 요리 상인', 'A Vendor', '요리 재료', 'Cooking Supplies', 'A'),
  (2, '호드 요리 상인', 'H Vendor', '요리 재료', 'Cooking Supplies', 'H'), (3, '요리 교관', 'Cook', '전문 요리사', 'Cooking Trainer', 'A');
INSERT INTO quests VALUES(6610, '조개 별미', 'Clamlette Surprise', 0);
INSERT INTO profession_spells(skill_line, spell_id, required_skill, rank_name, level, cost, sources, creates_item, teach_item,
  quests, vendors, source) VALUES
  (185, 2540, 1, NULL, NULL, 50, '["trainer"]', 2681, NULL, NULL, NULL, 'whatstraining@59763c2'),
  (185, 6417, 10, NULL, NULL, NULL, '["vendor"]', 2680, 2697, NULL,
   '[{"area": 12, "faction": "Alliance", "npc": 1}, {"area": 14, "faction": "Horde", "npc": 2}]', 'whatstraining@59763c2'),
  (185, 3102, 50, 'Journeyman', 0, 500, '["trainer"]', NULL, NULL, NULL, NULL, 'whatstraining@59763c2'),
  (185, 3413, 125, 'Expert', 0, NULL, '["vendor"]', NULL, 16072, NULL, '[{"npc": 1, "faction": "Alliance"}]', 'whatstraining@59763c2'),
  (185, 18260, 225, 'Artisan', 35, NULL, '["quest"]', NULL, NULL, '[{"id": 6610, "area": 440, "level": 35}]', NULL,
   'whatstraining@59763c2');
"""


class Training(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp(prefix="wowf_prof_tr_"))
        cls.db = cls.dir / "a.sqlite"
        con = sqlite3.connect(cls.db)
        con.executescript(SCHEMA)
        con.commit()
        con.close()
        cls.old = cls.dir / "old.sqlite"                               # profession_spells 가 없는 예전 DB
        con = sqlite3.connect(cls.old)
        con.executescript(SCHEMA.replace("CREATE TABLE profession_spells", "CREATE TABLE _x").replace(
            "INSERT INTO profession_spells", "INSERT INTO _x"))
        con.commit()
        con.close()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def call(self, name, args, db=None, **kw):
        r = LM.LocalServer(db or self.db, **kw).handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                                        "params": {"name": name, "arguments": args}})["result"]
        t = r["content"][0]["text"]
        return r["isError"], (t if r["isError"] else json.loads(t))

    def test_catalog_trainer_ranks(self):
        err, d = self.call("local_catalog", {"kind": "trainer", "profession": "요리"}, faction="Alliance")
        self.assertFalse(err)
        rk = {x["rank"]: x for x in d["training_ranks"]}
        self.assertEqual([x["rank_ko"] for x in d["training_ranks"]], ["수습", "숙련", "전문"])
        self.assertEqual([x["rank_en"] for x in d["training_ranks"]], ["수습(Journeyman)", "숙련(Expert)", "전문(Artisan)"])
        self.assertEqual((rk["Journeyman"]["cost_text"], rk["Journeyman"]["required_skill"]), (LM._money_ko(500), 50))
        self.assertEqual(rk["Expert"]["teach_item"]["id"], 16072)                    # 숙련(Expert) 요리는 책으로
        self.assertNotIn("cost_text", rk["Expert"])
        self.assertEqual(rk["Artisan"]["quests"][0]["id"], 6610)
        self.assertIn("미검증", d["training_note"])
        self.assertIn("초급(Apprentice) 단계 비용은 원천에 없다", d["training_note"])
        self.assertIn("숙련=Expert", d["training_note"])

    def test_rank_names_match_client(self):
        self.assertEqual(LM.LocalServer.RANK_KO, {"Apprentice": "초급", "Journeyman": "수습", "Expert": "숙련",
                                                  "Artisan": "전문", "Master": "대가"})
        err, d = self.call("local_recipe", {"profession": "요리"})
        self.assertFalse(err)
        ex = next(x for x in d["training_ranks"] if x["rank"] == "Expert")
        self.assertEqual((ex["rank_ko"], ex["rank_en"], ex["required_skill"]), ("숙련", "숙련(Expert)", 125))
        self.assertNotIn("전문가", json.dumps(d, ensure_ascii=False).replace("전문가 ", ""))

    def test_catalog_trainer_profession_names(self):
        for q, want in (("요리", "Cooking"), ("가죽", "Leatherworking"), ("가죽세공", "Leatherworking"), ("기공", "Engineering"),
                        ("Leatherworking", "Leatherworking")):
            err, d = self.call("local_catalog", {"kind": "trainer", "profession": q})
            self.assertFalse(err, q)
            self.assertEqual(d["trainer_of"], want, q)                             # local_recipe 처럼 별칭·부분 이름(방어구 기술 '가죽' 아님)

    def test_recipe_learn_and_faction(self):
        err, d = self.call("local_recipe", {"name": "구운 멧돼지 고기"})
        self.assertEqual((d["learn"]["cost_copper"], d["learn"]["sources"], d["learn"]["required_skill"]), (50, ["trainer"], 1))
        err, d = self.call("local_recipe", {"name": "양념 늑대 꼬치"}, faction="Horde")
        self.assertEqual([v["npc"] for v in d["learn"]["vendors"]], [2])                # 반대 진영 판매 NPC 는 뺀다
        self.assertEqual(d["learn"]["vendors"][0]["name_ko"], "호드 요리 상인")
        self.assertEqual(d["learn"]["teach_item"]["id"], 2697)
        err, d = self.call("local_recipe", {"name": "양념 늑대 꼬치"})
        self.assertEqual(sorted(v["npc"] for v in d["learn"]["vendors"]), [1, 2])       # 진영 모름: 둘 다

    def test_recipe_list_ranks(self):
        err, d = self.call("local_recipe", {"profession": "요리"})
        self.assertEqual(len(d["training_ranks"]), 3)
        self.assertEqual(d["count"], 2)

    def test_old_db_without_table(self):
        err, d = self.call("local_recipe", {"name": "구운 멧돼지 고기"}, db=self.old)
        self.assertFalse(err)
        self.assertNotIn("learn", d)
        err, d = self.call("local_catalog", {"kind": "trainer", "profession": "요리"}, db=self.old)
        self.assertFalse(err)
        self.assertNotIn("training_ranks", d)


if __name__ == "__main__":
    unittest.main()
