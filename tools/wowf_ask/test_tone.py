"""기본 어투(합쇼체) 지시 시험(docs/11 37절).

어투 문장(TONE_PROMPT)은 답을 만드는 세 시스템 프롬프트(깊은 답, 빠른 답, salvage)의 맨 끝에 한 번씩 들어간다.
지시문과 하네스가 해라체라서 모델이 가장 가까운 문장의 어조를 따라가는 것을 막으려는 것이고, 조건부 꼬리(하네스)만 바뀌므로
하네스 앞의 접두 캐시 범위는 바뀌지 않는다.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wask.categories as K  # noqa: E402
import wask.claude_runner as cr  # noqa: E402

Q = {"intent": "ask", "race": "Human", "faction": "Alliance", "class": "MAGE", "level": 27, "locale": "koKR",
     "text": "퀘스트 NPC 요르겐이 자리에 없는데 어디로 간 거야?", "meta": {"zone": "스톰윈드"}}


def system_of(cmd):
    return cmd[cmd.index("--system-prompt") + 1]


class ToneTest(unittest.TestCase):
    def test_text_asks_for_hapsyo_and_not_copying_the_prompt_register(self):
        t = cr.TONE_PROMPT
        self.assertIn("합쇼체", t)
        self.assertIn("~습니다", t)
        self.assertIn("따라 하지 않는다", t)
        self.assertIn("도구 결과", t)
        self.assertIn("JSON 키", t)
        self.assertLessEqual(len(t), 220)                      # 짧게(프롬프트 예산)

    def test_exactly_once_and_last_in_all_three_tiers(self):
        h = K.harness_prompt(["quest"])
        for name, sp in (("deep", cr.deep_system_prompt(local_mcp=True, wiki_mcp=True, harness=h)),
                         ("deep-nh", cr.deep_system_prompt()),
                         ("fast", cr.fast_system_prompt(state_mcp=True, local_mcp=True, wiki_mcp=True)),
                         ("salvage", cr.salvage_system_prompt())):
            self.assertEqual(sp.count(cr.TONE_PROMPT), 1, name)
            self.assertTrue(sp.endswith(cr.TONE_PROMPT), name)

    def test_commands_carry_the_same_system_prompts(self):
        q = cr.validate_query(Q)
        h = K.harness_for(q)
        deep = system_of(cr.build_cmd(cr.build_prompt(q), local_mcp={"command": "x", "args": []}, harness=h))
        self.assertTrue(deep.endswith(h + cr.TONE_PROMPT))
        fast = system_of(cr.build_cmd(cr.build_prompt(q), tier="fast", local_mcp={"command": "x", "args": []}))
        self.assertEqual(fast.count(cr.TONE_PROMPT), 1)
        self.assertTrue(fast.endswith(cr.TONE_PROMPT))
        salv = system_of(cr.build_cmd_salvage(cr.salvage_prompt(q, [])))
        self.assertEqual(salv, cr.SALVAGE_PROMPT + cr.TONE_PROMPT)

    def test_tone_sits_after_every_conditional_tail(self):
        """하네스, 부재 안내(ABSENT_NOTICE), 전문기술 안내(PROFESSION_TIER_NOTE)는 모두 하네스 문자열 안에 있어 어투 문장보다 앞이다."""
        for cat in K.HARNESS:
            h = K.harness_prompt([cat])
            sp = cr.deep_system_prompt(harness=h)
            self.assertLess(sp.index(h), sp.index(cr.TONE_PROMPT), cat)
        for tail in (K.ABSENT_NOTICE, K.PROFESSION_TIER_NOTE):
            sp = cr.deep_system_prompt(harness="[하네스]" + tail)
            self.assertLess(sp.index(tail), sp.index(cr.TONE_PROMPT))

    def test_prefix_cache_range_does_not_change_with_harness(self):
        """하네스 앞까지(접두 캐시 범위)는 범주가 달라도, 어투 문장이 있어도 바이트가 같다. 바뀌는 것은 꼬리뿐이다."""
        kw = dict(local_mcp=True, wiki_mcp=True)
        stem = cr.deep_system_prompt(**kw)[:-len(cr.TONE_PROMPT)]
        tails = set()
        for cat in K.HARNESS:
            h = K.harness_prompt([cat])
            sp = cr.deep_system_prompt(harness=h, **kw)
            self.assertTrue(sp.startswith(stem), cat)
            tails.add(sp[len(stem):])
        self.assertEqual(len(tails), len(K.HARNESS))             # 꼬리는 범주마다 다르다
        self.assertTrue(all(t.endswith(cr.TONE_PROMPT) for t in tails))

    def test_tone_text_is_stable_not_time_or_state_dependent(self):
        self.assertEqual(cr.deep_system_prompt(harness="x"), cr.deep_system_prompt(harness="x"))


if __name__ == "__main__":
    unittest.main()
