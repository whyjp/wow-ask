# 포에버 신규 퀘스트 데이터 출처 조사

조사일 2026-12-03. 클라이언트 1.60.1.71139. 태그: `[관찰]` 이 PC나 실제 요청으로 확인, `[인용]` 문서나 코드 주석에서 가져옴, `[미검증]` 추정.
발단: "강물터(Riverglades, area 16591, uimap 2548)의 적정 레벨과 주요 퀘스트" 질문에 "퀘스트 목록을 찾지 못했다"로 끝남.

## 1. 결론

1. 로컬 `quests`는 4,244건, ID 2~9665뿐이고 강물터 퀘스트는 0건이다. `zone_levels`에는 강물터가 35~45로 있어 레벨은 답할 수 있다. `[관찰]`
2. 가장 큰 공백 해소 수단은 QuestieDB의 Forever 델타다. `generated/foreverBaseQuest.lua`에 ID>9665 퀘스트가 1,663건 있고, 그중 `zoneOrSort = RIVERGLADES`가 167건이다. `[관찰]` (사본: scratchpad `qdb/`)
3. 델타에는 영어 이름, 레벨, 시작/종료 NPC ID, 지역이 있다. 좌표는 NPC 델타의 spawn에서 얻는다. 한국어 제목은 없다. `[관찰]`
4. wago DB2는 이 빌드에서 퀘스트 골격으로 쓸 수 없다. `QuestV2`는 ID 6,626개뿐(이름·지역 열 없음)이고, 퀘스트라인은 3개, 좌표(POI)는 22개 퀘스트이며 강물터는 없다. `[관찰]`
5. 한국어 제목의 신뢰 출처는 게임 클라이언트(`C_QuestLog.GetTitleForQuestID`, `C_QuestLine.GetAvailableQuestLines`의 `questName`)뿐이다. 설치된 Questie도 신규 퀘스트 제목을 따로 얻지 않고 DB 영어 이름이나 퀘스트 로그 제목을 쓴다. `[관찰]`
6. 허용 규칙상 `GetQuestsOnMap`, `GetAvailableQuestLines`, `GetQuestLineQuests`, `GetTitleForQuestID`, `RequestLoadQuestByID`는 통과한다. `C_QuestLine.RequestQuestLinesForMap`은 `Request*`라서 `name_pattern`으로 거부된다. `[관찰]`
7. wowdb 검색은 강물터 퀘스트를 한 건도 돌려주지 않았다(빈 `entries`). 보조 수단으로도 약하다. `[관찰]`
8. 권고: 델타 수용(영어 골격, 지역, 좌표) -> 게임 기반 한국어 제목 수집 -> 지역별 퀘스트 목록 도구.

## 2. 현재 DB로 가능한 범위 (항목 4) `[관찰]`

`data/db/local.sqlite` 읽기 전용 조회.

| 항목 | 값 |
|---|---|
| `quests` 행 / ID 범위 | 4,244 / 2~9665 |
| 한국어 제목 있음 | 4,205 |
| 레벨 있음(`level>0`) | 4,229. 없음 15 |
| `zone_id` 양수(지역) | 3,260. 전부 `areas`에 존재 |
| `zone_id` 음수(QuestSort) | 983. 예: -61 94건, -365 76건, -81 72건 |
| `zone_id` NULL | 1 |
| `next_quest` 있음 | 1,431 |
| `reward_items` 있음 | 1,792 |
| `ui_map_id` 있음 | 2,795 |
| `areas.parent_id` 설정 | area 1,404 중 1,215 |
| 강물터(zone 16591 / uimap 2548) | 0건 |
| 퀘스트 보상 경험치 열 | 없음 |

- 음수 `zone_id`는 지역이 아니라 QuestSort다. wago `QuestSort`로 -61 Warlock, -81 Warrior, -365 Ahn'Qiraj War, -366 Lunar Festival, -369 Midsummer, -22 Seasonal, -284 Special, -304 Cooking, -666 Camping 등이 확인된다(`QuestSort` 39행). 지역 질문에서는 제외하거나 별도 분류로 둔다.
- 하위 지역을 부모로 올려 합치면(`areas.parent_id` 조인) 가시덤불 골짜기 150건(직접 111), 실리더스 119, 동부 역병지대 109, 불모의 땅 104, 타나리스 101, 낙스라마스 91이다. 조인은 동작한다.
- "주요" 판정 재료: `next_quest`/`pre_quest_*`(체인 시작점과 길이)는 있다. 보상 경험치와 `chains` 표는 부족하다(`chains` 1건). QuestXP는 wago `QuestXP`(100행, 레벨별 난이도 값)로 레벨에서 계산할 수 있다. 퀘스트 중요도 플래그(`isImportant`, `isCampaign`, `isLocalStory`)는 게임 API에만 있다. `[관찰]`
- 현재 규칙 후보: 체인 시작이면서 후속 퀘스트가 3개 이상이거나, 엘리트/던전/캠페인 태그가 있으면 주요. 정의는 사용자 결정 사항이다(7절).

## 3. QuestieDB 델타 (항목 A) `[관찰]`

원본: `Questie/QuestieDB` HEAD, `src/corrections/Forever/`(gh API로 파일 목록 확인, 사본은 scratchpad `qdb/`).

| 파일 | 크기 | 내용 |
|---|---:|---|
| `generated/foreverBaseQuest.lua` | 1.2MB | 퀘스트 1,738건(ID>9665 1,663, 이하 75) |
| `generated/foreverBaseNpc.lua` | 1.8MB | NPC 5,839건(ID>18199 5,432). spawn, 지역, 시작/종료 퀘스트 |
| `generated/foreverBaseObject.lua`, `foreverBaseItem.lua` | 0.2MB, 3.6MB | 오브젝트, 아이템 |
| `foreverQuestFixes.lua` 등 `forever*Fixes.lua` | 0.4MB | 사람이 쓴 수정 |
| `traces/foreverQuestTraces.lua` | 0.8MB | 퀘스트 트레이스. ID>9665 1,737건 |
| `traces/foreverNpcTraces.lua`, `...QuestRelationTraces.lua`, `...QuestDynamicTraces.lua` | 1.1MB, 1.7MB, 0.06MB | NPC, 선후행/배타 관계, 진영별 차이 |

### 3.1 신규 퀘스트(ID>9665 1,663건) 필드 충실도

| 필드 | 건수 |
|---|---:|
| 영어 이름 | 1,663 |
| questLevel | 1,662 |
| requiredLevel | 1,658 |
| zoneOrSort | 1,599 (64건 없음) |
| objectivesText | 1,574 |
| requiredRaces | 1,541 |
| startedBy | 1,419 |
| finishedBy | 1,351 |
| reputationReward | 951 |
| objectives(구조화) | 821 |
| sourceItemId | 327 |

- 지역 분포 상위: RIVERGLADES 167, CRAFTING 150, ZEPHRAS_ISLE 114, CAMPING(sort) 101, MOUNT_HYJAL 98, PALADIN(sort) 71, AZSHARA 48. 이 델타는 강물터를 포함한 신규 지역 퀘스트를 채우는 데 쓸 수 있다.
- 문서 인용: 델타는 "완전한 목표/제한/동작을 제공하지 않는다". `[인용]` (`docs/forever-delta-base.md`, `forever.md`)
- 델타의 `zoneOrSort`는 "조직상 분류이지 지리적 증거가 아니다". 양수는 area ID, 음수는 QuestSort. `[인용]`

### 3.2 강물터(RIVERGLADES) 167건

- ID 범위 93786~98426. 레벨: requiredLevel 35~54, questLevel 36~58, 중앙값 40(레벨이 있는 167건). 지역 레벨 35~45와 맞는다(상한은 일부 후반 퀘스트).
- 시작 NPC 있음 133, 종료 NPC 있음 136, 평판 보상 119.
- 시작/종료 NPC ID 69개 중 `foreverBaseNpc`에 있는 것 61개, spawn(좌표) 있는 것 45개이고 전부 `zoneID = RIVERGLADES`다. 기본 NPC DB(최대 ID 18199)에는 이 NPC가 거의 없으므로(시작 NPC 50개 중 2개) NPC 델타를 같이 넣어야 한다.
- 좌표가 없는 NPC(약 24개)가 시작/종료인 퀘스트는 좌표 없이 나온다.
- area 16591과 하위 area(16685, 16723~16731 등)는 `areaIdToUiMapId` 지원 파일에서 uimap 2548로 연결된다. `[관찰]`

### 3.3 traces의 의미

- `foreverQuestTraces.lua` 머리 주석: "QuestieTrace extract", 원본 트레이스 파일 624,374개, 세션 3,319,703개, 생성 2026-12-02. 플레이어 애드온(QuestieTrace)이 게임에서 관찰한 기록을 집계해 시작/종료 NPC 추가, 레벨, 관계를 보정한다. `[인용]` 델타 값 위에 덮어쓴다(우선순위 base 1302 < traces 1402 < relation 1403 < authored 1411). `[인용]`
- 델타의 각 항목에는 `wowhead.com/forever/quest=...` 주석이 붙어 있다. 델타 원본이 Wowhead Forever 데이터에서 유래한다는 뜻이다. `[관찰]` 이 데이터의 재배포 권리는 QuestieDB 고지로 정리되지 않는다. `[미검증]`

### 3.4 우리 빌더와 라이선스

- `tools/wowf_db/build.py`는 `data/Forever/*DB.lua`와 `l10n`만 읽는다. 델타(`src/corrections/Forever/generated`, `traces`)는 읽지 않는다. `[관찰]`
- 델타는 Lua 보정 테이블(`[questKeys.x] = v`, `_add` 연산, `zoneIDs.NAME` 심볼)이라 해석기가 필요하다. 심볼 이름은 `support/Forever` 및 `src/corrections/enum`에서 풀어야 한다. 기존 raw 파서와 별도 작업이다.
- 라이선스: 같은 저장소(QuestieDB)이므로 `NOTICE.md`의 QuestieDB 고지(GPLv3 의도, 과거 기여분 불균일, 커밋 sha 고정, 생성 데이터 미커밋)를 그대로 쓸 수 있다. 다만 델타는 Wowhead 주석과 트레이스 집계가 섞여 있어 고지에 "델타 포함, 일부 Wowhead 유래" 문구와 sha 갱신이 필요하다. 법적 판단은 아니다. `[미검증]`

## 4. wago DB2 (항목 1, C) `[관찰]`

조회: `https://wago.tools/db2/<Table>/csv?build=1.60.1.71139`, 표당 1회, 간격 1.25초, 기존 `tools/wowf_db/wago.py`의 `Fetcher`와 URL 함수 재사용. 결과는 scratchpad `questprobe/`에만 저장(repo `data/`, wago 캐시 미변경). 접속일 2026-12-03.

| 표 | 결과 | 내용 |
|---|---|---|
| `QuestLine` | 3행 | 이름 3개만(koKR 있음: "죽음이 두 사람을 갈라놓았네" 등) |
| `QuestLineXQuest` | 22행 | 퀘스트라인 3개의 퀘스트 22개, ID 91564~96921 |
| `QuestPOIBlob` | 57행 | 퀘스트 22개, UiMapID 1436(25), 1446(22), 1453(6), 2482(2), 1429(2). **2548 0행** |
| `QuestPOIPoint` | 121행 | blob별 좌표(Z 포함, 야드 단위로 보임) |
| `QuestV2` | 6,626행 | `ID, UniqueBitFlag, UiQuestDetailsThemeID`만. ID 1~99670, 9665 초과 2,870개. 79980, 96626 포함 |
| `QuestInfo` | 7행 | Elite, Life, PvP, Raid, Dungeon, World Event, Legendary |
| `QuestSort` | 39행 | 영어 이름만 |
| `QuestXP` | 100행 | 레벨별 난이도 경험치 |
| `QuestFactionReward` | 2행 | |
| `QuestObjective`, `QuestV2CliTask` | HTTP 400 | 이 빌드에 표가 없는 것으로 보임 |

- 퀘스트 제목 열은 어느 표에도 없다. `QuestV2`는 ID 목록(존재 여부 확인용)이다. 강물터 퀘스트 ID를 골라낼 열이 없다.
- 결론: DB2는 ID 존재 검증(`QuestV2`), 경험치 계산(`QuestXP`), 분류명(`QuestSort`) 용도로만 쓴다. 골격이나 좌표 출처로는 이 빌드에서 양이 모자란다. `QuestV2`가 수집 완결성 점검(델타의 ID가 실제로 있는 퀘스트인지)에 쓸 만하다(예: 델타 1,663건의 `QuestV2` 존재 비율은 이번에 계산하지 않음 `[미검증]`).

## 5. 게임 안 API (항목 2, B)

이번 조사에서 게임에 RPC를 보내지 않았다. 근거는 repo의 API 카탈로그(`data/ask/api/catalog.json`, 출처 `Gethe/wow-ui-source@forever d9c22e32`), `tools/wowf_ask/API_RULES.md`, 설치 애드온 코드의 이름 사용 여부다.

| API | 카탈로그 | 허용 규칙(`is_allowed`) | 클라이언트 실재 근거 |
|---|---|---|---|
| `C_QuestLog.GetQuestsOnMap(uiMapID)` | 있음, 반환 `QuestPOIMapInfo[]`(questID, x, y, mapID, isQuestStart 등) | 허용(`ok`, ttl character) | 갓존슨, QuestieTrace 코드가 호출 `[관찰]` |
| `C_QuestLine.GetAvailableQuestLines(uiMapID)` | 있음, 반환 `QuestLineInfo[]`(questLineName, **questName**, questLineID, questID, x, y, isCampaign, isImportant, isLocalStory, isQuestStart 등) | 허용 | 갓존슨 `QuestChainStarts*.lua`가 같은 네임스페이스 호출 `[관찰]`(이 함수 이름 자체는 그 파일에서 문자열로만 확인) |
| `C_QuestLine.GetQuestLineInfo(questID, uiMapID, displayableOnly)` | 있음 | 허용 | 갓존슨 호출 `[관찰]` |
| `C_QuestLine.GetQuestLineQuests(questLineID)` | 있음, questID 배열 | 허용 | 갓존슨 호출 `[관찰]` |
| `C_QuestLog.GetTitleForQuestID(questID)` | 있음, 캐시에 없으면 nil | 허용(ttl static) | Questie 호환층이 사용 `[관찰]` |
| `C_QuestLog.RequestLoadQuestByID(questID)` | 있음 | 허용(`RequestLoad` 접두 예외) | 계약 11에 사용 설계가 있음 `[인용]` |
| `C_QuestLine.RequestQuestLinesForMap(uiMapID)` | 있음 | **거부**(`name_pattern`) | 갓존슨이 호출(존재 확인) `[관찰]` |
| `C_TaskQuest.GetQuestsOnMap` | 있음 | 허용 | 월드 퀘스트용. 포에버에서 의미는 `[미검증]` |
| `C_TaskQuest.GetQuestsForPlayerByMapID`, `C_QuestLog.GetQuestInfo` | 카탈로그에 없음 | - | - |
| `C_QuestLog.GetQuestDifficultyLevel`, `IsImportantQuest`, `GetQuestTagInfo`, `GetZoneStoryInfo` | 있음 | 허용 | 중요도·태그 보강용 |

- 카탈로그는 문서(Blizzard UI 문서)이지 실행 확인이 아니다. "클라이언트에 실재"는 설치 애드온이 호출한다는 이름 단위 근거이고 반환값은 확인하지 않았다. 실제 호출 결과는 `[미검증]`.
- 중요: `GetAvailableQuestLines`가 돌려주는 `questName`이 한국어 제목을 준다. 목록을 채우려면 해당 지도에 대해 `RequestQuestLinesForMap`이 먼저 불려야 한다(갓존슨의 사용 패턴: `GetQuestLineInfo`가 nil이면 요청 후 `QUESTLINE_UPDATE` 대기). 우리 RPC는 이 요청을 거부한다. 사용자가 월드맵에서 해당 지역을 열면 게임 UI가 요청할 가능성이 있다 `[미검증]`.
- 설치된 Questie: 코드에서 `GetTitleForQuestID`는 선택된 퀘스트 한 곳에서만 쓰고, `RequestLoadQuestByID`는 호출하지 않는다. 제목은 퀘스트 로그(`C_QuestLog.GetInfo`) 또는 자기 DB 이름이다. 신규 퀘스트의 한국어 제목을 따로 구하지 않는다. `[관찰]` (`Modules/QuestieCompat.lua`, `Modules/Quest/QuestLogCache.lua`; 이름 확인만)
- 한국어 lookup(`l10n/Forever/lookupQuests/koKR.lua`)의 ID>9665는 7개(65593, 65597, 65601~65604, 65610)뿐이고 강물터 167건 중 0건이다. `[관찰]`

### 5.1 게임 기반 수집기 설계 가능성 `[미검증, 설계안]`

- 목표: 지역(uimap)별로 `questID -> 한국어 제목, 퀘스트라인, 좌표, 중요도 플래그`를 모아 로컬 "지역 퀘스트" 표에 쌓는다. 델타가 ID·영어 이름을 주므로 수집기는 한국어 제목만 채워도 된다.
- 방식 1(RPC): `wow_batch` 1회 최대 12호출(질문당 24호출, 2라운드). 강물터 167건 제목은 `GetTitleForQuestID` 167호출이라 14배치 이상이고 질문 1건에 넣을 수 없다. 질문 경로가 아니라 별도 수집 작업이어야 한다. 비동기 로드: 캐시에 없으면 nil이고 `RequestLoadQuestByID` 후 `QUEST_DATA_LOAD_RESULT`를 기다려야 한다. RPC는 이벤트를 기다릴 수 없으므로 "요청 배치 -> 몇 초 뒤 읽기 배치" 2단계가 된다.
- 방식 2(애드온 수집기, 권장): 우리 애드온이 월드맵 지역별로 `GetAvailableQuestLines`/`GetQuestsOnMap`을 읽고, 제목 없는 ID는 `RequestLoadQuestByID` 후 이벤트에서 채워 `WowfAskDB`에 쓴다. 호출 비용은 지역 수(포에버 신규 uimap 수십 개) x 지도 1회 + ID당 1회. 백엔드로 보내는 것은 `questID, 제목, 좌표` 같은 공용 정의 데이터뿐이다.
- 개인 데이터 분리: 수집 대상은 지도·퀘스트 정의(제목, 레벨, 좌표)로 한정하고 `inProgress`, `isAccountCompleted`, 완료 여부, 로그 순서는 저장하지 않는다. `GetQuestsOnMap`의 `inProgress`, `GetAvailableQuestLines`의 `isAccountCompleted`/`inProgress`는 버린다. 저장 표는 `quests`(정의)와 분리하고 `state`(진행) 경로와 섞지 않는다. 가용 퀘스트 목록은 플레이어의 진행에 따라 달라지므로 한 캐릭터가 모두 얻지는 못한다. 한 번 수집한 ID는 누적한다(여러 레벨·진영에서 모이는 합집합). 수집 결과 완전성은 보장되지 않는다.
- 한계: 제목은 클라이언트 언어(koKR)로만 나온다. 영어 이름은 델타에서 온다. 두 출처를 `questID`로 잇는다.

## 6. wowdb와 공개 웹 (항목 3, D)

| 출처 | 요청 | 결과 |
|---|---|---|
| wowdb MCP(`https://azeroth.wiki/api/mcp`) `search(query="Riverglades", kind="quest", limit=10)` | 3회 시도(앞 2회 8초 제한 시간 초과, 3번째 45초 제한으로 성공, 응답 약 20초) | `{"locale":"enUS","entries":[],"nextOffset":null}` 빈 결과 |
| `https://warcraft.wiki.gg/wiki/Riverglades` | 1회 | 문서 있음. 퀘스트 목록 섹션 없음. 레벨 35-45, 던전 Krol'dok Stronghold 40-45. 라이선스 CC BY-SA 4.0(푸터 문구) |

- wowdb 지역별 퀘스트 목록 엔드포인트는 없다. `list_entities(kind)`가 있으나 종류 단위 전체 순회라 대량 크롤 금지 규칙(`docs/results/data-source-wowdb.md`)에 걸린다. `[인용]`
- wowdb의 한국어는 preview만 준다(같은 문서). 한국어 제목 출처로 부적합하다. `[인용]`
- 퀘스트 1건 단위 조회(이름 -> ID, 한국어 없음)는 허용 범위 안에서 보강으로만 쓴다. 이번에는 퀘스트 이름이 아닌 지역명으로 검색해 0건이었으므로, 퀘스트 이름 검색 성공률은 확인하지 못했다. `[미검증]`
- Warcraft Wiki는 CC BY-SA라 인용 시 출처 표기와 동일 조건 공유가 필요하다. 지역 설명용 참고로만 쓰고 데이터로 가져오지 않는다.

## 7. 출처 비교표

| 출처 | 범위(강물터) | 한국어 제목 | 좌표 | 라이선스/약관 | 비용 | 구현 난이도 | 신뢰도 |
|---|---|---|---|---|---|---|---|
| QuestieDB 델타(Base+Traces+Fixes) | 신규 1,663건, 강물터 167 | 없음(영어) | NPC 델타 spawn(강물터 NPC 61개 중 45개) | GPLv3 의도, 과거 기여분 불균일, 델타에 Wowhead 주석 | 낮음(파일 내려받기, sha 고정) | 중(Lua 보정 해석기, 심볼 해석) | 중상(트레이스는 플레이어 관찰 집계, 델타는 "완전하지 않음") |
| 게임 API(애드온 수집) | 해당 지도에서 노출되는 것만 | **있음(유일한 신뢰 출처)** | `GetQuestsOnMap`, QuestLine x,y | 게임 클라이언트 데이터. 개인 진행값 제외 | 중(지역별 수집, 비동기) | 중상(애드온 모듈, 저장 표 설계) | 상(실제 서버가 준 값), 단 가용성에 따라 누락 |
| 게임 API(RPC 경유) | 위와 같음 | 있음 | 있음 | 위와 같음 | 높음(질문당 24호출, 167제목은 불가) | 낮음(규칙은 이미 허용), `Request*` 거부 | 상 |
| wago DB2 | 이 빌드에서 강물터 0 | QuestLine 3개만 | POI 22퀘스트, 강물터 0 | 사이트 약관 없음, 기존 규칙 준수 | 낮음 | 낮음 | ID 존재 확인용으로는 상 |
| wowdb(azeroth.wiki) | 검색 0건 | preview만 | - | 대량 금지, 로컬 보관 금지 | 낮음(질문 단위) | 낮음 | 중 |
| Warcraft Wiki | 목록 없음 | 없음 | - | CC BY-SA 4.0 | 낮음 | - | 설명용만 |
| 현재 로컬 DB(Questie 기본) | 0건 | 있음(구 퀘스트) | 있음(구 퀘스트) | 기존 NOTICE | 0 | 0 | 구 지역은 상 |

## 8. 권고 조합과 단계

| 단계 | 작업 | 선행 조건 | 시험 |
|---|---|---|---|
| 1 | QuestieDB 델타(Quest/NPC/Object/Item base, traces, relation traces, fixes)를 sha 고정으로 내려받아 `build.py`에 "델타 계층" 추가. 순서: 기본 -> legacy 보정 -> base 델타 -> traces -> fixes. `zoneIDs.NAME`, `sortKeys.NAME`, `raceIDs` 심볼을 enum 파일에서 해석. `quests.source`로 기본/델타 구분, `name_ko` 비어 있으면 `name_en`만 채움 | 사용자 결정 1, NOTICE 갱신(델타, 트레이스, Wowhead 유래 문구), `SOURCES.lock.json` 갱신 | ID>9665 건수 1,663 확인, 79980, 96626 조회, 강물터 `zone_id=16591` 167건, 시작 NPC 좌표 45개 연결, 기존 4,244건 불변(회귀) |
| 2 | wago `QuestV2`(1회)로 델타 ID가 실제 퀘스트 ID인지 검증, `QuestXP`로 경험치 계산, `QuestSort` 이름으로 음수 `zone_id` 설명 | 단계 1 | 델타 ID 중 `QuestV2`에 없는 비율 보고 |
| 3 | 애드온 수집기: 지도별 `GetAvailableQuestLines`, `GetQuestsOnMap`, 제목 없는 ID는 `RequestLoadQuestByID`/`QUEST_DATA_LOAD_RESULT`. 개인 진행 필드는 저장하지 않음. 한국어 제목, 퀘스트라인, 중요도 플래그를 별도 표(`quest_titles_ko` 후보)로 저장하고 `questID`로 델타와 조인 | 사용자 결정 2, 게임 실행 후 시험 계획(게임 실행 규칙 준수, 월드 진입 후 입력은 자동화하지 않음) | 강물터 지도에서 수집한 ID가 델타 167건과 겹치는 비율, 개인 필드 미저장 단위 시험 |
| 4 | 지역->퀘스트 목록 도구(예: `local_zone_quests(zone/uimap)`): 하위 지역 포함(`areas.parent_id`), 음수 sort 제외, 레벨 범위, 체인 시작점과 중요도 기준 정렬, 한국어 제목 없으면 영어 이름 표시 | 단계 1(필수), 3(제목 품질) | 강물터 질문에 레벨 35~45와 상위 N개 퀘스트가 나오는지, 기존 지역(가시덤불 골짜기)에서 150건 부모 합산 일치 |
| 5 | wowdb는 한 퀘스트 단위 보강만(영어 이름 확인). 대량 수집 안 함 | - | - |

## 9. 사용자가 결정할 항목

1. QuestieDB 델타(Wowhead 유래 주석, 트레이스 집계 포함)를 로컬 DB에 쓰는 것을 받아들일지. NOTICE에 문구를 추가한다.
2. 한국어 제목 수집을 애드온 수집기(권장)로 할지, 질문 시 RPC로 일부만 읽을지. 후자는 `RequestQuestLinesForMap` 거부 규칙과 호출 한도 때문에 지역 목록에는 부적합하다.
3. `C_QuestLine.RequestQuestLinesForMap`을 수집기 전용으로 애드온 쪽에서 예외 허용할지(읽기 전용 성격이지만 `Request*` 규칙 예외가 생긴다).
4. "주요 퀘스트" 정의: 체인 시작/길이, 중요도 플래그(`isImportant`, `isCampaign`, `isLocalStory`), 레벨 적합도, 경험치 중 무엇을 쓰고 몇 개까지 답할지.
5. 한국어 제목이 없는 퀘스트를 영어 이름으로 보여줄지, "제목 미수집"으로 표시할지.

## 10. 확인하지 못한 것

- 게임 API 실제 호출 결과(반환 형식, 포에버에서 `GetAvailableQuestLines`가 빈 목록인지, 월드맵 열람 시 자동 요청 여부). 이번에는 RPC를 보내지 않았다.
- 델타 ID의 wago `QuestV2` 존재 비율.
- 델타의 레벨, 지역 값의 정확도(트레이스로 보정된 정도, 델타 유래 Wowhead 값과의 차이).
- 64건(지역 없음)과 좌표 없는 NPC 약 24개의 사후 보정 방법.
- `foreverQuestRelationTraces`의 체인 품질과 "주요 퀘스트" 판정에 쓸 수 있는지.
- Wowhead 유래 데이터의 재배포 조건, QuestieDB 델타의 라이선스 확정.
- wowdb에서 퀘스트 이름 기준 검색의 성공률, 응답 지연(20초)이 상시인지.

## 11. 구현 상태 (작업 B, 2026-12-03)

게임 기반 수집기(5.1 방식 2의 변형)를 구현했다. 애드온 `Query/Collect.lua`(고정 루틴, 허용 API 6개)와 백엔드 `tools/wowf_ask/collect.py` 가 있고, 백엔드가 슬롯 레코드 `COLLECT` 로 수집을 시작시켜(`service.py --collect quests` 또는 `data/ask/collect/request.json`) 제목을 `data/db/collected/quest_titles_ko.json`(gitignore)에 병합한다. 일반 RPC 규칙은 그대로이므로 `Request*` 는 일반 호출로 여전히 거부되고, 수집 루틴만 고정 목록으로 `RequestQuestLinesForMap`/`RequestLoadQuestByID` 를 부른다(9절 결정 3은 "애드온 전용 루틴으로만 예외"로 처리). 퀘스트 진행·완료는 읽지도 보내지도 않는다. 프로토콜은 `docs/11` 27절. 시험은 mock(애드온)과 단위 시험(백엔드)까지 했고 **실제 게임 호출은 하지 않았다**: 1.60.1 클라이언트에서 위 API 가 실재하고 `GetAvailableQuestLines` 가 값을 주는지, 지도별 응답 지연은 사용자가 배포 후 실행한 결과로 확인해야 한다 `[미검증]`.
