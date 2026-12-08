# 36g. CLI 설치 없는 OAuth 에이전트 방식: 조사 결과와 설계 방향

## 문서 정보
- 작성: 2026-12-08. 상태: **조사 완료, 설계 방향 일부 확정(OpenAI), 나머지는 사용자 결정 대기.** 구현은 아직 없다.
- 상위 문서: [36-public-beta-plan](36-public-beta-plan.md). 관련 부록: [36a](36a-harness-executor.md)(하네스·실행기 경계), [36b](36b-login.md)(로그인·자격 증명), [36e](36e-default-login-impl.md)(경로·모델 선택·OAuth 계층 3절), [36f](36f-playground.md)(playground), [33](33-distribution-and-fe-shell.md) 7.1(의존성 추가 기준).
- 사용자 요구(2026-12-08): claude 외 제공자(codex, agy)는 CLI 설치를 전제하지 않고, 서비스 단일 바이너리 안의 에이전트(SDK 방식: 직접 API 호출과 최소 도구 루프)가 OAuth 로그인만으로 동작하길 기대한다. opencode·hermes·Aside·pi 가 하는 패턴과 같은 방식을 기대한다. claude 는 구독 로그인 제한 권고 때문에 CLI 기반이고, claude 도 Claude Code 클라이언트 모방 OAuth 로 기능 자체는 구현되길 기대한다(36e A-06).
- 확정된 결정(사용자, 2026-12-08): **OpenAI 는 Sign in with ChatGPT(SIWC) OAuth 직접 호출을 기본 경로로 하고, codex CLI 는 옵션 경로로 내린다.** 순서는 CLI 경로의 도구·웹 호출 보완(`wowweb` 웹 도구, codex MCP 자동 승인, agy 내장 도구 처리)을 확인한 뒤 OAuth 구현을 이어 간다.
- 근거 자료: 참고 구현 소스 얕은 복제(opencode `97c1d139`, pi-mono `902cd68`(pi-ai 1.8.0), hermes-agent `bd47a86d`)와 이 PC 의 Aside 설치본 2.26.1207.418(`--help`·파일 이름·manifest 만 읽음), 공식 문서 열람, 기사·검색 요약.
- 표기: `[관찰]` 소스·파일·실행으로 직접 확인, `[2차]` 기사·검색 요약·사용자 보고로만 확인(공식 원문 미확인), `[미검증]` 확인하지 못함, `[결정]` 사용자 결정.
- 식별자: 클라이언트 ID·시크릿 값은 이 문서에 쓰지 않고 `저장소@커밋:파일:줄` 로만 가리킨다. 개인정보는 쓰지 않는다.

## 0. 요약

1. **OpenAI 는 CLI 없이 갈 공식 경로가 있다.** SIWC 는 구독 사용량을 제3자 앱이 쓰게 하는 공식 프로그램이고, 로컬 오픈소스·개인 프로젝트는 별도 승인 없이 동적 등록으로 로그인한다. 사용자 토큰으로 `api.openai.com/v1/responses` 를 직접 부른다. opencode 는 SIWC 를 기본으로 하고 Codex 클라이언트 모방에는 legacy 라벨을 붙였다 `[관찰]`.
2. **Claude 는 구독 OAuth 모방이 동작은 하지만 조건이 계속 바뀐다.** 서버가 Claude Code 버전 하한과 과금 분류기로 제3자 요청을 가려 토큰당 과금(extra usage)으로 돌릴 수 있다 `[관찰: hermes·pi 소스 주석]`. 약관은 공식 인터페이스 전용으로 읽힌다 `[2차]`. 대안으로 `claude-agent-sdk` 휠에 `claude.exe` 가 동봉돼 있고 Aside 가 같은 바이너리를 쓴다 `[관찰]`.
3. **Google 은 열린 공식 경로가 없다.** Antigravity 약관은 제3자 소프트웨어 안에서 Antigravity 자격 증명을 쓰는 것을 금지하고 Antigravity CLI 의 헤드리스 사용은 허용한다 `[관찰: 약관 원문]`. pi 는 Google 지원을 제거했고 제3자 OAuth 사용 뒤 계정 정지 보고가 많다 `[2차]`. agy CLI 위임을 유지한다.
4. **우리 코드에는 직접 호출 쪽 틀이 이미 있다.** `executors/loop.py`(ToolLoop), `executors/anthropic_messages.py`, `tool_host.py`, `connect/oauth/*`(빈 틀)가 있다. 새로 쓸 것은 Responses 전송, 루프의 전송 중립화, SIWC 인증이다(6절).
5. **약관 사실의 대부분은 2차 출처다.** 결정 전에 공식 원문을 다시 확인한다(4절, 11절).

## 1. 참고 구현 4종

### 1.1 opencode (TypeScript)
- **OpenAI 기본 = SIWC** (`packages/core/src/plugin/provider/chatgpt.ts:20-70, 278, 478-503`).
  - 첫 로그인은 `client_id=dynamic_agent_client` 로 보내고 콜백이 발급 client_id 를 돌려준다. 루프백 `http://127.0.0.1:<임의 포트>/auth/callback`, PKCE S256, state·nonce. `agent_name_hint`, `ext_agent_host_id` 를 함께 보낸다.
  - scope: `openid profile email offline_access resource.invoke chatgpt.tokens.use.direct`, `resource=https://api.openai.com/v1`.
  - 토큰·폐기: `auth.openai.com/api/accounts/oauth/{token,revoke}`.
  - 모델 목록: `GET https://api.openai.com/v1/models`(Bearer). `slug`, `supported_in_api`, `context_window`, `supported_reasoning_levels` 를 읽는다.
  - 재시도하지 않는 오류 코드(`:55-64`): `subscription_sharing_{usage_limit_exceeded,user_not_eligible,unsupported_capability,route_not_supported}`, `chatpass_v2_scope_not_authorized`.
  - 소스 주석: 토큰 공유는 `/responses/compact` 를 지원하지 않는다.
- **OpenAI legacy**: Codex 클라이언트 OAuth, `chatgpt.com/backend-api/codex` (`openai.ts:31-64`).
- **Claude**: `@anthropic-ai/claude-agent-sdk` 로 로컬 `claude` 를 돌린다(`provider/claude-agent/*`). 안내문은 "Claude Code 를 설치하고 `claude auth login` 을 실행". Claude Code 의 WebSearch 를 웹 검색 제공자로도 쓴다.
- **Google**: `google-ai-plan`(`google-ai-plan.ts:15-40, 98-105, 172-190`). 기능 플래그 뒤, Google AI Ultra 전용, 주석상 허용 목록에 오른 데스크톱 클라이언트, DPoP, scope `generative-language.peruserquota`.
- **시스템 프롬프트**: GPT-6.2 는 `instructions` 가 아니라 맨 앞 developer 메시지로 보내야 캐시된다(`CHANGELOG.md:650`).
- 소스에 Google 데스크톱 클라이언트 시크릿이 평문으로 있다(값은 적지 않는다).

### 1.2 pi (TypeScript)
- **Anthropic OAuth**(`auth/oauth/anthropic.ts:14-28`): PKCE, 인가 `claude.ai/oauth/authorize`, 토큰 `platform.claude.com/v1/oauth/token`, 루프백 `localhost:53692/callback` 또는 코드 복사 방식. scope `org:create_api_key user:profile user:inference user:sessions:claude_code user:mcp_servers user:file_upload`.
- **Anthropic 요청 모방**(`api/anthropic-messages.ts:109-114, 1141, 1178-1198, 1279, 1375-1380`): `sk-ant-oat` 토큰을 Bearer, user-agent `claude-cli/<버전>`, `x-app: cli`, beta `claude-code-20250219`·`oauth-2025-04-20`, 시스템 첫 블록 "You are Claude Code, Anthropic's official CLI for Claude.", 도구 이름을 Claude Code 이름으로 바꿈(주석 "Stealth mode").
- **경고 문구**(`interactive-mode.ts:349`): 제3자 하네스 사용은 extra usage 에서 토큰당 과금되고 구독 한도가 아니다. 공식 구독 표(`docs/subscriptions.md`)에 Claude 가 없다.
- **Codex 모방**(`auth/oauth/openai-codex.ts`, `api/openai-codex-responses.ts`): `auth.openai.com/oauth/{authorize,token}`, 루프백 `localhost:1455`, 장치 코드, 호출 `chatgpt.com/backend-api/codex/responses`, 헤더 `chatgpt-account-id`(JWT 클레임), `OpenAI-Beta: responses=experimental`, `originator`. 본문 `store:false` 필수, `include ["reasoning.encrypted_content"]`.
- **SIWC**(`auth/oauth/openai-chatgpt.ts`): opencode 와 같은 동적 등록, 루프백 `127.0.0.1:1455`, 만료 3분 전 갱신, 설치별 UUID. 문서 표기 "Go, Plus, Pro and Business plans".
- **Google 제거**: 0.71.0(2026-04-30) 변경 이력 "Removed built-in Google Gemini CLI and Google Antigravity support, including … OAuth"(`packages/ai/CHANGELOG.md:1467-1471`).
- 구조: 제공자마다 스트림 함수(`api/*.ts`, 1.7~1.9k줄)가 있고 그 위에서 작은 루프가 정규 이벤트를 받는다.

### 1.3 hermes (Python, MIT)
- Anthropic 인증은 PKCE 로 직접 받거나 `~/.claude/.credentials.json`·macOS 키체인을 빌린다(`agent/anthropic_credentials.py:1-40`).
- `agent/anthropic_adapter.py`: `:240` OAuth 전용 beta 헤더. `:242-252` 식별 정보가 없으면 간헐적으로 500, 모델 계열마다 Claude Code 최소 버전이 오름(`claude_code_version_too_old` 400), 설치된 `claude` 버전을 감지해 하한으로 보내고 못 하면 폴백 버전. `:355` 시스템 접두 "You are Claude Code…". `:357-362` 과금 분류기가 도구 스키마·문장 지문으로 제3자를 가려 extra usage 로 돌린다("You're out of extra usage" 400)고 주석에 적고 도구 이름을 별칭으로 바꾼다. `:618-628` 밑줄 하나짜리 `mcp_` 도구 이름은 제3자 지문, `mcp__` 는 통과.
- Google 구독 OAuth 경로는 없고 Vertex 와 agy CLI 사용 스킬만 있다. Codex 는 `agent/codex_*.py`.

### 1.4 Aside (이 PC 설치본)
- `--help`: "openai-codex uses a connected ChatGPT subscription". `--effort` 는 off·minimal·low·medium·high·xhigh·max·ultrabrowse.
- `~/.aside/claude-agent/<해시>/<uuid>/` 에 `claude.exe`(약 422MB)와 `manifest.json`(`id: claude-agent-sdk`, `target: win32-x64`, sha256)이 있다. Aside 가 Agent SDK 의 claude 바이너리를 받아 관리한다. 이 바이너리로 어떻게 로그인하는지는 `[미검증]`.

### 1.5 비교
| | Claude | OpenAI | Google |
|---|---|---|---|
| opencode | Agent SDK + 로컬 claude | SIWC 기본 + Codex legacy | 허용 목록 클라이언트(플래그 뒤, Ultra 전용) |
| pi | OAuth 모방 + 과금 경고 | SIWC + Codex | 제거 |
| hermes | 모방 + 분류기 회피 | Codex | 없음(Vertex, agy 스킬) |
| Aside | SDK 바이너리 자동 관리 | Codex 구독 | `[미검증]` |

## 2. 제공자별 직접 호출 계약

### 2.1 OpenAI — SIWC `[결정: 기본 경로]`
- **로그인**: PKCE S256, 루프백 `127.0.0.1`(pi 는 1455 고정, opencode 는 임의 포트), 첫 로그인은 `dynamic_agent_client` 로 등록하고 발급 client_id 를 저장, scope·resource 는 1.1. refresh 가 되고 로그아웃에서 revoke 를 부른다. 비밀 키나 파트너 키가 필요 없다(공식 문서).
- **호출**: `POST https://api.openai.com/v1/responses`, Bearer 사용자 토큰. 모델 목록 `GET /v1/models`.
- **기능**: 함수 도구는 된다 `[관찰]`. `json_schema` 출력과 내장 `web_search` 는 `[미검증]`(`unsupported_capability` 오류가 있어 일부 기능은 거부될 수 있다). `/responses/compact` 는 안 된다.
- **대상 플랜**: 출처마다 다르다. OpenAI 도움말은 Plus·Pro, pi 문서는 Go·Plus·Pro·Business `[미검증]`.
- **사용량** `[2차]`: Plus 는 연결된 앱 전체가 5시간 창 하나를 공유하고 앱별 주간 상한이 있으며, 상한에 닿으면 멈춘다(제3자 과금으로 넘어가지 않는다). 사용자는 `chatgpt.com/settings/usage` 에서 한도를 조정한다.
- **표기 조건**(공식 문서): 로그인 버튼 라벨은 "Continue with ChatGPT" 또는 "Sign in with ChatGPT", 플랜 사용 중에는 "Using ChatGPT plan" 표시와 "Manage usage" 동작을 보인다. 배포 전에 OpenAI 약관과 DevKit 라이선스(`github.com/openai/sign-in-with-chatgpt-devkit`)를 읽는다.
- **Codex 모방**(비공식): `chatgpt.com/backend-api/codex/responses`, Codex CLI 클라이언트 ID 재사용, `store:false` 필수. 허용·금지를 말하는 공식 문구는 찾지 못했다 `[미검증]`. opencode 는 legacy 로 내렸다.

### 2.2 Claude
- **모방 계약**(pi·hermes 소스가 일치 `[관찰]`): PKCE, 인가 `claude.ai/oauth/authorize`, 토큰 `platform.claude.com/v1/oauth/token`, Messages API 에 Bearer 와 beta `claude-code-20250219,oauth-2025-04-20`, UA `claude-cli/<버전>`, `x-app: cli`, 시스템 접두.
- **서버 쪽 판정**: 모델 계열마다 Claude Code 버전 하한이 오르고, 과금 분류기가 도구 이름·스키마·문장으로 제3자를 가려 extra usage 로 돌린다. 모방이 동작해도 구독 한도가 아니라 토큰당 과금이 될 수 있다.
- **공식 대안**: `claude-agent-sdk` 0.2.190(2026-12-04, MIT; 의존 anyio·jsonschema·mcp·sniffio). 플랫폼 휠에 CLI 가 동봉된다(win 156MB, mac 168~175MB, linux 175~178MB `[관찰: PyPI JSON]`). 휠 안 경로와 `claude.exe` 의 라이선스는 `[미검증]`.

### 2.3 Google
- agy 1.5.26 `[관찰]`: 실행마다 language server 를 별도 프로세스로 띄워 localhost 임의 포트로 통신한다. 로그에 `codeAssist=true`, `default-cli-project` 가 찍힌다(백엔드는 Cloud Code 비공개 API 계열). `--help` 에 `--effort low|medium|high|xhigh|max`, `--model`, `--json-schema`, `--settings`, `--sandbox`, `acp`(Agent Client Protocol stdio 서버), `models`, `usage` 가 있다.
- CLI 없는 직접 경로 둘 다 막혀 있다: (i) Cloud Code 직접 호출은 pi 가 제거했고 정지 보고가 몰렸다. (ii) Gemini API per-user quota 는 허용 목록에 오른 클라이언트만, Ultra 전용이다. 우리 앱을 등록할 공개 프로그램은 찾지 못했다 `[미검증]`.
- agy 모델 id(`gemini-<버전>-<계열>-<강도>`)와 Gemini API 모델 이름의 대응은 `[미검증]`. 이름 끝의 low·medium·high 는 모델 크기가 아니라 추론 깊이다([36e](36e-default-login-impl.md) 2.5).

## 3. 사용 조건과 위험

이 절의 Anthropic·OpenAI 사실은 기사·검색 요약이다 `[2차]`. Google Antigravity 약관 6항만 원문을 읽었다 `[관찰]`. 결정 전에 공식 원문을 다시 확인한다.

### 3.1 Anthropic
- 약관(2026-02 무렵): 구독 OAuth 토큰은 공식 인터페이스(Claude.ai, Claude Code 등) 전용이다 `[2차]`. 공식 문서(법적 고지·Agent SDK 개요, 날짜 없음 `[관찰]`): 제3자 개발자가 claude.ai 로그인이나 구독 한도를 자기 제품에 제공하는 것은 사전 승인이 없으면 허용하지 않고, 제품에는 API 키 인증을 쓰며, 사용자의 구독 자격 증명을 대신 중계하지 않는다. 예외는 사용자가 수정하지 않은 Claude Code 바이너리에 본인 구독으로 로그인하는 경우다.
- 2026-04-04: 제3자 하네스 사용은 extra usage 로 넘어갔다 `[2차]`(pi·hermes 소스 문구와 일치 `[관찰]`).
- 2026-05-13 발표: 2026-06-15 부터 Agent SDK·`claude -p`·Agent SDK 기반 제3자 앱을 별도 월 크레딧(Pro $20 / Max5x $100 / Max20x $200)으로 계산. 재허용으로 보도한 곳과 보류로 보도한 곳이 갈리고 지원 문서 문구도 판마다 다르다. 현재 적용 여부는 `[미검증]`.
- 우리 방침(개인용 로컬, 서버 없음, 본인 구독)과의 관계: 보도된 약관은 운영 주체가 아니라 공식 인터페이스인지로 가른다. 개인용 로컬이라는 사실만으로 모방이 허용 범위에 들어간다는 근거는 찾지 못했다 `[2차]`.

### 3.2 OpenAI
- SIWC 는 공식 프로그램이다. 사용자가 동의 화면에서 앱 이름을 보고 승인한다. 로컬 오픈소스·개인 프로젝트는 승인 없이 쓰고, 상용·호스팅 앱은 제한 시험(대기 명단)이다 `[관찰: 공식 문서 열람]`.
- Codex 클라이언트 ID 재사용의 허용·금지 공식 문구는 찾지 못했다 `[미검증]`.

### 3.3 Google
- Antigravity 추가 약관 6항 `[관찰: 원문 열람, 날짜 표시 없음]`: Antigravity 서비스가 제공한 자격 증명(OAuth 토큰 등)을 공식 Antigravity 런타임 밖의 제3자 소프트웨어·도구·서비스에서 직접 쓰는 것과, Antigravity 하네스를 외부 에이전트 루프·추론 백엔드의 원시 모델 프록시로 쓰는 것을 금지한다. 허용: 제3자 사용자 인터페이스로 감싸기(agent client protocol), 다른 하네스에서 도구·하위 에이전트로 호출, Antigravity CLI 헤드리스 모드. 위반하면 Antigravity 접근이 정지될 수 있고 더 넓은 Google 계정에는 영향이 없다고 적혀 있다.
- Gemini CLI·Code Assist 의 "Google 로그인" 은 2026-06-18 에 개인용 구독·무료 사용 제공을 멈췄다(공식 블로그·FAQ `[관찰]`).
- 제3자 OAuth 사용 뒤 계정 제한을 겪었다는 포럼 보고가 있다(사용자 증언, 공식 발표 아님 `[2차]`).
- 공개 클라이언트 ID 를 재사용하면 서버는 그 요청을 해당 클라이언트(Gemini CLI·Antigravity·opencode)가 보낸 것으로 본다.

## 4. 우리 코드 현황 (통합 브랜치 `integ/p5-login`)
- `executors/loop.py` ToolLoop: 도구 교집합, StructuredOutput 답 도구, 스키마 위반 재시도 1회, 병렬 4, 턴·예산 상한, 취소, 비용 추정. `LoopExecutor.for_runtime` 은 `rt.auth(route).credential_provider()` 와 `rt.tool_host_factory` 를 덕 타이핑으로 받는다. 메시지 모양이 Anthropic `tool_use`/`tool_result` 에 묶여 있다 `[관찰]`.
- `executors/anthropic_messages.py`: 표준 라이브러리 `http.client`, 비스트리밍, 401 갱신 1회, 허용 출처 제한, 리다이렉트 거부, 오류 분류, 취소 때 소켓 닫기.
- `tool_host.py`: MCP 서버를 프로세스 안에서 디스패치하고 확인되지 않은 서버만 stdio 자식으로 띄운다. 계약은 `list_tools`, `call`, `servers_info`, `close`.
- `connect/oauth/{adapters,pkce,receive,refresh,vault}.py`, `connect/claude_oauth_auth.py`: 빈 틀(B3a). 설계는 [36e](36e-default-login-impl.md) 3절(PKCE, 루프백 5분, DPAPI vault, 만료 5분 전 갱신).
- `connect/routes.py` 의 `claude.oauth` 는 `ADAPTERS=False`(A-44). `ROUTE_SIG_FILES` 가 경로별 캐시 서명을 만든다.
- CLI 어댑터: `claude_cli.py`(유지), `codex_cli.py`, `agy_cli.py`. agy 질의 프로세스는 `CREATE_NO_WINDOW` 로 띄운다(콘솔 앱이라 플래그가 없으면 질의마다 창이 뜬다). agy 안의 language server·MCP 자식이 새 창을 만드는지는 `[미검증]`.

## 5. 설계 방향

하네스(`prompts.py`·`claude_runner.py`·`harness_*.py`)의 바이트는 바꾸지 않는다. 모든 변환은 실행기 어댑터 아래에서 한다.

### 5.1 실행기 구성
- `ClaudeCliExecutor`: 유지. 실행 파일 탐색 위치에 Agent SDK 휠 동봉 `claude` 를 추가하는 방안은 8절 D2·D4.
- `AgyCliExecutor`: 유지. `agy acp` 상주 방식은 검토 대상(ACP 의 MCP 주입·권한·스키마 지원은 `[미검증]`). 로그인은 `agy acp --login` 을 창 없는 자식으로 돌리고 사용자가 붙여 넣은 승인 코드를 stdin 으로 한 번 넘기는 방식이다(36e 4.3). 자격 증명은 `agy` 가 저장하고 와스크는 읽지 않으므로 공식 런타임 밖에서 자격 증명을 쓰는 일이 없다 `[설계 판단]`.
- `CodexCliExecutor`: 옵션 경로 `[결정]`. SIWC 실호출 확인(W7)이 끝나면 기본 목록에서 내리고 폴백으로만 둔다.
- `LoopExecutor(provider)`: 전송(`AnthropicMessages` | `OpenAIResponses` 신규) + 도구(`tool_host.py`) + 인증(`connect/oauth/*`).

### 5.2 구현 항목
1. **`executors/openai_responses.py`(신규)**: `anthropic_messages.py` 와 같은 원칙(표준 라이브러리, 허용 출처 `https://api.openai.com` 만, 리다이렉트 거부, 401 이면 한 번 갱신 후 재시도). 오류 매핑 `subscription_sharing_*` → `rate_limited` 또는 `entitlement_missing`. 요청 본문 `store:false`, `include ["reasoning.encrypted_content"]`, `reasoning.effort`, 도구는 `type: function`. 시스템 프롬프트는 하네스 바이트 그대로 맨 앞 developer 입력 항목으로 넣는다.
2. **ToolLoop 중립화**: 전송이 응답을 중립 블록(`text | thinking | tool_call(id,name,input)`)과 usage 로 정규화하고, 이력 변환도 전송이 맡는다(`tool_result` ↔ `function_call_output`, `function_call` 항목과 암호화 추론 항목은 받은 그대로 되돌려 보낸다). StructuredOutput 답 도구 방식은 유지한다(함수 도구로 스키마를 받으므로 `json_schema` 지원 여부와 무관). 답 스키마의 엄격 변환은 `codex_cli.to_strict` 를 재사용하고, ToolLoop 는 답을 검사하기 전에 원 스키마 기준으로 null 을 지운다(`strip_nulls`, 이미 적용). **도구 스키마에는 `to_strict` 를 쓰지 않고 원본을 `strict:false` 함수 도구로 보낸다**: `to_strict` 는 `anyOf`·타입 없는 노드를 쓰는 도구 스키마(wowdb 3개, wowlocal 6개 등)에서 `SchemaUnsupported` 를 낸다 `[관찰: D:/work-github/tmp/tool-audit/null_and_strict.py]`. 도구 호출 인자가 JSON 객체로 풀리지 않으면 ToolLoop 는 도구를 부르지 않고 오류 본문을 돌려준다(`loop.tool_args`). `LoopExecutor` 의 `route_id`·`caps` 는 생성자 인자다. Anthropic 경로의 기존 루프 시험은 모두 그대로 통과해야 한다.
3. **도구 호스트**: `tool_host.py` 를 그대로 쓴다. Windows 에서 stdio 자식에 `CREATE_NO_WINDOW` 를 넘기고(`stdio_popen_kw`), 시간 초과로 보고한 호출은 나중에 잠금을 얻어도 실행하지 않는다(`TIMEOUT_NOT_RUN`).
4. **웹 도구**: 도구 호스트에 우리 `web_fetch`(차단 방식, 허용 사이트 목록 없음; CLI 경로 보완 브랜치 `feat/webtools` 의 `wowweb` 와 같은 차단 규칙)를 두어 모든 경로가 같은 도구를 쓰게 한다(`Capabilities.web="client"`). 제공자 내장 검색은 지원 여부와 출처 표기 모양이 제각각이라 기본 경로로 삼지 않는다.
5. **토큰**: [36e](36e-default-login-impl.md) 3.3·3.4 를 따른다. DPAPI vault, 평문 폴백 없음, 만료 5분 전 갱신, 프로세스 안 단일 실행 + 잠금 파일, `invalid_grant` 이면 expired. SIWC 레코드는 발급 client_id·refresh·만료·scope. refresh 는 토큰을 교체하므로 저장을 마친 뒤에 종료한다. 로그아웃 때 revoke 를 부른다. 설치별 UUID(`ext_agent_host_id`)는 사용자 데이터 폴더에 한 번 만들고 로그에 쓰지 않는다.
6. **취소·재인증**: 기존 `CancelToken` 이 소켓을 닫는다. 401 뒤에는 `auth_required` 로 끝내고 FE 재로그인 버튼으로 잇는다.
7. **Capabilities**: `owns_tool_loop=False`, `structured="schema"`, `partial=False`, `tool_events=True`, `web="client"`, `hard_isolation=True`, `cost="tokens"`.
8. **모델 단계·추론 깊이**: `model_tiers.py` 가 `GET /v1/models` 의 `supported_in_api`·`supported_reasoning_levels` 로 단계(default·light·medium·high)를 (모델, 추론 깊이) 쌍에 대응시킨다. 모델 id 를 코드에 고정하지 않고 제공자 목록이 비면 제공자 기본으로 폴백한다([36e](36e-default-login-impl.md) 2.5).
9. **캐시 서명**: 새 Route(예: `openai.siwc`)를 두고 `ROUTE_SIG_FILES` 는 `loop.py`, `openai_responses.py`, `tool_host.py`, `oauth/adapters.py`. 기존 경로의 캐시는 영향받지 않는다.

### 5.3 라이브러리 ([33](33-distribution-and-fe-shell.md) 7.1 기준)
| 후보 | 라이선스·크기 | 판단 |
|---|---|---|
| 표준 라이브러리 `http.client` | — | 권고. 현행과 같고 의존성이 늘지 않는다. 스트리밍이 필요해지면 SSE 줄 파서는 100줄 안쪽 |
| `httpx` 0.29.0 | BSD-3, 71KB(+httpcore·anyio·certifi·idna) | 스트리밍·HTTP/2 가 필요할 때의 대안 |
| `openai` 3.66.0 | Apache-2.0, 2.4MB(+httpx2·pydantic·jiter) | 비권고. 무겁고 갱신·출처 제한을 우리가 다시 감싸야 한다 |
| `claude-agent-sdk` 0.2.190 | MIT, 동봉 바이너리 라이선스 `[미검증]`, win 휠 156MB | 동봉 `claude.exe` 를 쓰는 용도로만. 필수 의존(설치가 그만큼 커짐) / 선택 의존 `wask[claude]` / 첫 실행 때 받아 해시 검증(Aside 방식) 중 택일 |

### 5.4 하지 않는 것
- 도구 이름·스키마를 별칭으로 바꿔 제공자의 과금 분류기를 피하는 위장(hermes 방식)은 하지 않는다. 제공자의 과금 통제를 우회하는 일이다.
- Codex 클라이언트 ID 를 재사용하는 모방 경로는 만들지 않는다(공식 SIWC 가 있다).
- Google 직접 호출(Cloud Code, per-user quota)은 만들지 않는다.

## 6. 작업 분해

| 묶음 | 내용 | 규모 | 시험 |
|---|---|---|---|
| W1 | ToolLoop 중립화 | 약 200줄 변경 | 기존 루프 시험 전부 회귀 없음 |
| W2 | `openai_responses.py` | 약 350줄 | 가짜 Responses 서버: 도구 호출 왕복, 암호화 추론 항목 되돌리기, 401 갱신, 429·`subscription_sharing_*` 분류, 리다이렉트 거부, 취소 |
| W3 | SIWC 인증: pkce, 루프백 수신, 동적 등록, vault, refresh, revoke, Route `openai.siwc` | 약 600줄 | 가짜 OAuth 서버: 콜백 client_id, state 불일치, refresh 교체, `invalid_grant`, 포트 점유 |
| W4 | `/v1/models` → `model_tiers` | 작음 | 가짜 응답 |
| W5 | `web_fetch`(`feat/webtools` 의 차단 규칙 재사용) | 작음~중간 | 차단 대상·크기 상한 |
| W6 | `cli_locate` 가 동봉 claude 를 찾게 함(D2 결정 뒤) | 작음 | 가짜 설치 폴더 |
| W7 | 실호출 확인 절차 | — | 사용자 승인 뒤 SIWC 로그인 1회와 질의 3~5개(도구, 구조화 답, 취소). 결과는 보고서에 남긴다. 코드에는 관문 장치가 없다: 그 전까지 `routes.ADAPTERS["openai.siwc"]=False` 로 두면 선택·로그인·추론이 `adapter_missing` 으로 막히고, 확인 뒤 그 값을 `True` 로 바꾼다(36e 4.4 선택 가능 규칙) |

선행: CLI 경로의 도구·웹 호출 보완(`feat/webtools`: `wowweb`, codex MCP 자동 승인, agy 내장 도구 처리) 확인 `[결정]`. W7 은 사용자 승인 전에는 실제 로그인·유료 호출을 하지 않는다. 표시 조건(2.1)은 W3 에 포함한다.

## 7. 결정 목록

| ID | 항목 | 선택지 | 권고 | 상태 |
|---|---|---|---|---|
| D1 | OpenAI 경로 | (a) SIWC 직접 (b) Codex 모방 직접 (c) codex CLI 유지 | (a) 기본, (c) 폴백, (b) 하지 않음 | **확정: (a) 기본, codex CLI 는 옵션** |
| D2 | Claude 에서 CLI 설치 단계를 없애는 방법 | (A) SDK 동봉 `claude` (B) OAuth 모방 LoopExecutor(B3a) (C) 현행(사용자가 Claude Code 설치) | (A) 기본. (B)는 약관 위험·extra usage 과금·버전 하한 추적 비용을 받아들일 때만 실험 경로(기본 꺼짐, 위험 고지) | 대기 |
| D3 | Google | (a) agy 유지 (b) Cloud Code 직접 (c) per-user quota | (a). (b)는 정지 보고가 몰린 경로, (c)는 공개 프로그램을 확인하지 못함 | 대기(권고 (a)) |
| D4 | 동봉 claude 배포 방식 | 필수 의존 / 선택 의존 / 첫 실행 다운로드 | 선택 의존 또는 첫 실행 다운로드(라이선스 확인 뒤) | 대기 |
| D5 | 웹 도구 | 제공자 내장 / 우리 `web_fetch` | 우리 `web_fetch` | 권고 |
| D6 | 약관 위험 수용 범위 | 공식 프로그램만 기본 / 모방 포함 | 공식 프로그램(SIWC, Agent SDK)만 기본으로 켠다. 모방은 기본 꺼짐 + 고지 | 대기 |
| D7 | 표시(A-06·A-07) | — | SIWC 실호출 확인(W7)이 끝나면 OpenAI 카드를 "ChatGPT 로그인" 으로 바꾼다 | 권고 |

## 8. 미검증 목록
- Anthropic 현재 정책: 2026-06-15 크레딧 풀이 적용 중인지, Agent SDK 를 쓰는 제3자 앱이 구독 로그인을 받아도 되는 조건. 공식 원문 미확인.
- SIWC: 대상 플랜(Plus·Pro 만인지 Go·Business 도 되는지), `web_search`·`json_schema` 지원 여부, 인가·토큰 엔드포인트의 정확한 계약(공개 소스에서 확인한 것 외), 헤더, 오류 코드 전체.
- 동봉 `claude.exe` 의 휠 안 경로·라이선스, 동봉본으로 웹 로그인(`claude auth login`)을 할 수 있는지.
- agy 질의 창이 창 없음 플래그 적용 뒤에도 뜨는지(뜬다면 창 주인 프로세스), `agy acp` 의 기능 범위.
- Google 이 제3자 앱에 여는 공식 등록 프로그램이 있는지.
- Aside 의 Google 처리 방식.
