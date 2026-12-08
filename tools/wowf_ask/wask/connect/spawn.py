"""생성 래퍼(docs/36e 4.1): popen·runner 를 감싸 자식 환경을 적용하고 job 에 넣는다. runtime 은 `AuthContext.spawn.runner_kw()` 가 주는 `{"popen":…, "runner":…}` 를 claude_runner.ask 에 넘긴다.

- 질의 경로(`popen`, `runner`)가 바꾸는 것은 환경·실행 파일 경로·job 셋뿐이다. 실행기가 준 인자(cwd, stdout, stderr, text, encoding, timeout)는 그대로 전달한다.
  - `env=`: 실행기가 넘긴 env(`claude_env()` 가 더한 `MCP_TOOL_TIMEOUT` 포함)에서 인증 변수를 뺀다(child_env). 주지 않았으면 서비스 환경에서 뺀다.
  - `argv[0]` 이 CLI 이름(`claude`)과 정확히 같으면 locator 가 찾은 경로로 바꾼다(PATH 에 없는 설치 위치, 사용자 지정 경로, 시험의 가짜 CLI). 찾지 못하면
    `FileNotFoundError` 를 낸다(실행기가 `claude CLI not found` → `cli_missing` 으로 옮긴다). 이름만 남겨 운영체제의 PATH 탐색에 맡기지 않는다:
    CreateProcess 는 자식 `env` 가 아니라 이 프로세스의 PATH 로 찾으므로, 지정한 경로나 가짜 CLI 대신 실제 CLI 가 실행될 수 있다.
  - 거부(`SpawnRefused`, FileNotFoundError 하위): locator 없음·못 찾음(`cli_missing`), `.cmd`·`.bat`·확장자 없는 설치(`cli_unsupported_install`),
    벤더 이름의 다른 파일·문자열 명령, 명령줄 32,767자 이상(`cmdline_too_long`). 사유는 `take_refusal()` 이 같은 스레드에서 돌려준다.
  - 프로세스는 `JobPopen` 으로 만든다(job 에 넣고, `kill()` 은 손자까지 끝낸다). `runner` 는 `subprocess.run` 과 같은 계약(CompletedProcess, TimeoutExpired)이다.
  - stdin·creationflags 는 건드리지 않는다(지금 동작 그대로).
- 상태·버전 확인(`probe`)은 창 없이(`CREATE_NO_WINDOW`), stdin 없이(`DEVNULL`), 시간 제한과 같은 환경으로 돈다. 출력은 호출자가 읽은 만큼만 돌려주고 어디에도 쓰지 않는다.
- `build_auth_context(...)`: runtime 이 인증 공급자에게 줄 `AuthContext` 를 한 번에 만든다(locate, spawn, terminal).
"""
from __future__ import annotations

import os
import subprocess
import threading
from dataclasses import dataclass
from typing import Sequence

from wask.connect import child_env, cli_locate, errors, jobobj, terminal
from wask.connect.status import AuthContext

PROBE_TIMEOUT_S = 10.0
PROBE_STDOUT_MAX = 64 * 1024


@dataclass(frozen=True)
class Probe:
    returncode: int | None      # None: 끝나지 않았거나 실행하지 못함
    stdout: str = ""
    timed_out: bool = False
    error: str | None = None    # 예외 종류 이름만("OSError" 등). 메시지는 남기지 않는다


CMDLINE_LIMIT = 32767           # CreateProcess 의 명령줄 상한(글자 수, 끝 널 포함)
REFUSE_MISSING = errors.CLI_MISSING
REFUSE_UNSUPPORTED = cli_locate.UNSUPPORTED_INSTALL
REFUSE_CMDLINE = "cmdline_too_long"


class SpawnRefused(FileNotFoundError):
    """질의 경로가 프로세스를 만들지 않고 거부했다. 동결된 실행기는 FileNotFoundError 를 `claude CLI not found` 로 옮기므로 이 클래스도
    그 예외로 받는다. 구체적인 사유는 `ChildSpawner.take_refusal()` 이 같은 스레드에서 돌려준다(B1 의 ask 래퍼가 결과 분류에 쓴다)."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class ChildSpawner:
    def __init__(self, locator: cli_locate.CliLocator | None = None, *, environ=None, popen_cls=jobobj.JobPopen):
        self.locator = locator
        self.environ = os.environ if environ is None else environ
        self._popen_cls = popen_cls
        self._tls = threading.local()

    @property
    def cli(self) -> str | None:
        return self.locator.spec.name if self.locator is not None else None

    def take_refusal(self) -> str | None:
        """이 스레드의 마지막 질의 spawn 이 거부된 사유(`cli_missing`·`cli_unsupported_install`·`cmdline_too_long`)를 돌려주고 지운다."""
        code = getattr(self._tls, "refusal", None)
        self._tls.refusal = None
        return code

    def _refuse(self, code: str):
        self._tls.refusal = code
        raise SpawnRefused(code)

    # ---------- 질의 경로 ----------
    def _prepare(self, cmd, kw: dict):
        """실행 파일을 정한다. 이 경로가 실행하는 것은 locator 가 찾은 `.exe` 뿐이다:
        - 맨 이름 `claude` 는 찾은 경로로 바꾼다. locator 가 없거나 못 찾으면 거부한다(PATH 탐색에 맡기지 않는다).
        - 벤더 CLI 이름의 파일을 직접 가리키면 locator 가 찾은 그 파일일 때만 허용한다(그 밖은 거부). 문자열 명령에 벤더 이름이 있어도 거부한다.
        - `.cmd`·`.bat`·확장자 없는 설치는 cmd.exe 를 거쳐 인자가 명령으로 해석되므로 거부한다(`cli_unsupported_install`).
        - 명령줄이 상한을 넘으면 거부한다(`cmdline_too_long`, 운영체제 오류 206 대신)."""
        self._tls.refusal = None
        if isinstance(cmd, (list, tuple)) and cmd:
            first = os.fspath(cmd[0]) if isinstance(cmd[0], (str, os.PathLike)) else ""
            spec = self.locator.spec.name if self.locator is not None else None
            if first and (first == spec or cli_locate.vendor_of(first)):
                loc = self.locator.find() if self.locator is not None else None
                if loc is None:
                    self._refuse(REFUSE_MISSING)
                if first == spec:
                    cmd = [*loc.argv, *cmd[1:]]
                elif os.path.normcase(os.path.abspath(first)) != os.path.normcase(os.path.abspath(loc.argv[0])):
                    self._refuse(REFUSE_MISSING)
                if not loc.query_ok:
                    self._refuse(REFUSE_UNSUPPORTED)
            elif cli_locate.vendor_via_launcher(cmd):        # cmd /c claude, wt claude, powershell -c "claude …", node …/claude-code/cli.js
                self._refuse(REFUSE_MISSING)
        elif isinstance(cmd, (str, bytes, os.PathLike)) and cli_locate.vendor_in_command(os.fsdecode(cmd)):
            self._refuse(REFUSE_MISSING)
        if os.name == "nt" and isinstance(cmd, (list, tuple)) and len(subprocess.list2cmdline([os.fsdecode(a) for a in cmd])) >= CMDLINE_LIMIT:
            self._refuse(REFUSE_CMDLINE)
        base = kw.get("env")
        kw["env"] = child_env.build(self.environ if base is None else base, cli=self.cli).env
        return cmd

    def popen(self, cmd, **kw):
        cmd = self._prepare(cmd, kw)
        try:
            return self._popen_cls(cmd, **kw)
        except OSError as e:
            if getattr(e, "winerror", None) == 206:         # 길이 확인을 지나쳤지만 운영체제가 거부했다
                self._refuse(REFUSE_CMDLINE)
            raise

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

    def open_pipe(self, located: cli_locate.Located, args: Sequence[str]):
        """`<찾은 실행 파일> args…` 를 표준 입출력 파이프로 띄워 돌려준다(JSON-RPC 한 번 읽기용. 창 없음, 같은 자식 환경, Job Object). 못 띄우면 None."""
        env = child_env.build(self.environ, cli=self.cli).env
        try:
            return self._popen_cls([*located.argv, *args], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env,
                                   text=True, encoding="utf-8", errors="replace", creationflags=jobobj.CREATE_NO_WINDOW)
        except OSError:
            return None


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

    from wask.connect import claude_fetch      # 사용자 설치본이 없을 때 받은 공식 claude(docs/36g 5.3)
    loc = locator or cli_locate.CliLocator(cli_locate.CLAUDE, environ=env, custom=custom, fetched=claude_fetch.locate_current)
    sp = spawner or ChildSpawner(loc, environ=env)
    term = terminal_fn or (lambda argv, display=None: terminal.open_terminal(argv, display, environ=env))
    return AuthContext(paths=paths, settings=settings, clock=clock or time.time, environ=env, locate=loc, spawn=sp, terminal=term)
