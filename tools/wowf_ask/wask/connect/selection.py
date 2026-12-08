"""설정 `selection` 의 검증과 선택 적용(docs/36e 2.6).

`selection = {"route": Route id | None, "models": {Route id: 모델 단계 id}}`(단계는 `default`·`light`·`medium`·`high`, 고정 표 Route 만 모델 id). 경로를 바꿨다가 돌아와도 고른 모델을 기억한다.
`normalize` 는 설정 저장소에 주입하는 검증기다(저장소는 connect 를 import 하지 않는다). 선택은 `POST /api/providers/select`
한 길로만 바뀐다(A-30): `apply` 가 Gate 의 선택 시점 검사를 지난 뒤 `selection` 과 `default_provider` 를 한 번에 쓴다.
"""
from __future__ import annotations

from wask.connect import gate, models, routes


class SelectionInvalid(ValueError):
    pass


def default() -> dict:
    return {"route": None, "models": {}}


def normalize(v) -> dict:
    """검증하고 정규화한 사본. 모르는 Route·카탈로그 밖 모델·모르는 키는 SelectionInvalid(값은 메시지에 넣지 않는다)."""
    if not isinstance(v, dict) or set(v) - {"route", "models"}:
        raise SelectionInvalid("shape")
    route = v.get("route")
    if route is not None and routes.get(route) is None:
        raise SelectionInvalid("route")
    ms = v.get("models", {})
    if not isinstance(ms, dict):
        raise SelectionInvalid("models")
    out = {}
    for rid, m in ms.items():
        if routes.get(rid) is None or not models.valid_model(rid, m):
            raise SelectionInvalid("model")
        out[rid] = m
    return {"route": route, "models": out}


def lenient(v) -> dict:
    """파일에서 읽을 때: 모르는 값은 버리고 기본값으로(설정 파일 전체를 버리지 않는다). 예전 저장값(claude 별칭, `gemini-*`, codex 의 `None`)은
    단계로 옮긴다(`models.migrate`). 옮길 수 없는 값은 그 Route 의 기억을 버려 기본 단계로 돌아간다."""
    if not isinstance(v, dict) or not isinstance(v.get("models", {}), dict):
        return default()
    keep = {}
    for r, m in v.get("models", {}).items():
        if routes.get(r) is None:
            continue
        mm = models.migrate(r, m)
        if mm is not models.DROP:
            keep[r] = mm
    route = v.get("route") if routes.get(v.get("route")) is not None else None
    return {"route": route, "models": keep}


def current(settings_doc: dict | None) -> dict:
    return lenient((settings_doc or {}).get("selection", default()))


def model_for(settings_doc: dict | None, route_id: str):
    """그 Route 에 기억된 모델 단계. 없으면 기본 단계."""
    sel = current(settings_doc)
    if route_id in sel["models"]:
        return sel["models"][route_id]
    return models.default_model(route_id)


def apply(store, route_id, model, rev, disabled: frozenset = frozenset(), unavailable: frozenset = frozenset()) -> tuple:
    """선택을 저장한다. (새 문서, 바뀐 키). Gate 실패는 GateRejected, 저장소 오류(RevConflict 등)는 그대로 올린다.
    model 이 None 이면 기억된 단계(없으면 기본)를 쓴다. 예전 별칭(claude.cli 의 haiku·sonnet·opus)은 단계로 옮겨 받는다."""
    doc = store.snapshot()
    model = models.canonical(route_id, model)
    if model is None and not models.valid_model(route_id, None):
        model = model_for(doc, route_id) if routes.get(route_id) is not None else None
    g = gate.check_select(route_id, model, doc, disabled, unavailable)
    if not g.passed:
        raise GateRejected(g)
    sel = current(doc)
    sel = {"route": route_id, "models": {**sel["models"], route_id: model}}
    return store.update(rev, {"selection": sel, "default_provider": routes.get(route_id).settings_provider})


class GateRejected(Exception):
    def __init__(self, result):
        super().__init__(result.reason)
        self.result = result
