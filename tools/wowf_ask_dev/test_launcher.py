"""개발 실행기(`python -X utf8 -m wask_dev serve`)와 개발 확장의 배선 시험 (게임·claude·네트워크 없음, 임시 폴더만 쓴다).

- 실행기는 개발 확장의 시작 훅을 넣고 `wask serve` 와 같은 진입을 같은 인자로 부른다.
- 이 실행기로 뜬 서비스만 두 수집기를 갖는다. 같은 인자의 `wask` 서비스(확장 없음)는 갖지 않는다.
- `wask` 는 `wask_dev` 를 읽지 않는다(별도 프로세스에서 모듈 목록으로 확인).

python -X utf8 -m unittest test_launcher      (tools/wowf_ask_dev 폴더에서)
"""
import contextlib
import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import wask_dev  # noqa: E402,F401  (개발 체크아웃의 tools/wowf_ask 를 모듈 경로에 둔다)
sys.path.insert(0, str(HERE.parent / "wowf_ask"))

import wask.cli as cli  # noqa: E402
import wask.service as service  # noqa: E402
import wask_dev.extension as ext_mod  # noqa: E402
import wask_dev.launcher as launcher  # noqa: E402

SERVE = ["--fake", "--no-wowdb", "--no-local", "--no-dashboard", "--no-prefetch", "--max-seconds", "0.3"]


def run_service(main, *extra, tmp: str):
    """임시 폴더(--repo)에서 가짜 runner 로 0.3초만 도는 서비스. (종료 코드, 표준 출력)"""
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        rc = main(["--repo", tmp, "--game-root", tmp, *SERVE, *extra])
    return rc, out.getvalue()


class LauncherArgvTest(unittest.TestCase):
    def test_serve_passes_the_arguments_through_unchanged(self):
        with mock.patch.object(service, "EXTENSIONS", []), mock.patch.object(cli, "cmd_serve", return_value=0) as serve:
            self.assertEqual(launcher.main(["serve", "--dashboard-port", "18001", "--variant", "dev", "--no-collect"]), 0)
            serve.assert_called_once_with(["--dashboard-port", "18001", "--variant", "dev", "--no-collect"], prog="wask_dev serve")
            self.assertEqual(service.EXTENSIONS, [ext_mod.start_hook])

    def test_exit_code_comes_from_the_service(self):
        with mock.patch.object(service, "EXTENSIONS", []), mock.patch.object(cli, "cmd_serve", return_value=3):
            self.assertEqual(launcher.main(["serve"]), 3)

    def test_registering_twice_adds_the_hook_once(self):
        with mock.patch.object(service, "EXTENSIONS", []):
            launcher.register()
            launcher.register()
            self.assertEqual(service.EXTENSIONS, [ext_mod.start_hook])

    def test_other_commands_print_usage_and_do_not_serve(self):
        for argv, rc in (([], 2), (["status"], 2), (["--help"], 0), (["-h"], 0)):
            with mock.patch.object(service, "EXTENSIONS", []), mock.patch.object(cli, "cmd_serve") as serve, \
                    contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(launcher.main(argv), rc, argv)
            serve.assert_not_called()
            self.assertIn("wask_dev serve", out.getvalue())

    def test_serve_help_names_the_dev_launcher(self):
        r = subprocess.run([sys.executable, "-B", "-X", "utf8", "-m", "wask_dev", "serve", "--help"], cwd=str(HERE),
                           capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr[-600:])
        self.assertIn("usage: wask_dev serve", r.stdout)
        self.assertIn("--dashboard-port", r.stdout)


class LauncherServiceTest(unittest.TestCase):
    """진짜 `_serve` 경로(임시 폴더, 가짜 runner): 시작 훅이 두 수집기를 붙이고, 실행 루프가 틱·종료를 부른다."""

    def collect_dir(self, tmp):
        return Path(tmp) / "data" / "ask" / "collect"

    def test_launcher_service_has_both_collectors(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(service, "EXTENSIONS", []):
            rc, out = run_service(lambda argv: launcher.main(["serve", *argv]), tmp=tmp)
            self.assertEqual(rc, 0, out[-800:])
            self.assertIn("[ask] 개발 모드: NPC 이름 수집", out)
            self.assertIn("[ask] 개발 모드: 한국어 이름 워머", out)
            self.assertIn("python -X utf8 -m wask_dev.warm_names --request", out)
            d = self.collect_dir(tmp)
            self.assertTrue((d / "npc_names_status.json").is_file())          # 종료 때 close 가 쓴다 = 수집기가 붙어 있었다
            self.assertTrue((d / "warm_status.json").is_file())

    def test_plain_wask_service_has_neither(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(service, "EXTENSIONS", []):
            rc, out = run_service(cli.cmd_serve, tmp=tmp)
            self.assertEqual(rc, 0, out[-800:])
            self.assertNotIn("개발 모드", out)
            d = self.collect_dir(tmp)
            self.assertFalse((d / "npc_names_status.json").exists())
            self.assertFalse((d / "warm_status.json").exists())

    def test_launcher_without_collection_attaches_nothing(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(service, "EXTENSIONS", []):
            rc, out = run_service(lambda argv: launcher.main(["serve", *argv]), "--no-collect", tmp=tmp)
            self.assertEqual(rc, 0, out[-800:])
            self.assertIn("수집 채널이 없어", out)
            self.assertNotIn("NPC 이름 수집", out)
            self.assertFalse((self.collect_dir(tmp) / "warm_status.json").exists())

    def test_one_extension_with_both_collectors_is_attached(self):
        added = []
        real = service.AskService.add_extension

        def spy(self, ext):
            added.append(ext)
            return real(self, ext)
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(service, "EXTENSIONS", []), \
                mock.patch.object(service.AskService, "add_extension", spy):
            run_service(lambda argv: launcher.main(["serve", *argv]), tmp=tmp)
        self.assertEqual([type(e) for e in added], [ext_mod.DevExtension])
        self.assertIsNotNone(added[0].npcn)
        self.assertIsNotNone(added[0].warm)


class ProductIsolationTest(unittest.TestCase):
    def run_py(self, code):
        r = subprocess.run([sys.executable, "-B", "-X", "utf8", "-c", code], cwd=str(HERE.parent / "wowf_ask"), capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr[-600:])
        return r.stdout.strip()

    def test_importing_the_whole_product_never_loads_dev_code(self):
        code = ("import sys, pkgutil, importlib, wask\n"
                "for m in pkgutil.walk_packages(wask.__path__, 'wask.'):\n"
                "    if m.name not in ('wask.__main__', 'wask.app_window', 'wask.tray', 'wask.webview2'):\n"
                "        try: importlib.import_module(m.name)\n"
                "        except Exception: pass\n"
                "import wask.service as s\n"
                "print(sorted(m for m in sys.modules if 'wask_dev' in m or m.endswith(('npc_names', 'warm_names'))), len(s.EXTENSIONS))")
        self.assertEqual(self.run_py(code), "[] 0")

    def test_wask_serve_never_registers_the_dev_hook(self):
        code = ("import sys, wask.cli as c, wask.service as s\n"
                "try: c.main(['serve', '--help'])\n"
                "except SystemExit: pass\n"
                "print(len(s.EXTENSIONS), 'wask_dev' in sys.modules)")
        self.assertEqual(self.run_py(code).splitlines()[-1], "0 False")      # 앞은 --help 가 찍은 사용법


if __name__ == "__main__":
    unittest.main()
