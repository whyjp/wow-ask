"""wowdb 서킷 브레이커 (계약 21.5). 표준 라이브러리만, 시계 주입 가능.

상태
- closed: wowdb 도구를 붙인다.
- open:   연속 실패 FAIL_THRESHOLD 번 이상. 이 상태에서는 질의에서 wowdb 도구를 뺀다. OPEN_SEC 뒤 반열림.
- half:   한 질의만 wowdb 를 붙여 시험한다(probe). 그 질의에서 wowdb 호출이 성공하면 closed, 실패하면 다시 open.
          시험 질의가 wowdb 를 부르지 않았으면 판단 근거가 없으므로 half 로 남겨 다음 질의가 다시 시험한다.

실패 판정은 호출자(서비스)가 claude_runner 가 돌려준 wowdb 호출 기록으로 한다: is_error, 응답 지연 > SLOW_MS,
답이 오기 전에 끝난 호출(pending). 기록은 결과 여부와 지연만이며 내용은 없다.
"""
from __future__ import annotations

import threading
import time

FAIL_THRESHOLD = 2
OPEN_SEC = 30.0
SLOW_MS = 15000
WINDOW_SEC = 600.0   # 대시보드용 '최근 실패 수' 집계 구간


def call_failed(c: dict) -> bool:
    return bool(not c.get("ok") or c.get("pending") or (c.get("ms") or 0) > SLOW_MS)


class CircuitBreaker:
    def __init__(self, clock=time.monotonic, threshold: int = FAIL_THRESHOLD, open_sec: float = OPEN_SEC,
                 window_sec: float = WINDOW_SEC):
        self.clock, self.threshold, self.open_sec, self.window_sec = clock, threshold, open_sec, window_sec
        self.lock = threading.Lock()
        self.state = "closed"
        self.consecutive = 0
        self.opened_at: float | None = None
        self.probing = False
        self.fail_times: list = []

    def acquire(self) -> tuple[bool, bool]:
        """질의 시작 때 부른다. (wowdb 를 붙일지, 이 질의가 시험(probe)인지)."""
        with self.lock:
            now = self.clock()
            if self.state == "open" and now - (self.opened_at or now) >= self.open_sec:
                self.state = "half"
                self.probing = False
            if self.state == "closed":
                return True, False
            if self.state == "half" and not self.probing:
                self.probing = True
                return True, True
            return False, False

    def report(self, calls: list, probe: bool = False) -> str | None:
        """질의 하나의 wowdb 호출 기록을 반영한다. 상태가 바뀌면 새 상태 이름을 돌려준다."""
        with self.lock:
            before = self.state
            now = self.clock()
            if probe:
                self.probing = False
            for c in calls or []:
                if call_failed(c):
                    self.consecutive += 1
                    self.fail_times.append(now)
                    if self.state == "half" or self.consecutive >= self.threshold:
                        self.state, self.opened_at = "open", now
                else:
                    self.consecutive = 0
                    if self.state in ("half", "open"):  # 시험 성공(또는 열림 중 늦게 온 성공)
                        self.state, self.opened_at = "closed", None
            self.fail_times = [t for t in self.fail_times if now - t < self.window_sec][-200:]
            return self.state if self.state != before else None

    def snapshot(self) -> dict:
        with self.lock:
            now = self.clock()
            recent = sum(1 for t in self.fail_times if now - t < self.window_sec)
            retry = None
            if self.state == "open" and self.opened_at is not None:
                retry = max(0.0, round(self.open_sec - (now - self.opened_at), 1))
            return {"state": self.state, "recent_failures": recent, "consecutive": self.consecutive,
                    "retry_in_s": retry}
