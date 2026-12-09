"""경로×로컬DB 행렬(bench/eval_run.py 의 --route·--local-db, bench/eval_matrix.py) 시험. 실제 CLI·모델 호출 없이 가짜 실행기와 가짜 ask_fn 으로 돈다."""
import os as _os_agy
_os_agy.environ.setdefault("WASK_ENABLE_AGY", "1")   # agy 경로는 기본 꺼짐(routes.OPT_IN). 시험은 켠 상태에서 돈다
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "bench"))

import eval_common as C  # noqa: E402
import eval_matrix as M  # noqa: E402
import eval_run as R  # noqa: E402
from test_eval_harness import FakeResolver, fake_result, item  # noqa: E402

DB = C.default_db()
SAMPLE = HERE / "bench" / "eval_capability.sample.json"


class LocalFlagTest(unittest.TestCase):
    def run_q(self, local, result=None):
        seen = {}

        def ask(q, *, on_event, local_mcp, wiki_mcp, state_mcp, model, timeout):
            seen.update(local_mcp=local_mcp, model=model)
            return result or fake_result(calls=("mcp__wowwiki__wiki_search",))
        r = R.run_question(item(), 0, ask_fn=ask, db=Path("x"), wiki_dir=None, model=None, timeout=1, res=FakeResolver(),
                           local=local)
        return r, seen

    def test_on_passes_local_mcp_and_keeps_row_shape(self):
        r, seen = self.run_q(True)
        self.assertIsNotNone(seen["local_mcp"])
        self.assertTrue(r["mcp"]["wowlocal"])
        self.assertNotIn("local_leak", r)        # 기본(on) 행 모양은 이전과 같다

    def test_off_drops_local_mcp(self):
        r, seen = self.run_q(False)
        self.assertIsNone(seen["local_mcp"])
        self.assertFalse(r["mcp"]["wowlocal"])
        self.assertEqual(r["local_leak"], [])

    def test_off_reports_leaked_local_calls(self):
        res = fake_result(calls=("prefetch.local_place", "mcp__wowlocal__local_quest", "WebSearch"))
        res["prefetch"] = {"calls": 1}
        r, _ = self.run_q(False, res)
        self.assertEqual(r["local_leak"], ["mcp__wowlocal__local_quest", "prefetch", "prefetch.local_place"])

    def test_local_check_sees_real_request_difference(self):
        chk = R.local_check({"command": "py", "args": ["local_mcp.py"]}, None)
        self.assertTrue(chk["differs"], chk)
        self.assertIn("wowlocal", chk["servers_on"])
        self.assertNotIn("wowlocal", chk["servers_off"])
        self.assertTrue(all(t.startswith("mcp__wowlocal__") for t in chk["tools_only_on"]))
        self.assertLess(chk["system_chars_off"], chk["system_chars_on"])

    def test_local_check_flags_identical_requests(self):
        import wask.claude_runner as cr

        class Same:
            @staticmethod
            def build_request(prompt, **kw):
                kw["local_mcp"] = None
                return cr.build_request(prompt, **kw)
        self.assertFalse(R.local_check({"command": "x"}, None, runner=Same)["differs"])


class CallBudgetTest(unittest.TestCase):
    def test_max_calls_counts_retries_and_stops(self):
        stalled = {"ok": False, "error": "stalled", "stalled": {"phase": "model", "waited_s": 25, "limit_s": 25},
                   "tool_events": [], "tool_counts": {}}
        b = R.Budget(None, max_calls=3)
        rows = R.run_all([item(id=f"T-{i}") for i in range(4)], repeat=1, jobs=1, ask_fn=lambda q, **k: dict(stalled),
                         db=Path("x"), wiki_dir=None, model=None, timeout=1, budget=b, log=lambda *_: None, retry_sleep=0)
        self.assertEqual(b.calls, 3)            # 첫 문항 1회 + 재시도 2회, 그 뒤는 호출하지 않는다
        self.assertEqual(sum(1 for r in rows if r.get("error") == "budget"), 3)

    def test_usd_only_budget_unchanged(self):
        b = R.Budget(1.0)
        self.assertIsNone(b.max_calls)
        b.note_call()
        self.assertTrue(b.allow())


class FakeEx:
    def __init__(self):
        self.is_blocked = lambda: True
        self.on_outcome = lambda code: None
        self.caps = None


class FakeRt:
    def __init__(self):
        self.built = []

    def build_executor(self, route, model):
        self.built.append((route.id, model))
        return FakeEx()


class FakeRunner:
    def __init__(self):
        self.calls = []

    def ask(self, q, **kw):
        self.calls.append(kw)
        return {"ok": True, "lines": ["답"], "timing": {"usage": {"input_tokens": 10, "output_tokens": 2}, "schema_rejects": 0}}


class ExecutorAskTest(unittest.TestCase):
    def test_injects_route_executor_with_provider_default_model(self):
        rt, runner = FakeRt(), FakeRunner()
        fn = R.ExecutorAsk("gemini.agy", rt_factory=lambda: rt, runner=runner)
        r = fn({"text": "q"}, on_event=lambda e: None, local_mcp=None, wiki_mcp=None, state_mcp=None, model=None, timeout=5)
        self.assertEqual(rt.built, [("gemini.agy", None)])
        kw = runner.calls[0]
        self.assertIsInstance(kw["executor"], FakeEx)
        self.assertIsNone(kw["model"])
        self.assertIsNone(kw["local_mcp"])
        self.assertEqual(kw["tier"], "deep")
        self.assertIsNone(kw["executor"].is_blocked)     # 한 문항의 격리 위반이 다음 문항을 막지 않는다
        self.assertIsNone(kw["executor"].on_outcome)
        self.assertEqual(r["usage"]["input_tokens"], 10)

    def test_runtime_built_once(self):
        n = []
        fn = R.ExecutorAsk("codex.cli", rt_factory=lambda: n.append(1) or FakeRt(), runner=FakeRunner())
        for _ in range(3):
            fn({"text": "q"}, on_event=None, local_mcp=None, wiki_mcp=None, state_mcp=None, model=None, timeout=5)
        self.assertEqual(len(n), 1)

    def test_missing_executor_is_error_row(self):
        class NoEx(FakeRt):
            def build_executor(self, route, model):
                return None
        r = R.ExecutorAsk("codex.cli", rt_factory=NoEx, runner=FakeRunner())(
            {"text": "q"}, on_event=None, local_mcp=None, wiki_mcp=None, state_mcp=None, model=None, timeout=5)
        self.assertEqual(r, {"ok": False, "error": "unsupported_capability"})


class AgyAdapterOverlayTest(unittest.TestCase):
    def test_overlay_replaces_only_agy_module(self):
        import wask.executors as ex
        old = sys.modules.get("wask.executors.agy_cli")
        old_attr = getattr(ex, "agy_cli", None)
        d = Path(tempfile.mkdtemp())
        try:
            f = d / "agy_cli.py"
            f.write_text("MARK = 'overlay'\n", encoding="utf-8")
            sha = R.load_agy_adapter(f)
            self.assertEqual(len(sha), 12)
            import wask.executors.agy_cli as now
            self.assertEqual(now.MARK, "overlay")
        finally:
            if old is not None:
                sys.modules["wask.executors.agy_cli"] = old
            if old_attr is not None:
                ex.agy_cli = old_attr
            shutil.rmtree(d, ignore_errors=True)


@unittest.skipUnless(DB.is_file(), "로컬 DB 없음")
class MainTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def main(self, *extra, ask=None):
        seen = []

        def fn(q, **k):
            seen.append(k)
            return fake_result(lines=["{m:붉은마루 산맥@30.1,40.2} 근처입니다."], calls=("mcp__wowwiki__wiki_search",))
        rc = R.main(["--set", str(SAMPLE), "--ids", "SQ-002", "--tag", "t", "--eval-root", str(self.root), "--no-load-probe",
                     *extra], ask_fn=ask or fn)
        doc = json.loads((self.root / "t" / "results.json").read_text(encoding="utf-8")) if rc == 0 else None
        return rc, doc, seen

    def test_default_meta_unchanged(self):
        rc, doc, seen = self.main()
        self.assertEqual(rc, 0)
        for k in ("route", "local_db", "local_check", "answer_calls", "agy_adapter"):
            self.assertNotIn(k, doc["meta"])
        self.assertEqual(seen[0]["model"], "haiku")
        self.assertIsNotNone(seen[0]["local_mcp"])

    def test_other_route_off_records_check_and_default_model(self):
        rc, doc, seen = self.main("--route", "codex.cli", "--local-db", "off", "--max-calls", "5")
        self.assertEqual(rc, 0)
        m = doc["meta"]
        self.assertEqual((m["route"], m["local_db"], m["answer_calls"], m["local_leak_rows"]), ("codex.cli", "off", 1, 0))
        self.assertTrue(m["local_check"]["differs"])
        self.assertIsNone(m["model"])
        self.assertIsNone(seen[0]["model"])
        self.assertIsNone(seen[0]["local_mcp"])


class MatrixTest(unittest.TestCase):
    def test_cells_and_argv(self):
        c = M.parse_cell("gemini.agy:default:off")
        self.assertEqual((c["route"], c["model"], c["local"]), ("gemini.agy", None, "off"))
        self.assertEqual(M.cell_slug(c), "agy-default-off")
        a = M.run_argv(c, name="rb", wave=1, ids=["RB-001"], root=Path("r"), set_path=M.SET, max_calls=7, jobs=1,
                       agy_adapter="x.py", timeout=None)
        s = " ".join(a)
        for frag in ("--route gemini.agy", "--local-db off", "--max-calls 7", "--agy-adapter x.py", "--tag rb-w1-agy-default-off"):
            self.assertIn(frag, s)
        self.assertNotIn("--model", a)
        self.assertIn("--no-history", M.score_argv("t", Path("r")))

    def test_set_waves_are_dev_and_12(self):
        doc = json.loads(M.SET.read_text(encoding="utf-8"))
        self.assertEqual(len(doc["questions"]), 12)
        self.assertEqual([len(M.wave_ids(M.SET, w)) for w in (1, 2, 3)], [6, 3, 3])
        self.assertTrue(all(C.split_of(q["id"]) == "dev" for q in doc["questions"]))
        st = C.load_set(M.SET)
        self.assertEqual(st["prefix"], "eval_route_matrix")
        self.assertEqual(st["questions"][0]["question"], "오그리마 경매장 어디야?")

    def test_run_cells_splits_budget_and_groups(self):
        argvs = []

        class CP:
            returncode = 0

        def run(argv, cwd=None):
            argvs.append(argv)
            return CP()
        cells = [M.parse_cell(x) for x in M.DEFAULT_CELLS]
        done = M.run_cells(cells, name="rb", wave=1, root=Path("r"), set_path=M.SET, max_calls_total=56, jobs=1,
                           agy_adapter=None, timeout=None, run=run, log=lambda *_: None)
        self.assertEqual(len(done), 8)
        runs = [a for a in argvs if "eval_run.py" in a[3]]
        self.assertEqual(len(runs), 8)
        self.assertTrue(all(a[a.index("--max-calls") + 1] == "7" for a in runs))

    def test_cause_classes(self):
        self.assertEqual(M.cause_of({"ok": True}), "ok")
        self.assertEqual(M.cause_of({"ok": True, "schema_rejects": 2}), "ok+schema_reject")
        self.assertEqual(M.cause_of({"ok": False, "error": "isolation_violation"}), "excluded:isolation_violation")
        self.assertEqual(M.cause_of({"ok": False, "error": "timeout", "stalled": {"phase": "hard_cap"}}), "timeout:hard_cap")
        self.assertEqual(M.cause_of({"ok": False, "infra_error": True}), "infra")
        self.assertEqual(M.cause_of({"ok": False, "error": "error", "calls": [], "lines": []}), "excluded:provider_error")
        self.assertEqual(M.cause_of({"ok": False, "error": "error", "calls": ["WebSearch"]}), "error:error")
        self.assertTrue(M.cause_of({"ok": False, "error": "no result", "timing": {"err_detail": "tool:x"}}).startswith("error:no result"))

    def test_acc_nonlocal_drops_local_rule_checks(self):
        it = {"checks": [{"id": "a", "type": "tool_call", "desc": "local_place 를 부른다"}, {"id": "b", "type": "provenance", "desc": "x"}]}
        sc = {"acc": 40.0, "checks": [{"id": "a", "score": 0.0}, {"id": "b", "score": 1.0}, {"id": "needs_tools", "score": 0.0}],
              "parts": {"G": None, "F": 1.0}}
        self.assertEqual(M.acc_nonlocal(sc, it), 100.0)
        self.assertEqual(M.acc_nonlocal({"acc": 0.0, "error": "timeout"}, it), 0.0)

    def test_report_excludes_route_failures_and_finds_claude_max(self):
        root = Path(tempfile.mkdtemp())
        try:
            cells = [M.parse_cell(x) for x in ("claude.cli:haiku:on", "claude.cli:opus:on", "gemini.agy:default:on")]
            accs = {"claude-haiku-on": (70.0, True, None), "claude-opus-on": (90.0, True, None),
                    "agy-default-on": (0.0, False, "isolation_violation")}
            for slug, (acc, ok, err) in accs.items():
                d = root / f"rb-w1-{slug}"
                d.mkdir()
                row = {"id": "RB-001", "key": "k:RB-001", "ok": ok, "error": err, "calls": ["mcp__wowlocal__local_place"], "ms": 1000}
                (d / "results.json").write_text(json.dumps({"meta": {"answer_calls": 1}, "items": {}, "rows": [row]}), encoding="utf-8")
                (d / "scores.json").write_text(json.dumps({"rows": [{"id": "RB-001", "acc": acc, "speed": 50.0, "checks": [],
                                                                     "parts": {"F": 1.0}}]}), encoding="utf-8")
            rep = M.build_report(root, "rb", cells)
            self.assertEqual(rep["claude_max"], {"cell": "claude.cli:opus:on", "acc": 90.0})
            agy = rep["cells"][2]
            self.assertEqual((agy["n_valid"], agy["n_excluded"], agy["acc"]), (0, 1, None))
            self.assertEqual(rep["cells"][0]["gap_to_claude_max"], 20.0)
            self.assertIn("excluded:isolation_violation 1", M.report_md(rep))
        finally:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
