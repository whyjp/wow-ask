"""OAuth 어댑터(docs/36e 3.1, 36g 2.1). 주소·식별자·scope 는 이 모듈의 상수로만 둔다(A-14). 경로 서명 재료(ROUTE_SIG_FILES).

`SIWC`: Sign in with ChatGPT 의 오픈소스·로컬 앱용 공개 흐름(공식 문서 "Registration and sign-in", "Accounts and sessions", 2026-12 열람).
비밀 키·파트너 키가 없다. 첫 로그인은 `dynamic_agent_client` 로 등록하고 콜백이 준 발급 client_id 를 저장해 이후 모든 요청에 쓴다.
`revoke_url` 은 공식 문서가 `openid-configuration` 의 `revocation_endpoint` 를 쓰라고 하고, 값은 공개 소스(opencode)에서 본 주소다 `[미검증]`.
id 토큰 서명(JWKS) 검증은 하지 않고 발급자·대상·만료·nonce 만 본다(토큰 엔드포인트와의 TLS 로 발급자를 확인, 결정 대기 `[미검증]`).
Claude 어댑터 (나)는 사용자 판단 전까지 만들지 않는다(A-44).
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Adapter:
    name: str
    issuer: str
    authorize_url: str
    token_url: str
    revoke_url: str
    models_url: str
    resource: str
    scopes: tuple
    plan_scope: str                 # 플랜 사용 권한 scope. 받은 scope 에 없으면 추론하지 않는다
    register_client_id: str         # 첫 등록 진입점 client_id(저장하지 않는다)
    agent_name_hint: str            # 첫 등록 때만 보내는 앱 이름(사용자가 승인 화면에서 바꿀 수 있다)
    redirect_path: str = "/auth/callback"
    ports: tuple = (0,)             # 루프백 포트 후보(0 = OS 가 고르는 빈 포트. 공식 문서: 포트만 바뀔 수 있다)


SIWC = Adapter(
    name="siwc",
    issuer="https://auth.openai.com",
    authorize_url="https://auth.openai.com/api/accounts/authorize",
    token_url="https://auth.openai.com/api/accounts/oauth/token",
    revoke_url="https://auth.openai.com/api/accounts/oauth/revoke",
    models_url="https://api.openai.com/v1/models",
    resource="https://api.openai.com/v1",
    scopes=("openid", "profile", "email", "offline_access", "resource.invoke", "chatgpt.tokens.use.direct"),
    plan_scope="chatgpt.tokens.use.direct",
    register_client_id="dynamic_agent_client",
    agent_name_hint="WoW Forever Ask",
)
