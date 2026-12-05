# 30. 데이터 출처, 현황, 갱신 절차

로컬 DB(`data/db/local.sqlite`)를 다시 만들거나 새 출처를 붙일 때 이 문서를 먼저 본다. 기준은 2026-12-04 master 433e86e와, 같은 날 전체 빌드한 DB(`meta.generated_at` 2026-12-04T09:43:46)다.

표기는 세 가지다. `[관찰]`은 이 PC에서 명령이나 파일로 확인한 것, `[추정]`은 확인하지 않은 판단, `[미검증]`은 외부 확인이 필요한 것이다.

다른 문서와 겹치는 내용은 다시 적지 않는다.
- 표마다의 열과 스키마는 [14-local-db](14-local-db.md)에 있다.
- 고정 sha와 파일 목록은 `tools/wowf_db/SOURCES.lock.json`에 있다.
- 라이선스 전문과 고지는 [NOTICE.md](../NOTICE.md)에 있다.
- 값이 부딪칠 때 이기는 출처를 정한 정책은 `tools/wowf_db/override_policy.json`에 있다.

## 1. 출처

### 1.1 출처 표

| 출처 | 채우는 것(표·열) | 고정 방식 | 라이선스·고지 위치 |
|---|---|---|---|
| **wago.tools DB2**: 포에버 클라이언트 표, 빌드 `1.60.1.71139` | 한국어·영어 이름과 설명: `spells`, `abilities`, `skill_lines`, `recipes`, `talent_*`, `enchants`, `achievements`, `factions`, `faction_templates`, `races`, `classes`, `dungeons`, `areas` | `SOURCES.lock.json`의 `wago.files`에 79파일의 sha256이 있다 `[관찰]`. 빌드 번호는 `wago.WAGO_BUILD`와 잠금의 `wago.build` 두 곳에 있다 | `NOTICE.md` wago 절. 빌드 산출 고지는 `dev/WowfAskData/Licenses/Blizzard-WagoDB2.txt`와 `THIRD_PARTY.txt` |
| 　(같은 wago 79파일 계속) | 아이템 속성: `items`의 품질, 템렙, 요구 레벨, 분류, 부위, 귀속, 판매가, 평판·명예 요구 | (위와 같음) | (위와 같음) |
| 　 | 주문 수치와 풀린 설명: `spells`, `spell_effects` | | |
| 　 | 이동과 지도: `taxi_nodes`, `taxi_paths`, `ui_map_bounds` | | |
| 　 | 명예 계급 `pvp_ranks`(업적 문장에서 뽑음), 아이템 세트 `item_sets`·`item_set_spells` | | |
| 　 | NPC·오브젝트의 빈 한국어 이름(`Creature`, `GameObjects`) | | |
| **QuestieDB**(`Questie/QuestieDB`) | 기본 엔터티: `quests`, `npcs`, `objects`, `items`의 위치·드롭·판매·퀘스트 연결, `locations` | `e185058` 커밋의 38파일 `[관찰]` | GPL-3.0 의도, 과거 기여분은 섞여 있다. `dev/WowfAskData/Licenses/QuestieDB-LICENSE.md` |
| 　(같은 커밋 계속) | 포에버 델타 계층(delta, traces, fixes)과 감사 `delta_overrides` | (위와 같음) | (위와 같음) |
| 　 | 한국어 l10n | | |
| 　 | `npcs.faction_template` | | |
| **Questie**(`Questie/Questie`) | 라이선스 참고용. 데이터는 쓰지 않는다 | `6c70af1`, 1파일 | `Questie-LICENSE.md` |
| **OpenMap**(`openmap-world/openmap`) | `zone_levels`(지역 레벨대), `dungeon_entrances`(입구, 레벨대), `dungeon_boss_places`(보스가 던전 지도 그림 위 어느 층 어디인지) | `0c8c812`, 4파일(보스 위치 `DungeonBosses.lua`는 2026-12-04 같은 커밋에서 추가) | MIT. `tools/wowf_db/licenses/OpenMap-MIT.txt` |
| **wowsims/forever** | `items.stats`(능력치), `weapon_*`(무기 피해·속도) | `6d9f826`, 4파일 | MIT. `tools/wowf_db/licenses/wowsims-forever-MIT.txt` |
| **What's Training**(`fusionpit/WhatsTraining`) | `trainer_spells`(직업 교관 비용·레벨), `quest_spells`, `profession_spells`(전문기술 숙련 단계와 제조법의 요구 숙련도·비용·획득처) | `59763c2`, 23파일(직업 9, 퀘스트 1, 전문기술 12, LICENSE) | MIT. `tools/wowf_db/licenses/WhatsTraining-MIT.txt` |
| **forever-db**(`foreverfraddons/forever-db` 릴리스) | 드롭 확률 `fdb_drop_rates`, 판매 `fdb_vendor_items`, 처치당 골드 `fdb_npc_gold` | 릴리스 `2026.12.03.70`, sha256 `19d9e348…`. 라이선스 참고 파일 4개는 `32fba96` | GPL-3.0. `tools/wowf_db/licenses/ForeverDB-LICENSE-*.txt`(4개) |
| 　(같은 릴리스 계속) | 이동망 보강 `fdb_travel`, `fdb_taxi`, `travel_links`, `travel_teleports` | (위와 같음) | (위와 같음) |
| 　 | 포에버 전용 행(`origin='foreverdb'`)과 델타 전용 id 의 한국어 | | |
| **Leatrix Maps** | `zone_levels`의 leatrix 행, `map_pois` | repo 안 추출 파일 `tools/wowf_db/vendor/leatrix/leatrix_extract.json` | All Rights Reserved. 로컬 전용이고 허락은 확인하지 않았다(`docs/14` 15절) |
| **갓존슨 계열**(설치 애드온) | 데이터로는 쓰지 않는다. 교차 검증 입력으로만 쓴다(`godjohnson_item_catalog`, `godjohnson_cooking_trainers`) | 설치본을 그 자리에서 읽는다(`--game-root`) | 분류 A~D 판단은 [26-godjohnson-data-inventory](26-godjohnson-data-inventory.md) 2.4절. D 분류(고유 작성)는 쓰지 않는다 |
| **위키 큐레이션 체인**(`wiki/`의 chain 블록) | `chains`, `chain_steps` | repo 안에 있다 | 우리 작성 |
| **위키 포에버 차이 메모**(`wiki/`의 forever 블록, 첫 항목 국왕 알현 396) | `forever_notes`. 기반 데이터 값은 고치지 않고 도구 응답 맨 끝 `forever_note` 로 덧붙인다 | repo 안에 있다. 추가 절차는 `wiki/README.md` 의 포에버 차이 항목 작성법, 구조는 `docs/14` 35절 | 우리 작성. 사실만 자기 표현으로 정리하고 출처를 적는다. 새 데이터 원천을 추가하지 않는다 |
| **QuestieDB 퀘스트 경험치**(`support/Forever/QuestXP/*.lua` 둘, 고정 sha 와 같은 저장소) | `quest_xp`(classic 위에 traces 를 덮음, 4,745행). 캐시만 있으면 `build --questxp` 로 표만 다시 만든다 | 전체 build 의 QuestieDB 단계에서 같이 받는다 | QuestieDB(GPLv3 의도, 혼합 기여 라이선스). 값은 클래식 기준과 플레이어 관찰 집계라 Forever 지급량과 같다는 확인은 없다 `[미검증]` |
| **클라이언트 사이드카**(`data/db/collected/*.json`) | `quest_titles_ko.json` → `quest_titles_ko`(1,824행 `[관찰]`)와 델타 퀘스트 한국어 제목. `quest_lines_ko.json`은 수집기(`collect.py`)가 쓴다 | git 제외(로컬 수집물). 전체 build 끝에서 병합한다 | 게임에서 이 PC가 본 값. 배포하지 않는다 |
| **wowf.io**(비공식 팬 사이트, 질문별 소량 조회 `wowf_io_lookup`) | DB 에는 넣지 않는다. 깊은 답이 로컬 DB·위키 메모에 근거가 없을 때만 한 페이지를 읽고, 위키 `forever` 항목의 출처로 쓴다(예: 타기 교관 훈련비 90·900골드) | 허용 경로 목록, 2초 간격, 질문당 실제 요청 최대 2회, 성공 24시간·실패 10분 디스크 캐시(`data/cache/wowf_io/`) | 라이선스 고지 없음. 출처 표기 인용만, 대량 수집 금지(`NOTICE.md`) |
| **탈것 비용**(감사 `docs/results/mount-cost-audit.md`) | 아이템 구매가는 wago `ItemSparse.BuyPrice` → `items.buy_price`. 타기 교관 훈련비는 로컬 원천에 없어 위키 메모 `riding-fee-forever`(`community`, 웹 자료 넷: Wowhead, 비공식센터, games.gg, wowf.io)로만 전달 | 위키 수정 뒤 `build --curated` | 각 출처 표기(`NOTICE.md`). 비공식센터는 CC BY-NC-ND 라 사실만 인용 |
| **웹 조사 노트**(`docs/results/eval/sources/*.md`) | DB 에는 넣지 않는다. 문서와 응답 문구의 근거로만 쓴다(예: 평판 할인 확신도) | 문서 파일 | 출처 URL 은 노트 안에. 웹 조사는 Aside 에 맡긴다 |

### 1.2 신뢰 순위와 채움 규칙

값이 부딪칠 때 이기는 쪽은 `override_policy.json`의 `rules`가 정한다. 바꾼 원본은 `value_overrides`, 빈 칸을 채운 기록은 `value_fills`에 남는다.

- **아이템 템렙·요구 레벨·분류:** 클라이언트(ItemSparse·Item)가 QuestieDB보다 앞선다. 규칙은 `item_level_client_wins`, `item_required_level_client_wins`, `item_class_client_wins`이다. `[관찰]` 감사 행은 232, 418, 1,519개다.
- **한국어 이름:** 앞쪽이 이긴다.
  1. 클라이언트 DB2: 규칙 `ko_fill_client_db2`. 영어 이름이 같은 id만 쓴다. `[관찰]` 726행.
  2. 클라이언트 퀘스트 제목 사이드카: `quest_name_ko_client_title`.
  3. QuestieDB l10n.
  4. forever-db koKR: 규칙 `ko_fill_foreverdb_delta_only`. 클래식 원천에 없는 델타 전용 id만 쓴다. `[관찰]` 4,199행.
  - 두 채움 규칙 모두 `fill_only`이고 `value_fills`에 행마다 기록한다.
- **결정권자:** 정책의 결정권자는 사용자다. 규칙의 `decided_by`에는 `user` 또는 `기존 구현: …`만 쓴다(`test_overrides`가 검사한다). `ko_fill_client_db2`는 기존 사용자 규칙의 구현이라고 사용자가 2026-12-04에 확인했다.
- **교차 검증:** `cross_checks` 17개가 빌드 끝에서 돈다. 결과는 `meta.validation_report`와 `value_conflicts`(2,928행 `[관찰]`)에 남는다. 해석은 3.3절을 본다.

## 2. 현황

### 2.1 표별 행 수 `[관찰]`

명령: 2026-12-04 전체 빌드한 `data/db/local.sqlite`에서 `SELECT COUNT(*)`.

| 묶음 | 표(행 수) |
|---|---|
| 엔터티 | quests 6,361 · npcs 15,837 · objects 12,125 · items 32,280 · locations 157,317 · names_ko 66,692 |
| 주문·기술 | spells 30,748 · spell_effects 41,273 · abilities 3,783 · skill_lines 151 · recipes 2,626 · enchants 2,220 · talents 432 · talent_nodes 559 · talent_entries 562 |
| 교관·전문기술 | trainer_spells 1,401 · quest_spells 119 · profession_spells 2,195 |
| 진영·업적·종족 | factions 249 · faction_templates 454 · achievements 474 · races 58 · classes 9 · pvp_ranks 14 |
| 던전·지역 | dungeons 76 · dungeon_entrances 40 · dungeon_boss_places 153 · areas 1,464 · zone_levels 85 · map_pois 152 · ui_map_bounds 55 |
| 이동 | taxi_nodes 81 · taxi_paths 296 · travel_links 27 · travel_teleports 7 |
| 아이템 세트 | item_sets 545 · item_set_spells 1,505 |
| forever-db | fdb_drop_rates 13,342 · fdb_vendor_items 19,013 · fdb_npc_gold 1,692 · fdb_travel 447 · fdb_taxi 101 |
| 감사·검증 | value_overrides 6,464 · value_fills 4,925 · value_conflicts 2,928 · delta_overrides 4,295 · sources 104,652 |
| 기타 | quest_titles_ko 1,824 · chains 1 · chain_steps 14 · quest_xp 4,745(2026-12-04 `build --questxp`로 적용한 사본 기준 `[관찰]`, 전체 빌드에는 다음 실행부터 들어간다) |

### 2.2 한국어 빈 칸 `[관찰]`

명령: `SELECT COUNT(*) FROM <표> WHERE name_ko IS NULL`.

| 표 | 빈 칸 | 더 채우지 못하는 이유 |
|---|---:|---|
| npcs | 4,872 | 가진 클라이언트 표(`Creature` 189행)는 다 썼다. 남은 forever-db koKR 후보는 모두 클래식 원천에도 있는 id 라 규칙상 쓰지 않는다. 영어 이름이 달라 뺀 23행이 있다 |
| objects | 6,575 | `GameObjects`(고정 배치 오브젝트 1,526행)는 다 썼다. 남은 forever-db 후보는 클래식 id 다 |
| quests | 331 | 클라이언트 DB2 에 퀘스트 제목 표가 없다. 사이드카가 덮는 빈 퀘스트가 0이다. 대부분 forever-db 전용 행(256)이다 |
| items | 3,458 | `ItemSparse`·`ItemSearchName`으로 더 채울 것이 없다(0). 남은 forever-db 후보는 클래식 id 다 |

클라이언트 WDB 캐시(`_forever_/Cache/WDB/koKR/creaturecache.wdb`)의 NPC 이름은 개발자 PC 의 학습 단계 `build --npc-names` 로 사이드카 `data/db/collected/npc_names_ko.json` 에 누적해 채운다(`docs/14` 41절).
배포 빌드와 최종 사용자 PC 는 게임 캐시를 읽지 않는다.
형식 문서가 없어 패치로 깨질 수 있고, 캐시가 비워지는 원천이며, 로컬 전용이라 배포할 수 없다.
오브젝트 캐시는 형식을 확인하지 않아 읽지 않는다.

### 2.3 알려진 공백

| 공백 | 지금 | 막힌 이유 | 다음 후보 |
|---|---|---|---|
| 명예 계급에 필요한 명예 점수·주간 순위 | 계급 이름과 계급별 보상만 있다(`pvp_ranks`) | wago `PvpRank`·`HonorRank`는 빌드 71139에서 HTTP 400이다. `CharTitles`에는 포에버 칭호만 있다 `[관찰]` | 웹(공식 공지·가이드). 서버 규칙이라 클라이언트 표에는 없을 것으로 본다 `[추정]` |
| 승마 훈련 비용 | 노출하지 않는다 | What's Training, forever-db, wago 어디에도 없다. QuestieDB 가정 주석의 값(1,052,631코퍼)뿐이다. 웹 보고는 100·1,000골드다(`docs/results/eval/sources/rep-discount-riding-aside.md`) `[미검증]` | 게임 안 교관 창 관찰. 웹 답이 정답 경로다 |
| 명예·평판·화폐 비용(`ItemExtendedCost`) | 비용 정의 표(1,102행)만 받았다 | 어느 상인·아이템이 그 비용 id 를 쓰는지는 서버 상점 표에 있다. forever-db 에도 없다 | 원격(wowdb·웹) 유지 |
| 평판 할인율 | 표 값은 5·10·15·20% 사다리다. 응답에 `confidence_by_standing`을 붙인다 | 웹 조사에서 우호(Honored) 10%만 여러 가이드가 일치한다. 나머지 단계는 상충한다 `[미검증]` | 게임 안 가격 관찰 |
| 승마 교관의 할인 진영 | 붙이지 않는다 | 승마 교관은 FactionTemplate 35(평판 없는 '아군')다. 웹 보고는 '자기 종족 진영' 기준이라고 한다 `[추정]` | 관찰 |
| 하이잘 우편 가방 보상 평판 요건 | 보상(93269 -> 260307, 260308)만 연결했다(사용자 승인 2026-12-04, 웹 요약 기준) | 커뮤니티 노트는 '나무껍질 땅굴 평판 우호', 웹 요약은 평판 요건 없음이라 상충 `[미검증]` | 게임 안 확인 |
| 주간 퀘스트 | 제외(사용자 결정). 반복 가능 표시만 있다 | 원천에 주간 비트가 없다(`docs/26` 1절) | 해당 없음 |
| 클라이언트 WDB 캐시 | 개발자 PC 학습 단계로 NPC 이름만 사용(`client_wdb`, `docs/14` 41절). 배포 빌드는 읽지 않음. 오브젝트·퀘스트 캐시는 읽지 않음 | 이 PC 의 게임이 본 것만 쌓이고, 형식 문서가 없어 패치로 깨질 수 있으며, 비워지는 원천이라 배포 후 유지할 수 없다 | 개발자가 게임에서 NPC 를 본 뒤 `build --npc-names` |
| 던전 입구 좌표 | 빌드가 지도 하나로 정하지 못한 6곳(검은바위 산 5, 가라앉은 사원)은 도구가 `map_candidates`로 근사한다. 가라앉은 사원은 QuestieDB 와 어긋난다고 표시한다 `[관찰]` | 지역 경계가 겹친다. QuestieDB 입구와 10%p 넘게 차이 난다 | 게임 안 좌표 관찰 |
| 이동망 | `travel_links` 27개. 지역을 정하지 못한 노선 구간 47개는 버렸다. 도시 지역은 `zone_levels`에 없어 항구 노선이 주변 지역 후보와 이어지지 않는다 `[관찰]`(`docs/14` 23절) | 정박지의 지역을 지형으로 못 정한 구간이 있다 | 지역 매핑 보강 |
| 던전 보스·몬스터 기술 | **없음**. `local_dungeon`이 `monster_spells`로 "확인된 기술 데이터가 없다"와 wowdb 던전 레코드 확인 경로를 준다 | 허용 원천(wago DB2, QuestieDB, forever-db, OpenMap, wowsims) 어디에도 NPC→주문 연결이 없다(`docs/14` 32.1절 조사표) | 사용자 결정: forever-db 에 내보내기 요청 또는 vmangos/cmangos 직접 고정(`docs/14` 32.5절) |
| 던전 몬스터 목록 | 던전 지역 인스턴스 위치 기록 기준 근사(35행 중 27행, 최대 12종). 날개를 나누지 못한다 | QuestieDB 위치가 지역 단위라 날개 구분 없음 | 보스 ↔ NPC 매핑 표와 함께 |
| 보스별 드롭 | 영어 이름 근사(359명 중 338명) | DungeonEncounter 에 NPC id 가 없다. 날개가 지도를 공유하는 던전은 encounters 가 겹친다 | 보스 ↔ NPC 매핑 표 |
| 아이템 세트 효과 설명 | `$` 변수가 남은 10건은 감추고 표시만 한다. 효과 주문이 없는 10행은 "효과 설명 없음" | 주문 설명 변수 풀이가 일부 서식(`${…}`, `$?a…`)을 풀지 못한다. 일부 주문이 `spells`에 없다 | `spell_data.py` 변수 풀이 확장 |

## 3. 갱신 절차

### 3.1 새 포에버 클라이언트 빌드가 나왔을 때

- [ ] **빌드 번호를 바꾼다.**
  - `tools/wowf_db/wago.py`의 `WAGO_BUILD`와 `SOURCES.lock.json`의 `wago.build`를 고친다. `apply_wago`는 잠금의 `build`를 먼저 쓴다 `[관찰]`.
  - 빌드 번호 `71139`는 코드 몇 곳에 글로 박혀 있다(출처 표기 등): `wago_transform.SRC`, `local_mcp.WAGO_SOURCE`, `validate.py` 이름 검사, `spell_data.py`, `wowsims.py` 주석. `rg 71139 tools`로 찾아 함께 고친다 `[관찰]`.
- [ ] **wago CSV 를 새로 받는다:** `python -X utf8 tools/wowf_db/build.py build --wago --update`.
  - `--update`는 잠금을 무시하고 79파일을 모두 다시 받아 sha256 을 새로 고정한다. 요청 사이 간격은 1.25초 이상이다.
  - 표가 그 빌드에 없으면 HTTP 400이 난다. 그 표만 `WAGO_TABLES`에서 빼거나 원인을 본다.
- [ ] **전체 빌드:** `python -X utf8 tools/wowf_db/build.py build`.
  - 전체 build 는 wago 단계를 캐시만으로(오프라인) 다시 적용한다. 잠금에 적힌 파일이 캐시에 하나라도 없으면 wago 를 건너뛴다(`wago 캐시 없음`) `[관찰]`(`build.apply_wago`). 그래서 `--wago`로 먼저 받아 두고 전체 build 를 돌린다.
  - 전체 build 는 QuestieDB 단계로 기본 표를 다시 만들고 `[추정]`, 그 위에 wago → wowsims → forever-db → What's Training → OpenMap → Leatrix → 이동망 → 위키 체인과 포에버 차이 메모(같은 단계) → 사이드카 → 교차 검증 순서로 올린다.
- [ ] **사이드카를 확인한다.** `data/db/collected/quest_titles_ko.json`이 있어야 한다. 없이 돌리면 델타 퀘스트 한국어 제목이 빠지고 골든 `quest-delta-origin`, `search-same-name-quests`가 실패한다 `[관찰]`. 새 작업 폴더에서는 본 저장소의 `data/db/collected/`를 복사한다.
- [ ] **점검:** `python -X utf8 tools/wowf_db/build.py check`. 잠금 sha 와 DB `meta`의 일치, 정책 파일 오류, 교차 검증을 본다.
- [ ] **시험(포그라운드):**
  - 골든: `python -X utf8 tools/wowf_ask/bench/lookup_golden.py --db data/db/local.sqlite`
  - 전체 시험: `tools/wowf_db`, `tools/wowf_ask`에서 각각 `python -X utf8 -m unittest discover -p "test_*.py"`
- [ ] **위키 포에버 차이 항목을 다시 확인한다.** 새 빌드나 새 원천 sha 로 `python -X utf8 tools/wowf_db/forever_notes.py check` 와 `build.py build --curated` 를 돌리고, 항목의 퀘스트·NPC 값이 바뀌었는지(목표문, 완료 NPC, 이름) 읽기 전용으로 대조한다. 원천이 확인해 주는 항목은 등급을 올리고, 틀려진 항목은 고친다(`wiki/README.md`, 기반 데이터와 포에버 비교는 지속 작업 `docs/13`).
- [ ] **달라진 id 를 확인한다.**
  - 새 빌드 DB 와 이전 DB 를 읽기 전용으로 열어 표별 행 수와 빈 이름 수를 비교한다(2.1·2.2절의 쿼리).
  - 골든 실패 메시지에는 항목 id, 함정(trap), 실제 값이 나온다. 기대값이 바뀐 것인지 회귀인지 이걸로 가른다.
  - 교차 검증의 `disagree` 수가 크게 늘면 그 규칙의 `examples`(`meta.validation_report`)부터 본다.

- [ ] **순찰 경로(2026-12-04, docs/14 29절):** 전체 빌드가 QuestieDB 필드 `waypoints`를 읽어 `waypoints`, `roaming` 표를 만든다(포에버 보정 계층 반영). 새 QuestieDB sha 로 바꾼 뒤에는 `python -X utf8 tools/wowf_db/consistency.py`(출처 간 위치·판매 쌍 어긋남 측정)와 관찰 좌표 확인 `python -X utf8 tools/wowf_db/roaming.py check <npc> <x> <y>`로 순찰 NPC 가 경로 위인지 본다. `data/db/local.sqlite`가 바뀌므로 서비스(wowlocal) 재시작이 필요하고, 애드온 데이터 팩은 바뀌지 않아 `/reload`는 필요 없다.

### 3.2 다른 출처를 갱신할 때

| 출처 | 명령 | 비고 |
|---|---|---|
| QuestieDB | `build --update`(QuestieDB 잠금을 HEAD 로 옮기고 빌드) | 델타 계층 결과가 바뀐다. `delta_overrides`를 비교한다 |
| OpenMap | `build --openmap --update` | 지역 레벨대·입구. 이동망도 다시 만든다 |
| wowsims | `build --wowsims --update` | 능력치 |
| What's Training | `build --training --update` | 파일 목록이 늘면 같은 sha 에서 파일만 다시 고정한다 |
| forever-db | `build --foreverdb --update` | 새 릴리스로 고정한다. 한국어 채움을 다시 판단한다 |
| Leatrix | `build --leatrix --update`(설치본에서 다시 추출) | 로컬 전용 |
| 사이드카 | `build --titles` | 제목만 병합한다 |
| 수동 보상 연결 | `tools/wowf_db/quest_reward_links.json` 편집 후 `build --wago`(또는 `build`) | 사용자 승인 항목만(`decided_by: user`). 생성기 출력(`dev/WowfAskData` 와 `export_lua pack zones`)은 보상 열을 쓰지 않아 다시 만들 필요가 없다(`export_lua measure`의 측정 후보 `quests_link`·`items_source`에만 들어간다) |

`--update`는 고정을 옮기는 일이다. 커밋할 때 `SOURCES.lock.json`의 변경을 함께 올리고, 커밋 메시지에 이유를 적는다.

### 3.3 교차 검증 경고 해석

- 등급:
  - `pass`: 비교한 값이 모두 같다.
  - `warn`: 불일치가 있지만 저장값은 바꾸지 않았다.
  - `fail`: 1차 원천끼리 다르다(예: 같은 빌드의 ItemSparse 대 Item).
  - `skipped`: 비교할 출처가 없다(예: 갓존슨 설치본이 없음).
- 현재 상태 `[관찰]`(2026-12-04 빌드):
  - `pass`: item_inventory_type, item_quality, trainer_level, profession_creates, client_*_name_ko, godjohnson_cooking_trainers.
  - `warn`: item_levels_vs_wowsims 259/22,135, forever-db 필드·이름·판매 쌍.
- `warn`이 생기면:
  1. 규칙의 `other_class`를 본다. `derived`는 2차 출처, `first_party`는 클라이언트 표다.
  2. 이전 빌드보다 `compared`가 크게 줄었는지 본다. 원천 파일이 비거나 열이 바뀐 신호다(`build check`가 감소를 알린다).
  3. `examples`의 id 를 도구(`local_item`, `local_npc`)로 직접 조회해 판단한다.

### 3.4 새 출처를 붙일 때

- [ ] **라이선스:** 저장소의 LICENSE 를 직접 읽어 확인한다. 웹 사이트(Wowhead, wowf.io 등)에서 옮긴 사실이 섞인 파일은 통째로 쓰지 않는다(`docs/26` 2.4절 C 분류).
- [ ] **잠금:** git 원천은 커밋 sha 와 파일별 blob sha 를, 릴리스·CSV 는 sha256 을 `SOURCES.lock.json`에 고정한다. 빌드는 잠긴 파일만 받는다.
- [ ] **고지:**
  - `NOTICE.md`에 무엇을 쓰는지, 고정 커밋, 취득일, 라이선스를 적는다.
  - 라이선스 사본을 `tools/wowf_db/licenses/`에 둔다.
  - 빌드 산출 고지(`dev/WowfAskData/Licenses/`)는 빌드가 다시 쓴다. 그 변경도 커밋한다.
  - 인게임 설정 > 라이선스 탭에도 같은 출처를 더한다: `tools/addon_licenses.json` 에 항목을 쓰고(`section` 은 NOTICE.md 의 `##` 제목) `python -X utf8 tools/gen_addon_licenses.py` 로 `dev/WowfAsk/Core/LicenseData.lua` 를 다시 만든다. NOTICE.md 의 모든 절에 항목이 있어야 `--check` 와 시험이 통과한다(계약 39절).
- [ ] **정책:**
  - 저장값을 바꾸는 출처는 `override_policy.json`에 규칙을 더하고 `value_overrides`에 감사 행을 남긴다.
  - 빈 칸만 채우는 출처는 `fill_only` 규칙과 `value_fills` 기록을 쓴다.
  - `decided_by`는 사용자다. 사용자가 정하지 않았으면 "사용자 확인 대기"로 적는다.
  - 가능하면 교차 검증 규칙을 하나 더한다.
- [ ] **도구:** 응답 키만 더하는 것을 먼저 한다. 도구 설명·스키마를 바꾸거나 새 도구를 넣으면 프롬프트 접두 캐시가 바뀐다. 새 도구는 `TOOLS` 끝에 붙이고, 설명은 220자 미만으로 하고, `LOCAL_PROMPT`는 그대로 둔다.
- [ ] **시험:** 합성 DB 시험(결정적)과 골든 항목을 더한다.

### 3.5 흔한 실패와 대처

| 증상 | 원인 | 대처 |
|---|---|---|
| `<표>(<로케일>) 에 기대 열이 없다: InventoryType` 같은 `WagoError` | 새 빌드에서 CSV 열 이름이 바뀌었거나 그 표가 없다(`wago.read_csv`가 추측하지 않고 실패한다) | `wago_transform.REQ`와 해당 변환을 새 열 이름에 맞춘다. 표가 빠졌으면 `WAGO_TABLES`에서 뺀다 |
| `캐시 <파일> 의 SHA-256 이 잠금과 다르다` | 캐시 파일을 손으로 바꿨거나 서버가 같은 빌드 파일을 다시 만들었다 | `build --wago --update`로 다시 받아 잠금을 갱신하고, 이유를 커밋 메시지에 적는다 |
| 전체 build 결과에 wago 표가 없거나 옛 값이다 | 잠금에 적힌 wago 파일이 캐시에 없다(새 표를 잠금에 넣고 아직 받지 않음) | `build --wago`를 먼저 돌린다 |
| 골든 `quest-delta-origin`, `search-same-name-quests` 실패 | 사이드카 `data/db/collected/` 없이 전체 build 를 돌렸다 | 사이드카를 복사하고 다시 빌드한다 |
| `build check`의 `SQLite <x>_sha … != 잠금` | 잠금만 바꾸고 해당 단계를 다시 돌리지 않았다 | 표의 단계 명령(`--openmap` 등)이나 전체 build 를 돌린다 |
| `SQLite 에 profession_spells 없음` | 잠금에 전문기술 파일이 있는데 DB 가 예전 것이다 | `build --training` |
| 정책 파일 오류(`sources_in_priority_order 는 2개 이상` 등), `test_overrides` 실패 | 규칙 형식이 틀렸다(`decided_by`·`date` 형식 포함) | 기존 규칙 형식을 따른다 |
| `local_dungeon`에 보스 위치(`place`)가 안 나오고 `build --openmap` 후 `boss_places`가 `skipped` | 이 작업 폴더의 OpenMap 원본 캐시에 `DungeonBosses.lua`가 없다(잠금에 4번째 파일이 늘었다) | `python -X utf8 tools/wowf_db/build.py build --openmap`을 한 번 돌린다(같은 고정 sha 의 파일만 받는다). 다른 두 OpenMap 표는 영향 없다 |
| 도구가 "로컬 DB 에 … 가 없습니다(build 로 다시 만드세요)" | 예전 DB 에 새 표·열이 없다 | 전체 build. 도구는 표가 없으면 그 키를 빼고 응답한다 |
| 작업 폴더 시험이 실DB 의존 시험에서 실패한다 | 작업 폴더에 `data/db`가 없거나 일부만 복사했다 | `data/db/raw`, `collected`, `local.sqlite`를 함께 복사하거나 전체 빌드한다 |

## 4. 표와 도구 응답의 연결

도구 쪽 상세는 `docs/14` 해당 절과 `tools/wowf_ask/local_mcp.py`를 본다.

| 도구 | 주로 읽는 표 | 출처 |
|---|---|---|
| `local_search`, `local_get` | `names_ko`, 엔터티 표, `locations`(좌표 요약) | QuestieDB, wago, forever-db, 클라이언트 이름 |
| `local_quest`, `local_zone_quests`, `local_chain` | `quests`(`exclusive_to` 택일, `docs/14` 28절), `quest_titles_ko`, `chains`·`chain_steps` | QuestieDB(+델타), 사이드카, 위키 |
| `local_zone_xp` | `quests`, `quest_xp`(퀘스트별 기본 경험치, `docs/14` 31절), `areas`, 플레이어 프로필(완료·진행 중) | QuestieDB `support/Forever/QuestXP/xpDB-classic.lua`·`xpDB-traces.lua`(같은 고정 sha), 애드온 `xpc`·`xpm`(현재 경험치) |
| 위 도구 전부(퀘스트·NPC 가 응답에 나오면) | `forever_notes`(`docs/14` 35절) | 위키 forever 블록 |
| `local_quest_series` | `quests`(선행·후속, `repeatable`, 시작·종료), `npcs`, `objects`, `items`, `locations`, `areas`, `chain_steps`·`chains`(위키 체인 우선), 플레이어 프로필(새 표 없음, `docs/14` 36절) | QuestieDB(+델타), 위키 |
| `local_npc_absent` | `npcs`, `locations`, `roaming`, `quests`(시작·종료), `quest_objective_npcs`(새 표 없음, `docs/14` 33절) | QuestieDB(+델타), 이미 적재한 순찰 경로 |
| `local_npc` | `npcs`, `locations`, `items`(드롭·판매), `fdb_vendor_items`, `fdb_npc_gold`, `faction_templates`·`factions`(평판 할인) | QuestieDB, forever-db, wago |
| `local_item` | `items`, `fdb_drop_rates`, `fdb_vendor_items`, `pvp_ranks`, `item_sets`·`item_set_spells` | wago, QuestieDB, wowsims, forever-db |
| `local_spell`, `local_ability`, `local_talent` | `spells`, `spell_effects`, `abilities`, `talent_*`, `trainer_spells`, `quest_spells` | wago, What's Training |
| `local_recipe`, `local_enchant` | `recipes`, `profession_spells`, `enchants` | wago, What's Training |
| `local_faction`, `local_race`, `local_achievement` | `factions`, `items.min_faction_id`(보상), `races`, `achievements` | wago |
| `local_dungeon` | `dungeons`, `dungeon_entrances`, `ui_map_bounds`(입구 투영), `npcs`·`items`·`fdb_drop_rates`(보스 드롭), `map_pois`, `dungeon_boss_places`(보스 위치), `npcs`·`locations`(보스 레벨·등급, 던전 몬스터 목록) | wago, OpenMap, QuestieDB, forever-db, Leatrix |
| `local_place`, `local_poi` | `areas`, `zone_levels`, `map_pois` | wago, OpenMap, Leatrix |
| `local_find_text` | `quests`, `items`(`effect_resolved_ko`), `spells` | QuestieDB, wago |
| `local_catalog` | `items`(탈것), `quests`(직업 퀘스트), `npcs`(교관), `profession_spells`(숙련 단계) | wago, QuestieDB, What's Training |
| `local_level_route`, `local_distance`, `local_route` | `zone_levels`, `quests`, `taxi_*`, `travel_links`, `travel_teleports`, `ui_map_bounds` | OpenMap, wago, forever-db |
| `local_list` | `dungeons`(목록), `items`(장비), `npcs`·`locations`(정예), `pvp_ranks`(명예 계급) | wago, QuestieDB, OpenMap |
