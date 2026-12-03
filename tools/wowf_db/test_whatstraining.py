"""What's Training(MIT) 포에버 교관 데이터 단계 시험. 작은 합성 Lua 만 쓴다(실제 파일·네트워크 없음)."""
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

import build as B  # noqa: E402
import overrides as OV  # noqa: E402
import validate as VD  # noqa: E402
import whatstraining as T  # noqa: E402

MAGE = """local _, wt = ...
local class = wt.forClass("MAGE")

class.spellsByLevel = {
	[1] = {{id = 1459, cost = 10}},
	[4] = {{id = 5504, cost = 100}, {id = 116, cost = 100}},
	[6] = {
		{id = 143, cost = 100, requiredIds = {133}}
	},
	[20] = {{id = 12051, cost = 2100, requiredTalentId = 99}, {id = 7301, cost = 2100, race = 1, faction = "Alliance"}},
}
"""
ROGUE = """local _, wt = ...
local class = wt.forClass("ROGUE")

local sap = {6770, 2070, 11297}

class.overriddenGroups = {sap}

class.spellsByLevel = {
	[1] = {{id = 1784, cost = 10}},
}
"""
QUEST = """local _, wt = ...

-- QuestSpells[<CLASS>][<spellId>] = list of {...}
local QuestSpells = {
    WARRIOR = {
        [71] = { -- Defensive Stance
            { races = {2, 6, 8}, level = 10, area = 17, quests = {1498} },
            { races = {95, 96}, level = 10, area = 16593, quests = {94003} },
        },
    },
    MAGE = {
        [5] = { { races = {1}, level = 20, areas = {12, 40}, quests = {1, 2} } },
    },
}

wt.QuestSpells = QuestSpells
"""

ALCHEMY = """local _, ns = ...
ns.Recipes = ns.Recipes or {}
ns.Recipes[171] = {
    { spell = 2329, skill = 15, creates = 2454, source = { "trainer" }, cost = 50 },
    { spell = 3101, skill = 50, rank = "Journeyman", source = { "trainer" }, cost = 500, level = 10 },
    { spell = 3230, skill = 50, creates = 2457, teach = 2553, source = { "drop" }, bound = false },
    { spell = 4508, skill = 50, creates = 4596, teach = 4597, source = { "quest", "trainer" }, cost = 10, bound = true, quests = { { id = 91920, area = 130, faction = "Horde", level = 10 } } },
    { spell = 6617, skill = 60, creates = 5631, teach = 5640, source = { "vendor" }, bound = false, vendors = { { npc = 1685, area = 38, faction = "Alliance" } } },
}
"""


def texts(recipes: bool = False):
    t = {p: "local _, wt = ...\nlocal class = wt.forClass(\"WARRIOR\")\nclass.spellsByLevel = {[1] = {{id = 6673, cost = 10}}}\n"
         for p in T.WT_CLASS_FILES}
    t["Classes/Camelot/Mage.lua"] = MAGE
    t["Classes/Camelot/Rogue.lua"] = ROGUE
    t[T.WT_QUEST] = QUEST
    if recipes:
        for path, (name, sl) in zip(T.WT_RECIPE_FILES, T.PROFESSIONS.items()):
            t[path] = ("local _, ns = ...\n" f"ns.Recipes[{sl}] = {{\n"
                       f"    {{ spell = {sl * 100}, skill = 1, source = {{ \"trainer\" }}, cost = 10 }},\n}}\n")
        t["Crafting/Recipes/Camelot/Alchemy.lua"] = ALCHEMY
    return t


class TestParse(unittest.TestCase):
    def test_class(self):
        tok, rows = T.parse_class(MAGE)
        self.assertEqual(tok, "MAGE")
        by = {r["spell_id"]: r for r in rows}
        self.assertEqual((by[1459]["level"], by[1459]["cost"]), (1, 10))
        self.assertEqual(json.loads(by[143]["required_ids"]), [133])
        self.assertEqual(by[12051]["required_talent_id"], 99)
        self.assertEqual((by[7301]["race"], by[7301]["faction"]), ("1", "Alliance"))
        self.assertEqual(len(rows), 6)

    def test_locals_outside_table_are_ignored(self):
        tok, rows = T.parse_class(ROGUE)                              # overriddenGroups(지역 변수 참조)는 읽지 않는다
        self.assertEqual((tok, [r["spell_id"] for r in rows]), ("ROGUE", [1784]))

    def test_errors(self):
        with self.assertRaises(T.TrainingError):
            T.parse_class("class.spellsByLevel = {}")               # forClass 없음
        with self.assertRaises(T.TrainingError):
            T.parse_class('local class = wt.forClass("MAGE")\nclass.spellsByLevel = {}\n')   # 빈 표

    def test_recipes(self):
        sl, rows = T.parse_recipes(ALCHEMY)
        self.assertEqual((sl, len(rows)), (171, 5))
        by = {r["spell_id"]: r for r in rows}
        self.assertEqual((by[3101]["rank_name"], by[3101]["required_skill"], by[3101]["cost"], by[3101]["level"]),
                         ("Journeyman", 50, 500, 10))
        self.assertEqual((by[2329]["creates_item"], json.loads(by[2329]["sources"])), (2454, ["trainer"]))
        self.assertEqual((by[3230]["teach_item"], by[3230]["bound"], by[3230]["cost"]), (2553, 0, None))
        self.assertEqual(json.loads(by[4508]["quests"])[0]["id"], 91920)
        self.assertEqual(json.loads(by[6617]["vendors"])[0]["npc"], 1685)
        with self.assertRaises(T.TrainingError):
            T.parse_recipes("ns.Recipes = {}")

    def test_quest_spells(self):
        q = T.parse_quest_spells(QUEST)
        self.assertEqual(len(q), 3)
        w = [r for r in q if r["class_token"] == "WARRIOR"]
        self.assertEqual((json.loads(w[1]["races"]), json.loads(w[1]["areas"]), json.loads(w[1]["quests"])),
                         ([95, 96], [16593], [94003]))
        m = [r for r in q if r["class_token"] == "MAGE"][0]
        self.assertEqual(json.loads(m["areas"]), [12, 40])


class TestApply(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="wowf_wt_"))
        self.db = self.dir / "local.sqlite"
        con = sqlite3.connect(self.db)
        con.executescript("CREATE TABLE spells(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, base_level INTEGER);"
                          "INSERT INTO spells VALUES(1459, '신비한 지능', 'Arcane Intellect', 1), (143, '화염구', 'Fireball', 8),"
                          " (5504, '물 창조', 'Conjure Water', 0);"
                          "CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);")
        con.commit()
        con.close()

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_apply_professions(self):
        rep = T.apply(self.db, texts(recipes=True), "a" * 40, log=lambda *a: None)
        self.assertEqual((rep["profession_spells"], rep["profession_ranks"], rep["per_profession"]["Alchemy"]), (5 + 11, 1, 5))
        con = sqlite3.connect(self.db)
        try:
            self.assertEqual(con.execute("SELECT skill_line, required_skill, rank_name, level, cost FROM profession_spells "
                                         "WHERE spell_id=3101").fetchone(), (171, 50, "Journeyman", 10, 500))
        finally:
            con.close()
        bad = texts(recipes=True)
        bad["Crafting/Recipes/Camelot/Cooking.lua"] = ALCHEMY                       # 파일과 SkillLine 이 다르면 실패
        with self.assertRaises(T.TrainingError):
            T.apply(self.db, bad, "a" * 40, log=lambda *a: None)

    def test_creates_cross_check(self):
        con = sqlite3.connect(self.db)
        con.executescript("CREATE TABLE recipes(spell_id INTEGER PRIMARY KEY, product_item_id INTEGER);"
                          "INSERT INTO recipes VALUES(2329, 2454), (6617, 9999), (3101, NULL);")
        con.commit()
        con.close()
        T.apply(self.db, texts(recipes=True), "a" * 40, log=lambda *a: None)
        con = sqlite3.connect(self.db)
        try:
            pol = OV.load_policy()
            pol["cross_checks"] = [c for c in pol["cross_checks"] if c["id"] == "profession_creates_vs_recipe_product"]
            pol["cross_checks"][0]["min_source_rows"] = 0
            r = VD.run(VD.Ctx(con), pol)[0][0]
            self.assertEqual((r["compared"], r["disagree"]), (2, 1))                  # 2329 같음, 6617 다름, 3101 은 비교 안 함
            self.assertEqual(r["examples"][0]["id"], 6617)
        finally:
            con.close()

    def test_old_lock_without_recipe_files(self):
        rep = T.apply(self.db, texts(), "a" * 40, log=lambda *a: None)              # 직업 파일 11개만: 전문기술 표 없이 통과
        self.assertNotIn("profession_spells", rep)

    def test_apply_and_validate(self):
        rep = T.apply(self.db, texts(), "a" * 40, log=lambda *a: None)
        # 합성 표본의 나머지 7파일은 모두 같은 WARRIOR 행이라 1행만 남고 6행은 중복으로 건너뛴다
        self.assertEqual((rep["trainer_spells"], rep["duplicates_skipped"], rep["quest_spells"], rep["spell_in_db"]),
                         (6 + 1 + 1, 6, 3, 3))
        rep2 = T.apply(self.db, texts(), "a" * 40, log=lambda *a: None)          # 다시 해도 같은 결과
        self.assertEqual(rep2["trainer_spells"], rep["trainer_spells"])
        con = sqlite3.connect(self.db)
        try:
            self.assertEqual(con.execute("SELECT name_ko, cost, source FROM trainer_spells WHERE spell_id=1459").fetchone(),
                             ("신비한 지능", 10, "whatstraining@aaaaaaa"))
            pol = OV.load_policy()
            for c in pol["cross_checks"]:
                c["min_source_rows"] = 0
            rep_, rows = VD.run(VD.Ctx(con), pol)
            r = {x["rule_id"]: x for x in rep_}["trainer_level_vs_spell_level"]
            # 1459(1=1) 같음, 143(교관 6 대 클라이언트 8) 다름, 5504(base 0) 비교 안 함
            self.assertEqual((r["compared"], r["disagree"], r["status"]), (2, 1, "warn"))
            self.assertEqual(r["examples"][0], {"id": 143, "field": "base_level", "stored": 8, "other": 6})
        finally:
            con.close()


class TestBuildWiring(unittest.TestCase):
    def test_skip_without_lock_or_cache(self):
        d = Path(tempfile.mkdtemp(prefix="wowf_wt_b_"))
        try:
            self.assertIn("skipped", B.apply_training({"sources": []}, d, d / "x.sqlite", log=lambda *a: None))
            lock = {"sources": [{"repo": T.WT_REPO, "sha": "f" * 40, "files": [{"path": p} for p in T.WT_FILES]}]}
            self.assertIn("skipped", B.apply_training(lock, d, d / "x.sqlite", log=lambda *a: None))
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_real_lock_pins_files(self):
        tr = B.training_source(B.load_lock())
        self.assertIsNotNone(tr)
        self.assertEqual(tr["sha"], T.WT_PIN)
        self.assertEqual([f["path"] for f in tr["files"]], T.WT_FILES)
        lic = (HERE / "licenses" / "WhatsTraining-MIT.txt").read_text(encoding="utf-8")
        self.assertIn("MIT License", lic)


if __name__ == "__main__":
    unittest.main()
