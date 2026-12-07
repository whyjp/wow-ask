"""`gemini.agy` 인증 공급자(docs/36e). 상태 명령이 없어 unknown 으로 시작하고 질의 결과로 갱신한다. 로그인은 터미널에서 agy 대화형 실행.

채우는 묶음: B6. 계약은 `wask.connect.status.BaseAuth`(덮어쓰지 않은 메서드는 not_implemented, 상태는 unknown).
"""
from __future__ import annotations

from wask.connect.status import BaseAuth


class AgyAuth(BaseAuth):
    route_id = "gemini.agy"
