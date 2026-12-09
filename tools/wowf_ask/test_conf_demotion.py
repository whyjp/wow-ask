"""근거 없는 답의 신뢰도 강등(계약 22): 러너(demote_conf)와 서비스의 두 입구가 갈리는 입력의 최종 동작을 고정한다(docs/36a 7절).

러너는 모델 도구 호출 수(tool_counts)와 사전 조회 성공 수(prefetch.n_ok)로, 서비스는 기록된 도구 이벤트 수와 진행 추적기 수로 센다.
두 입구는 같은 규칙(근거가 0 이고 conf 가 mid/high 면 low)을 쓰고 입력만 다르다.
"""
import os as _os_agy
_os_agy.environ.setdefault("WASK_ENABLE_AGY", "1")   # agy 경로는 기본 꺼짐(routes.OPT_IN). 시험은 켠 상태에서 돈다
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wask.claude_runner as cr  # noqa: E402
import wask.service as sv  # noqa: E402
from test_progress_svc import ASK, QC, fake_facts, slot  # noqa: E402
from test_service import Env, LuaRuntime, read_slot  # noqa: E402


class RunnerDemoteTest(unittest.TestCase):
    def res(self, conf="high", tool_counts=None, n_ok=None, ok=True, **kw):
        r = {"ok": ok, "conf": conf, "lines": ["답"], **kw}
        if tool_counts is not None:
            r["tool_counts"] = tool_counts
        if n_ok is not None:
            r["prefetch"] = {"n_ok": n_ok}
        return r

    def test_no_evidence_demotes_with_marks(self):
        r = cr.demote_conf(self.res(tool_counts={}))
        self.assertEqual((r["conf"], r["conf_from"], r["conf_demoted"]), ("low", "high", True))
        self.assertEqual(cr.demote_conf(self.res("mid", {}))["conf"], "low")

    def test_inputs_that_keep_conf(self):
        for r in (self.res(tool_counts={"WebSearch": 1}),             # 모델 도구 호출 있음
                  self.res(tool_counts={}, n_ok=1),                   # 사전 조회 성공만 있음
                  self.res(),                                         # tool_counts 없음(비스트리밍)
                  self.res("low", {}),                                # 이미 low
                  self.res(tool_counts={}, ok=False)):                # 실패 결과
            before = dict(r)
            self.assertEqual(cr.demote_conf(r), before)
            self.assertNotIn("conf_demoted", r)

    def test_prefetch_failures_only_still_demotes(self):
        self.assertEqual(cr.demote_conf(self.res(tool_counts={}, n_ok=0))["conf"], "low")

    def test_bodyless_tool_results_are_not_evidence(self):
        """G2: 본문 없는 도구 결과(빈 결과, 오류, 빈 본문)만 있으면 호출이 있어도 근거가 없다."""
        for evs in ([{"name": "mcp__wowlocal__local_npc", "ok": True, "body": "[]"}],
                    [{"name": "mcp__wowlocal__local_npc", "ok": True, "body": "  "}],
                    [{"name": "mcp__wowlocal__local_npc", "ok": True, "body": "{}"}],
                    [{"name": "mcp__wowdb__search", "ok": False, "body": "upstream error"}],
                    [{"name": "prefetch.local_npc", "ok": True, "body": "null"}]):
            r = cr.demote_conf(self.res(tool_counts={"mcp__wowlocal__local_npc": 1}, n_ok=1, tool_events=evs))
            self.assertEqual((r["conf"], r.get("conf_demoted")), ("low", True), evs)

    def test_tool_results_with_body_keep_conf(self):
        for name in ("mcp__wowlocal__local_npc", "prefetch.local_npc", "mcp__wowweb__web_fetch"):   # agy 넘김(spill)은 본문을 채운 결과다
            evs = [{"name": "mcp__wowdb__search", "ok": False, "body": "x"}, {"name": name, "ok": True, "body": '{"name": "가"}'}]
            r = cr.demote_conf(self.res(tool_counts={name: 1}, tool_events=evs))
            self.assertEqual((r["conf"], r.get("conf_demoted")), ("high", None), name)

    def test_evidence_count(self):
        self.assertEqual(cr.evidence_count([{"ok": True, "body": "a"}, {"ok": True, "body": ""}, {"ok": False, "body": "a"},
                                            {"ok": True, "body": "[]"}, {"ok": True}, "x", {"ok": True, "body": {"a": 1}}]), 2)

    def test_predicate(self):
        for conf, calls, ok, want in (("high", 0, 0, True), ("mid", 0, 0, True), ("low", 0, 0, False), ("high", 1, 0, False),
                                      ("high", 0, 1, False), (None, 0, 0, False), ("weird", 0, 0, False)):
            self.assertEqual(cr.lacks_evidence(conf, calls, ok), want, (conf, calls, ok))
        self.assertTrue(cr.lacks_evidence("high", 0))        # 사전 조회 수를 안 주면 0


class ServiceDemoteTest(unittest.TestCase):
    """서비스 입구: 진행 이벤트(tool_use)가 하나라도 있으면 그것이 사전 조회든 모델 호출이든 근거로 센다."""

    def setUp(self):
        self._orig = sv.facts_from_tool_result
        sv.facts_from_tool_result = fake_facts
        self.e = Env()
        self.e.svc._pass_events = True
        self.addCleanup(self.e.close)

    def tearDown(self):
        sv.facts_from_tool_result = self._orig

    def run_ask(self, events, result, slot_n=1):
        def ask_fn(q, on_event=None, **_kw):
            for ev in events:
                if on_event:
                    on_event(ev)
            return dict(result)
        self.e.svc.ask_fn = ask_fn
        self.e.frame("Q", **ASK, text="아우버다인 어디", qid=f"{QC}-001", slot=str(slot_n))
        self.e.settle()
        return read_slot(self.e.store.root, slot_n), self.e.svc.get_query("K7R4XQ-001")["demoted"]

    def test_prefetch_style_events_count_as_evidence(self):
        ev = [{"type": "tool_use", "id": "p0", "name": "prefetch.local_npc", "input": "x"},
              {"type": "tool_result", "id": "p0", "ok": True, "bytes": 3, "body": '{"name": "가"}'}]
        txt, demoted = self.run_ask(ev, {"ok": True, "lines": ["답"], "conf": "high", "tool_counts": {}})
        self.assertIn('conf = "high"', txt)           # 러너 규칙이라면 prefetch.n_ok=0 이어서 강등할 입력이다(러너가 먼저 강등하지 않았을 때)
        self.assertFalse(demoted)

    def test_bodyless_results_demote(self):
        """G2: 도구를 불렀어도 결과에 본문이 없으면(빈 결과·오류) 근거로 세지 않고 강등한다. 진행 단계 수(tracker)는 근거가 아니다."""
        for body, ok in (("{}", True), ("[]", True), ("", True), ("오류", False)):
            with self.subTest(body=body, ok=ok):
                ev = [{"type": "tool_use", "id": "t0", "name": "mcp__wowlocal__local_npc", "input": "x"},
                      {"type": "tool_result", "id": "t0", "ok": ok, "bytes": len(body), "body": body}]
                self.e.svc.cache.data.clear()
                txt, demoted = self.run_ask(ev, {"ok": True, "lines": ["답"], "conf": "high", "tool_counts": {}})
                self.assertIn('conf = "low"', txt)
                self.assertTrue(demoted)

    def run_early(self, events):
        seen = {}

        def ask_fn(q, on_event=None, on_lines=None, **_kw):
            for ev in events:
                on_event(ev)
            on_lines(["답"], "high", "x")
            seen["early"] = read_slot(self.e.store.root, 1)
            return {"ok": True, "lines": ["답"], "conf": "high", "src": "x", "tool_counts": {}}
        self.e.svc.ask_fn = ask_fn
        self.e.frame("Q", **ASK, text="아우버다인 어디", qid=f"{QC}-001", slot="1")
        self.e.settle()
        return seen["early"]

    def test_early_lines_bodyless_results_demote(self):
        """G2: 줄 먼저 쓰기(_on_lines)도 본문 없는 도구 결과만 있으면 강등한다."""
        ev = [{"type": "tool_use", "id": "t0", "name": "mcp__wowlocal__local_npc", "input": "x"},
              {"type": "tool_result", "id": "t0", "ok": True, "bytes": 2, "body": "[]"}]
        self.assertIn('conf = "low"', self.run_early(ev))

    def test_early_lines_body_keeps(self):
        ev = [{"type": "tool_use", "id": "t0", "name": "mcp__wowlocal__local_npc", "input": "x"},
              {"type": "tool_result", "id": "t0", "ok": True, "bytes": 14, "body": '{"name": "가"}'}]
        self.assertIn('conf = "high"', self.run_early(ev))

    def test_no_events_demotes_even_without_tool_counts(self):
        txt, demoted = self.run_ask([], {"ok": True, "lines": ["답"], "conf": "high"})
        self.assertIn('conf = "low"', txt)
        self.assertTrue(demoted)

    def test_cached_conf_is_demoted_conf(self):
        """강등은 답 캐시 저장 전에 한다: 캐시 적중 답이 처음 보낸 답과 같은 conf 를 낸다."""
        txt, demoted = self.run_ask([], {"ok": True, "lines": ["답"], "conf": "high"})
        self.assertIn('conf = "low"', txt)
        self.assertTrue(demoted)
        self.assertEqual([e["conf"] for e in self.e.svc.cache.data.values()], ["low"])

    def test_cached_conf_kept_with_evidence(self):
        ev = [{"type": "tool_use", "id": "p0", "name": "prefetch.local_npc", "input": "x"},
              {"type": "tool_result", "id": "p0", "ok": True, "bytes": 3, "body": '{"name": "가"}'}]
        self.run_ask(ev, {"ok": True, "lines": ["답"], "conf": "high", "tool_counts": {}})
        self.assertEqual([e["conf"] for e in self.e.svc.cache.data.values()], ["high"])

    def test_service_demote_has_no_conf_from_mark(self):
        txt, _ = self.run_ask([], {"ok": True, "lines": ["답"], "conf": "mid"})
        self.assertIn('conf = "low"', txt)
        self.assertNotIn("conf_from", txt)


class SalvageDigestTest(unittest.TestCase):
    """증거 요약은 러너의 build_evidence_digest 하나뿐이다: 서비스는 같은 함수의 결과를 salvage 호출에 넘긴다."""

    def test_service_passes_runner_digest(self):
        e = Env()
        self.addCleanup(e.close)
        got = {}

        def ask_fn(q, tier="deep", evidence=None, timeout=None, **_kw):
            got.update(tier=tier, evidence=evidence)
            return {"ok": True, "lines": ["정리"], "conf": "mid"}
        e.svc.ask_fn = ask_fn
        events = [{"name": "mcp__wowlocal__local_npc", "body": '{"name": "가"}', "ok": True, "ms": 5, "input": "x"}]

        class Job:
            q = {"intent": "ask", "text": "질문"}
            t_recv = 0.0
        out = e.svc._salvage(Job, {}, {"tool_events": events, "entities": {}}, None)
        self.assertTrue(out and out["salvaged"])
        self.assertEqual(got["tier"], "salvage")
        self.assertEqual(got["evidence"], cr.build_evidence_digest(events, sv.EVIDENCE_DIGEST_MAX))
        self.assertIn("local_npc", got["evidence"])


if __name__ == "__main__":
    unittest.main()
