"""경계 1의 의존 방향(docs/36a 2절): 실행기 패키지(executors/)는 하네스 모듈을 import 하지 않는다. 하네스는 실행기를 import 해도 된다."""
import ast
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXEC = HERE / "executors"


def harness_modules() -> set:
    return {p.stem for p in HERE.glob("*.py")} | {p.name for p in HERE.iterdir() if p.is_dir() and (p / "__init__.py").exists() and p.name != "executors"}


def imported_roots(path: Path) -> list:
    out = []
    for n in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(n, ast.Import):
            out += [(a.name.split(".")[0], n.lineno) for a in n.names]
        elif isinstance(n, ast.ImportFrom):
            if n.level == 0 and n.module:
                out.append((n.module.split(".")[0], n.lineno))
            elif n.level >= 2:                       # `from ..x import` 은 패키지 밖(하네스)을 가리킨다
                out.append((f"<상위 패키지 {n.module}>", n.lineno))
    return out


class ExecutorBoundaryTest(unittest.TestCase):
    def test_executors_import_no_harness_module(self):
        harness = harness_modules()
        files = sorted(EXEC.glob("*.py"))
        self.assertTrue(files)
        bad = [(f.name, name, line) for f in files for name, line in imported_roots(f) if name in harness or name.startswith("<")]
        self.assertEqual(bad, [], "executors/ 가 하네스 모듈을 import 한다")

    def test_importing_executors_loads_no_harness_module(self):
        code = ("import sys; sys.path.insert(0, %r); import executors.base, executors.claude_cli; "
                "h = %r; print(sorted(m for m in sys.modules if m in h))" % (str(HERE), sorted(harness_modules() - {"executors"})))
        out = subprocess.run([sys.executable, "-B", "-X", "utf8", "-c", code], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout.strip(), "[]")


if __name__ == "__main__":
    unittest.main()
