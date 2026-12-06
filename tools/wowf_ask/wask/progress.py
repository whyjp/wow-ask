"""계약 22.2: 깊은 답 진행 단계와 확인된 사실 (표준 라이브러리만).

- StageTracker: claude_runner.normalize_events 결과(+러너의 내부 이벤트 tool_body)로 현재 단계를 갱신한다.
- facts_from_tool_result(tool_name, body_text, ctx): 도구 결과 템플릿만으로 사실 줄을 만든다(모델 문장 금지).
  Fact = {"text", "kind", "src"[, "ref"]}. ctx = {"faction", "race", "class", "quests"?}.
- FactBook(ctx): 사실을 누적한다. 한 번 나온 사실은 유지하고 중복은 뺀다. 최대 6개, 각 160자. refs()는 factrefs(최대 16).
- Progress(ctx): 위 둘을 묶는다. on_event(ev)는 단계나 사실이 바뀌면 True.

러너(claude_runner.ask_stream)는 정규화한 tool_result 이벤트에 "name"(도구 이름)과 "body"(결과 본문)를 붙여 on_event 로 넘긴다
({"type": "tool_result", "id", "ok", "bytes", "name", "body"}). "tool_body" 타입도 받는다.
라벨에는 질문 원문이나 개인 정보를 넣지 않는다: 도구 종류와 도구 인자 `name`(지명/퀘스트/NPC 이름)만.
"""
from __future__ import annotations

import json
import re
import time

MAX_FACTS = 6
MAX_FACT_CHARS = 160
MAX_LABEL = 60
MAX_STEPS = 6
MAX_REFS = 16
FACTION_KO = {"Alliance": "얼라이언스", "Horde": "호드", "contested": "분쟁"}
PLACE_FLAG_KO = {"flight_master": "비행 조련사", "innkeeper": "여관주인", "vendor": "상인", "trainer": "기술 전문가",
                 "banker": "은행원", "auctioneer": "경매인", "stable_master": "야수 관리인", "repair": "수리",
                 "mailbox": "우체통"}
_NAME_OK = re.compile(r"[^\w\s'’\-·.:()가-힣]", re.UNICODE)


def _clean(s, n: int) -> str:
    s = re.sub(r"[\x00-\x1f\x7f|<>{}]", " ", str(s or ""))
    s = _NAME_OK.sub(" ", s)
    return re.sub(r"\s+", " ", s).strip()[:n]


def _cut(s: str, n: int) -> str:
    return s if len(s) <= n else s[: n - 1] + "…"


# ---------------------------------------------------------------- 단계
def _stage_of(name: str) -> tuple[str, str]:
    if name.startswith("prefetch."):   # 계약 23: 모델을 띄우기 전 서버가 미리 조회한 결과
        return "lookup", "미리 확인"
    if name == "StructuredOutput":
        return "compose", "답변을 정리하는 중"
    if name.endswith("__wowf_io_lookup"):   # wowlocal 안의 외부 사이트 조회
        return "web", "wowf.io 확인"
    if name.startswith("mcp__wowlocal__"):
        return "lookup", "로컬 DB 조회"
    if name.startswith("wowdb.") or name.startswith("mcp__wowdb__"):
        return "lookup", "wowdb에서 확인"
    if name == "WebSearch":
        return "web", "웹에서 검색"
    if name == "WebFetch":
        return "web", "웹 페이지 확인"
    if name.startswith("mcp__wowgame__"):
        return "game", "게임에서 직접 확인"
    if name.startswith("mcp__wowfstate__"):
        return "state", "저장된 내 정보 확인"
    if name.startswith("mcp__wowwiki__"):
        return "wiki", "위키 확인"
    return "lookup", "자료 확인"


def _target(name: str, raw_input) -> str:
    """도구 인자 중 `name`(로컬 DB 도구) 만 대상 이름으로 쓴다. 검색어(query)는 질문 원문일 수 있어 쓰지 않는다."""
    if not name.startswith("mcp__wowlocal__"):
        return ""
    try:
        d = json.loads(raw_input) if isinstance(raw_input, str) else raw_input
    except ValueError:
        return ""
    v = d.get("name") if isinstance(d, dict) else None
    return _clean(v, 24) if isinstance(v, str) else ""


class StageTracker:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.t0 = clock()
        self.stage, self.label, self.n = "plan", "질문 분석", 0
        self.steps: list = []
        self._names: dict = {}
        self.inflight: set = set()       # 결과가 아직 안 온 도구 호출 id (사전 조회는 모델 밖이라 뺀다)
        # 단계 전환 기록(정확한 시각). 화면의 진행 기록이 쓴다: 쓰는 시점이 아니라 전환이 일어난 시점이다.
        self.history: list = [{"stage": "plan", "label": "질문 분석", "ms": 0}]

    def _move(self, stage: str, label: str) -> bool:
        label = _cut(label, MAX_LABEL)
        if (stage, label) == (self.stage, self.label):
            return False
        if self.label and (not self.steps or self.steps[-1] != self.label):
            self.steps.append(self.label)
            self.steps = self.steps[-MAX_STEPS:]
        self.stage, self.label = stage, label
        self.history.append({"stage": stage, "label": label, "ms": int(round((self.clock() - self.t0) * 1000))})
        if len(self.history) > 80:
            del self.history[1:20]
        return True

    def tool_name(self, tool_use_id) -> str:
        return self._names.get(str(tool_use_id), "")

    def on_event(self, ev: dict) -> bool:
        t = ev.get("type") if isinstance(ev, dict) else None
        if t == "tool_result":
            # 모든 도구 결과가 돌아온 뒤 다음 도구 호출이나 답 작성이 시작되기 전까지는 모델이 확인한 자료로 추론하는 시간이다.
            # 이 시간을 직전 도구 단계에 합치면 도구가 15초 걸린 것처럼 보인다(2026-12-03 보고).
            tid = str(ev.get("id"))
            name = self._names.get(tid, "")
            self.inflight.discard(tid)
            if not name.startswith("prefetch.") and not self.inflight and self.stage != "compose":
                return self._move("think", "확인한 자료로 추론·답 작성")
            return False
        if t == "tool_use":
            name = str(ev.get("name") or "")
            if ev.get("id") is not None:
                self._names[str(ev["id"])] = name
                if not name.startswith("prefetch.") and name != "StructuredOutput":
                    self.inflight.add(str(ev["id"]))
            stage, label = _stage_of(name)
            if name != "StructuredOutput":
                self.n += 1
                tgt = "" if name.startswith("prefetch.") else _target(name, ev.get("input"))
                if tgt:
                    label = f"로컬 DB에서 {tgt} 확인"
            return self._move(stage, label)
        if t == "result":
            return self._move("compose", "답변을 정리하는 중")
        return False

    def snapshot(self) -> dict:
        return {"stage": self.stage, "label": self.label, "n": self.n,
                "ms": int((self.clock() - self.t0) * 1000), "steps": list(self.steps)}


# ---------------------------------------------------------------- 사실 템플릿
def _fact(text: str, kind: str, src: str, ref: dict | None = None) -> dict:
    f = {"text": _cut(re.sub(r"\s+", " ", text).strip(), MAX_FACT_CHARS), "kind": kind, "src": src}
    if ref:
        f["ref"] = ref
    return f


def _nm(d: dict) -> str:
    return _clean(d.get("name_ko") or d.get("name_en") or "", 40)


def _blocked(d: dict, ctx: dict) -> bool:
    """로컬 DB 가 붙인 표기로 진영/종족 필터. 서버 필터가 없을 때도 ctx 진영과 다르면 뺀다."""
    if d.get("opposite_faction") or d.get("opposite_race") or d.get("race_ok") is False:
        return True
    f, me = d.get("faction"), (ctx or {}).get("faction")
    return bool(f in ("Alliance", "Horde") and me in ("Alliance", "Horde") and f != me)


def _xy(loc: dict):
    try:
        return int(loc["ui_map_id"]), round(float(loc["x"]), 1), round(float(loc["y"]), 1)
    except (KeyError, TypeError, ValueError):
        return None


def _place(o: dict, ctx: dict) -> list:
    name = _nm(o)
    if not name:
        return []
    parent = _nm((o.get("parents") or [{}])[0]) if o.get("parents") else ""
    fac = FACTION_KO.get(o.get("faction"))   # unknown 은 진영을 말하지 않는다
    where = f"{parent}의 " if parent else ""
    head = f"{name}: {where}{fac + ' ' if fac else ''}지역" if (parent or fac) else ""
    fac_items = o.get("facilities") or {}
    kinds = [PLACE_FLAG_KO[k] for k in fac_items if k in PLACE_FLAG_KO]
    out = []
    if head:
        if kinds:
            head += f", 시설 {', '.join(kinds[:4])}{' 등' if len(kinds) > 4 else ''}"
        ref = None
        ca = o.get("coords_approx") or {}
        pt = _xy(ca) if ca else None
        if pt:
            ref = {"k": "m", "n": name, "ko": name, "map": pt[0], "x": pt[1], "y": pt[2]}
        out.append(_fact(head + " (자료: 로컬 DB)", "place", "local", ref))
    return out


def _npc(o: dict, ctx: dict) -> list:
    if _blocked(o, ctx) or not isinstance(o.get("id"), int):
        return []
    name = _nm(o)
    locs = [x for x in (o.get("locations") or []) if isinstance(x, dict) and "status" not in x]
    pt = _xy(locs[0]) if locs else None
    if not name or not pt:
        return []
    ref = {"k": "g", "id": o["id"], "n": name, "map": pt[0], "x": pt[1], "y": pt[2]}
    return [_fact(f"{name}: 지도 ID {pt[0]} ({pt[1]}, {pt[2]}) (자료: 로컬 DB)", "npc", "local", ref)]


def _quest(o: dict, ctx: dict) -> list:
    if _blocked(o, ctx) or not isinstance(o.get("id"), int):
        return []
    name = _nm(o)
    if not name:
        return []
    bits = []
    if isinstance(o.get("level"), int) and o["level"] > 0:
        bits.append(f"레벨 {o['level']}")
    st = [s for s in (o.get("starters") or []) if isinstance(s, dict) and s.get("kind") == "npc" and not _blocked(s, ctx)]
    if st and _nm(st[0]):
        bits.append(f"시작 {_nm(st[0])}")
    return [_fact(f"{name}: {', '.join(bits) if bits else '로컬 DB에 있음'} (자료: 로컬 DB)", "quest", "local",
                  {"k": "q", "id": o["id"], "n": name})]


def _ability(o: dict, ctx: dict) -> list:
    ranks = [r for r in (o.get("ranks") or []) if isinstance(r, dict) and isinstance(r.get("learn_level"), int)]
    if not ranks:
        return []
    name = _clean(ranks[0].get("name_ko") or o.get("name") or "", 40)
    if not name:
        return []
    parts = []
    for r in ranks[:6]:
        m = re.search(r"\d+", str(r.get("rank_ko") or ""))
        parts.append(f"{m.group(0) + '랭크 ' if m else ''}{r['learn_level']}레벨")
    return [_fact(f"{name}: 습득 {', '.join(parts)}{' 외' if len(ranks) > 6 else ''} (자료: 로컬 DB)", "spell", "local")]


def _spell(o: dict, ctx: dict) -> list:
    name = _nm(o)
    ab = [a for a in (o.get("abilities") or []) if isinstance(a, dict) and isinstance(a.get("learn_level"), int)]
    if not name or not ab:
        return []
    rk = _clean(o.get("rank_ko") or ab[0].get("rank_ko") or "", 12)
    return [_fact(f"{name}{' ' + rk if rk else ''}: 습득 레벨 {ab[0]['learn_level']} (자료: 로컬 DB)", "spell", "local")]


def _chain(o: dict, ctx: dict) -> list:
    """local_chain(큐레이션 연퀘 + 플레이어 진행 대조)을 `연퀘: <이름> 완료 N/M, 현재 <단계>` 사실로 만든다.
    진행 계산이 없으면(progress_available=False, 프로필 없음) 사실로 만들지 않는다. 진영은 ctx 진영 것만(없으면 하나일 때만).
    implied_done(뒤 단계가 진행돼 지난 것으로 본 단계)은 '(추정 k)'로 표기한다."""
    ch = o.get("chain") if isinstance(o.get("chain"), dict) else {}
    name = _nm(ch)
    facs = o.get("factions") if isinstance(o.get("factions"), dict) else {}
    me = (ctx or {}).get("faction")
    if me in facs:
        p = facs[me]
    elif len(facs) == 1:
        p = next(iter(facs.values()))
    else:
        return []
    if not name or not isinstance(p, dict) or not p.get("progress_available"):
        return []
    total = p.get("total")
    done = (p.get("done_count") or 0)
    implied = (p.get("implied_done_count") or 0)
    if not isinstance(total, int) or total < 1:
        return []
    est = f"(추정 {implied} 포함)" if implied else ""
    if p.get("chain_complete") or (p.get("current_step") is None and not p.get("next_steps")):
        text = f"연퀘: {name} 모두 완료 {done + implied}/{total}{est}, 다음 단계 없음"
    else:
        cur = p.get("current_step") or {}
        cname = _nm(cur)
        state = {"in_log": "진행 중", "in_log_complete": "완료, 제출 대기"}.get(cur.get("progress"), "")
        text = f"연퀘: {name} 완료 {done + implied}/{total}{est}"
        if cname:
            text += f", 현재 {cname}{'(' + state + ')' if state else ''}"
    return [_fact(text + " (자료: 로컬 DB 진행 대조)", "chain", "local")]


def _game(body: str, ctx: dict, pins: bool = False) -> list:
    """게임 좌표 사실: GetQuestsOnMap/저장된 핀(quest_pois)과 GetNextWaypoint. 지도 핀 목록은 진행 중 퀘스트(ctx.quests)만
    사실로 만든다(지도에 다른 퀘스트 핀이 많다). ctx 에 퀘스트 로그가 없으면 Waypoint(질문한 퀘스트 1건)만."""
    import wask.claude_runner as claude_runner  # 순환 import 회피(러너가 이 모듈을 쓰지 않는다)
    store: dict = {}
    (claude_runner.harvest_state_pois if pins else claude_runner.harvest_game)(body, store)
    titles = {q.get("id"): q.get("title") for q in (ctx or {}).get("quests") or [] if isinstance(q, dict)}
    src = "저장된 게임 핀" if pins else "게임 클라이언트"
    out = []
    for key, e in store.items():
        if e.get("loc") != "game":
            continue
        if e.get("_lp") == 2 and e["id"] not in titles:      # 지도 핀: 로그 퀘스트만
            continue
        if e.get("_lp", 0) < 1:
            continue
        title = _clean(titles.get(e["id"]) or f"퀘스트 {e['id']}", 40)
        out.append(_fact(f"{title} 목표 위치: 지도 ID {e['map']} ({e['x']}, {e['y']}) (자료: {src})", "quest_loc",
                         "game", {"k": "q", "id": e["id"], "n": title, "map": e["map"], "x": e["x"], "y": e["y"],
                                  "loc": "game"}))
    return out


_LOCAL = {"place": _place, "npc": _npc, "quest": _quest, "ability": _ability, "spell": _spell, "chain": _chain}


def facts_from_tool_result(tool_name: str, body_text, ctx: dict | None = None) -> list:
    """도구 결과 한 건 → 사실 목록(최대 6). 모르는 도구·형식·오류는 빈 목록. player_state 요약은 만들지 않는다."""
    ctx = ctx or {}
    name = str(tool_name or "")
    if name.startswith("prefetch."):   # 사전 조회 합성 이벤트: 원래 도구 템플릿을 그대로 쓴다
        name = name[len("prefetch."):]
    if name in ("mcp__wowgame__wow_batch", "mcp__wowgame__wow_call"):
        return _game(body_text, ctx)[:MAX_FACTS]
    if name == "mcp__wowfstate__player_state":   # 저장된 핀(quest_pois)만. 다른 카테고리 요약은 만들지 않는다
        return _game(body_text, ctx, pins=True)[:MAX_FACTS]
    if not name.startswith("mcp__wowlocal__"):
        return []
    try:
        o = json.loads(body_text) if isinstance(body_text, str) else body_text
    except (TypeError, ValueError):
        return []
    if not isinstance(o, dict) or o.get("error"):
        return []
    fn = _chain if name.endswith("__local_chain") else _LOCAL.get(o.get("kind"))  # local_chain 결과에는 kind 가 없다
    if fn is None:
        return []
    data = o.get("data") if isinstance(o.get("data"), dict) else o
    try:
        return fn(data, ctx)[:MAX_FACTS]
    except Exception:
        return []


class FactBook:
    def __init__(self, ctx: dict | None = None):
        self.ctx = ctx or {}
        self.items: list = []

    def add(self, tool_name: str, body_text) -> bool:
        grew = False
        for f in facts_from_tool_result(tool_name, body_text, self.ctx):
            if len(self.items) >= MAX_FACTS:
                break
            if any(f["text"] == x["text"] for x in self.items):
                continue
            self.items.append(f)
            grew = True
        return grew

    def facts(self) -> list:
        return [{k: v for k, v in f.items() if k != "ref"} for f in self.items]

    def refs(self) -> list:
        out = []
        for f in self.items:
            r = f.get("ref")
            if r and r not in out:
                out.append(dict(r))
        return out[:MAX_REFS]


class Progress:
    """StageTracker 와 FactBook 을 on_event(ev) 하나로 갱신한다."""

    def __init__(self, ctx: dict | None = None, clock=time.monotonic):
        self.tracker = StageTracker(clock)
        self.book = FactBook(ctx)

    def on_event(self, ev: dict) -> bool:
        if isinstance(ev, dict) and ev.get("type") in ("tool_result", "tool_body") and ev.get("body") is not None:
            if ev.get("is_error") or ev.get("ok") is False:
                return False
            return self.book.add(ev.get("name") or self.tracker.tool_name(ev.get("id")), ev.get("body"))
        return self.tracker.on_event(ev)

    def snapshot(self) -> dict:
        s = self.tracker.snapshot()
        return {"progress": {k: s[k] for k in ("stage", "label", "n", "ms")}, "steps": s["steps"],
                "facts": self.book.facts(), "factrefs": self.book.refs()}
