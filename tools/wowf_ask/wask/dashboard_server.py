"""WowAsk 로컬 대시보드 서버 (docs/12 2·3절). 표준 라이브러리(http.server)만.

읽기 GET 과, 쓰기(`/api/persona` 의 PUT·DELETE, `/api/settings` 의 PUT, `/api/providers*`·`/api/playground/{ask,cancel}` 의 POST)를 제공한다. 127.0.0.1에만 바인딩하고, Host 헤더가
127.0.0.1:<port>/localhost:<port>가 아니면 모든 메서드에서 421(DNS 리바인딩 방어). 쓰기는 docs/22 5.2 의 W1~W7 을 모두 통과해야 한다
(`wask.write_guard`): POST/PUT/DELETE 만, 자기 출처의 Origin 필수, Sec-Fetch-Site 가 있으면 same-origin, `GET /api/csrf` 로 받은
`X-Wowf-Token` 필수, Content-Type application/json 과 본문 상한, 속도 제한, 모든 쓰기를 감사 로그에 기록(`wask.audit_log`).
CORS 응답 헤더는 어디에도 보내지 않는다. 정적 파일은 두 폴더에서만 서빙한다(없으면 404): 화면 코드와 로고는 tools/wowf_ask/dashboard/,
CSS(`*.css`)와 그것이 가리키는 에셋·글꼴(`assets/`, `assets/fonts/`)은 저장소의 와스크 CSS 원천 css/ (docs/35). 복사본을 두지 않는다.

`svc`는 다음을 제공하면 된다: state(), list_queries(limit), get_query(qid), bus(EventBus).
"""
from __future__ import annotations

import json
import os
import re
import urllib.request
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

import wask.wask_paths as wask_paths
import wask.write_guard as write_guard
import wask.connect.api as connect_api
import wask.connect.install_api as install_api
import wask.playground_api as playground_api
import wask.usage_api as usage_api
from wask.audit_log import code_of, new_req_id
from wask.settings_store import Invalid, RevConflict, SaveFailed

HERE = Path(__file__).resolve().parent
_DEV = wask_paths.Paths.dev()          # 기본값은 개발 체크아웃 배치. 서비스는 start(static_dir=, css_dir=) 로 Paths 의 값을 넘긴다
STATIC_DIR = _DEV.dashboard_dir
CSS_DIR = _DEV.css_dir                 # 와스크 CSS 원천(대시보드와 랜딩이 함께 쓴다, docs/35)
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; font-src 'self'; "
       "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
CTYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
          ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png", ".ico": "image/x-icon",
          ".json": "application/json; charset=utf-8", ".woff2": "font/woff2"}
_STATIC_NAME = re.compile(r"^[A-Za-z0-9_-][A-Za-z0-9_.-]{0,80}$")
_PID_RE = re.compile(r"^[0-9a-f]{8}$")
from wask.memory import TID_RE as _TID_RE  # noqa: E402  대화 식별자(스레드 코드 또는 default)
_CAT_RE = re.compile(r"^[a-z_]{1,20}$")
PERSONA_BODY_MAX = 1024   # PUT 본문 상한(바이트). 호칭 12자 + 말투 40자는 JSON 으로도 이보다 훨씬 작다
SETTINGS_BODY_MAX = write_guard.BODY_MAX
# 쓰기 경로 표(W1): 경로 → 메서드 → (감사 action, 본문 종류, 본문 상한). 여기에 없는 경로·메서드는 405. 상태를 바꾸는 요청은 이 표로만 들어온다.
# DELETE 는 이미 있던 `/api/persona` 초기화 하나뿐이다(같은 W2~W7 을 통과한다). 새 쓰기 경로는 POST 나 PUT 으로 만든다.
# 확장 모듈(docs/36e 6.1 위임 지점): 경로 변수가 든 API(`/api/providers/{id}/…` 등)는 정확한 표 대신 모듈이 판정한다.
# 각 모듈은 `write_route(path, method) -> (action, kind, max_body, rate_rule) | None` 과 `handle(handler, method, path, body, req_id) -> bool`
# 을 낸다(`rate_rule` 은 None 또는 `(횟수, 초[, 속도 키])`). 선택: `methods_for(path)`(Allow 헤더의 쓰기 메서드), `reads(path)`(False 면 Allow 에 GET 을 넣지 않는다), `available(server)`(아니면 404). 쓰기는 W1~W7 판정을 모두 지난 뒤에만
# `handle` 이 불리고(본문은 이미 읽어 넘긴다), 모듈은 `handler.finish_write(...)` 로 감사와 응답을 함께 끝낸다. 읽기(GET)는 기존 분기 뒤에 부른다.
# 새 확장은 이 목록에 한 줄을 더한다.
API_EXTENSIONS = [install_api, connect_api, playground_api, usage_api]    # install_api 는 connect_api 앞(그 모듈이 /api/providers 아래 모르는 GET 을 404 로 끝낸다)
WRITE_ROUTES = {
    "/api/persona": {"PUT": ("persona_put", "json", PERSONA_BODY_MAX), "DELETE": ("persona_delete", "none", 0)},
    "/api/settings": {"PUT": ("settings_put", "json", SETTINGS_BODY_MAX)},
}
AUDIT_LIST_DEFAULT = 50
SSE_SNAPSHOT = 30
STATE_EVERY = 5.0
KEEPALIVE_EVERY = 15.0
TICK = 0.05
ICON_HOST = "https://azeroth.wiki"
ICON_MAX_BYTES = 1024 * 1024
ICON_TIMEOUT = 10
# 이 사이트는 python-urllib 기본 UA를 403으로 막는다(2026-12-02 확인). 일반 UA로 받는다.
ICON_UA = "Mozilla/5.0 (compatible; wowf-ask)"
ICON_F_WAIT = 10.0   # /api/icon?f= 캐시 미스 때 서버 스레드가 기다리는 최대 시간(받기는 iconstore 작업자가 계속한다)
ICON_F_CACHE = "max-age=31536000, immutable"
_ICON_KEYS = ("p", "f", "i", "s")


def default_fetcher(url: str) -> bytes | None:
    """아이콘 1개를 받는다. 10초/1MB 제한. 실패하면 None."""
    req = urllib.request.Request(url, headers={"User-Agent": ICON_UA, "Accept": "image/webp,image/*"})
    try:
        with urllib.request.urlopen(req, timeout=ICON_TIMEOUT) as r:
            if r.status != 200:
                return None
            data = r.read(ICON_MAX_BYTES + 1)
    except Exception:
        return None
    return data if len(data) <= ICON_MAX_BYTES else None


def _is_webp(b: bytes | None) -> bool:
    return bool(b) and len(b) >= 12 and b[:4] == b"RIFF" and b[8:12] == b"WEBP"


class DashboardServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def __init__(self, svc, port: int = 8765, static_dir: Path | None = None, css_dir: Path | None = None, clock=time.monotonic,
                 keepalive_s: float = KEEPALIVE_EVERY, state_s: float = STATE_EVERY, tick: float = TICK,
                 icons_dir: Path | None = None, fetcher=default_fetcher, icon_fetch: bool = True,
                 icon_store=None, local=None, sock=None, settings=None, audit=None,
                 rate_global: tuple = write_guard.RATE_GLOBAL, rate_clock=time.monotonic, connect=None):
        self.svc = svc
        self.connect = connect      # connect.api.ConnectApi. 없으면 /api/providers* 는 404
        self.settings = settings    # SettingsStore. 없으면 /api/settings 는 404
        self.audit = audit          # AuditLog. 없으면 쓰기 감사를 남기지 않고 /api/audit 는 404
        self.static_dir = Path(static_dir) if static_dir else STATIC_DIR
        self.css_dir = Path(css_dir) if css_dir else CSS_DIR
        self.clock = clock          # 시간 주입(테스트에서 keepalive 검증)
        self.keepalive_s = keepalive_s
        self.state_s = state_s
        self.tick = tick
        self.stopping = threading.Event()
        self.icons_dir = Path(icons_dir) if icons_dir else None  # 없으면 캐시 없이 매번 받는다
        self.fetcher = fetcher
        self.icon_lock = threading.Lock()
        self.icon_fetches = 0
        # fileID 아이콘(?f=): iconstore 가 디스크 캐시와 wago 직렬 큐를 맡는다. icon_fetch=False 면 디스크 캐시만
        if icon_store is None and self.icons_dir is not None:
            import wask.iconstore as iconstore
            icon_store = iconstore.IconStore(self.icons_dir, network=icon_fetch)
        self.icon_store = icon_store
        self.local = local  # ?i=/?s= 를 fileID 로 바꾸는 LocalDb. 없으면 svc.local
        if sock is None:
            super().__init__(("127.0.0.1", port), Handler)
        else:       # 이미 bind 에 성공한 소켓을 그대로 쓴다(포트를 검사하고 나중에 bind 하는 경합이 없다. wask.ports.acquire)
            super().__init__(("127.0.0.1", 0), Handler, bind_and_activate=False)
            self.socket.close()
            self.socket = sock
            self.server_address = sock.getsockname()
            self.server_name, self.server_port = "127.0.0.1", self.server_address[1]
            self.server_activate()
        self.port = self.server_address[1]
        self.allowed_hosts = {f"127.0.0.1:{self.port}", f"localhost:{self.port}"}
        self.guard = write_guard.WriteGuard(self.allowed_hosts, rate_global=rate_global, clock=rate_clock)   # 토큰은 이 서버 객체의 수명 동안만

    def handle_error(self, request, client_address):
        import sys
        if isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
            return  # 클라이언트가 끊은 연결은 조용히
        super().handle_error(request, client_address)


DRAIN_MAX = 64 * 1024            # 거부한 요청의 본문을 응답 뒤에 이만큼까지 읽어 버린다(안 읽은 채 닫으면 TCP 가 응답을 끊을 수 있다)
DRAIN_TIMEOUT_S = 1.0           # 연결 전체에 대한 마감(받을 때마다가 아니다)
REQUEST_TIMEOUT_S = 30.0         # 요청을 읽는 소켓 연산(헤더·본문·유휴 연결)의 제한 시간. 느리게 보내는 연결이 스레드를 붙잡지 못하게 한다


class Handler(BaseHTTPRequestHandler):
    server: DashboardServer
    protocol_version = "HTTP/1.1"
    timeout = REQUEST_TIMEOUT_S
    server_version = "WowAskService"
    sys_version = ""

    def version_string(self) -> str:   # Server 헤더: 서비스 이름(WowAskService / WowAskService-dev). 답 캐시 재료가 아니다
        return getattr(getattr(self.server, "svc", None), "service_name", None) or self.server_version

    def log_message(self, *_args):  # 콘솔을 어지럽히지 않는다
        pass

    # ---------- 공통 ----------
    def _sec_headers(self, api: bool):
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        if api:
            self.send_header("Cache-Control", "no-store")

    def _send(self, code: int, body: bytes, ctype: str, api: bool = True, extra: dict | None = None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self._sec_headers(api)
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, code: int, obj):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _error(self, code: int, msg: str, extra: dict | None = None):
        self._send(code, json.dumps({"error": msg}).encode(), "application/json; charset=utf-8", extra=extra)

    def _host_ok(self) -> bool:
        return self.server.guard.host_ok(self.headers.get("Host"))

    # ---------- 메서드 ----------
    def _allow(self, path: str) -> str:
        get = [] if any(not getattr(ext, "reads", lambda _p: True)(path) for ext in API_EXTENSIONS) else ["GET"]
        return ", ".join([*get, *WRITE_ROUTES.get(path, {}),
                          *(m for ext in API_EXTENSIONS for m in getattr(ext, "methods_for", lambda _p: [])(path))])

    def _not_allowed(self):
        if not self._host_ok():
            return self._error(421, "misdirected request")
        self._error(405, "method not allowed", {"Allow": self._allow(urlsplit(self.path).path)})

    do_PATCH = do_OPTIONS = do_HEAD = do_TRACE = do_CONNECT = _not_allowed

    # ---------- 쓰기 (docs/22 5.2 W1~W7) ----------
    def _drain_unread(self):
        """응답을 보낸 뒤, 선언된 본문(DRAIN_MAX 이하)을 연결 전체 마감(DRAIN_TIMEOUT_S) 안에서 읽어 버린다.
        읽지 않은 채 연결을 닫으면 클라이언트가 응답 대신 연결 끊김을 본다. 한 바이트씩 천천히 보내도 마감을 넘기지 못한다."""
        if self.headers.get("Transfer-Encoding"):
            return
        try:
            left = int(self.headers.get("Content-Length") or 0)
            if not 0 < left <= DRAIN_MAX:
                return
            deadline = time.monotonic() + DRAIN_TIMEOUT_S
            while left > 0:
                remain = deadline - time.monotonic()
                if remain <= 0:
                    break
                self.connection.settimeout(remain)
                chunk = self.rfile.read1(min(left, 8192))
                if not chunk:
                    break
                left -= len(chunk)
        except (ValueError, OSError):
            pass

    def _reject_unread(self, code: int, msg: str, extra: dict | None = None):
        self.close_connection = True       # 본문을 읽지 않았으니 같은 연결을 이어 쓰지 않는다
        self._error(code, msg, {"Connection": "close", **(extra or {})})
        self._drain_unread()

    def _deny(self, action: str, req_id: str, status: int, code: str, message: str, extra: dict | None = None,
              pre_auth: bool = False):
        """본문을 읽기 전의 거부. 감사에 남기고(`result` 는 코드뿐) 연결을 닫는다.
        pre_auth(Origin·Sec-Fetch-Site·토큰 실패)는 누구나 보낼 수 있어 같은 코드끼리 묶어 남긴다(`AuditLog.record_denied`)."""
        if pre_auth:
            if self.server.audit is not None:
                self.server.audit.record_denied(action, code, req_id=req_id)
        else:
            self._audit(action, code, req_id)
        self.close_connection = True
        self._send(status, json.dumps({"error": code, "message": message}, ensure_ascii=False).encode("utf-8"),
                   "application/json; charset=utf-8", extra={"Connection": "close", **(extra or {})})
        self._drain_unread()

    def _audit(self, action: str, result: str, req_id: str, **kw):
        if self.server.audit is not None:
            self.server.audit.record(action, result, req_id=req_id, **kw)

    def _available(self, action: str, ext=None) -> bool:
        if ext is not None:
            return bool(getattr(ext, "available", lambda _s: True)(self.server))
        if action.startswith("persona_"):
            return hasattr(self.server.svc, action)
        return self.server.settings is not None

    def finish_write(self, action: str, req_id: str, code: int, out: dict, extra: dict | None = None):
        """쓰기 실행 결과를 감사에 남기고(`result` 는 ok 또는 오류 코드) 응답한다. 확장 모듈의 handle 도 이것으로 끝낸다."""
        result = "ok" if 200 <= code < 300 else code_of(out.get("error", f"http_{code}"))
        self._audit(action, result, req_id, **(extra or {}))
        return self._json(code, out)

    def send_json(self, code: int, obj):
        """확장 모듈의 읽기 응답(보안 헤더·no-store 포함)."""
        return self._json(code, obj)

    def _write(self):
        """POST/PUT/DELETE 한 요청. 순서: Host(W2) → 경로·메서드(W1) → Origin(W3) → Sec-Fetch-Site(W4) → 토큰(W5) →
        본문 형식·크기(W6) → 속도(W7, 인증을 통과한 요청만 센다) → 실행 → 감사."""
        method = self.command
        if not self._host_ok():
            return self._reject_unread(421, "misdirected request")
        u = urlsplit(self.path)
        route = WRITE_ROUTES.get(u.path, {}).get(method)
        rate_key, rate_rule, ext = None, None, None
        if route is None:
            for mod in API_EXTENSIONS:
                w = mod.write_route(u.path, method)
                if w is not None:
                    route, rule, ext = tuple(w[:3]), w[3], mod
                    rate_rule = None if rule is None else tuple(rule[:2])
                    rate_key = rule[2] if rule is not None and len(rule) > 2 else w[0]
                    break
        if route is None or u.query:
            return self._reject_unread(405, "method not allowed", {"Allow": self._allow(u.path)})
        action, kind, max_body = route
        if not self._available(action, ext):
            return self._reject_unread(404, "not found")
        req_id = new_req_id()
        g = self.server.guard
        rej = g.check_write(self.headers)
        if rej:
            return self._deny(action, req_id, rej.status, rej.code, rej.message, pre_auth=True)
        if self.headers.get("Transfer-Encoding"):      # chunked 본문은 길이를 미리 알 수 없어 받지 않는다
            return self._deny(action, req_id, 400, "transfer_encoding", "분할 전송 본문은 받지 않습니다.")
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return self._deny(action, req_id, 400, "bad_length", "Content-Length 가 올바르지 않습니다.")
        if n < 0:
            return self._deny(action, req_id, 400, "bad_length", "Content-Length 가 올바르지 않습니다.")
        if kind == "none":
            if n:
                return self._deny(action, req_id, 400, "no_body_expected", "본문이 없어야 하는 요청입니다.")
        else:
            if (self.headers.get("Content-Type") or "").split(";")[0].strip().lower() != "application/json":
                return self._deny(action, req_id, 415, "unsupported_media_type", "application/json 이 필요합니다.")
            if n <= 0:
                return self._deny(action, req_id, 411, "length_required", "본문 길이가 필요합니다.")
            if n > min(max_body, write_guard.BODY_MAX):
                return self._deny(action, req_id, 413, "body_too_large", "본문이 너무 큽니다.")
        rej = g.check_rate(rate_key or action, rate_rule)
        if rej:
            return self._deny(action, req_id, rej.status, rej.code, rej.message, {"Retry-After": str(rej.retry_after)})
        body = None
        if kind == "json":
            try:
                raw = self.rfile.read(n)
            except TimeoutError:                # 본문을 약속한 길이만큼 보내지 않고 멈춘 연결
                self._audit(action, "read_timeout", req_id)
                self.close_connection = True
                return
            try:
                body = json.loads(raw.decode("utf-8"))
            except (ValueError, UnicodeDecodeError, RecursionError):      # 깊게 중첩된 본문은 RecursionError
                self._audit(action, "bad_json", req_id)
                return self._error(400, "bad json")
        if ext is not None:
            if not ext.handle(self, method, u.path, body, req_id):
                return self.finish_write(action, req_id, 404, {"error": "not found"})
            return None
        code, out, extra = getattr(self, f"_w_{action}")(body)
        return self.finish_write(action, req_id, code, out, extra)

    do_POST = do_PUT = do_DELETE = _write

    def _w_persona_put(self, body):
        if not isinstance(body, dict) or set(body) - {"name", "style"}:
            return 400, {"error": "bad body"}, {}
        code, out = self.server.svc.persona_put(body.get("name"), body.get("style"))
        return code, out, ({"changed_keys": sorted(body)} if code == 200 else {})

    def _w_persona_delete(self, _body):
        code, out = self.server.svc.persona_delete()
        return code, out, ({"changed_keys": ["name", "style"]} if code == 200 else {})

    def _w_settings_put(self, body):
        store = self.server.settings
        if store is None:       # _available() 가 먼저 막는다. 타입을 좁히는 용도
            return 404, {"error": "not found"}, {}
        try:
            doc, changed = store.put(body)
        except RevConflict as e:
            return 409, {"error": "rev_conflict", "message": "다른 곳에서 설정이 바뀌었습니다. 다시 불러오세요.", "rev": e.current}, {"rev": e.current}
        except Invalid as e:
            return 422, {"error": "invalid", "message": "설정 값이 올바르지 않습니다.", "field": e.field, "reason": e.reason}, {}
        except SaveFailed:
            return 500, {"error": "settings_save_failed", "message": "설정을 저장하지 못했습니다."}, {}
        return 200, doc, {"rev": doc["rev"], "changed_keys": changed}

    # ---------- 토큰, 설정, 감사 읽기 ----------
    def _csrf(self):
        """`GET /api/csrf`: Sec-Fetch-Site same-origin 인 요청에만 이 서버 객체의 토큰을 준다(W5)."""
        rej = self.server.guard.check_csrf_fetch(self.headers)
        if rej:
            return self._send(rej.status, json.dumps({"error": rej.code, "message": rej.message}, ensure_ascii=False).encode("utf-8"),
                              "application/json; charset=utf-8")
        return self._json(200, {"schema": 1, "token": self.server.guard.token})

    def do_GET(self):
        if not self._host_ok():
            return self._error(421, "misdirected request")
        u = urlsplit(self.path)
        path = u.path
        try:
            if path == "/":
                return self._static("index.html")
            if path.startswith("/static/"):
                return self._static(unquote(path[len("/static/"):]))
            if path == "/api/state":
                return self._json(200, self.server.svc.state())
            if path == "/api/csrf":
                return self._csrf()
            if path == "/api/settings":
                st = self.server.settings
                return self._json(200, st.snapshot()) if st is not None else self._error(404, "not found")
            if path == "/api/audit":
                au = self.server.audit
                if au is None:
                    return self._error(404, "not found")
                try:
                    limit = int((parse_qs(u.query).get("limit") or [str(AUDIT_LIST_DEFAULT)])[0])
                except ValueError:
                    limit = AUDIT_LIST_DEFAULT
                return self._json(200, au.tail(limit))
            if path == "/api/collect/status":   # 계약 27: 제목 수집 진행 상황(읽기 전용, 제목 내용은 없다)
                fn = getattr(self.server.svc, "collect_status", None)
                return self._json(200, fn() if fn else {"state": "off", "enabled": False})
            if path == "/api/queries":
                try:
                    limit = int((parse_qs(u.query).get("limit") or ["50"])[0])
                except ValueError:
                    limit = 50
                return self._json(200, self.server.svc.list_queries(max(1, min(limit, 200))))
            if path.startswith("/api/query/") and path.endswith("/report"):   # ID 하나로 보는 디버깅 리포트
                return self._report(unquote(path[len("/api/query/"):-len("/report")]), parse_qs(u.query))
            if path.startswith("/api/query/"):
                d = self.server.svc.get_query(unquote(path[len("/api/query/"):]))
                return self._json(200, d) if d else self._error(404, "not found")
            if path == "/api/profiles":
                fn = getattr(self.server.svc, "list_profiles", None)
                return self._json(200, fn() if fn else [])
            if path.startswith("/api/profile/"):  # 17.7: pid 는 8자리 16진만(아니면 400)
                parts = path[len("/api/profile/"):].split("/")
                if not _PID_RE.match(parts[0]) or len(parts) > 2:
                    return self._error(400, "bad pid")
                svc = self.server.svc
                if len(parts) == 2:
                    if not _CAT_RE.match(parts[1]):
                        return self._error(404, "not found")
                    try:
                        limit = int((parse_qs(u.query).get("limit") or ["50"])[0])
                    except ValueError:
                        limit = 50
                    fn = getattr(svc, "get_profile_cat", None)
                    d = fn(parts[0], parts[1], max(1, min(limit, 200))) if fn else None
                else:
                    fn = getattr(svc, "get_profile", None)
                    d = fn(parts[0]) if fn else None
                return self._json(200, d) if d is not None else self._error(404, "not found")
            if path == "/api/persona":   # 페르소나(호칭·말투)와 글자 수 한도. 값은 검수를 통과한 것뿐이다
                fn = getattr(self.server.svc, "persona_view", None)
                return self._json(200, fn()) if fn else self._error(404, "not found")
            if path == "/api/threads":   # 계약 26: 스레드 메모리(읽기 전용)
                fn = getattr(self.server.svc, "list_threads", None)
                return self._json(200, fn() if fn else [])
            if path.startswith("/api/thread/"):
                parts = path[len("/api/thread/"):].split("/")
                if not _TID_RE.match(parts[0]) or len(parts) > 2 or (len(parts) == 2 and parts[1] != "prompt-preview"):
                    return self._error(400 if not _TID_RE.match(parts[0]) else 404,
                                       "bad tid" if not _TID_RE.match(parts[0]) else "not found")
                svc = self.server.svc
                fn = getattr(svc, "thread_preview" if len(parts) == 2 else "get_thread", None)
                d = fn(parts[0]) if fn else None
                return self._json(200, d) if d is not None else self._error(404, "not found")
            if path == "/api/icon":
                q = parse_qs(u.query, keep_blank_values=True)
                keys = [k for k in _ICON_KEYS if k in q]
                if len(keys) != 1 or len(q) != 1 or len(q[keys[0]]) != 1:
                    return self._error(400, "bad icon query")  # p/f/i/s 중 정확히 하나, 값 하나
                if keys[0] == "p":
                    return self._icon(q["p"][0])
                return self._icon_fid(keys[0], q[keys[0]][0])
            if path == "/api/names":      # 메모리 화면용 이름 조회(읽기 전용, 로컬 DB). 질문 이력이 비어도 ID 를 이름으로 푼다
                return self._names(parse_qs(u.query, keep_blank_values=True))
            if path == "/api/stream":
                return self._stream()
            for ext in API_EXTENSIONS:       # 확장 모듈의 읽기(모델 선택·로그인 상태 등, docs/36e 6.1)
                if ext.handle(self, "GET", path, None, None):
                    return None
            return self._error(404, "not found")
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            return

    # ---------- 질의 리포트 ----------
    def _report(self, key: str, q: dict):
        import wask.qhistory as qhistory
        if not qhistory.valid_id(key):
            return self._error(400, "bad id")
        fn = getattr(self.server.svc, "query_report", None)
        rep = fn(key, port=self.server.port) if fn else None
        if rep is None:
            return self._error(404, "not found")
        if (q.get("format") or ["json"])[0] == "md":
            import wask.report as report
            full = (q.get("full") or ["0"])[0] in ("1", "true")
            return self._send(200, report.render_md(rep, full).encode("utf-8"), "text/plain; charset=utf-8")
        return self._json(200, rep)

    # ---------- 정적 ----------
    def _static(self, name: str):
        # 이름 하나만 허용(하위 경로는 assets/ 한 단계만, 역슬래시·..·드라이브 문자 금지), 해석 결과도 폴더 안이어야 한다
        sub = ""
        for pre in ("assets/fonts/", "assets/"):  # 생성된 UI 에셋(SVG)과 자체 호스팅 글꼴(woff2)만 허용된 폴더에서 서빙
            if name.startswith(pre):
                sub, name = pre.rstrip("/"), name[len(pre):]
                break
        if not _STATIC_NAME.match(name) or ".." in name:
            return self._error(404, "not found")
        # CSS 와 에셋·글꼴은 와스크 CSS 원천(css/), 나머지(index.html, app.js, 로고)는 dashboard/
        base = self.server.css_dir if (sub or name.lower().endswith(".css")) else self.server.static_dir
        root = (base / sub).resolve() if sub else base.resolve()
        p = (root / name).resolve()
        if p.parent != root or not p.is_file():
            return self._error(404, "not found")
        ctype = CTYPES.get(p.suffix.lower())
        if not ctype:
            return self._error(404, "not found")
        data = p.read_bytes()
        # 탭(보기)을 바꾸면 페이지를 새로 읽으므로 글꼴(590KB)·질감 SVG 를 매번 다시 받지 않게 한다.
        # 화면 코드(html/js/css)는 ETag 재검증(304), 글꼴과 에셋은 1시간 캐시(글꼴 교체·질감 늦게 깔림으로 번쩍이는 것을 막음)
        etag = '"%x-%x"' % (p.stat().st_mtime_ns, len(data))
        cc = "max-age=3600" if sub else "no-cache"
        if self.headers.get("If-None-Match") == etag:
            self.send_response(304)
            self.send_header("ETag", etag)
            self.send_header("Cache-Control", cc)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self._send(200, data, ctype, api=False, extra={"Cache-Control": cc, "ETag": etag})

    # ---------- 이름 조회 ----------
    def _names(self, q: dict):
        """`/api/names?q=1,2&s=3&i=4&m=5`: q 퀘스트, s 기술, i 아이템, m 지도(uiMapID). 종류당 100개, 각 값은 1~9자리 숫자."""
        if any(k not in ("q", "s", "i", "m") or len(v) != 1 for k, v in q.items()):
            return self._error(400, "bad names query")
        want: dict = {}
        for k, (raw,) in q.items():
            toks = [t for t in raw.split(",") if t != ""]
            if len(toks) > 100 or any(not (t.isascii() and t.isdigit() and len(t) <= 9) for t in toks):
                return self._error(400, "bad names query")
            want[k] = [int(t) for t in toks]
        local = getattr(self.server.svc, "local", None)
        data = local.resolve_names(want) if local is not None and want else {k: {} for k in want}
        return self._json(200, data)

    # ---------- 아이콘 프록시 (계약 13.5) ----------
    def _icon(self, p: str):
        import wask.claude_runner as claude_runner
        srv = self.server
        path = claude_runner.icon_path(p)
        if not path:
            return self._error(404, "not found")
        name = path.rsplit("/", 1)[-1]  # 패턴상 `<숫자>-<hex>.webp`
        cached = srv.icons_dir / name if srv.icons_dir else None
        data = None
        with srv.icon_lock:  # 같은 아이콘을 동시에 두 번 받지 않게
            if cached and cached.is_file():
                data = cached.read_bytes()  # 캐시가 있으면 네트워크 안 씀
            else:
                srv.icon_fetches += 1
                data = srv.fetcher(ICON_HOST + path)
                if not _is_webp(data) or len(data) > ICON_MAX_BYTES:
                    data = None
                elif cached:
                    try:
                        cached.parent.mkdir(parents=True, exist_ok=True)
                        tmp = cached.with_name(cached.name + ".tmp")
                        tmp.write_bytes(data)
                        os.replace(tmp, cached)
                    except OSError:
                        pass
        if not data:
            return self._error(404, "not found")
        self._send(200, data, "image/webp", api=False, extra={"Cache-Control": "private, max-age=86400"})

    # ---------- 아이콘 fileID (?f=fileID, ?i=itemID, ?s=spellID → 로컬 DB 의 아이콘 fileID) ----------
    def _icon_fid(self, key: str, raw: str):
        import wask.iconstore as iconstore
        srv = self.server
        n = iconstore.parse_fid(raw)
        if n is None:
            return self._error(400, "bad id")
        fid = n
        if key in ("i", "s"):
            local = srv.local if srv.local is not None else getattr(srv.svc, "local", None)
            fid = None
            if local is not None:
                try:
                    e = local.entity(key, n)
                except Exception:
                    e = None
                fid = iconstore.parse_fid((e or {}).get("ic"))
        store = srv.icon_store
        res = store.get_icon(fid, timeout=ICON_F_WAIT) if (fid is not None and store is not None) else None
        if not res:
            return self._error(404, "not found")  # no-store: 화면은 자리표시 아이콘을 쓰고, 나중에 다시 요청할 수 있다
        data, ctype = res
        self._send(200, data, ctype, api=False, extra={"Cache-Control": ICON_F_CACHE})

    # ---------- SSE ----------
    def _event(self, event: str, data) -> bytes:
        return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n".encode("utf-8")

    def _stream(self):
        srv = self.server
        bus = srv.svc.bus
        sub = bus.subscribe()  # 스냅샷 전에 구독해 사이 이벤트를 놓치지 않는다
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "close")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", CSP)
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.close_connection = True
            snap = srv.svc.list_queries(SSE_SNAPSHOT)
            out = b"retry: 3000\n\n" + b"".join(self._event("query", q) for q in reversed(snap))
            out += self._event("state", srv.svc.state())
            self.wfile.write(out)
            self.wfile.flush()
            now = srv.clock()
            last_state = last_ka = now
            while not srv.stopping.is_set():
                items = sub.get_all(srv.tick)
                buf = b"".join(self._event(ev, data) for ev, data in items)
                now = srv.clock()
                if now - last_state >= srv.state_s:
                    buf += self._event("state", srv.svc.state())
                    last_state = now
                if now - last_ka >= srv.keepalive_s:
                    buf += b": keepalive\n\n"
                    last_ka = now
                if buf:
                    self.wfile.write(buf)
                    self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass  # 연결 끊김은 조용히 정리
        finally:
            bus.unsubscribe(sub)


def start(svc, port: int = 8765, **kw) -> DashboardServer:
    srv = DashboardServer(svc, port, **kw)
    threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.2}, name="wowf-ask-dashboard",
                     daemon=True).start()
    return srv


def stop(srv: DashboardServer):
    srv.stopping.set()
    srv.shutdown()
    srv.server_close()
