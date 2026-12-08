"""wowdb_proxy_mcp: 기동 응답에 원격 접속이 없는지, tools/call 전달, 오류 변환, 입력 검증, stdout 규약, mcp_config 구성."""
import json
import subprocess
import sys
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import wask.claude_runner as cr  # noqa: E402
import wask.wowdb_proxy_mcp as px  # noqa: E402

PROXY = ["-m", "wask.wowdb_proxy_mcp"]          # 자식은 모듈로 실행한다(작업 폴더가 코드 폴더이면 wask 를 찾는다)


class FakeRemote:
    """표준 라이브러리 HTTP 서버. mode 로 응답 방식을 바꾼다."""

    def __init__(self):
        self.requests = []
        self.mode = "ok"
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
                outer.requests.append({"path": self.path, "body": body, "ua": self.headers.get("User-Agent")})
                rid = body.get("id")
                m = outer.mode
                if m.startswith("redirect") and self.path == "/old":
                    scheme = "http" if m == "redirect_http" else "https"
                    self.send_response(308)
                    self.send_header("Location", f"{scheme}://127.0.0.1:{outer.port}/new")
                    self.end_headers()
                    return
                if m == "slow":
                    time.sleep(2.0)
                if m == "http500":
                    self.send_response(500)
                    self.end_headers()
                    return
                if m == "badjson":
                    data = b"<html>not json"
                elif m == "rpcerr":
                    data = json.dumps({"jsonrpc": "2.0", "id": rid, "error": {"code": -32602, "message": "bad args"}}).encode()
                elif m == "remote_iserror":
                    data = json.dumps({"jsonrpc": "2.0", "id": rid, "result": {
                        "content": [{"type": "text", "text": "not found"}], "isError": True}}).encode()
                else:
                    p = body.get("params") or {}
                    res = {"content": [{"type": "text", "text": json.dumps({"echo": p.get("name"), "args": p.get("arguments")})}]}
                    data = json.dumps({"jsonrpc": "2.0", "id": rid, "result": res}).encode()
                ctype = "application/json"
                if m == "sse":
                    data = b"event: message\ndata: " + data + b"\n\n"
                    ctype = "text/event-stream"
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                try:
                    self.wfile.write(data)
                except OSError:   # 프록시가 시간 초과로 먼저 끊은 경우
                    pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.port = self.httpd.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}/api/mcp"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def rpc(mid, method, params=None):
    m = {"jsonrpc": "2.0", "id": mid, "method": method}
    if params is not None:
        m["params"] = params
    return m


class ProxyUnit(unittest.TestCase):
    def setUp(self):
        self.remote = FakeRemote()
        self.srv = px.ProxyServer(self.remote.url, timeout=1.0)

    def tearDown(self):
        self.remote.close()

    def test_pinned_tools_match_runner(self):
        names = [t["name"] for t in px.load_tools()]
        self.assertEqual([f"mcp__{cr.MCP_NAME}__{n}" for n in names], cr.MCP_TOOLS)
        for t in px.load_tools():
            self.assertEqual(t["inputSchema"]["type"], "object")
            self.assertTrue(t["description"])

    def test_initialize_and_list_do_not_touch_remote(self):
        r = self.srv.handle(rpc(1, "initialize", {"protocolVersion": "2025-03-26", "capabilities": {}}))
        self.assertEqual(r["result"]["capabilities"], {"tools": {"listChanged": False}})
        self.assertIsNone(self.srv.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}))
        r = self.srv.handle(rpc(2, "tools/list"))
        self.assertEqual([t["name"] for t in r["result"]["tools"]], ["search", "get_entity", "list_entities"])
        self.assertEqual(self.srv.handle(rpc(3, "ping"))["result"], {})
        self.assertEqual(self.srv.handle(rpc(4, "resources/list"))["error"]["code"], -32601)
        self.assertEqual(self.remote.requests, [])

    def test_call_forwards_only_tool_args(self):
        args = {"query": "Frostbolt", "kind": "ability", "limit": 5}
        res = self.srv.call_tool("search", args)
        self.assertFalse(res.get("isError"))
        self.assertEqual(json.loads(res["content"][0]["text"]), {"data_note": px.DATA_NOTE, "echo": "search", "args": args})
        self.assertEqual(len(self.remote.requests), 1)
        sent = self.remote.requests[0]["body"]
        self.assertEqual(sent["method"], "tools/call")
        self.assertEqual(sent["params"], {"name": "search", "arguments": args})
        self.assertEqual(set(sent), {"jsonrpc", "id", "method", "params"})
        self.assertEqual(self.remote.requests[0]["ua"], px.UA)

    def test_sse_response(self):
        self.remote.mode = "sse"
        res = self.srv.call_tool("get_entity", {"path": "/forever/x"})
        self.assertFalse(res.get("isError"))
        self.assertIn("get_entity", res["content"][0]["text"])

    def test_remote_iserror_passes_through(self):
        self.remote.mode = "remote_iserror"
        res = self.srv.call_tool("search", {"query": "x"})
        self.assertEqual(res, {"content": [{"type": "text", "text": "not found"}], "isError": True})

    def test_failures_become_iserror(self):
        for mode, want in (("http500", "HTTP 500"), ("badjson", "잘못된 JSON"), ("rpcerr", "bad args"),
                           ("slow", "시간 초과")):
            with self.subTest(mode=mode):
                self.remote.mode = mode
                t0 = time.monotonic()
                res = self.srv.call_tool("search", {"query": "x"})
                self.assertTrue(res["isError"])
                self.assertIn(want, res["content"][0]["text"])
                self.assertLess(time.monotonic() - t0, 1.8)   # 전체 한도(1초)에서 끊는다

    def test_connection_refused(self):
        self.remote.close()
        res = self.srv.call_tool("search", {"query": "x"})
        self.assertTrue(res["isError"])
        # Windows 는 연결 거부를 몇 번 재시도해 1초 한도에 먼저 걸리기도 한다
        self.assertRegex(res["content"][0]["text"], "연결 실패|시간 초과")
        self.remote = FakeRemote()  # tearDown 용

    def test_redirect_only_to_https(self):
        old = self.remote.url.replace("/api/mcp", "/old")
        self.remote.mode = "redirect_http"   # http 로의 리다이렉트는 따라가지 않는다
        res = px.ProxyServer(old, timeout=1.0).call_tool("search", {"query": "x"})
        self.assertTrue(res["isError"])
        self.assertIn("HTTP 308", res["content"][0]["text"])
        self.remote.mode = "redirect"        # https 는 따라간다(가짜 서버는 TLS 가 없어 재요청은 연결 실패)
        srv = px.ProxyServer(old, timeout=1.0)
        res = srv.call_tool("search", {"query": "x"})
        self.assertIn("연결 실패", res["content"][0]["text"])
        self.assertEqual(srv.remote.url, f"https://127.0.0.1:{self.remote.port}/new")
        self.assertEqual([r["path"] for r in self.remote.requests], ["/old", "/old"])

    def test_input_validation(self):
        for name, args in (("drop_table", {}), (None, {}), (["search"], {}), ({"a": 1}, {}), (3, {}),
                           ("search", ["x"]), ("search", "q")):
            with self.subTest(name=name, args=args):
                res = self.srv.call_tool(name, args)
                self.assertTrue(res["isError"])
        self.assertEqual(self.remote.requests, [])
        self.assertEqual(self.srv.handle({"jsonrpc": "1.0", "id": 1, "method": "x"})["error"]["code"], -32600)
        self.assertIsNone(self.srv.handle({"jsonrpc": "2.0", "id": 1, "result": {}}))


class ProxyStdio(unittest.TestCase):
    """실제 프로세스로 stdio 규약을 확인한다."""

    def setUp(self):
        self.remote = FakeRemote()

    def tearDown(self):
        self.remote.close()

    def run_proxy(self, lines, timeout=1.0):
        payload = b"".join((ln if isinstance(ln, bytes) else json.dumps(ln).encode()) + b"\n" for ln in lines)
        t0 = time.monotonic()
        p = subprocess.run([sys.executable, *PROXY, "--url", self.remote.url, "--timeout", str(timeout)],
                           input=payload, capture_output=True, timeout=30, cwd=str(HERE))
        return p, time.monotonic() - t0

    def test_stdout_is_only_jsonrpc(self):
        p, _ = self.run_proxy([rpc(1, "initialize", {}), {"jsonrpc": "2.0", "method": "notifications/initialized"},
                               rpc(2, "tools/list"), b"not json", b"[1]", b""])
        self.assertEqual(p.returncode, 0)
        self.assertEqual(p.stderr, b"")
        outs = [json.loads(x) for x in p.stdout.splitlines()]
        self.assertEqual(len(outs), 4)
        for o in outs:
            self.assertEqual(o["jsonrpc"], "2.0")
        self.assertEqual(outs[0]["result"]["protocolVersion"], px.PROTOCOL)
        self.assertEqual(len(outs[1]["result"]["tools"]), 3)
        self.assertEqual([o["error"]["code"] for o in outs[2:]], [-32700, -32600])
        self.assertEqual(self.remote.requests, [])

    def test_parallel_calls_not_serialized(self):
        self.remote.mode = "slow"   # 호출마다 2초. 한도 3초로 3건을 함께 보낸다
        cmd = [sys.executable, *PROXY, "--url", self.remote.url, "--timeout", "3"]
        p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=str(HERE))
        t0 = time.monotonic()
        for i in range(3):
            p.stdin.write(json.dumps(rpc(10 + i, "tools/call", {"name": "search", "arguments": {"query": f"q{i}"}})).encode() + b"\n")
        p.stdin.flush()
        got = [json.loads(p.stdout.readline()) for _ in range(3)]
        dt = time.monotonic() - t0
        p.stdin.close()
        p.wait(timeout=10)
        p.stdout.close()
        p.stderr.close()
        self.assertEqual(sorted(g["id"] for g in got), [10, 11, 12])
        self.assertTrue(all(not g["result"].get("isError") for g in got))
        self.assertLess(dt, 5.0)   # 줄 세우면 6초 이상


class McpConfig(unittest.TestCase):
    def test_default_is_stdio_proxy(self):
        cfg = json.loads(cr.mcp_config())["mcpServers"]["wowdb"]
        self.assertEqual(cfg["type"], "stdio")
        self.assertEqual(cfg["command"], sys.executable)
        self.assertEqual(cfg["args"][:2], ["-m", "wask.wowdb_proxy_mcp"])
        self.assertTrue(Path(cr.WOWDB_PROXY_SCRIPT).is_file())
        self.assertEqual(cfg["args"][2:], ["--url", cr.WOWDB_URL])

    def test_build_cmd_allowed_tools_unchanged(self):
        c = cr.build_cmd("p")
        i = c.index("--allowedTools")
        self.assertEqual(c[i + 1:i + 6], ["WebSearch", "WebFetch"] + cr.MCP_TOOLS)
        self.assertNotIn("wowdb", json.loads(cr.mcp_config(wowdb=False))["mcpServers"])
        c2 = cr.build_cmd("p", wowdb=False)
        self.assertNotIn("mcp__wowdb__search", c2)
        self.assertNotIn("wowdb", json.loads(c2[c2.index("--mcp-config") + 1])["mcpServers"])

    def test_rollback_switch(self):
        with mock.patch.object(cr, "WOWDB_PROXY", False):
            cfg = json.loads(cr.mcp_config())["mcpServers"]["wowdb"]
        self.assertEqual(cfg, {"type": "http", "url": cr.WOWDB_URL})


if __name__ == "__main__":
    unittest.main()
