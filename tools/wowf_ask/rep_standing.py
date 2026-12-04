"""평판 단계 이름: 인게임(클라이언트 한국어) 표기의 단일 출처. 표준 라이브러리만.

모델이 숫자 단계(단계 6)나 학습 지식의 다른 체계 이름(존경, 숭배)으로 말하지 않게, 평판 단계를 말하는 모든 응답은
이 모듈의 이름을 쓴다. 숫자는 내부 비교용이다.

standing 1~8 은 클라이언트 `GetFactionInfo`/`C_Reputation` 의 reaction 번호(1=가장 낮음 ... 8=확고한 동맹)다.
아이템 요구 단계 `items.min_reputation` 은 0~7 이므로 `name0()` 으로 읽는다(+1).

이름의 출처(FACTION_STANDING_LABEL 전역 자체는 읽지 못했다. 게임 실행 없음):
- [관찰] 5(약간 우호적), 6(우호적): 포에버 koKR 퀘스트 본문·업적 문구(로컬 DB)에 단계 이름으로 직접 나오고, 갓존슨 단계 표와 일치한다.
- 7(매우 우호적), 8(확고한 동맹): 갓존슨 `RewardCatalog416.lua`·`ProfessionGuide472.lua` 단계 표 근거(간접). 퀘스트 본문에도 같은 문구가 있으나
  직접 관찰로는 세지 않는다 [미검증].
- 4(중립적): 퀘스트 본문의 단계 이름 용법은 '중립적 이상의 평판' 꼴이고 단독 '중립'은 단계 이름으로 나오지 않는다. 관찰된 5·6 이 '-적' 꼴이라는
  일관성으로 '중립적'을 택했다. 갓존슨 표는 '중립'이라 적었다 [미검증].
- 1(매우 적대적), 2(적대적), 3(약간 적대적): 갓존슨 `RewardCatalog416.lua` 표 한 곳뿐 [미검증]. 구 내장 표의 '증오'는 단계 이름으로 나온 적이 없다.
`State.lua` 의 내장 표(REP_STANDING_KO)는 Lua 라 import 할 수 없어 같은 값을 복제하고, 시험이 일치를 확인한다.
"""
from __future__ import annotations

STANDING_KO = ("매우 적대적", "적대적", "약간 적대적", "중립적", "약간 우호적", "우호적", "매우 우호적", "확고한 동맹")
# 영어 이름은 웹 가이드·할인표 설명용(근거 문구에서 쓰인 이름). 모델에게 단계로 말하라고 주지 않는다.
STANDING_EN = ("Hated", "Hostile", "Unfriendly", "Neutral", "Friendly", "Honored", "Revered", "Exalted")
LADDER = " < ".join(STANDING_KO)

GRADE_NOTE = ("grade 는 게임 안에서 보이는 단계 이름이라 그대로 말하고, standing 1~8 은 내부 비교용이라 말하지 않는다. "
              "낮음<높음: " + LADDER + ". grade_src=fallback 은 내장 표 이름(미검증).")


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
