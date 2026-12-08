"""모의 SIWC 인증 서버(docs/36g 6절 W3, 시험 자료). 127.0.0.1 임시 포트. 실제 외부에 접속하지 않는다.

경로별 대본(`scripts[path]`): 요청 하나마다 앞에서 꺼내는 {"status": N, "body": dict|str} 단계. 바닥나면 500.
받은 요청은 `requests` 에 (메서드, 경로, 헤더 dict(소문자), 폼 dict 또는 None) 로 남는다.
`id_token(...)` 은 서명 없는 JWT(헤더.본문.서명 자리)를 만든다(서명 검증을 하지 않는 현재 구현의 클레임 확인 시험용).
"""
from __future__ import annotations

import base64
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

TOKEN = "/api/accounts/oauth/token"
REVOKE = "/api/accounts/oauth/revoke"
AUTHORIZE = "/api/accounts/authorize"
MODELS = "/v1/models"
ISSUER = "https://auth.openai.com"
SCOPE = "chatgpt.tokens.use.direct email offline_access openid profile resource.invoke"


def _b64(d: dict) -> str:
    return base64.urlsafe_b64encode(json.dumps(d).encode("utf-8")).rstrip(b"=").decode("ascii")


def id_token(client_id: str, nonce: str, sub: str = "user-sub-1", iss: str = ISSUER, exp: float | None = None, email="tester@example.test") -> str:
    claims = {"iss": iss, "aud": client_id, "sub": sub, "nonce": nonce, "exp": int(exp if exp is not None else time.time() + 3600),
              "iat": int(time.time()), "email": email}
    return _b64({"alg": "RS256", "typ": "JWT"}) + "." + _b64(claims) + ".c2ln"


def token_body(access="acc-1", refresh="ref-1", idt=None, scope=SCOPE, expires_in=3600) -> dict:
    d = {"access_token": access, "token_type": "Bearer", "expires_in": expires_in, "scope": scope}
    if refresh is not None:
        d["refresh_token"] = refresh
    if idt is not None:
        d["id_token"] = idt
    return d


class MockOAuth:
    def __init__(self, scripts=None):
        self.scripts = {k: list(v) for k, v in (scripts or {}).items()}
        self.requests: list = []
        self.lock = threading.Lock()
        self.hooks: dict = {}          # 경로 → (폼) → 단계(대본 대신, 요청 값에 맞춰 답할 때)
        mock = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _answer(self, step):
                body = step.get("body", {})
                raw = body.encode("utf-8") if isinstance(body, str) else json.dumps(body).encode("utf-8")
                self.send_response(step.get("status", 500))
                if "location" in step:
                    self.send_header("location", step["location"])
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def _handle(self, method):
                path = self.path.split("?", 1)[0]
                form = None
                if method == "POST":
                    n = int(self.headers.get("content-length") or 0)
                    form = {k: v[0] for k, v in parse_qs(self.rfile.read(n).decode("utf-8"), keep_blank_values=True).items()}
                with mock.lock:
                    mock.requests.append((method, path, {k.lower(): v for k, v in self.headers.items()}, form))
                    hook = mock.hooks.get(path)
                    q = mock.scripts.get(path) or []
                    step = hook(form) if hook is not None else (q.pop(0) if q else {"status": 500, "body": {"error": "server_error"}})
                if step.get("delay"):
                    time.sleep(step["delay"])
                self._answer(step)

            def do_POST(self):
                self._handle("POST")

            def do_GET(self):
                self._handle("GET")

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.origin = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def of(self, path: str) -> list:
        return [r for r in self.requests if r[1] == path]

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()
        return False
