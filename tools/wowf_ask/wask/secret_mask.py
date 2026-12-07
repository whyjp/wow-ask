"""비밀 값 가리기(파일 로그와 playground 트레이스가 함께 쓴다). 표준 라이브러리만.

한 줄(또는 `MASK_INPUT_MAX` 자 이하의 조각)에서 비밀 모양 값을 `***` 로 바꾼다. 정규식 일부는 `-`·`_` 가 이어진 아주 긴 입력에서 시간이 제곱으로 늘어나므로
호출하는 쪽이 입력 길이를 `MASK_INPUT_MAX` 안으로 자른다(`file_log` 는 줄을 자르고, `playground_trace` 는 조각으로 나눈다).
가리기 규칙은 이 모듈 하나에 둔다: `wask.file_log` 는 서비스 실행 경로가 import 하지 않는 셸 쪽 모듈이라 서비스 쪽(playground_trace)은 그것을 부르지 못한다.
"""
from __future__ import annotations

import re

# 로그 줄에서 화면에 보이기 전에 가리는 비밀 값. 보수적으로: 알려진 토큰 모양(`sk-`, GitHub, Slack, Google, JWT), `Bearer <토큰>`, 그리고 `Authorization`·`api_key`·`token`·`secret`·
# `password` 로 끝나는 이름(`ANTHROPIC_API_KEY`, `GITHUB_TOKEN`, `MY_SECRET` 처럼 앞 접두가 붙어도 된다) 바로 뒤의 `:`·`=` 다음 값만 가린다(일반 문장은 그대로 둔다).
MASK = "***"
MASK_INPUT_MAX = 1024           # 가리기 정규식에 넣는 한 줄의 최대 글자 수(아주 긴 줄에서 시간이 길어지지 않게 한다. 보이는 부분은 160자다)
_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9_/\\.])sk-[A-Za-z0-9_-]{16,}"            # 경로 조각(`C:/…/sk-learn-…`)의 `sk-` 는 토큰이 아니다
    r"|\b(?:(?:gh[pousr]|github_pat)_[A-Za-z0-9_]{16,}|xox[abprs]-[A-Za-z0-9-]{10,}|AIza[0-9A-Za-z_-]{30,}"
    r"|eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]*)")
_BEARER_RE = re.compile(r"\b(Bearer)\s+(?:(?=[\w.~+/=-]*\d)[\w.~+/=-]{6,}|[\w.~+/=-]{20,})", re.IGNORECASE)
_KV_RE = re.compile(
    r"""(?<![A-Za-z0-9])(?P<key>[A-Za-z0-9_-]*(?:authorization|api[_-]?key|access[_-]?token|auth[_-]?token|refresh[_-]?token|oauth[_-]?token|client[_-]?secret|token|secret|passwd|password)(?:\\?["'])?)"""
    r"""(?P<sep>\s*[:=]\s*)"""
    # 값: (1) 따옴표 값 `"…"`·`'…'`(안의 `\"` 는 건너뜀. 구분 단위가 하나뿐이라 역추적이 늘지 않는다), (2) 따옴표 자체가 이스케이프된 `\"…\"`(JSON 안의 JSON),
    # (3) 따옴표 없는 값(앞의 `Basic`·`Bearer` 같은 접두는 따로 잡는다)
    r"""(?:(?P<q>"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')"""
    r"""|(?P<eq>\\["'])(?P<ev>(?:(?!(?P=eq)).)*?)(?P=eq)"""
    r"""|(?:\\?["'])?(?P<scheme>(?:Bearer|Basic|Digest|Token)\s+)?(?P<val>[^\s"',;&)\]}]{4,}))""", re.IGNORECASE)
_PLAIN_WORD_RE = re.compile(r"[a-z_]+")         # 소문자와 `_` 뿐인 낱말만 문장으로 본다(대소문자가 섞인 base64 모양은 값이다)
PLAIN_WORD_MAX_TOKEN = 23                       # 이름이 `…token` 이면 `invalid_grant`·`authorization_pending` 같은 OAuth 오류 낱말이 길다
PLAIN_WORD_MAX_OTHER = 11                       # 그 밖의 이름(authorization, api_key, secret, password)은 짧은 낱말(`incorrect`, `failed`)만
_NOT_A_VALUE = {"none", "null", "true", "false", "undefined"}      # 4자 미만인 `nil` 은 값 최소 길이(4자)에 걸리지 않아 목록에 없다


def _mask_kv(m: "re.Match") -> str:
    """이름 뒤의 값을 가린다(이름과 구분 문자는 그대로 둔다).
    - 따옴표로 시작하는 값은 짝 따옴표까지를 한 값으로 가린다(`password="my pass phrase"`, 안의 `\\"` 는 건너뛴다). 이스케이프된 따옴표 `\\"…\\"` 도 한 값이다.
      빈 따옴표는 그대로 둔다. 따옴표 값은 낱말이어도 가린다.
    - 따옴표 없는 값은 `:` 나 앞뒤 공백이 있는 `=`(`token = invalid`)일 때 소문자·`_` 낱말(`expired`, `invalid_grant`)을 문장으로 보고 그대로 둔다.
      길이 한도는 이름이 `token` 으로 끝나면 23자, 그 밖에는 11자다. `Basic`·`Bearer` 접두가 있던 값, 대소문자가 섞인 값, 붙여 쓴 `=`(`password=hunter`)는 낱말이어도 가린다.
      `None`·`null` 같은 값 아닌 것은 그대로 둔다.
    - 한글 낱말, 숫자로 시작하는 값(`1234 exceeded`)은 보존 대상이 아니다: 가리는 것이 의도다."""
    key, sep = m.group("key"), m.group("sep")
    if m.group("q"):
        q = m.group("q")
        return m.group(0) if len(q) <= 2 else f"{key}{sep}{q[0]}{MASK}{q[0]}"
    if m.group("eq"):
        eq = m.group("eq")
        return m.group(0) if not m.group("ev").strip() else f"{key}{sep}{eq}{MASK}{eq}"
    val = m.group("val")
    if val.lower() in _NOT_A_VALUE:
        return m.group(0)
    prose = (":" in sep or re.fullmatch(r"\s+=\s+", sep) is not None) and not m.group("scheme")
    limit = PLAIN_WORD_MAX_TOKEN if key.rstrip("\\\"'").lower().endswith("token") else PLAIN_WORD_MAX_OTHER
    if prose and len(val) <= limit and _PLAIN_WORD_RE.fullmatch(val):
        return m.group(0)
    return key + sep + MASK


def mask_secrets(text: str) -> str:
    """로그 한 줄에서 비밀 값(`sk-…` 토큰, `Bearer <토큰>`, `Authorization`·`api_key`·`token`·`secret`·`password` 로 끝나는 이름 뒤의 값)을 `***` 로 가린다."""
    text = _KV_RE.sub(_mask_kv, text)
    text = _BEARER_RE.sub(lambda m: m.group(1) + " " + MASK, text)
    return _TOKEN_RE.sub(MASK, text)
