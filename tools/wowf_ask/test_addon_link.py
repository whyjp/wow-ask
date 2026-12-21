"""게임 AddOns 연결(`wask install`, `wask uninstall`, `wask doctor` 의 애드온 연결 점검, wask/addon_link.py)의 시험(docs/36c 6절, 7절).

모두 임시 폴더(WASK_TEST_TMP 가 있으면 그 아래) 안의 가짜 게임 폴더(`Interface/AddOns`)와 가짜 읽기 자원에서 돈다. 실제 게임 폴더, `%LOCALAPPDATA%`,
저장소의 data/db 는 쓰지 않는다. `Wow.exe` 실행 확인은 시험이 주입한다(`addon_link.game_running` 을 바꾼다).

python -X utf8 -m unittest tools/wowf_ask/test_addon_link.py
"""
import contextlib
import io
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import wask.addon_link as al  # noqa: E402
import wask.cli as cli  # noqa: E402
import wask.shortcuts as shortcuts  # noqa: E402
import wask.slots as slots  # noqa: E402
import wask.wask_paths as wp  # noqa: E402
from test_datapack import make_resource  # noqa: E402
from wask.host import host_for  # noqa: E402

N = slots.N_SLOTS + 1         # 연결 257개
BS2 = chr(92) * 2


def mkjunction(link: Path, target: Path) -> None:
    target.mkdir(parents=True, exist_ok=True)
    al.make_link(link, target)


class Base(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="wask_al_", dir=os.environ.get("WASK_TEST_TMP") or None))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.res = make_resource(self.root)
        (self.res / "addon" / "WowAsk").mkdir(parents=True)
        (self.res / "addon" / "WowAsk" / "WowAsk.toc").write_text("## Title: x\n", encoding="utf-8")
        self.user = self.root / "user"
        self.game = self.root / "game"
        self.addons = self.game / "Interface" / "AddOns"
        self.addons.mkdir(parents=True)
        self.paths = wp.Paths.installed(self.res, self.user)
        self.running = False
        patch = mock.patch.object(al, "game_running", lambda run=None: self.running)
        patch.start()
        self.addCleanup(patch.stop)
        # 바로가기 단계(wask.shortcuts)가 진짜 PowerShell 에 닿으면 이 PC 의 실제 바탕화면·시작 메뉴를 읽거나 쓸 수 있다. 닿으면 시험이 실패하게 막는다
        # (test_shortcuts.py 는 위치와 `.lnk` 읽기·쓰기를 주입하고, RealPowerShellTest 만 이 막이를 풀어 임시 폴더에서 진짜 PowerShell 을 쓴다)
        self.ps_guard = mock.patch.object(shortcuts, "_ps", side_effect=AssertionError("시험이 진짜 PowerShell 을 부르려 했습니다(바로가기 위치와 읽기·쓰기를 주입하세요)"))
        self.ps_guard.start()
        self.addCleanup(self.ps_guard.stop)
        # 바로가기 모양은 Windows `.lnk` 로 고정한다: macOS 에서도 위의 막이를 지나야 하고, 진짜 `~/Desktop` 에 `.command` 를 쓰지 못한다
        # (macOS 모양은 test_shortcuts.py 의 MacInstallTest 가 임시 바탕화면을 주입해 본다)
        launcher = mock.patch.object(shortcuts, "launcher", lambda host=None: shortcuts.LNK)
        launcher.start()
        self.addCleanup(launcher.stop)
        # 설치 끝의 서비스 자동 시작(`cli.start_service_after_install`)은 진짜 서비스를 분리 실행한다. 이 파일의 시험은 연결만 보므로 막아 두고
        # 불린 횟수만 센다(자동 시작 자체는 test_service_start.py 가 본다)
        self.start_mock = mock.patch.object(cli, "start_service_after_install", return_value="started")
        self.start_calls = self.start_mock.start()
        self.addCleanup(self.start_mock.stop)
        env = mock.patch.dict(os.environ, {}, clear=False)
        env.start()
        self.addCleanup(env.stop)
        for k in (wp.ENV_GAME_ROOT, wp.ENV_RESOURCE_DIR, wp.ENV_DATA_DIR, wp.ENV_VARIANT):
            os.environ.pop(k, None)

    def run_cli(self, *argv, stdin=None):
        """(종료 코드, 출력). 게임 폴더와 자원은 임시 폴더로 고정한다."""
        args = list(argv)
        buf = io.StringIO()
        extra = ["--resource-dir", str(self.res), "--data-dir", str(self.user)]
        with contextlib.redirect_stdout(buf):
            if stdin is None:
                rc = cli.main(args[:1] + extra + args[1:])
            else:
                with mock.patch("builtins.input", side_effect=stdin) as inp:
                    rc = cli.main(args[:1] + extra + args[1:])
                self.prompts = [c.args[0] for c in inp.call_args_list]
        return rc, buf.getvalue()

    def install(self, *extra):
        return self.run_cli("install", "--game-root", str(self.game), "--yes", *extra)

    def uninstall(self, *extra):
        return self.run_cli("uninstall", "--game-root", str(self.game), "--yes", *extra)

    def names(self):
        return sorted(p.name for p in self.addons.iterdir())

    def target(self, name):
        return al.link_target(self.addons / name)

    def marker(self):
        return al.load_marker(al.marker_path(self.paths))


class InstallTest(Base):
    def test_missing_addon_resource_stops_before_writing(self):
        target = self.paths.addon_dir
        shutil.rmtree(target)
        for is_file in (False, True):
            if is_file:
                target.write_text("not a directory", encoding="utf-8")
            for extra in (("--dry-run",), ()):
                with self.subTest(is_file=is_file, dry_run=bool(extra)):
                    rc, out = self.install("--no-shortcuts", *extra)
                    self.assertEqual(rc, 1, out)
                    self.assertIn(str(target), out)
                    self.assertFalse(self.user.exists())
                    self.assertEqual(self.names(), [])
                    self.start_calls.assert_not_called()

    def test_creates_257_links_and_the_marker(self):
        rc, out = self.install()
        self.assertEqual(rc, 0, out)
        self.assertEqual(len(self.names()), N)
        for p in self.addons.iterdir():
            self.assertTrue(al.is_link(p), p)
        self.assertTrue(al.same_path(self.target("WowAsk"), self.res / "addon" / "WowAsk"))
        for k in (1, 128, 256):
            n = slots.slot_name(k, "prod")
            self.assertTrue(al.same_path(self.target(n), self.user / "slots" / n), n)
            self.assertTrue((self.addons / n / "Data.lua").is_file())       # 연결로 슬롯 파일이 보인다
        m = self.marker()
        self.assertEqual(len(m["links"]), N)
        self.assertEqual((m["variant"], m["version"]), ("prod", cli.__version__))
        self.assertEqual(al.marker_game_root(m), str(self.game))
        self.assertFalse(list(self.user.glob("*.tmp")))
        self.assertTrue(self.paths.db_path.is_file())                       # 데이터도 풀렸다

    def test_ctrl_c_in_the_middle_keeps_what_was_made_in_the_record(self):
        real, count = al.make_link, []

        def flaky(link, target):
            count.append(link)
            if len(count) == 100:
                raise KeyboardInterrupt
            real(link, target)
        with mock.patch.object(al, "make_link", flaky):
            rc, out = self.install()
        self.assertEqual(rc, 130, out)
        self.assertEqual(len(self.names()), 99)
        self.assertEqual(len(self.marker()["links"]), 99)                   # 만든 만큼 기록했다
        self.assertEqual(set(al.marker_links(self.marker())), set(self.names()))
        rc, out = self.uninstall()                                          # 기록이 있어 지울 수 있다
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.names(), [])
        self.assertIsNone(self.marker())

    def test_ctrl_c_with_a_failed_record_write_does_not_claim_it_recorded(self):
        real, count = al.make_link, []

        def flaky(link, target):
            count.append(link)
            if len(count) == 5:
                raise KeyboardInterrupt
            real(link, target)
        with mock.patch.object(al, "make_link", flaky), mock.patch.object(al, "save_marker", side_effect=OSError("디스크 오류")):
            rc, out = self.install()
        self.assertEqual(rc, 130, out)
        self.assertIn("연결 기록을 쓰지 못했습니다", out)
        self.assertIn("만든 연결 4개는 기록하지 못했습니다", out)
        self.assertNotIn("기록했습니다", out)                                # 모순되는 문구를 내지 않는다
        rc, out = self.install()                                            # 다시 실행하면 이어서 만들고 기록한다
        self.assertEqual(rc, 0, out)
        self.assertEqual(len(self.names()), N)
        self.assertEqual(len(self.marker()["links"]), N)

    def test_ctrl_c_then_install_again_finishes(self):
        real, count = al.make_link, []

        def flaky(link, target):
            count.append(link)
            if len(count) == 10:
                raise KeyboardInterrupt
            real(link, target)
        with mock.patch.object(al, "make_link", flaky):
            self.assertEqual(self.install()[0], 130)
        rc, out = self.install()
        self.assertEqual(rc, 0, out)
        self.assertEqual(len(self.names()), N)
        self.assertEqual(len(self.marker()["links"]), N)

    def test_a_different_game_root_stops_while_the_record_points_elsewhere(self):
        self.assertEqual(self.install()[0], 0)
        other = self.root / "other"
        (other / "Interface" / "AddOns").mkdir(parents=True)
        before = al.marker_path(self.paths).read_text(encoding="utf-8")
        for extra in ((), ("--dry-run",)):
            rc, out = self.run_cli("install", "--game-root", str(other), "--yes", *extra)
            self.assertEqual(rc, 1, out)
            self.assertIn("wask uninstall", out)
            self.assertIn(str(self.addons), out)
        self.assertEqual(list((other / "Interface" / "AddOns").iterdir()), [])
        self.assertEqual(al.marker_path(self.paths).read_text(encoding="utf-8"), before)    # 기록은 그대로
        self.assertEqual(self.uninstall()[0], 0)                            # 먼저 지우면
        rc, out = self.run_cli("install", "--game-root", str(other), "--yes")
        self.assertEqual(rc, 0, out)                                        # 다른 폴더에 설치할 수 있다
        self.assertEqual(al.marker_game_root(self.marker()), str(other))

    def test_a_vanished_recorded_addons_folder_does_not_block_a_new_game_root(self):
        self.assertEqual(self.install()[0], 0)
        shutil.rmtree(self.game)                                            # 게임을 지웠다(연결도 함께 사라졌다)
        other = self.root / "other"
        (other / "Interface" / "AddOns").mkdir(parents=True)
        rc, out = self.run_cli("install", "--game-root", str(other), "--yes")
        self.assertEqual(rc, 0, out)
        self.assertEqual(al.marker_game_root(self.marker()), str(other))

    def test_recorded_wowask_that_became_a_curseforge_folder_is_dropped_from_the_record(self):
        self.assertEqual(self.install()[0], 0)
        link = self.addons / "WowAsk"
        al.remove_link(link)                                                # CurseForge 가 링크를 지우고 실제 폴더를 놓았다
        link.mkdir()
        (link / "WowAsk.toc").write_text("## Title: cf\n", encoding="utf-8")
        self.assertIn("WowAsk", al.marker_links(self.marker()))
        rc, out = self.install()
        self.assertEqual(rc, 0, out)
        self.assertNotIn("WowAsk", al.marker_links(self.marker()))
        self.assertEqual(len(self.marker()["links"]), slots.N_SLOTS)
        self.assertTrue((link / "WowAsk.toc").is_file())
        checks = {c["name"]: c for c in cli.doctor_checks(SimpleNamespace(resource_dir=str(self.res), data_dir=str(self.user), variant=None,
                                                                        game_root=str(self.game), port=None, json=False))}
        self.assertEqual(checks["연결 기록"]["state"], cli.OK, checks["연결 기록"])
        self.assertEqual(checks["애드온 연결"]["state"], cli.OK, checks["애드온 연결"])

    def test_rerun_is_idempotent(self):
        self.install()
        before = (al.marker_path(self.paths).read_text(encoding="utf-8"), self.names())
        rc, out = self.install()
        self.assertEqual(rc, 0, out)
        self.assertIn("새로 0", out)
        self.assertEqual((al.marker_path(self.paths).read_text(encoding="utf-8"), self.names()), before)

    def test_foreign_link_stops_everything_and_is_not_overwritten(self):
        foreign = self.root / "foreign"
        mkjunction(self.addons / "WowAskSlot005", foreign)
        (foreign / "keep.txt").write_text("x", encoding="utf-8")
        rc, out = self.install()
        self.assertEqual(rc, 1, out)
        self.assertIn("WowAskSlot005", out)
        self.assertIn(str(foreign), out)                                    # 이름과 대상을 보여 준다
        self.assertNotIn(BS2 + "?" + chr(92), out)                              # 긴 경로 접두 \\?\ 는 출력에서 뗀다
        self.assertEqual(self.names(), ["WowAskSlot005"])                   # 다른 연결은 하나도 만들지 않았다
        self.assertTrue(al.same_path(self.target("WowAskSlot005"), foreign))
        self.assertTrue((foreign / "keep.txt").is_file())
        self.assertFalse(self.user.exists())                                # 데이터도 풀지 않았다
        self.assertIsNone(self.marker() if self.user.exists() else None)

    def test_real_folder_with_a_slot_name_is_never_replaced(self):
        d = self.addons / "WowAskSlot010"
        d.mkdir()
        (d / "mine.txt").write_text("x", encoding="utf-8")
        rc, out = self.install()
        self.assertEqual(rc, 1, out)
        self.assertEqual(self.names(), ["WowAskSlot010"])
        self.assertTrue((d / "mine.txt").is_file())

    def test_curseforge_folder_is_kept_and_slots_are_linked(self):
        """링크가 아닌 `WowAsk` 폴더(WowAsk.toc 가 있는 CurseForge 설치)는 그대로 두고 슬롯만 연결한다."""
        cf = self.addons / "WowAsk"
        cf.mkdir()
        (cf / "WowAsk.toc").write_text("## Title: cf\n", encoding="utf-8")
        rc, out = self.install()
        self.assertEqual(rc, 0, out)
        self.assertFalse(al.is_link(cf))
        self.assertEqual((cf / "WowAsk.toc").read_text(encoding="utf-8"), "## Title: cf\n")
        self.assertEqual(len(self.names()), N)
        self.assertNotIn("WowAsk", al.marker_links(self.marker()))          # 우리가 만든 것이 아니므로 기록하지 않는다
        self.assertEqual(len(self.marker()["links"]), slots.N_SLOTS)

    def test_addon_folder_without_toc_is_a_conflict(self):
        d = self.addons / "WowAsk"
        d.mkdir()
        (d / "other.txt").write_text("x", encoding="utf-8")
        rc, out = self.install()
        self.assertEqual(rc, 1, out)
        self.assertEqual(self.names(), ["WowAsk"])

    def test_dry_run_writes_nothing(self):
        rc, out = self.install("--dry-run")
        self.assertEqual(rc, 0, out)
        self.assertIn("연결 257개 중 새로 257", out)
        self.assertIn("--dry-run", out)
        self.assertEqual(self.names(), [])
        self.assertFalse(self.user.exists())

    def test_dry_run_reports_conflicts_without_writing(self):
        (self.addons / "WowAskSlot001").mkdir()
        rc, out = self.install("--dry-run")
        self.assertEqual(rc, 1, out)
        self.assertIn("WowAskSlot001", out)
        self.assertEqual(self.names(), ["WowAskSlot001"])
        self.assertFalse(self.user.exists())

    def test_stops_when_the_game_is_running(self):
        self.running = True
        rc, out = self.install()
        self.assertEqual(rc, 2, out)
        self.assertIn("Wow.exe", out)
        self.assertEqual(self.names(), [])
        self.assertFalse(self.user.exists())
        rc, out = self.install("--dry-run")                                 # 아무것도 쓰지 않는 실행은 알리기만 한다
        self.assertEqual(rc, 0, out)
        self.assertIn("Wow.exe", out)

    def test_unknown_running_state_stops(self):
        def boom(run=None):
            raise FileNotFoundError("tasklist")
        with mock.patch.object(al, "game_running", boom):
            rc, out = self.install()
        self.assertEqual(rc, 2, out)
        self.assertIn("확인하지 못했습니다", out)
        self.assertEqual(self.names(), [])

    def test_confirmation(self):
        rc, out = self.run_cli("install", "--game-root", str(self.game), stdin=["n"])
        self.assertEqual(rc, 1, out)
        self.assertIn("[y/N]", self.prompts[0])
        self.assertIn("연결 257개", self.prompts[0])
        self.assertEqual((self.names(), self.user.exists()), ([], False))
        rc, out = self.run_cli("install", "--game-root", str(self.game), stdin=EOFError)       # 입력이 없다
        self.assertEqual(rc, 1, out)
        self.assertEqual(self.names(), [])
        rc, out = self.run_cli("install", "--game-root", str(self.game), stdin=["y"])
        self.assertEqual(rc, 0, out)
        self.assertEqual(len(self.names()), N)

    def test_missing_addons_folder_explains(self):
        rc, out = self.run_cli("install", "--game-root", str(self.root / "nowhere"), "--yes")
        self.assertEqual(rc, 2, out)
        self.assertIn("AddOns 폴더를 찾지 못했습니다", out)
        self.assertIn("--game-root", out)
        self.assertFalse(self.user.exists())

    def test_moved_package_link_of_ours_is_relinked_but_a_foreign_one_is_not(self):
        self.install()
        old = self.root / "old-package-addon"
        link = self.addons / "WowAsk"
        al.remove_link(link)
        mkjunction(link, old)
        shutil.rmtree(old)                                                  # 옛 패키지 위치가 사라졌다(끊긴 연결)
        m = self.marker()
        m_links = al.marker_links(m)
        m_links["WowAsk"] = str(old)                                        # 기록은 옛 대상으로 만든 우리 연결이라고 한다
        al.save_marker(al.marker_path(self.paths), self.addons, m_links, "prod", "0")
        rc, out = self.install()
        self.assertEqual(rc, 0, out)
        self.assertIn("다시 연결 1", out)
        self.assertTrue(al.same_path(self.target("WowAsk"), self.res / "addon" / "WowAsk"))
        # 기록에 없는 다른 대상의 연결은 같은 상황이어도 덮어쓰지 않는다
        al.remove_link(link)
        other = self.root / "other"
        mkjunction(link, other)
        rc, out = self.install()
        self.assertEqual(rc, 1, out)
        self.assertTrue(al.same_path(self.target("WowAsk"), other))

    def test_dev_variant_makes_no_addons_links(self):
        rc, out = self.install("--variant", "dev")
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.names(), [])
        self.assertIn("addon_deploy", out)

    def test_corrupt_marker_is_replaced_on_install(self):
        self.user.mkdir()
        al.marker_path(self.paths).write_text("{not json", encoding="utf-8")
        rc, out = self.install()
        self.assertEqual(rc, 0, out)
        self.assertIn("경고", out)
        self.assertEqual(len(self.marker()["links"]), N)

    def test_partial_failure_still_records_what_was_made(self):
        calls = {"n": 0}
        real = al.make_link

        def flaky(link, target):
            calls["n"] += 1
            if calls["n"] == 4:
                raise OSError("disk")
            real(link, target)
        with mock.patch.object(al, "make_link", flaky):
            rc, out = self.install()
        self.assertEqual(rc, 1, out)
        self.assertEqual(len(self.names()), 3)
        self.assertEqual(sorted(al.marker_links(self.marker())), self.names())      # 만든 3개가 기록돼 uninstall 이 지운다


class GameRunningTest(unittest.TestCase):
    """`addon_link.game_running` 은 `wask install`·`uninstall` 이 묻는 공개 함수다. 호스트를 정해 어느 OS 에서든 같은 결과를 본다
    (진짜 `tasklist`·`ps` 는 부르지 않는다)."""
    WIN, MAC = host_for("win32"), host_for("darwin")

    def run_with(self, stdout: bytes, host=WIN) -> bool:
        return al.game_running(lambda cmd, **kw: SimpleNamespace(stdout=stdout, returncode=0), host=host)

    def test_parse(self):
        self.assertTrue(self.run_with(b"Wow.exe                      1234 Console                    1    300,000 K\r\n"))
        self.assertTrue(self.run_with(b"\r\nwow.exe 99 Console 1 1 K\r\n"))
        none_cp949 = "정보: 지정된 조건에 맞는 실행 중인 작업이 없습니다.".encode("cp949")
        self.assertFalse(self.run_with(none_cp949))                          # cp949 바이트도 디코딩 없이 판정한다
        self.assertFalse(self.run_with(b"NotWow.exe 1 Console 1 1 K\r\n"))
        self.assertFalse(self.run_with(b"x Wow.exe\r\n"))
        self.assertTrue(self.run_with("메모장.exe 1 Console 1 1 K\r\nWow.exe 5 Console 1 1 K\r\n".encode("cp949")))

    def test_unconfirmed_is_an_error_not_false(self):
        """확인하지 못한 것(종료 코드, 시간 초과, 빈 출력)은 실행 안 함으로 보지 않고 OSError 로 올린다."""
        import subprocess
        for host in (self.WIN, self.MAC):
            for res in (SimpleNamespace(stdout=b"", returncode=1), SimpleNamespace(stdout=b"Wow.exe 1 Console 1 1 K", returncode=1),
                        SimpleNamespace(stdout=b"", returncode=0), SimpleNamespace(stdout=None, returncode=0)):
                with self.assertRaises(OSError, msg=(host.id, res)):
                    al.game_running(lambda cmd, **kw: res, host=host)

            def slow(cmd, **kw):
                raise subprocess.TimeoutExpired(cmd, kw.get("timeout"))
            with self.assertRaises(OSError):
                al.game_running(slow, host=host)
            seen = {}
            al.game_running(lambda cmd, **kw: seen.update(kw) or SimpleNamespace(stdout=b"x", returncode=0), host=host)
            self.assertLessEqual(seen.get("timeout"), 30)

    def test_uses_bytes_not_text(self):
        for host in (self.WIN, self.MAC):
            seen = {}

            def run(cmd, **kw):
                seen.update(kw)
                return SimpleNamespace(stdout=b"x", returncode=0)
            al.game_running(run, host=host)
            self.assertNotIn("text", seen)
            self.assertNotIn("encoding", seen)
            self.assertTrue(seen.get("capture_output"))

    def test_darwin_reads_the_process_list(self):
        seen = []

        def ps(cmd, **kw):
            seen.append(cmd)
            return SimpleNamespace(stdout=b"/sbin/launchd\n/Applications/World of Warcraft/_classic_/Wow.app/Contents/MacOS/Wow\n", returncode=0)
        self.assertTrue(al.game_running(ps, host=self.MAC))
        self.assertEqual(seen, [["ps", "-ax", "-o", "comm="]])
        self.assertFalse(self.run_with(b"/sbin/launchd\n/usr/bin/WowHelper\n", host=self.MAC))

    def test_default_host_is_this_os(self):
        """호스트를 주지 않으면 이 프로세스의 OS 로 묻는다(Windows `tasklist`, macOS `ps`, 그 밖은 확인 명령 없이 False)."""
        seen = []

        def run(cmd, **kw):
            seen.append(cmd[0])
            return SimpleNamespace(stdout=b"x\n", returncode=0)
        self.assertFalse(al.game_running(run))
        self.assertEqual(seen, {"windows": ["tasklist"], "darwin": ["ps"]}.get(host_for().id, []))


class GameRootTest(Base):
    def test_precedence_explicit_saved_env_default(self):
        for root in ("a", "b", "c"):
            (self.root / root / "Interface" / "AddOns").mkdir(parents=True)
        a, b, c = (self.root / x for x in "abc")
        env = {wp.ENV_GAME_ROOT: str(c)}
        self.assertEqual(al.find_addons(str(a), str(b), env), a / "Interface" / "AddOns")      # 명시
        self.assertEqual(al.find_addons(None, str(b), env), b / "Interface" / "AddOns")        # 저장된 값
        self.assertEqual(al.find_addons(None, None, env), c / "Interface" / "AddOns")          # 환경 변수
        if not al.addons_dir(wp.DEFAULT_GAME_ROOT).is_dir():                                   # 기본 경로(이 PC 에 게임이 없을 때)
            with self.assertRaises(al.LinkError) as cm:
                al.find_addons(None, None, {})
            self.assertIn(wp.DEFAULT_GAME_ROOT, str(cm.exception))

    def test_accepts_the_addons_folder_itself_and_checks_the_name(self):
        self.assertEqual(al.find_addons(str(self.addons), None, {}), self.addons)
        game = self.root / "Game"                                                              # 이 OS 의 경로 구분자로 쓴 문자열
        self.assertTrue(al.is_addons_path(str(game / "Interface" / "AddOns")))
        self.assertTrue(al.is_addons_path(str(game / "interface" / "addons")))
        self.assertFalse(al.is_addons_path(str(game / "Interface" / "Other")))
        self.assertFalse(al.is_addons_path(str(game / "AddOns")))
        self.assertFalse(al.is_addons_path("AddOns"))
        (self.root / "g2" / "Interface").mkdir(parents=True)
        with self.assertRaises(al.LinkError):
            al.find_addons(str(self.root / "g2"), None, {})                                   # Interface 는 있으나 AddOns 가 없다

    def test_explicit_game_root_beats_the_saved_one_in_install(self):
        self.install()
        other = self.root / "game2"
        (other / "Interface" / "AddOns").mkdir(parents=True)
        rc, out = self.run_cli("install", "--game-root", str(other), "--yes")
        self.assertEqual(rc, 1, out)                                        # 명시한 값이 이긴다. 기록과 다르면 먼저 uninstall 하라고 멈춘다
        self.assertIn(str(other), out)
        self.assertEqual(list((other / "Interface" / "AddOns").iterdir()), [])
        # 옵션이 없으면 저장된 값(기록의 AddOns)을 쓴다: 환경 변수가 있어도 저장된 값이 먼저다
        third = self.root / "game3"
        (third / "Interface" / "AddOns").mkdir(parents=True)
        os.environ[wp.ENV_GAME_ROOT] = str(third)
        rc, out = self.run_cli("install", "--yes")
        self.assertEqual(rc, 0, out)
        self.assertEqual(list((third / "Interface" / "AddOns").iterdir()), [])


class UninstallTest(Base):
    def setUp(self):
        super().setUp()
        self.assertEqual(self.install()[0], 0)

    def test_removes_only_links_and_keeps_data(self):
        rc, out = self.uninstall()
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.names(), [])
        self.assertTrue((self.res / "addon" / "WowAsk" / "WowAsk.toc").is_file())      # 원본은 그대로
        self.assertEqual(len(list((self.user / "slots").glob("WowAskSlot*/Data.lua"))), slots.N_SLOTS)
        self.assertTrue(self.paths.db_path.is_file())
        self.assertFalse(al.marker_path(self.paths).exists())
        self.assertIn("uv tool uninstall wow-ask", out)
        rc, out = self.uninstall()                                          # 다시 실행하면 지울 것이 없다
        self.assertEqual(rc, 0, out)
        self.assertIn("기록이 없습니다", out)

    def test_foreign_junction_and_real_folders_are_left_alone(self):
        foreign = self.root / "foreign"
        al.remove_link(self.addons / "WowAskSlot003")
        mkjunction(self.addons / "WowAskSlot003", foreign)                  # 이름은 같으나 남의 대상
        (foreign / "keep.txt").write_text("x", encoding="utf-8")
        al.remove_link(self.addons / "WowAskSlot004")
        (self.addons / "WowAskSlot004").mkdir()                             # 연결이 아닌 실제 폴더
        (self.addons / "WowAskSlot004" / "mine.txt").write_text("x", encoding="utf-8")
        rc, out = self.uninstall()
        self.assertEqual(rc, 0, out)
        self.assertIn("지움 255, 이미 없음 0, 건드리지 않음 2", out)            # 계획이 연결이 아닌 것을 지울 것으로 세지 않는다
        self.assertEqual(self.names(), ["WowAskSlot003", "WowAskSlot004"])
        self.assertTrue(al.same_path(self.target("WowAskSlot003"), foreign))
        self.assertTrue((foreign / "keep.txt").is_file())
        self.assertTrue((self.addons / "WowAskSlot004" / "mine.txt").is_file())
        self.assertEqual(sorted(al.marker_links(self.marker())), ["WowAskSlot003", "WowAskSlot004"])   # 건너뛴 것은 기록에 남는다

    def test_sibling_and_foreign_names_are_untouched(self):
        keep = ["WowAskSlot001-backup", "WowAskSlot0010", "WowAsk2", "WowAsk-dev", "WowAskDevSlot001", "WowAskSlot257", "OtherAddon"]
        for n in keep:
            if n == "WowAskDevSlot001":
                mkjunction(self.addons / n, self.root / "dev-slot")
            else:
                (self.addons / n).mkdir()
                (self.addons / n / "f.txt").write_text("x", encoding="utf-8")
        rc, out = self.uninstall()
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.names(), sorted(keep))
        self.assertTrue(al.is_link(self.addons / "WowAskDevSlot001"))

    def test_links_not_in_the_marker_are_never_removed(self):
        al.marker_path(self.paths).unlink()
        rc, out = self.uninstall()
        self.assertEqual(rc, 0, out)
        self.assertEqual(len(self.names()), N)                              # 같은 대상이어도 기록이 없으면 건드리지 않는다
        # 기록에서 한 이름이 빠져 있으면 그 연결만 남는다
        al.save_marker(al.marker_path(self.paths), self.addons,
                       {n: str(al.expected_target(n, self.paths)) for n in (slots.slot_name(k, "prod") for k in range(1, slots.N_SLOTS + 1))},
                       "prod", "0")
        rc, out = self.uninstall()
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.names(), ["WowAsk"])

    def test_curseforge_folder_is_never_removed(self):
        """CurseForge 로 설치된 실제 `WowAsk` 폴더는 uninstall 이 지우지 않는다(기록이 그 이름을 우리 연결이라고 적어 놓아도)."""
        self.assertEqual(self.uninstall()[0], 0)                            # 먼저 우리 연결을 모두 걷는다
        cf = self.addons / "WowAsk"
        cf.mkdir()
        (cf / "WowAsk.toc").write_text("## Title: cf\n", encoding="utf-8")
        (cf / "WowAsk.lua").write_text("-- cf\n", encoding="utf-8")
        self.assertEqual(self.install()[0], 0)
        rc, out = self.uninstall()
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.names(), ["WowAsk"])                          # 슬롯 연결만 사라졌다
        self.assertTrue((cf / "WowAsk.toc").is_file() and (cf / "WowAsk.lua").is_file())
        # 기록을 손으로 고쳐 WowAsk 를 우리 연결인 것처럼 적어도 같다
        links = {"WowAsk": str(al.expected_target("WowAsk", self.paths))}
        al.save_marker(al.marker_path(self.paths), self.addons, links, "prod", "0")
        rc, out = self.uninstall()
        self.assertEqual(rc, 0, out)
        self.assertTrue((cf / "WowAsk.toc").is_file() and (cf / "WowAsk.lua").is_file())
        self.assertIn("기록에서만 뺌 1", out)                                  # 기록만 정리하고 폴더는 건드리지 않는다
        self.assertIsNone(self.marker())

    def test_unicode_digit_names_are_not_ours(self):
        """전각·아랍인도 숫자로 쓴 이름은 `int()` 로는 1~256 이지만 이 도구의 이름이 아니다(기록과 대상이 일치해도 지우지 않는다)."""
        for n in ("WowAskSlot００７", "WowAskSlot" + "".join(chr(0x660 + int(c)) for c in "007"), "WowAskSlot٠٠٧"):
            self.assertFalse(al.expected_name(n), n)
            self.assertEqual(al.expected_name(n), False)
        self.assertTrue(al.expected_name("WowAskSlot007"))
        names = ["WowAskSlot００７", "WowAskSlot٠٠٨"]
        links = al.marker_links(self.marker())
        for n in names:
            tgt = self.user / "slots" / n
            mkjunction(self.addons / n, tgt)                                # 기록한 대상과 같은 실제 연결
            links[n] = str(tgt)
        al.save_marker(al.marker_path(self.paths), self.addons, links, "prod", "0")
        rc, out = self.uninstall()
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.names(), sorted(names))
        self.assertTrue(all(al.is_link(self.addons / n) for n in names))
        self.assertIn("건드리지 않음 2", out)

    def test_slot_numbers_outside_1_to_256_are_not_ours(self):
        """000 과 257 은 이름 모양은 맞지만 범위 밖이다: 기록과 대상이 정확해도 지우지 않는다(경계 번호 001·256 은 지운다)."""
        for n, ok in (("WowAskSlot000", False), ("WowAskSlot001", True), ("WowAskSlot256", True), ("WowAskSlot257", False), ("WowAskSlot999", False),
                      ("WowAskSlot01", False), ("WowAskSlot0001", False)):
            self.assertEqual(al.expected_name(n), ok, n)
        outside = ["WowAskSlot000", "WowAskSlot257"]
        links = al.marker_links(self.marker())
        for n in outside:
            tgt = self.user / "slots" / n                                   # 정확한 `<슬롯 루트>/<이름>`
            mkjunction(self.addons / n, tgt)
            links[n] = str(tgt)
        al.save_marker(al.marker_path(self.paths), self.addons, links, "prod", "0")
        rc, out = self.uninstall()
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.names(), outside)
        self.assertTrue(all(al.is_link(self.addons / n) for n in outside))
        self.assertIn("건드리지 않음 2", out)

    def test_wowask_that_became_a_curseforge_folder_is_only_dropped_from_the_record(self):
        link = self.addons / "WowAsk"
        al.remove_link(link)
        link.mkdir()
        (link / "WowAsk.toc").write_text("## Title: cf\n", encoding="utf-8")
        (link / "WowAsk.lua").write_text("-- cf\n", encoding="utf-8")
        rc, out = self.uninstall("--dry-run")
        self.assertEqual(rc, 0, out)
        self.assertIn("기록에서만 뺌 1", out)
        self.assertIn("WowAsk", al.marker_links(self.marker()))             # dry-run 은 기록도 건드리지 않는다
        rc, out = self.uninstall()
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.names(), ["WowAsk"])
        self.assertTrue((link / "WowAsk.toc").is_file() and (link / "WowAsk.lua").is_file())
        self.assertIsNone(self.marker())                                    # 슬롯도 모두 지웠고 기록은 비었다

    def test_boundary_a_tampered_marker_cannot_aim_the_removal(self):
        """기록의 대상이 이 설치의 애드온·슬롯 폴더가 아니면, 지금 연결이 그 대상을 가리켜도 지우지 않는다. 이름이 이 도구의 것이 아니면 경로로 쓰지 않는다."""
        foreign = self.root / "foreign"
        al.remove_link(self.addons / "WowAskSlot001")
        mkjunction(self.addons / "WowAskSlot001", foreign)
        victim = self.root / "victim"
        victim.mkdir()
        hostile = {"WowAskSlot999": self.addons / "WowAskSlot999",          # 범위 밖 번호
                   "../evil": self.addons.parent / "evil",                  # 경로를 벗어나는 이름(AddOns 의 형제)
                   "WowAskSlot0020": self.addons / "WowAskSlot0020",        # 형제 접두 이름
                   "WowAsk-dev": self.addons / "WowAsk-dev"}                # 다른 변형의 이름
        for link in hostile.values():
            al.make_link(link, victim)                                      # 실제로 있는 링크이고 기록의 대상과 같다
        links = al.marker_links(self.marker())
        links["WowAskSlot001"] = str(foreign)                               # 기록도, 지금 연결도 남의 폴더
        links.update({n: str(victim) for n in hostile})
        al.save_marker(al.marker_path(self.paths), self.addons, links, "prod", "0")
        rc, out = self.uninstall()
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.names(), sorted(["WowAskSlot001", "WowAskSlot999", "WowAskSlot0020", "WowAsk-dev"]))
        self.assertTrue(al.is_link(self.addons.parent / "evil"))
        self.assertTrue(victim.is_dir())
        self.assertIn("건드리지 않습니다", out)

    def test_target_must_be_exactly_this_installs_folder(self):
        """슬롯 폴더 아래의 다른 폴더나 형제 접두 폴더를 가리키는 연결(기록도 같음)은 지우지 않는다."""
        for name, bad in (("WowAskSlot001", self.user / "slots" / "WowAskSlot001" / "sub"),
                          ("WowAskSlot002", self.user / "slots" / "WowAskSlot002-evil"),
                          ("WowAsk", self.res / "addon" / "WowAsk2")):
            al.remove_link(self.addons / name)
            mkjunction(self.addons / name, bad)
            links = al.marker_links(self.marker())
            links[name] = str(bad)
            al.save_marker(al.marker_path(self.paths), self.addons, links, "prod", "0")
        rc, out = self.uninstall()
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.names(), ["WowAsk", "WowAskSlot001", "WowAskSlot002"])

    def test_dry_run_and_running_game_remove_nothing(self):
        rc, out = self.uninstall("--dry-run")
        self.assertEqual(rc, 0, out)
        self.assertEqual(len(self.names()), N)
        self.assertTrue(al.marker_path(self.paths).is_file())
        self.running = True
        rc, out = self.uninstall()
        self.assertEqual(rc, 2, out)
        self.assertEqual(len(self.names()), N)

    def test_confirmation_can_decline(self):
        rc, out = self.run_cli("uninstall", stdin=["n"])
        self.assertEqual(rc, 1, out)
        self.assertEqual(len(self.names()), N)
        rc, out = self.run_cli("uninstall", stdin=["y"])
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.names(), [])

    def test_uses_the_recorded_addons_folder_and_checks_its_name(self):
        rc, out = self.run_cli("uninstall", "--yes")                         # --game-root 없이 기록의 AddOns 폴더를 쓴다
        self.assertEqual((rc, self.names()), (0, []), out)
        self.assertEqual(self.install()[0], 0)
        m = self.marker()
        other = self.root / "game" / "Interface" / "Other"
        other.mkdir()                                                       # 폴더는 있으나 이름이 AddOns 가 아니다
        al.save_marker(al.marker_path(self.paths), other, al.marker_links(m), "prod", "0")
        rc, out = self.run_cli("uninstall", "--yes")
        self.assertEqual(rc, 2, out)
        self.assertIn("Interface", out)
        self.assertEqual(len(self.names()), N)
        rc, out = self.run_cli("uninstall", "--yes", "--game-root", str(self.root / "nowhere"))
        self.assertEqual(rc, 2, out)

    def test_corrupt_marker_removes_nothing(self):
        al.marker_path(self.paths).write_text("{not json", encoding="utf-8")
        rc, out = self.uninstall()
        self.assertEqual(rc, 1, out)
        self.assertEqual(len(self.names()), N)

    def test_dev_checkout_is_pointed_to_the_scripts(self):
        with mock.patch.object(cli.wask_paths, "packaged_resource_dir", return_value=None):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = cli.main(["uninstall", "--data-dir", str(self.user)])
        self.assertEqual(rc, 2)
        self.assertIn("uninstall.ps1", buf.getvalue())


class DoctorLinkTest(Base):
    def doctor(self, **kw):
        a = SimpleNamespace(resource_dir=str(self.res), data_dir=str(self.user), variant="prod", game_root=str(self.game), port=1, json=True, **kw)
        return {c["name"]: c for c in cli.doctor_checks(a)}

    def snapshot(self):
        return sorted((str(p), al.is_link(p)) for p in self.addons.iterdir()), sorted(str(p) for p in self.root.rglob("*") if "db" not in p.parts)

    def test_no_links(self):
        c = self.doctor()
        self.assertEqual(c["애드온 연결"]["state"], "warn")
        self.assertIn("연결 없음", c["애드온 연결"]["detail"])
        self.assertEqual(c["애드온 연결"]["fix"], "wask install")
        self.assertNotIn("연결 기록", c)

    def test_complete_install_is_ok_and_consistent(self):
        self.install()
        before = self.snapshot()
        c = self.doctor()
        self.assertEqual(c["애드온 연결"]["state"], "ok", c["애드온 연결"])
        self.assertIn("257/257", c["애드온 연결"]["detail"])
        self.assertEqual(c["연결 기록"]["state"], "ok", c["연결 기록"])
        self.assertEqual(self.snapshot(), before)                            # 읽기 전용

    def test_broken_links_are_failures_and_are_not_repaired(self):
        self.install()
        shutil.rmtree(self.res / "addon" / "WowAsk")                         # 패키지 폴더가 사라졌다
        shutil.rmtree(self.user / "slots" / "WowAskSlot002")
        before = self.snapshot()
        c = self.doctor()
        self.assertEqual(c["애드온 연결"]["state"], "fail")
        self.assertIn("끊긴 연결 2개", c["애드온 연결"]["detail"])
        self.assertIn("wask install", c["애드온 연결"]["fix"])
        self.assertEqual(self.snapshot(), before)

    def test_partial_links(self):
        self.install()
        for k in (7, 8, 9):
            al.remove_link(self.addons / slots.slot_name(k, "prod"))
        c = self.doctor()
        self.assertEqual(c["애드온 연결"]["state"], "warn")
        self.assertIn("254/257", c["애드온 연결"]["detail"])
        self.assertIn("없음 3개", c["애드온 연결"]["detail"])
        self.assertEqual(c["연결 기록"]["state"], "warn")                     # 기록에는 있으나 연결이 없다
        self.assertIn("기록에는 있으나", c["연결 기록"]["detail"])

    def test_link_to_somewhere_else_and_real_folder_are_wrong_not_ok(self):
        self.install()
        al.remove_link(self.addons / "WowAskSlot001")
        mkjunction(self.addons / "WowAskSlot001", self.root / "elsewhere")
        al.remove_link(self.addons / "WowAskSlot002")
        (self.addons / "WowAskSlot002").mkdir()
        c = self.doctor()
        self.assertEqual(c["애드온 연결"]["state"], "warn")
        self.assertIn("다른 곳을 가리키거나 연결이 아닌 것 2개", c["애드온 연결"]["detail"])
        self.assertIn("255/257", c["애드온 연결"]["detail"])

    def test_marker_missing_or_corrupt_or_with_unrecorded_links(self):
        self.install()
        al.marker_path(self.paths).unlink()
        c = self.doctor()
        self.assertEqual(c["애드온 연결"]["state"], "ok")
        self.assertEqual(c["연결 기록"]["state"], "warn")
        self.assertIn("기록이 없습니다", c["연결 기록"]["detail"])
        al.marker_path(self.paths).write_text("{bad", encoding="utf-8")
        self.assertEqual(self.doctor()["연결 기록"]["state"], "warn")
        links = {n: t for n, t in {slots.slot_name(k, "prod"): str(self.user / "slots" / slots.slot_name(k, "prod")) for k in range(1, 257)}.items()}
        al.save_marker(al.marker_path(self.paths), self.addons, links, "prod", "0")          # WowAsk 만 기록에서 빠졌다
        c = self.doctor()
        self.assertEqual(c["연결 기록"]["state"], "warn")
        self.assertIn("기록에 없는 것 1개(예: WowAsk)", c["연결 기록"]["detail"])

    def test_curseforge_addon_folder_with_linked_slots_is_ok(self):
        cf = self.addons / "WowAsk"
        cf.mkdir()
        (cf / "WowAsk.toc").write_text("x", encoding="utf-8")
        self.install()
        c = self.doctor()
        self.assertEqual(c["애드온 연결"]["state"], "ok", c["애드온 연결"])
        self.assertIn("CurseForge", c["애드온 연결"]["detail"])
        self.assertEqual(c["연결 기록"]["state"], "ok", c["연결 기록"])

    def test_uses_the_saved_game_root_from_the_marker(self):
        self.install()
        a = SimpleNamespace(resource_dir=str(self.res), data_dir=str(self.user), variant="prod", game_root=None, port=1, json=True)
        c = {x["name"]: x for x in cli.doctor_checks(a)}
        self.assertEqual(c["애드온 연결"]["state"], "ok", c["애드온 연결"])

    def test_missing_addons_folder_is_a_warning(self):
        a = SimpleNamespace(resource_dir=str(self.res), data_dir=str(self.user), variant="prod", game_root=str(self.root / "nowhere"), port=1, json=True)
        c = {x["name"]: x for x in cli.doctor_checks(a)}
        self.assertEqual(c["애드온 연결"]["state"], "warn")
        self.assertIn("AddOns 폴더 없음", c["애드온 연결"]["detail"])


class DevCheckoutTest(unittest.TestCase):
    def test_doctor_in_a_checkout_points_to_install_ps1_not_wask_install(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("WASK_TEST_TMP") or None) as d:
            (Path(d) / "game" / "Interface" / "AddOns").mkdir(parents=True)
            a = SimpleNamespace(resource_dir=None, data_dir=str(Path(d) / "user"), variant="prod", game_root=str(Path(d) / "game"), port=1, json=True)
            with mock.patch.object(cli.wask_paths, "packaged_resource_dir", return_value=None), mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop(wp.ENV_RESOURCE_DIR, None)
                c = {x["name"]: x for x in cli.doctor_checks(a)}
            fix = c["애드온 연결"]["fix"]
            self.assertIn("install.ps1 -Variant prod", fix)
            self.assertNotIn("wask install", fix)
            self.assertNotIn("연결 기록", c)                                  # 체크아웃에는 연결 기록이 없다

    def test_uninstall_help_says_what_it_really_reads(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), self.assertRaises(SystemExit):
            cli.main(["uninstall", "--help"])
        text = " ".join(buf.getvalue().split())
        self.assertIn("연결 기록에 적힌 AddOns 폴더", text)
        self.assertIn("환경 변수 WOWF_GAME_ROOT 와 기본 경로는 보지 않는다", text)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), self.assertRaises(SystemExit):
            cli.main(["install", "--help"])
        self.assertIn("환경 변수 WOWF_GAME_ROOT", " ".join(buf.getvalue().split()))


    def test_install_in_a_checkout_exits_2_and_writes_nothing(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("WASK_TEST_TMP") or None) as d:
            data = Path(d) / "user"
            game = Path(d) / "game" / "Interface" / "AddOns"
            game.mkdir(parents=True)
            buf = io.StringIO()
            with mock.patch.object(cli.wask_paths, "packaged_resource_dir", return_value=None), contextlib.redirect_stdout(buf):
                os.environ.pop(wp.ENV_RESOURCE_DIR, None)
                rc = cli.main(["install", "--data-dir", str(data), "--game-root", str(Path(d) / "game"), "--yes"])
            self.assertEqual(rc, 2)
            self.assertIn("개발 체크아웃", buf.getvalue())
            self.assertFalse(data.exists())
            self.assertEqual(list(game.iterdir()), [])


class MarkerTest(unittest.TestCase):
    def test_roundtrip_atomic_and_validation(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("WASK_TEST_TMP") or None) as d:
            p = Path(d) / "sub" / al.MARKER_FILE
            self.assertIsNone(al.load_marker(p))
            al.save_marker(p, Path(d) / "Interface" / "AddOns", {"WowAskSlot002": "b", "WowAsk": "a"}, "prod", "9")
            m = al.load_marker(p)
            self.assertEqual([x["name"] for x in m["links"]], ["WowAsk", "WowAskSlot002"])
            self.assertEqual(sorted(x.name for x in p.parent.iterdir()), [al.MARKER_FILE])      # 임시 파일이 남지 않는다
            al.save_marker(p, Path(d), {}, "prod", "9")                                       # 비면 지운다
            self.assertFalse(p.exists())
            for bad in ("[]", '{"schema": 2, "addons": "x", "links": []}', '{"schema": 1, "addons": "x", "links": [{"name": 1, "target": "t"}]}',
                        '{"schema": 1, "addons": "x", "links": [{"name": "a", "target": "t"}, {"name": "a", "target": "t"}]}'):
                p.parent.mkdir(exist_ok=True)
                p.write_text(bad, encoding="utf-8")
                with self.assertRaises(al.LinkError, msg=bad):
                    al.load_marker(p)


if __name__ == "__main__":
    unittest.main()
