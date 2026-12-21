"""파일 로그와 창 없는 프로세스의 표준 입출력 대체(docs/36c 10절 "표준 입출력과 로그"). 표준 라이브러리만.

창 없는 시작 파일(`waskw`, 콘솔이 없는 `pythonw`)로 뜬 프로세스는 `sys.stdout`·`sys.stderr`·`sys.stdin` 이 모두 `None` 이다 `[관찰 P4-0]`.
그대로 두면 `print()` 는 조용히 사라지고 `sys.stdout.write`·`flush` 는 `AttributeError` 로 끝난다. 진입 직후 `ensure_stdio` 로
로그 파일(`<앱 폴더>/logs/…`, UTF-8, 한 줄씩 기록)을 끼워 넣어 이후의 출력과 예외가 파일에 남게 한다.

로그는 프로세스의 역할마다 한 파일이다(`wask_paths.Paths.tray_log` 등, docs/36c 10.3). 같은 파일에 쓰는 프로세스가 겹칠 수 있으므로(둘째 창, 둘째 트레이, 서비스 시작 표시줄)
파일은 **추가 전용**으로 연다(`open_log`): Windows 의 내장 `open(경로, "a")` 는 여러 프로세스가 동시에 쓰면 줄이 덮여 사라진다 `[관찰]`.
"""
from __future__ import annotations

import contextlib
import functools
import os
import re
import sys
import threading
import time
from pathlib import Path

import wask.wask_paths as wask_paths

MAX_BYTES = 1_000_000          # 이 크기를 넘은 로그는 열 때 `<이름>.1` 로 넘기고 새로 시작한다(한 세대만 둔다)


def rotate(path: Path, max_bytes: int = MAX_BYTES) -> None:
    """`path` 가 `max_bytes` 보다 크면 `<이름>.1` 로 바꾼다(이전 세대는 덮어쓴다). 실패해도 조용히 넘어간다(로그가 시작을 막지 않는다).
    다른 프로세스가 그 파일을 열어 두었으면(Windows 는 삭제 공유 불허, POSIX 는 공유 잠금) 건너뛴다: 쓰는 중인 파일을 `.1` 로 빼앗지 않는다."""
    try:
        if not path.is_file():
            return
        if sys.platform == "win32":
            if path.stat().st_size > max_bytes:
                os.replace(path, path.with_name(path.name + ".1"))
        else:
            import fcntl
            with open(path, "rb") as fh:
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                stat = os.fstat(fh.fileno())
                # 다른 실행이 먼저 순환했다면 열린 파일과 현재 경로가 다르다.
                if stat.st_size > max_bytes and os.path.samestat(stat, path.stat()):
                    os.replace(path, path.with_name(path.name + ".1"))
    except OSError:
        pass


def _open_append_only(path: Path):
    """Windows: 쓰기 권한 없이 `FILE_APPEND_DATA` 로만 연 핸들을 텍스트 파일로 감싼다. 이 핸들로 쓰면 커널이 끝에 붙이므로 여러 프로세스(자식이 상속한 핸들 포함)가
    같은 파일에 써도 줄이 덮이지 않는다. 공유는 읽기·쓰기 허용, 삭제 불허(그래서 쓰는 중인 파일은 순환이 건너뛴다)."""
    import ctypes
    import msvcrt
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateFileW.restype = wintypes.HANDLE
    k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    file_append_data, synchronize, read_attributes = 0x4, 0x100000, 0x80
    share_read_write, open_always, attribute_normal = 0x1 | 0x2, 4, 0x80
    h = k32.CreateFileW(str(path), file_append_data | synchronize | read_attributes, share_read_write, None, open_always, attribute_normal, None)
    if h is None or h == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        fd = msvcrt.open_osfhandle(h, os.O_APPEND | os.O_WRONLY)
    except OSError:
        k32.CloseHandle(h)
        raise
    try:
        return os.fdopen(fd, "a", encoding="utf-8", errors="replace", buffering=1)
    except BaseException:
        os.close(fd)
        raise


def open_log(path: Path, *, max_bytes: int = MAX_BYTES):
    """로그 파일을 이어쓰기로 연다(UTF-8, 못 쓰는 글자는 바꿔 쓴다, 줄마다 비운다). 폴더가 없으면 만든다. 열기 전에 `rotate` 한다.
    Windows 에서는 추가 전용 핸들로 연다(`_open_append_only`). 그 밖의 OS 나 `ctypes` 를 쓸 수 없으면 내장 `open(경로, "a")` 다."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    rotate(path, max_bytes)
    if sys.platform == "win32":
        try:
            return _open_append_only(path)
        except (ImportError, AttributeError):
            pass
        return open(path, "a", encoding="utf-8", errors="replace", buffering=1)
    # POSIX 에서는 열린 파일도 이름을 바꿀 수 있다. 닫을 때까지 공유 잠금을 쥔다.
    import fcntl
    while True:
        fh = open(path, "a", encoding="utf-8", errors="replace", buffering=1)
        try:
            fcntl.flock(fh.fileno(), fcntl.LOCK_SH)
            if os.path.samestat(os.fstat(fh.fileno()), path.stat()):
                return fh
        except FileNotFoundError:
            pass
        except BaseException:
            fh.close()
            raise
        # 열린 직후 순환된 옛 파일이면 현재 경로를 다시 연다.
        fh.close()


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


_HOME_VARS = wask_paths.PROFILE_ENV_VARS      # 사용자 이름이 든 경로의 접두(길이 순으로 겹치는 것은 긴 쪽이 먼저)


@functools.lru_cache(maxsize=8)
def _home_regex(items: "tuple[tuple[str, str], ...]"):
    """`((접두, 이름), …)` 에서 `접두` 로 시작하는 경로 조각을 찾는 정규식. `\\` 와 `/` 는 같은 것으로 보고(여러 개도), 대소문자는 가리지 않으며, 접두 뒤가 낱말 문자면 다른 이름이다."""
    alts = []
    for prefix, name in sorted(items, key=lambda t: -len(t[0])):
        alts.append("(?P<n%d>%s)" % (len(alts), r"[\\/]+".join(re.escape(part) for part in re.split(r"[\\/]+", prefix))))
    return re.compile("(?:" + "|".join(alts) + r")(?![\w-])", re.IGNORECASE), [name for _p, name in sorted(items, key=lambda t: -len(t[0]))]


def redact_home(text: str, environ: "dict | None" = None) -> str:
    """사용자 프로필 아래 폴더의 접두(환경 변수 `LOCALAPPDATA`·`APPDATA`·`USERPROFILE`·`HOMEPATH`(드라이브 없는 `\\Users\\<이름>`)의 값)를 `%LOCALAPPDATA%` 같은 이름으로 바꾼다. 사용자 이름이 로그에 남지 않게 한다.
    값이 없거나 너무 짧거나(드라이브 루트 등) 하면 건드리지 않는다. 경로 밖에 나오는 사용자 이름은 알아보지 못한다."""
    env = os.environ if environ is None else environ
    items = []
    for name in _HOME_VARS:
        v = str(env.get(name) or "").strip().rstrip("\\/")
        if len(v) >= 6 and not re.fullmatch(r"[A-Za-z]:", v):
            items.append((v, name))
    if not items or not text:
        return text
    rx, names = _home_regex(tuple(items))
    return rx.sub(lambda m: "%" + names[int(m.lastgroup[1:])] + "%", text)


def scrub(text: str) -> str:
    """로그에 들어가기 전의 한 곳: 프로필 폴더 접두를 이름으로 바꾸고(`redact_home`) 비밀 모양 값을 가린다(`mask_secrets`)."""
    return mask_secrets(redact_home(text))


_OWNED: list = []              # `ensure_stdio` 가 끼운 로그 핸들(`redirect_stdio` 가 다른 로그로 옮길 수 있게 기억한다)
_OWNED_PATH: list = []         # 그 핸들이 가리키는 파일 경로(오류 상자가 지금 쓰는 로그를 가리키게 한다)


def current_log_path() -> "Path | None":
    """`ensure_stdio`·`redirect_stdio` 가 끼운 로그의 지금 경로. 우리가 끼운 것이 없으면(콘솔 실행) None."""
    return _OWNED_PATH[0] if _OWNED_PATH and _OWNED else None


def thread_excepthook(args) -> None:
    """`threading.excepthook` 대용: 스레드의 처리하지 못한 예외 추적을 `scrub` 를 거쳐 `sys.stderr` 로 쓴다(기본 훅은 가리지 않고 쓴다). `SystemExit` 는 기본 훅처럼 조용히 둔다."""
    if args.exc_type is SystemExit or sys.stderr is None:
        return
    import traceback
    name = getattr(args.thread, "name", None) or "?"
    text = "".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback))
    try:
        sys.stderr.write(scrub(f"Exception in thread {name}:\n{text}"))
        sys.stderr.flush()
    except (OSError, ValueError):
        pass


def install_thread_excepthook() -> None:
    """창 없는 프로세스의 진입(`main_gui`)이 부른다: 스레드 예외 추적도 로그에 쓰기 전에 가린다."""
    threading.excepthook = thread_excepthook


def redirect_stdio(log_path: Path) -> bool:
    """`ensure_stdio` 가 끼운 로그(창 없는 실행)를 `log_path` 로 옮긴다: 표준 출력·오류가 그 로그일 때만 바꾸고 이전 핸들은 닫는다.
    콘솔 실행처럼 우리가 끼운 것이 아니면 아무것도 하지 않고 False. 열 수 없으면 옮기지 않고 False(이전 로그에 계속 쓴다)."""
    old = _OWNED[0] if _OWNED else None
    if old is None or (sys.stdout is not old and sys.stderr is not old):
        return False
    try:
        new = open_log(log_path)
    except OSError:
        return False
    if sys.stdout is old:
        sys.stdout = new
    if sys.stderr is old:
        sys.stderr = new
    _OWNED[:] = [new]
    _OWNED_PATH[:] = [Path(log_path)]
    try:
        old.close()
    except (OSError, ValueError):
        pass
    return True


def ensure_stdio(log_path: Path) -> "list[str]":
    """표준 입출력이 `None` 이면 대체한다: `stdout`·`stderr` 는 `log_path`(둘이 같은 파일), `stdin` 은 빈 입력(`os.devnull`).
    바꾼 스트림 이름 목록을 돌려준다(없으면 빈 목록, 콘솔이 있는 실행은 아무것도 건드리지 않는다).
    파일을 열 수 없으면 `os.devnull` 로 대신해 `print` 가 죽지 않게 한다."""
    changed: list = []
    out = None
    if sys.stdout is None or sys.stderr is None:
        try:
            out = open_log(log_path)
            _OWNED[:] = [out]
            _OWNED_PATH[:] = [Path(log_path)]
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
        out.write(stamp(scrub(f"[wask-app] {msg}")) + "\n")
        out.flush()
    except (OSError, ValueError):
        pass


# ---------------------------------------------------------------- 콘솔 출력을 파일로도 남기기(`wask install`)
_CTRL_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


class _TeeStream:
    """콘솔 스트림에 그대로 쓰고, 같은 글을 줄 단위로 `emit` 에도 넘긴다. 나머지 속성(`encoding`, `isatty`, `fileno`, `reconfigure` …)은 원래 스트림이 답한다."""

    def __init__(self, base, emit):
        self._base, self._emit, self._buf = base, emit, ""

    def write(self, s):
        n = self._base.write(s) if self._base is not None else len(s)
        if isinstance(s, str):
            self._buf += s
            while "\n" in self._buf:
                line, self._buf = self._buf.split("\n", 1)
                self._emit(line)
        return len(s) if n is None else n

    def flush(self):
        if self._base is not None:
            self._base.flush()

    def finish(self):
        if self._buf:
            line, self._buf = self._buf, ""
            self._emit(line)

    def __getattr__(self, name):
        if self._base is None:
            raise AttributeError(name)
        return getattr(self._base, name)


@contextlib.contextmanager
def tee_stdio(log_path: Path, title: str, *, when=None):
    """블록 동안 `sys.stdout`·`sys.stderr` 에 쓰는 글을 콘솔과 `log_path` 에 함께 남긴다(`wask install` 의 `install.log`).
    파일의 줄은 `stamp` 를 붙이고 ANSI·제어 문자를 지우고 `scrub` 를 거친다(프로필 폴더 경로와 비밀 모양 값). 빈 줄은 적지 않는다.
    `input` 의 프롬프트는 콘솔 실행이면 기록되지 않고(C 수준 출력), 입력한 답은 기록하지 않는다.
    `when` 이 있으면(인자 없는 함수) 그것이 참이 될 때까지 줄을 메모리에 모아 두었다가 참이 되는 순간 파일을 열어 한꺼번에 쓰고 이어서 쓴다. 끝까지 참이 되지 않으면
    파일을 만들지 않는다(아무것도 쓰지 않고 멈추는 설치가 로그 폴더를 만들지 않게 한다).
    `yield` 하는 `note(문장)` 으로 표지 줄을 더 남긴다. 파일을 열 수 없으면(또는 쓰다 실패하면) 기록 없이 블록만 실행한다. 블록이 예외로 끝나면 그 종류만 적고 예외는 그대로 올린다."""
    lock = threading.RLock()
    state = {"sink": None, "dead": False, "pending": []}

    def drain() -> None:
        """파일이 열려 있으면 모아 둔 줄을 쓴다. `when` 이 아직 거짓이면 모아 둔 채 둔다."""
        if state["dead"]:
            state["pending"].clear()
            return
        if state["sink"] is None:
            if when is not None and not when():
                return
            try:
                state["sink"] = open_log(log_path)
            except OSError:
                state["dead"] = True
                state["pending"].clear()
                return
        pending, state["pending"] = state["pending"], []
        try:
            for ln in pending:
                state["sink"].write(ln)
        except (OSError, ValueError):
            state["dead"] = True
        pending.clear()

    def emit(text: str) -> None:
        line = _CTRL_RE.sub(" ", _ANSI_RE.sub("", text)).strip()
        if not line:
            return
        with lock:
            if state["dead"]:
                return
            state["pending"].append(stamp(scrub(line)) + chr(10))
            drain()

    saved = sys.stdout, sys.stderr
    tees = _TeeStream(saved[0], emit), _TeeStream(saved[1], emit)
    emit(f"--- {title} 시작 ---")
    sys.stdout, sys.stderr = tees
    try:
        yield emit
    except BaseException as ex:
        emit(f"--- {title} 예외로 끝남({type(ex).__name__}) ---")
        raise
    finally:
        sys.stdout, sys.stderr = saved
        for t in tees:
            t.finish()
        with lock:
            drain()
        if state["sink"] is not None:
            try:
                state["sink"].close()
            except (OSError, ValueError):
                pass
