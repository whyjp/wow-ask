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

import categories as C  # noqa: E402
import claude_runner as R  # noqa: E402

CAP = HERE / "bench" / "eval_capability.json"

# (질문, 기대 범주)
CLASSIFY = [
    ("순간 치유 랭크 몇이야", ["growth"]),
    ("엘윈 숲 퀘스트 뭐 있어?", ["quest"]),
    ("27레벨 법사인데 냉기 특성 뭐 찍을까?", ["growth"]),
    ("스트라드를 찾아서 선행이 뭐야", ["quest"]),
    ("가죽세공 올리는 법", ["profession"]),
    ("스톰윈드에서 흑마 직업퀘 받을 수 있어?", ["quest"]),
    ("붉은머리부족의 지팡이 어디서 떨어져?", ["location"]),
    ("초보 사제인데 상황별로 어떤 힐 쓰면 돼?", []),            # 현재 미분류(키워드 '힐' 점수 1)
    ("주특이 뭐야", []),                                        # 은어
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


UNCLASSIFIED_MAX = 0.40        # 현재 61/156 = 39.1%. 분류기 개선 때 낮춘다(목표 20% 이하)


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
        self.assertEqual(R.deep_system_prompt(local_mcp=True, wiki_mcp=True, harness=h), base + h)


class TestPrefetchPlan(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import eval_common as EC
        import prefetch as P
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
        for q in ("초보 사제인데 상황별로 어떤 힐 쓰면 돼?", "주특이 뭐야", "딜야드도 던전 가나요?"):
            intent, calls = self.plan(q)
            self.assertEqual((intent, calls), ("general", []), q)

    def test_budget(self):
        _, _, calls, _ = self.pf.plan("순간 치유 하급 치유 소생 보호막 치유 물약 엘윈 숲 퀘스트", {"level": 20})
        self.assertLessEqual(len(calls), 6)                 # MAX_CALLS


if __name__ == "__main__":
    unittest.main()
