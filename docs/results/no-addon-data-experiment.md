# 데이터 애드온(WowfAskData) 제거 실험

실험 보고서, 병합 전 문서.

- 브랜치 `exp/no-addon-data`. 갈라진 지점은 `9e342c7`이고, main `dceb60c` 를 병합했다(충돌 없음).
- 대조 시험의 기준 애드온은 `git merge-base main HEAD` = `dceb60c` 이다.
- 현재 동작의 정본은 `docs/11-mvp-contract.md` 13.2·19.4, `docs/14-local-db.md` 5절이다.

## 1. 결론

- 애드온은 로컬 DB 값을 데이터 애드온으로 읽지 않는다. 서비스가 같은 로컬 DB 로 슬롯 refs 의 빈칸을 채운다.
- 이름·좌표의 출처는 DB 필드에서 만든 `ds`/`dx` 로 함께 보낸다. 애드온은 그 값을 그대로 `자료: …` 줄로 보인다.
- 기준 애드온과 데이터 표를 쓴 파이프라인과, 새 파이프라인의 화면을 38개 항목에서 대조했다.
  - 25개 같음
  - 9개는 새 쪽에만 자료 줄이 있음(서비스가 준 로컬 DB 이름·좌표의 출처, 4.2)
  - 4개는 웨이포인트 좌표 정밀도만 다름(지도 폭의 0.05% 이하)
  - 그 밖의 차이 0
- 실제 서비스 경로로 만든 refs 를 애드온 모의에 넣는 종단 시험(4.0)에서 자료 줄이 나온다.
- 게임 AddOns 에는 `WowfAsk` 와 슬롯 256개만 연결한다(연결 257개).
- `dev/WowfAskData` 는 데이터 생성기 출력과 고지 원천 폴더다. 게임 AddOns 에는 연결하지 않는다.

## 2. 용도별 판정표

줄 번호는 기준 커밋 `9e342c7` 의 애드온 코드다.

| 용도 | 기준 애드온 위치 | 새 방식 | 게임 API 로 대신할 수 있나 |
|---|---|---|---|
| U1 한국어 이름 q/g/i | `Chat/Refs.lua:372-379`, `LocalName` 337 | 서비스 `lk`(+`ds`). `_apply_local`(service.py)이 먼저 `ko` 를 채우고, 남은 빈칸은 `lk` 로 채운다 | 캐시에 있을 때만(`docs/14-local-db.md:1752`, `docs/results/quests/forever-quest-sources.md:123`) |
| U1' o/s 표 | 없음(`LOCAL_KIND = { q, g, i }`, 326) | 해당 없음 | 해당 없음 |
| U2 NPC 좌표 | `RefCoords` 344 | 서비스 `map/x/y`(+`dx`) | id 로 위치를 주는 API 를 카탈로그에서 찾지 못함 `[미검증]` |
| U3 퀘스트 시작 NPC | `UI/Refs.lua:108-113` | 서비스 `st` | 없음 `[미검증]` |
| U4 택일 퀘스트 | `UI/Refs.lua:225-231` | 서비스 `alt`(`tools/wowf_db/quest_alts.py`, build.py 와 같은 판정) | 없음 |
| U5 출처 줄 | `UI/Bubbles.lua:69`, `UI/Refs.lua:97, 210` | 서비스 `ds`/`dx`, 애드온 `A.NoteSource`/`A.SourceLine` | 해당 없음 |
| U6 HELLO caps `db`, `db_sha7` | `Query/Query.lua:209, 216, 245` | `caps` 에 `db` 항목 없음. 서비스는 caps 를 상태 표시에만 쓴다(`parse_caps`, `collect.py` 는 `col` 만 읽음) | 해당 없음 |
| U7 개발 전용 NPC 이름 수집 후보 | main `dev/WowfAskDev/NpcNames.lua:366` | `A.LocalDB` 가 없어 id 없이 부르면 후보가 빈 목록이다(가드로 오류 없음). 개발 애드온 쪽 원천이 따로 필요하다 | 해당 없음 |

- 로컬 표와 백엔드 `entity()` 대조(실제 DB, 읽기 전용):
  - 엔티티 조회에 한국어 이름이 없던 것은 퀘스트 1, NPC 78, 아이템 4건이다. 서비스는 이 이름을 `names_ko` 표로 채운다.
  - 이름이 다른 경우 0건, NPC 좌표 9,003건 모두 같았다.
- NAMES 는 애드온에서 서비스로 가는 단방향 프레임이고 `lk` 를 보내지 않는다. 대조 시험의 NAMES 내용은 양쪽이 같다.

## 3. 출처 필드 설계

### 3.1 refs 필드

| 필드 | 붙는 곳 | 조건 |
|---|---|---|
| `ds` | ref, `st`, `alt` 항목 | koKR 에서 화면 이름(`ko` 또는 `lk`)이 로컬 DB 이름과 같을 때. 앞 단계(`_apply_local`, 자동 링크, 로컬 도구 엔티티)가 채운 `ko` 포함 |
| `dx` | NPC ref, `st` | NPC 좌표가 로컬 DB 대표 좌표와 같을 때(앞 단계가 채운 경우 포함, 로케일 무관). wowdb·게임이 준 다른 좌표에는 없음 |
| `dx` | 퀘스트 ref | `loc="local"` 목표 좌표에 `dx` 가 없을 때(기본 원천) |

### 3.2 DB 필드와 표기

표기는 `tools/wowf_ask/localdb.py` `source_label` 에서만 만든다.

| DB 필드 | 표기 | 실제 DB 분포 |
|---|---|---|
| `quests/npcs/items.ko_source` NULL, 또는 `names_ko` 전용 | `<meta.source>@<meta.source_sha 앞 7자>` = `QuestieDB@e185058` | 한국어 이름 있는 NPC 9,118 |
| `ko_source` `foreverdb@<버전>` | 값 그대로 `foreverdb@2026.12.03.70` | NPC 1,747 |
| `ko_source` `wago:Creature@71139` | `meta.wago_source` = `wago.tools DB2@71139` | NPC 87 |
| `ko_source` `client-wdb@<빌드>`, `addon-tooltip@<날짜>` | `게임 클라이언트@<@ 뒤 값>` (NOTICE 의 "게임 클라이언트에서 얻은 한국어 이름"과 같은 표현) | NPC 19 |
| `locations.origin` `base/delta/traces/fixes` | `QuestieDB@e185058` | 좌표 101,985 |
| `locations.origin` `foreverdb` | `foreverdb@<meta.foreverdb_version>` | 좌표 4 |

- `meta.source` 가 없는 DB 는 표기를 만들지 않는다. 그 밖의 값은 30자로 자른 원문이다.
- 사용자에게 보이는 표기에는 수집 방식 문자열(`client-wdb`, `addon-tooltip` 등)이 나오지 않는다. 시험 `test_source_labels_from_db_fields` 가 확인한다.

### 3.3 애드온 표시와 요약 규칙

- 렌더 중 `ds` 가 있는 이름(`ko` 또는 `lk`)을 쓰면 `ds`, `dx` 가 있는 좌표를 위치로 쓰면 `dx` 를 모은다.
- 말풍선 메타 아래와 버튼 툴팁 끝에 `자료: <출처들>` 한 줄을 붙인다.
- 여러 원천이 섞이면 처음 나온 순서의 고유 값을 `, ` 로 잇고 60자(`A.SOURCE_LINE_MAX`)에서 자른다.
- 퀘스트 목표 위치 줄은 `loc="local"` 이면 `· 자료: <dx>` 를 붙인다.
- 이 줄은 `src`(근거 출처, `attribution.py` 의 Leatrix 라벨과 모델이 쓴 출처 문자열)와 다른 줄이다. 두 줄의 표기 값은 겹치지 않는다.

## 4. 시험 결과

### 4.0 인게임 점검에서 찾은 누락과 수정

- 첫 인게임 점검에서 서비스가 로컬 DB 로 채운 NPC 이름·좌표의 툴팁과 말풍선 메타 아래에 `자료:` 줄이 없었다. 해당 화면은 "코볼트 소탕" 답의 치안대장 맥브라이드 툴팁과 티란데 위스퍼윈드 툴팁이다.
- 원인: `_addon_fields` 는 자기가 채운 빈칸에만 `ds/dx` 를 붙였다. `_finalize` 의 이름 해석, `_apply_local`, 자동 링크는 그보다 먼저 같은 로컬 DB 로 `ko`·좌표를 채운다. 그 ref 들에는 `ds/dx` 가 없었다.
- 실제 DB 로 서비스 경로(`_finalize` → `_addon_fields`)를 재현한 결과(수정 전):

| 항목 | 이름 출처 | 좌표 출처 | 시작 NPC 출처 | 택일 출처 |
|---|---|---|---|---|
| 퀘스트 7 코볼트 소탕 | 없음 | 해당 없음 | 있음(`st.ds/dx`) | 해당 없음 |
| NPC 197 치안대장 맥브라이드 | 없음 | 없음 | 해당 없음 | 해당 없음 |
| NPC 7999 티란데 위스퍼윈드 | 없음 | 없음 | 해당 없음 | 해당 없음 |
| 퀘스트 526 / 324 | 없음 | 해당 없음 | 526 있음 | 있음 |

- 수정:
  - 서비스(`_addon_fields`)는 이미 채워진 `ko` 가 로컬 DB 이름과 같으면 `ds` 를, NPC 좌표가 로컬 DB 대표 좌표와 같으면 `dx` 를 싣는다.
  - 애드온(`A.RefName`)은 `ko` 를 쓸 때도 `ds` 를 자료 줄에 모은다.
  - 수정 후 같은 재현에서 위 칸이 모두 채워진다. 게임 이름(NAMES 사전)과 wowdb 좌표만 있는 NPC 에는 붙지 않는다.
- 3077건 모의 시험이 놓친 이유: 모의 백엔드(`backend_fill`)와 대조 시험(`compare_nodata`)이 `_addon_fields` 만 거친 refs 를 썼다. 그래서 `_finalize`·`_apply_local`·자동 링크가 먼저 채우는 실제 경로를 타지 않았다.
- 보강 시험 `dev/WowfAsk/tests/e2e_source_line.py`: 실제 DB 로 `_finalize` → `_addon_fields` refs 를 만들어 애드온 모의에 그대로 넣는다.
  - 결과: 7/7
  - 수정 전 코드: 4/7(인게임 화면과 같은 3건 실패)
  - `--mutate svc`(ds/dx 제거): 3/7
  - `--mutate addon`(NoteSource 무효): 3/7

### 4.0.1 슬롯 기록 경로와 두 번째 누락

인게임 두 번째 점검(애드온 빌드 `ea365fe` 일치)에서도 자료 줄이 없었다.

| 슬롯 레코드를 쓰는 곳 | refs | 보강·출처 |
|---|---|---|
| `_on_lines`(러너가 답 줄을 먼저 보낼 때, ask 기본 경로) | 있음 | 이전: 게임용 필터만, 보강 없음 → 수정: `_slot_refs` |
| `_finish`(최종 결과, 캐시 적중, 확인된 사실 폴백) | 있음 | `_slot_refs` |
| `_answer`→`_write_part`/`_finish` 누적 답(`--fast-answer`) | 있음 | 이전: 필터만 → 수정: `_slot_refs` |
| `_write_progress_record`(진행 `factrefs`) | 있음 | `_slot_refs` |
| `_write_calls`(게임 API 호출 요청), 수집 채널 | 없음 | 해당 없음 |

- 원인: ask 질의에서 게임이 읽는 것은 `_on_lines` 가 먼저 쓴 최종 ok 레코드다. 최종 결과의 줄이 같으면 `_finish` 는 슬롯을 다시 쓰지 않는다. 그런데 이 경로가 `_addon_fields` 를 거치지 않아 `lk/ds/dx/st/alt` 가 없었다.
- 이전 시험이 놓친 이유: `test_addon_fields` 와 첫 종단 시험은 `_finish` 경로(on_lines 를 쓰지 않는 가짜 러너)나 `_finalize` 결과를 직접 봤다.
- 수정: 슬롯 refs 를 만드는 한 지점 `_slot_refs`(게임용 필터 + `_addon_fields`)를 모든 경로가 부른다.
- 종단 시험 `e2e_source_line.py` 는 이제 Q 프레임 → 러너 도구 결과 이벤트(실제 `local_mcp` 본문) → `on_lines` → 슬롯 `Data.lua` 를 lupa 로 읽어 애드온 모의에 넣는다.
  - 결과: 7/7
  - 수정 전 서비스 코드: 3/7(인게임과 같은 툴팁·메타 누락)
  - `--mutate finish`(on_lines 없는 경로): 7/7
  - `--mutate svc`·`addon`: 3/7
- 진단: 환경 변수 `WASK_REFS_LOG=1` 로 서비스를 띄우면 슬롯에 싣기 직전 refs 요약(필드 유무와 길이)이 로그에 한 줄씩 남는다.

### 4.1 시험 수

| 시험 | 기준 | 브랜치 |
|---|---|---|
| 애드온 모의 시험 `run_tests.py` | main `dceb60c` 3069/3069 | 3077/3077 |
| `test_addon_fields`(새) | 없음 | 15 OK |
| `e2e_source_line.py`(새, 실제 DB) | 없음 | 7/7 |
| `test_service` / `test_collect` / `test_refs` / `test_npc_kind` / `test_progress_svc` | OK | OK |
| `test_local` / `test_local_first` / `test_autolink` / `test_autolink2` / `test_chain_ids` | OK | OK |
| `test_npc_names` / `test_addon_licenses` | OK | OK |
| `test_publish_pages` + `test_site_sync`(85건) / `test_css_package` | OK | OK |
| `tools/wowf_db` 발견 실행 | 314 OK(skip 2) | 314 OK(skip 2) |
| `gen_addon_licenses.py --check` / `build_site.py --check` | | OK / OK |
| 접두 캐시 파일(`claude_runner.py`, `local_mcp.py`, `categories.py`) diff | | 0줄 |

### 4.2 기준/새 파이프라인 대조 (`dev/WowfAsk/tests/compare_nodata.py`)

입력은 실제 DB id 로 만든 모델 모양 refs 12개다. 비교 항목 38개, 대조는 koKR 만 본다.

| 결과 | 수 | 항목 |
|---|---|---|
| 같음 | 25 | 본문, 말풍선 메타(자료 줄 포함), 툴팁, 클릭, 택일 상태, NAMES |
| 새 쪽에만 자료 줄 | 9 | `tip:g6`, `tip:g89`, `tip:g219`, `tip:g2870`, `tip:q324`, `tip:q960`, `tip:i2589`, `tip:i813`, `tip:i2460`. 기준 애드온은 서비스가 준 `ko`·좌표에 출처를 보이지 않았다 |
| 웨이포인트 정밀도만 다름 | 4 | `click:g240`, `click:q7`, `click:q526`, `click:q994`. 예: `0.4211` → `0.421` |
| 그 밖의 차이 | 0 | |

- 자료 줄이 새 쪽에만 있는 차이(`source_line_added`)는 통과한다. 기준에 있던 자료 줄이 없어지거나 문구가 다른 차이는 실패다(`KNOWN_SOURCE_DIFF` 는 비어 있다).

### 4.3 변이 시험

| 변이 | 결과 |
|---|---|
| 대조 시험 `--mutate src`(ds/dx 제거) | 8개 항목 다름(`meta`, 툴팁 7개), 종료 코드 1 |
| `--mutate lk` / `st` / `alt` / `coords` | 11 / 6 / 4 / 7개 항목 다름, 모두 종료 코드 1 |
| 애드온 `A.NoteSource` 무동작 | `localdb` 자료 줄 검사 2건 실패 |
| 서비스 `source_label` 이 None | `test_addon_fields` 3건 실패 + 오류 1 |
| 애드온 `CopyRefs` 가 `lk` / `st` 를 버림, `QuestAlts` 가 표를 무시 | 각각 7건 / 2건+예외 / 6건+예외 실패 |
| 서비스 호출 지점 3곳(새 답 refs, 누적 답 refs, 진행 `factrefs`)을 하나씩 지움 | 각각 해당 시험 1건 실패 |

### 4.4 응답 크기 (슬롯 `Data.lua`, `slots.render_data`)

실제 DB 에서 무작위로 고른 id(시드 7)로 만든 합성 레코드다. 줄 12개를 담는다. 기준은 `_apply_local` 와 게임용 필터까지 거친 레코드다.

| 레코드 | 기준 평균 | 새 평균 | 증가 | 새 최대 | refs 가 잘린 레코드 |
|---|---|---|---|---|---|
| refs 16(퀘스트 6, NPC 6, 아이템 4), 200건 | 3,372B | 4,518B | +1,147B(34.0%) | 5,065B | 0 |
| refs 16(퀘스트 12, NPC 4), 200건 | 3,261B | 5,098B | +1,837B(56.3%) | 5,760B | 0 |
| refs 8(택일 포함), 200건 | 2,605B | 3,497B | +892B(34.2%) | 4,049B | 0 |
| 누적 답 3개 × refs 16(퀘스트 12), 100건 | 10,812B | 18,168B | +7,356B(68.0%) | 19,433B | 0 |

- 상한은 24,576B(`slots.py` `DATA_MAX_BYTES`)다.
- koKR 에서 `st` 에 `lk` 가 있으면 영어 `n` 은 싣지 않는다.
- 보강 시간: refs 16개당 평균 10.7ms.
- 누적 답 최대 19,433B 는 상한의 79% 다. 답이 더 길고 refs 가 많으면 `fit_record` 가 앞선 답의 refs 를 더 일찍 자를 수 있다.

## 5. 동작 차이

1. 웨이포인트 좌표는 소수 첫째 자리다. refs 의 `coord()` 가 0.1 단위로 자른다.
2. 지도만 있는 NPC ref(wowdb 가 `map` 만 준 경우)는 슬롯에 로컬 좌표 묶음이 실린다. 화면은 기준과 같다.
3. refs 밖의 id 이름은 이번 세션에 refs 로 받은 `lk`(와 `ds`)만 쓴다. 택일 상대 이름은 `alt` 에 함께 온다.
4. 이 브랜치 이전에 저장된 대화 기록의 refs 에는 `lk/st/alt/ds/dx` 가 없다. 그 말풍선은 영어 이름, 시작 NPC 없음, 택일 없음, 자료 줄 없음으로 보인다(사용자 수용).
5. 접속 때 데이터 적재가 없다(`docs/14` 5절의 lupa 측정 약 290ms 를 게임에서 쓰지 않는다. 게임 안 효과는 `[미검증]`).
6. 개발 전용 `/wask npc probe` 를 id 없이 부르면 후보가 비어 있다(U7).
7. 서비스가 준 `ko`·좌표가 로컬 DB 값과 같으면 자료 줄이 붙는다. 기준 애드온은 이 경우 자료 줄을 보이지 않았다(4.2 `source_line_added` 9건).

## 6. 문서·설치 정리

- 설치:
  - `install.ps1` 은 `WowfAsk` 와 슬롯 256개를 연결한다.
  - `uninstall.ps1` 은 `WowfAskData` 연결이 남아 있으면 그것도 지운다.
  - `tools/site/install_steps.json` 과 생성된 `site/` 는 연결 257개로 적는다.
- 라이선스 탭: `dev/WowfAskData/Licenses/` 의 전문(와스크 자체 GPL-3.0 포함)은 "전문 위치(저장소 경로, 게임 폴더에는 없음)" 로 보인다(`gen_addon_licenses.py` `split_files`).
- 정리한 문서 목록과 그대로 둔 적중은 이 브랜치의 작업 보고에 있다.

## 7. 사용자 인게임 점검 절차

자리표시: `<게임 폴더>` = 와우 포에버 클라이언트 폴더(`_forever_`), `<repo>` = 평소 쓰는 저장소, `<wt>` = 이 브랜치의 워크트리.

**준비 (게임 종료 상태, PowerShell)**

1. 기존 서비스(:8777)를 끈다. 서비스 코드나 애드온 Lua 가 바뀌면 서비스를 다시 띄우고 게임에서 `/reload` 한다.
2. 현재 연결 대상을 기록한다.
   ```powershell
   (Get-Item "<게임 폴더>\Interface\AddOns\WowfAsk").Target
   ```
3. `WowfAsk` 연결을 이 워크트리로 바꾼다.
   ```powershell
   cmd /c rmdir "<게임 폴더>\Interface\AddOns\WowfAsk"
   New-Item -ItemType Junction -Path "<게임 폴더>\Interface\AddOns\WowfAsk" -Target "<wt>\dev\WowfAsk"
   ```
4. `WowfAskData` 연결이 있으면 지운다(사용자가 한다).
   ```powershell
   cmd /c rmdir "<게임 폴더>\Interface\AddOns\WowfAskData"
   ```
   - 슬롯 연결 256개는 그대로 둔다.
5. 이 워크트리에서 서비스를 띄운다. 기존 로컬 DB 와 슬롯 폴더를 쓴다.
   ```powershell
   cd <wt>
   python -X utf8 tools/wowf_ask/service.py --repo <repo> --slots-root <repo>\dev\WowfAskSlots
   ```

**점검 (사용자가 직접 입력)**

6. NPC 이름과 위치: "골드샤이어 여관주인 어디 있어?"를 묻는다.
   - 정상: NPC 버튼이 한국어 이름이고, 마우스를 올리면 `엘윈 숲 x, y` 줄이 보이며, 클릭하면 웨이포인트가 찍힌다.
   - 이상: 영어 이름이 남거나 "위치 정보가 없습니다" 가 나온다.
7. 시작 NPC: 로그에 없는 퀘스트를 묻는다(예: "코볼트 소탕 어디서 받아?").
   - 정상: 퀘스트 버튼 툴팁에 `(진행 중 아님)`, `시작: 치안대장 맥브라이드 (엘윈 숲 48.9, 41.6)` 가 보이고, 클릭하면 그 위치로 웨이포인트가 찍힌다.
8. 자료 줄:
   - 정상: "코볼트 소탕은?" 답의 말풍선 메타 아래에 `자료: QuestieDB@e185058` 가 보인다.
   - 정상: 그 답의 치안대장 맥브라이드 버튼 툴팁 끝(`클릭하면 지도에 표시합니다` 아래)에 `자료: QuestieDB@e185058` 가 보인다. 코볼트 소탕 버튼 툴팁 끝에도 보인다.
   - 정상: 라이트포지 주괴 답의 티란데 위스퍼윈드 툴팁 끝에 같은 줄이 보인다.
   - forever-db·wago 이름이면 그 표기가 함께 보인다. 게임이 준 이름과 wowdb 좌표만 쓴 항목에는 자료 줄이 없다.
9. 아이템 이름: "리넨 옷감 어디서 구해?"를 묻는다.
   - 정상: 한국어 이름이 보인다. 접속 직후 잠깐 영어였다가 몇 초 안에 바뀌는 것은 클라이언트 캐시 때문이다.
10. 택일 퀘스트(해당 퀘스트가 있을 때만): 같은 목표의 택일 쌍(예: 324/526) 중 하나를 로그에 둔 채 다른 쪽을 묻는다.
    - 정상: 노란 `!` 아이콘과 `진행 중: … (같은 목표의 택일 퀘스트)` 줄이 보인다.
11. `/reload`(UI 만 다시 읽음, 클라이언트 캐시 유지): 대화 기록의 같은 말풍선이 6~10과 같은 이름, 툴팁, 자료 줄, 클릭으로 동작해야 한다.
12. 게임 재시작(캐시까지 비움): 6·9를 다시 묻는다. Lua 오류 창이 없고, `<게임 폴더>\Errors` 에 새 기록이 없어야 한다.

**원복 (게임 종료 상태)**

13. 이 워크트리의 서비스를 끈다.
14. `WowfAsk` 연결을 2단계에서 기록한 대상으로 되돌린다.
    ```powershell
    cmd /c rmdir "<게임 폴더>\Interface\AddOns\WowfAsk"
    New-Item -ItemType Junction -Path "<게임 폴더>\Interface\AddOns\WowfAsk" -Target "<기록한 대상>"
    ```
15. 평소처럼 `<repo>` 에서 서비스를 띄운다.
    - 이 브랜치가 병합되기 전의 `<repo>` 애드온은 `WowfAskData` 가 없으면 로컬 표 없이 동작한다.
    - 필요하면 `<repo>\tools\wowf_ask\install.ps1` 로 연결을 다시 만든다.

## 8. 미검증

- id 로 NPC 위치, 시작 NPC, 택일 관계를 주는 게임 API.
- 게임 안 실제 표시와 지연 체감, 접속 때 적재가 없어진 효과.
- refs 밖 id 이름 손실의 실제 빈도.
- 실제 답 분포에서의 응답 크기. 4.4 는 합성 표본이다.
- 개발 전용 애드온의 NPC 이름 수집 후보 원천(U7).
