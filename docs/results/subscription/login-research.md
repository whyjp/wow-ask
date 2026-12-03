# LLM 구독 로그인 연동 방식 조사 (Aside, 벤더 CLI, 약관)

접속일: 2026-12-03. 범위: 로컬 백엔드(`tools/wowf_ask`)와 대시보드(127.0.0.1:8777)에 "구독 로그인" 메뉴를 붙이기 위한 설계 근거. 코드는 수정하지 않았다. 기존 `docs/21-providers.md`(프로바이더 추상화)와 `docs/results/providers/cli-survey.md`는 다시 쓰지 않고, 그 문서의 미해결 항목(9.1 약관, 결정 D2)을 채우는 데 집중한다.

태그 규칙: `[관찰]` 이 PC에서 확인, `[인용]` 외부 문서에서 확인, `[미검증]` 확인하지 못했거나 추정.

## 0. 결론

1. 정책 위험이 가장 낮은 방식은 벤더 CLI를 서브프로세스로 띄우고 로그인은 벤더가 하게 두는 것이다. 우리 코드가 토큰을 읽거나 쓰거나 중계하지 않는다.
2. Anthropic은 제3자가 Claude.ai 로그인을 제공하거나 구독 자격 증명으로 요청을 중계하거나 토큰을 수집·보관하는 것을 명시적으로 금지한다. 대시보드에 "Claude로 로그인" 버튼을 만들고 우리가 OAuth를 수행하는 설계는 금지 대상이다. 상태 표시와 안내만 하는 방식이 한계선이다.
3. OpenAI는 "Sign in with ChatGPT" 파트너 프로그램을 공식 운영한다. 앱이 직접 구독 사용량을 쓰려면 클라이언트 ID를 신청해 승인받아야 한다. 개인 로컬 백엔드가 이 프로그램에 들어갈 수 있는지는 확인하지 못했다.
4. Google은 Gemini CLI 약관에서 제3자 소프트웨어가 Gemini CLI OAuth로 서비스에 접근하는 것을 위반으로 적고, 계정 정지 가능성을 명시한다. 게다가 개인용 Gemini CLI는 2026-06-18에 Antigravity CLI로 대체됐다고 안내된다.
5. xAI는 Grok Build(`grok login`, 기기 코드 지원)를 공식 제공하고, OpenCode에서 SuperGrok 구독을 쓰는 것을 공식 소개한다. 상시 자동화 허용 여부는 약관 원문을 확인하지 못했다.
6. 이 PC의 `claude`와 `codex`는 둘 다 구독 로그인 상태이며 토큰 파일은 각 CLI가 사용자 프로필 아래에 평문 JSON으로 둔다. `claude auth status`는 이메일과 조직 정보를 출력하므로, 대시보드는 필드 허용 목록으로 걸러서 보여야 한다.
7. 대시보드는 이미 GET 전용, `127.0.0.1` 바인딩, Host 헤더 검사를 한다. 로그인 시작 같은 상태 변경 동작을 추가하면 CSRF와 DNS rebinding 방어(Origin 검사, 요청별 토큰, POST 전용)를 새로 넣어야 한다.
8. 권장은 (a) 벤더 CLI 서브프로세스 + 벤더 로그인. 운영용은 API 키(c)를 기본으로 두고 구독 로그인은 사용자 본인 소유 PC에서 본인이 쓰는 용도로 한정한다. (b) 자체 OAuth는 채택하지 않는다.

## 1. Aside

Aside는 에이전트형 브라우저이며 로컬에 `aside` CLI(1.26.1028.2335)가 설치돼 있다 `[관찰]`.

| 항목 | 내용 | 태그 |
| --- | --- | --- |
| Aside 계정 로그인 | `aside login`은 기본이 기기 코드 방식("Settings > Account > Devices에서 코드 확인"), 이메일 승인과 `--password` 대안이 있다. 이 로그인은 Aside 계정용이다. 모델 제공자 로그인과는 별개로 보인다. | `[관찰]` `aside login --help` |
| 모델 선택 | `aside -m provider/model`, `-p provider`, 예시는 `openai/gpt-5.6-sol`. 기본 모델은 Aside 설정을 따른다. | `[관찰]` `aside exec --help` |
| 구독 연결 | 공식 사이트는 "use your ChatGPT or Claude subscription, or bring your own API key"라고 적는다. Grok, Copilot은 이 페이지에 없다. 제3자 소개 글은 Grok, Kimi, Copilot도 나열하지만 목록이 서로 다르다. | `[인용]` https://aside.com, https://www.eesel.ai/blog/aside-ai-browser |
| 로그인 방식(구독 연결 시) | 도움말 시작 페이지(https://docs.aside.com/help/get-started.md)에 모델 연결 설명이 없다. 구독 관리 페이지(`/help/subscription`)는 읽지 못했다. | 확인 못함 |
| 구독 토큰의 처리 방식 | 토큰을 직접 쓰는지, 벤더 CLI를 호출하는지 문서로 확인하지 못했다. | `[미검증]` |
| 브라우저 계정 자격 | Aside 에이전트는 사용자의 로그인된 브라우저 세션과 쿠키로 사이트 작업을 한다. 이 점은 모델 구독 연동과 무관하다. | `[관찰]` `aside guide` |

시사점: Aside는 "구독 연결"을 제품 기능으로 내세우는 사례다. 다만 어떤 벤더 정책에 근거해 어떤 흐름으로 구현했는지는 공개 문서에서 확인되지 않았고, 3절에서 보듯 Claude 구독을 제3자 앱이 직접 연결하는 것은 Anthropic 정책과 충돌할 수 있다. Aside가 이를 허용받았는지는 `[미검증]`이다. 따라서 "Aside도 한다"를 우리 설계의 근거로 쓰면 안 된다.

## 2. 구독 로그인 구현 비교

### 2.1 인증 흐름과 저장

| 도구 | 구독 로그인 | API 키 | 흐름 | 저장 | 헤드리스 | 태그 |
| --- | --- | --- | --- | --- | --- | --- |
| Codex CLI | ChatGPT 로그인 | `OPENAI_API_KEY` 계열 | 브라우저 로그인(localhost 콜백 포트 1455), `codex login --device-auth`(베타, 계정 설정에서 활성화 필요) | `~/.codex/auth.json` 평문 또는 OS 자격 증명 저장소. `cli_auth_credentials_store`는 `file`, `keyring`, `auto`, `ephemeral` | 기기 코드, auth.json 복사, SSH 포트 포워딩 | `[인용]` https://learn.chatgpt.com/docs/auth |
| Claude Code | claude.ai 계정(Pro, Max, Team 등) | `ANTHROPIC_API_KEY`, Console 로그인 | 브라우저 OAuth. 브라우저가 코드를 보여 주면 터미널에 붙여 넣는다. `claude setup-token`은 1년짜리 토큰을 출력만 하고 저장하지 않는다. | macOS는 키체인, Linux는 `~/.claude/.credentials.json`(0600), Windows는 `%USERPROFILE%\.claude\.credentials.json`(프로필 ACL 상속) | `CLAUDE_CODE_OAUTH_TOKEN` 환경 변수. `--bare`는 OAuth와 키체인을 읽지 않는다. | `[인용]` https://code.claude.com/docs/en/authentication |
| Grok Build | SuperGrok 등 구독 | `XAI_API_KEY` | 브라우저 OAuth(`auth.x.ai`), `grok login --device-auth`. 저장된 세션 토큰이 있으면 API 키보다 우선 | `~/.grok/auth.json`, 0600(Unix). 만료 정보가 없으면 30일 수명으로 간주. 백그라운드 자동 갱신, 401 시 갱신 후 재시도 | 기기 코드 | `[인용]` xai-org/grok-build 문서 `02-authentication.md` |
| Gemini CLI | Google 계정 로그인(Pro, Ultra 구독자 안내) | `GEMINI_API_KEY`, Vertex | 브라우저 로그인 | "로컬에 캐시"라고만 쓰여 있고 경로 언급 없음 | 캐시된 자격 증명이 없으면 API 키나 Vertex 환경 변수 필요 | `[인용]` https://geminicli.com/docs/get-started/authentication |
| OpenCode | `/connect`에서 OpenAI "Sign in with ChatGPT", xAI Grok OAuth(브라우저, 헤드리스 코드), GitHub Copilot 기기 OAuth | 제공자별 키 | 제공자별 상이 | 저장 경로 확인 못함 | xAI는 헤드리스 코드 방식 명시 | `[인용]` https://opencode.ai/docs/providers/, https://grok.com/news/grok-opencode |
| Cline | "OpenAI Codex" 제공자에서 "Sign in with OpenAI" | 제공자별 키 | 브라우저 OAuth. 새 기기에서는 다시 인증 | 토큰 저장 위치 언급 없음. OpenAI 자격 증명은 OpenAI 서버에 남고 Cline은 갱신되는 액세스 토큰을 받는다. | 확인 못함 | `[인용]` https://cline.bot/blog/introducing-openai-codex-oauth (2026-01-22) |

세부 메모:

- 토큰 수명은 CLI마다 다르고 공개 수치가 적다. Codex는 "만료 전 사용 중 자동 갱신"만, Grok은 30일 기본값만 명시한다. Claude는 `claudeAiOauth` 안에 액세스 토큰과 리프레시 토큰의 만료 시각이 따로 있고 `claude auth status`가 로그인 종료 시각을 보여 준다 `[관찰]`. Claude 문서는 "사용해도 로그인이 연장되지 않는다"고 적는다 `[인용]`. 즉 구독 로그인에는 주기적 재로그인이 있고, 무인 운영 시 만료를 감시해야 한다.
- 클라이언트 ID가 공개 값인지: Codex의 `auth.json`에 `oauth_provenance.client_id` 키가 있는 것을 확인했다(값은 읽지 않음) `[관찰]`. 공개 CLI의 클라이언트 ID는 오픈소스 코드에 박혀 있는 공개 값이 일반적이지만, 각 CLI에 대해 값이 공개 상수인지 직접 확인하지는 않았다 `[미검증]`. 그 ID를 다른 앱에서 재사용하는 것은 기술적 가능 여부와 별개로 약관 문제다(3절).
- 다중 계정: Claude는 `CLAUDE_CONFIG_DIR`로 계정별 디렉터리를 분리한다. Grok은 캐시된 세션이 하나뿐이고 `grok login`이 덮어쓴다. Codex 문서는 다중 계정 관리를 설명하지 않는다 `[인용]`.
- Anthropic 자격 증명 우선순위: 클라우드 공급자, `ANTHROPIC_AUTH_TOKEN`, `ANTHROPIC_API_KEY`, `apiKeyHelper`, `CLAUDE_CODE_OAUTH_TOKEN`, 프로필, 구독 `/login` 순서다. 환경에 `ANTHROPIC_API_KEY`가 있으면 구독 대신 키가 쓰여 과금이 바뀐다. 서브프로세스 환경 구성(`claude_env()`)에서 의도하지 않은 키가 새지 않게 해야 한다 `[인용]`.

### 2.2 제3자 연동 구조의 세 유형

| 유형 | 사례 | 설명 |
| --- | --- | --- |
| 벤더 CLI 래핑 | OpenCode의 "Claude Agent" 제공자 | 로컬 Claude Code(2.1.248 이상)를 실행하고, 로그인은 사용자가 `claude auth login`으로 한다. OpenCode는 토큰을 만지지 않는다. `[인용]` https://opencode.ai/docs/providers/ |
| 벤더 승인 프로그램 | OpenAI "Sign in with ChatGPT" | 파트너가 클라이언트 ID를 받고, 사용자가 로그인과 "플랜 사용"을 별도 권한으로 허락한다. 앱별 주간 사용 한도, 대화·메모리 접근 불가가 명시된다. 파트너에 OpenCode, OpenClaw, Pi, T3, Warp, Kilo Code, Devin 등이 있다. `[인용]` https://learn.chatgpt.com/docs/sign-in-with-chatgpt |
| 앱이 직접 OAuth 수행 | Cline의 Codex 로그인, 각종 OpenCode 플러그인 | 앱이 브라우저 OAuth를 직접 수행해 토큰을 받는다. 벤더가 허용한 경우(OpenAI 프로그램)와 아닌 경우(Claude)가 섞여 있다. |

## 3. 약관과 정책 위험

### 3.1 벤더별 원문 요지

| 벤더 | 문구 요지 | 출처, 날짜 | 태그 |
| --- | --- | --- | --- |
| Anthropic | OAuth 인증은 구독 구매자 본인의 Claude Code와 Anthropic 네이티브 앱 사용용이다. Agent SDK를 쓰는 제품 개발자는 API 키를 써야 한다. "Anthropic does not permit third-party developers to offer Claude.ai login into their own applications, or to route requests through Free, Pro, Max, or Ultra plan credentials on behalf of their users." 또 "developers may not collect, store, or intermediate Claude.ai credentials or session tokens". 위반 시 사전 통지 없이 조치할 수 있다. 광고된 사용 한도는 "ordinary, individual usage"를 전제한다. | https://code.claude.com/docs/en/legal-and-compliance (접속일 2026-12-03, 페이지에 개정일 표기 없음) | `[인용]` |
| Anthropic (경위) | 2026-02 약관 개정 보도: 소비자 계정 OAuth 토큰을 다른 제품, 도구, 서비스(Agent SDK 포함)에서 쓰는 것은 소비자 약관 위반이라는 문구. 소비자 약관의 무단 자동 접근 금지 조항(3.7)은 2024-02부터 있었다고 보도. OpenCode가 Claude 구독 지원을 제거한 시점도 이 무렵. | https://www.theregister.com/2026/02/20/anthropic_clarifies_ban_third_party_claude_access (2026-02-20) | `[인용]` 2차 보도 |
| Anthropic (예외) | 최종 사용자가 변경되지 않은 Claude Code 바이너리에 자신의 구독으로 로그인하는 것은 막지 않는다. 제품에 Claude Code를 설치해 제공하려면 상용 약관 동의, 바이너리 무수정, 최종 사용자별 본인 자격 증명이 필요하다. | 같은 페이지 | `[인용]` |
| OpenAI | Codex: 자동화(CI)는 API 키 권장, ChatGPT 인증은 신뢰된 러너에 한해 별도 안내가 있고 "API keys are still the recommended default for automation". "Don't expose Codex execution in untrusted or public environments." 앱 연동: 참여 앱에서 Go, Plus, Pro, Business 구독 사용 가능, 사용량은 기존 한도에서 차감, 앱별 주간 한도 설정, 자동 충전은 기본 꺼짐. 도움말은 "We've launched with a limited set of partners"라고 적는다. 제3자가 구독 토큰을 이 프로그램 밖에서 쓰는 것에 대한 금지 문구는 확인하지 못했다. | https://learn.chatgpt.com/docs/auth, https://learn.chatgpt.com/docs/sign-in-with-chatgpt, https://help.openai.com/articles/20001542 (접속일 2026-12-03) | `[인용]`, 금지 여부는 `[미검증]` |
| Google | "using third-party software, tools, or services (for example, using OpenClaw with Gemini CLI OAuth)"으로 서비스에 접근하는 것은 약관·정책 위반이며 계정 정지·해지 사유가 될 수 있다. API 키는 Gemini API 약관, Vertex는 Cloud 서비스 약관이 적용된다. 개인 Gemini CLI는 2026-06-18 Antigravity CLI로 대체됐다고 안내된다. | https://www.geminicli.com/docs/resources/tos-privacy, https://geminicli.com/docs/get-started/authentication (접속일 2026-12-03) | `[인용]` |
| xAI | Grok Build는 SuperGrok, X Premium 구독자용 공식 CLI다. 2026-05-21 공지로 OpenCode에서 SuperGrok 구독 OAuth를 쓰는 방식을 공식 소개하고 "more open-source agents and integrations are coming soon"이라 했다. 자동 상시 실행이나 제3자 앱 일반에 대한 약관 문구는 확인하지 못했다. 구독 사용 한도는 모든 Grok 제품이 주간 풀 하나를 공유한다는 제3자 문서가 있다. | https://grok.com/news/grok-opencode (2026-05-21), https://docs.warp.dev/agents/inference/grok-subscription | `[인용]`, 상시 자동화 허용 여부는 `[미검증]` |

### 3.2 경로별 허용도 표

판정 기준은 위 문구에 근거한 필자의 해석이다. 법률 자문이 아니다.

| 경로 | Anthropic | OpenAI | Google | xAI |
| --- | --- | --- | --- | --- |
| 공식 API 키를 환경 변수로 전달 | 허용(권장 경로) | 허용(자동화 권장) | 허용(API 약관) | 허용 |
| 벤더 CLI 서브프로세스 + 사용자가 CLI에 직접 로그인, 본인 PC, 본인 사용 | 회색. 무수정 바이너리 + 본인 구독 로그인은 막지 않는다고 명시. 다만 서비스형 중계, 타인 대리, 한도 초과성 상시 자동화는 "ordinary, individual usage" 밖일 수 있다 `[미검증]` | 허용 쪽. 자동화는 API 키 권장, ChatGPT 인증은 신뢰된 환경에 한함 | 회색. Gemini CLI를 직접 쓰는 것은 정상이나 제3자 도구를 경유한 접근은 금지 문구 대상 `[미검증]` | 허용 쪽으로 보임(공식 CLI) `[미검증]` |
| 제3자 앱이 자체 OAuth 수행 후 구독 토큰으로 모델 API 직접 호출 | 금지 | 파트너 프로그램에 등록돼 클라이언트 ID를 받은 경우만 공식. 그 밖은 `[미검증]` | 금지 문구 해당 | 파트너 소개된 앱 외에는 `[미검증]` |
| 벤더 CLI의 토큰 파일을 읽어 직접 API 호출 | 금지(자격 증명 수집, 중계) | 프로그램 밖이면 `[미검증]`, 사실상 회색 | 금지 문구 해당 | `[미검증]` |
| `claude setup-token` 장기 토큰을 환경 변수로 주입(CI) | 문서가 CI용으로 제시하지만 제품 중계에는 제3자 로그인 금지 조항이 걸린다. 개인 CI 한정으로만 안전 | 해당 없음 | 해당 없음 | 해당 없음 |
| 구독 계정을 여러 사용자가 공유하거나 대리 판매 | 금지(중계, 재판매 금지) | 앱별 한도는 개인 계정 기준 | `[미검증]` | `[미검증]` |

이 프로젝트에 대한 적용: 백엔드는 WoW 질의응답을 24시간 처리하는 상시 서비스라 "ordinary, individual usage"에 해당하는지가 애매하다. Anthropic 쪽은 한도 초과, 계정 제재 위험이 있으므로 운영은 API 키, 구독 로그인은 개발·평가용으로 두자는 `docs/21-providers.md` D2 권고가 이번 조사로도 유지된다.

## 4. 이 PC의 설치 상태 `[관찰]`

토큰과 비밀 값은 출력하거나 저장하지 않았다. 상태 명령과 파일 메타데이터, JSON 최상위 키 이름과 값 타입만 확인했다.

| 항목 | Claude Code | Codex CLI |
| --- | --- | --- |
| 버전 | 2.1.334 | 0.172.0 |
| 상태 명령 | `claude auth status`: `loggedIn: true`, `authMethod: claude.ai`, `apiProvider: firstParty`, `storedClaudeAiLogin: true`, 구독 등급 필드, 로그인 만료 시각(약 9일 뒤) | `codex login status`: "Logged in using ChatGPT" |
| 상태 명령이 노출하는 민감 필드 | 이메일, 조직 ID, 조직 이름. 대시보드는 이 출력을 그대로 중계하면 안 되고 `loggedIn`, `authMethod`, 만료 시각 같은 허용 필드만 쓴다. | 없음(한 줄) |
| 저장 파일 | `~/.claude/.credentials.json`, 998바이트 | `~/.codex/auth.json`, 4139바이트 (`auth.json.lock`, `auth.lock`도 존재) |
| 최상위 키 이름 | `claudeAiOauth`, `mcpOAuth` | `auth_mode`, `OPENAI_API_KEY`(값 없음, null), `tokens`, `last_refresh` |
| 하위 키 이름 | `claudeAiOauth`: `accessToken`, `refreshToken`, `expiresAt`, `refreshTokenExpiresAt`, `scopes`, `subscriptionType`, `subscriptionTypeSource`, `rateLimitTier`. `mcpOAuth`는 MCP 서버별 항목 | `tokens`: `id_token`, `access_token`, `refresh_token`, `oauth_provenance`(`issuer`, `client_id`), `login_owner_id`, `account_id` |
| 권한 | Windows ACL: 본인, SYSTEM, Administrators 전체 권한에 `CodexSandboxUsers` 그룹 읽기·실행이 상속돼 있다. 문서가 말한 대로 프로필 디렉터리 ACL을 상속한다. | 같은 홈 디렉터리 아래(ACL 확인은 생략) |
| 저장 방식 | 평문 파일(문서상 Windows 기본 저장 방식) | 평문 파일 사용 중(`cli_auth_credentials_store` 설정은 `config.toml`에서 발견되지 않아 기본값으로 보인다) |
| 기타 | `~/.gemini`에 `settings.json`과 `config`만 있고 OAuth 자격 증명 파일은 없다(Gemini 로그인 안 됨). Aside CLI는 `aside login`으로 Aside 계정에만 로그인 | |

시사점:

- 두 CLI 모두 토큰이 같은 사용자 계정의 평문 파일이다. 같은 사용자로 실행되는 모든 프로세스(우리 서버 포함)가 읽을 수 있다. 우리 코드는 이 파일을 열지 않는 것을 규칙으로 정한다.
- `claudeAiOauth.scopes`와 `subscriptionType`이 파일에 있다는 것은 구독 계정 정보가 그 파일에 함께 있다는 뜻이므로, 이 파일을 로그나 디버그 덤프에 넣으면 안 된다.
- 서브프로세스에 넘기는 환경은 허용 목록으로 만든다(`docs/21-providers.md` 5.3 유지). `ANTHROPIC_API_KEY`가 환경에 있으면 구독이 아니라 키로 과금된다.
- 동일 홈의 `auth.json.lock`이 있어 Codex는 갱신 시 잠금을 쓴다. 두 프로세스가 동시에 같은 로그인을 갱신해도 CLI가 직렬화하므로 우리가 병렬 질의를 돌릴 때 별도 처리가 필요하지 않을 가능성이 높지만 확인하지 않았다 `[미검증]`.

## 5. 우리 백엔드 연동 패턴

현재 대시보드는 `127.0.0.1` 전용, GET 전용, Host 헤더 허용 목록(`127.0.0.1:<port>`, `localhost:<port>`) 검사를 한다 `[관찰]` `tools/wowf_ask/dashboard_server.py`. 현재 `claude -p` 호출은 `claude_env()`로 환경을 구성한다 `[관찰]` `tools/wowf_ask/claude_runner.py`.

### 5.1 패턴 비교

| | (a) 벤더 CLI 서브프로세스 + 벤더 로그인 | (b) 우리가 OAuth 수행, 토큰 보관 | (c) API 키 입력 |
| --- | --- | --- | --- |
| 토큰을 만지는가 | 만지지 않는다 | 액세스, 리프레시 토큰을 직접 보관 | API 키를 받아 보관 |
| 약관 위험 | 낮음~중간. Anthropic은 "무수정 바이너리 + 본인 로그인"을 막지 않는다고 명시하지만 상시 자동화 한도는 불분명. OpenAI, xAI는 공식 CLI 경로 | 높음. Anthropic, Google은 명시적 금지. OpenAI는 파트너 승인 필요 | 낮음. 벤더가 권장하는 경로 |
| 구현 난이도 | 낮음. 상태 조회, 안내 UI | 높음. PKCE, 콜백 서버, 갱신, 회전, 안전한 저장, 벤더별 클라이언트 ID | 낮음~중간. 입력, 저장, 로그 마스킹 |
| 보안 표면 | 대시보드는 상태 표시만. 로그인 시작을 대시보드에서 하려면 서브프로세스 제어가 필요하다 | 토큰 저장소가 새 공격 대상. 유출 시 구독 전체 노출 | 키 저장소와 마스킹. 키는 한도 설정과 폐기가 쉽다 |
| 헤드리스 | 벤더 기기 코드(`codex login --device-auth`, `grok login --device-auth`). Claude는 `setup-token` 환경 변수 | 직접 구현해야 함 | 영향 없음 |
| 사용량, 한도 표시 | CLI 출력(`total_cost_usd` 추정치, 토큰), `claude auth status`. 구독 잔여량은 일관된 API 없음 `[미검증]` | 가능하나 비공개 엔드포인트 의존 | 토큰 수와 단가로 USD 계산 가능(기존 `pricing.py` 계획) |
| 유지보수 | 벤더 CLI 업데이트에 의존. 로그인 만료 시 재로그인 필요 | 벤더가 엔드포인트를 바꾸면 깨짐 | 안정적 |

### 5.2 권장

- 기본: (c)를 운영 기본으로 하고, (a)를 선택 가능한 개발·개인용 경로로 둔다. (b)는 구현하지 않는다. 이는 `docs/21-providers.md`의 D2 권고와 같은 방향이며, 이번 조사로 Anthropic과 Google의 금지 문구가 확인돼 (b)를 배제하는 근거가 생겼다.
- (a)에서 대시보드가 하는 일: 읽기 전용 "계정 상태" 카드. 값은 벤더 상태 명령의 허용 필드(로그인 여부, 방식, 만료 시각)만. 이메일, 조직, 계정 ID는 표시하지 않는다. 로그인 시작은 "터미널에서 `claude auth login`, `codex login`, `grok login`을 실행하세요"라는 안내 문구와 명령 복사에 그친다. 기기 코드 화면을 우리 UI에 중계하려면 서브프로세스 출력을 파싱해 코드와 URL을 표시해야 하는데, 이는 상태 변경 동작이므로 아래 보안 조건을 모두 충족한 뒤에만 추가한다.
- 상태 확인은 질의마다 하지 말고 주기(예: 수 분)로 캐시한다. 상태 명령도 서브프로세스이므로 비용과 지연이 있다.

### 5.3 보안 조건 (로그인 관련 동작을 추가할 때)

| 위험 | 조건 |
| --- | --- |
| CSRF | 상태 변경은 POST만, `Origin`이 `http://127.0.0.1:<port>` 또는 `http://localhost:<port>`와 일치할 때만 허용. 서버가 발급한 요청별 토큰(헤더)을 요구 |
| DNS rebinding | 기존 Host 검사를 모든 메서드에 유지. `Host`가 허용 목록 밖이면 거부(이미 테스트 있음). 추가로 `Sec-Fetch-Site: same-origin` 확인 |
| 로컬 다른 웹페이지에서 `fetch` | CORS 헤더를 보내지 않고, 응답에 계정 식별 정보를 넣지 않는다 |
| 로그 유출 | 서브프로세스 stdout, stderr를 로그에 남길 때 `Bearer `, `sk-`, `xai-`, JWT 꼴(`eyJ…`), `refresh_token`, `access_token` 문자열을 마스킹. 크리덴셜 파일 경로는 열지 않는다. 디버그 덤프에서 환경 변수 전체를 출력하지 않는다 |
| 상태 명령 출력 | 이메일, 조직 ID가 섞여 있으므로 허용 필드 화이트리스트로 필터. 필터 전 원문은 저장하지 않는다 |
| 기기 코드 | 코드는 단기 비밀이다. 화면에 한 번 표시하고 로그, 히스토리, SSE 스트림에 남기지 않는다 |
| 자식 프로세스 환경 | 허용 목록 방식 유지. 다른 벤더의 키와 `ANTHROPIC_API_KEY`가 의도치 않게 구독 로그인을 덮어쓰지 않게 한다 |
| 크리덴셜 파일 | 읽지도 복사하지도 않는다. 백업과 repo 커밋에서 `~/.claude`, `~/.codex`, `~/.grok`을 제외 |

## 6. 확인하지 못한 것

- Aside가 Claude, ChatGPT 구독을 어떤 방식(OAuth 직접, 벤더 CLI 호출, 파트너 프로그램)으로 연결하는지. `docs.aside.com/help/subscription` 미확인.
- OpenAI "Sign in with ChatGPT" 개발자 문서(`developers.openai.com/siwc`)의 클라이언트 ID 신청 조건, 토큰 수명, 개인 오픈소스 앱 허용 범위. 개요 페이지만 읽었다.
- Anthropic 소비자 약관 원문(`anthropic.com/legal/consumer-terms`)과 `claude -p` 상시 자동화의 정확한 허용 범위. 법적·정책 페이지의 요약만 확인했다. "ordinary, individual usage"의 구체 기준은 문서에 없다.
- xAI 약관 원문, SuperGrok 등급별 Grok Build 접근 여부(자료가 서로 다름), 상시 자동화 허용 여부.
- Google 쪽 Antigravity CLI의 구독 로그인 정책과 약관 날짜. Gemini CLI 자격 증명 저장 경로.
- Cursor, Windsurf, Zed, Goose, Continue의 구독 로그인 구현. 이번에는 조사하지 않았다.
- 각 CLI 클라이언트 ID가 공개 상수인지, 액세스·리프레시 토큰의 정확한 수명(공개 수치 부재).
- 구독 잔여 사용량을 안정적으로 조회하는 공식 API 유무.

## 7. 출처

- Anthropic Claude Code 법적 고지와 인증 정책: https://code.claude.com/docs/en/legal-and-compliance
- Claude Code 인증, 크리덴셜 저장, setup-token: https://code.claude.com/docs/en/authentication
- Claude Code 비대화 실행, bare 모드: https://code.claude.com/docs/en/headless
- The Register, 제3자 하니스 금지 명확화(2026-02-20): https://www.theregister.com/2026/02/20/anthropic_clarifies_ban_third_party_claude_access
- OpenAI Codex 인증: https://learn.chatgpt.com/docs/auth
- OpenAI Sign in with ChatGPT: https://learn.chatgpt.com/docs/sign-in-with-chatgpt, https://help.openai.com/articles/20001542, https://developers.openai.com/siwc
- Gemini CLI 인증, 약관: https://geminicli.com/docs/get-started/authentication, https://www.geminicli.com/docs/resources/tos-privacy
- Grok Build 인증: https://raw.githubusercontent.com/xai-org/grok-build/master/crates/codegen/xai-grok-pager/docs/user-guide/02-authentication.md
- xAI, OpenCode에서 Grok 사용(2026-05-21): https://grok.com/news/grok-opencode
- OpenCode 제공자 문서: https://opencode.ai/docs/providers/
- Cline Codex OAuth(2026-01-22): https://cline.bot/blog/introducing-openai-codex-oauth
- Aside: https://aside.com, https://docs.aside.com/help/get-started.md, https://www.eesel.ai/blog/aside-ai-browser
- Warp, Grok 구독: https://docs.warp.dev/agents/inference/grok-subscription
