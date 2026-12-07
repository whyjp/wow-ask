"""파일 로그와 창 없는 프로세스의 표준 입출력 대체(docs/36c 10절 "표준 입출력과 로그"). 표준 라이브러리만.

창 없는 시작 파일(`waskw`, 콘솔이 없는 `pythonw`)로 뜬 프로세스는 `sys.stdout`·`sys.stderr`·`sys.stdin` 이 모두 `None` 이다 `[관찰 P4-0]`.
그대로 두면 `print()` 는 조용히 사라지고 `sys.stdout.write`·`flush` 는 `AttributeError` 로 끝난다. 진입 직후 `ensure_stdio` 로
로그 파일(`<앱 폴더>/logs/…`, UTF-8, 한 줄씩 기록)을 끼워 넣어 이후의 출력과 예외가 파일에 남게 한다.
"""
from __future__ import annotations

import os
import re
import sys
import time
from pathlib import Path

MAX_BYTES = 2_000_000          # 이 크기를 넘은 로그는 열 때 `<이름>.1` 로 넘기고 새로 시작한다(한 세대만 둔다)


def rotate(path: Path, max_bytes: int = MAX_BYTES) -> None:
    """`path` 가 `max_bytes` 보다 크면 `<이름>.1` 로 바꾼다(이전 세대는 덮어쓴다). 실패해도 조용히 넘어간다(로그가 시작을 막지 않는다)."""
    try:
        if path.is_file() and path.stat().st_size > max_bytes:
            os.replace(path, path.with_name(path.name + ".1"))
    except OSError:
        pass


def open_log(path: Path, *, max_bytes: int = MAX_BYTES):
    """로그 파일을 이어쓰기로 연다(UTF-8, 못 쓰는 글자는 바꿔 쓴다, 줄마다 비운다). 폴더가 없으면 만든다."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    rotate(path, max_bytes)
    return open(path, "a", encoding="utf-8", errors="replace", buffering=1)


def stamp(msg: str, now: "float | None" = None) -> str:
    """`2026-12-07 09:30:12 msg` 모양의 한 줄."""
    t = time.localtime(time.time() if now is None else now)
    return f"{time.strftime('%Y-%m-%d %H:%M:%S', t)} {msg}"


TAIL_BYTES = 8192              # `meaningful_tail` 이 파일 끝에서 읽는 크기
LINE_MAX = 160                 # 보여 주는 로그 한 줄의 최대 글자 수

# 터미널 제어 시퀀스. 제어 문자를 공백으로 바꾸기 전에 지운다(안 지우면 `[31m` 꼬리가 글자로 남는다). ESC 나 C1 제어 문자가 앞에 있는 것만 지우고
# 일반 글자 `[31m`, `[ok]` 는 건드리지 않는다.
#   CSI    `ESC [` 매개 문자 0x30-0x3F 전체(`:`·`<`·`=`·`>`·`?` 포함) + 중간 문자 + 끝 글자, 8비트 CSI(U+009B)도 같다
#   OSC    `ESC ]` … BEL 또는 `ESC 역슬래시`. 끝이 없으면 다음 ESC 앞이나 줄 끝까지(8비트 OSC U+009D 도 같다)
#   그 밖의 ESC 시퀀스  `ESC ( B`, `ESC 7`, `ESC c` 처럼 중간 문자(0x20-0x2F)가 0개 이상 붙고 끝 글자 하나
_ANSI_RE = re.compile(
    r"\x1b\[[0-?]*[ -/]*[@-~]|\x9b[0-?]*[ -/]*[@-~]"
    r"|\x1b\[[0-?]*[ -/]*$"                                   # 끝이 잘린 CSI(`ESC[31` 로 줄이 끝남)도 꼬리 없이 지운다
    r"|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)?|\x9d[^\x07\x1b\x9c]*(?:\x07|\x1b\\|\x9c)?"
    r"|\x1b[ -/]*[0-~]")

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


def meaningful_tail(path: Path, n: int = 2, *, after: "str | None" = None, line_max: int = LINE_MAX) -> "list[str]":
    """로그 파일의 마지막 의미 있는 줄 최대 `n` 개(오래된 줄부터). 사용자에게 실패 원인을 보이는 용도라 짧게 줄인다.
    - 빈 줄, 구분선(`--- … ---`), 예외 추적의 뼈대(`Traceback …`, 들여쓴 줄, `^^^` 표시)는 건너뛴다. 예외 추적의 마지막 줄(`ValueError: …`)은 들여쓰지 않으므로 남는다.
    - `after` 가 있으면 파일에서 그 문구가 든 마지막 줄 **뒤**만 본다(이전 실행의 낡은 줄을 보이지 않는다). 문구가 없으면 끝 부분 전체를 본다.
    - 보이기 직전에 한 곳에서 ESC 시퀀스를 지우고(`_ANSI_RE`), 제어 문자를 공백으로 바꾸고, 비밀 값을 가리고(`mask_secrets`), `line_max` 글자로 자른다(`…` 표시).
      가리기를 자르기 앞에 두어 160자에서 잘린 토큰의 앞부분이 남지 않게 한다. 못 읽거나 없으면 빈 목록이다."""
    try:
        with open(path, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            size = fh.tell()
            fh.seek(max(0, size - TAIL_BYTES))
            raw = fh.read()
    except OSError:
        return []
    lines = raw.decode("utf-8", errors="replace").splitlines()
    if size > TAIL_BYTES and lines:
        lines = lines[1:]                                   # 잘린 첫 줄은 버린다
    if after:
        for i in range(len(lines) - 1, -1, -1):
            if after in lines[i]:
                lines = lines[i + 1:]
                break
    keep: list = []
    for ln in lines:
        s = "".join(" " if ord(c) < 32 or ord(c) == 127 else c for c in _ANSI_RE.sub("", ln)).strip()
        if not s or s.startswith("Traceback (most recent call last)") or set(s) <= set("^~ "):
            continue
        if ln[:1] in (" ", "\t") or (s.startswith("---") and s.endswith("---")):
            continue
        s = mask_secrets(s[:MASK_INPUT_MAX])
        keep.append(s if len(s) <= line_max else s[:line_max - 1] + "…")
    return keep[-n:] if n > 0 else []


def ensure_stdio(log_path: Path) -> "list[str]":
    """표준 입출력이 `None` 이면 대체한다: `stdout`·`stderr` 는 `log_path`(둘이 같은 파일), `stdin` 은 빈 입력(`os.devnull`).
    바꾼 스트림 이름 목록을 돌려준다(없으면 빈 목록, 콘솔이 있는 실행은 아무것도 건드리지 않는다).
    파일을 열 수 없으면 `os.devnull` 로 대신해 `print` 가 죽지 않게 한다."""
    changed: list = []
    out = None
    if sys.stdout is None or sys.stderr is None:
        try:
            out = open_log(log_path)
        except OSError:
            out = open(os.devnull, "w", encoding="utf-8")
        if sys.stdout is None:
            sys.stdout = out
            changed.append("stdout")
        if sys.stderr is None:
            sys.stderr = out
            changed.append("stderr")
    if sys.stdin is None:
        sys.stdin = open(os.devnull, "r", encoding="utf-8")
        changed.append("stdin")
    return changed


def say(msg: str) -> None:
    """앱 셸의 진행 줄. 표준 출력(콘솔이면 화면, 창 없는 실행이면 `ensure_stdio` 가 끼운 로그 파일)에 쓴다. 쓸 곳이 없으면 버린다."""
    out = sys.stdout
    if out is None:
        return
    try:
        out.write(stamp(f"[wask-app] {msg}") + "\n")
        out.flush()
    except (OSError, ValueError):
        pass
