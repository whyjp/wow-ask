"""대시보드(FE 전용) 포트 선택(docs/36c 10절, 14.8). 표준 라이브러리만. 다른 우리 모듈을 import 하지 않는다.

서비스의 포트는 서비스와 FE(대시보드·창·트레이)가 연결하는 데만 쓴다. 애드온과 게임은 포트가 아니라 로그 프레임과 슬롯 폴더로 통신한다.
그래서 포트는 고정이 아니다: 기본(`auto`)은 `127.0.0.1` 의 18000 부터 1씩 올리며 실제로 bind 에 성공한 첫 소켓이다(18000번대가 모두 점유되면
19000번대로 이어서 19999 까지 시도한다). 로컬에서 실행마다 바뀌는 것이
정상이고, FE 는 상태 파일(`service_info`)이나 시작 로그의 주소로 포트를 안다.

검사하고 나중에 bind 하는 방식은 그 사이 다른 프로그램이 포트를 가져갈 수 있어 쓰지 않는다: bind 에 성공한 소켓을 그대로 서비스에 넘긴다.
"""
from __future__ import annotations

import os
import socket

HOST = "127.0.0.1"
AUTO = "auto"
FIRST_PORT = 18000
LAST_PORT = 19999        # 18000~18999 를 먼저, 모두 점유면 19000~19999 로 이어지는 연속 탐색


class PortUnavailable(OSError):
    """대시보드 포트를 얻지 못했다(고정 포트가 사용 중이거나 자동 범위가 모두 사용 중)."""


def parse_port_arg(value) -> "str | int":
    """`--dashboard-port` 값: `auto`(기본) | 0(OS 가 고르는 임시 포트, 시험용) | 1~65535(고정)."""
    if isinstance(value, int) and not isinstance(value, bool):
        n = value
    else:
        text = str(value).strip().lower()
        if text == AUTO:
            return AUTO
        try:
            n = int(text)
        except ValueError:
            raise ValueError(f"포트는 auto 또는 0~65535 의 숫자여야 합니다: {value!r}") from None
    if not 0 <= n <= 65535:
        raise ValueError(f"포트는 auto 또는 0~65535 의 숫자여야 합니다: {value!r}")
    return n


def _bind(port: int, host: str) -> socket.socket:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if os.name == "nt":
            s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)   # 다른 프로세스가 같은 포트를 함께 쓰지 못하게 한다
        s.bind((host, port))
    except OSError:
        s.close()
        raise
    return s


def acquire(spec: "str | int" = AUTO, host: str = HOST, first: "int | None" = None, last: "int | None" = None) -> socket.socket:
    """bind 된(아직 listen 하지 않은) 소켓. auto 는 first..last 를 차례로 시도해 처음 성공한 것, 숫자는 그 포트(0 은 임시 포트).
    얻지 못하면 PortUnavailable. 소켓을 닫는 책임은 받은 쪽에 있다."""
    spec = parse_port_arg(spec)
    first, last = FIRST_PORT if first is None else first, LAST_PORT if last is None else last
    if spec != AUTO:
        try:
            return _bind(spec, host)
        except OSError as ex:
            raise PortUnavailable(f"대시보드 포트 {spec} 를 쓸 수 없습니다(사용 중이거나 권한 없음): {ex}") from ex
    for port in range(first, last + 1):
        try:
            return _bind(port, host)
        except OSError:
            continue                         # 사용 중이거나 이 PC 가 막아 둔 포트(Windows 제외 범위): 다음 포트
    raise PortUnavailable(f"대시보드 포트 {first}~{last} 가 모두 사용 중입니다. 서비스를 더 끄거나 --dashboard-port 로 다른 포트를 지정하세요")
