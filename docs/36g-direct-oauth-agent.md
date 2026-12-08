# 36g. CLI 설치 없는 OAuth 에이전트 방식: 조사 결과와 설계 방향

## 문서 정보
- 작성: 2026-12-08, 갱신 2026-12-09. 상태: **OpenAI SIWC 경로(`openai.siwc`)는 W1~W5 가 구현돼 있고(브랜치 `feat/siwc`) 실호출 확인(W7) 전이라 `routes.ADAPTERS["openai.siwc"]=False` 로 꺼 두었다(W7 승인 뒤 True 로 바꾼다). Claude·Google 방향은 사용자 결정 대기.**
- 상위 문서: [36-public-beta-plan](36-public-beta-plan.md). 관련 부록: [36a](36a-harness-executor.md)(하네스·실행기 경계), [36b](36b-login.md)(로그인·자격 증명), [36e](36e-default-login-impl.md)(경로·모델 선택·OAuth 계층 3절), [36f](36f-playground.md)(playground), [33](33-distribution-and-fe-shell.md) 7.1(의존성 추가 기준).
- 사용자 요구(2026-12-08): claude 외 제공자(codex, agy)는 CLI 설치를 전제하지 않고, 서비스 단일 바이너리 안의 에이전트(SDK 방식: 직접 API 호출과 최소 도구 루프)가 OAuth 로그인만으로 동작하길 기대한다. opencode·hermes·Aside·pi 가 하는 패턴과 같은 방식을 기대한다. claude 는 구독 로그인 제한 권고 때문에 CLI 기반이고, claude 도 Claude Code 클라이언트 모방 OAuth 로 기능 자체는 구현되길 기대한다(36e A-06).
- 확정된 결정(사용자, 2026-12-08): **OpenAI 는 Sign in with ChatGPT(SIWC) OAuth 직접 호출을 기본 경로로 하고, codex CLI 는 옵션 경로로 내린다.** 순서는 CLI 경로의 도구·웹 호출 보완(`wowweb` 웹 도구, codex MCP 자동 승인, agy 내장 도구 처리)을 확인한 뒤 OAuth 구현을 이어 간다.
- 근거 자료: 참고 구현 소스 얕은 복제(opencode `97c1d139`, pi-mono `902cd68`(pi-ai 1.8.0), hermes-agent `bd47a86d`)와 이 PC 의 Aside 설치본 2.26.1207.418(`--help`·파일 이름·manifest 만 읽음), 공식 문서 열람(SIWC 개발자 문서 전문·쿡북·도움말·Codex app-server 문서, 2026-12-08 사본 `D:/work-github/tmp/codex-sdk/siwc-*.md`·`siwc-full.txt`·`appserver.md`), 기사·검색 요약.
- 표기: `[관찰]` 소스·파일·실행으로 직접 확인, `[2차]` 기사·검색 요약·사용자 보고로만 확인(공식 원문 미확인), `[미검증]` 확인하지 못함, `[결정]` 사용자 결정.
- 식별자: 클라이언트 ID·시크릿 값은 이 문서에 쓰지 않고 `저장소@커밋:파일:줄` 로만 가리킨다. 개인정보는 쓰지 않는다.

## 0. 요약

1. **OpenAI 는 CLI 없이 갈 공식 경로가 있다.** SIWC 는 구독 사용량을 제3자 앱이 쓰게 하는 공식 프로그램이고, 로컬 오픈소스·개인 프로젝트는 별도 승인 없이 동적 등록으로 로그인한다. 사용자 토큰으로 `api.openai.com/v1/responses` 를 직접 부른다. opencode 는 SIWC 를 기본으로 하고 Codex 클라이언트 모방에는 legacy 라벨을 붙였다 `[관찰]`.
2. **Claude 는 구독 OAuth 모방이 동작은 하지만 조건이 계속 바뀐다.** 서버가 Claude Code 버전 하한과 과금 분류기로 제3자 요청을 가려 토큰당 과금(extra usage)으로 돌릴 수 있다 `[관찰: hermes·pi 소스 주석]`. 약관은 공식 인터페이스 전용으로 읽힌다 `[2차]`. 대안으로 `claude-agent-sdk` 휠에 `claude.exe` 가 동봉돼 있고 Aside 가 같은 바이너리를 쓴다 `[관찰]`.
3. **Google 은 열린 공식 경로가 없다.** Antigravity 약관은 제3자 소프트웨어 안에서 Antigravity 자격 증명을 쓰는 것을 금지하고 Antigravity CLI 의 헤드리스 사용은 허용한다 `[관찰: 약관 원문]`. pi 는 Google 지원을 제거했고 제3자 OAuth 사용 뒤 계정 정지 보고가 많다 `[2차]`. agy CLI 위임을 유지한다.
4. **SIWC 경로가 코드에 있다.** Responses 전송·실행기(`executors/openai_responses.py`), OAuth 엔진(`connect/oauth/*`), 인증 공급자(`connect/siwc_auth.py`), Route `openai.siwc`, 모델 목록 규칙이 있고 가짜 서버로만 시험했다. 실제 로그인·호출은 W7 실호출 확인(사용자 승인) 전이다(4·6절).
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
공식 문서(SIWC 개발자 문서 "ChatGPT plan usage in open-source apps" 묶음, 2026-12-08 열람) 기준이다 `[관찰: 공식 문서]`. 실제 서버로는 확인하지 않았다(W7 전).
- **등록·로그인**: 첫 로그인은 `client_id=dynamic_agent_client` 와 앱 이름 `agent_name_hint`(첫 등록에만), 설치별 `ext_agent_host_id`(필수, `urn:uuid:…` 를 설치마다 한 번 만들어 고정)를 보낸다. 승인 주소 `https://auth.openai.com/api/accounts/authorize`, `response_type=code`, PKCE S256, `state`·`nonce` 는 시도마다 새로. 리다이렉트는 `http://127.0.0.1:<포트>/auth/callback` 이고 포트만 바뀔 수 있다(`localhost` 금지, 경로 `/auth/callback` 고정). scope `openid profile email offline_access resource.invoke chatgpt.tokens.use.direct`, `resource=https://api.openai.com/v1`. 재로그인은 저장한 발급 client_id 를 쓰고 앱 이름을 뺀다(`id_token_hint`·`login_hint` 는 선택).
- **콜백**: `error=access_denied` 면 state 를 확인하고 멈춘다. 첫 등록 콜백은 `code`·`state`·발급 `client_id`(`oaiapp_…`)를 준다. 발급 client_id 가 없으면 등록 미완료이고 `dynamic_agent_client` 를 저장하면 안 된다. 재로그인 콜백은 client_id 를 뺄 수 있고, 다른 값이 오면 거부한다. 발급 client_id 는 코드 교환 전에 저장한다(코드가 만료돼도 다시 등록하지 않는다).
- **토큰**: `POST https://auth.openai.com/api/accounts/oauth/token`(폼, 발급 client_id, `code`, `code_verifier`, 같은 `redirect_uri`, `resource`, 비밀 없음). 응답 `access_token`·`refresh_token`·`id_token`·`token_type`·`expires_in`·`scope`·`earliest_refresh_at`. 액세스 1시간, 갱신 토큰 30일(갱신마다 새 30일 토큰으로 바뀐다). id 토큰은 JWKS 서명·발급자·대상(발급 client_id)·만료·nonce 를 확인하라고 한다. 받은 scope 에 `chatgpt.tokens.use.direct` 가 없으면 플랜 사용을 막는다(로그인은 남긴다).
- **갱신·폐기**: 갱신은 `grant_type=refresh_token`, 발급 client_id, `refresh_token`, `resource`, scope 없음. 같은 세션의 갱신은 직렬화한다. 거부 코드 `invalid_grant`·`invalid_refresh_token`·`token_expired`·`refresh_token_expired`·`refresh_token_invalidated`·`refresh_token_reused` 는 토큰을 지우고 다시 로그인, `invalid_client` 는 설정 오류. 로그아웃은 `openid-configuration` 의 `revocation_endpoint` 에 `token`·`token_type_hint=refresh_token`·client_id 를 폼으로 보내고 빈 200 이 성공(이미 무효여도 200). 실패해도 로컬 토큰은 지우고 원격 폐기가 확인되지 않았다고 알린다. client_id 대응과 호스트 id 는 남긴다.
- **호출**: `POST https://api.openai.com/v1/responses`, `Authorization: Bearer <사용자 토큰>`. `backend-api` 를 쓰지 않는다. 요청마다 `store:false`·`stream:true`. 지원하지 않는 필드 `background, conversation, max_output_tokens, max_tool_calls, metadata, moderation, multi_agent, prompt, prompt_cache_retention, safety_identifier, temperature, top_logprobs, top_p, truncation, user`. `previous_response_id` 는 HTTP 에서 쓰지 않고 이력을 매번 `input` 으로 보낸다. `role:"system"` 항목은 거부되고 `instructions` 나 developer 메시지를 쓴다.
- **도구**: 함수·custom 도구는 namespace 로 묶거나 `additional_tools` 입력 항목으로 넣는다. 호스팅 MCP·커넥터, file search, Code Interpreter, 이미지 생성, computer use, `tool_search` 는 지원하지 않고 `programmatic_tool_calling` 은 최상위 `tools` 에서 받지 않는다. 웹 검색은 모델·계정·작업 공간 정책 조건부다. Codex 실행 기록에서 본 `additional_tools` 항목 모양은 `{"type":"additional_tools","role":"developer","tools":[{"type":"namespace","name","description","tools":[{"type":"function","name","description","strict":false,"parameters"}]}]}` 다 `[관찰: pi.json]`.
- **응답**: `response.completed` 를 받아야 성공이다. 사용 한도는 스트림이 시작된 뒤 `response.failed`(`subscription_sharing_usage_limit_exceeded`·`_usage_unavailable`)로 올 수 있다. `response.incomplete`·`error`·끊긴 스트림은 따로 처리한다.
- **모델 목록**: `GET https://api.openai.com/v1/models`(같은 토큰) 응답 `models[]` 에서 `visibility:"list"` 만, 서버 순서 그대로, `display_name` 표시·`slug` 를 `model` 로. 계정을 바꾸면 다시 받는다. Codex app-server 의 `model/list` 는 동봉 목록일 수 있어 권한 확인으로 쓰지 않는다. opencode 는 `supported_in_api`·`supported_reasoning_levels`·`context_window` 도 읽는다 `[관찰 opencode]`.
- **오류 코드**: 표 4.1 참고. 공식 문서는 이 표가 전부가 아니라고 적는다. 받기 전 단계(direct admission)의 401·403·503 은 `{"detail":…}` 본문일 수 있고 코드로 읽으면 안 된다.
- **사용량**: 조회 API 가 없다. 앱은 "Manage usage" 동작으로 `https://chatgpt.com/settings/usage` 를 연다. Plus 의 5시간 한도는 플랜을 쓰는 모든 앱이 공유하고(Pro 는 없음) 앱별 주간 상한(전체 대비 퍼센트)을 사용자가 정한다. 한도에 닿으면 멈추고 다른 과금으로 넘어가지 않는다. 한도 코드만으로 리셋 시각을 추정하지 않는다.
- **대상 플랜**: 공식 출처끼리 다르다. 도움말은 Go·Plus·Pro·Business, 개발자 문서와 쿡북은 Plus·Pro 로 적는다(Business 는 관리자가 "Use ChatGPT plan" 을 허용해야 한다) `[관찰: 두 문서]`. 실제 범위는 `[미검증]`.
- **표기 조건**: 로그인 버튼 "Continue with ChatGPT"(또는 "Sign in with ChatGPT"), 플랜 사용 중 "Using ChatGPT plan" 과 "Manage usage". 오픈소스·개인 로컬 프로젝트는 승인 없이 쓰고 유료·호스팅 앱은 대기 명단이다.
- **Codex app-server 구성**(공식): 자식 환경 `ACCESS_TOKEN` 에 액세스 토큰을 넣고 `codex app-server --listen stdio:// -c model_provider="openai_chatgpt_plan" -c model_providers.openai_chatgpt_plan.base_url="https://api.openai.com/v1" -c …env_key="ACCESS_TOKEN" -c …wire_api="responses" -c …requires_openai_auth=false -c …supports_websockets=false`. `clientInfo.name` 은 `agent_name_hint` 와 같게. 토큰 갱신은 앱이 하고 새 토큰으로 app-server 를 다시 띄워 `thread/resume` 한다.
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

## 4. 우리 코드 현황 (브랜치 `feat/siwc`, 기점 `integ/p5-login` 4171dd1)
- `executors/loop.py` ToolLoop·LoopExecutor: 도구 교집합, StructuredOutput 답 도구, 스키마 위반 재시도 1회, 병렬 4, 턴·예산 상한, 취소, 비용 추정. 블록·이력 모양은 Messages 형식이고 이것이 전송 계층과의 중립 계약이다([36a](36a-harness-executor.md) 5.1). 이 브랜치는 `loop.py` 를 바꾸지 않았다 `[관찰]`.
- `executors/anthropic_messages.py`(`claude.oauth`): 표준 라이브러리 `http.client`, 비스트리밍, 401 갱신 1회, 허용 출처, 리다이렉트 거부, 취소 때 소켓 닫기.
- `executors/openai_responses.py`(`openai.siwc`): `ResponsesTransport`(SSE, 중립 블록 변환, 오류·한도 분류)와 `SiwcLoopExecutor`(`LoopExecutor` 하위 클래스, 클래스 속성 `caps`·`route_id`, wowweb 의 `WebFetch` 별칭, heartbeat, 한도 신호를 `extras["timing"]["limit"]` 에 싣는다) `[관찰]`.
- `tool_host.py`: MCP 서버를 프로세스 안에서 디스패치하고 확인되지 않은 서버만 stdio 자식으로 띄운다. `FACTORIES` 에 wowweb 가 있다(질의마다 새 객체라 호출 상한도 질의 단위).
- `connect/oauth/{pkce,receive,vault,refresh,adapters}.py`: 공용 엔진. 루프백 `127.0.0.1` 독점 묶기·한 번 받고 닫기·5분, DPAPI vault(평문 폴백 없음), 만료 5분 전 갱신·프로세스 안 단일 실행·잠금 파일·잠금 뒤 다시 읽기(CAS)·저장 뒤 반환, SIWC 어댑터 상수. `connect/siwc_auth.py`: 로그인·상태·로그아웃·자격 증명 공급·모델 목록 `[관찰]`.
- `connect/routes.py`: `openai.siwc`(`oauth_pkce`, 실행기 `SiwcLoopExecutor`, 고지 `transfer.openai`, policy `experimental`). `ADAPTERS["openai.siwc"]=False` 라 상태 `unavailable`(`adapter_missing`)이고 선택·로그인·추론 모두 막힌다. W7 에서 사용자가 승인한 실제 로그인·질의를 확인한 뒤 이 값을 True 로 바꾼다(시험은 이 값을 True 로 패치해 가짜 서버로 돈다). `ROUTE_SIG_FILES` 는 `loop.py`, `openai_responses.py`, `tool_host.py`, `oauth/adapters.py`, `wowweb_mcp.py`. `claude.oauth` 는 `ADAPTERS=False`(A-44) 그대로다.
- `connect/model_tiers.py`: `openai.siwc` 규칙(API 목록, `parse_siwc` = codex 목록 파서 + `supported_in_api` 거짓 제외, 계열 luna·sol·astra, 깊이 `param`, 모델 필수, 기본 단계는 미디엄).
- `usage.py`: `openai.siwc` 는 수집기가 없어 `source=none`·`unsupported` 이고 보기에 `manage_url`(ChatGPT 사용량 화면)을 싣는다([36h](36h-subscription-usage.md)).
- CLI 어댑터: `claude_cli.py`(유지), `codex_cli.py`(옵션 경로), `agy_cli.py`.

### 4.1 SIWC 오류 → 질의 오류 분류(`openai_responses._CODE_KIND`)
| 코드 | 상태 | 분류 | 한도 신호 |
|---|---|---|---|
| `subscription_sharing_usage_limit_exceeded` | 429, 스트림 중 `response.failed` | `rate_limited`(재시도 없음) | `reason=quota_exhausted`, `resets_at=None`, `scope=None` |
| 코드 없는 429 | 429 | `rate_limited` | `reason=rate_limited` |
| `subscription_sharing_user_not_eligible`, `_route_not_supported`, `chatpass_v2_scope_not_authorized`, `chatpass_v2_invalid_authorization_context`, 코드 없는 403 | 403 | `entitlement_missing` | 없음 |
| `subscription_sharing_invalid_user`, 401 | 401 | 갱신 1회 뒤 `auth_required` | 없음 |
| `subscription_sharing_unsupported_capability` | 400 | `unsupported_capability`(재시도 없음, `error.param` 은 예외의 `param`) | 없음 |
| `subscription_sharing_usage_unavailable`, `_user_unavailable` | 503 | 5xx 로 한 번 더, 그다음 `upstream_error`. 스트림 중이면 바로 `upstream_error` | 없음 |
| 그 밖의 `response.failed`·`error` 이벤트 | — | `response_failed`(분류 밖) | 없음 |
| `response.incomplete` 인데 쓸 항목 없음 | — | `incomplete`(분류 밖). 쓸 항목이 있으면 그 응답으로 계속(`stop_reason=incomplete:<사유>`) | 없음 |
| 끝 이벤트 없이 끊김, 60초 무이벤트 | — | `transient_network`(스트림이 시작됐으면 다시 보내지 않는다) | 없음 |

한도 신호는 공통 구조(`executors/limits.Limit`: `reason`, `resets_at`, `scope`, `source`, `feat/limithit`)와 같은 필드의 `SiwcLimit` 이고, 정규화는 `openai_responses.limit_from` 한 곳이다. 병합 때 `SiwcLimit` 을 `limits.Limit` 으로 바꾸면 된다. 사용자 한 줄 사유는 연결 계층의 `rate_limited` 문구와 "Manage usage" 링크다.

## 5. 설계 방향

하네스(`prompts.py`·`claude_runner.py`·`harness_*.py`)의 바이트는 바꾸지 않는다. 모든 변환은 실행기 어댑터 아래에서 한다.

### 5.1 실행기 구성
- `ClaudeCliExecutor`: 유지. 실행 파일 탐색 위치에 Agent SDK 휠 동봉 `claude` 를 추가하는 방안은 8절 D2·D4.
- `AgyCliExecutor`: 유지. `agy acp` 상주 방식은 검토 대상(ACP 의 MCP 주입·권한·스키마 지원은 `[미검증]`). 로그인은 `agy acp --login` 을 창 없는 자식으로 돌리고 사용자가 붙여 넣은 승인 코드를 stdin 으로 한 번 넘기는 방식이다(36e 4.3). 자격 증명은 `agy` 가 저장하고 와스크는 읽지 않으므로 공식 런타임 밖에서 자격 증명을 쓰는 일이 없다 `[설계 판단]`.
- `CodexCliExecutor`: 옵션 경로 `[결정]`. SIWC 실호출 확인(W7)이 끝나면 기본 목록에서 내리고 폴백으로만 둔다.
- `LoopExecutor(provider)`: 전송(`AnthropicMessages` | `OpenAIResponses` 신규) + 도구(`tool_host.py`) + 인증(`connect/oauth/*`).

### 5.2 구현 항목 (`openai.siwc` 는 1~9 가 구현돼 있다)
1. **`executors/openai_responses.py`**: `anthropic_messages.py` 와 같은 원칙(표준 라이브러리 `http.client`, 허용 출처 `https://api.openai.com` 만, 리다이렉트 거부, 401 이면 한 번 갱신 후 재시도, 취소 때 소켓 닫기). SSE 줄 파서, 60초 무이벤트 한도, 이벤트가 오면 실행 스레드가 heartbeat 를 낸다. 요청 본문 `store:false`, `stream:true`, `include ["reasoning.encrypted_content"]`, `reasoning.effort`(runtime 이 건 값만), 시스템 프롬프트는 하네스 바이트 그대로 `instructions`. 오류 분류는 4.1 표.
2. **ToolLoop 중립화**: `ToolLoop` 의 블록·이력 모양(Messages 형식)을 중립 계약으로 두고 변환은 전송이 맡는다([36a](36a-harness-executor.md) 5.1). 그래서 `loop.py` 는 바뀌지 않았다. `ResponsesTransport` 가 `function_call`·암호화 추론 항목·메시지를 받은 그대로(id 만 빼고) 되돌리고 `tool_result` 를 `function_call_output`(call_id)으로 바꾼다. StructuredOutput 답 도구 방식은 유지한다(`json_schema` 지원 여부와 무관). 답 도구만 `codex_cli.to_strict` 로 바꿔 `strict:true`, 도구 스키마는 원본 `strict:false`(`to_strict` 가 wowdb·wowlocal 의 `anyOf`·타입 없는 노드에서 `SchemaUnsupported` 를 낸다 `[관찰: tool-audit]`). 인자가 JSON 객체로 풀리지 않으면 ToolLoop 가 도구를 부르지 않고 오류 본문을 돌려준다(`loop.tool_args`).
3. **도구 호스트**: `tool_host.py` 를 그대로 쓴다. Windows 에서 stdio 자식에 `CREATE_NO_WINDOW`, 시간 초과로 보고한 호출은 나중에 잠금을 얻어도 실행하지 않는다(`TIMEOUT_NOT_RUN`).
4. **웹 도구**: 도구 호스트가 wowweb 를 프로세스 안에서 만들고(`FACTORIES["wowweb_mcp"]`, `main()` 과 같은 차단 규칙·질의당 4회·프록시 환경) 실행기가 `WebFetch` 라는 이름으로 보인다(`Capabilities.web="client"`). 웹 검색(`WebSearch`)은 제공하지 않는다: 호스팅 `web_search` 는 모델·계정 정책 조건부라 기본 경로로 삼지 않는다(D10).
5. **토큰**: [36e](36e-default-login-impl.md) 3.3·3.4 를 따른다. DPAPI vault(`<shell_dir>/vault/`), 평문 폴백 없음, 만료 5분 전 갱신, 프로세스 안 단일 실행 + 잠금 파일, `invalid_grant` 등이면 토큰을 지우고 expired. 레코드는 발급 client_id·계정 sub·이메일·토큰·만료·scope·플랜 사용 여부. 갱신 토큰은 교체되므로 저장을 마친 뒤 돌려준다. 로그아웃 때 revoke 한다. 설치별 호스트 id 는 `<shell_dir>/siwc_host.json` 에 한 번 만들고 로그에 쓰지 않는다.
6. **취소·재인증**: `CancelToken` 이 소켓을 닫는다. 401 이 갱신 뒤에도 오면 `auth_required` 로 끝나고 FE 재로그인 버튼으로 잇는다.
7. **Capabilities**: `owns_tool_loop=False`, `structured="schema"`, `partial=False`, `tool_events=True`, `web="client"`, `hard_isolation=True`, `cost="tokens"`. 클래스 속성이라 runtime 의 `route_web` 이 읽는다.
8. **모델 단계·추론 깊이**: `GET /v1/models` 를 인증 공급자의 `list_models` 가 받고 `model_tiers` 가 `visibility:"list"`·`supported_in_api` 로 거른 뒤 계열(luna·sol·astra)로 단계를, `supported_reasoning_levels` 로 깊이를 정한다. 모델 id 를 코드에 두지 않는다. Responses 는 모델이 필수라 "모델 없이 보내는 제공자 기본" 이 없다: 목록이 비거나 단계에 맞는 모델이 없으면 `model_unresolved` 로 질의를 거부한다(D9).
9. **캐시 서명**: Route `openai.siwc`, `ROUTE_SIG_FILES` 는 `loop.py`, `openai_responses.py`, `tool_host.py`, `oauth/adapters.py`, `wowweb_mcp.py`. 기존 경로의 캐시와 전역 epoch 는 영향받지 않는다.

이전 감사 지적(S1~S10)의 처리:

| | 지적 | 처리 |
|---|---|---|
| S1 | 답 검증 전 `strip_nulls` | ToolLoop 이 이미 한다. 엄격 답 스키마의 null 을 지운 뒤 검사하는 시험이 있다 |
| S2 | 도구 스키마 `strict:false`, `to_strict` 는 답 스키마용 | 그대로 구현 |
| S3 | wowweb 를 `FACTORIES` + `web="client"` | 그대로 구현(`WebAliasHost`) |
| S4 | incomplete·최대 토큰(추론 모델) | `max_output_tokens` 를 보낼 수 없다. `response.incomplete` 는 쓸 항목이 있으면 그 응답으로 계속하고 없으면 `incomplete` 로 끝난다 |
| S5 | 비용·예산 정규화 | 단가표 밖 모델이라 `cost_usd=None`, 토큰만 센다. `budget_usd` 는 이 경로에서 걸리지 않는다(턴 상한만, D12) |
| S6 | `store:false` 이력 재전송 비용 | 매 턴 전체 이력을 다시 보낸다. 도구 결과는 호스트가 6만 자에서 자른다. 캐시 키(`prompt_cache_key`)는 지원 `[미검증]` 이라 설정으로만 둔다(D11) |
| S7 | Responses 왕복 형식 | 오류 결과는 본문 앞 `[도구 오류]` 표지, 인자 JSON 파싱 실패는 원문을 넘겨 `tool_args` 가 오류 본문, 강제 선택은 답 도구만 + `required`(D8), 암호화 추론 항목 되돌리기 |
| S8 | 스트리밍·하트비트(60초 무이벤트) | 소켓 읽기 한도 60초, 이벤트마다 heartbeat(1초 간격 이상) |
| S9 | 429 처리·salvage | 429 는 재시도하지 않고 `rate_limited`(salvage 건너뜀 분류). 한도 신호를 싣는다 |
| S10 | `route_id`·`caps` 생성자 인자 | `LoopExecutor` 생성자 인자 그대로, 하위 클래스는 클래스 속성으로도 둔다 |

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

| 묶음 | 내용 | 상태 | 시험 |
|---|---|---|---|
| W1 | ToolLoop 중립화 | 구현(중립 계약 = 현행 블록 모양, 변환은 전송) | 기존 루프 시험 회귀 없음 |
| W2 | `openai_responses.py` | 구현 | 모의 Responses 서버(`testdata/mock_responses.py`): 본문 모양·미지원 필드, 도구 호출 왕복, 암호화 추론 되돌리기, 401 갱신, 429·`subscription_sharing_*` 분류, 스트림 중 실패, incomplete, 무이벤트 한도, 리다이렉트·출처 거부, 취소, heartbeat |
| W3 | SIWC 인증, Route `openai.siwc` | 구현(`ADAPTERS` False 로 꺼 둠) | 모의 인증 서버(`testdata/mock_oauth.py`)와 가짜 브라우저: 등록·재로그인 파라미터, 교환 전 저장, state·client_id·nonce·계정 불일치, 플랜 scope 없음, 갱신 교체·CAS·단일 실행, `invalid_grant`, 폐기, 포트 점유, DPAPI 실패, `ADAPTERS` 스위치 행렬 |
| W4 | `/v1/models` → `model_tiers` | 구현 | 가짜 목록(visibility·supported_in_api·깊이) |
| W5 | wowweb 프로세스 안 생성 + `WebFetch` 별칭 | 구현 | 차단 대상·호출 상한·원래 이름 거부 |
| W6 | `cli_locate` 가 동봉 claude 를 찾게 함(D2 결정 뒤) | 대기 | 가짜 설치 폴더 |
| W7 | 실호출 확인 절차 | 대기(사용자 승인) | 사용자 승인 뒤 SIWC 로그인 1회와 질의 3~5개(도구, 구조화 답, 취소). 결과는 보고서에 남긴다. 코드에는 관문 장치가 없다: 그 전까지 `routes.ADAPTERS["openai.siwc"]=False` 로 두면 선택·로그인·추론이 `adapter_missing` 으로 막히고, 확인 뒤 그 값을 `True` 로 바꾼다(36e 4.4 선택 가능 규칙) |

시험은 모두 127.0.0.1 가짜 서버로만 돈다. 시험 모듈은 네트워크 가드(`testdata/net_guard.py`)로 루프백 밖 이름 해석·접속을 막는다. 표시 조건(2.1)의 화면 문구("Continue with ChatGPT", "Using ChatGPT plan", "Manage usage")는 FE 묶음이 맡는다(D7).

## 7. 결정 목록

| ID | 항목 | 선택지 | 권고 | 상태 |
|---|---|---|---|---|
| D1 | OpenAI 경로 | (a) SIWC 직접 (b) Codex 모방 직접 (c) codex CLI 유지 | (a) 기본, (c) 폴백, (b) 하지 않음 | **확정: (a) 기본, codex CLI 는 옵션** |
| D2 | Claude 에서 CLI 설치 단계를 없애는 방법 | (A) SDK 동봉 `claude` (B) OAuth 모방 LoopExecutor(B3a) (C) 현행(사용자가 Claude Code 설치) | (A) 기본. (B)는 약관 위험·extra usage 과금·버전 하한 추적 비용을 받아들일 때만 실험 경로(기본 꺼짐, 위험 고지) | 대기 |
| D3 | Google | (a) agy 유지 (b) Cloud Code 직접 (c) per-user quota | (a). (b)는 정지 보고가 몰린 경로, (c)는 공개 프로그램을 확인하지 못함 | 대기(권고 (a)) |
| D4 | 동봉 claude 배포 방식 | 필수 의존 / 선택 의존 / 첫 실행 다운로드 | 선택 의존 또는 첫 실행 다운로드(라이선스 확인 뒤) | 대기 |
| D5 | 웹 도구 | 제공자 내장 / 우리 `web_fetch` | 우리 `web_fetch` | 권고 |
| D6 | 약관 위험 수용 범위 | 공식 프로그램만 기본 / 모방 포함 | 공식 프로그램(SIWC, Agent SDK)만 기본으로 켠다. 모방은 기본 꺼짐 + 고지 | 대기 |
| D7 | 표시(A-06·A-07) | — | SIWC 실호출 확인(W7)이 끝나면 OpenAI 카드를 "ChatGPT 로그인" 으로 바꾸고 로그인 버튼 "Continue with ChatGPT", "Using ChatGPT plan"·"Manage usage" 를 보인다 | 권고 |
| D8 | 도구 배치·강제 선택 | (a) 최상위 `tools` 의 namespace (b) `additional_tools` 입력 항목 / 강제: (가) 답 도구만 + `required` (나) `{"type":"function","name"}` | (a)+(가). 설정 `WASK_SIWC_WIRE=tools=…,force=…` 로 바꿀 수 있다. 실제 서버에서 어느 쪽이 받는지 `[미검증]` | 대기(W7 에서 확인) |
| D9 | 모델 목록이 비었을 때 | (a) `model_unresolved` 로 거부 (b) 목록 첫 항목 (c) 모델 id 고정 | (a). Responses 는 모델이 필수다. 기본 단계는 미디엄(sol) | 대기 |
| D10 | 웹 검색 | (a) 없음(WebFetch 만) (b) 호스팅 `web_search` 를 설정으로 켬 | (a). (b)는 정책 조건부·출처 표기 모양 `[미검증]` | 대기 |
| D11 | 시스템 프롬프트 위치·캐시 키 | `instructions` / 맨 앞 developer 메시지, `prompt_cache_key` 켬·끔 | `instructions`, 캐시 키 끔(공식 문서 문구 그대로). opencode 는 GPT-6.2 가 developer 메시지만 캐시한다고 적는다 → W7 에서 캐시 적중을 보고 정한다 | 대기 |
| D12 | 예산 | 턴 상한만 / 토큰 상한 추가 | 턴 상한만(구독 한도는 ChatGPT 설정이 관리) | 대기 |
| D13 | id 토큰 서명 | (a) 클레임만 확인(발급자·대상·만료·nonce, TLS 로 발급자 확인) (b) JWKS 받아 RS256 검증(표준 라이브러리 `pow` 로 약 40줄) | (a) 지금, (b)는 W7 전에 넣을지 결정 | 대기 |
| D14 | 앱 이름(`agent_name_hint`)·재로그인 힌트 | 이름 값, `id_token_hint` 보낼지 | "WoW Forever Ask", 힌트는 보내지 않는다(승인 주소가 화면·로그에 남을 수 있어서) | 대기 |
| D15 | 경로 표기·기본 목록 | `experimental` 로 시작 / W7 확인 뒤 `default`, codex.cli 를 옵션으로 | W7 확인 전 `experimental`, 확인 뒤 D1 대로 기본 | 대기 |

## 8. 미검증 목록
- Anthropic 현재 정책: 2026-06-15 크레딧 풀이 적용 중인지, Agent SDK 를 쓰는 제3자 앱이 구독 로그인을 받아도 되는 조건. 공식 원문 미확인.
- SIWC(실제 서버로 확인한 것이 없다, W7): 대상 플랜(공식 출처끼리 다름), namespace·`additional_tools` 중 어느 배치를 받는지와 돌아오는 `function_call` 의 이름에 namespace 접두가 붙는지, 강제 `tool_choice` 모양, 되돌리는 항목의 id 를 빼야 하는지, `json_schema`(`text.format`)·`prompt_cache_key`·호스팅 `web_search` 지원, `revocation_endpoint` 의 실제 주소(코드 값은 opencode 에서 본 주소), 승인 화면에서의 앱 이름 표시, `earliest_refresh_at` 의 의미, 오류 코드 전체.
- 동봉 `claude.exe` 의 휠 안 경로·라이선스, 동봉본으로 웹 로그인(`claude auth login`)을 할 수 있는지.
- agy 질의 창이 창 없음 플래그 적용 뒤에도 뜨는지(뜬다면 창 주인 프로세스), `agy acp` 의 기능 범위.
- Google 이 제3자 앱에 여는 공식 등록 프로그램이 있는지.
- Aside 의 Google 처리 방식.
