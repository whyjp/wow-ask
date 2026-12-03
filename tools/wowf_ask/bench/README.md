# tools/wowf_ask/bench — LLM 제외 성능 측정

`docs/20-performance.md`의 근거 수치를 만드는 측정 스크립트다. 표준 라이브러리만 쓴다(선택: `lupa`가 있으면 Lua 적재 시간도 잰다). **claude CLI를 부르지 않고, 네트워크를 쓰지 않으며, 게임 폴더·`data/`·`dev/`에 쓰지 않는다.**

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
| `bench_addon.py` | C | `WowfAskData` 파일 크기·항목 수, 슬롯 Data.lua 크기, 폴링 스케줄과 슬롯 소비, 질의당 로그 바이트(pump), `WowfAskDB` 합성 크기, lupa 있으면 Lua 실행 시간 |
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
- 로컬 DB는 `file:...?mode=ro`로만 연다. 실행 중인 서비스(8777)에는 접속하지 않는다.
- 테스트 대상 코드가 기본 경로로 쓰는 곳: `claude_runner.sandbox_dir()`가 `%LOCALAPPDATA%` 아래 `wowf_ask/sandbox` 빈 폴더를 만들거나 연다(서비스가 원래 쓰는 작업 폴더, 가짜 popen 은 아무것도 쓰지 않는다). 2026-12-03 실행 뒤 `data/` 아래 바뀐 파일은 0개였다.
- `lupa`는 `pyproject.toml`의 `dev` 선택 의존성이다. 이 PC의 Python 3.13·3.11(uv)에는 없어 `bench_addon.lupa`는 `skipped`다.
- 원격 wowdb 이름 해석은 스텁 클라이언트가 즉시 실패시킨다(네트워크 없음). claude 호출은 합성 stream-json을 재생하는 가짜 popen으로 대신한다.
- 결과 JSON에는 저장소 상대 경로(`<TEMP>/…`로 바꿈)만 남기고, 질문 원문·캐릭터·계정 정보를 싣지 않는다. 평가 문항은 합성 질문이며 결과에는 집계만 남는다.
