# wask/executors/ — 실행기 어댑터

하네스(무엇을 물을지, 답을 어떻게 다듬을지)와 실행기(모델을 어떻게 돌릴지)를 가르는 경계 1의 실행기 쪽이다. 설계 근거는 `docs/36a-harness-executor.md`, 계약 문서의 현재 규칙은 `docs/11` 44절이다.

## 규칙

- 이 패키지는 하네스 모듈(`categories`, `prompts`, `answer_clean`, `entities`, `grounding`, `prefetch`, `service`, `claude_runner` 등)을 import 하지 않는다. `test_executor_boundary` 가 막는다.
- 하네스가 실행기에 주는 것은 `RunRequest`, `emit` 콜백, `CancelToken` 이고, 받는 것은 정규 이벤트와 `RunResult` 다. CLI 인자, 원시 이벤트 형식, 프로세스는 어댑터 안에서 끝난다.
- 시스템 프롬프트는 하네스가 조립한 문자열을 그대로 쓴다. 어댑터가 바이트를 바꾸면 프롬프트 접두 캐시가 깨진다.

## 파일

| 파일 | 내용 |
|---|---|
| `base.py` | `RunRequest`, `McpServer`, `CancelToken`, `RunResult`, `ErrorInfo`, `Capabilities`, `Executor` 프로토콜, 정규 이벤트 목록(모듈 docstring) |
| `claude_cli.py` | `ClaudeCliExecutor`(프로세스 생성, 줄 읽기, 정규 이벤트 emit, 결과 즉시 반환, 반환 뒤 정리), `RawEventParser`(원시 줄 → 정규 이벤트), `build_argv`(RunRequest → `claude -p` 인자), `claude_env`, `RunInstr`(기동·턴·MCP 계측), `UsageTally`(사용량·비용 추정), `kill_tree`, 정리 스레드 |

## 하네스 쪽 짝

| 파일 | 내용 |
|---|---|
| `prompts.py` | 시스템 프롬프트, 스키마, MCP 도구 이름 상수와 조립 함수(접두 캐시 해시의 대상) |
| `claude_runner.py` | 파사드: 질의 검증, 프롬프트 조립, `build_request` 와 `build_cmd*`(RunRequest 와 argv), `ask_stream`(실행기를 돌려 결과를 조립), 기존 이름 재내보내기 |
| `harness_run.py` | `RunCollector`(정규 이벤트로 증거·도구 수·부분 필드·거부된 시도 확정을 쌓는다), `StallWatch`(워치독을 보고 취소한다) |
| `harness_events.py` | 정규 이벤트 → 대시보드 이벤트 파생 |
| `answer_clean.py`, `entities.py` | 답 정리·확정·강등, 참조 엔티티 수집과 토큰 정리 |
| `watchdog.py` | `on_event`(정규 이벤트), `on_raw`(원시 줄 호환 입구) |

## 시험

| 시험 | 고정하는 것 |
|---|---|
| `test_prompt_hashes` | 프롬프트 상수, 스키마, 범주 하네스, 도구 정의의 바이트 |
| `test_argv_golden` | `claude` 로 나가는 인자 전체(조합 288개) |
| `test_rawloop_golden` | 원시 스트림 시나리오 17개의 `ask_stream` 결과, 이벤트 순서, 줄 선전달, 종료 호출 |
| `test_runner_facade` | `claude_runner` 의 공개 이름과 시그니처 |
| `test_executor_claude`, `test_executor_run` | 원시 줄 → 정규 이벤트 파생, 실행기의 흐름·취소·오류 |
| `test_executor_boundary` | 실행기 패키지의 의존 방향 |

알려진 미완: `service.py` 의 `_on_lines`(줄 먼저 쓰기)에 근거 없는 답의 강등 규칙이 인라인으로 한 곳 더 있고(`lacks_evidence` 를 쓰지 않는다), 서비스 `_accepts` 기능 감지와 평가 도구의 `StreamTap` 진단 클래스(`test_eval_harness` 가 쓴다)도 남아 있다.

골든 갱신은 의도한 변경일 때만 `WASK_UPDATE_GOLDEN=1 python -X utf8 <시험 파일>` 로 하고 이유를 커밋 메시지에 적는다.
