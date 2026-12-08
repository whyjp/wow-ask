"""한도 신호의 공통 구조(docs/36a 4.4절): 제공자마다 다른 한도 오류(문구·이벤트·HTTP 상태와 헤더)를 하나의 `Limit` 로 정규화한다. 표준 라이브러리만.

이 패키지(executors) 안의 모듈이라 연결 계층·하네스를 import 하지 않는다(test_executor_boundary). 어댑터가 자기 원시 신호를 이 모듈의 `from_*` 함수로
정규화해 `RunResult.extras["timing"]["limit"]`(`Limit.view()`) 에 싣고 오류 메시지를 `rate_limited` 로 낸다. 연결 계층(runtime)이 그것을 질의 결과의 `limit` 으로
올린다. 원문 문구·계정 정보는 싣지 않는다(사유 코드·리셋 시각·범위·출처 코드만).

사유 코드(`reason`)
    quota_exhausted   구독·개인 한도를 다 썼다(주간·5시간 창, 개인 할당량). 리셋 시각까지 같은 경로는 다시 실패한다
    rate_limited      분당·일시 속도 제한(429 등). 한도인지 속도 제한인지 구분할 수 없을 때의 폴백도 이것이다
    overloaded        제공자 서버 혼잡(529, "at capacity"). 사용자의 한도가 아니다
범위(`scope`): personal(개인 할당량) | model_group(모델 묶음별 한도) | all(작업 공간·조직 전체) | None(모름).
리셋 시각(`resets_at`): epoch 초. 문구의 "Resets in 160h19m41s"·ISO 시각·"Try again at 3:45 PM"(지역 시각)·`|<epoch>`·헤더(epoch 초, retry-after 초)를 읽고,
읽지 못하면 None.

판정은 보수적이다: 한도 문구(“quota reached”, “usage limit”, “rate limit”, “too many requests” 등)나 상태 코드가 있어야 한도로 본다. "quota" 같은 단어 하나,
시간 초과, 일반 오류는 한도가 아니다(None: 호출자는 기존 동작을 유지한다).
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

QUOTA_EXHAUSTED = "quota_exhausted"
RATE_LIMITED = "rate_limited"
OVERLOADED = "overloaded"
REASONS = (QUOTA_EXHAUSTED, RATE_LIMITED, OVERLOADED)
SCOPES = ("personal", "model_group", "all")
ERROR_CODE = "rate_limited"          # 한도 신호를 낸 실행의 ErrorInfo.message(질의 오류 분류 `rate_limited`, connect/errors.py 와 같은 값)
TIMING_KEY = "limit"                 # RunResult.extras["timing"] 안의 키
MAX_AHEAD_S = 40 * 86400             # 이보다 먼 리셋 시각은 잘못 읽은 값으로 보고 버린다
TEXT_MAX = 2000                      # 판정에 쓰는 문구 길이 상한


@dataclass(frozen=True)
class Limit:
    reason: str
    resets_at: int | None = None
    scope: str | None = None
    source: str = ""                 # 신호의 출처 코드(예: agy.result, claude.event, codex.turn_failed, http.429). 원문이 아니다

    def view(self) -> dict:
        return {"reason": self.reason, "resets_at": self.resets_at, "scope": self.scope, "source": self.source}


def from_view(d) -> Limit | None:
    """`Limit.view()` 꼴의 dict → Limit. 모양이 틀리면 None."""
    if not isinstance(d, dict) or d.get("reason") not in REASONS:
        return None
    ra = d.get("resets_at")
    ra = int(ra) if isinstance(ra, (int, float)) and not isinstance(ra, bool) and ra > 0 else None
    sc = d.get("scope") if d.get("scope") in SCOPES else None
    src = d.get("source") if isinstance(d.get("source"), str) else ""
    return Limit(d["reason"], ra, sc, src[:40])


# ---------------------------------------------------------------- 시각 파싱
_DUR = re.compile(r"^\s*(?:(\d+)\s*d)?\s*(?:(\d+)\s*h)?\s*(?:(\d+)\s*m(?!s))?\s*(?:(\d+)\s*s)?\s*$", re.I)


def parse_duration(s) -> int | None:
    """"160h19m41s"·"2d3h"·"45m"·"30s" → 초. 단위가 하나도 없거나 모양이 틀리면 None."""
    if not isinstance(s, str) or not s.strip():
        return None
    m = _DUR.match(s)
    if not m or not any(m.groups()):
        return None
    d, h, mi, se = (int(x) if x else 0 for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + se


def _sane(ts, now: float) -> int | None:
    if not isinstance(ts, (int, float)) or isinstance(ts, bool) or ts != ts:
        return None
    ts = ts / 1000 if ts >= 1e12 else ts
    if ts <= now - 60 or ts > now + MAX_AHEAD_S:
        return None
    return int(ts)


def _iso(s, now: float) -> int | None:
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return _sane(d.timestamp(), now)


_MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}
_EPOCH_BAR = re.compile(r"limit reached\|(\d{9,13})")
_IN = re.compile(r"(?:resets?|try again|retry)\s+in\s+((?:\d+\s*[dhms]\s*)+)", re.I)
_AT_ISO = re.compile(r"(?:resets?|try again|retry)(?:\s+at|\s+on)?\s+(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?)", re.I)
_AT_DATE = re.compile(r"try again at\s+([A-Za-z]{3})[a-z]*\.?\s+(\d{1,2})(?:st|nd|rd|th)?,\s*(\d{4})\s+(\d{1,2}):(\d{2})\s*([AaPp][Mm])", re.I)
_AT_TIME = re.compile(r"(?:try again at|resets(?: at)?)\s+(\d{1,2})(?::(\d{2}))?\s*([AaPp][Mm])\b", re.I)


def _local_ts(y, mo, d, hh, mi, ap) -> float | None:
    h = int(hh) % 12 + (12 if ap.lower() == "pm" else 0)
    try:
        return datetime(int(y), int(mo), int(d), h, int(mi)).timestamp()      # 시각 문구는 지역 시각이다(codex format_retry_timestamp)
    except (ValueError, OverflowError, OSError):
        return None


def resets_from_text(text, now: float | None = None) -> int | None:
    """문구에서 리셋 시각(epoch 초). 읽은 순서: `limit reached|<epoch>`, "Resets in 160h19m41s"(지금 기준), ISO 시각, "Try again at Dec 15th, 2026 5:17 AM",
    "Try again at 3:45 PM"·"resets 3pm"(지역 시각, 지났으면 다음 날). 못 읽으면 None."""
    if not isinstance(text, str) or not text:
        return None
    now = time.time() if now is None else now
    t = text[:TEXT_MAX]
    m = _EPOCH_BAR.search(t.lower())
    if m:
        return _sane(int(m.group(1)), now)
    m = _IN.search(t)
    if m:
        secs = parse_duration(m.group(1))
        return _sane(now + secs, now) if secs else None
    m = _AT_ISO.search(t)
    if m:
        return _iso(m.group(1), now)
    m = _AT_DATE.search(t)
    if m:
        mon = _MONTHS.get(m.group(1).lower()[:3])
        ts = _local_ts(m.group(3), mon, m.group(2), m.group(4), m.group(5), m.group(6)) if mon else None
        return _sane(ts, now) if ts is not None else None
    m = _AT_TIME.search(t)
    if m:
        base = datetime.fromtimestamp(now)
        ts = _local_ts(base.year, base.month, base.day, m.group(1), m.group(2) or "0", m.group(3))
        if ts is None:
            return None
        if ts <= now:
            ts = (datetime.fromtimestamp(ts) + timedelta(days=1)).timestamp()
        return _sane(ts, now)
    return None


# ---------------------------------------------------------------- 문구 판정
_QUOTA = re.compile(r"quota (?:reached|exceeded|exhausted)|individual quota|usage limit(?: (?:reached|exceeded|for\b))?|"
                    r"hit your (?:usage )?limit|limit reached\||out of credits|resource[_ ]exhausted|usage_limit_(?:reached|exceeded)|"
                    r"usagelimitexceeded|spend cap|(?:5-hour|five[- ]hour|weekly|daily|session) (?:usage )?(?:limit|quota) (?:reached|exceeded|exhausted)")
_RATE = re.compile(r"rate[_ -]?limit|too many requests|(?<![\w.:/-])429(?!\w)(?![.:/-]\w)(?! ?(?:lines?|items?|bytes|ms|초|줄))")
_OVER = re.compile(r"\boverloaded|at capacity|server_?overloaded|(?:status|code|http)\W{0,3}529\b")
_NOT_LIMIT = re.compile(r"context (?:window|length)|max(?:imum)? (?:tokens|turns)|token limit|line limit|output limit|"
                        r"time ?limit|timed? ?out|limit of \d+ (?:lines|items|tools)")


def classify_text(text) -> str | None:
    """한도 사유 코드 또는 None. 한도 문구가 있어야 한다(“quota” 한 단어, 시간 초과, 문맥 길이·최대 턴 같은 다른 한도는 아니다)."""
    if not isinstance(text, str) or not text.strip():
        return None
    low = text[:TEXT_MAX].lower().replace("’", "'")
    if _QUOTA.search(low):
        return QUOTA_EXHAUSTED
    if _NOT_LIMIT.search(low) and not _RATE.search(low):
        return None
    if _RATE.search(low):
        return RATE_LIMITED
    if _OVER.search(low):
        return OVERLOADED
    return None


def scope_from_text(text) -> str | None:
    low = text[:TEXT_MAX].lower() if isinstance(text, str) else ""
    if re.search(r"workspace|organization|organisation", low):
        return "all"
    if re.search(r"model group|group quota|for this model|usage limit for\b|model quota|switch to another model", low):
        return "model_group"
    if re.search(r"individual|your (?:usage )?limit|your quota|your plan", low):
        return "personal"
    return None


def from_text(text, source: str, now: float | None = None) -> Limit | None:
    """문구 하나 → Limit(한도 문구가 아니면 None)."""
    reason = classify_text(text)
    if reason is None:
        return None
    ra = resets_from_text(text, now) if reason != OVERLOADED else None
    return Limit(reason, ra, scope_from_text(text) if reason != OVERLOADED else None, source)


# ---------------------------------------------------------------- 경로별 정규화(작은 함수 하나씩)
def from_agy_result(ev, now: float | None = None) -> Limit | None:
    """agy `result` 이벤트(`status` ERROR, `error` 문구). [관찰 agy 1.5.26] "Individual quota reached. Please upgrade your subscription to increase your
    limits. Resets in 160h19m41s." 성공 결과는 보지 않는다."""
    if not isinstance(ev, dict):
        return None
    st = str(ev.get("status") or "").lower()
    if st in ("success", "succeeded", "completed", "ok", "done") and not ev.get("error"):
        return None
    err = ev.get("error")
    text = err if isinstance(err, str) else (json.dumps(err, ensure_ascii=False) if err else "")
    return from_text(text, "agy.result", now)


def from_claude_event(ev, now: float | None = None) -> Limit | None:
    """claude stream-json 한 줄(dict). `rate_limit_event` 의 `rate_limit_info.status == "rejected"`(창 종류 `rateLimitType`, 리셋 `resetsAt` epoch 초),
    또는 `result` 이벤트의 오류 문구(`is_error` 참, "Claude AI usage limit reached|<epoch>" 등). 질의가 실패했을 때만 호출자가 쓴다(추가 사용량이 켜져 있으면
    rejected 이벤트 뒤에도 질의가 성공할 수 있다)."""
    if not isinstance(ev, dict):
        return None
    now = time.time() if now is None else now
    if ev.get("type") == "rate_limit_event":
        info = ev.get("rate_limit_info")
        if not isinstance(info, dict) or info.get("status") != "rejected":
            return None
        kind = str(info.get("rateLimitType") or "")
        scope = "model_group" if re.search(r"opus|sonnet", kind) else "personal"
        return Limit(QUOTA_EXHAUSTED, _sane(info.get("resetsAt"), now), scope, "claude.event")
    if ev.get("type") == "result" and ev.get("is_error"):
        res = ev.get("result")
        return from_text(res if isinstance(res, str) else "", "claude.result", now)
    return None


def from_codex_message(msg, now: float | None = None) -> Limit | None:
    """codex `turn.failed.error.message`·`error` 이벤트·종료 뒤 stderr. 근거(codex-rs protocol/src/error.rs): "You’ve hit your usage limit. … Try again at 3:45 PM."
    (리셋 시각은 지역 시각, 같은 날이 아니면 "Dec 15th, 2026 5:17 AM"), "Quota exceeded. Check your plan and billing details.",
    "Selected model is at capacity. Please try a different model.", "exceeded retry limit, last status: 429 Too Many Requests"."""
    return from_text(msg if isinstance(msg, str) else "", "codex.message", now)


def _hnum(headers: dict, name: str):
    try:
        return float(str(headers.get(name)).strip())
    except (TypeError, ValueError):
        return None


def from_anthropic_http(status, headers=None, body=b"", now: float | None = None) -> Limit | None:
    """Messages API 응답(상태·헤더·본문). 429 → 구독 통합 한도 헤더(`anthropic-ratelimit-unified-status: rejected`)가 있으면 quota_exhausted, 없으면 rate_limited.
    리셋은 `anthropic-ratelimit-unified-reset`, 없으면 사용률 1 이상인 창(`-5h-`·`-7d-`)의 reset 중 이른 것, 없으면 `retry-after` 초.
    529·`overloaded_error` → overloaded. 헤더 이름과 값의 모양(epoch 초)은 `[미검증]`(다른 도구의 가짜 서버 근거)."""
    now = time.time() if now is None else now
    h = {str(k).lower(): v for k, v in (headers or {}).items()}
    etype = ""
    try:
        etype = str(((json.loads((body or b"").decode("utf-8", "replace")) or {}).get("error") or {}).get("type") or "")
    except (ValueError, AttributeError):
        pass
    if status == 529 or etype == "overloaded_error":
        return Limit(OVERLOADED, None, None, f"http.{status}")
    if status != 429:
        return None
    unified = str(h.get("anthropic-ratelimit-unified-status") or "").lower()
    ra = _sane(_hnum(h, "anthropic-ratelimit-unified-reset"), now)
    if ra is None:
        hits = [_sane(_hnum(h, f"anthropic-ratelimit-unified-{w}-reset"), now) for w in ("5h", "7d")
                if (_hnum(h, f"anthropic-ratelimit-unified-{w}-utilization") or 0) >= 1]
        hits = [x for x in hits if x is not None]
        ra = min(hits) if hits else None
    if ra is None:
        sec = _hnum(h, "retry-after")
        ra = _sane(now + sec, now) if sec is not None and sec >= 0 else None
    return Limit(QUOTA_EXHAUSTED if unified == "rejected" else RATE_LIMITED, ra, "personal" if unified == "rejected" else None, "http.429")


def from_openai_http(status, body=b"", headers=None, now: float | None = None) -> Limit | None:
    """OpenAI Responses(ChatGPT 구독 로그인, SIWC) 응답 또는 스트림 도중 `response.failed` 의 오류 객체(본문에 `{"error": {...}}`). 실행기는 아직 없다(docs/36g W2).
    `subscription_sharing_usage_limit_exceeded`·`usage_limit_reached` → quota_exhausted(리셋은 `resets_at` epoch 또는 `resets_in_seconds`),
    그 밖 429 → rate_limited(`retry-after`), `server_is_overloaded`·`slow_down` → overloaded. 오류 객체 모양은 `[미검증]`(docs/36g 문서 근거)."""
    now = time.time() if now is None else now
    h = {str(k).lower(): v for k, v in (headers or {}).items()}
    err = {}
    try:
        doc = json.loads(body.decode("utf-8", "replace")) if isinstance(body, (bytes, bytearray)) else body
        err = (doc or {}).get("error") or {} if isinstance(doc, dict) else {}
    except (ValueError, AttributeError):
        err = {}
    err = err if isinstance(err, dict) else {}
    code = str(err.get("code") or err.get("type") or "").lower()
    if code in ("subscription_sharing_usage_limit_exceeded", "usage_limit_reached", "usage_limit_exceeded"):
        ra = _sane(err.get("resets_at"), now)
        if ra is None and isinstance(err.get("resets_in_seconds"), (int, float)):
            ra = _sane(now + err["resets_in_seconds"], now)
        return Limit(QUOTA_EXHAUSTED, ra, "personal", "openai.usage_limit")
    if code in ("server_is_overloaded", "slow_down") or status == 503 and "overload" in code:
        return Limit(OVERLOADED, None, None, f"http.{status}")
    if status == 429:
        sec = _hnum(h, "retry-after")
        return Limit(RATE_LIMITED, _sane(now + sec, now) if sec is not None and sec >= 0 else None, None, "http.429")
    return None


def attach(extras: dict, lim: Limit | None) -> dict:
    """RunResult.extras 의 timing 에 한도 신호를 싣는다(없으면 그대로)."""
    if lim is not None and isinstance(extras, dict):
        extras.setdefault("timing", {})[TIMING_KEY] = lim.view()
    return extras
