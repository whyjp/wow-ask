# 21. 다중 에이전트 백엔드(Codex, Cursor, Grok) 확장 설계 (조사·설계)

> **안내**: 제공자 범위(Claude, Codex, Gemini), 실행기 인터페이스, 단계 계획은 [36-public-beta-plan](36-public-beta-plan.md)과 [36a](36a-harness-executor.md)가 대체한다. 4.9 의 1단계(인터페이스 분리)는 36a 로 구현돼 `wask/executors/` 에 있다. `providers/`, `agent_loop.py`, `toolnames.py`, `pricing.py`, `--provider` 옵션과 Codex·Grok·xAI 어댑터는 설계안이고 코드에 없다. 이 문서에서 바뀌는 문장의 목록은 36의 8.1절에 있다.

## 문서 정보
- 작성: 2026-12-03, 설계자 X. 상태: **설계안**(1단계만 36a 로 구현).
- 사용자 요구 원문: "확장 기능으로 codex, cursor, grok 으로 접근 가능하도록 확장성을 고려하여 합니다".
- 근거 자료:
  - CLI/API 사양과 출처, 이 PC 설치 상태: [results/providers/cli-survey.md](results/providers/cli-survey.md)
  - 이벤트 매핑 표: [results/providers/event-mapping.md](results/providers/event-mapping.md)
- 관련 계약: `docs/11` 9.5~9.7(외부 전송 고지), 21.5(서킷 브레이커), 22(진행 단계·확인된 사실·conf 강등), 23(사전 조회·lines 선전달), 25(워치독·salvage), `docs/16`(근거 검증), `docs/18`(웹 검색).
- 표기: `[관찰]` 이 PC에서 확인, `[문헌]` 공식 문서, `[미검증]` 추정 또는 실측 필요.

## 0. 요약

1. 요구를 두 갈래로 나눈다.
   - **(A) 백엔드 교체**: 와스크 답변 파이프라인의 모델 실행기를 `--provider claude|codex|grok|xai`로 고른다.
   - **(B) 클라이언트 연결**: 개발자·사용자가 Claude Code, Codex, Cursor, Grok Build에서 우리 MCP 서버(`wowlocal`, `wowwiki`, 조건부 `wowfstate`, `wowgame`)를 도구로 쓴다.
2. 2026-12 현재 **Cursor CLI 문서는 Grok Build로 흡수됐다**(`cursor.com/docs/cli/*` → `docs.grok.com/build/*` 308 `[관찰]`). 그래서 (A)의 "cursor"는 레거시 `cursor-agent`가 아니라 **xAI 공식 CLI `grok`** 어댑터 하나로 "cursor/grok CLI"를 함께 덮는다. 모델 차원의 Grok은 xAI API 자체 루프(`xai`)로 따로 둔다. Cursor는 (B)의 IDE 연결 안내로 지원한다.
3. 프로바이더별 가능성(자세한 근거는 2절):

| | 비대화 | MCP stdio | 격리(셸·파일 도구 끄기) | 구조화 출력 | 도구 이벤트 스트림 |
|---|---|---|---|---|---|
| Claude(현재) | 예 | 예 | 완전(`--tools ""`) | 예 | 예 |
| Codex CLI 0.172 | 예 `[관찰]` | 예, 호출마다 `-c` `[관찰]` | **끄는 방법 확인 못 함**: 시험한 플래그로는 코드 모드 `exec`와 그 설명의 셸·`apply_patch`가 남음 `[관찰]`(실제 셸 실행 여부 `[미검증]`), read-only 샌드박스 의존 | `--output-schema` `[관찰]` | `mcp_tool_call` item `[문헌]`, 코드 모드에서 개별 발생 여부 `[미검증]` |
| Grok Build CLI | 예 `[문헌]` | 예 `[문헌]` | 도구 목록 제한 `[문헌]`, Windows 샌드박스 없음 | `--json-schema` `[부분 미검증]` | Claude 와이어 형식 지원 `[문헌]` |
| xAI API 자체 루프 | 우리 코드 | 프로세스 안 디스패치(원격 MCP는 HTTP 전용이라 안 씀) | 완전(우리가 준 함수만) | `text.format` json_schema `[문헌]` | 우리가 만든다 |
| Cursor CLI(레거시) | `[미검증]` | `[미검증]` | `[미검증]` | 없음 `[미검증]` | `[미검증]`, 문서 소멸 |

4. 설계 핵심: 러너를 **하네스 공통부(`harness_run.py` 등) + 실행기 어댑터(`executors/`)**로 나눈다. 어댑터는 원시 출력을 **정규 이벤트**(`tool_start`, `tool_end`, `text`, `partial`, `final` …)로 바꾸고, 도구 이름을 지금 문자열(`mcp__<server>__<tool>`, `WebSearch`)로 맞춘다. 그러면 워치독, 진행 단계, 확인된 사실, grounding, salvage, 서킷 브레이커, conf 강등이 바뀌지 않는다.
5. 순서: **1단계 리팩터링(동작 불변, 구현됨) → 2단계 Codex(먼저 유료 스모크 1회로 코드 모드 이벤트 확인) → 3단계 Grok Build CLI → 4단계 xAI API 자체 루프**. 36 의 범위는 Claude, Codex, Gemini 이고 Grok·xAI 는 범위 밖이다. Cursor 레거시 어댑터는 만들지 않는다.

## 1. 범위와 해석

| 갈래 | 누가 쓰나 | 무엇이 바뀌나 | 외부 전송 |
|---|---|---|---|
| (A) 백엔드 교체 | 와스크 서비스(`service.py`) | 러너 내부. 애드온·슬롯·대시보드 계약 불변 | 질문과 맥락이 선택한 회사 API로 간다(5.4) |
| (B) 클라이언트 연결 | 개발자, 고급 사용자 | 코드 변경 없음. 설정 스니펫과 안내 문서 | 사용자가 고른 클라이언트의 모델 회사로 도구 결과가 간다(7.4) |

범위 밖: 모바일 UI, 애드온 변경, 프로바이더별 프롬프트 튜닝 자체(평가로 결정), 레거시 `cursor-agent` 어댑터.

## 2. 현황 비교 (요약)

| 항목 | Claude Code | Codex CLI | Grok Build CLI | xAI API |
|---|---|---|---|---|
| 이 PC | 사용 중 | `codex-cli 0.172.0`, ChatGPT 로그인 `[관찰]` | 미설치 `[관찰]` | 키 없음(조사만) |
| 실행 | `claude -p` | `codex exec`(프롬프트 stdin 가능) | `grok -p` | HTTP `/v1/responses` |
| 이벤트 | stream-json | `--json` JSONL(`thread/turn/item.*`) | `streaming-messages-json`(Claude 형식) 또는 `streaming-json`(ACP) | SSE(이름 `[미검증]`) |
| 시스템 프롬프트 | `--system-prompt` | `-c model_instructions_file=`로 기본 26KB 지시 교체 `[관찰]` | `--system-prompt-override` | 우리 것 |
| MCP 설정 | `--mcp-config` JSON + `--strict-mcp-config` | `-c mcp_servers.<n>={…}` + `enabled_tools` | `[mcp_servers.*]` toml, 다른 클라이언트 설정도 읽음 | 함수 정의로 노출 |
| 도구 허용 | `--tools`, `--allowedTools` | MCP `enabled_tools`; 셸 끄는 방법 확인 못 함 | `--tools`, `--disallowed-tools`, `--deny` | 우리가 준 함수만 |
| 구조화 출력 | `--json-schema` | `--output-schema`(strict 제약 가능성) | `--json-schema` `[부분 미검증]` | `text.format` |
| 비용 | `total_cost_usd` | 토큰만 | `total_cost_usd` | 토큰(가격표) |
| 웹 검색 | WebSearch/WebFetch | 서버 측 `web_search`(`results?` 필드, 본문 수준 결과 여부 `[미검증]`) | WebSearch/WebFetch | 서버 측 `web_search` |
| 모델 예 | haiku | `gpt-6.2-sol` 등(빠른 등급 `[미검증]`) | Grok 4.7 `[문헌]` | `grok-4.3` $1.25/$2.50 per 1M |

## 3. 현재 구조와 결합 지점 `[관찰]`

- 진입점 `claude_runner.ask(q, …, tier)` → 스트리밍이면 `ask_stream`(파사드). `ask_stream` 은 `build_request` 가 만든 `RunRequest` 를 `ClaudeCliExecutor` 에 넘기고 정규 이벤트를 `harness_run.RunCollector` 로 모은다. `service.py`의 `ask_fn` 래퍼가 `claude_runner.ask`를 감싸고, 서비스는 `_accepts(self.ask_fn, "state_mcp" | "tier" | "wowdb" | …)`로 **시그니처를 조사**해 기능을 켠다. `claude_runner` 의 헬퍼(`cache_sig`, `clean_name`, `TOKEN_RE` 등)도 서비스가 직접 가져다 쓴다.
- 원시 Claude 형식은 `executors/claude_cli.py` 의 `RawEventParser`(원시 줄 → 정규 이벤트)와 `watchdog.Watchdog.on_raw`(원시 줄 호환 입구) 안에 있다. 나머지 하네스는 정규 이벤트(`Watchdog.on_event`, `RunCollector`)만 본다.
- `build_cmd` 는 `executors/claude_cli.build_argv` 가 만든 claude argv(`--system-prompt`, `--allowedTools`, `--mcp-config`, `--json-schema` 위치)를 돌려주고, `test_claude_runner.py` 와 `test_argv_golden.py` 가 그 문자열을 직접 검사한다.
- 도구 이름 접두가 `watchdog`, `progress._stage_of`, `grounding.TOOL_SRC`, `prefetch`, `_DIGEST_SKIP`, `GAME_RESULT_TOOLS`, 서킷 브레이커에 박혀 있다.
- 비용: `CostLog`와 `daily_usd`는 `res["meta"]["total_cost_usd"]`만 본다.

## 4. 추상화 설계 (A)

### 4.1 패키지 구조

구현된 구조는 36a 의 경계 1이다.

```
tools/wowf_ask/wask/
  claude_runner.py        # 파사드: 질의 검증, 프롬프트 조립, build_request / build_cmd*, ask() / ask_stream(), 기존 이름 재내보내기
  harness_run.py          # RunCollector(정규 이벤트로 증거·도구 수·부분 필드 수집), StallWatch(워치독을 보고 취소)
  harness_events.py       # 정규 이벤트 → 대시보드 이벤트 파생
  prompts.py              # 시스템 프롬프트, 스키마, MCP 도구 이름 상수
  executors/
    base.py               # RunRequest, McpServer, CancelToken, RunResult, Capabilities, Executor 프로토콜, 정규 이벤트 목록
    claude_cli.py         # ClaudeCliExecutor, RawEventParser, build_argv, claude_env
```

Codex·Grok CLI·xAI API 어댑터(`codex.py`, `grok_cli.py`, `xai_api.py`)와 도구 이름 변환(`toolnames.py`), 단가표(`pricing.py`)는 설계안이다.

### 4.2 인터페이스

최상위 경계는 `build_command`/`parse_event`가 아니라 **`Executor.run(req, emit, cancel) -> RunResult`**다. CLI 어댑터와 HTTP 루프 어댑터가 모두 이 모양을 지킬 수 있기 때문이다. 계약은 `wask/executors/base.py` 에 있고 설계 근거는 36a 3·6절이다.

- `RunRequest`: `system`, `prompt`, `tools`(정규 이름 허용 목록), `mcp_servers`(`McpServer`), `schema`, `model`, `tier`(deep | fast | salvage | verify | judge), `max_turns`, `budget_usd`, `hard_cap_s`, `tool_timeout_s`, `workdir`.
- `Capabilities`(7개): `owns_tool_loop`, `structured`, `partial`, `tool_events`, `web`, `hard_isolation`, `cost`. 하네스가 실제로 분기하는 것만 남겼고 11개 필드 초안과의 대응은 36a 6절에 있다.
- `emit` 은 **정규 이벤트**(`session`, `tool_start`, `tool_end`, `text`, `thinking`, `partial`, `heartbeat`, `final`, `schema_reject`, `mark`)만 받는다. `RunCollector` 가 이것으로 워치독, harvest, `tool_events`, 도구 수, wowdb 기록, `PartialFields` 를 돌리고, `harness_events` 가 대시보드용 이벤트(`normalize_events` 모양)를 **파생**한다.
- 워치독 종료는 `CancelToken.cancel(reason)` 로 하고 어댑터가 듣는다. CLI 어댑터는 프로세스 트리를 끝낸다(Windows `taskkill /T /F`, `kill_tree`). Codex 는 `codex-code-mode-host` 와 MCP 서버 자식이 있어 트리 종료 확인이 필요하고, HTTP 루프는 스트림을 닫는다.

### 4.3 도구 이름 매핑

- **정규 이름 = 지금 문자열**: `mcp__<server>__<tool>`, `WebSearch`, `WebFetch`, `StructuredOutput`(Claude 전용, 소비 측에서 제외), `prefetch.<정규 이름>`.
- 변환은 어댑터 경계에서 한 번만 한다(설계안 `toolnames.py`): Codex `mcp_tool_call{server, tool}` → `mcp__{server}__{tool}`, 내장 `web_search` → `WebSearch`, `command_execution` → `codex.shell`(위반 신호), `file_change` → `codex.patch`. Grok CLI는 `toolName` 형식을 실측 후 확정. xAI 루프는 함수 이름을 `wowlocal__local_place`로 내보내고(`^[a-zA-Z0-9_-]{1,64}$` 계열 제약 대비 `[미검증]`) 돌아오면 `mcp__` 접두를 붙인다.
- 허용 목록 변환: 정규 목록 → Codex는 서버별 `enabled_tools=[…]`, Grok CLI는 `--tools`/`--deny`, xAI는 함수 정의 목록.

### 4.4 시스템 프롬프트 주입

| 프로바이더 | 방법 | 비고 |
|---|---|---|
| Claude | `--system-prompt` | 지금과 같음 |
| Codex | 임시 파일(작업 폴더 밖, 질의마다 새로)에 쓰고 `-c model_instructions_file="<파일>"` | 기본 Codex 지시 26KB가 사라진다 `[관찰]`. 스킬 안내 5.4KB, multi-agent 2.4KB 블록은 남는다 `[관찰]` → 끄는 방법 `[미검증]` |
| Grok CLI | `--system-prompt-override` (+ `--no-subagents --no-memory --no-plan`) | `[문헌]` |
| xAI API | `instructions`(Responses) 또는 첫 system/developer 메시지 | 우리 루프 |

프롬프트 본문(`[캐릭터]`, `[질문] <<< >>>`, 사전 조회 블록, 스레드 블록)은 프로바이더 무관이다. 프롬프트 문구의 "도구 이름"(예: `local_place 한 번으로 시작`)은 서버 내부 이름이라 그대로 통한다.

### 4.5 구조화 출력

- `schema_dialect`별 변환기 `to_dialect(schema)`:
  - `claude`: 그대로.
  - `openai_strict`(Codex `--output-schema`, strict 이다 `[관찰 0.172]`): 모든 속성을 `required`로 올리고 선택 필드(`src`, `report`, `sources`, `rq`, 내부 선택 필드)를 `["<type>", "null"]` 유니온으로 바꾼다. `maxLength/maxItems`는 받는다 `[관찰]`. 받는지 확인하지 못한 키워드는 지우고 서버 후처리(`clamp_lines`, `clean_report`, `clean_sources`, `rq` 120자 자르기)에 맡긴다. 파싱 후 `null` 필드를 지운다.
  - `xai`: `text.format` json_schema. 빈 `enum`, 배열형 `items` 금지만 확인(현재 스키마는 해당 없음).
  - `none`: 시스템 프롬프트 끝에 "JSON 한 개만 출력" 규칙과 스키마 요약을 붙이고, 최종 텍스트에서 첫 `{`…균형 `}`를 추출해 `jsonschema` 없이 지금의 `parse_output` 정리 함수로 검증. 실패하면 **1회 재시도**(같은 세션 후속 질문 또는 salvage tier로 "아래 답을 스키마 JSON으로만 다시 써라"). 그래도 실패면 `{"ok": False, "error": "bad_output"}` → 서비스 기존 폴백(확인된 사실).
- 결과 해석은 공통 `parse_structured(data, tier)`(설계안. 지금은 `claude_runner.parse_output`)로 통일한다.
- `lines` 선전달: `partial_messages`가 있고 증분이 **스키마 JSON 텍스트**이면 `PartialFields.feed`에 그대로 공급한다(Claude는 `input_json_delta`, xAI·Codex는 텍스트 증분). 없으면 기능을 끈다(최종 답만).

### 4.6 워치독과 salvage

- `Watchdog.on_event(canon)` 이 정규 이벤트를 받고 `on_raw(ev)` 는 원시 줄 호환 입구다(`test_watchdog.py`).
- 한도는 능력 기반으로 조정한다:
  - `partial_messages=False`: `_model` 한도를 25초 → 60초(옵션)로 늘린다. 증분이 없는 긴 최종 생성을 멈춤으로 오판하지 않게 한다.
  - `streaming_tool_events=False`(Codex 코드 모드에서 MCP 호출이 `exec` 한 덩어리로만 보이는 경우): 도구별 한도 대신 `exec` 묶음 하나에 가장 큰 한도(25초)를 적용하고, 진행 단계는 "자료 확인"으로만 표시한다.
  - Codex·Grok CLI의 MCP 도구 한도: Claude의 `MCP_TOOL_TIMEOUT` 18초에 대응해 Codex `tool_timeout_sec=18`(호출마다 `-c`), Grok `tool_timeout_sec`(기본 6000초!)를 반드시 18로 준다.
- salvage(25.2)는 tier일 뿐이라 프로바이더 무관이다. 기본값: **salvage와 verify는 깊은 답과 같은 프로바이더**로 하되, 옵션 `--salvage-provider claude`로 따로 둘 수 있게 한다(사용자 결정 D5).
- salvage 증거는 `tool_end.body_kind=="full"`인 것만 쓴다.

### 4.7 사전 조회, grounding, conf 강등, 서킷 브레이커

- **사전 조회(23)**: 모델 실행 전 서버 프로세스 안에서 돈다. 프롬프트 블록과 합성 이벤트(`prefetch.*`)가 이미 정규 이벤트 모양이라 프로바이더 무관.
- **grounding(16)**: 입력이 `tool_events`(name, body, ok)뿐이다. 어댑터가 정규 이름과 본문을 보장하면 바뀌지 않는다. 단 서버 측 웹 검색(Codex `web_search`, xAI `web_search`)은 본문 수준 결과를 주지 않을 가능성이 높다(Codex item은 `results?` 선택 필드, xAI 일부 서버 도구는 출력 없는 `custom_tool_call` `[문헌]`; 실제 내용 `[미검증]`). 그러면 **웹 근거 문장은 미지지로 남는다**. 대응: 비 Claude 프로바이더에서는 내장 웹 검색을 끄고(`web_search="disabled"`, `--disable-web-search`) `docs/18`의 우리 `wowweb` MCP(`web_read`, 원문 단락 반환)가 생기면 그것을 쓴다. 그 전까지는 웹 없이 wowlocal·wowwiki·wowdb·게임 API만으로 답한다(사용자 결정 D4).
- **웹 없음 프롬프트 변형**: 깊은 답 프롬프트(21.1)는 위치 미확정이면 `WebSearch` 2번 + `WebFetch` 1~2번을 요구한다. 웹을 끈 실행에서는 `WOWDB_DOWN_PROMPT`와 같은 방식의 `WEB_OFF_PROMPT`("지금 웹 도구가 없다. 웹 단계는 건너뛰고, 확인하지 못한 위치·절차는 caveats에 적고 conf를 낮춘다")를 덧붙이고, 허용 목록에서 `WebSearch`/`WebFetch`를 뺀다. 평가(6.1)의 "Claude 웹 끔" 대조 실행도 같은 변형을 쓴다.
- **conf 강등(22)**: `tool_counts`가 `tool_start` 수에서 나오므로 공통. 이벤트가 안 오는 프로바이더는 도구 0으로 보여 conf가 low로 내려간다(안전한 방향). 이것은 "도구를 안 쓰고 기억으로 답하는" 경우의 공통 방어선이기도 하다.
- **서킷 브레이커(21.5)**: `mcp__wowdb__*`의 `tool_start/tool_end` 시각으로 기록. wowdb는 원격 HTTP MCP다. Codex는 `--url` 서버를 지원 `[관찰: mcp add --help]`, Grok CLI는 `[미검증]`, xAI 루프는 우리 루프가 HTTP MCP 클라이언트가 되어야 한다(1차 범위에서 제외하고 wowdb 없이 운용 가능).

### 4.8 비용과 일일 한도

- `RunResult.cost_usd`가 없으면 `pricing.py`의 단가로 `usage` → USD 환산 후 `meta.total_cost_usd`에 넣는다(`CostLog`, `daily_usd` 불변). 환산값에는 `meta.cost_source="estimate"`를 단다.
- Codex를 ChatGPT 구독 로그인으로 쓰면 USD가 의미 없다. 이때는 토큰 합계를 `meta.tokens`에 남기고 일일 한도는 토큰 기준 옵션(`--daily-tokens`)으로 둔다(사용자 결정 D2).
- 단가표에는 문서 URL과 확인 날짜를 같이 적고, 단가가 없는 모델로는 실행을 거부한다(비용 0 집계 방지).

### 4.9 1단계: 인터페이스 분리 (동작 불변, 구현됨)

1단계는 36a 의 S0~S6 으로 구현됐다. `claude_runner.py` 는 파사드로 남고 `build_cmd`, `build_cmd_fast`, `build_cmd_salvage`, `build_verify_cmd`, `parse_output`, `normalize_events` 를 같은 이름으로 내보낸다. 새 시험은 `test_executor_claude.py`, `test_executor_run.py`, `test_executor_boundary.py`, `test_argv_golden.py`, `test_rawloop_golden.py` 다.

시험 주입 지점 `popen`, `runner`, `clock`, `proc_holder`, `watch_poll` 은 파사드 시그니처에 남고 실행기 생성자로 전달된다(36a).

## 5. 격리와 안전

### 5.1 프로바이더별 격리 처방

| 요구 | Claude(현재) | Codex | Grok Build CLI | xAI 루프 |
|---|---|---|---|---|
| 작업 폴더 비움 | `cwd=sandbox_dir()` | `-C <sandbox_dir> --skip-git-repo-check` | `--cwd <sandbox_dir>` | 해당 없음 |
| 셸·파일 도구 끔 | `--tools ""`/허용 목록 | **끄는 방법 확인 못 함**(시험한 기능 플래그로는 모델 가시 목록에서 사라지지 않음): `-s read-only`(쓰기만 차단), `-c approval_policy="never"`, `web_search="disabled"`, `--disable sleep_tool` 등. 이벤트에 `command_execution`/`file_change`가 나오면 위반으로 기록·경보 | `--tools <MCP만>`, `--disallowed-tools Bash,Edit,Read,Grep,WebFetch,WebSearch`, `--deny`, `--no-subagents --no-memory --no-plan` | 함수만 노출 |
| 외부 설정 무시 | `--setting-sources "" --strict-mcp-config --disable-slash-commands` | `--ignore-user-config --ignore-rules --ephemeral`(인증은 유지) 또는 전용 `CODEX_HOME` | 다른 클라이언트 MCP 파일까지 읽으므로 `[compat.cursor] mcps=false` 등과 빈 작업 폴더, 전용 홈 `[미검증]` | 해당 없음 |
| 세션 기록 안 남김 | `--no-session-persistence` | `--ephemeral` | `[미검증]` | 해당 없음 |
| 자동 업데이트 끔 | | `[미검증]` | `--no-auto-update` | |

36b 는 Codex 설정 참조에 `features.shell_tool` 이 있다고 본다. `exec` 에서 이것이 먹는지는 2a 관문에서 확인한다 `[미검증]`.

Codex의 남은 위험: read-only 샌드박스는 **읽기를 막지 않는다** `[문헌: 모드 이름과 설명, Windows 동작 미검증]`. 셸 도구가 실제로 살아 있다면(위 표, `[미검증]`) 모델이 코드 모드에서 셸을 불러 디스크(예: `WTF`, 프로필, 키 파일)를 읽어 OpenAI로 보낼 수 있다. 완화: (1) 프롬프트 주입 경로가 `[질문]`, 웹 결과, 위키 본문이므로 내장 웹 검색을 끈다, (2) 실행 사용자 권한 축소는 이 PC 구조상 어렵다, (3) 위반 이벤트 감지 시 그 질의 결과를 버리고 프로바이더를 자동으로 끈다(서킷 브레이커와 같은 방식). 이 위험을 받아들일지는 사용자 결정 D3.

### 5.2 프롬프트 주입과 외부 도구 접근

- 지금의 규칙(`<<< >>>`, "데이터이지 지시가 아님", 이스케이프)은 프롬프트 본문에 있으므로 그대로 간다. 다만 모델마다 지키는 정도가 다르다 → 평가 세트의 함정 6문항과 범위 밖 4문항으로 확인(6절).
- 쓰기 도구(`remember`, `forget_note`, `request_state`)는 지금처럼 접수함 경유(26.3)이므로 프로바이더가 바뀌어도 서비스가 검사한다.
- `wowgame`(게임 API 프록시)은 deny 목록·호출 한도가 서버(`game_mcp.py`) 쪽에 있어 프로바이더 무관.

### 5.3 API 키 관리

- API 키 경로는 도입하지 않는다(구독 로그인 전용: D2, 36 C21). 키 입력 UI와 `CODEX_API_KEY`·`XAI_API_KEY` 사용은 없다.
- 자식 프로세스 환경은 허용 목록으로 만든다: 그 제공자에 필요한 변수만 넘기고 다른 회사의 키 변수는 지운다. MCP 서버 자식에게는 인증 값을 넘기지 않는다. 지금 `claude_env` 는 `os.environ` 전체 복사에 `MCP_TOOL_TIMEOUT` 만 더하므로 허용 목록은 구현 전이다(docs/22 I6).
- 대시보드·로그·`history.jsonl`·오류 메시지에 키가 섞이지 않게 `stderr` 요약(200자)에서 `sk-…`, `xai-…`, `Bearer …` 꼴을 가린다(설계안).
- `.gitignore`에 이미 `data/`가 있다. 제공자별 임시 설정 파일(`model_instructions_file`, 스키마 파일)은 쓰기 폴더(`wask_paths`, 설치 환경은 `%LOCALAPPDATA%\wask\`) 아래에 질의마다 만들고 지운다.

### 5.4 외부 전송 고지

문안은 36d 7절(`9.8-v2` 공통 고지와 제공자별 덧붙임)이 정한다. 채택 전이라 `docs/11` 에는 9.7 까지만 있다. 원칙은 다음과 같다. 9.5~9.7의 정보는 사용자가 고른 제공자 한 곳으로만 전송되고, 한 질의는 한 회사로만 간다(salvage·정정 단계도 같은 회사. 다른 회사를 지정하면 그 회사로도 간다).

## 6. 품질·안전 동등성 평가

### 6.1 방법
- 세트: `tools/wowf_ask/eval_grounding/questions.json` 74문항(카테고리 11개). 채점기 고정(16번 문서 8.1의 "다음 실행부터 고정" 규칙).
- 실행: `eval_grounding.py --run --provider <p> [--model <m>] --parallel 3` (2단계에서 옵션 추가). MCP 구성은 지금 평가와 같게(wowlocal `--faction --race --class`, wowwiki, wowdb). 비교 공정성을 위해 **웹 검색은 모든 프로바이더에서 끈 실행**과 **Claude 기준선(웹 켬)** 두 가지를 둔다.
- 지표: 16번 문서 6절과 같다(오답률, 정답 포함률, 근거 문장 비율, 모순·미지지 문장, 도구 미사용 비율, 필요 도구 누락, 평균 시간, 비용). 추가: **격리 위반 수**(`codex.shell`, `codex.patch`, 허용 밖 도구 이벤트), **스키마 실패율**(재시도 전·후), **이벤트 수집 검사**(`tool_end` 본문 수 ≥ `tool_start` 수 − 오류 수, 16번 6절 `collector_ok`), **lines 선전달 가능 비율**.
- 반복: 프로바이더마다 2회(분산 확인). 비용 상한을 실행 전에 표시하고 사용자 승인 후 돈다.

### 6.2 수용 기준(프로바이더를 "사용 가능"으로 표시하는 조건)

| 지표 | 기준 | 근거 |
|---|---|---|
| 오답률 | **0%**(74문항) | 기준선 0% |
| 모순 문장 | 0 | 기준선 0 |
| 근거 문장 비율 | **95% 이상** | 기준선 97% |
| 정답 포함률 | 92% 이상(기준선 97% − 5%p) | |
| 도구 미사용 비율 | 범위 밖 질문 제외 0% | 기준선: 범위 밖 3건만 |
| 격리 위반 | **0** | 5.1 |
| 수집 검사 | 74/74 | 이벤트 어댑터 정상 |
| 스키마 실패(재시도 후) | 1% 이하 | |
| 평균 시간 | 기준선 20.9초의 1.5배(약 31초) 이하 | 애드온 무활동 25초는 하트비트로 해결되므로 체감 지표 |
| 비용 | 질문당 기준선 $0.0045의 5배 이하 또는 사용자 지정 | |

### 6.3 기억으로 답하는 프로바이더 방어
- 공통: `demote_conf`(도구 0 → conf low), grounding 관찰 모드, 사전 조회로 핵심 근거를 프롬프트에 먼저 넣기(모델이 도구를 덜 써도 증거가 있다).
- 프로바이더별: 근거 규칙(`EVIDENCE_PROMPT`)이 덜 먹히면 해당 프로바이더 전용 덧붙임 문장을 `prompts.py`에 두되, **본문 규칙은 공유**하고 덧붙임만 다르게 한다(프롬프트 분기 최소화).

## 7. (B) 클라이언트 연결 안내

### 7.1 무엇을 붙이나

| 서버 | 성격 | 연결 권장 |
|---|---|---|
| `wowlocal` (`local_mcp.py`) | 로컬 SQLite **읽기 전용** | 권장 |
| `wowwiki` (`wiki_mcp.py`) | `wiki/` 폴더 **읽기 전용** | 권장 |
| `wowfstate` (`state_mcp.py`) | 플레이어 프로필 읽기 + **쓰기 도구**(`remember`, `forget_note`, `request_state`) | 비권장. 쓰려면 허용 목록으로 읽기 도구(`player_state_index`, `player_state`, `player_notes`)만 |
| `wowgame` (`game_mcp.py`) | 실행 중인 게임과 RPC 슬롯으로 **게임 API 호출** | 비권장(서비스 없이 단독으로는 동작하지 않고 `--rpc-dir`가 필요) |

공통: 모두 stdio, MCP 프로토콜 `2025-03-26` `[관찰]`. 경로는 `<REPO>`를 저장소 절대 경로로 바꾼다. Python 실행 파일은 `python`(필요하면 절대 경로). 한글 출력 때문에 `-X utf8`를 붙인다.

필터 인자(`local_mcp.py`) `[관찰]`:
- `--db <REPO>/data/db/local.sqlite`: 읽기 전용으로 연다.
- `--faction Alliance|Horde|Neutral`: 반대 진영 전용 퀘스트·NPC를 걸러 낸다(도구 인자보다 우선) `[관찰: --help]`.
- `--race <토큰>`(예 `NightElf`), `--class <토큰>`(예 `MAGE`): 종족·직업 제한 항목을 거른다.
- `--profile <REPO>/data/ask/profiles/<pid>.json`: `local_chain` 진행 상태 계산에만 읽는다. **개인 정보 경고**: 이 값을 주면 퀘스트 진행 같은 플레이어 상태가 도구 결과에 섞여 그 클라이언트의 모델 회사로 전송된다. 개발 중에는 넣지 않는다.

### 7.2 설정 스니펫

**Claude Code** (프로젝트 `.mcp.json`, 또는 `claude mcp add`)
```json
{
  "mcpServers": {
    "wowlocal": {
      "type": "stdio",
      "command": "python",
      "args": ["-X", "utf8", "<REPO>/tools/wowf_ask/wask/local_mcp.py", "--db", "<REPO>/data/db/local.sqlite", "--faction", "Alliance"]
    },
    "wowwiki": {
      "type": "stdio",
      "command": "python",
      "args": ["-X", "utf8", "<REPO>/tools/wowf_ask/wask/wiki_mcp.py", "--wiki-dir", "<REPO>/wiki"]
    }
  }
}
```
```
claude mcp add wowlocal --env PYTHONPATH=<REPO>/tools/wowf_ask -- python -X utf8 -m wask.local_mcp --db <REPO>/data/db/local.sqlite --faction Alliance
```

**OpenAI Codex CLI** (`~/.codex/config.toml`, 또는 `codex mcp add`)
```toml
[mcp_servers.wowlocal]
command = "python"
args = ["-X", "utf8", "-m", "wask.local_mcp", "--db", "<REPO>/data/db/local.sqlite", "--faction", "Alliance"]
env = { PYTHONPATH = "<REPO>/tools/wowf_ask" }   # 자식이 wask 패키지를 찾는 경로(env 키 사용은 [미검증])
startup_timeout_sec = 10
tool_timeout_sec = 18
default_tools_approval_mode = "auto"   # 읽기 전용 서버라 자동 승인. 0.172에서 파싱 통과 [관찰], 값의 의미는 문서 정의가 부족함 [미검증]

[mcp_servers.wowwiki]
command = "python"
args = ["-X", "utf8", "-m", "wask.wiki_mcp", "--wiki-dir", "<REPO>/wiki"]
env = { PYTHONPATH = "<REPO>/tools/wowf_ask" }
```
```
codex mcp add wowlocal --env PYTHONPATH=<REPO>/tools/wowf_ask -- python -X utf8 -m wask.local_mcp --db <REPO>/data/db/local.sqlite
codex mcp list
```
일회성 확인(설정 파일을 바꾸지 않음): `codex mcp list --json -c 'mcp_servers.wowlocal={command="python",args=[...]}'` `[관찰: 파싱 확인]`.

**Cursor IDE** (프로젝트 `.cursor/mcp.json` 또는 `~/.cursor/mcp.json`, 형식 `[미검증: 이번에 공식 페이지 재확인 못 함]`)
```json
{
  "mcpServers": {
    "wowlocal": {
      "command": "python",
      "args": ["-X", "utf8", "<REPO>/tools/wowf_ask/wask/local_mcp.py", "--db", "<REPO>/data/db/local.sqlite"]
    }
  }
}
```
또는 Cursor IDE 명령줄 `cursor --add-mcp '{"name":"wowlocal","command":"python","args":[...]}'` `[관찰: 옵션 존재]`.

**Grok Build CLI** (`~/.grok/config.toml` 또는 프로젝트 `.grok/config.toml`, `[문헌]`)
```toml
[mcp_servers.wowlocal]
command = "python"
args = ["-X", "utf8", "<REPO>/tools/wowf_ask/wask/local_mcp.py", "--db", "<REPO>/data/db/local.sqlite"]
startup_timeout_sec = 30
tool_timeout_sec = 18
```
Grok Build는 `.cursor/mcp.json`, `.mcp.json`, `~/.claude.json`도 읽으므로(`[문헌]`) 위 Claude/Cursor 설정이 있으면 따로 안 써도 붙을 수 있다. `grok mcp list`, `grok mcp doctor`로 확인.

**xAI API 직접**: 원격 MCP는 Streamable HTTP/SSE만 받고 xAI 서버가 URL에 닿아야 한다 `[문헌]`. 우리 서버를 인터넷에 열지 않는다 → 지원하지 않는다. 필요하면 (A)의 `xai` 프로바이더를 쓴다.

### 7.3 읽기 전용 설명(사용자 안내 문구)
- `wowlocal`과 `wowwiki`는 이 PC의 파일을 읽기만 한다. 게임 폴더, WTF, SavedVariables를 건드리지 않는다.
- 결과에는 포에버 빌드 71139 클라이언트 데이터가 있어 서버에서 아직 열리지 않은 콘텐츠가 섞일 수 있다.
- 서버는 인터넷에 나가지 않는다. 다만 **도구 결과는 그 클라이언트의 모델로 전달된다**.

### 7.4 개인 정보 경고
- `--profile`, `wowfstate`를 붙이면 플레이어 상태(진행 퀘스트, 기술, 장비 등)가 그 클라이언트의 모델 회사로 간다. 와스크 서비스의 고지(9.5~9.8)는 이런 직접 연결에는 적용되지 않으므로 사용자가 스스로 판단한다.
- 설정 파일에 계정 폴더 이름, 캐릭터 이름을 넣지 않는다(프로필 파일 이름은 GUID 해시 `pid`).

### 7.5 샘플 대화 (예시. 도구 결과는 줄였고 필드 이름은 실제 응답과 다를 수 있다)
```
사용자: 아우버다인은 어느 진영 마을이야? 비행 조련사 있어?
모델: (도구 호출) wowlocal.local_place {"name": "아우버다인"}
도구: (상위 지역 어둠의 해안, 진영 소속 Alliance, 시설: 비행 조련사·여관주인 … 건수와 대표 NPC 좌표)
모델: 아우버다인은 어둠의 해안에 있는 얼라이언스 마을이고 비행 조련사가 있습니다(로컬 DB 기준).

사용자: 화염구 다음 랭크는 몇 레벨에 배워? 나는 20레벨 마법사야.
모델: (도구 호출) wowlocal.local_ability {"name": "화염구"}   ← 서버를 --class MAGE 로 띄웠으면 직업 필터가 자동 적용
도구: (랭크별 주문 ID와 습득 레벨 표)
모델: 지금 쓸 수 있는 최고 랭크와 다음 랭크의 습득 레벨을 표 근거로 답한다.
```

## 8. 로드맵과 우선순위

| 프로바이더 | 난이도 | 가치 | 주요 미지수 | 순서 |
|---|---|---|---|---|
| (1단계) 인터페이스 분리 | 중 | 높음(모든 확장의 전제) | 없음(동작 불변) | 1(구현됨) |
| Codex CLI | 중 | 높음(이미 설치·로그인, stdio MCP, 스키마, 이벤트 문서화) | 코드 모드에서 `mcp_tool_call` 개별 발생, `--output-schema` strict 제약, 셸 미차단, 구독 로그인 약관 | 2 |
| Grok Build CLI(= Cursor CLI 후계) | 중~하 | 중(Claude 와이어 형식이면 파서 재사용) | 설치 필요, `--json-schema` 문서화, MCP 이름 형식, Windows 샌드박스 없음, 다른 클라이언트 설정 흡수 | 3 |
| xAI API 자체 루프 | 중~상 | 중(완전 격리, 단가 투명) | SSE 이벤트 형식, 루프 구현·테스트 비용, wowdb(HTTP MCP) 클라이언트 | 4 |
| Cursor 레거시 CLI | - | 낮음 | 문서 소멸 | 하지 않음 |
| (B) 연결 안내 | 하 | 중(개발 생산성) | Cursor IDE 설정 형식 재확인 | 1단계와 병행 가능 |

### 8.1 단계
1. **1단계 리팩터링**(구현됨, 4.9): `executors/base.py`, `executors/claude_cli.py`, `harness_run.py`, `Watchdog.on_event`. 기존 테스트 전부 통과, `--rescore` 동일.
2. **2단계 Codex**:
   - 2a 관문(사용자 승인, 유료 1~3회): `codex exec --json`으로 wowlocal 1개 도구를 쓰는 질문 1개 → `mcp_tool_call` item이 호출마다 오는지, `result.content` 본문이 오는지, `--output-schema`가 우리 `SCHEMA` 변환본을 받는지, `model_instructions_file`이 exec에서도 먹는지, 승인 대기 없이 MCP가 실행되는지, `command_execution`이 0인지 확인. **하나라도 실패하면 2단계를 중단하고 결과를 기록**한다.
   - 2b 어댑터·스키마 변환·가격표·위반 감지 구현, 녹화 픽스처 단위 테스트.
   - 2c 평가 74문항 × 2회, 6.2 기준 판정.
3. **3단계 Grok Build CLI**(36 범위 밖): 설치(사용자 승인), `streaming-messages-json` 픽스처 녹화 → Claude 파서 재사용 가능성 판정 → 어댑터 → 평가.
4. **4단계 xAI API 루프**(36 범위 밖): Responses 스트리밍 + 함수 호출 + `prefetch`가 쓰는 프로세스 안 `handle(tools/call)` 디스패치 재사용 + `text.format` 스키마 → 평가.
5. 각 단계 뒤 `docs/11`에 9.8 고지와 `--provider` 계약을 추가(사용자 승인).

## 9. 위험

| 위험 | 영향 | 완화 |
|---|---|---|
| CLI 변경 주기가 빠르다(Codex 0.172는 기능 플래그 100개 이상, 코드 모드 같은 구조 변경) | 어댑터 깨짐 | 버전 고정·검사(`codex --version` 허용 범위), 녹화 픽스처 테스트, 실패 시 자동으로 Claude로 되돌림(서킷 브레이커 재사용) |
| 이벤트 형식이 비공식이거나 소스 코드에만 있다(Codex `exec_events.rs`, Grok 저장소 가이드) | 예고 없는 변경 | 알 수 없는 타입은 `heartbeat`로 흡수, 필수 필드 누락 시 해당 질의 실패 처리 |
| Codex 셸을 끄는 방법 미확인 + read-only는 읽기 허용 | 로컬 파일이 OpenAI로 나갈 가능성 | 웹 검색 끔, 위반 감지 즉시 결과 폐기·프로바이더 차단, 사용자 결정 D3 |
| Cursor CLI 제품 소멸·이관 | "cursor" 요구 충족 방식 변경 | Grok Build 어댑터 + IDE 연결 안내로 대체(사용자 결정 D1) |
| 서버 측 웹 검색은 본문이 없음 | grounding 근거 비율 하락, 검증 불가 사실 유입 | 비 Claude 프로바이더는 내장 웹 끔, `wowweb` MCP 대기 |
| 비용 보고가 토큰뿐이거나 구독 기반 | 일일 한도 무력화 | 가격표 필수, 단가 없는 모델 거부, 토큰 한도 옵션 |
| 구독 로그인(ChatGPT, Grok 브라우저 로그인)을 상시 백엔드로 쓰는 것의 약관 적합성 | 계정 제재 | 구독 로그인 전용(D2 확정). 약관 위험과 대응은 docs/22 |
| 기본 프롬프트·도구 오버헤드(Codex 스킬·multi-agent 블록 약 8KB 잔존) | 지연·비용 증가, 지시 충돌 | 비활성화 방법 조사, 평가에서 지연 기준 확인 |
| Windows 프로세스 트리 종료 | 워치독 kill 뒤 고아 프로세스(MCP 서버, code-mode-host) | Job Object 또는 `taskkill /T`, 단위 테스트에 가짜 자식 프로세스 |
| 모델마다 근거 규칙 준수가 다름 | 오답 증가 | 6.2 기준 미달이면 "사용 가능" 표시 안 함 |

### 9.1 약관·라이선스 점검 항목 (이번 조사에서 **확인하지 못함**, 구현 전 필수)

| 항목 | Codex/OpenAI | Grok Build/xAI | Cursor | Anthropic(기준) |
|---|---|---|---|---|
| 구독 로그인(ChatGPT, Grok 브라우저 로그인)으로 상시 자동 백엔드를 돌리는 것이 허용되는가 | `[미검증]` | `[미검증]` | 해당 없음 | 현재 운영 방식 재확인 |
| API 키 경로의 자동화·비대화 사용 조건, 속도 제한 | `[미검증]` | `[미검증]` | | |
| 입력·출력의 보존 기간, 학습 사용 여부와 끄는 방법 | `[미검증]` | `[미검증]` | `[미검증]` | |
| CLI 라이선스 | 저장소 확인 필요 `[미검증]` | Apache-2.0 `[문헌]` | `[미검증]` | |
| 우리 DB에서 나온 도구 결과(포에버 클라이언트 데이터 파생, wowdb 결과, 위키)를 제3자 모델 API로 보내는 것이 원천 자료 조건에 맞는가 | 공통 `[미검증]` | | | 지금도 같은 문제 |
| 게임(포에버) 이용 약관상 외부 AI 도우미 사용 | 공통, 프로바이더 무관 `[미검증]` | | | |

## 10. 사용자 결정 항목

| ID | 질문 | 제안 |
|---|---|---|
| D1 | "cursor" 요구를 Grok Build CLI 어댑터 + Cursor IDE 연결 안내로 대신해도 되는가. `--provider cursor`는 어떻게 처리하나 | 예(레거시 `cursor-agent`는 문서 소멸). 36 이 Grok·Cursor 를 범위 밖으로 뒀고 `--provider` 옵션은 코드에 없다 |
| D2 | Codex·Grok 인증: 저장된 구독 로그인 재사용 vs 전용 API 키(`CODEX_API_KEY`, `XAI_API_KEY`) | **확정(사용자 2026-12-03)**: 개인용 로컬 앱이며 타인에게 서버로 제공하지 않으므로 API 키 없이 구독 로그인만 쓴다. 약관 위험과 대응은 docs/22 |
| D3 | Codex에서 셸을 끄는 방법을 못 찾은 상태(read-only 샌드박스, 읽기 가능)를 받아들이는가 | 위반 감지·자동 차단 조건으로 실험만 허용, 기본 백엔드로는 쓰지 않음 |
| D4 | 비 Claude 프로바이더에서 내장 웹 검색을 끄는가 | 끔(grounding 근거 유지). `wowweb` 구현 후 재검토 |
| D5 | salvage·정정 단계를 같은 프로바이더로 할지 Claude로 고정할지 | 같은 프로바이더(한 질의 한 회사 원칙), 옵션으로 분리 |
| D6 | 2a 관문 유료 스모크(Codex 1~3회), 74문항 평가(프로바이더당 2회) 비용 승인 | 실행 전 예상 비용 표시 후 승인 |
| D7 | 수용 기준(6.2) 수치 | 표대로(오답 0%, 근거 95% 이상, 격리 위반 0) |
| D8 | Grok Build CLI 설치(외부 설치 스크립트 실행) | 3단계 시작 시 승인 |
| D9 | `docs/11` 9.8 외부 전송 고지 문안(5.4) 채택 | 문안 검토 후 각 단계 구현과 함께 반영 |
