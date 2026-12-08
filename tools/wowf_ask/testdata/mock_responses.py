"""모의 Responses 서버(docs/36g 6절 W2, 시험 자료). 127.0.0.1 임시 포트의 http.server. 실제 외부에 접속하지 않는다.

대본(script)은 요청 하나마다 꺼내 쓰는 단계 목록이다. 단계:
- {"events": [(event, data), …]}   200 text/event-stream 으로 SSE 를 보낸다. data 가 dict 면 JSON. ("", None) 은 주석 줄(`: ping`)
  "gap": 초(이벤트 사이 쉼), "stall": 초(마지막 이벤트 뒤 닫기 전 쉼), "cut": True(끝 이벤트 없이 닫는다는 뜻으로 대본을 쓴다)
- {"status": N, "body": {...}|str, "headers": {...}}   그 상태로 응답
- {"redirect": url}         307 Location
- {"drop": True}            응답 없이 연결을 끊는다
- {"delay": 초, ...}        응답 전에 기다린다(취소 시험). 다른 키와 함께 쓴다
대본이 바닥나면 500. 받은 요청은 `requests` 에 (헤더 dict(소문자), 본문 dict, 경로) 로 남는다. GET 은 `get_script` 에서 꺼낸다.
"""
from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def msg_item(text: str, mid: str = "msg_1") -> dict:
    return {"type": "message", "id": mid, "role": "assistant", "status": "completed",
            "content": [{"type": "output_text", "text": text, "annotations": []}]}


def call_item(call_id: str, name: str, args, fid: str | None = None, **extra) -> dict:
    return {"type": "function_call", "id": fid or ("fc_" + call_id), "call_id": call_id, "name": name,
            "arguments": args if isinstance(args, str) else json.dumps(args, ensure_ascii=False), "status": "completed", **extra}


def reasoning_item(enc: str = "ENC-1", rid: str = "rs_1") -> dict:
    return {"type": "reasoning", "id": rid, "summary": [], "encrypted_content": enc}


USAGE = {"input_tokens": 1200, "input_tokens_details": {"cached_tokens": 200}, "output_tokens": 300,
         "output_tokens_details": {"reasoning_tokens": 100}, "total_tokens": 1500}


def completed(*items, model: str = "gpt-test-sol", usage: dict | None = None, with_output: bool = True) -> list:
    """정상 스트림: created → (added·done)… → completed. with_output=False 면 completed 의 output 을 비운다(done 항목으로 조립하는지 본다)."""
    resp = {"id": "resp_1", "object": "response", "model": model, "status": "in_progress", "output": []}
    ev = [("response.created", {"type": "response.created", "response": resp})]
    for i, it in enumerate(items):
        ev.append(("response.output_item.added", {"type": "response.output_item.added", "output_index": i, "item": dict(it, status="in_progress")}))
        if it.get("type") == "message":
            ev.append(("response.output_text.delta", {"type": "response.output_text.delta", "output_index": i, "delta": "…"}))
        ev.append(("response.output_item.done", {"type": "response.output_item.done", "output_index": i, "item": it}))
    done = dict(resp, status="completed", output=list(items) if with_output else [], usage=usage or USAGE)
    ev.append(("response.completed", {"type": "response.completed", "response": done}))
    return ev


def failed(code: str, message: str = "x", *, partial=()) -> list:
    resp = {"id": "resp_1", "object": "response", "model": "gpt-test-sol", "status": "in_progress", "output": []}
    ev = [("response.created", {"type": "response.created", "response": resp})]
    for i, it in enumerate(partial):
        ev.append(("response.output_item.done", {"type": "response.output_item.done", "output_index": i, "item": it}))
    ev.append(("response.failed", {"type": "response.failed",
                                   "response": dict(resp, status="failed", error={"code": code, "message": message})}))
    return ev


def incomplete(*items, reason: str = "max_output_tokens") -> list:
    resp = {"id": "resp_1", "object": "response", "model": "gpt-test-sol", "status": "incomplete", "output": list(items),
            "incomplete_details": {"reason": reason}, "usage": USAGE}
    return [("response.created", {"type": "response.created", "response": dict(resp, status="in_progress", output=[])}),
            ("response.incomplete", {"type": "response.incomplete", "response": resp})]


class MockResponses:
    def __init__(self, script=(), get_script=()):
        self.script = list(script)
        self.get_script = list(get_script)
        self.requests: list = []
        self.lock = threading.Lock()
        mock = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def _plain(self, status: int, body, headers=None):
                raw = body if isinstance(body, bytes) else (body.encode("utf-8") if isinstance(body, str) else json.dumps(body).encode("utf-8"))
                self.send_response(status)
                for k, v in (headers or {}).items():
                    self.send_header(k, v)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(raw)))
                self.send_header("connection", "close")
                self.end_headers()
                self.wfile.write(raw)

            def _run(self, step):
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
                    self.send_header("location", step["redirect"])
                    self.send_header("content-length", "0")
                    self.send_header("connection", "close")
                    self.end_headers()
                    return
                if "events" in step:
                    self.send_response(200)
                    self.send_header("content-type", "text/event-stream")
                    self.send_header("connection", "close")
                    self.end_headers()
                    self.close_connection = True
                    try:
                        for ev, data in step["events"]:
                            if data is None:
                                self.wfile.write(b": ping\n\n")
                            else:
                                d = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False)
                                self.wfile.write(f"event: {ev}\ndata: {d}\n\n".encode("utf-8"))
                            self.wfile.flush()
                            if step.get("gap"):
                                time.sleep(step["gap"])
                        if step.get("stall"):
                            time.sleep(step["stall"])
                    except OSError:
                        pass
                    return
                self._plain(step.get("status", 500), step.get("body", {"error": {"code": None}}), step.get("headers"))

            def do_POST(self):
                n = int(self.headers.get("content-length") or 0)
                raw = self.rfile.read(n)
                try:
                    body = json.loads(raw.decode("utf-8"))
                except ValueError:
                    body = None
                with mock.lock:
                    mock.requests.append(({k.lower(): v for k, v in self.headers.items()}, body, self.path))
                    step = mock.script.pop(0) if mock.script else {"status": 500, "body": {"error": {"code": None}}}
                self._run(step)

            def do_GET(self):
                with mock.lock:
                    mock.requests.append(({k.lower(): v for k, v in self.headers.items()}, None, self.path))
                    step = mock.get_script.pop(0) if mock.get_script else {"status": 500, "body": {}}
                self._run(step)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.origin = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()
        return False
