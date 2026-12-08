"""바탕화면·시작 메뉴 바로가기와 아이콘(`wask install`, `wask uninstall`, `wask doctor`, wask/shortcuts.py)의 시험(docs/36c 8절).

모두 임시 폴더(WASK_TEST_TMP 가 있으면 그 아래) 안에서 돈다. 실제 바탕화면·시작 메뉴, 실제 게임 폴더, `%LOCALAPPDATA%` 는 쓰지 않는다:
바탕화면·시작 메뉴 위치(`shortcuts.known_folders`), 창 시작 파일 위치(`shortcuts.window_exe`), `Wow.exe` 실행 확인을 시험이 주입한다.
대부분은 바로가기 모양을 Windows `.lnk` 로 고정하고(test_addon_link.Base) `.lnk` 읽기·쓰기를 가짜(내용이 `FAKE-LNK` 로 시작하는 보통 파일)로 바꿔
실제 파일에서 계획과 경계를 시험하고, `RealPowerShellTest` 만 실제 PowerShell `WScript.Shell` 로 임시 폴더에 `.lnk` 를 만들고 읽고 지운다.
macOS 의 `와스크.command` 는 가짜 없이 임시 바탕화면에 진짜 파일을 쓰고 읽는다(`CommandFileTest`, `MacInstallTest`. 어느 OS 에서든 돈다).

python -X utf8 -m unittest tools/wowf_ask/test_shortcuts.py
"""
import base64
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import wask.addon_link as al  # noqa: E402
import wask.cli as cli  # noqa: E402
import wask.shortcuts as sc  # noqa: E402
import wask.wask_paths as wp  # noqa: E402
from test_addon_link import Base as LinkBase  # noqa: E402
from wask.host import host_for  # noqa: E402

REAL = {n: getattr(sc, n) for n in ("known_folders", "read_targets", "create_lnks", "window_exe")}      # 주입하기 전의 진짜 함수
REAL_PS = sc._ps
ICO_BYTES = b"\x00\x00\x01\x00\x00\x00fake-ico"
FAKE = b"FAKE-LNK\n"


def fake_lnk(target) -> bytes:
    return FAKE + str(target).encode("utf-8") + b"\n"


class FakeShell:
    """PowerShell 부분의 가짜: `.lnk` 는 `FAKE-LNK\\n<대상>\\n` 보통 파일이다. 호출을 기록한다."""

    def __init__(self, desktop: Path, programs: Path):
        self.folders = {"desktop": desktop, "programs": programs}
        self.created: list = []
        self.read_calls = 0
        self.fail_folders = None
        self.fail_read = None
        self.fail_create = None
        self.interrupt_after = None          # 이만큼 만든 뒤 KeyboardInterrupt

    def known_folders(self):
        if self.fail_folders:
            raise sc.ShortcutError(self.fail_folders)
        return dict(self.folders)

    def read_targets(self, paths):
        self.read_calls += 1
        if self.fail_read:
            raise sc.ShortcutError(self.fail_read)
        out = []
        for p in paths:
            p = Path(p)
            if p.is_file() and not al.is_link(p) and p.read_bytes().startswith(FAKE):
                out.append(p.read_bytes()[len(FAKE):].decode("utf-8").splitlines()[0])
            else:
                out.append(None)
        return out

    def create_lnks(self, paths, target, cwd, icon):
        if self.fail_create:
            raise sc.ShortcutError(self.fail_create)
        for i, p in enumerate(paths):
            if self.interrupt_after is not None and i >= self.interrupt_after:
                raise KeyboardInterrupt
            Path(p).write_bytes(fake_lnk(target))
            self.created.append((str(p), str(target), str(cwd), str(icon)))


class SBase(LinkBase):
    fake_ps = True            # False 이면 `.lnk` 읽기·쓰기는 진짜 PowerShell 을 쓴다(위치와 시작 파일은 어느 쪽이든 주입한다)

    def setUp(self):
        super().setUp()
        (self.res / "dashboard").mkdir(parents=True, exist_ok=True)
        (self.res / "dashboard" / sc.ICO_NAME).write_bytes(ICO_BYTES)
        self.desktop = self.root / "desk top"          # OneDrive 로 옮겨진 것처럼 사용자 폴더 밖, 공백이 있는 이름
        self.programs = self.root / "start" / "Programs"
        self.desktop.mkdir()
        self.programs.mkdir(parents=True)
        self.bin = self.root / "venv" / "Scripts"
        self.bin.mkdir(parents=True)
        self.exe = self.bin / sc.WINDOW_EXE
        self.exe.write_bytes(b"MZ")
        self.shell = FakeShell(self.desktop, self.programs)
        self.exe_present = True
        fakes = [("known_folders", self.shell.known_folders), ("window_exe", lambda executable=None: self.exe if self.exe_present else None)]
        if self.fake_ps:
            fakes += [("read_targets", self.shell.read_targets), ("create_lnks", self.shell.create_lnks)]
        for name, fn in fakes:
            p = mock.patch.object(sc, name, fn)
            p.start()
            self.addCleanup(p.stop)
        self.desk_lnk = self.desktop / sc.LNK_NAME
        self.prog_lnk = self.programs / sc.LNK_NAME
        self.ico = self.user / sc.ICO_NAME

    def sc_record(self):
        return al.marker_shortcuts(self.marker())

    def tree(self, *roots):
        out = []
        for r in roots:
            for dp, dns, fns in os.walk(r):
                for n in dns + fns:
                    p = Path(dp) / n
                    out.append((str(p), p.read_bytes() if p.is_file() and not al.is_link(p) else None))
        return sorted(out)


class InstallShortcutTest(SBase):
    def test_creates_both_shortcuts_copies_the_icon_and_records_them(self):
        rc, out = self.install()
        self.assertEqual(rc, 0, out)
        for p in (self.desk_lnk, self.prog_lnk):
            self.assertEqual(p.read_bytes(), fake_lnk(self.exe))
        self.assertEqual(self.ico.read_bytes(), ICO_BYTES)
        self.assertEqual(sorted(c[0] for c in self.shell.created), sorted([str(self.desk_lnk), str(self.prog_lnk)]))
        for c in self.shell.created:
            self.assertEqual(c[1:], (str(self.exe), str(self.user), str(self.ico)))      # 대상, 작업 폴더(사용자 데이터 폴더), 아이콘(복사한 것)
        rec = self.sc_record()
        self.assertEqual(rec["icon"], str(self.ico))
        self.assertEqual({(x["kind"], x["path"], x["folder"], x["target"]) for x in rec["files"]},
                         {("desktop", str(self.desk_lnk), str(self.desktop), str(self.exe)),
                          ("programs", str(self.prog_lnk), str(self.programs), str(self.exe))})
        self.assertEqual(len(self.marker()["links"]), 257)                # 연결 기록은 그대로다
        self.assertFalse(list(self.user.glob("*.tmp")))

    def test_folders_come_from_the_shell_api_not_from_a_guess(self):
        other = self.root / "OneDrive" / "바탕 화면"
        other.mkdir(parents=True)
        self.shell.folders["desktop"] = other
        self.assertEqual(self.install()[0], 0)
        self.assertTrue((other / sc.LNK_NAME).is_file())
        self.assertFalse(self.desk_lnk.exists())

    def test_without_the_window_exe_nothing_is_made_and_nothing_is_asked(self):
        self.exe_present = False
        rc, out = self.run_cli("install", "--game-root", str(self.game), stdin=["y"])          # 질문은 연결 하나뿐이다
        self.assertEqual(rc, 0, out)
        self.assertIn("창 시작 파일(waskw.exe)이 없어 바로가기를 만들지 않습니다(이 판에는 앱 창이 없습니다)", out)
        self.assertEqual(len(self.prompts), 1)
        self.assertEqual((list(self.desktop.iterdir()), list(self.programs.iterdir()), self.ico.exists()), ([], [], False))
        self.assertNotIn("shortcuts", self.marker())
        self.assertEqual(self.shell.read_calls, 0)

    def test_the_window_exe_is_looked_up_next_to_the_interpreter(self):
        real = REAL["window_exe"]
        d = self.root / "py"
        d.mkdir()
        self.assertIsNone(real(d / "python.exe"))
        (d / sc.WINDOW_EXE).write_bytes(b"MZ")
        self.assertEqual(real(d / "python.exe"), d / sc.WINDOW_EXE)
        (d / sc.WINDOW_EXE).unlink()
        (d / sc.WINDOW_EXE).mkdir()
        self.assertIsNone(real(d / "python.exe"))                        # 폴더는 시작 파일이 아니다

    def test_question_is_default_yes_and_separate_from_the_link_question(self):
        rc, out = self.run_cli("install", "--game-root", str(self.game), stdin=["y", ""])          # 빈 답은 예
        self.assertEqual(rc, 0, out)
        self.assertIn("[y/N]", self.prompts[0])
        self.assertIn("[Y/n]", self.prompts[1])
        self.assertIn("바로가기 2개", self.prompts[1])
        self.assertTrue(self.desk_lnk.is_file() and self.prog_lnk.is_file())

    def test_declining_or_no_input_skips_only_the_shortcuts(self):
        for answer in ("n", "no", "아니오", "x", EOFError):
            with self.subTest(answer=answer):
                self.setUp()
                rc, out = self.run_cli("install", "--game-root", str(self.game), stdin=["y", answer])
                self.assertEqual(rc, 0, out)
                self.assertEqual(len(self.names()), 257)                               # 연결은 만들었다
                self.assertEqual((list(self.desktop.iterdir()), list(self.programs.iterdir()), self.ico.exists()), ([], [], False))
                self.assertNotIn("shortcuts", self.marker())
                self.assertEqual(self.shell.created, [])

    def test_declining_the_link_question_cancels_before_any_shortcut_question(self):
        rc, out = self.run_cli("install", "--game-root", str(self.game), stdin=["n"])
        self.assertEqual(rc, 1, out)
        self.assertEqual(len(self.prompts), 1)
        self.assertEqual((self.names(), list(self.desktop.iterdir()), self.user.exists()), ([], [], False))

    def test_yes_creates_without_asking(self):
        rc, out = self.run_cli("install", "--game-root", str(self.game), "--yes")
        self.assertEqual(rc, 0, out)
        self.assertTrue(self.desk_lnk.is_file())

    def test_no_shortcuts_option_skips_and_does_not_ask(self):
        rc, out = self.run_cli("install", "--game-root", str(self.game), "--no-shortcuts", stdin=["y"])
        self.assertEqual(rc, 0, out)
        self.assertEqual(len(self.prompts), 1)
        self.assertIn("--no-shortcuts", out)
        self.assertEqual((list(self.desktop.iterdir()), list(self.programs.iterdir()), self.ico.exists()), ([], [], False))
        self.assertEqual(self.shell.read_calls, 0)

    def test_dry_run_shows_the_plan_and_writes_nothing(self):
        before = self.tree(self.desktop, self.programs, self.game)
        rc, out = self.run_cli("install", "--game-root", str(self.game), "--dry-run")
        self.assertEqual(rc, 0, out)
        self.assertIn(str(self.desk_lnk), out)
        self.assertIn(str(self.prog_lnk), out)
        self.assertIn("바탕화면", out)
        self.assertIn("시작 메뉴", out)
        self.assertIn(str(self.ico), out)
        self.assertEqual(self.shell.created, [])
        self.assertEqual(self.tree(self.desktop, self.programs, self.game), before)
        self.assertFalse(self.user.exists())

    def test_dev_variant_makes_no_shortcuts(self):
        rc, out = self.run_cli("install", "--variant", "dev", "--yes")
        self.assertEqual(rc, 0, out)
        self.assertEqual((self.shell.created, list(self.desktop.iterdir()), self.shell.read_calls), ([], [], 0))

    def test_an_os_without_the_app_window_makes_no_shortcuts_and_says_so(self):
        real = host_for
        with mock.patch("wask.host.host_for", lambda platform=None: real(platform or "linux")):
            rc, out = self.install()
        self.assertEqual(rc, 0, out)
        self.assertIn("바로가기: Windows 와 macOS 에서만 만듭니다", out)
        self.assertEqual(len(self.names()), 257)
        self.assertEqual((self.shell.created, list(self.desktop.iterdir()), self.shell.read_calls, self.ico.exists()), ([], [], 0, False))

    def test_rerun_is_idempotent_and_does_not_ask_again(self):
        self.assertEqual(self.install()[0], 0)
        rec = self.sc_record()
        stamp = (self.desk_lnk.stat().st_mtime_ns, self.ico.stat().st_mtime_ns)
        self.shell.created.clear()
        rc, out = self.run_cli("install", "--game-root", str(self.game), stdin=["y"])
        self.assertEqual(rc, 0, out)
        self.assertEqual(len(self.prompts), 1)                                       # 같은 것은 묻지 않는다
        self.assertEqual(self.shell.created, [])
        self.assertEqual(self.sc_record(), rec)
        self.assertEqual((self.desk_lnk.stat().st_mtime_ns, self.ico.stat().st_mtime_ns), stamp)

    def test_an_existing_shortcut_to_our_exe_is_adopted_into_the_record(self):
        self.desk_lnk.write_bytes(fake_lnk(self.exe))             # 사용자가 같은 대상으로 만들어 둔 것
        rc, out = self.run_cli("install", "--game-root", str(self.game), stdin=["y", ""])
        self.assertEqual(rc, 0, out)
        self.assertEqual([c[0] for c in self.shell.created], [str(self.prog_lnk)])
        self.assertEqual(len(self.sc_record()["files"]), 2)

    def test_foreign_shortcut_is_never_overwritten(self):
        mine = fake_lnk(self.root / "elsewhere.exe")
        self.desk_lnk.write_bytes(mine)
        rc, out = self.install()
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.desk_lnk.read_bytes(), mine)                            # 그대로
        self.assertEqual(self.prog_lnk.read_bytes(), fake_lnk(self.exe))              # 다른 위치는 만든다
        self.assertEqual([x["kind"] for x in self.sc_record()["files"]], ["programs"])
        self.assertIn("건드리지 않음", out)

    def test_a_plain_file_or_a_folder_with_the_name_is_never_replaced(self):
        self.desk_lnk.write_bytes(b"not a shortcut")
        self.prog_lnk.mkdir()
        (self.prog_lnk / "keep.txt").write_text("x", encoding="utf-8")
        rc, out = self.install()
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.desk_lnk.read_bytes(), b"not a shortcut")
        self.assertEqual((self.prog_lnk / "keep.txt").read_text(encoding="utf-8"), "x")
        self.assertEqual(self.shell.created, [])
        self.assertNotIn("shortcuts", self.marker())
        self.assertFalse(self.ico.exists())                                          # 만들 것이 없으면 아이콘도 복사하지 않는다

    def test_a_junction_with_the_name_is_never_followed_or_replaced(self):
        tgt = self.root / "real"
        tgt.mkdir()
        (tgt / "keep.txt").write_text("x", encoding="utf-8")
        al.make_link(self.desk_lnk, tgt)
        self.assertEqual(self.install()[0], 0)
        self.assertTrue(al.is_link(self.desk_lnk))
        self.assertEqual((tgt / "keep.txt").read_text(encoding="utf-8"), "x")
        self.assertEqual([x["kind"] for x in self.sc_record()["files"]], ["programs"])

    def test_a_file_symlink_with_the_name_is_never_written_through(self):
        real = self.root / "someone-elses.lnk"
        real.write_bytes(fake_lnk(self.exe))                 # 대상까지 우리 것과 같아 읽기만으로는 구별되지 않는다
        try:
            os.symlink(real, self.desk_lnk)
        except (OSError, NotImplementedError):
            self.skipTest("파일 심볼릭 링크를 만들 권한이 없다")
        self.assertEqual(self.install()[0], 0)
        self.assertTrue(self.desk_lnk.is_symlink())
        self.assertEqual(real.read_bytes(), fake_lnk(self.exe))
        self.assertEqual([x["kind"] for x in self.sc_record()["files"]], ["programs"])
        self.assertNotIn(str(self.desk_lnk), [c[0] for c in self.shell.created])

    def test_our_own_stale_shortcut_is_recreated_but_an_edited_one_is_not(self):
        self.assertEqual(self.install()[0], 0)
        new_exe = self.root / "venv2" / "Scripts" / sc.WINDOW_EXE          # uv 환경이 옮겨졌다
        new_exe.parent.mkdir(parents=True)
        new_exe.write_bytes(b"MZ")
        self.exe = new_exe
        edited = fake_lnk(self.root / "user-edited.exe")
        self.prog_lnk.write_bytes(edited)                                  # 사용자가 대상을 바꾼 것
        self.shell.created.clear()
        rc, out = self.install()
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.desk_lnk.read_bytes(), fake_lnk(new_exe))        # 건드리지 않은 우리 것: 다시 만든다
        self.assertEqual(self.prog_lnk.read_bytes(), edited)                   # 사용자가 바꾼 것: 그대로
        rec = {x["kind"]: x for x in self.sc_record()["files"]}
        self.assertEqual(rec["desktop"]["target"], str(new_exe))
        self.assertNotIn("programs", rec)

    def test_locations_that_cannot_be_read_skip_only_the_shortcuts(self):
        self.shell.fail_folders = "PowerShell 종료 코드 1"
        rc, out = self.install()
        self.assertEqual(rc, 0, out)
        self.assertEqual(len(self.names()), 257)
        self.assertIn("확인하지 못해 만들지 않습니다", out)
        self.assertEqual(self.shell.created, [])

    def test_a_failed_creation_reports_and_keeps_the_links(self):
        self.shell.fail_create = "PowerShell 종료 코드 1"
        rc, out = self.install()
        self.assertEqual(rc, 1, out)
        self.assertEqual(len(self.names()), 257)
        self.assertIn("바로가기를 만들다 멈췄습니다", out)
        self.assertFalse(self.desk_lnk.exists())
        self.assertNotIn("shortcuts", self.marker())                         # 만들어지지 않은 것은 기록에 남지 않는다
        self.shell.fail_create = None                                        # 다시 실행하면 이어서 만든다
        rc, out = self.install()
        self.assertEqual(rc, 0, out)
        self.assertTrue(self.desk_lnk.is_file())

    def test_a_failed_verification_read_keeps_the_new_files_in_the_record(self):
        self.shell.fail_read = "PowerShell 종료 코드 1"            # 만든 뒤 대상을 읽는 확인만 실패한다(계획 때는 읽을 파일이 없다)
        rc, out = self.install()
        self.assertEqual(rc, 1, out)
        self.assertTrue(self.desk_lnk.is_file() and self.prog_lnk.is_file())
        self.assertEqual(sorted(x["kind"] for x in self.sc_record()["files"]), ["desktop", "programs"])
        self.shell.fail_read = None
        self.assertEqual(self.uninstall()[0], 0)                 # 기록이 있어 지울 수 있다
        self.assertFalse(self.desk_lnk.exists() or self.prog_lnk.exists())

    def test_ctrl_c_during_creation_keeps_what_was_made_in_the_record(self):
        self.shell.interrupt_after = 1
        rc, out = self.install()
        self.assertEqual(rc, 130, out)
        self.assertEqual(len(self.names()), 257)
        made = [p for p in (self.desk_lnk, self.prog_lnk) if p.exists()]
        self.assertEqual(len(made), 1)
        self.assertIn(str(made[0]), [x["path"] for x in self.sc_record()["files"]])        # 만든 것은 기록돼 있어 지울 수 있다
        self.shell.interrupt_after = None
        rc, out = self.uninstall()
        self.assertEqual(rc, 0, out)
        self.assertFalse(made[0].exists())

    def test_missing_icon_source_means_no_shortcuts(self):
        (self.res / "dashboard" / sc.ICO_NAME).unlink()
        rc, out = self.install()
        self.assertEqual(rc, 0, out)
        self.assertIn("아이콘", out)
        self.assertEqual(self.shell.created, [])

    def test_icon_copy_never_writes_through_a_file_symlink(self):
        self.user.mkdir()
        real = self.root / "someone-elses.ico"
        real.write_bytes(b"theirs")
        try:
            os.symlink(real, self.ico)
        except (OSError, NotImplementedError):
            self.skipTest("파일 심볼릭 링크를 만들 권한이 없다")
        rc, out = self.install()
        self.assertEqual(rc, 1, out)
        self.assertEqual(real.read_bytes(), b"theirs")                 # 링크 대상 파일을 덮어쓰지 않는다
        self.assertTrue(self.ico.is_symlink())
        self.assertEqual(self.shell.created, [])
        self.assertEqual(len(self.names()), 257)                       # 연결은 끝나 있다

    def test_icon_copy_never_replaces_a_folder_and_updates_a_stale_copy(self):
        self.user.mkdir()
        self.ico.write_bytes(b"old icon")
        self.assertEqual(self.install()[0], 0)
        self.assertEqual(self.ico.read_bytes(), ICO_BYTES)                           # 이전 사본은 새 것으로 바꾼다
        self.ico.unlink()
        self.ico.mkdir()
        self.shell.created.clear()
        for p in (self.desk_lnk, self.prog_lnk):
            p.unlink()
        rc, out = self.install()
        self.assertEqual(rc, 1, out)
        self.assertTrue(self.ico.is_dir())
        self.assertEqual(self.shell.created, [])

    def test_existing_marker_without_shortcuts_is_read_and_extended(self):
        self.assertEqual(self.install("--no-shortcuts")[0], 0)
        m = self.marker()
        self.assertNotIn("shortcuts", m)
        self.assertEqual(self.install()[0], 0)
        self.assertEqual(len(self.sc_record()["files"]), 2)

    def test_a_later_install_without_the_exe_keeps_the_earlier_record(self):
        self.assertEqual(self.install()[0], 0)
        rec = self.sc_record()
        self.exe_present = False
        self.assertEqual(self.install()[0], 0)
        self.assertEqual(self.sc_record(), rec)
        self.assertEqual(self.install("--no-shortcuts")[0], 0)
        self.assertEqual(self.sc_record(), rec)


class HelpTest(unittest.TestCase):
    def test_options_and_help_say_what_they_do(self):
        p = cli.build_parser()
        self.assertTrue(p.parse_args(["install", "--no-shortcuts"]).no_shortcuts)
        self.assertFalse(p.parse_args(["install"]).no_shortcuts)
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            p.parse_args(["uninstall", "--no-shortcuts"])                  # 제거에는 없는 옵션
        helps = {}
        for name in ("install", "uninstall"):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf), self.assertRaises(SystemExit):
                p.parse_args([name, "--help"])
            helps[name] = buf.getvalue()
        self.assertIn("--no-shortcuts", helps["install"])
        self.assertIn("바로가기", helps["install"])
        self.assertIn("waskw.exe", helps["install"])
        self.assertIn("바로가기", helps["uninstall"])


class MarkerShortcutTest(unittest.TestCase):
    def test_roundtrip_old_files_and_validation(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("WASK_TEST_TMP") or None) as d:
            p = Path(d) / al.MARKER_FILE
            rec = {"icon": "i", "files": [{"kind": "desktop", "path": "p", "folder": "f", "target": "t"}]}
            al.save_marker(p, Path(d) / "Interface" / "AddOns", {"WowAsk": "a"}, "prod", "9", rec)
            self.assertEqual(al.marker_shortcuts(al.load_marker(p)), rec)
            al.save_marker(p, Path(d) / "Interface" / "AddOns", {}, "prod", "9", rec)          # 연결이 없어도 바로가기가 있으면 기록을 둔다
            self.assertTrue(p.is_file())
            self.assertEqual(al.load_marker(p)["links"], [])
            al.save_marker(p, Path(d) / "Interface" / "AddOns", {}, "prod", "9", None)         # 둘 다 없으면 지운다
            self.assertFalse(p.exists())
            old = {"schema": 1, "tool": "wask", "version": "0", "variant": "prod", "addons": "x", "links": [{"name": "WowAsk", "target": "t"}]}
            p.write_text(json.dumps(old), encoding="utf-8")                                    # 바로가기 항목이 없는 이전 판
            self.assertIsNone(al.marker_shortcuts(al.load_marker(p)))
            for bad in ("x", [], {"icon": 1, "files": []}, {"icon": "i", "files": "x"}, {"icon": "i", "files": [{"kind": "desktop"}]},
                        {"icon": "i", "files": [{"kind": "desktop", "path": "", "folder": "f", "target": "t"}]}):
                p.write_text(json.dumps({**old, "shortcuts": bad}), encoding="utf-8")
                with self.assertRaises(al.LinkError, msg=repr(bad)):
                    al.load_marker(p)


class UninstallShortcutTest(SBase):
    def setUp(self):
        super().setUp()
        self.assertEqual(self.install()[0], 0)
        self.other = self.desktop / "other.lnk"
        self.other.write_bytes(fake_lnk(self.root / "x.exe"))

    def test_removes_the_recorded_shortcuts_and_the_icon_only(self):
        rc, out = self.uninstall()
        self.assertEqual(rc, 0, out)
        self.assertFalse(self.desk_lnk.exists() or self.prog_lnk.exists() or self.ico.exists())
        self.assertTrue(self.other.is_file())                                        # 다른 바로가기
        self.assertTrue(self.desktop.is_dir() and self.programs.is_dir())              # 폴더
        self.assertTrue(self.exe.is_file())
        self.assertFalse(al.marker_path(self.paths).exists())                          # 연결도 바로가기도 없으니 기록도 없다
        self.assertEqual(self.names(), [])
        self.assertIn("바로가기 2개", out)

    def test_the_question_names_the_shortcuts_and_can_be_declined(self):
        rc, out = self.run_cli("uninstall", stdin=["n"])
        self.assertEqual(rc, 1, out)
        self.assertIn("바로가기 2개", self.prompts[0])
        self.assertTrue(self.desk_lnk.is_file() and self.prog_lnk.is_file() and self.ico.is_file())
        self.assertEqual(len(self.names()), 257)

    def test_dry_run_and_a_running_game_remove_nothing(self):
        before = self.tree(self.desktop, self.programs, self.user, self.addons)
        rc, out = self.uninstall("--dry-run")
        self.assertEqual(rc, 0, out)
        self.assertIn("바로가기 2개 중 지움 2", out)
        self.assertEqual(self.tree(self.desktop, self.programs, self.user, self.addons), before)
        self.running = True
        rc, out = self.uninstall()
        self.assertEqual(rc, 2, out)
        self.assertEqual(self.tree(self.desktop, self.programs, self.user, self.addons), before)

    def test_a_shortcut_that_is_already_gone_is_dropped_from_the_record(self):
        self.desk_lnk.unlink()
        rc, out = self.uninstall()
        self.assertEqual(rc, 0, out)
        self.assertFalse(self.prog_lnk.exists() or self.ico.exists())

    def assert_untouched_and_recorded(self, path, content=None):
        rc, out = self.uninstall()
        self.assertEqual(rc, 0, out)
        self.assertTrue(os.path.lexists(path), path)
        if content is not None:
            self.assertEqual(Path(path).read_bytes(), content)
        self.assertIn(str(path), [x["path"] for x in self.sc_record()["files"]])        # 건드리지 않은 것은 기록에 남는다
        self.assertTrue(self.ico.is_file())                                              # 남은 바로가기가 쓰는 아이콘도 둔다
        self.assertEqual(self.names(), [])                                               # 연결은 지웠다
        return out

    def test_someone_elses_shortcut_with_the_same_name_is_not_removed(self):
        theirs = fake_lnk(self.root / "theirs.exe")
        self.desk_lnk.write_bytes(theirs)
        out = self.assert_untouched_and_recorded(self.desk_lnk, theirs)
        self.assertFalse(self.prog_lnk.exists())                                        # 우리 것은 지웠다

    def test_a_plain_file_in_place_of_the_shortcut_is_not_removed(self):
        self.desk_lnk.write_bytes(b"my notes")
        self.assert_untouched_and_recorded(self.desk_lnk, b"my notes")

    def test_a_folder_in_place_of_the_shortcut_is_not_removed(self):
        self.desk_lnk.unlink()
        self.desk_lnk.mkdir()
        (self.desk_lnk / "keep.txt").write_text("x", encoding="utf-8")
        self.assert_untouched_and_recorded(self.desk_lnk)
        self.assertEqual((self.desk_lnk / "keep.txt").read_text(encoding="utf-8"), "x")

    def test_a_junction_in_place_of_the_shortcut_is_not_removed_and_not_followed(self):
        tgt = self.root / "real"
        tgt.mkdir()
        (tgt / "keep.txt").write_text("x", encoding="utf-8")
        self.desk_lnk.unlink()
        al.make_link(self.desk_lnk, tgt)
        self.assert_untouched_and_recorded(self.desk_lnk)
        self.assertEqual((tgt / "keep.txt").read_text(encoding="utf-8"), "x")

    def test_a_file_symlink_in_place_of_the_shortcut_is_not_removed(self):
        real = self.root / "someone-elses.lnk"
        real.write_bytes(fake_lnk(self.exe))
        self.desk_lnk.unlink()
        try:
            os.symlink(real, self.desk_lnk)
        except (OSError, NotImplementedError):
            self.skipTest("파일 심볼릭 링크를 만들 권한이 없다")
        self.assert_untouched_and_recorded(self.desk_lnk)
        self.assertEqual(real.read_bytes(), fake_lnk(self.exe))

    def test_a_shortcut_that_is_not_in_the_record_is_never_removed(self):
        self.assertEqual(self.uninstall()[0], 0)                                         # 이제 기록이 없다
        mine = fake_lnk(self.exe)
        self.desk_lnk.write_bytes(mine)                                                  # 같은 이름·같은 대상이어도 기록에 없다
        rc, out = self.uninstall()
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.desk_lnk.read_bytes(), mine)
        self.assertIn("기록이 없습니다", out)

    def test_the_marker_without_shortcuts_removes_no_shortcut(self):
        m = al.load_marker(al.marker_path(self.paths))
        al.save_marker(al.marker_path(self.paths), Path(m["addons"]), al.marker_links(m), "prod", "9", None)     # 바로가기 항목을 뺀 기록
        self.assertEqual(self.uninstall()[0], 0)
        self.assertTrue(self.desk_lnk.is_file() and self.prog_lnk.is_file() and self.ico.is_file())

    def tamper(self, fn):
        p = al.marker_path(self.paths)
        m = json.loads(p.read_text(encoding="utf-8"))
        fn(m["shortcuts"])
        p.write_text(json.dumps(m), encoding="utf-8")

    def test_a_recorded_path_outside_the_recorded_folder_is_not_removed(self):
        victim = self.root / "docs" / sc.LNK_NAME
        victim.parent.mkdir()
        victim.write_bytes(fake_lnk(self.exe))
        self.tamper(lambda s: s["files"][0].update(path=str(victim)))
        rc, out = self.uninstall()
        self.assertEqual(rc, 0, out)
        self.assertEqual(victim.read_bytes(), fake_lnk(self.exe))
        self.assertIn("기록한 바탕화면·시작 메뉴 폴더 안이 아니라", out)

    def test_names_that_are_not_ours_are_not_removed(self):
        for name in ("와스크.lnk.txt", "와스크 .lnk", "와스크２.lnk", "와스크．lnk", "와스크.LNK", "wask.lnk", "Startup.lnk"):
            with self.subTest(name=name):
                self.setUp()
                victim = self.desktop / name
                victim.write_bytes(fake_lnk(self.exe))                                   # 대상이 맞아도 이름이 우리 것이 아니다
                self.tamper(lambda s: s["files"][0].update(path=str(victim), folder=str(self.desktop)))
                rc, out = self.uninstall()
                self.assertEqual(rc, 0, out)
                self.assertEqual(victim.read_bytes(), fake_lnk(self.exe))
                self.assertTrue(self.desktop.is_dir())

    def test_a_recorded_path_that_is_a_folder_itself_is_not_removed(self):
        for name in ("..", "."):
            with self.subTest(name=name):
                self.setUp()
                self.tamper(lambda s: s["files"][0].update(path=str(self.desktop / name), folder=str(self.desktop)))
                rc, out = self.uninstall()
                self.assertEqual(rc, 0, out)
                self.assertTrue(self.desktop.is_dir() and self.other.is_file())

    def test_an_unknown_kind_is_not_removed(self):
        self.tamper(lambda s: s["files"][0].update(kind="startup"))
        victim = Path(self.sc_record()["files"][0]["path"])
        rc, out = self.uninstall()
        self.assertEqual(rc, 0, out)
        self.assertTrue(victim.is_file())

    def test_a_tampered_icon_path_is_not_removed(self):
        other = self.root / "precious.ico"
        other.write_bytes(b"precious")
        self.tamper(lambda s: s.update(icon=str(other)))
        rc, out = self.uninstall()
        self.assertEqual(rc, 0, out)
        self.assertEqual(other.read_bytes(), b"precious")
        self.assertTrue(self.ico.is_file())                                              # 우리 사본은 기록에 없으니 그대로
        self.assertFalse(self.desk_lnk.exists())

    def test_an_icon_place_that_became_a_folder_or_junction_is_not_removed(self):
        self.ico.unlink()
        self.ico.mkdir()
        (self.ico / "keep.txt").write_text("x", encoding="utf-8")
        rc, out = self.uninstall()
        self.assertEqual(rc, 0, out)
        self.assertEqual((self.ico / "keep.txt").read_text(encoding="utf-8"), "x")
        shutil.rmtree(self.ico)
        tgt = self.root / "real"
        tgt.mkdir()
        (tgt / "keep.txt").write_text("x", encoding="utf-8")
        al.make_link(self.ico, tgt)
        self.assertEqual(sc.plan_icon({"icon": str(self.ico), "files": []}, self.paths)[0], "skip")
        self.assertEqual((tgt / "keep.txt").read_text(encoding="utf-8"), "x")

    def test_when_the_targets_cannot_be_read_nothing_is_removed(self):
        self.shell.fail_read = "PowerShell 종료 코드 1"
        rc, out = self.uninstall()
        self.assertEqual(rc, 0, out)
        self.assertTrue(self.desk_lnk.is_file() and self.prog_lnk.is_file() and self.ico.is_file())
        self.assertEqual(len(self.sc_record()["files"]), 2)
        self.assertIn("확인하지 못해 건드리지 않습니다", out)
        self.assertEqual(self.names(), [])                                               # 연결은 지웠다

    def test_a_shortcut_to_a_moved_target_is_removed_by_its_recorded_target(self):
        # 기록한 대상과 지금 대상이 같으면, `waskw.exe` 가 지워졌거나 옮겨졌어도 지운다
        self.exe.unlink()
        rc, out = self.uninstall()
        self.assertEqual(rc, 0, out)
        self.assertFalse(self.desk_lnk.exists() or self.prog_lnk.exists())


class UninstallWithoutAddonsFolderTest(SBase):
    """게임을 지우거나 옮겨 AddOns 폴더가 없어도 바로가기와 아이콘은 지운다(연결은 지울 것이 없다)."""

    def setUp(self):
        super().setUp()
        self.assertEqual(self.install()[0], 0)

    def remove_game(self):
        for p in list(self.addons.iterdir()):
            al.remove_link(p)
        shutil.rmtree(self.game)

    def test_shortcuts_and_icon_are_removed_and_the_link_record_is_kept(self):
        self.remove_game()
        rc, out = self.run_cli("uninstall", "--yes")
        self.assertEqual(rc, 0, out)
        self.assertFalse(self.desk_lnk.exists() or self.prog_lnk.exists() or self.ico.exists())
        self.assertIn("AddOns 폴더가 없어 연결 257개는 지울 것이 없습니다", out)
        m = self.marker()
        self.assertEqual((len(m["links"]), al.marker_shortcuts(m)), (257, None))           # 연결 기록은 그대로(게임 폴더를 옮겼을 수 있다)
        rc, out = self.run_cli("uninstall", "--yes")                                        # 바로가기가 없으면 기존대로 멈춘다
        self.assertEqual(rc, 2, out)

    def test_an_explicit_missing_game_root_still_stops_before_anything(self):
        self.remove_game()
        rc, out = self.run_cli("uninstall", "--yes", "--game-root", str(self.root / "typo"))
        self.assertEqual(rc, 2, out)
        self.assertTrue(self.desk_lnk.is_file() and self.prog_lnk.is_file() and self.ico.is_file())
        self.assertEqual(len(self.marker()["links"]), 257)

    def test_without_recorded_shortcuts_it_stops_as_before(self):
        self.assertEqual(self.uninstall()[0], 0)
        self.assertEqual(self.install("--no-shortcuts")[0], 0)
        self.remove_game()
        rc, out = self.run_cli("uninstall", "--yes")
        self.assertEqual(rc, 2, out)
        self.assertIn("AddOns 폴더가 없습니다", out)

    def test_dry_run_and_a_running_game_remove_nothing(self):
        self.remove_game()
        rc, out = self.run_cli("uninstall", "--dry-run")
        self.assertEqual(rc, 0, out)
        self.assertTrue(self.desk_lnk.is_file() and self.ico.is_file())
        self.running = True
        rc, out = self.run_cli("uninstall", "--yes")
        self.assertEqual(rc, 2, out)
        self.assertTrue(self.desk_lnk.is_file() and self.prog_lnk.is_file())


class UninstallFailureTest(SBase):
    def setUp(self):
        super().setUp()
        self.assertEqual(self.install()[0], 0)

    def block_removal(self):
        """바탕화면 바로가기를 지우지 못하게 하고 푸는 함수를 돌려준다. Windows 는 파일의 읽기 전용 속성이 막고,
        POSIX 는 파일 속성으로는 막히지 않아 담은 폴더의 쓰기 권한을 뺀다."""
        import stat
        if os.name == "nt":
            target, blocked, normal = self.desk_lnk, stat.S_IREAD, stat.S_IWRITE | stat.S_IREAD
        else:
            if os.geteuid() == 0:
                self.skipTest("root 는 폴더 쓰기 권한과 상관없이 지운다")
            target, blocked, normal = self.desktop, stat.S_IRUSR | stat.S_IXUSR, stat.S_IRWXU
        os.chmod(target, blocked)
        unblock = lambda: target.exists() and os.chmod(target, normal)       # noqa: E731
        self.addCleanup(unblock)
        return unblock

    def test_a_shortcut_that_cannot_be_removed_does_not_stop_the_others(self):
        unblock = self.block_removal()
        rc, out = self.uninstall()
        self.assertEqual(rc, 1, out)
        self.assertTrue(self.desk_lnk.is_file())                                         # 막은 속성·권한은 풀지 않는다
        self.assertFalse(self.prog_lnk.exists())                                         # 나머지는 계속 지웠다
        self.assertTrue(self.ico.is_file())                                              # 남은 바로가기가 쓰는 아이콘은 둔다
        self.assertEqual([x["kind"] for x in self.sc_record()["files"]], ["desktop"])    # 지우지 못한 것만 기록에 남는다
        self.assertIn("기록에 남긴 것 1개: 지우지 못한 것 1개, 건드리지 않은 것 0개", out)
        self.assertEqual(self.names(), [])
        unblock()                                                                        # 사용자가 속성·권한을 풀면 다시 실행해 끝낼 수 있다
        rc, out = self.uninstall()
        self.assertEqual(rc, 0, out)
        self.assertFalse(self.desk_lnk.exists() or self.ico.exists())
        self.assertFalse(al.marker_path(self.paths).exists())


class PowerShellInvocationTest(unittest.TestCase):
    @unittest.skipIf(os.name == "nt", "Windows 가 아닌 OS 의 거절")
    def test_off_windows_it_refuses_before_running_anything(self):
        with self.assertRaises(sc.ShortcutError):
            REAL_PS("folders", run=lambda *a, **k: self.fail("Windows 가 아닌데 PowerShell 을 실행하려 했습니다"))

    @unittest.skipUnless(os.name == "nt", "PowerShell 명령 줄은 Windows 에서만 만든다")
    def test_the_command_line_is_minimal_and_has_no_bypass_options(self):
        seen = {}

        def fake_run(argv, **kw):
            seen["argv"], seen["kw"] = argv, kw
            return mock.Mock(returncode=0, stdout=b"=" + base64.b64encode("가".encode()) + bytes([10]), stderr=b"")
        self.assertEqual(REAL_PS("folders", {"X": "1"}, run=fake_run), ["가"])
        argv = seen["argv"]
        self.assertTrue(argv[0].lower().endswith("powershell.exe") and os.path.isabs(argv[0]))      # PATH 에서 찾지 않는다
        for opt in ("-NoProfile", "-NonInteractive", "-NoLogo"):
            self.assertIn(opt, argv)
        self.assertEqual(argv[-2], "-Command")
        self.assertEqual(argv[-1], sc._SCRIPT)
        self.assertEqual(len(argv), 6)
        low = " ".join(argv).lower()
        self.assertNotIn("executionpolicy", low)
        self.assertNotIn("encodedcommand", low)
        kw = seen["kw"]
        self.assertEqual(kw["env"]["WASK_PS_MODE"], "folders")
        self.assertEqual(kw["env"]["X"], "1")
        self.assertEqual(kw["stdin"], subprocess.DEVNULL)
        self.assertTrue(kw["creationflags"] & 0x08000000)                                          # 콘솔 창이 깜박이지 않는다
        self.assertEqual(kw["timeout"], sc.PS_TIMEOUT)


@unittest.skipUnless(os.name == "nt", "Windows PowerShell 이 없는 Windows 의 경우(macOS 바로가기는 PowerShell 을 쓰지 않는다)")
class PowerShellMissingTest(SBase):
    def setUp(self):
        super().setUp()
        self.ps_guard.stop()                       # 진짜 `_ps` 의 첫 단계(PowerShell 찾기)까지 간다. 아무것도 실행하지 못하고 끝난다
        self.addCleanup(self.ps_guard.start)

    def test_without_system_root_the_shortcut_step_is_skipped_with_a_sentence(self):
        env = {k: v for k, v in os.environ.items() if k.lower() not in ("systemroot", "windir")}
        with mock.patch.dict(os.environ, env, clear=True):
            with self.assertRaises(sc.ShortcutError):
                sc.powershell_exe()
            # 진짜 위치 조회를 쓰므로(PowerShell 이 없어 실패해야 한다) 만들기는 절대 일어나지 못하게 막는다: 회귀해도 이 PC 의 실제 바탕화면에 쓰지 않는다
            with mock.patch.object(sc, "known_folders", REAL["known_folders"]),                     mock.patch.object(sc, "create_lnks", side_effect=AssertionError("PowerShell 이 없는데 바로가기를 만들려 했습니다")):
                rc, out = self.install()
        self.assertEqual(rc, 0, out)
        self.assertIn("Windows PowerShell 을 찾지 못했습니다", out)
        self.assertIn("만들지 않습니다", out)
        self.assertEqual(len(self.names()), 257)
        self.assertEqual(self.shell.created, [])


class DoctorShortcutTest(SBase):
    def doctor(self):
        from types import SimpleNamespace
        a = SimpleNamespace(resource_dir=str(self.res), data_dir=str(self.user), variant="prod", game_root=str(self.game), port=1, json=True)
        return {c["name"]: c for c in cli.doctor_checks(a)}

    def test_states(self):
        self.install("--no-shortcuts")
        c = self.doctor()["바로가기"]
        self.assertEqual((c["state"], c["detail"]), ("ok", "만들지 않았습니다"))
        self.install()
        c = self.doctor()["바로가기"]
        self.assertEqual(c["state"], "ok", c)
        self.assertIn("2개", c["detail"])
        self.desk_lnk.unlink()
        c = self.doctor()["바로가기"]
        self.assertEqual(c["state"], "warn")
        self.assertIn("바로가기 파일이 없음 1개", c["detail"])
        self.assertIn("wask install", c["fix"])
        self.install()
        self.exe.unlink()
        self.assertIn("대상 시작 파일이 없음", self.doctor()["바로가기"]["detail"])
        self.exe.write_bytes(b"MZ")
        self.ico.unlink()
        self.assertIn("아이콘이 없음", self.doctor()["바로가기"]["detail"])

    def test_read_only_and_no_child_process(self):
        self.install()
        before = self.tree(self.desktop, self.programs, self.user, self.addons)
        with mock.patch.object(sc, "_ps", side_effect=AssertionError("doctor 는 PowerShell 을 부르지 않는다")), \
                mock.patch.object(sc, "read_targets", side_effect=AssertionError("doctor 는 대상을 읽지 않는다")):
            self.doctor()
        self.assertEqual(self.tree(self.desktop, self.programs, self.user, self.addons), before)

    def test_not_reported_for_the_dev_variant(self):
        from types import SimpleNamespace
        a = SimpleNamespace(resource_dir=str(self.res), data_dir=str(self.user), variant="dev", game_root=str(self.game), port=1, json=True)
        self.assertNotIn("바로가기", {c["name"]: c for c in cli.doctor_checks(a)})


class ServiceBoundaryTest(unittest.TestCase):
    def test_the_service_never_imports_the_shortcut_module(self):
        """서비스 실행 경로(`wask.service`, `wask.cli` 를 가져오기만 한 상태)는 `wask.shortcuts` 와 `subprocess` 를 가져오지 않는다."""
        code = ("import sys; sys.path.insert(0, %r); import wask.cli, wask.service; "
                "print('wask.shortcuts' in sys.modules, 'wask.addon_link' in sys.modules)") % str(HERE)
        r = subprocess.run([sys.executable, "-X", "utf8", "-c", code], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.split(), ["False", "False"])

    def test_powershell_is_called_in_one_place(self):
        src = (HERE / "wask" / "shortcuts.py").read_text(encoding="utf-8")
        self.assertEqual(src.count("subprocess.run"), 1)
        self.assertNotIn("ExecutionPolicy", src.replace("실행 정책", ""))
        self.assertNotIn("EncodedCommand", src)
        self.assertNotIn("os.system", src)


@unittest.skipUnless(os.name == "nt", "Windows 전용")
class RealPowerShellTest(SBase):
    """실제 PowerShell `WScript.Shell` 로 임시 폴더에 `.lnk` 를 만들고 읽고 지운다(바탕화면·시작 메뉴 위치는 시험이 준 임시 폴더다)."""
    fake_ps = False

    def setUp(self):
        super().setUp()
        self.ps_guard.stop()                                                          # 이 클래스만 진짜 PowerShell 을 쓴다(위치와 시작 파일은 여전히 주입한다)
        self.addCleanup(self.ps_guard.start)                                          # addCleanup 의 짝(stop)이 이중으로 불려도 되도록 다시 시작해 둔다

    def props(self, path):
        """진짜 COM 으로 바로가기의 속성을 읽는다(값은 UTF-8 의 base64 로 받는다)."""
        import base64
        script = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:P);"
                  "foreach($k in 'TargetPath','WorkingDirectory','IconLocation','Description'){"
                  "[Console]::Out.WriteLine($k+'='+[Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes([string]$s.$k)))}")
        r = subprocess.run([sc.powershell_exe(), "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True,
                           env={**os.environ, "P": str(path)})
        self.assertEqual(r.returncode, 0, r.stderr)
        out = dict(l.split("=", 1) for l in r.stdout.decode("ascii", "replace").splitlines() if "=" in l)
        return {k[0]: base64.b64decode(v).decode("utf-8") for k, v in out.items()}

    def test_known_folders_are_real_existing_folders(self):
        f = REAL["known_folders"]()                                                    # 읽기만 한다
        self.assertEqual(set(f), {"desktop", "programs"})
        for p in f.values():
            self.assertTrue(p.is_absolute() and p.is_dir())

    def test_create_read_and_unicode_paths(self):
        p = self.desktop / sc.LNK_NAME
        sc.create_lnks([p], self.exe, self.user, self.root / "icon.ico")
        self.assertEqual(p.read_bytes()[:4], b"L\x00\x00\x00")                          # .lnk 머리
        self.assertTrue(sc.same_path(sc.read_targets([p])[0], self.exe))
        props = self.props(p)
        self.assertEqual(props["W"], str(self.user))
        self.assertTrue(props["I"].lower().endswith("icon.ico,0"), props)
        self.assertEqual(sc.read_targets([self.root / "none.lnk", self.exe]), [None, None])         # 없는 파일, 바로가기가 아닌 파일
        (self.root / "t.txt").write_text("x", encoding="utf-8")
        self.assertEqual(sc.read_targets([self.root / "t.txt"]), [None])

    def test_install_and_uninstall_end_to_end(self):
        self.assertEqual(self.install()[0], 0)
        for p in (self.desk_lnk, self.prog_lnk):
            self.assertEqual(p.read_bytes()[:4], b"L\x00\x00\x00")
            self.assertTrue(sc.same_path(sc.read_targets([p])[0], self.exe))
            props = self.props(p)
            self.assertTrue(sc.same_path(props["W"], self.user), props)
            self.assertTrue(props["I"].lower().startswith(str(self.ico).lower()), props)
            self.assertEqual(props["D"], sc.DESCRIPTION)
            self.assertTrue(sc.same_path(props["T"], self.exe), props)
        self.assertEqual(self.ico.read_bytes(), ICO_BYTES)
        rc, out = self.install()                                                      # 다시 실행해도 같다(대상을 실제로 읽어 같음으로 본다)
        self.assertEqual(rc, 0, out)
        self.assertNotIn("새로 만듦", out)
        other = self.desktop / "other.lnk"
        other.write_bytes(b"x")
        self.assertEqual(self.uninstall()[0], 0)
        self.assertFalse(self.desk_lnk.exists() or self.prog_lnk.exists() or self.ico.exists())
        self.assertTrue(other.is_file())

    def test_a_real_file_symlink_is_not_read_through(self):
        """진짜 COM 은 심볼릭 링크를 따라가 대상을 읽는다. 연결은 읽기 전에 거른다(그래서 우리 것과 같은 대상으로 읽혀도 같음으로 보지 않는다)."""
        real = self.root / "elsewhere.lnk"
        sc.create_lnks([real], self.exe, self.user, self.root / "x.ico")
        try:
            os.symlink(real, self.desk_lnk)
        except (OSError, NotImplementedError):
            self.skipTest("파일 심볼릭 링크를 만들 권한이 없다")
        self.assertTrue(sc.same_path(sc.read_targets([self.desk_lnk])[0], self.exe))          # 읽기만으로는 우리 것처럼 보인다
        before = real.read_bytes()
        self.assertEqual(self.install()[0], 0)
        self.assertTrue(self.desk_lnk.is_symlink())
        self.assertEqual(real.read_bytes(), before)
        self.assertEqual([x["kind"] for x in self.sc_record()["files"]], ["programs"])
        self.assertEqual(self.uninstall()[0], 0)
        self.assertTrue(self.desk_lnk.is_symlink() and real.is_file())

    def test_a_real_file_symlink_in_place_of_our_shortcut_is_not_removed(self):
        self.assertEqual(self.install()[0], 0)
        keep = self.root / "copy.lnk"
        keep.write_bytes(self.desk_lnk.read_bytes())            # 같은 대상으로 읽히는 진짜 .lnk
        self.desk_lnk.unlink()
        try:
            os.symlink(keep, self.desk_lnk)
        except (OSError, NotImplementedError):
            self.skipTest("파일 심볼릭 링크를 만들 권한이 없다")
        self.assertEqual(self.uninstall()[0], 0)
        self.assertTrue(self.desk_lnk.is_symlink() and keep.is_file())
        self.assertFalse(self.prog_lnk.exists())                # 우리 것은 지웠다

    def test_a_real_foreign_shortcut_is_kept(self):
        foreign = self.root / "foreign.exe"
        foreign.write_bytes(b"MZ")
        sc.create_lnks([self.desk_lnk], foreign, self.root, self.root / "x.ico")
        before = self.desk_lnk.read_bytes()
        self.assertEqual(self.install()[0], 0)
        self.assertEqual(self.desk_lnk.read_bytes(), before)
        self.assertEqual(self.uninstall()[0], 0)
        self.assertEqual(self.desk_lnk.read_bytes(), before)
        self.assertFalse(self.prog_lnk.exists())


class LauncherTest(unittest.TestCase):
    """바로가기 모양은 OS 로 한 번 고른다: macOS 는 바탕화면 `와스크.command` 하나, 그 밖은 Windows `.lnk`(Windows 도 아니면 PowerShell 단계가 거절한다)."""
    WIN, MAC, OTHER = host_for("win32"), host_for("darwin"), host_for("linux")

    def test_one_choice_per_host(self):
        self.assertIs(sc.launcher(self.WIN), sc.LNK)
        self.assertIs(sc.launcher(self.OTHER), sc.LNK)
        mac = sc.launcher(self.MAC)
        self.assertIsInstance(mac, sc.CommandLauncher)
        self.assertEqual((mac.file_name, mac.exe_name, mac.kinds), ("와스크.command", "waskw", ("desktop",)))
        self.assertEqual((sc.LNK.file_name, sc.LNK.exe_name, sc.LNK.kinds), ("와스크.lnk", "waskw.exe", ("desktop", "programs")))
        with mock.patch.object(sc, "_ps", side_effect=sc.ShortcutError("바로가기는 Windows 에서만 만듭니다")):
            with self.assertRaises(sc.ShortcutError):
                sc.folders(self.OTHER)

    def test_the_window_exe_name_follows_the_host(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("WASK_TEST_TMP") or None) as d:
            d = Path(d)
            (d / "waskw").write_bytes(b"#!")
            self.assertEqual(sc.window_exe(d / "python", host=self.MAC), d / "waskw")
            self.assertIsNone(sc.window_exe(d / "python", host=self.WIN))
            (d / "waskw.exe").write_bytes(b"MZ")
            self.assertEqual(sc.window_exe(d / "python.exe", host=self.WIN), d / "waskw.exe")

    def test_the_mac_desktop_is_the_home_desktop_and_must_exist(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("WASK_TEST_TMP") or None) as d:
            home = Path(d).resolve()
            with mock.patch.object(Path, "home", return_value=home):
                with self.assertRaises(sc.ShortcutError) as cm:
                    sc.CommandLauncher().folders()
                self.assertIn("바탕화면 폴더를 찾지 못했습니다", str(cm.exception))
                (home / "Desktop").mkdir()
                self.assertEqual(sc.CommandLauncher().folders(), {"desktop": home / "Desktop"})
            self.assertEqual(sc.CommandLauncher(home).folders(), {"desktop": home})


class CommandFileTest(unittest.TestCase):
    """macOS `와스크.command` 의 내용: bash 가 창 시작 파일 하나를 `exec` 한다. 경로는 셸이 펼치지 않는다. 그 모양 그대로인 파일만 우리 것으로 읽는다."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="wask_cmd_", dir=os.environ.get("WASK_TEST_TMP") or None))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.cmd = self.root / sc.COMMAND_NAME

    def test_text_is_bash_exec_of_one_quoted_path(self):
        target = self.root / "a b" / "it's $(x) `y` 한글" / "waskw"
        text = sc.command_text(target)
        self.assertEqual(text, "#!/bin/bash\nexec '" + str(target).replace("'", "'\"'\"'") + "'\n")

    def test_written_file_round_trips_and_replaces_without_a_leftover(self):
        target = self.root / "bin" / "waskw"
        sc.write_command(self.cmd, target)
        self.assertEqual(self.cmd.read_bytes(), sc.command_text(target).encode("utf-8"))      # CRLF 없음
        self.assertEqual(sc.command_target(self.cmd), str(target))
        other = self.root / "다른 bin" / "waskw"
        sc.write_command(self.cmd, other)
        self.assertEqual(sc.command_target(self.cmd), str(other))
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), [sc.COMMAND_NAME])

    @unittest.skipIf(os.name == "nt", "실행 권한 비트는 POSIX 에만 있다")
    def test_written_file_is_executable(self):
        sc.write_command(self.cmd, self.root / "waskw")
        self.assertEqual(self.cmd.stat().st_mode & 0o777, 0o755)

    def test_anything_but_our_exact_shape_is_not_ours(self):
        t = str(self.root / "waskw")
        ours = sc.command_text(t)
        cases = {
            "없음": None,
            "다른 머리": ours.replace("#!/bin/bash", "#!/bin/sh"),
            "줄 더함": ours + "rm -rf ~\n",
            "앞에 줄": "#!/bin/bash\necho hi\nexec " + t + "\n",
            "인자 둘": ours[:-1] + " --x\n",
            "두 칸 띄움": ours.replace("exec ", "exec  "),
            "큰따옴표": '#!/bin/bash\nexec "' + t + '"\n',
            "닫히지 않은 따옴표": "#!/bin/bash\nexec 'abc\n",
            "끝 줄바꿈 없음": ours[:-1],
            "CRLF": ours.replace("\n", "\r\n"),
            "빈 파일": "",
        }
        for name, text in cases.items():
            with self.subTest(name):
                if self.cmd.exists():
                    self.cmd.unlink()
                if text is not None:
                    self.cmd.write_bytes(text.encode("utf-8"))
                self.assertIsNone(sc.command_target(self.cmd))
        self.cmd.write_bytes(b"#!/bin/bash\nexec '\xff'\n")                                   # UTF-8 이 아니다
        self.assertIsNone(sc.command_target(self.cmd))
        self.cmd.write_bytes(ours.encode("utf-8") + b"#" * sc.COMMAND_MAX_BYTES)               # 너무 크다
        self.assertIsNone(sc.command_target(self.cmd))
        self.cmd.unlink()
        self.cmd.mkdir()                                                                       # 폴더
        self.assertIsNone(sc.command_target(self.cmd))

    @unittest.skipIf(os.name == "nt" or not shutil.which("bash"), "bash 로 실제 실행은 POSIX 에서 본다")
    def test_bash_runs_the_target_and_expands_nothing_in_the_path(self):
        folder = self.root / "a b $(touch PWNED) `touch PWNED2` $HOME 'q'"
        folder.mkdir()
        target = folder / "waskw"
        target.write_text('#!/bin/sh\necho "ran $#" > "$WASK_OUT"\n', encoding="utf-8")
        os.chmod(target, 0o755)
        sc.write_command(self.cmd, target)
        out = self.root / "out.txt"
        r = subprocess.run(["bash", str(self.cmd)], cwd=self.root, env={**os.environ, "WASK_OUT": str(out)}, capture_output=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(out.read_text(encoding="utf-8"), "ran 0\n")
        self.assertFalse((self.root / "PWNED").exists() or (self.root / "PWNED2").exists())


class MacInstallTest(LinkBase):
    """macOS 모양 전체 흐름: 임시 바탕화면에 진짜 `와스크.command` 를 쓰고 읽고 지운다(PowerShell 막이는 그대로라 닿으면 실패한다).
    `install`·`uninstall` 의 바로가기 단계는 Windows·macOS 에서만 열리므로 그 밖의 OS 에서는 건너뛴다."""

    def setUp(self):
        if not host_for().gui_supported():
            self.skipTest("바로가기 단계는 Windows·macOS 에서만 열린다")
        super().setUp()
        (self.res / "dashboard").mkdir(parents=True, exist_ok=True)
        (self.res / "dashboard" / sc.ICO_NAME).write_bytes(ICO_BYTES)
        self.desktop = self.root / "Desktop"
        self.desktop.mkdir()
        self.exe = self.root / "tool venv" / "bin" / "waskw"
        self.exe.parent.mkdir(parents=True)
        self.exe.write_bytes(b"#!")
        for name, fn in (("launcher", lambda host=None: sc.CommandLauncher(self.desktop)),
                         ("window_exe", lambda executable=None, host=None: self.exe if self.exe.is_file() else None)):
            p = mock.patch.object(sc, name, fn)
            p.start()
            self.addCleanup(p.stop)
        self.cmd = self.desktop / sc.COMMAND_NAME
        self.ico = self.user / sc.ICO_NAME

    def sc_record(self):
        return al.marker_shortcuts(self.marker())

    def doctor(self):
        from types import SimpleNamespace
        a = SimpleNamespace(resource_dir=str(self.res), data_dir=str(self.user), variant="prod", game_root=str(self.game), port=1, json=True)
        return {c["name"]: c for c in cli.doctor_checks(a)}["바로가기"]

    def test_install_writes_only_the_desktop_command_and_records_it(self):
        rc, out = self.run_cli("install", "--game-root", str(self.game), stdin=["y", ""])
        self.assertEqual(rc, 0, out)
        self.assertIn("바탕화면에 바로가기 1개", self.prompts[1])
        self.assertNotIn("시작 메뉴", self.prompts[1])
        self.assertEqual([p.name for p in self.desktop.iterdir()], [sc.COMMAND_NAME])
        self.assertEqual(sc.command_target(self.cmd), str(self.exe))
        if os.name != "nt":
            self.assertTrue(os.access(self.cmd, os.X_OK))
        self.assertEqual(self.ico.read_bytes(), ICO_BYTES)
        self.assertEqual(self.sc_record(), {"icon": str(self.ico), "files": [
            {"kind": "desktop", "path": str(self.cmd), "folder": str(self.desktop), "target": str(self.exe)}]})
        self.assertEqual(len(self.names()), 257)

    def test_rerun_is_same_and_a_moved_exe_recreates_only_our_untouched_command(self):
        self.assertEqual(self.install()[0], 0)
        stamp = self.cmd.stat().st_mtime_ns
        rc, out = self.install()
        self.assertEqual(rc, 0, out)
        self.assertIn("이미 같은 대상", out)
        self.assertEqual(self.cmd.stat().st_mtime_ns, stamp)
        self.exe = self.root / "tool venv 2" / "bin" / "waskw"
        self.exe.parent.mkdir(parents=True)
        self.exe.write_bytes(b"#!")
        rc, out = self.install()
        self.assertEqual(rc, 0, out)
        self.assertIn("대상이 옮겨져 다시 만듦", out)
        self.assertEqual(sc.command_target(self.cmd), str(self.exe))
        self.assertEqual(self.sc_record()["files"][0]["target"], str(self.exe))

    def test_a_foreign_file_with_the_name_is_never_replaced(self):
        for text in (b"#!/bin/bash\nopen -a Safari\n", sc.command_text(self.root / "elsewhere" / "waskw").encode("utf-8")):
            with self.subTest(text=text[:30]):
                self.cmd.write_bytes(text)
                rc, out = self.install()
                self.assertEqual(rc, 0, out)
                self.assertEqual(self.cmd.read_bytes(), text)
                self.assertIn("건드리지 않음", out)
                self.assertNotIn("shortcuts", self.marker())
                self.assertFalse(self.ico.exists())

    def test_uninstall_removes_only_our_unchanged_command_and_the_icon(self):
        self.assertEqual(self.install()[0], 0)
        other = self.desktop / "other.command"
        other.write_bytes(sc.command_text(self.exe).encode("utf-8"))       # 같은 대상이라도 기록에 없는 이름은 남의 것
        rc, out = self.uninstall()
        self.assertEqual(rc, 0, out)
        self.assertFalse(self.cmd.exists() or self.ico.exists())
        self.assertTrue(other.is_file())
        self.assertFalse(al.marker_path(self.paths).exists())

    def test_an_edited_command_is_kept_and_stays_in_the_record(self):
        self.assertEqual(self.install()[0], 0)
        edited = b"#!/bin/bash\nexec /usr/bin/true\n"
        self.cmd.write_bytes(edited)
        rc, out = self.uninstall()
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.cmd.read_bytes(), edited)
        self.assertIn("기록한 대상과 달라", out)
        self.assertEqual([x["path"] for x in self.sc_record()["files"]], [str(self.cmd)])
        self.assertTrue(self.ico.is_file())                                 # 남은 바로가기가 있어 아이콘도 둔다

    def test_doctor_reports_the_command(self):
        self.assertEqual(self.install()[0], 0)
        c = self.doctor()
        self.assertEqual(c["state"], "ok", c)
        self.assertIn("바로가기 1개(바탕화면)", c["detail"])
        self.cmd.unlink()
        c = self.doctor()
        self.assertEqual(c["state"], "warn")
        self.assertIn("바로가기 파일이 없음 1개", c["detail"])


if __name__ == "__main__":
    unittest.main()
