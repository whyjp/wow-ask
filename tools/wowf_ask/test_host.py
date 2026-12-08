"""OS 에 묶인 동작(wask/host.py, docs/36c 6.1)의 시험. 어느 OS 에서 돌려도 같은 결과다: OS 는 `host_for("win32")`·`host_for("darwin")` 로 고르고,
환경 변수와 프로세스 확인 명령(`run`)과 파일 확인(`exists`)은 시험이 준다. 실제 `ps`·`tasklist`·탐색기·메시지 상자는 부르지 않는다.

python -X utf8 -m unittest tools/wowf_ask/test_host.py
"""
import subprocess
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import wask.host as host  # noqa: E402

WIN, MAC, OTHER = host.host_for("win32"), host.host_for("darwin"), host.host_for("linux")


def ran(stdout: bytes, returncode: int = 0, seen: list | None = None):
    def run(argv, **kw):
        if seen is not None:
            seen.append((argv, kw))
        return SimpleNamespace(stdout=stdout, returncode=returncode)
    return run


class HostForTest(unittest.TestCase):
    def test_platform_values_map_to_three_hosts(self):
        self.assertEqual((WIN.id, WIN.platform), ("windows", "win32"))
        self.assertEqual((MAC.id, MAC.platform), ("darwin", "darwin"))
        self.assertEqual((OTHER.id, OTHER.platform), ("other", "linux"))

    def test_none_is_the_running_os(self):
        self.assertEqual(host.host_for(), host.host_for(sys.platform))


class UserDataBaseTest(unittest.TestCase):
    def test_windows_is_localappdata_then_home(self):
        self.assertEqual(WIN.user_data_base({"LOCALAPPDATA": r"C:\L"}), Path(r"C:\L"))
        self.assertEqual(WIN.user_data_base({}), Path.home() / "AppData" / "Local")

    def test_darwin_is_application_support_under_home(self):
        self.assertEqual(MAC.user_data_base({"HOME": "/Users/u"}), Path("/Users/u") / "Library" / "Application Support")
        self.assertEqual(MAC.user_data_base({"LOCALAPPDATA": r"C:\L"}), Path.home() / "Library" / "Application Support")

    def test_other_os_has_none(self):
        with self.assertRaises(NotImplementedError):
            OTHER.user_data_base({})


class SandboxBaseTest(unittest.TestCase):
    def test_windows_is_localappdata_then_temp_then_dot(self):
        self.assertEqual(WIN.sandbox_base({"LOCALAPPDATA": "L", "TEMP": "T"}), Path("L"))
        self.assertEqual(WIN.sandbox_base({"TEMP": "T"}), Path("T"))
        self.assertEqual(WIN.sandbox_base({}), Path("."))

    def test_darwin_is_tmpdir_then_tmp_and_ignores_localappdata(self):
        self.assertEqual(MAC.sandbox_base({"TMPDIR": "/var/folders/x/T/", "LOCALAPPDATA": "L"}), Path("/var/folders/x/T/"))
        self.assertEqual(MAC.sandbox_base({"LOCALAPPDATA": "L", "TEMP": "T"}), Path("/tmp"))


class GuiTest(unittest.TestCase):
    def test_gui_is_windows_and_darwin_only(self):
        self.assertEqual((WIN.gui_supported(), MAC.gui_supported(), OTHER.gui_supported()), (True, True, False))

    def test_only_windows_needs_webview2(self):
        self.assertEqual((WIN.needs_webview2(), MAC.needs_webview2(), OTHER.needs_webview2()), (True, False, False))

    def test_error_box_is_silent_off_windows(self):
        self.assertIsNone(MAC.error_box("제목", "내용"))           # ctypes.windll 이 없는 OS 에서도 예외 없이 돌아간다
        self.assertIsNone(OTHER.error_box("제목", "내용"))


class AppBrowserTest(unittest.TestCase):
    URL, PROFILE = "http://127.0.0.1:18000/", Path("/data/edge-profile")

    def test_windows_argv_is_the_msedge_app_command(self):
        self.assertEqual(WIN.app_browser_argv(r"C:\E\msedge.exe", self.URL, self.PROFILE),
                         [r"C:\E\msedge.exe", f"--app={self.URL}", f"--user-data-dir={self.PROFILE}", "--no-first-run", "--no-default-browser-check"])

    def test_darwin_argv_is_the_chromium_app_command(self):
        exe = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
        self.assertEqual(MAC.app_browser_argv(exe, self.URL, self.PROFILE),
                         [exe, f"--app={self.URL}", f"--user-data-dir={self.PROFILE}", "--no-first-run"])

    def test_windows_asks_the_given_msedge_finder(self):
        self.assertEqual(WIN.find_app_browser(lambda: r"C:\E\msedge.exe", exists=lambda p: self.fail("macOS 경로를 보면 안 된다")), r"C:\E\msedge.exe")

    def test_darwin_search_order_is_chrome_edge_chromium_each_system_then_user(self):
        home = "/Users/u"
        order = [f"{root}/{rel}" for rel in host.MAC_APP_BROWSERS for root in ("/Applications", f"{home}/Applications")]
        self.assertEqual(order[:2], ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                                     "/Users/u/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"])
        self.assertIn("Microsoft Edge.app", order[2])
        self.assertIn("Chromium.app", order[4])
        seen = []

        def exists_only(present):
            def exists(p):
                seen.append(p)
                return p in present
            return exists
        for k, want in enumerate(order):
            seen.clear()
            got = MAC.find_app_browser(lambda: self.fail("macOS 는 msedge 찾기를 부르지 않는다"), exists=exists_only(set(order[k:])), home=home)
            self.assertEqual(got, want)
            self.assertEqual(seen, order[:k + 1])                  # 앞의 후보를 모두 본 뒤에야 다음으로 간다
        self.assertIsNone(MAC.find_app_browser(lambda: None, exists=lambda p: False, home=home))

    def test_other_os_has_no_app_browser(self):
        self.assertIsNone(OTHER.find_app_browser(lambda: self.fail("부르지 않는다"), exists=lambda p: True))


class PopenKwargsTest(unittest.TestCase):
    def test_windows_passes_creation_flags_unchanged(self):
        self.assertEqual(WIN.popen_kwargs(0x08000000 | 0x200 | 0x01000000), {"creationflags": 0x08000000 | 0x200 | 0x01000000})
        self.assertEqual(WIN.popen_kwargs(0x08000000), {"creationflags": 0x08000000})

    def test_darwin_never_passes_creation_flags_and_maps_a_new_group_to_a_new_session(self):
        self.assertEqual(MAC.popen_kwargs(0x08000000 | host.CREATE_NEW_PROCESS_GROUP | 0x01000000), {"start_new_session": True})
        self.assertEqual(MAC.popen_kwargs(0x08000000), {})

    def test_kwargs_for_this_os_are_accepted_by_its_popen(self):
        """만든 인자를 이 OS 의 진짜 Popen 이 받는다(Windows 가 아니면 creationflags 는 ValueError 다)."""
        h = host.host_for()
        p = subprocess.Popen([sys.executable, "-c", "pass"], stdin=subprocess.DEVNULL, **h.popen_kwargs(0x08000000 | host.CREATE_NEW_PROCESS_GROUP))
        self.assertEqual(p.wait(timeout=60), 0)


class GameRunningTest(unittest.TestCase):
    def test_windows_runs_tasklist_for_wow_exe_with_bytes_and_a_timeout(self):
        seen = []
        WIN.game_running(ran(b"x", seen=seen))
        argv, kw = seen[0]
        self.assertEqual(argv, ["tasklist", "/FI", "IMAGENAME eq Wow.exe", "/NH"])
        self.assertTrue(kw["capture_output"])
        self.assertNotIn("text", kw)
        self.assertEqual(kw["timeout"], host.GAME_PROBE_TIMEOUT)
        self.assertLessEqual(host.GAME_PROBE_TIMEOUT, 30)

    def test_windows_parse(self):
        self.assertTrue(WIN.game_running(ran(b"Wow.exe                      1234 Console                    1    300,000 K\r\n")))
        self.assertTrue(WIN.game_running(ran(b"\r\nwow.exe 99 Console 1 1 K\r\n")))
        self.assertFalse(WIN.game_running(ran("정보: 지정된 조건에 맞는 실행 중인 작업이 없습니다.".encode("cp949"))))
        self.assertFalse(WIN.game_running(ran(b"NotWow.exe 1 Console 1 1 K\r\n")))
        self.assertFalse(WIN.game_running(ran(b"x Wow.exe\r\n")))
        self.assertTrue(WIN.game_running(ran("메모장.exe 1 Console 1 1 K\r\nWow.exe 5 Console 1 1 K\r\n".encode("cp949"))))

    def test_darwin_runs_ps_with_command_names_only(self):
        seen = []
        MAC.game_running(ran(b"/sbin/launchd\n", seen=seen))
        argv, kw = seen[0]
        self.assertEqual(argv, ["ps", "-ax", "-o", "comm="])
        self.assertTrue(kw["capture_output"])
        self.assertEqual(kw["timeout"], host.GAME_PROBE_TIMEOUT)

    def test_darwin_matches_the_last_path_component_exactly(self):
        yes = (b"/sbin/launchd\n/Applications/World of Warcraft/_classic_/Wow.app/Contents/MacOS/Wow\n",
               b"/usr/libexec/x\nWow\n",
               b"/Applications/World of Warcraft/World of Warcraft.app/Contents/MacOS/World of Warcraft\n",
               b"/Users/u/Games/drive_c/WoW/Wow.exe\n")
        no = (b"/sbin/launchd\n/usr/bin/WowHelper\n", b"/Applications/Wow Notes.app/Contents/MacOS/Notes\n", b"/usr/bin/wow\n",
              b"/opt/Wow/bin/server\n", "/usr/bin/\ud55c\uae00\n".encode("utf-8"))
        for out in yes:
            self.assertTrue(MAC.game_running(ran(out)), out)
        for out in no:
            self.assertFalse(MAC.game_running(ran(out)), out)

    def test_unconfirmed_is_an_error_not_false_on_both_hosts(self):
        """확인하지 못한 것(종료 코드, 시간 초과, 빈 출력, 명령 없음)은 실행 안 함으로 보지 않고 OSError 로 올린다."""
        for h in (WIN, MAC):
            for res in (SimpleNamespace(stdout=b"", returncode=1), SimpleNamespace(stdout=b"Wow 1", returncode=1),
                        SimpleNamespace(stdout=b"  \n", returncode=0), SimpleNamespace(stdout=None, returncode=0)):
                with self.assertRaises(OSError, msg=(h.id, res)):
                    h.game_running(lambda argv, **kw: res)

            def slow(argv, **kw):
                raise subprocess.TimeoutExpired(argv, kw.get("timeout"))
            with self.assertRaises(OSError):
                h.game_running(slow)

            def missing(argv, **kw):
                raise FileNotFoundError(2, "없다")
            with self.assertRaises(OSError):
                h.game_running(missing)

    def test_other_os_does_not_probe(self):
        self.assertFalse(OTHER.game_running(lambda argv, **kw: self.fail("확인 명령을 부르면 안 된다")))


class OpenFolderTest(unittest.TestCase):
    def test_darwin_opens_with_finder_as_an_argument_list(self):
        seen = []
        MAC.open_folder(Path("/Users/u/Library/Application Support/wask/logs"), run=ran(b"", seen=seen))
        self.assertEqual(seen[0][0], ["open", str(Path("/Users/u/Library/Application Support/wask/logs"))])

    def test_darwin_failure_is_an_oserror(self):
        with self.assertRaises(OSError):
            MAC.open_folder(Path("/nope"), run=ran(b"", returncode=1))

    def test_other_os_cannot_open_a_folder(self):
        with self.assertRaises(OSError):
            OTHER.open_folder(Path("/x"), run=lambda *a, **k: self.fail("부르지 않는다"))


if __name__ == "__main__":
    unittest.main()
