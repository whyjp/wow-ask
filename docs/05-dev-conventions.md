# 05. 개발용 애드온 규약

## 위치/배포
- 소스: 이 repo `dev/<AddonName>/`(`dev/WowAsk`, 개발 전용 `dev/WowAskDevTools`). 개발 전용 애드온의 서버 쪽 수집기는 배포 서비스 패키지 `wask` 가 아니라 `tools/wowf_ask_dev/`(`wask_dev`)에 두고, 개발 실행기 `python -X utf8 -m wask_dev serve`(`tools/wowf_ask_dev` 폴더에서)로 서비스를 띄운다(`docs/11` 53절). 게임 폴더로는 `tools/addon_deploy.py` 가 링크(Windows 는 정션, 관리자 불필요) 또는 복사로 `AddOns\<AddonName>` 에 놓는다(`docs/36c` 14절).
- 폴더명 = TOC 파일명 (`<AddonName>/<AddonName>.toc`). CurseForge 매칭 패턴과 게임 모두 충족한다 (`02`).
- 접두 `GodJohnson*` 사용 금지 (CurseForge 업데이트가 덮어쓸 수 있음).

## TOC `[관찰: 갓존슨 TOC 관례]`
```
## Interface: 16001
## Title: ...
## Notes: ...
## Version: 0.0.1
## SavedVariables: <Addon>DB
## IconTexture: ...
```
- `Interface` 는 현재 클라이언트 값 **16001** (갓존슨은 `16001,120105` 쉼표 다중 지정). 빌드가 바뀌면 다시 확인한다.
- 한글 TOC/Lua 는 **UTF-8(BOM 없음 권장)**. 갓존슨 TOC도 UTF-8로 정상 읽힘(`utf-8-sig`).
- LoadOnDemand 데이터 애드온 분리 패턴: 대용량 데이터는 `## LoadOnDemand: 1` + `## Dependencies: 본체`. 와스크 애드온은 데이터 애드온을 두지 않는다(입력줄 이름 추천용 이름표 `Data/Names_*.lua` 만 본체 폴더에 두며, 서비스와 같은 로컬 DB 에서 빌드 때 뽑는 산출물이다, 계약 51절). 정적 데이터는 서비스 로컬 DB 에 있고 서비스가 슬롯 refs 에 채운다(계약 19.4). 데이터 애드온을 만들 일이 생기면 갓존슨 사례(`docs/03` 2-2절)에서 아래를 따른다.

  | 따를 것 | 따르지 않을 것 |
  |---|---|
  | 기능별 LoD 분할, 화면/질문을 열 때만 로드 | 키 이름 행(`["classID"]=`): 위치 인덱스 행(`{a,b,c}`)이 더 작다 |
  | 데이터 파일 머리말에 빌드·원천·"증명 아님" | 웹 사이트 사실을 손으로 옮기는 것: 고정 sha 원천과 생성기로만 만든다 |
  | 데이터 집합별 sources 문서(확인일, 건수, 추정 안 한 것) | |
  | 로딩 문구 → 다음 프레임 로드, 전투 중 지연, 색인은 시간 분할 | |
  | 공유 배열로 반복 좌표 줄이기 | |
- 전역 네임스페이스 1개만 사용 (갓존슨: `GJCompanion`), 슬래시 명령은 `SLASH_<ID>1` 관례.

## 테스트/검증
- 게임 내 `/reload`. 오류는 `Errors\` 덤프 및 `/gjerrors`(갓존슨 오류 포착). 오프라인 시험은 `python -X utf8 dev/WowAsk/tests/run_tests.py`(lupa 필요).
- 변경 후 `python -X utf8 tools/scan_addons.py` 로 TOC 파일목록-디스크 일치(누락 0) 확인.

## 경로 (서비스·MCP 코드)
- 서비스가 읽고 쓰는 경로는 `tools/wowf_ask/wask/wask_paths.py` 의 `Paths` 한 곳에서 계산한다. 런타임 모듈에서 저장소 루트를 위로 찾아 올라가거나(`.parent.parent`, `.parents[n]`) 저장소 하위 폴더(`data`, `dev`, `css`, `wiki`)를 직접 조합하지 않는다. `test_path_sources` 가 AST 로 검사하고, 허용은 파일 단위로 이유와 함께 둔다.
- 읽기 자원(코드와 같이 오는 것)과 쓰기 데이터(실행 중 바뀌는 것)를 가른다. 새 경로는 `Paths` 에 필드로 두고 둘 중 하나로 분류한다. 읽기 자원 폴더는 읽기 전용이어도 서비스가 돌아야 한다(`test_installed_layout`).
- MCP 자식 명령은 `wask_paths.mcp_command(이름, *인자)` 로만 만든다. 게임 폴더 기본 경로는 `wask_paths.resolve_game_root()`(환경 변수 `WOWF_GAME_ROOT`)만 쓴다. 자세한 위치 표는 `docs/36c-packaging.md` 5절.

## 원칙
KISS, 모듈 분리, 데이터와 로직 분리, 외부 코드 복사 시 라이선스 파일 동봉(갓존슨 `Licenses/` 방식 참고).
하네스(프롬프트, 범주, 답 정리)와 실행기(`tools/wowf_ask/wask/executors/`, CLI 인자·프로세스·원시 이벤트)는 가른다: 실행기는 하네스 모듈을 import 하지 않고, 프롬프트 접두 바이트를 바꾸는 변경은 해시 시험과 인자 골든 갱신 이유를 커밋 메시지에 적는다(`docs/11` 44절). `tools/wowf_ask` 에 모듈을 새로 만들면 답 캐시 epoch 의 재료 목록(`service.EPOCH_FILES`)이나 제외 목록(`service.EPOCH_EXCLUDED`, 이유 포함) 중 한 곳에 넣는다. `service.py` 에 저장 전 답을 바꾸는 함수를 더하면 `service.EPOCH_SERVICE_NAMES` 에 넣고, 저장 전 호출 순서·조립을 바꾸면 `CACHE_SCHEMA` 를 올린다(`docs/11` 45절, `test_cache_route`).
