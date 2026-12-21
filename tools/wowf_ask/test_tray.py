"""트레이(`waskw`·`wask app` 의 기본 동작, docs/36c 11절, P4c 수용 기준 (4)) 시험.

**실제 트레이 아이콘과 pywebview 창은 띄우지 않는다**(사용자 화면에 뜬다): 가짜 `pystray` 모듈과 가짜 트레이·창 프로세스를 쓴다.
프로세스 수준 시험은 `--fake` 서비스(임시 폴더, OS 가 고른 포트)를 실제 분리 프로세스로 띄우고 끝에 `종료` 순서가 그 프로세스를 남기지 않는지 본다.
실제 게임 폴더, 바탕화면, `%LOCALAPPDATA%\\wask` 는 쓰지 않는다. 임시 폴더는 WASK_TEST_TMP 가 있으면 그 아래다.
"""
import ast
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import tomllib
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import wask.cli as cli  # noqa: E402
import wask.proc_identity as proc_identity  # noqa: E402
import wask.service as sv  # noqa: E402
import wask.service_control as service_control  # noqa: E402
import wask.tray as tray  # noqa: E402
import wask.tray_app as tray_app  # noqa: E402
import wask.wask_paths as wp  # noqa: E402
from wask.host import Host, host_for  # noqa: E402

REPO = HERE.parent.parent
WIN = sys.platform == "win32"
WIN_HOST, MAC_HOST = host_for("win32"), host_for("darwin")


def tmpdir() -> str:
    return tempfile.mkdtemp(prefix="wask_tray_", dir=os.environ.get("WASK_TEST_TMP") or None)


TOUCHED: list = []          # 시험이 사용자의 화면(메시지 상자, 트레이 아이콘, 풍선 알림, 탐색기, 브라우저)에 닿으려 한 기록. 시험이 끝날 때 비어 있어야 한다


class _GuardPystray:
    """실제 `pystray` 대신 sys.modules 에 두는 감시 모듈: 아이콘·메뉴를 만들려는 순간을 기록하고 막는다(진짜 트레이 아이콘과 풍선 알림이 뜨지 않게)."""
    __name__ = "pystray"

    class Icon:
        def __init__(self, *a, **k):
            TOUCHED.append(("진짜 트레이 아이콘",))
            raise RuntimeError("시험이 진짜 트레이 아이콘을 만들려 했다")

    class Menu:
        SEPARATOR = object()

        def __init__(self, *a, **k):
            TOUCHED.append(("진짜 트레이 메뉴",))
            raise RuntimeError("시험이 진짜 트레이 메뉴를 만들려 했다")

    class MenuItem:
        def __init__(self, *a, **k):
            TOUCHED.append(("진짜 트레이 메뉴 항목",))
            raise RuntimeError("시험이 진짜 트레이 메뉴 항목을 만들려 했다")


def guard_real_world(case: unittest.TestCase) -> None:
    """이 시험이 진짜 메시지 상자(`app.show_error`→MessageBoxW), 진짜 트레이 아이콘·알림(`pystray`), 탐색기(`os.startfile`), 기본 브라우저에 닿으면
    막고 기록한다. 끝날 때 기록이 비어 있지 않으면 시험이 실패한다. 진짜 pywebview 창은 창 프로세스(`wask app --window-only`)를 띄워야 열리므로
    `spawn` 을 가짜로 두는 것으로 막는다(`TrayProcessTest.deps` 가 단언한다)."""
    import types
    import webbrowser
    import wask.app as app
    import wask.app_window as app_window
    from test_app_shell import _blocked, _guarded_import_webview, _real_message_box_guard    # P4b 의 보호(상자 함수, pywebview, Edge, 브라우저, 서비스 분리 실행)를 그대로 쓴다

    def check():
        got, TOUCHED[:] = list(TOUCHED), []
        case.assertEqual(got, [], "시험이 사용자 화면에 닿으려 했다")
    case.addCleanup(check)                                  # 가장 먼저 등록해 가장 나중에 실행된다
    guard = types.ModuleType("pystray")
    guard.Icon, guard.Menu, guard.MenuItem = _GuardPystray.Icon, _GuardPystray.Menu, _GuardPystray.MenuItem
    for p in (mock.patch.object(app, "show_error", lambda t, x: TOUCHED.append(("메시지 상자", t, x))),
              mock.patch.object(app, "_message_box", _real_message_box_guard), mock.patch.dict(os.environ, {app.NO_DIALOG_ENV: "1"}),
              mock.patch.object(app_window, "import_webview", _guarded_import_webview),
              mock.patch.dict(app.open_browser.__kwdefaults__, {"opener": _blocked("기본 브라우저")}),
              mock.patch.dict(app.open_edge.__kwdefaults__, {"popen": _blocked("msedge 실행")}),
              mock.patch.dict(app.spawn_service.__kwdefaults__, {"popen": _blocked("서비스 분리 실행")}),
              mock.patch.object(os, "startfile", lambda path, *a, **k: TOUCHED.append(("탐색기", str(path))), create=True),
              mock.patch.object(Host, "open_folder", lambda self, path, run=None: TOUCHED.append(("탐색기", str(path)))),      # macOS 의 Finder(`open`)
              mock.patch.object(webbrowser, "open", lambda url, *a, **k: TOUCHED.append(("브라우저", url)) or True),
              mock.patch.dict(sys.modules, {"pystray": guard})):
        p.start()
        case.addCleanup(p.stop)


class TmpCase(unittest.TestCase):
    def setUp(self):
        guard_real_world(self)
        self.td = Path(tmpdir())
        self.addCleanup(self._rm)

    def _rm(self):
        import shutil
        shutil.rmtree(self.td, ignore_errors=True)

    def paths(self, variant="dev", sub="data"):
        return wp.Paths.dev(None, self.td / sub, variant=variant)


# ---------------------------------------------------------------- 제어 파일
class ServiceControlTest(TmpCase):
    def setUp(self):
        super().setUp()
        self.p = self.paths()
        self.path = service_control.control_path(self.p)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def test_control_file_sits_next_to_the_lock_file(self):
        self.assertEqual(self.path, self.p.lock.with_name("control.json"))

    def test_send_and_receive_once(self):
        service_control.send(self.p, "pause", 123.5)
        rx = service_control.Receiver(self.path, 123.5, clock=lambda: 100.0)
        self.assertEqual(rx.poll(), "pause")
        rx._next = 0
        self.assertIsNone(rx.poll())                                   # 같은 명령을 다시 실행하지 않는다

    def test_commands_arrive_in_order_and_each_runs_once(self):
        t = [0.0]
        rx = service_control.Receiver(self.path, 7.0, clock=lambda: t[0])
        seen = []
        for cmd in ("pause", "resume", "pause", "stop"):
            service_control.send(self.p, cmd, 7.0)
            t[0] += 1.0
            seen.append(rx.poll())
            t[0] += 1.0
            self.assertIsNone(rx.poll())
        self.assertEqual(seen, ["pause", "resume", "pause", "stop"])

    def test_other_run_is_ignored(self):
        """다른 실행(`started` 가 다름)의 파일이나 이전 실행이 남긴 파일은 새 서비스를 멈추지 못한다."""
        service_control.send(self.p, "stop", 1.0)
        rx = service_control.Receiver(self.path, 2.0, clock=lambda: 50.0)
        self.assertIsNone(rx.poll())

    def test_replay_of_an_older_sequence_is_ignored(self):
        t = [0.0]
        rx = service_control.Receiver(self.path, 3.0, clock=lambda: t[0])
        self.path.write_text(json.dumps({"schema": 1, "started": 3.0, "seq": 10, "cmd": "pause"}), encoding="utf-8")
        self.assertEqual(rx.poll(), "pause")
        t[0] += 1
        self.path.write_text(json.dumps({"schema": 1, "started": 3.0, "seq": 9, "cmd": "stop"}), encoding="utf-8")
        self.assertIsNone(rx.poll())
        t[0] += 1
        self.path.write_text(json.dumps({"schema": 1, "started": 3.0, "seq": 11, "cmd": "resume"}), encoding="utf-8")
        self.assertEqual(rx.poll(), "resume")

    def test_bad_files_are_ignored(self):
        t = [0.0]
        rx = service_control.Receiver(self.path, 3.0, clock=lambda: t[0])
        self.assertIsNone(rx.poll())                                    # 파일 없음
        bodies = ["not json", "[]", json.dumps({"schema": 2, "started": 3.0, "seq": 1, "cmd": "stop"}),
                  json.dumps({"schema": 1, "started": 3.0, "seq": "1", "cmd": "stop"}),
                  json.dumps({"schema": 1, "started": 3.0, "seq": True, "cmd": "stop"}),
                  json.dumps({"schema": 1, "started": 3.0, "seq": 1, "cmd": "rm -rf"})]
        for b in bodies:
            t[0] += 1
            self.path.write_text(b, encoding="utf-8")
            self.assertIsNone(rx.poll(), b)

    def test_unknown_command_is_refused_by_the_writer(self):
        with self.assertRaises(ValueError):
            service_control.send(self.p, "format", 1.0)
        self.assertFalse(self.path.exists())

    def test_polling_is_throttled(self):
        t = [0.0]
        rx = service_control.Receiver(self.path, 3.0, clock=lambda: t[0])
        rx.poll()
        service_control.send(self.p, "pause", 3.0)
        t[0] += service_control.CHECK_EVERY_S / 2
        self.assertIsNone(rx.poll())                                    # 간격 안에서는 파일을 보지 않는다
        t[0] += service_control.CHECK_EVERY_S
        self.assertEqual(rx.poll(), "pause")

    # ---- 어떤 내용도 서비스를 죽이지 못한다
    def hostile_bodies(self):
        good = json.dumps({"schema": 1, "started": 3.0, "seq": 1, "cmd": "stop"})
        return {
            "깊이 중첩(배열 20만 겹, 64KB 초과)": "[" * 200000,
            "깊이 중첩(배열 3만 겹, 64KB 이하라 파싱까지 간다)": "[" * 30000,
            "깊이 중첩(객체 1만 겹, 64KB 이하)": '{"a":' * 10000,
            "64KB 를 넘는 파일": good + " " * (service_control.MAX_BYTES + 10),
            "수 MB 파일": "x" * (3 * 1024 * 1024),
            "JSON 아님": "not json",
            "빈 파일": "",
            "UTF-8 이 아닌 바이트": None,
            "최상위가 배열": "[1, 2]",
            "seq 가 NaN": '{"schema": 1, "started": 3.0, "seq": NaN, "cmd": "stop"}',
            "seq 가 Infinity": '{"schema": 1, "started": 3.0, "seq": Infinity, "cmd": "stop"}',
            "started 가 NaN": '{"schema": 1, "started": NaN, "seq": 1, "cmd": "stop"}',
            "seq 가 거대한 정수": '{"schema": 1, "started": 3.0, "seq": 1' + "0" * 5000 + ', "cmd": "stop"}',
            "cmd 가 객체": '{"schema": 1, "started": 3.0, "seq": 1, "cmd": {"a": 1}}',
            "cmd 가 배열": '{"schema": 1, "started": 3.0, "seq": 1, "cmd": ["stop"]}',
            "schema 가 문자열": '{"schema": "1", "started": 3.0, "seq": 1, "cmd": "stop"}',
        }

    def test_no_file_content_can_break_the_receiver_and_a_later_good_file_still_works(self):
        t = [0.0]
        rx = service_control.Receiver(self.path, 3.0, clock=lambda: t[0])
        for label, body in self.hostile_bodies().items():
            t[0] += 1
            if body is None:
                self.path.write_bytes(b'{"schema": 1, "x": "\xff\xfe\x80"}')
            else:
                self.path.write_text(body, encoding="utf-8")
            try:
                self.assertIsNone(rx.poll(), label)
            except Exception as ex:                                   # noqa: BLE001
                self.fail(f"{label}: poll 이 예외를 냈다: {type(ex).__name__}")
        t[0] += 1
        service_control.send(self.p, "stop", 3.0)
        self.assertEqual(rx.poll(), "stop")

    def test_seq_outside_a_sane_range_is_ignored_and_does_not_shadow_later_commands(self):
        """4000자리 seq 나 2^53 을 넘는 값, 음수는 받지 않는다(받으면 마지막 seq 가 거대해져 뒤의 정상 명령이 무시된다)."""
        t = [0.0]
        rx = service_control.Receiver(self.path, 3.0, clock=lambda: t[0])
        for seq in (10 ** 4000 if False else int("9" * 3000), 2 ** 53 + 1, 2 ** 63, -1, -(2 ** 70)):
            t[0] += 1
            self.path.write_text('{"schema": 1, "started": 3.0, "seq": %d, "cmd": "stop"}' % seq, encoding="utf-8")
            self.assertIsNone(rx.poll(), str(seq)[:20])
        t[0] += 1
        service_control.send(self.p, "pause", 3.0)
        self.assertEqual(rx.poll(), "pause")
        t[0] += 1
        service_control.send(self.p, "resume", 3.0)
        self.assertEqual(rx.poll(), "resume")

    def test_the_largest_accepted_seq_is_the_limit_itself(self):
        t = [0.0]
        rx = service_control.Receiver(self.path, 3.0, clock=lambda: t[0])
        for seq, ok in ((0, True), (service_control.SEQ_MAX, True)):
            t[0] += 1
            self.path.write_text('{"schema": 1, "started": 3.0, "seq": %d, "cmd": "pause"}' % seq, encoding="utf-8")
            self.assertEqual(rx.poll(), "pause" if ok else None)

    def test_writer_continues_a_previous_seq_but_not_one_at_the_limit(self):
        """직전 파일의 seq 가 지금(마이크로초)보다 크면 그보다 하나 큰 값을 쓰고, 상한(2^53)에 닿은 값은 이어 가지 않는다(올리면 수신자가 거절하는 값이 된다)."""
        future = time.time_ns() // 1000 + 10 ** 9
        self.path.write_text('{"schema": 1, "started": 3.0, "seq": %d, "cmd": "pause"}' % future, encoding="utf-8")
        got = json.loads(service_control.send(self.p, "resume", 3.0).read_text(encoding="utf-8"))["seq"]
        self.assertEqual(got, future + 1)
        for edge in (service_control.SEQ_MAX - 1, service_control.SEQ_MAX):
            self.path.write_text('{"schema": 1, "started": 3.0, "seq": %d, "cmd": "pause"}' % edge, encoding="utf-8")
            got = json.loads(service_control.send(self.p, "resume", 3.0).read_text(encoding="utf-8"))["seq"]
            self.assertTrue(0 < got <= service_control.SEQ_MAX, (edge, got))
            if edge == service_control.SEQ_MAX:
                self.assertLess(got, service_control.SEQ_MAX)
        rx = service_control.Receiver(self.path, 3.0, clock=lambda: 99.0)
        self.assertEqual(rx.poll(), "resume")                           # 상한에 닿은 파일 뒤에 쓴 명령도 수신자가 받는다

    def test_seq_boundaries_are_inclusive_below_the_limit_and_exclusive_above(self):
        for seq, ok in ((service_control.SEQ_MAX - 1, True), (service_control.SEQ_MAX, True), (service_control.SEQ_MAX + 1, False)):
            self.path.write_text('{"schema": 1, "started": 3.0, "seq": %d, "cmd": "pause"}' % seq, encoding="utf-8")
            rx = service_control.Receiver(self.path, 3.0, clock=lambda: 9.0)
            self.assertEqual(rx.poll(), "pause" if ok else None, seq)

    def test_written_seq_stays_in_range_and_grows(self):
        a = json.loads(service_control.send(self.p, "pause", 3.0).read_text(encoding="utf-8"))["seq"]
        b = json.loads(service_control.send(self.p, "resume", 3.0).read_text(encoding="utf-8"))["seq"]
        self.assertTrue(0 <= a < b <= service_control.SEQ_MAX)

    def test_the_writer_survives_a_hostile_previous_file(self):
        for label, body in self.hostile_bodies().items():
            if body is None:
                continue
            self.path.write_text(body, encoding="utf-8")
            service_control.send(self.p, "pause", 3.0)                # 앞의 내용을 읽다가 죽지 않는다
            self.assertEqual(json.loads(self.path.read_text(encoding="utf-8"))["cmd"], "pause", label)

    def test_an_oversized_file_is_not_read_at_all(self):
        self.path.write_text(" " * (service_control.MAX_BYTES + 1), encoding="utf-8")
        with mock.patch.object(Path, "read_text", side_effect=AssertionError("읽으면 안 된다")):
            rx = service_control.Receiver(self.path, 3.0, clock=lambda: 9.0)
            self.assertIsNone(rx.poll())

    def test_a_temporarily_unreadable_file_is_read_again_on_the_next_poll(self):
        """읽기가 일시적으로 실패(공유 위반)해도 같은 파일의 명령이 유실되지 않는다(서명을 읽은 뒤에만 저장한다)."""
        t = [0.0]
        rx = service_control.Receiver(self.path, 3.0, clock=lambda: t[0])
        service_control.send(self.p, "stop", 3.0)
        real = Path.read_text
        fails = {"n": 2}

        def flaky(self_, *a, **k):
            if self_.name == "control.json" and fails["n"] > 0:
                fails["n"] -= 1
                raise PermissionError(32, "공유 위반")
            return real(self_, *a, **k)
        with mock.patch.object(Path, "read_text", flaky):
            self.assertIsNone(rx.poll())
            t[0] += 1
            self.assertIsNone(rx.poll())
            t[0] += 1
            self.assertEqual(rx.poll(), "stop")
            t[0] += 1
            self.assertIsNone(rx.poll())                               # 읽은 뒤에는 같은 파일을 다시 읽지 않는다

    def test_a_malformed_file_is_not_read_every_time(self):
        t = [0.0]
        rx = service_control.Receiver(self.path, 3.0, clock=lambda: t[0])
        self.path.write_text("not json", encoding="utf-8")
        real = Path.read_text
        n = {"reads": 0}

        def counting(self_, *a, **k):
            if self_.name == "control.json":
                n["reads"] += 1
            return real(self_, *a, **k)
        with mock.patch.object(Path, "read_text", counting):
            for _ in range(5):
                t[0] += 1
                rx.poll()
        self.assertEqual(n["reads"], 1)

    def test_send_retries_a_sharing_violation_on_replace(self):
        real = os.replace
        fails = {"n": 2}
        slept = []

        def flaky(src, dst):
            if fails["n"] > 0:
                fails["n"] -= 1
                raise PermissionError(5, "공유 위반")
            return real(src, dst)
        with mock.patch("os.replace", flaky):
            service_control.send(self.p, "pause", 3.0, sleep=slept.append)
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8"))["cmd"], "pause")
        self.assertEqual(slept, [service_control.REPLACE_WAIT_S] * 2)
        self.assertEqual([f.name for f in self.path.parent.iterdir() if f.name.endswith(".tmp")], [])

    def test_send_gives_up_after_the_retries_and_leaves_no_temp_file(self):
        with mock.patch("os.replace", side_effect=PermissionError(5, "공유 위반")) as m:
            with self.assertRaises(PermissionError):
                service_control.send(self.p, "pause", 3.0, sleep=lambda s: None)
        self.assertEqual(m.call_count, service_control.REPLACE_TRIES)
        self.assertEqual([f.name for f in self.path.parent.iterdir() if f.name.endswith(".tmp")], [])


# ---------------------------------------------------------------- 서비스의 멈춤·다시 시작·종료
class ServicePauseTest(unittest.TestCase):
    def setUp(self):
        from test_service import Env
        self.e = Env()
        self.addCleanup(self.e.close)

    def ask(self, n):
        from test_service import BASE_Q, QC
        self.e.frame("Q", **{**BASE_Q, "intent": "ask"}, text="질문", qid=f"{QC}-{n:03d}", slot=str(n))
        self.e.svc.poll_once()

    def test_paused_service_does_not_take_new_questions_and_resumes(self):
        svc = self.e.svc
        svc.apply_control("pause")
        self.assertTrue(svc.paused)
        self.assertTrue(svc.state()["paused"])
        self.ask(1)
        svc.jobs.join()
        self.assertEqual((self.e.calls, svc.paused_drops), (0, 1))
        svc.apply_control("resume")
        self.assertFalse(svc.paused)
        self.assertFalse(svc.state()["paused"])
        self.ask(2)
        svc.jobs.join()
        self.assertEqual(self.e.calls, 1)

    def test_already_accepted_question_finishes_while_paused(self):
        svc = self.e.svc
        gate = threading.Event()
        calls = []

        def slow(q, **_kw):
            calls.append(q)
            gate.wait(5)
            return {"ok": True, "lines": ["답"], "conf": "low"}
        svc.ask_fn = slow
        self.ask(1)
        deadline = time.time() + 5
        while not calls and time.time() < deadline:
            time.sleep(0.01)
        svc.apply_control("pause")
        gate.set()
        svc.jobs.join()
        self.assertEqual(len(calls), 1)
        self.assertEqual(svc.stats["calls"], 1)

    def test_pause_and_resume_are_idempotent_and_none_is_a_noop(self):
        svc = self.e.svc
        n = len(self.e.out)
        svc.apply_control(None)
        svc.apply_control("resume")
        self.assertEqual(len(self.e.out), n)
        svc.apply_control("pause")
        svc.apply_control("pause")
        self.assertEqual(sum("멈춥니다" in m for m in self.e.out), 1)

    def test_stop_sets_the_stop_event_and_the_run_loop_returns(self):
        svc = self.e.svc
        svc.control = service_control.Receiver(self.e.tmp / "control.json", 9.0)
        t = threading.Thread(target=svc.run, daemon=True)
        t.start()
        time.sleep(0.2)
        self.assertTrue(t.is_alive())
        fake_paths = mock.Mock(lock=self.e.tmp / "lock")
        service_control.send(fake_paths, "pause", 9.0)
        time.sleep(0.6)
        self.assertTrue(svc.paused)
        service_control.send(fake_paths, "stop", 9.0)
        t.join(5)
        self.assertFalse(t.is_alive())
        self.assertTrue(svc.stop_event.is_set())

    def test_a_failing_control_read_does_not_stop_the_run_loop_and_is_logged_once(self):
        svc = self.e.svc

        class Boom:
            n = 0

            def poll(self):
                Boom.n += 1
                raise RecursionError("깊이")
        svc.control = Boom()
        t = threading.Thread(target=svc.run, daemon=True)
        t.start()
        deadline = time.time() + 5
        while Boom.n < 3 and time.time() < deadline:
            time.sleep(0.05)
        self.assertTrue(t.is_alive(), "제어 파일 오류로 서비스 루프가 끝났다")
        self.assertGreaterEqual(Boom.n, 3)
        svc.stop_event.set()
        t.join(5)
        self.assertEqual(sum("제어 파일을 처리하지 못했습니다" in m for m in self.e.out), 1)

    def test_a_nested_control_file_does_not_kill_a_running_service(self):
        svc = self.e.svc
        path = self.e.tmp / "control.json"
        svc.control = service_control.Receiver(path, 9.0)
        path.write_text("[" * 30000, encoding="utf-8")                 # 64KB 이하라 실제로 파싱한다(RecursionError)
        t = threading.Thread(target=svc.run, daemon=True)
        t.start()
        time.sleep(0.8)
        self.assertTrue(t.is_alive())
        service_control.send(mock.Mock(lock=self.e.tmp / "lock"), "stop", 9.0)
        t.join(5)
        self.assertFalse(t.is_alive())
        self.assertTrue(svc.stop_event.is_set())

    def test_stop_ends_the_claude_children_of_running_questions_with_the_cancel_path(self):
        """서비스가 끝날 때 진행 중인 질문의 claude(와 그 자식)가 고아로 남지 않게 기존 트리 종료 경로(`claude_runner.kill_tree`)로 끝낸다."""
        import wask.claude_runner as cr
        svc = self.e.svc
        st = sv.MultiState("sid")
        procs = [mock.Mock(pid=111, **{"poll.return_value": None}), mock.Mock(pid=222, **{"poll.return_value": None})]
        st.procs["fast"].append(procs[0])
        st.procs["deep"].append(procs[1])
        svc._active["q1"] = st
        seen = []
        with mock.patch.object(cr, "kill_tree", lambda p: seen.append(p.pid)):
            svc.stop()
        self.assertEqual(sorted(seen), [111, 222])

    def test_a_failing_child_cleanup_does_not_block_stop(self):
        import wask.claude_runner as cr
        svc = self.e.svc
        st = sv.MultiState("sid")
        st.procs["deep"].append(mock.Mock(pid=5))
        svc._active["q1"] = st
        with mock.patch.object(cr, "kill_tree", side_effect=OSError("거부")):
            svc.stop()
        self.assertTrue(svc.stop_event.is_set())

    def test_state_has_the_paused_flag_by_default(self):
        self.assertIs(self.e.svc.state()["paused"], False)


# ---------------------------------------------------------------- 트레이 라이브러리를 가두는 모듈
class FakePystray:
    """`pystray` 의 쓰는 면만 흉내 낸다(실제 아이콘을 띄우지 않는다)."""

    class Menu:
        SEPARATOR = object()

        def __init__(self, *items):
            self.items = items

    class MenuItem:
        def __init__(self, text, action, default=False, enabled=True):
            self._text, self.action, self.default, self._enabled = text, action, default, enabled
            # 실제 pystray 는 동작 함수의 인자 수를 `__code__.co_argcount` 로 센다(기본값 인자가 있으면 3 이상이라 거부한다)
            n = action.__code__.co_argcount
            if n not in (0, 1, 2):
                raise ValueError(action)

        @property
        def text(self):
            return self._text(self)

        @property
        def enabled(self):
            return self._enabled(self)

        def click(self):
            return self.action(None, self)

    class Icon:
        instances = []
        fail = None

        def __init__(self, name, icon, title, menu):
            if FakePystray.Icon.fail:
                raise OSError(FakePystray.Icon.fail)
            self.name, self.icon, self.title, self.menu = name, icon, title, menu
            self.visible = False
            self.notes, self.menu_updates, self.stopped = [], 0, False
            FakePystray.Icon.instances.append(self)

        @property
        def visible(self):
            return self._visible

        @visible.setter
        def visible(self, value):
            self._visible = value
            if value:
                self.shown_on = threading.current_thread()

        def run(self, setup=None):
            if setup:
                setup(self)

        def stop(self):
            self.stopped = True

        def notify(self, message, title=None):
            self.notes.append((message, title))

        def update_menu(self):
            self.menu_updates += 1


class FakeImaging:
    class _Img:
        def __init__(self, mode="RGBA", size=(1, 1)):
            self.mode, self.size = mode, size

        def convert(self, mode):
            return FakeImaging._Img(mode, self.size)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    class Image:
        @staticmethod
        def open(path):
            if "missing" in str(path):
                raise FileNotFoundError(path)
            return FakeImaging._Img("P")

        @staticmethod
        def new(mode, size, color):
            return FakeImaging._Img(mode, size)

    class ImageDraw:
        @staticmethod
        def Draw(img):
            return mock.Mock()


def fake_imaging():
    return (FakeImaging.Image, FakeImaging.ImageDraw)


class TrayWrapperTest(TmpCase):
    def setUp(self):
        super().setUp()
        FakePystray.Icon.instances = []
        FakePystray.Icon.fail = None
        self.log = []
        self.items = [tray.Item("열기", lambda: self.log.append("open"), default=True),
                      tray.Item(lambda: "상태", None, enabled=False),
                      tray.SEPARATOR,
                      tray.Item("종료", lambda: self.log.append("exit"))]

    def run_tray(self, **kw):
        t = tray.Tray("n", "제목", kw.pop("image", None), self.items, pystray=FakePystray, imaging=fake_imaging())
        ready = []
        def on_ready(x):
            self.assertTrue(FakePystray.Icon.instances[-1].visible)
            ready.append(x)
        t.run(on_ready)
        return t, ready

    def test_menu_items_are_translated_with_dynamic_text_and_default(self):
        t, ready = self.run_tray()
        icon = FakePystray.Icon.instances[0]
        self.assertEqual(ready, [t])
        a, b, sep, c = icon.menu.items
        self.assertEqual((a.text, b.text, c.text), ("열기", "상태", "종료"))
        self.assertTrue(a.default)
        self.assertFalse(b.default)
        self.assertFalse(b.enabled)
        self.assertIs(sep, FakePystray.Menu.SEPARATOR)
        a.click()
        c.click()
        self.assertEqual(self.log, ["open", "exit"])

    def test_dynamic_text_is_read_when_the_menu_asks(self):
        state = ["가"]
        self.items[1] = tray.Item(lambda: state[0], None, enabled=False)
        self.run_tray()
        item = FakePystray.Icon.instances[0].menu.items[1]
        self.assertEqual(item.text, "가")
        state[0] = "나"
        self.assertEqual(item.text, "나")

    def test_stop_notify_title_and_refresh_reach_the_icon_while_running(self):
        t = tray.Tray("n", "제목", None, self.items, pystray=FakePystray, imaging=fake_imaging())
        self.assertFalse(t.notify("m"))                 # 아직 안 돈다
        t.stop()                                         # 아무 일도 없다
        t.refresh()
        seen = {}

        def ready(x):
            seen["notify"] = x.notify("가" * 400, "나" * 100)
            x.set_title("다" * 300)
            x.refresh()
            x.stop()
        t.run(ready)
        icon = FakePystray.Icon.instances[0]
        msg, title = icon.notes[0]
        self.assertTrue(seen["notify"])
        self.assertLessEqual((len(msg), len(title)), (tray.NOTIFY_TEXT_MAX, tray.NOTIFY_TITLE_MAX))
        self.assertLessEqual(len(icon.title), 127)
        self.assertEqual(icon.menu_updates, 1)
        self.assertTrue(icon.stopped)
        self.assertFalse(t.notify("끝난 뒤"))             # run 이 끝나면 아이콘 참조를 버린다

    def test_darwin_worker_updates_run_on_main_and_windows_updates_inline(self):
        for platform in ("darwin", "win32"):
            with self.subTest(platform=platform):
                queued = []
                snapshots = []
                ready = []
                t = tray.Tray("n", "idle", None, [], pystray=FakePystray, imaging=fake_imaging())

                def on_ready(_tray):
                    ready.append((FakePystray.Icon.instances[-1].visible, threading.current_thread(), t.notify("ready")))

                def worker_updates():
                    t.set_title("connected")
                    t.refresh()
                    t.stop()

                def run(icon, setup):
                    def drain():
                        while queued:
                            func, args = queued.pop(0)
                            func(*args)

                    with ThreadPoolExecutor(max_workers=1) as worker:
                        worker.submit(setup, icon).result()
                        drain()
                        worker.submit(worker_updates).result()
                        snapshots.append((icon.title, icon.menu_updates, icon.stopped))
                        drain()

                app_helper = mock.Mock()
                app_helper.callAfter.side_effect = lambda func, *args: queued.append((func, args))
                with mock.patch.object(sys, "platform", platform), mock.patch.dict(sys.modules, {
                    "PyObjCTools.AppHelper": app_helper, "PyObjCTools": mock.Mock(AppHelper=app_helper),
                }), mock.patch.object(FakePystray.Icon, "run", run):
                    t.run(on_ready)
                icon = FakePystray.Icon.instances[-1]
                [(visible, ready_thread, notified)] = ready
                self.assertTrue(visible)
                self.assertIsNot(ready_thread, threading.main_thread())
                self.assertTrue(notified)
                self.assertEqual(icon.notes, [("ready", "idle")])
                if platform == "darwin":
                    self.assertEqual(snapshots, [("idle", 0, False)])
                    self.assertIs(icon.shown_on, threading.main_thread())
                else:
                    self.assertIsNot(icon.shown_on, threading.main_thread())
                    self.assertEqual(snapshots, [("connected", 1, True)])
                    app_helper.callAfter.assert_not_called()
                self.assertEqual((icon.title, icon.menu_updates, icon.stopped), ("connected", 1, True))

    def test_darwin_discards_queued_updates_after_run_returns(self):
        queued = []
        t = tray.Tray("n", "idle", None, [], pystray=FakePystray, imaging=fake_imaging())

        def on_ready(_tray):
            t.set_title("connected")
            t.refresh()
            t.stop()

        def run(icon, setup):
            with ThreadPoolExecutor(max_workers=1) as worker:
                worker.submit(setup, icon).result()

        app_helper = mock.Mock()
        app_helper.callAfter.side_effect = lambda func, *args: queued.append((func, args))
        with mock.patch.object(sys, "platform", "darwin"), mock.patch.dict(sys.modules, {
            "PyObjCTools.AppHelper": app_helper, "PyObjCTools": mock.Mock(AppHelper=app_helper),
        }), mock.patch.object(FakePystray.Icon, "run", run):
            t.run(on_ready)
            icon = FakePystray.Icon.instances[-1]
            self.assertFalse(icon.visible)
            self.assertEqual(len(queued), 3)
            for func, args in queued:
                func(*args)
        self.assertEqual((icon.title, icon.menu_updates, icon.stopped), ("idle", 0, False))

    def test_notify_failure_is_false_not_an_exception(self):
        t = tray.Tray("n", "제목", None, self.items, pystray=FakePystray, imaging=fake_imaging())
        out = {}

        def ready(x):
            FakePystray.Icon.instances[0].notify = mock.Mock(side_effect=OSError("x"))
            out["r"] = x.notify("m")
        t.run(ready)
        self.assertIs(out["r"], False)

    def test_missing_pystray_is_tray_unavailable(self):
        with mock.patch.dict(sys.modules, {"pystray": None}):
            t = tray.Tray("n", "제목", None, self.items, imaging=fake_imaging())
            with self.assertRaises(tray.TrayUnavailable) as cm:
                t.run()
        self.assertIn("pystray", str(cm.exception))

    def test_backend_failure_is_tray_unavailable(self):
        FakePystray.Icon.fail = "백엔드 없음"
        with self.assertRaises(tray.TrayUnavailable):
            self.run_tray()

    def test_missing_pillow_is_tray_unavailable(self):
        with mock.patch.dict(sys.modules, {"PIL": None}):
            t = tray.Tray("n", "제목", None, self.items, pystray=FakePystray)
            with self.assertRaises(tray.TrayUnavailable) as cm:
                t.run()
        self.assertIn("Pillow", str(cm.exception))

    def test_image_falls_back_when_the_icon_file_is_unreadable(self):
        img = tray.load_image(Path("missing.ico"), fake_imaging())
        self.assertEqual(img.size, (tray.FALLBACK_SIZE, tray.FALLBACK_SIZE))
        self.assertEqual(tray.load_image(Path("ok.ico"), fake_imaging()).mode, "RGBA")
        self.assertEqual(tray.load_image(None, fake_imaging()).size, (tray.FALLBACK_SIZE, tray.FALLBACK_SIZE))

    def test_real_pillow_reads_the_packaged_icon_when_available(self):
        try:
            import PIL  # noqa: F401
        except ImportError:
            self.skipTest("Pillow 가 없다")
        ico = HERE / "dashboard" / "wask.ico"
        img = tray.load_image(ico)
        self.assertEqual(img.mode, "RGBA")
        self.assertGreaterEqual(img.size[0], 16)
        fb = tray.load_image(self.td / "nope.ico")
        self.assertEqual(fb.size, (tray.FALLBACK_SIZE, tray.FALLBACK_SIZE))


# ---------------------------------------------------------------- 컨트롤러(메뉴 동작, 첫 실행 안내, 종료 순서)
class FakeTray:
    """`tray.Tray` 의 면을 흉내 낸다. `run` 은 `stop` 이 불릴 때까지 돈다(메인 스레드 루프처럼)."""

    def __init__(self, name="n", title="t", image_path=None, items=None):
        self.name, self.title, self.image_path, self.items = name, title, image_path, items or []
        self.notes, self.titles, self.refreshes, self.events = [], [], 0, []
        self.notify_ok = True
        self.stopped = threading.Event()
        self.script = None
        self.ran = threading.Event()

    def run(self, on_ready=None):
        self.ran.set()
        if on_ready:
            on_ready(self)
        if self.script:
            self.script(self)
        self.stopped.wait(15)

    def stop(self):
        self.events.append("tray.stop")
        self.stopped.set()

    def notify(self, message, title=""):
        self.notes.append((message, title))
        return self.notify_ok

    def set_title(self, title):
        self.titles.append(title)

    def refresh(self):
        self.refreshes += 1

    def click(self, text):
        for it in self.items:
            if not it.separator and (it.text() if callable(it.text) else it.text) == text:
                return it.action()
        raise AssertionError(f"메뉴에 {text} 가 없다: {[i.text for i in self.items]}")


class FakeProc:
    _next = 1000

    def __init__(self, ignore_terminate=False):
        FakeProc._next += 1
        self.pid, self.rc = FakeProc._next, None
        self.terminated = self.killed = False
        self.ignore_terminate = ignore_terminate

    def poll(self):
        return self.rc

    def terminate(self):
        self.terminated = True
        if not self.ignore_terminate:
            self.rc = 1

    def kill(self):
        self.killed = True
        self.rc = 1

    def wait(self, timeout=None):
        if self.rc is None:
            raise subprocess.TimeoutExpired("fake", timeout)
        return self.rc


class Rig(TmpCase):
    """가짜 바깥 동작을 끼운 `Deps` 와 `Controller`. 시계는 가짜(`sleep` 이 시간을 앞으로 보낸다)라 기다림이 실제로 걸리지 않는다."""

    def setUp(self):
        super().setUp()
        self.p = self.paths()
        self.events = []
        self.now = [0.0]
        self.info = {"schema": 1, "service": "WowAskService-dev", "variant": "dev", "pid": 4242, "started": 55.5, "version": "x",
                     "port": 18000, "url": "http://127.0.0.1:18000/"}
        self.state = {"game": {"connected": True}, "paused": False}
        self.app_info = None
        self.ids = {4242: {"created": 133000000000000001, "exe": "c:\\python\\python.exe"}}      # pid -> 지금 그 pid 의 정체(가짜)
        self.service_obeys_stop = True
        self.windows_obey_close = True
        self.spawned = []
        self.kids = []
        self.controls = []
        self.opened = []
        self.closed = []
        self.killed = []                                   # kill_tree(서비스 트리 강제 종료)에 온 pid
        self.killed_procs = []                             # kill_process(창 프로세스 하나 강제 종료)에 온 pid

    # --- 가짜 바깥 동작
    def read_service(self, _paths):
        return self.info

    def send_control(self, paths, cmd, started):
        self.events.append(f"control:{cmd}")
        self.controls.append((cmd, started))
        if cmd == "stop" and self.service_obeys_stop:
            self.info = None

    def spawn(self, cmd, **kw):
        self.events.append("spawn")
        self.spawned.append((cmd, kw))
        proc = FakeProc()
        self.kids.append(proc)
        return proc

    def close_politely(self, pid):
        self.events.append(f"close:{pid}")
        self.closed.append(pid)
        if self.windows_obey_close:
            for k in self.kids:
                if k.pid == pid:
                    k.rc = 0

    def kill_tree(self, pid):
        self.events.append(f"kill:{pid}")
        self.killed.append(pid)
        if pid == (self.info or {}).get("pid"):
            self.info = None

    def kill_process(self, pid):
        self.events.append(f"killproc:{pid}")
        self.killed_procs.append(pid)
        self.ids.pop(pid, None)

    def identity(self, pid):
        return self.ids.get(pid)

    def sleep(self, s):
        self.now[0] += s

    def deps(self, **over):
        kw = dict(acquire=lambda: mock.Mock(), ensure_service=lambda wait: self.info, run_window=lambda: 0,
                  open_log=lambda p: (p.parent.mkdir(parents=True, exist_ok=True), open(p, "a", encoding="utf-8"))[1],
                  read_app_info=lambda p: self.app_info, say=lambda m: self.events.append(f"say:{m}"),
                  notify_error=lambda t, x: self.events.append(f"error:{x}"),
                  make_tray=FakeTray, spawn=self.spawn, read_service=self.read_service,
                  fetch_state=lambda url: self.state, send_control=self.send_control, open_folder=lambda p: self.opened.append(p),
                  close_politely=self.close_politely, kill_tree=self.kill_tree, kill_process=self.kill_process, identity=self.identity,
                  environ={}, sleep=self.sleep, clock=lambda: self.now[0], host=WIN_HOST)
        kw.update(over)
        return tray_app.Deps(**kw)

    def controller(self, **kw):
        ctl = tray_app.Controller(self.p, self.deps(), forward=kw.pop("forward", ["--data-dir", "D"]), **kw)
        ctl.tray = FakeTray(items=ctl.items())
        return ctl


class MenuTest(Rig):
    def test_seven_items_in_the_documented_order_and_the_default_is_open(self):
        ctl = self.controller()
        its = [i for i in ctl.items() if not i.separator]
        texts = [(i.text() if callable(i.text) else i.text) for i in its]
        self.assertEqual(texts, ["열기", "서비스 중지됨", "모델 선택…", "질문 처리 멈춤", "로그 폴더 열기", "업데이트 확인", "종료"])
        self.assertEqual(len(its), 7)
        self.assertEqual([i.default for i in its], [True] + [False] * 6)
        self.assertIs(its[1].enabled, False)                 # 상태 줄은 누를 수 없다
        self.assertIsNone(its[1].action)

    def test_status_line_variants(self):
        self.assertEqual(tray_app.status_text({"running": False}), "서비스 중지됨")
        self.assertEqual(tray_app.status_text({"running": True, "connected": True, "paused": False}), "서비스 실행 중 · 게임 연결됨")
        self.assertEqual(tray_app.status_text({"running": True, "connected": False, "paused": False}), "서비스 실행 중 · 게임 연결 안 됨")
        self.assertEqual(tray_app.status_text({"running": True, "connected": True, "paused": True}), "서비스 실행 중 · 게임 연결됨 · 질문 처리 멈춤")
        self.assertEqual(tray_app.status_text({"running": True, "connected": None, "paused": False}), "서비스 실행 중")
        # 모델 경로 준비 안 됨(model_ready False)일 때만 마지막 칸이 붙는다. None(옛 서비스)과 True 는 아무것도 붙이지 않는다
        self.assertEqual(tray_app.status_text({"running": True, "connected": True, "paused": False, "model_ready": False}), "서비스 실행 중 · 게임 연결됨 · 모델 선택 필요")
        self.assertEqual(tray_app.status_text({"running": True, "connected": True, "paused": True, "model_ready": False}), "서비스 실행 중 · 게임 연결됨 · 질문 처리 멈춤 · 모델 선택 필요")
        self.assertEqual(tray_app.status_text({"running": True, "connected": True, "paused": False, "model_ready": True}), "서비스 실행 중 · 게임 연결됨")
        self.assertEqual(tray_app.status_text({"running": True, "connected": True, "paused": False, "model_ready": None}), "서비스 실행 중 · 게임 연결됨")
        self.assertEqual(tray_app.status_text({"running": False, "model_ready": False}), "서비스 중지됨")

    def test_status_comes_from_service_json_and_state(self):
        self.assertEqual(tray_app.compute_status(None, None), {"running": False, "connected": None, "paused": False, "model_ready": None})
        self.assertEqual(tray_app.compute_status(self.info, {"game": {"connected": False}, "paused": True}),
                         {"running": True, "connected": False, "paused": True, "model_ready": None})
        self.assertEqual(tray_app.compute_status(self.info, None), {"running": True, "connected": None, "paused": False, "model_ready": None})
        for connect, want in (({"route": None, "ready": False, "reason": "no_selection"}, False), ({"route": "claude.cli", "ready": True, "reason": None}, True),
                              ({"ready": "no"}, None), ("x", None), ({}, None)):
            got = tray_app.compute_status(self.info, {"game": {"connected": True}, "connect": connect})
            self.assertEqual(got["model_ready"], want, connect)

    def test_status_line_shows_model_selection_needed_and_clears_when_ready(self):
        ctl = self.controller()
        self.state = {"game": {"connected": True}, "connect": {"route": None, "ready": False, "reason": "no_selection"}}
        ctl.refresh_status()
        self.assertEqual(tray_app.status_text(ctl.status), "서비스 실행 중 · 게임 연결됨 · 모델 선택 필요")
        self.assertIn("모델 선택 필요", ctl.tray.titles[-1])
        n = ctl.tray.refreshes
        self.state = {"game": {"connected": True}, "connect": {"route": "claude.cli", "ready": True, "reason": None}}
        ctl.refresh_status()
        self.assertEqual(tray_app.status_text(ctl.status), "서비스 실행 중 · 게임 연결됨")
        self.assertEqual(ctl.tray.refreshes, n + 1)

    def test_refresh_status_updates_title_and_menu_only_on_change(self):
        ctl = self.controller()
        ctl.refresh_status()
        self.assertEqual(ctl.tray.refreshes, 1)
        self.assertIn("게임 연결됨", ctl.tray.titles[-1])
        ctl.refresh_status()
        self.assertEqual(ctl.tray.refreshes, 1)               # 같으면 메뉴를 다시 만들지 않는다
        self.state = {"game": {"connected": False}, "paused": True}
        ctl.refresh_status()
        self.assertEqual(ctl.tray.refreshes, 2)
        self.info = None
        ctl.refresh_status()
        self.assertEqual(tray_app.status_text(ctl.status), "서비스 중지됨")

    def test_open_spawns_a_window_process_with_the_layout_options(self):
        ctl = self.controller(serve_args=["--fake"], backend="edge", wait_s=30)
        ctl.tray.click("열기")
        cmd, kw = self.spawned[0]
        self.assertEqual(cmd[1:4], ["-X", "utf8", "-c"])
        self.assertEqual(cmd[4], tray_app.WINDOW_CODE)
        self.assertEqual(cmd[5:], ["--window-only", "--data-dir", "D", "--backend", "edge", "--wait", "30", "--", "--fake"])
        self.assertEqual(kw["creationflags"], tray_app.CREATE_NO_WINDOW)
        self.assertEqual(kw["stdin"], subprocess.DEVNULL)
        self.assertEqual(kw["env"]["PYTHONUTF8"], "1")
        self.assertEqual(Path(kw["cwd"]), self.p.shell_dir)

    def test_darwin_window_process_has_no_creation_flags(self):
        """macOS 의 Popen 은 creationflags 를 받지 않는다(ValueError 는 OSError 가 아니라 메뉴 동작을 죽인다)."""
        ctl = tray_app.Controller(self.p, self.deps(host=MAC_HOST), forward=["--data-dir", "D"])
        ctl.tray = FakeTray(items=ctl.items())
        ctl.tray.click("열기")
        cmd, kw = self.spawned[0]
        self.assertEqual(cmd[5], "--window-only")
        self.assertNotIn("creationflags", kw)
        self.assertEqual(kw["stdin"], subprocess.DEVNULL)

    def test_default_deps_follow_this_os(self):
        self.assertEqual(tray_app.Deps(acquire=None, ensure_service=None, run_window=None, open_log=None, read_app_info=None).host, host_for())

    def test_model_selection_opens_the_providers_view(self):
        ctl = self.controller()
        ctl.tray.click("모델 선택…")
        cmd = self.spawned[0][0]
        self.assertEqual(cmd[cmd.index("--open-path") + 1], "/?view=providers")

    def test_window_spawn_failure_is_shown_not_raised(self):
        ctl = self.controller()
        ctl.d.spawn = mock.Mock(side_effect=OSError("없음"))
        ctl.open_window()
        errs = [e for e in self.events if e.startswith("error:")]
        self.assertEqual(errs, ["error:창을 열지 못했습니다. 자세한 내용은 로그 폴더의 tray.log 에 있습니다."])
        self.assertTrue(any(e.startswith("say:") and "없음" in e for e in self.events))     # 상세는 로그로

    def test_pause_and_resume_toggle_with_the_service_run_id(self):
        ctl = self.controller()
        ctl.refresh_status()
        text = lambda: ctl.items()[4].text()          # noqa: E731  (메뉴의 다섯째 칸: 모델 선택 뒤)
        self.assertEqual(text(), "질문 처리 멈춤")
        ctl.tray.click("질문 처리 멈춤")
        self.assertEqual(self.controls, [("pause", 55.5)])
        self.assertEqual(text(), "다시 시작")
        self.state = {"game": {"connected": True}, "paused": True}        # 서비스가 받아들였다
        ctl.refresh_status()
        self.assertEqual(text(), "다시 시작")
        ctl.tray.click("다시 시작")
        self.assertEqual(self.controls[-1], ("resume", 55.5))
        self.assertEqual(text(), "질문 처리 멈춤")

    def test_pause_without_a_service_says_so(self):
        ctl = self.controller()
        self.info = None
        ctl.toggle_pause()
        self.assertEqual(self.controls, [])
        self.assertIn("서비스가 실행 중이 아닙니다", ctl.tray.notes[-1][0])

    def test_open_logs_opens_the_log_folder_and_creates_it(self):
        ctl = self.controller()
        ctl.tray.click("로그 폴더 열기")
        self.assertEqual(self.opened, [self.p.log_dir])
        self.assertTrue(self.p.log_dir.is_dir())

    def test_open_logs_failure_is_a_balloon(self):
        ctl = self.controller()
        ctl.d.open_folder = mock.Mock(side_effect=OSError("거부"))
        ctl.open_logs()
        self.assertIn("로그 폴더를 열지 못했습니다", ctl.tray.notes[-1][0])

    def test_update_check_says_what_this_version_offers(self):
        ctl = self.controller()
        ctl.tray.click("업데이트 확인")
        self.assertEqual(ctl.tray.notes[-1][0], tray_app.UPDATE_TEXT)
        self.assertIn("uv tool upgrade wow-ask", tray_app.UPDATE_TEXT)


class FirstRunNoticeTest(Rig):
    def test_shown_once_and_remembered_across_runs(self):
        a = self.controller()
        self.assertTrue(a.first_run_notice())
        self.assertEqual(a.tray.notes[0], (tray_app.FIRST_RUN_TEXT, tray_app.FIRST_RUN_TITLE))
        self.assertFalse(a.first_run_notice())
        self.assertEqual(len(a.tray.notes), 1)
        b = self.controller()                                  # 다음 실행(새 컨트롤러, 같은 쓰기 위치)
        self.assertFalse(b.first_run_notice())
        self.assertEqual(b.tray.notes, [])
        saved = json.loads((self.p.shell_dir / tray_app.NOTICE_FILE).read_text(encoding="utf-8"))
        self.assertEqual(saved["schema"], 1)
        self.assertGreater(saved["first_run_notice"], 0)

    def test_text_names_the_hidden_icon_area_and_fits_a_balloon(self):
        self.assertIn("숨겨진 아이콘", tray_app.FIRST_RUN_TEXT)
        self.assertIn("기타 시스템 트레이 아이콘", tray_app.FIRST_RUN_TEXT)
        self.assertLessEqual(len(tray_app.FIRST_RUN_TEXT), tray.NOTIFY_TEXT_MAX)
        self.assertLessEqual(len(tray_app.FIRST_RUN_TITLE), tray.NOTIFY_TITLE_MAX)

    def test_a_balloon_that_could_not_be_shown_is_tried_again_next_time(self):
        a = self.controller()
        a.tray.notify_ok = False
        self.assertFalse(a.first_run_notice())
        self.assertFalse((self.p.shell_dir / tray_app.NOTICE_FILE).exists())
        b = self.controller()
        self.assertTrue(b.first_run_notice())

    def test_unreadable_state_file_shows_the_notice_again_instead_of_crashing(self):
        (self.p.shell_dir).mkdir(parents=True, exist_ok=True)
        (self.p.shell_dir / tray_app.NOTICE_FILE).write_text("깨진 파일", encoding="utf-8")
        a = self.controller()
        self.assertTrue(a.first_run_notice())

    def test_nested_or_oversized_record_is_ignored_and_the_notice_is_shown_again(self):
        """64KB 이하의 깊은 중첩(RecursionError 경로)과 64KB 를 넘는 정상 JSON(상한 경로)은 둘 다 기록 없음으로 본다."""
        self.p.shell_dir.mkdir(parents=True, exist_ok=True)
        path = self.p.shell_dir / tray_app.NOTICE_FILE
        big = json.dumps({"first_run_notice": 1.0, "pad": "x" * (tray_app.NOTICE_MAX_BYTES + 10)})
        for body in ("[" * 30000, '{"a":' * 10000, big):
            path.write_text(body, encoding="utf-8")
            self.assertTrue(self.controller().first_run_notice(), body[:20])

    def test_a_failed_record_write_repeats_the_notice_next_run_and_is_logged(self):
        self.p.shell_dir.mkdir(parents=True, exist_ok=True)
        (self.p.shell_dir / tray_app.NOTICE_FILE).mkdir()            # 파일 자리에 폴더: 쓰기가 OSError 로 실패한다
        a = self.controller()
        self.assertTrue(a.first_run_notice())
        self.assertTrue(any(e.startswith("say:") and "다시 나옵니다" in e for e in self.events))
        b = self.controller()
        self.assertTrue(b.first_run_notice())                         # 기록이 없으니 또 나온다

    def test_on_ready_shows_the_notice_and_opens_the_first_window_once(self):
        ctl = self.controller()
        ctl.on_ready()
        ctl.stopping.set()
        self.assertEqual(len(ctl.tray.notes), 1)
        self.assertEqual(len(self.spawned), 1)

    def test_no_initial_window_when_not_asked(self):
        ctl = self.controller(open_window=False)
        ctl.on_ready()
        ctl.stopping.set()
        self.assertEqual(self.spawned, [])


class ShutdownTest(Rig):
    def test_order_is_windows_then_service_then_tray_and_nothing_is_left(self):
        ctl = self.controller()
        ctl.open_window()
        kid = self.kids[0]
        ctl.tray.events = self.events                                         # 같은 기록에 섞는다
        ctl.shutdown()
        order = [e for e in self.events if e.startswith(("close:", "control:", "tray.stop"))]
        self.assertEqual(order, [f"close:{kid.pid}", "control:stop", "tray.stop"])
        self.assertEqual(self.controls[-1], ("stop", 55.5))
        self.assertIsNone(self.info)
        self.assertEqual(kid.rc, 0)
        self.assertEqual((self.killed, kid.terminated, kid.killed), ([], False, False))
        self.assertTrue(ctl.done.is_set())

    def test_window_that_ignores_the_close_request_is_terminated(self):
        ctl = self.controller()
        self.windows_obey_close = False
        ctl.open_window()
        kid = self.kids[0]
        ctl.shutdown()
        self.assertTrue(kid.terminated)
        self.assertIsNotNone(kid.poll())
        self.assertGreaterEqual(self.now[0], tray_app.WINDOW_CLOSE_WAIT_S)

    def test_window_that_ignores_terminate_is_killed(self):
        ctl = self.controller()
        self.windows_obey_close = False
        ctl.open_window()
        kid = self.kids[0]
        kid.ignore_terminate = True
        ctl.shutdown()
        self.assertTrue(kid.killed)

    def test_service_that_ignores_the_stop_request_is_killed_after_the_wait(self):
        ctl = self.controller()
        self.service_obeys_stop = False
        ctl.shutdown()
        self.assertEqual(self.killed, [4242])
        self.assertIsNone(self.info)
        self.assertGreaterEqual(self.now[0], tray_app.SERVICE_STOP_WAIT_S)
        self.assertEqual(ctl.tray.events, ["tray.stop"])                        # 서비스 정리가 어땠든 트레이는 지운다

    def test_service_that_stops_right_away_is_not_waited_for_long(self):
        ctl = self.controller()
        ctl.shutdown()
        self.assertLess(self.now[0], 1.0)

    def test_no_service_means_nothing_to_stop(self):
        ctl = self.controller()
        self.info = None
        ctl.shutdown()
        self.assertEqual(self.controls, [])
        self.assertEqual(ctl.tray.events, ["tray.stop"])

    # ---- 다른 곳이 연 창(`app.json`): 정체(생성 시각과 실행 파일 전체 경로)가 기록과 정확히 같을 때만 건드린다
    WIN_ID = {"created": 133000000000000777, "exe": "c:\\python\\pythonw.exe"}

    def record(self, pid=777, **over):
        info = {"schema": 1, "pid": pid, "backend": "webview", **self.WIN_ID}
        info.update(over)
        return info

    def write_app_json(self):
        self.p.app_info_file.parent.mkdir(parents=True, exist_ok=True)
        self.p.app_info_file.write_text("{}", encoding="utf-8")

    def test_window_opened_by_another_launch_is_closed_through_app_json(self):
        ctl = self.controller()
        self.app_info = self.record()
        self.ids[777] = dict(self.WIN_ID)
        calls = {"n": 0}
        orig = self.identity

        def ident(pid):                                      # 닫기 요청 뒤 한 번 더 보이다가 사라진다
            calls["n"] += 1
            return orig(pid) if calls["n"] < 3 else None
        ctl.d.identity = ident
        ctl.shutdown()
        self.assertEqual(self.closed, [777])
        self.assertEqual((self.killed, self.killed_procs), ([], []))

    def test_window_that_ignores_the_close_request_is_killed_alone_without_its_children(self):
        """같은 정체이고 닫기 요청에 응하지 않으면 그 프로세스 하나만 끝낸다(`/T` 로 자식 트리를 끝내지 않는다)."""
        ctl = self.controller()
        self.app_info = self.record()
        self.ids[777] = dict(self.WIN_ID)
        ctl.shutdown()
        self.assertEqual(self.closed, [777])
        self.assertEqual(self.killed_procs, [777])
        self.assertEqual(self.killed, [])                                # 서비스는 종료 요청에 응했으므로 kill_tree 는 없다
        self.assertGreaterEqual(self.now[0], tray_app.WINDOW_CLOSE_WAIT_S)

    def assert_untouched(self, record, current, label):
        """`record` 가 `app.json` 의 내용이고 지금 그 pid 의 정체가 `current` 일 때 아무 프로세스에도 요청을 보내지 않고 기록을 지운다."""
        self.setUp()
        ctl = self.controller()
        self.app_info = record
        self.write_app_json()
        pid = record.get("pid")
        if current is not None:
            self.ids[pid] = current
        ctl.shutdown()
        self.assertEqual((self.closed, self.killed_procs), ([], []), label)
        self.assertEqual(self.killed, [], label)
        self.assertFalse(self.p.app_info_file.exists(), f"{label}: 낡은 기록은 지운다")
        self.assertTrue(any("건드리지 않고" in e for e in self.events if e.startswith("say:")), label)

    def test_stale_app_json_with_a_reused_pid_is_left_alone(self):
        """충돌로 남은 낡은 `app.json` 의 pid 를 다른 프로그램이 재사용했다면(실행 파일 이름이 같은 `python.exe` 라도) 닫기 요청도 종료도 보내지 않는다."""
        same_exe_later = {"created": self.WIN_ID["created"] + 10 ** 9, "exe": self.WIN_ID["exe"]}
        same_time_other_exe = {"created": self.WIN_ID["created"], "exe": "c:\\other\\pythonw.exe"}
        cases = [
            ("생성 시각이 다르다(같은 경로)", self.record(), same_exe_later),
            ("경로가 다르다(같은 시각)", self.record(), same_time_other_exe),
            ("그 pid 의 프로세스가 없다", self.record(), None),
            ("기록에 정체가 없다(구형 기록)", {"schema": 1, "pid": 777, "backend": "webview"}, dict(self.WIN_ID)),
            ("created 가 문자열", self.record(created="133000000000000777"), dict(self.WIN_ID)),
            ("created 가 0 이하", self.record(created=0), {"created": 0, "exe": self.WIN_ID["exe"]}),
            ("created 가 참/거짓", self.record(created=True), {"created": 1, "exe": self.WIN_ID["exe"]}),
            ("created 가 NaN", self.record(created=float("nan")), dict(self.WIN_ID)),
            ("exe 가 빈 문자열", self.record(exe=""), {"created": self.WIN_ID["created"], "exe": ""}),
            ("exe 가 숫자", self.record(exe=5), dict(self.WIN_ID)),
        ]
        for label, rec, cur in cases:
            self.assert_untouched(rec, cur, label)

    def test_app_json_of_the_default_browser_is_not_a_window_process(self):
        self.app_info = self.record(backend="browser")
        self.ids[777] = dict(self.WIN_ID)
        self.controller().shutdown()
        self.assertEqual((self.closed, self.killed_procs), ([], []))

    def test_every_forced_end_goes_through_a_checked_identity(self):
        """`taskkill`·`kill_tree`·`kill_process`·`terminate`·`kill` 이 들어 있는 호출 자리를 모두 센다: 우리가 띄워 핸들을 쥔 창 프로세스(Popen)와,
        정체를 확인한 뒤의 `close_windows`·`stop_service` 말고는 없다."""
        src = (HERE / "wask" / "tray_app.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        owners = {}
        for fn in ast.walk(tree):
            if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for n in ast.walk(fn):
                    if isinstance(n, ast.Call):
                        name = n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", "")
                        if name in ("kill_tree", "kill_process", "terminate", "kill", "close_politely"):
                            owners.setdefault(name, set()).add(fn.name)
        self.assertEqual(owners.get("kill_tree"), {"stop_service"})
        self.assertEqual(owners.get("kill_process"), {"close_windows"})
        self.assertEqual(owners.get("close_politely"), {"close_windows"})
        self.assertEqual(owners.get("terminate"), {"close_windows"})
        self.assertEqual(owners.get("kill"), {"close_windows"})
        # `taskkill` 호출(인자 목록의 "taskkill")이 있는 모듈은 tray_app 하나다
        self.assertEqual([m.name for m in (HERE / "wask").glob("*.py") if '"taskkill"' in m.read_text(encoding="utf-8")], ["tray_app.py"])

    def test_service_is_not_killed_when_its_identity_changed_since_the_stop_request(self):
        """종료 요청에 응하지 않는 사이 서비스가 끝나고 그 pid 를 다른 프로그램이 받았다면 강제로 끝내지 않는다."""
        ctl = self.controller()
        self.service_obeys_stop = False
        calls = {"n": 0}

        def ident(pid):
            calls["n"] += 1
            return self.ids.get(pid) if calls["n"] == 1 else {"created": 1, "exe": "c:\\other\\python.exe"}
        ctl.d.identity = ident
        ctl.shutdown()
        self.assertEqual(self.killed, [])
        self.assertTrue(any("정체를 확인하지 못해" in e for e in self.events))
        self.assertEqual(ctl.tray.events, ["tray.stop"])

    def test_service_is_not_killed_when_its_identity_cannot_be_read(self):
        ctl = self.controller()
        self.service_obeys_stop = False
        self.ids.clear()
        ctl.shutdown()
        self.assertEqual(self.killed, [])
        self.assertEqual(ctl.tray.events, ["tray.stop"])

    def test_request_exit_runs_the_cleanup_once_in_a_thread(self):
        ctl = self.controller()
        ctl.request_exit()
        ctl.request_exit()
        self.assertTrue(ctl.done.wait(5))
        self.assertEqual(ctl.tray.events.count("tray.stop"), 1)
        self.assertEqual(self.controls, [("stop", 55.5)])

    def test_unwritable_control_file_goes_straight_to_the_forced_end_and_still_removes_the_tray(self):
        ctl = self.controller()
        ctl.d.send_control = mock.Mock(side_effect=OSError("쓸 수 없음"))
        ctl.shutdown()
        self.assertEqual(self.killed, [4242])
        self.assertLess(self.now[0], tray_app.SERVICE_STOP_WAIT_S)               # 응답을 기다리지 않는다
        self.assertEqual(ctl.tray.events, ["tray.stop"])
        self.assertTrue(ctl.done.is_set())

    def test_unexpected_error_in_the_cleanup_still_removes_the_tray(self):
        ctl = self.controller()
        ctl.close_windows = mock.Mock(side_effect=RuntimeError("뜻밖"))
        with self.assertRaises(RuntimeError):
            ctl.shutdown()
        self.assertEqual(ctl.tray.events, ["tray.stop"])
        self.assertTrue(ctl.done.is_set())


# ---------------------------------------------------------------- 진입(run)
class RunTest(Rig):
    def run_it(self, tray_cls=FakeTray, **over):
        made = []

        def make(*a, **k):
            t = tray_cls(*a, **k)
            made.append(t)
            return t
        lock = mock.Mock()
        d = self.deps(acquire=lambda: lock, make_tray=make, **over)
        return d, made, lock

    def test_normal_run_starts_the_service_shows_the_tray_and_ends_on_exit(self):
        class Clicker(FakeTray):
            def run(self, on_ready=None):
                self.ran.set()
                if on_ready:
                    on_ready(self)
                self.click("종료")
                self.stopped.wait(15)
        d, made, lock = self.run_it(Clicker)
        waits = []
        d.ensure_service = lambda w: waits.append(w) or self.info
        rc = tray_app.run(self.p, forward=["--data-dir", "D"], wait_s=12, deps=d)
        self.assertEqual(waits, [12])
        self.assertEqual(rc, 0)
        lock.release.assert_called_once()
        self.assertEqual(len(self.spawned), 1)                 # 첫 창 하나
        self.assertTrue(made[0].notes)                         # 첫 실행 안내
        self.assertEqual(self.controls, [("stop", 55.5)])
        self.assertIn("tray.stop", made[0].events)
        self.assertEqual(made[0].name, "WowAskService-dev")
        self.assertTrue(made[0].title.startswith("와스크 (dev)"))

    def test_tray_title_per_variant(self):
        self.assertEqual(tray_app.title_for("prod"), "와스크")
        self.assertEqual(tray_app.title_for("dev"), "와스크 (dev)")
        self.assertEqual(tray_app.title_for("zzz"), "와스크")

    def test_service_failure_is_reported_and_the_lock_is_released(self):
        def boom(wait):
            raise tray_app.ServiceUnavailable("서비스를 못 띄웠습니다")
        d, made, lock = self.run_it(ensure_service=boom)
        msgs = []
        rc = tray_app.run(self.p, deps=d, notify=lambda t, x: msgs.append((t, x)))
        self.assertEqual(rc, 1)
        self.assertEqual(msgs, [("와스크 (dev)", "서비스를 못 띄웠습니다")])
        lock.release.assert_called_once()
        self.assertEqual(made, [])

    def test_second_instance_opens_only_the_window_and_makes_no_tray(self):
        calls = []
        d = self.deps(acquire=lambda: None, run_window=lambda: calls.append("window") or 0,
                      ensure_service=lambda w: calls.append("service"), make_tray=lambda *a, **k: calls.append("tray"))
        self.assertEqual(tray_app.run(self.p, deps=d), 0)
        self.assertEqual(calls, ["window"])

    def test_without_pystray_the_window_opens_without_a_tray_and_the_lock_is_released_first(self):
        order = []
        lock = mock.Mock()
        lock.release.side_effect = lambda: order.append("release")

        class NoTray(FakeTray):
            def run(self, on_ready=None):
                raise tray.TrayUnavailable("pystray 를 불러오지 못했습니다")
        d = self.deps(acquire=lambda: lock, make_tray=NoTray, run_window=lambda: order.append("window") or 0)
        rc = tray_app.run(self.p, deps=d)
        self.assertEqual(rc, 0)
        self.assertEqual(order, ["release", "window"])         # 창 프로세스가 아닌 이 프로세스가 창이다. 트레이 뮤텍스는 먼저 놓는다
        self.assertTrue(any("트레이를 쓸 수 없어 창만 엽니다" in e for e in self.events))
        self.assertEqual(self.spawned, [])
        self.assertEqual(lock.release.call_count, 1)

    def test_mutex_name_is_the_window_name_with_a_tray_prefix(self):
        import wask.app_lock as app_lock
        w = app_lock.mutex_name(self.p)
        t = tray_app.tray_mutex_name(w)
        self.assertTrue(t.startswith("Local\\wask-tray-dev-"), t)
        self.assertEqual(t.split("-")[-1], w.split("-")[-1])
        other = tray_app.tray_mutex_name(app_lock.mutex_name(self.paths("dev", "other")))
        self.assertNotEqual(t, other)
        self.assertNotEqual(tray_app.tray_mutex_name(app_lock.mutex_name(self.paths("prod"))), t)


# ---------------------------------------------------------------- 진입점(cli)
class CliTrayTest(TmpCase):
    def test_default_is_the_tray_and_window_only_is_the_old_window_flow(self):
        import wask.app as app
        got = {}
        with mock.patch.object(tray_app, "run", lambda paths, **kw: got.update(kw, paths=paths) or 0), \
                mock.patch.object(app, "run", lambda *a, **kw: self.fail("창 흐름이 불렸다")):
            rc = cli.main(["app", "--data-dir", str(self.td / "d"), "--variant", "dev", "--backend", "edge", "--wait", "9", "--", "--fake"])
        self.assertEqual(rc, 0)
        self.assertEqual((got["forward"], got["serve_args"], got["backend"], got["wait_s"]),
                         (["--data-dir", str(self.td / "d"), "--variant", "dev"], ["--fake"], "edge", 9.0))
        self.assertIsInstance(got["deps"], tray_app.Deps)
        seen = {}
        with mock.patch.object(tray_app, "run", lambda *a, **kw: self.fail("트레이가 불렸다")), \
                mock.patch.object(app, "run", lambda paths, **kw: seen.update(kw) or 0):
            cli.main(["app", "--window-only", "--data-dir", str(self.td / "d"), "--open-path", "/?view=providers"])
            self.assertEqual(seen["open_path"], "/?view=providers")
            seen.clear()
            cli.main(["app", "--no-window", "--data-dir", str(self.td / "d")])
            self.assertTrue(seen["no_window"])

    def test_gui_launch_uses_the_tray_with_the_message_box_for_errors(self):
        import wask.app as app
        got = {}
        with mock.patch.object(tray_app, "run", lambda paths, **kw: got.update(kw) or 0):
            cli.main(["app", "--data-dir", str(self.td / "d")], gui=True)
        self.assertEqual(got["notify"], app.show_error)

    def test_deps_acquire_uses_a_tray_mutex_and_ensure_wraps_service_errors(self):
        import wask.app as app
        import wask.app_lock as app_lock
        got = {}
        with mock.patch.object(tray_app, "run", lambda paths, **kw: got.update(kw, paths=paths) or 0):
            cli.main(["app", "--data-dir", str(self.td / "d")])
        names = []
        with mock.patch.object(app_lock.AppLock, "acquire", lambda name, api=None: names.append(name) or "lock"):
            self.assertEqual(got["deps"].acquire(), "lock")
        self.assertTrue(names[0].startswith("Local\\wask-tray-"), names)
        with mock.patch.object(app, "ensure_service", side_effect=app.ServiceError("안 뜸")):
            with self.assertRaises(tray_app.ServiceUnavailable) as cm:
                got["deps"].ensure_service(5)
        self.assertEqual(str(cm.exception), "안 뜸")

    def test_window_process_command_parses_with_the_real_parser(self):
        """트레이가 만드는 창 프로세스 명령의 인자를 실제 인자 해석기가 받아들인다(옵션 이름이 어긋나면 창이 안 뜬다)."""
        p = wp.Paths.dev(None, self.td / "d", variant="dev")
        ctl = tray_app.Controller(p, tray_app.Deps(acquire=None, ensure_service=None, run_window=None, open_log=None, read_app_info=None),
                                  forward=["--data-dir", str(self.td / "d"), "--variant", "dev"], serve_args=["--fake", "--dashboard-port", "0"],
                                  backend="auto", wait_s=60)
        args = ctl.window_command("/?view=providers")[5:]
        a = cli.build_parser().parse_args(["app", *args])
        self.assertTrue(a.window_only)
        self.assertEqual((a.open_path, a.backend, a.wait, a.variant), ("/?view=providers", "auto", 60.0, "dev"))
        self.assertEqual(a.service_args[:1], ["--"])
        self.assertEqual(a.service_args[1:], ["--fake", "--dashboard-port", "0"])




class NoticeTextTest(Rig):
    """풍선 알림과 메시지 상자에는 고정 문구만 쓴다: 예외 문자열(경로와 사용자 이름이 든 OSError)은 로그에만 남긴다."""
    SECRET = r"C:\\Users\\someone\\AppData\\Local\\wask\\logs"

    def ctl_with(self, **over):
        ctl = tray_app.Controller(self.p, self.deps(**over), forward=["--data-dir", "D"])
        ctl.tray = FakeTray(items=ctl.items())
        return ctl

    def test_open_logs_failure_balloon_has_no_exception_text(self):
        def boom(_p):
            raise OSError(2, f"찾을 수 없음: {self.SECRET}")
        ctl = self.ctl_with(open_folder=boom)
        ctl.open_logs()
        self.assertEqual(ctl.tray.notes, [("로그 폴더를 열지 못했습니다.", ctl.title)])
        self.assertTrue(any(self.SECRET in e for e in self.events if e.startswith("say:")), "상세는 로그에 남는다")

    def test_spawn_failure_message_box_has_no_exception_text(self):
        ctl = self.ctl_with(spawn=mock.Mock(side_effect=OSError(5, f"접근 거부: {self.SECRET}")))
        ctl.open_window()
        errs = [e for e in self.events if e.startswith("error:")]
        self.assertEqual(errs, ["error:창을 열지 못했습니다. 자세한 내용은 로그 폴더의 tray.log 에 있습니다."])
        self.assertFalse(any(self.SECRET in e for e in errs))
        self.assertTrue(any(self.SECRET in e for e in self.events if e.startswith("say:")))

    def test_log_open_failure_message_box_has_no_exception_text(self):
        ctl = self.ctl_with(open_log=mock.Mock(side_effect=OSError(13, f"권한 없음: {self.SECRET}")))
        ctl.open_window()
        errs = [e for e in self.events if e.startswith("error:")]
        self.assertEqual(len(errs), 1)
        self.assertNotIn(self.SECRET, errs[0])
        self.assertNotIn("OSError", errs[0])

    def test_no_notice_in_the_tray_modules_formats_an_exception(self):
        """알림·메시지 상자 호출(`_balloon`, `notify_error`, `notify`)의 인자에 예외 변수를 끼우는 f-문자열이 없다."""
        tree = ast.parse((HERE / "wask" / "tray_app.py").read_text(encoding="utf-8"))
        bad = []
        for fn in ast.walk(tree):
            # ServiceUnavailable 은 앱이 만든 정리된 문구(원인과 로그 위치)라 그대로 보여 준다. 그 밖의 예외(OSError 등)는 문구에 넣지 않는다
            if isinstance(fn, ast.ExceptHandler) and fn.name and not (isinstance(fn.type, ast.Name) and fn.type.id == "ServiceUnavailable"):
                for call in ast.walk(fn):
                    if isinstance(call, ast.Call):
                        name = call.func.attr if isinstance(call.func, ast.Attribute) else getattr(call.func, "id", "")
                        if name in ("_balloon", "notify_error", "notify"):
                            for sub in ast.walk(call):
                                if isinstance(sub, ast.Name) and sub.id == fn.name:
                                    bad.append(call.lineno)
        self.assertEqual(bad, [])


class GuardTest(TmpCase):
    def test_guard_records_every_way_to_reach_the_users_screen(self):
        import webbrowser
        import wask.app as app
        app.show_error("제목", "내용")
        os.startfile(self.td)
        webbrowser.open("http://127.0.0.1:1/")
        import pystray
        for make in (lambda: pystray.Icon("n"), lambda: pystray.Menu(), lambda: pystray.MenuItem("a", None)):
            with self.assertRaises(RuntimeError):
                make()
        self.assertEqual([t[0] for t in TOUCHED], ["메시지 상자", "탐색기", "브라우저", "진짜 트레이 아이콘", "진짜 트레이 메뉴", "진짜 트레이 메뉴 항목"])
        TOUCHED.clear()                                     # 이 시험은 일부러 닿았으므로 기록을 비운다

    def test_the_default_open_folder_goes_through_the_host_and_is_recorded(self):
        tray_app.open_folder(self.td)
        self.assertEqual(TOUCHED, [("탐색기", str(self.td))])
        TOUCHED.clear()                                     # 이 시험은 일부러 닿았으므로 기록을 비운다

    def test_the_detached_service_spawn_stays_blocked_unless_a_test_allows_it(self):
        import wask.app as app
        with self.assertRaises(AssertionError):
            app.spawn_service(self.paths())

    def test_a_test_that_touches_the_screen_fails_at_the_end(self):
        """가드가 실제로 시험을 실패시킨다(끝 단계의 확인이 살아 있다): 화면에 닿는 시험을 따로 돌려 실패하는지 본다."""
        import io
        import wask.app as app

        class Inner(TmpCase):
            def test_touches(self_):
                app.show_error("제목", "내용")
        result = unittest.TextTestRunner(stream=io.StringIO(), verbosity=0).run(unittest.TestSuite([Inner("test_touches")]))
        self.assertFalse(result.wasSuccessful())
        self.assertEqual(len(result.failures), 1)
        self.assertIn("시험이 사용자 화면에 닿으려 했다", result.failures[0][1])
        self.assertEqual(TOUCHED, [])

    def test_the_real_tray_wrapper_with_the_guard_module_never_shows_anything(self):
        """감시 모듈이 `sys.modules` 에 있으면 `tray.Tray.run` 은 TrayUnavailable 로 끝나고 진짜 아이콘 시도는 기록된다(기록이 있으면 시험이 실패한다)."""
        t = tray.Tray("n", "제목", None, [tray.Item("열기", lambda: None)], imaging=fake_imaging())
        with self.assertRaises(tray.TrayUnavailable):
            t.run()
        self.assertTrue(TOUCHED)
        TOUCHED.clear()



class TaskkillArgumentsTest(unittest.TestCase):
    """`taskkill` 인자를 그대로 단언한다: 창에는 `/T` 가 없고(자식 트리를 건드리지 않음), 서비스 종료만 `/T` 를 쓴다."""

    def test_exact_arguments_and_hidden_window(self):
        calls = []

        def run(args, **kw):
            calls.append((args, kw))
        tray_app.close_politely(7, run=run, host=WIN_HOST)
        tray_app.kill_process(8, run=run, host=WIN_HOST)
        tray_app.kill_tree(9, run=run, host=WIN_HOST)
        self.assertEqual([c[0] for c in calls], [["taskkill", "/PID", "7"], ["taskkill", "/PID", "8", "/F"], ["taskkill", "/PID", "9", "/F", "/T"]])
        for _, kw in calls:
            self.assertEqual(kw["creationflags"], tray_app.CREATE_NO_WINDOW)
            self.assertEqual(kw["stdin"], subprocess.DEVNULL)

    def test_darwin_has_no_taskkill_and_nothing_raises(self):
        """macOS 에는 taskkill 이 없다(FileNotFoundError). 생성 플래그 없이 부르고(있으면 ValueError), 실패는 삼켜 종료 순서가 이어진다."""
        calls = []

        def run(args, **kw):
            calls.append(kw)
            raise FileNotFoundError(2, "taskkill")
        tray_app.close_politely(7, run=run, host=MAC_HOST)
        tray_app.kill_process(8, run=run, host=MAC_HOST)
        tray_app.kill_tree(9, run=run, host=MAC_HOST)
        self.assertEqual(len(calls), 3)
        self.assertFalse([kw for kw in calls if "creationflags" in kw])

    def test_only_the_service_kill_uses_the_tree_flag(self):
        src = (HERE / "wask" / "tray_app.py").read_text(encoding="utf-8")
        self.assertEqual(src.count('"/T"'), 1)


class HostileStateFilesTest(TmpCase):
    """서비스 상태 파일과 `/api/state` 응답: 64KB(또는 1MB) 이하의 깊은 중첩은 RecursionError 경로로, 상한을 넘는 응답은 상한 경로로 간다."""

    def test_service_info_read_and_remove_survive_deep_nesting(self):
        import wask.service_info as service_info
        import wask.single_instance as single_instance
        p = self.paths()
        path = service_info.info_path(p)
        path.parent.mkdir(parents=True, exist_ok=True)
        for body in ("[" * 30000, '{"a":' * 10000):
            path.write_text(body, encoding="utf-8")
            with mock.patch.object(single_instance, "held_by", lambda lock: {"started": 5.0}):
                self.assertIsNone(service_info.read(p), body[:12])
            service_info.remove(p, started=5.0)                     # 예외 없이 끝난다(파일은 남는다)
            self.assertTrue(path.exists())

    def serve(self, body: bytes):
        import http.server
        import threading

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self_):
                self_.send_response(200)
                self_.send_header("Content-Length", str(len(body)))
                self_.end_headers()
                try:
                    self_.wfile.write(body)
                except OSError:
                    pass

            def log_message(self_, *a):
                pass
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        return f"http://127.0.0.1:{srv.server_address[1]}/api/state"

    def test_fetch_state_deep_nesting_and_the_size_cap(self):
        self.assertEqual(tray_app.fetch_state(self.serve(b'{"paused": true}')), {"paused": True})
        self.assertIsNone(tray_app.fetch_state(self.serve(b"[" * 30000)))                       # 1MB 이하라 파싱까지 간다(RecursionError)
        self.assertIsNone(tray_app.fetch_state(self.serve(b"[1]")))                             # dict 아님
        big = json.dumps({"pad": "x" * (tray_app.STATE_MAX_BYTES + 100)}).encode("utf-8")        # 정상 JSON 이지만 상한을 넘는다
        self.assertIsNone(tray_app.fetch_state(self.serve(big)))

# ---------------------------------------------------------------- 프로세스 정체(pid 재사용 방지)
@unittest.skipUnless(WIN, "Windows")
class ProcIdentityTest(TmpCase):
    def spawn(self):
        proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)
        self.addCleanup(lambda: (proc.kill(), proc.wait()))
        return proc

    def test_identity_of_a_live_process_has_a_creation_time_and_a_full_path(self):
        proc = self.spawn()
        ident = proc_identity.identity(proc.pid)
        self.assertIsInstance(ident["created"], int)
        self.assertGreater(ident["created"], 0)
        self.assertEqual(os.path.basename(ident["exe"]), os.path.basename(sys.executable).lower())
        self.assertEqual(ident["exe"], ident["exe"].lower())
        self.assertTrue(os.path.isabs(ident["exe"]))
        self.assertEqual(proc_identity.identity(proc.pid), ident)                 # 같은 프로세스는 같다
        self.assertTrue(proc_identity.same(ident, proc_identity.identity(proc.pid)))

    def test_identity_is_none_for_an_ended_or_invalid_pid(self):
        proc = self.spawn()
        pid = proc.pid
        proc.kill()
        proc.wait()
        self.assertIsNone(proc_identity.identity(pid))
        for bad in (0, -1, None, True, "12", 1.5):
            self.assertIsNone(proc_identity.identity(bad))

    def test_two_processes_differ(self):
        a, b = self.spawn(), self.spawn()
        self.assertNotEqual(proc_identity.identity(a.pid), proc_identity.identity(b.pid))

    def test_same_requires_both_fields_exactly(self):
        cur = {"created": 5, "exe": "c:\\a\\b.exe"}
        self.assertTrue(proc_identity.same(dict(cur), cur))
        self.assertTrue(proc_identity.same({**cur, "pid": 1, "x": 2}, cur))                # 다른 키는 상관없다
        for rec in ({"created": 6, "exe": cur["exe"]}, {"created": 5, "exe": "c:\\a\\c.exe"}, {"exe": cur["exe"]}, {"created": 5}, {},
                    {"created": "5", "exe": cur["exe"]}, {"created": 5.0, "exe": cur["exe"]}, {"created": True, "exe": cur["exe"]},
                    {"created": 5, "exe": ""}, {"created": 0, "exe": cur["exe"]}, None, "x", []):
            self.assertFalse(proc_identity.same(rec, cur), rec)
        self.assertFalse(proc_identity.same(dict(cur), None))
        self.assertFalse(proc_identity.same(dict(cur), {}))

    def test_window_info_records_the_identity_of_its_own_process(self):
        import wask.app_lock as app_lock
        path = self.td / "app.json"
        app_lock.write_info(path, os.getpid(), "webview", "http://127.0.0.1:1/")
        info = app_lock.read_info(path)
        self.assertTrue(proc_identity.same(info, proc_identity.identity(os.getpid())))
        app_lock.write_info(path, 0x7FFFFFF0, "webview", None)                      # 없는 pid 는 정체 없이 적는다
        info = app_lock.read_info(path)
        self.assertNotIn("created", info)
        self.assertFalse(proc_identity.same(info, {"created": 1, "exe": "x"}))

    def test_hostile_window_info_is_read_as_none(self):
        import wask.app_lock as app_lock
        path = self.td / "app.json"
        for body in ("[" * 200000, "[" * 30000, '{"a":' * 10000, "x" * (app_lock.INFO_MAX_BYTES + 5), "not json", "[]", '{"schema": 1, "pid": "7"}'):
            path.write_text(body, encoding="utf-8")
            self.assertIsNone(app_lock.read_info(path), body[:20])


@unittest.skipUnless(WIN, "Windows")
class StalePidProcessTest(Rig):
    """검수자의 재현: 낡은 `app.json` 의 pid 를 다른(사용자의) `python.exe` 가 쓰고 있어도 `종료` 가 그 프로세스를 끝내지 않는다. 실제 프로세스와 실제 `taskkill` 이다."""

    def real_deps(self, ctl):
        ctl.d.close_politely = tray_app.close_politely
        ctl.d.kill_process = tray_app.kill_process
        ctl.d.identity = proc_identity.identity

    def bystander(self):
        proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)
        self.addCleanup(lambda: (proc.kill(), proc.wait()))
        return proc

    def test_a_bystander_python_with_the_recorded_pid_but_another_creation_time_survives_exit(self):
        proc = self.bystander()
        ident = proc_identity.identity(proc.pid)
        self.app_info = {"schema": 1, "pid": proc.pid, "backend": "webview", "created": ident["created"] - 10 ** 7, "exe": ident["exe"]}
        ctl = self.controller()
        self.real_deps(ctl)
        ctl.shutdown()
        self.assertIsNone(proc.poll(), "남의 python.exe 가 종료됐다")
        self.assertIsNotNone(proc_identity.identity(proc.pid))

    def test_a_bystander_with_an_old_record_without_identity_survives_exit(self):
        proc = self.bystander()
        self.app_info = {"schema": 1, "pid": proc.pid, "backend": "edge"}
        ctl = self.controller()
        self.real_deps(ctl)
        ctl.shutdown()
        self.assertIsNone(proc.poll())

    def test_the_recorded_window_process_itself_is_ended_when_it_ignores_the_close_request(self):
        proc = self.bystander()
        self.app_info = {"schema": 1, "pid": proc.pid, "backend": "webview", **proc_identity.identity(proc.pid)}
        ctl = self.controller()
        self.real_deps(ctl)
        ctl.shutdown()
        deadline = time.time() + 10
        while proc.poll() is None and time.time() < deadline:
            time.sleep(0.1)
        self.assertIsNotNone(proc.poll(), "기록과 같은 창 프로세스가 남았다")


# ---------------------------------------------------------------- 지연 import와 경계
def run_py(code: str, *args, cwd=None, extra_env=None):
    env = {**os.environ, "PYTHONPATH": str(HERE), "PYTHONUTF8": "1", **(extra_env or {})}
    return subprocess.run([sys.executable, "-X", "utf8", "-c", code, *args], capture_output=True, text=True, encoding="utf-8", env=env,
                          cwd=cwd, timeout=120)


class LazyImportTest(TmpCase):
    def test_other_commands_work_without_pystray_and_pillow(self):
        code = ("import sys; sys.modules['pystray'] = None; sys.modules['PIL'] = None; import wask.cli as c; rc = c.main(sys.argv[1:]); "
                "print('tray-libs:', [m for m in ('pystray', 'PIL') if getattr(sys.modules.get(m), '__file__', None)]); sys.exit(rc)")
        r = run_py(code, "--version")
        self.assertEqual(r.returncode, 0, r.stderr)
        r = run_py(code, "doctor", "--data-dir", str(self.td / "d"), "--game-root", str(self.td / "game"), "--json", cwd=str(self.td))
        self.assertIn(r.returncode, (0, 1), r.stderr)
        self.assertIn("tray-libs: []", r.stdout)
        self.assertNotIn("Traceback", r.stderr)

    def test_importing_the_tray_modules_does_not_import_the_libraries(self):
        r = run_py("import sys; import wask.tray, wask.tray_app, wask.cli; print('pystray' in sys.modules or 'PIL' in sys.modules)")
        self.assertEqual(r.stdout.strip(), "False", r.stderr)

    def test_serve_path_does_not_import_the_tray(self):
        """서비스 실행 경로(cli → service)는 트레이 모듈과 그 라이브러리, 창·뮤텍스·분리 실행 모듈을 부르지 않는다(감사 위반 0건의 전제)."""
        r = run_py("import sys; import wask.cli, wask.service; "
                   "print(sorted(m for m in sys.modules if m in ('wask.tray', 'wask.tray_app', 'pystray', 'PIL', 'wask.app', 'wask.app_lock', 'wask.app_window', 'wask.proc_identity')))")
        self.assertEqual(r.stdout.strip(), "[]", r.stderr)

    def test_import_graph_of_the_tray_modules(self):
        def imports(path):
            out = set()
            for n in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(n, ast.Import):
                    out |= {a.name for a in n.names}
                elif isinstance(n, ast.ImportFrom) and n.module:
                    out |= {n.module} | {f"{n.module}.{a.name}" for a in n.names}
            return out
        users = {"wask.tray": set(), "wask.tray_app": set(), "pystray": set(), "PIL": set()}
        for f in (HERE / "wask").glob("*.py"):
            mods = imports(f)
            for name in users:
                if name in mods or any(m.startswith(name + ".") for m in mods):
                    users[name].add(f.stem)
        self.assertEqual(users["wask.tray"], {"tray_app"})              # 트레이 모듈은 tray_app 만 부른다
        self.assertEqual(users["wask.tray_app"], {"cli"})               # tray_app 은 명령 진입점만 부른다
        self.assertEqual(users["pystray"], {"tray"})                    # R24: pystray 를 쓰는 곳은 한 모듈이다
        # Pillow 는 함수 안의 import 까지 센다: 트레이 쪽에서는 tray 한 모듈이고, 그 밖에 아이콘 BLP 변환(iconstore, 없으면 순수 파이썬 디코더)이 쓴다
        self.assertEqual(users["PIL"], {"tray", "iconstore"})
        shell = {"wask.app", "wask.app_lock", "wask.app_window", "wask.webview2", "wask.window_state", "wask.file_log"}
        self.assertEqual(imports(HERE / "wask" / "tray_app.py") & shell, set())     # 조립은 cli 가 한다(셸 모듈을 직접 부르지 않는다)
        self.assertEqual(imports(HERE / "wask" / "tray.py") & shell, set())
        tree = ast.parse((HERE / "wask" / "tray.py").read_text(encoding="utf-8"))

        def outside_functions(node):
            for child in ast.iter_child_nodes(node):
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
                    continue
                yield child
                yield from outside_functions(child)
        offenders = [n.lineno for n in outside_functions(tree)
                     if (isinstance(n, ast.Import) and any(a.name.split(".")[0] in ("pystray", "PIL") for a in n.names))
                     or (isinstance(n, ast.ImportFrom) and (n.module or "").split(".")[0] in ("pystray", "PIL"))]
        self.assertEqual(offenders, [], "pystray·Pillow 는 함수 안에서만 import 한다(지연 import, try 로 감싼 최상위 import 도 안 된다)")

    def test_importing_the_tray_module_does_not_load_the_libraries(self):
        r = run_py("import sys; import wask.tray; "
                   "print(sorted(m for m in sys.modules if m.split('.')[0] in ('pystray', 'PIL')))")
        self.assertEqual(r.stdout.strip(), "[]", r.stderr)

    def test_new_modules_are_classified_for_the_answer_cache_epoch(self):
        for m in ("wask/service_control.py", "wask/tray.py", "wask/tray_app.py"):
            self.assertIn(m, sv.EPOCH_EXCLUDED)
            self.assertNotIn(m, sv.EPOCH_FILES)


class PackagingTest(unittest.TestCase):
    def setUp(self):
        self.cfg = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))

    def test_dependency_and_license_files(self):
        proj = self.cfg["project"]
        self.assertIn("pystray>=0.19.5; sys_platform == 'win32' or sys_platform == 'darwin'", proj["dependencies"])
        self.assertIn("LICENSE-LGPL-3.0", proj["license-files"])
        self.assertIn("LICENSE-LGPL-3.0", self.cfg["tool"]["hatch"]["build"]["targets"]["sdist"]["only-include"])

    def test_lgpl_text_is_the_official_one(self):
        t = (REPO / "LICENSE-LGPL-3.0").read_text(encoding="utf-8")
        self.assertIn("GNU LESSER GENERAL PUBLIC LICENSE", t)
        self.assertIn("Version 3, 29 June 2007", t)
        self.assertIn("0. Additional Definitions.", t)
        self.assertIn("4. Combined Works.", t)
        self.assertIn("5. Combined Libraries.", t)
        self.assertTrue(t.rstrip().endswith("permanent authorization for you to choose that version for the\nLibrary."))
        self.assertIn("GNU GENERAL PUBLIC LICENSE", (REPO / "LICENSE").read_text(encoding="utf-8"))      # GPL-3.0 사본은 따로 있다

    def test_notice_discloses_pystray_and_that_it_can_be_replaced(self):
        n = (REPO / "NOTICE.md").read_text(encoding="utf-8")
        self.assertIn("\n## 실행 의존성\n", n)
        sec = n.split("\n## 실행 의존성\n", 1)[1].split("\n## ", 1)[0]
        self.assertIn("트레이 아이콘은 pystray(LGPL-3.0)를 씁니다", sec)
        self.assertIn("LICENSE-LGPL-3.0", sec)
        self.assertIn("다른 버전으로 바꿀 수", sec)                    # 교체 가능성(LGPL 4d1)
        self.assertNotIn("동봉한다", sec.replace("동봉하지 않는다", ""))   # 와스크는 pystray 를 동봉하지 않는다


# ---------------------------------------------------------------- 프로세스 수준: 실제 분리 서비스와 `종료` 순서
@unittest.skipUnless(WIN, "Windows")
class TrayProcessTest(TmpCase):
    """`--fake` 서비스를 실제 분리 프로세스로 띄우고(트레이 코드가 쓰는 `app.ensure_service`), 가짜 트레이에서 `종료` 를 눌러
    서비스가 제어 파일로 끝나고 아무 프로세스도 남지 않는지 본다. 창 프로세스는 `python -c sleep` 로 대신한다(실제 창은 띄우지 않는다)."""

    def setUp(self):
        super().setUp()
        import wask.app as app
        patch = mock.patch.dict(app.spawn_service.__kwdefaults__, {"popen": subprocess.Popen})    # 이 시험만 `--fake` 서비스를 실제 분리 프로세스로 띄운다
        patch.start()
        self.addCleanup(patch.stop)
        self.data = self.td / "data"
        self.game = self.td / "game"
        (self.game / "Logs").mkdir(parents=True)
        self.pids = set()
        self.addCleanup(self.kill)
        self.p = wp.Paths.dev(None, self.data, variant="dev")
        self.fw = ["--data-dir", str(self.data), "--variant", "dev"]
        self.args = ["--fake", "--no-wowdb", "--no-local", "--no-collect", "--game-root", str(self.game), "--dashboard-port", "0",
                     "--max-seconds", "120"]

    def kill(self):
        for pid in self.pids:
            subprocess.run(["taskkill", "/PID", str(pid), "/F", "/T"], capture_output=True)

    @staticmethod
    def alive(pid):
        out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"], capture_output=True).stdout.decode("utf-8", "replace")
        return f'"{pid}"' in out

    def wait_gone(self, pid, seconds=20):
        deadline = time.time() + seconds
        while self.alive(pid) and time.time() < deadline:
            time.sleep(0.2)
        return not self.alive(pid)

    def deps(self, tray_cls, window_cmd=None):
        import wask.app as app
        import wask.file_log as file_log
        children = []

        def ensure(wait):
            try:
                return app.ensure_service(self.p, self.fw, self.args, wait_s=wait)
            except app.ServiceError as ex:
                raise tray_app.ServiceUnavailable(str(ex)) from ex

        def spawn(cmd, **kw):
            self.assertIsNotNone(window_cmd, "시험이 진짜 창 프로세스(pywebview 창)를 띄우려 했다")
            c = subprocess.Popen(window_cmd, **kw)
            self.pids.add(c.pid)
            children.append(c)
            return c
        d = tray_app.Deps(acquire=lambda: mock.Mock(), ensure_service=ensure, run_window=lambda: 0, open_log=file_log.open_log,
                          read_app_info=lambda p: None, say=file_log.say, notify_error=lambda t, x: TOUCHED.append(("메시지 상자", t, x)), make_tray=tray_cls, spawn=spawn)
        return d, children

    def test_exit_stops_the_detached_service_through_the_control_file_and_leaves_nothing(self):
        import wask.service_info as service_info
        seen = {}

        class Script(FakeTray):
            def run(self_, on_ready=None):
                seen["info"] = service_info.read(self.p)
                self_.click("종료")
                self_.stopped.wait(60)
        d, children = self.deps(Script)
        t0 = time.time()
        rc = tray_app.run(self.p, forward=self.fw, serve_args=self.args, wait_s=60, open_window=False, deps=d)
        info = seen["info"]
        self.assertTrue(info and info.get("pid"))
        self.pids.add(info["pid"])
        self.assertEqual(rc, 0)
        self.assertTrue(self.wait_gone(info["pid"]), "서비스 프로세스가 남았다")
        self.assertIsNone(service_info.read(self.p))
        self.assertFalse((self.data / "service.json").exists())
        ctl = json.loads(service_control.control_path(self.p).read_text(encoding="utf-8"))
        self.assertEqual((ctl["cmd"], ctl["started"]), ("stop", info["started"]))
        self.assertLess(time.time() - t0, 55)

    def test_exit_ends_a_window_process_that_ignores_the_close_request(self):
        import wask.service_info as service_info

        class Script(FakeTray):
            def run(self_, on_ready=None):
                self_.click("열기")
                self_.click("종료")
                self_.stopped.wait(60)
        d, children = self.deps(Script, window_cmd=[sys.executable, "-c", "import time; time.sleep(120)"])
        with mock.patch.object(tray_app, "WINDOW_CLOSE_WAIT_S", 1.0):
            rc = tray_app.run(self.p, forward=self.fw, serve_args=self.args, wait_s=60, open_window=False, deps=d)
        self.assertEqual(rc, 0)
        self.assertEqual(len(children), 1)
        self.assertIsNotNone(children[0].poll(), "창 프로세스가 남았다")
        self.assertIsNone(service_info.read(self.p))

    def test_running_service_is_reused_and_still_stopped_on_exit(self):
        import wask.app as app

        class Script(FakeTray):
            def run(self_, on_ready=None):
                self_.click("종료")
                self_.stopped.wait(60)
        d, children = self.deps(Script)
        info = app.ensure_service(self.p, self.fw, self.args, wait_s=60)
        self.pids.add(info["pid"])
        rc = tray_app.run(self.p, forward=self.fw, serve_args=self.args, wait_s=60, open_window=False, deps=d)
        self.assertEqual(rc, 0)
        self.assertEqual((self.p.log_dir / "service.log").read_text(encoding="utf-8", errors="replace").count("서비스를 시작합니다"), 1)
        self.assertTrue(self.wait_gone(info["pid"]))

    def test_pause_reaches_a_real_service_and_its_state_reports_it(self):
        import urllib.request
        import wask.service_info as service_info
        got = {}

        class Script(FakeTray):
            def run(self_, on_ready=None):
                self_.click("질문 처리 멈춤")
                info = service_info.read(self.p)
                deadline = time.time() + 15
                while time.time() < deadline:
                    with urllib.request.urlopen(info["url"] + "api/state", timeout=5) as r:
                        if json.loads(r.read().decode("utf-8")).get("paused"):
                            got["paused"] = True
                            break
                    time.sleep(0.2)
                self_.click("종료")
                self_.stopped.wait(60)
        d, children = self.deps(Script)
        rc = tray_app.run(self.p, forward=self.fw, serve_args=self.args, wait_s=60, open_window=False, deps=d)
        self.assertEqual(rc, 0)
        self.assertTrue(got.get("paused"), "서비스의 /api/state 가 paused 를 알리지 않았다")


if __name__ == "__main__":
    unittest.main()
