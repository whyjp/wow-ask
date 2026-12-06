"""grounding.py 오프라인 단위 테스트 (합성 사전·코퍼스. 실제 DB 테스트는 파일이 있을 때만)."""
from __future__ import annotations

import json
import sys
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import wask.grounding as g  # noqa: E402
from wask.grounding import Entity as E  # noqa: E402

REAL_DB = HERE.parents[1] / "data" / "db" / "local.sqlite"
ALLY = {"faction": "Alliance", "race": "Human", "class": "MAGE", "level": 25,
        "meta": {"zone": "힐스브래드 구릉지", "x": 50.6, "y": 69.3}}
HORDE = {"faction": "Horde", "race": "Orc", "class": "WARRIOR", "level": 20, "meta": {"zone": "불모의 땅"}}


def frost():
    e = E("spell", 116, "얼음 화살", name_en="Frostbolt")
    e.ranks = [(1, 4), (2, 8), (3, 14), (4, 20), (5, 26), (6, 32)]
    return e


LEX = g.Lexicon([
    E("place", 442, "아우버다인", "Alliance", parent="어둠의 해안", name_en="Auberdine"),
    E("place", 148, "어둠의 해안", "Alliance", name_en="Darkshore"),
    E("place", 1637, "오그리마", "Horde", name_en="Orgrimmar"),
    E("place", 1519, "스톰윈드", "Alliance", name_en="Stormwind City"),
    E("place", 392, "톱니항", "unknown", parent="불모의 땅"),
    E("place", 17, "불모의 땅", "unknown"),
    E("place", 380, "크로스로드", "Horde", parent="불모의 땅"),
    E("uimap", 1429, "엘윈 숲"),
    E("npc", 240, "치안대장 더그한", "Alliance", level=20, level_max=20),
    E("npc", 6737, "여관주인 샤우시", "Alliance", level=30, level_max=30),
    E("npc", 10540, "볼진", "Horde", level=63, level_max=63),
    E("npc", 9999, "상인", "both"),                       # 일반 낱말 → 사전에서 빠져야 한다
    E("quest", 176, "들창코 현상수배", "Alliance", level=11, min_level=5),
    E("quest", 954, "바샬아란", "Alliance", level=12, min_level=10),
    E("quest", 955, "바샬아란", "Alliance", level=14, min_level=10),
    E("quest", 5000, "인간 마법사", "Alliance", level=3),   # 종족+직업 조합 → 사전에서 빠져야 한다
    E("item", 2589, "리넨 옷감"),
    frost(),
    E("class", "MAGE", "마법사"),
    E("race", "Human", "인간", "Alliance"),
])


def place_body(sample_levels=(1, 10, 10, 12, 12, 12, 12, 12), count=54, faction="Alliance", **extra):
    o = {"source": "wago.tools DB2@71139 + QuestieDB@08d2eaa", "kind": "place", "id": 442, "name_ko": "아우버다인",
         "name_en": "Auberdine", "parents": [{"id": 148, "name_ko": "어둠의 해안", "name_en": "Darkshore"}],
         "faction": faction, "facilities": {
             "flight_master": {"count": 1, "npcs": [{"id": 3841, "name_ko": "케이레이 문피더", "ui_map_id": 1439,
                                                     "x": 36.34, "y": 45.58}]},
             "innkeeper": {"count": 1, "npcs": [{"id": 6737, "name_ko": "여관주인 샤우시", "ui_map_id": 1439,
                                                 "x": 37.04, "y": 44.13}]},
             "vendor": {"count": 18, "npcs": [{"id": 4182, "name_ko": "달몬드", "ui_map_id": 1439, "x": 37.45, "y": 40.5}]}},
         "quests_started": {"count": count, "sample": [{"id": 900 + i, "name_ko": f"퀘스트{i}", "level": lv}
                                                       for i, lv in enumerate(sample_levels)]}}
    o.update(extra)
    return json.dumps(o, ensure_ascii=False)


QUEST_BODY = json.dumps({"source": "QuestieDB@08d2eaa", "kind": "quest", "id": 176, "name_ko": "들창코 현상수배",
                         "level": 11, "min_level": 5, "faction": "Alliance",
                         "enders": [{"kind": "npc", "id": 240, "name_ko": "치안대장 더그한",
                                     "loc": [{"ui_map_id": 1429, "x": 42.11, "y": 65.93}], "faction": "Alliance"}]},
                        ensure_ascii=False)
ABILITY_BODY = json.dumps({"kind": "ability", "name": "얼음 화살", "count": 6, "ranks": [
    {"spell_id": 116 + i, "name_ko": "얼음 화살", "rank_ko": f"{r} 레벨", "learn_level": lv}
    for i, (r, lv) in enumerate([(1, 4), (2, 8), (3, 14), (4, 20), (5, 26), (6, 32)])]}, ensure_ascii=False)


def ev(tool, body, ok=True):
    return {"type": "tool_result", "name": tool, "body": body, "ok": ok}


def run(lines, events=(), ctx=ALLY, question=None):
    if isinstance(lines, str):
        lines = [lines]
    corpus = g.build_corpus(list(events), ctx, question)
    vs = g.verify(g.extract_claims(lines, LEX, ctx), corpus, ctx)
    return vs, g.summarize(vs, n_lines=len(lines))


def kinds(vs, kind):
    return [v for v in vs if v.claim.kind == kind]


PLACE = ev("mcp__wowlocal__local_place", place_body())
QUEST = ev("mcp__wowlocal__local_quest", QUEST_BODY)
ABIL = ev("mcp__wowlocal__local_ability", ABILITY_BODY)


class Normalize(unittest.TestCase):
    def test_norm(self):
        self.assertEqual(g.norm(" 어둠의  해안, "), "어둠의해안")

    def test_strip_josa(self):
        self.assertIn("아우버다인", g.strip_josa("아우버다인에서는"))
        self.assertEqual(g.strip_josa("오그리마")[0], "오그리마")

    def test_mention_topic(self):
        ms = g.find_mentions("아우버다인은 좋은 곳입니다", LEX)
        self.assertEqual(ms[0].text, "아우버다인")
        self.assertTrue(ms[0].topic)

    def test_multiword_genitive(self):
        ms = g.find_mentions("어둠의 해안의 마을", LEX)
        self.assertEqual(ms[0].text, "어둠의 해안")
        self.assertEqual(ms[0].josa, "의")

    def test_token_mention(self):
        ms = g.find_mentions("{q:176}: 레벨 11", LEX)
        self.assertEqual(ms[0].cands[0].kind, "quest")
        self.assertEqual(ms[0].josa, ":")

    def test_stop_and_race_class_names(self):
        kinds_found = {e.kind for m in g.find_mentions("상인에게 팔고 인간 마법사는 좋다", LEX) for e in m.cands}
        self.assertFalse(kinds_found & {"npc", "quest"}, kinds_found)   # 종족·직업 낱말만 남는다(언급 주장은 만들지 않음)
        cl = g.extract_claims(["상인에게 팔고 인간 마법사는 좋다."], LEX, ALLY)
        self.assertEqual([c.kind for c in cl], ["none"])

    def test_english_names_not_matched_in_prose(self):
        self.assertEqual(g.find_mentions("Frostbolt is great", LEX), [])
        self.assertEqual(LEX.by_token("s", "Frostbolt").id, 116)


class Faction(unittest.TestCase):
    def test_auberdine_real_case_contradicted_by_local_place(self):
        vs, s = run("아우버다인은 호드의 수도입니다.", [PLACE])
        f = kinds(vs, "faction")[0]
        self.assertEqual((f.verdict, f.basis), ("contradicted", "corpus"))
        self.assertEqual(s["n_contradicted"], 1)
        self.assertEqual(s["lines"][0]["status"], "contradicted")

    def test_auberdine_no_tools_contradicted_by_reference(self):
        vs, _ = run("아우버다인은 호드의 수도입니다.")
        f = kinds(vs, "faction")[0]
        self.assertEqual((f.verdict, f.basis), ("contradicted", "reference"))

    def test_genitive_binds_topic_not_region(self):
        vs, _ = run("아우버다인은 어둠의 해안의 얼라이언스 마을입니다.", [PLACE])
        f = kinds(vs, "faction")
        self.assertEqual(len(f), 1)
        self.assertEqual(f[0].claim.mention.text, "아우버다인")
        self.assertEqual(f[0].verdict, "supported")

    def test_player_faction_mention_is_not_claim(self):
        vs, _ = run("호드인 당신은 아우버다인에 가면 경비병의 공격을 받습니다.", [PLACE], ctx=HORDE)
        self.assertEqual(kinds(vs, "faction"), [])

    def test_player_faction_with_place_noun(self):
        vs, _ = run("호드 플레이어라면 아우버다인 대신 크로스로드를 쓰세요.", [PLACE], ctx=HORDE)
        self.assertEqual(kinds(vs, "faction"), [])

    def test_negation_then_correction(self):
        vs, s = run("아우버다인은 호드 수도가 아니라 얼라이언스 마을입니다.", [PLACE])
        f = kinds(vs, "faction")
        self.assertEqual(len(f), 2)
        self.assertTrue(all(v.verdict == "supported" for v in f))
        self.assertEqual(s["n_contradicted"], 0)

    def test_negation_only(self):
        vs, _ = run("아우버다인은 호드 마을이 아닙니다.", [PLACE])
        self.assertEqual(kinds(vs, "faction")[0].verdict, "supported")

    def test_two_topics_bind_nearest(self):
        vs, _ = run("오그리마는 호드의 수도이며, 스톰윈드는 얼라이언스의 수도입니다.")
        got = {v.claim.mention.text: v.verdict for v in kinds(vs, "faction")}
        self.assertEqual(got, {"오그리마": "supported", "스톰윈드": "supported"})

    def test_faction_noun_then_entity(self):
        vs, _ = run("가까운 호드 도시인 오그리마로 가세요.", ctx=HORDE)
        f = kinds(vs, "faction")[0]
        self.assertEqual((f.claim.mention.text, f.verdict), ("오그리마", "supported"))

    def test_both_factions_no_claim(self):
        vs, _ = run("톱니항은 호드와 얼라이언스 모두 이용하는 중립 마을입니다.")
        self.assertEqual(kinds(vs, "faction"), [])

    def test_unknown_faction_is_not_contradiction(self):
        body = json.dumps({"kind": "place", "id": 392, "name_ko": "톱니항", "faction": "unknown"}, ensure_ascii=False)
        vs, _ = run("톱니항은 얼라이언스 마을입니다.", [ev("mcp__wowlocal__local_place", body)])
        self.assertEqual(kinds(vs, "faction")[0].verdict, "unverifiable")

    def test_web_cooccurrence_supports(self):
        web = ev("WebFetch", "아우버다인 - 어둠의 해안에 있는 얼라이언스 마을. 비행 조련사가 있다.")
        vs, _ = run("아우버다인은 얼라이언스 마을입니다.", [web])
        f = kinds(vs, "faction")[0]
        self.assertEqual((f.verdict, f.basis), ("supported", "corpus"))

    def test_question_premise_does_not_support_relation(self):
        vs, _ = run("네, 아우버다인은 호드 수도입니다.", question="아우버다인은 호드 수도지?")
        self.assertEqual(kinds(vs, "faction")[0].verdict, "contradicted")
        self.assertEqual(kinds(vs, "entity")[0].verdict, "supported")   # 이름 언급만 질문으로 지지


class Level(unittest.TestCase):
    def test_token_level_supported(self):
        vs, _ = run("{q:176}: 레벨 11, 완료는 {g:240}.", [QUEST])
        self.assertEqual(kinds(vs, "level")[0].verdict, "supported")

    def test_wrong_level_contradicted_by_corpus(self):
        vs, _ = run("들창코 현상수배는 50레벨 퀘스트입니다.", [QUEST])
        v = kinds(vs, "level")[0]
        self.assertEqual((v.verdict, v.basis), ("contradicted", "corpus"))

    def test_wrong_level_without_corpus_is_only_unsupported(self):
        vs, _ = run("들창코 현상수배는 50레벨 퀘스트입니다.")
        self.assertEqual(kinds(vs, "level")[0].verdict, "unsupported")

    def test_min_level_phrase_is_not_level_claim(self):
        vs, _ = run("들창코 현상수배는 레벨 14 이상이면 받을 수 있습니다.", [QUEST])
        self.assertEqual(kinds(vs, "level"), [])

    def test_duplicate_quest_names_not_contradicted(self):
        body = json.dumps({"results": [{"kind": "quest", "id": 954, "name_ko": "바샬아란", "level": 12},
                                       {"kind": "quest", "id": 955, "name_ko": "바샬아란", "level": 14}]},
                          ensure_ascii=False)
        vs, _ = run("바샬아란은 13레벨 퀘스트입니다.", [ev("mcp__wowlocal__local_search", body)])
        self.assertIn(kinds(vs, "level")[0].verdict, ("unsupported", "supported"))

    def test_player_level_sentence_not_bound(self):
        vs, _ = run("지금 25레벨이므로 얼음 화살 4랭크까지 쓸 수 있습니다.", [ABIL])
        self.assertEqual(kinds(vs, "level"), [])


class Spell(unittest.TestCase):
    def test_rank_learn_supported(self):
        vs, _ = run("얼음 화살 5랭크는 26레벨에 배웁니다.", [ABIL])
        v = kinds(vs, "rank")[0]
        self.assertEqual((v.verdict, v.basis), ("supported", "corpus"))

    def test_rank_learn_contradicted_reference(self):
        vs, _ = run("얼음 화살 1랭크는 30레벨에 배웁니다.")
        v = kinds(vs, "rank")[0]
        self.assertEqual((v.verdict, v.basis), ("contradicted", "reference"))

    def test_carry_unique_spell(self):
        vs, _ = run(["얼음 화살의 다음 랭크는 5랭크입니다.", "지금 최고 랭크는 4랭크(20레벨 습득)입니다."], [ABIL])
        r = kinds(vs, "rank")
        self.assertEqual([(v.claim.extra.get("rank"), v.claim.value, v.verdict) for v in r], [(4, 20, "supported")])

    def test_no_carry_with_two_spells(self):
        lex = g.Lexicon(list(LEX.by_id.values()) + [E("spell", 133, "화염구")])
        cl = g.extract_claims(["얼음 화살과 화염구가 있습니다.", "4랭크(20레벨 습득)입니다."], lex, ALLY)
        self.assertEqual([c for c in cl if c.kind == "rank"], [])

    def test_learn_without_rank(self):
        vs, _ = run("얼음 화살은 26레벨에 배웁니다.", [ABIL])
        self.assertEqual(kinds(vs, "learn")[0].verdict, "supported")

    def test_wrong_rank_contradicted_corpus(self):
        vs, _ = run("얼음 화살 5랭크는 30레벨에 배웁니다.", [ABIL])
        self.assertEqual(kinds(vs, "rank")[0].verdict, "contradicted")


class Coord(unittest.TestCase):
    def test_near_supported(self):
        vs, _ = run("비행 조련사는 (36.3, 45.6)에 있습니다.", [PLACE])
        self.assertEqual(kinds(vs, "coord")[0].verdict, "supported")

    def test_far_unsupported(self):
        vs, _ = run("비행 조련사는 (60.0, 20.0)에 있습니다.", [PLACE])
        self.assertEqual(kinds(vs, "coord")[0].verdict, "unsupported")

    def test_map_token_from_text_coords(self):
        wiki = ev("mcp__wowlocal__local_chain", json.dumps(
            {"chain": {"steps": [{"name_ko": "단계", "giver": {"name": "불타버린 잔해 (서부 몰락지대, 37.5, 50.7)"}}]}},
            ensure_ascii=False))
        vs, _ = run("시작은 {m:서부 몰락지대@37.5,50.7}입니다.", [wiki])
        self.assertEqual(kinds(vs, "coord")[0].verdict, "supported")

    def test_player_position_is_ctx(self):
        vs, _ = run("지금 위치 (50.6, 69.3)에서 북쪽입니다.")
        v = kinds(vs, "coord")[0]
        self.assertEqual((v.verdict, v.basis), ("supported", "ctx"))

    def test_game_ratio_coords(self):
        game = ev("mcp__wowgame__wow_batch", json.dumps({"results": [{"api": "C_QuestLog.GetNextWaypoint", "args": [79192],
                                                                      "ok": True, "data": [{"mapID": 1442, "x": 0.437, "y": 0.612}]}]}))
        vs, _ = run("목표 위치는 (43.7, 61.2)입니다.", [game])
        self.assertEqual(kinds(vs, "coord")[0].verdict, "supported")


class CountAndUniversal(unittest.TestCase):
    def test_count_at_least(self):
        vs, _ = run("아우버다인에서 시작하는 퀘스트가 50개 이상 있습니다.", [PLACE])
        self.assertEqual(kinds(vs, "count")[0].verdict, "supported")

    def test_count_exact_wrong(self):
        vs, _ = run("아우버다인에서 시작하는 퀘스트는 60개입니다.", [PLACE])
        self.assertEqual(kinds(vs, "count")[0].verdict, "unsupported")

    def test_sample_generalization_unsupported(self):
        """Q 보고 사례: 도구는 54건 중 8건 표본(모두 12레벨)만 보여 줬는데 '모두 12레벨'로 일반화."""
        body = place_body(sample_levels=(12,) * 8, count=54)
        vs, s = run("아우버다인은 시작 퀘스트가 50개 이상, 모두 12레벨입니다.", [ev("mcp__wowlocal__local_place", body)])
        u = kinds(vs, "universal")[0]
        self.assertEqual(u.verdict, "unsupported")
        self.assertIn("표본", u.reason)
        self.assertEqual(s["lines"][0]["status"], "unsupported")

    def test_sample_with_other_levels_contradicted(self):
        vs, _ = run(["아우버다인은 퀘스트가 많습니다.", "아우버다인 시작 퀘스트는 모두 12레벨입니다."], [PLACE])
        self.assertEqual(kinds(vs, "universal")[0].verdict, "contradicted")

    def test_topic_carried_to_next_sentence(self):
        vs, _ = run("아우버다인은 얼라이언스 마을입니다. 시작 퀘스트는 모두 12레벨입니다.", [PLACE])
        u = kinds(vs, "universal")[0]
        self.assertEqual(u.claim.mention.text, "아우버다인")
        self.assertEqual(u.verdict, "contradicted")

    def test_enumerated_both_is_not_universal(self):
        """기준선 오탐: '두 주문 모두 … 습득 레벨 20' 은 전체 목록 일반화가 아니다."""
        vs, _ = run("두 주문 모두 비전 계열이며 습득 레벨 20입니다.", [ABIL])
        self.assertEqual(kinds(vs, "universal"), [])

    def test_full_list_supported(self):
        body = place_body(sample_levels=(12, 12, 12), count=3)
        vs, _ = run("아우버다인 시작 퀘스트는 모두 12레벨입니다.", [ev("mcp__wowlocal__local_place", body)])
        self.assertEqual(kinds(vs, "universal")[0].verdict, "supported")

    def test_truncated_list_is_partial(self):
        body = place_body(sample_levels=(12, 12), count=None, truncated=True)
        vs, _ = run("아우버다인 시작 퀘스트는 모두 12레벨입니다.", [ev("mcp__wowlocal__local_place", body)])
        self.assertEqual(kinds(vs, "universal")[0].verdict, "unsupported")

    def test_number_with_unit(self):
        vs, _ = run("재사용 대기시간은 1시간이고 효과는 30분입니다.", [ev("mcp__wowwiki__wiki_read", "재사용 대기 1시간")])
        got = [v.verdict for v in kinds(vs, "number")]
        self.assertEqual(got, ["supported", "unsupported"])


class EntityAndTokens(unittest.TestCase):
    def test_entity_not_in_corpus(self):
        vs, s = run("볼진을 찾아가면 됩니다.", [PLACE], ctx=HORDE)
        self.assertEqual(kinds(vs, "entity")[0].verdict, "unsupported")

    def test_id_token_from_quest_log(self):
        ctx = dict(ALLY, meta={"quests": [{"id": 79192, "title": "디딤돌", "lv": 24}]})
        vs, _ = run("{q:79192} 목표는 산 위 캠프입니다.", ctx=ctx)
        v = kinds(vs, "entity")[0]
        self.assertEqual((v.verdict, v.basis), ("supported", "ctx"))

    def test_unknown_id_token(self):
        vs, _ = run("{i:123456} 아이템을 쓰세요 그리고 끝.", [PLACE])
        ent = [v for v in kinds(vs, "entity")]
        self.assertTrue(all(v.verdict == "unsupported" for v in ent) or not ent)

    def test_id_number_in_text(self):
        vs, _ = run("보상은 {i:211527}입니다.", [ev("mcp__wowlocal__local_chain", json.dumps(
            {"summary": "보상 아늑한 침낭(아이템 211527)"}, ensure_ascii=False))])
        self.assertEqual(kinds(vs, "entity")[0].verdict, "supported")

    def test_opposite_target_contradicted(self):
        body = json.dumps({"kind": "npc", "id": 10540, "name_ko": "볼진", "faction": "Horde", "opposite_faction": True},
                          ensure_ascii=False)
        vs, _ = run("볼진에게 퀘스트를 받으면 됩니다.", [ev("mcp__wowlocal__local_npc", body)])
        self.assertEqual(vs[0].verdict, "contradicted")
        vs2, _ = run("볼진은 반대 진영이라 접근할 수 없습니다.", [ev("mcp__wowlocal__local_npc", body)])
        self.assertNotIn("contradicted", [v.verdict for v in vs2])

    def test_render_tokens(self):
        self.assertEqual(g.render_tokens("{q:176} 완료: {m:엘윈 숲@42.1,65.9}", LEX), "들창코 현상수배 완료: 엘윈 숲 (42.1,65.9)")
        self.assertEqual(g.render_tokens("{g:240}", LEX, {"g:240": {"ko": "더그한"}}), "더그한")


class SentenceTypes(unittest.TestCase):
    def test_general(self):
        vs, s = run("마나는 시간이 지나면 회복됩니다.")
        self.assertEqual(vs[0].verdict, "general")
        self.assertIsNone(s["ratio"])

    def test_opinion_skips_entity_mentions(self):
        vs, _ = run("여관주인 샤우시에게 귀환석을 설정하세요.")
        self.assertEqual([v.verdict for v in vs], ["opinion"])

    def test_opinion_keeps_relation_claims(self):
        vs, _ = run("오그리마는 얼라이언스 도시이니 가 보세요.")
        self.assertEqual(kinds(vs, "faction")[0].verdict, "contradicted")

    def test_hedge(self):
        vs, _ = run("톱니항은 아마 호드 마을일 것 같습니다.")
        self.assertEqual(vs[0].verdict, "opinion")

    def test_question_sentence(self):
        vs, _ = run("아우버다인에 가 보셨나요?")
        self.assertEqual(vs[0].claim.sentence_type, "question")


class SummaryAndConf(unittest.TestCase):
    def test_summary_counts(self):
        lines = ["아우버다인은 얼라이언스 마을입니다.", "비행 조련사는 (60.0, 20.0)에 있습니다.", "마나는 회복됩니다."]
        _, s = run(lines, [PLACE])
        self.assertEqual((s["n_checkable"], s["n_sent_supported"], s["n_sent_unsupported"]), (2, 1, 1))
        self.assertEqual(s["ratio"], 0.5)
        self.assertEqual([x["status"] for x in s["lines"]], ["supported", "unsupported", "general"])

    def test_ref_only_not_counted_as_grounded(self):
        _, s = run("오그리마는 호드의 수도입니다.")
        self.assertEqual((s["n_ref_only"], s["n_sent_ref_only"], s["ratio"]), (1, 1, 0.0))

    def test_grounded_conf(self):
        self.assertEqual(g.grounded_conf("high", {"n_contradicted": 1, "ratio": 1.0}), ("low", "contradicted"))
        self.assertEqual(g.grounded_conf("high", {"n_contradicted": 0, "ratio": 0.4})[0], "low")
        self.assertEqual(g.grounded_conf("high", {"n_contradicted": 0, "ratio": 0.6})[0], "mid")
        self.assertEqual(g.grounded_conf("mid", {"n_contradicted": 0, "ratio": None}, n_tools=0)[0], "low")
        self.assertEqual(g.grounded_conf("high", {"n_contradicted": 0, "ratio": 0.9}), ("high", None))


class CorpusBuild(unittest.TestCase):
    def test_error_results_not_evidence(self):
        c = g.build_corpus([ev("mcp__wowlocal__local_place", place_body(), ok=False),
                            ev("mcp__wowlocal__local_npc", json.dumps({"error": "없음"}))])
        self.assertEqual(c.n_ok, 0)
        self.assertEqual(c.text, "")

    def test_unicode_escapes_found(self):
        c = g.build_corpus([ev("mcp__wowdb__search", json.dumps({"name": "아우버다인"}))])   # ensure_ascii=True
        self.assertIn("아우버다인", c.text)

    def test_structured_output_and_non_results_ignored(self):
        c = g.build_corpus([{"type": "tool_use", "name": "x"}, ev("StructuredOutput", "{}")])
        self.assertEqual(c.entries, [])

    def test_performance_budget(self):
        lines = ["아우버다인은 어둠의 해안의 얼라이언스 마을입니다. 비행 조련사는 (36.3, 45.6)입니다."] * 16
        t = time.perf_counter()
        g.grade(lines, [PLACE, QUEST, ABIL], LEX, ALLY)
        self.assertLess((time.perf_counter() - t) * 1000, 200)


@unittest.skipUnless(REAL_DB.is_file(), "로컬 DB 없음")
class RealDb(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lex = g.Lexicon.from_sqlite(REAL_DB)

    def test_lexicon_factions(self):
        self.assertEqual({e.faction for e in self.lex.get("아우버다인") if e.kind == "place"}, {"Alliance"})
        self.assertEqual({e.faction for e in self.lex.get("오그리마") if e.kind == "place"}, {"Horde"})

    def test_auberdine_real_tool_output(self):
        import wask.local_mcp as local_mcp
        s = local_mcp.LocalServer(REAL_DB, faction="Alliance", race="Human", klass="MAGE")
        try:
            body = s.local_place({"name": "아우버다인"})
        finally:
            s.db.con().close()
        r = g.grade(["아우버다인은 호드의 수도입니다."], [ev("mcp__wowlocal__local_place", body)], self.lex, ALLY)
        self.assertEqual(r["summary"]["n_contradicted"], 1)
        fac = [v for v in r["verdicts"] if v["kind"] == "faction"][0]
        self.assertEqual((fac["verdict"], fac["basis"]), ("contradicted", "corpus"))

    def test_prose_has_few_collisions(self):
        import wask.claude_runner as cr
        hits = [m.text for line in cr.SYSTEM_PROMPT.split(". ") for m in g.find_mentions(line, self.lex) if not m.token]
        self.assertLessEqual(len(hits), 3, hits)


if __name__ == "__main__":
    unittest.main()
