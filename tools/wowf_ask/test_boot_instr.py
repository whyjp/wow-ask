"""결과 즉시 반환과 기동 계측(docs/32 2.5, 3.3, 7.1; 계약 30). 실제 claude 호출 없음: stream-json 을 내보내는 스텁 스크립트를
진짜 프로세스로 띄우고(popen 주입), result 뒤 N초 지연 종료, 자식 프로세스 생성, 파이프 폭주 같은 상황을 만든다."""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wask.claude_runner as cr
import wask.qhistory as qhistory
import wask.service as service
from wask.connect import jobobj

Q = cr.validate_query({"intent": "ask", "race": "Human", "faction": "Alliance", "class": "MAGE", "level": 25,
                       "text": "아우버다인에 가면 뭐해?"})

STUB = r'''
import json, subprocess, sys, time
a = json.loads(sys.argv[1])
def out(o):
    sys.stdout.write(json.dumps(o) + "\n"); sys.stdout.flush()
if a.get("child"):
    child_io = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL} if a.get("child_no_pipe") else {}
    c = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"], **child_io)
    open(a["pidfile"], "w").write(str(c.pid))
if not a.get("silent"):
    out({"type": "system", "subtype": "init", "model": "claude-haiku-5-5", "tools": ["a", "b"],
         "mcp_servers": [{"name": "wowlocal", "status": "connected"}, {"name": "wowwiki", "status": "failed"}]})
    for i in range(2):
        out({"type": "stream_event", "event": {"type": "message_start", "message": {"model": "claude-haiku-5-5",
             "usage": {"input_tokens": 3, "output_tokens": 1, "cache_creation_input_tokens": 10,
                       "cache_read_input_tokens": 100}}}})
        time.sleep(0.02)
if a.get("hang_after_init"):
    time.sleep(60)
if not a.get("no_result") and not a.get("silent"):
    out({"type": "result", "is_error": False, "subtype": "success", "total_cost_usd": 0.01, "duration_ms": 5,
         "num_turns": 2,
         "usage": {"input_tokens": 6, "output_tokens": 9, "cache_creation_input_tokens": 20,
                   "cache_read_input_tokens": 200,
                   "cache_creation": {"ephemeral_1h_input_tokens": 20, "ephemeral_5m_input_tokens": 0}},
         "structured_output": {"lines": ["답"], "conf": "high", "report": {"headline": "d", "sections": []},
                               "sources": []}})
for ev in a.get("post", []):
    out(ev)
if a.get("flood"):
    sys.stderr.write("x" * a["flood"]); sys.stderr.flush()
    sys.stdout.write(("y" * 100 + "\n") * (a["flood"] // 100)); sys.stdout.flush()
time.sleep(a.get("delay", 0))
sys.exit(a.get("exit", 0))
'''


def pid_alive(pid: int) -> bool:
    """os.kill(pid, 0) 은 Windows 에서 프로세스를 끝내 버리므로 쓰지 않는다."""
    if sys.platform == "win32":
        import ctypes
        k = ctypes.windll.kernel32
        k.OpenProcess.restype = ctypes.c_void_p
        h = k.OpenProcess(0x00100000, False, pid)        # SYNCHRONIZE
        if not h:
            return False
        try:
            return k.WaitForSingleObject(ctypes.c_void_p(h), 0) == 0x102     # WAIT_TIMEOUT
        finally:
            k.CloseHandle(ctypes.c_void_p(h))
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


class StubCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.stub = Path(self.tmp.name) / "stub_cli.py"
        self.stub.write_text(STUB, encoding="utf-8")
        self.pidfile = Path(self.tmp.name) / "child.pid"
        self.procs: list = []

    def tearDown(self):
        cr.join_reapers(15)
        for p in self.procs:
            if p.poll() is None:
                cr.kill_tree(p)
        if self.pidfile.exists():
            try:
                pid = int(self.pidfile.read_text())
                if pid_alive(pid):
                    subprocess.run(["taskkill", "/PID", str(pid), "/F"] if sys.platform == "win32"
                                   else ["kill", "-9", str(pid)], capture_output=True)
            except ValueError:
                pass
        self.tmp.cleanup()

    def popen(self, **args):
        args.setdefault("pidfile", str(self.pidfile))
        outer = self

        def make(cmd, **kw):
            # 실제 경로는 생성 래퍼가 주는 JobPopen 이다. Windows 는 taskkill /T 로 트리를 끝내서 일반 Popen 으로도 같고,
            # 그 밖의 OS 는 JobPopen 이 새 세션으로 띄워 kill_tree 가 그룹 전체를 끝낼 수 있다.
            cls = subprocess.Popen if sys.platform == "win32" else jobobj.JobPopen
            p = cls([sys.executable, str(outer.stub), json.dumps(args)], **kw)
            outer.procs.append(p)
            return p
        return make

    def run_stub(self, stub_args=None, **kw):
        t0 = time.monotonic()
        r = cr.ask_stream(Q, lambda e: None, popen=self.popen(**(stub_args or {})), prefetch=False,
                          watch_poll=0.05, **kw)
        return r, time.monotonic() - t0


class EarlyReturnTest(StubCase):
    def test_returns_before_process_exit(self):
        """(1) result 를 받으면 지연 종료를 기다리지 않고 반환한다."""
        r, el = self.run_stub({"delay": 4}, early_return=True)
        self.assertTrue(r["ok"])
        self.assertEqual(r["lines"], ["답"])
        self.assertLess(el, 3.0)
        ex = r["timing"]["exit"]
        self.assertEqual(ex["mode"], "early")
        self.assertIs(ex["done"], False)                 # 반환 시점에 정리는 진행 중
        self.assertTrue(cr.join_reapers(15))
        self.assertIs(ex["done"], True)                  # 같은 dict 를 정리 스레드가 채웠다
        self.assertGreaterEqual(ex["wait_ms"], 3000)
        self.assertEqual(ex["code"], 0)
        self.assertIs(ex["killed"], False)
        self.assertIsNotNone(ex["eof_ms"])
        self.assertLessEqual(ex["eof_ms"], ex["wait_ms"] + 50)
        self.assertEqual(self.procs[0].poll(), 0)

    def test_hung_process_tree_is_killed_after_grace(self):
        """(2) 프로세스가 grace 안에 안 끝나면 자식(MCP 에 해당)까지 종료한다. 반환 뒤 남는 프로세스가 없다."""
        r, el = self.run_stub({"delay": 120, "child": True}, early_return=True, reap_grace=1.0)
        self.assertTrue(r["ok"])
        self.assertLess(el, 3.0)
        deadline = time.monotonic() + 5
        while not self.pidfile.exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        child = int(self.pidfile.read_text())
        self.assertTrue(pid_alive(child))                # 정리 전에는 자식이 살아 있다
        self.assertTrue(cr.join_reapers(20))
        ex = r["timing"]["exit"]
        self.assertTrue(ex["done"] and ex["killed"])
        self.assertIsNotNone(self.procs[0].poll())
        deadline = time.monotonic() + 5
        while pid_alive(child) and time.monotonic() < deadline:
            time.sleep(0.1)
        self.assertFalse(pid_alive(child))

    @unittest.skipIf(sys.platform == "win32", "POSIX 프로세스 그룹 종료 시험")
    def test_watchdog_timeout_kills_child_processes(self):
        r, _ = self.run_stub({"delay": 120, "silent": True, "child": True, "child_no_pipe": True}, timeout=1.0)
        self.assertEqual(r["error"], "timeout")
        child = int(self.pidfile.read_text())
        deadline = time.monotonic() + 5
        while pid_alive(child) and time.monotonic() < deadline:
            time.sleep(0.1)
        self.assertFalse(pid_alive(child))

    def test_normal_exit_does_not_kill(self):
        r, _ = self.run_stub({"delay": 0.3}, early_return=True, reap_grace=5.0)
        self.assertTrue(cr.join_reapers(15))
        ex = r["timing"]["exit"]
        self.assertTrue(ex["done"])
        self.assertIs(ex["killed"], False)
        self.assertEqual(ex["code"], 0)

    def test_result_is_final_trailing_lines_ignored_but_counted(self):
        """result 뒤 줄은 처리하지 않고 개수와 종류만 센다. 결과와 usage 는 result 이벤트 기준이다."""
        post = [{"type": "system", "subtype": "late"}, {"type": "assistant", "message": {"content": []}}, "garbage"]
        r, _ = self.run_stub({"post": [p for p in post if isinstance(p, dict)], "delay": 0.2}, early_return=True)
        self.assertTrue(cr.join_reapers(15))
        ex = r["timing"]["exit"]
        self.assertEqual(ex["post_events"], 2)
        self.assertEqual(ex["post_types"], ["system", "assistant"])
        self.assertTrue(r["ok"])
        self.assertEqual(r["timing"]["usage"]["cache_read_input_tokens"], 200)

    def test_pipes_are_drained_after_return(self):
        """반환 뒤 stdout/stderr 를 안 읽으면 자식이 파이프가 차서 멈춘다. 정리 스레드가 읽어 버려 정상 종료한다."""
        r, _ = self.run_stub({"flood": 400_000, "delay": 0.1}, early_return=True, reap_grace=20.0)
        self.assertTrue(cr.join_reapers(30))
        ex = r["timing"]["exit"]
        self.assertTrue(ex["done"])
        self.assertIs(ex["killed"], False)
        self.assertEqual(ex["code"], 0)
        self.assertGreaterEqual(ex["post_stderr_bytes"], 400_000)
        self.assertGreater(ex["post_events"], 1000)

    def test_cleanup_error_is_isolated(self):
        """정리 스레드 안의 예외는 질의 결과에 영향을 주지 않는다."""
        class Broken:
            stdout = None            # iter(None) -> TypeError
            stderr = None
            pid = None

            def wait(self, timeout=None):
                raise RuntimeError("boom")

            def kill(self):
                raise RuntimeError("boom")
        info = cr.new_exit_info("early")
        cr._reap(Broken(), info, time.monotonic(), 0.2)
        self.assertTrue(info["done"])
        self.assertEqual(info["error"], "RuntimeError")


class LegacyPathTest(StubCase):
    def test_flag_off_waits_for_exit(self):
        """(4) 끄면 옛 동작: 프로세스 종료까지 기다리고, 종료 기록은 반환 시점에 완료돼 있다."""
        r, el = self.run_stub({"delay": 1.5}, early_return=False)
        self.assertTrue(r["ok"])
        self.assertGreaterEqual(el, 1.4)
        ex = r["timing"]["exit"]
        self.assertEqual(ex["mode"], "wait")
        self.assertTrue(ex["done"])
        self.assertGreaterEqual(ex["wait_ms"], 1000)
        self.assertEqual(ex["code"], 0)
        self.assertIsNotNone(self.procs[0].poll())

    def test_env_switch(self):
        with mock.patch.dict(os.environ, {"WOWF_RESULT_RETURN": "0"}):
            self.assertFalse(cr.early_return_enabled())
            r, el = self.run_stub({"delay": 1.2})
            self.assertGreaterEqual(el, 1.1)
            self.assertEqual(r["timing"]["exit"]["mode"], "wait")
        with mock.patch.dict(os.environ, {"WOWF_RESULT_RETURN": "1"}):
            self.assertTrue(cr.early_return_enabled())
        env = {k: v for k, v in os.environ.items() if k != "WOWF_RESULT_RETURN"}
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertTrue(cr.early_return_enabled())      # 기본 켜짐

    def test_no_result_exit_unchanged(self):
        """(3) result 없이 끝나면 프로세스 종료를 기다리고 종료 코드로 판정한다(early_return 이 켜져 있어도)."""
        r, _ = self.run_stub({"no_result": True, "exit": 3}, early_return=True)
        self.assertFalse(r["ok"])
        self.assertIn("no result (exit 3)", r["error"])
        self.assertNotIn("exit", r["timing"])
        self.assertIsNone(r["timing"]["result_ms"])
        self.assertIsInstance(r["timing"]["init_ms"], int)
        self.assertEqual(self.procs[0].returncode, 3)

    def test_error_result_follows_result_not_exit_code(self):
        """result 가 오류면 종료 코드와 무관하게 오류로 판정한다."""
        r = cr.parse_output(json.dumps({"type": "result", "is_error": True, "subtype": "error_during_execution"}))
        self.assertFalse(r["ok"])


class InstrumentationTest(StubCase):
    def test_keys_and_types(self):
        """(5) 계측 키가 있고 타입이 맞다. 질의 기록(json)에 그대로 들어간다."""
        r, _ = self.run_stub({"delay": 0.2}, early_return=True)
        cr.join_reapers(15)
        t = r["timing"]
        for k in ("lines_ms", "done_ms", "schema_rejects", "lines_truncated"):    # 기존 키는 그대로
            self.assertIn(k, t)
        for k in ("init_ms", "result_ms", "first_out_ms"):
            self.assertIsInstance(t[k], int, k)
        self.assertLessEqual(t["first_out_ms"], t["init_ms"] + 5)
        self.assertLessEqual(t["init_ms"], t["result_ms"])
        self.assertEqual(len(t["msg_start_ms"]), 2)
        self.assertTrue(all(isinstance(x, int) for x in t["msg_start_ms"]))
        self.assertEqual(t["msgs"], 2)
        self.assertEqual(t["mcp"], [{"name": "wowlocal", "status": "connected"}, {"name": "wowwiki", "status": "failed"}])
        self.assertEqual(t["mcp_failed"], 1)
        self.assertIs(t["boot_stalled"], False)
        u = t["usage"]
        self.assertEqual((u["input_tokens"], u["output_tokens"], u["cache_creation_input_tokens"],
                          u["cache_read_input_tokens"], u["cache_1h_tokens"], u["cache_5m_tokens"]),
                         (6, 9, 20, 200, 20, 0))
        self.assertTrue(all(isinstance(v, int) for v in u.values()))
        if "host_cpu_pct" in t:
            self.assertTrue(0 <= t["host_cpu_pct"] <= 100)
        self.assertEqual(set(t["exit"]), set(cr.new_exit_info("early")))
        json.dumps(r["timing"])                           # 직렬화 가능

    def test_msg_start_list_is_capped(self):
        ins = cr.RunInstr()
        for i in range(100):
            ins.feed({"type": "stream_event", "event": {"type": "message_start"}}, i)
        self.assertEqual(len(ins.msg_start_ms), cr._MAX_MSG_MARKS)
        self.assertEqual(ins.msgs, 100)

    def test_usage_falls_back_to_tally_without_result(self):
        tally = cr.UsageTally()
        tally.feed({"type": "stream_event", "event": {"type": "message_start", "message": {
            "model": "claude-haiku-5-5", "usage": {"input_tokens": 5, "cache_read_input_tokens": 50}}}})
        t = cr.RunInstr().timing(tally=tally)
        self.assertEqual(t["usage"]["cache_read_input_tokens"], 50)
        self.assertNotIn("exit", t)

    def test_boot_stall_flag(self):
        """첫 출력(init) 전에 워치독이 끊으면 boot_stalled=True. init 뒤에 끊으면 False."""
        r, _ = self.run_stub({"silent": True, "delay": 30}, timeout=0.6)
        self.assertEqual(r["error"], "timeout")
        t = r["timing"]
        self.assertIs(t["boot_stalled"], True)
        self.assertIsNone(t["init_ms"])
        self.assertIn("boot_exit_code", t)
        self.assertIsInstance(t["boot_stderr_len"], int)
        r2, _ = self.run_stub({"hang_after_init": True}, stall_limits={"model": 0.6})
        self.assertFalse(r2["ok"])
        self.assertIs(r2["timing"]["boot_stalled"], False)
        self.assertIsInstance(r2["timing"]["init_ms"], int)

    def test_fake_popen_without_new_features(self):
        """pid, poll, timeout 인자가 없는 가짜 프로세스(기존 시험이 쓰는 모양)에서도 동작한다."""
        import io
        lines = [json.dumps({"type": "result", "is_error": False,
                             "structured_output": {"lines": ["답"], "conf": "high"}}), json.dumps({"type": "late"})]

        class P:
            returncode = 0

            def __init__(self, *a, **k):
                self.stdout = io.StringIO("\n".join(lines) + "\n")
                self.stderr = io.StringIO("")

            def wait(self):
                return 0

            def kill(self):
                pass
        r = cr.ask_stream(Q, lambda e: None, popen=P, prefetch=False)
        self.assertTrue(r["ok"])
        cr.join_reapers(5)
        ex = r["timing"]["exit"]
        self.assertTrue(ex["done"])
        self.assertEqual((ex["post_events"], ex["code"]), (1, 0))


class KillTreeGuardTest(unittest.TestCase):
    class P:
        pid = 4242

        def __init__(self, polled):
            self.polled, self.killed = polled, 0

        def poll(self):
            return self.polled

        def kill(self):
            self.killed += 1

    def test_finished_process_is_left_alone(self):
        p = self.P(0)
        with mock.patch.object(cr.subprocess, "run") as run:
            cr.kill_tree(p)
        run.assert_not_called()
        self.assertEqual(p.killed, 0)

    def test_running_process_is_killed(self):
        p = self.P(None)
        with mock.patch.object(cr.subprocess, "run") as run:
            cr.kill_tree(p)
        self.assertEqual(p.killed, 1)
        if sys.platform == "win32":
            self.assertEqual(run.call_args[0][0][:3], ["taskkill", "/PID", "4242"])
        else:
            run.assert_not_called()

    def test_poll_error_still_kills_and_fake_without_poll_works(self):
        class Bad(self.P):
            def poll(self):
                raise OSError("x")
        b = Bad(None)
        with mock.patch.object(cr.subprocess, "run"):
            cr.kill_tree(b)
        self.assertEqual(b.killed, 1)

        class NoPoll:
            killed = 0

            def kill(self):
                NoPoll.killed += 1
        cr.kill_tree(NoPoll())
        self.assertEqual(NoPoll.killed, 1)

    def test_real_finished_process_not_killed(self):
        p = subprocess.Popen([sys.executable, "-c", "pass"])
        p.wait()
        with mock.patch.object(cr.subprocess, "run") as run:
            cr.kill_tree(p)
        run.assert_not_called()


class ServiceExitPersistTest(unittest.TestCase):
    def test_complete_record_then_second_line_after_exit(self):
        """_complete_record 가 exit.done=false 인 채로 한 줄을 저장하고, 종료가 끝나면 같은 qid 로 한 줄을 더 저장한다."""
        import test_service as ts
        e = ts.Env()
        try:
            rec_file = qhistory.RecordFile(e.tmp / "queries.jsonl")
            e.svc.store.file = rec_file
            fake = service.make_fake_ask(delay=0.0, fail=None, conf="mid", cost=0.0)
            ex = cr.new_exit_info("early")

            def ask(q, on_event=None, tier="deep", proc_holder=None, timeout=None, **_kw):
                res = dict(fake(q))
                res["timing"] = {"done_ms": 5, "init_ms": 1100, "exit": ex}
                return res
            e.svc.ask_fn = ask
            e.frame("HELLO", build="71139", slots="64", ver="1")
            e.pump()
            e.frame("Q", **ts.BASE_Q, qid=f"{ts.QC}-001", slot="1")
            e.pump()
            e.settle()

            def lines():
                p = e.tmp / "queries.jsonl"
                return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []
            first = lines()
            self.assertEqual(len(first), 1)
            self.assertIs(first[0]["timing"]["exit"]["done"], False)
            self.assertEqual(first[0]["timing"]["init_ms"], 1100)
            ex.update(wait_ms=700, code=0, done=True)      # 러너의 정리 스레드가 끝낸 것처럼
            deadline = time.monotonic() + 5
            while len(lines()) < 2 and time.monotonic() < deadline:
                time.sleep(0.05)
            got = lines()
            self.assertEqual(len(got), 2)
            self.assertEqual(got[0]["qid"], got[1]["qid"])
            self.assertIs(got[1]["timing"]["exit"]["done"], True)
            self.assertEqual(got[1]["timing"]["exit"]["wait_ms"], 700)
            loaded = rec_file.load()
            self.assertEqual(len(loaded), 1)                  # 읽을 때는 마지막 줄 하나
            self.assertIs(loaded[0]["timing"]["exit"]["done"], True)
        finally:
            e.close()

    def test_no_second_line_when_exit_already_done(self):
        import test_service as ts
        e = ts.Env()
        try:
            e.svc.store.file = qhistory.RecordFile(e.tmp / "queries.jsonl")
            fake = service.make_fake_ask(delay=0.0, fail=None, conf="mid", cost=0.0)
            ex = cr.new_exit_info("wait")
            ex["done"] = True

            def ask(q, on_event=None, tier="deep", proc_holder=None, timeout=None, **_kw):
                return {**fake(q), "timing": {"done_ms": 5, "exit": ex}}
            e.svc.ask_fn = ask
            e.frame("HELLO", build="71139", slots="64", ver="1")
            e.pump()
            e.frame("Q", **ts.BASE_Q, qid=f"{ts.QC}-001", slot="1")
            e.pump()
            e.settle()
            time.sleep(0.5)
            self.assertEqual(len((e.tmp / "queries.jsonl").read_text(encoding="utf-8").splitlines()), 1)
        finally:
            e.close()


class OldConsumerTest(unittest.TestCase):
    def rec_with(self, timing):
        return {"qid": "K7R4XQ-001", "intent": "ask", "status": "done", "t_recv": 1.0, "t_done": 2.0, "ms": 1000,
                "lines": ["답"], "marks": {"spawn": 0.1, "first_output": 1.0}, "timing": timing}

    def test_persist_and_report_ignore_new_keys(self):
        """(6) 새 timing 키가 있어도 영구 기록(qhistory)과 리포트가 깨지지 않고, 구형 레코드(새 키 없음)도 그대로 읽힌다."""
        new = {"lines_ms": 900, "done_ms": 1000, "schema_rejects": 0, "init_ms": 1200, "result_ms": 9000,
               "msg_start_ms": [1300, 4000], "mcp": [{"name": "wowlocal", "status": "connected"}],
               "usage": {"input_tokens": 1}, "exit": {"done": True, "wait_ms": 800}}
        with tempfile.TemporaryDirectory() as d:
            rf = qhistory.RecordFile(Path(d) / "q.jsonl")
            rf.append(self.rec_with(new))
            rf.append({**self.rec_with({"lines_ms": 1, "done_ms": 2}), "qid": "K7R4XQ-002"})     # 구형
            got = {r["qid"]: r for r in rf.load()}
        self.assertEqual(got["K7R4XQ-001"]["timing"]["init_ms"], 1200)
        self.assertEqual(got["K7R4XQ-002"]["timing"], {"lines_ms": 1, "done_ms": 2})
        import wask.report as report
        rep = report.build_report(got["K7R4XQ-001"])
        self.assertEqual(rep["timing"]["init_ms"], 1200)
        self.assertEqual(rep["timing"]["exit"]["wait_ms"], 800)
        self.assertEqual(rep["marks"], {"spawn": 0.1, "first_output": 1.0})        # 기존 marks 는 그대로
        md = report.render_md(rep)
        self.assertIn("timing:", md)
        self.assertIn("init_ms=1200", md)
        old = report.build_report(got["K7R4XQ-002"])                                  # 새 키 없는 옛 기록
        self.assertEqual(old["timing"], {"lines_ms": 1, "done_ms": 2})
        report.render_md(old)

    def test_late_exit_appends_same_qid_line_last_wins(self):
        with tempfile.TemporaryDirectory() as d:
            rf = qhistory.RecordFile(Path(d) / "q.jsonl")
            ex = cr.new_exit_info("early")
            rec = self.rec_with({"done_ms": 1, "exit": ex})
            rf.append(rec)
            ex.update(wait_ms=800, done=True)
            rf.append(rec)
            loaded = rf.load()
        self.assertEqual(len(loaded), 1)
        self.assertTrue(loaded[0]["timing"]["exit"]["done"])

    def test_persist_wait_covers_reaper_worst_case(self):
        """서비스가 기다리는 시간은 정리 스레드의 최악 시간(grace + 강제 종료 뒤 대기 5초 + join 2초 x 2)보다 길어야 한다."""
        worst = cr.REAP_GRACE_S + 5.0 + 2.0 * 2
        self.assertGreater(service.AskService.EXIT_PERSIST_WAIT_S, worst)

    def test_service_persists_again_after_exit_done(self):
        calls = []

        class S:
            EXIT_PERSIST_WAIT_S = 5.0
            store = type("St", (), {"persist": lambda self, rec: calls.append(rec["qid"])})()
        ex = cr.new_exit_info("early")
        dash = {"qid": "K7R4XQ-001", "timing": {"exit": ex}}
        service.AskService._persist_after_exit(S(), dash)
        time.sleep(0.3)
        self.assertEqual(calls, [])
        ex["done"] = True
        deadline = time.monotonic() + 3
        while not calls and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertEqual(calls, ["K7R4XQ-001"])
        for d in ({"qid": "x"}, {"qid": "x", "timing": {"done_ms": 1}}, {"qid": "x", "timing": {"exit": {"done": True}}}):
            service.AskService._persist_after_exit(S(), d)
        time.sleep(0.3)
        self.assertEqual(calls, ["K7R4XQ-001"])


if __name__ == "__main__":
    unittest.main()
