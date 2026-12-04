"""지역 퀘스트 보상 경험치 합계(local_zone_xp)의 계산부. 표준 라이브러리만 쓰고 DB 를 읽지 않는다(순수 함수).

- 경험치 감쇠: Questie `QuestXP:getAdjustedXP` 의 Forever 분기를 옮겼다(설치본 `Questie/Database/QuestXP/QuestieXP.lua`).
  배율 = 2*(퀘스트 레벨 - 캐릭터 레벨) + 20 을 5~10 으로 자른 값/10, 즉 100% 80% 60% 50%(바닥 50%)이고,
  그 뒤 값 크기에 따라 5, 10, 25, 50 단위로 반올림한다 `[관찰]` 코드 읽음. 실제 게임 지급량과 같은지는 게임에서 확인하지 않았다 `[미검증]`.
- 버프(Joyous Journeys, 잘 쉰 상태 침낭, 다크문 축제 등)는 곱하지 않는다. 몹 사냥 경험치도 합산하지 않는다.
- 범위(레벨 -below ~ +above, 최소 레벨 <= 내 레벨)와 선행 고정점은 `leveling_route` 의 편한 퀘스트 정의(docs/23 3절)를 따른다.
"""
from __future__ import annotations

import math

BELOW, ABOVE = 4, 2                  # leveling_route.COMFORT_BELOW / COMFORT_ABOVE 와 같은 기준
MAX_BELOW, MAX_ABOVE = 10, 6
GUESS_MAX_LEVEL = 60                 # 클라이언트 지역·교관 데이터의 최대 레벨(최대 레벨 자체는 확인하지 못했다 [미검증])


def scaled_xp(xp: int, quest_level: int, char_level: int) -> int:
    """기본 경험치 xp(퀘스트 레벨 기준)가 캐릭터 레벨에서 얼마가 되는가(Forever 분기, 버프 없음)."""
    mult = 2 * (quest_level - char_level) + 20
    mult = 5 if mult < 5 else 10 if mult > 10 else mult
    v = xp * mult / 10
    if v <= 100:
        v = 5 * math.floor((v + 2) / 5)
    elif v <= 500:
        v = 10 * math.floor((v + 5) / 10)
    elif v <= 1000:
        v = 25 * math.floor((v + 12) / 25)
    else:
        v = 50 * math.floor((v + 25) / 50)
    return int(math.floor(v))


def in_band(level, min_level, at: int, below: int = BELOW, above: int = ABOVE) -> bool:
    """편한 퀘스트: 퀘스트 레벨이 at-below ~ at+above 이고 최소 레벨을 채움."""
    if not isinstance(level, int) or level <= 0:
        return False
    return at - below <= level <= at + above and (min_level or 0) <= at


def _prereq_ok(q: dict, have: set) -> bool:
    g, s = q["group"], q["single"]
    return all(x in have for x in g) and (not s or any(x in have for x in s))


def reachable(quests: list[dict], done: set, in_log: set, at: int) -> tuple[dict[int, str], list[dict]]:
    """at 레벨에서 받을 수 있는 퀘스트: 최소 레벨을 채우고 선행이 완료됐거나(done), 진행 중이거나(in_log),
    같은 지역 목록에서 먼저 받을 수 있는 퀘스트로 채워지는 것(고정점). 반환: ({id: 'direct'|'chain'}, 막힌 퀘스트).
    선행 id 가 지역 밖(다른 지역)이면 완료 목록에 있어야 채워진다."""
    have = set(done) | set(in_log)
    how: dict[int, str] = {}
    pending = [q for q in quests if (q["min_level"] or 0) <= at]
    changed = True
    while changed:
        changed = False
        rest = []
        for q in pending:
            if _prereq_ok(q, have):
                how[q["id"]] = "direct" if _prereq_ok(q, done) else "chain"          # 선행이 진행 중이거나 목록 안 퀘스트면 chain
                have.add(q["id"])
                changed = True
            else:
                rest.append(q)
        pending = rest
    return how, pending


def _in_log(it: dict) -> int:
    return 1 if str(it.get("state", "")).startswith("in_log") else 0


def exclusive_pick(items: list[dict]) -> tuple[list[dict], int]:
    """exclusive_to 로 서로 묶인(하나만 받을 수 있는) 퀘스트는 하나만 센다: 진행 중인 쪽이 있으면 그쪽(경험치가 달라도),
    없으면 경험치가 가장 큰 쪽. 반환: (남긴 목록, 뺀 수). 이미 완료·진행 중인 짝이 있는 퀘스트는 호출 전에 걸러진다."""
    ids = {it["id"] for it in items}
    parent = {i: i for i in ids}

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for it in items:
        for o in it.get("exclusive") or ():
            if o in ids:
                parent[find(o)] = find(it["id"])
    best: dict[int, dict] = {}
    for it in items:
        r = find(it["id"])
        cur = best.get(r)
        if cur is None or (_in_log(it), it["xp"], -it["id"]) > (_in_log(cur), cur["xp"], -cur["id"]):
            best[r] = it
    keep = {b["id"] for b in best.values()}
    return [it for it in items if it["id"] in keep], len(items) - len(keep)


def level_result(total: int, cur: int | None, mx: int | None) -> dict:
    """현재 경험치 cur, 이번 레벨 필요 경험치 mx 가 있으면 합계 total 을 더한 결과. 없으면 %를 모른다고만 돌려준다.
    다음 레벨의 필요 경험치는 모르므로 레벨업 뒤 남는 %는 계산하지 않고 넘친 경험치(overflow_xp)만 준다."""
    if cur is None or mx is None or mx <= 0 or cur < 0:
        return {"player_xp_known": False}
    cur = min(cur, mx)
    after = cur + total
    out = {"player_xp_known": True, "xp_now": cur, "xp_to_level": mx - cur, "xp_max": mx,
           "pct_now": round(cur * 100 / mx, 1), "quest_xp_pct_of_level": round(total * 100 / mx, 1),
           "levelup_possible": after >= mx}
    if after >= mx:
        out["overflow_xp"] = after - mx
    else:
        out["pct_after"] = round(after * 100 / mx, 1)
        out["pct_remaining"] = round((mx - after) * 100 / mx, 1)
        out["xp_remaining"] = mx - after
        if out["pct_after"] >= 100.0:                 # 반올림하면 100.0% 인데 아직 모자란 경우: '0.0% 남음'으로 읽히지 않게 표시한다
            out["almost_levelup"] = True
    return out
