"""파이프라인(n8n 스타일) 화면 구성 요소와 세 번째 LLM 호출 기록. 브라우저 없이 소스와 서비스 동작만 확인한다."""
import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wask.service as sv  # noqa: E402
import test_dashboard as td  # noqa: E402

DASH = Path(__file__).resolve().parent / "dashboard"


class ViewSourceTest(unittest.TestCase):
    def setUp(self):
        self.js = (DASH / "app.js").read_text(encoding="utf-8")
        self.css = (DASH.parents[2] / "css" / "dashboard.css").read_text(encoding="utf-8")

    def test_components_exist_and_are_mounted_first(self):
        for frag in ("function pipelineFlow", "function llmTurns", "function flowGaps", "function layoutFlow", "function concurrency",
                     "function packRows", "append(card, [pipelineFlow(rec), progressTimeline(rec)"):
            self.assertIn(frag, self.js)

    def test_rows_and_summary_chips(self):
        for frag in ("'LLM 구간'", "'대기·후처리'", "'사전 조회'", "'도구 호출'", "최대 동시", "병렬로", "빈 구간", "도구 대기",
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


def run_flow_pure(script: str):
    """app.js 의 flow-pure 구간(DOM 없는 계산)을 node 로 돌려 결과(JSON)를 돌려준다. node 가 없으면 건너뛴다."""
    node = shutil.which("node")
    if not node:
        raise unittest.SkipTest("node 없음")
    js = (DASH / "app.js").read_text(encoding="utf-8")
    pure = js[js.index("// <flow-pure>"):js.index("// </flow-pure>")]
    stubs = ("const num = (v) => (typeof v === 'number' && isFinite(v) ? v : null);"
             "const fmtDur = (s) => s.toFixed(1) + '초';")
    out = subprocess.run([node, "-e", stubs + pure + script], capture_output=True, text=True, encoding="utf-8", timeout=30)
    if out.returncode != 0:
        raise AssertionError(out.stderr)
    return json.loads(out.stdout)


# 사례(파이프라인 화면 보고): 사전 조회 1건, 도구 2건(병렬), LLM 5구간, 답 작성 도중 본문이 먼저 슬롯에 쓰임
CASE = """
const deep = { t0: 0.1, t1: 9.2 };
const pre = [{ id: 'p0', t0: 0.05, t1: 0.55 }];
const tools = [{ id: 't0', t0: 3.8, t1: 4.0 }, { id: 't1', t0: 3.8, t1: 4.0 }];
const marks = { spawn: 0.6, first_output: 2.1, compose_start: 5.9, compose: 8.6, lines_ready: 7.2, lines_written: 7.3 };
"""


class FlowDataLinksTest(unittest.TestCase):
    """도구 결과와 사전 조회가 어느 LLM 호출의 입력인지, 본문 전달이 어디서 나오는지(DOM 없는 계산)."""

    def test_segments_and_tool_to_llm_mapping(self):
        r = run_flow_pure(CASE + """
const segs = llmTurns(deep, pre, tools, marks);
const inp = llmInputs(segs, pre, tools);
console.log(JSON.stringify({ kinds: segs.map((g) => g.kind), n: segs.map((g) => g.n || null),
  pre: inp.pre && inp.pre.label, preN: inp.pre && inp.pre.n,
  tools: tools.map((c) => { const g = inp.tool.get(c); return g ? [g.label, g.n, g.t0] : null; }) }));
""")
        self.assertEqual(r["kinds"], ["boot", "turn", "turn", "final", "post"])
        self.assertEqual(r["n"], [None, 1, 2, 3, None])                 # 기동과 후처리는 LLM 호출이 아니다
        self.assertEqual((r["pre"], r["preN"]), ("LLM 턴 1", 1))        # 사전 조회: 프롬프트에 삽입 -> 첫 LLM 호출
        self.assertEqual(r["tools"], [["LLM 턴 2", 2, 4.0], ["LLM 턴 2", 2, 4.0]])   # 도구 결과: 묶음이 끝난 뒤 시작한 첫 호출
        # 입력이 되는 호출은 도구가 끝난 뒤에 시작한다
        for _label, _n, t0 in r["tools"]:
            self.assertGreaterEqual(t0, 4.0 - 0.06)

    def test_parallel_tools_with_different_ends_feed_the_same_call(self):
        r = run_flow_pure(CASE.replace("t1: 4.0 }, { id: 't1', t0: 3.8, t1: 4.0 }", "t1: 3.9 }, { id: 't1', t0: 3.85, t1: 4.0 }") + """
const segs = llmTurns(deep, pre, tools, marks);
const inp = llmInputs(segs, pre, tools);
console.log(JSON.stringify(tools.map((c) => inp.tool.get(c).n)));
""")
        self.assertEqual(r, [2, 2])

    def test_tool_with_no_following_llm_call_has_no_link(self):
        r = run_flow_pure(CASE + """
const late = [{ id: 'late', t0: 8.0, t1: 8.3 }];         // 답 작성 중에 끝난 호출: 그 결과를 받은 호출을 확인할 수 없다
const segs = llmTurns(deep, [], late, marks);
const inp = llmInputs(segs, [], late);
console.log(JSON.stringify({ to: inp.tool.get(late[0]) === null, pre: inp.pre }));
""")
        self.assertEqual(r, {"to": True, "pre": None})

    def test_no_calls_means_no_links(self):
        r = run_flow_pure(CASE + """
const segs = llmTurns(deep, [], [], marks);
const inp = llmInputs(segs, [], []);
console.log(JSON.stringify({ pre: inp.pre, tools: inp.tool.size, nodeep: llmInputs(llmTurns(null, [], [], marks), pre, tools).pre }));
""")
        self.assertEqual(r, {"pre": None, "tools": 0, "nodeep": None})

    def test_old_record_without_marks_still_maps_by_gap(self):
        r = run_flow_pure(CASE + """
const segs = llmTurns(deep, pre, tools, {});
const inp = llmInputs(segs, pre, tools);
console.log(JSON.stringify({ kinds: segs.map((g) => g.kind), tool: tools.map((c) => inp.tool.get(c).n), pre: inp.pre.n }));
""")
        self.assertEqual(r["kinds"], ["turn", "turn"])
        self.assertEqual((r["tool"], r["pre"]), ([2, 2], 1))

    def test_body_delivery_after_lines_close_inside_answer_writing(self):
        r = run_flow_pure(CASE + """
const segs = llmTurns(deep, pre, tools, marks);
const dl = lineDelivery(marks, null);
const src = bodySource(segs, dl.ready);
const fin = segs.find((g) => g.kind === 'final');
console.log(JSON.stringify({ dl, label: src.seg.label, t: src.t, finStart: fin.t0, finEnd: fin.t1 }));
""")
        d = r["dl"]
        self.assertFalse(d["est"])
        self.assertGreaterEqual(d["at"], d["ready"])                    # 슬롯에 쓴 시각은 lines 가 닫힌 시각 뒤
        self.assertGreaterEqual(d["ready"], r["finStart"])              # lines 는 답 작성을 시작한 뒤에 닫힌다
        self.assertEqual(r["label"], "답 작성(LLM)")                      # 본문의 출처는 답 작성 구간
        self.assertLessEqual(r["t"], d["at"])                           # 선은 오른쪽으로만 간다
        self.assertLess(d["at"], r["finEnd"])                           # 이 사례는 답 작성이 끝나기 전에 먼저 나간 경우다(설계대로)

    def test_body_source_is_the_segment_holding_the_close_time_not_the_first(self):
        r = run_flow_pure(CASE + """
const segs = llmTurns(deep, pre, tools, marks);        // 기동 0.6~2.1, 턴1 2.1~3.8, 턴2 4.0~5.9, 답 작성 5.9~8.6, 후처리 8.6~9.2
const at = (t) => { const b = bodySource(segs, t); return b ? [b.seg.label, b.t] : null; };
console.log(JSON.stringify([at(2.5), at(5.0), at(7.2), at(8.9), at(1.0), at(3.9), at(5.9)]));
""")
        self.assertEqual(r[0], ["LLM 턴 1", 2.5])
        self.assertEqual(r[1], ["LLM 턴 2", 5.0])                       # 첫 구간이 아니라 시각을 품은 구간
        self.assertEqual(r[2], ["답 작성(LLM)", 7.2])
        self.assertEqual(r[3], ["답 작성(LLM)", 8.6])                   # 후처리 안이면 그 앞의 마지막 LLM 구간 끝
        self.assertIsNone(r[4])                                         # 기동 중(LLM 호출 전)이면 출처 없음
        self.assertEqual(r[5][0], "LLM 턴 1")                           # 도구 실행 틈(3.8~4.0)이면 그 앞 구간
        self.assertEqual(r[6][0], "답 작성(LLM)")                        # 구간 경계(턴 2 끝 = 답 작성 시작)면 나중 구간

    def test_tool_result_goes_to_a_call_that_starts_after_it_returns_not_after_it_starts(self):
        # 도구가 5.5~6.5 에 돌고 답 작성이 5.9 에 시작한다: 결과는 6.5 에 돌아오므로 5.9 에 시작한 호출의 입력일 수 없다
        r = run_flow_pure(CASE + """
const slow = [{ id: 's', t0: 5.5, t1: 6.5 }];
const segs = llmTurns(deep, [], slow, marks);
const inp = llmInputs(segs, [], slow);
const fin = segs.find((g) => g.kind === 'final');
console.log(JSON.stringify({ finStart: fin.t0, to: inp.tool.get(slow[0]) }));
""")
        self.assertEqual(r["finStart"], 5.9)
        self.assertIsNone(r["to"])

    def test_view_failed_run_completes_from_the_run_end_and_lines_have_no_title_tooltips(self):
        js = (DASH / "app.js").read_text(encoding="utf-8")
        flow = js[js.index("function pipelineFlow"):js.index("function progressTimeline")]
        self.assertIn("if (lastLlm && !failEnd) edge(X(lastLlm.t1)", flow)          # 오류가 아닐 때만 마지막 LLM 구간 끝에서
        self.assertIn("failEnd ? 'fail' : 'out'", flow)                           # 오류면 실행 막대 끝에서 점선
        self.assertIn("오류로 끝남: 자세한 답 실행이 끝난 시각에서 이어져 종료", flow)
        self.assertNotIn("svg('title'", flow)                                      # 선 위로는 막대 줄이 덮어 툴팁이 뜨지 않는다: 설명은 막대 툴팁과 범례
        self.assertNotIn("pointer-events: stroke", (DASH.parents[2] / "css" / "dashboard.css").read_text(encoding="utf-8"))
        self.assertIn("추정: 답 메시지가 완성된 뒤 실행이 끝나기까지", flow)
        self.assertIn("확인하지 못함", flow)

    def test_delivery_clock_bases(self):
        r = run_flow_pure("""
console.log(JSON.stringify([
  lineDelivery({ spawn: 0.6, lines_ready: 7.2, lines_written: 7.3 }, { lines_ms: 6600, done_ms: 8600 }),   // 새 표시가 우선
  lineDelivery({ spawn: 0.6 }, { lines_ms: 6600, done_ms: 8600 }),    // 러너 값은 실행 시작 기준: spawn 을 더한다
  lineDelivery({ spawn: 0.6 }, { lines_ms: 7300 }),                   // 서비스가 줄을 쓸 때 남긴 값은 접수 기준: 더하지 않는다
  lineDelivery({}, { lines_ms: 6600, done_ms: 8600 }),                // 기준을 모르면 그리지 않는다
  lineDelivery({ spawn: 0.6 }, {}), lineDelivery({}, null)]));
""")
        self.assertEqual(r[0], {"at": 7.3, "ready": 7.2, "est": False})
        self.assertAlmostEqual(r[1]["at"], 7.2)
        self.assertTrue(r[1]["est"])
        self.assertEqual(r[2], {"at": 7.3, "ready": 7.3, "est": True})
        self.assertEqual(r[3:], [None, None, None])

    def test_view_wiring_draws_only_grounded_links(self):
        js = (DASH / "app.js").read_text(encoding="utf-8")
        flow = js[js.index("function pipelineFlow"):js.index("function progressTimeline")]
        for frag in ("const deepTools = toolCalls.filter((c) => !c.tier || c.tier === 'deep');", "llmTurns(deepNode, preCalls, deepTools, marks)",
                     "자세한 답이 아닌 단계의 호출이라 LLM 구간과 잇지 않음", "링크 확정과 근거 검증은 포함하지 않음",
                     "llmInputs(turns, preCalls, deepTools)", "이 도구 결과가 ${llmName(to)}의 입력", "이 도구 결과를 받은 LLM 호출을 확인할 수 없음",
                     "프롬프트에 삽입되어", "if (to) edge(", "'data est'", "num(marks.first_output) === null", "bodySource(turns, dl.ready)",
                     "'flow'", "데이터 전달", "본문 흐름", "추정", "게임이 읽는 슬롯에 쓴 시각", "본문 전달${early ? '(먼저)' : ''}",
                     "x1: Math.min(x1, x2)"):
            self.assertIn(frag, flow)
        css = (DASH.parents[2] / "css" / "dashboard.css").read_text(encoding="utf-8")
        for cls in (".fedge-data", ".fedge-flow", ".fedge-est", ".flow-legend", ".flow-sw-data", ".flow-sw-flow", ".flow-sw-est"):
            self.assertIn(cls, css)
        self.assertNotIn("setAttribute('style'", flow)


class SalvageSpanTest(unittest.TestCase):
    def test_salvage_run_is_recorded_as_a_tier_run(self):
        e = td.Env()
        try:
            e.frame("Q", **td.Q, qid=f"{td.QC}-001", slot="1")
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


class MarksTest(unittest.TestCase):
    def test_service_records_marks_once_and_compose_start(self):
        e = td.Env()
        try:
            e.frame("Q", **td.Q, qid=f"{td.QC}-001", slot="1")
            e.settle()
            svc = e.svc
            rec = next(iter(svc._recs.values()))
            rec["marks"] = {}
            svc._on_event(rec, {"type": "mark", "name": "spawn"})
            first = rec["marks"]["spawn"]
            svc._on_event(rec, {"type": "mark", "name": "spawn"})            # 같은 표시는 처음 시각을 유지한다
            svc._on_event(rec, {"type": "mark", "name": "first_output"})
            svc._on_event(rec, {"type": "tool_use", "id": "so", "name": "StructuredOutput"})
            self.assertEqual(rec["marks"]["spawn"], first)
            self.assertEqual(set(rec["marks"]), {"spawn", "first_output", "compose"})
            self.assertLessEqual(rec["marks"]["spawn"], rec["marks"]["compose"])
            self.assertIn("marks", svc.get_query(rec["qid"]))
            svc._on_event(rec, {"type": "mark", "name": ""})                 # 이름이 없으면 무시
            self.assertEqual(len(rec["marks"]), 3)
        finally:
            e.close()

    def test_on_lines_records_lines_ready_and_written_marks(self):
        e = td.Env()
        try:
            e.frame("Q", **td.Q, qid=f"{td.QC}-001", slot="1")
            e.settle()
            svc = e.svc
            rec = next(iter(svc._recs.values()))
            rec["marks"] = {"spawn": 0.1}
            job = type("J", (), {"q": {"intent": "ask", "text": "x"}, "t_recv": rec["t_recv"], "qid": rec["qid"],
                                 "slot": 1, "sid": td.SID, "key": "k"})()
            svc._on_lines(job, rec, None, ["답 한 줄"], "mid", "src")
            mk = rec["marks"]
            self.assertIn("lines_ready", mk)       # 닫힌 시각 <= 쓴 시각, 기존 표시는 그대로
            self.assertEqual(mk["spawn"], 0.1)
            self.assertIn("lines_written", mk)
            self.assertLessEqual(mk["lines_ready"], mk["lines_written"])
            self.assertIn("lines_written", svc.get_query(rec["qid"])["marks"])   # 질문 상세(대시보드 API)로 나간다
            first = dict(mk)
            svc._early.pop(rec["qid"], None)
            svc._on_lines(job, rec, None, ["답 한 줄"], "mid", "src")         # 두 번째 호출은 처음 시각을 유지한다
            self.assertEqual(rec["marks"]["lines_ready"], first["lines_ready"])
        finally:
            e.close()

    def test_single_run_path_records_a_tier_run(self):
        src = (Path(__file__).resolve().parent / "wask" / "service.py").read_text(encoding="utf-8")
        self.assertIn('if rec is not None and not rec.get("tier_runs"):', src)
        self.assertIn('"single": True', src)

    def test_runner_emits_spawn_and_first_output(self):
        src = (Path(__file__).resolve().parent / "wask" / "executors" / "claude_cli.py").read_text(encoding="utf-8")
        self.assertIn('{"type": "mark", "name": "spawn"}', src)
        self.assertIn('{"type": "mark", "name": "first_output"}', src)
        self.assertIn('{"type": "mark", "name": "compose_start"}', src)

    def test_dashboard_splits_llm_time_with_marks_and_falls_back_to_one_run(self):
        js = (DASH / "app.js").read_text(encoding="utf-8")
        for frag in ("function llmTurns(deep, pre, tools, marks)", "CLI·MCP 기동", "답 작성(LLM)", "후처리", "num(m.compose_start)", "const runsEff = runs.length ? runs",
                     "synthetic: true", "num(m.first_output)", "본문 전달"):
            self.assertIn(frag, js)


if __name__ == "__main__":
    unittest.main()
