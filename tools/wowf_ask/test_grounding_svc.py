"""근거 검증 관찰 모드(docs/16 5절 1단계) 서비스 연동 테스트. 실제 grounding.py 와 작은 Lexicon 을 쓴다."""
import json
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wask.grounding as grounding  # noqa: E402
import wask.service as sv  # noqa: E402
from test_service import BASE_Q, SID, QC, Env, read_slot  # noqa: E402

ASK = {**BASE_Q, "intent": "ask"}
SECRET_BODY = "증거본문비밀XYZ"
LINES = ["아우버다인은 얼라이언스 마을입니다.", "오그리마는 얼라이언스의 수도입니다."]


def lexicon():
    E = grounding.Entity
    try:
        return grounding.Lexicon([E(kind="place", id=1, name="아우버다인", faction="Alliance"),
                                  E(kind="place", id=2, name="오그리마", faction="Horde")])
    except TypeError:  # Entity 시그니처가 다르면 실제 DB 로 대신
        db = Path(__file__).resolve().parent.parent.parent / "data" / "db" / "local.sqlite"
        return grounding.Lexicon.from_sqlite(db)


def ask_with_tools(lines=LINES, body_size=0, n_results=1):
    def ask_fn(q, on_event=None, **_kw):
        for i in range(n_results):
            body = {"source": "QuestieDB@x", "kind": "place", "name_ko": "아우버다인", "faction": "Alliance",
                    "note": SECRET_BODY, "pad": "x" * body_size}
            on_event({"type": "tool_use", "id": f"t{i}", "name": "mcp__wowlocal__local_place", "input": "(가짜)"})
            on_event({"type": "tool_result", "id": f"t{i}", "ok": True, "name": "mcp__wowlocal__local_place",
                      "body": json.dumps(body, ensure_ascii=False)})
        return {"ok": True, "lines": list(lines), "conf": "mid", "src": "로컬 DB"}
    return ask_fn


class GroundingSvcTest(unittest.TestCase):
    def setUp(self):
        self.e = Env()
        self.e.svc._pass_events = True
        self.e.svc.lexicon = lexicon()
        self.sub = self.e.svc.bus.subscribe()
        self.addCleanup(self.e.close)

    def run_q(self, n=1, slot=1):
        self.e.frame("Q", **ASK, text="아우버다인 어디", qid=f"{QC}-{n:03d}", slot=str(slot))
        self.e.settle()

    def test_recorded_only_in_dashboard(self):
        self.e.svc.ask_fn = ask_with_tools()
        self.run_q()
        d = self.e.svc.get_query("K7R4XQ-001")
        g = d["grounding"]
        self.assertEqual(set(g) >= {"ratio", "n_claims", "n_supported", "n_unsupported", "n_contradicted", "verdicts"}, True)
        self.assertGreaterEqual(g["n_contradicted"], 1)                    # 오그리마는 호드
        self.assertEqual(set(g["verdicts"][0]) >= {"line", "claim", "verdict", "basis", "evidence_ref"}, True)
        self.assertLess(g["ms"], 200)
        self.assertEqual({k: d["evidence_index"][0][k] for k in ("tool", "n")}, {"tool": "mcp__wowlocal__local_place", "n": 1})
        self.assertIsInstance(d["evidence_index"][0]["bytes"], int)
        self.assertEqual(g["ratio"], round(g["n_supported"] / g["n_claims"], 3))   # 분모 = 지지+미지지+모순 주장
        self.assertTrue(all(isinstance(v["line"], int) for v in g["verdicts"]))
        self.assertNotIn(SECRET_BODY, json.dumps(d, ensure_ascii=False))   # 대시보드에도 본문 없음(메타만)
        self.assertEqual((d["gr"]["c"], d["gr"]["ratio"], d["gr"]["ms"]), (g["n_contradicted"], g["ratio"], g["ms"]))
        txt = read_slot(self.e.store.root, 1)                              # 슬롯 불변: 기존 필드만
        self.assertIn('status = "ok"', txt)
        self.assertIn('conf = "mid"', txt)                                 # 신뢰도 변경 없음
        for f in ("gr =", "ls =", "fix =", SECRET_BODY):
            self.assertNotIn(f, txt)
        self.assertNotIn(SECRET_BODY, self.e.costs_path.read_text(encoding="utf-8"))
        qs = [x for k, x in self.sub.get_all(0.01) if k == "query" and x["status"] == "done"]
        self.assertEqual(set(qs[-1]["gr"]), {"ratio", "c", "ms"})
        st = self.e.svc.state()["grounding"]
        self.assertEqual((st["enabled"], st["n"]), (True, 1))
        self.assertGreaterEqual(st["contradicted"], 1)

    def test_slot_option(self):
        self.e.svc.grounding_slot = True
        self.e.svc.ask_fn = ask_with_tools()
        self.run_q()
        txt = read_slot(self.e.store.root, 1)
        self.assertIn("ls = ", txt)
        self.assertIn("gr = ", txt)
        self.assertNotIn(SECRET_BODY, txt)

    def test_exception_swallowed(self):
        orig = grounding.grade
        grounding.grade = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom"))
        try:
            self.e.svc.ask_fn = ask_with_tools()
            self.run_q()
        finally:
            grounding.grade = orig
        self.assertIn('status = "ok"', read_slot(self.e.store.root, 1))
        self.assertIsNone(self.e.svc.get_query("K7R4XQ-001")["grounding"])
        self.assertEqual(self.e.svc.state()["grounding"]["errors"], 1)
        self.assertTrue(any("근거 검증 실패" in x for x in self.e.out))

    def test_evidence_caps(self):
        captured = {}
        orig = grounding.grade

        def spy(lines, events, lex, ctx=None, question=None):
            captured["events"] = events
            return orig(lines, events, lex, ctx=ctx, question=question)
        grounding.grade = spy
        try:
            self.e.svc.ask_fn = ask_with_tools(body_size=100 * 1024, n_results=8)
            self.run_q()
        finally:
            grounding.grade = orig
        ev = captured["events"]
        self.assertTrue(all(len(x["body"].encode("utf-8")) <= sv.EVIDENCE_ITEM_MAX for x in ev))
        self.assertLessEqual(sum(len(x["body"].encode("utf-8")) for x in ev), sv.EVIDENCE_TOTAL_MAX)
        self.assertEqual(len(ev), 8)
        self.assertEqual(self.e.svc.get_query("K7R4XQ-001")["evidence_index"][-1], {"truncated": True})

    def test_disabled_without_lexicon(self):
        self.e.svc.lexicon = None
        self.e.svc.ask_fn = ask_with_tools()
        self.run_q()
        d = self.e.svc.get_query("K7R4XQ-001")
        self.assertIsNone(d["grounding"])
        self.assertFalse(self.e.svc.state()["grounding"]["enabled"])
        self.assertIn('conf = "mid"', read_slot(self.e.store.root, 1))


if __name__ == "__main__":
    unittest.main()
