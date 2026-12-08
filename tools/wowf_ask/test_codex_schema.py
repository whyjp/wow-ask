"""Codex 엄격 구조화 출력 스키마 변환(docs/36b 6.2, 36e 4.3): to_strict·strip_nulls·conforms, 어댑터 경로(가짜 Codex 가 엄격 규칙을 검사한다).

python -X utf8 -W ignore::ResourceWarning -m unittest test_codex_schema   (tools/wowf_ask 폴더에서. 실제 codex 를 부르지 않는다)
"""
import test_support_guard as testguard

testguard.install()
import copy
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import wask.prompts as prompts  # noqa: E402
from wask.answer_clean import clean_report, clean_sources  # noqa: E402
from wask.executors import codex_cli as cx  # noqa: E402
from test_codex_executor import Rig  # noqa: E402

NAMES = ("FAST_SCHEMA", "SCHEMA", "SALVAGE_SCHEMA", "VERIFY_SCHEMA")


def harness():
    return {n: getattr(prompts, n) for n in NAMES}


def walk(node, path=""):
    """(경로, 노드) 를 모두 낸다. 타입 있는 object·array 만 안으로 들어간다."""
    yield path, node
    if isinstance(node, dict):
        for k, v in (node.get("properties") or {}).items():
            yield from walk(v, f"{path}.{k}" if path else k)
        if isinstance(node.get("items"), dict):
            yield from walk(node["items"], path + "[]")


def types_of(node):
    t = node.get("type")
    return t if isinstance(t, list) else [t]


class StrictRulesTest(unittest.TestCase):
    def test_every_converted_schema_meets_the_strict_rules(self):
        for name, orig in harness().items():
            for path, node in walk(cx.to_strict(orig)):
                self.assertIn("type", node, (name, path))
                if "object" in types_of(node):
                    self.assertIs(node.get("additionalProperties"), False, (name, path))
                    self.assertEqual(sorted(node["required"]), sorted(node["properties"]), (name, path))
                if "array" in types_of(node):
                    self.assertIsInstance(node.get("items"), dict, (name, path))

    def test_optional_properties_become_nullable_and_required_ones_do_not(self):
        s = cx.to_strict(prompts.SCHEMA)
        p = s["properties"]
        for k in ("src", "report", "sources", "rq"):
            self.assertIn("null", types_of(p[k]), k)
        for k in ("title", "headline", "sections", "table", "caveats"):
            self.assertIn("null", types_of(p["report"]["properties"][k]), k)
        for k in ("lines", "conf"):
            self.assertNotIn("null", types_of(p[k]), k)
        self.assertEqual(types_of(p["report"]), ["object", "null"])
        self.assertEqual(p["conf"]["enum"], ["high", "mid", "low"])          # 필수 enum 은 그대로
        f = cx.to_strict(prompts.FAST_SCHEMA)["properties"]
        self.assertIn("null", types_of(f["src"]))
        v = cx.to_strict(prompts.VERIFY_SCHEMA)["properties"]
        self.assertEqual((types_of(v["contradiction"]), types_of(v["corrections"])), (["boolean"], ["array"]))

    def test_optional_enum_gets_null_in_its_values(self):
        s = cx.to_strict({"type": "object", "properties": {"c": {"type": "string", "enum": ["a", "b"]}}})
        self.assertEqual(s["properties"]["c"], {"type": ["string", "null"], "enum": ["a", "b", None]})

    def test_filled_shapes_match_what_the_consumer_reads(self):
        p = cx.to_strict(prompts.SCHEMA)["properties"]
        sec = p["report"]["properties"]["sections"]["items"]
        self.assertEqual(sorted(sec["properties"]), ["heading", "items"])
        tb = p["report"]["properties"]["table"]["properties"]
        self.assertEqual((types_of(tb["columns"]), types_of(tb["rows"]["items"])), (["array"], ["array"]))
        self.assertEqual(sorted(p["sources"]["items"]["properties"]), ["title", "url"])
        self.assertEqual(p["report"]["properties"]["sections"]["description"], prompts.SCHEMA["properties"]["report"]["properties"]["sections"]["description"])
        # 채운 모양의 답을 하네스 정리 코드가 그대로 받는다
        rep = {"title": "T", "headline": "H", "sections": [{"heading": "h", "items": ["i"]}], "table": {"title": "t", "columns": ["a"], "rows": [["1"]]}, "caveats": ["c"]}
        self.assertEqual(clean_report(rep), rep)
        self.assertEqual(clean_sources([{"title": "x", "url": "https://a.example/b"}]), [{"title": "x", "url": "https://a.example/b"}])

    def test_fill_table_covers_exactly_the_typeless_properties_of_the_harness_schemas(self):
        typeless = {path for orig in harness().values() for path, node in walk(orig) if "type" not in node}
        self.assertEqual(typeless, set(cx.STRICT_FILL))

    def test_conversion_does_not_touch_the_original_or_the_fill_table(self):
        before = {n: copy.deepcopy(o) for n, o in harness().items()}
        fill = copy.deepcopy(cx.STRICT_FILL)
        outs = {n: cx.to_strict(o) for n, o in harness().items()}
        self.assertEqual(harness(), before)
        self.assertEqual(cx.STRICT_FILL, fill)
        outs["SCHEMA"]["properties"]["report"]["properties"]["title"]["type"] = "x"
        self.assertEqual(cx.STRICT_FILL, fill)
        self.assertEqual(cx.to_strict(prompts.SCHEMA)["properties"]["report"]["properties"]["title"]["type"], ["string", "null"])

    def test_untyped_property_outside_the_table_is_refused_with_its_path(self):
        bad = {"type": "object", "properties": {"mystery": {"description": "?"}}}
        with self.assertRaises(cx.SchemaUnsupported) as cm:
            cx.to_strict(bad)
        self.assertEqual(cm.exception.path, "mystery")
        nested = {"type": "object", "properties": {"report": {"type": "object", "properties": {"extra": {}}}}}
        with self.assertRaises(cx.SchemaUnsupported) as cm:
            cx.to_strict(nested)
        self.assertEqual(cm.exception.path, "report.extra")
        arr = {"type": "object", "properties": {"xs": {"type": "array", "items": {}}}}
        with self.assertRaises(cx.SchemaUnsupported) as cm:
            cx.to_strict(arr)
        self.assertEqual(cm.exception.path, "xs[]")

    def test_other_unsupported_shapes_are_refused(self):
        for bad in ({"type": "array", "items": {"type": "string"}}, "x", None,
                    {"type": "object", "properties": {"a": {"$ref": "#/x"}}},
                    {"type": "object", "properties": {"a": {"type": "string", "oneOf": []}}},
                    {"type": "object", "properties": {"a": {"type": "string"}}, "required": ["zzz"]},
                    {"type": "object", "properties": {"a": {"type": "string"}}, "additionalProperties": True},
                    {"type": "object", "properties": {"a": {"type": "array"}}},
                    {"type": "object", "properties": {"a": {"type": "weird"}}},
                    {"type": "object"}):
            with self.assertRaises(cx.SchemaUnsupported, msg=repr(bad)):
                cx.to_strict(bad)

    def test_length_limits_the_strict_mode_accepts_stay_and_the_rest_move_to_the_description(self):
        s = cx.to_strict({"type": "object", "required": ["a", "b"], "properties": {
            "a": {"type": "string", "maxLength": 40, "minLength": 2, "pattern": "^x", "description": "d"},
            "b": {"type": "array", "maxItems": 3, "minItems": 1, "items": {"type": "string"}}}})
        a, b = s["properties"]["a"], s["properties"]["b"]
        self.assertEqual((a["maxLength"], b["maxItems"]), (40, 3))
        for k in ("minLength", "pattern"):
            self.assertNotIn(k, a)
        self.assertNotIn("minItems", b)
        self.assertTrue(a["description"].startswith("d (") and "minLength=2" in a["description"] and "pattern=^x" in a["description"])
        self.assertIn("minItems=1", b["description"])


class NullStripTest(unittest.TestCase):
    def test_nulls_of_optional_properties_are_removed_recursively(self):
        got = cx.strip_nulls({"lines": ["a"], "conf": "high", "src": None, "rq": None, "sources": None,
                              "report": {"title": "T", "headline": None, "sections": None, "table": None, "caveats": ["c"]}}, prompts.SCHEMA)
        self.assertEqual(got, {"lines": ["a"], "conf": "high", "report": {"title": "T", "caveats": ["c"]}})

    def test_a_null_required_property_is_kept_so_validation_fails(self):
        got = cx.strip_nulls({"lines": ["a"], "conf": None}, prompts.SCHEMA)
        self.assertEqual(got, {"lines": ["a"], "conf": None})
        self.assertFalse(cx.conforms(got, prompts.SCHEMA))

    def test_nulls_inside_array_items_are_stripped_by_the_item_schema(self):
        sch = {"type": "object", "required": ["xs"], "properties": {"xs": {"type": "array", "items": {"type": "object", "required": ["a"],
                                                                                                    "properties": {"a": {"type": "string"}, "b": {"type": "string"}}}}}}
        self.assertEqual(cx.strip_nulls({"xs": [{"a": "1", "b": None}]}, sch), {"xs": [{"a": "1"}]})

    def test_input_is_not_mutated(self):
        data = {"lines": ["a"], "conf": "low", "src": None}
        cx.strip_nulls(data, prompts.SCHEMA)
        self.assertEqual(data, {"lines": ["a"], "conf": "low", "src": None})


class ConformsTest(unittest.TestCase):
    def test_accepts_and_rejects(self):
        S = prompts.SCHEMA
        ok = {"lines": ["a"], "conf": "mid"}
        self.assertTrue(cx.conforms(ok, S))
        self.assertTrue(cx.conforms({**ok, "report": {"sections": "any shape"}, "sources": "any"}, S))      # 타입 없는 속성은 정리 코드 몫
        for bad in ({"lines": ["a"]}, {"conf": "mid"}, {"lines": "a", "conf": "mid"}, {"lines": [1], "conf": "mid"}, {"lines": ["a"], "conf": "medium"},
                    {"lines": ["a"], "conf": "mid", "src": 5}, {"lines": ["a"], "conf": "mid", "report": []}, [], "x"):
            self.assertFalse(cx.conforms(bad, S), repr(bad))
        self.assertTrue(cx.conforms({"contradiction": False, "corrections": []}, prompts.VERIFY_SCHEMA))
        self.assertFalse(cx.conforms({"contradiction": 1, "corrections": []}, prompts.VERIFY_SCHEMA))
        self.assertFalse(cx.conforms({"contradiction": "yes", "corrections": []}, prompts.VERIFY_SCHEMA))


class AdapterPathTest(unittest.TestCase):
    def test_nulls_from_codex_reach_the_harness_as_missing_keys(self):
        rig = Rig(self, "exec_nulls", schema=prompts.SCHEMA)
        res = rig.run()
        f = rig.finals()[0]
        self.assertEqual((res.end, f["is_error"], f["subtype"]), ("completed", False, "success"))
        self.assertEqual(f["data"], {"lines": ["fake answer"], "conf": "high", "report": {"title": "제목", "sections": [{"heading": "소제목", "items": ["항목"]}]}})
        self.assertNotIn("null", json.dumps(f["data"]))

    def test_answer_that_breaks_the_original_schema_is_bad_output(self):
        for scenario in ("exec_bad_enum", "exec_null_required"):
            rig = Rig(self, scenario, schema=prompts.SCHEMA)
            res = rig.run()
            f = rig.finals()[0]
            self.assertEqual((res.end, f["is_error"], f["subtype"], f["data"]), ("completed", True, "bad_output", None), scenario)

    def test_unconvertible_schema_refuses_to_start_without_a_process(self):
        rig = Rig(self, "exec_ok", schema={"type": "object", "properties": {"mystery": {}}})
        res = rig.run()
        self.assertEqual((res.end, res.error.kind, res.error.message), ("error", "no_result", "schema_unsupported"))
        self.assertEqual(rig.events, [])
        self.assertFalse(rig.record.exists())                    # 가짜 Codex 가 한 번도 뜨지 않았다
        self.assertEqual(rig.holder, [])

    def test_a_schema_codex_rejects_is_classified_as_an_adapter_defect(self):
        with mock.patch.object(cx, "to_strict", side_effect=lambda s: s):          # 변환을 건너뛰면 가짜 Codex 가 실제처럼 거부한다
            rig = Rig(self, "exec_ok", schema=prompts.SCHEMA)
            res = rig.run()
        f = rig.finals()[0]
        self.assertEqual((res.end, f["is_error"], f["subtype"]), ("completed", True, "invalid_json_schema"))
        self.assertNotIn("additionalProperties", json.dumps(rig.events))               # 원문은 남기지 않는다
        self.assertNotIn("response_format", rig.everything())

    def test_no_schema_run_is_unaffected(self):
        rig = Rig(self, "exec_no_schema_text", schema=None)
        rig.run()
        self.assertIsNone(rig.recorded()["schema"])


if __name__ == "__main__":
    unittest.main()
