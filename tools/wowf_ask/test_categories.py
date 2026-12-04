"""질문 범주 분류, 연관성 판정(합쳐 답할지 쪼갤지), 범주별 하네스. 모델 호출 없음."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import categories as C  # noqa: E402
import claude_runner as cr  # noqa: E402

DASH = Path(__file__).resolve().parent / "dashboard"


class ClassifyTest(unittest.TestCase):
    def cats(self, text):
        return C.plan_for(text, "ask").categories

    def test_single_category_questions(self):
        self.assertEqual(self.cats("눈보라 몇 레벨에 배워"), ["growth"])
        self.assertEqual(self.cats("타릴준 퀘스트 선행이 뭐야"), ["quest"])
        self.assertEqual(self.cats("철광석 채광 스킬 올리는 법"), ["profession"])
        self.assertEqual(self.cats("붉은 평판 올리는 방법"), ["reputation"])

    def test_the_reported_question(self):
        p = C.plan_for("지금 위치에서 할 퀘스트", "ask")          # 실제 질문
        self.assertEqual((p.mode, p.categories), ("single", ["quest", "location"]) if "location" in p.categories else ("single", ["quest"]))

    def test_keyword_collisions_are_avoided(self):
        self.assertNotIn("location", self.cats("눈보라 몇 레벨에 배워"))            # '배워' 의 배 는 배(탈것)가 아니다
        self.assertEqual(self.cats("배 타고 가는 길 어디야"), ["location"])
        self.assertNotIn("growth", self.cats("대장기술 레시피 어디서 배워"))         # 대장기술의 기술은 전문기술
        self.assertIn("profession", self.cats("대장기술 레시피 어디서 배워"))

    def test_no_keywords_means_general(self):
        p = C.plan_for("안녕하세요", "ask")
        self.assertEqual((p.categories, p.groups, p.mode), ([], [], "single"))
        self.assertEqual(C.harness_prompt(p.categories), "")
        self.assertEqual(p.label(), "일반")
        self.assertEqual(C.plan_for("", "ask").categories, [])

    def test_score_ignores_empty(self):
        self.assertEqual(C.score(""), {})
        self.assertEqual(C.score(None), {})


class SituationTest(unittest.TestCase):
    """상황 모호형(지금 뭐 해야 함, 어디서 렙업, 다 했는데 다음은): 분류가 비지 않고, 퀘스트·위치·성장과 합쳐 답한다."""

    def test_vague_questions_are_situation(self):
        for text in ("지금 뭐 해야 함?", "어디서 렙업함?", "이 직업의 다음 목표가 뭐야?", "31렙인데 이제 뭘 해야 될지 모르겠어",
                     "와린이인데 처음에 뭐부터 하면 돼?", "퀘가 전부 20렙짜리만 보이는데 18렙은 어디서 올려?",
                     "서부 몰락지대 퀘 다 했는데 어디 가서 올리고 언제 돌아와?"):
            self.assertIn("situation", C.plan_for(text, "ask").categories, text)

    def test_situation_is_not_split_from_quest_or_location(self):
        p = C.plan_for("불모의 땅 퀘 거의 끝났어. 다음 어디 감? 언제 돌아와?", "ask")
        self.assertEqual(p.mode, "single")
        self.assertIn("situation", p.categories)

    def test_specific_questions_stay_specific(self):
        self.assertNotIn("situation", C.plan_for("눈보라 몇 레벨에 배워", "ask").categories)
        self.assertNotIn("situation", C.plan_for("타릴준 퀘스트 선행이 뭐야", "ask").categories)

    def test_situation_harness(self):
        h = C.harness_prompt(["situation"])
        for frag in ("local_level_route", "exhausted", "return_at_level", "band=fits", "excluded_zones", "travel=unknown",
                     "경험치", "되묻지 말고"):
            self.assertIn(frag, h, frag)
        self.assertLessEqual(len(h), 400)                 # 범주 문구는 짧게(캐시 친화, 기본 프롬프트 비대화 금지)
        self.assertEqual(C.SHORT["situation"], "상황")
        js = (DASH / "app.js").read_text(encoding="utf-8")
        self.assertIn("situation: '상황'", js)


class SplitTest(unittest.TestCase):
    def test_unrelated_clauses_split(self):
        p = C.plan_for("타릴준 퀘스트는 어디서 받아? 그리고 냉기 마법사 특성 포인트 어떻게 찍어?", "ask")
        self.assertEqual(p.mode, "split")
        self.assertEqual(p.groups, [["quest", "location"], ["growth"]])
        self.assertIn("연관 없는", p.reason)
        self.assertEqual(p.summary()["mode"], "split")

    def test_unrelated_professions_and_reputation_split(self):
        p = C.plan_for("낚시 올리는 법. 평판 올리는 법", "ask")
        self.assertEqual((p.mode, p.groups), ("split", [["profession"], ["reputation"]]))

    def test_related_categories_stay_together(self):
        for text, cats in (("엘윈 숲 퀘스트 추천 그리고 근처 사냥터", ["quest", "location"]),
                           ("철광석 어디서 캐? 대장기술 레시피도", ["location", "profession"]),
                           ("이 퀘스트 보상 아이템은 뭐야? 그리고 어디서 받아?", ["quest", "location", "gear"])):
            p = C.plan_for(text, "ask")
            self.assertEqual(p.mode, "single", text)
            self.assertEqual(len(p.groups), 1, text)
            self.assertTrue(set(cats) <= set(p.groups[0]), (text, p.groups))

    def test_clauses_sharing_a_name_are_merged_even_if_categories_are_unrelated(self):
        p = C.plan_for("스톰윈드 평판 올리는 법. 스톰윈드 낚시 스킬 올리는 법", "ask")
        self.assertEqual((p.mode, len(p.groups)), ("single", 1))

    def test_clause_cap_and_separators(self):
        text = " ".join(f"퀘스트 {i}번 알려줘?" for i in range(20))
        self.assertLessEqual(len(C.plan_for(text, "ask").clauses), C.MAX_CLAUSES)

    def test_presets_are_fixed_bundles(self):
        self.assertEqual(C.plan_for("", "growth").groups, [["growth", "quest", "gear"]])
        self.assertEqual(C.plan_for("", "hunt").groups, [["location", "growth"]])
        self.assertEqual(C.plan_for("", "growth").mode, "single")


class HarnessTest(unittest.TestCase):
    def test_only_matching_modules_are_attached(self):
        h = C.harness_prompt(["quest"])
        self.assertIn("퀘스트 하네스", h)
        self.assertNotIn("장비 하네스", h)
        self.assertNotIn("범주마다", h)                                    # 범주가 하나면 단락 안내가 없다
        both = C.harness_prompt(["quest", "location"])
        self.assertIn("퀘스트 하네스", both)
        self.assertIn("위치 하네스", both)
        self.assertIn("범주마다 '[소제목] 요점' 단락", both)

    def test_quest_harness_carries_the_prerequisite_semantics(self):
        for frag in ("requires_all", "requires_any", "available=false", "blocked_by", "체인", "next_quest", "in_log", "in_log_complete",
                     "이미 완료한 퀘스트는 다시 권하지 않는다", "같은 NPC", "선행 순서", "최소 레벨", "시작 아이템"):
            self.assertIn(frag, C.QUEST_HARNESS, frag)

    def test_tool_hints_for_region_choice_and_quest_order(self):
        """m3 진단: CQ-008·082 는 local_zone_quests·local_quest 를 안 불렀다. 하네스(해당 범주만)가 그 도구를 짚는다."""
        self.assertIn("local_zone_quests", C.QUEST_HARNESS)
        self.assertIn("local_quest", C.QUEST_HARNESS)
        self.assertIn("local_zone_quests", C.LOCATION_HARNESS)
        self.assertNotIn("local_zone_quests", C.GEAR_HARNESS)                    # 다른 범주에는 안 붙는다

    def test_region_suitability_question_gets_location_category(self):
        """CQ-009 '방전인데 강물터 가도 될까?' 는 범주가 비어 하네스가 없었다."""
        self.assertEqual(C.plan_for("36 방전인데 강물터 가도 될까?").categories, ["location"])
        self.assertEqual(C.plan_for("안녕하세요 오늘 날씨 좋네요").categories, [])

    def test_unknown_category_is_ignored(self):
        self.assertEqual(C.harness_prompt(["nonsense"]), "")

    def test_harness_for_uses_text_and_intent(self):
        self.assertIn("퀘스트 하네스", C.harness_for({"text": "타릴준 선행 퀘스트가 뭐야", "intent": "ask"}))
        self.assertIn("성장 하네스", C.harness_for({"text": "", "intent": "growth"}))
        self.assertEqual(C.harness_for({"text": "안녕", "intent": "ask"}), "")
        self.assertEqual(C.harness_for({}), "")


class WiringTest(unittest.TestCase):
    def test_deep_prompt_gets_the_harness_and_fast_does_not(self):
        c = cr.build_cmd("질문", tier="deep", harness=C.harness_prompt(["quest"]))
        self.assertIn("퀘스트 하네스", c[c.index("--system-prompt") + 1])
        c0 = cr.build_cmd("질문", tier="deep")
        self.assertNotIn("퀘스트 하네스", c0[c0.index("--system-prompt") + 1])
        f = cr.build_cmd("질문", tier="fast", harness=C.harness_prompt(["quest"]))
        self.assertNotIn("퀘스트 하네스", f[f.index("--system-prompt") + 1])

    def test_runner_source_wires_harness_and_plan(self):
        src = (Path(__file__).resolve().parent / "claude_runner.py").read_text(encoding="utf-8")
        self.assertEqual(src.count("harness=categories.harness_for(q) if tier == \"deep\" else \"\""), 2)
        self.assertIn('res["plan"] = categories.plan_for', src)

    def test_service_records_plan_and_dashboard_shows_it(self):
        svc = (Path(__file__).resolve().parent / "service.py").read_text(encoding="utf-8")
        self.assertIn('rec["plan"] = dict(res["plan"])', svc)
        self.assertIn('"local_only", "plan", "marks")', svc)
        js = (DASH / "app.js").read_text(encoding="utf-8")
        self.assertIn("function planChip", js)


if __name__ == "__main__":
    unittest.main()
