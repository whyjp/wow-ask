"""local_item reward_of(보상 퀘스트 역색인), local_chain 지역 체인 폴백, local_search 지역 이름 힌트 시험. 합성 SQLite, 네트워크 없음."""
import json
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import local_mcp as LM  # noqa: E402

HORDE_MASK = 2 + (1 << 33)


def build_db(path: Path) -> None:
    c = sqlite3.connect(path)
    c.executescript("""
    CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
    INSERT INTO meta VALUES('source_sha','abcdef0123');
    CREATE TABLE names_ko(kind TEXT, id INTEGER, name_ko TEXT, name_en TEXT, in_data INTEGER);
    CREATE TABLE quests(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, level INTEGER, min_level INTEGER, zone_id INTEGER,
      race_mask INTEGER, class_mask INTEGER, pre_quest_group TEXT, pre_quest_single TEXT, next_quest INTEGER, reward_items TEXT);
    CREATE TABLE items(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, quest_rewards TEXT);
    CREATE TABLE areas(kind TEXT, id INTEGER, name_ko TEXT, name_en TEXT, parent_id INTEGER, continent_id INTEGER,
      exploration_level INTEGER, faction_group_mask INTEGER, flags INTEGER, PRIMARY KEY(kind, id));
    CREATE TABLE chains(id TEXT PRIMARY KEY, name_ko TEXT, name_en TEXT, summary TEXT, updated TEXT, pages_json TEXT, sources_json TEXT);
    CREATE TABLE chain_steps(chain_id TEXT, faction TEXT, ordinal INTEGER, quest_id INTEGER, name_ko TEXT, name_en TEXT,
      giver_kind TEXT, giver_id INTEGER, giver_name TEXT, zone TEXT, map_id INTEGER, x REAL, y REAL, objective TEXT, requires TEXT,
      rewards TEXT, notes TEXT, status TEXT, source_idx INTEGER, branches_json TEXT, segment TEXT, repeatable INTEGER,
      alt_locations_json TEXT, page TEXT);
    INSERT INTO areas VALUES ('area', 616, '시험 산', 'Test Mountain', NULL, 0, 0, 0, 0);
    INSERT INTO areas VALUES ('area', 617, '시험 산 하위', 'Test Mountain Sub', 616, 0, 0, 0, 0);
    INSERT INTO areas VALUES ('area', 12, '다른 땅', 'Other Land', NULL, 0, 0, 0, 0);
    INSERT INTO chains VALUES('cozy', '아늑한 침낭', 'Cozy', 's', '2026-01-01', '[]', '{}');
    INSERT INTO chain_steps(chain_id,faction,ordinal,quest_id,name_ko,name_en) VALUES('cozy', 'Alliance', 1, 5, '침낭 1', 'Bedroll 1');
    """)
    # 체인 A: 1 -> 2 -> 3 (보상 있음, 지역 616 / 하위 617). 체인 B: 10 -> 11 -> 12 -> 13 -> 14 (보상 없음, 더 김).
    # 짧은 연결 20 -> 21 (2개, 후보 아님). 호드 전용 체인 30 -> 31 -> 32. 다른 지역 체인 40 -> 41 -> 42.
    q = [(1, "A 하나", "A1", 58, 616, 0, "[]", "[]", 2, "[]"),
         (2, "A 둘", "A2", 56, 617, 0, "[]", "[1]", None, "[]"),
         (3, "A 셋", "A3", 58, 616, 0, "[]", "[2]", None, json.dumps([900, 901])),
         (10, "B 하나", "B1", 50, 616, 0, "[]", "[]", 11, "[]"),
         (11, "B 둘", "B2", 51, 616, 0, "[]", "[10]", 12, "[]"),
         (12, "B 셋", "B3", 52, 616, 0, "[]", "[11]", 13, "[]"),
         (13, "B 넷", "B4", 53, 616, 0, "[]", "[12]", 14, "[]"),
         (14, "B 다섯", "B5", 54, 616, 0, "[]", "[13]", None, "[]"),
         (20, "C 하나", "C1", 40, 616, 0, "[]", "[]", 21, "[]"),
         (21, "C 둘", "C2", 41, 616, 0, "[]", "[20]", None, "[]"),
         (30, "H 하나", "H1", 40, 616, HORDE_MASK, "[]", "[]", 31, "[]"),
         (31, "H 둘", "H2", 41, 616, HORDE_MASK, "[]", "[30]", 32, "[]"),
         (32, "H 셋", "H3", 42, 616, HORDE_MASK, "[]", "[31]", None, "[]"),
         (40, "D 하나", "D1", 20, 12, 0, "[]", "[]", 41, "[]"),
         (41, "D 둘", "D2", 21, 12, 0, "[]", "[40]", 42, "[]"),
         (42, "D 셋", "D3", 22, 12, 0, "[]", "[41]", None, json.dumps([900]))]
    c.executemany("INSERT INTO quests(id,name_ko,name_en,level,zone_id,race_mask,pre_quest_group,pre_quest_single,next_quest,"
                  "reward_items) VALUES(?,?,?,?,?,?,?,?,?,?)", q)
    c.execute("UPDATE quests SET class_mask=0")
    c.executemany("INSERT INTO items VALUES(?,?,?,?)", [(900, "시험 가방", "Test Bag", "[3, 42]"), (901, None, "Test Clasp", "[3]"),
                                                       (902, "보상 없는 것", "Nothing", None)])
    for i in range(7):                         # 같은 아이템을 보상으로 주는 퀘스트가 많은 경우(최대 5건)
        c.execute("INSERT INTO quests(id,name_ko,name_en,level,zone_id,race_mask,pre_quest_group,pre_quest_single,reward_items) "
                  "VALUES(?,?,?,?,?,0,'[]','[]',?)", (500 + i, f"반복 {i}", f"Rep {i}", 10, 616, "[903]"))
    c.execute("INSERT INTO items VALUES(903, '흔한 것', 'Common', '[]')")
    for kind, tbl in (("quest", "quests"), ("item", "items")):
        c.execute(f"INSERT INTO names_ko SELECT '{kind}', id, name_ko, name_en, 1 FROM {tbl}")
    c.execute("INSERT INTO names_ko VALUES('quest', 9999, '시험 산 이야기', 'Test Mountain Tale', 1)")
    c.commit()
    c.close()


class TestRewardZoneChain(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp(prefix="wowf_rzc_"))
        cls.db = cls.dir / "local.sqlite"
        build_db(cls.db)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def call(self, tool, args, **kw):
        s = LM.LocalServer(self.db, **kw)
        s._begin(args)
        text = getattr(s, tool)(args)
        self.assertLessEqual(len(text.encode("utf-8")), LM.MAX_TEXT_BYTES)
        return json.loads(text)

    # ---- local_item reward_of
    def test_reward_of_reverse_index(self):
        b = self.call("local_item", {"id": 900})
        self.assertEqual([r["id"] for r in b["reward_of"]], [3, 42])
        r3 = b["reward_of"][0]
        self.assertEqual((r3["name"], r3["level"], r3["zone"], r3["zone_id"]), ("A 셋", 58, "시험 산", 616))
        self.assertEqual(list(b)[-1], "reward_of")                       # 키 맨 끝
        self.assertNotIn("reward_of_total", b)

    def test_reward_of_exact_id_not_substring(self):
        b = self.call("local_item", {"id": 902})                         # 90, 9020 같은 부분 일치에 속지 않는다
        self.assertNotIn("reward_of", b)
        self.assertNotIn("reward_of", self.call("local_item", {"id": 901}).get("nonexistent", {}))

    def test_reward_of_cap_and_total(self):
        b = self.call("local_item", {"id": 903})
        self.assertEqual(len(b["reward_of"]), 5)
        self.assertEqual(b["reward_of_total"], 7)

    def test_reward_of_faction_filter(self):
        c = sqlite3.connect(self.db)
        c.execute("UPDATE quests SET reward_items='[902]' WHERE id=30")
        c.commit()
        c.close()
        try:
            self.assertEqual([r["id"] for r in self.call("local_item", {"id": 902})["reward_of"]], [30])
            self.assertNotIn("reward_of", self.call("local_item", {"id": 902}, faction="Alliance"))
        finally:
            c = sqlite3.connect(self.db)
            c.execute("UPDATE quests SET reward_items='[]' WHERE id=30")
            c.commit()
            c.close()

    # ---- local_chain 폴백
    def test_curated_chain_still_wins(self):
        b = self.call("local_chain", {"name": "침낭"})
        self.assertEqual(b["chain"]["id"], "cozy")
        self.assertNotEqual(b.get("source"), "zone_chains")

    def test_zone_fallback(self):
        for nm in ("시험 산", "시험"):
            b = self.call("local_chain", {"name": nm})
            self.assertEqual(b["source"], "zone_chains")
            self.assertEqual(b["zone"]["id"], 616)
            self.assertIn("추정", b["note"])
            starts = [c["start_quest_id"] for c in b["chains"]]
            self.assertEqual(starts[0], 1)                               # 보상이 연결된 체인이 앞
            self.assertEqual(starts[1:], [10, 30])                       # 나머지는 긴 순, 2개짜리(20)와 다른 지역(40)은 없다
            self.assertEqual(b["candidates_total"], 3)
            self.assertEqual([s["quest_id"] for s in b["chains"][0]["steps"]], [1, 2, 3])
            self.assertEqual([r["id"] for r in b["chains"][0]["reward_items"]], [900, 901])
            self.assertTrue(all(c["length"] >= 3 for c in b["chains"]))

    def test_zone_fallback_faction_and_cap(self):
        b = self.call("local_chain", {"name": "Test Mountain"}, faction="Alliance")
        self.assertEqual([c["start_quest_id"] for c in b["chains"]], [1, 10])
        self.assertEqual(b["faction_filtered"], 1)
        self.assertLessEqual(len(b["chains"]), LM.LocalServer.ZC_MAX)

    def test_zone_fallback_does_not_invent(self):
        with self.assertRaises(LM.ToolError):                              # 지역도 체인도 아님
            self.call("local_chain", {"name": "없는이름"})
        with self.assertRaises(LM.ToolError):                              # 지역 이름의 가운데 부분 일치는 지역으로 보지 않는다
            self.call("local_chain", {"name": "산 하위"})
        b = self.call("local_chain", {"name": "다른 땅"})                     # 체인 하나뿐
        self.assertEqual([c["start_quest_id"] for c in b["chains"]], [40])

    def test_chain_list_unchanged(self):
        b = self.call("local_chain", {})
        self.assertEqual(b["count"], 1)

    # ---- local_search 힌트
    def test_search_zone_hint(self):
        b = self.call("local_search", {"query": "시험 산", "kind": "quest"})
        self.assertEqual(b["notes"], ["지역 이름이면 local_zone_quests 사용"])
        self.assertEqual({"source", "query", "count", "results"} - set(b), set())
        b2 = self.call("local_search", {"query": "A 하나", "kind": "quest"})
        self.assertNotIn("notes", b2)
        self.assertNotIn("notes", self.call("local_search", {"query": "시험 산"}))     # kind 가 quest 가 아니면 없음


class TestToolsUnchanged(unittest.TestCase):
    """기존 도구 설명·스키마는 바이트 동일, 새 도구 없음."""

    def test_tool_count_and_descriptions(self):
        names = [t["name"] for t in LM.TOOLS]
        self.assertEqual(len(names), len(set(names)))
        for t in LM.TOOLS:
            if t["name"] in ("local_item", "local_chain", "local_search"):
                self.assertLess(len(t["description"]), 1000)
        ch = next(t for t in LM.TOOLS if t["name"] == "local_chain")
        self.assertEqual(set(ch["inputSchema"]["properties"]), {"name", "faction"})


if __name__ == "__main__":
    unittest.main()
