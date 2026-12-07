# wiki: 백엔드 에이전트가 읽는 LLM 위키

## 이 위키의 존재 이유

핵심 목적은 **정합성 보강**이다. 로컬 DB, QuestieDB, 갓존슨, wago 같은 기반 데이터는 클래식 기반이라 포에버 실제와 다른 부분이 있다(퀘스트 목표문, NPC, 지역·지명, 보상, 진행 조건 등). 위키는 그 차이를 계속 비교해 채우고, 찾은 차이를 항목(`forever` 블록)으로 남긴다. 항목은 로컬 DB `forever_notes` 로 옮겨져, 해당 퀘스트나 NPC 가 질의에 나오면 `wowlocal` 도구 응답의 `forever_note` 로 자동 전달된다. 모델이 위키를 우연히 검색해 주길 기대하지 않는다.

위키의 다른 용도와 구분한다.

| 용도 | 형식 | 목적 |
|---|---|---|
| 정합성 보강(핵심) | `guides/forever-differences.md` 등의 `forever` 블록과 "비교 현황" 표 | 기반 데이터와 포에버의 차이, 포에버에서만 알려진 진행 팁을 도구 응답에 전달 |
| 공략·연퀘 | `chain` 블록 | 포에버 신규 연퀘의 단계와 진행 대조(`local_chain`) |
| 한국어 은어 | `korean-slang*.md` 와 `aliases/` | 속칭을 정식 이름과 로컬 DB 참조로 연결 |

비교 현황(찾은 차이와 아직 비교하지 못한 영역)은 `guides/forever-differences.md` 에 있다. 지속 작업 정의는 `docs/13-backlog.md` 의 "클래식 대 포에버 정합성 비교·보강", 구조는 `docs/14-local-db.md` 35절이다.

이 폴더의 Markdown 페이지는 백엔드 에이전트가 MCP `wowwiki`(`tools/wowf_ask/wask/wiki_mcp.py`)로 검색해 읽는다. 같은 페이지의 `chain` 블록은 `tools/wowf_db/curated.py`가 로컬 DB(`chains`, `chain_steps`)로 옮기고, `wowlocal`의 `local_chain`이 플레이어 진행 상태와 대조한다. `forever` 블록(포에버 차이 항목)은 같은 단계에서 `forever_notes` 로 옮겨져 `wowlocal` 도구 응답에 자동으로 붙는다(아래 포에버 차이 항목 작성법). 이 폴더는 커밋 대상이다.

자동 도출 시리즈와의 관계: `chain` 블록 없이도 `wowlocal`의 `local_quest_series` 가 모든 퀘스트의 연퀘(시리즈)를 로컬 DB 선행·후속 관계에서 자동으로 만든다(`docs/14-local-db.md` 36절). 같은 퀘스트를 `chain` 블록이 덮으면 위키 단계(사람이 정한 순서와 유의점)가 우선이고 응답에 `curated`, `order_source: wiki(curated)` 로 출처가 보인다. 그래서 `chain` 블록은 모든 연퀘를 옮겨 적는 곳이 아니라, 자동 도출 순서가 포에버와 다르거나 DB 에 없는 유의점(선택 단계, 진영별 분기, 놓치기 쉬운 시작 조건)이 있는 연퀘만 쓴다.

## 폴더

| 경로 | 내용 |
|---|---|
| `README.md` | 이 규칙 문서(색인 대상 아님) |
| `_plan.md` | 이후 확장 자리(색인 대상 아님). 설계는 `docs/15-wiki-rag-plan.md` |
| `guides/<slug>.md` | 공략 페이지. 파일 이름 = `slug` |

`_`로 시작하는 파일과 frontmatter가 없는 파일은 검색하지 않는다.

## 페이지 형식

맨 앞에 `---`로 감싼 frontmatter를 둔다. 값은 한 줄 스칼라이거나 JSON 흐름 표기(`[...]`, `{...}`)다. 목록은 `  - <값>` 줄로 쓴다(YAML의 부분집합이라 YAML 도구로도 읽힌다).

```
---
title: 페이지 제목
slug: 파일 이름과 같다(영소문자, 숫자, -)
kind: guide
factions: [Alliance, Horde]        # 해당 진영. 둘 다면 둘 다 적는다
tags: [검색어, ...]
sources:
  - {"url": "...", "title": "...", "date": "YYYY-MM-DD", "accessed": "YYYY-MM-DD"}
status: verified | community | conflict | unverified   # 페이지에서 가장 낮은 등급
updated: YYYY-MM-DD
game_build: 1.60.1.71139
chain: <chain id>                   # chain 블록이 있는 페이지만
---
```

본문 순서: 요약 → 진행 순서 표 → 단계별 상세 → 주의사항/분기 → 자주 묻는 질문 → 충돌/미확인 목록 → 출처. 한 페이지가 다 담을 필요는 없고 큰 주제는 개요, 진영별 순서, FAQ 페이지로 나눈다.

- 분량: `chain` 블록을 뺀 본문이 UTF-8 12KB 이하. `wiki_read`는 `chain` 블록을 생략하고 돌려준다(진행 계산은 `local_chain`).
- 진행 순서 표: `| 순서 | 퀘스트 | ID | 지역 | 좌표 | 등급 |`. 순서, ID, 지역, 좌표, 등급은 `chain` 블록과 같아야 한다(`curated.py check`와 테스트가 검사).
- `chain` 블록: 본문 끝에 ` ```chain ` 펜스 JSON 하나. `{chain, name_ko, name_en?, faction, summary?, steps:[...]}`. step 필드는 `ordinal, quest_id|null, name_ko|null, name_en|null, giver{kind: npc|object|item|none, id, name}, location{zone, map_id, x, y}, objective, requires, rewards, notes, status, source_idx, segment(faction|common)?, branches{kind: optional|choice|parallel, group?, note?}?, repeatable?, alt_locations?`. `name_ko`와 `name_en` 중 하나는 있어야 한다. 한국어 이름을 모르면 지어내지 않고 `null`로 둔다.
- `source_idx`는 frontmatter `sources` 목록의 0부터 센 위치다.

## 용어

- 퀘스트가 이어지는 묶음은 본문에서 "연퀘"라고 쓴다. "연작", "체인퀘스트"는 쓰지 않는다.
- 검색을 위해 제목, 태그, 별칭에는 "퀘스트 체인"을 남기고 "연퀘"를 함께 적는다. 본문에서는 처음 한 번만 필요할 때 "연퀘(퀘스트 체인)"으로 병기한다.
- 코드 식별자(`chain` 블록, `chain` id, `local_chain`)는 이름을 바꾸지 않는다.

## 신뢰 등급

| 등급 | 뜻 |
|---|---|
| `verified` | wowdb, 로컬 DB, 게임 데이터 중 하나로 확인한 사실 |
| `community` | 공략 글이나 커뮤니티 위키에만 있는 사실 |
| `conflict` | 자료끼리 값이 다름. 양쪽 값을 모두 적는다 |
| `unverified` | 추정이거나 아직 확인하지 못함 |

단계의 `status`는 위치와 할 일(공략 내용)의 등급이다. 퀘스트 ID를 어디서 확인했는지는 `notes`에 적는다. 에이전트는 `community`/`conflict` 단계를 안내할 때 `공략 글 기준(포에버 확인 필요)`을 한 줄로 밝힌다.

## 출처와 저작권

- 커뮤니티 공략 글의 문장을 옮기지 않는다. 퀘스트 이름, 순서, 위치, 좌표, 조건, 보상, 주의사항 같은 사실만 자기 표현으로 정리한다. 꼭 필요한 인용은 한 항목에 한 문장 이하.
- 모든 페이지에 출처 URL, 제목, 게시일(알면), 접근일을 적는다. 개인이 쓴 공개 글(블로그, 게시판, 커뮤니티)은 작성자 닉네임, 글 제목, URL 을 쓰지 않는다(frontmatter 의 `author` 키도 금지). 그런 글이 근거면 `sources` 항목을 `{"url": "local:third-party-public-guide-<구분 글자>", "title": "제3자 공개 <종류> 글 1편(식별 정보 생략)", "accessed": "<날짜>"}` 로 쓰고(날짜 키 없음. 종류는 공략, 후기, 질문, 용어 모음, 버그 보고 등. 제목에는 플랫폼 이름, 글 주제나 부제, 연재 번호를 쓰지 않고, 괄호 안에는 신뢰도에 관한 사실(작성자가 밝힌 생성형 AI 목록, 목록 제목만 봄, 보고한 플레이어 수)만 `식별 정보 생략` 앞에 덧붙인다), 본문 출처 절에도 같은 표기만 쓴다. 단계의 `source_idx` 가 글을 가리키므로 항목을 지우지 말고 같은 자리에서 바꾼다. 저장소 해시 목록(`tools/wowf_db/forbidden_sources.json`)의 값이 위키·문서·코드에 나타나면 시험(`test_forbidden`)이 실패한다. 본문과 연퀘 단계 메모(`notes`)에서도 그런 글을 플랫폼 이름이나 연재 번호로 가리키지 않고 "공개 공략 글", "공개 후기 글" 같은 중립 표현이나 출처 번호로 쓴다. 데이터 팩의 `chains.sources_json` 에는 `author` 가 들어가지 않는다(`docs/14` 44절).
- 라이선스 문구: 이 위키의 정리 문장은 이 저장소의 것이고, 게임 이름과 데이터의 권리는 Blizzard Entertainment에 있다. 원 공략 글의 권리는 각 작성자에게 있으며 여기에는 사실 요약만 있다. 개인 사용 목적.

## 포에버 차이 항목 작성법

기반 데이터(QuestieDB 기본, 갓존슨, 클래식 자료)와 포에버 실제가 다르거나, 목표문과 데이터가 어긋나거나, 포에버에서만 알려진 진행 팁이 있으면 `guides/forever-differences.md` 에 항목을 추가한다. 항목이 많아지면 주제별 페이지로 나눠도 된다(페이지마다 frontmatter 규칙 동일, 항목 `id` 는 위키 전체에서 고유).

1. 페이지 본문에 항목 표와 상세 절을 쓴다. 상세 절은 `기반 데이터가 말하는 것`, `확인된 것`, `확인하지 못한 것`을 나눈다. 사실마다 `[관찰]`(이 PC의 로컬 DB, 원천 파일, 게임에서 확인) 또는 `[미검증]`(추정, 사용자 보고, 외부 확인 필요), 일반론은 `[일반론]`으로 표시한다.
2. 본문 끝에 ` ```forever ` 펜스 JSON 목록을 둔다. 항목: `{"id": "quest-396-turn-in", "refs": [{"kind": "quest", "id": 396}, {"kind": "npc", "id": 1749}], "text": "...", "status": "verified", "source_idx": [1, 2]}`.
   - `id`: 영소문자, 숫자, `-` 64자 이하. 위키 전체에서 고유.
   - `refs`: 이 메모가 붙을 퀘스트·NPC(`kind` 는 `quest` 또는 `npc`, 1~12개). 그 퀘스트나 NPC 가 도구 응답에 나올 때 메모가 붙는다. 퀘스트 id 와 그 퀘스트의 시작·완료 NPC id 를 함께 적으면 어느 쪽을 물어도 붙는다.
   - `text`: 300자 이하. 응답에 그대로 실린다. 기반 데이터와 무엇이 다른지, 어떻게 안내할지를 사실만 적고, 확인 안 된 부분은 확인 안 됐다고 적는다.
   - `status`: 아래 등급 기준. `source_idx`: frontmatter `sources` 의 0부터 센 위치 목록(1~6개).
3. 출처에 사용자 관찰을 넣으면 `{"url": "local:user-observation-<날짜>", "title": "사용자 인게임 관찰 ...", "accessed": "<날짜>"}` 로 쓴다. 계정 ID, 캐릭터명, 채팅 내용은 적지 않는다. 클래식 기준 자료(인벤 등)는 "클래식 기준 자료"라고 title 에 밝히고 접근한 날짜를 쓴다. 문장은 옮기지 않고 사실만 자기 표현으로 정리한다.
4. 검사와 적용: `python -X utf8 tools/wowf_db/forever_notes.py check`(형식, 길이, 등급, 중복 id), `python -X utf8 tools/wowf_db/build.py build --curated`(chain 블록과 함께 로컬 DB 에 다시 적용. 다시 빌드하지 않는다). 오류가 있는 페이지는 통째로 건너뛴다. 서비스 재시작이 필요한지는 확인하지 않았다 `[미검증]`(도구 서버는 표를 프로세스당 한 번 읽어 캐시한다).
5. 응답에서 확인: `local_quest(id)`, `local_npc(id)` 응답 맨 끝에 `forever_note_use`, `forever_note` 가 붙는지 본다. 한 응답에는 최대 3항목이다. 기반 데이터의 값(목표문, 이름)은 고치지 않는다. 값 자체를 교정해야 하면 사용자 승인과 감사 표가 있는 `override_policy.json` 경로를 쓴다(`docs/14` 19절).

### 등급 기준(포에버 차이 항목)

| 등급 | 쓰는 경우 |
|---|---|
| `verified` | 로컬 DB, 원천 파일(forever-db, QuestieDB), 게임 데이터 중 하나로 이 PC에서 확인한 사실 |
| `community` | 공략 글이나 커뮤니티에만 있고 원천 확인은 못 한 사실 |
| `conflict` | 자료끼리 값이 다름. 양쪽 값을 `text` 에 적는다 |
| `unverified` | 사용자 인게임 관찰 한 건, 추정. 원인이나 규칙으로 단정하지 않고 한 건의 관찰이라고 적는다 |

wowf.io(비공식 팬 사이트)를 출처로 쓸 때: 운영자 해석이 섞일 수 있어 단일 팬 사이트 기준은 `community` 로 시작한다. 그 사이트가 게임 클라이언트 원문에서 옮긴 필드(이름, 수치)가 로컬 DB 나 forever-db 와 일치하면 그 필드는 `verified` 로 올릴 수 있다. 다른 웹 자료와 값이 다르면 `conflict` 로 두 값을 함께 적는다. 이용 조건과 조회 방식은 `NOTICE.md` 의 wowf.io 절을 따른다(출처 URL 표기, 사실만 인용, 대량 수집 금지).

사용자 관찰은 원천 확인이 붙기 전까지 `unverified` 다. 같은 관찰이 원천으로 확인되면 항목을 고쳐 등급을 올리고 확인한 원천을 `sources` 에 더한다.

## 개인 정보

캐릭터 이름, 계정, GUID, 채팅, 플레이어별 진행 기록은 어떤 페이지에도 넣지 않는다. 플레이어 데이터를 위키처럼 쌓는 기능은 `data/ask/wiki_user/<pid>/`(gitignore)에 따로 둘 예정이다(`_plan.md`).
