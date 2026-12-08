"""앱 셸(`waskw`, `wask app`, docs/36c 10절, P4b 수용 기준 (1)(2)(3)(8)) 시험.

실제 pywebview 창은 띄우지 않는다(사용자 화면에 뜬다): 가짜 `webview` 모듈과 함수 수준 시험이다. 프로세스 수준 시험(`AppProcessTest`)은
`--no-window` 로 서비스만 확인·시작하고(`--fake` 서비스, OS 가 고른 포트, 시험 폴더), 끝에 그 서비스를 종료한다. 실제 게임 폴더와
`%LOCALAPPDATA%\\wask` 는 쓰지 않는다. 임시 폴더는 WASK_TEST_TMP 가 있으면 그 아래다.
"""
import ast
import dataclasses
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
import uuid
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import wask.app as app  # noqa: E402
import wask.app_lock as app_lock  # noqa: E402
import wask.app_window as app_window  # noqa: E402
import wask.cli as cli  # noqa: E402
import wask.file_log as file_log  # noqa: E402
import wask.wask_paths as wp  # noqa: E402
import wask.webview2 as webview2  # noqa: E402
import wask.window_state as window_state  # noqa: E402
from wask.host import host_for  # noqa: E402

REPO = HERE.parent.parent
WIN = sys.platform == "win32"
WIN_HOST, MAC_HOST, OTHER_HOST = host_for("win32"), host_for("darwin"), host_for("linux")


def tmpdir() -> str:
    return tempfile.mkdtemp(prefix="wask_app_", dir=os.environ.get("WASK_TEST_TMP") or None)


def _real_message_box_guard(title, text):
    raise AssertionError(f"시험이 진짜 메시지 상자에 닿았습니다(사용자 화면에 뜹니다): {title}: {text}")


def _blocked(what):
    def guard(*a, **k):
        raise AssertionError(f"시험이 진짜 {what} 에 닿았습니다(가짜를 주입하세요)")
    return guard


_REAL_IMPORT_WEBVIEW = app_window.import_webview


def _guarded_import_webview():
    """진짜 pywebview 는 불러오지 않는다(창이 뜬다). `sys.modules['webview'] = None` 으로 import 를 막은 시험만 진짜 함수를 거친다(ImportError → Unavailable)."""
    if sys.modules.get("webview", 0) is None:
        return _REAL_IMPORT_WEBVIEW()
    raise AssertionError("시험이 진짜 pywebview 를 불러오려 했습니다(가짜 webview 를 주입하세요)")


class TmpCase(unittest.TestCase):
    def setUp(self):
        self.td = Path(tmpdir())
        self.addCleanup(self._rm)
        # 진짜 메시지 상자(ctypes MessageBoxW)는 사용자 화면에 뜬다. 이 프로세스에서는 상자 함수를 실패하게 막고, 자식 프로세스에는
        # WASK_NO_DIALOG 를 물려 상자 없이 로그에만 남게 한다(`app.show_error`). 상자를 시험하는 시험은 `_message_box` 를 다시 가짜로 바꾼다.
        # 같은 방식으로 진짜 pywebview, 진짜 msedge 실행, 진짜 서비스 분리 실행, 진짜 기본 브라우저 열기도 기본값에서 막는다(시험은 가짜를 주입한다).
        for p in (mock.patch.object(app, "_message_box", _real_message_box_guard), mock.patch.dict(os.environ, {app.NO_DIALOG_ENV: "1"}),
                  mock.patch.object(app_window, "import_webview", _guarded_import_webview),
                  mock.patch.dict(app.open_browser.__kwdefaults__, {"opener": _blocked("기본 브라우저")}),
                  mock.patch.dict(app.open_edge.__kwdefaults__, {"popen": _blocked("msedge 실행")}),
                  mock.patch.dict(app.spawn_service.__kwdefaults__, {"popen": _blocked("서비스 분리 실행")})):
            p.start()
            self.addCleanup(p.stop)

    def _rm(self):
        import shutil
        shutil.rmtree(self.td, ignore_errors=True)

    def paths(self, variant="dev", sub="data"):
        return wp.Paths.dev(None, self.td / sub, variant=variant)


# ---------------------------------------------------------------- 위치(Paths)
class ShellPathsTest(TmpCase):
    def test_installed_layout_uses_the_write_root(self):
        p = wp.Paths.installed(self.td / "res", self.td / "w", data_version="x")
        self.assertEqual(p.log_dir, self.td / "w" / "logs")
        self.assertEqual(p.webview_dir, self.td / "w" / "webview")
        self.assertEqual(p.edge_profile_dir, self.td / "w" / "edge-profile")
        self.assertEqual(p.window_file, self.td / "w" / "window.json")
        self.assertEqual(p.app_info_file, self.td / "w" / "app.json")
        self.assertEqual(p.icon_file, self.td / "w" / "wask.ico")

    def test_dev_checkout_does_not_write_into_the_repo_root(self):
        p = wp.Paths.dev(variant="dev")
        self.assertEqual(p.log_dir, REPO / "data" / "ask" / "logs")          # 저장소 루트가 아니라 data/ask 아래(gitignore)
        self.assertEqual(p.window_file, REPO / "data" / "ask" / "window.json")
        p2 = wp.Paths.dev(None, self.td / "d", variant="dev")
        self.assertEqual(p2.log_dir, self.td / "d" / "ask" / "logs")


# ---------------------------------------------------------------- 파일 로그와 표준 입출력
class FileLogTest(TmpCase):
    def test_none_streams_are_replaced_by_the_log_file(self):
        log = self.td / "logs" / "tray.log"
        with mock.patch.object(sys, "stdout", None), mock.patch.object(sys, "stderr", None), mock.patch.object(sys, "stdin", None):
            changed = file_log.ensure_stdio(log)
            self.assertEqual(changed, ["stdout", "stderr", "stdin"])
            print("한글 출력")                                # 표준 출력이 None 이면 조용히 사라지거나 AttributeError 인 호출
            sys.stdout.write("w\n"); sys.stdout.flush()
            sys.stderr.write("err\n")
            self.assertEqual(sys.stdin.read(), "")
            file_log.say("진행")
            sys.stdout.close(); sys.stdin.close()
        text = log.read_text(encoding="utf-8")
        self.assertIn("한글 출력", text)
        self.assertIn("err", text)
        self.assertIn("[wask-app] 진행", text)

    def test_existing_streams_are_untouched(self):
        with mock.patch.object(sys, "stdout", sys.__stdout__), mock.patch.object(sys, "stderr", sys.__stderr__):
            self.assertEqual(file_log.ensure_stdio(self.td / "x.log"), [] if sys.stdin is not None else ["stdin"])
        self.assertFalse((self.td / "x.log").exists())

    def test_unwritable_log_falls_back_to_devnull(self):
        bad = self.td / "isdir"
        bad.mkdir()                                            # 파일 자리에 폴더: 열 수 없다
        with mock.patch.object(sys, "stdout", None), mock.patch.object(sys, "stderr", None):
            self.assertIn("stdout", file_log.ensure_stdio(bad))
            print("버려진다")                                    # 예외 없이
            sys.stdout.close(); sys.stdin.close() if sys.stdin is not None else None

    def test_say_without_stdout_is_silent(self):
        with mock.patch.object(sys, "stdout", None):
            file_log.say("아무도 안 본다")

    def test_rotation_keeps_one_generation(self):
        log = self.td / "a.log"
        log.write_text("x" * 50, encoding="utf-8")
        f = file_log.open_log(log, max_bytes=10)
        f.write("new\n"); f.close()
        self.assertEqual(log.read_text(encoding="utf-8"), "new\n")
        self.assertEqual((self.td / "a.log.1").read_text(encoding="utf-8"), "x" * 50)

    def test_stamp_format(self):
        s = file_log.stamp("m", now=0)
        self.assertRegex(s, r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d m$")


# ---------------------------------------------------------------- WebView2 확인과 msedge 위치
def fake_reg(values: dict):
    def reg(hive, key, name):
        return values.get((hive, key, name))
    return reg


GUID = webview2.CLIENT_GUIDS[0]
PV_KEY = rf"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{GUID}"
DOTNET_ONLY = {(webview2.HKLM, webview2.DOTNET_KEY, "Release"): 534296}          # .NET 은 있고 WebView2 런타임은 없다
OK_REG = {(webview2.HKLM, PV_KEY, "pv"): "158.0.4370.61", **DOTNET_ONLY}


class WebView2Test(unittest.TestCase):
    def test_runtime_found_in_hklm(self):
        self.assertEqual(webview2.runtime_version(fake_reg(OK_REG)), "158.0.4370.61")
        self.assertIsNone(webview2.unavailable_reason(fake_reg(OK_REG)))

    def test_runtime_found_per_user(self):
        r = {(webview2.HKCU, rf"Software\Microsoft\EdgeUpdate\Clients\{GUID}", "pv"): "120.0.1.2", (webview2.HKLM, webview2.DOTNET_KEY, "Release"): 528040}
        self.assertEqual(webview2.runtime_version(fake_reg(r)), "120.0.1.2")

    def test_missing_runtime_is_unavailable_with_install_hint(self):
        r = {(webview2.HKLM, webview2.DOTNET_KEY, "Release"): 534296}
        self.assertIsNone(webview2.runtime_version(fake_reg(r)))
        self.assertIn(webview2.INSTALL_URL, webview2.unavailable_reason(fake_reg(r)))

    def test_placeholder_and_old_versions_do_not_count(self):
        for pv in ("0.0.0.0", "85.0.564.0", "", "abc"):
            r = {**OK_REG, (webview2.HKLM, PV_KEY, "pv"): pv}
            self.assertIsNone(webview2.runtime_version(fake_reg(r)), pv)

    def test_old_dotnet_is_unavailable(self):
        r = {**OK_REG, (webview2.HKLM, webview2.DOTNET_KEY, "Release"): 394000}
        self.assertIn(".NET", webview2.unavailable_reason(fake_reg(r)))
        self.assertIn(".NET", webview2.unavailable_reason(fake_reg({})))

    @unittest.skipUnless(WIN, "Windows")
    def test_real_registry_reads_do_not_crash(self):
        webview2.runtime_version(); webview2.dotnet_ok(); webview2.find_msedge()
        self.assertIsNone(webview2.read_registry(webview2.HKLM, r"SOFTWARE\wask-test-no-such-key", "pv"))

    @unittest.skipUnless(WIN, "Windows 경로 조합(ProgramFiles 아래 msedge.exe). macOS 의 찾기는 test_host.AppBrowserTest")
    def test_msedge_lookup_order(self):
        ap = (webview2.HKLM, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\msedge.exe", None)
        exists = lambda p: p in ("C:\\ap\\msedge.exe", "C:\\pf\\Microsoft\\Edge\\Application\\msedge.exe")      # noqa: E731
        env = {"ProgramFiles": "C:\\pf"}
        none = lambda _: None                                                      # noqa: E731
        # 1. App Paths 가 먼저, 파일이 실제로 있을 때만
        self.assertEqual(webview2.find_msedge(fake_reg({ap: "C:\\ap\\msedge.exe"}), none, exists, env), "C:\\ap\\msedge.exe")
        self.assertEqual(webview2.find_msedge(fake_reg({ap: "C:\\gone\\msedge.exe"}), none, exists, env),
                         "C:\\pf\\Microsoft\\Edge\\Application\\msedge.exe")
        # 2. PATH
        self.assertEqual(webview2.find_msedge(fake_reg({}), lambda n: "C:\\path\\msedge.exe", exists, env), "C:\\path\\msedge.exe")
        # 3. 고정 경로, 4. 없음
        self.assertEqual(webview2.find_msedge(fake_reg({}), none, exists, env), "C:\\pf\\Microsoft\\Edge\\Application\\msedge.exe")
        self.assertIsNone(webview2.find_msedge(fake_reg({}), none, exists, {}))


# ---------------------------------------------------------------- 창 크기·위치
BOUNDS = (0, 0, 1920, 1080)


class WindowStateTest(TmpCase):
    def test_roundtrip(self):
        f = self.td / "window.json"
        self.assertTrue(window_state.save(f, {"x": 100, "y": 80, "width": 1000, "height": 700}))
        self.assertEqual(window_state.load(f, BOUNDS), {"width": 1000, "height": 700, "x": 100, "y": 80})
        self.assertEqual(json.loads(f.read_text(encoding="utf-8"))["schema"], 1)

    def test_missing_or_broken_file_is_none(self):
        self.assertIsNone(window_state.load(self.td / "nope.json", BOUNDS))
        f = self.td / "w.json"
        f.write_text("{깨짐", encoding="utf-8")
        self.assertIsNone(window_state.load(f, BOUNDS))
        f.write_text(json.dumps({"schema": 99, "width": 900, "height": 700}), encoding="utf-8")
        self.assertIsNone(window_state.load(f, BOUNDS))

    def test_offscreen_position_is_dropped_but_size_kept(self):
        g = window_state.sanitize({"x": 5000, "y": 40, "width": 900, "height": 700}, BOUNDS)
        self.assertEqual(g, {"width": 900, "height": 700})
        g = window_state.sanitize({"x": -1500, "y": 0, "width": 900, "height": 700}, BOUNDS)      # 빠진 모니터(왼쪽)
        self.assertEqual(g, {"width": 900, "height": 700})

    def test_partly_visible_position_is_kept(self):
        g = window_state.sanitize({"x": 1000, "y": 500, "width": 1200, "height": 900}, BOUNDS)      # 화면 안에 920x580 만큼 걸친다
        self.assertEqual((g["x"], g["y"]), (1000, 500))
        g = window_state.sanitize({"x": -100, "y": -10, "width": 900, "height": 700}, BOUNDS)       # 약간 왼쪽·위로 나간 최대화 창
        self.assertEqual((g["x"], g["y"]), (-100, -10))

    def test_multi_monitor_negative_origin(self):
        two = (-1920, 0, 3840, 1080)
        g = window_state.sanitize({"x": -1800, "y": 100, "width": 900, "height": 700}, two)
        self.assertEqual(g["x"], -1800)

    def test_size_is_clamped_to_screen_and_minimum(self):
        self.assertEqual(window_state.sanitize({"x": 0, "y": 0, "width": 9000, "height": 9000}, BOUNDS), {"width": 1920, "height": 1080, "x": 0, "y": 0})
        g = window_state.sanitize({"width": 100, "height": 50}, BOUNDS)
        self.assertEqual((g["width"], g["height"]), window_state.MIN_SIZE)

    def test_minimized_sentinel_and_bad_types_are_not_positions(self):
        self.assertEqual(window_state.sanitize({"x": -32000, "y": -32000, "width": 900, "height": 700}, BOUNDS), {"width": 900, "height": 700})
        self.assertIsNone(window_state.sanitize({"width": "900", "height": 700}, BOUNDS))
        self.assertIsNone(window_state.sanitize({"width": True, "height": 700}, BOUNDS))
        self.assertIsNone(window_state.sanitize([], BOUNDS))
        self.assertEqual(window_state.sanitize({"x": "a", "y": 1, "width": 900, "height": 700}, BOUNDS), {"width": 900, "height": 700})

    def test_no_bounds_skips_screen_check(self):
        self.assertEqual(window_state.sanitize({"x": 5000, "y": 5000, "width": 900, "height": 700}, None)["x"], 5000)

    def test_read_window(self):
        W = lambda **k: mock.Mock(**{"x": 10, "y": 20, "width": 1000, "height": 700, **k})            # noqa: E731
        self.assertEqual(window_state.read_window(W()), {"x": 10, "y": 20, "width": 1000, "height": 700})
        self.assertIsNone(window_state.read_window(W(x=-32000, y=-32000)))                            # 최소화
        self.assertIsNone(window_state.read_window(W(width=100, height=100)))
        bad = mock.Mock()
        type(bad).x = mock.PropertyMock(side_effect=RuntimeError("닫는 중"))
        self.assertIsNone(window_state.read_window(bad))

    def test_save_failure_is_reported_not_raised(self):
        blocker = self.td / "file"
        blocker.write_text("x", encoding="utf-8")
        self.assertFalse(window_state.save(blocker / "sub" / "w.json", {"x": 1, "y": 1, "width": 900, "height": 700}))

    @unittest.skipUnless(WIN, "Windows")
    def test_virtual_screen_is_sane(self):
        v = window_state.virtual_screen()
        self.assertTrue(v is None or (v[2] > 0 and v[3] > 0))


# ---------------------------------------------------------------- 단일 인스턴스
class FakeWin32:
    def __init__(self, held=False, windows=None):
        self.held, self.windows, self.closed, self.fg = held, windows or {}, [], []
        self.names = []

    def create_mutex(self, name):
        self.names.append(name)
        return 1, self.held

    def close(self, h):
        self.closed.append(h)

    def windows_of_pid(self, pid):
        return list(self.windows.get(pid, []))

    def foreground(self, hwnd):
        self.fg.append(hwnd)
        return True


class WindowStateValueErrorTest(TmpCase):
    """저장 파일의 값 오류(NaN, 무한대, 1e999, 깊은 중첩, 거대 파일, 형식 오류)는 모두 기본 크기로 돌아간다(예외로 새지 않는다)."""

    def load_text(self, text, raw=False):
        f = self.td / "w.json"
        f.write_bytes(text if raw else text.encode("utf-8"))
        return window_state.load(f, BOUNDS)

    def test_non_finite_and_out_of_range_numbers_are_default_size(self):
        for body in ('{"width": NaN, "height": 700}', '{"width": 900, "height": Infinity}', '{"width": 1e999, "height": 700}',
                     '{"width": -1e999, "height": 700}', '{"width": 900, "height": ' + "9" * 400 + "}", '{"width": 900, "height": 1e7}'):
            with self.subTest(body=body):
                self.assertIsNone(self.load_text(body))

    def test_bad_position_keeps_the_size(self):
        for pos in ('"x": NaN, "y": 5', '"x": 1e999, "y": 5', '"x": 10, "y": Infinity', '"x": "10", "y": 5', '"x": true, "y": 5', '"x": 10**0, "y": 5'):
            with self.subTest(pos=pos):
                body = '{"width": 900, "height": 700, ' + pos + "}"
                try:
                    json.loads(body)
                except ValueError:
                    self.assertIsNone(self.load_text(body))          # 형식 오류는 파일 전체가 쓸모없다
                    continue
                self.assertEqual(self.load_text(body), {"width": 900, "height": 700})

    def test_deeply_nested_json_is_default_size_not_an_exception(self):
        self.assertIsNone(self.load_text("[" * 30000))                     # 64KiB 안: json 이 RecursionError 를 낸다
        self.assertIsNone(self.load_text('{"width": 900, "height": 700, "x": ' + "[" * 30000 + "}"))
        self.assertIsNone(self.load_text("[" * 100000))                     # 상한보다 큰 파일은 읽지 않는다

    def test_huge_and_malformed_files_are_default_size(self):
        self.assertIsNone(self.load_text('{"width": 900, "height": 700, "pad": "' + "a" * (window_state.MAX_FILE_BYTES + 10) + '"}'))
        self.assertIsNone(self.load_text(b"\xff\xfe\x00broken", raw=True))
        for body in ("[]", "null", '"x"', "123", "true", '{"width": "900", "height": 700}', '{"width": [900], "height": 700}',
                     '{"width": {"a": 1}, "height": 700}', '{"schema": [1], "width": 900, "height": 700}', ""):
            with self.subTest(body=body):
                self.assertIsNone(self.load_text(body))

    def test_a_huge_file_is_not_read_whole(self):
        f = self.td / "w.json"
        f.write_bytes(b" " * (4 * window_state.MAX_FILE_BYTES))
        reads = []
        real_open = open

        class Spy:
            def __init__(self, fh):
                self.fh = fh

            def __enter__(self):
                return self

            def __exit__(self, *a):
                self.fh.close()

            def read(self, n=-1):
                reads.append(n)
                return self.fh.read(n)
        with mock.patch("builtins.open", lambda *a, **k: Spy(real_open(*a, **k))):
            self.assertIsNone(window_state.load(f, BOUNDS))
        self.assertTrue(reads and all(0 <= n <= window_state.MAX_FILE_BYTES + 1 for n in reads), reads)

    def test_sanitize_never_raises_on_odd_values(self):
        nan, inf = float("nan"), float("inf")
        for raw in ({"width": nan, "height": nan}, {"width": inf, "height": 700}, {"width": 900, "height": 700, "x": nan, "y": nan},
                    {"width": 10 ** 400, "height": 10 ** 400, "x": -10 ** 400, "y": 0}):
            with self.subTest(raw=raw):
                g = window_state.sanitize(raw, BOUNDS)
                self.assertTrue(g is None or {"width", "height"} <= set(g))
        self.assertEqual(window_state.sanitize({"width": 900, "height": 700, "x": nan, "y": 5}, BOUNDS), {"width": 900, "height": 700})

    def test_save_refuses_values_it_could_not_read_back(self):
        f = self.td / "w.json"
        for geom in ({"x": 1, "y": 1, "width": float("nan"), "height": 700}, {"x": 1, "y": 1, "width": 900, "height": float("inf")},
                     {"x": 1, "y": 1, "width": 10 ** 400, "height": 700}, {"width": 900}):
            with self.subTest(geom=geom):
                self.assertFalse(window_state.save(f, geom))
                self.assertFalse(f.exists())
        self.assertTrue(window_state.save(f, {"x": float("nan"), "y": 1, "width": 900, "height": 700}))     # 위치만 틀렸으면 크기는 저장한다
        self.assertEqual(json.loads(f.read_text(encoding="utf-8")), {"schema": 1, "y": 1, "width": 900, "height": 700})
        self.assertEqual(window_state.load(f, BOUNDS), {"width": 900, "height": 700})                      # x 가 없으니 위치는 쓰지 않는다

    def test_open_window_with_a_poisoned_state_file_still_opens_at_the_default_size(self):
        (self.td / "window.json").write_text('{"width": NaN, "height": 1e999, "x": 1, "y": 1}', encoding="utf-8")
        wv = FakeWebview()
        app_window.open_window("http://127.0.0.1:18000/", title="와스크", state_file=self.td / "window.json", storage_path=self.td / "webview",
                               webview=wv, reg=fake_reg(OK_REG), bounds=BOUNDS)
        self.assertEqual((wv.calls[0][2]["width"], wv.calls[0][2]["height"]), window_state.DEFAULT_SIZE)


class AppLockTest(TmpCase):
    def test_mutex_name_depends_on_variant_and_write_root(self):
        a = app_lock.mutex_name(self.paths("dev", "a"))
        self.assertEqual(a, app_lock.mutex_name(self.paths("dev", "a")))
        self.assertNotEqual(a, app_lock.mutex_name(self.paths("prod", "a")))
        self.assertNotEqual(a, app_lock.mutex_name(self.paths("dev", "b")))
        self.assertTrue(a.startswith("Local\\wask-app-dev-"))
        self.assertRegex(a, r"^Local\\[A-Za-z0-9._\\-]+$")

    def test_acquire_and_busy_with_fake(self):
        api = FakeWin32(held=False)
        lock = app_lock.AppLock.acquire("n", api)
        self.assertIsNotNone(lock)
        lock.release(); lock.release()
        self.assertEqual(api.closed, [1])                      # 두 번 놓아도 한 번만 닫는다
        busy = FakeWin32(held=True)
        self.assertIsNone(app_lock.AppLock.acquire("n", busy))
        self.assertEqual(busy.closed, [1])                     # 우리가 연 핸들은 닫는다

    @unittest.skipUnless(WIN, "Windows")
    def test_real_named_mutex_second_acquire_fails_until_released(self):
        name = f"Local\\wask-test-{uuid.uuid4().hex}"
        first = app_lock.AppLock.acquire(name)
        self.assertIsNotNone(first)
        self.assertIsNone(app_lock.AppLock.acquire(name))      # 두 번째(같은 프로세스의 두 번째 호출도) 실패
        first.release()
        again = app_lock.AppLock.acquire(name)
        self.assertIsNotNone(again)
        again.release()

    @unittest.skipUnless(WIN, "Windows")
    def test_real_mutex_blocks_a_second_process(self):
        name = f"Local\\wask-test-{uuid.uuid4().hex}"
        code = ("import sys; sys.path.insert(0, sys.argv[1]); import wask.app_lock as a; "
                "l = a.AppLock.acquire(sys.argv[2]); print('got' if l else 'busy', flush=True); "
                "sys.stdin.readline() if l else None")
        holder = subprocess.Popen([sys.executable, "-X", "utf8", "-c", code, str(HERE), name], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        try:
            self.assertEqual(holder.stdout.readline().strip(), "got")
            self.assertIsNone(app_lock.AppLock.acquire(name))   # 다른 프로세스가 쥐고 있다
            holder.stdin.write("\n"); holder.stdin.flush()
            holder.wait(timeout=20)
        finally:
            holder.kill()
            holder.stdin.close(); holder.stdout.close()
        late = app_lock.AppLock.acquire(name)                    # 쥔 프로세스가 끝나면 얻을 수 있다
        self.assertIsNotNone(late)
        late.release()

    def test_info_roundtrip_and_remove(self):
        f = self.td / "app.json"
        self.assertIsNone(app_lock.read_info(f))
        app_lock.write_info(f, 123, "webview", "http://127.0.0.1:1/")
        info = app_lock.read_info(f)
        self.assertEqual((info["pid"], info["backend"]), (123, "webview"))
        app_lock.remove_info(f); app_lock.remove_info(f)
        self.assertIsNone(app_lock.read_info(f))
        f.write_text('{"schema": 7, "pid": 1}', encoding="utf-8")
        self.assertIsNone(app_lock.read_info(f))

    def test_activate_existing_brings_the_window_of_the_recorded_pid_forward(self):
        f = self.td / "app.json"
        app_lock.write_info(f, 77, "webview", None)
        api = FakeWin32(windows={77: [901, 902], 5: [1]})
        self.assertTrue(app_lock.activate_existing(f, api, wait_s=0))
        self.assertEqual(api.fg, [901])

    def test_activate_existing_waits_for_the_holder_then_gives_up(self):
        f = self.td / "app.json"
        api = FakeWin32()
        now = [0.0]
        sleeps = []
        ok = app_lock.activate_existing(f, api, wait_s=1.0, sleep=lambda s: (sleeps.append(s), now.__setitem__(0, now[0] + s)), clock=lambda: now[0])
        self.assertFalse(ok)
        self.assertGreaterEqual(len(sleeps), 3)
        # 처음엔 정보가 없다가 기다리는 동안 생기면 찾는다
        def later(s):
            app_lock.write_info(f, 9, "edge", None)
            api.windows[9] = [4]
        self.assertTrue(app_lock.activate_existing(f, api, wait_s=5.0, sleep=later, clock=lambda: 0.0))
        self.assertEqual(api.fg, [4])

    def test_activate_existing_without_window_returns_false(self):
        f = self.td / "app.json"
        app_lock.write_info(f, 77, "webview", None)
        self.assertFalse(app_lock.activate_existing(f, FakeWin32(), wait_s=0))

    def test_darwin_uses_the_file_lock(self):
        self.assertIsInstance(app_lock.native_api(MAC_HOST), app_lock.FileLock)


def busy_elsewhere(fd):
    raise BlockingIOError(35, "다른 프로세스가 쥐고 있다")


class FileLockTest(TmpCase):
    """macOS 의 창 단일 인스턴스(`app_lock.FileLock`). 이름→파일과 같은 프로세스의 두 번째 요청은 가짜 flock 으로 어느 OS 에서든 보고,
    진짜 `fcntl.flock` 의 프로세스 사이 배타는 fcntl 이 있는 OS(macOS 러너)에서 본다."""

    def api(self, flock=lambda fd: None, held=None):
        return app_lock.FileLock(self.td / "locks", flock=flock, held=set() if held is None else held)

    def test_lock_file_comes_from_the_mutex_name(self):
        name = app_lock.mutex_name(self.paths("dev", "a"))
        path = self.api().lock_path(name)
        self.assertEqual(path.parent, self.td / "locks")
        self.assertRegex(path.name, r"^Local_wask-app-dev-[0-9a-f]{8}\.lock$")
        self.assertNotEqual(path, self.api().lock_path(app_lock.mutex_name(self.paths("prod", "a"))))

    def test_same_process_second_acquire_is_none_until_release(self):
        held = set()
        first = app_lock.AppLock.acquire("Local\\wask-app-dev-x", self.api(held=held))
        self.assertIsNotNone(first)
        self.assertTrue((self.td / "locks" / "Local_wask-app-dev-x.lock").is_file())
        self.assertIsNone(app_lock.AppLock.acquire("Local\\wask-app-dev-x", self.api(held=held)))
        self.assertIsNotNone(app_lock.AppLock.acquire("Local\\wask-app-prod-x", self.api(held=held)))      # 다른 이름은 막지 않는다
        first.release(); first.release()
        again = app_lock.AppLock.acquire("Local\\wask-app-dev-x", self.api(held=held))
        self.assertIsNotNone(again)
        again.release()

    def test_held_by_another_process_is_none_and_other_errors_raise(self):
        self.assertIsNone(app_lock.AppLock.acquire("Local\\n", self.api(flock=busy_elsewhere)))

        def no_locks(fd):
            raise OSError(77, "ENOLCK")
        with self.assertRaises(OSError):
            app_lock.AppLock.acquire("Local\\n", self.api(flock=no_locks))

    def test_no_window_to_bring_forward(self):
        f = self.td / "app.json"
        app_lock.write_info(f, os.getpid(), "webview", None)
        self.assertFalse(app_lock.activate_existing(f, self.api(), wait_s=0))

    @unittest.skipIf(WIN, "fcntl.flock 이 있는 OS(macOS)")
    def test_real_flock_blocks_a_second_process_until_it_exits(self):
        name = f"Local\\wask-test-{uuid.uuid4().hex}"
        locks = self.td / "locks"
        code = ("import sys; sys.path.insert(0, sys.argv[1]); import wask.app_lock as a; "
                "l = a.AppLock.acquire(sys.argv[2], a.FileLock(sys.argv[3])); print('got' if l else 'busy', flush=True); "
                "sys.stdin.readline() if l else None")
        holder = subprocess.Popen([sys.executable, "-X", "utf8", "-c", code, str(HERE), name, str(locks)],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        try:
            self.assertEqual(holder.stdout.readline().strip(), "got")
            self.assertIsNone(app_lock.AppLock.acquire(name, app_lock.FileLock(locks)))      # 다른 프로세스가 쥐고 있다
            holder.stdin.write("\n"); holder.stdin.flush()
            holder.wait(timeout=20)
        finally:
            holder.kill()
            holder.stdin.close(); holder.stdout.close()
        late = app_lock.AppLock.acquire(name, app_lock.FileLock(locks))                     # 쥔 프로세스가 끝나면 얻을 수 있다
        self.assertIsNotNone(late)
        self.assertIsNone(app_lock.AppLock.acquire(name, app_lock.FileLock(locks)))         # 같은 프로세스의 두 번째 요청도 막는다
        late.release()


# ---------------------------------------------------------------- pywebview 창(가짜 webview)
class _Events(list):
    def __iadd__(self, fn):
        self.append(fn)
        return self


class FakeWindow:
    def __init__(self, geom):
        self.x, self.y, self.width, self.height = geom
        self.events = mock.Mock(shown=_Events(), closing=_Events())


class FakeWebview:
    def __init__(self, closing_geom=(15, 25, 1100, 760), show=True, start_error=None, handler_error=False, error_after_show=None):
        self.calls, self.start_kw, self.window = [], None, None
        self.closing_geom, self.show, self.start_error, self.handler_error = closing_geom, show, start_error, handler_error
        self.error_after_show = error_after_show
        self.settings = {"OPEN_EXTERNAL_LINKS_IN_BROWSER": True}

    def create_window(self, title, url, **kw):
        self.calls.append((title, url, kw))
        self.window = FakeWindow(self.closing_geom)
        return self.window

    def start(self, **kw):
        self.start_kw = kw
        if self.start_error:
            raise self.start_error
        if self.show:
            for fn in self.window.events.shown:
                fn()
        if self.error_after_show:
            raise self.error_after_show
        for fn in self.window.events.closing:
            fn()


class OpenWindowTest(TmpCase):
    def open(self, wv, reg=None, bounds=BOUNDS, icon=None, **kw):
        return app_window.open_window("http://127.0.0.1:18000/", title=kw.pop("title", "와스크"), state_file=self.td / "window.json",
                                      storage_path=self.td / "webview", icon=icon, webview=wv, reg=reg or fake_reg(OK_REG), bounds=bounds, **kw)

    def test_window_arguments(self):
        wv = FakeWebview()
        self.open(wv)
        title, url, kw = wv.calls[0]
        self.assertEqual((title, url), ("와스크", "http://127.0.0.1:18000/"))
        self.assertEqual((kw["width"], kw["height"]), window_state.DEFAULT_SIZE)
        self.assertNotIn("x", kw)                                   # 저장값이 없으면 OS 가 놓는다
        self.assertIs(wv.start_kw["private_mode"], False)           # localStorage(테마 등)가 이어진다
        self.assertEqual(wv.start_kw["storage_path"], str(self.td / "webview"))
        self.assertNotIn("icon", wv.start_kw)
        self.assertTrue((self.td / "webview").is_dir())

    def test_external_link_setting_is_left_alone(self):
        wv = FakeWebview()
        self.open(wv)
        self.assertEqual(wv.settings, {"OPEN_EXTERNAL_LINKS_IN_BROWSER": True})     # False 로 바꾸면 대시보드 창이 팝업 주소로 이동한다

    def test_icon_only_when_the_file_exists(self):
        ico = self.td / "wask.ico"
        wv = FakeWebview()
        self.open(wv, icon=ico)
        self.assertNotIn("icon", wv.start_kw)
        ico.write_bytes(b"\0")
        wv = FakeWebview()
        self.open(wv, icon=ico)
        self.assertEqual(wv.start_kw["icon"], str(ico))

    def test_geometry_saved_on_closing_and_restored_next_time(self):
        self.open(FakeWebview(closing_geom=(15, 25, 1100, 760)))
        self.assertEqual(window_state.load(self.td / "window.json", BOUNDS), {"width": 1100, "height": 760, "x": 15, "y": 25})
        wv = FakeWebview()
        self.open(wv)
        self.assertEqual(wv.calls[0][2]["x"], 15)
        self.assertEqual((wv.calls[0][2]["width"], wv.calls[0][2]["height"]), (1100, 760))

    def test_offscreen_saved_position_is_corrected_on_open(self):
        window_state.save(self.td / "window.json", {"x": 9000, "y": 9000, "width": 1000, "height": 700})
        wv = FakeWebview()
        self.open(wv)
        self.assertNotIn("x", wv.calls[0][2])
        self.assertEqual(wv.calls[0][2]["width"], 1000)

    def test_minimized_close_does_not_overwrite_saved_state(self):
        window_state.save(self.td / "window.json", {"x": 15, "y": 25, "width": 1100, "height": 760})
        self.open(FakeWebview(closing_geom=(-32000, -32000, 160, 28)))
        self.assertEqual(window_state.load(self.td / "window.json", BOUNDS)["width"], 1100)

    def test_save_error_never_blocks_closing(self):
        with mock.patch.object(window_state, "save", side_effect=RuntimeError("디스크")):
            self.open(FakeWebview())                                   # 예외 없이 끝난다

    def test_webview2_missing_is_checked_before_pywebview_is_touched(self):
        wv = FakeWebview()
        with mock.patch.object(app_window, "import_webview", side_effect=AssertionError("pywebview 를 불렀다")):
            with self.assertRaises(app_window.Unavailable) as cm:
                app_window.open_window("u", title="t", state_file=self.td / "w.json", storage_path=self.td / "s", reg=fake_reg(DOTNET_ONLY),
                                       host=WIN_HOST)
        self.assertIn("WebView2", str(cm.exception))
        self.assertEqual(wv.calls, [])

    def test_darwin_opens_without_the_webview2_registry(self):
        """macOS 의 pywebview 는 WKWebView 를 쓴다: Windows 레지스트리에 WebView2 가 없다는 답이어도 창을 연다(읽지도 않는다)."""
        wv = FakeWebview()
        self.open(wv, reg=lambda *a: self.fail("macOS 에서 레지스트리를 읽었다"), host=MAC_HOST)
        self.assertEqual(wv.calls[0][:2], ("와스크", "http://127.0.0.1:18000/"))

    def test_pywebview_not_installed_is_unavailable(self):
        with mock.patch.dict(sys.modules, {"webview": None}):             # import webview → ImportError
            with self.assertRaises(app_window.Unavailable) as cm:
                app_window.open_window("u", title="t", state_file=self.td / "w.json", storage_path=self.td / "s", reg=fake_reg(OK_REG))
        self.assertIn("pywebview", str(cm.exception))

    def test_start_failure_and_no_window_shown_are_unavailable(self):
        with self.assertRaises(app_window.Unavailable) as cm:
            self.open(FakeWebview(start_error=RuntimeError("pythonnet")))
        self.assertIn("pythonnet", str(cm.exception))
        with self.assertRaises(app_window.Unavailable):
            self.open(FakeWebview(show=False))                            # start 가 창 없이 돌아오면 성공으로 보지 않는다

    def test_error_after_the_window_was_shown_is_not_unavailable(self):
        """창이 이미 떴으면 `Unavailable` 이 아니다(호출한 쪽이 폴백해 같은 대시보드 창을 하나 더 열면 안 된다)."""
        with self.assertRaises(app_window.ShownError) as cm:
            self.open(FakeWebview(error_after_show=RuntimeError("렌더러가 죽었다")))
        self.assertIn("렌더러가 죽었다", str(cm.exception))
        self.assertNotIsInstance(cm.exception, app_window.Unavailable)


# ---------------------------------------------------------------- 서비스 시작과 대기
class ServiceStartTest(TmpCase):
    WEIRD = "D:\\내 폴더 & $(calc) %PATH% ^x"

    def test_spawn_passes_an_argument_list_without_a_shell(self):
        """공백·한글·`&`·`$(calc)`·`%` 가 든 --data-dir 도 한 인자로 간다: 인자 배열이고 shell 을 쓰지 않는다."""
        calls = []
        app.spawn_service(self.paths(), ["--data-dir", self.WEIRD], ["--fake"], popen=lambda cmd, **kw: calls.append((cmd, kw)) or mock.Mock(pid=1))
        cmd, kw = calls[0]
        self.assertIsInstance(cmd, list)
        self.assertEqual(cmd[cmd.index("--data-dir") + 1], self.WEIRD)
        self.assertEqual(cmd.count(self.WEIRD), 1)
        self.assertFalse(kw.get("shell"))
        self.assertNotIn("shell", kw)
        tree = ast.parse((HERE / "wask" / "app.py").read_text(encoding="utf-8"))
        self.assertFalse([k for n in ast.walk(tree) if isinstance(n, ast.Call) for k in n.keywords if k.arg == "shell"], "shell= 인자를 쓰지 않는다")

    @unittest.skipUnless(WIN, "Windows 인자 인용")
    def test_real_process_receives_the_weird_data_dir_as_one_argument(self):
        code = "import sys, json; print(json.dumps(sys.argv[1:]))"
        r = subprocess.run([sys.executable, "-X", "utf8", "-c", code, "--data-dir", self.WEIRD, "--fake"], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(json.loads(r.stdout), ["--data-dir", self.WEIRD, "--fake"])

    def test_spawn_retry_only_for_access_denied_and_other_errors_are_service_errors(self):
        seen = []

        def missing(cmd, **kw):
            seen.append(kw["creationflags"])
            raise FileNotFoundError(2, "python 을 찾지 못했다")
        with self.assertRaises(app.ServiceError) as cm:
            app.spawn_service(self.paths(), popen=missing, host=WIN_HOST)
        self.assertEqual(len(seen), 1)                                  # 플래그와 무관한 오류는 다시 시도하지 않는다
        self.assertIn("FileNotFoundError", str(cm.exception))
        self.assertIn("service.log", str(cm.exception))

        seen.clear()

        def perm(cmd, **kw):
            seen.append(kw["creationflags"])
            raise PermissionError(13, "실행 권한이 없다")                # errno 13 은 breakaway 거부(오류 5)가 아니다
        with self.assertRaises(app.ServiceError):
            app.spawn_service(self.paths(), popen=perm, host=WIN_HOST)
        self.assertEqual(len(seen), 1)

    def test_spawn_retry_failure_is_a_service_error_with_the_log_path(self):
        seen = []

        def denied(cmd, **kw):
            seen.append(kw["creationflags"])
            err = OSError(13, "접근 거부", None, 5) if WIN else OSError(5, "접근 거부")
            raise err
        with self.assertRaises(app.ServiceError) as cm:
            app.spawn_service(self.paths(), popen=denied, host=WIN_HOST)
        self.assertEqual(len(seen), 2)                                  # 접근 거부(오류 5)는 breakaway 없이 한 번 더
        self.assertFalse(seen[1] & app.CREATE_BREAKAWAY_FROM_JOB)
        self.assertIn(str(self.paths().log_dir / "service.log"), str(cm.exception))

    def test_spawn_failure_reaches_the_user_through_run(self):
        notes = []
        d = app.Deps(acquire=lambda n: mock.Mock(release=lambda: None), open_webview=lambda *a, **k: self.fail("창을 열면 안 된다"),
                     ensure_service=lambda *a, **k: app.ensure_service(*a, **k, read=lambda p: None, held_by=lambda p: None,
                                                                         spawn=lambda *x: app.spawn_service(*x, popen=lambda c, **kw: (_ for _ in ()).throw(FileNotFoundError(2, "없다")))),
                     say=lambda m: None, pid=1)
        rc = app.run(self.paths(), deps=d, notify=lambda t, x: notes.append(x))
        self.assertEqual(rc, 1)
        self.assertIn("서비스를 시작하지 못했습니다", notes[0])
    def test_service_command(self):
        cmd = app.service_command(["--data-dir", "D"], ["--fake"])
        self.assertEqual(cmd[0], wp.mcp_python())
        self.assertEqual(cmd[1:7], ["-X", "utf8", "-m", "wask", "serve", "--data-dir"])
        self.assertEqual(cmd[-1], "--fake")

    def test_spawn_is_detached_windowless_with_explicit_stdio(self):
        p = self.paths()
        calls = []

        class P:
            pid = 4
        def popen(cmd, **kw):
            calls.append((cmd, kw))
            return P()
        app.spawn_service(p, ["--variant", "dev"], ["--fake"], popen=popen, environ={"A": "1"}, host=WIN_HOST)
        cmd, kw = calls[0]
        flags = kw["creationflags"]
        self.assertTrue(flags & app.CREATE_NO_WINDOW)
        self.assertTrue(flags & app.CREATE_NEW_PROCESS_GROUP)
        self.assertFalse(flags & 0x8)                                  # DETACHED_PROCESS 는 콘솔 자식마다 창이 뜨게 한다
        self.assertIs(kw["stdin"], subprocess.DEVNULL)
        self.assertIs(kw["stderr"], subprocess.STDOUT)
        self.assertEqual(Path(kw["cwd"]), p.shell_dir)
        self.assertEqual(kw["env"]["PYTHONUTF8"], "1")
        self.assertEqual(kw["env"]["A"], "1")
        self.assertTrue((p.log_dir / "service.log").is_file())
        self.assertIn("서비스를 시작합니다", (p.log_dir / "service.log").read_text(encoding="utf-8"))
        self.assertTrue(kw["stdout"].closed)                           # 우리 쪽 핸들은 닫는다(자식이 물려받은 것만 남는다)

    def test_spawn_retries_without_job_breakaway(self):
        seen = []

        def popen(cmd, **kw):
            seen.append(kw["creationflags"])
            if kw["creationflags"] & app.CREATE_BREAKAWAY_FROM_JOB:
                raise PermissionError(5, "job 이 허용하지 않는다")
            return mock.Mock(pid=1)
        app.spawn_service(self.paths(), popen=popen, host=WIN_HOST)
        self.assertEqual(len(seen), 2)
        self.assertFalse(seen[1] & app.CREATE_BREAKAWAY_FROM_JOB)

    def test_darwin_spawn_has_no_creation_flags_and_a_new_session(self):
        """macOS 의 Popen 은 creationflags 를 받지 않는다(ValueError): 새 세션으로 띄우고, 다시 시도할 플래그가 없으니 한 번만 시도한다."""
        p = self.paths()
        calls = []

        def popen(cmd, **kw):
            calls.append(kw)
            return mock.Mock(pid=4)
        app.spawn_service(p, ["--variant", "dev"], ["--fake"], popen=popen, environ={"A": "1"}, host=MAC_HOST)
        kw = calls[0]
        self.assertNotIn("creationflags", kw)
        self.assertIs(kw["start_new_session"], True)
        self.assertIs(kw["stdin"], subprocess.DEVNULL)
        self.assertEqual(Path(kw["cwd"]), p.shell_dir)
        self.assertTrue(kw["stdout"].closed)

        calls.clear()

        def denied(cmd, **kw):
            calls.append(kw)
            raise OSError(5, "입출력 오류")                              # POSIX 의 errno 5 는 EIO 다(Windows 의 접근 거부와 다르다)
        with self.assertRaises(app.ServiceError):
            app.spawn_service(p, popen=denied, host=MAC_HOST)
        self.assertEqual(len(calls), 1)

    def clock(self):
        self.now = 0.0
        return (lambda: self.now), (lambda s: setattr(self, "now", self.now + s))

    def test_wait_returns_when_service_json_appears(self):
        clock, sleep = self.clock()
        answers = iter([None, None, {"url": "http://127.0.0.1:1/", "pid": 5}])
        d = app.wait_for_service(self.paths(), None, timeout=10, read=lambda p: next(answers), sleep=sleep, clock=clock)
        self.assertEqual(d["pid"], 5)

    def test_wait_times_out(self):
        clock, sleep = self.clock()
        with self.assertRaises(app.ServiceError) as cm:
            app.wait_for_service(self.paths(), None, timeout=2, read=lambda p: None, sleep=sleep, clock=clock)
        self.assertIn("2초", str(cm.exception))
        self.assertIn("service.log", str(cm.exception))
        self.assertGreaterEqual(self.now, 2)

    def test_wait_fails_fast_when_the_spawned_service_exits(self):
        clock, sleep = self.clock()
        proc = mock.Mock(poll=lambda: 2)
        with self.assertRaises(app.ServiceError) as cm:
            app.wait_for_service(self.paths(), proc, timeout=60, read=lambda p: None, sleep=sleep, clock=clock)
        self.assertIn("종료 코드 2", str(cm.exception))
        self.assertLess(self.now, 1)

    def test_exit_code_3_means_another_service_is_starting_so_keep_waiting(self):
        clock, sleep = self.clock()
        answers = iter([None, None, {"url": "http://127.0.0.1:2/"}])
        d = app.wait_for_service(self.paths(), mock.Mock(poll=lambda: 3), timeout=10, read=lambda p: next(answers), sleep=sleep, clock=clock)
        self.assertEqual(d["url"], "http://127.0.0.1:2/")

    def test_service_without_dashboard_is_an_error(self):
        with self.assertRaises(app.ServiceError):
            app.wait_for_service(self.paths(), None, timeout=1, read=lambda p: {"url": None, "port": None})
        with self.assertRaises(app.ServiceError):
            app.ensure_service(self.paths(), read=lambda p: {"url": None}, spawn=self.fail)

    def test_running_service_is_reused_without_spawn(self):
        d = app.ensure_service(self.paths(), read=lambda p: {"url": "http://127.0.0.1:3/", "pid": 8}, spawn=self.fail, say=lambda m: None)
        self.assertEqual(d["pid"], 8)

    def test_missing_service_is_spawned_once_and_awaited(self):
        clock, sleep = self.clock()
        spawned = []
        answers = iter([None, None, {"url": "http://127.0.0.1:4/"}])
        d = app.ensure_service(self.paths(), ["--f"], ["--x"], wait_s=10, read=lambda p: next(answers), held_by=lambda p: None,
                               spawn=lambda *a: (spawned.append(a), mock.Mock(poll=lambda: None))[1], sleep=sleep, clock=clock, say=lambda m: None)
        self.assertEqual(len(spawned), 1)
        self.assertEqual(spawned[0][1:], (["--f"], ["--x"]))
        self.assertEqual(d["url"], "http://127.0.0.1:4/")

    def test_service_that_is_still_starting_is_not_spawned_again(self):
        clock, sleep = self.clock()
        answers = iter([None, {"url": "http://127.0.0.1:5/"}])
        d = app.ensure_service(self.paths(), read=lambda p: next(answers), held_by=lambda p: {"pid": 1}, spawn=self.fail,
                               sleep=sleep, clock=clock, say=lambda m: None)
        self.assertEqual(d["url"], "http://127.0.0.1:5/")


# ---------------------------------------------------------------- 폴백 사슬과 흐름(run)
class FakeProc:
    def __init__(self, pid=4242, rc=0, early=True):
        self.pid, self.rc, self.early = pid, rc, early
        self.waits = []

    def wait(self, timeout=None):
        self.waits.append(timeout)
        if timeout is not None and not self.early:
            raise subprocess.TimeoutExpired("msedge", timeout)
        return self.rc


class RunTest(TmpCase):
    SERVICE = {"url": "http://127.0.0.1:18000/", "pid": 7, "service": "WowAskService-dev"}

    def deps(self, **over):
        self.events = []
        lock = mock.Mock(release=lambda: self.events.append("release"))
        base = dict(
            acquire=lambda name: (self.events.append(("acquire", name)), lock)[1],
            activate=lambda info: self.events.append("activate") or True,
            ensure_service=lambda *a, **k: (self.events.append("service"), self.SERVICE)[1],
            open_webview=lambda url, **k: self.events.append(("webview", url, k["title"], k["icon"])),
            open_edge=lambda url, paths: (self.events.append(("edge", url)), FakeProc())[1],
            open_browser=lambda url: self.events.append(("browser", url)),
            say=lambda m: self.events.append(("say", m)),
            pid=555)
        base.update(over)
        return app.Deps(**base)

    def kinds(self):
        return [e[0] if isinstance(e, tuple) else e for e in self.events if not (isinstance(e, tuple) and e[0] == "say")]

    def run_app(self, deps, paths=None, **kw):
        notes = []
        rc = app.run(paths or self.paths(), deps=deps, notify=lambda t, x: notes.append((t, x)), **kw)
        return rc, notes

    def test_normal_flow_opens_webview_with_the_title_and_releases_everything(self):
        p = self.paths()
        rc, notes = self.run_app(self.deps(), p)
        self.assertEqual((rc, notes), (0, []))
        self.assertEqual(self.kinds(), ["acquire", "service", "webview", "release"])
        web = [e for e in self.events if isinstance(e, tuple) and e[0] == "webview"][0]
        self.assertEqual(web[1:], ("http://127.0.0.1:18000/", "와스크 (dev)", None))
        self.assertFalse(p.app_info_file.exists())                    # 끝나면 정보 파일을 지운다

    def test_open_path_is_appended_to_the_dashboard_address(self):
        """트레이의 `모델 선택…` 이 쓰는 `--open-path`: 창으로 가는 주소는 대시보드 주소 뒤에 경로가 정확히 한 번 붙은 것이다."""
        for open_path, want in (("/?view=providers", "http://127.0.0.1:18000/?view=providers"), ("?view=providers", "http://127.0.0.1:18000/?view=providers"),
                                ("", "http://127.0.0.1:18000/")):
            rc, notes = self.run_app(self.deps(), self.paths(), open_path=open_path)
            self.assertEqual((rc, notes), (0, []))
            web = [e for e in self.events if isinstance(e, tuple) and e[0] == "webview"][0]
            self.assertEqual(web[1], want, open_path)

    def test_open_path_cannot_change_the_host_of_the_window_address(self):
        import urllib.parse
        for open_path, want in (("//evil.com", "http://127.0.0.1:18000/evil.com"), ("///evil.com/x", "http://127.0.0.1:18000/evil.com/x"),
                                ("@evil.com", "http://127.0.0.1:18000/@evil.com"), ("/", "http://127.0.0.1:18000/")):
            self.run_app(self.deps(), self.paths(), open_path=open_path)
            web = [e for e in self.events if isinstance(e, tuple) and e[0] == "webview"][0]
            self.assertEqual(web[1], want, open_path)
            parts = urllib.parse.urlsplit(web[1])
            self.assertEqual((parts.scheme, parts.hostname, parts.port), ("http", "127.0.0.1", 18000), open_path)

    def test_title_per_variant(self):
        self.assertEqual(app.title_for("prod"), "와스크")
        self.assertEqual(app.title_for("dev"), "와스크 (dev)")
        rc, _ = self.run_app(self.deps(), self.paths("prod"))
        self.assertIn(("webview", "http://127.0.0.1:18000/", "와스크", None), self.events)

    def test_icon_is_passed_when_it_exists(self):
        p = self.paths()
        p.icon_file.parent.mkdir(parents=True, exist_ok=True)
        p.icon_file.write_bytes(b"\0")
        self.run_app(self.deps(), p)
        self.assertIn(("webview", "http://127.0.0.1:18000/", "와스크 (dev)", p.icon_file), self.events)

    def test_app_info_names_this_process_while_the_window_is_open(self):
        p = self.paths()
        seen = {}
        self.run_app(self.deps(open_webview=lambda url, **k: seen.update(app_lock.read_info(p.app_info_file) or {})), p)
        self.assertEqual((seen["pid"], seen["backend"]), (555, "webview"))

    def test_second_instance_activates_the_existing_window_and_exits_ok(self):
        d = self.deps(acquire=lambda name: None, ensure_service=self.fail, open_webview=self.fail, open_edge=self.fail, open_browser=self.fail)
        rc, notes = self.run_app(d)
        self.assertEqual(rc, 0)
        self.assertIn("activate", self.events)
        self.assertEqual(notes, [])

    def test_stale_app_info_is_cleared_after_taking_the_lock(self):
        p = self.paths()
        app_lock.write_info(p.app_info_file, 999, "webview", None)       # 이전 실행이 남긴 낡은 정보
        seen = []
        self.run_app(self.deps(ensure_service=lambda *a, **k: (seen.append(app_lock.read_info(p.app_info_file)), self.SERVICE)[1]), p)
        self.assertEqual(seen, [None])

    def test_service_failure_notifies_and_releases_the_lock(self):
        def boom(*a, **k):
            raise app.ServiceError("서비스를 못 띄웠다")
        rc, notes = self.run_app(self.deps(ensure_service=boom, open_webview=self.fail))
        self.assertEqual(rc, 1)
        self.assertEqual(notes[0][1], "서비스를 못 띄웠다")
        self.assertEqual(self.kinds(), ["acquire", "release"])

    def test_unexpected_error_still_releases_the_lock_and_info(self):
        p = self.paths()

        def boom(url, **k):
            raise RuntimeError("창 코드 버그")
        with self.assertRaises(RuntimeError):
            self.run_app(self.deps(open_webview=boom), p)
        self.assertIn("release", self.events)
        self.assertFalse(p.app_info_file.exists())

    def test_webview2_missing_falls_back_to_edge(self):
        """수용 기준 (2): WebView2 없음을 흉내 낸 조회에서 폴백으로 간다(진짜 open_window, 가짜 레지스트리, WebView2 를 확인하는 Windows 호스트)."""
        wv = FakeWebview()
        p = self.paths()

        def real_window(url, **k):
            return app_window.open_window(url, webview=wv, reg=fake_reg(DOTNET_ONLY), bounds=BOUNDS, host=WIN_HOST, **k)
        rc, _ = self.run_app(self.deps(open_webview=real_window), p)
        self.assertEqual(rc, 0)
        self.assertEqual(self.kinds(), ["acquire", "service", "edge", "release"])
        self.assertEqual(wv.calls, [])                                     # pywebview 는 만들어지지도 않았다
        say = [e[1] for e in self.events if isinstance(e, tuple) and e[0] == "say"]
        self.assertTrue(any("webview 방식을 쓸 수 없습니다" in m and webview2.INSTALL_URL in m for m in say))

    def test_pywebview_missing_falls_back_to_edge(self):
        def no_pywebview(url, **k):
            raise app_window.Unavailable("pywebview 를 불러오지 못했습니다")
        rc, _ = self.run_app(self.deps(open_webview=no_pywebview))
        self.assertEqual((rc, self.kinds()), (0, ["acquire", "service", "edge", "release"]))

    def test_error_after_the_window_was_shown_does_not_open_another_window(self):
        def shown_then_dies(url, **k):
            raise app_window.ShownError("창을 연 뒤 pywebview 가 오류로 끝났습니다(RuntimeError: x)")
        rc, notes = self.run_app(self.deps(open_webview=shown_then_dies, open_edge=self.fail, open_browser=self.fail))
        self.assertEqual((rc, notes), (0, []))
        self.assertEqual(self.kinds(), ["acquire", "service", "release"])
        self.assertTrue([e for e in self.events if isinstance(e, tuple) and e[0] == "say" and "pywebview 가 오류로 끝났습니다" in e[1]])

    def test_unavailable_before_the_window_still_falls_back(self):
        rc, _ = self.run_app(self.deps(open_webview=lambda url, **k: (_ for _ in ()).throw(app_window.Unavailable("x"))))
        self.assertEqual(self.kinds(), ["acquire", "service", "edge", "release"])

    BAD_URLS = ("http://evil.example/", "https://127.0.0.1:18000/", "http://127.0.0.1/", "http://127.0.0.1:0/", "http://127.0.0.1:99999/",
                "http://127.0.0.1:18000", "http://127.0.0.1:18000/ --no-sandbox", "http://127.0.0.1:18000/\" --x", "http://u:p@127.0.0.1:18000/",
                "http://127.0.0.1.evil.example:18000/", "file:///C:/Windows/System32/calc.exe", "javascript:alert(1)", "", None, 18000, ["http://127.0.0.1:1/"])

    def test_dashboard_url_is_checked_before_any_window_or_browser(self):
        for bad in self.BAD_URLS:
            with self.subTest(url=bad):
                svc = {"url": bad, "pid": 7}
                rc, notes = self.run_app(self.deps(ensure_service=lambda *a, **k: svc, open_webview=self.fail, open_edge=self.fail, open_browser=self.fail))
                self.assertEqual(rc, 1)
                self.assertIn("올바르지 않아", notes[0][1])
                self.assertNotIn("webview", self.kinds())

    def test_no_window_also_checks_the_url(self):
        out = []
        with mock.patch("builtins.print", side_effect=lambda *a, **k: out.append(a)):
            rc, notes = self.run_app(self.deps(ensure_service=lambda *a, **k: {"url": "http://evil.example/"}), no_window=True)
        self.assertEqual((rc, out), (1, []))
        self.assertIn("올바르지 않아", notes[0][1])

    def test_good_urls_pass(self):
        for good in ("http://127.0.0.1:1/", "http://127.0.0.1:18000/", "http://127.0.0.1:65535/"):
            self.assertEqual(app.dashboard_url({"url": good}), good)

    def test_second_instance_that_finds_no_window_tells_the_user(self):
        d = self.deps(acquire=lambda name: None, activate=lambda info: False, ensure_service=self.fail, open_webview=self.fail)
        rc, notes = self.run_app(d)
        self.assertEqual(rc, 0)                                        # 종료 코드는 0 이다(둘째 실행은 실패가 아니다)
        self.assertEqual(len(notes), 1)
        self.assertIn("이미 실행 중이거나 시작하는 중", notes[0][1])
        self.assertIn("window.log", notes[0][1])

    def test_open_browser_does_not_ignore_a_false_return(self):
        with self.assertRaises(app_window.Unavailable):
            app.open_browser("http://127.0.0.1:1/", opener=lambda url: False)
        calls = []
        app.open_browser("http://127.0.0.1:1/", opener=lambda url: calls.append(url) or True)
        self.assertEqual(calls, ["http://127.0.0.1:1/"])
        rc, notes = self.run_app(self.deps(open_webview=lambda url, **k: (_ for _ in ()).throw(app_window.Unavailable("x")),
                                           open_edge=lambda url, paths: (_ for _ in ()).throw(app_window.Unavailable("x")),
                                           open_browser=lambda url: app.open_browser(url, opener=lambda u: False)))
        self.assertEqual(rc, 1)
        self.assertIn("주소를 브라우저에 직접 붙여 넣으세요", notes[0][1])

    def test_edge_is_started_with_the_private_profile_and_app_flags_without_a_shell(self):
        calls = []
        p = self.paths()
        app.open_edge("http://127.0.0.1:18000/", p, find=lambda reg: "C:\\Edge dir\\msedge.exe", popen=lambda cmd, **kw: calls.append((cmd, kw)) or mock.Mock(pid=3))
        cmd, kw = calls[0]
        self.assertIsInstance(cmd, list)
        self.assertEqual(cmd[0], "C:\\Edge dir\\msedge.exe")
        self.assertIn("--app=http://127.0.0.1:18000/", cmd)
        self.assertIn(f"--user-data-dir={p.edge_profile_dir}", cmd)                # 사용자의 Edge 프로필과 섞지 않는다
        self.assertIn("--no-first-run", cmd)
        self.assertNotIn("shell", kw)
        self.assertIs(kw["stdin"], subprocess.DEVNULL)
        self.assertTrue(p.edge_profile_dir.is_dir())

    def test_app_browser_command_per_host(self):
        """Windows 는 msedge 의 명령 그대로, macOS 는 같은 창 모드 인자의 Chrome 계열 명령이다(둘 다 인자 배열, 전용 프로필)."""
        p = self.paths()
        url = "http://127.0.0.1:18000/"
        for host, exe, tail in ((WIN_HOST, "C:\\E\\msedge.exe", ["--no-default-browser-check"]),
                                (MAC_HOST, "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", [])):
            calls = []
            app.open_edge(url, p, find=lambda reg: exe, host=host, popen=lambda cmd, **kw: calls.append(cmd) or mock.Mock(pid=3))
            self.assertEqual(calls, [[exe, f"--app={url}", f"--user-data-dir={p.edge_profile_dir}", "--no-first-run", *tail]], host.id)

    def test_missing_or_broken_app_browser_is_unavailable(self):
        for host in (WIN_HOST, MAC_HOST):
            with self.assertRaises(app_window.Unavailable):
                app.open_edge("http://127.0.0.1:1/", self.paths(), find=lambda reg: None, host=host, popen=self.fail)
            with self.assertRaises(app_window.Unavailable):
                app.open_edge("http://127.0.0.1:1/", self.paths(), find=lambda reg: "/x/b", host=host,
                              popen=lambda *a, **k: (_ for _ in ()).throw(FileNotFoundError(2, "없다")))

    def test_app_window_is_refused_only_off_windows_and_macos(self):
        """기본 Deps(실제 실행)로 부르면 Windows·macOS 가 아닌 OS 에서는 종료 코드 2 로 알린다. macOS 는 이 관문을 지난다
        (여기서는 뒤의 --backend 검사에서 멈추게 해 실제 창·서비스에 닿지 않는다)."""
        notes = []
        rc = app.run(self.paths(), host=OTHER_HOST, notify=lambda t, x: notes.append(x))
        self.assertEqual((rc, notes), (app.EXIT_USAGE, ["앱 창은 Windows 와 macOS 에서만 지원합니다"]))
        for host in (WIN_HOST, MAC_HOST):
            notes.clear()
            rc = app.run(self.paths(), host=host, backend="nonsense", notify=lambda t, x: notes.append(x))
            self.assertEqual((rc, notes), (app.EXIT_USAGE, ["알 수 없는 --backend 값: nonsense"]), host.id)

    def test_no_edge_falls_back_to_browser_tab(self):
        def no_webview(url, **k):
            raise app_window.Unavailable("x")

        def no_edge(url, paths):
            raise app_window.Unavailable("msedge 를 찾지 못했습니다")
        rc, notes = self.run_app(self.deps(open_webview=no_webview, open_edge=no_edge))
        self.assertEqual((rc, notes), (0, []))
        self.assertEqual(self.kinds(), ["acquire", "service", "browser", "release"])

    def test_nothing_works_reports_the_address(self):
        def no(*a, **k):
            raise app_window.Unavailable("x")
        rc, notes = self.run_app(self.deps(open_webview=no, open_edge=no, open_browser=no))
        self.assertEqual(rc, 1)
        self.assertIn("http://127.0.0.1:18000/", notes[0][1])

    def test_backend_option_picks_a_single_method(self):
        for backend, kind in (("webview", "webview"), ("edge", "edge"), ("browser", "browser")):
            rc, _ = self.run_app(self.deps(), backend=backend)
            self.assertEqual(self.kinds(), ["acquire", "service", kind, "release"], backend)
        # 고른 방식이 안 되면 다른 방식으로 넘어가지 않는다
        def no(*a, **k):
            raise app_window.Unavailable("x")
        rc, _ = self.run_app(self.deps(open_webview=no), backend="webview")
        self.assertEqual(rc, 1)
        self.assertNotIn("edge", self.kinds())
        rc, notes = self.run_app(self.deps(), backend="nonsense")
        self.assertEqual(rc, 2)

    def test_edge_that_dies_with_an_error_right_away_falls_to_browser(self):
        rc, _ = self.run_app(self.deps(open_webview=lambda url, **k: (_ for _ in ()).throw(app_window.Unavailable("x")),
                                       open_edge=lambda url, paths: FakeProc(rc=9, early=True)))
        self.assertEqual((rc, self.kinds()), (0, ["acquire", "service", "browser", "release"]))

    def test_edge_window_keeps_the_lock_while_it_is_open(self):
        proc = FakeProc(early=False)                                   # 3초가 지나도 안 끝난다 = 창이 열려 있다
        p = self.paths()
        info = {}

        def edge(url, paths):
            return proc
        orig = proc.wait

        def wait(timeout=None):
            if timeout is None:
                info.update(app_lock.read_info(p.app_info_file) or {})  # 창이 열려 있는 동안의 정보
            return orig(timeout)
        proc.wait = wait
        rc, _ = self.run_app(self.deps(open_webview=lambda url, **k: (_ for _ in ()).throw(app_window.Unavailable("x")), open_edge=edge), p)
        self.assertEqual(rc, 0)
        self.assertEqual(proc.waits, [app.EDGE_EARLY_EXIT_S, None])
        self.assertEqual((info["pid"], info["backend"]), (4242, "edge"))

    def test_no_window_checks_the_service_only(self):
        out = []
        with mock.patch("builtins.print", side_effect=lambda *a, **k: out.append(a)):
            rc, _ = self.run_app(self.deps(acquire=self.fail), no_window=True)
        self.assertEqual(rc, 0)
        self.assertEqual(out, [("http://127.0.0.1:18000/",)])
        self.assertEqual(self.kinds(), ["service"])

    def test_forward_and_serve_args_reach_ensure_service(self):
        got = {}
        self.run_app(self.deps(ensure_service=lambda paths, fwd, sa, **k: (got.update(fwd=fwd, sa=sa, wait=k["wait_s"]), self.SERVICE)[1]),
                     forward=["--variant", "dev"], serve_args=["--fake"], wait_s=7)
        self.assertEqual(got, {"fwd": ["--variant", "dev"], "sa": ["--fake"], "wait": 7})

    def test_service_is_never_stopped_by_closing_the_window(self):
        """창 프로세스가 끝나도 서비스를 끄지 않는다(36c 11.1 나): run 은 서비스를 끄는 호출을 하지 않는다."""
        src = (HERE / "wask" / "app.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        calls = {n.func.attr for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)}
        self.assertTrue(calls.isdisjoint({"terminate", "kill", "send_signal"}), calls & {"terminate", "kill", "send_signal"})


# ---------------------------------------------------------------- 진입점(cli)
class CliAppTest(TmpCase):
    def test_app_command_forwards_layout_and_service_args(self):
        got = {}

        def fake_run(paths, **kw):
            got.update(kw, paths=paths)
            return 0
        with mock.patch.object(app, "run", fake_run):
            rc = cli.main(["app", "--window-only", "--data-dir", str(self.td / "d"), "--variant", "dev", "--backend", "edge", "--wait", "9", "--",
                           "--fake", "--dashboard-port", "0"])
        self.assertEqual(rc, 0)
        self.assertEqual(got["forward"], ["--data-dir", str(self.td / "d"), "--variant", "dev"])
        self.assertEqual(got["serve_args"], ["--fake", "--dashboard-port", "0"])
        self.assertEqual((got["backend"], got["wait_s"], got["no_window"]), ("edge", 9.0, False))
        self.assertEqual(got["paths"].variant, "dev")
        self.assertEqual(got["paths"].write_root, self.td / "d")

    def test_defaults(self):
        got = {}
        with mock.patch.object(app, "run", lambda paths, **kw: got.update(kw) or 0):
            cli.main(["app", "--data-dir", str(self.td / "d"), "--no-window"])
        self.assertEqual((got["forward"], got["serve_args"], got["wait_s"], got["backend"], got["no_window"]),
                         (["--data-dir", str(self.td / "d")], [], app.SERVICE_WAIT_S, "auto", True))

    def test_bad_variant_is_a_usage_error(self):
        with mock.patch.dict(os.environ, {"WASK_VARIANT": "zzz"}):
            with mock.patch("builtins.print"):
                self.assertEqual(cli.main(["app", "--data-dir", str(self.td / "d")]), 2)

    def test_gui_notify_is_a_message_box_and_console_notify_is_a_print(self):
        seen = {}
        with mock.patch.object(app, "run", lambda paths, **kw: seen.update(notify=kw["notify"]) or 0):
            cli.main(["app", "--window-only", "--data-dir", str(self.td / "d")])
            self.assertEqual(seen["notify"], cli._notify_console)
            cli.main(["app", "--window-only", "--data-dir", str(self.td / "d")], gui=True)
            self.assertEqual(seen["notify"], app.show_error)

    def test_wait_accepts_only_finite_positive_seconds(self):
        p = cli.build_parser()
        self.assertEqual(p.parse_args(["app", "--wait", "7.5"]).wait, 7.5)
        for bad in ("nan", "inf", "-inf", "-1", "0", "1e999", "abc", ""):
            with self.subTest(wait=bad), mock.patch("sys.stderr"):
                with self.assertRaises(SystemExit) as cm:
                    p.parse_args(["app", "--wait", bad])
                self.assertEqual(cm.exception.code, 2)

    def test_gui_log_path_follows_layout_options(self):
        self.assertEqual(cli._gui_log_path(["--data-dir", str(self.td / "d"), "--variant", "dev"]), self.td / "d" / "ask" / "logs" / "tray.log")
        self.assertEqual(cli._gui_log_path(["--window-only", "--data-dir", str(self.td / "d"), "--variant", "dev"]), self.td / "d" / "ask" / "logs" / "window.log")
        self.assertEqual(cli._gui_log_path(["--no-window", "--data-dir", str(self.td / "d"), "--variant", "dev"]), self.td / "d" / "ask" / "logs" / "tray.log")
        with mock.patch.object(wp, "user_data_root", return_value=self.td / "u"):
            self.assertEqual(cli._gui_log_path(["--variant", "zzz"]), self.td / "u" / "logs" / "tray.log")
            self.assertEqual(cli._gui_log_path(["--window-only", "--variant", "zzz"]), self.td / "u" / "logs" / "window.log")

    def test_main_gui_replaces_missing_stdio_and_runs_app(self):
        log = self.td / "d" / "ask" / "logs" / "window.log"
        seen = {}

        def fake_run(paths, **kw):
            print("창 없는 프로세스의 출력")
            seen["stdout_is_none"] = sys.stdout is None
            return 0
        with mock.patch.object(sys, "stdout", None), mock.patch.object(sys, "stderr", None), mock.patch.object(sys, "stdin", None), \
                mock.patch.object(app, "run", fake_run):
            rc = cli.main_gui(["--window-only", "--data-dir", str(self.td / "d")])
            sys.stdout.close(); sys.stdin.close()
        self.assertEqual(rc, 0)
        self.assertFalse(seen["stdout_is_none"])
        self.assertIn("창 없는 프로세스의 출력", log.read_text(encoding="utf-8"))

    def test_main_gui_reports_an_unexpected_error_in_the_log_and_a_message_box(self):
        log = self.td / "d" / "ask" / "logs" / "window.log"
        boxes = []

        def boom(paths, **kw):
            raise RuntimeError("뜻밖의 오류")
        with mock.patch.object(sys, "stdout", None), mock.patch.object(sys, "stderr", None), mock.patch.object(sys, "stdin", None), \
                mock.patch.object(app, "run", boom), mock.patch.object(app, "show_error", lambda t, x: boxes.append((t, x))):
            rc = cli.main_gui(["--window-only", "--data-dir", str(self.td / "d")])
            sys.stdout.close(); sys.stdin.close()
        self.assertEqual(rc, 1)
        self.assertIn("뜻밖의 오류", log.read_text(encoding="utf-8"))
        self.assertIn(str(log), boxes[0][1])


class MessageBoxGuardTest(TmpCase):
    """시험이 사용자 화면에 진짜 메시지 상자를 띄우지 못한다(변이·회귀로 실패 경로가 열려도 상자는 뜨지 않는다)."""

    def test_the_real_box_function_is_blocked_in_every_test_of_this_base_class(self):
        self.assertIs(app._message_box, _real_message_box_guard)
        self.assertEqual(os.environ.get(app.NO_DIALOG_ENV), "1")               # 자식 프로세스(waskw, wask app)도 상자 없이 로그에만 남긴다
        with self.assertRaises(AssertionError):
            app._message_box("t", "x")

    def test_real_window_browser_edge_and_service_spawn_are_blocked_by_default(self):
        with self.assertRaises(AssertionError):
            app_window.import_webview()
        with self.assertRaises(AssertionError):
            app.open_browser("http://127.0.0.1:1/")
        with self.assertRaises(AssertionError):
            app.open_edge("http://127.0.0.1:1/", self.paths(), find=lambda reg: "msedge.exe")
        with self.assertRaises(AssertionError):
            app.spawn_service(self.paths())
        with self.assertRaises(AssertionError):                                  # open_window 가 webview 를 안 받으면 진짜 pywebview 로 간다
            app_window.open_window("u", title="t", state_file=self.td / "w.json", storage_path=self.td / "s", reg=fake_reg(OK_REG))
        with mock.patch.dict(sys.modules, {"webview": None}):                    # import 를 막은 시험은 진짜 함수를 거쳐 Unavailable 이 된다
            with self.assertRaises(app_window.Unavailable):
                app_window.import_webview()

    def test_default_deps_reach_only_blocked_actions(self):
        d = app.Deps()
        self.assertIs(d.open_webview, app_window.open_window)                    # 기본 Deps 는 실제 동작이다: 위 가드가 진짜 pywebview 에 닿기 전에 막는다
        with self.assertRaises(AssertionError):
            d.open_browser("http://127.0.0.1:1/")

    def test_show_error_with_the_env_var_logs_and_never_reaches_the_box(self):
        log = self.td / "say.log"
        with mock.patch.object(file_log, "say", lambda m: log.write_text(m, encoding="utf-8")):
            app.show_error("와스크", "서비스를 못 띄웠다")                       # 가드가 AssertionError 를 내므로 상자에 닿았다면 여기서 실패한다
        self.assertIn("서비스를 못 띄웠다", log.read_text(encoding="utf-8"))

    def test_show_error_without_the_env_var_calls_the_box_function(self):
        boxes = []
        env = {k: v for k, v in os.environ.items() if k != app.NO_DIALOG_ENV}
        with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(app, "_message_box", lambda t, x: boxes.append((t, x))), \
                mock.patch.object(file_log, "say", lambda m: None):
            app.show_error("와스크", "문구")
        self.assertEqual(boxes, [("와스크", "문구")])

    def test_a_failing_box_function_is_swallowed(self):
        env = {k: v for k, v in os.environ.items() if k != app.NO_DIALOG_ENV}
        with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(app, "_message_box", mock.Mock(side_effect=OSError("x"))), \
                mock.patch.object(file_log, "say", lambda m: None):
            app.show_error("와스크", "문구")

    def test_a_failing_start_in_a_windowless_process_does_not_pop_a_box(self):
        """서비스가 안 떠서 waskw 가 실패하는 프로세스를 실제로 돌려도(시간 초과를 짧게) 상자 대신 로그에 남는다.
        자식의 상자 함수는 표지 파일을 쓰는 가짜로 바꿔 둔다(코드가 틀려도 사용자 화면에 진짜 상자는 뜨지 않는다)."""
        data = self.td / "data"
        marker = self.td / "box.txt"
        code = ("import sys; import wask.app as a; a._message_box = lambda t, x: open(sys.argv[1], 'w', encoding='utf-8').write(x); "
                "sys.stdout = sys.stderr = sys.stdin = None; import wask.cli as c; sys.exit(c.main_gui(sys.argv[2:]))")
        r = run_py(code, str(marker), "--no-window", "--data-dir", str(data), "--wait", "1", "--", "--no-such-service-option", cwd=str(self.td))
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertFalse(marker.exists(), "WASK_NO_DIALOG 가 있는데 상자 함수가 불렸다")
        self.assertIn("와스크", (data / "ask" / "logs" / "tray.log").read_text(encoding="utf-8"))
        r = run_py(code, str(marker), "--no-window", "--data-dir", str(data), "--wait", "1", "--", "--no-such-service-option", cwd=str(self.td),
                   extra_env={app.NO_DIALOG_ENV: ""})                  # 변수가 없으면(빈 값) 상자 함수가 불린다: 위의 단언이 의미가 있다는 대조
        self.assertTrue(marker.exists())


# ---------------------------------------------------------------- 지연 import와 경계
def run_py(code: str, *args, cwd=None, extra_env=None):
    env = {**os.environ, "PYTHONPATH": str(HERE), "PYTHONUTF8": "1", **(extra_env or {})}
    return subprocess.run([sys.executable, "-X", "utf8", "-c", code, *args], capture_output=True, text=True, encoding="utf-8", env=env,
                          cwd=cwd, timeout=120)


class LazyImportTest(TmpCase):
    def test_other_commands_work_without_pywebview(self):
        """pywebview 가 없어도(import 가 ImportError) `wask --version` 과 `wask doctor` 가 돈다."""
        code = ("import sys; sys.modules['webview'] = None; import wask.cli as c; "
                "rc = c.main(sys.argv[1:]); print('webview-in-modules:', sys.modules.get('webview') is not None and hasattr(sys.modules['webview'], 'create_window')); sys.exit(rc)")
        r = run_py(code, "--version")
        self.assertEqual(r.returncode, 0, r.stderr)
        r = run_py(code, "doctor", "--data-dir", str(self.td / "d"), "--game-root", str(self.td / "game"), "--json", cwd=str(self.td))
        self.assertIn(r.returncode, (0, 1), r.stderr)               # 점검 결과(이 PC 의 상태)는 묻지 않는다: 크래시 없이 끝난다
        self.assertIn("webview-in-modules: False", r.stdout)
        self.assertNotIn("Traceback", r.stderr)

    def test_importing_the_shell_modules_does_not_import_pywebview(self):
        r = run_py("import sys; import wask.app, wask.app_window, wask.app_lock, wask.cli; print('webview' in sys.modules or 'clr' in sys.modules)")
        self.assertEqual(r.stdout.strip(), "False", r.stderr)

    def test_serve_path_does_not_import_the_shell(self):
        """서비스 실행 경로(cli → service)는 창·뮤텍스·분리 실행 모듈과 ctypes 를 부르지 않는다(감사 위반 0건의 전제)."""
        r = run_py("import sys; import wask.cli, wask.service; "
                   "print(sorted(m for m in sys.modules if m in ('wask.app', 'wask.app_lock', 'wask.app_window', 'wask.webview2', 'wask.window_state', 'wask.file_log')))")
        self.assertEqual(r.stdout.strip(), "[]", r.stderr)

    def test_only_the_command_entry_imports_the_shell(self):
        shell = {"wask.app", "wask.app_lock", "wask.app_window", "wask.webview2", "wask.window_state", "wask.file_log"}
        users = {}
        for f in (HERE / "wask").glob("*.py"):
            for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
                mods = [a.name for a in n.names] if isinstance(n, ast.Import) else \
                    ([n.module] + [f"{n.module}.{a.name}" for a in n.names]) if isinstance(n, ast.ImportFrom) and n.module else []
                for m in mods:
                    if m in shell:
                        users.setdefault(f.stem, set()).add(m)
        self.assertEqual(set(users), {"cli", "app", "app_window"}, users)       # 이 셋 말고는 셸 모듈을 부르는 모듈이 없다
        cli_src = (HERE / "wask" / "cli.py").read_text(encoding="utf-8")
        top = [n for n in ast.parse(cli_src).body if isinstance(n, (ast.Import, ast.ImportFrom))]
        self.assertFalse([n for n in top if any(a.name.startswith("wask.app") or a.name.startswith("wask.file_log") for a in n.names)],
                         "cli 는 셸 모듈을 최상위에서 import 하지 않는다(지연 import)")



class PyprojectShellTest(unittest.TestCase):
    def setUp(self):
        import tomllib
        self.cfg = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))

    def test_gui_script_and_dependency(self):
        proj = self.cfg["project"]
        self.assertEqual(proj["gui-scripts"], {"waskw": "wask.cli:main_gui"})
        self.assertEqual(proj["scripts"], {"wask": "wask.cli:main"})
        self.assertEqual(proj["dependencies"], ["pywebview>=6.2.1; sys_platform == 'win32' or sys_platform == 'darwin'",
                                                "pystray>=0.19.5; sys_platform == 'win32' or sys_platform == 'darwin'"])
        self.assertEqual(proj["requires-python"], ">=3.11")
        self.assertTrue(callable(cli.main_gui))


# ---------------------------------------------------------------- 프로세스 수준(서비스를 실제로 띄운다, 창은 열지 않는다)
@unittest.skipUnless(WIN, "Windows")
class AppProcessTest(TmpCase):
    """`wask app --no-window` 로 실제 `--fake` 서비스를 분리 프로세스로 띄우고 재사용을 확인한다(수용 기준 (3) 의 서비스 쪽)."""

    def setUp(self):
        super().setUp()
        self.data = self.td / "data"
        self.game = self.td / "game"
        (self.game / "Logs").mkdir(parents=True)
        self.pids = set()
        self.addCleanup(self.kill)

    def kill(self):
        for pid in self.pids:
            subprocess.run(["taskkill", "/PID", str(pid), "/F", "/T"], capture_output=True)

    def svc_args(self):
        return ["--fake", "--no-wowdb", "--no-local", "--no-collect", "--game-root", str(self.game), "--dashboard-port", "0", "--max-seconds", "120"]

    def run_app(self, *extra, gui=False, serve_extra=()):
        base = ["--no-window", "--data-dir", str(self.data), "--wait", "60", *extra]
        if gui:                                                      # 표준 입출력이 없는 프로세스(pythonw)를 흉내 낸다
            code = "import sys; sys.stdout = sys.stderr = sys.stdin = None; import wask.cli as c; sys.exit(c.main_gui(sys.argv[1:]))"
            return run_py(code, *base, "--", *self.svc_args(), *serve_extra, cwd=str(self.td))
        code = "import sys; import wask.cli as c; sys.exit(c.main(['app'] + sys.argv[1:]))"
        return run_py(code, *base, "--", *self.svc_args(), *serve_extra, cwd=str(self.td))

    def info(self):
        return json.loads((self.data / "service.json").read_text(encoding="utf-8"))

    def test_service_is_started_detached_reused_and_survives_the_app(self):
        r = self.run_app()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        d = self.info()
        self.pids.add(d["pid"])
        self.assertIn(d["url"], r.stdout)
        with urllib.request.urlopen(d["url"], timeout=10) as resp:     # 앱 프로세스가 끝났어도 서비스가 산다
            self.assertEqual(resp.status, 200)
        self.assertTrue(self.pid_alive(d["pid"]))
        # 두 번째 실행: 새 서비스를 띄우지 않는다(같은 pid, 같은 주소)
        r2 = self.run_app()
        self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)
        self.assertEqual(self.info()["pid"], d["pid"])
        self.assertIn(d["url"], r2.stdout)
        self.assertIn("실행 중인 서비스를 씁니다", r2.stdout)
        log = self.data / "ask" / "logs" / "service.log"
        self.assertEqual(log.read_text(encoding="utf-8").count("서비스를 시작합니다"), 1)

    def test_windowless_process_logs_to_file_and_still_starts_the_service(self):
        r = self.run_app(gui=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(r.stdout, "")                                  # 표준 출력으로는 아무것도 나가지 않는다
        d = self.info()
        self.pids.add(d["pid"])
        log = (self.data / "ask" / "logs" / "tray.log").read_text(encoding="utf-8")
        self.assertIn("서비스가 없어 시작합니다", log)
        self.assertIn(d["url"], log)                                    # print(url) 도 로그 파일로 간다

    def test_question_is_processed_end_to_end_from_a_windowless_launch(self):
        """수용 기준 (8) 의 가짜 실행기 부분: 표준 입출력이 없는 시작에서 띄운 분리 서비스가 게임 로그의 질의 3건을 끝까지 처리한다
        (`--fake` 실행기). 실제 `claude` 자식과 콘솔 창은 이 시험이 보지 못한다 `[미검증]`."""
        import test_installed_layout as til
        til.write_frames(self.game / "Logs" / "General.log")
        r = self.run_app("--variant", "prod", gui=True, serve_extra=("--from-start", "--fake-delay", "0"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        d = self.info()
        self.pids.add(d["pid"])
        costs = self.data / "ask" / "costs.jsonl"
        deadline = time.time() + 90
        n = 0
        while time.time() < deadline:
            n = len(costs.read_text(encoding="utf-8").splitlines()) if costs.is_file() else 0
            if n >= 3:
                break
            time.sleep(0.5)
        self.assertEqual(n, 3, (self.data / "ask" / "logs" / "service.log").read_text(encoding="utf-8", errors="replace")[-2000:])

    def test_service_start_failure_is_reported_with_the_log_path(self):
        code = "import sys; import wask.cli as c; sys.exit(c.main(['app'] + sys.argv[1:]))"
        r = run_py(code, "--no-window", "--data-dir", str(self.data), "--wait", "30", "--", "--no-such-option", cwd=str(self.td))
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("종료 코드 2", r.stdout)
        self.assertIn("service.log", r.stdout)
        self.assertIn("unrecognized arguments", (self.data / "ask" / "logs" / "service.log").read_text(encoding="utf-8"))

    @staticmethod
    def pid_alive(pid):
        out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"], capture_output=True, text=True).stdout
        return str(pid) in out


if __name__ == "__main__":
    unittest.main()
