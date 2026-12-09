"""시험 안전장치(testguard)의 시험. 이 파일은 이름 때문에 전체 실행에서 가장 먼저 불려 안전장치를 켠다.
안전장치가 꺼져 있어도 실제 CLI 가 실행되지 않게, 막는지 보는 시험은 존재하지 않는 절대 경로나 순수 판정 함수만 쓴다."""
import os as _os_agy
_os_agy.environ.setdefault("WASK_ENABLE_AGY", "1")   # agy 경로는 기본 꺼짐(routes.OPT_IN). 시험은 켠 상태에서 돈다
import subprocess
import sys
import unittest

import test_support_guard as testguard

testguard.install()

NOWHERE = "D:/nonexistent-guard-test-dir/{}.exe"


class PredicateTest(unittest.TestCase):
    def test_vendor_names_are_detected_in_every_form(self):
        for args in (["claude"], ["claude.exe", "-p"], ["C:\\Users\\x\\.local\\bin\\CLAUDE.EXE", "auth", "status"], ["codex.cmd", "login"],
                     ["agy"], ["/usr/bin/gemini"], "claude -p hi", '"C:\\Program Files\\x\\claude.exe" --version',
                     ["cmd.exe", "/d", "/k", "C:\\a b\\claude.exe", "auth", "login"],
                     'cmd.exe /d /c start "" cmd.exe /d /k ""C:\\a b\\claude.exe" auth login"', ["wt", "cmd.exe", "/k", "codex.exe"]):
            self.assertIsNotNone(testguard.is_vendor_cli(args), args)

    def test_launcher_interpreter_and_short_name_forms(self):
        for args in (["cmd.exe", "/c", "claude", "-p", "x"], ["wt", "claude"], ["powershell", "-c", "claude -p x"],
                     ["pwsh", "-Command", '& "C:\\a b\\claude.exe" auth status'], ["node", "C:\\n\\node_modules\\@anthropic-ai\\claude-code\\cli.js"],
                     ["npx", "claude-code"], ["claude~1.exe"], ["C:\\PROGRA~1\\CLAUDE~1.EXE", "-p"]):
            self.assertIsNotNone(testguard.is_vendor_cli(args), args)

    def test_fake_cli_and_ordinary_commands_pass(self):
        for args in ([sys.executable, "fake_cli.py", "--scenario", "logged_in"], [sys.executable, "-c", "print('claude')"],
                     ["cmd.exe", "/c", "dir"], ["powershell", "-c", "Get-Date"], ["node", "app.js"],
                     [sys.executable, "-m", "claude_runner"], ["git", "status"], ["python", "claude_runner.py"],
                     "python -c pass", [sys.executable, "testdata/fake_cli/fake_cli.py", "auth", "status"], [], ""):
            self.assertIsNone(testguard.is_vendor_cli(args), args)


class GuardTest(unittest.TestCase):
    def setUp(self):
        self.before = list(testguard.VIOLATIONS)

    def tearDown(self):
        testguard.VIOLATIONS[:] = self.before        # 이 시험이 일부러 낸 시도는 지운다

    def test_popen_of_a_vendor_cli_is_refused_before_the_os_is_reached(self):
        for name in ("claude", "codex", "agy"):
            with self.assertRaises(testguard.VendorCliBlocked):
                subprocess.Popen([NOWHERE.format(name), "--version"])
            with self.assertRaises(testguard.VendorCliBlocked):
                subprocess.run(NOWHERE.format(name) + " auth status")
        self.assertEqual(len(testguard.VIOLATIONS), len(self.before) + 6)

    def test_executable_keyword_is_checked(self):
        with self.assertRaises(testguard.VendorCliBlocked):
            subprocess.Popen(["harmless", "-p"], executable=NOWHERE.format("claude"))

    def test_subclass_of_popen_is_guarded_too(self):
        from wask.connect import jobobj
        with self.assertRaises(testguard.VendorCliBlocked):
            jobobj.JobPopen([NOWHERE.format("claude"), "-p", "x"])

    def test_refusal_is_not_swallowed_by_except_exception(self):
        try:
            try:
                subprocess.Popen([NOWHERE.format("claude")])
            except Exception:
                self.fail("except Exception 이 안전장치를 삼켰다")
        except testguard.VendorCliBlocked:
            pass

    def test_fake_cli_still_runs(self):
        out = subprocess.run([sys.executable, "-c", "print(1)"], capture_output=True, text=True)
        self.assertEqual(out.stdout.strip(), "1")

    def test_install_is_idempotent(self):
        before = subprocess.Popen.__init__
        testguard.install()
        self.assertIs(subprocess.Popen.__init__, before)


if __name__ == "__main__":
    unittest.main()
