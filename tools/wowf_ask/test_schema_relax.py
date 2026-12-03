"""구조화 출력 스키마 완화와 거부된 시도 확정(2026-12-03 지연 검토: 거부 재시도가 6~20초).

거부를 일으키던 모양(17줄, 객체 항목, url 없는 sources, 객체가 아닌 table, JSON 끝 찌꺼기)이
스키마를 통과하거나(가짜 검증기) 거부되더라도 서버 정리로 같은 결과가 되는지 본다."""
import io
import json
import unittest

import claude_runner as cr

GOOD = {"intent": "hunt", "race": "Human", "faction": "Alliance", "class": "HUNTER", "level": 12, "locale": "koKR"}
LIMIT_KEYS = ("maxItems", "maxLength", "minItems", "additionalProperties")


def validate(v, s, path="") -> list[str]:
    """테스트용 최소 JSON 스키마 검증기(type, enum, required, properties, items, 개수·길이 제한, additionalProperties)."""
    errs = []
    t = s.get("type")
    types = {"object": dict, "array": list, "string": str, "boolean": bool}
    if t and not isinstance(v, types[t]):
        return [f"{path} type"]
    if "enum" in s and v not in s["enum"]:
        errs.append(f"{path} enum")
    if isinstance(v, str) and len(v) > s.get("maxLength", 10 ** 9):
        errs.append(f"{path} maxLength")
    if isinstance(v, list):
        if len(v) > s.get("maxItems", 10 ** 9) or len(v) < s.get("minItems", 0):
            errs.append(f"{path} items count")
        for i, x in enumerate(v):
            errs += validate(x, s.get("items") or {}, f"{path}/{i}")
    if isinstance(v, dict):
        props = s.get("properties") or {}
        errs += [f"{path}/{k} required" for k in s.get("required", []) if k not in v]
        for k, x in v.items():
            if k in props:
                errs += validate(x, props[k], f"{path}/{k}")
            elif s.get("additionalProperties") is False:
                errs.append(f"{path}/{k} additional")
    return errs


def walk_keys(s):
    if isinstance(s, dict):
        for k, v in s.items():
            yield k
            yield from walk_keys(v)
    elif isinstance(s, list):
        for v in s:
            yield from walk_keys(v)


LINES17 = [f"{i + 1}) {{q:{100 + i}}} 처치" for i in range(17)]
BAD_SHAPES = {
    "lines": LINES17, "conf": "mid", "src": "로컬 DB",
    "report": {"headline": "핵심", "title": "제목",
               "sections": [{"heading": "퀘스트", "items": [{"name": "{q:100}", "note": "먼저"}, "문자열 항목", 3]}],
               "table": [{"이름": "{q:100}", "레벨": 12}, {"이름": "{q:101}", "레벨": 13}],
               "caveats": [{"text": "주의"}], "extra": 1},
    "sources": [{"title": "주소 없음"}, {"title": "위키", "url": "https://example.org/a"}, "https://example.org/b",
                {"url": "javascript:alert(1)"}],
    "rq": "x",
}


class SchemaRelax(unittest.TestCase):
    def test_no_rejecting_limits_in_any_schema(self):
        for s in (cr.SCHEMA, cr.FAST_SCHEMA, cr.SALVAGE_SCHEMA, cr.VERIFY_SCHEMA):
            self.assertFalse(set(walk_keys(s)) & set(LIMIT_KEYS), s)
            self.assertIn("lines" if "lines" in s["properties"] else "corrections", s["required"])
        self.assertEqual(cr.SCHEMA["required"], ["lines", "conf"])
        self.assertEqual(cr.SCHEMA["properties"]["lines"]["items"], {"type": "string"})
        self.assertIn("최대 16줄", cr.SCHEMA["properties"]["lines"]["description"])   # 한도는 안내로 남는다

    def test_rejected_shapes_now_pass_schema(self):
        self.assertEqual(validate(BAD_SHAPES, cr.SCHEMA), [])
        for shape in ({"table": "표 없음"}, {"table": [["a", "b"]]}, {"sections": "문자열"}):
            self.assertEqual(validate({"lines": ["a"], "conf": "low", "report": shape}, cr.SCHEMA), [])
        self.assertEqual(validate({"lines": [f"{i}" for i in range(9)], "conf": "low"}, cr.FAST_SCHEMA), [])
        # 필수 필드와 lines 의 문자열 타입은 그대로 강제한다
        self.assertTrue(validate({"lines": ["a"]}, cr.SCHEMA))
        self.assertTrue(validate({"lines": [{"x": 1}], "conf": "low"}, cr.SCHEMA))
        self.assertTrue(validate({"lines": ["a"], "conf": "maybe"}, cr.SCHEMA))

    def test_server_cleanup_of_rejected_shapes(self):
        r = cr.parse_output(json.dumps({"structured_output": BAD_SHAPES}))
        self.assertTrue(r["ok"])
        self.assertEqual(len(r["lines"]), 16)
        self.assertEqual(r["lines"], LINES17[:16])
        rep = r["report"]
        self.assertEqual(rep["sections"][0]["items"], ["{q:100} · 먼저", "문자열 항목", "3"])
        self.assertTrue(all(isinstance(x, str) for x in rep["sections"][0]["items"]))
        self.assertEqual(rep["table"], {"title": "", "columns": ["이름", "레벨"], "rows": [["{q:100}", "12"], ["{q:101}", "13"]]})
        self.assertEqual(rep["caveats"], ["주의"])
        self.assertNotIn("extra", rep)
        self.assertEqual([s["url"] for s in r["sources"]], ["https://example.org/a", "https://example.org/b"])
        self.assertFalse(any("{'" in x or "'name'" in x for x in rep["sections"][0]["items"]))   # 파이썬 repr 없음

    def test_cleanup_never_crashes_on_wrong_containers(self):
        for rep in ({"sections": {"a": 1}}, {"sections": "s"}, {"sections": [{"heading": "h", "items": {"a": "b"}}]},
                    {"table": "t"}, {"table": {"columns": "abc", "rows": "x"}}, {"table": [["a"]]},
                    {"caveats": "c"}, {"headline": {"a": "b"}}, [], "x", None):
            self.assertIsInstance(cr.clean_report(rep), dict)
        self.assertEqual(cr.clean_report({"sections": [{"heading": "h", "items": "한 줄"}]})["sections"][0]["items"], ["한 줄"])
        self.assertNotIn("table", cr.clean_report({"table": "t"}))
        self.assertEqual(cr.clean_sources({"url": "https://a.b/c"}), [])
        self.assertEqual(cr.clean_sources("https://a.b/c"), [])
        self.assertEqual(cr.clamp_lines("문자열"), [])
        r = cr.parse_output(json.dumps({"structured_output": {"lines": ["a"], "conf": "low", "src": {"x": "y"},
                                                              "report": "r", "sources": {"u": 1}}}))
        self.assertEqual((r["src"], r["report"], r["sources"]), ("y", {}, []))

    def test_token_rules_and_refs_after_cleanup(self):
        data = dict(BAD_SHAPES, lines=["{q:100}{q:100} 먼저 하세요", "{s:999} 없음"] + LINES17)
        r = cr.parse_output(json.dumps({"structured_output": data}))
        self.assertLessEqual(len(r["lines"]), 16)
        self.assertEqual(r["lines"][0], "{q:100} 먼저 하세요")          # 같은 토큰 반복 정리(dedupe_refs)
        r["entities"] = {"q:100": {"k": "q", "id": 100, "n": "Kill", "lv": 10}}
        out = cr.finalize_refs(r)
        self.assertEqual(out["lines"][1], "없음")                       # 확인되지 않은 숫자 ID 토큰은 지운다
        self.assertEqual(out["report"]["sections"][0]["items"][0], "{q:100} · 먼저")
        self.assertEqual(out["report"]["table"]["rows"][1][0], "")      # 표 안의 미확인 토큰도 같은 규칙
        self.assertEqual([x["id"] for x in out["refs"]], [100])

    def test_verify_corrections_not_list(self):
        def run(stdout):
            from types import SimpleNamespace
            return cr.verify_answers("q", ["a"], ["b"], runner=lambda c, **k: SimpleNamespace(stdout=stdout))
        r = run(json.dumps({"structured_output": {"contradiction": True, "corrections": {"x": "y"}}}))
        self.assertEqual((r["ok"], r["contradiction"]), (True, False))
        r = run(json.dumps({"structured_output": {"contradiction": True, "corrections": ["a" * 300, "b", "c"]}}))
        self.assertEqual(len(r["corrections"]), 2)
        self.assertEqual(len(r["corrections"][0]), 160)

    def test_reject_kind_drops_content(self):
        k = cr.reject_kind
        self.assertEqual(k("Output does not match required schema: /lines must NOT have more than 16 items"),
                         "max_items /lines")
        self.assertTrue(k("Failed to parse JSON: Unexpected token , in {\"lines\":[\"비밀 답\"]}").startswith("parse"))
        self.assertNotIn("비밀", k("Failed to parse JSON: Unexpected token , in {\"lines\":[\"비밀 답\"]}"))
        # 실제 CLI 문구 모양(2026-12-03 지연 검토 기록)
        self.assertEqual(k("Output does not match required schema: /lines: must NOT have more than 16 items (got 18), "
                           "/report/sections/0/items/0: must be string, /report/sections/1/items/0: must be string"),
                         "max_items /lines, type /report/sections/0/items/0, type /report/sections/1/items/0")
        self.assertEqual(k("Output does not match required schema: /sources/0: must have required property 'url'"),
                         "required /sources/0")
        self.assertEqual(k("Output does not match required schema: /report/table: must be object"), "type /report/table")
        parse = ("<tool_use_error>InputValidationError: StructuredOutput was called with input that could not be parsed as JSON.\n"
                 "You sent (first 200 of 1933 bytes): {\"lines\": [\"비밀 답 /report/x\"")
        self.assertEqual(k(parse), "parse")                      # 인용된 모델 출력은 남기지 않는다
        self.assertLessEqual(len(k("Output does not match required schema: " + ", ".join(f"/a{i}: must be string" for i in range(99)))), 200)
        self.assertEqual(k("알 수 없는 오류 /secret/path 내용"), "other")   # 모르는 형식은 종류만
        self.assertEqual(k(None), "other")


def so_stream(attempts, result_after=True):
    """StructuredOutput 시도들을 stream-json 줄로. attempts = [(id, raw_json_text, input_obj, rejected_error)]"""
    out = [{"type": "system", "subtype": "init", "model": "m", "tools": []},
           {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "w1", "name": "WebSearch", "input": {}}]}},
           {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "w1", "content": "결과"}]}}]
    last = None
    for sid, raw, inp, err in attempts:
        out.append({"type": "stream_event", "event": {"type": "content_block_start", "index": 1,
                                                       "content_block": {"type": "tool_use", "name": "StructuredOutput"}}})
        half = len(raw) // 2
        for chunk in (raw[:half], raw[half:]):
            out.append({"type": "stream_event", "event": {"type": "content_block_delta", "index": 1,
                                                           "delta": {"type": "input_json_delta", "partial_json": chunk}}})
        out.append({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": sid, "name": "StructuredOutput",
                                                                  "input": inp}]}})
        out.append({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": sid,
                                                             "is_error": bool(err), "content": err or "ok"}]}})
        last = inp
    if result_after:
        out.append({"type": "result", "is_error": False, "subtype": "success", "total_cost_usd": 0.03,
                    "num_turns": 4, "duration_ms": 9, "structured_output": last})
    return [json.dumps(x, ensure_ascii=False) for x in out]


def fake_popen(lines, log):
    class P:
        returncode = 0

        def __init__(self, *a, **k):
            self.stdout = io.StringIO("\n".join(lines) + "\n")
            self.stderr = io.StringIO("")
            log.append(self)
            self.killed = False

        def wait(self):
            return 0

        def kill(self):
            self.killed = True
    return P


RETRY = {"lines": ["다시 쓴 답"], "conf": "high", "src": "웹"}
REJECT_MAX = "Output does not match required schema: /lines must NOT have more than 16 items"


class AcceptRejected(unittest.TestCase):
    def run_stream(self, lines, **kw):
        procs, fired, events = [], [], []
        r = cr.ask(GOOD, on_event=events.append, popen=fake_popen(lines, procs),
                   on_lines=lambda ls, conf, src: fired.append((list(ls), conf, src)), **kw)
        return r, procs[0], fired, events

    def test_schema_reject_finalizes_from_rejected_attempt(self):
        first = dict(BAD_SHAPES)
        lines = so_stream([("so1", json.dumps(first, ensure_ascii=False), first, REJECT_MAX),
                           ("so2", json.dumps(RETRY, ensure_ascii=False), RETRY, None)])
        r, proc, fired, _ = self.run_stream(lines)
        self.assertTrue(r["ok"])
        self.assertTrue(proc.killed)                       # CLI 재시도를 기다리지 않고 끝낸다
        self.assertEqual(len(fired), 1)                    # on_lines 는 한 번만
        self.assertEqual(r["lines"], fired[0][0])           # 게임에 먼저 나간 줄과 최종 줄이 같다
        self.assertEqual(len(r["lines"]), 16)
        self.assertNotIn("다시 쓴 답", r["lines"])
        self.assertEqual(r["report"]["sections"][0]["items"][0], "{q:100} · 먼저")
        self.assertEqual(r["timing"]["schema_rejects"], 1)
        self.assertTrue(r["timing"]["schema_accepted"])
        self.assertEqual(r["timing"]["schema_errors"], ["max_items /lines"])
        self.assertEqual(r["meta"]["schema_rejects"], 1)
        self.assertEqual(r["meta"]["subtype"], "accepted_rejected")
        self.assertEqual(r["conf"], "mid")                 # WebSearch 호출이 있어 강등 없음

    def test_garbage_json_uses_partial_fields(self):
        good = {"lines": ["첫 줄 {q:100}", "둘째 줄"], "conf": "mid", "src": "로컬 DB",
                "report": {"headline": "핵심", "sections": [{"heading": "h", "items": ["a"]}]}}
        raw = json.dumps(good, ensure_ascii=False)[:-1] + "},,0}"
        lines = so_stream([("so1", raw, {}, "<tool_use_error>InputValidationError: StructuredOutput was called with input "
                                             "that could not be parsed as JSON.\nYou sent (first 200 of 99 bytes): {\"lines\""),
                           ("so2", json.dumps(RETRY, ensure_ascii=False), RETRY, None)])
        r, proc, fired, _ = self.run_stream(lines)
        self.assertTrue(r["ok"])
        self.assertTrue(proc.killed)
        self.assertEqual(r["lines"], ["첫 줄 {q:100}", "둘째 줄"])
        self.assertEqual(r["lines"], fired[0][0])
        self.assertEqual(r["report"]["headline"], "핵심")
        self.assertEqual(r["timing"]["schema_errors"], ["parse"])

    def test_unusable_rejected_attempt_waits_for_retry(self):
        bad = {"lines": [], "conf": "mid"}
        lines = so_stream([("so1", json.dumps(bad), bad, "Output does not match required schema: /lines must NOT have fewer than 1 items"),
                           ("so2", json.dumps(RETRY, ensure_ascii=False), RETRY, None)])
        r, proc, fired, _ = self.run_stream(lines)
        self.assertTrue(r["ok"])
        self.assertFalse(proc.killed)
        self.assertEqual(r["lines"], ["다시 쓴 답"])
        self.assertEqual(r["timing"]["schema_rejects"], 1)
        self.assertFalse(r["timing"]["schema_accepted"])
        self.assertEqual(r["meta"]["total_cost_usd"], 0.03)

    def test_switch_off_keeps_cli_retry(self):
        first = dict(BAD_SHAPES)
        lines = so_stream([("so1", json.dumps(first, ensure_ascii=False), first, REJECT_MAX),
                           ("so2", json.dumps(RETRY, ensure_ascii=False), RETRY, None)])
        old = cr.ACCEPT_REJECTED
        cr.ACCEPT_REJECTED = False
        try:
            r, proc, _, _ = self.run_stream(lines)
        finally:
            cr.ACCEPT_REJECTED = old
        self.assertFalse(proc.killed)
        self.assertEqual(r["lines"], ["다시 쓴 답"])
        self.assertEqual(r["timing"]["schema_rejects"], 1)

    def test_max_retries_error_finalizes_from_partial(self):
        # CLI 가 재시도 상한으로 오류 result 를 내면(평가 CQ-004 모양) 마지막 시도의 lines/conf/src 로 확정한다
        first = dict(BAD_SHAPES)
        lines = so_stream([("so1", json.dumps(first, ensure_ascii=False), first, REJECT_MAX)], result_after=False)
        lines.append(json.dumps({"type": "result", "is_error": True, "subtype": "error_max_structured_output_retries",
                                 "total_cost_usd": 0.05, "num_turns": 6}))
        old = cr.ACCEPT_REJECTED
        cr.ACCEPT_REJECTED = False   # 조기 확정을 끈 상태에서도 오류 result 뒤 확정은 동작한다
        try:
            r, proc, fired, _ = self.run_stream(lines)
        finally:
            cr.ACCEPT_REJECTED = old
        self.assertTrue(r["ok"])
        self.assertEqual(r["lines"], fired[0][0])
        self.assertEqual(r["meta"]["subtype"], "accepted_after_error")
        self.assertEqual(r["meta"]["total_cost_usd"], 0.05)
        bad = {"lines": [], "conf": "mid"}        # 쓸 만한 시도가 없으면 오류 그대로
        lines = so_stream([("so1", json.dumps(bad), bad, REJECT_MAX)], result_after=False)
        lines.append(json.dumps({"type": "result", "is_error": True, "subtype": "error_max_structured_output_retries"}))
        r, _, _, _ = self.run_stream(lines)
        self.assertFalse(r["ok"])
        self.assertEqual(r["error"], "error_max_structured_output_retries")

    def test_no_reject_counts_zero_and_failure_paths_carry_count(self):
        lines = so_stream([("so1", json.dumps(RETRY, ensure_ascii=False), RETRY, None)])
        r, proc, _, _ = self.run_stream(lines)
        self.assertEqual((r["timing"]["schema_rejects"], r["timing"]["schema_accepted"]), (0, False))
        bad = {"lines": [], "conf": "mid"}
        lines = so_stream([("so1", json.dumps(bad), bad, REJECT_MAX)], result_after=False)
        r, proc, _, _ = self.run_stream(lines)
        self.assertFalse(r["ok"])
        self.assertEqual(r["timing"]["schema_rejects"], 1)


class ServiceStats(unittest.TestCase):
    def test_schema_stats_for_tier_runs(self):
        import service
        # 0도 기록한다(정상과 미기록 구분). 러너가 timing 을 주지 않은 결과는 미기록
        self.assertEqual(service.schema_stats({"timing": {"schema_rejects": 0, "schema_errors": []}}), {"schema_rejects": 0})
        self.assertEqual(service.schema_stats({"ok": False}), {})
        self.assertEqual(service.schema_stats(None), {})
        got = service.schema_stats({"timing": {"schema_rejects": 2, "schema_errors": ["parse", "max_items /lines", "x", "y"],
                                               "schema_accepted": True}})
        self.assertEqual(got, {"schema_rejects": 2, "schema_errors": ["parse", "max_items /lines", "x"], "schema_accepted": True})


if __name__ == "__main__":
    unittest.main()
