"""계약 22(빠른 답 폐지, 진행 단계·확인된 사실) 서비스 테스트. 가짜 runner 가 진행 이벤트와 도구 결과 본문을 낸다."""
import json
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wask.service as sv  # noqa: E402
import wask.slots as sl  # noqa: E402
from test_service import BASE_Q, SID, QC, Env, LuaRuntime, lua_load, read_slot  # noqa: E402

ASK = {**BASE_Q, "intent": "ask"}
FACT = {"text": "아우버다인: 어둠의 해안의 얼라이언스 마을 (자료: 로컬 DB)", "kind": "place", "src": "local",
        "ref": {"k": "m", "n": "아우버다인", "ko": "아우버다인", "map": 1439, "x": 37.0, "y": 44.0}}


def slot(e, n=1):
    for _ in range(50):
        try:
            if LuaRuntime:
                return lua_load(e.store.root / f"WowfAskSlot{n:03d}" / "Data.lua", f"{n:03d}")
            txt = read_slot(e.store.root, n)
            return {"status": txt.split('status = "', 1)[1].split('"', 1)[0], "_raw": txt}
        except PermissionError:
            time.sleep(0.02)


def make_ask(steps, result, delay=0.0, facts_on=True):
    """steps: [(tool_name, sleep)], 각 도구 뒤에 tool_result(body). result: 최종 반환."""
    def ask_fn(q, on_event=None, **_kw):
        for i, (name, sl_) in enumerate(steps):
            if on_event:
                on_event({"type": "tool_use", "id": f"t{i}", "name": name, "input": "(가짜)"})
            time.sleep(sl_)
            if on_event:
                on_event({"type": "tool_result", "id": f"t{i}", "ok": True, "bytes": 10,
                          "body": json.dumps({"fact": i}) if facts_on else None})
        time.sleep(delay)
        return dict(result)
    return ask_fn


def fake_facts(tool_name, body, ctx):
    return [FACT] if "wowlocal" in tool_name else []


class ProgressTest(unittest.TestCase):
    def setUp(self):
        self._orig = sv.facts_from_tool_result
        sv.facts_from_tool_result = fake_facts
        self.e = Env()
        self.e.svc._pass_events = True
        self.sub = self.e.svc.bus.subscribe()
        self.addCleanup(self.e.close)

    def tearDown(self):
        sv.facts_from_tool_result = self._orig

    def ask(self, n=1, slot_n=1):
        self.e.frame("Q", **ASK, text="아우버다인 어디", qid=f"{QC}-{n:03d}", slot=str(slot_n))

    def test_default_single_and_initial_plan_record(self):
        self.assertFalse(self.e.svc.fast_enabled)
        calls = []

        def ask_fn(q, on_event=None, tier="deep", **_kw):
            calls.append(tier)
            time.sleep(0.4)
            return {"ok": True, "lines": ["답"], "conf": "low", "src": "x"}
        self.e.svc.ask_fn = ask_fn
        self.ask()
        self.e.svc.poll_once()
        rec = slot(self.e, 1)
        self.assertEqual(rec["status"], "part")                       # 첫 폴링 전 '질문 분석' 레코드
        if LuaRuntime:
            self.assertEqual(rec["progress"]["stage"], "plan")
            self.assertEqual(slot(self.e, sv.WINDOW_MULTI)["status"], "part")   # ask 윈도우(48)
            self.assertNotIn("answers", rec)
        self.e.svc.jobs.join()
        self.assertEqual(calls, ["deep"])                             # 기본은 깊은 답 하나
        self.assertEqual(slot(self.e, 1)["status"], "ok")

    def test_stage_and_facts_updates(self):
        self.e.svc.ask_fn = make_ask([("mcp__wowlocal__local_search", 0.1), ("WebSearch", 1.7), ("WebFetch", 0.1)],
                                     {"ok": True, "lines": ["최종 답"], "conf": "mid", "src": "x"}, delay=1.7)
        self.ask()
        self.e.svc.poll_once()
        got = []
        end = time.time() + 6
        while time.time() < end and self.e.svc.jobs.unfinished_tasks:
            r = slot(self.e, 1)
            if r["status"] == "part" and LuaRuntime and r.get("progress", {}).get("stage") != "plan":
                got.append(r)
            time.sleep(0.05)
        self.e.svc.jobs.join()
        if LuaRuntime:
            self.assertTrue(got)
            last = got[-1]
            self.assertEqual(last["facts"][0]["text"], FACT["text"])
            self.assertEqual(last["factrefs"][0]["k"], "m")
            self.assertIn(last["progress"]["stage"], ("lookup", "web", "think"))
            self.assertTrue(last["steps"])
        d = self.e.svc.get_query("K7R4XQ-001")
        # 진행 기록은 질문 분석(plan)부터 시작하고, 도구 결과가 돌아온 뒤의 모델 추론(think)은 도구 단계와 따로 기록된다
        stages = [x["stage"] for x in d["progress_log"]]
        self.assertEqual(stages[0], "plan")
        self.assertEqual([s for s in stages if s != "think"][:3], ["plan", "lookup", "web"])
        self.assertEqual([x["n"] for x in d["progress_log"]], list(range(1, len(stages) + 1)))
        self.assertEqual(d["facts"][0], {"text": FACT["text"], "kind": "place", "src": "local"})
        self.assertIn("m:아우버다인@37.0,44.0", d["entities"])            # 사실 속 엔티티 → 배지
        self.assertEqual((d["status"], d["progress"], d["demoted"]), ("done", None, False))
        self.assertIsInstance(d["ttff_ms"], int)
        evs = self.sub.get_all(0.01)
        pe = [x for k, x in evs if k == "progress"]
        self.assertTrue(pe and set(pe[0]) >= {"qid", "stage", "label", "n", "ms", "facts", "steps"})
        qs = [x for k, x in evs if k == "query" and x["status"] == "part"]
        self.assertTrue(qs and qs[-1]["progress"]["stage"] in ("lookup", "web", "think") and "ttff_ms" in qs[-1]
                        and "demoted" in qs[-1])
        logs = "\n".join(self.e.out)
        self.assertIn("단계: 로컬 DB 조회", logs)
        self.assertNotIn("아우버다인 어디", logs)                       # 질문 원문 금지
        self.assertEqual(slot(self.e, 1)["status"], "ok")
        self.assertEqual(self.e.svc.state()["tiers"]["ttff"]["n"], 1)

    def test_progress_write_coalesced(self):
        writes = []
        orig = self.e.svc._write_progress_record
        self.e.svc._write_progress_record = lambda *a, **k: (writes.append(time.monotonic()), orig(*a, **k))
        self.e.svc.ask_fn = make_ask([("mcp__wowlocal__a", 0.05), ("WebSearch", 0.05), ("WebFetch", 0.05),
                                      ("mcp__wowfstate__x", 0.05)], {"ok": True, "lines": ["답"], "conf": "low"}, delay=1.8)
        self.ask()
        self.e.settle()
        gaps = [b - a for a, b in zip(writes[1:], writes[2:])]           # 첫 기록(plan)은 질의 시작 즉시
        self.assertTrue(all(g >= 1.4 for g in gaps), gaps)
        self.assertLessEqual(len(writes), 4)

    def test_timeout_fallback_with_facts(self):
        self.e.svc.ask_fn = make_ask([("mcp__wowlocal__local_npc", 0.05)], {"ok": False, "error": "timeout"})
        self.ask()
        self.e.settle()
        rec = slot(self.e, 1)
        self.assertEqual(rec["status"], "ok")
        if LuaRuntime:
            self.assertEqual(rec["err"], "deep_timeout")
            self.assertEqual(rec["lines"], [sv.FALLBACK_HEAD, FACT["text"]])
            self.assertEqual(rec["conf"], "low")
            self.assertEqual(rec["refs"][0]["k"], "m")
        self.assertEqual(self.e.svc.state()["tiers"]["deep_timeout_rate"], 1.0)
        self.assertFalse([k for k in self.e.cache.data if k.startswith("ask|")])

    def test_timeout_without_facts_is_error(self):
        self.e.svc.ask_fn = make_ask([("WebSearch", 0.05)], {"ok": False, "error": "timeout"})
        self.ask()
        self.e.settle()
        self.assertEqual(slot(self.e, 1)["status"], "error")
        self.assertIn('err = "timeout"', read_slot(self.e.store.root, 1))

    def test_demote_no_tools(self):
        self.e.svc.ask_fn = make_ask([], {"ok": True, "lines": ["기억으로 단정"], "conf": "high"})
        self.ask()
        self.e.settle()
        self.assertIn('conf = "low"', read_slot(self.e.store.root, 1))
        self.assertTrue(self.e.svc.get_query("K7R4XQ-001")["demoted"])
        self.e.svc.ask_fn = make_ask([("WebSearch", 0.01)], {"ok": True, "lines": ["근거 있음"], "conf": "high"})
        self.e.frame("RESET")
        self.e.svc.poll_once()
        self.e.frame("Q", **ASK, text="다른 질문", qid=f"{QC}-002", slot="30")
        self.e.settle()
        self.assertIn('conf = "high"', read_slot(self.e.store.root, 30))

    def test_fast_answer_option_keeps_parallel(self):
        self.e.svc.fast_enabled = True                                 # --fast-answer
        self.e.svc.ask_fn = sv.make_fake_ask(delay=0.5, fast_delay=0.05)
        self.ask()
        self.e.settle()
        if LuaRuntime:
            self.assertEqual([a["tier"] for a in slot(self.e, 1)["answers"]], ["fast", "deep"])
        self.assertIn("--fast-answer", open(sv.__file__, encoding="utf-8").read())

    def test_record_size_limit(self):
        facts = [{"text": "가" * 160, "kind": "x", "src": "local"}] * 6
        refs = [{"k": "i", "id": i, "n": "N" * 60, "ko": "가" * 60} for i in range(16)]
        rec = {"status": "part", "qid": "q", "progress": {"stage": "web", "label": "웹에서 검색", "n": 3, "ms": 1},
               "steps": ["질문 분석"] * 6, "facts": facts, "factrefs": refs, "lines": ["나" * 700] * 16}
        out = sl.fit_record(1, rec, limit=9000)
        self.assertLessEqual(len(sl.render_data(1, out).encode()), 9000)


if __name__ == "__main__":
    unittest.main()
