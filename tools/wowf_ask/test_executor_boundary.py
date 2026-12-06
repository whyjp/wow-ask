"""경계 1의 의존 방향(docs/36a 2절): 실행기 패키지(wask/executors/)는 하네스 모듈(실행기 밖의 우리 모듈)을 import 하지 않는다. 하네스는 실행기를 import 해도 된다."""
import ast
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE / "wask"
EXEC = PKG / "executors"


def harness_modules() -> set:
    """실행기 밖의 우리 모듈 이름: 패키지 안의 `wask.<이름>`(실행기 패키지는 뺀다)과 아직 패키지 밖에 있는 최상위 모듈."""
    inner = {f"wask.{p.stem}" for p in PKG.glob("*.py") if p.stem != "__init__"}
    inner |= {f"wask.{p.name}" for p in PKG.iterdir() if p.is_dir() and (p / "__init__.py").exists() and p.name != "executors"}
    outer = {p.stem for p in HERE.glob("*.py")} | {p.name for p in HERE.iterdir() if p.is_dir() and (p / "__init__.py").exists() and p.name != "wask"}
    return inner | outer


def imported_names(path: Path) -> list:
    """(점으로 이은 가져온 이름, 줄). `from wask import x` 는 `wask.x` 로 푼다."""
    out = []
    for n in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(n, ast.Import):
            out += [(a.name, n.lineno) for a in n.names]
        elif isinstance(n, ast.ImportFrom):
            if n.level == 0 and n.module == "wask":
                out += [(f"wask.{a.name}", n.lineno) for a in n.names]
            elif n.level == 0 and n.module:
                out.append((n.module, n.lineno))
            elif n.level >= 1:                       # 상대 import 는 패키지 안에서 쓰지 않는다(test_wask_package). 실행기 안에서도 하네스를 가리킬 수 있어 막는다
                out.append((f"<상대 import {n.module}>", n.lineno))
    return out


def outside_executors(name: str, harness: set) -> bool:
    """가져온 이름이 실행기 밖의 우리 모듈인가."""
    if name.startswith("<"):
        return True
    if name == "wask" or name == "wask.executors" or name.startswith("wask.executors."):
        return False
    return name in harness or name.split(".")[0] in harness or name.startswith("wask.")


class ExecutorBoundaryTest(unittest.TestCase):
    def test_executors_import_no_harness_module(self):
        harness = harness_modules()
        files = sorted(EXEC.glob("*.py"))
        self.assertTrue(files)
        bad = [(f.name, name, line) for f in files for name, line in imported_names(f) if outside_executors(name, harness)]
        self.assertEqual(bad, [], "executors/ 가 하네스 모듈을 import 한다")

    def test_importing_executors_loads_no_harness_module(self):
        code = ("import sys; sys.path.insert(0, %r); import wask.executors.base, wask.executors.claude_cli; "
                "h = %r; print(sorted(m for m in sys.modules if m in h))" % (str(HERE), sorted(harness_modules())))
        out = subprocess.run([sys.executable, "-B", "-X", "utf8", "-c", code], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout.strip(), "[]")


if __name__ == "__main__":
    unittest.main()
