"""참조 엔티티 수집과 답의 참조 토큰 정리(하네스 쪽): 도구 결과(wowdb, wowlocal, 게임 호출, 저장된 퀘스트 핀)에서 기술·아이템·퀘스트·NPC 를
모으고, 답의 `{q:ID}` 같은 토큰을 화면용 refs 로 바꾼다. 실행기는 모른다.
`claude_runner` 가 이름을 다시 내보내므로 기존 import 경로는 그대로다.
"""
from __future__ import annotations

import json
import re

try:
    from lines_clean import dedupe_refs, is_empty_item
    from answer_clean import _num, clamp_lines, clean_name, clean_text
    from prompts import GAME_NAME
except ImportError:  # pragma: no cover
    from .lines_clean import dedupe_refs, is_empty_item
    from .answer_clean import _num, clamp_lines, clean_name, clean_text
    from .prompts import GAME_NAME

REFS_LIMIT = 16   # 애드온 A.REF_MAX(dev/WowfAsk/Chat/Refs.lua)와 같다
try:  # wowlocal 결과 수집기·refs 상한 처리(autolink.py). 없으면 수집하지 않는다
    from autolink import harvest_local as _harvest_local, fit_refs
except ImportError:  # pragma: no cover
    def _harvest_local(body, store):
        return None

    def fit_refs(lines, order, ents, limit):
        return lines, order

TOKEN_RE = re.compile(r"\{([siqgm]):([^{}|\n]{1,60})\}")  # m = 지도 지점 {m:이름@x,y} (서비스 autolink 가 refs 생성)
_ICON_RE = re.compile(r"/icons/(\d+)-")


_ICON_PATH_RE = re.compile(r"^/assets/forever/icons/\d+-[0-9a-f]{6,16}\.webp$")


def icon_path(path):
    """대시보드 아이콘 프록시가 허용하는 경로만 돌려준다."""
    return path if isinstance(path, str) and _ICON_PATH_RE.match(path) else None


def _icon_id(path):
    m = _ICON_RE.search(path or "") if isinstance(path, str) else None
    return int(m.group(1)) if m else None


_WOWDB_PATH_RE = re.compile(r"^/(ko/)?forever/[^\s<>\"']{1,200}$")


def wowdb_path(path):
    """대시보드의 wowdb 링크로 허용하는 경로만 돌려준다."""
    return path if isinstance(path, str) and _WOWDB_PATH_RE.match(path) else None


def _ent(k, ident, name, lv=None, ic=None, **extra):
    e = {"k": k, "id": ident, "n": clean_name(name or "", 60)}
    if lv is not None:
        e["lv"] = lv
    if ic is not None:
        e["ic"] = ic
    e.update({a: b for a, b in extra.items() if b is not None})
    return e


def harvest_entities(text, store: dict) -> None:
    """wowdb MCP 도구 결과(JSON 문자열)에서 ID가 있는 기술/아이템/퀘스트를 모아 store 에 넣는다."""
    try:
        o = json.loads(text)
    except (TypeError, ValueError):
        return
    if not isinstance(o, dict):
        return
    data, kind = o.get("data"), o.get("kind")
    hp = wowdb_path(o.get("path"))
    if isinstance(data, list):  # 퀘스트 등은 레코드 1개짜리 배열로 온다
        data = next((x for x in data if isinstance(x, dict)), None)
    if not isinstance(data, dict):
        return
    name = o.get("name") or data.get("name") or ""
    if kind == "quest":
        qid = _num(data.get("id"), 1, 10_000_000, cast=int)
        if qid is not None:
            ent = _ent("q", qid, name, _num(data.get("level"), 0, 100, cast=int),
                       _icon_id(data.get("icon")), min=_num(data.get("minimumLevel"), 0, 100, cast=int),
                       ip=icon_path(data.get("icon")), hp=hp)
            prev = store.get(f"q:{qid}") or {}
            ent.update({f: prev[f] for f in GAME_LOC_FIELDS if f in prev})  # 게임 좌표는 wowdb 레코드가 덮지 않는다
            store[f"q:{qid}"] = ent
    elif kind == "giver":
        nid = _num(data.get("id"), 1, 10_000_000, cast=int)
        loc = next((x for x in (data.get("locations") or []) if isinstance(x, dict)), None)
        if nid is not None:
            ex = {}
            if loc:
                m = _num(loc.get("uiMapId"), 1, 100000, cast=int)
                co = loc.get("coordinates")
                if m is not None and isinstance(co, (list, tuple)) and len(co) >= 2:
                    x, y = _num(co[0], 0, 100), _num(co[1], 0, 100)
                    if x is not None and y is not None:
                        ex.update(map=m, x=round(x, 1), y=round(y, 1))
                zn = clean_name(loc.get("zoneName") or "", 40)
                if zn:
                    ex["zone"] = zn
            store[f"g:{nid}"] = _ent("g", nid, name, None, None, hp=hp, **ex)
    elif kind == "item":
        iid = _num(data.get("id"), 1, 10_000_000, cast=int)
        if iid is not None:
            store[f"i:{iid}"] = _ent("i", iid, name, _num(data.get("itemLevel"), 0, 1000, cast=int),
                                      _icon_id(data.get("icon")), ip=icon_path(data.get("icon")), hp=hp)
    elif kind == "ability":
        for r in (data.get("ranks") or [])[:30]:
            if not isinstance(r, dict):
                continue
            sid = _num(r.get("spell"), 1, 10_000_000, cast=int)
            if sid is not None:
                store[f"s:{sid}"] = _ent("s", sid, name, _num(r.get("level"), 0, 100, cast=int),
                                          _icon_id(data.get("icon")), rk=_num(r.get("rank"), 0, 100, cast=int),
                                          ip=icon_path(data.get("icon")), hp=hp)


GAME_LOC_FIELDS = ("map", "x", "y", "loc")
GAME_RESULT_TOOLS = (f"mcp__{GAME_NAME}__wow_call", f"mcp__{GAME_NAME}__wow_batch")


def game_coord(v):
    """게임 API 좌표 → refs 좌표(0~100, 소수 한 자리). C_QuestLog.GetNextWaypoint / QuestPOIMapInfo 의 x, y 는
    UiMapPoint 관례대로 0~1 비율이므로 100을 곱한다. 이미 1 초과 100 이하면(다른 경로의 백분율) 그대로 쓴다."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    if 0 <= v <= 1:
        return round(v * 100, 1)
    if 1 < v <= 100:
        return round(float(v), 1)
    return None


def _game_point(mp, x, y):
    m = _num(mp, 1, 100000, cast=int)
    gx, gy = game_coord(x), game_coord(y)
    if m is None or gx is None or gy is None or (gx == 0 and gy == 0):  # 0,0 은 '위치 없음'
        return None
    return {"map": m, "x": gx, "y": gy}


def _put_game_loc(store: dict, qid, point: dict, prio: int) -> None:
    """q:<id> 엔티티에 게임 좌표를 병합. 우선순위: 지도 핀(quest_pois, GetQuestsOnMap: 2) > GetNextWaypoint(1) >
    GetNextWaypointForMap(0). 빌드 71139 에서 GetNextWaypoint* 는 값이 없고 GetQuestsOnMap 은 값을 준다 [관찰]."""
    qid = _num(qid, 1, 10_000_000, cast=int)
    if qid is None or not point:
        return
    key = f"q:{qid}"
    e = store.get(key)
    if e is None:
        e = store[key] = _ent("q", qid, "")
    if e.get("loc") == "game" and e.get("_lp", -1) > prio:
        return
    e.update(point, loc="game", _lp=prio)


def harvest_game(text, store: dict) -> None:
    """wowgame 도구 결과(wow_batch {"results": [...]} 또는 wow_call 단일 항목)에서 퀘스트 목표 좌표를 모은다.
    항목은 {"api", "args", "ok", "data"}이고 data 는 애드온이 반환값 목록을 JSON 배열로 직렬화한 것(Query/Rpc.lua, nil → null)."""
    try:
        o = json.loads(text)
    except (TypeError, ValueError):
        return
    if not isinstance(o, dict):
        return
    items = o.get("results") if isinstance(o.get("results"), list) else [o]
    for r in items[:24]:
        if not isinstance(r, dict) or not r.get("ok") or r.get("trunc"):
            continue
        api, args, data = r.get("api"), r.get("args"), r.get("data")
        if not isinstance(args, list):
            continue
        vals = data if isinstance(data, list) else [data]
        if api == "C_QuestLog.GetNextWaypoint" and args:
            if len(vals) == 1 and isinstance(vals[0], dict):
                d = vals[0]
                pt = _game_point(d.get("mapID"), d.get("x"), d.get("y"))
            else:
                pt = _game_point(*(list(vals[:3]) + [None] * (3 - len(vals[:3]))))
            _put_game_loc(store, args[0], pt, 1)
        elif api == "C_QuestLog.GetNextWaypointForMap" and len(args) >= 2:
            pt = _game_point(args[1], vals[0] if vals else None, vals[1] if len(vals) > 1 else None)
            _put_game_loc(store, args[0], pt, 0)
        elif api == "C_QuestLog.GetQuestsOnMap" and args:
            pois = vals[0] if vals and isinstance(vals[0], list) else vals
            for p in pois[:100] if isinstance(pois, list) else []:
                if isinstance(p, dict):
                    pt = _game_point(p.get("mapID") or args[0], p.get("x"), p.get("y"))
                    _put_game_loc(store, p.get("questID"), pt, 2)


def harvest_state_pois(text, store: dict) -> None:
    """player_state(category="quest_pois") 결과(애드온이 GetQuestsOnMap 지도 순회로 저장한 핀, x·y 는 이미 0~100)를
    q:<id> 엔티티의 게임 좌표로 넣는다(지도 핀 우선순위 2)."""
    try:
        o = json.loads(text)
    except (TypeError, ValueError):
        return
    if not isinstance(o, dict) or o.get("category") != "quest_pois":
        return
    for r in (o.get("data") or [])[:100]:
        if not isinstance(r, dict):
            continue
        m = _num(r.get("mapID"), 1, 100000, cast=int)
        x, y = _num(r.get("x"), 0, 100), _num(r.get("y"), 0, 100)
        if m is None or x is None or y is None or (x == 0 and y == 0):
            continue
        _put_game_loc(store, r.get("questID"), {"map": m, "x": round(x, 1), "y": round(y, 1)}, 2)


def harvest_result(name, body, store: dict) -> None:
    """도구 결과 한 건(도구 이름, 본문)에서 참조 엔티티를 store 에 모은다. 러너(최종 답)와 서비스의 줄 먼저 쓰기(on_lines)가
    같은 규칙을 쓴다: 두 경로의 엔티티가 달라 먼저 쓴 답의 참조 토큰만 지워지는 일이 없도록."""
    name = str(name or "")
    if name in GAME_RESULT_TOOLS:
        harvest_game(body, store)
    elif name.endswith("__player_state"):
        harvest_state_pois(body, store)
    else:
        harvest_entities(body, store)
        _harvest_local(body, store)  # wowlocal(QuestieDB) 결과: 한글 이름·좌표 (autolink.py)


def _map_strings(rep: dict, fn) -> dict:
    out = dict(rep)
    for k in ("title", "headline"):
        if isinstance(out.get(k), str):
            out[k] = fn(out[k])
    if out.get("sections"):
        out["sections"] = [{"heading": fn(x["heading"]), "items": [fn(i) for i in x["items"]]} for x in out["sections"]]
    if out.get("table"):
        t = out["table"]
        out["table"] = {"title": fn(t.get("title", "")), "columns": [fn(c) for c in t["columns"]],
                        "rows": [[fn(c) for c in r] for r in t["rows"]]}
    if out.get("caveats"):
        out["caveats"] = [fn(c) for c in out["caveats"]]
    return out


def pick_rank(ents: list, level: int | None):
    """같은 이름의 후보 중 하나를 고른다. 기술은 랭크가 여럿이므로 질의 레벨 이하에서 lv 가 가장 높은 랭크,
    아직 하나도 못 배웠으면(모두 레벨 초과) 가장 낮은 랭크(= 새로 배우는 기술)를 쓴다. 아이템과 퀘스트는 첫 항목."""
    if not ents:
        return None
    if ents[0].get("k") != "s" or len(ents) == 1:
        return dict(ents[0])
    with_lv = [e for e in ents if isinstance(e.get("lv"), int)]
    if level is not None:
        ok = [e for e in with_lv if e["lv"] <= level]
        if ok:
            return dict(max(ok, key=lambda e: e["lv"]))
    pool = with_lv or ents
    return dict(min(pool, key=lambda e: e.get("lv", 0)))


def collect_name_tokens(res: dict) -> list[tuple[str, str]]:
    """결과의 lines/report 에서 이름으로 쓴 토큰을 (종류, 이름) 목록으로 모은다(숫자 ID 토큰은 제외). 백엔드가 병렬로 해석할 때 쓴다."""
    texts = list(res.get("lines") or [])
    if res.get("report"):
        _map_strings(res["report"], lambda t: texts.append(t) or t)
    out = []
    for t in texts:
        for m in TOKEN_RE.finditer(t):
            val = m.group(2).strip()
            if m.group(1) != "m" and not val.isdigit() and (m.group(1), val) not in out:
                out.append((m.group(1), val))
    return out


_DROP = "\ue000"      # finalize_refs 가 지운 숫자 토큰 자리 표시(정리 뒤 모두 사라진다)
_SEP = r"[,，、·]"
_B_OPEN, _B_CLOSE = r"[(\[（]", r"[)\]）]"
_P_AFTER = r"(?=[.,!?。，])"
_DROP_RULES = [
    (_DROP + r"(?:[ \t]*" + _SEP + r"[ \t]*" + _DROP + r")+", _DROP),                        # 이어진 지운 자리를 하나로
    (r"[ \t]*" + _B_OPEN + r"[ \t]*" + _DROP + r"[ \t]*(?:" + _SEP + r"[ \t]*)?" + _B_CLOSE + r"[ \t]*" + _P_AFTER, ""),   # 빈 괄호와 구두점 앞 공백
    (r"[ \t]*" + _B_OPEN + r"[ \t]*" + _DROP + r"[ \t]*(?:" + _SEP + r"[ \t]*)?" + _B_CLOSE, ""),
    (r"(" + _B_OPEN + r")[ \t]*" + _DROP + r"[ \t]*(?:" + _SEP + r"[ \t]*)?", r"\1"),         # ( X, 가) -> (가)
    (r"[ \t]*(?:" + _SEP + r"[ \t]*)?" + _DROP + r"[ \t]*(" + _B_CLOSE + r")", r"\1"),        # (가, X) -> (가)
    (r"(" + _SEP + r")[ \t]*" + _DROP + r"[ \t]*" + _SEP + r"[ \t]*", r"\1 "),                # 가, X, 나 -> 가, 나
    (r"[ \t]*" + _SEP + r"[ \t]*" + _DROP + r"(?=[ \t]*[.!?。])", ""),                        # 가, X. -> 가. (줄 끝 쉼표는 그대로)
    (r"(^|[:：])[ \t]*" + _DROP + r"[ \t]*" + _SEP + r"[ \t]*", r"\1 "),                      # 재료: X, 천 -> 재료: 천
    (r"[ \t]*" + _DROP + r"[ \t]*" + _P_AFTER, ""),
    (r"[ \t]*" + _DROP, ""),
]


def _tidy_drops(t: str) -> str:
    """지운 숫자 토큰 자리(_DROP) 주변의 빈 괄호·떠도는 쉼표/가운뎃점/공백만 정리하고 표시를 없앤다. 다른 부분은 건드리지 않는다."""
    if _DROP not in t:
        return t
    for pat, rep in _DROP_RULES:
        t = re.sub(pat, rep, t)
    return t.replace(_DROP, "").strip()


def finalize_refs(res: dict, meta: dict | None = None, ko: dict | None = None, resolver=None,
                  level: int | None = None) -> dict:
    """모델이 쓴 참조 토큰을 확정한다.
    - {k:숫자}: wowdb 도구 결과나 플레이어 퀘스트 로그에서 확인된 ID만 인정하고 아니면 지운다.
    - {k:영어 이름}: 확인된 엔티티의 이름과 일치하면 그 ID로, 아니면 resolver(kind, name)로 wowdb 에서 ID를 확정한다.
      해석하지 못하면 이름 글자만 남긴다(문장이 깨지지 않게 하는 마지막 폴백).
    res["refs"]: 게임으로 보낼 참조(최대 8, lines 에 나온 순서). res["entities_used"]: 대시보드용(lines+report 전체).
    ko: {"s:116": "서리 화살"} 같은 한글 이름 사전(게임 클라이언트에서 배운 값)."""
    ents = {k: {a: b for a, b in v.items() if a not in ("_lp", "_rc")} for k, v in (res.get("entities") or {}).items()}
    for qq in (meta or {}).get("quests") or []:
        if qq.get("id"):
            e = ents.setdefault(f"q:{qq['id']}", _ent("q", qq["id"], qq.get("title", ""), qq.get("lv")))
            if not e.get("n") and qq.get("title"):  # 게임 좌표만 먼저 모인 항목(이름 없음)
                e["n"] = clean_name(qq["title"], 60)
            if e.get("lv") is None and qq.get("lv") is not None:
                e["lv"] = qq["lv"]
            if qq.get("title"):
                e["ko"] = qq["title"]
    by_name, by_ko = {}, {}
    for k, e in ents.items():
        if e.get("n"):
            by_name.setdefault((e["k"], e["n"].lower()), []).append(k)
        if e.get("ko"):                          # 모델이 한글 이름 토큰을 쓸 수 있다
            by_ko.setdefault((e["k"], e["ko"].lower()), []).append(k)
    used_lines, used_all = [], []

    def make_sub(target):
        def sub(m):
            kind, val = m.group(1), m.group(2).strip()
            if kind == "m":  # 지도 지점은 해석 없이 통과(refs 는 서비스 autolink 가 만든다)
                return m.group(0)
            key = None
            if val.isdigit():
                key = f"{kind}:{int(val)}"
                if key not in ents:
                    return _DROP          # 지운 자리는 _tidy_drops 가 주변만 정리한다
            else:
                cand_keys = by_name.get((kind, val.lower())) or []
                if not cand_keys:
                    ko_keys = by_ko.get((kind, val.lower())) or []
                    if len(ko_keys) == 1:        # 같은 한글 이름이 둘 이상이면 어느 것인지 모른다: 평문 폴백(또는 원격 해석)
                        cand_keys = ko_keys
                if cand_keys:
                    ent = pick_rank([ents[x] for x in cand_keys], level)
                    key = f"{ent['k']}:{ent['id']}"
                if key is None and resolver is not None:
                    try:
                        ent = resolver(kind, val)
                    except Exception:
                        ent = None
                    if isinstance(ent, dict) and ent.get("k") == kind and ent.get("id"):
                        key = f"{kind}:{int(ent['id'])}"
                        ents.setdefault(key, {a: b for a, b in ent.items()})
                        by_name[(kind, val.lower())] = [key]
                if key is None:
                    return clean_name(val, 60)
            if key not in target:
                target.append(key)
            if key not in used_all:
                used_all.append(key)
            return "{" + key + "}"
        return sub

    lines = []
    for ln in res.get("lines") or []:
        t = dedupe_refs(re.sub(r"[ \t]{2,}", " ", _tidy_drops(TOKEN_RE.sub(make_sub(used_lines), ln))).strip())   # 이름 토큰이 같은 ID 로 풀려 생긴 중복도 정리
        if t and not is_empty_item(t):      # 토큰이 지워져 표지만 남은 항목('· ')은 버린다
            lines.append(t)
    for key, name in (ko or {}).items():
        if key in ents and isinstance(name, str) and name:
            ents[key]["ko"] = clean_name(name, 60)
    if len(used_lines) > REFS_LIMIT:     # 애드온은 refs 를 REFS_LIMIT 개까지만 받는다: 넘친 토큰은 refs 없는 토큰이 아니라 평문 이름으로
        lines, used_lines = fit_refs(lines, used_lines, ents, REFS_LIMIT)
    res["lines"] = lines
    if res.get("report"):
        def rep_fn(text):
            return re.sub(r"[ \t]{2,}", " ", _tidy_drops(TOKEN_RE.sub(make_sub([]), text))).strip()
        res["report"] = _map_strings(res["report"], rep_fn)
    res["refs"] = [{a: b for a, b in ents[k].items() if a not in ("ip", "hp")} for k in used_lines[:REFS_LIMIT]]
    res["entities_used"] = {k: ents[k] for k in used_all[:24]}
    res.pop("entities", None)
    return res
