"""쓰기 API 보안 조건 W1~W7 의 판정(docs/22 5.2). 표준 라이브러리만. HTTP 계층(dashboard_server)이 요청마다 부른다.

이 모듈은 헤더 값과 숫자만 보고 판정한다(소켓·파일·서비스 객체를 모른다). 판정 순서는 호출하는 쪽이 정한다:
Host(W2) → 경로·메서드(W1) → Origin(W3) → Sec-Fetch-Site(W4) → 토큰(W5) → 본문 형식·크기(W6) → 속도(W7).
속도 제한은 인증을 통과한 요청만 센다(다른 사이트가 사용자의 한도를 소진하지 못하게 한다).

토큰은 DashboardServer 하나당 하나이고 메모리에만 있다. 로그·감사·예외 문구에 쓰지 않는다.
"""
from __future__ import annotations

import hmac
import math
import secrets
import threading
import time
from collections import deque
from dataclasses import dataclass

TOKEN_HEADER = "X-Wowf-Token"
BODY_MAX = 16 * 1024                 # W6: 쓰기 요청 본문 상한(바이트). 경로마다 더 작게 줄 수 있다
RATE_GLOBAL = (60, 60.0)             # W7: 모든 쓰기 합산 (횟수, 초) [추정]
RATE_KEYS_MAX = 64                   # 제한 키(경로·제공자 이름) 수 상한. 넘으면 가장 오래 쓰지 않은 키를 버린다


@dataclass(frozen=True)
class Rejection:
    status: int
    code: str                        # 감사 로그에 남는 소문자 코드
    message: str                     # 한국어 한 줄(값을 되풀이하지 않는다)
    retry_after: int | None = None


class RateLimiter:
    """키별 고정 길이 창. allow() 는 허용이면 None, 아니면 기다릴 초(올림)를 돌려준다."""

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.lock = threading.Lock()
        self.hits: dict[str, deque] = {}

    def allow(self, key: str, limit: int, window: float) -> int | None:
        now = self.clock()
        with self.lock:
            q = self.hits.get(key)
            if q is None:
                if len(self.hits) >= RATE_KEYS_MAX:
                    oldest = min(self.hits, key=lambda k: self.hits[k][-1] if self.hits[k] else 0.0)
                    del self.hits[oldest]
                q = self.hits[key] = deque()
            while q and now - q[0] >= window:
                q.popleft()
            if len(q) >= limit:
                return max(1, math.ceil(window - (now - q[0])))
            q.append(now)
            return None


class WriteGuard:
    def __init__(self, allowed_hosts, token: str | None = None, rate_global: tuple = RATE_GLOBAL, clock=time.monotonic):
        self.allowed_hosts = frozenset(allowed_hosts)
        self.origins = frozenset(f"http://{h}" for h in self.allowed_hosts)
        self._token = token or secrets.token_urlsafe(32)         # 256 비트
        self._token_bytes = self._token.encode("utf-8")
        self.rate_global = rate_global
        self.limiter = RateLimiter(clock)

    @property
    def token(self) -> str:
        return self._token

    # ---------- W2 ----------
    def host_ok(self, host: str | None) -> bool:
        return (host or "").strip().lower() in self.allowed_hosts

    # ---------- W3, W4, W5 ----------
    def check_origin(self, values: list) -> Rejection | None:
        """Origin 은 정확히 하나이고 자기 출처와 같아야 한다. 없거나 `null` 이거나 둘 이상이면 거부."""
        if len(values) != 1 or values[0] not in self.origins:
            return Rejection(403, "forbidden_origin", "허용되지 않은 출처의 요청입니다.")
        return None

    @staticmethod
    def check_fetch_site(values: list) -> Rejection | None:
        """Sec-Fetch-Site 가 있으면 same-origin 만(브라우저가 붙이고 페이지 스크립트가 바꿀 수 없는 헤더)."""
        if values and (len(values) != 1 or values[0].strip().lower() != "same-origin"):
            return Rejection(403, "forbidden_fetch_site", "같은 출처의 요청만 받습니다.")
        return None

    def check_token(self, values: list) -> Rejection | None:
        """상수 시간 비교. 헤더가 없거나 둘 이상이거나 다르면 거부."""
        if len(values) != 1 or not hmac.compare_digest(values[0].strip().encode("utf-8"), self._token_bytes):
            return Rejection(403, "bad_token", "요청 토큰이 없거나 맞지 않습니다. 페이지를 새로 고치세요.")
        return None

    def check_write(self, headers) -> Rejection | None:
        """쓰기 요청의 W3 → W4 → W5. headers 는 `get_all(name)` 을 가진 http.client.HTTPMessage 모양."""
        return (self.check_origin(headers.get_all("Origin") or [])
                or self.check_fetch_site(headers.get_all("Sec-Fetch-Site") or [])
                or self.check_token(headers.get_all(TOKEN_HEADER) or []))

    def check_csrf_fetch(self, headers) -> Rejection | None:
        """`GET /api/csrf`: Sec-Fetch-Site 가 있고 same-origin 이어야 한다(헤더가 없는 클라이언트는 토큰을 받지 못한다)."""
        v = headers.get_all("Sec-Fetch-Site") or []
        if len(v) != 1 or v[0].strip().lower() != "same-origin":
            return Rejection(403, "forbidden_fetch_site", "같은 출처의 페이지에서만 토큰을 받을 수 있습니다.")
        return None

    # ---------- W7 ----------
    def check_rate(self, key: str, rule: tuple | None = None) -> Rejection | None:
        """전역 한도와 key 한도(rule=(횟수, 초))를 차례로 센다. 거부된 요청은 기록하지 않는다."""
        wait = self.limiter.allow("*", *self.rate_global)
        if wait is None and rule is not None:
            wait = self.limiter.allow(key, *rule)
        if wait is not None:
            return Rejection(429, "rate_limited", "요청이 너무 잦습니다. 잠시 뒤 다시 시도하세요.", retry_after=wait)
        return None
