# 36b. 로그인·자격 증명 계층 설계 (36 부록)

## 문서 정보
- 상위 문서: [36-public-beta-plan](36-public-beta-plan.md) 3절. 작성 2026-12-05. 상태: **일부 확정(29/31), 열린 항목 2개와 열린 질문은 36 의 7.3**. Route 이름과 구현 범위는 [36e](36e-default-login-impl.md) 가 정하고(Claude OAuth 경로의 Route id 는 `claude.oauth`), 통합 브랜치 `integ/p5-login` 의 `claude.oauth` 는 인증(PKCE·vault·갱신·어댑터, 36e B3a)이 빈 틀이라 이 빌드에서 쓸 수 없다. `codex.cli`·`gemini.agy` 도 빈 틀이다. `claude.cli`·연결 계층과, `claude.oauth` 용 Messages 전송·도구 루프(36e B3b)는 구현돼 있다(36e 12절).
- 근거: 구독 로그인 재조사 보고서(이하 LG, 웹 조사, 접속일 2026-12-05, 로그인·토큰 시험 없음), 패키징 조사 보고서(이하 PK), 하네스 결합도 보고서(이하 HN), 사용자 설계 문서 `llm-connect-design.md`(이하 UD, Go 개념 문서), `docs/22-subscription-login-and-rust.md`, `docs/21-providers.md`. 보고서와 UD 의 위치는 36의 9절이다.
- 표기: `[인용 LG]` 보고서가 인용한 외부 문서, `[관찰]` 이 저장소 코드에서 확인, `[추정]`, `[미검증]`, `[설계 판단]`. 약관에 관한 서술은 사실과 필자 해석을 나눠 적으며 **법률 자문이 아니다**.
- 인용 정확도(LG 서두 그대로): `code.claude.com` 의 문서와 GitHub 원본 코드는 원문이다. Antigravity·Gemini CLI 약관, OpenAI 문서, SIWC 문서, Consumer Terms 는 가져오기 도구의 요약이고 따옴표는 요약 안에 있던 짧은 조각이다. 구현 전에 원문을 다시 연다.
- 확정 전제(사용자 결정 2026-12-05·2026-12-06, 36의 1.3절): 구현 언어는 Python. 대상은 OpenAI(Codex/ChatGPT 구독), Claude, Gemini. 로그인은 두 갈래이며 **기본 경로는 공식 CLI 서브프로세스**(토큰 비접촉), **OAuth 직접 연동은 로컬 실험 기능**이고 기본 경로를 대체하지 않는다. 연구용 Claude OAuth 어댑터를 두고 사례와 같은 구현을 한다는 것이 사용자의 방향이다(말 그대로의 인용은 13절). API 키 입력 UI 는 없다.
- 기준: main `20b1970`(36 의 기준과 같다). 코드 줄 번호는 P1 전의 main `9a8bd59` 에서 확인한 것이고 해당 단계 착수 때 맞춘다 `[미검증]`.

## 1. 근거 사실

### 1.1 제공자별 요약 `[인용 LG 1, 2]`

| 항목 | Claude | Codex | Gemini |
|---|---|---|---|
| CLI 와 버전 | Claude Code, npm latest 2.1.337, stable 2.1.332 | Codex CLI, npm latest 0.174.0 | 개인 계정은 **Antigravity CLI `agy`** 1.5.25. Gemini CLI 0.72.0 은 배포 중이나 2026-06-18부터 개인 계정 로그인을 받지 않는다 |
| Windows | 네이티브. PowerShell·CMD 설치 스크립트, winget, npm | 네이티브. PowerShell 스크립트, npm(winget 없음). 네이티브 Windows 샌드박스가 기본 | 네이티브. PowerShell·CMD 스크립트(winget 은 문서에 없음), 설치 위치 `%LOCALAPPDATA%\agy\bin` |
| 로그인 | `claude auth login`(브라우저, `--claudeai` 가 기본). 코드가 표시되면 터미널에 붙여 넣는 단계가 있을 수 있다. 헤드리스용 `claude setup-token`(1년 토큰 출력) | `codex login`(브라우저). `--device-auth` 는 베타이고 ChatGPT 보안 설정에서 켜야 한다 | 인자 없는 대화형 `agy` 첫 실행 때 브라우저 로그인, 또는 `agy acp --login`(주소를 출력하고 승인 코드 붙여 넣기를 기다린다, 공식 문서 https://antigravity.google/docs/cli/acp/ `[관찰 agy 1.5.26]`). `auth` 하위 명령은 없다. 헤드리스는 캐시된 자격 증명만 쓴다 |
| 상태 확인 | `claude auth status` JSON. 로그인 0, 아니면 1. 필드 `authMethod`(none/claude.ai/oauth_token/api_key/api_key_helper/third_party), `loginExpiresAt`(v2.1.318+), `configDirectory` | `codex login status`. 출력 형식은 문서에 없다 | **비대화형 상태 명령이 문서에 없다.** 미인증 `-p` 는 `authentication required` 로 끝난다 |
| 비대화형 출력 | `-p`, `--output-format json\|stream-json`, `--json-schema` | `codex exec`, `--json`(JSONL), `--output-schema`, `--ephemeral` | `agy -p`, `--output-format json\|stream-json`, `--json-schema`, `--print-timeout` |
| 도구 제한 | `--tools ""`, `--disallowedTools "mcp__*"`, `--permission-mode dontAsk`, `--permission-prompts none` | `exec` 기본이 read-only 샌드박스. `features.shell_tool`, `web_search="live"|"disabled"`(요청에 WebSearch 가 있을 때만 live, 36a 6.1) | `permissions.deny:["command(*)"]`, `--sandbox`, `--mode plan`. v1.5.7부터 `-p` 기본 모드가 `auto`(작업 공간 쓰기 자동 승인). 읽기 전용 프리셋 없음 |
| 약관: 기본 CLI 경로 | 허용 쪽 문구가 있다. 남는 문제는 "ordinary, individual usage" 전제와 Consumer Terms §3.7 자동화 조항 | 회색~허용. 자동화에는 API 키를 권한다. CLI 서브프로세스 호출을 금지하는 문구는 못 찾았다 | 회색(허용 예시가 있으나 경계 조건). Antigravity Terms §6 이 헤드리스와 다른 하니스에서의 호출을 허용 예로 들고, 같은 절이 "raw model proxy" 를 금지한다 |
| 약관: 실험 OAuth 경로 | **금지 문구**. 사전 통지 없이 집행할 수 있다고 적는다 | **공식 경로가 있다**(SIWC 오픈소스 토큰 공유). 다만 앱이 토큰을 보관한다 | **금지**. 제3자 도구가 OAuth 토큰을 직접 쓰는 것 |
| 확인하지 못한 것 | Consumer Terms 의 2025-10-08 이후 개정 여부, Commercial Terms·AUP 본문 | `login status` 출력 형식, exec 에서 `shell_tool=false` 적용, Usage Policies | `agy` 상태 명령, 한도 수치, 유료·무료의 학습 사용 차이, 약관 시행일 |

### 1.2 원문 인용 `[인용 LG A1, B, C, F4]`

Anthropic `code.claude.com/docs/en/legal-and-compliance`(개정일 표기 없음):

- "Advertised usage limits for Pro, Max, and Ultra plans assume ordinary, individual usage of Claude Code and the Agent SDK."
- "Anthropic does not permit third-party developers to offer Claude.ai login into their own applications, or to route requests through Free, Pro, Max, or Ultra plan credentials on behalf of their users. Moreover, developers may not collect, store, or intermediate Claude.ai credentials or session tokens — sign-in to a Claude account must complete through Anthropic's own flow."
- "Nor does it prevent an end user from signing in to the unmodified Claude Code binary with their own Claude subscription, including where a platform hosts Claude Code ..."
- "Anthropic reserves the right to take measures to enforce these restrictions and may do so without prior notice."
- 제품에 넣는 경우: "preinstalling or running Claude Code in your products or services ... requires agreeing to our Commercial Terms of Service", "The Claude Code binary must not be modified.", "Customers may not pay for, resell, or intermediate Claude usage on their end users' behalf."
- 상표: "You can accurately say, in plain text, that your product has Claude Code preinstalled or that it runs Claude Code." 제품명과 로고는 쓸 수 없다.

Anthropic Agent SDK overview: "Unless previously approved, Anthropic does not allow third party developers to offer claude.ai login or rate limits for their products, including agents built on the Claude Agent SDK." 다른 언어에는 "run the CLI as a subprocess with the `-p` flag and `--output-format json`" 을 안내한다.

Anthropic Consumer Terms(한국어판, 시행 2025-10-08): §3.7 은 봇·스크립트 등 자동화 접속을 금지하고 예외를 "귀하가 Anthropic API 키를 통해 당사 서비스에 접속하거나 당사가 이를 명시적으로 허용하는 경우"로 둔다. §2 는 계정 자격 증명 공유를 금지한다.

Claude CLI 문서: "In bare mode, Claude Code never reads OAuth credentials or the system keychain.", "`--bare` ... will become the default for `-p` in a future release.", "Using Claude Code doesn't extend the login.", "In non-interactive mode (`-p`), the key is always used when present."(`ANTHROPIC_API_KEY`).

OpenAI(요약 안의 조각): "API keys are still the recommended default for automation.", "Don't expose Codex execution in untrusted or public environments.", ToU 의 금지 "Automatically or programmatically extract data or Output".

Google Antigravity Terms §6(요약 안의 조각): 허용은 "unmodified Antigravity harness" 를 "supported interfaces" 로 쓰는 것이고 예시에 제3자 UI 래핑, 다른 하니스에서 도구·서브에이전트로 호출, "in headless mode" 가 있다. 금지는 OAuth 토큰 등 자격 증명을 공식 런타임 밖에서 직접 쓰는 것, 런타임 수정·우회, 하니스를 "raw model proxy" 로 쓰는 것, 공유·풀링·재판매다. 위반 시 "Violations may result in suspension of your Antigravity access with an appeal path for re-enablement.", "This will have no impact on your broader Google account." §5: "We use Interactions to evaluate, develop, and improve Google and Alphabet research"(설정에서 거부 가능, 무료·유료 구분 없음).

### 1.3 docs/22 의 서술과 현재 사실 `[인용 LG 1]`

| docs/22 의 서술 | 현재 사실 |
|---|---|
| 2.3 표: Gemini 는 "제3자 도구 경유 접근을 위반으로 명시, 지원 제외" | 그 조항은 **토큰 직접 사용** 금지다. 개인 계정의 CLI 는 `agy` 이고 Antigravity Terms §6 은 헤드리스 실행과 다른 하니스에서의 호출을 허용 예로 든다 |
| 2.5: "무수정 바이너리에 본인 구독 로그인은 막지 않는다"는 문구가 `[미검증]` | 현재 legal 페이지에 원문이 있다(1.2) |
| 2.3: Claude 상태의 허용 필드 `loggedIn`, `authMethod`, `apiProvider` | 문서의 필드는 `authMethod`, `loginExpiresAt`, `configDirectory` 다 |
| 2.3·S5: Claude 로그인이 로컬 콜백만으로 끝나는지 `[미검증]` | 코드 붙여넣기 단계가 있을 수 있다. 와스크의 웹 로그인(창 없는 자식)은 입력을 닫아 두므로 붙여넣기를 요구하면 제한 시간(5분)으로 끝난다 `[미검증]` |
| 2.2 (b): OpenAI 는 파트너 승인이 필요하고 개인 로컬 앱이 대상인지 `[미검증]` | SIWC 가 "open-source and locally hosted apps" 를 대상으로 동적 등록을 제공한다 |
| docs/21 D3: Codex 셸을 끄는 방법이 없음 | config 참조에 `features.shell_tool` 이 있다. exec 에서의 적용은 `[미검증]` |
| 5.1: 대시보드는 GET 전용 | `/api/persona` 의 PUT·DELETE 와 `/api/settings` 의 PUT 이 있고 모두 W1~W7 을 통과해야 한다(`Origin` 이 없으면 403). `[관찰 dashboard_server.py, write_guard.py]` |

## 2. Route 매니페스트

Route 는 제공자 이름이 아니라 **인증 방식 + 실행기 + 사용 자격(과금)** 의 조합이다(UD 6절). 같은 모델이라도 CLI 경로와 직접 OAuth 경로는 다른 Route 다.

| Route ID | 제공자 | 인증 | 실행기(36a) | 과금 | 정책 | 배포물 |
|---|---|---|---|---|---|---|
| `claude.cli` | Anthropic | `cli_web`(`claude auth login --claudeai`, 브라우저 OAuth) | `ClaudeCliExecutor`(`claude -p` stream-json) | 구독 한도 차감 `[인용 LG A2]` | `default` | 포함, 기본 켜짐 |
| `codex.cli` | OpenAI | `cli_web`(`codex login`, 브라우저 OAuth) | `CodexCliExecutor`(`codex exec --json`) | 구독 | `default` + 평가 게이트 | 포함 |
| `gemini.agy` | Google | `cli_web`(창 없는 `agy acp --login`, 승인 코드 붙여 넣기) | `AgyCliExecutor`(`agy -p` stream-json) | 구독(주간·5시간 한도) | `default` + 평가 게이트 | 포함 |
| `openai.siwc` | OpenAI | `oauth_pkce`(SIWC 동적 등록) | `LoopExecutor` + Responses | 구독, 앱별 주간 한도 | `experimental` | C16(기본 꺼짐) |
| `claude.oauth` | Anthropic | `oauth_pkce` | `LoopExecutor` + Messages | 구독 | `experimental`(`selectable=True`, 36e A-02·A-08) | 코드는 포함하나 **목록에 올리지 않는다**(`listed=False`, 사용자 결정). 이 빌드에는 어댑터가 없어 선택·로그인·추론이 모두 `adapter_missing` 으로 거부된다 |

- 만들지 않는 Route: Gemini 직접 OAuth(9.4), API 키 경로 전부(UD 의 `openai.api`, `anthropic.api`, `xai.api`, `custom.api`. 구독 로그인 전용 방침. 기존 정책 유지, C21 확정: 도입하지 않는다, 36 의 Q1), xAI(이번 범위 밖).
- 정책 값: `default` 는 외부 전송 고지 확인만으로 쓴다. `experimental` 은 기본 꺼짐이고 위험 동의를 받아야 켜진다(12절). `claude.oauth` 는 결정 10(C18·C19·C32 i)으로 배포물에 포함되고 모델 선택 화면에서 고를 수 있다. 고르거나 로그인하기 전에 위험 고지 확인(`ack.notice.claude.oauth`) 한 번을 받는다(36e A-08). 켜짐·끄기와 두 어댑터의 전환은 13절, 설계 제약(자격 증명 읽기 전 동의, 첫 사용 위험 고지)은 12·13절이다.
- 평가 게이트: docs/21 6.2 의 수용 기준을 통과한 `(Route, 모델, CLI 버전 범위)` 만 "평가 통과"이고, 통과 전에는 실험 배지를 달며 기본 제공자로 지정할 수 없다(docs/22 4.6, S9 유지). 정책의 `experimental` 과 평가의 "실험 배지"는 다른 축이다. 화면에서는 "실험 경로"와 "평가 전"으로 나눠 부른다.
- 매니페스트는 패키지 안의 **코드 상수**다. 사용자 설정 파일로 Route 를 추가하거나 주소를 바꿀 수 없다(UD 6절 "사용자 설정은 제한을 완화하지 못한다"). 설정이 할 수 있는 일은 고르기와 끄기뿐이다.

```python
# connect/routes.py (스케치)
@dataclass(frozen=True)
class Bind:                      # oauth 경로만. 토큰이 갈 수 있는 곳을 묶는다
    issuer: str
    authorize_url: str
    token_url: str
    redirect_host: str           # "127.0.0.1"
    redirect_path: str
    scopes: tuple[str, ...]
    inference_origins: tuple[str, ...]

@dataclass(frozen=True)
class Route:
    id: str
    provider: str                # 고지 문안과 "한 질의 한 회사" 판정의 단위
    auth: str                    # cli_web(CLI 가 브라우저 OAuth 를 수행, 창 없는 자식으로 돌린다. 받기 방식 loopback·paste) | oauth_pkce
    executor: str
    billing: str                 # subscription
    policy: str                  # default | experimental (research route 의 읽기 동의는 ack.research.read_creds, 12절)
    bind: Bind | None = None
```

`claude.oauth` 의 `Bind` 값과 사례와 같은 방식의 구현 세부(식별자, 헤더, 접두, scope)는 이 문서에 적지 않는다. 구현 때 쓴다(13절).

## 3. Policy Gate

검사 시점은 선택, 로그인 전, 토큰 교환 전(oauth 만), 매 추론 전의 넷이다(선택 시점은 36e 2.4).

| 시점 | 검사 | 실패 시 |
|---|---|---|
| 선택 | Route 가 매니페스트에 있는가, 이 빌드에 어댑터가 있는가, 차단 스위치, 매니페스트가 활성 경로 선택을 허용하는가(`selectable`), 모델이 카탈로그에 있는가, 고지 확인과 문안 버전(36e 2.4) | `invalid`, `adapter_missing`, `policy_blocked`, `not_eligible`, `notice_required` |
| 로그인 전 | Route 가 켜져 있는가(차단 스위치, 정책별 동의 기록과 문안 버전). CLI 경로면 설치와 최소 버전. 환경에 다른 인증 변수가 있는가 | `policy_blocked`, `cli_missing`, `cli_version_unsupported` |
| 토큰 교환 전(oauth 만) | 콜백의 `state`, 경로, 일회성. 교환 주소가 `Bind.token_url` 인가. redirect URI 가 요청 때와 같은가 | 교환하지 않고 폐기, vault 에 쓰지 않음 |
| 매 추론 전 | Route 가 여전히 켜져 있는가. 동의 문안 버전. 인증 상태. 등급이 요구하는 능력(36a 6절). oauth 면 추론 주소가 `Bind.inference_origins` 안인가 | 실행하지 않고 오류 분류를 돌려줌(8절) |

- `claude.oauth` 는 결정 10 으로 배포물에 포함돼 "Route 가 켜져 있는가"(차단 스위치)는 기본으로 통과한다. 이 Route 의 Gate 조건은 선택·로그인·추론 시점의 위험 고지 확인(`ack.notice.claude.oauth`, 문안 버전이 현재와 같을 것)이고, **다른 앱 자격 증명 읽기**(`ack.research.read_creds`)는 읽기 묶음(36e B7)이 따로 건다. 이 빌드에서는 어댑터가 없어 세 시점 모두 `adapter_missing` 으로 막힌다. `openai.siwc` 는 켜기 동의(`ack.experimental.<route>`)가 Gate 조건이다.
- 차단 스위치는 **차단만** 한다(UD 6절). 수단은 (가) 설정의 `routes.disabled`, (나) 환경 변수 `WASK_DISABLE_ROUTES`, (다) 다음 릴리스에서 매니페스트의 Route 를 끄는 것이다. 원격에서 받아 오는 차단 목록은 두지 않는다. 새 외부 통신이 생기고(privacy 문서의 "개발자 서버 없음"), PyPI 릴리스로 같은 일을 할 수 있기 때문이다 `[설계 판단]`.
- Gate 는 순수 함수로 만든다(입력: Route, 설정 스냅샷, 인증 상태, 요청). 시험은 표 하나로 쓴다.

## 4. 상태기계

```
cli_web:
  not_installed ──설치──▶ logged_out ──CLI 웹 로그인(창 없는 자식)─▶ logged_in ──만료 임박──▶ expiring ──▶ expired
       │                      ▲                           │                                  │
  version_unsupported         └────────── 재로그인 ◀───────┴── 질의 실패 뒤 상태 재확인 ◀─────┘
  unknown (상태 명령 실패, 파싱 실패, 상태 명령이 없는 CLI)        policy_blocked (차단 스위치, 환경 키 충돌)

oauth_pkce (UD 8절 그대로):
  Disconnected → Authorizing → Connected → Refreshing → Connected
                     │             │           └→ ReauthRequired
                     └→ Cancelled  ├→ EntitlementMissing
                                   └→ Revoked / PolicyBlocked
```

- `cli_web` 의 상태는 저장하지 않는다. 벤더 상태 명령의 결과를 메모리 캐시(TTL 300초, docs/22 4.3)로만 둔다. 진실은 CLI 가 가진다.
- `Authorizing` 에 해당하는 것은 웹 로그인(`claude.cli`·`codex.cli`·`gemini.agy`)의 자식 프로세스 `login_state` 다(agy 는 승인 코드를 기다리는 `awaiting_code` 와 넘긴 뒤의 `exchanging` 이 있다).
- 로그인 성공과 "쓸 수 있음"은 다르다(UD 1절). `logged_in` 이어도 구독에 사용 권한이 없거나 한도가 찼을 수 있고, 이는 질의 결과의 오류 분류(8절)로만 드러난다.

## 5. 기본 경로 공통 설계

| 항목 | 설계 | 근거 |
|---|---|---|
| 설치 감지 | `CliLocator`: 설정의 사용자 지정 경로가 **가장 먼저**(지정했는데 쓸 수 없으면 다른 곳을 뒤지지 않고 설치 안 됨) → `shutil.which` → 알려진 설치 위치. **질의 경로는 `.exe` 만 실행한다**: npm 설치의 `claude.cmd`·`.bat`·확장자 없는 래퍼는 cmd.exe 를 거쳐 프롬프트의 `&` 가 명령이 되고 8191자를 넘으면 실패하므로 `cli_unsupported_install` 로 거부하고, 상태·로그인(상수 인자)은 쓸 수 있다. Claude 네이티브 설치는 `%USERPROFILE%\.local\bin\claude.exe`, `agy` 는 `%LOCALAPPDATA%\agy\bin` | `[관찰 docs/33 1절]`, `[인용 LG C]` |
| 설치 | **우리가 설치 스크립트를 대신 실행하지 않는다.** 공식 설치 명령을 복사용으로 보여 주고 공식 문서를 가리킨다 | 앱이 공식 설치 스크립트를 대신 실행해도 된다는 문구가 없다(확인 불가) `[인용 LG D3-c]`. CLI 를 동봉하지도 않는다(docs/22 I5) |
| 버전 검사 | `<cli> --version`. 경로마다 최소 버전과 "시험한 최고 버전"을 둔다. 최소 미만은 차단, 최고 초과는 경고만 하고 실행한다 | CLI 가 스스로 갱신되므로 위쪽을 막으면 사용자가 계속 막힌다 `[설계 판단]` |
| 붙여 넣기 웹 로그인(`gemini.agy`) | 터미널 창을 열지 않는다. `agy acp --login` 을 창 없는 자식 프로세스(`CREATE_NO_WINDOW`, stdin 파이프, 잡 오브젝트 없이)로 실행하고 CLI 가 출력한 Google 인증 주소만 공통 규칙으로 검증해 `url` 로 넘긴다(CLI 는 브라우저를 열지 않는다). 사용자가 브라우저에서 동의한 뒤 받은 승인 코드(또는 도착 주소)를 화면의 `승인 코드` 칸에 붙여 넣으면 서비스가 공백·제어 문자를 지운 값을 stdin 에 한 번 쓰고 닫는다. 코드는 보관하지 않고 로그·감사·응답에 남기지 않는다. 끝남은 종료 코드 0 과 `agy usage --json`(모델 호출 아님) 한 번이 `SUCCESS` 인 것으로 판정한다 | 콜백이 원격 페이지라 로컬 포트가 필요 없다. 코드를 사람이 옮기는 단계가 있으므로 그 값이 지나는 길(요청 본문 → stdin)을 한 줄로 좁히고 기록하지 않는다(I7) `[설계 판단]`. 성공 종료 코드와 토큰 공유는 `[미검증]` |
| 웹 로그인(`claude.cli`·`codex.cli`) | 터미널 창을 열지 않는다. `claude auth login --claudeai`·`codex login`(브라우저 OAuth)을 창 없는 자식 프로세스(`CREATE_NO_WINDOW`, `stdin=DEVNULL`)로 실행하고, CLI 가 출력한 https 인증 주소만 공통 규칙(36e 4.3 `auth_url.py`)으로 검증해 로그인 응답의 `url` 로 FE 에 넘긴다(브라우저는 CLI 가 연다. 와스크는 다시 열지 않는다). 토큰은 CLI 가 보관하고 와스크는 만지지 않는다. 끝남은 자식 종료 코드 0 과 상태 명령(`claude auth status`·`codex login status`) 한 번이 로그인됨인 것으로 판정하고(성공이면 상태 캐시도 그 값으로 쓴다), 취소와 시간 초과는 자식 트리를 끝낸다. 정상 종료 뒤에는 정리하지 않아 CLI 가 연 브라우저를 닫지 않는다 | 사용자 지시(2026-12-08): 로그인은 앱 안의 웹 흐름이 원칙이다. 창 없이 실행했을 때 CLI 가 브라우저를 실제로 여는지와 주소 출력 형식은 `[미검증]` |
| 기기 코드 중계 | 만들지 않는다(docs/22 S5 의 "Codex·Grok 은 기기 코드 중계"를 대체) | Codex `--device-auth` 는 베타이고 계정 설정이 필요하다 `[인용]`. 세 제공자를 같은 방식으로 다루는 편이 단순하다 `[설계 판단]` |
| 상태 확인 | 화면을 열 때는 캐시만 읽고, `연결 확인` 버튼이 상태 명령을 즉시 실행한다(제공자당 10초에 1회) | docs/22 4.3 유지 |
| 읽는 필드 | 허용 목록만 파싱하고 나머지 출력은 즉시 버린다(이메일, 조직, 등급 등) | docs/22 I3 유지 |
| 다른 인증 변수 | 상태 명령과 추론을 **같은 환경**(허용 목록, 7절)에서 실행한다. 환경에 API 키 변수가 있으면 이름의 존재만 카드에 경고로 보이고 자식 환경에서 뺀다 | `-p` 는 `ANTHROPIC_API_KEY` 가 있으면 항상 그 키를 쓴다 `[인용 LG A3]`. 구독 표시가 거짓이 되고 과금이 바뀐다(docs/22 I6) |
| 만료 감시 | 상태에 만료 시각이 있으면 `만료 N일 전` 을 보이고 3일 전부터 강조한다 | docs/22 2.4 유지 |
| 로그아웃 | `claude.cli` 는 `claude auth logout` 을 창 없이 서비스가 직접 실행한다(`POST /api/providers/{id}/logout`, 200 `{kind:"cli"}`). `codex.cli` 는 새 터미널 창에서 `codex logout` 을 연다(202 `{kind:"terminal", command}`, 와스크는 그 입출력을 읽지 않고 이후 상태를 서버가 5초 간격 최대 5분 동안 다시 확인한다). `gemini.agy` 는 지원하지 않는다(501 `not_implemented`, 대화형 안의 `/logout` 뿐)(36e 5.5, A-16) | API 의 정본은 36e 6.1 이다 |

## 6. 제공자별 설계

### 6.1 Claude (`claude.cli`, 현행 경로)

- 상태: `claude auth status` 의 종료 코드와 `authMethod`, `loginExpiresAt` 만 읽는다.

| `authMethod` | 판정 | 화면 |
|---|---|---|
| `claude.ai` | 구독 로그인. 사용 가능 | `로그인됨`, `구독`, 만료 표시 |
| `none`(종료 코드 1) | 로그아웃 | `로그아웃`, 로그인 버튼 |
| `api_key`, `api_key_helper` | 구독 경로가 아니다. 환경 허용 목록을 적용했는데도 이 값이면 `policy_blocked` | "API 키로 실행되는 설정이 감지됐습니다" |
| `oauth_token` | `CLAUDE_CODE_OAUTH_TOKEN` 환경 변수 경로. 제품 경로가 아니다(토큰 취급, docs/22 2.3) | 경고 후 차단 |
| `third_party` | 클라우드 공급자 경로 | 차단 |

- 만료: 문서가 "Using Claude Code doesn't extend the login." 이라고 적고, 만료 10일 전부터 CLI 가 stderr 로 경고한다 `[인용 LG A3]`. `loginExpiresAt` 는 v2.1.318 이상에만 있으므로 최소 버전의 근거가 된다.
- 실행: 지금의 argv(`--system-prompt`, `--tools`, `--allowedTools`, `--mcp-config`, `--strict-mcp-config`, `--setting-sources ""`, `--disable-slash-commands`, `--no-session-persistence`, 빈 작업 폴더) 그대로다 `[관찰 claude_runner.py:972-1007]`. `--bare` 는 붙이지 않는다.
- **`--bare` 기본값 변경 위험.** bare 모드는 구독 OAuth 를 읽지 않고, 문서가 `-p` 의 기본값이 될 것이라고 예고한다 `[인용]`. 그 릴리스가 오면 지금의 `-p` 호출이 구독 로그인을 쓰지 못한다. 반대 플래그의 이름은 공개돼 있지 않다 `[미검증]`. 대응:
  1. 경로의 "시험한 최고 버전"을 넘는 CLI 에서 경고를 띄운다(5절).
  2. 질의가 인증 오류로 실패했는데 `auth status` 는 로그인됨이면 "CLI 기본 동작 변경 의심"으로 분류해 안내한다(8절의 실패 뒤 상태 재확인).
  3. 릴리스마다 CLI 변경 기록에서 bare 관련 항목을 확인하고, 구독 로그인을 유지하는 공식 플래그가 나오면 어댑터 argv 에 더한다.
  4. `claude setup-token` 으로 받은 토큰을 환경 변수로 주는 방식은 쓰지 않는다. 우리가 토큰을 다루게 되어 기본 경로의 전제(토큰 비접촉)가 깨진다(36의 C15, 2026-12-06 권고대로 확정).
- 과금: 2026-06-15 공지 기준으로 `claude -p` 와 SDK 사용분은 구독 한도에서 차감된다. 그에 앞서 4월부터 6월 사이에 과금 방식에 관한 발표가 세 번 있었다(4/4 extra usage 전환, 5/13 크레딧안 발표, 6/15 그 안의 보류) `[인용 LG A2]`. 고지에는 "구독 한도에서 차감"만 적고 정책이 바뀔 수 있음을 덧붙인다.
- 약관(필자 해석): 무수정 CLI 에 사용자가 본인 구독으로 로그인하는 형태는 막지 않는다는 문구가 있다. 남는 위험은 셋이다. (가) 게임 중 상시 대기하는 호출이 "ordinary, individual usage" 안인지 기준이 없다. (나) Consumer Terms §3.7 의 자동화 금지에서 예외가 API 키와 명시적 허용뿐이다. (다) 공개 배포하는 앱이 Claude Code 를 실행하면 "preinstalling or running Claude Code in your products" 문장의 대상이 될 수 있고 그 경우 Commercial Terms 동의가 조건이다. (다)는 확인하지 못했다 `[미검증]`. 공개 전에 Anthropic 에 문의할지는 36의 C25 다.
- 표기: 평문으로 "Claude Code 를 실행합니다"는 쓸 수 있고 제품명과 로고는 쓸 수 없다 `[인용]`. 와스크의 이름·아이콘·설명에 Claude 상표를 넣지 않는다.

### 6.2 Codex (`codex.cli`)

- 상태: `codex login status`. 출력 형식이 문서에 없고 이 PC 에서 본 것은 한 줄("Logged in using ChatGPT")이다 `[관찰 docs/22 2.3]`. 종료 코드와 "ChatGPT" 방식 여부만 읽고, 파싱에 실패하면 `unknown` 으로 둔다.
- 방식 강제: 설정 키 `forced_login_method`(chatgpt/api)가 있다 `[인용 LG B]`. 실행 때 `-c` 로 줄 수 있는지는 확인하지 못했다 `[미검증]`(와스크는 이 값을 걸지 않는다).
- 실행(docs/21 5.1 처방 + 새 사실): `codex exec --json --ephemeral --skip-git-repo-check --ignore-user-config --ignore-rules -s read-only -C <빈 폴더> --output-schema <파일>`, MCP 는 호출마다 `-c mcp_servers.<이름>={…}` 와 `tool_timeout_sec=18`, `default_tools_approval_mode="approve"`(비대화 `approval_policy="never"` 에서는 승인이 필요한 MCP 호출이 거부된다 `[관찰 codex 0.172]`), 시스템 프롬프트는 `-c model_instructions_file=<임시 파일>`(웹 도구가 붙으면 뒤에 이름 대응 안내를, 깊은 답이면 맨 끝에 형태 꼬리 문장을 덧붙인다), 웹 검색은 `web_search="live"`(요청에 WebSearch 가 있을 때) 또는 `"disabled"`, 웹 문서 읽기는 `wowweb` 서버(`web_fetch` 만 허용), 셸은 `features.shell_tool=false`.
- 부가 블록·사용자 계층 끄기(`codex_cli.QUIET_KEYS`, 모두 `-c <키>=false`, `approval_policy` 바로 뒤·MCP 서버 앞): Codex 는 우리 지침(`model_instructions_file`) **뒤에** skills 목록, codex_apps 지연 도구 목록, 추천 plugin, collaboration_mode, multi_agent_role·multi_agent_mode 같은 developer 메시지를 붙이고, `--ignore-user-config` 로는 이것들이 빠지지 않는다. 키와 근거(codex 0.172, `codex debug prompt-input` 렌더 비교와 `codex features list` `[관찰]`):

  | 키 | 빠지는 것 | 근거 |
  |---|---|---|
  | `features.apps` | codex_apps 지연 도구 목록 | 렌더 차이 |
  | `features.plugins` | 추천 plugin 목록 | 렌더 차이 |
  | `skills.include_instructions` | skills 목록 | 렌더 차이 |
  | `include_collaboration_mode_instructions` | collaboration_mode | 렌더 차이 |
  | `agents.enabled` | multi_agent_role·multi_agent_mode, 하위 에이전트 도구 | 렌더 차이(`features.multi_agent=false` 만으로는 이 두 블록이 남는다) |
  | `features.multi_agent` | 구형 하위 에이전트 기능 | features 목록의 키. 렌더 차이 없음 |
  | `features.hooks` | 사용자 `hooks.json` 실행 | features 목록의 키. 실행 동작이라 렌더로 확인할 수 없다 |
  | `features.memories` | 사용자 메모리 | features 목록의 키. 실행 동작이라 렌더로 확인할 수 없다 |

  부가 블록의 렌더 크기는 약 13.7k자에서 약 0.8k자(짧은 권한 안내와 환경 문맥)로 준다. 렌더는 사용자 설정을 읽은 상태라 근사치다(`debug prompt-input` 은 `--ignore-user-config` 를 받지 않는다). 실제 호출의 입력 토큰은 도구 호출이 없는 위치 질문에서 21.3k 에서 15.1k 로 줄었다 `[관찰 n=2]`. 보이지 않는 앱·하위 에이전트 도구를 모델이 불러 격리 위반으로 끝나는 경로도 함께 닫힌다. codex 0.172 는 **모르는 키를 조용히 무시**하고(종료 코드 0, 렌더 변화 없음) **값 타입이 틀리면 실행 전체를 거부**한다(`invalid type … expected a boolean`) `[관찰]`. 그래서 시험(`test_codex_executor.QuietAndShapeTest`)이 키 이름 표와 argv 골든, 모든 값이 TOML 불리언 `false` 임을 고정한다. codex 를 올리면 `codex debug prompt-input` 으로 키가 아직 효과가 있는지 다시 확인한다.
- 형태 꼬리 문장(`codex_cli.shape_note`, 깊은 답만): 스키마에 `lines` 와 `report` 가 있는 요청이면 지침 파일 맨 끝(`web_note` 뒤)에 아래 문장을 붙인다. 정책 프롬프트의 lines·report 규칙을 다시 짚을 뿐 새 규칙이 아니고 질문 범주와 무관하다. 빠른 답·검증·salvage·스키마 없는 요청에는 붙이지 않으므로 그 지침 파일은 시스템 프롬프트(와 `web_note`)와 바이트까지 같다. 시스템 프롬프트 본문 바이트는 어느 경우에도 바뀌지 않는다.

  > [답 형태] 위 지침의 lines 와 report 규칙을 끝까지 지킨다. lines 는 첫 줄에 질문의 핵심 답을 쓰고, 이어서 조회 결과로 확인된 항목을 빠뜨리지 말고 한 줄에 하나씩 적는다. report 는 비워 두지 말고 headline 과 sections 를 채우며, 불확실하거나 확인하지 못한 부분이 있으면 caveats 에 적는다.

  근거: codex 는 긴 지침 중간의 형태 규칙을 따르지 않아 report 를 비우고 항목을 줄였다. 꼬리 문장과 부가 블록 끄기를 함께 둔 대조(로컬 DB 켬, 사전 조회 포함, 각 n=1~2)에서 위치·퀘스트·기술 랭크 세 범주 모두 report 의 headline·sections 가 채워졌고, 둘 다 없는 대조군은 세 범주 모두 report 가 비었다 `[관찰]`.
- 세션 파일(`--ephemeral`): 유지한다. Codex 의 `prompt_cache_key` 는 세션 id 에서 나오고(`client.rs` `session_derived_cache_key`) `exec` 은 호출마다 새 세션이라, 이 플래그를 빼도 호출 사이에 캐시 키가 이어지지 않는다. 빼면 대화 전문(지침, 질문, 캐릭터 정보, 도구 결과)이 `CODEX_HOME` 의 세션 파일로 쌓인다. 한 호출 안의 여러 모델 요청 사이에는 캐시가 된다(도구를 부른 호출에서 `cached_input_tokens` 32k~50k) `[관찰]`.
- 구조화 출력: `--output-schema` 는 OpenAI 엄격 구조화 출력이다. 하네스 스키마를 그대로 주면 `turn.failed`(`invalid_json_schema`, "'schema.additionalProperties' is required to be supplied and to be false when strict is true")로 끝난다 `[관찰 codex 0.172, 2026-12-08]`. 실행기(`codex_cli.to_strict`)가 스키마를 복사해 변환한다: 모든 object 에 `additionalProperties:false`, 모든 속성을 `required` 에 넣고 원래 선택이던 속성은 널 허용 유니온(`["<type>","null"]`, enum 은 값에 null 추가)으로 두며, 타입 없는 속성(`report.title`·`headline`·`sections`·`table`·`caveats`, `sources`)은 `STRICT_FILL` 표의 모양(소비 쪽 `clean_report`·`clean_sources` 가 읽는 모양: sections=[{heading, items[]}], table={title, columns[], rows[][]}, sources=[{title, url}], 나머지는 문자열 또는 문자열 배열)으로 채운다. 표에 없는 타입 없는 속성이나 지원하지 않는 키워드가 있으면 시작을 거부한다(질의 오류 `schema_unsupported`, 프로세스를 만들지 않는다). `maxLength`·`maxItems` 는 엄격 모드가 받는다 `[관찰 2026-12-08]`. 받는지 확인하지 못한 검증 키워드(`minLength`, `minItems`, `pattern`, `format` 등)는 지우고 설명문에만 남긴다. 4개 스키마(`FAST_SCHEMA`, `SCHEMA`, `SALVAGE_SCHEMA`, `VERIFY_SCHEMA`) 모두 실제 호출에서 `turn.completed` 와 스키마에 맞는 JSON 이 왔고, 어댑터 전체 경로(`CodexCliExecutor.run`)로 `SCHEMA` 의 report·sources 가 `clean_report`·`clean_sources` 를 통과했다 `[관찰 2026-12-08]`.
- 응답 후처리: 변환이 만든 null(원래 선택이던 속성)은 원래 스키마 기준으로 재귀해 지워 하네스가 키 없음 모양을 받게 한다(`strip_nulls`). 원래 스키마의 type·enum·required·items 로 검증하고(`conforms`) 어긋나면 `bad_output` 이다.
- 스키마 거부 분류: `turn.failed` 문구에 `invalid_json_schema` 가 있으면 `invalid_json_schema`(어댑터 결함)로 분류한다. 인증·한도·네트워크 분류보다 먼저 보고 `turn_failed` 하나로 뭉치지 않는다. 문구 원문은 남기지 않는다. 대시보드 오류 표(`app.js` `ERRORS`)에는 이 분류와 `schema_unsupported` 의 한국어 문구가 없어 코드 이름이 그대로 보인다.
- 모델: `--ignore-user-config` 이면 사용자 설정의 모델이 무시되고 Codex 기본 모델이 쓰인다. `--json` 이벤트(`thread.started` 는 `thread_id` 뿐, `turn.started` 는 필드 없음)에 모델 이름이 없어 어떤 모델이 쓰였는지 확인하지 못했다 `[미검증]`(`codex debug models` 의 목록 맨 앞은 `gpt-6.2-sol` 이지만 기본 모델이라는 근거는 없다). `codex debug models`(읽기 전용, 로그인·호출 없음)는 JSON `{"models":[{slug, display_name, visibility(`list` 또는 `hide`), priority, …}]}` 를 주고 같은 계열(`luna`·`sol`·`astra`·`terra`)이 버전만 달리 여럿 남는다 `[관찰]`. 서비스는 `visibility` 가 `list` 인 항목에서 계열 `luna`=라이트, `sol`=미디엄, `astra`=하이 로 대응해 계열마다 가장 높은 버전을 질의 때 고르고(`-m <slug>`), 목록을 못 받으면 `-m` 을 붙이지 않는다(36e 2.5). 기본 단계는 라이트(`luna`)에 깊이 `low` 다(claude 기본 haiku·agy 기본 hydrogen-low 와 같은 자리, 36e A-11c). 모델 크기(계열)와 별개로 **추론 깊이**를 고를 수 있다: 항목의 `supported_reasoning_levels`(`low`·`medium`·`high`·`xhigh`·`max`·`ultra`, 모델마다 다르다 `[관찰]`) 중 `low`~`xhigh` 를 `-c model_reasoning_effort="<값>"` 로 건다. 고른 모델이 지원하는 값만 걸고, 지원하지 않거나 목록이 값을 주지 않으면 덮어쓰지 않는다. `-m gpt-6-luna -c model_reasoning_effort="low"` 는 실제 호출 12문항에서 오류 없이 돌았고 모델 인자 없음보다 p90 이 짧았다 `[관찰 tiercmp]`. 이벤트에 깊이가 드러나지 않아 모델 안에서 깊이가 바뀌었는지는 직접 확인하지 못했다 `[미검증]`.
- 확인하지 못한 것 `[미검증]`: 코드 모드에서 MCP 호출이 호출마다 `mcp_tool_call` 이벤트로 오는지, 결과 본문이 오는지, `features.shell_tool=false` 일 때 `command_execution` 이 0 인지. `--output-schema` 는 우리 스키마 변환본을 받고 `model_instructions_file` 은 exec 에서 먹는다 `[관찰 codex 0.172]`(위, docs/21 5절). 이 항목들은 경로를 고르는 조건이 아니다. 경로는 선택 가능 규칙(매니페스트 `selectable`, 어댑터 있음, 차단 스위치 밖, 연동 상태, 고지 확인. 36e 4.4)만으로 고르고, 허용 밖 이벤트가 오면 결과를 버리고 Route 를 차단한다.
- 웹 `[관찰 codex 0.172]`: `-c web_search="live"` 가 ChatGPT 로그인에서 동작한다. `web_search` 항목은 `item.started`(질의 비어 있음, `action:{type:"other"}`)와 `item.completed`(`action:{type:"search",queries:[…]}` 또는 `{type:"open_page",url}`, `results[]`: 제목·주소·발췌·도메인)로 온다. 실행기는 끝난 줄에서 `search` → WebSearch, `open_page`·`find_in_page` → WebFetch 이벤트를 낸다. `open_page` 는 본문 대신 줄 수 같은 요약만 주므로 페이지 읽기는 wowweb 로 한다(36a 6.1).
- 격리: 셸이 꺼지는 것이 확인되기 전에는 `hard_isolation=False` 다. 기본 제공자로 지정할 수 없고, 허용한 항목 형식(`agent_message`·`reasoning`·`mcp_tool_call`·`todo_list`·`error`, 요청에 `WebSearch` 가 있으면 `web_search`) 밖의 이벤트(`command_execution`·`file_change` 포함, 대소문자 무시)나 허용 목록에 없는 MCP 도구 이름이 오면 그 질의 결과를 버리고 Route 를 차단한다(docs/22 4.5).
- app-server 전송(기본, 환경 변수 `WASK_CODEX_TRANSPORT=exec` 로 exec 전송으로 바꾼다. 시작하지 못하면 질의마다 exec 로 폴백한다. 설계와 이벤트 대응은 36a 4.5): `codex app-server --listen stdio://` 를 띄워 두고 JSON-RPC 로 질의마다 `ephemeral` thread 를 연다. 로그인·토큰은 CLI 가 관리하는 그대로 쓴다(와스크는 읽지 않는다). 끄기 키(`QUIET_KEYS`)와 `features.shell_tool=false`·`approval_policy="never"` 는 프로세스 인자 `-c` 로, 시스템 프롬프트·`web_note`·`shape_note` 는 `baseInstructions` 로(지침 파일을 만들지 않는다), MCP 서버 표와 `web_search` 는 thread `config` 로, 엄격 스키마는 turn 의 `outputSchema` 로 준다. 동적 도구(`dynamicTools`, 도구 호스트가 실행)는 `WASK_CODEX_DYNAMIC_TOOLS=1` 일 때만 쓰는 실험 옵션이다.
  - 관찰(codex-cli 0.172.0, 2026-12-09, 위치·퀘스트·프로필 문항 RB-001·CQ-021·CQ-017, 로컬 DB 켬, 같은 기본 모델) `[관찰 n=1~2]`: 답 조각(`item/agentMessage/delta`)이 구조화 답에서도 와서 줄 먼저 쓰기가 생긴다(줄 먼저 쓰기가 최종 결과보다 RB-001 2.4초, CQ-021 4.8초 앞섰다). 전체 시간은 exec 전송과 비슷하거나 짧았다(RB-001 10.5→8.1~9.0초, CQ-021 21.1→15.3초, CQ-017 26.1→25.7초). 줄 수·caveats·sources 는 같은 문항에서 같은 수준이었고 report 의 headline·sections 가 채워졌다. 격리 위반은 없었다. 한도 알림(`account/rateLimits/updated`)이 질의마다 1~3회 왔다. 질의마다 새 thread 의 첫 요청은 캐시 적중이 0이었다(같은 turn 안 뒤 요청은 적중). 다만 잰 두 질의는 문항과 도구 목록이 달라 접두가 같은 질의끼리의 적중은 확인하지 않았다 `[미검증]`.
  - 사용자 계층: app-server 에는 `--ignore-user-config` 가 없다. 사용자 `config.toml` 의 모델·추론 깊이가 기본값이 되므로 실행기가 모델과 깊이를 늘 준다(36a 4.5). 사용자 `hooks`·메모리는 끄기 키(`features.hooks`·`features.memories`)로 끈다. thread 를 열 때 `instructionSources` 가 비어 있었다(사용자·프로젝트 지침 파일을 읽지 않았다) `[관찰]`.
  - 동적 도구 `[관찰 n=2]`: 같은 문항에서 답은 같은 모양으로 왔고, 요청마다 입력 토큰이 약 1.1만 늘었다(도구 정의를 매 요청 그대로 보낸다. MCP 주입은 그보다 적다).
- 약관(필자 해석): 자동화에는 API 키를 권하고 ChatGPT 인증 CI 는 "advanced option" 이라고 적는다. CLI 를 서브프로세스로 부르는 것을 금지하는 문구는 찾지 못했다. ToU 의 "Automatically or programmatically extract data or Output" 금지가 이 사용에 닿는지는 판단하지 않는다.

### 6.3 Gemini (`gemini.agy`)

- CLI: Antigravity CLI `agy`. Gemini CLI 는 2026-06-18부터 개인 계정(무료, AI Pro, Ultra, Code Assist 개인)의 Google 로그인을 받지 않고 대체가 `agy` 다 `[인용 LG C]`. Google Workspace 요금제에는 Antigravity 가 들어 있지 않다 `[인용]`.
- 벤더의 로그인: 터미널에서 `agy` 를 한 번 대화형으로 실행하거나 `agy acp --login` 을 실행한다. 헤드리스는 그때 캐시된 자격 증명을 쓴다 `[인용 https://antigravity.google/docs/cli/acp/]`.
- 와스크의 로그인: 기본은 ACP 자동 로그인이다(`Route.auth=cli_web`, `receive=acp`, `wask/connect/acp_login.py`). 창 없는 `agy acp`(JSON-RPC stdio 서버)에 `initialize` 를 보내 `authMethods` 에 `oauth-personal` 이 있는지 보고 `authenticate{methodId:"oauth-personal"}` 를 한 번 보낸다. agy 가 기본 브라우저를 직접 열고 로컬 콜백으로 끝을 받으며 인증 주소는 출력하지 않는다 `[관찰 agy 1.5.26, 격리 홈]`. 와스크는 주소·코드·토큰을 받지 않는다. agy 는 stdin EOF 에 곧바로 종료 코드 0 으로 끝난다 `[관찰]`. 성공 확인은 `agy usage --json` 한 번이고 모델을 호출하지 않는다. 보조 로그인 `코드로 로그인`(브라우저가 열리지 않을 때, 또는 `initialize` 가 오지 않거나 `oauth-personal` 이 없을 때의 `acp_unsupported`): 창 없는 `agy acp --login` 에 승인 코드를 붙여 넣는다(`receive=paste`). TTY 없이 실행해도 주소와 붙여 넣기 안내를 평문으로 내고 stdin 을 기다린다 `[관찰 agy 1.5.26]`. 틀린 코드는 `couldn't log in: token exchange failed: oauth2: "invalid_grant" "Bad Request"` 와 종료 코드 1, 코드 없이 stdin 이 닫히면 `login cancelled: no authorization code was entered` 와 종료 코드 1 이다 `[관찰]`. 둘 다 안 되면 화면이 터미널에서 `agy`(또는 `agy acp --login`)로 로그인한 뒤 `연결 확인` 을 누르라고 안내한다(36e 4.3). `authenticate` 성공 응답의 모양과 소요 시간, 이미 로그인된 상태와 브라우저 취소 때의 동작, 토큰 저장 위치(Windows 자격 증명 관리자 `gemini:antigravity`)와 인자 없는 `agy` 와의 공유는 `[미검증]`. ACP `logout` 은 부르지 않는다.
- 로그아웃: 하위 명령이 없고 대화형 안의 `/logout` 슬래시 명령뿐이라 와스크가 대신 실행하지 않는다 `[관찰 agy --help]`.
- **상태 확인의 대체 수단**(상태 명령이 문서에 없다):

| 안 | 내용 | 평가 |
|---|---|---|
| 가. 질의 결과로 갱신 | 상태를 `unknown`("확인 안 됨")으로 두고, 질의가 성공하면 `logged_in`(확인 시각), `authentication required` 로 끝나면 `logged_out` 으로 바꾼다 | 추가 호출이 없다. 첫 질문 전에는 상태를 모른다 |
| 나. 확인 호출 | `연결 확인` 버튼을 눌렀을 때만 가장 짧은 `agy -p` 를 한 번 실행한다 | 모델 호출 1회가 한도에서 차감되고 Google 로 요청이 간다. 버튼에 그 사실을 적는다 |
| 다. 자격 증명 파일 존재 확인 | `agy` 의 캐시 파일이 있는지 본다 | 벤더 자격 증명 저장소에 손대는 것이라 I1 과 어긋난다. 채택하지 않는다 |
| 라. 미문서 명령 탐색 | 설치 뒤 `agy --help` 로 상태 하위 명령이 있는지 확인 | P5 의 선행 확인 항목 `[미검증]` |

  **가 + 나**(주기적 확인 호출은 하지 않는다)로 확정됐고(36의 C13, 2026-12-06 권고대로), 라에서 공식 명령이 확인되면 그것으로 바꾼다.
- 실행(agy 1.5.26 `[관찰]`): `agy -p <프롬프트> --output-format stream-json [--json-schema <스키마>] --print-timeout <N>s --sandbox --settings <파일> [--model <id>]`, 작업 폴더는 실행마다 새 빈 폴더다. `--mcp-config` 플래그는 없다(미정의 플래그는 exit 2). 시스템 프롬프트를 지정하는 플래그도 없어 요청 앞에 붙인다 `[설계 판단]`.
- 출력 모양 `[관찰]`: stream-json 줄은 `{"event": "init"|"step_update"|"result", "<event>": {…}}` 이다. `init` 에는 `model`(지정했을 때), `cwd`, `tools`, `permission_mode` 가 있다. `step_update` 는 `step_index`, `state`(`ACTIVE`·`DONE`·`ERROR`), `step_type`(`user_input`·`agent_response`·`tool`·`error_message`·`finish`), 답 조각 `text_delta` 를 갖고, 도구 단계는 `tool_name` 과 `tool_info{name, parameters, output | error}` 를 더한다. MCP 도구는 `tool_name: call_mcp_tool`, `parameters.ServerName`·`ToolName` 으로 온다. `result` 는 `status`(`SUCCESS`·`ERROR`), `response`, `structured_output`(스키마를 줬을 때), `duration_seconds`, `num_turns`, `usage{input_tokens, output_tokens, thinking_tokens, cache_read_tokens, total_tokens}`, 막혔을 때 `denied_actions` 를 갖는다. `--output-format json` 의 결과는 같은 필드를 평평하게 담는다(`error`, `finished_reason` 포함).
- 도구(MCP) 연결 `[관찰]`: 실행 폴더에 `.agents/plugins/wask/plugin.json`(`{"name":"wask"}`)과 `mcp_config.json`(`{"mcpServers":{"<서버>":{"command","args","env"}}}`, http 는 `url`)을 쓰면 서버가 `wask_<서버>` 이름으로 붙는다. headless 는 허용 규칙이 없는 도구 요청을 자동 거부하고(응답이 빈 채 종료 코드 0, `denied_actions`) 안내를 stderr 에 낸다. 그래서 `--settings` 의 `permissions.allow` 에 도구마다 `mcp(wask_<서버>/<도구>)` 를 정확히 적는다. 사용자 전역 설정(`~/.gemini/config`)은 바꾸지 않는다. 모델은 MCP 도구를 부르기 전에 agy 가 사용자 홈 아래 `.gemini/antigravity-cli/mcp/wask_<서버>/<도구>.json` 에 쓴 도구 스키마 파일을 읽을 수 있고, 어댑터는 그 경로의 읽기만 허용 밖으로 보지 않는다. 큰 MCP 결과는 단계의 `output` 없이 `.gemini/antigravity-cli/brain/<대화 id>/.system_generated/steps/<단계 번호>/output.txt` 로 넘어가고 모델이 그 파일을 `read_file` 로 읽는다. 어댑터는 그 파일로 도구 본문을 채우고, 이 실행의 대화 id 와 output 없이 끝난 허용 MCP 단계의 그 파일(1 MiB 이하) 읽기만 허용한다(36a 6.1).
- 웹 `[관찰 agy 1.5.26]`: 내장 `search_web` 은 `-p --sandbox` 에서 허용 규칙 없이 돌고 단계의 `tool_info.parameters.query` 로 질의가 온다(결과 본문은 오지 않는다). 내장 `read_url_content` 는 init 도구 목록에 있으나 `--sandbox` 에서 모델이 쓸 수 없다고 답했다(`read_url(<도메인>)` 허용 규칙을 줘도 같았다, 원인 `[미검증]`). 내장 `search_web` 은 `permissions.deny` 의 `search_web(*)`(규칙은 받아들여지지만 막지 못했다)로도 막히지 않는다 `[관찰]`. 규칙 문법은 `command(…)`, `read_url(<도메인>)`, `execute_url(…)`, `read_file(…)`, `write_file(…)`, `mcp(…)` 뿐이다. 그래서 페이지 읽기는 wowweb 를 같은 플러그인에 붙이고(`wask_wowweb`) `mcp(wask_wowweb/web_fetch)` 한 줄만 허용한다. 실행기는 `search_web` → WebSearch, wowweb 호출 → WebFetch 이벤트로 낸다(36a 6.1). 요청에 해당 웹 도구가 없으면 두 도구 모두 격리 위반이다.
- 모델 `[관찰]`: `agy models`(읽기 전용)는 `<id>	<표시명>` 줄을 내고(진행 안내 "Fetching available models..." 는 stderr) 지금은 `gemini-<버전>-<계열>-{low,medium,high,xhigh}` 꼴이 계열 셋(`neon`·`carbon`·`hydrogen`)만큼 있고 버전 없는 `gemini-pro-orchestrator*` 와 Claude 항목도 나온다. `--model <id>` 로 지정하고 모르는 id 는 목록을 보이며 exit 1 이다. **서비스는 이 id 를 코드에 두지 않는다**: id 의 접미사 `low`·`medium`·`high`·`xhigh` 는 **추론 깊이**이고 접미사 앞의 계열이 **모델 크기**다. 단계는 계열과 기본 깊이로 푼다(기본·가벼움 `hydrogen` low, 보통 `neon` low, 높음 `neon` high. 계열이 하나뿐이면 모든 단계가 그 계열, 36e 2.5). 같은 계열·깊이에서 버전이 가장 높은 항목을 질의 때 이 목록에서 고르고, 목록을 못 받으면 `--model` 을 붙이지 않는다(36e 2.5). `agy --help` 에 `--effort` 도 있다. 서비스는 깊이를 `--model` 의 id 접미사로 걸고, 모델을 풀지 못했을 때만 `--effort low` 를 붙인다(36e 2.5). `--model` 없이 실행하면 기본 모델은 `Gemini 4 Neon (High)` 다 `[관찰 agy 1.5.26, cli.log]`.
- 권한: `-p` 의 기본 모드는 `request-review` 이고 headless 라 승인이 필요한 요청은 자동 거부된다 `[관찰]`. 빈 작업 폴더, `permissions.deny:["command(*)"]`, `--sandbox` 를 함께 쓴다. 승인할 수 없는 요청은 거부된 채 종료 코드 0 으로 끝나므로 종료 코드만으로 성공을 판단하지 않는다 `[관찰]`.
- 확인하지 못한 것 `[미검증]`: `permissions.deny` 규칙과 `--sandbox` 가 셸 실행을 실제로 막는지(셸을 실행하는 시도는 하지 않았다), 로그인이 끊겼을 때의 오류 문구, 사용자 전역 설정(hooks·전역 MCP)이 같은 호출에 적용되는 것을 막는 방법, 환경에서 읽는 API 키 변수 이름.
- 무출력 구간 `[관찰 2026-12-08]`: 도구 호출 뒤 줄이 하나도 오지 않는 구간이 60~75초 이어지고도 성공하는 실행이 있다(3회 중 2회). 이 구간이 하네스의 모델 무이벤트 한도(`NO_PARTIAL_MODEL_STALL_S` 60초)에 걸려 정상 실행이 `stalled` 로 끊기지 않도록 어댑터가 자식 프로세스가 살아 있는 동안 10초마다 `heartbeat` 정규 이벤트를 낸다(`HEARTBEAT_S`). 프로세스가 끝났거나 취소됐으면 내지 않고 읽기 루프가 끝나면 하트비트 스레드도 끝난다. 하트비트는 모델 무이벤트 시계만 되돌린다. 하드 상한(`Watchdog.hard_cap`), 진행 중 도구의 단계 한도, 취소, agy 자신의 `--print-timeout` 은 그대로 안전망이다. 그래서 살아 있지만 멈춘 agy 는 하드 상한(기본 180초)에서 `timeout` 으로 끝난다.
- **"raw model proxy" 경계(C14).** 약관 §6 의 허용 예(헤드리스, 다른 하니스에서 도구·서브에이전트로 호출)와 금지 예(하니스를 외부 에이전트 루프나 추론 백엔드의 "raw model proxy" 로 사용)를 나란히 놓으면, `agy` 에 에이전트 작업을 맡기는 것은 허용 예와 같은 형태이고 와스크가 돌리는 루프의 완성 엔드포인트로 쓰는 것은 금지 예와 같은 형태다 `[추정 LG 1.1, 법적 판단 아님]`. 권고(C14 는 열림: 사용자가 다르게 답했고 내용을 받지 못했다, 36 의 7.3 Q3): `gemini.agy` 는 **`agy` 가 도구 루프를 소유하는 실행**에만 쓰고 `LoopExecutor` 의 전송 계층으로 쓰지 않는다(36a 5절). **또 이 Route 에서 도구 없는 salvage 단발 호출도 끈다.** salvage 는 와스크가 모은 증거를 넘겨 도구 없이 문장만 받는 호출이라, 이 Route 의 호출 가운데 금지 예(추론 백엔드로 사용)와 형태가 가장 가깝다. 끄면 멈춘 질문은 "확인된 사실" 폴백으로 끝난다. salvage 를 같은 Route 로 두는 것은 덜 보수적인 선택지다.
- 데이터: 대화(Interactions)가 Google 의 평가·개발·개선에 쓰이고 설정에서 거부할 수 있다 `[인용]`. 이 약관은 가져오기 도구의 요약으로 읽었으므로 고지 문안을 확정하기 전에 원문을 다시 확인한다. 외부 전송 고지에 적는다(36d 7절).
- 격리(36의 R26): `-p` 의 기본 모드가 `auto` 이고 읽기 전용 프리셋이 없으며 거부된 셸 요청이 종료 코드 0 으로 끝난다는 세 가지가 겹친다. `hard_isolation=False` 로 두고(기본 지정 불가), 허용 밖 도구 이벤트가 보이면 결과를 버리고 Route 를 차단한다. deny 규칙과 `--sandbox` 의 실제 동작은 확인하지 못했다 `[미검증]`.
- 한도: 무료는 주간 기본 한도, Pro·Ultra 는 5시간 단위 한도에 주간 한도가 더해진다. 일일 요청 수 수치는 공개돼 있지 않다 `[인용]`.

## 7. 실행 권한, 환경, 프로세스 정리

이 절의 변경은 **동작이 달라지므로 P5** 에서 한다(P1 은 argv 동일이 기준이다).

| 항목 | 설계 | 근거 |
|---|---|---|
| 자식 환경 | 두 가지를 함께 쓴다. **(1) 인증 변수 거부 목록**: 지금 환경에서 인증 변수(`ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`, `CLAUDE_CODE_OAUTH_TOKEN`, 클라우드 공급자 변수, `OPENAI_API_KEY`, `CODEX_API_KEY`, Gemini·Google API 키 변수)만 뺀다. 먼저 이것을 적용한다. **(2) 최소 허용 목록**: 시스템 필수(`SystemRoot`, `SystemDrive`, `WINDIR`, `PATH`, `PATHEXT`, `COMSPEC`, `USERPROFILE`, `USERNAME`, `APPDATA`, `LOCALAPPDATA`, `ProgramData`, `ProgramFiles` 계열, `TEMP`, `TMP`, `HOMEDRIVE`, `HOMEPATH`, 프록시 변수)와 그 CLI 의 설정 변수(`CLAUDE_CONFIG_DIR`, `CODEX_HOME` 등)만 남긴다. 허용 목록은 CLI 마다 "그 환경에서 `--version` 과 상태 명령이 성공한다"를 시험으로 확인한 뒤에 켠다. 허용 목록을 쓰더라도 거부 목록을 그 위에 한 번 더 적용한다(접두로 허용한 이름에 인증 변수가 섞이는 일을 막는다) | 지금은 전체 복사다 `[관찰 claude_runner.py:2363-2368]`. 인증 우선순위 `[인용 LG A3]`. 허용 목록만 쓰면 필요한 변수를 놓쳐 CLI 가 뜨지 않거나 로그인을 인식하지 못할 수 있다 `[추정]`(36의 R27). `agy` 가 읽는 변수 이름은 `[미검증]` |
| Claude 권한 플래그 | 후보: `--permission-mode dontAsk`, `--permission-prompts none`, 도구 없는 등급에 `--disallowedTools "mcp__*"`. 추가 전후로 접두 캐시 적중률(`cache_read_input_tokens`)이 같은지 승인된 유료 호출로 확인한다 | `[인용 LG 1]`. 플래그가 CLI 의 요청 구성을 바꾸는지 `[미검증]` |
| 작업 폴더 | 빈 폴더(지금 `%LOCALAPPDATA%\wowf_ask\sandbox`). `--bare` 없는 `-p` 는 작업 폴더의 `.claude/settings.json` 훅과 `.mcp.json` 을 신뢰 확인 없이 실행하므로 폴더가 비어 있어야 한다 | `[인용 LG A3]`, `[관찰 claude_runner.py:348]` |
| 인자 전달 | 셸을 거치지 않는 argv 목록(현행). 프롬프트는 argv 로 전달한다(현행). Windows 명령줄 상한은 32,767자이고, MCP 넷과 퀘스트 하네스·페르소나를 켠 조합에서 사용자 프롬프트를 뺀 argv 가 약 17,700자(시스템 프롬프트 13,770자)다. 사전 조회 블록(상한 6,000바이트), 질문과 대화 맥락, 따옴표 이스케이프가 더해진다. P5 에서 실제 질의의 길이를 계측하고 상한의 80% 를 넘는 조합이 있으면 stdin 전달로 바꾼다. 질문 원문이 명령줄에 실려 같은 PC 의 다른 프로세스가 볼 수 있다는 점도 stdin 전달이 줄인다 | UD 9절은 stdin 을 권한다. argv 시험 15개 파일이 지금 형태를 지킨다(36a 11절). 길이는 `[관찰: build_cmd 로 계산]`, 실제 여유는 `[미검증]`(36의 R21) |
| 프로세스 트리 정리 | Windows Job Object. 실행마다 job 을 만들어 CLI 프로세스를 넣고(`AssignProcessToJobObject`), 취소는 `TerminateJobObject`, job 에는 `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`(0x2000, 확장 구조체)를 건다. 서비스 프로세스 전체에도 바깥 job 하나를 걸어 서비스가 죽으면 자식이 남지 않게 한다. 로그인 터미널과 갱신 헬퍼는 `BREAKAWAY_OK`(0x800)로 job 밖에서 띄운다. API 가 실패하면 지금의 `taskkill /T /F` 로 내려간다. `gemini.agy` 의 웹 로그인 자식은 job 에 넣지 않고(정상 종료 때 CLI 가 연 브라우저를 닫지 않는다) 취소·제한 시간·예외·서비스 종료 때만 `taskkill /T /F` 로 끝낸다(36e 4.3) | `[인용 PK E2]` 중첩 job 은 Windows 8 이상. 지금은 멈춤 시 `proc.kill()` 이라 MCP 자식이 남을 수 있다 `[관찰 1930, 추정]` |
| 시작 파일과 job | uv 시작 파일이 자식 Python 을 자체 job 에 넣는지, 우리 job 과 겹칠 때의 동작 | `[미검증]` P4 시험 항목 |
| 로그 | 서브프로세스 stdout·stderr 원문을 로그와 오류 메시지에 남기지 않는다. 지금 `no result (exit N)` 뒤에 붙는 stderr 200자(2098-2101)는 마스킹을 거치게 하고 분류 코드만 화면에 보인다 | docs/22 I3, `[관찰]` |
| 표준 입출력 | 창 없는 시작 파일(트레이) 아래에서는 서비스에 표준 입출력 핸들이 없다. 자식 CLI 를 띄울 때 `stdin` 을 명시하고(지금의 호출은 `stdout`·`stderr` 만 준다, `claude_runner.py` 1894-1895), 서비스의 `print` 로그는 파일 로그로 바꾼다 | `[관찰]` 호출 형태. 창 없는 프로세스에서의 실제 동작은 `[미검증]`(36의 R14, P4 수용 기준) |

## 8. 오류 분류

UD 10절의 표를 Python 분류로 옮기고 이 프로젝트에 있는 것(격리 위반, 멈춤)을 더했다.

| 분류 | 판정 | 동작 | 화면 |
|---|---|---|---|
| `cli_missing` | 실행 파일 없음(지금 `claude CLI not found`) | Route 상태 `not_installed` | 공식 설치 안내 |
| `cli_version_unsupported` | 최소 버전 미만 | 실행 전 차단 | 갱신 안내 |
| `auth_required` | 실패 뒤 상태 재확인에서 로그아웃·만료, `agy` 의 `authentication required` | Route 서킷 브레이커를 즉시 연다. 자동 재시도 없음 | 재로그인 버튼 |
| `rate_limited` | 구독 한도 오류. siwc 는 `subscription_sharing_usage_limit_exceeded` `[인용]` | 쿨다운 뒤 반열림. 다른 계정·다른 Route 로 넘기지 않는다 | "구독 한도에 도달"과 마지막 발생 시각 |
| `entitlement_missing` | 로그인은 됐으나 그 구독에 사용 권한이 없음(siwc 의 `…_unavailable` 등) | 중단 | 사유 |
| `policy_blocked` | Gate 실패(차단 스위치, 동의 없음, 환경 키 충돌) | 실행 전 차단 | 사유 |
| `unsupported_capability` | 등급이 요구하는 능력이 Route 에 없음 | 실행 전 차단. 기능을 조용히 빼지 않는다 | 안내 |
| `isolation_violation` | 허용 밖 도구 이벤트 | 결과 폐기, Route 차단 | 경고 |
| `stalled`, `timeout` | 워치독(하네스) | salvage, 그다음 확인된 사실 폴백(현행). `gemini.agy` 는 salvage 없이 폴백(권고이며 C14 는 열림, 36 의 7.3 Q3) | 현행 |
| `bad_output` | 구조화 답 해석 실패 | 현행 | 현행 |
| `transient_network` | (직접 HTTP) 연결 실패 | 첫 출력 전에만 1회 재시도. 출력이 나온 뒤에는 자동 재실행하지 않는다 | |
| `cancelled` | 사용자·상위 취소 | 정리 | |

- **실패 뒤 상태 재확인.** 구독 한도 초과와 로그인 만료 때 각 CLI 가 내는 `subtype`·stderr 형식은 확인하지 못했다 `[미검증 HN]`. 문구 파싱에 기대지 않고, 실패하면 상태 명령을 한 번 다시 돌려 `auth_required` 인지 가른다. 한도 문구는 P5 에서 실제 출력을 픽스처로 모아(사용자 승인 뒤) 분류기에 더하고, 그 전에는 "알 수 없는 실행 오류"로 둔다.
- 지금은 이런 오류가 `deep_fail` 로 떨어져 salvage 를 한 번 더 부른다 `[관찰 HN 2.4]`. `auth_required`·`rate_limited`·`policy_blocked` 는 salvage 를 건너뛴다.
- **자동 폴백 없음.** 다른 회사로도, 실험 경로와 기본 경로 사이로도 자동으로 넘기지 않는다(docs/22 S7 유지, 사용자 결정 4). UD 10절은 "사전 동의된 route 에 한정한 fallback"을 허용하지만 이 프로젝트는 그것도 두지 않는다. 한 질의는 한 회사로만 간다는 고지 범위를 지키기 위해서다.

## 9. 실험 경로

### 9.1 공통 규칙

| # | 규칙 |
|---|---|
| E1 | `openai.siwc` 는 기본 꺼짐이고 켜려면 12절의 위험 동의가 필요하다(문안 버전이 바뀌면 다시 받는다). `claude.oauth` 는 결정 10(C32 i)으로 **배포물에 포함돼 고를 수 있는 선택지**이고(활성 경로의 기본은 `claude.cli`), 선택·로그인 전에 위험 고지 확인을 받으며, 다른 앱의 자격 증명을 읽는 동작은 최종 사용자의 명시 동의 뒤에만 한다(설계 제약, 12·13절) |
| E2 | 기본 경로가 실패해도 실험 경로로 자동 전환하지 않는다. 반대도 같다 |
| E3 | 토큰은 매니페스트의 `Bind` 에 적힌 주소로만 간다. HTTP 리다이렉트를 따라가지 않거나, 따라가더라도 다른 출처에는 `Authorization` 을 싣지 않는다 |
| E4 | 로그인은 **시스템 브라우저**에서 한다. 앱 창(pywebview)에서 제공자 로그인 페이지를 열지 않는다(UD 7.1 "embedded WebView 에서 비밀번호를 수집하지 않는다") |
| E5 | 화면에서 공식 CLI 경로와 구분해 표시한다. `claude.oauth` 는 목록에 올리지 않고, `openai.siwc` 는 접힌 `실험 경로` 구역에 둔다(36e 5.3) |
| E6 | Route 당 계정 하나. 계정 풀, 한도에 걸렸을 때의 계정 전환은 만들지 않는다(UD 8절은 풀을 "명시적 계정 저장용"으로 두지만 여기서는 필요가 없다) |
| E7 | 차단 스위치로 Route 단위로 끌 수 있다(3절) |

**로그인 안내의 기본 `[설계 판단]`.** 사용자가 2026-12-06 에 "oauth 는 기술적, 기능적 통로로서 동작 하며 기본적으로는 사용자에게 claude cli 방식을 가이드 할예정 입니다 (oauth 는 기능 하도록 합니다 hermes/pi/opencode 처럼)"라고 했다(원문은 36 의 9.5). 어느 컨펌 항목의 답인지는 지정하지 않았다(내용 없이 "다르게"로만 답한 항목은 Q3(C14)와 Q6(C32 iii)이고, 이 문장이 Q6 의 내용일 가능성을 먼저 확인한다. C14 는 Gemini 항목이라 문장과 가장 맞지 않는다). 필자는 이를 "기본 안내는 claude CLI 방식이고 OAuth 는 기능으로 동작하게 둔다"로 읽는다 `[설계 판단]`: 제공자 화면과 랜딩의 첫 안내는 `claude.cli`(CLI 웹 로그인)이고, OAuth 경로는 실험 경로 구역에서 쓸 수 있게 둔다. 실험 Route 를 기본 제공자로 지정할 수 없다는 12절의 공통 규칙은 그대로다. 기존 확정 사항과의 관계는 아래와 같고 모순으로 보이는 곳은 지우지 않고 열린 질문으로 둔다.

- 결정 4·E5("실험 기능은 기본 경로를 대체하지 않는다")와 같은 방향이다.
- 결정 10·C32 (i)는 `claude.oauth` 를 배포물에 포함해 기본 켬으로 정했다. 위 문장의 뜻은 2026-12-08 지시로 확정됐다(36 결정 14, 36e A-26): OAuth 는 고를 수 있는 선택지로 동작하고, 기본 안내는 claude CLI(`권장` 배지)다.
- C20(Gemini 직접 OAuth 는 만들지 않는다)은 이 문장이 Gemini 에도 미치면 어긋난다. 문장이 Claude 뿐인지, OpenAI(`openai.siwc`)까지인지 확인이 필요하다.
- "hermes/pi/opencode 처럼"의 세 사례는 같은 방식이 아니다(13절 표: OpenCode 는 2026-03 에 직접 OAuth 를 제거하고 Claude Code 의 로그인을 그대로 쓰고, Pi 는 사용자 문서의 지원 구독 표에 Claude 가 없다). 어느 방식과 같은 결인지 확인이 필요하다.

**열린 질문(36 의 7.3 Q21).** 이 문장이 어느 컨펌 항목에 대응하는지 사용자 확인이 필요하다. Q6(C32 iii)의 내용일 가능성을 먼저 확인하고, 그 밖의 후보는 C16·C17·C20(C18·C19 도 가능)이다. C14 는 Gemini 항목이라 가장 맞지 않는다.

### 9.2 `openai.siwc` (공식 경로)

사실 `[인용 LG D1]`: Sign in with ChatGPT 의 오픈소스 토큰 공유는 "open-source and locally hosted apps" 가 대상이다. PKCE S256 을 쓰고, `client_id=dynamic_agent_client` 로 등록하면 클라이언트 ID 가 발급되며 이를 저장해 재사용한다. 클라이언트 시크릿과 파트너 API 키가 필요 없다. redirect 의 호스트는 `127.0.0.1` 만 되고(`localhost` 로 바꾸지 말 것), 포트는 예시가 `:1455/auth/callback` 이되 다음 로그인에서 다른 빈 포트를 쓸 수 있다. 고정인 것은 scheme, host, path 다. scope 는 `offline_access resource.invoke chatgpt.tokens.use.direct`. 추론은 `POST https://api.openai.com/v1/responses` 에 Bearer, `store:false`, `stream:true` 이고 backend-api 는 쓰지 않는다. 이미지 생성, file search, Code Interpreter, computer use, 호스팅 MCP, `tool_search`, 오디오·비디오, Files API 는 지원하지 않는다. 오픈소스가 필수 조건인지와 라이선스 요건은 확인되지 않았다.

구현 설계:

1. Gate(로그인 전)를 통과하면 등록 정보를 확인한다. 저장된 클라이언트 ID 가 없으면 동적 등록을 한다.
2. `state`, PKCE verifier 를 `secrets` 로 만든다. challenge 는 S256.
3. **리스너를 먼저 띄운다.** `127.0.0.1` 의 빈 포트에 묶고(1455 를 먼저 시도), 경로는 `/auth/callback`, 한 번만 받고, 5분 뒤 닫는다.
4. 시스템 브라우저로 승인 주소를 연다(E4).
5. 콜백의 `state`, 경로, 오류를 검증한다. Gate(토큰 교환 전)를 통과하면 같은 redirect URI 와 verifier 로 토큰을 교환하고 받은 scope 를 확인한다.
6. vault 에 저장하고(10절) 화면에는 계정 핸들만 돌려준다. verifier 와 코드는 폐기한다.
7. 추론은 `LoopExecutor` + Responses 전송 계층이다(36a 5절). 요청마다 Gate(추론 전)와 토큰 임대(만료가 가까우면 갱신)를 거친다.

구현 전에 원문으로 확인할 것 `[미검증]`: 동적 등록의 엔드포인트와 요청 형식, 함수 호출과 스키마 응답 형식의 지원 여부(미지원 목록에는 없다), 폐기(revoke) 엔드포인트, 토큰 묶음의 크기, 저장소가 공개돼 있어야 하는지.

HTTP 와 SSE: 표준 라이브러리(`http.client`)와 직접 만든 SSE 파서(여러 줄 `data`, UTF-8 분할, 하트비트, 종료 이벤트, 끊김)로 시작한다. 취소와 제한시간이 불안정하면 `httpx`(BSD-3)와 `httpx-sse`(MIT)를 docs/33 7.1 의 기준으로 추가한다. OAuth 라이브러리(`authlib` 등)는 쓰지 않는다. PKCE 와 콜백은 몇십 줄이다 `[설계 판단]`.

SIWC 문서는 다른 방식도 안내한다. 앱이 `codex app-server` 를 띄우고 자식 환경에 `ACCESS_TOKEN` 을 주입하는 것이다 `[인용 LG D1-e]`. 토큰을 환경 변수로 넘기게 되고 Codex CLI 가 추가로 필요해 채택하지 않는다 `[설계 판단]`.

### 9.3 `claude.oauth`

공통 OAuth 엔진, vault, 갱신, `LoopExecutor` 는 9.2 와 같은 부품이고 이 Route 에만 필요한 것은 Messages 전송 계층이다. 사용자 결정(결정 10)으로 이 Route 를 만들고 배포물에 넣으며 고를 수 있다(C18·C19·C32 i). 설계는 13절이고 요지는 아래다. **구현 상태**: Messages 전송·`ToolLoop`·도구 호스트(36e B3b)는 구현돼 있고 공통 OAuth 엔진·vault·갱신·두 어댑터(36e B3a)는 빈 틀이다. 어댑터 (나)는 사용자 판단 전까지 만들지 않으므로 이 빌드의 Route 는 어댑터 없음(`adapter_missing`)으로 선택·로그인·질의가 모두 막힌다 `[관찰]`.

- **두 어댑터를 모두 구현해 전환 가능하게 둔다.** (가) 공식 등록 경로(Anthropic 의 승인·등록 정보가 있을 때)와 (나) 사례와 같은 방식(다른 제품의 클라이언트 식별자 재사용·공식 클라이언트 자처). 공통 OAuth 엔진·vault·전송 계층은 한 벌이고 어댑터만 바꾼다. 활성 방식은 사례와 같은 방식이다(C18a=나). 등록 정보가 확보되면 설정으로 공식 등록 경로로 전환한다.
- **다른 앱의 자격 증명 읽기(C18b="한다")** 는 사용자가 확정한 제약(읽기 전 최종 사용자 동의, 원문 비보존) 아래에서 한다(11절). 읽는 범위 최소화는 `[설계 판단]` 이다.
- 모의 인증 서버와 모의 Messages 서버로 전 구간을 시험한다(14절 T01·T02·T07). 실연결은 사용자의 테스트 계정으로 사용자 승인 뒤에 한다(T12).
- 끄는 방식은 설정 기본값을 끔으로 둔 새 버전 배포로 확정됐고(C32 ii) 위험 고지 문구의 범위(C32 iii)는 열려 있다.

### 9.4 Gemini 직접 OAuth: 만들지 않는다

Antigravity Terms §6 이 OAuth 토큰을 공식 런타임 밖 제3자 소프트웨어에서 직접 쓰는 것을 금지하고, Gemini CLI ToS(개정 2026-04-10)가 "(for example, using OpenClaw with Gemini CLI OAuth) is a violation of applicable terms and policies." 라고 적으며, 2026-02 부터 그렇게 쓴 유료 사용자의 대량 정지가 보고됐다 `[인용 LG C]`. Google 쪽에는 SIWC 같은 공식 직접 연동이 없다. Gemini 는 `gemini.agy` 만 둔다(36의 C20, 2026-12-06 권고대로 확정).

## 10. 자격 증명 vault, 갱신, 로그아웃, 마스킹

실험 경로에만 해당한다. 기본 경로는 자격 증명을 저장하지 않는다.

### 10.1 저장 방식

Windows 자격 증명 관리자의 한 항목은 `CredentialBlobSize` 가 최대 2,560바이트다 `[인용 PK E2]`. access token, refresh token, 부가 정보를 합친 묶음이 이를 넘을 수 있다 `[추정]`.

| 안 | 내용 | 평가 |
|---|---|---|
| V1 분할 저장 | `keyring` 으로 자격 증명 관리자에 N개 항목으로 쪼개 넣고 목차 항목을 둔다 | 여러 항목에 걸친 쓰기가 원자적이지 않다(중간에 죽으면 반쪽). 버전 비교 후 교체(CAS)가 어렵다. 의존 추가(`keyring`, `pywin32-ctypes`, `jaraco.*`) |
| **V2 DPAPI 암호화 파일(권고)** | `CryptProtectData`(사용자 범위, `ctypes`)로 암호화한 한 파일을 `%LOCALAPPDATA%\wask\vault\<키 해시>.bin` 에 둔다. 임시 파일에 쓰고 `os.replace` | 크기 한도가 없다. 한 파일이라 원자적 교체와 CAS 가 단순하다. 새 의존이 없다. 자격 증명 관리자도 같은 사용자 범위 보호라 보안 수준이 같은 급이다 `[추정]` |
| V3 키만 보관 | 자격 증명 관리자에는 32바이트 키만 두고 파일을 AES 로 암호화 | `cryptography` 의존이 생긴다. V2 보다 얻는 것이 없다 |

- V2 로 확정(36의 C17, 2026-12-06 권고대로). DPAPI 는 Windows 전용이다. UD 8절의 "Windows Credential Manager/DPAPI, 평문 fallback 금지"와 같은 방향이고 2,560바이트 한도 때문에 DPAPI 쪽을 고른 것이다. DPAPI 를 쓸 수 없으면 실험 경로를 켜지 않는다(평문으로 내려가지 않는다).
- 한계: 같은 Windows 사용자로 도는 다른 프로세스는 복호화할 수 있다. 벤더 CLI 의 자격 증명 파일이 평문인 것(docs/22 7절)보다 나쁘지 않지만 "안전한 금고"라고 표현하지 않는다.
- 레코드: `{v, route, account, client_id, scope, access_token, refresh_token, expires_at, updated_at}`. `v` 는 쓸 때마다 1 늘어나는 버전이다. vault 키는 `route + issuer + client + account` 의 해시다(UD 8절). 설정 파일과 화면에는 불투명한 계정 핸들만 둔다.
- macOS 는 후순위다. 같은 `Vault` 인터페이스 뒤의 Keychain 구현은 `[미검증]` 후보다(36c 6.1).

### 10.2 갱신 coordinator

1. 만료 5분 전부터 갱신 대상이다.
2. 프로세스 안에서는 계정별로 하나만 갱신한다(진행 중이면 그 결과를 기다린다).
3. 프로세스 사이에서는 vault 파일 옆의 잠금 파일(`msvcrt.locking`)로 직렬화한다. `wask` 콘솔 명령과 서비스가 동시에 돌 수 있기 때문이다.
4. 잠금을 얻은 뒤 vault 를 **다시 읽는다**. 다른 쪽이 이미 갱신했으면 그 값을 쓴다.
5. 갱신에 성공하면 읽었던 `v` 와 같을 때만 `v+1` 로 교체한다(CAS).
6. `invalid_grant` 는 `ReauthRequired` 로 보내고 자동으로 되풀이하지 않는다.
7. 응답에 새 refresh token 이 없을 때 이전 것을 유지할지는 제공자 문서를 따른다.

### 10.3 로그아웃과 폐기

실험 경로의 `연결 해제` 는 제공자의 폐기 엔드포인트가 있으면 호출하고, vault 레코드와 잠금 파일을 지운다. 원격 폐기가 실패하면 로컬은 지우고 실패를 화면에 보인다(UD 8절). 실험 경로를 끄면(동의 철회) 그 Route 의 레코드도 지운다.

### 10.4 마스킹과 진단 로그

- 진단 로그의 기본 필드는 질의 ID, Route ID, 지연, 오류 분류뿐이다. 토큰, 프롬프트, 콜백의 쿼리 문자열, 도구 인자는 남기지 않는다(UD 10절).
- HTTP 요청·응답의 헤더와 본문을 로그에 쓰지 않는다. 예외 메시지는 분류 코드로 바꾼 뒤 기록한다.
- 2차 방어선으로 패턴 마스킹(`Bearer `, `sk-`, `eyJ`, `refresh_token`, `access_token`, 코드와 `state` 쿼리 값)을 로그 기록기에 건다(docs/22 I3).
- 시험: 가짜 토큰으로 전 구간을 돌린 뒤 사용자 데이터 폴더 전체에서 그 문자열을 찾아 vault 파일 밖에는 없음을 확인한다(14절 T11).

## 11. 불변 규칙 개정표

docs/22 2.1 의 I1~I8 은 **기본 경로에 전부 그대로 적용**된다. 실험 경로에서 달라지는 것만 아래에 적는다.

| # | docs/22 의 규칙 | 기본 경로 | 실험 경로 |
|---|---|---|---|
| I1 | 벤더 CLI 의 자격 증명 파일과 OS 키체인을 열지 않는다 | 유지 | **`claude.oauth` 에서 푼다**(사용자 결정 10, C18b="한다"). Claude Code 의 자격 증명 파일·키체인을 **읽는다**(Hermes 방식 `[인용 LG D2-d]`). 읽은 자격 증명의 갱신 결과를 그 앱의 저장소에 다시 쓸지는 `[설계 판단]` 으로 구현 때 정한다(아래 불릿). `openai.siwc` 에서는 유지한다(그 Route 는 자기 로그인만 쓴다). 읽기에는 아래 설계 제약을 건다 |
| I2 | 토큰, 키, 기기 코드, 이메일, 조직 ID 를 설정·DB·캐시·이력·감사 로그에 저장하지 않는다 | 유지 | **변경.** 사용자가 이 앱에서 직접 로그인해 받은 토큰(`openai.siwc`, 공식 등록 경로의 Claude 토큰)을 **우리 vault 한 곳**(10절)에만 저장한다. 설정·DB·캐시·이력·감사 로그·SSE 에 싣지 않는 것은 유지. **다른 앱에서 읽은 자격 증명 원문**(C18b)은 로그·화면·설정·DB·캐시·이력에 남기지 않는다(확정 제약). 이 원문을 vault 에 복사해 둘지, 추론 동안 메모리에서만 쓰고 버릴지는 아래 '원문의 보관 위치' `[설계 판단]` 으로 구현 때 정한다 |
| I3 | 서브프로세스 출력 원문을 로그와 오류 메시지에 남기지 않는다 | 유지 | 유지 + HTTP 헤더·본문도 같다(10.4) |
| I4 | 구독 사용은 벤더 CLI 서브프로세스 경유만 한다 | 유지 | **변경.** 동의를 받은 실험 Route 에 한해 매니페스트에 묶인 추론 주소로 직접 호출한다(E3) |
| I5 | CLI 바이너리를 수정·재패키징하지 않는다 | 유지 | 유지(실험 경로는 CLI 를 쓰지 않는다) |
| I6 | 자식 환경은 허용 목록. 다른 인증 변수를 제거한다 | 유지. **지금 구현돼 있지 않다**(7절, P5 에서 구현) | 토큰을 환경 변수나 명령줄 인자로 넘기지 않는다 |
| I7 | 기기 코드와 주소는 메모리에만 두고 끝나면 폐기한다 | 웹 로그인은 인증 주소만 메모리에 두고 끝나면 폐기한다(출력은 보관하지 않는다). 터미널 로그인(`agy`)은 우리가 코드를 보지 않아 대상이 없다(5절) | `state`, verifier, 승인 코드에 같은 규칙을 적용한다 |
| I8 | 한 대시보드는 한 사용자의 본인 계정만. 127.0.0.1 밖으로 내지 않는다 | 유지 | 유지 + Route 당 계정 하나(E6) |

I2·I4 의 변경은 실험 경로 도입(사용자 결정 4)에서 나오는 필연이고, `openai.siwc` 는 공식 문서가 앱의 토큰 보관을 전제한다 `[인용 LG D1-g]`. 이 표(I2·I4)는 36의 C16 으로 승인됐다(Q4, 권고대로).

I1 을 `claude.oauth` 에서 푸는 것은 사용자 결정 10(C18b)이다. 사용자가 **"네"로 확정한 설계 제약은 둘뿐이다** — 사용자 결정을 번복하는 것이 아니라 그 결정을 안전하게 구현하는 조건이다. (가) 다른 앱 자격 증명 읽기는 동의 뒤에만·원문 비보존, (나) 첫 사용 위험 고지(12절). 아래 첫 두 불릿이 (가)이고, 그 아래는 사용자가 확정하지 않은 `[설계 판단]` 이라 확정 제약에 섞지 않는다.

- **(확정) 읽기 전 동의.** 최종 사용자의 PC 에서 그 사용자가 시작하지 않은 다른 앱(Claude Code)의 자격 증명 접근이 동의 없이 일어나지 않는다. 동의 전에는 읽지 않는다.
- **(확정) 원문 비보존.** 읽은 자격 증명 원문을 로그·화면·설정·DB·캐시·이력에 남기지 않는다.
- **읽는 항목 화면 표시 `[설계 판단]`.** 어느 앱의 어떤 항목(자격 증명 파일 경로, 키체인 항목 이름)을 읽는지 동의 화면에 보인다.
- **읽는 범위 최소화 `[설계 판단]`.** 추론에 필요한 토큰만 읽고 다른 계정·다른 항목은 읽지 않는다.
- **원문의 보관 위치 `[설계 판단]`.** '원문 비보존'과 맞물리는 문제다. 읽은 원문을 vault 한 곳(10절)에 복사해 둘지, 추론 동안 메모리에서만 쓰고 버릴지는 구현 때 정한다(기본 방향은 메모리에서만 쓰고 버리는 것).
- **동의 철회 시 삭제 `[설계 판단]`.** 동의를 철회하면 이 Route 의 vault 레코드를 지운다.
- **갱신 결과 쓰기 `[설계 판단]`.** Hermes 가 하는 "읽은 자격 증명의 갱신 결과를 그 앱의 저장소에 다시 쓰는" 동작을 할지는 구현 때 정하고, 하면 같은 동의 범위 안에서만 한다.

## 12. 위험 고지와 동의 흐름

Route 마다 기본값이 다르므로(2절) 흐름도 둘이다.

**`openai.siwc`(기본 꺼짐).**
1. 제공자 화면 아래에 `실험 경로` 구역을 접힌 상태로 둔다. 기본 경로의 카드와 섞지 않는다(E5).
2. `켜기` 를 누르면 대화상자가 뜬다. 내용은 (가) 이 경로가 하는 일(이 앱이 토큰을 받아 이 PC 에 보관하고 제공자 API 를 직접 호출), (나) 그 제공자의 약관 사실 요약과 원문 링크, (다) 계정 위험, (라) 공식 CLI 경로가 따로 있고 이 경로가 그것을 대체하지 않는다는 점, (마) 끄는 방법과 끄면 지워지는 것이다. 문안 초안은 36d 7.3절이다.
3. 확인란을 체크해야 `실험 경로 켜기` 버튼이 활성화된다. 서버도 동의 기록(`ack.experimental.<route> = {version, at}`)이 없으면 Gate 에서 거부한다.
4. 켠 뒤 `연결` 을 누르면 시스템 브라우저에서 로그인한다(9.2).

**`claude.oauth`(고를 수 있는 선택지, 결정 10 C32 i).** 이 Route 는 배포물에 포함돼 있으므로 "켜기 전 동의"가 아니라 **쓰는 동작마다** 동의·고지를 둔다. 사용자가 확정한 설계 제약(결정 10, 답 "네")은 둘이다: 다른 앱의 자격 증명 읽기는 최종 사용자의 명시 동의 뒤에만 하고 읽은 원문을 남기지 않는다, 첫 사용 때 위험을 고지한다. 아래 흐름에서 이 둘을 넘는 세부는 `[설계 판단]` 이다.
1. **선택·로그인 전 위험 고지 확인.** 이 Route 를 고르거나 로그인하기 전에 대화상자로 안내하고 확인란을 체크한 뒤 `확인`(`POST /api/providers/claude.oauth/ack`)을 받는다. 확인이 없으면 선택·로그인·추론이 `notice_required` 로 막히고, 문안 버전이 바뀌면 다시 받는다(36e 3.7, A-08). 설계 문안(코드의 문안은 `wask/connect/notices.py` 의 버전 `36e-risk-1`): 이 경로는 공식 CLI 를 거치지 않고 Claude 계정 토큰으로 직접 호출하며, 약관 금지 문구와 집행 이력이 있어 **당신의 구독 계정에 계정 조치(정지 등) 가능성**이 있다. 공식 CLI 경로(`claude.cli`)가 따로 있다. 36d 7.3 이 "반드시 넣는다"고 한 약관 금지 문구 요약과 원문 링크는 지금 문안에 없다(36e A-45).
2. **자격 증명 읽기 동의.** 다른 앱(Claude Code)의 자격 증명 파일·키체인을 읽기 **전에** 동의를 받고, 동의 전에는 읽지 않는다. 읽은 원문은 로그·화면·설정·DB·캐시·이력에 남기지 않는다(11절 I2). 어느 앱의 어떤 항목(파일 경로, 키체인 항목 이름)을 읽는지 동의 화면에 보인다 `[설계 판단]`. 동의 기록(`ack.research.read_creds = {version, at}`)이 없으면 읽기를 건너뛰고 자기 로그인 흐름으로 안내한다 `[설계 판단]`.
3. 공식 등록 경로로 전환할 수 있으면(등록 정보 확보) 설정에서 바꾼다. 전환은 화면에 표시한다.

**공통.**
- 모델 선택 화면에서 `claude.oauth` 는 `실험` 배지가 붙고, 위험 고지 확인 뒤 활성 경로로 고를 수 있다(36e A-08). `openai.siwc` 는 기본 제공자로 지정할 수 없다 `[설계 판단]`.
- 문안 버전이 바뀌면 다음 실행 전에 다시 동의·고지를 보인다. 동의를 철회하면 Route 를 끄고 vault 레코드를 지운다 `[설계 판단]`.
- 끄는 방식은 설정 기본값을 끔으로 둔 새 버전 배포로 확정됐고(C32 ii) 고지 문구의 범위(C32 iii)는 열려 있다.

쓰기 API(설정 저장, 터미널 열기, 실험 경로 켜기, 연결·해제)는 docs/22 5.2 의 W1~W7 을 적용한 뒤에만 연다(36의 C11, 2026-12-06 권고대로 확정). W1~W7 과 `PUT /api/settings`, 설정 저장소, 감사 로그는 구현돼 있다(P5 5a, docs/12 2.5). 터미널 열기·선택·로그인·로그아웃·고지 확인 경로는 `API_EXTENSIONS` 의 연결 계층 모듈(`wask/connect/api.py`)이 같은 W1~W7 판정 뒤에 처리한다(36e 6.1). W1~W7 은 정상적인 로그인 버튼 사용을 막지 않는다(단 W7 의 `login/start` 제공자당 분당 3회 속도 제한 `[추정]` 은 적용된다). 대시보드는 `GET /api/csrf` 의 토큰(`X-Wowf-Token`)과 같은 출처 `Origin` 으로 쓰기 요청을 보내 통과하고, 거부되는 것은 주로 외부 출처의 요청이다. W7 의 기기 코드 읽기 항목은 터미널 로그인 설계에서는 대상이 없다.

## 13. Claude 실험 경로: 설계와 근거

사용자의 말(2026-12-05, 그대로): **"연구용 Claude OAuth 어댑터를 둡니다. aside, hermes, open code, pi 사례와 같은 구현을 합니다"**, **"OAuth 방식은 연구·통합 기능 방향으로 로컬 실험 기능 구현에 가깝고 opencode, hermes, pi 와 같은 결의 구현입니다. 실험 기능은 기본 경로를 대체하지 않는다."** 2026-12-06 의 컨펌으로 방향이 확정됐다(결정 10): **연결 방식은 사례와 같은 방식(C18a=나)**, **다른 앱의 자격 증명 읽기는 한다(C18b)**, **배포물에 넣고 기본 켬(C19·C32 i)**.

설계: **두 어댑터를 모두 구현해 전환 가능하게 둔다.** (가) 공식 등록 경로와 (나) 사례와 같은 방식. 공통 OAuth 엔진·vault·Messages 전송 계층은 한 벌이고 어댑터만 바꾼다(9.3). 활성 방식은 (나)다. 등록 정보가 확보되면 설정으로 (가)로 전환한다. 사용자의 말 "기능구현은 둘다 해둘만 합니다 정책이 계속 바뀌고 있습니다"가 두 어댑터를 모두 두는 근거다.

**구현 세부(식별자, 헤더 값 목록, 접두 문구, scope, 서버 검사 대응 요령)는 이 문서·저장소·로그에 적지 않는다.** 구현 때 작성하고, LG 보고서의 값은 저장소에 넣지 않는다.

사례별 방식(값 없이 종류만) `[인용 LG 4]`:

| | Pi | Hermes Agent | OpenCode | Aside |
|---|---|---|---|---|
| 라이선스 | MIT | MIT | MIT | 비공개 상용 |
| 클라이언트 식별자 | Claude Code 의 것을 재사용 | 같은 것을 재사용 | 직접 OAuth 를 제거했다(2026-03) | `[미검증]` |
| 로그인을 받는 방식 | 로컬 콜백 또는 코드 붙여넣기 | 코드 붙여넣기 | Claude Code 의 로그인을 그대로 쓴다(Agent SDK 경유, 토큰을 보지 않는다) | 팝업 |
| 공식 클라이언트로 자처 | 한다 | 한다 | 하지 않는다 | `[미검증]` |
| 토큰 보관 | 자체 파일 | 자체 파일. Claude Code 의 자격 증명도 빌려 쓴다 | 보관하지 않는다 | `[미검증]` |
| 그 밖 | 서버 검사 대응(세부는 승인 후 구현 때) | 문서의 과금 설명이 시기에 따라 다르다 | 여러 설정 폴더를 돌며 한도에 걸리면 다른 계정으로 바꾼다(와스크는 하지 않는다, E6) | 문서에 경고 문구가 없다 |

두 어댑터(결정 10 으로 (나)가 활성):

| | 가. 공식 등록 클라이언트 경로 | 나. 식별자 재사용 경로(활성) |
|---|---|---|
| 내용 | Anthropic 의 승인과 등록 정보가 있을 때 쓴다. 그 전에는 모의 서버 시험까지 | 사례와 같은 방식으로 등록 없이 연결한다. 결정 10 으로 지금 활성 |
| 결정 10 과의 관계 | 어댑터를 함께 두고 등록 정보 확보 시 전환한다 | 사용자가 고른 활성 방식(C18a=나) |
| 약관 사실 | SDK overview 의 "Unless previously approved" 가 승인의 여지를 말하나 절차 주소 없이 sales 문의로 안내한다. 공개 등록·파트너 페이지는 못 찾았다 `[인용 LG F3, 미검증]` | legal 페이지의 금지 문구(로그인 제공, 플랜 자격으로 중계, 자격 증명·세션 토큰의 수집·저장·중계)와 정면으로 맞닿는다 `[인용 1.2]` |
| 집행 이력 | 해당 없음 | 2026-01-09 사례 프로젝트의 토큰이 400 오류. 1월 Anthropic 엔지니어의 "spoofing the Claude Code harness" 차단 발언. 2월 legal 페이지 문구 추가. 3월 19일 OpenCode 가 "anthropic legal requests" 로 OAuth 플러그인을 제거(v1.3.0). 11월 10일 서버 쪽 검사로 사례 프로젝트의 요청이 거부됨 `[인용 LG A2, F2]` |
| 사례의 현재 상태 | OpenCode 는 직접 OAuth 없이 CLI 로그인 경로를 쓴다(2026-03 이후. 와스크의 기본 경로와 같은 결) | Pi: 코드는 유지하나 사용자 문서의 지원 구독 표에 Claude 가 없다. Hermes: 유지. Aside: 연결 문서 유지, 구현 방식 `[미검증]` |
| 사용자 위험 | 승인 전에는 실사용이 안 된다 | 계정 조치(Anthropic 은 사전 통지 없이 집행할 수 있다고 적는다). 서버 검사로 예고 없이 멈춤. 사례 저장소 문서에는 사용자 책임 경고가 확인되지 않았다 `[인용 LG F4]` |
| 프로젝트 위험 | 문의에 답이 없거나 거절될 수 있다 `[추정]` | 공개 배포물에 넣으면 프로젝트가 금지 문구의 "third-party developers" 자리에 선다 `[추정, 법적 판단 아님]`. OpenCode 와 같은 요청을 받을 수 있다 `[추정]` |
| 유지 비용 | 낮다 | 높다(서버 쪽 변경에 계속 맞춰야 한다) `[인용: 사례 프로젝트의 대응 이력]` |
| 하네스 규칙 | 영향 없음 | 공식 클라이언트로 자처하는 방식은 시스템 프롬프트의 앞부분을 건드리므로 36a 9절의 "접두에 끼워 넣지 않는다"에 예외가 생긴다 |

결정이 딛고 선 사실:

- 활성 방식(나)은 인용한 금지 문구의 대상 그대로이고 집행 이력이 있다(위 표). 배포·기본 켬(C19·C32 i)이라 위험은 사용자의 구독 계정과 프로젝트뿐 아니라 설치한 **최종 사용자의 구독 계정**에도 있다(7.1 R3). 사용자는 "정책이 계속 바뀌고 있습니다"를 들어 두 어댑터를 모두 두기로 했고, "정책에 이슈가 생기면 그때 꺼둡니다"가 운영 요건이다(끄는 방식은 설정 기본값을 끔으로 둔 새 버전 배포, C32 ii). 이 빌드의 활성 기본은 `claude.cli` 이고 `claude.oauth` 는 어댑터가 없어 `adapter_missing` 으로 선택할 수 없다(36e 12절).
- Claude 구독으로 답을 받는 길은 기본 경로 `claude.cli` 가 이미 제공한다. 두 경로는 함께 있고 이 경로가 기본 경로를 대체하지 않는다(결정 4).

**(b) 다른 앱의 자격 증명 읽기와 설계 제약이 만나는 지점(한 문단).** 사용자는 (b)를 "한다"로 정했고, 같은 날 두 설계 제약을 "네"로 확정했다(결정 10). 그래서 (b)는 "와스크가 임의로 다른 앱의 자격 증명을 읽는다"가 아니라 "**동의를 거친 최종 사용자**의 PC 에서, 그 사용자가 동의한 뒤에만 읽고 원문을 남기지 않는 방식으로 읽는다"는 뜻이다(11절, 12절). 기본 켬이어도 이 동의가 없으면 읽기는 일어나지 않는다. 동의 화면에 어느 앱의 어떤 항목을 읽는지 보이는 것과 추론에 필요한 토큰만 읽는 것은 사용자가 확정한 범위 밖의 `[설계 판단]` 이다. 확정된 두 제약은 사용자 결정을 번복하는 것이 아니라 그 결정을 그 사용자의 PC 에서 안전하게 구현하는 조건이다.

끄는 방식(ii)은 설정 기본값을 끔으로 둔 새 버전 배포로 확정됐다(Q5). 남은 항목(C32): 최종 사용자 위험 고지 문구의 범위(iii). 공식 등록 경로(가)로 전환하려면 Anthropic 문의가 필요하다 — 창구는 `https://www.anthropic.com/contact-sales` `[인용 LG A4]`, 문의는 사용자가 보낸다(필자 권고, 사용자 확정 아님). 시점은 추후다(36의 C25, 사용자 문장: 추후 진행).

## 14. 시험

UD 11절의 T01~T12 를 Python(`unittest`)으로 옮긴다. `go test -race` 에 해당하는 것은 T04 의 스레드·프로세스 동시성 시험이다.

| ID | UD 의 검증 | 이 계획에서 | 단계 |
|---|---|---|---|
| T01 | PKCE mock E2E | 모의 인증 서버와 모의 SSE 서버로 콜백 → 교환 → vault → 스트림. `claude.oauth` 의 Messages 쪽은 36e B3a(구현 보류, `adapter_missing`)가 있어야 하고, 이 빌드의 모의 Messages 서버(`testdata/mock_messages.py`)는 B3b 의 전송·도구 루프만 시험한다. `openai.siwc` 의 Responses 쪽은 P6 | 36e B3a(보류), P6 |
| T02 | state 불일치와 replay | 모두 거부하고 vault 에 쓰지 않는다 | 36e B3a(보류), P6 |
| T03 | device polling | 만들지 않는다(기기 코드 흐름을 쓰는 Route 가 없다). 필요해지면 UD 7.2 대로 | - |
| T04 | refresh 동시성 | 스레드 여러 개와 프로세스 둘이 동시에 갱신해도 회전이 한 번 | 36e B3a(보류), P6 |
| T05 | route 격리 | 토큰이 `Bind` 밖 출처로 나가지 않는다(리다이렉트 포함) | 36e B3a(보류), P6 |
| T06 | release policy | wheel 파일 목록이 C19 의 결정과 같다(두 어댑터 포함). 새 설치에서 `openai.siwc` 는 꺼짐, `claude.oauth` 는 목록에 있고 고를 수 있되(결정 10 C32 i) 활성 경로의 기본은 `claude.cli` 이며 자격 증명 읽기는 동의 전 일어나지 않는다 | P3, P6 |
| T07 | research harness | 가상 issuer·token·Messages 서버로 두 어댑터의 독립 E2E. 자격 증명 읽기는 동의 기록이 있을 때만 일어나고 원문이 vault 밖에 없음을 확인. Claude 어댑터는 36e B3a(구현 보류), 전송은 B3b(구현됨), 자격 증명 읽기는 B7(없음) | 36e B3a·B7 |
| T08 | CLI fixture 와 실제 smoke | 가짜 CLI 로 정상·오류·취소·자식 프로세스 정리. 실제 smoke 는 승인 뒤 | P5 |
| T09 | stream | UTF-8 분할, 여러 줄 `data`, 중복 종료, 끊김 | P6 |
| T10 | billing | 자동 폴백과 계정 전환이 없다 | P5, P6 |
| T11 | 보안 | 로그·설정·감사·SSE·이력에 비밀이 없다 | P5, P6 |
| T12 | 실제 승인된 OAuth | `openai.siwc` 만. 사용자 본인 계정으로, 사용자 승인 뒤, 사용 권한·추론·폐기·재로그인 확인 | P6 |

모의 서버 시험의 통과는 제공자의 승인을 뜻하지 않는다(UD 11절).

## 15. 화면과 API (docs/22 3~4절 대비)

docs/22 의 제공자 화면, 등급별 모델 지정, 설정 스키마, API 표, 감사 로그는 뼈대를 유지한다. 달라지는 것:

| docs/22 | 이 설계 |
|---|---|
| 카드: Claude, Codex, Grok | 카드 넷: Claude · 구독 로그인(OAuth), Claude · 로컬 CLI, Gemini · Antigravity, OpenAI · Codex(36e 5.3). 접힌 `실험 경로` 구역은 `openai.siwc` 만 둔다(P6) |
| `POST …/login/start` 가 기기 코드를 중계하고 `GET …/login/{id}` 가 코드와 주소를 돌려준다 | CLI 경로의 `POST /api/providers/{id}/login` 은 `claude.cli`·`codex.cli` 가 202 `{kind:"browser", login_id, receive:"loopback", expires_at, url}`(주소는 형식 검증을 통과한 https 뿐, 코드는 돌려주지 않는다)이고 `gemini.agy` 는 터미널 창을 열고 202 `{kind:"terminal", command}` 만 돌려준다. `claude.oauth` 의 같은 경로는 시스템 브라우저를 열고 `{kind:"browser", login_id, receive}` 를 돌려준다. API 의 정본은 36e 6.1 |
| 상태 필드 `auth.mode`, `auth.state` | 같음. 값에 `unknown`(확인 안 됨, `agy`)과 `policy_blocked` 추가. Route 단위로 돌려준다 |
| `data/ask/settings.json` | `%LOCALAPPDATA%\wask\ask\settings.json`(36c 5.2절). `ack` 에 `experimental.<route>`(켜기 동의)와 `research.read_creds`(자격 증명 읽기 동의, 12절) 추가, `routes.disabled` 추가 |
| 쓰기 보안 W1~W7 | 그대로. `/api/persona` 쓰기에도 같은 조건이 적용돼 있다(P5 5a) |
| 모델 목록은 저장소의 정적 표 | 같음. Route 별 기본 모델과 단가를 같은 표에 둔다 |
