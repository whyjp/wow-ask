"""라우팅 단위시험(결정적, 모델 호출 없음): 질문 → 범주·사전 조회 계획·허용 도구.

범주 분류와 사전 조회 계획은 현재 동작을 고정한다. 개선하면 아래 표의 해당 줄과 기준값을 함께 고친다.
사전 조회 계획은 이 PC 의 local.sqlite 어휘가 필요해 없으면 건너뛴다.
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "bench"))

import wask.categories as C  # noqa: E402
import wask.claude_runner as R  # noqa: E402

CAP = HERE / "bench" / "eval_capability.json"

# (질문, 기대 범주)
CLASSIFY = [
    ("순간 치유 랭크 몇이야", ["growth"]),
    ("엘윈 숲 퀘스트 뭐 있어?", ["quest"]),
    ("27레벨 법사인데 냉기 특성 뭐 찍을까?", ["growth"]),
    ("스트라드를 찾아서 선행이 뭐야", ["quest"]),
    ("가죽세공 올리는 법", ["profession"]),
    ("스톰윈드에서 흑마 직업퀘 받을 수 있어?", ["quest"]),
    ("붉은머리부족의 지팡이 어디서 떨어져?", ["location", "gear"]),
    ("초보 사제인데 상황별로 어떤 힐 쓰면 돼?", ["growth"]),     # 어떤 힐/기술/주문 → 성장
    ("죽음의 폐광 몇 레벨부터 가?", ["growth", "location"]),              # 던전 입장 레벨
    ("11월 말 핫픽스 조드 상향 있었어?", []),                    # 패치·계정·커뮤니티는 게임 범주가 아니다
    ("주특이 뭐야", []),                                        # 은어
    ("검은바위 나락 퀘가 하나도 안 떠. 뭐부터 해야 돼?", ["quest", "situation"]),   # '뭐부터'는 상황이지 성장이 아니다
    ("만렙 평판 뭐부터 올림? 알방 잔달라 나무구렁 다 해야 돼?", ["situation", "reputation"]),
    ("골팟 들어가도 되냐 손해 보는 거 아님?", []),                  # 파티 규칙은 위치 질문이 아니다
    ("정예몹 파티로 잡으면 경험치 나눠짐? 혼자 잡는 게 이득?", []),
    ("탈것 몇 렙부터고 얼마 있어야 돼?", ["growth"]),                # 탈것 요구 레벨은 위치가 아니다
    ("혈투 바깥 정예몹 혼자 잡을 만함?", ["location"]),
]

# (질문, 기대 도구 의도 목록)
INTENTS = [
    ("순간 치유 랭크 몇이야", ["rank"]),
    ("27레벨 법사인데 냉기 특성 뭐 찍을까?", ["talent"]),
    ("초보 사제인데 상황별로 어떤 힐 쓰면 돼?", ["ability_list"]),
    ("스트라드를 찾아서 선행이 뭐야", ["quest_gate"]),
    ("죽음의 폐광 몇 레벨부터 가?", ["dungeon"]),
    ("화염구 쿨다운 몇 초야", ["spell_stats"]),
    ("가죽세공 올리는 법", ["recipe"]),
    ("클래식이랑 포에버 법사 뭐 달라짐?", ["compare"]),
    ("주특입이 무슨 말이야?", ["slang"]),
    ("치유 물약 어디서 팔아?", ["place", "vendor_drop"]),
    ("안녕하세요", []),
    ("50 찍었고 타나리스 퀘는 거의 다 했어. 다음 어디 감?", ["place"]),      # talent 아님      # '찍'은 레벨 도달 표현
    ("알방 확고 찍으려는데 수비하면서 처치관여 하면 점수 더 줘?", []),
    ("징기 렙업 특성 어디부터 찍음?", ["talent", "place"]),
]


class TestClassify(unittest.TestCase):
    def test_table(self):
        for q, want in CLASSIFY:
            self.assertEqual(C.plan_for(q).categories, want, q)

    def test_unclassified_ratio_does_not_regress(self):
        qs = json.loads(CAP.read_text(encoding="utf-8"))["questions"]
        n = sum(1 for i in qs if not C.plan_for(i["question"]).categories)
        ratio = n / len(qs)
        self.assertLessEqual(ratio, UNCLASSIFIED_MAX, f"미분류 {n}/{len(qs)} = {ratio:.1%} (기준 {UNCLASSIFIED_MAX:.0%})")


UNCLASSIFIED_MAX = 0.20        # 개선 전 61/156 = 39.1%, 지금 30/156. 남은 대부분은 계정·패치·커뮤니티 같은 게임 밖 질문


class TestIntents(unittest.TestCase):
    def test_table(self):
        for q, want in INTENTS:
            self.assertEqual(C.tool_intents(q), want, q)

    def test_gameplay_questions_mostly_get_a_category(self):
        """게임 플레이 질문(계정·패치·버그·커뮤니티·애드온 등 other 가 아닌 것)은 90% 이상 범주가 붙는다."""
        qs = json.loads(CAP.read_text(encoding="utf-8"))["questions"]
        play = [i for i in qs if not i["category"].startswith("other")]
        miss = [i["id"] for i in play if not C.plan_for(i["question"]).categories]
        self.assertLessEqual(len(miss) / len(play), 0.10, f"범주 없는 게임 플레이 질문: {miss}")


class TestAllowedTools(unittest.TestCase):
    """도구 목록은 질문 범주와 무관하게 고정이다(캐시 접두 안정). 달라지는 것은 붙은 서버뿐이다."""

    def allowed(self, **kw):
        cmd = R.build_cmd("q", **kw)
        i = cmd.index("--allowedTools")
        out = []
        for a in cmd[i + 1:]:
            if a.startswith("--"):
                break
            out.append(a)
        return out

    def test_stable_across_calls_and_state_only_adds_state_tools(self):
        base = {"command": "x", "args": []}
        a = self.allowed(local_mcp=base, wiki_mcp=base)
        self.assertEqual(a, self.allowed(local_mcp=base, wiki_mcp=base))
        with_state = self.allowed(local_mcp=base, wiki_mcp=base, state_mcp=base)
        self.assertEqual([t for t in with_state if t not in R.STATE_TOOLS], a)
        self.assertTrue(set(R.STATE_TOOLS) <= set(with_state))

    def test_remote_tools_dropped_in_local_only_mode(self):
        base = {"command": "x", "args": []}
        a = self.allowed(local_mcp=base, wiki_mcp=base, remote=False)
        self.assertFalse({"WebSearch", "WebFetch", *R.MCP_TOOLS} & set(a))
        self.assertTrue(set(R.LOCAL_TOOLS) <= set(a))

    def test_harness_goes_last_in_system_prompt(self):
        """범주 하네스는 시스템 프롬프트 끝에만 붙는다(공통 접두가 범주와 무관해야 캐시가 산다)."""
        h = C.harness_for({"text": "엘윈 숲 퀘스트"})
        self.assertTrue(h)
        base = R.deep_system_prompt(local_mcp=True, wiki_mcp=True)
        self.assertTrue(base.endswith(R.TONE_PROMPT))
        # 하네스는 접두 뒤에 붙고, 어투 문장(docs/11 37절)이 그 뒤 맨 끝이다
        self.assertEqual(R.deep_system_prompt(local_mcp=True, wiki_mcp=True, harness=h), base[:-len(R.TONE_PROMPT)] + h + R.TONE_PROMPT)


class TestPrefetchPlan(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import eval_common as EC
        import wask.prefetch as P
        db = EC.default_db()
        if not db.is_file():
            raise unittest.SkipTest(f"local.sqlite 없음: {db}")
        cls.pf = P.Prefetcher(db, faction="Alliance", race="Human", klass="PRIEST")

    def plan(self, q, level=20):
        intent, matches, calls, skipped = self.pf.plan(q, {"level": level})
        return intent, [(c.tool.split("__")[-1], c.args) for c in calls]

    def test_table(self):
        for q, want_intent, want_calls in [
            ("순간 치유 랭크 몇이야", "spell", [("local_ability", {"name": "순간 치유"})]),
            ("엘윈 숲 퀘스트 뭐 있어?", "place", [("local_zone_quests", {"zone": "엘윈 숲", "limit": 8, "level": 20})]),
            ("아늑한 침낭 어디까지 했지", "chain", [("local_chain", {"name": "아늑한 침낭"})]),
            ("붉은머리부족의 지팡이 어디서 떨어져?", "item", [("local_item", {"id": 1998})]),
            ("27레벨 법사인데 냉기 특성 뭐 찍을까?", "talent", [("local_talent", {"spec": "냉기", "level": 27})]),
            ("스트라드를 찾아서 선행이 뭐야", "quest", [("local_quest", {"name": "스트라드를 찾아서"})]),
        ]:
            intent, calls = self.plan(q)
            self.assertEqual((intent, calls), (want_intent, want_calls), q)

    def test_no_match_means_no_prefetch(self):
        for q in ("주특이 뭐야", "딜야드도 던전 가나요?"):
            intent, calls = self.plan(q)
            self.assertEqual((intent, calls), ("general", []), q)

    def test_ability_list_for_nameless_skill_question(self):
        """기술 이름이 없는 '어떤 힐 쓰면 돼' 류는 서버 직업의 레벨대 기술 목록을 미리 본다(직업과 레벨을 알 때만)."""
        q = "초보 사제인데 상황별로 어떤 힐 쓰면 돼?"
        intent, calls = self.plan(q, 20)
        self.assertEqual((intent, calls), ("spell", [("local_ability", {"level_min": 17, "level_max": 23})]))
        self.assertEqual(self.plan(q, 2)[1], [("local_ability", {"level_min": 1, "level_max": 5})])
        self.assertEqual(self.plan(q, 99)[1], [("local_ability", {"level_min": 96, "level_max": 100})])
        self.assertEqual(self.plan(q, None)[1], [])                      # 레벨을 모르면 하지 않는다
        self.assertEqual(self.plan("순간 치유 어떤 힐이야?", 20)[1][0][0], "local_ability")
        self.assertEqual(self.plan("순간 치유 어떤 힐이야?", 20)[1], [("local_ability", {"name": "순간 치유"})])  # 이름이 있으면 중복 없음
        import wask.prefetch as P
        noclass = P.Prefetcher(self.pf.db, faction="Alliance", race="Human")
        self.assertEqual(noclass.plan(q, {"level": 20})[2], [])           # 직업을 모르면 하지 않는다

    def test_ability_list_is_not_truncated(self):
        """'다음에 배울 것'이 6KB 상한에 잘리면 안 된다: 직업과 레벨 조합 전수에서 잘림 표시가 없다."""
        import wask.prefetch as P
        q = "새로 배울 기술 뭐야?"
        for klass in ("PRIEST", "DRUID", "WARRIOR", "MAGE", "ROGUE", "HUNTER", "WARLOCK", "SHAMAN", "PALADIN"):
            pf = P.Prefetcher(self.pf.db, faction="Alliance", race="Human", klass=klass)
            for lv in (1, 30, 32, 40, 43, 50, 57, 58, 60, 100):
                r = pf.run(q, {"level": lv})
                self.assertEqual([c.ok for c in r.calls], [True], (klass, lv))
                blk = r.prompt_block()
                self.assertNotIn("잘림", blk, (klass, lv, len(blk.encode())))

    def test_dungeon_block_fits_for_every_dungeon(self):
        """보스별 드롭(loot)이 사전 조회 6KB 블록을 넘기지 않는다: 던전 표 전수(이름 조회)에서 잘림 없음, 보스 목록은 남는다."""
        import json as _json
        import sqlite3 as _sq
        import wask.prefetch as P
        con = _sq.connect(f"file:{Path(self.pf.db).as_posix()}?mode=ro", uri=True)
        try:
            names = [r[0] for r in con.execute("SELECT coalesce(name_ko, name_en) FROM dungeons ORDER BY id")]
        finally:
            con.close()
        self.assertGreaterEqual(len(names), 70)
        pf = P.Prefetcher(self.pf.db, faction="Alliance", race="Human")
        sizes = []
        for n in names:
            c = pf._exec(P.Call("mcp__wowlocal__local_dungeon", {"name": n}, n))
            if not c.ok:
                continue
            res = P.PrefetchResult()
            res.calls = [c]
            blk = res.prompt_block()
            sizes.append(len(blk.encode()))
            self.assertNotIn("잘림", blk, (n, sizes[-1]))
            self.assertLessEqual(sizes[-1], P.MAX_BLOCK_BYTES, n)
            d = _json.loads(c.body)
            self.assertFalse(any("loot" in e for e in d.get("encounters") or []), n)   # 사전 조회에서는 드롭을 뺀다
        self.assertGreaterEqual(len(sizes), 60)

    def test_slang_topics_get_a_local_followup(self):
        """속칭(확고, 0.5티어, 보기)을 위키로만 풀고 끝내지 않고 로컬 후속 조회를 하나 붙인다(블록은 6KB 안)."""
        import wask.prefetch as P
        import pathlib
        wiki = HERE.parents[1] / "wiki"
        if not wiki.is_dir():
            self.skipTest("wiki 없음")

        def calls(q, faction="Alliance", klass="PRIEST"):
            pf = P.Prefetcher(self.pf.db, faction=faction, race="Human", klass=klass, wiki_root=wiki)
            r = pf.run(q, {"level": 60})
            self.assertLessEqual(len(r.prompt_block().encode()), P.MAX_BLOCK_BYTES, q)
            return [(c.tool.split("__")[-1], c.args) for c in r.calls if c.ok]
        a = calls("알터랙 평판 확고 됐어. 뭐부터 사?")
        self.assertIn(("local_faction", {"name": "스톰파이크 경비대"}), a)
        h = calls("알방 확고 찍으려는데 점수 줘?", faction="Horde")
        self.assertIn(("local_faction", {"name": "서리늑대 부족"}), h)
        self.assertIn(("local_faction", {"name": "하이잘"}), calls("확고 찍고 하이잘 반지 사려는데 무슨 평판이야?"))
        q = "0.5티어 안 하면 하이잘 레이드 못 들어가?"
        self.assertIn(("local_quest", {"id": 8908}), calls(q, klass="PALADIN"))                       # 얼라이언스 성기사
        self.assertIn(("local_quest", {"id": 8920}), calls(q, faction="Horde", klass="WARRIOR"))      # 호드 전사
        self.assertNotIn("local_quest", [t for t, _ in calls(q, klass=None)])                          # 직업을 모르면 안 부른다
        self.assertIn(("local_talent", {"spec": "보호"}), calls("보기 특성 어떻게 찍어?", klass="PALADIN"))
        self.assertNotIn(("local_talent", {"spec": "보호"}), calls("보기 특성 어떻게 찍어?", klass="WARRIOR"))   # 다른 직업이면 보호 전문화를 지목하지 않는다
        for q in ("이 특성 창 보기 좋게 바꾸는 법 있어?", "특성 보기 편하게 정리하고 싶어"):    # 일반 낱말 '보기'
            self.assertNotIn(("local_talent", {"spec": "보호"}), calls(q, klass="PALADIN"), q)
        self.assertEqual([t for t, _ in calls("확고 뜻이 뭐야?")], ["wiki_search"])         # 알터랙·하이잘이 없으면 위키만

    def test_budget(self):
        _, _, calls, _ = self.pf.plan("순간 치유 하급 치유 소생 보호막 치유 물약 엘윈 숲 퀘스트", {"level": 20})
        self.assertLessEqual(len(calls), 6)                 # MAX_CALLS


if __name__ == "__main__":
    unittest.main()
