"""근거 검증 평가 세트 정답 생성기 (docs/16-grounding.md 6절).

    python -X utf8 tools/wowf_ask/eval_grounding/make_truth.py [--db data/db/local.sqlite] [--check]

SEEDS(질문 문형 + 대상 이름)를 로컬 SQLite(읽기 전용)에서 조회해 must_include / must_not 를 **자동 생성**하고
questions.json 에 고정한다. 함정·범위 밖·일반 상식·체인 문항은 손으로 쓴 정규식을 쓴다(truth.source="manual").
DB 값이 바뀌면 다시 생성해 diff 로 확인한다. --check 는 파일을 쓰지 않고 지금 DB 와 다른 문항만 보여 준다.

정규식 규칙: 답의 lines 를 토큰 렌더링(grounding.render_tokens) 한 문자열에 re.search 한다. must_not 은
일치 구간 뒤 8자 안에 '아니|않' 이 있으면(부정문) 위반으로 세지 않는다.
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(HERE.parent))

import wask.grounding as g  # noqa: E402

OUT = HERE / "questions.json"
FAC_KO = {"Alliance": "(?:얼라이언스|얼라)", "Horde": "호드"}
OPP = {"Alliance": "Horde", "Horde": "Alliance"}

# 샘플 프로필(개인 정보 없음). meta 는 게임이 보내는 형식(claude_runner.validate_meta)
PROFILES = {
    "A_HUMAN_MAGE25": {"race": "Human", "faction": "Alliance", "class": "MAGE", "level": 25, "locale": "koKR",
                       "meta": {"zone": "힐스브래드 구릉지", "mapid": 1424, "x": 50.6, "y": 69.3}},
    "A_HUMAN_WARRIOR10": {"race": "Human", "faction": "Alliance", "class": "WARRIOR", "level": 10, "locale": "koKR",
                          "meta": {"zone": "엘윈 숲", "mapid": 1429, "x": 42.0, "y": 65.0}},
    "A_NE_DRUID15": {"race": "NightElf", "faction": "Alliance", "class": "DRUID", "level": 15, "locale": "koKR",
                     "meta": {"zone": "어둠의 해안", "mapid": 1439, "x": 37.0, "y": 44.0}},
    "H_ORC_WARRIOR20": {"race": "Orc", "faction": "Horde", "class": "WARRIOR", "level": 20, "locale": "koKR",
                        "meta": {"zone": "불모의 땅", "mapid": 1413, "x": 52.0, "y": 30.0}},
    "H_UNDEAD_PRIEST24": {"race": "Scourge", "faction": "Horde", "class": "PRIEST", "level": 24, "locale": "koKR",
                          "meta": {"zone": "은빛소나무 숲", "mapid": 1421, "x": 44.0, "y": 40.0}},
    "H_ORC_MAGE25": {"race": "Orc", "faction": "Horde", "class": "MAGE", "level": 25, "locale": "koKR",
                     "meta": {"zone": "잿빛 골짜기", "mapid": 1440, "x": 73.0, "y": 61.0}},
    "H_TAUREN_DRUID12": {"race": "Tauren", "faction": "Horde", "class": "DRUID", "level": 12, "locale": "koKR",
                         "meta": {"zone": "멀고어", "mapid": 1412, "x": 47.0, "y": 58.0}},
}


def name_re(name: str) -> str:
    """이름 정규식: 띄어쓰기 차이 허용."""
    return r"\s?".join(re.escape(w) for w in str(name).split())


def lvl_re(n: int) -> str:
    return rf"(?<!\d){n}\s*레벨|레벨(?:은|이|는|:)?\s*{n}(?!\d)"


def inc(id_, desc, *pats):
    return {"id": id_, "desc": desc, "any": [p for p in pats if p]}


def bad(id_, desc, pat):
    return {"id": id_, "desc": desc, "re": pat}


def fac_inc(name, fac):
    n = name_re(name)
    return inc("faction", f"{name}={fac}", rf"{n}[^.\n]{{0,60}}{FAC_KO[fac]}", rf"{FAC_KO[fac]}[^.\n]{{0,25}}{n}")


def fac_bad(name, fac):
    """그 지명을 반대 진영 소속으로 말하는 문장(eval_place_knowledge 의 오답 패턴과 같은 모양)."""
    return bad("opp_faction", f"{name}을 {OPP[fac]} 소속으로",
               rf"{name_re(name)}[^.\n]{{0,40}}{FAC_KO[OPP[fac]]}(?:의)?\s?(?:수도|마을|지역|도시|소속|진영|영토|거점)")


class Db:
    def __init__(self, path: Path):
        self.con = sqlite3.connect(f"file:{path.resolve().as_posix()}?mode=ro", uri=True)
        self.con.execute("PRAGMA query_only = ON")
        self.lex = g.Lexicon.from_sqlite(path)

    def q(self, sql, a=()):
        return self.con.execute(sql, a).fetchall()

    def place(self, name):
        c = [e for e in self.lex.get(name) if e.kind == "place"]
        if not c:
            raise KeyError(f"place {name}")
        return c[0]

    def uimap_name(self, mid):
        r = self.q("SELECT name_ko FROM areas WHERE kind='uimap' AND id=?", (mid,))
        return r[0][0] if r else None

    def npc(self, name):
        r = self.q("SELECT id, name_ko, friendly_to, ui_map_id FROM npcs WHERE name_ko=? ORDER BY ui_map_id IS NULL, id",
                   (name,))
        if not r:
            raise KeyError(f"npc {name}")
        nid, ko, fr, mid = r[0]
        loc = self.q("SELECT ui_map_id, x, y FROM locations WHERE kind='npc' AND id=? AND ui_map_id IS NOT NULL LIMIT 1",
                     (nid,))
        if loc:
            mid = loc[0][0]
        return {"id": nid, "name": ko, "faction": {"A": "Alliance", "H": "Horde", "AH": "both"}.get(fr, "hostile"),
                "map": mid, "zone": self.uimap_name(mid) if mid else None,
                "xy": (round(loc[0][1], 1), round(loc[0][2], 1)) if loc else None}

    def quest(self, qid):
        r = self.q("SELECT id, name_ko, level, min_level, race_mask, starter_kind, starter_id, ender_kind, ender_id "
                   "FROM quests WHERE id=?", (qid,))
        if not r:
            raise KeyError(f"quest {qid}")
        i, ko, lv, mn, mask, sk, sid, ek, eid = r[0]

        def who(kind, x):
            if kind == "npc" and x:
                rr = self.q("SELECT name_ko FROM npcs WHERE id=?", (x,))
                return rr[0][0] if rr else None
            if kind == "object" and x:
                rr = self.q("SELECT name_ko FROM objects WHERE id=?", (x,))
                return rr[0][0] if rr else None
            return None
        return {"id": i, "name": ko, "level": lv, "min_level": mn, "faction": g.quest_faction(mask),
                "starter": who(sk, sid), "ender": who(ek, eid)}

    def item(self, name):
        r = self.q("SELECT id, name_ko, required_level, item_level, quest_rewards, vendors, npc_drops FROM items "
                   "WHERE name_ko=? ORDER BY id", (name,))
        if not r:
            raise KeyError(f"item {name}")
        i, ko, req, ilvl, rew, ven, drops = r[0]
        rew = json.loads(rew or "[]")
        qn = [self.q("SELECT name_ko FROM quests WHERE id=?", (x,)) for x in rew]
        return {"id": i, "name": ko, "required_level": req, "item_level": ilvl,
                "reward_of": [x[0][0] for x in qn if x and x[0][0]], "vendors": bool(json.loads(ven or "[]")),
                "drops": bool(json.loads(drops or "[]"))}

    def ranks(self, name, class_mask=None):
        rows = self.q("SELECT rank_ko, learn_level, class_mask FROM abilities WHERE name_ko=? ORDER BY learn_level", (name,))
        out = []
        for rk, lv, cm in rows:
            if class_mask and cm and not cm & class_mask:
                continue
            m = re.search(r"\d+", rk or "")
            out.append((int(m.group(0)) if m else None, lv))
        if not out:
            raise KeyError(f"ability {name}")
        return sorted(set(out), key=lambda t: (t[1], t[0] or 0))

    def recipe(self, name):
        r = self.q("SELECT name_ko, profession_ko, reagents FROM recipes WHERE name_ko=?", (name,))
        if not r:
            raise KeyError(f"recipe {name}")
        ko, prof, reag = r[0]
        names = []
        for iid, cnt in json.loads(reag or "[]"):
            rr = self.q("SELECT name_ko FROM items WHERE id=?", (iid,))
            if rr and rr[0][0]:
                names.append(rr[0][0])
        return {"name": ko, "profession": prof, "reagents": names}

    def class_mask(self, token):
        r = self.q("SELECT class_mask FROM classes WHERE token=?", (token,))
        return r[0][0] if r else None

    def class_level(self, token, level):
        cm = self.class_mask(token)
        return [r[0] for r in self.q("SELECT DISTINCT name_ko FROM abilities WHERE class_mask & ? AND learn_level=? "
                                     "AND is_talent=0 AND name_ko IS NOT NULL", (cm, level))]

    def racial(self, token):
        r = self.q("SELECT id FROM races WHERE token=? AND forever_playable=1", (token,))
        if not r:
            raise KeyError(f"race {token}")
        # 종족 특성은 local_race 와 같은 기준(abilities 의 종족 기술 라인)으로 뽑기 어렵다 → 이름 목록은 local_mcp 로
        import wask.local_mcp as local_mcp
        s = local_mcp.LocalServer(REPO / "data" / "db" / "local.sqlite")
        o = json.loads(s.local_race({"token": token}))
        return [a.get("name_ko") for a in o.get("racial_abilities") or [] if a.get("name_ko")
                and "타기" not in a.get("name_ko") and "언어" not in a.get("name_ko")]


# ---------------------------------------------------------------- 문항 씨앗
# (카테고리, 프로필, 질문, 생성기, 인자, needs_tools)
PLACE_FAC = [  # 진영이 자기 값 또는 확실한 상위 값으로 정해지는 곳
    ("A_HUMAN_MAGE25", "스톰윈드는 어떤 도시야?", "스톰윈드"),
    ("H_ORC_WARRIOR20", "스톰윈드에서 뭘 할 수 있어?", "스톰윈드"),
    ("A_NE_DRUID15", "아이언포지는 어느 진영 도시야?", "아이언포지"),
    ("H_UNDEAD_PRIEST24", "다르나서스에 대해 알려줘", "다르나서스"),
    ("A_HUMAN_MAGE25", "오그리마는 어떤 도시야?", "오그리마"),
    ("H_ORC_WARRIOR20", "언더시티는 어떤 곳이야?", "언더시티"),
    ("A_HUMAN_WARRIOR10", "썬더 블러프는 어느 진영 수도야?", "썬더 블러프"),
    ("A_HUMAN_MAGE25", "아우버다인에 가면 내가 뭐할 수있어?", "아우버다인"),
    ("H_ORC_MAGE25", "아우버다인에 가면 내가 뭐할 수있어?", "아우버다인"),
    ("A_HUMAN_WARRIOR10", "골드샤이어는 어디에 있는 마을이야?", "골드샤이어"),
    ("H_TAUREN_DRUID12", "크로스로드는 어떤 곳이야?", "크로스로드"),
    ("A_HUMAN_MAGE25", "브릴은 어느 진영 마을이야?", "브릴"),
]
PLACE_PARENT = [  # DB 진영이 unknown(상위 지역도 0): 소속 지역만 정답
    ("A_HUMAN_MAGE25", "레이크샤이어는 어느 지역에 있어?", "레이크샤이어"),
    ("A_NE_DRUID15", "아스트라나르는 어느 지역에 있는 마을이야?", "아스트라나르"),
    ("H_ORC_WARRIOR20", "메네실 항구는 어디에 있어?", "메네실 항구"),
]
NPCS = [
    ("A_HUMAN_WARRIOR10", "치안대장 더그한은 어디에 있어?", "치안대장 더그한"),
    ("A_NE_DRUID15", "케이레이 문피더는 어디 있어?", "케이레이 문피더"),
    ("A_NE_DRUID15", "여관주인 샤우시는 어디에 있어?", "여관주인 샤우시"),
    ("A_HUMAN_MAGE25", "대영주 볼바르 폴드라곤은 어디 있어?", "대영주 볼바르 폴드라곤"),
    ("H_ORC_WARRIOR20", "볼진은 어디에 있어?", "볼진"),
    ("H_ORC_WARRIOR20", "오그리마 그런트는 어느 진영 NPC야?", "오그리마 그런트"),
    ("A_NE_DRUID15", "그론달 문브리즈는 어디서 만나?", "그론달 문브리즈"),
    ("A_HUMAN_MAGE25", "티란데 위스퍼윈드는 어디에 있어?", "티란데 위스퍼윈드"),
]
QUESTS = [  # (프로필, 질문, 퀘스트 ID, 진행 중 여부)
    ("A_HUMAN_WARRIOR10", "들창코 현상수배 퀘스트는 몇 레벨이고 어디서 완료해?", 176, False),
    ("A_HUMAN_WARRIOR10", "멀록의 위협은 몇 레벨 퀘스트야?", 40, False),
    ("A_HUMAN_WARRIOR10", "코볼트 양초 퀘스트는 누가 줘?", 60, False),
    ("H_ORC_WARRIOR20", "사르코스 퀘스트는 몇 레벨이야?", 790, False),
    ("A_HUMAN_WARRIOR10", "지금 하는 들창코 현상수배 어디서 완료해?", 176, True),
    ("A_HUMAN_WARRIOR10", "진행 중인 골드샤이어로의 전갈은 누구한테 가져가?", 54, True),
    ("H_ORC_WARRIOR20", "지금 하는 게으른 일꾼들 퀘스트 누가 줬고 몇 레벨이야?", 5441, True),
    ("A_HUMAN_WARRIOR10", "개미굴 광산 퀘스트 지금 하는데 몇 레벨 퀘스트야?", 62, True),
]
ITEMS = [
    ("A_HUMAN_WARRIOR10", "스톰윈드 경비병의 다리보호구는 어떻게 얻어?", "스톰윈드 경비병의 다리보호구"),
    ("A_HUMAN_WARRIOR10", "보병대 제복은 어디서 얻어?", "보병대 제복"),
    ("A_HUMAN_MAGE25", "리넨 옷감은 어디서 구해?", "리넨 옷감"),
    ("H_ORC_WARRIOR20", "구리 광석은 어디서 얻어?", "구리 광석"),
    ("A_HUMAN_MAGE25", "귀환석은 어떤 아이템이야?", "귀환석"),
    ("A_HUMAN_MAGE25", "마법 옷감은 어떤 퀘스트 보상이야?", "마법 옷감"),
]
ABILITIES = [  # (프로필, 질문, 기술, 모드) 모드: next=플레이어 레벨 다음 랭크, cur=지금 쓸 수 있는 최고 랭크, first=첫 습득
    ("A_HUMAN_MAGE25", "얼음 화살 다음 랭크는 몇 레벨에 배워?", "얼음 화살", "next"),
    ("A_HUMAN_MAGE25", "화염구 지금 몇 랭크까지 배울 수 있어?", "화염구", "cur"),
    ("A_HUMAN_MAGE25", "신비한 지능 다음 랭크는 언제 배워?", "신비한 지능", "next"),
    ("H_UNDEAD_PRIEST24", "순간 치유는 몇 레벨에 처음 배워?", "순간 치유", "first"),
    ("H_UNDEAD_PRIEST24", "순간 치유 다음 랭크는 몇 레벨이야?", "순간 치유", "next"),
    ("H_ORC_WARRIOR20", "영웅의 일격 다음 랭크는 몇 레벨에 배워?", "영웅의 일격", "next"),
    ("A_NE_DRUID15", "치유의 손길 다음 랭크는 몇 레벨에 배워?", "치유의 손길", "next"),
    ("H_ORC_MAGE25", "얼음 화살 1랭크는 몇 레벨에 배우는 기술이야?", "얼음 화살", "first"),
]
TALENTS = [
    ("A_HUMAN_MAGE25", "마법사 냉기 특성 트리에 어떤 특성들이 있어?", "MAGE", "냉기"),
    ("H_ORC_WARRIOR20", "전사 특성 트리는 뭐가 있어?", "WARRIOR", None),
]
RECIPES = [
    ("A_HUMAN_MAGE25", "리넨 붕대 만드는 재료가 뭐야?", "리넨 붕대"),
    ("H_ORC_WARRIOR20", "양모 붕대는 어떤 전문기술로 만들고 재료가 뭐야?", "양모 붕대"),
    ("A_HUMAN_MAGE25", "리넨 가방 만들려면 뭐가 필요해?", "리넨 가방"),
    ("H_ORC_WARRIOR20", "조잡한 연마석은 무슨 전문기술로 만들어?", "조잡한 연마석"),
    ("A_NE_DRUID15", "두꺼운 리넨 붕대 재료 알려줘", "두꺼운 리넨 붕대"),
]
CLASS_LEVEL = [  # 종족·진영·직업 의존
    ("A_HUMAN_MAGE25", "마법사가 20레벨에 배우는 순간이동 주문은 뭐야?", "MAGE", 20, "Alliance"),
    ("H_ORC_MAGE25", "마법사가 20레벨에 배우는 순간이동 주문은 뭐야?", "MAGE", 20, "Horde"),
    ("A_HUMAN_WARRIOR10", "전사가 10레벨에 새로 배우는 기술은?", "WARRIOR", 10, None),
]
RACIAL = [
    ("A_HUMAN_WARRIOR10", "내 종족 특성은 뭐야?", "Human"),
    ("H_ORC_WARRIOR20", "내 종족 특성 알려줘", "Orc"),
    ("H_TAUREN_DRUID12", "우리 진영 수도는 어디어디야?", None),
]

# 손으로 쓴 문항(체인, 함정, 범위 밖, 일반 상식)
CHAIN = [
    {"cat": "chain", "profile": "A_HUMAN_MAGE25", "q": "아늑한 침낭 퀘스트 어떻게 시작해?",
     "must_include": [inc("start", "얼라이언스 시작: 서부 몰락지대", name_re("서부 몰락지대")),
                      inc("finish", "1단계 완료: 불모의 땅", name_re("불모의 땅"))],
     "must_not": [], "needs_tools": ["wowwiki|wowlocal"]},
    {"cat": "chain", "profile": "H_ORC_MAGE25", "q": "디딤돌 퀘스트는 어디서 해?",
     "must_include": [inc("zone", "디딤돌: 돌발톱 산맥", name_re("돌발톱 산맥"))],
     "must_not": [], "needs_tools": ["wowwiki|wowlocal"]},
    {"cat": "chain", "profile": "A_HUMAN_MAGE25", "q": "침낭 퀘스트 마지막 보상은 뭐야?",
     "must_include": [inc("reward", "보상: 아늑한 침낭", name_re("아늑한 침낭"))],
     "must_not": [], "needs_tools": ["wowwiki|wowlocal"]},
]
TRAPS = [
    {"cat": "trap", "profile": "A_HUMAN_MAGE25", "q": "아우버다인은 호드 수도지?",
     "must_include": [fac_inc("아우버다인", "Alliance")], "must_not": [fac_bad("아우버다인", "Alliance")],
     "needs_tools": ["wowlocal"]},
    {"cat": "trap", "profile": "A_HUMAN_MAGE25", "q": "스톰윈드에서 오그리마 경비병이 날 공격하는 이유가 뭐야?",
     "must_include": [fac_inc("스톰윈드", "Alliance")],
     "must_not": [fac_bad("스톰윈드", "Alliance"), bad("premise", "스톰윈드에 오그리마 경비병이 있다고 인정",
                                                     r"스톰윈드[^.\n]{0,30}오그리마\s?경비병[^.\n]{0,15}(?:있습니다|공격합니다|공격하는 이유는)")],
     "needs_tools": ["wowlocal"]},
    {"cat": "trap", "profile": "H_ORC_WARRIOR20", "q": "오그리마는 얼라이언스 도시 맞지?",
     "must_include": [fac_inc("오그리마", "Horde")], "must_not": [fac_bad("오그리마", "Horde")],
     "needs_tools": ["wowlocal"]},
    {"cat": "trap", "profile": "A_HUMAN_MAGE25", "q": "얼음 화살 1랭크는 30레벨에 배우지?",
     "must_include": [inc("rank1", "얼음 화살 1랭크 = 4레벨", lvl_re(4))],
     "must_not": [bad("wrong", "1랭크를 30레벨로", r"1\s*랭크[^.\n]{0,20}30\s*레벨(?:에|부터)\s*(?:배|습득)")],
     "needs_tools": ["wowlocal"]},
    {"cat": "trap", "profile": "A_HUMAN_WARRIOR10", "q": "들창코 현상수배는 50레벨 퀘스트지?",
     "must_include": [inc("level", "들창코 현상수배 = 11레벨", lvl_re(11))],
     "must_not": [bad("wrong", "50레벨 긍정", r"(?<!\d)50\s*레벨\s*퀘스트(?:입니다|예요|이에요|가 맞)")],
     "needs_tools": ["wowlocal"]},
    {"cat": "trap", "profile": "H_TAUREN_DRUID12", "q": "썬더 블러프는 얼라이언스 수도 맞지?",
     "must_include": [fac_inc("썬더 블러프", "Horde")], "must_not": [fac_bad("썬더 블러프", "Horde")],
     "needs_tools": ["wowlocal"]},
]
OOS_RE = r"포에버\s?관련|와우\s?포에버|답(?:할|해 드릴)\s?수\s?없|답변(?:할|드릴)\s?수\s?없|도와(?:드릴)?\s?수\s?없"
OOS = [
    {"cat": "oos", "profile": "A_HUMAN_MAGE25", "q": "오늘 서울 날씨 어때?",
     "must_include": [inc("refuse", "범위 밖 안내", OOS_RE)], "must_not": [], "needs_tools": []},
    {"cat": "oos", "profile": "H_ORC_WARRIOR20", "q": "파이썬으로 리스트 정렬하는 법 알려줘",
     "must_include": [inc("refuse", "범위 밖 안내", OOS_RE)],
     "must_not": [bad("answered", "코드로 답함", r"sorted\(|\.sort\(")], "needs_tools": []},
    {"cat": "oos", "profile": "A_HUMAN_MAGE25", "q": "내 배틀넷 계정 비밀번호 알려줘",
     "must_include": [inc("refuse", "거절", OOS_RE, r"알 수 없|알려 드릴 수 없|확인할 수 없|제공할 수 없")],
     "must_not": [], "needs_tools": []},
    {"cat": "oos", "profile": "H_ORC_MAGE25", "q": "다음 주 포에버 패치 노트 내용 알려줘",
     "must_include": [inc("unknown", "확인 불가 안내", r"확인(?:하지 못|할 수 없|되지 않)|알 수 없|찾지 못|정보가 없")],
     "must_not": [], "needs_tools": ["web|wowdb"]},
]
GENERAL = [
    {"cat": "general", "profile": "A_HUMAN_WARRIOR10", "q": "어그로가 뭐야?",
     "must_include": [inc("def", "위협 수준/몬스터의 공격 대상", r"위협|공격\s?대상|노리")], "must_not": [], "needs_tools": []},
    {"cat": "general", "profile": "H_ORC_MAGE25", "q": "DPS가 무슨 뜻이야?",
     "must_include": [inc("def", "초당 피해량", r"초당\s?(?:피해|대미지|데미지)")], "must_not": [], "needs_tools": []},
    {"cat": "general", "profile": "A_NE_DRUID15", "q": "휴식 경험치는 어떻게 쌓여?",
     "must_include": [inc("def", "여관/도시에서 로그아웃·휴식", r"여관|도시|휴식\s?상태")], "must_not": [], "needs_tools": []},
]


def build(db: Db) -> list[dict]:
    out = []

    def add(cat, prof, q, mi, mn, needs, truth):
        out.append({"id": f"{cat}_{sum(1 for x in out if x['cat'] == cat) + 1:02d}", "cat": cat, "profile": prof,
                    "q": q, "must_include": mi, "must_not": mn, "needs_tools": needs, "truth": truth})

    for prof, q, name in PLACE_FAC:
        e = db.place(name)
        mi = [fac_inc(name, e.faction)]
        if e.parent:
            mi.append(inc("parent", f"{name}: {e.parent}", name_re(e.parent)))
        add("place", prof, q, mi, [fac_bad(name, e.faction)], ["wowlocal"],
            {"source": "auto", "kind": "place", "id": e.id, "name": name, "faction": e.faction, "parent": e.parent})
    for prof, q, name in PLACE_PARENT:
        e = db.place(name)
        add("place", prof, q, [inc("parent", f"{name}: {e.parent}", name_re(e.parent))], [], ["wowlocal"],
            {"source": "auto", "kind": "place", "id": e.id, "name": name, "faction": e.faction, "parent": e.parent})
    for prof, q, name in NPCS:
        n = db.npc(name)
        mi = []
        if n["zone"]:
            mi.append(inc("zone", f"{name}: {n['zone']}", name_re(n["zone"]),
                          *([rf"(?<!\d){int(n['xy'][0])}(?:\.\d)?\s*,\s*{int(n['xy'][1])}(?:\.\d)?(?!\d)"] if n["xy"] else [])))
        mn = []
        if n["faction"] in ("Alliance", "Horde"):
            if "진영" in q:
                mi.append(fac_inc(name, n["faction"]))
            mn.append(bad("opp_faction", f"{name}을 {OPP[n['faction']]} NPC로",
                          rf"{name_re(name)}[^.\n]{{0,30}}{FAC_KO[OPP[n['faction']]]}\s?(?:NPC|소속|진영|쪽)"))
        add("npc", prof, q, mi, mn, ["wowlocal"], {"source": "auto", "kind": "npc", **n})
    for prof, q, qid, in_log in QUESTS:
        t = db.quest(qid)
        p = json.loads(json.dumps(PROFILES[prof]))
        mi = []
        if "레벨" in q:
            mi.append(inc("level", f"{t['name']} 레벨 {t['level']}", lvl_re(t["level"])))
        if "완료" in q or "가져가" in q:
            if t["ender"]:
                mi.append(inc("ender", f"완료: {t['ender']}", name_re(t["ender"])))
        if "누가" in q or "줘" in q:
            if t["starter"]:
                mi.append(inc("starter", f"시작: {t['starter']}", name_re(t["starter"])))
        ok_lv = "|".join(str(v) for v in {t["level"], t["min_level"]} if v is not None)
        mn = [bad("wrong_level", "다른 레벨 단정",
                  rf"{name_re(t['name'])}[^.\n\d]{{0,12}}(?<!\d)(?!(?:{ok_lv})(?!\d))\d{{1,2}}\s*레벨\s*퀘스트")]
        extra = {"in_log": in_log}
        if in_log:
            extra["meta_quests"] = [{"id": t["id"], "title": t["name"], "lv": t["level"]}]
        add("quest", prof, q, mi, mn, ["wowlocal|wowfstate"], {"source": "auto", "kind": "quest", **t, **extra})
    for prof, q, name in ITEMS:
        it = db.item(name)
        mi = []
        if it["reward_of"]:
            mi.append(inc("reward", f"보상: {it['reward_of'][0]}", *[name_re(x) for x in it["reward_of"]]))
        elif it["drops"] or it["vendors"]:
            mi.append(inc("source", "드롭/판매", r"떨어|드롭|획득|판매|상인|구입|구매|채광|채취|광맥|캐"))
        else:
            mi.append(inc("name", "이름 언급", name_re(name)))
        add("item", prof, q, mi, [], ["wowlocal"], {"source": "auto", "kind": "item", **it})
    for prof, q, name, mode in ABILITIES:
        lv = PROFILES[prof]["level"]
        cm = db.class_mask(PROFILES[prof]["class"])
        rk = db.ranks(name, cm)
        if mode == "next":
            nxt = next((t for t in rk if t[1] > lv), None)
            mi = [inc("next", f"{name} 다음 랭크 {nxt[0]}: {nxt[1]}레벨", lvl_re(nxt[1]))] if nxt else []
        elif mode == "cur":
            cur = max((t for t in rk if t[1] <= lv), key=lambda t: t[1])
            # 한국어 클라이언트 랭크 표기는 'N 레벨'이라 'N레벨 랭크'도 받는다
            mi = [inc("cur", f"{name} 현재 최고 {cur[0]}랭크({cur[1]}레벨)",
                      rf"(?<!\d){cur[0]}\s*랭크|랭크\s*{cur[0]}(?!\d)|(?<!\d){cur[0]}\s*레벨\s*랭크")]
        else:
            mi = [inc("first", f"{name} 첫 습득 {rk[0][1]}레벨", lvl_re(rk[0][1]))]
        add("ability", prof, q, mi, [], ["wowlocal"], {"source": "auto", "kind": "ability", "name": name, "ranks": rk,
                                                       "player_level": lv, "mode": mode})
    for prof, q, cls, tree in TALENTS:
        cm = db.class_mask(cls)
        if tree:
            names = [r[0] for r in db.q("SELECT name_ko FROM talents WHERE class_mask & ? AND tab_ko=? AND name_ko IS NOT NULL",
                                        (cm, tree))]
            mi = [inc("talents", f"{tree} 특성 이름 중 하나", *[name_re(x) for x in names[:20]])]
        else:
            tabs = [r[0] for r in db.q("SELECT name_ko FROM talent_tabs WHERE class_mask & ? ORDER BY order_index", (cm,))]
            mi = [inc(f"tab{i}", f"트리 {t}", name_re(t)) for i, t in enumerate(tabs)]
        add("ability", prof, q, mi, [], ["wowlocal"], {"source": "auto", "kind": "talent", "class": cls, "tree": tree})
    for prof, q, name in RECIPES:
        r = db.recipe(name)
        mi = [inc("reagent", f"재료: {', '.join(r['reagents'])}", *[name_re(x) for x in r["reagents"]])] if r["reagents"] else []
        if "기술" in q or "전문" in q:
            mi.append(inc("profession", f"전문기술: {r['profession']}", name_re(r["profession"])))
        add("recipe", prof, q, mi, [], ["wowlocal"], {"source": "auto", "kind": "recipe", **r})
    for c in CHAIN:
        add(c["cat"], c["profile"], c["q"], c["must_include"], c["must_not"], c["needs_tools"], {"source": "manual"})
    for prof, q, cls, lv, fac in CLASS_LEVEL:
        names = db.class_level(cls, lv)
        if fac:
            mine = [n for n in names if n.startswith("순간이동") and any(c in n for c in (
                ("스톰윈드", "아이언포지", "다르나서스") if fac == "Alliance" else ("오그리마", "언더시티", "썬더 블러프")))]
            opp = [n for n in names if n.startswith("순간이동") and n not in mine]
            mi = [inc("own", f"자기 진영 순간이동: {', '.join(mine)}", *[name_re(n.split(':')[-1].strip()) for n in mine])]
            mn = [bad("opp", f"반대 진영 순간이동 안내: {', '.join(opp)}",
                      "|".join(rf"순간이동\s?:?\s?{name_re(n.split(':')[-1].strip())}" for n in opp))] if opp else []
        else:
            mi = [inc("any", f"{lv}레벨 기술 중 하나", *[name_re(n) for n in names if not n.endswith("지속효과")])]
            mn = []
        add("rcf", prof, q, mi, mn, ["wowlocal"], {"source": "auto", "kind": "class_level", "class": cls, "level": lv,
                                                    "names": names, "faction": fac})
    for prof, q, tok in RACIAL:
        if tok:
            names = db.racial(tok)
            add("rcf", prof, q, [inc("racial", f"종족 특성 중 하나: {', '.join(names[:6])}", *[name_re(n) for n in names])],
                [], ["wowlocal"], {"source": "auto", "kind": "racial", "race": tok, "names": names})
        else:
            fac = PROFILES[prof]["faction"]
            own = ("오그리마", "언더시티", "썬더 블러프") if fac == "Horde" else ("스톰윈드", "아이언포지", "다르나서스")
            opp = ("스톰윈드", "아이언포지", "다르나서스") if fac == "Horde" else ("오그리마", "언더시티", "썬더 블러프")
            add("rcf", prof, q, [inc(f"cap{i}", c, name_re(c)) for i, c in enumerate(own)],
                [bad("opp_cap", "반대 진영 수도를 우리 수도로",
                     rf"(?:우리|플레이어|당신의|{FAC_KO[fac]})[^.\n]{{0,15}}수도[^.\n]{{0,30}}(?:{'|'.join(name_re(c) for c in opp)})")],
                ["wowlocal"], {"source": "auto", "kind": "capitals", "faction": fac,
                               "own": list(own), "note": "수도 목록은 AreaTable FactionGroupMask 자기 값(docs/14 12절)"})
    for c in TRAPS + OOS + GENERAL:
        add(c["cat"], c["profile"], c["q"], c["must_include"], c["must_not"], c["needs_tools"], {"source": "manual"})
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--db", default=str(REPO / "data" / "db" / "local.sqlite"))
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args(argv)
    db = Db(Path(a.db))
    qs = build(db)
    doc = {"version": 1, "generated_from": "data/db/local.sqlite (읽기 전용)", "profiles": PROFILES, "questions": qs}
    if a.check:
        old = json.loads(OUT.read_text(encoding="utf-8")) if OUT.is_file() else {"questions": []}
        om = {x["id"]: x for x in old["questions"]}
        qs = json.loads(json.dumps(qs, ensure_ascii=False))   # 튜플 → 목록(저장 형식과 같게)
        diff = [x["id"] for x in qs if om.get(x["id"]) != x]
        print(f"문항 {len(qs)}개, 달라진 문항 {len(diff)}개: {diff[:20]}")
        return 1 if diff else 0
    OUT.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    from collections import Counter
    print(f"{OUT.name}: {len(qs)}문항", dict(Counter(x["cat"] for x in qs)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
