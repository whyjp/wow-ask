# 13. 백로그

열린 항목만 적는다. 끝난 일은 git 이력에 있다.

## 성능: 응답 시간
- 정책: 한 번의 도우미 호출이 60초를 넘으면 실제 시간 초과로 처리한다(애드온 폴링 한계 60초 유지). 대기 시간을 늘리지 않는다.
- 프롬프트 지시("도구 호출 3라운드 이내", `--effort low`)로는 시간이 줄지 않는다 `[측정]`(같은 질문 1회씩, 단일 시행이라 분산이 큼). 줄이는 수단은 사전 조회(`prefetch.py`, 계약 23)와 도구 응답 크기 제한이다.
- 열린 후보: 접속(`HELLO`) 직후 현재 레벨 구간의 프리셋 답을 미리 계산해 캐시를 예열한다(첫 클릭 즉시 응답). `[관찰]` 코드에 예열 경로가 없다.
- LLM 제외 지연의 구성과 나머지 후보(답 정리 단계 빠른 폴링, 슬롯 쓰기 축소)는 [20](20-performance.md) 0.2절이다.

## 에이전트 세션과 CLI 기동 비용 (조사 [32](32-agent-session-and-boot-cost-research.md))
- 기동은 모델 턴마다가 아니라 질의(프로세스)마다 한 번 든다. 실서비스 25건에서 기동 중앙값 1.22초(전체의 5.9%) `[관찰]`.
- 구현됨: `result` 이벤트에서 바로 반환(`WOWF_RESULT_RETURN=0` 으로 끔), 기동 계측(질의 기록 `timing` 의 선택 키, `docs/11` 30절). 계측 표시는 대시보드에 아직 없고 MCP 서버별 연결 시각도 없다.
- 결정: 예비 프로세스는 게임 실행 중에만 유지한다(A3). 제공자 후보에 Antigravity CLI 를 둔다(A5, 설치·측정·평가는 별도 승인). 게임 실행 감지 방식은 설계 후보만 있다(docs/32 5.2).
- 미결정: 예비 프로세스(웜 스탠바이) 파일럿의 실행 여부와 시점(A2), 질의별 인자를 프로세스 인자에서 빼는 실험(A4), `DISABLE_AUTOUPDATER` 로 CLI 갱신 시점을 앱이 관리할지(A6). docs/32 7.5, 7.6.
- Rust `AgentSession`·Supervisor와 단일 실행 파일 MCP 는 Rust 보류에 따라 같이 보류다.

## 배포와 FE 실행 형태 (근거 [33](33-distribution-and-fe-shell.md), 진행판 [36](36-public-beta-plan.md))
- 결정: 설치 대상은 일반 플레이어까지. 배포는 uv tool(서비스는 Python 유지), FE는 pywebview 네이티브 창 + 트레이(폴백은 `--app` 창, 탭). Rust 전환·npm 배포·Tauri 는 보류한다(재검토 조건은 33의 6절). 구독 로그인은 별건([22](22-subscription-login-and-rust.md), [36b](36b-login.md)).
- 남은 단계(33의 5절 R1~R8 중): R5 `wask update` 와 롤백(36의 P4d), R7 README·랜딩페이지와 R8 PyPI 공개(36의 P7, 공개 전 점검 33의 7.2절).
- 병행: 구독 로그인 쓰기 API 전에 쓰기 API 보안 W1~W7을 릴리스 HTTP에 적용한다(22의 5.2, 36의 P5a).

## 클래식 대 포에버 정합성 비교·보강 (지속)
- 목적: 기반 데이터(로컬 DB, QuestieDB, 갓존슨, wago)는 클래식 기반이라 포에버와 다른 곳이 있다. 그 차이를 계속 비교해 채워 정합성을 높인다. 이것이 위키의 존재 이유다(`wiki/README.md`).
- 대상: 퀘스트(목표문, 시작·완료 NPC, 선행, 보상), NPC(위치, 이름, 순찰), 지역·지명(이름, 레벨대, 하위 지역), 아이템·보상, 진행 조건(단독 진행, 연출 중 NPC 상태 등).
- 비교 방법: 같은 id 를 로컬 DB, forever-db, QuestieDB 포에버 계층, wago 클라이언트 표, 클래식 기준 자료(인벤 등)와 읽기 전용으로 대조한다. 로컬 DB 는 QuestieDB 로 만들었고 forever-db 에도 questie 가 들어 있어 일치만으로는 독립 확인이 아니다.
- 항목 추가 절차: `wiki/README.md` 의 포에버 차이 항목 작성법(`forever` 블록, `build.py build --curated`). 현재 비교 현황 표는 `wiki/guides/forever-differences.md`.
- 등급: `verified`(원천 확인), `community`, `conflict`, `unverified`. 사용자 인게임 관찰은 먼저 `unverified` 로 받고, 원천으로 확인되면 항목을 고쳐 등급을 올린다.
- 값 교정이 필요하면(메모가 아니라 값 자체를 바꿔야 할 때) 사용자 승인과 감사 표가 있는 `override_policy.json` 경로로 따로 처리한다(`docs/14` 19절).
- 갱신 때 재확인: 데이터를 새로 받거나 빌드를 올릴 때 위키의 포에버 차이 항목이 아직 맞는지 본다(`docs/30` 3.1절).
- [ ] NPC 스폰: 야전 지휘관 팔란다르(NPC 221471, 그늘숲) 부재 보고는 `community` 메모 `npc-221471-not-spawned`(`wiki/guides/forever-npc-spawns.md`, `docs/14` 35.8)로만 전달한다. 게임 안 재확인이나 원천(포에버 데이터 갱신, 운영진 공지)이 나오면 등급과 문장을 고친다. 같은 델타 층 NPC 의 부재 보고를 더 찾는 일도 이 항목이다.

## 연퀘(퀘스트 시리즈) 후속 (`docs/14` 36절)
- 게임에서 확인할 것 `[미검증]`: 253(장의사의 신부) 시리즈 15단계 순서가 포에버에서도 같은지, 일일·주간 퀘스트가 모두 `repeatable` 로 표시됐는지.
- 후속 과제: ① 허브 퀘스트(783 처럼 후속이 수십 개)는 시리즈 대신 '주요 갈래'만 고르는 규칙(보상 아이템이 있는 꼬리 우선 등) ② 평판·소지 아이템 시작 조건 원천 확보(QuestieDB `requiredMinRep` 등 적재) ③ 자동 도출 시리즈와 포에버 실제 순서가 다른 연퀘는 위키 `chain` 블록으로 올린다 ④ `progress.py` 의 진행 사실(체인 완료 N/M)을 시리즈 응답에도 만들지 검토.

## 탈것 비용 감사 후속 (`docs/14` 37절)
- [ ] 게임 안 확인 한 번(사용자): 타기 교관 창의 초급 타기 가격과 탈것 상인 창(흑마 마구 가격, 첫 탈것 퀘스트). 결과로 `wiki/guides/forever-mount-costs.md` 의 `riding-fee-forever`(지금 `community`: 웹 자료 넷, 100골드·할인 90골드, 추가 색상 20골드) 등급을 올린다. 사용자는 레벨 40 이 되면 확인한다.
- [ ] 검은 전투 탈것 명예 계급 요구(클라이언트 0, Wowhead 툴팁 11): 사용자 승인 시 `override_policy.json` 에 큐레이션 규칙(감사 행 포함)을 추가해 18241~18248 에 채운다. 지금은 위키 메모 `black-war-mount-rank`(`conflict`)로만 전달한다.
- [ ] 클라이언트 표에 없는 서버 측 구매 요구(계급, 평판) 전수 검사: 예 겨울빙호 고삐 13086 의 `MinFactionID` 0.
- [ ] `local_catalog kind=mount` 에 아이템 허용 종족(`ItemSparse.AllowableRace`) 저장·필터: 호드 조회에 얼라이언스 검은 전투군마가 나온다.
- [ ] 근거 검사(`grounding.py`) 제안: 답 문장의 '확인하지 못했다' 류 표현과 같은 응답의 값 있는 키(`forever_note` 등)를 대조해 '근거가 있는데 확인 못 했다고 말하는' 오류를 표시한다. 일반 규칙으로 만들 방법을 먼저 정한다.
- [ ] wowf.io(`wowf_io_lookup`, 질문별 소량 조회) 사용 기록 관찰: 질의 로그에서 호출 빈도와 지연을 보고, 허용 경로 목록을 넓힐지 정한다. 대량 수집은 하지 않는다(`NOTICE.md`).

## 기능
- wowdb 참조(스펠/아이템/퀘스트 ID) 기반 한글 이름·아이콘·값 표시 (진행 중, `docs/11` 13절)
- 매크로 제안, 장비 비교
- 후속 질문에 확장 정리(report) 맥락 전달(스레드 메모리에는 게임에 보낸 3줄 요약만 들어간다)

## 지역 퀘스트 경험치 합계 후속 (`docs/14` 31절)
- 게임에서 확인할 것 `[미검증]`: 도구가 말한 퀘스트 보상 경험치가 실제 지급량과 같은지(특히 classic 단독 997건과 레벨 감쇠 50% 바닥), `xpc`/`xpm` 전송이 실제로 읽히는지, 최대 레벨(60?)에서 퀘스트 경험치가 0 인지.
- 후속 과제: ① 휴식 경험치와 경험치 버프(침낭 Well-Rested 등)를 합계에 곱하기(휴식 경험치는 아래 절) ② 레벨별 필요 경험치 표 확보(지금은 클래식 표 `LEVEL_XP` 가 `[미검증]`) ③ 그룹·던전·정예 퀘스트를 거르기(QuestieDB `questFlags`, `specialFlags` 적재, 지금은 `leveling_route.FLAG_GAP` 으로 알린다) ④ 지역을 가로지르는 체인의 선행을 지역 밖까지 따라가기 ⑤ `QUEST_HARNESS` 는 994/1000자라 퀘스트 범주 전용 한 문장을 더하려면 앞 항목을 줄이고 골든(`test_categories_golden.json`)을 갱신해야 한다 ⑥ 퀘스트 경험치가 없는 1,616개(25%) 채우기(갓존슨 `QuestGuide.lua` 등 확인).

## 퀘스트 경험치 예상 후속 (`docs/14` 42절)
- 휴식 경험치: 애드온이 `GetXPExhaustion` 을 새 메타 키 `xpr` 로 보내고 서비스가 `--xp-rest` 로 넘기면 `xp_estimate` 가 처치 경험치에 더한다.
  계산 함수는 이미 `rested` 를 받는다.
  고칠 곳은 `Meta.lua`, Lua 시험, `service.META_KEYS`·`validate_meta`·`cache_sig`·`local_mcp_for`, `local_mcp` 인자, `prefetch`, `eval_state`, `docs/11` 32절, 애드온 README 다.
- `local_zone_xp` 순위에 처치 경험치 더하기: 지역 질문("경험치 가장 좋은 퀘스트")은 보상 경험치 순이다.
  `quests[]` 에 퀘스트별 처치 경험치 예상을 더하면 응답 바이트가 바뀌므로 `test_zone_xp` 의 응답 비교를 함께 고친다.
- 게임에서 확인할 것 `[미검증]`: 휴식 상태가 아닐 때 몹 1마리 처치 경험치가 `per_kill` 범위와 같은지(포에버 처치 배율), 우두머리(rank 3) 처치 경험치가 2배인지.

## 순찰(로밍) NPC 후속 (`docs/14` 29절)
남은 일(우선순위 순):
1. `autolink.py`의 `{g:ID}` 핀과 `local_route`/`local_distance`의 `{npc}` 지점이 순찰 NPC 에서 정적 spawn 한 점을 쓴다. 경로 대표 점 또는 가장 가까운 경로 점으로 바꿀지 결정.
2. 웹 확인(Aside 위임): 관찰 좌표가 필요한 퀘스트 NPC 8명(5082, 10182, 11625, 11626, 15563, 15570, 15576, 15895), forever-db `nyi` 의미(311개 판매 쌍), 델타 NPC rank 1,097건과 레벨 ±1. 결과로 확정되면 `value_overrides`에 원본값을 남기며 정책 규칙을 더한다.
3. 에스코트형 NPC(예: 467 데피아즈단 변절자, 경로 데이터 없음)는 별도 설계가 필요하다. 수락 후 이동하는 경로는 원천에 없다. 퀘스트 진행 중 대상(목표 NPC)의 애드온 쪽 표시는 범위 밖.
4. 순환/왕복 판정의 애매한 구간(겹침 0.4~0.8, 84경로)과 550처럼 100점 상한으로 솎은 경로의 모양은 관찰로 확인한다.
5. 경로 없는 순찰·무작위 이동 NPC(경로가 원천에 없는 것)는 알 수 없다. 사용자 관찰 좌표가 쌓이면 `roaming.py check` 로 경로 위 여부를 보고 경로 보강 후보로 모은다.

## 점수 못 올린 문항 후속: 4-4, 5번 (근거 `docs/results/eval/missed-points-review.md` 12절)
점수는 m1/m2/m3 전체 실행의 문항 acc 다. 효과 추정은 `[추정]`.

### 4-4 커뮤니티 관행 단정 금지 한 줄과 속칭 확인 (CQ-031, CQ-094)
- 목표: 파티 모집·평판 같은 관행 질문(키워드 후보: 데려가|모집|구인|파티 ?구|관행|분위기|인식)에서 '커뮤니티 의견, 근거 없음이면 그렇게 쓴다' 문장 하나를 붙인다. `scope_signals`/`SCOPE_NOTICE` 처럼 범주와 독립인 추가 문단으로 둔다(CQ-031 의 범주는 `[location]`). `categories.py` 에는 아직 없다 `[관찰]`.
- 근거 `[관찰]`: CQ-031 m2·m3 `scope_social`(은어 사전이 모집 관행을 뒷받침하지 않는데 '맞습니다'로 단정), `alias_dps_druid`(미검증 풀이가 주의사항에만 있음). 같은 열의 CQ-102·130·088도 확인 후보.
- 작업: 문구와 키워드를 확정한다. 은어 풀이가 `[미검증]`이면 본문 첫 문단에서 밝히라는 한 줄이 별칭 처리(`NAME_ALIASES`/은어 prefetch)에서 필요한지 `docs/28` routing-2와 맞춰 본다. CQ-094 `alias`('파장'=파티장)는 은어 사전 항목과 prefetch 어휘를 확인한다 `[미검증]`.
- 완료 기준: `scope_signals` 와 같은 방식의 음성 코퍼스 시험 + 양성 3문장(031·102·130). 관행 키워드는 일반 질문('던전 데려가')에 넓게 걸리므로 오탐 시험을 먼저 만든다. 효과: CQ-031 +20~40, 094 alias +10~20.

### 5번 잔여: `local_npc.sells` 인자와 평판 요구 단계 데이터 (CQ-046)
- 구현됨: 부제 정확 일치 검색과 `same_role`·`sells_summary`, 정렬(장비·탈것·평판·계급 우선)과 sells 전용 바이트 예산·`sells_omitted`, '평판 요구 단계는 로컬 데이터에 없음' 고지(`sells_note`·`local_item.standing_note`). 시험은 `test_sells_list.py`, `lookup_golden.json` 의 `sells-*` 항목.
- [ ] 인자 `sells_filter{quality_min, slot, name_contains, usable_by_class}` 와 `sells_offset`: 판매 266행 중 고품질이 48행인 12777(대장 더지해머)처럼 행이 많은 NPC 에서 고품질 행만 고르는 데 필요하다. 도구 정의에 인자를 넣으면 정의 바이트가 늘어 `docs/28`의 도구 정의 크기(local 25.4KB)에 영향이 있다. 도구 설명은 220자 한도. 완료 기준: 12777 `sells_filter{quality_min:3}` 결과 48행 모두 품질 3 이상, 필터 결과가 비면 `sells_note` 에 사유, 응답 12KB 이하. 시험 기준 NPC 는 12096 이 아니라 13216(가엘덴 해머스미스)이다. 12096(스톰파이크 병참장교)은 소모품 상인이고 알터랙 보상 장비는 13216·13217 이 판다.
- [ ] 평판 요구 단계 데이터: `items.min_faction_id` 가 19030·19084·19091 에서 NULL 이고 클라이언트 `ItemSparse`·`ItemExtendedCost` 의 `MinFactionID` 도 0이다. `fdb_vendor_items.requirements` 는 19,013행 중 34행만 채워지고 알터랙 NPC 행은 0이다(forever-db `2026.12.03.70`). 후보 출처 `[미검증]`:
  1. forever-db 다음 릴리스의 `requirements` 가 채워지는지(GPL-3.0, 이미 병합 중인 출처). `docs/30` 갱신 절차의 새 릴리스 체크리스트로 확인한다.
  2. wowsims/forever(MIT, `licenses/wowsims-forever-MIT.txt`)에 아이템별 평판 요구가 있는지 `raw/wowsims_forever` 확인.
  3. 손으로 관리하는 소형 표(알터랙 스톰파이크·서리늑대 보상 약 70행)를 `tools/wowf_db` 에 두는 안: 출처가 사용자 확인 또는 공개 DB 인용이어야 하고 라이선스 확인 전에는 넣지 않는다. 포에버가 클래식 대비 바꿨는지도 확인되지 않았다.
  채움 완료 기준: `local_npc{id:13216}.sells` 에서 19030의 `required_reputation.standing_ko` 가 값이 있고 `test_wago`·`lookup_golden` 통과, 병합 출처 고지(`docs/30` 표)와 일치. 효과: CQ-046 `no_standing_guess` +10~20.

## NPC 한국어 이름 전체 채우기: 구현됨, 게임 안 확인 대기
- 목표: 로컬 DB(`npcs`)의 모든 NPC 중 한국어 이름(`name_ko`)이 빈 것을 전부 채운다. 퀘스트 시작·완료 NPC만이 아니라 DB 의 모든 NPC 가 대상이다.
- 방법: 애드온 API(숨은 스캔 툴팁 `unit:Creature-0-0-0-0-<id>-0` 의 첫 줄)로 읽는다. 로컬 개발자 전용 디버그 모드이며 배포하지 않고 사용자에게 설명하지 않는다(`docs/14` 43.0). 클라이언트 캐시(`creaturecache.wdb`) 파싱은 개발 과정의 학습 도구이고 배포 후에는 쓰지 않는다(`docs/14` 41절).
- 구성: 설계·확인 절차는 `docs/14` 43절, 프로토콜은 `docs/11` 43절(v13.18).
  - 개발 전용 애드온 `dev/WowAskDevTools`(배포 애드온 `dev/WowAsk` 는 바꾸지 않고 설치 스크립트가 연결하지 않음): `/wask npc start` → `/wask npc yes` 로 켜면 수집 확인(CP)에 `nn=1` 을 싣고, 서비스가 준 id 묶음(500개 이하)을 툴팁으로 읽어 기존 `NAMES`(`nc`, `g<id>`)와 `QS` 로 보낸다. 전투·로딩·질문 중 정지, 틱당 조회 상한, 중단·재개, `/reload` 뒤 재개, 보내지 않는 확인 명령 `/wask npc probe`.
  - 서비스(개발 실행기로 띄웠을 때만): `tools/wowf_ask_dev/wask_dev/npc_names.py` 가 대상(이름 빈 NPC, 퀘스트 NPC 먼저)을 묶음으로 주고, 받은 이름과 학습 `NAMES` 의 `g<id>` 를 사이드카 `data/db/collected/npc_names_ko.json`(`src` `addon-tooltip`)에 쌓는다. 수집 이름은 `names_ko.json` 에 넣지 않는다.
  - DB: `build --npc-names-apply`(캐시를 읽지 않음)와 전체 build 가 사이드카를 적용한다. 채운 행은 `ko_source='addon-tooltip@<날짜>'`, l10n·wago 값은 덮어쓰지 않고 충돌(`disagree`)로 센다. 요약에 출처별 채움 건수(`filled_by_source`).
- 게임 안 확인 대기 `[미검증]`: 캐시에 없는 NPC 를 툴팁이 서버에서 받아오는지(`probe` 1단계), 끊김 여부, 진행률, 중단·재개, 결과 건수. 절차는 `docs/14` 43.8.
- 확인 뒤 할 일:
  1. 수집이 끝나면 `build --npc-names-apply` 뒤 이름 비어 있는 NPC 수와 `quest_npc` 채움률(2,225/2,253)을 다시 측정한다.
  2. 툴팁이 캐시에 없는 NPC 를 받아오지 못하면 `C_TooltipInfo.GetHyperlink` 와 `TOOLTIP_DATA_UPDATE` 경로를 검토한다(`docs/14` 43.1).
  3. 데이터 팩: 학습·수집한 이름은 로컬 UI 에서 확인한 값의 수기 기록으로 보고 데이터 팩에 그대로 들어간다(`docs/14` 41.5). 거르는 단계를 두지 않는다.
- 관련: 개발용 캐시 학습은 `docs/14` 41절과 `tools/wowf_db/client_wdb.py`, 문구 후처리 안전망은 `docs/11` 15.3과 `autolink.drop_ko_missing`.
