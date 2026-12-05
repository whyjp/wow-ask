# 24. 원격 wowdb 대 로컬 DB 공백 분석과 원격 호출 줄이기

작성 2026-12-03. 범위: 원격 `wowdb`(기본값 `https://azeroth.wiki/api/mcp`, 도구 `search`/`get_entity`/`list_entities`)가 주는 것과 로컬 DB(`data/db/local.sqlite`, 빌드 1.60.1.71139)를 비교한다. 비어 있는 부분을 권리 문제 없는 1차 출처로 채우는 계획과, 채운 만큼 원격 호출을 줄이는 설계를 정리한다. **코드와 데이터는 바꾸지 않았다.** 계획만 쓴다.
표기: `[관찰]` 이번 조회나 쿼리 결과로 확인, `[추정]` 관찰에서 끌어낸 판단, `[미검증]` 확인하지 않음.
질문 기반 공백(어떤 질문에 무엇이 모자란가)은 `synth-eval-list`가 따로 다룬다: [`results/eval/capability-questions.md`](results/eval/capability-questions.md)(그쪽 작업에서 생기는 문서. 이 브랜치에는 아직 없다). 이 문서는 "원격이 주는 것 대 로컬"만 본다.

## 0. 요약

**대량 수집과 복제는 금지다(약관이 그대로다).** 그래서 원격 데이터를 로컬 DB로 옮기는 길은 없다. 로컬 공백은 원격과 같은 계열인 1차 출처(wago DB2, 클라이언트 캐시, MIT 프로젝트)로 채운다.

| 핵심 숫자 | 값 |
|---|---|
| 기준선 평가의 원격 호출 15회 분류 | **빈 결과 9 / 로컬에 이미 있는 레코드 5 / 원격에만 있는 필드 1**(도발 재사용 대기시간) `[관찰]` |
| 데이터를 채우지 않고 라우팅(프롬프트)만 고쳐서 없앨 수 있는 **wowdb** 호출 | 15회 중 14회 `[추정]` (표본 11문항, 사전 조회 도입 전). 같은 문항의 웹 호출 6회는 별개이고, 그중 실제 데이터 공백은 2건이다(4절) |
| 원격 레코드 종류 15개 중 로컬에 같은 종류의 레코드가 있는 것 | 13개. 없는 것은 guide(편집 글)와 camp(캠핑 시설 구조) `[관찰]` |
| 내려받아 두었지만 DB에 넣지 않은 아이템 필드(`ItemSparse`) | 판매가 12,021행, 귀속 12,376행, 착용 부위 8,146행, 중첩 수량 3,425행 `[관찰]` |
| 변수(`$s1`, `$z` 등)가 풀리지 않은 설명 | 주문 30,748개 중 13,453개, 아이템 사용 효과 3,334개 중 1,588개. 재사용 대기시간, 지속시간, 사거리 값은 로컬에 없다 `[관찰]` |

결론:
1. 원격 호출이 많은 원인은 **데이터 공백보다 라우팅 실수**다. 기본 프롬프트가 아직 "외부 자료 1순위는 wowdb"라고 말한다. 또 원격 `camp`를 "사냥터"로 잘못 안내한다(원격 `camp`는 캠핑 시설이다). 이 두 가지를 먼저 고친다.
2. 원격에만 있는 정적 필드는 대부분 DB2 열 이름을 그대로 쓴다. 그래서 같은 빌드의 wago 테이블로 채울 수 있다. 원격은 다음 영역에만 남긴다: 공략 글(guide), 던전 공략(요약, 역할별 조언, 보스 체력), 캠핑 시설 구조, 빌드 71139 이후 포에버 변경, 로컬에서 결과가 없을 때의 확인.
3. 애드온 패키지에는 아무것도 더 넣지 않는다. 판매가, 능력치, 재사용 대기시간은 게임 안 API로 바로 얻을 수 있다. 채운 데이터는 백엔드 로컬 DB에만 둔다.

## 1. 약관과 라이선스 (결론: 대량 복제 금지, 질문 단위 개별 조회만 허용)

자세한 근거는 [`results/data-source-wowdb.md`](results/data-source-wowdb.md)(같은 날 조사)에 있다. 이번에는 바뀐 것이 있는지만 다시 확인했다.

| 항목 | 결과 |
|---|---|
| `robots.txt` | `Disallow: /api/`(예외 `/api/forever/card/`, `/api/adventurers/`, `/api/forever/builds/*/card`). 이전 조사와 같다 `[관찰]` |
| `terms.md` | "Effective 22 October 2026"으로 같다. §4의 "scrape, crawl, copy or download content … in bulk"와 "reproduce, republish or redistribute … in whole or in substantial part", §8의 "no rights are granted" 문구가 그대로다 `[관찰]` |
| 데이터 라이선스, 덤프, 공개 내보내기 | 없다. MIT는 `wowdb-mcp`/`wowdb-skill` **코드**에만 붙는다 `[관찰: 이전 조사]` |
| 데이터 출처 | 사이트는 플레이어 애드온 World Recorder 업로드를 출처로 밝힌다. 응답 안의 `sourceRows`가 DB2 열 이름(`CategoryRecoveryTime`, `RecoveryTime` 등)을 그대로 쓴다 `[관찰]`. 그래서 정적 필드는 DB2에서 왔다고 본다 `[추정]` |
| 판단 | Leatrix Maps 선례와 같은 기준을 적용한다. 원격 데이터는 repo에 넣지 않는다. 사용자 로컬 DB에 대량으로 복제하는 것도 §4 "copy … in bulk"에 걸린다. **운영자의 서면 허가 없이는 수집 코드를 만들지 않는다.** |

권리 문제 없는 대안: wago.tools DB2 CSV(이미 쓰고 있다. Blizzard 데이터라 오픈 라이선스는 아니지만 사이트가 자동 접근을 허용한다), 사용자 PC의 클라이언트 캐시(WDB), 게임 안 API 수집, MIT 프로젝트(wowsims/forever, OpenMap Forever). 이용 조건은 [`results/data-source-matrix.md`](results/data-source-matrix.md)를 따른다.

## 2. 원격이 주는 것 (표본 기준)

표본 호출: MCP 52회와 `robots.txt`, `terms.md` 2회, 모두 순차로 보냈고 요청 사이에 1.5초 이상 쉬었다. 인자는 게임 용어뿐이다. `list_entities`는 총계를 주지 않는다. 그래서 총량은 `offset` 탐침(지난 위치면 "Offset is past the last result" 오류)과 사이트맵 URL 수로 범위만 잡았다. 사이트맵 수는 URL 수라서 목록 총계와 다르다. 예를 들어 퀘스트는 URL이 6,944개지만 목록은 5,500 전에 끝난다.

| kind | 총량 | enUS 표현 | 주요 필드 (`data` 아래) | 표본 크기 |
|---|---|---|---|---|
| item | 목록 16,801 이상(사이트맵 16,849) | full | `id, quality, itemLevel, level, sellPrice, icon, type, slot, stats, uses[], sources[], nativeDetails{binding, damage, armor, stackable, inventoryType, itemClass}` | 1.9~4.5KB |
| recipe | 사이트맵 2,134 | full | `recipes[]{id, materials[], output, quantity, minimumSkill, skillUps{yellow, grey}, castTimeMs, tools, stations, result{…}}` | 4.0KB |
| ability | 목록 601 이상(사이트맵 633), 랭크 묶음 | full | `ranks[]{spell, level, text, lines, tooltipMetadata{cast, cooldown, cost, sourceRows}}, school` | 4.3KB |
| spell | 1,400 미만(사이트맵 1,425) | full | `variants[]{id, description, auraDescription, durationMs, range, castTimeMs, cooldownMs, schoolMask, items[]}` | 2.1KB |
| enchant | 사이트맵 191 | full | `enchantments[]{effects}, materials[], minimumSkill, skillUps, taughtBy[], target{…}` | 3.5KB |
| talent | 사이트맵 476 | full | `row, col, max, ranks[](텍스트), requires, conditions{points}, spell, node, tree, class` | 1.4KB |
| legacy | 미확인 | full | talent와 같은 꼴 (`tree: professions` 등) | 1.0KB |
| race | 사이트맵 11 | full | `classes[], effects[]{id, name, text, tooltipMetadata}, faction, lore, nativeId` | 18.6KB |
| quest | 목록 5,500 미만 | **preview** | `id, name, description, stats[레벨, 최소 레벨, 지역], sections[퀘스트 제공자]` | 1.5KB |
| giver | 목록 1,751~1,999 | full | `id(NPC), locations[]{zoneId, uiMapId, coordinates}, quests[]` | 1.0KB |
| camp | 사이트맵 40 | full | 캠핑 시설: `tier, parentIds, cooldownMs, lifetimeMs, ingredients[], requiredSkill, spellId, itemId, recipe` | 3.2KB |
| dungeon | 사이트맵 228 URL | full | `map, minLevel, bossLevels, levelRange, summary, stages[], encounters[]{creatures[]{id, rank, health}, abilities[]{spell, note}, roles{tank, healer, damage}, loot[]}` | 5.7KB(인카운터 1개 3.6KB) |
| achievement | 사이트맵 178 | **preview** | `id, name, description, icon` | 0.8KB |
| faction | 사이트맵 57 | **preview** | `id, name, sections[하위 평판]` | 1.2KB |
| guide | 사이트맵 82 | full | `title, description, published, updated, headings[], mentions[], body`(마크다운 본문 12.7KB) | 17.4KB |

- **NPC 일반 종류가 없다.** `giver`(퀘스트 제공자)만 있다. 일반 NPC나 몹을 이름으로 찾으면 빈 결과가 나온다 `[관찰]`.
- **koKR은 preview만 준다**: 한국어 이름, 툴팁 몇 줄, "Where to find it" 목록뿐이다. 마법 옷감 koKR 레코드로 확인했다. 포에버 신규 퀘스트(79192)의 koKR preview에는 한국어 퀘스트 설명 한 줄이 들어 있다 `[관찰]`.
- **경매가, 드롭률은 MCP 응답에 없다.** 전체 레코드로 받은 아이템 3개와 `/sources` 필드 1건에는 판매가(`sellPrice`)만 있었다. 던전 `lootRates`도 `{}`였다. 아이템 `sources`는 던전 보스 드롭만 있고 일반 몹 드롭은 비어 있다(리넨 옷감 `[]`, 스마이트의 거대한 해머만 보스 1개) `[관찰]`. 그래서 `docs/20` 4절의 "가격·드롭은 원격에만"이라는 서술은 MCP 기준으로 `[미검증]`이다.
- 원격도 레벨 60을 넘는 항목은 뺀다. 판본은 포에버다(`/forever/` 경로, 캠핑, legacy, 신규 던전 알카즈 감옥 등) `[관찰]`.

## 3. 로컬 대조

로컬 DB: 61.0MB, 읽기 전용 URI로 쿼리했다. 결측은 NULL, 빈 문자열, `[]`의 비율이다 `[관찰]`.

### 3.1 종류별

| 원격 kind | 로컬 테이블(행) | 판정 | 근거(결측률 등) |
|---|---|---|---|
| item | `items` 25,845 | **일부** | ID, 이름, 품질, 아이콘, 템렙, 요구 레벨, 분류가 있다(품질 결측 27%, name_ko 10%). 드롭은 로컬이 더 많다(`npc_drops`, 상인, 보상 중 하나라도 있는 아이템 14,681). 다만 **판매가, 귀속, 착용 부위, 중첩, 능력치, 무기 피해는 없다**. 사용 효과 문장은 있지만 1,588개에 변수가 남아 있다 |
| recipe | `recipes` 2,626 | **있음** | 재료(결측 5%), 결과, 숙련 구간, 도안. 없는 것은 시전 시간, 도구, 작업대 |
| ability | `abilities` 3,783 | **일부** | 랭크, 습득 레벨(결측 16%). 재사용 대기시간, 비용, 시전, 풀린 툴팁은 없다 |
| spell | `spells` 30,748 | **일부** | 이름, 아이콘, 학파, 시전·사거리 **인덱스**만 있다. 설명 결측 42%, 변수가 남은 설명 13,453개. 지속시간, 재사용 대기시간, 사거리 값은 없다 |
| enchant | `enchants` 2,220 + `recipes` | 있음 | 효과, 재료, 숙련 구간, 도안 |
| talent | `talents` 432, `talent_nodes` 559 | 있음 | 행, 열, 최대 랭크, 필요 포인트, 선행 |
| legacy | `talent_trees` 1187/1188/1189(노드 9개씩) | **데이터 있음, 도구 없음** | `local_talent`가 직업 트리(`is_primary=1`)만 연다. legacy 트리를 여는 도구가 없다. `docs/14` 11.7절의 "원천이 없다"는 고쳐야 한다 |
| race | `races` 58 | 있음 | 종족 특성 주문(예: 대단한 사냥꾼 1259721)이 있다. `lore_ko` 결측 41%. 풀린 툴팁은 없다 |
| quest | `quests` 6,093 | **로컬이 더 많음** | 원격은 preview. 다만 **포에버 신규(delta) 1,678개는 `objectives_ko` 결측 100%**(1,678/1,678) |
| giver | `npcs` 15,571 + `locations` 157,197 | **로컬이 더 많음** | 좌표가 있다. 다만 **delta NPC 5,432개는 `name_ko` 결측 100%**(전체 결측 42%) |
| camp | 아이템, 제작법, 주문만(예: 279990, 1263078) | **없음(구조)** | 단계, 상위 시설, 지속·재사용 시간, 재료 묶음 구조가 없다 |
| dungeon | `dungeons` 76, `dungeon_entrances` 40 | **일부** | 지도, 보스 이름. `dungeons.level_min` 결측 100%이지만 입구 표(OpenMap)에 레벨이 있다. 보스 체력, 보스 기술 목록, 공략 글은 없다 |
| achievement | `achievements` 474 | 로컬이 더 많음 | 원격은 preview. `description_ko` 결측 17%, 점수 0 또는 NULL이 460개 |
| faction | `factions` 249 | 로컬이 더 많음 | 원격은 preview. `description_ko` 결측 77% |
| guide | 위키 `wiki/guides/*` 3쪽 | **없음** | 편집 글이다. 1차 출처가 없다 |

### 3.2 같은 개체 값 비교 (12개)

| 개체 | 비교 필드 | 결과 |
|---|---|---|
| 아이템 4338 마법 옷감 | 품질, 템렙, 아이콘 132892 | 일치. 판매가 250은 로컬에 없다(`ItemSparse.SellPrice` 원본은 250) |
| 아이템 3041 | 품질 2, 템렙 31, 요구 26, 아이콘 | 일치. 원격의 민첩 4, 장착 시 귀속, 판매가 3769는 로컬에 없다(원본 CSV `Bonding 2`, `SellPrice 3769`, 능력치 종류 3 = 민첩, 수치 열은 못 찾음) |
| 제작법 2660 조잡한 숫돌 | 재료, 숙련 15/55 | 일치 |
| 마부 27837 | 재료 4종, 숙련 310/350, 도안 22392 | 일치 |
| 특성 아드레날린 촉진 | 행 6, 열 1, 필요 포인트 30 | 일치 |
| legacy 물물교환(노드 110286) | 최대 2, 필요 5 | 일치. 위치는 원격 행 1/열 1, 로컬 행 0/열 2로 다르다(계산식 차이로 본다 `[추정]`) |
| 퀘스트 4294 | 레벨 56, 최소 48 | 일치 |
| 퀘스트 79192 디딤돌(포에버 신규) | 레벨 24, 최소 14 | 일치. 원격 koKR preview의 한국어 설명은 로컬에 없다 |
| NPC 246 | 좌표 34.5, 84.2 / 34.49, 84.25 | 일치(반올림) |
| 던전 알카즈 감옥 | 지도 2994 | 일치. 레벨은 원격 48~53(보스 50~53), 로컬 입구 표 48~55. 어느 쪽이 맞는지는 `[미검증]` |
| 업적 62014, 평판 891 | 이름, 설명 | 일치 |
| 주문 14253, 기술 355(도발) | 이름 | 일치. 원격의 지속 8초, 사거리 30, 재사용 대기시간 8초는 로컬에 없다 |

ID, 이름, 레벨, 재료, 숙련 구간처럼 양쪽에 다 있는 정적 값은 모두 일치했다. 다른 것은 두 건이다. legacy 노드 위치(배치 계산식 차이로 본다)와 알카즈 감옥 레벨 범위(원천이 다르다: 원격 대 OpenMap 위키 표)다. 나머지 차이는 모두 **로컬에 없는 필드**에서 나온다 `[관찰, 표본 12개]`.

## 4. 실제 사용량 기반 우선순위

기록: 평가 기준선 `tools/wowf_ask/eval_grounding/runs/2026-12-03-baseline.json`(74문항, 사전 조회 도입 전)의 원격 호출 15회를 모두 분류했다. 서비스 기록에는 도구별 기록이 없다. `costs.jsonl` 91행은 질의 단위이고, `threads/*.json` 4개에는 도구 이름이 없다 `[관찰]`. 그래서 실사용 표본은 이 15회뿐이다.

| 분류 | 횟수 | 호출 (문항: 인자 요지) | 원인 |
|---|---:|---|---|
| 빈 결과 | 9 | place_08·npc_04: `kind=camp`로 지명/NPC 검색. npc_03: 일반 NPC 한국어 검색. npc_05: `kind=guide`로 NPC 검색. general_01·02·03: 일반 용어(어그로, DPS, 휴식 경험치). item_05 ×2: koKR에 영어 이름, 검색어에 종족·진영 덧붙임 | 라우팅: camp 오안내, NPC 종류 없음, 일반 용어는 원격 대상이 아님 |
| 로컬에 이미 있는 레코드 | 5 | item_02·item_06 아이템 검색, item_06 퀘스트 7794 preview(로컬 `quests`에 있음), recipe_04 제작법, general_01 도발 검색 | 기본 프롬프트의 "wowdb 1순위" |
| 원격에만 있는 필드 | 1 | general_01 도발 `get_entity`(재사용 대기시간 8초) | 주문 수치 공백 |

같은 11문항의 채점 결과(`2026-12-03-baseline.scored.json`)와 웹 호출을 함께 보면 다음과 같다 `[관찰]`.
- 10문항이 필수 항목을 맞혔다. 틀린 item_06(마법 옷감 보상)의 정답 퀘스트 5386 "낚시하는 날"은 로컬 `items.quest_rewards`에 이미 있었다. 원격이나 웹이 아니라 로컬 결과를 읽지 못한 문제다.
- 웹 호출 6회(item_05 1, item_06 2, general_03 3) 중 실제 데이터 공백에서 나온 것은 둘이다. 하나는 item_05 귀환석 효과다. 로컬 `effect_ko`에 문장은 있지만 `$z`(귀환 장소) 변수가 풀리지 않았다. 다른 하나는 general_03 휴식 경험치 규칙인데, 게임 규칙 설명이라 DB가 아니라 위키 문서로 채울 대상이다.

원격 호출 감소 추정 `[추정]`:

| 조치 | 이 표본에서 없앨 수 있는 wowdb 호출 | 함께 줄어드는 웹 호출 | 범주 |
|---|---:|---:|---|
| R1·R2 라우팅 수정(프롬프트 충돌 해소, camp 정정, NPC 종류 없음 명시, 일반 용어는 위키/웹) | 14 / 15 | item_06의 2회(로컬 보상 정보를 먼저 읽게 할 때) | general, npc, item, place, recipe |
| F2 주문·아이템 수치와 변수 풀이(재사용 대기시간, 지속시간, `$z` 등) | 1 / 15 | item_05의 1회 | general, ability, item |
| 위키에 일반 규칙 문서 추가(휴식 경험치 등) | 0 | general_03의 3회 | general |
| 남는 wowdb 호출 | 0 / 15 | - | 표본에는 guide나 던전 공략 질문이 없었다 |

- 표본이 작다(11문항). 질문 기반 수요는 CQ 198개 중 원격이 필요한 53개(`docs/20` 4절)와 `synth-eval-list` 문서로 다시 확인해야 한다. 수용 기준은 `docs/20` 3.5절과 같다(wowdb 사용 문항 15%를 8% 이하로, 정답 포함률 0.91 유지).
- 종류별 우선순위(채움 효과 순): ① spell/ability 수치(일반·기술 질문) ② item 속성(판매가, 귀속, 부위) ③ delta NPC 한국어 이름과 delta 퀘스트 한국어 목표(지금은 원격도 일부만 준다) ④ legacy 도구 노출 ⑤ 던전 레벨 연결. camp, guide, 던전 공략은 원격으로 남긴다.

## 5. 채움 계획 (승인 전 계획만)

공통: 출처 라벨은 지금 규칙을 따른다(도구 결과 `source`, `sources` 표, `NOTICE`/`THIRD_PARTY`). 판본은 `meta.build`(1.60.1.71139)로 표시한다. 원격 데이터는 어느 단계에서도 쓰지 않는다.

| 단계 | 내용 | 1차 출처 | 둘 곳 | 크기 증가 `[추정]` | 승인 |
|---|---|---|---|---|---|
| F0 | 도구와 프롬프트만 고친다(6절 R1~R3). legacy 트리(1187~1189)를 여는 `local_talent(tree=legacy)` 또는 `local_legacy` 추가 | 이미 있는 데이터 | 코드 | 0 | 불필요(구현 작업 지시만) |
| F1 | 내려받아 둔 `ItemSparse`(19,403행. 로컬 아이템 25,845개 중 18,806개를 덮는다 `[관찰]`)에서 `SellPrice, BuyPrice, Bonding, Stackable, InventoryType, ContainerSlots, RequiredSkill(Rank)`을 `items`에 넣는다. 아이템 `uses`(재료로 쓰는 제작법)는 `recipes.reagents` 역색인으로 만든다. `dungeons`에 `dungeon_entrances` 레벨을 연결한다 | wago DB2@71139(이미 받음), OpenMap(MIT) | 백엔드 로컬 DB | 1~2MB | 불필요(이미 채택한 원천) |
| F2 | 주문 수치: `SpellCooldowns`(존재 확인됨), `SpellCategories`, `SpellDuration`, `SpellRange`, `SpellCastTimes`, `SpellPower`(이 넷은 이 빌드에 있는지 `[미검증]`). 그다음 설명의 `$s1`, `$d`, `$t1` 변수를 풀어 `description_resolved_ko`를 만든다(주문 13,453개, 아이템 사용 효과 1,588개. `$z`처럼 플레이어 상태에 달린 변수는 "귀환 장소" 같은 일반 문구로 바꾼다). 제작법 도구는 `SpellTotems`/`TotemCategory` `[미검증]` | wago DB2@71139 | 백엔드 로컬 DB | 3~6MB | **필요(D1)**: 같은 원천에 테이블만 추가 |
| F2b | 아이템 능력치 수치와 무기 피해. `ItemSparse`에는 능력치 종류만 있고 수치 열이 없다 | wowsims/forever `db.json`(MIT, 포에버 클라이언트에서 생성) 또는 추가 DB2 `[미검증]` | 백엔드 로컬 DB | 1~2MB | **필요(D1)** |
| F3 | delta NPC 5,432개의 한국어 이름과 delta 퀘스트 1,678개의 한국어 목표 | 사용자 PC의 클라이언트 캐시 `Cache/WDB/koKR/creaturecache.wdb`(245KB), `questcache.wdb`(325KB)(이 PC에 있음 `[관찰]`, 형식 `[미검증]`). 또는 기존 게임 안 수집 경로(`data/db/collected/quest_titles_ko.json` 방식) | **사용자 로컬 전용**(git 제외, `data/db/collected`) | 1MB 미만 | **필요(D2)** |
| F4 | 원격에 남긴다: guide 본문, 던전 요약·역할별 조언·보스 체력, 캠핑 시설 구조, 빌드 이후 포에버 변경, 로컬 결과가 빈 경우 | 원격(질문 단위 개별 조회) | 저장 안 함 | 0 | 운영자 허가를 받으면 다시 판단(D3) |

**애드온 패키지와 백엔드 로컬 DB를 나눈다.**
- 백엔드 `data/db`(사용자 PC, git 제외): F1~F3 모두 여기에 둔다. 빌드 스크립트(`tools/wowf_db/build.py`)가 같은 빌드 고정 CSV로 다시 만든다. 클라이언트 빌드가 바뀌면 `SOURCES.lock.json`을 갱신하고 다시 빌드한다.
- 애드온 `WowfAskData`(배포, 크기와 라이선스 제약이 큼): **추가하지 않는다.** 판매가, 귀속, 능력치는 `GetItemInfo`/툴팁으로, 재사용 대기시간과 주문 설명은 주문 API/툴팁으로 게임 안에서 바로 읽힌다 `[추정: API 대응은 미검증]`. 애드온에 필요한 것은 클라이언트 API로 얻을 수 없는 것(드롭 출처, 퀘스트 제공자 좌표)뿐인데, 이것은 이미 계약 19절 범위에 들어 있다. 클라이언트 캐시에서 얻은 값(F3)은 사용자 PC 밖으로 내보내지 않는다.

## 6. 원격 호출 제거 설계

지금 azeroth.wiki에 닿는 경로는 넷이다 `[관찰: 코드]`.
1. 모델의 wowdb 도구 호출: `wowdb_proxy_mcp.py`(지연 접속 프록시)를 거친다.
2. 서비스의 이름 토큰 해석(`wowdb.Resolver`, `service.py`와 `eval_quest_location.py`): 로컬 DB를 먼저 보고, 없을 때만 `search`→`get_entity` 2회 조회하고 30일 동안 캐시한다. `client=None`이면 실제 `WowdbClient`를 쓴다. `prefetch.py`는 원격을 부르지 않는다.
3. 모델의 WebFetch: 위치 질문 프롬프트(`claude_runner.py` 193, 198행)가 azeroth.wiki `/forever/` 페이지를 웹 우선순위 1위로 지정한다.
4. 대시보드 아이콘: `dashboard_server.py`의 `ICON_HOST`가 azeroth.wiki에서 아이콘 이미지를 받는다. 클라이언트 BLP에서 아이콘을 만드는 `iconstore_blp.py`가 이미 있으므로 로컬로 바꿀 수 있다 `[추정]`.

아래 R1~R5는 1, 2번을 다룬다. 3번은 R1과 함께 "로컬에 좌표가 없을 때만"이라는 조건을 붙이면 된다. 4번은 질문 경로와 무관하므로 별도 작업이다.

| 순서 | 조치 | 내용 | 효과/비용 |
|---|---|---|---|
| R1 | 프롬프트 충돌 해소 | `SYSTEM_PROMPT`의 "외부 자료의 1순위 도구는 wowdb"와 "wowdb와 웹 가이드가 다르면 wowdb를 따른다"를 `LOCAL_PROMPT`(wowlocal 우선)와 맞춘다. 순서를 한 문장으로 정한다: 게임 API → 로컬 DB·위키 → (로컬이 비었거나 guide, 던전 공략, 캠핑, 빌드 이후 변경일 때만) wowdb → 웹 | 표본 15회 중 5회 |
| R2 | 종류 안내 정정 | "camp(사냥터)"를 "camp(캠핑 시설)"로 고친다(`SYSTEM_PROMPT`와 `LOCAL_PROMPT` 두 곳). wowdb에는 일반 NPC 종류가 없다는 점과 koKR 검색에는 한국어 이름을 써야 한다는 점을 적는다. 일반 용어 질문은 위키나 웹으로 보낸다 | 표본 15회 중 9회 |
| R3 | 프록시의 도구 설명 앞에 한 줄 덧붙이기 | 프록시는 `tools/list`를 로컬에서 답한다. 그래서 `wowdb_tools.json`은 그대로 두고, 응답할 때만 각 도구 `description` 앞에 "로컬 DB에 없을 때만 사용"을 붙일 수 있다. `--check-schema`는 `inputSchema`만 비교하도록 바꾼다 | 작다. 모델이 도구를 고를 때마다 보는 문장이라 효과가 있다 `[추정]` |
| R4 | (선택) 프록시 가드 | `kind`가 로컬이 덮는 종류(enchant, talent, achievement, faction. recipe와 race는 F2 이후)이면 원격에 보내지 않고 "wowlocal의 local_* 를 쓰라"는 **정상 결과**(`isError: false`)를 돌려준다. 오류로 돌려주면 `wd_calls`가 서킷 브레이커 실패로 센다 | 결정적이다. 다만 프록시가 정책을 알게 된다. R1~R3로 사용률이 목표(8%)에 들어오면 하지 않는다(KISS) |
| R5 | Resolver | 지금처럼 로컬 우선을 유지한다. F1~F2 이후 `s`, `i`는 ID 토큰이 대부분이므로 원격 폴백이 거의 안 일어난다 `[추정]`. 30일 디스크 캐시는 약관 해석 문제가 있다(D4) | 변경 없음 |

**프록시에서 로컬 우선 조회는 하지 않는다.** 프록시가 로컬 DB를 읽어 원격 응답처럼 돌려주면 근거 검증(`docs/16`)의 출처 구분(`src: local` 대 `wowdb`)이 흐려진다. 또 두 원천을 섞는 지점이 하나 더 생긴다. 로컬 데이터는 `wowlocal`로만 나가게 하고, 프록시는 원격 전달과 실패 변환만 맡긴다.

위험과 충돌 규칙:
- **빌드 고정**: 로컬은 1.60.1.71139에 묶여 있고 서버 핫픽스는 반영하지 못한다. 클라이언트 고정 필드(ID, 이름, 랭크, 수치)는 로컬을 따르고, 서버나 관측 필드(보스 체력, 신규 콘텐츠의 존재, 빌드 이후 변경)는 원격을 따른다. 두 값이 다르면 답변에 둘 다 밝힌다.
- **판본 어긋남**: 클라이언트 빌드가 바뀌었는데 로컬 DB를 다시 만들지 않으면 로컬이 오래된다. `meta.build`와 클라이언트 빌드가 다르면 `wowlocal` 결과에 경고를 붙이는 방안이 있다(구현 별도).
- **"로컬에 없음 = 존재 안 함" 오판**: 지금 `LOCAL_PROMPT`의 단서("결과가 없다고 존재하지 않는다고 단정하지 않는다")를 유지한다. 원격은 이때 쓰는 확인 수단으로 남긴다.
- **원격 의존 축소 뒤의 접근 차단 위험**은 줄어든다. 질문 단위 소량 조회만 남기 때문이다.

## 7. 열린 결정 (사용자 판단)

| ID | 결정 | 선택지 | 권장 |
|---|---|---|---|
| D1 | F2/F2b: wago 테이블 추가(같은 빌드, 같은 원천)와 wowsims/forever(MIT) 사용 | 승인 / 보류 | 승인. 이미 채택한 원천이고 원격 의존을 직접 줄인다 |
| D2 | F3: 클라이언트 WDB 캐시를 읽기 전용으로 파싱할지, 게임 안 수집을 넓힐지 | WDB 파싱 / 게임 안 수집 / 안 함 | 사용자 결정(2026-12-05): 게임 클라이언트 캐시(creaturecache.wdb)를 읽는 방식은 개발 과정에서 학습 방식으로 쓴다. 배포 후에는 유지할 수 없는 방식이다. WDB 파싱은 개발자 PC 에서 NPC 이름을 모으는 학습 도구이며, 배포 빌드·최종 사용자 PC 는 게임 캐시를 읽지 않는다. 학습 결과는 DB 에 일반 행으로 들어간다. 사용자 결정(2026-12-05): 수집·학습값은 로컬 UI 에서 확인한 값의 수기 기록으로 보고 데이터 팩을 만들 때 거르지 않는다(`docs/14` 41.5절, `docs/25` 6절, `docs/33` R3). WDB 는 형식 문서가 없어 패치로 깨질 수 있고 캐시가 비워지는 원천이라, 형식 의존이 없는 게임 안 수집 확장이 더 안전하다. 퀘스트 목표와 오브젝트는 정하지 않았다. 원천 파일(캐시, 사이드카)은 사용자 PC 에만 두고 커밋하지 않는다 |
| D3 | 운영자(azeroth.wiki)에게 데이터 이용 허가를 문의할지 | 문의 / 안 함 | 선택. 허가가 없어도 F0~F3으로 표본 호출은 거의 다 없앨 수 있다 |
| D4 | 원격 이름 해석 결과의 30일 디스크 캐시(`entities_cache.json`, 지금 10항목) | 유지 / 단축 / 메모리 전용 | 소량이라 유지해도 되지만, 이전 조사(§7.3)는 디스크 장기 캐시를 피하라고 했다. 사용자가 정한다 |
| D5 | R4 프록시 가드 도입 | R1~R3 재평가 후 / 바로 | R1~R3 뒤 재평가 결과를 보고 정한다 |
| D6 | 애드온 패키지에 F1 필드 추가 | 추가 / 안 함 | 안 함(게임 API로 대체) |

## 8. 이번 작업의 원격 사용 기록

- 원격 요청: MCP `tools/call` 52회(`list_entities` 27, `get_entity` 21, `search` 4)와 `robots.txt`, `terms.md` 각 1회, 합계 54회. 한도는 100회 `[관찰]`.
- 받은 표본은 세션 임시 폴더에만 두었다. repo와 `data/`에는 저장하지 않았다. 이 문서에는 필드 이름과 비교에 필요한 숫자 몇 개만 옮겼다. 공략 글, 던전 요약, 역할별 조언의 본문은 옮기지 않았다.
- 로컬 DB는 `file:…/local.sqlite?mode=ro`로만 열었다.
