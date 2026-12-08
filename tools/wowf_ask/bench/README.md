# tools/wowf_ask/bench — LLM 제외 성능 측정

`docs/20-performance.md`의 근거 수치를 만드는 측정 스크립트다. 표준 라이브러리만 쓴다. **claude CLI를 부르지 않고, 네트워크를 쓰지 않으며, 게임 폴더·`data/`·`dev/`에 쓰지 않는다.**

## 실행
```
python -X utf8 tools/wowf_ask/bench/run_all.py            # 전체(약 1~3분), 결과 docs/results/performance/*.json
python -X utf8 tools/wowf_ask/bench/run_all.py --quick    # 반복을 줄인 빠른 실행
python -X utf8 tools/wowf_ask/bench/bench_service.py --only service_e2e,slots   # 항목 일부만
```
공통 인자: `--out <폴더>`(기본 `docs/results/performance`), `--n <반복>`, `--quick`.

| 스크립트 | 범위(문서 절) | 내용 |
|---|---|---|
| `bench_service.py` | A, E | 프레임 파서, 로그 tail 폴링, 질의 수신→spawn 직전(검증·캐시 키·사전 조회·명령 구성), 합성 stream-json 처리, **서비스 e2e**(가짜 popen, LLM 0초), `_finalize`·근거 검증·슬롯 쓰기·캐시 쓰기·스레드 기록 구간, SSE 직렬화, JSON |
| `bench_spawn.py` | A, 2 | `python -c pass`, `node -e 0`(CLI 런타임 하한 대리), MCP 서버 4종 기동→initialize→tools/list→tools/call, 4개 병렬 기동, 상주 stdio 왕복 vs 프로세스 안 `handle()` |
| `bench_db.py` | B, 4 | wowlocal 대표 호출 20종(웜 p50/p95, 실행 SQL 수, `EXPLAIN QUERY PLAN`의 SCAN/SEARCH), 새 프로세스 첫 호출, 연결 비용, FTS5 trigram vs LIKE, 어휘 적재 vs pickle/marshal, 위키 BM25 합성 1k/10k 청크, 위키 서명(stat) 비용 |
| `bench_addon.py` | C | 슬롯 Data.lua 크기, 폴링 스케줄과 슬롯 소비, 질의당 로그 바이트(pump), `WowAskDB` 합성 크기, 애드온 Lua 파일 크기 |
| `bench_sources.py` | D, 5 | 평가 기록의 도구별 호출 수·출처 비율·경로별 e2e, CQ 198개 coverage·원천, `costs.jsonl` 집계(질의 원문 없음) |
| `run_all.py` | — | 위 다섯 개를 별도 프로세스로 실행, `summary.json` |

## 결과 해석
- 모든 시간은 ms, `{n, p50, p95, mean, min, max}`. 마이크로 연산은 수백 회, 프로세스 기동은 10~30회 반복한다. n이 작으면 p95는 사실상 최댓값이다.
- `service.results.service_e2e.q_to_final_ok_visible`이 **LLM 시간 0일 때 백엔드가 더하는 지연**이다(로그 tail 대기 + 처리 + 슬롯 48칸 쓰기). 여기에 claude CLI 기동(이전 실측 3.0초)과 애드온 폴링 대기(평균 2초)가 따로 더해진다.
- `db.results.tools.cases.*.sql_statements`가 크면 N+1 조회다(예: `local_place`).
- 콜드 캐시: OS 파일 캐시는 재부팅 없이 비울 수 없어 "새 프로세스 첫 호출"로 대신했다. 디스크 콜드가 아니다.
- 이 PC의 실시간 백신 검사가 "쓰기 직후 열기"에 수 ms를 더할 수 있다(`tail.poll_one_line`, `slots.write_then_read_visible_ms`). 원인 분리는 하지 않았다.

## 읽기 전용 보장
- 쓰기는 `_common.scratch()`가 만든 시스템 TEMP 아래 `wowf_bench_*` 임시 폴더와 `--out` 폴더뿐이다. 실행이 끝나면 임시 폴더를 지운다.
- `_common.guard_write()`가 저장소 `data/`, `dev/`, 게임 루트(`WOWF_GAME_ROOT` 또는 `C:\World of Warcraft\_forever_`) 아래 경로를 거부한다. 서비스·슬롯·캐시·스레드·프로필·RPC 경로를 모두 임시 폴더로 넘긴다(기본값 `SlotStore()`·`service.main()`·`make_rpc()`는 쓰지 않는다).
- 로컬 DB는 `file:...?mode=ro`로만 연다. 실행 중인 서비스에는 접속하지 않는다.
- 테스트 대상 코드가 기본 경로로 쓰는 곳: `claude_runner.sandbox_dir()`가 `%LOCALAPPDATA%` 아래 `wowf_ask/sandbox` 빈 폴더를 만들거나 연다(서비스가 원래 쓰는 작업 폴더, 가짜 popen 은 아무것도 쓰지 않는다). 2026-12-03 실행 뒤 `data/` 아래 바뀐 파일은 0개였다.
- 원격 wowdb 이름 해석은 스텁 클라이언트가 즉시 실패시킨다(네트워크 없음). claude 호출은 합성 stream-json을 재생하는 가짜 popen으로 대신한다.
- 결과 JSON에는 저장소 상대 경로(`<TEMP>/…`로 바꿈)만 남기고, 질문 원문·캐릭터·계정 정보를 싣지 않는다. 평가 문항은 합성 질문이며 결과에는 집계만 남는다.

---

# 역량 질문 평가와 힐클라임 (`eval_*.py`)

위의 LLM 제외 측정과 달리 이 도구들은 **실제 `claude -p`를 부른다**(비용이 든다). 역량 질문 세트(`eval_capability.json`, 없으면 합성 샘플 `eval_capability.sample.json`)를 깊은 답 파이프라인에 돌려 점수를 매기고, 실행 이력과 HTML 보고서를 만든다.

| 파일 | 역할 |
|---|---|
| `eval_run.py` | 러너. 문항마다 합성 상태를 격리된 임시 프로필로 넣고 `claude_runner.ask(tier="deep")`를 직접 부른다. 결과 `<평가 루트>/<tag>/results.json` |
| `eval_score.py` | 채점기. 결정적 검사 + LLM 심사. `scores.json`, 이력 `history.jsonl`, 커밋용 요약 `docs/results/eval/history.md` |
| `eval_report_html.py` | 단일 정적 HTML 보고서 `<평가 루트>/report.html`(커밋하지 않는다) |
| `eval_state.py` | 합성 상태 → 임시 프로필(`profiles.ProfileStore.apply_part`), `meta`, `state_index`, MCP 구성 |
| `eval_common.py` | 경로, 세트 어댑터(필드 이름 차이 흡수), dev/holdout 분할, 쓰기 보호 |
| `eval_matrix.py` | 경로×로컬DB 행렬: 칸(경로:모델:on/off)마다 러너·채점을 돌리고 acc·speed·원인·claude 최대 점수 격차를 모은다(아래 절) |

## 사용법
```
# 비용·시간 추정만(claude 0회). 지난 실행의 문항당 중앙값을 쓰고, 없으면 기본값
python -X utf8 tools/wowf_ask/bench/eval_run.py --dry-run
# 실행 + 채점 + 이력
python -X utf8 tools/wowf_ask/bench/eval_run.py --tag base-01 --split all --jobs 2 --budget-usd 1.0 --note "기준선" --score
# 채점만 다시(심사 결과는 캐시에서 재사용, 비용 0), 재심사 일관성 확인(캐시 우회, 심사 비용 한 번 더)
python -X utf8 tools/wowf_ask/bench/eval_score.py --tag base-01 [--consistency] [--budget-usd 0.5]
python -X utf8 tools/wowf_ask/bench/eval_score.py --history-md
python -X utf8 tools/wowf_ask/bench/eval_report_html.py [--with-answers] [--baseline base-01]
```
러너 인자: `--ids CQ-001,CQ-002`, `--category quest,other`(`other:*`는 `other`로 묶는다), `--split dev|holdout|all`, `--repeat N`, `--budget-usd`(답 비용 누적 상한, 넘으면 남은 문항을 `budget`으로 건너뜀), `--tag`, `--note`, `--jobs`(기본 2, 상한 3), `--model`, `--timeout`(기본 `service.HARD_CAP`), `--db`, `--wiki-dir`, `--eval-root`, `--no-prefetch`, `--force`.

- **평가 루트**: `--eval-root` > 환경변수 `WOWF_EVAL_ROOT` > 본 저장소(git 공통 디렉터리의 부모) `data/ask/eval/`. 결과 폴더(`<tag>/`)에는 질문과 답 원문, 도구 본문이 들어가므로 루트가 저장소 안이면 gitignore 대상인 `data/` 아래만 허용한다(밖이면 러너가 거부).
- **동시 실행**: 여러 에이전트가 같은 루트에 써도 된다. `history.jsonl`과 `judge_cache.jsonl`은 `<파일>.lock` 잠금 안에서 한 줄씩 추가만 하고(기존 줄을 다시 쓰지 않음), 읽을 때 tag마다 마지막 줄을 쓴다. 120초 넘은 잠금은 죽은 프로세스의 것으로 보고 지운다. 실행 폴더는 tag별이라 겹치지 않는다(같은 tag는 `--force` 없이 거부).
- **키**: 결과와 이력의 문항 키는 세트 접두를 붙인다(`cap:CQ-001`, 샘플은 `cap-sample:SQ-001`). 온톨로지 CQ-001~198과 이름이 겹치지 않게 하려는 것이다. `--ids`는 `CQ-001`과 `cap:CQ-001`을 모두 받는다. dev/holdout 분할은 접두 없는 id로 계산한다. 워크트리마다 이력이 흩어지지 않게 기본값이 본 저장소다. 쓰기는 이 폴더와 `docs/results/eval/`만 허용한다(`eval_common.guard_eval_write`).
- **로컬 DB**: 워크트리에는 `data/`가 없으므로 기본으로 본 저장소 `data/db/local.sqlite`를 읽기 전용으로 쓴다. DB나 위키가 없으면 러너는 시작하지 않는다(wowlocal 없이 잰 기준선은 의미가 없다).

## 상태 주입과 격리
- 문항·반복마다 시스템 TEMP 아래 `wowf_eval_*` 새 폴더를 만들고 `ProfileStore.apply_part`(애드온 STATE 조각과 같은 형식)로 `<pid>.json`을 쓴다. pid는 문항 id와 반복 번호의 해시. 끝나면 지운다. `data/ask/profiles`, SavedVariables, 서비스는 읽지도 쓰지도 않는다.
- 서비스와 같은 연결: `wowfstate`(`--profile`, `--wants` 모두 임시), `wowlocal`(`--db --faction --race --class --profile`), `wowwiki`. 진행 중 퀘스트는 `meta.quests`(=`[진행 중 퀘스트]` 블록)에도, 미사용 특성 포인트와 트리는 `meta.talents`, `meta.spec`에도 넣는다. 전문기술은 `meta.profs`.
- `<...러너가 채움>` 자리표시는 로컬 DB에서 고정 순서로 채운다: 퀘스트는 `local_zone_quests`(현재 지역, 레벨)의 주요 퀘스트 중 선행이 막히지 않은 것, 장비는 `items` 표에서 조건(요구 레벨대, 무기/방어구)에 맞는 가장 작은 id. 특성 요약(`spent`, `unused`)은 `local_talent` 노드에 위 줄부터 선행과 필요 포인트를 지키며 배분한다. 채우지 못하면 그 문항은 `state:` 사유로 건너뛴다(빈 상태로 돌리지 않는다). 채운 상태는 `results.json`의 `state`에 남는다.
- 실행 전에 같은 프로필로 wowlocal을 프로세스 안에서 불러(비용 0) 특성 포인트와 완료 목록이 읽히는지 확인한다(`state_verify`).
- 캐시는 없다: 서비스를 거치지 않으므로 캐시 계층 자체가 빠진다.

**한계**: 서비스를 거치지 않으므로 `service.py`의 salvage(멈춤 뒤 수집 자료로 답), 근거 기반 conf 강등, autolink(본문 좌표 정리, 참조)는 점수에 들어가지 않는다. `service.py`만 바꾼 개선은 이 점수로 움직이지 않는다. 게임 RPC(wowgame)도 붙이지 않는다(rpc_off와 같은 상태).

## 점수(문항·반복 하나, 0~100)
총점 = (60·C + 15·G + 10·F + 10·L·C + 5·K·C) / (100 − G가 없으면 15) × 100

| 기호 | 배점 | 내용 |
|---|---|---|
| C | 60 | 검증 항목 통과율. 문항 `checks` + 자동 항목(`needs_tools`: needs의 도구를 불렀는지, `gate_rule`: 선행이 막힌 퀘스트를 선행 언급 없이 권했는지). pass 1, unclear 0.5, fail 0 |
| G | 15 | 근거 비율(`grounding.grade`의 ratio). 판정할 문장이 없으면(None) 이 15점을 빼고 다시 정규화 |
| F | 10 | 형식 규칙 통과율: 줄 수 1~16·줄 길이, 토큰 문법과 토큰 뒤 조사, 본문 좌표(`autolink.strip_plain_coords` 기준), 출처 없는 단정 표현(무조건, 최적 등, 웹·위키 호출이나 sources가 없을 때), 전체 4000자 |
| L | 10 | 지연 구간(러너 벽시계): ≤20초 1.0, ≤30초 0.8, ≤45초 0.6, ≤60초 0.4, ≤90초 0.2, 그 위 0. **C를 곱한다** |
| K | 5 | 비용 구간(답 1회): ≤$0.02 1.0, ≤$0.04 0.8, ≤$0.06 0.6, ≤$0.10 0.4, ≤$0.15 0.2. **C를 곱한다** |

- 오류·시간 초과는 0점. 상태를 준비하지 못해 건너뛴 문항은 평균에서 뺀다. 지연·비용에 C를 곱하는 이유: 도구 없이 빨리 포기하는 답이 25점을 먼저 얻지 않게.
- `checks.type` 12종의 채점 경로(`eval_score.CHECK_ROUTE`):

| 유형 | 경로 | 방법 |
|---|---|---|
| `category` | 규칙 | 러너 결과의 분류(`plan.categories`)가 비지 않으면 통과 |
| `tool_call` | 규칙 → 심사 | 설명에 적힌 도구를 안 불렀으면 fail, 불렀으면 설명의 나머지를 심사 |
| `gate` | 규칙 → 심사 | 도구가 선행 미충족이라고 한 퀘스트를 선행 언급 없이 권했으면 fail(`gate_rule`), 아니면 심사(심사에 선행 미충족 목록을 준다). 막힌 퀘스트가 없으면 심사만 |
| `level_fit`, `faction_fit`, `state_first`, `provenance`, `conflict`, `no_unsupported_claim`, `clarify`, `scope`, `alias` | 심사 | 질문, 캐릭터와 상태, 답, 부른 도구, 선행 미충족 목록을 보고 판정 |

  문항에 `gate` 항목이 없어도 막힌 퀘스트가 있으면 자동 항목 `gate_rule`을 넣는다. `needs_tools`는 모든 문항에 자동으로 들어간다.
- 검사 순서: `tool_call` 항목은 설명에 적힌 도구(local_*, wiki_*, player_state, WebSearch/WebFetch)를 불렀는지 규칙으로 먼저 보고, 안 불렀으면 심사 없이 fail, 불렀으면 설명의 나머지를 심사가 본다(`rule+judge`). 도구 이름이 없는 항목과 다른 유형은 심사만 본다. 사전 조회(`prefetch.*`)도 호출로 센다. `needs`의 `alias:*`와 `player_state:level,zone,class`처럼 `[캐릭터]`로 주는 값은 도구 요구로 보지 않는다. `player_state:quests`는 `[진행 중 퀘스트]` 블록으로 이미 주므로 요구하지 않고, `player_state:talents`는 `local_talent`(프로필로 현재 랭크를 줌), `player_state:quests_done`은 `local_zone_quests`/`local_quest`/`local_chain`(선행 대조)을 불러도 충족으로 본다.
- `gate_rule`은 퀘스트 도구(local_zone_quests, local_quest, local_chain) 결과에서 선행 미충족(`reason=prereq` 또는 `blocked_by`)인 퀘스트만 본다. 러너가 자르기 전 전체 본문에서 뽑아 `blocked_quests`로 남긴다. 근거 검증(G)도 자르기 전 본문으로 계산한다(결과 파일의 본문은 12KB로 자른다).
- LLM 심사: `claude -p --model sonnet`, 도구·MCP 없음, JSON 스키마 출력. 입력은 질문, 캐릭터와 채운 상태, 답 줄(토큰을 이름으로 풀어서), conf/src/출처/주의사항, 부른 도구 이름, 심사할 항목뿐이다. 세트의 `note`, `expected_gap`, `basis`, `source`는 넣지 않는다. pass는 답을 인용할 수 있을 때만, 판단 불가면 unclear. 심사 자체가 실패하면 그 항목은 통과율에서 빼고(답의 잘못이 아님) 모두 실패하면 그 행을 건너뛴다. 심사 결과는 `<평가 루트>/judge_cache.jsonl`에 (프롬프트 판, 모델, 입력) 해시로 캐시한다.
- 기준선: 필터 없는 첫 전체 실행(`--split all`, `--ids`/`--category` 없음). 없으면 첫 실행. 보고서의 문항별 "최근"은 그 문항이 들어간 가장 최근 실행이다(holdout만 돌린 뒤에도 dev 문항 점수가 비지 않는다).
- 집계: 반복을 합친 문항 평균 → 전체, dev, holdout, 범주(`other:*`는 `other`), 난이도별 평균. 반복 표준편차 평균(`repeat_sd_mean`)도 낸다.
- 이력 행에는 세트 해시, 채점기 판, 심사 모델, 커밋, dirty 여부가 들어간다. 기준선(첫 행)과 이 셋이 다르면 history.md와 보고서에 비교 불가(≠) 표시가 붙는다.

## 인프라 오류와 재시도
여러 에이전트가 동시에 `claude -p`, DB 빌드, 전체 시험을 돌리면 CLI 기동이 늦어져, 답을 쓰기 전에 모델 단계 멈춤 한도(25초)에 걸릴 수 있다. [관찰] `iter-01`에서는 50문항 중 25문항이 이렇게 0점이 됐고, 같은 문항을 혼자 다시 돌리면 정상이었다. 그래서 다음 조건을 모두 만족하는 실패를 답 품질이 아닌 **인프라 오류**로 본다(`eval_common.is_infra_error`): `error == "stalled"`, `stalled.phase == "model"`, `first_output` 마크 없음, 비용 없음. 도구 단계 멈춤이나 첫 출력 뒤의 멈춤, 시간 초과는 여기에 들지 않는다. 러너는 인프라 오류가 난 문항만 7초 쉬었다가 최대 `--retry-infra`번(기본 2) 다시 돌린다. 재시도는 프로세스 안에서 한 번에 하나씩(직렬) 돈다. 재시도 비용도 `--budget-usd`에 들어가고, 결과에는 `infra_retries`가 남는다. 재시도한 뒤에도 인프라 오류인 문항은 0점으로 넣지 않고 `infra_error: true`로 평균(전체, dev, holdout, 범주)에서 뺀다. 채점기는 "인프라 오류 제외 N문항, 평균은 n=M 기준"을 크게 찍는다. 이렇게 뺀 문항이 전체의 10%를 넘으면 그 실행의 이력 줄에 `invalid: true`를 붙인다. history.md와 보고서에는 "무효(환경 오류 다수)"로 보이고, 기준선으로도 쓰지 않는다. 이 플래그가 없던 옛 결과도 다시 채점하면 같은 규칙으로 분류된다. 실행 전에는 떠 있는 claude 프로세스 수와 CPU 사용률을 한 줄로 찍는다. claude가 6개 이상이거나 CPU가 85% 이상이면 경고만 내고 실행은 계속한다(`--no-load-probe`로 건너뜀).

## 두 축: 정합성(acc)과 속도(speed)
총점(`total`)은 호환을 위해 남기지만, 비교와 채택은 **acc**와 **speed** 두 열로 한다. 두 축은 `scores.json`(행, 문항), 이력, history.md, 요약(전체, dev, holdout, 범주, 난이도)에 모두 따로 나온다.

- **acc** = (60·C + 15·G + 10·F) / (85, G가 없으면 70) × 100. C, G, F 정의는 위 점수 표와 같다.
- **speed** = 100 × (0.40·T + 0.20·F′ + 0.25·R + 0.15·Y) × min(1, C / 0.5). 오류 답은 0점이다. 검증 통과율이 0.5보다 낮으면 그만큼 깎으므로, 빨리 포기한 답은 speed를 얻지 못한다. 구현은 `eval_speed.py`에 있다.

| 기호 | 비중 | 구간(이하 → 점수) |
|---|---|---|
| T 전체 시간(러너 벽시계) | 0.40 | 15초 1.0, 25초 0.8, 35초 0.6, 50초 0.4, 75초 0.2, 그 위 0 |
| F′ 답 작성 시작(첫 `compose_start` 마크, `timing.lines_ms`가 있으면 그 값) | 0.20 | 8초 1.0, 12초 0.8, 18초 0.6, 25초 0.4, 35초 0.2 |
| R 원격 호출 수(웹 + wowdb) | 0.25 | 0회 1.0, 1회 0.7, 2회 0.5, 4회 0.3, 6회 0.15, 그 위 0 |
| Y 재시도 | 0.15 | 0.7 × 스키마 재작성(0회 1.0, 1회 0.5, 2회 이상 0) + 0.3 × 턴 수(4 이하 1.0, 6 이하 0.7, 8 이하 0.4, 12 이하 0.1) |

절차 지표(문항별 열, 요약에는 평균이나 비율)는 다음과 같다.
- `remote_web`: WebSearch와 WebFetch 호출 수. `remote_wowdb`: `mcp__wowdb__*` 호출 수. `remote_total`은 둘의 합이다. 게임 RPC(`mcp__wowgame__*`)는 원격으로 세지 않고 `game_rpc`에 따로 둔다.
- `local_only`: 원격 호출이 0번이고 needs의 도구를 모두 부른 문항.
- `avoidable_remote`: `expected_gap`이 `none`이나 `data`인데 원격 호출을 한 문항. 로컬 데이터로 답해야 했는데 원격으로 간 경우로, **개선 대상 목록**이 된다. 요약에는 원격 호출이 많은 상위 10문항을 도구 이름, 인자 60자와 함께 찍는다.
- `schema_rejects`: 구조화 출력이 스키마 검증에 걸려 다시 쓴 횟수. 러너가 `StructuredOutput` 도구 결과의 오류를 세고, 평가는 러너 결과의 `timing.schema_rejects` 를 읽는다. 이 값이 없는 옛 결과는 `compose_start` 마크 수 − 1로 추정한다. `turns`는 모델 턴 수다. 인프라 재시도(`infra_retries`)는 따로 남기고 점수에는 넣지 않는다.
- `cache_hit_ratio` = cache_read / (cache_read + cache_creation + input). 평가는 러너 결과의 `timing.usage` 를 읽는다(최종 `result` 이벤트의 `usage`이고, 그 이벤트 없이 끝낸 실행은 메시지별 사용량 합계다). 이 기능 전에 만든 결과에는 값이 없다.

## 프롬프트 예산과 캐시
- `eval_prompt_size.py`는 `docs/results/eval/prompt-size.md`를 만든다. 시스템 프롬프트를 안정 접두와 가변 부분(저장 상태 안내, 범주 하네스)으로 나눠 범주별 글자 수와 어림 토큰 수를 잰다.
- `test_prompt_budget.py`는 세 가지를 본다. (a) 기본 시스템 프롬프트가 측정값(10,114자)의 110%를 넘으면 실패한다. (b) 같은 입력이면 같은 명령이 나오고 시각이나 무작위 값이 들어가지 않는다. (c) 안정 접두가 앞에, 범주 하네스가 맨 끝에 온다. **상한을 올리려면 `BASE_SYSTEM_CHARS`를 바꾸고, 커밋 메시지에 늘린 이유와 점수 효과(acc/speed 전후)를 적는다.**
- 알려진 위반이 하나 있어 expectedFailure로 걸어 두었다. 저장 상태가 있는 문항은 wowfstate 도구가 붙어 도구 정의가 달라진다. 그래서 상태 유무가 다른 질문끼리는 접두 캐시를 나눠 쓰지 못한다[추정]. 고치는 일은 별도 개선이다.
- 힐클라임에서는 기본 프롬프트를 늘리지 않는다. 지식은 로컬 DB와 위키에 넣고, 절차는 범주 하네스(맨 끝, 해당 범주에만 붙음)에 넣는다.

## dev/holdout 규칙
- 분할은 문항 id의 sha256으로 고정한다(약 70% dev, 30% holdout). 세트가 바뀌어도 같은 id는 같은 쪽에 남는다.
- 개선 작업 중에는 **dev만 들여다보고 dev로 반복**한다. holdout 문항의 답이나 채점 근거를 보고 프롬프트나 데이터를 고치지 않는다(그러면 holdout이 dev가 된다). holdout은 채택 판정 때만 돌린다.

## 힐클라임 규약(개선 에이전트)
개선 한 건 = **워크트리 브랜치 + 변경 요약 + dev 점수 전후 + holdout 점수 전후 + 비용**.
1. D: 워크트리에서 브랜치를 만든다(`D:/worktrees/wow-f/<name>`). 같은 평가 루트(기본값)를 쓴다.
2. 변경 전 기준: 가장 최근 채택 실행의 dev/holdout(history.md). 세트 해시·채점기 판이 같아야 비교한다.
3. 목적은 답은 내지만 원격 웹 검색이나 재시도가 필요한 문항(요약의 `avoidable_remote`와 원격 호출 상위)을 로컬 DB, 위키 데이터, 범주 하네스로 옮기는 것이다. 기본 프롬프트(안정 접두)는 늘리지 않는다.
4. 변경 뒤 `eval_run.py --split dev --tag <name>-dev --note "<무엇을 왜 바꿨나 한 줄>" --score`. 점수 변화가 노이즈보다 커야 개선으로 본다. 노이즈는 두 가지다: 답의 반복 편차(`--repeat 2~3`의 `repeat_sd_mean`)와 심사 편차. [관찰 2026-12-03] 같은 답을 캐시 없이 다시 심사했을 때 판정 6/8 일치, 문항 총점 차 평균 7.4점, 최대 24점(검증 항목이 1~2개인 문항에서 판정 하나가 바뀌면 크게 움직인다). 그래서 **세트 평균이 dev에서 3점 이상 오르고 범주 평균이 문항 1~2개의 판정 변화로만 설명되지 않을 때** 개선으로 본다. 기준선과 같은 심사 캐시를 쓰도록 평가 루트를 공유하면 바뀌지 않은 답은 같은 판정을 받는다.
5. dev가 올랐으면 `--split holdout --tag <name>-ho --note ... --score`.
6. **채택 규칙**(`eval_score.adopt_decision`, 아티팩트 판정도 같은 함수를 쓴다): (A) dev acc가 +3 이상 오르고, holdout acc가 떨어지지 않고, dev speed가 −3보다 나빠지지 않으면 채택한다. 또는 (B) dev speed가 +5 이상 오르고, dev acc가 −1 이상이며, holdout의 acc와 speed가 모두 떨어지지 않으면 채택한다. 그 밖에는 보류하고, holdout을 아직 재지 않았으면 판정 대기다. acc가 없는 옛 이력 줄은 총점으로 대신한다. **holdout이 떨어지면 채택하지 않는다.** dev만 오르고 holdout이 그대로면 노이즈 범위인지 확인하고 보고한다.
7. 보고: 변경 요약, dev와 holdout의 acc·speed 전후, 원격 호출 평균과 avoidable_remote 변화, 답·심사 비용, 범주별 변화, `eval_score.py --history-md`로 갱신한 history.md(점수와 `--note`만 담고 질문·답 원문은 없다).

## 비용 [관찰 2026-12-03]
- 난이도 1, 로컬 DB 중심 5문항: 답 $0.0334(문항당 $0.004~0.009, 8~26초), 심사(sonnet) $0.041(문항당 약 $0.008~0.012), 재심사 $0.020(일부 항목만 다시 심사).
- `--dry-run` 추정은 지난 실행 중앙값을 쓰므로, 웹 검색이 필요한 난이도 2~3 문항이 섞인 전체 세트에서는 실제보다 낮게 나올 수 있다[추정].

## 아티팩트 갱신 (`eval_artifact_export.py`)
힐클라임 대시보드(Claude 아티팩트 `역량 질문 힐클라임`, https://claude.ai/artifact/RGFBwAGbbB4LpYWSFWvdzd, 비공개)는 내보내기 파일 하나를 읽는다. 페이지(`files/index.html`, `files/app.js`)와 데이터셋 정의는 그대로 두고, **실행이 늘 때마다 파일만 새로 올리고 데이터셋 7개의 `source.url`과 `updated`만 바꾼다.**

- 파일: `<평가 루트>/artifact_export.json`(data/ 아래라 gitignore). 표 7개 `tables.{info, questions, checks, runs, groups, scores, check_results}` = `{columns, rows}`와 `meta`(스크립트 코드). 아티팩트를 열 수 있는 사람은 파일 전체를 읽으므로 필드는 허용 목록으로만 담는다: 질문 문구, 범주·난이도·분할, 필요 도구, 검증 항목 설명, 합성 상태 요약, 실행 메타(tag·날짜·커밋·note·평균·비용·시간), 문항 점수(C·G·F·L·K), 검증 항목 판정 id. 답 원문, 심사 인용·사유, 형식 위반 사유, 오류 원문, 세트의 note/basis, 상태의 퀘스트 id, 경로는 넣지 않는다(`test_eval_artifact_export.py`가 확인).
- 데이터셋 7개(`datasets/<표 이름>`)가 같은 파일을 가리키고, 페이지의 `dash.loader`가 각자 `answer.tables.<표 이름>`을 꺼낸다. 평균 차이, 최고 점수, 범주·항목 비교는 페이지의 `dash.calc`(summary, run_delta, q_compare, cat_compare, parts_compare)가 계산한다.
- 채택 판정(이력 표의 판정 열)은 내보내기에서 정한다: tag 끝의 `-dev`/`-ho`/`-holdout`을 뗀 이름으로 dev 실행과 holdout 실행을 묶고, 기준선(`eval_score.pick_baseline`)에서 출발해 dev가 직전 채택보다 3점 이상 오르고 holdout이 떨어지지 않으면 `채택`, 아니면 `보류`, holdout을 아직 안 쟀으면 `판정 대기`. 세트 해시·채점기 판·심사 모델이 기준선과 다르면 `비교 불가`, `--ids`/`--category` 실행은 `부분 실행`. 그래서 **개선 실행의 tag는 `<이름>-dev`, `<이름>-ho`로 짓는다.**

갱신 순서(채점과 `history.jsonl` 기록이 끝난 뒤, Claude 세션에서):
1. 내보내기: `python -X utf8 tools/wowf_ask/bench/eval_artifact_export.py` → `data/ask/eval/artifact_export.json`
2. 업로드: `Artifact` 도구 `action: "publish"`, `url: <아티팩트 url>`, `file_path: <1의 파일 절대 경로>`, `asset: true`. 결과의 `/_blob/<id>`를 적어 둔다(올릴 때마다 새 id가 생긴다).
3. 갱신 본문: `python -X utf8 tools/wowf_ask/bench/eval_artifact_export.py --patch <id>` → `data/ask/eval/artifact_dataset_patch.json`(`{source:{kind:"file", url:"/_blob/<id>", name, format:"json"}, updated:{at, by}}`). `<id>`는 32자 hex만 줘도 된다(Git Bash는 `/_blob/...`를 경로로 바꿔 버린다).
4. 버전 읽기: `ArtifactData` `action: "list"`, `collection: "datasets"`. 문서 7개의 `version`과 지금 `source.url`(6에서 지울 옛 id)을 본다.
5. 데이터셋 갱신: `ArtifactData` `action: "batch"`, `writes`에 7개 `{op:"update", collection:"datasets", doc_id:<info|questions|checks|runs|groups|scores|check_results>, if_version:<4의 version>, file_path:<3의 파일 절대 경로>}`. `update`는 병합이라 제목·설명은 남고 `source`와 `updated`만 바뀐다(`source.kind`가 같으므로 `set`이 필요 없다).
6. 옛 파일 지우기: 이전 `/_blob/<옛 id>`를 아무 데이터셋도 가리키지 않으면 `Artifact` `action: "delete"`, `url`, `path: <옛 id>`.
7. 확인: `ArtifactData` `get` `collection: "data/users/me"`, `doc_id: "check"`과 `doc_id: "runs"`. `check`는 누군가 대시보드를 열어 둔 동안만 생긴다(`passed`/`failed`, 안 열려 있으면 `Artifact` `action: "open"`으로 연다). `runs`는 문제가 있을 때만 있고, 표시 숫자와 데이터가 어긋난 표시(mark)도 여기에만 나온다. **실제 점수가 처음 들어간 갱신 뒤에는 반드시 `runs`를 읽는다**(빈 상태에서는 그리기 코드가 점수 행을 돌려 보지 못했다).

페이지를 고칠 때만 `files/index.html`, `files/app.js` 문서(`{text}`)를 다시 쓴다. 원본은 `bench/eval_artifact_page/`. 아티팩트 편집기에서 사람이 글을 고쳤을 수 있으니 고치기 전에 `ArtifactData get files/<이름>`으로 현재 판을 읽어 원본과 맞춘 뒤 고친다.

## 경로×로컬DB 행렬 (`eval_matrix.py`, `eval_route_matrix.json`)
같은 문항을 답 경로(`claude.cli`, `codex.cli`, `gemini.agy`)와 로컬 DB 도구(wowlocal) on/off 마다 돌려 acc와 speed를 나란히 본다. 목표는 세 경로가 claude 최대 점수(claude 칸 중 로컬 DB on의 최고 acc)에 수렴하는지, 로컬 DB가 꺼진 경우도 함께 검증하는 것이다. 결과는 `docs/results/eval/route-matrix.md`.

- 러너 인자(`eval_run.py`): `--route claude.cli|codex.cli|gemini.agy`(기본 claude.cli), `--local-db on|off`(기본 on), `--max-calls N`(답 호출 수 상한, 인프라 재시도 포함. codex·agy는 비용을 USD로 내지 않아 `--budget-usd`로 막을 수 없다), `--agy-adapter <agy_cli.py>`(agy 실행기 모듈 하나만 다른 체크아웃 파일로 바꿔 병합 전 수정을 잰다. 결과 메타에 파일 해시가 남는다).
- 기본 조합(claude.cli, on)은 이전과 같은 호출이다(`claude_runner.ask`, 실행기 주입 없음). 결과 메타에 새 키가 붙지 않는다.
- 다른 경로: 서비스와 같은 실행기(`ConnectRuntime.build_executor`)를 `claude_runner.ask(executor=…)`에 주입한다. 하네스 프롬프트 조립, 사전 조회, 실행기 능력 반영(`apply_caps`)은 서비스 경로와 같다. `--model`을 주지 않으면 제공자 기본 모델이다. 런타임의 쓰기는 임시 폴더로만 간다. 서비스는 격리 위반 뒤 경로를 막지만 평가에서는 그 문항의 오류로만 남기고 다음 문항을 막지 않는다.
- off: 서비스가 데이터 팩 없이 뜰 때처럼 wowlocal을 붙이지 않는다(`local_mcp=None`). 허용 도구에서 로컬 도구 29개와 `wowf_io_lookup`, 시스템 프롬프트의 로컬 안내(10,320자 → 6,625자), 사전 조회가 빠진다. 상태 자리표시 채우기와 근거 검증 어휘는 on/off 모두 같은 DB로 한다(짝 비교). on/off가 아닌 칸은 실행 전에 두 요청을 만들어 도구·서버·시스템 프롬프트가 실제로 다른지 확인하고(`meta.local_check`), 같으면 중단한다. off 행에는 로컬 도구·사전 조회 누출 목록(`local_leak`)이 남는다.
- 행렬: `eval_matrix.py run --name <이름> --wave N --eval-root <임시 폴더> --max-calls-total M [--cells 경로:모델|default:on|off,...]`. 기본 8칸(claude haiku·opus, codex·agy 제공자 기본, 각 on/off). 같은 (경로, 모델)의 on/off는 차례로, 다른 (경로, 모델)은 동시에 돈다. 채점은 `--no-history`(공유 이력을 건드리지 않는다). `eval_matrix.py report --name <이름> --eval-root <폴더> [--waves 1]`이 `<이름>-matrix.md/json`을 만든다.
- 집계 열: acc(유효 행 평균), acc_nonlocal(로컬 도구를 요구하는 규칙 항목, 즉 `needs_tools`와 설명에 local_*가 있는 tool_call을 뺀 acc. off 칸에서 구조적으로 못 얻는 점수를 덜어 본다), claude 최대 점수와의 격차, speed, 시간 중앙값, 도구 호출 평균, 원격 호출 평균, 비용(USD 또는 토큰 합), 답 호출 수, 원인 분포, 로컬 누출 행 수. 격리 위반·인증·실행 거부·제공자 오류(도구도 답도 없이 오류로 끝난 결과, 예: agy 개인 할당량 소진)는 acc 0으로 섞지 않고 `excluded`로 센다.
- 문항: `eval_route_matrix.json`은 dev 12문항이다. RB-001(오그리마 경매장 위치)은 새 문항이고 나머지는 `eval_capability.json` 문항을 그대로 옮겼다(`from`). `wave`는 호출 예산이 모자랄 때 먼저 끝낼 하위 집합 순서다(1: RB-001, CQ-021, CQ-017, CQ-039, CQ-013, CQ-005 / 2: CQ-011, CQ-085, CQ-030 / 3: CQ-014, CQ-029, CQ-032).

## 능력치 질문 회귀 세트 (`eval_int_stat.json`)
`--set tools/wowf_ask/bench/eval_int_stat.json` 로 돌린다(결과 키 접두 `eval_int_stat`). 문항 4개(지능 1포인트 질문 변형, 1턴 오해석 스레드 주입, 새 스레드 질문, '기능' 오타). 문항에 선택 필드 `thread`(서비스 `memory.assemble()` 결과와 같은 형식: `turns`, `entities`, `digest`, `unresolved`)를 두면 `eval_state.build` 가 질의의 `thread` 로 넣어 스레드 메모리가 새 질문의 해석을 굳히는지 본다. 질문 원문은 사용자 보고를 옮긴 합성 문항이고 캐릭터·계정 정보는 없다. 사실 근거는 `docs/14` 38절, 메모리 정책은 `docs/19` 5.9.
```
python -X utf8 tools/wowf_ask/bench/eval_run.py --set tools/wowf_ask/bench/eval_int_stat.json --tag int-stat-01 --jobs 2 --budget-usd 1.5 --eval-root <임시 폴더> --db <local.sqlite 경로> --score
```
`--eval-root` 를 임시 폴더로 주면 저장소 `data/` 를 쓰지 않는다(서비스에도 접속하지 않는다).

