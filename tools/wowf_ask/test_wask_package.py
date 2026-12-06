"""패키지 `wask`(tools/wowf_ask/wask/, docs/36c 3.3 K1)의 골격 시험: 버전, 진입점, pyproject 대응, 의존 방향.

python -X utf8 -m unittest tools/wowf_ask/test_wask_package.py   (게임·claude 실행 없음)
"""
import ast
import contextlib
import io
import re
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import wask  # noqa: E402
import wask.cli as cli  # noqa: E402

PKG = HERE / "wask"
REPO = HERE.parent.parent


def pkg_files() -> list:
    return sorted(p for p in PKG.rglob("*.py") if "__pycache__" not in p.parts)


class VersionAndEntryTest(unittest.TestCase):
    def test_version_is_a_release_triple(self):
        self.assertRegex(wask.__version__, r"^\d+\.\d+\.\d+$")

    def test_cli_version_exits_zero_with_name_and_version(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), self.assertRaises(SystemExit) as cm:
            cli.main(["--version"])
        self.assertEqual(cm.exception.code, 0)
        self.assertEqual(buf.getvalue().strip(), f"wask {wask.__version__}")

    def test_cli_without_arguments_prints_help_and_returns_zero(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(cli.main([]), 0)
        self.assertIn("--version", buf.getvalue())

    def test_python_dash_m_wask_version(self):
        """`python -m wask --version` 을 별도 프로세스로(개발 체크아웃에서는 코드 폴더가 모듈 경로에 있어야 한다)."""
        out = subprocess.run([sys.executable, "-B", "-X", "utf8", "-m", "wask", "--version"], cwd=str(HERE),
                             capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout.strip(), f"wask {wask.__version__}")


class PyprojectTest(unittest.TestCase):
    """pyproject.toml 이 이 패키지를 가리킨다(빌드 시험은 P3b 의 wheel 목록 골든이 한다)."""

    def setUp(self):
        try:
            import tomllib
        except ImportError:                      # 3.10
            self.skipTest("tomllib 이 없는 Python(3.10)")
        self.cfg = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))

    def test_version_comes_from_the_package(self):
        self.assertIn("version", self.cfg["project"]["dynamic"])
        self.assertNotIn("version", self.cfg["project"])
        path = self.cfg["tool"]["hatch"]["version"]["path"]
        self.assertEqual((REPO / path).resolve(), (PKG / "__init__.py").resolve())

    def test_console_script_and_wheel_package(self):
        self.assertEqual(self.cfg["project"]["scripts"]["wask"], "wask.cli:main")
        pk = self.cfg["tool"]["hatch"]["build"]["targets"]["wheel"]["packages"]
        self.assertEqual([(REPO / p).resolve() for p in pk], [PKG.resolve()])


def _imports(path: Path) -> list:
    """(줄, 최상위 이름, 상대 수준) 목록. 함수 안 import 도 센다."""
    out = []
    for n in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(n, ast.Import):
            out += [(n.lineno, a.name.split(".")[0], 0) for a in n.names]
        elif isinstance(n, ast.ImportFrom):
            out.append((n.lineno, (n.module or "").split(".")[0], n.level))
    return out


# 명령줄 진입(`python tools\wowf_ask\<이름>.py …`)을 문서와 랜딩이 안내해서 K5 에서 안내와 함께 옮기는 모듈(36c 3.3.3). 그때까지는
# 패키지 안 모듈이 최상위 이름으로 가져오는 것을 허용한다. 이 모듈들은 우리 다른 모듈을 최상위 이름으로 가져오지 않는 잎이어야 한다(아래 시험).
SCRIPT_MODULES_KEPT_FOR_K5 = {"slots", "report", "iconstore", "npc_names"}
# 서비스 시작 파일: 문서·랜딩·설치 안내의 시작 명령(`python -X utf8 tools\wowf_ask\service.py …`)이 가리키는 한 줄 진입. 호환 층 금지의 유일한 예외이고
# 모양을 LauncherTest 가 고정한다(36c 3.3.4). 시작 명령을 `-m wask.service` 나 `wask` 명령으로 바꾸는 단계(K5, P3b)에서 지운다.
LAUNCHERS = {"service.py"}


class PackageBoundaryTest(unittest.TestCase):
    def test_package_modules_do_not_import_script_modules(self):
        """패키지 안 모듈은 아직 옮기지 않은 최상위 모듈(tools/wowf_ask/*.py)을 import 하지 않는다(의존 방향: 옮긴 쪽이 안쪽).
        우리 모듈끼리는 절대 경로 `wask.<이름>` 으로만 가져온다(상대 import 와 이름 충돌을 피한다)."""
        top = {p.stem for p in HERE.glob("*.py")} | {p.name for p in HERE.iterdir() if p.is_dir() and (p / "__init__.py").exists()}
        top -= {"wask"}
        top -= SCRIPT_MODULES_KEPT_FOR_K5          # K5 에서 옮기기 전까지 허용하는 잎 모듈(아래)
        bad = []
        for f in pkg_files():
            for line, name, level in _imports(f):
                if level:
                    bad.append((f.name, line, "상대 import"))
                elif name in top:
                    bad.append((f.name, line, f"최상위 모듈 {name}"))
        self.assertEqual(bad, [])

    def test_k5_exception_list_is_fixed(self):
        """예외 목록은 4개로 고정한다. 모듈을 더 얹으려면 이 시험과 36c 3.3.5 를 함께 고친다."""
        self.assertEqual(SCRIPT_MODULES_KEPT_FOR_K5, {"slots", "report", "iconstore", "npc_names"})

    def test_no_module_in_the_package_imports_service(self):
        """`wask/` 안 어떤 모듈(함수 안 lazy import 포함)도 `wask.service` 나 최상위 `service` 를 가져오지 않는다.
        `python -m wask.service` 로 뜬 `__main__` 과 가져온 `wask.service` 가 둘이 되는 이중 import 를 막는다."""
        bad = []
        for f in pkg_files():
            for node in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Import):
                    names = [a.name for a in node.names]
                elif isinstance(node, ast.ImportFrom):
                    base = ("." * node.level) + (node.module or "")
                    names = [base] + [f"{base}.{a.name}" for a in node.names]
                else:
                    continue
                if any(n in ("service", "wask.service") or n.lstrip(".") == "service" for n in names):
                    bad.append((f.name, node.lineno))
        self.assertEqual(bad, [])

    def test_k5_pending_modules_are_leaves(self):
        """허용한 최상위 모듈은 우리 모듈을 최상위 이름으로 가져오지 않는다(패키지 → 스크립트 → 패키지 되돌림이 없다)."""
        top = {p.stem for p in HERE.glob("*.py") if not p.name.startswith("test_")} - SCRIPT_MODULES_KEPT_FOR_K5
        bad = []
        for name in sorted(SCRIPT_MODULES_KEPT_FOR_K5):
            for line, root, level in _imports(HERE / f"{name}.py"):
                if level or root in top or root in SCRIPT_MODULES_KEPT_FOR_K5:
                    bad.append((name, line, root))
        self.assertEqual(bad, [])

    def test_package_marker_has_no_imports(self):
        """`wask/__init__.py` 는 버전만 갖는다(어느 모듈에서든 먼저 가져와도 순환이 없다)."""
        self.assertEqual(_imports(PKG / "__init__.py"), [])

    def test_no_stale_compat_shims(self):
        """옛 최상위 이름으로 패키지 모듈을 다시 내보내는 얇은 별칭 파일을 두지 않는다(전면 이전이 목표)."""
        shim = re.compile(r"^\s*(from\s+wask\b|import\s+wask\b)", re.M)
        names = {f.stem for f in pkg_files()}
        bad = [p.name for p in HERE.glob("*.py") if p.stem in names and not p.name.startswith("test_") and p.name not in LAUNCHERS
               and len(p.read_text(encoding="utf-8").strip().splitlines()) < 12 and shim.search(p.read_text(encoding="utf-8"))]
        self.assertEqual(bad, [])


EXPECTED_LAUNCHER = "\n".join(["import sys", "from wask.service import main", "if __name__ == '__main__':", "    sys.exit(main())", ""])


class LauncherTest(unittest.TestCase):
    def test_launcher_is_one_line_entry(self):
        """시작 파일은 `from wask.service import main` 과 `sys.exit(main())` 뿐이다(논리·경로 조작이 없다)."""
        tree = ast.parse((HERE / "service.py").read_text(encoding="utf-8"))
        body = [n for n in tree.body if not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant))]
        self.assertEqual(ast.dump(ast.Module(body=body, type_ignores=[])),
                         ast.dump(ast.parse(EXPECTED_LAUNCHER)))

    def test_nobody_imports_the_launcher_as_a_module(self):
        """시작 파일은 실행만 한다. 최상위 이름 `service` 를 가져오는 곳이 있으면 서비스 모듈이 둘로 갈린다(`wask.service` 만 쓴다)."""
        bad = []
        for f in sorted(list(HERE.rglob("*.py")) + list((REPO / "tools").glob("*.py")) + list((REPO / "dev").rglob("*.py"))):
            if "__pycache__" in f.parts or f.name == "test_wask_package.py":
                continue
            for line, name, level in _imports(f):
                if name == "service" and level == 0:
                    bad.append((str(f.relative_to(REPO)), line))
        self.assertEqual(bad, [])

    def test_launcher_and_module_run_start_the_same_main(self):
        """다른 작업 폴더에서 시작 파일로, 코드 폴더에서 `-m wask.service` 로 같은 인자 도움말이 나온다."""
        outs = []
        for cmd, cwd in (([sys.executable, "-B", "-X", "utf8", str(HERE / "service.py"), "--help"], str(REPO)),
                         ([sys.executable, "-B", "-X", "utf8", "-m", "wask.service", "--help"], str(HERE))):
            r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(r.returncode, 0, r.stderr[-800:])
            outs.append(r.stdout.replace("service.py", "<prog>").replace("python -m wask.service", "<prog>").replace("__main__.py", "<prog>"))
        self.assertIn("--game-root", outs[0])
        self.assertEqual(outs[0].split("options:")[1:], outs[1].split("options:")[1:])


if __name__ == "__main__":
    unittest.main()
