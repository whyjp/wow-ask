"""`GET /api/usage` 처리(docs/36h 8절). 대시보드 확장 모듈 계약(`dashboard_server.API_EXTENSIONS`): `write_route`, `methods_for`, `reads`, `available`, `handle`.

읽기 전용이다(쓰기 경로 표와 W1~W7 에 들어가지 않는다). 응답은 통일 스키마의 경로별 보기뿐이고 계정·플랜·토큰 값이 없다.
오래된 명령형 값은 백그라운드 갱신을 시작하지만 응답은 기다리지 않는다.
"""
from __future__ import annotations

from wask.connect import routes

PATH = "/api/usage"


def write_route(path: str, method: str):
    return None


def methods_for(path: str) -> list:
    return []


def reads(path: str) -> bool:
    return True


def _hub(server):
    return getattr(getattr(getattr(server, "connect", None), "rt", None), "usage", None)


def available(server) -> bool:
    return _hub(server) is not None


def handle(handler, method: str, path: str, body, req_id) -> bool:
    if path != PATH:
        return False
    hub = _hub(handler.server)
    if method != "GET" or hub is None:
        handler.send_json(404, {"error": "not found"})
        return True
    handler.send_json(200, hub.view_all([r.id for r in routes.listed_routes()], kick=True))
    return True
