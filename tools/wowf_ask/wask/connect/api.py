"""`/api/providers*` 처리(docs/36e 6.1). 대시보드 서버가 W1~W7 판정을 마친 요청만 넘긴다.

- 대시보드 확장 모듈 계약(`dashboard_server.API_EXTENSIONS`): `write_route`, `methods_for`, `available`, `handle`.
- `write_route(path, method)`: 쓰기 경로 판정 한 곳. `WriteRoute(action, kind, max_body, rate_rule)` 또는 None.
  `rate_rule` 은 `(횟수, 초, 속도 키)` 또는 None. 속도 키에 Route id 를 넣어 Route 마다 따로 센다(키가 없으면 서버가 action 으로 센다).
  대시보드 서버는 P5a 의 `WRITE_ROUTES`(정확한 경로 표)와 함께 이 함수를 본다. 경로 모양(Route id·로그인 id 패턴)만 보고
  Route 가 실제로 있는지는 보지 않는다(모르는 Route 도 W2~W7 을 다 지난 뒤 404 `unknown_route`).
- `ConnectApi.handle_get(path)`, `handle_write(action, path, body)`: (상태, 본문[, 감사 추가 필드]).
- 응답 어디에도 CLI 원문, 이메일, 조직, 토큰, 승인 코드, 키 값을 넣지 않는다. 감사에는 action, Route id, 결과 코드, rev, 바뀐 키 이름만.
"""
from __future__ import annotations

import re
from collections import namedtuple

from wask.connect.errors import ConnectError
from wask.connect.selection import GateRejected

PREFIX = "/api/providers"
_ID = r"(?P<id>[a-z]+\.[a-z]+)"
_LID = r"(?P<lid>[A-Za-z0-9_-]{8,64})"
SMALL_BODY = 256
CODE_BODY = 1024 + 64          # 붙여넣은 코드 상한 1KB + JSON 껍데기
CODE_MAX = 1024

WriteRoute = namedtuple("WriteRoute", "action kind max_body rate_rule")

# (정규식, action, 본문 상한, 속도 규칙(횟수, 초) 또는 None). 속도 키는 action 과 Route id 로 나눈다
_WRITES = (
    (re.compile(r"^/api/providers/select$"), "provider_select", 1024, (10, 60.0)),
    (re.compile(rf"^/api/providers/{_ID}/check$"), "provider_check", SMALL_BODY, (1, 10.0)),
    (re.compile(rf"^/api/providers/{_ID}/login$"), "provider_login", SMALL_BODY, (3, 60.0)),
    (re.compile(rf"^/api/providers/{_ID}/login/{_LID}/code$"), "provider_login_code", CODE_BODY, None),
    (re.compile(rf"^/api/providers/{_ID}/login/{_LID}/cancel$"), "provider_login_cancel", SMALL_BODY, None),
    (re.compile(rf"^/api/providers/{_ID}/logout$"), "provider_logout", SMALL_BODY, (3, 60.0)),
    (re.compile(rf"^/api/providers/{_ID}/ack$"), "provider_ack", 1024, None),
)
_LOGIN_STATE = re.compile(rf"^/api/providers/{_ID}/login/{_LID}$")
ACTIONS = tuple(w[1] for w in _WRITES)


def _match(path: str):
    for rx, action, max_body, rule in _WRITES:
        m = rx.match(path)
        if m:
            return m, action, max_body, rule
    return None


def write_route(path: str, method: str) -> WriteRoute | None:
    """쓰기 경로 판정. POST 만 받는다."""
    if method != "POST":
        return None
    hit = _match(path)
    if hit is None:
        return None
    m, action, max_body, rule = hit
    rid = m.groupdict().get("id")
    return WriteRoute(action, "json", max_body, None if rule is None else (*rule, f"{action}:{rid}" if rid else action))


def methods_for(path: str) -> list:
    """Allow 헤더에 넣을 쓰기 메서드."""
    return ["POST"] if _match(path) is not None else []


def owns(path: str) -> bool:
    return path == PREFIX or path.startswith(PREFIX + "/")


# ---------- 대시보드 확장 모듈 계약(dashboard_server.API_EXTENSIONS) ----------
def available(server) -> bool:
    """쓰기를 받을 수 있는가(연결 계층이 붙은 서버). 아니면 서버가 404."""
    return getattr(server, "connect", None) is not None


def handle(handler, method: str, path: str, body, req_id) -> bool:
    """W1~W7 판정을 지난 쓰기, 또는 GET. 이 접두가 아니면 False(다음 확장 모듈로). 서버 객체의 `connect`(ConnectApi)가 처리한다."""
    if not owns(path):
        return False
    api = getattr(handler.server, "connect", None)
    if method == "GET":
        from urllib.parse import urlsplit
        if api is None or urlsplit(handler.path).query:
            handler.send_json(404, {"error": "not found"})
        else:
            handler.send_json(*api.handle_get(path))
        return True
    w = write_route(path, method)
    if w is None or api is None:
        return False
    code, out, extra = api.handle_write(w.action, path, body)
    handler.finish_write(w.action, req_id, code, out, extra)
    return True


def _empty(body) -> None:
    if not isinstance(body, dict) or body:
        raise ConnectError(422, "invalid")


class ConnectApi:
    def __init__(self, runtime):
        self.rt = runtime

    # ---------- 읽기 ----------
    def handle_get(self, path: str) -> tuple:
        try:
            if path == PREFIX:
                return 200, self.rt.providers_view()
            m = _LOGIN_STATE.match(path)
            if m:
                return 200, {"schema": 1, **self.rt.login_state(m["id"], m["lid"])}
            return 404, {"error": "not found"}
        except ConnectError as e:
            return e.status, e.body()

    # ---------- 쓰기 ----------
    def handle_write(self, action: str, path: str, body) -> tuple:
        """(상태, 본문, 감사 추가 필드). 감사 필드: provider(Route id), rev, changed_keys."""
        hit = _match(path)
        if hit is None or hit[1] != action:
            return 404, {"error": "not found"}, {}
        m = hit[0]
        rid = m.groupdict().get("id")
        audit = {"provider": rid} if rid else {}
        try:
            code, out, more = getattr(self, f"_{action}")(m, body)
        except ConnectError as e:
            return e.status, e.body(), audit
        return code, out, {**audit, **more}

    def _provider_select(self, m, body):
        from wask.settings_store import Invalid, RevConflict, SaveFailed
        if not isinstance(body, dict) or set(body) - {"route", "model", "effort", "rev"} or not isinstance(body.get("route"), str) \
                or not isinstance(body.get("rev"), int) or isinstance(body.get("rev"), bool) \
                or not (body.get("model") is None or isinstance(body.get("model"), str))                 or not (body.get("effort") is None or isinstance(body.get("effort"), str)):
            raise ConnectError(422, "invalid")
        audit = {"provider": body["route"]} if re.match(r"^[a-z]+\.[a-z]+$", body["route"]) else {}
        try:
            out = self.rt.select(body["route"], body.get("model"), body["rev"], body.get("effort"))
        except RevConflict as e:
            raise ConnectError(409, "rev_conflict", rev=e.current)
        except GateRejected as e:
            g = e.result
            if g.reason == "notice_required":
                raise ConnectError(409, "notice_required", **{k: g.detail[k] for k in ("route", "group", "version")})
            raise ConnectError(422 if g.reason == "invalid" else 409, g.reason)
        except Invalid:
            raise ConnectError(422, "invalid")
        except SaveFailed:
            raise ConnectError(500, "settings_save_failed")
        changed = out.pop("_changed", [])
        return 200, out, {**audit, "rev": out["rev"], "changed_keys": changed}

    def _provider_check(self, m, body):
        _empty(body)
        st = self.rt.check(m["id"])
        if st.state == "not_installed":
            raise ConnectError(409, "not_installed")
        return 200, {"schema": 1, "status": st.view()}, {}

    def _provider_login(self, m, body):
        """본문은 `{}` 이거나 `{"mode": "<보조 방식>"}`(gemini.agy 의 `code`). 방식을 받는지는 runtime 이 공급자에게 묻는다."""
        if isinstance(body, dict) and set(body) == {"mode"} and isinstance(body["mode"], str) and 0 < len(body["mode"]) <= 16:
            return 202, {"schema": 1, **self.rt.login(m["id"], body["mode"])}, {}
        _empty(body)
        return 202, {"schema": 1, **self.rt.login(m["id"])}, {}

    def _provider_login_code(self, m, body):
        if not isinstance(body, dict) or set(body) != {"code"} or not isinstance(body["code"], str) \
                or not (0 < len(body["code"]) <= CODE_MAX):
            raise ConnectError(422, "bad_code")
        return 200, {"schema": 1, **self.rt.login_code(m["id"], m["lid"], body["code"])}, {}

    def _provider_login_cancel(self, m, body):
        _empty(body)
        return 200, {"schema": 1, **self.rt.login_cancel(m["id"], m["lid"])}, {}

    def _provider_logout(self, m, body):
        _empty(body)
        out = self.rt.logout(m["id"])
        return (202 if out.get("kind") == "terminal" else 200), {"schema": 1, **out}, {}

    def _provider_ack(self, m, body):
        if not isinstance(body, dict) or set(body) != {"group", "version"} or body["group"] not in ("notice", "transfer") \
                or not isinstance(body["version"], str):
            raise ConnectError(422, "invalid")
        from wask.settings_store import SaveFailed
        try:
            out = self.rt.ack(m["id"], body["group"], body["version"])
        except SaveFailed:
            raise ConnectError(500, "settings_save_failed")
        return 200, out, {"rev": out["rev"], "changed_keys": [f"ack.{out['ack']['group']}.{out['ack']['key']}"]}
