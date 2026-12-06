"""계약 22.2: 진행 단계와 확인된 사실(progress.py), 깊은 답 근거 규칙과 conf 강등 (claude 실행 없음)."""
import io
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wask.claude_runner as cr  # noqa: E402
import wask.progress as pg  # noqa: E402

ALLY = {"faction": "Alliance", "race": "Human", "class": "MAGE"}
HORDE = {"faction": "Horde", "race": "Orc", "class": "MAGE"}


def place(fac="Alliance", **kw):
    return json.dumps({"source": "wago+QuestieDB", "kind": "place", "id": 442, "name_ko": "아우버다인", "name_en": "Auberdine",
                       "parents": [{"id": 148, "name_ko": "어둠의 해안"}], "faction": fac,
                       "facilities": {"flight_master": {"count": 1}, "innkeeper": {"count": 1}},
                       "coords_approx": {"ui_map_id": 1439, "x": 37.4, "y": 43.9}, **kw}, ensure_ascii=False)


class StageTest(unittest.TestCase):
    def test_transitions_labels_and_steps(self):
        t = pg.StageTracker(clock=lambda: 0.0)
        self.assertEqual((t.stage, t.label, t.n), ("plan", "질문 분석", 0))
        self.assertTrue(t.on_event({"type": "tool_use", "id": "a", "name": "mcp__wowlocal__local_place",
                                    "input": '{"name": "아우버다인"}'}))
        self.assertEqual((t.stage, t.label), ("lookup", "로컬 DB에서 아우버다인 확인"))
        t.on_event({"type": "tool_use", "id": "b", "name": "mcp__wowfstate__player_state", "input": "{}"})
        t.on_event({"type": "tool_use", "id": "c", "name": "WebSearch", "input": '{"query": "내 질문 원문 비밀"}'})
        self.assertEqual((t.stage, t.label), ("web", "웹에서 검색"))     # 검색어는 라벨에 넣지 않는다
        t.on_event({"type": "tool_use", "id": "d", "name": "wowdb.search", "input": "{}"})
        t.on_event({"type": "tool_use", "id": "e", "name": "mcp__wowgame__wow_batch", "input": "{}"})
        t.on_event({"type": "tool_use", "id": "f", "name": "StructuredOutput", "input": "{}"})
        self.assertEqual((t.stage, t.label, t.n), ("compose", "답변을 정리하는 중", 5))
        self.assertEqual(t.steps, ["질문 분석", "로컬 DB에서 아우버다인 확인", "저장된 내 정보 확인", "웹에서 검색",
                                   "wowdb에서 확인", "게임에서 직접 확인"])
        self.assertFalse(t.on_event({"type": "text", "text": "x"}))
        self.assertEqual(t.tool_name("c"), "WebSearch")

    def test_steps_capped_and_label_len(self):
        t = pg.StageTracker()
        for i in range(10):
            t.on_event({"type": "tool_use", "id": str(i), "name": "WebSearch" if i % 2 else "WebFetch", "input": "{}"})
        self.assertLessEqual(len(t.steps), pg.MAX_STEPS)
        t.on_event({"type": "tool_use", "id": "x", "name": "mcp__wowlocal__local_npc", "input": json.dumps({"name": "가" * 80})})
        self.assertLessEqual(len(t.label), pg.MAX_LABEL)


class FactTemplateTest(unittest.TestCase):
    def test_place_with_faction_and_ref(self):
        f = pg.facts_from_tool_result("mcp__wowlocal__local_place", place(), ALLY)
        self.assertEqual(f[0]["text"], "아우버다인: 어둠의 해안의 얼라이언스 지역, 시설 비행 조련사, 여관주인 (자료: 로컬 DB)")
        self.assertEqual((f[0]["kind"], f[0]["src"]), ("place", "local"))
        self.assertEqual(f[0]["ref"], {"k": "m", "n": "아우버다인", "ko": "아우버다인", "map": 1439, "x": 37.4, "y": 43.9})
        # 장소의 진영은 사실이다: 호드 캐릭터에게도 '얼라이언스 지역'으로 알린다(필터는 NPC/퀘스트에만)
        self.assertIn("얼라이언스 지역", pg.facts_from_tool_result("mcp__wowlocal__local_place", place(), HORDE)[0]["text"])

    def test_unknown_faction_not_stated(self):
        f = pg.facts_from_tool_result("mcp__wowlocal__local_place", place("unknown"), ALLY)
        self.assertEqual(f[0]["text"].split(",")[0], "아우버다인: 어둠의 해안의 지역")
        self.assertNotIn("unknown", f[0]["text"])
        bare = json.dumps({"kind": "place", "name_ko": "어딘가", "faction": "unknown"}, ensure_ascii=False)
        self.assertEqual(pg.facts_from_tool_result("mcp__wowlocal__local_place", bare, ALLY), [])

    def test_npc_quest_filters(self):
        npc = {"kind": "npc", "id": 6086, "name_ko": "아우버다인 파수병", "faction": "Alliance",
               "locations": [{"ui_map_id": 1439, "x": 36.71, "y": 44.2}, {"ui_map_id": 1439, "x": 1, "y": 1}]}
        f = pg.facts_from_tool_result("mcp__wowlocal__local_npc", json.dumps(npc, ensure_ascii=False), ALLY)
        self.assertEqual(f[0]["text"], "아우버다인 파수병: 지도 ID 1439 (36.7, 44.2) (자료: 로컬 DB)")
        self.assertEqual(f[0]["ref"]["k"], "g")
        self.assertEqual(pg.facts_from_tool_result("mcp__wowlocal__local_npc",
                                                   json.dumps({**npc, "opposite_faction": True}), HORDE), [])
        self.assertEqual(pg.facts_from_tool_result("mcp__wowlocal__local_npc", json.dumps(npc), HORDE), [])  # ctx 진영 대조
        q = {"kind": "quest", "id": 976, "name_ko": "아우버다인으로의 보급품", "level": 24, "faction": "Alliance",
             "starters": [{"kind": "npc", "id": 1, "name_ko": "피로 아이언핸드"}]}
        self.assertEqual(pg.facts_from_tool_result("mcp__wowlocal__local_quest", json.dumps(q), ALLY)[0]["text"],
                         "아우버다인으로의 보급품: 레벨 24, 시작 피로 아이언핸드 (자료: 로컬 DB)")
        self.assertEqual(pg.facts_from_tool_result("mcp__wowlocal__local_quest", json.dumps({**q, "race_ok": False}), ALLY), [])

    def test_ability_spell_chain_game(self):
        ab = {"kind": "ability", "name": "얼음 화살", "ranks": [{"name_ko": "얼음 화살", "rank_ko": "레벨 1", "learn_level": 4},
                                                            {"name_ko": "얼음 화살", "rank_ko": "레벨 2", "learn_level": 8}]}
        self.assertEqual(pg.facts_from_tool_result("mcp__wowlocal__local_ability", json.dumps(ab), ALLY)[0]["text"],
                         "얼음 화살: 습득 1랭크 4레벨, 2랭크 8레벨 (자료: 로컬 DB)")
        sp = {"kind": "spell", "data": {"name_ko": "서리 회오리", "abilities": [{"learn_level": 10}]}}
        self.assertIn("습득 레벨 10", pg.facts_from_tool_result("mcp__wowlocal__local_spell", json.dumps(sp), ALLY)[0]["text"])
        body = json.dumps({"results": [{"api": "C_QuestLog.GetNextWaypoint", "args": [79192], "ok": True,
                                        "data": [1442, 0.437, 0.612]}]})
        g = pg.facts_from_tool_result("mcp__wowgame__wow_batch", body, {**ALLY, "quests": [{"id": 79192, "title": "디딤돌"}]})
        self.assertEqual(g[0]["text"], "디딤돌 목표 위치: 지도 ID 1442 (43.7, 61.2) (자료: 게임 클라이언트)")

    def test_no_facts_for_state_web_errors_unknown(self):
        for name, body in (("mcp__wowfstate__player_state", json.dumps({"category": "quests", "records": [1, 2]})),
                           ("WebFetch", "아우버다인은 호드의 수도"), ("wowdb.search", "{}"),
                           ("mcp__wowlocal__local_place", "not json"),
                           ("mcp__wowlocal__local_search", json.dumps({"query": "x", "results": []}))):
            self.assertEqual(pg.facts_from_tool_result(name, body, ALLY), [], name)

    def test_book_accumulates_dedupes_caps(self):
        b = pg.FactBook(ALLY)
        self.assertTrue(b.add("mcp__wowlocal__local_place", place()))
        self.assertFalse(b.add("mcp__wowlocal__local_place", place()))          # 중복
        for i in range(10):
            b.add("mcp__wowlocal__local_quest", json.dumps({"kind": "quest", "id": i + 1, "name_ko": f"퀘{i}", "level": 5}))
        self.assertEqual(len(b.facts()), pg.MAX_FACTS)
        self.assertEqual(b.facts()[0]["text"][:5], "아우버다인")              # 먼저 나온 사실 유지
        self.assertTrue(all(len(x["text"]) <= pg.MAX_FACT_CHARS and "ref" not in x for x in b.facts()))
        self.assertEqual(b.refs()[0]["k"], "m")

    def test_progress_combo_and_error_bodies(self):
        p = pg.Progress(ALLY, clock=lambda: 0.0)
        p.on_event({"type": "tool_use", "id": "a", "name": "mcp__wowlocal__local_place", "input": '{"name": "아우버다인"}'})
        self.assertFalse(p.on_event({"type": "tool_result", "id": "a", "ok": False, "name": "", "body": place()}))
        self.assertTrue(p.on_event({"type": "tool_body", "id": "a", "name": "", "body": place()}))  # 이름은 id 로 찾는다
        snap = p.snapshot()
        self.assertEqual(snap["progress"]["label"], "로컬 DB에서 아우버다인 확인")
        self.assertEqual(len(snap["facts"]), 1)
        self.assertEqual(snap["factrefs"][0]["n"], "아우버다인")


class DeepRulesTest(unittest.TestCase):
    def test_evidence_prompt_in_deep(self):
        p = cr.deep_system_prompt(local_mcp=True)
        for frag in ("근거 규칙", "고유명사", "도구 조회 결과나 [캐릭터], 저장된 플레이어 정보에 근거가 있을 때만 단정",
                     "진영 규칙은 플레이어 진영에 맞는 항목을 고르는 용도이지", "질문에 답하는 데 쓰이지 않는 진행 중 퀘스트",
                     "conf 보정", "5번 이하", f"{cr.PLACE_TOOL} 한 번으로 시작"):
            self.assertIn(frag, p)
        self.assertIn("description", cr.SCHEMA["properties"]["conf"])

    def test_level_and_entrance_prompt(self):
        p = cr.deep_system_prompt(local_mcp=True)
        for frag in ("local_place의 level_range", "local_dungeon의 level_range와 entrances", "community(OpenMap",
                     "approx 좌표는 근사"):
            self.assertIn(frag, p)

    def test_local_place_conditional(self):
        has = '"local_place"' in (Path(cr.__file__).parent / "local_mcp.py").read_text(encoding="utf-8")
        self.assertEqual(f"mcp__{cr.LOCAL_NAME}__local_place" in cr.LOCAL_TOOLS, has)
        self.assertEqual(cr.PLACE_TOOL, "local_place" if has else "local_search")

    def test_max_turns_flag(self):
        self.assertNotIn("--max-turns", cr.build_cmd("p", max_turns=None))
        c = cr.build_cmd("p", max_turns=12)
        self.assertEqual(c[c.index("--max-turns") + 1], "12")
        self.assertNotIn("--max-turns", cr.build_cmd("p", tier="fast", max_turns=12))

    def _stream(self, events, structured):
        lines = [json.dumps(e, ensure_ascii=False) for e in events] + [
            json.dumps({"type": "result", "is_error": False, "structured_output": structured})]

        class P:
            returncode = 0

            def __init__(self, *a, **k):
                self.stdout = io.StringIO("\n".join(lines) + "\n")
                self.stderr = io.StringIO("")

            def wait(self):
                return 0

            def kill(self):
                pass
        got = []
        r = cr.ask({"intent": "ask", "race": "Human", "faction": "Alliance", "class": "MAGE", "level": 25, "text": "아우버다인?"},
                   on_event=got.append, popen=P)
        return r, got

    def test_conf_demoted_without_tools_and_tool_body_event(self):
        r, _ = self._stream([], {"lines": ["아우버다인은 호드의 수도"], "conf": "high"})
        self.assertEqual((r["conf"], r.get("conf_demoted"), r.get("conf_from")), ("low", True, "high"))
        use = {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "t1", "name": "mcp__wowlocal__local_place",
                                                              "input": {"name": "아우버다인"}}]}}
        res = {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t1",
                                                         "content": [{"type": "text", "text": place()}]}]}}
        r, evs = self._stream([use, res], {"lines": ["아우버다인: 얼라이언스 마을"], "conf": "high"})
        self.assertEqual((r["conf"], r.get("conf_demoted")), ("high", None))
        self.assertEqual(r["tool_counts"], {"mcp__wowlocal__local_place": 1})
        tb = [e for e in evs if e.get("type") == "tool_result" and "body" in e]
        self.assertEqual((tb[0]["name"], tb[0]["id"]), ("mcp__wowlocal__local_place", "t1"))
        p = pg.Progress(ALLY)
        for e in evs:
            p.on_event(e)
        self.assertEqual(len(p.snapshot()["facts"]), 1)
        self.assertEqual(p.snapshot()["progress"]["label"], "답변을 정리하는 중")

    def test_verify_not_a_tier(self):
        self.assertNotIn("verify", cr.TIERS)  # 계약 22: 빠른 답 폐지, 정정 단계는 서비스에 연결하지 않는다


def chain_body(prog: dict, fac="Alliance", **extra):
    return json.dumps({"source": "curated", "chain": {"id": "cozy-sleeping-bag", "name_ko": "아늑한 침낭"},
                       "factions": {fac: {**prog, "steps": []}}, **extra}, ensure_ascii=False)


class ChainFactTest(unittest.TestCase):
    """K 보고(침낭 연퀘): 진행 대조 결과를 사실로. 완료면 다음 단계 없음, 추정은 표기."""

    def f(self, body, ctx=ALLY):
        return [x["text"] for x in pg.facts_from_tool_result("mcp__wowlocal__local_chain", body, ctx)]

    def test_complete_chain(self):
        body = chain_body({"progress_available": True, "done_count": 5, "implied_done_count": 1, "total": 6,
                           "current_step": None, "next_steps": [], "chain_complete": True})
        self.assertEqual(self.f(body), ["연퀘: 아늑한 침낭 모두 완료 6/6(추정 1 포함), 다음 단계 없음 (자료: 로컬 DB 진행 대조)"])

    def test_in_progress_chain(self):
        body = chain_body({"progress_available": True, "done_count": 2, "implied_done_count": 0, "total": 6,
                           "current_step": {"ordinal": 3, "name_ko": "흙무더기", "progress": "in_log"},
                           "next_steps": [{"name_ko": "다음"}]})
        self.assertEqual(self.f(body), ["연퀘: 아늑한 침낭 완료 2/6, 현재 흙무더기(진행 중) (자료: 로컬 DB 진행 대조)"])

    def test_no_progress_or_other_faction(self):
        self.assertEqual(self.f(chain_body({"progress_available": False})), [])
        two = json.dumps({"chain": {"name_ko": "아늑한 침낭"}, "factions": {
            "Alliance": {"progress_available": True, "done_count": 1, "total": 3, "current_step": {"name_ko": "가"},
                         "next_steps": []},
            "Horde": {"progress_available": True, "done_count": 0, "total": 4, "current_step": {"name_ko": "나"},
                      "next_steps": []}}}, ensure_ascii=False)
        self.assertIn("1/3, 현재 가", self.f(two, ALLY)[0])
        self.assertIn("0/4, 현재 나", self.f(two, HORDE)[0])
        self.assertEqual(self.f(two, {}), [])   # 진영을 모르고 진영이 둘이면 고르지 않는다

    def test_prompt_progress_first(self):
        if not cr.HAS_LOCAL_CHAIN:
            self.skipTest("local_chain 없음")
        p = cr.deep_system_prompt(local_mcp=True)
        for frag in ("진행 근거 우선", "wiki_read 공략 본문, 웹, 기억보다 우선", "다음 단계를 지어내거나",
                     "'추정'이라고 표기", "status 가 conflict 이면 notes 의 서로 다른 값", "하나로 단정하지 않는다"):
            self.assertIn(frag, p)


if __name__ == "__main__":
    unittest.main()
