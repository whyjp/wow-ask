"""계약 21: 퀘스트 위치 질문 회귀 시험 (2026-12-03 실패 사례 `디딤돌` 79192 고정).

실제 claude 는 부르지 않는다. 프롬프트/도구 구성, 게임 좌표 수집(harvest_game)과 refs 좌표, wowgame 결과의 인자 반향,
API 검색 동의어를 검사한다. 실제 claude 통합 평가는 eval_quest_location.py(수동 실행).
"""
import io
import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import api_catalog as ac  # noqa: E402
import claude_runner as cr  # noqa: E402
import game_mcp as gm  # noqa: E402

QID = 79192
GOOD = {"intent": "ask", "race": "Human", "faction": "Alliance", "class": "MAGE", "level": 25, "locale": "koKR",
        "text": "디딤돌 퀘스트 목표 좌표 알려줘",
        "meta": {"zone": "돌발톱 산맥", "subzone": "그물누비 고개", "mapid": 1442, "x": 56.1, "y": 64.2,
                 "quests": [{"id": QID, "lv": 24, "title": "디딤돌"}]}}
GAME = {"command": "python", "args": ["game_mcp.py"]}
LOCAL = {"command": "python", "args": ["local_mcp.py"]}
STATE = {"command": "python", "args": ["state_mcp.py"]}


def sysprompt(cmd):
    return cmd[cmd.index("--system-prompt") + 1]


def allowed(cmd):
    if "--allowedTools" not in cmd:
        return []
    i = cmd.index("--allowedTools") + 1
    out = []
    while i < len(cmd) and not cmd[i].startswith("--"):
        out.append(cmd[i])
        i += 1
    return out


def batch_body(results):
    return json.dumps({"round": 1, "rounds_left": 1, "calls_left": 21, "results": results}, ensure_ascii=False)


WAYPOINT_OK = [
    {"id": "c1", "api": "C_QuestLog.GetNextWaypoint", "args": [QID], "ok": True, "ms": 3, "cached": False,
     "data": [1442, 0.437, 0.612]},
    {"id": "c2", "api": "C_QuestLog.GetNextWaypointText", "args": [QID], "ok": True, "ms": 1, "cached": False,
     "data": [None]},
    {"id": "c3", "api": "C_QuestLog.GetQuestObjectives", "args": [QID], "ok": True, "ms": 1, "cached": False,
     "data": [[{"text": "쪽지 읽기", "type": "object", "finished": False, "numFulfilled": 0, "numRequired": 1}]]},
]


class PromptPlaybookTest(unittest.TestCase):
    """(a) 플레이북 문구, 예산, 허용 도구."""

    def test_deep_with_game_has_playbook(self):
        p = sysprompt(cr.build_cmd("p", game_mcp=GAME, local_mcp=LOCAL, state_mcp=STATE))
        for frag in ("퀘스트 위치 플레이북", "C_QuestLog.GetNextWaypoint(questID)", "GetNextWaypointText",
                     "player_state(category=\"quest_pois\"", "저장된 핀", "C_QuestLog.GetQuestsOnMap(지금 지도 ID)",
                     "보조다(이 클라이언트 빌드에서는 값이 없을 수 있다)", "C_Map.GetMapInfo(mapID)", "이미 0~100",
                     "wow_batch", 'wow_api_search("quest waypoint")', "wowdb나 웹보다 먼저", "출처: 게임 클라이언트",
                     "{q:ID}", "지도 ID", "0~1 비율이므로 100을 곱해", "rpc_off", "combat",
                     "로컬 DB → wowdb → 웹", "퀘스트 위치와 무관한 질문"):
            self.assertIn(frag, p)
        # 저장된 퀘스트 zone 을 목표 위치로 오인하지 않게
        self.assertIn("분류 머리말일 뿐", p)
        # 예전 '꼭 필요할 때만' 문구는 사라졌다(조기 포기 원인)
        self.assertNotIn("꼭 필요할 때만", p)

    def test_deep_without_game_never_mentions_wowgame(self):
        p = sysprompt(cr.build_cmd("p", local_mcp=LOCAL))
        for frag in ("wowgame", "GetNextWaypoint", "wow_batch"):
            self.assertNotIn(frag, p)
        self.assertIn("위치 질문 순서", p)  # 일반 순서와 웹 정책은 항상 있다

    def test_web_policy_and_budget(self):
        p = sysprompt(cr.build_cmd("p", local_mcp=LOCAL))
        for frag in ("WebSearch를 최소 2번", "WebFetch로", "1~2개", "WoW Forever <영어 이름> location",
                     "warcraft.wiki.gg", "/forever/", "검색 결과 요약만 보고 포기하지 않는다",
                     "5번 이하", "최대 12번", "55초"):
            self.assertIn(frag, p)
        # '6번 이하'는 위치 미확정 예외와 함께만 나온다. 옛 문구는 없다
        self.assertNotIn("도구 호출은 모두 합쳐 6번 이하로 하고", p)
        self.assertNotIn("질문에 충분히 답할 수 있으면 wowdb나 웹 검색을 하지 않는다", p)
        self.assertIn("질문에 필요한 정보(위치 질문이면 좌표까지)를 모두 얻은 경우에만", cr.LOCAL_PROMPT)

    def test_version_and_no_guess_rules(self):
        p = cr.deep_system_prompt()
        for frag in ("판본 구분", "Classic Era", "포에버 자료를 따른다", "자료가 서로 달라 확정하지 못했다",
                     "좌표를 추측해서 쓰지 않고", "현재 위치를 목표 근처인 것처럼", "conf와 caveats는 서로 맞게"):
            self.assertIn(frag, p)
        self.assertNotIn("클래식", p)  # 기존 규칙: 프롬프트에 한국어 '클래식'을 쓰지 않는다

    def test_tools_deep_with_game(self):
        c = cr.build_cmd("p", game_mcp=GAME, local_mcp=LOCAL, state_mcp=STATE)
        al = allowed(c)
        for t in ["WebSearch", "WebFetch", *cr.GAME_TOOLS, *cr.LOCAL_TOOLS, *cr.MCP_TOOLS]:
            self.assertIn(t, al)
        self.assertEqual(c[c.index("--tools") + 1], "WebSearch,WebFetch")
        cfg = json.loads(c[c.index("--mcp-config") + 1])
        self.assertIn("wowgame", cfg["mcpServers"])

    def test_fast_has_no_game_or_web_and_no_filler(self):
        c = cr.build_cmd("p", tier="fast", game_mcp=GAME, local_mcp=LOCAL, state_mcp=STATE)
        al = allowed(c)
        self.assertFalse([t for t in al if "wowgame" in t or t in ("WebSearch", "WebFetch")])
        self.assertEqual(c[c.index("--tools") + 1], "")
        p = sysprompt(c)
        for frag in ("위치 질문 규칙", "자세한 확인 결과를 곧 이어서", "좌표를 추측하지 않고",
                     "'찾아보시는 것을 권합니다' 같은 일반 조언으로 줄을 채우지 않는다"):
            self.assertIn(frag, p)

    def test_numeric_id_token_rule_both_tiers(self):
        for p in (cr.deep_system_prompt(), sysprompt(cr.build_cmd("p", tier="fast"))):
            for frag in ("ID 토큰 규칙", "{q:ID}", "{g:ID}", "{i:ID}", "따옴표로 감싸지 않는다", "ID를 확인하지 못한 이름만 평문"):
                self.assertIn(frag, p)

    def test_prompt_shows_map_id_and_quest_id(self):
        p = cr.build_prompt(cr.validate_query(GOOD))
        self.assertIn("지도 ID 1442", p)
        self.assertIn("디딤돌(ID 79192, 레벨 24)", p)


class LocalWagoToolsTest(unittest.TestCase):
    """wowlocal wago DB2 확장(docs/14 11절): 새 도구 9개와 1순위 안내."""
    NEW = ("local_spell", "local_ability", "local_talent", "local_recipe", "local_enchant", "local_achievement",
           "local_faction", "local_race", "local_dungeon")

    def test_tool_list_matches_server(self):
        import local_mcp
        served = {t["name"] for t in local_mcp.TOOLS}
        mine = {t.split("__")[-1] for t in cr.LOCAL_TOOLS}
        self.assertEqual(mine, served)
        for t in self.NEW:
            self.assertIn(f"mcp__wowlocal__{t}", cr.LOCAL_TOOLS)

    def test_fast_allows_new_local_tools_limit_two(self):
        c = cr.build_cmd("p", tier="fast", local_mcp=LOCAL)
        for t in self.NEW:
            self.assertIn(f"mcp__wowlocal__{t}", allowed(c))
        p = sysprompt(c)
        self.assertIn("최대 2번", p)
        self.assertIn("local_ability", p)
        self.assertNotIn("wowdb", p)

    def test_deep_local_prompt_priorities(self):
        for frag in ("wowlocal이 1순위", "포에버 빌드 71139", "습득 레벨과 플레이어 레벨을 대조",
                     "local_ability로 플레이어 레벨 이하의 최고 랭크", "다음 랭크의 습득 레벨",
                     "wowdb는 직업·레벨 가이드, 사냥터(camp), legacy"):
            self.assertIn(frag, cr.LOCAL_PROMPT)
        self.assertNotIn("기술(스펠)과 랭크, 특성은 wowdb로 확인한다", cr.LOCAL_PROMPT)


class GameHarvestTest(unittest.TestCase):
    def test_game_coord_rule(self):
        self.assertEqual(cr.game_coord(0.437), 43.7)
        self.assertEqual(cr.game_coord(1), 100.0)
        self.assertEqual(cr.game_coord(43.7), 43.7)   # 이미 백분율
        for bad in (150, -0.1, None, True, "0.4"):
            self.assertIsNone(cr.game_coord(bad))

    def test_waypoint_to_quest_entity(self):
        st = {}
        cr.harvest_game(batch_body(WAYPOINT_OK), st)
        e = st[f"q:{QID}"]
        self.assertEqual((e["map"], e["x"], e["y"], e["loc"]), (1442, 43.7, 61.2, "game"))

    def test_empty_or_bad_returns_ignored(self):
        st = {}
        res = [{"api": "C_QuestLog.GetNextWaypoint", "args": [QID], "ok": True, "data": [None]},
               {"api": "C_QuestLog.GetNextWaypoint", "args": [1], "ok": True, "data": [1442, 0, 0]},
               {"api": "C_QuestLog.GetNextWaypoint", "args": [2], "ok": False, "err": "rpc_off"},
               {"api": "C_QuestLog.GetNextWaypoint", "args": [3], "ok": True, "trunc": True, "data": "[1442,0.4"},
               {"api": "C_QuestLog.GetNextWaypoint", "ok": True, "data": [1442, 0.4, 0.5]}]  # args 없음
        cr.harvest_game(batch_body(res), st)
        self.assertEqual(st, {})

    def test_priority_map_pins_over_waypoint(self):
        """빌드 71139 [관찰]: GetNextWaypoint 는 값이 없고 GetQuestsOnMap 이 값을 준다 → 지도 핀이 우선."""
        st = {}
        pois = {"api": "C_QuestLog.GetQuestsOnMap", "args": [1442], "ok": True,
                "data": [[{"questID": QID, "mapID": 1442, "x": 0.1, "y": 0.2}, {"questID": 5, "x": 0.3, "y": 0.4}]]}
        cr.harvest_game(batch_body([WAYPOINT_OK[0], pois]), st)
        self.assertEqual((st[f"q:{QID}"]["x"], st[f"q:{QID}"]["y"]), (10.0, 20.0))
        self.assertEqual((st["q:5"]["map"], st["q:5"]["x"]), (1442, 30.0))  # 지도 핀만 있는 퀘스트
        st2 = {}
        cr.harvest_game(batch_body([pois]), st2)
        cr.harvest_game(json.dumps(WAYPOINT_OK[0]), st2)  # wow_call 단일 결과 형식: Waypoint 가 핀을 덮지 않는다
        self.assertEqual(st2[f"q:{QID}"]["x"], 10.0)
        st3 = {}
        cr.harvest_game(json.dumps(WAYPOINT_OK[0]), st3)   # 핀이 없으면 Waypoint 를 쓴다
        self.assertEqual(st3[f"q:{QID}"]["x"], 43.7)

    def test_saved_quest_pois_from_player_state(self):
        body = json.dumps({"category": "quest_pois", "data": [
            {"questID": QID, "mapID": 1442, "x": 43.7, "y": 61.2, "text": "", "src": "poi"},
            {"questID": 7, "mapID": 1442, "x": 0, "y": 0}]}, ensure_ascii=False)
        st = {}
        cr.harvest_state_pois(body, st)
        self.assertEqual((st[f"q:{QID}"]["map"], st[f"q:{QID}"]["x"], st[f"q:{QID}"]["loc"]), (1442, 43.7, "game"))
        self.assertNotIn("q:7", st)                                    # 0,0 은 위치 없음
        cr.harvest_state_pois(json.dumps({"category": "quests", "data": [{"questID": 1, "mapID": 1, "x": 5, "y": 5}]}), st)
        self.assertNotIn("q:1", st)                                    # 다른 카테고리는 무시
        import progress as pg
        f = pg.facts_from_tool_result("mcp__wowfstate__player_state", body, {"quests": [{"id": QID, "title": "디딤돌"}]})
        self.assertEqual(f[0]["text"], "디딤돌 목표 위치: 지도 ID 1442 (43.7, 61.2) (자료: 저장된 게임 핀)")
        self.assertEqual(f[0]["ref"]["loc"], "game")
        self.assertEqual(pg.facts_from_tool_result("mcp__wowfstate__player_state", body, {}), [])   # 로그에 없는 핀은 사실 아님

    def test_waypoint_for_map(self):
        st = {}
        cr.harvest_game(batch_body([{"api": "C_QuestLog.GetNextWaypointForMap", "args": [QID, 1442], "ok": True,
                                     "data": [0.5, 0.25]}]), st)
        self.assertEqual((st[f"q:{QID}"]["map"], st[f"q:{QID}"]["x"], st[f"q:{QID}"]["y"]), (1442, 50.0, 25.0))

    def test_wowdb_quest_does_not_erase_game_coords(self):
        st = {}
        cr.harvest_game(batch_body(WAYPOINT_OK), st)
        cr.harvest_entities(json.dumps({"kind": "quest", "name": "Stepping Stones", "path": "/forever/quests/stepping-stones",
                                        "data": [{"id": QID, "level": 24}]}), st)
        e = st[f"q:{QID}"]
        self.assertEqual((e["n"], e["map"], e["x"], e["loc"]), ("Stepping Stones", 1442, 43.7, "game"))

    def test_refs_carry_game_coords(self):
        st = {}
        cr.harvest_game(batch_body(WAYPOINT_OK), st)
        res = {"lines": [f"{{q:{QID}}} 목표 위치: 돌발톱 산맥 (43.7, 61.2), 지도 ID 1442, 출처: 게임 클라이언트"],
               "entities": st}
        out = cr.finalize_refs(res, GOOD["meta"])
        r = out["refs"][0]
        self.assertEqual((r["k"], r["id"], r["map"], r["x"], r["y"], r["loc"]), ("q", QID, 1442, 43.7, 61.2, "game"))
        self.assertEqual((r["n"], r["ko"], r["lv"]), ("디딤돌", "디딤돌", 24))
        self.assertNotIn("_lp", r)
        self.assertNotIn("_lp", out["entities_used"][f"q:{QID}"])

    def _stream(self, events):
        lines = [json.dumps(e, ensure_ascii=False) for e in events] + [
            json.dumps({"type": "result", "is_error": False,
                        "structured_output": {"lines": [f"{{q:{QID}}} (43.7, 61.2)"], "conf": "high"}})]

        class P:
            returncode = 0

            def __init__(self, *a, **k):
                self.stdout = io.StringIO("\n".join(lines) + "\n")
                self.stderr = io.StringIO("")

            def wait(self):
                return 0

            def kill(self):
                pass
        return cr.ask(GOOD, on_event=lambda e: None, popen=P, game_mcp=GAME)

    @staticmethod
    def _use(tid, name):
        return {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": tid, "name": name, "input": {}}]}}

    @staticmethod
    def _result(tid, body):
        return {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": tid,
                                                          "content": [{"type": "text", "text": body}]}]}}

    def test_ask_stream_harvests_only_wowgame_results(self):
        body = batch_body(WAYPOINT_OK)
        r = self._stream([self._use("t1", "mcp__wowgame__wow_batch"), self._result("t1", body)])
        self.assertEqual(r["entities"][f"q:{QID}"]["loc"], "game")
        # 같은 JSON 이 웹 페이지 결과로 와도 게임 좌표로 받지 않는다(주입 방지)
        r = self._stream([self._use("w1", "WebFetch"), self._result("w1", body)])
        self.assertNotIn(f"q:{QID}", r["entities"])


class GameMcpArgsEchoTest(unittest.TestCase):
    def test_batch_results_echo_args(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td) / "rpc"
            srv = gm.GameServer(d, None, timeout=3)
            stop = threading.Event()

            def responder():
                while not stop.is_set():
                    for p in d.glob("c*.req.json"):
                        out = d / p.name.replace(".req.json", ".res.json")
                        if not out.exists():
                            req = json.loads(p.read_text(encoding="utf-8"))
                            out.write_text(json.dumps({"id": req["id"], "ok": True, "ms": 1, "data": [1442, 0.437, 0.612]}),
                                           encoding="utf-8")
                    time.sleep(0.02)
            th = threading.Thread(target=responder, daemon=True)
            th.start()
            try:
                out = srv.t_batch({"calls": [{"api": "C_QuestLog.GetNextWaypoint", "args": [QID]}]})
            finally:
                stop.set()
                th.join(1)
            self.assertEqual(out["results"][0]["args"], [QID])
            st = {}
            cr.harvest_game(json.dumps(out), st)
            self.assertEqual(st[f"q:{QID}"]["x"], 43.7)


def _fn(name, args, rets):
    a = ",".join(f'{{ Name = "{n}", Type = "number", Nilable = false }}' for n in args)
    r = ",".join(f'{{ Name = "{n}", Type = "number", Nilable = false }}' for n in rets)
    return f'{{ Name = "{name}", Type = "Function", Arguments = {{ {a} }}, Returns = {{ {r} }} }},'


def _doc(var, ns, fns):
    return (f'local {var} = {{ Name = "{var}", Type = "System", Namespace = "{ns}", Environment = "All", '
            f'Functions = {{ {"".join(fns)} }}, Events = {{}}, Tables = {{}} }}\n')


class SearchSynonymTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        src = {
            "QuestLogDocumentation.lua": _doc("QuestLog", "C_QuestLog", [
                _fn("GetNextWaypoint", ["questID"], ["mapID", "x", "y"]),
                _fn("GetNextWaypointText", ["questID"], ["waypointText"]),
                _fn("GetNextWaypointForMap", ["questID", "uiMapID"], ["x", "y"]),
                _fn("GetQuestObjectives", ["questID"], ["objectives"]),
                _fn("GetMaxNumQuests", [], ["maxNumQuests"]),
                _fn("GetTitleForQuestID", ["questID"], ["title"]),
                _fn("GetRequiredMoney", ["questID"], ["requiredMoney"]),
                _fn("GetLogIndexForQuestID", ["questID"], ["questLogIndex"])]),
            "TaskQuestDocumentation.lua": _doc("TaskQuest", "C_TaskQuest", [
                _fn("GetQuestLocation", ["questID", "uiMapID"], ["locationX", "locationY"])]),
            "MapDocumentation.lua": _doc("Map", "C_Map", [
                _fn("GetPlayerMapPosition", ["uiMapID"], ["position"]),
                _fn("GetMapInfoAtPosition", ["uiMapID", "x", "y"], ["info"])]),
        }
        cls.cat, _ = ac.build_catalog_from_sources(src, {"repo": "t", "ref": "t", "sha": "0"})

    def top(self, q, n=3):
        return [r["full"] for r in ac.search(q, None, n, self.cat)]

    def test_quest_location_queries_surface_waypoint(self):
        for q in ("quest waypoint", "quest location", "quest coordinates", "where quest objective", "quest pin",
                  "퀘스트 위치", "퀘스트 좌표"):
            self.assertIn("C_QuestLog.GetNextWaypoint", self.top(q), q)

    def test_exact_words_still_win(self):
        self.assertEqual(self.top("map position", 1), ["C_Map.GetPlayerMapPosition"])
        self.assertIn("C_QuestLog.GetQuestObjectives", self.top("quest objective"))

    def test_synonyms_do_not_change_allow_rules(self):
        for bad in ("UnitName", "C_FriendList.GetFriendInfo", "GetGuildInfo"):
            self.assertFalse(ac.is_allowed(bad, None, ["player"])[0])


if __name__ == "__main__":
    unittest.main()
