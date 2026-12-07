# 18. 에이전트 웹 검색 성능 향상: 검토와 설계안 (조사, 미구현)

## 문서 정보

- 작성: 2026-12-03 (검색 시스템 연구 "W")
- 성격: 조사와 설계 문서다. 1~4단계는 구현하지 않았다(`--settings` 훅, `wowweb` MCP, 외부 검색 API, 위키 편입 파이프라인이 코드에 없다). 1.1절의 현황은 지금 코드와 같다.
- 부속 자료
  - 실측: [results/web-search/benchmark.md](results/web-search/benchmark.md)
  - 출처: [results/web-search/sources.md](results/web-search/sources.md)
- 태그
  - `[관찰]`: 이 PC에서 직접 확인
  - `[문헌]`: 공식 문서나 논문
  - `[미검증]`: 추정이거나 확인이 필요함
- 가격과 한도는 2026-12-03 시점의 공식 페이지 요약이다. 계약하기 전에 원문을 다시 확인한다.

## 0. 요약

1. **지금 병목은 검색 엔진보다 그 뒤 단계다** `[관찰]`.
   - 실측 18회 중 영어 이름이 알려진 질문에서는 WebSearch가 포에버 결과를 충분히 돌려줬다. 예외는 Q5(영어 이름 미상)로, 포에버 URL이 0~4개뿐이었다.
   - 문제는 그다음에 생긴다.
     - 열람 35회 중 13회(37%)가 403, 리다이렉트, 빈 내용이었다. icy-veins는 5/5가 403이었다.
     - 한국어 원천(inven)은 10회 결과에 나왔지만 한 번도 열지 않았다.
     - 혼합 판본 페이지(warcraft.wiki.gg는 SoD와 Forever를 함께 다룬다) 때문에 conf가 낮아졌다.
     - 우리 위키가 충돌로 기록한 사실을 단일 출처로 단정했다(Q3).
     - 열지 않은 페이지의 내용이 WebSearch 요약 문단을 거쳐 답에 들어갔다.
   - 확인된 개선 수단: 이 세션 도구로 `allowed_domains: ["inven.co.kr", "tistory.com"]`을 시험했더니 한국어 포에버 공략 10건이 나왔고, inven 글 열람도 성공했다 `[관찰]`.
2. **웹 단계가 시간을 가장 많이 쓴다** `[관찰]`.
   - 웹 전용 실행의 벽시계 중앙값은 28.8초이고 그중 약 17초가 웹이다.
   - WebSearch 중앙값 6.3초, WebFetch 중앙값 5.9초. 둘 다 2개씩 병렬로 2라운드를 돈다.
   - 웹 전용 질의 하나는 약 $0.029다.
3. **1단계(코드 변경 최소)로 먼저 할 것**: 프롬프트 규칙과 `--settings` 훅.
   - 질의 계획: 영어 정식 이름, `allowed_domains`, 판본 키워드
   - 열람 금지·우선 도메인
   - 충돌 처리
   - 검색어 개인 정보 검사
   - `--setting-sources ""` 상태에서도 `--settings` 훅이 동작함을 확인했다 `[관찰]`.
4. **2단계**: 우리 소유 stdio MCP `wowweb`의 `web_read`.
   - 구성: trafilatura 추출, BM25 단락 선택, 12KB 상한, 캐시, robots 준수.
   - WebFetch가 주는 "작은 모델 요약"을 원문 단락으로 바꾼다. 좌표, 표, 판본 표기를 잃지 않기 위해서다.
   - 같은 단락을 근거 검증 증거로 넘긴다.
5. **3단계(선택, 키와 비용 승인 필요)**: 외부 검색 API 하나를 보조로 붙여 RRF로 융합한다.
   - 1순위 후보: **Tavily**. AI 통합을 명시적으로 허용하고, 월 1,000크레딧이 무료이며, 도메인·언어 필터와 공식 MCP가 있다.
   - 2순위 후보: **Exa**. 월 $10 무료, 도메인 1,200개 필터.
   - 제외: 구글 CSE(신규 가입 중단, 2027-01-01 종료), 구글·빙 그라운딩(저장·재가공 금지와 표시 의무), SERP 스크레이핑 API, SearXNG(약관과 차단 위험).
6. **4단계**: 웹에서 확인한 사실을 사용자 승인 뒤 `wiki/`에 편입한다. 인기 질문은 웹을 거치지 않게 만든다.

## 1. 현황 진단

### 1.1 구조 `[관찰]`

- `claude_runner.build_request`(깊은 답)가 허용 도구를 정하고 `executors/claude_cli.py`의 `build_argv`가 인자를 만든다
  - 설정: `--model haiku`, `--tools "WebSearch,WebFetch"`, `--allowedTools WebSearch WebFetch` + MCP 도구들, `--strict-mcp-config`, `--setting-sources ""`
  - 빠른 답(`build_cmd_fast`)과 로컬 전용 실행(`remote=False`)에는 웹이 없다.
- 웹 정책(`prompts.DEEP_POLICY_PROMPT`, 계약 21절)
  - 위치·절차가 미확정이면 WebSearch를 최소 2번 한다.
    - 영어 `WoW Forever <영어 이름> location`과 변형을 같은 턴에 보낸다.
  - 이어서 상위 1~2개를 WebFetch로 연다.
    - 우선순위: azeroth.wiki/wowdb.wiki `/forever/`, warcraft.wiki.gg, wowhead Forever/Classic.
  - 판본(Forever/Classic Era/Classic/리테일)을 구분하고, 다르면 포에버를 따른다.
- 도구 특성 (이 세션의 도구 스키마 `[관찰]`, 공식 문서 `[문헌]`)
  - `WebSearch(query, mode: standard|extended, allowed_domains?, blocked_domains?)`
    - 결과 형식은 `Links: [{title, url}]`와 **서버 측이 만든 요약 문단**(페이지 문장 인용 포함, 3~4KB)이다 `[관찰: raw 결과]`. 공식 문서는 "제목과 URL만"이라고 쓴다 `[문헌]`. 결과별 스니펫은 없다.
    - `site:` 연산자는 지킨다. `-` 제외 연산자는 지키지 않는다 `[관찰: 이 세션 도구 1회씩]`.
    - 설명에 "US-only"가 있다.
    - 백엔드는 Anthropic 서버 측 web search이고 바꿀 수 없다.
  - `WebFetch(url, prompt, offset?)`
    - 페이지를 markdown으로 바꾼 뒤 **작은 모델이 `prompt`에 대한 답만** 돌려준다. 에이전트는 원문을 보지 못한다.
    - 15분 캐시. 호스트가 바뀌는 리다이렉트는 따라가지 않는다. User-Agent는 `Claude-User`로 시작한다 `[문헌]`.
  - 권한 규칙
    - `WebFetch(domain:x)` 형태를 쓸 수 있다.
    - WebSearch는 지정자 없는 bare 이름만 받는다(문서끼리 충돌, `[미검증]`).
    - 훅 PreToolUse가 `query`, `allowed_domains`, `url`을 보고 거부하거나 `updatedInput`으로 바꿀 수 있다 `[문헌]`.

### 1.2 실측 요약 (상세: benchmark.md) `[관찰]`

조건: 웹 도구만 붙인 같은 플래그 구성, haiku, 질문 10개, 언어 변형 8회, 질문당 1회 실행.

| 지표 | 값 |
|---|---|
| 벽시계 | 자연 질의 10회 중앙값 28.8초(24.0~33.1). 웹 구간이 약 17초 |
| 비용 | 평균 $0.029/질의(웹 전용) |
| 도구 사용 | 17회가 WebSearch 2(병렬) → WebFetch 2(병렬). Q5-ko만 열람 1회. 이 모양과 `mode=extended`·`allowed_domains` 0회는 실험 프롬프트가 정한 것이다 |
| 검색 결과 판본 | 질문마다 포에버 URL이 0~28개. 혼합·타 판본 URL은 0~9개 |
| 열람 실패 | 13/35(37%). icy-veins 403 5/5, metaforge 403, skycoach 403, wowhead 리다이렉트 루프, wowdb.wiki 리다이렉트, 빈 내용 |
| 한국어 원천 | inven이 10회 실행의 결과에 나왔지만 열람 0회. 티스토리는 결과에 0회 |
| 정답 대조(위키 근거 Q1~Q4) | Q1 일치. Q2 좌표 일치(conf low). Q4 일치. **Q3은 열람 성공 1개(wow.gg)에 기댄 단일 출처 답이었다. 우리 위키가 충돌로 기록한 항목에서 점프 시작점(힐스브래드 87.3, 49.6)을 완료 지점으로 단정했다** |
| 검색어 언어 | 한국어로 강제해도 결과는 영어 포에버 가이드 중심이었다. Q2는 한국어 쪽에 SoD가 더 섞였다. 언어 차이보다 "영어 정식 이름을 아는가"가 결정적이었다(Q5) |
| 운영 대조 | 운영 사례 `성난 불꽃`은 WebSearch 2, **WebFetch 0** 뒤에 포기했다(31초, $0.029). 도구가 많은 운영 프롬프트에서는 열람 정책이 지켜지지 않을 수 있다(n=1) |

### 1.3 문제 목록

| # | 문제 | 근거 | 영향 |
|---|---|---|---|
| P1 | 열람 슬롯 낭비: 403이나 빈 페이지에 열람 예산 2회 중 1회를 쓴다 | 실패 13/35 `[관찰]` | 확인 가능한 페이지를 놓치고 conf가 낮아진다 |
| P2 | WebFetch 요약 손실: 작은 모델이 답한 결과만 받으므로 표, 좌표, 판본 문구가 빠질 수 있다. 근거 검증에도 요약만 들어간다 | 도구 사양 `[문헌]`. Q2 "본문에 좌표 없음" 응답 `[관찰]` | 정확도와 근거 검증 품질이 떨어진다 |
| P3 | 판본 혼합 페이지: warcraft.wiki.gg 한 페이지에 SoD와 Forever가 함께 있다 | Q2, Q4, Q2-en `[관찰]` | conf low, 또는 잘못된 판본의 값이 들어간다 |
| P4 | 단일 출처 단정: 열람 성공이 1개뿐인데 교차 확인 없이 단정한다. 알려진 충돌 항목도 표시하지 못한다 | Q3 `[관찰]` | 오답 위험 |
| P5 | 한국어 원천 미활용 | inven 열람 0회 `[관찰]` | 포에버 한국 커뮤니티 공략(침낭 체인의 1차 근거가 inven과 tistory)을 놓친다 |
| P6 | 고유명사 영어 이름 미상: 한국어 이름만 있을 때 haiku가 영어 이름을 지어낸다("Angry Flames") | Q5 `[관찰]` | 검색이 헛돈다 |
| P7 | 같은 질문을 매번 다시 검색한다(캐시 없음, WebFetch 캐시는 15분) | 구조 | 인기 질문에서 시간과 비용이 반복된다 |
| P8 | 검색어 개인 정보 검사가 프롬프트 규칙뿐이다 | 구조 | 강제 장치가 없다 |
| P9 | 열지 않은 검색 요약을 근거로 쓴다: WebSearch 요약 문단(서버 모델이 만든 것)의 수치를 "검색 요약"으로 인용한다 | Q1, Q4, Q7, Q8-en, Q10 `[관찰]` | 출처와 판본을 확인할 수 없는 사실이 답에 들어가고, 근거 검증이 이를 구분하지 못한다 |

## 2. 검색 백엔드와 API 비교

조사 출처는 sources.md 1~3절이다. 한국어 품질과 지연은 공식 수치가 거의 없어 대부분 `[미검증]`이다. 표에 적은 지연은 우리 실측이거나 공식 문구다.

| 후보 | 상태(2026-12) | 가격·무료 | 도메인 필터 | 언어·지역·날짜 | 약관(저장·LLM 사용) | 공식 MCP | `claude -p` 통합 | 평가 |
|---|---|---|---|---|---|---|---|---|
| **Claude Code 내장 WebSearch** (현재) | 사용 중 | Claude 사용량에 포함(API 서버 도구 기준 $10/1k 검색 `[문헌]`, 과금 반영 방식은 `[미검증]`) | `allowed_domains`/`blocked_domains` 둘 중 하나(경로 포함 가능) | 현지화 옵션 없음. "US-only". `mode=extended` | Anthropic 약관. 결과는 대화 내 사용 | - | 이미 붙어 있다 | **유지(기본 검색)** |
| Claude API 서버 web search/fetch | GA. `web_search_20260209`(dynamic filtering) | 검색 $10/1k + 토큰. fetch는 토큰만 | 있음 | `user_location`(국가·도시) | 인용 항상 포함 | - | `claude -p` 안에서는 직접 못 쓴다. 별도 API 키로 Messages API 호출 필요 | 3단계 선행 검색 후보 `[미검증]` |
| Google Custom Search JSON API | **신규 가입 중단, 2027-01-01 종료** `[문헌]` | 100건/일 무료, $5/1k | `siteSearch` 1개 | `lr`, `gl`, `dateRestrict` | - | - | - | **제외** |
| Vertex AI / Gemini Grounding with Google Search | GA | Gemini 3+: 월 5,000 무료, 이후 $14/1k 쿼리 `[문헌]` | `exclude_domains`(Vertex)만 | 날짜 필터 없음 | **Search Suggestions 원형 표시 의무, cache·analyze·train 금지** `[문헌]` | - | 별도 Gemini 호출 필요. 답 생성까지 Gemini가 한다 | 제외(표시 의무가 게임 말풍선과 맞지 않고 위키 편입과 충돌) |
| Bing Search API | **2025-08-11 종료** `[문헌]` | - | - | - | - | - | - | 제외 |
| Grounding with Bing / Foundry Web Search | GA(Agent Service 안에서만) | $14/1k, 유료 Azure 구독 | Custom Search 인스턴스 | `market=ko-KR`, `freshness` | **원문 결과를 받을 수 없음, 저장·학습 금지, 표시 의무** `[문헌]` | - | Azure 에이전트 안에서만 쓸 수 있다 | 제외 |
| Brave Search API | GA | $5/1k, 월 무료 크레딧(표기가 $5와 "최대 $20"으로 다름), 카드 필요 | 쿼리 안 `site:`, Goggles | `country`, `search_lang`, `freshness` | 일시 보관 외 저장 금지, 재배포·AI 학습 금지 `[문헌]` | `brave/brave-search-mcp-server`(stdio) | `--mcp-config` stdio | 후보 3순위. 독립 인덱스지만 캐시 제약이 있다 |
| **Tavily** | GA | 월 1,000크레딧 무료(카드 불필요). PAYG $0.008/크레딧. basic 1크레딧 | `include_domains` 300, `exclude_domains` 150, prefer 모드 | `language` + `filter_by_language`, `country`, `time_range` | AI 도구 통합 허용. **입력과 출력을 Tavily가 학습에 쓸 수 있음**. 저장 조항은 명시 없음 `[문헌]` | 원격 `mcp.tavily.com` | MCP 또는 우리 `wowweb` 내부 HTTP | **후보 1순위** |
| **Exa** | GA | 월 $10 무료. 검색 $4~7/1k. contents $1/1k | `includeDomains` 1,200 | 게시일 범위, `userLocation`. 언어는 `[미검증]` | `[미검증]`(약관 PDF 미해석) | hosted `mcp.exa.ai` | 같음 | 후보 2순위 |
| Perplexity Search API | GA(Sonar Chat은 2026-09 종료) | $5/1k(fast $1) | `search_domain_filter` 200(제외는 `-`) | `search_language_filter`, `country`, recency | `[미검증]` | `api.perplexity.ai/mcp` | 같음 | 후보(약관 확인 후) |
| You.com | GA | $5/1k, 가입 크레딧 | include/exclude/boost | `freshness`, `country`, `language` | `[미검증]` | `api.you.com/mcp` | 같음 | 후보(약관 확인 후) |
| Kagi | GA | $12/1k | 계정 설정·Lens | `[미검증]` | **결과를 AI 모델에 넘겨 답하는 용도를 명시적으로 허용**. 일시 캐시만 허용 `[문헌]` | `[미검증]` | 같음 | 비싸지만 약관이 가장 명확하다 |
| Linkup | GA | 무료 4,000쿼리, $0.005/쿼리 | include 100, exclude | 날짜 | `[미검증]` | `[미검증]` | 같음 | 후보 |
| SerpApi / Serper / SearchApi | GA | 약 $4~25/1k(Serper 단가 `[미검증]`) | 구글 연산자 | 구글 파라미터 | **구글 SERP 스크레이핑**. 구글 약관은 자동화 접근을 금지한다. Google v. SerpApi는 2026-07 DMCA 청구 기각이었고 적법성 판단은 아니다 `[미검증, 언론]` | 일부 | 쉬움 | **제외**(약관 리스크) |
| SearXNG 자체 호스팅 | OSS | 무료 | `site:` | `language`, `time_range` | 상류 엔진(구글, 빙)의 약관 위험. 문서가 직접 "봇으로 분류돼 차단될 수 있음"이라고 경고 `[문헌]` | 커뮤니티 | 쉬움 | 제외 |
| 사이트 내 검색: warcraft.wiki.gg MediaWiki API | 동작함(0.44초, "Cozy Sleeping Bag" 1위) `[관찰]` | 무료 | 단일 사이트 | - | **robots가 `/api.php` 금지. indie.io 약관이 자동 수단 접근 금지** `[관찰]`. 콘텐츠는 CC BY-SA `[미검증]` | - | - | 운영자 허락 없이는 사용 안 함 |
| 사이트 내 검색: wowhead `/search`, inven `/search/` | - | - | - | - | robots 금지 `[관찰]`. wowhead 약관은 브라우저 외 에이전트 금지 | - | - | 사용 안 함 |
| azeroth.wiki / wowdb (이미 MCP) | 사용 중 | - | 포에버 전용 | - | 대량 금지, 공개 인터페이스(MCP, 공개 JSON, sitemap) 허용 `[관찰]` | wowdb MCP | 이미 붙어 있다 | 1순위 원천 유지 |

**권장 조합**

- **조합 A (권장, 1~2단계)**: 내장 WebSearch(기본) + 우리 `wowweb.web_read`(열람) + `--settings` 훅.
  - 새 키와 새 약관이 없다.
  - 열람 실패(P1), 요약 손실(P2), 캐시(P7), 개인 정보(P8)를 직접 해결한다.
- **조합 B (3단계, 승인 시)**: 조합 A + Tavily(또는 Exa)를 `wowweb.web_search` 내부 보조 엔진으로 쓰고 RRF로 융합한다.
  - 근거: 한국어 언어 필터와 도메인 300개 `include_domains`가 있어 inven, tistory, wiki.gg, wowhead/forever 같은 신뢰 목록 검색이 가능하다.
  - AI 통합이 약관상 허용된다.
  - 무료 1,000크레딧은 질문당 2~3쿼리 기준으로 월 330~500 질문 분량이다 `[미검증: 사용량 예측]`.
  - 주의: Tavily가 질의를 학습에 쓸 수 있다. 질의에는 일반 게임 용어만 넣는다(이미 규칙).

## 3. 성능 향상 기법 (문헌과 실무)

출처는 sources.md 4절이다. 논문 수치는 원문을 다시 확인하지 않았다 `[미검증]`. 비용 기준: 웹 검색 1회만 하는 짧은 haiku 호출(훅 시험)이 $0.013이었다 `[관찰]`. 그보다 작은 판정용 호출은 $0.003~0.01로 추정한다 `[미검증]`.

| 기법 | 메커니즘 | 우리에게 기대되는 효과 | 비용·지연 | 위험 | 적용 단계 |
|---|---|---|---|---|---|
| T1 고유명사 영어 정식 이름 매핑 | 로컬 DB(wowlocal, QuestieDB/DB2 koKR↔enUS)와 wowdb에서 영어 이름을 얻어 검색어에 넣는다. 사전 조회(prefetch)가 이미 이름을 해석한다 | P6 해결. Q5형 헛검색 제거. 포에버 신규 퀘스트(로컬 DB 미수록)는 효과 없음 | 0(이미 있는 조회 재사용) | 동명 퀘스트(진영별) 혼동 | 1 |
| T2 질의 계획: 이중 질의 + 판본 키워드 + 도메인 한정 | 질의 1: `WoW Forever "<영어 이름>" <quest/location>`. 질의 2: 같은 내용을 `allowed_domains`(포에버 신뢰 목록)로 한정, 또는 한국어 `와우 포에버 <한국어 이름>` + `allowed_domains=[inven.co.kr, tistory.com]` | P3, P5 개선. 한국어 공략 접근 | 0(같은 2회) | `allowed_domains`가 너무 좁으면 0건 | 1 |
| T3 열람 대상 선택 규칙(도메인 신뢰 가중치) | 열람 금지(403 확인됨: icy-veins, metaforge, skycoach, 부스트 판매 사이트), 우선(`/forever/` 경로, inven 게시글, method.gg/warcrafttavern/wow.gg의 forever 경로), 혼합(wiki.gg: 판본 절을 확인하라고 지시) | P1 열람 실패 37% → 10% 이하 목표 `[미검증]` | 0 | 목록 노후화. 분기마다 점검 | 1(프롬프트, 훅) / 2(코드) |
| T4 충분성·충돌 판정(CRAG/Self-RAG의 프롬프트 판) | 열람 결과마다 "판본=?, 질문의 핵심 사실 있음/없음/부분"을 판정한다. 열람 성공이 1개뿐이면 conf를 mid 이하로 두고, 좌표처럼 핵심 수치는 두 번째 출처로 확인을 시도한다. 두 자료가 다르면 둘 다 쓴다. 검색 요약 문단의 사실은 "열지 않은 요약"으로 표시하고 단정하지 않는다(P9). 부족하면 한 번만 재검색 | P4(Q3형), P9 감소 | 재검색 시 +6~10초 | 재검색 남발 → 상한 1회 | 1 |
| T5 원문 단락 열람(`web_read`) | trafilatura로 본문 추출(벤치 F1 0.926, readability 0.853 `[관찰: 공식 벤치]`), 표를 markdown으로 보존, BM25로 `focus` 관련 단락만 12KB 안에서 고른다 | P2 해결. 좌표와 판본 문구를 원문으로 확인. 근거 검증에 원문 단락이 들어간다 | 우리 HTTP 1회 + 추출 수백 ms `[미검증]`. WebFetch 중앙값 5.9초보다 빠를 것으로 기대 | 사이트 약관. 403 우회는 하지 않는다 | 2 |
| T6 캐시(질의, URL 본문, 답) | 정규화 질의 → 결과 TTL 1~3일. URL → 추출 본문 TTL 7일(ETag/Last-Modified). 인기 질문은 위키 편입 | P7. 캐시 적중 시 웹 구간 약 17초 → 0~2초 | SQLite 1개 | 오래된 정보(패치). 외부 검색 API 결과의 저장 약관 | 2 |
| T7 다중 엔진 + RRF 융합 | `RRF(d)=Σ1/(60+rank)`. 내장 WebSearch 결과는 MCP 밖에 있으므로, 3단계에서는 외부 API 2~3개 질의를 병렬로 돌려 융합하고 도메인 가중치를 곱한다 | 재현율 향상, 한국어 원천 포함 | 외부 API 병렬 1~2초 `[미검증]` | 키와 비용 | 3 |
| T8 경량 재랭킹 | 규칙 점수(포에버 경로 +, 혼합 0, 타 판본 −, 신뢰 도메인 +, 날짜 최신 +) 다음 필요하면 haiku listwise(RankGPT형) 또는 bge-reranker-v2-m3(다국어) | 열람할 상위 2개를 잘 고른다 | 규칙은 0. LLM 재랭킹은 +1회 호출 | 과적합 | 2~3 |
| T9 다중 질의 생성(RAG-Fusion, HyDE) | LLM이 질의 변형 3~5개 생성 | 재현율 | +호출, +지연 | **HyDE는 니치 고유명사 환각 위험**(지어낸 이름으로 검색). 원 질의 유지가 필수 | 3(제한적) |
| T10 검색 후 위키 편입 | 확인된 사실을 자기 표현으로 `wiki/`에 정리(사용자 승인). `status` 등급과 출처 기록 | 인기 질문이 웹을 거치지 않는다(빠른 답에서도 쓸 수 있음) | 사람 검토 시간 | 저작권(문장 복제 금지), 정보 노후 | 4 |
| T12 검색 연산자와 날짜 | `site:`는 지켜지므로 도메인 하나를 지정할 때 쓴다. `-`는 지켜지지 않으니 판본 제외는 `blocked_domains`나 열람 단계 판정으로 한다 `[관찰]`. 내장 WebSearch에는 날짜 필터가 없다. 포에버(2026-09 이후 출시 `[미검증]`) 자료는 URL의 `/forever/`와 게시일로 거른다. 외부 API(3단계)는 `time_range`/`freshness`를 쓴다 | 타 판본 혼입 감소 | 0 | `site:` 남용 시 재현율 하락 | 1 |
| T13 외부 본문 추출 서비스(Jina Reader, Firecrawl) | 제3자 서버가 URL을 markdown으로 변환한다. Jina는 익명 요청 rate limit이 강하고 자체 호스팅이 가능하다. Firecrawl은 크레딧제이고 JS 렌더링을 한다 | 추출 품질은 trafilatura와 비슷하거나 더 낫다 `[미검증]` | 외부 호출 +1, 일부 유료 | 제3자가 대신 가져오므로 사이트 약관 문제가 그대로 남는다. 403 사이트를 렌더링으로 뚫으면 우회가 된다. 질의 URL이 제3자에 전송된다 | **채택 안 함**. 로컬 trafilatura 우선 |
| T14 Search-R1, FLARE, IRCoT | RL로 검색 시점 학습(Search-R1), 불확실한 문장에서 재검색(FLARE), 추론 단계마다 검색(IRCoT) | 구조 참고만: "불확실한 고유명사나 수치가 나오면 1회 재검색" 규칙 | 학습 불가(haiku), logprob 없음 | - | T4 규칙에 흡수 |
| T11 Deep Research형 루프 | 넓게 → 좁게, 공백 확인 후 재검색, 하위 사실마다 출처 1개 이상 | 복잡한 질문에서 품질 향상 | 질의당 수십 초 증가 | 55초 예산 초과 | 채택 안 함(상한 1회 재검색만) |

**상위 8개 (효과 대비 비용 순)**: T2(inven 도메인 한정 포함), T3, T4, T1, T5, T6, T8(규칙), T10. T12는 T2에 포함한다. T7과 T9는 3단계 승인 뒤에 한다. T13은 채택하지 않는다.

## 4. 우리 시스템 적용 설계

### 4.1 (a) 현 도구 유지, 1단계: 프롬프트와 훅

**프롬프트**(`prompts.DEEP_POLICY_PROMPT` 웹 문단 개정안, 문장 요지)

1. 검색어 작성
   - 고유명사는 wowlocal/wowdb 결과의 **영어 정식 이름**을 큰따옴표로 감싸 쓴다.
   - 영어 이름을 모르면 지어내지 않고 한국어 이름으로 검색한다.
   - 항상 `WoW Forever`를 넣는다.
   - 진영과 종족은 필요할 때만 넣고, 캐릭터명, 서버, 길드는 절대 넣지 않는다.
2. 두 검색을 같은 턴에 보낸다.
   - (i) 일반 검색 `WoW Forever "<영어 이름>" quest location`, `mode=standard`
   - (ii) 한국어 이름이 있거나 한국 커뮤니티 공략이 유력하면 `와우 포에버 <한국어 이름>`에 `allowed_domains: ["inven.co.kr", "tistory.com"]`. 이 조합은 이 세션 도구로 1회 시험했고, inven 포에버 글 10건이 나왔으며 글 열람도 성공했다 `[관찰: 이 세션 도구]`. 그렇지 않으면 `allowed_domains: ["warcraft.wiki.gg", "wowhead.com", "method.gg", "warcrafttavern.com", "wow.gg"]` `[미검증]`.
   - `-` 연산자는 지켜지지 않으므로 판본 제외에 쓰지 않는다.
3. 열람 선택
   - `/forever/`, `wow-forever` 경로나 Forever 표기를 고른다. inven 포에버 게시판 글을 영어 가이드와 함께 후보로 둔다(inven 열람은 1회 성공 `[관찰]`. 우선순위 효과는 평가 세트로 확인).
   - 열지 않는다(**초안 목록**)
     - icy-veins.com: 5/5 403 `[관찰]`, 근거가 충분하다.
     - metaforge.app 2/2, skycoach.gg 1/1, wowhead `/ko/` 경로 리다이렉트 루프 1회: 관찰이 1~2회뿐이라 평가 세트에서 다시 확인한다.
     - 부스트·대리 판매 사이트(…carry, leprestore 등): 신뢰도 판단.
     - 이 사이트들은 검색 결과 제목만 참고한다.
   - 검색 요약 문단의 사실은 열람으로 확인하기 전에는 "검색 요약 기준(미확인)"으로만 쓴다.
   - 혼합 판본 페이지(warcraft.wiki.gg)는 `prompt`에 "Forever 절과 SoD/Classic 절을 구분해 각각 값을 달라"고 쓴다.
4. 충돌
   - 두 자료의 값이 다르면 양쪽 값과 판본을 함께 쓰고 conf는 mid 이하로 둔다.
   - 점프·경유 지점과 완료 지점을 구분한다(Q3).
5. 재검색
   - 열람 2개가 모두 실패하거나 핵심 사실이 없으면, 다른 도메인으로 1회만 다시 검색하고 1회만 더 연다.
   - 운영 사례처럼 열람 0회로 포기하지 않는다.

**훅**(`--settings` JSON으로 주입, `--setting-sources ""`와 함께 동작 확인 `[관찰]`)

- `PreToolUse` matcher `WebSearch|WebFetch`, 우리 Python 스크립트.
  - **개인 정보 검사**: 서비스가 질의마다 임시 파일에 금지 토큰(캐릭터명, 길드, 서버, 계정)을 쓴다. 훅은 검색어와 URL에 그 토큰이 있으면 `deny`한다. 토큰 값은 로그에 남기지 않는다.
  - **도메인 정책**: WebFetch의 URL 호스트가 열람 금지 목록에 있으면 `deny`하고 사유("이 사이트는 자동 열람을 거부함, 다른 결과를 열 것")를 준다. 모델이 바로 다른 페이지를 고른다.
  - **WebSearch에 `blocked_domains` 강제**: `updatedInput`으로 넣는다. `allowed_domains`와 함께 쓸 수 없으므로, 모델이 `allowed_domains`를 이미 썼으면 그대로 둔다. `updatedInput`은 아직 시험하지 않았다 `[미검증]`.
  - **기록**: 질의와 URL의 호스트를 진행 로그(대시보드)에 남겨 평가에 쓴다.
- 정적 규칙 대안: `--disallowedTools "WebFetch(domain:icy-veins.com)"` 같은 지정자 규칙 `[문헌]`. 훅보다 단순하지만 사유를 줄 수 없고 목록 관리가 분산된다.

### 4.2 (b) `wowweb` MCP (2~3단계, stdio, 우리 서버 소유)

**도구**

| 도구 | 입력 | 출력 | 단계 |
|---|---|---|---|
| `web_read` | `url`, `focus?`(질문 핵심어, 영어·한국어), `max_bytes?`(기본 12KB 상한) | `{url, final_url, domain, domain_trust, edition, edition_evidence, title, published?, fetched_at, from_cache, passages:[{pid, text, score}], tables_md?, truncated, error?}` | 2 |
| `web_search` | `query`, `domains?`, `edition?`(`forever` 기본), `lang?`(`ko`/`en`/`both`) | `{results:[{url, title, snippet?, domain, domain_trust, edition_guess, date?, engines:[…], rrf}], from_cache}` 상위 8개 | 3 |
| `web_cache_lookup` (선택) | `query` | 최근 캐시 결과와 같은 질문의 확인된 사실 | 2 |

**내부 동작**

1. **질의 검사**: `web_search` 질의에 금지 토큰이 있으면 거부한다. 훅과 같은 목록이지만 MCP 쪽에서도 검사한다(이중 방어).
2. **다중 질의**(3단계)
   - 영어 정식 이름, 한국어 이름, 신뢰 도메인 한정 질의를 외부 API로 병렬 실행한다.
   - URL 정규화(쿼리 문자열과 `/ko/`, `/cn/` 언어 경로 통일)로 중복을 지운다.
   - RRF(k=60)에 도메인 가중치를 곱하고 판본 점수를 더한다.
3. **도메인 신뢰표**(`wowweb_domains.json`, 저장소 커밋 대상, 키 없음)

   | 등급 | 도메인 |
   |---|---|
   | `forever_official` | azeroth.wiki/wowdb.wiki |
   | `community_forever` | `/forever/` 경로 가이드, inven 포에버 게시판 |
   | `wiki_mixed` | warcraft.wiki.gg |
   | `guide` | method.gg, warcrafttavern.com, wow.gg |
   | `blocked_fetch` | icy-veins, metaforge, skycoach |
   | `blocked` | 부스트·대리 판매 |

   열람 금지는 403 실측과 약관 판단에서 정한다.
4. **열람**
   - robots.txt를 가져와 캐시(24시간)하고 해당 경로가 Disallow면 열지 않는다.
   - 호스트당 1 req/s 이하로 제한하고 Crawl-delay를 지킨다.
   - UA는 정직하게 `wowf-ask/<ver> (+로컬 개인용 도우미; 저장소 URL 또는 연락처)` 형태로 쓴다. 브라우저 UA 위장, 쿠키, 헤드리스 렌더링 같은 403 우회는 하지 않는다.
   - 타임아웃 5초, 최대 2MB.
5. **추출**
   - trafilatura(`include_tables=True`, markdown 출력)를 쓰고, 실패하면 readability-lxml로 넘어간다.
   - 댓글과 내비게이션은 제거한다.
   - `focus`가 있으면 300~500토큰 청크를 BM25로 고른다(한국어는 문자 2~3-gram, 필요하면 kiwipiepy).
   - 좌표 패턴(`/way`, `x, y`)과 표가 있는 청크는 가중한다.
6. **판본 판정**: URL 경로(`/forever/`, `wow-forever`, `classic`, `season-of-discovery`), 본문 표기("WoW Forever", "Season of Discovery", "Classic Era"), wiki.gg 절 제목을 보고 정한다. 결과는 `edition: forever|sod|classic_era|classic|retail|mixed|unknown`과 근거 문자열이다.
7. **캐시**(SQLite, `%LOCALAPPDATA%\wask\webcache.sqlite`, 저장소 밖)
   - URL 본문 TTL 7일, 검색 결과 TTL 1~3일.
   - 외부 API 결과의 저장 기간은 그 약관을 따른다. 예를 들어 Brave라면 "일시 보관"에 맞춰 짧게 잡는다.
8. **근거 검증 연동**
   - `web_read` 결과에 `source_kind:"web"`, `edition`, `domain_trust`, `fetched_at`, `url`, `pid`를 넣는다.
   - 러너가 `ask_stream`에서 도구 이름으로 구분해 `grounding.build_corpus`의 `src: web` 항목에 원문 단락을 넣는다(지금은 WebFetch 요약만 들어간다).
   - 규칙 제안
     - 좌표 사실은 `edition ∈ {forever, mixed(Forever 절)}`인 단락에서만 확인으로 인정한다.
     - `domain_trust=guide/community`는 `community` 등급으로 표시한다.
9. **WebFetch와의 관계**
   - 2단계에서 `--tools`에서 WebFetch를 빼고 `web_read`로 대체할지, 둘 다 두고 프롬프트에서 `web_read`를 우선할지 실험으로 정한다.
   - 권장: 처음에는 둘 다 두고 훅으로 WebFetch를 `web_read` 실패 시 대안으로만 쓴다 `[미검증]`.

### 4.3 (c) 사전 조회(prefetch)와의 관계

- 지금 사전 조회(계약 23)는 로컬 DB와 위키처럼 수 ms 걸리는 조회만 한다. 웹(6초 이상)은 넣지 않는다. 이 원칙을 유지한다.
- 대신 **비동기 선행 웹 검색**(3단계, `wowweb` 외부 API가 있을 때만)을 둘 수 있다.
  - 조건: 질문 접수 시 사전 조회가 "이름 미해석" 또는 "로컬 DB와 위키에 좌표나 절차 없음"으로 끝나면, 서비스가 빠른 답과 병렬로 `web_search` 1~2회를 미리 시작한다.
  - 결과는 캐시에 넣고, 깊은 답 프롬프트에 `[웹 선행 검색: URL, 제목, 판본, 신뢰]` 블록으로 붙인다.
  - 기대 효과: 깊은 답의 첫 검색 라운드(약 7초)를 생략한다 `[미검증]`.
- 내장 WebSearch는 `claude -p` 밖에서 부를 수 없다. 그래서 이 선행 검색은 외부 API나 Claude API 서버 도구(별도 API 키)가 있어야 가능하다.

### 4.4 (d) 비용, 지연, 정확도 기대 효과

기준선은 실측(웹 전용)이다: 28.8초, $0.029, 열람 실패 37%. 운영 깊은 답 2건은 다른 도구를 포함해 31초/$0.029(웹 사용), 44초/$0.011(웹 미사용)이었다(대시보드 `[관찰]`).

| 단계 | 질의당 시간 | 정확도 | 비용 | 근거 |
|---|---|---|---|---|
| 1 프롬프트+훅 | 0~−3초(실패 열람 대신 바로 다른 페이지. 실패 열람 자체는 0.6초라 시간 이득은 작다) | 열람 성공률 63% → 85~90% 목표, Q3형 충돌 단정 감소 | 0 | 실패 13/35 중 10건이 목록화 가능한 도메인 `[관찰]`. 정확도 수치는 `[미검증]`, 평가 세트로 측정 |
| 2 `web_read`+캐시 | 열람 라운드 5.9초 → 1~3초 `[미검증]`. 캐시 적중 시 웹 구간 약 17초 → 약 2초 | 좌표·표 확인율 향상, 근거 검증이 원문 대조 가능 | −(요약 모델 호출 제거) + 입력 토큰 증가(12KB×2 ≈ 6~8k 토큰 ≈ haiku $0.006~0.008 `[미검증]`) | WebFetch 사양 `[문헌]`, trafilatura 벤치 `[문헌]` |
| 3 외부 API + RRF + 선행 검색 | 첫 검색 라운드 약 7초 생략 가능 | 한국어 원천 재현율 향상 | 질의당 외부 2~3쿼리. Tavily 무료 범위 안이면 0, 넘으면 약 $0.016~0.024 | Tavily 단가 `[문헌]`, 효과는 `[미검증]` |
| 4 위키 편입 | 인기 질문은 웹 0회(빠른 답 수 초) | 검증된 사실 재사용 | 사람 검토 시간 | 침낭 위키 선례 `[관찰]` |

### 4.5 (e) 법적·약관 위험과 완화

| 대상 | 판단 | 완화 |
|---|---|---|
| 구글 검색 결과 | 스크레이핑 금지(약관). CSE는 종료 예정 | 구글 SERP 스크레이핑 API와 SearXNG의 구글 엔진을 쓰지 않는다. 공식 API만 쓴다 |
| 구글·빙 그라운딩 | 저장·재가공 금지, 표시 의무 | 쓰지 않는다 |
| Brave/Kagi | 일시 보관만 허용 | 캐시 TTL을 짧게 잡고 위키 편입 원천으로 쓰지 않는다(편입은 원문 페이지 기준) |
| wowhead | robots `*`는 퀘스트 페이지 허용. **약관(Fanbyte)은 브라우저 외 에이전트를 금지**. AI 학습 봇은 전면 차단 `[관찰]` | 현재 WebFetch(`Claude-User`, 사용자 요청형)도 문면상 회색지대다. 결과 제목과 링크 제시만 허용하고 본문 열람은 사용자 결정으로 둔다. `wowweb`은 기본 열람 금지 |
| warcraft.wiki.gg | robots: 일반 페이지 허용, `api.php`와 `?action=` 금지, `Content-Signal ai-train=no, use=reference`. **indie.io 약관이 자동 수단 접근 금지** `[관찰]` | 저빈도·캐시·출처 표기(CC BY-SA)를 지킨다. API는 쓰지 않는다. 지속 사용은 운영자 문의를 권장한다. 열람 허용 여부는 사용자 결정 |
| inven | robots: `/search/` 금지, 게시글 허용. 약관 본문은 확인하지 못함 `[미검증]` | 사이트 검색은 쓰지 않고 검색 엔진 경유로 게시글만 연다. 문장 복제 금지 |
| tistory | robots: 관리·검색 경로만 금지(표본) | 같음 |
| icy-veins | robots는 허용하지만 실제로 `Claude-User`에 403 `[관찰]` | **우회하지 않는다**. 열람 금지 목록에 넣는다 |
| azeroth.wiki/wowdb | 대량 금지, 공개 인터페이스(MCP) 허용 | 지금처럼 MCP로 소량만 |
| reddit | robots 전면 금지, Data API 약관 | 열람하지 않는다 |
| 외부 검색 API 일반 | 질의가 제3자에게 전송된다(Tavily는 학습 사용 가능) | 개인 정보 필터(훅과 MCP 이중), 일반 게임 용어만 |
| 위키 편입 | 공략 글 저작권 | `wiki/README.md` 규칙(사실만 자기 표현으로, 출처와 접근일 기록, 인용 1문장 이하) 유지 |

### 4.6 (f) 키와 비밀 관리

- 키는 사용자 환경 변수(`WOWF_TAVILY_API_KEY` 등)나 저장소 밖 `%APPDATA%\wowf\secrets.env`에서 `wowweb` 프로세스만 읽는다.
- `--mcp-config`에는 `"env": {"TAVILY_API_KEY": "${WOWF_TAVILY_API_KEY}"}`처럼 **변수 참조만** 쓴다(Claude Code가 `${VAR}`를 확장한다 `[문헌]`).
  - 명령행 인자에 키를 넣지 않는다. 프로세스 목록과 대시보드 로그에 노출되기 때문이다.
- 대시보드와 진행 로그에는 키, 헤더, 전체 요청을 남기지 않는다. 남기는 것은 질의 문자열(개인 정보 검사를 통과한 것), 엔진 이름, 지연, 결과 수뿐이다.
- `.gitignore`에 `secrets.env`, `*.sqlite` 캐시 경로를 확인한다. 저장소에 키를 넣지 않는다.
- 월 사용량 상한: 서비스 쪽 카운터로 무료 한도의 80%에서 경고하고 100%에서 외부 엔진을 끈 뒤 내장 WebSearch만 쓴다.

## 5. 로드맵과 평가

### 5.1 단계

| 단계 | 내용 | 변경 범위 | 선행 조건 |
|---|---|---|---|
| 1 | 4.1 프롬프트 개정, 훅(개인 정보, 열람 금지 도메인, 기록), 도메인 목록 초안 | `prompts.py`의 `DEEP_POLICY_PROMPT`, `executors/claude_cli.py`의 `--settings`, 훅 스크립트 1개 | 없음 |
| 2 | `wowweb` MCP `web_read` + 캐시 + robots + 판본 판정. 근거 검증 `src: web`에 원문 단락. 위키 편입 후보 기록(자동 편입은 안 함) | 새 `tools/wowf_ask/wask/web_mcp.py`, 러너 MCP 구성, `grounding.build_corpus` | 1단계 평가. 의존성(trafilatura) 설치 승인 |
| 3 | `web_search`(외부 API 1개 + RRF + 도메인 가중) + 비동기 선행 검색 | `wask/web_mcp.py`, 서비스 선행 검색 훅 | **키 발급과 비용 승인**, 약관 재확인 |
| 4 | 위키 편입 파이프라인: 웹으로 확인한 사실 → 후보 큐(대시보드) → 사용자 승인 → `wiki/guides/*.md`(status, 출처) → `curated.py check` | 대시보드, 위키 도구 | 2단계 기록 |

### 5.2 평가 방법

- **평가 세트**: 웹 의존 질문 30개.
  - 이번 10개를 확장한다.
  - 정답 근거는 위키(conflict 포함), 로컬 DB, 게임 API로 확인한 좌표, 사람이 확인한 포에버 페이지다.
  - 질문마다 핵심 사실(좌표, 레벨, 가격, 판본)과 허용 오차를 정한다.
  - 개인 정보 없는 합성 캐릭터를 쓴다.
- **하니스**
  - 이번 실측 스크립트 방식(stream-json, 웹 도구만, scratchpad)과 운영 구성(모든 MCP)을 둘 다 돌린다.
  - 질문당 3회 반복해 분산을 잰다.
  - 기존 `eval_grounding.py`와 `eval_quest_location.py`에 웹 항목을 붙이는 것도 검토한다.
- **지표**

  | 지표 | 정의 |
  |---|---|
  | 핵심 사실 정확도 | 정답 근거와 일치하는 비율 |
  | 충돌 표시율 | conflict 항목에서 양쪽 값을 표시한 비율 |
  | 판본 정밀도 | 열람한 페이지 중 Forever(또는 혼합의 Forever 절) 비율 |
  | 열람 성공률 | 403, 리다이렉트, 빈 내용 제외 |
  | 정책 준수 | 위치 미확정일 때 열람 ≥1 |
  | conf 보정 | high/mid/low별 정확도 |
  | 시간·비용 | p50/p90 벽시계, 질의당 비용 |
  | 개인 정보 | 차단 건수(0이 기대값), 외부 전송 질의 표본 검사 |
- **단계별 통과 기준(제안)**
  - 1단계: 열람 성공률 ≥85%, 충돌 표시율 ≥80%, 정확도 하락 없음.
  - 2단계: 좌표 질문 정확도 +10%p 이상 또는 웹 구간 p50 −5초.
  - 3단계: 한국어 원천 포함 질문의 정확도 개선, 무료 한도 안 운영.

## 6. 위험

1. **표본이 작다**: 실측은 질문당 1회다. 정확도와 언어 비교는 경향만 보여 준다. 운영 구성(모든 MCP)에서의 웹 동작은 1건만 봤다.
2. **약관**
   - wowhead와 wiki.gg 약관은 자동 수단 접근을 금지한다. 현재 WebFetch 사용도 문면상 회색지대다.
   - 사이트 운영자가 차단하거나 문제를 제기할 수 있다.
3. **목록 노후화**: 403 도메인과 신뢰 도메인은 바뀐다. 분기마다 점검하고, 훅 기록에서 403 비율을 자동 경고하는 장치가 필요하다.
4. **`allowed_domains` 과잉 제한**: 0건 결과가 늘 수 있다. 질의 하나는 항상 제한 없이 둔다.
5. **haiku 정책 준수 한계**: 운영 프롬프트가 길어 웹 정책을 건너뛴 사례가 있다. 규칙을 프롬프트만이 아니라 훅과 MCP 쪽에 둔다.
6. **외부 API 의존**: 가격과 약관이 바뀌거나 서비스가 종료될 수 있다(구글 CSE, 빙, Perplexity Sonar 선례). `wowweb` 엔진 추상화로 교체 가능하게 둔다.
7. **WebSearch "US-only"**: 지역 제한이 문서에는 없지만 도구 설명에 있다 `[미검증]`. 한국 사용자 계정에서 제약이 생기면 3단계 필요성이 커진다.
8. **비용 표시 불명**: 내장 WebSearch의 검색 요금이 `total_cost_usd`에 포함되는지 확인하지 못했다 `[미검증]`.

## 7. 사용자 결정 항목

1. **1단계 착수 승인**: 프롬프트 개정과 `--settings` 훅(개인 정보 필터, 열람 금지 도메인). 비용 없음.
2. **열람 금지와 허용 도메인 정책**
   - wowhead와 warcraft.wiki.gg의 본문 열람을 계속할지 결정한다(약관 회색지대 수용 여부).
   - 계속하지 않으면 제목과 링크만 쓰고 wowdb, 위키, inven으로 대체한다.
3. **2단계 의존성**: trafilatura(+lxml)를 dependencies에 추가하고(기준은 `docs/33` 7.1) 저장소 밖에 웹 캐시 파일(SQLite)을 만든다.
4. **3단계 외부 검색 API**
   - Tavily(1순위) 또는 Exa 키 발급을 승인한다.
   - 월 비용 상한을 정한다(무료 한도만 쓸지, $5~10/월을 허용할지).
   - Tavily의 질의 학습 사용 조항을 수용할지 결정한다.
5. **비동기 선행 웹 검색**(3단계): 질문마다 외부 API 호출이 늘어나는 것을 허용할지.
6. **위키 편입 정책**(4단계): 웹에서 확인한 사실을 승인 뒤 `wiki/`에 넣을지, 승인 주체와 주기.
7. **사이트 운영자 문의**: warcraft.wiki.gg(API 사용 허락), azeroth.wiki(공개 JSON 활용)에 문의할지.
