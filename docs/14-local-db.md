# 14. 로컬 DB (계약 19, v7.0): QuestieDB 파생 SQLite

목표: wowdb 원격 검색 의존을 줄인다. 백엔드는 `data/db/local.sqlite`를 MCP `wowlocal`로 조회하고, 애드온은 서비스가 슬롯 refs 에 채운 한국어 이름, 좌표, 시작 NPC, 택일 퀘스트를 받는다(계약 19.4). 생성기는 `tools/wowf_db/build.py`, 계약은 [`11-mvp-contract.md`](11-mvp-contract.md) 19절.

다른 애드온 묶음의 파일은 읽지도 복사하지도 않았다. 원천은 아래 표의 공개 저장소뿐이다.

## 1. 원천과 고정 sha

| 원천 | 쓰는 파일 | 고정 | 라이선스 |
|---|---|---|---|
| QuestieDB `github.com/Questie/QuestieDB` | (16절: 델타 `src/corrections/Forever/{generated,traces}/*`, `forever*Fixes.lua`, `src/corrections/enum/*` 추가) `data/Forever/forever{Quest,Npc,Item,Object}DB.lua`, `data/Forever/conversion.json`, `l10n/Forever/lookup{Quests,Npcs,Items,Objects}/koKR.lua`, `l10n/Forever/lookupOverrides.lua`(koKR만), `src/meta/{quest,npc,item,object}Meta.lua`(필드 순서 검증), `support/Forever/Zones/areaIdToUiMapId.lua`(지역→지도), `LICENSE.md`, `gpl-3.0.md`, `PROVENANCE.md` | `e1850586952b2968cfe17bc2382eb7ece3cdb5af` (2026-12-02T23:30:40Z, 취득 2026-12-03; 이전 `08d2eaa6`) | 아래 3절. "GPL-3.0"으로 단정할 수 없음 |
| Questie `github.com/Questie/Questie` (라이선스 참고용, 데이터 원천 아님) | `LICENSE.md` | `6c70af1cc283ad4821a5a7b5e9d10f061c343754` (취득 2026-12-03; 이전 `70646dc`, `LICENSE.md` blob sha 동일) | QuestieDB LICENSE.md가 "Questie에서 가져온 부분은 Questie 라이선스를 따른다"고 해서 함께 보관 |
| OpenMap `github.com/openmap-world/openmap` (MIT, 14절) | `OpenMap/Data/Forever/Levels.lua`(지역 레벨대), `OpenMap/Data/Forever/Places.lua`(던전 입구와 레벨), 루트 `LICENSE` | `0c8c81273e454ae2a0079c9cdbe444fcf054d9c0` (2026-11-29T16:57:52Z, 취득 2026-12-03) | MIT, 사본 `licenses/OpenMap-MIT.txt`. Blizzard 아트는 제외 |
| wowsims/forever `github.com/wowsims/forever` (MIT, 18절) | `assets/database/db.json`, `assets/database/leftover_db.json`(아이템 능력치·무기 피해), `proto/common.proto`(능력치 번호), 루트 `LICENSE` | `6d9f826e21a1a0f5b0a93c79e26f63917aa77cf9` (2026-12-03T08:41:14Z, 취득 2026-12-03) | MIT, 사본 `licenses/wowsims-forever-MIT.txt` |
| What's Training `github.com/fusionpit/WhatsTraining` (MIT, 21절) | `Classes/Camelot/<직업>.lua` 9개, `Classes/Camelot/QuestSpells.lua`, 루트 `LICENSE` | `59763c2105428ccf99926919824c23d850bfbaa4` (2026-11-26T14:56:35Z, 취득 2026-12-03) | MIT, 사본 `licenses/WhatsTraining-MIT.txt` |
| forever-db `github.com/foreverfraddons/forever-db` (GPL-3.0, 22절, `docs/27`) | 릴리스 `latest`의 `forever.json.gz` + 같은 커밋의 `ForeverDB/LICENSE-*.txt` 4개 | 버전 `2026.12.03.70`, 커밋 `32fba96f…`, sha256 `19d9e348…`(취득 2026-12-03) | GPL-3.0(원천별 고지 사본 `licenses/ForeverDB-*.txt`) |
| wago.tools DB2 공개 CSV(제품 `wowf`) | 주문, 직업 기술, 특성, 제작법, 마법부여, 업적, 평판, 종족, 직업, 던전, 지역 이름, 아이템 품질/아이콘/속성, 던전 조율 레벨 (11절, 18절) | 빌드 `1.60.1.71139`, 파일 72개 SHA-256 고정(취득 2026-12-03. 이 문서 작성 뒤 ContentTuning·MapDifficulty·ItemExtendedCost, 주문 수치 표, TaxiNodes·TaxiPath 추가) | 오픈소스 라이선스 없음. Blizzard 게임 데이터. 계약 19.6 예외로 사용 |

- 파일별 blob sha와 크기는 [`tools/wowf_db/SOURCES.lock.json`](../tools/wowf_db/SOURCES.lock.json)에 있다. 빌드는 그 sha의 파일만 받고(`gh api .../contents/<path>?ref=<sha>`, 순차), 받은 바이트의 git blob sha를 잠금과 대조한다. 다르면 중단한다.
- 새 sha로 올리는 것은 `build --update`일 때뿐이다. 올린 뒤에는 이 문서의 sha와 README 표도 고친다.
- 받은 Lua는 **실행하지 않는다**. `tools/wowf_ask/wask/api_catalog.py`의 리터럴 토크나이저와 값 파서(수정 없이 import)로 `[id] = {...}` 한 줄씩 읽는다. 이름 참조, 산술식, 함수 호출이 섞인 항목은 거부하고 건수를 보고한다(실제 빌드: 0건).

## 2. 재생성

```
python -X utf8 tools/wowf_db/build.py build              # 잠긴 sha로 SQLite + 데이터 고지(licenses/)
python -X utf8 tools/wowf_db/build.py build --only sqlite
python -X utf8 tools/wowf_db/build.py build --only notices  # 기존 SQLite 와 잠금으로 데이터 고지만
python -X utf8 tools/wowf_db/build.py build --update     # QuestieDB HEAD로 잠금 갱신 후 빌드
python -X utf8 tools/wowf_db/build.py check              # 잠금 sha = 원본 캐시 = SQLite meta = 데이터 고지(THIRD_PARTY.txt)의 커밋인지, 데이터 팩이 현재 DB 와 같은지(44절)
python -X utf8 tools/wowf_db/build.py pack               # local.sqlite -> datapack/local.sqlite.xz + manifest.json (44절)
python -X utf8 tools/wowf_db/build.py stats
python -X utf8 -m unittest discover -s tools/wowf_db -p "test_*.py"
```

- `build.py`는 경로를 CLI 로 받지 않고 저장소 루트의 `data/db`를 쓴다. 다른 폴더(작업 폴더)에서 새로 빌드한 DB 로 실제 DB 시험(`tools/wowf_ask`의 `RealDb` 시험과 조회 정답 세트)을 하려면 `WOWF_REAL_DB`와 `WOWF_EVAL_DB`를 **둘 다** 그 DB 파일로 지정한다(앞 변수는 각 `test_*.py`가, 뒤 변수는 `bench/eval_common.py`의 `default_db()`가 따로 읽는다).

- 원본 캐시: `data/db/raw/<owner_repo>/<sha>/<path>` (gitignore).
- 크기와 압축: `local.sqlite`는 압축하지 않은 일반 SQLite(약 85.5MB, 2026-12-05 [관찰])이고 빌드와 질의 모두 압축을 쓰지 않는다. 배포용 데이터 팩만 xz로 압축해 약 10.9MB로 줄이고 설치 때 한 번 푼다. 생성과 검사는 44절, 방식과 측정은 [33](33-distribution-and-fe-shell.md)의 R3.
- 커밋 대상: 생성기, 테스트, `SOURCES.lock.json`, 데이터 고지 `licenses/*`(5절), 압축 데이터 팩 `datapack/`(44절). 커밋하지 않는 것: `data/db/`(원본 `local.sqlite`와 원본 캐시). 고지의 날짜는 잠금의 취득일에서 오므로 같은 sha로 다시 빌드해도 git 변경이 생기지 않는다.
- 게임 폴더에는 쓰지 않는다. `meta.build`에 넣는 클라이언트 빌드는 `C:\World of Warcraft\.build.info`를 읽기만 해서 얻는다.
- `tools/wowf_ask/install.ps1` 은 `WowAsk` 와 슬롯 256개만 AddOns 에 연결한다.

## 3. 라이선스 단서 (가장 중요)

QuestieDB `LICENSE.md`(고정 sha) 원문 인용:

> QuestieDB's initial data, schema and corrections were imported from [Questie](https://github.com/Questie/Questie) (see `PROVENANCE.md`). That content and its later modifications are subject to [Questie's licensing](https://github.com/Questie/Questie/blob/master/LICENSE.md), which includes the contributions of over 100 historic Questie contributors.

> Because QuestieDB and the Questie content it was built from historically never had a proper license the situation is complicated and it is unlikely we will be able to gather consent from all the historic contributors for a specific license, so when in doubt consider QuestieDB content not covered above as "all rights reserved".

> That being said, the Questie team considers historic contributions made in the spirit of open source development, although of course we cannot make that statement on behalf of all individual former contributors.

> Hence the Questie team is alright with others forking the repository or copying code from it under the GPLv3 terms, but we can not promise all contributors are.

> This does NOT extend to the Questie name and logo! Please change them when you maintain a fork.

요약:
- 우리가 쓰는 `data/`와 `l10n/`은 PROVENANCE.md상 **Questie에서 가져온 부분**이고, 그 부분은 Questie 자체 라이선스를 따른다. Questie `LICENSE.md`도 같은 구조다. 과거 기여자 100여 명의 동의를 다 받지 못했으니 의심스러우면 "all rights reserved"로 보라고 하고, GPLv3로 동의한 기여자 명단(QuestieDB 7명, Questie 10명)을 따로 적어 둔다.
- Questie 팀은 GPLv3 조건의 포크/복사를 **용인**한다. 다만 모든 기여자를 대신해 약속할 수는 없다고 밝힌다. 그래서 우리 산출물 어디에도 "License: GPL-3.0"이라고 단정해 쓰지 않는다. `sources.license`에는 `GPLv3 intent; mixed historic contributor licensing (see QuestieDB LICENSE.md)`라고 적는다.
- Questie의 이름과 로고는 쓰지 않는다. 출처 줄의 "자료: QuestieDB"는 출처 표시로만 쓴다.
- `[관찰]` PROVENANCE의 이관 기준 커밋 `454b9d0…` 시점에는 Questie 저장소 루트에 라이선스 파일이 없었다(루트 목록 확인). `LICENSE.md`는 2026-10-21 커밋 `023895b`("Added licensing information")에서 처음 추가되었다. 즉 데이터를 가져온 시점에는 라이선스가 없었고, 라이선스 문서는 나중에 붙었다. 사본은 Questie master `70646dc…`의 것이다.
- 우리가 하는 일: 고정 sha, GPL-3.0 전문 사본, 두 LICENSE.md 사본, PROVENANCE 요약, 변경 고지(`CHANGES.txt`: 날짜, 4절 표와 열로 옮긴 필드, SQLite 행으로 재구성, 한국어 이름 병합, 지역 ID→uiMapId 변환과 spawn·trigger 점마다 `locations` 한 행, 순찰 경로 솎기(29절), 보정 미적용), `THIRD_PARTY.txt`를 `licenses/`에 둔다. `sources` 표에 행마다 원천 경로, sha, 라이선스 단서를 넣는다.
- 배포하려면 GPLv3 조건에 맞게 생성기 소스(이 저장소의 `tools/wowf_db/`)를 함께 제공한다. 그래도 위 단서 때문에 법적 위험이 0이 되지는 않는다.

## 4. SQLite 스키마 (`data/db/local.sqlite`)

| 표 | 열 |
|---|---|
| `meta(key, value)` | `source`, `source_repo`, `source_sha`, `acquired`, `license`, `schema`, `build`(이 PC 클라이언트 빌드), `data_target_build`(QuestieDB 변환 대상 빌드), `generated_at`, `report`(JSON) |
| `quests` | `id, name_ko, name_en, level, min_level, max_level, race_mask, class_mask, zone_id, ui_map_id, starter_kind, starter_id, ender_kind, ender_id, starters, enders, objectives_ko, objectives_en, pre_quest_group, pre_quest_single, next_quest, source_item_id, reward_items, exclusive_to, breadcrumb_for, breadcrumbs` |
| `quest_xp` | `quest_id PK, level, xp, source('classic'|'traces')`: 퀘스트별 기본 보상 경험치(QuestieDB QuestXP, 31절). 행이 없으면 '모름' |
| `npcs` | `id, name_ko, name_en, subname_ko, subname_en, level_min, level_max, rank, zone_id, ui_map_id, friendly_to, npc_flags, quest_starts, quest_ends` |
| `items` | `id, name_ko, name_en, quality, icon_file_id, item_level, required_level, class_id, subclass_id, start_quest, npc_drops, object_drops, item_drops, vendors, quest_rewards, teaches_spell` |
| `objects` | `id, name_ko, name_en, zone_id, ui_map_id, quest_starts, quest_ends` |
| `names_ko` | `kind, id, name_ko, name_en, in_data` (검색 색인. `in_data=0`은 한국어 표에만 있고 엔티티 데이터에는 없는 ID) |
| `locations` | `kind, id, role(spawn/trigger), area_id, ui_map_id, x, y, zone_name_ko, status` |
| `sources` | `entity_kind, entity_id, source, sha, license` (엔티티마다 원천 파일 경로와 sha) |
| `waypoints`, `roaming` | 순찰 경로 점과 로밍 요약(29절). `waypoints(kind, id, area_id, ui_map_id, path, seq, x, y, status)`, `roaming(kind, id, area_id, ui_map_id, status, path, points, x_min, x_max, y_min, y_max, length, closed, rep, diag_yd, length_yd, path_kind, start_x, start_y, far_x, far_y, far_yd, far_bearing, legs)`, `quest_objective_npcs(quest_id, npc_id, kind, item_id)` |

- 색인: `names_ko(name_ko)`, `names_ko(name_en COLLATE NOCASE)`, `locations(kind, id)`.
- 목록 값(`starters`, `reward_items`, `npc_drops` 등)은 JSON 문자열이다. `starters = {"npc":[..],"object":[..],"item":[..]}`이고 `starter_kind/id`는 그중 첫 번째다(npc → object → item 순).
- `name_ko`는 한국어 이름이 없으면 **NULL**이다. 영어로 채우지 않는다(한국어 로케일에서는 한국어만 보인다는 사용자 규칙. 폴백은 소비 측이 정한다).
- 퀘스트 데이터에는 보상 아이템 필드가 없다. `quests.reward_items`는 아이템의 `questRewards`를 거꾸로 모은 것이다.
- `quality`, `icon_file_id`는 QuestieDB에 없어서 항상 NULL이다(6절).
- `race_mask`는 QuestieDB 값 그대로다(예: `4294967373`처럼 32비트를 넘는 Questie식 마스크). 게임 API 비트와 같다고 가정하지 말 것 `[미검증]`.
- QuestieDB 보정 중 **포에버 델타 계층(Base/Traces/Fixes)과 `src/corrections/Forever/legacy/classicQuestFixes.lua`(퀘스트 보정 하나)만** 16절대로 적용한다(`origin`, `layers` 열; legacy 는 맨 앞 계층이라 `layers` 가 `base,legacy,...` 로 남고 `origin` 은 `base` 그대로다). 나머지 legacy 5개와 동적 보정은 적용하지 않는다.
- 선택적 브레드크럼(건너뛰어도 되는 소개 퀘스트): `quests.breadcrumb_for`(INTEGER, 이 퀘스트가 이어지는 퀘스트 ID)와 `quests.breadcrumbs`(TEXT, 이 퀘스트로 이어지는 브레드크럼 ID 의 JSON 정수 배열). 값이 없으면 둘 다 NULL 이다(`pre_quest_single` 의 `[]` 와 다르다). QuestieDB 키 `breadcrumbForQuestId`·`breadcrumbs` 에서 온다. 두 방향이 서로 맞지 않는 원천 항목이 있으므로(예: 8415↔8414, 1200←1198) 소비하는 쪽이 양쪽을 합쳐 읽어야 한다 `[관찰]`. 예: 165 은둔자 → 148 다크샤이어로부터의 보급품(`breadcrumb_for=148`, 148 의 `breadcrumbs=[165]`, 148 의 `pre_quest_single=[]`). 보정은 Forever/legacy 에서만 이 사실을 준다. 클래식(`Era/classicQuestFixes.lua`) 파일과 (퀘스트 ID, 필드) 단위로 비교하면 71곳이 다르고(항목 ID 15개는 Era 에만, 2개는 legacy 에만 있다) 브레드크럼 쌍 6개(165→148 등)는 모두 같다 `[관찰]`. 포에버 클라이언트용 데이터가 상속하는 쪽은 `Forever/legacy/`(README: 변환된 클래식 기준선, 계속 활성)다.

## 5. 데이터 고지 (`licenses/`)

- 저장소 루트 `licenses/` 한 폴더에 데이터 고지와 제3자 라이선스 전문 사본을 둔다. 공개 데이터 팩(`datapack/local.sqlite.xz`)과 함께 나가는 고지가 이 폴더다(`docs/33` R3). 데이터 팩의 manifest 가 이 폴더 파일의 해시를 적는다(44절).
- 생성 고지: `THIRD_PARTY.txt`(원천 목록, 커밋 sha, 쓰는 값, 라이선스 단서, 마지막 줄에 폴더의 파일 목록), `CHANGES.txt`(변경 고지), `PROVENANCE-summary.txt`, `Blizzard-WagoDB2.txt`. `build.py build`(또는 `build --only notices`)의 `license_files`가 잠금 파일과 원본 캐시로 다시 쓴다. 손으로 고치지 않는다. 문구를 바꾸려면 생성기를 고치고 다시 만든다. 시험 `TestCommittedThirdParty`(`tools/wowf_db/test_build.py`)는 커밋된 `THIRD_PARTY.txt`가 잠금의 원천을 모두 적는지, [4] 이후 원천 절이 생성기 문구(`other_sources_section`)와 같은지, 마지막 줄의 파일 목록이 폴더와 같은지, 전문 사본의 git blob sha 가 잠금의 상류 파일과 같은지 본다. `CHANGES.txt`와 THIRD_PARTY [1]~[3] 절은 대조하지 않는다.
- 전문 사본: `GPL-3.0.md`, `QuestieDB-LICENSE.md`, `Questie-LICENSE.md`(원본 캐시에서 쓴다), `ForeverDB-LICENSE-*.txt`, `OpenMap-MIT.txt`, `WhatsTraining-MIT.txt`, `wowsims-forever-MIT.txt`(상류 파일 바이트 그대로, 이 폴더가 원본), `Leatrix-NOTICE.txt`(원본 `tools/wowf_db/vendor/leatrix/NOTICE.txt`).
- `build.py check`는 `THIRD_PARTY.txt`의 QuestieDB 커밋이 잠금 sha 와 같은지 보고, 데이터 팩 manifest 의 `licenses` 해시가 이 폴더와 같은지도 본다(44절).
- 인게임 라이선스 탭은 이 폴더의 파일을 "전문 위치(저장소 경로, 게임 폴더에는 없음)"로 보인다(`tools/addon_licenses.json`, 계약 39절).

## 6. 좌표 변환과 한계

- QuestieDB의 `spawns`는 `{[AreaTable ID] = {{x, y, phase?}, ...}}`이고 x/y는 그 지역 지도 기준 백분율이다. `data/Forever/*`는 이미 Era→Forever 좌표 변환이 끝난 결과다(`conversion.json`: 49개 지도 중 4개 계수 변경, 대상 빌드 1.60.1.69893). 그래서 **좌표 계수를 다시 적용하지 않는다**. `[관찰]` NPC/Item/Object DB의 sha256은 `conversion.json`의 `output_sha256`과 같다. Quest DB는 다르다(변환 뒤 퀘스트 파일이 다시 수정된 것으로 보인다 `[미검증]`. 퀘스트 좌표는 `triggerEnd` 41개뿐이다).
- 지역 ID → uiMapId: `support/Forever/Zones/areaIdToUiMapId.lua`의 override 표를 먼저 보고 본 표를 다음에 본다(긴 문자열 본문을 줄 단위 정규식으로 읽음).
  - 값 0(표시 억제) → NULL
  - override 중 "Referenced dungeon area / synthetic dungeon alias"(던전 입구용, 이 클라이언트의 네이티브 층 지도 아님) → NULL
  - `conversion.json`의 대상 빌드 지도 목록(60개)에 없는 uiMapId → NULL(`non_native`)
  - `X -> Y` 주석(하위 지역을 상위 지도로 보냄) → 지도만 고른 것이고 좌표 재투영은 아님 → 상태 `ancestor` `[미검증]`
  - `{-1,-1}` → 인스턴스 안에 있다는 표시일 뿐 좌표가 아님 → x/y/ui_map_id NULL, 상태 `instance`
- 실제 빌드 결과 `[관찰]`: locations 106,113행 중 **103,270행(97.3%) 변환 성공**, 2,843행은 `instance`(NPC 2,125, 오브젝트 718). `unmapped`, `non_native`, `ancestor` 상태의 spawn은 0건이다. 엔티티 대표 지역(`zoneID`)의 uiMapId는 NPC 6,507/10,119, 오브젝트 4,415/6,645, 퀘스트 2,795/4,244(음수 `zoneOrSort` 983건은 QuestSort라 지도 아님)이다.
- 던전 입구 좌표(`support/Forever/Zones/dungeons.lua`)는 `conversion.json`이 "not converted" 목록에 올린 자료라 쓰지 않았다. 그래서 `instance` 2,843행에는 입구 좌표를 대신 넣지 않았다.
- `zone_name_ko`는 항상 NULL이다. QuestieDB 엔티티 로컬라이즈는 지역 이름을 다루지 않는다. 게임 안에서는 `C_Map.GetMapInfo(uiMapId).name`으로 얻는다.
- 지역 표는 빌드 1.60.1.69893/70291까지 검토된 것이고 이 PC 클라이언트는 1.60.1.71139다. 그 사이에 바뀐 지도는 반영되지 않았을 수 있다 `[미검증]`.
- `conversion.json`은 이 데이터를 "a converted Era baseline, not complete Forever content"라고 설명한다. 포에버에서 새로 생긴 퀘스트/NPC는 빠져 있을 수 있다. 그럴 때는 wowdb로 넘어간다.
- `l10n/Forever/traces/*`(게임 내 추적 번역)와 `src/corrections/*`는 계약 19.1 범위 밖이라 쓰지 않았다.

## 7. wago.tools 조사 결과 (2026-12-02 시점 미사용 사유. 2026-12-03 계약 19.6 예외로 사용 시작, 11절)

- `[관찰]` 2026-12-02 `https://wago.tools/api/builds`를 1회 요청했다. 제품 `wowf` 목록에 이 PC의 빌드 **1.60.1.71139**가 있다(2026-11-25 등록). `https://wago.tools/db2/SpellName/csv?build=1.60.1.71139`에 HEAD 1회를 보냈고 `200 text/csv`였다. 내보내기 자체는 가능하다.
- 그러나 이용 조건(terms, 자동 수집이나 재배포 허용 여부)을 찾지 못했다. wago.tools 첫 화면은 SPA라 약관 링크가 정적 HTML에 없고, `/terms`는 404였다. `wago.io/terms-of-service`는 스크립트로만 렌더되어 내용을 확인하지 못했다. 계약 19.1("각 원천의 라이선스를 확인하지 못하면 쓰지 않는다")에 따라 **구현하지 않았다**. 그 밖에는 요청하지 않았다(모두 순차, 총 6회: builds 1, 첫 화면 2(그중 1회는 403), 약관 페이지 2, CSV HEAD 1).
- 추천: 이용 조건이 확인되면 아이템 품질(`ItemSparse`의 품질 열)과 아이콘 fileID(`Item`의 아이콘 열), 주문 이름(`SpellName`)만 `build=<클라이언트 빌드>`로 받아 `items.quality`, `items.icon_file_id`를 채우는 것이 가치가 크다. 표/열 이름과 한국어 로케일 파라미터는 `[미검증]`이다. 그때까지 주문 랭크, 아이템 품질, 아이콘은 wowdb 폴백을 쓴다.

## 8. MCP `wowlocal` (`tools/wowf_ask/wask/local_mcp.py`)

```
python -X utf8 tools/wowf_ask/wask/local_mcp.py --db data/db/local.sqlite
```

- 규약은 `state_mcp.py`와 같다(줄 단위 JSON-RPC 2.0, 프로토콜 2025-03-26, 배치 미지원). 네트워크를 쓰지 않는다.
- SQLite는 `file:<경로>?mode=ro` URI와 `PRAGMA query_only`로 연다. 질의는 전부 매개변수화하고 LIKE의 `% _ \`는 `ESCAPE '\'`로 이스케이프한다. 결과 JSON은 UTF-8 12KB 이하이며 넘으면 가장 긴 목록부터 반씩 줄이고 `truncated:true`를 붙인다.
- 도구: `local_search(query, kind?, limit?)`(한국어 부분 일치, 영어 대소문자 무시 일치/접두/부분 일치, 정확 > 접두 > 부분 순), `local_get(kind, id)`, `local_quest(id|name)`(시작/종료와 좌표, 목표, 보상, 선행, 다음), `local_npc(id|name)`(위치 최대 15곳, 퀘스트, 드롭 아이템), `local_item(id|name)`(드롭 NPC/오브젝트와 대표 좌표, 판매, 보상 퀘스트). 모든 결과에 `source: "QuestieDB@<sha7>"`가 붙는다.
- 지역 퀘스트 목록 도구 `local_zone_quests`는 16절, 지역 퀘스트 보상 경험치 합계 `local_zone_xp`는 31절.
- `claude_runner`에 붙이는 일(19.3 둘째 항목)은 이 작업 범위 밖이다. DB 파일이 없으면 도구가 "wowdb를 쓰세요" 오류를 돌려준다.

## 9. 진영 필터 (`wowlocal`)

사용자 요구: 진영(호드/얼라이언스)에 따라 답이 완전히 달라야 한다.

- 서버 인자 `--faction Alliance|Horde|Neutral`(생략 가능)와 도구 인자 `faction`(선택)이 있다. **서버 인자가 있으면 그것이 우선**이고, 에이전트가 도구 인자로 다른 진영을 넘겨도 무시한다. 둘 다 없으면 필터 없이 예전과 같이 동작한다. `Neutral`은 진영 전용 항목을 빼지 않고 표기만 한다.
- 퀘스트 판정(`race_mask`): 0 또는 NULL이면 공용(`both`)이다. 얼라이언스 종족 비트(Human 1, Dwarf 4, NightElf 8, Gnome 64, 합 77)만 있으면 `Alliance`, 호드 종족 비트(Orc 2, Undead 16, Tauren 32, Troll 128, 합 178)만 있으면 `Horde`, 양쪽이 섞이면 `both`다. 그 밖의 비트만 있으면 `unknown`이고 빼지 않는다.
- 상위 비트의 의미 `[관찰]`:
  - 실제 DB 분포: 0(1,464건), 4294967373 = 2^32 + 77(1,321건), 8589934770 = 2^33 + 178(1,170건). 나머지는 1, 4, 5, 8, 16, 32, 65, 128, 130, 144 같은 하위 비트 단일값이다(DB 전체 판정: 공용 1,464, 얼라 1,488, 호드 1,292).
  - 근거 1: QuestieDB `src/corrections/enum/expansions.lua`(고정 sha)의 Forever `raceKeys`에 `[95] = 4294967296 -- SKYBORNE_ALLIANCE`, `[96] = 8589934592 -- SKYBORNE_HORDE`가 있다. 같은 파일에서 `ALL_ALLIANCE = classicAlliance + raceMaskById[95]`, `ALL_HORDE = classicHorde + raceMaskById[96]`이다.
  - 근거 2: `conversion.json`의 `quest_race_masks`가 `{"77": 4294967373, "178": 8589934770}`, 즉 진영 전체 마스크를 Forever 신규 종족이 포함된 값으로 바꿨다고 기록한다.
  - 따라서 비트 32는 얼라이언스 쪽, 비트 33은 호드 쪽 Forever 신규 종족이다. 구현은 하위 32비트 판정에 이 두 비트를 각 진영에 더해 판정한다. 실제 값에서는 하위 32비트만 본 결과와 같다.
- NPC 판정(`friendly_to`, QuestieDB `friendlyToFaction`): `'A'`면 얼라이언스에만 우호(호드 도시/시설의 반대편), `'H'`면 호드에만 우호, `'AH'`면 양쪽 우호, NULL이면 양쪽 모두 적대(몬스터 등 공격 대상)다. 실제 분포는 A 2,045, H 1,451, AH 2,459, NULL 4,164다. 진영이 정해지면 반대 진영 전용(`'A'` 또는 `'H'`) NPC만 뺀다. `hostile`과 `both`는 그대로 두고, 그 밖의 값은 `unknown`으로 표기하되 빼지 않는다.
- 빼는 곳:
  - `local_search`의 퀘스트와 NPC 결과
  - `local_quest`/`local_npc`/`local_item`을 이름으로 찾을 때의 후보
  - `local_quest`의 시작/종료 NPC, 선행 퀘스트
  - `local_npc`의 주는/받는 퀘스트
  - `local_item`의 보상 퀘스트, 드롭 NPC, 판매 NPC
- 응답에는 `viewer_faction`과 `faction_filtered`(이번 호출에서 뺀 건수)가 붙고, 퀘스트와 NPC 항목에는 `faction`이 붙는다. `local_search`는 일치 항목을 최대 500건까지 훑으며 센다.
- id로 직접 조회할 때(`local_get`, `local_quest/npc/item`의 `id`)는 빼지 않고 `faction`과 `opposite_faction: true`만 표기한다.
- 한계: QuestieDB 보정을 적용하지 않은 원시 마스크라서, 보정으로 진영이 바뀐 퀘스트는 반영되지 않는다 `[미검증]`. `friendly_to`는 NPC의 진영 템플릿에서 나온 값이라 중립 도시 NPC나 일부 이벤트 NPC는 실제 게임과 다를 수 있다 `[미검증]`.

## 10. 종족 필터 (`wowlocal`)

사용자 요구: 직업이 같아도 종족에 따라 답이 달라야 한다.

- 서버 인자 `--race <토큰>`과 도구 인자 `race`가 있다. 서버 인자가 우선이고 도구 인자로 우회할 수 없다. 둘 다 없으면 종족 필터 없이 동작한다. 진영 필터와는 따로 동작하므로 둘 다 주는 것이 정상 경로다.
- 토큰은 애드온이 보내는 `UnitRace`의 두 번째 반환값(영어)이다. 매핑:

| 토큰 | race_mask 비트 | 진영 |
|---|---|---|
| `Human` | 1 | Alliance |
| `Orc` | 2 | Horde |
| `Dwarf` | 4 | Alliance |
| `NightElf` | 8 | Alliance |
| `Scourge`(별칭 `Undead`) | 16 | Horde |
| `Tauren` | 32 | Horde |
| `Gnome` | 64 | Alliance |
| `Troll` | 128 | Horde |

- 근거 `[관찰]`:
  - QuestieDB(고정 sha) `src/corrections/enum/expansions.lua`의 `raceMaskById`(race ID → 비트: 1→1, 2→2, 3→4, 4→8, 5→16, 6→32, 7→64, 8→128, 9→256 GOBLIN, 95→2^32 SKYBORNE_ALLIANCE, 96→2^33 SKYBORNE_HORDE)를 보았다.
  - 같은 파일의 Forever `raceKeys`는 위 8종족, `GOBLIN`, `SKYBORNE_ALLIANCE/HORDE`다.
  - 실제 DB의 종족 단일 마스크 분포: NightElf(8) 49, Tauren(32) 40, Undead(16) 33, Dwarf(4) 30, Human(1) 27, Troll(128) 16, Orc(2) 5, Gnome(64) 4. 조합 마스크는 5(Human+Dwarf) 37, 130(Orc+Troll) 15, 65(Human+Gnome) 14, 144(Undead+Troll) 12, 68(Dwarf+Gnome) 6, 162(Orc+Tauren+Troll) 1. 비트 256(Goblin)을 쓰는 퀘스트는 없다.
- 매핑하지 않는 토큰: `Goblin`, Skyborne 계열 등. Goblin은 Forever 진영 마스크(`ALL_HORDE`)에 들어 있지 않고, Skyborne의 `UnitRace` 토큰은 확인하지 못했다 `[미검증]`. 이런 토큰은 종족 필터를 적용하지 않고 진영 필터만 쓴다. 응답에 `race_note`를 붙인다.
- 판정: 비트 32와 33(Forever 신규 종족 진영 비트)은 진영 판정에만 쓰고 종족 판정에서는 뺀다.
  - 마스크가 0이면 `race_ok: true`
  - 남은 하위 비트에 플레이어 비트가 있으면 `true`, 없으면 `false`(제외)
  - 진영 비트만 있으면 `"unknown"`(제외하지 않음)
  - 같은 진영의 다른 종족 전용 퀘스트(예: NightElf 전용 49건)도 빠진다.
- 응답과 표기:
  - 응답에 `viewer_race`와 `race_filtered`가 붙고, 퀘스트 항목에 `race_ok`가 붙는다.
  - 진영 제외가 먼저 적용되고, 그 뒤 남은 것 중 종족 때문에 빠진 것만 `race_filtered`로 센다.
  - id 직접 조회는 빼지 않고 `race_ok`와 `opposite_race: true`만 붙인다.
  - NPC에는 종족 정보가 없으므로 종족 필터를 적용하지 않는다.
- 실제 DB `[관찰]`: 받을 수 있는 퀘스트는 Human 2,863, NightElf 2,834, Orc 2,655, Tauren 2,675건이다(전체 4,244). 퀘스트 검색 "Tome"은 Human 24건(종족 제외 15), NightElf 4건(35), Orc 3건(36)이고, "텔드랏실"은 Human 1건, NightElf 2건, Orc 0건이다.
- 한계: QuestieDB 보정을 적용하지 않은 원시 마스크다. 종족 제한 보정은 `conversion.json`의 `not_converted`에 "race-specific restrictions"로 적혀 있어 Forever 실제 제한과 다를 수 있다 `[미검증]`.

## 11. wago.tools DB2 확장 (계약 19.6, 빌드 1.60.1.71139)

사용자 결정(2026-12-03)에 따라 19.1에 예외를 두었다. 근거는 `docs/results/data-source-matrix.md`다. wago의 robots.txt와 llms.txt는 CSV 내보내기만 허용한다. 데이터에는 라이선스가 없고, 권리는 Blizzard에 있다.

### 11.1 받기와 고정
- 코드: `tools/wowf_db/wago.py`(받기, 잠금, 열 검증), `tools/wowf_db/wago_transform.py`(변환, 병합).
- 실행:
  - `python -X utf8 tools/wowf_db/build.py build --wago`: wago 단계만 실행하고 기존 SQLite에 추가한다. 잠금에 없는 CSV만 받는다.
  - `build --wago --update`: 모두 다시 받아 잠금을 갱신한다.
  - 일반 `build`(QuestieDB 단계)는 SQLite를 새로 만든 뒤, wago 캐시가 잠금대로 있으면 **네트워크 없이** wago 표를 다시 적용한다.
- 요청 규칙:
  - `https://wago.tools/db2/<Table>/csv?build=1.60.1.71139[&locale=koKR]`만 요청한다(HTML `/db2` 금지). enUS는 locale 파라미터 없이 요청한다(사이트 기본값).
  - 테이블·로케일당 1회, 순차, 요청 간격 1.25초 이상, UA는 `wowf-db/1.0 (open-source data build)`다. 잠금(`SOURCES.lock.json`)의 `user_agent` 는 그 파일들을 받을 때 실제로 보낸 값이며, 캐시만 읽는 재실행은 이 값을 바꾸지 않는다(`wago.recorded_user_agent`).
  - 응답이 `text/csv`가 아니면 실패한다(예: `{"errors":"Table not found."}`).
- 캐시: `data/db/raw/wago/1.60.1.71139/<Table>.<locale>.csv`(gitignore).
- 잠금: `SOURCES.lock.json`의 `wago.files`에 테이블, 로케일, URL, SHA-256, 크기, 줄 수를 적는다. 캐시나 다시 받은 파일의 SHA-256이 잠금과 다르면 실패한다.
- 열 검증: `wago_transform.REQ`에 테이블별 기대 열을 적어 두었다. 하나라도 없으면 `WagoError`로 실패하고 값을 추측하지 않는다.
- 실제 취득 `[관찰]`:
  - 2026-12-03, 45개 파일, 26,646,860 B, 약 89초(요청 45회).
  - 큰 파일: ItemSparse koKR 5.5MB, enUS 5.4MB, SpellEffect 3.9MB, SpellMisc 3.1MB, Spell koKR 2.7MB.
  - 쓰지 않은 표: `ManifestInterfaceData`, `TextureFileData`. 아이콘은 fileID만 저장한다(게임이 `SetTexture(fileID)`로 그림).
- 받은 테이블과 로케일:
  - koKR+enUS: `SpellName`, `SkillLine`, `TalentTab`, `SpellItemEnchantment`, `Achievement`, `Achievement_Category`, `Faction`, `ChrRaces`, `ChrClasses`, `LFGDungeons`, `DungeonEncounter`, `Map`, `AreaTable`, `UiMap`, `ItemSparse`
  - koKR만: `Spell`, `ChrSpecialization`
  - enUS만: `SpellMisc`, `SpellLevels`, `SkillLineAbility`, `SkillRaceClassInfo`, `Talent`, `TraitNode`, `TraitDefinition`, `TraitNodeEntry`, `TraitNodeXTraitNodeEntry`, `TraitEdge`, `TraitCond`, `TraitNodeGroupXTraitCond`, `TraitNodeGroupXTraitNode`, `SkillLineXTraitTree`, `SpellReagents`, `SpellEffect`, `ItemEffect`, `ItemXItemEffect`, `FactionTemplate`, `Item`

- 특성 트리용 추가 취득 `[관찰]`(2026-12-03, 11.8절): 테이블당 1회, 요청 간격 1.25초 이상, CSV 경로만. 받은 것은 위 7개(합 약 10만 바이트)와 시험용으로 받았다가 쓰지 않아 지운 3개(`TraitTree`, `TraitNodeGroup`, `TraitCost`)다. 이 빌드에서 `/db2/<Table>/csv`가 HTTP 400을 주는(=없는) 표는 `TraitTreeLoadout`, `TraitTreeLoadoutEntry`, `TraitNodeEntryXTraitCost`, `TraitNodeXTraitCond`, `TraitSubTree`다. 잠금은 52개 파일, 26,737,127 B.

### 11.2 걸러내기 규칙 `[미검증]`과 실제 건수
| 규칙 | 내용 | 건수 |
|---|---|---|
| `old_test_name` | 영어 이름에 `(OLD)`, `(TEST)`, `(NYI)`, `(DND)`, `[DNT]`, `Deprecated`, 단어 `TEST`/`OLD`/`DND`/`DNT`, `zz` 접두가 있음(주문, 아이템, 마법부여, 업적, 평판). 그 주문을 쓰는 기술 행도 같이 뺀다 | 2,658 |
| `ability_no_spell_name` | SkillLineAbility의 주문이 SpellName에 없음 | 1,127 |
| `item_negative_expansion` | `ItemSparse.ExpansionID < 0`(클래식 잔존 추정) | 18 |
| `skill_line_test` | SkillLine 이름이 `Test`/`[DNT]`(시험용 전문기술) | 3 |

- 빼지 않고 표시만 하는 것:
  - 종족은 `forever_playable`(QuestieDB Forever `raceKeys`의 8종족과 Skyborne 95/96만 1)로 표시한다. 블러드 엘프 등 다른 종족 행은 남긴다.
  - koKR 값이 영어 원문과 같고 한글이 없으면 한국어 이름을 NULL로 둔다(번역 없음).
  - `ItemSparse`에 없는 아이템(Item만 있는 12,608건)은 아이콘만 채운다. 품질과 이름은 NULL이다.
- 클라이언트에 등록되었다고 서버에서 열린 콘텐츠라는 뜻은 아니다. 남은 클래식 행을 완전히 가려내지는 못한다.

### 11.3 SQLite 추가 표 (실제 빌드의 행 수와 한국어 보유)
| 표 | 주요 열 | 행 | 한국어 |
|---|---|---|---|
| `spells` | id, name_ko/en, rank_ko, description_ko(원문, `$` 변수 미해석), aura_description_ko, icon_file_id, school_mask, base_level/spell_level/max_level | 30,748 | 29,843 (97.1%) |
| `skill_lines` | id, name_ko/en, category(7 직업, 9 부가/종족, 11 전문기술), class_mask/race_mask/min_level(SkillRaceClassInfo) | 151 | - |
| `abilities` | spell_id, name_ko/en, rank_ko, learn_level(=SpellLevels.BaseLevel), skill_line, class_mask, race_mask(64비트, 0=제한 없음), acquire_method, supersedes_spell, is_talent | 3,783 | 3,780 |
| `recipes` | spell_id, name_ko/en, profession_ko/en, min_skill_line_rank(**습득 요구치 아님**), trivial_low/high, product_item_id/count, reagents `[[item,count]]`, taught_by_items(도안), learn_skill_rank(도안의 RequiredSkillRank) | 2,626 (결과 아이템 2,312, 도안 숙련 1,810) | 2,619 |
| `talent_tabs`, `talents` | 트리, tier/column, ranks(주문 ID 목록), prereqs | 27 / 432 | 27 / 416 |
| `talent_trees`, `talent_nodes`, `talent_entries`, `talent_edges` | Trait 계열을 평탄화한 특성 트리(11.8절) | 37 / 559 / 562 / 99 | 노드 555/559, 항목 559/562 |
| `traits_raw` | TraitNode, TraitDefinition, ChrSpecialization 원본 행(JSON) | 1,234 | - |
| `enchants` | effects `[[type,arg,points]]`, required_skill_id/rank, source_spells(Effect 53) | 2,220 | 2,213 |
| `achievements` | title/description/reward_ko, faction(Alliance/Horde/both), category, points | 474 | 403 |
| `factions`, `faction_templates` | name/description_ko, reputation_index, parent, side(상위가 469면 Alliance, 67이면 Horde) | 249 / 454 | 243 |
| `races` | token(ClientFileString=UnitRace 토큰), name_ko/en, playable_bit, race_mask, faction(FactionTemplate.FactionGroup), forever_playable, lore_ko | 58 | 58 |
| `classes` | token(Filename=UnitClass 토큰), name_ko/en, class_mask(=1<<(ID-1)) | 9 | 9 |
| `dungeons` | LFGDungeons + Map(MapID가 0이면 영어 이름으로 인스턴스 지도 연결) + DungeonEncounter 보스, faction, max_players. **level_min/max는 원천이 없어 NULL** | 76 | 76 |
| `areas` | kind(area/uimap), id, name_ko/en, parent, exploration_level | 1,464 | 1,411 |

- `items` 병합:
  - QuestieDB 행 10,072건은 값을 보존하고 NULL 칸(quality, icon_file_id, item_level, required_level, name_ko)만 채웠다.
  - wago에만 있는 8,677건은 새 행으로 넣었다. Item 아이콘만 있는 4,796건은 아이콘을 채웠다.
  - 결과: items 23,566행, 한국어 22,437행. `sources`에는 `… + wago:ItemSparse@71139`처럼 덧붙인다.
- 다른 wago 엔티티의 `sources` 행: `source='wago:<Table>@71139'`, `sha`는 그 CSV의 SHA-256 앞 16자, `license='Blizzard Entertainment game data via wago.tools DB2 export; no open-source license claimed'`.
- `meta`에 `wago_build`, `wago_product`, `wago_acquired`, `wago_source`, `wago_report`를 넣는다.
- 용량: SQLite 47.1MB(gitignore), 전체 build 약 16초(캐시 사용 시).

### 11.4 특성: Talent/TalentTab 과 Trait 계열
- `[관찰]` 같은 빌드에 둘 다 있다.
  - `Talent` 432행과 `TalentTab` 27개: 직업 9 × 3트리. 클래식 배치(tier, column, `SpellRank_0..8`, 선행 특성)다.
  - `TraitNode` 559행(트리 16개)과 `TraitDefinition` 665행: Talent 1랭크 주문 432개 중 354개가 `TraitDefinition`에도 있다. 나머지 181개는 SoD 룬 계열로 보이는 주문이다(예: 408490 "용암 폭발").
  - `ChrSpecialization`은 직업마다 1개("마법사" 등)와 "기본"으로 총 10개다. 전문화를 3개로 나누지 않는다.
- `[관찰]` 이 PC 의 플레이어 프로필(애드온이 `C_Traits`로 모은 `talents`)의 nodeID 는 전부 `TraitNode.ID`로 풀린다. 즉 실제 게임 특성 창은 **Trait 쪽**이다. 이전 판단("Talent/TalentTab 우선")은 뒤집는다.
- `[관찰]` 두 표는 내용도 다르다. 직업 트리 9개(`SkillLineXTraitTree`)의 선행 간선 74개 중 클래식 `Talent.PrereqTalent`와 이름 쌍이 같은 것은 21개뿐이다. 예: 클래식은 신비한 불안정성→신비의 마법 강화(Arcane Instability→Arcane Power), Trait 는 냉정→신비의 마법 강화(Presence of Mind→Arcane Power)이고, 얼음창→서리의 손가락(Ice Lance→Fingers of Frost)은 Trait 에만 있다. 그래서 `local_talent`는 Trait 표만 쓰고, `Talent`/`TalentTab`은 `is_talent` 표시와 기존 조회(`local_spell`)용으로만 남긴다. Trait 표가 없는 DB 에서만 클래식 표로 폴백한다.

### 11.5 종족·직업 토큰 검증 (9, 10절 보강)
- `ChrRaces.ClientFileString`과 `PlayableRaceBit`:
  - Human 0, Orc 1, Dwarf 2, NightElf 3, **Scourge** 4, Tauren 5, Gnome 6, Troll 7 → 10절 매핑과 같다.
  - **Skyborne**은 ID 95(High Order, 비트 32, 얼라이언스 템플릿 3629)와 ID 96(Windshaper, 비트 33, 호드 템플릿 3628)인데 토큰은 둘 다 `Skyborne`이다.
- 그래서 `wowlocal`은 `race=Skyborne`일 때 진영으로 비트를 정한다(Alliance → 2^32, Horde → 2^33). 진영이 없으면 종족 필터를 적용하지 않는다. Skyborne의 퀘스트 판정은 비트 32와 33 자체로 한다(고전 종족은 10절처럼 이 비트를 뺀다).
- 직업: `ChrClasses.Filename` 9개(WARRIOR 1, PALADIN 2, HUNTER 3, ROGUE 4, PRIEST 5, SHAMAN 7, MAGE 8, WARLOCK 9, DRUID 11). 마스크는 `1 << (ID-1)`이다(SkillLineAbility의 Frostbolt ClassMask 128 = MAGE로 확인).

### 11.6 `wowlocal` 도구 추가와 직업 필터
- 서버 인자 `--class <토큰>`과 도구 인자 `class`가 생겼다. 진영, 종족과 마찬가지로 서버 인자가 우선한다.
- 모든 wago 도구 결과는 `source: "wago.tools DB2@71139"`이고, 12KB 상한이 적용된다.

| 도구 | 내용 | 필터 |
|---|---|---|
| `local_spell(id 또는 name)` | 주문 정보 + 그 주문을 기술로 배우는 계열 + 특성 여부 | 직업/종족(기술 목록) |
| `local_ability(name)` | 랭크 표(주문 ID, "N 레벨", 습득 레벨) | 다른 직업/종족 기술 제외 |
| `local_ability(class, level_min, level_max)` | 그 직업이 레벨대에 배우는 기술(특성 주문 제외) | 직업 필수 |
| `local_talent(class?, spec?, name?, level?)` | Trait 특성 트리(11.8절): 노드(이름, row/col, 최대 랭크, 필요 포인트, 선행, 선택지)와 플레이어 프로필 대조(현재 랭크, 찍을 수 있는 노드). 특성/포인트/빌드 질문은 `local_ability`보다 먼저 | 직업(서버 `--class`가 우선, 한국어 이름도 됨). 직업을 모르면 전문화/특성 이름이나 프로필 노드로 추정 |
| `local_recipe(name 또는 profession)` | 재료, 결과, 도안과 습득 숙련 / 전문기술별 목록 | - |
| `local_enchant(id 또는 name)` | 효과, 요구 기술, 거는 주문 | - |
| `local_achievement(id 또는 name)` | 설명, 보상, 분류, 점수 | 반대 진영 업적 제외 |
| `local_faction(id 또는 name)` | 설명, 상위/하위 평판, 소속 | 반대 진영 평판 제외 |
| `local_race(id, name 또는 token)` | 종족 정보와 종족 특성 기술(탈것 숙련 포함) | Skyborne은 진영으로 선택 |
| `local_dungeon(id 또는 name)` | 지도, 인원, 보스 | 반대 진영 전용 던전 제외 |

- id로 직접 조회하면 빼지 않고 `opposite_faction`만 표기한다. 이름 검색에서 빠진 건수는 `faction_filtered`, `race_filtered`, `class_filtered`에 센다.

### 11.7 라이선스
- `licenses/Blizzard-WagoDB2.txt`(계약 19.6-3 문구)를 만든다. `THIRD_PARTY.txt` [2]에는 테이블별 SHA-256을, `CHANGES.txt`에는 wago 변환 내역을 적는다.
- wowdb는 대량 수집하지 않는다(`docs/results/data-source-wowdb.md`). guide와 camp/legacy는 원천이 없으므로 wowdb 질의를 유지한다.

### 11.8 특성 트리 평탄화와 `local_talent` (Trait 계열)
**표와 열 `[관찰]`** (wago.tools DB2 CSV, 빌드 1.60.1.71139):
| 표 | 행 | 쓰는 열 |
|---|---|---|
| `TraitNode` | 559 | ID, TraitTreeID, PosX, PosY, Type(558개 0, 1개 1) |
| `TraitNodeXTraitNodeEntry` | 562 | TraitNodeID, TraitNodeEntryID, _Index (노드 558개, 한 노드가 항목 5개, 항목 없는 노드 1개) |
| `TraitNodeEntry` | 666 | ID, TraitDefinitionID, MaxRanks(1·2·3·5), NodeEntryType |
| `TraitDefinition` | 665 | ID, SpellID (이름·설명은 `SpellName`/`Spell` koKR. `OverrideName_lang`이 있는 행은 1개뿐이라 안 씀) |
| `TraitEdge` | 99 | LeftTraitNodeID, RightTraitNodeID, Type(직업 트리는 전부 2) |
| `TraitCond`, `TraitNodeGroupXTraitCond`, `TraitNodeGroupXTraitNode` | 171 / 171 / 2159 | 잠금 규칙: 그룹의 노드는 "다른 그룹에 SpentAmountRequired 만큼 썼을 때" 열린다 |
| `SkillLineXTraitTree` | 9 | 직업 트리 9개의 주(primary) 표시: 1082, 1089, 1091, 1100, 1111, 1112, 1114, 1116, 1117 |
- `TraitTree`에는 직업 열이 없다. 나머지 트리(1058 마법사 9노드, 1083 드루이드 36노드 등 7개)는 구형이거나 직업 없는 트리로 보이며 `is_primary=0`으로 둔다.

**평탄화 규칙** (`tools/wowf_db/wago_transform.py::_trait_tables`):
- 직업: 노드 주문이 `Talent`에서 속한 `TalentTab`의 `ClassMask` 다수결. 전문화: 트리 안 PosX 구역(간격 1500 초과)마다 그 구역에서 `TalentTab`에 속한 주문이 가장 많은 탭(1020/5020/9080 대역이 각각 한 전문화). 판정 못 하면 NULL(직업 트리 9개는 전부 판정됨).
- 행: `(PosY-2130)/600` 반올림. 열: 구역 최소 PosX 부터 600 단위. `[관찰]` 일부 노드의 좌표에 0 이 하나 더 붙어 있어(102800, 39300, 21300 등) 20000/12000 초과 값은 10으로 나눈다.
- 필요 포인트: 노드를 잠그는 `TraitCond.SpentAmountRequired` 최댓값(없으면 0). 마법사 트리에서 행 r 의 노드는 5×r 이고(`[관찰]`, 직업 트리 9개 중 `required_points != 5*row`인 노드는 사냥꾼 1개) 조건의 "쓴 포인트"는 윗줄 노드 그룹 합이다.
- 이름: `TraitDefinition.SpellID`의 koKR 이름, 없으면 영어 이름만 두고 `name_ko`는 비운다. 항목이 없거나 이름 규칙(OLD/TEST)에 걸린 노드는 이름 NULL 로 남긴다(지어내지 않는다).
- 선택지: 한 노드에 항목이 여럿이면 `node_type='choice'`. `[관찰]` 직업 트리에는 선택 노드가 없다(`Type=1` 노드 1개는 직업 없는 트리 1188). 그래서 애드온이 선택된 entryID 를 보낼 필요가 없고, 최대 랭크는 DB 에서 온다.

**실제 행 수 `[관찰]`**: `talent_trees` 37(트리×전문화), `talent_nodes` 559, `talent_entries` 562, `talent_edges` 99. 한국어 이름: 노드 555/559, 항목 559/562. 비어 있는 것은 모두 직업 트리 밖이거나 이름 없는 노드다(주문 없는 정의 2, 주문 22571 은 이름이 SpellName 에 없음 1, 항목 없는 노드 1). 직업 트리 9개(primary)에는 전문화 NULL 도 이름 NULL 도 없다.

**`local_talent` 계약** (`wowlocal`):
- 인자: `class`(토큰 또는 한국어/영어 직업 이름), `spec`(`tree`는 같은 뜻), `name`(특성 이름 부분 일치, 영어도 됨), `level`(남은 포인트 추정용). 서버 `--class`가 우선.
- 직업을 모르면 프로필 노드가 속한 트리로 추정하고, 그것도 없으면 전문화/특성 이름으로 직업을 찾는다. 후보가 여러 직업이면 오류가 아니라 `need_class` + `candidates`를 돌려준다. 같은 직업에 트리가 둘 이상이면 프로필 노드가 있는 쪽, 없으면 primary 쪽을 쓰고 나머지는 `other_tree_ids`로 알린다.
- 결과: `specs[].nodes[]`(`id, name, row, col, max, need?, pre?, choice?`), 이름이 하나로 좁혀지거나 노드가 12개 이하이면 `desc`(설명 160자. 11.9의 풀린 설명이 있으면 그것, 없으면 원문)와 `unlocks`도 준다. 직업 하나 전체(약 4.5~4.8KB)가 12KB 안에 들어온다(9개 직업 모두 `truncated` 없음 `[관찰]`).
- 프로필 대조(서버 `--profile`, 읽기 전용, `talents` 카테고리만): 노드마다 `rank`와 `st`(`maxed|partial|open|need_points|need_prereq`), 전문화별 `points_spent`, `available`(열려 있고 랭크 여유가 있는 노드, 열리는 다음 노드 `leads_to`), `player.points_spent_total`, `unspent_reported`, `unknown_nodes`(DB 에 없는 프로필 노드 ID). 프로필이 없거나 꺼져 있거나 잘렸으면(`player.state`) 랭크 0 으로 보지 않고 대조를 생략한다.
- `status: "verified"`는 이름, 위치, 최대 랭크(게임 클라이언트 데이터)에 대한 것이고, `need`/`pre`/`available`의 규칙은 `rules_status: unverified`다.
- 남은 포인트: `HasUnspentTalentPoints`가 이 PC 프로필에서 0 으로 읽히는 것을 `[관찰]`했다(쓴 포인트 16, 이 사용자는 26레벨에서 1포인트가 남았다고 질문했다. 레벨-9=17과 맞는다). 그래서 `level`을 주면 총 포인트 = 레벨-9(클래식 규칙, `[미검증]`)로 `unspent_estimate`를 준다. 애드온 `State/State.lua`는 `C_Traits.GetTreeCurrencyInfo`의 `quantity` 합이 더 크면 그것을 남은 포인트로 보낸다(게임에서 확인 필요).
- 프리페치(`prefetch.py`): 질문에 특성/포인트/빌드/트리가 있고 직업(`--class`)이나 전문화 이름을 알면 `local_talent`를 한 번 부른다(인자는 전문화 이름과 질문의 레벨 숫자뿐).

**`[미검증]`**: 선행 간선(`TraitEdge.Type`=2)이 "왼쪽 노드를 최대 랭크까지 올려야 오른쪽이 열림"인지, 필요 포인트가 윗줄만 세는지, 클래식 표와 다른 21/74 간선이 게임 창과 같은지는 게임 특성 창과 대조해야 한다. 1081 트리는 간선이 양방향으로 적혀 있어 방향을 알 수 없는 쌍은 뺀다.

### 11.9 주문 수치와 설명 변수 풀이 (`tools/wowf_db/spell_data.py`, `spell_desc.py`, 2026-12-03)
원격 wowdb 정적 필드를 1차 출처로 다시 만드는 작업(docs/24 F2)이다. 원격 데이터는 저장하지 않았다.

**받은 테이블** (전부 enUS, 13개, 합계 약 1.17MB, `SOURCES.lock.json`에 SHA-256 고정): `SpellDuration`, `SpellRange`, `SpellRadius`, `SpellCastTimes`, `SpellCooldowns`, `SpellPower`, `SpellAuraOptions`, `SpellTargetRestrictions`, `SpellCategories`, `SpellCategory`, `SpellDescriptionVariables`, `SpellXDescriptionVariables`, `SpellProcsPerMinute`. 이미 받던 `SpellEffect`, `SpellMisc`, `Spell`은 열을 더 읽는다. `wago_transform.write` 다음에 돌며 네트워크를 쓰지 않는다.

**`spells`에 더한 열**: `cooldown_ms`(= max(RecoveryTime, CategoryRecoveryTime)), `category_cooldown_ms`, `gcd_ms`(StartRecoveryTime), `charges`, `charge_cooldown_ms`(ChargeCategory → SpellCategory), `duration_ms`(-1 = 취소할 때까지), `cast_time_ms`, `range_min`, `range_max`(적 대상, 야드), `costs`(JSON: `type`, `type_ko`, `amount`, `pct_of_base`, `per_second`, `optional`), `proc_chance`(1~100만. 101은 모든 오라의 기본값이라 NULL), `max_stacks`, `max_targets`, `description_resolved_ko`, `aura_description_resolved_ko`, `desc_unresolved`/`aura_desc_unresolved`(설명·오라 설명에 남은 변수 종류 JSON, 다 풀렸으면 NULL). 원문 `description_ko`는 그대로 둔다(`local_find_text`가 원문을 쓴다).
- 새 표 `spell_effects(spell_id, idx, effect, aura, base_points, variance, points_per_level, period_ms, radius, chain_targets, trigger_spell, misc_value, bonus_coefficient)`: `spells`에 있는 주문의 DifficultyID 0 효과 41,273행.
- `talent_entries.desc_resolved_ko`(풀고 나서 160자로 자름), `items.effect_resolved_ko`(효과 문구를 같은 순서로 풀어 이음).
- 비용 배율 `[관찰]`: 분노·룬 마력은 DB2 값을 10으로 나눈다(영웅의 일격 150 → 15 분노. 원격 `displayModifier: 10`과 같다). 재사용 대기시간은 `CategoryRecoveryTime`에도 있다(도발 RecoveryTime 0, CategoryRecoveryTime 8000).

**풀이 규칙**은 `spell_desc.py` 머리말에 있다. 요점: `$s`는 기본값 절댓값이고 Variance가 있으면 `최소~최대`(b×(1∓v/2) 반올림), `$o`는 기본값×지속/주기(오라 84·85는 주기 5초, 버림), `$d`는 본문에서 `8초`/`1.5분`/`1시간`, `${}` 안에서는 초 숫자다. 식은 사칙연산과 min/max/floor/ceil/abs/round만 직접 계산한다(eval 없음). 레벨에 따라 오르는 효과(`EffectRealPointsPerLevel`)는 **주문 레벨 기준** 값이다. 플레이어 상태(`$PL`, `$AP` 등), 특성·오라 조건(`$?s123[..][..]`, 조건이 든 `$<변수>`), 귀환 장소 `$z`, 오라 실시간 값 `$w`는 풀지 않고 원문으로 둔다. 조건문은 갈래 안의 변수만 푼다. 효과 행에서 온 값이 0 이면(기본값 0, 연쇄 대상 0) 서버 스크립트 값일 수 있어 풀지 않고 `zero_value`로 남긴다. 한국어 조사 `|1을;를;`은 앞 글자(한글, 숫자, %)의 받침으로 고른다.

**풀림률 `[관찰]`** (2026-12-03 빌드):
| 대상 | 변수 있는 문구 | 다 풀림 | 비율 |
|---|---|---|---|
| 주문 설명(`spells` 30,748행 중 설명 17,915) | 13,453 | 12,354 | 91.8% |
| 직업/종족 기술 주문 설명 | 2,856 | 2,515 | 88.1% |
| 오라 설명 | 5,121 | 3,938 | 76.9% |
| 아이템 효과 문구(`items.effect_ko`) | 1,588 | 1,430 | 90.1% |
| 특성 항목 설명(`talent_entries`) | 542 | 495 | 91.3% |

"다 풀림"은 `$` 변수가 남지 않았다는 뜻이고, 값이 맞다는 보증은 아니다. 글자별 대조 `[관찰]`(원격 툴팁이나 클래식에서 알려진 값): `$s`·`$m`·`$M`(화염구, 하급 치유 1랭크), `$o`(부패 40, 소생 45, 음식 61/243), `$d`·`$t`, `$a`(신비한 폭발 10미터), `$i`(천둥벼락 4), `$x`(연쇄 번개 3), `$q`(부활 1랭크 마나 135, 최하급 영혼석 400/700), `$u`·`$h`(맹독 5중첩 30%), `$n`(번개 보호막 3, 내면의 열정 20), `$v`(평정 40레벨), `$r`(불타는 토템 20미터). 대조하지 못한 `[추정]`: `$b`(연계 점수당 값) 10개, `$e` 25개, `$f` 1개, `$proccooldown`/`$procrppm` 18개 설명. 자릿수 표시 없는 `${}`의 소수 결과를 정수로 반올림한 설명이 41개 있다 `[추정]`(음식 `$o`는 버림이 맞았다).

남은 주문 설명 1,099개의 변수 종류(주문 수, 한 주문이 여러 종류일 수 있음): 특성·오라 조건 `cond` 251, 플레이어 상태 `player` 249(`$PL` 레벨 공식이 대부분), 효과 값 0 `zero_value` 182, 지속시간 없음 `d` 153, 없는 효과 번호 `missing_effect` 133, 없는 주문 참조 `missing_spell` 60, 반경 없음 `a` 44, 주기 없음 `t` 42, 깨진 식 `syntax` 33(예: 얼음 화살 116 의 `$m2$*`, 방어 태세 71 의 괄호 짝), 합계 불가 `o` 28, 모르는 변수 `ec` 23·`sk` 17·`@expandkey` 17 등. 오라 설명은 `$w`(실시간 값) 733이 가장 많다. `$z`(귀환석 8690, 영혼의 귀환 556 등)는 플레이어의 귀환 장소라 정적 데이터로 풀 수 없다.

**대표 주문 대조 `[관찰]`**: 화염구 12랭크(25306) "425~541의 화염 피해 … 8초에 걸쳐 총 60"이 원격 koKR 툴팁과 글자까지 같다. 도발(355) 재사용 대기시간 8초는 원격 `cooldown.effectiveMs 8000`과 같다. 하급 치유 1랭크(2050) 46~56, 1.5초, 30 마나는 원격과 같다. 2·3랭크(2052, 2053)는 로컬 86~102, 151~175이고 원격은 88~106, 156~182로 **다르다**. 시전 시간과 마나(2초/45, 2.5초/75)는 같다. 두 랭크 모두 레벨당 증가(`EffectRealPointsPerLevel` 0.7, 1.2)가 있어 원격 툴팁이 수집 캐릭터 레벨에서 오른 값일 가능성이 있다 `[추정]`. 다만 한 가지 레벨 공식으로 두 랭크 값을 모두 재현하지는 못했으므로 원인은 확인되지 않았다. 원격 조회는 7회(그중 1회는 시간 초과), 결과는 저장하지 않았다.

**크기와 시간 `[관찰]`**: VACUUM 기준 DB가 5.28MiB(58,150,912 → 63,688,704바이트) 늘었다. 이 단계는 약 4~5초, 전체 `build`는 약 31초다.

**`wowlocal` 도구**: `local_spell`은 `description`(풀린 문장), `description_unresolved`, `aura_description`, `aura_description_unresolved`, `stats`(`cooldown_s`, `gcd_s`, `charges`, `duration_s`, `cast_time_s`, `range_yd`, `costs`, `proc_chance`, `max_stacks`, `max_targets`), `effects`를 싣는다. 다 풀렸으면 원문은 뺀다. `local_ability(name)`은 랭크마다 `stats`, 랭크가 12개 이하이면 `desc`도 준다. 같은 `(name_ko, class_mask)` 계열에서 습득 레벨이 0/없는데 레벨 있는 행과 `rank_ko`가 같은 행은 중복 사본이라 빼지만(레벨을 몰라도 항상), 교관 행(`trainer_spells`)이 있는 id, 레벨 있는 행에 없는 `rank_ko`(예: 음료 창조 8 레벨), 레벨 있는 행이 없는 계열은 남긴다. 서버가 플레이어 레벨을 알면(`--level`) 계열마다 지금 쓸 수 있는 최고 랭크와 다음 랭크만 `stats`·`desc`를 싣고(습득 레벨을 모르는 행은 항상 상세), 모르면 예전처럼 모든 랭크에 싣는다. `local_spell(name)`은 최저 랭크가 아니라 레벨 이하 최고 랭크(레벨을 모르면 최고 랭크)를 주고, 랭크가 둘 이상이면 `ranks:[[spell_id, 습득 레벨]...]`을 함께 준다. 습득 레벨을 모르는 별개 랭크는 레벨을 모르거나 레벨 있는 랭크를 모두 배운 레벨에서 후보가 된다. `local_talent`의 `desc`는 풀린 설명을 우선한다. 이 열이 없는 옛 DB에서는 예전처럼 원문을 준다.

**`[미검증]`**: `${}` 결과를 자릿수 표시 없이 정수로 반올림하는 규칙, `$d`가 1분 이상일 때의 표기(`1.5분`), 조건문 갈래를 고르지 않는 정책이 게임 툴팁과 같은지는 게임에서 대조해야 한다.

## 12. 지명 조회 `local_place(id|name)` (`wowlocal`)

계기: 빠른 답이 "아우버다인은 호드의 수도"라고 지명 사실을 기억에 의존해 잘못 답했다. 지명 사실은 이 도구로 확인한다.

- 이름 해석:
  - `areas`(kind='area', wago AreaTable, 한국어/영어)에서 찾는다. 순위는 정확 > 접두 > 부분이다.
  - 같은 순위 안에서는 NPC가 많은 지역, 최상위 지역, ID 순으로 고른다.
  - 다른 후보는 `candidates`로 최대 10개 준다(상위 지역 이름, `continent_id` 포함). 예: "스톰윈드"는 1519 외에 다른 대륙 ID 2940의 16509 등 4개가 함께 나온다.
- 진영 판정: `AreaTable.FactionGroupMask`를 쓴다. 근거는 다음과 같다 `[관찰]`.
  - wago 71139 AreaTable 분포: 0 1,333, 2 33, 4 37, 6 1.
  - 값 2인 곳: 스톰윈드(1519), 아이언포지(1537), 다르나서스(1657), 어둠의 해안(148).
  - 값 4인 곳: 오그리마(1637), 언더시티(1497), 썬더 블러프(1638).
  - 이는 FactionTemplate.FactionGroup의 진영 비트(2 Alliance, 4 Horde)와 같은 체계로 보인다.
- 판정 규칙:
  - 2 → `Alliance`, 4 → `Horde`, 6 → `contested` `[미검증]`.
  - 자기 값이 0이면 상위 지역을 차례로 본다. 근거 문자열에 "상위 지역 N"을 적는다.
  - 끝까지 0이면 `unknown`이다(분쟁 지역과 중립 지역을 구분할 근거가 없음). 하위 마을(아우버다인, 칼바위 언덕, 톱니항, 무법항 등)은 모두 자기 값이 0이다.
- 보조 근거: `npc_friendly_to`는 그 지역 NPC의 QuestieDB `friendly_to` 분포다(A/H/AH/hostile).
- NPC 범위: QuestieDB `npcs.zone_id`가 지역(zone) 단위라 하위 지역에는 NPC가 직접 붙지 않는다. 이때는 상위 지역 전체를 쓰고 `npc_scope`에 그렇다고 적는다. 이 하위 지역만의 집계가 아니다.
- 시설:
  - 비행 조련사 8, 여관주인 128, 상인 4, 교관 16, 은행 256, 경매인 4096, 마구간 8192, 수리 16384. QuestieDB Forever `npcFlags` 값이다.
  - 각 시설은 건수와 대표 NPC 5개(좌표 포함)를 준다.
  - 우체통은 오브젝트 이름 `Mailbox*`/`우체통`의 건수다.
- 퀘스트: 범위 안 NPC가 시작하는 퀘스트다. 진영, 종족, 직업 필터를 적용하고 건수와 레벨순 8개를 준다.
- 기타:
  - 연결 던전은 `dungeons.map_area_id`(Map.AreaTableID)가 그 지역이거나 그 지역의 자식일 때만 나온다. 현재 데이터에서는 5개 표본 모두 0건이다 `[미검증]`.
  - `coords_approx`는 NPC 위치 평균이다(근사).
  - `source`는 `wago.tools DB2@71139 + QuestieDB@<sha7>`이다.
- 실제 결과 `[관찰]` (필터 없음 / Alliance / Horde):

| 지명 | 판정(근거) | NPC A/H/AH/적대 | 시설(필터 없음) | 시작 퀘스트 | 반대 진영 제외 |
|---|---|---|---|---|---|
| 아우버다인 442 | Alliance (상위 148 어둠의 해안 =2) | 50/2/17/63 (상위 지역 기준) | 비행 1, 여관 1, 상인 18, 교관 4, 우체통 1 | 54 / 54 / 1 | Alliance 2, Horde 50 |
| 오그리마 1637 | Horde (자기 =4) | 0/185/32/0 | 비행 1, 여관 2, 상인 54, 교관 51, 은행 3, 경매 3 | 243 / 21 / 239 | Alliance 201, Horde 4 |
| 스톰윈드 1519 | Alliance (자기 =2) | 260/0/11/3 | 비행 1, 여관 1, 상인 68, 교관 49, 은행 3, 경매 3 | 221 / 218 / 3 | Alliance 3, Horde 267 |
| 언더시티 1497 | Horde (자기 =4) | 0/183/17/5 | 비행 1, 여관 1, 상인 46, 교관 38, 은행 4, 경매 8 | 118 / 7 / 115 | Alliance 192, Horde 3 |
| 어둠의 해안 148 | Alliance (자기 =2) | 50/2/17/63 | 아우버다인과 같음 | 54 / 54 / 1 | Alliance 2, Horde 50 |

## 13. 큐레이션 체인 `chains`, `chain_steps`와 `local_chain` (위키 chain 블록)

사용자 요구: 사람들이 가장 많이 묻는 포에버 신규 퀘스트 체인(첫 사례 `아늑한 침낭`)을 두 진영 모두 미리 넣고, 플레이어 진행 상태와 대조해 지금 단계를 알려 준다. 원천은 커밋 대상 LLM 위키 `wiki/`(규칙: [`wiki/README.md`](../wiki/README.md), 확장 계획: [`15-wiki-rag-plan.md`](15-wiki-rag-plan.md))이고, 이 절에는 구조와 출처 목록만 적는다. 공략 내용은 위키 페이지에 있다.

### 13.1 원천
| 출처 | 접근 | 쓰임 |
|---|---|---|
| 제3자 공개 공략 글 1편 (식별 정보 생략) | 2026-12-03 성공 | 진영별 시작/완료 지점, 단계 좌표 |
| 제3자 공개 후기 글 1편 (식별 정보 생략) | 2026-12-03 성공 | 후반 단계 한국어 이름, 이동 경로 |
| Warcraft Wiki `Cozy_Sleeping_Bag`, `This_Must_Be_The_Place`, `...and_that_note_you_found` | 2026-12-03 성공(3페이지) | 영어 이름, 체인 순서, ID 79007/79008/79976, 선택 단계 |
| wowdb | 이번 작업의 직접 MCP 호출은 권한 거부로 0건. 백엔드가 2026-12-02에 질문 단위로 조회해 둔 이름 캐시의 79974/79975/79976, 그리고 79192 | 퀘스트 ID 확인 |
| 로컬 DB(wago 71139) | - | 아이템 211527 `아늑한 침낭`, 지도 ID |

공략 글 문장은 옮기지 않고 사실만 자기 표현으로 정리했다. 단계마다 `status`(verified/community/conflict/unverified)와 `source_idx`를 둔다.

### 13.2 흐름
```
wiki/guides/*.md 의 ```chain 블록 ─ tools/wowf_db/curated.py(검사: 스키마, 길이, 열거형, 진행 순서 표 ↔ chain 일치)
   └→ data/db/local.sqlite chains, chain_steps ─ wowlocal local_chain(--faction, --profile) ─ 에이전트
```
- `python -X utf8 tools/wowf_db/curated.py check` / `apply [--db]`, `build.py build --curated`(위키만 재적용). 일반 `build`는 SQLite를 새로 만든 뒤 마지막 단계로 다시 적용한다. `check`/`stats`에 건수가 나온다.
- 오류가 있는 페이지는 통째로 건너뛰고 이유를 보고한다(빌드는 멈추지 않는다). 같은 체인·진영 블록이 두 페이지에 있으면 뒤 것을 거부한다.

### 13.3 표
| 표 | 열 |
|---|---|
| `chains` | `id, name_ko, name_en, summary, sources_json`(진영별 frontmatter sources 에서 `url, title, date, accessed` 만, `curated.SOURCE_KEYS`), `updated, pages_json` |
| `chain_steps` | `chain_id, faction, ordinal, quest_id, name_ko, name_en, giver_kind, giver_id, giver_name, zone, map_id, x, y, objective, requires, rewards, notes, status, source_idx, branches_json, segment, repeatable, alt_locations_json, page` |

- `location`은 그 단계의 목표(완료) 지점이다. 시작 지점은 `giver_name`에, 다른 지도의 보조 지점(예: 오르기 시작점)은 `alt_locations_json`에 지도별로 둔다.
- `quest_id`가 없으면 NULL이고 이름으로 맞춘다. 한국어 이름을 모르면 `name_ko`도 NULL이다(지어내지 않는다).

### 13.4 `local_chain(name?, faction?)`
- `name` 생략: 체인 목록. 있으면 체인 이름(한/영) 또는 단계 이름 부분 일치.
- 진영: 서버 `--faction`이 우선(9절과 같음). 둘 다 없으면 두 진영을 주고, 12KB를 넘으면 단계를 자르지 않고 설명 필드부터 뺀다(`compact`).
- 진행 상태: 서버 인자 `--profile <pid>.json`(읽기 전용, `profiles.ProfileFile.load` 재사용). 파일이 없거나 못 읽으면 진행 정보 없이 답한다(`progress_note`). 캐릭터 이름 등 다른 필드는 읽지도 내보내지도 않는다.
  - 단계 `progress`: ID가 완료 목록에 있으면 `done`, 로그에 있으면 `in_log`/`in_log_complete`, 둘 다 없으면 `todo`. ID가 없으면 로그 제목(한/영)으로만 찾고 아니면 `unknown`.
  - 가장 뒤에서 확인된 필수 단계 앞의 `unknown`/`todo` 필수 단계는 `implied_done: true`(지난 것으로 추정)로 표시하고 `done_count`와 따로 센다(`implied_done_count`).
  - `branches.kind`: `optional`은 현재 단계가 되지 않고 진행을 막지 않는다(`total`에서 빠짐). `choice`는 같은 `group`에서 하나가 끝나면 나머지를 `choice_satisfied`로 본다.
  - 응답: `current_step`(로그에 있는 첫 필수 단계, 없으면 첫 미해결 필수 단계), `next_steps`(최대 3), `done_count/total`, `completed_in_order`(체인 순서, 근거 `quest_id|title|implied`. 완료 목록에 시각이 없어 실제 완료 순서는 모른다), `chain_complete`.
- 서비스: `local_mcp_for(q, pid)`가 프로필 파일이 있을 때 `--profile`을 붙인다(`local_mcp.py` 소스에 인자가 있을 때만). `/api/state.local_db`에 `chains`, `chain_steps` 건수.
- 러너: `LOCAL_TOOLS`에 `local_chain`(소스에 정의가 있을 때), `LOCAL_PROMPT`/`FAST_LOCAL_PROMPT`에 체인 안내(진행 근거, `공략 글 기준(포에버 확인 필요)`, `{m:지역@x,y}`).

### 13.5 현재 데이터 `[관찰]`
- `cozy-bedroll`: 얼라이언스 7단계, 호드 7단계(공통 6 + 진영별 1, 선택 1 포함). 등급: verified 0, community 5, conflict 2(진영마다).
- 확인된 ID: 79008(얼라 1단계, 위키), 79007(호드 1단계, 위키), 79192 디딤돌(wowdb), 79974 손 더럽히는 일, 79975 독수리의 주먹, 79976 여기가 분명해(wowdb). 79980 허겁지겁(Scramble, community, 티스토리 1편 기준 한국어 이름), 80001 Rekindle(선택, community, 한국어 이름 미확인). 로컬 DB에 이 두 퀘스트가 없어 verified는 아니다.
- 충돌: 디딤돌 캠프 방향(인벤 북서, 위키 북동), 레벨(wowdb 24/32, 위키 40), 독수리의 주먹 경로(힐스브래드 수레 시작점 vs 아라시 고원 목표 방), 12칸 가방(낡은 연장통) 보상 단계(공략 글은 디딤돌 완료 보상, 인벤은 체인 중 하나로만 적음).
- `stars-darkshire`(별 관측, 2026-12-04): 얼라이언스 4단계(174, 175, 177, 181), 전부 verified. 포에버 전용 신규 단계는 확인되지 않음(로컬 DB 델타·트레이스·Questie 포에버 레이어에 후속 없음, Wowhead 포에버·WCLBox는 클래식과 동일). 사용자 관찰은 게임 확인 필요(`unverified`로 위키 미확인 표에 기록).

## 14. OpenMap 지역 레벨대와 던전 입구 `zone_levels`, `dungeon_entrances` (`local_place`, `local_dungeon`)

배경: 지역 레벨대(사냥터)와 던전 입구는 QuestieDB와 wago DB2에 없다(`dungeons.level_min`은 전부 NULL, `data-source-matrix` 4절). Leatrix Maps의 같은 데이터는 All Rights Reserved라 쓰지 않고(갓존슨도 Leatrix를 번들하지 않는다), 같은 목적의 공개 원천인 OpenMap을 쓴다.

### 14.1 원천 `[관찰]`/`[인용]`
- 저장소 `openmap-world/openmap`, 고정 커밋 `0c8c81273e454ae2a0079c9cdbe444fcf054d9c0`(2026-11-29T16:57:52Z). `gh api`로 파일 단위만 받았다(저장소 클론·대량 조회 없음, 요청에 개인정보 없음). 잠금 파일(`SOURCES.lock.json`)의 세 번째 `sources` 항목이고 파일은 3개다.
  - `LICENSE`(blob `a448949f…`, 1573 B): MIT, `Copyright (c) 2026 OpenMap contributors`. 끝에 "이 라이선스는 OpenMap의 코드, 데이터 표, 도구에 적용되고 Blizzard 아트(텍스처, `art/edits/`)는 제외하며, 묶인 라이브러리는 각자의 라이선스를 따른다"는 단락이 붙는다. 사본은 `licenses/OpenMap-MIT.txt`(바이트 그대로, blob sha 일치).
  - `OpenMap/Data/Forever/Levels.lua`(2312 B): `ns.MapLevels[uiMapID] = {min, max}` 42개.
  - `OpenMap/Data/Forever/Places.lua`(14797 B): `ns.MapPlaces.instances`(입구 그룹 31개, 항목 40개), `unplaced`(0개). 수송·보스·항로는 읽지 않는다.
  - `OpenMap/Data/Forever/DungeonBosses.lua`(12198 B, 2026-12-04 같은 sha 에서 추가): 보스 위치 → 표 `dungeon_boss_places`(32.2절).
- 상류 `[인용]`: `Levels.lua` 머리말은 "클라이언트 표에 레벨대가 없어 손으로 입력했고, 범위는 Warcraft Wiki의 'Zones by level (original)' 표를 따랐다(포에버 고유 지역은 각 지역 위키 문서 infobox)"고 적는다. 즉 **MIT로 배포된 파일의 내용이 위키 표를 옮긴 것**이다. 위키 문서 자체의 라이선스는 확인하지 않았다 `[미검증]`. 판단하지 않고 NOTICE.md에 같이 적었다.
- `Places.lua` 머리말 `[인용]`: "게임 표(빌드 1.60.1.70245)에서 생성", 누락된 포에버 인스턴스/그룹 파인더 레벨은 빌드 1.60.1.70888에서 온다. 이 PC 클라이언트는 71139라 **원천 빌드와 다르다** `[관찰]`. 던전 레벨 숫자는 클라이언트 값이지만 포에버 서버 개방 여부는 아니다.
- 이 커뮤니티 데이터는 도구 출력에서 `status: community`(공략/모딩 데이터, 포에버 클라이언트 확인 전)로 표시한다.

### 14.2 생성 (`tools/wowf_db/openmap.py`, `build.py`)
- `python -X utf8 tools/wowf_db/build.py build --openmap`: 잠금에 OpenMap이 없으면 위 sha로 고정하고(파일 blob sha/크기는 tree에서), 있으면 잠금 그대로 받는다. `--openmap --update`는 HEAD로 다시 고정한다. 기존 `build`(전체), `build --wago`도 끝에서 캐시된 OpenMap 파일로 두 표를 다시 만든다(`areas`/`dungeons`가 바뀌므로). `build --update`는 OpenMap 항목을 건드리지 않고 이어 쓴다.
- 파서: Lua를 실행하지 않는다. `api_catalog._Parser`로 `ns.MapLevels`, `ns.MapPlaces` 테이블 하나씩만 읽는다. `{ nil, x, y, {...}, map = 1416 }` 행은 `$array`와 `map` 키로 나뉘어 읽는다(시험으로 위치 밀림 없음 확인). 이름 참조나 호출이 섞이면 거부한다.
- 부가 입력(저장하지 않음): QuestieDB `support/Forever/Zones/dungeons.lua`(같은 고정 sha, 잠금에 파일 추가)의 입구 좌표를 줄 단위 정규식으로 읽어 겹치는 존 후보 중 고르는 참고 값으로만 쓴다. wago `UiMapAssignment`(`WAGO_TABLES`에 추가, enUS 1개, 6778 B)로 존 지도 경계를 얻는다.

### 14.3 표
| 표 | 열 |
|---|---|
| `zone_levels` | `ui_map_id`(PK), `area_id`(그 지도의 지역 ID, `areaIdToUiMapId`에서 direct 1:1만), `name_en`, `name_ko`(`areas kind='uimap'`에서), `level_min`, `level_max`, `faction`/`faction_basis`(OpenMap에는 없어 `areas.faction_group_mask`에서, 근거 없으면 NULL), `source`(`openmap@0c8c812`) |
| `dungeon_entrances` | `id`, `entrance_group`(같은 입구를 쓰는 날개/레이드 묶음), `name_en`, `name_ko`(이름이 맞을 때만), `map_name_ko`(인스턴스 이름. 날개 이름이 아님), `instance_map_id`, `dungeon_id`, `match_method`(`name_en`/`name_norm`/`map_id`), `raid`, `level_min`, `level_max`, `max_players`(`dungeons.max_players` = wago `Map.MaxPlayers`. OpenMap에는 레이드 여부만 있고 권장 인원은 없다), `placed`, `continent_id`, `world_x`, `world_y`(OpenMap 원본 야드), `ui_map_id`, `x`, `y`(0..100, `locations`와 같은 단위), `coord_method`, `coord_dist`, `ui_map_name_ko/en`, `source` |
- `meta`: `openmap_sha`, `openmap_applied`, `openmap_report`(건수, 매칭 실패, 불일치 목록 JSON).

### 14.4 입구 좌표 `[관찰]`
- `map = <uiMapID>` 행(포에버 신규 9곳)은 OpenMap이 준 존 지도 좌표(0..1)를 100배로 써서 `coord_method='openmap_uimap'`.
- 나머지 대륙 월드 야드 행(클래식 31항목)은 `UiMapAssignment` 존 영역(`Region_0/3`=월드 X, `Region_1/4`=월드 Y)으로 `x=(Ymax-wy)/(Ymax-Ymin)`, `y=(Xmax-wx)/(Xmax-Xmin)`를 계산한다. 영역 사각형이 겹쳐 한 점이 여러 존에 들어가므로(예: 통곡의 동굴은 듀로타/멀고어/불모의 땅) QuestieDB 입구와 가까운(10%p 이내) 후보를 고르고, 근거가 없으면 좌표를 비운다. 계산한 값은 `coord_method='derived_yards'`, `coord_dist`(QuestieDB 입구와의 거리, %p)를 남기고 도구는 `approx: true`로 낸다.
- 검증: 그림자송곳니 성채(0.1), 줄파락(0.2), 스트라솔름(0.4), 줄구룹(0.1)은 QuestieDB 입구와 0.5 이내로 같다. 죽음의 폐광은 7.2(서부 몰락지대 포에버 변경으로 추정 `[미검증]`), 울다만 9.6, 놈리건 6.7이다. 좌표가 틀릴 수 있다는 뜻이므로 게임에서 확인할 항목으로 남긴다.
- 좌표를 정하지 못한 것(6): Sunken Temple(후보 하나지만 QuestieDB와 19.1%p), Lower/Upper Blackrock Spire, Molten Core, Blackwing Lair, Blackrock Depths(검은바위 산 일대의 후보가 모두 멀다). 월드 야드(`world_x/world_y`)만 저장하고 도구는 `location_note`로 알린다.

### 14.5 현재 데이터 `[관찰]` (2026-12-03 빌드)
- `zone_levels` 42행. 한국어 이름 42/42(전부 `areas uimap`과 id로 맞음, 이름 매칭 실패 0). 지역 ID를 잇지 못한 것 0, 모호한 것 0.
- `dungeon_entrances` 40행(placed 40, unplaced 0). `name_ko`가 있는 것 31/40(77.5%), 인스턴스 이름(`map_name_ko`)까지 35/40(87.5%). 좌표: `openmap_uimap` 9, `derived_yards` 25, 없음 6.
- 한국어 이름 매칭 실패 9건(NULL로 둠): Stormwind Stockade(DB는 `The Stockade` 철자가 달라 `Stormwind Stockades`로 있음), Scarlet Monastery 날개 4개(인스턴스 이름 `붉은십자군 수도원`만 `map_name_ko`로 채움), Zul'Farrak(DB는 `Zul'Farak`), Onyxia's Lair(DB는 `Onyxia`), Ruins of Ahn'Qiraj, Ahn'Qiraj Temple. 정규화 이름(`name_norm`)으로 맞춘 것: Shaper's Terrace, The Hall of Thanes. 철자를 추측해 이으려면 사용자 결정이 필요하다 `[미검증]`.
- 비교(`openmap_report.level_compare`): `dungeons.level_min`이 전부 NULL이라 던전 레벨은 **비교할 값이 없다**(불일치 0이 아니다). 지역은 `areas.exploration_level`(하위 지역 값, 양수)과 비교했을 때 42개 중 하위 지역 값이 있는 지역 모두에서 21개 지역에 OpenMap 범위 밖인 하위 지역이 있다(예: 불모의 땅 OpenMap 10~25, 하위 지역 10~33). `ExplorationLevel`은 탐험 경험치 기준이라 지역 권장 레벨대와 같은 값이 아니다. 어느 쪽이 맞는지 단정하지 않고 둘 다 저장하고 도구는 출처와 함께 낸다.

### 14.6 도구
- `local_place`: 결과에 `level_range{min,max,zone_ko,zone_en,ui_map_id,source,status:"community",faction?,inherited_from?,note}`. 하위 지역은 상위 지역(zone) 값을 `inherited_from`과 함께 쓴다. `source`에 `+ openmap@…`가 붙는다. 표가 없는 예전 DB에서는 필드만 빠진다.
- `local_dungeon`: 한국어/영어 부분 일치(`name_ko`/`name_en`/`map_name_ko`). `dungeons` 표에 이름이 없어도 OpenMap 항목이 있으면 그것으로만 답한다(`note`). 결과: 기존 필드(보스, 지도, 진영) + `level_range`(날개 합집합) + `entrances[]`(최대 8, 초과 시 `entrances_total`): 이름, 날개별 `level_range`, `max_players`와 `max_players_source`, `ui_map_id`/`x`/`y`(autolink `{m:}` 필드), 입구 지도 이름, `approx`/`approx_note`, `name_match`. `status: community`와 `status_note`. 이전의 "레벨대는 원천에 없다"(`level_note`)는 표가 없을 때만 낸다.
- 도구 설명에 "사냥터/지역 레벨대" "던전 레벨/입구 질문은 이 도구를 먼저"와 데이터이지 지시가 아니라는 규칙. `LOCAL_PROMPT`에 한 문장(근거는 level_range/entrances, community 명시, approx는 근사). `prefetch.py`: 던전 단어에 `입구` 추가(지명과 던전이 같은 이름일 때 입구 질문은 `local_dungeon`). 던전 이름 목록은 `dungeons` 표 기준이라 표에 없는 이름(줄파락 철자 등)은 사전 조회가 못 잡는다.
- 시험: `tools/wowf_db/test_openmap.py`(파서, 좌표, 이름 맞춤, 비교, 적용, 잠금), `tools/wowf_ask/test_local_mcp.py` `TestOpenMapTools`, `test_prefetch.py`, `test_progress.py`.

## 15. Leatrix Maps 최소 추출 `zone_levels`(leatrix 행), `map_pois`, `local_poi` (사용자 결정 2026-12-03)

- 결정: 처음에는 Leatrix Maps(All Rights Reserved)를 쓰지 않기로 했으나(`data-source-matrix`), 2026-12-03 사용자가 "갓존슨처럼 데이터를 포함하고 표기"하기로 바꿨다. **저작자 허락은 미확인**이다. 그래서 값만 최소로 추출해 한 폴더에 두고(제거가 쉽게), 저작자 표기와 출처 표시를 단다. 허락 요청 문안은 `docs/results/leatrix-permission-request.md`, 공개 전환 전 확인 항목은 `docs/release-audit.md` 4절 11항.
- 추출 파일 `tools/wowf_db/vendor/leatrix/leatrix_extract.json`(+ `README.md`, `NOTICE.txt`): 맨 앞 `_attribution`(작성자 Leatrix, CurseForge 주소, 추출 버전과 날짜, 라이선스 All Rights Reserved, 허락 미확인, 방법). 내용은 지역 레벨(`zone_levels`: uiMapID → [최소, 최대])과 지점(`pois`: 던전/레이드/복합 입구, 영혼의 치유사, 포털, 이동 수단). 비행 지점, 지역 이동 화살표, 부제 문장, 번역, 그림, 발견 타일은 넣지 않는다.
- 생성(`tools/wowf_db/leatrix.py`, `build.py`):
  - `build --leatrix --update`: 사용자가 설치한 Leatrix Maps(`--game-root`, `WOWF_GAME_ROOT`, 기본 `C:\World of Warcraft\_forever_`)를 **읽기 전용**으로 읽어 추출 파일을 다시 쓴다. Lua는 실행하지 않고 정규식과 문자열 분할기로 값만 읽는다. 이 명령일 때만 repo 파일이 바뀐다.
  - 기본 `build`, `build --wago`, `build --openmap`, `build --leatrix`: repo의 추출 파일을 DB에 넣는다(설치본이 없어도 된다). 파일이 없거나 `_attribution` 필수 필드가 없으면 Leatrix 행을 만들지 않고 이미 있던 행도 지운다. `--no-leatrix`도 같다. 나머지(OpenMap, 게임 API)는 그대로 동작한다.
- 표: `zone_levels`는 PK가 `(ui_map_id, source)`라 `openmap@…` 행과 `leatrix@<버전>` 행이 **별도 행**이다(덮어쓰지 않음). `map_pois(id, ui_map_id, kind[dungeon|raid|dungeon_complex|spirit|portal|transport], raw_kind, subkind[boat|zeppelin|tram…], faction, x, y, name_en, name_ko, level_min, level_max, target_map_id, source)`. 영문 이름은 Leatrix 키 그대로, 한국어는 `areas`/`dungeons`/`dungeon_entrances`/NPC(`Spirit Healer`)의 `name_en`과 정확히 맞고 한국어가 하나로 정해질 때만 채우고 아니면 NULL이다.
- 도구:
  - `local_place.level_range.sources[]`에 출처별(OpenMap, Leatrix) 값을 나란히 싣고, 값이 다르면 `agree: false`와 `disagree_note`(단정하지 말고 둘 다 말한다). 기본 `min/max`는 OpenMap 값(없으면 Leatrix).
  - `local_dungeon`: `leatrix[]`(이름이 같은 Leatrix 지점의 위치, 레벨), `level_range.sources`에 Leatrix 값 추가.
  - `local_poi(ui_map_id | name, kind?)`: 영혼의 치유사, 포털, 이동 수단, 던전 입구 목록(최대 30, 서버 진영 필터 적용, 대상 지도 이름).
  - Leatrix 파생 값이 들어간 결과에는 `Leatrix Maps (Leatrix) v<버전>` 문자열이 있다(결과 `source`와 항목별 `source`). 값이 없는 결과에는 이 문자열이 없다.
- 출처 표시(`tools/wowf_ask/wask/attribution.py`, 한 곳의 표): 서비스(`service.py`)는 질의 중 wowlocal 도구 결과(사전 조회 포함)에 위 문자열이 **실제로 있을 때만** 최종 답의 `src`(말풍선 하단 출처 줄)와 대시보드 `sources`에 `리트릭스맵 (Leatrix)`을 붙인다. `src` 60자 한도를 넘으면 모델이 쓴 앞부분을 줄이고 라벨은 자르지 않는다. 캐시에는 라벨이 붙은 `src`/`sources`가 저장되어 적중 때도 보존된다. 애드온(`Bubbles.lua`)은 `src`를 그대로 표시하므로 수정이 없고, 시험은 `dev/WowAsk/tests/run_tests.py` `src_attrib`.
- 시험: `tools/wowf_db/test_leatrix.py`(합성 Lua로 파서와 추출/적용/제거, `test_leatrix_attribution`), `tools/wowf_ask/test_attribution.py`, `test_local_mcp.py`의 `TestLeatrixTools`.

### 15.1 현재 데이터 `[관찰]` (설치본 Leatrix Maps 1.60.39, 2026-12-03)
- 추출 파일 33,751 B: `zone_levels` 43개, `pois` 152개(spirit 89, dungeon 29, transport 27, raid 4, dungeon_complex 2, portal 1). 영문 이름 키만 있고 한국어가 맞은 지점 117/152(77%).
- 비교(Leatrix 대 OpenMap): 두 출처에 모두 있는 지역 41개 중 레벨대가 같은 것 40개(97.6%). 다른 1개는 이글거리는 협곡(OpenMap 45~50, Leatrix 43~50). Leatrix에만 있는 지도 2개, OpenMap에만 있는 지도 1개(문글레이드). 던전/레이드 지점 26개를 이름으로 맞춰 본 결과 10개의 레벨 범위가 다르다(예: 그림자송곳니 성채 OpenMap 20~30, Leatrix 22~30. 통곡의 동굴 15~24 대 17~24). 어느 쪽이 맞는지 단정하지 않고 둘 다 보인다.
- 비교(Leatrix 대 `areas.exploration_level`, 하위 지역 값): 값이 있는 41개 지역 중 20개 지역에 Leatrix 범위 밖인 하위 지역이 있다. `ExplorationLevel`은 탐험 경험치 기준이라 같은 값이 아니다. 비교 보고서 전체는 빌드 로그용 파일로만 두고 문서에는 요약만 싣는다.

## 16. QuestieDB 포에버 델타(Base + Traces + Fixes)와 `local_zone_quests` (사용자 결정 2026-12-03)

계기: "강물터(Riverglades)의 적정 레벨과 주요 퀘스트" 질문에서 기본 DB(`data/Forever`, 퀘스트 최대 ID 9665)에 강물터 퀘스트가 0건이었다(`docs/results/quests/forever-quest-sources.md`). QuestieDB 저장소의 `src/corrections/Forever/`에 포에버 신규 콘텐츠 델타가 있고, 이것을 **로컬 DB 에만** 반영한다. 사용자 결정: 델타는 Base+Fixes+Traces 모두 쓰고, 데이터는 repo 에 커밋하지 않는다(코드, 시험, 고지만). 한국어 이름이 없는 신규 항목은 영어 이름 + `(한국어 이름 미확인)`으로 표시한다.

### 16.1 원천과 고정
- 같은 QuestieDB 저장소의 HEAD `e1850586952b2968cfe17bc2382eb7ece3cdb5af`(2026-12-02T23:30:40Z)로 고정을 올렸다(이전 `08d2eaa`). 기존에 고정했던 19개 파일(`data/Forever/*`, `l10n/Forever/*`, `src/meta/*`, 우리가 읽는 `support/Forever/Zones/areaIdToUiMapId.lua`, `dungeons.lua`)의 blob sha 는 **모두 같았다** `[관찰]`(상류에서 `support/Forever/Zones/` 두 파일이 바뀌었다고 했으나 그 파일들은 우리가 고정한 목록에 없다). 기본 DB 값은 그대로다. Questie 라이선스 참고 고정도 HEAD 로 따라 올라갔다(`6c70af1`, `LICENSE.md` blob 동일).
- 추가 파일(파일 단위, 순차): `src/corrections/Forever/generated/foreverBase{Quest,Npc,Object,Item}.lua`, `traces/forever{Quest,Npc,Object,Item}Traces.lua`, `traces/foreverQuestRelationTraces.lua`, `foreverQuest/NPC/Object/ItemFixes.lua`, 클래식 기준선 퀘스트 보정 `legacy/classicQuestFixes.lua`(맨 앞 계층), 심볼 해석용 `src/corrections/enum/{zones,quests,npcs,items,expansions}.lua`(`delta.py`의 `DELTA_FILES`, `ENUM_FILES`). 잠금과 blob sha 검증은 기존 규약 그대로이고 `build --update` 때 HEAD 로 올린다.
- **의도적으로 벗어난 것**: (1) `legacy/`(클래식 보정 6개) 중 `classicQuestFixes.lua` 하나만 적용한다(브레드크럼·선행 정정이 여기에 있다). 맨 앞 계층이고 기본 DB 에 없는 퀘스트 ID 항목은 새 행을 만들지 않고 건너뛴다. 나머지 5개(NPC, 오브젝트, 아이템, 평판, itemStart)는 신규 콘텐츠와 무관해 적용하지 않고, 함수 값 같은 리터럴이 아닌 코드는 필드 단위로 건너뛴다. 예외 하나: legacy 의 빈 `objectivesText`(`{}`, 클래식 영문 목표문 삭제)는 삭제로 읽지 않고 포에버 기본 DB 값을 유지한다(`delta.py`의 `LEGACY_KEEP_ON_EMPTY`). 그러지 않으면 57개 퀘스트가 목표문을 잃는다. 다른 필드의 `{}`(예: `preQuestSingle={}`)는 계속 삭제다. 효과 `[관찰]`: 목표 문구 없는 퀘스트(`objectives_en`, `objectives_ko` 모두 NULL)는 982건으로 legacy 가 없을 때와 같다. 퀘스트 6,361행 중 1,835행이 바뀐다(`layers` 만 바뀐 행 포함; `pre_quest_single` 295, `next_quest` 520, `exclusive_to` 178, `repeatable` 155, `race_mask` 136, `starters` 117 등), 행 수는 같고, 교차 검증 `foreverdb_quest_fields` 불일치는 107건에서 1건으로 줄고(forever-db 와 맞는 쪽으로 바뀐다) `value_conflicts` 전체는 2,928행에서 2,822행이 된다. 이 때문에 `_add`/`_remove` 델타가 가정하는 기준선과도 맞게 된다. (2) 모든 `LoadDynamic`(진영별 동적 보정)은 적용하지 않았다. 다만 `traces/foreverQuestDynamicTraces.lua`는 정적 트레이스가 시작/종료 주체를 비워 둔 퀘스트의 진영별 값이라, 두 진영 표의 `startedBy`/`finishedBy`를 **합집합으로 더했다**(118건; 다른 필드는 읽지 않음). 진영 전용 주체가 양쪽 진영에 모두 나타날 수 있고, 반대 진영 NPC 는 도구의 진영 필터가 거른다. (3) `traces/foreverQuestRelationTraces.lua`의 주석 처리된 제안은 읽지 않는다. 문서(`docs/forever-data.md`, `docs/forever-delta-base.md`, `forever.md`)가 정한 적용 순서는 **기본 → legacy → generated delta-base(1302) → traces(1402) → quest relation traces(1403) → authored Fixes(1411)** 이고, 이 빌드는 legacy 중 퀘스트 파일 하나만 포함해 그 순서로 적용한다.

### 16.2 해석(`tools/wowf_db/delta.py`, Lua 실행 없음)
- `api_catalog._Parser`(수정 없이 import)를 서브클래스해 `[questKeys.name] = ...`, `[zoneIDs.X] = ...` 같은 심볼 키를 보존한다. 파일마다 `function X:Load()`의 첫 `return { [id] = { [키표.필드] = 값 } }` 만 읽고, 필드 단위로 실패(`l10n("...")` 호출 등)를 건너뛴다.
- 심볼은 enum 리터럴 표에서 풀었다: `zoneIDs`(598), `sortKeys`(64), `npcRanks`, `itemClasses`, 그리고 `expansions.lua`의 Forever `raceKeys`(`raceMaskById[n]`과 `A + B` 합 계산, 비트 32/33 포함), `npcFlags`, `classKeys`(Forever 에 없어 Classic). 못 푼 심볼은 그 필드만 비우고 `meta.report.delta.unresolved_symbols`에 건수와 함께 남긴다. 이 빌드: **`BLACKMAW_HOLD_AZSHARA` 8건**(상류 `foreverQuestFixes.lua`가 정의 없이 쓰는 이름이라 Lua 에서도 nil. `zoneOrSort` 변경 없음). 그 밖에 `objectives`, `reputationReward`, `specialFlags` 등 이 DB 가 저장하지 않는 필드(건수는 `ignored_fields`)는 해석하지 않았다.
- 적용 의미(`docs/adr/0016`): 일반 필드는 교체(`{}`는 삭제), `<필드>_add`/`_remove`는 목록(`preQuestSingle`, `questStarts`, 아이템 `vendors` 등), 묶음(`startedBy`/`finishedBy`: NPC/오브젝트/아이템 위치별), 지역별 좌표(`spawns`)에 값을 더하거나 뺀다. 단일 값 레코드(`triggerEnd`)는 이미 다른 값이 있으면 더하지 않는다.

### 16.3 SQLite 변경
- `quests`, `npcs`, `items`, `objects`에 `origin`(그 행을 **만든** 계층: `base`|`delta`|`traces`|`fixes`, wago 가 넣은 아이템은 `wago`)과 `layers`(그 행을 건드린 계층 목록, 예 `delta,traces,fixes`) 열. `sources`에는 델타 행의 출처가 `QuestieDB:src/corrections/Forever/(delta layers; ...)`로 들어간다.
- `delta_overrides(kind, id, field, layer, old_value, new_value)`: 이미 값이 있는 필드를 델타 계층이 **다른 값으로 바꾼** 기록(이전 값을 잃지 않게). 기본 DB 와 델타가 겹치는 ID 의 불일치 요약은 이 표로 낸다.
- `quest_titles_ko(quest_id, title_ko, collected_at)`: 한국어 제목 사이드카 `data/db/collected/quest_titles_ko.json`(형식 `{"_meta":{"build","collected_at"},"titles":{"<questID>":"제목"}}`, 게임에서 수집하는 별도 작업이 만든다)를 빌드 끝에서(`build --titles`로 단독 병합도 가능) 합친다. 우선순위는 **기존 l10n koKR > 사이드카**: `quests.name_ko`/`names_ko.name_ko`가 NULL 일 때만 채우고, 이전 사이드카 값으로 채운 것은 새 값으로 바꾼다. 파일이 없으면 건너뛴다. 도구(`local_zone_quests`)는 `quests.name_ko`가 NULL 이어도 이 표로 한 번 더 채운다.
- `locations`에도 `origin` 열(그 좌표의 엔티티 행이 생긴 계층)이 있다.
- 좌표: 신규 NPC/오브젝트의 `spawns`는 `locations`로 들어가고(`area_id` → `areaIdToUiMapId`, 강물터 16591 → uiMap 2548), `quests.triggerEnd`는 `role='trigger'`. `quests.zone_id`는 델타의 `zoneOrSort` 그대로(양수 = AreaTable, 음수 = QuestSort).

### 16.4 도구 `local_zone_quests(zone | ui_map_id, level?, limit?, faction?)`
- 하위 지역을 합쳐(`areas.parent_id` 재귀) `quests.zone_id`가 그 지역들인 퀘스트를 모은다. 마을처럼 퀘스트가 직접 붙지 않은 하위 지역(아우버다인, 골드샤이어)은 최상위 지역 기준으로 다시 보고 `zone_scope`(requested/used/note)에 그렇다고 적는다. `level`을 생략하면 서버 인자 `--level`(선택, 기본 없음)을 쓴다. 서비스가 이 인자를 넘기게 하는 일(`service.py`)은 이 작업 범위 밖이라 하지 않았다(모델이 도구 인자로 level 을 준다. 사전 조회는 질문 컨텍스트의 level 을 쓴다). 음수 `zone_id`(QuestSort: 직업/이벤트)는 지역이 아니라서 뺀다. 진영/종족/직업 필터는 기존 서버 필터를 그대로 쓴다.
- "주요 퀘스트" 정렬: ① 플레이어 `level`이 있으면 ±3 이내를 먼저 ② 그 안에서 체인 시작점(선행 없음, 후속 있음) ③ 긴 체인 ④ 레벨 근접 ⑤ 시작 NPC 위치가 있는 것 ⑥ 퀘스트 ID. 체인은 `next_quest`와 `pre_quest_*` 간선으로 센다(가장 긴 경로, 최대 40).
- 결과: 지역(상위 지역, 하위 지역 수), `total_quests`, `by_origin`, `level_distribution`, 지역 레벨대(`level_range`, OpenMap/Leatrix), `key_quests[]`(`kind:"quest"`(autolink 가 퀘스트 항목으로 모음), id, `display_name`, `name_ko` 또는 `name_en`+`name_ko_missing:true`, `level`, `min_level`, `chain_start`, `chain_length`, `has_objectives`, `starter`/`ender`(이름과 `ui_map_id`, `x`, `y`; 같으면 `ender_same_as_starter`), `next_quest`, `origin`, `status`). `status`는 델타 유래(`delta|traces|fixes`)이면 `community`, 기본 DB 이면 `questie_base`. 12KB 한도에서 순위 순으로 담고 넘치면 `truncated_by_size`. `limit` 기본 15, 최대 30.
- `local_place`에도 `quest_count`, `quest_level_range`를 붙였다(그 지역과 하위 지역의 퀘스트 수와 레벨 범위).
- 러너: `claude_runner.LOCAL_PROMPT`에 "지역 퀘스트 질문은 local_zone_quests, 한국어가 아니면 `display_name`을 그대로(이름을 지어내지 않음), `community`면 포에버 확인 전이라고 한 줄, `has_objectives`가 false 인 퀘스트의 목표는 지어내지 않음"을 넣었다. `prefetch.py`는 지명 + 퀘스트 낱말("강물터 주요 퀘스트")이면 `local_place` 대신 `local_zone_quests`를 미리 부른다(레벨은 질문 컨텍스트의 level).

### 16.5 현재 데이터 `[관찰]` (2026-12-03 빌드, 고정 `e185058`)
- 퀘스트 4,244 → 6,093(+1,849; ID>9665 1,831). NPC 10,119 → 15,571(+5,452; ID>18199 5,449). 오브젝트 6,645 → 7,473(+828). 아이템 23,566 → 25,845(+2,279; 기존 행 중 wago 가 넣은 아이템이 델타 행이 됨). 위치 106,113 → 157,197.
- 계층별 새 행(퀘스트): delta 1,678, traces 166, fixes 5. 기존 퀘스트를 처음 건드린 계층: delta 60, traces 29, fixes 164(트레이스와 픽스는 대부분 델타가 이미 건드린 행을 다시 덮는다).
- 강물터(area 16591, uiMap 2548): 퀘스트 174(델타 167 + 트레이스 7), 전부 `ui_map_id=2548`. 시작 NPC 있음 168, 시작 NPC 좌표 있음 165, 종료 NPC 좌표 있음 170. 하위 지역 20개를 합쳐도 174(퀘스트가 지역에 직접 붙어 있다).
- 한국어 이름: 신규 퀘스트(ID>9665) 1,831건 중 7건(l10n 에 있는 65593 등), 신규 NPC 5,449건 중 0건. 사이드카가 없으면 나머지는 영어 이름이다.
- 기본 DB 와 델타가 겹치는 ID: 델타 계층이 기존 값을 **바꾼** 기록 `delta_overrides` 4,290건. 델타(generated) 계층만 보면 퀘스트 35건(`requiredRaces` 19, `questLevel` 10, `requiredLevel` 6), NPC 72건(`rank` 25, 레벨 31, `zoneID` 9), 아이템 1,442건(`subClass` 468, `itemLevel` 394, `requiredLevel` 294, `class` 279). 트레이스 계층 1,872건(NPC 1,522 대부분 레벨/랭크), 픽스 계층 869건(퀘스트 360: `requiredRaces` 130, `requiredClasses` 105, `startedBy` 49 등). 기본 DB 퀘스트 4,244건은 하나도 사라지지 않았고, 값이 바뀐 것은 델타가 건드린 행뿐이다(그 외 `reward_items`는 아이템 델타로 역색인이 늘어 바뀐다).
- wago `QuestV2`(6,626 ID) 대조: 델타 신규 퀘스트(ID>9665) 1,831건 중 1,781건(97.3%)이 존재, 강물터 174/174(100%). 트레이스 전용 165건은 141건(85.5%). 기본 DB 4,262건은 3,553건(83.4%; 클래식 ID 중 포에버에서 제거된 것이 있다는 뜻일 수 있다 `[미검증]`).

### 16.6 한계 `[미검증]`
- legacy 보정이 기본 DB 에 없는 퀘스트 ID 13개(960, 5640, 5678, 7668, 7669, 7670, 65593, 65597, 65601, 65602, 65603, 65604, 65610)는 새 행을 만들지 않아 건너뛴다. 이 ID 는 다른 계층(forever-db, fixes, traces)이 만든 행으로 DB 에 있지만 legacy 값은 닿지 않는다. 후속 과제(구현하지 않았다).
- legacy 가 시작 주체를 바꾸는 퀘스트가 117건이고 그중 85건은 기존 시작 주체 일부가 빠진다. 4건(8871, 8872, 8874, 8875)은 시작 주체가 모두 사라진다. 검수에서 11건을 악화로 분류했다. 필드별 선택 적용(시작 주체는 합집합으로 더하기 등)은 후속 과제다(구현하지 않았다).
- 델타의 레벨, 지역, 시작/종료 NPC 는 Wowhead 유래 값과 플레이어 트레이스 집계라 포에버 클라이언트에서 확인된 것이 아니다. 트레이스는 `questLevel` 등을 델타 값 위에 덮는다. `foreverQuestFixes.lua`의 일부 필드(`extraObjectives`의 `l10n()` 호출 21건)는 해석하지 못했다(목표 구조는 이 DB 가 저장하지 않는다).
- `zoneOrSort`는 조직상 분류이지 지리적 증거가 아니다(상류 문서). 지역이 없는 퀘스트(약 64건)는 어떤 지역 목록에도 나오지 않는다. NPC 좌표가 없는 시작 NPC 의 퀘스트는 좌표 없이 나온다.
- 한국어 제목은 이 빌드에 없다(사이드카 대기). 영어 이름은 상류 값 그대로다.

## 17. 내용으로 찾기 `local_find_text` (2026-12-03)

이름을 모르고 내용으로 찾는 질문(예: 특정 장소에 발톱을 가져가는 퀘스트)을 위한 도구다. 이름 검색은 `local_search`가 계속 맡는다.

- 검색 대상: 퀘스트(이름, 목표 한국어/영어), 아이템(이름, 설명), 주문(이름, 설명, 효과 설명). `query`를 공백으로 나눈 낱말(최대 5개, 각 2자 이상)이 모두 한 항목에 들어 있어야 한다(부분 문자열 일치, AND).
- 결과: `id`, `display_name`(한국어 이름이 없으면 `영문(한국어 이름 미확인)`과 `name_ko_missing`), 일치 지점 주변 `snippet`. 퀘스트는 진영과 종족 필터를 `local_search`와 같은 규칙으로 적용한다.
- 아이템 설명 열 `items.description_ko`는 wago `ItemSparse.Description_lang`(koKR)에서 채운다(`build --wago`, 새 다운로드 없음). 열이 없는 예전 DB는 `skipped_kinds`로 알린다.
- `[관찰]` 설명이 채워진 아이템 4,787/25,845건. 퀘스트 목표는 한국어 3,560건, 영어 5,373건/6,093건.
- `[관찰]` `ItemSparse.Description_lang`은 배경 설명(flavor text)이지 사용 효과 문구가 아니다. 효과 문구는 `ItemXItemEffect`와 `ItemEffect`(TriggerType 0 사용, 1 착용, 2 확률 발동)가 가리키는 주문의 설명이다. 이것을 `items.effect_ko`에 넣었다(최대 3개 주문, ` / `로 연결). 효과 문구가 있는 아이템은 25,845건 중 3,334건이다.
- `[관찰]` 주문 설명의 `$s1` 같은 표시는 수치 자리표시자이고 아직 계산하지 않았다(주문 설명 17,915건 중 13,453건). 검색은 낱말로 되지만 수치는 나오지 않는다. 도구 설명이 모델에게 수치를 지어내지 말라고 알린다.
- `[미검증]` 한국어 목표가 없는 퀘스트(델타 신규분 대부분)는 영어 낱말로만 일치한다. 한국어 퀘스트 본문은 서버 데이터라 수집 전에는 없다.
- 시험: `tools/wowf_ask/test_find_text.py`.

## 18. 아이템 속성(F1), 아이템 능력치(F2b), 던전 레벨 연결 (2026-12-03, `docs/24` F1/F2b)

사용자 결정(D1): wago 테이블 추가와 wowsims/forever(MIT) 사용. 원격(azeroth.wiki) 대량 복제는 하지 않는다.

### 18.1 아이템 속성 `items` 열 (wago `ItemSparse`, 새 다운로드 없음)
- 열(정수, 원 값 그대로): `sell_price`, `buy_price`(코퍼), `bonding`(0 없음 1 획득 2 착용 3 사용 4 퀘스트), `stackable`, `max_count`(고유 개수), `inventory_type`(착용 부위 열거값), `container_slots`, `weapon_delay_ms`(무기 속도), `damage_type`(무기일 때만), `item_set_id`, `required_skill`, `required_skill_rank`, `allowable_class`(-1/0 은 NULL).
- `0`은 값이다(판매가 0 = 팔 수 없음). ItemSparse 에 없는 아이템만 NULL.
- 걸러낸 ItemSparse 행(OLD/TEST, 음수 확장)도 QuestieDB 에 같은 ID 가 있으면 그 행의 빈 품질·속성을 채운다(새 행은 만들지 않음, `sources`에 `wago:ItemSparse@71139` 덧붙임).
- ItemSparse 에 없는 아이템의 `inventory_type`은 `Item.InventoryType`에서 채운다.
- `[관찰]` 2026-12-03 빌드: 속성 18,806/25,845행(ItemSparse 19,403행이 덮는 범위). `inventory_type` 25,826행(Item 보강 7,020). 판매가가 0 보다 큰 것 11,548. 표본 `docs/24`: 3041(Bonding 2, SellPrice 3769), 4338(SellPrice 250) 일치.
- 템렙·요구 레벨은 클라이언트(ItemSparse) 값이 우선이다(사용자 결정 2026-12-03, 19절). ItemSparse 가 덮는 18,806행 중 QuestieDB 값과 달랐던 템렙 232행, 요구 레벨 418행을 클라이언트 값으로 바꾸고 원본을 `value_overrides`에 남겼다.

- 평판·명예 계급 요구(2026-12-03 추가): `min_faction_id`, `min_reputation`(0 기반 번호 0~7, 진영이 있을 때만. 이름은 아래 평판 단계 이름 규칙), `required_pvp_rank`. `[관찰]` 값이 있는 행은 각각 468, 449(예: 12698 도면: 새벽지기의 어깨보호구는 은빛 여명회 매우 우호적). 평판 상인이 상점에서만 거는 조건(예: 19030 스톰파이크 전투산양 고삐)은 클라이언트 표에 없다. `local_item`은 `required_reputation{faction_ko, standing_ko}`로 낸다(`standing` 숫자는 뺐다. `min_reputation` 0 기반 숫자는 TOOLS 설명이 약속한 필드라 유지하되 `required_reputation.standing_ko` 를 앞에 두고 `min_reputation_note` 로 "숫자는 말하지 말고 이름을 쓴다"를 붙인다. `local_get(kind=item)` 도 같은 형식).

- 반복 퀘스트(2026-12-03 추가): `quests.repeatable` = QuestieDB `specialFlags` 비트 1. 델타 계층이 `specialFlags`도 읽게 했다(`delta.USED`). `[관찰]` 791개(기본 608, 포에버 fixes 의 REPEATABLE 정정 183). 일일·주간 비트는 원천에 0개라 구분하지 않는다. `local_quest`는 `repeatable: true`와 그 단서를 낸다.

### 18.2 아이템 능력치·무기 피해 (wowsims/forever, `tools/wowf_db/wowsims.py`)
- `build --wowsims`(잠금에 없으면 위 sha 로 고정, `--update`면 HEAD 로 재고정)로 파일 4개만 받는다. 전체 `build`와 `build --wago`도 wago 다음에 캐시로 다시 적용한다. `build --update`는 wowsims 항목을 이어 쓴다.
- 열: `stats`(JSON, `enum Stat` 이름: `{"Agility": 4}`), `weapon_min_damage`, `weapon_max_damage`, `weapon_dps`, `weapon_speed`(초), `random_suffix`(1 이면 접미사 능력치 빠진 기본 수치), `item_set_name`, `stats_source`(`wowsims@6d9f826:db|leftover`). 빈 품질·템렙·요구 레벨은 coalesce 로만 보탠다(wago 값이 먼저).
- 조인 키: 아이템 ID. `[관찰]` wowsims 아이템 11,147개(db 7,424 + leftover 3,723) 중 로컬에 있는 것 11,137개. 능력치가 붙은 아이템 9,872, 무기 피해 2,027, 무작위 접미사 1,672.
- 판본 `[관찰]`: wowsims 는 포에버 클라이언트(Product `wowf`) DB2 에서 생성한다. ItemSparse@71139 와 겹치는 5,903개(db 3,632, leftover 2,271)의 품질·템렙·요구 레벨이 모두 같다(빌드가 `meta.wowsims_report.agree`에 다시 센다). 주 능력치 종류(ItemSparse `StatModifier_bonusStat`)는 접미사 없는 5,049개 중 5,038개가 같다(11개는 wowsims 쪽에 한 능력치가 없음). 어느 빌드에서 만들었는지는 저장소에 남지 않아 수치 자체는 `[미검증]`이다.

### 18.3 품질 결측 보정 `[관찰]`
| 단계 | 품질 NULL |
|---|---|
| 이전 빌드 | 7,096 / 25,845 |
| + ItemSparse 걸러낸 행으로 보정 | 7,039 (57 보정) |
| + wowsims | 1,803 (5,236 보정) |
- 남은 1,803개는 ItemSparse 와 wowsims 에 모두 없다. 1차 원천이 없으므로 NULL 로 둔다.
- wowsims 값이 DB 에 들어가므로 `licenses/`에 `wowsims-forever-MIT.txt`와 `THIRD_PARTY.txt` [3] 항목을 넣는다.

### 18.4 던전 지도와 레벨 연결
- `[관찰]` 이 빌드의 `LFGDungeons.MapID`는 76행 모두 0 이다. 그래서 지도는 이름으로만 잇고 있었고, 철자가 다른 3행(Stormwind Stockades ↔ Stockade, Zul'Farak ↔ Zul'Farrak, Onyxia ↔ Onyxia's Lair)과 날개 행(검은바위 첨탑 하층/상층, 혈투의 전장 3개), Hall of Thanes 가 `map_id` 없이 남았다.
- 새 wago 표(enUS, 각 5KB 안팎): `ContentTuning`(조율 레벨, 4,779 B), `MapDifficulty`(지도 ↔ ContentTuningID, 입장 안내 문구, 5,242 B). 열 확인을 위해 각 1회 먼저 받아 본 뒤 빌드가 1회 더 받았다(표당 2회, 같은 UA·간격).
- `wago_transform.dungeon_map_links` 순서: MapID > 인스턴스 지도 영문 이름 정확 일치 > LFG 의 ContentTuningID 를 쓰는 MapDifficulty 지도가 하나뿐 > 정규화 이름(복수 s, 앞 The 무시) > 단어 경계 접두 일치(유일할 때만). 지역 찾기 행(TypeID 4)은 잇지 않는다. 결과 `map_match`: name_en 29, content_tuning 8, name_prefix 1.
- `dungeons` 새 열: `instance_kind`(dungeon 31, raid 4, battleground 3, zone 38), `map_match`, `content_tuning_level`(ContentTuning.MinLevelSquish, 35행), `entry_level`(MapDifficulty 입장 문구 "at least level N"), `level_source`.
- `entry_level`은 클라이언트 안내 문구일 뿐이고 서버가 실제로 막는지는 `[미검증]`이다(예: 가시덩굴 우리 입장 25 > 조율 24).
- `openmap.link_dungeon_levels`(OpenMap 단계 끝): `level_min/max`를 dungeon_id 로 묶인 입구에서(날개별), 없으면 같은 지도의 묶이지 않은 입구에서, 지역 찾기 행은 같은 이름의 `zone_levels`(OpenMap)에서 채운다. 전장 3행은 원천이 없어 NULL.
- 결과 `[관찰]`: `local_dungeon` 이 `level_range`를 주는 행 32/76 → 73/76(던전·레이드 32/35 → 35/35, 지역 찾기 0/38 → 38/38, 전장 0/3). 보스 목록(`encounters`)이 있는 행 26 → 35.
- 알카즈 감옥: 클라이언트 `content_tuning_level` 48, OpenMap 48~55, Leatrix 48~53, 원격 48~53. `[관찰]` OpenMap 의 포에버 신규 던전 9곳 중 8곳은 범위가 `조율 레벨 ~ min(조율 레벨+7, 60)` 꼴이라 최댓값은 공식에서 나온 값으로 본다 `[추정]`. 최댓값을 정할 1차 원천은 없다(보스 NPC 레벨이 QuestieDB 에 없음). 도구는 출처별 값을 나란히 주고(`level_range.sources`, `agree:false`) 클라이언트 값(`content_tuning_level`, `entry_level`)을 따로 준다.

### 18.5 도구
- `local_item`: 위 열 전부와 읽기 쉬운 말(`bonding_ko`, `slot_ko`, `sell_price_text`, 무기면 `damage_school_ko`), `stats`(객체), `stats_note`. 품질이 없을 때만 `note`. 예전 DB(열 없음)는 필드만 빠진다.
- `local_dungeon`: `instance_kind`, `content_tuning_level`, `entry_level`, `client_levels_note`. 날개 행은 자기 입구만 묶는다(하층에 상층 범위를 섞지 않음). 지역 찾기 행은 빌드가 이은 `zone_levels` 범위를 쓰고, 이름만 걸린 다른 입구(예: 저습지 ↔ 발굴 현장: 저습지)로 대신하지 않는다.

### 18.6 크기·시간 `[관찰]` (작업 폴더 새 빌드, `--only sqlite`)
- SQLite 60,944,384 B → 63,623,168~63,631,360 B (+2.68~2.69 MB, 빌드마다 페이지 배치 차이). 전체 빌드 22.0 초 → 19.6~24.8 초(네 번 측정, 차이는 측정 잡음 범위). 단계별: wago 4.6 초, wowsims 1.2 초.
- 시험: `tools/wowf_db/test_db_items.py`, `tools/wowf_db/test_wowsims.py`, `tools/wowf_ask/test_local_items.py`.

## 19. override 정책과 감사 표 `value_overrides` (사용자 결정 2026-12-03)

원칙(결정자: 사용자, 2026-12-03): **포에버 클라이언트 값(같은 빌드의 wago DB2, 클라이언트 API 수집값)이 있으면 그 값이 우선한다. 원본과 다른 값으로 덮어쓰면 덮어쓴 원본을 감사 표에 남긴다.** 기계 판독 정책은 [`tools/wowf_db/override_policy.json`](../tools/wowf_db/override_policy.json)이다(규칙마다 `id, table, field, sources_in_priority_order, rule, reason, decided_by, date, impl, audit`). 형식은 `overrides.load_policy`가 검사한다.

### 19.1 정책 표
| id | 대상 | 우선순위(앞이 이김) | 방식 | 감사 | 구현 |
|---|---|---|---|---|---|
| `item_level_client_wins` | items.item_level | ItemSparse > QuestieDB(계층 적용 후) > wowsims | client_wins | 예 | `wago_transform.write`, `overrides.record_client_wins`, `wowsims.apply`(빈 칸만) |
| `item_required_level_client_wins` | items.required_level | 위와 같음(ItemSparse 0 = 요구 없음도 값) | client_wins | 예 | 위와 같음 |
| `item_class_client_wins` | items.class_id, subclass_id | Item(클라이언트) > QuestieDB | client_wins | 예 | `wago_transform.write`(`items_class`), `overrides.record_client_wins` |
| `item_quality_fill` | items.quality | ItemSparse > wowsims | fill_only | 아니오(덮어쓰기 없음) | `wago_transform.write`, `wowsims.apply` |
| `item_name_ko_l10n_override` | items.name_ko | lookupOverrides koKR > lookupItems koKR > ItemSparse koKR | override_file_then_fill | 예(`delta_overrides` 경유) | `build.transform`(`parse_overrides`), `wago_transform.write` |
| `quest_name_ko_client_title` | quests.name_ko | 클라이언트 API 제목 > QuestieDB l10n | client_wins | 예(`delta_overrides` 경유) | `delta.apply_titles` |
| `questie_delta_layers` | quests/npcs/objects/items 원 필드 | fixes > traces > delta > QuestieDB 기본 | layer_order | 예(`delta_overrides` 경유) | `delta.apply_layers` |
| `item_inventory_type_fill` | items.inventory_type | ItemSparse > Item | fill_only | 아니오 | `wago_transform.write` |
| `dungeon_level_range_source` | dungeons.level_min/max | OpenMap 입구(날개) > OpenMap 입구(같은 지도) > OpenMap zone_levels | source_selection | 아니오(빈 칸만, Leatrix 는 나란히) | `openmap.link_dungeon_levels`, `local_dungeon` |
| `zone_level_range_side_by_side` | zone_levels | OpenMap, Leatrix 행을 따로 저장 | side_by_side | 아니오(덮어쓰기 없음) | `openmap.apply`, `leatrix.apply`, `local_mcp._level_range` |
| `area_uimap_override` | 지역→지도 변환 | areaIdToUiMapIdOverride > areaIdToUiMapId | override_file_then_fill | 아니오(입력 변환 표) | `build.parse_zone_map` |
| `dungeon_map_id_resolution` | dungeons.map_id | MapID > 이름 > ContentTuning > 정규화 > 접두 | source_selection | 아니오(빈 칸만, `map_match`에 방법) | `wago_transform.dungeon_map_links` |
| `quest_reward_manual_link` | quests.reward_items, items.quest_rewards | `tools/wowf_db/quest_reward_links.json`(사용자 승인 목록) > QuestieDB 역색인 | override_file_then_fill(합집합) | 예(`value_overrides` 직접 기록) | `reward_links.apply`(`build`·`build --wago`·`--foreverdb` 끝). 첫 항목: 퀘스트 93269 -> 하이잘 우편 가방 260307·장신구 260308(사용자 승인 2026-12-04, 근거: 사용자가 제시한 웹 검색 요약(외부). 평판 요건은 연결하지 않음: 커뮤니티 노트의 '나무껍질 땅굴 평판 우호' 주장과 상충 `[미검증]`) |

- 코드에서 찾은 규칙만 옮겼다. 평판(factions)에는 덮어쓰기 규칙이 없다 `[관찰]`.
- 같은 원칙과 맞지 않는 기존 규칙 하나는 그대로 두었다: `items.name_ko`는 QuestieDB l10n 이 wago koKR 보다 먼저다(빈 칸만 wago). 바꿀지는 사용자 결정 대상이다.

### 19.2 감사 표
`value_overrides(table_name, row_id, field, source_value, source, final_value, winner_source, policy_id, build_id, note)`. `table`은 SQL 예약어라 `table_name`으로 했다. `build_id`는 그 빌드의 `meta.generated_at`. 규칙별로 지우고 다시 넣으므로 다시 빌드해도 같은 결과다. 아이템 레벨 행은 wago 단계(`WT.write`)가, `delta_overrides` 계열은 빌드 끝(`overrides.apply_sync`, `build --titles` 뒤에도)이 만든다.

`[관찰]` 2026-12-03 빌드 행 수: `item_level_client_wins` 232, `item_required_level_client_wins` 418, `item_class_client_wins` 1,519(class_id 499, subclass_id 1,020. 이와 별도로 비어 있던 분류 1,879행을 채웠고, 탈것 분류 15/5 아이템 조회가 29 → 111개가 됐다), `item_name_ko_l10n_override` 2, `quest_name_ko_client_title` 2, `questie_delta_layers` 4,290. DB 크기 63,623,168 → 64,659,456 B(+약 1.0 MB). 전체 빌드 24.7~32.9 초(세 번 측정).

### 19.3 의심 표시 `suspect_client_value`
클라이언트 값이 0 또는 1 이고 원본이 5 이상이면 `note='suspect_client_value'`. 값은 결정대로 클라이언트 값을 쓰고 표시만 남긴다(사용자가 예외를 정할 수 있게). `[관찰]` 288건(아이템 287개): 요구 레벨 287, 템렙 1. 예: 13603 최상급 주문석 요구 레벨 60 → 0, 20810 서명된 야전 임무 보고서 템렙 60 → 1. 목록은 `python -X utf8 tools/wowf_db/build.py overrides`(상위 20).

### 19.4 검사
`build.py check`(그리고 `build.py overrides`)가 `overrides.check`를 부른다. 실패하면 `check`가 실패한다.
- (a) 정책별 감사 행 수, 정책에 없는 `policy_id` 행이 있으면 실패.
- (b) 재계산: ItemSparse 값이 있는 모든 아이템의 최종 템렙·요구 레벨이 클라이언트 값인지, 감사 행의 `final_value`가 지금 값과 같은지. 퀘스트 제목은 `quest_titles_ko`와 같은지.
- (c) 누락: 잠긴 QuestieDB 원본을 다시 변환(`build.transform`, DB 를 쓰지 않음)해 원본과 클라이언트가 다른데 감사 행이 없는 아이템·퀘스트 제목이 0건인지. `delta_overrides` 계열은 건수가 같은지.
- `[관찰]` 2026-12-03: 모두 통과(최종 값 위반 0, 감사 누락 0). 검사 시간 약 22초(대부분 원본 재변환).

### 19.5 도구
`local_item`: 감사 행이 있으면 `overridden: {field: {source_value, source, winner, note?}}`. 같은 필드가 여러 번 바뀌었으면 맨 처음 원본을 보인다.

## 20. 교차 검증 `value_conflicts`와 `meta.validation_report` (2026-12-03, `docs/26` 5절 구현)

저장값을 바꾸지 않고 출처끼리 비교만 한다(바꾼 것은 19절 `value_overrides`). 규칙은 `override_policy.json`(스키마 2)의 `cross_checks`이고, 실행 코드는 `tools/wowf_db/validate.py`(규칙별 함수 `CHECKS`)와 `tools/wowf_db/godjohnson.py`(갓존슨 설치본 읽기 전용)다.

- 표: `value_conflicts(table_name, row_id, field, stored_value, stored_source, other_value, other_source, rule_id, tolerance, delta, severity, build_id)`. 빌드마다 다시 만든다.
- 상태: `skipped`(비교 출처 없음), `pass`, `warn`(derived·community 불일치), `fail`(severity=fail 규칙의 불일치, 출처 파싱 행 수 < `min_source_rows`, 직전 리포트보다 비교 건수 20% 넘게 감소).
- 단계: 전체 `build`와 `build --wago`의 끝(override 동기화 다음). `build.py check`가 다시 계산해 fail 이 있으면 실패한다. `build.py validate`는 규칙별 상태와 예시를 출력한다(DB 를 쓰지 않음).
- 갓존슨(docs/26): 설치본(`WOWF_GAME_ROOT` 또는 기본 경로)이 없으면 `skipped`. 라이선스 분류 A(`ItemCatalogData315`, wago 71037 변환본)만 비교 값을 기록하고, D(`CookingDirections205`)는 행 id 와 결과만 남긴다(`store_other=false`, 갓존슨 좌표·거리 저장 안 함). 파일은 메모리에서만 읽는다.

`[관찰]` 2026-12-03 작업 폴더 빌드:

| 규칙 | 등급 | 비교 | 불일치 | 상태 |
|---|---|---:|---:|---|
| `item_inventory_type_itemsparse_vs_item` | first_party, fail | 19,403 | 0 | pass |
| `item_quality_vs_wowsims` | derived | 11,137 | 0 | pass |
| `item_levels_vs_wowsims` | derived | 22,117 | 259 | warn(클라이언트 값이 없어 QuestieDB 값이 남은 아이템) |
| `item_stat_types_wowsims_vs_itemsparse` | first_party, warn | 5,049 | 11 | warn |
| `godjohnson_item_catalog` | derived(A) | 133,884 필드 | 2 | warn(6786, 10053 subclass 1 대 0) |
| `godjohnson_cooking_trainers` | community(D) | 18 | 0 | pass |

`check` 전체 12.6 초(override 원본 재변환 포함), 교차 검증만 약 1 초.

## 21. 직업 교관 훈련 비용 `trainer_spells`, `quest_spells` (What's Training, 2026-12-03)

- 생성: `python -X utf8 tools/wowf_db/build.py build --training`(잠금에 없으면 위 sha 로 고정, `--update`면 HEAD). 전체 `build`와 `build --wago`도 wowsims 다음에 캐시로 다시 만든다. `tools/wowf_db/whatstraining.py`.
- `trainer_spells(class_token, spell_id, level, cost, required_ids, required_talent_id, race, faction, name_ko, name_en, source)`: 교관에게 배우는 레벨과 기본 비용(코퍼). `quest_spells(class_token, spell_id, races, level, areas, quests, …)`: 퀘스트로 배우는 직업 주문.
- `[관찰]` 2026-12-03: 교관 주문 1,401행(드루이드 184, 사냥꾼 169, 마법사 173, 성기사 147, 사제 203, 도적 112, 주술사 165, 흑마법사 147, 전사 101), 모두 우리 `spells`에 있다. 퀘스트 주문 119행. 비용 10 코퍼 ~ 6골드, 전체 합 1,960골드 58실버 90코퍼.
- 교차 검증(20절 규칙 `trainer_level_vs_spell_level`): 클라이언트 `SpellLevels.BaseLevel`이 0 이 아닌 1,272개 모두 교관 레벨과 같다(불일치 0). 129개는 클라이언트 레벨이 0 이라 비교하지 않는다. 비용은 비교할 1차 원천이 없다 `[미검증]`.
- 도구: `local_ability`가 주문마다 `train_cost`, `train_cost_text`, `train_level`과 목록 합계 `train_cost_total(_text)`, 출처 `train_source`(평판 할인 미반영)를 준다. 이름 조회는 `learned_by_quest`(퀘스트로 배우는 경우)도 준다.
- 답 표시(2026-12-04, 계약 v13.4): 주문 목록(`local_ability`의 여섯 개 등)은 쉼표 문장이 아니라 한 줄에 하나씩 `· 이름 (Lv N) M레벨` 항목으로 쓰도록 프롬프트가 안내하고, 게임 말풍선은 항목 표지와 `55실버`, `3골드 30실버` 금액을 색으로 구분한다. 도구가 준 `train_cost_text`·`train_cost_total_text` 문구는 그대로 인용되며 서식은 애드온이 입힌다([docs/11 31절](11-mvp-contract.md)).
- 하지 않은 것: 무기 숙련 교관 비용(`Classes/WeaponSkills.lua`), 흑마법사 소환수 교본, 사냥꾼 소환수 기술. 같은 저장소에 있으나 이번 범위에서 받지 않았다. 크기: DB +약 0.2 MB.
- 전문기술(2026-12-04 추가, m1 진단 CQ-073/045): 같은 고정 커밋의 `Crafting/Recipes/Camelot/<전문기술>.lua` 12개 → `profession_spells(skill_line, spell_id, required_skill, rank_name, level, cost, sources, creates_item, creates_count, teach_item, bound, reputation, quests, vendors, …)`.
  - `[관찰]` 2,195행. 숙련 단계는 36개(12개 전문기술마다 수습·숙련·전문)다. 초급(Apprentice) 단계는 원천에 없다. 비용이 있는 행은 499개다.
  - 수습(Journeyman) 5실버(레벨 10), 숙련(Expert) 50실버(레벨 20), 전문(Artisan) 5골드(레벨 35)다. 요리·응급치료·낚시의 숙련은 책(판매)으로 배우고, 전문은 퀘스트로 배운다. 단계 이름은 클라이언트 한국어 기준이다.
  - 교차 검증 `profession_creates_vs_recipe_product`: 만드는 아이템이 `recipes.product_item_id`와 1,984건 모두 같다. 비용과 요구 숙련도는 대조할 1차 원천이 없다 `[미검증]`.
  - 도구 응답(키만 추가): `local_catalog kind=trainer profession=…` → `training_ranks`. `local_recipe` 목록 → `training_ranks`, 단건 → `learn`(배우는 방법, 요구 숙련도, 비용, 도안 아이템, 판매 NPC·퀘스트. 반대 진영 표시가 붙은 것은 뺀다).
  - wago.tools 의 `Trainer`/`TrainerSpell`/`NPCTrainer`는 빌드 1.60.1.71139 CSV 끝점이 HTTP 400을 돌려준다. 없는 표 이름과 같은 응답이라 클라이언트 DB2 가 아니다 `[관찰]`.
  - 탈것 타기(초급 타기 33388) 훈련 비용은 What's Training, forever-db, wago 어디에도 없다. QuestieDB 포에버 생성 파일(`foreverBaseNpc.lua`)의 가정 주석에 NPC 265756(제프라스 섬 마구간지기·탈것 교관)이 33388을 `trainingcost=1052631`(105골드 26실버 31코퍼)로 가르친다는 Wowhead 유래 기록이 하나 있을 뿐이다. 쓰지 않았다 `[미검증]`.

## 22. forever-db 보강 표 `fdb_*`와 포에버 전용 행 (2026-12-03, `docs/27`)

- 생성: `python -X utf8 tools/wowf_db/build.py build --foreverdb`(잠금에 없거나 `--update`면 지금 `latest`로 고정). 전체 `build`와 `build --wago`도 wowsims 다음에 다시 만든다. `tools/wowf_db/foreverdb.py`.
- 표: `fdb_drop_rates(item_id, source_kind npc|object|item|skin, sources JSON [[id, 1만 번당 확률]], kept, total_with_rate)`, `fdb_npc_gold`, `fdb_vendor_items(item_id, npc_id, price, stack, requirements, in_local)`, `fdb_travel(kind, id, name, data JSON)`, `fdb_taxi`.
- 포에버 전용 행은 `origin='foreverdb'`이고 다시 적용할 때 지우고 다시 넣는다. 우리 원천 행은 건드리지 않는다. 아이템 행은 클라이언트 표 값으로 맞춘다.
- 교차 검증 규칙 7개(`foreverdb_*`)와 숫자는 `docs/27` 5절. 크기 +9.98 MB.
- 한국어 보강(2026-12-04): 포에버 델타 전용 id 의 빈 `npcs.name_ko` 1,835개, `quests.objectives_ko` 1,491개를 forever-db koKR 로 채웠다. `ko_source`, `value_fills`, 정책 `ko_fill_foreverdb_delta_only`(`docs/27` 6.5절).

## 23. 이동망 `taxi_nodes`, `taxi_paths`, `travel_links` (2026-12-04, `local_level_route`)

- 하나로 정리: 옛 `tools/wowf_db/taxi.py`와 따로 둔 `TAXI.lock.json`을 없애고, 빌드 단계 `build.apply_travel`(`tools/wowf_db/travel.py`)로 옮겼다. 전체 `build`, `build --wago`, `build --openmap`, `build --foreverdb`가 OpenMap·Leatrix 다음에 다시 만든다. CSV 3개(`TaxiNodes` enUS·koKR, `TaxiPath`)는 `WAGO_TABLES`와 `SOURCES.lock.json`의 `wago.files`로 옮겼다(sha256 은 옛 잠금과 같다).
- 비교와 선택: 비행 그래프는 1차 원천인 클라이언트 표(`TaxiNodes` 100행: 한/영 이름, 대륙 좌표, 진영별 탈것 / `TaxiPath` 327행: 이웃과 비용)로 만든다. forever-db 이동망은 클라이언트 표에 없는 값만 보탠다. 경로별 비행 시간 `TaxiPaths.seconds`(288개 중 288), 배·비행선 노선 `Routes`(정박 순서·도착/출발 시각·주기)와 `Docks` 좌표, 포털 `Portals`가 여기에 해당한다. forever-db `TaxiNodes`(67)와 `fdb_taxi`(101)는 같은 클라이언트 표의 다른 사본이라 그래프에는 쓰지 않는다. 직업 순간이동(`Teleports`)은 쓰지 않는다.
- 지점의 지역: forever-db `agrid`(클라이언트 지형 파일의 33야드 칸마다 지역 ID)로 월드 좌표에서 찾고(`match='terrain'`), 하위 지역은 `areas.parent_id`로 `zone_levels` 지역까지 올린다. forever-db 가 없으면 이름 접미사 휴리스틱(`name_suffix`)을 쓴다.
- `[관찰]` 2026-12-04: 노드 81개(지형으로 78, 못 정함 3: Programmer Isle, 알터랙 계곡 둘), 경로 296개(비행 시간 288), `travel_links` 27개(대륙을 넘는 것 20). 예: 저습지 → 힐스브래드 → 어둠의 해안 배, 타나리스 ↔ 강물터 배, 알터랙 산맥·멀고어 ↔ 제프라스 섬 비행선. 지역을 정하지 못한 정박지가 있는 노선 구간 47개(심층 지하철, 승강기 등)는 버렸다.
- `local_level_route`: 후보 지역마다 `travel.flight`(구간 수 `legs`, 비행 시간 합 `minutes`), `direct_link`, 대륙이 다르면 노선·포털 근거가 있을 때만 `cross_continent`(노선 종류, 출발·도착 지역, `ride_minutes`, 정박지까지와 정박지에서의 비행)을 준다. 근거가 없으면 `travel: "unknown"`이다.
- 한계: 도시 지역(예: 스톰윈드 1519)은 `zone_levels`에 없어 그 항구 노선이 주변 지역 후보와 이어지지 않는다. 비행 지점 발견 여부와 노드 조건은 반영하지 않는다.

## 24. 목록 조회 `local_catalog(kind)` (2026-12-04, `docs/26` 1절 공백 노출)

- `kind=mount`: 탈것 아이템(`items.class_id=15, subclass_id=5`, 분류 보강 뒤 126개). 요구 레벨, 가격(`buy_price`), 평판 요구(`min_faction_id`, 단계 한국어), 명예 계급 요구, 판매 NPC(진영 필터, 판매 NPC 가 모두 반대 진영이면 뺌). 탈것 타기 기술 훈련 비용은 서버 값이라 없다.
- `kind=class_quests`: 직업 퀘스트(`quests.class_mask`, 1,109개 중 진영·종족 필터 뒤). `class`와 `level_min/level_max`, 지역 이름, 반복 여부. 40개까지.
- `kind=trainer`: `npcs.subname_en`이 "<전문기술> Trainer"인 교관(전문기술 한국어 이름은 `skill_lines`로 영어로 바꿈). `profession`이 없으면 `class`의 직업 교관. 대표 좌표 포함, `[UNUSED]` 같은 개발용 표기는 뺀다. 요리 교관은 `Cooking Trainer` 13 + `Junior Cooking Trainer` 1(공급자·요리사 직함은 교관이 아님).
- 선택 도구 허용 목록(`claude_runner.OPTIONAL_LOCAL_TOOLS`)에 추가했다. 기본 프롬프트(`LOCAL_PROMPT`)는 늘리지 않았다. 도구 설명은 220자 아래.

## 25. 아직 비어 있는 한국어 이름 (2026-12-04 작업 폴더 빌드 `[관찰]`)

| 표 | 전체 | name_ko 없음 | 출처(origin)별 | forever-db koKR 에 한글 있음(그중 클래식 원천에도 있는 id) |
|---|---:|---:|---|---|
| npcs | 15,837 | 4,884 | delta 3,608, base 1,012, foreverdb 255, traces 7, fixes 2 | 696(696) |
| objects | 12,125 | 7,698 | base 5,278, foreverdb 1,598, delta 626, traces 174, fixes 22 | 4,003(3,519) |
| quests | 6,361 | 331 | foreverdb 256, base 36, delta 25, traces 12, fixes 2 | 6(6) |
| items | 32,280 | 3,922 | foreverdb 1,464, delta 1,416, wago 543, base 497, traces 2 | 1,437(973) |

- 퀘스트 목표(`objectives_ko`) 없음 1,310개(델타 계층 350).
- forever-db로 더 채운 것(2026-12-04 적용): 같은 규칙(클래식 원천에 없는 id만)으로 오브젝트 484개, 아이템 464개. `ko_source='foreverdb@…'`, `value_fills`에 기록. 위 표의 '없음' 수치는 적용 전이다. NPC와 퀘스트에 남은 한글 후보는 모두 클래식 원천에도 있는 id라 규칙상 쓰지 않는다.
- 클라이언트 캐시(WDB, `_forever_/Cache/WDB/koKR/*.wdb`, 빌드 71139 머리말): 사용자 PC에서 게임이 본 것만 쌓이는 로컬 전용 원천이다. 배포·커밋 대상이 아니다. 머리말 뒤 `(id, 길이, 내용)` 레코드에서 첫 문자열만 본 거친 추정이다 `[추정]`.
  - creaturecache 1,699건 중 한글 1,684건. 우리 빈 NPC 이름을 채울 수 있는 것은 28건이다.
  - gameobjectcache 1,658건 중 한글 1,603건. 빈 오브젝트 이름 263건을 채울 수 있고, 우리 DB에 없는 id가 998건이다.
  - questcache 2,065건. 제목 필드 위치를 확정하지 않아 퀘스트 수치는 믿기 어렵다.
  - 정책(`ko_fill_foreverdb_delta_only`)상 WDB는 forever-db보다 앞 순위다. NPC 이름은 41절의 `client_wdb` 가 개발자 PC 에서 학습해 `ko_source='client-wdb@<빌드>'`로 채운다. 배포 빌드는 캐시를 읽지 않는다. 오브젝트와 퀘스트 캐시는 읽지 않는다.

- 클라이언트 DB2 로 채움(2026-12-04, 정책 `ko_fill_client_db2`): wago `Creature`(189행)·`GameObjects`(1,526행, 표지판 같은 고정 배치 오브젝트) koKR 이름을, 같은 id 의 영어 이름이 우리 `name_en`과 같을 때만 빈 칸(또는 forever-db 로 채운 값)에 쓴다. `[관찰]` NPC 87행(새로 12, forever-db 값 승격 75, 값은 모두 같음), 오브젝트 639행을 채웠고 영어가 달라 뺀 NPC 23행(예: Arctic Hare 대 Spotted Rabbit). 빈 칸은 NPC 4,884→4,872, 오브젝트 7,214→6,575. `ItemSearchName`은 빈 아이템을 더 채우지 못한다(0). 퀘스트 제목 표는 클라이언트 DB2 에 없다. 남은 forever-db koKR 후보는 모두 클래식 원천에도 있는 id 라 규칙상 쓰지 않는다.

## 26. 거리·경로 `local_distance`, `local_route` (2026-12-04, `docs/29`)

- 빌드 이동망 단계가 `ui_map_bounds`(클라이언트 `UiMapAssignment`의 지도 월드 경계, 55행)와 `travel_teleports`(forever-db `Teleports` 중 도착 좌표가 있는 7행)를 같이 만든다. `travel_links`에는 정박지·포털의 월드 좌표 열이 붙는다.
- `tools/wowf_ask/wask/routing_geo.py`: 지도 좌표 ↔ 월드 야드, 직선 거리, 다익스트라 경로. 속도 상수 `SPEEDS`(걷기 7.0, 60% 11.2, 100% 14.0, 클래식 규칙 `[미검증]`)는 이 파일 한 곳에만 둔다.
- 도구: `local_distance(from, to | nearest)`, `local_route(from, to, modes?, mount?)`. 선택 도구 허용 목록에 넣었고 `LOCAL_PROMPT`는 그대로다.
- 2026-12-04 `fix/route-dup`: `{place}` 도착은 그 지역의 간선 있는 비행 지점들 중 총 시간 최소로 도착한다(`to.basis=zone_flight_node`, 프로필에 하나도 없으면 `zone_flight.known=false`). 비행 시간은 방향별 행을 먼저 쓴다. `nearest` 결과에 `map_name`, 점 이름에서 지도 번호 제거. 자세한 규칙은 `docs/29` 3.2절.

## 27. 도구 응답 확장 (2026-12-04, m1 진단 `docs/results/eval/m1-diagnosis.md` B 유형)

새 수집 없이 가진 표를 쿼리·직렬화로 내보낸다. DB 재빌드는 필요 없다(모두 질의 시점 계산).

- 좌표 요약: `local_get`(npc, object), `local_npc`가 좌표가 15개보다 많으면 지도마다 돌아가며 15개를 고르고 `locations_total`, `locations_by_map`(지도, 이름, 개수, 대표 점)을 붙인다. 앞에서 15개로 자르면 미스릴 광맥(2040, 1,806곳)의 먼지진흙 습지대 6곳이 통째로 빠졌다(CQ-043).
- 판매 목록: `local_npc.sells`(최대 60, `sells_count`)는 QuestieDB `items.vendors`와 `fdb_vendor_items`의 합집합이다. 가격은 상점 관측가(`price_basis=observed`), 없으면 클라이언트 구매가(`client`, 평판 할인 전). 평판·명예 계급 요구는 아이템 행에서 가져온다. `[관찰]` 스톰파이크 병참장교(12096)의 포에버 판매 58종은 시약·음식이고, 알터랙 평판 보상 장비는 로컬 표에 없다.
- 던전 입구 투영: `local_dungeon.entrances[]`에서 빌드가 지도 하나로 정하지 못한 6곳(검은바위 산 5곳, 가라앉은 사원)은 `ui_map_bounds`로 그 점을 포함하는 지역 지도마다 좌표를 계산해 `map_candidates`로 준다(`approx=true`). 후보가 하나뿐인 가라앉은 사원은 빌드가 QuestieDB 입구와 10%p 넘게 어긋난다고 버린 값이라 `questie_disagrees=true`를 붙인다. 이미 지도에 놓인 31곳을 같은 식으로 다시 계산하면 저장값과 소수 둘째 자리까지 같다 `[관찰]`.
- 평판 보상: `local_faction.reward_items`는 `items.min_faction_id` 역색인이다. 하이잘의 수호자(2765)는 2개(씨앗 깍지, 휘장)뿐이고 반지는 로컬에 없다 `[관찰]`.
- 효과 검색: `local_find_text kind=item`은 수치를 채운 `effect_resolved_ko`로 찾는다. 한글 한 글자 낱말('힘')은 2자 이상 낱말과 함께 쓰면 받는다.
- 새 도구 `local_list`(TOOLS 끝, 선택 도구 허용 목록 끝): `kind=dungeon`(레벨대와 겹치는 던전·레이드, 생략하면 플레이어 레벨), `kind=gear`(slot, armor, stat, 요구 레벨, 허용 직업. 획득처 기록이 없는 행은 뺀다. 판매·퀘스트로만 얻는 장비는 그 NPC·퀘스트가 모두 반대 진영이면 뺀다. 레벨을 모르면 요구 레벨 전체. 능력치, 무기 DPS, 아이템 레벨 순), `kind=elites`(존 단위 정예·희귀 NPC. 아군은 뺀다. NPC 위치가 존 단위라 하위 지역으로는 좁히지 못한다). 기존 도구의 설명과 스키마는 바꾸지 않았다(프롬프트 접두 캐시 유지).
- 훈련 비용: 전문기술 숙련 단계와 제조법의 비용은 21절을 본다(What's Training 전문기술 파일). 탈것 타기(초급 타기 33388 등) 비용은 원천을 확인하지 못했다 `[미검증]`. What's Training, forever-db, wago 어디에도 없다. wago `Trainer`/`TrainerSpell`은 클라이언트 DB2 가 아니다. `local_catalog kind=mount`는 이 공백을 note로 밝힌다.

- 명예 계급 `pvp_ranks` (2026-12-04, CQ-109): 빌드 wago 단계가 클라이언트 업적 'Rank N'/'Hidden: Rank N'(`Achievement` enUS·koKR, 이미 받는 표)의 설명 문장에서 1~14계급의 진영별 영어·한국어 이름을 뽑는다. 아이템 `required_pvp_rank`는 계급 + 4 다 `[관찰]`(Grand Marshal's 장비 18, Private's 5, Sergeant's 7). `local_item`·판매 목록·탈것 목록은 `required_pvp_rank_info`(계급, 이름)를 붙이고, `local_list kind=pvp_rank`는 계급표와 계급별 보상 수·예시를 준다. 한국어 클라이언트에서 '장군'은 13계급(Warlord), 영어 General 은 12계급(전투사령관)이다. 3·10·11계급은 한국어 문장에 이름이 하나뿐이라 문장만으로는 진영을 알 수 없다. 이 계급은 계급 아이템(required_pvp_rank)의 한국어 이름 앞부분('<계급>의 …')으로 진영별 이름을 정한다. 영어 계급 이름이 진영별로 다르면 영어 접두로, 같으면(3계급 Sergeant) QuestieDB 판매 NPC 가 한 진영뿐인 아이템으로 가른다(근거는 `alliance_ko_basis`/`horde_ko_basis`). `[관찰]` 3계급 얼라이언스 '근위병'(Sergeant's Cape 16342 등), 호드 '수호병'(Sergeant's Cloak 16341 등), 10계급 두 진영 '부사령관', 11계급 두 진영 '사령관'. 근거가 없는 쪽은 비운다. 계급에 필요한 명예 점수·주간 순위 규칙은 로컬 원천에 없다 `[미검증]`(wago `PvpRank`/`HonorRank`는 HTTP 400, `CharTitles`에는 포에버 칭호만 있다).

- 평판 할인(2026-12-04, 사용자 요청): 상인·교관 가격의 단계별 할인가를 계산해 준다. 할인율은 `local_mcp.REP_DISCOUNT_PCT` 한 곳(약간 우호적 5%, 우호적 10%, 매우 우호적 15%, 확고한 동맹 20%, 클래식 규칙 가정, 포에버 값 `[미검증]`), 할인가 = 기본가 x (100 - 할인율) / 100, 코퍼 아래 버림 `[미검증]`.
  - 대상 진영: `npcs.faction_template`(QuestieDB factionID, 빌드가 새로 담는 열) → `faction_templates.faction_id` → `factions`(평판이 있는 진영만, reputation_index >= 0). `[관찰]` 판매·교관 NPC 1,702명 중 1,417명에 템플릿이 있다. 예: 스톰윈드 요리 교관 3087 → 스톰윈드(72).
  - 응답: `local_npc`는 판매 목록이 있으면 `rep_discount`(진영, 할인율 표, 프로필 평판이 있으면 플레이어 단계·할인율)와 1골드 이상 client 가격의 `price_by_standing`, 프로필 단계가 있으면 `price_viewer_text`. 교관이면 `rep_discount.applies_to`. 관측가(observed)는 이미 할인됐을 수 있어 표를 붙이지 않는다. `local_ability`는 짧은 `rep_discount_note`(사전 조회 6KB 상한 때문에 단계별 합계는 넣지 않음), `local_catalog kind=trainer`·`local_recipe`는 `cost_by_standing`, `kind=mount`는 판매 NPC 진영이 있으면 `price_by_standing`·`discount_faction`.
  - 메모: 아주 싼 물건은 내림 계산으로 할인가가 0코퍼가 될 수 있다(예 1코퍼 × 80% → 0). 클래식에 최소 1코퍼 규칙이 있는지는 확인하지 못해 코드는 그대로 둔다 `[미검증]`.
  - 프로필 평판: 범주 `reputation`(애드온 State.lua, `C_Reputation` 우선·구형 `GetFactionInfo` 폴백으로 수집한 standing 1~8, 진영 이름·단계 이름·절대 수치 포함, fix/rep-collect)이 있으면 쓴다. 플레이어 단계 이름은 레코드의 `grade`(클라이언트 문자열)를 우선하고, 내장 표 이름이면 `viewer_standing_src=fallback` 을 붙인다. 수집 수정 전에는 이 범주 수신 기록이 없었다 `[관찰]`(구형 전역만 쓰던 수집기가 매번 생략됨). 수정 후 수신은 게임에서 `/reload` 로 확인해야 한다 `[미검증]`.
  - 승마 교관(예: 5026 Horse Riding Trainer)은 FactionTemplate 35(일반 '아군', 평판 없음)라 어느 도시 평판으로 할인되는지 정하지 못한다 `[미검증]`. 승마 비용은 계속 노출하지 않는다. QuestieDB 가정 주석의 NPC 265756 값 1,052,631 코퍼는 1,000,000 / 0.95 = 1,052,631.6 과 같아, 100골드 상품을 5% 할인가로 거꾸로 계산한 값일 수 있다 `[추정]`.
  - 웹 조사 결과(2026-12-04, Aside 위임, `docs/results/eval/sources/rep-discount-riding-aside.md`, 모두 웹 보고 `[미검증]`): 우호적(Honored) 10%는 여러 가이드와 핫픽스 문구가 일치하고 상인 물건·직업 훈련·승마 훈련·탈것에 적용된다고 한다(게임 내 미확인). 약간 우호적(Friendly) 5%, 매우 우호적(Revered) 15%, 확고한 동맹(Exalted) 20%는 자료가 상충한다(10% 뒤 추가 할인이 없다는 포럼·가이드 보고가 있다). 표 값(`REP_DISCOUNT_PCT`)은 그대로 두고, 응답 `rep_discount.confidence_by_standing`(우호적 `web_agreed`, 나머지 `conflicting`)과 note 문구로 이 차이를 밝힌다. 조사 문서의 한국어 단계 이름(우호=Friendly, 매우 우호=Honored, 존경=Revered)은 인게임 표기(약간 우호적=Friendly, 우호적=Honored, 매우 우호적=Revered)와 한 칸씩 다르다. 한국어 이름끼리 비교하지 말고 영어 단계나 아래 규칙의 인게임 이름으로 비교한다.
  - 승마 웹 보고: 레벨 40 수습 타기 100골드(첫 탈것 포함), 레벨 60 전문 타기 1,000골드(첫 에픽 탈것 포함), 자기 종족 진영 우호(Honored)에서 90·900골드. 웹 가이드뿐이라 DB·응답에는 계속 넣지 않는다(웹 답이 정답 경로).
  - 모순 메모: 웹 보고는 할인이 '상인·교관이 속한 진영'(승마는 '자기 종족 진영') 평판을 따른다고 하는데, 우리 DB 의 승마 교관은 FactionTemplate 35(일반 '아군', 평판 없음)다. 어느 하나가 틀렸다기보다, 클라이언트 표의 교관 템플릿만으로는 할인 진영을 알 수 없고 서버가 종족 진영을 따로 적용하는 것으로 보인다 `[추정]`. 그래서 승마 교관에는 할인 진영을 붙이지 않는다.

- 보상 역색인·지역 체인 폴백(2026-12-04, 하이잘 우편 가방 질문): `local_item.reward_of`(`quests.reward_items` 역색인, 최대 5건 id·이름·레벨·지역, 항상 맨 끝 키. 5건을 넘으면 `reward_of_total`이 그 바로 앞), `local_chain(name)`이 큐레이션 체인에 없고 지역 이름이면(정확 일치 대소문자 무시, 또는 줄임 이름: 한국어 첫 낱말 3자 이상·수식어 어미 '의은는진' 제외, 영어는 'Mount ' 뺀 이름·첫 낱말 5자 이상, 퀘스트가 붙은 지역이 하나뿐일 때만. '산'·'숲'·'죽음의' 같은 짧거나 모호한 입력은 지역으로 보지 않는다) `source:"zone_chains"` 폴백(지역 안 선행·후속으로 이어진 퀘스트 3개 이상 체인 최대 5개, 보상 아이템이 연결된 체인 우선, 큐레이션이 아니라 DB 관계로 구성한 `[추정]`), `local_search(kind=quest)`가 지역 이름과 정확히 같거나(줄임 이름이면 결과 2건 이하일 때만) `notes`에 local_zone_quests 힌트. 도구 설명·스키마는 그대로, 응답 필드만 늘었다.

- 보스별 대표 드롭(2026-12-04, docs/26 2.3절): `local_dungeon.encounters[]`마다 같은 영어 이름 NPC(`npc_ids`)의 드롭을 붙인다(`loot`, 고급 이상, 품질·forever-db 확률 순, 보스가 많으면 보스마다 2~5개로 줄여 12KB 안에서 보스 목록을 지킨다). DungeonEncounter 에 NPC id 가 없어 이름으로 맞춘 근사다 `[관찰]` 359명 중 338명 매칭. 보스 전용 전리품표가 아니다. 정렬은 품질 → forever-db 확률이 있는 것 먼저(월드 드롭·델타 NPC 드롭 표시는 뒤) → 확률이고, 맞췄는데 드롭 기록이 없는 보스에도 `loot_note`를 단다. 사전 조회 블록에서는 `loot`를 빼고 `loot_hint` 한 줄만 둔다(6KB 상한). 메모: 혈투의 전장(동·서·북)·검은바위 첨탑(하층·상층)처럼 날개가 지도를 공유하는 던전은 `dungeons.encounters`가 날개마다 겹쳐 같은 보스가 여러 날개에 나온다(기존 표 구조 문제, 이번에 고치지 않음).

- 아이템 세트(2026-12-04, docs/26 2.2절): wago `ItemSet`(koKR·enUS)·`ItemSetSpell`을 받아 `item_sets`(545개, 구성품 ID 목록)·`item_set_spells`(1,505행, 필요 개수 → 효과 주문)를 만든다 `[관찰]`. `local_item.item_set`은 세트 이름, 구성품, 효과(필요 개수, 수치를 채운 주문 설명)를 준다. `items.item_set_id`가 비어 있어도 구성품 목록으로 찾는다(전에는 세트 164개만 연결).

- 평판 단계 이름 규칙(2026-12-04, 사용자 요청 "평판의 단계를 숫자보다 인게임 용어로"; fix/rep-terms): 답변이 "단계 6", "존경", "약간 우호 시작"처럼 숫자와 모델이 임의로 쓴 이름을 섞었다. 평판 단계는 인게임 이름으로만 말한다.
  - 단일 출처: `tools/wowf_ask/wask/rep_standing.py` 의 `STANDING_KO`(standing 1~8). `local_mcp` 의 예전 0 기반 별도 표(`우호`, `약간 우호` 같은 줄임말)는 없앴다. `State.lua` 의 내장 표만 Lua 라 복제하고, 시험이 일치를 확인한다.
  - 이름표(standing → 이름): 1 매우 적대적, 2 적대적, 3 약간 적대적, 4 중립적, 5 약간 우호적, 6 우호적, 7 매우 우호적, 8 확고한 동맹. 근거의 강도가 다르다. `[관찰]` 5(약간 우호적)·6(우호적)만 포에버 koKR 퀘스트 본문·업적 문구(로컬 DB)에서 단계 이름으로 직접 확인했고 갓존슨 단계 표와 일치한다. 7·8 은 갓존슨 `RewardCatalog416.lua`·`ProfessionGuide472.lua` 의 단계 표 근거(간접)다 `[미검증]`. 4 는 퀘스트 본문의 단계 이름 용법이 '중립적 이상의 평판' 꼴이고 단독 '중립'은 나오지 않으며, 관찰된 5·6 이 '-적' 꼴이라는 일관성으로 '중립적'을 택했다(갓존슨 표는 '중립') `[미검증]`. 1~3 은 갓존슨 `RewardCatalog416.lua` 표 한 곳뿐이다 `[미검증]`. `FACTION_STANDING_LABELn` 전역 자체는 이 PC 에서 읽지 못했다(게임 실행 없음). 구 내장 표의 '증오'(1)는 갓존슨 데이터에서 아이템·지명으로만 나오고 단계 이름으로는 나오지 않아 '매우 적대적'으로 바꿨다.
  - 응답: `player_state(category=reputation)` 은 레코드마다 `grade`(게임 표기 이름)를 항상 채우고, 클라이언트 문자열이 아니라 내장 표로 채운 이름이면 `grade_src=fallback` 을 붙인다(애드온이 flags 에 `f` 를 붙이거나, 구형 애드온처럼 grade 가 비어 백엔드가 채운 경우). 최상위 `note` 에 "grade 가 인게임 단계 이름이고 standing 은 1~8 내부 비교용 번호", 단계 순서(낮음→높음)를 한 번 적는다. 저장된 레코드는 그대로이고 읽을 때만 채운다(구형 4필드 호환). `changes`·`which=old` 도 같다. 도구 정의(TOOLS)는 건드리지 않는다(docs/28 캐시 원칙).
  - `local_*`: 단계를 말하는 곳(`required_reputation.standing_ko`, `reward_items_by_standing`, `price_by_standing`·`cost_by_standing`·`discount_pct_by_standing` 의 키, `viewer_standing_ko`)은 모두 같은 이름이다. `viewer_standing_ko` 는 프로필 레코드의 `grade`(클라이언트 문자열)를 우선한다. 평판 요구는 이름(`standing_ko`)을 우선 주고, 0 기반 `min_reputation` 숫자는 TOOLS 정의 해시(docs/28 캐시 원칙) 때문에 설명을 못 바꾸므로 응답에 남기되 note 로 플레이어 standing(1 기반)과 섞이지 않게 한다.
  - 하네스: `REPUTATION_HARNESS` 가 "단계는 grade 값을 글자 그대로 옮겨 쓰고, standing 번호는 말하지 않는다. grade 가 없으면 이름 없이 수치(value/max)만 쓴다"를 지시한다. 모델이 아는 다른 체계 이름을 부정 예시로 들면 오히려 그 이름을 떠올리게 하므로 예시는 넣지 않는다. 지시 문구의 존재만 시험하고, 모델이 실제로 따르는지는 게임에서 질문으로 확인해야 한다 `[미검증]`.
  - 한계: 클라이언트 `FACTION_STANDING_LABEL` 문자열이 위 이름과 다르면 그 문자열이 맞다(응답은 클라이언트 문자열을 우선). 그 경우 `local_*` 의 표 키 이름과 `grade` 가 어긋날 수 있으나 `grade_src` 로 구분된다.

## 28. 택일(상호 배타) 퀘스트 `quests.exclusive_to` (2026-12-04)

- 열 `quests.exclusive_to`는 JSON 배열(퀘스트 ID)이다. QuestieDB `exclusiveTo`는 세 곳에서 온다. 기본 표 `foreverQuestDB.lua`의 필드 16, 포에버 델타 계층 가운데 트레이스(`traces/foreverQuestRelationTraces.lua`)와 보정(`foreverQuestFixes.lua`)이다. 빌드(`delta.py`의 `USED`/`SHAPE`)가 이 계층 순서대로 적용하고, 한쪽에만 적힌 관계는 양쪽에 적도록 대칭화한다. 없는 퀘스트와 자기 자신은 뺀다. 없으면 `[]`. `[관찰]` 543행, 퀘스트 쌍 925개(방향 합계 1,850).
- 324 ↔ 526: 기본 표 두 행의 필드 16은 nil이다. 관계는 보정 파일 `src/corrections/Forever/foreverQuestFixes.lua`가 준다(`[324]` 103~105행 `[questKeys.exclusiveTo] = {526}`, `[526]` 180~184행 `exclusiveTo = {324}`). 이 두 행의 `layers`는 `base,fixes`다 `[관찰]`.
- 의미(Questie 와 같음): 배열의 퀘스트를 받았거나 끝냈으면 이 퀘스트는 받을 수 없다. 포에버 클라이언트에서 둘 중 하나만 실제로 열리는지는 `[미검증]`.
- `local_quest.exclusive_with`(맨 끝 키, 이름 참조 목록)와 `local_zone_quests` 행의 `exclusive_with`(맨 끝 키, ID 최대 4개)로 노출한다. 두 퀘스트가 같은 목표면 하나만 소개하고 다른 하나는 택일이라고 말한다.
- 서비스가 refs 에 채우는 택일 `alt`(애드온 링크 버튼)에는 택일 중 **같은 목표**인 쌍만 싣는다(`tools/wowf_db/quest_alts.py` `same_goal_exclusive`). 같은 목표 = (가) 충분히 구체적인 목표 문장이 같다(글자·숫자만 남긴 길이 20 이상, 그 문장을 가진 퀘스트가 전체에서 2개 이하) 또는 (나) 이름, 완료 NPC, 한국어 목표 문장이 모두 같다. 이름만 같은 종족·직업 변형(대지의 부름 1516/1519/92466/94373)과 목표가 다른 택일(994 ↔ 995), 일반 문구('Speak to Dendrite.' 98731/98738/98739)는 싣지 않는다. 링크 버튼이 로그에 있는 쪽 퀘스트의 상태·목표를 대신 보이는 데만 쓴다(`dev/WowAsk/UI/Refs.lua` `A.QuestLogId`).

## 29. 순찰(로밍) NPC 경로 `waypoints`, `roaming`과 출처 간 정합성 (사용자 지시 2026-12-04)

사용자 지시: "npc 가 퀘스트를 주는데 로밍형이거나 하면 로밍 경로를 알려줘야 합니다. 좌표 절대값으로는 npc 를 추적할 수 없습니다." 계기는 와스크 답변 A3FvFc-5(스톰윈드 지하감옥 추가 퀘스트)의 니코바 라스콜(NPC 1721) 좌표 어긋남이다. 관찰 위치는 (73.4, 62.3)이었다. 표기: `[관찰]` 이 PC에서 확인, `[추정]`, `[미검증]`.

### 29.1 NPC 1721 원인 `[관찰]`
- 원본 `foreverNpcDB.lua` [1721]은 `spawns {[1519]={{73.78,54.65}}}`와 `waypoints`(필드 8) 한 경로 27점(연속 중복 4쌍 포함, 정리 뒤 23점, 순환)을 가진다. 경로 범위는 x 70.5~76.6, y 54.95~63.67(지도 1453 스톰윈드, 대각선 약 146야드)이고 총 길이 약 23.4%다.
- 관찰 위치 (73.4, 62.3)은 경로의 (74.81,62.88)–(72.92,62.09) 구간 위다(거리 0.009%). 정적 spawn 점 (73.78,54.65)과는 7.7% 떨어져 있다. 그래서 **좌표 오류가 아니라 순찰 경로 미적재**였다. 빌드가 필드 8을 읽지 않았다. 정적 좌표는 덮어쓰지 않는다.
- forever-db `spz`(1/10 % 정수)의 1721 점 두 개 (76.4,63.7), (76.6,60.4)도 경로 꼭짓점이다. 두 출처 모두 한 점이 NPC 위치를 대표하지 못한다는 같은 사실을 보여 준다.
- 관찰 좌표 판정 도구: `python -X utf8 tools/wowf_db/roaming.py check 1721 73.4 62.3 [--tol 0.5] [--map ID]`(DB 읽기 전용, 경로 위면 종료 코드 0). 새 관찰이 경로에서 멀면(`on_path:false`) 좌표 오류 후보이므로 29.5절 웹 확인 목록으로 보낸다.

### 29.2 설계 선택과 근거
| 안 | 장점 | 단점 |
|---|---|---|
| (채택) 새 표 `waypoints`(점) + `roaming`(요약) | `locations` 소비 코드에 영향 없음 | 표 두 개 추가 |
| `locations`에 `role='waypoint'` 행 | 표 추가 없음 | `local_mcp`의 `locations` 조회 중 role 필터가 없는 곳이 있다(NPC `location_count`, 거리 계산 `_pos` 등)과 `localdb.py`가 영향을 받는다. 점이 17,639개라 행이 2.1배 |

- 필드 읽기: `delta.USED`에 `waypoints`를 더했다. 포에버 보정 계층(fixes > traces > delta > 기본)이 같은 필드를 바꾸면 따른다. 현재 fixes가 기본 경로를 **비우는** NPC가 9개(예: 464 경비병 파커), 기본 경로를 **다른 경로로 교체하는** NPC가 2개(10880, 14842)다. 비움 보정은 spawns를 한 점으로 고치는 것과 함께 오는 경우가 있다. 오브젝트 필드 7(`waypoints`)은 원본에 값이 없다 `[관찰]`.
- 점 수 `[관찰]`(보정 계층 반영 후, 검수 재현): 원본 경로 23,184점 → 연속 중복 제거 22,822점 → 경로당 100점 상한 적용 후 **20,378점 저장**(`waypoints` 행, NPC 496명, 경로 579개). 보정 계층을 빼고 기본 표만 세면 22,934 → 22,570 → 20,389다.
- 연속 중복점 제거: 좌표를 소수 둘째 자리로 맞추고 연속 같은 점을 하나로(경로 모양·순서 유지, 단순화 알고리즘 없음). 효과는 작다(1.6%). 저장 상한은 경로당 **100점**(균등 간격, 처음·끝 유지): 100점은 그대로, 101점부터 100점으로 솎는다(시험으로 고정). 크기 보호용이고 도구 응답은 대표 점 4개만 낸다.
- 로밍 판정(`tools/wowf_db/roaming.py`, 2026-12-04 야드 기준으로 변경): 정리 뒤 점 ≥ 3이고 경로 bbox 대각선이 **30야드 이상**(정확히 30은 로밍, 시험). 지도 %로는 지도 크기가 달라 같은 값이 도시에서는 수 야드, 야외에서는 수십 야드라서(NPC 2790 도시 범위 14.6야드가 로밍으로 잡히고 14873 야외 139.8야드는 로밍이 아니던 사례) 지도 경계 `ui_map_bounds`로 환산한다(`routing_geo.to_world`와 같은 식: 지도 x%는 월드 Y 구간, y%는 월드 X 구간). 경계는 이동망 단계가 만들므로 `transform`은 후보(지도 0.1% 이상. 0.5%일 때는 큰 지도에서 32~34야드인 NPC 7307(불타는 평원 3경로)·15552(여명의 설원)가 후보에서 탈락했다. 0.1%는 가장 큰 지도에서도 30야드 이하라 임계 근처를 잃지 않는다)만 `roaming`에 넣고, `apply_travel` 끝의 `roaming.apply_yards`가 `diag_yd`, `length_yd`를 채우고 30야드 미만을 지운다(다시 실행해도 같다). 경계가 없는 지도(6개 경로)는 옛 기준(지도 2% 이상)을 쓴다. 지도 경계 표가 비어 있으면 후보를 그대로 둔다(`--only sqlite` 같은 부분 빌드).
- 임계 근거 `[관찰]`: 점 3개 이상 경로 NPC 496명의 대각선(야드) 분포는 중앙값 약 190, 하위 10%가 26 이하이고 뚜렷한 틈은 없다(10야드 구간 막대가 20~30에서 26개, 30~40에서 15개). 30야드는 서성임(상인·경비·광부, 임계 근처 22~29야드 표본: 개빈 그날트리 23, 다시 24, 니사 아가맨드 29.4 등)을 빼고 순찰 NPC의 시야 안 이동을 넘는 값으로 골랐다 `[추정]`. 임계별 NPC 수(퀘스트 NPC): 20야드 436(60), 30야드 410(53), 50야드 381(49), 100야드 321(36). 위 사례의 분류: 2790(14.6야드)·11833(20.0야드) 비로밍, 11406(31.5야드)·14374(105.4야드)·14873(139.8야드)·1721(146.4야드) 로밍. 경계 근처 11406(31.5야드)처럼 임계에서 몇 야드 차이로 갈리는 NPC가 있어 임계를 옮기면 이런 NPC가 바뀐다.

### 29.3 분포 `[관찰]` (2026-12-04 작업 폴더 빌드, 기준 30야드)
| 항목 | 수 |
|---|---:|
| 전체 NPC | 15,837 |
| 경로가 있는 NPC(`waypoints`) | 496 (경로 579개, 20,378점) |
| 로밍 NPC(`roaming`) | 416 (경로 487개). 후보 기준을 0.5%에서 0.1%로 낮추기 전 414 (경로 483개), 옛 지도 2% 기준은 365 (경로 428개) |
| 퀘스트 시작·종료 NPC | 2,274 |
| 그중 로밍 | 53 (옛 기준 48). 시작 NPC만 보면 1,989명 중 51 |
| 시작·종료에 로밍 NPC가 낀 퀘스트 | 176 / 6,361 (옛 기준 173) |
| DB 크기 | 약 85.06 MB(이 변경 전 85.04 MB, `roaming`에 열 2개) |

### 29.4 도구
- `local_npc`, `local_get(npc)`, `local_quest`의 시작·종료 NPC(`starters[]`, `enders[]`), 판매·교관·드롭 참조(`_ref`)가 로밍 NPC면 맨 끝에 `roaming:true`, `route{ui_map_id, map_name, x_range, y_range, points(대표 점 4개), closed, length_pct}`, `roaming_note`를 더한다. `roaming_note`는 "정적 좌표는 경로 위 또는 근처의 한 점"이라고 쓰고, 정적 spawn 이 경로와 다른 지도에만 있는 NPC(844, 2714, 7050, 10182)에는 "다른 지도의 점이라 맞지 않을 수 있다"는 문구(`ROAM_NOTE_OTHER_MAP`)를 쓴다. 정적 spawn 이 경로에서 0.5% 넘게 벗어난 NPC가 14명 더 있어 "경로 위"로 단정하지 않는다. `local_zone_quests`는 시작·종료 NPC에 `roaming`, `route`를 붙이고 응답 맨 끝에 `roaming_note` 한 번이다. 로밍이 아닌 응답은 키 순서·바이트가 그대로다(시험으로 고정). 기존 정적 좌표(`loc`, `locations`)는 그대로 둔다. `TOOLS` 정의 불변.
- 위치 토큰 `{m:이름@x,y}`·`{g:ID}`: 하네스(`QUEST_HARNESS` 9번)가 로밍 NPC를 한 점으로 단정하지 말고 `route`의 대표 점·구역으로 알리라고 한다. `autolink.py`의 `{g}` 핀은 여전히 첫 정적 spawn 점이다(경로 위 한 점) `[한계]`.
- `local_route`/`local_distance`의 지점 `{npc}`는 정적 spawn 점을 쓴다(순찰 경로 반영 안 함) `[한계]`.

### 29.5 포에버 우선 정합성: 출처 간 어긋남 전수 측정과 분류 (사용자 방침 2026-12-04)
사용자 방침: 포에버 전용이 아니거나 다른 데이터와 값이 어긋나면 포에버 데이터로 정합성을 맞춘다. **로컬에서 "어느 출처가 포에버 클라이언트 값인지"를 가를 수 있는 항목만 구현하고, 나머지는 보고만 한다.** 핵심 제약 `[관찰]`: forever-db `src` 비트(1·2 = 클라이언트)가 NPC·오브젝트·퀘스트 행에는 한 건도 켜져 있지 않다. NPC 15,837 중 비트 1·2가 있는 행 0, 퀘스트 6,361 중 0, 오브젝트 0(아이템만 32,280 중 32,011). 즉 NPC·오브젝트·퀘스트의 이름·레벨·위치는 로컬에 **클라이언트 값이 없어** 서로 어긋나는 두 비클라이언트 값 사이에서 우열을 데이터로 가를 수 없다. (아이템은 19절 정책이 이미 클라이언트 값을 쓴다.) 재현: `python -X utf8 tools/wowf_db/consistency.py`.

| 항목 | 규모 | 분류 | 구현 |
|---|---|---|---|
| NPC 위치: 우리 `locations`(spawn) vs forever-db `spz` | 비교 9,003 중 forever-db 위치 없음 43 | 일치 7,850, 우리가 부분집합 1,035(forever-db가 점 더 많음), forever-db가 부분집합 45, 경로 위(순찰 설명됨) 2, 일부 경로 위 1 | 설명됨 → `waypoints` 적재로 해결 |
| 위 중 설명 안 되는 어긋남(disjoint 25 + 지도 다름 2) | 27 | **불명**: 둘 다 비클라이언트. 퀘스트 NPC는 5082 빈센트 하얄(2.8%), 11626 리거 기즐턴(27%), 15563·15570·15576 장로 셋(2~3%), 15895 달의 축제 사자, 10182 렉사르(지도 다름, 순찰 경로 있음). 11625 코크 기즐턴(20.6%)은 경로 위 | 구현 안 함, 웹 확인 목록 |
| NPC `rank` 1,123건 | 우리 rank ≥ 1(엘리트 등) 대 forever-db 0이 1,122건(1 → 0이 981), 그중 포에버 델타 NPC가 1,097(src 4 = QuestieDB만). 반대 방향 1건 | **불명**: 같은 QuestieDB 계열의 고정 sha(e185058) 대 새 커밋(cec048b)이라 갱신 차이일 수 있다. 클라이언트 값 없음 | 구현 안 함. QuestieDB sha 갱신 시 재측정 |
| NPC 레벨 min/max 393건 | 차이 1이 230, 2 이상 163 | **불명**(위와 같음). 보스의 forever-db -1(??)은 스랄 4949 등 | 구현 안 함 |
| 퀘스트 min_level 74·level 33 | 전부 src 124(QuestieDB·ATT·MaNGOS·pfQuest 다수결)이고 클라이언트 없음 | **불명**. level 33건 중 5건이 우리 20 대 forever-db -1(가변 레벨 표기 후보) | 구현 안 함 |
| 판매 쌍 `foreverdb_vendor_pairs` 312 | 우리 판매 쌍 중 forever-db에 없는 것 | **311건이 forever-db `nyi`(아직 구현되지 않은 아이템 485개+퀘스트 2개 [추정]) 아이템**의 판매 쌍이다(286개 아이템. 예: 18432 하급투사의 쇠사슬 손목보호구, 판매 NPC 12799). `nyi`의 정의 문서가 로컬에 없어 "포에버에서 팔지 않는다"로 확정할 수 없다 | 구현 안 함(웹 확인 후 `vendors` 제거·감사 표 기록 후보) |
| 관측 판매 가격 `foreverdb_vendor_price` 154 | 가격 차이 | **충돌 아님**: 154건 중 약 149건이 비율 0.90~0.94로 평판 할인 가격이다(클라이언트 기본가 대비 관측가) | 해당 없음 |
| NPC·퀘스트 한국어 이름 135 | 띄어쓰기·번역 차이 | 불명(27절 6.5의 기존 결론 유지) | 해당 없음 |
| 순찰 경로 | forever fixes가 경로를 비우는 NPC 9, 더하는 NPC 2 | **확정**: 포에버 보정 계층 값 | 구현(29.2절). 덮어쓰기 아님이라 `value_overrides` 기록 없음, 정책 `npc_waypoints_forever_layers` |

- 결론: 사용자 방침에 따라 `value_overrides`로 덮어쓸 확정 항목은 **없다**(클라이언트 값이 없고, 같은 비클라이언트 출처끼리의 어긋남이다). 새 정책 규칙은 `npc_waypoints_forever_layers`(순찰 경로, 포에버 보정 계층 순서) 하나다. 방침이 요구한 "원본값 감사 기록"은 덮어쓰기가 생길 때 `overrides.record_client_wins` 방식으로 쓴다.
- 웹 확인 필요(Aside 위임, 직접 웹 조사는 하지 않음):
  1. 관찰 좌표(포에버 실제 위치)가 필요한 퀘스트 NPC: 5082, 10182, 11625, 11626, 15563, 15570, 15576, 15895.
  2. forever-db `nyi`가 "포에버에 아직 구현되지 않음"인지, 그렇다면 311개 판매 쌍(286개 아이템)을 `vendors`에서 뺄지.
  3. 포에버 델타 NPC 1,097개의 rank(엘리트 여부)와 레벨 ±1: QuestieDB 새 커밋과의 차이가 갱신인지 오류인지.
  4. 퀘스트 `level`이 -1인 forever-db 값 5건(우리 20, 예 1472·1476·1507)이 가변 레벨 표기인지.

### 29.6 퀘스트 목표 NPC와 경로 패턴 (사용자 지시 2026-12-04, 단계 2)
**목표 NPC 적재**(`quest_objective_npcs`): 퀘스트 필드 `objectives`(필드 10)와 포에버 보정 계층(`delta.USED`에 `objectives` 추가, 보정 계층 값이 기본을 교체)에서 퀘스트별 목표 NPC를 읽는다. 종류: `creature`(처치·말 걸기 대상, 1,261행·1,121명), `killcredit`(처치로 인정되는 NPC, 48행·48명), `item_drop`(퀘스트 아이템 목표를 **떨구는 NPC가 12명 이하**인 경우만, 5,407행·2,397명. 리넨 옷감 같은 흔한 재료는 특정 목표 NPC가 아니라 뺀다, 처음 상한 없이 넣었을 때 93,750행이었다). `objectives` 안의 못 푸는 심볼(`Questie.ICON_TYPE_EVENT` 등 아이콘 종류)은 그 칸만 비우고 숫자 id는 살린다(`delta.resolve(lenient=True)`, `objectives` 필드 전용. 이전에는 심볼 하나로 필드 전체를 건너뛰어 ICON_TYPE 퀘스트 233개 중 205개가 목표 NPC 0행이었다. 퀘스트 91294(NPC 246394), 99134(NPC 1737·1739·1742·1744·5725), 99411(NPC 277154)이 이제 로밍 목표 NPC로 잡힌다). 다른 필드는 기존대로 심볼이 있으면 필드 통째로 건너뛴다. `npcs` 표에 없는 id(퀘스트 7786의 NPC 230949 등)는 이름·위치를 못 찾는 고아 행이라 적재에서 뺀다.
- NPC 550(데피아즈단 전령, 서부 몰락지대 지도 1436)은 퀘스트 시작·종료 NPC도 아니고 `creature`·`killcredit` 목표도 아니다 `[관찰]`. **퀘스트 142의 아이템 1381을 떨구는 NPC**(`item_drop`)로만 연결된다. 퀘스트 진행 중 대상으로 보이는 다른 연결은 원천에 없다.
- NPC 467(데피아즈단 변절자)은 퀘스트 155의 시작 NPC이고 경로 데이터가 **없다**(`waypoints` 0, `roaming` 없음). 에스코트형 이동은 원천에 없어 "수락 후 이동" 같은 서술은 근거가 없다 `[추정]`. 하네스 9번이 route 없는 NPC의 이동을 지어내지 않도록 한다.

**경로 패턴**(`roaming.analyze`, `apply_yards`가 `roaming`에 채움): 시작점에서 가장 먼 점(far)까지를 나가는 구간, 나머지를 되돌아오는 구간으로 본다. 되돌아오는 구간 점의 60% 이상이 나가는 구간에서 max(8야드, 길이 1%) 이내면 `out_and_back`(왕복), 아니면 처음·끝 점 간격이 max(25야드, 길이 8%) 이하이면 `loop`(순환), 아니면 `one_way`(편도). 대각선이 30야드 미만이면 `wander`(제자리 맴돌이, 로밍 표에는 없음). 걷는 속도 자료가 없어 소요 시간은 내지 않는다. 열: `path_kind`, `start_x/y`(첫 점), `far_x/y`(가장 먼 점=반환점), `far_yd`, `far_bearing`(8방위), `legs`(대표 점 구간의 [방위, 야드], 왕복은 갔다 오는 2구간, 순환은 닫는 구간 포함), `diag_yd`, `length_yd`(경로 총 길이).
- 분포 `[관찰]`(2026-12-04 후보 0.1% 재빌드 후): 로밍 표(30야드 이상, 487경로)는 순환 240, 왕복 192, 편도 49, 경계 없는 지도 6(패턴 없음). 되돌아오는 겹침 비율은 양쪽에 몰려 있고(0.0과 1.0 근처가 다수) 0.4~0.8 구간 74경로가 애매한 판정 후보다.
- 사례: **550은 순환이 아니라 왕복**이다(겹침 0.97). 시작 (45.1,69.33)에서 북쪽 약 1,195야드 지점 (45.86,18.13)까지 갔다 같은 길로 돌아오며 총 길이 약 3,959야드다. 1721은 순환(겹침 0.10, 총 길이 327야드, 시작에서 가장 먼 점은 남동 102야드). 표본: 3547 왕복 1.0, 5124 순환 0.0, 7044 순환 0.14, 840 왕복 1.0, 14402 순환 0.17, 1271 순환 0.57(경계 근처), 10202 왕복 0.98, 869 왕복 1.0.
- 오분류 후보 `[관찰]`: 겹침 0.4~0.8 구간 74경로는 표본 15개를 눈으로 대조했을 때 약 절반이 판정과 실제 모양이 달랐다. 그래서 이 구간은 단정하지 않는다: `pattern_ko`가 "왕복 추정(애매) ... 대체로 같은 길로 돌아옴, 일부는 다른 길일 수 있음" 또는 "순환 추정(애매)"로 낮춰 말하고(겹침 `retrace_share`를 `roaming` 열에 저장해 응답이 쓴다), 0.8 이상 왕복과 0.4 미만 순환만 확정 어투다. 한계는 그대로다: 방향·반복 순서 정보가 원천에 없다. 예: 겹침 0.4~0.8 구간(예: 468, 848, 936, 1140, 1271 순환 0.4~0.57, 519·844·797·864 왕복 0.69~0.78)은 길의 일부만 되돌아오는 경로라 순환/왕복 경계가 모호하다. 원천에 방향·반복 순서 정보가 없어 이 구간은 `[추정]`이다. 실제 이동 확인은 웹/관찰 필요.
- `far_yards`(`far_yd`)는 시작점에서 가장 먼 점까지의 **직선거리**이고 걸은 길이는 `length_yards`다. `pattern_ko`가 "직선거리 약 N야드"로 밝힌다. 키 이름은 그대로 둔다.
- 도구: `route`에 `path_kind`, `pattern_ko`, `start`, `far_point`, `far_bearing`, `far_yards`, `length_yards`, `legs`가 기존 `route` 키 뒤에 붙는다. `local_quest`는 시작·종료와 별개로 **목표 NPC가 순찰 NPC일 때만** 응답 맨 끝에 `objective_npcs`(최대 6, `objective_kind`, 아이템이면 `via_item_id`)를 더한다(없으면 응답 불변). 옛 DB(표·열이 없음)에서는 키가 붙지 않는다. 애드온 쪽 표시는 범위 밖.
- 하네스(`QUEST_HARNESS` 9번)를 시작·종료·목표 NPC, 지역·패턴(순환/왕복/편도)·시작점·반환점 설명, 시점에 따라 위치가 다름을 알림, route 없는 NPC 이동 단정 금지로 고쳤다.

## 30. 퀘스트 제출 아이템 획득 방법 `acquire` (사용자 지시 2026-12-04, 경매장 시세는 없음)

사용자 지시: 별 관측 청동관처럼 제출용 수집 아이템은 경매장에서 사는 편이 직접 만들거나 루팅하기보다 쉬운 경우가 있고, 그런 안내가 와스크의 사용성을 높인다. 가격 데이터는 로컬에 없으므로(Auctionator·TSM 미설치, 시세는 서버·시간별 변동) **거래 가능 여부와 획득 경로의 DB 사실만** 알리고 가격은 만들지 않는다.

- **필드**: `local_quest`(수집 목표 `quest_objective_npcs.kind='item_drop'`의 아이템 중 드롭 말고 다른 길이 있는 것만, 최대 6)와 `local_item`(수집 목표인 아이템, 대안이 있을 때만)의 **응답 맨 끝**에 `acquire`. 항목은 `methods` 목록(`drop`: 원천 수 `source_count`와 최고 확률 `best_chance_pct`는 둘 다 forever-db 드롭 기록(npc·object, 꾸러미 제외) 기준이고(`source_basis`, 기록이 없을 때만 QuestieDB 목록 건수), 최고 확률이 1% 미만이면 `rare:true`(청동관은 QuestieDB 3곳이 아니라 forever-db 24곳), `craft`: 직업·숙련도 색 구간 `skillup_low/high`(습득 요구치 아님, `skill_note`)·재료·도안 필요 여부, `vendor`: 판매 NPC 수·앞 2곳·관측 구매가가 있을 때 `price_text`, `auction_tradable`: 귀속 유형)과 거래 가능일 때만 `auction_note`(귀속 유형별: 0 은 거래 후보, 2 는 착용 전에만, 3 은 사용 전에만).
- **거래 가능 판정**: `items.bonding` 이 0(귀속 없음), 2(착용 시 귀속), 3(사용 시 귀속)이고 `class_id` 가 12(퀘스트 아이템 분류)가 아니면 `auction_tradable`(경매장 거래 후보). 1(획득 시 귀속)·4(퀘스트 아이템)·귀속 모름(NULL)은 아니다/모른다. 사용 시 귀속은 사용 전까지만 거래된다. 실제 경매장 등록 가능 여부와 포에버 경매장 운영 규칙은 확인하지 못했다(`[미검증]`).
- **바이트 불변**: 해당 아이템이 없으면 키를 붙이지 않는다. 귀속 열(`items.bonding`)이나 `quest_objective_npcs` 가 없는 구 DB 에서는 `acquire` 가 붙지 않는다. 도구 정의(`TOOLS` sha256)는 바뀌지 않는다.
- **하네스**: `QUEST_HARNESS` 10번 문장(`acquire` 의 거래 가능·제작·드롭률로 빠른 길을 말하고 시세·경매장 관행은 출처 없이 단정하지 않는다). 1000자 상한 때문에 1~9번 일부 문구를 줄였다(의미 불변).
- **일반화 수치(`[관찰]`, forever-db 2026.12.03.70 로컬 DB)**: 전체 아이템 32,280개 중 귀속을 아는 것 18,806개, 그중 거래 가능 40.6%. 수집 목표 아이템 1,248개 중 귀속을 아는 것 1,167개, 거래 가능 63개(5.4%). 대부분이 퀘스트 아이템(귀속 4)이라 경매장 지름길은 소수 퀘스트의 이야기다(수집 목표가 있는 퀘스트 1,424개 중 114개). 거래 가능한 목표 63개 중 제작 가능 24개(38%), 상점 판매 14개(22%), 최고 드롭률 20% 이하 21개(33%), 이 셋 중 하나라도 해당 39개(62%).
- **한계**: 가격·시세 없음. 시세를 읽으려면 애드온이 게임 안에서 경매장 스캔 값(Auctionator 등 SavedVariables)을 읽는 별도 설계가 필요하다. 제작 재료의 거래 가능 여부는 재료 아이템을 `local_item` 으로 따로 본다.

## 31. 퀘스트 보상 경험치 `quest_xp`와 `local_zone_xp` (사용자 요청 2026-12-04, `feat/zone-quest-xp`)

질문 예: "이 지역 퀘스트를 다 하면 레벨업해?", "다음 레벨까지 몇 % 남아?". 지역에서 지금 할 퀘스트의 보상 경험치를 합치고 현재 경험치에 더해 답한다.

### 31.1 조사: 퀘스트 경험치는 어디에 있나 `[관찰]` (2026-12-04, 고정 sha `e185058`)
| 후보 | 결과 |
|---|---|
| 로컬 DB `quests` 열 | 경험치 열 없음. QuestieDB `questKeys` 에도 보상 경험치 키가 없다 |
| wago `QuestXP`(100행) + `QuestV2` | `QuestXP` 는 레벨×난이도 표이고 퀘스트별 난이도 열이 `QuestV2` 에 없다(`QuestV2` 는 ID, UniqueBitFlag, UiQuestDetailsThemeID 뿐, `docs/results/quests/forever-quest-sources.md` 4절). 퀘스트에 연결할 수 없다 |
| **QuestieDB `support/Forever/QuestXP/xpDB-classic.lua` + `xpDB-traces.lua`** | **퀘스트 ID별 `{퀘스트 레벨, 경험치}`**. classic 3,494행(클래식 기준 값), traces 3,752행(플레이어 관찰 집계, 같은 ID 2,497건 중 57건이 classic 과 값이 다르다). 설치 애드온 TOC 는 classic 다음 traces 순으로 읽어 덮어쓴다 |
| 갓존슨 | `GodJohnsonGoldBorder/QuestGuide.lua` 등이 경험치 관련 낱말을 쓰지만 퀘스트별 표는 확인하지 못했다 `[미검증]` |

- 우리 빌드가 이미 고정한 QuestieDB sha 의 같은 저장소에서 파일 둘(357,742 B, 110,782 B, blob sha 는 `SOURCES.lock.json`)만 더 받는다. 설치 애드온 파일과 바이트가 같다 `[관찰]`.
- 표 `quest_xp(quest_id PK, level, xp, source)`(`tools/wowf_db/questxp.py`): traces 가 classic 을 덮고(`source`), 레벨이나 경험치가 0 이하인 행(이벤트용 -1)은 넣지 않는다. 4,745행, 퀘스트 6,361개 중 4,745개(74.6%)가 값이 있다. **값이 없는 1,616개는 '0' 이 아니라 '모름'** 이다(`quest_xp` 에 행이 없으면 경험치 없음으로 세지 않고 `no_xp_data` 로 센다).
- 이 표의 `level` 은 감쇠 기준 레벨이라 `quests.level` 과 9건 다르다. 감쇠는 표의 레벨을 쓴다.
- 갱신: `python -X utf8 tools/wowf_db/build.py build --questxp`(캐시된 파일로 표만 다시 만든다. 전체 `build` 도 `write_sqlite` 직후에 한다). `meta` 에 `questxp_sha`, `questxp_applied`, `questxp_report`.

### 31.2 레벨 감쇠 식 `[관찰 코드 읽음]`, 게임 지급량과의 일치는 `[미검증]`
`Questie/Database/QuestXP/QuestieXP.lua` 의 `getAdjustedXP` 중 Forever 분기를 `zone_xp.scaled_xp` 로 옮겼다.
- 배율 = `2*(퀘스트 레벨 - 캐릭터 레벨) + 20` 을 5~10 으로 자른 값 / 10. 즉 레벨 차 -5 이상(같거나 높은 퀘스트 포함) 100%, -6 80%, -7 60%, -8 이하 50%(바닥. 클래식 원본은 10%까지 내려가지만 Forever 분기는 50%에서 멈춘다).
- 그 뒤 값이 100 이하면 5 단위, 500 이하 10 단위, 1000 이하 25 단위, 그 위 50 단위로 반올림한다. 실예: 퀘스트 176(레벨 11, 기본 880)을 10레벨이 받으면 875.
- 캐릭터가 게임의 최대 레벨이면 Questie 는 0 을 돌려준다. 이 DB 의 지역·교관 데이터는 60레벨까지라 60 이상이면 `max_level_note` 만 붙이고 계산은 한다 `[미검증]`(최대 레벨 자체를 확인하지 못했다).
- 곱하지 않는 것: 버프(Questie 가 읽는 Joyous Journeys +50%, 다크문 축제 +10%, 핼러윈 +10%, Forever 의 "Well-Rested (Sleeping Bag)" 스택당 +1%), 몹 처치 경험치, 탐험 경험치, 휴식 경험치. Forever 의 침낭 버프가 퀘스트 경험치에도 곱해진다는 점은 Questie 코드가 그렇게 읽는다는 뜻이다 `[미검증]`.

### 31.3 DB 값이 이미 캐릭터 레벨 기준인가
아니다. `quest_xp.xp` 는 퀘스트 레벨 기준 기본 값이고 캐릭터 레벨 감쇠는 도구가 적용한다. 같은 퀘스트도 캐릭터 레벨에 따라 응답 값이 다르다(예: 레벨 14 퀘스트 기본 900 은 20레벨에서 80%, 725).

### 31.4 현재 경험치: 애드온이 이미 보내던 것과 새로 보내는 것
- 이미 보내던 `xp`(정수 %, 내림)는 레벨업까지 남은 %를 만들기에 모자란다(이번 레벨 필요 경험치를 모른다. DB 에도 레벨별 필요 경험치 표가 없다).
- **새 메타 필드 `xpc`(`UnitXP`), `xpm`(`UnitXPMax`)**: 정수 둘, 둘 다 읽히고 `0 <= xpc <= xpm`, `xpm > 0` 일 때만 보낸다(`Meta.lua` `xpRaw`, 계약 `docs/11` 32절). 기존 `xp` 는 그대로다. 개인 식별 정보 아님. 프레임 길이 증가 약 20 B(상한 3500 B 안), 슬롯 수와 카테고리 기본값은 영향 없음.
- 백엔드: `META_KEYS`, `validate_meta`(짝과 범위 검증), `local_mcp_for` 가 `--xp-cur`, `--xp-max` 로 이 질의의 wowlocal 서버에만 넘긴다(서버가 인자를 알 때만, `--level` 과 같은 방식). 응답 캐시 서명 `cache_sig` 는 `xpc` 가 있으면 5% 묶음 대신 정확한 값을 쓴다(답에 정확한 %가 들어가므로).
- 못 받으면(옛 애드온, 비밀 값, API 없음): 합계만 말하고 `level_up={"player_xp_known":false}` 와 `level_up_note` 로 %는 모른다고 밝힌다.
- 휴식 경험치(`GetXPExhaustion`)는 보내지 않는다. 퀘스트 보상에 곱해지는지 확인하지 못했고 합계에 넣지 않는다. 후속 과제.

### 31.5 도구 `local_zone_xp(zone | ui_map_id, level?, above?, below?, limit?, faction/race/class)`
- 지역 정의는 `local_zone_quests` 와 같다(`areas.parent_id` 하위 지역 포함, 직접 퀘스트가 없거나 이 레벨 범위(`level-below ~ level+above`)에 하나도 없는 하위 지역(예: 직접 퀘스트가 1개뿐인 북부군 수도원에 6레벨로 물으면 엘윈 숲 전체 기준으로 올리고 `zone_scope.note` 가 이유를 말한다 `[관찰]`)은 최상위 지역으로 `zone_scope`). 지역 경계를 '벗어나기 전'은 이 지역의 퀘스트만 센다는 뜻이다. 퀘스트가 다른 지역에서 시작되는 체인, 지역 걸친 퀘스트는 `quests.zone_id` 기준이다 `[미검증]`.
- 범위: 퀘스트 레벨 `level-below ~ level+above`(기본 -4 ~ +2, `leveling_route` 의 '편한 퀘스트' 와 같은 기준이라 `local_level_route` 와 일관, `docs/23` 3절), 최소 레벨 <= 내 레벨. 근거: 경험치는 퀘스트가 캐릭터보다 5레벨까지 낮아도 100%이고 그 아래에서 80/60/50%라 -4 아래도 값은 있지만 사실상 쉬운 퀘스트이며, +2 위는 최소 레벨·난이도 때문에 곧바로 못 받거나 어렵다. 범위 밖은 합계에 넣지 않고 따로 센다(`not_counted.below_band{count,xp_if_done}`, `above_band{count}`). 이 값은 게임 규칙이 아니라 도구 기준이다 `[추정]`.
- 세는 것: 지금 받을 수 있는 퀘스트(`available`), 선행이 같은 지역의 다른 퀘스트나 진행 중 퀘스트라 먼저 끝내면 받는 후속(`chain`, 고정점 계산), 이미 진행 중인 퀘스트(`in_log`, `in_log_complete`; 경험치는 아직 안 받았고 레벨 범위와 무관하게 센다).
- 빼는 것과 규칙: 이미 완료(`done`), 반복 퀘스트(`quests.repeatable`), 같은 `exclusive_to` 묶음은 하나만(`exclusive_alternative`: 이미 완료했거나 진행 중인 택일 짝이 있는 퀘스트는 받을 수 없으니 뺀다(완료·진행 중 퀘스트의 `exclusive_to` 가 한쪽에만 적혀 있어도 막는다). 둘 다 받을 수 있으면 진행 중인 쪽을, 없으면 경험치가 큰 쪽을 센다), 최소 레벨 부족(`level_locked`), 선행이 지역 밖이고 미완료(`blocked_by_prereq`), 경험치 값 없음(`no_xp_data`), 반대 진영·종족·직업 제한(`faction_filtered` 등), QuestSort(직업·이벤트, 음수 zone).
- 플레이어 진행 정보(프로필)가 없으면 이미 끝낸 퀘스트도 세어 합계가 커질 수 있고(`progress_note`), 선행이 다른 지역에 있는 체인은 못 센다. 진행 정보가 있으면 완료 목록 기준으로 정확하다.
- 응답: `xp_total`(전체 합계), `quests_counted`, `by_state{available,chain,in_log}`, `level_up{xp_now, xp_to_level, pct_now, quest_xp_pct_of_level, levelup_possible, pct_after, pct_remaining, xp_remaining | overflow_xp}`, `not_counted`, `quests[]`(경험치 큰 순 `limit` 개, 기본 10 최대 30; 합계는 목록 길이와 무관), `summary`(모델이 산술하지 않도록 문장째), `must_state`("몹 사냥 경험치는 포함하지 않았다"), `limits[]`. 12KB 한도 안에서 `quests` 를 자른다(`truncated_by_size`). 레벨업 후 남는 %는 다음 레벨 필요 경험치를 몰라 계산하지 않고 `overflow_xp` 만 준다. 레벨업 직전(반올림하면 100.0% 인데 아직 모자람)은 `level_up.almost_levelup:true` 와 `summary` 의 "레벨업 직전이다(약 N 경험치 부족)"로 말한다('0.0% 남음'으로 읽히지 않게). 레벨이 오르면 낮은 퀘스트 경험치가 줄 수 있어 합계는 지금 레벨 기준이다.
- 구 DB(`quest_xp` 표 없음): `data_available:false`, `xp_total:null`, 만드는 명령 안내. 수치를 지어내지 않는다. `quests` 에 `repeatable`, `exclusive_to`, `origin` 열이 없는 DB 도 동작한다(그 필터만 빠짐).
- **TOOLS 정의와 캐시**: `local_zone_xp` 는 `local_zone_quests` 에 필드를 더하지 않고 **새 도구로 맨 끝에 붙였다**. 기존 응답 바이트를 건드리지 않고(13개 호출 전후 비교 동일), 앞 도구들의 정의 해시(`7442b79b…`)는 그대로다. 다만 도구 정의 블록 전체의 바이트는 바뀌므로 배포 뒤 **첫 질의 1회는 도구 정의 접두 캐시가 무효화된다**(이후는 새 접두로 다시 적중한다). 도구를 맨 끝에 붙이는 이유는 앞 도구의 정의 내용과 순서를 고정해 정의 해시 시험이 변경을 잡게 하기 위해서다. 전체 해시는 `bb2f8c4f…` 로 바뀌었고 `test_sells_list` 가 두 값을 모두 고정한다. `claude_runner.OPTIONAL_LOCAL_TOOLS` 에 추가(서버 소스에 정의가 있을 때만 허용).
- **하네스**: `QUEST_HARNESS` 는 994/1000자라 건드리지 않았다(골든 해시 보존). 성장 하네스 끝에 한 문장을 더하고(`지역 퀘스트 경험치로 레벨업까지 남은 %를 말할 때는 local_zone_xp 의 summary 값만 쓰고 몹 사냥 경험치는 포함하지 않았다고 밝힌다`), 상황 하네스의 "경험치 수치는 쓰지 않는다"(`local_level_route` 후보의 xp=null 때문이었다)를 "후보 지역 xp 는 쓰지 않고 지금 지역 경험치는 local_zone_xp 값만 쓴다"로 바꿨다. 퀘스트 범주만 걸린 질문은 도구 설명과 응답의 `must_state`·`summary`가 같은 지시를 한다. `test_categories` 골든은 두 변경을 빼면(성장 문장 제거, 상황 문장 되돌림) 변경 전 해시와 같음을 확인한다.
- `local_level_route` 의 `data_gaps` 첫 줄(XP_GAP)과 `explain` 끝 문장은 "데이터가 없다"에서 "이 응답은 합산하지 않는다, 지역 합계는 local_zone_xp"로 바꿨다(옛 문구가 거짓이 되었다). 다른 필드 바이트는 같다.

### 31.6 한계
몹 처치·탐험 경험치와 버프·휴식 경험치 제외, 경험치 값 없는 퀘스트 제외(합계는 하한), classic 값(997건은 traces 와 겹치지 않는 classic 단독)은 Forever 에서 달라졌을 수 있음 `[미검증]`, 그룹·던전·정예·시작 아이템 필요 퀘스트를 거르지 못함(`questFlags` 미적재), 체인이 지역을 가로지르면 지역 밖 선행은 완료 목록이 있을 때만 충족, 진행 정보가 없으면 상한/하한이 섞임, 최대 레벨 미확인, 레벨업 뒤 남는 %는 모름.
- 응답 캐시: `xpc`/`xpm` 이 있으면 `cache_sig` 가 정확한 값을 쓴다. 답에 정확한 %가 들어가므로 의도한 것이다. 대신 경험치와 무관한 질문도 경험치가 바뀌면 캐시가 갈라져 적중이 줄어든다(같은 지역·직업·레벨대라도 플레이어마다 값이 다르다). 문제가 되면 경험치 질문에만 정확한 값을 쓰도록 좁히는 것이 후속 과제다.

## 32. 던전 보스·몬스터 기술 조사와 `local_dungeon` 보스 사실·몬스터 목록 (사용자 요청 2026-12-04)

요청: "던전 정보 도구에 던전 안에 등장하는 몬스터들의 기술도 데이터로 추가해 달라." 결론부터: **허용된 원천 어디에도 NPC→기술(주문) 연결이 없다**. 그래서 `npc_spells` 같은 표와 빌더는 만들지 않았다(고정할 원천이 없는 표는 지어낸 표가 된다). 구현한 것은 (1) 보스와 몬스터의 이름·레벨·등급·던전 지도 위 위치, (2) 기술이 없다는 사실의 명시와 확인 경로, (3) 하네스 한 문장이다.

### 32.1 조사표 `[관찰]` (2026-12-04, 이 PC)

| 후보 | 확인 방법과 결과 | 몬스터 기술 | 라이선스와 판정(docs/11 19절) |
|---|---|---|---|
| (a) wago DB2 빌드 1.60.1.71139 | 캐시한 `Creature`(189행: 이름·분류·종류·표시 id뿐), `DungeonEncounter`(보스 이름, `MapID`, 순서. NPC id 없음)를 열었다. 헤더 요청 4회(`CreatureSpellData`, `JournalEncounterSection`, `JournalEncounterCreature`는 "Table not found", `CreatureDisplayInfo`는 있으나 모델용). 앞서 `JournalInstance`, `JournalEncounter`도 없음(`data-source-matrix` 3.3절) | **없음** | 허용 원천(19.6 예외). 몬스터 주문은 서버 데이터라 클라이언트 표에 없는 것으로 보인다 |
| (b) forever-db 릴리스 2026.12.03.70 | `forever.json.gz` 최상위 키 80개를 전부 열었다. `npc`는 5칸(이름, 직함, 최소·최대 레벨, 등급). `seen`은 NPC→{아이템 id: …}(키 2,604개가 전부 `items`에 있어 드롭 목격 집계). `ind`는 NPC→숫자 하나(239개 값이 전부 area, 곧 던전·지역 id라 NPC가 나오는 지역 색인이다 `[관찰]`. 주문 연결이 아니라는 결론은 같다). `spf.HostileSpells`(5,542)와 `spf.SpellTargets`(2,333)는 주문 id만 있는 집합이고 NPC 키가 없다. `enc`는 7칸(아탈라리온 등 가라앉은 사원) | **없음** | GPL-3.0(허용). `meta.sourceList`에 vmangos(GPL-2.0-or-later), cmangos(GPL-3.0)가 병합 입력으로 적혀 있지만 산출물에는 몬스터 주문이 없다 |
| (c) QuestieDB 포에버 델타 `e185058` | `src/meta/npcMeta.lua`의 NPC 필드 15개(`name` … `npcFlags`)에 주문 필드가 없다. `foreverNpcDB.lua`의 "spell" 12건은 모두 NPC 이름 글자(예: "Spellbinder") | **없음** | 허용(GPL-3.0 의도, 혼합 단서) |
| (d) 이 저장소 표 | `dungeons.encounters`(DungeonEncounter), `npcs`, `locations`(QuestieDB 인스턴스 위치 `status='instance'`), `spells`·`abilities`(직업 기술)·`spell_effects`. 몬스터와 주문을 잇는 열이 없다 | **없음** | 우리 표 |
| (e) OpenMap 고정 sha `0c8c812` | 같은 커밋의 `DungeonBosses.lua`(12,198 B, MIT)를 새로 잠갔다: 보스가 던전 지도 그림 위 어디인지 | 기술 없음, **위치 있음** | MIT, 허용 원천 안(파일만 추가) |
| (f) wowsims/forever `6d9f826` | `db.json`: `npcs` 949(id, 이름, zoneId), `encounters` 4(시뮬레이션 표적), `spellEffects` 71(주문 효과 종류). NPC→주문 연결 없음 | **없음** | MIT |
| (g) wowdb(azeroth.wiki), 질문별 조회 | 던전 레코드(`get_entity` 경로 `/forever/dungeons/<slug>`)에 보스별 `encounters[].abilities`(주문 id, 이름, 시전 NPC id, 공략 메모)와 구간별 `stages[].trash`(일반 몬스터와 기술 설명)가 있다. 성난불길 협곡 1곳으로 확인: 보스 4명 모두 기술 1~2개씩. 원문 28,692자라 응답이 크다 | **있음(질문마다)** | 기존 허용 방식(질문별 조회)만 가능. 로컬 DB 로 대량 가져오기는 금지(`docs/results/data-source-wowdb.md`: 약관 §4, §8) |
| (h) Wowhead, 에뮬레이터 DB 직접(vmangos·cmangos classic-db) | 받지 않았다 | (있을 수 있음) | 허용 목록에 없고 라이선스·포에버 일치 불명(아래 32.5). 사용자 결정 없이 추가하지 않는다 |
| (i) 갓존슨 설치본 | 설치된 `GodJohnsonGoldBorder` 의 `Dungeon*.lua` 를 겉핥기로 열었고 NPC 기술 표는 보이지 않았다(전수 확인 아님) `[관찰]` | 확인 못 함 | 갓존슨 데이터 가져오기는 허용된 방침(교차 검증 입력). 전수 확인은 후속 |

요청 기록(전부 순차): wago CSV 헤더 4회(UA `wowf-db/1.0 (personal use)`, 2초 간격), wowdb 호출 3회(`search` 1, `get_entity` 2 — 같은 던전 1곳. 두 번째는 키 구조를 보려고 한 번 더 받았다), `gh api` 2회(OpenMap 디렉터리 목록, `DungeonBosses.lua` 원문). 받은 wowdb 원문은 저장소에 두지 않았다.

### 32.2 구현: 보스 위치 표 `dungeon_boss_places` (`tools/wowf_db/openmap.py`)
- 원천: OpenMap `OpenMap/Data/Forever/DungeonBosses.lua`, 기존 고정 커밋 `0c8c812`(같은 sha에서 파일만 추가로 잠금: `SOURCES.lock.json` blob `5122dd90…`, 12,198 B). `pin_openmap`은 파일 목록이 늘면 같은 커밋에서 다시 고정하고 취득일은 그대로 둔다.
- 파서 `parse_bosses`: `ns.MapDungeonBosses = { [인스턴스 mapID] = { ["보스 영어 이름"] = { 층, x, y } } }`를 `api_catalog._Parser`로 읽는다(Lua 실행 없음). 층 1 미만, 비율 0~1 밖, 숫자가 아닌 키는 건너뛰고 사유를 보고한다.
- 표: `dungeon_boss_places(instance_map_id, boss_en, boss_key, floor, x, y, source)`, PK `(instance_map_id, boss_key)`. `boss_key`는 `openmap.norm_name`(소문자, `'s` 제거, 앞의 `the` 제거). `meta.openmap_boss_places_sha`. `apply_boss_places`는 `build --openmap`(전체 build 의 OpenMap 단계 포함) 끝에서 표를 지우고 다시 채운다. DungeonEncounter에 없는 보스는 보고만 한다.
- 의미 `[인용]`: 파일 머리말은 "보스가 던전 지도 그림의 어느 층 어디인지. 층은 OpenMap `DungeonMaps.lua` 층 목록의 번호, x(가로)·y(세로)는 그림 위 0~1 비율. 위치는 게임 안 입력, MoP 클래식과 리테일 모험 안내서(JournalEncounter), 플레이어 제보에서 왔다". 포에버 클라이언트로 확인한 값이 아니다 `[미검증]`. 게임 지도(uiMapID) 좌표가 아니므로 `{m:}` 토큰으로 쓰지 않는다.
- `[관찰]` 2026-12-04 빌드: 153행, 인스턴스 21곳. 던전·레이드 35행의 보스 359명(날개를 공유하는 던전은 날개마다 센 값) 중 200명이 이름으로 맞았다. 맞지 않는 것은 OpenMap 표에 그 지도가 없는 던전(스칼로맨스, 성난불길 협곡, 스톰윈드 지하감옥, 붉은십자군 수도원, 포에버 신규 던전)이거나 보스 이름이 달라서다.

### 32.3 도구 `local_dungeon` 응답 키 (도구 설명·스키마·`LOCAL_PROMPT` 불변)
- 보스별 `level`("25", "27-28"), `rank_ko`(정예, 희귀 정예, 보스), `place{floor, x, y}`: 맞춘 NPC(`npc_ids`)의 `npcs.level_min/max/rank`에서. 9999 같은 포에버 델타 자리표시는 레벨로 쓰지 않는다. 값이 없으면 키를 넣지 않는다. 영어 이름으로 맞춘 근사라는 기존 `loot_note`가 그대로 적용된다. 위치가 하나라도 있으면 `place_note`: 포에버에서 확인되기 전 데이터라고 답에 밝히고, 층 번호와 그림 기준 대략적인 방향(왼쪽·오른쪽, 위·아래)만 말하며, x·y 숫자와 `{m:}` 토큰은 쓰지 않는다. `{m:}` 는 게임 지도(uiMapID) 좌표용이고 이 x·y 는 던전 지도 그림 위 비율이라 토큰으로 바꿀 수 없다.
- `mobs`(최대 12종: 이름, 레벨, 정예 등급), `mobs_total`, `mobs_note`: 던전 지역의 QuestieDB 인스턴스 위치 행(`locations.status='instance'`, spawn `-1,-1`)을 가진 NPC 를 이름별로 묶었다. 던전 지역은 보스 NPC 들의 `zone_id` 최빈값을 먼저 쓰고(검은바위 나락은 `dungeons.map_area_id` 1584 가 아니라 보스 쪽 1585 에 NPC 79명) 없으면 `map_area_id`. 보스(인카운터 NPC id, 그리고 공백 제거 후 같거나 3글자 이내 접미 차이로 앞부분이 같은 이름: `Ras Frostwhisperer`/`Ras Frostwhisper`), 변신 전 보스 NPC(`TRANSFORM_BOSS_NPC_IDS`: 10812 십자군사령관 다스로한), 레벨 없는 행, 개발용 이름(`[PH]`, `Visual`, `Marker` 등)은 뺀다. 던전 레벨대(`level_range`, 없으면 `dungeons.level_min/max`)에서 2레벨 넘게 벗어난 NPC 행(놈리건 "깊은굴일족 복병"에 합산되던 포에버 델타 행 id 217582 레벨 41 등)도 뺀다. 그래도 `mobs_note` 에 "보스·변신 NPC 가 섞일 수 있다"와 레벨 행 제외 기준을 적는다. 날개가 지역을 공유하는 던전(혈투의 전장, 검은바위 첨탑 하층·상층)은 날개를 나누지 못한다. 잇지 못하면 이름을 지어내지 않는다는 `mobs_note`만 준다. 실DB `[관찰]`: 던전·레이드 35행 중 27행에 목록(보강 뒤 몬스터 종수는 스칼로맨스 29→26, 스트라솔름 39→38, 놈리건 28→24 등으로 준다), 보스 359명 중 286명에 레벨.
- `monster_spells`: 항상 "확인된 기술 데이터가 없다: 로컬 DB 에 보스·몬스터 기술 표가 없다. 보스·몬스터 기술을 직접 묻는 질문일 때만 wowdb 던전 레코드(`search kind=dungeon` → `get_entity` 의 `encounters[].abilities`, `stages[].trash`)를 한 번 확인하고(레벨·입구·위치·보스 이름 질문에는 부르지 않는다), 거기에도 없으면 모른다고 답한다. 기술을 지어내지 않는다." 응답의 앞쪽(`source`, `kind` 바로 뒤)에 둔다. 레벨·입구 질문마다 원격을 부르지 않게 "직접 묻는 질문일 때만"으로 한정했고 위치 하네스 문장도 같은 한정을 쓴다.
- 적용 범위: `instance_kind`가 던전·레이드인 행과 OpenMap 항목으로만 답하는 행. 전장·지역 찾기 행(41개)에는 보스·몬스터 키를 넣지 않는다.
- 12KB: 새 키가 늘려도 기존 키(`encounters`, `entrances`)를 `fit()`이 자르지 않도록 `_fit_dungeon_extras`가 몬스터 수 → 보스 위치 → 보스 레벨 순으로 먼저 덜어낸다(덜어낸 몬스터 수는 `mobs_note`에 실제 보인 종수로 적고, `mobs_note` 자체도 한도 계산에 넣는다. 목록을 못 싣는 경우의 안내는 짧은 문장). 실DB `[관찰]`: 던전·레이드 35행 최대 11,973 B(한도 12,288에서 여유 300 B 유지)이고 `truncated` 없음. 보강 전 측정은 최대 12,181 B 였다(앞서 적은 12,170 B 는 틀린 값).
- 사전 조회(`prefetch._trim_for_block`)는 6KB 블록에 맞추려고 `loot`에 더해 `mobs`, `mobs_note`, `mobs_total`, `place_note`, 보스별 `place`를 빼고 `extras_hint`(필요하면 `local_dungeon`을 직접 부른다)를 붙인다. `monster_spells`, 보스 레벨·등급은 남는다. 실DB 76행의 사전 조회 블록은 최대 5,382 B `[관찰]`(보강 전 5,285 B, 앞서 적은 4.9KB 는 틀린 값. 6KB 블록 한도 안).
- 이전 DB(`dungeon_boss_places`, `npcs.level_min`, `locations.status`가 없는 DB)에서도 오류 없이 해당 키만 빠진다. 보스 위치 원본 캐시(`DungeonBosses.lua`)만 없는 작업 폴더에서는 `apply_openmap`이 `boss_places`만 건너뛰고 두 OpenMap 표는 그대로 만든다. 그 폴더에서 `build --openmap`을 한 번 돌리면 파일을 받는다.

### 32.4 하네스와 분류
- `categories.LOCATION_MONSTER_NOTE`(두 문장: 기술을 직접 묻는 질문에서만 `monster_spells` 안내대로 확인한다, 보스 `place` 는 포에버 확인 전 위치라고 밝히고 층과 대략적 방향만 말한다)를 위치 하네스(`LOCATION_HARNESS`, 772자 ≤ 1000)에 더했다. 기본 프롬프트(`LOCAL_PROMPT`, `SYSTEM_PROMPT`)는 그대로라 프롬프트 접두 캐시와 `test_prompt_budget`에 영향이 없다.
- "보스 기술", "몬스터 스킬", "몹이 쓰는 주문" 같은 문장은 전엔 "기술" 낱말 때문에 성장(직업 기술) 범주로만 갔다. `categories.MONSTER_SPELL`(보스·몬스터·몹·정예·쫄 바로 뒤의 기술·스킬·주문·능력("능력치" 제외)·패턴, 사이에 "어떤", "쓰는"만 허용. 같은 문장에 직업명이나 "추천·로테이션·순서·좋아·뭐 써" 같은 플레이어 조언 신호가 있으면 제외) 패턴을 위치 범주에 3점으로 더해 위치 하네스로 보내고 성장(직업 기술) 하네스는 떼고, `prefetch._ability_call`은 이 패턴이면 플레이어 직업 기술 목록 사전 조회를 하지 않는다. 시험: "몹 잡는 스킬 뭐가 좋아", "보스전 스킬 순서", "쫄 사용 스킬 추천", "사냥꾼 몹 기술 뭐 써", "보스 스킬 로테이션 알려줘", "정예 능력치" 같은 플레이어 기술·능력치 문장은 이 패턴에 걸리지 않고, 역량 질문 CSV 198개와 평가 질문 JSON·보고서 줄 8,548개에서 이 패턴에 걸린 문장은 0개 `[관찰]`. 한계 `[관찰]`: 보스 이름만 있고 "보스" 낱말이 없는 문장("에드윈 반클리프 어떤 스킬 써")은 여전히 성장으로 간다. 그 경우 `local_dungeon`을 부르면 `monster_spells` 안내가 나온다.

### 32.5 남은 결정(사용자) — 몬스터 기술을 로컬 DB 에 넣으려면
1. **forever-db 에 요청**: `meta.sourceList`가 vmangos·cmangos 를 병합 입력으로 적고 있으니, 작성자에게 몬스터 주문(creature spell) 내보내기를 요청하는 길. 라이선스는 지금 쓰는 GPL-3.0 범위. 일정은 상대 몫.
2. **에뮬레이터 DB 직접 고정**: cmangos/classic-db(GPL-3.0)나 vmangos(GPL-2.0-or-later)의 크리처 주문 표를 고정 sha 로 받아 `npc_spells`를 만드는 길. 서버 에뮬레이터 DB 라 **클래식 에라** 값이고 포에버 몬스터와 일치하는지는 `[미검증]`(forever-db 병합본과 `npcs` id 겹침으로 일부 대조 가능). GPL-2.0-or-later와 GPL-3.0이 섞여 `NOTICE.md`·배포 고지를 새로 써야 한다. 파일 크기는 확인하지 않았다 `[미검증]`. docs/11 19.1("그 밖의 원천은 계약 개정 없이 추가하지 않는다") 때문에 계약 개정과 사용자 결정이 먼저다.
3. **현행 유지**: 몬스터 기술은 wowdb 던전 레코드 질문별 조회(허용된 방식)로 답한다. 로컬 DB 변경 없음. 위 32.3의 안내가 이 경로로 모델을 보낸다. 응답이 크므로(성난불길 협곡 28.7K자) 필요한 보스 부분만 읽게 하는 것은 후속.
4. 허용하지 않음: Wowhead 등 라이선스가 없는 웹 사이트 전량 수집, wowdb 대량 수집.


## 33. 퀘스트 NPC가 제자리에 없을 때: 조사와 `local_npc_absent` (사용자 요청 2026-12-04, `feat/npc-absent`)

요청: 와린이가 "퀘스트를 걸거나 완료해야 하는 필드 NPC가 자리에 없다"를 어려워한다. 다른 유저의 퀘스트 진행 때문에 NPC가 자리를 비운 경우 이유를 명확히 설명할 수 있어야 한다. 예는 '장군 마커스 조나단'. 제품 원칙(확인된 사실만 말한다)에 맞춰 **확인된 것, 일반론, 모름을 나눠 말하는** 도구와 안내를 만들었다. 표기: `[관찰]` 이 PC에서 확인, `[추정]`, `[미검증]`.

### 33.1 조사 결과: 장군 마커스 조나단(NPC 466) `[관찰]` (2026-12-04 로컬 DB, QuestieDB `e185058`, forever-db `2026.12.03.70`)
| 항목 | 확인된 것 |
|---|---|
| (a) 고정 스폰 | 로컬 DB `locations`는 **한 곳**: 스톰윈드 지도 1453 (69.17, 82.72). 순찰 경로(`waypoints`·`roaming`) **없음**. wowdb(azeroth.wiki) `get_entity`도 위치 한 곳(69.2, 82.7)에 `quests: []`. forever-db `spz`에는 **두 점**이 있다: (69.2, 82.7)와 (63.8, 75.4)(두 점 사이 약 126야드, `ui_map_bounds` 환산). 둘째 점이 어떤 조건의 위치인지는 자료에 없다. |
| (b) 퀘스트 | 시작 121 `스톰윈드로의 전갈`(120의 후속, 레이크샤이어 집정관 솔로몬 심부름). 완료 120 `스톰윈드로의 전갈`, 84377 `암흑 호드의 종말`(렌드의 머리, 완료 NPC가 마커스 조나단 **또는** 단장 마티아스 쇼 332), 95195 `피투성이 휘장`(시작은 아이템 268535). 84377·95195는 포에버 델타(`delta,traces,fixes`)라 `status=community`. 사용자가 말한 "말 거는 퀘스트"가 이 넷 중 어느 것인지는 사용자 확인이 필요하다 `[미검증]`. |
| (c) 퀘스트 텍스트·위키 | QuestieDB 목표 문구와 forever-db `qtext`(120, 121, 137, 95195)에 "자리를 비운다", "이벤트 중", "대기" 같은 서술은 **없다**. 이 저장소 위키(`wiki/`)와 docs에도 없다. 퀘스트 137(영어 이름이 자리표시 `<NYI> <TXT> Stormwind Commendation`)은 forever-db 목표 문구가 "스톰윈드의 장군 마커스 조나단이 엘윈 숲의 추천서를 받는다"는 취지인데 로컬 DB에는 시작·완료 NPC 연결이 없다(자료 공백). |
| 이유 | **로컬·wowdb 어디에도 마커스 조나단이 자리를 비우는 이유는 없다.** 아래 33.2의 이벤트 NPC와 위치가 가까운 사실은 있지만 인과는 자료에 없다. |

마커스 조나단이 어떤 이벤트로 자리를 비우는지는 확인하지 못했다. 사용자가 겪은 현상(퀘스트 단계에 따라 다른 유저의 이벤트로 비움)은 사실일 수 있으나 **이 저장소의 허용 원천으로는 증명도 반증도 못 한다** `[미검증]`. 게임 안 확인이 필요하다(33.6).

### 33.2 이웃 사실: 이벤트 NPC와의 위치 근접 `[관찰]`, 해석은 `[추정]`
- 레지널드 윈저(12580)는 6403 `대단한 가장무도회`(목표 문구: 윈저를 따라가며 보호)의 시작 NPC이고 6402의 완료 NPC이다. 로컬 DB에 **고정 스폰 행이 없다**. 이것은 "이벤트로 나타나는 NPC는 고정 스폰이 없을 수 있다"는 데이터 표현의 실례이다.
- forever-db `spz`: 윈저 (73.6, 91.0)·(64.7, 76.8), 수습기사 로우(17804) (74.2, 90.3)·(70.2, 85.2), 마커스 조나단 (69.2, 82.7)·(63.8, 75.4). 마커스의 둘째 점은 윈저의 둘째 점에서 약 23야드, 마커스의 첫째 점은 로우의 둘째 점에서 약 34야드다. 같은 이벤트에 얽힌 NPC일 수 있다는 **추정**일 뿐이고, `spz`가 무엇을 기록한 점인지(플레이어 관찰 위치 `[추정]`)와 시점·조건은 자료에 없다. 도구는 이것을 사실로 말하지 않는다.

### 33.3 데이터 표현 범위 (d) `[관찰]` 수치
| 표현 | 규모 | 비고 |
|---|---|---|
| 퀘스트 시작·종료 NPC | 2,274명 | |
| 그중 지도 좌표가 있는 고정 스폰이 없는 NPC | 92명 = 스폰 행 자체가 없는 40명(퀘스트 관계 142건)과 던전·인스턴스 안 스폰만 있는 52명(`status=instance`) | 도구는 둘을 가른다(`no_static_spawn`: 행 없음, 이유는 자료 누락인지 소환·이벤트 NPC인지 가르지 못한다 `[미검증]` / `instance_only`: 필드 NPC가 아님) |
| 고정 스폰 행이 둘 이상인 NPC | 50명 | 같은 지도 안 여러 점인지 지도가 다른지는 가르지 않았다 |
| 순찰 경로가 있는 NPC(로밍) | 53명 | 29절. 이 경우만 "경로를 따라 움직인다"를 확인된 이유로 말할 수 있다 |
| forever-db `spz` 점이 우리 점에서 2% 넘게 떨어진 퀘스트 NPC | 166명(마커스 조나단 포함) | 이 조사의 임시 측정(저장소에 스크립트 없음, `consistency.py`와 같은 2% 기준을 퀘스트 NPC에만 적용). 로컬 `locations`에는 적재하지 않았다 |
| forever-db 리스폰 시간 `resp` / 행동 설명 `note` | 각 10개 NPC / 3개 NPC | 사실상 없음 |
| QuestieDB `questFlags`·`specialFlags` | 기본 DB 4,244 퀘스트 중 `questFlags` STAY_ALIVE(비트 1) 6개(647, 1090, 1651, 1699, 1719, 7622), `specialFlags` 비트 2 인 퀘스트 213개(호위 이벤트 6403·4322 포함). 호위 이벤트 6403(66)과 4322(2)는 STAY_ALIVE 비트가 없어 이 비트로 호위 퀘스트를 가를 수 없다 | 고정 sha의 열거형은 `specialFlags`를 0과 1(반복)만 정의하고 비트 2의 뜻은 정의가 없다. 상류 `questMeta.lua` 주석은 "event-gated"라고만 쓴다 `[미검증]`. 로컬 DB에는 이 두 필드를 적재하지 않았다(`repeatable`만) |
| 퀘스트 목표 문구에 호위·보호·따라가기 낱말이 있는 퀘스트 | 178건 | 낱말 일치 수일 뿐 이벤트 퀘스트 수가 아니다 |

결론: **"퀘스트 단계에 따라 NPC가 이동·스폰 변경·연출한다"를 NPC 단위로 표현한 필드는 확인된 원천에 없다.** 표현이 있는 것은 순찰 경로뿐이다. 그래서 이유를 데이터로 설명할 수 있는 NPC는 53명이고 나머지는 "모른다"가 정직한 답이다.

### 33.4 구현: 도구 `local_npc_absent(id|name, quest?)` (`TOOLS` 맨 끝)
- 새 원천도 새 표도 없다. 기존 `locations`, `roaming`, `quests`(시작·종료), `quest_objective_npcs`만 읽는다(옛 DB에는 해당 표가 없어도 동작).
- 응답 키(기존 도구와 같은 `source`, `kind`, 진영 필터 뒤): `npc`, `spawn`(`count`, 지도별 `maps`와 단서 `note`: 한 곳이면 "다른 상황에서도 같은 자리인지는 자료에 없다", 여러 곳이면 "어느 때 어디인지는 자료에 없다", 행이 없으면 `no_static_spawn`과 `[미검증]`, 인스턴스 안뿐이면 `instance_only`), `patrol`(`roaming` NPC만. `route`는 29절과 같다), `quests`(요청한 `quest`가 먼저, 최대 8. `role` start/end/both, 목표 문구 140자, 델타 유래면 `status:community`, 같은 퀘스트의 **다른 시작·완료 NPC `alternates`**), `requested_quest`(요청 퀘스트가 이 NPC의 시작·완료로 기록돼 있는지), `objective_links`(이 NPC가 퀘스트 목표 NPC인 경우), `confirmed_reasons`, `unknown`, `general_causes`, `try_general`, `must_state`, `limits`.
- **확인된 이유(`confirmed_reasons`)는 순찰 경로 자료가 있을 때 `patrol` 하나뿐이다.** 그 밖의 이유는 비어 있고, 이벤트·호위·연출·리스폰·단계별 스폰은 `unknown`(4항목)에 "모른다"로 있다. `general_causes`는 "일반론: 이 NPC에 대해 확인된 것이 아니다" 라벨과 일반 규칙 4문장이다. 시험이 확인 필드(`confirmed_reasons`, `patrol`, `quests`)에 '이벤트·연출·호위·리스폰' 낱말이 새어 들어가지 않음을 고정한다(`spawn.note`는 "자료에 없다"는 단서 문장이다).
- `TOOLS` 정의: 맨 끝에 붙여 앞 도구 정의 바이트는 그대로다(앞 두 해시 `7442b79b…`, `bb2f8c4f…` 불변, 전체 해시 `28f08881…`). `test_sells_list`가 세 해시를 고정한다. 새 도구가 늘면 해시 상수와 `TOOLS[-1]`을 확인하는 시험 5곳(`test_sells_list`, `test_roaming_tools`, `test_pvp_rank`, `test_tool_output`, `test_zone_xp`)을 함께 고친다. 배포 뒤 첫 질의 1회는 도구 블록 접두 캐시가 무효화된다(docs/28).
- 하네스: 범주 모듈(`QUEST_HARNESS` 994/1000자)은 건드리지 않았다. `categories.npc_absent_signal`이 켜질 때만 `ABSENT_NOTICE`(약 300자)를 `harness_for` 끝에 붙인다. 신호는 부재 표현(자리를 비웠다·어디 갔다/간·안 보인다·안 나타난다·사라졌다·~이/가 없다)과 **주어가 NPC로 읽힐 때**의 조합이다: ① 질문에 NPC·에게/한테·말 걸기·대화 낱말, ② 부재 표현 앞에 직함(상인, 길드장, 장군 등), ③ 주격 조사나 '어디 갔다' 앞에 낱말 둘 이상의 이름(마커스 조나단이). 주어가 아이템·보상·목록·창·캐릭터 같은 물건이거나 친구·파티원이면 켜지 않는다. 호칭만 있는 사용자 문장("장군 마커스 조나단이 없어요")도 켜지고, 위치 질문("마커스 조나단 어디 있어?")과 평가 문항 156개·일상 문장 40개는 켜지지 않는다(시험이 고정). 범위 밖 고지가 함께 있으면 그 앞에 오고 `SCOPE_NOTICE`가 계속 맨 끝이다. 물품·장소·시스템 낱말 끝말 목록(`_NOT_NPC`: 물약·광맥·입구·포인트·광역기·정령·던전·재료·길·장소·상자 등), 내 소유 표지(우리·내·제), 앞 낱말이 물품·몬스터인 명사구(해골 기사, 마나 물약)는 제외한다. 질문에 NPC가 명시돼 있으면 "사람" 같은 일반 사람 낱말은 제외어에서 뺀다. "~이 없어요"는 문장 끝일 때만 센다(설명문 오탐 방지). 저장소 json 한국어 문장 2천여 개, 평가 문항 156개, 일상 문장 40개에서 켜지는 것은 0건이다(시험). `[한계]` 목록 기반 휴리스틱이라 완전하지 않다. 미탐: 한 단어 이름 + 퀘스트 낱말 없음("렉사르가 자리를 비웠어요")은 물건·사람과 가를 근거가 없어 켜지지 않고, "~이 없어요" 뒤에 말이 더 붙은 문장("장군 마커스 조나단이 없어요 어떡하죠")도 켜지지 않는다. 낱말 목록에 없는 물품·장소 명사구("은빛 열매가 안 보여요" 류)는 낱말 둘 이상 이름으로 읽혀 오탐이 될 수 있다. 신호가 틀려도 비용은 하네스 문장 300자 추가뿐이고 도구 호출은 모델이 정한다. 러너 허용 목록(`OPTIONAL_LOCAL_TOOLS`)에 이름을 더했다.
- 응답 세부: 순찰 자료가 없는 NPC에는 `general_causes`의 순찰 항목을 내지 않는다. 이름이 여러 NPC에 맞아 하나를 골랐으면(`candidates` 있음) `must_state` 앞에 "여러 NPC가 이름에 일치해 하나를 골랐다. 이름이 맞는지 확인한다."를 붙인다. 진영은 `local_npc` 와 같은 규약이다: id 로 부른 반대 진영 NPC도 제외하지 않고 `npc.faction`·`npc.opposite_faction` 으로 표기하며(`_mark`), 시작·완료 퀘스트와 대체 NPC 는 반대 진영 전용이면 뺀다.
- 애드온(`dev/WowAsk`)·대시보드 서식은 바꾸지 않았다.

### 33.5 답 구조와 예(마커스 조나단, 도구 응답이 위 33.1과 같을 때)
확인된 것 / 일반론 / 모르는 것을 나눈다.
> 확인된 것: 장군 마커스 조나단은 스톰윈드에 고정 위치가 한 곳 기록돼 있고, 순찰 경로 자료는 없습니다. 지금 하려는 `암흑 호드의 종말`은 같은 퀘스트를 단장 마티아스 쇼에게도 완료할 수 있다고 기록돼 있습니다(포에버 확인 전 커뮤니티 집계).
> 일반론: 일반적으로 다른 플레이어가 진행 중인 이벤트·호위·연출 퀘스트에 NPC가 참여하면 잠시 자리를 비울 수 있고, 끝나면 돌아오거나 리스폰을 기다립니다. 이 NPC가 그런 이유인지는 아닌지도 확인된 자료에 없습니다.
> 모르는 것: 마커스 조나단이 자리를 비우는 이유, 시각·조건, 복귀 시간. 잠시 기다린 뒤 다시 말을 걸어 보세요.

자료가 있는 순찰 NPC(예: 니코바 라스콜 1721)는 `patrol`을 확인된 이유로 말하고 29절의 순환·왕복 설명을 쓴다. 고정 스폰이 없는 NPC(예: 레지널드 윈저)는 "이 NPC는 고정 위치가 기록돼 있지 않다. 이벤트나 소환 NPC일 수 있다 `[미검증]`"로 끝낸다.

### 33.6 알려진 한계와 `[미검증]` 목록(게임 안 확인 필요)
1. 마커스 조나단이 어떤 퀘스트 단계, 어떤 다른 유저 행동으로 자리를 비우는지, 복귀 방식(리스폰·대기). 사용자가 겪은 퀘스트가 120·121·84377·95195 중 무엇인지.
2. forever-db `spz` 둘째 점 (63.8, 75.4)이 무엇의 위치인지, 윈저 이벤트와 관계가 있는지(33.2).
3. 84377의 완료 NPC가 포에버에서 실제로 마커스 조나단과 마티아스 쇼 둘 다 가능한지(`alternates`는 DB 기록이다).
4. 고정 스폰이 없는 퀘스트 NPC 40명이 이벤트·소환 NPC인지 자료 누락인지.
5. 퀘스트 137의 완료 NPC 연결 누락(33.1(c)).
6. 도구가 말하는 "순찰이라 자리에 없다"는 경로 데이터 기준이라 정확한 시각 위치는 알 수 없다(29절 한계 그대로).

### 33.7 남은 결정(원천 후보와 라이선스)
- **후보 A: `questFlags`·`specialFlags`를 `quests`에 적재**(같은 QuestieDB 고정 sha, 라이선스 변동 없음). 호위형(STAY_ALIVE)과 비트 2 퀘스트를 표시할 수 있다. 다만 비트 2의 뜻이 고정 원천에 정의되지 않아 CMaNGOS 문서 등 별도 확인이 필요하고, 마커스 조나단의 퀘스트(120·121·84377·95195)에는 어느 쪽도 해당하지 않는다 `[관찰]`. 그래서 이번에는 적재하지 않았다.
- **후보 B: forever-db `spz` 보조 점을 로컬 DB에 적재**(forever-db GPL-3.0, 이미 가져오는 원천). 마커스 조나단의 둘째 점이 도구에 나올 수 있으나 점의 의미를 모르는 채 "다른 자리"로 오독될 위험이 있다. 의미 확인 전에는 권하지 않는다.
- **후보 C: 외부 원천(Wowhead, 에뮬레이터 DB 직접, 위키 대량 수집)**: NPC 스크립트·이벤트 정보의 가능성이 있으나 라이선스·약관 문제로 **사용자 결정 전에는 쓰지 않는다**(`results/data-source-matrix.md`). 질문별 wowdb 조회는 허용된 방식이며 이번 조사에서 `search` 1회, `get_entity` 1회만 썼다(요약만 남기고 원문은 저장소에 두지 않았다).
- **후보 D: 게임 안 관찰**: 사용자가 만난 상황을 관찰로 남기면 위키 페이지(`wiki/`)에 `unverified` 사실로 기록해 도구가 읽게 할 수 있다(13절 위키 chain 블록과 같은 방식은 NPC 부재용으로는 아직 없다).

## 34. 전문기술 숙련 단계 상한(150 이상) 질문: 단계 습득 정보와 `local_recipe_range` (사용자 보고 2026-12-04, `feat/profession-tiers`)

### 34.1 사건과 원인 분석
거래 채널 질문 "응급치료 숙련 150이상 올리는곳"을 와스크에 두 번 물었다(질의 wF5yY4-1, wF5yY4-2, `data/ask/queries.jsonl`). 둘 다 1~150 구간까지만 답하고 두 번째는 "150을 넘긴 뒤의 다음 단계(전문, 숙련도 225, 퀘스트 필요)는 확인된 범위 밖"이라 끝냈다. 호출한 도구는 `local_catalog(kind=trainer)`, `local_ability`(0건 오류), `local_recipe(profession)`, `wiki_search` 2회였다. `[관찰]`

| 도구 | 응답에 있던 것 | 150 이후가 끊긴 지점 |
|---|---|---|
| `local_recipe(profession=응급치료)` 5.6KB | 제작법 32건 전부(315까지), `training_ranks` 세 단계 | 숙련(Expert) 행은 책 아이템 id 만 있고 판매 NPC·위치가 없었다. 전문(Artisan) 행은 퀘스트 이름만 있고 시작 NPC·위치·요구 레벨이 없었다. 단계별 최대 숙련도(150/225/300)도 없었다. 재료 칸이 목록에 없어 "재료 확인 못 함"이 나왔다 |
| `local_catalog(trainer)` | 교관 목록과 같은 `training_ranks` | 위와 같다 |
| `local_ability` | 0건 오류(전문기술은 주문 랭크 표에 없다) | 정상 동작. 오류 문구가 `local_recipe` 로 안내한다 |
| 하네스 | `PROFESSION_HARNESS` 에 "확인된 범위 밖" 문구는 없다 | 그 말은 모델이 책 판매처·퀘스트 시작 NPC 를 응답에서 못 찾고 만든 문장이다. 숙련 상한 질문 답 구조를 알려 주는 문장이 없었다 |

같은 점검에서 찾은 별개의 결함: 긴 전문기술은 `local_recipe(profession)` 목록이 `fit()`(12KB, 긴 목록을 반씩 자름)에 걸려 **높은 숙련 구간이 통째로 잘린다**. 응급치료(32건)는 안 잘리지만 대장기술은 507건 중 SQL `LIMIT 400` 뒤 50건만 남아 trivial_low 85에서 끝났고, 가죽세공 75, 재봉술 80, 연금술 145, 기계공학 165, 요리·마법부여 175에서 끊긴다. 150 이상 질문에는 이 도구 목록이 쓸모가 없다. `[관찰]` (2026-12-04, 작업 폴더 DB)

### 34.2 원천 조사: 데이터는 이미 로컬 DB 에 있었다 (분기 A)
| 항목 | 원천 | 값 `[관찰]` | 교차 확인 |
|---|---|---|---|
| 숙련 단계 습득 조건 | `profession_spells`(What's Training, MIT) | 응급치료 수습 요구 숙련 50(교관 5실버), 숙련 125(책), 전문 225·레벨 35(퀘스트) | 클라이언트 주문 설명(`spells.description_ko`): 수습 150, 숙련 225, 전문 300으로 증가 |
| 숙련 책 | `items` 16084 고급 응급치료서(QuestieDB 기본), `required_skill_rank` 125, 구매가 1골드 | 판매 NPC 2805 데네브 워커(얼라이언스, 아라시 고원 26.97, 58.83), 13476 발라이 로크웨인(호드, 먼지진흙 습지대 36.49, 30.36) | `items.vendors`, `profession_spells.vendors`, `fdb_vendor_items`(forever-db) 세 곳 일치 |
| 전문 퀘스트 | `quests` 6624(얼라이언스), 6622(호드), 이름 "응급 치료"(Triage), 최소 레벨 35 | 시작 NPC 12939 의사 구스타프 밴하우젠(먼지진흙 습지대 67.76, 48.97), 12920 의사 그레고리 빅터(아라시 고원 73.41, 36.89) | `profession_spells.quests` 와 `quests.starters` 일치 |
| 150~315 제작법 | `recipes` | 비단 붕대 150~210(비단 천 1), 두꺼운 비단 붕대 180~240(비단 천 2, 도안 16112), 마법 붕대 210~270(마법 천 1, 도안 16113), 두꺼운 마법 붕대 240~300, 룬매듭 붕대 260~320 등 | 도안 16112·16113 판매 NPC 도 2805, 13476 |

사용자가 붙여 준 구글 AI 개요(`[미검증]` 참고용)와의 대조: 데네브 워커 27.0, 58.8 일치, 발라이 로크웨인 36.4, 30.4(DB 36.49, 30.36으로 소수 첫째 자리만 다름), 구스타프 밴하우젠 67.8, 49.0 일치, 그레고리 빅터 아라시 고원 일치(개요는 좌표 없음). 하위 지역 이름은 `areas` 에 있다: 스트롬가드 요새(id 324, 상위 아라시 고원 45), 해머폴(321, 상위 45), 담쟁이 마을(496, 상위 먼지진흙 습지대 15), 테라모어 섬(513, 상위 15) `[관찰]`. 다만 NPC 위치 행(`locations`)은 상위 지역 id(45, 15)와 좌표만 갖고 하위 지역 연결이 없어, 데네브 워커가 스트롬가드 요새 안인지, 발라이 로크웨인이 담쟁이 마을인지는 DB 로 확인되지 않는다 `[미검증]`. 퀘스트 6623·6625 목표문은 해머폴, 테라모어를 목적지로 적는다(34.2 끝의 후속 퀘스트). "책을 가방에서 우클릭으로 사용", "대도시 상급자에게서는 배울 수 없다"는 DB 에 없는 서술이다(후자는 숙련 행 `sources` 가 `["vendor"]`뿐이라 모순은 없다). 추천 제작 순서의 "몇 개 만들어야 오르는가"는 어느 원천에도 없다(숙련 올림 확률 표 없음) `[미검증]`.

원천 간 충돌 또는 공백(`[관찰]`, 어느 쪽도 고르지 않았다):
- 전문 단계 책 16085 "전문 응급치료서"(forever-db 행)는 도안 표(`recipes.taught_by_items`)에서 주문 10846을 가르치는 아이템으로 나오지만, 판매 NPC 도 퀘스트 보상 연결도 DB 에 없다(`quests.reward_items` 6624·6622는 빈 목록, 시작 때 받는 퀘스트 아이템 16991 응급 붕대만 있다). What's Training 은 같은 단계를 "퀘스트"로 적는다. 그래서 응답은 `book_item`(책 이름)만 주고 입수처는 모른다고 적는다.
- 클라이언트 문구가 섞여 있다. 고급 응급치료서 효과문은 "전문 응급치료사가 되는 법을 배웁니다"인데 이 책은 숙련(Expert) 단계 책이고, 전문(Artisan) 단계는 다른 책이다. 교관 부제도 "전문 응급치료사"다. 사용자가 "숙련"(숙련도 수치)과 "숙련 단계"를 섞어 말하는 원인일 수 있다.
- 전문 단계 후속 퀘스트가 DB 에 있다 `[관찰]`. 6625 "얼라이언스 응급의학회"(시작 NPC 5150 니사 파이어스톤, 아이언포지 55.09, 58.26, 부제 "전문 응급치료사"인 응급치료 교관, 완료 NPC 12939, 목표문 "먼지진흙 습지대에 있는 테라모어로 가서 … 의사 구스타프 밴하우젠과 대화")와 6623 "호드 응급의학회"(시작 NPC 3373 아르녹, 1454 지도 34.18, 84.58, 완료 NPC 12920, 목표문 "아라시 고원에 있는 해머폴로 가서 … 의사 그레고리 빅터와 대화"). `quests.next_quest` 가 6625→6624, 6623→6622 로 이어지지만 6624·6622 의 `pre_quest_single/group` 은 비어 있어 **앞 퀘스트가 필수인지는 모른다**. 따라서 응답은 `training_ranks[].quests[].preceded_by`(앞 퀘스트, 시작 NPC·위치·목표문 첫 문장)로 사실만 주고 필수라고 단정하지 않는다(`preceded_by_note`). 요리 6610, 낚시 6607 에는 앞 퀘스트가 없다.
- 낚시는 수습·전문 주문 설명에 최대 숙련도 문구가 없다(숙련 단계는 책 효과문 225). 이 경우 `skill_cap` 키를 넣지 않는다.

### 34.3 구현
1. `local_recipe(profession)`·`local_catalog(trainer)` 의 `training_ranks` 행 확장(기존 키 불변, 새 키만 추가):
   - `skill_cap`: 그 단계를 배운 뒤 최대 숙련도. 클라이언트 주문 설명의 "최대 숙련도가 N으로 증가"를 읽는다(코드에 150/225/300을 적지 않았다). 설명에 없으면 책 아이템 효과문을 보고, 둘 다 없으면 키를 넣지 않는다.
   - `vendors`: 단계 책 판매 NPC(`npc`, 이름, `loc`, 진영). 진영이 정해져 있으면 반대 진영 NPC 는 뺀다. `teach_item.buy_price_text`(구매가).
   - `quests[]`: 이름·진영에 `level`, `min_level`, `starters`(시작 NPC, 위치, 부제 `title`), `preceded_by`(`next_quest` 로 이어지는 앞 퀘스트와 `preceded_by_note`, 필수 여부는 모른다고 표시)를 더했다. `book_item`: 도안 표의 책(입수처 미확인). 퀘스트와 책이 함께 있는 행에는 `note`(책이 필요하다고 단정하지 않는다).
   - `training_note` 끝에 `TIER_NOTE`(skill_cap 의미, 입수처 표에 없는 단계는 모른다고 말하기)를 붙였다. `local_recipe(name)` 의 `learn.vendors` 에도 `loc` 를 더했다.
   - 긴 목록(40건 초과)은 `recipes` 에서 재료를 빼고 `range_hint` 를 붙인다. 40건 이하는 `reagents`([아이템 id, 개수])를 싣는다.
2. 새 도구 `local_recipe_range(profession, skill_from?, skill_to?, faction/race/class)`(TOOLS 맨 끝, `local_zone_xp` 다음). 전체 단계 표와 그 숙련 구간(`trivial_high > skill_from` 이고 `trivial_low <= skill_to`, 기본 폭 75)의 제작법을 trivial_low 순으로 준다. 한 줄에 재료, 도안 습득 숙련(`learn_skill_rank`), 도안 아이템 id. 응답은 12KB 안에 들도록 12KB 에서 단계 표·머리말을 뺀 바이트만큼 낮은 쪽부터 채우고(`fit()` 이 목록을 반씩 자르면 커서와 어긋나므로 본문 크기를 재서 맞추고, 그래도 잘리면 더 줄여 다시 만든다) 잘리면 `truncated`, `omitted`, `next_cursor` 를 준다. 이어 부르기는 **같은 skill_from·skill_to 에 `cursor=next_cursor`**(`trivial_low:spell_id`, 정렬 키 `(trivial_low, spell_id)`)다. 처음 만든 `next_skill_from` 방식은 `trivial_high > skill_from` 이 겹쳐 같은 쪽이 반복되거나(재봉술 150이 163건 중 40건에서 멈춤) 한 점짜리(`trivial_low = trivial_high`) 제작법이 빠졌다(독립 검수). 지금은 매 호출 새 행이 앞으로만 가고 누락·중복이 없다. 한 점짜리는 `skill_from` 이상이면 구간에 든다. `skill_to` 기본값은 `min(skill_from+75, 450)`, `skill_from: null` 은 0 으로 본다. 원천에 완전히 같은 행이 겹쳐 있어(흑요석 약탈자 1213492, 대장기술) `DISTINCT` 로 한 번만 센다. 이어 받는 쪽 응답에는 단계 표를 다시 싣지 않는다. 응답 크기 실측 최대 11,240B(12개 전문기술 × 진영 필터 3종 × 시작 숙련 25 단위 첫 쪽, `local_recipe`·`local_catalog(trainer)` 포함). 옛 DB 호환: `npcs`, `locations`, `quests`, `spells` 표나 `recipes.taught_by_items`, `quests` 열이 없으면 그 키만 빠지고 오류 없이 동작한다.
3. 하네스: `categories.PROFESSION_TIER_NOTE` 한 문장(새 문장 269자, 전문기술 하네스 전체 372자 ≤ 1000). 숙련 상한 질문은 `local_recipe_range` 로 읽고, 내 상태 기준 경로와 상태와 무관한 전체 경로(수습, 숙련 습득, 전문 습득, 그 뒤 구간)를 구분하며, 판매·시작 NPC 위치는 도구 값이 있으면 쓰고, 확인된 값·일반 규칙(숙련도는 단계 상한에서 멈춘다)·모르는 것(책과 퀘스트의 관계, 표에 없는 입수처)을 나눠 쓰고 모르는 것을 단정하지 않게 한다. 전문 단계 행에 `quests` 와 `book_item` 이 함께 있으면 행의 `note` 가 "책이 필요하다고 단정하지 않는다"를 적는다. 단계 숫자는 문장에 적지 않았다. 범주 골든은 이 문장을 빼고 비교한다(골든 파일 불변).
4. TOOLS 캐시: 새 도구는 끝에만 붙었다. TOOLS 순서는 …, `local_zone_xp`, `local_npc_absent`(33절), `local_recipe_range`. 앞 도구 정의 해시 `7442b79b…`(zone_xp 전), `bb2f8c4f…`(zone_xp 포함), `28f08881…`(npc_absent 포함)는 그대로이고 커서 인자까지 반영한 전체 해시 `8d06958b…`가 새로 고정됐다(`test_sells_list`). 배포 뒤 첫 질의 1회는 도구 블록이 달라 접두 캐시가 무효화된다. `claude_runner.OPTIONAL_LOCAL_TOOLS` 에 `local_npc_absent`, `local_recipe_range` 순으로 등록. 33절의 신호 고지(`ABSENT_NOTICE`, 끝에 덧붙임)와 이 문장은 서로 독립이고 함께 붙어도 각각 한 번이다(`test_profession_tiers.HarnessInteraction`).

5. 자동 링크: `autolink.harvest_local` 이 `kind=recipe_range` 와 새 키(`training_ranks[].vendors`, `quests[].starters`, `preceded_by`, `book_item`, `recipes[].taught_by_items`)에서 NPC(`g:`, 위치 포함)·퀘스트·아이템을 수집한다. 반대 진영 NPC 는 도구가 이미 걸러 수집되지 않는다(`test_autolink`).

### 34.4 시험
`test_profession_tiers.py`(27건, 실제 DB 시험 포함, DB 가 없으면 그 건만 건너뜀): 합성 DB(커서로 끝까지 이으면 SQL 건수와 같고 중복 0·매 호출 전진, 한 점짜리 포함, `skill_from` null·449, 앞 퀘스트, 책·퀘스트 note, 표·열이 빠진 옛 DB 8종, 단계 상한, 책 판매 NPC 진영 필터와 위치, 전문 퀘스트 시작 NPC, 낚시 책 효과문 대체, 원천에 없는 상한은 키 없음, 구간 창, 긴 목록이 150 앞에서 잘리는 원인 재현과 새 도구의 150 이상 응답, 이어 부르기, 잘못된 인자, 예전 DB), 로컬 DB 가 있으면 실제 값(읽기 전용, 응급치료 양 진영, 요리·낚시·여섯 제작 전문기술의 150~225)과 모든 응답 12KB 이하. 기존 `test_categories`, `test_prompt_budget`, `test_sells_list`, `test_profession_training`, `test_local_mcp` 등 전체 통과.

### 34.5 같은 질문의 도구 응답 요지 (모델 답이 아니라 도구가 주는 것)
- 확인(DB 값): 수습 교관 5실버·요구 50·최대 150, 숙련은 고급 응급치료서(1골드)로 요구 125·최대 225, 판매 NPC·위치(진영별), 전문은 요구 225·레벨 35·퀘스트 "응급 치료"(시작 NPC·위치·최소 레벨 35)·최대 300, 150~300 구간 제작법과 재료·도안 판매처.
- 일반론 `[일반론]`: 숙련도가 현재 단계 상한에서 멈추고 다음 단계를 배워야 오른다는 규칙. 도구는 `skill_cap` 으로 근거를 준다.
- 모름: 전문 단계 책 입수처(퀘스트 보상 여부)와 책·퀘스트의 관계, 앞 퀘스트(응급의학회)가 필수인지, 제작 몇 개로 오르는가, NPC 가 어느 하위 지역(스트롬가드 요새 등) 안인지.

### 34.6 남은 결정과 게임 안 확인 `[미검증]`
1. 전문(Artisan) 책 입수처: 퀘스트 보상인지, 판매인지 forever-db 작성자에게 요청하거나 게임에서 확인. 독립 확인 `[관찰]`: forever-db `forever.json.gz`(2026.12.03.70)의 퀘스트 보상 표 `qrw` 는 6622, 6624, 6623, 6625 모두 `[0, 금액, None, None]`(6622·6624 3900, 6623·6625 950)이라 아이템 보상이 없다. 이 후보 원천은 이미 소진됐다. 남은 후보: QuestieDB 포에버 델타(`Base + Traces + Fixes`, 라이선스는 "GPL-3.0 의도, 혼합 기여자 라이선스 단서", 3절), 게임 안 확인. 결정 전까지 응답은 모른다고 답한다.
2. 게임 안 확인 목록: (a) 고급 응급치료서 판매 NPC 두 명의 위치와 가격 1골드, (b) 책을 사용(우클릭)하면 최대 숙련도 225로 열리는지, (c) 전문 퀘스트 최소 레벨 35와 시작 NPC 위치, (d) 퀘스트 완료 뒤 전문 단계가 자동으로 열리는지 책을 따로 읽는지, (e) 낚시 수습·전문 단계의 최대 숙련도 값, (f) 대도시 상급자 교관에게서 숙련 단계를 못 배운다는 것(주의: 아이언포지 교관 5150, 1454 지도 교관 3373 은 전문 단계 후속 퀘스트 6625·6623 을 시작하는 NPC 라고 DB 에 있다. "교관에게서 배울 수 없다"와 "교관이 퀘스트를 시작한다"는 양립하며, 후속 퀘스트가 전문 단계에 필수인지는 (g)에서 본다), (g) 응급의학회 퀘스트(6625·6623)를 먼저 해야 6624·6622 를 받을 수 있는지.
3. 하위 지역 이름은 `areas` 에 있지만 NPC 좌표→하위 지역 연결이 없다. 지금은 상위 지역 이름과 좌표로만 안내한다. 연결하려면 지역 경계 자료(예: OpenMap)가 필요하다(후보, 미조사).

## 35. 기반 데이터와 포에버가 다른 곳: 위키 포에버 차이 메모 `forever_notes`와 도구 응답 `forever_note` (사용자 보고 2026-12-05, `feat/forever-diffs`)

이 절의 목적: 기반 데이터(클래식 기반)와 포에버가 다른 곳을 위키로 계속 비교해 채우고, 찾은 차이를 도구 응답으로 자동 전달해 정합성을 높인다. 지속 작업 정의는 `docs/13-backlog.md`, 항목 작성법과 비교 현황은 `wiki/README.md`, `wiki/guides/forever-differences.md` 다.

### 35.1 보고와 조사 결과
사용자 보고: 31레벨 퀘스트 "국왕 알현"(396)에서 와스크 답이 보고서를 국왕 바리안 린에게 전달한다고 했다. 사용자는 포에버에서는 여군주 카트리나(DB 표기 카트라나)가 받는다고 했고, 이 퀘스트는 다른 사람이 진행 중이면 진행할 수 없었다고 했다. 클래식 자료(인벤)가 바리안 린이라고 한다는 점도 전했다.

| 질문 | 확인 `[관찰]` | 원천 |
|---|---|---|
| 396 완료 NPC | NPC 1749 여군주 카트라나 프레스톨(Lady Katrana Prestor) 하나. 스톰윈드 왕궁 80.1, 38.17. NPC 1749 의 `quest_ends` 는 396 | 로컬 DB `quests.enders`, forever-db 2026.12.03.70 `qe["396"] = ["c1749"]`, QuestieDB e185058 `foreverQuestDB.lua` `[396]` 완료 `{{1749}}`. 셋 모두 `origin: base`, 포에버 델타·트레이스 변경 없음. **세 원천은 독립 확인이 아니다**(로컬 DB 는 QuestieDB 로 만들었고 forever-db `sourceList` 에도 questie 가 있다) |
| 목표문 | "국왕 바리안 린에게 … 보고서를 전달" (한국어, 영어 모두). 국왕 바리안 린은 NPC 11699 이고 396 의 시작·완료 NPC 가 아니다 | 같은 세 곳 |
| forever-db 완료 대사 | `qtext["396"].c`: 화자가 국왕이 외교 임무로 자리를 비워 직접 보상을 주지 못한다고 말한다(요지만 정리, 대사 미복사) | forever-db 2026.12.03.70 |
| 클래식 기준 자료 | 인벤 퀘스트 DB 396 의 공략정보 설명: 국왕은 외교 업무로 부재중이라 여군주 카트라나 프레스톨에게 보고하면 완료된다. 같은 페이지의 목표 문장은 국왕 바리안 린 | 2026-12-05 접근(웹 요약 도구가 준 문장, 원문 대조 안 함) |
| 질의 기록 한 건의 답 | 이 퀘스트를 물은 건은 prefetch 한 `local_quest`·`player_state` 만 근거로 하고 "목표 문구와 NPC 이름이 다르니 완료 대화 시 확인"이라고 답한다. 옳은 답의 근거는 로컬 DB 완료 NPC | `data/ask/queries.jsonl` |

따라서 **불일치는 포에버에서만 생긴 것이 아니라 목표문 표기와 완료 NPC 데이터 사이**에 있고 기반 자료에도 있다. 포에버에서 완료 NPC 가 바뀌었다는 근거는 찾지 못했다 `[미검증]`. 이 퀘스트의 사용자 설명(카트라나가 받는다)은 로컬 DB 값과 같다.

"다른 사람이 진행 중이라 진행할 수 없다"는 원천에서 확인하지 못했다. forever-db 에서 퀘스트 396, NPC 1749 에 해당하는 `qinfo`, `qmiss`, `qgreet`, `note`, `resp`, `enc`, `legacy`, `nyi` 항목이 없고 QuestieDB 포에버 보정(`src/corrections/Forever`)에는 실효(적용되는) 항목이 없고 `foreverQuestRelationTraces.lua:1920` 에 주석 처리된 396 선행 추정만 있다. 사용자 인게임 관찰 한 건(2026-12-05)이라 `unverified` 로 적었다. wowdb 레코드는 이 작업에서 조회하지 못했고 로컬 캐시에도 없다 `[미검증]`.

### 35.2 선례와의 관계
- 값을 바꾸는 선례: `override_policy.json`(클라이언트 값 우선, 감사 표 `value_overrides`, 19절)과 `quest_reward_links.json`(사용자 승인 보상 연결, 첫 항목 하이잘 우편 가방). 이들은 **기반 데이터의 값을 고치고** 감사 행을 남긴다.
- 이번 구조는 값을 고치지 않는다. 396 의 완료 NPC 데이터는 이미 맞고 틀린 쪽은 목표문 문장이라, 원천 문자열을 보존하고 메모를 덧붙인다. 값 교정이 필요한 항목이 생기면 위의 정책 경로(사용자 승인, 감사 표)로 따로 처리한다.
- 위키 관리: 13절 `chain` 블록과 같은 방식이다(위키 페이지의 구조화 펜스 → `curated.py` 와 같은 단계에서 SQLite 로, 검사는 `wiki.py`). NPC 가 자리에 없는 질문의 일반론은 33절 `local_npc_absent` 가 이미 준다. 이 메모는 그 일반론에 이 NPC 의 관찰 한 건을 더한다.

### 35.3 구조
```
wiki/guides/forever-differences.md 의 ```forever JSON 목록
  └ wiki.py validate_forever (id 고유, refs, text ≤ 300자, status 열거형, source_idx 범위, 모르는 필드 거부)
     └ tools/wowf_db/forever_notes.py collect/write  ─  curated.apply 와 같은 트랜잭션(build --curated, 일반 build 마지막 단계)
        └ local.sqlite forever_notes ─ local_mcp.LocalServer._forever_attach (tools/call 응답 후처리) ─ 응답 맨 끝 forever_note
```
- 표 `forever_notes(note_id, kind, id, ord, note, status, source, page)`. 기본 키 `(note_id, kind, id)`. 항목 하나가 대상 여러 개(`refs`)를 가지면 대상마다 한 행이다. `source` 는 `sources` 항목의 `title (accessed)` 를 `; ` 로 이은 문자열.
- 도구 응답: 응답에 나온 퀘스트·NPC(루트 `kind`/`id`, 중첩된 `kind` 가 quest·npc 인 참조, `local_npc_absent` 의 `npc`·`quests`·`requested_quest`)에 대응하는 항목을 나온 순서로 모아 같은 `note_id` 는 한 번만, 최대 3항목을 붙인다. 키는 맨 끝의 `forever_note_use`(한 문장 사용 규칙), `forever_note`(`[{about, status, text, page}]`) 두 개다. 대상이 없거나 표가 없는 DB 는 응답이 한 바이트도 달라지지 않는다(표가 없거나 읽지 못하면 빈 표로 본다). 중첩 참조도 세므로 396 의 앞 퀘스트(395)나 시작 NPC(1646)를 물어도 396 메모가 붙는다(`about` 이 어느 대상인지 보인다).
- 메모가 붙지 않는 곳: `local_chain`(단계에 `kind` 키가 없다)과 `local_zone_quests` 의 `candidates`(`kind` 없음). `local_zone_quests` 는 `key_quests`(최대 15개, `kind` 있음)에 대상 퀘스트가 들어 있을 때만 붙는다. 스톰윈드 레벨 28·31·35 호출의 `key_quests` 에는 396 이 없었다 `[관찰]`.
- 항목 키는 `text`다(`note`, `sources`, `pages` 는 prefetch 의 `_DROP` 키라 블록에서 지워진다). prefetch 블록(`prompt_block`)에서는 호출마다 반복하지 않고, 같은 `about`+`text` 메모와 `forever_note_use` 를 블록 맨 끝에 **한 줄로 한 번만** 싣는다. 본문이 먼저 예산을 받고(메모 몫으로 250B 만 미리 뗀다) 메모는 본문 뒤 블록의 남은 예산(6,000B 한도) 안에서만 들어간다. 블록에는 `forever_note_use` 대신 한 줄 머리말(`NOTES_HEAD`)을 쓰고 `page` 는 뺀다. 같은 `text` 는 대상(`about`)이 달라도 한 번만 싣는다(5호출 395·396·1646·1749·`local_npc_absent` 에서도 목표문·완료 NPC·선행이 잘리지 않는다, 시험 `TestPrefetch`).
- 12KB: 본문이 이미 한도에 가까우면 메모 바이트를 먼저 남기고 `fit(res, reserve)` 가 본문의 긴 목록을 줄인다. 바이트 단위로 잘린 응답(JSON 이 아닌 것)에는 붙이지 않는다.
- 도구 정의(`TOOLS`)와 `SYSTEM_PROMPT` 는 바꾸지 않았다. 그래서 앞 도구 정의 해시(`test_sells_list`)도 그대로다.

### 35.4 하네스 문장을 응답에 넣은 이유
`QUEST_HARNESS` 는 994자로 모듈 상한 1000자(`test_prompt_budget`)에 6자 남아 문장을 더할 수 없고, 기존 문장을 줄이면 범주 골든(`test_categories_golden.json`) 해시가 바뀐다. 그래서 규칙 문장을 `forever_note_use` 로 메모와 함께 응답에 둔다(`ABS_MUST_STATE`, `repeatable_note`, `preceded_by_note` 와 같은 방식, 메모가 없는 응답에는 나가지 않아 일반 질의 비용이 없다). 문장: 기반 데이터와 다르면 메모를 따르고 등급을 함께 밝히며 `unverified` 는 원인이나 규칙으로 단정하지 않는다.

### 35.5 시험
`test_forever_note.py`(30건): 항목 검사 12개 위반 유형과 300자 경계, 위키 페이지 파싱·읽기에서 블록 생략, 대상마다 행과 출처 문자열, 잘못된 페이지 통째 건너뜀과 페이지 간 id 중복 거부, 저장소 위키 검사(396 두 항목 등급 `verified`/`unverified`, 팔란다르 항목 `community`), `curated.apply` 의 같은 패스 적용·멱등·위키에서 지우면 표도 비움·단독 적용, `local_quest`·`local_npc`·`local_get`·`local_search` 응답 맨 끝 키, 대상 없는 응답과 표 없는 옛 DB 의 응답 불변, 오류 응답 불변, 최대 3항목과 순서, 12KB 예산, 도구 정의 불변, prefetch 블록에서 메모 한 번만 싣기·본문(목표문, 완료 NPC, 선행) 보존(합성 5호출과 실제 DB 5호출), 위키 검색 9개 질의(국왕 알현, 바리안 린, 카트라나, 카트리나, An Audience with the King, 다른 사람이 진행 중 등)가 모두 이 페이지를 1위로 반환, 실제 DB 복사본에 적용 후 읽기(원천 값 `enders`, 목표문 불변). 전체 결과: `tools/wowf_ask` 1,446건(건너뜀 3, 예상 실패 1, 실제 DB 복사본을 둔 상태, 약 520초), `tools/wowf_db` 238건 통과. wowdb 프록시 시간 초과 시험 1건(`test_wowdb_proxy`, 이 변경과 무관)은 전체 실행에서 한 번 실패했고 단독 실행과 이전 전체 실행에서는 통과했다. 기존 `test_sells_list`(도구 정의 해시), `test_prompt_budget`, `test_categories`(골든), `test_prefetch`, `test_wiki`, `test_curated` 포함.

### 35.6 병합 후 적용 `[관찰]`
```
python -X utf8 tools/wowf_db/build.py build --curated     # 위키 chain 블록과 forever 블록만 로컬 DB 에 다시 적용(네트워크 없음, 다시 빌드 아님)
python -X utf8 tools/wowf_db/forever_notes.py check       # 형식 검사와 항목 목록(선택)
```
일반 `build` 도 마지막 단계에서 같은 적용을 한다. 서비스(8777) 재시작이 필요한지는 확인하지 않았다 `[미검증]`.

### 35.7 남은 위험과 미검증 `[미검증]`
1. 목표문(국왕 바리안 린)과 완료 NPC(1749)가 어긋난 이유와, 포에버 클라이언트가 보고서 전달 대화에서 실제로 무엇을 보여 주는지는 게임에서 확인하지 않았다.
2. "다른 플레이어가 진행 중이면 진행할 수 없다"는 사용자 관찰 한 건이다. 장면이 한 명씩만 진행되는 구조인지, NPC 상태가 바뀌는지, 대기 시간은 원천에 없다.
3. 인벤 문장은 웹 요약 도구가 돌려준 것이고 원문 대조는 하지 않았다.
4. 중첩 참조(예: 앞 퀘스트, 보상 아이템 응답 안의 396 참조)도 메모를 붙인다. 소음이 크면 루트와 시작·완료 NPC 로 좁힌다.
5. `forever_note` 가 12KB 한도 때문에 본문 목록을 줄일 수 있다(`truncated: true`). 바이트 단위로 잘린 응답에는 메모가 붙지 않는다.

### 35.8 NPC 가 자리에 없다는 보고: 야전 지휘관 팔란다르(221471) (사용자 보고 2026-12-05, `feat/palandar-absent`)
- 항목 `npc-221471-not-spawned`(`wiki/guides/forever-npc-spawns.md`, 등급 `community`)가 NPC 221471 과 퀘스트 81730 에 붙는다. 로컬 DB 는 이 NPC 를 그늘숲(ui_map 1431) 좌표 4곳에 두고 퀘스트 81730~81747(그늘숲 임무 I~XVIII, 18개)의 시작·완료 NPC 로 둔다. 전부 `origin` 이 `delta` 이고 이 PC 에서 게임으로 확인된 적이 없다 `[관찰: 로컬 DB]`.
- 근거: 사용자 인게임 관찰 한 건과 블리자드 US 포럼 버그 보고 글의 플레이어 3명(운영진 답변 없음, 좌표·퀘스트 이름·조건 언급 없음)이다. 포럼 글은 `[관찰: 2026-12-05 접근]`, 원인과 조건은 `[미검증]`. 포럼 글 제목의 지명 Emerald Grove 는 로컬 DB 에 같은 이름이 없다(`areas` 의 에메랄드 숲 1397 은 Emerald Forest 다).
- 등급: 원천 확인이 없는 커뮤니티 보고라 `community` 로 했다. 사용자 관찰 한 건만이면 `unverified`(위키 README 등급 기준)이나, 포럼 보고 3명이 같은 내용이라 `community` 기준(커뮤니티에만 있는 사실)에 맞다. 원인과 조건은 항목 문장에서 단정하지 않는다.
- 대상: 퀘스트 18개를 모두 넣지 않고 NPC 와 첫 퀘스트만 넣었다. `refs` 는 12개가 상한이고, 응답에 나온 NPC 참조(중첩 포함)에도 메모가 붙어 `local_quest(81747)` 도 `about: npc 221471` 로 받는다 `[관찰: 로컬 DB 복사본]`.
- 페이지를 나눈 이유: `forever-differences.md` 는 본문이 한도(`wiki_read` 는 12KB 에서 2KB 를 뺀 10,220바이트)에 가까워 새 절을 더할 수 없다. 탈것 비용(`forever-mount-costs.md`)과 같이 주제별 페이지로 나누고 `forever-differences.md` 비교 현황 표에는 한 행으로 연결했다.
- 적용 시험: 메인 DB 를 복사한 파일에 `curated.py apply --db <복사본>` 으로 적용하면 `forever_notes` 에 NPC 행과 퀘스트 행이 들어가고, `local_npc_absent(id=221471)`, `local_quest(81730)`, `local_npc(221471)` 응답 맨 끝에 `forever_note_use`, `forever_note` 가 붙는다. 메인 DB 에는 `build.py build --curated`(35.6)로 적용한다.

## 36. 연퀘(퀘스트 시리즈) 자동 도출과 `local_quest_series` (사용자 요청 2026-12-05, `feat/quest-series`)

이 절의 목적: 연퀘를 퀘스트 범주 안의 세부 분류로 따로 다룬다. 아직 끝내지 않은 연퀘를 물으면 전체 단계, 현재 위치, 시작 유의점, 지역별 루트, 보상 요약을 함께 답하게 한다. 13절 위키 `chain` 블록은 사람이 손으로 관리하는 소수 체인(지금 `cozy-bedroll`, `stars-darkshire` 둘)이고, 이 절의 시리즈는 모든 퀘스트에 대해 로컬 DB 의 선행·후속 관계에서 자동으로 도출한다. 둘이 같은 퀘스트를 덮으면 위키 체인이 우선이다.

### 36.1 사건 KsxgiS-1 `[관찰]`
- 질의 기록 `data/ask/queries.jsonl` 의 `KsxgiS-1`: 범주 quest, 사전 조회 `local_quest`(253)와 `player_state` 각 1회, 모델이 `player_state` 를 2회 더 불렀다. 답은 퀘스트 253(장의사의 신부)이 미완료이고 선행 252 부터 끝내라고만 했다. 연퀘 전체 단계, 시작 유의점, 루트는 없었다.
- 질문 원문은 기록에 없다(17자라는 길이만 있다). 답 첫 문장이 완료 여부에 대한 대답이라 질문에 '연퀘' 같은 낱말이 없었을 가능성이 높다 `[미검증]`. 그래서 키워드만으로는 이 사건을 고치지 못한다. 퀘스트 id 가 정해지면 데이터(시리즈 길이)로 연퀘인지 알아채야 한다.
- 253 이 속한 시리즈(로컬 DB, QuestieDB e185058). 선형 15단계이고 분기·택일·반복 단계가 없다. 전부 그늘숲(uiMap 1431)이고 얼라이언스 전용(`race_mask`)이다.

| n | id | 이름 | 레벨/최소 | 시작 NPC → 완료 NPC |
|---|---|---|---|---|
| 1 | 165 | 은둔자 | 25/17 | 일레인 카레빈(633, 75.34, 48.75) → 에이버크롬비(289) |
| 2 | 148 | 다크샤이어로부터의 보급품 | 24/20 | 에이버크롬비 → 에바 부인(265) |
| 3 | 149 | 유령의 머리 가닥 | 24/20 | 에바 부인 → 눈 먼 매리(302) |
| 4 | 154 | 유령의 빗 돌려주기 | 24/20 | 눈 먼 매리 → 에바 부인 |
| 5 | 157 | 머리 가닥 전달 | 24/20 | 에바 부인 → 에이버크롬비 |
| 6 | 158 | 좀비 독주 | 24/20 | 에이버크롬비 → 선술집주인 스미츠(273) |
| 7 | 156 | 시든 꽃 모으기 | 24/20 | 스미츠 → 스미츠 |
| 8 | 159 | 좀비 독주 배달 | 24/20 | 스미츠 → 에이버크롬비 |
| 9 | 133 | 구울 허수아비 | 27/20 | 에이버크롬비 → 에이버크롬비 |
| 10 | 134 | 오우거 도적 떼 | 30/20 | 에이버크롬비 → 에이버크롬비 |
| 11 | 160 | 시장에게 보내는 편지 | 30/20 | 에이버크롬비 → 엘로 이본로크 경(263) |
| 12 | 251 | 에이버크롬비의 편지 번역 | 30/20 | 엘로 이본로크 경 → 시라 본인디(268) |
| 13 | 401 | 시라의 번역 기다리기 | 30/20 | 시라 본인디 → 시라 본인디 |
| 14 | 252 | 엘로 이본로크 경에게 편지 전달 | 30/20 | 시라 본인디 → 엘로 이본로크 경 |
| 15 | 253 | 장의사의 신부 | 30/20 | 엘로 이본로크 경 → 엘로 이본로크 경 |

- 연결은 대부분 `pre_quest_single` 과 `next_quest` 가 함께 가리킨다. 251 은 `next_quest` 가 비어 있고 401 의 `pre_quest_single` 이 251 이라 이어진다. 그래서 두 방향을 모두 간선으로 본다. 보상 아이템은 252(장의사가 보낸 번역된 편지)와 253(명예의 어깨보호대, 다크샤이어 문장방패, 다크샤이어 어깨보호대)에만 있다. 253 보상이 선택형인지는 로컬 원천에 표시가 없다 `[미검증]`.
- DB 전체 모양(퀘스트 6,361개): 선행이 있는 퀘스트 3,211, 후속이 있는 퀘스트 2,863, `pre_quest_single` 이 둘 이상(하나만 끝내면 되는 선행) 246, `pre_quest_group`(전부 끝내야 하는 선행) 117, 후속이 둘 이상 371, 순환 0(legacy 보정 적용 뒤). 조상+자손(공동 선행 제외) 크기는 4 이하가 3,901, 5~9 가 1,420, 10~14 가 438, 60 이상이 150 이고 가장 큰 것은 108(783 '내부의 위협'에서 후속 107개, 인간 시작 지역 허브)이다.

### 36.2 설계 결정
- **새 도구 + 짧은 힌트 + 사전 조회.** 세 방식을 비교했다(253 실측).

| 방식 | 도구 정의 | 응답 | 모델 호출 |
|---|---|---|---|
| `local_quest` 응답에 전체 단계를 붙인다 | 변화 없음 | 연퀘 퀘스트마다 약 4~6KB 증가. `local_quest` 는 가장 자주 부르는 도구라 모든 퀘스트 질의 비용이 오른다 | 0 |
| 새 도구만 | 설명 492자, 정의 JSON UTF-8 1,625B(ASCII 이스케이프 2,470B). `TOOLS` 끝이라 앞 해시 불변, 한 번 캐시된다 | 253 시리즈 6,498B | 모델이 알아채야 +1 |
| **채택**: 새 도구 `local_quest_series` + `local_quest` 의 `series_hint` + 사전 조회 | 같음 | `local_quest` 는 미완료 연퀘(3단계 이상)일 때만 약 150B 증가. 사전 조회 블록의 시리즈 본문은 단계 한 줄 압축으로 253 기준 3,306B | 사전 조회되면 0, 아니면 힌트를 보고 +1 |

- **멤버.** 시리즈는 대상 기준으로 만든다. 멤버는 대상의 조상(선행을 거슬러) ∪ 자손(후속을 따라) ∪ 공동 선행 ∪ 대안 선행이다. 간선은 `pre_quest_group`·`pre_quest_single`(선행 → 대상)과 `next_quest`(대상 → 다음)다.
  - 공동 선행(all 합류): 자손(과 대상)의 직접 선행 중 멤버가 아니고 `pre_quest_group`(전부 필요)에 든 것과 그 조상. 단계로 세고 길이에 넣는다(예: 2853 은 2848~2852 를 모두 요구해 2852 시리즈는 7단계). 최대 `SERIES_CO_MAX=8` 개만 싣고, 넘으면 `co_prereq_omitted`(싣지 않은 수), `length_exact: false`(길이는 최소값), `start_is_head: false`(시작 단계를 확인하지 못함)를 붙인다. 실제 DB 예: 8733 은 8개를 싣지 않아 길이 16 이상, 8286 은 5개를 싣지 않아 19 이상.
  - 대안 선행(any 합류): `pre_quest_single`·`next_quest` 처럼 하나만 끝내면 되는 직접 선행. 조상은 따라가지 않고 합류 단계마다 최대 `SERIES_ALT_MAX=3` 개를 `alt: true` 로 싣는다(나머지는 그 합류 단계의 `alternatives_more`). 응답 단계 수는 25 이하로 맞춘다.
  - 조상의 다른 자식(형제 갈래)과 허브의 다른 후속은 넣지 않는다. 그런 갈래는 갈라지는 단계의 `other_series`(이 시리즈 밖으로 이어지는 후속 수, 상한에 잘린 같은 시리즈 부분은 세지 않는다)나, 대상이 그 갈래 위쪽이면 `next_branches` 로 보인다. 후속이 수십 개인 허브는 대상이 허브 자신일 때만 후속이 보인다(상한 25).
- **칸(단계 번호 `n`).** any 합류 단계의 선행 중 자기 선행이 없는 시작 선택지가 둘 이상이면 모두 한 칸(같은 `n`)이고, 하나 빼고는 `alt` 다(예: 2998 또는 3681 → 1641 → 1642. 2998·3681·1641·1642 어느 것으로 물어도 같은 9단계이고 2998·3681 은 1칸). 같은 합류에 선행 사슬이 있는 선행도 있으면 시작 선택지는 칸 없는 `alt`(`n` 없음)다(예: 4024 ← 4022 사슬 또는 4023). 대안은 `length`·`position`·`is_series` 를 늘리지 않는다. 그래서 수집 퀘스트 40개 중 하나만 끝내면 되는 97286 의 수집 퀘스트(78124 등)는 각각 2단계로 연퀘가 아니고, 선행이 없는 4023 은 1/2 다.
- **정렬.** 위상 정렬이고, 준비된 단계 중 방금 넣은 단계의 후속을 먼저 둬 갈래가 섞이지 않게 한다. 같은 칸은 마지막 멤버 자리에 id 순으로 모은다. 정렬, `heads`, `tails`, `pre`, `next_branches`, 진행 앵커는 단계에서 뺀 반복 퀘스트를 건너 이어 준 간선(가상 간선)을 쓴다. 정렬은 대상과 무관하다.
- **반복 퀘스트.** 반복 퀘스트(`repeatable`)는 단계에서 빼되 지나가서 앞뒤 단계를 계속 모으고, 앞 멤버 → 뒤 멤버 가상 간선으로 잇는다(반복 퀘스트 뒤에 비반복 후속이 이어지는 곳: 1641→1642, 1645→1646, 3629→3638, 5122→5125, 8314→8315). 반복 퀘스트를 건너는 합류는 그 반복 퀘스트가 다음 단계에 꼭 필요하고 자기 `pre_quest_group` 에 선행이 있으면 all 이다(8315 ← 8314(반복, group 8309·8310) 이라 8309·8310 둘 다 단계). 뒤 단계는 빠진 반복 퀘스트를 `pre_outside` 로 보인다. 대상이 반복 퀘스트면 대상도 단계에 넣지 않고 `target_repeatable: true`, `target_between{before, after}`, `position: null` 을 낸다(1641 로 물어도 1642 로 물을 때와 같은 단계·길이). 서로 배타인 선행 4개를 가진 반복 퀘스트 98896 은 4개가 한 칸이 되어 연퀘가 아니다. `excluded` 는 탐색 중 만난 제외 단계를 한 번씩 센다. 로컬 원천에는 일일·주간 구분이 없어(`repeatable` 하나) 주간 퀘스트 제외 방침을 반복 퀘스트 제외로 대신한다. 일일·주간 퀘스트가 모두 `repeatable` 로 표시됐는지는 확인하지 않았다 `[미검증]`.
- **상한.** `SERIES_MAX=25` 단계. 넘으면 조상 → 가까운 자손 → 공동 선행 순으로 남기고(조상·자손은 BFS 거리 순, 넘칠 때 자손 몫은 최대 절반) `series_truncated{shown, total, cut_note}` 를 붙인다. `length`, `position`, `shown`, `total`, `series_hint` 는 모두 칸 수다: 상한 밖까지 같은 칸 규칙으로 세므로, 실리지 못한 것이 같은 칸의 대안 선택지뿐이면 잘림으로 보지 않고 그 수를 합류 단계의 `alternatives_more` 에 더한다(97286 은 선택지 40개 중 24개만 실려도 길이 2, 위치 2/2). 조상 쪽 칸이 잘리면 `start_is_head: false` 다. 연퀘 기준은 3단계 이상(`SERIES_MIN=3`)이고, 미만이면 `is_series: false` 다. 순환은 방문 집합으로 막고 순환 단계는 한 번만 센다(DB 에 순환은 0개, 합성 시험으로 막는다).
- **반대 진영 전용 대상.** 질문한 퀘스트 자체가 필터에 맞지 않으면(예: 호드가 253 을 물음) '연퀘 아님'으로 답하지 않고, 필터 없이 시리즈 모양을 보이며 `restricted_target{faction, series_note}` 로 전용 퀘스트라고 밝힌다. 시청자 진영 정보(`viewer_faction` 등)는 필터를 끄기 전 값이고, `series_use` 는 받을 수 없다고 먼저 밝히고 시작 위치·루트 안내는 하지 않는다는 문장(`SERIES_USE_RESTRICTED`)이다.
- **어느 멤버로 물어도 같은가.** 선형·합류 시리즈는 같다. 한 선행에서 갈라지는 형제 갈래 시리즈는 갈래 끝으로 물으면 다른 갈래가 빠지므로 같지 않다. 측정(실제 DB, 진영 필터, 반복 퀘스트 대상·상한 도달·분기 단계가 있는 시리즈 제외, 비교 상대도 같은 조건): 얼라이언스 1,554개 시리즈에서 단계·칸·길이가 다른 경우 7개, 호드 1,324개에서 0개. 남는 7개는 대안 표시 상한(3)이다: 6063 으로 물으면 시작 선택지 5개가 모두 조상이라 다 보이고, 6071 로 물으면 다른 선택지는 대안이라 3개만 보인다(길이·위치는 같다).
- **위키 체인 우선.** 대상 퀘스트가 `chain_steps` 에 있으면 `curated`(위키 단계, 진행, 출처 `wiki(curated)`)를 붙이고 `order_source` 를 `wiki(curated)` 로 둔다. `curated` 는 `local_chain` 과 같은 함수(`_chain_steps`, `_chain_progress`)로 만들고 `local_chain` 동작은 그대로다. 시리즈의 다른 단계만 위키 체인에 있으면 대상의 순서를 말해 주지 않으므로 붙이지 않는다.
- **진행 상태.** `LocalServer` 는 `--profile` 을 읽기 전용으로 받아 `local_quest.gate` 와 `local_chain` 진행을 계산한다(사전 조회도 같은 프로필을 쓴다). 시리즈도 같은 `_player_progress` 로 단계별 `progress`(done, in_log, in_log_complete, todo, unknown)를 붙인다. 확인된(완료·진행 중) 단계와, 진행 중인 반복 퀘스트 대상의 조상 중 확인되지 않은 단계는 `implied_done` 이다(`_chain_progress` 와 같은 앵커 규칙을 선행 관계로 적용해 다른 갈래는 건드리지 않는다). `available_now` 는 완료 목록(`quests_done`)이 있을 때만, `implied_done` 이 아니고 같은 칸의 다른 대안이 이미 처리되지 않은 todo 단계 중 선행을 충족한 것으로 낸다. 프로필이 없을 때만 `player_state` 로 대조하라고 쓴다.
- **블록에서 지워지지 않는 키 이름.** 사전 조회 `_compact` 는 `note` 키를 재귀로 지운다. 그래서 시리즈 응답의 설명 키는 `progress_note`, `series_note`, `cut_note` 다.
- **스키마 변경 없음.** 표를 더하지 않고 `quests` 에서 런타임으로 계산한다. 선행·후속 그래프는 프로세스당 한 번 만들고 (DB 경로, 수정 시각)으로 캐시한다. 253 첫 호출 약 80ms(그래프 생성 포함), 이후 수 ms `[관찰]`. `tools/wowf_db/build.py` 는 그대로다.
- **전수 측정(실제 DB, `LocalServer(DB, faction=…)` 로 전용이 아닌 모든 퀘스트에 `_series_layout`)** `[관찰]`: 3단계 이상 시리즈에 드는 퀘스트 얼라이언스 2,161개·호드 1,942개, 조상·자손이 25를 넘는 것 127·143개, 그중 칸 수로도 잘리는 것(`series_truncated`) 126·142개, 그 가운데 보인 칸이 25 미만인 것 32·35개(같은 칸 대안이 여럿 실려 단계 수는 25), 조상 쪽이 잘린 것 76·77개, 상한에 걸리지 않고 공동 선행을 다 싣지 못한 것 21·21개, 시리즈에 드는 반복 퀘스트 대상 38·32개. 조상 ∪ 자손만 쓰는 정의와 같은 조건으로 비교하면 상한 도달 수는 같고, 길이가 다른 퀘스트는 얼라이언스 1,076개(반복 퀘스트 대상 646개는 자기 자신을 단계에서 빼 1 줄어듦, all 합류 공동 선행 201개는 늘어남, any 합류 시작 선택지가 한 칸으로 묶인 229개는 줄어듦), 호드 1,118개(641, 185, 292)다. 3629(반복 퀘스트 대상)는 반복 퀘스트 대상으로만 센다. 새로 3단계 이상이 된 퀘스트 29·25개는 모두 all 합류 공동 선행 때문이다. 선행 없는 대상이 1번이 아닌 경우는 42·35개이고, 그중 32·25개는 all 합류의 병렬 시작 단계(예: 9324·9325 를 모두 요구하는 단계에서 9325 는 2번), 10·10개는 all·any 가 섞인 합류다.

### 36.3 응답 `local_quest_series(id|name)`
- 키 순서(고정): `source`(`derived(QuestieDB pre/next)`), 진영·종족·직업 필터 정보, `kind`(`quest_series`), `target{kind, id, name_ko|name_en, n}`, `is_series`, `length`, `position`, `shape`(linear | branched), `heads`, `tails`(각 최대 5개, 넘으면 `{more: n}`, 대안은 `alt: true`), [`target_repeatable`, `target_between`], [`restricted_target`], [`series_truncated`], [`excluded`], [`length_exact`, `co_prereq_omitted`], `order_source`, [`start_is_head`], `start`, `start_unknown`, `route`, [`rewards`], `progress`, [`series_use`], [`curated`], `steps`, [`forever_note_use`, `forever_note`].
- 이름 키는 `name_ko`(한국어가 없으면 `name_en` 과 `name_ko_missing`)다. `autolink` 가 단계 퀘스트와 시작·완료 NPC 를 링크 후보로 읽는다(253 응답에서 22개).
- `steps[]`: `n(칸, 칸 없는 대안은 null), kind(quest), id, name_ko|name_en, level, min_level, faction, start{kind, id, name_ko, ui_map_id, map_name, x, y}, end(같은 대상이면 "same_as_start"), pre(바로 앞 단계 하나가 아닐 때), pre_mode, pre_outside, pre_outside_mode, next_branches, other_series, exclusive_with, rewards(최대 3개 이름 + '외 n개'), progress, implied_done, alt, alternatives_more`. 좌표는 DB 첫 위치 값이다.
- `start`(시작 유의점): 머리 퀘스트마다(최대 3개) 최소 레벨, 레벨, 진영, 직업 제한, 종족 가능 여부, 시작 NPC·오브젝트·아이템과 좌표, 시리즈 밖 선행. 보인 머리가 실제 머리가 아닐 수 있으면(조상 쪽 상한, 공동 선행 생략) `start_is_head: false` 와 함께 `start` 는 "확인하지 못함" 문장이 되고 `series_use` 는 `SERIES_USE_CUT`(길이는 최소값일 수 있고 시작 위치를 확인하지 못했다)이다(예: 8985 얼라이언스 길이 56, 위치 13/25, 보인 머리 8951). `start_unknown`: 평판·소지 아이템 요구는 로컬 DB 에 없어 확인하지 못한다. 위키 `forever_note` 가 단계 퀘스트나 시작 NPC 에 있으면 35절 규칙대로 응답 맨 끝에 붙는다(가운데 단계 메모도 잡힌다).
- `route[]`: 단계 순서대로 시작·완료 지점의 지도가 바뀌는 곳마다 `{ui_map_id, map_name, steps:[처음 n, 끝 n]}`(칸 없는 대안은 빼고). 253 은 한 구간(그늘숲 1~15)이다.
- `rewards`: 보상이 있는 단계의 요약(뒤 단계부터 최대 5개). `series_use`: 대상이 완료가 아닐 때만 붙는 답 순서 한 문장(`SERIES_USE`, `SERIES_USE_CUT`, `SERIES_USE_RESTRICTED`).
- 12KB: 넘으면 단계 수는 줄이지 않고 보상 → 완료 지점 좌표와 위키 단계 설명 → 단계 지점의 지도 이름 → 단계별 진영 표기 순으로 뺀다(`compact`). 허브 퀘스트 783(25단계 표시)은 필터 없음 12,061B(길이 108), 얼라이언스 12,155B(69), 얼라이언스·인간·마법사·프로필 12,041B(61)다 `[관찰]`. 그래도 넘으면 `fit()` 이 단계 목록을 반으로 줄이고 `truncated: true` 를 붙인다. 시리즈 상한 표시는 `series_truncated` 다.
- `local_quest` 의 `series_hint`(`acquire` 뒤 맨 끝): 대상이 완료(`gate.state=done`)가 아니고 시리즈가 3단계 이상일 때만 `{length, position, head, use}`. `position` 은 도구와 같은 칸 번호와 분모이고(반복 퀘스트 대상은 `null`), 상한에 걸리면 `length` 는 `"25+"`, 공동 선행을 다 싣지 못하면 `"16+"` 처럼 최소값 표기다.
- 미진행 연퀘 응답 규약(단계 개요, 현재 위치, 시작 유의점, 지역별 루트, 보상 요약, 도구에 없는 정보는 '확인하지 못함')은 도구 설명과 `series_use` 에 있다.

### 36.4 하네스와 사전 조회
- `QUEST_HARNESS` 는 994자라 1000자 모듈 예산(`test_prompt_budget`)에 문장을 더할 수 없다. 규약은 도구 설명(`TOOLS` 끝, 캐시 접두 뒤)과 응답에 두고, 질문에 연퀘 낱말(연퀘, 연속·연계·연쇄·선행·후속·이어지는 퀘, 퀘스트 시리즈·체인, 전체 단계, 몇 단계, 시작 방법, 퀘스트 루트. "다음 퀘"는 다음에 할 일·경험치 질문에도 쓰여 넣지 않는다)이 있고 범주에 퀘스트가 있을 때만 `categories.SERIES_NOTICE`(189자)를 하네스 끝에 붙인다. 이 문장은 `co_prereq_omitted` 가 있으면 길이는 최소값이고 `alt` 는 하나만 하면 되는 대안이라고도 알린다. 특성 "몇 단계", 전문기술 "시작하는 방법"에는 붙지 않는다. 평가 세트 156문항 중 켜지는 문항은 CQ-057(하이잘 연퀘 시작 위치) 하나이고, 범주 골든 시험은 이 문장을 빼고 비교한다. 기본 시스템 프롬프트는 그대로다.
- 사전 조회(`prefetch.py`, 사용자 결정 2026-12-05): 조회가 퀘스트 하나뿐이고(`local_quest {id}` 와 그 진행 상태 `player_state` 만), 그 시리즈가 3단계 이상이고, 25단계 상한에 걸리지 않았고, 프로필 완료 목록에 대상이 없을 때만 `local_quest_series` 를 싣는다. 연퀘 낱말이 없어도 켜진다. 다른 엔티티 조회(NPC, 아이템, 위키 등)가 같은 질문에 있으면 블록 몫이 나뉘어 그 조회가 잘리므로 싣지 않는다. 허브·상한 시리즈는 질문이 시리즈를 물을 때 모델이 직접 부른다. "나르탈라스 연감 퀘스트"는 연퀘가 아니라 시리즈를 싣지 않고 `series_hint` 도 없다. 검수 재현 질문 4개("치안대장 맥브라이드 코볼트 소탕", "바로스 알렉스턴 국왕 알현 퀘스트", "린의 인장 국왕 알현", "내부의 위협 퀘스트")에는 시리즈가 실리지 않는다. 시험의 비교 기준 `base_block` 은 이 브랜치의 본문으로 균등 배분(c727115 의 `prompt_block` 규칙)을 다시 구현한 것이고, 그 기준에 대해 기존 조회 본문은 짧아지지 않고 783 블록은 바이트까지 같다. c727115 코드와 직접 비교하면 브랜치 블록은 base 블록에 `local_quest` 의 `series_hint` 를 더한 것이다(`local_quest` 본문 +151~153B, 얼라이언스 783 은 873B → 1,026B, 힌트 `length: "25+"`) `[관찰]`.
- 블록 표현: 단계를 한 줄씩 줄이고(`1. 은둔자(165) Lv25/17 일레인 카레빈@그늘숲 75.34,48.75 → 에이버크롬비 [done]`, 완료 NPC 좌표와 보상은 빼고 `steps_hint` 로 알린다), 같은 칸 대안은 `[대안]`, 칸 없는 대안은 번호 대신 `대안.`, 싣지 않은 대안은 `[외 N개 대안]` 으로 적는다(사전 조회는 연퀘 낱말 없이도 켜지므로 하네스 안내 없이 줄만 보고 알 수 있게), 단계 줄 합계가 2,400B 를 넘으면 대상에서 먼 단계부터 `…(a~b단계 생략)` 로 바꿔 대상 단계 주변을 남긴다(`_keep_near`). "국왕 알현 퀘스트"는 프로필 없는 2호출(`local_quest`, `local_quest_series`) 블록이 얼라이언스 5,105B, 얼라이언스·인간·마법사 5,150B 이고 잘림 없이 12단계 대상 줄이 남는다 `[관찰]`.
- 블록 예산(`_lend`): 6,000B 를 호출 수로 똑같이 나눈 몫이 기본이고, 짧은 본문이 남긴 몫은 긴 본문에 빌려준다. 포에버 메모 줄 전체 크기는 빌려주지 않고 남긴다(시험: 396 시리즈를 함께 사전 조회해도 메모 두 항목이 잘리지 않는다). 이 배분은 시리즈가 없는 블록에도 적용된다. 평가 세트 156문항 + 2문항(실제 DB, 프로필 없음, 얼라이언스·인간·마법사 28레벨) 측정: 조회 없음 106, 단일 호출 47(전부 균등 배분과 바이트 같음), 다중 호출 5(같음 2, 달라짐 3: "이글거리는 협곡 퀘랑 검은바위 산 안쪽 던전 퀘" 3,575B → 5,486B, "아이언포지 바로스 알렉스턴" 5,598B → 5,951B, "화염구 화염 작렬" 5,592B → 5,942B, 모두 늘기만 했다), 시리즈 사전 조회 0. 블록 바이트는 합성 골든 두 개(`test_block_golden_bytes`)로 고정했다.
- 253 사전 조회(가짜 프로필 1~12단계 완료): `local_quest` 1,917B, `player_state` 199B(진행 중 퀘스트 일치 0건이라 짧다), `local_quest_series` 3,306B, 3호출 블록 5,319B 잘림 없음. 가짜 프로필 내용에 따라 5,274B 도 나온다(45B 차). 같은 호출을 균등 배분하면 시리즈 본문이 잘린다. `player_state` 가 길면 빌려줄 몫이 줄어 시리즈 본문 뒤쪽이 잘릴 수 있다 `[미검증]`.
- 비용: 위 조건을 만족하는 미완료 연퀘 질문은 의도와 상관없이 블록에 시리즈 본문 약 2~4KB 가 더 실린다.
- 시간: 같은 프로세스에서 3호출 사전 조회는 첫 실행 57ms(그래프 생성 포함), 이후 15~17ms 다(어휘 적재 제외) `[관찰]`. 사전 조회 예산은 1.0초다.

### 36.5 시험
`test_quest_series.py`(합성 DB 32건, 실제 DB 18건): 선형(키 순서, 단계 필드, 시작 유의점, 지도 구간 루트, 보상 요약, 완료한 대상에는 `series_use` 없음), 어느 단계로 물어도 같은 시리즈, 분기·합류(`next_branches`, `pre_mode=all`, 택일), all 합류는 어느 멤버로 물어도 같은 시리즈, 합류 없는 형제 갈래는 갈래 끝으로 물으면 다른 갈래가 `other_series`, any 합류 대안(시작 선택지 다섯이 한 칸, 대안 3개와 `alternatives_more`, 수집 퀘스트형 2단계는 연퀘 아님과 `series_hint` 없음, 사슬 있는 대안 옆 시작 대안은 칸 없음), all 합류 공동 선행 상한(`co_prereq_omitted`, `length_exact`, `start_is_head`, `series_hint` 의 `"11+"`; `SERIES_CO_MAX` 를 800 으로 바꾸면 실패), 순환 종료, 단일·둘짜리는 시리즈 아님, 반복 단계를 빼고 가상 간선으로 이은 순서·머리·모양(5101→5102 반복→5103→5104, 반복 퀘스트 자신(5102)으로 물어도 같은 단계와 `target_between`, 진행 중인 반복 대상의 앞 단계는 `implied_done`, 머리가 가장 큰 id 인 9903→9902 반복→9901→9900), 다른 진영 단계 제외와 반대 진영 전용 대상 표시(시청자 진영, `SERIES_USE_RESTRICTED`), 25단계 상한이 걸리는 40단계 합성 시리즈(조상이 잘리면 `start_is_head: false`, 자손만 잘리면 머리 유지), 이름 조회, 프로필 진행(`available_now`, 진행 중 단계 앞 `implied_done`, 완료 목록 없으면 `available_now` 없음, 다른 갈래는 implied 아님), 위키 체인 우선(대상이 위키 체인에 있을 때만)과 `local_chain` 불변, `forever_note` 맨 끝과 가운데 단계 메모, `series_hint`(미완료·3단계 이상만, 상한이면 `25+`·`13/25`), 사전 조회 추가 조건(다른 엔티티·상한·완료면 생략, 같은 퀘스트 `player_state` 는 허용), 블록에서 시리즈가 잘리지 않음, `_keep_near`, `_lend`, 블록 골든 바이트, `autolink` 링크 후보, 도구 등록. 실제 DB: 253 시리즈 15단계 순서·루트·보상, 165·159·252 로 물어도 같은 시리즈, 253 힌트, 호드로 물은 253(`restricted_target`), 반복 퀘스트 다섯 곳(반복 퀘스트 자신 포함, 갈래 없는 시리즈는 모든 멤버, 갈래 있는 시리즈는 앞뒤 이웃)으로 물어 같은 순서·머리·꼬리·모양·길이와 맞는 칸 위치·`series_hint`(1641·2998·3681·1642·1643 같은 단계, 호드 8315 의 머리 8304), 연결 성분으로 합치지 않음(9034 단계 `[9121,9122,9123,9033,9034]`, 805 5단계, 234·92463 3단계, 2852 all 합류 7단계, 9033 허브 자신은 후속과 잘림 표시, 8742 머리 8286 포함 24단계와 사전 조회 대상), 양 진영 전수 불변식(멤버는 대상의 조상·자손·자손의 조상뿐, 상한 도달 127·143), 97286 수집 퀘스트 40개가 연퀘 아님과 "나르탈라스 연감 퀘스트" 사전 조회, 4023 위치 1/2, 8733·8286 공동 선행 생략 값, 진행 중인 반복 퀘스트 대상 전수(양 진영)의 앞 단계 `implied_done`, 175 위키 체인 우선(`stars-darkshire`), 783 상한(필터·프로필이 있어도 25단계), 8985 머리 잘림(56, 13/25, 전체 칸 56), 97286 길이·위치·전체 칸 일치, 3441·1643 사전 조회 블록에 "None" 없이 대안 표시, 1643 에서 2998 완료 시 3681 은 `available_now` 아님(같은 칸 대안 조건을 빼면 실패), 396 사전 조회에서 포에버 메모 두 항목 보존, 검수 재현 질문 4개와 "국왕 알현 퀘스트"(12단계 대상 줄 보존), 253 사전 조회 블록. 그 밖에 도구 정의 해시(`test_sells_list` 앞 네 해시 불변, 전체 해시 `59d70250…`), 도구 순서 단언(`test_roaming_tools`, `test_zone_xp`, `test_npc_absent`, `test_profession_tiers`, `test_forever_note`, `test_pvp_rank`, `test_tool_output`, 인덱스만 한 칸 옮기고 단언은 그대로), `test_categories`(연퀘 신호, "다음 퀘" 오탐 3문장 음성 예, 안내 문장 낱말, 골든 carve-out).

### 36.6 모델 확인(구독 호출 2회)
`claude_runner.ask` 를 직접 2번 불렀다(서비스 8777 미사용, 실제 DB 복사본, 가짜 프로필, wowdb 끔). 질문은 연퀘 낱말이 없는 문장이다. 답 문장은 `[관찰]`, 도구 경로는 `[미검증]` 이다. 두 호출의 응답에는 `rewards`·`series_use`·`start_is_head`·`implied_done`·`alt` 와 사전 조회 생략 정책이 없었다. 253 시리즈(선형 15단계)의 단계 순서·길이는 지금과 같다.
1. "장의사의 신부 완료했어?"(1~12단계 완료, 401 완료 대기 프로필): 답이 15단계 중 12단계까지 끝냈다는 것, 13단계 401 은 보고만 남았다는 것, 14단계 252 다음 253 순서를 단계 번호로 말했다. 18.3초. 보상 요약은 없었다. 결과에 도구 호출 수와 사전 조회 요약이 남지 않아(`tool_counts`, `prefetch` 가 비어 있다) 사전 조회가 시리즈를 실었는지, `player_state` 를 더 불렀는지는 확인하지 못했다. 답의 단계 번호와 진행 수는 시리즈 응답에만 있는 값이다.
2. "장의사의 신부 받을 수 있어?"(시리즈 단계 완료 없음 프로필): 선행 252, 최소 레벨 20 충족, 165 로 시작하는 15단계 연퀘, 시작 NPC 633(그늘숲), 12~15단계 NPC 순서, 401 대기 조건은 '확인하지 못함'을 답했다. 27.7초. 보상 요약과 지역별 루트 문장은 따로 없었다(모든 단계가 그늘숲이다).
보상 요약을 빼는 경향은 2건으로는 판단할 수 없다. 점수 평가 세트에 연퀘 문항을 넣어 측정하는 일은 남았다.

### 36.7 한계 `[미검증]`
1. 원천의 선행·후속 관계가 포에버 실제 진행 순서와 같은지는 게임에서 확인하지 않았다. 253 시리즈의 15단계 순서도 DB 값이다.
2. 일일·주간 구분이 원천에 없어 반복 퀘스트 전체를 뺀다. 반복 표시가 없는 일일·주간 퀘스트가 있으면 시리즈에 들어간다.
3. 평판 요구와 소지 아이템 요구는 로컬 DB 에 없다. 시작 유의점에서 '확인하지 못함'으로 둔다.
4. 허브 퀘스트(후속이 수십 개인 시작 지역 퀘스트·세트 퀘스트)는 대상이 허브 자신일 때 후속을 가까운 순으로 25단계까지만 보인다. `shape=branched`, `series_truncated` 로 알리지만 이런 질문의 답 품질은 확인하지 않았다.
5. 칸 규칙은 "선행 사슬이 있는 선행 옆의 시작 선택지"와 "시작 선택지 둘 이상"에서만 대안·한 칸을 만든다. 갈라졌다 다시 모이는 마름모꼴(8552 → 615 또는 8553 → 8554)은 물은 퀘스트에 따라 길이가 다르다: 615·8553 으로 물으면 다른 갈래가 대안이라 3단계, 8552·8554 로 물으면 두 갈래가 모두 조상·자손이라 4단계다(검수 측정 얼라이언스 48개, 호드 23개 `[미검증]`).
6. `steps` 수와 `length` 가 다를 수 있다. 같은 칸 대안과 칸 없는 대안이 단계로 실리기 때문이다(상한에 걸리지 않은 3단계 이상 시리즈 중 얼라이언스 295개, 호드 351개 `[관찰]`. 9034 는 단계 5개, 길이 3). `progress.total` 은 단계 수 기준이다.
7. 선행이 없는 대상이 1번이 아닐 수 있다(얼라이언스 42개, 호드 35개 `[관찰]`). all 합류의 병렬 시작 단계는 모두 필요하고 순서가 정해져 있지 않아 id 순으로 번호가 붙는다(예: 485 는 3/7, 204 는 2/12). 시작 단계들은 `heads` 에 모두 나온다.
8. 공동 선행 상한(8)과 대안 표시 상한(3) 때문에 같은 시리즈라도 묻는 멤버에 따라 보이는 선행이 다를 수 있다(측정: 얼라이언스 7개, 호드 0개). 이때 길이는 최소값 표기(`length_exact: false`)나 `alternatives_more` 로 알린다.
9. 사전 조회 블록의 단계는 한 줄 문자열이라 `autolink` 링크 후보가 되지 않는다(대상, 시작 유의점, 진행 중 단계만 된다). 모델이 도구를 직접 부르면 모든 단계가 후보가 된다.
10. 절 번호 36 은 이 브랜치가 먼저 `master` 에 들어가는 순서로 유지한다. 뒤 브랜치(`fix/mount-cost-harness`)가 37절과 도구 순서·해시를 맞춘다.

## 37. 탈것 비용: 타기 교관 훈련비와 탈것 아이템 구매가, wowf.io 질문별 조회 (사용자 보고 2026-12-05 HCAa1p-1, `fix/mount-cost-harness`)

상세 감사는 `docs/results/mount-cost-audit.md`.

- 사건 `[관찰]`: 소지금 질문(범주 `situation`, 선조회 없음)에서 모델이 `local_catalog {"kind":"mount","level_max":40}`(11,338B, 잘림 없음)을 불렀다. 20골드는 일반 탈것, 100골드는 검은 전투 탈것의 아이템 구매가(`items.buy_price`, wago `ItemSparse.BuyPrice`)다. 훈련비는 로컬 DB 에 없어(`trainer_spells` 에 33388·33391 행 0) "확인하지 못했다"고 썼다. 실제 결함은 세 가지였다. 검은 전투 탈것의 명예 계급 요구가 클라이언트 표에 없고(0, Wowhead 툴팁은 11), 웹에서 확인되는 훈련비 구조를 도구가 전하지 못했고, 응답에 두 비용을 구분하는 종류 키가 없었다.
- 사용자 관찰(20골드가 기술 비용, 100골드가 탈것 비용)은 클래식 1.12 구조(기술 20 + 탈것 80)와 같다. 포에버 2차 자료 넷(Wowhead 가이드, 비공식센터, games.gg, wowf.io)은 훈련비 100골드(평판 할인 10% 90골드), 첫 종족 탈것은 퀘스트로 무료, 추가 색상 탈것 20골드라고 적는다. 사용자가 본 20골드는 추가 색상 탈것의 아이템 구매가로 본다 `[미검증: 2차 자료]`.
- 블리자드 패널 요약 원문(2026-12-05 열람)은 불타는 성전식 방식(탈것 값을 훈련비로 옮기고 기술을 배울 때 탈것을 줌)만 밝히고 금액·할인은 적지 않는다 `[관찰]`. 그래서 메모 등급은 `community` 다. 게임 안 교관 창이나 금액이 적힌 1차 자료로 확인되면 올린다(사용자는 아직 레벨이 안 되어 확인 전).
- 경위(사용자 보고와 자료 비교)는 이 절과 `docs/results/mount-cost-audit.md` 에만 둔다. 위키 본문과 메모에는 사실만 쓴다.
- `local_catalog kind=mount` 응답 끝에 새 키를 붙였다(기존 키 순서 불변):
  - `price_kind: "item_buy"`
  - `price_tiers`: 판매 NPC 가 있는 행만 (요구 레벨, 품질, 가격)으로 묶은 개수와 대표 예. 진영을 알면 그 진영 전용 상인을 양 진영 상인보다 먼저 대표로 고르고, 대표 예에 `sold_by_faction` 을 붙인다. 목록과 묶음 개수의 종족 필터(`AllowableRace`)는 없다 `[한계]`.
  - `riding`: `fee_kind: "trainer_fee"`, `trainer_fee: null`, `trainer_fee_status: "not_in_local_db"`, 기술 단계 33388·33391, 진영별 타기 교관 refs, `use`.
  - `sold_by` 의 영어 이름은 한국어 이름이 없을 때만 싣는다.
  - `forever_note` 는 `riding.trainers` 와 `sold_by` 의 NPC 로도 붙는다.
- 위키 `wiki/guides/forever-mount-costs.md` 의 `forever` 메모 두 개:
  - `riding-fee-forever`(`community`: 웹 자료 넷, 100골드·할인 90, 첫 탈것 퀘스트 무료, 추가 색상 20골드, 빠른 탈것 200골드): 타기 교관 9명(3690, 4732, 4752, 4753, 4772, 4773, 7953, 7954, 265756)에 붙는다. 이를 위해 위키 `forever` 항목 refs 상한을 6에서 12로 올렸다(`wiki.FOREVER_MAX_REFS`).
  - `black-war-mount-rank`(`conflict`: 클라이언트 계급 요구 0 대 툴팁 11): 판매 NPC 12783, 12796 에 붙는다. 선조회 블록 끝에서 잘려도 핵심이 남게 계급 요구를 문장 앞에 둔다.
- 하네스: `categories.mount_cost_signal`(탈것 낱말과 비용 낱말이 함께 있을 때. '있어야'·'모아'·'돈다'·'얼마나 빨라' 는 비용 낱말이 아니고, '말 값'·'○마 마구' 는 탈것 낱말이다)이 켜지면 `MOUNT_COST_NOTICE`(438자)를 범주 하네스 뒤, 범위 밖 고지 앞에 붙인다. 두 비용을 나눠 쓰라는 내용이고, 근거가 있는 항목을 "확인하지 못했다"고 쓰지 말라고 한다. 로컬 DB·메모에 훈련비가 없을 때만 wowf.io 를 한 번 쓰라고 안내한다. 평가 세트에서 켜지는 문항은 CQ-035 하나다.
- 로컬 우선 모드(`--local-first`): 탈것 비용 신호가 켜진 질문은 `local_sufficient` 가 False 라 웹과 `wowf_io_lookup` 이 허용된 채로 답한다. 안내문을 모드별로 나누는 것보다 작은 변경이고 프롬프트 바이트가 하나로 남는다.
- 선조회: 신호가 켜지면 `local_catalog {"kind":"mount"}` 를 먼저 부른다. 블록에는 `mounts`, `riding.use`(하네스 안내와 같음), 교관 영어 이름을 빼고 가격 묶음·기술·메모를 싣는다(약 2.6KB). `trainer_fee: null` 은 남기고, 할인 질문이면 `rep_discount` 도 남긴다.
- 연퀘 시리즈 선조회(36절)와 함께: 시리즈 조회는 탈것 조회까지 포함한 목록을 보고 '퀘스트 하나만 조회할 때만' 붙으므로 탈것 비용 질문에서는 붙지 않는다. 붙을 때는 목록 맨 끝이다. 하네스 꼬리 순서는 연퀘 안내(`SERIES_NOTICE`) → 탈것 비용 안내(`MOUNT_COST_NOTICE`) → 범위 밖 고지(맨 끝)다.
- 선조회 상한: 전체 6개(`MAX_CALLS`)를 넘으면 목록 뒤쪽(우선순위가 낮은 이름 조회·보조 조회)부터 버리고 `dropped` 에 센다(`prefetch._cap_calls`). 탈것 비용 조회는 맨 앞이라 가장 늦게 버린다.
- wowf.io 조회 도구 `wowf_io_lookup(path)`: `TOOLS` 맨 끝에 붙였다. 구현은 `tools/wowf_ask/wask/wowf_io.py`.
  - 코드가 보장하는 것: 허용 경로 목록만 열고 `/players/` 는 거부한다. 요청 간격 2초, 질문당 실제 요청 최대 2회(`MAX_FETCHES`, 도구 서버 한 번의 수명 기준, 캐시 적중은 세지 않음, 넘으면 도구 오류), 디스크 캐시(성공 24시간, 실패 10분: HTTP 오류·구조 오류·시간 초과·연결 실패, `data/cache/wowf_io/`), 시간 제한 4.5초(간격 대기와 합쳐 워치독 wowlocal 한도 8초 안). 도구 설명의 '질문당 한 번'은 모델 지시다.
  - 원격으로 센다: 힐클라임 지표(`eval_speed` 의 `remote_total`·`remote_wowf_io`), 출처 분류(`bench_sources`·`grounding` 의 `src_of` = `wowf.io`), 진행 단계 'wowf.io 확인'. wowlocal 접두라도 로컬 증거가 아니다.
  - 결과는 `<main>` 본문의 짧은 사실 줄(최대 3,000B, 잘리면 `facts_truncated`), `source: wowf.io`, 실제로 읽은 URL, 조회 시각, `status: community`, 인용 규칙(`use`)이다. 리다이렉트는 같은 호스트(https)의 허용 경로로만 따라간다. `<main>` 이 없거나 금액 표기를 읽지 못하면 파싱 실패 도구 오류다.
  - 원격을 허용하는 깊은 답에서만 `--allowedTools` 에 넣는다(`claude_runner.NET_LOCAL_TOOLS`). 빠른 답과 로컬 우선 모드에서는 wowlocal 의 `tools/list` 에 보이지만 호출이 거부된다.
  - 이용 조건과 사용 방식은 `NOTICE.md` 의 wowf.io 절, 위키 출처 등급 규칙은 `wiki/README.md`.
- 도구 정의 순서와 해시: `TOOLS` 끝은 `local_recipe_range`(34절), `local_quest_series`(36절), `wowf_io_lookup` 순이다. `TOOLS[:-2]` 는 `8d06958b…`(local_recipe_range 까지), `TOOLS[:-1]` 은 `59d70250…`(local_quest_series 까지, 정의 1,625B) 그대로다. 전체는 `296982fd…` 다(`test_sells_list.TOOLS_SHA256_WITH_WOWF_IO`, 새 도구 하나를 끝에 더한 것).
- 시험: `test_mount_cost.py`(합성 DB 와 실제 DB 사본), `test_wowf_io.py`(가짜 네트워크), `test_categories.MountCostGoldenTest`.

남은 것 `[미검증]`:
1. 게임 안 교관 창의 훈련비(100골드, 할인 90골드)와 할인 평판 단계(자료마다 '우호적'·'매우 우호적'으로 다름), 레벨 60 훈련비에 첫 빠른 탈것 포함 여부.
2. 검은 전투 탈것의 계급 요구와 실제 판매가.
3. 클라이언트 표에 없는 서버 측 구매 요구(계급, 평판)의 전수 검사.
4. 탈것 목록의 종족 필터(`AllowableRace`).

## 38. 능력치(지능 등) 1포인트의 효과: `local_list` 응답의 `stat_effect` (사용자 보고 2026-12-05 D5DP5Y-002, `fix/int-stat-misread`)
계기: "냉기 법사에게 지능 1포인트 차이는 스킬 데미지에 어떤 영향? (아이템 선택 참고용)"에 특성 포인트(얼음 파편, 산산조각) 이야기로 답했다. 원인은 낱말 규칙과 스레드 메모리 두 가지다(`docs/19` 5.9, `docs/23` 3.2).
- **응답 필드(도구 정의는 그대로)**: `local_list(kind=gear, stat=지능|민첩성|정신력|힘|체력)` 응답에 `stat_effect` 를 더했다. `filters` 바로 뒤, `items` 앞에 둔다(사전 조회 블록이 뒤쪽을 자르므로). 도구 설명과 스키마는 바꾸지 않았다. 프롬프트 접두 캐시와 `TOOLS` 해시(`test_sells_list`)는 그대로다(응답 필드 추가). `stat` 인자가 5대 능력치가 아니면(방어도, 주문력 등) 필드가 없다. 구현: `tools/wowf_ask/wask/stat_effects.py`.
- **지능(`Intellect`)**: `known=true`, `status="unverified"`.
  - `spell_power.direct=false`: 지능은 주문 공격력(스킬 피해 증가량)을 직접 올리지 않는다. `exceptions` 는 내 직업의 포에버 주문·특성 중 로컬 DB 설명에 '주문 공격력이 지능의 N%'가 있는 것이다(같은 이름은 하나, 직업별 최대 4개, 직업을 모르면 빈 목록이라 다른 직업의 주문을 보이지 않는다). 설명 `text` 는 '지능의'가 든 문장을 앞세워 문장 경계에서 자르고, 140자를 넘으면 마지막 쉼표나 공백에서 줄임표로 끝낸다. [관찰: 2026-12-05 `spells` 표에서 기민한 정신(30812), 비전 작렬(400574), 태우기, 충격과 공포 등]
  - `effects[max_mana]`: 지능 1당 최대 마나 15. `[미검증]` 출처 상태: 검색 결과 요약으로만 봤고(여러 가이드가 같은 값, 답 기록 92EP5N-001 도 인용) 직접 연 문서(warcraft.wiki.gg Intellect, Attributes_(pre-6.0))에는 마나 수치가 없었다. 응답의 `basis` 는 이 작성 과정을 적지 않고 '클래식 일반 규칙이다. 포에버에서는 확인하지 못했다' 로만 말하며, 상태 `status="unverified"` 는 그대로다. 치명타 54 의 `checked` 도 같은 방식으로 '포에버 마법사 가이드를 인용한 값이고 직접 확인하지 못함' 이다.
  - `effects[spell_crit_chance]`: 지능에 선형 비례하고 환산율은 직업·레벨마다 다르다. 참고치는 **마법사 60레벨**에서 지능 54~59.5당 1%(1포인트 ≈ 0.017~0.019%p)뿐이다(열어서 확인한 값은 59.5 하나다(warcraft.wiki.gg Attributes_(pre-6.0)). 54 는 포에버 마법사 가이드를 인용한 검색 요약·답 기록으로만 봤고 본문은 열지 못했다. 다른 자료 59, 69.88로 상충. 응답의 `reference.checked` 가 값마다 이 상태를 적는다). `at_player_level` 은 플레이어가 마법사 60레벨일 때만 값이고, 그 밖의 레벨·직업은 `"확인하지 못함"`(28레벨 값을 60레벨 참고치로 대신하지 않는다). `[미검증]`: 포에버 클라이언트에서 직접 확인하지 못했다.
  - `unknown`(확인하지 못한 것 목록)과 `answer_rule`(주문 피해를 직접 늘린다고 쓰지 않는다, 특성 포인트 이야기가 아니다, 모르는 수치는 모른다고 쓴다)을 함께 준다.
- **다른 능력치**: `known=false` 와 `caveat`(환산표가 없으니 수치를 지어내지 말고 확인하지 못했다고 답한다). 환산 값을 지어내지 않는다.
- **사전 조회**: 질문이 능력치 1포인트·효과 질문이면(`stat_effects.stat_effect_signal`) `local_list(kind=gear, stat=<낱말>, limit=1)` 를 사전 조회에 넣는다(`prefetch.py`, 이름 일치가 아니라 `matches` 에는 안 넣는다). 이때 '지능 1포인트'의 '포인트'는 특성 포인트 낱말로 세지 않아 `local_talent` 사전 조회가 붙지 않는다.
- **낱말 규칙**: `지능|민첩성|정신력`(조사 허용, '신비한 지능'·'확장된 지능' 주문 이름과 '지능적' 같은 낱말은 제외), `힘|체력`은 숫자·포인트·점과 붙을 때만. '포인트'·'점' 뒤에는 조사(은 는 이 가 당 의 에 로 도 만 를 을 과 와 마다 씩 에서 으로 …)가 붙어도 능력치 포인트 표현이다('지능 1포인트당 마나', '지능 한 포인트는'). 그 밖의 한글이 이어지면('포인트제') 지우지 않는다. 특성 포인트 질문('특성 1포인트 더', '냉기 트리 포인트')은 능력치 낱말이 없어 그대로 `local_talent` 로 간다. '기능 N포인트'(숫자 필수)는 같은 질문에 효과, 영향, 마나, 치명, 주문, 데미지, 피해, 스킬, 공격력, 치유, 스탯, 능력치 중 하나가 있을 때만 지능의 오타로 읽고, 하네스가 답 첫 문장에서 그렇게 읽었다고 밝히게 한다. 그런 낱말이 없는 '새로운 기능 2포인트 업데이트', '애드온 기능 1포인트 개선', '기능 2점 추가' 는 고치지 않는다. '기능'만 있는 질문도 고치지 않는다(흔한 낱말이라 오탐 위험).
- **한계** `[미검증]`:
  - 지시어 없는 후속 질문('라이딩 스킬은 얼마나 들어?', '화염으로 바꾸면 어때요')은 이전 대화와 낱말을 공유하지 않으면 fresh 로 처리되어 이전 맥락을 못 본다. 이어 묻기 표지(지시어, 접속어, 8자 미만)가 있어야 맥락이 유지된다(`docs/19` 5.9).
  - 재질문 기준(유사도 0.8)에도 대상 이름 한 낱말만 바뀐 같은 틀의 질문(유사도 0.86~0.87)이 재질문으로 잡혀 이전 답이 숨겨질 수 있다. 진짜 재질문과 같은 대역이라 기준으로는 가를 수 없다.
  - 능력치 낱말은 지능·민첩·정신력·힘·체력(한국어)만 본다. '공격력 1포인트', 영문 'INT', 'intellect', 능력치끼리 비교('지능 vs 정신력')는 `stat_effect` 가 붙지 않거나(낱말 없음) 한 능력치만 붙는다. 비교 질문에서는 먼저 나온 낱말의 효과만 사전 조회된다.
- 시험: `test_int_stat.py`.
- **평가(실제 모델 호출, 2026-12-05)** `[관찰]`: `bench/eval_int_stat.json` 4문항(INT-001 "지능-" 질문, INT-002 같은 질문 + 1턴 오해석 스레드 메모리 주입, INT-003 새 스레드 질문(92EP5N), INT-004 "기능" 오타 질문). 모두 특성 포인트를 설명하지 않았고, 지능이 주문 공격력을 직접 올리지 않는다고 답했으며 마나 약 15와 치명타(60레벨 참고치 0.017~0.019%p, 28레벨 값은 확인하지 못함)를 말했다. 답 비용 합계 $0.025, 채점 심사 $0.075, 전체 96.2(acc 96.4). INT-004 는 첫 문장에서 '기능'을 '지능'의 오타로 읽었다고 밝혔다. `thread` 문항 필드는 서비스 `assemble()` 결과와 같은 형식이고 `eval_state.build` 가 질의에 넣는다.
- **재평가(실제 모델 호출, 2026-12-05, 조사 규칙·재질문 0.8·마나 `basis` 문구 반영)** `[관찰]`: 같은 4문항 전체 98.33(acc 98.90), 답 비용 합계 $0.0096, 채점 심사 $0.061. 모든 답이 지능은 주문 공격력을 직접 올리지 않는다고 했고 특성 포인트를 설명하지 않았다. 마나는 '클래식 일반 규칙으로는 지능 1당 15이지만 포에버에서는 확인하지 못했습니다'로 답했고 검색 요약·열어서 확인 같은 작성 과정 서술은 없었다. 예외는 비전 작렬 문장이 잘리지 않고 인용됐다.


## 39. 받는 곳과 하는 곳이 다른 퀘스트: `local_zone_quests` 의 `also_here` (사용자 보고 2026-12-05, `fix/quest-giver-elsewhere`)

`[관찰]` 「실종된 사신」(1241~1265 등 한 연퀘)은 그늘숲 NPC(순찰대원 바커스 840)가 시작·완료하는 단계가 있지만 `quests.zone_id`(퀘스트 분류 지역)가 연퀘 전체에서 스톰윈드(1519)로 같다.
`local_zone_quests` 의 `key_quests` 는 이 `zone_id` 로만 고르므로 그늘숲 목록에는 이 연퀘가 없다. 시작·완료·목표 NPC의 실제 위치는 `key_quests` 규칙에 들어 있지 않다.
그래서 위치로 찾은 퀘스트를 `also_here` 에 따로 싣는다.

### 39.1 규칙
- `key_quests`(분류 지역 기준)는 그대로 둔다. 새 키 `also_here` 는 응답에서 `key_quests` 바로 앞에 둔다(사전 조회 블록 6KB 에서 뒤쪽이 잘려도 남는다, 39.4). 후보가 없으면 키가 없다(응답 바이트 불변).
- 후보: `quests.zone_id > 0` 이고 그 지역 트리(`areas` 하위 포함) 밖인데, 아래 중 하나가 이 지역에 스폰하는 퀘스트. 근거 NPC·오브젝트 위치는 `locations`(role=spawn)의 `area_id` 로 본다.
  - `basis=ender`: 완료 NPC·오브젝트(`quests.enders`)
  - `basis=objective_npc`: 목표 몹·NPC(`quest_objective_npcs`: `creature`, `killcredit`, 퀘스트 아이템을 떨구는 `item_drop`; 항목마다 `via`)
  - `basis=starter`: 시작 NPC·오브젝트(`quests.starters`). 일지에 이미 있는 퀘스트는 제외한다(받은 뒤 남은 일은 시작 NPC가 아니라 다른 곳에 있다).
  - 우선순위는 ender, objective_npc, starter 순이다(여럿이 맞으면 앞의 것이 `basis`).
- 위치 근거가 없으면 지어내지 않는다. 시작·완료·목표 NPC가 이 지역에 스폰한다는 행이 없는 퀘스트는 이 목록에 없다. 프로필이 있고 일지의 퀘스트 중 시작·완료·목표 NPC 위치가 하나도 없는 것은
  `also_here.in_log_location_unknown`(`count`, `ids` 최대 5, `note`)으로 따로 알린다(이 지역에서 하는지 알 수 없다는 뜻이고 아니라는 뜻이 아니다).
- 필터는 `key_quests` 와 같다: 반대 진영, 종족, 직업 제외, 이미 완료·추정 완료·건너뛴 소개 퀘스트 제외(`_gate`). `faction_filtered` 등 응답 건수에는 이 목록의 제외를 세지 않는다.
- 연퀘: 후보끼리 이어진 단계(다음 퀘스트·선행 관계)는 한 묶음으로 보고 지금 단계만 싣는다. 일지에 있는 단계가 있으면 그 단계(들), 없으면 받을 수 있는 가장 앞 단계, 모두 선행 미충족이면 맨 앞 단계.
  항목의 `more_steps_here` 는 묶음에서 줄인 이어진 단계 수, `also_here.series_steps_collapsed` 는 전체 합계(`_chain_graph` 재사용).
- 순서: 일지에 있는 퀘스트(`state=in_log_complete`, `in_log`)가 맨 위, 그다음 선행 미충족(`available=false`)이 뒤, 플레이어 레벨 ±3 이내 우선, ender·objective_npc 가 starter 보다 앞, 레벨 근접, id.
  일지의 퀘스트에는 `progress`(`objectives_done`, `objectives_total`, `remaining` 최대 3)가 붙는다(`_quest_progress` 재사용).
- 항목 필드(`key_quests` 항목과 같은 이름·모양): `kind`, `id`, `level`, `min_level`, 이름(`name_ko`/`name_en`+`name_ko_missing`, `display_name`), `chain_start`, `basis`, `available`, `state`, `progress`,
  `blocked_by`+`blocked_mode`, `starter`, `ender`/`ender_same_as_starter`, `objective_npcs`, `objectives`(70자), `next_quest`(`kind`, `id`, 이름), `exclusive_with`(택일 퀘스트 id 최대 4),
  `more_steps_here`, `status`(`community`). `starter`·`ender` 는 NPC 요약과 `zone`(받은 곳, 하는 곳). 이 지역 NPC에는 `here:true` 와 이 지역의 좌표만 싣고,
  다른 지역 NPC는 이름과 `zone` 만 싣는다. 순찰 NPC는 `roaming:true` 와 경로 요약(`route.map_name`, `route.pattern_ko`)만 싣고 응답 끝에 `roaming_note` 가 붙는다.
  항목 하나는 약 500~860바이트(중앙값 630)다.

### 39.2 한도와 12KB 예산
- 상한: `also_here` 는 `min(limit, 6)` 건까지다(`ALSO_HERE_MAX=6`). 6건을 넘는 후보는 `limit` 를 올려도 더 보이지 않고, 도구에 이를 넘겨 받는 인자가 없다.
  못 실은 수는 `not_shown`, 전체 수는 `total`(묶음을 줄인 뒤의 수)로 항상 드러난다. 가시덤불 골짜기(`total` 79, 6건 표시)처럼 후보가 많으면 `total` 이 전체 규모를 알려 준다.
- `not_shown_reason`: `limit`(`limit` 가 6보다 작아서, 올리면 늘어난다), `cap`(한 번에 싣는 상한 6건, `cap_note` 가 이를 적는다), `size`(12KB 한도, `retry_hint` 가 `limit` 를 줄이라고 안내한다).
- 12KB 예산은 응답을 실제로 조립해 직렬화한 길이(포에버 메모 꼬리 `forever_note*`, `shown`, `not_shown`, `not_shown_reason`, `retry_hint`, `cap_note`, `roaming_note` 포함)로 센다. 상수로 잡은 꼬리 예산은 없다.
- 순서: ① 일지에 있는 항목과 최소 3건(`ALSO_HERE_RESERVE`)을 `key_quests` 보다 먼저 확보한다(후보가 3건보다 적으면 있는 만큼, 한도에 안 들어가면 줄인다).
  ② `key_quests` 를 남은 바이트에 순위순으로 담는다(못 담으면 `truncated_by_size`, `not_shown`). ③ 나머지 `also_here` 를 그 뒤 남은 바이트에 담는다.
  `limit` 가 커서 `key_quests` 가 12KB 를 채워도 후보가 있으면 `also_here` 가 최소 2~3건 남는다. 일지에 있는 항목 우선 규칙은 그대로다.
- 응답이 포에버 메모 꼬리까지 12KB 안이라 `_forever_attach` 가 본문 목록을 반으로 자르지 않는다(`shown` 과 목록 길이가 같다).
- 후보가 없는 응답(`also_here` 키 없음)은 기존 규칙(여유 300바이트)을 쓴다. 포에버 메모가 붙는 응답은 그 꼬리의 크기까지 센다: 메모가 없으면 기존 응답과 바이트까지 같고, 메모 꼬리가 한도를 넘기면 `key_quests` 를 반으로 자르지 않고 그만큼 적게 싣는다(`shown` 과 목록 길이가 같다).
- 호환: 위치 표(`locations`)에 행이 없거나 시작·완료 열(`starters`, `enders`)·`areas` 표가 없거나 JSON 이 깨진 행이 있어도 오류 없이 지나가고 키가 없다. `quest_objective_npcs` 표가 없으면 목표 근거만 빠진다.
  DB 를 다시 만들 필요가 없다(기존 표만 읽는다). SQLite JSON1(`json_each`, `json_valid`)을 쓴다.

### 39.3 `local_quest`, `local_npc`, `local_chain` 은 지역 분류와 무관하다
`local_quest` 는 `starters[]`, `enders[]`(각각 `ui_map_id`, `x`, `y`)와 `zone_id` 를 주고, `local_npc` 는 `quest_starts`, `quest_ends` 를 준다. 받는 곳과 완료 위치가 다른 것은 이 필드로 이미 드러난다.
이름이나 id 로 물을 때(`local_search`, 이름 해석)도 지역 분류와 무관하게 퀘스트를 찾는다. 지역을 기준으로 퀘스트를 고르는 곳은 `local_zone_quests` 뿐이라 이 도구에만 규칙이 있다.
`local_level_route` 와 `local_zone_xp` 의 지역별 퀘스트 수·경험치는 분류 지역(`zone_id`) 기준이다 `[관찰]`.

### 39.4 사전 조회 블록(`prefetch.py`)
지역 퀘스트 질문의 사전 조회(`local_zone_quests`, `limit 8`)는 블록 상한 6,000바이트에서 뒤쪽이 잘린다. `also_here` 가 `key_quests` 앞에 있어 잘리지 않고,
`_trim_zone_quests` 가 블록용으로 `also_here` 를 앞 3건(`ZONE_BLOCK_ALSO_HERE`)으로 줄이며 목표문과 순찰 경로 요약을 빼고 `not_shown_reason:"block"` 으로 못 실은 수를 밝힌다.
그 결과 블록에 `also_here` 3건과 `key_quests` 5~7건이 남는다 `[관찰, 스톰윈드·그늘숲·엘윈 숲·다르나서스, 레벨 10~28]`. 도구를 직접 부른 응답은 줄이지 않는다.
키 순서와 응답 필드는 `TOOLS` 정의(이름, 설명, 입력 스키마)에 들어 있지 않아 해시에 영향이 없다. `TOOLS` 앞 도구 정의 해시 접두 `7442b79b…`, `8d06958b…`, `59d70250…`, `296982fd…` 와 기본 시스템 프롬프트 상수는 그대로다(시험 `test_sells_list.py`, `test_giver_elsewhere.py`).

### 39.5 한계 `[미검증]` / `[관찰]`
- `[관찰]` 목표가 오브젝트(상호작용)·아이템 수집·탐험인 퀘스트는 `quest_objective_npcs` 에 행이 없어 위치 근거가 시작·완료 NPC 뿐이다. 완료 NPC가 다른 지역이고 목표가 이 지역의 오브젝트인 퀘스트는 목록에 없다.
- `[관찰]` `item_drop` 은 그 아이템을 떨구는 몹이 이 지역에도 스폰한다는 뜻일 뿐이다. 그 몹이 여러 지역에 스폰하면 다른 지역에서도 같은 퀘스트가 후보가 된다.
- `[관찰]` `locations.area_id` 는 상위 지역이다(NPC 위치 101,906행 모두 상위 지역, 83행은 값 없음). 하위 지역(마을 등) 이름으로 물었을 때 그 지역에 직접 붙은 퀘스트가 있으면 `also_here` 는 비어 있다(상위 지역으로 올라간 경우만 상위 지역 기준).
  하위 지역에 직접 붙은 퀘스트가 없어 상위 지역 기준으로 다시 본 경우(`zone_scope`)는 상위 지역 전체의 NPC로 후보를 찾는다.
- `[관찰]` 한 번에 6건만 보인다(39.2). 후보가 6건보다 많은 지역(가시덤불 골짜기 79건 등)에서는 `total` 과 `not_shown` 으로 규모만 알리고, 나머지는 `local_quest`·`local_npc`(`quest_starts`, `quest_ends`)로 하나씩 확인한다.
- `[관찰]` 한 연퀘의 이어진 단계가 모두 같은 `zone_id` 라서 묶음 규칙이 필요하다(1243~1245 가 그늘숲에서 하나로 보인다).
- `[미검증]` 포에버 클라이언트에서 같은 단계가 같은 지역 NPC에게 이어지는지 미확인이다. 위치는 QuestieDB 원천의 스폰 좌표다.
- `[관찰]` 시작 NPC가 이 지역인데 `zone_id` 가 다른 퀘스트도 `basis=starter` 로 들어온다(전체 4,708개 중 시작 지역과 `zone_id` 지역이 다른 퀘스트 973개).
- `[관찰]` 하네스 신호 `zone_quest_signal` 은 키워드 규칙이라 지시어(여기, 이 지역, `<지명>에서 할/받을 … 퀘`)가 있는 문장에 켜진다. 지시어가 없는 질문은 켜지지 않고
  (예 '실종된 사신 지금 어디서 해?', '그늘숲 퀘스트 뭐 있어'), 지시어가 있어도 지역 목록을 묻지 않는 문장에는 켜질 수 있다(예 '여기서 받은 퀘스트 보상 뭐야', '스톰윈드에서 받는 퀘스트 선행이 뭐야').
  꺼져 있어도 `also_here` 는 응답에 있고 안내 꼬리 `ZONE_QUEST_NOTICE` 만 없다. 신호는 넓히지 않는다(오탐이 늘면 다른 질문의 프롬프트가 길어진다).
- `[관찰]` `locations.area_id` 에 인덱스가 없어 후보 조회(`json_each` 로 NPC 집합 비교)는 지역당 약 0.2초(중앙값)다. 인덱스는 DB 빌드 단계의 선택 사항이라 두지 않는다.

### 39.6 시험
`tools/wowf_ask/test_giver_elsewhere.py`: 합성 DB·합성 프로필(규칙, 필터, 연퀘 묶음, 한도와 사유, 12KB 예약, 포에버 꼬리, 항목 필드, 사전 조회 줄임), 실제 DB(읽기 전용: 그늘숲 사례, `limit` 30에서도 「실종된 사신」 유지, 다르나서스 꼬리, 지역 9곳 스윕, 스톰윈드 사전 조회 블록). 환경변수 `WOWF_FULL_SWEEP=1` 이면 스윕이 위치가 있는 모든 지역(90곳) x `limit` 8/15/30 x 프로필 유무 x 진영 2(1,080호출, 5분 안팎)로 늘어난다.
스윕 기준(합성 프로필, 레벨 30): 옛 코드는 후보가 있는데 `also_here` 0건인 호출이 155건, 2건 미만이 161건, 12KB 응답에서 본문 목록이 반으로 잘린 호출이 8건이었다. 지금은 모두 0건이고 최대 응답은 12,286바이트다.

## 40. 용어 '연퀘': 이어지는 퀘스트 묶음 (사용자 결정 2026-12-05, `fix/term-yeonque`)

이어지는 퀘스트 묶음은 한글 은어 '연퀘'로 부릅니다.
"연작", "체인퀘스트", "체인 퀘스트"는 사용자와 모델이 읽는 글에 쓰지 않습니다.
코드 식별자(`chain_start`, `chain_length`, `next_quest`, `local_chain`, `local_quest_series`)와 영어 필드명은 그대로입니다.

### 40.1 모델이 읽는 문구 `[관찰]`
- 같은 시작 NPC에서 이어지는 묶음은 `local_zone_quests` 응답의 `chain_start`, `chain_length`(단계 수, `key_quests` 항목), `next_quest`, `more_steps_here`(`also_here` 항목), `series_steps_collapsed` 로 표현됩니다.
- 저장소 전체에 "연작"이라는 낱말은 없습니다.
- 모델이 읽는 한국어 문구는 아래 위치에서 '연퀘'를 씁니다.

### 40.2 용어를 쓰는 위치 `[관찰]`
| 위치 | 문구 |
|---|---|
| `local_zone_quests` 의 `ranking` | "연퀘 시작점(chain_start, 후속 있음) > 긴 연퀘(chain_length) > 레벨 근접" |
| `local_zone_xp` 의 `progress_note` | "선행이 다른 지역에 있는 연퀘는 못 셌다" |
| `local_chain` 지역 폴백 `note` | "큐레이션 연퀘가 아니라 DB 의 선행·후속 퀘스트 관계로 구성한 추정", "연퀘를 찾지 못했다"(0건) |
| `local_chain` 오류 문장 | "큐레이션 연퀘 표가 없습니다", "그 이름의 큐레이션 연퀘가 없습니다" |
| `local_chain` 의 `progress_basis_note`, `local_quest_series` 위키 연퀘 `use` | "연퀘 순서대로 정렬했다", "위키 연퀘를 따른다" |
| 진행 사실 문장(`progress.py` `_chain`) | "연퀘: <이름> 완료 N/M, 현재 <단계>", "연퀘: <이름> 모두 완료 N/M, 다음 단계 없음" |
| `QUEST_HARNESS` 2번 | "연퀘는 앞 퀘스트를 끝내야 다음이 열린다"(994자) |
| `ZONE_QUEST_NOTICE`(지역 퀘스트 질문 꼬리) | 끝 문장 "이어지는 퀘스트 묶음은 '연퀘'라고 부른다."(220자, 시험 상한 220자) |

`ranking` 이 `chain_start`, `chain_length` 이름을 함께 적어서 그늘숲 `local_zone_quests` 응답은 11,910바이트이고 12KB(12,288바이트) 안입니다.

### 40.3 캐시와 예산 `[관찰]`
- `TOOLS` 정의와 `SYSTEM_PROMPT` 는 용어 때문에 바꾸지 않습니다.
  `TOOLS[:-5]` `7442b79b`, `TOOLS[:-2]` `8d06958b`, `TOOLS[:-1]` `59d70250`, `TOOLS` 전체 `296982fd`, 키 정렬 직렬화 29개 `33037393`, `SYSTEM_PROMPT` `62daab772287` 입니다.
- `QUEST_HARNESS` 는 994자로 모듈 상한 1000자 안입니다.
  범주 골든(`test_categories_golden.json`)은 그대로이고, 시험은 2번 문장의 '연퀘는'을 골든 기준 낱말로 되돌려 비교합니다.
- `claude_runner.py` 의 시스템 프롬프트 문장(`LOCAL_PROMPT`, `CHAIN_PROMPT`, `WIKI_PROMPT` 등)과 `TOOLS` 설명문에는 "체인"이 있습니다.
  바꾸면 접두 캐시가 달라지므로 용어 때문에 건드리지 않습니다.
- 용어 강제는 프롬프트가 아니라 서비스의 후처리가 맡습니다(40.6).
  `claude_runner.py`, `local_mcp.py`, 프롬프트 상수, `QUEST_HARNESS`(994자), `ZONE_QUEST_NOTICE`(220자)는 후처리 때문에 바뀌지 않았고, 후처리는 접두 캐시와 무관합니다.

### 40.4 사용자 화면과 남은 곳 `[관찰]`
- 진행 사실 문장은 `facts_from_tool_result`(`progress.py`)가 도구 결과 템플릿으로 만듭니다.
  `service.py` 의 진행 추적이 이 문장을 슬롯 진행 레코드, 대시보드 진행 이벤트, 확인된 사실만으로 내는 최종 답(`FALLBACK_HEAD` 뒤 줄)에 싣습니다.
  `claude_runner.py`, `memory.py`, `prefetch.py` 는 이 문장을 읽지 않아 접두(TOOLS, 시스템 프롬프트)에 들어가지 않고 사용자 화면에 보입니다.
  폴백 최종 답이 스레드에 저장되면 다음 턴의 이전 답 요약으로만 들어갈 수 있습니다(재질문이면 숨김).
- 사용자 화면에 노출되는 "체인"을 `git grep` 으로 전수 확인했습니다.
  대시보드 정적 파일(`tools/wowf_ask/dashboard`)과 애드온 UI(`dev/WowAsk`)에는 없습니다.
  `dev/WowAsk/UI/Drag.lua`, `tests/mock_wow.py` 의 "부모 체인"은 프레임 상속 설명 주석이고, `tests/run_tests.py` 의 한 줄은 진행 말풍선 폭 시험용 가짜 라벨이라 둡니다.
- 식별자, 주석, 정규식(`categories.py` 의 신호 낱말), 질문 분류 이름, 평가 범주 이름 "인기 체인", 개발 문서(`docs/`, `README.md`, `docs/html/project-overview.html`)의 `chains`·`chain_steps` 표와 위키 chain 블록 이름은 기능 이름과 맞물려 있어 바꾸지 않습니다.
- `wiki/guides/*.md`(침낭 3페이지, 별 관측, 은어 페이지, 차이 페이지)의 "퀘스트 체인", "체인"은 모델이 `wiki_search` 와 사전 조회로 읽습니다.
  `local_chain` 단계 본문(`chain_steps` 의 설명)도 위키에서 오므로 바꾸려면 로컬 DB 를 다시 빌드해야 합니다.
  제목과 태그의 "퀘스트 체인"은 `prefetch._GENERIC_TAGS` 와 검색이 쓰므로, 고친다면 본문만 고치고 태그에는 '연퀘'를 더하는 쪽이 안전합니다.
- `ZONE_QUEST_NOTICE` 는 `zone_quest_signal` 이 켜질 때만 붙습니다(39.5).
  꺼진 질문에서는 도구 결과 문구(`ranking`, `ALSO_HERE_NOTE`)가 용어를 이끌고, 모델이 그래도 낱말을 어기면 서비스가 확정 단계에서 `연퀘`로 바꿉니다(40.6).
- 모델이 쓰는 "시리즈"는 막지 않습니다(`series_note`, `other_series` 필드 이름 때문입니다).
  후처리도 "시리즈"와 단독 "체인"(체인 갑옷)은 바꾸지 않습니다.

### 40.5 시험과 실제 모델 확인
- `test_term_yeonque.py`(13건): 안내 꼬리와 하네스에 용어가 있고 금지어("연작", "체인퀘스트", "체인")가 없음, 합성 DB 와 그늘숲 실제 DB 의 `local_zone_quests`·`local_quest_series`·`local_quest`·`local_chain` 응답에 금지어가 없음, `local_chain` 지역 폴백 `note`(건수 있음, 0건)·오류 문장·`progress_basis_note` 에 금지어가 없음, `ranking` 문구, 응답 12KB 이내.
  실제 DB 시험 3건(`RealDb`)은 `WOWF_REAL_DB` 나 `data/db/local.sqlite` 가 없으면 건너뜁니다.
- `test_term_yeonque_post.py`(27건): 후처리의 순수 함수와 서비스 경로를 확인합니다.
  치환·조사 교정(해요체 `이에요`·`이야`·`이랑`·`이었`, 중복 줄이기 뒤 조사, `이므로`·`이름` 경계)·체인 퀘스트 계열 낱말·중복 줄이기·바꾸지 않는 낱말·토큰/코드/주소 보호·멱등·긴 줄과 합계 한도·질문 속 따옴표 인용 보호·`normalize_res` 필드 범위를 단위로 확인합니다.
  무작위 조합 400건(고정 시드)으로 멱등, 글자 수 비증가, 닫힌 토큰 보존을 확인합니다.
  서비스 경로로는 최종 답(슬롯, 기록의 `headline`, 대화 기억, 캐시), 줄 먼저 쓰기, 빠른 답과 자세한 답, 살린 답, 확인된 사실 폴백, 캐시 적중, 질문 인용 보호, 후처리 예외 때 원문 그대로 나가고 경고 두 줄이 남는 것, 빠른 답의 `_finalize` 가 실패했을 때 `_finish` 가 `answers` 를 바꾸는 것을 확인하고, 사용자가 지적한 실제 답(`D4A66Y-001`)의 두 문장이 `[연퀘 순서] …`, `'데피아즈단' 연퀘의 5단계입니다`로 나오는지 봅니다.
  실제 DB 시험은 모든 텍스트 열에 이 낱말이 없음을 확인하며 DB 가 없으면 건너뜁니다.
  변이 시험으로 치환 제거, 토큰 보호 제거, `_finish` 호출 제거, `_finalize` 호출 제거, `_finish` 의 `answers` 호출 제거, 조사 교정 제거, 조사 `이` 경계 제거, 해요체 조사 제거, 중복 뒤 조사 교정 제거, 예외 폴백 제거, 경고 로그 제거, 따옴표 보호 제거가 모두 실패로 잡힘을 확인했습니다.
- 진행 사실 문장은 `test_progress.py` 가 "연퀘: …" 로 고정합니다.
- 실제 모델 확인: 기본 답 모델 haiku, `bench/eval_run.py`, 채점 없음, 서비스 8777 미사용, 그늘숲 28레벨 얼라이언스 마법사, 진행 정보 없음, 사전 조회 켬.
  지금 위치에서 할 퀘스트를 묻는 3문항을 한 번씩 돌린 답에서 "연작"은 0회, "연퀘"는 14회, "체인"은 1회입니다.
  "체인" 1회는 별 관측 위키 본문을 읽은 질문에서 나왔습니다.
  답 비용은 합계 $0.0264 입니다.
  문항 수가 적어 효과 크기는 판단할 수 없습니다.

### 40.6 모델이 낱말을 어겨도 서비스가 바꿉니다 `[관찰]` (사용자 지적 2026-12-05 `D4A66Y-001`)
"설명 해줘" 같이 연퀘 낱말이 없는 질문에는 안내 꼬리가 붙지 않아 모델이 `연작`을 썼습니다(`[연작 순서]`, `'데피아즈단' 연작의 5단계`).
프롬프트에 기대지 않고 서비스가 확정 단계에서 `연퀘`로 바꿉니다.
- 함수: `tools/wowf_ask/wask/term_yeonque.py` 의 `normalize(text, keep)`(문자열), `normalize_res(res, question)`(답 결과), `normalize_answers`(누적 답)입니다.
  표준 라이브러리만 쓰는 순수 함수이고, 글자 수가 늘지 않으며(줄 700자·합계 한도에 영향이 없습니다), 두 번 적용해도 결과가 같습니다.
- 적용 지점은 `service.py` 의 두 곳입니다.
  `AskService._finalize` 끝은 줄 먼저 쓰기(`_on_lines`), 빠른 답, 자세한 답, 살린 답이 모두 지나는 곳입니다.
  `AskService._finish` 맨 앞(답이 성공일 때)은 캐시 적중, 확인된 사실 폴백, 슬롯 쓰기, 질의 기록, 대화 기억(`_add_turn`, `_thread_turn`)보다 앞입니다.
  캐시 적중은 `_finalize` 를 거치지 않으므로 이미 저장된 옛 항목도 여기서 바뀝니다.
  후처리가 실패해도 답은 원문 그대로 나갑니다(`_term_yeonque`).
  경고 로그("용어 후처리 실패")는 `_finalize` 와 `_finish` 에서 한 번씩, 모두 두 줄 남습니다.
  빠른 답의 `_finalize` 가 예외를 내면 원문이 `answers` 로 들어가므로 최종 기록(`_finish`)이 `answers` 도 한 번 더 바꿉니다.
- 바꾸는 필드는 `lines`, `src`, `rq`, `noted`, `report`(headline, sections, table, caveats), `answers[].lines` 입니다.
- 바꾸는 낱말은 아래와 같고 조사는 받침에 맞춥니다.
  받침이 있는 `연작`, `퀘스트 연작`, `퀘스트 체인`은 연작이→연퀘가, 은→는, 을→를, 과→와, 으로→로, 이다→다, 이에요→예요, 이야→야, 이랑→랑, 이었→였처럼 고칩니다.
  `이므로`, `이자`, `이름`처럼 조사 '이'가 아닌 말은 앞 낱말만 바꾸고 그대로 둡니다(`연퀘이므로`).
  받침이 없는 `연작 퀘스트`, `체인 퀘스트`, `체인퀘스트`는 조사를 그대로 둡니다.
  바꾸면서 생긴 `연퀘(연퀘)`, `연퀘, 연퀘` 중복은 하나로 줄입니다.
  보호 구간(토큰·코드·주소) 사이 조각에서 무엇이든 바뀌면 그 조각에 원래 있던 중복도 줄입니다(예: `연퀘, 연퀘와 연작`→`연퀘와 연퀘`).
  중복을 줄인 뒤에는 남은 `연퀘`에 붙은 조사를 한 번 더 고칩니다(`이 연작(연퀘)은`→`이 연퀘는`).
- 바꾸지 않는 것은 아래와 같습니다.
  참조 토큰 `{q:..}`, `{g:..}` 등(닫히지 않은 토큰 포함)과 그 안의 이름, 백틱 코드, 주소, 질문에 사용자가 쓴 따옴표 인용(그 안에 이 낱말이 있을 때만), 낱말 단독 `체인`(체인 갑옷), `시리즈`입니다.
  `refs`, `entities_used`, `sources` 의 이름과 제목은 DB·출처 원본이라 건드리지 않습니다.
- DB 이름 충돌: 메인 DB 의 모든 텍스트 열(퀘스트·NPC·아이템·오브젝트·지역·연퀘 표 등)에 `연작`, `체인 퀘스트`, `퀘스트 체인`, `시리즈`가 없습니다 `[관찰]`.
  위키 제목과 태그의 "퀘스트 체인"은 모델이 답에 옮겨 쓰면 `연퀘`로 바뀝니다.
- 빈도 `[관찰]`: 2026-12-05 `data/ask/queries.jsonl` 113건(`lines`와 `headline`) 중 `연작`이 든 기록은 10건, 체인 퀘스트 계열(`체인 퀘스트`, `퀘스트 체인`)은 0건, `시리즈` 8건, `체인`(단독 포함) 20건입니다.
- 이 후처리는 모델 호출을 늘리지 않고 접두 캐시 해시를 바꾸지 않습니다.
  이미 실행 중인 서비스에는 재시작 뒤부터 적용됩니다.
- 근거 검증(`grounding.py`)의 단계 수 주장은 `8단계 체인`뿐 아니라 `8단계 연퀘`도 인식합니다(후처리 뒤 문장).
  `eval_grounding.py --rescore` 로 기준 실행(2026-12-03)을 다시 채점한 결과는 이 변경 전후로 같습니다.

#### 알려진 한계 `[관찰]`
- 다른 뜻의 낱말도 바뀝니다. `연작가`, `연작품`, `연작시`, `연작 소설`의 `연작`도 `연퀘`가 됩니다. 게임 답에서는 쓰이지 않는 낱말입니다.
- 굵게 표시 뒤의 조사는 고치지 못합니다(`**연작**을`→`**연퀘**을`). 낱말과 조사 사이에 기호가 있기 때문입니다.
- 스킴 없는 주소(`www.`로 시작)는 보호하지 않습니다. `http://`, `https://` 주소만 보호합니다.
- 사용자가 따옴표 없이 `연작이 뭐야`라고 물으면 그 낱말을 설명하는 답도 `연퀘`로 바뀝니다. 따옴표 인용은 질문에 쓴 모양 그대로 되풀이할 때만 보호합니다.
- 캐시에서 꺼낸 답도 `_finish` 에서 이 후처리를 거칩니다. `term_yeonque.py` 는 답 캐시 epoch 의 재료(`service.EPOCH_FILES`, `docs/11` 45절)라서 이 파일을 고치면 이전 지문으로 저장된 답 캐시 항목을 쓰지 않습니다.
  `service.py` 의 `_finalize`, `_term_yeonque` 본문도 지문에 들어갑니다(`service.EPOCH_SERVICE_NAMES`). 호출 순서·조립을 바꿀 때는 `CACHE_SCHEMA` 를 올립니다.
- 진행 기록(`_write_progress_record`)은 후처리 대상이 아닙니다. 도구 결과 템플릿이 만든 문장이라 지금은 이 낱말이 없습니다.
  `chain_steps` 본문은 위키에서 오므로 DB 를 다시 빌드할 때 낱말이 들어올 수 있고, 그 경우 도구 결과를 읽는 모델이 옮겨 쓴 답만 후처리로 바뀝니다.

## 41. 클라이언트 캐시(WDB) NPC 한국어 이름 `client_wdb` (사용자 결정 2026-12-05)

퀘스트 시작·완료 NPC 의 한국어 이름이 원천 어디에도 없을 때 포에버 클라이언트의 캐시에서 이름을 학습해 채웁니다.
정책은 `override_policy.json` 의 `ko_fill_client_wdb`(fill_only)입니다.
사용자 결정(`docs/24` D2): 게임 클라이언트 캐시(`creaturecache.wdb`)를 읽는 방식은 개발 과정에서 학습 방식으로 씁니다.
배포 후에는 유지할 수 없는 방식입니다.

### 41.1 학습 도구와 배포 경계
- WDB 파싱은 개발자 PC 에서 이름을 모으는 학습 도구입니다.
- 배포 빌드와 최종 사용자 PC 는 게임 캐시를 읽지 않습니다.
학습 결과는 DB 에 일반 행으로 들어가고 데이터 팩에도 그대로 들어갑니다(41.5).
- 캐시를 읽는 경로는 `build --npc-names` 하나입니다.
전체 `build`, `build --wago`, `build --foreverdb` 는 사이드카만 적용합니다(`client_wdb.apply`, `client_wdb.reset`).
- 이 경계는 시험으로 고정합니다(`test_client_wdb.BuildPathTest`: 전체 build 에서 `harvest` 나 캐시 파서가 불리면 실패).
- 유지하기 어려운 이유 `[관찰]`:
  - 형식 의존: 레코드 배치에 공개 문서가 없어 관찰로 맞춘 것입니다.
  클라이언트 패치로 배치가 바뀌면 읽기가 깨질 수 있습니다.
  - 비워지는 원천: 캐시는 게임이 받은 NPC 만 담고 패치나 정리 때 비워집니다(2026-12-05 기준 132건).
  - 개인 범위: 사용자 PC 의 게임이 본 것만 쌓이므로 다른 PC 에서 같은 결과를 만들 수 없습니다.
- 그래서 형식 의존이 없는 게임 안 수집(`data/db/collected/quest_titles_ko.json` 방식)이 더 안전한 길입니다.
WDB 학습은 그것이 없는 동안 개발자 PC 에서만 씁니다.

### 41.2 원천과 형식 `[관찰]`
- 파일: `<게임>/Cache/WDB/koKR/creaturecache.wdb`(기본 `C:\World of Warcraft\_forever_`, `--game-root` 나 `WOWF_GAME_ROOT` 로 바꿈).
읽기만 합니다.
- 머리말 24바이트(`WMOB`, 빌드, 로케일 `RKok`, 레코드 크기, 판) 뒤에 `(id u32, 길이 u32, 내용)` 레코드가 이어집니다.
- 내용의 오프셋 4(0부터)가 이름 길이(NUL 포함)이고 오프셋 15부터 이름입니다.
배치는 실제 캐시 132건으로 맞춘 것이고 공개 문서 근거는 없습니다 `[미검증]`.
- 이 규칙에 맞지 않는 레코드는 추측하지 않고 건너뛰어 `invalid` 로 셉니다.
머리말이 `WMOB` 가 아니거나 로케일이 koKR 이 아니면 실패합니다.
- 이름은 포에버 클라이언트가 그 id 로 받은 값입니다 `[관찰]`.
영어 이름은 캐시에 없어서 대조하지 않습니다.

### 41.3 이름 정책
판정 순서는 NFC 정규화, 공백 구분자 접기, 앞뒤 공백 제거, 길이 검사, 글자 판정입니다(`client_wdb.clean_name`).
NFD 로 들어온 한글도 NFC 로 바꾼 뒤 판정합니다.

| 경우 | 처리 |
|---|---|
| 공백 구분자(Zs: 일반 공백, NBSP, U+3000 등) | 일반 공백 하나로 접어서 씀 |
| 유니코드 범주 C*(Cc 제어문자, C1 포함, Cf 폭 없는 공백·BOM·소프트 하이픈, Cs, Co, Cn) 또는 줄·문단 구분자(Zl U+2028, Zp U+2029)가 있음 | 버림(`invalid`) |
| 앞뒤 공백을 뺀 뒤 빈 값이거나 100자 초과 | 버림(`invalid`) |
| 한글이 하나도 없음(예: `Generic Hunter Pet`) | 버림(`no_hangul`). 번역이 없는 영어 원문은 name_ko 를 NULL 로 두는 11.2절 규칙과 같습니다 |
| 한글과 한글 아닌 글자(L* 범주: 라틴, 전각 라틴, 키릴 등)가 섞임(예: `MK-II 로봇`) | 클라이언트가 보여 주는 값 그대로 씀(`mixed` 로 셈). 숫자와 기호는 섞임으로 세지 않습니다 |
| 그 밖의 한글 이름(한글 자모 포함) | 씀 |

사이드카를 읽을 때도 같은 정책을 적용합니다.

### 41.4 사이드카와 적용
- `build --npc-names`: 캐시를 읽어 `data/db/collected/npc_names_ko.json` 에 누적하고(새 id 추가, 이름이 바뀌면 최신 값) 곧바로 DB 에 적용합니다.
네트워크를 쓰지 않습니다.
- 사이드카 형식: `{"_meta": {"source": "client-wdb", "build", "harvested_at", "locale"}, "names": {"<npcID>": {"name", "build", "seen"}}}`.
- 사이드카 키는 ASCII 숫자만 받고 정수로 정규화합니다(`"0221471"` 은 221471).
같은 id 가 두 번 나오면 처음 것만 쓰고 `duplicate_ids` 로 셉니다.
전각 숫자, 위 첨자 숫자, 음수 키와 11자리 이상 숫자 키는 버립니다(11자리 이상은 `long_keys` 로 셉니다).
`build` 가 정수가 아니면 NULL 로 둡니다.
- 캐시가 비워져도 사이드카의 이름은 남습니다.
같은 사이드카로 다시 빌드하면 같은 결과가 나옵니다.
- 오류: 캐시 머리말이 다르거나 사이드카가 JSON 이 아니면 `build --npc-names` 는 `오류: …` 한 줄과 종료 코드 2로 끝납니다.
이때 사이드카와 DB 는 바뀌지 않습니다.
배포 경로(전체 build, `--wago`, `--foreverdb`)는 깨진 사이드카(JSON 이 아님, `names` 가 객체가 아님)를 건너뛰고 로그에 남깁니다.
이때와 사이드카 파일이 없을 때는 이전 실행이 채운 행을 채우기 전 값으로 되돌립니다.
적용 중 입력 오류(`WdbError`, `sqlite3.Error`, `OSError`, `ValueError`)가 나도 build 는 멈추지 않고 `npc_names.error` 에 남긴 뒤 다음 단계로 갑니다(`build.apply_npc_names`).
`TypeError`·`KeyError` 같은 프로그래밍 오류는 잡지 않아 트레이스백과 종료 코드 1로 드러납니다.
표식과 경고 줄을 더하는 것보다 잡는 예외 목록만 좁히는 쪽이 고칠 곳이 적고, `strict` 인자 없이도 종료 코드로 드러나서 이쪽을 택했습니다.
적용은 한 트랜잭션이라 어느 쪽이든 그 단계 전 상태로 남습니다.
- 적용 순서는 wago 클라이언트 DB2 채움(`ko_fill_client_db2`)과 forever-db 채움 다음, `OV.apply_sync` 앞입니다.
- 실제 우선순위:
  1. QuestieDB l10n 과 wago 값은 그대로 둡니다.
  다르면 `meta.client_wdb_report` 의 `disagree` 로만 셉니다.
  2. 사이드카 이름이 빈 칸과 forever-db 로 채운 행을 채웁니다.
  3. forever-db 값은 사이드카가 이름을 주지 않는 행에만 남습니다.
- 그래서 게임에서 그 NPC 를 다시 보기 전까지는 사이드카 이름이 더 새로운 forever-db 값보다 우선합니다.
- 다시 적용할 때는 이전 실행이 채운 행을 먼저 채우기 전 값으로 되돌린 뒤 다시 판단합니다(wago, forever-db 단계와 같은 방식).
사이드카에서 지운 id 는 원래 값으로 돌아갑니다.
- 채우기 전 값은 표 `client_wdb_prev(npc_id, name_ko, ko_source)` 와 `value_fills.source`(`… (이전 foreverdb@…: 값)`)에 남고, `meta.client_wdb_report` 의 `replaced_sample` 에도 남습니다.
다시 실행해도 같은 기록이 유지됩니다.
- 채운 행은 `ko_source='client-wdb@<캐시 빌드>'`, `value_fills(policy_id='ko_fill_client_wdb')`, `names_ko` 에도 반영합니다.
- 실행 경로: `build --wago` 와 `build --foreverdb` 는 자기 채움 전에 `client_wdb.reset` 으로 사이드카 채움을 되돌리고, 자기 채움 뒤에 다시 적용합니다.
그래서 세 경로의 NPC 이름 결과가 전체 build 와 같습니다 `[관찰]`(2026-12-05: 전체 build, `--foreverdb`, `--wago`, `--npc-names` 를 차례로 돌려 `npcs(id, name_ko, ko_source)` 와 `value_fills` 해시가 같음).

### 41.5 수집·학습값의 취급
사용자 결정(2026-12-05): 데이터 팩(`docs/33` R3)을 만들 때 수집·학습값을 거르는 단계를 두지 않습니다.
이 값들은 로컬 UI(게임 클라이언트 화면)에서 확인한 값의 수기 기록으로 보고 데이터 팩에 그대로 들어갑니다.
값은 Blizzard 게임 클라이언트에서 읽은 것이고, 와스크는 패키징된 DB 에 대한 데이터 권리를 주장하지 않습니다(사용자 결정 2026-12-05).
이 결정은 다른 원천의 권리 점검(Leatrix 허락, QuestieDB 혼재, wago)을 대신하지 않습니다(`docs/release-audit.md` 4절).
데이터 팩에 포함되는 수집값:
- `npcs` 에서 `ko_source LIKE 'client-wdb@%'`(캐시 학습) 또는 `ko_source LIKE 'addon-tooltip@%'`(애드온 툴팁 수집, 43절) 인 행의 `name_ko`, `ko_source`.
- `names_ko` 에서 같은 NPC id 의 `name_ko`.
- `value_fills` 에서 `policy_id='ko_fill_client_wdb'` 인 행.
- 표 `client_wdb_prev` 와 `meta.client_wdb_report`.
- 퀘스트 제목 사이드카 값(`quest_titles_ko` 표와 그 값으로 바뀐 `quests.name_ko`, `names_ko`).

### 41.6 현재 데이터 `[관찰]` (2026-12-05, 메인 DB 복사본에 적용)
| 항목 | 값 |
|---|---|
| 캐시 레코드 / 규칙 불일치 / 한글 없음 | 132 / 0 / 1(165189 `Generic Hunter Pet`) |
| 채운 NPC 행 / 새로 채운 행 / forever-db 값을 바꾼 행 | 19 / 6 / 1 |
| QuestieDB l10n 값과 다름(덮어쓰지 않음) | 2 |
| `npcs.name_ko` NULL | 4,872 → 4,866 |
| 퀘스트 시작·완료 NPC 의 빈 한국어 이름 | 29 → 28 |

- 예: 221471 Field Captain Palandar → 야전 지휘관 팔란다르(그늘숲 임무 I~XVIII 81730~81747 의 시작·완료 NPC).
- forever-db 값을 바꾼 행: 264850(영어 `Unknown`) 무엇인가 → 매.
교차 검증 `foreverdb_npc_name_ko` 경고가 이 1건만큼 늘어납니다.

### 41.7 포에버 차이 메모 후보(`forever_note`, DB 는 바꾸지 않음)
클래식 번역(QuestieDB l10n)과 포에버 클라이언트 캐시가 다른 NPC 입니다.
위키의 포에버 차이 메모(35절) 후보로 남깁니다.

| NPC | 영어(DB) | DB(QuestieDB l10n) | 포에버 클라이언트 캐시 | 메모 |
|---|---|---|---|---|
| 1860 | Voidwalker | 보이드워커 | 공허방랑자 | 같은 대상의 번역어가 다릅니다 `[관찰]` |
| 7559 | Spotted Rabbit | 점박이토끼 | 북극 토끼 | 포에버에서 같은 id 가 다른 NPC 일 수 있습니다(25절의 wago `Creature` 영어도 Arctic Hare) `[미검증]` |

### 41.8 회귀 지표
- `python -X utf8 tools/wowf_db/name_coverage.py` 의 `quest_npc` 줄이 퀘스트 시작·완료 NPC 의 채움률과 빈 id 목록(`--json` 의 `missing_ids`)입니다.
- 캐시가 없는 PC 에서도 빌드가 돌아야 하므로 `check` 에 기준값을 두지 않습니다.
이 지표를 빌드 전후로 비교합니다.

### 41.9 시험
`tools/wowf_db/test_client_wdb.py`:
- 합성 캐시: 이름 추출, 머리말 오류, 길이 불일치, 이름 정책(C*, 한글 없음, 섞인 이름).
- 사이드카: 누적(캐시가 비워져도 유지), 채움 규칙(빈 칸, forever-db 승격, l10n 과 wago 보존, 다름 집계), 다시 실행해도 같은 결과와 이전 값 기록, 지운 id 의 원래 값 복원과 `npcs`·`value_fills` 일치, `reset`.
- 경로: 전체 build 가 캐시를 읽지 않음, `--npc-names` 만 읽음, CLI 오류가 짧은 메시지와 종료 코드 2이고 사이드카와 DB 가 그대로임, 깨진 사이드카나 적용 중 입력 오류에도 이후 단계가 돎, `--wago`·`--foreverdb` 가 reset → 자기 채움 → 사이드카 적용 순서임.
- 사이드카: 키 정규화(앞 0, 전각·위 첨자 숫자, 중복 id, 11자리 이상 숫자 키), 적용 중 프로그래밍 오류의 롤백과 전파, `names` 가 객체가 아님, 파일이 없을 때 이전 채움 되돌림.
- 실제 캐시(`RealCacheTest`): 캐시(`WOWF_WDB_CACHE` 또는 게임 폴더)와 실제 DB(`WOWF_REAL_DB` 또는 `data/db/local.sqlite`)가 있을 때만 돕니다.
읽기 전용으로 캐시 이름과 DB 한국어 이름이 95% 이상 같은지 봅니다.
이 단계가 채운 행(`client-wdb@…`)은 채우기 전 값(`client_wdb_prev`)과 비교합니다.

### 41.10 한계 `[미검증]`
- 퀘스트 시작·완료 NPC 의 빈 이름 28개는 개발자가 게임에서 그 NPC 를 본 뒤 `build --npc-names` 를 다시 돌려야 채워집니다.
- 오브젝트 캐시(`gameobjectcache.wdb`)와 퀘스트 캐시(`questcache.wdb`)는 형식을 확인하지 않아 읽지 않습니다.
- `client_wdb_prev` 에 남은 forever-db 값은 채운 시점의 판입니다.
`build --foreverdb` 나 전체 build 가 forever-db 값을 다시 판단합니다.

## 42. 퀘스트 경험치 예상: `local_quest` 응답의 `xp_estimate` (사용자 요청 2026-12-05 4K75N8-002, `feat/quest-xp-estimate`)

질문 예: "숲 속의 늑대인간은 어디서 하고 어떤 보상과 몹이 있나요?", "이 퀘스트 하면 레벨업 할 수 있어?".
퀘스트 하나의 보상 경험치와 목표 몹 처치 경험치를 더해, 현재 경험치 기준으로 레벨 진행률과 레벨업 여부를 답에 싣습니다.
계산은 `tools/wowf_ask/wask/xp_estimate.py`(순수 함수)가 하고, 모델은 응답의 `summary` 문장을 인용합니다.

### 42.1 붙는 조건
- `local_quest` 응답에서 `forever_note*` 를 제외하면 맨 끝에 붙습니다.
  포에버 메모(`forever_note`, `forever_note_use`)가 있는 응답은 그 뒤에 메모가 옵니다(예: 395, 396, 96996).
- 앞 필드의 순서와 바이트는 그대로입니다.
- 서버가 플레이어 레벨(`--level`)을 알 때만 붙습니다.
- 퀘스트가 완료, 추정 완료, 건너뛴 브레드크럼이면 붙지 않습니다.
- 보상 경험치(`quest_xp`)도 처치 목표도 없으면 붙지 않습니다.
- 플레이어 레벨이 60 이상이면 붙지 않습니다(응답 불변).
  60은 클래식 최대 레벨이고, 포에버 최대 레벨은 확인하지 못했습니다 `[미검증]`.
- 계산 중 예외가 나면 키를 빼고 퀘스트 응답은 그대로 냅니다(표준 오류에 한 줄 기록).
- 사전 조회 블록에는 `summary`, `basis`, `use` 만 싣습니다.
  도구를 직접 부르면 구조 필드까지 받습니다.

### 42.2 처치 목표
- 대상은 `quest_objective_npcs` 의 `creature`·`killcredit` 행과 `item_drop` 행(아이템마다 하나로 묶음)이고, 최대 3개입니다.
- 이름에 `Credit`, `[DNT]`, `Marker` 가 든 NPC 는 서버 내부 표식이라 처치 대상에서 뺍니다.
- 대화·이야기 듣기·호위 대상은 처치 대상에서 뺍니다.
  판정은 목표 문장으로 합니다.
  1. 그 NPC 이름이 든 문장(이름이 든 문장이 없으면 목표 문장 전체)에 처치 동사가 있으면 처치 대상입니다.
     처치 동사는 처치, 해치우, 죽이, 물리치·물리친, 쓰러뜨·쓰러트, 격퇴, 퇴치, 처단, 암살, 싸워 이기기, 제압, 전면전, '죽음을', 'N마리' 등입니다.
  2. 없을 때, 이름이 든 문장에 대화·보고·호위 낱말(대화, 돌아가, 말을 걸, 이야기, 만나, 보고하, 보호, 기다 등)이 있으면 처치 대상이 아닙니다.
  3. 그 밖에는 목표 문장 전체에 처치 동사가 있으면 처치 대상입니다.
     예: 4701 은 이름(할리콘)이 든 문장에 동사가 없고, 앞 문장 "근원을 파괴해야"로 처치 대상이 됩니다.
  4. 목표 문장이 없으면 판단하지 못하므로 처치 대상으로 둡니다.
- `npcs.friendly_to` 로는 거를 수 없습니다(적대 몹도 값이 있습니다).
- 처치 수의 출처 순서는 다음과 같습니다.
  1. 진행 중이면 프로필 목표 진행(`obj`, "2/6 …")의 남은 수입니다(`count_src: progress`).
     이미 채운 목표는 "처치 목표는 이미 채움"으로 씁니다.
  2. 목표 문장의 "이름 N마리 / N개"입니다(`objectives`).
     처치 대상이 하나이고 문장에 'N마리'가 하나뿐이면 이름 표기가 달라도 그 수를 씁니다.
  3. 아이템 목표는 필요(남은) 개수를 떨구는 NPC 들의 forever-db 평균 드롭 확률로 나눈 값입니다(`drop_rate`, 추정).
  4. 모두 없으면 `count: null` 이고 1마리 경험치만 냅니다.
     이때 처치 합계는 하한이라 `kill_xp_partial: true` 입니다.
- 몹 레벨이 100을 넘거나(원천 자리값 9999) 범위가 뒤집혀 있으면 레벨을 모르는 것으로 보고 계산하지 않습니다(`level_unknown`).
- 엘리트: `npcs.rank` 1(정예), 2(희귀 정예), 3(우두머리)은 처치 경험치 2배입니다.
  0(일반), 4(희귀), NULL 은 1배입니다.
  클래식 서버의 IsElite 규칙(일반·희귀만 제외)을 따른 것입니다 `[미검증]`.

### 42.3 레벨 진행률과 레벨업 판정
- 진행률과 레벨업 판정은 게임이 보낸 현재 경험치와 필요 경험치(`xpc`, `xpm`)가 있을 때만 냅니다.
  없으면 보상·처치 경험치와 "레벨 N 필요 경험치의 X%"(클래식 표 값)까지만 내고 `player_xp_known: false` 입니다.
- 처치 경험치는 몹 레벨 범위 때문에 [최소, 최대] 범위입니다.
  범위의 최솟값으로도 넘으면 `levelup: expected`, 최댓값으로만 넘으면 `borderline`, 아니면 `no` 입니다.
- 퀘스트 보상만으로 넘으면 `levelup_by_quest` 이고, 문구에 "처치 경험치는 더하지 않은 값"이라고 밝힙니다.
- 반올림하면 100.0% 인데 아직 모자라면 `almost_levelup: true` 와 "레벨업 직전(약 N 부족)"으로 씁니다.
  31절 `local_zone_xp` 와 같은 정책입니다.
- 처치 수나 레벨을 모르는 목표가 섞인 `no` 판정에는 "그 목표의 경험치는 빠져 있어 실제로는 더 오를 수 있다"를 덧붙입니다.
- `to_level` 은 지금 레벨업까지 남은 경험치, 같은 보상 규모 퀘스트 수(`quests_like_this`), 첫 처치 대상의 처치 수(`kills_of_main`, 레벨을 아는 대상만)입니다.
- 다음 단계(`next_step`)는 `quests.next_quest` 의 보상 경험치(캐릭터 레벨 감쇠 적용)입니다.
  이 퀘스트로 레벨업하지 않으면 '지금 경험치 + 이 퀘스트의 보상과 처치(범위의 낮은 값) + 다음 단계 보상'으로 레벨업 여부나 진행률을 냅니다.
  다음 단계의 처치 경험치는 더하지 않습니다.
- 휴식 경험치: 계산 함수는 `rested` 를 받아 처치 경험치에만 더합니다.
  서비스는 아직 휴식 경험치를 보내지 않으므로, 응답은 "휴식 경험치는 반영하지 않았다(휴식 상태면 처치 경험치가 최대 2배)"라고 밝힙니다.

### 42.4 근거
| 항목 | 근거 | 구분 |
|---|---|---|
| 퀘스트 보상과 레벨 감쇠 | `quest_xp`(31절)와 Questie 포에버 분기 `zone_xp.scaled_xp` | `[관찰 코드 읽음]`, 게임 지급량 일치는 `[미검증]` |
| 레벨 28 필요 경험치 41,400 | 이 PC 의 게임 상태 `UnitXPMax` 와 클래식 표가 같음 | `[관찰]` |
| 그 밖의 레벨별 필요 경험치(`LEVEL_XP`) | 클래식 표, 외부 지식 | `[미검증]` |
| 몹 처치 경험치 | 클래식 서버 공식: 같은 레벨 레벨×5+45, 몹이 높으면 레벨당 +5%(+4레벨까지), 낮으면 ×(ZD−레벨차)/ZD, 회색 레벨 이하 0, 엘리트 2배 | `[미검증]` |
| 포에버 처치 경험치 배율, 최대 레벨 | 확인하지 못함 | `[미검증]` |
| 휴식 경험치 규칙 | 처치 경험치에만, 남은 휴식량 상한 | `[미검증]` |

### 42.5 캐시와 크기
- `lm.TOOLS` 정의, `claude_runner.SYSTEM_PROMPT`, 하네스 꼬리는 바뀌지 않습니다.
  응답 필드만 늘었습니다.
- 측정(2026-12-05, 작업 폴더 DB, forever-db 2026.12.03.70): 퀘스트 6,361개를 레벨 없음·28·60으로 19,083회 호출했습니다.
  레벨 없음과 60 응답은 main 코드와 바이트가 같습니다.
  `xp_estimate` 가 붙은 응답도 그 키를 빼면 main 과 같습니다.
  가장 큰 응답은 7,365B 이고 `xp_estimate` 단독 최대는 2,106B 입니다(12KB 한도).
- 사전 조회기는 서비스의 `--xp-cur`, `--xp-max` 를 그대로 받아 도구 직접 호출과 같은 값을 냅니다.

### 42.6 한계
- 파티 분배, 경험치 버프(침낭, 축제 등), 휴식 경험치는 반영하지 않습니다.
- 목표 문장 형식이 다르면(예: "각각 10마리씩") 처치 수를 모릅니다.
- 처치 판정은 문장의 낱말로 합니다.
  한 문장에 대화와 처치가 섞이면 처치 대상으로 남고, 처치 동사가 목록에 없으면 빠집니다.
  NPC 이름이 든 문장에 대화 낱말이 있고 처치 동사는 다른 문장에 있으면 처치 대상에서 빠집니다(434, 5721 `[관찰]`).
- 드롭 확률로 낸 처치 수는 평균값이라 실제 처치 수와 차이가 큽니다.
- 지역 질문 순위(`local_zone_xp`)에는 처치 경험치가 들어가지 않습니다(`docs/13` 후속).

## 43. NPC 한국어 이름 수집: 애드온 툴팁 → 사이드카 → `npcs.name_ko` (사용자 지시 2026-12-05, `feat/npc-names-addon`)

사용자 지시(2026-12-05): DB 의 모든 NPC 중 한국어 이름이 빈 것(`npcs.name_ko` NULL, 4,866행)을 애드온 API 로 채웁니다.
클라이언트 캐시 파싱(41절)은 개발 과정의 학습 도구로만 쓰고 배포 후에는 유지하지 않습니다.
게임 안 동작은 `[미검증: 게임 내 확인 전]` 입니다(오프라인 mock 시험과 Python 시험만 통과).
프로토콜은 `docs/11` 43절(개정 v13.18, 개발 전용 확장 계약)에 있습니다.

### 43.0 개발 전용 디버그 모드
이 수집은 로컬 개발자 전용 디버그 모드이며 배포하지 않고 사용자에게 설명하지 않습니다(사용자 결정 2026-12-05).
- 애드온 코드는 개발 전용 애드온 `dev/WowAskDevTools`(`WowAskDevTools.toc`, `## OptionalDeps: WowAsk-dev, WowAsk`, dev 빌드가 있으면 `WowAskDev` 에 붙고 없으면 `WowAsk` 에 붙는다, SavedVariables `WowAskDevToolsDB`)에만 있습니다.
배포 애드온 `dev/WowAsk` 는 바꾸지 않습니다. 개발 애드온이 공개 전역 `WowAsk` 의 함수(`Slash`, `CollectPoll`, `CollectSchedule`, `CollectStart`, `Emit`, `NoteService`)를 감싸서 붙습니다.
- 서비스 쪽은 환경변수 `WASK_DEV=1` 인 서비스에서만 동작합니다(기본 꺼짐, 값이 정확히 `1` 일 때만).
꺼져 있으면 CP 의 `nn` 을 무시하고, 학습 NAMES 의 `g<id>` 를 사이드카에 쓰지 않고, 서비스 시작 때 이름 사전 이관(`import_names_ko`)을 하지 않고, `nnd` 응답과 상태 파일도 없습니다.
스위치는 파일을 남기지 않는 환경변수 하나로 두었습니다(저장소·`data/` 에 흔적이 없고 셸을 닫으면 꺼집니다).
- 설치 스크립트 `tools/wowf_ask/install.ps1`·`uninstall.ps1` 은 개발 애드온을 연결하지 않습니다. 패키징 규칙은 `docs/33` R2 에 있습니다.
- 개발자가 직접 하는 준비(게임 폴더는 읽기 전용이라 이 저장소의 작업은 실행하지 않습니다):
  1. 게임 클라이언트를 끈 상태에서 개발 애드온을 연결합니다(PowerShell, `<repo>` 는 저장소 경로):
  `New-Item -ItemType Junction -Path 'C:\World of Warcraft\_forever_\Interface\AddOns\WowAskDevTools' -Target '<repo>\dev\WowAskDevTools'`
  연결을 지울 때는 `cmd /c rmdir "C:\World of Warcraft\_forever_\Interface\AddOns\WowAskDevTools"` 입니다(원본은 지워지지 않습니다).
  2. 서비스를 띄울 셸에서 `$env:WASK_DEV = '1'` 을 설정한 뒤 서비스를 시작합니다. 시작 로그에 `[ask] 개발 모드: NPC 이름 수집` 줄이 나옵니다.
  3. 새 애드온 폴더라 `/reload` 가 아니라 게임 클라이언트를 다시 시작합니다.
- 게임 안 메시지는 `[dev]` 접두의 개발자용 문구입니다. 개발 애드온이 없으면 `/wask npc …` 는 알 수 없는 명령(사용법 줄)입니다.
- 개발용 빈틈: 개발 애드온에서 수집을 켜고 제목 수집을 끈 채 `WASK_DEV` 없이 서비스를 띄우면 `nn=1;qc=0` CP 에 응답이 없습니다. 그 세션의 CP 는 27.7절처럼 멈추고 게임 안 안내는 없습니다(개발 전용).

### 43.1 조사: 애드온이 NPC id 로 한국어 이름을 읽는 방법
| 방법 | 근거 | 판정 |
|---|---|---|
| 숨은 스캔 툴팁 `GameTooltip:SetHyperlink("unit:Creature-0-0-0-0-<id>-0")` 뒤 첫 줄(`<툴팁 이름>TextLeft1`) | 와스크 `Chat/Refs.lua` 의 `A.NpcName`(16.3절)이 이미 이 방식으로 채팅 참조의 NPC 이름을 읽습니다. 이 경로가 보낸 NAMES 값 `g:221471` = `야전 지휘관 팔란다르` 가 `data/ask/names_ko.json` 에 있습니다(NAMES 는 클라이언트 API 로 얻은 이름만 보냅니다) | `[관찰]` 이 클라이언트에서 캐시에 있는 NPC 의 이름을 돌려줍니다 |
| 같은 방식으로 캐시에 없는 NPC | 221471 은 `creaturecache.wdb` 에도 있는 NPC 입니다(41.6절의 19행 중 하나). 첫 조회가 서버에 이름을 요청하고 다음 조회에서 이름이 나오는지는 확인하지 못했습니다 | `[미검증]` 이 결과가 전체 수집의 성패를 정합니다. 게임 안 확인 1단계(43.8)가 이것을 봅니다 |
| `C_TooltipInfo.GetHyperlink(link)` 의 `lines[1].leftText`, 비동기 도착 이벤트 `TOOLTIP_DATA_UPDATE` | 갓존슨 `EquipmentComparison.lua`, `BiSComparison.lua` 가 아이템 링크로 `C_TooltipInfo.GetHyperlink` 를 부르고, `DungeonItemReference.lua` 가 `TOOLTIP_DATA_UPDATE` 를 등록합니다(존재 검사 뒤 호출) | `[미검증]` unit 링크에도 되는지 모릅니다. 이번 구현은 쓰지 않습니다(위 방식으로 안 될 때의 대안) |
| `UnitName("npc"/"target")` + `UnitGUID` | 갓존슨 `ClassQuestEvidence.lua` 의 `C.RecordKnownNPCName` 이 대화·대상 지정 때 이 둘로 한국어 이름을 저장합니다 | id 로 부를 수 없고 사용자가 그 NPC 를 대상으로 잡아야 합니다. 전체 수집에 맞지 않습니다 |
| Questie, Leatrix | 설치본 Lua 에서 `Creature-0-0-0-0`, `SetHyperlink("unit:`, `creaturecache` 검색 결과가 없습니다. Questie 는 자체 DB(l10n)의 이름을 씁니다 | 해당 기법 없음 `[관찰]` |
| `C_CreatureInfo`, 퀘스트 로그·지도 API | `C_CreatureInfo` 는 종족·직업 정보 API 이고 NPC id 로 이름을 주지 않습니다. 퀘스트 API 는 퀘스트 제목만 줍니다(27절) | 쓸 수 없습니다 `[미검증]`(문서 근거) |

- 판정: 스캔 툴팁 방식을 씁니다.
같은 기법이 이미 애드온 안에 있고, 이 클라이언트에서 한국어 이름을 돌려준 기록이 있습니다.
캐시에 없는 NPC 를 서버에서 받아오는지는 게임 안 확인 전까지 모릅니다.
- 첫 조회가 빈 이름을 주는 경우를 위해 한 id 를 2초 간격으로 최대 3번 조회합니다.
3번 모두 이름이 없으면 그 id 는 실패로 셉니다.
- 한국어 클라이언트에서만 수집합니다.
- 이름이 아닌 값은 거릅니다: 빈 값, 게임 전역 `UNKNOWNOBJECT`·`UNKNOWN` 과 같은 값, `알 수 없음`, 한글 음절이 없는 값(번역 없는 영어 이름), 40자를 넘는 값.
264850(`Unknown`)처럼 자리표시가 이름으로 새는 사례가 DB 에 있습니다(41.6절).
- 마크업과 기호도 거릅니다: `|`(색 코드·링크), `<b>` 같은 태그 모양(`<` 뒤에 영문자나 `/`), 허용 목록 밖의 글자(이모지, `★`, `;`, `=`, `%` 등).
허용 글자는 한글, ASCII 영문·숫자·공백, `. , ' " - ( ) [ ] : / ! ? & < >`, 라틴 확장 글자(`×`·`÷` 제외), 중점(`·`, `・`), 로마 숫자(`Ⅰ`~), 둥근 따옴표와 대시입니다.
애드온 `cleanNpcName` 과 서비스 `client_wdb.addon_name_check` 가 같은 목록을 씁니다.
긴 이름, 마크업, 허용 밖 글자는 다시 조회해도 같으므로 1회 조회로 실패로 셉니다.
- 규칙 점검 `[관찰]`(2026-12-05, 메인 DB 복사본): DB 의 한국어 NPC 이름 10,971개 중 새 규칙(마크업, 허용 밖 글자, 40자)으로 거부되는 이름은 0개입니다.
한글이 없어 거부되는 35개(`XT:4`, `PvP Graveyard Credit Marker` 등 영어 이름)는 한글 필수 규칙(41.3절)으로 거부됩니다. 애드온 규칙과 서비스 규칙의 판정은 10,971개 모두 일치합니다.
`<늑대 조련사>` 처럼 한글이 든 꺾쇠(3개)는 태그 모양이 아니라서 통과합니다.

### 43.2 호출량과 속도
- 대상은 4,866개이고 이 중 3,514개는 id 200000 이상(포에버 신규 대역)입니다 `[관찰]`(메인 DB, 2026-12-05).
- 기본 속도는 0.25초 틱마다 2회(초당 8회)입니다.
`/wask npc rate 1~4` 로 틱당 1~4회(초당 4~16회)로 바꿉니다.
근거가 되는 서버 제한 값은 찾지 못해 보수적으로 시작합니다 `[미검증]`.
- 한 묶음은 id 500개 이하이고 활동 시간 600초를 넘지 않습니다.
다시 볼 id 는 64개까지만 들고 있습니다.
- 모두 실패해도(500 x 3회 / 초당 8회) 한 묶음은 약 190초입니다.
4,866개 전체는 10묶음, 재시도 포함 약 20~30분으로 봅니다 `[미검증]`.
- 전투 중, 로딩 화면과 월드 진입 뒤 8초, 질문 처리 중에는 조회하지 않습니다(27.4절의 중지 규칙을 그대로 씁니다).
일시 중지가 300초 이어지면 그 묶음을 끝내고 남은 id 는 서비스가 다음에 다시 줍니다.
- `probe` 도 같은 틱당 상한과 중지 규칙을 따르고, 총 조회 수는 id 수 x 4 입니다.
수집 묶음이 도는 동안에는 `probe` 를 시작하지 않고, `probe` 중에는 수집 확인(CP)을 보내지 않습니다.
- 끊김 위험: 한 틱에 최대 4회 조회라 프레임 시간에 주는 부담은 작다고 봅니다.
서버가 짧은 시간의 많은 크리처 조회를 막거나 연결을 끊는지는 모릅니다 `[미검증]`.
첫 실행은 기본 속도로 한 묶음만 보고 판단합니다(43.8).

### 43.3 개인정보와 라이선스
- 읽는 것은 툴팁 첫 줄(NPC 이름) 하나뿐입니다.
플레이어, 대상, 파티, 위치, 진행 정보는 읽지도 보내지도 않습니다.
- 보내는 것은 NPC id 와 이름, 묶음 번호(`cid`), 건수뿐입니다.
서비스 로그와 상태 파일에는 건수만 남기고 이름은 남기지 않습니다.
- 받은 이름은 이 PC 의 사이드카 `data/db/collected/npc_names_ko.json` 에 쌓이고 build 때 로컬 DB(`data/db/local.sqlite`)에 들어갑니다(둘 다 git 제외).
- 수집한 이름은 41.5절에 따라 데이터 팩에 그대로 들어갑니다(거르는 단계를 두지 않습니다).
사이드카와 상태 파일은 `data/` 아래 로컬 파일이고 저장소에는 넣지 않습니다.
- 이름은 게임 클라이언트가 보여 주는 게임 데이터입니다.
41절의 캐시 학습분과 같은 취급입니다(41.5절).

### 43.4 전송 경로(새 채널 없음)
```
/wask npc start → /wask npc yes (개발 애드온, WowAskDevToolsDB 에 저장. 서비스는 WASK_DEV=1)
애드온 CP(nn=1) ─▶ 서비스 npc_names.py ─ 슬롯 n..n+2(status="collect", kind="npc_names", ids=[≤500], more, left) ─▶ 개발 애드온 WowAskDevTools/NpcNames.lua
애드온 ─ NAMES(nc=<cid>, g<id>=이름 ≤8개) · QS(start/pause/resume/done) ─▶ 서비스 → 사이드카(src addon-tooltip)
build --npc-names-apply (또는 전체 build) → npcs.name_ko, names_ko, value_fills
```
- 서비스→애드온은 27절의 수집 확인(CP)과 슬롯 레코드를 그대로 씁니다.
새 종류 `kind="npc_names"` 만 더했습니다.
- 애드온→서비스는 13.4절의 `NAMES` 와 27절의 `QS` 를 그대로 씁니다.
수집 프레임은 `nc` 필드로 구분합니다.
- 진행 상태(남은 id, 실패한 id)는 서비스 쪽 `data/ask/collect/npc_names_status.json` 에만 둡니다.
개발 애드온은 켜짐 여부(`WowAskDevToolsDB.npcNames`)와 속도(`WowAskDevToolsDB.npcRate`)만 저장합니다.

### 43.5 대상 id
`tools/wowf_ask/wask/npc_names.py` 의 `default_npc_ids`(로컬 DB 읽기 전용):
- `npcs.name_ko` 가 NULL 이거나 빈 문자열인 id.
- 사이드카에 이미 이름이 있는 id 와 실패한 id 는 뺍니다.
- 순서는 퀘스트 시작·완료 NPC, 좌표가 있는 NPC, 나머지이고 안에서는 id 순입니다.
- 대상은 첫 `nn=1` CP 때 한 번 고르고 서비스를 다시 시작할 때까지 그 목록을 씁니다.

### 43.6 사이드카와 적용
- 사이드카는 41.4절과 같은 파일, 같은 형식입니다.
애드온 수집분 항목에는 `"src": "addon-tooltip"` 이 붙습니다.
예: `"221471": {"name": "야전 지휘관 팔란다르", "build": null, "seen": "2026-12-05", "src": "addon-tooltip"}`.
- 서비스의 `merge_addon`(`tools/wowf_db/client_wdb.py`)이 넣습니다.
키는 ASCII 숫자 1~99,999,999 만 받습니다(애드온 `ID_HI` 와 같습니다. `npcs.id` 최대값은 6,110,000 입니다 `[관찰]`).
이름은 `addon_name_check`(43.1절의 규칙: `clean_name`, 자리표시, 마크업, 허용 밖 글자, 길이)를 통과해야 합니다. 거부 사유별 건수는 `reject_reasons` 로 셉니다.
- 길이 상한은 수집 프레임(`nc`)이 40자, 학습 프레임과 이름 사전 값이 29자입니다.
DB 의 한국어 NPC 이름은 최대 39자이고, 40자 x 8개 x 3바이트는 약 1KB 라 NAMES 한 프레임(3500바이트) 안에 들어갑니다.
학습 NAMES 는 13.4절 규칙상 애드온이 30자로 잘라 보내므로, 잘린 이름이 들어가지 않게 29자 이하만 받습니다.
- 같은 id 를 다른 이름으로 받으면 나중 값으로 바꾸고 `changed` 로 셉니다. 앞의 이름은 그 항목의 `alt`(최대 5개)에 남습니다.
캐시 학습분과 툴팁 수집분이 다를 때도 같습니다(둘 다 같은 클라이언트가 본 값이라 최신 관찰을 씁니다).
- 사이드카가 JSON 이 아니면 덮어쓰지 않고 받은 이름을 메모리에 들고 다음에 다시 씁니다.
- 수집 프레임(`nc`)의 이름은 이름 사전(`data/ask/names_ko.json`, 5000개 상한)에 넣지 않습니다.
대량 수집이 다른 이름(기술, 아이템, 지역)을 밀어내지 않게 하기 위해서입니다.
일반 대화에서 배운 `g<id>` 는 이름 사전과 사이드카 양쪽에 들어갑니다.
서비스를 시작할 때 이름 사전에 이미 있는 `g:<id>` 중 사이드카에 없는 id 만 사이드카로 옮깁니다(더 최근의 툴팁 값을 옛 값으로 되돌리지 않습니다).
- 이 두 가지(학습 `g<id>` 의 사이드카 기록, 시작 때 옮기기)는 게임 안에서 수집을 꺼 둔 때도 일어납니다. 다음 build 에서 그 이름이 `npcs.name_ko` 에 반영됩니다.
- 적용(`client_wdb.apply`)은 41.4절 규칙 그대로입니다.
QuestieDB l10n 과 wago 값은 덮어쓰지 않고 `disagree`(충돌)로 셉니다.
빈 칸과 forever-db 로 채운 행만 채웁니다.
채운 행은 `ko_source='addon-tooltip@<받은 날짜>'` 이고 `value_fills.source` 끝에 `koKR addon tooltip` 을 남깁니다.
정책 id 는 같은 `ko_fill_client_wdb` 입니다.
- 되돌리기(`_restore`, `reset`)는 `client-wdb@` 와 `addon-tooltip@` 두 접두를 모두 이 단계의 채움으로 봅니다.
같은 사이드카로 다시 적용하면 같은 결과가 나옵니다.
- 요약: `apply` 결과와 `meta.client_wdb_report` 에 `filled_by_source`(`client-wdb`, `addon-tooltip` 건수), `disagree`(충돌), `replaced_foreverdb` 가 있습니다.
- 반영 전 검증(읽기 전용): `python -X utf8 tools/wowf_db/build.py npc-names-verify` 가 사이드카와 DB 를 바꾸지 않고 항목마다 아래를 봅니다.
(1) id 가 `npcs` 에 있는지(`unknown_id`), (2) 이름이 43.1절 규칙을 통과하는지(`markup`, `symbol`, `long` 등), (3) QuestieDB l10n·wago 값과 다른지(`disagree`, 반영하지 않음), (4) 같은 id 를 다른 이름으로 받은 적이 있는지(`alt`, `conflict`).
결과는 `pass`(채우거나 바꿀 항목), `same`(이미 같은 값), `disagree`, `conflict`, `rejected` 와 사유별 건수, id 순 목록입니다.
`build --npc-names-apply` 도 반영 전에 같은 검사를 하고 결과 건수를 `verify` 로 냅니다.
`verify` 와 `apply` 는 출처(캐시 학습, 툴팁 수집)와 관계없이 모든 항목에 이름 규칙을 적용하고, 통과하지 못한 항목은 반영하지 않고 `rejected` 로 셉니다(손으로 고친 사이드카 대비).
메인 DB 사이드카(캐시 학습분 131개)는 모두 규칙을 통과합니다 `[관찰]`(2026-12-05, 복사본: `pass` 7, `same` 122, `disagree` 2).
- 결정성: 같은 DB 와 같은 사이드카로 다시 적용하면 `npcs`, `names_ko`, `value_fills` 의 행이 같습니다. 적용은 id 순으로 합니다.
- 명령: `python -X utf8 tools/wowf_db/build.py build --npc-names-apply` 는 사이드카만 적용하고 캐시를 읽지 않습니다(배포 후에도 쓰는 경로).
전체 build 도 같은 적용을 합니다.
`--npc-names` 는 지금처럼 캐시 학습(개발자 PC)과 적용을 함께 합니다.
- 진행 보기: `python -X utf8 tools/wowf_ask/npc_names.py`(상태 파일 요약), 대시보드 `GET /api/collect/status` 의 `npc_names`(개발 스위치가 켜진 서비스에서만 있습니다).

### 43.7 시험
- 개발 애드온 `python -X utf8 dev/WowAskDevTools/tests/run_dev_tests.py`(배포 애드온 시험 하네스 `dev/WowAsk/tests` 로 두 애드온을 같은 mock 세계에 로드합니다). `dev_toc`: TOC 의 의존·SavedVariables·로컬 디버그 표시. `dev_off`: 로드했지만 켜지 않았으면 CP 가 정확히 `cpid`·`slot`·`cv=1` 이고 제목 수집을 끄면 CP 가 없음, `npc` 명령만 개발 애드온이 받음. `npc_names`: 승인 전 CP 에 `nn` 없음, 승인 전 묶음 거부(`off`)와 조회 없음, `start` 없는 `yes` 와 60초 지난 `yes` 무효, 지연 이름(2회째 도착), 자리표시·영어·긴 이름·마크업·없는 id 를 보내지 않음과 시도 횟수, 이름 규칙(마크업·이모지·기호 거부, DB 에 있는 기호 모양 허용, 40자), 틱당 조회 상한(기본 2, `rate 1` 이면 1, 저장값 `npcRate=100` 이면 기본값), 다음 묶음 자동 이어받기와 다시 준 id 재조회(`skip=0`), 수집 루틴 오류가 `why=error` 로 묶음만 끝냄, 제목 수집을 끈 채 NPC 수집만 켠 CP(`nn=1`, `qc=0`)와 이름 전송, 수집 NAMES 뒤에 pump 없음, 새 전역은 스캔 툴팁 둘뿐, 전투·질문 중 정지와 재개, `stop` 중지와 다시 켜서 재개, `/reload` 뒤 켜짐 유지와 자동 CP 의 `nn=1`, 묶음 형식 검증(빈 목록, 0, 소수, 501개, 범위 밖), 툴팁을 만들 수 없을 때 `why=api`, 한국어 클라이언트가 아니면 `why=locale`, 서비스 무응답으로 CP 가 멈춘 세션에서도 `yes` 가 다시 묻기, `probe` 가 보내지 않음, `probe` 의 틱당 상한·전투·질문 중 정지·총 조회 수, 수집 중 `probe` 거부, `probe` 중 CP 없음.
- 애드온 `run_tests.py --only dev_isolation`: 배포 TOC 가 개발 전용 파일을 가리키지 않음, `dev/WowAsk` 의 소스·문서에 `npc start`·`NpcNames`·`npcNames`·`addon-tooltip`·`WowAskDevTools` 가 없음(허용 목록은 `dev/WowAsk/tests` 뿐), 배포 애드온만 로드하면 전역 `WowAskDevTools` 없음, CP 필드가 정확히 `cpid`·`slot`·`cv=1`, 제목 수집을 끄면 CP 없음, `nnd=1` 응답에 반응 없음, `/wask npc …` 는 사용법 줄만, `npc_names` 레코드는 `why=kind`.
- 서비스 `tools/wowf_ask/test_npc_names.py` `DevSwitchTest`·`InstallIsolationTest`: 스위치 값(정확히 `1` 만 켜짐), 꺼짐이면 `attach` 가 수집기를 만들지 않고 이관하지 않음, 꺼짐이면 `nn=1` CP 응답이 `nn` 없는 CP 와 같고 사이드카·상태 파일이 없고 학습 이름은 이름 사전에만 들어감, `attach` 를 거치지 않은 수집기도 꺼짐이면 모든 프레임 무시, 켜짐이면 수집기와 이관, 설치 스크립트와 설치 안내가 개발 애드온을 연결·언급하지 않음.
- 서비스 `tools/wowf_ask/test_npc_names.py`(그 밖, 스위치를 켠 상태): 대상 순서, `nn` 없는 CP 무응답, 500개 묶음과 질문 우선, 이름 검증과 사이드카 반영, 실패 id 기록, 중간에 멈춘 묶음과 빠진 프레임의 되돌림, 리로드와 잃은 done, 깨진 사이드카 보존, 이름 사전 옮기기(사이드카에 없는 id 만, 29자), 실패 id 비우기(`--reset-failed`), 로그·상태 파일에 이름 없음, 서비스 통합(CP → 슬롯, 수집 NAMES 는 이름 사전 제외, `qc=0` 이면 제목 요청 없음), `skip` 이 있는 묶음을 실패로 세지 않음, DB 가 없거나 깨졌을 때 `nnd` 없이 다시 묻게 함, 학습·수집 프레임의 길이 상한, id 상한.
- `tools/wowf_db/test_client_wdb.py` `VerifyTest`: 검증 보고의 항목별 판정(통과, 동일, l10n·wago 충돌, `alt` 충돌, 없는 id, 이름 규칙 거부), DB·사이드카를 바꾸지 않음, 목록의 id 순 정렬, 같은 입력으로 다시 적용했을 때 행 해시 동일, 규칙을 어긴 툴팁 항목을 `apply` 가 반영하지 않음.
- `tools/wowf_db/test_client_wdb.py` `AddonSourceTest`: `merge_addon` 검증(마크업·기호 거부, DB 이름 모양 허용, `alt`), 깨진 사이드카, 툴팁 출처 적용, 두 출처가 섞였을 때 재실행 동일과 `reset`, 출처 간 충돌, 캐시 학습이 툴팁 항목을 보존, 사이드카의 자리표시 거부.
`BuildPathTest.test_npc_names_apply_never_reads_cache`: `--npc-names-apply` 가 캐시를 읽지 않고 깨진 사이드카면 종료 코드 2.

### 43.8 게임 안 확인 절차 `[미검증: 게임 내 확인 전]`
준비: 43.0 의 세 가지(개발 애드온 연결, `WASK_DEV=1` 로 서비스 시작, 클라이언트 재시작)를 합니다.
1. 툴팁 조회 확인(보내지 않음). `probe` 는 id 를 0, 1.5, 4, 8초에 조회해 채팅창에 `id: 1차 / 2차 / 3차 / 4차` 로만 찍습니다.
   - 대조군 A(답을 아는, 캐시에 없는 NPC): `/wask npc probe 5360 6026 8123 11022`.
   DB 에 한국어 이름(QuestieDB l10n)과 좌표가 있고, 2026-12-05 의 `creaturecache.wdb`(131건)와 사이드카에 없는 id 입니다 `[관찰]`.
   예상: 성큼걸이 바다거인, 브레이크, 릭클 골드그러버, 알렉시 바로브(포에버 번역이 다를 수 있으니 한글 이름이 나오는지만 봅니다).
   - 대조군 B(포에버 신규, DB 에 이름 없음): `/wask npc probe 210995 212969 216902 221479`(영어 Alonso, Kazragore, Wulmort Jinglepocket, Field Captain Korlian, 퀘스트 NPC).
   - 판정은 대조군 A 로 합니다.
   A 에서 어느 시도에서든 한글 이름이 나오면 캐시에 없는 NPC 도 서버에서 받아오는 것입니다. 수집을 시작합니다.
   A 가 모두 `empty` 면 수집을 시작하지 않고 결과를 알려 주세요(43.1의 대안 검토).
   B 가 `empty` 인 것은 그 id 가 포에버에 없을 수도 있어서 판정에 쓰지 않습니다.
   - `/wask npc probe`(인자 없음)는 로컬 데이터에서 이름이 빈 id 10개를 봅니다.
   낮은 클래식 id 가 많아 포에버에 없을 수 있으므로 참고로만 봅니다.
   - 비교: `/wask npc probe 221471` 은 캐시에 있는 NPC 라 1차부터 이름이 나와야 합니다.
2. 시작: `/wask npc start` 로 안내 문구를 보고 60초 안에 `/wask npc yes` 를 입력합니다.
채팅창에 `서비스에 대상 id 를 묻습니다` 가 나오고 서비스 로그에 `[NPC 이름] 대상 N개`, `묶음 전송: id 500개` 가 나오는지 봅니다.
3. 진행률: `/wask npc` 로 `이번 묶음 x/500, 이름 a, 못 읽음 b, 남은 약 c개` 를 봅니다.
서비스 쪽은 `python -X utf8 tools/wowf_ask/npc_names.py` 로 `names_added`, `ids_left`, `ids_failed` 를 봅니다.
첫 묶음이 끝났는데 이름이 0 이면 `/wask npc stop` 으로 멈추고 알려 주세요.
그 묶음의 id 는 실패로 기록되어 다시 요청되지 않으므로, 원인을 고친 뒤 서비스를 끄고 `python -X utf8 tools/wowf_ask/npc_names.py --reset-failed` 로 비웁니다.
4. 끊김: 첫 묶음 동안 화면 끊김, 프레임 저하, 연결 끊김이 있는지 봅니다.
문제가 있으면 `/wask npc stop` 뒤 `/wask npc rate 1` 로 낮춥니다.
5. 일시 중지: 전투에 들어가면 진행이 멈추고(`/wask npc` 에 `일시 중지: combat`) 전투가 끝나면 이어지는지, 질문을 하나 하면 그동안 멈추는지 봅니다.
6. 중단과 재개: `/wask npc stop` 뒤 `NPC 이름 수집을 껐습니다` 와 서비스 로그 `묶음 끝(off)` 를 봅니다.
다시 `start` → `yes` 로 켜면 남은 id 로 이어지는지 봅니다.
7. `/reload`: 수집 중에 `/reload` 하면 약 14초 뒤(HELLO 2초 + CP 12초) 다음 묶음이 저절로 시작되는지 봅니다(켜짐은 저장됩니다).
8. 결과 건수: 모두 끝나면 채팅창에 `백엔드에 남은 대상이 없어 마쳤습니다` 가 나옵니다.
그 뒤 `python -X utf8 tools/wowf_db/build.py build --npc-names-apply` 를 돌려 `filled_by_source.addon-tooltip`, `disagree` 를 보고, `python -X utf8 tools/wowf_db/name_coverage.py` 로 `npcs.name_ko` NULL 수와 `quest_npc` 채움률(2,225/2,253 → ?)을 다시 잽니다.

### 43.9 한계 `[미검증]`
- 캐시에 없는 NPC 를 툴팁이 서버에서 받아오는지 모릅니다(43.1). 안 되면 이 방식은 41절 캐시 학습과 같은 범위만 채웁니다.
- 포에버 클라이언트에 없는 id(클래식 전용이나 삭제된 NPC)는 끝까지 이름이 없고 실패로 남습니다.
그래서 4,866개가 모두 채워지지는 않습니다. 반영 전후의 NULL 수로 보고합니다.
- 서버 조회 제한 값을 모릅니다. 속도는 관찰로 조정합니다.
- 서비스가 꺼진 동안 보낸 NAMES 는 서비스가 읽지 못해 잃습니다.
서비스는 사이드카에 없는 id 를 다시 주고, 애드온은 서비스가 준 id 를 모두 다시 조회합니다(건너뛰지 않습니다).
- `skip` 을 보내는 구버전 애드온이 건너뛴 id 가 있는 묶음은 이름이 오지 않은 id 를 실패로 세지 않습니다.
그 id 는 같은 게임 세션에서는 다시 주지 않고, 다음 HELLO(`/reload`, 재접속) 뒤에 다시 줍니다. 상태의 `ids_skipped` 로 셉니다.
서비스를 켠 채로 수집합니다(서비스가 꺼져 있으면 CP 응답이 없어 묶음이 시작되지 않습니다).
게임이 먼저 켜져 자동 CP 가 응답 없이 멈춘 세션에서도 `/wask npc yes` 는 수집 확인을 다시 보냅니다.
- 한국어 클라이언트(`GetLocale() == "koKR"`)가 아니면 묶음을 `why=locale` 로 거부합니다.
- 대상 DB(`data/db/local.sqlite`)가 없거나 읽지 못하면 서비스는 `nnd` 없이 `again=30` 으로 답하고 상태 파일 `last_error` 에 사유를 남깁니다. 애드온 수집은 켜진 채로 남고 다음 수집 확인에서 다시 묻습니다.
- 와스크 창을 닫아도 수집은 멈추지 않습니다. 멈추려면 `/wask npc stop` 을 씁니다.
- 승인은 개발 애드온의 계정 단위 SavedVariables(`WowAskDevToolsDB.npcNames`)에 저장되고 만료가 없습니다. 한 번 `yes` 하면 `stop` 하기 전까지 같은 계정의 모든 캐릭터에서 켜져 있고, `/reload`·재접속 뒤 자동 수집 확인(약 14초 뒤)에서 수집을 이어 갑니다. `start` 안내 문구에 이 내용이 있습니다.
- 이름이 40자를 넘는 NPC 는 보내지 않아 실패로 남습니다. DB 의 한국어 NPC 이름 최대 길이는 39자입니다 `[관찰]`.
- 한 번 실패로 기록된 id 는 다시 요청하지 않습니다. 다시 받으려면 서비스를 끄고 `npc_names.py --reset-failed` 를 실행합니다.
- 서비스가 묶음 끝(QS done)을 받지 못하면 그 묶음의 남은 id 는 다음 CP 에서 다시 줍니다.
- 서비스가 사이드카를 쓰는 동안 `build --npc-names`(캐시 학습)를 동시에 돌리면 한쪽 쓰기가 사라질 수 있습니다. 수집 중에는 캐시 학습을 돌리지 않습니다.

## 44. 데이터 팩 `datapack/` (사용자 결정 2026-12-06)

결정: 원본 `data/db/local.sqlite`(약 86MB)는 계속 git 에서 뺀다. 그것을 xz 로 압축한 약 10.9MB 데이터 팩은 저장소에 커밋하고 배포한다. LFS 는 쓰지 않는다(파일 하나가 100MB 한도 아래다).
이 팩은 `docs/33` R3 와 `docs/36c` 4절의 `local.sqlite.xz` 이며, wago 데이터 고지(`licenses/Blizzard-WagoDB2.txt`)가 "데이터 팩에 포함해 배포한다"고 적는 대상이다.

### 44.1 만들기와 검사

```
python -X utf8 tools/wowf_db/build.py pack                  # 만들기. data/db/local.sqlite 를 읽기만 한다(새로 build 하지 않는다)
python -X utf8 tools/wowf_db/build.py pack --forbid 문자열   # 위에 더해 DB 에 있으면 안 되는 개인 문자열을 거른다(반복 가능, 문자열은 명령줄로만 준다)
python -X utf8 tools/wowf_db/build.py pack --check          # 만들지 않고 팩이 manifest, licenses/, 잠금 파일, 현재 DB 와 맞는지만 본다
python -X utf8 tools/wowf_db/build.py check                 # 위 검사가 기존 검사에 포함된다
```

- 구현은 `tools/wowf_db/packer.py`(표준 라이브러리만), 시험은 `tools/wowf_db/test_pack.py` 와 `test_pack_committed.py`.
- 산출물: `datapack/local.sqlite.xz`, `datapack/manifest.json`. `data/` 밖이라 `.gitignore` 에 걸리지 않는다(`*.sqlite` 규칙은 `.xz` 에 적용되지 않는다 `[관찰 git check-ignore]`). `.gitattributes` 에 `*.xz binary`.
- 압축: xz 한 스트림(LZMA2, 프리셋 6, CRC64). 파일 이름과 수정 시각이 들어가지 않고 스레드를 쓰지 않는다.
- 재현성 `[관찰]`: 같은 DB 로 두 번 만든 팩과 manifest 의 바이트가 같다. 다른 liblzma 버전에서는 같은 압축 해제본이 다른 압축 바이트와 해시가 될 수 있다 `[미검증]`. 식별의 기준은 manifest 의 원본 sha256(`db.sha256`)이다.
- `pack` 은 입력이 SQLite 가 아니면, 압축 해제본이 원본과 다르면, 개인 정보 감사와 금지 값 점검(44.3: 살아 있는 칸과 DB 파일 바이트 둘 다)에 걸리면 팩을 쓰지 않는다. 팩은 임시 파일에 쓰고 검증한 뒤 바꿔 놓는다. 파일 바이트 점검이 85MB 를 훑어 `pack` 은 감사 포함 약 1.5분 걸린다 `[관찰]`.

### 44.2 manifest.json

생성 시각은 넣지 않는다(재현성). 경로, 계정, 캐릭터 이름은 넣지 않는다(시험이 확인한다).

| 항목 | 내용 |
|---|---|
| `format`, `generator`, `generator_version` | `wowf-datapack/1`, `tools/wowf_db/packer.py`, 생성기 버전 |
| `compression` | xz, lzma2, 프리셋 6, crc64 |
| `db` | 원본 파일 이름, `sha256`, `bytes`(풀린 파일의 값) |
| `pack` | 압축본 파일 이름, `sha256`, `bytes` |
| `schema` | DB `meta.schema` 와 `PRAGMA user_version`(지금 `"1"`과 0) |
| `sources_lock_sha256` | `tools/wowf_db/SOURCES.lock.json` 의 sha256 |
| `meta` | DB `meta` 표의 원천 식별값만: `schema`, `source_sha`, `build`, `wago_build`, `foreverdb_version` |
| `licenses` | `licenses/` 의 모든 파일 이름과 sha256(이름순) |

`docs/36c` 4절의 wheel 데이터 폴더 `manifest.json` 은 이 파일의 항목에 데이터 버전을 더한 것이다 `[설계 판단]`.

### 44.3 개인 정보 감사 `[관찰 2026-12-06]`

대상: `data/db/local.sqlite` 의 61개 표, 662개 열, TEXT·BLOB 칸 2,183,671개를 읽기 전용으로 모두 훑었다(BLOB 칸 없음).
찾은 것: 윈도 경로(`X:\`), 사용자 폴더(`\Users\`, `/home/`), 게임 설정 경로(`SavedVariables`, `WTF/`, `Interface\AddOns`, `/Account/`), 이메일, 사용자 PC 이름, 사용자가 지정한 캐릭터 이름(이 문서에는 적지 않는다).
결과: 해당 없음. 확인한 거짓 양성은 다음뿐이다.

- `foreverdb@2026.12.03.70`, `leatrix@1.60.39` 같은 출처 줄(`@` 뒤 버전). 이메일이 아니다.
- 게임 항목 이름(`Account Bank Tab Bag (DNT)`, `Nature's Whisper` 등)과 한국어 게임 이름에 든 짧은 글자열.
- `chains.sources_json` 의 출처 항목: 위키·데이터베이스 사이트의 주소와 제목, 접근일, `local:data/db/local.sqlite` 라는 상대 표기, 제3자 공개 글을 가리키는 중립 항목(`local:third-party-public-guide-<구분 글자>`, 제목 `제3자 공개 <종류> 글 1편(식별 정보 생략)`, 플랫폼 이름·글 주제·연재 번호 없음). 공개 글 작성자 닉네임, 개인이 쓴 공개 글의 제목과 주소는 이 표에 넣지 않는다(`author` 키 없음, 아래 금지 값 점검).

이 PC 의 `WTF/Account/` 아래 계정 폴더 이름 1개(번호 부분 포함)와 캐릭터 폴더 이름 6개를 같은 방식으로 찾았다: 0곳(이름은 적지 않는다). 서버 폴더 이름은 2글자 토큰이라 일반 문자열과 구분되지 않아 증거로 삼지 않았다.

금지 값 점검: 제3자 공개 글의 작성자 닉네임, 글 제목, 주소(블로그 계정 포함)는 값을 저장소에 쓰지 않고 해시로만 둔다(`tools/wowf_db/forbidden_sources.json`: 정규화한 값의 글자 수, sha256, 앞 두 글자의 crc32. 구현·사용법은 `tools/wowf_db/forbidden.py`). `pack` 은 (1) DB 의 살아 있는 TEXT 칸과 (2) DB 파일 바이트 전체(지운 행이 남은 빈 쪽 포함)에서, 낱말이 시작되는 자리마다 저장된 글자 수만큼 잘라 해시를 대조하고, (2)에는 개인 정보 패턴(`PRIVACY_PATTERNS`)과 `--forbid` 문자열도 함께 적용한다. 걸리면 팩을 만들지 않고 걸린 `표.열`(1)이나 이유(2)와 개수만 알린다(값은 출력하지 않는다). (2)가 따로 있는 까닭: SQLite 는 지우거나 고친 행의 내용을 파일의 빈 쪽에 남길 수 있어 살아 있는 칸만 읽는 (1)과 패턴 감사는 그것을 보지 못한다. `curated.apply` 는 표를 지우고 다시 만들 때 `PRAGMA secure_delete=ON` 으로 지운 쪽을 0 으로 덮어쓴다. 시험 `test_forbidden` 은 저장소가 추적하는 모든 텍스트 파일, 위키 frontmatter 의 키와 중립 항목 형식, 해시 목록에 한글이 없음, 합성 카나리아 값 탐지, 지운 행이 파일에 남은 경우의 탐지와 `pack` 거부, `secure_delete` 효과를 확인한다. 한계: 이 해시는 비밀이 아니다. 짧은 값(4글자 닉네임, 계정 식별자, 숫자 경로)은 앞 두 글자의 crc32 와 글자 수가 후보를 크게 줄여 주므로, 저장소의 해시 목록만으로 값을 되살릴 수 있다고 보아야 한다 `[설계 판단: 저장소 검색에 값이 걸리지 않게 하고 재발을 시험이 잡게 하는 장치이지 비밀 보호가 아니다]`. 낱말 앞에 다른 글자가 붙은 경우, 4글자 미만 값, UTF-16 로 저장된 값은 찾지 못한다. 새 값은 `python -X utf8 tools/wowf_db/forbidden.py add <값>` 으로 더한다(명령줄 기록에 값이 남는다). [관찰 2026-12-06] 이 팩의 DB: 살아 있는 칸 0곳, 파일 바이트 0곳(패턴 4종, 저장소 해시 목록, 지정 문자열), `PRAGMA freelist_count` 0, 압축 해제본을 UTF-8·UTF-16LE·UTF-16BE 로 대조한 금지 값 0곳.

한계: 패턴과 지정한 문자열만 찾는다. 임의의 개인 정보가 없다는 증명은 아니다. 수집·학습값(NPC 이름, 퀘스트 제목)은 게임 데이터 값이고(docs/14 41.5), 사용자 계정·캐릭터 정보가 아니다. 생성기는 같은 패턴을 `pack` 때마다 다시 돌리고(`packer.PRIVACY_PATTERNS`), 걸리면 팩을 만들지 않는다.

### 44.4 검사 규칙과 낡은 팩

`check` 와 `pack --check` 는 다음이 어긋나면 실패(종료 코드 1)한다. 기존 `check` 의 다른 불일치(잠금 sha, 원본 캐시, SQLite 메타)와 같은 처리다.

1. `manifest.json` 이 없거나 필수 항목이 빠졌다, 또는 팩 파일이 없다.
2. 압축본의 크기·sha256 이 manifest 와 다르다(한 바이트 변조, 잘림 포함).
3. 압축 해제본의 sha256·크기가 manifest 의 `db` 와 다르다.
4. manifest 의 `licenses` 가 현재 `licenses/` 와 다르다(파일 추가·삭제·수정).
5. manifest 의 `sources_lock_sha256` 이 현재 `SOURCES.lock.json` 과 다르다.
6. `data/db/local.sqlite` 가 있고 그 sha256 이 manifest 의 `db.sha256` 과 다르다(팩이 낡았다: DB 가 팩 이후 바뀌었다). 해결은 `pack` 으로 다시 만드는 것이다.

DB 가 없는 환경(복제 직후, 배포 점검)에서는 1~5 만 본다. 다른 항목이 같은 DB 없음을 실패로 세는 것은 기존 `check` 의 동작이다.
`licenses/` 나 `SOURCES.lock.json` 을 고치면 manifest 가 낡는다. 같은 DB 로 `pack` 을 다시 돌리면 팩 바이트는 그대로고 manifest 만 바뀐다. DB 가 없는 사람은 팩을 다시 만들 수 없다 `[설계 판단: 데이터 팩 갱신은 DB 를 가진 사람이 한다]`.

### 44.5 한계 `[미검증]`

- wago.tools 나 Blizzard Entertainment 가 이 데이터의 재배포를 허락했는지는 확인하지 못했다. 이 팩을 커밋·배포하는 것은 허락을 받았다는 뜻이 아니다(`docs/release-audit.md` 15항에 열린 항목으로 둔다).
- Leatrix 추출 값(허락 미확보, `docs/36d` 4절)과 QuestieDB 델타 계층의 Wowhead 유래 주석(`docs/release-audit.md` 12·14항)도 이 팩에 들어 있다.
- 커밋한 팩은 git 이력에 남는다. 한 번 올린 팩은 이력에서 지워도 이미 받은 사본을 회수할 수 없다. 팩을 다시 만들어 커밋할 때마다 git 이력이 약 11MB 늘어난다.
- wago 값만 팩에서 빼는 빌드 옵션은 아직 없다(`build --no-leatrix` 는 Leatrix 전용). 필요해지면 만든다 `[미검증]`.
- 제3자 공개 글의 작성자 닉네임, 글 제목, 주소는 팩과 위키·문서에 넣지 않는다. 위키 frontmatter 의 `author` 는 쓰지 않고(`wiki/README.md`), `curated.py` 가 `chains.sources_json` 에 `url, title, date, accessed` 만 옮긴다(`SOURCE_KEYS`, 시험 `test_curated`). 해당 글은 `local:third-party-public-guide-<구분 글자>` 중립 항목으로 표기한다. 개인 공개 글을 근거로 한 위키 문장과 단계의 `status`(community, conflict)는 그대로이고 근거 줄만 중립 표기다 `[관찰]`. `guides/korean-slang*.md` 의 용례 출처와 `forever-npc-spawns.md` 의 포럼 플레이어 글도 같은 중립 항목이고, 연퀘 단계 메모(`chain_steps.notes`)는 그런 글을 플랫폼 이름이나 연재 번호 대신 "공개 공략 글", "공개 후기 글"로 가리킨다 `[관찰]`. 공략 사이트, 언론 기사, 데이터베이스 사이트의 주소와 제목은 위키·문서에 있다 `[관찰]`.
- 원격 `origin/main` 과 `v0.0.1` 태그(둘 다 같은 이력에 속한다)에는 이미 올라간 위키·문서의 식별 값이 있다. 이 저장소의 변경으로 회수되지 않고, 로컬 이력에도 이전 팩 blob 이 남을 수 있다 `[관찰 git ls-remote, git grep]`.
