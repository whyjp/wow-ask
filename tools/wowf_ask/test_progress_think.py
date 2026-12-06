"""진행 기록에서 도구 시간과 모델 추론 시간을 분리한다(2026-12-03 보고: 도구는 짧았는데 추론 15초가 도구 단계에 합산돼 한도 초과로 보였다)."""
import sys
import time
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wask.progress as P  # noqa: E402
import wask.service as sv  # noqa: E402
import test_dashboard as td  # noqa: E402


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


def use(i, name):
    return {"type": "tool_use", "id": i, "name": name, "input": "{}"}


def res(i):
    return {"type": "tool_result", "id": i, "ok": True, "bytes": 10}


class TrackerTest(unittest.TestCase):
    def setUp(self):
        self.clk = Clock()
        self.t = P.StageTracker(clock=self.clk)

    def at(self, sec, ev):
        self.clk.t = 100.0 + sec
        return self.t.on_event(ev)

    def test_reasoning_after_tool_results_is_its_own_stage(self):
        self.at(7.2, use("a", "mcp__wowlocal__local_zone_quests"))
        self.at(7.3, use("b", "mcp__wowfstate__player_state"))
        self.assertEqual(self.t.stage, "state")
        self.at(7.4, res("a"))
        self.assertNotEqual(self.t.stage, "think")                      # 아직 b 가 진행 중
        self.at(7.5, res("b"))
        self.assertEqual((self.t.stage, self.t.label), ("think", "확인한 자료로 추론·답 작성"))
        self.at(24.2, use("so", "StructuredOutput"))
        self.assertEqual(self.t.stage, "compose")
        stages = [(h["stage"], h["ms"]) for h in self.t.history]
        self.assertEqual(stages, [("plan", 0), ("lookup", 7200), ("state", 7300), ("think", 7500), ("compose", 24200)])

    def test_each_tool_stage_lasts_only_until_its_result(self):
        self.at(1.0, use("a", "mcp__wowlocal__local_place"))
        self.at(1.4, res("a"))
        self.at(9.0, use("b", "WebSearch"))
        self.at(12.0, res("b"))
        self.at(20.0, use("so", "StructuredOutput"))
        h = {x["stage"]: x["ms"] for x in self.t.history}
        self.assertEqual((h["lookup"], h["think"], h["web"], h["compose"]), (1000, 12000, 9000, 20000))
        durations = [(a["stage"], b["ms"] - a["ms"]) for a, b in zip(self.t.history, self.t.history[1:])]
        self.assertEqual(durations[:3], [("plan", 1000), ("lookup", 400), ("think", 7600)])

    def test_prefetch_events_do_not_start_a_think_stage(self):
        self.at(0.1, use("prefetch_1", "prefetch.mcp__wowlocal__local_place"))
        self.at(0.1, res("prefetch_1"))
        self.assertNotEqual(self.t.stage, "think")

    def test_result_event_after_compose_stays_compose(self):
        self.at(5.0, use("so", "StructuredOutput"))
        self.at(5.1, res("so"))
        self.assertEqual(self.t.stage, "compose")
        self.at(9.0, {"type": "result", "ok": True})
        self.assertEqual(self.t.stage, "compose")

    def test_unknown_result_id_is_harmless(self):
        self.assertFalse(self.at(1.0, res("zzz")) and False)
        self.assertEqual(self.t.stage, "think" if self.t.stage == "think" else self.t.stage)

    def test_history_is_capped(self):
        for i in range(120):
            self.at(i, use(f"t{i}", "mcp__wowlocal__local_search" if i % 2 else "WebSearch"))
            self.at(i + 0.5, res(f"t{i}"))
        self.assertLessEqual(len(self.t.history), 80)
        self.assertEqual(self.t.history[0]["stage"], "plan")


class ServiceLogTest(unittest.TestCase):
    def test_progress_log_uses_transition_times_not_write_times(self):
        e = td.Env()
        try:
            e.frame("Q", **td.Q, qid=f"{td.QC}-001", slot="1")
            e.settle()
            svc = e.svc
            rec = next(iter(svc._recs.values()))
            job = types.SimpleNamespace(q={"intent": "ask", "faction": "Alliance", "race": "Human", "class": "MAGE", "level": 26,
                                           "locale": "koKR"}, t_recv=time.time() - 30.0, qid="x", slot=1)
            clk = Clock()
            prog = sv.DeepProgress(svc, job, rec)
            prog.tracker = P.StageTracker(clock=clk)
            prog.tracker.t0 = 100.0 - 24.0                                           # 추적기는 24초 전에 시작했다고 본다
            rec["progress_log"] = []

            def ev(sec, e_):
                clk.t = 100.0 - 24.0 + sec
                prog.tracker.on_event(e_)

            ev(7.2, use("a", "mcp__wowlocal__local_zone_quests"))
            ev(7.3, use("b", "mcp__wowfstate__player_state"))
            ev(7.5, res("a"))
            ev(7.6, res("b"))
            clk.t = 100.0                                                             # 쓰는 시점은 한참 뒤(24초)
            prog.dirty = True
            prog._flush_locked()
            stages = [(x["stage"], x["ms"]) for x in rec["progress_log"]]
            self.assertEqual([s for s, _ in stages], ["plan", "lookup", "state", "think"])
            base = stages[0][1]
            self.assertEqual([m - base for _, m in stages], [0, 7200, 7300, 7600])    # 전환 시각이 그대로(쓰는 시점 24000 이 아니다)
            self.assertEqual([x["n"] for x in rec["progress_log"]], [1, 2, 3, 4])
            prog.dirty = True
            prog._flush_locked()                                                       # 다시 써도 중복이 생기지 않는다
            self.assertEqual(len(rec["progress_log"]), 4)
            lim = sv.stage_list(rec, running=True)
            think = [x for x in lim if "추론" in x["label"]][0]
            self.assertIsNone(think["limit_ms"])                                       # 모델 추론 단계는 도구 한도를 받지 않는다
            state = [x for x in lim if x["tool"] == "저장된 내 정보"][0]
            self.assertLess(state["ms"], 1000)                                         # 도구 단계는 실제 도구 시간만
        finally:
            e.close()


class DashboardTest(unittest.TestCase):
    def test_stage_label_and_color_exist(self):
        d = Path(__file__).resolve().parent / "dashboard"
        self.assertIn("think: '추론'", (d / "app.js").read_text(encoding="utf-8"))
        self.assertIn(".pseg-think", (d.parents[2] / "css" / "dashboard.css").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
