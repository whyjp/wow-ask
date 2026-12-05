# 27. forever-db(ForeverDB) 가져오기: 형식, 겹침과 충돌, 우선순위, 구현

작성 2026-12-03. 브랜치 `feat/db-foreverdb`(기준 `feat/db-items` 2f65d3c). 표기: `[관찰]` 이 PC에서 확인, `[추정]`, `[미검증]`.
관련: `docs/14` 18~20절(아이템 속성, override 정책, 교차 검증), `docs/24`(원격 공백), `docs/26`(갓존슨 인벤토리).

사용자 결정(2026-12-03): 와스크 배포도 소스·데이터를 모두 GPL-3.0으로 연다. 그래서 GPL-3.0과 CC BY-SA 출처를 넣을 수 있다. 출처 표기(NOTICE, LICENSE-DATA 사본)는 유지한다. 갓존슨 D류는 계속 제외한다. Leatrix(All Rights Reserved)는 forever-db 병합 데이터에는 섞지 않고, 값만 최소 추출해 표기와 함께 따로 포함한다(`tools/wowf_db/vendor/leatrix/`, 저작자 허락 미확인, `NOTICE.md` 의 Leatrix Maps 절과 `docs/release-audit.md` 11항). 주간 소요 시간(`qwk`)은 가져오지 않는다.

## 0. 요약 `[관찰]`

| 항목 | 값 |
|---|---|
| 원천 | `github.com/foreverfraddons/forever-db` 릴리스 `latest`의 `forever.json.gz` |
| 고정 | 버전 `2026.12.03.70`, 태그 `v2026.12.03.70` = 커밋 `32fba96f…`, sha256 `19d9e348…fce820`, 20,544,337 B, 데이터 해시 `093c0d847abe7feb` |
| 가져온 것 | 드롭 확률 309,166쌍(13,342행), 처치당 골드 1,692, 판매처 19,013쌍(관측 가격 486), 이동망 447(비행 지점 67, 비행 경로 288, 부두 49, 배·비행선 노선 27, 포털 7, 순간이동 9), 비행 조련사 101, 포에버 전용 행(npc 266, object 4,652, item 6,435, quest 268) |
| 크기 | SQLite 65,064,960 → 75,046,912 B(+9.98 MB). 드롭 확률이 약 7 MB |
| 빌드 시간 | 단계 6.7초(받기 제외, 파일 읽기 1.6초 포함), 교차 검증 5.7초(규칙 7개 추가). 전체 약 40초 |
| check | override 일치, 교차 검증 통과(forever-db 규칙 7개 모두 warn, fail 0) |

## 1. 릴리스 형식 `[관찰]`

- `forever.json.gz` 하나에 병합 결과 전체가 JSON 객체로 들어 있다. 압축 해제 뒤 파이썬 `json.load` 1.6초.
- 엔티티 표는 `{id 문자열: 배열}`이다(README 표의 열 순서).
  - `npc`: `[name, sub, minLv, maxLv, rank]`
  - `obj`: `[name]`
  - `item`: `[name, quality, reqLevel, itemLevel, class, subclass, inventoryType, icon, allowableClass, requiredSkill, requiredSkillRank, allowableRaces, minFaction, minReputation]`
  - `quest`: `[title, level, minLevel]`
- 관계 표:
  - `drop`/`odrop`/`idrop`/`skin`: `{아이템: [[출처 id, 1만 번당 확률], …]}`. 확률 0은 "떨어지지만 확률 모름"이다.
  - `vend`: `{아이템: [판매 NPC]}`.
  - `vp`: **`{판매 NPC: {아이템: [가격(코퍼), 수량, …]}}`**. README의 "prices seen"만으로는 방향을 알 수 없어서 클라이언트 `BuyPrice`와 대조해 정했다. 486쌍 중 332쌍이 같다.
  - `vendx`: `{판매 NPC: {아이템: {p 가격, s 수량, r 요구 문구}}}`.
  - `gold`: `{npc: [평균, 최소, 최대 코퍼, 처치 수]}`.
- 이동망 `spf`: `TaxiNodes`, `TaxiPaths`(경로 점), `Docks`, `Routes`(배·비행선 시각표), `Portals`, `Teleports`, `Entrances`, 교관·음식·우편함 등 33종. `taxi`: 비행 조련사 `[name, continent, x, y, z, flags, 호드 탈것, 얼라이언스 탈것]`.
- `loc[언어]`: 이름과 대화문. koKR은 npc 12,302, obj 10,322, item 29,976, quest 6,030, qtext 5,242, npcsub 2,633개다. 한글이 든 값은 npc 11,695, quest 5,821, qtext 5,164개다.
- `src`: 엔티티마다 어느 원천에 있는지 비트마스크. `meta.sourceList` 순서는 questie, vmangos, cmangos, pfquest, client, att, legacy, spf, droptables, terrain이다.
- 태그 `latest`는 하루 두 번 움직인다. 그래서 빌드는 잠긴 sha256과 같은 캐시만 쓴다. 캐시가 없는데 `latest`가 바뀌었으면 실패하고 `build --foreverdb --update`로만 다시 고정한다. 버전 태그 `vYYYY.MM.DD.N`는 커밋을 가리키지만 릴리스 자산은 `latest`에만 있다.

## 2. 원천과 라이선스

- 병합 데이터 전체가 GPL-3.0이다(`LICENSE-DATA.txt`).
- 원천별 라이선스:
  - QuestieDB: GPL-3.0 의도, 과거 기여분 불균일
  - VMaNGOS: GPL-2.0+
  - cMaNGOS: GPL-3.0
  - AllTheThings: MIT
  - pfQuest: MIT
  - LegacyForever, Shortest Path Forever: GPL-3.0+
  - Drop Tables: CC BY-SA 4.0(Blackthornes Farmer MIT, Efficient Games CC BY 4.0, Everloot CC BY-SA 4.0 포함)
  - 클라이언트 표: Blizzard 게임 데이터
  - 플레이어 녹화
- 같은 커밋의 라이선스 파일 4개(`ForeverDB/LICENSE-DATA.txt`, `-AllTheThings`, `-pfQuest`, `-DropTables`)를 잠금 `sources`에 고정하고 `tools/wowf_db/licenses/ForeverDB-*.txt`로 사본을 둔다(blob 일치). GPL 전문은 저장소 `LICENSE`와 같다.
- **Wowhead 유래 부분**: README는 QuestieDB의 generated delta-base를 Questie 팀이 Wowhead 포에버 페이지로 만들었다고 적고, 저장소 변수 `QUESTIE_GENERATED=off`로 뺄 수 있다고 한다. 이번 릴리스는 이 부분을 **포함한 것으로 본다** `[추정]`. 근거는 QuestieDB에만 있는 NPC가 5,190개로, 우리 잠금 QuestieDB의 델타 NPC 규모(5,452개)와 비슷하다는 점이다. 우리 잠금 QuestieDB(e1850586)도 같은 델타 계층을 이미 쓰고 NOTICE에 Wowhead 유래 주석으로 적었다. 그래서 새로 생기는 노출은 없다. forever-db 쪽 QuestieDB는 더 새 커밋 `cec048b`(2026-12-03)이다.
- 빠진 것(forever-db 판단): MaNGOS Zero(CC BY-NC-SA), 라이선스 없는 애드온·사이트(Blackthornes Farmer 애드온, GatherMate2, metaforge 등). Wowhead를 직접 긁지 않는다.

## 3. 우리 DB와 겹침

| 종류 | forever-db | 우리 | 겹침 | forever-db만 | 그중 한글 이름 |
|---|---:|---:|---:|---:|---:|
| npc | 15,837 | 15,571 | 15,571 | 266 | 11 |
| object | 12,125 | 7,473 | 7,473 | 4,652 | 3,054 |
| item | 32,280 | 25,845 | 25,845 | 6,435 | 4,971 |
| quest | 6,361 | 6,093 | 6,093 | 268 | 12 |

- 우리에게만 있는 행은 없다. forever-db의 "Forever-only" 집계(npc 5,190, obj 765, item 5,590, quest 252)는 QuestieDB만 가진 행을 센 것이다. QuestieDB를 기반으로 하는 우리 DB에는 그 대부분이 이미 있다. 우리에게 없던 행은 주로 다음 세 갈래다.
  - MaNGOS의 오브젝트(4,652)
  - 클라이언트 `Item`에만 있는 아이템(우리는 지금까지 아이콘만 채움)
  - 새 QuestieDB 커밋의 npc와 퀘스트
- 드롭: 우리 `npc_drops` 쌍 177,875개 중 176,545개가 forever-db에 있고, 155,030개에 확률이 있다. forever-db에만 있는 드롭 쌍은 1,489,892개이고 대부분 확률 0(1.12 서버 DB의 출처 목록)이다.
- 판매: forever-db 판매 쌍 19,013개 중 1,651개가 우리 `items.vendors`에 없다. 반대로 우리 쌍 17,674개 중 312개는 forever-db에 없다.
- 한국어(가져오지 않음, 다음 단계 후보):
  - 우리 델타 NPC 중 한국어 이름 없는 5,452개 가운데 1,838개는 forever-db koKR에 한글 이름이 있다.
  - 한국어 목표가 없는 퀘스트 2,533개 가운데 1,588개는 forever-db `qtext` koKR에 한글 목표가 있다.
  - 출처 우선순위는 클라이언트 > QuestieDB 포에버 번역 > pfQuest다(forever-db README). 행별 출처는 릴리스에 없다.
- 아이템 한국어 이름은 우리 값(QuestieDB l10n → wago koKR)과 1,770개가 다르다. 예를 들어 727 "톱니모양 쇼트소드" 대 "매의 톱니모양 쇼트소드"처럼 무작위 접미사가 붙은 이름이 섞여 있어 쓰지 않는다 `[관찰]`.

## 4. 우선순위 규칙

- forever-db도 "포에버 클라이언트 값이 모든 필드에서 이긴다. 다음은 포에버 원천(QuestieDB 포에버, ATT), 1.12 서버 DB는 빈 칸만"이라는 규칙이다. 우리 override 정책(`docs/14` 19절)과 같은 방향이다.
- 그래도 우리는 **원 출처를 다시 병합하지 않고, 우리 값을 덮어쓰지 않는다**. 정책은 `override_policy.json`의 `foreverdb_fill_only`다.
  1. forever-db는 우리 DB에 없는 행(`origin='foreverdb'`)과 없는 표(`fdb_*`)만 더한다.
  2. 포에버 전용으로 들어온 아이템 행도 클라이언트 표(ItemSparse, Item)에 값이 있으면 그 값으로 바꾼다(`build.client_fill_foreverdb`). 이번에 `Item` 6,185행, `ItemSparse` 597행을 맞췄다.
  3. 겹치는 값은 바꾸지 않고 교차 검증(`value_conflicts`)으로만 비교한다(5절).
- 드롭 확률은 아이템마다 확률이 있는 출처 상위 40(ForeverDB 애드온과 같은 기준)에, 그 밖이라도 우리 `npc_drops`에 있는 쌍을 더해 남긴다. 그래서 309,166쌍이다(확률 있는 전체 632,673쌍의 49%, 크기 때문에 상한을 둠). 확률 0인 쌍은 버린다.

## 5. 교차 검증 규칙과 충돌 상위 항목 `[관찰]`

모두 `derived`, `warn`이다. 저장값은 바꾸지 않고 `value_conflicts`와 `meta.validation_report`에 남긴다.

| 규칙 | 비교 | 불일치 | 주된 내용 |
|---|---:|---:|---|
| `foreverdb_item_fields` | 130,437 | 432 | 요구 레벨 351, 품질 59, 템렙 22 |
| `foreverdb_npc_fields` | 37,973 | 1,516 | rank 1,123, 레벨 393 |
| `foreverdb_quest_fields` | 12,172 | 107 | 최소 레벨 74, 레벨 33 |
| `foreverdb_npc_name_ko` | 9,072 | 95 | 띄어쓰기 차이는 같다고 봄 |
| `foreverdb_quest_name_ko` | 5,802 | 40 | |
| `foreverdb_vendor_pairs` | 17,674 | 312 | 우리 판매 쌍이 forever-db에 없음 |
| `foreverdb_vendor_price` | 486 | 154 | 관측 가격 ≠ `BuyPrice` |

충돌 상위 항목:
- **요구 레벨 351건**: 우리는 클라이언트 값(정책)이고 forever-db는 다른 값이다. 예: 3663 멀록 지느러미 수프는 우리 1 대 16, 5049는 0 대 10, 5138은 10 대 21. 이 가운데 134건이 우리 `suspect_client_value`(클라이언트 0/1 대 원본 5 이상) 행과 겹친다. forever-db도 그 값들을 클라이언트 값으로 받지 않았다는 뜻이라 의심 표시의 근거가 강해진다 `[추정]`. 정책을 바꾸지는 않았다.
- **품질 59건**: 예를 들어 1133, 1134, 2413은 우리 1 대 3이다. 우리 품질은 ItemSparse > wowsims이고, forever-db는 클라이언트 표가 없는 행에서 다수결을 쓴다.
- **NPC rank 1,123건**: 우리(QuestieDB 고정 sha)와 forever-db 병합값(QuestieDB 새 커밋 + MaNGOS 다수결)이 다르다. 레벨은 스랄 4949, 렉사르, 볼진처럼 forever-db가 -1(??레벨)로 둔 보스가 상위다.
- **퀘스트 최소 레벨**: 예를 들어 619는 우리 1 대 35, 117은 0 대 10.
- **한국어 이름**: NPC는 "붉은마루일족 약탈자" 대 "붉은마루 약탈자", "새끼곰" 대 "새끼 숲곰"처럼 다르다. 퀘스트는 "들창코 현상수배" 대 "현상 수배: \"들창코\""처럼 다르다. forever-db 쪽은 새 번역 또는 클라이언트 표기로 보인다 `[미검증]`.
- **판매 가격**: 4775, 256657 상인의 가격이 기본 구매가와 다르다(평판 할인 또는 상점별 가격 `[미검증]`).

## 6. 도구 노출

- `local_item`:
  - `drop_rates`: 상위 10개, NPC·오브젝트·아이템 출처, `chance_pct`
  - `drop_rates_note`
  - `vendor_prices`: 관측 가격
  - `sold_by_extra`: QuestieDB에 없는 판매 NPC
  - `vendor_note`
- `local_npc`: `gold_per_kill`(평균, 최소, 최대, 처치 수).
- 이동망(`fdb_travel`, `fdb_taxi`)은 표만 만들었다. 경로 계산 도구는 아직 없다.

## 6.5 한국어 보강(사용자 결정 2026-12-04, 별도 커밋)

- 대상: `npcs.name_ko`, `quests.objectives_ko`가 비어 있고, 그 id가 forever-db `src` 비트에서 pfQuest(64)·VMaNGOS(16)·cMaNGOS(32)에 없는(= 포에버 델타 전용) 행만. 그래서 클래식 번역이 섞일 수 없다. `src` 비트는 `[관찰]` 1 clientloc, 2 client, 4 questie, 8 att, 16 vmangos, 32 cmangos, 64 pfquest(NPC 3은 116, 델타 NPC 250023은 4).
- 값: NPC는 `loc.koKR.npc`, 퀘스트 목표는 `loc.koKR.qtext[id].o`(우리 `objectives_ko`와 같은 목표 문장)에서 한글이 있는 것만.
- 결과 `[관찰]`: NPC 이름 1,835개(비어 있던 6,464개 중), 퀘스트 목표 1,491개(비어 있던 2,533개 중). 2026-12-04 같은 규칙을 오브젝트·아이템 이름에도 넓혔다: 오브젝트 484개, 아이템 464개(`foreverdb.name_candidates`). 앞선 추정 1,838·1,588과의 차이는 클래식 원천에도 있는 id를 뺀 것이다.
- 기록: 행마다 `ko_source='foreverdb@2026.12.03.70'`, 그리고 `value_fills(table_name, row_id, field, final_value, source, policy_id, build_id)`. 덮어쓰기가 아니라서 `value_overrides`에는 넣지 않는다.
- forever-db 채움 값을 기준으로 한 우선순위(정책 `ko_fill_foreverdb_delta_only`): forever-db koKR(델타 전용 id)은 QuestieDB l10n(고정 sha)과 wago 값을 덮어쓰지 않는다.
  forever-db 값이 들어간 `ko_source='foreverdb@…'` 행은 NPC에 한해 클라이언트 캐시(WDB) 사이드카 이름이 나중 단계에서 승격시킬 수 있다.
  l10n·wago 행은 사이드카도 덮어쓰지 않고 다르면 `disagree`로만 센다(docs/14 41.4).
  다시 빌드할 때는 `ko_source='foreverdb@…'` 행만 비우고 다시 판단한다.
- 도구: `local_npc`는 `ko_source` 열을 그대로 내고, `local_quest`는 `ko_source`를 붙인다.
- 요구 레벨 충돌 351건 중 `suspect_client_value`와 겹치는 134건은 `value_conflicts`(규칙 `foreverdb_item_fields`)에 근거로 남아 있다. 정책(클라이언트 값 우선)은 유지한다. 조회: `SELECT … FROM value_conflicts f JOIN value_overrides v ON v.row_id=f.row_id AND v.field=f.field WHERE f.rule_id='foreverdb_item_fields' AND v.note='suspect_client_value'`.

## 7. 하지 않은 것과 다음 단계

- 원 출처(VMaNGOS, cMaNGOS, pfQuest, ATT, Drop Tables 등) 재병합은 하지 않는다.
- `qtext`(대화문), `zbord`(지역 경계), `qx`, `legacy`, `crit`, 업적 등은 이번 범위 밖이다. `qwk`는 사용자 결정으로 하지 않는다.
- 크기를 더 줄이려면 드롭 상한을 40에서 20으로 내린다(약 -3 MB `[추정]`).

## 8. 재빌드

`feat/db-items` 병합 뒤 이 브랜치를 병합하면 다음 순서로 재빌드한다.
1. `python -X utf8 tools/wowf_db/build.py build --wago`
2. `python -X utf8 tools/wowf_db/build.py build`: 잠긴 릴리스 파일이 캐시에 없으면 `gh release download`로 받는다. `latest`가 이미 바뀌었으면 sha256이 달라 실패한다.
3. `python -X utf8 tools/wowf_db/build.py check`

2단계가 sha256 불일치로 실패하면 `python -X utf8 tools/wowf_db/build.py build --foreverdb --update`로 새 릴리스에 고정한 뒤 다시 측정한다. 이 경우 고정 값이 바뀐 것이므로 문서 숫자도 다시 잰다.
