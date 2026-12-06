"""능력치(스탯) 낱말 판별과 능력치 1포인트의 효과 표. 표준 라이브러리만 쓴다. 모델 호출 없음.

- 질문 분류(wask/categories.py), 사전 조회(wask/prefetch.py), 도구 응답(wask/local_mcp.py)이 같은 낱말 규칙을 쓰도록 한 곳에 둔다.
- `stat_effect()` 는 local_list(kind=gear, stat=...) 응답의 `stat_effect` 필드 값이다. 확인한 것과 확인하지 못한 것을 나눠 돌려준다.

데이터 출처와 검증 상태(2026-12-05 조회, 모두 [미검증]: 포에버 클라이언트에서 직접 확인하지 못함)
- 지능 1당 최대 마나 +15: 클래식 일반 규칙. 웹 검색 결과 요약에서 여러 가이드가 일치하고 실제 답 기록 92EP5N-001 도 같은 값을 인용했으나, 이번에 직접 연
  문서(warcraft.wiki.gg Intellect, Attributes_(pre-6.0))에는 마나 수치가 없었다(Icy Veins 는 403). 따라서 열어서 확인한 숫자가 아니라 검색 요약으로만 본 값이다.
- 지능은 주문 공격력을 직접 올리지 않는다: 클래식 기반 일반 규칙. 로컬 DB 근거: 아이템 능력치에 Intellect 와 SpellDamage 가 별개 키이고,
  지능을 주문 공격력으로 바꾸는 효과는 일부 주문·특성의 설명에만 있다(해석된 설명의 '주문 공격력이 지능의 N%', 아래 `_int_to_sp_spells`, 직업별).
  warcraft.wiki.gg Attributes_(pre-6.0) 의 'Intellect increases spell power by 1 per point per level' 는 이후 확장팩 규칙이라 적용하지 않는다.
- 주문 치명타율: 지능에 선형 비례하고 환산율은 직업·레벨마다 다르다(warcraft.wiki.gg/wiki/Attributes_(pre-6.0) 의 'varies by class and level').
  같은 문서의 '마법사 60레벨 지능 59.5당 1%'(열어서 확인한 유일한 값). 54 는 포에버 마법사 가이드(Icy Veins wow-forever 검색 요약, 실제 답 기록
  92EP5N-001 의 인용)에서 왔고 본문은 열지 못했다(답 기록에 WebFetch 주소가 남아 있지 않다), 스프레드시트 메모 59, warcraft.wiki.gg/wiki/Spell_critical 69.88(문서가 낡았다고 표시)로 상충한다.
  그래서 값은 60레벨 마법사 기준 [54, 59.5] 범위의 참고치로만 싣고, 다른 레벨·직업은 확인하지 못함으로 둔다.
"""
from __future__ import annotations

import re

# 능력치 낱말(한국어) → 아이템 stats 키. local_mcp.GEAR_STATS 와 같은 키를 쓴다.
PRIMARY = {"지능": "Intellect", "민첩성": "Agility", "민첩": "Agility", "정신력": "Spirit", "힘": "Strength", "체력": "Stamina"}
KO_OF = {"Intellect": "지능", "Agility": "민첩성", "Spirit": "정신력", "Strength": "힘", "Stamina": "체력"}

# 한국어 조사가 붙어도 되고, 한글이 더 이어지면(지능적, 힘들다) 아니다. '신비한 지능', '확장된 지능'은 주문 이름이다.
_PARTICLE = r"(?:이|가|은|는|을|를|의|도|만|에|로|과|와|당)?"
_NOT_SPELL = r"(?<!신비한 )(?<!신비한)(?<!확장된 )(?<!확장된)"
_BEFORE = r"(?<![가-힣])"
_AFTER = r"(?![가-힣])"
# 능력치 단어 단독(힘, 체력은 일상 낱말이라 포인트·점과 붙을 때만 능력치로 본다)
STAT_WORD_RE = re.compile(_BEFORE + _NOT_SPELL + r"(지능|민첩성?|정신력)" + _PARTICLE + _AFTER)
# '포인트'·'점' 바로 뒤에 붙을 수 있는 조사. 이 밖의 한글이 이어지면(포인트제) 다른 낱말이라 지우지 않는다
_END_PARTICLE = r"(?:에서|으로|이랑|이나|까지|부터|보다|마다|이란|은|는|이|가|당|의|에|로|도|만|를|을|과|와|씩|나|랑|란)?"
_POINT_END = _END_PARTICLE + _AFTER
# '지능 1포인트', '지능- 1포인트', '지능 한 포인트당', '힘 3점': 능력치 + (부호) + (숫자나 한 두 세 네 몇) + 포인트|점 + (조사)
_POINT = r"\s*[-+~]?\s*(?:\d+|한|두|세|네|몇)?\s*(?:포인트|점)" + _POINT_END
STAT_POINT_RE = re.compile(_BEFORE + _NOT_SPELL + r"(지능|민첩성?|정신력|힘|체력)" + _PARTICLE + _POINT)
# '기능 1포인트'(지능의 오타): 숫자가 꼭 있을 때만(기능은 흔한 낱말). WoW 질문에서 '기능 N포인트'는 기능(feature)이 아니다
TYPO_RE = re.compile(_BEFORE + r"기능\s*[-+~]?\s*\d+\s*(?:포인트|점)" + _POINT_END)
# 오타 보정은 같은 질문에 게임·효과 낱말이 있을 때만('새로운 기능 2포인트 업데이트', '애드온 기능 1포인트 개선'은 기능(feature)이다)
_TYPO_CONTEXT = re.compile(r"효과|영향|마나|치명|주문|데미지|피해|스킬|공격력|치유|스탯|능력치")
# 능력치가 무엇을 하는지 묻는 낱말
EFFECT_RE = re.compile(r"영향|효과|차이|의미|얼마나|올라|오르|증가|늘어|높으면|올리면|도움|가치|환산|데미지|피해|치명|마나|어떻게 되|뭐가 달라")


def normalize_typo(text: str) -> str:
    """'기능 1포인트' → '지능 1포인트'(능력치 오타만, 숫자와 포인트가 붙고 같은 질문에 게임·효과 낱말이 있는 경우에 한함).
    분류와 사전 조회에만 쓰고 모델에 가는 질문 원문은 바꾸지 않는다."""
    t = str(text or "")
    if not _TYPO_CONTEXT.search(t):
        return t
    return TYPO_RE.sub(lambda m: m.group(0).replace("기능", "지능", 1), t)


def has_typo(text: str) -> bool:
    t = str(text or "")
    return bool(TYPO_RE.search(t) and _TYPO_CONTEXT.search(t))


def strip_stat_points(text: str) -> str:
    """'지능 1포인트' 같은 능력치 포인트 표현을 지운다('포인트'가 특성 포인트로 오분류되는 것을 막는다)."""
    return STAT_POINT_RE.sub(" ", normalize_typo(text))


def find_stat(text: str) -> tuple[str, str] | None:
    """질문에서 능력치를 찾는다 → (한국어 낱말, 아이템 stats 키). 없으면 None."""
    t = normalize_typo(text)
    m = STAT_POINT_RE.search(t) or STAT_WORD_RE.search(t)
    if not m:
        return None
    w = m.group(1)
    return w, PRIMARY[w]


def stat_effect_signal(text: str) -> bool:
    """능력치 1포인트·능력치의 효과를 묻는 질문인가. 능력치+포인트(점) 표현이거나, 능력치 낱말과 효과 낱말이 함께 있을 때."""
    t = normalize_typo(text)
    if STAT_POINT_RE.search(t):
        return True
    return bool(STAT_WORD_RE.search(t) and EFFECT_RE.search(t))


# ---------------------------------------------------------------- 도구 응답
INT_MANA_PER_POINT = 15
# 마법사 60레벨 기준 참고치: 지능 54~59.5당 주문 치명타 1%(출처와 상충은 모듈 머리말 참조). 낮은 레벨의 값은 모른다
MAGE_REF = {"level": 60, "int_per_1pct": [54, 59.5]}
INT_UNKNOWN = ["플레이어 레벨·직업에서 지능 1당 주문 치명타율(마법사 60레벨 참고치 외에는 확인하지 못함)",
               "포에버 빌드에서 지능이 위 둘 말고 다른 효과를 주는지"]
_CLASS_BIT = {"WARRIOR": 1, "PALADIN": 2, "HUNTER": 4, "ROGUE": 8, "PRIEST": 16, "SHAMAN": 64, "MAGE": 128, "WARLOCK": 256, "DRUID": 1024}
_SP_LIKE = ("%주문 공격력%지능의%", "%지능의%주문 공격력%")
_SP_TALENT_SQL = ("SELECT te.spell_id AS id, te.name_ko AS name_ko, te.desc_resolved_ko AS d FROM talent_entries te "
                  "JOIN talent_nodes tn ON tn.node_id = te.node_id JOIN talent_trees tt ON tt.tree_id = tn.tree_id "
                  "WHERE tt.class_token = ? AND (te.desc_resolved_ko LIKE ? OR te.desc_resolved_ko LIKE ?) ORDER BY te.spell_id")
_SP_ABILITY_SQL = ("SELECT a.spell_id AS id, a.name_ko AS name_ko, s.description_resolved_ko AS d FROM abilities a JOIN spells s ON s.id = a.spell_id "
                   "WHERE (a.class_mask & ?) != 0 AND (s.description_resolved_ko LIKE ? OR s.description_resolved_ko LIKE ?) ORDER BY a.spell_id")


EXCEPTION_TEXT_MAX = 140


def _clip_sentence(d: str, limit: int = EXCEPTION_TEXT_MAX) -> str:
    """설명을 문장 경계에서 자른다. '지능의'가 든 첫 문장(핵심 사실)을 앞세우고, 그래도 길면 마지막 쉼표나 공백에서 줄임표로 끝낸다."""
    if len(d) <= limit:
        return d
    sents = [x for x in re.split(r"(?<=[.!?。])\s+", d) if x]
    key = next((x for x in sents if "지능의" in x), None)
    out = key if key is not None else ""
    if key is None:
        for x in sents:
            if out and len(out) + 1 + len(x) > limit:
                break
            out = (out + " " + x).strip()
    if len(out) <= limit:
        return out
    cut = out[:limit]
    i = max(cut.rfind(", "), cut.rfind(" "))
    return (cut[:i] if i > limit // 2 else cut).rstrip(" ,") + "…"


def _int_to_sp_spells(db, klass: str | None) -> list:
    """지능의 일부를 주문 공격력으로 바꾸는 이 직업의 포에버 주문·특성(로컬 DB 해석 설명 근거). 같은 이름은 하나만, 직업별 최대 4개. 설명은 문장 경계에서 자른다.
    직업을 모르면 빈 목록(다른 직업의 주문을 보이지 않는다). 표가 없는 DB 면 빈 목록."""
    bit = _CLASS_BIT.get((klass or "").upper())
    if bit is None or db is None:
        return []
    out, seen = [], set()
    try:
        rows = list(db.q(_SP_TALENT_SQL, (klass.upper(), *_SP_LIKE))) + list(db.q(_SP_ABILITY_SQL, (bit, *_SP_LIKE)))
    except Exception:
        return []
    for r in rows:
        d = re.sub(r"\s+", " ", str(r["d"] or "")).strip()
        if r["name_ko"] in seen or not d or "$" in d:      # 풀리지 않은 변수($m1 등)가 남은 설명은 싣지 않는다
            continue
        seen.add(r["name_ko"])
        out.append({"id": r["id"], "name_ko": r["name_ko"], "text": _clip_sentence(d)})
        if len(out) >= 4:
            break
    return out


def stat_effect(skey: str, klass: str | None = None, level: int | None = None, db=None) -> dict | None:
    """능력치 1포인트의 효과. 아이템 stats 키가 5대 능력치가 아니면 None. 모르는 능력치는 known=false 로 모른다고 답하게 한다.
    note 키는 쓰지 않는다(사전 조회 블록이 note 를 지운다)."""
    if skey not in KO_OF:
        return None
    base = {"stat": skey, "stat_ko": KO_OF[skey]}
    if skey != "Intellect":
        return {**base, "known": False,
                "caveat": "이 능력치 1포인트의 환산표는 이 도구에 없다. 효과 수치를 지어내지 말고 확인하지 못했다고 답한다."}
    mage = (klass or "").upper() == "MAGE"
    formula = "지능에 선형 비례, 환산율은 직업·레벨마다 다르다"
    if mage:
        pcts = [round(1 / x, 3) for x in reversed(MAGE_REF["int_per_1pct"])]       # [0.017, 0.019]
        crit = {"scales_with_intellect": True, "formula": formula,
                "reference": {"class": "MAGE", "level": MAGE_REF["level"], "int_per_1pct": MAGE_REF["int_per_1pct"], "per_point_pct": pcts,
                              "status": "unverified",
                              "checked": {"59.5": "warcraft.wiki.gg Attributes_(pre-6.0) 본문에서 확인", "54": "포에버 마법사 가이드를 인용한 값이고 직접 확인하지 못함"},
                              "basis": "60레벨 마법사 기준 참고치이고 다른 레벨의 값이 아니다. 두 값이 다르니 범위로 말한다"},
                "at_player_level": pcts if level == MAGE_REF["level"] else "확인하지 못함"}
    else:
        crit = {"scales_with_intellect": True, "formula": formula, "reference": None, "at_player_level": "확인하지 못함"}
    return {**base, "known": True, "status": "unverified",
            "spell_power": {"direct": False,
                            "basis": "지능은 주문 공격력(스킬 피해 증가량)을 직접 올리지 않는다: 클래식 기반 규칙, 아이템 능력치에서도 지능과 주문 공격력은 별개 키",
                            "exceptions": _int_to_sp_spells(db, klass),
                            "exceptions_basis": "이 직업의 주문·특성 중 로컬 DB 설명에 '주문 공격력이 지능의 N%'가 있는 것(직업을 모르면 비어 있다)"},
            "effects": [{"effect": "max_mana", "per_point": INT_MANA_PER_POINT, "basis": "클래식 일반 규칙이다. 포에버에서는 확인하지 못했다"},
                        {"effect": "spell_crit_chance", **crit}],
            "unknown": INT_UNKNOWN,
            "answer_rule": "지능 1포인트가 스킬 피해를 직접 늘린다고 쓰지 않는다. 마나와 치명타 확률이 오르는 것만 쓰고, 확인하지 못한 수치는 확인하지 못했다고 쓴다. 특성 포인트 이야기가 아니다."}
