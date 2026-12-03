# 데이터 원천 매트릭스: 로컬 DB 확장용 공개 원천과 이용 조건 (H2 조사)

- 조사일: 2026-12-03 (KST). 대상 클라이언트: WoW Forever `1.60.1.71139`, 제품 `wowf`.
- 범위: 갓존슨(GodJohnson) 스위트가 **출처로 밝힌 원천**을 확인하고, 우리가 그 원천을 직접 받아 쓸 수 있는지 판정한다. 출처·라이선스 문서(`Licenses/*.txt`, `*-sources.txt`, `SOURCES*.txt`)를 읽었다. 갓존슨 데이터 Lua(`*.lua`)는 크기와 머리 400바이트만 확인했다. 머리 주석이 짧은 일부 파일(`AcquisitionData.lua`, `Acquisitions408.lua`, `ProfessionData472.lua`, `Data416.lua`, `PetHeatmapData4115.lua`, `ProfessionSpecializationData354.lua`)은 그 400바이트 안에 데이터 첫 행 일부가 함께 출력됐다. 그 내용은 이 보고서에 옮기거나 요약하지 않았고 복사하지도 않았다.
- 표기: `[관찰]` 이 PC 또는 이번 요청에서 직접 확인. `[미검증]` 추정이거나 추가 확인이 필요함.
- wowdb 자체의 이용 조건은 다른 에이전트 담당이라 다루지 않았다.

## 0. 결론 요약

1. 갓존슨의 포에버 기준 데이터는 거의 전부 **wago.tools DB2 CSV(포에버 빌드 고정)** 와 **QuestieDB `data/Forever`** 에서 나온다. 나머지 원천(wowf.io, nether.wowhead 툴팁, Daybreak datamine, Petopia 등)은 라이선스가 없는 웹 자료다. `[관찰]`
2. 우리 빈 칸(기술·주문·특성·제작법·마부·업적·평판·던전·종족·아이템 품질/아이콘/설명)은 대부분 **wago.tools DB2의 `wowf` 1.60.1.71139 테이블**로 채울 수 있다. 필요한 테이블이 모두 있고 koKR 로케일도 실제로 한국어를 돌려준다. `[관찰]`
3. wago.tools의 **접근(자동 CSV 내려받기)은 사이트가 명시적으로 허용**한다(`robots.txt`, `llms.txt`). 다만 **데이터 라이선스·재배포·출처 표기 조건은 어디에도 명시되어 있지 않다**. 게임 데이터의 권리는 Blizzard에 있고, 이는 "오픈소스 라이선스"로 표기할 수 있는 대상이 아니다. 계약 19.1("라이선스를 확인하지 못하면 쓰지 않는다")과 충돌하므로 **채택 여부는 사용자 결정 사항**이다.
4. 오픈소스(MIT/GPL) 원천 중 포에버 기준이 확인된 것은 **WhatsTraining `Classes/Camelot`(MIT, 훈련 비용·랭크)**, **wowsims/forever(MIT, 아이템/주문 수치, 포에버 클라이언트에서 생성)**, **OpenMap `Data/Forever`(MIT, 지역 레벨대·던전 보스·이동 수단)** 다. pfQuest, LibCrafts, AtlasLootClassic, Atlas 지도는 클래식/era 기준이라 참고용이다.
5. 제3자 사이트 조건에 의존하지 않는 대안으로 **로컬 클라이언트 CASC에서 직접 DB2를 추출**하는 길도 있다(wowsims가 쓰는 방식이다. DBCD/TACTSharp MIT, WoWDBDefs `.dbd`는 CC BY-SA 4.0). 다만 이 방식도 Blizzard 데이터 권리 문제는 그대로 남는다. `[미검증]` 구현 난이도가 높다.

## 1. 갓존슨 영역별 출처표 `[관찰]`

GodJohnson 애드온 폴더 크기: GoldBorder 395MB, BiSData 13MB, ProfessionData 6.8MB, HunterPetData 3.9MB, RewardData 2.4MB, AtlasData 729KB. `Licenses` 폴더는 `GodJohnsonGoldBorder\Licenses\` 한 곳에만 있다. 나머지 데이터 애드온은 폴더 안에 `*-sources.txt`나 `SOURCES*.txt`를 둔다.

| 영역 (갓존슨 파일, 크기) | 원천 (저장소/URL/빌드/커밋) | 라이선스 (갓존슨 표기) | 기준 |
|---|---|---|---|
| 아이템 카탈로그 `ItemCatalogData315.lua` 8.3MB, 세트 `ItemSetCatalogData315.lua` | wago.tools DB2 `Item`, `ItemSparse`(koKR/enUS), `ItemSet`, `ItemSetSpell`, `SpellName`, `Spell`, `build=1.60.1.71037` (`PublicItemData315-sources.txt`) | "게임 자료에 별도의 오픈소스 이용권이 부여됐다고 주장하지 않음", 권리는 Blizzard | **포에버** (정확한 빌드) |
| BiS 수치 `BiSItemFacts315.lua` 2.2MB | wowsims/forever `9d7bc812…`의 `assets/database/db.json`, `proto/common.proto` 숫자 필드 | MIT (`WoWSims315-MIT.txt`) | 포에버 |
| BiS/획득 `BiSData.lua`, `Acquisitions408.lua`, `AcquisitionData.lua` | 공개 퀘스트·툴팁(nether.wowhead forever), 공식 개발 글 | 명시 없음 | 포에버 웹 관측 |
| 전문기술 제작법 `ProfessionData472.lua` 6.2MB | wago.tools DB2 `SkillLineAbility`, `SpellEffect`, `SpellReagents`, `SpellName`, `ItemSparse`, `ItemEffect`, `ItemXItemEffect`, `SkillLine`, `TradeSkillCategory`(빌드 70425/70450); wowf.io 전문기술 페이지·API; QuestieDB Forever `49e7dbca`(NPC/오브젝트); tavernforever.com | DB2 권리는 Blizzard; wowf.io·tavernforever는 독립 참고(라이선스 없음); QuestieDB는 "LICENSE 없음, GPL 가정 안 함" | 포에버(베타 빌드) + 웹 |
| 제작법 확장·검색 `ProfessionSearchData419.lua` | 위 DB2(70450, koKR), wowf.io API `https://wowf.io/api/professions/{slug}/recipes?l=ko&p={page}&v={version}`, `https://daybreakforever.com/static/forever/datamine.json`, `https://nether.wowhead.com/forever/tooltip/item/{id}` | 명시 없음 | 포에버 |
| 제작 재료 분류 (GoldBorder `SOURCES.txt` 3.2.94) | refaim/LibCrafts-1.0 (Classic 제작법 재료 ID, Turtle 확장 제외) | MIT (`LibCrafts.txt`, © 2024 Roman Kharitonov) | **클래식** |
| 전문화/재료 획득 안내 (`ProfessionSpecialization354`, `MaterialSources354`) | wowhead forever 페이지, wow-professions.com, QuestieDB `5c145e3e…` | 사실 대조만, 원문 미복제 | 포에버 웹 |
| 훈련 비용·랭크·선행 (`TrainingPrices218.txt`, `WhatsTraining.txt`) | What's Training? 9.3.1(클래식 가격), 11.1.0/11.4.5 `Classes/Camelot`(포에버 1.60.1 70790 기준) `https://github.com/fusionpit/WhatsTraining` | MIT (© 2019) | **포에버**(Camelot) + 클래식 일부 |
| 직업 기술 레벨/랭크 (GoldBorder `SOURCES.txt` 5.0.147) | wago.tools `SpellLevels`, `SkillLineAbility` `build=1.60.1.70790` | Blizzard 데이터 | 포에버 |
| 던전 드롭 `DungeonLevel60Data4130`, `DungeonLootDetails4201` | AtlasLootClassic `8e99341e…` `data.lua`; QuestieDB `e9a67d1a…` Classic DB; nether.wowhead classic/forever 툴팁 | AtlasLoot **GPL-2.0**; QuestieDB 라이선스 미확인; Wowhead 라이선스 없음 | **클래식** + 포에버 툴팁 보강 |
| 포에버 신규 던전 `DungeonSources221.txt`, `ForeverLoot218.txt` | maxdps.com/forever, AtlasLoot Continued 12957(CurseForge), Dungeon Crawler Forever 0.1.23, wowhead forever, 로컬 CASC 미니맵 타일 | AtlasLoot Continued GPL-2.0; 나머지 명시 없음 | 포에버 |
| 세트 `ItemSetData4131`, 외형 `ItemSetAppearance4203`, 세트 획득 `SetItemSourceData4219` | wago.tools DB2(70450, koKR); QuestieDB `af56aeef…` `data/Forever/*`, `l10n/Forever/*/koKR.lua`; wowhead forever 툴팁 | Blizzard 데이터; QuestieDB "LICENSE 없음" | 포에버 |
| 보상(명예/평판/상인의 호의) `Data416.lua`, `RewardSearchData4113.lua` | wago.tools `ItemSparse`, `Item`, `ItemSet`, `Faction`(70450 koKR), wowf.io API `https://wowf.io/api/items/db/{id}?l=ko`, Daybreak datamine, wowhead forever 툴팁 | 명시 없음 | 포에버 |
| 사냥꾼 펫 `Data4114.lua` 3.7MB | wago.tools `CreatureFamily`, `CreatureDisplayInfo`, `SkillLineAbility`, `SpellEffect`, `SpellName`, `Spell`, `SpellLevels`(70450 koKR); Petopia, trueshotlodge, beastmaster.io(JS 리터럴 파싱), QuestieDB `e9a67d1a…` Forever spawns | 웹 원천은 라이선스 없음; QuestieDB "LICENSE 없음" | 포에버 |
| 지도/아틀라스 | nanderson11/Atlas `30c7b4c8…` `Images/Atlas_ClassicWoW` BLP; OpenMap(입구, MIT 사본 동봉); Forever World Map Reveal(MIT); Leatrix Maps(All Rights Reserved); Polestar(GPL-3.0); 로컬 CASC WDL/미니맵 | Atlas **GPL-2.0**, OpenMap MIT(데이터·코드, Blizzard 아트 제외) | 지도 그림은 클래식, 좌표는 포에버 |
| 던전 입구/경로 (`DungeonEntrances314/351/4110-sources`, `DungeonMaps314/315`, `ForeverDungeonRoutes223`, `DalaranMaps468`) | OpenMap `https://github.com/openmap-world/openmap`(입구), cjber/tweaks-forever(입구), QuestieDB `support/Forever/Zones/dungeons.lua`, Checkov23/ForeverDungeonRoutes, qqhrqqhr2/DungeonRouteGuide `77180ea8…`(현재 404), icy-veins/method.gg/wowhead 가이드 | OpenMap MIT, tweaks-forever **GPL-3.0**(`Tweaks-entrances314-GPL-3.0.txt`), ForeverDungeonRoutes MIT, DungeonRouteGuide GPL-2.0(갓존슨 표기), Leatrix All Rights Reserved | 포에버 |
| 던전 퀘스트 범위 `DungeonQuestCoverage218` | QuestieDB 커밋 `90ab55bd…`, Attune(CurseForge) | QuestieDB 혼합, "all rights reserved" 단서 | 포에버(70938) |
| 채집 열지도 `GatherHeatmap411`, 참고 아틀라스 `ReferenceAtlas472` | QuestieDB `e9a67d1a…`, wago `UiMap`(70425 koKR), wowf.io 발견물 페이지 | 혼합 | 포에버 |
| 지도 퀘스트 표식 `MapGuide-QuestData`, `MapQuestStarts314` | TylerAkins/forever-quest-markers `192a3cc4…`(GPL-3.0), QuestieDB `e1652ce6…`, `47a4756b…`(traces 포함) | GPL-3.0 / QuestieDB 혼합 | 포에버 |
| 이동 수단 `MapGuide-Transport` | OpenMap `91c84b3b…` `OpenMap/Data/Forever` | MIT | 포에버(70938) |
| 퀘스트 목표 대상 (루트 `QuestObjectiveTargets-sources.txt`) | QuestieDB `4d31c103…` `foreverBaseItem.lua`, wowhead forever | QuestieDB 혼합 | 포에버 |
| 직업 퀘스트 `ClassQuests354`, `CLASSQUEST-SOURCES` | QuestieDB `5c145e3e…` Forever; wowhead forever; pfQuest `db/koKR`(MIT, 한국어 목표/오브젝트명) | QuestieDB GPLv3 의도(혼합); pfQuest MIT | 포에버 + pfQuest(클래식 한국어) |
| 주문 설명 표현식 (`SOURCES.txt`) | wowsims/forever `a1f4ee48…`, Marlamin/wow.tools.local `871c9aaf…`, Marlamin/WoWTools.SpellDescParser `d1a5616c…` | 참고만, 코드 미복제 | 포에버 |
| UI API 계약 | Gethe/wow-ui-source (`forever` 브랜치 존재, 커밋 `d9c22e32…` = 71139) | 라이선스 표기 없음 | 포에버 |

관찰 메모:
- 위 표 밖의 `Licenses` 문서(`Atlas-MapArt271`, `NotificationSounds`, `LibraryBook471/472-art`, `LibRangeCheck`, `GPL-3.0`, `Atlas-GPL-2.0` 전문 등)는 그림·소리·라이브러리 고지라 DB 원천과 무관하다. 내용은 URL/라이선스 줄만 grep으로 확인했다. 루트 `SOURCES.txt`(613KB)는 키워드 grep으로만 봤다.
- 갓존슨은 wago koKR 내보내기에 대해 70425 시점에 "Wago locale=koKR exports returned English"라고 적었다(`ProfessionData472-sources.txt`). 그러나 70450 자료부터 koKR URL을 그대로 쓴다(`ProfessionExpansion4110`, `ItemSetData4131`, `HunterPet SOURCES`). 이번 71139 확인에서는 koKR이 한국어를 돌려줬다(3절).
- 갓존슨은 QuestieDB에 대해 "no standalone license file; no GPL … assumed"라고 쓰다가 `QuestieDB-LICENSE348.txt` 이후 GPLv3 의도(혼합 기여)로 바꿨다. 우리 `docs/14-local-db.md` 3절의 판단과 같다.
- "Camelot"은 포에버 클라이언트 계열 이름으로 쓰인다(WhatsTraining `Classes/Camelot`, wow-ui-source `…/Camelot/…`, Atlas `Atlas_Camelot.toc`는 `## Interface: 16001`). `[관찰]` 이것이 공식 코드명인지는 `[미검증]`이다.

## 2. 우리가 직접 쓸 수 있는 원천 후보

라이선스는 2026-12-03에 `gh api repos/<owner>/<repo>`로 확인했다. `[관찰]`

| 원천 | 라이선스 (gh) | 갱신 상태 | 포에버 근거 | 판정 |
|---|---|---|---|---|
| wago.tools DB2 CSV `https://wago.tools/db2/<Table>/csv?build=1.60.1.71139[&locale=koKR]` | 없음(3절) | 71139 응답 `last-modified: Wed, 25 Nov 2026` | 제품 `wowf` 빌드 고정, 파일명 `SpellName.1.60.1.71139.csv` | **포에버 정확 빌드**. 접근 허용, 데이터 라이선스 불명 |
| wowsims/forever `assets/database/db.json`(3.1MB), `leftover_db.json`(1.4MB) | MIT | 2026-12-02 푸시, 활발 | `tools/database/generator-settings.json`의 `"Product": "wowf"`. 로컬 클라이언트에서 직접 추출 | **포에버**. 단 DB2에서 온 필드(이름·아이콘 이름·품질·요구 레벨·아이템 레벨)만 권장. `sources`/`phase`는 `atlasloot.go`, `questie.go` 수입 경로를 거치므로 상류 라이선스(GPL-2.0/QuestieDB 혼합)가 섞일 수 있다. 생성 빌드 번호는 `[미검증]` |
| fusionpit/WhatsTraining `Classes/Camelot/*.lua` (직업 9종 + `QuestSpells`, `TrainerFactions`, `WarlockTomes`) | MIT | 2026-11-26 릴리스 11.4.11 | `Camelot` 폴더, 갓존슨이 포에버 70790 기준으로 인용 | **포에버**(훈련 레벨·비용·랭크 계열). Lua 리터럴 파싱 필요. 서버 가격 변동은 `[미검증]` |
| Questie/QuestieDB (이미 사용 중) | NOASSERTION(LICENSE.md: GPLv3 의도 + 혼합) | 2026-12-02 | `data/Forever`, `l10n/Forever` | 포에버(Era 변환 기반). 기존 정책 유지 |
| Questie/QuestieDB 델타 `src/corrections/Forever/`(`generated/foreverBase*`, `traces/*`, `forever*Fixes.lua`) + `src/corrections/enum/*`(심볼 해석) | 같은 저장소(위와 같음). **항목마다 Wowhead Forever 주석이 붙어 있고 그 재배포 권리는 정리되지 않았다 `[미검증]`**. 트레이스는 플레이어 관찰 집계 | 2026-12-02 HEAD `e185058`(우리 고정) | 포에버 신규 콘텐츠(ID>9665 퀘스트 1,663, 강물터 167, ID>18199 NPC 5,432)를 담는다. 한국어 이름 없음, 목표 구조는 불완전 | **로컬 DB 에만 반영**(`origin` 열), 저장소에는 코드와 합성 시험, NOTICE 고지만. 퀘스트는 `status: community`(포에버 클라이언트 확인 전)로 낸다. 적용 순서와 수치: `docs/14-local-db.md` 16절. 공개 전환 전 확인: `docs/release-audit.md` 4절 12번 |
| shagu/pfQuest `db/koKR` | MIT | **archived**, 2025-08-25 | 없음(1.12/TBC) | 참고용, 포에버 보정 필요 |
| refaim/LibCrafts-1.0 | MIT | 2025-12-21 | 없음(Classic + Turtle) | 참고용, 포에버 보정 필요 |
| Hoizame/AtlasLootClassic | GPL-2.0 | 2024-06-05 | 없음(클래식) | 참고용, 포에버 보정 필요. GPL-2.0 사본을 받으면 우리 산출물에도 GPL-2.0 조건이 붙는다 |
| nanderson11/Atlas | GPL-2.0 | 2026-11-18 | `Atlas_Camelot.toc`(Interface 16001)는 있지만 `Data/`에 Forever 전용 파일이 없다. 어떤 데이터를 로드하는지는 `[미검증]` | 던전 지도 그림·보스 목록 참고용 |
| openmap-world/openmap `OpenMap/Data/Forever/*.lua` (`Levels.lua`, `Places.lua` **사용 중**. `DungeonBosses.lua`, `FlightData.lua`, `Fishing.lua` 등은 아직 안 씀) | `LICENSE`는 MIT(© 2026 OpenMap contributors). gh는 NOASSERTION으로 판정(덧붙인 문구 때문): "does not cover the textures made from World of Warcraft's own art". 사본 `tools/wowf_db/licenses/OpenMap-MIT.txt` | 2026-11-29 | `Data/Forever` 폴더 | **포에버**. **사용 중(2026-12-03)**: 고정 `0c8c8127…`, `zone_levels`/`dungeon_entrances`(docs/14 14절). 상류 `[인용]`: `Levels.lua`는 Warcraft Wiki "Zones by level (original)"를 손으로 옮김(위키 문서 라이선스는 `[미검증]`). `Places.lua`는 클라이언트 1.60.1.70245/70888에서 생성(이 PC 71139와 다름) |
| cjber/tweaks-forever | GPL-3.0 | 2026-12-02 | 이름에 forever | 던전 입구 참고. GPL-3.0 전파 |
| TylerAkins/forever-quest-markers | GPL-3.0 | 2026-12-02 | 이름에 forever, `ATTRIBUTION.md` 있음 | 퀘스트 표식. QuestieDB와 겹침 |
| Checkov23/ForeverDungeonRoutes | MIT | 2026-12-02 | 이름에 forever | 던전 경로 참고 |
| Marlamin/wow.tools.local | MIT | 2026-11-30 | 도구(로컬 CASC 열람) | 자체 추출 도구 후보 |
| wowdev/WoWDBDefs | 데이터 CC BY-SA 4.0, 코드 BSD-3-Clause (`LICENSE.md`) | 2026-12-02 | `SpellName.dbd`의 BUILD 목록에 `1.60.1.69876`~`1.60.1.71139` 포함 | 자체 추출 시 테이블 정의. `.dbd`를 함께 배포하면 CC BY-SA 4.0 표기 필요 |
| wowdev/DBCD, wowdev/TACTSharp | MIT (wowsims `tools/db2tool/NOTICES.md` 인용) | - | 도구 | 자체 추출 도구 후보 |
| Gethe/wow-ui-source `forever` 브랜치 | 라이선스 표기 없음(Blizzard UI 코드) | 2026-12-02 | `forever` 브랜치 존재 | API 계약 참고만. 데이터 원천 아님 |
| emsw0rth/craftmanshelper | GPL-3.0 | 2026-12-02 | 포에버 계약서 | 장인의 계약서 한정 참고 |
| fitzforge/polestar | NOASSERTION (갓존슨은 GPL-3.0으로 인용) | 2026-12-02 | `guides/forever/` | 동선 가이드 참고. 라이선스 직접 확인 필요 `[미검증]` |

## 3. wago.tools 이용 조건

### 3.1 확인한 문서 (원문 짧게 인용) `[관찰]`

`https://wago.tools/robots.txt`:
> "# All crawlers, including AI crawlers, should use structured data instead of web pages."
> "User-agent: * / Disallow: / / Allow: /api/ … / Disallow: /db2 / Allow: /db2/*/csv$ / Allow: /db2/*/csv?"
> "# Keep DB2 browsing and diff pages blocked; only CSV exports are allowed."

`https://wago.tools/llms.txt`:
> "AI agents should use API routes and CSV downloads instead of crawling web pages."
> "Download table data directly with /db2/{table}/csv. This is the permitted exception under /db2"
> "/db2/SpellName/csv?version={version}&locale=deDE requests localized data. The default locale is enUS"
> "For reproducible results, take a version from build discovery and request that exact version without a product selector. Record the selected product and version with your results."
> "Reuse a downloaded export instead of repeatedly requesting the same table and version."

- URL 형식: `https://wago.tools/db2/<Table>/csv?build=1.60.1.71139&locale=koKR` (`version=`도 같은 뜻). 응답 헤더는 `Content-Type: text/csv; charset=UTF-8`, `content-disposition: attachment; filename="SpellName.1.60.1.71139.csv"`, `Cache-Control: max-age=14400`.
- 빌드 목록: `https://wago.tools/api/builds`, `https://wago.tools/api/builds/wowf/latest`.
- wago.tools에는 약관·개인정보·라이선스 페이지 경로가 없다. 사이트 라우트 목록(Ziggy)에도 terms 경로가 없고, `/about`은 이번에 404였다(`/terms` 404는 `docs/14-local-db.md` 7절의 이전 관찰). 라우트 목록의 `branding` 페이지는 열어 보지 않았다 `[미검증]`. 요청 제한(rate limit), 출처 표기, 재배포 조건 문구는 **어디에도 없다**.
- 자매 사이트 `https://wago.io/terms-of-service`(Last Updated: March 16th, 2021; JS 렌더 페이지라 브라우저로 확인)는 **wago.io를 대상으로 한 약관**이다. wago.tools에도 적용되는지는 `[미검증]`이다. 관련 문구:
  > "You are permitted to use the Website for your personal, non-commercial use, or legitimate business purposes"
  > "you agree to not copy, modify, create derivative works of, publicly display, publicly perform, republish, any of our copyrighted material, except to the extent permitted by the Website itself."

  여기서 보호 대상은 wago.io의 "original content, features and functionality"이다. CSV 안의 게임 데이터는 Blizzard 것이지 wago의 저작물이 아니다. 사이트 UI나 코드를 가져오지 않는 한 이 조항과 충돌하지 않는다고 보지만, 법적 판단은 `[미검증]`이다.

### 3.2 판정

| 항목 | 판정 | 근거 |
|---|---|---|
| 자동 CSV 내려받기(접근) | **허용** | robots.txt `Allow: /db2/*/csv?`, llms.txt "permitted exception" |
| DB2 HTML 열람/크롤링 | **금지** | robots.txt `Disallow: /db2` |
| 데이터 라이선스·재배포 | **불명 (명시 없음)** | 라이선스 문구가 없다. 데이터 자체는 Blizzard 게임 데이터 |
| 출처 표기 요구 | **명시 없음** | llms.txt는 "제품과 버전을 기록하라"고만 권고 |
| 요청 제한 | **명시 없음** | "재사용하라"는 권고만 있다. 우리는 테이블·빌드별 1회 내려받아 캐시하는 방식으로 대응 |
| 오픈소스 라이선스 표기 가능 여부 | **불가** | 게임 데이터는 MIT/GPL 대상이 아니다. "Blizzard 게임 데이터, wago.tools 공개 CSV에서 변환, 오픈소스 이용권 주장 안 함"으로 표기해야 한다(갓존슨도 이렇게 표기) |

> **충돌 알림**: 사용자 지시는 "출처와 오픈소스 라이선스를 제대로 표기"이고, `docs/14-local-db.md`의 계약 19.1은 "라이선스를 확인하지 못하면 쓰지 않는다"이다. wago DB2는 접근은 허용되지만 데이터 라이선스가 없다. 그래서 "출처 표기 + 권리 고지(Blizzard)" 조건으로 계약 19.1에 예외를 둘지는 **사용자가 정해야 한다**. 이 조사는 그 결정을 대신하지 않는다.

### 3.3 이 빌드(1.60.1.71139)에 있는 테이블과 열 `[관찰]`

모두 `build=1.60.1.71139`에서 헤더 한 줄만 받았다(전체 다운로드 없음). 표시한 열은 우리 용도에 필요한 것만 추렸다.

| 테이블 | 존재 | 우리 용도 열 | koKR 표본 |
|---|---|---|---|
| `Spell` | O | `ID, NameSubtext_lang(랭크), Description_lang, AuraDescription_lang` | - |
| `SpellName` | O | `ID, Name_lang` | 표본 868행 중 797행이 한글 |
| `SpellMisc` | O | `SpellIconFileDataID, ActiveIconFileDataID, CastingTimeIndex, RangeIndex, SchoolMask` | - |
| `SpellLevels` | O | `SpellID, BaseLevel, SpellLevel, MaxLevel` | - |
| `SpellEffect` | O | `Effect, EffectItemType, EffectTriggerSpell` 등 | - |
| `SpellReagents` | O | `SpellID, Reagent_0..7, ReagentCount_0..7` | - |
| `SpellCooldowns` | O | `SpellID, RecoveryTime, CategoryRecoveryTime` | - |
| `SkillLine` | O | `ID, DisplayName_lang, CategoryID, SpellIconFileID, ParentSkillLineID` | "냉기", "화염" |
| `SkillLineAbility` | O | `SkillLine, Spell, MinSkillLineRank, ClassMask, RaceMasks_0/1, SupercedesSpell, AcquireMethod, TrivialSkillLineRankHigh/Low` | - |
| `SkillRaceClassInfo` | O | `SkillID, ClassMask, RaceMasks, MinLevel` | - |
| `Talent` | O | `ID, TierID, ColumnIndex, TabID, ClassID, SpellRank_0..8, PrereqTalent_0..2, PrereqRank_0..2` | 행 있음(예: `23`, `TabID 41`, 랭크 주문 `11083, 12351`). 클래식식 배치 |
| `ChrSpecialization` / `TraitNode` / `TraitDefinition` | O | 전문화, 특성 트리 노드, 노드→`SpellID` | 행 있음(`TraitDefinition` 첫 행 `SpellID 11210`). 포에버 특성 창이 `Talent`/`TalentTab`과 Trait 계열 중 무엇을 쓰는지는 `[미검증]` |
| `LegacyReward` | **X** (Table not found. WoWDBDefs 정의도 12.1.7 본섭 빌드만) | - | - |
| `TalentTab` | O | `ID, Name_lang, ClassMask, SpellIconID, OrderIndex` | "화염", "냉기" |
| `ItemSparse` | O | `Display_lang, Description_lang, OverallQualityID, ItemLevel, RequiredLevel` 등 | - |
| `Item` | O | `ClassID, SubclassID, InventoryType, IconFileDataID` | - |
| `ItemSearchName` | O | `Display_lang, OverallQualityID, RequiredLevel, ItemLevel, AllowableClass` | "낡은 쇼트소드" |
| `ItemEffect` / `ItemXItemEffect` | O | 사용 효과, 도안→가르치는 주문 연결 | - |
| `ItemSet` / `ItemSetSpell` | O | 세트 구성, 세트 효과 | - |
| `SpellItemEnchantment` | O | `ID, Name_lang, Effect_0..2, EffectArg_0..2, RequiredSkillID, RequiredSkillRank, MinLevel` | "대지의 무기 3" |
| `Faction` | O | `ID, Name_lang, Description_lang, ReputationIndex, ParentFactionID` | "플레이어 - 인간" 등 |
| `FactionTemplate` | O | `Faction, FactionGroup, FriendGroup, EnemyGroup` | - |
| `UiMap` | O | `Name_lang, ID, ParentUiMapID, Type` | - |
| `AreaTable` | O | `ID, ZoneName, AreaName_lang, ContinentID, ParentAreaID, ExplorationLevel` | "던 모로", "기나긴 해안" |
| `Map` | O | `ID, MapName_lang, InstanceType, MaxPlayers` | - |
| `ChrRaces` | O | `ID, Name_lang, LoreDescription_lang, FactionID` | "인간", "오크" |
| `ChrClasses` | O | `Name_lang, Filename, Description_lang, IconFileDataID` | "전사", "성기사" |
| `Achievement` | O | `Title_lang, Description_lang, Reward_lang, ID, Faction, Category, Points, IconFileID, Criteria_tree` | "알터랙 계곡 승리" |
| `Achievement_Category` | O | `Name_lang, ID, Parent` | - |
| `CriteriaTree` | O | `Description_lang, Parent, Amount, CriteriaID` | - |
| `LFGDungeons` | O | `ID, Name_lang, Description_lang, TypeID` (표본 2행은 `MapID`가 0, 레벨 열은 헤더 앞부분에 없음) | "통곡의 동굴", "스칼로맨스" |
| `DungeonEncounter` | O | `Name_lang, ID, MapID, OrderIndex, SpellIconFileID` | - |
| `JournalInstance` / `JournalEncounter` | **X** (`{"errors":"Table not found."}`) | - | - |
| `CreatureFamily` | O | `Name_lang, PetFoodMask, IconFileID, SkillLine_0/1` | - |
| `TradeSkillCategory` | O | `Name_lang, ParentTradeSkillCategoryID, SkillLineID` | - |
| `ManifestInterfaceData` | O | `ID(FileDataID), FilePath, FileName` → 아이콘 경로 | - |
| `TextureFileData` | O | `FileDataID, UsageType, MaterialResourcesID` | - |

- 한국어: koKR 로케일은 이 빌드에서 표본 13개 테이블 모두 한국어를 돌려줬다(`Spell` 표본 244행 중 237행, `ItemSparse` 111행 중 94행, `SpellName` 868행 중 797행에 한글). `SpellName` 앞부분의 영어 행은 개발용 "(OLD)" 주문이다.
- 아이콘: `Item.IconFileDataID`, `SpellMisc.SpellIconFileDataID`를 `ManifestInterfaceData`로 경로(`Interface\Icons\...`)로 바꾼다. `[미검증]`: `ManifestInterfaceData`가 아이콘 FileDataID를 전부 담는지는 행 수로 아직 확인하지 않았다.
- 테이블 수: WoWDBDefs 코드 검색에서 `1.60.1.71139`를 언급한 definitions 결과가 1,332건이었다. definitions 파일 이름을 camp/legacy/rest/trait로 grep하면 `LegacyReward.dbd`가 나오지만 본섭 12.1.7 전용이고 wago 71139에도 없다. 포에버 전용 "야영지"나 "유산" 테이블은 특정하지 못했다(다른 이름의 테이블일 가능성은 남음) `[미검증]`.

### 3.4 요청 기록 (모두 순차, 일반 UA, 대부분 1.2초 이상 간격) `[관찰]`

- `robots.txt` 1, `/` 2, `/about` 1, `/db2` HTML 1, `/llms.txt` 1, `/apis` 1. **`/`, `/about`, `/db2` HTML은 robots.txt를 읽기 전에 같은 루프에서 요청했다.** `/db2` HTML은 robots.txt가 막는 경로이므로 앞으로는 요청하지 않는다.
- CSV 헤더 확인 38개 테이블 + 추가 4개(`LegacyReward`, `ChrSpecialization`, `TraitNode`, `TraitDefinition`) + koKR 표본 13 + 헤더 2 + koKR 2 + HEAD 1. CSV는 GET으로 받다가 첫 줄에서 연결을 끊었다(전체 저장 없음).
- 약관 확인: `addons.wago.io/terms`, `/legal`(둘 다 JS 전용 첫 화면으로 리디렉트), `wago.io/terms-of-service`는 curl 1회 + 브라우저 렌더 1회. 브라우저 도구가 저장소 안에 `.playwright-mcp/`를 만들어서 즉시 지웠다.

## 4. wowdb 종류별 채우기 매트릭스

난이도: 하(테이블 1~2개 조인), 중(3~5개 조인이나 규칙 필요), 상(파싱·추론 필요 또는 원천 없음).

| wowdb 종류 | 1순위 원천 → 필드 | 포에버 기준 | 라이선스 | 한국어 | 난이도 | 보조/대안 |
|---|---|---|---|---|---|---|
| ability (직업 기술과 랭크) | DB2 `SkillLineAbility`(SkillLine=직업 기술 계열, ClassMask, RaceMasks, SupercedesSpell) + `SpellName` + `Spell.NameSubtext_lang`(랭크) + `SpellLevels.BaseLevel`(습득 레벨) + `SpellMisc.SpellIconFileDataID` | O (71139) | 불명(Blizzard 데이터) | O (koKR) | 중 | WhatsTraining `Classes/Camelot`(MIT): 훈련 레벨·비용·랭크 묶음. 서버 가격은 `[미검증]` |
| spell | `SpellName`, `Spell`(설명·랭크), `SpellMisc`(아이콘·시전·사거리), `SpellCooldowns` | O | 불명 | O | 하(이름·아이콘), 상(설명의 `$s1` 변수 해석) | 설명 변수는 해석하지 않고 원문 보관 권장 |
| talent | `Talent`(Tab, Tier, Column, SpellRank_0..8, Prereq) + `TalentTab`(Name_lang, ClassMask) + `SpellName` | `[미검증]`: 클래식식 행은 있지만 Trait 계열(`TraitNode`, `TraitDefinition`, `ChrSpecialization`)도 있어 어느 쪽이 실제 포에버 특성인지 확인 필요 | 불명 | O | 중~상 | 게임 내 특성 창과 대조 필요 |
| recipe (전문기술 제작법) | `SkillLineAbility`(전문기술 SkillLine, MinSkillLineRank, Trivial*) + `SpellReagents` + `SpellEffect`(생성 아이템) + `ItemEffect`/`ItemXItemEffect`(도안→주문) + `TradeSkillCategory` | O | 불명 | O | 중~상 | 갓존슨 주의: `MinSkillLineRank`는 습득 요구치가 아니다. 습득 숙련은 도안 아이템의 `RequiredSkillRank`. LibCrafts(MIT)는 클래식이라 참고용 |
| enchant | `SpellItemEnchantment`(이름, 효과, RequiredSkill) + 마법부여 주문 `SpellEffect`(Effect=53 연결, 갓존슨 표기) | O | 불명 | O | 중 | - |
| achievement | `Achievement` + `Achievement_Category` + `CriteriaTree` | O (PvP 업적 등 행 존재) | 불명 | O | 하~중 | 포에버에서 실제 개방된 업적인지는 `[미검증]` |
| faction (평판 진영) | `Faction`(Name, Description, ReputationIndex, Parent) + `FactionTemplate` | O | 불명 | O | 하 | 보상 목록은 원천 없음(웹 관측뿐) |
| dungeon | `LFGDungeons`(한국어 이름만) + `DungeonEncounter`(보스, `MapID`) → `Map`(MapName_lang, InstanceType, MaxPlayers) + `AreaTable`/`UiMap` | O | 불명 | O | 중 | `JournalInstance`/`JournalEncounter` 없음. 레벨대는 DB2에서 찾지 못함 → OpenMap `Data/Forever/DungeonBosses.lua`, `Levels.lua`(MIT) 후보. 드롭 표는 AtlasLootClassic(GPL-2.0, 클래식)뿐이라 참고용. 포에버 신규 던전 드롭은 공개 오픈소스 원천 없음 |
| guide (직업 가이드) | 원천 없음 | - | - | - | 상 | `ChrClasses.Description_lang`, `RoleInfoString_lang` 정도. 가이드 문장은 wowdb 유지 |
| race | `ChrRaces`(Name, LoreDescription, FactionID) + 종족 특성은 `SkillLineAbility`(종족 SkillLine, RaceMasks) | O | 불명 | O | 하(이름·설명), 중(특성) | - |
| camp / legacy (야영지, 유산) | 원천 없음 | `[미검증]` | - | - | 상 | 전용 DB2 테이블을 특정하지 못했다(`LegacyReward`는 본섭 전용). 공식 블로그 글(Blizzard News)은 사실 참고만 가능. **wowdb 유지** |
| 사냥터(지역) | `AreaTable`(AreaName_lang, ExplorationLevel, ParentAreaID) + `UiMap`; 레벨대는 OpenMap `Data/Forever/Levels.lua`(MIT) | O | DB2 불명 / OpenMap MIT | O(이름) | 하~중 | **OpenMap `Levels.lua` 사용 중**(상류는 Warcraft Wiki 레벨 표 `[인용]`). Leatrix Maps 레벨대는 별도 행으로 최소 추출만 포함(허락 미확인, 아래 "쓰지 않는 것" 표 참고) |
| item 품질·아이콘·설명 | `ItemSparse`(OverallQualityID, ItemLevel, RequiredLevel, Description_lang) 또는 가벼운 `ItemSearchName`(품질·요구 레벨·아이템 레벨) + `Item.IconFileDataID` → `ManifestInterfaceData` | O | 불명 | O | 하 | wowsims/forever `db.json`(MIT)의 `quality`, `icon`(아이콘 이름), `reqLvl`, `ilvl`: 포에버 클라이언트 추출, 영어 이름만. 갓존슨 관찰에 따르면 `Item` 대비 `ItemSparse` 행이 크게 부족하다(71037: 32,009 대 19,400). 빈 값은 추정하지 말 것 |

## 5. 가져오지 말아야 할 것과 사유

| 대상 | 사유 |
|---|---|
| 갓존슨 데이터 Lua(`*.lua`)와 갓존슨이 만든 파생 표, 한국어 번역문, 가이드 문장 | 사용자 지시(원천을 직접 받는다). 갓존슨 저작물과 혼합 라이선스. 갓존슨 자체 번역(`nameSource=addon-translation`)은 공식 현지화가 아니다 |
| wowf.io API (`/api/professions/...`, `/api/items/db/...`) | 라이선스 없음. 비공식 팬 사이트이고 베타 자료일 수 있다(갓존슨 인용) |
| `nether.wowhead.com/.../tooltip/...` 대량 조회, wowhead 페이지·댓글 | 라이선스 없음. wowhead 이용 조건은 별도 조사 대상. 갓존슨도 HTML 403을 우회하지 않았다 |
| Daybreak `datamine.json`, Petopia, trueshotlodge, beastmaster.io JS, maxdps, wow-professions.com, tavernforever, bytetavern 등 | 라이선스 없는 웹 자료. beastmaster.io는 JS 번들을 파싱해야 한다 |
| Leatrix Maps 데이터(지역 레벨, 영혼의 치유사, 통로) | All Rights Reserved. **원래 금지였으나 사용자 결정(2026-12-03)으로 변경: 저작자 표기와 함께 최소 추출만 포함한다. 저작자 허락은 미확인.** 사용자가 설치한 사본에서 지역 레벨, 던전/레이드/영혼의 치유사/포털/이동 수단 지점의 값만 기계적으로 읽어 `tools/wowf_db/vendor/leatrix/`에 둔다(코드, 번역, 그림 제외). 갓존슨 파일 안의 Leatrix 표는 읽지 않는다. 답에 쓰이면 하단에 `리트릭스맵 (Leatrix)`을 표시한다. 공개 전환 전 확인 항목: `docs/release-audit.md` 4절. docs/14 15절 |
| qqhrqqhr2/DungeonRouteGuide | 저장소가 현재 404라 라이선스를 직접 확인할 수 없다 |
| AtlasLoot Continued, Dungeon Crawler Forever(CurseForge 배포본) | 애드온 배포본 데이터. GPL-2.0이어도 우리 DB 전체에 GPL 조건이 번진다. 쓰려면 별도 결정 필요 |
| wago.tools DB2 HTML(`/db2`, `/db2/<Table>`, diff 페이지) | robots.txt 금지 |
| 로컬 CASC 미니맵·지도 이미지, 아이콘 이미지 파일 | Blizzard 아트. 우리는 FileDataID나 경로만 저장하고 이미지는 게임이 그리게 한다 |
| wowsims `db.json`의 `sources`, `phase`, 점수·가중치 | 상류가 AtlasLoot(GPL-2.0)과 Questie(혼합)이고, 편집 판단이 섞여 있다 |

## 6. 출처·라이선스 표기 문구 초안

데이터 파일 머리말과 `dev/WowfAskData/Licenses/THIRD_PARTY.txt`에 넣을 문구(초안, 채택 시 수정).

```
[Blizzard 게임 데이터 / wago.tools]
World of Warcraft Forever 클라이언트 데이터(DB2): 제품 wowf, 빌드 1.60.1.71139, 로케일 koKR/enUS.
취득: https://wago.tools/db2/<Table>/csv?build=1.60.1.71139&locale=koKR (취득일 YYYY-MM-DD, SHA-256 기록)
사용 테이블: SpellName, Spell, SpellMisc, SpellLevels, SkillLine, SkillLineAbility, Talent, TalentTab,
ItemSparse, Item, ManifestInterfaceData, Faction, Achievement, LFGDungeons, ChrRaces, ChrClasses, AreaTable ...
게임의 이름·텍스트·데이터에 대한 권리는 Blizzard Entertainment에 있습니다.
wago.tools의 웹 UI·코드는 사용하지 않았고 공개 CSV의 사실 값만 변환했습니다.
이 데이터에 오픈소스 라이선스가 부여됐다고 주장하지 않습니다.
클라이언트에 등록된 항목이라고 해서 현재 서버에서 개방되었거나 획득 가능하다는 뜻은 아닙니다.

[WoWSims] (채택 시)
WoWSims Forever by the wowsims team, MIT License, Copyright (c) 2022 wowsims team.
https://github.com/wowsims/forever/tree/<commit> assets/database/db.json 중 <필드> 사용. 전문: Licenses/WoWSims-MIT.txt

[What's Training?] (채택 시)
What's Training? by fusionpit, MIT License, Copyright (c) 2019.
https://github.com/fusionpit/WhatsTraining/tree/<tag/commit> Classes/Camelot/*.lua 의 주문 ID·훈련 레벨·비용. 전문: Licenses/WhatsTraining-MIT.txt
훈련 비용은 참고값이며 실제 게임 훈련사 화면이 우선합니다.

[WoWDBDefs] (자체 추출 경로를 택하고 .dbd를 함께 배포할 때만)
WoWDBDefs definitions, CC BY-SA 4.0, https://github.com/wowdev/WoWDBDefs
```

QuestieDB 표기는 `docs/14-local-db.md` 3절의 기존 문구를 그대로 쓴다.

## 7. 위험

1. **데이터 권리 불명**: wago DB2와 그 바탕인 Blizzard 데이터에는 라이선스가 없다. 접근 허용은 재배포 허용이 아니다. 로컬 사용(백엔드 SQLite)과 공개 배포(애드온 데이터 파일)를 구분해서 판단해야 한다. 갓존슨과 같은 "권리 고지 + 사실 값만" 방식을 택하더라도 위험이 0이 되지는 않는다.
2. **클라이언트 등록 ≠ 서버 현실**: DB2는 클라이언트 등록 데이터라 클래식에서 남은 행, OLD/TEST 행, 미개방 콘텐츠가 섞여 있다. `ItemSparse` 누락이 많고(갓존슨 관찰), `MinSkillLineRank`는 습득 요구치가 아니다. 포에버 서버의 가격·개방 상태는 DB2에 없다. 필터 규칙과 `[미검증]` 표시가 필요하다.
3. **빌드 드리프트와 원천 종속**: 포에버 빌드가 자주 바뀐다(69876~71139, 36개 이상). 빌드마다 열 이름도 바뀐다(`Field_5_5_4_…` 같은 이름 없는 열). wago 서비스가 중단되거나 조건이 바뀌면 갱신이 막힌다. 빌드 고정, SHA-256 잠금, 열 이름 검증이 필요하다. 로컬 CASC 자체 추출을 대안으로 준비해 두면 이 종속을 줄일 수 있다.
