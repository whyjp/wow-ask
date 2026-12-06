"""계약 23: 사전 병렬 조회(prefetch.py), 러너 연결, lines 선전달 부분 JSON 파서 (claude 실행 없음)."""
import io
import json
import sys
import threading
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import wask.claude_runner as cr  # noqa: E402
import wask.grounding as gr  # noqa: E402
import wask.prefetch as pf  # noqa: E402
import wask.progress as pg  # noqa: E402

LEX = gr.Lexicon([
    gr.Entity("place", 442, "아우버다인", "Alliance", parent="어둠의 해안"),
    gr.Entity("uimap", 1453, "스톰윈드", None), gr.Entity("place", 1519, "스톰윈드", "Alliance"),
    gr.Entity("npc", 3841, "케이레이 문피더", "Alliance"),
    gr.Entity("quest", 40, "멀록의 위협", "Alliance", level=10),
    gr.Entity("item", 9999, "얼음 화살", None), gr.Entity("spell", 116, "얼음 화살", None),
    gr.Entity("item", 6450, "양모 붕대", None), gr.Entity("recipe", 7929, "양모 붕대", None),
    gr.Entity("place", 77, "모호한 이름", None), gr.Entity("npc", 78, "모호한 이름", "Horde"),
    gr.Entity("item", 211527, "아늑한 침낭", None),
    gr.Entity("dungeon", 5, "죽음의 폐광", None), gr.Entity("place", 4001, "죽음의 폐광", None),
])
VOCAB = {"아늑한 침낭": {"chain": "아늑한 침낭", "wiki": True}, "침낭": {"chain": "아늑한 침낭", "wiki": True},
         "디딤돌": {"chain": None, "wiki": True}}


class FakeServer:
    """MCP 서버의 handle(tools/call) 흉내: 도구별 지연과 본문."""
    delays: dict = {}
    seen: list = []
    lock = threading.Lock()

    def __init__(self, tool):
        self.tool = tool

    def handle(self, msg):
        name = msg["params"]["name"]
        with FakeServer.lock:
            FakeServer.seen.append((name, msg["params"]["arguments"], time.perf_counter()))
        time.sleep(FakeServer.delays.get(name, 0.0))
        body = json.dumps({"kind": "place", "name_ko": msg["params"]["arguments"].get("name", "x"),
                           "parents": [{"name_ko": "어둠의 해안"}], "faction": "Alliance", "pad": "가" * 3000},
                          ensure_ascii=False)
        return {"jsonrpc": "2.0", "id": 1, "result": {"content": [{"type": "text", "text": body}], "isError": False}}


class FakePrefetcher(pf.Prefetcher):
    def _server(self, tool):
        return FakeServer(tool)


def make(**kw):
    FakeServer.delays, FakeServer.seen = {}, []
    return FakePrefetcher(None, lex=LEX, vocab=VOCAB, wiki_root=Path("."), **kw)


class PlanTest(unittest.TestCase):
    def test_exact_place_and_josa(self):
        intent, m, calls, skipped = make().plan("아우버다인에 가면 내가 뭐할 수있어?")
        self.assertEqual(intent, "place")
        self.assertEqual([(c.tool, c.args) for c in calls], [("mcp__wowlocal__local_place", {"name": "아우버다인"})])

    def test_zone_quest_question_uses_zone_quests(self):
        """지명 + 퀘스트 낱말(퀘스트 이름은 없음) -> local_zone_quests. 플레이어 레벨이 있으면 level 인자로."""
        _, _, calls, _ = make().plan("아우버다인 주요 퀘스트 알려줘")
        self.assertEqual([(c.tool, c.args) for c in calls], [("mcp__wowlocal__local_zone_quests", {"zone": "아우버다인", "limit": 8})])
        _, _, calls, _ = make().plan("아우버다인 퀘스트 추천", {"level": 38})
        self.assertEqual(calls[0].args, {"zone": "아우버다인", "limit": 8, "level": 38})
        _, _, calls, _ = make().plan("아우버다인에 가면 뭐 있어?")            # 퀘스트 낱말이 없으면 기존대로 local_place
        self.assertEqual([c.tool.split("__")[-1] for c in calls], ["local_place"])
        _, _, calls, _ = make().plan("아우버다인에서 멀록의 위협 어디서 받아?")   # 퀘스트 이름이 같이 있으면 모호: 건너뜀(기존 동작)
        self.assertNotIn("local_zone_quests", [c.tool.split("__")[-1] for c in calls])

    def test_place_uimap_is_place_and_npc(self):
        _, _, calls, _ = make().plan("스톰윈드에서 케이레이 문피더 찾아")
        self.assertEqual([c.tool.split("__")[-1] for c in calls], ["local_place", "local_npc"])

    def test_dungeon_entrance_and_level_questions_use_local_dungeon(self):
        # 지명과 던전이 같은 이름이어도 입구/레벨 질문은 던전 도구(local_dungeon: level_range, entrances)로
        for q in ("죽음의 폐광 입구가 어디야?", "죽음의 폐광은 몇 레벨 던전이야?"):
            _, _, calls, _ = make().plan(q)
            self.assertEqual([(c.tool.split("__")[-1], c.args) for c in calls], [("local_dungeon", {"name": "죽음의 폐광"})], q)
        _, _, calls, _ = make().plan("죽음의 폐광 근처 마을이 어디야")
        self.assertEqual([c.tool.split("__")[-1] for c in calls], ["local_place"])      # 던전 단어가 없으면 지명

    def test_ambiguous_kinds_skipped(self):
        _, m, calls, skipped = make().plan("모호한 이름은 뭐야")
        self.assertEqual((calls, skipped), ([], ["모호한 이름"]))

    def test_item_spell_two_calls_spell_first_for_skill_question(self):
        _, _, calls, _ = make().plan("얼음 화살 1랭크는 몇 레벨에 배워?")
        self.assertEqual([c.tool.split("__")[-1] for c in calls], ["local_ability", "local_item"])
        _, _, calls, _ = make().plan("양모 붕대 재료가 뭐야?")
        self.assertEqual([c.tool.split("__")[-1] for c in calls], ["local_recipe", "local_item"])

    def test_quest_by_id_and_state_only_with_profile(self):
        _, _, calls, _ = make().plan("멀록의 위협은 몇 레벨 퀘스트야?")
        self.assertEqual([(c.tool, c.args) for c in calls], [("mcp__wowlocal__local_quest", {"id": 40})])
        p = Path(__file__)   # 존재하는 파일이면 프로필로 본다
        _, _, calls, _ = make(profile=p).plan("멀록의 위협은 몇 레벨 퀘스트야?")
        self.assertEqual(calls[1].tool, "mcp__wowfstate__player_state")
        self.assertEqual(calls[1].args, {"category": "quests", "contains": "멀록의 위협"})

    def test_chain_topic_beats_item_name(self):
        intent, m, calls, _ = make().plan("아늑한 침낭 다음엔 뭐해?")
        self.assertEqual(intent, "chain")
        self.assertEqual([c.tool.split("__")[-1] for c in calls], ["local_chain", "wiki_search"])
        _, _, calls, _ = make().plan("침낭 버프 몇 분이야")
        self.assertEqual(calls[0].args, {"name": "아늑한 침낭"})
        intent, _, calls, _ = make().plan("디딤돌 어디서 해?")
        self.assertEqual((intent, [c.tool.split("__")[-1] for c in calls]), ("chain", ["wiki_search"]))

    def test_general_no_calls_and_caps(self):
        self.assertEqual(make().plan("DPS가 무슨 뜻이야?")[2], [])
        many = " ".join(["아우버다인", "스톰윈드", "케이레이 문피더", "멀록의 위협", "얼음 화살", "양모 붕대"])
        _, _, calls, _ = make().plan(many + " 다 알려줘")
        self.assertLessEqual(len(calls), pf.MAX_CALLS)

    def test_talent_question_calls_local_talent(self):
        """특성/포인트 질문: 직업(--class)이나 전문화 이름이 있을 때만 local_talent 한 번, 인자는 전문화 이름과 레벨 숫자뿐."""
        p = make(klass="MAGE")
        intent, matches, calls, _ = p.plan("지금 26레벨에서 특성 포인트 1개는 어디에 찍어야 해?")
        self.assertEqual((intent, [c.tool.split("__")[-1] for c in calls]), ("talent", ["local_talent"]))
        self.assertEqual(calls[0].args, {"level": 26})
        self.assertEqual(make().plan("특성 포인트 어디에 찍어?")[2], [])        # 직업도 전문화도 모르면 조회하지 않는다
        self.assertEqual(make(klass="MAGE").plan("퀘스트 보상 알려줘")[2], [])
        pp = make()
        pp._spec_names = lambda: ["냉기", "화염"]
        calls = pp.plan("냉기 법사 트리에서 어디에 찍어? 레벨 30")[2]
        self.assertEqual(calls[0].args, {"spec": "냉기", "level": 30})

    def test_no_words_from_question_in_args_except_names(self):
        _, _, calls, _ = make().plan("비밀문구 아우버다인 개인정보")
        self.assertEqual(calls[0].args, {"name": "아우버다인"})


class RunTest(unittest.TestCase):
    def test_concurrent_and_budget(self):
        p = make()
        FakeServer.delays = {"local_place": 0.3, "local_npc": 0.3}
        t0 = time.perf_counter()
        r = p.run("스톰윈드에서 케이레이 문피더 찾아")
        el = time.perf_counter() - t0
        self.assertEqual(len(r.ok_calls), 2)
        self.assertLess(el, 0.55)            # 순차였다면 0.6초 이상
        starts = sorted(t for _, _, t in FakeServer.seen)
        self.assertLess(starts[-1] - starts[0], 0.2)
        p = make(budget=0.3)
        FakeServer.delays = {"local_place": 0.05, "local_npc": 2.0}
        t0 = time.perf_counter()
        r = p.run("스톰윈드에서 케이레이 문피더 찾아")
        self.assertLess(time.perf_counter() - t0, 0.8)
        self.assertEqual((len(r.calls), r.dropped), (1, 1))

    def test_block_size_cap_and_head(self):
        r = make().run("스톰윈드에서 케이레이 문피더 찾아, 아우버다인도")
        b = r.prompt_block()
        self.assertTrue(b.startswith(pf.BLOCK_HEAD))
        self.assertLessEqual(len(b.encode("utf-8")), pf.MAX_BLOCK_BYTES)
        self.assertIn("…[잘림]", b)
        self.assertEqual(pf.PrefetchResult().prompt_block(), "")

    def test_events_shape_feed_progress(self):
        r = make().run("아우버다인에 가면?")
        ev = r.events()
        self.assertEqual([e["type"] for e in ev], ["tool_use", "tool_result"])
        self.assertEqual(ev[1]["name"], "prefetch.mcp__wowlocal__local_place")
        self.assertEqual((ev[1]["ok"], ev[0]["id"]), (True, ev[1]["id"]))
        prog = pg.Progress({"faction": "Alliance"})
        for e in ev:
            prog.on_event(e)
        snap = prog.snapshot()
        self.assertEqual(snap["progress"]["label"], "미리 확인")
        self.assertIn("어둠의 해안의 얼라이언스 지역", snap["facts"][0]["text"])
        corpus = gr.build_corpus(ev)            # 근거 검증 증거 경로(이름/본문/ok)
        self.assertEqual(len(corpus.entries), 1)
        self.assertTrue(corpus.entries[0]["ok"])

    def test_level_follows_server_arg(self):
        self.assertEqual((pf._int_or_none("27"), pf._int_or_none(None), pf._int_or_none("x")), (27, None, None))
        self.assertEqual(pf.Prefetcher(Path("x"), level=27).level, 27)

    def test_from_configs_filters(self):
        db = HERE.parents[1] / "data" / "db" / "local.sqlite"
        if not db.is_file():
            self.skipTest("로컬 DB 없음")
        cfg = {"command": "py", "args": ["local_mcp.py", "--db", str(db), "--faction", "Horde", "--race", "Orc",
                                          "--class", "MAGE", "--profile", "p.json"]}
        p = pf.Prefetcher.from_configs(cfg, {"command": "py", "args": ["wiki_mcp.py", "--wiki-dir", "W"]})
        self.assertEqual((p.faction, p.race, p.klass, str(p.profile), str(p.wiki_root)),
                         ("Horde", "Orc", "MAGE", "p.json", "W"))
        srv = p._server("mcp__wowlocal__local_place")
        self.assertEqual((srv.server_faction, srv.server_race, srv.server_class), ("Horde", "Orc", "MAGE"))
        self.assertIsNone(pf.Prefetcher.from_configs({"args": ["x"]}))


class RunnerWiringTest(unittest.TestCase):
    Q = {"intent": "ask", "race": "Human", "faction": "Alliance", "class": "MAGE", "level": 25, "text": "아우버다인에 가면?"}
    LOCAL = {"command": "py", "args": ["local_mcp.py", "--db", "x.sqlite"]}

    def setUp(self):
        self.orig = pf.Prefetcher.from_configs
        pf.Prefetcher.from_configs = classmethod(lambda cls, *a, **k: make())
        cr.PREFETCH_ENABLED = True

    def tearDown(self):
        pf.Prefetcher.from_configs = self.orig
        cr.PREFETCH_ENABLED = True

    def test_prompt_block_and_switches(self):
        q = cr.validate_query(self.Q)
        prompt, res = cr.prompt_with_prefetch(q, "deep", self.LOCAL, None)
        self.assertIn(pf.BLOCK_HEAD, prompt)
        self.assertEqual(res.summary()["n_ok"], 1)
        for args in (("fast", self.LOCAL, None, True), ("deep", None, None, True), ("deep", self.LOCAL, None, False)):
            p2, r2 = cr.prompt_with_prefetch(q, *args)
            self.assertEqual((p2, r2), (cr.build_prompt(q), None))
        cr.PREFETCH_ENABLED = False      # 서비스 --no-prefetch
        self.assertEqual(cr.prompt_with_prefetch(q, "deep", self.LOCAL, None)[1], None)
        for frag in ("사전 조회 결과에 있는 정보는 같은 도구를 다시 부르지 않는다", "한 턴에 병렬로"):
            self.assertIn(frag, cr.deep_system_prompt())

    def _popen(self, lines):
        class P:
            returncode = 0
            cmds = []

            def __init__(self, cmd, *a, **k):
                P.cmds.append(cmd)
                self.stdout = io.StringIO("\n".join(json.dumps(x, ensure_ascii=False) for x in lines) + "\n")
                self.stderr = io.StringIO("")

            def wait(self):
                return 0

            def kill(self):
                pass
        return P

    def test_stream_emits_prefetch_events_and_no_demotion(self):
        evs = []
        P = self._popen([{"type": "result", "is_error": False, "structured_output": {"lines": ["답"], "conf": "high"}}])
        r = cr.ask(self.Q, on_event=evs.append, popen=P, local_mcp=self.LOCAL)
        self.assertEqual(evs[0]["name"], "prefetch.mcp__wowlocal__local_place")
        self.assertIn(pf.BLOCK_HEAD, P.cmds[0][2])
        self.assertEqual((r["conf"], r.get("conf_demoted"), r["prefetch"]["n_ok"]), ("high", None, 1))
        self.assertEqual(r["tool_counts"], {})

    def test_on_lines_from_partial_json(self):
        doc = json.dumps({"lines": ["아우버다인은 얼라이언스 마을", "둘째 줄"], "conf": "mid", "src": "로컬 DB",
                          "report": {"headline": "h", "sections": []}}, ensure_ascii=False)
        stream = [  # wowdb 호출이 먼저 있어도(타이머 변수 충돌 회귀) 동작해야 한다
            {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "w1", "name": "mcp__wowdb__search",
                                                           "input": {}}]}},
            {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "w1", "content": "{}"}]}},
            {"type": "stream_event", "event": {"type": "content_block_start", "index": 1,
                                                     "content_block": {"type": "tool_use", "name": "StructuredOutput"}}}]
        stream += [{"type": "stream_event", "event": {"type": "content_block_delta", "index": 1,
                                                      "delta": {"type": "input_json_delta", "partial_json": doc[k:k + 9]}}}
                   for k in range(0, len(doc), 9)]
        stream.append({"type": "result", "is_error": False, "structured_output": json.loads(doc)})
        got = []
        P = self._popen(stream)
        r = cr.ask(self.Q, on_event=lambda e: None, popen=P, on_lines=lambda *a: got.append(a), prefetch=False)
        self.assertEqual(got, [(["아우버다인은 얼라이언스 마을", "둘째 줄"], "mid", "로컬 DB")])
        self.assertIn("--include-partial-messages", P.cmds[-1])
        self.assertIsNotNone(r["timing"]["lines_ms"])
        cr.ask(self.Q, on_event=lambda e: None, popen=P, prefetch=False)
        self.assertIn("--include-partial-messages", P.cmds[-1])   # 계약 25: 워치독 활동 감지를 위해 늘 켠다


class PartialFieldsTest(unittest.TestCase):
    def feed_all(self, doc, step):
        p, fired = cr.PartialFields(), None
        for k in range(0, len(doc), step):
            p.feed(doc[k:k + step])
            if fired is None and p.lines_ready():
                fired = k + step
        return p, fired

    def test_escapes_nested_and_chunking(self):
        doc = json.dumps({"lines": ['a "q" {g:1}, [x]', "b\\c"], "conf": "mid", "src": "s",
                          "report": {"headline": "h]", "sections": [{"heading": "}", "items": ["["]}]}}, ensure_ascii=False)
        for step in (1, 2, 5, 13, len(doc)):
            p, fired = self.feed_all(doc, step)
            self.assertEqual(p.value("lines"), ['a "q" {g:1}, [x]', "b\\c"], step)
            self.assertEqual((p.value("conf"), p.value("src")), ("mid", "s"))
            self.assertLessEqual(fired, doc.index('"report"') + step)
            self.assertEqual(p.order, ["lines", "conf", "src", "report"])

    def test_ready_rules(self):
        p = cr.PartialFields()
        p.feed('{"lines": ["a"], "conf": "low"')
        self.assertFalse(p.lines_ready())          # src 가 아직
        p.feed(', "report": {')
        self.assertTrue(p.lines_ready())           # src 없이 report 시작
        q = cr.PartialFields()
        q.feed('{"conf": "low", "src": "x", "lines": ["a", "b')
        self.assertFalse(q.lines_ready())          # lines 가 아직 닫히지 않음
        q.feed('"]')
        self.assertTrue(q.lines_ready())


if __name__ == "__main__":
    unittest.main()
