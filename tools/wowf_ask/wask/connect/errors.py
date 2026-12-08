"""오류 분류(docs/36e 2.3, 36b 8절)와 API 오류 형식.

- 질의 결과 dict 의 `error_kind` 는 runtime 의 ask 래퍼가 붙인다. 서비스는 `SALVAGE_SKIP` 에 든 분류이면 salvage 를 건너뛴다(A-29).
- `ConnectError` 는 `/api/providers*` 처리 중의 거부다. 응답 본문은 `{"error": code, "message": 한국어 한 줄, **extra}`(P5a 형식).
  메시지와 extra 에 CLI 원문, 이메일, 토큰, 승인 코드, 키 값을 넣지 않는다.
"""
from __future__ import annotations

# ---- 질의 오류 분류 ----
CLI_MISSING = "cli_missing"
CLI_VERSION_UNSUPPORTED = "cli_version_unsupported"
POLICY_BLOCKED = "policy_blocked"
UNSUPPORTED_CAPABILITY = "unsupported_capability"
AUTH_REQUIRED = "auth_required"
RATE_LIMITED = "rate_limited"                  # 사용 한도·속도 제한(세부 사유·리셋 시각은 결과의 `limit`, limit_hold.lift)
OVERLOADED = "overloaded"                      # 제공자 서버 혼잡(529 등). 한도가 아니라 차단을 걸지 않는다
ENTITLEMENT_MISSING = "entitlement_missing"
ISOLATION_VIOLATION = "isolation_violation"
TRANSIENT_NETWORK = "transient_network"
ADAPTER_MISSING = "adapter_missing"            # 이 빌드에 그 Route 의 인증 어댑터가 없다(routes.ADAPTERS)
MODEL_UNRESOLVED = "model_unresolved"          # 모델 인자가 필수인 Route(claude.oauth)가 고른 단계를 모델로 풀지 못했다(목록 없음·단계에 맞는 모델 없음). 선택은 되지만 질의는 실행하지 않는다
CMDLINE_TOO_LONG = "cmdline_too_long"          # 조립한 명령줄이 Windows 한도를 넘는다(B2). salvage(증거 요약만의 짧은 요청)는 될 수 있어 건너뛰지 않는다
CLI_UNSUPPORTED_INSTALL = "cli_unsupported_install"   # .cmd·.bat 래퍼(npm 설치)는 질의 경로가 지원하지 않는다(B2). salvage 도 같은 CLI 라 건너뛴다
# 하네스가 이미 쓰는 분류(현행): stalled, timeout, bad_output, cancelled
# 로그인 흐름 분류(질의와 무관)
LOGIN_CANCELLED = "login_cancelled"
LOGIN_TIMEOUT = "login_timeout"
LOGIN_STATE_MISMATCH = "login_state_mismatch"

QUERY_KINDS = (CLI_MISSING, CLI_VERSION_UNSUPPORTED, POLICY_BLOCKED, UNSUPPORTED_CAPABILITY, AUTH_REQUIRED, RATE_LIMITED,
               ENTITLEMENT_MISSING, ISOLATION_VIOLATION, TRANSIENT_NETWORK, ADAPTER_MISSING, CMDLINE_TOO_LONG,
               CLI_UNSUPPORTED_INSTALL, MODEL_UNRESOLVED, OVERLOADED)
LOGIN_KINDS = (LOGIN_CANCELLED, LOGIN_TIMEOUT, LOGIN_STATE_MISMATCH)

# salvage 를 건너뛰는 분류(A-29): 같은 경로로 다시 불러도 실패하거나, 사용자가 손대야 하는 상태. 격리 위반은 결과를 버린 질의이니 다시 부르지 않는다.
# 한도(rate_limited)와 서버 혼잡(overloaded)은 salvage 대신 사유 안내로 답한다(service._limit_answer)
SALVAGE_SKIP = frozenset({AUTH_REQUIRED, RATE_LIMITED, OVERLOADED, POLICY_BLOCKED, CLI_MISSING, CLI_VERSION_UNSUPPORTED, ADAPTER_MISSING,
                          CLI_UNSUPPORTED_INSTALL, ISOLATION_VIOLATION, MODEL_UNRESOLVED})

# 질의 결과의 error 문자열(현행 claude_runner)에서 분류로. 여기에 없는 실패는 분류 없음(현행 처리)
_ERROR_TEXT = {
    "claude CLI not found": CLI_MISSING,
}

MESSAGES = {
    CLI_MISSING: "CLI 가 설치되어 있지 않습니다.",
    CLI_VERSION_UNSUPPORTED: "CLI 버전이 지원 범위 밖입니다.",
    POLICY_BLOCKED: "이 경로는 지금 사용할 수 없습니다.",
    UNSUPPORTED_CAPABILITY: "이 경로의 실행기가 아직 준비되지 않았습니다.",
    AUTH_REQUIRED: "다시 로그인해야 합니다.",
    RATE_LIMITED: "구독 한도에 도달했습니다.",
    OVERLOADED: "제공자 서버가 혼잡합니다.",
    ENTITLEMENT_MISSING: "이 계정으로는 이 모델을 쓸 수 없습니다.",
    ISOLATION_VIOLATION: "허용하지 않은 도구 사용이 감지되어 결과를 버렸습니다.",
    TRANSIENT_NETWORK: "네트워크 연결에 실패했습니다.",
    ADAPTER_MISSING: "이 빌드에는 이 경로의 연결 어댑터가 없습니다.",
    MODEL_UNRESOLVED: "고른 모델 단계에 맞는 모델을 아직 찾지 못했습니다. 연결 확인으로 모델 목록을 다시 받아 보세요.",
    CMDLINE_TOO_LONG: "요청이 너무 길어 실행할 수 없습니다.",
    CLI_UNSUPPORTED_INSTALL: "npm 설치 래퍼(.cmd·.bat)는 질의에 쓸 수 없습니다. 실행 파일 설치본(claude.exe)을 설치하세요.",
}


def classify(res) -> str | None:
    """질의 결과 dict 의 분류. 실행기·래퍼가 이미 붙인 `error_kind` 가 있으면 그것, 없으면 error 문자열로 판정한다.
    error 문자열이 분류 이름 그대로(실행기가 오류를 분류 코드로 낸 경우, 예: "auth_required")이면 그 분류다."""
    if not isinstance(res, dict) or res.get("ok"):
        return None
    kind = res.get("error_kind")
    if isinstance(kind, str) and kind:
        return kind
    err = str(res.get("error") or "")
    if err in QUERY_KINDS:
        return err
    return _ERROR_TEXT.get(err)


def skip_salvage(res) -> bool:
    return isinstance(res, dict) and res.get("error_kind") in SALVAGE_SKIP


# ---- API 오류 ----
class ConnectError(Exception):
    """`/api/providers*` 의 거부. status 는 HTTP 상태, code 는 소문자 코드(감사 로그의 result)."""

    def __init__(self, status: int, code: str, message: str = "", **extra):
        super().__init__(code)
        self.status = status
        self.code = code
        self.message = message or API_MESSAGES.get(code, "요청을 처리하지 못했습니다.")
        self.extra = extra

    def body(self) -> dict:
        return {"schema": 1, "error": self.code, "message": self.message, **self.extra}


API_MESSAGES = {
    "unknown_route": "알 수 없는 경로입니다.",
    "not_found": "찾을 수 없습니다.",
    "invalid": "요청 값이 올바르지 않습니다.",
    "rev_conflict": "다른 곳에서 설정이 바뀌었습니다. 다시 불러오세요.",
    "not_eligible": "이 경로는 아직 활성 경로로 고를 수 없습니다.",
    "notice_required": "먼저 안내를 확인해야 합니다.",
    "policy_blocked": "이 경로는 지금 사용할 수 없습니다.",
    "not_installed": "CLI 가 설치되어 있지 않습니다.",
    "version_unsupported": "CLI 버전이 지원 범위 밖입니다.",
    "login_in_progress": "로그인이 이미 진행 중입니다.",
    "logout_failed": "로그아웃 명령이 실패했습니다.",
    "login_failed": "로그인을 시작하지 못했습니다.",
    "terminal_unavailable": "터미널 창을 열 수 없습니다. 명령을 복사해 직접 실행하세요.",
    "not_implemented": "이 기능은 아직 준비되지 않았습니다.",
    "version_mismatch": "안내 문안이 바뀌었습니다. 다시 읽어 주세요.",
    "bad_state": "로그인 흐름이 이 단계가 아닙니다.",
    "bad_code": "코드 형식이 올바르지 않습니다.",
    "settings_save_failed": "설정을 저장하지 못했습니다.",
    "unavailable": "설정 저장소가 없습니다.",
    ADAPTER_MISSING: "이 빌드에는 이 경로의 연결 어댑터가 없습니다.",
}

# /api/providers* 가 낼 수 있는 오류 코드(한 곳). HTTP 상태는 처리 쪽이 정한다
API_CODES = tuple(API_MESSAGES)
