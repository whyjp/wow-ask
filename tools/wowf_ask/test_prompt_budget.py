"""프롬프트 예산과 캐시 친화 구조 시험. 기본 프롬프트가 조금씩 비대해지는 것을 막는다.

상한을 올리려면 BASE_SYSTEM_CHARS 를 바꾸고, 커밋 메시지에 늘린 이유와 점수 효과(acc/speed 전후)를 적는다.
"""
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wask.categories as K  # noqa: E402
import wask.claude_runner as cr  # noqa: E402

# 2026-12-03 측정: deep_system_prompt(wowdb, wowlocal, wowwiki), 저장 상태와 하네스 없음
BASE_SYSTEM_CHARS = 10114
LIMIT_RATIO = 1.10
_TIME_LIKE = re.compile(r"\d{4}-\d{2}-\d{2}T?\d{0,2}:?\d{0,2}|\d{1,2}:\d{2}:\d{2}")
Q = {"intent": "ask", "race": "Human", "faction": "Alliance", "class": "MAGE", "level": 27, "locale": "koKR",
     "text": "냉기 특성 뭐 찍어?", "meta": {"zone": "붉은마루 산맥"}}


def system_of(cmd):
    return cmd[cmd.index("--system-prompt") + 1]


def base_prompt(**kw):
    return cr.deep_system_prompt(local_mcp=True, wiki_mcp=True, wowdb=True, **kw)


class BudgetTest(unittest.TestCase):
    def test_base_system_prompt_within_budget(self):
        n = len(base_prompt())
        self.assertLessEqual(n, int(BASE_SYSTEM_CHARS * LIMIT_RATIO),
                             f"기본 시스템 프롬프트 {n}자 > 상한 {int(BASE_SYSTEM_CHARS * LIMIT_RATIO)}자. "
                             "늘려야 하면 BASE_SYSTEM_CHARS 를 올리고 커밋 메시지에 이유와 점수 효과를 적는다")

    def test_each_harness_module_is_small(self):
        for k, v in K.HARNESS.items():
            self.assertLessEqual(len(v), 1000, k)


class DeterminismTest(unittest.TestCase):
    def cmd(self):
        q = cr.validate_query(Q)
        return cr.build_cmd(cr.build_prompt(q), local_mcp={"command": "x", "args": []}, wiki_mcp={"command": "y", "args": []},
                            harness=K.harness_for(q))

    def test_same_input_same_command(self):
        self.assertEqual(self.cmd(), self.cmd())

    def test_no_time_or_random_values_in_system_prompt(self):
        sysp = system_of(self.cmd())
        self.assertIsNone(_TIME_LIKE.search(sysp))
        self.assertNotRegex(sysp, r"[0-9a-f]{16,}")      # 해시·UUID 같은 무작위 값


class OrderTest(unittest.TestCase):
    def test_stable_prefix_then_variable_then_harness(self):
        """안정 접두 → 상태 안내 → 범주 하네스 → 어투 문장(맨 끝, docs/11 37절). 하네스가 달라도 접두는 같다."""
        tone = cr.TONE_PROMPT
        self.assertTrue(base_prompt().endswith(tone))
        pre = base_prompt()[:-len(tone)]
        for cat, mod in K.HARNESS.items():
            h = K.harness_prompt([cat])
            for state in (False, True):
                p = base_prompt(state_mcp=state, harness=h)
                self.assertTrue(p.startswith(pre), (cat, state))       # 안정 접두가 앞
                self.assertTrue(p.endswith(h + tone), (cat, state))    # 범주 하네스 뒤, 어투 문장이 맨 끝

    def test_harness_for_real_classification_is_suffix(self):
        q = cr.validate_query(Q)
        h = K.harness_for(q)
        self.assertTrue(h)
        self.assertTrue(system_of(DeterminismTest.cmd(self)).endswith(h + cr.TONE_PROMPT))

    @unittest.expectedFailure
    def test_tool_set_does_not_depend_on_state(self):
        """[알려진 위반] 저장 상태가 있으면 wowfstate 도구가 붙어 허용 도구와 MCP 구성이 달라진다. API 요청에서 도구 정의는
        시스템 프롬프트 앞이라 상태 유무가 다른 질문끼리 접두 캐시를 나누지 못한다(docs/results/eval/prompt-size.md). 수정은 별도 개선."""
        q = cr.validate_query(Q)
        kw = dict(local_mcp={"command": "x", "args": []}, wiki_mcp={"command": "y", "args": []})
        a = cr.build_cmd(cr.build_prompt(q), **kw)
        b = cr.build_cmd(cr.build_prompt(q), state_mcp={"command": "s", "args": []}, **kw)
        self.assertEqual(a[a.index("--allowedTools"):a.index("--mcp-config")], b[b.index("--allowedTools"):b.index("--mcp-config")])


if __name__ == "__main__":
    unittest.main()
