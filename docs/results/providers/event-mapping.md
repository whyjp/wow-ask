# 프로바이더 이벤트 매핑 (설계 근거 자료)

- 작성: 2026-12-03, 설계자 X. 상위 문서: [../../21-providers.md](../../21-providers.md). CLI 사양과 출처: [cli-survey.md](cli-survey.md).
- 표기: `[관찰]` 이 PC 코드·명령으로 확인, `[문헌]` 공식 문서, `[미검증]` 추정 또는 실측 필요.
- 범위: 지금 `claude -p --output-format stream-json --verbose --include-partial-messages`의 원시 이벤트를 누가 어떻게 소비하는지, 프로바이더 무관한 **정규 이벤트(canonical event)** 정의, 그리고 Codex, Cursor, Grok의 예상 매핑.

## 1. 지금 원시 Claude 이벤트를 소비하는 곳 `[관찰]`

`normalize_events`만 바꾸면 끝나는 구조가 아니다. 원시 형식에 직접 기대는 곳이 네 군데다.

| # | 위치 | 원시 형식에서 읽는 것 | 무엇에 쓰나 |
|---|---|---|---|
| 1 | `watchdog.Watchdog.on_raw(ev)` | `type=assistant`의 `message.content[].type=tool_use`(`id`, `name`), `type=user`의 `tool_result.tool_use_id`, 그리고 모든 줄의 도착 시각 | 도구 진행 중(inflight) 집합, 묶음(batch) 시계, 모델 무이벤트 시계(25초), `done_ms` |
| 2 | `claude_runner.ask_stream` 본문 루프 | `tool_use` id → 이름·입력, `tool_result` 본문(`content` 문자열 또는 `[{text}]`), `is_error` | `tool_names`, `tool_inputs`, `tc`(도구별 호출 수, `demote_conf` 근거), `wd_started`/`wd_calls`(wowdb 서킷 브레이커 근거), `tool_events`(salvage 증거, grounding corpus), `harvest_game`/`harvest_state_pois`/`harvest_entities`/`_harvest_local` 라우팅(도구 이름 기준) |
| 3 | `ask_stream`의 `stream_event` 분기 | `content_block_start`(`tool_use` 이름 `StructuredOutput`), `content_block_delta.input_json_delta.partial_json` | `PartialFields` 증분 스캐너 → `on_lines` lines 선전달(계약 23.2). 부분 이벤트는 모델 멈춤 오판도 막는다(계약 25.1) |
| 4 | `parse_output(json.dumps(final))` | 마지막 `type=result` 줄의 `structured_output`(없으면 `result` 문자열을 JSON으로), `is_error`, `subtype`, `total_cost_usd`, `duration_ms`, `num_turns` | 최종 답(lines/conf/src/report/sources/rq), 비용(`CostLog`, `daily_usd`), 오류 판정 |

그리고 `normalize_events(ev)`가 대시보드·`progress.Progress`용 이벤트(`init`, `tool_use`, `tool_result`, `text`, `thinking`, `result`)를 만든다. `ask_stream`은 정규화한 `tool_result`에 `name`과 `body`를 붙여 `on_event`로 넘긴다(계약 22.4).

### 1.1 Claude 원시 → 현재 출력 매핑 `[관찰]`

| Claude 원시 줄 | 조건 | 현재 정규화 출력(`normalize_events`) | 러너 내부 부수 효과 |
|---|---|---|---|
| `{"type":"system","subtype":"init","model":…,"tools":[…]}` | | `{"type":"init","model","tools":<개수>}` | 워치독 시계 리셋 |
| `{"type":"assistant","message":{"content":[{"type":"tool_use","id","name","input"}]}}` | 도구 블록마다 | `{"type":"tool_use","id","name"(wowdb는 `wowdb.` 접두로 바꿈),"input"(240자)}` | inflight 등록(같은 메시지 = 한 묶음), `tc[name]+=1`(StructuredOutput 제외), wowdb면 시작 시각 기록 |
| `{"type":"assistant",…{"type":"text","text"}}` | | `{"type":"text","text"(800자)}` | |
| `{"type":"assistant",…{"type":"thinking"}}` | | `{"type":"thinking"}` | |
| `{"type":"user","message":{"content":[{"type":"tool_result","tool_use_id","content","is_error"}]}}` | | `{"type":"tool_result","id","ok","bytes"}` + 러너가 `name`, `body` 부착 | inflight 해제, `tool_events` 추가, harvest 라우팅, wowdb 호출 기록 |
| `{"type":"stream_event","event":{…}}` | `--include-partial-messages` | (출력 없음) | 워치독 시계 리셋, StructuredOutput 부분 JSON → `PartialFields` |
| `{"type":"result","structured_output",…,"total_cost_usd","duration_ms","num_turns","is_error","subtype"}` | 마지막 | `{"type":"result","ok","subtype","cost_usd","ms","turns"}` | `final` 보관 → `parse_output` |
| 사전 조회 합성 이벤트 | 프로바이더 무관 | `tool_use`/`tool_result`(이름 `prefetch.<원래 도구>`) | `prefetch.Prefetcher.events()`가 만든다 |

### 1.2 도구 이름 문자열이 박힌 곳 `[관찰]`

정규 도구 이름은 지금 문자열(`mcp__<server>__<tool>`, `WebSearch`, `WebFetch`, `StructuredOutput`)을 그대로 쓴다. 아래 모듈이 이 접두로 분기하므로, 이름 변환은 **프로바이더 경계에서 한 번만** 한다.

| 모듈 | 접두·이름 |
|---|---|
| `watchdog.DEFAULT_LIMITS`, `DISPLAY`, `merge_limits` | `mcp__wowlocal__`, `mcp__wowwiki__`, `mcp__wowfstate__`, `mcp__wowdb__`, `wowdb.`, `WebSearch`, `WebFetch`, `mcp__wowgame__`, `StructuredOutput` 제외 |
| `progress._stage_of`, `_target` | `prefetch.`, `StructuredOutput`, `mcp__wowlocal__`, `wowdb.`/`mcp__wowdb__`, `WebSearch`, `WebFetch`, `mcp__wowgame__`, `mcp__wowfstate__`, `mcp__wowwiki__` |
| `grounding.TOOL_SRC` | 위와 같은 접두 → `local/state/game/wiki/wowdb/web` |
| `prefetch.Call.tool` | `mcp__wowlocal__…`, `mcp__wowwiki__…`, `mcp__wowfstate__…` |
| `claude_runner` | `MCP_TOOLS`, `STATE_TOOLS`, `LOCAL_TOOLS`, `WIKI_TOOLS`, `GAME_TOOLS`, `GAME_RESULT_TOOLS`, `_DIGEST_SKIP`, `f"mcp__{MCP_NAME}__"`(서킷 브레이커) |

## 2. 정규 이벤트(canonical event) 제안

프로바이더 어댑터는 원시 줄을 아래 정규 이벤트로 바꾸고, 러너 공통부(이름: `agent_loop`, 21번 문서 4절)가 이것만 소비한다. 워치독, 서킷 브레이커 기록, harvest, `tool_events`, 대시보드 이벤트가 모두 여기서 나온다. 지금의 `normalize_events` 출력은 이 정규 이벤트에서 **파생**한다(대시보드 호환 유지).

| 정규 이벤트 | 필드 | 의미 | 워치독 동작 |
|---|---|---|---|
| `session` | `model`, `n_tools` | 세션 시작 | 시계 리셋 |
| `tool_start` | `id`, `name`(정규 이름), `input`(dict 또는 문자열), `batch`(같은 모델 턴이면 같은 값) | 도구 호출 시작 | inflight 등록 |
| `tool_end` | `id`, `name`, `ok`, `body`(문자열, 없으면 `""`), `body_kind`(`full`/`summary`/`none`) | 도구 결과 | inflight 해제, `done_ms` |
| `text` | `text` | 모델 텍스트(중간·최종) | 시계 리셋 |
| `thinking` | | 추론 요약 또는 신호 | 시계 리셋 |
| `partial` | `field_path`, `delta` 또는 `lines_ready` 콜백용 원문 조각 | 최종 구조화 답의 부분 출력 | 시계 리셋 |
| `heartbeat` | | 의미 없는 줄(파싱 실패, 기타 타입) | 시계 리셋 |
| `final` | `data`(dict, 스키마 답) 또는 `text`(문자열), `ok`, `error`, `usage{input_tokens, cached_input_tokens, output_tokens, reasoning_tokens}`, `cost_usd`(제공자가 줄 때만), `ms`, `turns` | 끝 | |

`body_kind`가 필요한 이유: 서버 측 도구(Codex 내장 `web_search`, xAI 서버 도구)는 결과 본문을 주지 않거나 요약만 줄 수 있다. `none`/`summary`는 grounding corpus와 salvage 증거에 넣지 않거나 따로 표시한다(21번 문서 4.6, 4.7).

## 3. 프로바이더별 예상 매핑

### 3.1 Claude Code (`claude -p`) — 현재 경로 `[관찰]`

1.1 표 그대로. `tool_start.batch` = assistant 메시지 단위. `partial` = `stream_event.content_block_delta.input_json_delta`(StructuredOutput). `final.cost_usd` = `total_cost_usd`.

### 3.2 OpenAI Codex CLI (`codex exec --json`) — `[문헌]` + `[미검증]`

이 PC: `codex-cli 0.172.0`, `--json`(“Print events to stdout as JSONL”), `--output-schema <FILE>`, `-o/--output-last-message <FILE>` 존재 `[관찰]`. 이벤트 이름과 필드는 공식 저장소 `codex-rs/exec/src/exec_events.rs` 기준 `[문헌]`이고, 설치된 `codex.exe`에 `thread.started`, `item.started`, `item.completed`, `turn.completed`, `turn.failed`, `mcp_tool_call`, `command_execution`, `file_change`, `cached_input_tokens` 문자열이 들어 있다 `[관찰: 바이너리 문자열, 동작은 미확인]`. 실제 실행 출력은 보지 못했다 `[미검증]`.

| Codex JSONL | 정규 이벤트 | 비고 |
|---|---|---|
| `thread.started` (`thread_id`) | `session` | 모델 이름은 이벤트에 없을 수 있음 → 어댑터가 요청 모델로 채움 |
| `turn.started` | `heartbeat` | 새 모델 턴 = 새 `batch` 번호 |
| `item.started` + `item.type=mcp_tool_call` (`id`, `server`, `tool`, `arguments`, `status=in_progress`) | `tool_start` (`name = "mcp__" + server + "__" + tool`) | Claude와 같은 접두 규칙으로 맞춘다 |
| `item.completed` + `mcp_tool_call` (`result.content[]`, `error`, `status=completed/failed`) | `tool_end` (`ok = status=="completed" and not error`, `body` = content의 text 연결) | |
| `item.started/completed` + `command_execution` | `tool_start`/`tool_end` (`name = "codex.shell"`) | **발생하면 격리 위반 신호**: 경고 로그, 품질 평가에서 별도 집계 |
| `item.completed` + `file_change` | `tool_end` (`name = "codex.patch"`) | 격리 위반 신호 |
| `item.completed` + `web_search` (`query`, `action`, `results?`) | `tool_start`+`tool_end` (`name = "WebSearch"`, `results`가 있으면 `body_kind="summary"`, 없으면 `"none"`) | 서버 측 검색: 본문 수준 결과는 기대하기 어렵다 `[미검증]` → grounding 증거로 쓰지 않는다 |
| `item.completed` + `reasoning` | `thinking` | |
| `item.updated` / `item.started` + `agent_message` 증분 | `partial` 후보 | 증분 텍스트 제공 여부 `[미검증]`. 없으면 lines 선전달 불가 |
| `item.completed` + `agent_message` (`text`) | `text`; 마지막 것은 `final.text` | `--output-schema` 쓰면 이 텍스트가 스키마 JSON |
| `item.completed` + `todo_list` | `heartbeat` | |
| `turn.completed` (`usage{input_tokens, cached_input_tokens, cache_write_input_tokens, output_tokens, reasoning_output_tokens}`) | `final.usage` | **USD 비용 없음** → 가격표로 환산 |
| `turn.failed` (`error.message`) / `error` | `final(ok=False)` | |

**주의(코드 모드)** `[관찰]`: 0.172의 모델 가시 도구 목록(`codex debug prompt-input`)에서 MCP 도구가 최상위 함수가 아니라 `functions.exec`(V8 격리 환경의 JavaScript) 안의 `tools.mcp__<server>__<tool>(...)`로 노출된다. 이 경우 `--json`이 MCP 호출마다 `mcp_tool_call` item을 따로 내는지, 아니면 `exec` 한 덩어리로만 보이는지는 `[미검증]`이다. 따로 내지 않으면 워치독 도구 한도, 진행 단계, 확인된 사실, grounding이 모두 깨진다. **2단계 진입 관문(유료 스모크 1회, 사용자 승인 필요)**으로 둔다.

### 3.3 Cursor Agent CLI (`cursor-agent -p --output-format stream-json`) — 레거시, `[미검증]`

이 PC: `cursor-agent`(또는 `agent`) 실행 파일이 PATH에 없다. Cursor IDE 2.1.25의 `cursor`에는 `agent` 하위 명령이 없다. `~/.cursor/cli-config.json`(CLI 설정 파일 형식)은 있다 `[관찰]`. 설치 상태는 단정하지 않는다.

**2026-12-03 현재 `cursor.com/docs/cli/*` 문서는 모두 `docs.grok.com/build/*`로 308 리다이렉트된다** `[관찰: curl]`. cursor.com/cli 배너는 "Cursor is now Grok Build" `[문헌]`. 아래 표는 옛 문서 검색 요약에서 나온 필드 이름이며 공식 페이지로 확인하지 못했다. **새 어댑터는 이 형식이 아니라 3.4a(`grok` CLI)를 대상으로 한다.**

| Cursor stream-json | 정규 이벤트 | 비고 |
|---|---|---|
| `{"type":"system","subtype":"init","model",…}` | `session` | |
| `{"type":"assistant","message":{"content":[{"type":"text"}]}}` | `text` (`--stream-partial-output`이면 증분) | 증분 텍스트로 `partial` 가능성 `[미검증]` |
| `{"type":"tool_call","subtype":"started","call_id","tool_call":{"mcpToolCall"\|…}}` | `tool_start` | MCP 도구 이름 형식(서버·도구 분리 필드인지)은 `[미검증]` → 어댑터가 `mcp__srv__tool`로 정규화 |
| `{"type":"tool_call","subtype":"completed","call_id","tool_call":{…,"result":{…}}}` | `tool_end` | `success`/`error` 필드 이름 `[미검증]` |
| `tool_call` 중 `shellToolCall`, `editToolCall`, `writeToolCall` 등 | 격리 위반 신호 | 권한 설정으로 deny해도 이벤트가 오는지 `[미검증]` |
| `{"type":"result","subtype":"success","result","duration_ms",…}` | `final` | 토큰·비용 필드 유무 `[미검증]` |

구조화 출력 옵션이 문서에 없으면 `final.text`를 후처리 파서로 JSON 추출하고 실패 시 1회 재시도(21번 문서 4.5).

### 3.4a Grok Build CLI (`grok -p`) — `[문헌]` + `[미검증]`

xAI 공식 CLI `grok`(Grok Build, github.com/xai-org/grok-build, Apache-2.0)이 있다. 이 PC에는 설치돼 있지 않다 `[관찰]`. 출력 형식이 셋이다 `[문헌: 저장소 headless 가이드]`.

**(1) `--output-format streaming-messages-json`: Claude Code 와이어 형식.** `system`(`subtype=init`, `mcp_servers[].status`), `assistant`/`user` 메시지(`tool_use`/`tool_result` 블록), 마지막 `result`(`error_max_turns`, `error_during_execution`, `error_max_structured_output_retries` 서브타입). `--include-partial-messages`가 `message_start`…`message_stop` 증분을 더한다. **그대로라면 1.1 표의 Claude 파서와 워치독을 거의 그대로 재사용할 수 있다** `[미검증: 실측 필요]`. 차이 후보: MCP 도구 이름 규칙, `result`의 비용 필드 이름, `structured_output`의 존재(`--json-schema` 문서화가 불완전).

**(2) `--output-format streaming-json`: ACP 계열 NDJSON.**

| grok streaming-json | 정규 이벤트 |
|---|---|
| `text` | `text` / `partial` |
| `thought` | `thinking` |
| `tool_call` (`toolCallId`, `toolName`, `kind`, `status`, `rawInput`) | `tool_start` |
| `tool_call_update` (`toolCallId`, `status=completed/failed`, `content`) | `tool_end` |
| `usage` (응답마다 `messageId`, `stopReason`, `usage`) | 누적 → `final.usage` |
| `plan`, `available_commands` | `heartbeat` |
| `error` | `final(ok=False)` |
| `end` (항상 마지막) | `final` 마감 |

**(3) `--output-format json`**: 한 객체(`text`, `stopReason`, `num_turns`, `usage`, `total_cost_usd`). 스트리밍이 아니므로 워치독 경로에는 못 쓴다.

권장: (1)을 1순위로 실측하고, 형식 차이가 크면 (2)로 전용 파서를 쓴다.

### 3.4b xAI API 직접 호출 (자체 루프, Responses API) — `[문헌]` + `[미검증]`

xAI 원격 MCP 도구는 xAI 서버가 MCP 서버에 붙는 방식이라 **HTTP로 접근 가능한 서버**여야 한다(우리 stdio 서버는 그대로 못 쓴다). 그래서 우리 쪽 얇은 에이전트 루프(`GrokProvider`)가 함수 호출(function calling)을 받아 **프로세스 안 `handle(tools/call)`**(prefetch가 이미 쓰는 경로)로 실행하는 설계를 권한다. 이벤트는 우리가 만들므로 매핑이 가장 깔끔하다.

| 루프 단계 | 정규 이벤트 |
|---|---|
| 요청 시작 | `session` |
| 스트리밍 응답의 함수 호출 항목(이름 `wowlocal__local_place` 등) | `tool_start` (`name = "mcp__" + …`, 같은 응답의 호출 = 같은 `batch`) |
| 우리 디스패치 결과 | `tool_end` (`body` = MCP 결과 text, `body_kind=full`) |
| 텍스트 증분 | `text` / `partial` (구조화 출력 JSON 증분이면 `PartialFields`에 그대로 공급 가능) |
| 서버 측 `web_search` 도구(쓰는 경우) | `tool_start`/`tool_end` (`WebSearch`, `body_kind` = 인용만이면 `summary`) |
| 응답 `usage` | `final.usage` → 가격표로 USD 환산 |

## 4. 도구 이름 매핑 규칙

| 클라이언트 | 모델에 보이는 MCP 도구 이름 | 정규 이름으로 |
|---|---|---|
| Claude Code | `mcp__wowlocal__local_place` `[관찰]` | 그대로 |
| Codex CLI 0.172 | 코드 모드에서 `tools.mcp__wowlocal__local_place` `[관찰: 다른 서버 예시 `tools.mcp__<srv>__<tool>`]`, JSONL은 `server`/`tool` 분리 필드 `[문헌]` | `mcp__{server}__{tool}` |
| Cursor CLI(레거시) | 권한 규칙 표기 `Mcp(server:tool)`(옛 문서 요약), 이벤트 내 표기 `[미검증]` | `mcp__{server}__{tool}` |
| Grok Build CLI | 권한 필터 `MCPTool(...)` `[문헌]`, 이벤트 내 `toolName` 형식 `[미검증]` | 어댑터가 `mcp__{server}__{tool}`로 정규화 |
| Grok API 자체 루프 | 우리가 정한다. 함수 이름 문자 제한(`^[a-zA-Z0-9_-]{1,64}$` 계열) 때문에 `wowlocal__local_place` 권장 | `"mcp__" + name` |
| 내장 웹 검색 | Claude `WebSearch`, Codex `web_search`, Grok `web_search` | `WebSearch` |
| 내장 웹 열람 | Claude `WebFetch`, 다른 곳은 대응 없음 | `WebFetch`(대응 없음) |

## 5. 워치독·salvage·grounding이 이벤트 형식에 기대는 부분

| 기능 | 필요한 정규 이벤트 | 프로바이더가 못 주면 |
|---|---|---|
| 도구 멈춤 판정(도구별 한도) | `tool_start`/`tool_end`와 `id`, `batch` | 도구 한도 무효 → 모델 멈춤 한도와 하드 상한만 남는다 |
| 모델 멈춤(25초) | 생성 중 증분(`partial`/`text`/`heartbeat`) | 긴 최종 생성에서 오판 → 능력 `partial_messages=False`면 모델 한도를 늘린다(예: 60초) |
| lines 선전달(23.2) | 구조화 답의 증분 | 기능 꺼짐(최종 답만) |
| salvage 증거(25.2) | `tool_end.body`(full) | 증거 없음 → salvage 생략, 확인된 사실 폴백 |
| 확인된 사실(22) | `tool_end.name` + `body` | 진행 말풍선에 사실 없음 |
| grounding corpus(16) | `tool_end.body` + 사전 조회 합성 이벤트 | 근거 비율 하락(웹 근거가 `none`이면 해당 문장 미지지) |
| conf 강등(`demote_conf`) | `tool_counts`(=`tool_start` 수) | 도구 0으로 보여 conf가 low로 강등됨(안전한 방향) |
| wowdb 서킷 브레이커 | `mcp__wowdb__*`의 `tool_start`/`tool_end` 시각 | 기록 없음 → 브레이커가 열리지 않음 |
| 비용 일일 한도(`daily_usd`) | `final.cost_usd` 또는 `usage`+가격표 | 비용 0으로 집계되는 위험 → 가격표 필수 |
