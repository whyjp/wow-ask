"""wowlocal local_find_text 테스트(내용으로 찾기). 합성 SQLite 만 쓴다. 네트워크·모델 없음."""
import json
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import wask.claude_runner as cr  # noqa: E402
import wask.local_mcp as LM  # noqa: E402

QUEST_COLS = ("id, name_ko, name_en, level, min_level, max_level, race_mask, class_mask, zone_id, ui_map_id, starter_kind, "
              "starter_id, ender_kind, ender_id, starters, enders, objectives_ko, objectives_en, pre_quest_group, "
              "pre_quest_single, next_quest, source_item_id, reward_items, origin, layers")
ALLIANCE_MASK = 1 + (1 << 32)
HORDE_MASK = 2 + (1 << 33)


def make_db(path: Path, with_item_desc: bool = True) -> None:
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT)")
    con.execute("INSERT INTO meta VALUES('source_sha', 'abcdef0123')")
    con.execute(f"CREATE TABLE quests({QUEST_COLS})")
    q = lambda i, ko, en, ok, oe, mask=0: (i, ko, en, 10, 5, 0, mask, 0, 1, 1, None, None, None, None, None, None, ok, oe,
                                          None, None, None, None, None, "base", None)
    con.executemany(f"INSERT INTO quests VALUES({','.join('?' * 25)})", [
        q(1, "모피 거래", "A Fur Trade", json.dumps(["뾰족발톱의 발톱을 토막나무 주둔지의 세나니에게 가져가야 합니다."], ensure_ascii=False),
          json.dumps(["Bring the talons to Senani at the Logging Camp."])),
        q(2, None, "Claw Delivery", None, json.dumps(["Bring the claws to the Logging Camp."])),
        q(3, "호드 전용", "Horde Only", json.dumps(["토막나무 주둔지에서 발톱을 모아야 합니다."], ensure_ascii=False), None, HORDE_MASK),
        q(4, "무관한 퀘스트", "Unrelated", json.dumps(["늑대 5마리를 처치해야 합니다."], ensure_ascii=False), None),
        q(5, "퍼센트 퀘스트", "Percent", json.dumps(["성공률 100% 달성"], ensure_ascii=False), None),
    ])
    desc = ", description_ko, effect_ko" if with_item_desc else ""
    con.execute(f"CREATE TABLE items(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT{desc})")
    if with_item_desc:
        con.executemany("INSERT INTO items VALUES(?,?,?,?,?)", [
            (10, "치유 물약", "Healing Potion", "붉은 액체가 담겨 있다.", "생명력이 $s1만큼 회복됩니다."),
            (11, "마나 물약", "Mana Potion", None, "마나가 $s1만큼 회복됩니다."),
            (12, None, "Unknown Draught", None, "생명력이 $s1만큼 회복됩니다."),
            (13, "힘 스테이크", "Str Steak", None, "포만감을 느끼게 되고 힘이 증가합니다."),
            (14, "맹독 스무디", "Venom Smoothie", None, "포만감을 느끼게 되고 기운힘 증가합니다."),
        ])
    else:
        con.execute("INSERT INTO items VALUES(10, '치유 물약', 'Healing Potion')")
    con.execute("CREATE TABLE spells(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, description_ko TEXT, "
                "aura_description_ko TEXT)")
    con.execute("INSERT INTO spells VALUES(20, '화염구', 'Fireball', '적에게 화염 피해를 입힙니다.', NULL)")
    con.commit()
    con.close()


class TestFindText(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp(prefix="wowf_ft_"))
        cls.db = cls.dir / "local.sqlite"
        make_db(cls.db)
        cls.old = cls.dir / "old.sqlite"
        make_db(cls.old, with_item_desc=False)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def ft(self, args, faction=None, race=None, db=None):
        srv = LM.LocalServer(db or self.db, faction, race)
        r = srv.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                        "params": {"name": "local_find_text", "arguments": args}})["result"]
        txt = r["content"][0]["text"]
        return (txt if r["isError"] else json.loads(txt)), r["isError"]

    def ids(self, d, kind):
        return [x["id"] for x in d["results"] if x["kind"] == kind]

    def test_listed_and_registered(self):
        self.assertIn("local_find_text", {t["name"] for t in LM.TOOLS})
        self.assertIn("mcp__wowlocal__local_find_text", cr.LOCAL_TOOLS)
        self.assertIn("local_find_text", cr.LOCAL_PROMPT)

    def test_korean_terms_match_objectives_with_and(self):
        d, err = self.ft({"query": "토막나무 발톱", "kind": "quest"})
        self.assertFalse(err)
        self.assertEqual(sorted(self.ids(d, "quest")), [1, 3])
        first = [x for x in d["results"] if x["id"] == 1][0]
        self.assertEqual(first["name_ko"], "모피 거래")
        self.assertIn("발톱", first["snippet"])

    def test_english_objective_only_quest_is_found_with_missing_marker(self):
        d, _ = self.ft({"query": "claws Logging", "kind": "quest"})
        self.assertEqual(self.ids(d, "quest"), [2])
        r = d["results"][0]
        self.assertTrue(r["name_ko_missing"])
        self.assertEqual(r["display_name"], "Claw Delivery(한국어 이름 미확인)")

    def test_all_terms_required(self):
        d, _ = self.ft({"query": "발톱 늑대", "kind": "quest"})
        self.assertEqual(d["count"], 0)

    def test_item_and_spell_descriptions(self):
        d, _ = self.ft({"query": "생명력 회복"})
        self.assertEqual(sorted(self.ids(d, "item")), [10, 12])
        self.assertEqual([x for x in d["results"] if x["id"] == 12][0]["display_name"], "Unknown Draught(한국어 이름 미확인)")
        d2, _ = self.ft({"query": "화염 피해"})
        self.assertEqual(self.ids(d2, "spell"), [20])

    def test_effect_text_and_flavor_text_are_both_searched(self):
        d, _ = self.ft({"query": "붉은 액체", "kind": "item"})
        self.assertEqual(self.ids(d, "item"), [10])
        d2, _ = self.ft({"query": "물약 생명력", "kind": "item"})
        self.assertEqual(self.ids(d2, "item"), [10])

    def test_name_and_description_terms_can_be_mixed(self):
        d, _ = self.ft({"query": "마나 물약 회복", "kind": "item"})
        self.assertEqual(self.ids(d, "item"), [11])

    def test_faction_filter_drops_opposite_quests(self):
        d, _ = self.ft({"query": "토막나무 발톱", "kind": "quest"}, faction="Alliance")
        self.assertEqual(self.ids(d, "quest"), [1])
        self.assertEqual(d["faction_filtered"], 1)

    def test_like_wildcards_are_literal(self):
        d, _ = self.ft({"query": "100% 달성", "kind": "quest"})
        self.assertEqual(self.ids(d, "quest"), [5])
        d2, _ = self.ft({"query": "%% __", "kind": "quest"})
        self.assertEqual(d2["count"], 0)

    def test_limit_applies_per_kind(self):
        d, _ = self.ft({"query": "회복 $s1", "kind": "item", "limit": 1})
        self.assertEqual(d["count"], 1)

    def test_old_db_without_item_description_is_skipped_not_error(self):
        d, err = self.ft({"query": "생명력 회복", "kind": "item"}, db=self.old)
        self.assertFalse(err)
        self.assertEqual(d["count"], 0)
        self.assertEqual(d["skipped_kinds"], ["item"])

    def test_bad_input(self):
        for args in ({"query": "a"}, {"query": "발톱 a"}, {"query": "   "}, {"query": "발톱", "kind": "npc"},
                     {"query": "발톱", "limit": 0}, {"query": "발톱", "limit": True}):
            _, err = self.ft(args)
            self.assertTrue(err, args)
        _, err = self.ft({"query": "힘"})
        self.assertTrue(err)                                                     # 한글 한 글자만은 거절

    def test_single_hangul_with_longer_word(self):
        _, err = self.ft({"query": "발톱 힘"})
        self.assertFalse(err)                                                    # 능력치 한 글자는 2자 이상 낱말과 함께면 받는다(CQ-069)
        d, err = self.ft({"query": "포만감 힘", "kind": "item"})
        self.assertEqual([x["id"] for x in d["results"]], [13])                  # 낱말 처음 경계: '기운힘' 속 '힘'은 안 걸린다
        for q in ("독 포만감", "포만감 독"):                                     # 능력치 낱말이 아닌 한 글자는 오탐('맹독')이라 거절
            _, err = self.ft({"query": q})
            self.assertTrue(err, q)


if __name__ == "__main__":
    unittest.main()
