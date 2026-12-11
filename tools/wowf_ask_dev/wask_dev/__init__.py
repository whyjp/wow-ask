"""wask 개발 도구 패키지(배포하지 않는다): 개발 PC 에서만 쓰는 서비스 쪽 수집기와 그 실행기.

제품 패키지 `wask`(tools/wowf_ask/wask/)는 이 패키지를 모른다. 의존은 한 방향이다: `wask_dev` 가 `wask` 를 가져오고, 서비스 확장 지점(`wask.extensions`,
`wask.service.EXTENSIONS`)으로만 서비스에 붙는다. wheel·sdist 에는 들어가지 않는다(pyproject 의 목록에 이 폴더가 없다).

    cd tools/wowf_ask_dev
    python -X utf8 -m wask_dev serve [서비스 옵션 …]        # 개발 수집기를 붙인 서비스(`python -m wask serve` 와 같은 옵션). 실행기가 스위치다
    python -X utf8 -m wask_dev.warm_names --request items,spells,quests   # 워머 요청 파일 두기
    python -X utf8 -m wask_dev.npc_names                                   # NPC 이름 수집 상태

개발 체크아웃에서 `wask` 를 찾도록 이웃 폴더 `tools/wowf_ask` 를 모듈 경로에 둔다(이미 있으면 그대로).
"""
import sys
from pathlib import Path

_WASK_CODE = Path(__file__).resolve().parent.parent.parent / "wowf_ask"
if (_WASK_CODE / "wask" / "__init__.py").is_file() and str(_WASK_CODE) not in sys.path:
    sys.path.insert(1 if sys.path else 0, str(_WASK_CODE))      # 현재 폴더(sys.path[0])의 모듈이 먼저고, 설치된 wask 보다는 이 체크아웃이 먼저다
