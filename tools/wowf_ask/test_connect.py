"""연결 계층 코어(docs/36e B1): Route 매니페스트, 모델 카탈로그, Policy Gate 표, selection 검증, 설정 저장소 확장, 런타임 스냅샷.

python -X utf8 -m unittest test_connect   (tools/wowf_ask 폴더에서. 게임·claude 실행 없음, 로그인 시도 없음)"""
import os as _os_agy
_os_agy.environ.setdefault("WASK_ENABLE_AGY", "1")   # agy 경로는 기본 꺼짐(routes.OPT_IN). 시험은 켠 상태에서 돈다
import inspect
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import wask.claude_runner as cr  # noqa: E402
import wask.service as sv  # noqa: E402
import wask.connect.spawn  # noqa: E402,F401  (모듈 안에서 subprocess.Popen 을 가드 함수로 바꾸기 전에 jobobj 가 진짜 Popen 을 상속하도록 먼저 불러 둔다)
from wask.connect import errors, gate, model_directory, model_tiers, models, notices, routes, selection  # noqa: E402
from wask.connect.errors import ConnectError  # noqa: E402
from wask.connect.runtime import ConnectRuntime, RunDefaults  # noqa: E402
from wask.connect.status import BaseAuth, RouteStatus, StatusCache  # noqa: E402
from wask.settings_store import Invalid, RevConflict, SettingsStore, defaults  # noqa: E402

# 서비스가 쓰던 claude.cli ask 클로저의 매개변수(이름·기본값·순서). 모든 Route 의 ask 함수가 이것과 같아야 서비스의 _accepts 검사가 같다
ASK_PARAMS = ("(q, on_event=None, state_mcp=None, game_mcp=None, tier='deep', proc_holder=None, timeout=None, "
              "local_mcp=None, wowdb=True, wiki_mcp=None, evidence=None, on_lines=None)")


def acked_doc(*pairs):
    ack = {}
    for group, key in pairs:
        ack.setdefault(group, {})[key] = {"version": notices.current(group, key)["version"], "at": 1}
    return {"ack": ack}


def store(tmp, **kw):
    return SettingsStore(Path(tmp) / "settings.json", validators={"selection": selection.normalize}, **kw)


class GuardRunner:
    """claude_runner 대역의 기본값: 실제 실행까지 가면 바로 실패한다(시험이 벤더 CLI 를 띄우지 않게)."""
    MODEL = cr.MODEL

    def ask(self, query, *, model="haiku", budget=None, timeout=180, runner=None, on_event=None, popen=None, state_mcp=None,
            game_mcp=None, tier="deep", proc_holder=None, local_mcp=None, wowdb=True, max_turns=-1, wiki_mcp=None,
            prefetch=True, on_lines=None, stall_limits=None, evidence=None, executor=None):
        raise AssertionError("시험이 claude_runner.ask 까지 갔다(실제 실행 금지)")


def runtime(st=None, **kw):
    kw.setdefault("cache_route", sv.cache_route)
    kw.setdefault("environ", {})
    kw.setdefault("runner", GuardRunner())
    kw.setdefault("model_dir", model_directory.ModelDirectory(None))        # 목록 조회 없음(시험이 벤더 CLI 를 띄우지 않게)
    return ConnectRuntime(st, None, **kw)


# ---------------------------------------------------------------- 벤더 CLI 실행 가드(파일 전체)
import contextlib  # noqa: E402
import os  # noqa: E402
import subprocess  # noqa: E402

VENDOR_CLIS = ("claude", "codex", "agy", "gemini")
SPAWNED: list = []
_REAL_POPEN = subprocess.Popen
_SAVED_PATH = None


def _guarded_popen(args, *a, **k):
    argv = [args] if isinstance(args, (str, bytes)) else list(args or [])
    exe = Path(str(argv[0] if argv else "")).name.lower()
    if Path(exe).stem in VENDOR_CLIS:
        SPAWNED.append(exe)
        raise AssertionError(f"시험이 벤더 CLI 를 실행하려 했다: {exe}")
    return _REAL_POPEN(args, *a, **k)


def install_spawn_guard():
    """subprocess.Popen 을 감싸 claude·codex·agy·gemini 실행을 막고 기록한다. PATH 는 빈 임시 폴더."""
    global _SAVED_PATH
    _SAVED_PATH = os.environ.get("PATH")
    os.environ["PATH"] = tempfile.mkdtemp(prefix="wowf_connect_nopath_")
    subprocess.Popen = _guarded_popen


def remove_spawn_guard():
    subprocess.Popen = _REAL_POPEN
    if _SAVED_PATH is not None:
        os.environ["PATH"] = _SAVED_PATH


def setUpModule():
    unittest.addModuleCleanup(remove_spawn_guard)       # 중간에 실패해도 Popen·PATH 를 되돌린다
    install_spawn_guard()


def tearDownModule():
    assert not SPAWNED, f"벤더 CLI 실행 시도: {SPAWNED}"


OAUTH_LIST = json.dumps({"data": [
    {"type": "model", "id": "claude-opus-5-1", "display_name": "Opus 5.1", "created_at": "2026-10-01T00:00:00Z"},
    {"type": "model", "id": "claude-haiku-5-5", "display_name": "Haiku 5.5", "created_at": "2026-11-01T00:00:00Z"},
    {"type": "model", "id": "claude-sonnet-5-5", "display_name": "Sonnet 5.5", "created_at": "2026-11-01T00:00:00Z"}]})


def oauth_dir(text=OAUTH_LIST):
    """claude.oauth 의 모델 목록을 가짜 조회기가 주는 ModelDirectory(백그라운드 갱신은 그 자리에서 실행한다). id 는 시험의 표본이다."""
    d = model_directory.ModelDirectory(lambda rid, args: text if rid == "claude.oauth" else None, spawn_thread=lambda f: f())
    d.refresh("claude.oauth")                                   # 첫 질의부터 풀리게 미리 받아 둔다
    return d


@contextlib.contextmanager
def route_listed(route_id="claude.oauth"):
    """매니페스트에서 숨긴 Route(`listed=False`)를 잠시 목록에 올린다."""
    import dataclasses
    old, old_routes = routes.BY_ID[route_id], routes.ROUTES
    new = dataclasses.replace(old, listed=True)
    routes.BY_ID[route_id] = new
    routes.ROUTES = tuple(new if r.id == route_id else r for r in old_routes)
    try:
        yield
    finally:
        routes.BY_ID[route_id], routes.ROUTES = old, old_routes


@contextlib.contextmanager
def adapter_present(route_id="claude.oauth"):
    """어댑터가 붙은 빌드를 흉내 낸다(routes.ADAPTERS 한 값을 뒤집고, 숨긴 Route 는 목록에 올린다)."""
    old = routes.ADAPTERS.get(route_id)
    routes.ADAPTERS[route_id] = True
    try:
        with route_listed(route_id):
            yield
    finally:
        routes.ADAPTERS[route_id] = old


@contextlib.contextmanager
def manifest_not_selectable(route_id):
    """매니페스트의 selectable 을 잠시 False 로(현재 매니페스트에는 그런 Route 가 없다)."""
    import dataclasses
    old, old_routes = routes.BY_ID[route_id], routes.ROUTES
    new = dataclasses.replace(old, selectable=False)
    routes.BY_ID[route_id] = new
    routes.ROUTES = tuple(new if r.id == route_id else r for r in old_routes)
    try:
        yield
    finally:
        routes.BY_ID[route_id], routes.ROUTES = old, old_routes


class ManifestTest(unittest.TestCase):
    def test_routes_in_instruction_order(self):
        self.assertEqual([r.id for r in routes.ROUTES], ["claude.oauth", "claude.cli", "gemini.agy", "codex.cli", "openai.siwc"])
        for r in routes.ROUTES:
            self.assertRegex(r.id, routes.ROUTE_ID_RE)
            self.assertIn(r.settings_provider, ("claude", "codex", "gemini"))
            self.assertTrue(models.models_for(r.id))
            self.assertEqual(sum(m.default for m in models.models_for(r.id)), 1)

    def test_route_labels_use_the_product_name_antigravity(self):
        self.assertEqual(routes.get("gemini.agy").label, "Gemini · Antigravity")          # 화면 표기는 전체 이름, 경로 id·실행 파일 이름은 그대로
        for r in routes.ROUTES:
            self.assertNotRegex(r.label, r"(?i)agy")

    def test_claude_cli_cache_id_is_the_executor_route_id(self):
        from wask.executors.claude_cli import ClaudeCliExecutor
        self.assertEqual(routes.get("claude.cli").cache_id, ClaudeCliExecutor.route_id)
        self.assertNotIn("claude.cli", routes.ROUTE_SIG_FILES)

    def test_manifest_allows_every_route_and_no_paid_gate_switch_exists(self):
        """선택 가능 여부는 매니페스트·어댑터·차단 스위치·연동 상태로만 정한다. 유료 관문 기록·개발 스위치·확인 전 배지는 없다."""
        for r in routes.ROUTES:
            self.assertTrue(routes.selectable(r), r.id)
        for name in ("GATE", "DEV_UNGATED_ENV", "BADGE_UNVERIFIED", "gate_passed", "gate_recorded"):
            self.assertFalse(hasattr(routes, name), name)
        self.assertEqual(routes.badges(routes.get("codex.cli"), False), [])
        self.assertEqual(routes.badges(routes.get("gemini.agy"), True), [routes.BADGE_ACTIVE])
        self.assertEqual(routes.badges(routes.get("claude.oauth"), False), [routes.BADGE_EXPERIMENTAL])
        self.assertEqual(routes.badges(routes.get("claude.cli"), True), [routes.BADGE_RECOMMENDED, routes.BADGE_ACTIVE])

    def test_linked_states(self):
        self.assertEqual(routes.LINKED_STATES, frozenset({"logged_in", "expiring", "rate_limited"}))
        for st in ("logged_in", "expiring", "rate_limited"):
            self.assertTrue(routes.linked(st), st)
        for st in ("expired", "logged_out", "logging_in", "unknown", "not_installed", "version_unsupported", "policy_blocked", "unavailable", None):
            self.assertFalse(routes.linked(st), st)

    def test_impl_strings_point_at_existing_classes(self):
        import importlib
        for r in routes.ROUTES:
            for spec in (r.auth_impl, r.executor_impl):
                mod, _, name = spec.partition(":")
                self.assertTrue(hasattr(importlib.import_module(mod), name), spec)

    def test_sig_files_exist(self):
        for names in routes.ROUTE_SIG_FILES.values():
            for n in names:
                self.assertTrue((HERE / n).is_file(), n)
                self.assertIn(n, sv.EPOCH_EXCLUDED)
                self.assertNotIn(n, sv.EPOCH_FILES)


class GateTableTest(unittest.TestCase):
    """docs/36e 2.4 의 시점별 표."""

    def test_select(self):
        risk = acked_doc(("notice", "claude.oauth"))
        rows = [
            ("claude.cli", "default", {}, frozenset(), (True, None)),
            ("claude.cli", "light", {}, frozenset(), (True, None)),
            ("claude.cli", "haiku", {}, frozenset(), (False, "invalid")),               # 예전 별칭은 selection.apply 가 단계로 옮긴 뒤에 온다
            ("claude.cli", "gpt", {}, frozenset(), (False, "invalid")),
            ("claude.cli", None, {}, frozenset(), (False, "invalid")),
            ("nope.route", "light", {}, frozenset(), (False, "invalid")),
            ("claude.cli", "light", {}, frozenset({"claude.cli"}), (False, "policy_blocked")),
            ("claude.oauth", "light", {}, frozenset(), (False, "notice_required")),
            ("claude.oauth", "light", risk, frozenset(), (True, None)),
            ("claude.oauth", "claude-haiku-5-5", risk, frozenset(), (False, "invalid")),      # 모델 id 는 선택지가 아니다(단계만)
            ("claude.oauth", "haiku", risk, frozenset(), (False, "invalid")),
            ("codex.cli", "default", acked_doc(("transfer", "openai")), frozenset(), (True, None)),
            ("codex.cli", "default", {}, frozenset(), (False, "notice_required")),
            ("gemini.agy", "high", {}, frozenset(), (False, "notice_required")),
            ("gemini.agy", "high", acked_doc(("transfer", "google")), frozenset(), (True, None)),
        ]
        for rid, m, doc, dis, want in rows:
            with self.subTest(route=rid, model=m):
                g = gate.check_select(rid, m, doc, dis)
                self.assertEqual((g.passed, g.reason), want)
        g = gate.check_select("claude.oauth", "light", {"ack": {"notice": {"claude.oauth": {"version": "old"}}}})
        self.assertEqual((g.reason, g.detail["group"], g.detail["version"]), ("notice_required", "notice", "36e-risk-1"))

    def test_select_refuses_manifest_not_selectable_route(self):
        with manifest_not_selectable("codex.cli"):
            self.assertEqual(gate.check_select("codex.cli", "default", acked_doc(("transfer", "openai"))).reason, "not_eligible")

    def test_login(self):
        self.assertEqual(gate.check_login("claude.oauth", {}).reason, "notice_required")
        self.assertTrue(gate.check_login("claude.oauth", acked_doc(("notice", "claude.oauth"))).passed)
        self.assertTrue(gate.check_login("codex.cli", {}).passed)                     # 로그인은 전송 고지와 무관(4.4)
        self.assertEqual(gate.check_login("claude.cli", {}, frozenset({"claude.cli"})).reason, "policy_blocked")
        self.assertEqual(gate.check_login("claude.cli", {}, status=RouteStatus("not_installed")).reason, "not_installed")
        self.assertEqual(gate.check_login("claude.cli", {}, status=RouteStatus("version_unsupported")).reason, "version_unsupported")

    def test_infer(self):
        rows = [(RouteStatus("unknown"), None), (RouteStatus("expiring"), None), (RouteStatus("logging_in"), None),
                (RouteStatus("logged_in"), None), (RouteStatus("not_installed"), "cli_missing"),
                (RouteStatus("version_unsupported"), "cli_version_unsupported"), (RouteStatus("logged_out"), "auth_required"),
                (RouteStatus("expired"), "auth_required"), (RouteStatus("policy_blocked"), "policy_blocked")]
        for st, want in rows:
            with self.subTest(state=st.state):
                self.assertEqual(gate.check_infer("claude.cli", {}, status=st).reason, want)
        self.assertEqual(gate.check_infer("claude.cli", {}, frozenset({"claude.cli"})).reason, "policy_blocked")
        self.assertEqual(gate.check_infer("claude.oauth", {}).reason, "policy_blocked")         # 고지 확인 없음
        self.assertTrue(gate.check_infer("codex.cli", acked_doc(("transfer", "openai"))).passed)  # 전송 고지를 확인했으면 추론 전 통과

    def test_disabled_sources(self):
        self.assertEqual(gate.disabled_routes({"routes": {"disabled": ["claude.oauth", 3]}}, {"WASK_DISABLE_ROUTES": " codex.cli ,"}),
                         frozenset({"claude.oauth", "codex.cli"}))
        self.assertEqual(gate.disabled_routes(None, {}), frozenset())


class ErrorsTest(unittest.TestCase):
    def test_classify_and_salvage_skip(self):
        self.assertEqual(errors.classify({"ok": False, "error": "claude CLI not found"}), "cli_missing")
        self.assertIsNone(errors.classify({"ok": False, "error": "exit 1: x"}))
        self.assertIsNone(errors.classify({"ok": True, "error_kind": "auth_required"}))
        self.assertEqual(errors.classify({"ok": False, "error_kind": "rate_limited"}), "rate_limited")
        self.assertEqual(errors.SALVAGE_SKIP, {"auth_required", "rate_limited", "overloaded", "policy_blocked", "cli_missing",
                                               "cli_version_unsupported", "adapter_missing", "cli_unsupported_install", "isolation_violation",
                                               "model_unresolved"})
        self.assertTrue(errors.skip_salvage({"error_kind": "auth_required"}))
        self.assertFalse(errors.skip_salvage({"error_kind": "stalled"}))


class SelectionAndStoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="wowf_connect_")

    def test_normalize(self):
        self.assertEqual(selection.normalize({"route": None, "models": {}}), {"route": None, "models": {}})
        self.assertEqual(selection.normalize({"route": "claude.cli", "models": {"claude.cli": "high", "codex.cli": "default"}}),
                         {"route": "claude.cli", "models": {"claude.cli": "high", "codex.cli": "default"}})
        for bad in ([], {"route": "x.y"}, {"route": "claude.cli", "models": {"claude.cli": "gpt"}}, {"route": None, "extra": 1},
                    {"route": None, "models": {"claude.cli": None}}, {"route": None, "models": []},
                    {"route": None, "models": {"claude.cli": "opus"}}, {"route": None, "models": {"codex.cli": None}}):      # 쓰기 경로는 단계 id 만
            with self.subTest(bad=bad), self.assertRaises(selection.SelectionInvalid):
                selection.normalize(bad)
        self.assertEqual(selection.lenient({"route": "gone.route", "models": {"claude.cli": "high", "gone.route": "x"}}),
                         {"route": None, "models": {"claude.cli": "high"}})

    def test_defaults_have_selection_and_put_cannot_change_it(self):
        s = store(self.tmp)
        self.assertEqual(s.snapshot()["selection"], {"route": None, "models": {}})
        self.assertEqual(defaults()["selection"], {"route": None, "models": {}})
        with self.assertRaises(Invalid) as cm:
            s.put({"rev": 0, "selection": {"route": "claude.cli", "models": {}}})
        self.assertEqual((cm.exception.field, cm.exception.reason), ("selection", "read_only"))
        doc, _ = s.put({"rev": 0, "selection": {"route": None, "models": {}}})     # 같은 값은 받는다
        self.assertEqual(doc["rev"], 1)

    def test_update_and_rev(self):
        s = store(self.tmp)
        doc, changed = s.update(0, {"selection": {"route": "claude.cli", "models": {"claude.cli": "medium"}},
                                    "default_provider": "claude"})
        self.assertEqual((doc["rev"], doc["selection"]["route"], sorted(changed)), (1, "claude.cli", ["selection.models", "selection.route"]))
        with self.assertRaises(RevConflict):
            s.update(0, {"selection": {"route": None, "models": {}}})
        with self.assertRaises(Invalid):
            s.update(1, {"selection": {"route": "x.y", "models": {}}})
        with self.assertRaises(Invalid):
            s.update(1, {"tiers": {}})
        self.assertEqual(store(self.tmp).snapshot()["selection"], {"route": "claude.cli", "models": {"claude.cli": "medium"}})
        bare = SettingsStore(Path(self.tmp) / "settings.json")            # 검증기 없는 저장소도 같은 파일을 버리지 않는다
        self.assertEqual(bare.snapshot()["selection"]["route"], "claude.cli")
        self.assertIsNone(bare.bad_moved)
        with self.assertRaises(Invalid):
            bare.update(1, {"selection": {"route": None, "models": {}}})

    def test_bad_selection_shape_in_file_resets_only_that_key(self):
        p = Path(self.tmp) / "settings.json"
        p.write_text(json.dumps({**defaults(), "rev": 3, "selection": {"route": 5}}), encoding="utf-8")
        s = store(self.tmp)
        self.assertEqual((s.rev, s.snapshot()["selection"], s.bad_moved), (3, {"route": None, "models": {}}, None))

    def test_read_only_store_refuses_update_and_ack(self):
        from wask.settings_store import SaveFailed
        s = store(self.tmp)
        s.read_only = True                                   # 깨진 파일을 옮기지 못한 저장소(P5a)
        with self.assertRaises(SaveFailed):
            s.update(0, {"selection": {"route": "claude.cli", "models": {}}})
        with self.assertRaises(SaveFailed):
            s.set_ack("notice", "claude.oauth", "36e-risk-1")
        self.assertEqual(s.rev, 0)

    def test_set_ack(self):
        s = store(self.tmp, clock=lambda: 1234)
        doc = s.set_ack("notice", "claude.oauth", "36e-risk-1")
        self.assertEqual((doc["rev"], doc["ack"]), (1, {"notice": {"claude.oauth": {"version": "36e-risk-1", "at": 1234}}}))
        for g, k, v in (("other", "x", "1"), ("notice", "Bad", "1"), ("notice", "a.b.c", "1"), ("transfer", "openai", "a b")):
            with self.subTest(g=g, k=k, v=v), self.assertRaises(Invalid):
                s.set_ack(g, k, v)
        with self.assertRaises(Invalid):
            s.put({"rev": 1, "ack": {}})                                          # put 으로는 여전히 못 바꾼다


class RuntimeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="wowf_connect_rt_")

    def test_no_selection_is_claude_cli_with_service_model(self):
        rt = runtime(store(self.tmp), defaults=RunDefaults(model=cr.MODEL))
        r = rt.snapshot()
        self.assertEqual((r.route.id, r.model, r.cache_route), ("claude.cli", "haiku", "claude_cli|haiku"))
        self.assertTrue(r.gate.passed)
        self.assertEqual(runtime(None, defaults=RunDefaults(model="sonnet")).snapshot().cache_route, "claude_cli|sonnet")

    def test_selection_model_wins_over_service_model(self):
        st = store(self.tmp)
        rt = runtime(st, defaults=RunDefaults(model="sonnet"))
        rt.select("claude.cli", "opus", 0)
        self.assertEqual(rt.snapshot().cache_route, "claude_cli|opus")
        rt.select("claude.cli", None, 1)                                          # 모델 없이 고르면 기억된 모델
        self.assertEqual(rt.snapshot().model, "opus")

    def test_ask_functions_share_the_closure_signature(self):
        rt = runtime(store(self.tmp))
        for rid in ("claude.cli", "claude.oauth", "codex.cli", "gemini.agy"):
            with self.subTest(route=rid):
                fn = rt.resolve(rid).ask_fn
                self.assertEqual(str(inspect.signature(fn)), ASK_PARAMS)

    def test_new_routes_cache_id_has_adapter_hash(self):
        rt = runtime(store(self.tmp))
        self.assertRegex(rt.resolve("codex.cli").cache_route, r"^codex_cli\.[0-9a-f]{8}\|~default$")
        rt = runtime(store(self.tmp), model_dir=oauth_dir())
        with adapter_present():
            self.assertRegex(rt.resolve("claude.oauth", "high").cache_route, r"^claude_oauth\.[0-9a-f]{8}\|claude-opus-5-1$")

    def test_inference_gate_refuses_without_running(self):
        rt = runtime(store(self.tmp))
        with adapter_present():
            r = rt.resolve("claude.oauth")                                        # 위험 고지 확인 없음
        self.assertFalse(r.gate.passed)
        self.assertEqual(r.ask_fn({"q": 1}), {"ok": False, "error": "policy_blocked", "error_kind": "policy_blocked"})
        rt.status.set("claude.cli", RouteStatus("logged_out", checked_at=1e18))
        self.assertEqual(rt.resolve("claude.cli").ask_fn({})["error_kind"], "auth_required")

    def test_resolve_rejects_unknown_route_and_model(self):
        rt = runtime(store(self.tmp))
        with self.assertRaises(ConnectError) as cm:
            rt.resolve("nope.route")
        self.assertEqual(cm.exception.code, "unknown_route")
        with self.assertRaises(ConnectError) as cm:
            rt.resolve("claude.cli", "gpt-9")
        self.assertEqual(cm.exception.code, "invalid")

    def test_stub_executor_route_is_unsupported_not_fallback(self):
        st = store(self.tmp)
        st.set_ack("transfer", "openai", notices.current("transfer", "openai")["version"])
        rt = runtime(st)
        rt._auth["codex.cli"] = BaseAuth(rt.ctx)      # 프로세스 생성 래퍼가 없는 공급자: 실행기를 만들 수 없는 경로
        res = rt.resolve("codex.cli").ask_fn({"intent": "ask"}, on_event=lambda _e: None)
        self.assertEqual((res["ok"], res["error_kind"]), (False, "unsupported_capability"))

    def test_fake_mode_signature(self):
        fake = sv.make_fake_ask(0)
        rt = runtime(store(self.tmp), fake_ask=fake, defaults=RunDefaults(model=cr.MODEL))
        r = rt.snapshot()
        self.assertEqual((r.cache_route, r.ask_fn), (f"{sv.FAKE_ROUTE_ID}|haiku", fake))

    def test_setup_reason_order(self):
        with adapter_present():
            self._setup_reason_order()

    def _setup_reason_order(self):
        st = store(self.tmp)
        rt = runtime(st, model_dir=oauth_dir())
        v = rt.providers_view()
        self.assertEqual((v["ready"], v["setup"]), (False, {"needed": True, "reason": "no_selection"}))
        self.assertEqual([x["id"] for x in v["routes"]], [r.id for r in routes.listed_routes()])
        st.set_ack("notice", "claude.oauth", "36e-risk-1")
        rt.select("claude.oauth", None, 1)
        st.set_ack("notice", "claude.oauth", "old")                       # 문안 버전이 바뀐 것과 같다
        self.assertEqual(rt.providers_view()["setup"]["reason"], "notice_required")
        st.set_ack("notice", "claude.oauth", "36e-risk-1")
        for state, reason in (("not_installed", "not_installed"), ("logged_out", "logged_out"), ("expired", "expired"),
                              ("unknown", None), ("expiring", None), ("logged_in", None)):
            rt.status.set("claude.oauth", RouteStatus(state, checked_at=1e18))
            with self.subTest(state=state):
                v = rt.providers_view()
                self.assertEqual((v["setup"]["reason"], v["ready"]), (reason, reason is None))
                self.assertEqual(rt.state_summary(), {"route": "claude.oauth", "ready": reason is None, "reason": reason, "rev": rt.settings.snapshot()["rev"]})

    def test_view_has_no_secret_shaped_fields(self):
        v = runtime(store(self.tmp)).providers_view()
        text = json.dumps(v, ensure_ascii=False)
        for word in ("token", "email", "secret", "password", "api_key"):
            self.assertNotIn(word, text.lower())


class StatusCacheTest(unittest.TestCase):
    def test_ttl_and_min_interval(self):
        t = [1000.0]
        c = StatusCache(clock=lambda: t[0])

        class A(BaseAuth):
            n = 0

            def status(self):
                A.n += 1
                return RouteStatus("logged_in")
        a = A(None)
        self.assertEqual(c.get("claude.cli").state, "unknown")
        self.assertEqual(c.check("claude.cli", a).state, "logged_in")
        t[0] += 5
        c.check("claude.cli", a)
        self.assertEqual(A.n, 1)                       # 10초 안: 다시 부르지 않는다
        t[0] += 6
        c.check("claude.cli", a)
        self.assertEqual(A.n, 2)
        t[0] += 301
        self.assertEqual(c.get("claude.cli").state, "unknown")     # TTL 지남


# ---------------------------------------------------------------- 서비스 배선(질의별 스냅샷)
import threading  # noqa: E402
import time  # noqa: E402

from test_service import BASE_Q, QC, Env  # noqa: E402


class FakeRunner:
    """claude_runner 대역: ask 의 키워드를 받아 모델을 기록하고 가짜 답을 돌려준다(claude 실행 없음)."""

    def __init__(self, delay=0.0):
        self.fake = sv.make_fake_ask(delay=delay)
        self.models = []
        self.started = threading.Event()

    def ask(self, query, *, model="haiku", budget=None, timeout=180, runner=None, on_event=None, popen=None, state_mcp=None,
            game_mcp=None, tier="deep", proc_holder=None, local_mcp=None, wowdb=True, max_turns=-1, wiki_mcp=None,
            prefetch=True, on_lines=None, stall_limits=None, evidence=None):
        self.models.append(model)
        self.started.set()
        return self.fake(query)


class ServiceRouteTest(unittest.TestCase):
    def setUp(self):
        self.e = Env()
        self.addCleanup(self.e.close)
        self.e.svc.cache_epoch = "E"
        self.st = store(self.e.tmp)
        self.runner = FakeRunner(delay=0.4)
        self.rt = runtime(self.st, defaults=RunDefaults(model=cr.MODEL), runner=self.runner)
        self.e.svc.router = self.rt
        self.n = 0

    def q(self):
        self.n += 1
        self.e.frame("Q", **BASE_Q, qid=f"{QC}-{self.n:03d}", slot=str(1 + 12 * (self.n - 1) % 48))

    def sigs(self):
        return sorted("|".join(v["sig"].split("|")[:2]) for v in self.e.cache.data.values())

    def test_no_selection_signature_is_unchanged(self):
        """수용 기준 (3): 선택 없음 → claude.cli·haiku, 서명은 지금(claude_cli|haiku|…)과 같다."""
        self.q()
        self.e.settle()
        key = next(iter(self.e.cache.data))
        q = cr.validate_query(sv.query_input(BASE_Q))
        from wask.executors.claude_cli import ClaudeCliExecutor
        self.assertEqual(self.e.cache.data[key]["sig"], sv.answer_sig(sv.cache_route(ClaudeCliExecutor.route_id, "haiku"), q))
        self.assertEqual(self.runner.models, ["haiku"])
        self.assertEqual(self.e.svc.state()["connect"], {"route": None, "ready": False, "reason": "no_selection", "rev": 0})

    def test_selection_change_mid_query_keeps_that_querys_signature(self):
        """수용 기준 (4): 접수 뒤 선택이 바뀌어도 그 질의의 조회·저장 서명과 모델은 접수 때 것이다."""
        self.rt.select("claude.cli", "sonnet", 0)
        self.q()
        self.e.svc.poll_once()                                # 접수(스냅샷) → 작업 스레드가 실행 시작
        self.assertTrue(self.runner.started.wait(5))
        self.rt.select("claude.cli", "opus", 1)              # 실행 중에 선택 변경
        self.e.svc.jobs.join()
        self.assertEqual(self.runner.models, ["sonnet"])
        self.assertEqual(self.sigs(), ["claude_cli|sonnet"])
        self.q()                                              # 다음 질의는 새 선택
        self.e.settle()
        self.assertEqual(self.runner.models, ["sonnet", "opus"])
        self.assertEqual(self.sigs(), ["claude_cli|opus"])     # 같은 키, 새 서명으로 다시 저장

    def test_gate_refusal_skips_salvage_and_is_not_cached(self):
        self.rt.status.set("claude.cli", RouteStatus("logged_out", checked_at=time.time()))
        self.q()
        self.e.settle()
        self.assertEqual(self.runner.models, [])               # 실행하지 않았다
        self.assertEqual(self.e.cache.data, {})
        self.assertEqual(self.e.svc.salvage_stats["n"], 0)


class SalvageSkipTest(unittest.TestCase):
    def test_skip_kinds_do_not_call_salvage(self):
        e = Env()
        self.addCleanup(e.close)
        called = []
        svc = e.svc
        svc.ask_fn = lambda q, tier="deep", evidence=None, timeout=None: called.append(tier) or {"ok": True, "lines": ["x"]}
        job = sv.Job("q", "s", cr.validate_query(sv.query_input(BASE_Q)), "k", 1, time.time())
        ev = [{"name": "mcp__wowlocal__x", "body": "{}", "ok": True}]
        for kind in sorted(errors.SALVAGE_SKIP):
            self.assertIsNone(svc._salvage(job, None, {"ok": False, "error_kind": kind, "tool_events": ev}, None))
        self.assertEqual(called, [])
        self.assertIsNotNone(svc._salvage(job, None, {"ok": False, "error": "stalled", "tool_events": ev}, None))
        self.assertEqual(called, ["salvage"])

    def test_an_isolation_violation_is_never_salvaged(self):
        """B5·B6 실행기가 격리 위반(허용 밖 도구 이벤트)으로 결과를 버리면 salvage 단발 호출을 하지 않는다(도구 기록이 남아 있어도)."""
        e = Env()
        self.addCleanup(e.close)
        called = []
        e.svc.ask_fn = lambda q, tier="deep", evidence=None, timeout=None: called.append(tier) or {"ok": True, "lines": ["x"]}
        job = sv.Job("q", "s", cr.validate_query(sv.query_input(BASE_Q)), "k", 1, time.time())
        ev = [{"name": "mcp__wowlocal__x", "body": "{}", "ok": True}]
        self.assertIn(errors.ISOLATION_VIOLATION, errors.SALVAGE_SKIP)
        self.assertTrue(errors.skip_salvage({"ok": False, "error_kind": errors.ISOLATION_VIOLATION}))
        self.assertIsNone(e.svc._salvage(job, None, {"ok": False, "error_kind": errors.ISOLATION_VIOLATION, "tool_events": ev}, None))
        self.assertEqual(called, [])


# ---------------------------------------------------------------- 실행기 주입과 능력 적용(수용 기준 (5))
from wask.executors.base import Capabilities, RunResult  # noqa: E402


class FakeExecutor:
    """웹 도구가 없고 답 조각이 오지 않는 가짜 실행기. 받은 요청을 기록하고 최종 답 하나를 낸다."""
    route_id = "fake_exec"
    caps = Capabilities(owns_tool_loop=False, structured="schema", partial=False, tool_events=True, web="none",
                        hard_isolation=True, cost="tokens")

    def __init__(self):
        self.reqs = []

    def run(self, req, emit, cancel):
        self.reqs.append(req)
        emit({"type": "final", "is_error": False, "subtype": "success", "text": None, "cost_usd": None, "ms": 1, "turns": 1,
              "data": {"lines": ["가짜 실행기 답"], "conf": "mid", "src": "가짜"}})
        return RunResult(end="completed", extras={"timing": {}, "estimate": {"cost_usd": None, "turns": 1, "usage": {}}})


def _no_popen(*a, **k):
    raise AssertionError("주입한 실행기가 있으면 Claude CLI 를 띄우지 않는다")


class ExecutorInjectionTest(unittest.TestCase):
    def test_web_off_and_suffix(self):
        ex = FakeExecutor()
        q = sv.query_input(BASE_Q)
        res = cr.ask(q, executor=ex, popen=_no_popen, runner=_no_popen)          # on_event 없이도 스트리밍 경로
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["lines"], ["가짜 실행기 답"])
        req = ex.reqs[0]
        self.assertFalse(set(req.tools) & {"WebSearch", "WebFetch"})
        self.assertTrue(req.system.endswith(cr.WEB_OFF_PROMPT))
        base = cr.build_request("p", tier="deep")
        self.assertTrue(req.system.startswith(cr.SYSTEM_PROMPT))                 # 앞부분 바이트는 그대로(접두 캐시)
        self.assertEqual(req.system.count(cr.WEB_OFF_PROMPT), 1)
        self.assertIn("WebSearch", base.tools)

    def test_apply_caps(self):
        req = cr.build_request("p", tier="deep")
        same, lim = cr.apply_caps(req, ClaudeCaps, None)
        self.assertEqual((same, lim), (req, None))
        off, lim = cr.apply_caps(req, FakeExecutor.caps, {"model": cr.SALVAGE_MODEL_STALL_S})
        self.assertEqual(lim, {"model": cr.NO_PARTIAL_MODEL_STALL_S})
        self.assertEqual(off.system, req.system + cr.WEB_OFF_PROMPT)

    def test_runtime_injects_executor_for_non_claude_route(self):
        tmp = tempfile.mkdtemp(prefix="wowf_connect_inj_")
        st = store(tmp)
        st.set_ack("transfer", "openai", notices.current("transfer", "openai")["version"])
        rt = runtime(st, runner=cr)
        ex = FakeExecutor()
        seen = []
        rt.build_executor = lambda route, model, proc_holder=None: seen.append((route.id, model)) or ex
        res = rt.resolve("codex.cli").ask_fn(sv.query_input(BASE_Q), tier="deep")
        self.assertTrue(res["ok"], res)
        self.assertEqual(seen, [("codex.cli", None)])
        self.assertIsNone(ex.reqs[0].model)                                       # CLI 기본 모델: 모델을 지정하지 않는다

    def test_default_path_is_the_claude_cli_executor(self):
        """executor 를 주지 않으면 지금처럼 Claude CLI 실행기를 만든다(argv·원시 루프 골든이 같은 경로를 본다)."""
        src = (HERE / "wask" / "claude_runner.py").read_text(encoding="utf-8")
        self.assertIn("if executor is None:\n        executor = _claude_cli.ClaudeCliExecutor(", src)


from wask.executors.claude_cli import ClaudeCliExecutor as _CCE  # noqa: E402
ClaudeCaps = _CCE.caps


# ---------------------------------------------------------------- 어댑터가 없는 빌드(claude.oauth), 활성 선택 Gate, 훅
class AdapterMissingTest(unittest.TestCase):
    """이 빌드에 claude.oauth 어댑터가 없다(routes.ADAPTERS False): 선택·로그인·추론 세 시점 모두 거부, 보기는 unavailable."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="wowf_connect_adapter_")
        self.assertTrue(routes.adapter_missing("claude.oauth"))         # 이 빌드의 기본값
        self.risk = acked_doc(("notice", "claude.oauth"))

    def test_gate_three_points(self):
        un = frozenset({"claude.oauth"})
        self.assertEqual(gate.check_select("claude.oauth", "light", self.risk, frozenset(), un).reason, "adapter_missing")
        self.assertEqual(gate.check_login("claude.oauth", self.risk, unavailable=un).reason, "adapter_missing")
        self.assertEqual(gate.check_infer("claude.oauth", self.risk, unavailable=un).reason, "adapter_missing")
        self.assertTrue(gate.check_select("claude.oauth", "light", self.risk).passed)    # 입력이 없으면 통과(순수 함수)

    def test_runtime_refuses_every_path(self):
        st = store(self.tmp)
        st.set_ack("notice", "claude.oauth", "36e-risk-1")
        rt = runtime(st)
        with self.assertRaises(selection.GateRejected) as cm:
            rt.select("claude.oauth", None, 1)
        self.assertEqual(cm.exception.result.reason, "adapter_missing")
        for call in (lambda: rt.login("claude.oauth"), lambda: rt.check("claude.oauth"), lambda: rt.logout("claude.oauth"),
                     lambda: rt.login_code("claude.oauth", "abcdefgh12", "x"), lambda: rt.login_cancel("claude.oauth", "abcdefgh12")):
            with self.assertRaises(ConnectError) as ce:
                call()
            self.assertEqual((ce.exception.status, ce.exception.code), (409, "adapter_missing"))
        r = rt.resolve("claude.oauth")                                   # playground 의 경로 지정도 막힌다
        self.assertEqual((r.gate.passed, r.gate.reason), (False, "adapter_missing"))
        self.assertEqual(r.ask_fn({})["error_kind"], "adapter_missing")
        self.assertIn("adapter_missing", errors.SALVAGE_SKIP)

    def test_hidden_from_every_listing_by_default(self):
        """`listed=False` 인 claude.oauth 는 설정 화면·경로 목록·준비 상태에 나오지 않는다. 거부(Gate)는 그대로다."""
        self.assertFalse(routes.get("claude.oauth").listed)
        self.assertEqual([r.id for r in routes.listed_routes()], ["claude.cli", "gemini.agy", "codex.cli", "openai.siwc"])
        rt = runtime(store(self.tmp))
        self.assertNotIn("claude.oauth", [x["id"] for x in rt.providers_view()["routes"]])
        self.assertNotIn("claude.oauth", [x["id"] for x in rt.readiness()["routes"]])
        self.assertEqual(rt.resolve("claude.oauth").gate.reason, "adapter_missing")

    def test_view_fields(self):
        with route_listed():
            self._view_fields()

    def _view_fields(self):
        rt = runtime(store(self.tmp))
        card = next(x for x in rt.providers_view()["routes"] if x["id"] == "claude.oauth")
        self.assertFalse(card["selectable"])
        self.assertEqual((card["status"]["state"], card["status"]["reason"], card["status"]["message"]),
                         ("unavailable", "adapter_missing", "이 빌드에는 Claude · 구독 로그인(OAuth) 연결 어댑터가 없습니다."))
        self.assertEqual(card["gate"], {"passed": False, "reason": "adapter_missing"})

    def test_hand_edited_selection_reports_adapter_missing(self):
        p = Path(self.tmp) / "settings.json"
        p.write_text(json.dumps({**defaults(), "rev": 2, "selection": {"route": "claude.oauth", "models": {}},
                                 "ack": self.risk["ack"]}), encoding="utf-8")
        rt = runtime(store(self.tmp))
        v = rt.providers_view()
        self.assertEqual((v["ready"], v["setup"]["reason"]), (False, "adapter_missing"))
        self.assertEqual(rt.snapshot().ask_fn({})["error_kind"], "adapter_missing")

    def test_flipping_the_constant_restores_the_route(self):
        st = store(self.tmp)
        st.set_ack("notice", "claude.oauth", "36e-risk-1")
        with adapter_present():
            rt = runtime(st, model_dir=oauth_dir())
            self.assertEqual(rt.select("claude.oauth", None, 1)["selection"]["route"], "claude.oauth")
            self.assertTrue(rt.providers_view()["ready"])


class ActiveSelectionGateTest(unittest.TestCase):
    """활성 선택의 추가 검사는 매니페스트 허용뿐이다. 고지를 확인한 전송 경로는 활성 경로로 질의를 실행한다."""

    def _rt(self, route, ack):
        tmp = tempfile.mkdtemp(prefix="wowf_connect_i2_")
        p = Path(tmp) / "settings.json"
        p.write_text(json.dumps({**defaults(), "rev": 3, "selection": {"route": route, "models": {}}, **acked_doc(ack)}), encoding="utf-8")
        return runtime(store(tmp))

    def test_transfer_route_active_selection_runs(self):
        rt = self._rt("codex.cli", ("transfer", "openai"))
        snap = rt.snapshot()
        self.assertEqual((snap.route.id, snap.gate.passed), ("codex.cli", True))

    def test_manifest_not_selectable_active_route_is_refused(self):
        rt = self._rt("codex.cli", ("transfer", "openai"))
        with manifest_not_selectable("codex.cli"):
            snap = rt.snapshot()
            self.assertEqual((snap.route.id, snap.gate.passed, snap.gate.detail), ("codex.cli", False, {"cause": "not_eligible"}))
            self.assertEqual(snap.ask_fn({})["error_kind"], "policy_blocked")
            self.assertTrue(rt.resolve("codex.cli").gate.passed)                    # 명시 경로(playground)는 매니페스트를 보지 않는다(A-17)
            self.assertEqual(rt.providers_view()["setup"]["reason"], "not_eligible")


class SelectableRuleTest(unittest.TestCase):
    """카드의 selectable = 매니페스트 허용 AND 어댑터 있음 AND 차단 스위치 밖 AND 연동 상태(routes.LINKED_STATES). 화면 라디오와 같은 규칙."""

    def card(self, rt, rid):
        return next(x for x in rt.providers_view()["routes"] if x["id"] == rid)

    def test_selectable_follows_link_state(self):
        rt = runtime(store(tempfile.mkdtemp(prefix="wowf_connect_sel_")))
        from wask.connect.status import STATES
        for st in sorted(set(STATES) - {"unavailable"}):
            with self.subTest(state=st):
                rt.status.set("claude.cli", RouteStatus(st))
                c = self.card(rt, "claude.cli")
                self.assertEqual(c["selectable"], st in ("logged_in", "expiring", "rate_limited"))
                self.assertEqual(c["gate"], {"passed": True, "reason": None})        # 연동 전이어도 선택 시점 검사는 통과(이유는 상태가 말한다)

    def test_adapter_missing_and_disabled_are_not_selectable_even_when_linked(self):
        with route_listed():
            self._adapter_missing_and_disabled()

    def _adapter_missing_and_disabled(self):
        rt = runtime(store(tempfile.mkdtemp(prefix="wowf_connect_sel_")), environ={"WASK_DISABLE_ROUTES": "codex.cli"})
        rt.status.set("codex.cli", RouteStatus("logged_in"))
        rt.status.set("claude.oauth", RouteStatus("logged_in"))
        rt.status.set("gemini.agy", RouteStatus("logged_in"))
        self.assertFalse(self.card(rt, "claude.oauth")["selectable"])               # 어댑터 없음(이 빌드 기본값)
        self.assertEqual(self.card(rt, "codex.cli")["gate"]["reason"], "policy_blocked")
        self.assertFalse(self.card(rt, "codex.cli")["selectable"])
        self.assertTrue(self.card(rt, "gemini.agy")["selectable"])                  # 전송 고지 확인 전이어도 연동됐으면 고를 수 있다(고지는 선택 때 확인)
        with manifest_not_selectable("gemini.agy"):
            self.assertFalse(self.card(rt, "gemini.agy")["selectable"])

    def test_rule_terms_directly(self):
        """상태 캐시가 어댑터 없음을 unavailable 로 덮기 전에도 규칙 자체가 어댑터·차단·매니페스트·연동을 모두 본다."""
        cli, linked = routes.get("claude.cli"), RouteStatus("logged_in")
        sel = ConnectRuntime._selectable
        self.assertTrue(sel(cli, linked, frozenset(), frozenset()))
        self.assertFalse(sel(cli, linked, frozenset(), frozenset({"claude.cli"})))       # 어댑터 없음
        self.assertFalse(sel(cli, linked, frozenset({"claude.cli"}), frozenset()))       # 차단 스위치
        self.assertFalse(sel(cli, RouteStatus("expired"), frozenset(), frozenset()))     # 연동 전
        with manifest_not_selectable("claude.cli"):
            self.assertFalse(sel(routes.get("claude.cli"), linked, frozenset(), frozenset()))

    def test_old_settings_with_stray_gate_fields_load(self):
        """유료 관문 상태는 파일에 쓰지 않는다. 손으로 넣은 모르는 키가 있어도 오류 없이 읽고 무시한다."""
        tmp = tempfile.mkdtemp(prefix="wowf_connect_old_")
        (Path(tmp) / "settings.json").write_text(json.dumps({**defaults(), "rev": 4, "gate": {"codex.cli": None}, "dev_ungated": ["codex.cli"],
                                                            "selection": {"route": "codex.cli", "models": {"codex.cli": "default"}},
                                                            **acked_doc(("transfer", "openai"))}), encoding="utf-8")
        rt = runtime(store(tmp))
        rt.status.set("codex.cli", RouteStatus("logged_in"))
        v = rt.providers_view()
        self.assertEqual((v["selection"]["route"], v["ready"]), ("codex.cli", True))
        self.assertTrue(self.card(rt, "codex.cli")["selectable"])
        self.assertNotIn("unverified", self.card(rt, "codex.cli")["badges"])
        self.assertTrue(rt.snapshot().gate.passed)


class SnapshotErrorTest(unittest.TestCase):
    def test_snapshot_error_refuses_instead_of_falling_back(self):
        rt = runtime(store(tempfile.mkdtemp(prefix="wowf_connect_m1_")))

        def boom(_rid):
            raise RuntimeError("x")
        rt.status.get = boom
        snap = rt.snapshot()
        self.assertFalse(snap.gate.passed)
        self.assertEqual(snap.ask_fn({}), {"ok": False, "error": "policy_blocked", "error_kind": "policy_blocked"})


class HookTest(unittest.TestCase):
    def test_recheck_after_failure_uses_auth_hooks(self):
        class Rec(BaseAuth):
            route_id = "claude.cli"

            def status(self):
                return RouteStatus("logged_out")

            def should_recheck(self, res):
                return res.get("error") == "no result"

            def classify_failure(self, res, st):
                return {"error_kind": "auth_required"} if st.state == "logged_out" else {}

        class FailRunner(GuardRunner):
            def ask(self, query, **kw):
                return {"ok": False, "error": "no result"}
        rt = runtime(store(tempfile.mkdtemp(prefix="wowf_connect_hook_")), runner=FailRunner())
        rt._auth["claude.cli"] = Rec(rt.ctx)
        self.assertEqual(rt.claude_cli_ask("haiku")({}, tier="fast")["error_kind"], "auth_required")
        rt._auth["claude.cli"] = BaseAuth(rt.ctx)                       # 훅이 없는 공급자는 그대로
        self.assertNotIn("error_kind", rt.claude_cli_ask("haiku")({}, tier="fast"))

    def test_status_notes_and_reason_in_view(self):
        v = RouteStatus("logged_in", notes=("version_above_tested",)).view()
        self.assertEqual((v["notes"], v["reason"], v["message"]), (["version_above_tested"], None, None))

    def test_error_string_that_is_a_kind(self):
        for k in ("auth_required", "rate_limited", "entitlement_missing", "transient_network"):
            self.assertEqual(errors.classify({"ok": False, "error": k}), k)

    def test_tool_host_factory_without_builder_is_not_implemented(self):
        import wask.tool_host as th
        rt = runtime(None)
        saved = th.build
        try:
            del th.build                                                 # 도구 호스트가 build 를 내놓지 않는 상태
            with self.assertRaises(NotImplementedError):
                rt.tool_host_factory(())
        finally:
            th.build = saved


class SpawnGuardTest(unittest.TestCase):
    def test_guard_blocks_vendor_cli(self):
        n = len(SPAWNED)
        with self.assertRaises(AssertionError):
            subprocess.Popen(["claude", "--version"])
        self.assertEqual(SPAWNED[n:], ["claude"])
        del SPAWNED[n:]                                                  # 의도한 시도는 모듈 끝 검사에서 뺀다


class StatusFollowUpTest(unittest.TestCase):
    """로그아웃 뒤 캐시 무효화·즉시 재확인, 터미널 로그인·로그아웃 뒤 폴링(36e 5.5), 구독 한도 상태, B2 의 새 오류 분류."""

    class Seq(BaseAuth):
        route_id = "claude.cli"

        def __init__(self, ctx, states, logout_out=None):
            super().__init__(ctx)
            self.states, self.n, self.logout_out = list(states), 0, logout_out

        def status(self):
            st = self.states[min(self.n, len(self.states) - 1)]
            self.n += 1
            return RouteStatus(st)

        def login(self):
            return {"kind": "terminal", "command": "claude auth login"}

        def logout(self):
            if isinstance(self.logout_out, Exception):
                raise self.logout_out
            return self.logout_out

    def rt(self, states, logout_out=None):
        rt = runtime(store(tempfile.mkdtemp(prefix="wowf_connect_poll_")))
        rt.poll_s, rt.poll_max_s = 0.01, 2.0
        a = self.Seq(rt.ctx, states, logout_out)
        rt._auth["claude.cli"] = a
        return rt, a

    def wait_state(self, rt, want, limit=3.0):
        end = time.time() + limit
        while time.time() < end and rt.status.get("claude.cli").state != want:
            time.sleep(0.01)
        return rt.status.get("claude.cli").state

    def test_logout_invalidates_and_rechecks_even_on_failure(self):
        rt, a = self.rt(["logged_out"], logout_out=ConnectError(501, "terminal_unavailable", command="x"))
        rt.status.set("claude.cli", RouteStatus("logged_in", checked_at=time.time()))
        rt.status._last_check["claude.cli"] = time.time()           # 최소 간격 안이어도 다시 확인해야 한다
        with self.assertRaises(ConnectError):
            rt.logout("claude.cli")
        self.assertEqual(rt.status.get("claude.cli").state, "logged_out")

    def test_logout_of_route_without_status_command_clears_the_card(self):
        rt = runtime(store(tempfile.mkdtemp(prefix="wowf_connect_agy_")))
        a = self.Seq(rt.ctx, ["logged_in"], logout_out={"kind": "terminal", "command": "x"})
        a.route_id = "gemini.agy"
        rt._auth["gemini.agy"] = a
        rt.status.set("gemini.agy", RouteStatus("logged_in", checked_at=time.time()))
        rt.logout("gemini.agy")
        self.assertEqual(rt.status.get("gemini.agy").state, "unknown")       # 상태 명령이 없어도 낡은 logged_in 을 남기지 않는다
        self.assertEqual(a.n, 0)

    def test_terminal_logout_polls_until_logged_out(self):
        rt, a = self.rt(["logged_in", "logged_in", "logged_in", "logged_out"], logout_out={"kind": "terminal", "command": "x"})
        rt.logout("claude.cli")
        self.assertEqual(self.wait_state(rt, "logged_out"), "logged_out")

    def test_terminal_login_polls_until_logged_in(self):
        rt, a = self.rt(["logged_out", "logged_out", "logged_in"])
        self.assertEqual(rt.login("claude.cli")["kind"], "terminal")
        self.assertEqual(rt.status.get("claude.cli").state, "logging_in")
        self.assertEqual(self.wait_state(rt, "logged_in"), "logged_in")

    def test_poll_gives_up_and_keeps_last_state(self):
        rt, a = self.rt(["logged_out"])
        rt.poll_max_s = 0.05
        rt.login("claude.cli")
        self.assertEqual(self.wait_state(rt, "logged_out"), "logged_out")

    def test_rate_limited_result_shows_on_the_card_without_blocking(self):
        class RL(GuardRunner):
            def ask(self, query, **kw):
                return {"ok": False, "error": "rate_limited"}
        rt = runtime(store(tempfile.mkdtemp(prefix="wowf_connect_rl_")), runner=RL())
        res = rt.claude_cli_ask("haiku")({}, tier="fast")
        self.assertEqual(res["error_kind"], "rate_limited")
        self.assertEqual(rt.status.get("claude.cli").state, "rate_limited")
        self.assertTrue(rt.resolve("claude.cli").gate.passed)

    def test_new_b2_error_kinds(self):
        for k in ("cmdline_too_long", "cli_unsupported_install"):
            self.assertEqual(errors.classify({"ok": False, "error": k}), k)
            self.assertIn(k, errors.MESSAGES)


class RecheckHookDetailTest(unittest.TestCase):
    """실패 뒤 재확인 훅의 세부: Route 당 최소 간격을 지킨다, 공급자 예외를 삼킨다, spawn 거부 사유가 먼저다(B2)."""

    class Rec(BaseAuth):
        route_id = "claude.cli"
        n = 0
        boom = False

        def status(self):
            type(self).n += 1
            return RouteStatus("logged_out")

        def should_recheck(self, res):
            return True

        def classify_failure(self, res, st):
            if self.boom:
                raise RuntimeError("공급자 오류")
            return {"error_kind": "auth_required"}

    class Fail(GuardRunner):
        def ask(self, query, **kw):
            return {"ok": False, "error": "no result"}

    def rt(self):
        rt = runtime(store(tempfile.mkdtemp(prefix="wowf_connect_rh_")), runner=self.Fail())
        self.Rec.n, self.Rec.boom = 0, False
        rt._auth["claude.cli"] = self.Rec(rt.ctx)
        return rt

    def test_min_interval_is_respected(self):
        rt = self.rt()
        fn = rt.claude_cli_ask("haiku")
        fn({}, tier="fast")
        fn({}, tier="fast")
        self.assertEqual(self.Rec.n, 1)                  # 10초 안의 두 번째 실패는 상태 명령을 다시 돌리지 않는다

    def test_provider_exception_is_swallowed(self):
        rt = self.rt()
        self.Rec.boom = True
        res = rt.claude_cli_ask("haiku")({}, tier="fast")
        self.assertEqual((res["ok"], res.get("error_kind")), (False, None))

    def test_spawn_refusal_wins_and_skips_recheck(self):
        rt = self.rt()

        class Sp:
            def take_refusal(self):
                return "cli_unsupported_install"
        rt.ctx.spawn = Sp()
        res = rt.claude_cli_ask("haiku")({}, tier="fast")
        self.assertEqual(res["error_kind"], "cli_unsupported_install")
        self.assertEqual(self.Rec.n, 0)
        self.assertIn("cli_unsupported_install", errors.SALVAGE_SKIP)
        self.assertNotIn("cmdline_too_long", errors.SALVAGE_SKIP)


if __name__ == "__main__":
    unittest.main()
