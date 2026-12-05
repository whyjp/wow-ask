# 25. 애드온 데이터 패키지: 정적 데이터 한 파이프라인, 두 배포

작성 2026-12-03. 범위: 정적 데이터를 하나의 생성기에서 (a) 백엔드 로컬 DB(`data/db/local.sqlite`)와 (b) 애드온 LoD 데이터 패키지로 함께 배포하는 구조. 기존 계약 19(`docs/11` 19절, `docs/14` 5절의 `WowfAskData`)를 **넓히는** 설계이고, 새 체계를 따로 만들지 않는다.
표기: `[관찰]` 이 PC에서 측정·확인, `[추정]` 관찰에서 끌어낸 판단, `[미검증]` 확인 안 함.

**결정 반영**: 사용자 결정(2026-12-03) "데이터는 애드온에 최대한 포함한다. 웹 검색·위키·원격은 동적 데이터에, 정적 시맨틱 데이터는 애드온과 에이전트에 같이 배포한다. 못 찾은 경우에만 폴백 MCP"에 따라 `docs/24`의 D6("애드온 패키지에 추가 안 함")과 0절 결론 3을 **이 문서가 대체한다**. 단 크기·로드 시간·메모리·라이선스 숫자로 범위를 정한다(2·3절).

## 0. 요약

| 항목 | 값 |
|---|---|
| 갓존슨 LoD 데이터 5종 합계 | 27,070,930 B(약 25.8MB), 파일 최대 8.5MB `[관찰]` |
| 우리 코어 패키지 `WowfAskData`(현재) | Data 6파일 2,547KB, lupa 로드 199ms, 메모리 +16.8MB `[관찰]` |
| 후보 21개 집합 전체를 Lua로 내보내면 | 추가 11.9MB(코어 포함 14.4MB), 로드 합 약 0.94초, 메모리 약 89MB `[관찰: lupa]` |
| 권고(포함 A + 지연 B, 목록 열 문자열화) | 코어 2.5MB + A 1.1MB(상시 아님) + B 약 5.1MB = **약 8.7MB**. 질문 한 건에 실제로 로드되는 것은 그중 1~2개 모듈 |
| 프로토타입 `WowfAskDataZones` | 42행, 폴더 3,808 B, lupa 로드 약 1ms(런타임 생성 0.08ms 포함), 조회 확인 `[관찰]` |

## 1. 갓존슨 사례 (읽기 전용 열람, 파일 복사 없음)

열람 범위: 데이터 애드온 5개의 TOC, 파일 크기, 데이터 파일 첫 몇 줄의 머리말 주석, `*-sources.txt` 첫 부분, 본체의 `LoadAddOn` 호출 줄. 데이터 값은 이 문서와 repo에 옮기지 않았다. 생성기(`tools/wowf_db`)는 갓존슨 폴더를 읽지 않는다(계약 19.5 그대로). 현재 TOC 버전은 **6.0.1**이다(`docs/03`의 5.278은 오래됨) `[관찰]`.

| 애드온 | 폴더 크기 | 큰 파일 | 머리말에 적힌 출처·성격 `[관찰]` |
|---|---:|---|---|
| `GodJohnsonBiSData` | 12,816,159 B | `ItemCatalogData315.lua` 8,544,757 B(행 51,409), `BiSItemFacts315` 2.27MB | "factual Blizzard client registration, build 1.60.1.71037 … public DB2 exports via wago.tools", "Not proof of release …" |
| `GodJohnsonProfessionData` | 7,022,312 B | `ProfessionData472` 6.3MB(8줄, 공유 좌표 배열) | wago DB2 + QuestieDB(고정 커밋) + 공개 사이트 사실. `*-sources.txt` 4개 |
| `GodJohnsonHunterPetData` | 4,026,817 B | `Data4114` 3.8MB | "coordinates are original observations, never invented", `SOURCES.txt`(확인일, URL) |
| `GodJohnsonRewardData` | 2,469,715 B | `Data416` 1.8MB | `checkedAt`, `build`, `sources{name,url}`를 표 안에 둠 |
| `GodJohnsonAtlasData` | 735,927 B | `TerrainHeights219` 383KB | 출처 해시, `Licenses/GatherHeatmap411.txt` |

공통 관찰:
- **형식**: `local C=GJCompanion` 후 `C.<이름><번호>={...}` 리터럴. 키 이름이 있는 행(`["id"]=17,["classID"]=4,...`)을 쓰고, 반복되는 좌표 레코드는 파일 앞 `local P={...}`에 두고 공유한다. 파일 이름 끝 숫자는 기능/릴리스 번호다.
- **로드**: 모두 `## LoadOnDemand: 1`, `## Dependencies: GodJohnsonGoldBorder`. 본체가 화면을 열 때 `C.Safe(C_AddOns and C_AddOns.LoadAddOn or LoadAddOn, '<이름>')`로 부른다. 도감 빌드 코드는 "첫 로딩 문구가 그려진 뒤 LoadAddOn을 부르고, 모듈마다 다른 프레임에서, 색인만 시간 분할(coroutine)"하며 **전투 중에는 기다린다**.
- **표기**: 데이터 파일 머리말 1~5줄(빌드, 원천, "증명이 아님" 단서), 본체 `Licenses/`에 데이터별 `*-sources.txt`(확인일, 빌드, 원천 URL, 건수, 하지 않은 추정). 본체 TOC 라이선스 문구는 `GPL-3.0 (original code); third-party materials under their respective terms`(`docs/03`).

| 따라 할 것 | 따르지 않을 것 |
|---|---|
| 기능별 LoD 분할, 화면/질문을 열 때만 로드 | 키 이름 행(`["classID"]=`): 우리는 위치 인덱스 행(`{a,b,c}`)이 더 작다 |
| 데이터 파일 머리말에 빌드·원천·"증명 아님" | 본체 전역 네임스페이스 의존(`Dependencies`): 우리 패키지는 의존 없이 전역 `WowfAskData`에 합친다(지금 방식) |
| 데이터 집합별 sources 문서(확인일, 건수, 추정 안 한 것) | 웹 사이트 사실을 손으로 옮기는 것: 우리는 고정 sha 원천과 생성기로만 만든다 |
| 로딩 문구 → 다음 프레임 로드, 전투 중 지연, 색인은 시간 분할 | |
| 공유 배열로 반복 좌표 줄이기 | |

## 2. 데이터 분류표 (실측)

측정: `tools/wowf_db/export_lua.py measure`. 로컬 DB(파일 수정 시각 2026-12-03T15:28:02, `generated_at` 13:35:07, 읽기 전용)에서 집합마다 후보 필드로 **전체**를 Lua로 내보내고, lupa 2.8(Lua 5.1)에서 `loadstring(src)(이름, T)`로 5회 실행한 중앙값이다. 원본 크기는 SQLite 열 값 바이트 합. 게임 안 시간과 메모리는 `[미검증]`(lupa 값은 비교용 상대값). 측정 산출물은 `data/addon_pack/_measure/`(gitignore).

API 열: `○`=애드온 코드가 이미 그 API를 호출한다(`dev/WowfAsk` `Chat/Refs.lua`, `State/State.lua`), 게임 동작은 `[미검증]`. `△`=비동기/조건부. `×`=대응 API 없음 `[추정]`.

| 집합 | 행 | 원본 | Lua | 로드 ms | 메모리 | API 대체 | 로컬로 답할 질문 | 원천/라이선스 | 권고 |
|---|---:|---:|---:|---:|---:|---|---|---|---|
| 코어 `q/n/o/i/s`(현재) | 56,436 | - | 2,547KB | 199 | 16.8MB | 이름은 △(아이템·퀘스트 비동기) | 이름, 대표 좌표, 퀘스트 시작/끝 | QDB + wago | **유지** |
| `quests_link` 선행·후속·진영·보상 | 6,093 | 2.1MB(quests) | 291KB | 26 | 3.4MB | × (선행 관계 API 없음) | "이 퀘 전에 뭐 해야 해", 체인 순서, 진영 | QDB | **포함 A** |
| `npcs_ext` 부제·등급·우호·시설 | 12,981 | 1.0MB(npcs) | 325KB | 28 | 3.1MB | × (만나기 전 정보 없음) | "여관주인/조련사 어디", 정예 여부 | QDB | **포함 A** |
| `zone_levels`(OpenMap 행만) | 42 | 5KB | 1KB | 0 | 9KB | × | 지역 레벨대 | OpenMap MIT | **포함 A**(프로토타입) |
| `dungeon_entrances`(OpenMap) | 40 | 5KB | 1KB | 0 | 14KB | × | 던전 입구·레벨 | OpenMap MIT + wago | **포함 A** |
| `dungeons` | 76 | 27KB | 26KB | 1 | 140KB | △ | 보스 목록, 인원 | wago | 포함 A |
| `talents`(+간선·트리 수 KB) | 559 | 32KB | 24KB | 2 | 210KB | ○ 자기 직업 `C_Traits`만 | 특성 위치·선행 | wago | 포함 A |
| `abilities` | 3,783 | 291KB | 115KB | 9 | 1.0MB | × (배울 기술 레벨표 없음) | "몇 레벨에 무엇을 배우나" | wago | 포함 A(키 중복 277 → 목록 값) |
| `recipes` | 2,626 | 347KB | 196KB | 14 | 2.6MB | △ 배운 전문기술 창 열 때만 | 재료·숙련 구간·도안 | wago | 포함 A |
| `enchants`, `factions`, `races`, `areas`, `achievements` | 4,405 | 247KB | 183KB | 9 | 1.5MB | 평판은 ○ 아는 것만 | 평판 소속, 지역 상위·진영 | wago | 포함 A |
| `items_source` 획득처 | 23,972 | 4.0MB(items) | 1,928KB | 167 → **84**(문자열화) | 19.6 → **8.0MB** | × (드롭·상인·보상 API 없음) | "어디서 얻나" | QDB + wago | **부분 포함 B**(목록 문자열화) |
| `npc_spawns_all` 전체 좌표 | 9,000 | 5.6MB(locations) | 1,698KB | 173 → **28** | 8.8 → **3.8MB** | × | 모든 출현 지점, 지도 점 | QDB | **부분 포함 B**(문자열화) |
| `object_spawns_all` | 5,149 | 〃 | 943KB | 66 | 4.9MB | × | 채집물·퀘스트 오브젝트 위치 | QDB | 부분 포함 B(문자열화) |
| `names_index_ko` 한국어 이름 → ID | 37,419 | 2.5MB | 1,703KB | 110 | 11.2MB | × | 애드온이 **이름으로** 찾기 | QDB + wago | **사용자 결정 U1** |
| `quest_objectives_ko` | 3,560 | (quests) | 568KB | 8 | 1.3MB | △ 로그에 있는 퀘스트만 | 받기 전 목표 | QDB | 부분 포함 B |
| `spells_all` 이름·랭크·아이콘 | 30,748 | 3.8MB | 1,345KB | 74 | 7.7MB | ○ `C_Spell.GetSpellName` | - | wago | **백엔드만**(API) |
| `spell_desc_ko` | 17,915 | (spells) | 2,088KB | 43 | 5.2MB | ○ 툴팁(변수 풀린 문장) `[미검증]` | - | wago | **백엔드만** |
| `item_text_ko` 효과·설명 | 7,783 | (items) | 754KB | 12 | 2.1MB | ○ 툴팁 △ 캐시 | - | wago | **백엔드만** |
| Leatrix `map_pois` | 152 | 11KB | 5KB | 0 | 46KB | × | 영혼의 치유사, 포털 | **All Rights Reserved** | **포함 금지** |
| `quest_titles_ko`(게임 안 수집) | 1,824 | 86KB | - | - | - | - | - | 로컬 UI 에서 확인한 값의 수기 기록 | 포함 가능(사용자 결정 2026-12-05, 6절) |
| `sources`, `delta_overrides`, `traits_raw`, `locations` 원본 | - | 24MB | - | - | - | - | 근거 추적 | - | **백엔드만** |
| 위키(`wiki/`, 은어표 포함) | - | 43KB(현재) | - | - | - | × | 은어·규칙 | 자체 요약 | 백엔드(RAG). 은어표만 소형 패키지 후보(U4) |

관찰과 해석:
- **컴파일이 로드 시간의 대부분이다**(코어 168/199ms). 컴파일 비용은 생성되는 표 수에 비례한다. 행 안의 목록을 문자열(`"1,2,3"`)로 바꾸면 `npc_spawns_all`은 173→28ms, 메모리 8.8→3.8MB, `items_source`는 167→84ms, 19.6→8.0MB가 된다 `[관찰]`. 이름 역색인은 키 문자열이 지배해서 효과가 없다(110→130ms).
- 표 하나당 메모리가 파일 크기의 5~10배다(lupa 64비트). 그래서 **크기보다 메모리와 로드 시간이 상한을 정한다.**
- `abilities` 3,783행이 `spell_id` 키로 3,506개만 남는다(한 주문이 여러 기술 계열). 실제 패키지는 키당 목록으로 만든다.

## 3. 패키지 구조 제안

```
WowfAskData        코어(현재 그대로): q n o i s + meta. HELLO 때 로드(caps db=1)
WowfAskDataLinks   A: ql(선행·후속·진영·보상) nx(NPC 부제·등급·시설) ab rc en tn/te fa rk ar ac dg   ~1.1MB  ~90ms
WowfAskDataZones   A: zl(지역 레벨대) de(던전 입구)                                         ~2KB   ~1ms  ← 프로토타입
WowfAskDataSources B: is(획득처, 목록 문자열)                                              ~1.8MB ~84ms
WowfAskDataSpawns  B: ns os(전체 좌표, 문자열 "ui,x,y,...") qo(퀘스트 목표)                  ~3.3MB ~110ms
WowfAskDataNames   U1 결정 시: nk(한국어 이름 → kind,id)                                     ~1.7MB ~110ms
```
- **같은 전역**: 모든 패키지는 `T.<키><번호> = {...}` 리터럴만 담고, 로더가 전역 `WowfAskData[<키>]`에 합친다. 패키지 메타는 `WowfAskData.packs[<애드온 이름>] = {build_id, schema, client_build, keys, rows}`. 코어 로더와 겹치지 않는다(프로토타입 시험이 공존을 확인).
- **청크 상한**: 파일 하나 = Lua 청크 하나, 고유 상수 12만 개(`build.MAX_CONSTANTS_PER_FILE`, Lua 5.1 한계 약 26만의 절반 이하). 파일 크기 목표 2MB 이하, 패키지 하나 4MB 이하(로드 1회가 한 프레임 예산을 크게 넘지 않게). 패키지 수가 늘면 기존 `WowfAskData2..9` 분할 규칙 대신 기능 이름을 쓴다.
- **인덱스**: 기본 키는 숫자 ID다(코어와 같음). 이름 역색인은 U1에서 정한다. 역관계(아이템 → 보상 퀘스트 등)는 생성기가 미리 만든다(애드온이 런타임에 색인을 만들지 않는다). 런타임 색인이 꼭 필요하면 갓존슨처럼 코루틴으로 프레임마다 나눈다.
- **한국어/영어**: 패키지에는 한국어만 싣는다(`name_ko`가 없으면 nil, 영어 대체 없음: `docs/14` 규칙). 영어는 백엔드만. 영어 클라이언트 지원은 지금 범위 밖이다.
- **로드 시점**: 코어만 HELLO 때. 나머지는 **질문 접수 시점에 질문 범주로 정해진 패키지만**(예: 퀘스트 체인 질문 → Links, 획득처 → Sources). 로딩 문구를 먼저 그리고 다음 프레임에 `LoadAddOn`, **전투 중에는 로드하지 않고** 백엔드 경로로 넘긴다. 한 번 로드하면 리로드 전까지 유지된다(LoD는 해제 불가).
- **예산**: 질문 1건당 추가 로드 150ms 이하(lupa 기준, 게임 안 `[미검증]` → 게임에서 `debugprofilestop`으로 재야 함), 세션 누적 메모리 +40MB 이하(코어 17MB 포함). 질문 응답은 백엔드 왕복(수 초)이 지배하므로 로드는 질문 전송과 겹쳐서 진행해 체감 지연에 더하지 않는다.

## 4. 같은 출처, 두 배포

```
SOURCES.lock.json(고정 sha) + wiki/ + vendor 추출 ── build.py ──→ data/db/local.sqlite (백엔드, meta.pack_build_id)
                                                            └──→ export_lua.py ──→ WowfAskData* 패키지 (T.meta.build_id, TOC X-WowfAsk-BuildId)
```
- **build_id**: `sha256(잠금 파일 바이트의 sha256 + PACK_SCHEMA + 집합별 내용 해시)` 앞 12자. 시각을 넣지 않으므로 같은 입력이면 같은 ID다(시험으로 확인: 같은 DB 두 번 → 같음, 행 추가 → 다름, 빠지는 Leatrix 행 추가 → 같음).
- **흐름(후속 구현)**:
  1. `build.py`가 SQLite를 만든 직후 `export_lua.py`의 같은 함수로 집합별 해시와 `build_id`를 계산해 SQLite `meta.pack_build_id`에 넣는다(백엔드는 Lua를 다시 만들지 않고 비교만 한다).
  2. 애드온 HELLO에 `db_build=<코어 build_id>`와 확장 패키지 목록 `packs=Links:<id>,Zones:<id>`를 더한다(지금 `db_sha7`, `caps db=1` 옆). 로드 전인 패키지는 TOC 메타(`C_AddOns.GetAddOnMetadata(name, "X-WowfAsk-BuildId")`)로 읽는다 `[미검증: 이 클라이언트의 X- 필드 지원]`.
  3. 백엔드가 `meta.pack_build_id`와 다르면: 애드온 로컬 답을 쓰지 않고 백엔드 답만 쓰며, 대시보드와 로그에 "애드온 데이터와 백엔드 DB 버전이 다름(다시 설치)"을 남긴다. 같으면 애드온이 이미 가진 사실은 응답에서 다시 보내지 않아도 된다(응답 크기 절약은 후속 측정).
- 생성물 위치: 지금은 `data/addon_pack/`(gitignore). 설치 연결(`install.ps1`)과 `dev/`로 옮기는 일은 후속 단계다. 코어 `dev/WowfAskData`는 이번에 건드리지 않았다.

## 5. 조회 순서(폴백 규칙)

순서: **① 애드온 로컬 패키지 → ② 백엔드 로컬 DB(`local_*`) → ③ 위키(RAG, 은어표) → ④ 원격(wowdb MCP, 웹 검색)**. 다음 단계로 넘어가는 조건은 아래뿐이다.

| 단계 | 넘어가는 조건(명시적) | 넘어가면 안 되는 경우 |
|---|---|---|
| ① 애드온 | 행이 없음(`nil`), 필요한 필드가 `nil`, 패키지 미설치·로드 실패·전투 중, `build_id` 불일치, 질문이 계산·비교·설명을 요구함(답 조립은 LLM) | 행이 있고 필드가 있으면 같은 사실을 ②로 다시 묻지 않는다 |
| ② `local_*` | 도구가 `isError`로 "로컬 DB 에 … 없습니다"/"찾지 못했습니다"를 돌려줌(`local_mcp.py`의 `ToolError`), 결과 필드가 `null`, 동적 데이터(경매가, 서버 상태, 핫픽스, 빌드 이후 변경), 공략·전략 서술(guide, 던전 역할 조언), 캠핑 시설 구조 | 필터로 빠진 결과(`faction_filtered`, "반대 진영 전용만 있습니다")는 **없음이 아니다**: 원격으로 가지 않고 그대로 답한다. `community`/`approx` 표시는 확인 필요 표시이지 미스가 아니다 |
| ③ 위키 | 은어·줄임말·일반 규칙(휴식 경험치, 어그로)이 아닌 개체 사실, 위키에 페이지 없음 | 은어는 ②보다 먼저 ③으로 풀어 개체 이름을 얻은 뒤 ②로 간다 |
| ④ 원격 | ①~③ 모두 미스이고, 질문이 개체 존재·값을 요구함. 또는 위 동적·공략 범주 | ID·이름·레벨·좌표·재료·특성처럼 로컬이 답한 정적 값을 "확인"하려고 부르지 않는다. 로컬과 원격이 다르면 둘 다 밝힌다(`docs/24` 6절) |

하네스·도구 설명에 옮길 문장:
1. "정적 게임 사실(이름, ID, 레벨, 좌표, 선행 퀘스트, 재료, 특성, 지역 레벨대)은 애드온이 보낸 로컬 사실과 `local_*` 도구로 답한다. 결과가 있으면 wowdb와 웹을 부르지 않는다."
2. "`local_*`가 '없습니다' 오류를 주거나 필요한 필드가 null일 때만 wowdb를 쓴다. 진영·종족·직업 필터로 빠진 결과는 없는 것이 아니다."
3. "경매가, 서버 상태, 패치·핫픽스, 공략·전략 글은 동적 데이터라서 처음부터 웹/원격 대상이다."
4. "은어나 줄임말은 위키 은어표로 먼저 정식 이름을 얻은 뒤 로컬 도구로 찾는다."
5. (wowdb 도구 설명 앞) "로컬 DB(wowlocal)와 위키에서 못 찾았을 때만 사용."
측정 지표(후속): 문항당 원격 호출 수, ② 미스 뒤 ④ 성공률, "로컬에 있었는데 원격을 부름" 건수(`docs/24` 4절 분류와 같은 방법).

## 6. 라이선스와 배포

"배포"가 무엇이냐에 따라 달라진다. 지금 정책은 개인용 로컬 앱이다(생성기를 사용자 PC에서 돌려 자기 AddOns에 넣음). 공개 배포(CurseForge 등)는 별도 결정(U2)이다.

| 원천 | 로컬 빌드 패키지 | 공개 패키지 | 표기 |
|---|---|---|---|
| QuestieDB(GPLv3 의도, 과거 기여분 불균일) | 포함 | 포함 가능하나 위험 0 아님. 생성기 소스 동봉(GPLv3 조건). 델타 계층의 Wowhead 유래 주석 권리 `[미검증]` | 기존 `Licenses/` 7종, 파일 머리말, 출처 줄 "자료: QuestieDB@sha7" |
| wago.tools DB2(Blizzard 데이터, 라이선스 없음) | 포함 | **갓존슨이 같은 방식으로 CurseForge에 배포 중**(`ItemCatalogData315`, 51,409행) `[관찰]`. 그래도 권리 고지 + 사실 값만, 위험 0 아님 | `Licenses/Blizzard-WagoDB2.txt`, 머리말 "증명이 아님" |
| OpenMap(MIT) | 포함 | 포함 | `Licenses/OpenMap-MIT.txt`(프로토타입에 동봉), Levels.lua 내용이 Warcraft Wiki 표를 옮긴 것이라는 단서 `[미검증]` |
| wowsims/forever(MIT) | 채택 시 포함(`docs/24` D1) | 포함. `sources`/`phase` 필드는 제외(상류 GPL-2.0/QDB 혼합) | `Licenses/WoWSims-MIT.txt` |
| Leatrix Maps(All Rights Reserved, 허락 미확인) | 백엔드 DB만(사용자 결정 2026-12-03) | 공개 데이터 팩(`docs/33` R3의 `local.sqlite`)에는 저작자 표기 후 포함(사용자 결정 2026-12-05, 허락 미확보, 남은 위험은 `docs/release-audit.md` 4절 11항). 애드온 데이터 패키지 생성기는 지금 `source LIKE 'openmap@%'`처럼 원천으로 Leatrix 행을 거른다(프로토타입 시험이 누출 없음을 확인). 애드온 패키지에도 넣을지는 사용자 결정 | `Licenses/Leatrix-NOTICE.txt`, `THIRD_PARTY.txt` |
| 원격(azeroth.wiki, 웹) | **금지**(약관: 대량 복제 금지) | 금지 | 질문 단위 조회만 |
| 게임 안 수집값(`quest_titles_ko`, WDB, 애드온 툴팁 NPC 이름) | 포함 | 포함 가능. 사용자 결정(2026-12-05): 로컬 UI 에서 확인한 값의 수기 기록으로 보고 데이터 팩을 만들 때 거르지 않는다. 값은 Blizzard 게임 클라이언트에서 읽은 것이고, 와스크는 패키징된 DB 에 대한 데이터 권리를 주장하지 않는다(`docs/14` 41.5, `docs/release-audit.md` 4절 13항) | - |

- CurseForge 업로드 크기 상한은 공식 문서에서 찾지 못했다 `[미검증]`. 참고로 이 PC에 CurseForge로 설치된 갓존슨 스위트는 약 508MB, LoD 데이터만 25.8MB다 `[관찰]`. 우리 권고 합계 약 8.7MB는 그 3분의 1이다.
- 클라이언트 영향: LoD 애드온은 로드 전에는 TOC만 읽힌다 `[추정]`. 로드 후 메모리는 리로드 전까지 남는다. 패키지 수 증가에 따른 애드온 목록 부담은 작다 `[추정]`.

## 7. 단계별 계획

| 단계 | 내용 | 산출 | 승인 |
|---|---|---|---|
| P0 (이번) | 설계, 전체 내보내기 측정, 프로토타입 `WowfAskDataZones`(OpenMap 레벨대) | `export_lua.py`, 시험 9개, 이 문서 | - |
| P1 | `build.py`가 `meta.pack_build_id` 기록, HELLO `db_build`/`packs`, 백엔드 대조 | 코드 | U3 |
| P2 | A 패키지 `WowfAskDataLinks`(약 1.1MB), 질문 범주 → 패키지 로드 표, 로딩 문구·전투 지연, 애드온이 찾은 사실을 Q 프레임에 첨부 | 코드, 게임 안 로드 시간 측정 | U1 |
| P3 | B 패키지(획득처, 전체 좌표, 목표). 목록 문자열화. 게임 안 메모리·시간 측정으로 예산 확인 | 코드, 측정 | - |
| P4 | 5절 폴백 문장을 하네스 프롬프트·도구 설명에 반영하고 원격 호출 수 재측정 | 평가 기록 | 하네스 담당과 협의 |
| P5 | 공개 배포 판단(라이선스 표 재확인, Leatrix·수집값 제외 검사 자동화) | `release-audit` 갱신 | U2 |

## 8. 사용자 결정 항목

| ID | 결정 | 선택지 | 권장 |
|---|---|---|---|
| U1 | 애드온이 직접 답할 범위 | (a) ID로 찾은 사실을 질문 프레임에 첨부하고 답은 LLM이 조립 / (b) 이름 역색인(1.7MB, 110ms, 11MB)까지 실어 애드온이 단독으로 짧은 답 | (a). 추론은 LLM 몫이라는 결정과 맞고, 역색인 비용을 피한다 |
| U2 | 배포 범위 | 로컬 빌드만 / 공개(CurseForge) | 로컬 빌드만 유지. 공개는 P5 감사 뒤 |
| U3 | 버전 불일치 처리 | 애드온 로컬 답 차단 / 경고만 | 차단(백엔드만 사용) + 경고 |
| U4 | 위키 은어표를 소형 패키지로 실을지 | 실음 / 백엔드만 | 은어표 크기가 확정된 뒤 정함(지금 위키 전체 43KB) |
| U5 | B 집합의 범위 축소 | 전체 / 퀘스트 관련 NPC·아이템만 | 전체(문자열화로 예산 안에 듦), 게임 안 측정 뒤 재판단 |

## 9. 프로토타입 결과 `[관찰]`

- 명령: `python -X utf8 tools/wowf_db/export_lua.py pack --db <local.sqlite>` → `data/addon_pack/WowfAskDataZones/`(gitignore, `git check-ignore`로 확인). 파일: TOC 329 B, `Data_meta.lua` 324 B, `Data_zl1.lua` 886 B(42행 `[uiMapId]={min,max}`), 로더 `Data.lua` 696 B, `Licenses/OpenMap-MIT.txt` 1,573 B. 합계 3,808 B. build_id `91d0bab49602`.
- 이름은 싣지 않는다(`C_Map.GetMapInfo(uiMapId).name`). `zone_levels.faction`(wago 파생)도 빼서 단일 라이선스(MIT)를 유지했다.
- lupa 로드(TOC 순서, `loadstring(src)(addonName, T)`): 50회 중앙값 1.02ms(Lua 런타임 생성 0.08ms 포함). `WowfAskData.zl[1429]` = {1, 10}, `WowfAskData.packs.WowfAskDataZones.build_id` 일치.
- 시험 `tools/wowf_db/test_export_lua.py` 9개(합성 SQLite만 사용): 직렬화, 상수 상한 분할, OpenMap 행만 포함(Leatrix 누출 없음), build_id 결정성, `dev/`·게임 폴더 쓰기 거부, 읽기 전용 DB, lupa 로드·조회, 코어 패키지와 공존, 일부 표만 있는 DB 측정. lupa 있는 환경 9/9 통과, 없는 환경 7 통과 2 건너뜀. 기존 `tools/wowf_db` 시험 포함 102개 통과.

## 10. 다른 문서에 필요한 후속 수정 (이 작업에서는 고치지 않음)
- `docs/24` 0절 결론 3, 5절 "애드온 패키지와 백엔드 로컬 DB를 나눈다", 7절 D6: "docs/25로 대체" 한 줄.
- `docs/14` 5절: 확장 패키지와 `packs` 메타, `build_id` 링크.
- `docs/index.md`: 25번 항목 추가. `docs/03`: 갓존슨 버전 6.0.1과 데이터 애드온 크기 갱신.
