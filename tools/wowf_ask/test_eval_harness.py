"""역량 질문 평가 하네스(bench/eval_*.py) 시험. 실제 claude -p 없이 가짜 ask_fn, 가짜 심사로 돈다."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "bench"))

import eval_common as C  # noqa: E402
import eval_report_html as H  # noqa: E402
import eval_run as R  # noqa: E402
import eval_score as SC  # noqa: E402
import eval_speed as SP  # noqa: E402
import eval_state as S  # noqa: E402

SAMPLE = HERE / "bench" / "eval_capability.sample.json"
DB = C.default_db()


class FakeResolver:
    """로컬 DB 없이 자리표시와 특성을 채운다."""
    NODES = [{"id": 1, "name": "가", "row": 0, "col": 0, "max": 5},
             {"id": 2, "name": "나", "row": 0, "col": 1, "max": 3},
             {"id": 3, "name": "다", "row": 1, "col": 0, "max": 5, "need": 5},
             {"id": 4, "name": "라", "row": 2, "col": 0, "max": 1, "need": 10, "pre": ["다"]}]

    def quest_name(self, ctx, qid):
        return f"퀘스트{qid}", 30

    def zone_quests(self, ctx, n, exclude):
        return [{"id": 9000 + i, "title": f"지역퀘{i}", "lv": 30} for i in range(n)]

    def talent_nodes(self, ctx, spec):
        return spec, list(self.NODES)

    def item_for(self, desc):
        return {"id": 851, "name": "검", "req": 10}


def item(**kw):
    base = {"id": "T-1", "category": "quest", "difficulty": 1, "question": "질문", "split": "dev",
            "profile": {"race": "Orc", "faction": "Horde", "class": "WARRIOR", "level": 30, "locale": "koKR",
                        "meta": {"zone": "버섯구름 봉우리"}},
            "state": {}, "needs": [], "checks": []}
    base.update(kw)
    return base


def fake_result(lines=("첫 줄",), calls=(), cost=0.01, ok=True, bodies=None):
    tev = [{"name": c, "ok": True, "body": (bodies or {}).get(c, "{}")} for c in calls]
    return {"ok": ok, "lines": list(lines), "conf": "mid", "src": "로컬 DB", "report": {"caveats": []}, "sources": [],
            "tool_counts": {c: 1 for c in calls if not c.startswith("prefetch.")}, "tool_events": tev,
            "timing": {"done_ms": 1000}, "meta": {"total_cost_usd": cost, "num_turns": 2}, "entities": {}}


class CommonTest(unittest.TestCase):
    def test_sample_set_loads_and_split_is_stable(self):
        st = C.load_set(SAMPLE)
        self.assertEqual(len(st["questions"]), 6)
        self.assertEqual([q["split"] for q in st["questions"]], [C.split_of(q["id"]) for q in st["questions"]])
        ids = [f"CQ-{i:03d}" for i in range(1, 1001)]
        dev = sum(C.split_of(x) == "dev" for x in ids) / len(ids)
        self.assertTrue(0.62 < dev < 0.78, dev)

    def test_adapter_absorbs_field_names(self):
        q = C.normalize_question({"qid": "X1", "cat": "gear", "q": "무기 뭐 써?", "profile": {"race": "Human",
                                  "faction": "Alliance", "class": "MAGE", "level": 10}, "needs_tools": "web",
                                  "checks": ["출처를 쓴다"]}, {})
        self.assertEqual((q["id"], q["category"], q["question"], q["needs"]), ("X1", "gear", "무기 뭐 써?", ["web"]))
        self.assertEqual(q["checks"][0]["desc"], "출처를 쓴다")

    def test_select_filters(self):
        qs = C.load_set(SAMPLE)["questions"]
        self.assertEqual([q["id"] for q in C.select(qs, ids="SQ-002,SQ-004")], ["SQ-002", "SQ-004"])
        self.assertEqual([q["id"] for q in C.select(qs, category="other")], ["SQ-006"])
        self.assertTrue(all(q["split"] == "dev" for q in C.select(qs, split="dev")))

    def test_keys_have_set_prefix_and_ids_accept_both(self):
        qs = C.load_set(SAMPLE)["questions"]
        self.assertEqual(qs[0]["key"], "cap-sample:SQ-001")
        self.assertEqual(C.set_prefix(Path("x/eval_capability.json")), "cap")
        self.assertEqual(len(C.select(qs, ids="cap-sample:SQ-001,SQ-002")), 2)

    def test_eval_root_inside_repo_must_be_under_data(self):
        with self.assertRaises(C.EvalWriteError):
            C.eval_root(str(C.REPO / "docs" / "evalout"))
        self.assertEqual(C.eval_root(str(C.REPO / "data" / "x")), (C.REPO / "data" / "x").resolve())

    def test_concurrent_append_keeps_every_line(self):
        import threading
        root = Path(tempfile.mkdtemp())
        try:
            p = root / "history.jsonl"
            ts = [threading.Thread(target=lambda i=i: [C.append_jsonl(p, {"tag": f"t{i}-{k}", "pad": "x" * 2000}, root)
                                                       for k in range(20)]) for i in range(4)]
            [t.start() for t in ts]
            [t.join() for t in ts]
            lines = p.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 80)
            self.assertTrue(all(json.loads(x)["pad"] for x in lines))
            self.assertFalse(Path(str(p) + ".lock").exists())
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_write_guard(self):
        root = Path(tempfile.mkdtemp())
        try:
            C.guard_eval_write(root / "a" / "results.json", root)
            with self.assertRaises(C.EvalWriteError):
                C.guard_eval_write(C.REPO / "data" / "ask" / "profiles" / "x.json", root)
        finally:
            shutil.rmtree(root, ignore_errors=True)


class StateTest(unittest.TestCase):
    def test_talents_allocate_with_need_and_prereq(self):
        alloc = dict(S.allocate_talents(FakeResolver.NODES, 11))
        self.assertEqual(alloc, {1: 5, 2: 3, 3: 3})          # 4 는 need 10 이지만 선행 '다' 가 덜 찍혀 건너뜀
        with self.assertRaises(S.StateError):
            S.allocate_talents(FakeResolver.NODES[:1], 9)

    def test_resolve_fills_placeholders_and_meta(self):
        it = item(state={"quests": [{"id": "<레벨 30~40 퀘스트 4~6개, 러너가 채움>"}, {"id": 77, "done": 1}],
                         "quests_done": [10, 11, 12], "talents": {"spent": {"무기": 8}, "unused": 2},
                         "skills": [{"name": "요리", "rank": 75, "max": 150}], "money": 12345, "note": "설명"})
        ctx, cats, res = S.resolve_state(it, FakeResolver())
        self.assertEqual(len(res["quests"]), 7)
        self.assertTrue(all(q.get("filled") for q in res["quests"][:6]))
        self.assertEqual(ctx["meta"]["quests"][-1], {"id": 77, "title": "퀘스트77", "lv": 30, "done": 1})
        self.assertEqual((ctx["meta"]["talents"], ctx["meta"]["spec"]), (2, "무기"))
        self.assertEqual(ctx["meta"]["profs"], [["요리", 75]])
        self.assertEqual(cats["quests_done"], ["10-12"])
        self.assertEqual(cats["talents"][0], "t,무기,2")
        self.assertNotIn("note", cats)
        self.assertNotIn("quests", item()["profile"]["meta"])     # 원본 프로필을 바꾸지 않는다

    def test_unresolvable_placeholder_skips(self):
        with self.assertRaises(S.StateError):
            S.resolve_state(item(state={"quests": [{"id": "<러너가 채움>"}]}), None)

    def test_build_isolated_profile_and_mcp(self):
        it = item(state={"quests_done": [5, 6], "money": 100})
        b = S.build(it, rep=1, db=Path("x.sqlite"), wiki_dir=None, res=FakeResolver(), verify=False)
        try:
            self.assertTrue(Path(b.tmpdir).is_dir())
            self.assertNotIn(str(C.REPO / "data"), str(b.tmpdir))
            prof = json.loads((Path(b.tmpdir) / f"{b.pid}.json").read_text(encoding="utf-8"))
            self.assertEqual(prof["cats"]["quests_done"]["data"], [5, 6])
            self.assertTrue(any("quests_done" in x for x in b.q["state_index"]))
            self.assertIn("--profile", b.state_mcp["args"])
            self.assertIn(str(Path(b.tmpdir)), b.state_mcp["args"][b.state_mcp["args"].index("--wants") + 1])
            self.assertIn("--profile", b.local_mcp["args"])
            la = b.local_mcp["args"]
            self.assertEqual(la[la.index("--level") + 1], str(b.q["level"]))        # 서버가 플레이어 레벨을 안다
            self.assertNotEqual(b.pid, S.pid_for(it["id"], 0))
        finally:
            b.cleanup()
        self.assertFalse(Path(b.tmpdir).exists())

    def test_state_mcp_reads_synthetic_profile_over_stdio(self):
        import subprocess
        it = item(state={"quests_done": [5, 6], "skills": [{"name": "요리", "rank": 75, "max": 150}]})
        b = S.build(it, db=Path("x.sqlite"), wiki_dir=None, res=FakeResolver(), verify=False)
        try:
            msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize",
                     "params": {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}}},
                    {"jsonrpc": "2.0", "method": "notifications/initialized"},
                    {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "player_state_index", "arguments": {}}},
                    {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                     "params": {"name": "player_state", "arguments": {"category": "skills"}}}]
            cp = subprocess.run([b.state_mcp["command"], *b.state_mcp["args"]], input="".join(json.dumps(m) + "\n" for m in msgs),
                                capture_output=True, text=True, encoding="utf-8", timeout=30,
                                env={**os.environ, **b.state_mcp.get("env", {})})
            out = {d.get("id"): d for d in (json.loads(x) for x in cp.stdout.splitlines() if x.strip())}
            idx = json.dumps(out[2]["result"], ensure_ascii=False)
            self.assertIn("quests_done", idx)
            self.assertIn("요리", json.dumps(out[3]["result"], ensure_ascii=False))
        finally:
            b.cleanup()

    def test_empty_state_has_no_state_mcp(self):
        b = S.build(item(), db=Path("x.sqlite"), wiki_dir=None, res=FakeResolver(), verify=False)
        b.cleanup()
        self.assertIsNone(b.state_mcp)
        self.assertNotIn("state_index", b.q)
        self.assertNotIn("--profile", b.local_mcp["args"])

    @unittest.skipUnless(DB.is_file(), "로컬 DB 없음")
    def test_real_db_injection_is_read_by_wowlocal(self):
        it = item(profile={"race": "Human", "faction": "Alliance", "class": "MAGE", "level": 27, "locale": "koKR",
                           "meta": {"zone": "붉은마루 산맥"}},
                  state={"talents": {"spent": {"냉기": 12}, "unused": 6}, "quests_done": [20]})
        b = S.build(it, db=DB, wiki_dir=None)
        b.cleanup()
        self.assertTrue(b.verify["talents"]["ok"], b.verify)
        self.assertEqual(b.verify["progress"]["done"], 1)


class RunTest(unittest.TestCase):
    def test_run_question_records_fields(self):
        seen = {}

        def ask(q, *, on_event, local_mcp, wiki_mcp, state_mcp, model, timeout):
            seen.update(q=q, state_mcp=state_mcp, timeout=timeout)
            on_event({"type": "mark", "name": "spawn"})
            on_event({"type": "tool_use", "name": "mcp__wowlocal__local_quest"})
            return fake_result(calls=("prefetch.local_place", "mcp__wowlocal__local_quest"))
        it = item(state={"quests_done": [1]})
        r = R.run_question(it, 0, ask_fn=ask, db=Path("x"), wiki_dir=None, model="m", timeout=99, res=FakeResolver())
        self.assertTrue(r["ok"])
        self.assertEqual(r["calls"], ["prefetch.local_place", "mcp__wowlocal__local_quest"])
        self.assertEqual(r["marks"][0]["name"], "spawn")
        self.assertEqual((r["cost_usd"], seen["timeout"]), (0.01, 99))
        self.assertIsNotNone(seen["state_mcp"])
        self.assertEqual(seen["q"]["text"], "질문")
        self.assertEqual(r["report"], {"caveats": []})       # 형태 수렴 측정(headline·sections 수)이 읽는다

    def test_state_error_skips_without_calling(self):
        called = []
        r = R.run_question(item(state={"quests": [{"id": "<러너가 채움>"}]}), 0, ask_fn=lambda *a, **k: called.append(1),
                           db=Path("x"), wiki_dir=None, model="m", timeout=1, res=None)
        self.assertTrue(r["skipped"])
        self.assertFalse(called)

    def test_exception_in_ask_becomes_error_row(self):
        def boom(*a, **k):
            raise RuntimeError("x")
        r = R.run_question(item(), 0, ask_fn=boom, db=Path("x"), wiki_dir=None, model="m", timeout=1, res=FakeResolver())
        self.assertFalse(r["ok"])
        self.assertIn("RuntimeError", r["error"])

    def test_budget_stops_remaining(self):
        items = [item(id=f"T-{i}") for i in range(5)]
        b = R.Budget(0.025)
        rows = R.run_all(items, repeat=1, jobs=1, ask_fn=lambda q, **k: fake_result(cost=0.01), db=Path("x"),
                         wiki_dir=None, model="m", timeout=1, budget=b, log=lambda *_: None)
        self.assertEqual(sum(1 for r in rows if r.get("error") == "budget"), 2)
        self.assertTrue(b.stopped)

    def test_estimate(self):
        e = R.estimate(10, 2, {"n": 0})
        self.assertEqual(e["runs"], 10)
        self.assertAlmostEqual(e["answer_usd"], 10 * R.DEFAULT_COST_USD)
        self.assertEqual(e["basis"], "기본값")

    @unittest.skipUnless(DB.is_file(), "로컬 DB 없음")
    def test_main_writes_results_and_score_history(self):
        root = Path(tempfile.mkdtemp())
        try:
            rc = R.main(["--set", str(SAMPLE), "--ids", "SQ-002,SQ-006", "--tag", "t1", "--eval-root", str(root),
                         "--note", "시험", "--no-load-probe"], ask_fn=lambda q, **k: fake_result(lines=["{m:붉은마루 산맥@30.1,40.2} 근처입니다."],
                                                                           calls=("mcp__wowlocal__local_place",)))
            self.assertEqual(rc, 0)
            doc = json.loads((root / "t1" / "results.json").read_text(encoding="utf-8"))
            self.assertEqual(doc["meta"]["note"], "시험")
            self.assertEqual(len(doc["rows"]), 2)
            judge = lambda prompt, model: {"ok": True, "cost_usd": 0.001, "verdicts": []}  # noqa: E731
            rc = SC.main(["--tag", "t1", "--eval-root", str(root)], judge_fn=judge, lex=None)
            self.assertEqual(rc, 0)
            hist = SC.read_history(root)
            self.assertEqual((hist[0]["tag"], hist[0]["note"]), ("t1", "시험"))
        finally:
            shutil.rmtree(root, ignore_errors=True)


def stalled_result(phase="model"):
    return {"ok": False, "error": "stalled", "stalled": {"phase": phase, "waited_s": 25, "limit_s": 25},
            "tool_events": [], "tool_counts": {}}


class Seq:
    """ask_fn: 정해진 결과를 차례로 돌려준다. on_event 로 마크를 흘린다(성공이면 first_output 도)."""

    def __init__(self, results):
        self.results, self.n = list(results), 0

    def __call__(self, q, *, on_event, **kw):
        r = self.results[min(self.n, len(self.results) - 1)]
        self.n += 1
        on_event({"type": "mark", "name": "spawn"})
        if r.get("ok") or (r.get("stalled") or {}).get("phase") != "model":
            on_event({"type": "mark", "name": "first_output"})
        return r


class InfraTest(unittest.TestCase):
    def run_q(self, seq, retry=2, budget=None):
        return R.run_question(item(), 0, ask_fn=seq, db=Path("x"), wiki_dir=None, model="m", timeout=1, res=FakeResolver(),
                              retry_infra=retry, retry_sleep=0, budget=budget)

    def test_classifier(self):
        base = {"ok": False, "error": "stalled", "stalled": {"phase": "model"}, "marks": [{"name": "spawn"}], "cost_usd": None}
        self.assertTrue(C.is_infra_error(base))
        self.assertFalse(C.is_infra_error(dict(base, marks=[{"name": "spawn"}, {"name": "first_output"}])))
        self.assertFalse(C.is_infra_error(dict(base, stalled={"phase": "tool"})))
        self.assertFalse(C.is_infra_error(dict(base, cost_usd=0.01)))
        self.assertFalse(C.is_infra_error(dict(base, error="timeout")))

    def test_retry_then_success(self):
        seq = Seq([stalled_result(), stalled_result(), fake_result(cost=0.01)])
        r = self.run_q(seq)
        self.assertEqual((r["ok"], r["infra_retries"], r["infra_error"], seq.n), (True, 2, False, 3))
        self.assertEqual(r["cost_usd"], 0.01)

    def test_retry_exhausted_marks_infra(self):
        seq = Seq([stalled_result()])
        r = self.run_q(seq, retry=2)
        self.assertEqual((r["ok"], r["infra_retries"], r["infra_error"], seq.n), (False, 2, True, 3))

    def test_tool_stall_is_not_retried(self):
        seq = Seq([stalled_result("tool"), fake_result()])
        r = self.run_q(seq)
        self.assertEqual((r["ok"], r["infra_retries"], r["infra_error"], seq.n), (False, 0, False, 1))

    def test_retry_respects_budget(self):
        b = R.Budget(0.0)
        r = self.run_q(Seq([stalled_result(), fake_result()]), budget=b)
        self.assertEqual(r["infra_retries"], 0)

    def test_scoring_excludes_infra_and_marks_invalid(self):
        items = {f"k{i}": {"id": f"Q{i}", "question": "q", "needs": [], "checks": []} for i in range(10)}
        rows = [dict(row(), key=f"k{i}", id=f"Q{i}") for i in range(8)]
        rows += [dict(row(ok=False, error="stalled", stalled={"phase": "model"}, marks=[{"name": "spawn"}], cost_usd=None,
                          infra_error=True), key=f"k{i}", id=f"Q{i}") for i in (8, 9)]
        sc = SC.score_results({"items": items, "rows": rows}, judge_fn=lambda p, m: {"ok": True, "verdicts": []},
                              judge_model="m", cache=None)
        ag = sc["agg"]
        self.assertEqual((ag["n"], ag["n_infra"], ag["invalid"]), (8, 2, True))     # 2/10 = 20% > 10%
        self.assertEqual(ag["mean"], 100.0)                                         # 0점으로 넣지 않는다
        self.assertEqual(sc["infra"], ["k8", "k9"])
        self.assertIn("인프라 오류 제외 2문항, 평균은 n=8 기준", SC.infra_banner(ag))
        rows[9] = dict(row(), key="k9", id="Q9")                                    # 1/10 = 10% 는 무효 아님
        sc = SC.score_results({"items": items, "rows": rows}, judge_fn=lambda p, m: {"ok": True, "verdicts": []},
                              judge_model="m", cache=None)
        self.assertEqual((sc["agg"]["n_infra"], sc["agg"]["invalid"]), (1, False))

    def test_old_results_without_flag_are_classified_at_scoring(self):
        r = row(ok=False, error="stalled", stalled={"phase": "model"}, marks=[{"name": "spawn"}], cost_usd=None)
        s = SC.score_row({"checks": [], "needs": []}, r, judge_fn=None, model="m", cache=None)
        self.assertTrue(s["infra_error"] and s["skipped"])

    def test_invalid_run_in_history_md_and_not_baseline(self):
        rows = [{"tag": "bad", "split": "all", "invalid": True, "n_infra": 25, "mean": 38},
                {"tag": "good", "split": "all", "mean": 72}]
        self.assertEqual(SC.pick_baseline(rows)["tag"], "good")
        self.assertIn("무효(환경 오류 다수, 제외 25)", SC.history_md(rows))

    def test_load_probe_parses_and_warns(self):
        class CP:
            def __init__(self, out):
                self.stdout = out

        def fake(cmd, **kw):
            return CP('"claude.exe","1","Console","1","10 K"\n' * 7) if cmd[0] == "tasklist" else CP("42\n")
        ld = R.load_probe(run=fake)
        self.assertEqual((ld["claude_procs"], ld["cpu_pct"], ld["warn"]), (7, 42, True))
        self.assertIn("경고", R.load_line(ld))

        def broken(cmd, **kw):
            raise OSError("x")
        self.assertEqual(R.load_probe(run=broken)["claude_procs"], None)


class SpeedTest(unittest.TestCase):
    def test_remote_counts_and_avoidable(self):
        r = row(calls=["prefetch.mcp__wowlocal__local_place", "WebSearch", "WebFetch", "mcp__wowdb__search",
                       "mcp__wowgame__wow_call", "mcp__wowdb__get_entity"],
                tool_events=[{"name": "WebSearch", "input": '{"query": "WoW Forever ' + "x" * 80 + '"}'},
                             {"name": "mcp__wowdb__search", "input": '{"q": "Stonescale"}'}])
        pm = SP.process_metrics(r, {"expected_gap": "data"}, True)
        self.assertEqual((pm["remote_web"], pm["remote_wowdb"], pm["remote_total"], pm["game_rpc"]), (2, 2, 4, 1))
        self.assertTrue(pm["avoidable_remote"])
        self.assertFalse(pm["local_only"])
        self.assertEqual(len(pm["remote_calls"]), 4)
        self.assertLessEqual(max(len(c["input"]) for c in pm["remote_calls"]), 60)
        self.assertEqual(pm["remote_calls"][1]["name"], "wowdb.search")
        self.assertFalse(SP.process_metrics(r, {"expected_gap": "harness"}, True)["avoidable_remote"])
        lo = SP.process_metrics(row(calls=["mcp__wowlocal__local_quest"]), {"expected_gap": "none"}, True)
        self.assertTrue(lo["local_only"] and not lo["avoidable_remote"])

    def test_schema_rejects_from_field_or_marks_and_cache_ratio(self):
        self.assertEqual(SP.schema_rejects(row(marks=[{"name": "compose_start"}] * 3)), 2)
        self.assertEqual(SP.schema_rejects(row(schema_rejects=1, marks=[{"name": "compose_start"}] * 3)), 1)
        self.assertEqual(SP.cache_ratio({"cache_read_input_tokens": 80, "cache_creation_input_tokens": 10,
                                         "input_tokens": 10}), 0.8)
        self.assertIsNone(SP.cache_ratio(None))

    def test_speed_score_and_no_reward_for_failed_answers(self):
        fast = row(ms=10000, marks=[{"name": "compose_start", "ms": 5000}], turns=3)
        pm = SP.process_metrics(fast, {}, True)
        self.assertEqual(SP.speed_score(fast, pm, 1.0)[0], 100.0)
        slow = row(ms=60000, marks=[{"name": "compose_start", "ms": 30000}] * 3, turns=9,
                   calls=["WebSearch"] * 5)
        sp, parts = SP.speed_score(slow, SP.process_metrics(slow, {}, True), 1.0)
        self.assertLess(sp, 30)
        self.assertEqual(SP.speed_score(fast, pm, 0.25)[0], 50.0)       # C 0.5 미만은 비례해 깎는다
        self.assertEqual(SP.speed_score(row(ok=False), pm, 1.0)[0], 0.0)

    def test_score_row_has_both_axes(self):
        it = {"checks": [{"id": "a", "type": "scope", "desc": "d"}], "needs": [], "question": "q", "expected_gap": "none"}
        s = SC.score_row(it, row(calls=["WebSearch"]), judge_fn=lambda p, m: {"ok": True, "verdicts": [
            {"id": "a", "verdict": "pass", "reason": ""}]}, model="m", cache=None)
        self.assertEqual(s["acc"], 100.0)
        self.assertTrue(0 < s["speed"] < 100)
        self.assertEqual((s["remote_total"], s["avoidable_remote"]), (1, True))
        e = SC.score_row(it, row(ok=False, error="timeout", calls=["WebSearch"]), judge_fn=None, model="m", cache=None)
        self.assertEqual((e["acc"], e["speed"], e["remote_total"]), (0.0, 0.0, 1))

    def test_aggregate_axes_and_top_remote(self):
        def sc(key, split, acc, speed, rem, avoid):
            return {"key": key, "id": key, "rep": 0, "split": split, "category": "quest", "difficulty": 1, "total": acc,
                    "parts": {"C": 1}, "acc": acc, "speed": speed, "remote_total": rem, "avoidable_remote": avoid,
                    "local_only": rem == 0, "remote_calls": [{"name": "WebSearch", "input": "q"}] * rem}
        ag = SC.aggregate(SC.per_question([sc("a", "dev", 80, 60, 3, True), sc("b", "dev", 60, 90, 0, False),
                                           sc("c", "holdout", 70, 50, 1, False)]))
        self.assertEqual((ag["dev_acc"], ag["dev_speed"], ag["holdout_acc"]), (70.0, 75.0, 70.0))
        self.assertEqual((ag["avoidable_remote"], ag["local_only_ratio"]), (1, 0.333))
        self.assertEqual([t["key"] for t in ag["top_remote"]], ["a", "c"])
        self.assertIn("원격 호출 상위", SC.summary_table(ag))
        md = SC.history_md([dict(SC.history_row({"tag": "x"}, ag, "s", 0, "h"), split="all")])
        self.assertIn("| x | 70.0 | 70.0 | 70.0 |", md)

    def test_adopt_rule_a_and_b(self):
        ref = {"dev_acc": 70, "holdout_acc": 70, "dev_speed": 50, "holdout_speed": 50}
        A = SC.adopt_decision
        self.assertEqual(A(dict(ref, dev_acc=73.5, dev_speed=48), ref)[0], "채택")             # (A)
        self.assertEqual(A(dict(ref, dev_acc=73.5, dev_speed=45), ref)[0], "보류")             # speed -5
        self.assertEqual(A(dict(ref, dev_acc=74, holdout_acc=69), ref)[0], "보류")             # holdout acc 하락
        self.assertEqual(A(dict(ref, dev_speed=56, dev_acc=69.5), ref)[0], "채택")             # (B)
        self.assertEqual(A(dict(ref, dev_speed=56, dev_acc=68), ref)[0], "보류")               # acc -2
        self.assertEqual(A(dict(ref, dev_speed=56, holdout_speed=49), ref)[0], "보류")         # holdout speed 하락
        self.assertEqual(A(dict(ref, dev_acc=75, holdout_acc=None), ref)[0], "판정 대기")
        old = SC.axes_of({"dev": 50, "holdout": 40})                                           # 옛 이력 줄
        self.assertEqual((old["dev_acc"], old["dev_speed"]), (50, None))
        self.assertEqual(A(SC.axes_of({"dev": 54, "holdout": 41}), old)[0], "채택")

    def test_stream_tap_reads_usage_and_schema_rejects(self):
        import io
        lines = [json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "s1", "name": "StructuredOutput"}]}}),
                 json.dumps({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "s1", "is_error": True}]}}),
                 json.dumps({"type": "result", "usage": {"input_tokens": 5, "cache_read_input_tokens": 90,
                                                         "cache_creation_input_tokens": 5, "output_tokens": 40}})]

        class FakeProc:
            def __init__(self, *a, **kw):
                self.stdout = io.StringIO("\n".join(lines) + "\n")
                self.returncode = 0

            def wait(self):
                return 0
        tap = R.StreamTap()
        p = tap.popen(real=FakeProc)()
        self.assertEqual(len(list(p.stdout)), 3)
        self.assertEqual(p.wait(), 0)
        self.assertEqual((tap.schema_rejects, tap.usage["cache_read_input_tokens"]), (1, 90))
        self.assertEqual(SP.cache_ratio(tap.usage), 0.9)


def row(**kw):
    r = {"id": "T-1", "rep": 0, "split": "dev", "category": "quest", "difficulty": 1, "ok": True,
         "lines": ["{q:100} 받으세요."], "calls": [], "tool_events": [], "ms": 15000, "cost_usd": 0.01,
         "grounding": {"ratio": 1.0}, "sources": [], "state": {"zone": "엘윈 숲", "profile": {}}}
    r.update(kw)
    return r


class ScoreTest(unittest.TestCase):
    def judge(self, verdicts, calls=None):
        def fn(prompt, model):
            if calls is not None:
                calls.append(prompt)
            return {"ok": True, "cost_usd": 0.002, "verdicts": verdicts}
        return fn

    def test_needs_prefetch_alias_and_character_fields(self):
        r = SC.check_needs(["local_place(name)", "alias:와린이", "player_state:level,zone", "wiki|web"],
                           ["prefetch.local_place", "mcp__wowwiki__wiki_search"])
        self.assertTrue(r["pass"])
        r = SC.check_needs(["local_zone_quests", "player_state:skills"], ["mcp__wowlocal__local_zone_quests"])
        self.assertFalse(r["pass"])
        self.assertEqual(r["score"], 0.5)
        self.assertIsNone(SC.check_needs(["alias:x", "player_state:level"], []))

    def test_state_needs_satisfied_by_injection_paths(self):
        self.assertIsNone(SC.check_needs(["player_state:quests"], []))                     # [진행 중 퀘스트] 블록
        self.assertTrue(SC.check_needs(["player_state:talents"], ["mcp__wowlocal__local_talent"])["pass"])
        self.assertFalse(SC.check_needs(["player_state:skills"], ["mcp__wowlocal__local_recipe"])["pass"])
        # 채점기 판 2: 완료 퀘스트 상태는 local_level_route 로도 대조한다
        self.assertTrue(SC.check_needs(["player_state:quests_done"], ["mcp__wowlocal__local_level_route"])["pass"])
        self.assertEqual(C.SCORER_VERSION, "3")

    def test_gate_ignores_non_prereq_and_non_quest_tools(self):
        lvl = json.dumps({"key_quests": [{"id": 9, "available": False, "reason": "level"}]})
        tal = json.dumps({"nodes": [{"id": 9, "available": False, "reason": "prereq"}]})
        self.assertIsNone(SC.check_gate(["{q:9}"], [{"name": "mcp__wowlocal__local_zone_quests", "body": lvl}]))
        self.assertIsNone(SC.check_gate(["{q:9}"], [{"name": "mcp__wowlocal__local_talent", "body": tal}]))
        self.assertFalse(SC.check_gate(["{q:9} 하세요"], [], {"9": "구"})["pass"])      # 러너가 미리 뽑은 목록

    def test_baseline_skips_filtered_runs(self):
        rows = [{"tag": "dbg", "ids": "CQ-1"}, {"tag": "full", "split": "all"}, {"tag": "x", "split": "dev"}]
        self.assertEqual(SC.pick_baseline(rows)["tag"], "full")
        self.assertEqual(SC.pick_baseline(rows, "x")["tag"], "x")

    def test_rescore_keeps_judge_cost(self):
        root = Path(tempfile.mkdtemp())
        try:
            SC.write_history(root, {"tag": "a", "judge_usd": 0.4})
            SC.write_history(root, {"tag": "a", "judge_usd": 0.0})
            self.assertEqual(SC.read_history(root)[0]["judge_usd"], 0.4)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_tool_call_check_is_rule_based(self):
        chk = {"id": "t", "type": "tool_call", "desc": "local_find_text나 local_search로 찾는다"}
        self.assertTrue(SC.check_tool_desc(chk, ["mcp__wowlocal__local_search"])["pass"])
        self.assertFalse(SC.check_tool_desc(chk, ["WebSearch"])["pass"])
        self.assertIsNone(SC.check_tool_desc({"id": "x", "type": "tool_call", "desc": "도구를 쓴다"}, []))

    def test_negated_tool_names_in_desc_are_not_required(self):
        """채점기 판 3: '~는 ~를 빼므로' 같은 부정·대비 문맥의 도구 이름은 필수 호출로 읽지 않는다."""
        d = "직업 퀘스트를 찾는다(local_zone_quests는 직업 퀘스트를 빼므로 다른 경로가 필요)"
        self.assertEqual(SC.desc_tools(d), [])
        self.assertIsNone(SC.check_tool_desc({"id": "c", "type": "tool_call", "desc": d}, []))
        self.assertEqual(SC.desc_tools("local_zone_quests 대신 local_level_route로 비교한다"), ["local_level_route"])
        self.assertEqual(SC.desc_tools("local_zone_quests 또는 local_level_route로 비교한다"), ["local_zone_quests", "local_level_route"])
        # 긍정 문맥 뒤의 '없으면' 같은 말은 부정으로 읽지 않는다
        self.assertEqual(SC.desc_tools("local_dungeon으로 레벨 범위를 확인하고, 없으면 없다고 말한다"), ["local_dungeon"])
        # 부정 문맥 하나가 같은 설명의 다른 긍정 도구를 가리지 않는다
        r = SC.check_tool_desc({"id": "c", "type": "tool_call", "desc": "local_quest로 찾는다(local_zone_quests는 빼므로 쓰지 않는다)"},
                               ["mcp__wowlocal__local_zone_quests"])
        self.assertFalse(r["pass"])

    def test_filter_verbs_after_tool_name_stay_required(self):
        """'제외'·'대신' 이 필터 동사·부사로 같은 절에 와도(이름 바로 뒤가 는/은·대신·말고 꼴이 아니면) 필수 도구가 사라지지 않는다."""
        self.assertEqual(SC.desc_tools("local_zone_quests로 완료 퀘스트를 제외한 건수를 센다"), ["local_zone_quests"])
        self.assertEqual(SC.desc_tools("local_level_route로 지역을 대신 골라 비교한다"), ["local_level_route"])
        r = SC.check_tool_desc({"id": "c", "type": "tool_call", "desc": "local_zone_quests로 완료 퀘스트를 제외한 건수를 센다"}, [])
        self.assertFalse(r["pass"])
        # CQ-020 현행 동작 유지
        self.assertEqual(SC.desc_tools("직업 퀘스트를 찾는다(local_zone_quests는 직업 퀘스트를 빼므로 다른 경로가 필요)"), [])

    def test_every_set_desc_reads_same_tools_except_cq020(self):
        """세트의 모든 tool_call 체크 중 부정 문맥 규칙으로 필수 도구 목록이 줄어드는 것은 CQ-020 class_quests 하나뿐이다."""
        doc = json.loads((HERE / "bench" / "eval_capability.json").read_text(encoding="utf-8"))
        changed = []
        for q in doc["questions"]:
            for c in q["checks"]:
                if list(dict.fromkeys(SC._TOOL_IN_DESC.findall(c["desc"]))) != SC.desc_tools(c["desc"]):
                    changed.append((q["id"], c["id"]))
        self.assertEqual(changed, [("CQ-020", "class_quests")])

    def test_check_type_routing(self):
        self.assertEqual(set(SC.CHECK_ROUTE), {"tool_call", "gate", "level_fit", "faction_fit", "state_first", "provenance",
                                               "conflict", "no_unsupported_claim", "clarify", "scope", "alias", "category"})
        it = {"checks": [{"id": "c", "type": "category", "desc": "분류가 비지 않는다"},
                         {"id": "g", "type": "gate", "desc": "선행 미충족은 따로 쓴다"}], "needs": [], "question": "q"}
        asked = []
        s = SC.score_row(it, row(plan={"categories": []}, blocked_quests={"100": "막힌"}),
                         judge_fn=self.judge([], asked), model="m", cache=None)
        by = {c["id"]: c for c in s["checks"]}
        self.assertEqual((by["c"]["by"], by["c"]["pass"]), ("rule", False))
        self.assertEqual((by["g"]["by"], by["g"]["pass"]), ("rule", False))   # {q:100} 을 선행 언급 없이 권함
        self.assertNotIn("gate_rule", by)                                       # 문항 gate 항목이 있으면 자동 항목을 따로 넣지 않는다
        self.assertEqual(asked, [])
        s = SC.score_row(it, row(plan={"categories": ["quest"]}, lines=["{q:100}은 선행을 먼저 끝내야 합니다."],
                                 blocked_quests={"100": "막힌"}),
                         judge_fn=self.judge([{"id": "g", "verdict": "pass", "reason": "ok"}], asked), model="m", cache=None)
        by = {c["id"]: c for c in s["checks"]}
        self.assertEqual((by["c"]["pass"], by["g"]["by"], by["g"]["pass"]), (True, "rule+judge", True))
        self.assertIn("100 막힌", asked[0])                                     # 심사에 선행 미충족 목록을 준다

    def test_tool_call_rule_then_judge(self):
        it = {"checks": [{"id": "t", "type": "tool_call", "desc": "local_recipe로 습득 방법을 답한다"}], "needs": [], "question": "q"}
        asked = []
        s = SC.score_row(it, row(calls=["mcp__wowlocal__local_recipe"]),
                         judge_fn=self.judge([{"id": "t", "verdict": "fail", "reason": "습득 방법 없음"}], asked), model="m", cache=None)
        self.assertEqual((s["checks"][0]["by"], s["checks"][0]["pass"]), ("rule+judge", False))
        asked.clear()
        s = SC.score_row(it, row(calls=[]), judge_fn=self.judge([], asked), model="m", cache=None)
        self.assertEqual((s["checks"][0]["by"], s["checks"][0]["pass"], asked), ("rule", False, []))
        s = SC.score_row(it, row(calls=["mcp__wowlocal__local_recipe"]), judge_fn=lambda p, m: {"ok": False, "error": "x"},
                         model="m", cache=None)
        self.assertTrue(s["checks"][0]["pass"])                 # 심사 실패면 도구 규칙 결과로 대신

    def test_gate_rule(self):
        body = json.dumps({"key_quests": [{"id": 100, "name_ko": "막힌 퀘스트", "available": False, "blocked_by": [99]}, {"id": 101, "available": True}]})
        tev = [{"name": "mcp__wowlocal__local_zone_quests", "body": body}]
        self.assertFalse(SC.check_gate(["{q:100} 받으세요."], tev)["pass"])
        self.assertTrue(SC.check_gate(["{q:100}은 선행 퀘스트를 먼저 끝내야 합니다."], tev)["pass"])
        self.assertTrue(SC.check_gate(["{q:101} 받으세요."], tev)["pass"])
        gate_body = json.dumps({"id": 7, "name_ko": "칠", "gate": {"available": False, "reason": "prereq"}})
        self.assertEqual(SC.blocked_quests([{"name": "mcp__wowlocal__local_quest", "body": gate_body}]), {7: "칠"})
        self.assertIsNone(SC.check_gate(["x"], []))

    def test_format_rules(self):
        fr = {f["id"]: f for f in SC.format_rules(row(lines=["센티넬 언덕 (56.3, 47.5)에서 시작", "{q:5}를 하세요"]), "서부 몰락지대")}
        self.assertFalse(fr["no_plain_coords"]["pass"])
        self.assertFalse(fr["tokens"]["pass"])
        fr = {f["id"]: f for f in SC.format_rules(row(lines=["무조건 냉기 찍으세요"]), None)}
        self.assertFalse(fr["no_unsourced_assert"]["pass"])
        fr = {f["id"]: f for f in SC.format_rules(row(lines=["무조건 냉기 찍으세요"], calls=["WebSearch"]), None)}
        self.assertTrue(fr["no_unsourced_assert"]["pass"])
        self.assertTrue(all(f["pass"] for f in SC.format_rules(row(lines=["{m:엘윈 숲@30.1,40.2}, {q:5}: 진행"]), None)))

    def test_score_composition_and_failures(self):
        it = {"checks": [{"id": "a", "type": "state_first", "desc": "되묻지 않는다"}], "needs": [], "question": "q"}
        s = SC.score_row(it, row(), judge_fn=self.judge([{"id": "a", "verdict": "pass", "reason": "ok"}]), model="m", cache=None)
        self.assertEqual(s["total"], 100.0)
        s = SC.score_row(it, row(), judge_fn=self.judge([{"id": "a", "verdict": "fail", "reason": "no"}]), model="m", cache=None)
        self.assertEqual(s["total"], 25.0)                        # 근거 15 + 형식 10, 지연·비용은 C=0 이라 0
        s = SC.score_row(it, row(grounding={"ratio": None}), judge_fn=self.judge([{"id": "a", "verdict": "pass", "reason": ""}]),
                         model="m", cache=None)
        self.assertEqual((s["parts"]["G"], s["total"]), (None, 100.0))   # 근거 없음 → 다시 정규화
        s = SC.score_row(it, row(ok=False, error="timeout"), judge_fn=self.judge([]), model="m", cache=None)
        self.assertEqual(s["total"], 0.0)
        s = SC.score_row(it, row(ms=200000, cost_usd=0.5), judge_fn=self.judge([{"id": "a", "verdict": "unclear",
                         "reason": ""}]), model="m", cache=None)
        self.assertEqual(s["parts"]["C"], 0.5)
        self.assertAlmostEqual(s["total"], (60 * 0.5 + 15 + 10) / 100 * 100)

    def test_judge_failure_is_not_scored_as_fail(self):
        it = {"checks": [{"id": "a", "type": "scope", "desc": "d"}], "needs": [], "question": "q"}
        s = SC.score_row(it, row(), judge_fn=lambda p, m: {"ok": False, "error": "timeout"}, model="m", cache=None)
        self.assertTrue(s["skipped"])

    def test_judge_prompt_has_no_set_metadata(self):
        it = {"question": "질문", "checks": [], "needs": [], "expected_gap": "SECRET_GAP", "note": "SECRET_NOTE",
              "source": "SECRET_SRC"}
        p = SC.judge_prompt(it, row(state={"zone": "엘윈 숲", "profile": {"race": "Human"}, "money_copper": 5}),
                            ["줄"], [{"id": "a", "type": "t", "desc": "d"}])
        for s in ("SECRET_GAP", "SECRET_NOTE", "SECRET_SRC"):
            self.assertNotIn(s, p)
        self.assertIn("money_copper", p)

    def test_judge_cache_and_consistency(self):
        root = Path(tempfile.mkdtemp())
        try:
            calls = []
            doc = {"items": {"T-1": {"id": "T-1", "question": "q", "needs": [], "checks": [{"id": "a", "type": "scope", "desc": "d"}]}},
                   "rows": [row()]}
            cache = SC.JudgeCache(root / "judge_cache.jsonl", root)
            j = self.judge([{"id": "a", "verdict": "pass", "reason": ""}], calls)
            SC.score_results(doc, judge_fn=j, judge_model="m", cache=cache)
            SC.score_results(doc, judge_fn=j, judge_model="m", cache=SC.JudgeCache(root / "judge_cache.jsonl", root))
            self.assertEqual(len(calls), 1)                      # 두 번째는 디스크 캐시
            a = SC.score_results(doc, judge_fn=j, judge_model="m", cache=None, use_cache=False)
            b = SC.score_results(doc, judge_fn=self.judge([{"id": "a", "verdict": "fail", "reason": ""}]), judge_model="m",
                                 cache=None, use_cache=False)
            cs = SC.consistency(a, b)
            self.assertEqual((cs["n_verdicts"], cs["agree"]), (1, 0))
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_aggregate_repeat_sd_and_splits(self):
        scored = [{"id": "A", "rep": 0, "split": "dev", "category": "other:x", "difficulty": 1, "total": 50, "parts": {"C": 1}},
                  {"id": "A", "rep": 1, "split": "dev", "category": "other:x", "difficulty": 1, "total": 70, "parts": {"C": 1}},
                  {"id": "B", "rep": 0, "split": "holdout", "category": "quest", "difficulty": 2, "total": 20, "parts": {"C": 0}},
                  {"id": "C", "skipped": True}]
        ag = SC.aggregate(SC.per_question(scored))
        self.assertEqual((ag["n"], ag["dev"], ag["holdout"], ag["mean"]), (2, 60.0, 20.0, 40.0))
        self.assertEqual(ag["by_category"], {"other": 60.0, "quest": 20.0})
        self.assertEqual(ag["repeat_sd_mean"], 10.0)

    def test_history_md_has_scores_and_notes_only(self):
        rows = [{"tag": "b", "note": "기준선", "mean": 50, "dev": 50, "holdout": 40, "set_hash": "h", "scorer": "1",
                 "judge_model": "s", "by_category": {"quest": 50}},
                {"tag": "c", "note": "프롬프트 수정", "mean": 55, "dev": 58, "holdout": 41, "set_hash": "h2", "scorer": "1",
                 "judge_model": "s", "by_category": {"quest": 55}}]
        md = SC.history_md(rows)
        self.assertIn("프롬프트 수정", md)
        self.assertIn("+8.0", md)
        self.assertIn("≠", md)

    def test_history_rewrites_same_tag(self):
        root = Path(tempfile.mkdtemp())
        try:
            SC.write_history(root, {"tag": "a", "mean": 1})
            SC.write_history(root, {"tag": "a", "mean": 2})
            self.assertEqual([r["mean"] for r in SC.read_history(root)], [2])
        finally:
            shutil.rmtree(root, ignore_errors=True)


class ReportTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_zero_runs_lists_all_questions(self):
        st = C.load_set(SAMPLE)
        html = H.render_html(H.build_data(st, self.root))
        for q in st["questions"]:
            self.assertIn(q["id"], html)
        self.assertNotIn(' style="', html)

    def _one_run(self):
        st = C.load_set(SAMPLE)
        qid = st["questions"][0]["key"]
        self.assertTrue(qid.startswith("cap-sample:"))
        (self.root / "r1").mkdir()
        (self.root / "r1" / "results.json").write_text(json.dumps({"rows": [
            {"key": qid, "id": "SQ-001", "rep": 0, "lines": ["ANSWER_LINE_TEXT </script>"], "calls": []}]}), encoding="utf-8")
        (self.root / "r1" / "scores.json").write_text(json.dumps({
            "questions": {qid: {"mean": 70, "sd": None, "n": 1, "C": 0.7}},
            "rows": [{"key": qid, "id": "SQ-001", "rep": 0, "total": 70, "parts": {}, "checks": [
                {"id": "x", "by": "judge", "verdict": "pass", "reason": "r", "evidence": "EVIDENCE_QUOTE"}]}]}), encoding="utf-8")
        SC.write_history(self.root, {"tag": "r1", "note": "n", "mean": 70, "dev": 70, "holdout": None, "set_hash": st["hash"],
                                     "by_category": {"growth": 70}})
        return st

    def test_answers_absent_unless_requested(self):
        st = self._one_run()
        html = H.render_html(H.build_data(st, self.root, with_answers=False))
        self.assertNotIn("ANSWER_LINE_TEXT", html)
        self.assertNotIn("EVIDENCE_QUOTE", html)
        html = H.render_html(H.build_data(st, self.root, with_answers=True))
        self.assertIn("ANSWER_LINE_TEXT", html)
        self.assertNotIn("ANSWER_LINE_TEXT </script>", html)      # '<' 이스케이프
        self.assertEqual(html.count("</script>"), 2)

    def test_main_writes_report(self):
        self._one_run()
        rc = H.main(["--set", str(SAMPLE), "--eval-root", str(self.root)])
        self.assertEqual(rc, 0)
        self.assertTrue((self.root / "report.html").is_file())



class WowfIoIsRemote(unittest.TestCase):
    """wowf_io_lookup 은 wowlocal 접두지만 외부 사이트(wowf.io) 요청이다: 원격으로 세고 로컬 증거로 분류하지 않는다(docs/14 37절)."""
    NAME = "mcp__wowlocal__wowf_io_lookup"

    def test_eval_speed_counts_remote(self):
        r = {"calls": [self.NAME, "mcp__wowlocal__local_catalog"], "tool_events": [{"name": self.NAME, "input": '{"path":"/ko/level-up/mounts"}'}]}
        pm = SP.process_metrics(r, {"expected_gap": "data"}, True)
        self.assertEqual((pm["remote_total"], pm["remote_wowf_io"], pm["remote_web"], pm["remote_wowdb"]), (1, 1, 0, 0))
        self.assertFalse(pm["local_only"])
        self.assertTrue(pm["avoidable_remote"])
        self.assertEqual([c["name"] for c in pm["remote_calls"]], ["wowf.io"])
        pm = SP.process_metrics({"calls": ["mcp__wowlocal__local_catalog"]}, {"expected_gap": "data"}, True)
        self.assertEqual((pm["remote_total"], pm["remote_wowf_io"]), (0, 0))

    def test_sources_and_grounding_and_progress(self):
        import bench_sources as BS
        import wask.grounding as gr
        import wask.progress as PG
        for src_of in (BS.src_of, gr.src_of):
            self.assertEqual(src_of(self.NAME), "wowf.io")
            self.assertEqual(src_of("mcp__wowlocal__local_quest"), "local")
        self.assertEqual(PG._stage_of(self.NAME), ("web", "wowf.io 확인"))
        self.assertEqual(PG._stage_of("mcp__wowlocal__local_quest")[1], "로컬 DB 조회")


if __name__ == "__main__":
    unittest.main()
