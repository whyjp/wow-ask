# 26. 갓존슨 애드온 데이터 인벤토리와 취합 검증 설계

작성 2026-12-03. 상태: 조사·설계. 승인된 부분 구현 완료(2026-12-03): 1절 후보 ①②③, 5절 교차 검증(`value_conflicts`, `build check`). 결과는 `docs/14` 18~20절. ④ `ItemExtendedCost`는 받아 고정만 했다(73,567 B, 1,101행, sha256 `935925ea…`). `[관찰]` 이 표는 비용 구성(아이템 987행, 화폐 91행 중 상인의 호의 3402가 45행, 골드 9행, 평판·투기장 요구 0행)만 있고 **어느 상품에 붙는지는 없다**. 상품과 비용의 연결은 서버 상점 표(NPCVendor.ExtendedCost)라 클라이언트로는 판매처 비용을 채울 수 없다. 변환은 하지 않았다.
표기: `[관찰]` 이 PC에서 확인, `[추정]` 관찰에서 끌어낸 판단, `[미검증]` 확인하지 않음.
관련 문서: `docs/03`(갓존슨 스위트 구조), `docs/24`(원격 대 로컬 공백), `docs/25`(정적 데이터 Lua 내보내기 측정, 갓존슨 LoD 구조), `docs/14` 18~19절(아이템 속성, override 정책).

## 0. 요약

- 설치된 데이터 애드온은 갓존슨 데이터 5종(`GodJohnsonBiSData`, `GodJohnsonProfessionData`, `GodJohnsonHunterPetData`, `GodJohnsonRewardData`, `GodJohnsonAtlasData`)과 본체 `GodJohnsonGoldBorder`의 데이터 Lua, 그리고 `QuestieDB`, `Questie`, `QuestieTrace`, `Leatrix_Maps`다 `[관찰]`. Atlas, 던전, 탈것, 평판, 비행경로 전용 애드온은 따로 설치돼 있지 않다. 그 데이터는 갓존슨 본체 안에 있다.
- 갓존슨 데이터의 대부분은 **우리가 이미 쓰는 1차 원천을 더 오래된 빌드나 커밋으로 변환한 것**이다(wago DB2 70425~71037, QuestieDB 여러 커밋, wowsims). 이런 데이터는 원천에서 직접 다시 만들고, 갓존슨 사본은 교차 검증에만 쓴다.
- 갓존슨에만 있는 값은 네 종류다. (1) 웹 사이트에서 옮긴 사실(Wowhead 툴팁, wowf.io, daybreakforever, eternadex, wow-professions)은 약관 문제로 쓰지 않는다. (2) MIT 원천(What's Training 훈련 비용, pfQuest 한국어)은 원천에서 직접 받는 편이 낫다. (3) 갓존슨이 직접 쓴 안내 문장과 관찰 좌표(요리 교관 길안내, 야수 길들이기 관찰)는 라이선스를 확인하지 못했다 `[미검증]`. 쓰더라도 로컬 전용, git 제외로 한다(Leatrix 방식). (4) 그 밖의 것은 우리 DB에 이미 있다.
- 우선순위 공백 6개 중 넷(탈것, 직업 퀘스트, 요리 교관, 판매처)은 **우리 1차 원천의 빈 열을 채우면** 대부분 풀린다. 둘(주간 퀘스트, 무기 마법부여 귀속)은 1차 원천에 없고 갓존슨에도 구조화된 값이 없어 원격·위키로 남긴다(1절 표).
- 덤으로 발견한 것: wago로 들어온 아이템 1,879행의 `class_id/subclass_id`가 비어 있다. `Item.csv`로 모두 채울 수 있고, 그러면 탈것 아이템 조회가 29건에서 111건으로 늘어난다. QuestieDB와 클라이언트 `Item`의 분류가 다른 아이템도 2,064행이다(override 정책 후보).
- 검증 설계(5절): 출처가 둘 이상 겹치는 필드마다 비교 규칙을 정책 파일에 둔다. 저장값을 바꾼 것은 `value_overrides`, 비교만 하고 바꾸지 않은 불일치는 새 표 `value_conflicts`에 남긴다. 1차 원천끼리 불일치, 감사 누락, 비교 건수 급감은 `build check` 실패이고 커뮤니티 원천 불일치는 경고다.

## 1. 우선순위 표 (평가에서 원격 호출이 많았던 공백 먼저)

| 순위 | 공백 | 우리 로컬 DB 현황 `[관찰]` | 1차 원천으로 채우는 길 | 갓존슨 후보 | 남는 것 |
|---|---|---|---|---|---|
| 1 | 탈것(레벨, 비용, 아이템) | 탈것 아이템 111개가 `items`에 있으나 1,879행의 `class_id`가 비어 `class_id=15, subclass_id=5` 조회로는 29개만 나온다. 탈것 기술 `skill_lines` 762(탈것 타기) 등 9개 | `Item.csv` ClassID/SubclassID로 빈 분류 채우기(F1 후속). 판매가는 `items.buy_price`(F1), 평판 요구는 `ItemSparse.MinFactionID/MinReputation`(468행 값 있음), 명예 계급 요구는 `RequiredPVPRank`(449행) | `ItemCatalogData315`(71037, 탈것 126개, 우리와 같은 wago 원천) | 교관 훈련 비용(서버 값)과 포에버 변경 규칙은 위키·원격 |
| 2 | 직업 퀘스트(체인, 진행 안내) | `quests.class_mask` 1,109개, 선행·후속 열 있음 | QuestieDB 고정 커밋 그대로. 체인은 `docs/14` 13절 큐레이션 체인 | `ClassQuestData`, `ClassQuestLateData354`(QuestieDB 5c145e3 + Wowhead + pfQuest), 한국어 진행 안내 `ClassQuestWalkthroughData434` 등 | 한국어 진행 안내 문장은 갓존슨 고유 작성이라 라이선스 `[미검증]`. 로컬 전용 후보 |
| 3 | 요리 교관 | `npcs.subname_en LIKE '%Cooking%'` 27명, 좌표 있음 | 이미 있다. `local_place`/검색에서 직함으로 찾게 노출만 하면 된다 | `CookingDirections205`: 교관 18명. 18명 모두 우리 `npcs`에 있고 같은 지도에서 좌표 차이 2%p 안이다 | 갓존슨 고유 한국어 길안내(건물 안 위치)는 로컬 전용 후보 |
| 4 | 무기 마법부여 귀속 | `enchants` 2,220행(효과, 요구 기술). 마법부여 아이템의 `bonding`(F1) | 마법부여 재료·주문서 아이템의 귀속은 `items.bonding`으로 답할 수 있다. 마법부여가 걸린 무기의 귀속 변화는 클라이언트 표에 없다 `[관찰]` | 구조화된 값이 없다(본체 `TooltipTranslation438`에 툴팁 번역만) | 위키·원격 |
| 5 | 주간 퀘스트 | 표시 열 없음 | QuestieDB `questFlags`/`specialFlags`를 확인했다. 기본 데이터 4,244개 중 반복(specialFlags 1) 609개, 일일 0x1000과 주간 0x8000 비트는 0개다 `[관찰]`. 주간 여부는 1차 원천에 없다 | 구조화된 값이 없다(`MapQuestStartData`의 제목 문자열에 "주간"이 있을 뿐) | 위키·원격. 반복 여부(609개)만 로컬에 추가 가능 |
| 6 | 아이템 판매처(가격, 화폐, 평판) | `items.vendors` 3,715개(QuestieDB 판매 NPC), `buy_price`·`sell_price`(F1) | 명예·평판·화폐 비용은 클라이언트 `ItemExtendedCost` 표(wago, 새 표. 크기 미확인)와 `ItemSparse.MinFactionID/MinReputation`. 어느 상인이 어떤 비용으로 파는지는 서버 표(NPCVendor)라 클라이언트에 없다 | `RewardData/Data416`(명예 554, 평판 634, 상인의 호의 320 판매 항목). 상점 관측과 웹 사이트(daybreakforever, wowf.io) 출처 | 상인별 실제 비용은 관측 데이터다. 갓존슨 값은 웹 출처가 섞여 쓰지 않는다 |

우선 구현 후보(승인 필요): ① `items.class_id/subclass_id`를 `Item.csv`로 채우기(1,879행, 새 다운로드 없음). ② `ItemSparse.MinFactionID/MinReputation/RequiredPVPRank` 열 추가(새 다운로드 없음). ③ QuestieDB `specialFlags`로 반복 퀘스트 표시(새 다운로드 없음). ④ `ItemExtendedCost` 표 추가(새 wago 표, 받기 전에 크기 보고).

## 2. 인벤토리

열람 방법: TOC, 파일 크기, 머리말 주석, `*-sources.txt`, 상위 표 이름, 행 수를 셌다. 행 수는 `[숫자]=` 패턴을 센 근사값이다. 비교는 작업 폴더 새 빌드(`data/db/build_test`)와 했다. 파일은 repo에 복사하지 않았다.

### 2.1 Questie 계열과 Leatrix

| 애드온 | 데이터 | 라이선스 | 우리 DB | 비고 |
|---|---|---|---|---|
| `QuestieDB` 1.1.10 (Forever, baked) | 퀘스트, NPC, 아이템, 오브젝트 | GPLv3 의도, 과거 기여분 불균일(`LICENSE.md`) | 이미 원천이다 | TOC `X-BUILD-COMMIT`이 우리 잠금 sha `e1850586…`와 같다 `[관찰]`. 설치본을 읽을 필요가 없다 |
| `Questie` | 런타임 코드 | GPLv3 | 해당 없음 | 데이터 원천이 아님 |
| `QuestieTrace` | 퀘스트 관측 수집기(코드) | GPLv3(`LICENSE.md`) | 해당 없음 | 수집 결과는 SavedVariables(개인 데이터)라 읽지 않는다 |
| `Leatrix_Maps` | 지역 레벨, 지도 지점 | All Rights Reserved | `zone_levels`(leatrix 행), `map_pois` | `docs/14` 15절. 이미 로컬 추출(허락 미확인) |

### 2.2 갓존슨 데이터 애드온

| 애드온 / 파일 | 데이터 | 행 수(근사) | 원천(머리말·sources) `[관찰]` | 라이선스 판단 | 우리 DB 대비 |
|---|---|---|---|---|---|
| BiSData `ItemCatalogData315.lua` (8.3MB) | 아이템 등록 정보(분류, 부위, 아이콘, 품질, 템렙, 요구 레벨, 한/영 이름) | Item 32,009 / 상세 19,400 | wago DB2 1.60.1.71037(Item, ItemSparse, ItemSet, Spell) | Blizzard 게임 데이터(우리 wago와 같은 성격) | 우리가 71139로 직접 가짐. 값 비교: 품질·템렙·요구 레벨 18,803개, 착용 부위 25,825개 **모두 일치** `[관찰]` |
| BiSData `ItemSetCatalogData315.lua` | 세트 구성 | 541 | wago ItemSet 71037 | 같음 | 우리는 `item_set_id`(ItemSparse)만. ItemSet 표는 없음(추가 후보) |
| BiSData `BiSItemFacts315.lua` (2.2MB) | 능력치 수치 | 3,588 | wowsims(MIT), DB2 71037 | MIT | 우리가 wowsims 6d9f826으로 직접 가짐(9,872개) |
| BiSData `BiSData.lua`, `AcquisitionData.lua`, `Acquisitions408.lua`, `BiSQuestRewards452.lua` | 추천 장비, 획득처 | 수백~수천 | 공식 개발 글, Wowhead 툴팁, 공개 페이지 | 웹 출처 섞임 | 쓰지 않음. 획득처는 QuestieDB(드롭, 보상, 판매)가 있다 |
| ProfessionData `ProfessionData472.lua` (6.1MB) | 전문기술 제작법, 재료, 교관·숙련 구간 | 수천 | wago DB2 70425 + wowf.io 공개 페이지 | 웹 출처 섞임 | 제작법·재료는 우리 `recipes`(wago 71139). 교관 정보만 차이 |
| ProfessionData `ProfessionSearchData419.lua` | 제작 결과 아이템 사실 색인 | 2,302 | wago 70450 + Forever 툴팁 | 웹 출처 섞임 | 우리 `items`, `recipes`로 대체 가능 |
| ProfessionData `CookingDirections205.lua`, `FishingDirections205.lua`, `ProfessionMasters279.lua` | 요리·낚시 교관과 한국어 길안내 | 요리 18, 낚시 31 | 갓존슨 작성 + QuestieDB 좌표. `ProfessionMasters279`는 wow-professions.com | 길안내 문장은 갓존슨 고유 `[미검증]`. wow-professions 출처는 쓰지 않음 | 요리 교관 18명 모두 우리 `npcs`에 있고 좌표 2%p 안 `[관찰]` |
| ProfessionData `ProfessionPracticalData5165.lua`, `ProfessionSpecializationData354.lua`, `RoguePoisonCatalogue204.lua` | 전문기술 실용 안내, 전문화 | 소량 | 갓존슨 작성 + 공개 글 | `[미검증]` | 없음(안내 문장) |
| HunterPetData `Data4114.lua` (3.7MB), `PetHeatmapData4115.lua`, `PetDiscoveries279.lua` | 야수 길들이기 가능 여부, 위치 관찰, 능력치 배율 | 608 NPC | 관찰 + Wowhead 툴팁 | 관찰분은 갓존슨 고유 `[미검증]`, 툴팁분은 웹 | 우리 `npcs` 위치만. 길들이기 여부 없음 |
| RewardData `Data416.lua` (1.8MB), `RewardSearchData4113.lua` | 명예·평판·상인의 호의 보상, 비용, 판매 NPC | 1,508 판매 항목, 1,502 아이템 | wago 70450 + wowf.io API + Wowhead 툴팁 + 상점 관측 | 웹 출처 섞임 | 우리 `items.vendors`(NPC만), 비용 없음 |
| RewardData `MerchantSearchData4111.lua`, `MerchantGuideData4111.lua` | 상인의 호의 구매품, 초보 안내 | 880 | daybreakforever datamine, wowf.io, eternadex | 웹 출처 | 쓰지 않음 |
| AtlasData `GatherHeatmapData411.lua`, `TerrainHeights219.lua`, `OpenMap/WorldAtlas.lua` | 채집 히트맵, 지형 높이 | 1,777 타일 | 클라이언트 WDL/WDT(70938), QuestieDB 관찰 | 클라이언트 지형 파생 | 해당 없음(지도 표현용) |

### 2.3 갓존슨 본체(`GodJohnsonGoldBorder`)의 데이터 Lua (150KB 이상과 공백 관련)

| 파일 | 데이터 | 원천 `[관찰]` | 우리 DB 대비 |
|---|---|---|---|
| `DungeonLootDetails4201.lua` (3.4MB), `DungeonLootRelease196.lua`, `DungeonPublicReference.lua` | 던전 보스별 전리품, 아이템 상세 | AtlasLootClassic의 보스-아이템 대응(코드 없음), Wowhead 툴팁, Item/ItemSparse 70862 | 보스 전리품 표가 우리에게 없다. 보스-아이템 대응은 QuestieDB `npc_drops`(아이템 → NPC)로 역으로 만들 수 있다 |
| `DungeonLevel60Data4130.lua` | 60레벨 던전 안내, 입구 | QuestieDB e9a67d1 classic + AtlasLootClassic | 우리 `dungeons`, `dungeon_entrances`(OpenMap) |
| `DungeonMapSemantics314.lua` | 던전 지도 표식 | Atlas(GPL-2.0) | 없음(지도 표현용) |
| `ItemReferenceData5089.lua`, `ItemTranslation445.lua` | 아이템 세트 효과, 이름 번역 사전 | wago 70450, QuestieDB, pfQuest | 우리 `items.name_ko` 등 |
| `MapQuestStartData.lua`, `BagQuestItemGuide347.lua`, `DungeonQuestReadiness196.lua`, `DungeonOtherSteps259.lua` | 퀘스트 시작 위치, 퀘스트 아이템 용도 | QuestieDB 여러 커밋(4377c98, e1652ce) | 우리 `quests`, `items`(같은 원천 최신 커밋) |
| `ClassQuestData.lua`, `ClassQuestLateData354.lua`, `ClassQuestConditions.lua`, `ClassQuest*Guide434.lua`, `ClassQuestRewardData433.lua` | 직업 퀘스트 목록, 조건, 보상, 한국어 진행 안내 | QuestieDB 5c145e3, Wowhead Forever 직업 퀘스트 목록, pfQuest(MIT), 갓존슨 작성 | 퀘스트 ID 근사 984개 중 905개가 우리 `class_mask` 퀘스트와 겹친다(정규식 근사). 우리 쪽 직업 퀘스트 204개는 갓존슨 목록에 없다 |
| `MapServiceNPCData.lua` | 지도 시설 NPC(직업 교관 202, 전문기술 220, 여관 45, 경매 28, 은행 26, 야수 관리인 44, 무기 8) | QuestieDB 플래그 + Wowhead 지도 도구(직업 교관 추가분) | QuestieDB 분은 우리 `npcs.npc_flags`로 같다. Wowhead 분은 쓰지 않음 |
| `ClassTrainerLocations.lua` | 포에버 직업 교관 위치 | Wowhead mapper | 쓰지 않음 |
| 본체 `Licenses/TrainingPrices218.txt`, `WhatsTraining.txt` 대상 코드 | 직업 기술 훈련 비용과 레벨 | What's Training(MIT) 9.3.1/11.1.0 | 훈련 비용이 우리에게 없다. 원 프로젝트(What's Training)에서 받는 쪽이 낫다(공개 저장소 위치와 포에버 판은 질문 필요) |
| `MapTransportData.lua` | 이동 경로 | OpenMap + 클라이언트 표 | 우리 `map_pois`(Leatrix), OpenMap |

### 2.4 라이선스 판단과 처리 방침

| 분류 | 예 | 처리 |
|---|---|---|
| A. 우리가 이미 쓰는 1차 원천의 변환본 | wago DB2(70425~71037), QuestieDB(옛 커밋), wowsims | 갓존슨 사본을 쓰지 않고 원천에서 다시 만든다. 사본은 교차 검증 입력으로만 쓴다(5절). 그래도 파일을 repo에 넣지 않는다 |
| B. 오픈 라이선스 제3자 원천 | What's Training(MIT), pfQuest(MIT), Atlas(GPL-2.0), OpenMap(MIT) | 원 프로젝트에서 고정 커밋으로 받는다(wowsims와 같은 방식). 갓존슨의 변환본은 쓰지 않는다 |
| C. 웹 사이트에서 옮긴 사실 | Wowhead 툴팁·지도, wowf.io, daybreakforever datamine, eternadex, wow-professions | 쓰지 않는다(`docs/24`의 약관 판단과 같음). 섞인 파일은 통째로 제외한다 |
| D. 갓존슨 고유 작성(안내 문장, 관찰 좌표, 길들이기 관찰) | `CookingDirections205`의 길안내, `ClassQuest*Guide434`, HunterPet 관찰 | 본체 라이선스 문구 "GPL-3.0 (original code)"가 데이터·문장에도 적용되는지는 `[미검증]`. Leatrix 방식으로 **로컬 전용 어댑터, 추출 결과는 `data/`(git 제외)**에 두고 저작자 표기를 단다. 배포 확대는 저작자 확인 뒤에 한다 |

## 3. 파서 설계 (로컬 전용, 구현은 승인 뒤)

- 위치: `tools/wowf_db/godjohnson.py`(새 파일). `leatrix.py`와 같은 구조로 만든다: 설치본 찾기(`--game-root`), 읽기 전용, 결과는 `data/db/collected/godjohnson_extract.json`(git 제외). repo에는 코드와 시험용 합성 표본만 넣는다.
- Lua는 실행하지 않는다. 대상 표는 모두 `C.<이름><번호>={...}` 또는 `local x={...}` 리터럴이다 `[관찰]`. `api_catalog._Parser`로 표 하나씩만 읽고, 이름 참조나 호출이 섞인 항목은 버린 뒤 건수를 보고한다(`openmap.py` 방식).
- 고정: TOC 버전과 파일별 SHA-256을 추출 파일 머리에 기록한다. 버전이 바뀌면 비교 리포트에 "원천 변경"으로 표시한다(빌드는 막지 않는다).
- 1차 대상(분류 A, D만): `ItemCatalogData315`(검증용), `BiSItemFacts315`(검증용), `CookingDirections205`·`FishingDirections205`(D, 로컬 전용), `MapServiceNPCData`의 QuestieDB 분(검증용). 분류 C가 섞인 파일은 읽지 않는다.
- 개인 정보: 갓존슨 데이터 파일에는 캐릭터 기록이 없다고 머리말이 밝힌다 `[관찰]`. 어댑터는 `WTF/`와 SavedVariables를 읽지 않는다.

## 4. 값 충돌 확인 결과 `[관찰]`

| 비교 | 대상 | 결과 |
|---|---|---|
| 갓존슨 `ItemCatalogData315`(71037) 대 우리 `items`(71139 + override 정책) | 품질·템렙·요구 레벨 18,803개, 착용 부위 25,825개 | 불일치 0 |
| 갓존슨 요리 교관 18명 대 우리 `npcs`/`locations` | 같은 지도에서 좌표 거리 | 18명 모두 2%p 안 |
| 갓존슨 직업 퀘스트 ID(근사) 대 우리 `class_mask` 퀘스트 | 집합 | 905개가 겹치고 우리에게만 있는 것 204개, 갓존슨에만 있는 것 약 79개(정규식 근사, 정확한 비교는 어댑터 구현 뒤) |
| 우리 `items.class_id` 대 클라이언트 `Item.csv` | 분류 | 1,879행이 비어 있고(전부 채울 수 있음) 2,064행이 다르다. QuestieDB 델타 계층이 바꾼 분류(279행)도 포함 `[추정]` |
| 설치 QuestieDB 대 우리 잠금 | 빌드 커밋 | 같음(`e1850586`) |

## 5. 취합 검증 설계

### 5.1 원칙
1. 같은 필드를 둘 이상의 출처가 주면 정책 파일(`override_policy.json`)의 우선순위대로 하나를 저장한다(`docs/14` 19절. 포에버 클라이언트 값 우선).
2. 저장값을 원본과 다른 값으로 **바꾼** 경우는 지금처럼 `value_overrides`에 남긴다.
3. 저장값을 바꾸지 않고 **비교만** 한 불일치(검증용 출처, 나란히 두는 커뮤니티 값)는 새 표 `value_conflicts`에 남긴다. 두 표를 나누는 이유: override는 저장값의 내력이고, conflict는 출처 품질 신호다.
4. 커뮤니티 출처끼리의 불일치는 경고로만 남기고, 같은 빌드 1차 원천끼리의 불일치와 감사 누락은 실패로 처리한다.

### 5.2 정책 파일 확장 (스키마 2)
규칙마다 `cross_check` 블록을 더한다.
```json
"cross_check": {
  "compare_with": ["wowsims/forever", "godjohnson:ItemCatalogData315"],
  "tolerance": {"kind": "exact"},
  "on_mismatch": "conflict_row",
  "severity": {"first_party": "fail", "derived": "warn", "community": "warn"},
  "min_compared": 3000
}
```
- `tolerance.kind`: `exact`(정수·코드), `abs`(좌표 `{"abs": 2.0}`, 지도 백분율 %p), `range_overlap`(레벨 범위: 두 범위가 겹치면 일치, 끝값 차이는 정보로 남김), `set`(판매 NPC, 퀘스트 목록: 차집합 크기), `text_norm`(이름: 공백·문장부호 정규화 후 같음).
- `severity`는 비교 상대의 등급으로 고른다. `first_party`는 같은 빌드 wago 표와 고정 QuestieDB, `derived`는 1차 원천의 변환본(wowsims, 갓존슨 분류 A), `community`는 OpenMap, Leatrix, 갓존슨 분류 D다.
- `min_compared`: 비교 건수가 이보다 적으면 실패다(원천 파싱이 깨졌을 가능성).

### 5.3 필드별 규칙 (초안)

| 필드 | 저장 우선순위 | 비교 상대 | 허용 오차 | 불일치 처리 | 등급 |
|---|---|---|---|---|---|
| items.quality | ItemSparse > wowsims | wowsims, 갓존슨 Item 카탈로그 | exact | conflict 행 | derived: warn |
| items.item_level, required_level | ItemSparse > QuestieDB > wowsims | QuestieDB(원본), wowsims, 갓존슨 | exact | 저장값 변경 → override(지금 구현) + 의심 표시. 검증용 출처 불일치 → conflict | QuestieDB: 기록만, wowsims: warn |
| items.inventory_type, class_id, subclass_id | ItemSparse > Item > QuestieDB | Item.csv(같은 빌드) | exact | ItemSparse 대 Item 불일치는 fail(같은 빌드 1차 원천). QuestieDB 분류 교체는 override | first_party: fail |
| items.stats | wowsims | ItemSparse 능력치 종류(StatModifier), 갓존슨 BiSItemFacts | 종류 집합 같음 / 수치 exact | conflict | derived: warn. 지금 접미사 없는 5,049개 중 11개 다름 |
| npcs 위치(대표 좌표) | QuestieDB | 갓존슨 시설 NPC, 요리 교관 | abs 2.0%p, 같은 ui_map_id | conflict(거리 포함) | community: warn |
| dungeons.level_min/max | OpenMap 입구 | Leatrix, ContentTuning(조율 레벨) | range_overlap. 조율 레벨이 범위 밖이면 표시 | conflict(지금은 응답의 `agree:false`) | community: warn |
| zone_levels | 출처별 행 | OpenMap 대 Leatrix | range_overlap | conflict | community: warn |
| quests.name_ko | 클라이언트 제목 > QuestieDB l10n | 갓존슨 퀘스트 제목 | text_norm | 저장값 변경 → override(지금), 검증용 불일치 → conflict | derived: warn |
| items.vendors | QuestieDB | 갓존슨 판매 항목(분류 C라 쓰지 않음) | set | 비교하지 않는다 | - |
| class quests 집합 | QuestieDB | 갓존슨 직업 퀘스트 목록 | set(차집합 보고) | conflict 요약 1행 | derived: warn |

### 5.4 표와 리포트 형식
- `value_conflicts(table_name, row_id, field, stored_value, stored_source, other_value, other_source, rule_id, tolerance, delta, severity, build_id)`.
- 빌드는 `meta.validation_report`에 규칙별 JSON을 남긴다.
```json
{"rule_id": "item_level_client_wins", "compared": 18806, "agree": 18574, "disagree": 232,
 "by_source": {"QuestieDB": {"compared": 18806, "disagree": 232, "severity": "record"},
               "wowsims": {"compared": 5903, "disagree": 0, "severity": "warn"}},
 "suspect": 1, "status": "pass", "examples": [{"id": 3663, "stored": 1, "other": 16, "source": "QuestieDB"}]}
```
- `python -X utf8 tools/wowf_db/build.py validate`가 이 리포트를 표로 출력한다(지금의 `overrides` 명령을 넓힌다). 예시는 규칙마다 10개까지.

### 5.5 build 실패 기준 (`build check`)
1. 정책 파일 스키마 오류, 정책에 없는 규칙 id의 감사·충돌 행.
2. override 감사 누락 > 0, 최종 값이 정책 우선순위와 다름 > 0(지금 구현).
3. 같은 빌드 1차 원천끼리 exact 필드 불일치 > 0(예: ItemSparse 대 Item 착용 부위).
4. 규칙의 비교 건수가 `min_compared` 미만이거나 직전 빌드 대비 20% 넘게 줄어듦(직전 값은 `meta.validation_report`에서 읽음).
5. derived/community 불일치는 실패가 아니다. 다만 불일치율이 직전 빌드 대비 두 배를 넘으면 경고를 강조한다.

## 6. 질문 (웹 조사 필요, team-lead 경유 Aside)

1. What's Training(MIT)의 공개 저장소 위치와 포에버 1.60.1용 직업 기술 훈련 비용 데이터의 최신 판, 라이선스 파일 위치는?
2. 갓존슨 통합 애드온(CurseForge "godjohnson-portrait-border")의 배포 페이지가 데이터 파일과 작성 안내 문장의 라이선스를 코드와 같은 GPL-3.0으로 밝히는가?
3. WoW Forever에서 주간 퀘스트로 운영되는 퀘스트 목록이 공식 공지나 공개 데이터로 정리돼 있는가(클라이언트 플래그에는 없음)?
4. `ItemExtendedCost` 표가 wago.tools 포에버 빌드 1.60.1.71139에 있는가? 행 수와 CSV 크기는?

## 7. 하지 않은 것
- 갓존슨 파일 내용을 repo나 `data/`에 저장하지 않았다(비교는 메모리에서만 했다). 이 문서에 옮긴 것은 파일 이름, 원천 이름, 건수, 비교 결과 숫자다.
- WTF, SavedVariables, 계정·캐릭터 정보는 읽지 않았다.
- 웹 조사는 하지 않았다(6절 질문으로 넘김).
