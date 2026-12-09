# 36g. CLI 설치 없는 OAuth 에이전트 방식: 조사 결과와 설계 방향

## 문서 정보
- 작성: 2026-12-08, 갱신: 2026-12-09. 상태: **OpenAI 방향 확정. SIWC 경로(`openai.siwc`)는 W1~W5 를 구현했고 실호출 확인(W7)을 2026-12-09 에 마쳐 `routes.ADAPTERS["openai.siwc"]=True` 로 켜 두었다(9절 W7 결과). Claude 는 공식 `claude` 첫 실행 받기(D2·D4·D6)를 구현(브랜치 `feat/claudefetch`, 5.3·W6). 나머지는 사용자 결정 대기.**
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
4. **SIWC 경로가 코드에 있다.** Responses 전송·실행기(`executors/openai_responses.py`), OAuth 엔진(`connect/oauth/*`), 인증 공급자(`connect/siwc_auth.py`), Route `openai.siwc`, 모델 목록 규칙이 있다. 가짜 서버 시험에 더해 W7 에서 실제 로그인·모델 목록·질의 3개를 확인했다(4·6절, 9절).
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
공식 문서(SIWC 개발자 문서 "ChatGPT plan usage in open-source apps" 묶음, 2026-12-08 열람) 기준이다 `[관찰: 공식 문서]`. 실제 서버로의 확인은 W7 결과(9절)에 있다.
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
- **공식 대안**: `claude-agent-sdk` 0.2.190(2026-12-04, MIT; 의존 anyio·jsonschema·mcp·sniffio). 플랫폼 휠에 CLI 가 동봉된다(win 156MB, mac 168~175MB, linux 175~178MB `[관찰: PyPI JSON]`).
- **동봉본 = 공식 릴리스** `[관찰]`: 휠의 `claude_agent_sdk/_bundled/claude.exe`(2.1.337, 381,035,680 B, sha256 `22c67de3…44a9a`)는 `https://downloads.claude.ai/claude-code-releases/2.1.337/manifest.json` 의 `platforms.win32-x64` checksum·size 와 바이트가 같고, Authenticode 서명자는 `Anthropic, PBC` 다. SDK 패키지는 MIT 지만 바이너리는 All rights reserved 이고 Commercial Terms 를 따르며 재배포 권리 조항이 없다. 그래서 와스크는 바이너리를 싣지 않고, 사용자 PC 가 공식 릴리스 채널에서 직접 받게 한다(5.3).
- **공식 설치 스크립트의 흐름** `[관찰]`: `$BASE/latest` → `$BASE/<버전>/manifest.json` 의 `platforms.<플랫폼>.checksum`(sha256)·`size` → `$BASE/<버전>/<플랫폼>/claude.exe` 받기 → SHA256 비교(다르면 지우고 끝냄). `BASE=https://downloads.claude.ai/claude-code-releases`. 응답은 압축 없는 원본(버전별 약 300~420MB). manifest 필드는 version, commit, buildDate, platforms(darwin-arm64/x64, linux-arm64/x64(+musl), win32-x64/arm64 각각 binary·checksum·size). `manifest.json.sig`(PGP)가 있으나 키 지문의 공식 출처를 확인하지 못해 쓰지 않는다.
- **Aside 의 구조** `[관찰]`: `~/.aside/claude-agent/<A>/CURRENT` 와 `<A>/<uuid>/{claude.exe, manifest.json}`. `<A>` 는 manifest.json 의 sha256(내용 주소)이고 CURRENT 는 uuid 폴더 이름이다(받아 검증한 뒤 포인터만 바꾼다).

### 2.3 Google
- agy 1.5.26 `[관찰]`: 실행마다 language server 를 별도 프로세스로 띄워 localhost 임의 포트로 통신한다. 로그에 `codeAssist=true`, `default-cli-project` 가 찍힌다(백엔드는 Cloud Code 비공개 API 계열). `--help` 에 `--effort low|medium|high|xhigh|max`, `--model`, `--json-schema`, `--settings`, `--sandbox`, `acp`(Agent Client Protocol stdio 서버), `models`, `usage` 가 있다.
- CLI 없는 직접 경로 둘 다 막혀 있다: (i) Cloud Code 직접 호출은 pi 가 제거했고 정지 보고가 몰렸다. (ii) Gemini API per-user quota 는 허용 목록에 오른 클라이언트만, Ultra 전용이다. 우리 앱을 등록할 공개 프로그램은 찾지 못했다 `[미검증]`.
- agy 모델 id(`gemini-<버전>-<계열>-<강도>`)와 Gemini API 모델 이름의 대응은 `[미검증]`. 이름 끝의 low·medium·high 는 모델 크기가 아니라 추론 깊이다([36e](36e-default-login-impl.md) 2.5).

## 3. 사용 조건과 위험

이 절의 OpenAI 사실과 Anthropic 의 날짜별 변경은 기사·검색 요약이다 `[2차]`. Anthropic 공식 문서 문구(3.1 첫 항목)와 Google Antigravity 약관 6항은 원문을 읽었다 `[관찰]`.

### 3.1 Anthropic
- 약관(2026-02 무렵): 구독 OAuth 토큰은 공식 인터페이스(Claude.ai, Claude Code 등) 전용이다 `[2차]`. 공식 문서(법적 고지·Agent SDK 개요, 날짜 없음 `[관찰]`): 제3자 개발자가 claude.ai 로그인이나 구독 한도를 자기 제품에 제공하는 것은 사전 승인이 없으면 허용하지 않고, 제품에는 API 키 인증을 쓰며, 사용자의 구독 자격 증명을 대신 중계하지 않는다. 예외는 사용자가 수정하지 않은 Claude Code 바이너리에 본인 구독으로 로그인하는 경우다.
- 2026-04-04: 제3자 하네스 사용은 extra usage 로 넘어갔다 `[2차]`(pi·hermes 소스 문구와 일치 `[관찰]`).
- 공식 문서 원문 `[관찰]`: "Anthropic does not permit third-party developers to offer Claude.ai login into their own applications ... developers may not collect, store, or intermediate Claude.ai credentials or session tokens — sign-in must complete through Anthropic's own flow." 예외: "an end user signing in to the unmodified Claude Code binary with their own Claude subscription". 이 예외를 쓰는 조건으로 읽히는 것: 바이너리를 고치지 않는다, 내장 인증 방식(API 키 포함)을 없애거나 끄거나 제한하지 않는다, 사용자 본인이 인증한다, "Claude Code" 이름·로고를 제품 이름에 쓰지 않는다(평문 서술만).
- 와스크의 적용: 공식 바이너리를 고치지 않고 실행하며, 로그인은 `claude auth login --claudeai`(Anthropic 의 브라우저 로그인)이고 와스크는 자격 증명을 받거나 저장하지 않는다(저장소는 Claude Code 의 `~/.claude`). 다만 구독 전용 방침에 따라 자식 환경에서 `ANTHROPIC_*`·`CLAUDE_CODE_OAUTH_*` 를 빼고(`child_env.DENY_PREFIXES`) API 키 인증 방식을 막는다(`claude_cli_auth.BLOCKED_METHODS`). 이것이 "내장 인증 방식을 제한하지 않는다" 조건과 충돌하는지는 사용자 검토 항목이다 `[미검증]`.
- 2026-05-13 발표: 2026-06-15 부터 Agent SDK·`claude -p`·Agent SDK 기반 제3자 앱을 별도 월 크레딧(Pro $20 / Max5x $100 / Max20x $200)으로 계산. 이 크레딧 풀은 보류 상태다: 2026-10-30 지원 문서는 SDK·`claude -p`·제3자 앱 사용이 아직 구독 사용 한도에서 차감된다고 적는다 `[관찰: 조사 보고]`.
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
- `connect/routes.py`: `openai.siwc`(`oauth_pkce`, 실행기 `SiwcLoopExecutor`, 고지 `transfer.openai`, policy `experimental`). `ADAPTERS["openai.siwc"]=True` 라 일반 선택 가능 규칙(36e 4.4)을 따른다. 값을 False 로 바꾸면 상태 `unavailable`(`adapter_missing`)이 되어 선택·로그인·추론이 모두 막힌다(시험은 두 값을 모두 다룬다). `ROUTE_SIG_FILES` 는 `loop.py`, `openai_responses.py`, `tool_host.py`, `oauth/adapters.py`, `wowweb_mcp.py`. `claude.oauth` 는 `ADAPTERS=False`(A-44) 그대로다.
- `connect/model_tiers.py`: `openai.siwc` 규칙(API 목록, `parse_siwc` = codex 목록 파서 + `supported_in_api` 거짓 제외, 계열 luna·sol·astra, 깊이 `param`, 모델 필수, 기본 단계는 라이트(luna)이고 깊이 기본은 정하지 않는다).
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
- `ClaudeCliExecutor`: 유지. 사용자가 설치한 claude 가 없으면 와스크가 받은 공식 claude 를 실행한다(5.3, D2·D4).
- `AgyCliExecutor`: 유지. `agy acp` 상주 방식은 검토 대상(ACP 의 MCP 주입·권한·스키마 지원은 `[미검증]`). 로그인은 창 없는 `agy acp` 에 ACP `authenticate(oauth-personal)` 를 보내 agy 가 브라우저를 여는 자동 로그인이고, 보조로 `agy acp --login` 에 붙여 넣은 승인 코드를 stdin 으로 한 번 넘기는 방식이 있다(36e 4.3). 자격 증명은 `agy` 가 저장하고 와스크는 읽지 않으므로 공식 런타임 밖에서 자격 증명을 쓰는 일이 없다 `[설계 판단]`.
- `CodexCliExecutor`: 옵션 경로 `[결정]`. SIWC 실호출 확인(W7)이 끝나면 기본 목록에서 내리고 폴백으로만 둔다.
- `LoopExecutor(provider)`: 전송(`AnthropicMessages` | `OpenAIResponses` 신규) + 도구(`tool_host.py`) + 인증(`connect/oauth/*`).

### 5.2 구현 항목 (`openai.siwc` 는 1~9 가 구현돼 있다)
1. **`executors/openai_responses.py`**: `anthropic_messages.py` 와 같은 원칙(표준 라이브러리 `http.client`, 허용 출처 `https://api.openai.com` 만, 리다이렉트 거부, 401 이면 한 번 갱신 후 재시도, 취소 때 소켓 닫기). SSE 줄 파서, 60초 무이벤트 한도, 이벤트가 오면 실행 스레드가 heartbeat 를 낸다. 요청 본문 `store:false`, `stream:true`, `include ["reasoning.encrypted_content"]`, `reasoning.effort`(runtime 이 건 값만), 시스템 프롬프트는 하네스 바이트 그대로 `instructions`. 오류 분류는 4.1 표.
2. **ToolLoop 중립화**: `ToolLoop` 의 블록·이력 모양(Messages 형식)을 중립 계약으로 두고 변환은 전송이 맡는다([36a](36a-harness-executor.md) 5.1). 그래서 `loop.py` 는 바뀌지 않았다. `ResponsesTransport` 가 `function_call`·암호화 추론 항목·메시지를 받은 그대로(id 만 빼고) 되돌리고 `tool_result` 를 `function_call_output`(call_id)으로 바꾼다. StructuredOutput 답 도구 방식은 유지한다(`json_schema` 지원 여부와 무관). 답 도구만 `codex_cli.to_strict` 로 바꿔 `strict:true`, 도구 스키마는 원본 `strict:false`(`to_strict` 가 wowdb·wowlocal 의 `anyOf`·타입 없는 노드에서 `SchemaUnsupported` 를 낸다 `[관찰: tool-audit]`). 선택 인자를 null 로 보내도 우리 도구 서버 5개는 "미지정"으로 받는다(tools/call 입구가 최상위 null 인자를 지운다, [36a](36a-harness-executor.md) 6.3). 인자가 JSON 객체로 풀리지 않으면 ToolLoop 가 도구를 부르지 않고 오류 본문을 돌려준다(`loop.tool_args`).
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
| `claude-agent-sdk` 0.2.190 | MIT, 동봉 바이너리는 All rights reserved(재배포 권리 없음), win 휠 156MB | 쓰지 않는다. 같은 바이너리를 공식 릴리스 채널에서 첫 실행 때 받는다(아래) |

**공식 claude 받기**(D2 (A)·D4 첫 실행 받기·D6 공식 프로그램만, 코드 `wask/connect/claude_fetch.py`·`install_api.py`):
- 원천: `https://downloads.claude.ai/claude-code-releases/<버전>/<플랫폼>/claude.exe` 하나. 같은 scheme·host·port 로의 리다이렉트만 따라가고 그 밖은 `redirect_refused`. 실행 중에 `latest`·manifest 를 받지 않는다.
- 신뢰의 뿌리: 코드의 상수 표 `RELEASES`(버전, 플랫폼, sha256, 크기). 지금 값은 `2.1.337 win32-x64 22c67de30d21ccd540329b9c81d045f023338be79ebfbce700be8656bae44a9a 381035680` 하나다. 표에 없는 플랫폼(mac, linux, win32-arm64)은 "지원 안 함"이고 버튼을 보이지 않는다. 와스크 릴리스마다 manifest 를 보고 새 줄을 **덧붙이고 이전 줄은 남긴다**(받기는 플랫폼의 마지막 줄을 쓰고, CURRENT 는 표에 있는 sha 만 믿으므로 줄을 지우면 이미 받은 claude 가 "설치 안 됨" 이 되고 380MB 폴더가 남는다). `cli_locate.CLAUDE.tested_max` 도 함께 올린다(시험이 둘의 관계를 본다).
- 받기: `<뿌리>/<sha256>.part` 에 스트리밍으로 쓴다. 시작 전에 디스크 여유가 크기 × 1.2 이상인지 본다(`disk_full`). 연결이 끊기면 `.part` 를 남기고 다음 받기에서 `Range` 로 잇는다(206 의 시작 위치가 맞지 않거나 200·416 이면 처음부터). 크기를 넘는 순간 멈춘다. 취소하면 `.part` 를 지운다.
- 검증: 크기와 sha256 이 표와 같아야 한다(필수). Windows Authenticode 서명 유효 + 서명자 `Anthropic, PBC` 확인(WinVerifyTrust, 폐기 확인 없음·네트워크 없음)은 선택 플래그 `verify_signature` 이고 기본은 끈다(해시 고정이 이미 바이트를 확정한다).
- 설치: `<뿌리>/<sha256>/<uuid>/claude.exe` 로 옮긴 뒤 `<뿌리>/CURRENT`(내용 `<sha256>/<uuid>`)를 원자적으로 바꾼다. 중간에 실패하면 CURRENT 는 그대로다. 이전 uuid 폴더·다른 판의 `.part` 는 최선 노력으로 지운다(실행 중이라 잠긴 파일은 남는다). 막 쓴 exe 를 백신이 잡고 있으면 옮기기를 0.5초 간격으로 10번까지 다시 한다.
- 뿌리: `%LOCALAPPDATA%\wask-runtime\claude`(정식·dev 변형이 한 벌을 같이 쓴다). 환경 변수 `WASK_CLAUDE_RUNTIME_DIR` 로 바꾼다. 정의는 `wask_paths.claude_runtime_root` 한 곳이다.
- 찾기 순서(`cli_locate`): 사용자 지정 경로(있으면 그것만) → PATH 의 `claude.exe` → 알려진 위치(`~/.local/bin`, `%APPDATA%\npm`)의 `claude.exe` → **받은 claude**(CURRENT, 크기 확인) → 래퍼(`.cmd`·`.bat`). 사용자가 직접 설치한 claude 가 늘 먼저다.
- 자동 갱신: 와스크가 띄우는 claude 자식(질의, 상태, 로그인, 터미널)에는 늘 `DISABLE_AUTOUPDATER=1` 을 준다(`child_env.CLI_FIXED`). 받은 claude 가 스스로 바뀌거나 `~/.local/bin` 에 설치하지 않게 한다.
- 하지 않는 것: `claude install` 실행(PATH·`~/.local/bin` 변경), 바이너리 수정, `~/.claude` 읽기·쓰기, GPG 서명 확인.
- API(대시보드, W1~W7 가드와 감사): `GET /api/providers/claude.cli/install`(지원 여부·버전·크기·받은 버전·진행 중 작업), `POST …/install` 본문 `{"consent": true, "version": "<표의 버전>"}`(202, 동의가 없으면 422 `consent_required`, 속도 2회/60초), `GET …/install/{id}`(받은 바이트·전체·사유), `POST …/install/{id}/cancel`. 거부 코드: `already_installed`(쓸 수 있는 claude.exe 가 이미 있음), `install_in_progress`, `version_mismatch`, `unsupported_platform`. 작업 사유 코드: `offline`·`http_error`·`redirect_refused`·`size_mismatch`·`hash_mismatch`·`signature_invalid`·`disk_full`·`cancelled`·`install_failed`.
- 화면: 설정의 claude.cli 행이 "설치 안 됨" 이면 `공식 Claude Code 받기` 버튼 → 동의 대화상자("Anthropic 의 공식 Claude Code(버전, 약 363 MB)를 Anthropic 배포 서버에서 직접 받습니다 … 사용에는 Anthropic 의 약관이 적용됩니다", 확인 상자 뒤 `동의하고 받기`) → 진행률과 `받기 취소` → 완료하면 상태를 다시 확인해 행이 "로그아웃" 이 되고 `로그인` 버튼이 켜진다. 실패하면 사유 한 줄과 `다시 받기`.

**수동 시험 절차**(실제 받기 1회, 사용자): 자동 시험은 가짜 HTTP 서버만 쓰고 실제 배포 서버에 접속하지 않는다. 이 PC 에는 직접 설치한 claude 가 있어 그대로는 받기 버튼이 보이지 않는다(사용자 설치본 우선). 사용자 지정 경로(`cli_paths.claude`)는 지정하면 그것만 보므로 아래 순서로 한다.
1. C: 여유가 적으면 사용자 환경 변수 `WASK_CLAUDE_RUNTIME_DIR` 를 D: 의 빈 폴더로 정하고 와스크(서비스)를 다시 시작한다(서비스 프로세스가 새 값을 봐야 한다). 받는 데 약 460MB 여유가 필요하고, 부족하면 `disk_full` 이 맞는 동작이다.
2. 버튼을 보이게 하려고 설정 파일의 `cli_paths.claude` 를 없는 경로(예: `D:\none\claude.exe`)로 두고 모델 선택 화면을 연다. Claude · 로컬 CLI 행이 "설치 안 됨" 이고 `공식 Claude Code 받기` 버튼이 보인다.
3. `공식 Claude Code 받기` → 확인 상자 → `동의하고 받기`. 받은 크기(약 363MB)와 걸린 시간을 적는다. 완료 뒤에도 행은 "설치 안 됨" 으로 남는다(2번의 지정 경로가 받은 것을 가린다). 버튼을 다시 누르지 않는다(또 받는다).
4. 받기 폴더에 `CURRENT` 와 `<sha256>\<uuid>\claude.exe` 가 생겼는지, `.part` 가 남지 않았는지 본다. `cli_paths.claude` 를 CURRENT 가 가리키는 `claude.exe` 의 전체 경로로 바꾸고 `연결 확인` 을 누른다. 행에 버전 2.1.337 이 보이면 받은 claude 가 실제로 실행된 것이다.
5. 받은 claude 는 직접 설치한 claude 와 같은 `~/.claude` 를 쓴다. 이미 로그인돼 있으면 곧바로 "로그인됨" 이 된다. 질문 1개가 답하는지 본다. (선택) 로그인 흐름까지 보려면 `연결 해제` 뒤 `로그인` 을 누르는데, 이때 직접 설치한 Claude Code 도 함께 로그아웃된다.
6. (선택) 2번 상태에서 받는 중 `받기 취소`, 받는 중 네트워크 끊기 → 다시 받기에서 이어 받기를 본다.
7. 끝나면 `cli_paths.claude` 를 지워 평소대로 돌린다(받은 폴더는 남겨도 되고, 와스크를 끈 뒤 지워도 된다).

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
| W6 | 공식 claude 첫 실행 받기(5.3): `claude_fetch`·`install_api`, `cli_locate` 의 받은 claude 탐색, 대시보드 버튼 | 구현(`feat/claudefetch`) | 가짜 HTTP 서버(정상·해시·크기·끊김 재개·Range 불일치·416·404·리다이렉트·느린 응답 취소·디스크 부족), 원자 설치, 찾기 순서, 서명, 동의·쓰기 가드 |
| W7 | 실호출 확인 절차 | 완료(2026-12-09) | 사용자가 로그인 화면을 진행해 로그인 1회, 모델 목록, 질의 3개(경로 지정 질의: 도구 사용 구조화 답 2개, 취소 1개)를 확인했다. 결과는 9절 W7 결과. 확인 뒤 `routes.ADAPTERS["openai.siwc"]=True` 로 켰다(36e 4.4 선택 가능 규칙) |

시험은 모두 127.0.0.1 가짜 서버로만 돈다. 시험 모듈은 네트워크 가드(`testdata/net_guard.py`)로 루프백 밖 이름 해석·접속을 막는다. 표시 조건(2.1)의 화면 문구("Continue with ChatGPT", "Using ChatGPT plan", "Manage usage")는 FE 묶음이 맡는다(D7).

## 7. 결정 목록

| ID | 항목 | 선택지 | 권고 | 상태 |
|---|---|---|---|---|
| D1 | OpenAI 경로 | (a) SIWC 직접 (b) Codex 모방 직접 (c) codex CLI 유지 | (a) 기본, (c) 폴백, (b) 하지 않음 | **확정: (a) 기본, codex CLI 는 옵션** |
| D2 | Claude 에서 CLI 설치 단계를 없애는 방법 | (A) SDK 동봉 `claude` (B) OAuth 모방 LoopExecutor(B3a) (C) 현행(사용자가 Claude Code 설치) | (A) 기본. (B)는 약관 위험·extra usage 과금·버전 하한 추적 비용을 받아들일 때만 실험 경로(기본 꺼짐, 위험 고지) | **확정: (A)**. 같은 공식 바이너리를 공식 릴리스 채널에서 받는다(5.3) |
| D3 | Google | (a) agy 유지 (b) Cloud Code 직접 (c) per-user quota | (a). (b)는 정지 보고가 몰린 경로, (c)는 공개 프로그램을 확인하지 못함 | 대기(권고 (a)) |
| D4 | 동봉 claude 배포 방식 | 필수 의존 / 선택 의존 / 첫 실행 다운로드 | 첫 실행 다운로드(바이너리 재배포 권리가 없다) | **확정: 첫 실행 다운로드(해시 검증, Aside 방식)**. 세부(D-a~D-g)는 아래 표 |
| D5 | 웹 도구 | 제공자 내장 / 우리 `web_fetch` | 우리 `web_fetch` | 권고 |
| D6 | 약관 위험 수용 범위 | 공식 프로그램만 기본 / 모방 포함 | 공식 프로그램(SIWC, Agent SDK)만 기본으로 켠다. 모방은 기본 꺼짐 + 고지 | **확정: 공식 프로그램만 기본** |
| D7 | 표시(A-06·A-07) | — | SIWC 실호출 확인(W7)이 끝나면 OpenAI 카드를 "ChatGPT 로그인" 으로 바꾸고 로그인 버튼 "Continue with ChatGPT", "Using ChatGPT plan"·"Manage usage" 를 보인다 | 권고 |
| D8 | 도구 배치·강제 선택 | (a) 최상위 `tools` 의 namespace (b) `additional_tools` 입력 항목 / 강제: (가) 답 도구만 + `required` (나) `{"type":"function","name"}` | (a)+(가). 설정 `WASK_SIWC_WIRE=tools=…,force=…` 로 바꿀 수 있다. 실제 서버에서 어느 쪽이 받는지 `[미검증]` | 대기(W7 에서 확인) |
| D9 | 모델 목록이 비었을 때 | (a) `model_unresolved` 로 거부 (b) 목록 첫 항목 (c) 모델 id 고정 | (a). Responses 는 모델이 필수다. 기본 단계는 라이트(luna, 사용자 지시 2026-12-09) | 대기 |
| D10 | 웹 검색 | (a) 없음(WebFetch 만) (b) 호스팅 `web_search` 를 설정으로 켬 | (a). (b)는 정책 조건부·출처 표기 모양 `[미검증]` | 대기 |
| D11 | 시스템 프롬프트 위치·캐시 키 | `instructions` / 맨 앞 developer 메시지, `prompt_cache_key` 켬·끔 | `instructions`, 캐시 키 끔(공식 문서 문구 그대로). opencode 는 GPT-6.2 가 developer 메시지만 캐시한다고 적는다 → W7 에서 캐시 적중을 보고 정한다 | 대기 |
| D12 | 예산 | 턴 상한만 / 토큰 상한 추가 | 턴 상한만(구독 한도는 ChatGPT 설정이 관리) | 대기 |
| D13 | id 토큰 서명 | (a) 클레임만 확인(발급자·대상·만료·nonce, TLS 로 발급자 확인) (b) JWKS 받아 RS256 검증(표준 라이브러리 `pow` 로 약 40줄) | (a) 지금, (b)는 W7 전에 넣을지 결정 | 대기 |
| D14 | 앱 이름(`agent_name_hint`)·재로그인 힌트 | 이름 값, `id_token_hint` 보낼지 | "WoW Forever Ask", 힌트는 보내지 않는다(승인 주소가 화면·로그에 남을 수 있어서) | 대기 |
| D15 | 경로 표기·기본 목록 | `experimental` 로 시작 / W7 확인 뒤 `default`, codex.cli 를 옵션으로 | W7 확인 전 `experimental`, 확인 뒤 D1 대로 기본 | 대기 |

공식 claude 받기의 세부 권고(사용자 검토 대상, 구현은 이 권고대로):

| ID | 항목 | 구현한 권고 | 검토할 위험 |
|---|---|---|---|
| D-a | 원천 | 공식 릴리스 채널 `downloads.claude.ai` 직접(SDK 휠 추출 안 함) | 주소 구조가 바뀌면 받기가 `http_error` 로 실패한다 |
| D-b | 약관 동의 | 동의 대화상자(Anthropic 에서 직접 받음, Anthropic 약관 적용) + 확인 상자, API 는 `consent: true` 없으면 거부 | 고지 문구가 Commercial Terms·소비자 약관 중 무엇을 가리켜야 하는지 법무 검토 필요 |
| D-c | API 키 인증 차단 | 현행 유지(구독 전용 방침) | 공식 예외 조건 "내장 인증 방식을 제한하지 않는다" 와 충돌할 수 있다 |
| D-d | 저장 위치 | `%LOCALAPPDATA%\wask-runtime\claude`, 정식·dev 공유, `WASK_CLAUDE_RUNTIME_DIR` 로 변경 | C: 여유가 적은 PC 는 `disk_full`(약 457MB 필요) |
| D-e | 우선순위 | 사용자 설치 `.exe` → 받은 것 → 래퍼(.cmd) | 래퍼(.cmd)만 있는 PC 는 상태가 "설치 안 됨" 이 아니라(래퍼를 찾고 `cli_unsupported_install` 표시) 받기 버튼이 보이지 않는다. 받은 `.exe` 가 이미 있으면 래퍼보다 먼저 쓴다 |
| D-f | 자동 갱신 | 모든 claude 자식에 `DISABLE_AUTOUPDATER=1`, 표 갱신은 와스크 릴리스로 | 사용자 설치본도 와스크 안에서는 스스로 갱신하지 않는다(와스크 밖 실행은 영향 없음). 서버가 버전 하한을 올리면 와스크 릴리스 전까지 막힐 수 있다 |
| D-g | `claude.oauth` | 건드리지 않음(미구현 유지, 목록에 올리지 않는다) | — |

## 8. 미검증 목록
- Anthropic 이 와스크 같은 로컬 개인 앱을 정책 문구의 "products or services" 로 보는지, 와스크의 API 키 인증 차단(3.1)이 예외 조건과 충돌하는지.
- 받은 claude 로 `claude auth login --claudeai`(창 없는 웹 로그인)가 사용자 설치본과 똑같이 되는지(바이너리가 같으므로 될 것으로 추정). 첫 받기 1회 실측(크기·시간·검증)은 사용자 수동 시험으로 남긴다(5.3 아래 절차).
- SIWC(W7 에서 확인하지 못한 것): 대상 플랜(공식 출처끼리 다름), `json_schema`(`text.format`)·`prompt_cache_key`·호스팅 `web_search` 지원, `revocation_endpoint` 의 실제 주소(코드 값은 opencode 에서 본 주소)와 로그아웃·폐기 동작, 승인 화면에서의 앱 이름 표시, 접근 토큰 만료 시점의 자동 갱신(`earliest_refresh_at` 의 의미), 오류 코드 전체와 한도 오류 모양, 사용량 표시.
- agy 질의 창: 와스크가 띄우는 `agy` 는 창 없음 플래그로 실행한다. 그래도 agy 가 시작할 때 자체 업데이트 점검(백그라운드 `auto-updater`)을 하면 그 하위 프로세스 `agy.exe --version` 이 새 콘솔을 만들고, Windows Terminal 이 기본 터미널이면 그 콘솔이 순간 창으로 보인다(2026-12-09 로그인 시험에서 사용자가 본 것, 프로세스 감시로 확인). agy 의 자동 업데이트는 끄지 않는다(사용자 결정). 점검 주기와 로그인 단계에서만 나오는지는 확인하지 못했다. `agy acp` 의 기능 범위.
- Google 이 제3자 앱에 여는 공식 등록 프로그램이 있는지.
- Aside 의 Google 처리 방식.

## 9. W7 결과 (2026-12-09)
사용자 승인 아래 개발 서비스에서 실제 OpenAI 서버로 확인했다. 로그인 화면(ChatGPT 로그인과 동의)은 사용자가 직접 진행했다 `[관찰]`.
- 로그인: 대시보드 로그인 버튼 → 브라우저 → 루프백 콜백 → `logged_in`, 접근 토큰 만료는 약 1시간 뒤.
- 모델 목록(`GET /v1/models`)은 live 로 풀렸다: 라이트 `gpt-6-luna`, 미디엄 `gpt-6.2-sol`, 하이 `gpt-6.2-astra`, 깊이 후보 low·medium·high·xhigh.
- 질의 3개(경로 지정): 짧은 질문 5.7초(첫 줄 0.67초), 도구를 쓰는 구조화 답 36.3초(도구 호출 15회, 5턴)와 56.6초(도구 호출 약 12회, 5턴), 강등 없음. 결정 D8 (a) 도구 배치(최상위 `tools` namespace + 답 도구 강제 `required`)를 서버가 받았고 돌아온 `function_call` 처리와 되돌리는 항목이 오류 없이 5턴 루프를 마쳤다.
- 취소: 요청 응답은 `suppressed`이고 실행은 끝까지 돌며 결과는 기록에만 남고 캐시를 쓰지 않았다(실행 중 질의는 실행기를 끝내지 않는 36f 의 한계, 묶음 G5. 모든 경로 공통).
- 확인 뒤 `routes.ADAPTERS["openai.siwc"]=True` 로 켰다. D7 표시 전환과 D15 기본 목록 승격은 별도 결정으로 남는다.
