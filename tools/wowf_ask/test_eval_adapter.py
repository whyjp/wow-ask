"""평가 도구와 실행기의 경계(docs/36a 10절): 판정기 argv 는 Claude 어댑터의 빌더가 만들고 지금과 같다. 평가 실행은 토큰 사용량과 스키마 거부 수를
원시 stream-json 이 아니라 러너 결과(timing)에서 읽고, 원시 줄을 직접 줍던 StreamTap 의 값과 같다.
"""
import hashlib
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "bench"))
import wask.claude_runner as cr  # noqa: E402
import eval_run as R  # noqa: E402
import eval_score as SC  # noqa: E402
import test_rawloop_golden as RG  # noqa: E402

JUDGE_GOLDEN = HERE / "testdata" / "judge_argv_golden.json"


def enc(a):
    return a if len(a) <= 200 else {"len": len(a), "sha256": hashlib.sha256(a.encode("utf-8")).hexdigest()}


class JudgeArgvTest(unittest.TestCase):
    def test_judge_argv_matches_golden(self):
        want = json.loads(JUDGE_GOLDEN.read_text(encoding="utf-8"))
        self.assertEqual([enc(a) for a in SC.build_judge_cmd("PROMPT-X", "haiku")], want["haiku"])
        self.assertEqual([enc(a) for a in SC.build_judge_cmd("PROMPT-Y", "sonnet")], want["sonnet"])

    def test_judge_uses_adapter_envelope_fields(self):
        class CP:
            returncode = 0
            stdout = json.dumps({"is_error": False, "structured_output": {"verdicts": [{"i": 1}]}, "total_cost_usd": 0.004})
        out = SC.claude_judge("p", "haiku", runner=lambda *a, **k: CP())
        self.assertEqual(out, {"ok": True, "verdicts": [{"i": 1}], "cost_usd": 0.004})
        CP.stdout = json.dumps({"is_error": True, "subtype": "error_max_turns", "total_cost_usd": 0.001})
        self.assertEqual(SC.claude_judge("p", "haiku", runner=lambda *a, **k: CP()),
                         {"ok": False, "error": "error_max_turns", "cost_usd": 0.001})


class DefaultAskFromRunnerResultTest(unittest.TestCase):
    def run_default_ask(self, script):
        clock = RG.Clock()
        popen = RG.make_popen(script, clock, [])
        real_ask = cr.ask

        def ask(q, **kw):
            return real_ask(q, popen=popen, **kw)
        with mock.patch.object(cr, "ask", ask), mock.patch.object(cr, "ACCEPT_REJECTED", True):
            r = R.default_ask(RG.Q, on_event=lambda e: None, local_mcp=None, wiki_mcp=None, state_mcp=None, model="haiku", timeout=30)
        cr.join_reapers(10)
        tap = R.StreamTap()
        for adv, ev in script:
            tap.feed(json.dumps(ev))
        return r, tap

    def test_usage_and_rejects_equal_stream_tap_on_normal_run(self):
        r, tap = self.run_default_ask(RG.normal_stream())
        self.assertTrue(r["ok"])
        self.assertEqual(r["usage"], tap.usage)
        self.assertEqual(r["schema_rejects"], tap.schema_rejects)
        self.assertEqual(tuple(r["usage"]), R.USAGE_KEYS)

    def test_schema_rejects_equal_stream_tap_when_answer_is_accepted(self):
        r, tap = self.run_default_ask(RG.reject_stream())
        self.assertTrue(r["ok"])
        self.assertEqual((r["schema_rejects"], tap.schema_rejects), (1, 1))
        self.assertEqual(sorted(r["usage"]), sorted(R.USAGE_KEYS))      # result 이벤트 전에 끝낸 실행은 메시지별 사용량 합계로 채운다


if __name__ == "__main__":
    unittest.main()
