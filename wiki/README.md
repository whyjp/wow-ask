# wiki: 백엔드 에이전트가 읽는 LLM 위키

이 폴더의 Markdown 페이지는 백엔드 에이전트가 MCP `wowwiki`(`tools/wowf_ask/wiki_mcp.py`)로 검색해 읽는다. 같은 페이지의 `chain` 블록은 `tools/wowf_db/curated.py`가 로컬 DB(`chains`, `chain_steps`)로 옮기고, `wowlocal`의 `local_chain`이 플레이어 진행 상태와 대조한다. 이 폴더는 커밋 대상이다.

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
  - {"url": "...", "title": "...", "author": "...", "date": "YYYY-MM-DD", "accessed": "YYYY-MM-DD"}
status: verified | community | conflict | unverified   # 페이지에서 가장 낮은 등급
updated: YYYY-MM-DD
game_build: 1.60.1.71139
chain: <체인 id>                    # chain 블록이 있는 페이지만
---
```

본문 순서: 요약 → 진행 순서 표 → 단계별 상세 → 주의사항/분기 → 자주 묻는 질문 → 충돌/미확인 목록 → 출처. 한 페이지가 다 담을 필요는 없고 큰 주제는 개요, 진영별 순서, FAQ 페이지로 나눈다.

- 분량: `chain` 블록을 뺀 본문이 UTF-8 12KB 이하. `wiki_read`는 `chain` 블록을 생략하고 돌려준다(진행 계산은 `local_chain`).
- 진행 순서 표: `| 순서 | 퀘스트 | ID | 지역 | 좌표 | 등급 |`. 순서, ID, 지역, 좌표, 등급은 `chain` 블록과 같아야 한다(`curated.py check`와 테스트가 검사).
- `chain` 블록: 본문 끝에 ` ```chain ` 펜스 JSON 하나. `{chain, name_ko, name_en?, faction, summary?, steps:[...]}`. step 필드는 `ordinal, quest_id|null, name_ko|null, name_en|null, giver{kind: npc|object|item|none, id, name}, location{zone, map_id, x, y}, objective, requires, rewards, notes, status, source_idx, segment(faction|common)?, branches{kind: optional|choice|parallel, group?, note?}?, repeatable?, alt_locations?`. `name_ko`와 `name_en` 중 하나는 있어야 한다. 한국어 이름을 모르면 지어내지 않고 `null`로 둔다.
- `source_idx`는 frontmatter `sources` 목록의 0부터 센 위치다.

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
- 모든 페이지에 출처 URL, 제목, 작성자와 게시일(알면), 접근일을 적는다.
- 라이선스 문구: 이 위키의 정리 문장은 이 저장소의 것이고, 게임 이름과 데이터의 권리는 Blizzard Entertainment에 있다. 원 공략 글의 권리는 각 작성자에게 있으며 여기에는 사실 요약만 있다. 개인 사용 목적.

## 개인 정보

캐릭터 이름, 계정, GUID, 채팅, 플레이어별 진행 기록은 어떤 페이지에도 넣지 않는다. 플레이어 데이터를 위키처럼 쌓는 기능은 `data/ask/wiki_user/<pid>/`(gitignore)에 따로 둘 예정이다(`_plan.md`).
