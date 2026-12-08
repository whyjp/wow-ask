"""Messages 전송 계층(docs/36e 3.5): 표준 라이브러리 HTTP, 비스트리밍. 인증 헤더는 runtime 이 주입하는 credential provider 로만 받는다(connect 를 import 하지 않는다). 경로 서명 재료.

- `MessagesTransport.create(...) -> ModelReply` 가 요청 하나를 보낸다. 실패는 `TransportError(kind)` 이고 kind 는 질의 오류 분류 값
  (`wask.connect.errors` 와 같은 문자열, 시험이 대조한다) 또는 이 모듈의 분류 밖 코드다.
- credential provider: `credentials() -> dict`(요청마다 부른다. 인증과 API 버전 같은 헤더 이름 → 값. 예외면 `auth_required`),
  `refresh() -> bool`(선택. 401 뒤 한 번 부르고 참이면 credentials 를 다시 받아 보낸다). 이 모듈은 헤더 값을 정하지 않는다.
- 401 이면 `refresh` 로 한 번 갱신해 다시 보내고, 그래도 401 이면 `auth_required`. 429 는 재시도하지 않고 `rate_limited`(예외의 `limit` 에 `limits.from_anthropic_http`
  로 정규화한 사유·리셋 시각). 5xx 는 짧게 쉬고 한 번 더(529 가 다시 오면 `overloaded`). 응답 전 연결 실패는 한 번 더 보내고, 그래도 실패면 `transient_network`.
- 허용한 출처(`allowed_origins`) 밖 주소로는 보내지 않고, 리다이렉트를 따라가지 않는다(토큰이 다른 출처로 가지 않는다).
- 취소: `CancelToken` 이 끊기면 열려 있는 소켓을 닫아 대기를 끝낸다.
- 오류 본문·헤더·토큰은 예외 메시지에 담지 않는다(분류 코드와 상태 숫자만). 헤더 값에 줄바꿈·제어 문자가 있으면 보내지 않는다.
- TLS: 인증서 검증과 호스트 이름 확인을 켠 기본 컨텍스트이고 `SSLKEYLOGFILE` 을 따르지 않는다(세션 키를 파일로 남기지 않는다).
  인증서 검증 실패는 재시도하지 않는다.
"""
from __future__ import annotations

import http.client
import json
import socket
import ssl
import threading
import time
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from wask.executors import limits

# ---------------------------------------------------------------- 질의 오류 분류(wask.connect.errors 와 같은 값)
AUTH_REQUIRED = "auth_required"
RATE_LIMITED = "rate_limited"
ENTITLEMENT_MISSING = "entitlement_missing"
TRANSIENT_NETWORK = "transient_network"
OVERLOADED = "overloaded"                 # 529·overloaded_error 가 재시도 뒤에도(제공자 서버 혼잡. 사용자의 한도가 아니다)
# 분류 밖 실패(error_kind 없음: 현행 "알 수 없는 실행 오류" 처리)
CANCELLED = "cancelled"
UPSTREAM_ERROR = "upstream_error"         # 5xx 가 재시도 뒤에도
BAD_REQUEST = "bad_request"               # 400 계열(요청 모양)
BAD_RESPONSE = "bad_response"             # 200 인데 본문을 읽지 못함
REDIRECT_REFUSED = "redirect_refused"     # 3xx: 따라가지 않는다
ORIGIN_REFUSED = "origin_refused"         # 허용 밖 출처
AUTH_HEADER_INVALID = "auth_header_invalid"   # credential provider 가 준 헤더 이름·값이 보낼 수 없는 모양
TLS_FAILED = "tls_failed"                 # 인증서 검증 실패
RESPONSE_TOO_LARGE = "response_too_large" # 응답 본문이 상한(MAX_RESPONSE_BYTES)을 넘음
QUERY_KINDS = (AUTH_REQUIRED, RATE_LIMITED, ENTITLEMENT_MISSING, TRANSIENT_NETWORK, OVERLOADED)

API_ORIGIN = "https://api.anthropic.com"
MESSAGES_PATH = "/v1/messages"
_BASE_HEADERS = {"content-type": "application/json", "accept": "application/json"}
REQUEST_TIMEOUT_S = 120.0     # 소켓 동작 하나의 한도(비스트리밍이라 응답 전체를 기다린다)
RETRY_5XX_MAX = 1
RETRY_5XX_SLEEP_CAP_S = 5.0
MAX_RESPONSE_BYTES = 8 << 20
_RETRY_5XX = (500, 502, 503, 504, 529)


class TransportError(Exception):
    """kind: 분류 코드. status: HTTP 상태(없으면 None). retry_after: 초(429·5xx 의 retry-after, 없으면 None).
    limit: 한도 신호(`limits.Limit`, 429·529 일 때 상태·헤더에서 정규화. 헤더 값은 담지 않는다)."""

    def __init__(self, kind: str, status: int | None = None, retry_after: float | None = None, limit=None):
        super().__init__(kind if status is None else f"{kind} ({status})")
        self.kind, self.status, self.retry_after, self.limit = kind, status, retry_after, limit


@dataclass
class ModelReply:
    content: list                     # 응답 블록(text, tool_use, thinking …) 그대로. 다음 요청의 assistant 메시지로 되돌려 보낸다
    stop_reason: str | None
    usage: dict = field(default_factory=dict)
    model: str = ""
    http_ms: int = 0
    attempts: int = 1


def origin_of(url: str) -> str:
    u = urlsplit(url)
    port = u.port or (443 if u.scheme == "https" else 80)
    return f"{u.scheme}://{(u.hostname or '').lower()}:{port}"


def system_blocks(system: str) -> list:
    """시스템 블록: 하네스 시스템 프롬프트 바이트 그대로 한 블록, 캐시 표식."""
    return [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}]


def build_body(*, messages, system: str, tools, model: str, max_tokens: int, tool_choice=None) -> dict:
    body = {"model": model, "max_tokens": int(max_tokens), "system": system_blocks(system), "messages": messages}
    if tools:
        ts = [dict(t) for t in tools]
        ts[-1]["cache_control"] = {"type": "ephemeral"}
        body["tools"] = ts
        if tool_choice is not None:
            body["tool_choice"] = tool_choice
    return body


def _header_ok(text: str, name: bool) -> bool:
    if not text or len(text) > 8192:
        return False
    if name:
        return all(33 <= ord(c) <= 126 and c != ":" for c in text)
    return all(c == "	" or 32 <= ord(c) <= 126 for c in text) and text == text.strip(" 	")


def build_headers(creds: dict) -> dict:
    """기본 헤더(본문 형식) + credential provider 가 준 헤더. 이름은 소문자로 맞춘다.
    이름·값이 보낼 수 없는 모양(줄바꿈·제어 문자 등)이면 값을 담지 않은 TransportError(auth_header_invalid)."""
    h = dict(_BASE_HEADERS)
    for k, v in creds.items():
        if not isinstance(k, str) or not isinstance(v, str) or not _header_ok(k, True) or not _header_ok(v, False):
            raise TransportError(AUTH_HEADER_INVALID)
        h[k.lower()] = v
    return h


def tls_context(base=None) -> ssl.SSLContext:
    """인증서 검증·호스트 이름 확인을 켠 컨텍스트. SSLKEYLOGFILE 이 있어도 키 기록을 끈다."""
    ctx = base or ssl.create_default_context()
    ctx.keylog_filename = None
    ctx.check_hostname = True
    ctx.verify_mode = ssl.CERT_REQUIRED
    return ctx


def _retry_after(headers) -> float | None:
    try:
        v = float(headers.get("retry-after"))
    except (TypeError, ValueError):
        return None
    return v if v >= 0 else None


def classify_status(status: int, body: bytes = b"") -> str:
    """HTTP 상태 → 분류. 상태 코드 중심이고 본문은 보조(형식이 `[미검증]` 이라 읽지 못해도 상태로 정한다)."""
    if status == 401:
        return AUTH_REQUIRED
    if status == 429:
        return RATE_LIMITED
    if status == 529:
        return OVERLOADED
    if status == 403:
        return ENTITLEMENT_MISSING
    if 300 <= status < 400:
        return REDIRECT_REFUSED
    if status >= 500:
        return UPSTREAM_ERROR
    if status == 404:
        etype = ""
        try:
            etype = str(((json.loads(body.decode("utf-8", "replace")) or {}).get("error") or {}).get("type") or "")
        except (ValueError, AttributeError):
            pass
        return ENTITLEMENT_MISSING if etype in ("not_found_error", "") else BAD_REQUEST
    return BAD_REQUEST


class MessagesTransport:
    """Messages API 호출 하나(`create`). 스레드 하나가 쓴다(LoopExecutor 의 실행 스레드). 취소만 다른 스레드에서 온다."""

    def __init__(self, credentials, refresh=None, *, origin: str = API_ORIGIN, allowed_origins=None, timeout: float = REQUEST_TIMEOUT_S,
                 sleep=time.sleep, ssl_context=None, clock=time.monotonic, wall=time.time):
        self.wall = wall                     # 한도 헤더의 리셋 시각(epoch)을 판정하는 벽시계
        self.credentials = credentials       # () -> dict(헤더)
        self.refresh = refresh               # () -> bool, 없으면 401 은 바로 auth_required
        self.url = origin.rstrip("/") + MESSAGES_PATH
        self.allowed = {origin_of(o) for o in (allowed_origins or (API_ORIGIN,))}
        self.timeout = float(timeout)
        self.sleep = sleep
        self.ssl_context = ssl_context
        self.clock = clock
        self._lock = threading.Lock()
        self._conn = None
        self._aborted = False
        self._watched: set = set()
        self.stats = {"requests": 0, "retries": 0, "refreshed": 0}

    # ---- 취소
    def watch(self, cancel) -> None:
        """취소 토큰을 듣는다(토큰마다 한 번)."""
        if cancel is None or id(cancel) in self._watched:
            return
        self._watched.add(id(cancel))
        cancel.on_cancel(lambda _r: self.abort())

    def abort(self) -> None:
        with self._lock:
            self._aborted = True
            conn = self._conn
        if conn is not None:
            sock = getattr(conn, "sock", None)
            try:
                if sock is not None:
                    sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                conn.close()
                if sock is not None:              # 응답 읽기 파일이 소켓을 잡고 있어도 닫는다(close 는 참조가 남으면 미룬다)
                    getattr(sock, "_real_close", sock.close)()
            except Exception:
                pass

    # ---- 요청
    def _creds(self) -> dict:
        try:
            c = self.credentials()
        except Exception:
            raise TransportError(AUTH_REQUIRED) from None
        if not isinstance(c, dict) or not c:
            raise TransportError(AUTH_REQUIRED)
        return c

    def _post(self, payload: bytes, headers: dict):
        """(status, headers, body). 응답 전 연결 실패는 OSError 로 올린다."""
        u = urlsplit(self.url)
        if origin_of(self.url) not in self.allowed:
            raise TransportError(ORIGIN_REFUSED)
        if u.scheme == "https":
            conn = http.client.HTTPSConnection(u.hostname, u.port or 443, timeout=self.timeout,
                                               context=tls_context(self.ssl_context))
        elif u.scheme == "http":
            conn = http.client.HTTPConnection(u.hostname, u.port or 80, timeout=self.timeout)
        else:
            raise TransportError(ORIGIN_REFUSED)
        with self._lock:
            if self._aborted:
                raise TransportError(CANCELLED)
            self._conn = conn
        try:
            conn.request("POST", u.path, body=payload, headers=headers)
            resp = conn.getresponse()
            body = resp.read(MAX_RESPONSE_BYTES + 1)
            return resp.status, {k.lower(): v for k, v in resp.getheaders()}, body
        finally:
            with self._lock:
                self._conn = None
            try:
                conn.close()
            except Exception:
                pass

    def _post_waiting(self, payload: bytes, headers: dict, cancel):
        """_post 를 일꾼 스레드에서 돌리고 이 스레드는 취소를 본다(소켓 닫기가 읽기를 깨우지 못하는 경우에도 바로 돌아온다)."""
        box: dict = {}
        done = threading.Event()

        def work():
            try:
                box["r"] = self._post(payload, headers)
            except BaseException as e:      # noqa: BLE001 - 호출 스레드로 그대로 넘긴다
                box["e"] = e
            finally:
                done.set()
        threading.Thread(target=work, daemon=True, name="wask-http").start()
        while not done.wait(0.05):
            if self._aborted or (cancel is not None and cancel.cancelled):
                self.abort()
                raise TransportError(CANCELLED)
        if "e" in box:
            raise box["e"]
        return box["r"]

    def create(self, *, messages, system: str, tools, model: str, max_tokens: int, tool_choice=None, cancel=None) -> ModelReply:
        self.watch(cancel)
        payload = json.dumps(build_body(messages=messages, system=system, tools=tools, model=model, max_tokens=max_tokens,
                                        tool_choice=tool_choice), ensure_ascii=False).encode("utf-8")
        creds = self._creds()
        build_headers(creds)                  # 모양 검사(보내기 전에)
        refreshed, net_retry, n5xx, attempts = False, False, 0, 0
        t0 = self.clock()
        while True:
            if self._aborted or (cancel is not None and cancel.cancelled):
                raise TransportError(CANCELLED)
            attempts += 1
            self.stats["requests"] += 1
            try:
                status, hdrs, body = self._post_waiting(payload, build_headers(creds), cancel)
            except TransportError:
                raise
            except ssl.SSLCertVerificationError:
                raise TransportError(TLS_FAILED) from None
            except (ValueError, UnicodeError):     # 헤더 모양 검증(값이 메시지에 들어간다): 원인을 버린다
                raise TransportError(AUTH_HEADER_INVALID) from None
            except (OSError, http.client.HTTPException):
                if self._aborted or (cancel is not None and cancel.cancelled):
                    raise TransportError(CANCELLED) from None
                if not net_retry:
                    net_retry = True
                    self.stats["retries"] += 1
                    continue
                raise TransportError(TRANSIENT_NETWORK) from None
            if status == 200:
                if len(body) > MAX_RESPONSE_BYTES:
                    raise TransportError(RESPONSE_TOO_LARGE, status)
                try:
                    doc = json.loads(body.decode("utf-8"))
                    content = doc["content"]
                    if not isinstance(content, list):
                        raise ValueError
                except (ValueError, KeyError, TypeError, UnicodeDecodeError):
                    raise TransportError(BAD_RESPONSE, status) from None
                usage = doc.get("usage") if isinstance(doc.get("usage"), dict) else {}
                return ModelReply(content=content, stop_reason=doc.get("stop_reason"), usage=usage,
                                  model=str(doc.get("model") or model), http_ms=int((self.clock() - t0) * 1000),
                                  attempts=attempts)
            if status == 401 and not refreshed:
                refreshed = True
                try:
                    ok = bool(self.refresh()) if callable(self.refresh) else False
                except Exception:
                    ok = False
                if ok:
                    creds = self._creds()
                    self.stats["refreshed"] += 1
                    continue
                raise TransportError(AUTH_REQUIRED, status)
            if status in _RETRY_5XX and n5xx < RETRY_5XX_MAX:
                n5xx += 1
                self.stats["retries"] += 1
                ra = _retry_after(hdrs)
                self.sleep(min(ra if ra is not None else 1.0, RETRY_5XX_SLEEP_CAP_S))
                continue
            raise TransportError(classify_status(status, body), status, _retry_after(hdrs),
                                 limits.from_anthropic_http(status, hdrs, body, self.wall()))
