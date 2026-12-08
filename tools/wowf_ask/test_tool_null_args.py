"""도구 서버가 선택 인자의 null 을 "미지정"으로 받는지(엄격 함수 도구는 선택 인자를 null 로 채운다).

- 서버 5개(wowlocal, wowwiki, wowfstate, wowgame, wowdb 프록시)의 tools/call 입구가 최상위 null 인자를 지운 뒤 도구를 부른다.
- 감사에서 거부되던 5개(player_state, local_search, local_catalog, local_list, wiki_search)는 null 과 생략이 같은 결과를 낸다.
- 쓰기·게임 도구(remember, wow_call)도 선택 인자 null 로 실행된다. 배열 안의 null(wow_call 의 위치 인자)은 지우지 않는다.
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "wowf_db"))

import build as B  # noqa: E402
import test_build as TB  # noqa: E402
from wask import tool_host  # noqa: E402

TMP = os.environ.get("WASK_TEST_TMP") or None


def call(obj, name, args):
    r = obj.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}})
    res = r["result"]
    return bool(res.get("isError")), "".join(c.get("text", "") for c in res.get("content") or [])


class NullArgsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = Path(tempfile.mkdtemp(prefix="wask_null_", dir=TMP))
        cls.db = cls.d / "local.sqlite"
        B.write_sqlite(B.transform(dict(TB.RAW), log=lambda *a: None), {"source": "QuestieDB", "source_sha": TB.SHA, "schema": 1}, cls.db)
        (cls.d / "wiki").mkdir()
        cls.prof = cls.d / "p.json"
        cls.prof.write_text("{}", encoding="utf-8")

    def _same(self, obj, name, base, nulls, ok=True):
        e0, t0 = call(obj, name, dict(base))
        e1, t1 = call(obj, name, dict(base, **{k: None for k in nulls}))
        if ok:
            self.assertFalse(e1, f"{name}: {t1[:120]}")
        self.assertEqual((e0, t0), (e1, t1), name)

    def test_audit_rejections_now_match_omitted(self):
        local = tool_host.FACTORIES["local_mcp"](["--db", str(self.db), "--faction", "Horde"])
        self._same(local, "local_search", {"query": "x"}, ["limit", "kind"])
        self._same(local, "local_catalog", {"kind": "mount"}, ["level_min", "level_max", "limit"])
        self._same(local, "local_list", {"kind": "dungeon"}, ["limit", "zone", "level_min", "level_max"],
                   ok=False)                                           # 시험 DB 에 wago 표가 없어 둘 다 같은 DB 오류(인자 검사는 지난다)
        wiki = tool_host.FACTORIES["wiki_mcp"](["--wiki-dir", str(self.d / "wiki")])
        self._same(wiki, "wiki_search", {"query": "x"}, ["limit"])
        state = tool_host.FACTORIES["state_mcp"](["--profile", str(self.prof)])
        self._same(state, "player_state", {"category": "quests"}, ["limit", "which", "contains"])

    def test_every_server_drops_top_level_nulls_before_dispatch(self):
        seen = {}
        local = tool_host.FACTORIES["local_mcp"](["--db", str(self.db)])
        local.local_search = lambda a: (seen.__setitem__("local", dict(a)), "{}")[1]
        call(local, "local_search", {"query": "x", "limit": None})
        wiki = tool_host.FACTORIES["wiki_mcp"](["--wiki-dir", str(self.d / "wiki")])
        wiki.wiki_search = lambda a: (seen.__setitem__("wiki", dict(a)), "{}")[1]
        call(wiki, "wiki_search", {"query": "x", "limit": None})
        state = tool_host.FACTORIES["state_mcp"](["--profile", str(self.prof)])
        state.player_state = lambda a: (seen.__setitem__("state", dict(a)), "{}")[1]
        call(state, "player_state", {"category": "quests", "limit": None})
        game = tool_host.FACTORIES["game_mcp"](["--rpc-dir", str(self.d / "rpc0")])
        game.t_search = lambda a: (seen.__setitem__("game", dict(a)), {})[1]
        call(game, "wow_api_search", {"query": "x", "namespace": None, "limit": None})
        proxy = tool_host.FACTORIES["wowdb_proxy_mcp"]([])
        proxy.remote.call = lambda n, a: (seen.__setitem__("wowdb", dict(a)), {"content": [{"type": "text", "text": "{}"}]})[1]
        proxy.call_tool("search", {"query": "x", "kind": None})
        self.assertEqual(seen, {"local": {"query": "x"}, "wiki": {"query": "x"}, "state": {"category": "quests"}, "game": {"query": "x"},
                                "wowdb": {"query": "x"}})

    def test_write_and_game_tools_accept_null_optionals(self):
        state = tool_host.FACTORIES["state_mcp"](["--profile", str(self.d / "w.json")])
        self.assertFalse(call(state, "remember", {"note": "널 메모"})[0])
        self.assertIn("널 메모", call(state, "player_notes", {})[1])
        rpc = self.d / "rpc"
        game = tool_host.FACTORIES["game_mcp"](["--rpc-dir", str(rpc), "--timeout", "0.1", "--max-rounds", "5"])
        call(game, "wow_call", {"api": "UnitLevel", "args": ["player", None], "ttl": None})
        req = json.loads((rpc / "c1.req.json").read_text(encoding="utf-8"))
        self.assertEqual(req["args"], ["player", None])                  # 배열 안의 null 은 위치 인자라 그대로
        call(game, "wow_call", {"api": "GetMoney", "args": None, "ttl": None})
        self.assertEqual(json.loads((rpc / "c2.req.json").read_text(encoding="utf-8"))["args"], [])
        call(game, "wow_batch", {"calls": [{"api": "GetMoney", "args": None, "ttl": None}]})
        self.assertTrue((rpc / "c3.req.json").exists())

    def test_required_null_is_still_an_error(self):
        wiki = tool_host.FACTORIES["wiki_mcp"](["--wiki-dir", str(self.d / "wiki")])
        self.assertTrue(call(wiki, "wiki_search", {"query": None})[0])


if __name__ == "__main__":
    unittest.main()
