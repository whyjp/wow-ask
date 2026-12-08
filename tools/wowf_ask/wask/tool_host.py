"""도구 호스트(docs/36e 3.6, 36g 5.2-4): MCP 서버 6개(웹 문서 읽기 wowweb 포함)를 프로세스 안에서 디스패치하고, 프로세스 안 생성이 확인되지 않은 서버만 stdio 자식으로 부른다(A-20). 경로 서명 재료.

실행기 밖 모듈이다. runtime 이 `build(servers, spawn=…)` 로 만들어 `LoopExecutor` 에 주입한다(실행기는 이 모듈을 import 하지 않는다).

- 계약: `list_tools(servers) -> list[ToolDef]`(이름은 정규 이름 `mcp__<서버>__<도구>`), `call(name, args, timeout) -> (ok, body)`,
  `servers_info() -> [{"name", "status"}]`, `close()`.
- 프로세스 안 생성: 설정의 `-m wask.<모듈> 인자…` 를 그 모듈의 `main()` 과 같은 이름의 인자로 읽어 서버 객체를 만든다
  (`prefetch._server` 와 같은 생성 방식. `prefetch.py` 는 epoch 재료라 고치지 않고 여기에 둔다). 모르는 모듈·인자·환경 변수가 있으면 stdio.
- 서버마다 잠금 하나로 호출을 차례로 돈다(stdio 서버가 한 번에 한 호출을 처리하는 것과 같다. `LocalServer` 는 호출마다 인스턴스 상태를 쓴다).
  wowdb 프록시는 stdio 에서도 호출마다 스레드라 잠그지 않는다.
- 호출 한도: 스레드로 부르고 한도(잠금 대기 포함)가 지나면 도구 오류 본문을 돌려준다. 한도 안에 실행을 시작하지 못한 호출은 버려서
  나중에 잠금을 얻어도 실행하지 않는다(`TIMEOUT_NOT_RUN`). 이미 실행 중이던 호출은 끝날 때까지 스레드가 남고(daemon) 결과를 모른다고 알린다(`TIMEOUT_RUNNING`).
- 도구 인자: 객체만 넘긴다. 없음(None)은 빈 객체, JSON 문자열은 풀어 객체일 때만 쓰고, 그 밖은 실행하지 않고 도구 오류 본문(`loop.tool_args`).
- stdio 자식은 Windows 에서 창 없이 띄운다(`stdio_popen_kw`).
- `--wowf-io-cache` 는 인스턴스 속성으로 준다(클래스 속성을 바꾸면 같은 프로세스의 사전 조회 서버에도 번진다).
- stdio 자식은 runtime 이 준 popen(B2 의 자식 환경·Job Object 래퍼)이 있을 때만 띄운다. 없으면 그 서버는 붙지 않는다.
  자식 환경은 허용 목록(`CHILD_ENV_KEYS`, `WOWF_` 접두)과 설정의 env 만이다(서비스 환경의 인증 변수를 물려주지 않는다).
- 도구 결과는 `TOOL_RESULT_MAX_CHARS` 자에서 자른다(본문이 매 턴 다시 전송되므로 호스트 쪽 최종 상한).
"""
from __future__ import annotations

import argparse
import importlib
import json
import os
import subprocess
import threading
from pathlib import Path

from wask.executors.base import McpServer
from wask.executors.loop import ToolDef, tool_args

TOOL_TIMEOUT_S = 18.0
TOOL_RESULT_MAX_CHARS = 60000
TRUNC_MARK = "\n…(도구 결과가 길어 잘림)"
CHILD_ENV_KEYS = ("SYSTEMROOT", "WINDIR", "PATH", "PATHEXT", "COMSPEC", "TEMP", "TMP", "USERPROFILE", "HOMEDRIVE",
                  "HOMEPATH", "PYTHONIOENCODING", "PYTHONUTF8")   # 쓰기 위치는 자식 인자로 받는다(사용자 데이터 폴더 변수는 넘기지 않는다)
INIT_TIMEOUT_S = 15.0
_INPROC_ENV_OK = {"PYTHONPATH"}     # 자식의 모듈 경로(프로세스 안에서는 이미 import 할 수 있다)
_PROTOCOL = "2024-11-05"
LOCK_POLL_S = 0.05                  # 잠금을 기다리는 호출이 버림 표지를 확인하는 간격
TIMEOUT_NOT_RUN = "도구 응답 시간 초과({t:g}초): 같은 서버의 앞 호출이 끝나지 않아 이 호출은 실행하지 않았다."
TIMEOUT_RUNNING = "도구 응답 시간 초과({t:g}초): 실행은 시작됐고 결과를 알 수 없다. 쓰기 도구라면 다시 부르기 전에 상태를 확인한다."
_CREATE_NO_WINDOW = 0x08000000      # Windows 에서 stdio 자식이 콘솔 창을 만들지 않게


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


def _parse(argv, *spec):
    ap = _Parser(add_help=False)
    for names, kw in spec:
        ap.add_argument(*names, **kw)
    return ap.parse_args(list(argv))


def _make_local(argv):
    a = _parse(argv, (("--db",), {"default": "data/db/local.sqlite"}), (("--faction",), {}), (("--race",), {}),
               (("--class",), {"dest": "klass"}), (("--level",), {"type": int}), (("--profile",), {}),
               (("--xp-cur",), {"type": int}), (("--xp-max",), {"type": int}), (("--wowf-io-cache",), {}))
    m = importlib.import_module("wask.local_mcp")
    if a.faction is not None and a.faction not in m.FACTIONS:
        raise ValueError("faction")
    srv = m.LocalServer(Path(a.db), a.faction, a.race, a.klass, Path(a.profile) if a.profile else None, a.level, a.xp_cur, a.xp_max)
    if a.wowf_io_cache:
        srv.WOWF_IO_CACHE = Path(a.wowf_io_cache)
    return srv


def _make_wiki(argv):
    a = _parse(argv, (("--wiki-dir",), {"default": "wiki"}))
    return importlib.import_module("wask.wiki_mcp").WikiServer(Path(a.wiki_dir))


def _make_state(argv):
    a = _parse(argv, (("--profile",), {"required": True}), (("--wants",), {}))
    return importlib.import_module("wask.state_mcp").StateServer(Path(a.profile), Path(a.wants) if a.wants else None)


def _make_game(argv):
    m = importlib.import_module("wask.game_mcp")
    a = _parse(argv, (("--rpc-dir",), {"required": True}), (("--catalog",), {"default": None}),
               (("--max-rounds",), {"type": int, "default": 2}), (("--max-calls",), {"type": int, "default": 24}),
               (("--timeout",), {"type": float, "default": 15.0}))
    catalog = a.catalog if a.catalog is not None else str(m.ac.DEFAULT_CATALOG)
    return m.GameServer(a.rpc_dir, catalog, a.max_rounds, a.max_calls, a.timeout)


def _make_proxy(argv):
    m = importlib.import_module("wask.wowdb_proxy_mcp")
    a = _parse(argv, (("--url",), {"default": os.environ.get("WOWF_WOWDB_MCP_DIRECT", m.DEFAULT_URL)}),
               (("--timeout",), {"type": float, "default": m.CALL_TIMEOUT_S}))
    return m.ProxyServer(a.url, a.timeout)


def _make_web(argv):
    """wowweb(웹 문서 읽기): `main()` 과 같은 생성(차단 규칙·호출 상한·프록시 환경). 인자는 받지 않는다. 한 실행(질의)마다 새 객체라 호출 상한도 질의 단위다."""
    _parse(argv)
    m = importlib.import_module("wask.wowweb_mcp")
    return m.WebServer(m.WebFetcher(proxy=m.proxy_from_env(os.environ)))


FACTORIES = {"local_mcp": _make_local, "wiki_mcp": _make_wiki, "state_mcp": _make_state, "game_mcp": _make_game,
             "wowdb_proxy_mcp": _make_proxy, "wowweb_mcp": _make_web}


def make_in_process(srv: McpServer):
    """프로세스 안 서버 객체. 확인되지 않은 설정이면 None(stdio 로 부른다)."""
    if srv.url and not srv.command:          # http 설정(wowdb 직접 접속): 프록시 객체가 같은 원격에 POST 한다(A-62)
        m = importlib.import_module("wask.wowdb_proxy_mcp")
        return m.ProxyServer(srv.url, m.CALL_TIMEOUT_S)
    if any(k not in _INPROC_ENV_OK for k, _v in srv.env):
        return None
    args = list(srv.args)
    if len(args) < 2 or args[0] != "-m" or not args[1].startswith("wask."):
        return None
    make = FACTORIES.get(args[1][len("wask."):])
    if make is None:
        return None
    try:
        return make(args[2:])
    except (ValueError, TypeError):
        return None


def child_env(srv: McpServer, environ=None) -> dict:
    """stdio 자식 환경: 허용 목록 이름과 `WOWF_` 접두만 옮기고 설정의 env 를 더한다."""
    environ = os.environ if environ is None else environ
    env = {k: v for k, v in environ.items() if k.upper() in CHILD_ENV_KEYS or k.upper().startswith("WOWF_")}
    env.update(dict(srv.env))
    return env


def stdio_popen_kw(os_name: str | None = None) -> dict:
    """stdio 자식에만 더하는 생성 인자. Windows 는 창 없이(`CREATE_NO_WINDOW`), 그 밖은 없음(POSIX Popen 은 0 이 아닌 creationflags 를 거부한다).
    spawn 래퍼는 creationflags 를 건드리지 않으므로 이 호출 쪽에서 넘긴다(다른 경로의 생성 동작은 그대로)."""
    return {"creationflags": _CREATE_NO_WINDOW} if (os_name or os.name) == "nt" else {}


def _texts(result: dict) -> str:
    return "".join(str(x.get("text", "")) for x in (result.get("content") or []) if isinstance(x, dict))


class _InProc:
    mode = "in_process"

    def __init__(self, name: str, obj):
        self.name, self.obj = name, obj
        self.is_proxy = hasattr(obj, "call_tool")
        self.lock = None if self.is_proxy else threading.Lock()

    def list(self) -> list:
        r = self.obj.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        return list(((r or {}).get("result") or {}).get("tools") or [])

    def _call_now(self, tool: str, args: dict):
        if self.is_proxy:
            res = self.obj.call_tool(tool, args)
        else:
            r = self.obj.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": args}})
            if not isinstance(r, dict):
                return False, "MCP 응답이 없습니다."
            if "error" in r:
                e = r.get("error") or {}
                return False, f"MCP error {e.get('code')}: {e.get('message')}"
            res = r.get("result") or {}
        return not res.get("isError"), _texts(res)

    def call(self, tool: str, args: dict, timeout: float):
        """한도는 잠금 대기를 포함한다. 한도 안에 실행을 시작하지 못한 호출은 버림 표지를 세워 나중에 잠금을 얻어도 실행하지 않는다
        (시간 초과로 보고한 쓰기·게임 도구가 뒤늦게 실행되지 않게). 표지 확인과 '실행 시작' 표시는 같은 잠금 안에서 한다."""
        box: dict = {}
        state = {"v": "waiting"}                 # waiting → running(실행 시작) | abandoned(시간 초과로 보고, 실행하지 않음)
        st_lock = threading.Lock()
        abandoned = threading.Event()

        def run():
            if self.lock is not None:
                while not self.lock.acquire(timeout=LOCK_POLL_S):
                    if abandoned.is_set():       # 기다리던 호출이 버려졌다: 잠금을 잡지 않고 끝낸다
                        return
            try:
                with st_lock:
                    if state["v"] == "abandoned":
                        return
                    state["v"] = "running"
                try:
                    box["res"] = self._call_now(tool, args)
                except Exception as e:
                    box["res"] = (False, f"도구 내부 오류({type(e).__name__}).")
            finally:
                if self.lock is not None:
                    self.lock.release()

        t = threading.Thread(target=run, daemon=True, name=f"wask-tool-{self.name}")
        t.start()
        t.join(timeout)
        with st_lock:
            if "res" in box:
                return box["res"]
            started = state["v"] == "running"
            if not started:
                state["v"] = "abandoned"
                abandoned.set()
        if started:
            return False, TIMEOUT_RUNNING.format(t=timeout)
        return False, TIMEOUT_NOT_RUN.format(t=timeout)

    def close(self):
        pass


class _Stdio:
    """stdio MCP 자식(JSON 줄). 응답은 읽기 스레드가 id 별로 모은다."""
    mode = "stdio"

    def __init__(self, name: str, srv: McpServer, popen):
        self.name = name
        env = child_env(srv)
        self.proc = popen([srv.command, *srv.args], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          env=env, **stdio_popen_kw())
        self.cond = threading.Condition()
        self.resp: dict = {}
        self.next_id = 1
        self.wlock = threading.Lock()
        self.closed = False
        threading.Thread(target=self._read, daemon=True, name=f"wask-mcp-{name}").start()
        r = self._request("initialize", {"protocolVersion": _PROTOCOL, "capabilities": {},
                                         "clientInfo": {"name": "wask", "version": "1"}}, INIT_TIMEOUT_S)
        if r is None or "error" in r:
            self.close()
            raise OSError("initialize failed")
        self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def _read(self):
        out = self.proc.stdout
        try:
            for line in out:
                try:
                    msg = json.loads(line.decode("utf-8", "replace") if isinstance(line, bytes) else line)
                except ValueError:
                    continue
                if isinstance(msg, dict) and "id" in msg:
                    with self.cond:
                        self.resp[msg["id"]] = msg
                        self.cond.notify_all()
        except (OSError, ValueError):
            pass
        with self.cond:
            self.closed = True
            self.cond.notify_all()

    def _send(self, msg: dict):
        data = json.dumps(msg, ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n"
        with self.wlock:
            self.proc.stdin.write(data)
            self.proc.stdin.flush()

    def _request(self, method: str, params: dict, timeout: float):
        with self.cond:
            mid = self.next_id
            self.next_id += 1
        try:
            self._send({"jsonrpc": "2.0", "id": mid, "method": method, "params": params})
        except (OSError, ValueError):
            return None
        with self.cond:
            self.cond.wait_for(lambda: mid in self.resp or self.closed, timeout)
            return self.resp.pop(mid, None)

    def list(self) -> list:
        r = self._request("tools/list", {}, INIT_TIMEOUT_S)
        return list(((r or {}).get("result") or {}).get("tools") or [])

    def call(self, tool: str, args: dict, timeout: float):
        r = self._request("tools/call", {"name": tool, "arguments": args}, timeout)
        if r is None:
            return False, f"도구 응답 시간 초과({timeout:g}초)."
        if "error" in r:
            e = r.get("error") or {}
            return False, f"MCP error {e.get('code')}: {e.get('message')}"
        res = r.get("result") or {}
        return not res.get("isError"), _texts(res)

    def close(self):
        try:
            self.proc.stdin.close()
        except Exception:
            pass
        try:
            self.proc.kill()
            self.proc.wait(timeout=5)
        except Exception:
            pass
        try:
            self.proc.stdout.close()
        except Exception:
            pass


class ToolHost:
    """한 실행(질의 한 번)의 도구 호스트. list_tools 는 실행 스레드가 한 번, call 은 도구 스레드들이 부른다."""

    def __init__(self, *, popen=None, in_process: bool = True):
        self.popen = popen
        self.in_process = in_process
        self.backends: dict = {}       # 서버 이름 → 백엔드
        self.routes: dict = {}         # 정규 도구 이름 → (백엔드, 도구 이름)
        self.info: list = []

    def _backend(self, srv: McpServer):
        obj = make_in_process(srv) if self.in_process else None
        if obj is not None:
            return _InProc(srv.name, obj)
        if not srv.command or self.popen is None:      # 격리 래퍼 없이 자식을 띄우지 않는다
            return None
        return _Stdio(srv.name, srv, self.popen)

    def list_tools(self, servers) -> list:
        out = []
        for srv in servers or ():
            if srv.name in self.backends:
                continue
            try:
                be = self._backend(srv)
                tools = be.list() if be is not None else []
            except Exception:
                be, tools = None, []
            self.info.append({"name": srv.name[:24], "status": "connected" if be is not None else "failed",
                              "mode": be.mode if be is not None else None})
            if be is None:
                continue
            self.backends[srv.name] = be
            for t in tools:
                if not isinstance(t, dict) or not isinstance(t.get("name"), str):
                    continue
                full = f"mcp__{srv.name}__{t['name']}"
                self.routes[full] = (be, t["name"])
                schema = t.get("inputSchema") if isinstance(t.get("inputSchema"), dict) else {"type": "object"}
                out.append(ToolDef(full, str(t.get("description") or ""), schema))
        return out

    def servers_info(self) -> list:
        return list(self.info)

    def call(self, name: str, args, timeout: float | None = None):
        r = self.routes.get(name)
        if r is None:
            return False, "허용되지 않은 도구입니다."
        be, tool = r
        args, err = tool_args(args)
        if err is not None:
            return False, err
        ok, body = be.call(tool, args, float(timeout or TOOL_TIMEOUT_S))
        body = body if isinstance(body, str) else str(body or "")
        if len(body) > TOOL_RESULT_MAX_CHARS:
            body = body[:TOOL_RESULT_MAX_CHARS] + TRUNC_MARK
        return ok, body

    def close(self):
        for be in self.backends.values():
            try:
                be.close()
            except Exception:
                pass


def build(servers=None, *, spawn=None, popen=None, in_process: bool = True) -> ToolHost:
    """runtime 이 부르는 팩토리. stdio 자식은 B2 의 popen 래퍼(spawn.runner_kw()["popen"]) 또는 명시한 popen 으로만 띄운다.
    둘 다 없으면 프로세스 안에서 만들 수 있는 서버만 붙는다."""
    if popen is None and spawn is not None and hasattr(spawn, "runner_kw"):
        try:
            popen = dict(spawn.runner_kw()).get("popen")
        except Exception:
            popen = None
    return ToolHost(popen=popen, in_process=in_process)
