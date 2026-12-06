"""P1b 답 캐시의 키와 epoch(docs/36a 8절): 조회·저장 서명의 경로|모델, epoch 재료 목록, CACHE_SCHEMA.

python -X utf8 -m unittest tools/wowf_ask/test_cache_route.py   (게임·claude 실행 없음, 가짜 runner)"""
import ast
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import claude_runner as cr  # noqa: E402
import service as sv  # noqa: E402
from executors.claude_cli import ClaudeCliExecutor  # noqa: E402
from test_service import BASE_Q, QC, Env, read_slot  # noqa: E402

CLAUDE = ClaudeCliExecutor.route_id


def q_of(**kw):
    return cr.validate_query(sv.query_input({**BASE_Q, **kw}))


class RouteSigTest(unittest.TestCase):
    def test_route_and_model_split_the_sig(self):
        q = q_of()
        same = sv.answer_sig(sv.cache_route(CLAUDE, "haiku"), q)
        self.assertEqual(same, sv.answer_sig(sv.cache_route(CLAUDE, "haiku"), q_of()))       # 같으면 같다
        self.assertNotEqual(same, sv.answer_sig(sv.cache_route("codex_cli", "haiku"), q))    # 경로가 다르면 갈린다
        self.assertNotEqual(same, sv.answer_sig(sv.cache_route(CLAUDE, "sonnet"), q))        # 모델이 다르면 갈린다
        self.assertEqual(same, f"{CLAUDE}|haiku|{cr.cache_sig(q)}")                          # 서명 형식

    def test_empty_model_is_one_explicit_value(self):
        unset = sv.cache_route(CLAUDE, None)
        self.assertEqual(unset, f"{CLAUDE}|-")
        self.assertEqual(unset, sv.cache_route(CLAUDE, ""))
        self.assertEqual(unset, sv.cache_route(CLAUDE, "   "))
        # 빈 모델은 기본 모델 이름으로 바꾸지 않는다(`--model ""` 은 `--model haiku` 와 다른 호출이다)
        self.assertNotEqual(unset, sv.cache_route(CLAUDE, cr.MODEL))
        self.assertEqual(sv.cache_route(None, None), "-|-")
        self.assertEqual(sv.cache_route(" claude_cli ", " haiku "), sv.cache_route(CLAUDE, "haiku"))

    def test_pipe_is_rejected(self):
        with self.assertRaises(ValueError):
            sv.cache_route(CLAUDE, "a|b")
        with self.assertRaises(ValueError):
            sv.cache_route("x|y", "haiku")

    def test_cache_key_itself_is_unchanged(self):
        """cache_key() 반환값에는 경로·모델이 없다(키 문자열을 검사하는 기존 시험 보존). 서명에서만 갈린다."""
        k = cr.cache_key(q_of())
        self.assertNotIn(CLAUDE, k)
        self.assertNotIn(cr.MODEL, k)
        self.assertTrue(k.startswith("hunt|"))

    def test_service_constructor_and_main_wiring(self):
        with tempfile.TemporaryDirectory() as d:
            svc = sv.AskService(Path(d) / "game", sv.SlotStore(Path(d) / "slots"), sv.Cache(None), sv.CostLog(None),
                                ask_fn=sv.make_fake_ask(0), log=lambda *_: None, route_id=CLAUDE, model="sonnet")
            self.assertEqual(svc.cache_route, f"{CLAUDE}|sonnet")
            svc2 = sv.AskService(Path(d) / "game", sv.SlotStore(Path(d) / "slots"), sv.Cache(None), sv.CostLog(None),
                                 ask_fn=sv.make_fake_ask(0), log=lambda *_: None)
            self.assertEqual(svc2.cache_route, "-|-")                 # 지정하지 않으면 '-'
        src = (HERE / "service.py").read_text(encoding="utf-8")
        # 실제 실행은 Claude CLI 경로 id 와 --model 값, 가짜 runner 는 별도 경로
        self.assertIn("route_id=FAKE_ROUTE_ID if a.fake else ClaudeCliExecutor.route_id, model=a.model", src)
        self.assertNotEqual(sv.FAKE_ROUTE_ID, CLAUDE)


class ServiceCachePathTest(unittest.TestCase):
    """실제 서비스의 조회·저장 경로(가짜 runner)로 다른 경로·모델의 답이 재사용되지 않음을 본다."""

    def setUp(self):
        self.e = Env()
        self.addCleanup(self.e.close)
        self.e.svc.cache_epoch = "E"
        self.n = 0

    def ask(self, route, model, **kw):
        self.e.svc.cache_route = sv.cache_route(route, model)
        self.n += 1
        self.e.frame("Q", **{**BASE_Q, **kw}, qid=f"{QC}-{self.n:03d}", slot=str(1 + 12 * (self.n - 1) % 48))
        self.e.settle()
        return self.e.calls

    def test_route_and_model_are_not_reused(self):
        self.assertEqual(self.ask(CLAUDE, "haiku"), 1)
        self.assertEqual(self.ask(CLAUDE, "haiku"), 1)            # 같은 경로·모델: 적중
        self.assertEqual(self.ask(CLAUDE, "sonnet"), 2)           # 모델이 다르면 새로 생성
        self.assertEqual(self.ask(CLAUDE, "sonnet"), 2)
        self.assertEqual(self.ask("codex_cli", "sonnet"), 3)      # 경로가 다르면 새로 생성
        self.assertEqual(self.ask(CLAUDE, None), 4)               # 빈 모델도 이름 있는 모델의 답을 쓰지 않는다
        self.assertEqual(self.ask(CLAUDE, ""), 4)                 # 빈 모델끼리는 같다
        key = cr.cache_key(q_of())
        self.assertTrue(self.e.cache.data[key]["sig"].startswith(f"{CLAUDE}|-|"))

    def test_fake_route_answer_is_not_served_to_real_route(self):
        self.assertEqual(self.ask(sv.FAKE_ROUTE_ID, cr.MODEL), 1)
        self.assertEqual(self.ask(CLAUDE, cr.MODEL), 2)

    def test_old_format_entry_misses(self):
        """경로|모델 없이 저장된 옛 항목은 epoch 가 같아도 새 서명에서 적중하지 않는다."""
        q = q_of()
        self.e.cache.put(cr.cache_key(q), {"lines": ["옛 답"], "conf": "high"}, 1, sig=cr.cache_sig(q), epoch="E")
        self.assertEqual(self.ask(CLAUDE, "haiku"), 1)
        self.assertEqual(self.e.cache.stale, 1)
        self.assertNotIn("옛 답", read_slot(self.e.store.root, 1))
        self.assertEqual(self.ask(CLAUDE, "haiku"), 1)            # 새 서명으로 다시 저장됐으므로 적중

    def test_fast_deep_path_stores_route_sig(self):
        """1Q-N답 경로(deep 답 저장)도 같은 서명으로 저장한다."""
        e = self.e
        e.svc.ask_fn = sv.make_fake_ask(delay=0.3, fast_delay=0.05)
        e.svc._pass_events = True
        e.svc.fast_enabled = True
        e.svc.fast_timeout, e.svc.deep_timeout = 2.0, 3.0
        e.svc.cache_route = sv.cache_route(CLAUDE, "sonnet")
        q = {**BASE_Q, "intent": "ask"}
        e.frame("Q", **q, text="질문", qid=f"{QC}-001", slot="1")
        e.svc.poll_once()
        end = time.time() + 6
        while time.time() < end and not [k for k in e.cache.data if k.startswith("ask|")]:
            time.sleep(0.02)
        e.svc.jobs.join()
        keys = [k for k in e.cache.data if k.startswith("ask|")]
        self.assertEqual(len(keys), 1)
        vq = cr.validate_query(sv.query_input({**q, "text": "질문"}))
        self.assertEqual(e.cache.data[keys[0]]["sig"], sv.answer_sig(sv.cache_route(CLAUDE, "sonnet"), vq))
        self.assertIsNotNone(e.cache.get(keys[0], sig=sv.answer_sig(sv.cache_route(CLAUDE, "sonnet"), vq), epoch="E"))
        self.assertIsNone(e.cache.get(keys[0], sig=sv.answer_sig(sv.cache_route(CLAUDE, "haiku"), vq), epoch="E"))


# ---------------------------------------------------------------- epoch 재료 목록
# 재료 모듈이 import 하지만 재료가 아닌 모듈. 이 집합을 바꾸려면 service.EPOCH_EXCLUDED 의 이유와 함께 여기서도 고친다(이중 확인).
REACHABLE_NOT_MATERIAL = {"executors/__init__.py", "executors/base.py", "watchdog.py", "thread_policy.py",
                          "api_catalog.py"}
# 반드시 재료인 모듈(docs/36a 8절이 이름으로 든 것)
CORE_MATERIAL = {"claude_runner.py", "prompts.py", "categories.py", "local_mcp.py", "wiki_mcp.py",
                 "executors/claude_cli.py", "answer_clean.py", "entities.py", "term_yeonque.py", "autolink.py"}


def package_modules() -> set:
    """하네스 패키지(tools/wowf_ask, executors)의 시험이 아닌 .py 파일. 하위 폴더(bench, dashboard 등)는 개발 도구라 뺀다."""
    out = {p.name for p in HERE.glob("*.py") if not p.name.startswith("test_")}
    out |= {f"executors/{p.name}" for p in (HERE / "executors").glob("*.py") if not p.name.startswith("test_")}
    return out


def local_imports(rel: str, mods: set) -> set:
    """파일 하나가 정적으로 import 하는 패키지 모듈(함수 안 import, 상대 import 포함). 동적 import 는 보지 않는다."""
    tree = ast.parse((HERE / rel).read_text(encoding="utf-8"))
    out = set()

    def add(dotted: str):
        parts = dotted.split(".")
        if parts[0] == "executors":
            out.add("executors/__init__.py")
            if len(parts) > 1 and f"executors/{parts[1]}.py" in mods:
                out.add(f"executors/{parts[1]}.py")
        elif f"{parts[0]}.py" in mods:
            out.add(f"{parts[0]}.py")

    in_exec = rel.startswith("executors/")
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            for a in n.names:
                add(a.name)
        elif isinstance(n, ast.ImportFrom):
            base = n.module or ""
            if n.level == 1 and in_exec:
                base = "executors" + (f".{base}" if base else "")
            for a in n.names:
                add(f"{base}.{a.name}" if base else a.name)
    return out


class EpochMaterialTest(unittest.TestCase):
    def test_every_module_is_classified_once(self):
        """새 모듈을 만들면 재료 목록이나 제외 목록에 넣어야 한다(HN 6.5: 옮겨 간 파일이 지문에서 빠지는 문제)."""
        files, excl = set(sv.EPOCH_FILES), set(sv.EPOCH_EXCLUDED)
        self.assertEqual(len(files), len(sv.EPOCH_FILES), "재료 목록에 중복")
        self.assertEqual(files & excl, set(), "재료이면서 제외된 파일")
        missing = package_modules() - files - excl
        self.assertEqual(missing, set(), "재료 목록에도 제외 목록에도 없는 모듈")
        for name in files | excl:
            self.assertTrue((HERE / name).is_file(), f"목록의 파일이 없다(이름이 바뀌었나): {name}")
        self.assertTrue(all(str(r).strip() for r in sv.EPOCH_EXCLUDED.values()), "제외 이유가 비었다")

    def test_core_material_listed(self):
        self.assertEqual(CORE_MATERIAL - set(sv.EPOCH_FILES), set())

    def test_material_imports_are_material(self):
        """재료 모듈이 import 하는 패키지 모듈은 재료이거나, 이유를 단 예외(REACHABLE_NOT_MATERIAL)여야 한다."""
        mods = package_modules()
        seen, stack = set(), [m for m in sv.EPOCH_FILES if m.endswith(".py")]
        while stack:
            m = stack.pop()
            if m in seen:
                continue
            seen.add(m)
            stack += sorted(local_imports(m, mods) - seen)
        self.assertEqual(seen - set(sv.EPOCH_FILES) - REACHABLE_NOT_MATERIAL, set(),
                         "재료 모듈이 import 하는데 재료 목록에 없는 모듈")
        self.assertEqual(REACHABLE_NOT_MATERIAL - set(sv.EPOCH_EXCLUDED), set())
        self.assertEqual(REACHABLE_NOT_MATERIAL - seen, set(), "더 이상 도달하지 않는 예외는 지운다")

    def test_import_scanner_sees_function_level_and_package_imports(self):
        """누락 시험이 쓰는 스캐너 자체의 확인(함수 안 import, executors 하위 모듈)."""
        mods = package_modules()
        self.assertIn("executors/claude_cli.py", local_imports("claude_runner.py", mods))
        self.assertIn("prefetch.py", local_imports("claude_runner.py", mods))          # 함수 안 import
        self.assertIn("zone_xp.py", local_imports("local_mcp.py", mods))
        self.assertIn("executors/base.py", local_imports("executors/claude_cli.py", mods))

    def test_each_listed_file_changes_the_epoch(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / "src"
            for name in sv.EPOCH_FILES:
                (src / name).parent.mkdir(parents=True, exist_ok=True)
                (src / name).write_text(f"# {name}\n", encoding="utf-8")
            base = sv.compute_cache_epoch(Path(d), None, src_dir=src)
            self.assertEqual(base, sv.compute_cache_epoch(Path(d), None, src_dir=src))
            seen = {base}
            for name in sv.EPOCH_FILES:
                p = src / name
                old = p.read_bytes()
                p.write_bytes(old + b"#x\n")
                ep = sv.compute_cache_epoch(Path(d), None, src_dir=src)
                self.assertNotIn(ep, seen, f"{name} 를 바꿔도 지문이 그대로")
                seen.add(ep)
                p.write_bytes(old)
            (src / "unlisted_helper.py").write_text("X = 1\n", encoding="utf-8")   # 목록 밖 파일은 지문에 안 든다
            self.assertEqual(base, sv.compute_cache_epoch(Path(d), None, src_dir=src))

    def test_schema_bump_changes_the_epoch(self):
        """CACHE_SCHEMA 를 올리면 같은 재료라도 지문이 달라진다(서명이 바뀌는 릴리스에서 옛 캐시가 한 번 전부 무효)."""
        self.assertGreaterEqual(sv.CACHE_SCHEMA, 2)
        with tempfile.TemporaryDirectory() as d:
            cur = sv.compute_cache_epoch(Path(d), None)
            old = sv.CACHE_SCHEMA
            try:
                sv.CACHE_SCHEMA = 1
                prev = sv.compute_cache_epoch(Path(d), None)
            finally:
                sv.CACHE_SCHEMA = old
            self.assertNotEqual(cur, prev)


if __name__ == "__main__":
    unittest.main()
