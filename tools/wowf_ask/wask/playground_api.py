"""`/api/playground/*` 처리(docs/36f 5.1, 묶음 G2). 대시보드 서버가 W1~W7 판정을 마친 요청만 넘긴다.

대시보드 확장 모듈 계약(`dashboard_server.API_EXTENSIONS`): `write_route`, `methods_for`, `reads`, `available`, `handle`.

| 요청 | 종류 | 응답 |
|---|---|---|
| `POST /api/playground/ask` | 쓰기(본문 4KB, 키 한도 6회/60초) | 202 `{qid, session, status, queue, ctx_label, tools}` (`ctx` 없는 질의의 `ctx_label` 은 null, `options.local_data` 로 로컬 DB 도구를 뺀다) |
| `POST /api/playground/cancel` `{"qid"}` | 쓰기(본문 256B) | 200 `{qid, result}` (`skipped`·`suppressed`·`finished`·`unknown`) |
| `GET /api/playground/capabilities` | 읽기 | 지금 붙을 도구와 이유, 실행기 준비 상태(`executor.ready`·`reason`, `connect{ready, setup, routes[]}`), 로컬 데이터(`local_data{present, reason, toggle}`) |
| `GET /api/playground/sessions` | 읽기 | `[{session, turns, last_qid, t}]`(질문 원문 없음) |
| `GET /api/playground/trace/<qid>[?raw=1]` | 읽기 | `{qid, prompt, events[], truncated, dropped}` (입구가 낸 질의 ID 만, 그 밖은 404) |

진행 이벤트는 기존 `GET /api/stream`(SSE)으로 온다: 서비스의 `query`·`stage`·`progress`·`answer` 와, 입구의 tap 이 내는 `pg_trace`
(`wask.playground_trace`). 이 모듈은 SSE 를 따로 열지 않는다.

오류 응답은 `{"error": <코드>, "message": <한국어 한 줄>[, "field": <이름>]}` 이고 질문 원문을 되풀이하지 않는다.
감사 로그(`wask.audit_log`)에는 action(`playground_ask`·`playground_cancel`)과 결과 코드, 경로를 지정한 ask 의 경로 id(`provider`)만 남는다:
질문·질의 ID·세션 코드·모델은 받는 자리가 없다.
"""
from __future__ import annotations

import re
from collections import namedtuple
from urllib.parse import parse_qs, urlsplit

import wask.playground as playground
from wask.connect import routes

PREFIX = "/api/playground"
ASK_BODY = 4 * 1024
CANCEL_BODY = 256
ASK_RATE = (6, 60.0)             # 키별 한도(전역 한도에 더해)
NOT_FOUND = {"error": "not found"}

WriteRoute = namedtuple("WriteRoute", "action kind max_body rate_rule")

_WRITES = {
    PREFIX + "/ask": WriteRoute("playground_ask", "json", ASK_BODY, (*ASK_RATE, "playground_ask")),
    PREFIX + "/cancel": WriteRoute("playground_cancel", "json", CANCEL_BODY, None),
}
_TRACE = PREFIX + "/trace/"


def owns(path: str) -> bool:
    return path.startswith(PREFIX + "/")


def write_route(path: str, method: str) -> WriteRoute | None:
    """쓰기 경로 판정. POST 만 받는다."""
    return _WRITES.get(path) if method == "POST" else None


def methods_for(path: str) -> list:
    """Allow 헤더에 넣을 쓰기 메서드."""
    return ["POST"] if path in _WRITES else []


def reads(path: str) -> bool:
    """이 경로에서 GET 이 되는가(쓰기 경로는 읽기 분기에서 404 이므로 Allow 에 GET 을 넣지 않는다)."""
    return path not in _WRITES


def _entrance(server):
    pg = getattr(getattr(server, "svc", None), "playground", None)
    return pg if isinstance(pg, playground.Entrance) else None


def available(server) -> bool:
    """입구가 설치된 서비스인가. 아니면 서버가 404."""
    return _entrance(server) is not None


def _err(e: "playground.PlaygroundError") -> tuple:
    return e.status, e.as_dict()


def _bad(field: str) -> tuple:
    return _err(playground.PlaygroundError("bad_query", field))


# ---------- 쓰기 ----------
def _ask(pg, body) -> tuple:
    try:
        return 202, pg.submit(body)
    except playground.PlaygroundError as e:
        return _err(e)
    except Exception:                       # 입구가 감싸지 못한 예외: 원인은 서비스 로그에, 응답은 일반 문구
        return _err(playground.PlaygroundError("internal"))


def _audit_route(body) -> str | None:
    """감사 줄의 `provider` 자리에 넣을 경로 id: 매니페스트에 있는 id 만(질문·모델·그 밖의 값은 받는 자리가 없다)."""
    opts = body.get("options") if isinstance(body, dict) else None
    rid = opts.get("route") if isinstance(opts, dict) else None
    return rid if routes.get(rid) is not None else None


def _cancel(pg, body) -> tuple:
    if not isinstance(body, dict) or set(body) != {"qid"}:
        return _bad("body")
    qid = body["qid"]
    if not isinstance(qid, str) or not playground.QID_RE.match(qid):
        return _bad("qid")
    try:
        return 200, pg.cancel(qid)
    except Exception:
        return _err(playground.PlaygroundError("internal"))


# ---------- 읽기 ----------
def _trace(pg, path: str, query: str) -> tuple:
    qid = path[len(_TRACE):]
    if not playground.QID_RE.match(qid):    # 입구가 낸 질의 ID 의 모양만. 그 밖의 기록은 이 길로 읽지 못한다
        return 404, NOT_FOUND
    q = parse_qs(query, keep_blank_values=True)
    if set(q) - {"raw"} or len(q.get("raw", ["0"])) != 1 or q.get("raw", ["0"])[0] not in ("0", "1"):
        return _bad("raw")
    tr = pg.tracer
    out = tr.get(qid, raw=q.get("raw", ["0"])[0] == "1") if tr is not None else None
    return (200, out) if out is not None else (404, NOT_FOUND)


def _read(handler, pg, path: str) -> tuple:
    query = urlsplit(handler.path).query
    if path.startswith(_TRACE):
        return _trace(pg, path, query)
    if query:
        return 404, NOT_FOUND
    if path == PREFIX + "/capabilities":
        return 200, playground.capabilities(pg.svc)
    if path == PREFIX + "/sessions":
        return 200, pg.sessions()
    return 404, NOT_FOUND


# ---------- 대시보드 확장 모듈 계약 ----------
def handle(handler, method: str, path: str, body, req_id) -> bool:
    """W1~W7 판정을 지난 쓰기, 또는 GET. 이 접두가 아니면 False(다음 확장 모듈로)."""
    if not owns(path):
        return False
    pg = _entrance(handler.server)
    if method == "GET":
        code, out = _read(handler, pg, path) if pg is not None else (404, NOT_FOUND)
        handler.send_json(code, out)
        return True
    w = write_route(path, method)
    if w is None or pg is None:
        return False
    code, out = (_ask if w.action == "playground_ask" else _cancel)(pg, body)
    rid = _audit_route(body) if w.action == "playground_ask" else None
    handler.finish_write(w.action, req_id, code, out, {"provider": rid} if rid else None)
    return True
