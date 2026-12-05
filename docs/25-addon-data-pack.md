# 25. 정적 데이터 Lua 내보내기: 크기, 로드 시간, 메모리 측정

범위: `tools/wowf_db/export_lua.py` 가 로컬 DB(`data/db/local.sqlite`)의 정적 데이터를 WoW 애드온 형식의 Lua 표로 내보낼 때의 크기, 로드 시간, 메모리와 프로토타입 패키지 형식.
애드온은 데이터 패키지를 읽지 않는다. 정적 데이터는 서비스 로컬 DB 에 있고, 애드온은 서비스가 슬롯 refs 에 채운 값을 받는다(`docs/11` 19.4). 내보낸 패키지는 `data/addon_pack/`(gitignore)에만 두고 게임 AddOns 에 연결하지 않는다.
표기: `[관찰]` 이 PC에서 측정·확인, `[추정]` 관찰에서 끌어낸 판단, `[미검증]` 확인 안 함.

## 0. 요약

| 항목 | 값 |
|---|---|
| 갓존슨 LoD 데이터 5종 합계 | 27,070,930 B(약 25.8MB), 파일 최대 8.5MB `[관찰]` |
| 생성기 출력 `dev/WowfAskData`(`Data_*.lua`) | Data 6파일 2,547KB, lupa 로드 199ms, 메모리 +16.8MB `[관찰]` |
| 후보 21개 집합 전체를 Lua로 내보내면 | 추가 11.9MB(생성기 출력 포함 14.4MB), 로드 합 약 0.94초, 메모리 약 89MB `[관찰: lupa]` |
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

| 집합 | 행 | 원본 | Lua | 로드 ms | 메모리 | API 대체 | 쓰는 질문 | 원천/라이선스 |
|---|---:|---:|---:|---:|---:|---|---|---|
| 생성기 출력 `q/n/o/i/s` | 56,436 | - | 2,547KB | 199 | 16.8MB | 이름은 △(아이템·퀘스트 비동기) | 이름, 대표 좌표, 퀘스트 시작/끝 | QDB + wago |
| `quests_link` 선행·후속·진영·보상 | 6,093 | 2.1MB(quests) | 291KB | 26 | 3.4MB | × (선행 관계 API 없음) | "이 퀘 전에 뭐 해야 해", 체인 순서, 진영 | QDB |
| `npcs_ext` 부제·등급·우호·시설 | 12,981 | 1.0MB(npcs) | 325KB | 28 | 3.1MB | × (만나기 전 정보 없음) | "여관주인/조련사 어디", 정예 여부 | QDB |
| `zone_levels`(OpenMap 행만) | 42 | 5KB | 1KB | 0 | 9KB | × | 지역 레벨대 | OpenMap MIT |
| `dungeon_entrances`(OpenMap) | 40 | 5KB | 1KB | 0 | 14KB | × | 던전 입구·레벨 | OpenMap MIT + wago |
| `dungeons` | 76 | 27KB | 26KB | 1 | 140KB | △ | 보스 목록, 인원 | wago |
| `talents`(+간선·트리 수 KB) | 559 | 32KB | 24KB | 2 | 210KB | ○ 자기 직업 `C_Traits`만 | 특성 위치·선행 | wago |
| `abilities` | 3,783 | 291KB | 115KB | 9 | 1.0MB | × (배울 기술 레벨표 없음) | "몇 레벨에 무엇을 배우나" | wago |
| `recipes` | 2,626 | 347KB | 196KB | 14 | 2.6MB | △ 배운 전문기술 창 열 때만 | 재료·숙련 구간·도안 | wago |
| `enchants`, `factions`, `races`, `areas`, `achievements` | 4,405 | 247KB | 183KB | 9 | 1.5MB | 평판은 ○ 아는 것만 | 평판 소속, 지역 상위·진영 | wago |
| `items_source` 획득처 | 23,972 | 4.0MB(items) | 1,928KB | 167 → **84**(문자열화) | 19.6 → **8.0MB** | × (드롭·상인·보상 API 없음) | "어디서 얻나" | QDB + wago |
| `npc_spawns_all` 전체 좌표 | 9,000 | 5.6MB(locations) | 1,698KB | 173 → **28** | 8.8 → **3.8MB** | × | 모든 출현 지점, 지도 점 | QDB |
| `object_spawns_all` | 5,149 | 〃 | 943KB | 66 | 4.9MB | × | 채집물·퀘스트 오브젝트 위치 | QDB |
| `names_index_ko` 한국어 이름 → ID | 37,419 | 2.5MB | 1,703KB | 110 | 11.2MB | × | 애드온이 **이름으로** 찾기 | QDB + wago |
| `quest_objectives_ko` | 3,560 | (quests) | 568KB | 8 | 1.3MB | △ 로그에 있는 퀘스트만 | 받기 전 목표 | QDB |
| `spells_all` 이름·랭크·아이콘 | 30,748 | 3.8MB | 1,345KB | 74 | 7.7MB | ○ `C_Spell.GetSpellName` | - | wago |
| `spell_desc_ko` | 17,915 | (spells) | 2,088KB | 43 | 5.2MB | ○ 툴팁(변수 풀린 문장) `[미검증]` | - | wago |
| `item_text_ko` 효과·설명 | 7,783 | (items) | 754KB | 12 | 2.1MB | ○ 툴팁 △ 캐시 | - | wago |
| Leatrix `map_pois` | 152 | 11KB | 5KB | 0 | 46KB | × | 영혼의 치유사, 포털 | **All Rights Reserved** |
| `quest_titles_ko`(게임 안 수집) | 1,824 | 86KB | - | - | - | - | - | 로컬 UI 에서 확인한 값의 수기 기록 |
| `sources`, `delta_overrides`, `traits_raw`, `locations` 원본 | - | 24MB | - | - | - | - | 근거 추적 | - |
| 위키(`wiki/`, 은어표 포함) | - | 43KB(현재) | - | - | - | × | 은어·규칙 | 자체 요약 |

관찰과 해석:
- **컴파일이 로드 시간의 대부분이다**(생성기 출력 q/n/o/i/s 168/199ms). 컴파일 비용은 생성되는 표 수에 비례한다. 행 안의 목록을 문자열(`"1,2,3"`)로 바꾸면 `npc_spawns_all`은 173→28ms, 메모리 8.8→3.8MB, `items_source`는 167→84ms, 19.6→8.0MB가 된다 `[관찰]`. 이름 역색인은 키 문자열이 지배해서 효과가 없다(110→130ms).
- 표 하나당 메모리가 파일 크기의 5~10배다(lupa 64비트). 그래서 **크기보다 메모리와 로드 시간이 상한을 정한다.**
- `abilities` 3,783행이 `spell_id` 키로 3,506개만 남는다(한 주문이 여러 기술 계열). 실제 패키지는 키당 목록으로 만든다.

## 3. 프로토타입 결과 `[관찰]`

- 명령: `python -X utf8 tools/wowf_db/export_lua.py pack --db <local.sqlite>` → `data/addon_pack/WowfAskDataZones/`(gitignore, `git check-ignore`로 확인). 파일: TOC 329 B, `Data_meta.lua` 324 B, `Data_zl1.lua` 886 B(42행 `[uiMapId]={min,max}`), 로더 `Data.lua` 696 B, `Licenses/OpenMap-MIT.txt` 1,573 B. 합계 3,808 B. build_id `91d0bab49602`.
- 이름은 싣지 않는다(`C_Map.GetMapInfo(uiMapId).name`). `zone_levels.faction`(wago 파생)도 빼서 단일 라이선스(MIT)를 유지했다.
- lupa 로드(TOC 순서, `loadstring(src)(addonName, T)`): 50회 중앙값 1.02ms(Lua 런타임 생성 0.08ms 포함). `WowfAskData.zl[1429]` = {1, 10}, `WowfAskData.packs.WowfAskDataZones.build_id` 일치.
- 시험 `tools/wowf_db/test_export_lua.py` 9개(합성 SQLite만 사용): 직렬화, 상수 상한 분할, OpenMap 행만 포함(Leatrix 누출 없음), build_id 결정성, `dev/`·게임 폴더 쓰기 거부, 읽기 전용 DB, lupa 로드·조회, 코어 패키지와 공존, 일부 표만 있는 DB 측정. lupa 있는 환경 9/9 통과, 없는 환경 7 통과 2 건너뜀. 기존 `tools/wowf_db` 시험 포함 102개 통과.
