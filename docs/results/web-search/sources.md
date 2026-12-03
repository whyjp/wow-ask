# 웹 검색 조사 출처 (docs/18 부속)

- 접근일: 모두 2026-12-03 (KST).
- 공식 문서는 WebFetch 요약으로 읽었다. 가격과 한도는 계약 전에 원문으로 다시 확인한다.
- 신뢰도
  - 높음: 공식 1차 문서
  - 중간: 당사자 블로그, 언론, 마케팅 문구
  - 낮음: 커뮤니티
- 태그
  - `[관찰]`: 이번에 직접 가져와 본 것(robots.txt, API 응답, CLI 도움말, 도구 스키마)

## 1. Anthropic / Claude Code

| 제목 | URL | 한 줄 요약 | 신뢰도 |
|---|---|---|---|
| Web search tool | https://platform.claude.com/docs/en/agents-and-tools/tool-use/web-search-tool | 버전은 `web_search_20250305`, `_20260209`(dynamic filtering), `_20260318`. `max_uses`, `allowed_domains`/`blocked_domains`(둘 중 하나만), `user_location`. 인용은 항상 켜짐. 검색 1,000회당 $10과 토큰 비용 | 높음 |
| Web fetch tool | https://platform.claude.com/docs/en/agents-and-tools/tool-use/web-fetch-tool | `max_uses`, 도메인 목록, `citations`, `max_content_tokens`. 대화에 나온 URL만 가져온다. PDF 지원. 추가 요금 없음 | 높음 |
| Claude Code tools reference | https://code.claude.com/docs/en/tools-reference | WebSearch는 제목과 URL만 돌려주고 백엔드는 바꿀 수 없다. WebFetch는 별도 모델이 `prompt`에 답하고 15분 캐시를 쓴다. Bedrock은 WebSearch를 지원하지 않는다 | 높음 |
| Configure permissions | https://code.claude.com/docs/en/permissions | `WebFetch(domain:…)` 규칙 문법. `Tool(param:value)` deny 규칙 언급이 있지만 tools-reference와 충돌한다 | 높음 |
| Hooks reference | https://code.claude.com/docs/en/hooks | PreToolUse의 `tool_input`(WebSearch: `query`, `allowed_domains`, `blocked_domains`, `mode`). `permissionDecision: deny`, `updatedInput` | 높음 |
| Settings / CLI reference | https://code.claude.com/docs/en/settings , https://code.claude.com/docs/en/cli-reference | `--settings <file-or-json>`는 command line 계층이라 user/project/local보다 우선한다. `--setting-sources`, `--strict-mcp-config` | 높음 |
| MCP (Claude Code) | https://code.claude.com/docs/en/mcp | `--mcp-config` JSON 형식(stdio/http), `${VAR}` 확장 | 높음 |
| `claude --help` (2.1.334) | 로컬 CLI | `--settings`, `--allowedTools`, `--disallowedTools`, `--mcp-config`, `--strict-mcp-config`, `--max-budget-usd` 확인 `[관찰]` | 높음 |
| WebSearch / WebFetch 도구 스키마 | 이 세션의 도구 정의 | WebSearch: `query`, `mode`(standard/extended), `allowed_domains`, `blocked_domains`, 설명에 "US-only". WebFetch: `url`, `prompt`, `offset`, 15분 캐시 `[관찰]` | 높음 |
| Anthropic multi-agent research system | https://www.anthropic.com/engineering/multi-agent-research-system | 넓은 질의에서 좁은 질의로 가는 병렬 하위 에이전트 검색. 노력 수준을 복잡도에 맞춘다 | 높음(본문 수치는 재확인 안 함) |
| claude-code issue #11392 | https://github.com/anthropics/claude-code/issues/11392 | `--setting-sources ""`와 훅 동작에 관한 엇갈린 보고 | 낮음 |

## 2. Google / Microsoft

| 제목 | URL | 한 줄 요약 | 신뢰도 |
|---|---|---|---|
| Custom Search JSON API overview | https://developers.google.com/custom-search/v1/overview | 신규 고객을 받지 않는다. 2027-01-01 종료. 하루 100건 무료, 이후 1,000건당 $5. 도메인 50개 이하 검색은 Vertex AI Search로 이전하라고 안내 | 높음 |
| CSE list reference | https://developers.google.com/custom-search/v1/reference/rest/v1/cse/list | `lr`, `gl`, `hl`, `dateRestrict`, `siteSearch`/`siteSearchFilter` | 높음 |
| Gemini API Grounding with Google Search | https://aistudio.google.com/docs/google-search | Gemini 3 이상은 검색 쿼리 단위 과금. 유료 기본 한도 하루 1,500건 | 높음 |
| Gemini API pricing | https://aistudio.google.com/docs/pricing | 월 5,000건 무료, 이후 1,000건당 $14 | 높음 |
| Gemini API terms | https://aistudio.google.com/docs/terms | Search Suggestions와 함께 원형 그대로 표시해야 한다. cache, analyze, train 금지. 보관은 최대 2년 | 높음 |
| Vertex AI Grounding with Google Search | https://docs.cloud.google.com/vertex-ai/generative-ai/docs/grounding/grounding-with-google-search | `exclude_domains` 지원. Search Suggestion 표시 의무 | 높음 |
| Web Grounding for Enterprise | https://docs.cloud.google.com/vertex-ai/generative-ai/docs/grounding/web-grounding-enterprise | 큐레이션된 인덱스를 쓰고 고객 데이터를 저장하지 않는다 | 높음 |
| Bing Search API retirement | https://learn.microsoft.com/en-us/lifecycle/announcements/bing-search-api-retirement | 2025-08-11 종료 | 높음 |
| Grounding with Bing Search | https://learn.microsoft.com/en-us/azure/ai-foundry/agents/how-to/tools/bing-grounding | `market`, `freshness`, `count`. 원문 결과를 받을 수 없다 | 높음 |
| Foundry web grounding overview | https://learn.microsoft.com/en-us/azure/foundry/agents/how-to/tools/web-overview | 새로 시작하면 Web Search(Web IQ)를 권장. classic Agents는 2027-03-31 종료 | 높음 |
| Bing APIs pricing | https://www.microsoft.com/en-us/bing/apis | Grounding with Bing은 1,000건당 $14 | 높음 |
| Grounding with Bing legal | https://www.microsoft.com/en-us/bing/apis/grounding-legal | 저장, 캐시, 학습, 재배포 금지. 표시 의무 | 높음 |
| Google Terms of Service | https://policies.google.com/terms | 자동화 수단으로 접근하는 것을 제한 | 높음 |

## 3. 독립 검색 API, 스크레이핑 API, 자체 호스팅

| 제목 | URL | 한 줄 요약 | 신뢰도 |
|---|---|---|---|
| Brave Search API | https://brave.com/search/api/ | 1,000건당 $5, 월 무료 크레딧. 크레딧 금액이 $5와 "최대 $20"으로 서로 다르게 표기됨 | 높음(표기 불일치) |
| Brave API terms | https://api-dashboard.search.brave.com/documentation/resources/terms-of-service | 일시 보관 외 저장, 재배포, AI 학습 금지 | 높음 |
| Brave Search MCP server | https://github.com/brave/brave-search-mcp-server | 공식 MCP(stdio, npx) | 높음 |
| Tavily API credits | https://docs.tavily.com/documentation/api-credits | 월 1,000크레딧 무료. search basic은 1크레딧, advanced는 2크레딧 | 높음 |
| Tavily search reference | https://docs.tavily.com/documentation/api-reference/endpoint/search | `include_domains`(최대 300개), `exclude_domains`, `language`, `country`, `time_range` | 높음 |
| Tavily MCP / terms | https://docs.tavily.com/documentation/mcp , https://www.tavily.com/terms | 원격 MCP 제공. AI 도구 통합 허용. 입력과 출력이 학습에 쓰일 수 있음 | 높음 |
| Exa pricing / search / MCP | https://exa.ai/pricing , https://docs.exa.ai/reference/search , https://docs.exa.ai/reference/exa-mcp | 1,000건당 $4~7, 월 $10 무료. `includeDomains`(최대 1,200개). hosted MCP | 높음 |
| Kagi API pricing / terms | https://kagi.com/api/pricing , https://kagi.com/privacy/api | 1,000건당 $12. 결과를 AI 모델에 넘겨 답하는 용도를 명시적으로 허용. 데이터셋 구축 금지 | 높음 |
| Perplexity Search API | https://docs.perplexity.ai/getting-started/pricing , https://docs.perplexity.ai/api-reference/search-post | 1,000건당 $5. `search_domain_filter`, `search_language_filter`, 기간 필터. 공식 MCP | 높음 |
| You.com search controls | https://you.com/docs/guides/search/request-controls.md , https://you.com/docs/administration/billing.md | 1,000건당 $5. `include_domains`, `boost_domains`, `freshness` | 높음 |
| Linkup pricing | https://www.linkup.so/pricing | 무료 4,000쿼리. `includeDomains`, `fromDate` | 높음 |
| SerpApi / SearchApi / Serper | https://serpapi.com/pricing , https://www.searchapi.io/pricing , https://serper.dev | 구글 SERP 스크레이핑 API의 가격과 "Legal Shield" | 중간 |
| Google v. SerpApi 보도 | https://searchengineland.com/google-loses-key-dmca-claims-against-serpapi-in-scraping-lawsuit-483185 , https://serpapi.com/blog/court-dismisses-googles-amended-complaint-against-serpapi/ | 2026-07 DMCA 청구 기각. 스크레이핑이 적법하다는 판결은 아니다 | 중간 |
| SearXNG search API / limiter | https://docs.searxng.org/dev/search_api.html , https://docs.searxng.org/admin/searx.limiter.html | JSON API(`format=json`). 상류 엔진이 봇으로 분류해 차단할 위험이 있다 | 높음 |

## 4. 기법 문헌

수치는 각 논문 원문을 다시 열어 확인하지 않았다(`[미검증]`). trafilatura 벤치마크만 직접 확인했다.

| 제목 | URL | 한 줄 요약 | 신뢰도 |
|---|---|---|---|
| HyDE (Gao et al. 2022) | https://arxiv.org/abs/2212.10496 | 가상 답 문서를 임베딩해 검색 | 높음 |
| Query2doc (Wang et al. 2023) | https://arxiv.org/abs/2303.07678 | 생성한 유사 문서로 질의 확장 | 높음 |
| RAG-Fusion (Rackauckas 2024) | https://arxiv.org/abs/2402.03367 | 다중 질의 결과를 RRF로 융합 | 중간 |
| Rewrite-Retrieve-Read (Ma et al. 2023) | https://arxiv.org/abs/2305.14283 | 검색용 질의 재작성 | 높음 |
| Reciprocal Rank Fusion (Cormack et al. 2009) | https://plg.uwaterloo.ca/~gvcormac/cormacksigir09-rrf.pdf | `Σ 1/(k+rank)`, k=60 | 높음 |
| RankGPT (Sun et al. 2023) | https://arxiv.org/abs/2304.09542 | LLM listwise 재랭킹 | 높음 |
| FlagEmbedding (bge-reranker-v2-m3) | https://github.com/FlagOpen/FlagEmbedding | 다국어(한국어 포함) cross-encoder | 높음 |
| CRAG (Yan et al. 2024) | https://arxiv.org/abs/2401.15884 | 검색 결과를 Correct/Incorrect/Ambiguous로 판정한 뒤 웹 재검색 | 높음 |
| Self-RAG (Asai et al. 2023) | https://arxiv.org/abs/2310.11511 | 검색 필요, 관련, 지지 여부를 반성 토큰으로 판정 | 높음 |
| Search-R1 (Jin et al. 2025) | https://arxiv.org/abs/2503.09516 | RL로 검색 호출 시점을 학습 | 높음 |
| FLARE (Jiang et al. 2023) | https://arxiv.org/abs/2305.06983 | 불확실한 문장이 재검색을 촉발 | 높음 |
| IRCoT (Trivedi et al. 2022) | https://arxiv.org/abs/2212.10509 | 추론 단계와 검색을 번갈아 수행 | 높음 |
| trafilatura evaluation | https://trafilatura.readthedocs.io/en/latest/evaluation.html | 본문 추출 F1: trafilatura 0.926, readability-lxml 0.853, newspaper4k 0.803 `[관찰]` | 높음(자체 벤치) |
| Jina Reader | https://github.com/jina-ai/reader | URL을 markdown으로 변환. 익명 요청은 강한 rate limit. 자체 호스팅 가능 | 높음 |
| SQLite FTS5 | https://sqlite.org/fts5.html | `bm25()`, `trigram` 토크나이저(한국어 부분 일치) | 높음 |
| kiwipiepy | https://github.com/bab2min/kiwipiepy | 한국어 형태소 분석(pip) | 높음 |

## 5. 사이트 정책

robots.txt는 사이트당 1회 가져왔다 `[관찰]`. warcraft.wiki.gg API는 2회, wowhead 홈은 2회 요청했다.

| 제목 | URL | 한 줄 요약 | 신뢰도 |
|---|---|---|---|
| wowhead robots.txt | https://www.wowhead.com/robots.txt | GPTBot, ClaudeBot 등 AI 학습 봇은 `/` 전체 금지. `*`는 /search, /list 금지 | 높음 `[관찰]` |
| Fanbyte(ZAM) terms (wowhead ToS) | https://corp.fanbyte.com/legal/terms | 브라우저 외의 spider, robot, agent로 접근하거나 내려받는 것을 금지 | 높음 `[관찰]` |
| warcraft.wiki.gg robots.txt | https://warcraft.wiki.gg/robots.txt | `Content-Signal: search=yes, ai-train=no, use=reference`. `/api.php`와 `?action=` 금지. Crawl-delay 1 | 높음 `[관찰]` |
| indie.io terms (wiki.gg) | https://www.indie.io/terms-of-service | 수동 또는 자동 수단(크롤링, 스크레이핑)으로 접근하는 것을 금지 | 높음 `[관찰]` |
| warcraft.wiki.gg MediaWiki API 시험 | https://warcraft.wiki.gg/api.php?action=query&list=search&srsearch=Cozy%20Sleeping%20Bag&format=json | HTTP 200, totalhits 24, 1위 "Cozy Sleeping Bag", 0.44초. 단 robots가 금지한 경로다 | 높음 `[관찰]` |
| inven robots.txt | https://www.inven.co.kr/robots.txt | `/search/` 금지, Wget 전면 금지. 약관 본문은 확인하지 못함 | 높음 `[관찰]` |
| tistory robots.txt (표본) | https://notice.tistory.com/robots.txt | /search, /manage 등 금지. 블로그마다 다를 수 있음 | 중간 `[관찰]` |
| azeroth.wiki robots / terms | https://azeroth.wiki/robots.txt , https://azeroth.wiki/terms | `/api/` 금지(일부 예외). 대량 수집은 금지하고 공개 인터페이스(sitemap, 공개 JSON, MCP)는 허용 | 높음 `[관찰]` |
| icy-veins robots / terms | https://www.icy-veins.com/robots.txt , https://www.icy-veins.com/terms | robots는 허용적. 약관 정적 HTML에서 스크레이핑 조항이 검출되지 않음 | 중간 `[관찰]` |
| reddit robots / Data API terms | https://www.reddit.com/robots.txt , https://redditinc.com/policies/data-api-terms | robots는 `/` 전체 금지. 접근은 Data API(OAuth)로만. AI 학습 금지 | 높음 `[관찰]` |

## 6. 이 저장소 내부 근거

| 제목 | 경로 | 한 줄 요약 |
|---|---|---|
| 러너 | `tools/wowf_ask/claude_runner.py` | `build_cmd`, `DEEP_POLICY_PROMPT`(웹 탐색 정책과 판본 구분) |
| 계약 21절 | `docs/11-mvp-contract.md` | 위치 질문 순서, 웹 탐색 최소 횟수, 판본 규칙 |
| 근거 검증 | `docs/16-grounding.md` | 증거 corpus `src: web`, 웹 본문의 이름과 수치 부분 일치 |
| 위키 규칙 | `wiki/README.md` | 신뢰 등급, 출처 표기, 사실만 자기 표현으로 정리 |
| 데이터 원천 매트릭스 | `docs/results/data-source-matrix.md` | wowhead 대량 조회 금지 등 원천 정책 |
| 실측 | `docs/results/web-search/benchmark.md` | 이번 실측(8절: 이 세션 도구로 확인한 `allowed_domains`, `site:`, `-`, inven/tistory 열람) |
| inven 포에버 침낭 가이드 (열람 시험) | https://www.inven.co.kr/board/wow/1896/52219 | WebFetch 성공. 디딤돌 `/way 40.8 52.6` `[관찰]` |
| tistory 침낭 후기 (열람 시험) | https://green909.tistory.com/1833 | WebFetch 성공. 숫자 좌표 없음 `[관찰]` |
