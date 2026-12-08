"""런타임 코드에 저장소 경로를 직접 조합한 곳이 새로 생기면 실패하는 소스 검사(docs/36c 5.7 셋째 항목, P2).

AST 로 본다(독스트링과 도움말 문장의 `data/ask/…` 같은 설명은 잡지 않는다). 찾는 것:
- `X / "data"`, `X / "dev"`, `X / "css"`, `X / "wiki"`, `X / "docs"`, `X / "tools"`, `X / "wowf_db"` (저장소 하위 폴더 조합)
- `.parent.parent`, `.parents[n]`, `os.path.dirname(os.path.dirname(…))` (저장소 루트를 위로 올라가 찾는 방식)
- `"../../data"` 처럼 `..` 구간 뒤에 저장소 하위 폴더 이름이 따라오는 경로 문자열
- `os.path.join(…, "data", …)` 처럼 저장소 하위 폴더 이름이나 `".."` 를 잇는 조합
- 문자열 `LOCALAPPDATA`, `World of Warcraft`(게임 폴더 기본값) 상수
- argparse `default="data/…"`, `"dev/…"`, `"wiki"` 같은 저장소 상대 기본 경로

경로 계층(`wask/wask_paths.py`)은 그것을 계산하는 곳이라 허용한다. 개발·평가 도구와 직접 실행용 기본값은 아래 허용 목록에 이유와 함께 둔다.
허용 목록은 파일 단위(`ALLOWED`)와, 파일 안의 특정 argparse 옵션 하나 단위(`ALLOWED_OPTIONS`)가 있다. 더 이상 걸리지 않는 항목은
지워야 한다(목록이 줄어드는 방향으로만 바뀐다).
검사 대상은 tools/wowf_ask 아래의 시험(`test_*.py`)이 아닌 .py 이다. tools/wowf_db 는 빌드 도구이고 wheel 에 싣지 않는다(36c 3.2).
"""
import ast
import re
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent

SUBDIRS = {"data", "dev", "css", "wiki", "docs", "tools", "wowf_db"}
REL_DEFAULT = re.compile(r"^(data|dev|wiki|css)(/|\\|$)")

# 파일(또는 `폴더/` 접두) → 허용 이유
ALLOWED = {
    "wask/wask_paths.py": "경로 계층: 이 모듈이 경로를 계산하는 한 곳이다",
    "wask/host.py": "OS 경계: 경로 계층이 부르는 사용자 데이터 폴더·빈 작업 폴더의 뿌리(`%LOCALAPPDATA%`)와 macOS 게임 프로세스 이름을 정하는 한 곳이다",
    "wask/executors/claude_cli.py": "실행기 계층은 경로 계층을 import 하지 않는다(test_executor_boundary). 작업 폴더는 하네스가 RunRequest.workdir 로 항상 주고, "
                               "이 값은 workdir 없이 부르는 단독 사용의 마지막 기본값이다",
    "gen_rpc_deny.py": "게임 API 거부 목록 생성 도구(개발용, wheel 에 넣지 않는다. 36c 5.5). 저장소 루트 기준으로 동작한다",
    "bench/": "성능·평가 도구(개발 전용, wheel 에 넣지 않는다. 36c 3.2). 저장소 루트 기준으로 동작한다",
    "eval_grounding/": "평가 도구(개발 전용, wheel 에 넣지 않는다)",
    "eval_grounding.py": "평가 도구(개발 전용, wheel 에 넣지 않는다)",
    "eval_place_knowledge.py": "평가 도구(개발 전용, wheel 에 넣지 않는다)",
    "eval_quest_location.py": "평가 도구(개발 전용, wheel 에 넣지 않는다)",
    "dashboard/dev_mock.py": "대시보드 개발용 모의 서버(wheel 에 넣지 않는다)",
}

# 파일 안의 argparse 옵션 하나만 허용한다(그 파일의 다른 곳에서 같은 조합이 생기면 걸린다) → 이유
ALLOWED_OPTIONS = {
    ("wask/local_mcp.py", "--db"): "MCP 자식을 직접 실행할 때의 --db 기본값. 서비스는 항상 Paths 의 값을 인자로 준다",
    ("wask/wiki_mcp.py", "--wiki-dir"): "MCP 자식을 직접 실행할 때의 --wiki-dir 기본값. 서비스는 항상 Paths 의 값을 인자로 준다",
}


def _docstrings(tree) -> set:
    out = set()
    for n in ast.walk(tree):
        if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and n.body:
            b = n.body[0]
            if isinstance(b, ast.Expr) and isinstance(b.value, ast.Constant) and isinstance(b.value.value, str):
                out.add(id(b.value))
    return out


def _is_dirname(n) -> bool:
    return isinstance(n, ast.Call) and ((isinstance(n.func, ast.Attribute) and n.func.attr == "dirname")
                                        or (isinstance(n.func, ast.Name) and n.func.id == "dirname"))


def _climbs_to_subdir(value: str) -> bool:
    """`"../../data"` 처럼 `..` 구간 뒤에 저장소 하위 폴더 이름이 따라오는 경로 문자열인지."""
    parts = re.split(r"[\\/]", value)
    return any(p == ".." and any(q in SUBDIRS for q in parts[i + 1:]) for i, p in enumerate(parts))


def _option_name(call) -> str | None:
    """`add_argument("--db", …)` 호출이면 첫 문자열 인자(옵션 이름), 아니면 None."""
    if isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute) and call.func.attr == "add_argument" \
            and call.args and isinstance(call.args[0], ast.Constant) and isinstance(call.args[0].value, str):
        return call.args[0].value
    return None


def scan_source(src: str) -> list:
    """소스 텍스트에서 저장소 경로 직접 조합을 찾아 (줄, 설명, 옵션 이름 또는 None) 목록으로 준다.
    옵션 이름은 argparse `add_argument(옵션, default=…)` 안에서 걸린 경우에만 있다(`ALLOWED_OPTIONS` 가 그 단위로 허용한다)."""
    tree = ast.parse(src)
    docs = _docstrings(tree)
    option_of = {}          # default 키워드 노드 id → 그 add_argument 의 옵션 이름
    for n in ast.walk(tree):
        opt = _option_name(n)
        if opt:
            for kw in n.keywords:
                option_of[id(kw)] = opt
    hits = []
    for n in ast.walk(tree):
        if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Div) and isinstance(n.right, ast.Constant) and n.right.value in SUBDIRS:
            hits.append((n.lineno, f"/ {n.right.value!r}", None))
        elif isinstance(n, ast.Attribute) and n.attr == "parent" and isinstance(n.value, ast.Attribute) and n.value.attr == "parent":
            hits.append((n.lineno, ".parent.parent", None))
        elif isinstance(n, ast.Subscript) and isinstance(n.value, ast.Attribute) and n.value.attr == "parents":
            hits.append((n.lineno, ".parents[]", None))
        elif _is_dirname(n) and n.args and _is_dirname(n.args[0]):
            hits.append((n.lineno, "dirname(dirname())", None))
        elif isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "join" \
                and isinstance(n.func.value, ast.Attribute) and n.func.value.attr == "path":
            for a in n.args[1:]:
                if isinstance(a, ast.Constant) and (a.value in SUBDIRS or a.value == ".."):
                    hits.append((n.lineno, f"os.path.join(…, {a.value!r})", None))
                    break
        elif isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs:
            if n.value == "LOCALAPPDATA" or "World of Warcraft" in n.value:
                hits.append((n.lineno, f"문자열 {n.value[:30]!r}", None))
            elif _climbs_to_subdir(n.value):
                hits.append((n.lineno, f"상위 폴더 경로 문자열 {n.value[:30]!r}", None))
        elif isinstance(n, ast.keyword) and n.arg == "default" and isinstance(n.value, ast.Constant) \
                and isinstance(n.value.value, str) and REL_DEFAULT.match(n.value.value):
            hits.append((n.value.lineno, f"기본값 {n.value.value!r}", option_of.get(id(n))))
    hits.sort(key=lambda h: h[0])
    return hits


def runtime_files() -> list:
    out = []
    for f in sorted(HERE.rglob("*.py")):
        rel = f.relative_to(HERE).as_posix()
        if f.name.startswith("test_") or "__pycache__" in rel or rel.startswith("testdata/"):
            continue
        out.append(rel)
    return out


def allowed(rel: str) -> bool:
    return any(rel == k or (k.endswith("/") and rel.startswith(k)) for k in ALLOWED)


def unallowed_hits(rel: str, hits: list) -> list:
    """파일 단위 허용이 아니면, 허용한 argparse 옵션의 기본값을 뺀 나머지."""
    if allowed(rel):
        return []
    return [h for h in hits if (rel, h[2]) not in ALLOWED_OPTIONS]


class PathSourceTest(unittest.TestCase):
    def test_no_new_repo_path_composition_in_runtime_code(self):
        bad = {}
        for rel in runtime_files():
            hits = unallowed_hits(rel, scan_source((HERE / rel).read_text(encoding="utf-8")))
            if hits:
                bad[rel] = hits
        self.assertEqual(bad, {}, "런타임 코드가 저장소 경로를 직접 조합한다. wask_paths.Paths 에 필드를 두고 그것을 쓴다")

    def test_allowlist_has_no_stale_entries(self):
        files = runtime_files()
        for k in ALLOWED:
            matched = [r for r in files if r == k or (k.endswith("/") and r.startswith(k))]
            self.assertTrue(matched, f"허용 목록에 있으나 파일이 없다: {k}")
            self.assertTrue(any(scan_source((HERE / r).read_text(encoding="utf-8")) for r in matched),
                            f"허용 목록에 있으나 더 이상 걸리지 않는다(항목을 지운다): {k}")
        for rel, opt in ALLOWED_OPTIONS:
            self.assertIn(rel, files, f"옵션 허용 목록에 있으나 파일이 없다: {rel}")
            keys = {h[2] for h in scan_source((HERE / rel).read_text(encoding="utf-8"))}
            self.assertIn(opt, keys, f"옵션 허용 목록에 있으나 더 이상 걸리지 않는다(항목을 지운다): {rel} {opt}")

    def test_scanner_catches_each_pattern(self):
        """검사기 자체의 시험: 아래 조각은 전부 잡혀야 하고, 독스트링·설명 문장은 잡히면 안 된다."""
        for src in ('p = repo / "data" / "ask"', 'p = HERE.parent.parent / "css"', 'x = HERE.parents[1]',
                    'import os\nb = os.environ.get("LOCALAPPDATA")', 'g = r"C:\\World of Warcraft\\_forever_"',
                    'ap.add_argument("--cache", default="data/ask/cache.json")', 'q = base / "wiki"', 'w = r / "wowf_db" / "x.py"',
                    'import os\np = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "x.json")',
                    'import os\nr = os.path.dirname(os.path.dirname(HERE))', 'import os\np = os.path.join(REPO, "dev", "x")',
                    'import os\np = os.path.join(HERE, "..", "x")',
                    'import os\np = os.path.join(os.path.dirname(__file__), "../../data")', 'p = base + r"..\\dev\\x"'):
            with self.subTest(src):
                self.assertTrue(scan_source(src), src)
        for src in ('"""data/ask/cache.json 에 쓴다. World of Warcraft"""\nx = 1',
                    'def f():\n    """repo / "data" 설명"""\n    return 1',
                    'ap.add_argument("--cache", default=None, help="기본 data/ask/cache.json")',
                    'p = paths.cache / "x"', 'p = HERE / "state_mcp.py"', 'r = p.parent / "sandbox"',
                    'p = "../x/y"', 'p = "a/data/b"', 'import os\np = os.path.join(paths.cache, "x")', 'import os\nd = os.path.dirname(os.path.abspath(__file__))'):
            with self.subTest(src):
                self.assertEqual(scan_source(src), [], src)

    def test_option_allowance_is_per_option_not_per_file(self):
        """허용은 argparse 옵션 하나의 기본값이다. 같은 파일의 다른 곳이나 다른 옵션의 같은 조합은 걸린다."""
        src = ('ap.add_argument("--db", default="data/db/local.sqlite")\n'
               'ap.add_argument("--other", default="data/ask/x.json")\n'
               'p = repo / "data"\n')
        hits = scan_source(src)
        self.assertEqual([h[2] for h in hits], ["--db", "--other", None])
        rest = unallowed_hits("wask/local_mcp.py", hits)
        self.assertEqual([h[0] for h in rest], [2, 3])
        self.assertEqual(unallowed_hits("wask/service.py", hits), hits)

    def test_game_root_literal_only_in_paths_layer(self):
        """게임 폴더 기본 경로 문자열은 wask_paths 한 곳(36c 5.3). 다른 런타임·도구 파일은 resolve_game_root 를 부른다."""
        for rel in runtime_files():
            src = (HERE / rel).read_text(encoding="utf-8")
            if rel == "wask/wask_paths.py":
                continue
            tree = ast.parse(src)
            docs = _docstrings(tree)
            for n in ast.walk(tree):
                if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs and "_forever_" in n.value \
                        and "World of Warcraft" in n.value:
                    self.fail(f"{rel}:{n.lineno} 게임 폴더 기본 경로 문자열이 따로 있다")


if __name__ == "__main__":
    unittest.main()
