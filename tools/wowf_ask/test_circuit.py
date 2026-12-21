"""계약 21.5: wowdb 서킷 브레이커 (claude 실행 없음, 시계 주입)."""
import io
import json
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wask.circuit as circuit  # noqa: E402
import wask.claude_runner as cr  # noqa: E402
import wask.service as sv  # noqa: E402
from test_service import BASE_Q, SID, QC, Env  # noqa: E402

FAIL = {"ok": False, "ms": 20000}
SLOW = {"ok": True, "ms": 16000}
OK = {"ok": True, "ms": 800}
GOOD = {"intent": "ask", "race": "Human", "faction": "Alliance", "class": "MAGE", "level": 25, "locale": "koKR",
        "text": "질문"}


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class BreakerTest(unittest.TestCase):
    def setUp(self):
        self.c = Clock()
        self.b = circuit.CircuitBreaker(clock=self.c)

    def test_closed_until_two_consecutive_failures(self):
        self.assertEqual(self.b.acquire(), (True, False))
        self.assertIsNone(self.b.report([FAIL]))
        self.assertIsNone(self.b.report([OK]))           # 성공이 끼면 연속이 끊긴다
        self.assertIsNone(self.b.report([FAIL]))
        self.assertEqual(self.b.report([SLOW]), "open")  # 15초 넘는 지연도 실패
        self.assertEqual(self.b.acquire(), (False, False))
        snap = self.b.snapshot()
        self.assertEqual((snap["state"], snap["recent_failures"], snap["retry_in_s"]), ("open", 3, 30.0))

    def test_two_failures_in_one_query_open(self):
        self.assertEqual(self.b.report([FAIL, {"ok": False, "ms": 3000, "pending": True}]), "open")

    def test_half_open_probe_success_closes(self):
        self.b.report([FAIL, FAIL])
        self.c.t += 29
        self.assertEqual(self.b.acquire(), (False, False))
        self.c.t += 2
        self.assertEqual(self.b.acquire(), (True, True))    # 반열림: 한 질의만 시험
        self.assertEqual(self.b.acquire(), (False, False))  # 시험 중 다른 질의는 제외
        self.assertEqual(self.b.snapshot()["state"], "half")
        self.assertEqual(self.b.report([OK], probe=True), "closed")
        self.assertEqual(self.b.acquire(), (True, False))

    def test_half_open_probe_failure_reopens(self):
        self.b.report([FAIL, FAIL])
        self.c.t += 31
        self.assertEqual(self.b.acquire(), (True, True))
        self.assertEqual(self.b.report([FAIL], probe=True), "open")  # 반열림에서는 1회 실패로 다시 열림
        self.assertEqual(self.b.acquire(), (False, False))
        self.c.t += 31
        self.assertEqual(self.b.acquire(), (True, True))

    def test_probe_without_wowdb_calls_stays_half(self):
        self.b.report([FAIL, FAIL])
        self.c.t += 31
        self.b.acquire()
        self.assertIsNone(self.b.report([], probe=True))
        self.assertEqual(self.b.acquire(), (True, True))  # 다음 질의가 다시 시험

    def test_recent_failures_window(self):
        self.b.report([FAIL])
        self.c.t += 601
        self.assertEqual(self.b.snapshot()["recent_failures"], 0)


class RunnerConfigTest(unittest.TestCase):
    @staticmethod
    def allowed(cmd):
        i, out = cmd.index("--allowedTools") + 1, []
        while i < len(cmd) and not cmd[i].startswith("--"):
            out.append(cmd[i])
            i += 1
        return out

    def test_open_excludes_wowdb_tools_and_server(self):
        c = cr.build_cmd("p", wowdb=False, local_mcp={"command": "py", "args": []})
        self.assertFalse(set(cr.MCP_TOOLS) & set(self.allowed(c)))
        self.assertIn("WebSearch", self.allowed(c))
        self.assertNotIn("wowdb", json.loads(c[c.index("--mcp-config") + 1])["mcpServers"])
        p = c[c.index("--system-prompt") + 1]
        self.assertIn("wowdb 는 지금 응답하지 않는다. 이번 답에서는 wowdb 도구가 없으므로 wowlocal, 게임 API, 웹으로 답한다", p)

    def test_closed_unchanged(self):
        c = cr.build_cmd("p")
        self.assertTrue(set(cr.MCP_TOOLS) <= set(self.allowed(c)))
        self.assertIn("wowdb", json.loads(c[c.index("--mcp-config") + 1])["mcpServers"])
        self.assertNotIn("지금 응답하지 않는다", c[c.index("--system-prompt") + 1])

    def test_fast_tier_unaffected(self):
        self.assertEqual(cr.build_cmd("p", tier="fast", wowdb=False), cr.build_cmd("p", tier="fast"))

    def test_ask_stream_records_wowdb_calls(self):
        clk = Clock()
        evs = [
            ({"type": "assistant", "message": {"content": [
                {"type": "tool_use", "id": "a", "name": "mcp__wowdb__search", "input": {}},
                {"type": "tool_use", "id": "b", "name": "WebSearch", "input": {}},
                {"type": "tool_use", "id": "c", "name": "mcp__wowdb__get_entity", "input": {}}]}}, 0),
            ({"type": "user", "message": {"content": [
                {"type": "tool_result", "tool_use_id": "a", "is_error": True, "content": "timed out"}]}}, 20),
            ({"type": "user", "message": {"content": [
                {"type": "tool_result", "tool_use_id": "b", "content": "x"}]}}, 1),
        ]

        class P:
            returncode = 0

            def __init__(self, *a, **k):
                self.stdout = self.lines()  # 실제 stdout처럼 정리 스레드에서 다시 읽어도 앞 줄을 반복하지 않는다.

            def lines(self):
                for ev, adv in evs:
                    clk.t += adv
                    yield json.dumps(ev) + "\n"
                clk.t += 4
                yield json.dumps({"type": "result", "is_error": False,
                                  "structured_output": {"lines": ["답"], "conf": "low"}}) + "\n"

            stderr = io.StringIO("")

            def wait(self):
                return 0

            def kill(self):
                pass
        q = cr.validate_query(GOOD)
        r = cr.ask_stream(q, lambda e: None, popen=P, clock=clk)
        self.assertEqual(r["wowdb"], [{"ok": False, "ms": 20000},                       # 시간 초과 오류
                                      {"ok": False, "ms": 25000, "pending": True}])     # 답 없이 끝난 호출


class ServiceBreakerTest(unittest.TestCase):
    def setUp(self):
        self.e = Env()
        self.addCleanup(self.e.close)
        self.clock = Clock()
        svc = self.e.svc
        svc.wowdb_cb = circuit.CircuitBreaker(clock=self.clock)
        svc.fast_enabled = False
        self.mode = "fail"
        self.seen = []
        fake = sv.make_fake_ask(delay=0)

        def ask_fn(q, on_event=None, wowdb=True):
            self.seen.append(wowdb)
            r = fake(q)
            r["wowdb"] = ([FAIL] if self.mode == "fail" else [OK]) if wowdb else []
            return r
        svc.ask_fn = ask_fn
        svc._pass_wowdb = True
        self.n = 0

    def q(self):
        self.n += 1
        self.e.frame("Q", **{**BASE_Q, "intent": "ask"}, text=f"질문{self.n}", qid=f"{QC}-{self.n:03d}", slot=str(self.n))
        self.e.settle()

    def logs(self):
        return [x for x in self.e.out if "wowdb 응답" in x]

    def test_open_exclude_log_once_then_recover(self):
        self.q()
        self.q()
        self.assertEqual(self.e.svc.state()["wowdb"]["state"], "open")
        self.q()
        self.q()
        self.assertEqual(self.seen, [True, True, False, False])
        excl = [x for x in self.logs() if "이번 질의에서는 제외" in x]
        self.assertEqual(len(excl), 1)  # 상태 변화 때만
        self.clock.t += 31
        self.mode = "ok"
        self.q()                         # 반열림 시험 질의 성공
        self.assertEqual(self.seen[-1], True)
        self.assertEqual(self.e.svc.state()["wowdb"]["state"], "closed")
        self.assertTrue(any("복구" in x for x in self.logs()))
        self.q()
        self.assertEqual(self.seen[-1], True)

    def test_multi_fast_never_gets_wowdb_flag(self):
        svc = self.e.svc
        svc.fast_enabled = True
        svc.fast_timeout, svc.deep_timeout = 2.0, 3.0
        kws = []
        fake = sv.make_fake_ask(delay=0.2, fast_delay=0.05)

        def ask_fn(q, on_event=None, tier="deep", proc_holder=None, timeout=None, wowdb=True, **kw):
            kws.append((tier, wowdb))
            r = fake(q, tier=tier, proc_holder=proc_holder, timeout=timeout)
            if tier == "deep":
                r["wowdb"] = [FAIL]
            return r
        svc.ask_fn = ask_fn
        for _ in range(3):
            self.q()
        self.assertEqual(sorted(w for t, w in kws if t == "fast"), [True, True, True])   # fast 는 기본값 그대로
        self.assertEqual([w for t, w in kws if t == "deep"], [True, True, False])


if __name__ == "__main__":
    unittest.main()
