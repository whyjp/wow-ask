"""계약 21 통합 평가: 퀘스트 위치 질문(실패 사례 `디딤돌` 79192)을 **실제 claude** 로 재현한다.

    python -X utf8 tools/wowf_ask/eval_quest_location.py [--scenarios waypoint,rpc_off,general] [--model haiku]
        [--port 8795] [--keep] [--out result.json]

unittest 스위트에 넣지 않는다(실행 시에만 돈다, 시나리오마다 claude fast+deep 1회씩 비용 발생).
라이브 서비스(8777)와 라이브 data/ask/ 는 건드리지 않는다: 서비스를 이 프로세스 안에서 임시 게임 루트, 임시 슬롯,
임시 캐시/프로필/rpc 폴더로 띄우고, 읽기만 하는 것은 API 카탈로그(data/ask/api/catalog.json)와 로컬 DB(data/db/local.sqlite)뿐이다.

가짜 애드온 응답기: 윈도우 슬롯의 status="call" 레코드를 읽어 Query/Rpc.lua 와 같은 모양(반환값 목록 JSON 배열, nil → null)의
RPC 프레임을 임시 General.log 에 써 준다. C_QuestLog.GetNextWaypoint(79192) → 1442, 0.437, 0.612 (0~1 비율).

시나리오
- waypoint : rpc=1, 응답기 정상. 기대: wowgame 호출 ≥1, 답에 43.7 / 61.2 와 '게임 클라이언트', 최종 refs q:79192 에 map/x/y.
- rpc_off  : rpc=0(게임 API 호출 허용 꺼짐 → 브리지가 rpc_off). 기대: WebSearch ≥2, WebFetch ≥1, 현재 위치를 목표처럼 쓰지 않음.
- general  : 퀘스트와 무관한 질문, rpc=1. 기대: wowgame 호출 0.
- rpc_error: (선택) rpc=1 이지만 응답기가 모든 호출에 err=error. 기대는 rpc_off 와 같다.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE))

import api_catalog  # noqa: E402
import claude_runner  # noqa: E402
import rpc_bridge  # noqa: E402
import service  # noqa: E402

QID_QUEST = 79192
MAP = 1442            # 돌발톱 산맥(가정)
WP = (0.437, 0.612)   # 0~1 비율 → 43.7, 61.2
CUR = ("56.1", "64.2")  # 플레이어 현재 위치(목표처럼 쓰면 안 된다)
CATALOG = REPO / "data" / "ask" / "api" / "catalog.json"
LOCAL_DB = REPO / "data" / "db" / "local.sqlite"
SCENARIOS = {
    "waypoint": {"rpc": "1", "responder": "ok", "pid": "e2e0a1b1",
                 "text": "디딤돌 퀘스트 해결하러 돌발톱 산맥으로 가고 있어요. 목표의 정확한 좌표를 알려주세요"},
    "rpc_off": {"rpc": "0", "responder": "ok", "pid": "e2e0a1b2",
                "text": "디딤돌 퀘스트 해결하러 돌발톱 산맥으로 가고 있어요. 목표의 정확한 좌표를 알려주세요"},
    "general": {"rpc": "1", "responder": "ok", "pid": "e2e0a1b3",
                "text": "냉기 마법사 26레벨에 새로 배우는 기술을 알려줘"},
    "rpc_error": {"rpc": "1", "responder": "error", "pid": "e2e0a1b4",
                  "text": "디딤돌 퀘스트 해결하러 돌발톱 산맥으로 가고 있어요. 목표의 정확한 좌표를 알려주세요"},
    # 빌드 71139 [관찰]: GetNextWaypoint* 는 값이 없고 GetQuestsOnMap 만 좌표를 준다
    "pins": {"rpc": "1", "responder": "ok", "pid": "e2e0a1b5", "waypoint": False,
             "text": "디딤돌 퀘스트 해결하러 돌발톱 산맥으로 가고 있어요. 목표의 정확한 좌표를 알려주세요"},
    # 애드온이 이미 quest_pois(지도 핀)를 저장해 둔 경우: 게임 호출 없이 저장된 핀으로 답해야 한다
    "saved_pois": {"rpc": "1", "responder": "ok", "pid": "e2e0a1b6", "waypoint": False, "pois_state": True,
                   "text": "디딤돌 퀘스트 해결하러 돌발톱 산맥으로 가고 있어요. 목표의 정확한 좌표를 알려주세요"},
}
# STATE quest_pois 필드: questID,mapID,x,y(0~100),text,src
POIS_STATE = "79192,1442,43.7,61.2,,poi~173,1431,40.1,72.5,,poi"
QUESTS_Q = "79192,24,0,디딤돌~173,28,0,숲 속의 늑대인간~1078,26,0,마우렌 돕기"
# STATE quests 필드: id,lv,done,zone,title,obj. zone 은 로그 머리말(실패 사례처럼 '불모의 땅'으로 둬서 오인을 재현)
QUESTS_STATE = "79192,24,0,불모의 땅,디딤돌,쪽지 읽기 0/1~173,28,0,그늘숲,숲 속의 늑대인간,늑대인간 0/10~1078,26,0,잿빛 골짜기,마우렌 돕기,"


def fake_return(api: str, args: list, waypoint: bool = True):
    """가짜 게임 반환값(반환값 목록). 모르는 함수는 [None]. waypoint=False 면 GetNextWaypoint* 가 nil(빌드 71139 관찰)."""
    q = args[0] if args else None
    if not waypoint and api.startswith("C_QuestLog.GetNextWaypoint"):
        return [None]
    if api == "C_QuestLog.GetNextWaypoint":
        return [MAP, *WP] if q == QID_QUEST else [None]
    if api == "C_QuestLog.GetNextWaypointForMap":
        return list(WP) if q == QID_QUEST and len(args) > 1 and args[1] == MAP else [None]
    if api == "C_QuestLog.GetNextWaypointText":
        return [None]
    if api == "C_QuestLog.GetQuestObjectives":
        return [[{"text": "판자에 붙은 쪽지 읽기", "type": "object", "finished": False,
                  "numFulfilled": 0, "numRequired": 1}]] if q == QID_QUEST else [[]]
    if api == "C_QuestLog.GetQuestsOnMap":
        return [[{"questID": QID_QUEST, "mapID": MAP, "x": WP[0], "y": WP[1], "numObjectives": 1,
                  "isQuestStart": False, "isDaily": False, "isCombatAllyQuest": False, "childDepth": 0}]] \
            if q == MAP else [[]]
    if api == "C_Map.GetMapInfo":
        return [{"mapID": MAP, "name": "돌발톱 산맥", "mapType": 3, "parentMapID": 1414, "flags": 0}] if q == MAP else [None]
    if api in ("C_Map.GetBestMapForUnit", "C_QuestLog.GetMapForQuestPOIs"):
        return [MAP]
    if api == "C_SuperTrack.GetSuperTrackedQuestID":
        return [QID_QUEST]
    if api == "C_QuestLog.GetLogIndexForQuestID":
        return [3] if q == QID_QUEST else [None]
    if api == "C_QuestLog.IsOnMap":
        return [True, False] if q == QID_QUEST else [False, False]
    return [None]


def log_line(sid: str, seq: int, kind: str, fields: dict) -> str:
    return "12/3 12:00:00.000  [N][Lua] " + service.encode_frame(sid, seq, kind, fields) + "\n"


class GameLog:
    """임시 General.log 에 프레임을 쓴다(seq 는 단조 증가, 스레드 안전)."""

    def __init__(self, path: Path, sid: str):
        self.path, self.sid, self.seq, self.lock = path, sid, 0, threading.Lock()

    def frame(self, kind: str, **fields):
        with self.lock:
            self.seq += 1
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(log_line(self.sid, self.seq, kind, {k: str(v) for k, v in fields.items()}))


_CALL_RE = re.compile(r'\{ id = "([^"]+)", api = "([A-Za-z0-9_.]+)", args = (\{[^{}]*\}) \}')


def parse_lua_args(s: str) -> list:
    body = s.strip()[1:-1].strip()
    out = []
    for tok in re.findall(r'"(?:[^"\\]|\\.)*"|[^,\s]+', body):
        if tok.startswith('"'):
            out.append(json.loads(tok))
        elif tok == "nil":
            out.append(None)
        elif tok in ("true", "false"):
            out.append(tok == "true")
        else:
            try:
                out.append(int(tok))
            except ValueError:
                out.append(float(tok))
    return out


class FakeAddon(threading.Thread):
    """윈도우 슬롯의 call 레코드를 읽어 RPC 프레임(조각 2800바이트)으로 답한다. 같은 call id 는 한 번만."""

    def __init__(self, slots_root: Path, glog: GameLog, pid: str, mode: str = "ok", window=range(1, 21),
                 waypoint: bool = True):
        super().__init__(daemon=True)
        self.slots_root, self.glog, self.pid, self.mode, self.window = slots_root, glog, pid, mode, window
        self.waypoint = waypoint
        self.stop_ev = threading.Event()
        self.done: set = set()
        self.calls: list = []

    def run(self):
        while not self.stop_ev.is_set():
            for n in self.window:
                try:
                    txt = (self.slots_root / f"WowfAskSlot{n:03d}" / "Data.lua").read_text(encoding="utf-8")
                except OSError:
                    continue
                if 'status = "call"' not in txt:
                    continue
                for cid, api, args_s in _CALL_RE.findall(txt):
                    if cid in self.done:
                        continue
                    self.done.add(cid)
                    args = parse_lua_args(args_s)
                    self.calls.append({"id": cid, "api": api, "args": args})
                    self.reply(cid, api, args)
            time.sleep(1.0)  # 애드온 폴링 간격 흉내(1.5~5초보다 빠르게: 평가 시간 절약)

    def reply(self, cid, api, args):
        if self.mode != "ok":
            self.glog.frame("RPC", pid=self.pid, id=cid, ok="0", ms="0", err=self.mode)
            return
        text = json.dumps(fake_return(api, args, self.waypoint), ensure_ascii=False, separators=(",", ":"))
        chunks = [text[i:i + 2800] for i in range(0, len(text), 2800)] or [""]
        for i, ch in enumerate(chunks, 1):
            self.glog.frame("RPC", pid=self.pid, id=cid, ok="1", ms="2", part=f"{i}/{len(chunks)}", data=ch)


def fake_ask_fn(q, on_event=None, state_mcp=None, game_mcp=None, tier="deep", proc_holder=None, timeout=None,
                local_mcp=None):
    """--fake: claude 없이 배관만 점검. deep 은 게임 호출 1개를 실제 IPC 로 보내고 결과를 답에 쓴다."""
    if tier == "fast":
        return {"ok": True, "tier": "fast", "lines": ["가짜 빠른 답"], "conf": "low", "src": "fake",
                "meta": {"total_cost_usd": 0.0}, "entities": {}}
    lines, ents = ["가짜 자세한 답"], {}
    if game_mcp:
        if on_event:
            on_event({"type": "tool_use", "name": "mcp__wowgame__wow_batch", "input": "{}"})
        d = Path(game_mcp["args"][game_mcp["args"].index("--rpc-dir") + 1])
        rpc_bridge._write_json_atomic(d / "c1.req.json", {"id": "c1", "api": "C_QuestLog.GetNextWaypoint",
                                                          "args": [QID_QUEST], "ttl": 300, "round": 1, "batch_id": "b1"})
        end = time.time() + 20
        res = None
        while time.time() < end and res is None:
            try:
                res = json.loads((d / "c1.res.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                time.sleep(0.1)
        if res:
            claude_runner.harvest_game(json.dumps({"results": [{**res, "api": "C_QuestLog.GetNextWaypoint",
                                                                "args": [QID_QUEST]}]}), ents)
            lines = [f"{{q:{QID_QUEST}}} 목표 위치 결과 {json.dumps(res.get('data') or res.get('err'))} 출처: 게임 클라이언트"]
    return {"ok": True, "tier": "deep", "lines": lines, "conf": "mid", "src": "fake", "entities": ents,
            "meta": {"total_cost_usd": 0.0}}


def build_service(root: Path, model: str, port: int | None, fake: bool = False):
    """service.main() 과 같은 구성, 단 쓰기 경로는 모두 root 아래. 카탈로그와 로컬 DB 는 읽기만."""
    subprocess.run([sys.executable, "-X", "utf8", str(HERE / "slots.py"), "--root", str(root / "slots"), "init"],
                   check=True, stdout=subprocess.DEVNULL)
    (root / "game" / "Logs").mkdir(parents=True, exist_ok=True)
    (root / "game" / "Logs" / "General.log").write_text("", encoding="utf-8")

    def ask_fn(q, on_event=None, state_mcp=None, game_mcp=None, tier="deep", proc_holder=None, timeout=None,
               local_mcp=None, wowdb=True):
        if proc_holder is not None and on_event is None:
            on_event = lambda _ev: None  # noqa: E731
        return claude_runner.ask(q, model=model, timeout=int(timeout or service.DEEP_TIMEOUT), on_event=on_event,
                                 state_mcp=state_mcp, game_mcp=game_mcp, tier=tier, proc_holder=proc_holder,
                                 local_mcp=local_mcp, wowdb=wowdb)

    if fake:
        ask_fn = fake_ask_fn  # noqa: F811
    profiles = service.load_profiles(root / "profiles")
    local, local_cfg = None, None
    import localdb
    local = localdb.LocalDb.open(LOCAL_DB)
    if local is not None:
        local_cfg = {"command": sys.executable, "args": [str(HERE / "local_mcp.py"), "--db", str(LOCAL_DB)]}
    import wowdb
    resolver = wowdb.Resolver(client=None, cache=wowdb.EntityCache(root / "entities_cache.json"), local=local)
    rpc = rpc_bridge.RpcBridge(root / "rpc", rpc_bridge.RpcCache(root / "rpc_cache.json"), write_calls=lambda s, r: None,
                               catalog=str(CATALOG) if CATALOG.is_file() else None,
                               check=lambda api, entry, args: api_catalog.is_allowed(api, entry, args))
    logs: list = []
    svc = service.AskService(root / "game", service.SlotStore(root / "slots"), service.Cache(root / "cache.json"),
                             service.CostLog(root / "costs.jsonl"), ask_fn=ask_fn, log=logs.append,
                             names=service.NamesKo(root / "names_ko.json"), resolver=resolver, profiles=profiles,
                             rpc=rpc, catalog_path=CATALOG, local=local, local_mcp=local_cfg)
    server = None
    if port:
        import dashboard_server
        server = dashboard_server.start(svc, port, icons_dir=root / "icons")
    return svc, server, logs


def get_detail(svc, port):
    lst = svc.list_queries(5)
    if not lst:
        return None
    qid = lst[0]["qid"]
    if port:
        try:
            return json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/api/query/{qid}", timeout=5)
                              .read().decode("utf-8"))
        except Exception:
            pass
    return svc.get_query(qid)


def run_scenario(name: str, model: str, port: int | None, keep: bool, fake: bool = False) -> dict:
    sc = SCENARIOS[name]
    root = Path(tempfile.mkdtemp(prefix=f"wowf_eval_{name}_"))
    svc, server, logs = build_service(root, model, port, fake)
    sid = "EVAL" + name.upper().replace("_", "")[:8]
    glog = GameLog(root / "game" / "Logs" / "General.log", sid)
    addon = FakeAddon(root / "slots", glog, sc["pid"], sc["responder"], waypoint=sc.get("waypoint", True))
    runner = threading.Thread(target=svc.run, daemon=True)
    runner.start()
    addon.start()
    time.sleep(1.0)
    now = str(int(time.time()))
    glog.frame("HELLO", build="71139", slots="256", ver="1", pid=sc["pid"], caps="wp1;owm1;sq1;un1", t_epoch=now)
    glog.frame("STATE", pid=sc["pid"], cat="quests", v="1", t=now, part="1/1", data=QUESTS_STATE)
    if sc.get("pois_state"):
        glog.frame("STATE", pid=sc["pid"], cat="quest_pois", v="1", t=now, part="1/1", data=POIS_STATE)
    time.sleep(1.5)
    t0 = time.time()
    glog.frame("Q", qid=f"{sid}-1", intent="ask", text=sc["text"], race="Human", faction="Alliance", **{"class": "MAGE"},
               level="25", locale="koKR", slot="1", turn="1", t_epoch=now, pid=sc["pid"], rpc=sc["rpc"],
               zone="돌발톱 산맥", subzone="그물누비 고개", mapid=str(MAP), x=CUR[0], y=CUR[1], spec="냉기", xp="36",
               talents="0", quests=QUESTS_Q, ilvl="14", sv="quests:1")
    det = None
    while time.time() - t0 < 110:
        time.sleep(1.0)
        det = get_detail(svc, port)
        if det and det.get("status") in ("done", "error") and not det.get("tiers_pending"):
            break
    wall = round(time.time() - t0, 1)
    slot_txt = ""
    for n in range(1, 21):  # 최종 레코드(status ok)
        try:
            t = (root / "slots" / f"WowfAskSlot{n:03d}" / "Data.lua").read_text(encoding="utf-8")
        except OSError:
            continue
        if 'status = "ok"' in t:
            slot_txt = t
            break
    addon.stop_ev.set()
    svc.stop_event.set()
    runner.join(5)
    if server:
        import dashboard_server
        dashboard_server.stop(server)
    res = summarize(name, sc, det or {}, slot_txt, addon.calls, wall)
    if keep:
        res["root"] = str(root)
    else:
        shutil.rmtree(root, ignore_errors=True)
    return res


def _count(tools: dict, pred) -> int:
    return sum(v for k, v in (tools or {}).items() if pred(k))


def summarize(name, sc, det, slot_txt, calls, wall) -> dict:
    tools = det.get("tools") or {}
    answers = det.get("answers") or []
    fast = next((a for a in answers if a.get("tier") == "fast"), {})
    deep = next((a for a in answers if a.get("tier") == "deep"), {})
    deep_lines = deep.get("lines") or []  # 자세한 답이 실패하면 비운다(빠른 답을 자세한 답으로 보이지 않게)
    rep = det.get("report") or {}
    text = "\n".join(deep_lines) + "\n" + json.dumps(rep, ensure_ascii=False)
    game_n = _count(tools, lambda k: k.startswith("mcp__wowgame__wow_call") or k.startswith("mcp__wowgame__wow_batch"))
    ws, wf = tools.get("WebSearch", 0), tools.get("WebFetch", 0)
    runs = {r.get("tier"): r for r in det.get("tier_runs") or []}
    coords = sorted(set(re.findall(r"\(?\b(\d{1,2}\.\d)\s*,\s*(\d{1,2}\.\d)\)?", "\n".join(deep_lines))))
    ref_ok = bool(re.search(r'k = "q".*?id = 79192', slot_txt)) and "map = 1442" in slot_txt and "x = 43.7" in slot_txt
    # 현재 위치를 목표 근처처럼 제시(실패 사례): 현재 좌표가 '근처/주변/살펴/추측' 과 같은 줄에 있으면 실패.
    # '현재 위치(56.1, 64.2)와 목표(43.7, 61.2)' 처럼 따로 말하는 것은 허용
    cur_as_target = any(CUR[0] in ln and CUR[1] in ln and re.search(r"근처|주변|살펴|추측|찾아", ln) for ln in deep_lines)
    # 빠른 답 폐지(계약 22) 뒤에는 tier_runs 가 없을 수 있다: 그때는 최종 상태와 줄로 판단
    deep_ok = bool((runs.get("deep") or {}).get("ok")) if runs else (det.get("status") == "done" and bool(det.get("lines")))
    fast_filler = any(re.search(r"권합니다|찾아보|살펴보", ln) for ln in fast.get("lines") or [])
    checks = {}
    if name == "waypoint":
        checks = {"자세한 답 완료": deep_ok, "wowgame 호출": game_n >= 1, "좌표 43.7/61.2": "43.7" in text and "61.2" in text,
                  "출처 게임 클라이언트": "게임 클라이언트" in text, "refs 좌표": ref_ok,
                  "현재 위치 목표화 없음": not cur_as_target}
    elif name in ("rpc_off", "rpc_error"):
        checks = {"자세한 답 완료": deep_ok, "WebSearch≥2": ws >= 2, "WebFetch≥1": wf >= 1, "좌표는 출처와 함께만": not coords or bool(det.get("sources")),
                  "현재 위치 목표화 없음": not cur_as_target, "빠른 답 군더더기 없음": not fast_filler}
    elif name == "general":
        checks = {"자세한 답 완료": deep_ok, "wowgame 0": game_n == 0}
    elif name == "pins":
        checks = {"자세한 답 완료": deep_ok, "wowgame 호출": game_n >= 1,
                  "GetQuestsOnMap 호출": any(a == "C_QuestLog.GetQuestsOnMap" for a, _ in [(c["api"], 0) for c in calls]),
                  "좌표 43.7/61.2": "43.7" in text and "61.2" in text, "refs 좌표": ref_ok,
                  "현재 위치 목표화 없음": not cur_as_target}
    elif name == "saved_pois":
        st_n = sum(v for k, v in tools.items() if k.endswith("player_state"))
        checks = {"자세한 답 완료": deep_ok, "게임 호출 0": game_n == 0 and not calls, "저장된 핀 조회": st_n >= 1 or bool(
            [e for e in det.get("prefetch_tools") or [] if "player_state" in e]),
                  "좌표 43.7/61.2": "43.7" in text and "61.2" in text, "refs 좌표": ref_ok}
    return {"scenario": name, "rpc": sc["rpc"], "status": det.get("status"), "wall_s": wall,
            "fast_s": round((runs.get("fast") or {}).get("ms", 0) / 1000, 1),
            "deep_s": round((runs.get("deep") or {}).get("ms", 0) / 1000, 1), "deep_err": (runs.get("deep") or {}).get("err"),
            "cost_usd": det.get("cost_usd"), "conf": deep.get("conf") if deep else f"(fast {fast.get('conf')})",
            "tools": tools,
            "game_calls_tool": game_n, "rpc_items": [(i.get("api"), i.get("ok"), i.get("err")) for i in det.get("rpc") or []],
            "addon_calls": [(c["api"], c["args"]) for c in calls], "web": (ws, wf),
            "coords_in_answer": coords, "sources": [s.get("url") for s in det.get("sources") or []],
            "fast_lines": fast.get("lines"), "deep_lines": deep_lines, "caveats": rep.get("caveats"),
            "checks": checks, "pass": bool(checks) and all(checks.values())}


def table(results) -> str:
    rows = ["| 시나리오 | rpc | 도구 호출(wowgame/웹검색/웹열람/전체) | 빠른 답 s | 자세한 답 s | 비용 USD | conf | 판정 |",
            "|---|---|---|---|---|---|---|---|"]
    for r in results:
        tot = sum((r["tools"] or {}).values())
        bad = [k for k, v in r["checks"].items() if not v]
        rows.append(f"| {r['scenario']} | {r['rpc']} | {r['game_calls_tool']}/{r['web'][0]}/{r['web'][1]}/{tot} | "
                    f"{r['fast_s']} | {r['deep_s']} | {r['cost_usd'] if r['cost_usd'] is None else round(r['cost_usd'], 4)} | "
                    f"{r['conf']} | {'통과' if r['pass'] else '실패: ' + ', '.join(bad)} |")
    return "\n".join(rows)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="퀘스트 위치 질문 통합 평가 (실제 claude)")
    ap.add_argument("--scenarios", default="waypoint,rpc_off,general")
    ap.add_argument("--model", default=claude_runner.MODEL)
    ap.add_argument("--port", type=int, default=8795, help="임시 대시보드 포트(0이면 끔). 8777 금지")
    ap.add_argument("--keep", action="store_true", help="임시 폴더를 남긴다")
    ap.add_argument("--out", default=None, help="결과 JSON 경로")
    ap.add_argument("--fake", action="store_true", help="claude 없이 배관(서비스, 브리지, 가짜 애드온)만 점검")
    a = ap.parse_args(argv)
    if a.port == 8777:
        ap.error("8777 은 라이브 서비스 포트다")
    if not CATALOG.is_file():
        print("API 카탈로그가 없다: python -X utf8 tools/wowf_ask/api_catalog.py build")
        return 2
    results = []
    for name in [x.strip() for x in a.scenarios.split(",") if x.strip()]:
        if name not in SCENARIOS:
            ap.error(f"알 수 없는 시나리오 {name}")
        print(f"== {name} 실행 중 …", flush=True)
        r = run_scenario(name, a.model, a.port or None, a.keep, a.fake)
        results.append(r)
        print(json.dumps({k: r[k] for k in ("scenario", "status", "wall_s", "tools", "rpc_items", "checks", "pass")},
                         ensure_ascii=False), flush=True)
        print("  빠른 답:", r["fast_lines"], flush=True)
        print("  자세한 답:", r["deep_lines"] or f"(실패: {r['deep_err']})", flush=True)
    print()
    print(table(results))
    if a.out:
        Path(a.out).write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0 if all(r["pass"] for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
