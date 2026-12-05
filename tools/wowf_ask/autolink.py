"""결정적 자동 링크: 답변 속 한글 퀘스트/NPC/아이템 이름을 참조 토큰으로 바꾼다 (모델이 토큰을 빠뜨려도 칩이 생기게).

후보 출처
- 플레이어 퀘스트 로그(진행 중 퀘스트 id·한글 제목): 우선순위 0
- 이번 질의에서 wowlocal(로컬 DB) 이 돌려준 퀘스트/NPC/아이템(name_ko, id, 좌표): 우선순위 1
규칙
- 한글이 들어 있고 길이 2 이상인 이름이 **정확히** 일치할 때만. 앞뒤 따옴표(' ' " " ‘ ’ “ ” 「 」)는 지운다.
- 이름이 후보에서 유일하게 하나의 (종류, id) 로 매핑될 때만 바꾼다. 같은 이름에 다른 id 면 로그 퀘스트 우선,
  그래도 여럿이면 바꾸지 않는다.
- 이미 `{..}` 토큰 안이거나, 같은 id 의 토큰이 바로 앞에 있으면 건너뛴다. 긴 이름부터 맞춘다.
- 결과 토큰 `{q:ID}`/`{g:ID}`/`{i:ID}` 는 화면에서 같은 한글 이름으로 바뀌므로 문장(조사 포함)은 그대로다.
표준 라이브러리만.
"""
from __future__ import annotations

import json
import re

try:
    from lines_clean import dedupe_refs, is_empty_item
except ImportError:  # pragma: no cover
    from .lines_clean import dedupe_refs, is_empty_item

TOKEN_RE = re.compile(r"\{([siqgm]):([^{}|\n]{1,60})\}")  # m = 지도 지점 {m:이름@x,y}
_HANGUL = re.compile(r"[가-힣]")
_PAIRS = {"'": "'", '"': '"', "‘": "’", "“": "”", "「": "」"}
_KIND = {"quest": "q", "npc": "g", "item": "i", "spell": "s"}
REFS_MAX = 16
LOOKUP_PHRASES_MAX = 400      # localdb.lookup_phrases 가 한 번에 보는 구절 수


# ---------------------------------------------------------------- wowlocal 결과 수집
def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _first_loc(d: dict):
    for key in ("loc", "locations"):
        locs = d.get(key)
        if isinstance(locs, list):
            for l in locs:
                if isinstance(l, dict) and _num(l.get("ui_map_id")) and _num(l.get("x")) is not None \
                        and _num(l.get("y")) is not None:
                    return int(l["ui_map_id"]), round(float(l["x"]), 1), round(float(l["y"]), 1)
    return None


def _ent_from(d: dict, kind: str):
    k = _KIND.get(kind)
    ident = d.get("id")
    if not k or not isinstance(ident, int) or isinstance(ident, bool) or ident <= 0:
        return None
    e = {"k": k, "id": ident, "src": "local"}
    if isinstance(d.get("name_en"), str) and d["name_en"]:
        e["n"] = d["name_en"][:60]
    if isinstance(d.get("name_ko"), str) and d["name_ko"]:
        e["ko"] = d["name_ko"][:60]
    lv = _num(d.get("level") if k == "q" else d.get("item_level") if k == "i" else d.get("level_min"))
    if lv is not None:
        e["lv"] = int(lv)
    if k == "q" and _num(d.get("min_level")) is not None:
        e["min"] = int(d["min_level"])
    if k == "g":
        loc = _first_loc(d)
        if not loc and _num(d.get("ui_map_id")) and _num(d.get("x")) is not None and _num(d.get("y")) is not None:
            loc = (int(d["ui_map_id"]), round(float(d["x"]), 1), round(float(d["y"]), 1))   # local_place 시설 NPC
        if loc:
            e["map"], e["x"], e["y"] = loc
    return e


def _recipe_ents(x: dict):
    """local_recipe 응답(kind:"recipe")의 엔티티. ID 필드가 spell_id 이고 product/reagents/taught_by_items/
    learn.teach_item 은 kind 없는 {id, name_ko} 라 부모 키 이름으로 종류를 정한다.
    모드: id·이름(본문 + candidates[{spell_id,..}]), profession 목록(recipes[], training_ranks[].teach_item)."""
    def sp(d, rc=False):          # rc: 제작법 주문 표식(_rc). build_candidates 가 같은 이름의 결과 아이템에 양보시킨다
        if isinstance(d, dict) and isinstance(d.get("spell_id"), int):
            e = _ent_from({**{k: v for k, v in d.items() if k != "level"}, "id": d["spell_id"]}, "spell")
            if e and rc:
                e["_rc"] = True
            return e

    def it(d):
        if isinstance(d, dict) and not d.get("missing"):
            return _ent_from({k: v for k, v in d.items() if k != "level"}, "item")

    def brief(kind, ident, d=None):          # {id, name_ko, name_en} 만 쓴다(level 등은 종류 의미가 달라 제외)
        if isinstance(ident, int) and not isinstance(ident, bool):
            return _ent_from({"id": ident, **{k: v for k, v in (d or {}).items() if k in ("name_ko", "name_en")}}, kind)

    def npc(d):                 # {npc: id, name_ko, name_en, loc:[{ui_map_id,x,y}]}: 위치까지 수집(local_recipe_range, training_ranks)
        if isinstance(d, dict) and isinstance(d.get("npc"), int) and not isinstance(d.get("npc"), bool):
            return _ent_from({"id": d["npc"], **{k: v for k, v in d.items() if k in ("name_ko", "name_en", "loc")}}, "npc")

    def quest_tree(q):          # 단계 습득 퀘스트와 앞 퀘스트(preceded_by), 그 시작 NPC(starters)
        out = [brief("quest", q.get("id"), q)]
        out += [npc(n) for n in q.get("starters") or []]
        for pq in q.get("preceded_by") or []:
            if isinstance(pq, dict):
                out += quest_tree(pq)
        return out

    out = [sp(x, True)]
    for key in ("recipes", "candidates"):
        out += [sp(r, True) for r in x.get(key) or [] if isinstance(r, dict)]
    for r in x.get("recipes") or []:                       # profession 목록: 이름 없는 product_item_id, 구간 도구의 도안 id
        if isinstance(r, dict):
            out.append(brief("item", r.get("product_item_id")))
            for tid in r.get("taught_by_items") or []:
                out.append(brief("item", tid))
    learn = x.get("learn") if isinstance(x.get("learn"), dict) else {}
    for v in learn.get("vendors") or []:                   # 도안 판매 NPC: {npc: id, name_ko, name_en, loc}
        out.append(npc(v))
    for q in learn.get("quests") or []:
        if isinstance(q, dict):
            out.append(brief("quest", q.get("id"), q))
    out.append(it(x.get("product")))
    for key in ("reagents", "taught_by_items"):
        out += [it(r) for r in x.get(key) or []]
    out.append(it((x.get("learn") or {}).get("teach_item") if isinstance(x.get("learn"), dict) else None))
    for r in x.get("training_ranks") or []:                # 숙련 단계: 단계 주문, 교본, 퀘스트
        if isinstance(r, dict):
            out += [sp(r), it(r.get("teach_item")), it(r.get("book_item"))]
            out += [npc(v) for v in r.get("vendors") or []]            # 책 판매 NPC(위치 포함)
            for q in r.get("quests") or []:                            # 퀘스트, 시작 NPC, 앞 퀘스트
                if isinstance(q, dict):
                    out += quest_tree(q)
    return [e for e in out if e]


# kind 없는 행: 부모 키 이름으로 종류를 정한다. local_mcp 가 kind 를 줄여 빼는 응답이 이렇다(탈것 mounts[]·sold_by[], NPC sells[],
# 퀘스트 acquire[].item·methods[].reagents[], npc_absent 의 npc·quests[], 교관 응답의 vendors·starters·preceded_by 등).
# 모델이 이런 행의 ID 를 {i:ID} {g:ID} 로 쓰면 확인된 ID 로 인정해야 finalize_refs 가 지우지 않는다. 이름 공간이 다른 id(지역, 인카운터, 후보 목록의
# 지역 id 등)가 섞이지 않게 키를 이 표에 있는 것으로만 한정한다. 행에 kind 가 있으면 이 표를 쓰지 않는다(kind:"object" 등은 토큰이 없다).
_ROW_KIND = {"mounts": "item", "sells": "item", "items": "item", "reagents": "item", "teach_item": "item", "book_item": "item",
             "taught_by_items": "item", "item": "item",
             "sold_by": "npc", "drop_from": "npc", "vendors": "npc", "starters": "npc", "enders": "npc", "npc": "npc",
             "quests": "quest", "preceded_by": "quest",
             "ranks": "spell", "racial_abilities": "spell", "skills": "spell"}
_ROW_ID = {"npc": ("id", "npc"), "spell": ("spell_id",)}     # 종류별 id 키(기본 id)


def _row_ent(row: dict, kind: str):
    """kind 없는 행 → 엔티티. id 와 이름(name_ko/name_en)이 있어야 하고, 아이템 목록 `items` 는 템 레벨 열이 있는 행만 인정한다(퀘스트 행이 섞인 같은 이름의 목록이 있다)."""
    ident = next((row[k] for k in _ROW_ID.get(kind, ("id",)) if isinstance(row.get(k), int) and not isinstance(row.get(k), bool)), None)
    if ident is None or not (row.get("name_ko") or row.get("name_en")):
        return None
    keep = {"id": ident, **{k: row[k] for k in ("name_ko", "name_en") if row.get(k)}}
    if kind == "quest":
        keep.update({k: row[k] for k in ("level", "min_level") if k in row})
    elif kind == "npc" and isinstance(row.get("loc"), list):
        keep["loc"] = row["loc"]
    return _ent_from(keep, {"item": "item", "npc": "npc", "quest": "quest", "spell": "spell"}[kind])


def _dungeon_ents(x: dict):
    """local_dungeon 응답의 encounters[].loot[]({id, name_ko, ...}, kind 없음)을 아이템으로. encounters[].id 는
    인카운터 id, npc_ids 는 이름 없는 id 라 수집하지 않는다."""
    out = []
    for enc in x.get("encounters") or []:
        for it in (enc.get("loot") or []) if isinstance(enc, dict) else []:
            if isinstance(it, dict):
                out.append(_ent_from({k: v for k, v in it.items() if k != "level"}, "item"))
    return [e for e in out if e]


def harvest_local(body, store: dict) -> None:
    """wowlocal(local_mcp.py) 도구 결과(JSON 문자열)에서 퀘스트/NPC/아이템을 store(`q:<id>`, `g:<id>`, `i:<id>`)에
    모은다. 이미 있는 항목은 빈 필드만 채운다(wowdb 값을 덮지 않는다). 다른 형식이면 아무것도 하지 않는다."""
    try:
        o = json.loads(body) if isinstance(body, str) else body
    except (TypeError, ValueError):
        return
    src = str(o.get("source") or "") if isinstance(o, dict) else ""
    if "QuestieDB" not in src and "wago.tools" not in src:     # local_place/local_spell 은 wago.tools 로 시작한다
        return
    seen = [0]
    root_kind = o.get("kind") if isinstance(o, dict) else None

    def put(e):
        key = f"{e['k']}:{e['id']}"
        cur = store.get(key)
        if cur is None:
            store[key] = e
        else:
            for f, v in e.items():
                if f not in cur or cur.get(f) in (None, ""):
                    cur[f] = v

    def walk(x, depth=0, key=None):
        if depth > 6 or seen[0] > 400:
            return
        if isinstance(x, list):
            for y in x:
                walk(y, depth + 1, key)
        elif isinstance(x, dict):
            seen[0] += 1
            kind = x.get("kind")
            rk = _ROW_KIND.get(key) if kind is None else None
            if key == "candidates" and kind is None and root_kind == "npc_absent":   # candidates 는 응답마다 id 이름 공간이 다르다(지역, 주문 등)
                rk = "npc"
            if rk and not (key == "items" and "item_level" not in x):
                e = _row_ent(x, rk)
                if e:
                    put(e)
            if kind in ("recipe", "recipe_range") and depth == 0:
                for e in _recipe_ents(x):
                    put(e)
            if kind == "dungeon" and depth == 0:
                for e in _dungeon_ents(x):
                    put(e)
            if kind in _KIND and isinstance(x.get("data"), dict):   # local_get: {kind, data:{...}}
                e = _ent_from(x["data"], kind)
                if e:
                    put(e)
            elif kind in _KIND:
                e = _ent_from(x, kind)
                if e:
                    put(e)
            npcs = x.get("npcs")
            if isinstance(npcs, list):                       # local_place 시설: {id, name_ko, ui_map_id, x, y} (kind 없음)
                for n in npcs:
                    if isinstance(n, dict) and "kind" not in n:
                        e = _ent_from(n, "npc")
                        if e:
                            put(e)
            near = x.get("results")
            if x.get("nearest") and isinstance(near, list):   # local_distance(nearest): {npc, name, title, ui_map_id, x, y} (id·kind 없음)
                for n in near:
                    if isinstance(n, dict) and isinstance(n.get("npc"), int) and n.get("name"):
                        e = _ent_from({"id": n["npc"], "name_ko": n["name"], "ui_map_id": n.get("ui_map_id"),
                                       "x": n.get("x"), "y": n.get("y")}, "npc")
                        if e:
                            put(e)
            for k, v in x.items():
                if isinstance(v, (list, dict)):
                    # local_place 의 quests_started.sample 은 퀘스트 행이다(키 이름이 sample 이라 부모 키로 알 수 없다)
                    walk(v, depth + 1, "quests" if k == "sample" and key == "quests_started" else k)
    walk(o)


# ---------------------------------------------------------------- 후보와 치환
# 로컬 사전(전체 기술·아이템) 후보에서 제외할 흔한 일반어 (2~3글자 일반 명사와 겹치는 이름)
STOPWORDS = {"공격", "방어", "치유", "회복", "보호", "보호막", "사냥", "채집", "낚시", "요리", "응급치료", "물약", "음식",
             "음료", "화살", "총알", "가방", "반지", "목걸이", "망토", "장갑", "장화", "허리띠", "투구", "갑옷", "방패",
             "지팡이", "단검", "도끼", "철퇴", "검", "활", "총", "마법", "주문", "기술", "특성", "탈것", "부활", "변신",
             "은신", "도약", "돌진", "질주", "명상", "기도", "축복", "저주", "독", "독약", "붕대", "약초", "광석", "가죽",
             "옷감", "보석", "열쇠", "횃불", "물", "빵", "고기", "생선", "얼음", "화염", "냉기", "비전", "신성", "암흑",
             "자연", "번개", "폭풍", "그림자", "빛"}


class Cands(dict):
    """{한글 이름: (key, ent)}. blockers 는 모호해서 후보에서 뺀 이름이다. 더 긴 이름 안의 짧은 이름이 링크되지 않게 한다."""
    blockers: frozenset = frozenset()


def build_candidates(log_quests=(), entities: dict | None = None, gear=(), bags=(), local=(), chain=()) -> dict:
    """{한글 이름: (key, ent)}. 모호한 이름은 넣지 않는다.
    우선순위: 퀘스트 로그 0 > 장비 1 > 가방 2 > 이번 질의 도구 결과 3 > 로컬 사전 4 (같은 순위 안에서 모호하면 제외)."""
    by_name: dict = {}

    def add(name, key, ent, prio):
        if not isinstance(name, str):
            return
        name = name.strip()
        if len(name) < 2 or not _HANGUL.search(name) or "{" in name or "}" in name:
            return
        if prio >= 4 and (len(_HANGUL.findall(name)) < 3 or name.replace(" ", "") in STOPWORDS):
            return  # 로컬 사전은 일반어 오탐을 줄이려고 한글 3자 이상만
        by_name.setdefault(name, {}).setdefault(prio, {})[key] = ent
    for q in log_quests or ():
        if not isinstance(q, dict) or not isinstance(q.get("id"), int):
            continue
        ent = {"k": "q", "id": q["id"], "ko": q.get("title")}
        if isinstance(q.get("lv"), int):
            ent["lv"] = q["lv"]
        add(q.get("title"), f"q:{q['id']}", ent, 0)
    for name, key, e in chain or ():  # 위키 체인 단계 이름: 진행 중 퀘스트 다음 순위
        add(name, key, e, 0.5)
    for e in gear or ():
        if isinstance(e, dict) and e.get("k") == "i" and e.get("ko"):
            add(e["ko"], f"i:{e['id']}", e, 1)
    for e in bags or ():
        if isinstance(e, dict) and e.get("k") == "i" and e.get("ko"):
            add(e["ko"], f"i:{e['id']}", e, 2)
    for key, e in (entities or {}).items():
        if isinstance(e, dict) and e.get("k") in ("q", "g", "i", "s") and e.get("ko"):
            add(e["ko"], key, e, 3)
    for name, key, e in local or ():
        add(name, key, e, 4)
    out = Cands()
    block = set()
    for name, prios in by_name.items():
        best = prios[min(prios)]
        if len(best) > 1:      # 제작법 주문(_rc)과 같은 이름의 결과 아이템이 겹치면 아이템을 우선한다(다른 충돌은 그대로 모호)
            rest = {k: e for k, e in best.items() if not (k.startswith("s:") and e.get("_rc"))}
            if len(rest) < len(best) and any(k.startswith("i:") for k in rest):
                best = rest
        if len(best) == 1:               # 유일하게 매핑될 때만
            (key, ent), = best.items()
            out[name] = (key, {a: b for a, b in ent.items() if a != "_rc"} if "_rc" in ent else ent)
        else:
            block.add(name)
    out.blockers = frozenset(block)
    return out


def link_text(text: str, cands: dict) -> tuple[str, list]:
    """토큰 밖의 정확히 일치하는 한글 이름을 토큰으로 바꾼다. 반환은 (새 텍스트, 새로 넣은 key 목록)."""
    if not cands or not isinstance(text, str):
        return text, []
    names = sorted(cands, key=len, reverse=True)
    pat = re.compile("(?P<q>['\"‘“「]?)(?P<n>" + "|".join(re.escape(n) for n in names) + ")(?P<c>['\"’”」]?)")
    block = getattr(cands, "blockers", None) or ()
    bpat = re.compile("|".join(re.escape(n) for n in sorted(block, key=len, reverse=True))) if block else None
    out, added, pos, prev_key = [], [], 0, None
    for m in list(TOKEN_RE.finditer(text)) + [None]:
        seg_end = m.start() if m else len(text)
        seg = text[pos:seg_end]

        spans = [b.span() for b in bpat.finditer(seg)] if bpat else []

        def sub(mm, seg=seg, prev_key=prev_key, spans=spans):
            if any(a <= mm.start("n") and mm.end("n") <= b for a, b in spans):
                return mm.group(0)                  # 모호한 더 긴 이름('의식용 X') 안의 짧은 이름
            key, _ent = cands[mm.group("n")]
            q, c = mm.group("q"), mm.group("c")
            # 같은 id 토큰이 바로 앞에 있으면(모델이 토큰 + 이름을 함께 쓴 경우) 그대로 둔다
            if prev_key == key and not seg[:mm.start()].strip(" '\"‘“「"):
                return mm.group(0)
            added.append(key)
            if q and c and _PAIRS.get(q) == c:  # 짝이 맞는 따옴표는 지운다
                return "{" + key + "}"
            return q + "{" + key + "}" + c
        out.append(pat.sub(sub, seg))
        if m:
            out.append(m.group(0))
            prev_key = f"{m.group(1)}:{m.group(2).strip()}"
            pos = m.end()
    return "".join(out), added


def _rkey(r: dict) -> str | None:
    if not isinstance(r, dict) or not r.get("k"):
        return None
    if r["k"] == "m":
        return map_key(r.get("n"), r.get("x"), r.get("y"))
    return f"{r['k']}:{r.get('id')}" if r.get("id") is not None else None


def phrases(lines, glued: bool = False) -> set:
    """한글 단어 1~4개 연속 구절(마지막 단어의 조사 1~2자 뗀 형태 포함). 로컬 사전 조회용.
    glued=True 면 마지막 단어의 꼬리 3자를 뗀 형태만 돌려준다(토큰이 지워져 '마구는이며'처럼 붙은 경우의 보조 구절)."""
    out = set()
    for ln in lines or ():
        plain = TOKEN_RE.sub(" ", ln if isinstance(ln, str) else "")
        for chunk in re.split(r"[^가-힣A-Za-z0-9'\- ]+", plain):
            words = [w for w in chunk.split() if _HANGUL.search(w)]
            for i in range(len(words)):
                for n in range(1, 5):
                    if i + n > len(words):
                        break
                    ph = " ".join(words[i:i + n])
                    last = words[i + n - 1]
                    if not glued:
                        out.add(ph)
                    for cut in ((3,) if glued else (1, 2)):
                        if len(last) > cut + 1:
                            out.add(" ".join(words[i:i + n - 1] + [last[:-cut]]))
    return out


def _parse_map_token(val: str, map_index: dict | None):
    m = re.match(r"^(?P<n>[^@]{1,40})@(?P<x>\d{1,3}(?:\.\d+)?),(?P<y>\d{1,3}(?:\.\d+)?)$", val.strip())
    if not m:
        return None
    ids = (map_index or {}).get(_norm(m.group("n"))) or set()
    e = {"k": "m", "n": m.group("n"), "ko": m.group("n"), "x": round(float(m.group("x")), 1),
         "y": round(float(m.group("y")), 1)}
    if len(ids) == 1:
        e["map"] = next(iter(ids))
    return e


_EN_SEQ = re.compile(r"[A-Z][A-Za-z'\-]*(?:\s+(?:and|of|the|[A-Z][A-Za-z'\-]*)){0,5}")


def english_phrases(lines) -> set:
    """답 속 영어 이름 후보(대문자로 시작하는 낱말 연속과 그 부분 구절). 토큰 안은 제외."""
    out = set()
    for ln in lines or ():
        plain = TOKEN_RE.sub(" ", ln if isinstance(ln, str) else "")
        for m in _EN_SEQ.finditer(plain):
            words = m.group(0).split()
            for i in range(len(words)):
                for j in range(i + 1, len(words) + 1):
                    ph = " ".join(words[i:j])
                    if len(ph) >= 5 and words[j - 1].lower() not in ("and", "of", "the"):
                        out.add(ph)
    return out


def link_fuzzy(text: str, entities: dict | None, protect=()) -> tuple[str, list]:
    """이번 질의 도구 결과의 NPC 이름(한글 4자 이상)과 한 글자만 다른 구절을 그 NPC 토큰으로 바꾼다(모델 철자 오류 보정).
    한 구절이 둘 이상의 NPC 와 한 글자 차이로 맞으면 건드리지 않는다. 뒤에 조사가 붙어도 이름 길이만큼만 비교한다.
    protect: 더 긴 후보 이름(아이템·기술 등). 그 이름 안에 든 구절은 철자 오류 보정 대상이 아니다(최장 일치 우선)."""
    names: dict = {}
    for key, e in (entities or {}).items():
        if isinstance(e, dict) and e.get("k") == "g" and isinstance(e.get("ko"), str):
            ko = e["ko"].strip()
            if len(re.findall(r"[가-힣]", ko)) >= 4 and re.fullmatch(r"[가-힣 ]+", ko):
                names.setdefault(ko, set()).add(key)
    names = {k: v for k, v in names.items() if len(v) == 1}
    if not names or not isinstance(text, str):
        return text, []
    pats = []
    for ko in names:
        alts = [re.escape(ko[:i]) + "[가-힣]" + re.escape(ko[i + 1:]) for i, ch in enumerate(ko) if ch != " "]
        pats.append("(?:" + "|".join(alts) + ")")
    pat = re.compile("(?<![가-힣])(?:" + "|".join(pats) + ")")
    added = []
    prot = re.compile("|".join(re.escape(n) for n in sorted({p for p in protect if isinstance(p, str) and len(p) >= 2},
                                                           key=len, reverse=True))) if protect else None
    spans: list = []

    def sub(m):
        w = m.group(0)
        if any(a <= m.start() and m.end() <= b for a, b in spans):
            return w
        hits = [ko for ko in names if len(ko) == len(w) and ko != w
                and sum(1 for a, b in zip(ko, w) if a != b) == 1]
        if len(hits) != 1 or w in names:
            return w
        key = next(iter(names[hits[0]]))
        added.append(key)
        return "{" + key + "}"
    out, pos = [], 0
    for m in list(TOKEN_RE.finditer(text)) + [None]:
        seg = text[pos:(m.start() if m else len(text))]
        spans[:] = [b.span() for b in prot.finditer(seg)] if prot else []
        out.append(pat.sub(sub, seg))
        if m:
            out.append(m.group(0))
            pos = m.end()
    return "".join(out), added


def link_english(text: str, en_cands: dict) -> tuple[str, list]:
    """토큰 밖의 정확히 일치하는 영어 이름을 토큰으로 바꾼다(대소문자 무시, 낱말 경계). en_cands: {소문자 영어: (key, ent)}."""
    if not en_cands or not isinstance(text, str):
        return text, []
    pat = re.compile(r"(?<![A-Za-z0-9])(" + "|".join(re.escape(n) for n in sorted(en_cands, key=len, reverse=True))
                     + r")(?![A-Za-z0-9])", re.I)
    out, added, pos = [], [], 0
    for m in list(TOKEN_RE.finditer(text)) + [None]:
        seg = text[pos:(m.start() if m else len(text))]

        def sub(mm):
            key, _e = en_cands[mm.group(1).lower()]
            added.append(key)
            return "{" + key + "}"
        out.append(pat.sub(sub, seg))
        if m:
            out.append(m.group(0))
            pos = m.end()
    return "".join(out), added


def fit_refs(lines: list, order: list, ents: dict, limit: int):
    """refs 상한(limit)을 넘는 토큰 처리. 퀘스트·NPC·아이템·기술(g/q/i/s)을 지도 지점(m)보다 먼저, 각각 줄 등장 순으로 limit 개까지 남기고,
    남은 자리를 m 에 준다. 넘친 g/q/i/s 토큰은 refs 가 없어 화면에서 이름이 비므로 평문 이름(한글 이름, 없으면 영어 이름)으로 바꾼다.
    넘친 m 토큰은 그대로 둔다(애드온이 refs 가 없으면 아이콘과 이름만 그린다: Chat/Refs.lua renderMapToken).
    이름을 모르는 토큰도 그대로 둔다. 반환: (새 lines, refs 에 넣을 key 순서)."""
    first = [k for k in order if not k.startswith("m:")][:limit]
    keep = set(first) | set([k for k in order if k.startswith("m:")][:max(0, limit - len(first))])
    plain = {}
    for k in order:
        if k in keep or k.startswith("m:"):
            continue
        name = ((ents.get(k) or {}).get("ko") or (ents.get(k) or {}).get("n") or "").strip()
        if name:
            plain[k] = name

    def sub(m):
        return plain.get(f"{m.group(1)}:{m.group(2).strip()}", m.group(0))
    lines = [TOKEN_RE.sub(sub, ln) if isinstance(ln, str) else ln for ln in lines]
    return lines, [k for k in order if k in keep]


def apply(res: dict, log_quests=(), entities: dict | None = None, limit: int = REFS_MAX,
          map_index: dict | None = None, cur_map=None, gear=(), bags=(), local_lookup=None, chain=(),
          en_lookup=None, cur_zone=None, npc_lookup=None) -> dict:
    """lines 에 엔티티 자동 링크(영어 이름, 철자 오류, 한글 이름), 토큰과 중복되는 이름·레벨·좌표 정리,
    지역(좌표) 지도 링크를 적용하고 refs(lines 등장 순, 최대 limit)와 entities_used 를 다시 만든다."""
    if not res.get("lines"):
        return res
    used = dict(res.get("entities_used") or {})
    lines = list(res["lines"])
    local = ()
    if local_lookup is not None:
        try:
            ph = phrases(lines)
            if len(ph) < LOOKUP_PHRASES_MAX:   # 보조 구절은 기본 구절을 밀어내지 않는 범위에서만(조회기는 400개를 넘으면 앞에서부터 자른다)
                ph |= set(sorted(phrases(lines, glued=True) - ph)[:LOOKUP_PHRASES_MAX - len(ph)])
            local = local_lookup(ph) or ()
        except Exception:
            local = ()
    cands = build_candidates(log_quests, entities, gear, bags, local, chain)
    if en_lookup is not None:
        try:
            en = {n.lower(): (k, e) for n, k, e in (en_lookup(english_phrases(lines)) or ())}
        except Exception:
            en = {}
        if en:
            ent_en = {k: e for k, e in en.values()}
            new = []
            for ln in lines:
                t, a = link_english(ln, en)
                new.append(t)
                for k in a:
                    used.setdefault(k, dict(ent_en[k]))
            lines = new
    if entities:
        new = []
        for ln in lines:
            t, a = link_fuzzy(ln, entities, protect=cands)
            new.append(t)
            for k in a:
                used.setdefault(k, dict(entities[k]))
        lines = new
    if cands:
        ent_by_key = {k: e for k, e in cands.values()}
        new = []
        for ln in lines:
            t, a = link_text(ln, cands)
            new.append(t)
            for k in a:
                used.setdefault(k, dict(ent_by_key[k]))
        lines = new
    old = {}
    for r in res.get("refs") or []:
        k = _rkey(r)
        if k:
            old[k] = r
    ents = {**used, **old}
    conf: list = []
    lines = [_drop_known_coords(_drop_dup_paren(cleanup_line(ln, ents, conf)), ents) for ln in lines]
    if conf:
        res["link_conflict"] = (res.get("link_conflict") or []) + conf
    if map_index:
        new = []
        for ln in lines:
            t, added = link_maps(ln, map_index, cur_map, ents)
            new.append(t)
            for k, e in added:
                used.setdefault(k, e)
        lines = new
    lines = [dedupe_refs(tidy_map_phrases(strip_plain_coords(ln, cur_zone))) for ln in lines]     # 남은 좌표 숫자와 위치 설명 군더더기 정리(위치는 아이콘 하나)
    lines = [ln for ln in lines if not is_empty_item(ln)]     # 좌표를 지운 자리에 표지만 남은 항목('· ')은 버린다
    for ln in lines:  # 모델이 직접 쓴 지도 토큰도 refs 로
        for m in TOKEN_RE.finditer(ln):
            if m.group(1) == "m":
                key = f"m:{m.group(2).strip()}"
                if key not in used and key not in old:
                    e = _parse_map_token(m.group(2), map_index)
                    if e:
                        used[key] = e
    res["entities_used"] = used
    order = []
    for ln in lines:
        for m in TOKEN_RE.finditer(ln):
            key = f"{m.group(1)}:{m.group(2).strip()}"
            if key not in order and (key in old or key in used):
                order.append(key)
    if len(order) > limit:     # 애드온이 받는 refs 는 limit(A.REF_MAX=16)개까지: 넘치는 토큰은 refs 없는 토큰이 아니라 평문 이름으로
        lines, order = fit_refs(lines, order, {k: (old.get(k) or used[k]) for k in order}, limit)
    res["lines"] = lines
    res["refs"] = [dict(old.get(k) or used[k]) for k in order][:limit]
    enrich_npc_refs(res, npc_lookup)
    return res


# ---------------------------------------------------------------- NPC 종류·툴팁 필드 (docs/11 33절)
NPC_FIELDS = ("nk", "cl", "lx", "sub", "dg", "dk")      # 선택 필드. 값이 없으면 키를 싣지 않는다
NPC_ENTRANCE_LOC = "entrance"                           # 던전 보스에 좌표가 없을 때 입구를 좌표로 쓰면 loc 가 이 값(툴팁이 '입구'라고 쓴다)


def enrich_npc_refs(res: dict, lookup) -> dict:
    """res 의 refs 와 entities_used 안 NPC(k='g')에 종류(nk)·등급(cl)·최대 레벨(lx)·직책(sub)·던전(dg, dk)과 레벨(lv, 없을 때만),
    좌표가 없는 던전 보스의 입구 좌표(map/x/y, loc='entrance')를 채운다. lookup(ids) -> {id: info} (localdb.npc_info).
    이미 있는 값은 덮지 않고, 유효하지 않은 lv(1~100 밖)는 lookup 과 무관하게 버린다. lookup 이 없거나 실패하면 그 밖에는 아무것도 바꾸지 않는다."""
    ents = [e for e in res.get("refs") or [] if isinstance(e, dict)] +         [e for e in (res.get("entities_used") or {}).values() if isinstance(e, dict)]
    for e in ents:     # 자리표시 레벨(9999)은 lookup 이 없어도 버린다
        if e.get("k") == "g" and "lv" in e and not (isinstance(e["lv"], int) and 1 <= e["lv"] <= 100):
            e.pop("lv")
    if lookup is None:
        return res
    ids = {e["id"] for e in ents if e.get("k") == "g" and isinstance(e.get("id"), int) and not isinstance(e.get("id"), bool)}
    if not ids:
        return res
    try:
        info = lookup(sorted(ids)) or {}
    except Exception:
        return res
    for e in ents:
        if e.get("k") != "g" or not isinstance(info.get(e.get("id")), dict):
            continue
        inf = info[e["id"]]
        if "lv" not in e and "lv" in inf:
            e["lv"] = inf["lv"]
        for f in NPC_FIELDS:
            if f in inf and f not in e:
                e[f] = inf[f]
        entr = inf.get("entr")
        if entr and not any(f in e for f in ("map", "x", "y")):     # 좌표는 묶음으로만(지도 섞임 방지)
            e["map"], e["x"], e["y"], e["loc"] = entr[0], entr[1], entr[2], NPC_ENTRANCE_LOC
    return res


# ---------------------------------------------------------------- 지역(좌표) → 지도 지점 토큰 {m:이름@x,y}
def _fmt(v) -> str:
    return "%.1f" % round(float(v), 1)


def map_key(name, x, y) -> str:
    return f"m:{name}@{_fmt(x)},{_fmt(y)}"


_NUMC = r"\d{1,3}(?:\.\d+)?"
_MAP_PAREN = re.compile(r"\(\s*(?P<pre>(?:[가-힣]+\s){0,2}[가-힣]+)\s+(?P<x>" + _NUMC + r")\s*,\s*(?P<y>" + _NUMC + r")\s*\)")
_MAP_AFTER = re.compile(r"(?P<pre>(?:[가-힣]+\s){0,2}[가-힣]+)\s*(?:\(\s*(?:좌표\s*)?(?:약\s*)?(?P<x1>" + _NUMC +
                        r")\s*,\s*(?P<y1>" + _NUMC + r")\s*\)|\s(?P<x2>" + _NUMC + r")\s*,\s*(?P<y2>" + _NUMC +
                        r")(?![\d.]))")


_PARTICLE_END = re.compile(r"[은는이가을를의에도와과로]$")
_MAP_ID = re.compile(r"(?P<pre>(?:[가-힣]+\s)?[가-힣]+)\s*\(\s*(?:지도\s*(?:ID\s*)?(?P<i1>\d{3,5})|(?P<i2>\d{3,5})\s*번?\s*지도)\s*,\s*"
                     r"(?P<x>" + _NUMC + r")\s*,\s*(?P<y>" + _NUMC + r")\s*\)")
_NAME_XY = re.compile(r"(?P<pre>(?:[가-힣]+\s)?[가-힣]+)\s*\(\s*(?P<x>" + _NUMC + r")\s*,\s*(?P<y>" + _NUMC + r")\s*\)")


def _name_of(pre: str) -> tuple[str, str]:
    """괄호 앞 구절을 (앞부분, 이름)으로 나눈다. 앞 낱말이 조사로 끝나면 마지막 낱말만 이름으로 본다."""
    w = pre.split()
    if len(w) == 2 and not _PARTICLE_END.search(w[0]):
        return "", " ".join(w)
    return " ".join(w[:-1]), w[-1]


def link_maps(line: str, index: dict, cur_map=None, ents: dict | None = None) -> tuple[str, list]:
    """`지역명(좌표 약 x, y)`, `지역명 x, y`, `(지역명 x, y)` 를 `{m:지역명@x,y}` 로. 지역명은 index
    ({정규화한 한글 이름: {uiMapID,...}})에서 유일하게(또는 현재 지도로) 정해질 때만. 이 줄의 다른 토큰과 좌표가
    같은데 지도가 다르면(문장이 다른 곳을 가리킴) 바꾸지 않는다."""
    if not index or not isinstance(line, str):
        return line, []
    tok_xy = []
    for m in TOKEN_RE.finditer(line):
        e = (ents or {}).get(f"{m.group(1)}:{m.group(2).strip()}") or {}
        if e.get("x") is not None and e.get("y") is not None:
            tok_xy.append((e.get("map"), _fmt(e["x"]), _fmt(e["y"])))
    added: list = []

    def resolve(pre: str):
        words = pre.split()
        for n in (3, 2, 1):
            if len(words) < n:
                continue
            name = " ".join(words[-n:])
            ids = index.get(_norm(name))
            if not ids:
                continue
            ids = set(ids)
            if len(ids) > 1:
                if cur_map in ids:
                    ids = {cur_map}
                else:
                    return None
            return " ".join(words[:-n]), name, next(iter(ids))
        return None

    def make(prefix, name, mid, x, y, original):
        try:
            fx, fy = float(x), float(y)
        except ValueError:
            return original
        if not (0 <= fx <= 100 and 0 <= fy <= 100):
            return original
        if any(tx == _fmt(fx) and ty == _fmt(fy) and tm != mid for tm, tx, ty in tok_xy):
            return original
        key = map_key(name, fx, fy)
        added.append((key, {"k": "m", "n": name, "ko": name, "map": mid, "x": round(fx, 1), "y": round(fy, 1)}))
        return (prefix + " " if prefix else "") + "{" + key + "}"

    def sub_paren(mm):
        r = resolve(mm.group("pre"))
        if not r or r[0]:  # 괄호 안 앞부분이 지명이 아니면 손대지 않는다
            return mm.group(0)
        _, name, mid = r
        return make("", name, mid, mm.group("x"), mm.group("y"), mm.group(0))

    def sub_after(mm):
        r = resolve(mm.group("pre"))
        if not r:
            return mm.group(0)
        prefix, name, mid = r
        return make(prefix, name, mid, mm.group("x1") or mm.group("x2"), mm.group("y1") or mm.group("y2"),
                    mm.group(0))

    known_ids = {i for v in index.values() for i in v}
    last_id = [None]

    def sub_id(mm):
        mid = int(mm.group("i1") or mm.group("i2"))
        if mid not in known_ids:
            return mm.group(0)
        prefix, name = _name_of(mm.group("pre"))
        r = make(prefix, name, mid, mm.group("x"), mm.group("y"), mm.group(0))
        if r != mm.group(0):
            last_id[0] = mid
        return r

    def sub_name(mm):                       # `오브젝트 이름(x, y)`: 같은 줄에서 앞서 밝힌 지도로
        if last_id[0] is None:
            return mm.group(0)
        prefix, name = _name_of(mm.group("pre"))
        return make(prefix, name, last_id[0], mm.group("x"), mm.group("y"), mm.group(0))

    out, pos = [], 0
    for m in list(TOKEN_RE.finditer(line)) + [None]:
        seg = line[pos:(m.start() if m else len(line))]
        seg = _MAP_ID.sub(sub_id, seg)
        seg = _MAP_PAREN.sub(sub_paren, seg)
        seg = _MAP_AFTER.sub(sub_after, seg)
        seg = _NAME_XY.sub(sub_name, seg)
        out.append(seg)
        if m:
            out.append(m.group(0))
            pos = m.end()
    return "".join(out), added


# ---------------------------------------------------------------- 중복 정보 정리 (토큰이 이름·레벨·위치를 이미 표시)
_NUM = r"\d{1,2}(?:\.\d+)?"
_PAREN_AFTER = re.compile(r"\s*\(\s*([^()]{0,40}?)\s*\)")
_LV = re.compile(r"^(?:Lv\.?|레벨)\s*(\d{1,3})$", re.I)
_COORD_IN = re.compile(r"^(?:(?:좌표\s*)?약\s*)?(?P<pre>[^\d(),]*?)\s*(?P<x>" + _NUM + r")\s*,\s*(?P<y>" + _NUM + r")$")
_COORD_ANY = re.compile(r"(?P<place>[가-힣A-Za-z]+(?:\s[가-힣A-Za-z]+)?)?\s*"
                        r"(?:\(\s*(?:좌표\s*)?(?:약\s*)?(?P<x1>" + _NUM + r")\s*,\s*(?P<y1>" + _NUM + r")\s*\)"
                        r"|좌표\s*약\s*\(?\s*(?P<x2>" + _NUM + r")\s*,\s*(?P<y2>" + _NUM + r")\s*\)?)")
_CLAUSE_END = re.compile(r"(?<!\d)[.!?。](?!\d)|\{[siqg]:")  # 소수점은 문장 끝이 아니다


def _norm(s) -> str:
    return re.sub(r"\s+", "", str(s or "")).casefold()


def _same_xy(ent, x, y) -> bool:
    try:
        return ent.get("x") is not None and round(float(x), 1) == round(float(ent["x"]), 1) \
            and round(float(y), 1) == round(float(ent["y"]), 1)
    except (TypeError, ValueError):
        return False


def _tidy(s: str) -> str:
    s = re.sub(r"\(\s*\)", "", s)
    s = re.sub(r"(이고|이며|이고요),\s*(?=입니다|이에요|예요)", "", s)   # '근처이고, 입니다' → '근처입니다'
    s = re.sub(r",\s*(?=[.!?](?!\d))", "", s)   # ', .' 처럼 지운 자리에 남은 쉼표만(줄 끝 쉼표는 원문 보존)
    s = re.sub(r"\s+([,.!?)])", r"\1", s)
    s = re.sub(r"[ \t]{2,}", " ", s)
    return s.strip()


_ID_NOTE = re.compile(r"(?:주문|아이템|퀘스트|NPC|ID|id|spell|item)?\s*#?\d{3,}")


def _only_self_ref(inner: str, key: str, names: set) -> bool:
    """괄호 속이 같은 토큰, 같은 이름, 쉼표, `주문 123` 같은 식별자 표기뿐이면 True({s:818}({s:818}, 주문 1229737))."""
    t = TOKEN_RE.sub(lambda m: "" if f"{m.group(1)}:{m.group(2).strip()}" == key else m.group(0), inner)
    if TOKEN_RE.search(t):
        return False
    t = _ID_NOTE.sub("", t)
    parts = [x for x in re.split(r"[,，;/·]", t) if _norm(x)]
    if len(parts) == len(re.split(r"[,，;/·]", inner)):      # 아무것도 지우지 못했으면(이름만 있는 경우는 앞 분기가 처리)
        return False
    return all(_norm(x) in names for x in parts)


_PAREN_TOK = re.compile(r"\s*\(\s*(\{([siqg]):([^}]+)\})\s*[,，]?\s*\)")


def _drop_dup_paren(line: str) -> str:
    """같은 줄 앞쪽에 이미 있는 토큰만 담은 괄호 `( {i:1}, )` 를 지운다(영어 이름을 토큰으로 바꾼 뒤 남는 잔재)."""
    def sub(m):
        return "" if f"{{{m.group(2)}:{m.group(3)}}}" in line[:m.start()] else m.group(0)
    line = _PAREN_TOK.sub(sub, line)
    return re.sub(r"\s*\(\s*지도\s*(?:ID\s*)?\d+\s*\)", "", line)   # '(지도 1429)' 내부 번호는 사용자에게 의미가 없다


_COORD_SENT = re.compile(r"좌표는\s*\(\s*(" + _NUM + r")\s*,\s*(" + _NUM + r")\s*\)(?:이고|이며|이다|입니다)?[.]?\s*")


def _drop_known_coords(line: str, ents: dict) -> str:
    """`좌표는 (x, y)` 가 같은 줄 토큰의 좌표와 같으면 지운다(토큰이 위치 링크를 이미 가진다). 다른 문장에 있어도 적용."""
    toks = [ents.get(f"{m.group(1)}:{m.group(2).strip()}") or {} for m in TOKEN_RE.finditer(line)]
    toks = [e for e in toks if e.get("x") is not None]
    if not toks:
        return line

    def sub(m):
        return "" if any(_same_xy(e, m.group(1), m.group(2)) for e in toks) else m.group(0)
    return _COORD_SENT.sub(sub, line).strip()


# ---------------------------------------------------------------- 본문의 좌표 숫자 정리 (사용자 결정 2026-12-03)
# 좌표는 문장에 쓰지 않는다. 위치는 지도 토큰({m:이름@x,y}, {g:ID}, {q:ID})이 마우스 올림 툴팁과 클릭 지도 표시로 보여 준다.
# 앞의 link_maps 가 `지역명(x, y)` 를 토큰으로 바꾸고 남은 것만 여기서 정리한다. 게임 좌표는 소수점이 있으므로(예: 24.9, 49.0) 소수점이 있는 쌍만 좌표로 본다.
_C1 = r"\d{1,3}(?:\.\d{1,2})?"
_C_PAIR = r"(?P<x>" + _C1 + r")\s*,\s*(?P<y>" + _C1 + r")"
# 괄호 속 좌표: `(24.9, 44.5)`, `(붉은마루 산맥 24.9, 44.5)`, `(지도 1433, 24.9, 44.5)`
_PAREN_COORD = re.compile(r"[ \t]*\((?:[^()\d]{0,24}?[ \t])?(?:지도[ \t]*(?:ID[ \t]*)?\d{3,5}[ \t]*,[ \t]*)?" + _C_PAIR + r"[ \t]*\)")
# 문장 속 좌표: `목표 핀 64.5, 55.8`, `좌표는 71.6, 75.8`
_BARE_COORD = re.compile(r"(?P<lead>(?:목표[ \t]*)?(?:핀|좌표|위치)(?:은|는|이|가|도)?[ \t]*)" + _C_PAIR)
# 지도 ID 군더더기: `, 지도 ID 1433`, `(1433번 지도)`
_MAP_ID_TAIL = re.compile(r"[ \t]*[,(][ \t]*(?:지도[ \t]*(?:ID[ \t]*)?\d{3,5}|\d{3,5}[ \t]*번[ \t]*지도)[ \t]*\)?")
# 내부 지도 번호가 새어 나온 서술만: `같은 대륙 지도 1436`, `ui_map_id 1436`(`보물 지도 1234`, `지도 2024년 개정` 같은 일반 문장은 건드리지 않는다)
_MAP_ID_PHRASE = re.compile(r"(?:같은[ 	]*대륙[ 	]*지도[ 	]*(?:ID[ 	]*)?|ui_?map_?id[ 	]*[:=]?[ 	]*)\d{3,5}(?!\d)[ 	]*[,，]?[ 	]*", re.I)
_EMPTY_PAREN = re.compile(r"[ 	]*\([ 	]*\)")


def _has_decimal(x: str, y: str) -> bool:
    return "." in x or "." in y


def _in_range(x: str, y: str) -> bool:
    try:
        return 0 <= float(x) <= 100 and 0 <= float(y) <= 100
    except ValueError:
        return False


# 위치는 아이콘 하나로 보인다(사용자 결정 2026-12-03): 지도 토큰 앞뒤의 설명 군더더기를 걷어낸다.
#   `목표 핀은 {m:..}입니다.` -> `{m:..}.`   `지도 지점: {m:..}` -> `{m:..}`   `위치는 {m:..}이고` -> 그대로(뒤 문장이 이어지면 둔다)
_MAP_LEAD = re.compile(r"(?:목표[ \t]*)?(?:핀|지도[ \t]*지점|지점|위치)(?:은|는|이|가)?[ \t]*[:：]?[ \t]*(?=\{m:[^{}\n]{1,60}\})")
_MAP_TAIL = re.compile(r"(\{m:[^{}\n]{1,60}\})[ \t]*(?:입니다|이에요|예요|이다)(?=[.!]?[ \t]*$)")


def tidy_map_phrases(line: str) -> str:
    """지도 토큰 바로 앞의 `목표 핀은`, `지도 지점:` 같은 말과 줄 끝의 `입니다`를 지운다. 토큰은 화면에서 위치 아이콘 하나로 보이므로 설명이 군더더기다."""
    if not isinstance(line, str) or "{m:" not in line:
        return line
    line = _MAP_LEAD.sub("", line)
    line = _MAP_TAIL.sub(r"\1", line)
    return re.sub(r"[ \t]{2,}", " ", line).strip()


def strip_plain_coords(line: str, cur_zone: str | None = None) -> str:
    """본문에 남은 좌표 숫자를 없앤다. 괄호 속 좌표와 지도 ID 군더더기는 지우고, `핀 x, y` 처럼 문장에 쓴 좌표는 현재 지역 이름을 알면
    `핀 {m:지역@x,y}` 토큰으로 바꾼다(모르면 그대로 둔다). 토큰({...})의 내용은 건드리지 않는다. 소수점이 없는 쌍은 좌표로 보지 않는다."""
    if not isinstance(line, str) or not any(ch.isdigit() for ch in line):
        return line
    parts = re.split(r"(\{[^{}\n]{1,60}\})", line)       # 토큰은 그대로 두고 나머지 조각에만 적용
    out = []
    for p in parts:
        if p.startswith("{") and p.endswith("}"):
            out.append(p)
            continue

        def paren(m):
            x, y = m.group("x"), m.group("y")
            return "" if _has_decimal(x, y) and _in_range(x, y) else m.group(0)

        def bare(m):
            x, y = m.group("x"), m.group("y")
            if not (_has_decimal(x, y) and _in_range(x, y)) or not cur_zone:
                return m.group(0)
            return "{m:" + cur_zone + "@" + _fmt(x) + "," + _fmt(y) + "}"
        p = _PAREN_COORD.sub(paren, p)
        p = _BARE_COORD.sub(bare, p)
        p = _MAP_ID_TAIL.sub("", p)
        p = _EMPTY_PAREN.sub("", _MAP_ID_PHRASE.sub("", p)) if _MAP_ID_PHRASE.search(p) else p
        out.append(p)
    return re.sub(r"[ \t]{2,}", " ", "".join(out)).strip()


_ECHO_JOSA = "은는이가을를과와의에도로"


def _drop_name_echo(rest: str, ent: dict) -> str:
    """토큰 바로 뒤에 모델이 같은 이름을 또 쓴 경우(`{q:95999} 소각자 가림:`)에 그 이름을 지운다. 토큰이 화면에서 이름을 이미 보인다.
    이름 전체와, `현상 수배: 소각자 가림` 의 뒷부분(콜론 뒤)만 같은 이름으로 본다. 이름이 더 긴 낱말의 앞부분이면(바로 뒤가 조사가 아닌 한글) 지우지 않는다."""
    cands = []
    for nm in (ent.get("ko"), ent.get("n")):
        nm = (nm or "").strip() if isinstance(nm, str) else ""
        if len(nm) >= 2:
            cands.append(nm)
            if ":" in nm and len(nm.split(":")[-1].strip()) >= 2:
                cands.append(nm.split(":")[-1].strip())
    stripped = rest.lstrip(" \t")
    for c in sorted(set(cands), key=len, reverse=True):
        if not stripped.startswith(c):
            continue
        tail = stripped[len(c):]
        if tail[:1] and re.match(r"[가-힣]", tail[:1]) and tail[:1] not in _ECHO_JOSA:
            continue
        return tail
    return rest


def cleanup_line(line: str, ents: dict, conflicts: list | None = None) -> str:
    """토큰 바로 뒤의 (같은 이름/별칭), (Lv N 같은 레벨), 토큰 좌표와 같은 좌표 구절을 지운다.
    좌표가 같아도 문장이 다른 지명을 붙였으면 지우지 않고 conflicts 에 (토큰, 지명)을 남긴다."""
    original = line
    i = 0
    while True:
        m = TOKEN_RE.search(line, i)
        if not m:
            break
        key = f"{m.group(1)}:{m.group(2).strip()}"
        ent = ents.get(key) or {}
        rest = line[m.end():]
        names = {_norm(ent.get("ko")), _norm(ent.get("n"))} - {""}
        own_place = {_norm(ent.get("zone")), _norm(ent.get("zone_ko"))} - {""}
        # 0) 토큰 바로 뒤에 같은 이름을 다시 쓴 경우는 그 이름을 지운다
        rest = _drop_name_echo(rest, ent)
        # 1) 토큰 바로 뒤 괄호들: 같은 이름, 같은 레벨, 같은 좌표(앞 지명은 토큰 자신의 위치 설명으로 본다)
        while True:
            pm = _PAREN_AFTER.match(rest)
            if not pm:
                break
            inner = pm.group(1)
            lv = _LV.match(inner.strip())
            cm = _COORD_IN.match(inner.strip())
            tm = TOKEN_RE.fullmatch(inner.strip())
            if tm and f"{tm.group(1)}:{tm.group(2).strip()}" == key:  # {g:1}({g:1}) → {g:1}
                pass
            elif tm:  # 다른 id 의 토큰 괄호는 유지
                break
            elif _norm(inner) in names:
                pass
            elif _only_self_ref(inner, key, names):
                pass
            elif lv and m.group(1) == "q" and ent.get("lv") is not None and int(lv.group(1)) == int(ent["lv"]):
                pass
            elif cm and _same_xy(ent, cm.group("x"), cm.group("y")):
                if cm.group("pre").strip():
                    own_place.add(_norm(cm.group("pre")))
            else:
                parts = re.split(r"[,，]", inner, maxsplit=1)
                first = parts[0].strip()
                if len(parts) == 2 and parts[1].strip() and (first == m.group(0) or _norm(first) in names):
                    rest = "(" + parts[1].strip() + ")" + rest[pm.end():]   # `{q:1}({q:1}, 최소 레벨 26)` → `{q:1}(최소 레벨 26)`
                break
            rest = rest[pm.end():]
        # 2) 같은 절(다음 문장 부호/토큰 전)의 좌표 구절
        if ent.get("x") is not None:
            em = _CLAUSE_END.search(rest)
            clause, tail = (rest[:em.start()], rest[em.start():]) if em else (rest, "")

            def drop(cm):
                x, y = cm.group("x1") or cm.group("x2"), cm.group("y1") or cm.group("y2")
                if not _same_xy(ent, x, y):
                    return cm.group(0)
                place = (cm.group("place") or "").strip()
                words = place.split()
                if len(words) > 1 and len(words[0]) <= 1:  # '는 스톰윈드' → '스톰윈드' (조사 조각 제외)
                    place = " ".join(words[1:])
                np_ = _norm(place)
                same = any(o.endswith(np_) or np_.endswith(o) for o in own_place) if np_ else True
                if place and not same and place not in ("좌표", "약", "근처"):
                    if conflicts is not None:
                        conflicts.append({"token": key, "place": place})
                    return cm.group(0)
                return (place + " ") if place else " "
            clause = _COORD_ANY.sub(drop, clause)
            rest = clause + tail
        line = line[:m.end()] + rest
        i = m.end()
    return _tidy(line) if line != original else original  # 지운 것이 없으면 문장 부호·공백을 건드리지 않는다


def cleanup(res: dict, ents: dict | None = None) -> dict:
    """res['lines'] 를 정리한다. ents 는 키→엔티티(refs+entities_used)이고, 충돌은 res['link_conflict'] 에 추가한다."""
    em = dict(ents or {})
    for r in res.get("refs") or []:
        if isinstance(r, dict) and r.get("k") and r.get("id") is not None:
            em.setdefault(f"{r['k']}:{r['id']}", r)
    for k, e in (res.get("entities_used") or {}).items():
        em.setdefault(k, e)
    conf: list = []
    res["lines"] = [cleanup_line(ln, em, conf) for ln in res.get("lines") or []]
    if conf:
        res["link_conflict"] = (res.get("link_conflict") or []) + conf
    return res


# ---------------------------------------------------------------- '(한국어 이름 미확인)' 꼬리 정리 (docs/11 15.3)
# 도구(local_*)는 로컬 DB 만 봐서 name_ko 가 비면 모델이 '영문(한국어 이름 미확인)'을 쓴다. 서비스는 확정 단계에서 게임이 알려 준 이름
# 사전(names_ko.json)·퀘스트 로그 제목·로컬 names_ko 로 ref 의 ko 를 채우므로, 링크는 한국어로 보이는데 문구가 병기될 수 있다.
_KO_MISSING = r"한(?:국어|글)[ \t]*이름[ \t]*미확인"
_KO_MISSING_WRAP = (rf"(?:[ \t]*[(（\[［][ \t]*{_KO_MISSING}[ \t]*[)）\]］]"      # 줄바꿈은 넘지 않는다
                    rf"|[ \t]*{_KO_MISSING}(?=[ \t]*(?:$|[.,;:!?…)\]」』”’·、。，])))")    # 괄호 없는 단독 문구는 문장 끝·문장 부호 앞일 때만
_TOKEN_KO_MISSING_RE = re.compile(r"(\{([siqg]):(\d{1,12})\})" + _KO_MISSING_WRAP)
_NAME_BOUND = r"(?<![0-9A-Za-z가-힣_'’\-])"


def _latin_word_before(s: str, i: int) -> bool:
    """s[i] 바로 앞이(공백·탭만 건너뛰고) 영문자·숫자이면 True. 영문 이름 앞이 다른 영문 단어면 더 긴 이름의 뒷부분일 수 있다.
    슬라이스 없이 뒤로 한 글자씩 보므로 매치마다 앞쪽 문자열을 복사하지 않는다(개행은 건너뛰지 않는다)."""
    while i > 0 and s[i - 1] in " \t":
        i -= 1
    return i > 0 and s[i - 1] in _ASCII_ALNUM


_ASCII_ALNUM = frozenset("0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz")


def _ko_names(ents: dict) -> dict:
    """이름(영어 n 또는 ko, 소문자) → 한국어 이름. 같은 이름에 한국어가 둘 이상이거나, 한국어 없는 ref 가 같은 이름이면 뺀다(어느 쪽인지 모른다)."""
    kos: dict[str, set] = {}
    for e in ents.values():
        if not isinstance(e, dict):
            continue
        ko = e.get("ko")
        ko = ko.strip() if isinstance(ko, str) and ko.strip() else None
        for nm in (e.get("n"), ko):
            if isinstance(nm, str) and len(nm.strip()) >= 2:
                kos.setdefault(nm.strip().lower(), set()).add(ko)       # ko 없는 ref 는 None 으로 센다
    return {n: next(iter(s)) for n, s in kos.items() if len(s) == 1 and None not in s}


def drop_ko_missing(res: dict) -> dict:
    """한국어 이름(ko)을 가진 ref 뒤에 붙은 '(한국어 이름 미확인)'을 지운다(res 의 lines 와 report 문자열, 제자리).
    1) `{g:ID}(한국어 이름 미확인)`: 그 ref 에 ko 가 있을 때만(괄호 종류와 공백, 괄호 없는 단독 문구 포함). ko 가 없으면 그대로 둔다.
    2) 토큰 없이 쓴 `영문 이름(한국어 이름 미확인)`: 같은 ref 목록에서 그 이름(영어 n 또는 ko)이 한국어 이름 하나로만 정해질 때
       한국어 이름으로 바꾸고 문구를 지운다. 이름이 겹치거나(한국어가 다르거나 한국어 없는 ref 가 같은 이름) ref 에 없으면 그대로 둔다.
       영문 이름 바로 앞이 다른 영문 단어이면(더 긴 이름의 뒷부분일 수 있다) 바꾸지 않는다.
    토큰 `{k:..}` 자체와 `{m:..}` 는 건드리지 않는다. 앞에 이름이나 토큰이 없는 문구(설명하는 문장 속 인용 등)도 그대로 둔다.
    고칠 문자열을 모두 만든 뒤에 res 에 넣으므로, 도중에 예외가 나면 res 는 바뀌지 않는다."""
    ents: dict = {}
    for r in res.get("refs") or []:
        if isinstance(r, dict) and r.get("k") and r.get("id") is not None:
            ents[f"{r['k']}:{r['id']}"] = r
    for k, e in (res.get("entities_used") or {}).items():
        if isinstance(e, dict):
            ents.setdefault(k, e)
    names = _ko_names(ents)
    if not names:
        return res
    name_re = re.compile(_NAME_BOUND + "(" + "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True)) + ")"
                         + _KO_MISSING_WRAP, re.IGNORECASE)

    def tok(m):
        e = ents.get(f"{m.group(2)}:{int(m.group(3))}")
        return m.group(1) if isinstance(e, dict) and isinstance(e.get("ko"), str) and e["ko"].strip() else m.group(0)

    def named(m):
        nm = m.group(1)
        ko = names.get(nm.lower())          # 대소문자 변환이 다른 문자(ſ 등)는 사전에 없을 수 있다
        if ko is None or (nm[0].isascii() and _latin_word_before(m.string, m.start())):
            return m.group(0)
        return ko

    def fix(s):
        if not isinstance(s, str) or "미확인" not in s:
            return s
        s = _TOKEN_KO_MISSING_RE.sub(tok, s)
        if "미확인" in s:
            s = name_re.sub(named, s)
        return s

    def walk(x):
        if isinstance(x, str):
            return fix(x)
        if isinstance(x, list):
            return [walk(i) for i in x]
        if isinstance(x, dict):
            return {k: walk(v) for k, v in x.items()}
        return x
    lines = [fix(x) for x in res["lines"]] if res.get("lines") else None
    report = walk(res["report"]) if isinstance(res.get("report"), dict) else None
    if lines is not None:
        res["lines"] = lines
    if report is not None:
        res["report"] = report
    return res
