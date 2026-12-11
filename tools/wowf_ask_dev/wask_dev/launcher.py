"""개발 실행기: `python -X utf8 -m wask_dev serve [서비스 옵션 …]` (tools/wowf_ask_dev 폴더에서).

개발 확장(NPC 이름 수집 계약 43, 한국어 이름 워머 계약 52)의 시작 훅을 `wask.service.EXTENSIONS` 에 넣고, `python -m wask serve` 와 같은 진입(`wask.cli.cmd_serve`)을
같은 인자로 부른다. 이 실행기로 뜬 서비스만 개발 수집기를 갖는다(실행기가 스위치다). `python -m wask serve` 는 이 패키지를 읽지 않는다.
"""
from __future__ import annotations

import sys

PROG = "wask_dev serve"
USAGE = ("사용법: python -X utf8 -m wask_dev serve [서비스 옵션 …]   (tools/wowf_ask_dev 폴더에서. 옵션은 `python -m wask serve --help` 와 같다)\n"
         "개발 수집기(NPC 이름 수집, 한국어 이름 워머)를 붙인 서비스를 띄운다. 예: python -X utf8 -m wask_dev serve --dashboard-port 18001")


def register() -> None:
    """개발 확장의 시작 훅을 서비스의 시작 훅 목록에 넣는다(두 번 불러도 한 번만)."""
    import wask.service as service
    from wask_dev.extension import start_hook
    if start_hook not in service.EXTENSIONS:
        service.EXTENSIONS.append(start_hook)


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] != "serve":
        print(USAGE)
        return 0 if argv and argv[0] in ("-h", "--help") else 2
    import wask.cli as cli
    register()
    return cli.cmd_serve(argv[1:], prog=PROG)


if __name__ == "__main__":
    raise SystemExit(main())
