# 확장 자리 (색인 대상 아님)

설계 메모: [`docs/15-wiki-rag-plan.md`](../docs/15-wiki-rag-plan.md). 아직 구현하지 않은 것:

- `wiki/guides/` 외 분류(예: `zones/`, `classes/`, `faq/`)는 필요할 때 만든다. 검색기는 폴더 구조와 무관하게 frontmatter가 있는 `.md`를 모두 색인한다.
- 사용자 데이터 위키: `data/ask/wiki_user/<pid>/*.md`(gitignore). 같은 frontmatter 형식에 `source_kind: user_notes`.
- 임베딩 검색: `tools/wowf_ask/wask/wiki.py`의 `Retriever` 구현을 바꿔 끼운다.
- 후보 페이지: 인기 질문 상위(질의 이력에서 개인 정보 없이 주제만 뽑음).
