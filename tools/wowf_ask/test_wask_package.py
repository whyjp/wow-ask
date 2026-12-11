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
        wheel = self.cfg["tool"]["hatch"]["build"]["targets"]["wheel"]
        src = {(REPO / k).resolve(): v for k, v in wheel["sources"].items()}
        self.assertEqual(src[PKG.resolve()], "wask")                           # 패키지 폴더가 wheel 의 `wask/` 다
        self.assertIn("tools/wowf_ask/wask", wheel["only-include"])
        # 나머지 대응은 모두 `wask/resources/` 아래다(wheel 의 최상위 이름은 wask 하나, wask_paths.RESOURCES_DIR)
        self.assertTrue(all(v.startswith("wask/resources/") for k, v in src.items() if k != PKG.resolve()), src)


def _imports(path: Path) -> list:
    """(줄, 최상위 이름, 상대 수준) 목록. 함수 안 import 도 센다."""
    out = []
    for n in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(n, ast.Import):
            out += [(n.lineno, a.name.split(".")[0], 0) for a in n.names]
        elif isinstance(n, ast.ImportFrom):
            out.append((n.lineno, (n.module or "").split(".")[0], n.level))
    return out


# 명령줄 진입이 있는 패키지 모듈. 안내의 시작 명령은 `wask serve`(서비스), `wask install`(설치 환경의 슬롯), 개발 체크아웃에서는
# `python -X utf8 -m wask.<이름>`(tools/wowf_ask 폴더에서)이다. tools/wowf_ask 바로 아래에 같은 이름의 시작 파일을 두지 않는다(36c 3.3.7).
MODULE_ENTRIES = ("service", "slots", "report", "iconstore")


ENTRY_MODULES = ("wask.cli", "wask.__main__")


def imports_command_entry(src: str, pkg: str) -> list:
    """src(패키지 pkg 안 모듈의 원문)에서 명령 진입 모듈(ENTRY_MODULES)을 가져오는 줄 번호. 상대 import 는 pkg 기준으로 푼다."""
    out = []
    for n in ast.walk(ast.parse(src)):
        if isinstance(n, ast.Import):
            targets = [a.name for a in n.names]
        elif isinstance(n, ast.ImportFrom):
            if n.level:
                parts = pkg.split(".")
                base_parts = parts[:len(parts) - (n.level - 1)] if n.level - 1 < len(parts) else []
                base = ".".join(base_parts + ([n.module] if n.module else []))
            else:
                base = n.module or ""
            targets = [base] + [f"{base}.{a.name}" for a in n.names]
        else:
            continue
        if any(t == e or t.startswith(e + ".") for t in targets for e in ENTRY_MODULES):
            out.append(n.lineno)
    return out


class PackageBoundaryTest(unittest.TestCase):
    def test_package_modules_do_not_import_script_modules(self):
        """패키지 안 모듈은 아직 옮기지 않은 최상위 모듈(tools/wowf_ask/*.py)을 import 하지 않는다(의존 방향: 옮긴 쪽이 안쪽).
        우리 모듈끼리는 절대 경로 `wask.<이름>` 으로만 가져온다(상대 import 와 이름 충돌을 피한다)."""
        top = {p.stem for p in HERE.glob("*.py")} | {p.name for p in HERE.iterdir() if p.is_dir() and (p / "__init__.py").exists()}
        top -= {"wask"}
        bad = []
        for f in pkg_files():
            for line, name, level in _imports(f):
                if level:
                    bad.append((f.name, line, "상대 import"))
                elif name in top:
                    bad.append((f.name, line, f"최상위 모듈 {name}"))
        self.assertEqual(bad, [])

    def test_no_module_in_the_package_imports_service(self):
        """`wask/` 안 어떤 모듈(함수 안 lazy import 포함)도 `wask.service` 나 최상위 `service` 를 가져오지 않는다.
        `python -m wask.service` 로 뜬 `__main__` 과 가져온 `wask.service` 가 둘이 되는 이중 import 를 막는다.
        예외는 명령 진입점 `cli.py`(`wask serve`) 하나다: 그 프로세스의 `__main__` 은 `wask`(또는 콘솔 시작 파일)이고 서비스는
        `wask.service` 로 한 번만 가져와진다. 서비스는 `cli` 를 가져오지 않는다(아래 시험).
        `playground.py` 는 헤드리스 진입점 함수 `build_service`(`python -m wask.playground` 만 부른다) 안의 import 만 받는다.
        서비스가 부르는 `playground.install` 경로는 서비스 객체의 모듈(`sys.modules[type(svc).__module__]`)을 쓴다."""
        bad = []
        for f in pkg_files():
            if f == PKG / "cli.py":
                continue
            tree = ast.parse(f.read_text(encoding="utf-8"))
            allowed = set()
            if f == PKG / "playground.py":
                for fn in ast.walk(tree):
                    if isinstance(fn, ast.FunctionDef) and fn.name == "build_service":
                        allowed |= {id(n) for n in ast.walk(fn)}
            for node in ast.walk(tree):
                if id(node) in allowed:
                    continue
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

    def test_service_does_not_import_the_command_entry(self):
        """의존 방향: 명령 진입점(`wask.cli`, `wask.__main__`)을 가져오는 패키지 모듈이 없다(cli 가 바깥쪽).
        import 문을 AST 로 풀어 판정한다(`import wask.cli`, `from wask.cli import x`, `from wask import cli`, `from . import cli`)."""
        bad = []
        for f in pkg_files():
            if f.parent == PKG and f.name in ("cli.py", "__main__.py"):
                continue
            pkg = ".".join(("wask",) + f.relative_to(PKG).parent.parts)
            bad += [(f.name, line) for line in imports_command_entry(f.read_text(encoding="utf-8"), pkg)]
        self.assertEqual(bad, [])

    def test_command_entry_detector_catches_every_form(self):
        """변이: 네 가지 가져오기 모양을 모두 잡고, 주석·문자열 속 이름은 잡지 않는다."""
        for src, pkg in (("import wask.cli", "wask"), ("from wask.cli import main", "wask"), ("from wask import cli", "wask"),
                         ("from . import cli", "wask"), ("from .. import __main__", "wask.executors"), ("import wask.__main__", "wask")):
            self.assertEqual(imports_command_entry(src, pkg), [1], src)
        for src, pkg in (("# wask.cli 를 가져오지 않는다\nx = 'wask.cli'", "wask"), ("from . import client", "wask"),
                         ("import wask.wask_paths", "wask"), ("from .executors import cli", "wask")):
            self.assertEqual(imports_command_entry(src, pkg), [], src)

    def test_package_marker_has_no_imports(self):
        """`wask/__init__.py` 는 버전만 갖는다(어느 모듈에서든 먼저 가져와도 순환이 없다)."""
        self.assertEqual(_imports(PKG / "__init__.py"), [])

    def test_no_stale_compat_shims(self):
        """옛 최상위 이름으로 패키지 모듈을 다시 내보내는 얇은 별칭 파일을 두지 않는다(전면 이전이 목표)."""
        shim = re.compile(r"^\s*(from\s+wask\b|import\s+wask\b)", re.M)
        names = {f.stem for f in pkg_files()}
        bad = [p.name for p in HERE.glob("*.py") if p.stem in names and not p.name.startswith("test_")
               and len(p.read_text(encoding="utf-8").strip().splitlines()) < 12 and shim.search(p.read_text(encoding="utf-8"))]
        self.assertEqual(bad, [])


class EntryCommandTest(unittest.TestCase):
    def test_no_launcher_files_and_only_dev_tools_at_top(self):
        """코드 폴더 바로 아래의 시험이 아닌 파일은 평가·개발 도구 5개뿐이다. 시작 파일(`service.py` 등)은 없다(명령은 `wask`)."""
        tools = {"eval_grounding", "eval_place_knowledge", "eval_quest_location", "gen_rpc_deny", "persona_cases"}
        top = {p.stem for p in HERE.glob("*.py") if not p.name.startswith("test_")}
        self.assertEqual(top, tools)
        self.assertFalse(any((HERE / f"{n}.py").exists() for n in MODULE_ENTRIES))

    def test_nobody_imports_an_entry_module_by_its_top_level_name(self):
        """최상위 이름(`service`, `slots` …)으로 가져오는 곳이 있으면 모듈이 둘로 갈린다(`wask.<이름>` 만 쓴다)."""
        bad = []
        for f in sorted(list(HERE.rglob("*.py")) + list((REPO / "tools").glob("*.py")) + list((REPO / "dev").rglob("*.py"))):
            if "__pycache__" in f.parts or f.name == "test_wask_package.py":
                continue
            for line, name, level in _imports(f):
                if name in MODULE_ENTRIES and level == 0:
                    bad.append((str(f.relative_to(REPO)), line, name))
        self.assertEqual(bad, [])

    def test_wask_serve_and_module_run_take_the_same_arguments(self):
        """`wask serve --help`(명령 진입)와 `python -m wask.service --help` 가 같은 인자 목록을 낸다(서비스 옵션을 그대로 넘긴다)."""
        outs = []
        for cmd in ([sys.executable, "-B", "-X", "utf8", "-m", "wask", "serve", "--help"],
                    [sys.executable, "-B", "-X", "utf8", "-m", "wask.service", "--help"]):
            r = subprocess.run(cmd, cwd=str(HERE), capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(r.returncode, 0, r.stderr[-800:])
            outs.append(sorted(set(re.findall(r"(?<![\w-])--[a-z][\w-]*", r.stdout))))
        self.assertGreater(len(outs[0]), 40)
        self.assertEqual(outs[0], outs[1])

    def test_entry_modules_run_with_dash_m(self):
        """안내하는 모듈 실행(`python -m wask.<이름> --help`)이 코드 폴더에서 뜬다."""
        for name in MODULE_ENTRIES:
            r = subprocess.run([sys.executable, "-B", "-X", "utf8", "-m", f"wask.{name}", "--help"], cwd=str(HERE),
                               capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(r.returncode, 0, (name, r.stderr[-800:]))
            self.assertIn("usage:", r.stdout, name)


# 개발 도구 패키지(`wask_dev`, tools/wowf_ask_dev/)의 이름과 어휘. 제품 소스(wask/, dashboard/)에는 하나도 없어야 한다(의존은 wask_dev → wask 한 방향이다).
# 맨 낱말 `warm` 은 넣지 않는다: wask/iconstore.py 의 `warm`(아이콘 미리 받기 명령)은 다른 기능이다.
DEV_VOCABULARY = ("wask_dev", "wowf_ask_dev", "warm_names", "npc_names", "WASK_DEV", "npcn", "WarmCollector", "NpcNameCollector", "WowAskDevTools")
SHIPPED_DIRS = (PKG, HERE / "dashboard")                      # wheel 의 `wask/` 와 `wask/resources/dashboard/` 가 되는 소스
TEXT_SUFFIXES = {".py", ".js", ".json", ".html", ".css", ".md", ".txt", ".toml", ".svg"}


def dev_vocabulary_hits(texts: dict) -> list:
    """{이름: 글} 에서 개발 어휘가 든 (이름, 어휘) 목록."""
    return sorted((name, w) for name, t in texts.items() for w in DEV_VOCABULARY if w in t)


def shipped_texts() -> dict:
    out = {}
    for root in SHIPPED_DIRS:
        for p in sorted(root.rglob("*")):
            if p.is_file() and "__pycache__" not in p.parts and p.suffix.lower() in TEXT_SUFFIXES:
                out[str(p.relative_to(REPO)).replace("\\", "/")] = p.read_text(encoding="utf-8", errors="replace")
    return out


class DevSeparationTest(unittest.TestCase):
    """제품 패키지 `wask` 에는 개발 도구(NPC 이름 수집, 한국어 이름 워머)의 코드·이름·환경 변수가 없다. 개발 도구는 이웃 패키지 `wask_dev` 에 있다."""

    def test_shipped_sources_have_no_dev_vocabulary(self):
        texts = shipped_texts()
        self.assertGreater(len(texts), 80)                                 # 훑는 대상이 비어 있지 않다
        self.assertEqual(dev_vocabulary_hits(texts), [])

    def test_the_scan_catches_every_word_and_ignores_clean_text(self):
        """변이: 낱말마다 잡히고, 아이콘 미리 받기의 `warm` 같은 무관한 글은 잡지 않는다."""
        for w in DEV_VOCABULARY:
            self.assertEqual(dev_vocabulary_hits({"x": f"앞 {w} 뒤"}), [("x", w)], w)
        self.assertEqual(dev_vocabulary_hits({"x": "python -m wask.iconstore warm --from-profile p  # warm 명령"}), [])

    def test_nothing_in_wask_imports_the_dev_package(self):
        bad = [(f.name, line) for f in pkg_files() for line, name, _ in _imports(f) if name == "wask_dev"]
        self.assertEqual(bad, [])

    def test_the_dev_code_lives_in_the_sibling_package_not_in_wask(self):
        dev = REPO / "tools" / "wowf_ask_dev" / "wask_dev"
        for name in ("__init__", "__main__", "launcher", "extension", "npc_names", "warm_names"):
            self.assertTrue((dev / f"{name}.py").is_file(), name)
            self.assertFalse((PKG / f"{name}.py").exists() and name not in ("__init__", "__main__"), name)
        self.assertFalse((HERE / "test_npc_names.py").exists() or (HERE / "test_warm_names.py").exists())

    def test_the_dev_package_is_not_in_the_build_configuration(self):
        """wheel(only-include, sources)과 sdist 가 이웃 폴더 tools/wowf_ask_dev 를 가리키지 않는다."""
        txt = (REPO / "pyproject.toml").read_text(encoding="utf-8")
        for w in ("wowf_ask_dev", "wask_dev"):
            self.assertNotIn(w, txt)

    def test_the_dev_package_depends_only_on_wask(self):
        """의존 방향: wask_dev 의 모듈은 wask 를 가져온다(제품이 개발 도구를 가져오는 방향이 아니다)."""
        dev = REPO / "tools" / "wowf_ask_dev" / "wask_dev"
        imported = {name for f in dev.glob("*.py") for _, name, _ in _imports(f)}
        self.assertIn("wask", imported)
        self.assertNotIn("service", imported)


if __name__ == "__main__":
    unittest.main()
