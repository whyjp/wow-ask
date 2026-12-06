"""Claude CLI 어댑터의 원시 파서(docs/36a 11절 4): 녹화한 stream-json 픽스처 → 정규 이벤트 → 파생 대시보드 이벤트.

픽스처(testdata/executor_claude_fixtures.json)의 expected 는 분리 전 `normalize_events` 의 출력이다.
파생 이벤트가 그것과 같아야 progress.py, grounding.py, service.py 와 대시보드가 그대로 돈다.
"""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import wask.claude_runner as cr  # noqa: E402
import wask.harness_events as he  # noqa: E402
from wask.executors import base  # noqa: E402
from wask.executors import claude_cli as cc  # noqa: E402

FIX = json.loads((Path(__file__).resolve().parent / "testdata" / "executor_claude_fixtures.json").read_text(encoding="utf-8"))


def use(tid, name, mid=None, inp=None):
    m = {"content": [{"type": "tool_use", "id": tid, "name": name, "input": inp if inp is not None else {}}]}
    if mid:
        m["id"] = mid
    return {"type": "assistant", "message": m}


def res(tid, body="x", err=False):
    return {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": tid, "is_error": err,
                                                    "content": [{"type": "text", "text": body}]}]}}


class DerivedEventsTest(unittest.TestCase):
    def test_fixtures_derive_same_dashboard_events(self):
        self.assertEqual(len(FIX["raw"]), len(FIX["expected"]))
        for i, (raw, want) in enumerate(zip(FIX["raw"], FIX["expected"])):
            with self.subTest(i=i, type=raw.get("type")):
                self.assertEqual(cr.normalize_events(raw), want)

    def test_every_raw_line_gives_at_least_one_canonical_event(self):
        for raw in FIX["raw"]:
            p = cc.RawEventParser()
            evs = p.feed(raw)
            self.assertTrue(evs)
            for e in evs:
                self.assertIn(e["type"], base.EVENT_TYPES)
        self.assertEqual(cc.RawEventParser().feed("not a dict"), [{"type": "heartbeat"}])


class CanonicalEventsTest(unittest.TestCase):
    def test_session_and_final(self):
        p = cc.RawEventParser()
        self.assertEqual(p.feed({"type": "system", "subtype": "init", "model": "m", "tools": [1, 2]}),
                         [{"type": "session", "model": "m", "n_tools": 2}])
        f = p.feed({"type": "result", "subtype": "success", "is_error": False, "total_cost_usd": 0.5, "duration_ms": 9,
                    "num_turns": 2, "structured_output": {"lines": ["a"]}, "result": "r"})
        self.assertEqual(f, [{"type": "final", "is_error": False, "subtype": "success", "data": {"lines": ["a"]},
                              "text": "r", "cost_usd": 0.5, "ms": 9, "turns": 2}])

    def test_tool_start_batches_follow_message_id(self):
        p = cc.RawEventParser()
        a = p.feed(use("a", "mcp__wowlocal__local_search", "m1"))[0]
        b = p.feed(use("b", "WebFetch", "m1"))[0]        # 쪼개져 온 같은 메시지의 도구
        c = p.feed(use("c", "WebSearch", "m2"))[0]
        d = p.feed(use("d", "WebSearch"))[0]             # message.id 가 없으면 이벤트 하나가 한 묶음
        e = p.feed(use("e", "WebSearch"))[0]
        self.assertEqual(a["batch"], b["batch"])
        self.assertEqual(len({a["batch"], c["batch"], d["batch"], e["batch"]}), 4)
        multi = {"type": "assistant", "message": {"content": [
            {"type": "tool_use", "id": "x", "name": "WebSearch", "input": {}},
            {"type": "tool_use", "id": "y", "name": "WebFetch", "input": {}}]}}
        x, y = p.feed(multi)
        self.assertEqual(x["batch"], y["batch"])

    def test_answer_tool_is_marked_and_has_no_batch(self):
        p = cc.RawEventParser()
        s = p.feed(use("so", "StructuredOutput", "m1", {"lines": ["a"], "conf": "high"}))[0]
        self.assertTrue(s["answer"])
        self.assertIsNone(s["batch"])
        self.assertEqual(s["input"], {"lines": ["a"], "conf": "high"})
        n = p.feed(use("t", "WebSearch", "m1"))[0]
        self.assertFalse(n["answer"])
        self.assertIsNotNone(n["batch"])

    def test_tool_end_carries_name_and_body(self):
        p = cc.RawEventParser()
        p.feed(use("t1", "mcp__wowdb__search"))
        e = p.feed(res("t1", "본문", err=True))[0]
        self.assertEqual((e["type"], e["id"], e["name"], e["ok"], e["body"], e["body_kind"], e["answer"]),
                         ("tool_end", "t1", "mcp__wowdb__search", False, "본문", "full", False))
        e2 = p.feed(res("unknown"))[0]
        self.assertEqual(e2["name"], "")

    def test_schema_reject_precedes_tool_end_with_kind_and_input(self):
        p = cc.RawEventParser()
        p.feed(use("so", "StructuredOutput", "m1", {"lines": ["a"], "conf": "high"}))
        evs = p.feed(res("so", "Output does not match required schema: /lines: must NOT have more than 16 items", err=True))
        self.assertEqual([e["type"] for e in evs], ["schema_reject", "tool_end"])
        self.assertEqual(evs[0]["kind"], "max_items /lines")
        self.assertEqual(evs[0]["input"], {"lines": ["a"], "conf": "high"})
        ok = p.feed(res("so", "provided"))
        self.assertEqual([e["type"] for e in ok], ["tool_end"])

    def test_partial_deltas_only_for_the_open_answer_block(self):
        p = cc.RawEventParser()

        def delta(i, s):
            return {"type": "stream_event", "event": {"type": "content_block_delta", "index": i,
                                                      "delta": {"type": "input_json_delta", "partial_json": s}}}
        self.assertEqual(p.feed(delta(1, "{"))[0]["type"], "heartbeat")      # 답 블록이 열리기 전
        start = {"type": "stream_event", "event": {"type": "content_block_start", "index": 1,
                                                    "content_block": {"type": "tool_use", "name": "StructuredOutput"}}}
        self.assertEqual(p.feed(start), [{"type": "mark", "name": "compose_start"}])
        self.assertEqual(p.feed(delta(1, '{"a"')), [{"type": "partial", "delta": '{"a"'}])
        self.assertEqual(p.feed(delta(2, "zzz"))[0]["type"], "heartbeat")    # 다른 블록의 조각
        self.assertEqual(p.feed({"type": "stream_event", "event": {"type": "content_block_delta", "index": 1,
                                                                    "delta": {"type": "text_delta", "text": "t"}}})[0]["type"], "heartbeat")

    def test_trace_descriptor_has_no_content(self):
        p = cc.RawEventParser(trace=True)
        ev = use("a", "WebFetch", "m1")
        ev["message"]["content"].append({"type": "text", "text": "비밀 답"})
        out = p.feed(ev)
        self.assertEqual(out[0]["trace"], {"type": "assistant", "blocks": ["tool_use", "text"], "message_id": "m1"})
        self.assertNotIn("비밀", json.dumps(out[0]["trace"], ensure_ascii=False))

    def test_dashboard_with_body_names_the_tool(self):
        p = cc.RawEventParser()
        p.feed(use("t1", "mcp__wowdb__search"))
        e = he.to_dashboard(p.feed(res("t1", "abc"))[0], with_body=True)[0]
        self.assertEqual(e, {"type": "tool_result", "id": "t1", "ok": True, "bytes": 3, "name": "mcp__wowdb__search", "body": "abc"})


if __name__ == "__main__":
    unittest.main()
