"""대시보드 파이프라인용 호출 구간 기록(service._record_call). 모델 호출 없음."""
import sys
import time
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wask.prefetch as pf  # noqa: E402
import wask.service as sv  # noqa: E402
import test_dashboard as td  # noqa: E402


def dummy():
    return types.SimpleNamespace(CALLS_MAX=sv.AskService.CALLS_MAX)


def rec_started(sec_ago):
    return {"t_recv": time.time() - sec_ago, "calls": []}


class RecordCallTest(unittest.TestCase):
    def test_use_then_result_makes_a_span(self):
        rec = rec_started(5)
        sv.AskService._record_call(dummy(), rec, {"type": "tool_use", "id": "t1", "name": "wowdb.search"})
        time.sleep(0.02)
        sv.AskService._record_call(dummy(), rec, {"type": "tool_result", "id": "t1", "ok": True, "bytes": 321})
        (c,) = rec["calls"]
        self.assertEqual((c["name"], c["tier"], c["ok"], c["bytes"]), ("wowdb.search", "deep", True, 321))
        self.assertGreaterEqual(c["t1"], c["t0"])
        self.assertGreaterEqual(c["t0"], 4.9)                    # 접수 5초 뒤 시작한 호출
        self.assertNotIn("input", c)                              # 입력과 결과 본문은 저장하지 않는다

    def test_failed_result_and_unknown_id(self):
        rec = rec_started(1)
        sv.AskService._record_call(dummy(), rec, {"type": "tool_use", "id": "a", "name": "x"})
        sv.AskService._record_call(dummy(), rec, {"type": "tool_result", "id": "zzz", "ok": True})   # 모르는 id 는 무시
        sv.AskService._record_call(dummy(), rec, {"type": "tool_result", "id": "a", "ok": False})
        self.assertEqual([c["ok"] for c in rec["calls"]], [False])

    def test_prefetch_calls_are_parallel_from_a_common_start(self):
        rec = rec_started(2.0)
        base = {"prefetch": True, "pf_ms": 500}
        for i, ms in enumerate((300, 500, 120)):
            sv.AskService._record_call(dummy(), rec, {"type": "tool_use", "id": f"p{i}", "name": f"prefetch.t{i}", "ms": ms, **base})
            sv.AskService._record_call(dummy(), rec, {"type": "tool_result", "id": f"p{i}", "ok": True, "bytes": 9, "ms": ms, **base})
        starts = {c["t0"] for c in rec["calls"]}
        self.assertEqual(len(starts), 1)                          # 같은 시작 시각(병렬)
        self.assertTrue(all(c["tier"] == "prefetch" and c["pf"] for c in rec["calls"]))
        self.assertEqual([round(c["t1"] - c["t0"], 2) for c in rec["calls"]], [0.3, 0.5, 0.12])
        self.assertTrue(all(c["ok"] for c in rec["calls"]))       # 결과 이벤트가 끝 시각을 덮어쓰지 않는다

    def test_cap(self):
        rec = rec_started(1)
        for i in range(sv.AskService.CALLS_MAX + 10):
            sv.AskService._record_call(dummy(), rec, {"type": "tool_use", "id": f"c{i}", "name": "n"})
        self.assertEqual(len(rec["calls"]), sv.AskService.CALLS_MAX)


class PrefetchEventsTest(unittest.TestCase):
    def test_events_carry_ms_and_total(self):
        r = pf.PrefetchResult(ms=700, calls=[pf.Call(tool="mcp__wowlocal__local_place", args={"name": "x"}, entity="x", ok=True,
                                                     body="{}", ms=250, done=True)])
        use, res = r.events()
        self.assertEqual((use["ms"], use["pf_ms"], res["ms"], res["pf_ms"]), (250, 700, 250, 700))
        self.assertTrue(use["prefetch"] and res["prefetch"])


class ServiceWiringTest(unittest.TestCase):
    def test_calls_exposed_in_query_detail_and_structured_output_not_recorded(self):
        e = td.Env()
        try:
            e.frame("Q", **td.Q, qid=f"{td.QC}-001", slot="1")
            e.settle()
            svc = e.svc
            rec = next(iter(svc._recs.values()))
            svc._on_event(rec, {"type": "tool_use", "id": "w1", "name": "wowdb.search"})
            svc._on_event(rec, {"type": "tool_result", "id": "w1", "ok": True, "bytes": 5})
            svc._on_event(rec, {"type": "tool_use", "id": "so", "name": "StructuredOutput"})
            detail = svc.get_query(rec["qid"])
            names = [c["name"] for c in detail["calls"]]
            self.assertIn("wowdb.search", names)
            self.assertNotIn("StructuredOutput", names)
            self.assertEqual(rec["stages"][-1]["name"], "compose")
        finally:
            e.close()


if __name__ == "__main__":
    unittest.main()
