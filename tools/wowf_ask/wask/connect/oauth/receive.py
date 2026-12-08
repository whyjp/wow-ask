"""코드 받기(docs/36e 3.2): 루프백 리스너. `127.0.0.1` 에만 묶고 콜백 경로 요청 하나만 받은 뒤 닫는다(5분 한도). 표준 라이브러리만.

- `LoopbackReceiver(path, ports=(0,))`: ports 를 앞에서부터 묶어 본다(0 은 OS 가 고르는 빈 포트). 모두 점유면 `PortUnavailable`.
  리다이렉트 주소는 `http://127.0.0.1:<포트><path>` 다(`localhost` 로 쓰지 않는다).
- 콜백 경로가 아닌 요청은 404 로 답하고 받은 것으로 치지 않는다. 받은 쿼리(값 하나씩)는 `wait()` 가 돌려준다. 쿼리 값을 로그에 쓰지 않는다.
- 브라우저에 보이는 문구는 고정 HTML 한 줄이다(받은 값을 되비추지 않는다).
"""
from __future__ import annotations

import socket
import socketserver
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlsplit

HOST = "127.0.0.1"
TIMEOUT_S = 300.0
PAGE_OK = "<!doctype html><meta charset=utf-8><title>wask</title><p>로그인 응답을 받았습니다. 이 창을 닫아도 됩니다.</p>"


class PortUnavailable(OSError):
    pass


class _Server(HTTPServer):
    """점유된 포트에 겹쳐 묶지 않는다(Windows 의 SO_REUSEADDR 는 남의 포트에도 묶이므로 끄고, 가능하면 독점 묶기)."""
    allow_reuse_address = False

    def server_bind(self):
        excl = getattr(socket, "SO_EXCLUSIVEADDRUSE", None)
        if excl is not None:
            self.socket.setsockopt(socket.SOL_SOCKET, excl, 1)
        socketserver.TCPServer.server_bind(self)          # HTTPServer.server_bind 의 이름 역조회(getfqdn)를 하지 않는다
        self.server_name, self.server_port = HOST, self.server_address[1]


class LoopbackReceiver:
    def __init__(self, path: str = "/auth/callback", ports=(0,), timeout_s: float = TIMEOUT_S, clock=time.monotonic):
        self.path = path
        self.timeout_s = float(timeout_s)
        self.clock = clock
        self._got = threading.Event()
        self._params: dict | None = None
        self._closed = False
        recv = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                u = urlsplit(self.path)
                if u.path != recv.path or recv._got.is_set():
                    self.send_response(404)
                    self.send_header("content-length", "0")
                    self.end_headers()
                    return
                q = parse_qs(u.query, keep_blank_values=True)
                recv._params = {k: v[0] for k, v in q.items() if len(v) == 1}
                raw = PAGE_OK.encode("utf-8")
                self.send_response(200)
                self.send_header("content-type", "text/html; charset=utf-8")
                self.send_header("content-length", str(len(raw)))
                self.send_header("cache-control", "no-store")
                self.end_headers()
                self.wfile.write(raw)
                recv._got.set()

        last = None
        self.server = None
        for p in ports:
            try:
                self.server = _Server((HOST, int(p)), Handler)
                break
            except OSError as e:
                last = e
        if self.server is None:
            raise PortUnavailable(type(last).__name__ if last else "no port")
        self.port = self.server.server_address[1]
        self.redirect_uri = f"http://{HOST}:{self.port}{path}"
        self._t0 = clock()
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True,
                                       name="wask-oauth-recv")
        self.thread.start()

    def wait(self, stop: threading.Event | None = None) -> dict | None:
        """콜백 쿼리(dict) 또는 None(시간 초과·닫힘·stop). 받든 못 받든 리스너를 닫는다."""
        try:
            while not self._got.wait(0.1):
                if self._closed or (stop is not None and stop.is_set()) or self.clock() - self._t0 > self.timeout_s:
                    return None
            return dict(self._params or {})
        finally:
            self.close()

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self.server.shutdown()
        except Exception:
            pass
        try:
            self.server.server_close()
        except Exception:
            pass
