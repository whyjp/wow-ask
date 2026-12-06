"""`claude_runner` 파사드의 표면 고정: 공개 이름과 함수 시그니처가 그대로여야 호출부(service, memory, wowdb, 평가 도구, 시험)가
import 경로를 바꾸지 않고 돈다(docs/36a 11절 1). 값은 이름의 종류(함수, 클래스, 상수)와 시그니처뿐이다.
골든 갱신: `WASK_UPDATE_GOLDEN=1 python -X utf8 test_runner_facade.py`.
"""
import inspect
import json
import os
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import wask.claude_runner as cr  # noqa: E402

GOLDEN = Path(__file__).resolve().parent / "testdata" / "runner_facade.json"


def surface() -> dict:
    out = {}
    for name in sorted(dir(cr)):
        if name.startswith("__"):
            continue
        obj = getattr(cr, name)
        if inspect.ismodule(obj):
            continue
        if inspect.isclass(obj):
            out[name] = "class"
        elif callable(obj) and (inspect.isfunction(obj) or inspect.isbuiltin(obj)):
            try:
                out[name] = "def " + re.sub(r" at 0x[0-9a-fA-F]+", "", str(inspect.signature(obj)))
            except (TypeError, ValueError):
                out[name] = "def ?"
        else:
            out[name] = "value:" + type(obj).__name__
    return out


class RunnerFacadeTest(unittest.TestCase):
    def test_surface_unchanged(self):
        want = json.loads(GOLDEN.read_text(encoding="utf-8"))
        got = surface()
        self.assertEqual(sorted(set(want) - set(got)), [], "claude_runner 에서 사라진 이름")
        changed = {k: (want[k], got[k]) for k in want if k in got and want[k] != got[k]}
        self.assertEqual(changed, {}, "claude_runner 의 이름 종류나 시그니처가 바뀌었다")


if __name__ == "__main__":
    if os.environ.get("WASK_UPDATE_GOLDEN"):
        GOLDEN.write_text(json.dumps(surface(), ensure_ascii=False, indent=0, sort_keys=True) + "\n", encoding="utf-8")
        print("wrote", GOLDEN, len(surface()))
    else:
        unittest.main()
