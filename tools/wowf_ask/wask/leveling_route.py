"""레벨업 동선 근거 계산(정적 데이터만). 표준 라이브러리만 쓴다.

사용자 사례: 한 지역의 지금 레벨대 퀘스트를 다 하면 남은 퀘스트는 레벨이 높거나 선행이 막혀 바로 하기 어렵다.
그때는 같은 레벨대의 다른 지역을 돌며 퀘스트를 하고, 레벨이 오른 뒤 처음 지역의 남은 퀘스트로 돌아온다.
이 모듈은 그 판단의 근거(지역별 남은 퀘스트 수, 소진 여부, 돌아올 레벨, 이동 수단 근거)만 계산한다.
어디로 갈지 고르는 추론은 LLM 이 한다. 데이터가 없으면 추정하지 않고 `unknown`/`data_gaps` 로 돌려준다.

판정 기준(상수, 게임 규칙이 아니라 이 도구의 기준이다):
- 편한 퀘스트: 퀘스트 레벨이 [내 레벨 - COMFORT_BELOW, 내 레벨 + COMFORT_ABOVE] 안이고 최소 레벨(min_level) <= 내 레벨.
- 지금 할 수 있는 퀘스트: 편하고, 선행이 충족된 것. 같은 지역의 편한 퀘스트를 먼저 하면 열리는 연계도 센다(reachable).
- 소진(exhausted): 현재 지역에서 지금 할 수 있는 퀘스트가 EXHAUSTED_MAX 개 이하.
- 돌아올 레벨(return_at_level): 지금은 레벨이 높아 못 하는 남은 퀘스트가 RETURN_MIN 개 이상 '할 수 있음'이 되는 가장 낮은 레벨
  (내 레벨 + 1 부터 RETURN_HORIZON 레벨 위까지 본다).
- 후보 지역: 반대 진영 지역(zone_levels.faction)과 지역 레벨대가 [내 레벨 - COMFORT_BELOW, 내 레벨 + COMFORT_ABOVE] 와
  겹치지 않는 지역은 빼고, 레벨대 안(fits)을 먼저, 그다음 지금 할 수 있는 퀘스트 수로 줄 세운다.
- 이동: map_pois 의 배·비행선·전차(목적 지도 id 가 있는 것), taxi_nodes/taxi_paths(비행 경로, 클라이언트 표 + forever-db 비행 시간),
  travel_links(forever-db 배·비행선 노선과 포털, 양 끝 지역이 확인된 것)만 쓴다. 대륙을 넘는 이동은 travel_links 근거가 있을 때만 낸다.
  근거가 없으면 travel=unknown.
"""
from __future__ import annotations

import json
import sqlite3

COMFORT_BELOW = 4
COMFORT_ABOVE = 2
EXHAUSTED_MAX = 2
RETURN_MIN = 3
RETURN_HORIZON = 10
MAX_CANDIDATES = 6
SAMPLE = 4
CURVE_STEPS = 6
COMMUNITY_ORIGINS = ("delta", "traces", "fixes")

XP_GAP = ("퀘스트 경험치: 이 응답은 지역별 경험치를 합산하지 않는다(후보의 xp=null). 현재 지역의 퀘스트 경험치 합계와 레벨업 여부는 "
          "local_zone_xp 로 본다(로컬 DB 에 quest_xp 표가 있을 때). 이 응답에서 경험치 수치를 지어내지 않는다.")
FLAG_GAP = ("반복·일일·정예·상호 배타 퀘스트를 거르지 못했다(QuestieDB questFlags, specialFlags, exclusiveTo 를 빌드가 읽지 않음). "
            "개수에 이런 퀘스트가 섞일 수 있다.")
ADJ_GAP = "지역 인접(걸어서 이어지는 경계) 정보는 DB 에 없다. 걸어서 가는 길은 모른다."


def comfortable(level, min_level, at: int) -> bool:
    if not isinstance(level, int) or level <= 0:
        return False
    return at - COMFORT_BELOW <= level <= at + COMFORT_ABOVE and (min_level or 0) <= at


def prereq_ok(q: dict, done: set) -> bool:
    g, s = q["group"], q["single"]
    return all(x in done for x in g) and (not s or any(x in done for x in s))


def reachable(quests: list[dict], done: set, at: int) -> list[dict]:
    """레벨 at 에서 할 수 있는 퀘스트: 편하고, 선행이 완료됐거나 같은 목록에서 먼저 할 수 있는 퀘스트로 충족되는 것(고정점)."""
    have = set(done)
    out: list[dict] = []
    pending = [q for q in quests if comfortable(q["level"], q["min_level"], at)]
    changed = True
    while changed:
        changed = False
        rest = []
        for q in pending:
            if prereq_ok(q, have):
                out.append(q)
                have.add(q["id"])
                changed = True
            else:
                rest.append(q)
        pending = rest
    return out


# ---------------------------------------------------------------- 데이터 적재
def _ids(v) -> list[int]:
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except ValueError:
            return []
    return [x for x in v if isinstance(x, int) and not isinstance(x, bool)] if isinstance(v, list) else []


def _has(con: sqlite3.Connection, table: str) -> bool:
    return bool(con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone())


def load_zones(con: sqlite3.Connection) -> dict[int, dict]:
    """zone_levels(지역 레벨대, 출처 둘) → {area_id: {...}}. 같은 지역의 출처 행은 하나로 묶고 값이 다르면 둘 다 싣는다."""
    zones: dict[int, dict] = {}
    if not _has(con, "zone_levels"):
        return zones
    rows = con.execute("SELECT z.ui_map_id, z.area_id, z.name_en, z.name_ko, z.level_min, z.level_max, z.faction, z.source, "
                       "a.continent_id FROM zone_levels z LEFT JOIN areas a ON a.kind='area' AND a.id=z.area_id "
                       "WHERE z.area_id IS NOT NULL ORDER BY (z.source LIKE 'openmap@%') DESC, z.source").fetchall()
    for um, aid, en, ko, lo, hi, fac, src, cont in rows:
        z = zones.get(aid)
        if z is None:
            zones[aid] = {"area_id": aid, "ui_map_id": um, "name_ko": ko, "name_en": en, "level_min": lo, "level_max": hi,
                          "faction": fac, "continent_id": cont, "level_sources": [{"source": src, "min": lo, "max": hi}]}
        else:
            z["level_sources"].append({"source": src, "min": lo, "max": hi})
    return zones


def area_to_zone(con: sqlite3.Connection, zones: dict) -> dict[int, int]:
    """하위 지역 id → zone_levels 에 있는 상위 지역 id."""
    parent = {r[0]: r[1] for r in con.execute("SELECT id, parent_id FROM areas WHERE kind='area'")}
    out: dict[int, int] = {}
    for aid in parent:
        cur, guard = aid, 0
        while cur not in zones and parent.get(cur) and guard < 8:
            cur, guard = parent[cur], guard + 1
        if cur in zones:
            out[aid] = cur
    for z in zones:
        out[z] = z
    return out


def load_quests(con: sqlite3.Connection, a2z: dict, eligible) -> tuple[dict[int, list[dict]], int]:
    """지역별 퀘스트(eligible(row) 가 참인 것). row 는 (race_mask, class_mask) 를 담은 dict. 반환: ({zone: [q]}, 제외 수)."""
    has_titles = _has(con, "quest_titles_ko")
    titles = {r[0]: r[1] for r in con.execute("SELECT quest_id, title_ko FROM quest_titles_ko")} if has_titles else {}
    cols = {r[1] for r in con.execute("PRAGMA table_info(quests)")}
    org = "origin" if "origin" in cols else "'base'"
    by_zone: dict[int, list[dict]] = {}
    skipped = 0
    for qid, ko, en, lv, ml, rm, cm, zid, g, s, origin in con.execute(
            f"SELECT id, name_ko, name_en, level, min_level, race_mask, class_mask, zone_id, pre_quest_group, "
            f"pre_quest_single, {org} FROM quests WHERE zone_id > 0"):
        z = a2z.get(zid)
        if z is None:
            continue
        if not eligible({"race_mask": rm, "class_mask": cm}):
            skipped += 1
            continue
        by_zone.setdefault(z, []).append({"id": qid, "name": titles.get(qid) or ko or (f"{en}(한국어 이름 미확인)" if en else None),
                                          "level": lv if isinstance(lv, int) else None, "min_level": ml or 0,
                                          "group": _ids(g), "single": _ids(s), "origin": origin or "base"})
    return by_zone, skipped


# ---------------------------------------------------------------- 지역 요약
def _brief(q: dict) -> dict:
    d = {"id": q["id"], "name": q["name"], "level": q["level"]}
    if q["min_level"]:
        d["min_level"] = q["min_level"]
    if q["origin"] in COMMUNITY_ORIGINS:
        d["status"] = "community"
    return d


def zone_summary(quests: list[dict], done: set, in_log: set, level: int) -> dict:
    todo = [q for q in quests if q["id"] not in done]
    now = reachable([q for q in todo if q["id"] not in in_log], done, level)
    now_ids = {q["id"] for q in now}
    direct = [q for q in now if prereq_ok(q, done)]
    blocked = [q for q in todo if q["id"] not in now_ids and q["id"] not in in_log
               and comfortable(q["level"], q["min_level"], level) and not prereq_ok(q, done)]
    high = [q for q in todo if isinstance(q["level"], int) and q["level"] > 0
            and (q["level"] > level + COMFORT_ABOVE or q["min_level"] > level)]
    low = [q for q in todo if isinstance(q["level"], int) and 0 < q["level"] < level - COMFORT_BELOW]
    out = {"done": sum(1 for q in quests if q["id"] in done), "remaining": len(todo),
           "now": len(now), "now_direct": len(direct), "now_via_chain": len(now) - len(direct),
           "in_log": sum(1 for q in todo if q["id"] in in_log),
           "blocked_by_prereq": len(blocked), "too_high": len(high), "too_low": len(low),
           "community": sum(1 for q in now if q["origin"] in COMMUNITY_ORIGINS)}
    out["now_sample"] = [_brief(q) for q in sorted(direct, key=lambda q: (-(q["level"] or 0), q["id"]))[:SAMPLE]]
    if blocked:
        out["blocked_sample"] = [{**_brief(q), "needs": (q["group"] + q["single"])[:3]} for q in blocked[:SAMPLE]]
    return out


def return_plan(quests: list[dict], done: set, in_log: set, level: int) -> dict:
    """지금 레벨이 높아 못 하는 남은 퀘스트가 몇 레벨에 열리는가."""
    todo = [q for q in quests if q["id"] not in done and q["id"] not in in_log]
    now_ids = {q["id"] for q in reachable(todo, done, level)}
    curve, ret = {}, None
    for at in range(level + 1, level + RETURN_HORIZON + 1):
        new = [q for q in reachable(todo, done, at) if q["id"] not in now_ids]
        if at <= level + CURVE_STEPS:
            curve[str(at)] = len(new)
        if ret is None and len(new) >= RETURN_MIN:
            ret = {"level": at, "count": len(new), "sample": [_brief(q) for q in sorted(new, key=lambda q: (q["level"], q["id"]))[:SAMPLE]]}
    out = {"new_quests_by_level": curve}
    if ret:
        out["return_at_level"] = ret["level"]
        out["return_quests"] = ret["count"]
        out["return_sample"] = ret["sample"]
    else:
        out["return_at_level"] = None
        out["note"] = f"{RETURN_HORIZON}레벨 위까지 올라도 새로 열리는 퀘스트가 {RETURN_MIN}개 미만이다(돌아올 이유가 약하다)."
    return out


def _band(z: dict, level: int) -> str:
    """지역 레벨대와 내 레벨: fits(안), edge_low(지역 상한을 조금 넘음), edge_high(지역 하한에 조금 못 미침), below, above."""
    lo, hi = z.get("level_min"), z.get("level_max")
    if lo is None or hi is None:
        return "unknown"
    if lo <= level <= hi:
        return "fits"
    if hi < level:
        return "edge_low" if hi >= level - COMFORT_BELOW else "below"
    return "edge_high" if lo <= level + COMFORT_ABOVE else "above"


# ---------------------------------------------------------------- 이동 수단(데이터로 확인되는 것만)
def _transports(con: sqlite3.Connection, faction: str | None) -> list[dict]:
    if not _has(con, "map_pois"):
        return []
    rows = con.execute("SELECT ui_map_id, subkind, faction, name_en, target_map_id, source FROM map_pois "
                       "WHERE kind IN ('transport','portal') AND target_map_id IS NOT NULL").fetchall()
    out = []
    for um, sub, fac, en, tgt, src in rows:
        if faction in ("Alliance", "Horde") and fac in ("Alliance", "Horde") and fac != faction:
            continue
        out.append({"from": um, "to": tgt, "kind": sub or "portal", "name_en": en, "faction": fac, "source": src})
    return out


def _links(con: sqlite3.Connection, faction: str | None, a2z: dict) -> list[dict]:
    """travel_links(배·비행선 노선, 포털) → 지역 단위. 반대 진영 전용은 뺀다."""
    if not _has(con, "travel_links"):
        return []
    out = []
    for kind, name, fac, fa, ta, fc, tc, sec, wait, src in con.execute(
            "SELECT kind, name, faction, from_area, to_area, from_continent, to_continent, seconds, wait_period, source "
            "FROM travel_links"):
        if faction in ("Alliance", "Horde") and fac in ("Alliance", "Horde") and fac != faction:
            continue
        out.append({"kind": kind, "name": name, "faction": fac, "from": a2z.get(fa, fa), "to": a2z.get(ta, ta),
                    "from_continent": fc, "to_continent": tc, "seconds": sec, "wait_period": wait, "source": src})
    return out


def _taxi(con: sqlite3.Connection, faction: str | None, a2z: dict | None = None):
    """(지역별 노드 {zone_area_id: [node]}, 인접 {node: {node: seconds|None}}) 또는 None(표 없음).
    노드의 하위 지역은 a2z 로 지역(zone_levels)으로 올린다."""
    if not (_has(con, "taxi_nodes") and _has(con, "taxi_paths")):
        return None
    a2z = a2z or {}
    col = {"Alliance": "alliance", "Horde": "horde"}.get(faction or "")
    by_zone: dict[int, list] = {}
    usable = set()
    cols = {r[1] for r in con.execute("PRAGMA table_info(taxi_nodes)")}
    ko = "name_ko" if "name_ko" in cols else "NULL"
    for nid, name, nk, aid, a, h in con.execute(f"SELECT id, name_en, {ko}, area_id, alliance, horde FROM taxi_nodes"):
        ok = (a or h) if col is None else (a if col == "alliance" else h)
        if not ok:
            continue
        usable.add(nid)
        if aid:
            by_zone.setdefault(a2z.get(aid, aid), []).append({"id": nid, "name_en": name, "name_ko": nk})
    pcols = {r[1] for r in con.execute("PRAGMA table_info(taxi_paths)")}
    sec = "seconds" if "seconds" in pcols else "NULL"
    adj: dict[int, dict] = {}
    for f, t, s in con.execute(f"SELECT from_node, to_node, {sec} FROM taxi_paths"):
        if f in usable and t in usable:
            adj.setdefault(f, {})[t] = s
            adj.setdefault(t, {}).setdefault(f, s)
    return by_zone, adj


def _route(adj: dict, src: list, dst: list) -> tuple[int, int | None] | None:
    """가장 적은 구간 수의 비행 경로 (구간 수, 비행 시간 합 초|None: 한 구간이라도 시간이 없으면 None)."""
    s, d = {n["id"] for n in src}, {n["id"] for n in dst}
    if not s or not d:
        return None
    prev: dict = {n: None for n in s}
    frontier, hops = list(s), 0
    while frontier and hops < 12:
        hit = next((n for n in frontier if n in d), None)
        if hit is not None:
            total, cur = 0, hit
            while prev[cur] is not None:
                sec = adj.get(prev[cur], {}).get(cur)
                total = None if sec is None or total is None else total + sec
                cur = prev[cur]
            return hops, total
        nxt = []
        for n in frontier:
            for m in adj.get(n, {}):
                if m not in prev:
                    prev[m] = n
                    nxt.append(m)
        frontier, hops = nxt, hops + 1
    return None


def _hops(adj: dict, src: list, dst: list) -> int | None:
    r = _route(adj, src, dst)
    return r[0] if r else None


def _flight(taxi, za: int, zb: int) -> dict | str:
    by_zone, adj = taxi
    a, b = by_zone.get(za, []), by_zone.get(zb, [])
    if not (a and b):
        return "unknown"
    r = _route(adj, a, b)
    out = {"from": [n["name_ko"] or n["name_en"] for n in a[:2]], "to": [n["name_ko"] or n["name_en"] for n in b[:2]],
           "connected": r is not None}
    if r is not None:
        out["legs"] = r[0]
        if r[1] is not None:
            out["minutes"] = round(r[1] / 60, 1)
    return out


def travel(cur: dict, cand: dict, transports: list, taxi, links: list | None = None, names: dict | None = None) -> dict:
    t: dict = {}
    names = names or {}
    same = None
    if cur.get("continent_id") is not None and cand.get("continent_id") is not None:
        same = cur["continent_id"] == cand["continent_id"]
        t["same_continent"] = same
    boats = [x for x in transports if x["from"] == cur["ui_map_id"] and x["to"] == cand["ui_map_id"]]
    if boats:
        t["direct_transport"] = [{k: x[k] for k in ("kind", "name_en", "faction", "source")} for x in boats[:2]]
    links = links or []
    direct = [x for x in links if x["from"] == cur["area_id"] and x["to"] == cand["area_id"]]
    if direct:
        t["direct_link"] = [{k: x[k] for k in ("kind", "name", "faction", "seconds") if x.get(k) is not None} for x in direct[:2]]
    if taxi is not None:
        t["flight"] = _flight(taxi, cur["area_id"], cand["area_id"]) if same is not False else "other_continent"
    via = []
    if same is False and not direct:     # 대륙을 넘는 이동: 노선·포털 근거가 있을 때만
        for x in links:
            if x["from_continent"] == cur["continent_id"] and x["to_continent"] == cand["continent_id"]:
                v = {"kind": x["kind"], "name": x["name"], "from_zone": names.get(x["from"], x["from"]),
                     "to_zone": names.get(x["to"], x["to"])}
                if x.get("seconds"):
                    v["ride_minutes"] = round(x["seconds"] / 60, 1)
                if taxi is not None:
                    v["flight_to_dock"] = _flight(taxi, cur["area_id"], x["from"]) if x["from"] != cur["area_id"] else "here"
                    v["flight_from_dock"] = _flight(taxi, x["to"], cand["area_id"]) if x["to"] != cand["area_id"] else "here"
                via.append(v)
        if via:
            t["cross_continent"] = via[:2]
    ok_flight = isinstance(t.get("flight"), dict) and t["flight"]["connected"]
    if not boats and not direct and not ok_flight and not via:
        t["travel"] = "unknown"           # 데이터로 확인되는 수단이 없다(걸어서 갈 수 있는지도 모른다)
    return t


# ---------------------------------------------------------------- 진입점
def plan(con: sqlite3.Connection, *, level: int, zone_area_id: int, faction: str | None, eligible,
         done: set, in_log: set | None = None, progress_known: bool = True) -> dict:
    """동선 근거. zone_area_id 는 현재 지역(하위 지역이면 상위 zone 으로 올린다). eligible(row) 는 진영·종족·직업 필터."""
    in_log = set(in_log or ())
    zones = load_zones(con)
    if not zones:
        return {"error": "지역 레벨대 표(zone_levels)가 없어 동선을 계산할 수 없다."}
    a2z = area_to_zone(con, zones)
    cur_id = a2z.get(zone_area_id)
    by_zone, skipped = load_quests(con, a2z, eligible)
    gaps = [XP_GAP, FLAG_GAP, ADJ_GAP]
    if not progress_known:
        gaps.insert(0, "플레이어 완료 퀘스트 목록이 없어 모든 퀘스트를 미완료로 셌다(소진 판정과 돌아올 레벨이 부정확하다).")
    res: dict = {"kind": "level_route", "player_level": level, "faction": faction,
                 "criteria": {"comfortable": f"퀘스트 레벨 {level - COMFORT_BELOW}~{level + COMFORT_ABOVE}, 최소 레벨 <= {level}",
                              "exhausted": f"현재 지역의 지금 할 수 있는 퀘스트 {EXHAUSTED_MAX}개 이하",
                              "return": f"지금 못 하는 남은 퀘스트가 {RETURN_MIN}개 이상 열리는 가장 낮은 레벨",
                              "band": "지역 레벨대(zone_levels) 대비: fits 안, edge_low 상한을 조금 넘음(지역이 낮은 편), "
                                      "edge_high 하한에 조금 못 미침(지역이 높은 편). 동떨어진 지역은 excluded_zones"}}
    transports = _transports(con, faction)
    taxi = _taxi(con, faction, a2z)
    links = _links(con, faction, a2z)
    zone_names = {aid: z["name_ko"] or z["name_en"] for aid, z in zones.items()}
    if taxi is None:
        gaps.append("비행 경로 표(taxi_nodes, taxi_paths)가 이 DB 에 없다. 비행 경로는 모른다(build 의 이동망 단계).")
    else:
        gaps.append("비행 노드 조건(ConditionID)과 비행 지점 발견 여부는 반영하지 않았다.")
    if cur_id is not None:
        cz = zones[cur_id]
        qs = by_zone.get(cur_id, [])
        cur = {"area_id": cur_id, "name_ko": cz["name_ko"], "name_en": cz["name_en"], "ui_map_id": cz["ui_map_id"],
               "zone_level": {"min": cz["level_min"], "max": cz["level_max"]}, "band": _band(cz, level),
               **zone_summary(qs, done, in_log, level)}
        cur["exhausted"] = cur["now"] <= EXHAUSTED_MAX
        cur.update(return_plan(qs, done, in_log, level))
        res["current_zone"] = cur
        here = [x for x in transports if x["from"] == cz["ui_map_id"]]
        if here:
            names = {r[0]: r[1] or r[2] for r in con.execute("SELECT id, name_ko, name_en FROM areas WHERE kind='uimap'")}
            res["transports_from_current"] = [{"kind": x["kind"], "to": names.get(x["to"]) or x["to"], "name_en": x["name_en"],
                                               "faction": x["faction"], "source": x["source"]} for x in here[:6]]
    else:
        cz = None
        res["current_zone"] = None
        gaps.append("현재 지역이 지역 레벨대 표의 지역(또는 그 하위 지역)이 아니어서 현재 지역 소진 여부를 계산하지 못했다.")
    cands, excluded = [], {"opposite_faction": [], "above_level": [], "below_level": [], "no_quests_now": []}
    for aid, z in zones.items():
        if aid == cur_id:
            continue
        nm = z["name_ko"] or z["name_en"]
        if faction in ("Alliance", "Horde") and z["faction"] in ("Alliance", "Horde") and z["faction"] != faction:
            excluded["opposite_faction"].append(nm)
            continue
        band = _band(z, level)
        if band in ("above", "below"):           # 지역 레벨대가 내 레벨과 동떨어짐: 남은 퀘스트가 몇 개 있어도 후보로 내지 않는다
            excluded["above_level" if band == "above" else "below_level"].append(nm)
            continue
        s = zone_summary(by_zone.get(aid, []), done, in_log, level)
        if s["now"] == 0:
            excluded["no_quests_now"].append(nm)
            continue
        c = {"name_ko": z["name_ko"], "name_en": z["name_en"], "ui_map_id": z["ui_map_id"],
             "zone_level": {"min": z["level_min"], "max": z["level_max"]}, "band": band,
             "now": s["now"], "now_direct": s["now_direct"], "blocked_by_prereq": s["blocked_by_prereq"],
             "community": s["community"], "now_sample": s["now_sample"], "xp": None}
        if len({(x["min"], x["max"]) for x in z["level_sources"]}) > 1:
            c["zone_level_sources"] = z["level_sources"]
        if cz is not None:
            c["travel"] = travel({**cz, "area_id": cur_id}, {**z, "area_id": aid}, transports, taxi, links, zone_names)
        cands.append(c)
    cands.sort(key=lambda c: (c["band"] != "fits", -c["now"], abs(((c["zone_level"]["min"] or 0) + (c["zone_level"]["max"] or 0)) / 2 - level),
                              c["ui_map_id"] or 0))
    res["candidates"] = cands[:MAX_CANDIDATES]
    res["candidates_total"] = len(cands)
    res["excluded_zones"] = {k: v for k, v in excluded.items() if v}
    res["filtered_quests"] = skipped
    res["data_gaps"] = gaps
    res["explain"] = explain(res)
    return res


def explain(res: dict) -> str:
    lv = res["player_level"]
    parts = []
    cur = res.get("current_zone")
    if cur:
        nm = cur["name_ko"] or cur["name_en"]
        parts.append(f"{nm}: {lv}레벨에 지금 할 수 있는 퀘스트 {cur['now']}개"
                     + ("(소진)" if cur["exhausted"] else "") + f", 레벨이 높아 못 하는 퀘스트 {cur['too_high']}개.")
        if cur.get("return_at_level"):
            parts.append(f"{cur['return_at_level']}레벨이 되면 {nm}의 남은 퀘스트 {cur['return_quests']}개가 할 수 있는 범위에 든다.")
    cs = res.get("candidates") or []
    if cs:
        parts.append("지금 퀘스트가 많은 다른 지역: " + ", ".join(f"{c['name_ko'] or c['name_en']}({c['now']}개)" for c in cs[:3]) + ".")
    parts.append("경험치 수치는 이 응답에 없다(지역 경험치 합계는 local_zone_xp).")
    return " ".join(parts)
