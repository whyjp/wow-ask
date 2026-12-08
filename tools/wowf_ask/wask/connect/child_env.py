"""자식 프로세스 환경(docs/36e 4.1, 36b 7절): 인증 변수 거부 목록을 먼저 적용하고, 환경에 있던 인증 변수는 **이름만** 카드 경고로 보낸다.

- (1) 거부 목록: 인증·공급자 선택 변수를 환경에서 뺀다. Windows 환경 변수 이름은 대소문자를 가리지 않으므로 대문자로 비교한다.
  `-p` 는 `ANTHROPIC_API_KEY` 가 있으면 늘 그 키를 쓰므로(구독 표시가 거짓이 되고 과금이 바뀐다, docs/22 I6) 질의·상태 명령·로그인 터미널
  모두 같은 환경에서 실행한다. 거부 목록은 모든 CLI 에 같다(Claude 자식이 OpenAI 키를 볼 이유가 없다).
- (2) 최소 허용 목록: CLI 마다 "그 환경에서 `--version` 과 상태 명령이 성공한다"를 시험으로 확인한 뒤에만 켠다(`ALLOWLIST_VERIFIED`).
  지금은 어느 CLI 도 켜지 않았다. 켜도 거부 목록을 그 위에 한 번 더 적용한다.
- 값은 어디에도 남기지 않는다. `stripped`(뺀 이름)와 `denied_names`(환경에 있는 인증 변수 이름)는 모양이 `[A-Za-z0-9_]{1,64}` 인 이름만 낸다.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass

# 정확한 이름(대문자). 새 이름은 여기에 더한다.
DENY_NAMES = frozenset({
    # Claude: 클라우드 공급자 인증과 구독 토큰
    "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY",
    "CLAUDE_CODE_SKIP_BEDROCK_AUTH", "CLAUDE_CODE_SKIP_VERTEX_AUTH", "CLAUDE_CODE_SKIP_FOUNDRY_AUTH",
    "AWS_BEARER_TOKEN_BEDROCK", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN",
    # OpenAI·Codex
    "CODEX_API_KEY",
    # Gemini·Google
    "GEMINI_API_KEY", "GOOGLE_API_KEY", "GOOGLE_APPLICATION_CREDENTIALS", "GOOGLE_GENAI_USE_VERTEXAI", "GOOGLE_GENAI_USE_GCA",
})
# 접두(대문자). `CLAUDE_CODE_USE_*` 는 접두로 두지 않는다: `CLAUDE_CODE_USE_POWERSHELL_TOOL` 같은 기능 스위치가 있다(이 PC 의 환경에서 관찰).
# ANTHROPIC_* 는 키·토큰뿐 아니라 접속 주소(BASE_URL)·모델 지정도 구독 경로의 전제를 깨므로 통째로 뺀다.
DENY_PREFIXES = (
    "ANTHROPIC_",           # API_KEY, AUTH_TOKEN, BASE_URL, MODEL, VERTEX_*, FOUNDRY_* 등
    "CLAUDE_CODE_OAUTH_",   # TOKEN, REFRESH_TOKEN, SCOPES 등
    "OPENAI_",
)

# ---- 최소 허용 목록(켜지 않았다) ----
ALLOW_NAMES = frozenset(n.upper() for n in (      # 이름은 소문자로 적고 대문자로 모은다(비교는 대소문자 무시). 대문자 `LOCALAPPDATA` 문자열은 test_path_sources 가 저장소 경로 조합으로 본다
    "systemroot", "systemdrive", "windir", "path", "pathext", "comspec", "userprofile", "username", "userdomain", "appdata",
    "localappdata", "programdata", "temp", "tmp", "homedrive", "homepath", "public", "allusersprofile", "os",
    "processor_architecture", "number_of_processors", "computername", "lang", "lc_all",
    "http_proxy", "https_proxy", "no_proxy", "all_proxy", "ssl_cert_file", "ssl_cert_dir", "node_extra_ca_certs",
    "mcp_tool_timeout",     # claude_env() 가 정한다
))
ALLOW_PREFIXES = ("PROGRAMFILES", "COMMONPROGRAMFILES", "PROGRAMW6432", "COMMONPROGRAMW6432")
# CLI 별 설정 변수. Claude 는 Windows 에서 Git Bash 위치(CLAUDE_CODE_GIT_BASH_PATH)가 필요할 수 있다 [미검증].
CLI_ALLOW = {
    "claude": frozenset({"CLAUDE_CONFIG_DIR", "CLAUDE_CODE_GIT_BASH_PATH", "DISABLE_AUTOUPDATER"}),
    "codex": frozenset({"CODEX_HOME"}),
    "agy": frozenset(),
}
# CLI 별 고정 값: 와스크가 띄우는 자식에는 늘 이 값을 준다(사용자 환경의 값보다 먼저). claude 는 자동 갱신을 끈다: 받은 공식 claude(docs/36g 5.3)가
# 스스로 바뀌거나 `~/.local/bin` 에 설치하지 않게 하고, 시험한 버전 범위(cli_locate.CLAUDE)에 머물게 한다. 갱신은 와스크 릴리스의 상수 표로 한다.
CLI_FIXED = {
    "claude": {"DISABLE_AUTOUPDATER": "1"},
}
# 허용 목록을 켜도 되는가: 실제 CLI 의 `--version`·상태 명령이 허용 목록 환경에서 성공함을 확인한 뒤 True 로 바꾼다(36b 7절). 지금은 모두 끔.
ALLOWLIST_VERIFIED = {"claude": False, "codex": False, "agy": False}

_NAME_OK = re.compile(r"^[A-Za-z0-9_]{1,64}$")


@dataclass(frozen=True)
class ChildEnv:
    env: dict           # 자식에게 줄 환경(인증 변수 없음)
    stripped: tuple     # 뺀 인증 변수의 이름(정렬, 값 없음)


def is_auth_var(name) -> bool:
    if not isinstance(name, str):
        return False
    up = name.upper()
    return up in DENY_NAMES or up.startswith(DENY_PREFIXES)


def denied_names(environ=None) -> tuple:
    """환경에 있는 인증 변수의 이름(정렬, 값 없음). 카드 경고용."""
    env = os.environ if environ is None else environ
    return tuple(sorted({k for k in env if is_auth_var(k) and _NAME_OK.match(k)}, key=str.upper))


def _allowed(name: str, cli: str | None) -> bool:
    up = name.upper()
    return up in ALLOW_NAMES or up.startswith(ALLOW_PREFIXES) or (cli is not None and up in CLI_ALLOW.get(cli, ()))


def build(base=None, *, cli: str | None = None, allowlist: bool | None = None, extra: dict | None = None) -> ChildEnv:
    """자식 환경. `base` 는 호출자가 준 env(없으면 현재 프로세스 환경)이고 거기서 인증 변수를 뺀다(claude_env() 가 더한 MCP_TOOL_TIMEOUT 등은 남는다).
    `allowlist` None 이면 CLI 의 `ALLOWLIST_VERIFIED` 를 따른다. `extra` 는 거부 목록을 지난 뒤 더하는 값이다(인증 변수 이름이면 무시)."""
    src = os.environ if base is None else base
    use_allow = ALLOWLIST_VERIFIED.get(cli or "", False) if allowlist is None else bool(allowlist)
    env, stripped = {}, set()
    for k, v in src.items():
        if not isinstance(k, str):
            continue
        if is_auth_var(k):
            if _NAME_OK.match(k):
                stripped.add(k)
            continue
        if use_allow and not _allowed(k, cli):
            continue
        env[k] = v
    for k, v in (extra or {}).items():
        if isinstance(k, str) and not is_auth_var(k):
            env[k] = v
    for k, v in CLI_FIXED.get(cli or "", {}).items():
        for old in [n for n in env if n.upper() == k]:      # Windows 이름은 대소문자를 가리지 않는다: 다른 표기의 사용자 값을 지운다
            del env[old]
        env[k] = v
    return ChildEnv(env, tuple(sorted(stripped, key=str.upper)))
