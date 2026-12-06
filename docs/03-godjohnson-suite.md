# 03. 갓존슨 통합 애드온 스위트 (설치된 애드온 21개 전부)

작성자 표기: "유튜버 갓존슨" `[관찰: TOC Author]`. v5.278 (2026-11-17), 라이선스 TOC: `GPL-3.0 (original code); third-party materials under their respective terms`. 정확한 수치/목록은 `generated/inventory.md` (로컬에서 `python -X utf8 tools/scan_addons.py` 로 생성, 저장소에는 없음).

버전 표기 주의: 위 v5.278 은 CurseForge 설치 파일(`GodJohnson-5.278.zip`, docs/02) 기준이고, 2-2절을 열람한 시점의 TOC 버전은 6.0.1 로 더 새 버전이다 `[관찰]`.

## 1. 폴더 구성 `[관찰]`
| 그룹 | 폴더 | 역할 | 로드 |
|---|---|---|---|
| 엔진 | `GodJohnsonEngineStartup` (3파일) | 게임 시작 시 이름/데미지 글꼴 적용 (`EarlyEngineFonts.lua`, `StartupFontStorage.lua`). SV: `GodJohnsonStartupFontDB`(계정), `...LegacyDB`(캐릭터). `LoadSavedVariablesFirst` | 상시, 다른 모든 것의 선행 |
| 본체 | `GodJohnsonGoldBorder` (1154파일, 485MB) | UI·기능 전부(Lua 약 350개) + Media 757파일. 의존: EngineStartup | 상시 |
| 데이터(LoD) | `GodJohnsonAtlasData` | 채집 히트맵·지형높이·월드 아틀라스 (`GatherHeatmapData411`, `TerrainHeights219`, `OpenMap/WorldAtlas`) | LoadOnDemand, 의존 GoldBorder |
| | `GodJohnsonBiSData` | 아이템 도감·추천 장비·획득처 (`BiSData`, `AcquisitionData`, `Acquisitions408`, `BiSQuestRewards452`) | LoD |
| | `GodJohnsonHunterPetData` | 사냥꾼 야수 도감 (`Data4114` 3.8MB, `PetHeatmapData4115`, `SOURCES.txt`) | LoD |
| | `GodJohnsonProfessionData` | 전문기술/제작법 (`ProfessionData472` 6.3MB 등 6개 Lua + `*-sources.txt`) | LoD |
| | `GodJohnsonRewardData` | 명예·평판 보상, 상인 (`Data416`, `RewardSearchData4113`, `MerchantGuide/SearchData4111`) | LoD |
| 글꼴 선택 | `GodJohnsonFontChoice_damage_1..7`, `_world_1..7` (14개) | 각 2파일(`.toc` + 54B `Profile.lua`). 이전 버전 글꼴 선택과의 호환용 스텁, "자동 관리". `X-GJ-StartupBit: damage:N / world:N` | LoD. 기본상태가 다름: damage_2,4 / world_1,2 만 `enabled`, 나머지 `disabled` (`_6`,`_7` 은 TOC가 짧음) |

※ `GodJohnsonFont`(본체 OptionalDeps)는 설치되어 있지 않다. 14개 FontChoice 의 enable 비트가 "현재 선택된 글꼴"의 저장 수단으로 보임 `[미검증: 코드 정독 필요]`.

## 2. 로드 그래프
```
GodJohnsonEngineStartup  (LoadSavedVariablesFirst)
   └─ GodJohnsonGoldBorder   ── OptionalDeps: Blizzard_UnitFrame, GodJohnsonFont*, Prat-3.0*, Questie*, Leatrix_Maps*   (*=미설치)
         ├─ AtlasData / BiSData / HunterPetData / ProfessionData / RewardData   (LoD, 필요할 때 로드)
FontChoice_damage_N / world_N   (독립, LoD, 엔진의 StartupBit 와 연동)
```
본체 TOC 로드 순서는 `CompanionCore.lua`(전역 `GJCompanion` 네임스페이스) → 오류 포착 → 공용(Theme/UI) → 가이드/던전/퀘스트 → 전투 보조 → 채팅/파티찾기/경매/GDKP → `MainShell5010.lua` → `GodJohnsonGoldBorder.lua`(마지막). 파일명 숫자(예 `Theme401`, `Data4114`)는 **기능/릴리스 번호 접미사** 관례 `[관찰, 의미는 추정]`.

## 2-1. 데이터 갱신 모델: 정적 배포 데이터 vs 런타임 수집 DB
| 구분 | 해당 | 읽히는 시점 | 바뀌는 조건 |
|---|---|---|---|
| **정적 배포 데이터** (읽기 전용 참조) | LoD 데이터 애드온 5종 전체, 본체의 `*Data*.lua`, `Dungeon*`/`Quest*`/`Map*Data` 류. 출처 문서 `*-sources.txt`, `SOURCES*.txt` 동봉 `[관찰]` | 로그인/`/reload` 때 파싱(LoD는 첫 `LoadAddOn` 시점) | **작성자가 새 버전을 배포 → CurseForge 업데이트**할 때만. 설치 후 게임 중에는 불변 |
| **런타임 수집 DB** (쓰기 가능) | TOC `SavedVariables`로 선언된 `GodJohnsonLootDB`, `AuctionDB`, `AltDB`, `ChatHistoryDB`, `BankDB`, `ErrorCaptureDB`, `GoldBorderDB`, `CompanionDB`(+ 엔진 폰트 DB) | 로드 시 디스크 → 메모리 | 플레이 중 메모리에서 실시간 갱신, **로그아웃/`/reload` 때 디스크에 기록** |

- 외부(디스크) 파일을 바꿔도 **리로드 전에는 반영되지 않는다.** 새 폴더/TOC 파일목록 변경은 클라이언트 재시작이 필요할 수 있음 `[미검증]`.
- 게임 내부 상태(인벤토리, 퀘스트, 위협, 경매 등)는 이벤트/API로 리로드 없이 실시간 반영.
- 정적 데이터를 직접 갱신하려면 데이터 Lua를 재생성해 AddOns에 쓰고 `/reload` 하는 파이프라인이 필요. 로컬 수정은 CurseForge 업데이트 때 덮어써진다(`02`).
- 계정 SV `GodJohnsonGoldBorder.lua` 크기 약 2.5MB `[관찰, 2026-11-21]` → 누적 DB는 로그아웃/리로드 지연의 원인이 될 수 있다.

### 데이터 소스: 애드온은 어디서 값을 얻나
- 애드온은 네트워크를 쓰지 못하고 **클라이언트가 노출하는 Lua API/이벤트(`C_*` 네임스페이스, `GetItemInfo` 등)** 만 호출한다. 값은 클라이언트가 이미 가진 데이터(로컬 게임 파일/캐시, 서버에서 받은 상태)에서 나온다.
- 일부 API는 비동기: 캐시에 없으면 서버 조회 후 `GET_ITEM_INFO_RECEIVED` 같은 이벤트로 도착. 일부 정보는 전투 중/보호 정보로 접근이 거부될 수 있음(갓존슨 5.277 "비공개 접근 거부" 처리 언급 `[관찰]`).
- 클라이언트에 없는 지식(공략, 드롭 확률, 동선)은 API로 얻을 수 없어서 갓존슨은 이를 정적 데이터 파일로 **동봉**한다. 위 표의 정적 배포 데이터가 이에 해당한다.
- 사용 가능한 API 목록/차이는 Forever 클라이언트 기준 확인 필요 (`06` TODO).

## 2-2. LoD 데이터 애드온 구조 `[관찰]`

열람 범위: 데이터 애드온 5개의 TOC, 파일 크기, 데이터 파일 첫 몇 줄의 머리말 주석, `*-sources.txt` 첫 부분, 본체의 `LoadAddOn` 호출 줄. 데이터 값은 repo 에 옮기지 않는다. 생성기(`tools/wowf_db`)는 갓존슨 폴더를 읽지 않는다(계약 19.5). 이 열람에서 본 TOC 버전은 **6.0.1**이다(머리말의 v5.278 보다 새 버전) `[관찰]`.

| 애드온 | 폴더 크기 | 큰 파일 | 머리말에 적힌 출처·성격 `[관찰]` |
|---|---:|---|---|
| `GodJohnsonBiSData` | 12,816,159 B | `ItemCatalogData315.lua` 8,544,757 B(행 51,409), `BiSItemFacts315` 2.27MB | "factual Blizzard client registration, build 1.60.1.71037 … public DB2 exports via wago.tools", "Not proof of release …" |
| `GodJohnsonProfessionData` | 7,022,312 B | `ProfessionData472` 6.3MB(8줄, 공유 좌표 배열) | wago DB2 + QuestieDB(고정 커밋) + 공개 사이트 사실. `*-sources.txt` 4개 |
| `GodJohnsonHunterPetData` | 4,026,817 B | `Data4114` 3.8MB | "coordinates are original observations, never invented", `SOURCES.txt`(확인일, URL) |
| `GodJohnsonRewardData` | 2,469,715 B | `Data416` 1.8MB | `checkedAt`, `build`, `sources{name,url}`를 표 안에 둠 |
| `GodJohnsonAtlasData` | 735,927 B | `TerrainHeights219` 383KB | 출처 해시, `Licenses/GatherHeatmap411.txt` |

- **형식**: `local C=GJCompanion` 후 `C.<이름><번호>={...}` 리터럴. 키 이름이 있는 행(`["id"]=17,["classID"]=4,...`)을 쓰고, 반복되는 좌표 레코드는 파일 앞 `local P={...}`에 두고 공유한다. 파일 이름 끝 숫자는 기능/릴리스 번호다.
- **로드**: 모두 `## LoadOnDemand: 1`, `## Dependencies: GodJohnsonGoldBorder`. 본체가 화면을 열 때 `C.Safe(C_AddOns and C_AddOns.LoadAddOn or LoadAddOn, '<이름>')`로 부른다. 도감 빌드 코드는 첫 로딩 문구가 그려진 뒤 `LoadAddOn`을 부르고, 모듈마다 다른 프레임에서 부르며, 색인만 시간 분할(coroutine)하고, **전투 중에는 기다린다**.
- **표기**: 데이터 파일 머리말 1~5줄(빌드, 원천, "증명이 아님" 단서), 본체 `Licenses/`에 데이터별 `*-sources.txt`(확인일, 빌드, 원천 URL, 건수, 하지 않은 추정). 본체 TOC 라이선스 문구는 `GPL-3.0 (original code); third-party materials under their respective terms`.
- 우리 애드온에 적용할 점과 적용하지 않을 점은 `docs/05` 의 LoD 데이터 애드온 규약에 있다.

## 3. SavedVariables (이름만) `[관찰]`
- 계정: `GodJohnsonGoldBorderDB, GodJohnsonCompanionDB, GodJohnsonLootDB, GodJohnsonAuctionDB, GodJohnsonAltDB, GodJohnsonErrorCaptureDB, GodJohnsonStartupFontDB`
- 캐릭터: `GodJohnsonChatHistoryDB, GodJohnsonBankDB, GodJohnsonStartupFontLegacyDB`

## 4. 기능 (FeatureDirectory500.lua: 카테고리 8, 기능 68)
| 카테고리 | 수 | 설명(원문 요지) |
|---|---:|---|
| 화면 · 길안내 `screen` | 18 | 글씨/화면 표시/길안내 |
| 수집 · 생활 `life` | 11 | 책, 전문기술, 가방/재료 |
| 퀘스트 · 성장 `growth` | 9 | 레벨업 안내, 직업 퀘스트, 훈련, 기술 등급 점검 |
| 장비 · 외형 `gear` | 7 | 장비/세트/획득 방법 |
| 던전 · 파티 `dungeon` | 6 | 던전 가이드, 파티찾기, 전리품 |
| 전투 도움 `combat` | 6 | 기술 쿨다운, 어그로 미터 등 |
| 설정 관리 `settings` | 6 | 아이콘, 설정 백업 |
| 채팅 · 거래 `social` | 5 | 채팅 알림, 거래 기록 |

기능별 제목 전체는 inventory 참고. 그 밖에 코드 파일명으로 확인되는 영역(`[관찰]`, 동작은 미검증): 위협/어그로 미터(`ThreatMeter408`), GDKP(`GDKP*`), 경매(`AuctionHouse*`, `AuctionPriceScan`), 부캐 인벤토리(`AltInventory*`), 자동인사(`AutoGreeting*`), 던전 지도/보스 HUD(`Dungeon*`, `BossHUD*`), 사냥꾼 펫(`HunterPet*`), 콤보/사거리/커서 효과, 편집모드·게임설정 프리셋(`EditModePreset5137`, `GameSettingsPreset5139`), 설정 이전/백업(`SettingsTransfer/Backup`, `ProfileShare`).

## 5. 슬래시 명령 `[관찰: SLASH_ 정의 grep]`
주요: `/gj`·`/갓존슨`(메인), `/gjgold`·`/금테`, `/gjaddons`, `/gjbug`(버그 리포트), `/gjerrors`, `/gjdebug`, `/gjperf`, `/폰트적용`·`/폰트복원`, `/위치초기화`, `/rl`·`/re`·`/ㄱㄷ`·`/기`·`/리`(리로드), `/gjrank`·`/스킬점검`. 나머지는 진단용(`/gj채팅점검`, `/gjcombattext`, `/gjfontcheck`, `/gjlive` 등). 전체 목록: inventory.

## 6. Media (485MB 중 대부분) `[관찰]`
`Media/` 757파일 487MB: Maps 124MB(72), Fonts 61MB(26), ClassQuest* 약 150MB, Notifications 340파일(알림음), Dots5089 등. 크기 상위 순위는 inventory "Media 하위 폴더".

## 7. 서드파티·라이선스 `[관찰]`
`Licenses/`(34파일), `FontLicenses/`(13파일). `THIRD_PARTY.txt`에 따르면: Atlas(nanderson11, GPL-2.0) 던전 지도 BLP 포함, AtlasLootClassic 은 ID 연관 정보 참고만(코드 미포함), 디자인 참고 Baganator/WeakAuras/MoveAny/AdvancedInterfaceOptions(코드 복사 없음), Leatrix Maps 는 외부 설치 안내(저작자 표기), PFQuest(MIT), LibRangeCheck, WhatsTraining 등 별도 라이선스 파일 존재. 지도 일부는 작성자가 이미지 생성 도구로 재작성했다고 명시. 폰트: Galmuri, Gmarket Sans, Paperlogy, DNF 비트비트, MapleStory, 경기천년제목, KCC 간판 등.

## 8. 작성자 문서
`README_KO.txt`(132KB)·`MANUAL_KO.txt`(108KB)·`CHANGELOG.txt`(379KB) 모두 실질적으로 **버전별 변경 기록 형식**. 최신 5.278 변경: 어그로 미터/직업도우미 성능 개선, 성기사 문장 타이머 수정, 재료 안내 보완, 전투문자 위치 오류(이 빌드의 기본 전투문자 한 줄 위치 계산) 참고 기록(4회까지 조용히, 5회째부터 제보 대상).
