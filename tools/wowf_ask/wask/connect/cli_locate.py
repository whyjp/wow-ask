"""CLI 실행 파일 찾기와 버전(docs/36e 4.1): 사용자 지정 경로 → shutil.which → 알려진 설치 위치, `--version` 파싱, 최소 버전과 시험한 최고 버전(A-33).

- 사용자 지정 경로(`custom`)는 지정했으면 **가장 먼저** 쓰고, 지정했는데 쓸 수 없으면 다른 곳을 뒤지지 않고 설치 안 됨으로 본다
  (문서의 "마지막" 순서는 PATH 의 다른 CLI 가 지정한 경로를 가리는 문제가 있다. 36e 10절 A-41). 값은 경로 문자열이거나
  argv 앞부분 목록(시험이 `[python, 가짜 CLI, --scenario, 이름]` 을 가리킨다)이다.
- 버전: 최소 미만은 `version_unsupported`(실행 전 차단), 시험한 최고 초과는 경고만(`above_tested`)이고 실행한다. 저장하는 값은 숫자와 점뿐이다.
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
    source: str         # "custom" | "path" | "known"


@dataclass(frozen=True)
class Inspect:
    state: str                  # "ok" | "not_installed" | "version_unsupported" | "unknown"(--version 을 읽지 못함)
    located: Located | None = None
    version: str | None = None  # 숫자와 점
    above_tested: bool = False


class CliLocator:
    def __init__(self, spec: CliSpec = CLAUDE, *, environ=None, custom=None, which=shutil.which, is_file=os.path.isfile):
        self.spec = spec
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
        for name in self.spec.exe_names:
            hit = self._which(name, path=path)
            if hit:
                return Located((str(hit),), "path")
        for d in known_dirs(self.spec, self.environ):
            for name in self.spec.exe_names:
                for ext in (".exe", ".cmd", ""):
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
