"""생성 래퍼(docs/36e 4.1): popen·runner 를 감싸 자식 환경을 적용하고 job 에 넣는다. runtime 은 `AuthContext.spawn.runner_kw()` 가 주는 `{"popen":…, "runner":…}` 를 claude_runner.ask 에 넘긴다.

- 질의 경로(`popen`, `runner`)가 바꾸는 것은 환경·실행 파일 경로·job 셋뿐이다. 실행기가 준 인자(cwd, stdout, stderr, text, encoding, timeout)는 그대로 전달한다.
  - `env=`: 실행기가 넘긴 env(`claude_env()` 가 더한 `MCP_TOOL_TIMEOUT` 포함)에서 인증 변수를 뺀다(child_env). 주지 않았으면 서비스 환경에서 뺀다.
  - `argv[0]` 이 CLI 이름(`claude`)과 정확히 같으면 locator 가 찾은 경로로 바꾼다(PATH 에 없는 설치 위치, 사용자 지정 경로, 시험의 가짜 CLI). 찾지 못하면
    `FileNotFoundError` 를 낸다(실행기가 `claude CLI not found` → `cli_missing` 으로 옮긴다). 이름만 남겨 운영체제의 PATH 탐색에 맡기지 않는다:
    CreateProcess 는 자식 `env` 가 아니라 이 프로세스의 PATH 로 찾으므로, 지정한 경로나 가짜 CLI 대신 실제 CLI 가 실행될 수 있다.
  - 프로세스는 `JobPopen` 으로 만든다(job 에 넣고, `kill()` 은 손자까지 끝낸다). `runner` 는 `subprocess.run` 과 같은 계약(CompletedProcess, TimeoutExpired)이다.
  - stdin·creationflags 는 건드리지 않는다(지금 동작 그대로).
- 상태·버전 확인(`probe`)은 창 없이(`CREATE_NO_WINDOW`), stdin 없이(`DEVNULL`), 시간 제한과 같은 환경으로 돈다. 출력은 호출자가 읽은 만큼만 돌려주고 어디에도 쓰지 않는다.
- `build_auth_context(...)`: runtime 이 인증 공급자에게 줄 `AuthContext` 를 한 번에 만든다(locate, spawn, terminal).
"""
from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from typing import Sequence

from wask.connect import child_env, cli_locate, jobobj, terminal
from wask.connect.status import AuthContext

PROBE_TIMEOUT_S = 10.0
PROBE_STDOUT_MAX = 64 * 1024


@dataclass(frozen=True)
class Probe:
    returncode: int | None      # None: 끝나지 않았거나 실행하지 못함
    stdout: str = ""
    timed_out: bool = False
    error: str | None = None    # 예외 종류 이름만("OSError" 등). 메시지는 남기지 않는다


class ChildSpawner:
    def __init__(self, locator: cli_locate.CliLocator | None = None, *, environ=None, popen_cls=jobobj.JobPopen):
        self.locator = locator
        self.environ = os.environ if environ is None else environ
        self._popen_cls = popen_cls

    @property
    def cli(self) -> str | None:
        return self.locator.spec.name if self.locator is not None else None

    # ---------- 질의 경로 ----------
    def _prepare(self, cmd, kw: dict):
        if isinstance(cmd, (list, tuple)) and cmd and self.locator is not None and cmd[0] == self.locator.spec.name:
            loc = self.locator.find()
            if loc is None:     # 운영체제의 PATH 탐색에 맡기지 않는다(자식 env 가 아니라 이 프로세스의 PATH 로 찾아 엉뚱한 CLI 를 실행할 수 있다)
                raise FileNotFoundError(self.locator.spec.name)
            cmd = [*loc.argv, *cmd[1:]]
        base = kw.get("env")
        kw["env"] = child_env.build(self.environ if base is None else base, cli=self.cli).env
        return cmd

    def popen(self, cmd, **kw):
        cmd = self._prepare(cmd, kw)
        return self._popen_cls(cmd, **kw)

    def run(self, cmd, *, input=None, capture_output=False, timeout=None, check=False, **kw):
        """`subprocess.run` 과 같은 계약(CompletedProcess, 시간 초과는 TimeoutExpired, check)."""
        if capture_output:
            kw.setdefault("stdout", subprocess.PIPE)
            kw.setdefault("stderr", subprocess.PIPE)
        if input is not None:
            kw["stdin"] = subprocess.PIPE
        with self.popen(cmd, **kw) as p:
            try:
                out, err = p.communicate(input, timeout=timeout)
            except subprocess.TimeoutExpired as e:
                p.kill()
                out, err = p.communicate()
                raise subprocess.TimeoutExpired(p.args, timeout, output=out, stderr=err) from e
            except BaseException:
                p.kill()
                raise
            rc = p.poll()
        if check and rc:
            raise subprocess.CalledProcessError(rc, p.args, output=out, stderr=err)
        return subprocess.CompletedProcess(p.args, rc, out, err)

    def runner_kw(self) -> dict:
        """claude_runner.ask 에 넘길 키워드."""
        return {"popen": self.popen, "runner": self.run}

    # ---------- 상태·버전 확인 ----------
    def probe(self, located: cli_locate.Located, args: Sequence[str], timeout: float | None = None) -> Probe:
        """`<찾은 실행 파일> args…` 를 한 번 돌려 종료 코드와 stdout 을 돌려준다."""
        timeout = PROBE_TIMEOUT_S if timeout is None else timeout
        argv = [*located.argv, *args]
        env = child_env.build(self.environ, cli=self.cli).env
        try:
            p = self._popen_cls(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env,
                                text=True, encoding="utf-8", errors="replace", creationflags=jobobj.CREATE_NO_WINDOW)
        except OSError:
            return Probe(None, error="OSError")
        with p:
            try:
                out, _ = p.communicate(timeout=timeout)
            except subprocess.TimeoutExpired:
                p.kill()
                try:
                    p.communicate(timeout=5)
                except Exception:
                    pass
                return Probe(None, timed_out=True)
            except Exception as e:
                p.kill()
                return Probe(None, error=type(e).__name__)
            return Probe(p.returncode, (out or "")[:PROBE_STDOUT_MAX])


def build_auth_context(paths=None, settings=None, clock=None, environ=None, *, locator=None, spawner=None,
                       terminal_fn=None) -> AuthContext:
    """runtime 이 인증 공급자에게 줄 컨텍스트. locate·spawn·terminal 을 채운다(시험은 인자로 가짜를 준다)."""
    import time
    env = os.environ if environ is None else environ

    def custom():
        doc = settings.snapshot() if settings is not None else {}
        cp = doc.get("cli_paths") if isinstance(doc, dict) else None
        v = cp.get("claude") if isinstance(cp, dict) else None
        return v if isinstance(v, str) else None       # 설정 파일의 경로는 문자열만(인자 목록은 시험이 생성자로만 준다)

    loc = locator or cli_locate.CliLocator(cli_locate.CLAUDE, environ=env, custom=custom)
    sp = spawner or ChildSpawner(loc, environ=env)
    term = terminal_fn or (lambda argv, display=None: terminal.open_terminal(argv, display, environ=env))
    return AuthContext(paths=paths, settings=settings, clock=clock or time.time, environ=env, locate=loc, spawn=sp, terminal=term)
