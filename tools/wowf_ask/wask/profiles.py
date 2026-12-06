"""플레이어 상태 프로필 저장소 (계약 17.3, 17.4, 17.7). 표준 라이브러리만 쓴다.

- STATE 조각(`data`: 프레임 이스케이프는 호출자가 이미 푼 문자열)을 모아 카테고리 레코드로 파싱해 저장한다.
  애드온(dev/WowfAsk/State/State.lua)은 레코드 경계에서만 조각을 나누므로 조각은 `~`로 이어 붙인다.
- 파일: `<root>/<pid>.json` = {pid, created, updated, cats: {cat: {v, t, n, data, received, changed, *_utc, old?, meta?,
  disabled?, trimmed?}}, notes: [{text, t, ts_utc}], wants: [cat...]}.
- 두 세대 기억(사용자 결정 2026-12-03): 같은 카테고리를 갱신할 때 내용이 바뀌었으면 지금 값을 `old`(이전)로 밀어 두고 새 값을 현재로 둔다.
  내용이 같으면 `old`를 그대로 둔다. 각 세대에 UTC 타임스탬프가 있다: `t_utc`(애드온 수집), `received_utc`(백엔드 수신),
  `changed_utc`(이 내용이 처음 나타난 시각). 조회할 때 이전과 현재의 차이(`changes`)를 계산해 준다.
- 모든 쓰기는 "디스크에서 다시 읽고 → 해당 키만 갱신 → 임시 파일 → os.replace" 병합 쓰기다. 파일 잠금이 없으므로
  두 프로세스가 같은 순간에 쓰면 한쪽 갱신이 사라질 수 있다(창이 수 ms라 드묾). 파일이 깨지지는 않는다.
- 로그·예외 메시지에는 레코드 내용(퀘스트 제목 등)을 넣지 않는다.
"""
from __future__ import annotations

import json
import math
import os
import re
import threading
import time
import uuid
from pathlib import Path

import wask.rep_standing as rs

# ---------------------------------------------------------------- 카탈로그
# 필드 정의: (이름, 형식 "int"|"str", 필수 여부). 선택 필드가 없거나 비면 int=0, str="". 스키마보다 많은 필드는 무시.
_SCHEMA: dict[str, list[tuple[str, str, bool]]] = {
    # 1단계
    "quests": [("id", "int", True), ("lv", "int", False), ("done", "int", False),
               ("zone", "str", False), ("title", "str", False), ("obj", "str", False)],
    "quest_pois": [("questID", "int", True), ("mapID", "int", True), ("x", "pct", True), ("y", "pct", True),
                   ("text", "str", False), ("src", "enum:wp|wpm|poi", False)],
    "quests_done": [("id", "int", True)],
    "taxi": [("nodeID", "int", True), ("name", "str", False), ("map", "int", False)],
    "skills": [("name", "str", True), ("rank", "int", False), ("max", "int", False), ("kind", "str", False)],
    "spells": [("id", "int", True)],
    "talents": [("nodeID", "int", True), ("rank", "int", False)],
    "equipment": [("slot", "int", True), ("itemID", "int", True), ("ench", "int", False),
                  ("gem1", "int", False), ("gem2", "int", False), ("gem3", "int", False), ("gem4", "int", False)],
    "stats": [("name", "str", True), ("value", "int", True)],
    # standing=단계 번호 1~8(내부 비교용, 이름은 rep_standing.STANDING_KO), value=단계 안에서 쌓은 값, max=그 단계 폭,
    # grade=게임 UI 단계 이름, total=절대 수치, parent=평판 창 머리글,
    # flags=w(전쟁 중) i(비활성) f(grade 가 클라이언트 문자열이 아니라 애드온 내장 표). 앞 4개는 구형 애드온 호환(뒤쪽 필드가 없으면 빈 값/0).
    "reputation": [("factionID", "int", True), ("standing", "int", False), ("value", "int", False),
                   ("max", "int", False), ("name", "str", False), ("grade", "str", False), ("total", "int", False),
                   ("parent", "str", False), ("flags", "str", False)],
    "group": [("key", "str", True), ("value", "str", False)],
    "buffs": [("id", "int", True), ("kind", "str", False)],
    # 2단계
    "bags": [("itemID", "int", True), ("count", "int", False)],
    "money": [("copper", "int", True)],
    "currency": [("id", "int", True), ("quantity", "int", False), ("name", "str", False)],
    "recipes": [("id", "int", True)],
    "instances": [("name", "str", True), ("diff", "str", False), ("reset", "int", False), ("locked", "int", False)],
    "mounts": [("id", "int", True)],
    "pets": [("total", "int", True), ("owned", "int", False)],
    "achievements": [("points", "int", True)],
    "explored": [("map", "int", True), ("count", "int", False)],
    "bind": [("name", "str", True)],
}

_META: dict[str, tuple] = {
    #  cat            tier  max   ttl(초)  label
    "quests":       (1, 100, 600, "진행 중 퀘스트"),
    "quest_pois":   (1, 100, 600, "퀘스트 위치"),
    "quests_done":  (1, 6000, None, "완료한 퀘스트"),
    "taxi":         (1, 300, None, "비행 경로"),
    "skills":       (1, 150, 1800, "기술 숙련"),
    "spells":       (1, 3000, None, "알고 있는 기술"),
    "talents":      (1, 300, None, "특성"),
    "equipment":    (1, 19, 600, "장비"),
    "stats":        (1, 40, 600, "능력치"),
    "reputation":   (1, 300, None, "평판"),
    "group":        (1, 50, None, "파티"),
    "buffs":        (1, 100, None, "버프"),
    "bags":         (2, 300, None, "가방"),
    "money":        (2, 1, None, "소지금"),
    "currency":     (2, 200, None, "화폐"),
    "recipes":      (2, 3000, None, "제작법"),
    "instances":    (2, 100, None, "귀속 던전"),
    "mounts":       (2, 1000, None, "탈것"),
    "pets":         (2, 1, None, "애완동물"),
    "achievements": (2, 1, None, "업적"),
    "explored":     (2, 100, None, "탐험"),
    "bind":         (2, 1, None, "귀환석 위치"),
}

CATEGORIES: dict[str, dict] = {
    cat: {"tier": tier, "fields": [f[0] for f in _SCHEMA[cat]], "max": mx, "ttl": ttl, "label": label}
    for cat, (tier, mx, ttl, label) in _META.items()
}

PID_RE = re.compile(r"^[0-9a-f]{8}$")
PART_TTL = 120            # 조각 모음 수명(초)
MAX_PARTS = 40
MAX_PART_CHARS = 4000     # 애드온 조각 원문 2800바이트. 여유를 둔 상한
MAX_PROFILE_BYTES = 2 * 1024 * 1024
MAX_NOTES = 50
MAX_NOTE_CHARS = 200
MAX_INDEX = 40
WANT_REPEAT = 30          # 같은 카테고리를 다시 want 에 싣지 않는 최소 시간(초)
WANT_BACKOFF_MAX = 1800   # 응답 없는 요청 반복 시 최대 간격(초)
MAX_STR_FIELD = 200
MAX_META = 10
# sv 가 자주 오르는 카테고리: 저장된 적 없음/버전 뒤처짐으로는 요청하지 않고(에이전트 요청, TTL 경과만),
# 다시 요청하는 최소 간격을 늘린다(지수 백오프와 비교해 더 긴 쪽).
_AGENT_TTL_ONLY = {"quest_pois"}
_MIN_REPEAT = {"quest_pois": 60}
_FIELD_CAP = {"obj": 120, "title": 120, "text": 120, "name": 80, "zone": 80, "key": 40, "kind": 20, "diff": 40,
              "grade": 20, "parent": 60, "flags": 4}

_CTRL_RE = re.compile(r"[\x00-\x1f\x7f-\x9f  ]")
_WS_RE = re.compile(r"\s+")


class ProfileUnreadable(OSError):
    """파일은 있는데 재시도 후에도 읽지 못함(덮어쓰기 방지용)."""


def clean_str(s, cap: int = MAX_STR_FIELD) -> str:
    """제어문자를 공백으로 바꾸고 공백을 접은 뒤 길이를 자른다."""
    s = _CTRL_RE.sub(" ", str(s))
    s = _WS_RE.sub(" ", s).strip()
    return s[:cap]


def valid_pid(pid) -> str | None:
    """8자리 16진만 허용(앞뒤 공백 제거, 대문자는 소문자로). 아니면 None."""
    if not isinstance(pid, str):
        return None
    p = pid.strip().lower()
    return p if PID_RE.match(p) else None


def _to_int(s) -> int | None:
    if isinstance(s, bool):
        return int(s)
    if isinstance(s, int):
        return s
    s = str(s).strip()
    if not s:
        return None
    try:
        return int(s)
    except ValueError:
        try:
            f = float(s)
        except ValueError:
            return None
        return int(f) if math.isfinite(f) and abs(f) < 1e15 else None


# ---------------------------------------------------------------- 레코드 파싱
def _pre_talents(vals, meta):
    # 애드온: "t,<특성 이름>,<미사용 포인트>" + "n,<nodeID>,<rank>"
    tag = vals[0].strip()
    if tag == "t":
        meta["tree"] = clean_str(vals[1] if len(vals) > 1 else "", 60)
        meta["unused"] = _to_int(vals[2] if len(vals) > 2 else "") or 0
        return None
    if tag == "n":
        return vals[1:]
    return vals


def _pre_equipment(vals, meta):
    # 애드온: "slot,itemID,enchant,<보석 공백 구분>" + "ilvl,<평균>,,"
    if vals[0].strip() == "ilvl":
        n = _to_int(vals[1] if len(vals) > 1 else "")
        if n is not None:
            meta["ilvl"] = n
        return None
    gems = [g for x in vals[3:] for g in x.split()]
    return vals[:3] + gems[:4]


def _pre_reputation(vals, meta):
    # 애드온: 진영 레코드 + 상한으로 잘렸을 때 맨 끝에 "x,<전체 진영 수>,<보낸 수>"
    if vals[0].strip() == "x":
        meta["total"] = _to_int(vals[1] if len(vals) > 1 else "") or 0
        meta["shown"] = _to_int(vals[2] if len(vals) > 2 else "") or 0
        return None
    return vals


_PRE = {"talents": _pre_talents, "equipment": _pre_equipment, "reputation": _pre_reputation}


def parse_records(cat: str, data: str) -> tuple[list, dict]:
    """`data`(레코드 `~`, 필드 `,`)를 레코드 목록(필드 사전)과 메타로 파싱. 잘못된 레코드는 버린다.

    quests_done 은 `100-250~300` 범위를 정수 목록으로 펼친다(최대 6000).
    """
    if cat == "quests_done":
        return expand_ranges(data, CATEGORIES[cat]["max"]), {}
    schema = _SCHEMA[cat]
    cap = CATEGORIES[cat]["max"]
    pre = _PRE.get(cat)
    out: list[dict] = []
    meta: dict = {}
    for raw in str(data).split("~"):
        if not raw.strip():
            continue
        vals = raw.split(",")
        if pre:
            vals = pre(vals, meta)
            if vals is None:
                continue
        if len(out) >= cap:
            continue
        rec = {}
        ok = True
        for i, (name, typ, req) in enumerate(schema):
            v = vals[i] if i < len(vals) else ""
            if typ == "int":
                n = _to_int(v)
                if n is None:
                    if req or v.strip():
                        ok = False
                        break
                    n = 0
                rec[name] = n
            elif typ == "pct":                       # 지도 좌표 0~100, 소수 1자리
                try:
                    f = float(v.strip())
                except ValueError:
                    f = float("nan")
                if not (math.isfinite(f) and 0 <= f <= 100):
                    ok = False
                    break
                rec[name] = round(f, 1)
            elif typ.startswith("enum:"):            # 열거형 밖이나 빈 값은 키를 생략(레코드는 유지)
                e = v.strip()
                if e in typ[5:].split("|"):
                    rec[name] = e
            else:
                t = clean_str(v, _FIELD_CAP.get(name, MAX_STR_FIELD))
                if req and not t:
                    ok = False
                    break
                rec[name] = t
        if ok:
            out.append(rec)
    return out, dict(list(meta.items())[:MAX_META])


def expand_ranges(text: str, cap: int = 6000) -> list[int]:
    """`100-102~300` → [100, 101, 102, 300]. 정렬·중복 제거, 최대 cap 개. `,` 도 구분자로 받는다. 잘못된 토큰은 버림."""
    ids: set[int] = set()
    for tok in re.split(r"[~,\s]+", str(text)):
        if not tok:
            continue
        m = re.fullmatch(r"(\d+)-(\d+)", tok)
        if m:
            lo, hi = int(m.group(1)), int(m.group(2))
            if hi < lo:
                continue
            for x in range(lo, min(hi, lo + cap) + 1):   # 범위 폭주 방지
                ids.add(x)
        elif tok.isdigit():
            ids.add(int(tok))
        if len(ids) >= cap * 2:
            break
    return sorted(ids)[:cap]


def compress_ranges(ids) -> str:
    """[100, 101, 102, 300] → `100-102~300`."""
    xs = sorted({int(x) for x in ids})
    out = []
    i = 0
    while i < len(xs):
        j = i
        while j + 1 < len(xs) and xs[j + 1] == xs[j] + 1:
            j += 1
        out.append(str(xs[i]) if i == j else f"{xs[i]}-{xs[j]}")
        i = j + 1
    return "~".join(out)


def ago_ko(seconds: float) -> str:
    s = max(0, int(seconds))
    if s < 60:
        return "방금"
    if s < 3600:
        return f"{s // 60}분 전"
    if s < 86400:
        return f"{s // 3600}시간 전"
    return f"{s // 86400}일 전"


def iso_utc(epoch) -> str | None:
    """epoch 초 → `2026-12-03T06:40:12Z`(UTC). 말이 안 되는 값(2001년 이전, 2100년 이후, 숫자가 아님)은 None."""
    e = _to_int(epoch)
    if e is None or not 978_307_200 <= e <= 4_102_444_800:
        return None
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(e))


def _stamp(entry: dict) -> dict:
    """세대 하나에 UTC 문자열을 붙인다(저장할 때와 읽을 때 같은 함수). 값이 없는 키는 넣지 않는다."""
    for src, dst in (("t", "t_utc"), ("received", "received_utc"), ("changed", "changed_utc")):
        v = iso_utc(entry.get(src))
        if v:
            entry[dst] = v
    return entry


# 카테고리별 레코드 식별 키(이전/현재 비교에서 같은 항목인지 가리는 기준). 없으면 레코드 전체가 같아야 같은 항목이다.
CAT_KEYS: dict[str, tuple[str, ...]] = {
    "quests": ("id",), "quest_pois": ("questID", "mapID"), "taxi": ("nodeID",), "skills": ("name",), "talents": ("nodeID",),
    "equipment": ("slot",), "stats": ("name",), "reputation": ("factionID",), "group": ("key",), "currency": ("id",),
    "instances": ("name", "diff"), "explored": ("map",), "bags": ("itemID",), "buffs": ("id", "kind"),
}
DIFF_CAP = 30


def diff_records(cat: str, old, new, cap: int = DIFF_CAP) -> dict:
    """이전(old)과 현재(new) 레코드 목록의 차이: {n_added, n_removed, n_changed, added, removed, changed[{old,new}], unchanged}.
    목록은 cap 개까지. quests_done 은 정수 집합 비교. 레코드가 하나뿐인 카테고리(money 등)는 값이 바뀌면 changed 한 건."""
    old, new = list(old or []), list(new or [])
    if cat == "quests_done":
        a, b = {x for x in old if isinstance(x, int)}, {x for x in new if isinstance(x, int)}
        added, removed, changed = sorted(b - a), sorted(a - b), []
    else:
        keys = CAT_KEYS.get(cat)

        def ident(r):
            return tuple(r.get(f) for f in keys) if keys else json.dumps(r, sort_keys=True, ensure_ascii=False)
        om = {ident(r): r for r in old if isinstance(r, dict)}
        nm = {ident(r): r for r in new if isinstance(r, dict)}
        if not keys and len(om) == 1 and len(nm) == 1 and om != nm:     # money, pets, achievements 같은 한 줄 카테고리
            added, removed, changed = [], [], [{"old": old[0], "new": new[0]}]
        else:
            added = [nm[k] for k in nm if k not in om]
            removed = [om[k] for k in om if k not in nm]
            changed = [{"old": om[k], "new": nm[k]} for k in nm if k in om and om[k] != nm[k]]
    return {"n_added": len(added), "n_removed": len(removed), "n_changed": len(changed),
            "added": added[:cap], "removed": removed[:cap], "changed": changed[:cap],
            "unchanged": not (added or removed or changed)}


# ---------------------------------------------------------------- 프로필 dict 읽기 (저장소와 MCP 서버 공용)
def cat_state(c: dict, cat: str, now: float) -> str:
    """fresh | stale | off(애드온에서 꺼짐)"""
    if c.get("disabled"):
        return "off"
    ttl = CATEGORIES[cat]["ttl"]
    if ttl is not None and now - (_to_int(c.get("received")) or 0) > ttl:
        return "stale"
    return "fresh"


def src_counts(c: dict) -> dict:
    """레코드의 src(quest_pois 출처) 별 건수. src 가 없으면 빈 사전."""
    out: dict[str, int] = {}
    for r in c.get("data") or []:
        s = r.get("src") if isinstance(r, dict) else None
        if isinstance(s, str):
            out[s] = out.get(s, 0) + 1
    return out


def index_from(prof: dict | None, now: float) -> list[str]:
    """`quests 15건(2분 전)` / `bags 꺼짐` 목록(최대 40)."""
    out: list[str] = []
    cats = (prof or {}).get("cats") or {}
    for cat in CATEGORIES:
        c = cats.get(cat)
        if not isinstance(c, dict):
            continue
        if c.get("disabled"):
            out.append(f"{cat} 꺼짐")
        else:
            src = src_counts(c)
            extra = (", " + " ".join(f"{k}{v}" for k, v in src.items())) if src else ""
            chg = ""
            old = c.get("old")
            if isinstance(old, dict) and old.get("data") is not None:      # 이전 세대가 있으면 직전 대비 변화량을 목차에 싣는다
                d = diff_records(cat, old.get("data"), c.get("data"), cap=0)
                chg = ("" if d["unchanged"] else f", 직전 대비 +{d['n_added']} -{d['n_removed']} ~{d['n_changed']}")
            out.append(f"{cat} {int(c.get('n') or 0)}건({ago_ko(now - (_to_int(c.get('received')) or 0))}{extra}{chg})")
        if len(out) >= MAX_INDEX:
            break
    return out


def category_from(prof: dict | None, cat: str, now: float, contains=None, limit=50, max_limit=200,
                  which: str = "current") -> dict:
    """한 카테고리 조회 결과 {cat, n, t, data, received, v, status, matched, label, fields, meta?, trimmed?}.

    t = 애드온 수집 시각, received = 백엔드 수신 시각(epoch 초), `*_utc` = 같은 시각의 UTC 문자열, changed = 이 내용이 처음 나타난 시각.
    which="old" 이면 이전 세대를 꺼낸다(없으면 status="no_old"). 이전 세대가 있으면 현재 조회에 old 요약과 changes(이전 대비 차이)가 붙는다.
    status = fresh|stale|off|missing.
    contains 는 모든 필드 값에 대한 대소문자 무시 부분 일치. data 는 limit(1..max_limit)개까지.
    quests_done: contains 가 없으면 data=[{"ranges": "100-250~300"}],
    있으면 그 안의 숫자(공백/쉼표 구분)마다 {"id", "done"}.
    """
    if cat not in CATEGORIES:
        raise ValueError("unknown category")
    limit = max(1, min(_to_int(limit) or 50, max_limit))
    c = ((prof or {}).get("cats") or {}).get(cat)
    res = {"cat": cat, "label": CATEGORIES[cat]["label"], "fields": list(CATEGORIES[cat]["fields"]),
           "n": 0, "matched": 0, "t": None, "received": None, "v": None, "status": "missing", "data": []}
    if not isinstance(c, dict):
        return res
    cur = c
    if which == "old":
        c = c.get("old") if isinstance(c.get("old"), dict) else None
        if c is None:
            res["status"] = "no_old"
            return res
    c = _stamp(dict(c))
    ann = (lambda lst: [rs.annotate(r) for r in lst or []]) if cat == "reputation" else (lambda lst: lst)
    data = ann(c.get("data") or [])      # 평판: grade 를 항상 채우고 fallback 표시(저장된 레코드는 그대로)
    res.update(n=int(c.get("n") or len(data)), t=c.get("t"), received=c.get("received"), v=c.get("v"),
               status="previous" if which == "old" else cat_state(c, cat, now))
    for k in ("t_utc", "received_utc", "changed_utc"):
        if c.get(k):
            res[k] = c[k]
    if which != "old" and isinstance(cur.get("old"), dict) and cur["old"].get("data") is not None:
        old = _stamp(dict(cur["old"]))
        res["old"] = {k: old.get(k) for k in ("n", "t_utc", "received_utc", "changed_utc") if old.get(k) is not None}
        res["changes"] = diff_records(cat, ann(old.get("data")), ann(cur.get("data")))
    if c.get("meta"):
        res["meta"] = c["meta"]
    if cat == "reputation":
        res["note"] = rs.GRADE_NOTE
    if c.get("trimmed"):
        res["trimmed"] = True
    q = clean_str(contains or "", 60).casefold()
    if cat == "quests_done":
        if q:
            done = set(data)
            asked = [int(s) for s in re.split(r"[\s,~]+", q) if s.isdigit()][:limit]
            recs = [{"id": x, "done": x in done} for x in asked]
            res.update(data=recs, matched=sum(1 for r in recs if r["done"]))
        else:
            res.update(data=[{"ranges": compress_ranges(data)}], matched=len(data))
        return res
    if q:
        data = [r for r in data if isinstance(r, dict) and any(q in str(x).casefold() for x in r.values())]
    res["matched"] = len(data)
    res["data"] = data[:limit]
    return res


# ---------------------------------------------------------------- 파일 입출력
def _empty_profile(pid: str, now: float) -> dict:
    return {"pid": pid, "created": int(now), "updated": int(now), "cats": {}, "notes": [], "wants": []}


def read_json(path: Path, retries: int = 6):
    """없으면 None. 원자적 교체 중의 순간 오류는 짧게 재시도하고, 끝내 못 읽으면 ProfileUnreadable."""
    for i in range(retries):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except FileNotFoundError:
            return None
        except (PermissionError, json.JSONDecodeError, UnicodeDecodeError):
            if i == retries - 1:
                raise ProfileUnreadable("profile unreadable") from None
            time.sleep(0.02 * (i + 1))
    return None


def write_json_atomic(path: Path, obj, retries: int = 8) -> None:
    """obj(또는 직렬화한 bytes)를 같은 폴더의 임시 파일에 쓰고 os.replace 로 교체."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp")
    data = obj if isinstance(obj, bytes) else json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    try:
        with open(tmp, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        for i in range(retries):
            try:
                os.replace(tmp, path)
                return
            except PermissionError:          # Windows: 상대가 잠깐 열어 둔 경우
                if i == retries - 1:
                    raise
                time.sleep(0.02 * (i + 1))
    finally:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass


def _shrink(prof: dict, limit: int) -> bytes:
    """직렬화 크기가 limit 를 넘으면 가장 큰 카테고리부터 레코드 뒤쪽을 잘라 낸다."""
    while True:
        raw = json.dumps(prof, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if len(raw) <= limit:
            return raw
        olds = [(len(json.dumps(c["old"].get("data", []), ensure_ascii=False)), k)
                for k, c in prof.get("cats", {}).items() if isinstance(c, dict) and isinstance(c.get("old"), dict)
                and c["old"].get("data")]
        if olds:                                    # 이전 세대(덜 중요)부터 비운다
            _, k = max(olds)
            prof["cats"][k]["old"]["data"] = []
            prof["cats"][k]["old"]["n"] = 0
            prof["cats"][k]["old"]["trimmed"] = True
            continue
        cats = [(len(json.dumps(c.get("data", []), ensure_ascii=False)), k)
                for k, c in prof.get("cats", {}).items() if isinstance(c, dict) and c.get("data")]
        if not cats:
            if prof.get("notes"):
                prof["notes"] = prof["notes"][:-1]
                continue
            return raw
        _, k = max(cats)
        c = prof["cats"][k]
        c["data"] = c["data"][:max(0, int(len(c["data"]) * 0.9) - 1)]
        c["n"] = len(c["data"])
        c["trimmed"] = True


def _normalize(d) -> dict | None:
    if not isinstance(d, dict):
        return None
    if not isinstance(d.get("cats"), dict):
        d["cats"] = {}
    if not isinstance(d.get("notes"), list):
        d["notes"] = []
    if not isinstance(d.get("wants"), list):
        d["wants"] = []
    return d


class ProfileFile:
    """프로필 JSON 파일 한 개. 모든 갱신은 병합 쓰기(읽기 → 해당 키 갱신 → 원자적 교체)."""

    def __init__(self, path: Path, pid: str | None = None, now=time.time):
        self.path = Path(path)
        self.pid = pid or self.path.stem
        self.now = now

    def load(self) -> dict | None:
        """읽기용. 없거나 못 읽으면 None."""
        try:
            return _normalize(read_json(self.path))
        except ProfileUnreadable:
            return None

    def update(self, fn):
        """fn(profile) 로 일부 키를 고친 뒤 저장하고 fn 의 반환값을 돌려준다.

        파일이 없으면 새로 만든다. 있는데 못 읽으면 ProfileUnreadable(덮어쓰지 않음).
        fn 이 None 을 돌려주고 아무것도 바꾸지 않았으면 쓰지 않는다.
        """
        prof = _normalize(read_json(self.path))
        if prof is None:
            if self.path.exists():
                raise ProfileUnreadable("profile unreadable")
            prof = _empty_profile(self.pid, self.now())
        before = json.dumps(prof, sort_keys=True, ensure_ascii=False)
        res = fn(prof)
        if json.dumps(prof, sort_keys=True, ensure_ascii=False) == before and self.path.exists():
            return res
        prof["updated"] = int(self.now())
        write_json_atomic(self.path, _shrink(prof, MAX_PROFILE_BYTES))
        return res

    # ---- 메모 / 요청 (MCP 서버와 서비스가 공유)
    def notes(self) -> list[dict]:
        prof = self.load()
        return list(prof["notes"]) if prof else []

    def add_note_status(self, text) -> str:
        """"ok" | "empty" | "dup" | "full"."""
        t = clean_str(text, MAX_NOTE_CHARS)
        if not t:
            return "empty"
        key = t.casefold()

        def fn(p):
            if any(clean_str(n.get("text", "") if isinstance(n, dict) else "", MAX_NOTE_CHARS).casefold() == key
                   for n in p["notes"]):
                return "dup"
            if len(p["notes"]) >= MAX_NOTES:
                return "full"
            n_t = int(self.now())
            p["notes"].append({"text": t, "t": n_t, "ts_utc": iso_utc(n_t)})
            return "ok"
        return self.update(fn)

    def add_note(self, text) -> bool:
        return self.add_note_status(text) == "ok"

    def forget_note(self, index) -> bool:
        """0부터 세는 index 의 메모를 지운다."""
        if isinstance(index, bool) or not isinstance(index, int) or not self.path.exists():
            return False

        def fn(p):
            if 0 <= index < len(p["notes"]):
                del p["notes"][index]
                return True
            return False
        return self.update(fn)

    def add_wants(self, cats) -> list[str]:
        good = [c for c in cats if isinstance(c, str) and c in CATEGORIES]
        if not good:
            return list((self.load() or {}).get("wants", []))

        def fn(p):
            w = [c for c in p["wants"] if c in CATEGORIES]
            for c in good:
                if c not in w:
                    w.append(c)
            p["wants"] = w[:len(CATEGORIES)]
            return list(p["wants"])
        return self.update(fn)


# ---------------------------------------------------------------- 요청 파일 (state_mcp --wants)
def read_wants_file(path: Path) -> list[str]:
    try:
        d = read_json(Path(path))
    except ProfileUnreadable:
        return []
    if isinstance(d, dict):
        d = d.get("wants")
    return [c for c in d if isinstance(c, str) and c in CATEGORIES] if isinstance(d, list) else []


def add_wants_file(path: Path, cats, now=time.time) -> list[str]:
    """요청 파일 `{"wants": [...], "t": epoch}` 에 카테고리를 합집합으로 병합해 원자적으로 쓴다(화이트리스트 밖 이름 무시)."""
    w = read_wants_file(path)
    for c in cats:
        if isinstance(c, str) and c in CATEGORIES and c not in w:
            w.append(c)
    write_json_atomic(Path(path), {"wants": w, "t": int(now())})
    return w


def take_wants_file(path: Path, now=time.time) -> list[str]:
    """요청 파일을 읽고 비운다(`{"wants": [], "t": epoch}`). 서비스가 다음 질의 때 store.add_wants 로 옮긴다."""
    path = Path(path)
    w = read_wants_file(path)
    if w:
        write_json_atomic(path, {"wants": [], "t": int(now())})
    return w


# ---------------------------------------------------------------- 저장소
class ProfileStore:
    def __init__(self, root: Path, now=time.time):
        self.root = Path(root)
        self.now = now
        self._lock = threading.RLock()
        self._parts: dict[tuple[str, str], dict] = {}          # (pid, cat) → {v, n, t, parts, ts}
        self._wanted: dict[tuple[str, str], tuple[float, int]] = {}   # (pid, cat) → (마지막 요청 시각, 응답 없는 연속 요청 수)

    # ---- 내부
    def _pid(self, pid) -> str:
        p = valid_pid(pid)
        if not p:
            raise ValueError("invalid pid")
        return p

    def _file(self, pid) -> ProfileFile:
        p = self._pid(pid)
        return ProfileFile(self.root / f"{p}.json", p, self.now)

    def path(self, pid) -> Path:
        """프로필 파일 경로(state_mcp --profile 인자용). 파일이 없을 수도 있다."""
        return self._file(pid).path

    def _load(self, pid) -> dict | None:
        return self._file(pid).load()

    def _purge_parts(self, now: float) -> None:
        for k in [k for k, b in self._parts.items() if now - b["ts"] > PART_TTL]:
            del self._parts[k]

    # ---- STATE 수신
    def apply_part(self, pid, cat, v, t, part, n, data) -> dict | None:
        """STATE 조각 하나 반영. n개가 다 모이면 파싱·저장 후 {"cat", "n", "v"}, 아니면 None.

        pid/cat/숫자 형식이 틀리거나 알 수 없는 cat 이면 None(예외 없음, 파일 오류는 OSError 그대로).
        """
        p = valid_pid(pid)
        if not p or cat not in CATEGORIES:
            return None
        v, t, part, n = _to_int(v), _to_int(t), _to_int(part), _to_int(n)
        if None in (v, t, part, n) or not (1 <= n <= MAX_PARTS) or not (1 <= part <= n):
            return None
        data = "" if data is None else str(data)
        if len(data) > MAX_PART_CHARS:
            return None
        with self._lock:
            now = self.now()
            self._purge_parts(now)
            key = (p, cat)
            buf = self._parts.get(key)
            if buf is not None:
                if v < buf["v"]:
                    return None                         # 더 낮은 버전 조각은 폐기
                if v > buf["v"] or n != buf["n"] or t != buf["t"]:
                    buf = None                          # 이전 버전/이전 전송(애드온은 전송마다 t 하나)의 조각 모음 폐기
            if buf is None:
                buf = {"v": v, "n": n, "t": t, "parts": {}, "ts": now}
                self._parts[key] = buf
            buf["parts"][part] = data                   # 중복 조각은 덮어씀
            if len(buf["parts"]) < n:
                return None
            del self._parts[key]
            self._wanted.pop(key, None)                 # 응답이 왔으니 요청 백오프 초기화
            records, meta = parse_records(cat, "~".join(buf["parts"][i] for i in range(1, n + 1)))

            def fn(prof):
                old = prof["cats"].get(cat)
                if isinstance(old, dict) and not old.get("disabled"):
                    ov, ot = _to_int(old.get("v")) or 0, _to_int(old.get("t")) or 0
                    if v < ov and buf["t"] <= ot:       # 늦게 도착한 더 오래된 스냅숏
                        return None
                entry = {"v": v, "t": buf["t"], "n": len(records), "data": records, "received": int(now)}
                if meta:
                    entry["meta"] = meta
                # 두 세대 기억: 내용이 바뀌었으면 지금 값을 old 로 밀어 두고, 같으면 old 와 '처음 나타난 시각'을 그대로 둔다
                if isinstance(old, dict) and not old.get("disabled") and old.get("data") is not None:
                    if old.get("data") == records and (old.get("meta") or None) == (meta or None):
                        entry["changed"] = _to_int(old.get("changed")) or _to_int(old.get("received")) or int(now)
                        if isinstance(old.get("old"), dict):
                            entry["old"] = old["old"]
                    else:
                        prev = {k: old[k] for k in ("v", "t", "n", "data", "received", "changed", "meta", "trimmed") if k in old}
                        prev.setdefault("changed", prev.get("received"))
                        entry["old"] = _stamp(prev)
                        entry["changed"] = int(now)
                else:
                    entry["changed"] = int(now)
                prof["cats"][cat] = _stamp(entry)
                return {"cat": cat, "n": len(records), "v": v}
            return self._file(p).update(fn)

    def mark_off(self, pid, cat) -> bool:
        """애드온이 꺼 둔 카테고리(off=1). 저장된 레코드는 지우고 disabled 로 표시, 요청 대기열에서 뺀다."""
        p = valid_pid(pid)
        if not p or cat not in CATEGORIES:
            return False
        with self._lock:
            now = int(self.now())
            self._parts.pop((p, cat), None)
            self._wanted.pop((p, cat), None)

            def fn(prof):
                prof["cats"][cat] = {"v": 0, "t": now, "n": 0, "data": [], "received": now, "disabled": True}
                prof["wants"] = [c for c in prof["wants"] if c != cat]
                return True
            return self._file(p).update(fn)

    # ---- 조회
    def index_strings(self, pid) -> list[str]:
        return index_from(self._load(pid), self.now())

    def get_category(self, pid, cat, contains=None, limit=50) -> dict:
        return category_from(self._load(pid), cat, self.now(), contains, limit)

    def summary(self, pid) -> dict:
        """대시보드용 요약(레코드 본문 없음): {pid, pid4, created, updated,
        cats: {cat: {v, t, n, received, status: fresh|stale|off, label}}, notes: [{text, t}], wants: [...]}.
        프로필이 없으면 None."""
        p = self._pid(pid)
        prof = self._load(p)
        if not prof:
            return None
        now = self.now()
        cats = {}
        for cat in CATEGORIES:
            c = prof["cats"].get(cat)
            if isinstance(c, dict):
                st = _stamp(dict(c))
                cats[cat] = {"v": c.get("v"), "t": c.get("t"), "n": int(c.get("n") or 0),
                             "received": c.get("received"), "status": cat_state(c, cat, now),
                             "label": CATEGORIES[cat]["label"],
                             "has_old": isinstance(c.get("old"), dict) and c["old"].get("data") is not None}
                for k in ("t_utc", "received_utc", "changed_utc"):
                    if st.get(k):
                        cats[cat][k] = st[k]
                src = src_counts(c)
                if src:
                    cats[cat]["src"] = src
        return {"pid": p, "pid4": p[:4], "created": prof.get("created"), "updated": prof.get("updated"),
                "cats": cats, "notes": [n for n in prof["notes"] if isinstance(n, dict)],
                "wants": [w for w in prof["wants"] if w in CATEGORIES]}

    def list_profiles(self) -> list[dict]:
        """[{pid, pid4, updated, cats(저장된 카테고리 수, 꺼짐 포함)}], 최근 갱신 순."""
        out = []
        if not self.root.is_dir():
            return out
        for f in self.root.glob("*.json"):
            if not PID_RE.match(f.stem):
                continue
            prof = ProfileFile(f, f.stem, self.now).load()
            if not prof:
                continue
            out.append({"pid": f.stem, "pid4": f.stem[:4], "updated": prof.get("updated"),
                        "cats": sum(1 for k, c in prof["cats"].items() if k in CATEGORIES and isinstance(c, dict))})
        out.sort(key=lambda x: x["updated"] or 0, reverse=True)
        return out

    def forget(self, pid=None) -> int:
        """pid 하나 또는 None=전체 프로필 삭제(남은 임시 파일 포함). 지운 프로필 파일 수."""
        with self._lock:
            if pid is None:
                self._parts.clear()
                self._wanted.clear()
                pat = re.compile(r"^[0-9a-f]{8}(\.wants)?\.json(\..+\.tmp)?$")
            else:
                p = self._pid(pid)
                for d in (self._parts, self._wanted):
                    for k in [k for k in d if k[0] == p]:
                        del d[k]
                pat = re.compile(rf"^{p}(\.wants)?\.json(\..+\.tmp)?$")
            n = 0
            if self.root.is_dir():
                for f in self.root.iterdir():
                    if f.is_file() and pat.match(f.name):
                        try:
                            f.unlink()
                            n += bool(re.match(r"^[0-9a-f]{8}\.json$", f.name))
                        except FileNotFoundError:
                            pass
            return n

    # ---- want 결정
    def _want_blocked(self, p: str, cat: str, now: float) -> bool:
        w = self._wanted.get((p, cat))
        if not w:
            return False
        ts, cnt = w
        gap = min(WANT_REPEAT * (2 ** max(0, cnt - 1)), WANT_BACKOFF_MAX)
        gap = max(gap, _MIN_REPEAT.get(cat, 0))
        return now - ts < gap

    def stale_categories(self, pid, sv: dict | None, limit=4) -> list[str]:
        """17.7 want 규칙. 우선순위: 에이전트 요청 > 저장된 적 없음 > 버전 뒤처짐 > TTL 경과.

        disabled 제외. 최근(30초, 응답 없이 반복되면 최대 30분까지 늘림) 요청한 것 제외.
        저장된 적 없는 후보는 1단계 카테고리와 sv 에 있는 카테고리. 상태를 바꾸지 않는다(호출자가 mark_wanted).
        """
        p = self._pid(pid)
        limit = max(0, _to_int(limit) or 0)
        if limit == 0:
            return []
        prof = self._load(p) or _empty_profile(p, self.now())
        now = self.now()
        sv = {k: _to_int(x) for k, x in (sv or {}).items() if k in CATEGORIES and _to_int(x) is not None}
        cats = prof["cats"]
        agent, never, behind, old = [], [], [], []
        for cat in prof["wants"]:
            if cat in CATEGORIES and cat not in agent:
                agent.append(cat)
        for cat, meta in CATEGORIES.items():
            c = cats.get(cat)
            lazy = cat in _AGENT_TTL_ONLY
            if not isinstance(c, dict):
                if (meta["tier"] == 1 or cat in sv) and not lazy:
                    never.append(cat)
                continue
            if c.get("disabled"):
                if cat in sv and not lazy:              # sv 에는 켜진 카테고리만 온다 → 다시 켜짐
                    never.append(cat)
                continue
            if cat in sv and sv[cat] > (_to_int(c.get("v")) or 0) and not lazy:
                behind.append(cat)
            elif meta["ttl"] is not None and now - (_to_int(c.get("received")) or 0) > meta["ttl"]:
                old.append(cat)
        out: list[str] = []
        with self._lock:
            for cat in agent + never + behind + old:
                if len(out) >= limit:
                    break
                c = cats.get(cat)
                off = isinstance(c, dict) and c.get("disabled") and cat not in sv
                if cat in out or off or self._want_blocked(p, cat, now):
                    continue
                out.append(cat)
        return out

    def mark_wanted(self, pid, cats) -> None:
        """want 에 실은 카테고리의 요청 시각을 기록하고 에이전트 요청 대기열에서 뺀다."""
        p = self._pid(pid)
        cats = [c for c in cats if c in CATEGORIES]
        if not cats:
            return
        with self._lock:
            now = self.now()
            for c in cats:
                _, cnt = self._wanted.get((p, c), (0, 0))
                self._wanted[(p, c)] = (now, cnt + 1)
            f = self._file(p)
            prof = f.load()
            if prof and any(c in prof["wants"] for c in cats):
                def fn(pr):
                    pr["wants"] = [c for c in pr["wants"] if c not in cats]
                f.update(fn)

    def add_wants(self, pid, cats) -> list[str]:
        """에이전트 요청 대기열에 추가(알 수 없는 이름 무시). 현재 대기열 반환."""
        with self._lock:
            return self._file(pid).add_wants(cats)

    def pop_wants(self, pid) -> list[str]:
        """대기열을 꺼내고 비운다."""
        with self._lock:
            f = self._file(pid)
            prof = f.load()
            if not prof or not prof["wants"]:
                return []

            def fn(pr):
                w = [c for c in pr["wants"] if c in CATEGORIES]
                pr["wants"] = []
                return w
            return f.update(fn)

    # ---- 메모
    def notes(self, pid) -> list[dict]:
        return self._file(pid).notes()

    def add_note(self, pid, text) -> bool:
        """200자로 자르고 제어문자 제거. 빈 값, 중복(대소문자·공백 무시), 50개 초과면 False."""
        with self._lock:
            return self._file(pid).add_note(text)

    def forget_note(self, pid, index: int) -> bool:
        """0부터 세는 index."""
        with self._lock:
            return self._file(pid).forget_note(index)
