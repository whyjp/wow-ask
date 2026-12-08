"""Policy Gate(docs/36e 2.4, 36b 3절). 순수 함수: 입력은 Route id·설정 문서·차단 목록·상태뿐이고 파일·프로세스를 건드리지 않는다.

시점 넷: 선택(select), 로그인 전(login), 토큰 교환 전(oauth 엔진 B3a 가 직접 검사), 매 추론 전(infer).
playground 의 경로 지정도 infer 를 똑같이 지난다. 매니페스트 `selectable=False` Route 는 select 에서만 막힌다(A-17).
선택 가능 여부의 연동 상태 조건(`routes.LINKED_STATES`)은 카드의 `selectable` 표시에만 쓰고 여기서는 보지 않는다(36e 2.4).
"""
from __future__ import annotations

from dataclasses import dataclass

from wask.connect import errors, models, notices, routes

DISABLE_ENV = "WASK_DISABLE_ROUTES"     # 쉼표로 이은 Route id. 차단 스위치(설정의 routes.disabled 와 합친다)


@dataclass(frozen=True)
class GateResult:
    passed: bool
    reason: str | None = None           # 실패 코드(시점별 표). 통과면 None
    detail: dict | None = None          # 고지가 필요하면 {"group", "key", "version"}

    def view(self) -> dict:
        return {"passed": self.passed, "reason": self.reason}


OK = GateResult(True)


def disabled_routes(settings_doc: dict | None, environ) -> frozenset:
    """차단 스위치: 설정 `routes.disabled`(Route id 목록)와 환경 변수 WASK_DISABLE_ROUTES. environ 은 호출하는 쪽이 넘긴다(순수 함수)."""
    env = environ or {}
    out = set()
    rs = (settings_doc or {}).get("routes")
    if isinstance(rs, dict) and isinstance(rs.get("disabled"), list):
        out |= {x for x in rs["disabled"] if isinstance(x, str)}
    out |= {x.strip() for x in str(env.get(DISABLE_ENV) or "").split(",") if x.strip()}
    return frozenset(out)


def _notice(route, settings_doc) -> GateResult | None:
    nk = notices.notice_key(route)
    if nk is None or notices.acked(settings_doc, *nk):
        return None
    cur = notices.current(*nk)
    return GateResult(False, "notice_required", {"route": route.id, "group": nk[0], "key": nk[1], "version": cur["version"]})


def check_select(route_id, model, settings_doc: dict | None, disabled: frozenset = frozenset(),
                 unavailable: frozenset = frozenset(), effort=None) -> GateResult:
    """선택 시점. 실패 코드: invalid(모르는 Route·카탈로그 밖 모델), adapter_missing, policy_blocked, not_eligible, notice_required.
    unavailable: 이 빌드에 인증 어댑터가 없는 Route(runtime 이 routes.ADAPTERS 로 판정해 넘긴다)."""
    route = routes.get(route_id)
    if route is None:
        return GateResult(False, "invalid")
    if route.id in unavailable:
        return GateResult(False, errors.ADAPTER_MISSING)
    if route.id in disabled:
        return GateResult(False, "policy_blocked")
    if not routes.selectable(route):
        return GateResult(False, "not_eligible")
    if not models.valid_model(route.id, model):
        return GateResult(False, "invalid")
    if effort is not None and not models.valid_effort(route.id, effort):       # 추론 깊이: 그 Route 가 지원하는 값(없으면 None = 기억된 값)
        return GateResult(False, "invalid")
    return _notice(route, settings_doc) or OK


def check_login(route_id, settings_doc: dict | None, disabled: frozenset = frozenset(), status=None,
                unavailable: frozenset = frozenset()) -> GateResult:
    """로그인 전. 실패 코드: adapter_missing, policy_blocked, notice_required(위험 고지 경로만), not_installed, version_unsupported.
    환경의 인증 변수는 경고만 한다(자식 환경에서 뺀다)."""
    route = routes.get(route_id)
    if route is None:
        return GateResult(False, "invalid")
    if route.id in unavailable:
        return GateResult(False, errors.ADAPTER_MISSING)
    if route.id in disabled:
        return GateResult(False, "policy_blocked")
    if route.notice == "risk":
        n = _notice(route, settings_doc)
        if n is not None:
            return n
    state = getattr(status, "state", None)
    if state in ("not_installed", "version_unsupported", "policy_blocked"):
        return GateResult(False, state)
    return OK


# 추론 전 실패를 질의 오류 분류로
_INFER = {"not_installed": errors.CLI_MISSING, "version_unsupported": errors.CLI_VERSION_UNSUPPORTED,
          "policy_blocked": errors.POLICY_BLOCKED, "logged_out": errors.AUTH_REQUIRED, "expired": errors.AUTH_REQUIRED}


def check_infer(route_id, settings_doc: dict | None, disabled: frozenset = frozenset(), status=None,
                unavailable: frozenset = frozenset()) -> GateResult:
    """매 추론 전. 실패 코드는 질의 오류 분류(adapter_missing, policy_blocked, cli_missing, cli_version_unsupported, auth_required).
    고지 확인이 없거나 낡았으면 policy_blocked(detail 에 고지). 상태가 unknown·expiring·logging_in 이면 막지 않는다.
    playground 의 경로 지정도 이 검사를 지난다(어댑터가 없는 Route 는 여기서도 막힌다). selectable 은 보지 않는다(A-17)."""
    route = routes.get(route_id)
    if route is not None and route.id in unavailable:
        return GateResult(False, errors.ADAPTER_MISSING)
    if route is None or route.id in disabled:
        return GateResult(False, errors.POLICY_BLOCKED)
    n = _notice(route, settings_doc)
    if n is not None:
        return GateResult(False, errors.POLICY_BLOCKED, n.detail)
    kind = _INFER.get(getattr(status, "state", None))
    if kind is not None:
        return GateResult(False, kind)
    return OK
