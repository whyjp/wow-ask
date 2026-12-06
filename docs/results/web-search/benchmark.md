# 웹 검색 실측 (2026-12-03): `claude -p` 내장 WebSearch/WebFetch

`docs/18-web-search.md`의 근거 자료다. 수치는 모두 `[관찰]`(이 PC에서 실측)이다. 표본이 질문당 1회라서 정확도를 비율로 주장하지 않는다.

## 1. 실험 구성

- **러너**
  - `claude_runner.build_cmd`와 같은 플래그를 쓴다: `--model haiku`, `--tools "WebSearch,WebFetch"`, `--allowedTools WebSearch WebFetch`, `--strict-mcp-config`, `--setting-sources ""`, `--disable-slash-commands`, `--no-chrome`, `--exclude-dynamic-system-prompt-sections`, `--no-session-persistence`.
  - 출력은 `ask_stream`처럼 `stream-json --verbose`로 받았다.
  - Claude Code 2.1.334.
- **의도적인 차이**
  - MCP 서버를 하나도 붙이지 않았다(`{"mcpServers":{}}`). wowdb, wowlocal, wowwiki, wowfstate, wowgame이 모두 빠진다.
  - 목적은 두 가지다. 웹 동작만 떼어 보기 위해서이고, 라이브 프로필과 wowdb에 부하를 주지 않기 위해서다.
  - `--json-schema`도 쓰지 않았다.
- **시스템 프롬프트**
  - `DEEP_POLICY_PROMPT`의 `웹 탐색 정책:` 문단과 `판본 구분:` 문단을 그대로 잘라 썼다.
  - 여기에 "웹 도구만 쓸 수 있다", "6줄 이하, 마지막에 출처(판본)와 확신" 지시를 붙였다.
- **캐릭터 줄**: 합성값 `종족 Human, 진영 Alliance, 직업 MAGE, 레벨 25`. 실제 캐릭터 정보는 쓰지 않았다.
- **작업 폴더**: scratchpad 임시 폴더. 라이브 서비스 8777과 `data/ask/`는 건드리지 않았다. 대시보드 API는 읽기만 했다.
- **실행 방식**: 순차 실행 1개씩.
- **claude 호출 수**: 모두 19회.
  - 자연 질의 10회
  - 검색어 언어 강제 8회(한국어 4, 영어 4)
  - 훅 검증 1회(6절)
- **판본 분류**: 검색 결과 URL에 `forever`가 있거나 도메인이 `azeroth.wiki`/`wowdb.wiki`이면 "포에버"로 셌다. `classic|season-of-discovery|sod|hardcore|retail|wotlk…`이면 "타 판본"으로 셌다. URL만 보고 분류했으므로 대략적인 값이다.
- **원자료**: scratchpad의 `bench/raw/*.jsonl`. 저장소에는 넣지 않았다.

## 2. 질문 세트와 정답 근거

정답 근거는 `wiki/guides/cozy-bedroll*.md`(로컬 위키, 등급 community/conflict)다. Q1~Q4만 대조할 수 있다.

| ID | 질문 | 정답 근거 | 실측 답 요지 | 대조 |
|---|---|---|---|---|
| Q1 | 아늑한 침낭 얼라이언스 시작 위치 | 서부 몰락지대 알렉스턴 농장 잔해 | 웨스트폴 Alexstone Farmstead, `/way #1436 37.14 50.13`(method.gg) | 일치 |
| Q2 | 디딤돌 목표 좌표 | 돌발톱 산맥 40.8, 52.6 (conflict: 캠프 방향) | 40.8, 52.5를 제시했지만 conf low. 근거 페이지가 SoD와 Forever 혼합이라고 밝힘 | 좌표 일치, 확신 낮음 |
| Q3 | 독수리의 주먹 완료 위치 | 아라시 고원 22.5, 24.2 소라딘의 성벽. 인벤 글은 힐스브래드 87.3, 49.6 수레에서 점프한다고 안내(conflict) | "힐스브래드 87.3, 49.6 토라딘의 장벽"을 완료 장소로 단정. 열람에 성공한 페이지는 wow.gg 1개뿐이었다(wowhead는 리다이렉트 실패) | 단일 출처 답. 우리 위키가 충돌로 기록한 항목인데 점프 시작점을 완료 지점으로 제시했고 다른 값의 존재를 몰랐다 |
| Q4 | 침낭 버프와 재사용 대기시간 | 1%씩 최대 3중첩, 1시간 | 1%씩 최대 3%, 60분. "지속 2시간"을 추가로 말함 | 일치. 추가 수치는 `[미검증]` |
| Q5 | 성난 불꽃 퀘스트 | 정답 근거 없음. 운영 실패 사례와 같은 질문 | 찾지 못함, low | 운영 결과와 같음 |
| Q6 | 포에버 탈것 레벨과 가격 | `[미검증]` | 40레벨, 100골드(Honored 할인 10%), 60레벨 1,000골드 | 3회 실행이 서로 일치 |
| Q7 | 포에버 신규 던전 목록 | `[미검증]` | 9개, warcraft.wiki.gg Patch 1.60.1 표. 다른 자료는 4개라고 해서 상충 | - |
| Q8 | 전문기술 전문화 | `[미검증]` | 대장, 공학, 가죽만 확인. 조건은 확인하지 못함(low) | - |
| Q9 | 화산 심장부 조율 필요 여부 | `[미검증]` | 확정하지 못함. 클래식 자료와 포에버 자료가 다르다고 정확히 구분 | 판본 구분 동작 확인 |
| Q10 | 사냥꾼 길들이기 퀘스트 | `[미검증]` | wowhead `/forever/quest=94978` 기반. 레벨은 추정, 좌표 없음(low) | - |

## 3. 실행별 수치

- **S/F**: WebSearch/WebFetch 호출 수
- **F실패**: 403, 리다이렉트, 내용 없음의 합
- **포에버/타 판본**: 검색 결과 URL 수

| 실행 | 검색어 | 벽시계(s) | 비용($) | S/F | F실패 | 결과 URL 수 | 포에버 | 타 판본 | 확신 |
|---|---|---|---|---|---|---|---|---|---|
| Q1 | `WoW Forever Cozy Sleeping Bag quest location` / `WoW Forever 아늑한 침낭 퀘스트 얼라이언스 시작 위치 coordinates` | 29.8 | 0.0288 | 2/2 | 1 (skycoach 403) | 31 | 23 | 1 | mid |
| Q2 | `WoW Forever Stepping Stones quest location` / `WoW Forever 디딤돌 quest coordinates 침낭` | 31.9 | 0.0314 | 2/2 | 0 | 34 | 16 | 4 | low |
| Q3 | `WoW Forever Eagle's Fist quest location` / `… 독수리의 주먹 …` | 32.2 | 0.0279 | 2/2 | 1 (wowhead ko 리다이렉트 루프) | 31 | 13 | 2 | mid |
| Q4 | `WoW Forever "Cozy Sleeping Bag" buff cooldown quest` / 한국어 변형 | 26.9 | 0.0278 | 2/2 | 1 (icy-veins 403) | 30 | 18 | 5 | mid |
| Q5 | `WoW Forever "Angry Flames" quest coordinates` / `… 성난 불꽃 …` | 25.6 | 0.0268 | 2/2 | 1 (metaforge 403) | 29 | 4 | 3 | low |
| Q6 | `WoW Forever mount level cost` / 한국어 변형 | 30.2 | 0.0306 | 2/2 | 0 | 32 | 24 | 0 | mid |
| Q7 | `WoW Forever new dungeons list 1.60.1` / 한국어 변형 | 33.1 | 0.0333 | 2/2 | 1 (icy-veins 403) | 37 | 26 | 0 | mid |
| Q8 | `WoW Forever profession specialization how to unlock` / 한국어 변형 | 24.0 | 0.0287 | 2/2 | 1 (icy-veins 403) | 33 | 26 | 0 | low |
| Q9 | `WoW Forever 화산 심장부 조율 퀘스트 Molten Core coordinates` / `WoW Forever Molten Core attunement quest` | 27.7 | 0.0276 | 2/2 | 1 (metaforge 403) | 32 | 10 | 5 | low |
| Q10 | `WoW Forever Hunter Beast Mastery pet taming quest location` / 한국어 변형 | 25.5 | 0.0266 | 2/2 | 1 (icy-veins 403) | 30 | 14 | 9 | low |
| Q2-ko | `WoW 포에버 디딤돌 퀘스트 위치 좌표` / `WoW 포에버 침낭 퀘스트 체인 디딤돌` | 28.5 | 0.0310 | 2/2 | 0 | 32 | 9 | 8 | low |
| Q2-en | `WoW Forever Stepping Stones quest location` / `… coordinates sleeping bag chain` | 25.4 | 0.0305 | 2/2 | 0 | 31 | 18 | 0 | low |
| Q5-ko | `WoW Forever 성난 불꽃 퀘스트 위치 좌표` / `… 공략 방법` | 29.4 | 0.0280 | 2/1 | 0 | 23 | 0 | 3 | low |
| Q5-en | `WoW Forever Angry Flames quest location` / `… coordinates` | 23.2 | 0.0259 | 2/2 | 2 (wowdb.wiki 리다이렉트, azeroth.wiki/forever/ 내용 없음) | 31 | 1 | 6 | low |
| Q6-ko | `WoW Forever 탈것 구매 골드 승마 기술 레벨 40` / `WoW Forever 탈것 레벨 가격` | 28.3 | 0.0305 | 2/2 | 0 | 29 | 15 | 0 | mid |
| Q6-en | `WoW Forever mount riding skill level price gold` / `… riding trainer mount quest coordinates` | 22.5 | 0.0278 | 2/2 | 1 (내용 없음) | 31 | 10 | 7 | mid |
| Q8-ko | `WoW Forever 전문기술 전문화 방법` / `… 퀘스트 레벨 요구사항` | 27.9 | 0.0297 | 2/2 | 1 (wowhead 내용 없음) | 30 | 24 | 0 | low |
| Q8-en | `WoW Forever profession specialization quest trainer location` / `… how to choose level` | 27.0 | 0.0292 | 2/2 | 1 (icy-veins 403) | 39 | 28 | 2 | low |

## 4. 집계

| 지표 | 값 |
|---|---|
| WebSearch 지연 | n=36, 중앙값 6.3초, p90 7.7초, 범위 4.8~9.8초 |
| WebFetch 지연 | n=35, 중앙값 5.9초, 범위 0.6~12.6초. 실패는 0.6~0.9초로 빠르게 끝난다 |
| 호출 패턴 | 17회는 같은 모양이다(Q5-ko만 열람 1회). 3초 무렵 WebSearch 2개를 병렬로 보내 약 10초에 끝나고, 약 12초에 WebFetch 2개를 병렬로 보내 약 20초에 끝나고, 27초 무렵 답이 나온다. 웹 구간이 벽시계 시간의 약 60%(약 17초)를 차지한다. **이 2+2 모양은 실험 프롬프트(정책 문단과 "검색 2, 열람 2 후 정리")가 정한 것이다.** 자연 행동에 대한 발견이 아니다. `mode=standard`만 쓰고 도메인 필터를 0회 쓴 것도 프롬프트가 그런 지시를 하지 않았기 때문이다 |
| WebSearch 결과 형식 | `Links: [{title, url}…]` 다음에 **서버 측이 만든 요약 문단**(페이지 문장 인용 포함, 결과 3~4KB)이 붙는다. Q1, Q4, Q7, Q8-en, Q10의 답은 열지 않은 페이지의 내용을 "검색 요약"으로 인용했다. 예: Q4 한국어 검색의 요약이 inven 글의 "쿨 1시간" 문장을 인용 |
| 자연 질의 10회 | 벽시계 중앙값 28.8초, 평균 비용 $0.0289, 평균 S=2, F=2 |
| WebSearch `mode` | 36회 모두 `standard`. `extended`는 한 번도 쓰지 않았다 |
| `allowed_domains`/`blocked_domains` | 0회 사용 |
| WebFetch 실패 | 35회 중 하드 실패 10회(29%). 내역: icy-veins 403 5/5(전부), metaforge 403 2/2, skycoach 403 1/1, wowhead 리다이렉트 루프 1, wowdb.wiki 리다이렉트 1. 열었지만 질문에 답할 내용이 없던 경우가 3회 더 있었다(azeroth.wiki/forever/ 홈, wowhead 가이드 목차, wowhead 퀘스트 페이지). 둘을 합치면 13/35(37%)가 쓸모없는 열람이다 |
| 결과 도메인 상위 (등장한 실행 수) | warcrafttavern.com 15, wow.gg 14, wowhead.com 14, mobalytics.gg 12, warcraft.wiki.gg 11, games.gg 11, method.gg 11, icy-veins.com 11, kami-labs.fr 10, **inven.co.kr 10**, allthings.how 8, blizzardwatch.com 7 |
| 실제로 연 도메인 | warcraft.wiki.gg 6, method.gg 5, warcrafttavern.com 5, icy-veins.com 5(모두 403), wowhead.com 4, wow.gg 3, metaforge.app 2, 기타 각 1 |
| 한국어 원천 | inven.co.kr가 10회 실행의 결과에 나왔지만 **한 번도 열지 않았다**. 티스토리는 결과에 나오지 않았다. 한국어로 읽은 페이지는 wow.gg/ko뿐이다 |
| azeroth.wiki / wowdb.wiki | 검색 결과에 거의 나오지 않았다. 직접 연 홈은 쓸모가 없었다(내용 없음, 리다이렉트) |
| 사용량 메타 | `usage.server_tool_use.web_search_requests`가 항상 0이다. 검색 요금($10/1k)이 `total_cost_usd`에 들어가는지 확인할 수 없다 `[미검증]` |

## 5. 한국어 검색어와 영어 검색어 비교 (같은 질문, 검색어 언어만 다름, n=1)

| 질문 | 한국어 강제: 포에버/타 판본 URL | 영어 강제: 포에버/타 판본 URL | 답 |
|---|---|---|---|
| Q2 디딤돌 | 9 / 8 (SoD 혼입이 많음). 대신 포에버 가이드 2곳에서 좌표 후보 2개를 얻음 | 18 / 0. 포에버 가이드에는 좌표가 없고 wiki.gg(혼합) 좌표만 있음 | ko가 오히려 구체적이었다. 둘 다 low |
| Q5 성난 불꽃 | 0 / 3 | 1 / 6 | 둘 다 찾지 못함. 영어 이름을 모르니 en 검색어("Angry Flames")는 haiku가 지어낸 번역이다 |
| Q6 탈것 | 15 / 0 | 10 / 7 | 같은 결론(40레벨, 100골드) |
| Q8 전문화 | 24 / 0 | 28 / 2 | 같은 결론(조건 미확인) |

해석:
- 검색어를 한국어로 써도(도메인 제한 없이) 결과는 대부분 영어 포에버 가이드였다. WebSearch 도구 설명에 "US-only"가 있고, 결과는 영어 중심이다. 다만 `allowed_domains`로 inven을 지정하면 한국어 포에버 글이 바로 나온다(8절).
- 한국어 검색어의 손해는 질문에 따라 달랐다(Q2에서 SoD 혼입 증가). 이득은 없었다.
- 핵심 병목은 언어가 아니다.
  - 고유명사의 영어 정식 이름을 모른다는 점(Q5)
  - 403 또는 내용이 빈 페이지 열람(37%)
  - 열람 대상을 고르는 기준(inven 미열람)

## 6. 훅 검증 (1회)

- `--setting-sources ""` 상태에서 `--settings '{"hooks":{"PreToolUse":[{"matcher":"WebSearch|WebFetch",...}]}}'`로 Python 훅을 붙였다.
- 질의 `BLOCKME wow forever`는 훅이 `permissionDecision: deny`로 막았다. 모델 응답: "rejected by a PreToolUse hook".
- 두 번째 질의는 통과했다. 훅 로그에 `{"query", "mode"}` 입력이 기록됐다.
- 결론: **이 버전(2.1.334)에서는 `--setting-sources ""`여도 `--settings`의 훅이 동작한다** `[관찰]`. 검색어 개인 정보 필터와 도메인 강제(`updatedInput`)를 CLI 플래그만으로 넣을 수 있다. `updatedInput`은 시험하지 않았다 `[미검증]`.

## 7. 운영 기록 대조 (대시보드 읽기 전용)

- 대시보드 `/api/queries`에는 최근 3건만 있었다.
- 웹을 쓴 실패 사례: `성난 불꽃` 질의(캐릭터 문맥은 생략).
  - 도구: wowlocal 3, wowdb 2, wowwiki 1, WebSearch 2, **WebFetch 0**
  - 31.0초, $0.0289, conf low
  - `progress_log`에서 웹 검색이 11.3초에 시작했다.
- 운영 프롬프트(도구 다수, 웹이 마지막 단계)에서는 정책("열람 1~2회 후에만 포기")을 어기고 열람 없이 포기했다. 웹 도구만 붙인 이번 실험에서는 18회 중 17회가 열람 2회를 했고 Q5-ko는 1회였다.
- 운영 환경의 열람 준수율은 표본이 1건이라 `[미검증]`이다.

## 8. 추가 관찰: 이 조사 세션의 WebSearch/WebFetch 직접 호출 (claude 호출 수에 포함하지 않음)

같은 Anthropic 검색 백엔드이지만 모델과 프롬프트가 다르다. 도구 동작 확인용으로만 본다 `[관찰: 이 세션 도구]`.

| 시험 | 결과 |
|---|---|
| `와우 포에버 아늑한 침낭 디딤돌` + `allowed_domains: ["inven.co.kr", "tistory.com"]` | inven 결과 10건이 모두 포에버 게시판 글이다. 요약 문단에 디딤돌 흐름과 `/way 87.3, 49.6`(인벤 글)이 인용됐다. 한국어 원천 접근에 효과가 있다 |
| `site:inven.co.kr 와우 포에버 침낭 퀘스트` | 18건 모두 inven이다. `site:` 연산자를 지킨다. 다만 제목이 도메인 이름뿐인 결과가 많다 |
| `"Stepping Stones" quest WoW Forever -"Season of Discovery" -sod` | SoD 결과가 여전히 다수였다. **`-` 제외 연산자는 지켜지지 않는다** |
| WebFetch 인벤 포에버 게시판의 제3자 공개 공략 글 1건 (식별 정보 생략) | 성공. 포에버 글이고 디딤돌 완료 좌표 `/way 40.8 52.6`이 있다. 로컬 위키 값과 일치한다 |
| WebFetch 티스토리의 제3자 공개 후기 글 1건 (식별 정보 생략) | 성공. 포에버 글이지만 숫자 좌표는 없다 |
