"""프로세스별 로그(docs/36c 10.3)의 시험: 추가 전용 열기와 동시 쓰기, 열 때 순환, 프로세스별 파일, 둘째 실행의 로그, 설치 로그, 경로·비밀 가리기.

진짜 메시지 상자, 창, 트레이, 서비스는 띄우지 않는다(`WASK_NO_DIALOG`, 임시 폴더, 가짜 `Deps`). 동시 쓰기는 작은 자식 프로세스(`python -c`)가 `file_log.open_log` 로
같은 파일에 쓰는 것으로 본다. 임시 폴더는 WASK_TEST_TMP 가 있으면 그 아래다.

python -X utf8 -m unittest test_log_split   (tools/wowf_ask 에서)
"""
import contextlib
import io
import os
import subprocess
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import wask.app as app  # noqa: E402
import wask.cli as cli  # noqa: E402
import wask.file_log as file_log  # noqa: E402
import wask.tray_app as tray_app  # noqa: E402
import wask.wask_paths as wp  # noqa: E402
from test_addon_link import Base as InstallBase  # noqa: E402
from test_app_shell import TmpCase  # noqa: E402

WIN = sys.platform == "win32"
LINE = "x" * 90

# 자식이 `open_log` 로 같은 파일에 `n` 줄을 쓴다. 줄 하나가 한 번의 쓰기라 줄 단위로 덮이는지만 본다.
WRITER = (
    "import sys; sys.path.insert(0, sys.argv[1])\n"
    "import wask.file_log as f\n"
    "fh = f.open_log(sys.argv[2], max_bytes=10**9)\n"
    "for i in range(int(sys.argv[4])):\n"
    "    fh.write('%s-%05d-' % (sys.argv[3], i) + 'x' * 90 + '\\n')\n"
    "fh.close()\n")
# 부모가 연 핸들을 `stdout` 으로 물려받은 자식의 출력(서비스와 창 프로세스가 쓰는 방식)
CHILD_STDOUT = (
    "import sys\n"
    "for i in range(int(sys.argv[2])):\n"
    "    sys.stdout.write('%s-%05d-' % (sys.argv[1], i) + 'x' * 90 + '\\n'); sys.stdout.flush()\n")


def intact_lines(text: str) -> "tuple[int, int]":
    """(온전한 줄 수, 깨진 줄 수). 온전한 줄은 `<태그>-<번호>-` 에 `x` 90개."""
    good = bad = 0
    for ln in text.split("\n"):
        if not ln:
            continue
        if ln.endswith(LINE) and ln.count("-") == 2:
            good += 1
        else:
            bad += 1
    return good, bad


def run_writers(path: Path, procs: int, n: int, code: str = WRITER) -> None:
    kids = [subprocess.Popen([sys.executable, "-X", "utf8", "-c", code, str(HERE), str(path), f"P{k}", str(n)]) for k in range(procs)]
    for k in kids:
        assert k.wait(timeout=120) == 0


# ---------------------------------------------------------------- 추가 전용 열기와 동시 쓰기
@unittest.skipUnless(WIN, "추가 전용 핸들은 Windows 에서만 쓴다(그 밖의 OS 는 내장 open 으로 물러난다)")
class ConcurrentAppendTest(TmpCase):
    PROCS, N = 6, 1200

    def test_processes_appending_to_one_file_lose_no_line(self):
        log = self.td / "logs" / "window.log"
        run_writers(log, self.PROCS, self.N)
        good, bad = intact_lines(log.read_text(encoding="utf-8"))
        self.assertEqual((good, bad), (self.PROCS * self.N, 0))

    def test_children_inheriting_the_handle_and_a_second_parent_handle_lose_no_line(self):
        """서비스 방식: 부모가 연 핸들을 자식이 `stdout` 으로 상속하고, 부모가 같은 파일을 별도 핸들로도 쓴다(시작 표시줄)."""
        log = self.td / "logs" / "service.log"
        fh = file_log.open_log(log)
        kids = [subprocess.Popen([sys.executable, "-X", "utf8", "-c", CHILD_STDOUT, f"C{k}", "1500"], stdout=fh, stderr=subprocess.STDOUT,
                                 stdin=subprocess.DEVNULL, close_fds=True) for k in range(4)]
        second = file_log.open_log(log)
        for i in range(1500):
            second.write(f"PP-{i:05d}-" + LINE + "\n")
        second.close()
        fh.close()
        for k in kids:
            self.assertEqual(k.wait(timeout=120), 0)
        good, bad = intact_lines(log.read_text(encoding="utf-8"))
        self.assertEqual((good, bad), (5 * 1500, 0))

    def test_the_builtin_append_mode_is_what_loses_lines(self):
        """이 설계의 전제: 내장 `open(경로, "a")` 로는 같은 시험에서 줄이 사라진다. 이 PC 에서 재현되지 않으면 건너뛴다(전제 확인용이라 시험의 통과 조건이 아니다)."""
        log = self.td / "builtin.log"
        code = WRITER.replace("f.open_log(sys.argv[2], max_bytes=10**9)", "open(sys.argv[2], 'a', encoding='utf-8', buffering=1)")
        run_writers(log, self.PROCS, self.N, code)
        good, _bad = intact_lines(log.read_text(encoding="utf-8"))
        if good == self.PROCS * self.N:
            self.skipTest("이 실행에서는 내장 추가 모드의 덮어쓰기가 재현되지 않았다")
        self.assertLess(good, self.PROCS * self.N)

    def test_the_log_can_be_read_while_a_writer_holds_it_open(self):
        log = self.td / "a.log"
        fh = file_log.open_log(log)
        fh.write("읽는 중에도\n")
        self.assertEqual(log.read_text(encoding="utf-8"), "읽는 중에도\n")
        self.assertEqual(file_log.meaningful_tail(log), ["읽는 중에도"])
        fh.close()

    def test_korean_text_and_replacement_of_unencodable_chars(self):
        log = self.td / "k.log"
        fh = file_log.open_log(log)
        fh.write("한글 로그\n\udcff깨진\n")                      # 짝 없는 서로게이트는 바꿔 쓴다(쓰다 죽지 않는다)
        fh.close()
        text = log.read_text(encoding="utf-8")
        self.assertIn("한글 로그", text)
        self.assertIn("깨진", text)


class OpenFailureTest(TmpCase):
    @unittest.skipUnless(WIN, "ctypes 로 여는 경로(`_open_append_only`)는 Windows 의 것이다: 그 밖의 OS 는 처음부터 내장 open 이다")
    def test_an_oserror_from_the_append_only_open_is_raised_not_swallowed_by_a_fallback(self):
        """`ctypes` 를 쓸 수 없을 때만 내장 open 으로 물러난다. 열기 자체의 오류(권한, 공유 위반)는 그대로 올라가 호출한 쪽이 처리한다(내장 open 으로 다시 시도하지 않는다)."""
        log = self.td / "a.log"
        fallback = mock.Mock(side_effect=AssertionError("내장 open 으로 물러나면 안 된다"))
        with mock.patch.object(file_log.sys, "platform", "win32"), \
                mock.patch.object(file_log, "_open_append_only", side_effect=PermissionError(13, "거부")), \
                mock.patch("builtins.open", fallback):
            with self.assertRaises(PermissionError):
                file_log.open_log(log)
        fallback.assert_not_called()

    @unittest.skipIf(WIN, "Windows 가 아닌 OS 는 `_open_append_only` 를 거치지 않고 내장 open 으로 연다")
    def test_outside_windows_the_builtin_open_is_used_and_its_oserror_is_raised(self):
        log = self.td / "a.log"
        append_only = mock.Mock(side_effect=AssertionError("Windows 전용 경로를 부르면 안 된다"))
        with mock.patch.object(file_log, "_open_append_only", append_only), mock.patch("builtins.open", side_effect=PermissionError(13, "거부")):
            with self.assertRaises(PermissionError):
                file_log.open_log(log)
        append_only.assert_not_called()

    @unittest.skipUnless(WIN, "ctypes 로 여는 경로는 Windows 의 것이다")
    def test_a_missing_ctypes_falls_back_to_the_builtin_open(self):
        log = self.td / "a.log"
        with mock.patch.object(file_log, "_open_append_only", side_effect=ImportError("ctypes 없음")):
            fh = file_log.open_log(log)
        fh.write("물러나도 쓴다\n")
        fh.close()
        self.assertIn("물러나도 쓴다", log.read_text(encoding="utf-8"))

    def test_a_directory_in_the_place_of_the_log_is_an_oserror_not_a_crash(self):
        bad = self.td / "isdir"
        bad.mkdir()
        with self.assertRaises(OSError):
            file_log.open_log(bad)

    def test_a_file_in_the_place_of_the_log_folder_is_an_oserror(self):
        (self.td / "f").write_text("x", encoding="utf-8")
        with self.assertRaises(OSError):
            file_log.open_log(self.td / "f" / "x.log")

    def test_a_failing_open_does_not_stop_the_stdio_replacement(self):
        """읽기 전용 폴더처럼 열 수 없으면 `os.devnull` 로 대신해 `print` 가 죽지 않는다."""
        with mock.patch.object(file_log, "open_log", side_effect=PermissionError("쓰기 거부")), \
                mock.patch.object(sys, "stdout", None), mock.patch.object(sys, "stderr", None):
            self.assertIn("stdout", file_log.ensure_stdio(self.td / "logs" / "tray.log"))
            print("버려진다")
            sys.stdout.close()

    def test_a_failing_tee_open_runs_the_block_without_a_record(self):
        out = io.StringIO()
        with mock.patch.object(file_log, "open_log", side_effect=PermissionError("쓰기 거부")), contextlib.redirect_stdout(out):
            with file_log.tee_stdio(self.td / "i.log", "wask install") as note:
                print("본문은 돈다")
                note("무시된다")
        self.assertEqual(out.getvalue(), "본문은 돈다\n")
        self.assertFalse((self.td / "i.log").exists())

    def test_a_failing_log_in_spawn_window_is_a_message_not_an_exception(self):
        p = wp.Paths.dev(None, self.td / "d", variant="dev")
        errs = []
        d = tray_app.Deps(acquire=None, ensure_service=None, run_window=None, read_app_info=None, say=lambda m: None,
                          open_log=mock.Mock(side_effect=PermissionError(13, "권한 없음")), notify_error=lambda t, x: errs.append(x),
                          spawn=mock.Mock(side_effect=AssertionError("로그를 못 열면 창 프로세스를 띄우지 않는다")))
        self.assertIsNone(tray_app.Controller(p, d).spawn_window())
        self.assertEqual(errs, ["창 프로세스의 로그를 열지 못했습니다. 로그 폴더의 권한을 확인하세요."])


# ---------------------------------------------------------------- 열 때 순환
class RotationTest(TmpCase):
    def test_the_default_cap_is_one_megabyte(self):
        self.assertEqual(file_log.MAX_BYTES, 1_000_000)

    def test_over_the_cap_moves_to_dot_one_and_starts_fresh(self):
        log = self.td / "a.log"
        log.write_text("o" * 50, encoding="utf-8")
        file_log.open_log(log, max_bytes=10).close()
        self.assertEqual(log.read_text(encoding="utf-8"), "")
        self.assertEqual((self.td / "a.log.1").read_text(encoding="utf-8"), "o" * 50)

    def test_exactly_at_the_cap_is_kept(self):
        log = self.td / "a.log"
        log.write_text("o" * 10, encoding="utf-8")
        file_log.open_log(log, max_bytes=10).close()
        self.assertEqual(log.read_text(encoding="utf-8"), "o" * 10)
        self.assertFalse((self.td / "a.log.1").exists())

    def test_only_one_generation_is_kept(self):
        log = self.td / "a.log"
        for gen in ("첫째", "둘째", "셋째"):
            log.write_text(gen * 20, encoding="utf-8")
            file_log.open_log(log, max_bytes=10).close()
        self.assertEqual((self.td / "a.log.1").read_text(encoding="utf-8"), "셋째" * 20)
        self.assertFalse((self.td / "a.log.2").exists())

    def test_each_role_log_rotates_on_its_own(self):
        p = wp.Paths.dev(None, self.td / "d", variant="dev")
        p.log_dir.mkdir(parents=True)
        for f in (p.tray_log, p.window_log, p.install_log, p.service_log):
            f.write_text("o" * 30, encoding="utf-8")
        file_log.open_log(p.window_log, max_bytes=10).close()
        self.assertTrue(p.window_log.with_name("window.log.1").is_file())
        for f in (p.tray_log, p.install_log, p.service_log):
            self.assertEqual(f.read_text(encoding="utf-8"), "o" * 30)
            self.assertFalse(f.with_name(f.name + ".1").exists())

    def test_a_file_held_open_by_a_writer_is_not_rotated_away_from_it(self):
        """쓰는 중인 파일은 순환이 건너뛴다: 쓰는 쪽의 줄이 `.1` 로 흘러가지 않고, 쥔 쪽이 끝난 뒤 처음 여는 실행이 순환한다."""
        log = self.td / "a.log"
        log.write_text("o" * 50, encoding="utf-8")
        writer = file_log.open_log(log, max_bytes=10**9)
        file_log.rotate(log, max_bytes=10)
        file_log.open_log(log, max_bytes=10).close()               # 다른 실행이 연다
        self.assertFalse((self.td / "a.log.1").exists())
        writer.write("이어서 쓴다\n")
        writer.close()
        self.assertIn("이어서 쓴다", log.read_text(encoding="utf-8"))
        file_log.open_log(log, max_bytes=10).close()               # 쥔 쪽이 끝난 뒤의 첫 실행
        self.assertEqual((self.td / "a.log.1").read_text(encoding="utf-8").count("o"), 50)

    def test_rotation_failure_does_not_stop_the_open(self):
        log = self.td / "a.log"
        log.write_text("o" * 50, encoding="utf-8")
        with mock.patch.object(os, "replace", side_effect=PermissionError("거부")):
            fh = file_log.open_log(log, max_bytes=10)
        fh.write("그래도 연다\n")
        fh.close()
        self.assertIn("그래도 연다", log.read_text(encoding="utf-8"))

    def test_threads_opening_one_oversized_log_at_once_keep_the_old_generation(self):
        log = self.td / "a.log"
        old = "o" * 5000
        log.write_text(old, encoding="utf-8")
        gate = threading.Barrier(8)
        handles, errors = [], []

        def opener(i):
            try:
                gate.wait()
                fh = file_log.open_log(log, max_bytes=100)
                handles.append(fh)
                fh.write(f"T{i}\n")
            except BaseException as ex:      # noqa: BLE001
                errors.append(ex)
        threads = [threading.Thread(target=opener, args=(i,)) for i in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=30)
        for fh in handles:
            fh.close()
        self.assertEqual(errors, [])
        self.assertEqual(len(handles), 8)
        self.assertEqual((self.td / "a.log.1").read_text(encoding="utf-8"), old)             # 이전 세대가 한 번만 넘어가고 덮이지 않는다
        self.assertEqual(sorted(log.read_text(encoding="utf-8").split()), sorted(f"T{i}" for i in range(8)))


# ---------------------------------------------------------------- 프로세스별 파일
class RoleFilesTest(TmpCase):
    def test_four_distinct_files_under_the_log_dir(self):
        for p in (wp.Paths.dev(None, self.td / "d", variant="dev"), wp.Paths.dev(None, self.td / "e", variant="prod")):
            files = {p.tray_log, p.window_log, p.install_log, p.service_log}
            self.assertEqual(len(files), 4)
            self.assertEqual({f.parent for f in files}, {p.log_dir})
            self.assertEqual({f.name for f in files}, {"tray.log", "window.log", "install.log", "service.log"})

    def test_no_code_still_names_the_single_old_log(self):
        """파일 이름은 `Paths` 한 곳에서 정한다: 코드에 옛 단일 로그 이름과 `service.log` 글자가 흩어져 있지 않다."""
        for f in sorted((HERE / "wask").glob("*.py")):
            if f.name in ("service.py", "wask_paths.py"):
                continue
            text = f.read_text(encoding="utf-8")
            code = "\n".join(ln for ln in text.splitlines() if not ln.lstrip().startswith("#"))
            self.assertNotIn("app.log", text, f.name)                     # 독스트링과 주석에서도 옛 단일 로그 이름을 말하지 않는다
            self.assertNotIn('"service.log"', code, f.name)
        for f in (HERE / "wask" / "service.py", HERE / "wask" / "wask_paths.py"):
            self.assertNotIn("app.log", f.read_text(encoding="utf-8"), f.name)

    def test_main_gui_writes_the_tray_log_by_default_and_the_window_log_for_window_only(self):
        data = self.td / "d"
        logs = data / "ask" / "logs"

        for argv, wrote, other in ((["--no-window"], "tray.log", "window.log"), (["--window-only"], "window.log", "tray.log")):
            with mock.patch.object(sys, "stdout", None), mock.patch.object(sys, "stderr", None), mock.patch.object(sys, "stdin", None), \
                    mock.patch.object(app, "run", lambda paths, **kw: print("출력", argv[0]) or 0):
                rc = cli.main_gui([*argv, "--data-dir", str(data)])
                sys.stdout.close(); sys.stdin.close()
            self.assertEqual(rc, 0)
            self.assertIn(f"출력 {argv[0]}", (logs / wrote).read_text(encoding="utf-8"))
            self.assertFalse((logs / other).exists(), other)
            for f in logs.iterdir():
                f.unlink()

    def test_the_window_process_started_by_the_tray_gets_the_window_log(self):
        p = wp.Paths.dev(None, self.td / "d", variant="dev")
        opened, spawned = [], []

        class Kid:
            pid = 7

            def poll(self):
                return None
        d = tray_app.Deps(acquire=None, ensure_service=None, run_window=None, read_app_info=None, say=lambda m: None,
                          open_log=lambda path: opened.append(path) or io.StringIO(),
                          spawn=lambda cmd, **kw: spawned.append(kw) or Kid())
        tray_app.Controller(p, d).spawn_window()
        self.assertEqual(opened, [p.window_log])
        self.assertIsInstance(spawned[0]["stdout"], io.StringIO)

    def test_the_service_start_writes_the_service_log_and_only_that(self):
        p = wp.Paths.dev(None, self.td / "d", variant="dev")
        with mock.patch.dict(app.spawn_service.__kwdefaults__, {"popen": lambda cmd, **kw: mock.Mock(pid=3)}):
            app.spawn_service(p)
        self.assertEqual([f.name for f in p.log_dir.iterdir()], ["service.log"])
        self.assertIn(app.SERVICE_LOG_MARK, p.service_log.read_text(encoding="utf-8"))


# ---------------------------------------------------------------- 둘째 실행
class SecondInstanceTest(TmpCase):
    def test_a_second_window_process_says_so_with_its_pid_and_points_at_the_window_log(self):
        p = wp.Paths.dev(None, self.td / "d", variant="dev")
        said, notes = [], []
        deps = app.Deps(acquire=lambda name: None, activate=lambda info: False, say=said.append, pid=4321)
        rc = app.run(p, deps=deps, notify=lambda t, x: notes.append(x))
        self.assertEqual(rc, 0)
        self.assertTrue(any("이미 열린 창" in m and "pid 4321" in m for m in said), said)
        self.assertTrue(any("기존 창을 찾지 못했습니다" in m and "pid 4321" in m for m in said), said)
        self.assertIn(str(p.window_log), notes[0])

    def test_a_second_tray_says_so_and_hands_the_window_job_over(self):
        p = wp.Paths.dev(None, self.td / "d", variant="dev")
        said = []
        d = tray_app.Deps(acquire=lambda: None, ensure_service=None, run_window=lambda: 5, open_log=None, read_app_info=None, say=said.append)
        self.assertEqual(tray_app.run(p, deps=d), 5)
        self.assertTrue(any("트레이가 이미 실행 중이라 창만 엽니다" in m and f"pid {os.getpid()}" in m for m in said), said)

    def test_the_window_job_of_a_windowless_second_tray_moves_to_the_window_log(self):
        """창 없는 둘째 트레이: 첫 줄은 tray.log, 창 일(`run_window`)을 시작하며 표준 출력·오류를 window.log 로 옮긴다. 이전 핸들은 닫힌다."""
        data = self.td / "d"
        logs = data / "ask" / "logs"
        got = {}
        with mock.patch.object(tray_app, "run", lambda paths, **kw: got.update(kw, paths=paths) or 0):
            cli.main(["app", "--data-dir", str(data)])
        with mock.patch.object(sys, "stdout", None), mock.patch.object(sys, "stderr", None), mock.patch.object(sys, "stdin", None), \
                mock.patch.object(file_log, "_OWNED", []):
            file_log.ensure_stdio(logs / "tray.log")
            first = sys.stdout
            file_log.say("트레이가 이미 실행 중이라 창만 엽니다")
            with mock.patch.object(app, "run", lambda paths, **kw: print("창 흐름의 출력") or 0):
                self.assertEqual(got["deps"].run_window(), 0)
            self.assertIsNot(sys.stdout, first)
            self.assertTrue(first.closed)
            self.assertIs(sys.stdout, sys.stderr)
            sys.stdout.close()
        tray = (logs / "tray.log").read_text(encoding="utf-8")
        window = (logs / "window.log").read_text(encoding="utf-8")
        self.assertIn("창만 엽니다", tray)
        self.assertNotIn("창 흐름의 출력", tray)
        self.assertIn("창 흐름의 출력", window)

    def test_redirect_does_nothing_on_a_console_run(self):
        with mock.patch.object(file_log, "_OWNED", []), mock.patch.object(sys, "stdout", io.StringIO()):
            self.assertFalse(file_log.redirect_stdio(self.td / "w.log"))
        self.assertFalse((self.td / "w.log").exists())

    def test_redirect_keeps_the_old_log_when_the_new_one_cannot_be_opened(self):
        with mock.patch.object(sys, "stdout", None), mock.patch.object(sys, "stderr", None), mock.patch.object(file_log, "_OWNED", []):
            file_log.ensure_stdio(self.td / "t.log")
            old = sys.stdout
            with mock.patch.object(file_log, "open_log", side_effect=PermissionError("x")):
                self.assertFalse(file_log.redirect_stdio(self.td / "w.log"))
            self.assertIs(sys.stdout, old)
            print("옛 로그에 계속")
            old.close()
        self.assertIn("옛 로그에 계속", (self.td / "t.log").read_text(encoding="utf-8"))

    @unittest.skipUnless(WIN, "추가 전용 핸들은 Windows 에서만 쓴다")
    def test_a_live_window_process_and_second_instances_share_the_window_log_without_losing_lines(self):
        log = self.td / "logs" / "window.log"
        run_writers(log, 3, 800)                                                       # 오래 사는 창 프로세스 하나와 곧 끝나는 둘째 실행 둘
        self.assertEqual(intact_lines(log.read_text(encoding="utf-8")), (3 * 800, 0))


# ---------------------------------------------------------------- 설치 로그
class InstallLogTest(InstallBase):
    def test_install_output_is_recorded_with_markers_and_the_exit_code(self):
        rc, out = self.install()
        self.assertEqual(rc, 0, out)
        text = self.paths.install_log.read_text(encoding="utf-8")
        lines = text.splitlines()
        self.assertRegex(lines[0], r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d --- wask install 시작 ---$")
        self.assertRegex(lines[-1], r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d --- wask install 끝\(종료 코드 0\) ---$")
        for ln in out.splitlines():                                                         # 콘솔에 나간 줄은 모두 같은 글로 있다(경로는 아래에서 따로 본다)
            if ln.strip() and str(self.root) not in ln:
                self.assertIn(ln.strip(), text)

    def test_an_install_that_stops_before_writing_leaves_no_file_and_no_folder(self):
        """아무것도 쓰지 않고 멈추는 처음 설치(게임 실행 중, 취소)는 데이터 폴더도 로그도 만들지 않는다."""
        self.running = True                                                                 # 게임이 실행 중이라 멈춘다
        rc, out = self.install()
        self.assertEqual(rc, 2)
        self.assertFalse(self.user.exists())
        self.running = False
        rc, out = self.run_cli("install", "--game-root", str(self.game), stdin=["n"])       # 질문에 아니오
        self.assertEqual(rc, 1, out)
        self.assertFalse(self.user.exists())

    def test_a_refused_install_after_a_first_one_is_recorded_with_its_exit_code(self):
        self.assertEqual(self.install()[0], 0)
        self.running = True
        rc, out = self.install()
        self.assertEqual(rc, 2)
        text = self.paths.install_log.read_text(encoding="utf-8")
        self.assertIn("끝(종료 코드 2)", text)
        self.assertEqual(text.count("wask install 시작"), 2)

    def test_the_profile_prefix_is_replaced_in_the_file_but_not_on_the_console(self):
        with mock.patch.dict(os.environ, {"USERPROFILE": str(self.root), "LOCALAPPDATA": "", "APPDATA": ""}):
            rc, out = self.install()
        self.assertEqual(rc, 0, out)
        text = self.paths.install_log.read_text(encoding="utf-8")
        self.assertIn(str(self.root), out)                                                  # 화면은 그대로
        self.assertNotIn(str(self.root), text)                                              # 파일에는 폴더 접두가 없다
        self.assertIn("%USERPROFILE%", text)

    def test_dry_run_and_the_dev_checkout_write_no_install_log(self):
        rc, out = self.run_cli("install", "--game-root", str(self.game), "--dry-run")
        self.assertEqual(rc, 0, out)
        self.assertFalse(self.paths.install_log.exists())
        self.assertFalse(self.paths.log_dir.exists())
        self.assertEqual(self.install()[0], 0)                                                # 설치를 한 번 한 뒤에는 데이터 폴더가 있다
        before = self.paths.install_log.read_bytes()
        rc, out = self.run_cli("install", "--game-root", str(self.game), "--dry-run")
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.paths.install_log.read_bytes(), before)                         # `--dry-run` 은 있는 로그에도 한 줄 더하지 않는다
        with mock.patch.object(cli, "_resource_dir", return_value=None):
            self.assertIsNone(cli._install_paths(mock.Mock(dry_run=False, resource_dir=None, data_dir=str(self.user), variant=None)))

    def test_the_second_install_appends_to_the_same_file(self):
        self.install()
        self.install()
        self.assertEqual(self.paths.install_log.read_text(encoding="utf-8").count("wask install 시작"), 2)


class TeeTest(TmpCase):
    def run_tee(self, body, *, raised=None):
        """(콘솔 출력, 콘솔 오류, 파일의 줄). 블록의 예외는 `raised` 목록이 있으면 거기에 담고 없으면 그대로 올린다."""
        out, errbuf = io.StringIO(), io.StringIO()
        log = self.td / "logs" / "install.log"
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(errbuf):
            try:
                with file_log.tee_stdio(log, "wask install") as note:
                    body(note)
            except Exception as ex:
                if raised is None:
                    raise
                raised.append(ex)
        return out.getvalue(), errbuf.getvalue(), log.read_text(encoding="utf-8").splitlines()

    def test_console_gets_the_text_unchanged_and_the_file_gets_stamped_lines(self):
        out, errtext, lines = self.run_tee(lambda note: (print("[wask] 첫째"), print("둘째 줄", file=sys.stderr), print("")))
        self.assertEqual(out, "[wask] 첫째\n\n")
        self.assertEqual(errtext, "둘째 줄\n")
        self.assertEqual([ln[20:] for ln in lines], ["--- wask install 시작 ---", "[wask] 첫째", "둘째 줄"])      # 빈 줄은 적지 않는다

    def test_partial_lines_are_flushed_at_the_end_and_ansi_is_removed(self):
        out, _e, lines = self.run_tee(lambda note: (sys.stdout.write("\x1b[31m붉은\x1b[0m 글"), sys.stdout.write(" 이어서\n끝 줄 없음")))
        self.assertEqual([ln[20:] for ln in lines][1:], ["붉은 글 이어서", "끝 줄 없음"])
        self.assertIn("\x1b[31m", out)

    def test_secrets_and_home_paths_are_scrubbed_in_the_file_only(self):
        secret = "sk-" + "a1B2c3D4" * 4
        home = str(self.td)
        with mock.patch.dict(os.environ, {"USERPROFILE": home, "LOCALAPPDATA": "", "APPDATA": ""}):
            out, _e, lines = self.run_tee(lambda note: print(f"키 {secret} 위치 {home}\\wask"))
        self.assertIn(secret, out)
        text = "\n".join(lines)
        self.assertNotIn(secret, text)
        self.assertNotIn(home, text)
        self.assertIn("%USERPROFILE%", text)

    def test_a_block_that_raises_is_recorded_by_type_only_and_the_exception_propagates(self):
        errs = []

        def boom(note):
            raise KeyError("개인정보가 든 글")
        self.run_tee(boom, raised=errs)
        self.assertIsInstance(errs[0], KeyError)
        text = (self.td / "logs" / "install.log").read_text(encoding="utf-8")
        self.assertIn("예외로 끝남(KeyError)", text)
        self.assertNotIn("개인정보가 든 글", text)

    def test_streams_are_restored_and_attributes_come_from_the_original(self):
        before = sys.stdout, sys.stderr
        seen = {}

        def body(note):
            seen["enc"] = sys.stdout.encoding
            seen["isinstance"] = isinstance(sys.stdout, file_log._TeeStream)
        self.run_tee(body)
        self.assertTrue(seen["isinstance"])
        self.assertEqual((sys.stdout, sys.stderr), before)

    def test_lines_are_held_until_the_condition_holds_then_written_in_order(self):
        gate = []
        log = self.td / "logs" / "i.log"
        with contextlib.redirect_stdout(io.StringIO()):
            with file_log.tee_stdio(log, "t", when=lambda: bool(gate)):
                print("앞 줄")
                self.assertFalse(log.parent.exists())
                gate.append(1)
                print("뒷 줄")
                self.assertTrue(log.exists())
        self.assertEqual([ln[20:] for ln in log.read_text(encoding="utf-8").splitlines()], ["--- t 시작 ---", "앞 줄", "뒷 줄"])

    def test_nothing_is_created_when_the_condition_never_holds(self):
        log = self.td / "logs" / "i.log"
        with contextlib.redirect_stdout(io.StringIO()):
            with file_log.tee_stdio(log, "t", when=lambda: False) as note:
                print("줄")
                note("끝")
        self.assertFalse(log.parent.exists())

    def test_a_condition_that_holds_only_at_the_end_still_writes_the_end_marker(self):
        gate = []
        log = self.td / "logs" / "i.log"
        with contextlib.redirect_stdout(io.StringIO()):
            with file_log.tee_stdio(log, "t", when=lambda: bool(gate)) as _note:
                print("줄")
                gate.append(1)
        self.assertEqual(len(log.read_text(encoding="utf-8").splitlines()), 2)

    def test_a_sink_that_fails_while_writing_does_not_break_the_console_output(self):
        class BadSink:
            def write(self, _t):
                raise OSError("디스크 오류")

            def close(self):
                pass
        out = io.StringIO()
        with mock.patch.object(file_log, "open_log", return_value=BadSink()), contextlib.redirect_stdout(out):
            with file_log.tee_stdio(self.td / "i.log", "t"):
                print("그래도 나온다")
                print("두 번째도")
        self.assertEqual(out.getvalue(), "그래도 나온다\n두 번째도\n")


    def test_a_write_that_re_enters_emit_on_the_same_thread_does_not_deadlock(self):
        """싱크가 쓰는 도중 같은 스레드에서 표준 오류로 글이 나가면(ResourceWarning 이 showwarning 으로 표준 오류에 쓰는 경로) emit 이 다시 들어온다. 교착하지 않고 줄은 한 번씩만 남는다."""
        import threading as th
        log = self.td / "logs" / "re.log"

        class ReentrantSink:
            def __init__(self, inner):
                self.inner, self.fired = inner, False

            def write(self, text):
                if not self.fired and "첫 줄" in text:      # 표준 출력·오류가 tee 로 바뀐 뒤의 첫 쓰기
                    self.fired = True
                    print("쓰는 중 재진입", file=sys.stderr)      # tee 한 표준 오류 → emit 재진입
                self.inner.write(text)

            def close(self):
                self.inner.close()
        real_open = file_log.open_log
        done = th.Event()
        err = []

        def run():
            try:
                with mock.patch.object(file_log, "open_log", side_effect=lambda p, **kw: ReentrantSink(real_open(p, **kw))):
                    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                        with file_log.tee_stdio(log, "t"):
                            print("첫 줄")
                            print("둘째 줄")
            except BaseException as ex:      # noqa: BLE001
                err.append(ex)
            finally:
                done.set()
        t = th.Thread(target=run, daemon=True)
        t.start()
        self.assertTrue(done.wait(15), "emit 재진입에서 멈췄다")
        self.assertEqual(err, [])
        lines = [ln[20:] for ln in log.read_text(encoding="utf-8").splitlines()]
        for must in ("--- t 시작 ---", "첫 줄", "둘째 줄", "쓰는 중 재진입"):
            self.assertEqual(lines.count(must), 1, must)


# ---------------------------------------------------------------- 가리기
HOME_ENV = {"LOCALAPPDATA": r"C:\Users\bob\AppData\Local", "APPDATA": r"C:\Users\bob\AppData\Roaming", "USERPROFILE": r"C:\Users\bob"}


class RedactTest(unittest.TestCase):
    def test_prefixes_become_variable_names_longest_first(self):
        r = file_log.redact_home
        self.assertEqual(r(r"로그: C:\Users\bob\AppData\Local\wask\logs\service.log", HOME_ENV), r"로그: %LOCALAPPDATA%\wask\logs\service.log")
        self.assertEqual(r(r"C:\Users\bob\AppData\Roaming\uv\tools", HOME_ENV), r"%APPDATA%\uv\tools")
        self.assertEqual(r(r"C:\Users\bob\Documents\x", HOME_ENV), r"%USERPROFILE%\Documents\x")

    def test_forward_slashes_case_and_doubled_backslashes(self):
        r = file_log.redact_home
        self.assertEqual(r("c:/users/BOB/appdata/local/wask", HOME_ENV), "%LOCALAPPDATA%/wask")
        self.assertEqual(r("C:\\\\Users\\\\bob\\\\x", HOME_ENV), "%USERPROFILE%\\\\x")                    # repr 로 두 번 이스케이프된 경로

    def test_a_longer_name_is_not_a_match_and_other_drives_are_kept(self):
        r = file_log.redact_home
        self.assertEqual(r(r"C:\Users\bobby\x", HOME_ENV), r"C:\Users\bobby\x")
        self.assertEqual(r(r"D:\World of Warcraft\Interface", HOME_ENV), r"D:\World of Warcraft\Interface")
        self.assertEqual(r(r"C:\Users\bob", HOME_ENV), "%USERPROFILE%")

    def test_homepath_without_a_drive_is_replaced_too(self):
        env = {"HOMEPATH": r"\Users\bob"}
        self.assertEqual(file_log.redact_home(r"D:\Users\bob\Documents\x 와 \Users\bob\y", env), r"D:%HOMEPATH%\Documents\x 와 %HOMEPATH%\y")
        self.assertEqual(file_log.redact_home(r"C:\Users\bob\x", {**HOME_ENV, "HOMEPATH": r"\Users\bob"}), r"%USERPROFILE%\x")      # 드라이브가 있는 긴 접두가 먼저

    def test_documented_limits_are_not_replaced(self):
        """문서가 한계로 적은 꼴: Git Bash 경로, URL 인코딩, 8.3 짧은 이름."""
        r = file_log.redact_home
        for text in ("/c/Users/bob/x", "C:%5CUsers%5Cbob%5Cx", r"C:\Users\BOBBY~1\x"):
            self.assertEqual(r(text, HOME_ENV), text)

    def test_missing_short_or_root_values_change_nothing(self):
        r = file_log.redact_home
        for env in ({}, {"USERPROFILE": ""}, {"USERPROFILE": "C:"}, {"USERPROFILE": "C:\\"}, {"USERPROFILE": "/"}):
            self.assertEqual(r(r"C:\Users\bob\x /tmp", env), r"C:\Users\bob\x /tmp")

    def test_say_applies_scrub_to_the_progress_line(self):
        out = io.StringIO()
        secret = "sk-" + "Z9y8X7w6" * 4
        with mock.patch.object(sys, "stdout", out), mock.patch.dict(os.environ, HOME_ENV):
            file_log.say(rf"열지 못했습니다: C:\Users\bob\AppData\Local\wask\logs\tray.log 키 {secret}")
        line = out.getvalue()
        self.assertIn(r"%LOCALAPPDATA%\wask\logs\tray.log", line)
        self.assertNotIn("bob", line)
        self.assertNotIn(secret, line)
        self.assertIn("[wask-app]", line)


class MainGuiScrubTest(TmpCase):
    def test_a_crash_after_the_second_tray_moved_to_the_window_log_points_the_box_at_that_file(self):
        """둘째 트레이(트레이 뮤텍스를 못 얻음)가 창 일을 맡으며 window.log 로 옮긴 뒤 예외가 나면, 상자 글과 예외 추적이 지금 쓰는 window.log 를 가리킨다."""
        import wask.app_lock as app_lock
        boxes = []
        logs = self.td / "d" / "ask" / "logs"
        with mock.patch.object(sys, "stdout", None), mock.patch.object(sys, "stderr", None), mock.patch.object(sys, "stdin", None), \
                mock.patch.object(file_log, "_OWNED", []), mock.patch.object(file_log, "_OWNED_PATH", []), \
                mock.patch.object(app_lock.AppLock, "acquire", lambda name, api=None: None), \
                mock.patch.object(app, "run", side_effect=RuntimeError("창 흐름의 예외")), \
                mock.patch.object(app, "show_error", lambda t, x: boxes.append(x)):
            rc = cli.main_gui(["--data-dir", str(self.td / "d")])
            sys.stdout.close()
        self.assertEqual(rc, 1)
        self.assertEqual(len(boxes), 1)
        self.assertIn(str(logs / "window.log"), boxes[0])
        self.assertNotIn(str(logs / "tray.log"), boxes[0])
        self.assertIn("창 흐름의 예외", (logs / "window.log").read_text(encoding="utf-8"))
        self.assertIn("트레이가 이미 실행 중이라 창만 엽니다", (logs / "tray.log").read_text(encoding="utf-8"))

    def test_the_box_names_the_entry_log_when_nothing_was_moved(self):
        boxes = []
        logs = self.td / "d" / "ask" / "logs"
        with mock.patch.object(sys, "stdout", None), mock.patch.object(sys, "stderr", None), mock.patch.object(sys, "stdin", None), \
                mock.patch.object(file_log, "_OWNED", []), mock.patch.object(file_log, "_OWNED_PATH", []), \
                mock.patch.object(app, "run", side_effect=RuntimeError("x")), mock.patch.object(app, "show_error", lambda t, x: boxes.append(x)):
            cli.main_gui(["--window-only", "--data-dir", str(self.td / "d")])
            sys.stdout.close()
        self.assertIn(str(logs / "window.log"), boxes[0])

    def test_a_thread_exception_is_scrubbed_in_the_log(self):
        out = io.StringIO()
        err = RuntimeError(r"C:\Users\bob\AppData\Local\x 가 없다")
        with mock.patch.dict(os.environ, HOME_ENV), mock.patch.object(sys, "stderr", out), mock.patch.object(threading, "excepthook", threading.excepthook):
            file_log.install_thread_excepthook()
            self.assertIs(threading.excepthook, file_log.thread_excepthook)
            t = threading.Thread(target=lambda: (_ for _ in ()).throw(err), name="작업자")
            t.start()
            t.join(timeout=10)
        text = out.getvalue()
        self.assertIn("작업자", text)
        self.assertIn("%LOCALAPPDATA%", text)
        self.assertNotIn(r"C:\Users\bob", text)

    def test_the_windowless_entry_installs_the_thread_hook(self):
        with mock.patch.object(sys, "stdout", None), mock.patch.object(sys, "stderr", None), mock.patch.object(sys, "stdin", None), \
                mock.patch.object(file_log, "_OWNED", []), mock.patch.object(file_log, "_OWNED_PATH", []), \
                mock.patch.object(threading, "excepthook", threading.excepthook), mock.patch.object(app, "run", lambda paths, **kw: 0):
            cli.main_gui(["--window-only", "--data-dir", str(self.td / "d")])
            hook = threading.excepthook
            sys.stdout.close()
        self.assertIs(hook, file_log.thread_excepthook)

    def test_a_system_exit_in_a_thread_is_silent_like_the_default_hook(self):
        out = io.StringIO()
        with mock.patch.object(sys, "stderr", out):
            file_log.thread_excepthook(mock.Mock(exc_type=SystemExit, exc_value=SystemExit(), exc_traceback=None, thread=None))
        self.assertEqual(out.getvalue(), "")

    def test_main_gui_traceback_is_scrubbed(self):
        with mock.patch.dict(os.environ, {**HOME_ENV, app.NO_DIALOG_ENV: "1"}), mock.patch.object(sys, "stdout", None), \
                mock.patch.object(sys, "stderr", None), mock.patch.object(sys, "stdin", None), \
                mock.patch.object(app, "run", side_effect=RuntimeError(r"C:\Users\bob\AppData\Local\x 가 없다")):
            rc = cli.main_gui(["--window-only", "--data-dir", str(self.td / "d")])
            sys.stdout.close()
        self.assertEqual(rc, 1)
        text = (self.td / "d" / "ask" / "logs" / "window.log").read_text(encoding="utf-8")
        self.assertIn("%LOCALAPPDATA%", text)
        self.assertNotIn(r"C:\Users\bob", text)


class ServiceLogTailTest(TmpCase):
    """`service.log` 꼬리 안내와 마스킹은 새 파일 열기 방식에서도 같다."""

    def test_tail_after_the_start_mark_reads_what_the_append_only_handle_wrote(self):
        p = wp.Paths.dev(None, self.td / "d", variant="dev")
        fh = file_log.open_log(p.service_log)
        fh.write(file_log.stamp(f"--- wask app {app.SERVICE_LOG_MARK} ---") + "\n")
        fh.write("Authorization: Bearer " + "abc123" * 8 + "\n")
        fh.write("ValueError: 포트가 이미 사용 중입니다\n")
        fh.close()
        tail = app.service_log_tail(p)
        self.assertIn("ValueError: 포트가 이미 사용 중입니다", tail)
        self.assertNotIn("abc123", tail)
        self.assertIn("***", tail)

    def test_a_start_failure_message_names_the_service_log(self):
        p = wp.Paths.dev(None, self.td / "d", variant="dev")
        fh = file_log.open_log(p.service_log)
        fh.write("OPENSSL_Uplink(0000): no OPENSSL_Applink\n")
        fh.close()
        proc = mock.Mock(poll=lambda: 1)
        with self.assertRaises(app.ServiceError) as cm:
            app.wait_for_service(p, proc, timeout=1, read=lambda _p: None, sleep=lambda s: None)
        self.assertIn(str(p.service_log), str(cm.exception))
        self.assertIn("no OPENSSL_Applink", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
