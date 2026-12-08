"""`/api/providers/claude.cli/install*`: 공식 claude 받기(docs/36g 5.3, 36e 6.1 확장 모듈 계약). 대시보드 서버가 W1~W7 판정을 마친 쓰기만 넘긴다.

| 메서드 | 경로 | 뜻 |
|---|---|---|
| GET  | `/api/providers/claude.cli/install` | 지원 여부·받을 버전·크기·받은 버전·진행 중 작업 |
| POST | `/api/providers/claude.cli/install` | `{"consent": true, "version": "<표의 버전>"}` 로 받기 시작(202). 동의가 없으면 422 `consent_required` |
| GET  | `/api/providers/claude.cli/install/{id}` | 작업 상태(받은 바이트·전체·사유) |
| POST | `/api/providers/claude.cli/install/{id}/cancel` | 취소 |

- 이 모듈은 `connect_api` 보다 앞에 등록한다(그 모듈은 `/api/providers` 아래의 모르는 GET 을 404 로 끝낸다).
- 감사에는 action, provider(`claude.cli`), 결과 코드만 남는다. 응답에 경로·사용자 이름을 넣지 않는다.
- 작업 관리자(`claude_fetch.FetchManager`)는 서버 객체의 `claude_fetch` 에 두고, 없으면 처음 쓸 때 만든다(뿌리는 `wask_paths.claude_runtime_root`).
"""
from __future__ import annotations

import re
import threading
from collections import namedtuple

from wask.connect import claude_fetch
from wask.connect.errors import ConnectError

ROUTE_ID = "claude.cli"
BASE = f"/api/providers/{ROUTE_ID}/install"
_JID = r"(?P<jid>[0-9a-f]{16})"
_START = re.compile(rf"^{re.escape(BASE)}$")
_STATE = re.compile(rf"^{re.escape(BASE)}/{_JID}$")
_CANCEL = re.compile(rf"^{re.escape(BASE)}/{_JID}/cancel$")
BODY_MAX = 256

WriteRoute = namedtuple("WriteRoute", "action kind max_body rate_rule")
_WRITES = (
    (_START, "provider_install", (2, 60.0)),
    (_CANCEL, "provider_install_cancel", None),
)
_LOCK = threading.Lock()


def owns(path: str) -> bool:
    return path == BASE or path.startswith(BASE + "/")


def _match(path: str):
    for rx, action, rule in _WRITES:
        m = rx.match(path)
        if m:
            return m, action, rule
    return None


def write_route(path: str, method: str):
    if method != "POST":
        return None
    hit = _match(path)
    if hit is None:
        return None
    _, action, rule = hit
    return WriteRoute(action, "json", BODY_MAX, None if rule is None else (*rule, f"{action}:{ROUTE_ID}"))


def methods_for(path: str) -> list:
    return ["POST"] if _match(path) is not None else []


def reads(path: str) -> bool:
    """취소 경로는 읽기(GET)가 없다."""
    return _CANCEL.match(path) is None


def available(server) -> bool:
    return getattr(server, "connect", None) is not None


def manager(server) -> claude_fetch.FetchManager:
    """서버의 받기 관리자(없으면 만든다). 설치를 마치면 claude.cli 상태를 다시 확인해 행이 `로그인` 으로 바뀌게 한다."""
    with _LOCK:
        mgr = getattr(server, "claude_fetch", None)
        if mgr is None:
            from wask import wask_paths
            rt = getattr(server.connect, "rt", None)
            environ = getattr(rt, "environ", None)
            mgr = claude_fetch.FetchManager(lambda: wask_paths.claude_runtime_root(environ),
                                            on_done=(lambda: rt.check(ROUTE_ID)) if rt is not None else None,
                                            installed_fn=lambda: _usable_exe(rt))
            server.claude_fetch = mgr
        return mgr


def _usable_exe(rt) -> bool:
    """질의 경로가 쓸 수 있는 claude.exe 가 이미 있는가(사용자 설치본이든 받은 것이든). 있으면 받지 않는다."""
    loc = getattr(getattr(rt, "ctx", None), "locate", None)
    try:
        found = loc.find() if loc is not None else None
    except Exception:
        return False
    return found is not None and found.query_ok


def _err(code: str, status: int, message: str | None = None):
    return ConnectError(status, code, message or claude_fetch.REASONS.get(code, ""))


def handle(handler, method: str, path: str, body, req_id) -> bool:
    if not owns(path):
        return False
    server = handler.server
    if method == "GET":
        from urllib.parse import urlsplit
        if not available(server) or urlsplit(handler.path).query:
            handler.send_json(404, {"error": "not found"})
            return True
        mgr = manager(server)
        if _START.match(path):
            handler.send_json(200, {"schema": 1, **mgr.info()})
            return True
        m = _STATE.match(path)
        job = mgr.get(m["jid"]) if m else None
        if job is None:
            handler.send_json(404, {"schema": 1, "error": "not_found", "message": "받기 작업을 찾을 수 없습니다."})
        else:
            handler.send_json(200, {"schema": 1, **job})
        return True
    hit = _match(path)
    if hit is None or not available(server):
        return False
    m, action, _ = hit
    try:
        code, out = (_start if action == "provider_install" else _cancel)(manager(server), m, body)
    except ConnectError as e:
        code, out = e.status, e.body()
    handler.finish_write(action, req_id, code, out, {"provider": ROUTE_ID})
    return True


def _start(mgr, m, body) -> tuple:
    if not isinstance(body, dict) or set(body) - {"consent", "version"} or not isinstance(body.get("version"), str):
        raise _err("invalid", 422, "요청 값이 올바르지 않습니다.")
    if body.get("consent") is not True:
        raise _err("consent_required", 422, "Anthropic 에서 직접 받는다는 안내에 동의해야 받을 수 있습니다.")
    try:
        job = mgr.start(body["version"])
    except claude_fetch.FetchError as e:
        raise _err(e.code, 409)
    except ValueError:
        raise _err("version_mismatch", 409, "받을 버전이 바뀌었습니다. 화면을 다시 읽어 주세요.")
    except RuntimeError:
        raise _err("install_in_progress", 409, "이미 받는 중입니다.")
    except LookupError:
        raise _err("already_installed", 409, "이 PC 에 쓸 수 있는 Claude Code 가 이미 있습니다. 연결 확인을 누르세요.")
    return 202, {"schema": 1, **job}


def _cancel(mgr, m, body) -> tuple:
    if not isinstance(body, dict) or body:
        raise _err("invalid", 422, "요청 값이 올바르지 않습니다.")
    job = mgr.cancel(m["jid"])
    if job is None:
        raise _err("not_found", 404, "받기 작업을 찾을 수 없습니다.")
    return 200, {"schema": 1, **job}
