"""시험용 네트워크 가드: 127.0.0.1·localhost 밖으로의 이름 해석과 접속을 막는다(시험 자료).

`install()` 은 `socket.getaddrinfo`·`socket.create_connection` 을 감싸 루프백이 아닌 호스트면 `OSError("net_guard")` 를 내고 `blocked` 에 남긴다.
OpenAI·auth.openai.com 등 실제 외부로의 호출(DNS 포함)이 시험에서 0회라는 근거로 쓴다.
"""
from __future__ import annotations

import socket

LOOPBACK = ("127.0.0.1", "localhost", "::1")
blocked: list = []
_orig: dict = {}


def _ok(host) -> bool:
    h = host.decode() if isinstance(host, bytes) else str(host)
    return h in LOOPBACK


def install() -> None:
    if _orig:
        return
    _orig["gai"], _orig["cc"] = socket.getaddrinfo, socket.create_connection

    def gai(host, *a, **kw):
        if host is not None and not _ok(host):
            blocked.append(str(host))
            raise OSError("net_guard: blocked " + str(host))
        return _orig["gai"](host, *a, **kw)

    def cc(address, *a, **kw):
        if not _ok(address[0]):
            blocked.append(str(address[0]))
            raise OSError("net_guard: blocked " + str(address[0]))
        return _orig["cc"](address, *a, **kw)
    socket.getaddrinfo, socket.create_connection = gai, cc


def uninstall() -> None:
    if _orig:
        socket.getaddrinfo, socket.create_connection = _orig.pop("gai"), _orig.pop("cc")
