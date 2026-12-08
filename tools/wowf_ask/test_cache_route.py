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

import wask.claude_runner as cr  # noqa: E402
import wask.service as sv  # noqa: E402
from wask.executors.claude_cli import ClaudeCliExecutor  # noqa: E402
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
        # 빈 모델은 기본 모델 이름으로 바꾸지 않는다(`--model ""` 은 `--model haiku` 와 다른 호출이다)
        self.assertNotEqual(unset, sv.cache_route(CLAUDE, cr.MODEL))
        self.assertEqual(sv.cache_route(None, None), "-|-")
        # 값은 자르지 않는다: `--model " haiku "` 는 그대로 넘어가므로 "haiku" 와 다른 서명이다. 공백만인 값도 '-' 가 아니다
        self.assertNotEqual(sv.cache_route(CLAUDE, " haiku "), sv.cache_route(CLAUDE, "haiku"))
        self.assertEqual(sv.cache_route(CLAUDE, " haiku "), f"{CLAUDE}| haiku ")
        self.assertNotEqual(sv.cache_route(CLAUDE, "   "), unset)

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
        src = (HERE / "wask" / "service.py").read_text(encoding="utf-8")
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
        """경로|모델 없이 저장된 이전 서명 형식의 항목은 epoch 가 같아도 새 서명에서 적중하지 않는다."""
        q = q_of()
        self.e.cache.put(cr.cache_key(q), {"lines": ["이전 형식 답"], "conf": "high"}, 1, sig=cr.cache_sig(q), epoch="E")
        self.assertEqual(self.ask(CLAUDE, "haiku"), 1)
        self.assertEqual(self.e.cache.stale, 1)
        self.assertNotIn("이전 형식 답", read_slot(self.e.store.root, 1))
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
REACHABLE_NOT_MATERIAL = {"wask/executors/__init__.py", "wask/executors/base.py", "wask/watchdog.py", "wask/thread_policy.py",
                          "wask/api_catalog.py", "wask/__init__.py", "wask/wask_paths.py", "wask/host.py"}
# 반드시 재료인 모듈: docs/36a 8절이 이름으로 든 것, 그리고 service.py 의 저장 전 경로가 쓰는 모듈(폐포 시험은 service.py 에서
# 출발하지 않으므로 여기서 고정한다): progress(확인된 사실의 참조 → _on_lines 엔티티), localdb, wowdb, attribution
CORE_MATERIAL = {"wask/claude_runner.py", "wask/prompts.py", "wask/categories.py", "wask/local_mcp.py", "wask/wiki_mcp.py",
                 "wask/executors/claude_cli.py", "wask/answer_clean.py", "wask/entities.py", "wask/term_yeonque.py", "wask/autolink.py",
                 "wask/progress.py", "wask/localdb.py", "wask/wowdb.py", "wask/attribution.py"}


# EPOCH_SERVICE_NAMES 의 함수가 참조하지만 저장되는 답을 바꾸지 않는 service.py 이름과 이유
SERVICE_REF_NOT_MATERIAL = {
    "AskService._say": "로그·대시보드 알림",
    "AskService._note_slot_errors": "슬롯 쓰기 실패 집계·로그",
    "AskService._ground": "근거 검증(관찰 모드): 답·신뢰도를 바꾸지 않는다",
    "AskService._slot_refs": "슬롯 쓰기 직전 사본(저장본 아님, 적중 때 다시 실행)",
    "summary": "대시보드 요약",
    "stall_source": "도구 호출 수 집계·멈춤 표시 라벨",
    "DeepProgress._mark": "진행 레코드 쓰기",
    "WINDOW_MULTI": "슬롯 윈도우 크기",
}

# .py 가 있어도 분류하지 않는 하위 폴더: 개발·평가 도구(답 경로가 import 하지 않는다. import 하면 폐포 시험이 잡는다)
DEV_DIRS = {"bench", "dashboard", "eval_grounding", "testdata"}   # testdata: 가짜 CLI·모의 서버(시험 자료)


def package_modules(root: Path = HERE) -> set:
    """하네스 패키지의 시험이 아닌 .py 파일(최상위, executors/, 그 밖의 하위 폴더). DEV_DIRS 아래는 뺀다.
    하위 폴더는 `폴더/…/이름.py` 로 돌려주므로 분류 시험이 모르는 하위 패키지를 놓치지 않는다."""
    out = set()
    for p in root.rglob("*.py"):
        rel = p.relative_to(root)
        if p.name.startswith("test_") or "__pycache__" in rel.parts or (len(rel.parts) > 1 and rel.parts[0] in DEV_DIRS):
            continue
        out.add(rel.as_posix())
    return out


def package_data_files(root: Path = HERE) -> set:
    """`wask/` 아래 `.py` 와 설명 문서(`.md`)가 아닌 파일(데이터). 읽는 쪽 모듈과 같은 폴더에 있어 바이트가 답에 영향을 줄 수 있다."""
    return {p.relative_to(root).as_posix() for p in (root / "wask").rglob("*")
            if p.is_file() and p.suffix not in (".py", ".pyc", ".md") and "__pycache__" not in p.parts}


def local_imports(rel: str, mods: set) -> set:
    """파일 하나가 정적으로 import 하는 패키지 모듈(함수 안 import, 상대 import 포함). 동적 import 는 보지 않는다."""
    tree = ast.parse((HERE / rel).read_text(encoding="utf-8"))
    out = set()

    def add(dotted: str):
        parts = dotted.split(".")
        for i in range(1, len(parts) + 1):           # 점으로 이은 이름의 앞부분마다: 패키지 표시(__init__.py)와 모듈 파일
            d = "/".join(parts[:i])
            if f"{d}/__init__.py" in mods:
                out.add(f"{d}/__init__.py")
            if f"{d}.py" in mods or (HERE / f"{d}.py").is_file():   # DEV_DIRS 아래 모듈도 경로로 돌려준다(재료 목록에 없으면 실패)
                out.add(f"{d}.py")

    in_exec = rel.startswith("wask/executors/")
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            for a in n.names:
                add(a.name)
        elif isinstance(n, ast.ImportFrom):
            base = n.module or ""
            if n.level == 1 and in_exec:
                base = "wask.executors" + (f".{base}" if base else "")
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

    def test_every_data_file_is_classified_once(self):
        """`wask/` 아래 데이터 파일(`wowdb_tools.json` 등)도 재료 목록이나 제외 목록(이유와 함께)에 있어야 한다."""
        listed = set(sv.EPOCH_FILES) | set(sv.EPOCH_EXCLUDED)
        self.assertEqual(package_data_files() - listed, set(), "재료 목록에도 제외 목록에도 없는 데이터 파일")
        self.assertIn("wask/wowdb_tools.json", set(sv.EPOCH_FILES))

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

    def test_service_imports_are_classified(self):
        """service.py 가 직접 import 하는 패키지 모듈은 재료 목록이나 제외 목록에 있어야 한다(service.py 자체는 제외 목록)."""
        mods = package_modules()
        imp = local_imports("wask/service.py", mods) - {"wask/service.py"}
        self.assertEqual(imp - set(sv.EPOCH_FILES) - set(sv.EPOCH_EXCLUDED), set())
        self.assertIn("wask/service.py", sv.EPOCH_EXCLUDED)

    def test_unknown_subpackage_is_not_classified(self):
        """모르는 하위 폴더의 .py 는 분류 대상에 잡힌다(분류 시험이 실패하게)."""
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "zzpkg").mkdir()
            (root / "zzpkg" / "post.py").write_text("X = 1\n", encoding="utf-8")
            (root / "bench").mkdir()
            (root / "bench" / "tool.py").write_text("X = 1\n", encoding="utf-8")
            (root / "top.py").write_text("X = 1\n", encoding="utf-8")
            self.assertEqual(package_modules(root), {"zzpkg/post.py", "top.py"})

    def test_import_scanner_sees_function_level_and_package_imports(self):
        """누락 시험이 쓰는 스캐너 자체의 확인(함수 안 import, executors 하위 모듈)."""
        mods = package_modules()
        self.assertIn("wask/executors/claude_cli.py", local_imports("wask/claude_runner.py", mods))
        self.assertIn("wask/prefetch.py", local_imports("wask/claude_runner.py", mods))          # 함수 안 import
        self.assertIn("wask/zone_xp.py", local_imports("wask/local_mcp.py", mods))
        self.assertIn("wask/executors/base.py", local_imports("wask/executors/claude_cli.py", mods))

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

    def test_service_names_exist(self):
        """EPOCH_SERVICE_NAMES 의 모든 이름이 service.py 에 있다(이름이 바뀌면 실패)."""
        parts = sv.service_name_sources((HERE / "wask" / "service.py").read_text(encoding="utf-8"))
        self.assertEqual([n for n, v in parts.items() if not v], [])
        self.assertEqual(len(set(sv.EPOCH_SERVICE_NAMES)), len(sv.EPOCH_SERVICE_NAMES))
        for n in ("AskService._finalize", "AskService._apply_local", "AskService._attribute", "AskService._on_lines",
                  "AskService._keep_quest_ids", "strip_ko", "_drop_empty_parens"):
            self.assertIn(n, sv.EPOCH_SERVICE_NAMES)

    def test_service_names_close_over_their_references(self):
        """목록 함수가 참조하는 service.py 의 최상위 상수·함수와 같은 클래스의 메서드는 목록에 있거나, 답에 영향이 없다는
        이유와 함께 SERVICE_REF_NOT_MATERIAL 에 있어야 한다. 목록 함수가 쓰는 import 모듈(패키지 모듈)은 EPOCH_FILES 에 있어야 한다."""
        tree = ast.parse((HERE / "wask" / "service.py").read_text(encoding="utf-8"))
        top, methods, imported = set(), {}, {}
        for n in tree.body:
            if isinstance(n, (ast.Assign, ast.AnnAssign)):
                for tg in (n.targets if isinstance(n, ast.Assign) else [n.target]):
                    if isinstance(tg, ast.Name):
                        top.add(tg.id)
            elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                top.add(n.name)
            elif isinstance(n, ast.ClassDef):
                for sub in n.body:
                    if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        methods[f"{n.name}.{sub.name}"] = sub
        for n in ast.walk(tree):                      # 이름 → 패키지 모듈 파일(표준 라이브러리는 빠진다)
            if isinstance(n, ast.Import):
                for a in n.names:
                    imported[a.asname or a.name.split(".")[0]] = a.name.replace(".", "/") + ".py"
            elif isinstance(n, ast.ImportFrom) and n.module and n.level == 0:
                for a in n.names:
                    imported[a.asname or a.name] = n.module.replace(".", "/") + ".py"
        imported = {k: v for k, v in imported.items() if (HERE / v).is_file()}
        nodes = {n.name: n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
        nodes.update(methods)
        missing, mods = set(), set()
        for name in sv.EPOCH_SERVICE_NAMES:
            node = nodes.get(name)
            if node is None:
                continue                              # 상수
            cls = name.split(".")[0] if "." in name else None
            for x in ast.walk(node):
                if isinstance(x, ast.Name):
                    if x.id in top and x.id not in sv.EPOCH_SERVICE_NAMES:
                        missing.add(x.id)
                    if x.id in imported:
                        mods.add(imported[x.id])
                elif cls and isinstance(x, ast.Attribute) and isinstance(x.value, ast.Name) and x.value.id == "self":
                    m = f"{cls}.{x.attr}"
                    if m in methods and m not in sv.EPOCH_SERVICE_NAMES:
                        missing.add(m)
        self.assertEqual(missing - set(SERVICE_REF_NOT_MATERIAL), set(), "목록 함수가 참조하는데 목록에 없는 이름")
        self.assertEqual(set(SERVICE_REF_NOT_MATERIAL) - missing, set(), "더 이상 참조하지 않는 예외는 지운다")
        self.assertIn("wask/progress.py", mods)            # facts_from_tool_result 처럼 from-import 한 이름도 잡는다
        self.assertEqual(mods - set(sv.EPOCH_FILES), set(), "목록 함수가 쓰는 모듈이 재료 목록에 없다")

    def _service_copy_epoch(self, d: Path, edit=None) -> str:
        src = d / "src"
        src.mkdir(exist_ok=True)
        text = (HERE / "wask" / "service.py").read_text(encoding="utf-8")
        if edit:
            text = edit(text)
        (src / "wask").mkdir(exist_ok=True)
        (src / "wask" / "service.py").write_text(text, encoding="utf-8")
        return sv.compute_cache_epoch(d, None, src_dir=src)

    def test_service_postprocess_body_changes_the_epoch(self):
        """목록의 후처리 함수 본문을 바꾸면 지문이 바뀐다(임시 사본)."""
        anchors = {
            "AskService._apply_local": '"""빈 값만 채운다.',
            "AskService._finalize": '"""이름 토큰을 wowdb로 병렬 해석',
            "strip_ko": '"""계약 15.3: koKR 이 아니면',
            "DeepProgress._add_facts": "    def _add_facts(self, new) -> bool:\n",
        }
        with tempfile.TemporaryDirectory() as d:
            base = self._service_copy_epoch(Path(d))
            self.assertEqual(base, self._service_copy_epoch(Path(d)))
            for name, anchor in anchors.items():
                def edit(t, a=anchor):
                    self.assertEqual(t.count(a), 1, a)
                    return t.replace(a, a + "  # 변경" if a.endswith("\n") is False else a + "        _x = 1\n")
                self.assertNotEqual(base, self._service_copy_epoch(Path(d), edit), f"{name} 본문을 바꿔도 지문이 그대로")

    def test_service_other_code_does_not_change_the_epoch(self):
        """목록 밖 함수(대시보드 상태, 슬롯 출력 보강)만 바뀌면 지문이 그대로다."""
        with tempfile.TemporaryDirectory() as d:
            base = self._service_copy_epoch(Path(d))
            for anchor in ('"""슬롯에 쓰기 직전 마지막 보강', "def apply_locale(res: dict, locale: str"):
                def edit(t, a=anchor):
                    self.assertEqual(t.count(a), 1, a)
                    return t.replace(a, a + "  # 변경" if a.startswith('"""') else "# 변경\n" + a)
                self.assertEqual(base, self._service_copy_epoch(Path(d), edit), anchor)

    def test_schema_bump_changes_the_epoch(self):
        """CACHE_SCHEMA 를 올리면 같은 재료라도 지문이 달라진다(서명이 바뀌는 릴리스에서 이전 지문의 항목이 한 번 전부 무효)."""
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
