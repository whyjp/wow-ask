"""평판 단계 이름: 인게임(클라이언트 한국어) 표기의 단일 출처. 표준 라이브러리만.

모델이 숫자 단계(단계 6)나 학습 지식의 다른 체계 이름(존경, 숭배)으로 말하지 않게, 평판 단계를 말하는 모든 응답은
이 모듈의 이름을 쓴다. 숫자는 내부 비교용이다.

standing 1~8 은 클라이언트 `GetFactionInfo`/`C_Reputation` 의 reaction 번호(1=가장 낮음 ... 8=확고한 동맹)다.
아이템 요구 단계 `items.min_reputation` 은 0~7 이므로 `name0()` 으로 읽는다(+1).

이름의 출처(이 PC 에서 확인한 것만, FACTION_STANDING_LABEL 전역 자체는 읽지 못했다):
- 1~8 모두: 갓존슨 `RewardCatalog416.lua` 의 단계 표 `[1]='매우 적대적' ... [8]='확고한 동맹'` [관찰]
- 4~8: 같은 애드온 `ProfessionGuide472.lua` 의 표 [관찰]. 5~8 은 퀘스트 본문·업적 문구(로컬 DB)에도 실재 [관찰]
- 4(중립): 퀘스트 본문에는 활용형 '중립적'만 보인다. 단계 표의 '중립'을 따른다 [미검증]
- 1~3: 단계 표 한 곳에만 있다 [미검증]
`State.lua` 의 내장 표(REP_STANDING_KO)는 Lua 라 import 할 수 없어 같은 값을 복제하고, 시험이 일치를 확인한다.
"""
from __future__ import annotations

STANDING_KO = ("매우 적대적", "적대적", "약간 적대적", "중립", "약간 우호적", "우호적", "매우 우호적", "확고한 동맹")
# 영어 이름은 웹 가이드·할인표 설명용(근거 문구에서 쓰인 이름). 모델에게 단계로 말하라고 주지 않는다.
STANDING_EN = ("Hated", "Hostile", "Unfriendly", "Neutral", "Friendly", "Honored", "Revered", "Exalted")
LADDER = " < ".join(STANDING_KO)

GRADE_NOTE = ("grade 는 게임 안에서 보이는 단계 이름이다(그대로 말한다). standing 은 1~8 내부 비교용 번호라 말하지 않는다. "
              "순서(낮음<높음): " + LADDER + ". grade_src=fallback 이면 클라이언트 문자열이 없어 내장 한국어 표로 채운 이름이다(미검증).")


def name(standing) -> str | None:
    """standing 1~8 → 인게임 단계 이름. 범위 밖이면 None."""
    if isinstance(standing, int) and not isinstance(standing, bool) and 1 <= standing <= 8:
        return STANDING_KO[standing - 1]
    return None


def name0(value) -> str | None:
    """아이템 요구 단계(items.min_reputation, 0~7) → 인게임 단계 이름."""
    if isinstance(value, int) and not isinstance(value, bool):
        return name(value + 1)
    return None


def grade_of(rec) -> tuple[str, str]:
    """플레이어 평판 레코드 → (단계 이름, 출처). 출처: client(게임 클라이언트 문자열) | fallback(내장 표) | ""(이름 없음).

    애드온은 클라이언트 문자열이 없어 내장 표를 썼으면 flags 에 'f' 를 붙인다. 구형 애드온처럼 grade 가 비었으면
    standing 으로 내장 표 이름을 채운다.
    """
    if not isinstance(rec, dict):
        return "", ""
    g = rec.get("grade")
    g = g.strip() if isinstance(g, str) else ""
    if g:
        return g, ("fallback" if "f" in str(rec.get("flags") or "") else "client")
    n = name(rec.get("standing"))
    return (n, "fallback") if n else ("", "")


def annotate(rec):
    """응답용 복사본: grade 를 항상 채우고, 내장 표로 채운 이름이면 grade_src=fallback 을 붙인다(클라이언트 문자열이면 생략).
    내부 표시 문자 'f' 는 flags 에서 뺀다. 레코드가 사전이 아니면 그대로."""
    if not isinstance(rec, dict):
        return rec
    g, src = grade_of(rec)
    out = dict(rec)
    if g:
        out["grade"] = g
    if "flags" in out:
        out["flags"] = str(out["flags"]).replace("f", "")
    if src == "fallback":
        out["grade_src"] = "fallback"
    return out
