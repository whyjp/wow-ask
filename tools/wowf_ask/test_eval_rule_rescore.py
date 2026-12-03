import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "bench"))
sys.path.insert(0, str(HERE))
import eval_rule_rescore as R  # noqa: E402
import eval_score as S  # noqa: E402

SET = HERE / "bench" / "eval_capability.json"
ITEMS = {q["id"]: q for q in json.loads(SET.read_text(encoding="utf-8"))["questions"]}


class TestSetV4(unittest.TestCase):
    def test_version_and_alternatives(self):
        doc = json.loads(SET.read_text(encoding="utf-8"))
        self.assertEqual(doc["version"], 4)
        for i in ("CQ-077", "CQ-145", "CQ-150"):
            self.assertIn("local_poi|local_dungeon|local_list", ITEMS[i]["needs"], i)
            self.assertEqual(ITEMS[i]["needs_prev"], ["local_poi|local_dungeon"], i)
        self.assertEqual(ITEMS["CQ-113"]["needs"], ["local_zone_quests"])      # 검수로 철회: elites 목록은 다른 퀘스트 후보가 아니다
        self.assertIn("local_search|local_list(kind=gear)", ITEMS["CQ-037"]["needs"])   # kind 는 item 이 아니라 gear
        self.assertEqual(S.need_targets("local_poi|local_dungeon|local_list"), ["local_poi", "local_dungeon", "local_list"])

    def test_local_list_alone_passes_rules_on_changed_questions(self):
        calls = ["mcp__wowlocal__local_list"]
        for i in ("CQ-077", "CQ-145"):
            self.assertTrue(S.check_needs(ITEMS[i]["needs"], calls)["pass"], i)
            for chk in ITEMS[i]["checks"]:
                if chk["type"] == "tool_call" and "local_list" in chk["desc"]:
                    self.assertTrue(S.check_tool_desc(chk, calls)["pass"], (i, chk["id"]))

    def test_unrelated_question_still_needs_its_own_tool(self):
        self.assertFalse(S.check_needs(ITEMS["CQ-011"]["needs"], ["mcp__wowlocal__local_list"])["pass"])


class TestRescoreRow(unittest.TestCase):
    def test_flip_counts_as_upper_bound_and_unchanged_stays(self):
        old = {"checks": [{"id": "poi", "type": "tool_call", "needs": []}], "needs": ["local_poi|local_dungeon"]}
        new = {"checks": [{"id": "poi", "type": "tool_call", "desc": "local_poi 또는 local_list로 확인한다"}],
               "needs": ["local_poi|local_list"]}
        srow = {"acc": 50.0, "parts": {"F": 1.0, "G": None},
                "checks": [{"id": "poi", "type": "tool_call", "by": "rule", "pass": False, "score": 0.0},
                           {"id": "needs_tools", "type": "tool_call", "by": "rule", "pass": False, "score": 0.0}]}
        out = R.rescore_row(srow, ["mcp__wowlocal__local_list"], old, new)
        self.assertEqual(out["flips"], ["poi", "needs_tools"])
        self.assertGreater(out["acc_upper"], 50.0)
        same = R.rescore_row(srow, ["mcp__wowlocal__local_dungeon"], old, new)           # 새 대안과 무관한 호출이면 그대로
        self.assertEqual((same["flips"], same["acc_upper"]), ([], 50.0))
        skipped = R.rescore_row({"skipped": True}, [], old, new)
        self.assertEqual(skipped["flips"], [])
