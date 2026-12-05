# 데이터 애드온(WowfAskData) 제거 실험

브랜치 `exp/no-addon-data`, 기준 커밋 `9e342c7`(작업을 시작할 때의 main). 작업 중 main 이 `dceb60c` 로 나아갔다(개발 전용 애드온 `WowfAskDev` 분리 병합 등). 이 문서의 비교와 줄 번호는 모두 `9e342c7` 기준이다. `git merge-tree --write-tree dceb60c HEAD` 로 본 결과 충돌은 없다. 병합 전 실험 문서라 `docs/index.md` 에 링크하지 않는다.

## 1. 목적

애드온이 데이터 애드온 `WowfAskData`(`Data_*.lua`)에서 한국어 이름, 좌표, 시작 NPC, 택일 퀘스트를 직접 읽는 이유를 확인했다. 같은 일을 백엔드 refs 나 게임 API 가 대신할 수 있는지 보고, 배포 애드온에서 이 의존을 걷어내는 최소 변경을 시험했다.

결론 요약:
- 애드온의 로컬 표 용도는 7가지다. 모두 백엔드가 같은 로컬 DB(`data/db/local.sqlite`)로 refs 에 채워 대신할 수 있다. 게임 API 로는 이름만 일부 대신할 수 있고, 좌표, 시작 NPC, 택일은 대신할 수 없다.
- 같은 입력에 대해 예전 파이프라인과 새 파이프라인의 표시를 대조했다. 38개 항목 중 26개가 같았다. 8개는 출처 줄(`자료: QuestieDB@sha7`)만 달랐고, 4개는 웨이포인트 좌표 정밀도(소수 둘째 자리와 첫째 자리)만 달랐다. 그 밖의 차이는 없었다.
- 권고: **조건부 가**(10절).

## 2. 용도별 판정표

줄 번호는 main(`9e342c7`) 기준이다.

| 용도 | 애드온 코드 위치 | 로컬 표를 쓰는 조건 | 로컬이 없을 때 현재 동작 | 대체 수단 | 근거 |
|---|---|---|---|---|---|
| U1 한국어 이름 q/g/i | `Chat/Refs.lua:355-382` `A.RefName`(로컬 분기 372-379), `LocalName` 337 | koKR 이고 `refs.ko`, 이름 사전, 클라이언트 API 가 모두 이름을 못 줄 때 | 영어 `refs.n` | **백엔드 refs**. 서비스 `_apply_local`(service.py:2935)이 이미 `ko` 를 같은 DB 로 채운다. 남는 빈칸(자동 링크가 뒤에 더한 ref, `names_ko` 표에만 있는 83개 id)은 새 필드 `lk` 로 채운다. 게임 API 는 캐시에 있을 때만 이름을 준다 | `docs/14-local-db.md:1752`(스캔 툴팁은 캐시에 있는 NPC 만 `[관찰]`), `docs/results/quests/forever-quest-sources.md:123`(`GetTitleForQuestID` 는 캐시에 없으면 nil) |
| U1' o/s 이름 | 없음 | 애드온이 읽지 않는다. `LOCAL_KIND = { q, g, i }`(`Chat/Refs.lua:326`)이고, 오브젝트 시작 퀘스트는 `QuestStarterRef` 가 버린다(`UI/Refs.lua:111`, kind 1 만) | 해당 없음 | 해당 없음. `Data_o1.lua`(약 295KB)와 `Data_s1.lua`(약 169KB)는 애드온에서 쓰이지 않는다 | `Data.lua:7-13`(적재만 한다) |
| U2 NPC 좌표 | `Chat/Refs.lua:344-352` `A.RefCoords`, 호출 `RefPlace` 449, `UI/Refs.lua:139, 359, 371` | `g` ref 에 `map/x/y` 중 하나라도 없을 때. 로컬 `n[id]` 의 묶음을 통째로 쓴다 | 위치 줄 없음, 클릭하면 "위치 정보가 없습니다" | **백엔드 refs**. `_apply_local` 은 좌표 키가 하나도 없을 때만 채운다(service.py:2962). 새 `_addon_fields` 는 x/y 가 없을 때 로컬 묶음을 채운다(애드온과 같은 조건). 게임 API 로는 id 로 NPC 위치를 얻는 길을 카탈로그에서 찾지 못했다 `[미검증]` | 9003개 NPC 좌표가 애드온 표와 백엔드 `entity()` 에서 같았다(2.1 측정) |
| U3 퀘스트 시작 NPC | `UI/Refs.lua:108-113` `QuestStarterRef`, 툴팁 201-206, 클릭 358-359 | 퀘스트가 로그에 없고 목표 좌표도 없을 때 | 툴팁에 `시작:` 줄 없음, 클릭하면 "진행 중이 아닌 퀘스트입니다" | **백엔드 refs** 새 필드 `st = {id, n?, lk?, map?, x?, y?}`(목표 좌표가 없을 때만). 게임 API 대체 없음 `[미검증]` | DB `quests.starter_kind/starter_id`, 시작 NPC 가 있는 퀘스트 5218개 |
| U4 택일 퀘스트 | `UI/Refs.lua:225-231` `QuestAlts`, 236 `QuestLogId`, 245 `QuestDoneId`, 상태 아이콘 `Chat/Refs.lua:45-49` | 퀘스트 id 로 상태·툴팁·클릭을 고를 때마다 | 택일 없음(자기 퀘스트 기준) | **백엔드 refs** 새 필드 `alt = [{id, lk?}]`. 판정은 build.py 와 같은 `same_goal_exclusive`(같은 목표만, 209개). 원시 `exclusive_to` 를 쓰면 994/995 같은 다른 목표 택일이 섞인다. 게임 API 대체 없음 | `tools/wowf_db/build.py:872-903`(main) |
| U5 출처 줄 | `UI/Bubbles.lua:37, 50, 69`, `UI/Refs.lua:97, 119, 209-213`, `Chat/Refs.lua:321-324` | 로컬 표로 이름이나 좌표를 해석한 항목이 있을 때 | 줄 없음 | 없앴다. 대신하려면 서비스가 DB `source_sha7` 를 레코드에 실어야 한다(미구현, 9절 결정 필요) | 계약 `docs/11-mvp-contract.md:583` |
| U6 HELLO caps, `db_sha7`, 로드 시점 | `Query/Query.lua:209`(HELLO 직전 `LoadLocalDB`), 216(`db_sha7`), 245(`;db0/1`) | 접속할 때마다 한 번 2.87MB 를 적재 | `db0`, `db_sha7` 없음 | 서비스는 caps 를 상태 표시에만 쓴다. `parse_caps`(service.py:487)의 결과는 `/api/state` 의 `game.caps`(service.py:1540)로만 나가고, `collect.py:462` 는 `col` 만 읽는다. `db` 값으로 갈리는 경로는 없다 `[관찰: grep]`. 새 코드는 `;db0` 을 고정으로 보낸다 | |
| U7 NPC 이름 수집 후보(개발 전용) | `Query/NpcNames.lua:347` `probeIds`(9e342c7). 지금 main(`dceb60c`)에서는 `dev/WowfAskDev/NpcNames.lua:366` 으로 옮겨졌다 | `/wask npc probe` 를 id 없이 부를 때 로컬 `n` 에서 이름 없는 NPC 를 고른다 | 빈 목록(`type(A.LocalDB) == "function"` 가드가 있어 오류는 없다) | 개발 전용 애드온이 후보를 따로 받아야 한다(예: 서비스 CP 응답의 id 목록, 또는 개발 애드온만 데이터 애드온을 읽는다). 이 실험에서는 고치지 않았다. 병합하면 이 브랜치가 `A.LocalDB` 를 없애므로 그 파일은 항상 빈 후보가 된다 | |

### 2.1 백엔드가 지금 refs 에 주는 것

- 필드: `k, id, n, lv, min, ic, rk, map, x, y, zone, ko, loc, nk, cl, lx, sub, dg, dk`(`tools/wowf_ask/slots.py:23-24`), 아이템은 `q, slot, eq, bag` 이 더해지고, 게임용 필터가 `ip, hp, src` 를 뺀다(service.py:2997, main).
- `ko`: koKR 이면 퀘스트 로그 제목, NAMES 학습 사전, 로컬 `name_ko` 순으로 채운다(`finalize_refs`, `_apply_local`). 기술 `s` 도 로컬에 있으면 채운다. koKR 이 아니면 `strip_ko` 가 `ko, sub, dg` 를 지운다(service.py:570-578).
- 좌표: NPC 는 `_apply_local` 이 좌표 키가 하나도 없을 때만 채운다. 퀘스트는 게임이나 wowdb 로 얻은 목표 좌표만 있다.
- 빈칸이 남는 경로: `_finalize` 에서 `autolink.apply` 가 `_apply_local` 뒤에 돌아 그 뒤에 더해진 ref 는 보강되지 않는다(service.py:2779-2783). 진행 레코드의 사실 버튼(`factrefs`)과 확인된 사실 폴백은 NPC 종류 필드만 채운다(service.py:1237, 2410).
- 애드온 표와 백엔드 `entity()` 대조(실제 DB, 읽기 전용): 퀘스트 6031개 이름 중 1개, NPC 11049개 중 78개, 아이템 28826개 중 4개만 백엔드 `entity()` 에 한국어 이름이 없었다(모두 `names_ko` 표에만 있는 id). 이름이 다른 경우는 0건, NPC 좌표 9003개도 모두 같았다.

### 2.2 NAMES 프레임과 데이터 애드온

- NAMES 는 애드온에서 백엔드로 가는 단방향 프레임이다(`docs/11-mvp-contract.md:310-311`). 백엔드가 애드온에 이름을 묻는 왕복은 없다.
- 애드온은 클라이언트 API 로 새로 확인한 이름만 보낸다(`Chat/Refs.lua:538`, `src == "api"`). 로컬 표 이름은 보내지 않는다. 그래서 데이터 애드온이 있든 없든 NAMES 수는 같다. 대조 시험에서도 NAMES 내용이 같았다(`m1429=엘윈 숲` 1건).
- 한도: 애드온 이름 사전 `NAMES_MAX = 300`, 프레임당 `NAMES_PER_FRAME = 8`(`Chat/Refs.lua:6-7`). 서비스 사전 상한은 5000(service.py:87). NAMES 를 보내면 PUMP 14개(각 3900바이트)가 뒤따른다(`run_tests.py` 공통 검사).
- 계약 19.4 의 "백엔드 NAMES 왕복 없이"는 실제 동작과 맞지 않는다. 데이터 애드온은 NAMES 를 줄이지 않았다.

## 3. 변경 요약

커밋 `181da02`(코드와 시험), 문서 커밋은 이 파일. diff 통계(코드 커밋): 12개 파일, +718 / −204.

| 파일 | 변경 |
|---|---|
| `dev/WowfAsk/Chat/Refs.lua` | `LoadLocalDB/LocalDB/LocalSource/LocalName`, 로컬 `RefCoords` 분기 제거. `RefCoords` 는 refs 값만 돌려준다(334). `CopyRefs` 가 `lk`, 퀘스트 `st`, `alt` 를 검증해 복사하고 `A.questAlts`, `A.localNames`(300개 상한)에 모은다(96-115, 155-180). `RefName` 순서: `ko` → 이름 사전 → 클라이언트 API → `lk`(또는 같은 id 의 기억한 `lk`) → `n`(358) |
| `dev/WowfAsk/UI/Refs.lua` | `QuestStarterRef(r)` 는 `r.st`(107), `QuestAlts(id)` 는 `A.questAlts`(216), 출처 줄과 `loc=local` 꼬리 제거 |
| `dev/WowfAsk/UI/Bubbles.lua` | 말풍선 출처 줄 제거 |
| `dev/WowfAsk/Query/Query.lua` | HELLO 직전 적재와 `db_sha7` 제거, caps `;db0` 고정(242) |
| `tools/wowf_ask/service.py` | `_addon_fields`(2972): 슬롯에 쓰기 직전 빈칸만 채운다. `lk`(koKR), NPC 좌표 묶음, 퀘스트 `st`(목표 좌표가 없을 때), `alt`. 호출: `_finish` 의 `refs`(3046)와 누적 답(3059), 진행 레코드 `factrefs`(2553). 실패해도 답은 그대로 나간다 |
| `tools/wowf_ask/localdb.py` | `quest_alts`(575, 처음 한 번 전체 계산 약 120ms 후 캐시), `quest_starter`(589). 필요한 열이 없는 옛 스키마나 시험 스키마에서는 빈 값 |
| `tools/wowf_db/quest_alts.py` | 새 파일. `same_goal_exclusive` 와 `_goal_key` 를 build.py 에서 옮겼다. build.py 는 다시 가져와 쓰고(`test_build` 21건 그대로 통과), 서비스는 파일 경로로 읽는다(build.py 의 무거운 의존을 피함) |
| 시험 | `tools/wowf_ask/test_addon_fields.py`(10건, 새 파일), `dev/WowfAsk/tests/run_tests.py` 로컬 DB 시나리오 갱신, `dev/WowfAsk/tests/compare_nodata.py`(새 파일, 예전과 새 파이프라인 대조) |
| `dev/WowfAsk/README.md` | v7.0 절을 새 동작으로 고침 |

고치지 않은 것(영향만 기록): `tools/wowf_ask/install.ps1:15` 와 `uninstall.ps1:7` 은 여전히 `WowfAskData` 를 연결·해제한다. `tools/site/install_steps.json:151, 155, 218, 222, 235` 의 "연결 258개"와 `tools/test_publish_pages.py:711` 도 `WowfAskData` 를 전제한다. `Core/LicenseData.lua` 의 라이선스 전문 위치는 `WowfAskData/Licenses/...`(와스크 자체 GPL-3.0 포함)를 가리킨다.

접두 캐시: `git diff main -- tools/wowf_ask/claude_runner.py tools/wowf_ask/local_mcp.py tools/wowf_ask/categories.py` 는 빈 출력이다. `SYSTEM_PROMPT` sha256 앞 12자 `62daab772287`, `test_sells_list`(TOOLS 해시 `296982fd…` 포함) 22건 통과.

## 4. 시험 결과

| 시험 | main | 브랜치 |
|---|---|---|
| 애드온 모의 시험 `run_tests.py` | 3186/3186 | 3193/3193 |
| `test_service` | 31 OK(1 skip) | 31 OK(1 skip) |
| `test_collect` | 44 OK | 44 OK |
| `test_refs` | 11 OK | 11 OK |
| `test_npc_kind` | 17 OK | 17 OK |
| `test_autolink` / `test_autolink2` / `test_chain_ids` | 62 / 15 / 6 OK | 같음 |
| `test_progress_svc` | 8 OK | 8 OK |
| `test_local` / `test_local_first` | 15 / 11 OK | 같음 |
| `test_build`(wowf_db) | 21 OK | 21 OK |
| `test_addon_fields`(새) | 없음 | 10 OK |
| `test_addon_licenses` / `test_publish_pages` | 기준 미측정 | 21 OK / OK |
| 전체 발견 실행 `tools/wowf_ask`(`unittest discover -p "test_*.py"`) | 기준 미측정 | 1965건, 실패 1(skip 96, 예상 실패 1) |
| 전체 발견 실행 `tools/wowf_db` | 기준 미측정 | 309건 OK(skip 2) |

브랜치에서 실패한 1건은 `test_npc_absent.HarnessSignal.test_repository_json_strings_have_no_signal` 이다. 저장소 JSON 의 화면 설명 문자열을 문제 삼는 시험이다. 기준 커밋 `9e342c7` 의 임시 워크트리에서도 같이 실패했고, 이 브랜치는 JSON 파일을 바꾸지 않았다. 원래 있던 실패다.

### 4.1 애드온 모의 시험에서 바뀐 검증

로컬 표를 직접 보던 검증은 "백엔드가 채운 refs 를 쓴다"는 뜻으로 바꿨다. 모의 백엔드는 예전 모의 표와 같은 내용(`MOCK_LOCAL`)으로 서비스 보강을 흉내 낸다(`backend_fill`). 예전 모의 `WowfAskData` 폴더는 그대로 깔아 두고 애드온이 읽지 않는지 본다.

- 지운 검증: `localdb: 로컬에 없는 항목 툴팁에는 출처 줄 없음`(출처 줄 기능이 없어짐), `localdb: 데이터 표 1회 로드`(→ `로드하지 않음` 으로 바꿈), `quest_target: loc=local 이면 자료: QuestieDB@sha`(→ `출처 꼬리 없음`).
- 바꾼 검증: `localdb: HELLO caps db0, db_sha7 없음(데이터 애드온이 깔려 있어도)`, 이름·좌표·웨이포인트 검증은 출처를 `lk`/백엔드 좌표로, `quest_alt`/`gj_alt` 은 택일 자료를 refs 의 `alt` 로.
- 더한 검증: `localdb: 데이터 애드온을 로드하지 않음`, `localdb_none: 좌표 보강이 없으면 웨이포인트 없음`, `localdb_reload`(/reload 뒤 대화 기록 복원에서 `lk/st/alt` 와 택일 표, 택일 이름이 다시 살아남) 등 7건.

### 4.2 예전/새 파이프라인 대조(`compare_nodata.py`)

입력: 실제 DB id 로 만든 모델 모양 refs 12개(`{k, id, n}`). NPC 좌표 있음/없음, 한국어 이름 없음, `names_ko` 표에만 있는 NPC·퀘스트·아이템, 시작 NPC 가 있는 퀘스트 7, 택일 526/324, 목표가 다른 택일 994, 지도만 있는 NPC ref(240, map 1436)를 담았다.

- 예전: 기준 커밋 `9e342c7` 의 애드온(`git archive`, 스크립트 기본값은 `git merge-base main HEAD`) + 서비스 `_apply_local` + 게임용 필터 + 표본 id 만 담은 실제 `addon_rows_db` 행으로 만든 `WowfAskData`.
- 새것: 브랜치 애드온 + `_apply_local` + `_addon_fields`, 데이터 애드온 없음.
- 비교 항목 38개: 본문, 말풍선 메타, 버튼마다 툴팁 줄과 클릭 호출·안내, 택일 상태(324 를 로그에 넣은 뒤 526 의 툴팁, 로그 id, 아이콘, 클릭), NAMES 내용.
- 대조는 koKR 만 본다. enUS 는 `run_tests.py` 의 `localdb_en`(lk 를 싣지도 쓰지도 않음)과 `test_addon_fields` 의 `test_enus_no_korean` 만 확인한다.

| 결과 | 수 | 항목 |
|---|---|---|
| 같음 | 26 | |
| 출처 줄만 다름 | 8 | `meta`, `tip:g240`, `tip:g19199`, `tip:q7`, `tip:q526`, `tip:q994`, `tip:q9119`, `alt:tip526` |
| 웨이포인트 정밀도만 다름 | 4 | `click:g240`(예 `1429:0.4211:0.6593` → `1429:0.421:0.659`), `click:q7`, `click:q526`, `click:q994` |
| 그 밖의 차이 | 0 | |

### 4.3 변이 시험

대조 시험에서 새 파이프라인의 보강을 하나씩 빼면 모두 실패했다(종료 코드 1).

| 뺀 보강 | 달라진 항목 수 | 예 |
|---|---|---|
| `lk` | 11 | 본문, `names_ko` 전용 NPC·퀘스트·아이템, 시작 NPC 이름 |
| `st` | 6 | 퀘스트 7/526/994 의 `시작:` 줄과 클릭 |
| `alt` | 4 | 526 의 상태 아이콘, 툴팁, 로그 id, 클릭 |
| NPC 좌표 | 7 | NPC 툴팁 위치 줄, 클릭, NAMES 의 지역 이름 |

서비스 호출 지점을 하나씩 지운 변이(`test_addon_fields`): `_finish` 의 refs, 누적 답 refs, 진행 `factrefs` 세 곳 모두 각자의 시험(`test_slot_record_carries_fields`, `test_answers_path_carries_fields`, `test_progress_factrefs_carry_fields`)이 1건씩 실패했다.

애드온 소스를 직접 바꾼 변이(시나리오 `localdb, quest_alt, quest_view, godjohnson`):
- `CopyRefs` 가 `lk` 를 버림: 7건 실패
- `CopyRefs` 가 `st` 를 버림: 2건 실패 + 예외 1
- `QuestAlts` 가 `A.questAlts` 를 무시: 6건 실패 + 예외 1

### 4.4 응답 크기(슬롯 `Data.lua`, `slots.render_data`)

실제 DB 에서 무작위로 고른 id(시드 7)로 만든 합성 레코드다. 줄 12개(각 약 130바이트)와 refs 를 담았다. 예전 = `_apply_local` + 필터, 새것 = + `_addon_fields`.

| 레코드 | 예전 평균 | 새 평균 | 증가 | 새 최대 | refs 가 잘린 레코드 |
|---|---|---|---|---|---|
| refs 16(퀘스트 6, NPC 6, 아이템 4), 200건 | 3372B | 3911B | +540B(16.0%) | 4276B | 0 |
| refs 16(퀘스트 12, NPC 4), 200건 | 3261B | 4334B | +1073B(32.9%) | 4824B | 0 |
| refs 8(택일 포함), 200건 | 2605B | 3090B | +484B(18.6%) | 3434B | 0 |
| 누적 답 3개 × refs 16(퀘스트 12), 100건 | 10812B | 15110B | +4298B(39.7%) | 16002B | 0 |

- 상한은 24576B(`slots.py:25`)다. 표본 어디에서도 `fit_record` 가 refs 를 더 자르지 않았다.
- 무작위 퀘스트는 대부분 목표 좌표가 없어 `st` 가 붙는다. 실제 답에서 퀘스트 비중이 낮으면 증가도 작다.
- 보강 시간: refs 16개당 평균 8.5ms(SQLite 조회).
- 대조 표본(refs 12개)의 refs JSON: 1177B → 1731B.

### 4.5 인게임에서만 확인되는 것(하지 않음)

지연 체감, 실제 툴팁과 지도 핀, `GetItemInfo`/`GetTitleForQuestID` 캐시 타이밍, 클라이언트 메모리. 7절의 점검 절차로 사용자가 확인한다.

## 5. 달라지는 동작

1. **출처 줄이 사라진다.** 말풍선 메타 아래 `자료: QuestieDB@<sha7>`, NPC·퀘스트 툴팁의 같은 줄, 목표 위치 줄의 `loc=local` 꼬리가 없어진다. 이름과 좌표는 여전히 QuestieDB 에서 온다.
2. **웨이포인트 정밀도.** 예전 로컬 표는 좌표를 소수 둘째 자리로 줬다. refs 는 첫째 자리다(백엔드 `entity()` 가 반올림하고, 애드온 `CopyRefs` 의 `coord()` 도 0.1 단위로 자른다). 차이는 지도 폭의 0.05% 이하다.
3. **지도만 있는 NPC ref**(wowdb 가 `map` 만 준 경우): 예전에도 애드온은 로컬 묶음(지도와 x, y)을 통째로 썼다. 이제는 서비스가 같은 묶음을 슬롯에 쓴다. 표시는 같지만 슬롯의 `map` 이 wowdb 값에서 로컬 값으로 바뀐다. `_apply_local` 의 "다른 지도의 좌표를 섞지 않는다" 규칙(`test_local` 의 `test_wowdb_coords_not_overwritten_partial`)은 그대로다.
4. **refs 밖의 id.** 예전에는 refs 에 없는 토큰이나 택일 줄의 상대 퀘스트도 로컬 표로 이름을 찾았다. 이제는 이번 세션에 refs 로 받은 id 의 `lk` 만 기억해 쓴다(택일 상대 이름은 `alt` 에 같이 온다). 서비스의 `finalize_refs` 가 해석 못 한 토큰을 지우므로 실제 영향은 작다고 본다 `[미검증]`.
5. **이전 대화 기록.** 이 변경 전에 저장된 대화 기록(SavedVariables)의 refs 에는 `lk/st/alt` 가 없다. 업데이트 직후 예전 말풍선은 영어 이름, 시작 NPC 없음, 택일 없음으로 보일 수 있다(한 번뿐).
6. **접속 때 적재가 없어진다.** HELLO 직전에 2.87MB 를 읽던 일이 없다(`docs/14-local-db.md:90-91`: lupa 측정 100~290ms, 게임 안은 `[미검증]`).
7. **개발 전용 `/wask npc probe`** 를 id 없이 부르면 후보가 비어 있다(U7).
8. **버전 섞임.** 새 서비스 + 예전 애드온: 예전 `CopyRefs` 가 모르는 필드(`lk/st/alt`)를 버리고 데이터 애드온으로 예전처럼 동작한다. 예전 서비스 + 새 애드온: 보강이 없으므로 클라이언트가 모르는 이름은 영어, 시작 NPC 없음, 택일 없음이 된다(`localdb_none` 시험).

## 6. 이득과 비용

- 배포 크기: 데이터 파일 2,868,134바이트(`Data_q1/n1/o1/i1/s1/meta`) + 로더·TOC 약 1KB 가 애드온 폴더에서 빠진다. `Licenses/` 약 96KB 는 위치를 정해야 한다(아래). 이 중 `Data_o1`(약 295KB)과 `Data_s1`(약 169KB)은 지금도 애드온이 쓰지 않는다.
- 메모리와 접속 시간: 접속마다 하던 적재가 없어진다(5절 6).
- 응답 크기: 슬롯 레코드가 16~40% 커진다(4.4). 상한 안이다.
- 서비스 부하: refs 16개당 약 8.5ms, 택일 표 최초 계산 약 120ms(락을 잡은 채 한 번).
- 인게임 라이선스 표기:
  - 출처 줄이 없어져 게임 화면에서 QuestieDB 출처를 보는 곳은 라이선스 탭뿐이다.
  - 라이선스 탭의 전문 위치(`Core/LicenseData.lua`, 원본 `tools/addon_licenses.json:21, 61-64, 86`)는 `WowfAskData/Licenses/` 를 가리킨다. 와스크 자체 GPL-3.0 전문도 여기 있다. 데이터 애드온 폴더를 설치하지 않으면 탭이 없는 파일을 가리킨다.
  - 선택지: (가) `Licenses/` 만 남긴 `WowfAskData` 폴더를 계속 설치한다. (나) 전문을 `WowfAsk/Licenses/` 로 옮기고 `addon_licenses.json`, 생성기, 설치·제거 스크립트, `install_steps.json`, `test_publish_pages` 를 함께 고친다.
- Blizzard 데이터 재배포 단서(`NOTICE.md:41`)는 애드온 폴더에서는 없어진다. 하지만 서비스가 쓰는 로컬 DB 를 배포하면 같은 질문이 남는다.
- 계약 개정: `docs/11-mvp-contract.md:583`(19.4)과 `docs/14-local-db.md` 5절(88-116, 애드온 스키마·출처 줄)을 고쳐야 한다. 새 refs 필드 `lk, st, alt` 를 13.2 refs 절에 더해야 한다.

## 7. 위험

- **서비스 DB 의존.** 이름, 좌표, 시작 NPC, 택일이 모두 서비스의 로컬 DB 에 달린다. DB 가 없거나 옛 스키마면 영어 이름, 시작 NPC 없음, 택일 없음이 된다. 예전에는 애드온 표가 서비스와 따로 있었다. 둘 다 같은 `build.py` 산출물이라 실제로 한쪽만 있는 경우는 드물다.
- **보강 누락 경로.** 슬롯 출력 경로 세 곳(`_finish` refs, 누적 답 refs, 진행 `factrefs`)에 넣었다. 새 출력 경로가 생기면 `_addon_fields` 를 빠뜨릴 수 있다.
- **크기.** 누적 답 3개 × 퀘스트 위주 refs 16개가 최대 16,002B 였다. 답이 길고 refs 가 많으면 `fit_record` 가 앞선 답의 refs 를 더 일찍 자를 수 있다.
- **`lk` 와 `ko` 의 우선순위.** `lk` 는 클라이언트 이름보다 뒤다(예전 로컬 표와 같음). 하지만 `_apply_local` 이 이미 채운 `ko` 는 클라이언트 이름보다 앞이다. 이 순서는 원래 있던 것이고 이 실험이 바꾸지 않았다.

## 8. 사용자 인게임 점검 절차

준비: 게임을 끈 상태에서 AddOns 의 `WowfAsk` 연결이 이 브랜치의 `dev/WowfAsk` 를 가리키고, 서비스도 이 브랜치 코드로 다시 시작해야 한다(병합 전에는 연결 대상을 바꿔야 한다). 캐릭터 선택 화면의 애드온 목록에서 `WowfAskData` 를 끈다. WTF 는 고치지 않는다. 월드 진입 뒤 입력은 사용자가 직접 한다.

1. **NPC 이름과 위치.** `/wask` 를 열고 "골드샤이어 여관주인 어디 있어?"를 묻는다. 정상: NPC 버튼이 한국어 이름이고, 마우스를 올리면 `엘윈 숲 x, y` 줄이 보이며, 누르면 지도 웨이포인트가 찍힌다. 이상: 영어 이름이 남거나, "위치 정보가 없습니다" 가 나온다.
2. **시작 NPC.** 로그에 없는 퀘스트를 묻는다(예: "코볼트 소탕 어디서 받아?"). 정상: 퀘스트 버튼 툴팁에 `(진행 중 아님)` 과 `시작: 치안대장 맥브라이드 (엘윈 숲 48.9, 41.6)` 가 보이고, 누르면 그 위치에 웨이포인트가 찍힌다.
3. **아이템 이름.** "리넨 옷감 어디서 구해?"를 묻는다. 정상: 아이템 버튼이 한국어 이름이다. 접속 직후 잠깐 영어였다가 몇 초 안에 한국어로 바뀌는 것은 클라이언트 캐시 때문이라 정상이다.
4. **택일 퀘스트(해당 퀘스트가 있을 때만).** 같은 목표의 택일 퀘스트 중 하나(예: 사라진 주괴 324 / 라이트포지 주괴 526)를 로그에 넣은 상태에서 다른 쪽을 묻는다. 정상: 버튼 아이콘이 노란 `!` 이고, 툴팁에 `진행 중: <로그의 퀘스트> (같은 목표의 택일 퀘스트)` 가 보인다.
5. **출처 줄.** 말풍선 아래와 툴팁에 `자료: QuestieDB@...` 줄이 없어야 한다(의도한 변경). 라이선스 탭에 QuestieDB 항목은 그대로 있어야 한다.
6. **`/reload`.** UI 만 다시 불러오고 클라이언트 캐시는 남는다. 대화 기록의 같은 말풍선이 1~4와 같은 이름, 툴팁, 클릭 동작을 보여야 한다.
7. **게임 재시작.** 클라이언트 캐시까지 비운다. 1~3을 다시 묻는다. 정상: 이름이 한국어(서비스가 준 이름)로 보인다. 아이템 툴팁은 처음 한 번 늦게 뜰 수 있다.
8. **오류 확인.** 위 과정에서 Lua 오류 창이 뜨지 않아야 한다. 게임 폴더의 `_forever_\Errors` 에 새 기록이 없어야 한다.

## 9. 결정이 필요한 것

- 출처 줄: (가) 없앤 채 라이선스 탭으로 충분하다고 본다. (나) 서비스가 레코드에 `src_db = QuestieDB@sha7` 를 실어 예전 줄을 되살린다(레코드마다 약 30바이트). 계약 19.4 는 어느 쪽이든 고쳐야 한다.
- 라이선스 전문 위치: 6절의 (가) 또는 (나).
- 설치 연결 수(258 → 257)와 제거 스크립트: 위 결정 뒤에 고친다.
- 개발 전용 NPC 이름 수집 후보의 원천(U7).

## 10. 권고

**조건부 가.** 근거:
- 대조 시험 38개 항목에서 출처 줄과 0.05% 이하 좌표 정밀도 말고는 차이가 없었다. 변이 시험 7가지가 모두 차이를 잡았다.
- 서비스는 이미 같은 DB 로 대부분의 `ko` 와 NPC 좌표를 채우고 있었다. 애드온 표가 따로 맡던 일은 빈칸 보강, 시작 NPC, 택일 세 가지뿐이었다.
- 배포에서 2.87MB 와 접속 때 적재가 빠지고, 애드온 데이터와 서비스 DB 가 어긋날 여지가 없어진다.

조건:
1. 9절의 출처 줄과 라이선스 전문 위치를 결정한다.
2. 계약 19.4, `docs/14` 5절, refs 필드(13.2)를 개정한다.
3. 8절 인게임 점검을 통과한다.
4. 이전 대화 기록의 한 번뿐인 표시 저하(5절 5)를 받아들인다.

## 11. 미검증

- 게임 API 로 NPC 위치, 퀘스트 시작 NPC, 택일 관계를 id 로 얻는 방법. API 카탈로그 문서에서 찾지 못했다.
- 게임 안 실제 표시(툴팁, 지도 핀, 웨이포인트)와 지연 체감, 접속 때 적재가 없어진 효과.
- refs 밖 id 이름 손실(5절 4)의 실제 빈도.
- 실제 답의 퀘스트·NPC 비중에 따른 응답 크기 증가. 4.4 는 합성 표본이다.
- 개발 전용 애드온 브랜치(`feat/npc-names-dev-only`)와 합칠 때의 충돌. 그 브랜치는 보지 않았다.
