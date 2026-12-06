# 22. 구독 로그인 연동, 모델 선택 UI (조사·설계, 미구현. Rust 이행·Tauri 설계는 보류, 배포·FE 형태는 [33](33-distribution-and-fe-shell.md))

> **안내(2026-12-05)**: 로그인 경로(공식 CLI 기본 경로와 OAuth 실험 경로), 제공자 범위(Gemini 포함), 불변 규칙 I1~I8 의 적용 범위, 단계 계획은 [36-public-beta-plan](36-public-beta-plan.md)이 대체한다. 이 문서에서 바뀌는 문장의 목록은 36의 8.1절에 있다.

## 문서 정보
- 작성: 2026-12-03. 상태: **설계안**. 코드 변경 없음.
- 사용자 요구 원문: "aside 혹은 여러 앱들에서 llm model 구독을 로그인 방식으로 적용하는 내용에 대해서 조사해서 그 내용대로 우리 백엔드-대시보드에서 로그인 메뉴를 제공하여 각 구독 모델로 백엔드 에이전트가 연동되도록 하려면 실행해야 하는 설계와 구현을 조사 해줘. 현재 구현은 POC MVP 용이었으며 rust 로 바이너리 변경 및 프론트엔드에서 구독 모델 선택 할 수 있도록 변경하는 건의 조사 및 문서화".
- 근거 자료(이 문서는 결론과 설계만 쓰고, 조사 원문은 다시 쓰지 않는다):
  - 구독 로그인, 약관, 이 PC 상태: [results/subscription/login-research.md](results/subscription/login-research.md) (이하 LR)
  - Rust 전환 타당성, 스택, 단계: [results/subscription/rust-research.md](results/subscription/rust-research.md) (이하 RR)
  - 제공자 추상화와 평가 기준: [21-providers](21-providers.md) (이하 docs/21), 성능 실측 [20-performance](20-performance.md)
  - 계약: `docs/11` 9.5~9.7(외부 전송 고지), 22(빠른 답 폐지), 25(salvage), `docs/12`(대시보드 API)
- 표기: `[관찰]` 이 PC에서 확인, `[인용]` 외부 문서 또는 근거 문서에서 가져옴, `[미검증]` 확인하지 못함, `[추정]` 근거를 붙인 계산, `[결정]` 사용자 결정 필요(8절).
- 약관 판정은 모두 **필자 해석이며 법률 자문이 아니다**.
- **개정 2026-12-03(2차)**: 사용자 방향 반영. (1) 프런트를 바이너리 UI로 바꿀 가능성(2차 시점에는 Rust+Tauri가 "열어 두는" 선택이었고 3차에서 확정)과 **로컬 HTTP 불필요**, (2) macOS는 추후 개발·리팩터링하되 지금부터 호환을 염두에 둔다, (3) Claude Agent SDK 사용 가능 여부 판정. 새 절은 2.5, 5.5이고 결정은 S12~S14다. 기존 W1~W7은 "HTTP 바인딩을 만들 때만" 적용으로 범위를 좁혔다(5.2).
- **개정 2026-12-03(3차)**: **FE 셸을 Tauri v2로 확정**(S12, 사용자 결정). 근거 [results/subscription/fe-research.md](results/subscription/fe-research.md)(이하 FR): Tauri와 bare wry 두 probe 모두 기존 `app.js`·CSS를 **0줄 수정**으로 로컬 포트 없이 렌더했다. 5.5의 전송 계층 줄을 "사용자 지정 스킴이 모든 경로를 서빙, `EventSource`는 주입 심"으로 바꿨고, IPC 경계는 Tauri capability로 선언한다. P10과 위험표, S12를 맞춰 고쳤다.

- **개정 2026-12-05(4차)**: 사용자가 배포와 FE 형태를 정했다(근거와 보류 조건은 [33-distribution-and-fe-shell](33-distribution-and-fe-shell.md)). (1) 배포는 **uv**, 서비스는 **Python 유지**, (2) FE는 **`--app` 창**(같은 날 후속 개정으로 **pywebview 네이티브 창 + 트레이**로 바뀌었고 `--app`은 폴백이다, 33 D3·D7), (3) **Rust 전환과 Tauri 셸은 차후로 보류**. 영향: S4와 S12를 보류로 바꾸고, P6, P8, P10과 5.4, 5.5에 보류를 표시했으며, **W1~W7(5.2)은 릴리스 HTTP에도 적용**된다. 5.4와 5.5의 Rust·Tauri 내용은 재검토 시점을 위해 그대로 보존한다. 구독 로그인(2~4절)은 이 결정과 무관하게 진행한다(33 D5).

## 0. 요약

1. **권고 구조**: 벤더 CLI를 무수정 서브프로세스로 실행하고 로그인은 벤더 CLI가 한다. 우리 코드는 토큰·키·크리덴셜 파일을 읽지도, 저장하지도, 로그에 남기지도 않는다. 대시보드는 상태 표시, 로그인 시작·취소, 설정 저장만 한다.
2. **해도 되는 것**: 벤더 상태 명령의 허용 필드 표시, 기기 코드와 URL 중계(Codex, Grok), 본인 PC에서 본인 계정으로 벤더 CLI 호출. **하면 안 되는 것**: 우리가 OAuth를 수행해 토큰을 받는 것(Anthropic, Google 명시 금지), 토큰 파일을 읽어 직접 API를 호출하는 것, 계정 공유·대리 판매, 대시보드 외부 노출 `[인용 LR 3절]`.
3. **제품 방침 `[결정 S1, 사용자 2026-12-03]`**: 와스크는 사용자 PC에서만 구동하는 개인용 로컬 앱이다. 서버로 타인에게 제공하지 않고, API 키 없이 구독 로그인만 쓴다. 한 계정을 한 사람이 자기 PC에서 쓰므로 "ordinary, individual usage" 취지에는 가깝다. 그래도 게임 중 상시 대기하는 `claude -p`가 그 범위 안인지는 벤더 기준이 없어 `[미검증]`이다. 대응은 한도·만료 감시와 공유·대리 금지(I8)다.
4. **UI**: 대시보드에 "제공자" 보기를 추가한다. 제공자 카드(상태 배지, 로그인, 연결 확인), 등급별 모델 지정(깊은 답, salvage, verify), 외부 전송 고지와 프로필 전송 경고를 둔다. `빠른 답`은 `docs/11` 22로 폐지돼 있으므로 지정 대상에서 뺀다 `[결정 S6]`.
5. **백엔드**: 상태를 바꾸는 API가 처음 생기므로 쓰기 API 보안 7조건(5.3절)을 먼저 구현한다. 설정은 `data/ask/settings.json` 한 파일, 쓰기 주체는 서비스 프로세스 하나다.
6. **Rust**: 로그인·모델 선택 API는 **언어 중립 JSON 계약을 먼저 고정하고 Python에서 구현**한 뒤, RR의 스트랭글러 4~5단계에서 Rust가 같은 계약을 만족시킨다. Rust 1단계(MCP 4종)는 이 기능과 독립이며 파일럿 go/no-go 지점이다. 후퇴안은 PyInstaller onedir다 `[인용 RR 5절]`. **(개정 2026-12-05: Rust 이행은 차후로 보류하고 릴리스는 Python 서비스다. 33 D4)**
7. **이행 순서**: P0 계약·스키마 → P1 ClaudeProvider 리팩터링 → P2 읽기 전용 상태 화면 → P3 쓰기 API 보안 → P4 Codex(유료 관문 포함) → P5 모델 선택 UI → P6 Rust 파일럿 → 이후 조건부(6절).
8. **사용자 결정**: S1~S14(8절). 핵심은 S1(제품 방침), S2(쓰기 API 도입), S3(제공자 범위), S4(Rust 파일럿 착수).
9. **Claude Agent SDK**: 구독 로그인과 함께 쓰지 않는다 `[결정 S14 제안]`. 공식 문구가 제3자 제품의 claude.ai 로그인 제공과 SDK 기반 에이전트를 함께 금지하고, 개인 로컬 사용은 명시적 허용도 금지도 없는 회색이다. 공식 SDK는 Python·TypeScript뿐이라 Rust 단일 바이너리와도 맞지 않는다. `claude -p` 서브프로세스를 유지하고 경계를 정규 이벤트에 둔다(2.5).
10. **바이너리 UI와 HTTP (보류, 개정 2026-12-05: 릴리스는 Python 서비스의 로컬 HTTP와 pywebview 창·트레이, 33 D2·D3·D7)**: 보류한 안은 릴리스에는 **로컬 HTTP 서버를 두지 않고** 셸은 **Tauri v2**로 한다 `[결정 S12, 사용자 2026-12-03]`. 전송은 프로세스 안의 사용자 지정 스킴이고(HTTP 형태의 경로를 그대로 서빙, `app.js` 수정 0줄 `[관찰 FR]`), 그래서 계약은 "작업 + JSON"으로 쓰고 HTTP 경로는 그 바인딩의 하나로 내린다. W1~W7은 HTTP 바인딩이 존재하는 동안(Python 단계, 개발용 mock)에만 적용한다(5.2, 5.5).
11. **macOS**: 추후 개발·리팩터링한다 `[결정 S13]`. 지금은 OS 의존 지점을 trait 뒤로 모으는 규칙만 지키고 mac 구현은 채우지 않는다(5.5).

## 1. 범위와 전제

- 현재 구현은 POC MVP다. 백엔드(`tools/wowf_ask`)는 Python, 대시보드는 `127.0.0.1` 의 로컬 포트 **읽기 전용 GET**, 모델 실행은 `claude -p` 하나, 설정은 `service.py` CLI 옵션이다 `[관찰]`. 제품화 목표는 사용자가 대시보드에서 제공자와 모델을 고르고 구독 로그인 상태를 확인하는 것, 백엔드를 Rust 단일 실행 파일로 옮기는 것이다.
- docs/21과의 경계는 아래와 같다. 겹치는 내용은 이 문서에서 다시 쓰지 않고 참조한다.

| 주제 | 소유 문서 | 이 문서가 다루는 것 |
| --- | --- | --- |
| `AgentProvider`, `Capabilities`, 정규 이벤트, 격리 처방, 수용 기준(6.2), 단가표, 외부 전송 고지 문안(5.4) | docs/21 | 참조만 한다. 평가 게이트와 고지는 UI와 설정에 연결한다(4.6, 3.4) |
| 로그인 방식, 상태 확인, 크리덴셜 불변 규칙, 약관 위험 | 이 문서 2절(근거 LR) | 제공자별 연동 표와 불변 규칙 |
| 제공자 카드, 모델 지정 UX | 이 문서 3절 | 화면, 문구, 접근성 |
| 설정 저장, 제공자 상태·로그인 API, 쓰기 보안 | 이 문서 4~5절 | API 표와 보안 조건 |
| Rust 이행 단계, 스택 | RR | 이 설계와의 연결, 계약 우선 순서(5절) |

- 범위 밖: 모바일 UI(데스크톱 1280px만 본다), 애드온 변경, 레거시 `cursor-agent`, 자체 OAuth(2.2 (b)), **macOS 구현(추후, 5.5의 추상화 규칙만 지금 적용)**.
- 전제: 이 PC 단일 사용자, 대시보드는 로컬 전용, 구독 계정은 사용자 본인 것. 프런트를 바이너리 UI(웹뷰 셸)로 옮겨도 이 전제는 같고, 옮긴 뒤에는 열린 포트 자체가 없다(5.5).

## 2. 구독 로그인 연동 설계

### 2.1 불변 규칙

| # | 규칙 | 이유 |
| --- | --- | --- |
| I1 | `~/.claude`, `~/.codex`, `~/.grok`의 크리덴셜 파일과 OS 키체인을 **열지 않는다**. 상태는 벤더 상태 명령으로만 얻는다 | 평문 JSON이고 같은 사용자 프로세스는 모두 읽을 수 있다 `[관찰 LR 4절]`. 읽는 순간 "자격 증명 수집" 금지 문구에 걸린다 `[인용 LR 3.1]` |
| I2 | 토큰, 키, 기기 코드, 이메일, 조직 ID를 `settings.json`, DB, 캐시, `history.jsonl`, 감사 로그에 **저장하지 않는다** | 유출 면적 최소화 |
| I3 | 서브프로세스 stdout·stderr 원문을 **로그와 오류 메시지에 남기지 않는다**. 파싱한 허용 필드만 남기고 원문은 즉시 버린다. 마스킹(`Bearer `, `sk-`, `xai-`, `eyJ`, `refresh_token`, `access_token`)은 2차 방어선일 뿐이다 | 상태 출력에 이메일과 조직이 섞인다 `[관찰]` |
| I4 | 구독 사용은 **벤더 CLI 서브프로세스 경유만** 한다. 우리 프로세스가 구독 토큰으로 벤더 API를 직접 호출하지 않는다 | 자체 OAuth·중계 금지 `[인용 LR 3.1]` |
| I5 | CLI 바이너리를 수정·재패키징하지 않는다 | Anthropic이 막지 않는 조건이 "변경되지 않은 Claude Code 바이너리"다 `[인용 LR 3.1]` |
| I6 | 자식 프로세스 환경은 **허용 목록**으로 만든다. 구독 모드에서는 `ANTHROPIC_API_KEY` 등 다른 인증 변수를 제거한다 | 환경에 키가 있으면 구독 대신 키가 우선돼 과금이 바뀐다 `[인용 LR 2.1]` |
| I7 | 기기 코드와 URL은 메모리에만 두고 로그인 종료 시 폐기한다. 로그, 이력, SSE에 싣지 않는다 | 코드는 단기 비밀이다 |
| I8 | 한 대시보드는 **한 사용자 본인 계정**만 쓴다. 127.0.0.1 밖으로 노출하지 않는다 | 계정 공유·중계 금지 `[인용 LR 3.2]` |

### 2.2 연동 패턴 매핑

| 패턴 | 우리 구조에서의 위치 | 판정 |
| --- | --- | --- |
| (a) 벤더 CLI 서브프로세스 + 벤더 로그인 | `CliProvider`(실행)와 `ProviderAuth`(상태·로그인)로 분리해 구현(4.1) | **채택**. 위험 낮음~중간, 구현 낮음 `[인용 LR 5.1]` |
| (b) 우리가 OAuth 수행, 토큰 보관 | 구현하지 않음 | **채택 불가**. Anthropic은 제3자의 Claude.ai 로그인 제공과 토큰 수집·중계를 명시 금지, Google은 제3자 도구의 Gemini CLI OAuth 접근을 위반으로 적고 계정 정지를 언급한다. OpenAI는 파트너 승인(클라이언트 ID 신청)이 필요한데 개인 로컬 앱이 대상인지 `[미검증]`. 토큰 저장소가 새 공격 대상이 되고 벤더 엔드포인트 변경에 깨진다 `[인용 LR 3.1, 5.1]` |
| (c) API 키 | **제품 경로에서 제외한다** `[결정 S1]`. 환경 변수에 키가 있으면 구독 모드 표시가 거짓이 되므로 **감지해 경고하고 실행 시 제거**하는 용도로만 다룬다. 키 입력란은 두지 않는다 `[결정 S8]` | 구독 전용 방침. 키 저장소와 마스킹 문제가 생기지 않는다 |
| (d) Claude Agent SDK(Python/TS) | 구독 모드에서는 **채택하지 않는다** `[결정 S14]`. 2.5 | 약관상 제3자 제품 불허, 개인 로컬은 회색. Rust와 맞지 않음 |

Aside를 근거로 삼지 않는다. Aside가 구독 연결을 어떤 방식으로 구현했는지 공개 문서로 확인되지 않았다 `[미검증 LR 1절]`. 확인된 사례는 벤더 CLI 래핑(OpenCode의 Claude Agent 제공자), 벤더 승인 프로그램(OpenAI Sign in with ChatGPT), 앱 자체 OAuth(Cline)이며 우리는 첫 번째만 따른다.

### 2.3 제공자별 연동 표

| | Claude Code | Codex CLI | Grok Build | Gemini CLI |
| --- | --- | --- | --- | --- |
| 로그인 명령 | `claude auth login` | `codex login`, 헤드리스 `codex login --device-auth`(베타, 계정 설정에서 활성화 필요) | `grok login`, `grok login --device-auth` | 브라우저 로그인. 개인용은 2026-06-18 Antigravity CLI로 대체 안내 |
| 상태 확인 | `claude auth status`(JSON) `[관찰]` | `codex login status`(한 줄, "Logged in using ChatGPT") `[관찰]` | 상태 명령 `[미검증]`, 이 PC 미설치 | 해당 없음(이 PC 로그인 안 됨 `[관찰]`) |
| 헤드리스 | `CLAUDE_CODE_OAUTH_TOKEN`(`setup-token`). **제품 경로로 쓰지 않는다**(토큰 취급) | 기기 코드 | 기기 코드 | 캐시 없으면 API 키 |
| 대시보드 로그인 중계 | **터미널 안내만**. 브라우저가 코드를 보여 주면 터미널에 붙여 넣는 흐름이면 stdin 중계가 필요해 상태 변경 범위를 넘는다. 로컬 콜백만으로 끝나는지 `[미검증]`, P4 전에 확인한 뒤 `login/start` 확대 여부를 정한다 `[결정 S5]` | 기기 코드와 URL 파싱 후 표시 | 기기 코드와 URL 파싱 후 표시(설치 뒤) | 제공하지 않음 |
| 읽어도 되는 필드(허용 목록) | `loggedIn`, `authMethod`, `apiProvider`, 로그인 만료 시각. 필드 이름은 구현 때 실제 출력 키로 확정 `[미검증]` | 한 줄에서 **로그인 방식**(ChatGPT/API 키)만. 방식 문구 형태는 구현 때 실제 출력으로 확정 `[미검증]` | `[미검증]` | 없음 |
| 버리는 필드 | 이메일, 조직 ID·이름, 구독 등급, 범위, 기타 전부 | 그 밖의 전부 | 그 밖의 전부 | |
| 약관 위험(필자 해석) | **중간(상시 대기)**. 무수정 바이너리+본인 로그인은 막지 않는다고 명시한다. 개인 PC에서 본인만 쓰는 구조는 서버 제공보다 낮지만, 게임 중 상시 대기하는 호출이 "ordinary, individual usage" 안인지는 기준이 없다 `[인용 LR 3.1, 미검증]` | **낮음~중간**. 자동화는 API 키 권장, ChatGPT 인증은 신뢰된 환경 한정 `[인용]`. 격리는 불완전(셸 미차단, docs/21 D3) | **중간**. 공식 CLI와 OpenCode 소개는 있으나 상시 자동화 허용은 `[미검증]` | **높음**. 제3자 도구 경유 접근을 위반으로 명시. **지원 제외** |
| 이 PC 상태 | 2.1.334, 구독 로그인 `[관찰]` | 0.172.0, ChatGPT 로그인 `[관찰]` | 미설치 `[관찰]` | 로그인 안 됨 `[관찰]` |
| 우리 위치 | 기본 제공자 | 실험 제공자(평가 통과 전) | 3단계(설치 승인 후) | 제외 |

환경 변수 우선순위 때문에 API 키 변수가 환경에 있으면 구독 모드 표시가 거짓이 된다. 상태 응답에 `env_key_present`(변수 **이름 존재 여부만**)를 넣고, 구독 모드로 지정한 제공자에 키 변수가 감지되면 카드에 경고하고 실행 시 제거한다(I6).

### 2.4 로그인 만료 감시

LR 4절에서 Claude 로그인 종료 시각이 약 9일 뒤로 관찰됐고, 문서는 "사용해도 연장되지 않는다"고 적는다 `[관찰, 인용]`. 상시 구동에서는 만료가 곧 중단이므로 상태에 `expires_at`을 넣고 카드에 `만료 N일 전`을 표시한다. 만료 3일 전부터 강조한다 `[추정: 임계값]`. 만료·401·한도 초과가 질의에서 감지되면 그 제공자의 서킷 브레이커를 열고(4.6) 상태를 `expired`로 낮춘다.

### 2.5 Claude Agent SDK 판정 (공식 페이지 재확인)

근거: `code.claude.com/docs/en/agent-sdk/overview`, `.../legal-and-compliance`, `.../authentication` `[인용, 접속 2026-12-03, 세 페이지 모두 개정일 표기 없음]`. 이 절의 판정은 필자 해석이다.

| 경로 | 판정 | 근거 |
| --- | --- | --- |
| 제3자가 만드는 제품에서 SDK + claude.ai 구독 로그인 | **불허** | SDK overview: "Unless previously approved, Anthropic does not allow third party developers to offer claude.ai login or rate limits for their products, including agents built on the Claude Agent SDK." legal: "Anthropic does not permit third-party developers to offer Claude.ai login into their own applications, or to route requests through Free, Pro, Max, or Ultra plan credentials on behalf of their users." |
| SDK + API 키, Bedrock, Vertex, Foundry | 허용 | legal: 제품 개발자는 Console API 키 또는 지원 클라우드 공급자를 쓰라고 안내 |
| 개인이 자기 구독으로 자기 PC에서 SDK 사용 | **회색** | 명시적 허용도 금지도 없다. 금지 문구의 대상은 "제3자에게 로그인 제공, 사용자 대신 플랜 자격으로 중계"다. 반면 한도 문구는 "ordinary, individual usage of Claude Code and the Agent SDK"를 전제한다 |
| `claude -p` 서브프로세스 + 구독 | 회색(위와 동일) | `-p` 전용 규칙은 없다. LR 3.1이 인용한 "무수정 바이너리에 본인 구독으로 로그인은 막지 않는다"는 문구는 이번에 재확인하지 못했다 `[미검증]` |
| SDK가 저장된 구독 로그인을 쓰는지 | 가능성 높음 `[미검증]` | SDK는 "Claude Code binary를 실행하는 라이브러리"이고 인증 우선순위 끝에 `/login` 구독 자격이 있으나, SDK가 이를 읽는다는 명시 문장은 찾지 못했다 |
| 공식 SDK 언어 | Python, TypeScript | Rust SDK 없음. 다른 언어는 `claude -p --output-format json` 서브프로세스를 안내한다 |

SDK와 `claude -p`는 같은 Claude Code 바이너리 위에 있고 정책 문구도 같다. 차이는 문구에 SDK가 이름으로 들어 있다는 점이다. 공개 배포하는 SDK 앱이 구독 로그인에 의존하면 금지 문구에 가장 정면으로 걸린다.

| | SDK | `claude -p` stream-json(현행) |
| --- | --- | --- |
| 약관 | "SDK 제품" 표지가 붙어 같은 회색이 더 눈에 띈다 | 같은 회색, "사용자의 CLI를 호출"하는 형태 |
| 이벤트 처리 | 타입 있는 메시지, 훅, 권한 콜백, 프로세스 내 MCP 도구 | 직접 파싱. `claude_runner.py`가 이미 있고 시험도 있다 `[관찰]` |
| Rust·Tauri 구조 | Node 또는 Python 런타임을 사이드카로 넣어야 한다. 단일 바이너리 목적(RR 0-2)과 충돌, mac에서 사이드카 서명 부담 `[추정]` | 추가 런타임 없음 |
| 버전 의존 | SDK와 CLI 버전을 둘 다 맞춘다 | CLI 하나 |
| 격리 | 콜백으로 세밀하게 제어 | 플래그와 허용 목록(docs/21 5.1) |

판정 `[결정 S14]`: 구독 모드는 `claude -p` 서브프로세스를 유지한다. 경계는 `AgentProvider`와 정규 이벤트(`CanonEvent`, docs/21, RR 3.3)에 두어, 필요해지면 SDK 어댑터를 사이드카로 **추가**할 수 있게 한다. SDK가 의미 있는 경우는 API 키 모드뿐이고 S1이 이를 제품 경로에서 뺐다. 확실한 허용 범위는 legal 페이지가 안내하는 대로 Anthropic에 문의하는 것밖에 없다.

## 3. 대시보드 로그인 메뉴와 모델 선택 UX

기준은 데스크톱 1280px, 라이트·다크 두 테마다. 기존 `app.js`(바닐라 JS), `css/wow.css` 색 토큰, 상단의 라이트/다크 아이콘 버튼과 `테마`(자동·호드·얼라이언스) 세그먼트를 그대로 쓰고 모바일 폭은 검토하지 않는다. 바이너리 UI로 옮겨도 화면 구성은 웹뷰에서 그대로 쓴다(5.5). 이 절의 "대시보드 서버", "GET" 같은 표현은 계약의 HTTP 바인딩 기준이다.

### 3.1 화면 구성

보기 주소 `/?view=providers`. 위쪽에 전역 고지 띠, 가운데에 제공자 카드, 아래에 등급별 모델 지정과 사용량이 놓인다.

| 영역 | 내용 |
| --- | --- |
| 고지 띠 | "질문과 맥락이 선택한 회사로 전송됩니다"와 [전송 내용] 펼침(3.4). 기본 제공자가 Claude가 아닐 때 항상 표시 |
| 제공자 카드 | 이름, 상태 배지(`로그인됨` `로그아웃` `만료` `미설치` `확인 불가`), 인증 방식(`구독` `API 키`), `만료 N일 전`, 평가 배지(`평가 통과 날짜` `실험`), 격리 배지(`격리 완전` `격리 불완전`), 버튼 `연결 확인` `로그인 시작`(지원 제공자만) 또는 터미널 안내와 `명령 복사` |
| 등급별 모델 지정 | 행: 깊은 답, salvage, verify. 열: 제공자 드롭다운, 모델 드롭다운. salvage 기본값은 `깊은 답과 같음`(docs/21 D5) |
| 사용량 | 이 백엔드가 쓴 오늘 질의 수, 토큰, 추정 USD(3.3) |
| 저장 줄 | `저장` 버튼, 설정 `rev`, 마지막 감사 항목 |

### 3.2 ASCII 목업 1: 제공자 화면

```
+--------------------------------------------------------------------------------------+
| WowAsk  [정리][이력][통계][콘솔][메모리][제공자]           테마[자동|호드|얼라][해] |
+--------------------------------------------------------------------------------------+
| (!) 질문, 이전 대화 4턴, 도구 조회 결과가 선택한 회사로 전송됩니다.  [전송 내용 v]   |
+--------------------------------------------------------------------------------------+
| +- Claude (기본) --------+ +- Codex (실험) ---------+ +- Grok -----------------+     |
| | [로그인됨]  구독        | | [로그아웃]             | | [미설치]               |     |
| | 만료 9일 전             | | 격리 불완전 / 평가 없음| | 설치 승인 후 지원      |     |
| | 평가 통과 12-03         | |                        | |                        |     |
| | API 키 변수: 없음       | | API 키 변수: 없음      | |                        |     |
| | [연결 확인]             | | [연결 확인][로그인 시작]| |                        |     |
| +-------------------------+ +------------------------+ +------------------------+     |
|                                                                                      |
| 등급별 모델                                                                          |
|  깊은 답   제공자 [Claude v]  모델 [ (목록) v ]                                      |
|  salvage   제공자 [깊은 답과 같음 v]  모델 [ (목록) v ]                              |
|  verify    제공자 [깊은 답과 같음 v]  모델 [ (목록) v ]                              |
|                                                                                      |
| 사용량(이 백엔드가 쓴 양, 추정)  오늘 질의 31 / 토큰 412k / 추정 $0.42              |
| [저장]  rev 12                                                                       |
+--------------------------------------------------------------------------------------+
```

### 3.3 ASCII 목업 2: 로그인 시작과 기기 코드

```
+- Codex 로그인 -----------------------------------------------------------+
| 1. 아래 주소를 브라우저에서 엽니다.                                      |
|    https://(벤더가 출력한 주소)                          [주소 복사]     |
| 2. 코드를 입력합니다.                                                    |
|    ABCD-1234                                             [코드 복사]     |
| 상태: 기다리는 중 (남은 시간 9:41)                                       |
| 로그인은 Codex CLI가 처리하며 대시보드는 코드와 주소만 보여 줍니다.      |
| 이 창을 닫으면 코드는 지워집니다.                       [취소]  [닫기]   |
+--------------------------------------------------------------------------+
```

문구 원칙: 코드 형태 `ABCD-1234`는 자리 표시 예시이며 실제 형식은 벤더 출력을 따른다 `[미검증]`.

비용·한도 표시 범위:

| 항목 | 표시 | 근거 |
| --- | --- | --- |
| 이 백엔드의 질의 수, 토큰 | 표시 | 우리 `CostLog`에서 집계 |
| 추정 USD | 표시, `추정` 명기. 구독 모드의 USD는 청구액이 아니다 | CLI의 `total_cost_usd`는 추정치 `[인용 LR 5.1]`, Codex는 토큰만(docs/21 4.8) |
| 구독 **잔여량·주간 한도 잔량** | **표시하지 않는다** | 일관된 공식 조회 수단이 없다 `[미검증 LR 6절]` |
| 한도 초과 이벤트 | 표시(마지막 발생 시각) | 질의 오류 분류에서 얻는다 |
| 일일 한도 설정 | USD 또는 토큰(`--daily-tokens`) | docs/21 4.8 |

### 3.4 외부 전송 고지와 프로필 전송 경고

- 제공자를 **바꿀 때** 고지 대화상자를 띄우고 체크박스 확인 후에만 `저장`을 활성화한다. 서버도 `ack`가 없으면 거부한다(4.3 `disclosure_required`).
- 고지 문안은 docs/21 5.4의 `docs/11` 9.8 초안을 쓴다(채택은 `[결정 S10]`, 현재 `docs/11`에는 9.7까지만 있다 `[관찰]`). 이 문서에서 문안을 새로 쓰지 않고, UI는 문안 id(`9.8-v1`)와 본문을 서버에서 받아 그대로 보여 준다.
- `전송 내용` 펼침에는 `docs/11` 9.5~9.7의 전송 범주를 읽기 전용으로 나열한다: 종족·진영·직업·레벨 등 메타, 질문, 이전 대화 4턴, **저장된 플레이어 상태(프로필)**, 게임 API 호출 결과(설정이 켜진 경우), 에이전트 메모 조회분. 프로필과 게임 API 결과가 켜져 있으면 해당 줄을 강조하고 "이 정보도 새로 선택한 회사로 갑니다"를 덧붙인다. 켜짐 상태는 서비스 설정에서 읽어 표시만 한다.
- 구독 모드는 "해당 계정의 사용 기록에 남을 수 있다"를 추가한다(docs/21 5.4).
- 한 질의는 한 회사로만 간다. salvage·verify를 다른 회사로 지정하면 그 회사에도 증거 요약이 간다고 같은 대화상자에 표시한다(docs/21 D5).

### 3.5 접근성(간단히)

- 모든 조작은 키보드로 가능하고 포커스 표시를 둔다. 카드는 `<section aria-labelledby>`, 드롭다운은 `<label>`과 연결한다.
- 상태 배지는 색 외에 **글자**를 함께 쓴다. 대비는 두 테마 모두 4.5:1 이상을 목표로 한다.
- 로그인 진행 상태 줄은 `aria-live="polite"`. 코드는 텍스트로 표시해 복사와 스크린 리더가 가능하게 한다.
- 대화상자는 `role="dialog"`, 열면 첫 요소로 포커스, `Esc`로 닫는다.

## 4. 백엔드 설계

### 4.1 구성 요소와 의존 방향

```
dashboard_server ──> SettingsStore ──> data/ask/settings.json (원자적 쓰기, 단일 작성자)
        │                │
        ├──> ProviderRegistry ──> ProviderInfo + CliProvider/ApiProvider (docs/21 AgentProvider)
        │                              └──> ProviderAuth (상태·로그인, 4.4)
        └──> LoginManager ──> ProviderAuth + 프로세스 수명(4.4)
service(agent_loop) ──> 질의 접수 시 SettingsStore 스냅샷 → registry.resolve(tier)
```

| 구성 요소 | 책임 | 비고 |
| --- | --- | --- |
| `ProviderRegistry` | 제공자 id → `ProviderInfo`(라벨, 종류, CLI 이름, `Capabilities`, 위험 등급) 등록, `resolve(tier, settings)` | docs/21 4.1 `providers/__init__.py`의 `get_provider`를 확장. 새 제공자 추가는 등록 한 줄과 어댑터 파일 하나 |
| `ProviderAuth` | `status() -> AuthStatus`, `login_argv()`, `parse_login_line(line)`, `terminal_hint` | 실행(`AgentProvider.run`)과 **분리**한다. 로그인은 질의 경로와 수명·보안 요구가 다르다(SRP) |
| `SettingsStore` | 검증, `rev` 증가, 원자적 쓰기(임시 파일 후 `os.replace`), 스냅샷 제공 | **쓰기 주체는 서비스 프로세스 하나**. 대시보드 서버는 같은 프로세스의 스레드다 `[관찰]` |
| `LoginManager` | 제공자별 한 번에 하나의 로그인 서브프로세스, 수명, 파싱, 폐기 | 4.4 |
| 감사 로그 | `data/ask/audit.jsonl` | 4.7 |

설정 우선순위: **CLI 옵션(`--provider` 등) > settings.json > 기본값(`claude`)**. CLI 옵션으로 고정된 항목은 UI에서 잠금 표시하고 PUT이 그 값을 바꾸면 거부한다(`locked_by_cli`). 질의는 접수 시점에 설정 스냅샷을 복사해 쓰므로, 처리 중 저장이 일어나도 한 질의가 두 제공자에 섞이지 않는다.

### 4.2 설정 스키마 `data/ask/settings.json` (v1)

```json
{
  "schema": 1,
  "rev": 12,
  "updated_at": 1796300000,
  "default_provider": "claude",
  "tiers": {
    "deep":    {"provider": "claude", "model": "<모델 id>"},
    "salvage": {"same_as_deep": true},
    "verify":  {"same_as_deep": true}
  },
  "fallback": {"enabled": false, "provider": null},
  "limits": {"daily_usd": 5.0, "daily_tokens": null},
  "ack": {"codex": {"version": "9.8-v1", "at": 1796300000}}
}
```

- **비밀을 담지 않는다**(I2). 키 변수 이름도 저장하지 않는다. 모델 id는 서버의 모델 표(4.3 `GET /api/models`)에 있는 값만 허용한다.
- `rev`는 저장마다 1 증가하는 낙관적 동시성 값이다. 알 수 없는 최상위 키는 읽고 쓸 때 보존한다(Rust 공존·롤백 시 필드 손실 방지).
- 파일 권한: Windows는 프로필 ACL 상속에 맡긴다. 비밀이 없으므로 추가 조치는 필요 없다 `[추정]`.
- 파일이 없거나 깨지면 기본값으로 기동하고, 깨진 파일은 `.bad`로 옮겨 둔다(덮어쓰기 금지).

### 4.3 API 표

> **전송 중립(개정 2026-12-03)**: 계약의 단위는 "작업(operation) + 요청·응답 JSON"이다. 아래 표의 메서드·경로는 **HTTP 바인딩**이고 표의 `토큰` 열과 `GET /api/csrf`는 그 바인딩에만 해당한다. 바이너리 UI에서는 같은 작업이 Tauri command·event 채널로 바인딩되며 토큰·CSRF·Host 검사가 필요 없다. `GET .../login/{login_id}`의 기기 코드 응답은 채널 이벤트로 창에만 전달한다(I7 유지). 작업 이름은 경로에서 기계적으로 만든다(예: `providers.list`, `settings.put`, `login.start`).

공통: JSON UTF-8, `Cache-Control: no-store`, CORS 헤더 없음, 응답에 `schema: 1`. 오류는 `{"error": "<code>", "message": "<한국어 한 줄>"}`. 응답 어디에도 CLI 원문, 이메일, 조직, 토큰, 키 값이 없다. 표의 "토큰"은 `X-Wowf-Token` 헤더 요구 여부다.

| 메서드 경로 | 토큰 | 요청 | 응답 / 오류 |
| --- | --- | --- | --- |
| `GET /api/csrf` | 아니오(대신 `Sec-Fetch-Site: same-origin` 필수) | 없음 | `{token}` 프로세스 기동 시 생성한 256비트 난수, 메모리에만 존재. 헤더가 없거나 `same-origin`이 아니면 403 |
| `GET /api/providers` | 아니오 | 없음 | `providers[]`: `id`, `label`, `kind`(`cli`/`api`), `installed`, `version`, `caps`(Capabilities 요약), `auth`{`mode`(`subscription`/`api_key`/`none`/`unknown`), `state`(`logged_in`/`logged_out`/`expired`/`unknown`/`not_installed`), `expires_at`, `checked_at`}, `env_key_present`, `eval`{`status`(`passed`/`experimental`/`failed`), `model`, `date`}, `risk`{`tos`, `isolation`}, `breaker`{`state`, `until`}, `login`{`supported`, `terminal_command`}. **서브프로세스를 띄우지 않고 캐시만 읽는다** |
| `GET /api/providers/{id}/status` | 아니오 | 없음 | 위 `auth`, `env_key_present`, `cli`{`installed`, `version`}. 캐시가 TTL(300초 `[추정]`)을 넘으면 백그라운드 갱신을 예약하고 현재 캐시를 반환. 알 수 없는 id는 404 |
| `POST /api/providers/{id}/check` | 예 | 없음(빈 JSON) | 상태 명령을 즉시 실행하고 갱신된 `auth` 반환. 제공자당 10초에 1회, 초과 시 429 |
| `GET /api/models` | 아니오 | 쿼리 `provider`(선택) | `models[]`: `provider`, `id`, `label`, `tiers`(허용 등급), `price`{`in`,`out`,`unit`,`source_date`} 또는 `null`, `usable`(단가 없고 토큰 집계도 불가면 false), `reason`. 출처는 저장소의 정적 모델 표(docs/21 `pricing.py` 계획)이며 CLI에서 목록을 질의하지 않는다 `[결정 S9 연계]` |
| `GET /api/settings` | 아니오 | 없음 | 4.2의 문서 + `locked`(CLI 옵션으로 고정된 키 목록) + `disclosure`{`version`, `text`} |
| `PUT /api/settings` | 예 | 4.2 문서 전체 + `rev` + `ack`(`{provider_id: version}`) | 200: 저장된 문서. 409 `rev_conflict`, 409 `disclosure_required`(`provider`, `version`), 409 `not_eligible`(평가 미통과 제공자를 기본으로 지정), 409 `locked_by_cli`, 422 `invalid`(알 수 없는 제공자·모델, 단가 없는 모델) |
| `POST /api/providers/{id}/login/start` | 예 | 없음 | 202 `{login_id, state:"starting", expires_at}`. 409 `login_in_progress`, 501 `use_terminal`(`terminal_command` 동봉, 중계 미지원 제공자), 409 `not_installed` |
| `GET /api/providers/{id}/login/{login_id}` | **예**(코드가 비밀이므로) | 없음 | `{state}`(`starting`/`awaiting_user`/`succeeded`/`failed`/`cancelled`/`timeout`), `awaiting_user`일 때만 `verification_url`, `user_code`, `expires_at`. `failed`는 `error_code`만(원문 없음). 종료 상태에서는 코드 필드를 비운다 |
| `POST /api/providers/{id}/login/{login_id}/cancel` | 예 | 없음 | 200. 프로세스 트리 종료 후 `cancelled` |
| `GET /api/audit?limit=` | 아니오 | `limit` ≤ 200 | 4.7 항목 배열 |

로그아웃 API는 **만들지 않는다**. 로그아웃은 벤더 CLI의 일이고(터미널 안내), 쓰기 표면을 줄인다.

### 4.4 로그인 시작: 서브프로세스 수명과 출력 파싱

| 단계 | 규칙 |
| --- | --- |
| 실행 | `ProviderAuth.login_argv()`의 argv 리스트(셸 미사용). 환경은 허용 목록(I6). `stdin`은 닫는다(`DEVNULL`). Windows는 새 프로세스 그룹과 Job Object에 넣어 트리 종료가 가능하게 한다 `[인용 RR 2절, docs/21 9]` |
| 동시성 | 제공자당 로그인 1개. 다른 제공자는 병렬 가능 |
| 읽기 | 전용 스레드가 stdout·stderr를 줄 단위로 읽는다. 버퍼 상한 8KB, ANSI 제어 문자 제거 |
| 추출 | 줄마다 (1) `https://` URL, (2) 코드 후보만 정규식으로 뽑는다. URL은 **https이고 제공자별 허용 호스트 목록 안일 때만** 표시한다(목록은 구현 때 각 CLI 실제 출력으로 확정 `[미검증]`). 코드 형식도 같다. 추출 실패나 목록 밖이면 `use_terminal` 안내로 전환 |
| 폐기 | 추출 뒤 나머지 출력은 읽어서 **버린다**(저장·로그 없음). 파이프를 계속 비우지 않으면 자식이 막힌다 |
| 수명 | 최대 10분(`[추정]`, 기기 코드 유효 시간은 벤더 `[미검증]`). 종료 조건: 정상 종료 코드 0이면 `succeeded`(이후 상태 명령으로 재확인), 비0이면 `failed`, 시간 초과면 `timeout`, 취소면 `cancelled`. 어느 경우든 트리 종료와 코드 폐기 |
| 종료 시 | 서비스 종료·대시보드 종료 때 모든 로그인 자식을 정리한다 |
| 감사 | 시작·종료·결과 코드만 기록(4.7) |

### 4.5 제공자별 격리와 실행

- 격리는 docs/21 5.1의 처방을 그대로 쓴다. Claude는 완전, Codex는 셸을 끄는 방법을 못 찾아 **불완전**(`risk.isolation=partial`), 위반 이벤트(`codex.shell`, `codex.patch`)는 결과 폐기와 제공자 차단으로 이어진다.
- 격리가 불완전한 제공자는 카드에 배지로 드러내고 **기본 제공자로 지정할 수 없다**(`not_eligible`).
- 구독 모드 실행의 환경 구성은 I6을 따른다. API 키 모드는 그 제공자의 키 변수만 넘기고 다른 회사 변수는 지운다(docs/21 5.3).

### 4.6 폴백, 서킷 브레이커, 평가 게이트

| 항목 | 설계 |
| --- | --- |
| 오류 분류 | `auth_expired`(401, 로그인 만료), `rate_limited`(한도), `cli_missing`, `cli_incompatible`(버전 범위 밖), `isolation_violation`, `timeout`, `bad_output` |
| 서킷 브레이커 | 제공자 단위. `auth_expired`는 즉시 열고 `expired` 표시(자동 재시도 금지, 로그인이 필요). `rate_limited`는 쿨다운 후 반열림. 기존 `circuit.py`(wowdb용)의 상태 기계를 재사용한다 `[관찰: 파일 존재]` |
| 폴백 | **다른 회사로 자동 폴백하지 않는다**(기본, `fallback.enabled=false`). 한 질의 한 회사 원칙과 고지 범위를 지키기 위해서다 `[결정 S7]`. 폴백이 켜지면 UI에서 그 회사도 고지·ack 대상이다. 폴백이 꺼진 상태의 실패는 기존 경로(확인된 사실 + `deep_timeout` 안내, `docs/11` 22.1)로 처리한다 |
| 평가 게이트 | docs/21 6.2 수용 기준(오답 0%, 근거 95% 이상, 격리 위반 0 등)을 통과한 `(제공자, 모델, CLI 버전 범위)` 조합만 `eval.status=passed`. 결과는 `data/ask/provider_eval.json`에 기록하고 `GET /api/providers`가 읽는다 `[제안]`. 모델이나 CLI 주 버전이 바뀌면 `experimental`로 내린다 |
| 미통과 선택 | 선택은 가능하되 `실험` 배지와 경고를 표시한다. **기본 제공자**는 `passed`만 허용한다(`not_eligible`) `[결정 S9]` |

### 4.7 감사 로그

`data/ask/audit.jsonl`에 한 줄 JSON: `ts`, `req_id`, `action`(`settings_put`, `login_start`, `login_cancel`, `check`, `breaker_open`), `provider`, `result`(`ok`/오류 코드), `rev`(설정 변경 시), `changed_keys`(키 이름만, 값 없음). 비밀, 코드, URL, 출력 원문, 이메일은 넣지 않는다. 보관은 90일 `[추정, 결정 S10과 함께]`이며 `retention.py` 규칙에 편입한다 `[관찰: 모듈 존재]`. 원격 저장소에 올리지 않는다(`data/`는 git 제외).

## 5. 쓰기 API 보안과 Rust 이행

### 5.1 현황

대시보드는 GET 전용이고 POST 등은 Host 검사 뒤 405다 `[관찰 dashboard_server.py]`. 쓰기 API 도입은 이 성질을 바꾸므로 보안 계층이 선행한다.

### 5.2 쓰기 API 보안 7조건 (LR 5.3, RR 3.4 통합)

**개정 2026-12-05**: Rust와 Tauri 이행이 차후로 보류되어(33 D4) 릴리스도 Python 서비스의 로컬 HTTP다. 따라서 **W1~W7은 릴리스에도 적용**되고, 아래 적용 범위 문단의 "HTTP 바인딩이 열려 있는 동안" 구분은 Rust+Tauri 이행 이후에만 해당한다.

**적용 범위(개정 2026-12-03, 이행 이후 기준)**: W1~W7은 **HTTP 바인딩이 열려 있는 동안만** 필요하다. 해당 구간은 Python 단계(P2~P5)의 대시보드와 개발용 mock이다. 바이너리 UI 릴리스는 리스닝 포트를 만들지 않으므로(S12) 위협(CSRF, DNS rebinding, 교차 출처 fetch)이 구조적으로 사라지고, 대신 5.5의 IPC 경계 규칙(허용 작업 목록, 인자 검증, 감사 기록)을 적용한다. W1~W7을 구현하기 전에는 Python 쪽 쓰기 API를 열지 않는다는 원칙은 그대로다.

| # | 조건 | 막는 것 |
| --- | --- | --- |
| W1 | 상태 변경은 **POST/PUT만**. GET은 읽기 전용(캐시 갱신 같은 부작용 없는 백그라운드 예약만 허용). `OPTIONS`는 405 유지 | 링크·이미지 기반 CSRF |
| W2 | Host 검사를 **모든 메서드**에 적용(`127.0.0.1:<port>`, `localhost:<port>`, 아니면 421). 바인딩은 `127.0.0.1`만 | DNS rebinding |
| W3 | 쓰기 요청은 `Origin` 헤더가 자기 출처(`http://127.0.0.1:<port>` 또는 `http://localhost:<port>`)와 **정확히 일치**해야 한다. 헤더가 없으면 거부 | 다른 사이트에서의 `fetch` |
| W4 | `Sec-Fetch-Site`가 있으면 `same-origin`만 허용 | 교차 출처 요청 |
| W5 | `X-Wowf-Token` 필수, 상수 시간 비교. 토큰은 기동마다 새로 만들고 **메모리에만** 둔다(파일 저장 안 함). `GET /api/csrf`로 받는다 | 토큰 없는 위조 요청. 로컬 다른 프로세스는 위협 모델 밖이다(같은 사용자는 크리덴셜 파일도 읽을 수 있다 `[추정]`) |
| W6 | `Content-Type: application/json` 필수, 본문 16KB 상한. CORS 응답 헤더를 보내지 않는다(교차 출처 JSON 요청은 사전 요청에서 막힌다) | 단순 요청 우회, 대용량 본문 |
| W7 | 비밀이 담긴 읽기(기기 코드)도 토큰 요구, 제공자별·전역 속도 제한(`login/start` 제공자당 분당 3회 `[추정]`), 모든 쓰기를 감사 기록 | 코드 노출, 남용 |

RR 3.4의 "토큰 파일을 `data/ask/`에 저장"안은 따르지 않는다. 메모리 전용이 디스크 유출과 정리 문제를 없앤다. 재시작하면 페이지를 다시 불러와 새 토큰을 받는다.

### 5.3 Python 우선, 계약 우선 순서

1. **계약 파일을 먼저 만든다**(P0). `tools/wowf_ask/contract/api_v1/`(제안 경로)에 **작업별** 요청·응답 예시 JSON(골든)과 필드 표를 둔다(전송 중립, 4.3 안내문). HTTP 경로 매핑은 별도 표 한 장으로 둔다. HTTP 바인딩 전용 보안 부정 시험은 `security_cases.json`(메서드, 헤더 조합, 기대 상태 코드 표)으로 따로 둔다. IPC 바인딩은 작업 허용 목록과 인자 검증 시험을 따로 둔다.
2. **Python이 계약을 만족시킨다**(P2~P5). 시험은 골든과 구조(키, 타입)를 비교하는 작은 검사기로 하고, `jsonschema` 같은 새 의존은 도입하지 않는다.
3. **Rust가 같은 골든과 `security_cases.json`을 통과한다**(RR 5단계). 프런트엔드(`app.js`)는 두 구현 모두에서 동일하게 동작한다 `[인용 RR 6절]`.
4. 두 구현은 **동시 구동하지 않는다**(`settings.json` 단일 작성자, RR 4단계 규칙). 스키마 변경은 `schema` 번호를 올리고 알 수 없는 키를 보존한다(4.2).

### 5.4 RR 이행 단계와의 연결 `[보류, 개정 2026-12-05]`

이 절은 Rust 이행을 재검토할 때 쓰도록 보존한다. 보류 결정과 재검토 조건은 33 D4, 6절이다.

RR의 요약만 쓴다. 단계 정의, 수용 기준 전체 표는 RR 4절을 본다. 결론: **Rust로 가되 스트랭글러, 1단계(MCP 서버 4종)를 파일럿 겸 go/no-go 지점으로 둔다**. 이득은 속도가 아니라 배포·메모리·수명이며(질의 20.9초 중 백엔드는 0.3초 이하 `[인용 RR 1.1]`), 규모는 Rust 약 1.6~2.2만 줄, 한 사람 2~3개월이 `[추정 RR]`이다.

| RR 단계 | 이 설계와의 접점 | 이 설계가 추가하는 수용 기준 | 되돌리기 |
| --- | --- | --- | --- |
| 0 준비 | P0 계약 골든과 `security_cases.json`을 골든 벡터에 포함 | 골든이 Python에서 100% 통과 | 해당 없음 |
| 1 MCP 4종 | 로그인·모델 선택과 **독립**. 병행 가능, 같은 PR에 섞지 않는다 | RR 수용 기준 그대로 | `--mcp-impl python` |
| 2~3 슬롯·계산 모듈 | 영향 없음 | RR 그대로 | RR 그대로 |
| 4 서비스 루프+러너 | `providers/*`와 `ProviderAuth` 이식, 로그인 서브프로세스도 Job Object로 트리 종료, `SettingsStore` 이식 | 설정 파일 왕복 호환(Python이 쓴 파일을 Rust가 읽고 반대도), 로그인 시험 시나리오(성공·취소·시간 초과·출력 없음)가 가짜 CLI로 동일 결과 | Python 서비스로 복귀(파일 포맷 동일) |
| 5 대시보드 API | 쓰기 API 7조건을 axum 미들웨어로 이식 | 골든 전부, `security_cases.json` 전부(Host 오류, Origin 없음, 토큰 없음, 잘못된 Content-Type, 큰 본문, 메서드 오류가 모두 기대 코드), CSP 유지 | Python 서버 |

중단 규칙과 후퇴안은 RR 4절을 따른다: 1단계에서 골든 불일치가 계속되거나 이식 속도가 추정의 2배보다 느리거나 평가가 grounded 95% 미만이면 중단하고 Python을 유지한다. 배포만이 목적이면 **PyInstaller onedir**가 가장 싸다 `[인용 RR 5절]`. 후퇴해도 이 문서의 로그인·모델 선택 기능은 계약이 언어 중립이므로 영향이 없다.

### 5.5 바이너리 UI(Tauri)와 OS 추상화 `[S12 보류, S13 유지, 개정 2026-12-05]`

**보류 안내(2026-12-05)**: Tauri 셸과 "로컬 HTTP 없음"은 Rust 이행과 함께 차후로 보류한다. 지금의 FE는 Python 서비스의 로컬 HTTP를 pywebview 창으로 열고 트레이를 두는 형태다(`--app` 창과 탭은 폴백, 33 D3·D7). 아래 표와 문단은 보류한 안으로 보존하며, **OS 추상화 규칙(이 절 아래쪽 표)은 지금도 적용하는 규칙**이다(패키징 R2, R4에서 쓴다).


사용자 결정(2026-12-03): 프런트를 실제 바이너리 UI(웹서버 아님)로 바꾸고, **셸은 Tauri v2로 확정**한다. 현재 웹 디자인(`app.js`·CSS)은 유지한다. 로컬 HTTP는 불필요하다. macOS는 추후 개발해 리팩터링하지만 호환을 염두에 두고 진행한다. 근거 시험은 FR(Windows 11, WebView2 158, Tauri 2.13.0, wry 0.58.2). macOS(WKWebView)는 시험하지 않았다 `[미검증]`.

**프런트와 바이너리**

| 항목 | 방침 |
| --- | --- |
| 셸 | **Tauri v2**(웹뷰)에서 기존 `app.js`·CSS를 재사용한다(FR 5절 권고, 사용자 확정). 단 요청 처리 로직은 셸 중립 크레이트(`fn handle(Request) -> Response`와 이벤트 버스)에 두어 bare wry로 내려갈 길을 남긴다. 위젯을 직접 그리는 네이티브 UI(egui, iced, slint)는 채택하지 않는다. `app.js` 2,616줄과 CSS 약 900줄의 재작성 비용, 툴팁·SVG 막대·webp 아이콘, 한글 IME 품질 `[미검증]` 때문이다 `[관찰: 줄 수]` |
| 로컬 HTTP | 릴리스에 두지 않는다. 개발용 `dev_mock`만 브라우저용으로 남긴다 |
| 전송 계층 | **`app.js` 수정 0줄**(FR 2.1). `WebviewUrl::CustomProtocol`과 `register_asynchronous_uri_scheme_protocol`로 `/`, `/static`, `/api`를 모두 Rust 핸들러가 서빙한다. 페이지 주소는 Windows에서 `http://<스킴>.localhost/`, 상대 URL·`?view=`·CSP `'self'`·`localStorage`(영속)·`window.open` 팝업(앱 안 창, `opener`·localStorage 공유)이 그대로 동작한다 `[관찰 FR]`. POST/PUT 본문도 도달한다(쓰기 작업 가능). **응답 스트리밍은 불가**(wry 응답 타입이 한 번만 호출되는 통짜 버퍼, FR 2.2)라서 `EventSource('/api/stream')`은 셸이 `initialization_script`로 주입하는 **심**(같은 `addEventListener` 인터페이스, Rust → JS는 `Channel`)으로 대체한다. 롱폴 에뮬레이션은 재연결마다 `onerror`가 떠 연결 배지가 계속 "끊김"이므로 쓰지 않는다. 심은 팝업 창에도 붙인다 `[미검증: Tauri 팝업]`. 심이 `invoke`를 부르면 IPC가 `http://ipc.localhost`로 fetch해 CSP `connect-src 'self'`에 걸리므로 응답 CSP에 이를 추가한다 `[관찰 FR 2.3]` |
| Tauri 설정 | Node·tauri CLI 없이 `cargo build --release`로 빌드된다(`tauri.conf.json` 최소 설정, `icons/icon.ico` 필요). 설치 프로그램 번들링은 CLI가 필요하다. 이벤트 `listen`/`emit`은 `capabilities/default.json`(`core:event:default`, windows `main`, `popup-*`)이 없으면 ACL로 거부된다 `[관찰 FR 3절]` |
| 바이너리 분리 | 콘솔형 CLI(`mcp-*`, `slots`)와 GUI 앱을 분리하고 공용 `core` 크레이트를 쓴다. MCP 서버는 `claude`가 stdio로 띄우므로 GUI 서브시스템 exe는 피한다 `[추정]`. `mcp_config()`는 질의마다 만들어지므로 `current_exe()` 기준으로 경로를 계산해 앱을 옮겨도 깨지지 않게 한다 |
| 프로세스 모델 | GUI 프로세스가 곧 서비스. 단일 인스턴스, 창을 닫으면 트레이 상주. `settings.json` 단일 작성자와 슬롯 쓰기 경합 금지가 구조적으로 보장된다 |
| IPC 경계 | 허용 작업 목록만 노출(Tauri capability로 선언), 인자는 스키마 검증, 모든 쓰기 감사(4.7). 비밀(기기 코드)은 채널 이벤트로 **메인 창에만** 보낸다(I7). 채널은 역압이 없고 새로고침 시 전송 중 메시지가 유실될 수 있으므로 `app.js`의 접속 직후 상태 재조회(`bootstrap()`)에 맡기고, 부하 한계는 시험으로 확인한다 `[미검증 FR 6절]` |
| 단계 | Python 단계(P1~P5)의 대시보드는 임시 HTTP 어댑터. Tauri 셸은 RR 4~5단계(서비스·대시보드 이식)와 함께 붙인다(P10) |
| 로그인 UX | GUI 앱에서는 Claude `auth login`을 **외부 터미널 창에서 실행하는 버튼**을 검토한다(코드 붙여넣기 흐름까지 stdin 중계 없이 해결될 가능성). S5의 "터미널 안내만"을 완화할 후보이며 시험이 필요하다 `[추정]`. Codex·Grok 기기 코드는 채널 이벤트로 표시 |

**OS 추상화 규칙(지금 적용, mac 구현은 채우지 않음)**

규칙: `core` 크레이트는 OS API를 직접 부르지 않는다. OS 코드는 `platform/{windows,unix}` 한 곳에 모으고, `core` 시험은 가짜 구현으로 돈다. 아래 Windows 열은 코드에서 확인한 현행이고 mac 열은 추후 구현 후보다.

| 관심사 | Windows 현행 `[관찰]` | 추상화 | mac(추후) `[일반 지식, 미검증]` |
| --- | --- | --- | --- |
| 자식 프로세스 트리 종료 | Job Object(docs/21 9, 4.4) | `ProcessTree` | `process_group(0)` + `killpg` |
| 로그 교체 감지 | `st_ino`(`service.py:256-263`). Rust std에는 안정 API가 없을 것 | `FileIdentity` | `st_ino` |
| 원자적 교체 재시도 | `os.replace`의 PermissionError 재시도(백신·잠금 대응) | cfg 분기 | 재시도 불필요 |
| 데이터 경로 | 저장소 상대 `data/ask/`, `LOCALAPPDATA`(`claude_runner.py:330`) | `Paths` | `~/Library/Application Support` |
| `claude` 탐색 | PATH의 `"claude"`(`claude_runner.py` 783 등) | `CliLocator`(PATH + 사용자 지정 경로) | Finder로 띄운 GUI 앱은 셸 PATH가 없음 |
| 자식 환경 PATH | I6 허용 목록 | `EnvBuilder`가 PATH를 의도적으로 구성 | npm 설치 `claude`는 `node`가 PATH에 있어야 함 |
| 슬롯 연결 | `install.ps1`의 junction | `SlotLinker` | symlink. 클라이언트가 따르는지 미검증 |
| 게임 루트 기본값 | `C:\World of Warcraft\_forever_` | 설정값 | 미정 |
| 로그인용 터미널 | `wt` 또는 `cmd` | `TerminalLauncher` | `open -a Terminal` |

mac 착수 시 첫 작업(이월): 게임 IPC 실측. `Logs/General.log` tail과 슬롯 `Data.lua` 읽기가 macOS Forever 클라이언트에서 되는지 확인한다. docs/07에 macOS에서 동작이 달랐다는 보고(`.wav` 신호, Screenshot)가 있으나 우리 IPC는 확인한 적이 없다 `[미검증]`. 서명·notarization·배포 방식(RR R7은 Windows 기준 결정)도 그때 정한다.

## 6. 단계별 구현 계획

규모 `S`는 1~2일, `M`은 3~5일, `L`은 1~2주, `XL`은 3주 이상이다 `[추정]`.

| 단계 | 작업 단위 | 선행 | 규모 | 시험 항목 |
| --- | --- | --- | --- | --- |
| P0 | 설정 스키마(4.2)와 API 계약 문서·골든 JSON, `security_cases.json`. 코드 없음 | S2 결정 | S | 골든이 스키마 표와 일치하는지 사람이 검토 |
| P1 | docs/21 1단계: `agent_loop`+`providers/claude`+`ProviderRegistry`+`ProviderAuth`(Claude 상태 파서), 동작 불변 | P0 | M~L | 기존 테스트 528+39 전부 통과, `eval_grounding.py --rescore` 동일, `--fake` 경로 동일, 상태 파서 허용 필드 시험(이메일·조직이 결과에 없음) |
| P2 | 대시보드 읽기 전용 제공자 화면: `GET /api/providers`, `/status`, `/models`, 상태 캐시, `app.js` 보기 추가 | P1 | M | 골든 일치, 라이트·다크 1280px 화면 확인, 키 변수 감지가 이름 존재만 노출, 서브프로세스 없이 `GET /api/providers` 응답 |
| P3 | 쓰기 API 보안 레이어 W1~W7과 `GET /api/csrf`(릴리스 HTTP에도 적용, 5.2 개정), 감사 로그, `SettingsStore`, `PUT /api/settings`, `POST /check` | P2, S2 | M | `security_cases.json` 전부, `rev_conflict`, 원자적 쓰기(쓰기 중 강제 종료 시 파일 온전), 감사 로그에 비밀 없음 |
| P4 | Codex 연동: 2a 유료 관문(docs/21 8.1), 어댑터, 가격표, 위반 감지, `LoginManager`(기기 코드), 평가 74문항×2 | P3, S3, 유료 승인(docs/21 D6) | L | 가짜 CLI로 로그인 시나리오(성공, 취소, 시간 초과, URL 없음, 허용 호스트 밖), 자식 트리 종료, 기기 코드가 로그·SSE에 없음, docs/21 6.2 기준 판정. **2a가 실패하면 중단하고 기록** |
| P5 | 모델 선택 UI: 등급별 지정, 고지 대화상자, 로그인 대화상자, 평가·격리 배지, 잠금 표시 | P3 (P4와 병행 가능) | M | 접근성 점검(키보드, 대비, aria), `disclosure_required` 왕복, `not_eligible`, 설정 저장 뒤 다음 질의에 반영, 처리 중 질의는 스냅샷 유지 |
| P6 | **(보류, 33 D4)** Rust 1단계 파일럿(MCP 4종). `core`와 CLI 분리, OS 추상화 trait의 Windows 구현(5.5) 포함 | S4, P1(docs/21 1단계 완료=RR R3) | XL(약 3~4주 `[추정]`, 파일럿 실측으로 보정) | RR 4절 1단계 수용 기준, go/no-go 판정 기록 |
| P7 | Grok Build CLI 어댑터와 로그인 중계 | P4 교훈 반영, S3, 설치 승인(docs/21 D8) | M~L | P4와 동일 |
| P8 | **(보류)** Rust 2~5단계(조건부) | P6 go | XL | 5.4절 표 |
| P9 | Claude `login/start` 중계 확대(조건부). GUI에서는 외부 터미널 실행 버튼 검토(5.5) | 로컬 콜백만으로 끝나는지 확인, S5 | S | 상태 확인 시나리오 |
| P10 | **(보류. 현행 FE는 33의 pywebview 창과 트레이)** Tauri 셸(셸은 확정, 착수 시점은 Rust 이행 P6 go와 P8의 RR 4~5단계에 종속). 사용자 지정 스킴 핸들러, `EventSource` 심(팝업 포함), capability, 단일 인스턴스, 트레이, 닫기 시 숨김, WebView 데이터 폴더 명시 | P6 go, P8, S12 | L | `app.js` 수정 0줄, 골든 전부(스킴 바인딩), 허용 작업 목록·인자 검증 시험, 리스닝 포트 0개 확인, 두 테마 1280px 화면 확인, 이벤트 심 부하·새로고침 시험, 팝업 연결 배지 |

의존 요약: P0 → P1 → P2 → P3 → {P4, P5} → P7. P6은 P1 이후 어느 때든 시작할 수 있으나 **같은 PR에 기능 추가를 섞지 않는다**(RR 4절 "하지 않는 것"). RR R8(이행 기간 Python 신규 기능 동결)은 P6이 대상으로 하는 MCP 모듈에 한정해 적용하고, P2~P5가 건드리는 대시보드·러너 영역은 P8 시작 전까지 허용하는 것을 권고한다 `[결정 S11]`.

## 7. 위험과 열린 질문

Rust와 Tauri에 관한 행(미서명 Rust exe, 웹뷰 셸 의존, Tauri 이벤트 심, 셸 교체 비용)은 33 D4로 보류했고, 재검토 때 다시 쓴다. 배포 관련 위험은 33의 7절이다.

| 위험 | 내용 | 완화 |
| --- | --- | --- |
| 약관: Anthropic 상시 자동화 | 한도 문구는 "ordinary, individual usage"이고 구체 기준이 없다. 계정 제재 가능성이 있고 사전 통지 없이 조치한다고 적는다 `[인용 LR 3.1]` | 구독 전용 개인 로컬 앱(S1), 한 계정을 한 사람이 본인 PC에서만 사용, 공유·대리·외부 제공 금지(I8), 만료·한도 감시, 대기 중 불필요한 호출 억제 |
| 약관: 해석 차이 | 2026-02 보도 기준 문구와 현재 페이지 문구가 같은지는 개정일 표기가 없어 확인 못 함 `[미검증 LR 3.1]` | 구현 전 원문 재확인, 변경 시 이 문서 갱신 |
| 구독 한도 | 잔여량 조회 수단이 없어 UI가 보여 줄 수 없다 | 3.3처럼 우리가 쓴 양만 표시 |
| 개인정보 | 프로필, 게임 API 결과, 이전 대화가 선택한 회사로 전송된다(`docs/11` 9.5~9.7). 구독 모드는 계정 사용 기록에 남을 수 있다 | 3.4 고지와 ack, 한 질의 한 회사, 폴백 기본 꺼짐 |
| 크리덴셜 평문 | 두 CLI 모두 토큰이 같은 사용자 프로세스가 읽을 수 있는 평문 파일이다 `[관찰 LR 4절]` | I1~I3. 백업과 커밋에서 `~/.claude`, `~/.codex`, `~/.grok` 제외 |
| 쓰기 API 도입 | CSRF·rebinding이 새 위험 | W1~W7과 부정 시험 |
| Codex 격리 불완전 | 셸 미차단, read-only 샌드박스는 읽기를 막지 않는다 `[인용 docs/21 5.1]` | 기본 제공자 지정 불가, 위반 감지 즉시 차단 |
| CLI 변경 주기 | 상태·로그인 출력 형식 변경 | 버전 범위 검사, 파서 실패 시 `unknown`으로 강등하고 터미널 안내 |
| Rust 정규식 의미 차이 | `grounding`, `autolink` 룩어라운드 약 25곳 `[인용 RR 1.3]` | 골든 벡터, 패턴별 재작성. 이 문서의 기능에는 무관 |
| 비용 | 추정 USD는 구독에서 청구액이 아니고, Codex는 토큰만 | 토큰 한도 옵션, 단가 없는 모델 거부 |
| 미서명 Rust exe | SmartScreen·백신 오탐 `[미검증 RR 7절]` | 수동 배포, 파일럿에서 확인(S4) |
| 약관: SDK·배포 | SDK가 이름으로 금지 문구에 들어 있고, 공개 배포한 앱이 구독 로그인에 의존하면 "제3자 제품" 쪽에 가까워진다 `[인용 2.5]` | SDK 미채택(S14), 사용자 본인의 CLI만 호출하고 번들하지 않기, S1 문구 유지, 필요하면 Anthropic에 문의 |
| mac 게임 IPC 미검증 | General.log tail과 슬롯 읽기가 macOS Forever에서 되는지 모른다 `[미검증 docs/07]` | mac 착수 시 첫 작업으로 실측(5.5). 지금은 OS 추상화만 |
| 웹뷰 셸 의존 | WebView2·WKWebView 런타임, 렌더링 차이. mac의 사용자 지정 스킴 POST 본문, localStorage 영속성, CSP `'self'`는 시험하지 않았다 `[미검증 FR 6절]` | 화면 시험을 두 테마로 유지, mac 착수 때 FR 시험 세트를 재실행(S13) |
| Tauri 이벤트 심 | 스트리밍 불가라 심으로 대체. 역압 없음, 새로고침 시 유실, 팝업 미검증 `[FR 2.3]` | 접속 직후 상태 재조회에 의존, 부하·새로고침·팝업 시험을 P10 수용 기준에 포함 |
| 셸 교체 비용 | Tauri 의존 212 크레이트, exe 약 9.6MB `[관찰 FR 2.4]` | 요청 처리를 셸 중립 크레이트에 두어 bare wry로 내려갈 수 있게 함 |

열린 질문(근거 문서가 확인하지 못한 것을 그대로 옮긴다):

- Claude `auth login`이 로컬 콜백만으로 끝나는지, 코드 붙여넣기가 필요한지 `[미검증]`.
- `claude auth status`의 만료·등급 필드 이름과 `codex login status`의 방식 문구, Grok 상태 명령 `[미검증]`. 로그인 URL과 코드의 허용 호스트·형식 `[미검증]`.
- OpenAI Sign in with ChatGPT 개발자 문서의 개인 앱 허용 범위, xAI·Google·Anthropic 약관 원문 `[미검증 LR 6절]`.
- Aside의 구독 연결 구현 방식 `[미검증 LR 1절]`. 이 설계는 이에 의존하지 않는다.
- 구독 잔여 사용량의 공식 조회 수단 유무 `[미검증]`.
- Codex 동시 갱신 직렬화, 각 CLI 클라이언트 ID의 공개 상수 여부, 토큰 수명 `[미검증 LR 4, 6절]`.
- RR의 Rust 미확인 항목(`fancy-regex` 범위, `+crt-static`, 서명, Claude Code의 MCP `2026-07-28` 협상 등) `[미검증 RR 7절]`.

## 8. 사용자 결정 목록

| ID | 질문 | 권고안 |
| --- | --- | --- |
| S1 | 제품 방침 | **확정(사용자 2026-12-03)**: 개인용 로컬 앱, 타인에게 서버로 제공하지 않음, API 키 없이 구독 로그인만 사용. docs/21 D2 연계. 대시보드에 "본인 계정을 본인 PC에서만 쓰세요. 공유·대리 사용은 약관 위반이 될 수 있습니다" 안내를 둔다 |
| S2 | 대시보드 쓰기 API(설정 저장, 로그인 시작·취소) 도입과 W1~W7 보안 조건 승인 | 승인. W1~W7을 만족하기 전에는 쓰기 API를 열지 않는다 |
| S3 | 지원 제공자 범위 | Claude(기본), Codex(실험, P4), Grok(P7, 설치 승인 후). Gemini는 제외. xAI API는 후순위 |
| S4 | Rust 이행 승인과 1단계 파일럿(MCP 4종) 착수, 중단 규칙(RR R1 목적 확정, R2, R3 통합) | **보류(사용자 2026-12-05, 33 D4)**: 차후 진행. 재검토 조건은 33의 6절. 당시 권고안: 승인. 목적은 배포·메모리·수명으로 확정하고 파일럿 go/no-go에서 계속 여부를 정한다 |
| S5 | 대시보드 로그인 중계 범위 | Codex·Grok은 기기 코드 중계, Claude는 터미널 안내만. Claude는 콜백 방식 확인 뒤(P9) 재결정. 바이너리 UI에서는 외부 터미널 실행 버튼 후보(5.5) |
| S6 | 모델 지정 등급 | 깊은 답, salvage, verify만 노출. `빠른 답`은 `docs/11` 22의 폐지 결정을 유지해 노출하지 않는다 |
| S7 | 다른 회사로의 자동 폴백 | 기본 꺼짐. 켜려면 그 회사 고지와 ack를 요구 |
| S8 | API 키 입력 UI | 만들지 않는다. 환경 변수 감지 표시만 |
| S9 | 평가 게이트와 모델 목록 출처 | 기본 제공자는 평가 통과 조합만, 미통과는 `실험` 선택 가능. 모델 목록은 저장소 정적 표(단가·확인 날짜 포함)만 |
| S10 | 외부 전송 고지 9.8 문안 채택(docs/21 D9)과 감사 로그 보관 90일 | 문안 검토 후 P5와 함께 `docs/11`에 반영, 보관 90일 |
| S11 | RR 세부 결정 통합 참조와 동결 범위 | RR R4(정규식은 골든 불일치 시 재작성), R5(작업 스케줄러), R6(직접 JSON-RPC), R7(서명 없이 수동 배포), R9(빌드 캐시 D:)는 RR 제안 그대로. R8(동결)은 MCP 모듈에 한정 |
| S12 | 프런트 셸과 로컬 HTTP | **개정(사용자 2026-12-05): Tauri 확정은 보류하고, 릴리스는 Python 서비스의 로컬 HTTP와 pywebview 창·트레이로 한다(`--app`은 폴백, 33 D3·D7). 이하는 2026-12-03 결정으로 보류한 안이다.** 원문: **확정(사용자 2026-12-03)**: 셸은 **Tauri v2**, 현재 웹 디자인(`app.js`·CSS) 유지, 로컬 HTTP는 릴리스에 두지 않음. 근거 FR(두 probe 모두 `app.js` 0줄 수정). 네이티브 위젯 UI와 bare wry는 비채택(wry는 Tauri 아래로 내려갈 때의 대안으로만 남김). 계약은 전송 중립(4.3, 5.3, 5.5). **P6(Rust 파일럿)이 no-go면** Tauri 셸의 전제(Rust 백엔드)가 흔들리므로 그때 S4와 함께 재검토한다 |
| S13 | macOS 범위 | **추후 개발·리팩터링**(사용자 2026-12-03). 지금은 5.5의 OS 추상화 규칙과 `core` 무OS 원칙만 적용하고 mac 구현·서명·배포는 하지 않는다. mac 착수 첫 작업은 게임 IPC 실측 |
| S14 | Claude Agent SDK | 구독 모드에서는 채택하지 않고 `claude -p` 서브프로세스를 유지. 경계는 `CanonEvent`에 둬 SDK 어댑터를 나중에 추가 가능하게 둔다. SDK는 API 키 모드에서만 의미가 있으나 S1이 제외. 근거 2.5 |

이 문서와 별개로 유료 실행(docs/21 D6 Codex 스모크, 74문항 평가)과 외부 CLI 설치(docs/21 D8)는 각 단계 착수 시 승인을 받는다.
