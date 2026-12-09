"""playground 세션 디버깅 지원 시험: 요청 번호(qid) 표시·복사, 오류 상세(`timing.err_detail`: 위반한 도구 이름) 기록·표시, 로그·트레이스 연계.

가짜 CLI·가짜 실행기·가짜 DOM 만 쓴다(모델 호출·로그인·브라우저 없음).

python -X utf8 -W ignore::ResourceWarning -m unittest test_pgdebug   (tools/wowf_ask 폴더에서)
"""
import os as _os_agy
_os_agy.environ.setdefault("WASK_ENABLE_AGY", "1")   # agy 경로는 기본 꺼짐(routes.OPT_IN). 시험은 켠 상태에서 돈다
import test_support_guard as testguard

testguard.install()
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import test_agy_adapter as TA  # noqa: E402
import test_codex_executor as TC  # noqa: E402
import wask.dashboard_server as ds  # noqa: E402
import wask.playground as pg  # noqa: E402
from test_playground_api import Env  # noqa: E402
from wask.executors import agy_cli  # noqa: E402
from wask.executors.base import ERR_DETAIL, err_detail  # noqa: E402

PRIVATE = "SECRET-ARG-C:\\Users\\someone\\private.txt rm -rf 질문본문"


def tearDownModule():
    assert not testguard.VIOLATIONS, f"벤더 CLI 실행 시도: {testguard.VIOLATIONS}"


# ---------------------------------------------------------------- 이름 정리
class ErrDetailHelperTest(unittest.TestCase):
    def test_shape_and_limits(self):
        self.assertEqual(err_detail("tool", "run_command"), "tool:run_command")
        self.assertEqual(err_detail("item", "command_execution"), "item:command_execution")
        self.assertEqual(err_detail("tool", "mcp__wowother__lookup"), "tool:mcp__wowother__lookup")
        self.assertEqual(err_detail("tool", "a.b-c:d"), "tool:a.b-c:d")                 # 허용 문자 ._-: 는 그대로
        self.assertEqual(len(err_detail("tool", "x" * 500)), len("tool:") + 64)            # 이름은 64자까지
        self.assertEqual(err_detail("tool", "x" * 64), "tool:" + "x" * 64)

    def test_unsafe_characters_become_question_marks(self):
        self.assertEqual(err_detail("tool", "agy_mcp:srv/tool"), "tool:agy_mcp:srv?tool")
        self.assertEqual(err_detail("tool", "a b\tc\nd"), "tool:a?b?c?d")
        self.assertEqual(err_detail("tool", "한글 이름"), "tool:?????")
        self.assertEqual(err_detail("tool", "<script>x</script>"), "tool:?script?x??script?")
        self.assertEqual(err_detail("tool", "C:\\Users\\a\\b"), "tool:C:?Users?a?b")
        for name in (PRIVATE, "\x00\x1f\x7f", "\ud800"):
            out = err_detail("tool", name)
            self.assertTrue(pg.DETAIL_RE.match(out), repr(out))

    def test_non_text_names_give_nothing(self):
        for bad in (None, "", 5, ["x"], {"a": 1}, b"x"):
            self.assertIsNone(err_detail("tool", bad), repr(bad))

    def test_result_always_matches_the_shape_the_service_accepts(self):
        for name in ("run_command", "x" * 100, "a/b", "한글", PRIVATE, "mcp__a__b"):
            self.assertRegex(err_detail("tool", name), pg.DETAIL_RE)
            self.assertRegex(err_detail("item", name), pg.DETAIL_RE)


# ---------------------------------------------------------------- 어댑터
AGY_CASES = {"agy_shell": "tool:run_command", "agy_shell_type": "tool:tool", "agy_web": "tool:search_web",
             "agy_unlisted_tool": "tool:mcp__wowother__lookup", "agy_unprefixed_server": "tool:agy_mcp:wowlocal?lookup",
             "agy_bare_mcp": "tool:call_mcp_tool", "agy_resources": "tool:list_resources", "agy_read_other": "tool:read_file",
             "agy_read_other_server": "tool:read_file", "agy_read_dotdot": "tool:read_file"}
CODEX_CASES = {"codex_shell": "item:command_execution", "codex_shell_then_complete": "item:command_execution",
               "file_change": "item:file_change", "web_search": "item:web_search", "collab_call": "item:collab_tool_call",
               "tool_outside_allowlist": "item:tool_outside_allowlist", "tool_not_in_req_tools": "item:tool_outside_allowlist",
               "unknown_item": "item:local_shell_call", "item_failed_command": "item:command_execution"}


class AgyDetailTest(unittest.TestCase):
    def run_case(self, scenario):
        rig = TA.Rig(self, scenario)
        res, ev = rig.run(tools=(TA.LOOKUP,), mcp=(TA.McpServer("wowlocal", command="py"),))
        return res, ev

    def test_every_violation_scenario_records_only_the_tool_name(self):
        for scenario, want in AGY_CASES.items():
            with self.subTest(scenario):
                res, ev = self.run_case(scenario)
                self.assertEqual((res.end, res.error.message), ("error", "isolation_violation"))
                self.assertEqual(res.extras["timing"][ERR_DETAIL], want)
                self.assertEqual(set(res.extras), {"timing", "estimate", "exit_code"})          # 어댑터 계약의 키는 그대로
                self.assertRegex(res.extras["timing"][ERR_DETAIL], pg.DETAIL_RE)

    def test_the_detail_is_only_on_failures(self):
        rig = TA.Rig(self, "ok")
        res, _ = rig.run()
        self.assertEqual(res.end, "completed")
        self.assertNotIn(ERR_DETAIL, res.extras["timing"])
        rig = TA.Rig(self, "auth_fail")
        res, _ = rig.run()
        self.assertEqual(res.error.message, "auth_required")
        self.assertNotIn(ERR_DETAIL, res.extras["timing"])

    def test_arguments_and_paths_never_reach_the_detail_or_the_result(self):
        pr = agy_cli.RawEventParser(agy_cli.allowed_names((TA.LOOKUP,)))
        su = {"step_index": 3, "state": "ACTIVE", "step_type": "tool", "tool_name": "run_command",
              "tool_info": {"name": "run_command", "parameters": {"CommandLine": PRIVATE, "Cwd": "C:\\Users\\someone"}}}
        pr.feed({"event": "step_update", "step_update": su})
        self.assertEqual(pr.violation, "run_command")
        detail = err_detail("tool", pr.violation)
        self.assertEqual(detail, "tool:run_command")
        for secret in ("SECRET", "someone", "private", "rm -rf", "질문본문", "C:"):
            self.assertNotIn(secret, detail)
        # 이름 자리에 경로·질문이 들어와도(비정상 입력) 허용 문자 밖은 모두 가려지고 64자를 넘지 않는다
        pr2 = agy_cli.RawEventParser(agy_cli.allowed_names((TA.LOOKUP,)))
        pr2.feed({"event": "step_update", "step_update": {"step_index": 1, "state": "ACTIVE", "step_type": "tool", "tool_name": PRIVATE,
                                                          "tool_info": {"name": PRIVATE}}})
        d2 = err_detail("tool", pr2.violation)
        self.assertRegex(d2, pg.DETAIL_RE)
        self.assertNotIn("\\", d2)
        self.assertNotIn(" ", d2)
        self.assertNotIn("질문본문", d2)
        self.assertLessEqual(len(d2), len("tool:") + 64)


class CodexDetailTest(unittest.TestCase):
    def test_every_violation_scenario_records_only_the_item_kind(self):
        for scenario, want in CODEX_CASES.items():
            with self.subTest(scenario):
                rig = TC.Rig(self, scenario, reap_grace=60)
                res = rig.run()
                self.assertEqual((res.end, res.error.message), ("error", "isolation_violation"))
                self.assertEqual(res.extras["timing"][ERR_DETAIL], want)
                self.assertEqual(set(res.extras), {"timing", "estimate", "exit_code"})
                self.assertRegex(res.extras["timing"][ERR_DETAIL], pg.DETAIL_RE)

    def test_the_detail_is_only_on_violations(self):
        for scenario in ("exec_ok", "exec_auth_failed", "exec_rate_limit"):
            with self.subTest(scenario):
                rig = TC.Rig(self, scenario)
                res = rig.run()
                self.assertNotIn(ERR_DETAIL, res.extras["timing"])


# ---------------------------------------------------------------- 하네스 통과(claude_runner 는 고치지 않는다)
class RunnerConduitTest(unittest.TestCase):
    """실제 `claude_runner.ask`(고정 하네스)가 어댑터 extras 의 오류 상세를 결과의 timing 에 그대로 실어 보내는지."""

    def rt(self, scenario):
        rig = TA.Rig(self, scenario)
        tmp = tempfile.mkdtemp(dir=TA.TMP_ROOT)
        self.addCleanup(shutil.rmtree, tmp, True)
        return rig, rig.runtime(TA.acked_store(tmp))

    def test_violation_detail_survives_the_harness(self):
        rig, rt = self.rt("agy_shell")
        res = rt.resolve(TA.ROUTE).ask_fn(TA.GOOD, wowdb=False, timeout=60)
        self.assertEqual((res["ok"], res["error"], res["error_kind"]), (False, "isolation_violation", "isolation_violation"))
        self.assertEqual(res["timing"][ERR_DETAIL], "tool:run_command")
        self.assertRegex(res["timing"][ERR_DETAIL], pg.DETAIL_RE)

    def test_the_blocked_follow_up_has_no_detail(self):
        rig, rt = self.rt("agy_shell")
        rt.resolve(TA.ROUTE).ask_fn(TA.GOOD, wowdb=False, timeout=60)
        again = rt.resolve(TA.ROUTE).ask_fn(TA.GOOD, wowdb=False, timeout=60)
        self.assertEqual(again["error_kind"], "policy_blocked")
        self.assertNotIn(ERR_DETAIL, (again.get("timing") or {}))


# ---------------------------------------------------------------- 서비스 기록·로그·트레이스·API
def violating_ask(detail="tool:run_command", error="isolation_violation"):
    def ask(query, on_event=None, tier="deep", proc_holder=None, timeout=None, **kw):
        res = {"ok": False, "error": error, "error_kind": error, "timing": {"init_ms": 1, "done_ms": 5}}
        if detail is not None:
            res["timing"][ERR_DETAIL] = detail
        return res
    return ask


class RecordAndApiTest(unittest.TestCase):
    def setUp(self):
        self.e = Env(ask=violating_ask())
        self.addCleanup(self.e.close)

    def ask(self):
        code, r = self.e.ask_post("오그리마 경매장 어디야?")
        self.assertEqual(code, 202)
        rec = self.e.wait_done(r["qid"])
        return r, rec

    def test_the_detail_is_in_the_record_the_api_and_the_persisted_line(self):
        r, rec = self.ask()
        qid = r["qid"]
        self.assertEqual((rec["status"], rec["err"]), ("error", "isolation_violation"))
        self.assertEqual(rec["timing"][ERR_DETAIL], "tool:run_command")
        code, d = self.e.get(f"/api/query/{qid}")
        self.assertEqual((code, d["qid"], d["err"]), (200, qid, "isolation_violation"))
        self.assertEqual(d["timing"][ERR_DETAIL], "tool:run_command")
        persisted = self.e.svc.store.resolve(qid)                       # 영구 기록(queries.jsonl 줄)에도 같은 값
        self.assertEqual(persisted["timing"][ERR_DETAIL], "tool:run_command")
        self.assertEqual(persisted["err"], "isolation_violation")

    def test_the_log_line_carries_qid_code_and_detail_and_attaches_to_the_record(self):
        r, rec = self.ask()
        qid = r["qid"]
        lines = [x["msg"] if isinstance(x, dict) else str(x) for x in self.e.svc.logring.find((qid,), since=0)]
        mine = [x for x in lines if "질의 실패" in x]
        self.assertEqual(len(mine), 1, lines)
        self.assertIn(qid, mine[0])
        self.assertIn("isolation_violation", mine[0])
        self.assertIn("tool:run_command", mine[0])
        self.assertTrue(any(f"오류(isolation_violation) {qid}" in x for x in lines), lines)    # 서비스의 기존 줄과 같은 qid 로 이어진다
        rec_log = json.dumps(self.e.svc.store.resolve(qid).get("log"), ensure_ascii=False)
        self.assertIn("tool:run_command", rec_log)
        for private in ("오그리마", "경매장"):
            self.assertNotIn(private, " ".join(lines))                       # 질문 내용은 줄에 없다

    def test_the_trace_summary_shows_the_failure_event(self):
        r, rec = self.ask()
        code, tr = self.e.get(f"/api/playground/trace/{r['qid']}")
        self.assertEqual(code, 200)
        fails = [ev for ev in tr["events"] if ev["type"] == "failure"]
        self.assertEqual(len(fails), 1, tr["events"])
        self.assertEqual((fails[0]["subtype"], fails[0]["err_detail"], fails[0]["ok"]), ("isolation_violation", "tool:run_command", False))
        code, raw = self.e.get(f"/api/playground/trace/{r['qid']}?raw=1")
        self.assertEqual(code, 200)
        self.assertEqual([ev["err_detail"] for ev in raw["events"] if ev["type"] == "failure"], ["tool:run_command"])

    def test_values_that_are_not_the_adapter_shape_are_dropped(self):
        for bad in ("run_command", "tool:a b", "TOOL:x", "tool:" + "x" * 65, "<b>x</b>", "tool:한글", PRIVATE):
            with self.subTest(bad=bad):
                v = pg.failure_view({"ok": False, "error": "isolation_violation", "timing": {ERR_DETAIL: bad}})
                self.assertEqual(v, ("isolation_violation", None))
        self.assertEqual(pg.failure_view({"ok": False, "error": "isolation_violation", "timing": {ERR_DETAIL: "tool:x"}}), ("isolation_violation", "tool:x"))
        self.assertIsNone(pg.failure_view({"ok": True, "timing": {ERR_DETAIL: "tool:x"}}))
        self.assertIsNone(pg.failure_view("x"))
        self.assertEqual(pg.failure_view({"ok": False, "error": "a\nb" + "z" * 100})[0].count("\n"), 0)
        self.assertLessEqual(len(pg.failure_view({"ok": False, "error": "z" * 100})[0]), 60)

    def test_a_failure_without_detail_logs_the_code_alone(self):
        e = Env(ask=violating_ask(detail=None, error="timeout"))
        self.addCleanup(e.close)
        code, r = e.ask_post("질문")
        e.wait_done(r["qid"])
        lines = [x["msg"] if isinstance(x, dict) else str(x) for x in e.svc.logring.find((r["qid"],), since=0)]
        self.assertTrue(any(x.endswith(f"질의 실패 {r['qid']} timeout") for x in lines), lines)
        d = e.get(f"/api/query/{r['qid']}")[1]
        self.assertNotIn(ERR_DETAIL, d["timing"])

    def test_a_successful_query_logs_no_failure_line(self):
        e = Env()
        self.addCleanup(e.close)
        code, r = e.ask_post("질문")
        e.wait_done(r["qid"])
        lines = [x["msg"] if isinstance(x, dict) else str(x) for x in e.svc.logring.find((r["qid"],), since=0)]
        self.assertFalse(any("질의 실패" in x for x in lines), lines)
        tr = e.get(f"/api/playground/trace/{r['qid']}")[1]
        self.assertEqual([ev for ev in tr["events"] if ev["type"] == "failure"], [])


# ---------------------------------------------------------------- 화면(playground.js): 가짜 DOM 으로 실제 렌더링
JS_HARNESS = r"""
'use strict';
const path = process.argv[2];
class FNode {
  constructor(tag, text) { this.tag = tag; this.nodeType = text === undefined ? 1 : 3; this.attrs = {}; this.kids = []; this.on = {}; this.own = text === undefined ? '' : text;
    this.classes = new Set(); this.hidden = false; this.value = ''; this.disabled = false; this.parent = null; this.scrollHeight = 0; this.scrollTop = 0; this.clientHeight = 0; }
  get textContent() { return this.nodeType === 3 ? this.own : this.kids.map((k) => k.textContent).join(''); }
  set textContent(v) { this.kids = []; this.own = ''; if (v !== '' && v !== null) this.appendChild(new FNode(null, String(v))); }
  appendChild(k) { k.parent = this; this.kids.push(k); return k; }
  replaceChildren(...ks) { this.kids = []; for (const k of ks) this.appendChild(k); }
  setAttribute(k, v) { this.attrs[k] = String(v); if (k === 'hidden') this.hidden = true; if (k === 'class') this.classes = new Set(String(v).split(/\s+/)); }
  getAttribute(k) { return this.attrs[k]; }
  addEventListener(ev, fn) { (this.on[ev] = this.on[ev] || []).push(fn); }
  get classList() { const s = this; return { toggle(c, f) { if (f === undefined ? !s.classes.has(c) : f) s.classes.add(c); else s.classes.delete(c); }, add(c) { s.classes.add(c); }, remove(c) { s.classes.delete(c); } }; }
  focus() {}
  has(c) { return this.classes.has(c); }
  all(pred, out = []) { if (this.nodeType === 1 && pred(this)) out.push(this); for (const k of this.kids) k.all(pred, out); return out; }
  async click() { for (const fn of this.on.click || []) await fn({}); }
}
globalThis.Node = FNode;
const clip = [];
const state = { clipboard: true, exec: true, selected: 0 };
Object.defineProperty(globalThis, 'navigator', { configurable: true, value: { get clipboard() { return state.clipboard ? { writeText: async (t) => { clip.push(t); } } : undefined; } } });
globalThis.document = {
  hidden: false, createElement: (t) => new FNode(t), createTextNode: (t) => new FNode(null, String(t)), addEventListener() {},
  createRange: () => ({ selectNodeContents() {} }), execCommand: () => state.exec,
};
globalThis.window = { getSelection: () => ({ removeAllRanges() {}, addRange() { state.selected++; } }) };
globalThis.setInterval = () => 0;
const views = {}, sse = {};
const posts = [];
let askN = 0;
const caps = { limits: { text_max: 200 }, connect: { ready: true, routes: [] }, tools: [] };
const resp = (status, data) => ({ ok: status >= 200 && status < 300, status, json: async () => data, headers: { get: () => null } });
globalThis.fetch = async (url) => (url === '/api/playground/capabilities' ? resp(200, caps) : resp(404, null));
window.WaskDash = {
  registerView: (n, fn) => { views[n] = fn; }, onSse: (n, fn) => { sse[n] = fn; },
  writeFetch: async (url, o) => { posts.push([url, JSON.parse(o.body)]); askN++; return resp(202, { qid: `PL0ACD-00${askN}`, session: 'PL0ACD', status: 'queued' }); },
};
require(path);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const text = (n) => n.textContent;
(async () => {
  const body = new FNode('div');
  views.playground(body);
  await sleep(30);
  const out = {};
  const q = (cls) => body.all((n) => n.has(cls));
  out.sessHiddenAtStart = q('pg-sess')[0].hidden;
  const ta = body.all((n) => n.attrs.id === 'pg-text')[0];
  ta.value = '오그리마 경매장?';
  for (const fn of ta.on.input || []) fn({});
  await q('pg-send')[0].click();
  await sleep(100);
  out.posted = posts.map((p) => p[0]);
  out.bubbleQid = q('pg-bubble-a').map((n) => n.attrs['data-qid']);
  out.idrow = q('pg-idrow').map(text);
  out.sess = q('pg-sess').map((n) => [n.hidden, text(n)]);
  out.copyButtons = q('pg-copy').length;
  out.link = q('pg-idlink').map((n) => [n.attrs.href, n.attrs.target, n.attrs.rel]);
  // 복사 버튼: 요청 번호와 대화 번호
  const copies = q('pg-copy');
  for (const b of copies) await b.click();
  out.clip = clip.slice();
  out.afterCopy = copies.map(text);
  // 폴백: 클립보드가 없으면 글자를 선택하고 execCommand
  state.clipboard = false; clip.length = 0;
  await copies[0].click();
  out.fallbackCopied = [copies[0].textContent, clip.length, state.selected];
  state.exec = false; await copies[0].click();
  out.fallbackSelected = copies[0].textContent;
  // 오류로 끝난 답: SSE 의 answer 이벤트(질의 상세)
  sse.answer({ qid: 'PL0ACD-001', status: 'error', err: 'isolation_violation', lines: [], timing: { err_detail: 'tool:run_command' } });
  await sleep(150);
  out.errBubble = q('pg-bubble-a').map(text);
  out.errRole = q('pg-err').map(text);
  out.code = q('pg-code').map(text);
  out.detail = q('pg-detail').map(text);
  out.idrowAfter = q('pg-idrow').map(text);
  // 오류 코드가 있어도 답이 나온 질의(확인된 사실로 답함): 오류 문구 없이 코드와 상세만 작게
  ta.value = '다시';
  for (const fn of ta.on.input || []) fn({});
  await q('pg-send')[0].click();
  await sleep(100);
  sse.answer({ qid: 'PL0ACD-002', status: 'done', err: 'deep_fail', lines: ['확인된 사실입니다.'], timing: { err_detail: 'tool:run_command' } });
  await sleep(150);
  out.second = { qids: q('pg-bubble-a').map((n) => n.attrs['data-qid']), errs: q('pg-err').length, foot: q('pg-foot').map(text), idrows: q('pg-idrow').map(text) };
  console.log(JSON.stringify(out));
  process.exit(0);
})().catch((e) => { console.error(e); process.exit(1); });
"""


class ScreenTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.node = shutil.which("node")

    def run_js(self):
        if not self.node:
            self.skipTest("node 없음")
        with tempfile.TemporaryDirectory() as d:
            h = Path(d) / "case.js"
            h.write_text(JS_HARNESS, encoding="utf-8")
            r = subprocess.run([self.node, str(h), str(ds.STATIC_DIR / "playground.js")], cwd=d, capture_output=True, text=True, encoding="utf-8",
                               timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout.strip().splitlines()[-1])

    def test_request_and_session_numbers_render_with_copy_buttons(self):
        r = self.run_js()
        self.assertEqual(r["posted"], ["/api/playground/ask"])
        self.assertEqual(r["bubbleQid"], ["PL0ACD-001"])
        self.assertEqual(len(r["idrow"]), 1)
        self.assertIn("PL0ACD-001", r["idrow"][0])
        self.assertIn("요청 번호", r["idrow"][0])
        self.assertTrue(r["sessHiddenAtStart"])                                        # 대화가 없으면 대화 번호 줄은 숨는다
        self.assertEqual(len(r["sess"]), 1)
        self.assertFalse(r["sess"][0][0])
        self.assertIn("PL0ACD", r["sess"][0][1])
        self.assertIn("대화 번호", r["sess"][0][1])
        self.assertEqual(r["copyButtons"], 2)                                          # 대화 번호 하나, 요청 번호 하나
        self.assertEqual(r["link"], [["/api/query/PL0ACD-001", "_blank", "noopener"]])

    def test_copy_writes_the_number_and_falls_back_to_selection(self):
        r = self.run_js()
        self.assertEqual(sorted(r["clip"]), ["PL0ACD", "PL0ACD-001"])
        self.assertEqual(r["afterCopy"], ["복사됨", "복사됨"])
        self.assertEqual(r["fallbackCopied"], ["복사됨", 0, 1])                         # 클립보드 없음: 글자를 선택하고 복사 명령으로
        self.assertIn("선택됨", r["fallbackSelected"])                                  # 복사 명령도 안 되면 선택된 채로 안내

    def test_an_error_bubble_keeps_the_number_and_shows_code_and_violating_tool(self):
        r = self.run_js()
        (bubble,) = r["errBubble"]
        self.assertIn("허용하지 않은 도구 사용이 감지되어 결과를 버렸습니다", bubble)
        self.assertEqual(r["code"], [" (isolation_violation)"])
        self.assertEqual(r["detail"], ["위반 도구: run_command"])
        self.assertEqual(len(r["idrowAfter"]), 1)
        self.assertIn("PL0ACD-001", r["idrowAfter"][0])

    def test_a_done_answer_with_an_error_code_shows_code_and_detail_in_the_foot(self):
        r = self.run_js()["second"]
        self.assertEqual(r["qids"], ["PL0ACD-001", "PL0ACD-002"])
        self.assertEqual(r["errs"], 1)                                                 # 오류 문구는 첫 질문(오류로 끝남) 한 곳뿐
        self.assertEqual(len(r["foot"]), 1)
        self.assertTrue(r["foot"][0].startswith("deep_fail · 위반 도구: run_command"), r["foot"])
        self.assertEqual([("PL0ACD-001" in x, "PL0ACD-002" in x) for x in r["idrows"]], [(True, False), (False, True)])


class DevMockTest(unittest.TestCase):
    """dev_mock 의 `err=…&viol=…` 시나리오가 실제 서비스와 같은 모양(timing.err_detail)으로 위반 사례를 흉내 낸다."""

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(ds.STATIC_DIR))
        import dev_mock
        cls.m = dev_mock

    @classmethod
    def tearDownClass(cls):
        sys.path.remove(str(ds.STATIC_DIR))
        cls.m.pg_reset({})

    def run_mock(self, scenario):
        m = self.m
        m.prov_reset("ready")
        m.pg_reset({"slow": ["0.2"], **scenario})
        code, out, _ = m.pg_ask({"intent": "ask", "text": "경매장은?"})
        self.assertEqual(code, 202, out)
        for _ in range(100):
            if m.MOCK.records[out["qid"]]["status"] in ("done", "error"):
                break
            time.sleep(0.1)
        return m.MOCK.records[out["qid"]]

    def test_violation_scenario_sets_the_detail(self):
        rec = self.run_mock({"err": ["isolation_violation"], "viol": ["run_command"]})
        self.assertEqual((rec["status"], rec["err"]), ("error", "isolation_violation"))
        self.assertEqual(rec["timing"][ERR_DETAIL], "tool:run_command")
        self.assertRegex(rec["timing"][ERR_DETAIL], pg.DETAIL_RE)

    def test_unsafe_names_are_cleaned_and_no_detail_without_viol_or_on_success(self):
        rec = self.run_mock({"err": ["isolation_violation"], "viol": ["a b/c"]})
        self.assertEqual(rec["timing"][ERR_DETAIL], "tool:a?b?c")
        rec = self.run_mock({"err": ["timeout"]})
        self.assertNotIn(ERR_DETAIL, rec["timing"])
        rec = self.run_mock({"viol": ["run_command"]})
        self.assertEqual(rec["status"], "done")
        self.assertNotIn(ERR_DETAIL, rec["timing"])


class PureHelperTest(unittest.TestCase):
    """playground.js 순수 구간의 오류 상세 문구."""

    def run_pure(self, body):
        node = shutil.which("node")
        if not node:
            self.skipTest("node 없음")
        src = (ds.STATIC_DIR / "playground.js").read_text(encoding="utf-8")
        blocks = {m.group(1): m.group(2) for m in re.finditer(r"// @pure-start (\w+)[^\n]*\n(.*?)// @pure-end \1", src, re.S)}
        script = "\n".join(blocks.values()) + "\nprocess.stdout.write(JSON.stringify((() => {\n" + body + "\n})()));\n"
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "case.js"
            f.write_text(script, encoding="utf-8")
            r = subprocess.run([node, str(f)], cwd=d, capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_error_detail_text(self):
        r = self.run_pure("""
          return { tool: errDetailText('tool:run_command'), item: errDetailText('item:command_execution'), other: errDetailText('code:abc'),
            bad: ['', null, undefined, 'x', 'tool:a b', 'tool:<b>', 'tool:' + 'a'.repeat(65), 'TOOL:x', 'tool:한글', 5].map(errDetailText),
            long: errDetailText('tool:' + 'a'.repeat(64)).length,
            rec: [turnErrDetail({ detail: { timing: { err_detail: 'tool:search_web' } } }), turnErrDetail({ sum: { timing: { err_detail: 'tool:x' } } }),
                  turnErrDetail({ sum: {} }), turnErrDetail({ detail: { timing: null } }), turnErrDetail({ detail: { timing: { err_detail: 'tool:a b' } } })] };""")
        self.assertEqual(r["tool"], "위반 도구: run_command")
        self.assertEqual(r["item"], "위반 항목: command_execution")
        self.assertEqual(r["other"], "오류 상세: code:abc")
        self.assertEqual(r["bad"], [""] * 10)
        self.assertEqual(r["long"], len("위반 도구: ") + 64)
        self.assertEqual(r["rec"], ["위반 도구: search_web", "위반 도구: x", "", "", ""])


if __name__ == "__main__":
    unittest.main()
