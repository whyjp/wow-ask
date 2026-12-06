# 05. 개발용 애드온 규약 (초안)

상태: 아직 dev 애드온 없음. 아래는 이 PC에서 관찰한 사실에 기반한 **초안**이며 사용자와 협의해 확정한다.

## 위치/배포
- 소스: 이 repo `dev/<AddonName>/` (예정). 게임 폴더로는 **심볼릭 링크/정션 또는 복사 스크립트**로 연결 (`AddOns\<AddonName>`). 결정 필요: 링크 vs 복사 (`mklink /J` 는 관리자 불필요).
- 폴더명 = TOC 파일명 (`<AddonName>/<AddonName>.toc`). CurseForge 매칭 패턴과 게임 모두 충족한다 (`02`).
- 접두 `GodJohnson*` 사용 금지 (CurseForge 업데이트가 덮어쓸 수 있음). 예: `WowfDev*`.

## TOC `[관찰: 갓존슨 TOC 관례]`
```
## Interface: 16001
## Title: ...
## Notes: ...
## Version: 0.0.1
## SavedVariables: <Addon>DB
## IconTexture: ...
```
- `Interface` 는 현재 클라이언트 값 **16001** (갓존슨은 `16001,120105` 쉼표 다중 지정). 빌드 변화 시 재확인 (`06`).
- 한글 TOC/Lua 는 **UTF-8(BOM 없음 권장)**. 갓존슨 TOC도 UTF-8로 정상 읽힘(`utf-8-sig`).
- LoadOnDemand 데이터 애드온 분리 패턴: 대용량 데이터는 `## LoadOnDemand: 1` + `## Dependencies: 본체`.
- 전역 네임스페이스 1개만 사용 (갓존슨: `GJCompanion`), 슬래시 명령은 `SLASH_<ID>1` 관례.

## 테스트/검증
- 게임 내 `/reload`. 오류는 `Errors\` 덤프 및 `/gjerrors`(갓존슨 오류 포착). Lua 정적 검사: `luacheck` 도입 여부 결정 `[미검증]`.
- 변경 후 `python -X utf8 tools/scan_addons.py` 로 TOC 파일목록-디스크 일치(누락 0) 확인.

## 원칙
KISS, 모듈 분리, 데이터와 로직 분리, 외부 코드 복사 시 라이선스 파일 동봉(갓존슨 `Licenses/` 방식 참고).
하네스(프롬프트, 범주, 답 정리)와 실행기(`tools/wowf_ask/executors/`, CLI 인자·프로세스·원시 이벤트)는 가른다: 실행기는 하네스 모듈을 import 하지 않고, 프롬프트 접두 바이트를 바꾸는 변경은 해시 시험과 인자 골든 갱신 이유를 커밋 메시지에 적는다(`docs/11` 44절). `tools/wowf_ask` 에 모듈을 새로 만들면 답 캐시 epoch 의 재료 목록(`service.EPOCH_FILES`)이나 제외 목록(`service.EPOCH_EXCLUDED`, 이유 포함) 중 한 곳에 넣는다. `service.py` 에 저장 전 답을 바꾸는 함수를 더하면 `service.EPOCH_SERVICE_NAMES` 에 넣고, 저장 전 호출 순서·조립을 바꾸면 `CACHE_SCHEMA` 를 올린다(`docs/11` 45절, `test_cache_route`).
