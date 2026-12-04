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
        self.assertGreaterEqual(doc["version"], 4)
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


class TestSetV5(unittest.TestCase):
    """세트 v5(채점기 판 3): 대체 도구 인정과 CQ-004 합성 상태 보강. 이전 값은 *_prev 에 남는다."""

    def test_alternatives_and_prev(self):
        self.assertEqual(json.loads(SET.read_text(encoding="utf-8"))["version"], 5)
        for i, need_old, need_new in (("CQ-004", "local_zone_quests(후보 지역들, level)", "local_zone_quests|local_level_route(후보 지역들, level)"),
                                      ("CQ-008", "local_zone_quests(후보 지역들, level=37)", "local_zone_quests|local_level_route(후보 지역들, level=37)"),
                                      ("CQ-107", "local_ability", "local_ability|local_spell")):
            self.assertIn(need_new, ITEMS[i]["needs"], i)
            self.assertIn(need_old, ITEMS[i]["needs_prev"], i)
        route = ["mcp__wowlocal__local_level_route"]
        self.assertTrue(S.check_tool_desc(next(c for c in ITEMS["CQ-004"]["checks"] if c["id"] == "compare_candidates"), route)["pass"])
        self.assertTrue(S.check_tool_desc(next(c for c in ITEMS["CQ-008"]["checks"] if c["id"] == "compare_density"), route)["pass"])
        self.assertTrue(S.check_tool_desc(next(c for c in ITEMS["CQ-107"]["checks"] if c["id"] == "ability"), ["mcp__wowlocal__local_spell"])["pass"])
        # 같은 정보를 못 주는 도구는 인정하지 않는다
        self.assertFalse(S.check_tool_desc(next(c for c in ITEMS["CQ-004"]["checks"] if c["id"] == "compare_candidates"), ["mcp__wowlocal__local_place"])["pass"])
        self.assertFalse(S.check_tool_desc(next(c for c in ITEMS["CQ-107"]["checks"] if c["id"] == "ability"), ["mcp__wowlocal__local_item"])["pass"])
        self.assertTrue(all("desc_prev" in c for i, k in (("CQ-004", "compare_candidates"), ("CQ-008", "compare_density"), ("CQ-107", "ability"))
                            for c in ITEMS[i]["checks"] if c["id"] == k))

    def test_cq020_class_quests_has_no_required_tool(self):
        chk = next(c for c in ITEMS["CQ-020"]["checks"] if c["id"] == "class_quests")
        self.assertIsNone(S.check_tool_desc(chk, []))

    def test_cq004_state_matches_almost_done(self):
        st = ITEMS["CQ-004"]["state"]
        self.assertGreaterEqual(len(st["quests_done"]), 50)
        self.assertTrue(set(ITEMS["CQ-004"]["state_prev"]["quests_done"]) <= set(st["quests_done"]))
        self.assertEqual(len(ITEMS["CQ-004"]["state_prev"]["quests_done"]), 9)
        self.assertEqual(len(st["quests_done"]), len(set(st["quests_done"])))
        self.assertEqual(set(st), {"quests_done", "note"})            # eval_state 는 모르는 상태 키를 StateError 로 막는다


class TestRescoreRow(unittest.TestCase):
    def test_rule_removed_counts_as_upper_and_lower_keeps_needs_only(self):
        new = {"checks": [{"id": "cq", "type": "tool_call", "desc": "찾는다(local_zone_quests는 직업 퀘스트를 빼므로 다른 경로가 필요)"}],
               "needs": ["local_zone_quests|local_level_route"]}
        srow = {"acc": 50.0, "parts": {"F": 1.0, "G": None},
                "checks": [{"id": "cq", "type": "tool_call", "by": "rule", "pass": False, "score": 0.0},
                           {"id": "needs_tools", "type": "tool_call", "by": "rule", "pass": False, "score": 0.0}]}
        out = R.rescore_row(srow, ["mcp__wowlocal__local_level_route"], new, new)
        self.assertEqual(out["flips"], ["cq", "needs_tools"])
        self.assertGreater(out["acc_lower"], 50.0)                         # needs_tools 는 정확히 반영
        self.assertGreater(out["acc_upper"], out["acc_lower"])             # 규칙이 사라진 cq 는 상한에서만 통과로 센다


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
