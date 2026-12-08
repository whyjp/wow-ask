"""codex.cli 경로(docs/36e B5): 관문 전 선택 거부(GATE 행), 서명 재료·등록, 런타임 연결, 가짜 Codex 로 끝까지(하네스 → 실행기 → 가짜 CLI).

python -X utf8 -m unittest test_codex_route   (tools/wowf_ask 폴더에서. 실제 codex 를 부르지 않는다)
"""
import test_support_guard as testguard

testguard.install()       # 실제 벤더 CLI 실행 시도를 막는다(단독 실행에서도)
import ast
import contextlib
import getpass
import json
import os
import re
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import wask.claude_runner as cr  # noqa: E402
import wask.service as sv  # noqa: E402
from wask.connect import codex_auth, errors, gate, notices, routes, selection  # noqa: E402
from wask.connect.errors import ConnectError
from wask.connect.runtime import ConnectRuntime  # noqa: E402
from wask.connect.selection import GateRejected  # noqa: E402
from wask.settings_store import SettingsStore  # noqa: E402
from test_service import BASE_Q  # noqa: E402

FAKE = HERE / "testdata" / "fake_cli" / "fake_codex.py"
TMP_ROOT = os.environ.get("WASK_TEST_TMP") or None
GATE_PASSED = {"versions": "0.172.0..0.172.0", "date": "2026-12-09"}


def store(tmp):
    return SettingsStore(Path(tmp) / "settings.json", validators={"selection": selection.normalize})


def acked(st):
    st.set_ack("transfer", "openai", notices.current("transfer", "openai")["version"])
    return st


@contextlib.contextmanager
def gate_passed():
    old = dict(routes.GATE)
    routes.GATE["codex.cli"] = dict(GATE_PASSED)
    try:
        yield
    finally:
        routes.GATE.clear()
        routes.GATE.update(old)


def runtime(st, **kw):
    kw.setdefault("cache_route", sv.cache_route)
    kw.setdefault("environ", {})
    kw.setdefault("runner", cr)
    return ConnectRuntime(st, None, **kw)


def wire_fake(rt, scenario, *extra):
    env = {"PATH": ""}
    loc = codex_auth.CodexLocator(environ=env, custom=[sys.executable, str(FAKE), "--scenario", scenario, *extra])
    auth = codex_auth.CodexAuth(rt.ctx, locator=loc, spawner=codex_auth.CodexSpawner(loc, environ=env))
    rt._auth["codex.cli"] = auth
    return auth


class GateRefusalTest(unittest.TestCase):
    """관문 전(GATE["codex.cli"] 가 None)에는 활성 경로로 고를 수 없다. 이 행을 고치는 것은 유료 관문 통과 뒤 사람의 일이다."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="wowf_codex_route_", dir=TMP_ROOT)

    def test_gate_row_is_still_closed_in_code(self):
        self.assertIsNone(routes.GATE["codex.cli"])
        self.assertFalse(routes.gate_passed("codex.cli"))
        self.assertFalse(routes.selectable(routes.get("codex.cli")))
        self.assertIn(routes.BADGE_UNVERIFIED, routes.badges(routes.get("codex.cli"), False))

    def test_check_select_refuses_with_not_eligible_even_after_the_notice(self):
        for doc in ({}, {"ack": {"transfer": {"openai": {"version": notices.current("transfer", "openai")["version"], "at": 1}}}}):
            g = gate.check_select("codex.cli", None, doc)
            self.assertEqual((g.passed, g.reason), (False, "not_eligible"))

    def test_runtime_select_is_rejected_and_nothing_is_saved(self):
        st = acked(store(self.tmp))
        rt = runtime(st)
        rev = st.snapshot()["rev"]
        with self.assertRaises(GateRejected) as cm:
            rt.select("codex.cli", None, rev)
        self.assertEqual(cm.exception.result.reason, "not_eligible")
        self.assertEqual(st.snapshot()["rev"], rev)
        self.assertIsNone(selection.current(st.snapshot())["route"])

    def test_opening_the_gate_row_is_what_enables_selection(self):
        st = acked(store(self.tmp))
        rt = runtime(st)
        with gate_passed():
            out = rt.select("codex.cli", None, st.snapshot()["rev"])
            self.assertEqual(out["selection"]["route"], "codex.cli")
        self.assertIsNone(routes.GATE["codex.cli"])                          # 컨텍스트가 끝나면 닫힌다

    def test_hand_edited_selection_does_not_run_codex_on_the_active_path(self):
        st = store(self.tmp)
        with gate_passed():
            acked(st)
            rt = runtime(st)
            rt.select("codex.cli", None, st.snapshot()["rev"])
        wire_fake(rt, "answer_no_tools")                                    # 관문이 닫힌 뒤 설정 파일에 남은 선택
        r = rt.resolve()
        self.assertEqual(r.route.id, "codex.cli")
        self.assertEqual((r.gate.passed, r.gate.reason, r.gate.detail), (False, errors.POLICY_BLOCKED, {"cause": "not_eligible"}))
        res = r.ask_fn(sv.query_input(BASE_Q), tier="deep")
        self.assertEqual((res["ok"], res["error_kind"]), (False, errors.POLICY_BLOCKED))

    def test_explicit_route_path_passes_the_gate_a17(self):
        # playground 의 경로 지정은 selectable 을 보지 않는다(A-17). 고지 확인만 있으면 통과한다
        rt = runtime(acked(store(self.tmp)))
        r = rt.resolve("codex.cli")
        self.assertTrue(r.gate.passed)

    def test_no_transfer_notice_means_no_run_on_the_explicit_path(self):
        rt = runtime(store(self.tmp))
        r = rt.resolve("codex.cli")
        self.assertFalse(r.gate.passed)

    def test_disabled_route_is_refused_everywhere(self):
        st = acked(store(self.tmp))
        rt = runtime(st, environ={"WASK_DISABLE_ROUTES": "codex.cli"})
        with gate_passed():
            with self.assertRaises(GateRejected) as cm:
                rt.select("codex.cli", None, st.snapshot()["rev"])
            self.assertEqual(cm.exception.result.reason, "policy_blocked")
        self.assertEqual(rt.resolve("codex.cli").gate.reason, "policy_blocked")


class ModelCatalogTest(unittest.TestCase):
    """`codex debug models` 의 노출 목록 중 세 모델이 카탈로그이고 기본은 빠름이다. 모델 id 는 `-m` 으로 그대로 넘어가고 답 캐시 서명에 들어간다."""
    IDS = ["gpt-6-luna", "gpt-6.2-sol", "gpt-6.2-astra"]
    ROUTE = "codex.cli"

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="wowf_codex_models_", dir=TMP_ROOT)

    def test_catalog_lists_three_models_with_the_tier_labels(self):
        from wask.connect import models
        v = models.view(self.ROUTE)
        self.assertEqual([m["id"] for m in v], self.IDS)
        self.assertEqual([m["label"] for m in v], ["빠름", "표준", "깊음"])
        self.assertEqual([m["class"] for m in v], ["fast", "standard", "deep"])
        self.assertEqual([m["default"] for m in v], [True, False, False])
        self.assertEqual(models.default_model(self.ROUTE), "gpt-6-luna")
        for i in self.IDS:
            self.assertTrue(models.valid_model(self.ROUTE, i))
        for bad in (None, "", "gpt-6", "gpt-6.2", "haiku", "no-such-model"):
            self.assertFalse(models.valid_model(self.ROUTE, bad), bad)

    def test_a_stored_cli_default_selection_falls_back_to_the_default_model(self):
        lenient = selection.lenient({"route": self.ROUTE, "models": {self.ROUTE: None, "claude.cli": "sonnet"}})
        self.assertEqual(lenient["models"], {"claude.cli": "sonnet"})                  # 모델이 없는 옛 선택은 버린다
        self.assertEqual(selection.model_for({"selection": {"route": self.ROUTE, "models": {self.ROUTE: None}}}, self.ROUTE), "gpt-6-luna")
        with self.assertRaises(selection.SelectionInvalid):
            selection.normalize({"route": self.ROUTE, "models": {self.ROUTE: None}})
        self.assertEqual(selection.normalize({"route": self.ROUTE, "models": {self.ROUTE: self.IDS[2]}})["models"], {self.ROUTE: self.IDS[2]})

    def test_the_cache_signature_differs_per_model(self):
        self.assertEqual(len({sv.cache_route("codex_cli", m) for m in self.IDS}), 3)

    def test_the_default_and_the_chosen_model_reach_the_codex_argv(self):
        for chosen, want in ((None, "gpt-6-luna"), ("gpt-6.2-astra", "gpt-6.2-astra")):
            with self.subTest(chosen=chosen):
                rec = Path(self.tmp) / f"rec-{want}.json"
                rt = runtime(acked(store(tempfile.mkdtemp(dir=self.tmp))))
                wire_fake(rt, "answer_no_tools", "--record", str(rec))
                r = rt.resolve("codex.cli") if chosen is None else rt.resolve("codex.cli", chosen)
                self.assertEqual(r.model, want)
                self.assertTrue(r.cache_route.endswith("|" + want), r.cache_route)
                res = r.ask_fn(sv.query_input(BASE_Q), tier="deep")
                self.assertTrue(res["ok"], res)
                argv = json.loads(rec.read_text(encoding="utf-8"))["argv"]
                self.assertEqual(argv[argv.index("-m") + 1], want)
                self.assertEqual(argv.count("-m"), 1)

    def test_select_without_a_model_stores_the_default(self):
        st = acked(store(self.tmp))
        rt = runtime(st)
        with gate_passed():
            out = rt.select("codex.cli", None, st.snapshot()["rev"])
        self.assertEqual(out["selection"], {"route": "codex.cli", "model": "gpt-6-luna"})
        self.assertEqual(st.snapshot()["selection"]["models"], {"codex.cli": "gpt-6-luna"})


class RegistrationTest(unittest.TestCase):
    NEW = ("wask/connect/codex_auth.py", "wask/executors/codex_cli.py")

    def test_new_files_are_signature_material_not_epoch(self):
        for f in self.NEW:
            self.assertNotIn(f, sv.EPOCH_FILES, f)
            self.assertIn(f, sv.EPOCH_EXCLUDED, f)
        self.assertEqual(routes.ROUTE_SIG_FILES["codex.cli"], ("wask/executors/codex_cli.py",))

    def test_wheel_golden_lists_them_in_sorted_position(self):
        names = [l.strip() for l in (HERE / "testdata" / "wheel_files.txt").read_text(encoding="utf-8").splitlines() if l.strip()]
        for f in self.NEW:
            self.assertIn(f, names)
        wask = [n for n in names if n.startswith("wask/")]
        self.assertEqual(wask, sorted(wask))
        for f in ("testdata/fake_cli/fake_codex.py", "test_codex_auth.py", "test_codex_executor.py", "test_codex_route.py"):
            self.assertFalse(any(n.endswith(f) for n in names), f)

    def test_cache_id_carries_the_executor_hash_and_changes_with_its_bytes(self):
        rt = runtime(store(tempfile.mkdtemp(dir=TMP_ROOT)))
        cid = rt.cache_id(routes.get("codex.cli"))
        self.assertRegex(cid, r"^codex_cli\.[0-9a-f]{8}$")
        with tempfile.TemporaryDirectory(dir=TMP_ROOT) as d:
            for rel in routes.ROUTE_SIG_FILES["codex.cli"]:
                (Path(d) / rel).parent.mkdir(parents=True, exist_ok=True)
                (Path(d) / rel).write_bytes(b"x")
            a = runtime(store(tempfile.mkdtemp(dir=TMP_ROOT)), src_dir=Path(d)).cache_id(routes.get("codex.cli"))
            (Path(d) / "wask/executors/codex_cli.py").write_bytes(b"y")
            b = runtime(store(tempfile.mkdtemp(dir=TMP_ROOT)), src_dir=Path(d)).cache_id(routes.get("codex.cli"))
        self.assertNotEqual(a, b)
        self.assertNotEqual(cid, rt.cache_id(routes.get("claude.cli")))

    def test_executors_import_no_connect_or_harness_module(self):
        tree = ast.parse((HERE / "wask/executors/codex_cli.py").read_text(encoding="utf-8"))
        mods = set()
        for n in ast.walk(tree):
            if isinstance(n, ast.Import):
                mods.update(a.name for a in n.names)
            elif isinstance(n, ast.ImportFrom):
                mods.add(("." * n.level) + (n.module or ""))
        self.assertFalse([m for m in mods if m.startswith("wask.connect") or m.startswith("wask.harness") or m in ("wask.claude_runner", "wask.prompts")], mods)

    @staticmethod
    def local_names() -> set:
        """이 PC 의 계정 폴더 이름과 로그인 이름(실행 때 읽는다. 소스에 적지 않는다). 3자 미만은 우연히 겹치므로 뺀다."""
        names = {Path.home().name, os.environ.get("USERNAME", ""), os.environ.get("USER", "")}
        try:
            names.add(getpass.getuser())
        except Exception:
            pass
        return {n for n in names if len(n) >= 3}

    def test_sources_have_no_history_phrases_or_personal_names(self):
        for rel in (*self.NEW, "testdata/fake_cli/fake_codex.py", "test_codex_auth.py", "test_codex_executor.py", "test_codex_route.py"):
            text = (HERE / rel).read_text(encoding="utf-8")
            for bad in ("예전" + "에는", "제거되어 " + "이제", chr(0xce69)):
                self.assertNotIn(bad, text, (rel, bad))
            self.assertIsNone(re.search(r"C:\\\\?Users\\\\?(?!SECRETNAME|x\b|someone\b)\w+", text), rel)
            for name in self.local_names():
                self.assertNotIn(name.lower(), text.lower(), rel)


class RuntimeWiringTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="wowf_codex_wire_", dir=TMP_ROOT)

    def test_default_context_never_finds_a_real_codex(self):
        rt = runtime(acked(store(self.tmp)), environ={"PATH": ""})
        a = rt.auth("codex.cli")
        self.assertIsInstance(a, codex_auth.CodexAuth)
        self.assertEqual(a.status().state, "not_installed")
        res = rt.resolve("codex.cli").ask_fn(sv.query_input(BASE_Q), tier="deep")
        self.assertEqual((res["ok"], res["error_kind"]), (False, errors.CLI_MISSING))

    def test_whole_path_runs_through_the_harness_and_the_fake_codex(self):
        rt = runtime(acked(store(self.tmp)))
        wire_fake(rt, "answer_no_tools")
        events = []
        res = rt.resolve("codex.cli").ask_fn(sv.query_input(BASE_Q), on_event=events.append, tier="deep")
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["lines"], ["fake answer"])
        self.assertIn("result", [e.get("type") for e in events])

    def test_whole_path_isolation_violation_discards_and_blocks_the_route(self):
        rt = runtime(acked(store(self.tmp)))
        auth = wire_fake(rt, "codex_shell")
        res = rt.resolve("codex.cli").ask_fn(sv.query_input(BASE_Q), tier="deep")
        self.assertFalse(res["ok"], res)
        self.assertEqual(res["error_kind"], errors.ISOLATION_VIOLATION)
        self.assertNotIn("fake answer", json.dumps(res, ensure_ascii=False))
        self.assertEqual(auth.blocked, "isolation_violation")
        st = rt.status.get("codex.cli")
        self.assertEqual((st.state, st.reason), ("policy_blocked", "isolation_violation"))
        again = rt.resolve("codex.cli")
        self.assertFalse(again.gate.passed)                               # 다음 질의는 상태 때문에 시작 전에 막힌다
        self.assertEqual(again.gate.reason, errors.POLICY_BLOCKED)

    def test_login_is_web_oauth_not_terminal(self):
        self.assertEqual(routes.login_kind(routes.get("codex.cli")), "browser")
        rt = runtime(acked(store(self.tmp)))
        self.assertEqual(rt.providers_view()["routes"][[r.id for r in routes.ROUTES].index("codex.cli")]["login"]["kind"], "browser")
        auth = wire_fake(rt, "login_ok", "--pidfile", str(Path(self.tmp) / "p.json"))
        auth.url_wait_s = 10.0
        rt.ctx.terminal = None                                  # 터미널 열기가 없어도 로그인이 된다(열지 않는다)
        out = rt.login("codex.cli")
        self.assertEqual((out["kind"], out["receive"]), ("browser", "loopback"))
        self.assertTrue(out["url"].startswith("https://"))
        self.assertNotIn("command", out)
        with self.assertRaises(ConnectError) as cm:
            rt.login("codex.cli")
        self.assertEqual(cm.exception.code, "login_in_progress")
        end = time.time() + 20
        while time.time() < end and rt.login_state("codex.cli", out["login_id"])["state"] == "awaiting_browser":
            time.sleep(0.05)
        self.assertEqual(rt.login_state("codex.cli", out["login_id"])["state"], "succeeded")
        with self.assertRaises(ConnectError) as cm:
            rt.login_state("codex.cli", "nope")
        self.assertEqual(cm.exception.status, 404)

    def test_login_success_turns_the_card_status_to_logged_in(self):
        """실제 runtime 경로: 로그아웃으로 캐시된 상태가 있어도 codex 로그인 성공 뒤 카드 상태(providers_view)가 `logged_in` 이 된다(AuthContext.status_cache 주입)."""
        from wask.connect.status import RouteStatus
        rt = runtime(acked(store(self.tmp)))
        self.assertIs(rt.ctx.status_cache, rt.status)                                  # runtime 이 같은 캐시를 컨텍스트에 둔다
        auth = wire_fake(rt, "login_ok", "--pidfile", str(Path(self.tmp) / "p.json"))
        auth.url_wait_s = 10.0
        real_status = auth.status
        auth.status = lambda: RouteStatus("logged_out", checked_at=time.time())       # 서비스 시작 때의 확인이 남긴 캐시
        rt.check("codex.cli")
        self.assertEqual(rt.status.get("codex.cli").state, "logged_out")
        auth.status = real_status                                                      # 이제 상태 명령은 가짜 codex 의 "로그인됨"
        out = rt.login("codex.cli")
        end = time.time() + 20
        while time.time() < end and rt.login_state("codex.cli", out["login_id"])["state"] == "awaiting_browser":
            time.sleep(0.05)
        self.assertEqual(rt.login_state("codex.cli", out["login_id"])["state"], "succeeded")
        card = [r for r in rt.providers_view()["routes"] if r["id"] == "codex.cli"][0]
        self.assertEqual(card["status"]["state"], "logged_in")
        self.assertFalse(card["login"]["in_progress"])

    def test_login_cancel_through_the_runtime(self):
        rt = runtime(acked(store(self.tmp)))
        auth = wire_fake(rt, "login_hang", "--pidfile", str(Path(self.tmp) / "p.json"))
        auth.url_wait_s = 10.0
        out = rt.login("codex.cli")
        self.assertEqual(rt.login_cancel("codex.cli", out["login_id"]), {"state": "cancelled"})
        self.assertFalse(auth.in_progress())

    def test_rate_limit_is_noted_on_the_route_status(self):
        rt = runtime(acked(store(self.tmp)))
        wire_fake(rt, "exec_rate_limit")
        res = rt.resolve("codex.cli").ask_fn(sv.query_input(BASE_Q), tier="deep")
        self.assertEqual((res["ok"], res["error_kind"]), (False, errors.RATE_LIMITED))
        self.assertEqual(rt.status.get("codex.cli").state, "rate_limited")


if __name__ == "__main__":
    unittest.main()
