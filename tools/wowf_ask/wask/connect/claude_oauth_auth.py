"""`claude.oauth` 인증 공급자(docs/36e). 상태는 vault 레코드, 로그인은 PKCE 브라우저 흐름(login_state·login_code·login_cancel), 로그아웃은 vault 삭제와 원격 폐기 시도.

채우는 묶음: B3a. 계약은 `wask.connect.status.BaseAuth`(덮어쓰지 않은 메서드는 not_implemented, 상태는 unknown).
"""
from __future__ import annotations

from wask.connect.status import BaseAuth


class ClaudeOAuthAuth(BaseAuth):
    route_id = "claude.oauth"
