"""모의 Messages 서버(docs/36e 8.3, 시험 자료). 127.0.0.1 임시 포트의 http.server. 실제 외부에 접속하지 않는다.

대본(script)은 요청 하나마다 꺼내 쓰는 단계 목록이다. 단계:
- {"reply": {...}}          200 과 Messages 응답 본문(아래 도우미로 만든다)
- {"status": N, "body": {...}, "headers": {...}}   그 상태로 응답
- {"redirect": url}         307 Location
- {"drop": True}            응답 없이 연결을 끊는다
- {"delay": 초, ...}        응답 전에 기다린다(취소 시험). 다른 키와 함께 쓴다
대본이 바닥나면 500. 받은 요청은 `requests` 에 (헤더 dict(소문자), 본문 dict) 로 남는다.
"""
from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def text_block(text: str) -> dict:
    return {"type": "text", "text": text}


def tool_use(tid: str, name: str, inp: dict) -> dict:
    return {"type": "tool_use", "id": tid, "name": name, "input": inp}


def reply(*blocks, stop_reason: str | None = None, model: str = "claude-haiku-5-5", usage: dict | None = None) -> dict:
    has_tool = any(b.get("type") == "tool_use" for b in blocks)
    return {"id": "msg_mock", "type": "message", "role": "assistant", "model": model, "content": list(blocks),
            "stop_reason": stop_reason or ("tool_use" if has_tool else "end_turn"),
            "usage": usage or {"input_tokens": 1000, "output_tokens": 200, "cache_creation_input_tokens": 0,
                               "cache_read_input_tokens": 0}}


class MockMessages:
    def __init__(self, script=()):
        self.script = list(script)
        self.requests: list = []
        self.lock = threading.Lock()
        mock = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                n = int(self.headers.get("content-length") or 0)
                raw = self.rfile.read(n)
                try:
                    body = json.loads(raw.decode("utf-8"))
                except ValueError:
                    body = None
                with mock.lock:
                    mock.requests.append(({k.lower(): v for k, v in self.headers.items()}, body, self.path))
                    step = mock.script.pop(0) if mock.script else {"status": 500, "body": {"type": "error"}}
                if step.get("delay"):
                    time.sleep(step["delay"])
                if step.get("drop"):
                    self.close_connection = True
                    try:
                        self.connection.shutdown(2)
                    except OSError:
                        pass
                    return
                if "redirect" in step:
                    self.send_response(307)
                    self.send_header("Location", step["redirect"])
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                status = step.get("status", 200)
                payload = step.get("reply") if "reply" in step else step.get("body", {})
                data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                try:
                    self.send_response(status)
                    for k, v in (step.get("headers") or {}).items():
                        self.send_header(k, v)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                except OSError:
                    pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.origin = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def push(self, *steps) -> None:
        with self.lock:
            self.script.extend(steps)

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()
