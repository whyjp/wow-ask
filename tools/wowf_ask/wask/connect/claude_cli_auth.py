"""`claude.cli` 인증 공급자(docs/36e). `claude auth status` 의 종료 코드와 authMethod·loginExpiresAt 만 읽는다. 로그인 `claude auth login`, 로그아웃은 벤더 명령(K-05).

채우는 묶음: B2. 계약은 `wask.connect.status.BaseAuth`(덮어쓰지 않은 메서드는 not_implemented, 상태는 unknown).
"""
from __future__ import annotations

from wask.connect.status import BaseAuth


class ClaudeCliAuth(BaseAuth):
    route_id = "claude.cli"
