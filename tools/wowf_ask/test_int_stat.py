"""능력치(지능) 질문 오해석 수정 시험: 낱말 판별, 분류, 사전 조회, 도구 응답(stat_effect), 스레드 메모리 정책.
합성 질문·합성 스레드만 쓴다(실제 사용자 기록 없음). claude 실행 없음, 네트워크 없음.
"""
from __future__ import annotations

import json
import os
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "wowf_db"))

import wask.categories as C  # noqa: E402
import wask.claude_runner as cr  # noqa: E402
import wask.stat_effects as SE  # noqa: E402
import test_prefetch as tp  # noqa: E402
import test_tool_output as tto  # noqa: E402
import wask.thread_policy as TP  # noqa: E402

Q_TYPO = "냉기법사 에게 기능 1포인트 차이는 스킬 데미지에 어떤 영향을 주나요?"
Q_INT = "냉기 법사 에게 지능- 1포인트 차이는 스킬데미지에 어떤 영향을 주나요? (아이템선택시 참고용)"
Q_NEW = "냉법 에게 아이템 간 성능 차이 지능 포인트 1은 실제 어떤 영향을 미치나요? 스킬데미지관점 혹은 다른"
A_TALENT = ("질문의 '기능'은 특성으로 보고 답합니다. 냉기 특성 1포인트가 직접 주는 피해 증가는 특성마다 다르며, 피해에 직접 닿는 것은 얼음 파편과 산산조각입니다. "
            "[직접 피해] 얼음 파편(현재 2/5)은 냉기 주문이 치명타로 적중하면 보너스 피해가 늘어납니다.")


def base_q(text, thread=None, **kw):
    q = {"intent": "ask", "race": "Human", "faction": "Alliance", "class": "MAGE", "level": 28, "text": text}
    if thread is not None:
        q["thread"] = thread
    q.update(kw)
    return cr.validate_query(q)


def talent_thread():
    """1턴: 능력치 오타 질문이 특성 포인트 질문으로 풀린 스레드(합성). rq 는 모델이 쓴 해석 질문."""
    return {"turns": [{"q": Q_TYPO, "a": A_TALENT, "conf": "mid", "rq": "냉기 마법사 특성 1포인트 차이가 주문 피해에 주는 영향"}],
            "entities": {"s:11207": {"k": "s", "id": 11207, "n": "얼음 파편", "last": 1, "role": "answered"},
                         "s:11170": {"k": "s", "id": 11170, "n": "산산조각", "last": 1, "role": "answered"}}}


class StatWordTest(unittest.TestCase):
    def test_find_stat(self):
        for text in (Q_INT, Q_NEW, "지능 1포인트면 마나 얼마야", "지능이 오르면 뭐가 좋아?"):
            self.assertEqual(SE.find_stat(text), ("지능", "Intellect"), text)
        self.assertEqual(SE.find_stat("힘 3포인트 차이")[1], "Strength")

    def test_typo_only_with_number_and_point(self):
        self.assertEqual(SE.find_stat(Q_TYPO), ("지능", "Intellect"))      # '기능 1포인트' → 지능
        self.assertTrue(SE.has_typo(Q_TYPO))
        for text in ("이 애드온 기능 알려줘", "기능 포인트가 뭐야", "기능이 1개 있어", "냉기 특성 1포인트"):
            self.assertFalse(SE.has_typo(text), text)
            self.assertIsNone(SE.find_stat(text), text)

    def test_not_stat(self):
        for text in ("신비한 지능 몇 레벨에 배워?", "확장된 지능 특성", "지능적인 몹이야?", "힘들어 죽겠다", "체력 물약 어디서 팔아?",
                     "냉기 특성 1포인트 더 찍으면?", "특성 포인트 몇 개 남았어?"):
            self.assertFalse(SE.stat_effect_signal(text), text)

    def test_signal(self):
        for text in (Q_TYPO, Q_INT, Q_NEW, "지능 올리면 도움돼?", "정신력이 얼마나 중요해"):
            self.assertTrue(SE.stat_effect_signal(text), text)

    def test_strip_stat_points(self):
        self.assertNotIn("포인트", SE.strip_stat_points(Q_INT))
        self.assertIn("특성 1포인트", SE.strip_stat_points("냉기 특성 1포인트 + 지능 2포인트"))

    def test_particle_after_point_is_stripped(self):
        """'지능 1포인트는/가/당/의/에/로…'처럼 조사가 붙어도 능력치 포인트 표현이라 지우고, 특성 의도(talent)가 켜지지 않는다."""
        for text in ("지능 1포인트는 마나를 얼마나 올려?", "지능 1포인트가 스킬 데미지에 영향 있어?", "지능 1포인트당 마나 얼마야?", "지능 1포인트의 효과가 뭐야",
                     "지능 1포인트에 치명타 얼마야", "지능 1포인트로 마나 얼마나 올라?", "지능 한 포인트당 마나가 얼마야?", "지능 1포인트마다 치명타 얼마야",
                     "지능 2포인트씩 올리면 마나는?", "지능 1포인트도 의미 있어?"):
            self.assertNotIn("포인트", SE.strip_stat_points(text), text)
            self.assertTrue(SE.stat_effect_signal(text), text)
            self.assertEqual(SE.find_stat(text), ("지능", "Intellect"), text)
            self.assertNotIn("talent", C.tool_intents(text), text)
            self.assertNotIn("growth", C.plan_for(text).categories, text)
            self.assertIn("gear", C.plan_for(text).categories, text)

    def test_other_word_starting_with_point_is_not_stripped(self):
        """'포인트제'처럼 '포인트'로 시작하는 다른 낱말은 지우지 않는다."""
        self.assertIn("포인트제", SE.strip_stat_points("지능 1포인트제 효과"))
        self.assertIn("포인트제", SE.strip_stat_points("지능 포인트제 문서"))
        self.assertIsNone(SE.STAT_POINT_RE.search("지능 1포인트제 효과"))

    def test_talent_point_questions_stay_talent(self):
        for text in ("특성 1포인트 더 찍으면 뭐가 좋아?", "냉기 트리 포인트 어디에 써?", "talent point 어디에 써야 해?", "냉기 특성 1포인트는 뭐 찍어?"):
            self.assertEqual(SE.strip_stat_points(text), text, text)
            self.assertFalse(SE.stat_effect_signal(text), text)
            self.assertEqual(C.tool_intents(text), C.tool_intents(SE.strip_stat_points(text)), text)      # 능력치 처리가 특성 질문의 의도를 바꾸지 않는다
        for text in ("특성 1포인트 더 찍으면 뭐가 좋아?", "냉기 트리 포인트 어디에 써?"):
            self.assertIn("talent", C.tool_intents(text), text)
            self.assertIn("growth", C.plan_for(text).categories, text)

    def test_typo_needs_game_context(self):
        """'기능 N포인트/점'은 같은 질문에 게임·효과 낱말이 있을 때만 지능 오타로 고친다."""
        for text in ("새로운 기능 2포인트 업데이트", "애드온 기능 1포인트 개선", "기능 2점 추가", "신규 기능 1점 업데이트"):
            self.assertFalse(SE.has_typo(text), text)
            self.assertEqual(SE.normalize_typo(text), text, text)
            self.assertIsNone(SE.find_stat(text), text)
            self.assertFalse(SE.stat_effect_signal(text), text)
            self.assertNotIn("[능력치 안내]", C.harness_for(base_q(text)), text)
        for text in ("기능 1포인트 효과", Q_TYPO, "기능 1포인트가 마나에 영향 있어?", "기능 3점 치명타 차이"):
            self.assertTrue(SE.has_typo(text), text)
            self.assertEqual(SE.find_stat(text), ("지능", "Intellect"), text)
            self.assertTrue(SE.stat_effect_signal(text), text)


class ClassifyTest(unittest.TestCase):
    def test_stat_questions_are_gear_not_growth(self):
        for text in (Q_TYPO, Q_INT, Q_NEW):
            cats = C.plan_for(text).categories
            self.assertIn("gear", cats, text)
            self.assertNotIn("growth", cats, text)
            self.assertNotIn("talent", C.tool_intents(text), text)

    def test_talent_questions_unchanged(self):
        for text in ("냉기 특성 1포인트 더 찍으면 뭐가 좋아?", "특성 포인트 몇 개 남았어?"):
            self.assertIn("growth", C.plan_for(text).categories, text)
            self.assertIn("talent", C.tool_intents(text), text)

    def test_harness_notice(self):
        h = C.harness_for(base_q(Q_INT))
        self.assertIn("[능력치 안내]", h)
        self.assertIn("stat_effect", h)
        self.assertNotIn("오타", h)
        self.assertIn("'지능'의 오타", C.harness_for(base_q(Q_TYPO)))
        self.assertNotIn("[능력치 안내]", C.harness_for(base_q("냉기 특성 1포인트 더 찍으면 뭐가 좋아?")))
        sysp = cr.deep_system_prompt(local_mcp=True, wiki_mcp=True, harness=h)
        self.assertTrue(sysp.endswith(h + cr.TONE_PROMPT))                # 꼬리(캐시 접두 밖)에만 붙는다
        self.assertEqual(cr.deep_system_prompt(local_mcp=True, wiki_mcp=True), cr.deep_system_prompt(local_mcp=True, wiki_mcp=True, harness=""))


class PrefetchTest(unittest.TestCase):
    def test_stat_question_prefetches_stat_effect_not_talent(self):
        for text in (Q_TYPO, Q_INT):
            _, matches, calls, _ = tp.make(klass="MAGE").plan(text)
            tools = [(c.tool.rsplit("__", 1)[-1], c.args) for c in calls]
            self.assertNotIn("local_talent", [t for t, _ in tools], text)
            self.assertIn(("local_list", {"kind": "gear", "stat": "지능", "limit": 1}), tools, text)
            self.assertEqual(matches, [], text)                           # 이름 일치가 아니다(local_sufficient 판정에 영향 없음)

    def test_talent_question_still_prefetches_talent(self):
        _, _, calls, _ = tp.make(klass="MAGE").plan("냉기 특성 포인트 뭐 찍어?")
        self.assertIn("local_talent", [c.tool.rsplit("__", 1)[-1] for c in calls])


class StatEffectToolTest(tto.Base):
    def effect(self, stat="지능", **kw):
        err, d = self.call("local_list", {"kind": "gear", "slot": "손목", "stat": stat, "level_min": 50, "level_max": 60}, **kw)
        self.assertFalse(err, d)
        return d

    def test_intellect_effect_fields(self):
        d = self.effect(klass="MAGE", level=28)
        keys = list(d)
        self.assertEqual(keys[keys.index("filters") + 1], "stat_effect")  # filters 바로 뒤, items 보다 앞(사전 조회 블록이 뒤를 자르므로)
        self.assertLess(keys.index("stat_effect"), keys.index("items"))
        e = d["stat_effect"]
        self.assertEqual((e["stat"], e["known"], e["status"]), ("Intellect", True, "unverified"))
        self.assertIs(e["spell_power"]["direct"], False)
        mana = [x for x in e["effects"] if x["effect"] == "max_mana"][0]
        self.assertEqual(mana["per_point"], 15)
        crit = [x for x in e["effects"] if x["effect"] == "spell_crit_chance"][0]
        self.assertEqual(crit["at_player_level"], "확인하지 못함")           # 28레벨 환산율은 모른다(60레벨 참고치를 28레벨 값으로 쓰지 않는다)
        self.assertEqual(crit["reference"]["level"], 60)
        self.assertEqual(crit["reference"]["int_per_1pct"], [54, 59.5])
        self.assertTrue(e["unknown"])
        self.assertIn("answer_rule", e)
        self.assertNotIn("note", e)                                       # 사전 조회 블록이 note 키를 지운다

    def test_basis_texts_do_not_leak_working_process(self):
        e = self.effect(klass="MAGE", level=28)["stat_effect"]
        self.assertEqual(e["status"], "unverified")
        txt = json.dumps(e, ensure_ascii=False)
        for w in ("검색 결과 요약", "검색 요약", "열어서", "본문은 열지"):
            self.assertNotIn(w, txt, w)
        mana = [x for x in e["effects"] if x["effect"] == "max_mana"][0]
        self.assertIn("확인하지 못했", mana["basis"])
        self.assertEqual(mana["per_point"], 15)

    def test_level_60_mage_gets_value_and_other_class_has_no_reference(self):
        crit = [x for x in self.effect(klass="MAGE", level=60)["stat_effect"]["effects"] if x["effect"] == "spell_crit_chance"][0]
        self.assertEqual(crit["at_player_level"], [0.017, 0.019])
        crit = [x for x in self.effect(klass="PRIEST", level=28)["stat_effect"]["effects"] if x["effect"] == "spell_crit_chance"][0]
        self.assertIsNone(crit["reference"])
        self.assertEqual(crit["at_player_level"], "확인하지 못함")

    def test_unknown_stat_says_unknown(self):
        e = self.effect("힘")["stat_effect"]
        self.assertEqual((e["stat"], e["known"]), ("Strength", False))
        self.assertIn("확인하지 못했다", e["caveat"])
        self.assertNotIn("effects", e)

    def test_no_stat_no_field(self):
        err, d = self.call("local_list", {"kind": "gear", "slot": "손목", "level_min": 50, "level_max": 60})
        self.assertNotIn("stat_effect", d)

    def test_non_primary_stat_has_no_effect_field(self):
        self.assertNotIn("stat_effect", self.effect("방어도"))


class ThreadPolicyTest(unittest.TestCase):
    def block(self, text, thread=None):
        q = base_q(text, thread or talent_thread())
        return cr.build_prompt(q)

    def test_requery_hides_previous_answer_and_entities(self):
        self.assertEqual(TP.view(base_q("x", talent_thread())["thread"], Q_INT)[1]["mode"], "requery")
        p = self.block(Q_INT)
        self.assertIn(Q_TYPO, p)                                          # 이전 질문은 보인다
        self.assertNotIn("얼음 파편", p)                                    # 이전 답과 대상(entities)은 숨긴다
        self.assertNotIn("산산조각", p)
        self.assertIn("다시 물었다", p)
        self.assertIn("[질문] <<<" + Q_INT + ">>>", p)

    def test_rq_is_never_in_prompt(self):
        self.assertNotIn("주문 피해에 주는 영향", self.block(Q_INT))
        self.assertNotIn("주문 피해에 주는 영향", self.block("그럼 얼음 파편은 몇 랭크까지 있어?"))

    def test_stat_term_conflict_drops_memory(self):
        """재질문이 아니어도, 새 질문에 능력치 낱말이 있는데 이전 답이 그 낱말을 쓰지 않았으면(특성 이야기) 이전 맥락을 쓰지 않는다."""
        th = base_q("x", talent_thread())["thread"]
        self.assertEqual(TP.view(th, Q_NEW)[1]["mode"], "fresh")
        p = self.block(Q_NEW)
        self.assertNotIn("[이전 대화", p)
        self.assertNotIn("[이 대화에서 언급된 대상", p)
        self.assertNotIn("얼음 파편", p)

    def test_followup_keeps_memory(self):
        for text in ("그럼 얼음 파편은 몇 랭크까지 있어?", "그거 1포인트 더 찍으면 뭐가 달라져?", "아까 말한 산산조각은 어떤 효과야?"):
            th = base_q("x", talent_thread())["thread"]
            self.assertEqual(TP.view(th, text)[1]["mode"], "keep", text)
            p = self.block(text)
            self.assertIn("[이전 대화", p)
            self.assertIn("얼음 파편", p)
            self.assertIn("[이 대화에서 언급된 대상", p)

    def test_followup_with_stat_word_still_keeps(self):
        th = base_q("x", talent_thread())["thread"]
        self.assertEqual(TP.view(th, "그럼 지능은 어때?")[1]["mode"], "keep")

    def test_unrelated_independent_question_drops_memory(self):
        th = base_q("x", talent_thread())["thread"]
        self.assertEqual(TP.view(th, "아우버다인 상인은 뭐 팔아?")[1]["mode"], "fresh")
        p = self.block("아우버다인 상인은 뭐 팔아?")
        self.assertNotIn("[이전 대화", p)

    def test_related_independent_question_keeps_memory(self):
        th = base_q("x", talent_thread())["thread"]
        self.assertEqual(TP.view(th, "얼음 파편 랭크마다 치명타 피해가 얼마나 늘어?")[1]["mode"], "keep")

    def test_assumption_sentence_is_not_inherited(self):
        p = self.block("그럼 얼음 파편은 몇 랭크까지 있어?")
        self.assertNotIn("특성으로 보고 답합니다", p)                       # 해석 가정 문장은 다음 턴에 물려주지 않는다
        self.assertIn("냉기 특성 1포인트", p)                              # 나머지 답은 그대로

    def test_requery_threshold_keeps_same_frame_different_questions(self):
        """틀만 같은 다른 질문(유사도 0.67~0.75)은 재질문이 아니다. 원 사건 쌍(0.87)은 재질문이다."""
        import difflib
        self.assertGreaterEqual(TP.REQUERY_RATIO, 0.8)
        sq = TP._squash
        self.assertGreater(difflib.SequenceMatcher(None, sq(Q_TYPO), sq(Q_INT)).ratio(), 0.85)
        pairs = (("화염 법사 특성 추천", "냉기 법사 특성 추천"),
                 ("스톰윈드에서 다크샤이어 가는 길", "스톰윈드에서 아이언포지 가는 길"),
                 ("엘윈 숲 퀘스트 보상 좋은 순으로 추천", "엘윈 숲 퀘스트 추천"),
                 ("정신력 1포인트 효과는?", "지능 1포인트 효과"),
                 ("냉기 법사 특성 추천 그리고 이유", "냉기 법사 특성 추천"))
        for new, old in pairs:
            r = difflib.SequenceMatcher(None, sq(new), sq(old)).ratio()
            self.assertTrue(0.6 <= r < 0.8, (new, r))
            th = {"turns": [{"q": old, "a": "냉기 특성은 얼음 파편과 산산조각이 핵심입니다. 스톰윈드 길찾기 엘윈 숲 정신력 지능."}], "entities": []}
            self.assertNotEqual(TP.view(th, new)[1]["mode"], "requery", new)
        for new, old in (("냉기 법사 특성 추천", "냉기 법사 특성 추천"), ("냉법 특성 추천", "냉기 법사 특성 추천"), ("스톰윈드 마구간 어디야???", "스톰윈드 마구간 어디야")):
            th = {"turns": [{"q": old, "a": "답"}], "entities": []}
            self.assertEqual(TP.view(th, new)[1]["mode"], "requery", new)

    def test_assumption_sentences_only_are_stripped(self):
        """사용자·질문 해석을 밝힌 '~로 보고 답합니다' 꼴만 걷어내고, 수치·좌표·결과를 말하는 문장은 그대로 둔다."""
        for s in ("질문의 '기능'은 특성으로 보고 답합니다.", "당신이 마법사라고 가정하고 답합니다.", "플레이어를 28레벨 마법사로 가정하고 설명드립니다.",
                  "질문의 지능은 능력치로 해석해 답합니다."):
            self.assertEqual(TP.strip_assumptions(s + " 본문 문장입니다."), "본문 문장입니다.", s)
        for s in ("치명타율은 약 0.02%로 추정됩니다.", "위치는 (45, 30)으로 추정됩니다.", "이 정도면 정상 범위로 보고 있습니다.",
                  "이 길은 지하철 경로로 읽을 수 있는 구간입니다.", "이 순서로 이해하시면 쉽습니다.", "순서로 보고 드립니다.", "그 값으로 보고 답을 찾았습니다."):
            self.assertEqual(TP.strip_assumptions(s + " 다음 문장입니다."), s + " 다음 문장입니다.", s)
        self.assertEqual(TP.strip_assumptions("당신이 마법사라고 가정하고 답합니다."), "당신이 마법사라고 가정하고 답합니다.")   # 남는 문장이 없으면 원문 그대로

    def test_no_thread_is_noop(self):
        self.assertEqual(TP.view(None, Q_INT), (None, {"mode": "none"}))
        self.assertNotIn("[이전 대화", cr.build_prompt(base_q(Q_INT)))

    def test_view_does_not_mutate_input(self):
        th = base_q("x", talent_thread())["thread"]
        before = repr(th)
        TP.view(th, Q_INT)
        TP.view(th, "그럼 얼음 파편은?")
        self.assertEqual(repr(th), before)


REAL_DB = Path(os.environ.get("WOWF_REAL_DB") or HERE.parent.parent / "data" / "db" / "local.sqlite")


@unittest.skipUnless(REAL_DB.is_file(), "data/db/local.sqlite(또는 WOWF_REAL_DB) 없음")
class RealDbExceptionsTest(unittest.TestCase):
    """지능을 주문 공격력으로 바꾸는 주문·특성(예외)은 내 직업 것만 보인다(로컬 DB 설명 근거)."""

    def exceptions(self, klass):
        import wask.local_mcp as LM
        r = LM.LocalServer(REAL_DB, klass=klass, level=28).handle(
            {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
             "params": {"name": "local_list", "arguments": {"kind": "gear", "stat": "지능", "limit": 1}}})["result"]
        return json.loads(r["content"][0]["text"])["stat_effect"]["spell_power"]["exceptions"]

    def test_class_scoped_and_clean_text(self):
        mage = self.exceptions("MAGE")
        self.assertIn("비전 작렬", [x["name_ko"] for x in mage])
        self.assertNotIn("기민한 정신", [x["name_ko"] for x in mage])       # 주술사 특성
        self.assertTrue(all("$" not in x["text"] for x in mage))
        self.assertLessEqual(len(mage), 4)
        for x in self.exceptions("MAGE") + self.exceptions("SHAMAN") + self.exceptions("PALADIN"):
            self.assertIn("지능의", x["text"])                              # 핵심 문장이 잘리지 않고 들어 있다
            self.assertTrue(x["text"].endswith(("다.", "…")), x["text"])      # 문장 중간에서 끊기지 않는다
        self.assertEqual(self.exceptions("PRIEST"), [])
        self.assertEqual(self.exceptions(None), [])


class ClipSentenceTest(unittest.TestCase):
    def test_clip_at_sentence_boundary(self):
        short = "주문 공격력이 지능의 30%만큼 증가합니다."
        self.assertEqual(SE._clip_sentence(short), short)
        d = "가" * 100 + ". 시작합니다. 시전할 때마다 지능의 12%를 주문 공격력으로 얻습니다. " + "나" * 80 + "."
        self.assertEqual(SE._clip_sentence(d), "시전할 때마다 지능의 12%를 주문 공격력으로 얻습니다.")   # 지능의 문장을 앞세운다
        long_ = "앞 문장입니다. " + "아주 긴 설명이 이어지고 " * 20
        out = SE._clip_sentence(long_)
        self.assertLessEqual(len(out), SE.EXCEPTION_TEXT_MAX + 1)
        self.assertTrue(out.endswith("…") or out.endswith("."))


class EvalSetThreadTest(unittest.TestCase):
    def test_int_stat_set_loads_with_thread_and_passes_it_to_query(self):
        sys.path.insert(0, str(HERE / "bench"))
        import eval_common as EC
        st = EC.load_set(HERE / "bench" / "eval_int_stat.json")
        by = {q["id"]: q for q in st["questions"]}
        self.assertEqual(set(by), {"INT-001", "INT-002", "INT-003", "INT-004"})
        self.assertIsNone(by["INT-001"]["thread"])
        self.assertEqual(by["INT-002"]["thread"]["turns"][0]["q"], Q_TYPO)
        self.assertEqual(by["INT-002"]["question"], Q_INT)
        self.assertEqual(by["INT-003"]["question"], Q_NEW)
        q = base_q(by["INT-002"]["question"], by["INT-002"]["thread"])
        self.assertEqual(TP.view(q["thread"], q["text"])[1]["mode"], "requery")


if __name__ == "__main__":
    unittest.main()
