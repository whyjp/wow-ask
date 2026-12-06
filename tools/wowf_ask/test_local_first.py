"""로컬 우선 모드: 사전 조회가 충분하면 깊은 답에서 웹과 wowdb 도구를 뺀다. 모델 호출 없음."""
import json
import sys
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wask.claude_runner as cr  # noqa: E402

HERE = Path(__file__).resolve().parent


def call(ok=True, body="{}"):
    return types.SimpleNamespace(ok=ok, body=body if ok else "")


def pf(matches=(("quest", "A"),), calls=None, skipped=(), dropped=0):
    return types.SimpleNamespace(matches=list(matches), calls=[call()] if calls is None else calls, skipped=list(skipped),
                                 dropped=dropped)


class SufficiencyTest(unittest.TestCase):
    def test_sufficient_when_every_lookup_succeeded(self):
        self.assertTrue(cr.local_sufficient(pf(), {"text": "타릴준 퀘스트 어디서 받아?"}))
        self.assertTrue(cr.local_sufficient(pf(calls=[call(), call()]), {"text": "눈보라 몇 레벨에 배워"}))

    def test_not_sufficient_when_anything_is_off(self):
        q = {"text": "타릴준 어디서 받아"}
        self.assertFalse(cr.local_sufficient(None, q))
        self.assertFalse(cr.local_sufficient(pf(matches=()), q))                    # 이름이 일치하지 않음
        self.assertFalse(cr.local_sufficient(pf(skipped=["모호한 이름"]), q))         # 모호해서 건너뜀
        self.assertFalse(cr.local_sufficient(pf(dropped=1), q))                      # 예산 초과로 버린 조회
        self.assertFalse(cr.local_sufficient(pf(calls=[]), q))                       # 결과 없음
        self.assertFalse(cr.local_sufficient(pf(calls=[call(), call(ok=False)]), q))  # 실패한 조회가 있음

    def test_questions_that_need_web_knowledge_are_never_local_only(self):
        for text in ("마법사 빌드 추천해줘", "26레벨 사냥터 공략", "냉기와 화염 비교", "최고의 장비 팁", "이 퀘스트 어떻게 하면 빨라?"):
            self.assertFalse(cr.local_sufficient(pf(), {"text": text}), text)

    def test_mount_cost_questions_are_never_local_only(self):
        # 탈것 비용 안내(MOUNT_COST_NOTICE)가 원격 도구 wowf_io_lookup 을 부르라고 하고, 훈련비는 로컬 DB 에 없다(docs/14 37절)
        for text in ("마운트 가격", "탈것 타기 기술 훈련비 얼마야", "검은 전투군마 마구 얼마", "탈것 값 할인 받으려면 평판 얼마나"):
            self.assertFalse(cr.local_sufficient(pf(matches=(("item", "검은 전투군마 마구"),)), {"text": text}), text)
        self.assertTrue(cr.local_sufficient(pf(), {"text": "탈것 타려면 레벨 몇 있어야 돼?"}))   # 비용이 아닌 탈것 질문은 그대로

    def test_missing_text_is_fine(self):
        self.assertTrue(cr.local_sufficient(pf(), {}))


class CommandTest(unittest.TestCase):
    def cmd(self, remote):
        return cr.build_cmd("질문", local_mcp={"command": "x", "args": []}, wiki_mcp={"command": "y", "args": []},
                            state_mcp={"command": "z", "args": []}, tier="deep", remote=remote)

    def test_default_keeps_web_and_wowdb(self):
        c = self.cmd(True)
        self.assertEqual(c[c.index("--tools") + 1], "WebSearch,WebFetch")
        allowed = c[c.index("--allowedTools") + 1:]
        self.assertIn("WebSearch", allowed)
        self.assertTrue(any("wowdb" in x for x in allowed))
        self.assertNotIn(cr.LOCAL_ONLY_PROMPT, c[c.index("--system-prompt") + 1])

    def test_local_only_drops_web_and_wowdb_but_keeps_local_tools(self):
        c = self.cmd(False)
        self.assertEqual(c[c.index("--tools") + 1], "")
        allowed = c[c.index("--allowedTools") + 1:c.index("--mcp-config")]
        self.assertFalse({"WebSearch", "WebFetch"} & set(allowed))
        self.assertFalse(any("wowdb" in x for x in allowed))
        self.assertTrue(any("wowlocal" in x for x in allowed))
        self.assertTrue(any("wowfstate" in x for x in allowed))
        servers = json.loads(c[c.index("--mcp-config") + 1])["mcpServers"]
        self.assertNotIn("wowdb", servers)
        self.assertIn("wowlocal", servers)
        self.assertIn(cr.LOCAL_ONLY_PROMPT, c[c.index("--system-prompt") + 1])

    def test_local_only_without_any_other_tool_has_no_empty_allowed_flag(self):
        c = cr.build_cmd("질문", tier="deep", remote=False, wowdb=True)
        self.assertNotIn("--allowedTools", c)
        self.assertEqual(c[c.index("--tools") + 1], "")

    def test_fast_and_salvage_are_unaffected(self):
        self.assertEqual(cr.build_cmd("q", tier="fast", remote=False), cr.build_cmd("q", tier="fast", remote=True))
        self.assertEqual(cr.build_cmd("q", tier="salvage", remote=False), cr.build_cmd("q", tier="salvage", remote=True))

    def test_prompt_note_overrides_web_policy(self):
        for frag in ("로컬 우선 모드", "웹 탐색 정책과 wowdb 안내는 적용하지 않는다", "지어내지 말고"):
            self.assertIn(frag, cr.LOCAL_ONLY_PROMPT)


class FlagTest(unittest.TestCase):
    def test_off_by_default_and_service_flag_exists(self):
        self.assertFalse(cr.LOCAL_FIRST)
        src = (HERE / "wask" / "service.py").read_text(encoding="utf-8")
        self.assertIn('"--local-first"', src)
        self.assertIn("claude_runner.LOCAL_FIRST = True", src)


if __name__ == "__main__":
    unittest.main()
