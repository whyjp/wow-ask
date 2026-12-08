"""퀘스트 답 골격 소제목 정규화(answer_clean.normalize_shape_lines·normalize_shape_report, categories.answer_shape).
골격 꼬리 문장이 붙은 퀘스트 자유 질문의 깊은 답만 바꾸고, 목록 밖 소제목은 사전에 정확히 있을 때만 정식 이름으로 바꾼다."""
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import wask.answer_clean as ac  # noqa: E402
import wask.categories as cat  # noqa: E402
import wask.claude_runner as cr  # noqa: E402
from wask.executors.base import Capabilities, RunResult  # noqa: E402
from wask.harness_run import RunCollector  # noqa: E402

SHAPE = cat.QUEST_SHAPE

# 측정 기록(claude 반복)에 나온 모양을 줄인 골든 입출력
GOLDEN_IN = [
    "{q:1258} 퀘스트는 집게 다리 12개를 {g:4794}에게 가져가는 것입니다.",
    "[모으는 곳] 늪지게 {g:922}와 괴물게 {g:1088}에게서 나옵니다.",
    "· 드롭 확률은 약 80%입니다.",
    "[남은 개수] 진행 값이 비어 있어 확인하지 못했습니다.",
    "[납품] 12개가 모이면 {g:4794}에게 가져가 완료합니다.",
    "[보상 비교] 두 반지 중 하나를 고릅니다.",
    "[{i:12544}] 방어구 +150, 체력 +7",
    "[{i:12545}] 주문력 +18",
    "[방전 기준] 방어 전문화 전사로 봅니다.",
    "[확인 필요] 선행 충족 여부는 확인하지 못했습니다.",
    "[주의] 커뮤니티 자료라 다를 수 있습니다.",
    "레벨 범위는 포에버 확인 전입니다.",
]
GOLDEN_OUT = [
    "{q:1258} 퀘스트는 집게 다리 12개를 {g:4794}에게 가져가는 것입니다.",
    "[목표] 늪지게 {g:922}와 괴물게 {g:1088}에게서 나옵니다.",
    "· 드롭 확률은 약 80%입니다.",
    "진행 값이 비어 있어 확인하지 못했습니다.",
    "[완료] 12개가 모이면 {g:4794}에게 가져가 완료합니다.",
    "[보상] 두 반지 중 하나를 고릅니다.",
    "· {i:12544}: 방어구 +150, 체력 +7",
    "· {i:12545}: 주문력 +18",
    "[방전 기준] 방어 전문화 전사로 봅니다.",
    "[주의] 선행 충족 여부는 확인하지 못했습니다.",
    "커뮤니티 자료라 다를 수 있습니다.",
    "레벨 범위는 포에버 확인 전입니다.",
]


class NormalizeLinesTest(unittest.TestCase):
    def test_golden(self):
        self.assertEqual(ac.normalize_shape_lines(GOLDEN_IN, SHAPE), GOLDEN_OUT)

    def test_idempotent_and_no_growth(self):
        once = ac.normalize_shape_lines(GOLDEN_IN, SHAPE)
        self.assertEqual(ac.normalize_shape_lines(once, SHAPE), once)
        self.assertLessEqual(len(once), len(GOLDEN_IN))

    def test_pool_labels_unchanged_bytes(self):
        ls = ["핵심 답.", "[진행 중] a", "· b", "[받을 수 있음] c", ">· d", "[보상] e", "[주의] f", "끝 문장"]
        self.assertEqual(ac.normalize_shape_lines(ls, SHAPE), ls)

    def test_unknown_label_kept_verbatim(self):
        ls = ["답", "[레벨 40 전후, 지금 받을 수 있음]", "· {q:1}", "[보상 위치] x", "[가는 길]  y"]
        self.assertEqual(ac.normalize_shape_lines(ls, SHAPE), ls)

    def test_exact_match_only(self):
        self.assertEqual(ac.normalize_shape_lines(["답", "[받는 위치 안내] x"], SHAPE), ["답", "[받는 위치 안내] x"])
        self.assertEqual(ac.normalize_shape_lines(["답", "[ 받는 위치 : ] x"], SHAPE), ["답", "[받는 곳] x"])

    def test_duplicate_merge_moves_block_to_first(self):
        ls = ["답", "[보상] a", "· a1", "[주의] b", "[보상 아이템] c", "· c1", "[주의]", "· d"]
        self.assertEqual(ac.normalize_shape_lines(ls, SHAPE), ["답", "[보상] a", "· a1", "c", "· c1", "[주의] b", "· d"])

    def test_token_label_mixed_and_first(self):
        self.assertEqual(ac.normalize_shape_lines(["답", "[보상 {i:5}] 반지"], SHAPE), ["답", "[보상] {i:5}: 반지"])
        self.assertEqual(ac.normalize_shape_lines(["[{i:5}] 반지가 답"], SHAPE), ["{i:5}: 반지가 답"])
        self.assertEqual(ac.normalize_shape_lines(["답", "[{i:5}]"], SHAPE), ["답", "· {i:5}"])
        long = ["답", "[{i:5}] " + "가" * (ac.MAX_LINE_CHARS - 8)]
        self.assertLessEqual(len(ac.normalize_shape_lines(long, SHAPE)[1]), ac.MAX_LINE_CHARS)

    def test_tokens_survive(self):
        toks = lambda ls: sorted(t for x in ls for t in ac._REF_TOKEN.findall(x))  # noqa: E731
        self.assertEqual(toks(ac.normalize_shape_lines(GOLDEN_IN, SHAPE)), toks(GOLDEN_IN))

    def test_aliases_target_pool(self):
        labels, aliases = SHAPE
        self.assertTrue(set(aliases.values()) <= set(labels))
        self.assertFalse(set(aliases) & set(labels))


class NormalizeReportTest(unittest.TestCase):
    def test_bracketed_and_alias_headings_merged(self):
        rep = {"headline": "h", "sections": [{"heading": "[보상 비교]", "items": ["a"]}, {"heading": "[추천 이유]", "items": ["b"]},
                                             {"heading": "보상 아이템", "items": ["c"]}, {"heading": "받는 위치", "items": ["d"]}]}
        out = ac.normalize_shape_report(rep, SHAPE)
        self.assertEqual(out["sections"], [{"heading": "보상", "items": ["a", "c"]}, {"heading": "추천 이유", "items": ["b"]},
                                           {"heading": "받는 곳", "items": ["d"]}])
        self.assertEqual(rep["sections"][0]["heading"], "[보상 비교]")           # 입력은 바꾸지 않는다

    def test_merge_item_cap_and_empty(self):
        rep = {"sections": [{"heading": "보상", "items": ["x"] * 6}, {"heading": "보상 비교", "items": ["y"] * 6}]}
        self.assertEqual(len(ac.normalize_shape_report(rep, SHAPE)["sections"][0]["items"]), 8)
        self.assertEqual(ac.normalize_shape_report({"headline": "h"}, SHAPE), {"headline": "h"})


class ParseFinalShapeTest(unittest.TestCase):
    final = {"data": {"lines": GOLDEN_IN, "conf": "mid"}}

    def test_deep_with_shape_normalizes_then_fills(self):
        res = ac.parse_final(self.final, "deep", SHAPE)
        self.assertEqual(res["lines"], GOLDEN_OUT)
        self.assertEqual([s["heading"] for s in res["report"]["sections"]], ["목표", "완료", "보상", "방전 기준", "주의"])

    def test_model_sections_differ_rebuilt_from_lines(self):
        final = {"data": {"lines": GOLDEN_IN, "conf": "mid", "report": {"sections": [{"heading": "[보상 비교]", "items": ["a"]},
                                                                                     {"heading": "추천 이유", "items": ["b"]}]}}}
        got = ac.parse_final(final, "deep", SHAPE)["report"]["sections"]
        self.assertEqual([s["heading"] for s in got], ["목표", "완료", "보상", "방전 기준", "주의"])
        self.assertEqual(got, ac.fill_report({}, GOLDEN_OUT)["sections"])
        self.assertEqual(ac.parse_final(final, "deep")["report"]["sections"][0]["heading"], "[보상 비교]")   # 골격 밖 질문은 그대로

    def test_model_sections_same_after_mapping_kept(self):
        lines = ["답", "[받는 위치] x", "[보상 비교] y"]
        secs = [{"heading": "[받는 위치]", "items": ["모델 항목 1"]}, {"heading": "보상 선택지", "items": ["모델 항목 2"]}]
        got = ac.parse_final({"data": {"lines": lines, "conf": "mid", "report": {"sections": secs}}}, "deep", SHAPE)["report"]
        self.assertEqual(got["sections"], [{"heading": "받는 곳", "items": ["모델 항목 1"]}, {"heading": "보상", "items": ["모델 항목 2"]}])

    def test_align_rules(self):
        rep = {"headline": "h", "sections": [{"heading": "A", "items": ["x"]}]}
        self.assertEqual(ac.align_shape_sections(rep, ["답", "[A] 1"]), rep)                 # 같으면 그대로
        self.assertEqual(ac.align_shape_sections(rep, ["답", "소제목 없음"]), rep)           # lines 에 소제목이 없으면 그대로
        self.assertEqual(ac.align_shape_sections(rep, ["답", "[B] 1"]), {"headline": "h"})   # 다르면 비운다
        self.assertEqual(ac.align_shape_sections(rep, ["답", "[A] 1", "[B] 2"]), {"headline": "h"})   # 순서·개수까지 같아야 한다
        self.assertEqual(ac.align_shape_sections({}, ["답", "[A] 1"]), {})
        seven = ["답"] + [f"[S{i}] x" for i in range(7)]
        six = {"sections": [{"heading": f"S{i}", "items": ["x"]} for i in range(6)]}
        self.assertEqual(ac.align_shape_sections(six, seven), six)                          # fill_report 처럼 앞 6개로 비교

    def test_without_shape_or_not_deep_unchanged(self):
        self.assertEqual(ac.parse_final(self.final, "deep")["lines"], GOLDEN_IN)
        for tier in ("fast", "salvage"):
            self.assertEqual(ac.parse_final(self.final, tier, SHAPE)["lines"], ac.parse_final(self.final, tier)["lines"], tier)


Q = {"race": "Human", "faction": "Alliance", "class": "PRIEST", "level": 40, "locale": "koKR", "intent": "ask"}


class AnswerShapeTest(unittest.TestCase):
    def test_quest_free_question_only(self):
        self.assertIs(cat.answer_shape({**Q, "text": "엘윈 숲에 공주 잡아 오라는 퀘 어디서 받아?"}), SHAPE)
        self.assertIsNone(cat.answer_shape({**Q, "text": "전사 방어도 올리는 법"}))
        self.assertIsNone(cat.answer_shape({**Q, "intent": "growth", "text": ""}))       # 프리셋(성장 묶음에 퀘스트가 있다)
        self.assertIsNone(cat.answer_shape({**Q, "text": "퀘 주는 NPC가 없어 어디 갔어?"}))   # NPC 부재 질문(자기 답 구조가 있다)

    def test_same_condition_as_harness(self):
        for text in ("엘윈 숲에 공주 잡아 오라는 퀘 어디서 받아?", "하이잘 연퀘 어디서 시작해?", "전사 방어도 올리는 법",
                     "여기서 할 만한 퀘 뭐 있어?", "퀘 주는 NPC가 없어 어디 갔어?"):
            q = {**Q, "text": text}
            self.assertEqual(cat.answer_shape(q) is not None, cat.QUEST_SHAPE_NOTICE in cat.harness_for(q), text)


class LinesFirstTest(unittest.TestCase):
    def _fire(self, tier, shape):
        got = []
        col = RunCollector(tier=tier, wdog=type("W", (), {"on_event": lambda self, e: None})(), cancel=None, stop_watch=None,
                           on_event=lambda e: None, clock=lambda: 0.0, t_run0=0.0, on_lines=lambda ls, c, s: got.append(ls),
                           shape=shape)
        col.handle({"type": "mark", "name": "compose_start"})
        import json
        col.handle({"type": "partial", "delta": json.dumps({"lines": GOLDEN_IN, "conf": "mid", "src": "x"}, ensure_ascii=False)})
        return got[0]

    def test_deep_shape_normalized_like_final(self):
        self.assertEqual(self._fire("deep", SHAPE), GOLDEN_OUT)

    def test_no_shape_or_fast_unchanged(self):
        self.assertEqual(self._fire("deep", None), GOLDEN_IN)
        self.assertEqual(self._fire("fast", SHAPE), GOLDEN_IN[:ac.FAST_MAX_LINES])


class ShapeExecutor:
    route_id = "fake_exec"
    caps = Capabilities(owns_tool_loop=False, structured="schema", partial=False, tool_events=True, web="none",
                        hard_isolation=True, cost="tokens")

    def run(self, req, emit, cancel):
        emit({"type": "final", "is_error": False, "subtype": "success", "text": None, "cost_usd": None, "ms": 1, "turns": 1,
              "data": {"lines": GOLDEN_IN, "conf": "mid", "src": "x"}})
        return RunResult(end="completed", extras={"timing": {}, "estimate": {"cost_usd": None, "turns": 1, "usage": {}}})


class ShapePartialExecutor(ShapeExecutor):
    """답 조각(partial)을 내는 가짜 실행기: 줄 먼저 쓰기 경로를 러너까지 거쳐 본다."""
    caps = Capabilities(owns_tool_loop=False, structured="schema", partial=True, tool_events=True, web="none",
                        hard_isolation=True, cost="tokens")

    def run(self, req, emit, cancel):
        import json
        emit({"type": "mark", "name": "compose_start"})
        emit({"type": "partial", "delta": json.dumps({"lines": GOLDEN_IN, "conf": "mid", "src": "x"}, ensure_ascii=False)})
        return super().run(req, emit, cancel)


def _no_popen(*a, **k):
    raise AssertionError("주입한 실행기가 있으면 Claude CLI 를 띄우지 않는다")


class RunnerWiringTest(unittest.TestCase):
    def test_quest_question_normalized(self):
        res = cr.ask({**Q, "text": "엘윈 숲에 공주 잡아 오라는 퀘 어디서 받아?"}, executor=ShapeExecutor(), popen=_no_popen,
                     runner=_no_popen, prefetch=False)
        self.assertEqual(res["lines"], GOLDEN_OUT)

    def test_lines_first_through_runner(self):
        got = []
        cr.ask({**Q, "text": "엘윈 숲에 공주 잡아 오라는 퀘 어디서 받아?"}, executor=ShapePartialExecutor(), popen=_no_popen,
               runner=_no_popen, prefetch=False, on_lines=lambda ls, c, s: got.append(ls))
        self.assertEqual(got, [GOLDEN_OUT])

    def test_other_question_untouched(self):
        res = cr.ask({**Q, "text": "전사 방어도 올리는 법"}, executor=ShapeExecutor(), popen=_no_popen, runner=_no_popen, prefetch=False)
        self.assertEqual(res["lines"], GOLDEN_IN)

    def test_non_streaming_path(self):
        import json
        out = json.dumps({"result": json.dumps({"lines": GOLDEN_IN, "conf": "mid"}, ensure_ascii=False)}, ensure_ascii=False)

        class CP:
            returncode, stdout, stderr = 0, out, ""
        res = cr.ask({**Q, "text": "엘윈 숲에 공주 잡아 오라는 퀘 어디서 받아?"}, runner=lambda *a, **k: CP(), prefetch=False)
        self.assertEqual(res["lines"], GOLDEN_OUT)


if __name__ == "__main__":
    unittest.main()
