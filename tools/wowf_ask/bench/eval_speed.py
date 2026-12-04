"""속도 축과 절차 지표: 원격 호출, 재시도, 캐시 적중. 표준 라이브러리만.

정합성(acc)과 따로 0~100 속도 점수(speed)를 낸다. 힐클라임 목적은 "답은 내지만 원격 웹 검색이나 재시도가 필요한" 문항을
로컬 DB, 위키, 하네스로 옮기는 것이라, 원격 호출 수와 재시도를 속도 점수에 직접 넣는다(README 표).

    speed_raw = 100 × (0.40·T + 0.20·F + 0.25·R + 0.15·Y)
    T 전체 시간 구간, F 답 작성 시작(첫 compose_start 마크)까지 시간 구간, R 원격 호출 수 구간, Y 재시도(스키마 재작성, 턴 수)
    speed = speed_raw × min(1, C / 0.5)   (검증 통과율 C 가 0.5 미만이면 비례해 깎는다. 오류 답은 0)
"""
from __future__ import annotations

TOTAL_BANDS = ((15_000, 1.0), (25_000, 0.8), (35_000, 0.6), (50_000, 0.4), (75_000, 0.2))      # ms 이하 → 점수
FIRST_BANDS = ((8_000, 1.0), (12_000, 0.8), (18_000, 0.6), (25_000, 0.4), (35_000, 0.2))       # 첫 compose_start ms
REMOTE_BANDS = ((0, 1.0), (1, 0.7), (2, 0.5), (4, 0.3), (6, 0.15))                             # 원격 호출 수 이하
SCHEMA_BANDS = ((0, 1.0), (1, 0.5))                                                            # 스키마 재작성 수
TURN_BANDS = ((4, 1.0), (6, 0.7), (8, 0.4), (12, 0.1))                                         # 턴 수
W_T, W_F, W_R, W_Y = 0.40, 0.20, 0.25, 0.15
Y_SCHEMA, Y_TURNS = 0.7, 0.3
C_FULL = 0.5
AVOIDABLE_GAPS = ("none", "data")
INPUT_CHARS = 60

WEB = ("WebSearch", "WebFetch")
WOWDB = "mcp__wowdb__"
GAME = "mcp__wowgame__"
WOWF_IO = "wowf_io_lookup"      # wowlocal 안의 도구지만 외부 사이트(wowf.io)를 부른다: 원격으로 센다(docs/14 37절)


def band(v, bands) -> float:
    if v is None:
        return 0.0
    for lim, s in bands:
        if v <= lim:
            return s
    return 0.0


def _is_web(name: str) -> bool:
    return name in WEB or name.endswith(tuple("." + w for w in WEB))


def _is_wowdb(name: str) -> bool:
    return WOWDB in name or name.startswith("wowdb.")


def _is_wowf_io(name: str) -> bool:
    return name.endswith(WOWF_IO)


def _is_remote(name: str) -> bool:
    return _is_web(name) or _is_wowdb(name) or _is_wowf_io(name)


def _short(name: str) -> str:
    return "wowf.io" if _is_wowf_io(name) else name.replace("mcp__wowdb__", "wowdb.")


def remote_calls(row: dict) -> list[dict]:
    """원격 호출(웹, wowdb, wowf.io) 목록 [{name, input}]. 입력은 60자로 줄인다. 결과 없이 끝난 호출도 이름은 남긴다."""
    out, seen = [], {}
    for e in row.get("tool_events") or []:
        n = str(e.get("name") or "")
        if _is_remote(n):
            out.append({"name": _short(n), "input": str(e.get("input") or "")[:INPUT_CHARS]})
            seen[n] = seen.get(n, 0) + 1
    for n in row.get("calls") or []:
        if _is_remote(n) and seen.get(n, 0) > 0:
            seen[n] -= 1
        elif _is_remote(n):
            out.append({"name": _short(n), "input": ""})
    return out


def schema_rejects(row: dict) -> int:
    """구조화 출력 재작성 횟수. 러너가 schema_rejects 를 주면 그 값, 없으면 compose_start 마크 수 − 1 로 추정."""
    if isinstance(row.get("schema_rejects"), int):
        return row["schema_rejects"]
    n = sum(1 for m in row.get("marks") or [] if isinstance(m, dict) and m.get("name") == "compose_start")
    return max(0, n - 1)


def first_compose_ms(row: dict):
    t = (row.get("timing") or {}).get("lines_ms")
    if isinstance(t, (int, float)):
        return t
    return next((m.get("ms") for m in row.get("marks") or [] if isinstance(m, dict) and m.get("name") == "compose_start"),
                None)


def cache_ratio(usage: dict | None):
    if not isinstance(usage, dict):
        return None
    rd = usage.get("cache_read_input_tokens") or 0
    cr = usage.get("cache_creation_input_tokens") or 0
    inp = usage.get("input_tokens") or 0
    tot = rd + cr + inp
    return round(rd / tot, 3) if tot else None


def process_metrics(row: dict, item: dict | None, needs_ok: bool | None) -> dict:
    calls = row.get("calls") or []
    web = sum(1 for c in calls if _is_web(c))
    wd = sum(1 for c in calls if _is_wowdb(c))
    wio = sum(1 for c in calls if _is_wowf_io(c))
    game = sum(1 for c in calls if GAME in c)
    rem = web + wd + wio
    gap = (item or {}).get("expected_gap")
    usage = row.get("usage") if isinstance(row.get("usage"), dict) else None
    return {"remote_web": web, "remote_wowdb": wd, "remote_total": rem, "game_rpc": game,
            "local_only": rem == 0 and needs_ok is not False,
            "avoidable_remote": rem > 0 and gap in AVOIDABLE_GAPS,
            "schema_rejects": schema_rejects(row), "turns": row.get("turns"),
            "infra_retries": int(row.get("infra_retries") or 0),
            "first_compose_ms": first_compose_ms(row), "usage": usage, "cache_hit_ratio": cache_ratio(usage),
            "remote_calls": remote_calls(row), "remote_wowf_io": wio}


def speed_score(row: dict, pm: dict, c_rate: float) -> tuple[float, dict]:
    """(speed 0~100, 구성). 오류 답이면 0."""
    if not row.get("ok"):
        return 0.0, {"T": 0.0, "F": 0.0, "R": 0.0, "Y": 0.0}
    t = band(row.get("ms"), TOTAL_BANDS)
    f = band(pm.get("first_compose_ms"), FIRST_BANDS)
    r = band(pm["remote_total"], REMOTE_BANDS)
    turns = pm.get("turns")
    y = Y_SCHEMA * band(pm["schema_rejects"], SCHEMA_BANDS) + Y_TURNS * (band(turns, TURN_BANDS) if turns is not None else 1.0)
    raw = 100 * (W_T * t + W_F * f + W_R * r + W_Y * y)
    return round(raw * min(1.0, c_rate / C_FULL), 2), {"T": t, "F": f, "R": r, "Y": round(y, 3), "raw": round(raw, 2)}
