"""codex.cli 경로(docs/36e B5): 선택(전송 고지·차단 스위치), 서명 재료·등록, 런타임 연결, 가짜 Codex 로 끝까지(하네스 → 실행기 → 가짜 CLI).

python -X utf8 -m unittest test_codex_route   (tools/wowf_ask 폴더에서. 실제 codex 를 부르지 않는다)
"""
import test_support_guard as testguard

testguard.install()       # 실제 벤더 CLI 실행 시도를 막는다(단독 실행에서도)
import ast
import getpass
import json
import os
import re
import sys
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import wask.claude_runner as cr  # noqa: E402
import wask.service as sv  # noqa: E402
from wask.connect import codex_auth, errors, gate, notices, routes, selection  # noqa: E402
from wask.connect.errors import ConnectError
from wask.connect.runtime import ConnectRuntime  # noqa: E402
from wask.connect.model_directory import ModelDirectory  # noqa: E402
from wask.connect.selection import GateRejected  # noqa: E402
from wask.settings_store import SettingsStore  # noqa: E402
from test_service import BASE_Q  # noqa: E402

FAKE = HERE / "testdata" / "fake_cli" / "fake_codex.py"
TMP_ROOT = os.environ.get("WASK_TEST_TMP") or None


def store(tmp):
    return SettingsStore(Path(tmp) / "settings.json", validators={"selection": selection.normalize})


def setUpModule():
    """이 파일은 exec 전송의 경로 동작을 본다(기본 전송은 app-server, 폴백은 test_codex_appserver 가 본다)."""
    unittest.enterModuleContext(unittest.mock.patch.dict(os.environ, {routes.CODEX_TRANSPORT_ENV: "exec"}))


def acked(st):
    st.set_ack("transfer", "openai", notices.current("transfer", "openai")["version"])
    return st


def runtime(st, **kw):
    kw.setdefault("cache_route", sv.cache_route)
    kw.setdefault("environ", {})
    kw.setdefault("runner", cr)
    kw.setdefault("model_dir", ModelDirectory(None))        # 목록 조회 없음(시험이 벤더 CLI 를 띄우지 않게)
    return ConnectRuntime(st, None, **kw)


def wire_fake(rt, scenario, *extra):
    env = {"PATH": ""}
    loc = codex_auth.CodexLocator(environ=env, custom=[sys.executable, str(FAKE), "--scenario", scenario, *extra])
    auth = codex_auth.CodexAuth(rt.ctx, locator=loc, spawner=codex_auth.CodexSpawner(loc, environ=env))
    rt._auth["codex.cli"] = auth
    return auth


class SelectionTest(unittest.TestCase):
    """codex.cli 는 매니페스트상 고를 수 있다. 선택은 전송 고지 확인을 요구하고, 차단 스위치는 모든 시점에서 막는다."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="wowf_codex_route_", dir=TMP_ROOT)

    def test_manifest_allows_selection_without_badge(self):
        self.assertTrue(routes.selectable(routes.get("codex.cli")))
        self.assertEqual(routes.badges(routes.get("codex.cli"), False), [])

    def test_check_select_needs_only_the_transfer_notice(self):
        self.assertEqual(gate.check_select("codex.cli", "default", {}).reason, "notice_required")
        doc = {"ack": {"transfer": {"openai": {"version": notices.current("transfer", "openai")["version"], "at": 1}}}}
        self.assertTrue(gate.check_select("codex.cli", "default", doc).passed)

    def test_runtime_select_saves_after_the_notice(self):
        st = acked(store(self.tmp))
        rt = runtime(st)
        out = rt.select("codex.cli", None, st.snapshot()["rev"])
        self.assertEqual(out["selection"]["route"], "codex.cli")
        self.assertEqual(selection.current(st.snapshot())["route"], "codex.cli")

    def test_runtime_select_without_notice_is_rejected_and_nothing_is_saved(self):
        st = store(self.tmp)
        rt = runtime(st)
        rev = st.snapshot()["rev"]
        with self.assertRaises(GateRejected) as cm:
            rt.select("codex.cli", None, rev)
        self.assertEqual(cm.exception.result.reason, "notice_required")
        self.assertEqual(st.snapshot()["rev"], rev)

    def test_active_selection_runs_on_the_active_path(self):
        st = acked(store(self.tmp))
        rt = runtime(st)
        rt.select("codex.cli", None, st.snapshot()["rev"])
        r = rt.resolve()
        self.assertEqual((r.route.id, r.gate.passed), ("codex.cli", True))

    def test_explicit_route_path_passes_with_the_notice_a17(self):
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
        with self.assertRaises(GateRejected) as cm:
            rt.select("codex.cli", None, st.snapshot()["rev"])
        self.assertEqual(cm.exception.result.reason, "policy_blocked")
        self.assertEqual(rt.resolve("codex.cli").gate.reason, "policy_blocked")


class RegistrationTest(unittest.TestCase):
    NEW = ("wask/connect/codex_auth.py", "wask/executors/codex_cli.py", "wask/executors/codex_appserver.py")

    def test_new_files_are_signature_material_not_epoch(self):
        for f in self.NEW:
            self.assertNotIn(f, sv.EPOCH_FILES, f)
            self.assertIn(f, sv.EPOCH_EXCLUDED, f)
        self.assertEqual(routes.ROUTE_SIG_FILES["codex.cli"], ("wask/executors/codex_cli.py", "wask/executors/codex_appserver.py", "wask/wowweb_mcp.py"))

    def test_wheel_golden_lists_them_in_sorted_position(self):
        names = [l.strip() for l in (HERE / "testdata" / "wheel_files.txt").read_text(encoding="utf-8").splitlines() if l.strip()]
        for f in self.NEW:
            self.assertIn(f, names)
        wask = [n for n in names if n.startswith("wask/")]
        self.assertEqual(wask, sorted(wask))
        for f in ("testdata/fake_cli/fake_codex.py", "testdata/fake_cli/fake_codex_appserver.py", "test_codex_auth.py", "test_codex_executor.py",
                  "test_codex_route.py", "test_codex_appserver.py"):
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
        for rel in ("wask/executors/codex_cli.py", "wask/executors/codex_appserver.py"):
            tree = ast.parse((HERE / rel).read_text(encoding="utf-8"))
            mods = set()
            for n in ast.walk(tree):
                if isinstance(n, ast.Import):
                    mods.update(a.name for a in n.names)
                elif isinstance(n, ast.ImportFrom):
                    mods.add(("." * n.level) + (n.module or ""))
            self.assertFalse([m for m in mods if m.startswith("wask.connect") or m.startswith("wask.harness") or m in ("wask.claude_runner", "wask.prompts",
                                                                                                                       "wask.tool_host", "wask.usage_sources")], (rel, mods))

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
        for rel in (*self.NEW, "testdata/fake_cli/fake_codex.py", "testdata/fake_cli/fake_codex_appserver.py", "test_codex_auth.py", "test_codex_executor.py",
                    "test_codex_route.py", "test_codex_appserver.py"):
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


def models_listing(**levels) -> str:
    """`codex debug models` 모양(slug → supported_reasoning_levels)."""
    return json.dumps({"models": [{"slug": s, "display_name": s.upper(), "visibility": "list",
                                   "supported_reasoning_levels": [{"effort": e} for e in lv]} for s, lv in levels.items()]})


LISTING = models_listing(**{"gpt-6.2-sol": ("low", "medium", "high", "xhigh"), "gpt-6.2-astra": ("low", "medium", "high", "xhigh"),
                            "gpt-6-luna": ("low", "medium", "high")})


class DefaultArgvTest(unittest.TestCase):
    """기본 질의(단계·깊이 모두 기본)의 실행 인자: 목록이 있으면 라이트 계열 모델과 깊이 low, 없으면 둘 다 붙이지 않는다(가짜 codex 가 받은 argv)."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="wowf_codex_argv_", dir=TMP_ROOT)

    def run_default(self, listing):
        md = ModelDirectory(lambda rid, args: listing, spawn_thread=lambda fn: None)
        if listing is not None:
            md.refresh("codex.cli")
        rt = runtime(acked(store(self.tmp)), model_dir=md)
        rec = Path(self.tmp) / "rec.json"
        wire_fake(rt, "answer_no_tools", "--record", str(rec))
        res = rt.resolve("codex.cli").ask_fn(sv.query_input(BASE_Q), tier="deep")
        self.assertTrue(res["ok"], res)
        return json.loads(rec.read_text(encoding="utf-8"))["argv"]

    @staticmethod
    def pairs(argv, flag):
        return [argv[i + 1] for i, a in enumerate(argv[:-1]) if a == flag]

    def test_default_query_runs_the_light_model_at_low_depth(self):
        argv = self.run_default(LISTING)
        self.assertEqual(self.pairs(argv, "-m"), ["gpt-6-luna"])
        self.assertIn('model_reasoning_effort="low"', self.pairs(argv, "-c"))
        self.assertEqual(len([c for c in self.pairs(argv, "-c") if c.startswith("model_reasoning_effort=")]), 1)

    def test_without_a_listing_neither_model_nor_depth_is_set(self):
        argv = self.run_default(None)
        self.assertEqual(self.pairs(argv, "-m"), [])
        self.assertFalse([c for c in self.pairs(argv, "-c") if c.startswith("model_reasoning_effort=")])

    def test_light_model_without_low_runs_without_a_depth_argument(self):
        argv = self.run_default(models_listing(**{"gpt-6-luna": ("medium", "high"), "gpt-6.2-sol": ("low", "medium")}))
        self.assertEqual(self.pairs(argv, "-m"), ["gpt-6-luna"])
        self.assertFalse([c for c in self.pairs(argv, "-c") if c.startswith("model_reasoning_effort=")])


if __name__ == "__main__":
    unittest.main()
