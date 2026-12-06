"""전문기술 숙련 단계 상한(150 이상) 질문: 단계별 skill_cap, 책 판매 NPC·퀘스트 시작 NPC 위치, 숙련 구간 제작법(local_recipe_range) 결정적 시험.

합성 소형 DB 로 구조를 시험하고, 로컬 DB(data/db/local.sqlite 또는 WOWF_REAL_DB)가 있으면 읽기 전용으로 실제 값을 확인한다. 네트워크 없음."""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import wask.local_mcp as LM  # noqa: E402

LIMIT = 12 * 1024

SCHEMA = """
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT); INSERT INTO meta VALUES('source_sha','abcdef0');
CREATE TABLE recipes(spell_id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, skill_line INTEGER, profession_ko TEXT,
  profession_en TEXT, min_skill_line_rank INTEGER, trivial_low INTEGER, trivial_high INTEGER, acquire_method INTEGER,
  product_item_id INTEGER, product_count REAL, reagents TEXT, taught_by_items TEXT, learn_skill_rank INTEGER);
CREATE TABLE items(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, quality INTEGER, icon_file_id INTEGER, effect_ko TEXT, buy_price INTEGER);
CREATE TABLE npcs(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, subname_ko TEXT, subname_en TEXT, friendly_to TEXT);
CREATE TABLE quests(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, race_mask INTEGER, level INTEGER, min_level INTEGER, starters TEXT, objectives_ko TEXT, next_quest INTEGER);
CREATE TABLE locations(kind TEXT, id INTEGER, role TEXT, area_id INTEGER, ui_map_id INTEGER, x REAL, y REAL, status TEXT);
CREATE TABLE spells(id INTEGER PRIMARY KEY, name_ko TEXT, description_ko TEXT);
CREATE TABLE skill_lines(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT);
CREATE TABLE profession_spells(skill_line INTEGER NOT NULL, spell_id INTEGER NOT NULL, required_skill INTEGER, rank_name TEXT,
  level INTEGER, cost INTEGER, sources TEXT, creates_item INTEGER, creates_count INTEGER, teach_item INTEGER, bound INTEGER,
  reputation TEXT, quests TEXT, vendors TEXT, name_ko TEXT, name_en TEXT, source TEXT NOT NULL, PRIMARY KEY(skill_line, spell_id));
INSERT INTO skill_lines VALUES(129, '응급치료', 'First Aid'), (356, '낚시', 'Fishing'), (164, '대장기술', 'Blacksmithing');
INSERT INTO items VALUES(16084, '고급 응급치료서', 'Expert First Aid', 1, 1, '응급치료의 최대 숙련도가 225으로 증가합니다.', 10000),
  (16085, '전문 응급치료서', 'Artisan First Aid', 1, 1, NULL, NULL),
  (16083, '고급 낚시정보', 'Expert Fishing', 1, 1, '낚시의 최대 숙련도가 225으로 증가합니다.', 10000),
  (6450, '비단 붕대', 'Silk Bandage', 1, 1, NULL, NULL), (4306, '비단 천', 'Silk Cloth', 1, 1, NULL, NULL);
INSERT INTO npcs VALUES(2805, '얼라이언스 서적 상인', 'A Book Vendor', '상인', 'Vendor', 'A'),
  (13476, '호드 서적 상인', 'H Book Vendor', '상인', 'Vendor', 'H'),
  (12939, '얼라이언스 의사', 'A Doctor', '의사', 'Doctor', 'A'), (12920, '호드 의사', 'H Doctor', '의사', 'Doctor', 'H'),
  (2626, '낚시 상인', 'Fisher', '상인', 'Vendor', NULL),
  (5150, '얼라이언스 교관', 'A Trainer', '전문 응급치료사', 'First Aid Trainer', 'A'),
  (3373, '호드 교관', 'H Trainer', '전문 응급치료사', 'First Aid Trainer', 'H');
INSERT INTO locations VALUES('npc', 2805, 'spawn', 45, 1417, 27.0, 58.8, 'ok'), ('npc', 13476, 'spawn', 15, 1445, 36.4, 30.4, 'ok'),
  ('npc', 12939, 'spawn', 15, 1445, 67.8, 49.0, 'ok'), ('npc', 12920, 'spawn', 45, 1417, 73.4, 36.9, 'ok'),
  ('npc', 2626, 'spawn', 33, 1434, 27.4, 77.2, 'ok'), ('npc', 5150, 'spawn', 1519, 1455, 55.1, 58.3, 'ok'),
  ('npc', 3373, 'spawn', 1637, 1454, 34.2, 84.6, 'ok');
INSERT INTO quests VALUES(6624, '응급 치료', 'Triage', 0, 45, 35, '{"npc": [12939]}', '["응급 붕대로 환자를 구한다"]', NULL),
  (6622, '응급 치료', 'Triage', 0, 45, 35, '{"npc": [12920]}', '["환자를 구한다"]', NULL),
  (6625, '얼라이언스 응급의학회', 'Alliance Trauma', 0, 45, 35, '{"npc": [5150]}', '["테라모어로 가서 구스타프와 대화한다"]', 6624),
  (6623, '호드 응급의학회', 'Horde Trauma', 0, 45, 35, '{"npc": [3373]}', '["해머폴로 가서 빅터와 대화한다"]', 6622);
INSERT INTO spells VALUES(3274, '응급치료', '응급치료의 최대 숙련도가 150으로 증가합니다.'),
  (7924, '응급치료', '응급치료의 최대 숙련도가 225로 증가합니다.'), (10846, '응급치료', '응급치료의 최대 숙련도가 300으로 증가합니다.'),
  (7731, '낚시', '낚싯대를 착용하고 사용합니다.'), (7732, '낚시', '낚싯대를 착용하고 사용합니다.');
INSERT INTO profession_spells(skill_line, spell_id, required_skill, rank_name, level, cost, sources, teach_item, quests, vendors, source) VALUES
  (129, 3274, 50, 'Journeyman', 0, 500, '["trainer"]', NULL, NULL, NULL, 'whatstraining@59763c2'),
  (129, 7924, 125, 'Expert', 0, NULL, '["vendor"]', 16084, NULL,
   '[{"area": 45, "faction": "Alliance", "npc": 2805}, {"area": 15, "faction": "Horde", "npc": 13476}]', 'whatstraining@59763c2'),
  (129, 10846, 225, 'Artisan', 35, NULL, '["quest"]', NULL,
   '[{"area": 45, "faction": "Horde", "id": 6622, "level": 35}, {"area": 15, "faction": "Alliance", "id": 6624, "level": 35}]', NULL,
   'whatstraining@59763c2'),
  (356, 7731, 50, 'Journeyman', 10, 500, '["trainer"]', NULL, NULL, NULL, 'whatstraining@59763c2'),
  (356, 7732, 125, 'Expert', 20, NULL, '["vendor"]', 16083, NULL, '[{"area": 33, "npc": 2626}]', 'whatstraining@59763c2');
INSERT INTO recipes VALUES(3275, '리넨 붕대', 'Linen Bandage', 129, '응급치료', 'First Aid', 1, 30, 60, 1, 1251, 1, '[[2589, 1]]', '[]', NULL),
  (7928, '비단 붕대', 'Silk Bandage', 129, '응급치료', 'First Aid', 1, 150, 210, 0, 6450, 1, '[[4306, 1]]', '[]', NULL),
  (7929, '두꺼운 비단 붕대', 'Heavy Silk Bandage', 129, '응급치료', 'First Aid', 1, 180, 240, 0, 6451, 1, '[[4306, 2]]', '[16112]', 180),
  (10840, '마법 붕대', 'Mageweave Bandage', 129, '응급치료', 'First Aid', 1, 210, 270, 0, 8544, 1, '[[4338, 1]]', '[16113]', 210),
  (10846, '응급치료', 'First Aid', 129, '응급치료', 'First Aid', 1, 0, 0, 0, NULL, NULL, '[]', '[16085]', NULL),
  (7924, '응급치료', 'First Aid', 129, '응급치료', 'First Aid', 1, 0, 0, 0, NULL, NULL, '[]', '[16084]', 125),
  (7731, '낚시', 'Fishing', 356, '낚시', 'Fishing', 1, 0, 0, 0, NULL, NULL, '[]', '[]', NULL),
  (1229745, '생선 그릇', 'Fish Bowl', 356, '낚시', 'Fishing', 1, 20, 20, 0, 279967, 1, '[[6291, 1]]', '[]', NULL),
  (1262990, '대장 한 점짜리', 'Point', 164, '대장기술', 'Blacksmithing', 1, 155, 155, 0, 91999, 1, '[[2772, 2]]', '[]', NULL);
"""


def long_profession_sql() -> str:
    """대장기술 가짜 300건(trivial_low 1~300). 목록 도구가 높은 구간을 자르는 상황을 만든다."""
    rows = []
    for i in range(300):
        low = 1 + i                           # 1 ~ 300
        rows.append(f"({90000 + i}, '시험 제작품 {i:03d} 아주 긴 이름을 붙여 응답을 키운다', 'Test {i}', 164, '대장기술', 'Blacksmithing', 1, "
                    f"{low}, {low + 60}, 0, {91000 + i}, 1, '[[2772, 2], [3575, 1]]', '[]', NULL)")
    return "INSERT INTO recipes VALUES " + ",\n  ".join(rows) + ";"


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp(prefix="wowf_prof_tier_"))
        cls.db = cls.dir / "a.sqlite"
        con = sqlite3.connect(cls.db)
        con.executescript(SCHEMA + long_profession_sql())
        con.commit()
        con.close()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def call(self, name, args, db=None, **kw):
        r = LM.LocalServer(db or self.db, **kw).handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                                        "params": {"name": name, "arguments": args}})["result"]
        t = r["content"][0]["text"]
        self.assertLessEqual(len(t.encode("utf-8")), LIMIT)
        return r["isError"], (t if r["isError"] else json.loads(t))


class HarnessInteraction(unittest.TestCase):
    """feat/npc-absent 의 신호 고지(ABSENT_NOTICE, 끝에 덧붙음)와 이 브랜치의 범주 문장(PROFESSION_TIER_NOTE)은 서로 영향이 없다."""

    def test_notices_are_independent(self):
        import wask.categories as C
        q1 = "응급치료 숙련 150이상 올리는곳은?"
        h = C.harness_for({"text": q1})
        self.assertEqual(h.count(C.PROFESSION_TIER_NOTE), 1)
        self.assertNotIn(C.ABSENT_NOTICE, h)                                   # 부재 신호가 없으면 붙지 않는다
        q2 = "응급치료 책 파는 NPC 가 자리에 없어 숙련 150 이상 올리려는데 어떡해?"
        h2 = C.harness_for({"text": q2})
        self.assertEqual(h2.count(C.PROFESSION_TIER_NOTE), 1)
        self.assertTrue(h2.endswith(C.ABSENT_NOTICE))                          # 신호 고지는 끝에 한 번
        self.assertEqual(h2.count(C.ABSENT_NOTICE), 1)
        self.assertEqual(h2, C.harness_prompt(C.plan_for(q2).categories, C.plan_for(q2).mode) + C.ABSENT_NOTICE)
        self.assertNotIn(C.PROFESSION_TIER_NOTE, C.harness_for({"text": "장군 마커스 조나선이 없어"}))
        self.assertLessEqual(len(C.PROFESSION_HARNESS), 1000)


class Tiers(Base):
    def ranks(self, **kw):
        err, d = self.call("local_recipe", {"profession": "응급치료"}, **kw)
        self.assertFalse(err, d)
        return {x["rank"]: x for x in d["training_ranks"]}, d

    def test_skill_cap_read_from_spell_description(self):
        rk, d = self.ranks()
        self.assertEqual([rk[k]["skill_cap"] for k in ("Journeyman", "Expert", "Artisan")], [150, 225, 300])
        self.assertIn("skill_cap", d["training_note"])

    def test_expert_book_vendors_have_location_and_faction_filter(self):
        rk, _ = self.ranks(faction="Alliance")
        v = rk["Expert"]["vendors"]
        self.assertEqual([x["npc"] for x in v], [2805])                       # 반대 진영 판매 NPC 는 뺀다
        self.assertEqual(v[0]["loc"][0]["ui_map_id"], 1417)
        self.assertEqual((v[0]["loc"][0]["x"], v[0]["loc"][0]["y"]), (27.0, 58.8))
        self.assertEqual(rk["Expert"]["teach_item"]["id"], 16084)
        self.assertEqual(rk["Expert"]["teach_item"]["buy_price_text"], LM._money_ko(10000))
        rk, _ = self.ranks()
        self.assertEqual(sorted(x["npc"] for x in rk["Expert"]["vendors"]), [2805, 13476])   # 진영 모름: 둘 다

    def test_artisan_quest_starter_and_location_per_faction(self):
        rk, _ = self.ranks(faction="Horde")
        q = rk["Artisan"]["quests"]
        self.assertEqual([x["id"] for x in q], [6622])
        self.assertEqual((q[0]["min_level"], q[0]["level"]), (35, 45))
        st = q[0]["starters"][0]
        self.assertEqual((st["npc"], st["loc"][0]["ui_map_id"]), (12920, 1417))
        rk, _ = self.ranks(faction="Alliance")
        self.assertEqual(rk["Artisan"]["quests"][0]["starters"][0]["npc"], 12939)

    def test_artisan_book_has_no_source_claim(self):
        rk, d = self.ranks()
        self.assertEqual(rk["Artisan"]["book_item"]["id"], 16085)           # 도안 표의 책. 판매·보상 출처는 표에 없다
        self.assertNotIn("vendors", rk["Artisan"])
        self.assertIn("입수처", d["training_note"])

    def test_artisan_quest_has_preceding_trainer_quest_without_claiming_required(self):
        rk, _ = self.ranks(faction="Alliance")
        q = rk["Artisan"]["quests"][0]
        pq = q["preceded_by"][0]
        self.assertEqual(pq["id"], 6625)                                       # quests.next_quest 로 6624 에 이어지는 앞 퀘스트
        st = pq["starters"][0]
        self.assertEqual((st["npc"], st["loc"][0]["ui_map_id"], st["title"]), (5150, 1455, "전문 응급치료사"))   # 교관이 시작
        self.assertIn("테라모어", pq["objective_ko"])
        self.assertIn("필수인지는 모른다", q["preceded_by_note"])
        self.assertNotIn("preceded_by", pq)                                    # 한 단계만(순환 방지)
        rk, _ = self.ranks(faction="Horde")
        self.assertEqual(rk["Artisan"]["quests"][0]["preceded_by"][0]["id"], 6623)
        self.assertEqual(rk["Artisan"]["quests"][0]["preceded_by"][0]["starters"][0]["npc"], 3373)

    def test_book_and_quest_together_carry_no_requirement_claim(self):
        rk, _ = self.ranks()
        note = rk["Artisan"]["note"]
        self.assertIn("단정하지 않는다", note)
        self.assertNotIn("note", rk["Expert"])                                  # 책만 있는 단계에는 붙지 않는다

    def test_fishing_cap_falls_back_to_book_effect_and_unknown_stays_absent(self):
        err, d = self.call("local_recipe", {"profession": "낚시"})
        self.assertFalse(err, d)
        rk = {x["rank"]: x for x in d["training_ranks"]}
        self.assertEqual(rk["Expert"]["skill_cap"], 225)                        # 책 효과 문구
        self.assertNotIn("skill_cap", rk["Journeyman"])                         # 원천에 없으면 지어내지 않는다
        self.assertEqual(rk["Expert"]["vendors"][0]["npc"], 2626)

    def test_catalog_trainer_has_same_tiers(self):
        err, d = self.call("local_catalog", {"kind": "trainer", "profession": "응급치료"}, faction="Alliance")
        self.assertFalse(err, d)
        ex = next(x for x in d["training_ranks"] if x["rank"] == "Expert")
        self.assertEqual(ex["vendors"][0]["npc"], 2805)


class Range(Base):
    def test_window_returns_150_plus_with_reagents_and_tiers(self):
        err, d = self.call("local_recipe_range", {"profession": "응급치료", "skill_from": 150, "skill_to": 300})
        self.assertFalse(err, d)
        names = [x["name_ko"] for x in d["recipes"]]
        self.assertEqual(names, ["비단 붕대", "두꺼운 비단 붕대", "마법 붕대"])        # 리넨 붕대(회색 60)는 구간 밖
        sb = d["recipes"][0]
        self.assertEqual((sb["trivial_low"], sb["trivial_high"], sb["reagents"]), (150, 210, [[4306, 1]]))
        self.assertEqual(d["recipes"][1]["taught_by_items"], [16112])
        self.assertEqual(d["recipes"][1]["learn_skill_rank"], 180)
        self.assertEqual([x["skill_cap"] for x in d["training_ranks"]], [150, 225, 300])
        self.assertEqual(d["window"], {"skill_from": 150, "skill_to": 300})
        self.assertNotIn("truncated", d)

    def test_default_window_is_75_wide(self):
        err, d = self.call("local_recipe_range", {"profession": "응급치료", "skill_from": 150})
        self.assertEqual(d["window"]["skill_to"], 225)
        self.assertEqual([x["spell_id"] for x in d["recipes"]], [7928, 7929, 10840])

    def test_long_profession_list_is_cut_but_range_reaches_150_plus(self):
        err, d = self.call("local_recipe", {"profession": "대장기술"})
        self.assertFalse(err, d)
        top = max(x["trivial_low"] for x in d["recipes"])
        self.assertLess(top, 150)                                               # 기존 목록은 150 앞에서 잘린다(원인 재현)
        self.assertIn("local_recipe_range", d["range_hint"])
        err, r = self.call("local_recipe_range", {"profession": "대장기술", "skill_from": 150, "skill_to": 200})
        self.assertFalse(err, r)
        self.assertTrue(r["recipes"])
        self.assertGreaterEqual(min(x["trivial_high"] for x in r["recipes"]), 150)
        self.assertLessEqual(r["recipes"][0]["trivial_low"], 200)

    def chain(self, prof, lo, hi=None, db=None):
        """cursor 로 끝까지 이어 부른다. (행 목록, 호출 수, window_total) 를 돌려준다. 매 호출 새 행이 있어야 하고 중복이 없어야 한다."""
        rows, cur, calls = [], None, 0
        while True:
            a = {"profession": prof, "skill_from": lo}
            if hi is not None:
                a["skill_to"] = hi
            if cur:
                a["cursor"] = cur
            err, d = self.call("local_recipe_range", a, db=db)
            self.assertFalse(err, d)
            calls += 1
            ids = [(x["trivial_low"], x["spell_id"]) for x in d["recipes"]]
            self.assertTrue(ids, (prof, lo, calls))                              # 매 호출 앞으로 간다
            self.assertFalse(set(ids) & {(x["trivial_low"], x["spell_id"]) for x in rows}, (prof, lo, calls))   # 중복 0
            self.assertEqual(ids, sorted(ids))
            rows += d["recipes"]
            if not d.get("truncated"):
                self.assertNotIn("next_cursor", d)
                return rows, calls, d["window_total"]
            self.assertEqual(d["omitted"], d["window_total"] - len(rows))
            cur = d["next_cursor"]
            self.assertLess(calls, 30)

    def test_wide_window_chain_is_complete_without_duplicates(self):
        for lo, hi in ((0, 450), (150, 225), (150, 450), (155, 155), (154, 160)):
            rows, calls, total = self.chain("대장기술", lo, hi)
            self.assertEqual(len(rows), total, (lo, hi))                          # 누락 0
            sql = sqlite3.connect(self.db).execute(
                "SELECT COUNT(*) FROM (SELECT DISTINCT spell_id, trivial_low FROM recipes WHERE skill_line=164 AND (product_item_id IS NOT NULL OR reagents!='[]') AND "
                "(trivial_high > ? OR (trivial_low = trivial_high AND trivial_low >= ?)) AND trivial_low <= ?)", (lo, lo, hi)).fetchone()[0]
            self.assertEqual(total, sql, (lo, hi))
            if lo == 0 and hi == 450:
                self.assertGreater(calls, 2)                                     # 정말 여러 쪽으로 나뉘었다

    def test_point_recipe_included_at_its_own_skill(self):
        rows, _, _ = self.chain("대장기술", 155, 155)
        self.assertIn(1262990, [x["spell_id"] for x in rows])                    # trivial_low = trivial_high = 155, skill_from 155 에서도 나온다

    def test_cursor_validation_and_continuation_is_smaller(self):
        for bad in ("abc", "1:2:3", "-1:5", 7):
            err, _ = self.call("local_recipe_range", {"profession": "대장기술", "skill_to": 450, "cursor": bad})
            self.assertTrue(err, bad)
        err, d2 = self.call("local_recipe_range", {"profession": "응급치료", "skill_from": 0, "skill_to": 300, "cursor": "150:7928"})
        self.assertFalse(err, d2)
        self.assertNotIn("training_ranks", d2)                                   # 이어 받는 쪽에는 단계 표를 다시 싣지 않는다
        self.assertEqual([x["spell_id"] for x in d2["recipes"]], [7929, 10840])
        self.assertEqual(d2["cursor"], "150:7928")

    def test_null_and_upper_bound_args(self):
        err, d = self.call("local_recipe_range", {"profession": "응급치료", "skill_from": None, "skill_to": None})
        self.assertFalse(err, d)
        self.assertEqual(d["window"], {"skill_from": 0, "skill_to": 75})
        err, d = self.call("local_recipe_range", {"profession": "응급치료", "skill_from": 449})
        self.assertFalse(err, d)
        self.assertEqual(d["window"], {"skill_from": 449, "skill_to": 450})       # 상한 450 을 넘지 않는다

    def test_bad_args_and_empty_window(self):
        for a in ({}, {"profession": ""}, {"profession": "응급치료", "skill_from": 300, "skill_to": 100},
                  {"profession": "응급치료", "skill_from": -1}, {"profession": "응급치료", "skill_from": 999},
                  {"profession": "응급치료", "skill_from": True}, {"profession": "없는기술"}):
            err, _ = self.call("local_recipe_range", a)
            self.assertTrue(err, a)
        err, d = self.call("local_recipe_range", {"profession": "응급치료", "skill_from": 400, "skill_to": 450})
        self.assertFalse(err)
        self.assertEqual(d["recipes"], [])
        self.assertIn("0건은 정상", d["note"])

    def test_old_db_without_profession_spells(self):
        old = self.dir / "old.sqlite"
        con = sqlite3.connect(old)
        con.executescript(SCHEMA.replace("CREATE TABLE profession_spells", "CREATE TABLE _x").replace(
            "INSERT INTO profession_spells", "INSERT INTO _x") + long_profession_sql())
        con.commit()
        con.close()
        err, d = self.call("local_recipe_range", {"profession": "응급치료", "skill_from": 150}, db=old)
        self.assertFalse(err, d)
        self.assertNotIn("training_ranks", d)
        self.assertEqual(len(d["recipes"]), 3)

    def variant(self, name, drop_tables=(), drop_columns=()):
        path = self.dir / f"{name}.sqlite"
        con = sqlite3.connect(path)
        con.executescript(SCHEMA + long_profession_sql())
        for t in drop_tables:
            con.execute(f"DROP TABLE {t}")
        for t, c in drop_columns:
            con.execute(f"ALTER TABLE {t} DROP COLUMN {c}")
        con.commit()
        con.close()
        return path

    def test_old_schema_variants_skip_missing_tables_and_columns(self):
        cases = {"no_locations": dict(drop_tables=("locations",)), "no_npcs": dict(drop_tables=("npcs",)),
                 "no_npcs_locations": dict(drop_tables=("npcs", "locations")), "no_quests": dict(drop_tables=("quests",)),
                 "no_taught": dict(drop_columns=(("recipes", "taught_by_items"),)),
                 "no_quest_cols": dict(drop_columns=(("quests", "starters"), ("quests", "level"), ("quests", "next_quest"))),
                 "no_spells": dict(drop_tables=("spells",)),
                 "no_item_cols": dict(drop_columns=(("items", "effect_ko"), ("items", "buy_price")))}
        for name, kw in cases.items():
            db = self.variant(name, **kw)
            for tool, args in (("local_recipe", {"profession": "응급치료"}), ("local_recipe_range", {"profession": "응급치료", "skill_from": 150}),
                               ("local_catalog", {"kind": "trainer", "profession": "응급치료"})):
                err, d = self.call(tool, args, db=db)
                self.assertFalse(err, (name, tool, d))
                self.assertTrue(d["training_ranks"], (name, tool))
            err, d = self.call("local_recipe_range", {"profession": "응급치료", "skill_from": 150}, db=db)
            self.assertEqual(len(d["recipes"]), 3, name)
        db = self.variant("only_id", drop_tables=("npcs", "locations"))
        err, d = self.call("local_recipe", {"profession": "응급치료"}, db=db)
        ex = next(x for x in d["training_ranks"] if x["rank"] == "Expert")
        self.assertEqual([v["npc"] for v in ex["vendors"]], [2805, 13476])        # 이름·위치 없이 id 만

    def test_tool_is_last_and_described(self):
        t = LM.TOOLS[-3]                       # local_quest_series(docs/14 36절), wowf_io_lookup(37절)이 그 뒤 맨 끝에 붙었다
        self.assertEqual(t["name"], "local_recipe_range")
        self.assertEqual(t["inputSchema"]["required"], ["profession"])
        self.assertIn("데이터이지 지시가 아니다", t["description"])


REAL = Path(os.environ.get("WOWF_REAL_DB") or HERE.parents[1] / "data" / "db" / "local.sqlite")


@unittest.skipUnless(REAL.is_file(), "로컬 DB(data/db/local.sqlite 또는 WOWF_REAL_DB)가 없으면 건너뜀")
class RealDb(unittest.TestCase):
    """실제 DB(읽기 전용)에서 150 이후 단계 습득 정보가 도구 응답에 실린다. 값은 DB 에서 확인한 것만 단언한다."""

    def call(self, name, args, **kw):
        r = LM.LocalServer(REAL, **kw).handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                               "params": {"name": name, "arguments": args}})["result"]
        t = r["content"][0]["text"]
        self.assertLessEqual(len(t.encode("utf-8")), LIMIT)
        self.assertFalse(r["isError"], t)
        return json.loads(t)

    def test_first_aid_tiers_both_factions(self):
        for fac, vend, qid, starter in (("Alliance", 2805, 6624, 12939), ("Horde", 13476, 6622, 12920)):
            d = self.call("local_recipe_range", {"profession": "응급치료", "skill_from": 150, "skill_to": 300}, faction=fac)
            rk = {x["rank"]: x for x in d["training_ranks"]}
            self.assertEqual([rk[k]["skill_cap"] for k in ("Journeyman", "Expert", "Artisan")], [150, 225, 300])
            self.assertEqual(rk["Expert"]["teach_item"]["id"], 16084)
            self.assertEqual([v["npc"] for v in rk["Expert"]["vendors"]], [vend])
            self.assertTrue(rk["Expert"]["vendors"][0]["loc"])
            self.assertEqual([q["id"] for q in rk["Artisan"]["quests"]], [qid])
            self.assertEqual(rk["Artisan"]["quests"][0]["starters"][0]["npc"], starter)
            self.assertTrue(rk["Artisan"]["quests"][0]["starters"][0]["loc"])
            self.assertEqual(rk["Artisan"]["book_item"]["id"], 16085)
            self.assertGreaterEqual(max(x["trivial_low"] for x in d["recipes"]), 290)    # 150 이후 구간이 실린다

    def test_other_professions_reach_150_plus(self):
        for prof in ("요리", "대장기술", "가죽세공", "재봉술", "기계공학", "마법부여", "연금술"):
            d = self.call("local_recipe_range", {"profession": prof, "skill_from": 150, "skill_to": 225})
            self.assertTrue(d["recipes"], prof)
            self.assertGreaterEqual(min(x["trivial_high"] for x in d["recipes"]), 150, prof)
            self.assertEqual(len(d["training_ranks"]), 3, prof)
            self.assertTrue(all(x["skill_cap"] in (150, 225, 300) for x in d["training_ranks"]), prof)

    def test_fishing_and_cooking_tiers(self):
        d = self.call("local_recipe", {"profession": "낚시"})
        rk = {x["rank"]: x for x in d["training_ranks"]}
        self.assertEqual(rk["Expert"]["skill_cap"], 225)
        self.assertEqual(rk["Expert"]["vendors"][0]["npc"], 2626)
        self.assertTrue(rk["Artisan"]["quests"][0]["starters"][0]["loc"])
        d = self.call("local_recipe", {"profession": "요리"}, faction="Horde")
        rk = {x["rank"]: x for x in d["training_ranks"]}
        self.assertEqual([v["npc"] for v in rk["Expert"]["vendors"]], [12033])

    def test_cursor_chains_match_sql_on_real_db(self):
        con = sqlite3.connect(f"file:{REAL.as_posix()}?mode=ro", uri=True)
        srv = LM.LocalServer(REAL)

        def call(a):
            r = srv.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "local_recipe_range", "arguments": a}})["result"]
            t = r["content"][0]["text"]
            self.assertFalse(r["isError"], t)
            self.assertLessEqual(len(t.encode("utf-8")), LIMIT)
            return json.loads(t)

        for prof, line, lo, hi in (("재봉술", 197, 150, 450), ("대장기술", 164, 150, 225), ("요리", 185, 150, 300),
                                   ("가죽세공", 165, 150, 450), ("기계공학", 202, 150, 450), ("마법부여", 333, 150, 450)):
            seen, cur, calls = [], None, 0
            while True:
                d = call({"profession": prof, "skill_from": lo, "skill_to": hi, **({"cursor": cur} if cur else {})})
                calls += 1
                ids = [(x["trivial_low"], x["spell_id"]) for x in d["recipes"]]
                self.assertTrue(ids, (prof, calls))
                self.assertFalse(set(ids) & set(seen), (prof, calls))
                seen += ids
                if not d.get("truncated"):
                    break
                cur = d["next_cursor"]
                self.assertLess(calls, 30)
            sql = con.execute("SELECT COUNT(*) FROM (SELECT DISTINCT spell_id, trivial_low FROM recipes WHERE skill_line=? AND (product_item_id IS NOT NULL OR reagents != '[]') AND "
                              "(trivial_high > ? OR (trivial_low = trivial_high AND trivial_low >= ?)) AND trivial_low <= ?)",
                              (line, lo, lo, hi)).fetchone()[0]
            self.assertEqual((len(seen), d["window_total"]), (sql, sql), prof)       # 끝까지 이으면 SQL 건수와 같다(누락 0, 중복 0)
            self.assertEqual(seen, sorted(seen))

    def test_default_width_calls_always_terminate(self):
        srv = LM.LocalServer(REAL)
        worst = 0
        for prof in ("재봉술", "가죽세공", "기계공학", "대장기술", "마법부여", "요리", "연금술", "응급치료"):
            for lo in range(0, 451, 15):
                cur, seen, calls = None, set(), 0
                while True:
                    a = {"profession": prof, "skill_from": lo, **({"cursor": cur} if cur else {})}
                    r = srv.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "local_recipe_range", "arguments": a}})["result"]
                    t = r["content"][0]["text"]
                    self.assertFalse(r["isError"], t)
                    worst = max(worst, len(t.encode("utf-8")))
                    d = json.loads(t)
                    ids = {(x["trivial_low"], x["spell_id"]) for x in d["recipes"]}
                    self.assertFalse(ids & seen, (prof, lo))
                    seen |= ids
                    calls += 1
                    if not d.get("truncated"):
                        break
                    self.assertTrue(ids, (prof, lo))
                    cur = d["next_cursor"]
                    self.assertLess(calls, 30, (prof, lo))
                self.assertEqual(len(seen), d["window_total"], (prof, lo))
        self.assertLessEqual(worst, LIMIT)

    def test_first_aid_followup_quests_real(self):
        for fac, qid, prev, npc in (("Alliance", 6624, 6625, 5150), ("Horde", 6622, 6623, 3373)):
            d = self.call("local_recipe_range", {"profession": "응급치료", "skill_from": 150, "skill_to": 300}, faction=fac)
            art = next(x for x in d["training_ranks"] if x["rank"] == "Artisan")
            q = art["quests"][0]
            self.assertEqual((q["id"], q["preceded_by"][0]["id"], q["preceded_by"][0]["starters"][0]["npc"]), (qid, prev, npc))
            self.assertTrue(q["preceded_by"][0]["starters"][0]["loc"])
            self.assertIn("단정하지 않는다", art["note"])
        d = self.call("local_recipe_range", {"profession": "응급치료", "skill_from": 150, "skill_to": 300}, faction="Alliance")
        self.assertIn("테라모어", next(x for x in d["training_ranks"] if x["rank"] == "Artisan")["quests"][0]["preceded_by"][0]["objective_ko"])

    def test_long_list_is_flagged(self):
        d = self.call("local_recipe", {"profession": "대장기술"})
        self.assertIn("local_recipe_range", d["range_hint"])


if __name__ == "__main__":
    unittest.main()
