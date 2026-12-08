"""PKCE 엔진(docs/36e 3.2, 36g 2.1): verifier, S256 challenge, state·nonce, 승인 주소 조립. 표준 라이브러리만.

- verifier 는 `secrets.token_urlsafe(64)`(86자, RFC 7636 의 43~128자 안), challenge 는 SHA-256 의 base64url(패딩 없음).
- state·nonce 는 시도마다 새로 뽑는 32바이트 무작위 값이다.
- 승인 주소는 값마다 퍼센트 인코딩한다. 주소에는 토큰을 넣지 않는다(`id_token_hint` 는 승인 주소에만 쓰고 로그에 남기지 않는다).
"""
from __future__ import annotations

import base64
import hashlib
import secrets
from urllib.parse import urlencode


def verifier() -> str:
    return secrets.token_urlsafe(64)


def challenge(v: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(v.encode("ascii")).digest()).rstrip(b"=").decode("ascii")


def token() -> str:
    """state·nonce 용 무작위 값."""
    return secrets.token_urlsafe(32)


def authorize_url(endpoint: str, params: dict) -> str:
    """승인 주소. None 인 값은 넣지 않는다."""
    q = urlencode([(k, v) for k, v in params.items() if v is not None])
    return f"{endpoint}?{q}"
