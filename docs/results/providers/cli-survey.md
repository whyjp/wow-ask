# 에이전트 백엔드 CLI/API 조사 (Codex, Cursor, Grok)

- 확인 날짜: **2026-12-03**. 작성: 설계자 X. 상위 문서: [../../21-providers.md](../../21-providers.md). 이벤트 매핑: [event-mapping.md](event-mapping.md).
- 표기: `[관찰]` 이 PC에서 무료 명령(`--help`, `--version`, `debug prompt-input`, `mcp list`, curl 리다이렉트)으로 확인, `[문헌]` 아래 출처 URL, `[미검증]` 확인 못 함.
- 유료 모델 호출, 설치, 로그인은 하지 않았다. 웹 문서는 요약 도구로 읽었으므로 JSON 예시는 문서가 확인한 필드 이름으로 재구성한 것이다.

## 0. 큰 변화 요약 (2026-12 기준)

1. **Codex 문서가 이사했다**: `developers.openai.com/codex/*` → `learn.chatgpt.com/docs/*`(308) `[관찰: curl]`.
2. **Cursor CLI 문서가 Grok Build로 흡수됐다**: `cursor.com/docs/cli/overview` → `docs.grok.com/build/overview`(308) `[관찰: curl]`. cursor.com/cli 배너 "Cursor is now Grok Build", 설치 줄 `curl -fsSL https://x.ai/cli/unified/install.sh | bash` `[문헌]`. 2026-09-10 Cursor 직원은 포럼에서 "두 제품은 지금 별개"라고 했으나(https://forum.cursor.com/t/will-cursor-discontinue-agent-cli-after-grok-build-acquisition/171257) 리다이렉트는 그 뒤다. 인수 경위(2026-08-14 종결 등)는 제3자 기사뿐이다 `[미검증]`.
3. **xAI 문서도 이사했다**: `docs.x.ai/developers/*` → `docs.grok.com/developers/*`(301) `[관찰: curl]`.
4. 결론: 사용자 요구의 "cursor"와 "grok"은 **CLI 차원에서는 같은 계열(`grok` CLI)** 로 수렴하는 중이다. 모델 차원의 Grok(xAI API)은 별도 경로로 남는다.

## 1. 이 PC 설치 상태 `[관찰]`

| 대상 | 결과 |
|---|---|
| `codex --version` | `codex-cli 0.172.0` (경로 `%LOCALAPPDATA%\Programs\OpenAI\Codex\bin\codex`, 보조 실행 파일 `codex-code-mode-host.exe`, `codex-exec-server.exe`) |
| `codex login status` | `Logged in using ChatGPT` (API 키 아님) |
| `codex debug models` | `gpt-6.2-sol`, `gpt-6.2-astra`, `gpt-6.1-terra`, `gpt-6.1-sol`, `gpt-6-astra`, `gpt-6-sol`, `gpt-6-luna`, `gpt-5.6-sol/terra/luna`, `gpt-reserve`, `codex-auto-review` |
| `~/.codex/config.toml` 최상위 키 | `hooks, model, model_reasoning_effort, projects, tui, windows`(값은 기록하지 않음). `mcp_servers` 없음 |
| `cursor-agent`, `agent` | PATH에 없음 |
| `cursor --version` | Cursor IDE `2.1.25`. `cursor agent --help`는 IDE 도움말을 출력(에이전트 하위 명령 없음). IDE에 `--add-mcp <json>` 옵션 있음 |
| `~/.cursor/cli-config.json` | 있음(키: `version, permissions{allow, deny}, approvalMode, sandbox{mode, networkAccess}, autoAcceptWebSearch, …`). 과거 Cursor CLI 사용 흔적으로 보이나 설치 상태는 단정하지 않는다 |
| `grok` | PATH에 없음 |
| `npm ls -g` | `npm, oh-my-claude-sisyphus, openclaw, pyright`. 위 CLI 없음 |

## 2. OpenAI Codex CLI

출처 `[문헌]`:
- 비대화 모드: https://learn.chatgpt.com/docs/non-interactive-mode
- CLI 참조: https://learn.chatgpt.com/docs/developer-commands?surface=cli
- 설정 참조: https://learn.chatgpt.com/docs/config-file/config-reference.md
- MCP: https://learn.chatgpt.com/docs/extend/mcp?surface=cli
- 모델: https://learn.chatgpt.com/docs/models
- 이벤트 스키마(공식 저장소 소스): https://raw.githubusercontent.com/openai/codex/main/codex-rs/exec/src/exec_events.rs

### 2.1 비대화 실행
- `codex exec [OPTIONS] [PROMPT]`. 프롬프트를 인자로 주지 않거나 `-`면 stdin에서 읽는다 `[관찰: exec --help]`. **명령줄 길이 제한(Windows 32K)을 피하려면 stdin으로 넘긴다.**
- 기본 샌드박스는 read-only("Runs are read-only by default") `[문헌]`.
- 0.172 `exec --help`에 있는 옵션 `[관찰]`: `-c key=value`, `--enable/--disable <FEATURE>`, `-m/--model`, `-p/--profile`, `-s/--sandbox read-only|workspace-write|danger-full-access`, `--approve-for-me`, `--dangerously-bypass-approvals-and-sandbox`, `-C/--cd`, `--skip-git-repo-check`, `--ephemeral`, `--ignore-user-config`(“auth still uses CODEX_HOME”), `--ignore-rules`, `--output-schema <FILE>`, `--json`, `-o/--output-last-message <FILE>`, `--strict-config`.
- `exec --help`에 **`--ask-for-approval`이 없다** `[관찰]`. 승인 정책은 설정 `approval_policy = "never"`(비대화 권장값 `[문헌]`)를 `-c`로 준다. exec에서 이 경로가 문서화된 방식인지는 `[미검증]`.
- `--search`(라이브 웹 검색, “native Responses web_search tool”)는 최상위 `codex --help`에서만 보인다 `[관찰]`. 설정 `web_search = "disabled"|"cached"|"indexed"|"live"`, 기본 `cached` `[문헌]`.

### 2.2 이벤트 스트림 (`--json`) `[문헌]`
- 줄마다 `type`: `thread.started{thread_id}`, `turn.started`, `turn.completed{usage{input_tokens, cached_input_tokens, cache_write_input_tokens, output_tokens, reasoning_output_tokens}}`, `turn.failed{error{message}}`, `item.started|item.updated|item.completed{item}`, `error{message}`.
- `item.type`: `agent_message{text}`, `reasoning{text}`, `command_execution{command, aggregated_output, exit_code, status}`, `file_change{changes[{path, kind}], status}`, `mcp_tool_call{server, tool, arguments, result{content[], structured_content}, error{message}, status}`, `collab_tool_call`, `web_search{query, action, results?}`, `todo_list`, `error`.
- 설치 바이너리에 위 이름 문자열이 있음 `[관찰]`. **USD 비용 필드는 없다**(토큰만).
- 재구성 예:
```
{"type":"thread.started","thread_id":"…"}
{"type":"turn.started"}
{"type":"item.started","item":{"id":"item_1","type":"mcp_tool_call","server":"wowlocal","tool":"local_place","arguments":{"name":"…"},"status":"in_progress"}}
{"type":"item.completed","item":{"id":"item_1","type":"mcp_tool_call","server":"wowlocal","tool":"local_place","result":{"content":[{"type":"text","text":"{…}"}]},"status":"completed"}}
{"type":"item.completed","item":{"id":"item_2","type":"agent_message","text":"{\"lines\":[…],\"conf\":\"high\"}"}}
{"type":"turn.completed","usage":{"input_tokens":…,"cached_input_tokens":…,"output_tokens":…}}
```

### 2.3 구조화 출력
- `--output-schema ./schema.json` `[관찰+문헌]`. 문서 예 스키마는 `additionalProperties:false`와 모든 필드 `required` `[문헌]`. OpenAI strict 계열 제약(선택 필드 불가, 일부 키워드 미지원)이 걸리는지는 `[미검증]` → 우리 `SCHEMA`는 `report`, `sources`, `rq`, `src`가 선택이므로 **변환이 필요할 수 있다**(선택 필드를 `["…","null"]` 유니온으로, `maxLength` 등 미지원 키워드는 서버 후처리 `clamp_lines`/`clean_report`가 이미 하는 일로 대체).

### 2.4 MCP (stdio)
- `[mcp_servers.<name>]`: `command`(필수), `args`, `env`, `env_vars`, `cwd`, `enabled_tools`(허용 목록), `disabled_tools`, `startup_timeout_sec`(기본 10), `tool_timeout_sec`(기본 60), `enabled`, `required`, `default_tools_approval_mode`, `tools.<tool>.approval_mode`(`auto|prompt|writes|approve`) `[문헌]`.
- **호출마다 `-c`로 서버를 정의할 수 있다** `[관찰]`: 빈 `CODEX_HOME`에서 `codex mcp list --json -c 'mcp_servers.wowlocal={command="python",args=[…,"--faction","Alliance"],enabled_tools=[…],startup_timeout_sec=10,tool_timeout_sec=18}'`가 `transport.type=stdio`, `startup_timeout_sec=10.0`, `tool_timeout_sec=18.0`으로 파싱됐다. `enabled_tools`는 출력에 나오지 않아 적용 여부 `[미검증]`.
- `features.mcp_lazy_stdio_startup=true`(stable) `[관찰]`: stdio 서버가 첫 호출 때 뜬다. `debug prompt-input`에 `wowwiki` 도구가 보이지 않은 이유일 수 있다 `[미검증]`.
- 비대화에서 MCP 호출이 승인 대기로 막히는지(`approval_mode="auto"` 필요 여부) `[미검증]`.

### 2.5 도구 제한과 격리 `[관찰: codex debug prompt-input, 모델 호출 없음]`
- 0.172는 **코드 모드**: 모델에 보이는 최상위 도구는 `functions.exec`(V8 격리 환경에서 JavaScript 실행), `wait`, `request_user_input*`, `send_message_to_user_async`, `clock.sleep`, `collaboration.*`(하위 에이전트). 셸(`exec_command`), `apply_patch`, MCP 도구는 `exec` 안의 `tools.<name>(…)`로 노출되며 MCP 이름은 `tools.mcp__<server>__<tool>` 규칙이다.
- `--disable shell_tool --disable unified_exec --disable code_mode_host`로도 `exec`가 남고, 그 설명에 `exec_command`와 `apply_patch`가 계속 나온다. `--disable sleep_tool`은 `sleep`을 없앴다. `multi_agent` 비활성화로 `collaboration.*`은 없어지지 않았다. **시험한 기능 플래그로는 셸·파일 도구가 모델 가시 목록에서 사라지지 않았다.** 이것은 렌더링된 프롬프트 관찰이며, `shell_tool=false`에서 셸 호출이 실제로 실행되는지는 보지 않았다 `[미검증]`.
- 그래서 격리 근거는 (a) `--sandbox read-only`(쓰기 차단; **읽기는 허용**되므로 셸이 디스크를 읽을 수 있다), (b) 빈 작업 폴더 `-C <sandbox_dir>`, (c) `model_instructions_file`로 기본 프롬프트 교체, (d) 모니터링(이벤트에 `command_execution`/`file_change`가 나오면 위반 경보)이다. Windows 샌드박스의 실제 격리 수준 `[미검증]`.
- **기본 시스템 프롬프트 교체** `[관찰]`: `-c model_instructions_file="<파일>"`이면 25,933자의 Codex 기본 지시가 그 파일 내용(시험 23자)으로 바뀐다. `-c developer_instructions="…"`는 기본 지시를 두고 developer 메시지를 더한다. `model_instructions_file` 실행에서는 스킬 안내(약 5.4KB)와 multi-agent 블록(약 2.4KB)이 남았다(`developer_instructions` 실행에서는 스킬 블록이 보이지 않았다. 원인 `[미검증]`).
- **사용자 설정 차단**: 같은 명령(`debug prompt-input "hi"`, 추가 플래그 없음)으로 실제 `CODEX_HOME`과 빈 `CODEX_HOME`을 비교하니 developer 블록 길이가 27,750/5,817/2,160자 대 25,933/5,411/2,400자로 달랐다 `[관찰]`. 사용자 설정(훅, 프로젝트 신뢰, 설치된 스킬 등)이 프롬프트에 들어간다는 뜻이다. 이 비교 일부는 실제 `CODEX_HOME`을 읽기만 하는 명령으로 돌렸다(설정 파일은 바꾸지 않음). 빈 홈은 로그인 정보가 없으므로 `--ignore-user-config`(설정만 무시, 인증 유지) 또는 전용 `CODEX_HOME` + `CODEX_API_KEY` 중 하나를 고른다(사용자 결정). 임시 폴더를 `CODEX_HOME`으로 쓰면 "PATH alias를 만들 수 없다" 경고가 나지만 진행된다 `[관찰]`.

### 2.6 인증, 모델, 비용, 약관
- 인증: 저장된 CLI 로그인(ChatGPT 또는 API 키)을 재사용. 한 번만 덮으려면 `CODEX_API_KEY=… codex exec`. `forced_login_method = chatgpt|api`, `cli_auth_credentials_store = file|keyring|auto|ephemeral` `[문헌]`. 문서는 `auth.json`을 비밀번호처럼 다루라고 한다.
- 모델: 문서 권장 `gpt-6.2-sol`(설정 예시), `gpt-6.2-astra`, `gpt-6.1-*`, `gpt-6-luna` 등 `[문헌]`. 기본 모델 이름은 문서에 없다. 가볍고 빠른 등급(haiku 상당)이 어느 것인지 `[미검증]`.
- 비용: 이벤트는 토큰만 준다 → 우리 쪽 가격표 필요. ChatGPT 로그인이면 구독 한도에서 차감되어 USD가 의미 없을 수 있다 `[미검증]`. 지연: 기본 프롬프트 26KB + 코드 모드 오버헤드 → `model_instructions_file`로 줄여야 한다.
- 약관: 자동화(비대화) 사용 조건 조사 못 함 `[미검증]`. ChatGPT 구독 로그인을 서비스형 자동 백엔드로 쓰는 것이 허용 범위인지 확인 필요.
- 중단: `codex exec`는 단일 프로세스 + 보조 프로세스(`codex-code-mode-host`, MCP 서버). `proc.kill()`이 자식까지 끝내는지 `[미검증]` → Windows에서는 Job Object 또는 `taskkill /T` 필요 가능성.

## 3. Cursor Agent CLI (레거시)

- 옛 문서 URL(`cursor.com/docs/cli/overview`, `headless`, `output-format`, `parameters`, `permissions`, `mcp`)은 모두 `docs.grok.com/build/*`로 308 `[관찰: overview만 curl, 나머지는 조사 에이전트 보고]`.
- 옛 기능(`-p/--print`, `--output-format text|json|stream-json`, `--stream-partial-output`, `--force`, `--api-key`/`CURSOR_API_KEY`, `--approve-mcps`, `.cursor/cli.json`/`~/.cursor/cli-config.json`의 `Shell()/Read()/Write()/Mcp()` 권한, stream-json의 `system/user/assistant/tool_call(started|completed)/result`)은 **살아 있는 공식 페이지로 확인하지 못했다** `[미검증]`. 이 PC의 `~/.cursor/cli-config.json`에 `permissions.allow/deny`, `sandbox.mode`가 있는 것은 그 형식의 흔적이다 `[관찰]`.
- 포럼: stream-json에서 재연결 뒤 `tool_call:completed` 유실 버그 보고(https://forum.cursor.com/t/tool-call-completed-event-lost-after-connection-reconnect-in-stream-json-mode/157593) → 이벤트 신뢰성 위험.
- 공식 워커 문서(https://docs.grok.com/build/agents-window/cloud-agent/self-hosted/worker-reference): 설치기가 같은 프로그램을 `cursor-agent`와 `agent` 두 이름으로 만들고, `cursor-agent update --channel grok`이 Grok Build TUI로 옮긴다 `[문헌]`.
- 제3자 보도: Cursor CLI 2026.11.19 빌드가 "Grok Build 2.0.1" 사전 릴리스를 받았다(https://teslanorth.com/2026/11/21/cursor-cli-grok-build-2-report/) `[미검증]`.
- **결론**: 레거시 `cursor-agent` 스키마로 새 어댑터를 만들지 않는다. "Cursor 지원"은 (a) Cursor IDE에서 우리 MCP를 쓰는 연결 안내(21번 문서 7절)와 (b) `grok` CLI 어댑터로 대신한다. Cursor IDE MCP 설정 형식(`.cursor/mcp.json`의 `mcpServers`)은 오래된 공개 형식이며 IDE `--add-mcp` 옵션은 이 PC에서 확인 `[관찰]`. 파일 형식 자체는 이번에 공식 페이지로 재확인하지 못했다 `[미검증]`.
- 약관: 조사 못 함 `[미검증]`.

## 4. xAI Grok

### 4.1 공식 CLI: Grok Build (`grok`)
출처 `[문헌]`:
- 개요: https://docs.grok.com/build/overview
- CLI 참조: https://docs.grok.com/build/cli/reference
- 헤드리스: https://docs.grok.com/build/cli/headless-scripting (200 확인 `[관찰: curl]`)
- MCP: https://docs.grok.com/build/features/mcp-servers
- 권한: https://docs.grok.com/build/features/permissions
- 샌드박스: https://docs.grok.com/build/features/sandbox
- 저장소: https://github.com/xai-org/grok-build (Apache-2.0)
- 헤드리스 가이드(저장소): https://raw.githubusercontent.com/xai-org/grok-build/main/crates/codegen/xai-grok-pager/docs/user-guide/14-headless-mode.md

| 항목 | 내용 |
|---|---|
| 설치 | Windows PowerShell `irm https://x.ai/cli/install.ps1 \| iex`(Windows 빌드 배포), macOS/Linux `curl -fsSL https://x.ai/cli/install.sh \| bash` |
| 인증 | 브라우저 로그인, `grok login --device-auth`, 스크립트용 `XAI_API_KEY` |
| 비대화 | `grok -p/--single "<prompt>"`, `-m/--model`, `--effort`, `--cwd`, `--max-turns N`, `--no-auto-update` |
| 출력 | `--output-format plain\|json\|streaming-json\|streaming-messages-json`. `streaming-messages-json`은 **Claude Code 와이어 형식**(`system init` → `assistant`/`user` → `result`), `--include-partial-messages` 지원 |
| 구조화 출력 | `result.structured_output`이 `--json-schema`와 함께 나온다고 가이드에 있으나 참조 페이지에 플래그가 없다 `[부분 미검증]` |
| 시스템 프롬프트 | `--system-prompt-override`, Claude 호환 별칭 `--system-prompt`, `--append-system-prompt`, `--rules` |
| 도구 제한 | `--tools <list>`, `--disallowed-tools <list>`(우선), `--allow/--deny <Rule>`(예 `Bash(npm*)`, `MCPTool(...)`, deny 우선), Claude 호환 `--allowedTools/--disallowedTools`, `--disable-web-search`, `--no-subagents`, `--no-memory`, `--no-plan`. "MCP meta-tools remain available unless denied" |
| MCP | `~/.grok/config.toml` 또는 프로젝트 `.grok/config.toml`의 `[mcp_servers.<name>]`(`command`, `args`, `env`(`${VAR}`), `startup_timeout_sec` 30, `tool_timeout_sec` 6000). **`~/.claude.json`, `.cursor/mcp.json`, `.mcp.json`도 낮은 우선순위로 읽는다**(`[compat.cursor] mcps=false`로 끔). `grok mcp add/list/remove/doctor`, `grok inspect` |
| 샌드박스 | `--sandbox off(기본)\|workspace\|devbox\|read-only\|strict`, Linux Landlock / macOS Seatbelt. **Windows 미지원**(문서 언급 없음) → Windows에서는 도구 목록 제한에만 기댄다 |
| 종료 코드 | 0, 1, 130(SIGINT), 143(SIGTERM) |
| 모델 | 개요 페이지에 Grok 4.7. CLI 기본 모델 `[미검증]` |
| 외부 설정 무시 | 다른 클라이언트 MCP 설정까지 읽으므로 **격리하려면 빈 작업 폴더 + `[compat.*]` 끄기 + 전용 홈**이 필요. 전용 홈 변수 이름 `[미검증]` |

### 4.2 xAI API
출처 `[문헌]`: 모델·가격 https://docs.grok.com/developers/models, 함수 호출 https://docs.grok.com/developers/tools/function-calling, 서버 도구 https://docs.grok.com/developers/tools/overview, 원격 MCP https://docs.grok.com/developers/tools/remote-mcp, 구조화 출력 https://docs.grok.com/developers/model-capabilities/text/structured-outputs, 스트리밍 https://docs.grok.com/developers/tools/streaming-and-sync, 모델 은퇴 https://docs.grok.com/developers/migration/may-15-retirement, 검색 https://docs.grok.com/guides/live-search.

- OpenAI SDK 호환: `base_url="https://api.x.ai/v1"`. Responses API(`/v1/responses`)가 주 경로, Chat Completions는 "legacy" 표기.
- 함수 호출: `{"type":"function", name, description, parameters}`, 병렬 기본(`parallel_tool_calls:false`로 끔), 스트리밍에서 함수 호출은 한 청크로 통째로 온다.
- 서버 도구: `web_search`, `x_search`, `code_interpreter`, 이미지 생성, Collections Search. 과금은 토큰 + 도구 호출(건당 가격 못 찾음). X Search 등은 입력만 있고 출력 없는 `custom_tool_call` 항목.
- 원격 MCP: `{"type":"mcp", server_url, server_label, allowed_tools?, authorization?, headers?}`. **"Only Streaming HTTP and SSE transports are supported."** → stdio 불가, xAI 서버가 URL에 닿아야 함. 우리 로컬 서버를 공개 URL로 열면 안 되므로 **쓰지 않는다**.
- 구조화 출력: Responses `text.format={"type":"json_schema","name","schema"}`, 함수 호출과 함께 사용 가능. 일부 키워드는 받되 강제하지 않음(`not`, `if/then/else`, `multipleOf`, `uniqueItems`, `contains`), 빈 `enum`·배열형 `items`·재귀 `$ref`는 400.
- 모델·가격(100만 토큰당, 입력/캐시 입력/출력, 20만 토큰 미만): `grok-4.7` $2.00/$0.50/$6.00, `grok-4.6` 같음, `grok-4.5` $2.00/$0.30/$6.00, `grok-4.3`(1M 컨텍스트) $1.25/$0.20/$2.50, `grok-4.20-0309-(non-)reasoning` $1.25/$0.20/$2.50. 20만 토큰 이상이면 요청 전체가 2배 요율.
- 은퇴(2026-05-15): `grok-4-1-fast-*`, `grok-4-fast-*`, `grok-4-0709`, `grok-3` → `grok-4.3`로 리다이렉트, `grok-code-fast-1` → `grok-build-0.1`(현재 모델 목록에는 없음).
- Live Search(`search_parameters`)는 공식 가이드에서 사라졌고 제3자 보고로는 410 반환 `[미검증]`. 대체는 Responses의 `web_search`/`x_search` 도구.
- 스트리밍 SSE 이벤트 이름은 문서에서 못 찾음 → OpenAI Responses SSE 이름과 같다고 가정하지 않는다 `[미검증]`.
- 제3자 CLI `superagent-ai/grok-cli`는 비공식이며 공식 `grok`으로 대체됨 `[미검증]`.
- 약관: 조사 못 함 `[미검증]`.

## 5. 능력 비교 요약

| 능력 | Claude Code `claude -p` (현재) | Codex `codex exec` | Grok Build `grok -p` | xAI API 자체 루프 | Cursor CLI(레거시) |
|---|---|---|---|---|---|
| 비대화 실행 | 예 `[관찰]` | 예 `[관찰]` | 예 `[문헌]` | 해당 없음(우리 코드) | `[미검증]` |
| MCP stdio | 예 | 예, 호출마다 `-c` 정의 `[관찰]` | 예(config.toml) `[문헌]`, 호출마다 정의 방법 `[미검증]` | 우리 루프가 프로세스 안 디스패치 | `[미검증]` |
| 도구 이벤트 스트림 | 예 | `mcp_tool_call` item `[문헌]`, 코드 모드에서 개별 발생 `[미검증]` | `streaming-messages-json`(Claude 형식) / `streaming-json`(ACP) `[문헌]` | 우리가 만든다 | `tool_call` started/completed `[미검증]` |
| 부분 메시지(증분) | 예(`--include-partial-messages`) | `item.updated` `[미검증]` | `--include-partial-messages` `[문헌]` | 스트리밍 텍스트 증분 `[문헌]` | `--stream-partial-output` `[미검증]` |
| 구조화 출력 | `--json-schema` | `--output-schema` | `--json-schema` `[부분 미검증]` | `text.format` json_schema | 없음 `[미검증]` |
| 셸·파일 도구 끄기 | `--tools ""` 완전 | **방법 확인 못 함**(코드 모드 `exec` 남음 `[관찰]`, 실행 여부 `[미검증]`) | `--tools`/`--disallowed-tools` `[문헌]` | 처음부터 없음 | 권한 deny `[미검증]` |
| 기본 프롬프트 교체 | `--system-prompt` | `model_instructions_file` `[관찰]` | `--system-prompt-override` `[문헌]` | 우리 것만 | `[미검증]` |
| 외부 설정 무시 | `--setting-sources ""`, `--strict-mcp-config` | `--ignore-user-config`, `--ignore-rules`, `--ephemeral` `[관찰]` | 다른 클라이언트 MCP 설정까지 읽음, 끄는 키 있음 `[문헌]` | 해당 없음 | `[미검증]` |
| 비용 보고 | `total_cost_usd` | 토큰만 | `total_cost_usd`(json) `[문헌]` | 토큰(가격표) | `[미검증]` |
| 웹 검색 | WebSearch/WebFetch | `web_search`(서버 측, 끄기 `web_search="disabled"`) | `WebSearch`/`WebFetch`, `--disable-web-search` | 서버 도구 `web_search` | `[미검증]` |
| Windows 샌드박스 | 해당 없음(도구 자체 없음) | read-only 정책 `[미검증 수준]` | 없음 | 해당 없음 | `[미검증]` |
