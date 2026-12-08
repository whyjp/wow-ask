"""질문 범주 분류, 연관성 판정(합쳐 답할지 쪼갤지), 범주별 하네스. 모델 호출 없음."""
import hashlib
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wask.categories as C  # noqa: E402
import wask.claude_runner as cr  # noqa: E402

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
        for frag in ("requires_all", "requires_any", "available=false", "blocked_by", "연퀘", "next_quest", "in_log", "in_log_complete",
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
        src = (Path(__file__).resolve().parent / "wask" / "claude_runner.py").read_text(encoding="utf-8")
        self.assertEqual(src.count("harness=categories.harness_for(q) if tier == \"deep\" else \"\""), 2)
        self.assertIn('res["plan"] = categories.plan_for', src)

    def test_service_records_plan_and_dashboard_shows_it(self):
        svc = (Path(__file__).resolve().parent / "wask" / "service.py").read_text(encoding="utf-8")
        self.assertIn('rec["plan"] = dict(res["plan"])', svc)
        self.assertIn('"local_only", "plan", "marks")', svc)
        js = (DASH / "app.js").read_text(encoding="utf-8")
        self.assertIn("function planChip", js)


_EVAL_SET = Path(__file__).resolve().parent / "bench" / "eval_capability.json"
_GOLDEN = Path(__file__).resolve().parent / "test_categories_golden.json"
_POSITIVE = {"CQ-049": "client_bug", "CQ-050": "account", "CQ-094": "dispute", "CQ-111": "account", "CQ-118": "addon_settings",
             "CQ-121": "account", "CQ-122": "account", "CQ-123": "account", "CQ-125": "launcher", "CQ-131": "dispute"}
# 일상 문장 40개: 게임 용어 속 신고·정지·핑·환불·박제·사기·밴·구독·해킹 등. 모두 신호 0건이어야 한다
_DAILY = [
    "신고 보상 퀘스트는 어디서 받아?", "환불 가능한 아이템이야 이거?", "구독 안 해도 레벨업은 할 수 있어?", "핑 높을 때 어떤 직업이 편해?",
    "보스 밴 당해서 던전 못 들어가는 거 맞아?", "박제된 몬스터는 어디 있어?", "마지막 보스가 사기인데 어떻게 깨?", "해킹 당한 줄 알았는데 렉이었어",
    "도적 은신 풀리면 정지 상태가 되나?", "냉기 법사 빙결 정지 시간이 몇 초야?", "사기 진작 버프 주는 NPC가 있어?", "밴시 레이드 보스 공략 알려줘",
    "구독자 많은 길드 어디야?", "광산 지역 핑 찍는 법 알려줘", "환불 불가 아이템도 상인한테 팔 수 있어?", "해킹 퀘스트 같은 거 포에버에도 있어?",
    "신고 접수 NPC가 있는 마을이 어디야?", "업데이트 이후 퀘스트 보상이 바뀌었어?", "패치 노트에서 전사 특성 바뀐 거 알려줘", "설치형 함정은 사냥꾼만 쓸 수 있어?",
    "접속 시간 보상은 없어?", "정지 마법진 퀘스트 선행이 뭐야?", "은행 위치만 빨리 알려줘", "인챈트 설정 바꾸면 효과가 초기화돼?",
    "특성 초기화 비용이 얼마야?", "먹이 주는 사냥꾼 펫 어디서 사?", "탱커가 어그로 못 잡고 튀면 어떻게 해?", "레벨 20인데 어디서 사냥해?",
    "파티 구하기 힘든 정예 퀘스트는 뭐가 있어?", "상인이 파는 가방 중에 제일 큰 거 뭐야?", "북쪽 항구 가는 배 어디서 타?", "오늘 점심 뭐 먹지",
    "비밀 상인 위치가 어디야?", "계정당 캐릭터 몇 개까지 만들 수 있어?", "마을 인증 NPC에게 말 걸면 뭐가 나와?", "서버 점검 끝나면 퀘스트 목록 다시 확인해야 해?",
    "골드 모으려면 채광이랑 약초 중에 뭐가 나아?", "사기꾼 로그 암살 특성 찍을까?", "경매장 수수료 얼마야?", "보상으로 받은 반지 팔아도 돼?",
]


class ScopeSignalTest(unittest.TestCase):
    """4-1 scope_signals: 범주와 독립, 순수 함수. 평가 세트는 repo 의 bench 파일을 읽어 id 로 고른다."""

    @classmethod
    def setUpClass(cls):
        d = json.loads(_EVAL_SET.read_text(encoding="utf-8"))
        cls.qs = {q["id"]: q["question"] for q in d["questions"]}

    def test_set_size(self):
        self.assertEqual(len(self.qs), 156)

    def test_positive_ten(self):
        for cid, kind in _POSITIVE.items():
            self.assertIn(kind, C.scope_signals(self.qs[cid]), cid)

    def test_negative_eval_set_zero_signals(self):
        bad = {i: C.scope_signals(t) for i, t in self.qs.items() if i not in _POSITIVE and C.scope_signals(t)}
        self.assertEqual(bad, {})

    def test_cq126_pinned_negative(self):
        self.assertEqual(C.scope_signals(self.qs["CQ-126"]), [])

    def test_daily_sentences_zero_signals(self):
        self.assertEqual(len(_DAILY), 40)
        self.assertEqual({t: C.scope_signals(t) for t in _DAILY if C.scope_signals(t)}, {})

    def test_bare_words_do_not_fire(self):
        for w in ("신고", "정지", "핑", "환불", "박제", "사기", "밴", "구독", "해킹"):
            self.assertEqual(C.scope_signals(w), [], w)
        self.assertEqual(C.scope_signals(""), [])
        self.assertEqual(C.scope_signals(None), [])

    def test_review_false_positives_stay_negative(self):
        for t in ("북미 서버 시세 비교는?", "북미 시간대로 레이드 시작은 몇 시?", "결제 수단 없이 골드로 살 수 있는 탈것은?",
                  "결제 오류 없이 우편으로 아이템 보내기"):
            self.assertEqual(C.scope_signals(t), [], t)

    def test_review_misses_are_positive(self):
        for t, k in (("런처가 업데이트하다 멈춰", "launcher"), ("파티장이 아이템 안 주고 나갔는데 신고 방법", "dispute"),
                     ("결제가 안 돼요", "account"), ("결제는 안 됨", "account")):
            self.assertIn(k, C.scope_signals(t), t)

    def test_game_word_guard(self):
        self.assertEqual(C.scope_signals("던전 접속 오류가 났을 때 보스가 안 나와"), [])


_REP_READ = ("플레이어의 현재 평판은 player_state(category=reputation, contains=진영 이름 일부)로 읽는다(grade 단계 이름, value/max 단계 안 수치, total 절대 수치, 만점은 확고한 동맹). "
             "단계는 grade 값을 글자 그대로 옮겨 쓰고, standing 번호는 말하지 않는다. grade 가 없으면 이름 없이 수치(value/max)만 쓰고, 수치는 현재값/구간최대로 병기한다. "
             "contains 로 안 나오면 contains 없이 다시 읽고, 데이터가 없거나 비어 있으면 모른다고 밝힌다. ")
_GROWTH_XP = ("지역 퀘스트 경험치로 레벨업까지 남은 %를 말할 때는 local_zone_xp 의 summary 값만 쓰고 몹 사냥 경험치는 포함하지 않았다고 밝힌다. ")
_SIT_NEW = ("travel=unknown 이면 이동 수단은 모른다고 쓴다. 후보 지역의 xp 는 null 이라 쓰지 않고, 지금 지역의 퀘스트 경험치는 local_zone_xp 값만 쓰며 "
            "몹 사냥 경험치는 포함하지 않았다고 밝힌다. ")
_SIT_OLD = "travel=unknown 이면 이동 수단은 모른다고 쓰고, 경험치 수치는 쓰지 않는다. "
_QUEST_8 = "8) 출처: status=community 는 '포에버 확인 전 커뮤니티 집계'라 쓰고 DB 표기와 게임이 다를 수 있다고 한다. '포에버에서 바뀌었다'는 확인된 출처가 있을 때만 쓴다. "
_QUEST_9 = '9) 순찰: roaming:true NPC는 한 점으로 단정하지 말고 route 의 패턴(순환/왕복/편도)·시작점·반환점으로 설명해 시점에 따라 위치가 다름을 알린다. 경로 없으면 이동을 지어내지 않는다. '
_QUEST_10 = '10) 제출 아이템: acquire 의 거래 가능·제작·드롭률로 빠른 길을 말하고 시세·경매장 관행은 출처 없이 단정하지 않는다. '


_SERIES_POSITIVE = {"CQ-057"}       # 평가 세트에서 연퀘 신호가 켜지는 유일한 문항(하이잘 연퀘 시작 위치 질문)


class SeriesNoticeTest(unittest.TestCase):
    """연퀘 신호(series_signal)와 안내(SERIES_NOTICE): 범주 하네스와 독립, 평가 세트에서는 CQ-057 하나만 켜진다."""

    @classmethod
    def setUpClass(cls):
        d = json.loads(_EVAL_SET.read_text(encoding="utf-8"))
        cls.qs = {q["id"]: q["question"] for q in d["questions"]}

    def test_only_expected_eval_questions_hit(self):
        self.assertEqual({i for i, t in self.qs.items() if C.series_signal(t)}, _SERIES_POSITIVE)

    def test_signal_words(self):
        for t in ("이 퀘 연퀘야?", "연속 퀘스트 전체 단계 알려줘", "퀘스트 체인 어디서 시작해", "이거 시작하는 방법", "퀘스트 루트 짜줘",
                  "선행퀘 뭐야", "후속 퀘스트 있어?", "이어지는 퀘스트 알려줘", "연쇄 퀘스트야?"):
            self.assertTrue(C.series_signal(t), t)
        for t in ("던전 루팅 순서", "장의사의 신부 완료했어?", "오늘 점심 뭐 먹지", "몇 레벨부터 가?",
                  "다음 퀘스트 뭐 하면 돼?", "레벨 20인데 다음 퀘 추천", "다음 퀘스트까지 경험치 얼마나 남았어"):   # '다음 퀘' 단독은 연퀘 신호가 아니다
            self.assertFalse(C.series_signal(t), t)

    def test_notice_short_and_points_to_tool(self):
        self.assertLessEqual(len(C.SERIES_NOTICE), 200)
        for w in ("local_quest_series", "progress", "player_state", "시작 유의점", "지역별 루트", "보상 요약",
                  "co_prereq_omitted", "최소값", "alt", "대안"):
            self.assertIn(w, C.SERIES_NOTICE)
        h = C.harness_for({"text": "장의사의 신부 연퀘 처음부터 알려줘"})
        self.assertIn("[퀘스트 하네스]", h)
        self.assertTrue(h.endswith(C.SERIES_NOTICE))
        self.assertNotIn(C.SERIES_NOTICE, C.harness_for({"text": "장의사의 신부 완료했어?"}))
        for t in ("냉기 특성 몇 단계까지 찍어?", "재봉 숙련 올리기 시작하는 방법"):     # 퀘스트 범주가 아니면 붙이지 않는다
            self.assertNotIn(C.SERIES_NOTICE, C.harness_for({"text": t}), t)

    def test_quest_harness_unchanged_within_budget(self):
        self.assertNotIn("local_quest_series", C.QUEST_HARNESS)          # 1000자 예산(994자)이라 퀘스트 하네스는 그대로 둔다
        self.assertLessEqual(len(C.QUEST_HARNESS), 1000)


class QuestShapeNoticeTest(unittest.TestCase):
    """퀘스트 답 골격(QUEST_SHAPE_NOTICE): 퀘스트 범주 자유 질문이면 범주 모듈 뒤에 한 번, 소제목 이름·순서를 고정한다(docs/36a 9.1절).
    프리셋과 NPC 부재 질문은 자기 답 구조가 있어 붙이지 않는다."""

    def test_text_short_and_lists_labels_in_order(self):
        n = C.QUEST_SHAPE_NOTICE
        self.assertLessEqual(len(n), 320)
        pos = [n.index(f"[{x}]") for x in C.QUEST_SHAPE_LABELS]
        self.assertEqual(pos, sorted(pos))
        self.assertEqual(len(set(C.QUEST_SHAPE_LABELS)), len(C.QUEST_SHAPE_LABELS))
        for w in ("첫 줄", "핵심 답", "이 순서로", "해당 없는 것은 뺀다", "한 번만", "토큰을 넣지 않", "'· '", "sections", "caveats"):
            self.assertIn(w, n)
        self.assertNotIn("{", n)

    def test_golden_bytes(self):
        """측정한 문구 바이트(docs/36a 9.1절 측정값의 전제). 의도한 변경이면 다시 재고 값을 올린다."""
        import hashlib
        self.assertEqual(C.QUEST_SHAPE_LABELS, ("진행 중", "받을 수 있음", "선행 필요", "받는 곳", "조건", "목표", "지역 비교", "순서",
                                                "보상", "완료", "주의"))
        self.assertEqual(f"{len(C.QUEST_SHAPE_NOTICE)}:{hashlib.sha256(C.QUEST_SHAPE_NOTICE.encode('utf-8')).hexdigest()}",
                         "293:5ac05a23c59ff8f971604c37fdaabe563aa2b2652404d135a33c60a5494de5c0")

    def test_placed_once_after_category_modules_only_for_quest(self):
        for t in ("엘윈 숲에 공주 잡아 오라는 퀘 어디서 받아?", "공주 구출 보상 반지 뭐 받는 게 나아?", "여기서 할 만한 퀘 뭐 있어?"):
            p = C.plan_for(t)
            self.assertIn("quest", p.categories, t)
            h = C.harness_for({"text": t})
            self.assertEqual(h.count("[퀘스트 답 골격]"), 1, t)
            self.assertTrue(h.startswith(C.harness_prompt(p.categories, p.mode) + C.QUEST_SHAPE_NOTICE), t)
        for t in ("통곡의 동굴 적정 레벨 몇이야?", "냉기 특성 몇 단계까지 찍어?"):
            self.assertNotIn("[퀘스트 답 골격]", C.harness_for({"text": t}), t)
        for cats in (["quest"], list(C.HARNESS)):           # 범주 모듈 조립 자체에는 들어가지 않는다(argv·해시 골든 불변)
            self.assertNotIn("[퀘스트 답 골격]", C.harness_prompt(cats), cats)

    def test_not_for_preset_or_npc_absent(self):
        self.assertIn("quest", C.PRESET["growth"])
        for intent in C.PRESET:
            self.assertNotIn("[퀘스트 답 골격]", C.harness_for({"text": "", "intent": intent}), intent)
        t = "마커스 조나단 퀘스트 받으러 왔는데 자리를 비웠어요"
        self.assertIn("quest", C.plan_for(t).categories)
        h = C.harness_for({"text": t})
        self.assertNotIn("[퀘스트 답 골격]", h)
        self.assertIn("[일반론]", h)

    def test_conditional_notices_follow_shape(self):
        h = C.harness_for({"text": "장의사의 신부 연퀘 처음부터 알려줘"})
        self.assertTrue(h.endswith(C.SERIES_NOTICE))
        self.assertLess(h.index("[퀘스트 답 골격]"), h.index("[연퀘 안내]"))


class ScopeNoticeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        d = json.loads(_EVAL_SET.read_text(encoding="utf-8"))
        cls.qs = {q["id"]: q["question"] for q in d["questions"]}

    def test_notice_text_and_length(self):
        self.assertLessEqual(len(C.SCOPE_NOTICE), 400)
        for w in ("범위 밖", "공식 고객지원", "원인 하나로 단정", "게임 정보"):
            self.assertIn(w, C.SCOPE_NOTICE)

    def test_signal_appends_notice_once_at_end(self):
        for cid in _POSITIVE:
            h = C.harness_for({"text": self.qs[cid]})
            self.assertTrue(h.endswith(C.SCOPE_NOTICE), cid)
            self.assertEqual(h.count("[범위 밖 고지]"), 1, cid)

    def test_notice_independent_of_category(self):
        # CQ-094 는 범주가 gear, CQ-125 는 범주 없음. 둘 다 같은 문단이 붙고 범주 하네스는 그 앞에 그대로 있다
        g = C.harness_for({"text": self.qs["CQ-094"]})
        self.assertIn("장비 하네스", g)
        self.assertEqual(g, C.harness_prompt(C.plan_for(self.qs["CQ-094"]).categories) + C.SCOPE_NOTICE)
        self.assertEqual(C.harness_for({"text": self.qs["CQ-125"]}), C.SCOPE_NOTICE)

    def test_no_signal_unchanged_vs_golden(self):
        """신호 없는 146문항: harness_for 가 notice 없이 harness_prompt 와 같고, 퀘스트 하네스가 없는 문항은 변경 전 sha256 과 같다."""
        golden = json.loads(_GOLDEN.read_text(encoding="utf-8"))
        n = nq = 0
        for cid, t in self.qs.items():
            if cid in _POSITIVE:
                continue
            h = C.harness_for({"text": t})
            p = C.plan_for(t)
            if C.mount_cost_signal(t):          # 탈것 비용 안내(범주와 독립 꼬리, CQ-035 하나). 빼면 변경 전과 같아야 한다
                self.assertEqual(cid, "CQ-035")
                self.assertTrue(h.endswith(C.MOUNT_COST_NOTICE), cid)
                h = h[:-len(C.MOUNT_COST_NOTICE)]
            if cid in _SERIES_POSITIVE:     # 연퀘 안내(docs/14 36절)는 연퀘 낱말 질문 끝에 한 번만 붙는다. 빼면 변경 전과 같아야 한다
                self.assertTrue(h.endswith(C.SERIES_NOTICE), cid)
                self.assertEqual(h.count(C.SERIES_NOTICE), 1, cid)
                h = h[: -len(C.SERIES_NOTICE)]
            if "quest" in p.categories:     # 퀘스트 답 골격: 범주 모듈 뒤 한 번(이 문항들은 프리셋·NPC 부재가 아니다). 빼면 변경 전과 같아야 한다
                self.assertTrue(h.endswith(C.QUEST_SHAPE_NOTICE), cid)
                h = h[: -len(C.QUEST_SHAPE_NOTICE)]
            self.assertEqual(h, C.harness_prompt(p.categories, p.mode), cid)
            if "quest" in p.categories:     # 4-3: 변경 전 해시 + QUEST_HARNESS 8번 문장만 추가. 그 문장을 빼면 변경 전과 같아야 한다
                self.assertEqual(h.count(_QUEST_8), 1, cid)
                self.assertEqual(h.count(_QUEST_9), 1, cid)
                self.assertEqual(h.count(_QUEST_10), 1, cid)
                # 용어 통일(연퀘): 옛 낱말로 되돌리면 골든과 같다
                # 8~10번 문장은 이어 붙어 있다. 셋을 빼면 골든과 같다(골든은 acquire 문장 추가와 앞 문장 단축 때 한 번 갱신)
                h = h.replace(_QUEST_8 + _QUEST_9 + _QUEST_10, "").replace("2) 연계: 연퀘는", "2) 연계: 체인은")
                nq += 1
            if "growth" in p.categories:        # 지역 퀘스트 경험치 도구(local_zone_xp): 성장 하네스 끝 문장 하나. 빼면 변경 전과 같아야 한다
                self.assertEqual(h.count(_GROWTH_XP), 1, cid)
                h = h.replace(_GROWTH_XP, "")
            if "situation" in p.categories:     # 같은 도구: 상황 하네스의 경험치 문장을 바꿨다. 옛 문장으로 되돌리면 변경 전과 같아야 한다
                self.assertEqual(h.count(_SIT_NEW), 1, cid)
                h = h.replace(_SIT_NEW, _SIT_OLD)
            if "location" in p.categories:      # 이동 질문 문장(local_route legs·map_name)만 추가. 빼면 변경 전과 같아야 한다
                self.assertEqual(h.count(C.LOCATION_ROUTE_NOTE), 1, cid)
                h = h.replace(C.LOCATION_ROUTE_NOTE, "")
                self.assertEqual(h.count(C.LOCATION_MONSTER_NOTE), 1, cid)       # 던전 보스·몬스터 기술 문장도 같은 방식으로 뺀다
                h = h.replace(C.LOCATION_MONSTER_NOTE, "")
            if "profession" in p.categories:    # 숙련 단계 상한 질문 문장(local_recipe_range) 하나. 빼면 변경 전과 같아야 한다
                self.assertEqual(h.count(C.PROFESSION_TIER_NOTE), 1, cid)
                h = h.replace(C.PROFESSION_TIER_NOTE, "")
            if "reputation" in p.categories:    # 평판 수집 수정: 현재 평판을 player_state 로 읽으라는 두 문장만 추가. 빼면 변경 전과 같아야 한다
                self.assertEqual(h.count(_REP_READ), 1, cid)
                h = h.replace(_REP_READ, "")
            self.assertEqual(hashlib.sha256(h.encode()).hexdigest()[:16], golden[cid], cid)
            n += 1
        self.assertEqual(n, 146)
        self.assertGreater(nq, 30)


class MountCostGoldenTest(unittest.TestCase):
    """탈것 비용 사례(HCAa1p-1 재조사). 평가 세트에서 신호가 켜지는 문항은 CQ-035 하나다(CQ-046 평판 상인, CQ-065 직업 탈것 퀘스트는 비용 질문이 아니다)."""

    @classmethod
    def setUpClass(cls):
        d = json.loads(_EVAL_SET.read_text(encoding="utf-8"))
        cls.qs = {q["id"]: q["question"] for q in d["questions"]}

    def test_eval_set_hits(self):
        self.assertEqual(sorted(i for i, t in self.qs.items() if C.mount_cost_signal(t)), ["CQ-035"])

    def test_cases(self):
        h = C.harness_for({"text": self.qs["CQ-035"]})
        self.assertIn("성장 하네스", h)                                   # 범주는 그대로, 안내는 꼬리
        self.assertTrue(h.endswith(C.MOUNT_COST_NOTICE))
        for t in ("말 타려면 골드 얼마?", "승마 훈련 비용 알려줘", "마운트 가격 얼마야", "탈것 사려면 얼마 모아야 돼?"):
            self.assertTrue(h := C.harness_for({"text": t}), t)
            self.assertIn("[탈것 비용 안내]", h, t)
        # 사건 HCAa1p-1 유형: 소지금 질문에는 탈것 낱말이 없어 안내가 켜지지 않는다(도구 응답의 종류 키가 이 경우를 맡는다)
        self.assertNotIn("[탈것 비용 안내]", C.harness_for({"text": "30레벨인데 소지금 7골드면 적은 편이야?"}))


class QuestSourceSentenceTest(unittest.TestCase):
    def test_quest_harness_source_sentence(self):
        self.assertIn("포에버 확인 전", C.QUEST_HARNESS)
        self.assertIn("DB 표기", C.QUEST_HARNESS)
        self.assertIn("확인된 출처", C.QUEST_HARNESS)
        base = C.QUEST_HARNESS.split("8) 출처")[0]
        self.assertLessEqual(len(C.QUEST_HARNESS) - len(base), 450)       # 8~10번 합계(각 문장 400자 이하 원칙을 합쳐도 지킨다)
        self.assertEqual(C.QUEST_HARNESS, base + _QUEST_8 + _QUEST_9 + _QUEST_10)

    def test_quest_harness_roaming_sentence(self):
        self.assertLessEqual(len(_QUEST_9), 400)
        for frag in ("roaming:true", "route", "순찰", "단정하지 말고", "순환/왕복/편도", "시작점·반환점", "시점에 따라 위치가 다름을 알린다", "지어내지 않는다"):
            self.assertIn(frag, _QUEST_9)
        self.assertNotIn(_QUEST_9, C.GROWTH_HARNESS + C.LOCATION_HARNESS)  # 퀘스트 범주에만 붙는다

    def test_quest_harness_acquire_sentence(self):
        """제출 아이템 빠른 완료 팁: DB 사실(acquire)만 근거, 시세와 커뮤니티 관행(4-4)은 출처 없이 단정하지 않는다. 길이 상한은 test_prompt_budget(1000자)."""
        self.assertLessEqual(len(_QUEST_10), 400)
        for frag in ("acquire", "거래 가능", "제작", "드롭률", "시세", "경매장 관행", "출처 없이 단정하지 않는다"):
            self.assertIn(frag, _QUEST_10)
        self.assertLessEqual(len(C.QUEST_HARNESS), 1000)
        self.assertNotIn("acquire", C.GROWTH_HARNESS + C.LOCATION_HARNESS + C.GEAR_HARNESS)
        self.assertNotRegex(_QUEST_10, r"\d+ ?(골드|실버|코퍼)")      # 가격 숫자 예시를 넣지 않는다


if __name__ == "__main__":
    unittest.main()
