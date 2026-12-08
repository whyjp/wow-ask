"""한도 도달 처리(docs/36e 2.3, 36h 3절): 질의 결과의 한도 신호를 공통 모양으로 올리고, 사용자 문구를 만들고, 한도 동안 같은 경로를 부르지 않는 차단을 둔다.

- `lift(res)`: 실행기가 `timing.limit` 에 실은 신호(`executors.limits.Limit`) 또는 분류만 있는 실패(`error_kind` rate_limited)를 결과의 `limit` 으로 올리고
  `error_kind` 를 맞춘다(quota_exhausted·rate_limited → `rate_limited`, overloaded → `overloaded`). 한도 신호가 아니면 결과를 바꾸지 않는다.
- `notice_lines(label, limit, now)`: 사용자에게 보일 한국어 문구(합쇼체, 개인정보 없음). 첫 줄이 사유와 다시 쓸 수 있는 때, 둘째 줄이 다른 경로를 고르는 방법.
- `LimitHold`: (경로, 모델 계열) 별 "이 시각까지 부르지 않음". quota_exhausted·rate_limited 만 건다(overloaded 는 리셋 시각이 없어 걸지 않는다).
  리셋 시각까지(모르면 `UNKNOWN_HOLD_S`), 상한 `MAX_HOLD_S`. 풀리는 때: 시각이 지남, 사용량 조회가 그 시각 뒤에 한도 아님을 보임(`release_if_recovered`),
  사용자가 연결 확인을 누름(`clear`). 메모리에만 둔다(서비스를 다시 시작하면 풀린다).
"""
from __future__ import annotations

import threading
import time
from datetime import datetime

from wask.connect import errors
from wask.executors import limits

UNKNOWN_HOLD_S = 600.0                  # 리셋 시각을 모르는 한도: 이만큼 부르지 않는다
MAX_HOLD_S = 8 * 86400.0                # 차단 상한(주간 창 + 여유)
FAMILY_ROUTES = ("gemini.agy",)          # 한도가 모델 묶음별인 경로(agy usage 의 그룹 [관찰]). 그 밖은 범위가 model_group 일 때만 계열로 나눈다
GUIDE = "다른 경로로 질문하려면 와스크 창의 모델 선택에서 다른 경로를 질문에 사용으로 고르세요."
LIMIT_KEYS = ("reason", "resets_at", "scope", "source")


def remain_text(secs) -> str:
    """남은 시간 "6일 16시간", "2시간 13분", "5분"(1분 미만은 "1분 안")."""
    s = int(max(0, secs or 0))
    mins = s // 60
    if mins < 1:
        return "1분 안"
    d, h, m = mins // 1440, (mins % 1440) // 60, mins % 60
    if d:
        return f"{d}일 {h}시간" if h else f"{d}일"
    if h:
        return f"{h}시간 {m}분" if m else f"{h}시간"
    return f"{m}분"


def when_text(ts: int, now: float) -> str:
    """리셋 시각(이 PC 의 지역 시각)과 남은 시간: 같은 날이면 "14:17(2시간 13분 뒤)", 다른 날이면 "12월 15일 14:17(6일 16시간 뒤)"."""
    d, n = datetime.fromtimestamp(ts), datetime.fromtimestamp(now)
    hm = f"{d.hour:02d}:{d.minute:02d}"
    day = hm if d.date() == n.date() else f"{d.month}월 {d.day}일 {hm}"
    return f"{day}({remain_text(ts - now)} 뒤)"


def notice_lines(label: str, lim, now: float | None = None) -> list:
    """사용자 문구 두 줄. lim 은 `Limit` 또는 그 view(dict)."""
    now = time.time() if now is None else now
    lim = lim if isinstance(lim, limits.Limit) else limits.from_view(lim) or limits.Limit(limits.RATE_LIMITED)
    name = f"{label} " if label else ""
    if lim.reason == limits.OVERLOADED:
        return [f"{name or '제공자 '}서버가 혼잡해 답하지 못했습니다. 잠시 뒤 다시 질문하세요.", GUIDE]
    if lim.resets_at and lim.resets_at > now:
        return [f"{name}사용 한도에 도달했습니다. {when_text(lim.resets_at, now)}에 다시 사용할 수 있습니다.", GUIDE]
    return [f"{name}사용 한도에 도달했습니다. 한도가 풀린 뒤 다시 사용할 수 있습니다.", GUIDE]


def status_message(lim, now: float | None = None) -> str:
    """경로 상태의 한 줄("한도 도달 · 12월 15일 14:17 리셋"). 남은 시간은 넣지 않는다(상태는 오래 남고, 화면이 resets_at 으로 그때그때 계산한다)."""
    now = time.time() if now is None else now
    lim = lim if isinstance(lim, limits.Limit) else limits.from_view(lim)
    if lim is None:
        return "한도 도달"
    if lim.reason == limits.OVERLOADED:
        return "서버 혼잡"
    if lim.resets_at and lim.resets_at > now:
        d = datetime.fromtimestamp(lim.resets_at)
        return f"한도 도달 · {d.month}월 {d.day}일 {d.hour:02d}:{d.minute:02d} 리셋"
    return "한도 도달"


def lift(res) -> limits.Limit | None:
    """실패 결과의 한도 신호를 `res["limit"]`(LIMIT_KEYS) 로 올리고 error_kind 를 맞춘다. 한도가 아니면 None(결과는 그대로)."""
    if not isinstance(res, dict) or res.get("ok"):
        return None
    lim = limits.from_view(res.get("limit"))
    if lim is None:
        t = res.get("timing")
        lim = limits.from_view(t.get(limits.TIMING_KEY)) if isinstance(t, dict) else None
    kind = res.get("error_kind") or errors.classify(res)
    if lim is None:
        if kind == errors.RATE_LIMITED:
            lim = limits.Limit(limits.RATE_LIMITED, source="classify")      # 분류만 있고 세부 신호가 없다: 일시 제한으로 본다
        elif kind == errors.OVERLOADED:
            lim = limits.Limit(limits.OVERLOADED, source="classify")
        else:
            return None
    held = isinstance(res.get("limit"), dict) and res["limit"].get("held") is True
    res["limit"] = {**lim.view(), "held": True} if held else lim.view()      # 차단 중이라 부르지 않은 결과 표시는 유지한다
    res["error_kind"] = errors.OVERLOADED if lim.reason == limits.OVERLOADED else errors.RATE_LIMITED
    return lim


class LimitHold:
    def __init__(self, clock=time.time):
        self.clock = clock
        self._lock = threading.Lock()
        self._d: dict = {}               # (route, family|None) → (Limit, since, until)

    @staticmethod
    def _fam(route: str, lim: limits.Limit, family) -> str | None:
        return family if family and (route in FAMILY_ROUTES or lim.scope == "model_group") else None

    def note(self, route: str, family, lim: limits.Limit | None) -> float | None:
        """한도 신호를 건다. 건 끝 시각(epoch) 또는 None(걸지 않음)."""
        if lim is None or lim.reason == limits.OVERLOADED:
            return None
        now = self.clock()
        until = float(lim.resets_at) if lim.resets_at and lim.resets_at > now else now + UNKNOWN_HOLD_S
        until = min(until, now + MAX_HOLD_S)
        with self._lock:
            self._d[(route, self._fam(route, lim, family))] = (lim, now, until)
        return until

    def get(self, route: str, family=None):
        """지금 걸린 (Limit, since, until) 또는 None. 시각이 지난 항목은 지운다. 계열을 아는 질의는 경로 전체 항목과 그 계열 항목을,
        계열을 모르는 질의(기본 모델)는 그 경로의 어느 항목이든 본다(어느 묶음 모델로 갈지 모르니 막힌 묶음이 하나라도 있으면 막는다)."""
        now = self.clock()
        with self._lock:
            keys = ((route, None), (route, family)) if family else tuple(k for k in self._d if k[0] == route)
            for key in keys:
                v = self._d.get(key)
                if v is None:
                    continue
                if v[2] <= now:
                    self._d.pop(key, None)
                    continue
                return v
        return None

    def clear(self, route: str) -> None:
        with self._lock:
            for k in [k for k in self._d if k[0] == route]:
                self._d.pop(k, None)

    def release_if_recovered(self, route: str, family, as_of, at_limit: bool) -> bool:
        """사용량 조회 값(관측 시각 as_of)이 건 뒤에 왔고 한도가 아니면 푼다. 풀었으면 True."""
        v = self.get(route, family)
        if v is None or at_limit or not isinstance(as_of, (int, float)) or as_of <= v[1]:
            return False
        self.clear(route)
        return True

    def snapshot(self) -> dict:
        now = self.clock()
        with self._lock:
            return {f"{r}|{f or ''}": {**lim.view(), "until": int(until)} for (r, f), (lim, _s, until) in self._d.items() if until > now}
