# 15. LLM 위키와 RAG 확장 계획 (설계 메모, 미구현)

현재 구현: 커밋 대상 위키 `wiki/`(규칙 `wiki/README.md`) + 읽기 전용 MCP `wowwiki`(`tools/wowf_ask/wask/wiki_mcp.py`, 검색 모듈 `wiki.py`) + 위키 chain 블록 → 로컬 DB `chains/chain_steps` → `wowlocal local_chain`(진행 대조, docs/14 13절) + 위키 forever 블록 → 로컬 DB `forever_notes` → 도구 응답 `forever_note`(포에버와 기반 데이터가 다른 곳의 메모, docs/14 35절). 위키 체인과 별도로 `wowlocal local_quest_series` 는 모든 퀘스트의 연퀘(시리즈)를 로컬 DB 선행·후속 관계에서 자동 도출한다(docs/14 36절). 둘의 관계: 위키 체인은 사람이 큐레이션한 단계 순서와 유의점이라 같은 퀘스트를 덮으면 우선하고(`curated`, `order_source: wiki(curated)`), 자동 도출 시리즈는 위키 체인이 없는 모든 연퀘의 기본이다. 위키 체인을 새로 쓸 후보는 자동 도출 시리즈 중 단계 순서·유의점이 DB 와 다르거나 포에버에서 바뀐 것이다. 위키의 핵심 목적은 기반 데이터(클래식 기반)와 포에버의 차이를 계속 비교해 채우는 정합성 보강이다(`wiki/README.md`, 지속 작업은 `docs/13-backlog.md`). 이 문서는 다음 단계인 **백엔드 에이전트 + 사용자 데이터 누적 LLM 위키 RAG**의 인터페이스 자리만 적는다.

## 1. 교체 지점
| 지점 | 지금 | 이후 |
|---|---|---|
| 검색기 | `wiki.Retriever` 인터페이스: `index(chunks)`, `search(query, filters, limit) -> [{chunk, score}]`. 구현 `Bm25Retriever`(헤딩 단위 청크, 영숫자 단어 + 한글 2-gram, 제목/태그 가산) | `EmbeddingRetriever`(같은 메서드), 하이브리드(BM25 + 임베딩 점수 합) |
| 저장소 | `WikiStore(root, retriever)`: 시작 시 색인, 파일 mtime/크기 변경 시 재색인 | 여러 루트(공용 `wiki/`, 사용자 `data/ask/wiki_user/<pid>/`)를 합치는 `MultiStore` |
| 결과 스키마 | `source_kind: "wiki"`, `page, path, title, heading, score, excerpt(≤400자), status, sources(수), factions` | `source_kind`에 `user_notes`, `history_digest` 추가. 같은 필드 유지 |

## 2. 사용자 데이터 위키 (개인 정보, 커밋 금지)
- 위치: `data/ask/wiki_user/<pid>/*.md`(`.gitignore`에 명시, `data/ask/`도 이미 제외). 같은 frontmatter 형식에 `source_kind: user_notes`, `status: unverified`가 기본.
- 후보 입력:
  - 에이전트 `remember` 노트(state_mcp, 현재 프로필 `notes`)
  - 질의 이력(`history.jsonl`, `--keep-history`일 때만)에서 주제만 뽑은 요약. 질문 원문, 캐릭터명, 채팅은 넣지 않는다.
  - 체인 진행 스냅숏(어떤 체인을 어디까지 했는지, `local_chain` 결과 요약)
- 쓰기는 백엔드 에이전트(별도 프로세스)만 한다. `wowwiki`는 계속 읽기 전용이고, 질의 에이전트에는 쓰기 도구를 주지 않는다.
- 동의: 기능을 켜는 서비스 인자(예: `--user-wiki`)가 있을 때만 쓴다. 기본은 끔.
- 삭제: `wask serve --forget <pid>|all`이 프로필과 함께 `wiki_user/<pid>/`와 그 임베딩도 지운다.

## 3. 임베딩 저장소 (선택)
- `data/ask/wiki_index/`(gitignore): 청크 id(`path#heading`), 본문 해시, 벡터, 모델 이름. 본문 해시가 바뀐 청크만 다시 계산한다.
- 외부 임베딩 API를 쓰면 공용 위키만 보낸다. 사용자 위키는 로컬 모델이 있을 때만 색인한다(외부 전송 금지).

## 4. 출처와 신뢰 등급
- 모든 청크는 페이지 frontmatter의 `status`와 `sources`를 물려받는다. 사용자 위키는 `unverified`로 시작한다.
- 공용 위키에 사실을 올리는 경로: 사용자 위키 → 사람이 검토 → `wiki/guides/`(출처와 등급 표기).
- 에이전트 응답 규칙(현재 러너 프롬프트와 같음): `community`/`conflict`면 `공략 글 기준(포에버 확인 필요)` 한 줄과 출처.
- 탈것 비용 출처: 아이템 구매가는 wago `ItemSparse.BuyPrice`(로컬 DB), 타기 교관 훈련비는 로컬 원천이 없어 위키 `guides/forever-mount-costs.md` 의 `forever` 메모(Wowhead 가이드, wowf.io)로 전달한다(`docs/results/mount-cost-audit.md`). wowf.io 는 비공식 팬 사이트라 `community` 로 시작한다(`wiki/README.md`).

## 5. 남은 결정
- 사용자 위키를 질의 에이전트에 붙일 때 진영/캐릭터 필터(같은 pid 안에서만).
- 임베딩 모델 선택과 비용.
- 위키 페이지 자동 생성(인기 질문 상위) 후보의 검토 흐름.
