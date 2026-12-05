"""문장(주장) 단위 근거 검증기 1단계 (docs/16-grounding.md). 표준 라이브러리만, 순수 함수 중심.

질의 중 도구가 돌려준 결과(증거 corpus)와 최종 답 lines 를 대조해 **기계적으로 확인할 수 있는 주장만** 판정한다.
모델을 다시 부르지 않는다. 정밀도 우선: 확신할 때만 미지지/모순으로 표시하고, 묶기(주어-술어 결합)가 애매하면 주장을 만들지 않는다.

    lex = Lexicon.from_sqlite("data/db/local.sqlite")      # 서비스 시작 때 1회(엔티티 사전, 읽기 전용)
    corpus = build_corpus(tool_events, ctx)                 # ask_stream 의 tool_result 이벤트(name, body, ok)
    claims = extract_claims(lines, lex, ctx)
    verdicts = verify(claims, corpus, ctx)
    summary = summarize(verdicts, n_lines=len(lines))       # grounding={ratio, n_claims, n_supported, ...}

판정 verdict: supported | unsupported | contradicted | unverifiable | opinion | general
근거 basis : corpus(이번 질의의 도구 결과) | ctx([캐릭터]·퀘스트 로그) | reference(로컬 DB 사전: 도구로 조회하지 않았지만 DB와 일치/불일치) | none
"""
from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

VERDICTS = ("supported", "unsupported", "contradicted", "unverifiable", "opinion", "general")
FACTIONS = ("Alliance", "Horde")
FACTION_WORDS = {"호드": "Horde", "얼라이언스": "Alliance", "얼라": "Alliance"}
TOKEN_RE = re.compile(r"\{([siqgm]):([^{}|\n]{1,60})\}")
TOKEN_KIND = {"q": "quest", "g": "npc", "i": "item", "s": "spell"}

# ---------------------------------------------------------------- 정규화와 조사
_PUNCT = re.compile(r"[\s\"'’‘“”`~!?.,:;()\[\]{}<>/\\|·…\-_=+*&^%$#@]+")
# 긴 것부터. 이름 끝 글자가 조사처럼 보이는 경우(예: '…의 해안')를 위해 원형을 먼저 찾고 실패할 때만 뗀다
JOSA = sorted(("에서는", "에게서", "으로는", "이라는", "이라고", "에서도", "까지는", "에서의", "으로의", "이에요", "입니다", "이었다",
               "에서", "에게", "으로", "이나", "이며", "이고", "이다", "예요", "이라", "라는", "라고", "에는", "에도", "와는",
               "과는", "이랑", "까지", "부터", "처럼", "보다", "한테", "인데", "이면", "라면", "이니",
               "은", "는", "이", "가", "을", "를", "의", "에", "로", "와", "과", "도", "만", "께", "인", "랑", "엔", "야"),
              key=len, reverse=True)
TOPIC_JOSA = ("은", "는", "이", "가", "이란", "란")


def norm(s) -> str:
    """비교용 정규화: 공백·문장부호 제거, 소문자."""
    return _PUNCT.sub("", str(s or "")).lower()


def strip_josa(word: str) -> list[str]:
    """단어 끝 조사를 뗀 후보들(원형 포함, 원형이 먼저)."""
    out = [word]
    for j in JOSA:
        if len(word) > len(j) + 1 and word.endswith(j):
            out.append(word[: -len(j)])
    return out


# ---------------------------------------------------------------- 엔티티 사전
@dataclass
class Entity:
    kind: str                 # place | uimap | npc | quest | item | spell | race | class | dungeon | recipe | talent
    id: int | str | None
    name: str
    faction: str | None = None      # Alliance | Horde | both | hostile | contested | unknown | None
    level: int | None = None
    min_level: int | None = None
    level_max: int | None = None
    ranks: list = field(default_factory=list)   # [(rank, learn_level)]
    parent: str | None = None
    name_en: str | None = None

    def brief(self) -> dict:
        d = {"kind": self.kind, "id": self.id, "name": self.name}
        if self.faction:
            d["faction"] = self.faction
        return d


MIN_LEN = {"npc": 3, "item": 3, "quest": 3, "recipe": 3, "dungeon": 2, "place": 2, "uimap": 2, "spell": 3,
           "race": 2, "class": 2, "talent": 3}
# 산문 충돌 검사(docs, 시스템 프롬프트)에서 일반 낱말로 드러난 이름. 엔티티로 보지 않는다.
STOP_NAMES = {norm(x) for x in (
    "레벨", "퀘스트", "상인", "경비병", "여관주인", "비행 조련사", "기술 전문가", "은행원", "경매인", "우체통", "지역", "마을", "도시",
    "수도", "진영", "호드", "얼라이언스", "중립", "포에버", "지도", "좌표", "보상", "경험치", "아이템", "기술", "특성", "직업", "종족",
    "던전", "공격대", "파티", "전문기술", "재료", "제작", "랭크", "다음", "현재", "확인", "자료", "출처", "위치", "시작", "완료",
    "목표", "사냥터", "추천", "정보", "주의", "참고", "기본", "공략", "요리", "낚시", "응급치료", "채광", "약초채집", "무두질",
    "가죽세공", "재봉술", "대장기술", "기계공학", "연금술", "마법부여", "보석세공", "주문", "휴식", "탈것", "비행", "음식", "물",
    "가방", "골드", "은화", "동화", "화살", "탄환", "붕대", "몬스터", "정예", "보스", "주민", "시민", "농부", "광부", "어부",
    "아이언포지 경비병", "스톰윈드 경비병", "오그리마 그런트", "훈련용 허수아비", "토끼", "사슴", "늑대", "곰", "멀록", "코볼트",
    "놀", "도적", "사냥꾼", "전사", "사제", "주술사", "마법사", "흑마법사", "드루이드", "성기사", "캠프", "야영지",
    "월드 오브 워크래프트", "마구간", "여관", "은행", "경매장", "우편함", "비행 지점", "충돌", "분산", "소멸", "보호", "회복", "치유", "저항", "방어", "공격", "도발", "질주",
    "대해", "미사용", "픽셀", "로만", "보일", "다음", "이번", "모두", "정도")} - {""}
_RACES_KO = ("인간", "드워프", "나이트 엘프", "노움", "오크", "언데드", "타우렌", "트롤")
_CLASSES_KO = ("전사", "성기사", "사냥꾼", "도적", "사제", "주술사", "마법사", "흑마법사", "드루이드")
STOP_NAMES |= {norm(r + c) for r in _RACES_KO for c in _CLASSES_KO}   # '인간 사냥꾼' 같은 퀘스트 이름 충돌
# 직업·종족 이름은 문장에 흔하지만 사실 판정에는 쓰지 않는다(ctx 로 지지). 엔티티 언급 주장에서 뺀다
MENTION_SKIP_KINDS = {"class", "race"}


class Lexicon:
    """정규화 이름 → 엔티티 후보 목록. 로컬 DB(읽기 전용)나 테스트용 목록에서 만든다."""

    def __init__(self, entities=()):
        self.by_norm: dict[str, list[Entity]] = {}
        self.by_id: dict[tuple, Entity] = {}
        self.by_en: dict[str, list[Entity]] = {}   # 영어 이름(이름 토큰 {s:Frostbolt} 해석용, 본문 일치에는 쓰지 않음)
        self.max_words = 1
        for e in entities:
            self.add(e)

    def add(self, e: Entity) -> None:
        if e.id is not None:
            self.by_id.setdefault((e.kind, e.id), e)
        if e.name_en:
            self.by_en.setdefault(norm(e.name_en), []).append(e)
        for nm in (e.name,):
            n = norm(nm)
            short_ok = e.kind == "npc" and len(n) == 2 and e.faction in FACTIONS   # 볼진, 쓰랄 같은 진영 NPC
            if not n or (len(n) < MIN_LEN.get(e.kind, 2) and not short_ok) or n in STOP_NAMES:
                continue
            lst = self.by_norm.setdefault(n, [])
            if not any(x.kind == e.kind and x.id == e.id for x in lst):
                lst.append(e)
            self.max_words = max(self.max_words, min(6, len(str(nm).split())))

    def get(self, name) -> list[Entity]:
        return self.by_norm.get(norm(name), [])

    def by_token(self, kind: str, val: str) -> Entity | None:
        k = TOKEN_KIND.get(kind)
        if not k:
            return None
        if val.isdigit():
            e = self.by_id.get((k, int(val)))
            if e is None and k == "spell":
                e = self.by_id.get(("spell_id", int(val)))
            return e
        cands = [x for x in self.get(val) + self.by_en.get(norm(val), []) if x.kind == k]
        return cands[0] if cands else None

    @classmethod
    def from_sqlite(cls, path) -> "Lexicon":
        p = Path(path)
        lex = cls()
        if not p.is_file():
            return lex
        con = sqlite3.connect(f"file:{p.resolve().as_posix()}?mode=ro", uri=True)
        try:
            con.execute("PRAGMA query_only = ON")
            tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "areas" in tables:
                rows = con.execute("SELECT kind, id, name_ko, name_en, parent_id, faction_group_mask FROM areas").fetchall()
                area = {r[1]: r for r in rows if r[0] == "area"}

                def fac(aid, depth=0):
                    r = area.get(aid)
                    if r is None or depth > 8:
                        return "unknown"
                    m = r[5] or 0
                    if m == 2:
                        return "Alliance"
                    if m == 4:
                        return "Horde"
                    if m == 6:
                        return "contested"
                    return fac(r[4], depth + 1) if r[4] else "unknown"
                for k, aid, ko, en, parent, _m in rows:
                    if not ko:
                        continue
                    if k == "area":
                        par = area.get(parent)
                        lex.add(Entity("place", aid, ko, fac(aid), parent=par[2] if par else None, name_en=en))
                    else:
                        lex.add(Entity("uimap", aid, ko, None, name_en=en))
            for r in con.execute("SELECT id, name_ko, name_en, friendly_to, level_min, level_max FROM npcs WHERE name_ko IS NOT NULL"):
                f = {"A": "Alliance", "H": "Horde", "AH": "both"}.get(r[3], "hostile")
                lex.add(Entity("npc", r[0], r[1], f, level=r[4], level_max=r[5], name_en=r[2]))
            for r in con.execute("SELECT id, name_ko, name_en, level, min_level, race_mask FROM quests WHERE name_ko IS NOT NULL"):
                lex.add(Entity("quest", r[0], r[1], quest_faction(r[5]), level=r[3], min_level=r[4], name_en=r[2]))
            for r in con.execute("SELECT id, name_ko, name_en, required_level, item_level FROM items WHERE name_ko IS NOT NULL"):
                lex.add(Entity("item", r[0], r[1], None, level=r[3], min_level=r[4], name_en=r[2]))
            if "abilities" in tables:
                ranks: dict = {}
                for sid, ko, en, rk, lv in con.execute(
                        "SELECT spell_id, name_ko, name_en, rank_ko, learn_level FROM abilities WHERE name_ko IS NOT NULL"):
                    m = re.search(r"\d+", rk or "")
                    e = ranks.setdefault(ko, Entity("spell", sid, ko, None, name_en=en))
                    if isinstance(lv, int):
                        e.ranks.append((int(m.group(0)) if m else None, lv))
                    lex.by_id.setdefault(("spell", sid), e)
                for e in ranks.values():
                    e.ranks = sorted(set(e.ranks), key=lambda t: (t[1], t[0] or 0))
                    lex.add(e)
            if "races" in tables:
                for tok, ko, en, f in con.execute("SELECT token, name_ko, name_en, faction FROM races WHERE forever_playable=1"):
                    lex.add(Entity("race", tok, ko, f, name_en=en))
            if "classes" in tables:
                for tok, ko, en in con.execute("SELECT token, name_ko, name_en FROM classes"):
                    lex.add(Entity("class", tok, ko, None, name_en=en))
            if "dungeons" in tables:
                for i, ko, en, f in con.execute("SELECT id, name_ko, name_en, faction FROM dungeons WHERE name_ko IS NOT NULL"):
                    lex.add(Entity("dungeon", i, ko, f, name_en=en))
            if "recipes" in tables:
                for i, ko, en in con.execute("SELECT spell_id, name_ko, name_en FROM recipes WHERE name_ko IS NOT NULL"):
                    lex.add(Entity("recipe", i, ko, None, name_en=en))
            if "talents" in tables:
                for i, ko, en in con.execute("SELECT id, name_ko, name_en FROM talents WHERE name_ko IS NOT NULL"):
                    lex.add(Entity("talent", i, ko, None, name_en=en))
        finally:
            con.close()
        return lex


def quest_faction(mask) -> str:
    """local_mcp.quest_faction 과 같은 규칙(하위 32비트 + Forever 비트 32/33)."""
    try:
        m = int(mask or 0)
    except (TypeError, ValueError):
        return "unknown"
    if m == 0:
        return "both"
    a = bool(m & 77) or bool(m & (1 << 32))
    h = bool(m & 178) or bool(m & (1 << 33))
    if a and h:
        return "both"
    return "Alliance" if a else ("Horde" if h else "unknown")


# ---------------------------------------------------------------- 증거 corpus
TOOL_SRC = (("mcp__wowlocal__", "local"), ("mcp__wowfstate__", "state"), ("mcp__wowgame__", "game"),
            ("mcp__wowwiki__", "wiki"), ("mcp__wowdb__", "wowdb"), ("wowdb.", "wowdb"), ("WebSearch", "web"),
            ("WebFetch", "web"))
NAME_KEYS = ("name_ko", "name", "title", "name_en", "giver_name")
LEVEL_KEYS = ("level", "min_level", "level_min", "level_max", "learn_level", "required_level", "item_level",
              "exploration_level", "lv")
LIST_KEYS = ("sample", "results", "npcs", "steps", "ranks", "quests", "candidates", "encounters", "items")


def src_of(tool: str) -> str:
    if str(tool or "").endswith("__wowf_io_lookup"):   # wowlocal 접두여도 외부 사이트(wowf.io, community) 조회: 로컬 증거로 세지 않는다
        return "wowf.io"
    for pre, s in TOOL_SRC:
        if str(tool or "").startswith(pre):
            return s
    return "other"


@dataclass
class Record:
    name: str                  # 정규화 이름
    kind: str | None
    eid: object
    faction: str | None
    levels: set
    ranks: list                # [(rank, learn_level)]
    parents: list              # 정규화 상위 지역 이름
    flags: dict
    owner: str | None          # 이 레코드를 담은 상위 레코드 이름
    entry: str                 # 증거 항목 ID (E1 …)


@dataclass
class ListRec:
    owner: str | None          # 목록을 담은 레코드 이름(정규화)
    key: str
    count: int | None          # 원천 전체 건수(있으면)
    items: list                # dict 목록
    partial: bool              # count > len(items) 또는 잘림
    entry: str


@dataclass
class Corpus:
    entries: list = field(default_factory=list)      # [{eid, tool, src, ok, bytes}]
    text: str = ""                                     # 모든 정상 결과 본문(정규화): 이름/수치 부분 일치
    raw_text: str = ""                                 # 정규화 전(좌표·창 검색)
    records: dict = field(default_factory=dict)        # 이름 → [Record]
    lists: list = field(default_factory=list)          # [ListRec]
    ids: set = field(default_factory=set)              # 결과에 나온 정수 ID
    coords: list = field(default_factory=list)         # [(x, y, entry)]
    counts: list = field(default_factory=list)         # [(n, entry)]
    ctx_text: str = ""                                 # [캐릭터]/퀘스트 로그(정규화)
    ctx_ids: set = field(default_factory=set)
    question: str = ""                                 # 질문 원문(정규화): 엔티티 언급만 지지

    def recs(self, name: str) -> list:
        return self.records.get(norm(name), [])

    @property
    def n_ok(self) -> int:
        return sum(1 for e in self.entries if e["ok"])


def _int(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v
    if isinstance(v, float) and v.is_integer():
        return int(v)
    if isinstance(v, str) and v.strip().isdigit():
        return int(v.strip())
    return None


def _num_pair(d: dict):
    try:
        x, y = float(d["x"]), float(d["y"])
    except (KeyError, TypeError, ValueError):
        return None
    if 0 <= x <= 1 and 0 <= y <= 1 and (x or y):   # 게임 API 0~1 비율
        x, y = x * 100, y * 100
    if 0 < x <= 100 and 0 < y <= 100:
        return round(x, 2), round(y, 2)
    return None


def _walk(o, c: Corpus, entry: str, owner: str | None, truncated: bool):
    if isinstance(o, dict):
        name = next((o[k] for k in NAME_KEYS if isinstance(o.get(k), str) and o.get(k).strip()), None)
        me = owner
        if name:
            me = norm(name)
            levels = {v for k in LEVEL_KEYS if (v := _int(o.get(k))) is not None and v > 0}
            rk = _int((re.search(r"\d+", str(o.get("rank_ko") or o.get("rank") or "")) or [None])[0]) \
                if (o.get("rank_ko") or o.get("rank")) else None
            ranks = [(rk, _int(o.get("learn_level")))] if _int(o.get("learn_level")) is not None else []
            parents = [norm(p.get("name_ko") or p.get("name_en") or "") for p in (o.get("parents") or [])
                       if isinstance(p, dict)]
            flags = {k: o[k] for k in ("opposite_faction", "opposite_race", "race_ok") if k in o}
            rec = Record(me, o.get("kind") if isinstance(o.get("kind"), str) else None,
                         o.get("id") if o.get("id") is not None else o.get("spell_id"),
                         o.get("faction") if isinstance(o.get("faction"), str) else None,
                         levels, ranks, [p for p in parents if p], flags, owner, entry)
            for nm in {me, norm(o.get("name_en") or "")} - {""}:
                c.records.setdefault(nm, []).append(rec)
            if isinstance(o.get("ranks"), list):   # local_ability: 이름 아래 랭크 표
                for r in o["ranks"]:
                    if isinstance(r, dict) and _int(r.get("learn_level")) is not None:
                        m = re.search(r"\d+", str(r.get("rank_ko") or ""))
                        rec.ranks.append((int(m.group(0)) if m else None, _int(r["learn_level"])))
        for k, v in o.items():
            if (k.endswith("id") or k.endswith("ID") or k == "id") and _int(v) is not None:
                c.ids.add(_int(v))
            elif _int(v) is not None and 0 < _int(v) < 100000:   # count, product_count, 분포값(H: 185) 등 건수 후보
                c.counts.append((_int(v), entry))
            elif isinstance(v, list) and v:
                c.counts.append((len(v), entry))
        pt = _num_pair(o)
        if pt:
            c.coords.append((pt[0], pt[1], entry))
        co = o.get("coordinates")
        if isinstance(co, (list, tuple)) and len(co) >= 2:
            pt = _num_pair({"x": co[0], "y": co[1]})
            if pt:
                c.coords.append((pt[0], pt[1], entry))
        cnt = _int(o.get("count"))
        for k in LIST_KEYS:
            lst = o.get(k)
            if isinstance(lst, list) and lst and all(isinstance(x, dict) for x in lst):
                partial = truncated or bool(o.get("truncated")) or (cnt is not None and cnt > len(lst))
                c.lists.append(ListRec(me, k, cnt, lst, partial, entry))
                c.counts.append((len(lst), entry))
        for k, v in o.items():
            if isinstance(v, (dict, list)):
                _walk(v, c, entry, me, truncated)
            elif isinstance(v, str):
                _text_coords(v, c, entry)
    elif isinstance(o, list):
        for x in o:
            if isinstance(x, str):
                _text_coords(x, c, entry)
            else:
                _walk(x, c, entry, owner, truncated)


def _text_coords(s: str, c: "Corpus", entry: str) -> None:
    """문자열 안의 'x, y' 좌표(위키 단계 설명, 웹 본문)."""
    for m in _TEXT_XY.finditer(s):
        pt = _num_pair({"x": m.group(1), "y": m.group(2)})
        if pt and not (pt[0].is_integer() and pt[1].is_integer() and pt[0] < 10 and pt[1] < 10):
            c.coords.append((pt[0], pt[1], entry))


_TEXT_XY = re.compile(r"(?<![\d.])(\d{1,2}(?:\.\d{1,2})?)\s*[,/]\s*(\d{1,2}(?:\.\d{1,2})?)(?![\d.])")


def build_corpus(tool_events, ctx: dict | None = None, question: str | None = None) -> Corpus:
    """질의 중 수집한 도구 결과로 증거 corpus 를 만든다.
    tool_events: ask_stream 이 on_event 로 넘긴 이벤트 목록(그중 type=tool_result 이고 body 가 있는 것) 또는
    {"name", "body", "ok"} 목록. 오류 결과(ok=False)는 증거로 쓰지 않는다(항목 목록에만 남긴다)."""
    c = Corpus()
    texts, raws = [], []
    for ev in tool_events or []:
        if not isinstance(ev, dict):
            continue
        if ev.get("type") not in (None, "tool_result", "tool_body"):
            continue
        name = str(ev.get("name") or "")
        if name == "StructuredOutput" or ev.get("body") is None:
            continue
        body = ev.get("body") if isinstance(ev.get("body"), str) else json.dumps(ev.get("body"), ensure_ascii=False)
        eid = f"E{len(c.entries) + 1}"
        ok = ev.get("ok") is not False and not ev.get("is_error")
        c.entries.append({"eid": eid, "tool": name, "src": src_of(name), "ok": ok, "bytes": len(body.encode("utf-8"))})
        if not ok:
            continue
        try:
            o = json.loads(body)
        except (TypeError, ValueError):
            o = None
        if isinstance(o, (dict, list)):
            if isinstance(o, dict) and o.get("error") and len(o) <= 3:
                c.entries[-1]["ok"] = False
                continue
            flat = json.dumps(o, ensure_ascii=False)   # \uXXXX 이스케이프를 풀어 둔다
            _walk(o, c, eid, None, bool(isinstance(o, dict) and o.get("truncated")))
        else:
            flat = body
            _text_coords(body, c, eid)
        texts.append(norm(flat))
        raws.append(flat)
    c.text = "\n".join(texts)
    c.raw_text = "\n".join(raws)
    ctx = ctx or {}
    meta = ctx.get("meta") or {}
    bits = [ctx.get("faction"), ctx.get("race"), ctx.get("class"), meta.get("zone"), meta.get("subzone")]
    for q in meta.get("quests") or []:
        if isinstance(q, dict):
            bits.append(q.get("title"))
            if _int(q.get("id")) is not None:
                c.ctx_ids.add(_int(q["id"]))
    c.ctx_text = norm(" ".join(str(b) for b in bits if b))
    c.question = norm(question or ctx.get("text") or "")
    return c


# ---------------------------------------------------------------- 문장과 엔티티 찾기
@dataclass
class Mention:
    start: int
    end: int
    text: str
    cands: list          # [Entity]
    josa: str            # 붙어 있던 조사('' 이면 없음)
    token: tuple | None = None   # ('q', '176')

    @property
    def topic(self) -> bool:
        return self.josa in TOPIC_JOSA or self.token is not None and self.josa == ":"

    def kinds(self) -> set:
        return {e.kind for e in self.cands}


@dataclass
class Claim:
    kind: str                  # entity | faction | level | learn | rank | coord | count | universal | number | opposite_target
    line: int
    sent: int
    sentence: str
    span: str
    mention: Mention | None = None
    value: object = None
    neg: bool = False
    extra: dict = field(default_factory=dict)
    sentence_type: str = "fact"     # fact | opinion

    def brief(self) -> dict:
        d = {"kind": self.kind, "line": self.line, "sent": self.sent, "span": self.span}
        if self.mention:
            d["entity"] = self.mention.text
        if self.value is not None:
            d["value"] = self.value
        if self.neg:
            d["neg"] = True
        if self.extra:
            d.update({k: v for k, v in self.extra.items() if k != "list"})
        return d


_LIST_PREFIX = re.compile(r"^\s*(?:\d{1,2}[.)]|[-•*·])\s+")
_SENT_SPLIT = re.compile(r"(?<=[.!?。])\s+(?=\S)")
_WORD = re.compile(r"[^\s,.;:()\[\]<>\"'“”‘’!?。·…/|#*`+=~]+")
OPINION_RE = re.compile(r"추천|권장|권합니다|좋습니다|좋아요|좋겠|좋은 선택|하세요|해 보세요|하시면|보세요|드립니다|드려요|바랍니다|팁|"
                        r"편합니다|유리합니다|효율|재미|가 좋|이 좋|하는 게|하는 것이 좋|필요합니다|챙기|주의하")
HEDGE_RE = re.compile(r"추정|아마|것 같|듯합니다|듯해요|확인하지 못|확인되지 않|확인이 필요|확인되지 못|불확실|모르|알 수 없|"
                      r"수도 있습니다|수도 있어요|일 수 있|가능성")


def split_sentences(line: str) -> list[str]:
    s = _LIST_PREFIX.sub("", str(line or "")).strip()
    return [x.strip() for x in _SENT_SPLIT.split(s) if x.strip()]


def find_mentions(sent: str, lex: Lexicon) -> list[Mention]:
    """문장 안의 엔티티(토큰 포함). 가장 긴 일치 우선, 겹치지 않게."""
    out: list[Mention] = []
    taken = [False] * (len(sent) + 1)
    for m in TOKEN_RE.finditer(sent):
        kind, val = m.group(1), m.group(2).strip()
        rest = sent[m.end():m.end() + 2]
        josa = ":" if rest[:1] == ":" else next((j for j in TOPIC_JOSA if rest.startswith(j)), "")
        if kind == "m":
            nm = val.split("@")[0].strip()
            cands = [e for e in lex.get(nm) if e.kind in ("place", "uimap")]
            out.append(Mention(m.start(), m.end(), nm, cands, josa, ("m", val)))
        else:
            e = lex.by_token(kind, val)
            out.append(Mention(m.start(), m.end(), e.name if e else val, [e] if e else [], josa, (kind, val)))
        for i in range(m.start(), m.end()):
            taken[i] = True
    words = [(w.start(), w.end(), w.group(0)) for w in _WORD.finditer(sent)]
    i = 0
    while i < len(words):
        if taken[words[i][0]]:
            i += 1
            continue
        hit = None
        for n in range(min(lex.max_words, len(words) - i), 0, -1):
            span = words[i:i + n]
            if any(taken[s] for s, _, _ in span):
                continue
            head = "".join(w for _, _, w in span[:-1])
            last = span[-1][2]
            for k, stem in enumerate(strip_josa(last)):
                cands = lex.by_norm.get(norm(head + stem))
                if cands:
                    josa = last[len(stem):] if k else ""
                    end = span[-1][0] + len(stem)
                    hit = Mention(span[0][0], end, sent[span[0][0]:end], list(cands), josa)
                    if not josa and sent[end:end + 1] == ":":
                        hit.josa = ":"
                    break
            if hit:
                i += n
                break
        if hit:
            out.append(hit)
            for k in range(hit.start, hit.end):
                taken[k] = True
        else:
            i += 1
    out.sort(key=lambda m: m.start)
    return out


# ---------------------------------------------------------------- 주장 추출
FAC_NOUN = r"(?:의\s*)?(?:수도|도시|마을|지역|영토|소속|진영|거점|요새|주둔지|전초기지|기지|성채|본거지)"
_FAC_RE = re.compile(r"(호드|얼라이언스|얼라)(?!인 당신|인 플레이어|이신|라면|라서|이라면|이므로|이니|입장)\s*" + FAC_NOUN)
_PLAYER_FAC = re.compile(r"(호드|얼라이언스|얼라)\s*(?:인|이신)?\s*(?:당신|플레이어|캐릭터|분|유저|님|입장|라면|이라면|라서|이므로|이니)")
_NEG_AFTER = re.compile(r"^\s*(?:이|가|는|은)?\s*(?:아니|아닌|아닙|않)")
_BOTH = re.compile(r"양\s*진영|두\s*진영|모두\s*(?:이용|사용|받을|갈)|공용|호드와\s*얼라이언스|얼라이언스와\s*호드")
_LEVEL_AFTER = re.compile(r"^\s*(?::|은|는|이|가|\(|,)?\s*(?:권장\s*)?(?:레벨\s*(\d{1,2})(?!\d)|(\d{1,2})\s*레벨)"
                          r"(?!\s*(?:이상|부터|이하|에 배|에서 배|에 습득|때|차이|인 지금|인 당신))")
_LEVEL_BEFORE = re.compile(r"(?<!\d)(\d{1,2})\s*레벨\s*(?:퀘스트|정예|NPC|몬스터|아이템)?\s*(?:인|의)?\s*$")
_LEARN = re.compile(r"(?<!\d)(\d{1,2})\s*레벨(?:에|부터|이 되면|때)\s*(?:\S+\s*){0,2}?(?:배[우웁워울운]|습득|익[히힐힌])")
_RANK = re.compile(r"(?<!\d)(\d{1,2})\s*랭크|랭크\s*(\d{1,2})(?!\d)")
# 엔티티 없이 쓴 랭크-레벨 쌍: '4랭크(20레벨 습득)', '1랭크 4레벨', '5랭크이며, 습득 레벨은 26레벨', '5랭크는 26레벨에 … 배울'
_RANK_LV = re.compile(r"(?<!\d)(\d{1,2})\s*랭크\s*(?:\(\s*(\d{1,2})\s*레벨|(\d{1,2})\s*레벨(?!\s*차이)"
                      r"|[^.\d]{0,30}?습득\s*레벨[은는이가]?\s*(\d{1,2})\s*레벨"
                      r"|[은는이가]?\s*(\d{1,2})\s*레벨(?:에|부터|이 되면)[^.\d]{0,16}(?:배[우웁워울운]|습득|익[히힐힌]))")
_COUNT = re.compile(r"(?<![\d.])(\d{1,4})\s*(?:여\s*)?(개|곳|명|건|가지|종류|마리|단계)(?:가|이|의|는|은)?\s*(이상|넘는|넘게|넘|여|정도|가량|남짓|이하|미만|안팎)?")
_UNIVERSAL = re.compile(r"모두|전부|모든|하나같이|예외 없이")
_NUMBER = re.compile(r"(\d+(?:\.\d+)?)\s*(초|분|시간|골드|실버|은화|동화|코퍼|%)(?![가-힣]{0,1}레벨)")
_COORD_PAREN = re.compile(r"\(\s*(\d{1,2}(?:\.\d{1,2})?)\s*,\s*(\d{1,2}(?:\.\d{1,2})?)\s*\)|좌표\s*:?\s*(\d{1,2}(?:\.\d{1,2})?)\s*,\s*(\d{1,2}(?:\.\d{1,2})?)")
_CLAUSE = re.compile(r"[,;]|\s그리고\s|\s하지만\s|\s반면\s")
FACT_KINDS = {"place", "uimap", "npc", "quest", "dungeon"}


def _clauses(sent: str) -> list[tuple[int, int]]:
    out, s = [], 0
    for m in _CLAUSE.finditer(sent):
        out.append((s, m.start()))
        s = m.end()
    out.append((s, len(sent)))
    return out


def _clause_of(pos: int, clauses) -> tuple[int, int]:
    return next(((a, b) for a, b in clauses if a <= pos <= b), (0, 10 ** 9))


def _faction_claims(sent, mentions, base: dict) -> list[Claim]:
    out = []
    if _BOTH.search(sent):
        return out
    player_spans = [(m.start(), m.end()) for m in _PLAYER_FAC.finditer(sent)]
    for m in _FAC_RE.finditer(sent):
        if any(a <= m.start() < b for a, b in player_spans):
            continue
        fac = FACTION_WORDS[m.group(1)]
        neg = bool(_NEG_AFTER.match(sent[m.end():m.end() + 8]))
        subj = None
        # (b) 'F 도시인 X', 'F의 수도 X': 명사 바로 뒤의 엔티티
        after = [x for x in mentions if 0 <= x.start - m.end() <= 3 and x.kinds() & FACT_KINDS
                 and re.fullmatch(r"\s*(?:인|의|,)?\s*", sent[m.end():x.start])]
        if after:
            subj = after[0]
        else:
            # (a) 앞쪽의 주제 표지(은/는/이/가/:) 엔티티 중 가장 가까운 것. 사이에 다른 주제 엔티티가 없어야 한다
            before = [x for x in mentions if x.end <= m.start() and x.kinds() & FACT_KINDS and x.topic]
            if before:
                subj = before[-1]
        if subj is None:
            continue
        out.append(Claim("faction", span=m.group(0), mention=subj, value=fac, neg=neg, **base))
    return out


def _level_claims(sent, mentions, base, ctx) -> list[Claim]:
    out = []
    clauses = _clauses(sent)
    for x in mentions:
        if not x.cands or not ({"quest", "npc", "item"} & x.kinds()):
            continue
        a, b = _clause_of(x.start, clauses)
        m = _LEVEL_AFTER.match(sent[x.end:min(b, x.end + 16)])
        if m:
            n = int(m.group(1) or m.group(2))
            out.append(Claim("level", span=sent[x.start:x.end + m.end()], mention=x, value=n, **base))
            continue
        m = _LEVEL_BEFORE.search(sent[max(a, x.start - 14):x.start])
        if m:
            out.append(Claim("level", span=m.group(0) + x.text, mention=x, value=int(m.group(1)), **base))
    return out


def _spell_claims(sent, mentions, base, carry: Mention | None = None) -> list[Claim]:
    out = []
    spells = [x for x in mentions if "spell" in x.kinds()]
    if not spells:
        # 기술 이름이 없는 문장: 답 전체에서 기술이 하나뿐일 때만 그 기술로 보고 랭크-레벨 쌍을 판정한다
        if carry is None:
            return out
        for m in _RANK_LV.finditer(sent):
            lv = next(int(v) for v in m.groups()[1:] if v)
            out.append(Claim("rank", span=m.group(0), mention=carry, value=lv, extra={"rank": int(m.group(1)),
                                                                                     "carried": True}, **base))
        return out
    clauses = _clauses(sent)
    for x in spells:
        a, b = _clause_of(x.start, clauses)
        seg = sent[x.end:b]
        lm = _LEARN.search(seg)
        rm = _RANK.search(seg[: lm.end()] if lm else seg)
        if lm:
            rank = int(rm.group(1) or rm.group(2)) if rm else None
            out.append(Claim("rank" if rank else "learn", span=sent[x.start:x.end + lm.end()], mention=x,
                             value=int(lm.group(1)), extra={"rank": rank} if rank else {}, **base))
            continue
        # 'X 4랭크: 20레벨', 'X 4랭크는 20레벨'
        m = re.match(r"\s*(?:\d{1,2}\s*랭크|랭크\s*\d{1,2})\s*(?::|은|는|이|가)?\s*\(?\s*(\d{1,2})\s*레벨", seg)
        if m and rm:
            out.append(Claim("rank", span=sent[x.start:x.end + m.end()], mention=x, value=int(m.group(1)),
                             extra={"rank": int(rm.group(1) or rm.group(2))}, **base))
            continue
        if len(spells) == 1:   # 기술 하나뿐인 문장: 문장 안 랭크-레벨 쌍
            for m in _RANK_LV.finditer(sent):
                lv = next(int(v) for v in m.groups()[1:] if v)
                out.append(Claim("rank", span=m.group(0), mention=x, value=lv, extra={"rank": int(m.group(1))}, **base))
    return out


def _claim_key(c: "Claim"):
    """같은 문장에서 같은 것을 두 번 확인하지 않게 하는 키. 엔티티 주장은 가리키는 엔티티(ID 가 있으면 종류+ID, 토큰이면 토큰, 아니면 정규화한 글자),
    나머지는 종류, 정규화한 span, 값, 부정 여부."""
    m = c.mention
    if c.kind == "entity" and m is not None:
        if m.cands:
            return ("entity", m.cands[0].kind, m.cands[0].id)
        return ("entity", m.token if m.token else norm(m.text))
    return (c.kind, norm(c.span), str(c.value), bool(c.neg))


def _dedupe_claims(cl: list) -> list:
    """한 문장 안의 같은 주장 중복을 하나로 줄인다(토큰 중복, 토큰과 이름 반복, 같은 좌표 토큰이 여러 번 나온 경우)."""
    seen, out = set(), []
    for c in cl:
        k = _claim_key(c)
        if k in seen:
            continue
        seen.add(k)
        out.append(c)
    return out


def extract_claims(lines, entity_lexicon: Lexicon, ctx: dict | None = None) -> list[Claim]:
    """lines → 기계적으로 확인 가능한 주장 목록. 주장이 없는 문장은 sentence 종류(general/opinion)만 담은 빈 주장 1개로 남긴다."""
    ctx = ctx or {}
    lex = entity_lexicon
    out: list[Claim] = []
    spells_seen: dict = {}   # 답 전체에서 나온 기술(정규화 이름 → Mention). 하나뿐일 때만 이름 없는 랭크 문장에 쓴다
    for li, line in enumerate(lines or []):
        topic = None    # 같은 줄 앞 문장의 주제 엔티티(전칭 주장의 주어로 이어 씀)
        for si, sent in enumerate(split_sentences(line)):
            base = {"line": li, "sent": si, "sentence": sent}
            if sent.endswith("?"):
                out.append(Claim("none", span="", sentence_type="question", **base))
                continue
            if HEDGE_RE.search(sent):
                out.append(Claim("none", span="", sentence_type="hedge", **base))
                continue
            stype = "opinion" if OPINION_RE.search(sent) else "fact"
            mentions = find_mentions(sent, lex)
            cl: list[Claim] = []
            cl += _faction_claims(sent, mentions, base)
            cl += _level_claims(sent, mentions, base, ctx)
            for x in mentions:
                if "spell" in x.kinds():
                    spells_seen.setdefault(norm(x.cands[0].name if x.cands else x.text), x)
            carry = next(iter(spells_seen.values())) if len(spells_seen) == 1 else None
            cl += _spell_claims(sent, mentions, base, carry)
            for m in _COORD_PAREN.finditer(sent):
                x, y = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), m.group(4))
                cl.append(Claim("coord", span=m.group(0), value=(float(x), float(y)), **base))
            for t in TOKEN_RE.finditer(sent):
                if t.group(1) == "m" and "@" in t.group(2):
                    mm = re.search(r"@\s*(\d{1,2}(?:\.\d+)?)\s*,\s*(\d{1,2}(?:\.\d+)?)", t.group(2))
                    if mm:
                        cl.append(Claim("coord", span=t.group(0), value=(float(mm.group(1)), float(mm.group(2))), **base))
            used_nums = set()
            for m in _COUNT.finditer(sent):
                if m.group(2) == "단계" and not re.search(r"\d+\s*단계\s*(?:로|짜리|입니다|이며|체인|연퀘)", sent[m.start():m.end() + 6]):
                    continue
                cl.append(Claim("count", span=m.group(0).strip(), value=int(m.group(1)),
                                extra={"unit": m.group(2), "qual": m.group(3) or ""}, **base))
                used_nums.add(m.start())
            uni = _UNIVERSAL.search(sent)
            # '두 주문 모두', '3개 모두' 는 열거한 항목에 대한 말이지 전체 목록에 대한 일반화가 아니다
            if uni and re.search(r"(?:^|\s)(?:두|세|네|다섯|\d+\s*(?:개|가지|곳|명)?)\s*\S{0,6}\s*$",
                                 sent[:uni.start()].split(",")[-1][-12:]):
                uni = None
            if uni:
                # 전칭 바로 뒤(12자 안)의 레벨만: '모두 12레벨'. '모두 비전 계열이며, 현재 레벨 25' 는 묶지 않는다
                lv = re.match(r"[^.,\d]{0,12}?(?:(?<!\d)(\d{1,2})\s*레벨|레벨\s*(\d{1,2})(?!\d))", sent[uni.end():])
                lv = lv if lv and int(lv.group(1) or lv.group(2)) != _int((ctx or {}).get("level")) else None
                if lv:
                    subj = next((x for x in mentions if x.topic and x.kinds() & FACT_KINDS), None) or \
                        next((x for x in mentions if x.kinds() & FACT_KINDS), None) or topic
                    n = int(lv.group(1) or lv.group(2))
                    cl = [c for c in cl if not (c.kind == "level" and c.value == n)]
                    cl.append(Claim("universal", span=sent[uni.start():uni.end() + lv.end()], mention=subj, value=n,
                                    extra={"attr": "level"}, **base))
            for m in _NUMBER.finditer(sent):
                cl.append(Claim("number", span=m.group(0), value=m.group(1), extra={"unit": m.group(2)}, **base))
            # 엔티티 언급(의견 문장에서는 만들지 않는다)
            if stype == "fact":
                for x in mentions:
                    if x.token is None and x.cands and x.kinds() <= MENTION_SKIP_KINDS:
                        continue
                    if x.token and x.token[0] == "m":
                        continue
                    cl.append(Claim("entity", span=sent[x.start:x.end], mention=x, **base))
            topic = next((x for x in mentions if x.topic and x.kinds() & FACT_KINDS), topic)
            cl = _dedupe_claims(cl)
            for c in cl:
                c.sentence_type = stype
            out.extend(cl or [Claim("none", span="", sentence_type=stype if stype == "opinion" else "general", **base)])
    return out


# ---------------------------------------------------------------- 판정
@dataclass
class Verdict:
    claim: Claim
    verdict: str
    basis: str = "none"
    reason: str = ""
    evidence: list = field(default_factory=list)   # 증거 항목 ID

    def brief(self) -> dict:
        return {**self.claim.brief(), "verdict": self.verdict, "basis": self.basis, "reason": self.reason,
                "evidence": self.evidence, "sentence": self.claim.sentence}


def _names_of(m: Mention) -> set:
    out = {norm(m.text)}
    for e in m.cands:
        out.add(norm(e.name))
        if e.name_en:
            out.add(norm(e.name_en))
    return {x for x in out if x}


def _corpus_recs(m: Mention, c: Corpus) -> list[Record]:
    recs = []
    for n in _names_of(m):
        recs += c.records.get(n, [])
    if m.token and m.token[1].isdigit():
        tid = int(m.token[1])
        recs += [r for rs in c.records.values() for r in rs if _int(r.eid) == tid and r not in recs]
    return recs


def _in_text(names: set, text: str) -> bool:
    return any(len(n) >= 2 and n in text for n in names)


def _v_entity(cl: Claim, c: Corpus, ctx) -> Verdict:
    m = cl.mention
    if m.token and m.token[0] != "m" and m.token[1].isdigit():
        tid = int(m.token[1])
        if tid in c.ids:
            return Verdict(cl, "supported", "corpus", "ID가 도구 결과에 있음")
        if tid in c.ctx_ids:
            return Verdict(cl, "supported", "ctx", "퀘스트 로그의 ID")
        if tid >= 100 and re.search(rf"(?<!\d){tid}(?!\d)", c.raw_text):
            return Verdict(cl, "supported", "corpus", "ID가 도구 본문에 있음")
        return Verdict(cl, "unsupported", "none", "도구 결과와 퀘스트 로그에 없는 ID")
    names = _names_of(m)
    if _in_text(names, c.text):
        return Verdict(cl, "supported", "corpus", "이름이 도구 결과에 있음")
    if _in_text(names, c.ctx_text):
        return Verdict(cl, "supported", "ctx", "[캐릭터]/퀘스트 로그의 이름")
    if _in_text(names, c.question):
        return Verdict(cl, "supported", "ctx", "질문에 나온 이름(언급만)")
    return Verdict(cl, "unsupported", "none", "도구 결과에 없는 이름")


def _fac_from_recs(recs) -> tuple[set, list]:
    facs, ev = set(), []
    for r in recs:
        if r.faction in ("Alliance", "Horde", "contested", "both", "hostile", "unknown"):
            facs.add(r.faction)
            ev.append(r.entry)
    return facs, ev


def _v_faction(cl: Claim, c: Corpus, ctx) -> Verdict:
    m, fac = cl.mention, cl.value
    recs = [r for r in _corpus_recs(m, c) if r.kind in (None, "place", "npc", "quest", "dungeon")]
    facs, ev = _fac_from_recs(recs)
    hard = facs & set(FACTIONS)
    if hard and len(hard) == 1:
        truth = next(iter(hard))
        if not cl.neg:
            return (Verdict(cl, "supported", "corpus", f"도구 결과: {truth}", ev) if truth == fac else
                    Verdict(cl, "contradicted", "corpus", f"도구 결과는 {truth}인데 {fac}라고 함", ev))
        return (Verdict(cl, "supported", "corpus", f"도구 결과: {truth}(부정문 일치)", ev) if truth != fac else
                Verdict(cl, "contradicted", "corpus", f"도구 결과는 {truth}인데 아니라고 함", ev))
    if facs and not hard:
        return Verdict(cl, "unverifiable", "corpus", f"도구 결과의 진영 {sorted(facs)}", ev)
    # 웹/위키 본문: 이름과 진영 낱말이 가까이 함께 나오면 지지(모순 판정은 하지 않는다)
    if not cl.neg:
        words = [k for k, v in FACTION_WORDS.items() if v == fac] + [fac]
        for n in _names_of(m):
            for hit in re.finditer(re.escape(n), c.text):
                win = c.text[max(0, hit.start() - 40):hit.end() + 40]
                if any(norm(w) in win for w in words):
                    return Verdict(cl, "supported", "corpus", "도구 본문에서 이름과 진영이 함께 나옴")
    # 참조(로컬 DB 사전): 후보가 모두 같은 진영일 때만
    lf = {e.faction for e in m.cands if e.kind in ("place", "npc", "quest", "dungeon")}
    if len(lf) == 1 and next(iter(lf)) in FACTIONS:
        truth = next(iter(lf))
        ok = (truth == fac) != cl.neg
        return Verdict(cl, "supported" if ok else "contradicted", "reference",
                       f"로컬 DB: {truth}(이번 질의에서 조회하지 않음)")
    return Verdict(cl, "unsupported" if not lf - {"unknown", None} else "unverifiable", "none",
                   "진영 근거 없음" if not lf - {"unknown", None} else f"로컬 DB 진영 {sorted(x for x in lf if x)}")


def _v_level(cl: Claim, c: Corpus, ctx) -> Verdict:
    m, n = cl.mention, cl.value
    recs = [r for r in _corpus_recs(m, c) if r.levels]
    if recs:
        if any(n in r.levels for r in recs):
            return Verdict(cl, "supported", "corpus", "도구 결과의 레벨", [r.entry for r in recs][:3])
        rng = [r for r in recs if len(r.levels) >= 2 and min(r.levels) <= n <= max(r.levels)]
        if rng:
            return Verdict(cl, "supported", "corpus", "도구 결과의 레벨 범위 안", [r.entry for r in rng][:3])
        # 같은 이름의 레코드가 하나뿐이고 퀘스트/아이템이면 모순, 아니면 미지지
        if len({r.eid for r in recs}) == 1 and recs[0].kind in ("quest", "item", None):
            return Verdict(cl, "contradicted", "corpus", f"도구 결과의 레벨은 {sorted(recs[0].levels)}",
                           [recs[0].entry])
        return Verdict(cl, "unsupported", "corpus", f"도구 결과 레벨 {sorted(set().union(*[r.levels for r in recs]))}과 다름")
    if _int(n) is not None and n == _int((ctx or {}).get("level")):
        return Verdict(cl, "unverifiable", "ctx", "플레이어 레벨과 같은 수치(대상 불명확)")
    lv = [e for e in m.cands if e.level or e.min_level]
    if lv and any(n in (e.level, e.min_level) or (e.level_max and (e.level or 0) <= n <= e.level_max) for e in lv):
        return Verdict(cl, "supported", "reference", "로컬 DB 레벨과 일치(이번 질의에서 조회하지 않음)")
    return Verdict(cl, "unsupported", "none", "레벨 근거 없음")


def _ranks(m: Mention, c: Corpus) -> tuple[list, str, list]:
    recs = [r for r in _corpus_recs(m, c) if r.ranks]
    if recs:
        rk = sorted({t for r in recs for t in r.ranks if t[1] is not None}, key=lambda t: (t[1], t[0] or 0))
        return rk, "corpus", [r.entry for r in recs][:3]
    rk = sorted({t for e in m.cands if e.kind == "spell" for t in e.ranks}, key=lambda t: (t[1], t[0] or 0))
    return rk, "reference" if rk else "none", []


def _v_learn(cl: Claim, c: Corpus, ctx) -> Verdict:
    rk, basis, ev = _ranks(cl.mention, c)
    if not rk:
        return Verdict(cl, "unsupported", "none", "랭크 표 근거 없음")
    lv = {t[1] for t in rk}
    rank = cl.extra.get("rank")
    if rank is not None:
        want = {t[1] for t in rk if t[0] == rank}
        if not want:
            return Verdict(cl, "unsupported", basis, f"{rank}랭크가 표에 없음", ev)
        ok = cl.value in want
        return Verdict(cl, "supported" if ok else "contradicted", basis,
                       f"{rank}랭크 습득 레벨 {sorted(want)}" + ("" if basis == "corpus" else "(로컬 DB)"), ev)
    ok = cl.value in lv
    return Verdict(cl, "supported" if ok else "contradicted", basis,
                   f"습득 레벨 {sorted(lv)[:12]}" + ("" if basis == "corpus" else "(로컬 DB)"), ev)


def _v_coord(cl: Claim, c: Corpus, ctx) -> Verdict:
    x, y = cl.value
    near = [e for (cx, cy, e) in c.coords if abs(cx - x) <= 1.0 and abs(cy - y) <= 1.0]
    if near:
        return Verdict(cl, "supported", "corpus", "도구 결과 좌표와 1.0 안", near[:3])
    meta = (ctx or {}).get("meta") or {}
    if isinstance(meta.get("x"), (int, float)) and isinstance(meta.get("y"), (int, float)) \
            and abs(float(meta["x"]) - x) <= 1.0 and abs(float(meta["y"]) - y) <= 1.0:
        return Verdict(cl, "supported", "ctx", "플레이어 현재 좌표")
    return Verdict(cl, "unsupported", "none", "도구 결과에 없는 좌표")


def _v_count(cl: Claim, c: Corpus, ctx) -> Verdict:
    n, q = cl.value, cl.extra.get("qual", "")
    counts = [(v, e) for v, e in c.counts]
    if q in ("이상", "넘는", "넘게", "넘"):
        hit = [e for v, e in counts if v >= n and v <= max(n * 3, n + 20)]
    elif q in ("이하", "미만"):
        hit = [e for v, e in counts if v <= n]
    elif q in ("여", "정도", "가량", "남짓", "안팎"):
        hit = [e for v, e in counts if abs(v - n) <= max(2, n * 0.15)]
    else:
        hit = [e for v, e in counts if v == n]
    if hit:
        return Verdict(cl, "supported", "corpus", "도구 결과 건수와 맞음", hit[:3])
    if re.search(rf"(?<!\d){n}\s*{re.escape(cl.extra.get('unit', ''))}", c.raw_text):
        return Verdict(cl, "supported", "corpus", "도구 본문에 같은 수량 표현")
    return Verdict(cl, "unsupported", "none", "도구 결과에 그 건수가 없음")


def _v_universal(cl: Claim, c: Corpus, ctx) -> Verdict:
    n = cl.value
    owners = _names_of(cl.mention) if cl.mention else set()
    lists = [L for L in c.lists if any(_int(it.get("level")) is not None for it in L.items)]
    mine = [L for L in lists if L.owner in owners] if owners else []
    pool = mine or lists
    if not pool:
        return Verdict(cl, "unsupported", "none", "전체를 확인할 목록이 도구 결과에 없음")
    for L in pool:
        vals = [_int(it.get("level")) for it in L.items if _int(it.get("level")) is not None]
        other = sorted({v for v in vals if v != n})
        if other and mine:
            return Verdict(cl, "contradicted", "corpus", f"도구 결과 목록에 {other[:5]}레벨 항목이 있음", [L.entry])
        if other:
            return Verdict(cl, "unsupported", "corpus", f"도구 결과 목록에 다른 레벨({other[:5]})이 있음", [L.entry])
    if all(not L.partial for L in pool):
        return Verdict(cl, "supported", "corpus", "전체 목록이 모두 그 레벨", [L.entry for L in pool][:3])
    L = next(L for L in pool if L.partial)
    return Verdict(cl, "unsupported", "corpus",
                   f"표본 일반화: 도구는 {L.count if L.count is not None else '?'}건 중 {len(L.items)}건만 보여 줌", [L.entry])


def _v_number(cl: Claim, c: Corpus, ctx) -> Verdict:
    pat = norm(f"{cl.value}{cl.extra.get('unit', '')}")
    if pat in c.text:
        return Verdict(cl, "supported", "corpus", "도구 본문에 같은 수치와 단위")
    return Verdict(cl, "unsupported", "none", "도구 결과에 없는 수치")


def _v_opposite(cl: Claim, c: Corpus, ctx) -> Verdict:
    return Verdict(cl, "contradicted", "corpus", cl.extra.get("why", "반대 진영/종족 대상"))


_CHECK = {"entity": _v_entity, "faction": _v_faction, "level": _v_level, "learn": _v_learn, "rank": _v_learn,
          "coord": _v_coord, "count": _v_count, "universal": _v_universal, "number": _v_number,
          "opposite_target": _v_opposite}
_WARN_RE = re.compile(r"피하|조심|주의|적대|공격|접근할 수 없|들어갈 수 없|불가|반대 진영|없습니다|아닙니다|못합니다")


def verify(claims, corpus: Corpus, ctx: dict | None = None) -> list[Verdict]:
    out = []
    for cl in claims:
        if cl.kind == "none":
            out.append(Verdict(cl, "opinion" if cl.sentence_type in ("opinion", "hedge") else "general", "none",
                               {"question": "질문 문장", "hedge": "추측·유보 문장", "opinion": "의견·조언 문장"}.get(
                                   cl.sentence_type, "확인할 주장 없음")))
            continue
        if cl.kind == "entity" and cl.mention is not None:
            # 진영/종족 필터 일관성: 도구가 반대 진영·종족으로 표기한 NPC/퀘스트를 그대로 안내하면 모순
            recs = _corpus_recs(cl.mention, corpus)
            bad = [r for r in recs if r.flags.get("opposite_faction") or r.flags.get("opposite_race")
                   or r.flags.get("race_ok") is False]
            if bad and len(recs) == len(bad) and not _WARN_RE.search(cl.sentence):
                out.append(Verdict(cl, "contradicted", "corpus", "도구가 반대 진영/종족 대상으로 표기한 항목을 안내함",
                                   [bad[0].entry]))
                continue
        fn = _CHECK.get(cl.kind)
        out.append(fn(cl, corpus, ctx) if fn else Verdict(cl, "unverifiable", "none", "판정기 없음"))
    return out


def sentence_status(vs: list[Verdict]) -> str:
    """문장 하나의 판정들 → supported | ref_only | unsupported | contradicted | general | opinion"""
    real = [v for v in vs if v.verdict in ("supported", "unsupported", "contradicted")]
    if not real:
        kinds = {v.verdict for v in vs}
        return "opinion" if "opinion" in kinds else "general"
    if any(v.verdict == "contradicted" for v in real):
        return "contradicted"
    rel = [v for v in real if v.claim.kind != "entity"]
    ent = [v for v in real if v.claim.kind == "entity"]
    # 관계·수치 주장이 하나라도 미지지면 미지지. 엔티티 언급만 있으면 전부 미지지일 때만 미지지(정밀도 우선)
    if any(v.verdict == "unsupported" for v in rel) or (ent and not rel and all(v.verdict == "unsupported" for v in ent)):
        return "unsupported"
    if any(v.verdict == "supported" and v.basis == "reference" for v in real):
        return "ref_only"
    return "supported"


def summarize(verdicts: list[Verdict], n_lines: int | None = None) -> dict:
    """줄·문장·주장 집계. ratio = 근거 있는(도구/ctx) 문장 / 판정 가능 문장. 판정 가능 문장이 없으면 ratio=None."""
    claims = [v for v in verdicts if v.claim.kind != "none" and v.verdict in ("supported", "unsupported", "contradicted")]
    sup = sum(1 for v in claims if v.verdict == "supported" and v.basis in ("corpus", "ctx"))
    ref = sum(1 for v in claims if v.verdict == "supported" and v.basis == "reference")
    uns = sum(1 for v in claims if v.verdict == "unsupported")
    con = sum(1 for v in claims if v.verdict == "contradicted")
    sents: dict = {}
    for v in verdicts:
        sents.setdefault((v.claim.line, v.claim.sent), []).append(v)
    sstat = {k: sentence_status(vs) for k, vs in sents.items()}
    checkable = [s for s in sstat.values() if s in ("supported", "ref_only", "unsupported", "contradicted")]
    s_sup = sum(1 for s in checkable if s == "supported")
    lines = []
    for li in range(n_lines if n_lines is not None else (max((k[0] for k in sents), default=-1) + 1)):
        st = [sstat[k] for k in sorted(sents) if k[0] == li]
        worst = max(st, key=lambda s: {"contradicted": 5, "unsupported": 4, "ref_only": 3, "supported": 2,
                                       "opinion": 1, "general": 0}[s]) if st else "general"
        reasons = [v.reason for k in sorted(sents) if k[0] == li for v in sents[k]
                   if v.verdict in ("unsupported", "contradicted")][:3]
        lines.append({"i": li, "status": worst, "reasons": reasons})
    return {"ratio": round(s_sup / len(checkable), 3) if checkable else None,
            "claim_ratio": round(sup / len(claims), 3) if claims else None,
            "n_claims": len(claims), "n_supported": sup, "n_ref_only": ref, "n_unsupported": uns,
            "n_contradicted": con, "n_sentences": len(sstat), "n_checkable": len(checkable),
            "n_sent_supported": s_sup, "n_sent_ref_only": sum(1 for s in checkable if s == "ref_only"),
            "n_sent_unsupported": sum(1 for s in checkable if s == "unsupported"),
            "n_sent_contradicted": sum(1 for s in checkable if s == "contradicted"), "lines": lines}


CONF_ORDER = ("low", "mid", "high")


def grounded_conf(conf: str, summary: dict, n_tools: int | None = None) -> tuple[str, str | None]:
    """2단계 신뢰도 규칙(제안): 모순 ≥1 → low, 근거 비율 < 0.5 → low, < 0.8 → 최대 mid. 반환 (conf, 사유)."""
    c = conf if conf in CONF_ORDER else "low"
    if summary.get("n_contradicted"):
        return "low", "contradicted"
    r = summary.get("ratio")
    if n_tools == 0 and c != "low":
        return "low", "no_tools"
    if r is None:
        return c, None
    if r < 0.5:
        return "low", "ratio<0.5"
    if r < 0.8 and c == "high":
        return "mid", "ratio<0.8"
    return c, None


def render_tokens(text: str, lex: Lexicon, entities: dict | None = None) -> str:
    """{q:ID} 등을 사람이 읽는 이름으로(채점용). {m:이름@x,y} → '이름 (x, y)'. 모르는 ID 는 토큰 원문 유지."""
    ents = entities or {}

    def sub(m):
        kind, val = m.group(1), m.group(2).strip()
        if kind == "m":
            nm, _, xy = val.partition("@")
            return f"{nm.strip()} ({xy.strip()})" if xy else nm.strip()
        e = ents.get(f"{kind}:{val}") if val.isdigit() else None
        if isinstance(e, dict) and (e.get("ko") or e.get("n")):
            return str(e.get("ko") or e.get("n"))
        le = lex.by_token(kind, val)
        if le is not None:
            return le.name
        return val if not val.isdigit() else m.group(0)
    return TOKEN_RE.sub(sub, str(text or ""))


def grade(lines, tool_events, lex: Lexicon, ctx: dict | None = None, question: str | None = None) -> dict:
    """편의 함수: corpus → 주장 → 판정 → 집계. 반환 {summary, verdicts(brief)}."""
    corpus = build_corpus(tool_events, ctx, question)
    vs = verify(extract_claims(lines, lex, ctx), corpus, ctx)
    return {"summary": summarize(vs, n_lines=len(lines or [])), "verdicts": [v.brief() for v in vs],
            "corpus": {"entries": corpus.entries, "n_records": sum(len(x) for x in corpus.records.values()),
                       "n_coords": len(corpus.coords)}}
