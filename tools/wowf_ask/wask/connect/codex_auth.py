"""`codex.cli` 인증 공급자(docs/36e). 상태 `codex login status`(종료 코드와 ChatGPT 여부만), 로그인 `codex login`.

채우는 묶음: B5. 계약은 `wask.connect.status.BaseAuth`(덮어쓰지 않은 메서드는 not_implemented, 상태는 unknown).
"""
from __future__ import annotations

from wask.connect.status import BaseAuth


class CodexAuth(BaseAuth):
    route_id = "codex.cli"
