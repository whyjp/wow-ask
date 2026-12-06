"""서비스 시작 파일(개발 체크아웃). 서비스 본체는 wask/service.py 다.

    python -X utf8 tools/wowf_ask/service.py --game-root "C:\\World of Warcraft\\_forever_"

스크립트 폴더(tools/wowf_ask)는 모듈 경로 맨 앞에 들어 `wask` 패키지를 찾는다. 이 파일은 그 시작 줄뿐이고 다른 논리가 없다
(test_wask_package.LauncherTest 가 모양을 고정한다). 설치 환경에는 이 파일이 없고 `wask` 명령이 같은 main 을 부른다(docs/36c 3.3.4).
"""
import sys

from wask.service import main

if __name__ == "__main__":
    sys.exit(main())
