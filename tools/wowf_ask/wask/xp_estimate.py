"""퀘스트 경험치 예상(local_quest 의 xp_estimate)의 계산부. 표준 라이브러리만 쓰고 DB 를 읽지 않는다(순수 함수).

모델이 산수를 하지 않도록 수치와 문장(summary)을 여기서 만든다. 근거 구분(docs/14 경험치 예상 절):
- 퀘스트 보상 경험치: QuestieDB 퀘스트별 값과 Questie 의 Forever 감쇠 코드(`zone_xp.scaled_xp`) `[관찰 코드 읽음]`.
- 레벨별 필요 경험치: 게임이 보낸 UnitXPMax 가 있으면 그 값 `[관찰]`. 없으면 클래식 표(LEVEL_XP). 표는 외부 지식이고
  레벨 28 의 41,400 만 이 PC 의 게임 상태와 같음을 확인했다(나머지 레벨은 `[미검증]`).
- 몹 처치 경험치: 클래식 서버 공식(같은 레벨 레벨×5+45, 몹이 높으면 레벨당 +5%(최대 +4레벨), 낮으면 (ZD-레벨차)/ZD,
  회색 레벨 이하 0, 엘리트 2배). 저장소 안에 근거 자료가 없는 외부 지식이다 `[미검증]`. Forever 의 경험치 배율도 확인하지 못했다.
- 휴식 경험치: 값을 받으면 처치 경험치에만 더한다(남은 휴식 경험치만큼, 최대 처치 경험치만큼) `[미검증]`. 퀘스트 보상에는 곱하지 않는다.
- 파티 분배, 버프(침낭, 축제 등), 탐험 경험치는 반영하지 않는다.
"""
from __future__ import annotations

import math

# 클래식 레벨별 다음 레벨까지 필요 경험치(1~59). 레벨 28 = 41,400 은 게임 상태(UnitXPMax)와 일치 [관찰], 나머지 [미검증]
LEVEL_XP = {
    1: 400, 2: 900, 3: 1400, 4: 2100, 5: 2800, 6: 3600, 7: 4500, 8: 5400, 9: 6500, 10: 7600,
    11: 8800, 12: 10100, 13: 11400, 14: 12900, 15: 14400, 16: 16000, 17: 17700, 18: 19400, 19: 21300, 20: 23200,
    21: 25200, 22: 27300, 23: 29400, 24: 31700, 25: 34000, 26: 36400, 27: 38900, 28: 41400, 29: 44300, 30: 47400,
    31: 50800, 32: 54500, 33: 58600, 34: 62800, 35: 67100, 36: 71600, 37: 76100, 38: 80800, 39: 85700, 40: 90700,
    41: 95800, 42: 101000, 43: 106300, 44: 111800, 45: 117500, 46: 123200, 47: 129100, 48: 135100, 49: 141200, 50: 147500,
    51: 153900, 52: 160400, 53: 167100, 54: 173900, 55: 180800, 56: 187900, 57: 195000, 58: 202300, 59: 209800,
}
MAX_LEVEL = 60                      # 클래식 최대 레벨. Forever 의 최대 레벨은 확인하지 못했다 [미검증]
BASE_EXP = 45                       # 클래식 대륙 몹 기본값
MOB_LEVEL_CAP = 100                 # 이보다 큰 몹 레벨은 원천의 자리값(9999 등)으로 본다

BASIS = "보상: QuestieDB·포에버 감쇠 코드[관찰 코드 읽음]. 처치: 클래식 공식 추정[미검증, 포에버 배율 미확인]. 혼자 기준, 버프 미반영."
USE = ("보상·경험치를 말할 때 summary 의 수치(완료 보상, 진행률 '지금 % → 예상 %', 처치 예상)를 한두 줄로 그대로 쓰고 "
       "다시 계산하거나 반올림하지 않는다. 처치 경험치는 예상이라고 쓴다.")


def gray_level(pl: int) -> int:
    """이 레벨 이하 몹은 경험치 0(클래식 공식) [미검증]."""
    if pl <= 5:
        return 0
    if pl <= 39:
        return pl - 5 - pl // 10
    if pl <= 59:
        return pl - 1 - pl // 5
    return pl - 9


def zero_diff(pl: int) -> int:
    """낮은 몹 감쇠 분모 ZD(클래식 공식) [미검증]."""
    for top, zd in ((8, 5), (10, 6), (12, 7), (16, 8), (20, 9), (30, 11), (40, 12), (45, 13), (50, 14), (55, 15), (60, 16)):
        if pl < top:
            return zd
    return 17


def mob_xp(pl: int, ml: int, elite: bool = False) -> int:
    """플레이어 레벨 pl 이 레벨 ml 몹 1마리를 혼자 잡을 때 기본 경험치(휴식 제외). 최대 레벨이면 0."""
    if pl >= MAX_LEVEL or pl < 1 or ml < 1:
        return 0
    base = pl * 5 + BASE_EXP
    if ml >= pl:
        d = min(ml - pl, 4)
        v = (base * (20 + d) // 10 + 1) // 2
    elif ml > gray_level(pl):
        zd = zero_diff(pl)
        v = base * (zd + ml - pl) // zd
    else:
        v = 0
    return v * 2 if elite else v


def mob_xp_range(pl: int, lmin: int | None, lmax: int | None, elite: bool = False) -> tuple[int, int] | None:
    """몹 레벨 범위의 처치당 경험치 (최소, 최대). 레벨을 모르면 None."""
    lo = lmin if isinstance(lmin, int) and lmin > 0 else lmax
    hi = lmax if isinstance(lmax, int) and lmax > 0 else lo
    if not isinstance(lo, int) or not isinstance(hi, int) or lo <= 0:
        return None
    if lo > MOB_LEVEL_CAP or hi > MOB_LEVEL_CAP or lo > hi:     # 자리값(9999 등)이나 뒤집힌 범위는 레벨을 모르는 것으로 본다
        return None
    vals = [mob_xp(pl, m, elite) for m in range(lo, hi + 1)]
    return min(vals), max(vals)


def level_need(level: int, xp_max: int | None = None) -> tuple[int | None, str | None]:
    """(이번 레벨 필요 경험치, 출처 'game'|'classic_table'). 모르면 (None, None)."""
    if isinstance(xp_max, int) and xp_max > 0:
        return xp_max, "game"
    v = LEVEL_XP.get(level)
    return (v, "classic_table") if v else (None, None)


def _n(v: int) -> str:
    return f"{v:,}"


def _rng(lo: int, hi: int) -> str:
    return _n(lo) if lo == hi else f"{_n(lo)}~{_n(hi)}"


def _pct(v: float) -> str:
    return f"{v:.1f}%"


def _after(after: int, need: int) -> tuple[float, str, bool]:
    """(진행률 저장값, 표시 문구, 레벨업 직전 여부). local_zone_xp 의 almost_levelup 정책과 같게: 반올림하면 100.0% 인데
    아직 모자라면 '레벨업 직전(약 N 부족)'으로 쓴다('100.0%'나 '0.0% 남음'으로 읽히지 않게)."""
    p = round(after * 100 / need, 1)
    if after < need and p >= 100.0:
        return p, f"레벨업 직전(약 {_n(need - after)} 부족)", True
    return p, _pct(p), False


def estimate(level: int, quest_xp: int | None, kills: list[dict] | None = None, *, xp_cur: int | None = None,
             xp_max: int | None = None, rested: int | None = None, next_step: dict | None = None) -> dict | None:
    """퀘스트 하나의 경험치 예상. 최대 레벨(MAX_LEVEL) 이상이면 None(응답에 붙이지 않는다).

    kills: [{"id", "name", "lmin", "lmax", "elite", "count"(남은/필요 처치 수, 모르면 None), "count_src"}]
    next_step: {"id", "xp"(이미 감쇠한 값)} 또는 None.
    rested: 남은 휴식 경험치(서비스는 아직 보내지 않는다. None 이면 반영하지 않았다고 밝힌다).
    반환 사전은 그대로 응답에 싣는다. summary 는 모델이 인용할 한국어 문장이다."""
    if level >= MAX_LEVEL:
        return None
    out: dict = {"player_level": level}
    need, need_src = level_need(level, xp_max)
    known_cur = isinstance(xp_cur, int) and need_src == "game" and 0 <= xp_cur <= need
    parts: list[str] = []
    q = quest_xp if isinstance(quest_xp, int) and quest_xp > 0 else None
    if q is not None:
        out["quest_xp"] = q
        s = f"완료 보상 {_n(q)}"
        if need:
            out["quest_pct_of_level"] = round(q * 100 / need, 1)
            s += f"(레벨 {level} 필요 경험치 {_n(need)}의 {_pct(out['quest_pct_of_level'])})"
        parts.append(s)
    else:
        parts.append("완료 보상 경험치는 자료에 없음")
    if need:
        out["level_xp"] = need
        out["level_xp_src"] = need_src

    rows, k_lo, k_hi, all_counted = [], 0, 0, True
    for k in kills or []:
        name = k.get("name") or f"NPC {k.get('id')}"
        r = mob_xp_range(level, k.get("lmin"), k.get("lmax"), bool(k.get("elite")))
        if r is None:                                  # 레벨 자리값(9999 등)이거나 범위가 뒤집힘: 계산하지 않는다
            all_counted = False
            rows.append(({"id": k.get("id"), "level_unknown": True}, f"{name}: 레벨을 몰라 처치 경험치 계산 안 함"))
            continue
        lo_l, hi_l = (k.get("lmin") or k.get("lmax")), (k.get("lmax") or k.get("lmin"))
        row = {"id": k.get("id"), "lv": lo_l if lo_l == hi_l else f"{lo_l}~{hi_l}", "per_kill": list(r)}
        if k.get("elite"):
            row["elite"] = True
        cnt = k.get("count")
        if r[1] == 0:                                  # 회색 몹: 처치 수와 무관하게 0
            row["gray"] = True
            rows.append((row, f"{name}: 회색 몹이라 처치 경험치 없음"))
            continue
        if cnt == 0 and k.get("count_src") == "progress":   # 진행 중이고 이 목표는 이미 채움: 더 잡으라고 읽히지 않게
            row["count"], row["done"] = 0, True
            rows.append((row, f"{name}: 처치 목표는 이미 채움"))
            continue
        s = f"{name} 1마리 약 {_rng(*r)}"
        if isinstance(cnt, int) and cnt > 0:
            row["count"] = cnt
            row["count_src"] = k.get("count_src")
            row["total"] = [r[0] * cnt, r[1] * cnt]
            k_lo += r[0] * cnt
            k_hi += r[1] * cnt
            est = "(드롭 확률로 추정한 처치 수)" if k.get("count_src") == "drop_rate" else ""
            s += f", {cnt}마리{est} 약 {_rng(r[0] * cnt, r[1] * cnt)}"
        elif cnt is None:
            all_counted = False
            row["count"] = None
        rows.append((row, s))
    if rows:
        out["kills"] = [r for r, _ in rows]
        parts.extend(s for _, s in rows)
    if k_hi > 0:
        out["kill_xp"] = [k_lo, k_hi]
    if not all_counted:
        out["kill_xp_partial"] = True                  # 처치 수나 레벨을 모르는 목표가 있다: 처치 합계는 하한
    rest_bonus = (0, 0)
    if isinstance(rested, int) and rested > 0 and k_hi > 0:
        rest_bonus = (min(rested, k_lo), min(rested, k_hi))
        out["rested_bonus"] = list(rest_bonus)
        parts.append(f"휴식 경험치로 처치 경험치 약 {_rng(*rest_bonus)} 추가")

    gain_lo = (q or 0) + k_lo + rest_bonus[0]
    gain_hi = (q or 0) + k_hi + rest_bonus[1]
    if k_hi > 0 and q:
        out["total_xp"] = [gain_lo, gain_hi]
        parts.append(f"보상과 처치를 합치면 약 {_rng(gain_lo, gain_hi)}")

    if known_cur and gain_hi > 0:
        cur = xp_cur
        pr: dict = {"xp_now": cur, "pct_now": round(cur * 100 / need, 1), "xp_to_level": need - cur}
        s = f"지금 {_pct(pr['pct_now'])}"
        if q and cur + q >= need:
            pr["levelup_by_quest"] = True
            pr["levelup"] = "expected"
            s += f"에서 퀘스트 보상만으로 레벨업 예상(넘치는 경험치 {_n(cur + q - need)}, 처치 경험치는 더하지 않은 값)"
        else:
            if q:
                pr["pct_after_quest"], txt, almost = _after(cur + q, need)
                if almost:
                    pr["almost_levelup"] = True
                s += f"에서 퀘스트 보상만 더하면 {txt}"
            a_lo, a_hi = cur + gain_lo, cur + gain_hi
            if k_hi > 0 and a_lo >= need:
                pr["levelup"] = "expected"
                s += f", 처치까지 더하면 레벨업 예상(넘치는 경험치 약 {_rng(a_lo - need, a_hi - need)})"
            elif k_hi > 0 and a_hi >= need:
                pr["levelup"] = "borderline"
                s += f", 처치까지 더하면 레벨업 직전~레벨업(최대 {_n(need - a_lo)} 부족)"
            else:
                pr["levelup"] = "no"
                pr["xp_left_after"] = [need - a_hi, need - a_lo]
                if k_hi > 0:
                    p_lo, t_lo, al_lo = _after(a_lo, need)
                    p_hi, t_hi, al_hi = _after(a_hi, need)
                    pr["pct_after_all"] = [p_lo, p_hi]
                    if al_hi:
                        pr["almost_levelup"] = True
                    s += f", 처치까지 더하면 {t_lo if t_lo == t_hi else f'{p_lo:.1f}~{p_hi:.1f}%' if not al_hi else t_hi}"
                    s += f"(레벨업까지 약 {_rng(need - a_hi, need - a_lo)} 남음)"
                else:
                    s += f"(레벨업까지 {_n(need - a_lo)} 남음)"
                if out.get("kill_xp_partial"):
                    s += ". 처치 수나 레벨을 모르는 목표의 경험치는 빠져 있어 실제로는 더 오를 수 있다"
        out["progress"] = pr
        parts.insert(1, s)                             # 진행률은 완료 보상 바로 뒤(답에서 빠지지 않게 앞쪽에)
        left = need - cur
        tl: dict = {"xp": left}
        if q:
            tl["quests_like_this"] = math.ceil(left / q)
        main = next((r for r, _ in rows if (r.get("per_kill") or [0])[0] > 0), None)
        if main is not None:
            per_mid = (main["per_kill"][0] + main["per_kill"][1]) / 2
            tl["kills_of_main"] = math.ceil(left / per_mid)
        out["to_level"] = tl
        bits = [f"지금 레벨업까지 {_n(left)}"]
        if "quests_like_this" in tl:
            bits.append(f"이 퀘스트 보상 규모로 {tl['quests_like_this']}개")
        if "kills_of_main" in tl:
            bits.append(f"이 몹으로 약 {tl['kills_of_main']}마리")
        parts.append(", ".join(bits))
    elif not known_cur:
        out["player_xp_known"] = False
        parts.append("현재 경험치를 몰라 진행률은 계산하지 않았다")

    if next_step and isinstance(next_step.get("xp"), int):
        nx = next_step["xp"]
        out["next_step"] = {"id": next_step.get("id"), "xp": nx}
        s = f"연퀘 다음 단계 보상 {_n(nx)}"
        pr = out.get("progress")
        if pr and pr.get("levelup") != "expected":     # 이 퀘스트(처치 포함, 범위의 낮은 값)로 레벨업하지 않으면 다음 단계 보상까지 더한 결과
            after = xp_cur + gain_lo + nx
            out["next_step"]["levelup"] = after >= need
            if after >= need:
                s += f"(이 퀘스트의 보상과 처치에 다음 단계 보상까지 더하면 레벨업 예상, 넘치는 경험치 약 {_n(after - need)})"
            else:
                out["next_step"]["pct_after"], txt, _ = _after(after, need)
                s += f"(이 퀘스트의 보상과 처치에 다음 단계 보상까지 더하면 {txt})"
        parts.append(s)
    if rested is None and k_hi > 0:
        parts.append("휴식 경험치는 반영하지 않았다(휴식 상태면 처치 경험치가 최대 2배)")
    out["summary"] = "[경험치] " + ". ".join(parts) + "."
    out["basis"] = BASIS + ("" if need_src != "classic_table" else " 레벨별 필요 경험치는 클래식 표[미검증].")
    out["use"] = USE
    return out
