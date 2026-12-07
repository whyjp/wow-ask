"""고지 문안과 버전(docs/36e 3.7, 36d 7절). `GET /api/providers` 의 `notices` 로 FE 에 간다.

키는 `<group>.<key>`: group `notice` 는 Route id 별 위험 고지(선택·로그인 전 확인 한 번), group `transfer` 는 Claude 가 아닌 회사로
질의가 간다는 외부 전송 고지(제공자별). 확인 기록은 설정의 `ack.<group>.<key> = {version, at}` 이고 버전이 바뀌면 다시 확인받는다.
문안은 B3a(위험 고지), B5·B6(전송 고지 덧붙임)가 채운다(A-09). 행 하나가 한 고지다(묶음마다 자기 행만 고친다).
"""
from __future__ import annotations

import re

KEY_RE = re.compile(r"^[a-z]+(\.[a-z]+)?$")
VERSION_RE = re.compile(r"^[A-Za-z0-9._-]{1,32}$")
GROUPS = ("notice", "transfer")

NOTICES: dict = {
    "notice.claude.oauth": {
        "version": "36e-risk-1",
        "title": "구독 로그인(OAuth) 경로 안내",
        "body": "이 경로는 공식 CLI 를 거치지 않고, 이 앱이 브라우저 로그인으로 받은 토큰으로 Claude 를 직접 부릅니다. "
                "토큰은 이 PC 의 보관소에만 저장됩니다. 서비스 약관이 이런 사용을 제한할 수 있고, 구독 계정에 계정 조치가 "
                "내려질 가능성이 있습니다. 공식 CLI 경로(Claude · 로컬 CLI)를 따로 쓸 수 있고, 로그아웃하면 보관한 토큰을 지웁니다.",
    },
    "transfer.openai": {
        "version": "36d-7.2-1",
        "title": "외부 전송 안내(OpenAI)",
        "body": "이 경로를 고르면 질문과 게임 맥락이 OpenAI 로 전송됩니다.",
    },
    "transfer.google": {
        "version": "36d-7.2-1",
        "title": "외부 전송 안내(Google)",
        "body": "이 경로를 고르면 질문과 게임 맥락이 Google 로 전송됩니다.",
    },
}


def notice_key(route) -> tuple | None:
    """Route 의 고지 (group, key). 고지가 없으면 None. risk 는 Route id 별, transfer 는 제공자별."""
    if route.notice == "risk":
        return "notice", route.id
    if route.notice == "transfer":
        return "transfer", route.provider
    return None


def current(group: str, key: str) -> dict | None:
    return NOTICES.get(f"{group}.{key}")


def acked(settings_doc: dict, group: str, key: str) -> bool:
    """설정의 확인 기록이 지금 문안 버전과 같은가."""
    cur = current(group, key)
    if cur is None:
        return True
    rec = (((settings_doc or {}).get("ack") or {}).get(group) or {}).get(key)
    return isinstance(rec, dict) and rec.get("version") == cur["version"]


def view() -> dict:
    return {k: {"version": v["version"], "title": v["title"], "body": v["body"]} for k, v in NOTICES.items()}
