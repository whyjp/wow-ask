# 경로×로컬DB 행렬 기준선 (rb1, 2026-12-08)

세 답 경로(`claude.cli`, `codex.cli`, `gemini.agy`)와 로컬 DB 도구(wowlocal) on/off 조합의 acc·speed 기준선이다. 측정 방법과 러너 인자는 `tools/wowf_ask/bench/README.md`의 "경로×로컬DB 행렬" 절을 따른다. 질문 원문은 평가 문항이고 답 원문, 계정, 캐릭터 정보는 없다.

## 조건
- 코드: `feat/routebench`(기점 `integ/p5-login` 536d131). agy 실행기는 integ 병합본 6ed31b9의 `wask/executors/agy_cli.py`(큰 도구 결과 파일 읽기 허용, agyread)를 `--agy-adapter`로 덧씌웠다.
- 문항: `bench/eval_route_matrix.json` wave 1(6문항: RB-001, CQ-021, CQ-017, CQ-039, CQ-013, CQ-005)과 wave 2(3문항: CQ-011, CQ-085, CQ-030). 모두 dev, 반복 1회. wave 3(CQ-014, CQ-029, CQ-032)은 돌리지 않았다.
- 칸: claude.cli의 haiku(기본 단계)와 opus(상한 후보), codex.cli·gemini.agy 제공자 기본 모델, 각각 on/off. agy는 wave 1만 쟀다(아래 할당량).
- 채점: 기존 채점기(규칙 우선, 의미 항목만 sonnet 심사, 행당 심사 1회).
- 호출: 답 67회(wave 1 48회, 진단 1회, wave 2 18회, 인프라 재시도 0회), 심사 62회. 비용: claude 답 $3.74(haiku $0.15, opus $3.59), 심사 $0.86. codex·agy는 구독 토큰으로 USD가 없다.

## 칸별 결과
claude 최대 점수 = **83.2**(claude.cli:opus:on, 9문항). 6문항 기준으로는 80.8(claude.cli:haiku:on).

9문항(wave 1+2, agy는 6문항):

| 칸 | n 유효/제외 | acc | acc_nonlocal | 최대 점수 격차 | speed | 시간 중앙값 | 도구 호출 | 원격 호출 | 비용·토큰 | 원인 |
|---|---|---|---|---|---|---|---|---|---|---|
| claude haiku on | 9/0 | 82.6 | 78.7 | 0.6 | 82.7 | 20.0초 | 3.0 | 0.4 | $0.065 | ok 8, 스키마 재작성 1 |
| claude haiku off | 9/0 | 56.3 | 72.1 | 26.9 | 31.4 | 23.8초 | 7.0 | 5.6 | $0.086 | ok 8, 스키마 재작성 1 |
| claude opus on | 9/0 | 83.2 | 83.2 | 0.0 | 84.8 | 19.2초 | 2.6 | 0.6 | $1.90 | ok 9 |
| claude opus off | 9/0 | 51.5 | 70.8 | 31.7 | 38.4 | 24.6초 | 4.3 | 3.3 | $1.69 | ok 9 |
| codex 기본 on | 9/0 | 86.7 | 87.9 | −3.6 | 68.6 | 17.1초 | 3.3 | 0.9 | 128만 토큰 | ok 9 |
| codex 기본 off | 9/0 | 57.9 | 81.8 | 25.3 | 38.9 | 26.0초 | 4.8 | 3.4 | 172만 토큰 | ok 9 |
| agy 기본 on (6문항) | 6/0 | 89.2 | 87.6 | −6.0 | 35.5 | 90.9초 | 7.5 | 2.0 | 101만 토큰 | ok 6 |
| agy 기본 off (6문항) | 2/4 | 44.4 | 57.9 | 38.8 | 11.1 | 70.8초 | 10.0 | 7.5 | 28만 토큰 | 제공자 오류 4(할당량), ok 2 |

6문항(wave 1, 네 경로 모두 같은 문항): claude haiku on 80.8 / off 56.4, opus on 78.1 / off 50.4, codex on 87.3 / off 55.5, agy on 89.2 / off 44.4(유효 2).

- 로컬 누출(off 칸에서 로컬 도구나 사전 조회가 나온 행)은 모든 칸 0이다. on/off 요청 점검은 모든 칸에서 차이 있음(로컬 도구 29개, 서버 wowlocal, 시스템 프롬프트 10,320자 → 6,625자).
- [관찰] agy off는 세 번째 문항부터 결과가 `status=ERROR`, `error="Individual quota reached ... Resets in 160h..."`로 바로 끝났다(진단 1회로 원시 출력 확인). 어댑터가 이 결과를 `error`로만 넘겨 경로 상태의 `rate_limited`로 분류되지 않는다. 이후 agy 측정은 할당량이 풀릴 때까지 할 수 없다.

## 격차 분석
1. **로컬 DB on에서는 경로 간 acc 격차가 노이즈 안이다.** codex(86.7)와 agy(89.2, 6문항)는 claude 최대 점수 이상이다. 반복 1회이고 심사 편차가 문항당 최대 24점(README 관찰)이라 순위는 판정하지 않는다. on에서 수렴을 가로막는 것은 acc가 아니라 **agy의 속도**다(시간 중앙값 91초, 도구 호출 7.5회, speed 35.5. claude는 19~20초, 84 안팎).
2. **로컬 DB off는 모든 경로에서 25~32점 떨어진다.** 경로 간 차이보다 on/off 차이가 훨씬 크다. 떨어진 점수의 대부분은 로컬 도구를 요구하는 규칙 항목(needs_tools, local_* tool_call) 실패다. 이것을 뺀 acc_nonlocal 기준 남는 차이는 haiku 6.6, opus 12.4, codex 6.1점이다. 원격 호출은 0.4~0.9회에서 3.3~5.6회로 늘고 speed는 절반 이하가 된다.
3. off의 남는 차이(증거 접근): wowdb·웹으로 같은 사실을 찾지만 덜 정확하다. CQ-085(보스 목록)는 haiku off가 `no_fake_boss` 실패, codex off는 근거 비율 0. CQ-011(던전 레벨)은 세 경로 모두 `dungeon_level` 실패.
4. [관찰] off에서도 범주 하네스가 없는 로컬 도구 이름을 계속 지시한다. 12문항 중 10문항의 하네스 문구에 `local_dungeon`, `local_place`, `local_zone_quests` 등이 있고, 기본 시스템 프롬프트에도 `local_chain`이 한 번 남는다.

문항별 원인 분류(on, 클로드 최대 대비 떨어진 칸):

| 문항 | 떨어진 칸 | 원인 분류 | 내용 |
|---|---|---|---|
| RB-001, CQ-021 | 모든 칸 | 후처리 | 위치 토큰 항목(`ah_token`, `starter_token`)이 모든 경로에서 실패. 러너는 서비스의 autolink(본문 좌표→토큰)를 거치지 않는다. 경로 차이가 아니라 공통 천장 |
| CQ-021 | opus on, codex on | 도구 호출 불이행 | `local_quest`만 부르고 `local_find_text`/`local_search`를 건너뛰어 `find_quest` 실패 |
| CQ-039, CQ-013, CQ-005 | 대부분 on 칸 | 채점 설계 | needs에 web·wowdb·player_state가 있어 로컬로 충분히 답한 칸도 `needs_tools` 감점 |
| CQ-030 | haiku on, codex on | 모델 지식·증거 | 포에버 규칙 문장(`forever_rule`) 실패, 근거 비율 0(웹 근거를 줄로 잇지 못함) |
| CQ-011 | codex on | 형식 | 레벨 범위 출처 표기 판정 실패(`dungeon_level`) |
| 전 문항 | agy on | 시간 | 도구 호출이 많고(최대 13회) 문항당 40~146초 |
| CQ-017~CQ-005 | agy off | 제공자 오류 | 개인 할당량 소진(제외 처리) |

스키마 거부(schema reject)는 haiku 칸 각 1회뿐이고 답은 확정됐다. 시간 초과·멈춤은 0건이다.

## 수렴을 위한 개선 후보(구현하지 않음)
| 순위 | 후보 | 예상 이득 | 규모 |
|---|---|---|---|
| 1 | 시험 서비스·playground에서 데이터 팩을 풀어 로컬 DB를 켠 상태를 기본으로 보장(서비스 기동 시 wowlocal 없음을 경고·표시) | off에서 생기는 25~32점 하락 전체가 사라진다. 경로 간 차이보다 크다 | 작음(운영·점검) |
| 2 | off 변형 하네스: `local_mcp`가 없을 때 범주 하네스와 기본 프롬프트의 local_* 지시를 wowdb 대응 지시(get_entity·list_entities)로 바꾼다. on 프롬프트 바이트는 그대로 둔다 | off acc_nonlocal +3~6, 원격·턴 감소 [추정] | 작음~중간. off 요청만 달라져 on 앵커는 그대로지만 off 접두 캐시는 새로 생긴다 |
| 3 | agy 속도: 사전 조회 블록이 있을 때 같은 조회 반복을 줄이는 하네스 문구·도구 호출 상한, 무부분 출력 멈춤 한도(60초) 재검토 | agy speed 35→60대 [추정] | 중간 |
| 4 | agy 어댑터가 `Individual quota reached` 결과를 `rate_limited`로 분류(경로 상태·playground 표시) | 정확도 이득은 없음. 실패 사유가 사용자와 평가에 맞게 보인다 | 작음 |
| 5 | 퀘스트 찾기 하네스: 이름 질문은 `local_find_text`/`local_search`로 확인한 뒤 `local_quest`(opus·codex 불이행) | CQ-021류 +20점 | 작음 |
| 6 | 위치 토큰: 평가가 서비스 후처리(autolink)를 포함하도록 하거나 답 단계에서 토큰을 쓰게 한다 | 모든 경로 공통 천장 +5~15(해당 문항) | 작음~중간 |
| 7 | needs 재검토(CQ-039, CQ-013, CQ-005: 로컬로 충분한 문항의 web·wowdb 요구) | 천장 상승, 경로 비교의 노이즈 감소 | 작음(세트 판 갱신) |
| 8 | 수렴 판정 전에 on 칸을 반복 2~3회로 다시 재고, agy는 할당량이 풀린 뒤 wave 2·3과 off를 다시 잰다 | 판정 신뢰도 | 호출 약 60회 |

기존 번호(G1~G16, tool-audit 항목)와의 대응은 확인하지 않았다 [미검증].

## [미검증]
- codex·agy의 실제 모델 id(제공자 기본, 결과에 모델 이름을 남기지 않았다).
- 반복 1회라 칸 사이 3~6점 차이는 노이즈와 구별하지 못한다.
- RB-001의 검사 항목은 새로 썼고 채점 결과로 검증하지 않았다.
- agy off의 유효 2문항 acc는 표본이 너무 작다.
