"""CLI 실행 파일 찾기와 버전(docs/36e 4.1): 사용자 지정 경로 → shutil.which → 알려진 설치 위치, `--version` 파싱, 최소 버전과 시험한 최고 버전(A-33).

- 사용자 지정 경로(`custom`)는 지정했으면 **가장 먼저** 쓰고, 지정했는데 쓸 수 없으면 다른 곳을 뒤지지 않고 설치 안 됨으로 본다
  (문서의 "마지막" 순서는 PATH 의 다른 CLI 가 지정한 경로를 가리는 문제가 있다. 36e 10절 A-41). 값은 경로 문자열이거나
  argv 앞부분 목록(시험이 `[python, 가짜 CLI, --scenario, 이름]` 을 가리킨다)이다.
- 버전: 최소 미만은 `version_unsupported`(실행 전 차단), 시험한 최고 초과는 경고만(`above_tested`)이고 실행한다. 저장하는 값은 숫자와 점뿐이다.
- 받은 공식 claude(`claude_fetch`, docs/36g 5.3)는 사용자 설치본 다음이다: PATH·알려진 위치의 `.exe` → 받은 것(`fetched`) → 래퍼.
  사용자가 직접 설치한 claude 가 늘 먼저이고, 래퍼(.cmd)만 있는 PC 도 받은 `.exe` 로 질의할 수 있다.
- 질의 경로는 `.exe` 만 실행한다(`Located.query_ok`). npm 설치의 `claude.cmd`·`.bat`·확장자 없는 이름은 cmd.exe 를 거치므로 프롬프트의 `&` 가
  명령이 되고 줄바꿈에서 잘리며 8191자를 넘으면 실패한다. 그래서 찾기는 `.exe` 를 먼저 찾고(PATH → 알려진 위치), 없을 때만 래퍼를 찾아
  "지원하지 않는 설치"로 돌려준다(상태·터미널은 인자가 상수라 쓸 수 있고, 질의만 spawn 이 거부한다).
- 이 모듈은 프로세스를 직접 만들지 않는다. 버전 확인은 호출자가 준 `probe(args) -> Probe` 로 한다(spawn.ChildSpawner.probe).
"""
from __future__ import annotations

import os
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

VERSION_RE = re.compile(r"(?<![\d.])(\d{1,4})\.(\d{1,4})\.(\d{1,4})(?![\d.])")


@dataclass(frozen=True)
class CliSpec:
    name: str                   # "claude". popen 의 argv[0] 이 이 이름이면 찾은 경로로 바꾼다
    exe_names: tuple            # shutil.which 에 줄 이름
    min_version: tuple          # 이 미만이면 차단
    tested_max: tuple           # 이 초과이면 경고만(CLI 가 스스로 갱신되므로 위쪽을 막으면 사용자가 계속 막힌다)


VENDOR_NAMES = frozenset({"claude", "codex", "agy", "gemini"})
UNSUPPORTED_INSTALL = "cli_unsupported_install"     # 질의 경로가 쓸 수 없는 설치(.cmd·.bat·확장자 없음)
_WRAPPER_EXTS = (".exe", ".cmd", ".bat", ".com", ".ps1")
_SHORT_NAME = re.compile(r"~\d+$")
LAUNCHERS = frozenset({"cmd", "wt", "powershell", "pwsh", "start", "bash", "sh", "env", "wsl"})   # 다른 프로그램을 인자로 실행하는 프로그램
INTERPRETERS = frozenset({"node", "nodejs", "npx", "bun", "deno"})                                 # 스크립트 경로로 CLI 를 실행하는 런타임


def exe_stem(token) -> str:
    """경로나 이름의 파일 이름 부분(소문자, 실행 확장자 제외). `C:\\x\\Claude.EXE` → `claude`."""
    base = re.split(r"[\\/]", str(token).strip().strip('"').strip("'"))[-1].lower()
    for ext in _WRAPPER_EXTS:
        if base.endswith(ext):
            base = base[: -len(ext)]
            break
    return _SHORT_NAME.sub("", base)        # `claude~1` 같은 8.3 짧은 이름은 원래 이름으로 본다


def vendor_of(token) -> str | None:
    """파일 이름이 벤더 CLI(claude·codex·agy·gemini)이면 그 이름."""
    s = exe_stem(token)
    return s if s in VENDOR_NAMES else None


def vendor_via_launcher(argv) -> str | None:
    """목록 명령이 실행 도우미(cmd·wt·powershell…) 뒤에 벤더 CLI 를 싣거나, 런타임(node…)으로 벤더 CLI 스크립트(`…/claude-code/cli.js` 처럼
    경로 조각이 벤더 이름으로 시작)를 실행하면 그 이름. 맨 앞 파일 이름이 벤더인 경우는 `vendor_of` 가 본다."""
    toks = []
    for a in argv:
        try:
            toks.append(os.fsdecode(a))
        except TypeError:
            toks.append(str(a))
    if not toks:
        return None
    first = exe_stem(toks[0])
    if first in LAUNCHERS:
        for t in toks[1:]:
            v = vendor_in_command(t)
            if v:
                return v
    elif first in INTERPRETERS:
        for t in toks[1:]:
            for seg in re.split(r"[\\/]", t.strip('"')):
                low = _SHORT_NAME.sub("", seg.lower())
                for name in VENDOR_NAMES:
                    if low.startswith(name):
                        return name
    return None


def vendor_in_command(cmd) -> str | None:
    """한 줄 명령(문자열)에 벤더 CLI 파일 이름이 한 토큰으로라도 있으면 그 이름."""
    for tok in re.findall(r'"[^"]*"|\S+', str(cmd)):
        v = vendor_of(tok.strip('"'))
        if v:
            return v
    return None


# A-33: 최소는 `loginExpiresAt` 가 들어간 v2.1.318(36b 6.1), 시험한 최고는 이 값을 정할 때 이 PC 의 `claude --version`(2.1.337).
CLAUDE = CliSpec("claude", ("claude",), (2, 1, 318), (2, 1, 337))
SPECS = {"claude": CLAUDE}


def known_dirs(spec: CliSpec, environ=None) -> list:
    """알려진 설치 위치(36b 5절). Claude 네이티브 설치는 `%USERPROFILE%\\.local\\bin`, npm 전역은 `%APPDATA%\\npm`."""
    env = os.environ if environ is None else environ
    out = []
    if spec.name == "claude":
        home, appdata = env.get("USERPROFILE") or env.get("HOME"), env.get("APPDATA")
        if home:
            out.append(str(Path(home) / ".local" / "bin"))
        if appdata:
            out.append(str(Path(appdata) / "npm"))
    return out


def parse_version(text) -> tuple | None:
    """`2.1.337 (Claude Code)` → (2, 1, 337). 처음 나오는 세 자리 버전만 읽고 나머지는 버린다."""
    m = VERSION_RE.search(text if isinstance(text, str) else "")
    return tuple(int(x) for x in m.groups()) if m else None


def version_str(v) -> str | None:
    return ".".join(str(x) for x in v) if v else None


@dataclass(frozen=True)
class Located:
    argv: tuple         # 실행 파일과 그 앞 인자(예: ("C:\\...\\claude.exe",))
    source: str         # "custom" | "path" | "known" | "fetched"

    @property
    def query_ok(self) -> bool:
        """질의 경로가 이 실행 파일을 직접 실행해도 되는가: Windows 에서는 `.exe` 만(cmd.exe 를 거치는 래퍼는 안 된다)."""
        if os.name != "nt":
            return True
        return os.path.splitext(self.argv[0])[1].lower() == ".exe"


@dataclass(frozen=True)
class Inspect:
    state: str                  # "ok" | "not_installed" | "version_unsupported" | "unknown"(--version 을 읽지 못함)
    located: Located | None = None
    version: str | None = None  # 숫자와 점
    above_tested: bool = False

    @property
    def unsupported_install(self) -> bool:
        """찾았지만 질의 경로가 쓸 수 없는 설치(.cmd·.bat·확장자 없음)."""
        return self.located is not None and not self.located.query_ok


class CliLocator:
    def __init__(self, spec: CliSpec = CLAUDE, *, environ=None, custom=None, which=shutil.which, is_file=os.path.isfile, fetched=None):
        self.spec = spec
        self._fetched = fetched         # (environ) -> 받은 claude.exe 경로 | None. 없으면 받은 것을 찾지 않는다
        self.environ = os.environ if environ is None else environ
        self._custom = custom           # 값 또는 호출 가능(설정을 그때그때 읽을 때)
        self._which = which
        self._is_file = is_file

    def _custom_value(self):
        v = self._custom() if callable(self._custom) else self._custom
        if isinstance(v, str):
            return (v,) if v.strip() else None
        if isinstance(v, (list, tuple)) and v and all(isinstance(x, str) and x for x in v):
            return tuple(v)
        return None

    def find(self) -> Located | None:
        custom = self._custom_value()
        if custom is not None:
            return Located(custom, "custom") if self._is_file(custom[0]) else None
        path = self.environ.get("PATH")
        if path is None:
            path = self.environ.get("Path")
        if path is None:
            path = ""       # 주입한 환경에 PATH 가 없으면 찾지 않는다(shutil.which 의 None 은 이 프로세스의 PATH 를 뒤져 실제 CLI 를 찾는다)
        dirs = known_dirs(self.spec, self.environ)
        for name in self.spec.exe_names:                        # 1) .exe: PATH → 알려진 위치
            hit = self._which(name + ".exe", path=path)
            if hit:
                return Located((str(hit),), "path")
        for d in dirs:
            for name in self.spec.exe_names:
                p = os.path.join(d, name + ".exe")
                if self._is_file(p):
                    return Located((p,), "known")
        got = self._fetched(self.environ) if self._fetched is not None else None
        if got:                                                 # 2) 받은 공식 claude(사용자 설치본 .exe 가 없을 때)
            return Located((str(got),), "fetched")
        for name in self.spec.exe_names:                        # 3) .exe 가 없을 때만 래퍼(.cmd·.bat·확장자 없음): 상태·터미널용, 질의는 거부된다
            hit = self._which(name, path=path)
            if hit:
                return Located((str(hit),), "path")
        for d in dirs:
            for name in self.spec.exe_names:
                for ext in (".cmd", ".bat", ""):
                    p = os.path.join(d, name + ext)
                    if self._is_file(p):
                        return Located((p,), "known")
        return None

    def inspect(self, probe) -> Inspect:
        """찾고(`find`), `--version` 으로 최소 버전을 본다. probe(args: tuple) -> Probe(returncode, stdout, timed_out)."""
        loc = self.find()
        if loc is None:
            return Inspect("not_installed")
        pr = probe(loc, ("--version",))
        ver = parse_version(pr.stdout) if pr is not None and pr.returncode == 0 else None
        if ver is None:
            return Inspect("unknown", loc)
        vs = version_str(ver)
        if ver < self.spec.min_version:
            return Inspect("version_unsupported", loc, vs)
        return Inspect("ok", loc, vs, above_tested=ver > self.spec.tested_max)
