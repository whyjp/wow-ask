# 28. 하네스 라우팅과 도구 정의 캐시 원칙

도구 라우팅(어떤 질문에 어떤 도구를 먼저 쓰는가), 프롬프트 접두 캐시를 깨지 않는 규칙, 도구 응답 쪽 규칙을 적는다. 데이터 보강은 `docs/14`·`docs/30`이 다룬다.
표기: `[관찰]` 은 이 PC에서 확인한 값, `[미검증]` 은 추정이다.

## 1. 구조

| 층 | 위치 | 하는 일 |
|---|---|---|
| 범주 분류 | `wask/categories.py` | 키워드 점수로 quest/growth/gear/location/profession/reputation/situation 으로 분류한다(모델 호출 없음, 수 ms). 범주별 하네스 문단을 시스템 프롬프트 맨 끝에 붙인다 |
| 사전 조회 | `wask/prefetch.py` | 질문 속 확실한 이름을 어휘집으로 찾아 모델 전에 로컬·위키·상태 조회를 병렬 실행한다(예산 1.0초, 프롬프트 블록 6KB). 원격(wowdb, 웹)은 하지 않는다 |
| 도구 서버 | `local_mcp.py`(29개), `wiki_mcp.py`(3), `state_mcp.py`(6), `game_mcp.py`(4), wowdb 프록시(`wowdb_proxy_mcp.py`) | 로컬 DB, 위키, 플레이어 상태, 게임 API, 원격 DB |
| 안내문 | `wask/prompts.py` 의 `LOCAL_PROMPT`, `DEEP_POLICY_PROMPT`, `EVIDENCE_PROMPT`, `STATE_PROMPT` | "wowlocal 1순위, 모자랄 때만 wowdb·웹", 위치 질문 순서, 웹 탐색 정책 |
| 원격 폴백 | 프롬프트 규칙과 서비스 옵션 `--local-first` | 코드로 강제하는 것은 `--local-first`(로컬 우선 모드)뿐이다. 평가에서는 꺼져 있다 |

구조적 사실 `[관찰]`:

- Claude CLI는 `--allowedTools` 로 권한만 거른다. MCP 서버가 내놓는 도구 정의는 서버가 정한다. 그래서 "범주별로 도구 목록을 줄이기"는 서버 인자(`--tools`)로만 가능하고, 줄이면 범주마다 도구 정의가 달라져 캐시 접두가 갈라진다.
- 모델이 부를 첫 도구를 코드로 강제하는 수단은 없다. 코드가 선택을 대신하는 유일한 경로는 사전 조회(prefetch)다.
- 도구 정의와 시스템 프롬프트의 크기는 `tools/wowf_ask/bench/eval_prompt_size.py` 로 잰다. 상태 서버는 프로필이 있을 때만 붙으므로 도구 정의와 시스템 프롬프트가 그만큼 달라진다.

## 2. 캐시 접두 원칙

도구 정의 바이트와 시스템 프롬프트 접두가 바뀌면 프롬프트 접두 캐시가 무효가 된다. 그래서 다음을 지킨다.

- 기본 시스템 프롬프트를 늘리지 않는다. 가변부(범주 하네스)는 시스템 프롬프트 맨 끝에만 붙인다.
- `local_mcp.TOOLS` 의 기존 도구 설명·스키마·순서를 바꾸지 않는다. 새 도구는 `TOOLS` 맨 끝에만 붙인다. 앞 도구들의 접두 해시는 그대로이고 전체 해시만 바뀌며, 배포 뒤 첫 질의 한 번은 접두 캐시가 무효화된다.
- 범주별 도구 필터링은 하지 않는다(범주마다 접두가 갈라져 손해다).
- 해시는 시험이 고정한다: `test_prompt_hashes.py`(시스템 프롬프트와 도구 블록), `test_sells_list.py`(`TOOLS` 앞 부분과 전체의 sha256). 도구 설명을 바꾸는 변경은 이 시험의 기준값을 함께 고친다.

## 3. 결정적 시험

모델을 부르지 않는다. 둘 다 `tools/wowf_ask` 아래에 있다.

1. 조회 정답 세트 `bench/lookup_golden.json` 과 러너 `bench/lookup_golden.py`, 시험 `test_lookup_golden.py`.
   - 형식: `{id, q, tool, args, level?, expect: {...}}`. `expect` 는 `ids`(결과에 있어야 하는 spell_id 등), `first_id`, `absent_ids`, `fields`(경로: 값) 중 필요한 것만 쓴다.
   - 대상 DB 는 `data/db/local.sqlite` 다. 없으면 시험은 건너뛴다(skip). 합성 DB 로 도는 소형 세트는 항상 돈다.
   - 함정: 랭크(현재·다음 랭크, 레벨 경계), 동명 아이템, 델타 대 원본(퀘스트 origin), 진영(반대 진영 제외), 레벨 0 중복 사본, 이름 부분 일치 상한.
2. 라우팅 단위시험 `test_routing.py`: 질문과 상태에서 범주와 사전 조회 계획과 허용 도구가 기대와 같은지 본다. 개선하면 시험의 표와 기준값을 함께 고친다.

## 4. 도구 응답 쪽 규칙

- `local_ability(name)` 는 `rank_hint`(지금 쓸 최고 랭크, 다음 랭크 습득 레벨)를 준다. 레벨은 서버 인자 `--level` 이나 도구의 `level` 인자에서 받는다(`local_mcp.server_level`).
- 별칭(`NAME_ALIASES`)은 질문 전체가 키와 같을 때만 표준 이름으로 바꾼다. 정확·접두·부분 일치가 모두 0건일 때만 낱말 매칭(`match: token`)으로 찾는다.
