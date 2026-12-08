"""ACP(Agent Client Protocol) 로그인 클라이언트(docs/36e 4.3). `gemini.agy` 의 자동 로그인 한 가지만 한다.

`agy acp` 는 표준 입출력 위의 JSON-RPC 2.0 서버다(한 줄에 JSON 하나). 이 모듈은 그 위에서 **`initialize` 한 번과 `authenticate` 한 번**만 보낸다.
세션·프롬프트·파일 같은 다른 ACP 기능은 만들지 않는다. 프로세스를 띄우고 끝내는 일은 부르는 쪽(`agy_auth.AgyAuth`)이 한다.

- 보내는 것: `initialize{protocolVersion: 1, clientCapabilities: {}}` → 응답의 `authMethods` 에 `oauth-personal` 이 있으면
  `authenticate{methodId: "oauth-personal"}`. 다른 방식(`gemini-api-key` 등)은 고르지 않는다. agy 가 기본 브라우저를 직접 열고 로컬 콜백으로 끝을 받는다
  `[관찰 agy 1.5.26, 격리 홈]`. 인증 주소는 출력하지 않는다.
- 받는 것: 응답은 요청 id 로 맞춘다(다른 id 의 응답은 버린다). 알림(`id` 없는 `method`)은 버린다. 에이전트가 보낸 요청(`id` 와 `method`)에는
  `-32601`(method not found)로 답한다(답하지 않으면 에이전트가 기다릴 수 있다). JSON 이 아닌 줄, 잘린 줄, `LINE_MAX` 를 넘는 줄은 버린다.
- 남기는 것: 응답 원문·오류 문구는 어디에도 두지 않는다. 오류 응답은 숫자 코드와 "사용자 취소로 보이는가" 한 비트만 남긴다(`Reply`).
- 결과(`authenticate()` 의 반환): `ok`(authenticate 성공 응답) | `exited`(응답 전에 출력이 끝남: 자식 종료. 종료 코드는 부르는 쪽이 본다) |
  `stopped`(부르는 쪽의 취소) | `timeout`(전체 한도) | `auth_failed`(오류 응답) | `denied`(사용자가 브라우저에서 취소한 것으로 보이는 오류 응답) |
  `acp_unsupported`(initialize 가 한도 안에 오지 않음·오류·`oauth-personal` 없음·initialize 중 종료).
- 성공 응답의 모양(ACP 명세는 빈 객체), 소요 시간, 이미 로그인된 상태에서의 동작, 브라우저 취소 때의 오류 문구는 실제 로그인으로 확인하지 않았다 `[미검증]`.
"""
from __future__ import annotations

import json
import re
import threading
import time

PROTOCOL_VERSION = 1
OAUTH_METHOD = "oauth-personal"              # Google 개인 계정 로그인. 이 값만 보낸다
INIT_TIMEOUT_S = 20.0                        # initialize 응답 한도(넘으면 ACP 를 말하지 않는 것으로 본다)
LINE_MAX = 256 * 1024                        # 한 줄 상한(initialize 응답은 1.2KB 안팎 `[관찰]`)
METHOD_NOT_FOUND = -32601
POLL_S = 0.1

OK, EXITED, STOPPED, TIMEOUT = "ok", "exited", "stopped", "timeout"
AUTH_FAILED, DENIED, ACP_UNSUPPORTED = "auth_failed", "denied", "acp_unsupported"
CANCEL_HINT = re.compile(r"cancel|denied|access_denied|abort", re.I)


class Reply:
    """응답 하나. 성공이면 `result`(initialize 의 authMethods 판정에 쓴다), 오류면 숫자 코드와 취소 여부만 둔다."""
    __slots__ = ("ok", "result", "error_code", "cancel_like")

    def __init__(self, ok: bool, result=None, error_code=None, cancel_like=False):
        self.ok, self.result, self.error_code, self.cancel_like = ok, result, error_code, cancel_like


def _error_reply(err) -> Reply:
    err = err if isinstance(err, dict) else {}
    code = err.get("code") if isinstance(err.get("code"), int) and not isinstance(err.get("code"), bool) else None
    text = " ".join(str(err.get(k) or "") for k in ("message", "data"))[:2048]
    return Reply(False, error_code=code, cancel_like=bool(CANCEL_HINT.search(text)))


class Channel:
    """자식 하나의 stdin·stdout(바이너리 파이프) 위의 JSON-RPC 통로. `start()` 가 읽기 스레드를 띄운다."""

    def __init__(self, stdin, stdout):
        self._in, self._out = stdin, stdout
        self._next = 0
        self._replies: dict = {}
        self._waiting: set = set()
        self._eof = False
        self._cond = threading.Condition()
        self._wlock = threading.Lock()
        self.reader: threading.Thread | None = None
        self.answered = 0                     # 에이전트 요청에 -32601 로 답한 수(시험용)

    def start(self, name="wask-acp-read") -> None:
        self.reader = threading.Thread(target=self._read, daemon=True, name=name)
        self.reader.start()

    # ---------- 쓰기 ----------
    def _send(self, msg: dict) -> bool:
        data = (json.dumps(msg, separators=(",", ":")) + "\n").encode("utf-8")
        with self._wlock:
            try:
                self._in.write(data)
                self._in.flush()
                return True
            except Exception:                 # 자식이 끝났거나 닫혔다: 기다리는 쪽이 EOF 로 판정한다
                return False

    def request(self, method: str, params: dict) -> int:
        with self._cond:
            self._next += 1
            rid = self._next
            self._waiting.add(rid)
        self._send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})
        return rid

    def close(self) -> None:
        """stdin 을 닫는다(agy acp 는 EOF 에 곧바로 종료 코드 0 으로 끝난다 `[관찰 agy 1.5.26]`)."""
        with self._wlock:
            try:
                self._in.close()
            except Exception:
                pass

    # ---------- 읽기 ----------
    def _read(self) -> None:
        skipping = False
        try:
            while True:
                raw = self._out.readline(LINE_MAX + 1)
                if not raw:
                    break
                whole = raw.endswith(b"\n")
                if skipping:                  # 상한을 넘은 줄의 나머지
                    skipping = not whole
                    continue
                if len(raw) > LINE_MAX and not whole:
                    skipping = True
                    continue
                self._dispatch(raw)
        except Exception:
            pass
        finally:
            with self._cond:
                self._eof = True
                self._cond.notify_all()

    def _dispatch(self, raw: bytes) -> None:
        try:
            msg = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return
        if not isinstance(msg, dict):
            return
        if "method" in msg:
            if "id" in msg and msg["id"] is not None:          # 에이전트 → 클라이언트 요청: 지원하지 않는다고 답한다
                self.answered += 1
                self._send({"jsonrpc": "2.0", "id": msg["id"], "error": {"code": METHOD_NOT_FOUND, "message": "method not found"}})
            return                                              # 알림은 버린다
        rid = msg.get("id")
        if isinstance(rid, bool) or not isinstance(rid, int):
            return
        if "error" in msg:
            reply = _error_reply(msg.get("error"))
        elif "result" in msg:
            reply = Reply(True, result=msg.get("result"))
        else:
            return
        with self._cond:
            if rid in self._waiting:                            # 보낸 요청의 응답만(한 번만) 받는다
                self._waiting.discard(rid)
                self._replies[rid] = reply
                self._cond.notify_all()

    def wait(self, rid: int, until: float, stop: threading.Event):
        """요청 `rid` 의 응답을 기다린다. 돌려주는 것: `Reply` | STOPPED | EXITED | TIMEOUT.
        취소를 가장 먼저 본다(취소가 자식을 끝내 생긴 EOF 를 종료로 읽지 않는다)."""
        with self._cond:
            while True:
                if stop.is_set():
                    return STOPPED
                if rid in self._replies:
                    return self._replies.pop(rid)
                if self._eof:
                    return EXITED
                left = until - time.monotonic()
                if left <= 0:
                    return TIMEOUT
                self._cond.wait(min(POLL_S, left))


def offers_oauth(result) -> bool:
    """initialize 결과의 `authMethods` 에 `oauth-personal` 이 있는가."""
    methods = result.get("authMethods") if isinstance(result, dict) else None
    return isinstance(methods, list) and any(isinstance(m, dict) and m.get("id") == OAUTH_METHOD for m in methods)


def authenticate(channel: Channel, *, deadline: float, stop: threading.Event, init_timeout: float = INIT_TIMEOUT_S) -> str:
    """initialize → authenticate(oauth-personal) 한 번. `deadline` 은 `time.monotonic()` 기준 전체 한도다. 결과 코드는 모듈 설명을 본다."""
    rid = channel.request("initialize", {"protocolVersion": PROTOCOL_VERSION, "clientCapabilities": {}})
    got = channel.wait(rid, min(deadline, time.monotonic() + init_timeout), stop)
    if got == STOPPED:
        return STOPPED
    if got == TIMEOUT:
        return TIMEOUT if time.monotonic() >= deadline else ACP_UNSUPPORTED
    if got == EXITED or not got.ok or not offers_oauth(got.result):
        return ACP_UNSUPPORTED
    rid = channel.request("authenticate", {"methodId": OAUTH_METHOD})
    got = channel.wait(rid, deadline, stop)
    if isinstance(got, str):
        return got
    if got.ok:
        return OK
    return DENIED if got.cancel_like else AUTH_FAILED
