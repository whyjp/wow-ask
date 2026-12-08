"""CLI 가 출력한 인증 주소의 검증·선택(docs/36e 4.3). `claude.cli`·`codex.cli` 의 웹 로그인(`web_login.py`)이 같은 규칙을 쓴다.

CLI 출력 한 줄에서 https 주소 후보를 꺼내 형식을 검증하고, 통과한 것 가운데 하나를 로그인 응답의 `url` 로 고른다.
이 주소는 FE 가 "브라우저가 열리지 않으면 이 주소를 여세요" 링크로 보이는 값이라, 이상한 주소가 링크가 되지 않게 아래 규칙으로 거른다.

거부 규칙: https 만(스킴은 소문자로 고쳐 낸다), 길이 2048 이하, 보이는 ASCII 만(공백·제어 문자·비ASCII·역슬래시 없음), 사용자 정보(`user:pw@`) 없음,
포트는 없거나 `443`(빈 포트·0·그 밖의 포트 거부), 호스트는 점이 있는 도메인 이름(라벨은 영숫자·하이픈이고 하이픈으로 시작·끝나지 않으며 63자 이하,
마지막 라벨은 영문자 2자 이상 또는 `xn--`)이라 IP 표기(10진·16진·8진·축약·정수형·IPv6)와 `localhost`·`*.localhost` 가 거부된다.
후보 추출: 색 코드(ANSI)를 지우고 `https://…` 를 찾아 끝 문장 부호를 뗀다(짝이 맞는 닫는 괄호는 주소의 일부로 남긴다).
선택: 경로·쿼리에 인증 단서(oauth·auth·accounts·login·authorize·client_id·redirect_uri 등)가 있는 첫 후보가 우선이고, 없으면 첫 유효 후보다.

답의 내용을 만들지 않는 모듈이다(로그인 응답의 표시용 주소만 다룬다).
"""
from __future__ import annotations

import ipaddress
import re
from urllib.parse import urlsplit

URL_MAX = 2048
_MIN_LEN = 12                                       # "https://a.bc" 보다 짧은 것은 주소가 아니다

_ANSI_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")
_URL_RE = re.compile(r"https?://[^\s\"'<>`]+", re.I)
_HOST_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$")
_TLD_RE = re.compile(r"^(?:[a-z]{2,63}|xn--[a-z0-9-]{1,59})$")        # 마지막 라벨은 글자뿐(숫자·16진·8진 표기의 IP 를 막는다)
_AUTH_HINTS = ("oauth", "auth", "accounts", "login", "signin", "sign-in", "authorize", "client_id", "redirect_uri", "response_type")
_TRAIL = ".,;:!?)]}>'\""
_PAIRS = {")": "(", "]": "[", "}": "{"}


def auth_url(text) -> str | None:
    """주소 후보 하나를 검증한다. 통과하면 스킴을 소문자로 고친 주소, 아니면 None."""
    if not isinstance(text, str) or not (_MIN_LEN <= len(text) <= URL_MAX):
        return None
    if any(not (0x21 <= ord(c) <= 0x7e) or c == "\\" for c in text):
        return None
    try:
        u = urlsplit(text)
        host, port = u.hostname, u.port
    except ValueError:
        return None
    if u.scheme != "https" or not host or "@" in u.netloc or port not in (None, 443):
        return None
    _, colon, port_text = u.netloc.rpartition(":")
    if colon and port_text != "443":                # 빈 포트(`host:`)와 `0443` 같은 표기를 막는다
        return None
    host = host.lower()
    if not _HOST_RE.match(host) or not _TLD_RE.match(host.rsplit(".", 1)[1]) or host == "localhost" or host.endswith(".localhost"):
        return None
    try:
        ipaddress.ip_address(host)
        return None
    except ValueError:
        pass
    return "https" + text[5:]


def valid_auth_url(text) -> bool:
    """`auth_url` 을 통과하는가(정규화한 값이 아니라 가부만 필요할 때)."""
    return auth_url(text) is not None


def has_auth_hint(url: str) -> bool:
    """경로·쿼리에 인증 단서가 있다(호스트 이름의 단서는 세지 않는다. 문서·도움말 주소와 구별한다)."""
    try:
        u = urlsplit(url)
    except ValueError:
        return False
    rest = (u.path + "?" + u.query).lower()
    return any(h in rest for h in _AUTH_HINTS)


def _strip_trailing(u: str) -> str:
    """끝의 문장 부호를 뗀다. 짝이 맞는 닫는 괄호는 주소의 일부로 남긴다(`https://x/a(b)`)."""
    while u and u[-1] in _TRAIL:
        opener = _PAIRS.get(u[-1])
        if opener is not None and u.count(opener) >= u.count(u[-1]):
            break
        u = u[:-1]
    return u


def find_auth_urls(line) -> list:
    """출력 한 줄에서 검증을 통과하는 모든 주소(나온 순서, 색 코드·끝 문장부호는 뗀다)."""
    if not isinstance(line, str):
        return []
    found = (auth_url(_strip_trailing(m.group(0))) for m in _URL_RE.finditer(_ANSI_RE.sub("", line)))
    return [u for u in found if u is not None]


def pick_auth_url(urls) -> str | None:
    """후보 가운데 인증 단서가 있는 첫 주소, 없으면 첫 주소."""
    for u in urls:
        if has_auth_hint(u):
            return u
    return urls[0] if urls else None


def find_auth_url(line) -> str | None:
    """출력 한 줄의 최선의 인증 주소(`pick_auth_url`). 없으면 None."""
    return pick_auth_url(find_auth_urls(line))
