"""acquire(획득 방법 비교): 수집 목표 아이템의 드롭·제작·상점·경매장 거래 가능 여부 요약 시험. 합성 SQLite, 네트워크 없음.
가격·시세는 로컬에 없으므로 필드를 만들지 않는다(상점 구매가 price_text 는 상점 관측값이다)."""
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

# 아이템: 100 청동관형(귀속 없음, 제작, 상점, 드롭) / 101 퀘스트 아이템(귀속 4) / 102 획득 시 귀속 / 103 퀘스트 분류인데 귀속 0 /
# 104 귀속 모름(NULL) + 드롭만 / 105 착용 시 귀속 + 드롭만 / 106 목표 아님(장비)
ITEMS = [(100, "시험 청동관", "Test Tube", 0, 7, "[6229]", "[19019]", "[4453]"),
         (101, "시험 퀘스트 물건", "Test Quest Thing", 4, 12, "[6229]", "[]", "[]"),
         (102, "시험 영혼귀속", "Test BoP", 1, 7, "[6229]", "[]", "[]"),
         (103, "시험 퀘스트분류", "Test QClass", 0, 12, "[6229]", "[]", "[]"),
         (104, "시험 귀속모름", "Test Unknown", None, 7, "[6229]", "[]", "[]"),
         (105, "시험 착용귀속", "Test BoE", 2, 4, "[6229]", "[]", "[]"),
         (106, "시험 장비", "Test Gear", 0, 4, "[6229]", "[]", "[]"),
         (107, "시험 희귀 0.99", "Test Rare", 0, 7, "[6229]", "[]", "[]"),     # 최고 드롭 0.99%: rare
         (108, "시험 경계 1.00", "Test Edge", 0, 7, "[6229]", "[]", "[]"),     # 최고 드롭 1.00%: rare 아님
         (109, "시험 사용귀속", "Test BoU", 3, 7, "[6229]", "[]", "[]")]


def build_db(path: Path, objective=True, bonding=True) -> None:
    c = sqlite3.connect(path)
    c.executescript("""
    CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
    INSERT INTO meta VALUES('source_sha','abcdef0123');
    CREATE TABLE names_ko(kind TEXT, id INTEGER, name_ko TEXT, name_en TEXT, in_data INTEGER);
    CREATE TABLE quests(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, level INTEGER, min_level INTEGER, zone_id INTEGER,
      race_mask INTEGER, class_mask INTEGER, pre_quest_group TEXT, pre_quest_single TEXT, next_quest INTEGER, reward_items TEXT,
      objectives_ko TEXT, objectives_en TEXT, starters TEXT, enders TEXT);
    CREATE TABLE npcs(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, quest_starts TEXT, quest_ends TEXT, friendly_to TEXT);
    CREATE TABLE objects(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT);
    CREATE TABLE locations(kind TEXT, id INTEGER, ui_map_id INTEGER, x REAL, y REAL, area_id INTEGER, status TEXT, role TEXT);
    CREATE TABLE recipes(spell_id INTEGER, name_ko TEXT, name_en TEXT, skill_line INTEGER, profession_ko TEXT, profession_en TEXT,
      min_skill_line_rank INTEGER, trivial_low INTEGER, trivial_high INTEGER, acquire_method INTEGER, product_item_id INTEGER,
      product_count REAL, reagents TEXT, taught_by_items TEXT, learn_skill_rank INTEGER);
    CREATE TABLE fdb_drop_rates(item_id INTEGER, source_kind TEXT, sources TEXT, kept INTEGER, total_with_rate INTEGER);
    CREATE TABLE fdb_vendor_items(item_id INTEGER, npc_id INTEGER, price INTEGER, stack INTEGER, requirements TEXT, in_local INTEGER);
    """)
    cols = "id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, npc_drops TEXT, object_drops TEXT, vendors TEXT, " \
           "item_drops TEXT, quest_rewards TEXT" + (", bonding INTEGER, class_id INTEGER" if bonding else "")
    c.execute(f"CREATE TABLE items({cols})")
    for i, ko, en, b, cl, nd, od, vd in ITEMS:
        if bonding:
            c.execute("INSERT INTO items VALUES(?,?,?,?,?,?,'[]','[]',?,?)", (i, ko, en, nd, od, vd, b, cl))
        else:
            c.execute("INSERT INTO items VALUES(?,?,?,?,?,?,'[]','[]')", (i, ko, en, nd, od, vd))
    c.execute("INSERT INTO items(id,name_ko,name_en,npc_drops,object_drops,vendors,item_drops,quest_rewards"
              + (",bonding,class_id" if bonding else "") + ") VALUES(200,'청동 주괴','Bronze Bar','[]','[]','[]','[]','[]'"
              + (",0,7" if bonding else "") + ")")
    c.executemany("INSERT INTO npcs(id,name_ko,name_en,quest_starts,quest_ends,friendly_to) VALUES(?,?,?,?,?,?)", [(6229, "시험 몹", "Test Mob", "[]", "[]", None), (4453, "시험 상인", "Test Vendor", "[]", "[]", "A"),
                                                                    (4454, "시험 호드상인", "Test Horde Vendor", "[]", "[]", "H")])
    c.execute("INSERT INTO objects VALUES(19019,'부품 상자','Parts Box')")
    c.execute("INSERT INTO recipes VALUES(3938,'시험 청동관','Test Tube',202,'기계공학','Engineering',1,105,155,0,100,1.0,'[[200,2]]','[]',NULL)")
    c.execute("INSERT INTO fdb_drop_rates VALUES(100,'npc','[[6229,1200],[6230,300],[6231,50]]',1,1)")
    c.execute("INSERT INTO fdb_drop_rates VALUES(101,'npc','[[6229,500]]',1,1)")
    c.execute("INSERT INTO fdb_drop_rates VALUES(100,'item','[[6352,9000]]',1,1)")      # 꾸러미 원천은 세지 않는다
    c.execute("INSERT INTO fdb_drop_rates VALUES(107,'npc','[[6229,99]]',1,1)")
    c.execute("INSERT INTO fdb_drop_rates VALUES(108,'npc','[[6229,100]]',1,1)")
    c.execute("INSERT INTO fdb_vendor_items VALUES(100,4453,800,1,NULL,1)")
    c.execute("INSERT INTO fdb_vendor_items VALUES(100,4454,NULL,NULL,NULL,1)")         # 호드 전용 상인
    # 퀘스트 1: 수집 목표 100(대안 많음)·101·102(대안 없음) / 퀘스트 2: 101·102·103·104·105 만(대안 없는 목표만)
    c.executemany("INSERT INTO quests(id,name_ko,name_en,level,zone_id,race_mask,pre_quest_group,pre_quest_single,reward_items) "
                  "VALUES(?,?,?,?,?,?,?,?,?)", [(1, "시험 퀘스트", "Test Q", 10, 1, 0, "[]", "[]", "[]"),
                                                  (2, "대안 없는 퀘스트", "No Alt Q", 10, 1, 0, "[]", "[]", "[]"),
                                                  (3, "목표 없는 퀘스트", "No Obj Q", 10, 1, 0, "[]", "[]", "[]"),
                                                  (5, "희귀 경계 퀘스트", "Rare Q", 10, 1, 0, "[]", "[]", "[]")])
    c.execute("UPDATE quests SET class_mask=0")
    if objective:
        c.execute("CREATE TABLE quest_objective_npcs(quest_id INTEGER NOT NULL, npc_id INTEGER NOT NULL, kind TEXT NOT NULL, item_id INTEGER)")
        rows = [(1, 6229, "item_drop", 100), (1, 6229, "item_drop", 101), (1, 6229, "item_drop", 102),
                (2, 6229, "item_drop", 101), (2, 6229, "item_drop", 102), (2, 6229, "item_drop", 104),
                (2, 6229, "item_drop", 103), (2, 6229, "creature", None), (3, 6229, "creature", None),
                (5, 6229, "item_drop", 107), (5, 6229, "item_drop", 108), (5, 6229, "item_drop", 109)]
        c.executemany("INSERT INTO quest_objective_npcs VALUES(?,?,?,?)", rows)
    c.commit()
    c.close()


class AcquireTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp())
        cls.db = cls.dir / "a.sqlite"
        build_db(cls.db)
        cls.old = cls.dir / "old.sqlite"            # 귀속 열도 목표 표도 없는 구 DB
        build_db(cls.old, objective=False, bonding=False)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def call(self, tool, args, db=None):
        s = LM.LocalServer(db or self.db)
        s._begin(args)
        text = getattr(s, tool)(args)
        self.assertLessEqual(len(text.encode("utf-8")), LM.MAX_TEXT_BYTES)
        return text, json.loads(text)

    def methods(self, entry):
        return {m["method"]: m for m in entry["methods"]}

    def test_quest_acquire_keeps_only_items_with_alternative(self):
        _, b = self.call("local_quest", {"id": 1})
        self.assertEqual(list(b)[-1], "acquire")                          # 새 키는 맨 끝
        self.assertEqual([e["item"]["id"] for e in b["acquire"]], [100])  # 101(퀘스트 귀속), 102(획득 시 귀속)는 대안이 없어 뺀다
        e = b["acquire"][0]
        self.assertEqual(e["item"]["name_ko"], "시험 청동관")
        m = self.methods(e)
        self.assertEqual(set(m), {"drop", "craft", "vendor", "auction_tradable"})
        self.assertEqual(m["drop"]["best_chance_pct"], 12.0)             # 1200 → 12%
        self.assertEqual(m["drop"]["source_count"], 3)                   # forever-db npc 3곳(QuestieDB 목록은 2곳, 꾸러미 원천은 안 센다)
        self.assertIn("forever-db", m["drop"]["source_basis"])
        self.assertNotIn("rare", m["drop"])
        self.assertEqual(m["drop"]["best_source"]["id"], 6229)
        self.assertEqual(m["craft"]["profession_ko"], "기계공학")
        self.assertEqual((m["craft"]["skillup_low"], m["craft"]["skillup_high"]), (105, 155))
        self.assertNotIn("trivial_low", m["craft"])
        self.assertIn("배우는 데 필요한 숙련도가 아니다", m["craft"]["skill_note"])        # 구간 값은 습득 요구치가 아니다
        self.assertEqual(m["craft"]["reagents"], [{"id": 200, "name_ko": "청동 주괴", "name_en": "Bronze Bar", "count": 2}])
        self.assertFalse(m["craft"]["needs_pattern"])
        self.assertEqual(m["vendor"]["vendor_count"], 2)                   # 4453(QuestieDB 와 forever-db 가 겹쳐도 한 번) + 4454
        self.assertEqual(m["vendor"]["price_text"], LM._money_ko(800))
        self.assertEqual(m["auction_tradable"]["bonding_ko"], "귀속 없음")
        self.assertIn("귀속 없음이라 경매장 거래 후보", e["auction_note"])
        self.assertIn("시세는 이 도구에 없다", e["auction_note"])
        self.assertIn("경매장에서 확인", e["auction_note"])

    def test_no_price_fields_invented(self):
        text, b = self.call("local_quest", {"id": 1})
        def keys(o):
            if isinstance(o, dict):
                for k, v in o.items():
                    yield k
                    yield from keys(v)
            elif isinstance(o, list):
                for v in o:
                    yield from keys(v)
        bad = [k for k in keys(b["acquire"]) if "auction_price" in k or "market" in k or k in ("price", "avg_price", "gold")]
        self.assertEqual(bad, [])
        self.assertNotIn("골드", json.dumps(b["acquire"], ensure_ascii=False).replace("시세", ""))   # 가격 단위를 쓰지 않는다

    def test_tradable_rule(self):
        s = LM.LocalServer(self.db)
        s._begin({})
        self.assertIsNotNone(s._acquire(105))                             # 착용 시 귀속(2)은 거래 가능 후보지만 대안이 이것뿐이어도 보인다
        self.assertIn("auction_tradable", self.methods(s._acquire(105)))
        self.assertIsNone(s._acquire(101))                                # 퀘스트 아이템(4)
        self.assertIsNone(s._acquire(102))                                # 획득 시 귀속(1)
        self.assertIsNone(s._acquire(103))                                # 분류가 퀘스트 아이템(12)이면 귀속 0 이어도 뺀다
        self.assertIsNone(s._acquire(104))                                # 귀속 모름(NULL)은 거래 가능이라고 단정하지 않는다

    def test_quest_without_alternatives_unchanged_bytes(self):
        """대안 없는 수집 목표만 있는 퀘스트 2 와 목표 아이템 없는 퀘스트 3 은 acquire 키가 없고, 헬퍼를 끈 변경 전 동작과 바이트가 같다."""
        for qid in (2, 3):
            t, b = self.call("local_quest", {"id": qid})
            self.assertNotIn("acquire", b)
            s = LM.LocalServer(self.db)
            s._begin({"id": qid})
            s._quest_acquire = lambda q: None
            self.assertEqual(s.local_quest({"id": qid}), t)

    def test_item_acquire_only_for_objective_items(self):
        _, b = self.call("local_item", {"id": 100})
        self.assertEqual(list(b)[-1], "acquire")
        self.assertEqual(set(self.methods(b["acquire"])), {"drop", "craft", "vendor", "auction_tradable"})
        self.assertIn("auction_note", b["acquire"])
        _, g = self.call("local_item", {"id": 106})                      # 목표 아님(장비): 귀속 0 이어도 acquire 없음
        self.assertNotIn("acquire", g)
        _, qi = self.call("local_item", {"id": 101})                     # 목표지만 대안 없음
        self.assertNotIn("acquire", qi)

    def test_old_db_has_no_acquire_and_works(self):
        for tool, args in (("local_quest", {"id": 1}), ("local_item", {"id": 100})):
            _, b = self.call(tool, args, self.old)
            self.assertNotIn("acquire", b)

    def test_byte_identical_to_pre_change_when_not_applicable(self):
        """acquire 가 없는 응답은 헬퍼를 꺼도(=변경 전 동작) 글자 하나 다르지 않다."""
        for tool, args in (("local_item", {"id": 106}), ("local_item", {"id": 101}), ("local_quest", {"id": 3})):
            t, _ = self.call(tool, args)
            s = LM.LocalServer(self.db)
            s._begin(args)
            s._acquire = lambda i: None
            s._quest_acquire = lambda q: None
            self.assertEqual(getattr(s, tool)(args), t)

    def test_rare_drop_boundary_one_percent(self):
        s = LM.LocalServer(self.db)
        s._begin({})
        d107 = self.methods(s._acquire(107))["drop"]
        d108 = self.methods(s._acquire(108))["drop"]
        self.assertEqual(d107["best_chance_pct"], 0.99)
        self.assertTrue(d107["rare"])                                      # 확률은 그대로 두고 rare 만 붙는다
        self.assertEqual(d108["best_chance_pct"], 1.0)
        self.assertNotIn("rare", d108)                                     # 정확히 1% 는 rare 가 아니다

    def test_drop_basis_falls_back_to_questie_without_fdb_rows(self):
        s = LM.LocalServer(self.db)
        s._begin({})
        d = self.methods(s._acquire(105))["drop"]
        self.assertEqual(d["source_count"], 1)
        self.assertIn("QuestieDB", d["source_basis"])
        self.assertNotIn("best_chance_pct", d)

    def test_auction_note_by_bonding(self):
        s = LM.LocalServer(self.db)
        s._begin({})
        self.assertIn("귀속 없음", s._acquire(100)["auction_note"])
        self.assertIn("착용 전에만 거래", s._acquire(105)["auction_note"])
        self.assertIn("사용 전에만 거래", s._acquire(109)["auction_note"])
        for i in (100, 105, 109):
            n = s._acquire(i)["auction_note"]
            self.assertIn("시세는 이 도구에 없다", n)
            self.assertNotRegex(n, r"\d+ ?(골드|실버|코퍼)")

    def test_vendor_count_respects_faction_filter(self):
        s = LM.LocalServer(self.db, faction="Alliance")
        s._begin({})
        before = s._filtered
        m = self.methods(s._acquire(100))
        self.assertEqual(m["vendor"]["vendor_count"], 1)                   # 호드 전용 상인 4454 제외
        self.assertEqual([v["id"] for v in m["vendor"]["vendors"]], [4453])
        self.assertEqual(s._filtered, before)                              # 제외 건수 집계는 본 응답 몫이라 acquire 가 올리지 않는다
        h = LM.LocalServer(self.db, faction="Horde")
        h._begin({})
        self.assertEqual([v["id"] for v in self.methods(h._acquire(100))["vendor"]["vendors"]], [4454])

    def test_acquire_key_after_objective_npcs(self):
        """순찰 목표 NPC(objective_npcs)와 acquire 가 같이 있으면 acquire 가 맨 끝."""
        s = LM.LocalServer(self.db)
        s._begin({"id": 1})
        s._roaming_objective_npcs = lambda q: [{"id": 6229, "objective_kind": "item_drop", "via_item_id": 100}]
        keys = list(json.loads(s.local_quest({"id": 1})))
        self.assertEqual(keys[-2:], ["objective_npcs", "acquire"])

    def test_rare_quest_items(self):
        _, b = self.call("local_quest", {"id": 5})
        self.assertEqual([e["item"]["id"] for e in b["acquire"]], [107, 108, 109])

    # 변경 전 코드(master 4a424df)로 같은 합성 DB 에서 구한 응답 sha256 앞 16자. acquire 가 해당 없는 응답과 구 DB 응답은 글자 하나 달라지지 않는다.
    PRE_CHANGE_SHA = {("local_item", 106, "a"): "fa53a52d77a25b0d", ("local_item", 101, "a"): "f599946c48483f47",
                      ("local_quest", 2, "a"): "162ff0295ba76b13", ("local_quest", 3, "a"): "02e3d440111b25ad",
                      ("local_item", 100, "o"): "e4d0c1e7a5f8b7f9", ("local_quest", 1, "o"): "3560d99b5fb14918"}

    def test_responses_match_pre_change_golden_hashes(self):
        import hashlib
        for (tool, i, which), want in self.PRE_CHANGE_SHA.items():
            text, _ = self.call(tool, {"id": i}, self.db if which == "a" else self.old)
            self.assertEqual(hashlib.sha256(text.encode()).hexdigest()[:16], want, (tool, i, which))

    def test_applicable_response_is_old_response_plus_one_tail_key(self):
        """acquire 가 붙는 응답도 키만 맨 끝에 더해질 뿐 나머지 본문은 변경 전과 같다."""
        for tool, i in (("local_item", 100), ("local_quest", 1)):
            _, new = self.call(tool, {"id": i})
            s = LM.LocalServer(self.db)
            s._begin({"id": i})
            s._acquire = lambda x: None
            s._quest_acquire = lambda q: None
            old = json.loads(getattr(s, tool)({"id": i}))
            self.assertEqual({k: v for k, v in new.items() if k != "acquire"}, old)
            self.assertEqual(list(new)[:-1], list(old))


class ToolDefinitionTest(unittest.TestCase):
    def test_tool_names_unchanged(self):
        # acquire 는 기존 local_quest/local_item 응답에 키만 더한다. 도구 정의(sha256)는 test_sells_list.TOOLS_SHA256 이 지킨다.
        import test_sells_list as T
        self.assertEqual(T.TOOLS_SHA256[:8], "a85d2c3c")


if __name__ == "__main__":
    unittest.main()
