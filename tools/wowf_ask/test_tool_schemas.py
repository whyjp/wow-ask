"""우리 도구 서버(wowlocal, wowwiki, wowfstate, wowgame, wowweb)의 tools/list 스키마 규칙.

- 모든 array 노드에 items(객체)가 있다(OpenAI·Gemini 함수 선언은 items 없는 array 를 거부한다. claude 경로는 받아 준다).
- 모든 도구에 annotations(readOnlyHint·destructiveHint·idempotentHint·openWorldHint 네 값 모두)가 있고 아래 판정표(docs/36a 6.3)와 같다.
  wowdb 프록시는 원격 tools/list 의 annotations 를 그대로 넘기고 없을 때만 붙인다. 우리 서버의 모델에 가는 도구 정의(TOOLS)에는 넣지 않는다.
- wowgame 의 위치 인자 모양(ARG_ITEM)이 api_catalog 가 받는 값(문자열, 숫자, 불리언, null, 숫자 배열)과 맞는다.
wowdb 프록시의 입력 스키마는 원격 tools/list 그대로라(wowdb_tools.json) items 검사에서 뺀다.
"""
import sys
import tempfile
import os
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from wask import game_mcp, local_mcp, state_mcp, tool_host, wiki_mcp, wowdb_proxy_mcp, wowweb_mcp  # noqa: E402

TMP = os.environ.get("WASK_TEST_TMP") or None


def our_servers(d: Path) -> dict:
    (d / "p.json").write_text("{}", encoding="utf-8")
    (d / "wiki").mkdir(exist_ok=True)
    return {"wowlocal": tool_host.FACTORIES["local_mcp"](["--db", str(d / "none.sqlite")]),
            "wowwiki": tool_host.FACTORIES["wiki_mcp"](["--wiki-dir", str(d / "wiki")]),
            "wowfstate": tool_host.FACTORIES["state_mcp"](["--profile", str(d / "p.json")]),
            "wowgame": tool_host.FACTORIES["game_mcp"](["--rpc-dir", str(d / "rpc")]),
            "wowweb": wowweb_mcp.WebServer()}


def tools_of(obj) -> list:
    return obj.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"]["tools"]


def arrays_without_items(node, path="") -> list:
    out = []
    if isinstance(node, dict):
        t = node.get("type")
        if (t == "array" or (isinstance(t, list) and "array" in t)) and not isinstance(node.get("items"), dict):
            out.append(path or "/")
        for k, v in node.items():
            out += arrays_without_items(v, f"{path}/{k}")
    elif isinstance(node, list):
        for i, v in enumerate(node):
            out += arrays_without_items(v, f"{path}/{i}")
    return out


class ToolSchemaTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = Path(tempfile.mkdtemp(prefix="wask_schema_", dir=TMP))
        cls.tools = {s: tools_of(o) for s, o in our_servers(cls.d).items()}

    def test_counts(self):
        self.assertEqual({s: len(t) for s, t in self.tools.items()},
                         {"wowlocal": 29, "wowwiki": 3, "wowfstate": 6, "wowgame": 4, "wowweb": 1})

    def test_every_array_has_items(self):
        bad = {f"{s}.{t['name']}": arrays_without_items(t.get("inputSchema")) for s, ts in self.tools.items() for t in ts}
        self.assertEqual({k: v for k, v in bad.items() if v}, {})

    def test_game_arg_item_matches_allowed_values(self):
        kinds = [x.get("type") for x in game_mcp.ARG_ITEM["anyOf"]]
        self.assertEqual(kinds, ["string", "number", "boolean", "null", "array"])
        self.assertEqual(game_mcp.ARG_ITEM["anyOf"][-1]["items"], {"type": "number"})
        by = {t["name"]: t["inputSchema"] for t in self.tools["wowgame"]}
        self.assertIs(by["wow_call"]["properties"]["args"]["items"], game_mcp.ARG_ITEM)
        self.assertIs(by["wow_batch"]["properties"]["calls"]["items"]["properties"]["args"]["items"], game_mcp.ARG_ITEM)


# 판정표(코드를 읽고 도구별로 정했다. docs/36a 6.3): (readOnly, destructive, idempotent, openWorld)
R, OPEN = (True, False, True, False), (True, False, True, True)
EXPECTED = {**{f"wowlocal.{t['name']}": R for t in local_mcp.TOOLS}, "wowlocal.wowf_io_lookup": OPEN,
            **{f"wowwiki.{t['name']}": R for t in wiki_mcp.TOOLS},
            "wowfstate.player_state_index": R, "wowfstate.player_state": R, "wowfstate.player_notes": R,
            "wowfstate.remember": (False, False, True, False), "wowfstate.forget_note": (False, True, False, False),
            "wowfstate.request_state": (False, False, True, False),
            "wowgame.wow_api_search": R, "wowgame.wow_api_info": R,
            "wowgame.wow_call": (False, False, False, True), "wowgame.wow_batch": (False, False, False, True),
            "wowweb.web_fetch": OPEN,
            "wowdb.search": R, "wowdb.get_entity": R, "wowdb.list_entities": R}   # 원격이 준 값 그대로
KEYS = ("readOnlyHint", "destructiveHint", "idempotentHint", "openWorldHint")


class AnnotationTest(unittest.TestCase):
    def test_annotations_match_table(self):
        d = Path(tempfile.mkdtemp(prefix="wask_ann_", dir=TMP))
        objs = {**our_servers(d), "wowdb": tool_host.FACTORIES["wowdb_proxy_mcp"]([])}
        got = {}
        for s, o in objs.items():
            for t in tools_of(o):
                a = t.get("annotations") or {}
                self.assertEqual(set(a), set(KEYS), f"{s}.{t['name']}")
                got[f"{s}.{t['name']}"] = tuple(a[k] for k in KEYS)
        self.assertEqual(len(got), 46)
        self.assertEqual(got, EXPECTED)

    def test_model_facing_definitions_have_no_annotations(self):
        for m in (local_mcp, wiki_mcp, state_mcp, game_mcp, wowweb_mcp):
            self.assertFalse(any("annotations" in t for t in m.TOOLS), m.__name__)

    def test_proxy_adds_annotations_only_when_remote_has_none(self):
        bare = [{"name": "x", "inputSchema": {"type": "object"}}]
        srv = wowdb_proxy_mcp.ProxyServer(tools=bare)
        got = srv.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"]["tools"]
        self.assertEqual(got[0]["annotations"], wowdb_proxy_mcp.ANNOTATIONS)
        self.assertTrue(wowdb_proxy_mcp.ANNOTATIONS["openWorldHint"])
        self.assertNotIn("annotations", bare[0])


if __name__ == "__main__":
    unittest.main()
