"""wowdb 원격 MCP 를 호출 때만 여는 로컬 stdio 프록시 `wowdb`. 표준 라이브러리만 쓴다.

    python -m wask.wowdb_proxy_mcp --url https://azeroth.wiki/api/mcp
    python -X utf8 -m wask.wowdb_proxy_mcp --check-schema     # 고정한 도구 목록과 원격 tools/list 비교(수동, 원격 1회)

- 왜: claude -p 는 기동할 때 HTTP MCP 에 접속해 도구 목록을 받을 때까지 기다린다(질문마다 2~9초, 가끔 30초).
  이 프록시는 initialize, tools/list 를 원격 없이 즉시 답하고, tools/call 이 올 때만 원격에 POST 한다.
- 도구 이름, 설명, 입력 스키마는 wowdb_tools.json(원격 tools/list 응답 그대로)에 고정한다. 원격이 바꾸면 --check-schema 로 확인한다.
- 원격에는 모델이 준 도구 이름과 인자만 보낸다. 원격은 세션이 없는(stateless) JSON-RPC 라 initialize 없이 tools/call 만 보낸다.
- 원격 결과(원격의 isError 포함)는 그대로 돌려준다. 시간 초과, 연결 실패, HTTP 오류, 잘못된 JSON 은 isError 결과로 바꾼다
  (claude_runner 의 wd_calls 가 도구 결과의 is_error 로 서킷 브레이커 신호를 만든다).
- 전송: 줄 단위 JSON-RPC 2.0(local_mcp 와 같은 규약). stdout 에는 JSON-RPC 응답만 쓴다.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
from pathlib import Path

PROTOCOL = "2025-03-26"
SERVER_INFO = {"name": "wowdb-proxy", "version": "0.0.1"}
DEFAULT_URL = "https://azeroth.wiki/api/mcp"
UA = "Mozilla/5.0 (compatible; wowf-ask)"   # 기본 python-urllib UA 는 403 (wowdb.py 와 같은 값)
TOOLS_FILE = Path(__file__).resolve().with_name("wowdb_tools.json")
# 호출당 전체 한도. claude_runner.MCP_TOOL_TIMEOUT_MS(18초)와 워치독 wowdb 한도(20초)보다 짧아야 이 프록시의 오류 문장이 모델에 간다
CALL_TIMEOUT_S = 12.0
MAX_LINE_BYTES = 1024 * 1024
MAX_BODY_BYTES = 4 * 1024 * 1024
# 도구 주석: 원격 tools/list(wowdb_tools.json)에 있으면 그대로 넘기고, 없을 때만 이 값을 붙인다(tools/list 응답에만. docs/36a 6.3)
ANNOTATIONS = {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": True}


def load_tools(path: Path = TOOLS_FILE) -> list:
    tools = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(tools, list) or not all(isinstance(t, dict) and isinstance(t.get("name"), str) for t in tools):
        raise ValueError("wowdb_tools.json 형식 오류")
    return tools


def _ok(mid, result):
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def _err(mid, code, message):
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": message}}


def _result(text: str, is_error: bool) -> dict:
    return {"content": [{"type": "text", "text": text}], "isError": is_error}


class RemoteError(Exception):
    """모델에 보일 짧은 문장을 담는다."""


class Remote:
    """원격 wowdb 에 JSON-RPC POST 하나. urllib 는 첫 호출 때 import 한다(기동 경로에 두지 않는다)."""

    def __init__(self, url: str, timeout: float):
        self.url = url
        self.timeout = timeout
        self._id = 0
        self._lock = threading.Lock()

    def _post(self, url: str, body: bytes, follow: bool = True):
        import urllib.error
        import urllib.request
        req = urllib.request.Request(url, data=body, method="POST", headers={
            "User-Agent": UA, "Content-Type": "application/json", "Accept": "application/json, text/event-stream"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return r.read(MAX_BODY_BYTES + 1), r.headers.get("Content-Type", "")
        except urllib.error.HTTPError as e:
            loc = e.headers.get("Location", "") if e.headers else ""
            # urllib 는 POST 의 307/308 을 따라가지 않는다(wowdb.wiki → azeroth.wiki 가 308). https 로만 한 번 따라간다
            if e.code in (307, 308) and loc.startswith("https://") and follow:
                self.url = loc
                return self._post(loc, body, follow=False)
            raise RemoteError(f"wowdb HTTP {e.code}") from None

    def call(self, name: str, args: dict) -> dict:
        with self._lock:
            self._id += 1
            rid = self._id
        body = json.dumps({"jsonrpc": "2.0", "id": rid, "method": "tools/call",
                           "params": {"name": name, "arguments": args}}).encode("utf-8")
        try:
            data, ctype = self._post(self.url, body)
        except RemoteError:
            raise
        except Exception as e:   # URLError, 소켓 시간 초과, SSL 등
            raise RemoteError(f"wowdb 연결 실패({type(e).__name__})") from None
        if len(data) > MAX_BODY_BYTES:
            raise RemoteError("wowdb 응답이 너무 크다")
        text = data.decode("utf-8", "replace")
        if "text/event-stream" in ctype:
            msgs = [ln[5:].strip() for ln in text.splitlines() if ln.startswith("data:")]
        else:
            msgs = [text]
        for m in reversed(msgs):
            try:
                o = json.loads(m)
            except ValueError:
                continue
            if isinstance(o, dict) and o.get("id") == rid:
                break
        else:
            raise RemoteError("wowdb 응답을 읽지 못했다(잘못된 JSON)")
        if isinstance(o.get("result"), dict):
            return o["result"]
        err = o.get("error")
        msg = err.get("message") if isinstance(err, dict) else None
        raise RemoteError("wowdb 오류: " + (str(msg)[:200] if msg else "알 수 없는 응답"))


class ProxyServer:
    def __init__(self, url: str = DEFAULT_URL, timeout: float = CALL_TIMEOUT_S, tools: list | None = None):
        self.tools = tools if tools is not None else load_tools()
        self.names = {t["name"] for t in self.tools}
        self.timeout = timeout
        self.remote = Remote(url, timeout)

    def call_tool(self, name, args) -> dict:
        if not isinstance(name, str) or name not in self.names:
            return _result("알 수 없는 도구입니다.", True)
        if not isinstance(args, dict):
            return _result("arguments 는 객체여야 합니다.", True)
        args = {k: v for k, v in args.items() if v is not None}   # 선택 인자의 null 은 미지정으로 보고 원격에 보내지 않는다
        box: dict = {}

        def run():
            try:
                box["res"] = self.remote.call(name, args)
            except RemoteError as e:
                box["err"] = str(e)
            except Exception as e:  # 예상 못 한 오류도 도구 오류로 돌려준다
                box["err"] = f"wowdb 호출 실패({type(e).__name__})"

        t = threading.Thread(target=run, daemon=True)
        t.start()
        t.join(self.timeout)   # urllib timeout 은 소켓 동작마다라 전체 시간을 따로 자른다
        if t.is_alive():
            return _result(f"wowdb 응답 시간 초과({self.timeout:g}초). 이번 답에서는 wowlocal 이나 웹으로 확인한다.", True)
        if "err" in box:
            return _result(box["err"] + ". 이번 답에서는 wowlocal 이나 웹으로 확인한다.", True)
        res = box["res"]
        if not isinstance(res.get("content"), list):
            return _result("wowdb 응답에 content 가 없다", True)
        return res

    def handle(self, msg):
        """즉시 답할 수 있으면 응답을, tools/call 이면 ("call", id, name, args) 를, 알림이면 None 을 돌려준다."""
        if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or not isinstance(msg.get("method"), str):
            if isinstance(msg, dict) and "method" not in msg:
                return None
            return _err(msg.get("id") if isinstance(msg, dict) else None, -32600, "Invalid Request")
        if "id" not in msg:
            return None
        mid, method = msg.get("id"), msg["method"]
        params = msg.get("params") if isinstance(msg.get("params"), dict) else {}
        if method == "initialize":
            return _ok(mid, {"protocolVersion": PROTOCOL, "capabilities": {"tools": {"listChanged": False}},
                             "serverInfo": SERVER_INFO})
        if method == "ping":
            return _ok(mid, {})
        if method == "tools/list":
            return _ok(mid, {"tools": [t if isinstance(t.get("annotations"), dict) else {**t, "annotations": ANNOTATIONS}
                                       for t in self.tools]})
        if method == "tools/call":
            return ("call", mid, params.get("name"), params.get("arguments") or {})
        return _err(mid, -32601, "Method not found")


def serve(server: ProxyServer, inp=None, out=None) -> None:
    """tools/call 은 스레드마다 처리한다(모델이 한 턴에 여러 조회를 보내면 원격 호출이 줄 서지 않게)."""
    inp = inp or sys.stdin.buffer
    out = out or sys.stdout.buffer
    wlock = threading.Lock()

    def send(resp):
        data = json.dumps(resp, ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n"
        with wlock:
            try:
                out.write(data)
                out.flush()
            except (OSError, ValueError):   # CLI 가 먼저 닫은 경우
                pass

    def work(mid, name, args):
        try:
            res = server.call_tool(name, args)
        except Exception as e:   # 어떤 경우에도 이 id 에 답한다(CLI 가 기다리지 않게)
            res = _result(f"wowdb 프록시 오류({type(e).__name__})", True)
        send(_ok(mid, res))

    while True:
        line = inp.readline(MAX_LINE_BYTES + 1)
        if not line:
            return   # EOF: 남은 호출 스레드는 daemon 이라 기다리지 않는다
        if len(line) > MAX_LINE_BYTES and not line.endswith(b"\n"):
            while line and not line.endswith(b"\n"):
                line = inp.readline(MAX_LINE_BYTES)
            send(_err(None, -32600, "message too large"))
            continue
        s = line.decode("utf-8", "replace").strip()
        if not s:
            continue
        try:
            msg = json.loads(s)
        except json.JSONDecodeError:
            send(_err(None, -32700, "Parse error"))
            continue
        resp = _err(None, -32600, "Batch not supported") if isinstance(msg, list) else server.handle(msg)
        if isinstance(resp, tuple):
            threading.Thread(target=work, args=resp[1:], daemon=True).start()
        elif resp is not None:
            send(resp)


def check_schema(url: str) -> int:
    """원격 tools/list 와 고정 목록을 비교한다(원격 1회). 같으면 0."""
    import urllib.request
    req = urllib.request.Request(url, data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).encode("utf-8"),
                                 method="POST", headers={"User-Agent": UA, "Content-Type": "application/json",
                                                         "Accept": "application/json, text/event-stream"})
    with urllib.request.urlopen(req, timeout=15) as r:
        remote = json.loads(r.read(MAX_BODY_BYTES))["result"]["tools"]
    same = remote == load_tools()
    print(json.dumps({"same": same, "remote": [t.get("name") for t in remote]}, ensure_ascii=False))
    return 0 if same else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="wowdb 원격 MCP 지연 접속 프록시(stdio)")
    ap.add_argument("--url", default=os.environ.get("WOWF_WOWDB_MCP_DIRECT", DEFAULT_URL))
    ap.add_argument("--timeout", type=float, default=CALL_TIMEOUT_S, help="tools/call 하나의 전체 한도(초)")
    ap.add_argument("--check-schema", action="store_true")
    a = ap.parse_args(argv)
    if a.check_schema:
        return check_schema(a.url)
    serve(ProxyServer(a.url, a.timeout))
    return 0


if __name__ == "__main__":
    sys.exit(main())
