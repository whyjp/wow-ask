"""ClaudeCliExecutor.run(req, emit, cancel) 를 하네스 없이 직접 돌린다: 정규 이벤트 흐름, 취소, 오류 종류, 계측값(docs/36a 3절)."""
import io
import json
import sys
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wask.executors.base import CANCEL_ANSWERED, CANCEL_STALLED, CancelToken, RunRequest  # noqa: E402
from wask.executors.claude_cli import ClaudeCliExecutor, build_argv, join_reapers  # noqa: E402
import test_rawloop_golden as RG  # noqa: E402

REQ = RunRequest(system="SYS", prompt="질문", tools=("WebSearch",), schema={"type": "object"}, model="haiku", tier="deep")


def run(script, *, popen=None, cancel=None, on_emit=None, **kw):
    clock, cmds, holder, evs = RG.Clock(), [], [], []
    popen = popen or RG.make_popen(script, clock, cmds, holder, **kw)
    cancel = cancel or CancelToken()
    hold = []

    def emit(e):
        evs.append(e)
        if on_emit:
            on_emit(e, cancel)
    ex = ClaudeCliExecutor(popen=popen, clock=clock, proc_holder=hold)
    res = ex.run(REQ, emit, cancel)
    join_reapers(10)
    return res, evs, cmds, holder, hold


class ExecutorRunTest(unittest.TestCase):
    def test_normal_run_event_flow_and_extras(self):
        res, evs, cmds, holder, hold = run(RG.normal_stream())
        types = [e["type"] for e in evs]
        self.assertEqual(res.end, "completed")
        self.assertIsNone(res.error)
        self.assertEqual(evs[0], {"type": "mark", "name": "spawn"})
        self.assertEqual(evs[1], {"type": "mark", "name": "first_output"})
        self.assertEqual(types.count("final"), 1)
        self.assertEqual(types[-1], "final")                       # 결과가 마지막 이벤트다
        self.assertIn("session", types)
        self.assertIn("partial", types)
        self.assertEqual([e["name"] for e in evs if e["type"] == "mark"], ["spawn", "first_output", "compose_start"])
        self.assertEqual(set(res.extras), {"timing", "estimate", "exit_code"})
        self.assertEqual(res.extras["timing"]["usage"]["cache_read_input_tokens"], 300)
        self.assertEqual(res.extras["timing"]["msgs"], 2)
        self.assertEqual(hold, holder)                              # 호출자에게 프로세스를 넘긴다
        self.assertEqual(cmds[0], build_argv(REQ, stream=True))

    def test_cancel_in_emit_kills_process_and_stops_reading(self):
        def stop_at_first_tool(e, cancel):
            if e["type"] == "tool_start":
                cancel.cancel(CANCEL_ANSWERED)
        res, evs, _, holder, _ = run(RG.normal_stream(), on_emit=stop_at_first_tool)
        self.assertEqual(res.end, "cancelled")
        self.assertEqual(holder[0].kills, 1)
        self.assertNotIn("final", [e["type"] for e in evs])
        self.assertEqual([e["type"] for e in evs].count("tool_start"), 2)    # 그 줄의 나머지 이벤트까지는 내보낸다
        self.assertNotIn("exit", res.extras["timing"])                        # 결과 뒤 정리는 하지 않았다

    def test_stall_cancel_before_init_marks_boot_stalled(self):
        script = [("stall", 30.0)]
        cancel = CancelToken()
        threading.Timer(0.1, cancel.cancel, args=(CANCEL_STALLED,)).start()
        res, evs, _, holder, _ = run(script, cancel=cancel)
        self.assertEqual(res.end, "cancelled")
        self.assertTrue(res.extras["timing"]["boot_stalled"])
        self.assertEqual(holder[0].kills, 1)

    def test_missing_binary_is_not_found_error(self):
        def popen(*a, **k):
            raise FileNotFoundError("claude")
        res, evs, *_ = run(None, popen=popen)
        self.assertEqual((res.end, res.error.kind, res.error.message), ("error", "not_found", "claude CLI not found"))
        self.assertEqual(evs, [])

    def test_no_result_reports_exit_code_and_stderr_head(self):
        res, evs, *_ = run([(0, RG.init())], stderr="boom\n", returncode=3)
        self.assertEqual((res.end, res.error.kind), ("error", "no_result"))
        self.assertEqual(res.error.message, "no result (exit 3) boom")

    def test_unparsable_line_is_a_heartbeat(self):
        res, evs, *_ = run([(0, "not json"), (0, RG.init()), (1, RG.final_ok())])
        self.assertEqual(evs[2], {"type": "heartbeat"})
        self.assertEqual(res.end, "completed")

    def test_stream_flags(self):
        argv = build_argv(REQ, stream=True)
        i = argv.index("--output-format")
        self.assertEqual(argv[i:i + 4], ["--output-format", "stream-json", "--verbose", "--include-partial-messages"])
        self.assertEqual(argv[argv.index("--system-prompt") + 1], "SYS")
        self.assertEqual(argv[argv.index("--allowedTools") + 1], "WebSearch")


if __name__ == "__main__":
    unittest.main()
