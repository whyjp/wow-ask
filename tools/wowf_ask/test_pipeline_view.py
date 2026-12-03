"""파이프라인(n8n 스타일) 화면 구성 요소와 세 번째 LLM 호출 기록. 브라우저 없이 소스와 서비스 동작만 확인한다."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import service as sv  # noqa: E402
import test_dashboard as td  # noqa: E402

DASH = Path(__file__).resolve().parent / "dashboard"


class ViewSourceTest(unittest.TestCase):
    def setUp(self):
        self.js = (DASH / "app.js").read_text(encoding="utf-8")
        self.css = (DASH / "style.css").read_text(encoding="utf-8")

    def test_components_exist_and_are_mounted_first(self):
        for frag in ("function pipelineFlow", "function llmTurns", "function flowGaps", "function layoutFlow", "function concurrency",
                     "function packRows", "append(card, [pipelineFlow(rec), progressTimeline(rec)"):
            self.assertIn(frag, self.js)

    def test_rows_and_summary_chips(self):
        for frag in ("'LLM 턴'", "'대기·후처리'", "'사전 조회'", "'도구 호출'", "최대 동시", "병렬로", "빈 구간", "도구 대기",
                     "빠른 답 ∥ 자세한 답 동시 진행", "salvage: '수집 자료로 정리'"):
            self.assertIn(frag, self.js)

    def test_no_inline_style_attribute_or_html_injection(self):
        flow = self.js[self.js.index("function pipelineFlow"):self.js.index("function progressTimeline")]
        self.assertNotIn("setAttribute('style'", flow)
        self.assertNotIn("innerHTML", flow)
        self.assertNotIn("style:", flow)                      # h() 속성으로 style 을 주지 않는다(CSP). 위치는 CSSOM 으로만.

    def test_styles_for_every_node_kind(self):
        for cls in (".fn-pre", ".fn-tool", ".fn-run-fast", ".fn-run-deep", ".fn-run-salvage", ".fn-llm", ".fn-gap", ".fn-fail",
                    ".fn-open", ".fedge-pre", ".fedge-tool", ".fedge-fast", ".fedge-deep", ".fedge-fail", ".fn-notext"):
            self.assertIn(cls, self.css)
        self.assertIn("prefers-reduced-motion", self.css)


class SalvageSpanTest(unittest.TestCase):
    def test_salvage_run_is_recorded_as_a_tier_run(self):
        e = td.Env()
        try:
            e.frame("Q", **td.Q, qid=f"{td.SID}-1", slot="1")
            e.settle()
            svc = e.svc
            rec = next(iter(svc._recs.values()))
            job = type("J", (), {"q": {"intent": "ask", "text": "x"}, "t_recv": rec["t_recv"], "qid": "x"})()
            res = {"tool_events": [{"name": "wowdb.search", "body": "본문"}]}
            svc.ask_fn = lambda q, **kw: {"ok": True, "lines": ["정리한 답"], "conf": "low", "tier": kw.get("tier")}
            out = svc._salvage(job, rec, res, None)
            self.assertTrue(out and out["salvaged"])
            run = [r for r in rec["tier_runs"] if r["tier"] == "salvage"][0]
            self.assertTrue(run["ok"])
            self.assertGreaterEqual(run["t1"], run["t0"])
        finally:
            e.close()


if __name__ == "__main__":
    unittest.main()
