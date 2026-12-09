# 36e. 기본 경로 로그인·모델 선택 구현 설계 (36 부록)

## 문서 정보
- 상위 문서: [36-public-beta-plan](36-public-beta-plan.md) 6절 P5. 관련 부록: [36a](36a-harness-executor.md)(실행기 경계), [36b](36b-login.md)(로그인·자격 증명), [36c](36c-packaging.md) 10·11절(앱 창·트레이). 작성 2026-12-08. 상태: **통합 브랜치 `integ/p5-login` 에 B1(연결 계층 코어)·B2(`claude.cli`)·B3b(Messages 전송·`ToolLoop`·도구 호스트)·B4(모델 선택 보기·가드·트레이)가 구현돼 있다. B5(Codex 어댑터)·B6(`agy` 어댑터)가 구현돼 있고, B3a(OAuth 엔진·vault·갱신·어댑터)는 빈 틀이며 B7 은 없다**(12절 구현 상태).
- 기준: 통합 브랜치 `integ/p5-login` 의 `a6a47b6` `[관찰]`. P5a(쓰기 보안 W1~W7, `settings_store.py`, `audit_log.py`, `write_guard.py`)가 이 브랜치에 들어 있다. 이 문서의 줄 번호와 값은 이 기준에서 읽은 것이다.
- 소유 경계: 이 문서는 **제공자·모델 선택·로그인·첫 실행**을 소유한다. 애드온 없이 하네스를 단독 시험하는 debug playground 채팅 화면은 [36f](36f-playground.md)가 소유한다. 두 문서의 접점은 6.4절이다.
- 표기: `[관찰]` 이 저장소 코드로 확인, `[인용]` 36b·36 이 이미 조사해 인용한 외부 사실(이 문서에서 웹을 다시 보지 않았다), `[추정]`, `[미검증]`, `[설계 판단]`. 약관에 관한 서술은 사실 정리와 필자 해석이며 법률 자문이 아니다.
- Anthropic OAuth 의 주소, 클라이언트 식별자, scope, 헤더 값, 접두 문구는 **이 문서에 적지 않는다**(36b 13절 규칙). 구현 전에 확인할 항목은 10절 조정 목록에 "구현 전 확인"으로 적었다.

## 0. 요약

1. 화면에 보이는 선택지는 `claude.cli`, `gemini.agy`, `codex.cli` 와 접힌 실험 구역의 `openai.siwc` 다. 이 중 하나를 **활성 경로**로 고르고 경로마다 모델을 고른다. `claude.oauth` 는 매니페스트에 `listed=False` 로 있어 설정 화면·경로 목록·API 응답(`providers`·`readiness`·`usage`)에 나오지 않는다(2.1절).
2. `claude.oauth` 는 앱 자신의 PKCE 브라우저 로그인으로 받은 토큰을 DPAPI vault 에 두고 Messages API 를 직접 부르는 경로다. 도구 루프는 실행기 계층의 `ToolLoop` 가 돌고, MCP 도구 5개는 프로세스 안에서 디스패치한다. 전송은 **표준 라이브러리 HTTP** 이고 `anthropic` 패키지는 넣지 않는다. **이 빌드에서 구현된 것은 전송·`ToolLoop`·도구 호스트(B3b)까지이고, 로그인·vault·갱신·어댑터(B3a)는 없다.** 그래서 `claude.oauth` 는 상태 `unavailable`(사유 `adapter_missing`)이고 선택·로그인·질의가 모두 막힌다(2.2·3절 머리, 12절) `[관찰]`.
3. `claude.cli`·`codex.cli` 는 CLI 가 브라우저 OAuth 를 직접 수행하고, 와스크는 로그인 명령을 창 없는 자식 프로세스로 돌려 CLI 가 출력한 https 인증 주소(형식 검증)만 `url` 로 FE 에 넘긴다(4.2, 4.3, 36b 5절). 토큰은 CLI 가 보관하고 와스크는 읽지 않는다. `gemini.agy` 는 `agy acp`(ACP 서버)를 창 없는 자식으로 돌려 `authenticate` 를 한 번 보내고, agy 가 기본 브라우저를 열어 로컬 콜백으로 로그인을 끝낸다. 와스크는 주소·코드를 받지 않는다. 브라우저가 열리지 않을 때의 보조 방식은 `agy acp --login` 이 낸 주소로 받은 승인 코드를 화면에 붙여 넣는 것이다(4.3).
4. Codex·`agy` 는 로그인돼 있고(연동 상태) 전송 고지를 확인하면 활성 경로로도, 36f playground 의 경로 지정으로도 고를 수 있다(4.4절 선택 가능 규칙). 두 경로의 인증 공급자와 실행기는 구현돼 있고 가짜 CLI 로 시험한다. 실제 CLI 의 로그인 명령·출력 형식은 `[미검증]` 이다(12절).
6. 선택은 질의 **접수 시점의 스냅샷**으로 질의 경로에 반영된다. 답 캐시 서명의 `경로|모델` 도 그 스냅샷에서 나온다.
7. 앵커(통합 브랜치 `a6a47b6`): `SYSTEM_PROMPT` sha12 `62daab772287`, `EPOCH_SERVICE_NAMES` 본문 해시 `39dd3875000d451e`, `CACHE_SCHEMA` 3. **답 캐시 epoch(DB·위키 제외 재료)는 `e0684fc534b8`** 이고, 이 값은 에포크 묶음(도구 서버 하드닝, claude.cli 추론 깊이, 퀘스트 답 골격·report 채움, 퀘스트 소제목 정규화, 캐시 저장 전 신뢰도 강등과 `CACHE_SCHEMA` 3, 본문 없는 도구 결과를 근거로 세지 않는 강등(G2))이 정한다(2.5절 추론 깊이, 2.8절, `docs/36a` 6.3·9.1절). 그 밖의 묶음은 epoch 재료 파일을 고치지 않는다. 같은 값이 `docs/11` 45절 릴리스 메모에 있다 `[관찰]`.
8. 구현은 B1(인터페이스 고정) 뒤 B2·B3a·B3b·B4 가 병렬이고, B5·B6 는 B2 뒤다. 36e 쪽에서 공유 파일(`service.py`, `dashboard_server.py`, `app.js`, `settings_store.py`, `EPOCH_EXCLUDED`, wheel 골든)을 고치는 묶음은 **B1 과 B4 뿐**이고, 36f 묶음과의 순서는 7.2절이다. 아침 시험은 통합 브랜치 `integ/p5-login` 으로 한다(7.3절).

## 1. 범위와 전제

### 1.1 이번 지시 (사용자, 2026-12-08, 요지)

| # | 요구 |
|---|---|
| U1 | 기본 경로 로그인을 구현한다. Claude 는 OAuth 경로와 로컬 CLI(`claude -p`) 경로를 **둘 다** 구현한다 |
| U2 | 서비스 첫 실행 때와 새 메뉴에서 모델을 고를 수 있다. 선택지: claude(oauth), claude(local), gemini(agy), openai(codex). 로그인은 각각 OAuth 로 한다(claude oauth 는 자체 PKCE 브라우저 로그인, claude.cli·codex 는 CLI 가 수행하는 웹 OAuth 를 창 없는 자식 프로세스로 돌려 인증 주소만 FE 에 넘긴다, agy 는 `agy acp` 에 ACP `authenticate` 를 보내 agy 가 브라우저를 열고, 보조로 `agy acp --login` 승인 코드 붙여 넣기) |
| U3 | 라이브 로그인은 사용자가 아침에 직접 한다. 에이전트는 설계·구현·빌드까지 하고 가짜 CLI·모의 인증 서버로 시험한다 |
| U4 | 첫 설치 뒤 FE 를 열 때 선택이나 로그인이 없으면 모델 선택(로그인) 뷰로 보낸다. 트레이 `로그인…` 도 같은 뷰를 연다 |
| U5 | 애드온과 별개의 debug playground 채팅 화면(36f 소유). 36e 는 선택 결과를 질의 경로에 반영하는 방식과 상태 조회 API 를 정의한다 |
| U6 | 멈추지 않고 진행한다. 결정이 필요한 곳은 기본값을 고르고 `[설계 판단]` 과 10절 조정 목록에 적는다 |
| U7 | 여러 워크트리에서 병렬 구현한다. main 병합 뒤 충돌과 후작업이 최소가 되게 모듈 경계·파일 소유·API 계약을 정한다 |

### 1.2 이미 결정된 것과의 관계

- **(i) Claude OAuth Route(`claude.oauth`)는 매니페스트에 있으나 목록에 올리지 않는다.** 36 결정 3·10 과 C11~C21 이 정한 설계(부품, 약관 위험, 설계 제약)와 36b 의 부품 설계(PKCE, vault, 갱신 coordinator, `ToolLoop`/`LoopExecutor`, 두 어댑터)는 코드로 남고 SIWC 와 공유한다. 사용자 결정으로 이 Route 는 `listed=False` 이고 `ADAPTERS` 도 False 다.
- **(ii) C21(API 키 경로를 도입하지 않는다)은 유지한다.** `claude.oauth` 가 쓰는 것은 사용자가 브라우저에서 로그인해 받은 구독 OAuth 토큰이고 API 키가 아니다. API 키 입력 UI 는 만들지 않는다. 36b 13절의 약관 위험과, 사용자가 확정한 설계 제약 둘(결정 10: 다른 앱의 자격 증명 읽기는 동의 뒤에만 하고 원문을 남기지 않는다, 첫 사용 때 위험을 고지한다)은 그대로 지킨다.
- **(iii) Claude SDK(OAuth) 구독 경로는 2026-12-08 지시가 정한 방향이다(메모리 방침 "Claude SDK 구독 모드 미채택"은 이 지시와 맞지 않는다).** 사용자가 말한 "Claude SDK(OAuth)"는 구독 OAuth 토큰으로 Claude 를 직접 부르는 경로로 읽는다 `[설계 판단]`. 구현은 `anthropic` 패키지나 Agent SDK 가 아니라 표준 라이브러리 HTTP 다(3.5절, A-12).
- 유지: Route 매니페스트는 코드 상수이고 설정은 고르기와 끄기만 한다(36b 2절). 자동 폴백 없음(36b 8절). 웹 로그인(창 없는 자식, agy 는 ACP 자동 로그인과 보조 승인 코드 붙여 넣기), 상태 명령 허용 필드만 읽기, 인증 변수 제거, Job Object 정리(36b 5·7절). `openai.siwc` 는 이 문서의 범위가 아니다(P6 그대로).

### 1.3 이 문서가 정본인 내용과 반영 위치

36·36b 등 아래 문서는 이 문서와 같은 사실을 쓴다(문서 묶음 B8). 어긋나면 이 문서를 따른다.

| 문서·위치 | 반영한 내용 |
|---|---|
| 36 0.1 결정 14, 0.3 단계 지도, 6절 P5·P6 표 | `claude.oauth` 는 P5 에 있고 P6 에는 `openai.siwc` 와 다른 앱 자격 증명 읽기(B7)가 남는다 |
| 36 7.3 Q21 | 2026-12-08 지시로 "OAuth 는 선택지로 동작한다"가 확정이다(A-26) |
| 36 3절 "실험 경로" 불릿 | `claude.oauth` 는 목록에 올리지 않는다(`listed=False`). 선택·로그인·추론은 어댑터가 없어 모두 거부된다 |
| 36b 2절 Route 표 | id `claude.oauth`, 정책 `experimental`, `selectable=True`(A-02, A-08) |
| 36b 3절 Gate | 검사 시점은 선택·로그인·추론과 OAuth 토큰 교환 확인이다(2.4절) |
| 36b 5절 설치 감지·로그아웃 행 | 사용자 지정 경로가 먼저이고 질의 경로는 `.exe` 만이다(A-41). CLI 경로의 로그아웃은 `claude.cli` 가 창 없이 `claude auth logout` 을 직접 실행하고, `codex.cli` 는 터미널에서 `codex logout` 을 열며, `gemini.agy` 는 지원하지 않는다(A-16) |
| 36b 9.1 E5, 12절 | `claude.oauth` 는 경로 넷 중 하나이고 `openai.siwc` 만 접힌 구역에 둔다. `claude.oauth` 는 위험 고지 확인 뒤 활성 경로로 고를 수 있다(A-08) |
| 36b 15절 | 경로 넷의 행 목록(5.3절). API 의 정본은 이 문서 6.1절 |
| 36c 11.2 메뉴 | `모델 선택…`, 상태 줄에 선택 경로의 준비 여부(A-23) |
| 22 4.3 API 표 | 제공자 API 의 정본은 이 문서 6.1절 |
| 12 대시보드 계약 | `providers` 보기, `/api/providers*`, `connect` 요약, 보기 등록부, 첫 실행 가드, 확장 쓰기 규칙 |
| privacy | 이 빌드에서 질문이 나가는 경로는 `claude -p` 뿐이고 OAuth 토큰 보관과 Anthropic 직접 호출은 어댑터가 들어올 때 표에 더한다 |
| 36d 7절 고지 문안 | 코드의 현재 문안(`36e-risk-1`, `36d-7.2-1`)과 7.3 의 필수 문구 차이(A-45) |
| 메모리 `binary-ui-mac-sdk-direction` | "Claude SDK 구독 모드 미채택"은 2026-12-08 지시와 맞지 않는다(1.2 iii). 메모리 갱신은 지시자가 한다 |

### 1.4 범위 밖

- `openai.siwc`(P6 그대로). Gemini 직접 OAuth(C20, 만들지 않는다). API 키 경로(C21).
- 다른 앱(Claude Code)의 자격 증명 읽기(C18b): 별도 묶음 B7 로 두고 아침 시험 범위에 넣지 않는다(A-25).
- 모바일 화면. macOS 구현(인터페이스만 막지 않는다).
- 라이브 로그인과 유료 호출. 사용자가 아침에 한다(U3, C27).

## 2. 제공자 모델

### 2.1 Route

| Route id | 제공자(`provider`) | 표시 이름 | 인증 | 실행기 | 답 캐시 경로 id | 정책 | 활성 선택 | 비고 |
|---|---|---|---|---|---|---|---|---|
| `claude.oauth` | `anthropic` | Claude · 구독 로그인(OAuth) | `oauth_pkce` | `LoopExecutor` + Messages 전송 | `claude_oauth.<어댑터 해시 8자>` | `experimental` | `listed=False`: 목록에 없고 어댑터가 없어 고를 수 없다 | hard_isolation=True(준 도구만 보인다) |
| `claude.cli` | `anthropic` | Claude · 로컬 CLI | `cli_web` | `ClaudeCliExecutor`(현행) | `claude_cli`(현행 그대로) | `default` | 가능 | `권장` 배지(A-07) |
| `gemini.agy` | `google` | Gemini · Antigravity | `cli_web` | `AgyCliExecutor` | `gemini_agy.<해시 8자>` | `default` | 연동 뒤 | 전송 고지. hard_isolation=False |
| `codex.cli` | `openai` | OpenAI · Codex | `cli_web` | `CodexCliExecutor` | `codex_cli.<해시 8자>` | `default` | 연동 뒤 | 전송 고지. hard_isolation=False |
| `openai.siwc` | `openai` | OpenAI · ChatGPT 로그인(SIWC) | `oauth_pkce` | `SiwcLoopExecutor`(`LoopExecutor` + Responses 전송) | `openai_siwc.<해시 8자>` | `experimental` | W7 확인 뒤(그 전에는 `ADAPTERS` False 라 `unavailable`) | 전송 고지. hard_isolation=True. [36g](36g-direct-oauth-agent.md) |

- 화면 표기는 제품 이름 Antigravity 전체를 쓴다(`Gemini · Antigravity`). 경로 id `gemini.agy`, 실행 파일 이름 `agy`, 터미널에 치는 명령(`agy`, `agy acp --login`, `/logout`)은 그대로다. 라벨은 경로 서명 재료 파일이 아니라서 답 캐시 서명을 바꾸지 않는다.
- 표시 순서는 사용자가 지시에 쓴 순서다(A-06). 36 C12 의 "Claude(기본) → Codex → Gemini" 와 다르다.
- 이 빌드에서 Route 별로 구현된 범위는 12절이다. `claude.oauth` 는 `listed=False` 이고 `ADAPTERS` 도 False 라 어떤 경로로도 쓸 수 없다. 화면·API 의 경로 목록은 `routes.listed_routes()` 를 돈다(`ROUTES` 전체가 아니다).
- **실행기의 `route_id` 는 `claude_cli` 그대로 둔다** `[관찰 executors/claude_cli.py:539]`. 이 값이 답 캐시 서명 `경로|모델|…` 의 앞부분이라 이름을 바꾸면 모든 답 캐시가 무효가 된다. Route id(점 표기)는 매니페스트·설정·API 에서만 쓰고, Route 마다 `cache_id` 필드로 실행기 쪽 id 를 잇는다(A-02).
- 새 경로의 `cache_id` 에 붙는 8자는 그 경로 어댑터 파일 바이트의 해시다(2.8절, A-03).
- `ROUTE_SIG_FILES`: `claude.oauth` → `wask/executors/loop.py`, `wask/executors/anthropic_messages.py`, `wask/tool_host.py`, `wask/connect/oauth/adapters.py`. `codex.cli` → `wask/executors/codex_cli.py`, `wask/executors/codex_appserver.py`, `wask/wowweb_mcp.py`. `gemini.agy` → `wask/executors/agy_cli.py`, `wask/wowweb_mcp.py`.

매니페스트 스케치(코드 상수, `wask/connect/routes.py`):

```python
@dataclass(frozen=True)
class Route:
    id: str                 # "claude.cli"
    provider: str           # "anthropic" | "openai" | "google". 고지와 "한 질의 한 회사" 의 단위
    label: str
    auth: str               # "cli_web"(CLI 가 브라우저 OAuth 를 수행, 와스크는 창 없는 자식으로 돌린다. 받기 방식 loopback·paste·acp 는 공급자가 정한다) | "oauth_pkce"
    auth_impl: str          # 지연 import 경로 "wask.connect.claude_cli_auth:ClaudeCliAuth"
    executor_impl: str      # "wask.executors.claude_cli:ClaudeCliExecutor"
    cache_id: str           # "claude_cli". 새 경로는 runtime 이 ROUTE_SIG_FILES 해시를 붙인다
    policy: str             # "default" | "experimental"
    selectable: bool        # 매니페스트가 활성 경로 선택을 허용하는가(False 면 선택 시점 거부 not_eligible)
    settings_provider: str  # settings.default_provider 값: "claude" | "codex" | "gemini"
    notice: str | None      # 선택 전에 확인을 받을 고지 종류: "risk" | "transfer" | None
    hard_isolation: bool    # 준 도구만 모델에게 보이는가(카드 안내용)
```

같은 파일의 `ADAPTERS`(이 빌드의 인증 어댑터 유무, 2.2절)가 `adapter_missing()` 판정의 재료이고, `LINKED_STATES`(연동이 끝난 상태: `logged_in`·`expiring`·`rate_limited`)가 카드 `selectable` 의 연동 조건이다(4.4절). 경로를 막는 코드 스위치는 `ADAPTERS` 하나다.

`auth_impl`·`executor_impl` 를 문자열로 두는 이유: B1 이 네 Route 를 한 번에 적고, 각 묶음은 자기 모듈만 채운다. 매니페스트 파일을 묶음마다 고치지 않는다 `[설계 판단]`.

### 2.2 상태와 준비 판정

경로 상태(`status.state`) 값:

| 값 | 뜻 | `cli_web` 에서 | `oauth_pkce` 에서 |
|---|---|---|---|
| `not_installed` | 실행 파일 없음 | `CliLocator` 실패 | 해당 없음 |
| `version_unsupported` | 최소 버전 미만 | `--version` 비교 | 해당 없음 |
| `logged_out` | 로그인 없음 | 상태 명령 | vault 레코드 없음 |
| `logging_in` | 로그인 진행 중 | 터미널을 연 뒤 다음 확인 전까지(상태 명령이 있는 터미널 경로만. 웹 로그인 경로 `claude.cli`·`codex.cli`·`gemini.agy` 는 이 상태를 쓰지 않고 `login_state` 로 진행을 본다) | PKCE 흐름 진행 중 |
| `logged_in` | 사용 가능 | 상태 명령 | 레코드 있음(access 만료는 자동 갱신) |
| `expiring` | 만료 3일 전부터 | `loginExpiresAt` | refresh 만료 정보가 있으면 |
| `expired` | 재로그인 필요 | 상태 명령 | 갱신이 `invalid_grant`(A-31) |
| `unknown` | 확인 못 함 | 상태 명령 실패·파싱 실패·`agy`(상태 명령 없음) | 해당 없음 |
| `policy_blocked` | Gate 차단 | 차단 스위치, `authMethod` 가 구독이 아님 | 차단 스위치, DPAPI 사용 불가 |
| `unavailable` | 이 빌드에 그 Route 의 인증 어댑터가 없다(`routes.ADAPTERS` 가 False). `status.reason="adapter_missing"`, `status.message` 에 경로 이름이 든 문구 | 해당 없음 | 이 빌드의 `claude.oauth`(목록에는 나오지 않는다) |
| `rate_limited` | 마지막 질의가 사용 한도에 걸렸다(사유 `quota_exhausted`·`rate_limited`). 질의 결과로만 생기고 Gate 는 막지 않는다. `status.reason` 은 한도 사유 코드, `status.message` 는 "한도 도달 · 12월 15일 14:17 리셋", `status.resets_at` 은 리셋 시각. 리셋 시각이 있으면 그때까지 TTL 로 사라지지 않고 지나면 `unknown`, 없으면 TTL 이 지나거나 다음 상태 확인에서 바뀐다 | 질의 결과 | 질의 결과 |

준비 판정(`GET /api/providers` 의 `ready`, `setup`):

- `setup.needed=true` 이고 `reason` 은 다음 순서로 첫 번째 해당 값이다: `no_selection`(설정에 `selection.route` 없음) → `adapter_missing`(선택 경로의 어댑터가 이 빌드에 없음) → `not_eligible`(손으로 고친 설정이 매니페스트상 고를 수 없는 경로를 가리킴) → `notice_required`(선택 경로의 고지 확인 없음) → `not_installed` → `version_unsupported` → `policy_blocked`(차단 스위치가 걸린 경로는 상태를 이 값으로 본다) → `logged_out` → `expired` → `model_unresolved`(모델 인자가 필수인 경로가 고른 단계를 모델로 풀지 못함, 2.5절) `[관찰 runtime._setup]`.
- `unknown`·`expiring`·`logging_in`·`rate_limited` 는 `setup.needed=false` 다. 행에 안내만 보인다(`agy` 는 첫 질의 전까지 늘 `unknown` 이므로 막으면 영원히 막힌다).
- 모든 경로의 `status` 객체에는 `state`, `reason`, `message`, `version`, `expires_at`, `checked_at`, `env_keys`, `notes`, `resets_at` 키가 항상 있다(값이 없으면 `null` 또는 빈 목록). `notes` 는 실행을 막지 않는 경고 코드(예: `version_above_tested`, `cli_unsupported_install`)다 `[관찰 status.RouteStatus.view]`.
- 어댑터 유무는 `wask/connect/routes.py` 의 `ADAPTERS`(Route id → 있음 여부) 한 곳에서 정한다. `False` 인 Route 는 선택·로그인·추론 세 시점의 Gate 가 모두 `adapter_missing` 으로 거부하고, `ack` 를 뺀 `select`·`login`·`check`·`logout`·`login/{id}/code`·`login/{id}/cancel` 은 409 `adapter_missing` 이다(로그인 상태 조회 GET 은 흐름이 없어 404 `not_found`) `[관찰]`.
- `ready = not setup.needed`.

CLI 경로(`cli_web`)의 상태는 저장하지 않는다(36b 4절). 메모리 캐시 TTL 300초이고, 서비스 시작 때 설치된 CLI 마다 상태 명령을 한 번 백그라운드로 돌린다(모델 호출 없음, `agy` 는 시작 때 한 번 무료 읽기 `renew()`, A-21).

**캐시는 알 수 없음으로 방치되지 않는다**(`ConnectRuntime.start_status_keeper`, 서비스 `main` 이 `svc.stop_event` 와 함께 시작). `GET /api/providers` 와 질의는 캐시만 읽는다는 계약은 그대로이고, 갱신은 서비스가 도는 동안 도는 데몬 스레드 하나가 맡는다.

- **주기**: `KEEPER_INTERVAL_S`(240초)마다 `refresh_statuses()` 한 번. 첫 확인은 한 간격을 기다린 뒤(시작 때의 한 번은 `start_background_checks`). 이 간격과 `KEEPER_SKIP_FRESH_S`(30초)를 더한 값이 TTL(300초)보다 작다(시험이 고정). 그래서 연결 확인된 경로는 TTL 로 `unknown` 이 되기 전에 다시 확인된다.
- **대상**: 어댑터가 있고 사용자가 끄지 않은 경로(`routes.ROUTES`). 건너뛰는 경우: 로그인 진행 중(`logging_in` 이거나 `in_progress()`), 한도 상태(`rate_limited`: 리셋 시각 전에는 질의 결과가 정한 값을 덮지 않고, 지나 `unknown` 이 되면 다시 확인), 30초 안에 확인된 연결, `--fake` 실행. `status.check`(경로당 최소 간격 `CHECK_MIN_INTERVAL_S` 10초)를 `force` 없이 부른다. 사용자의 `연결 확인`(`check`)과 달리 한도 차단(`limit_hold`)을 풀지 않고 모델 목록을 받지 않는다. 한 번에 한 패스만 돈다(단일 비행). 스레드는 `svc.stop_event` 가 세워지면 끝난다.
- **agy**: 공급자가 `auto_check=False` 를 밝힌다(`BaseAuth.auto_check`, 기본 True). `status()` 는 모델 호출 1회라 시작·주기로 부르지 않는다. 대신 마지막 값이 연결 확인(`logged_in`·`expiring`)이었던 경로만 `renew()`(`agy usage --json` 한 번, 모델 호출 아님)로 이어 둔다. `renew()` 가 실패하거나 확인되지 않으면 값을 쓰지 않아 TTL 로 사라진다. 한 번도 연결 확인된 적 없는 agy 는 주기에서도 확인하지 않는다(서비스를 다시 시작한 뒤에는 `연결 확인`·로그인·질의 결과가 연결을 알려 줄 때까지 `unknown` 이다).
- **확인 중(`status_pending`)**: 카드 상태가 `unknown` 이고, 확인한 적이 없거나 TTL 이 지났고, 서비스가 스스로 확인할 경로(`auto_check` 이거나 이어 두던 agy)일 때. 방금 확인했는데 `unknown` 이 나온 경로는 확정으로 본다(확인 중이 아니다). 게임 `SEL` 이 이 수를 `chk` 로 알린다(계약 11 47·49절). `SEL get` 이 확인 중인 경로를 보면 `kick_pending()` 이 그 경로만 백그라운드로 한 번 확인한다(기다리지 않는다, 단일 비행, 최소 간격 적용).
- **사용량 연결**: 패스가 끝날 때마다 활성 경로의 명령형 사용량 갱신을 건다(`_kick_active_usage`, codex·agy 만 해당하고 36h 4절의 최소 간격 300초·준비 판정·실패 쉼이 그대로다). 상태가 `unknown` 이면 사용량이 `not_ready` 로 숨기 때문에 상태 복구가 사용량 복구의 전제다.
- 비용: 경로당 240초에 상태 명령 1회(claude `auth status`, codex 상태 명령, siwc 는 vault 읽기), agy 는 연결돼 있을 때만 `agy usage --json` 1회. 자식 프로세스는 기존과 같이 창 없이(`CREATE_NO_WINDOW`) 돌아 콘솔이 깜빡이지 않는다. 사용량 줄(`UsageHub.ready` 가 연결 상태를 본다)과 대시보드 카드의 `알 수 없음` 도 같은 원인이라 이 갱신으로 함께 풀린다.

### 2.3 오류 분류

36b 8절의 분류를 그대로 쓰고 OAuth 로그인 쪽 셋을 더한다.

| 분류 | 출처 | 질의 동작 | 화면 |
|---|---|---|---|
| `cli_missing`, `cli_version_unsupported`, `policy_blocked`, `unsupported_capability` | Gate | 실행 전 차단, salvage 없음 | 사유와 버튼(설치 안내, 모델 선택으로) |
| `auth_required` | 실패 뒤 상태 재확인, oauth 의 401·`invalid_grant` | 서킷 즉시 열림, salvage 없음 | `다시 로그인` |
| `rate_limited` | 사용 한도. 실행기가 원시 신호를 공통 구조(36a 4.4)로 정규화하고, 결과의 `limit`(`reason` quota_exhausted·rate_limited, `resets_at`, `scope`, `source`)에 싣는다. 세부 신호 없이 분류만 있으면 `reason=rate_limited`, `source=classify` | salvage·확인된 사실 폴백 없이 안내 답, 한도 동안 같은 경로 호출 차단 | 안내 답 "<경로> 사용 한도에 도달했습니다. <리셋 시각>(<남은 시간> 뒤)에 다시 사용할 수 있습니다.", 질의 목록의 "한도 도달" 표지 |
| `overloaded` | 제공자 서버 혼잡(529·`overloaded_error`, codex "at capacity", agy "model overloaded"). `limit.reason=overloaded` | salvage 없이 안내 답. 차단·경로 상태는 바꾸지 않는다 | "<경로> 서버가 혼잡해 답하지 못했습니다. 잠시 뒤 다시 질문하세요.", "서버 혼잡" 표지 |
| `entitlement_missing` | oauth 403 계열 `[미검증]` | 중단 | 사유 |
| `isolation_violation` | 허용 밖 도구 이벤트(codex·agy) | 결과 폐기, Route 차단 | 경고 |
| `stalled`, `timeout`, `bad_output`, `cancelled` | 하네스(현행) | 현행. `gemini.agy` 는 salvage 없이 폴백(A-18) | 현행 |
| `transient_network` | oauth HTTP 연결 실패 | 첫 응답 전에만 1회 재시도 | |
| `adapter_missing` | 이 빌드에 그 Route 의 인증 어댑터가 없음(`routes.ADAPTERS`) | 실행 전 차단, salvage 없음 | "이 빌드에는 고른 경로의 연결 어댑터가 없습니다"와 모델 선택으로 가는 안내 |
| `model_unresolved` | 모델 인자가 필수인 Route(`claude.oauth`)가 고른 단계를 모델로 풀지 못함(목록 없음, 그 단계에 맞는 모델 없음) | 실행 전 차단, salvage 없음. 선택은 된다 | "고른 모델 단계에 맞는 모델을 아직 찾지 못했습니다. 연결 확인으로 모델 목록을 다시 받아 보세요" |
| `cmdline_too_long` | 조립한 명령줄이 Windows 한도(32,767자)를 넘음(`claude.cli`) | 실행하지 않음. **salvage 는 건너뛰지 않는다**(증거 요약만의 짧은 요청은 될 수 있다) | "질문이 너무 길어…" |
| `cli_unsupported_install` | `.cmd`·`.bat`·확장자 없는 래퍼 설치(npm 설치 등). 질의 경로는 `.exe` 만 받는다 | 실행하지 않음, salvage 도 같은 CLI 라 건너뜀 | "claude.exe 로 설치된 Claude Code 가 필요합니다"(상태·로그인은 된다) |
| `login_cancelled`, `login_timeout`, `login_state_mismatch` | PKCE 흐름 | 질의와 무관 | 로그인 행 |

- 질의 결과 dict 에 `error_kind` 를 더하는 것은 `connect/runtime.py` 의 ask 래퍼다. 서비스는 `error_kind ∈ errors.SALVAGE_SKIP = {auth_required, rate_limited, overloaded, policy_blocked, cli_missing, cli_version_unsupported, adapter_missing, cli_unsupported_install, isolation_violation, model_unresolved}` 이면 salvage 를 건너뛴다(B1 이 `AskService._salvage` 첫머리에 한 줄, A-29). `cmdline_too_long` 은 이 집합에 없다 `[관찰 errors.py]`.
- 실패 뒤 상태 재확인: CLI 가 로그인을 소유하는 경로(`cli_web`)의 질의가 `no result`·`exit N` 으로 끝나면 상태 명령을 한 번(제공자당 10초에 1회 한도 안에서) 다시 돌린다. 로그아웃·만료면 `auth_required`, 로그인됨이면 그대로 "알 수 없는 실행 오류"다. Claude 의 경우 36b 6.1 의 "`--bare` 기본값 변경 의심"을 함께 기록한다.
- 화면 문구는 `app.js` 의 `ERRORS` 표에 B4 가 한 번 더한다.
- **한도 도달 처리**(`connect/limit_hold.py`, 모든 경로 공통): runtime 의 ask 래퍼가 결과를 `lift` 로 올린다(`timing.limit` → `limit`, `error_kind` 맞춤). 서비스(`AskService._limit_answer`)는 한도 신호면 salvage 와 확인된 사실 폴백을 하지 않고 안내 두 줄(사유와 다시 쓸 수 있는 때, "다른 경로로 질문하려면 와스크 창의 모델 선택에서 다른 경로를 질문에 사용으로 고르세요.")을 `status=ok`·`conf=low`·`err=rate_limited|overloaded` 답으로 낸다. 애드온은 바꾸지 않는다(답 줄로 보인다). 이 답은 캐시·대화 이력·스레드 메모리에 넣지 않고, 질의 기록에 `limit`(`reason`, `resets_at`, `scope`, `source`, `route`, 차단으로 부르지 않았으면 `held`)을 남긴다. 빠른 답·자세한 답을 함께 돌리는 질의는 어느 쪽이든 한도 신호가 오면 다른 쪽을 끊고 끝낸다(빠른 답이 이미 나갔으면 그 답을 유지하고 `err` 만 한도로). playground 트레이스에는 `limit` 이벤트(사유 코드·범위·리셋 시각)가 남는다. 다른 경로로 대신 부르지 않는다.
- **한도 차단**(`LimitHold`): 사용 한도(quota_exhausted·rate_limited)면 (경로, 모델 계열)마다 리셋 시각까지(모르면 600초, 상한 8일) 그 경로를 부르지 않고 같은 안내(`limit.held`)로 끝낸다. `gemini.agy` 는 모델 묶음별(사용량 조회의 묶음)이고, 다른 경로는 `scope=model_group` 일 때만 계열로 나눈다. 모델 계열을 모르면(agy 기본 모델) 한도의 리셋 시각과 30분 안에서 맞는 사용량 창의 묶음으로 건다. 계열을 모르는 질의는 그 경로에 걸린 차단이 하나라도 있으면 막히고, 계열을 아는 질의는 경로 전체 차단과 자기 묶음 차단만 본다. 풀리는 때: 리셋 시각이 지남, 차단 뒤에 받은 사용량 조회 값이 한도 아님(`usage.at_limit` 거짓), 사용자가 `연결 확인`(`POST /api/providers/<경로>/check`)을 누름. 메모리에만 둔다. 혼잡(overloaded)은 차단하지 않는다.

### 2.4 Policy Gate

36b 3절의 세 시점(로그인 전, 토큰 교환 전, 매 추론 전)에 **선택 시점**을 더한다. Gate 는 순수 함수(`connect/gate.py`)이고 시험은 표 하나다.

| 시점 | 검사 | 실패 코드 |
|---|---|---|
| 선택 | Route 가 매니페스트에 있는가(`invalid`). 이 빌드에 어댑터가 있는가(`adapter_missing`). 차단 스위치(`routes.disabled`, `WASK_DISABLE_ROUTES`). 매니페스트의 `selectable`. 모델이 그 Route 의 선택지(단계 id)에 있는가. 고지 확인 기록(`ack.notice.<route>` 또는 `ack.transfer.<provider>`)의 문안 버전이 현재와 같은가. 검사 순서는 이 문장의 순서다 | `invalid`, `adapter_missing`, `policy_blocked`, `not_eligible`, `notice_required` |
| 로그인 전 | 어댑터 유무. 차단 스위치. **위험 고지가 필요한 Route(`notice=risk`)만** 고지 확인. CLI 면 설치·최소 버전(상태 캐시 기준). 환경의 인증 변수는 경고만(자식 환경에서 뺀다) | `adapter_missing`, `policy_blocked`, `notice_required`, `not_installed`, `version_unsupported` |
| 토큰 교환 전(oauth) | `state`·경로·일회성, 교환 주소가 `Bind.token_url`, redirect URI 일치 | 교환하지 않고 폐기 |
| 매 추론 전 | 어댑터 유무, Route 켜짐(차단 스위치), 고지 문안 버전(없거나 낡았으면 `policy_blocked`, 고지 정보를 함께 돌려준다), 인증 상태(`logged_out`·`expired` 는 `auth_required`, `not_installed` 는 `cli_missing`). `unknown`·`expiring`·`logging_in` 이면 막지 않는다. 등급이 요구하는 능력, oauth 면 추론 주소가 `Bind.inference_origins` 안인가는 해당 어댑터(B3a)와 전송 계층이 본다 | 2.3절 분류 |

- playground(36f)의 경로 지정도 "매 추론 전" Gate 를 똑같이 지난다. 매니페스트 `selectable=False` 인 Route 는 경로를 지정한 질의에서만 쓸 수 있고 활성 경로로는 고를 수 없다(A-17, 현재 매니페스트에는 그런 Route 가 없다). 활성 선택(경로를 지정하지 않은 질의)일 때만 runtime 이 매니페스트 `selectable` 을 추가로 보고 거짓이면 `policy_blocked`(원인 `not_eligible`)로 막는다. 어댑터가 없는 Route 는 어느 길로도 막힌다 `[관찰 runtime.resolve]`.

### 2.5 모델 단계와 제공자 실시간 해석

**모델 id 는 코드에 두지 않는다.** 제공자는 일정마다 새 모델을 내고 구형은 내린다. 서비스가 모델 id 를 목록으로 갖고 있으면 낡아서 연결이 안 되거나 예외가 난다. 그래서 설정·API·화면·캐시 입력이 말하는 것은 **단계**이고, 실제 모델은 질의를 보낼 때 제공자가 주는 값으로 정한다. 결정이 어긋나도(목록을 못 받음, 단계에 맞는 모델 없음) 예외나 연결 실패가 아니라 **모델 인자 없이 제공자 기본으로 실행**한다.

단계는 모든 Route 에 같다(`wask/connect/model_tiers.py` `TIERS`, `models.py` 가 선택지로 낸다).

| 단계 id | 화면 | `class` | 뜻 |
|---|---|---|---|
| `default` | 기본 | `cli_default` | Route 마다 규칙 표가 정한다(`Rule.default_tier`·`service_default`). `claude.cli` 는 서비스 `--model` 값(기본 `haiku` 별칭), `codex.cli`·`gemini.agy`·`claude.oauth`·`openai.siwc` 는 라이트 단계를 따른다(codex·agy 는 깊이 `low` 까지 같고, `openai.siwc` 는 모델만 라이트(luna)이며 깊이 기본은 정하지 않는다). 풀지 못하면 모델 인자 없이 제공자 기본으로 실행한다(모델이 필수인 Route 는 아래 `unresolved`) |
| `light` | 라이트 | `fast` | 가볍고 빠른 쪽 |
| `medium` | 미디엄 | `standard` | 보통 |
| `high` | 하이 | `deep` | 깊은 쪽 |

기본 단계가 선택이 없을 때의 값이다. 하네스의 tier(`deep`, `fast`, `salvage`, `verify`)와 다른 축이고 **고른 단계 하나를 서비스가 부르는 모든 tier(deep, fast, salvage)에 쓴다**(A-10. verify 는 서비스가 부르지 않는다, A-35). P5a 설정의 `tiers`(tier 별 제공자·모델)는 이 문서의 화면이 쓰지 않는다. `tiers` 가 비어 있지 않으면 runtime 은 무시하고 활성 행에 "고급 설정의 tier 별 지정은 아직 반영하지 않습니다"를 보인다.

**해석 규칙은 데이터 표 하나다**(`model_tiers.RULES`). 코드 분기는 규칙의 종류(별칭형, 목록형)와 목록을 받는 길(읽기 전용 명령, API)만 가른다. 모든 Route 가 이 표를 쓰고 코드에 모델 id 가 있는 Route 는 없다.

| Route | 종류 | 단계 → 모델 | 근거 |
|---|---|---|---|
| `claude.cli` | 별칭형 | `light`=`haiku`, `medium`=`sonnet`, `high`=`opus` 별칭. 조회하지 않는다. 기본 단계는 서비스 `--model` | claude CLI 의 `--model` 별칭은 항상 최신 모델로 풀린다(도움말) `[관찰]` |
| `codex.cli` | 목록형 | `codex debug models` 의 `visibility` 가 `list` 인 항목. slug `gpt-<버전>-<계열>` 에서 계열 `luna`=`light`, `sol`=`medium`, `astra`=`high`. **기본 단계는 라이트를 따른다**(`default_tier`): 지금 목록에서 `gpt-6-luna` 에 깊이 `low`(아래 추론 깊이 절). 목록을 받기 전이나 `luna` 가 없으면 모델·깊이 인자 없이(codex 내장 기본) 실행한다 | 읽기 전용 명령, 로그인·모델 호출 없음 `[관찰]`. 기본 단계 근거 `[관찰 tiercmp, 12문항, 사용자 지시 2026-12-09: claude 기본과 같은 추론 정도·시간]`: 모델 인자 없음 acc 80.3·speed 62·p90 30.6초, `-m gpt-6-luna -c model_reasoning_effort="low"` acc 85.2·speed 73·p90 23.1초. 같은 계열이 버전만 달리 여러 개 남아 있다(구형 포함) `[관찰]`. `terra` 계열과 표에 없는 계열은 어느 단계에도 넣지 않는다 |
| `gemini.agy` | 목록형 | `agy models` 의 `<id>\t<표시명>` 줄. id `gemini-<버전>-<계열>-<깊이>`: **계열이 모델 크기**이고 접미사 `low`·`medium`·`high`·`xhigh` 는 **추론 깊이**다(아래 추론 깊이 절). 단계 → 계열은 `RULES["gemini.agy"].tier_groups`(가벼움 `hydrogen`, 보통·높음 `neon`), 깊이 기본은 `tier_efforts`(가벼움·보통 `low`, 높음 `high` 없으면 `medium`)다. **기본 단계는 가벼움을 따른다**(`default_tier`). 지금 목록에서 기본·가벼움 `gemini-4-hydrogen-low`, 보통 `gemini-4-neon-low`, 높음 `gemini-4-neon-high` 로 크기·깊이가 단조로 오른다. 제공자 기본(`Gemini 4 Neon (High)`)은 높음 단계를 고를 때만 쓴다(사용자 결정 2026-12-09: claude·codex 기본과 같은 자리). 단계의 계열·깊이가 목록에 없으면 가벼운 쪽으로 푼다(단계 표 순서의 계열, 그다음 목록 순서의 계열에서 기본 단계 깊이 `low`). 목록이 없어 풀지 못하면 모델 인자 없이 `--effort low` 로 실행하고(`agy_cli.FALLBACK_EFFORT`) 화면에는 "제공자 기본 모델의 낮은 깊이"(`Rule.fallback_label`)로 보인다. 계열이 하나뿐이면 모든 단계가 그 계열이다 | 읽기 전용 명령 `[관찰 agy 1.5.26]`. 진행 안내("Fetching available models...")는 stderr 로 나온다 `[관찰]`. 지금 목록의 계열은 `neon`·`carbon`·`hydrogen` 셋이고 버전 없는 `gemini-pro-orchestrator*` 항목과 Claude 항목은 id 꼴이 달라 무시한다 `[관찰]`. 계열의 크기는 제공자가 밝히지 않아 같은 질문 묶음의 시간·생각 토큰으로 정했다(`hydrogen` 이 가장 빠르다. `carbon` 은 근거가 없어 표에 넣지 않았다) `[미검증]` |
| `claude.oauth` | API 목록형 | Anthropic Models API(`GET /v1/models`) 응답의 `data[]`(`id`, `display_name`, `created_at`). id `claude-<계열>-<버전>[-<날짜>]` 또는 `claude-<버전>-<계열>[-<날짜>]` 에서 계열 `haiku`=`light`, `sonnet`=`medium`, `opus`=`high`. 표에 없는 계열(예: `fable`)은 어느 단계에도 넣지 않는다. 같은 계열 중 **`created_at` 이 가장 늦은 것**(어느 한쪽이라도 없거나 같으면 id 의 버전 숫자가 가장 높은 것). 기본 단계는 라이트 단계를 따른다 | 목록 요청은 인증 공급자의 `list_models(timeout)` 이 저장된 자격 증명으로 보내고 응답 본문만 돌려준다(토큰은 이 조회기 밖으로 나오지 않고 로그·예외 문구·캐시 파일에 남지 않는다). 이 빌드는 어댑터가 없어(`routes.ADAPTERS` False) 조회를 시도하지 않고 `unresolved` 로 둔다. 응답 필드 이름과 페이지 한도(`limit`), 구독 OAuth 토큰으로 이 요청이 허용되는지와 쓸 수 있는 모델은 `[미검증]`(K-04, 아침 O2 에서 확인) |

목록형의 고르기(`model_tiers.pick`, 접미사형은 `pick_suffix`): 같은 단계에 대응하는 항목 중 **가장 최신**을 고른다. 항목에 출시 시각(`created_at`)이 있는 Route(`claude.oauth`)는 둘 다 시각이 있고 다르면 늦은 것, 아니면 **버전이 가장 높은 것**(숫자 비교, `6.2` > `6.1` > `6`)이고, 모두 같으면 목록에서 먼저 나온 것이다. 숨김 항목, 표에 없는 계열, id 모양이 다른 줄은 무시한다. 새 버전이 나오면 표를 고치지 않아도 자동으로 고르고, 구형만 남으면 남은 것 중 최신을 고른다. **계열→단계 표**(`RULES[...].group_tiers`)는 제공자가 새 계열을 낼 때만 한 줄 고친다(`[미검증]`: 계열이 실제로 가볍다·깊다는 품질 차이는 호출로 확인하지 않았다. 이름과 제공자 설명 문구에서 정했다).

**조회·저장**(`wask/connect/model_directory.py` `ModelDirectory`):

- 목록 명령 실행은 그 Route 인증 공급자의 찾기·생성 규칙을 그대로 쓴다(`.cmd` 설치 거부, 인증 변수를 뺀 자식 환경, Job Object, 명령줄 상한). 창을 만들지 않고 시간 제한 10초, 출력 4MB 상한이다(codex 목록은 안내문이 길어 800KB 가 넘는다 `[관찰]`). 실패(CLI 없음, 시간 초과, 큰 출력, 파싱 불가)는 마지막 성공 값을 그대로 둔다.
- 유효 기간(TTL)은 6시간이고, 실패 직후 60초는 다시 부르지 않는다. 메모리와 쓰기 위치의 `ask/model_cache.json`(`settings.json` 옆)에 모델 id·표시명·출시 시각(있으면)·조회 시각만 저장한다(비밀 없음, 임시 파일 뒤 교체로 원자적 쓰기, 깨진 파일은 무시하고 지우지 않는다).
- **질의 경로는 기다리지 않는다.** 질의·`GET /api/providers` 는 메모리 값만 읽고, 값이 없거나 TTL 이 지났으면 백그라운드 스레드로 갱신을 예약한다(Route 당 하나, 단일 비행). 서비스 시작 때도 백그라운드로 한 번 받는다(`start_background_checks`; 차단한 Route 와 어댑터 없는 Route 는 부르지 않는다). 사용자의 명시 동작만 동기 조회를 한 번 한다: 처음 고를 때(`select`, 받은 목록이 없을 때만)와 `연결 확인`(`check`).
- 해석 결과 `resolved = {model, label, source, stale}`(`GET /api/providers` 의 모델 행은 그 단계에서 실행 인자로 걸리는 깊이 `effort` 도 준다. 걸지 않으면 `null`. 화면은 모델 이름 뒤에 깊이 이름을 붙인다, 예: `GPT-6-Luna · 낮음`): `source` 는 `alias`(별칭), `live`(이 프로세스가 받은 목록, 유효 기간 안), `cache`(이전에 받은 목록: 저장 파일이거나 유효 기간이 지났다), `fallback`(해석하지 못해 모델 인자 없음), `default`(기본 단계), `unresolved`(모델 인자가 필수인 Route 가 풀지 못했다. 아래). `stale` 은 목록을 새로 받지 못했다(유효 기간이 지났거나 마지막 조회가 실패)는 뜻이다.

**연결**: `models.models_for/default_model/valid_model/view` 는 단계 id 기준이다. `runtime._model_for` 는 고른 단계(기억된 값, 없으면 `default`)를 돌려주고 `runtime.resolve` 가 `ModelDirectory` 로 구체 모델을 풀어 `Resolved.model`(구체 id, 해석 못 하면 `None`)·`Resolved.tier`·`Resolved.resolution` 에 넣는다. 실행기·어댑터 계약은 그대로다(`req.model` 은 문자열 또는 `None`, 어댑터는 `None` 이면 `-m`·`--model` 을 붙이지 않는다). `options.model`(playground)과 `POST /api/providers/select` 의 `model` 은 단계 id 를 받고, `claude.cli` 는 예전 별칭 `haiku`·`sonnet`·`opus` 도 받아 단계로 옮긴다. 답 캐시 서명의 모델 자리는 **해석된 모델 id** 이고(`claude.cli` 기본은 현행 `claude_cli|haiku` 그대로), 목록형 Route 에서 해석하지 못했으면 `~default` 다(단계 이름이 아니다). 실제로 건 깊이는 `+<깊이>` 로 덧붙는다(`codex.cli` 기본은 `gpt-6-luna+low`). 제공자가 새 모델을 내면 서명이 바뀌어 옛 모델이 만든 답을 재사용하지 않는다.

**모델이 필수인 Route(`claude.oauth`)는 폴백이 다르다.** Messages API 는 `model` 이 필수라 "모델 인자 없이 실행"이 불가능하다(`Rule.requires_model`). 단계를 모델로 풀지 못하면(어댑터 없음, 목록을 받지 못함, 그 단계에 맞는 계열이 없음) 예외를 내지 않고 질의를 실행하지 않는다.

- 선택은 된다(선택 시점 Gate 는 단계 id 만 본다). 경로 카드에서는 그 단계의 해석 상태가 `unresolved`(화면 "확인 전")다.
- `runtime._infer_gate` 가 매 추론 전 Gate 통과 뒤에 해석 여부를 본다: 해석하지 못했으면 `model_unresolved`(새 질의 오류 분류, `errors.MODEL_UNRESOLVED`, salvage 건너뜀)이고 그 질의는 `ok=False` 와 이 분류로 끝난다(`adapter_missing` 거부와 같은 방식). playground 의 경로 지정은 409 `model_unresolved`, `readiness()` 의 그 경로 `reason` 도 같은 값이다.
- 활성 경로이면 준비 상태 `setup` 의 사유도 `model_unresolved` 다(로그인·고지 사유가 있으면 그것이 먼저). 목록을 받으면(백그라운드, 시작 때, `연결 확인`) 저절로 풀린다. 어댑터가 없는 동안은 `adapter_missing` 이 먼저이고 조회는 시도하지 않는다.
- 제공자 쪽 목록 요청은 `BaseAuth.list_models(timeout) -> str | None`(기본 `None`) 로 주입한다. 인증 정보는 그 공급자의 기존 규칙(vault)을 따르고 이 계약은 토큰을 받거나 돌려주지 않는다.

예전에 저장된 모델 값(`claude.cli` 의 `haiku`·`sonnet`·`opus`, `gemini-*` 의 모델 id, `codex.cli` 의 `null`)은 읽을 때 옮기고(`selection.lenient`), 옮길 수 없는 값은 그 Route 의 기억을 버려 기본 단계로 돌아간다. `gemini-*` 모델 id 는 크기 `default` 와 그 id 접미사가 가리키는 추론 깊이로 옮긴다(따로 적은 깊이가 있으면 그것이 우선). 쓰기 경로(`selection.normalize`)는 단계 id 와 깊이 id 만 받는다.

#### 추론 깊이(두 번째 축)

모델 선택에는 서로 독립인 두 축이 있다. ① **모델 단계(크기)** `default`·`light`·`medium`·`high` 는 위 규칙대로 모델을 고른다. ② **추론 깊이** `default`·`low`·`medium`·`high`·`xhigh`(화면 "기본·낮음·중간·높음·최고")는 같은 모델이 얼마나 오래 생각하는지다. 깊이는 제공자마다 지원하는 값이 다르고, 선택지는 그 Route 가 지원하는 깊이만 낸다(`models.efforts_for`, 규칙 표의 `Rule.efforts`). 깊이 `default` 는 그 단계의 기본 깊이(`Rule.tier_efforts`, 기본 단계는 `default_tier` 의 것)를 쓰고, 표에 없으면 아무것도 덮어쓰지 않는다(제공자 기본). 걸 수 없는 깊이(그 모델이 지원하지 않음, 목록을 모름)는 예외 없이 덮어쓰지 않고 해석 상태가 `fallback` 이다.

| Route | 깊이를 거는 방법(`Rule.effort_mode`) | 선택지 | 근거 |
|---|---|---|---|
| `codex.cli` | `param`: 실행 인자 `-c model_reasoning_effort="<값>"` | `low`·`medium`·`high`·`xhigh`. 허용 값은 **고른 모델의 `supported_reasoning_levels`**(`codex debug models`)와의 교집합이다. 모델을 풀지 못했으면 목록의 모든 모델이 공통으로 지원하는 값만. 지원하지 않거나 목록이 깊이를 주지 않았으면 덮어쓰지 않는다. 깊이 `default` 는 기본·라이트 단계에서 `low`(`tier_efforts`, 고른 모델이 `low` 를 지원할 때만. 모델을 풀지 못했거나 지원하지 않으면 걸지 않고 `fallback`), 미디엄·하이 단계에서는 덮어쓰지 않는다(모델 기본 깊이) | `codex exec --help` 의 `-c key=value` 와 `codex debug models` 의 `supported_reasoning_levels`·`default_reasoning_level` `[관찰]`. codex 가 `max`·`ultra` 도 내지만 두 번째 축은 `xhigh` 까지만 낸다(규칙 한 줄) |
| `gemini.agy` | `suffix`: 모델 id 의 접미사가 깊이다. 크기(계열)와 깊이(접미사)가 함께 모델 id 를 정한다 | `low`·`medium`·`high`·`xhigh`. 깊이가 `default` 면 단계별 접미사 후보(`Rule.tier_efforts`): 기본·가벼움·보통 `low`, 높음 `high`(없으면 `medium`). 크기 `default` 는 가벼움 단계로 풀리므로 깊이만 골라도 가벼운 계열의 그 깊이가 된다(예: 깊이 `high` → `gemini-4-hydrogen-high`). 단계의 계열에 그 깊이가 없으면 가벼운 쪽 계열의 같은 깊이, 그래도 없으면 fallback(모델 인자 없이 `--effort low`) | `agy --help` 에 `--effort`(low·medium·high·xhigh·max)와 `--model` 이 있다. `--model` 없이 `--effort low` 를 주면 기본 모델의 같은 계열 low 깊이(`Gemini 4 Neon (Low)`)로 돈다 `[관찰 agy 1.5.26, cli.log]`. 서비스는 모델을 풀었으면 `--model` 의 id 접미사로 깊이까지 고르고, 풀지 못했을 때만 `--effort low` 를 붙인다(제공자 기본 Neon High 로 두지 않는다) |
| `claude.oauth` | 없음 | (비어 있음) | Messages API 의 깊이 설정 방식과 구독 토큰에서의 허용 여부는 `[미검증]`(K-04) |
| `claude.cli` | `param`: CLI `--effort <값>`(실행 인자 맨 끝) | `low`·`medium`·`high`·`xhigh`. 별칭형이라 목록이 없어 모델별 지원 여부는 확인하지 못하고 고른 값을 그대로 건다. 깊이를 건 질의는 스트리밍 경로로 간다 | `claude --help` 의 `--effort <level>`(low, medium, high, xhigh, max) `[관찰]`. 두 번째 축은 `max` 를 내지 않는다. 별칭(`haiku` 등)이 `--effort` 를 받아들이는지는 호출하지 않아 `[미검증]` |

- 설정은 `selection.efforts[route]` 로 기억한다(없으면 `default`). 옛 파일처럼 `efforts` 가 없거나 비어 있으면 모든 Route 가 `default` 다.
- 해석 결과 `EffortResolution = {value, source, stale}`: `value` 는 실제로 건 깊이(덮어쓰지 않으면 `null`), `source` 는 `default`(덮어쓰지 않음)·`live`·`cache`(받은 목록으로 확인해 걸었다)·`fallback`(요청했지만 걸 수 없다). `GET /api/providers` 의 각 깊이 `efforts[].resolved` 와 `Resolved.effort_resolution` 이 이 값이다.
- **답 캐시 서명**: 모델 자리 뒤에 깊이를 실제로 건 질의만 `+<깊이>` 를 덧붙인다(예: `gpt-6.2-astra+xhigh`). 깊이가 `default` 이거나 걸지 못했으면(`fallback`) 이전 서명 그대로다(이전 캐시를 유지한다). `agy` 는 모델 id 에 깊이가 들어 있지만 같은 규칙으로 덧붙인다.
- 실행기에는 `param` 형 Route 에서 실제로 걸린 깊이만 넘어간다(`codex_cli.CodexCliExecutor(effort=...)`, `claude_cli.ClaudeCliExecutor(effort=...)`, `RunRequest` 는 바꾸지 않는다). 깊이가 없으면 호출 모양도 이전과 같다: `claude_cli.build_argv(req, effort=None)` 의 argv 는 이전과 바이트까지 같다(argv 골든 불변). `claude_runner.ask`·`ask_stream` 의 `effort` 인자는 Claude CLI 실행기를 만들 때만 쓰고 주입한 실행기는 자기 깊이를 가진다.

### 2.6 설정 스키마

P5a 의 `settings.json`(schema 1) `[관찰 366a9e2 settings_store.py]` 에 아래를 더한다. 스키마 번호는 올리지 않는다(알 수 없는 최상위 키 보존 규칙이 있어 이전 판과 공존한다).

```json
{
  "schema": 1, "rev": 7, "updated_at": 1796300000,
  "default_provider": "claude",
  "selection": {"route": "claude.cli", "models": {"claude.cli": "light", "codex.cli": "high", "claude.oauth": "default"}, "efforts": {"codex.cli": "xhigh"}},
  "tiers": {}, "fallback": {"enabled": false, "provider": null}, "limits": {"daily_usd": null, "daily_tokens": null},
  "ack": {
    "notice":   {"claude.oauth": {"version": "36e-risk-1", "at": 1796300000}},
    "transfer": {"openai": {"version": "36d-7.2-1", "at": 1796300000}}
  }
}
```

- `selection.route`: Route id 또는 `null`. `selection.models`: Route id → 그 Route 의 모델 단계 id(`default`·`light`·`medium`·`high`. 경로를 바꿨다가 돌아와도 고른 단계를 기억한다. 구체 모델은 2.5절 대로 질의 때 푼다). `selection.efforts`: Route id → 추론 깊이 id(`default`·`low`·`medium`·`high`·`xhigh` 중 그 Route 가 지원하는 값. `default` 는 적지 않고, 모두 `default` 면 키를 두지 않는다).
- `default_provider` 는 선택 API 가 `Route.settings_provider` 로 함께 쓴다(P5a 의 `KNOWN_PROVIDERS` 를 바꾸지 않는다).
- `ack.notice.<route>`: 선택 전에 받는 위험 고지 확인(`claude.oauth`). `ack.transfer.<provider>`: Claude 가 아닌 회사로 질의가 간다는 외부 전송 고지(22 3.4, 36d 7절). 키 이름 규칙 `^[a-z]+(\.[a-z]+)?$`.
- 비밀은 없다. 계정 핸들도 넣지 않는다(oauth 의 계정 핸들은 vault 레코드에만).

`settings_store.py` 변경(B1, P5a 병합 뒤, 이 파일을 고치는 묶음은 B1 하나):

| 위치 | 변경 |
|---|---|
| `KNOWN_KEYS`, `defaults()` | `"selection"` 추가, 기본값 `{"route": None, "models": {}}` |
| `SettingsStore.__init__` | `validators: dict[str, Callable] | None` 인자. 키 이름 → 정규화 함수. 저장소는 connect 를 import 하지 않는다(서비스가 주입) |
| `_validate_known` | `selection` 이 있으면 `validators["selection"]` 로 검사. 검증기가 없으면 저장된 값과 같을 때만 받는다 |
| 새 메서드 `set_ack(group, key, version)` | `ack.<group>.<key> = {version, at}` 를 한 번의 원자적 쓰기로 넣고 `rev+1`. `put()` 의 "ack 는 읽기 전용" 규칙은 그대로 |
| 새 메서드 `update(rev, changes)` | 선택 API 가 `selection` 과 `default_provider` 를 한 번에 바꾸는 얇은 래퍼(`put` 과 같은 검사와 rev 충돌) |

`PUT /api/settings` 로는 `selection` 을 바꿀 수 없다(같은 값만 받는다). 선택을 쓰는 함수는 `ConnectRuntime.select` 하나이고(→ `selection.apply`, Gate 의 선택 시점 검사가 한 곳, A-30) 호출하는 입구는 둘이다: 대시보드 `POST /api/providers/select` 와 게임 안 `SEL set` 프레임([36i](36i-addon-model-select.md), 계약 11 의 47절). 게임 입구는 연결된 구독 안에서 구독만 고르고(모델 단계는 그 구독의 기억된 단계 그대로이며 바꾸려는 요청은 `tier_locked` 로 거부한다. 추론 깊이·로그인·고지 확인·차단도 못 한다) `refresh=False` 로 프레임 읽기 스레드를 막지 않으며 감사 줄 `game_select` 를 남긴다.

### 2.7 질의 경로 반영

`AskService` 는 질의 접수 때 `ConnectRuntime.snapshot()` 으로 그 질의의 경로·모델·서명·ask 함수를 잡는다(`_snapshot_route`). 연결 계층이 없는 실행(시험)은 시작 때 정한 고정 `cache_route`·`ask_fn` 으로 만든 정적 `Resolved`(`route=None`)를 쓴다 `[관찰 service.py:1762-1769]`.

```python
# wask/connect/runtime.py (B1)
@dataclass(frozen=True)
class Resolved:
    route: Route | None         # None: 연결 계층 없이 서비스가 만든 정적 스냅샷
    model: str | None           # 단계를 푼 구체 모델(별칭 포함). 해석 못 하면 None(모델 인자 없음)
    cache_route: str            # service.cache_route(cache_id, 해석한 모델 또는 "~default") 결과. 답 캐시 조회·저장에 그대로 쓴다
    ask_fn: Callable            # claude_runner.ask 와 같은 키워드를 받는 함수(서비스의 _accepts 검사를 그대로 통과)
    gate: GateResult | None
    tier: str | None = None             # 고른 모델 단계(정적 스냅샷은 None)
    resolution: dict | None = None      # {model, label, source, stale}. playground 트레이스 요약의 tier·model_source

class ConnectRuntime:
    def __init__(self, settings=None, paths=None, *, cache_route, defaults=RunDefaults(), clock=..., environ=None,
                 src_dir=None, fake_ask=None, status=None, auth_context=None, runner=None, model_dir=None): ...
    def resolve(self, route: str | None = None, model=_UNSET) -> Resolved: ...   # model 은 단계 id. 없는 Route 는 ConnectError 404 unknown_route, 선택지 밖 모델은 422 invalid
    def snapshot(self) -> Resolved: ...            # resolve() 를 활성 선택으로. 선택이 없으면 claude.cli(A-04). 예외가 나면 실행하지 않는 거부 스냅샷(policy_blocked)
    def tool_host_factory(self, servers): ...      # claude.oauth 실행기가 받는 도구 호스트 훅(B3b)
    def providers_view(self) -> dict: ...          # GET /api/providers 응답(캐시만 읽는다)
    def state_summary(self) -> dict: ...           # /api/state 의 connect 요약
```

서비스 쪽 변경(B1, `service.py`, 모두 `EPOCH_SERVICE_NAMES` 밖):

| 위치 | 변경 |
|---|---|
| `class Job` | 필드 `route: Resolved | None`. `Job.route` 가 None 이면(Job 을 직접 만드는 입구) `_job_route(job)` 가 **부를 때마다** 새 `_snapshot_route()` 를 잡는다. 그런 Job 에는 접수 시점 고정이 걸리지 않는다(A-43, 36f P-24) `[관찰 service.py:1767-1769]` |
| `AskService.__init__` | `router: ConnectRuntime | None = None` 인자. 없으면 지금처럼 고정 `cache_route`·`ask_fn` 으로 만든 정적 `Resolved` 를 쓴다(기존 시험과 `--fake` 그대로) |
| `AskService.on_q` | 캐시 조회 전에 `route = router.snapshot()` 을 잡고 `Job(..., route=route)`. 조회 서명은 `route.cache_route` |
| `AskService._work`, `_tier_thread`, `_on_tier`, `_salvage` | `self.ask_fn(job.q, …)` → `job.route.ask_fn(job.q, …)`, `self.cache_route` → `job.route.cache_route`. 호출 순서와 조립은 바꾸지 않는다(`CACHE_SCHEMA` 주석의 조건) |
| `AskService._salvage` 첫머리 | `error_kind` 가 salvage 금지 집합이면 바로 `None`(2.3절) |
| `AskService.state` | `"connect": router.state_summary()`(`{route, ready, reason}`) |
| `_serve` | `ConnectRuntime` 을 만들어 `AskService(router=…)` 와 `dashboard_server.start(connect=…)` 에 넘긴다. 지금 `_serve` 안의 `ask_fn` 클로저는 `connect/runtime.py` 의 `claude.cli` ask 함수로 옮긴다 |
| `EPOCH_EXCLUDED` | 새 모듈 전부(6.2절 표)를 B1 이 한 번에 넣는다 |

실행기 주입(B1, epoch 재료 파일을 고치는 **유일한 커밋**):

| 파일 | 변경 |
|---|---|
| `claude_runner.py` `ask`, `ask_stream` | 키워드 `executor=None` 을 더한다. `None` 이면 지금처럼 `ClaudeCliExecutor(...)` 를 만든다. 넘어오면 그것을 쓴다 |
| `claude_runner.py` `ask_stream` | `executor.caps.web == "none"` 이면 `req.tools` 에서 `WebSearch`·`WebFetch` 를 빼고 `req.system` **끝**에 `WEB_OFF_PROMPT` 를 붙인다(36a 6절). `caps.partial` 이 False 면 워치독 모델 멈춤 한도를 60초로 늘린다 |
| `prompts.py` | 새 상수 `WEB_OFF_PROMPT`(접미, 바이트 고정). `SYSTEM_PROMPT` 는 그대로 |

- 모델을 부르는 길이 `ask_fn` 하나뿐인지 확인했다 `[관찰 a88c39d]`: 서비스의 deep·fast·salvage 는 모두 `self.ask_fn(...)` 을 지나고(1822, 2598, 2844행), `claude_runner.verify_answers`·`build_verify_cmd`(verify tier)는 서비스·`memory.py`·`persona.py`·`wowdb.py` 어디에서도 부르지 않는다. 패키지 안에서 `claude` 실행 파일을 직접 찾는 곳은 `cli.py` 의 `wask doctor`(`shutil.which`, 모델 호출 없음)뿐이다. 그래서 질의별 스냅샷만으로 "한 질의는 한 회사"(36b 8절)가 지켜진다. 이후 서비스가 verify 를 부르게 되면 같은 `Resolved.ask_fn` 을 지나게 하고, 비 Claude 경로에서는 끈다(A-35).
- 자식 환경(인증 변수 제거)과 Job Object 는 **이 커밋에 넣지 않는다.** `claude_runner.ask` 가 이미 받는 `popen`·`runner` 주입점으로 runtime 이 감싼 함수를 넘긴다(B2). `executors/claude_cli.py` 의 바이트는 바꾸지 않는다.
- runtime 의 비 Claude 경로 ask 함수는 늘 스트리밍 경로(`on_event` 를 준다)로 부른다. 비스트리밍 `ask()` 분기(`runner=subprocess.run`)는 `claude.cli` 에만 남는다.
- 새 실행기는 `RunResult.extras` 에 `timing`(dict)과 `estimate`(`cost_usd`, `turns`, `usage`)를 반드시 채운다. `ask_stream` 이 두 키를 읽는다 `[관찰 claude_runner.py:856]`.

### 2.8 앵커와 답 캐시 영향

| 앵커 | 값 | 이 설계에서 |
|---|---|---|
| `SYSTEM_PROMPT` sha12 | `62daab772287` | 그대로. 새 접미는 별도 상수 |
| `EPOCH_SERVICE_NAMES` 본문 해시 | `39dd3875000d451e` | `_on_lines` 가 근거를 본문 있는 도구 결과 수로 센다(G2). B1 의 `service.py` 변경은 24개 이름 밖이다 |
| `CACHE_SCHEMA` | 3 | 서명 모양(`경로|모델|cache_sig`)은 그대로다. `_work` 가 근거 없는 답의 신뢰도 강등을 캐시 저장 전에 해서(적중 답도 처음 보낸 답과 같은 conf) 저장 전 조립 순서가 바뀌어 올렸다 |
| 답 캐시 epoch(DB·위키 제외 재료) | `e0684fc534b8` | **에포크 묶음(도구 서버 하드닝, claude.cli 추론 깊이, 퀘스트 답 골격·report 채움, 퀘스트 소제목 정규화, 캐시 저장 전 신뢰도 강등과 `CACHE_SCHEMA` 3, 본문 없는 도구 결과를 근거로 세지 않는 강등(G2))이 정한 값이다.** 고친 파일이 모두 `EPOCH_FILES` 에 있기 때문이다. 이후 모든 커밋에서 그대로여야 하고 이후 묶음의 수용 기준에 이 값을 쓴다. `docs/11` 45절 릴리스 메모에 같은 값이 있다. 이 값으로 처음 실행하면 답 캐시가 한 번 비워진다 `[관찰]` |
| `claude.cli` 서명 | `claude_cli|haiku|…` | 선택 없음(기본 단계)이면 그대로. 모델 자리는 해석한 모델이고 목록형 Route 의 해석 못 한 값은 `~default`(2.5절) |

- epoch 를 지키는 대안은 `ask_stream` 을 새 모듈에 복제하는 것뿐인데, 하네스 로직을 두 벌로 만들어 결정 5 를 어긴다. 기각한다(A-01).
- 새 경로의 어댑터 파일은 전역 `EPOCH_FILES` 에 넣지 않는다(넣으면 그 파일을 고칠 때마다 모든 경로의 캐시가 비워진다). 대신 그 Route 의 `cache_id` 에 `ROUTE_SIG_FILES` 바이트 해시 8자를 붙여, 어댑터가 바뀌면 그 경로의 답만 무효가 되게 한다(A-03). `EPOCH_EXCLUDED` 의 이유 칸에 "경로 서명 재료(ROUTE_SIG_FILES)"라고 적는다.
- 경로를 바꾸면 다른 경로의 답 캐시는 쓰이지 않는다(서명이 다르다). 지우지는 않는다(TTL 로 사라진다).

## 3. Claude OAuth 경로 (`claude.oauth`)

**구현 상태.** B3b(전송 계층 `anthropic_messages.py`, `loop.py` 의 `ToolLoop`·`LoopExecutor`, `tool_host.py`, `testdata/mock_messages.py`)는 구현돼 있다. B3a 의 공용 엔진(`connect/oauth/{pkce, receive, vault, refresh, adapters}.py`)은 구현돼 있고 지금 쓰는 곳은 `openai.siwc`([36g](36g-direct-oauth-agent.md), `connect/siwc_auth.py`)다. 아래 3.2~3.4절의 흐름(루프백 5분·한 번 받기, DPAPI vault·평문 폴백 없음, 만료 5분 전 갱신·단일 실행·잠금 파일)이 그 엔진에 그대로 있다. `claude_oauth_auth.py` 는 `BaseAuth` 를 잇기만 하고 어댑터 (나)(사례와 같은 방식)는 사용자 판단 전까지 만들지 않는다(`routes.ADAPTERS["claude.oauth"]=False`, A-44). 그래서 이 빌드에서 `claude.oauth` 는 로그인할 수 없다. `LoopExecutor.for_runtime` 은 인증 공급자의 `credential_provider() -> (credentials, refresh)` 와 `rt.tool_host_factory` 가 없으면 `NotImplementedError` 로 거절하고, runtime 은 그 질의를 `unsupported_capability` 로 끝낸다 `[관찰]`.

### 3.1 구성 요소

| 부품 | 파일 | 묶음 |
|---|---|---|
| PKCE 엔진(verifier, S256 challenge, state, 승인 주소 조립) | `wask/connect/oauth/pkce.py` | B3a |
| 코드 받기: 루프백 리스너, 붙여넣기 | `wask/connect/oauth/receive.py` | B3a |
| 어댑터 (가) 공식 등록 경로, (나) 사례와 같은 방식 | `wask/connect/oauth/adapters.py` | B3a(엔진 쪽), B3b(전송 쪽 헤더) |
| vault(DPAPI 파일) | `wask/connect/oauth/vault.py` | B3a |
| 갱신 coordinator | `wask/connect/oauth/refresh.py` | B3a |
| 인증 공급자(상태, 로그인 시작·취소, 로그아웃) | `wask/connect/claude_oauth_auth.py` | B3a |
| Messages 전송 계층 | `wask/executors/anthropic_messages.py` | B3b |
| `ToolLoop`, `LoopExecutor` | `wask/executors/loop.py` | B3b |
| 도구 호스트(MCP 서버 5개 프로세스 안 디스패치) | `wask/tool_host.py` | B3b |
| 모의 인증 서버, 모의 Messages 서버 | `tools/wowf_ask/testdata/mock_oauth.py`, `mock_messages.py` | B3a, B3b |

### 3.2 로그인 흐름

1. FE `로그인` → `POST /api/providers/claude.oauth/login`. Gate(로그인 전): 차단 스위치, DPAPI 사용 가능, 위험 고지 확인(`ack.notice.claude.oauth`).
2. `secrets` 로 `state`, verifier(43~128자)를 만들고 challenge 는 S256.
3. 받기 방식은 어댑터가 정한다(A-13). **루프백**: `127.0.0.1` 의 빈 포트에 리스너를 먼저 띄운다(경로는 어댑터의 `Bind.redirect_path`, 한 번만 받고 5분 뒤 닫는다). **붙여넣기**: 리스너 없이 승인 뒤 화면에 나온 코드를 FE 입력 칸에 붙여 넣는다.
4. 서버가 시스템 브라우저로 승인 주소를 연다(`webbrowser.open`, 앱 창에서 열지 않는다, 36b E4). 응답 202 `{kind:"browser", login_id, receive, expires_at}`.
5. FE 는 `GET …/login/{login_id}` 를 2초 간격으로 읽는다. 상태: `awaiting_browser` → (`awaiting_code`) → `exchanging` → `succeeded` | `failed` | `cancelled` | `timeout`.
6. 콜백(또는 붙여넣은 코드)의 `state`·경로·일회성을 검증하고 Gate(교환 전)를 통과하면 같은 redirect URI 와 verifier 로 토큰을 교환한다. 받은 scope 를 확인한다.
7. vault 에 쓰고 verifier·코드·`state` 는 메모리에서 지운다(36b I7). 화면에는 불투명한 계정 핸들만 간다.
8. 성공하면 상태 캐시를 `logged_in` 으로 바꾸고 SSE `state` 로 FE 에 알린다.

- 취소: `POST …/login/{id}/cancel` 이 리스너를 닫고 흐름을 `cancelled` 로 끝낸다. 재시도는 새 `login` 호출이다(진행 중이면 409 `login_in_progress`, 이전 흐름을 취소하고 다시 부르면 된다).
- 동시에 진행할 수 있는 흐름은 Route 당 하나다. 속도 제한 W7: `login` 은 Route 당 분당 3회.
- 승인 주소, 토큰 주소, 클라이언트 식별자, scope 는 어댑터 상수다. 값은 이 문서에 적지 않고 구현 전에 확인한다(A-14, 구현 전 확인 K-01~K-04).

### 3.3 vault

- 36b 10.1 의 V2(DPAPI 사용자 범위로 암호화한 한 파일, C17 확정)를 그대로 쓴다. 위치는 `<쓰기 위치>/vault/<키 해시>.bin`(설치 환경 `%LOCALAPPDATA%\wask\vault\`, dev 변형은 `wask-dev`). `wask_paths.py` 는 고치지 않고 `paths.write_root / "vault"` 로 계산한다(P5a 가 고친 파일과의 충돌을 피한다).
- 레코드 `{v, route, account, client_kind("a"|"b"), scope, access_token, refresh_token, expires_at, updated_at}`. 임시 파일에 쓰고 `os.replace`.
- DPAPI 를 쓸 수 없으면 `policy_blocked` 이고 평문으로 내려가지 않는다.
- 로그아웃(`POST …/logout`): 어댑터에 폐기 주소가 있으면 부르고(실패해도 계속), 그 Route 의 vault 레코드와 잠금 파일을 지운다. 결과 `{revoked: true|false|null, deleted: true}`. 다른 Route 의 레코드와 설정의 `selection`·`ack` 은 건드리지 않는다(A-15).
- 마스킹(36b 10.4): 진단 로그 필드는 질의 ID, Route id, 지연, 오류 분류뿐. HTTP 헤더·본문, 콜백 쿼리, 코드는 기록하지 않는다. 로그 기록기의 패턴 마스킹은 기존 것을 쓴다.

### 3.4 갱신 coordinator

36b 10.2 그대로다: 만료 5분 전부터 갱신 대상, 프로세스 안 계정별 단일 실행, vault 옆 잠금 파일(`msvcrt.locking`)로 프로세스 사이 직렬화, 잠금 뒤 다시 읽기, 버전 비교 후 교체(CAS), `invalid_grant` 는 `expired` 로 보내고 되풀이하지 않는다. 추론 401 이면 한 번 갱신 후 재시도하고, 그래도 401 이면 `auth_required` 다.

### 3.5 전송 계층: 표준 라이브러리로 한다

docs/33 7.1 의 기준으로 `anthropic` 패키지를 평가했다.

| 기준 | `anthropic` 패키지 | 표준 라이브러리(`http.client`, `json`, `ssl`) |
|---|---|---|
| 이유 | 요청 조립·재시도·스트림 파싱을 준다 | Messages 호출은 JSON POST 하나다. 어댑터 (나)는 헤더를 직접 다뤄야 해서 SDK 의 이점이 작다 |
| Windows 설치 | 본체는 순수 Python. 따라오는 의존(`httpx`, `pydantic`·`pydantic-core`, `jiter`, `anyio`, `distro` 등)에 컴파일 휠이 섞인다 `[미검증: 버전별 휠]` | 추가 없음 |
| 라이선스 | MIT 와 BSD·MIT 계열 `[미검증: 의존 전부]` | 해당 없음 |
| 폴백 | 이 경로에만 필요해 지연 import 로 둘 수 있다 | 해당 없음 |
| 크기·시작 시간 | `pydantic` import 비용이 서비스에 얹힌다 `[추정]` | 없음 |
| 시험 | 모의 서버 주소로 바꿀 수 있다 | 모의 서버 주소로 바꾸기 쉽고 요청 바이트를 그대로 단언할 수 있다 |

**권고: 표준 라이브러리.** 첫 구현은 **비스트리밍**(`stream:false`) 호출이다. 그래서 `claude.oauth` 의 `caps.partial=False` 이고 줄 먼저 쓰기는 꺼진다(워치독 모델 한도 60초). 스트리밍이 필요해지면 36b 9.2 대로 직접 SSE 파서를 쓰고, 불안정하면 `httpx` 를 7.1 기준으로 더한다(A-12).

전송 계층의 책임:

- `ModelTransport.create(messages, system, tools, model, max_tokens, tool_choice) -> ModelReply(content_blocks, stop_reason, usage)`.
- 인증은 runtime 이 주입하는 credential provider 로만 받는다: `credentials() -> dict`(요청마다 부르고 인증·API 버전 같은 헤더 이름 → 값, 예외면 `auth_required`)와 선택 `refresh() -> bool`(401 뒤 한 번 부르고 참이면 다시 받아 보낸다). 전송 계층은 헤더 값을 정하지 않고 요청 조건 상수(헤더 값, 접두 문구)를 두지 않는다. 헤더에 줄바꿈·제어 문자가 있으면 보내지 않는다(`auth_header_invalid`).
- 401 처리, 허용한 출처(`allowed_origins`, `Bind.inference_origins` 에 해당) 밖 주소 거부, 리다이렉트 미추종(36b E3). 429 는 재시도하지 않고 `rate_limited`, 5xx 는 짧게 쉬고 한 번 더, 응답 전 연결 실패는 한 번 더 보낸 뒤 `transient_network`. TLS 인증서·호스트 이름 검증을 켜고 `SSLKEYLOGFILE` 을 따르지 않는다 `[관찰]`.
- 프롬프트 접두 캐시: 시스템 블록과 마지막 도구 정의에 캐시 표식을 단다 `[설계 판단]`. 적중률은 `usage` 의 캐시 토큰으로 관찰한다.
- 어댑터 (나)가 요구하는 앞쪽 시스템 블록은 어댑터가 정해 주입하는 값이고 전송 계층은 모른다. `RunRequest.system` 바이트는 바꾸지 않는다(36a 9절 3항의 예외는 36b 13절 표에 이미 적혀 있다). 그 문구는 문서에 적지 않는다. 이 빌드에는 어댑터가 없어 이 블록을 만드는 코드가 없다.
- 예외 메시지는 분류 코드로 바꾼 뒤 기록한다.

### 3.6 `ToolLoop`·`LoopExecutor`·도구 호스트

- `LoopExecutor(Executor)`: `route_id="claude_oauth"`, `caps=Capabilities(owns_tool_loop=False, structured="schema", partial=False, tool_events=True, web="none", hard_isolation=True, cost="tokens")`. 생성자는 `transport`, `tool_host_factory`(servers → 도구 호스트), `model`, `clock`, `proc_holder` 를 받는다. runtime 은 `LoopExecutor.for_runtime(rt, route=…, model=…, proc_holder=…)` 로 만든다.
- `ToolLoop.run(req, emit, cancel)`:
  1. `tool_host.list_tools(req.mcp_servers)` 와 `req.tools` 의 교집합만 모델에 보인다(`WebSearch`·`WebFetch` 는 없다). 이름은 정규 이름 `mcp__<서버>__<도구>` 그대로다(36a 3.2).
  2. 구조화 답은 `StructuredOutput` 이라는 도구(입력 스키마 = `req.schema`)로 받는다. 모델이 이 도구를 부르면 `mark(compose_start)` 를 내고 입력을 검증한다. 스키마 위반이면 `schema_reject` 를 내고 한 번 더 기회를 준다.
  3. 도구 호출은 스레드(최대 4)로 병렬 실행하고 호출마다 `tool_start`·`tool_end(body_kind="full")` 를 낸다. 호출 한도는 `req.tool_timeout_s`.
  4. `req.max_turns` 를 직접 집행하고 넘으면 `final(is_error=True, subtype="error_max_turns")`.
  5. 매 턴 사이와 HTTP 대기 중에 `cancel` 을 확인한다. 취소면 `end="cancelled"`.
  6. 종료 때 `final` 을 정확히 한 번 낸다. `cost_usd` 는 단가표(`executors.claude_cli.PRICE_PER_MTOK`, import 만 한다)로 환산한 추정값이고 `extras.estimate` 와 `timing` 을 채운다.
- 경계 시험: `executors/loop.py`·`anthropic_messages.py` 의 import 목록에 하네스 모듈(`categories`, `grounding`, `prefetch`, `service`)과 MCP 서버 모듈이 없다(36 P6 기준, `test_executor_boundary` 확장).
- 도구 호스트 `wask/tool_host.py`(실행기 밖, runtime 이 만들어 주입):
  - `ToolHost` 하나가 두 방식을 함께 가진다: `list_tools(servers) -> list[ToolDef]`, `call(name, args, timeout) -> (ok, body)`, `servers_info()`, `close()`. 팩토리는 `tool_host.build(servers=None, *, spawn=None, popen=None, in_process=True)` 이고 runtime 의 `tool_host_factory(servers)` 가 `build(servers, spawn=self.ctx.spawn)` 으로 부른다.
  - 프로세스 안: `McpServer` 설정의 `-m wask.<모듈> 인자…` 를 그 모듈의 `main()` 과 같은 이름의 인자로 읽어 서버 객체를 만들고 `handle({"method":"tools/call",…})` 를 부른다. 모르는 모듈·인자·환경 변수가 있으면 stdio 로 간다. `prefetch.py` 는 epoch 재료라 고치지 않고 같은 생성 방식을 `tool_host.py` 에 둔다. 서버마다 잠금 하나로 호출을 차례로 돈다. 호출 한도 18초, 도구 결과는 60,000자에서 자른다 `[관찰]`.
  - stdio 자식: 프로세스 안 생성이 안 되는 서버만, 자식 환경은 허용 목록(`CHILD_ENV_KEYS`, `WOWF_` 접두)과 설정의 env 뿐이다(서비스 환경의 인증 변수를 물려주지 않는다). 자식은 runtime 이 준 popen(B2 의 자식 환경·Job Object 래퍼)이 있을 때만 띄우고, 없으면 그 서버는 붙지 않는다. 기본은 프로세스 안이다(A-20).
  - `build` 는 popen 을 `spawn.runner_kw()["popen"]` 에서 꺼낸다. `ChildSpawner.runner_kw()` 는 그 키로 내지만(코드로 확인) 서비스 실행의 `ctx.spawn` 으로 stdio 자식이 실제로 뜨는지는 시험하지 않았다 `[미검증]`(A-40).
  - `StructuredOutput` 이 아닌 도구의 인자를 `input_schema` 로 미리 검사하는 일은 하지 않는다. 모델이 준 인자를 서버에 그대로 넘기고 서버의 오류 본문이 `tool_end` 로 간다(보류, A-40) `[관찰 loop.py]`.

### 3.7 동의·고지의 FE 위치

| 시점 | 화면 | 기록 |
|---|---|---|
| `claude.oauth` 를 질문에 쓸 경로로 고르거나 `로그인`·`재인증` 으로 로그인을 처음 시작할 때 | 대화상자: 이 경로가 하는 일(공식 CLI 를 거치지 않고 이 앱이 받은 토큰으로 직접 호출, 토큰은 이 PC 의 vault 에 보관), 약관 금지 문구와 집행 이력의 사실 요약, **당신의 구독 계정에 계정 조치(정지 등) 가능성**, 공식 CLI 경로(`claude.cli`)가 따로 있다는 점, 끄는 방법과 로그아웃 때 지워지는 것. 확인란 체크 뒤 `확인` | `POST /api/providers/claude.oauth/ack {group:"notice", version}` → `ack.notice.claude.oauth` |
| Codex·Gemini 를 처음 고를 때 | 외부 전송 고지(36d 7절 공통 문안 + 제공자 덧붙임) | `ack.transfer.openai`, `ack.transfer.google` |
| 고지 문안 버전이 바뀐 뒤 | 같은 대화상자를 다시 보인다 | 새 버전으로 기록 |

- 문안 원천은 `wask/connect/notices.py` 의 상수(버전 문자열 포함)이고 `GET /api/providers` 의 `notices` 로 FE 에 간다. 범위는 36 7.3 Q6 의 권고(약관 금지 문구·집행 이력·계정 위험·자격 증명 읽기 범위)를 기본값으로 쓴다(A-09). 자격 증명 읽기 범위 문단은 B7 이 생길 때 넣는다.
- 36b 12절은 첫 사용 고지를 "막지 않는 안내여도 된다"로 두었다. 이 설계는 `claude.oauth` 가 활성 경로가 될 수 있으므로 **선택·로그인 전에 확인 한 번**을 받는다(A-08). 질의마다 다시 묻지 않는다.

### 3.8 다른 앱 자격 증명 읽기(B7, 아침 범위 밖)

C18b("한다")는 별도 묶음 B7 이다. 읽기 전 동의(`ack.research.read_creds`)가 없으면 읽지 않고, 읽은 원문은 로그·화면·설정·DB·캐시·이력에 남기지 않는다(확정 제약). B3 의 vault·전송 계층은 이 읽기 없이 완결된다.

## 4. `claude.cli`, `codex.cli`, `gemini.agy`

### 4.1 공통(B2 가 만들고 B5·B6 이 쓴다)

| 부품 | 파일 | 내용 |
|---|---|---|
| 실행 파일 찾기·버전 | `wask/connect/cli_locate.py` | 설정의 사용자 지정 경로가 **가장 먼저**(지정했는데 쓸 수 없으면 다른 곳을 뒤지지 않고 설치 안 됨, A-41) → `shutil.which` → 알려진 설치 위치(36b 5절) → 와스크가 받은 공식 claude(`claude_fetch`, CURRENT 가 가리키는 `.exe`, [36g](36g-direct-oauth-agent.md) 5.3). `.exe` 를 먼저 찾고 없을 때만 `.cmd`·`.bat`·확장자 없는 래퍼를 찾아 `cli_unsupported_install` 로 돌려준다(상태·로그인은 인자가 상수라 쓸 수 있고, **질의 경로는 `.exe` 만** 실행한다). `--version` 파싱, 최소 버전과 시험한 최고 버전(A-33) |
| 자식 환경 | `wask/connect/child_env.py` | 36b 7절 (1) 인증 변수 거부 목록을 먼저 적용. (2) 최소 허용 목록은 CLI 마다 `--version`·상태 명령 성공을 시험으로 확인한 뒤 켠다(`ALLOWLIST_VERIFIED`, 지금은 어느 CLI 도 켜지 않았다). 환경에 있던 인증 변수는 **이름만** 행 경고로 보낸다 |
| Job Object | `wask/connect/jobobj.py` | 실행마다 job, `KILL_ON_JOB_CLOSE`, 취소는 `TerminateJobObject`, 실패 시 `taskkill /T /F` |
| 생성 래퍼 | `wask/connect/spawn.py` | `popen`·`runner` 를 감싸 `env=child_env(...)` 로 바꾸고 job 에 넣는다. runtime 이 `claude_runner.ask(popen=…, runner=…)` 로 넘긴다(2.7절). 실행을 거부하는 경우: 찾지 못함(`cli_missing`), `.cmd`·`.bat`·확장자 없는 설치(`cli_unsupported_install`), 벤더 이름의 다른 파일, 명령줄이 32,767자 이상(`cmdline_too_long`, 운영체제 오류 206 대신). 사유는 `take_refusal()` 이 같은 스레드에서 돌려준다 |
| 터미널 열기 | `wask/connect/terminal.py` | `wt.exe` 가 있고 실행 파일 경로에 공백이 없으면 `wt cmd.exe /d /k <실행 파일> <인자>`, 아니면 `cmd.exe /d /c start "" cmd.exe /d /k "<실행 파일> <인자>"`. 인자는 매니페스트 상수뿐(영숫자·`-`·`_` 32자 이하)이고 실행 파일 경로에 cmd·wt 특수 문자가 있으면 열지 않는다(`terminal_unavailable`). 자식 환경 적용, job 밖(`CREATE_BREAKAWAY_FROM_JOB`, 실패하면 그 플래그 없이 한 번 더). 로그인 뒤 결과를 볼 수 있게 창을 남긴다(A-32). 실제 창이 열리는 동작은 시험하지 않았다(열기 함수를 가짜로 바꿔 시험) `[미검증]` |
| 공식 claude 받기 | `wask/connect/claude_fetch.py`, `install_api.py` | 설치 안 됨일 때 사용자 동의 뒤 Anthropic 배포 서버에서 공식 `claude.exe` 를 받아 크기·sha256 을 상수 표와 비교하고 `%LOCALAPPDATA%\wask-runtime\claude\<sha256>\<uuid>\` 에 둔 뒤 CURRENT 를 바꾼다. 모든 claude 자식 환경에 `DISABLE_AUTOUPDATER=1`(`child_env.CLI_FIXED`). 상세·API 는 [36g](36g-direct-oauth-agent.md) 5.3 |
| 상태 캐시 | `wask/connect/status.py` | TTL 300초, `check` 는 Route 당 10초에 1회(`force` 는 무시), 실패 뒤 재확인, 로그아웃 뒤 `invalidate` |

### 4.2 `claude.cli` (B2)

- 상태: `claude auth status` 의 종료 코드와 `authMethod`, `loginExpiresAt` 만 읽는다(36b 6.1 표 그대로). 나머지 출력은 즉시 버린다.
- 로그인: `claude auth login --claudeai` 를 **웹 로그인**으로 돌린다(공용 흐름 `wask/connect/web_login.py`, 4.3 의 `codex.cli` 와 같다). 창 없는 자식 프로세스(`CREATE_NO_WINDOW`, `stdin=DEVNULL`, 출력은 합쳐 읽는다)이고 job 에 넣지 않는다(정상 종료 때 job 이 닫히면 CLI 가 연 브라우저가 함께 끝난다). 응답은 `{kind:"browser", login_id, receive:"loopback", expires_at, url}` 이고 `url` 은 CLI 출력에서 공통 규칙(4.3 `auth_url.py`)으로 고른 https 주소뿐이다. 진행은 `login_state`(`awaiting_browser` → `exchanging` → `succeeded`·`failed`·`cancelled`·`timeout`, 5분 한도)로 본다. 성공은 종료 코드 0 과 `claude auth status` 가 로그인됨(`logged_in`·`expiring`)인 것이고(모델 호출 없음) 이때 상태 캐시도 그 값으로 쓴다. 취소·제한 시간·예외에서만 자손 트리를 끝낸다(정상 종료 뒤에는 끝내지 않는다). 같은 Route 의 로그인이 진행 중이면 409 `login_in_progress`, 설치 안 됨은 409 `not_installed`, `.cmd`·`.bat` 설치는 409 `cli_unsupported_install`. 창 없이 실행했을 때 CLI 가 브라우저를 실제로 여는지, 출력 주소의 형식, 로컬 콜백 없이 코드 붙여넣기를 요구하는 경우(그러면 제한 시간으로 끝난다)는 `[미검증]` 이다.
- 로그아웃: `claude auth logout` 을 창 없이 서비스가 직접 실행한다(`POST /api/providers/claude.cli/logout` 은 200 `{kind:"cli"}`, 종료 코드가 0 이 아니면 502 `logout_failed`). 끝나면 상태 캐시를 무효화하고 상태 명령을 한 번 다시 돌려 카드를 확정한다. `claude auth --help` 의 하위 명령에 `login`·`logout`·`status` 가 있다 `[관찰]`; 로그아웃을 실제로 실행해 보지는 않았다 `[미검증]`. 상태 판정: 종료 코드 0 과 `authMethod=claude.ai` 만 구독 로그인이고, `none` 은 `logged_out`, `api_key`·`api_key_helper`·`oauth_token`·`third_party` 는 `policy_blocked`, 그 밖은 `unknown`. `loginExpiresAt` 이 지났으면 `expired`, 3일 안이면 `expiring`(형식은 ISO 8601 문자열과 숫자를 모두 받는다 `[미검증]`). 최소 버전 2.1.318, 시험한 최고 2.1.337(A-33).
- 실행: 지금의 argv 그대로(골든 불변). 바뀌는 것은 `popen`·`runner` 래퍼를 통한 환경과 job 뿐이다. `executors/claude_cli.py` 는 고치지 않는다.
- 명령줄 길이 계측(R21): 하네스 조합별(`deep_system_prompt` 조합, 페르소나, 사전 조회 상한 6,000바이트, 대화 맥락)로 `build_cmd` 결과의 Windows 명령줄 길이를 재는 시험(`test_cmdline_length.py`)이 있다. 32,767자 한도 대비 보통 조합 69.9%, 무거운 조합 88.6%, 상한 조합 110.2% 다(한도 초과 조합이 있다) `[관찰]`. stdin 전달로 바꾸는 일은 argv 골든과 epoch 를 바꾸므로 이 묶음에서 하지 않았고 결정을 기다린다(A-34). 한도를 넘으면 spawn 이 실행하지 않고 `cmdline_too_long` 으로 끝낸다.
- 실패 뒤 재확인: `should_recheck(res)`(`no result`·`exit N`)가 참이면 runtime 이 상태 캐시로 다시 확인하고 `classify_failure` 가 `auth_required` 또는 힌트(`bare_default_suspected`)를 낸다. spawn 이 거부한 구체 사유는 재확인 없이 그대로 `error_kind` 가 된다.

### 4.3 `codex.cli` (B5), `gemini.agy` (B6), 웹 로그인 공용 흐름

**이 빌드의 상태**: 두 경로 모두 인증 공급자(`codex_auth.py`, `agy_auth.py`)와 실행기(`codex_cli.py`, `agy_cli.py`)가 구현돼 있고 가짜 CLI(`testdata/fake_cli/fake_codex.py`, `fake_agy.py`)로 시험한다. `codex.cli` 의 로그인은 웹 OAuth 이고 `Route.auth` 는 `cli_web` 이다(`claude.cli` 와 공용 흐름 `wask/connect/web_login.py` 를 쓴다). `gemini.agy` 의 로그인은 창 없는 `agy acp` 에 ACP `authenticate` 를 보내는 자동 로그인이고(`Route.auth` 는 `cli_web`, 받기 방식 `acp`, `wask/connect/acp_login.py`), 보조로 같은 공용 흐름의 승인 코드 붙여 넣기(받기 방식 `paste`)가 있다(아래). 인증 주소 검증·선택은 공통 모듈 `wask/connect/auth_url.py` 가 한다(아래). 창 없는 실행 때의 브라우저 동작과 출력 형식은 `[미검증]` 이다.

- 실행 인자, 상태 확인, 격리 판정은 36b 6.2·6.3 그대로다. `codex.cli` 어댑터는 문서에 적힌 이벤트 형식으로 만든 **가짜 CLI** 로 시험하고, `gemini.agy` 어댑터의 인자·이벤트 모양·도구 연결은 실제 agy 1.5.26 에서 확인한 값이다(36b 6.3).
- `codex.cli` 의 부가 블록·사용자 계층 끄기와 형태 꼬리 문장: 실행기는 `QUIET_KEYS`(`features.apps`·`features.plugins`·`skills.include_instructions`·`include_collaboration_mode_instructions`·`agents.enabled`·`features.multi_agent`·`features.hooks`·`features.memories`)를 모두 `-c <키>=false` 로 건다. Codex 가 우리 지침 뒤에 붙이는 skills·앱·plugin·협업·다중 에이전트 안내가 빠지고, 사용자 계층의 hooks·메모리·plugin·앱도 실행에 끼지 않는다. 깊은 답(스키마에 lines·report)에는 지침 맨 끝에 형태 꼬리 문장(`shape_note`)을 붙인다. 키별 근거, 문장 전문, 모르는 키·틀린 타입의 동작은 36b 6.2.
- `codex.cli` 의 구조화 출력: 실행기가 하네스 스키마를 OpenAI 엄격 구조화 출력 규칙으로 변환해 `--output-schema` 파일에 쓰고(`to_strict`), 응답의 널을 원래 스키마 기준으로 지워 검증한다(`strip_nulls`, `conforms`). 변환할 수 없는 스키마는 `schema_unsupported` 로 시작을 거부하고, Codex 가 스키마를 거부하면(`turn.failed`) `invalid_json_schema` 로 분류한다(`turn_failed` 와 구별). 규칙·표·관찰은 36b 6.2.
- `codex.cli`: 상태 `codex login status`(종료 코드와 "ChatGPT" 여부만, 파싱 실패는 `unknown`). 로그인 `codex login`(웹 OAuth: 창 없는 자식 프로세스, 응답 `{kind:"browser", login_id, receive:"loopback", expires_at, url}`, `login_state`·`login_cancel` 로 끝남·취소). 로그인 호출은 락 안에서 흐름 자리를 먼저 잡아 동시에 불려도 프로세스는 하나다(나머지는 409 `login_in_progress`). 인증 주소는 공통 검증·선택 규칙(아래 `auth_url.py`)을 따른다. 성공은 종료 코드 0 과 상태 명령 한 번의 `logged_in` 이고, 이때 상태 캐시도 그 값으로 쓴다(카드가 바로 `로그인됨`). 설치가 `.cmd`·`.bat` 이면 409 `cli_unsupported_install`. 실행기는 허용한 항목 형식(`agent_message`·`reasoning`·`mcp_tool_call`·`todo_list`·`error`) 밖의 이벤트(대소문자 무시, `item.failed`·`item.cancelled` 포함)나 허용 목록에 없는 MCP 도구 이름(정확히 일치해야 한다)이 오면 결과를 버리고 `isolation_violation` 으로 Route 를 차단한다.
- `gemini.agy`: 상태 명령이 없어 `unknown` 으로 시작하고 질의 결과로 갱신한다(`agy --help` 1.5.26 의 하위 명령은 `acp`·`agent(s)`·`changelog`·`conversations`·`help`·`install`·`mcp`·`mic-serve`·`models`·`plugin(s)`·`remote-control`·`update`·`usage` 이고 `auth`·상태 명령은 없다 `[관찰]`). `연결 확인` 은 가장 짧은 `agy -p` 한 번이고 버튼에 "모델 호출 1회가 한도에서 차감됩니다"를 적는다(C13). **로그인은 ACP 자동 로그인이다**(`Route.auth=cli_web`, `login_kind=browser`, `receive=acp`). `agy acp` 는 표준 입출력 위의 JSON-RPC 2.0 서버이고(https://antigravity.google/docs/cli/acp/ , https://agentclientprotocol.com/protocol/authentication ) `initialize` 응답의 `authMethods` 에 `oauth-personal`(Log in with Google)·`oauth-business`·`gemini-api-key`·`agent-platform` 이 온다 `[관찰 agy 1.5.26, 격리 홈]`. `POST /api/providers/gemini.agy/login`(본문 `{}`)은 `agy acp` 를 창 없는 자식(`CREATE_NO_WINDOW`, stdin·stdout 바이너리 파이프, stderr 는 `DEVNULL`, 잡 오브젝트 없이, 인증 변수를 뺀 환경, `--gemini-dir` 같은 저장소 인자 없이)으로 돌리고 202 `{kind:"browser", login_id, receive:"acp", expires_at, url:null}` 를 준다. `wask/connect/acp_login.py` 가 `initialize{protocolVersion:1, clientCapabilities:{}}` → `authenticate{methodId:"oauth-personal"}` 두 요청만 보낸다(다른 방식은 고르지 않는다). agy 가 기본 브라우저를 직접 열고 로컬 콜백으로 끝을 받으며 인증 주소는 출력하지 않는다 `[관찰]`. 응답은 요청 id 로 맞추고, 알림은 버리고, 에이전트가 보낸 요청에는 `-32601` 로 답하고, JSON 이 아니거나 256KB 를 넘는 줄은 버린다. 응답 원문과 오류 문구는 남기지 않는다(오류 코드 숫자와 취소로 보이는지 한 비트만). 흐름은 `awaiting_browser`(화면: "브라우저 창에서 Google 로그인을 마쳐 주세요", 링크·코드 칸 없음, `취소`·`코드로 로그인` 버튼) → `succeeded` | `failed` | `cancelled` | `timeout`(5분)이다. `authenticate` 성공 응답, 또는 응답 없이 자식이 종료 코드 0 으로 끝나면 stdin 을 닫아 agy 가 스스로 끝나게 하고(EOF 에 0.02초 만에 0 으로 끝난다 `[관찰]`, 5초 안에 끝나지 않으면 agy 프로세스 하나만 끝낸다) `agy usage --json` 한 번이 종료 코드 0 이고 `status: SUCCESS` 일 때만 성공이고 카드 상태를 `logged_in` 으로 쓴다. 연결 확인(`agy -p`)은 부르지 않는다. 성공·실패 응답 뒤에는 자식 트리를 끝내지 않는다(agy 가 연 브라우저가 자손일 수 있다). 와스크의 취소·시간 초과만 자식 트리를 끝낸다. 취소가 만든 EOF 는 종료로 읽지 않는다(취소를 먼저 본다). 실패 사유 코드: 오류 응답 → `auth_failed`, 오류 문구에 cancel·denied·access_denied·abort 가 있으면 → `cancelled`(브라우저에서 취소), 응답 없이 0 이 아닌 종료 → `auth_failed`, `initialize` 가 20초 안에 오지 않거나 오류·종료이거나 `authMethods` 에 `oauth-personal` 이 없으면 → `acp_unsupported`, `usage` 확인 실패 → `login_failed`. 격리 위반 차단 중에는 로그인이 차단을 풀지 않는다. **보조 로그인 `코드로 로그인`**(본문 `{"mode":"code"}`, `AgyAuth.login_modes`; 다른 경로에 `mode` 를 주거나 모르는 값이면 422 `invalid`): 자동 로그인 흐름을 기다리는 중이거나 실패·취소·시간 초과로 끝났을 때 같은 행에 보이고, 누르면 진행 중인 자동 로그인을 취소한 뒤 창 없는 `agy acp --login` 을 시작한다(`receive=paste`). agy 1.5.26 은 TTY 없이 파이프로 실행해도 stdout 에 `Open this link in a browser to log in with Google:` 다음 줄에 Google 인증 주소(`redirect_uri` 는 원격 페이지 `https://antigravity.google/oauth-callback`)를, 이어 `Then paste the authorization code, or the full URL of the page you land on, and press Enter:` 를 내고 stdin 을 기다린다 `[관찰]`. 로컬 포트를 열지 않고 브라우저도 열지 않는다. 이 흐름은 stdin 파이프(텍스트), stdout·stderr 합침으로 돌리고 202 `{kind:"browser", login_id, receive:"paste", expires_at, url}` 를 준다. 화면은 주소를 링크로 보이고 "승인 코드" 칸을 연다. 사용자가 Google 동의 뒤 받은 코드(또는 도착한 페이지의 전체 주소)를 붙여 넣으면 `POST …/login/{id}/code` 가 공백·제어 문자를 모두 지운 값(인쇄 가능한 ASCII, 1~1,024자)에 줄바꿈을 붙여 stdin 에 한 번 쓰고 닫는다. 코드 값은 흐름 객체·응답·감사·로그·예외 문구 어디에도 남기지 않는다. 흐름은 `awaiting_code` → `exchanging` → `succeeded` | `failed` | `cancelled`(취소) | `timeout`(5분) 이고 성공 확인은 자동 로그인과 같다. 실패 사유 코드는 CLI 출력에서 고른다: `invalid_grant` → `invalid_code`, 그 밖의 `token exchange failed` → `token_exchange_failed`, `login cancelled: no authorization code was entered`(stdin 이 코드 없이 닫힘) → `cancelled`, 그 밖은 `login_failed` `[관찰 문구]`. 로그인이 실패·시간 초과로 끝나거나 보조 로그인에서 CLI 가 주소를 내지 않으면 화면은 수동 로그인 안내("터미널에서 `agy` 를 실행해 Google 계정으로 로그인한 뒤 `연결 확인` 버튼을 누르세요", 대안 `agy acp --login`)를 보인다. `authenticate` 성공 응답의 모양과 소요 시간, 이미 로그인된 상태에서의 동작, 사용자가 브라우저에서 취소했을 때의 오류 문구, 토큰 저장 위치(Windows 자격 증명 관리자 `gemini:antigravity`)와 인자 없는 `agy` 와의 공유, 보조 로그인 성공 때의 종료 코드 0 은 실제 로그인으로 확인하지 않았다 `[미검증]`. ACP `logout` 은 부르지 않는다. **로그아웃은 지원하지 않는다**: 하위 명령이 없고 대화형 안의 `/logout` 슬래시 명령뿐이라 서버는 501 `not_implemented` 를 주고, 화면은 `연결 해제` 를 "agy 를 실행해 /logout 을 입력하세요" 사유 문구와 함께 꺼서 보인다. `agy` 가 도구 루프를 소유하는 실행에만 쓰고, 이 Route 의 salvage 단발 호출은 끈다(Q3 권고, A-18). 허용 밖 도구 이벤트는 Codex 와 같다.
- **인증 주소 공통 규칙**(`wask/connect/auth_url.py`, 웹 로그인 세 경로 `claude.cli`·`codex.cli`·`gemini.agy` 가 `web_login.py` 를 거쳐 같이 쓴다). 거부: https 가 아닌 것(스킴 대소문자는 소문자로 고쳐 낸다), 2,048자 초과, 공백·제어 문자·비ASCII·역슬래시, 사용자 정보, 포트가 있고 `443` 이 아닌 것(빈 포트·0 포함), 점이 없는 호스트, IP 표기(10진·16진·8진·축약·정수형·IPv6), `localhost`·`*.localhost`, 마지막 라벨이 영문자 2자 이상(또는 `xn--`)이 아닌 호스트, 하이픈으로 시작하거나 끝나는 라벨. 후보 추출은 색 코드(ANSI)를 지운 뒤 `https://…` 를 찾고 끝 문장 부호를 뗀다(짝이 맞는 닫는 괄호는 주소에 남긴다). 선택은 경로·쿼리에 인증 단서(oauth·auth·accounts·login·signin·authorize·client_id·redirect_uri·response_type)가 있는 첫 후보가 먼저이고, 없으면 첫 유효 후보다(호스트 이름의 단서는 세지 않는다). 시험은 `test_auth_url.py` 의 공통 사례 표와 두 어댑터(`test_claude_login.py`·`test_codex_auth.py`)의 사례 시험이 한다.

### 4.4 선택 가능 규칙

경로를 질문에 쓸 경로로 고를 수 있는지는 어댑터 유무, 차단 스위치, 정책(고지), 연동 상태로만 정한다.

| 조건 | 판정 위치 | 거짓일 때 |
|---|---|---|
| 매니페스트 허용(`Route.selectable`) | `routes.selectable` | 선택 409 `not_eligible`, 활성 선택 질의 `policy_blocked`(원인 `not_eligible`) |
| 어댑터 있음(`ADAPTERS` 가 `False` 가 아님) | `routes.adapter_missing` | 상태 `unavailable`(사유 `adapter_missing`), 선택·로그인·추론 모두 409 `adapter_missing` |
| 차단 스위치 밖(`routes.disabled`, `WASK_DISABLE_ROUTES`) | `gate.disabled_routes` | 선택·로그인·추론 `policy_blocked` |
| 연동 상태(`routes.LINKED_STATES`: `logged_in`·`expiring`·`rate_limited`) | `ConnectRuntime._selectable` | 카드 `selectable=false`, 행에 상태별 이유("로그인하면 질문에 쓸 수 있습니다." 등) |
| 고지 확인(위험 고지 `notice="risk"`, 전송 고지 `transfer`) | `gate.check_select` | 선택 409 `notice_required`(대화상자로 확인) |

- 카드의 `selectable` 은 위 표의 앞 네 조건을 모두 만족할 때 참이다(`ConnectRuntime._selectable`). 화면의 질문에 쓸 경로 라디오(`providers.js` 의 `pickState`)와 playground 경로 목록(`playground.js` 의 `routeChoices`)은 이 값 하나로 켜짐을 정한다. 화면의 `LINKED_STATES` 는 서비스의 `routes.LINKED_STATES` 와 같은 집합이다(`test_dashboard` 가 두 집합을 비교한다).
- `POST /api/providers/select`(Gate 선택 시점)는 연동 상태를 보지 않는다. 활성 경로의 연동이 풀리면 `setup.reason` 이 `logged_out`·`expired` 등으로 이유를 말한다.
- 매 추론 전 Gate 는 연동 상태 중 `logged_out`·`expired`(`auth_required`), `not_installed`(`cli_missing`), `version_unsupported`(`cli_version_unsupported`)만 거부한다. `unknown` 은 막지 않는다(서비스 시작 직후 상태 확인 전에도 `claude.cli` 가 답한다). 한도 도달은 한도 차단(`limit_hold`)이 답 대신 안내를 준다.
- `claude.oauth` 는 정책 `experimental`, 위험 고지(`notice="risk"`)이고 `listed=False`, 이 빌드에는 어댑터가 없다(`ADAPTERS["claude.oauth"]=False`).
- 로그인·로그아웃·`연결 확인` 은 선택 가능 여부와 무관하게 된다(어댑터가 없는 경로만 막힌다).
- 설정 파일에는 선택 가능 여부를 쓰지 않는다. 파일에 모르는 키가 있어도 오류 없이 읽고 무시한다.

## 5. 첫 실행·메뉴·FE

### 5.1 첫 실행 상태 판정

설치 직후 서비스가 처음 켜지면 `settings.json` 이 없거나 `selection.route` 가 `null` 이다. 이때:

- 질의 경로는 `claude.cli` 를 암묵 기본으로 쓴다(지금 동작과 같고 답 캐시 서명도 같다, A-04). CLI 가 없으면 지금처럼 `claude CLI not found` 로 끝난다.
- `GET /api/providers` 는 `setup={needed:true, reason:"no_selection"}` 를 준다.
- 서비스 시작 때 설치된 CLI 의 상태 명령을 한 번 돌려 행이 바로 상태를 보이게 하고, 이어서 주기 확인(2.2절 `start_status_keeper`)이 상태를 `알 수 없음` 으로 두지 않는다(A-21).

### 5.2 FE 가드

`app.js` 의 `start()` 안에서 `guardSetup()` 이 `bootstrap()` 앞에 불린다(B4) `[관찰 app.js:3338-3339]`. `/api/state` 와 묶어 읽지 않고 `GET /api/providers` 를 따로 읽는다.

1. `guardSetup()`: 지금 보기가 `providers` 이거나 `window.opener` 가 있는 새 창(`popup`)이면 건너뛴다. `/api/providers` 가 404 이거나 실패·예외이면 가드를 건너뛴다(연결 계층이 없는 서비스와 목업에서 이동 고리를 만들지 않는다).
2. 판정은 순수 함수 `guardTarget({view, opener, ok, data, later})` 가 한다. `data.setup.needed === true` 이고 이번 세션에 `나중에` 를 누른 같은 설정 판이 아니면 `?view=providers&from=setup[&back=<보기>]` 를 돌려주고 `location.replace` 로 이동한다. 돌아갈 보기는 `&back=<보기>` 쿼리로 넘긴다(대시보드면 `back` 이 없다). 이 함수는 `// @pure-start guard` 구간이라 `test_dashboard.py` 가 node 로 실행해 검사한다.
3. `providers` 보기는 `from=setup` 이면 맨 위에 "처음 쓰기 전에 모델을 고르고 로그인하세요" 띠와 `나중에` 버튼을 보인다. `나중에` 는 `sessionStorage['wowf-setup-later']` 에 그 시점의 설정 문서 `rev` 를 적고 `back` 보기(없으면 현재 경로, 곧 대시보드)로 돌아간다. 창을 닫았다 열면 다시 안내한다.
4. 선택과 로그인이 끝나 `ready=true` 가 되면 띠가 "준비됐습니다"로 바뀌고 `대시보드로` 버튼을 보인다(자동 이동하지 않는다).
5. 다른 보기에서는 SSE `state` 의 `connect` 요약이 `ready=false` 이면 상단 상태 줄에 `모델 선택 필요` 배지(누르면 `providers`)를 보인다.
- "나중에" 키가 설정 문서 전체의 `rev` 라서 모델 선택과 무관한 설정 저장(`PUT /api/settings`)으로 `rev` 가 오르면 같은 세션에서도 가드가 다시 뜬다 `[관찰]`. 조정 항목이다(A-42).

### 5.2a 시작 안내 카드

`providers` 보기의 안내 띠 아래에 3단계 카드(`시작 안내`: 1. 사용할 구독을 고르세요. 2. 로그인하세요. 3. 연결이 확인되면 게임에서 질문하세요.)를 보인다. 완료한 단계는 `✓` 와 `(완료)`, 지금 할 단계는 강조한다.
- 보이는 조건은 순수 함수 `onboardModel(d, ui)`(`@pure-start onboard`)다: 연결된 경로(`isLinked`: 상태 `logged_in`·`expiring`·`rate_limited`)가 하나도 없고 이번 세션에 닫지 않았을 때, 또는 `시작 안내 보기`로 연 때. 하나라도 연결되면 저절로 사라진다. 단계 완료는 선택된 경로 있음, 연결된 경로 있음, `ready` 순이다.
- `닫기` 는 `sessionStorage['wowf-onboard-closed']='1'` 에 적고(이번 세션만) 카드를 숨긴다. 다시 여는 길은 안내 줄의 `시작 안내 보기` 버튼 하나이고 누르면 저장값을 지운다.
- 카드는 구독 선택과 로그인만 말한다. 모델 단계·추론 깊이 컨트롤만 개발 모드(`devOn`)에 매이고, 경로 라디오와 `로그인` 버튼은 개발 모드와 무관하게 보인다(시험이 확인한다).
- 첫 실행 판정은 그대로 `setup.needed`(5.2)다. 선택이 비어 있으면(`no_selection`) 이미 로그인된 경로가 있어도 가드는 모델 선택 보기로 보내고, 그때는 연결된 경로가 있어 카드는 숨는다(띠가 선택을 안내한다).

### 5.3 모델 선택 뷰

1280px, 라이트·다크 두 테마, 와스크 CSS 토큰. 모바일 폭은 보지 않는다. 모든 경로가 처음부터 행으로 보인다. 행마다 흐름은 **상시 표시 → 연동(로그인·연결 확인) → 라디오로 선택**이다: 연결 안 된 경로는 행의 `로그인` 버튼(또는 `⋯` > `로그인`)으로 로그인하고 `연결 확인` 으로 상태를 확인하며, 연동이 끝난 경로만 맨 앞의 라디오로 질문에 쓸 경로로 고른다. 연결된 경로는 `⋯` 메뉴에서 재인증(로그인을 다시 수행)하거나 연결 해제(로그아웃)한다.

```
+------------------------------------------------------------------------------------------+
| 와스크  [대시보드][질문 상세][콘솔][질문 이력][통계][메모리][페르소나][모델 선택][플레이그라운드] |
+------------------------------------------------------------------------------------------+
| (처음 실행) 처음 쓰기 전에 모델을 고르고 로그인하세요.                         [나중에]  |
| 질문과 맥락은 고른 회사로 전송됩니다. [전송 내용 보기]                                    |
| 구독 경로                                                                                 |
| +--------------------------------------------------------------------------------------+ |
| | ( ) [C] Claude · 구독 로그인 [실험]                                    [위험 안내 보기] [⋯] | |
| |         이 빌드에는 Claude 구독 연결 어댑터가 없습니다                                 | |
| +--------------------------------------------------------------------------------------+ |
| | (o) [C] Claude · 로컬 CLI [권장][사용 중]  (o)기본 haiku ( )라이트 ( )미디엄 ( )하이 [연결 확인] [⋯] | |
| |         로그인됨 · 만료 41일 전 · v2.1.3xx                                             | |
| |         이 PC 에 설치된 Claude Code CLI 를 실행합니다.                                 | |
| +--------------------------------------------------------------------------------------+ |
| | ( ) [G] Gemini · Antigravity            기본 제공자 기본 [전송 안내 보기] [로그인] [연결 확인(호출 1회)] [⋯] | |
| |         확인 안 됨(첫 질문 뒤 표시)                                                    | |
| |         `연결 확인` 으로 로그인을 확인하면 질문에 쓸 수 있습니다.                        | |
| +--------------------------------------------------------------------------------------+ |
| | ( ) [O] OpenAI · Codex                                [전송 안내 보기] [연결 확인] [⋯] | |
| |         설치 안 됨 / CLI 를 설치하고 `연결 확인` 을 누르면 질문에 쓸 수 있습니다.        | |
| |         [설치 안내]                                                                     | |
| +--------------------------------------------------------------------------------------+ |
| 저장됨 · rev 7 · 마지막 기록: 경로 선택 성공                                              |
+------------------------------------------------------------------------------------------+
```

- **행.** 서비스가 주는 경로(`GET /api/providers` 의 `routes`) 전부가 그 순서대로 행이다. 상태(설치 안 됨, 로그아웃, 확인 안 됨, 어댑터 없음 등)와 무관하게 늘 보이고, 행으로 올리거나 빼는 동작은 없다. 어댑터가 없는 목록 경로(`openai.siwc` 의 이 빌드)는 상태 줄이 이유를 말하고 라디오·모델·로그인이 꺼진 행으로 보인다. `listed=False` 인 경로(`claude.oauth`)는 행이 없다.
- **행의 구성.** 왼쪽부터 질문에 쓸 경로 라디오, 공급사 로고 아이콘, 이름·배지·상태 줄·고를 수 없는 이유·설명, 모델 라디오(모델이 하나뿐이면 글자)와 추론 깊이 라디오(두 컨트롤은 개발 모드가 켜졌을 때만 그려지고, 꺼짐이면 지금 적용되는 모델·깊이가 읽기 전용 문구로만 보인다: 12절 4.1 의 개발 모드), 안내 보기 단추, `로그인`(연결 안 된 경로), `연결 확인`, `⋯` 단추. 설치 안 됨이면 `설치 안내` 단추가 아래에 붙는다.
- **질문에 쓸 경로 라디오.** 모든 행의 라디오가 한 묶음(`name="pv-route"`)이고 활성 경로가 체크돼 있다. 접근성 이름은 `<경로 이름> 질문에 사용`, 설명(`aria-describedby`)은 상태 줄과 이유 줄·거부 안내 줄이다. 켜짐은 서비스가 준 `selectable` 하나로 정하고(4.4절), 그 값은 **연동이 끝난 경로**(상태 `logged_in`, `expiring`, `rate_limited`)에서만 참이다. 만료됨·로그아웃·로그인 진행 중·확인 안 됨·설치 안 됨·지원하지 않는 버전이면 꺼지고 상태 줄 아래에 이유("로그인하면 질문에 쓸 수 있습니다." 등)가 보인다. 어댑터 없음·차단·매니페스트 거부(`gate.passed=false`)도 꺼지며 이유는 상태 줄과 거부 안내 줄이 말한다. 판정은 `providers.js` 의 순수 함수 `pickState`(`@pure-start rows`, node 시험)다. 라디오를 고르면(클릭, Space, 방향키 이동) `POST /api/providers/select` 가 바로 간다(고지가 필요하면 대화상자, 409 `notice_required`·`rev_conflict` 는 아래 선택 규칙). 실패하거나 대화상자를 취소하면 다시 그려 활성 경로의 체크로 돌아간다. 이미 고른 경로를 다시 누르면 안내 문안이 바뀌어 다시 확인이 필요할 때만 선택을 다시 보낸다. 활성 경로의 연동이 풀리면(로그아웃·만료) 그 라디오는 체크된 채 꺼지고 이유가 보인다. 모델 라디오를 바꾸면 그 경로가 활성 경로일 때만 바로 저장하고, 아니면 경로를 고를 때 함께 저장한다.
- **`로그인` 버튼.** 연동이 끝나지 않은 행(`logged_in`·`expiring`·`rate_limited` 가 아닌 행)에 보이며 이름과 켜짐은 `⋯` 메뉴의 첫 항목과 같은 판정(`menuModel`)을 쓴다(만료됨이면 `재인증`). 그 항목이 꺼지는 상태(로그인 진행 중, 설치 안 됨, 지원하지 않는 버전, 차단, 어댑터 없음)에서는 보이지 않는다. 설치 안 됨 경로는 `설치 안내` 를 보고 설치한 뒤 `연결 확인` 을 누르면(서버가 CLI 를 다시 찾는다) 상태가 바뀌고 `로그인` 버튼이 나온다(로그인 호출은 캐시된 상태가 설치 안 됨이면 거절하므로 `연결 확인` 이 먼저다). 누른 버튼이 사라지거나 잠기면 포커스는 같은 행의 `⋯` 로 간다.
- **`⋯` 메뉴.** 항목은 `재인증`(`POST …/login`)과 `연결 해제`(`POST …/logout`, 빨간색) 둘이다. 연결이 안 된 행은 `재인증` 이 `로그인` 으로 보이고 `연결 해제` 는 꺼진다. 상태가 `unknown` 인 행은 로그인 정보가 있는지 알 수 없으므로 `로그인` 과 `연결 해제` 가 모두 켜져 있다(로그아웃 명령은 정보가 없어도 해롭지 않고, 막으면 `연결 확인` 없이는 해제할 길이 없다). 로그아웃을 지원하지 않는 `gemini.agy`(상태 명령이 없어 `연결 확인` 전까지 늘 `unknown`)는 예외로 `연결 해제` 가 "agy 를 실행해 /logout 을 입력하세요" 사유와 함께 꺼진다. 활성 경로면 같은 확인 대화상자를 거친다. 로그인 진행 중, 설치 안 됨, 지원하지 않는 버전, 차단, 어댑터 없음에서는 로그인 항목이 꺼진다. **활성 경로를 연결 해제할 때만** 확인 대화상자를 보인다("지금 질문에 쓰는 경로입니다…", 취소에 포커스). 서버가 거부하면 그 오류를 행의 줄에 보인다. 항목 구성은 순수 함수 `menuModel` 이 정한다.
- **키보드.** 질문에 쓸 경로 라디오는 브라우저 기본 라디오 묶음 동작을 따른다: Tab 은 묶음에 한 번 들어가고(체크된 라디오, 체크된 라디오가 꺼져 있으면 켜진 라디오), 방향키는 켜진 라디오 사이를 옮기며 고른다. `⋯` 단추는 Enter·Space·ArrowDown 으로 열고 첫 활성 항목에 포커스가 간다(첫 항목이 꺼져 있으면 건너뛰고, 활성 항목이 없으면 `⋯` 에 둔다). 열린 메뉴 안에서는 ArrowDown·ArrowUp 이 처음과 끝을 이어 돌고, Home·End 는 양 끝, Tab·Shift+Tab 은 안쪽에서만 돈다(열린 채 포커스가 뒤 화면으로 빠져 메뉴가 열려 있다는 것을 놓치지 않게 하고, 나가는 길은 Esc 하나로 둔다). Esc 는 닫고 포커스를 `⋯` 단추로 돌린다. 밖을 누르면 닫는다. 이동·순환 계산은 순수 함수 `stepIndex`·`cycleIndex` 다.
- 위험·전송 안내는 그 경로 행의 `위험 안내 보기`·`전송 안내 보기` 와 위쪽 `전송 내용 보기` 로 본다.
- `연결 확인` 은 CLI 가 로그인을 소유하는 경로(`auth` 가 `oauth_pkce` 가 아닌 경로)의 행에 있다. `gemini.agy` 는 `연결 확인(호출 1회)` 와 "연결 확인은 모델 호출 1회가 한도에서 차감됩니다." 줄이 함께 보인다.
- `사용 중` 배지는 활성 경로에만 붙는다. 환경에 인증 변수가 있으면 해당 행에 "환경 변수 `ANTHROPIC_API_KEY` 가 있어 실행 때 뺍니다"처럼 **이름만** 보인다.
- 선택(질문에 쓸 경로 라디오)은 `POST /api/providers/select {route, model, rev}`. 고지가 필요하면 409 `notice_required` 를 받고 대화상자를 연 뒤 다시 보낸다. 409 `rev_conflict` 면 다시 읽고 알린다.
- 오류·진행 문구는 행 아래 한 줄(`aria-live="polite"`)이다.

### 5.4 트레이 메뉴

- 트레이 메뉴 항목은 `모델 선택…` 이다(항목 수 7, 36 P4 수용 기준 (4)). 동작은 창을 `LOGIN_PATH = "/?view=providers"` 로 여는 것이다 `[관찰 tray_app.py]`. `providers` 보기가 있어 이 주소가 모델 선택 보기로 열린다.
- 상태 줄에 `/api/state` 의 `connect` 요약을 붙인다: `서비스 실행 중 · 게임 연결됨 · 질문 처리 멈춤 · 모델 선택 필요` 모양이고 마지막 칸은 서비스가 준비 안 됨(`connect.ready=false`)을 알릴 때만 붙는다(A-23) `[관찰 tray_app.py]`.
- `test_tray.py` 가 메뉴 이름(`모델 선택…`)과 `--open-path /?view=providers` 를 단언한다.
- 창 열기 경로 `--open-path` 는 그대로다 `[관찰 app.py:270]`.

### 5.5 로그인·취소·재시도·로그아웃

로그인은 연결 안 된 행의 `로그인` 버튼(`⋯` > `로그인` 과 같다)이나 연결된 행의 `⋯` > `재인증` 으로 시작하고, 로그아웃은 `⋯` > `연결 해제` 다.

| 경로 | 로그인 | 진행 표시 | 취소 | 재시도 | 연결 해제(로그아웃) |
|---|---|---|---|---|---|
| `claude.oauth` | 시스템 브라우저(3.2절) | 상태 폴링, 붙여넣기 칸 | `취소` 버튼 | `다시 시도`(새 흐름), `닫기` | vault 레코드 삭제와 원격 폐기 시도 |
| `gemini.agy`(ACP 자동 로그인) | 창 없는 자식 `agy acp` 에 `authenticate(oauth-personal)` 를 보낸다. agy 가 기본 브라우저를 열고 로컬 콜백으로 끝낸다. `url` 은 `null` | "브라우저 창에서 Google 로그인을 마쳐 주세요"(링크·코드 칸 없음)와 "브라우저 창이 열리지 않으면 `코드로 로그인`을 누르세요". `login_state` 폴링(`awaiting_browser` → `succeeded` \| `failed`(`auth_failed`·`cancelled`·`acp_unsupported`·`login_failed`) \| `cancelled` \| `timeout`, 5분 한도). 성공하면 `agy usage --json` 한 번으로 카드 상태를 확정한다 | `취소` 버튼(자식 트리 종료), `코드로 로그인` 버튼(취소 뒤 아래 보조 로그인) | `⋯` > `재인증`(새 흐름) | 지원하지 않는다(501 `not_implemented`, "agy 를 실행해 /logout 을 입력하세요", A-16) |
| `gemini.agy`(보조: 승인 코드 붙여 넣기) | 창 없는 자식 `agy acp --login` 이 낸 Google 인증 주소를 login 응답과 `login_state` 의 `url` 로 돌려준다(CLI 는 브라우저를 열지 않는다) | "이 주소를 열어 로그인하고, 마지막 화면의 승인 코드를 복사해 아래 칸에 붙여 넣으세요" + `승인 코드` 칸과 `코드 보내기` 버튼. `login_state` 폴링(`awaiting_code` → `exchanging` → `succeeded` \| `failed` \| `cancelled` \| `timeout`, 5분 한도). 성공하면 `agy usage --json` 한 번으로 카드 상태를 확정한다. 실패·시간 초과·주소 없음이면 수동 로그인 안내를 보인다 | `취소` 버튼(자식 트리 종료) | `⋯` > `재인증`(새 흐름) | 지원하지 않는다(501 `not_implemented`, "agy 를 실행해 /logout 을 입력하세요", A-16) |
| `claude.cli`·`codex.cli`(웹 방식) | 창 없는 자식 프로세스가 CLI 의 브라우저 OAuth 를 한다. 인증 주소는 login 응답과 `login_state` 의 `url` 로 돌려준다 | "브라우저에서 로그인을 마치면 자동으로 이어집니다". `login_state` 폴링(`awaiting_browser` → `succeeded` \| `failed` \| `cancelled` \| `timeout`, 5분 한도). 성공하면 상태 명령 한 번(`claude auth status`·`codex login status`)으로 카드 상태를 확정한다 | `취소` 버튼(자식 트리 종료) | `⋯` > `재인증`(새 흐름) | `claude.cli` 는 서비스가 창 없이 `claude auth logout`(200 `{kind:"cli"}`), `codex.cli` 는 새 터미널 창에서 `codex logout` |

- 응답의 `url` 이 `https:` 주소(아이디·비밀번호가 없고 2,048자 이하)이면 진행 표시에 "브라우저가 열리지 않으면 이 주소를 여세요" 링크(`rel="noopener noreferrer"`, 새 탭)를 보인다. 그 밖의 주소는 링크로 쓰지 않는다. 터미널 안내 문구는 응답 `kind` 가 `terminal` 일 때만 보인다.
- 활성 경로의 `연결 해제` 는 확인 대화상자를 거치고, 서버 거부는 행의 줄에 보인다(5.3절).


터미널 로그인(상태 명령이 있는 경로)과 터미널 로그아웃(`codex.cli`) 뒤의 상태 재확인은 runtime 의 `start_poll` 이 한다: 5초 간격으로 최대 5분 동안 상태 명령을 다시 돌려 끝 조건이 되면 그 상태를 캐시에 둔다(로그인은 상태가 `logged_out`·`unknown`·`logging_in` 이 아니게 될 때, 로그아웃은 `logged_out`·`not_installed`·`expired` 가 될 때). 같은 Route 의 새 폴링은 세대 번호로 이전 폴링을 끝낸다. FE 는 `GET /api/providers` 만 다시 읽는다. 상태 명령이 없는 `gemini.agy` 는 폴링하지 않는다(로그인은 `login_state` 로 본다) `[관찰 runtime.start_poll]`. 후속 항목은 A-39 다.

### 5.6 FE 모듈 분리

`app.js` 는 3,300줄이 넘는 한 파일에 보기를 더하는 구조라 보기를 새 파일로 나눈다 `[관찰]`.

- 보기 등록부는 36f 4절의 설계를 그대로 쓴다: `app.js` 가 `window.WaskDash = Object.freeze({registerView, writeFetch, onSse})` 를 만들고, 보기 파일이 `WaskDash.registerView('<id>', mount)` 로 자신을 등록한다. 보기 파일은 자기 `EventSource` 를 열지 않고 `onSse` 를 쓴다. 도움 함수(`h` 등)는 보기 파일 안에 작게 둔다. 36e 와 36f 가 같은 등록부 하나를 쓴다(A-22).
- 등록부 코드는 B4 가 넣었다(`app.js` 의 `createRegistry(d)`: 보기 패널과 SSE 연결을 주입받는 순수 팩토리, `makeWriteFetch(fetchFn)`: 쓰기 요청에 토큰을 붙이는 도우미, 끝의 `window.WaskDash = Object.freeze({registerView, writeFetch, onSse})`) `[관찰 app.js]`. 36f G3 는 그것을 그대로 쓴다.
- B4 의 `app.js` 변경: `VIEWS`·`PANEL_TITLE` 에 `providers`(제목 "모델 선택") 한 줄씩, 5.2절 가드, `ERRORS` 의 새 분류 문구, 상단 `모델 선택 필요` 배지. G3 는 `playground` 한 줄씩을 더한다.
- 새 파일: `dashboard/providers.js`(B4), `css/dashboard-providers.css`(B4). playground 는 `dashboard/playground.js`, `css/dashboard-playground.css`(36f). `index.html` 에는 각 묶음이 `<script src="/static/<이름>.js" defer>` 와 CSS 링크를 한 줄씩 더한다(인접 줄 충돌은 나중 묶음이 푼다).
- 정적 서버는 이 이름들을 이미 받는다(`_STATIC_NAME`, `.js` 는 `dashboard/`, `.css` 는 `css/`) `[관찰 dashboard_server.py:32, 308-327]`.

## 6. API, 설정, 모듈

### 6.1 API 표

공통: JSON UTF-8, `Cache-Control: no-store`, CORS 헤더 없음, 응답에 `schema: 1`. 오류 본문은 연결 계층(`ConnectError`)이 `{"schema": 1, "error": "<code>", "message": "<한국어 한 줄>", …추가 필드}` 로 내고, W1~W7 거부는 `{"error", "message"}`(P5a 형식, `schema` 없음), 그 밖의 대시보드 404 는 `{"error": "not found"}` 다. 형식이 셋이다(A-37). 응답 어디에도 CLI 원문, 이메일, 조직, 토큰, 승인 코드, 키 값이 없다. 쓰기(POST)는 모두 P5a 의 W1~W7(Host, 경로·메서드, Origin, Sec-Fetch-Site, `X-Wowf-Token`, 본문 형식·크기, 속도)을 지나고 감사 로그에 남는다. 감사 action 이름은 표의 마지막 열이다.

| 메서드·경로 | W1~W7 | 요청 | 응답 | 오류 | 감사 action |
|---|---|---|---|---|---|
| `GET /api/providers` | 읽기(Host 만). 쿼리가 붙으면 404 | 없음 | `{schema, rev, selection:{route, model, effort}, ready, setup:{needed, reason}, routes:[{id, provider, label, auth, policy, selectable, badges[], status:{state, reason, message, version, expires_at, checked_at, env_keys[], notes[]}, gate:{passed, reason}, models:[{id, label, class, default, resolved:{model, label, source, stale}}], model, efforts:[{id, label, default, resolved:{value, source, stale}}](그 Route 가 지원하는 깊이만, 없으면 `[]`), effort, login:{kind:"terminal"\|"browser", in_progress}, notice:{group, key, version, acked}\|null}], notices:{<group.key>:{version, title, body}}, tiers_ignored}`. 서브프로세스를 띄우지 않는다 | | |
| `POST /api/providers/select` | 전부. 속도 분당 10 | `{route, model\|null, effort?, rev}`(`model` 은 단계 id, `null` 이면 기억된 단계. `effort` 는 그 Route 가 지원하는 깊이 id, 없으면 기억된 깊이) | 200 `{schema, selection:{route, model, effort}, rev}` | 409 `rev_conflict{rev}`, 409 `not_eligible`, 409 `adapter_missing`, 409 `notice_required{route, group, version}`, 409 `policy_blocked`, 422 `invalid`, 500 `settings_save_failed` | `provider_select` |
| `POST /api/providers/{id}/check` | 전부. Route 당 10초 1회 | `{}` | 200 `{schema, status}` | 404 `unknown_route`, 409 `not_installed`, 409 `adapter_missing`, 429 | `provider_check` |
| `POST /api/providers/{id}/login` | 전부. Route 당 분당 3 | `{}`, 또는 공급자의 보조 방식 `{"mode":"code"}`(`gemini.agy` 만. 그 밖은 422 `invalid`) | 202 `{kind:"browser", login_id, receive:"loopback"\|"paste"\|"acp", expires_at, url?}`(`claude.oauth` 은 loopback·paste. `claude.cli`·`codex.cli` 는 loopback, `gemini.agy` 는 기본 acp(`url` 은 `null`)·`mode:"code"` 면 paste 이고 `url` 은 공통 규칙을 통과한 https 주소 또는 `null`, 터미널 안내 `command` 는 없다). 진행은 `login_state` 로 본다. `url` 은 FE 가 https 일 때만 링크로 쓴다 | 409 `not_installed`, 409 `version_unsupported`, 409 `login_in_progress`, 409 `notice_required`, 409 `policy_blocked`, 409 `adapter_missing`, 409 `cli_unsupported_install`(`.cmd`·`.bat` 설치의 웹 로그인), 501 `terminal_unavailable{command}` | `provider_login` |
| `GET /api/providers/{id}/login/{login_id}` | 읽기 | 없음 | `{schema, state, error_code?, url?}`(코드 원문 없음. `url` 은 웹 로그인이 인증 주소를 얻으면 공통 규칙을 통과한 https 주소) | 404 `unknown_route`·`not_found` | |
| `POST /api/providers/{id}/login/{login_id}/code` | 전부 | `{code}`(붙여넣기 방식만, 길이 상한 1KB) | 200 `{state:"exchanging"}` | 409 `bad_state`, 409 `adapter_missing`, 422 `bad_code` | `provider_login_code`(값 없음) |
| `POST /api/providers/{id}/login/{login_id}/cancel` | 전부 | `{}` | 200 `{state:"cancelled"}` | 404, 409 `adapter_missing` | `provider_login_cancel` |
| `POST /api/providers/{id}/logout` | 전부. Route 당 분당 3 | `{}` | oauth 200 `{revoked, deleted}`. `claude.cli` 200 `{kind:"cli"}`(창 없이 `claude auth logout` 실행). `codex.cli` 202 `{kind:"terminal", command}` | 404, 409 `adapter_missing`, 409 `not_installed`, 501 `terminal_unavailable`, 501 `not_implemented`(`gemini.agy`: 로그아웃 하위 명령이 없다), 502 `logout_failed`(`claude.cli` 종료 코드 0 아님) | `provider_logout` |
| `POST /api/providers/{id}/ack` | 전부 | `{group:"notice"\|"transfer", version}` | 200 `{ack}` | 404 `unknown_route`, 422 `invalid`(고지가 없는 Route 이거나 `group` 이 다름), 422 `version_mismatch`(현재 문안 버전과 다름), 500 `settings_save_failed`. 어댑터가 없는 Route 도 받는다 | `provider_ack` |
| `GET /api/state` | 읽기 | | 기존 + `connect:{route, ready, reason, rev}`(`rev` 는 선택 변경이 상태 이벤트에 보이게 한다) | | |
| `GET·POST /api/providers/claude.cli/install`, `GET …/install/{id}`, `POST …/install/{id}/cancel` | `claude.cli` 만. 시작 분당 2 | 시작 `{consent:true, version}`, 취소 `{}` | 정보 200 `{supported, version, platform, size, fetched, job}`, 시작 202 `{id, state, version, received, total}`, 상태 200 같은 모양(+`reason`, `message`) | 422 `consent_required`·`invalid`, 409 `already_installed`·`install_in_progress`·`version_mismatch`·`unsupported_platform`, 404 `not_found` | `provider_install`, `provider_install_cancel` |

- `command` 는 표시용 문자열이다(예: `agy`). 서버는 이 값을 다시 받지 않는다.
- 속도 제한은 Route 별로 센다. `rate_rule` 의 세 번째 값이 속도 키이고 `<action>:<Route id>` 다(`select` 는 `provider_select` 하나). 키가 없으면 서버가 action 으로 센다.
- **위임 지점(B1).** `dashboard_server.py` 에 확장 모듈 목록 `API_EXTENSIONS`(지금 `[connect.api]` 하나)를 둔다. 각 모듈은 두 함수를 낸다:
  - `write_route(path, method) -> (action, kind, max_body, rate_rule) | None`: P5a 의 `WRITE_ROUTES`(정확한 경로 표)에 없는 경로를 이 함수들이 차례로 해석한다(경로 변수 `{id}`·`{login_id}` 를 받기 위해서다). 4튜플이고 `rate_rule` 은 `None` 또는 `(횟수, 초, 속도 키)` 다. 경로 모양만 보고 Route 가 실제로 있는지는 보지 않는다(모르는 Route 도 W2~W7 을 지난 뒤 404 `unknown_route`).
  - `handle(handler, method, path, body, req_id) -> bool`: 처리했으면 True. 이 접두가 아니면 False 로 다음 모듈에 넘긴다. 쓰기에서 모듈이 False 를 돌려주면 서버가 404 로 감사한다.
  - 선택 함수 둘(없어도 된다): `methods_for(path) -> list`(405 의 `Allow` 헤더), `available(server) -> bool`(거짓이면 **감사 전에** 404. 연결 계층이 붙지 않은 서버). 확장 모듈이 없어도 같다.
  - 쓰기는 `_write()` 가 Host → 경로·메서드 → Origin → Sec-Fetch-Site → 토큰 → 본문 형식·크기 → 속도 판정을 끝낸 **뒤에** `handle` 을 부른다. 판정에서 거부되면 `_deny` 가 그 자리에서 감사에 남기고 응답한다(Origin·Sec-Fetch-Site·토큰 실패는 같은 코드끼리 묶어 남긴다). 판정을 통과한 요청의 **처리 결과**는 모듈이 `handler.finish_write(action, req_id, code, out, extra)` 로 감사와 응답을 함께 끝내서 남는다. 감사는 W1~W7 판정이 아니라 처리 결과와 함께 `finish_write` 가 남기는 것이다. 확장 모듈은 보안 판정을 하지 않고 본문을 직접 읽지 않는다(이미 읽은 `body` 를 받는다). 읽기(GET)는 `do_GET` 의 기존 분기 뒤에서 같은 목록의 `handle` 을 부른다.
  - 36f 는 `API_EXTENSIONS` 에 `playground` 모듈 한 줄을 더한다(G2). 이 브랜치의 목록은 `[connect_api, playground_api]` 다 `[관찰]`. 이후 API 가 늘어도 `dashboard_server.py` 는 목록 한 줄 밖에는 고치지 않는다.

### 6.2 모듈·파일 표

새 파일(B1 이 빈 틀과 `EPOCH_EXCLUDED`·wheel 골든 등록을 한 번에 한다. 표의 "채우는 묶음"이 내용을 쓴다):

| 파일 | 책임 | 채우는 묶음 | 답 캐시 재료 |
|---|---|---|---|
| `wask/connect/__init__.py` | 패키지 표시 | B1 | 제외 |
| `wask/connect/routes.py` | Route 매니페스트, `ROUTE_SIG_FILES`, `ADAPTERS`, `LINKED_STATES` | B1(행 넷), 어댑터를 붙이는 묶음(`ADAPTERS` 자기 행) | 제외 |
| `wask/wowweb_mcp.py` | 웹 문서 읽기 MCP 서버(`web_fetch`, 36a 6.2) | 웹 도구 | codex·agy 경로 서명 재료(전역 epoch 제외) |
| `wask/connect/models.py` | 모델 단계 표(단계 id 선택지) | B1 | 제외(해석한 모델 id 는 서명에 들어간다) |
| `wask/connect/model_tiers.py` | 단계 정의, 제공자별 해석 규칙 표, 목록 파서·고르기(순수 함수) | 단계 해석 | 제외(해석한 모델 id 는 서명에 들어간다) |
| `wask/connect/model_directory.py` | 제공자 모델 목록 조회·TTL·저장(`model_cache.json`), 단계 → 모델 | 단계 해석 | 제외(해석한 모델 id 는 서명에 들어간다) |
| `wask/connect/gate.py` | Policy Gate 순수 함수 | B1 | 제외 |
| `wask/connect/errors.py` | 오류 분류 상수와 매핑 | B1 | 제외 |
| `wask/connect/status.py` | 상태 캐시, 재확인 | B1(틀), B2(CLI 연결) | 제외 |
| `wask/connect/selection.py` | `selection` 검증기, 선택 적용 | B1 | 제외 |
| `wask/connect/notices.py` | 고지 문안과 버전 | B1(틀), B3a·B5·B6(문안) | 제외 |
| `wask/connect/runtime.py` | `ConnectRuntime`, `Resolved`, 경로별 ask 함수 | B1 | 제외 |
| `wask/connect/api.py` | `/api/providers*` 처리 | B1 | 제외 |
| `wask/connect/cli_locate.py`, `child_env.py`, `jobobj.py`, `spawn.py`, `terminal.py` | CLI 공통 | B2 | 제외 |
| `wask/connect/claude_cli_auth.py` | `claude.cli` 상태·웹 로그인·로그아웃 명령 | B2 | 제외 |
| `wask/connect/claude_fetch.py`, `install_api.py` | 공식 claude 받기·검증·설치, 받기 API(`API_EXTENSIONS` 에서 `connect.api` 앞) | W6([36g](36g-direct-oauth-agent.md)) | 제외 |
| `wask/connect/web_login.py` | CLI 웹 로그인 공용 흐름(`claude.cli`·`codex.cli`, `gemini.agy` 보조 로그인) | B2·B5 | 제외 |
| `wask/connect/acp_login.py` | `agy acp` 의 ACP `initialize`·`authenticate` 한 번(`gemini.agy` 자동 로그인) | B6 | 제외 |
| `wask/connect/oauth/__init__.py`, `pkce.py`, `receive.py`, `vault.py`, `refresh.py`, `adapters.py` | OAuth 엔진 | B3a | 제외(`adapters.py` 는 경로 서명 재료) |
| `wask/connect/claude_oauth_auth.py` | `claude.oauth` 인증 공급자 | B3a | 제외 |
| `wask/executors/anthropic_messages.py`, `wask/executors/loop.py` | 전송 계층, `ToolLoop`/`LoopExecutor` | B3b | 제외(경로 서명 재료) |
| `wask/tool_host.py` | 도구 호스트 | B3b | 제외(경로 서명 재료) |
| `wask/connect/codex_auth.py`, `wask/executors/codex_cli.py` | Codex | B5 | 제외(`codex_cli.py` 는 경로 서명 재료) |
| `wask/connect/agy_auth.py`, `wask/executors/agy_cli.py` | `agy` | B6 | 제외(`agy_cli.py` 는 경로 서명 재료) |
| `dashboard/providers.js`, `css/dashboard-providers.css` | 모델 선택 뷰 | B4 | 해당 없음 |

고치는 기존 파일과 구역:

| 파일 | 구역 | 묶음 |
|---|---|---|
| `claude_runner.py` | `ask`, `ask_stream` 의 `executor` 인자와 능력 적용 | B1(epoch 1회) |
| `prompts.py` | `WEB_OFF_PROMPT` 상수 추가 | B1(같은 커밋) |
| `service.py` | `Job`, `AskService.__init__`·`on_q`·`_work`·`_tier_thread`·`_on_tier`·`_salvage`·`state`, `_serve`, `EPOCH_EXCLUDED` | B1 |
| `settings_store.py` | 2.6절 표 | B1 |
| `dashboard_server.py` | `/api/providers*` 위임 한 곳, `start(connect=…)` | B1 |
| `dashboard/app.js` | 5.6절(등록부는 B4·G3 중 먼저 통합되는 쪽, `VIEWS`·`PANEL_TITLE`·가드·`ERRORS`·배지) | B4 |
| `dashboard/index.html` | `providers.js` 스크립트와 CSS 링크 한 줄씩 | B4 |
| `tray_app.py`, `test_tray.py` | 메뉴 이름, 상태 줄 | B4 |
| `dashboard/dev_mock.py` | `/api/providers*` 목업 | B4 |
| `testdata/wheel_files.txt` | 새 파일 목록 | B1 |
| `test_cache_route.py` | `DEV_DIRS` 에 `testdata` 를 더한다. 분류 시험(`package_modules`)은 `tools/wowf_ask` 아래 `.py` 를 모두 훑으므로 `testdata/fake_cli/fake_cli.py`, `testdata/mock_oauth.py`, `testdata/mock_messages.py` 가 분류 대상이 되기 때문이다 `[관찰 test_cache_route.py:161-175]`. 지금 `testdata/` 에는 `.py` 가 없다 | B1 |
| `test_prompt_hashes.py` 골든 | `WEB_OFF_PROMPT` 추가 | B1 |

### 6.3 의존 방향

```
dashboard_server ──▶ connect.api ──▶ connect.runtime ──▶ connect.{routes, models, gate, status, selection, notices}
service ──▶ connect.runtime                              │
                                                         ├─▶ connect.*_auth ──▶ connect.{cli_locate, terminal, child_env, oauth.*}
                                                         ├─▶ claude_runner.ask(executor=…, popen=…, runner=…)   (하네스, 경계 1 위)
                                                         ├─▶ executors.{claude_cli, codex_cli, agy_cli, loop}   (경계 1 아래)
                                                         └─▶ tool_host ──▶ MCP 서버 모듈 5개
executors.loop ──▶ executors.anthropic_messages ──▶ (토큰 임대 콜백만 받는다. connect 를 import 하지 않는다)
settings_store  ◀── (검증기 주입) ── service
```

- `claude_runner`·`executors/*` 는 `connect` 를 import 하지 않는다(하네스는 실행기 계약만 안다, 실행기는 로그인 계층을 모른다, 36a 2절). 인증 헤더는 runtime 이 주입하는 credential provider(`credentials() -> dict`, 선택 `refresh() -> bool`)로 전송 계층에 준다. 공급자는 인증 공급자의 `credential_provider()` 가 낸다(B3a).
- `connect` 는 하네스 모듈(`categories`, `grounding`, `prefetch`)을 import 하지 않는다. `service` 도 import 하지 않는다(서명 함수 `cache_route` 는 runtime 이 인자로 받는다).

### 6.4 36f(playground)와의 접점

| 접점 | 36e 가 정한 것 | 36f 가 하는 것 |
|---|---|---|
| 보기 | `providers`(`?view=providers`, `providers.js`)는 36e. 등록부 `WaskDash.registerView` 는 36f 4절 명세 하나를 같이 쓴다 | `?view=playground`, `dashboard/playground.js`, `css/dashboard-playground.css`, `VIEWS`·`PANEL_TITLE` 한 줄씩, `index.html` 한 줄씩(G3) |
| 가드 | `setup.needed` 면 `playground` 도 `providers` 로 보낸다 | `ready=false` 를 받으면 "모델 선택으로" 버튼 |
| 상태 조회 | `GET /api/providers`(6.1절) | 그대로 읽는다. 쓰지 않는다 |
| 선택 반영 | `ConnectRuntime.resolve(route=None, model=None) -> Resolved` 와 `Resolved.ask_fn` | 요청마다 resolve 한다. 경로 지정은 Gate 를 똑같이 지나고 매니페스트 `selectable=False` 경로도 허용된다 |
| 답 캐시 | `Resolved.cache_route` 를 준다 | playground 답은 답 캐시에 쓰지 않는 것을 권고한다(36f 가 정한다) |
| 서버 경로 | `/api/providers*` | `/api/playground/*` 전부(`ask`, `cancel`, `sessions`, `trace/<qid>`, `capabilities`)를 36f 의 `wask/playground.py` 가 처리한다. `dashboard_server.py` 에는 `API_EXTENSIONS` 목록에 한 줄을 더한다(G2, B1 뒤. 이 브랜치의 목록은 `[connect_api, playground_api]` 이고, HTTP 처리는 `wask/playground_api.py`, 서비스 입구는 `wask/playground.py`(G1)다). 쓰기 두 경로는 W1~W7 판정 뒤에 넘어온다(6.1 위임 지점) |
| SSE | `/api/stream` 의 기존 이벤트와 `state` 의 `connect` 요약 | 이벤트 이름 `pg_trace` 하나만 더한다(G2). `_stream` 은 버스 이벤트를 이름과 상관없이 흘리므로 서버 수정 없이 버스 publish 만으로 된다(36f 가 확인). 보기 파일은 `onSse` 로 받는다 |
| 설정 | `settings.json` 의 `selection`, `ack.notice`, `ack.transfer` | 설정 키를 쓰지 않는다. playground 토글은 요청 본문과 화면의 `localStorage`(`wowf-pg-*`) |
| 질의별 경로 지정 | `resolve(route, model)`, `readiness()` | 입구가 접수 때 `resolve(route, model)` 스냅샷을 `Job.route` 에 넣고 Gate 거부를 409 로 돌려준다(G6, 36f 3.4). `readiness()` 는 `/api/providers` 의 `ready`·`setup` 과 같은 계산에 경로별 추론 전 Gate 결과를 더해 `capabilities.connect` 로 간다 |
| 쓰기 보안 | P5a 의 `WRITE_ROUTES`·`write_guard` | 같은 조건을 쓴다 |
| 새 파일 등록 | B1 이 36e 파일만 등록한다 | 36f 파일(`wask/playground.py`, CSS)은 36f 묶음이 `EPOCH_EXCLUDED`·wheel 골든에 넣는다(정렬된 자리) |

## 7. 작업 묶음 분할

### 7.1 분할표

전제: **P5a 가 들어간 기준에서 시작한다**(통합 브랜치에 들어 있다). B1 이 인터페이스(파일 이름, `Resolved`, `Route`, API, 설정 키)를 먼저 고정하고 빈 틀을 main 에 넣으면 나머지는 서로 다른 파일만 고친다. 규모: S 1~2일, M 3~5일, L 1~2주(36 6절과 같다) `[추정]`.

| 묶음 | 내용 | 선행 | 고치는 파일 | 수용 기준 | 시험 | 규모 | 병합 순서 | 충돌 위험 |
|---|---|---|---|---|---|---|---|---|
| **B1** 연결 계층 코어·인터페이스 고정 | Route 매니페스트, 모델 카탈로그, Gate, 오류 분류, 상태 캐시 틀, `selection` 검증, `ConnectRuntime`, `/api/providers*` 처리 틀(로그인·로그아웃은 `auth_impl` 호출만), 설정 저장소 확장, 서비스의 질의별 스냅샷, 실행기 주입과 능력 적용(epoch 1회), 새 파일 빈 틀과 등록 | P5a 병합 | 6.2 표의 B1 행 전부 | (1) 앵커 셋 불변(`62daab772287`, `5cda3634d7f72b34`, `CACHE_SCHEMA 2`). (2) epoch(DB·위키 제외)는 claude.cli 추론 깊이 인자 커밋이 정한 `d80aacc87d2d` 이고 이후 커밋에서 그대로다. 이 값은 `docs/11` 45절 릴리스 메모에 있다. (3) 선택 없음·`claude.cli`·`haiku` 의 답 서명이 지금과 같다. (4) 질의 도중 선택을 바꿔도 그 질의의 조회·저장 서명이 같다. (5) 가짜 실행기(`web="none"`)로 웹 도구가 빠지고 접미가 붙는다. (6) P5a 의 부정 시험 표가 새 쓰기 경로에도 통과. (7) 기존 시험 전부 통과, argv·원시 루프·파사드 골든 불변 | Gate 표, 설정 검증, runtime 스냅샷, `test_cache_route` 확장, API 부정 시험 | L | 1 | 낮음(다른 묶음 시작 전) |
| **B2** `claude.cli` 상태·로그인·환경 | `cli_locate`, `child_env`(거부 목록), `jobobj`, `spawn`, `terminal`, `claude_cli_auth`, 실패 뒤 재확인, 명령줄 길이 계측 | B1 | B2 행 파일, 시험, `testdata/fake_cli/` | 가짜 CLI 시나리오 전부(8절), 자식 환경에 인증 변수 없음, 구성한 환경에서 `--version`·상태 명령 성공(가짜), 취소 뒤 자식 프로세스 0, 길이 계측 보고. `executors/claude_cli.py`·`claude_runner.py` 바이트 불변 | 8.1 | M | 2 | 낮음 |
| **B3a** OAuth 엔진·vault·갱신 | PKCE, 받기(루프백·붙여넣기), 어댑터 틀 (가)(나), DPAPI vault, 갱신 coordinator, `claude_oauth_auth`, 고지 문안, 모의 인증 서버 | B1 | B3a 행 파일 | 36b T01·T02·T04·T05·T11(모의), 로그인 취소·시간 초과, 로그아웃 뒤 vault 파일 없음, 비밀 문자열이 vault 밖에 없음 | 8.3 | L | 4 | 낮음 |
| **B3b** 전송·`ToolLoop`·도구 호스트 | Messages 전송(표준 라이브러리), `LoopExecutor`, `ToolHost`(프로세스 안, stdio 폴백), 모의 Messages 서버 | B1(B3a 와 병렬. 토큰은 콜백 가짜로 시험) | B3b 행 파일 | 모의 서버로 `--fake` 와 같은 모양의 결과, 도구 5개 디스패치, 구조화 답·스키마 거부·턴 상한·취소·401 갱신·429 분류, import 경계 | 8.3 | L | 5 | 낮음 |
| **B4** FE 모델 선택 뷰·가드·트레이 | `app.js` 변경(5.6), `providers.js`, `dashboard-providers.css`, `index.html` 한 줄씩, `dev_mock.py`, 트레이 이름·상태 줄 | B1(API 계약) | B4 행 파일 | 두 테마 1280px 화면, 가드(고리 없음, `나중에`), 키보드 조작, 경로별 상태 화면, 고지 대화상자, 트레이 메뉴 7항목 | 8.5 | M | 3 | 중간(`app.js`·`index.html` 은 36f G3 도 고친다. 7.2 규칙) |
| **B5** Codex 어댑터 | `codex_auth`, `codex_cli` 실행기, 가짜 codex | B2 | B5 행 파일 | 가짜 CLI 로 상태·이벤트·격리 위반 폐기, 전송 고지 확인 전 선택 거부 | 8.4 | L | 6 | 낮음 |
| **B6** `agy` 어댑터 | `agy_auth`, `agy_cli` 실행기, 가짜 agy, salvage 끔 | B2 | B6 행 파일 | B5 와 같음 + `unknown` 에서 질의 결과로 상태 갱신, `연결 확인` 호출 1회 | 8.4 | L | 7 | 낮음 |
| **B7** 다른 앱 자격 증명 읽기(C18b) | 동의 뒤 읽기, 원문 비보존 | B3a | `connect/oauth/import_creds.py`(새) | 동의 없으면 읽지 않음, 원문이 어디에도 없음 | 36b T07 | M | 9 | 낮음 |
| **B8** 문서 개정 | 1.3절 표 전부 | B1~B4 병합 | `docs/36`, `36b`, `36c`, `22`, `12`, `privacy`, `36d` | 1.3절 각 행이 고쳐짐, 문서 시험 통과 | 문서 시험 | S | 8 | 문서만. 다른 묶음은 이 문서들을 고치지 않는다 |

- 아침 라이브 시험에 필요한 최소 묶음은 B1, B2, B3a, B3b, B4 다. B5·B6 는 로그인·상태 시험과 활성 경로 질의에 쓸 수 있다. 이 빌드에서는 B3a 가 빈 틀이라 `claude.cli`·`codex.cli`·`gemini.agy` 시험만 할 수 있다(`claude.oauth` 의 O1~O3 제외, 12절).
- 36f 묶음(G0~G6)과의 순서는 7.2절 끝의 한 줄이다.

### 7.2 공유 파일과 병합 규칙

| 파일 | 고치는 묶음 | 구역 | 규칙 |
|---|---|---|---|
| `service.py` | 36e 는 B1 만. 36f 는 G1(`_serve`, `EPOCH_EXCLUDED`)·G4a·G5 | 2.7 표, 36f 6절 | B1 → G1 순. 36e 의 다른 묶음은 runtime·connect 안에서 해결한다 |
| `dashboard_server.py` | B1, 36f G2 | B1: `API_EXTENSIONS` 위임 지점(6.1). G2: 목록에 `playground` 한 줄 | G2 는 B1 뒤 |
| `app.js`, `index.html` | B4, 36f G3 | 등록부(먼저 통합되는 쪽), `VIEWS`·`PANEL_TITLE` 한 줄씩, 스크립트·CSS 줄 | 나중 묶음이 인접 줄 충돌을 푼다 |
| `settings_store.py` | B1 만 | 2.6 표 | |
| `claude_runner.py`, `prompts.py`, `executors/claude_cli.py` 와 그 밖의 `EPOCH_FILES` | B1 의 주입 커밋만 | 2.7 표 | 이후 묶음의 수용 기준에 "epoch = B1 이 기록한 값" |
| `EPOCH_EXCLUDED`, `testdata/wheel_files.txt` | B1(36e 파일 전부), 36f(자기 파일) | 정렬된 자리 | 계획에 없던 파일을 더한 묶음은 rebase 뒤 정렬된 자리에 넣는다 |
| `routes.py` | B1, 어댑터를 붙이는 묶음의 `ADAPTERS` 행 | 행 단위 | |
| `dev_mock.py` | B4, 36f G3 | 서로 다른 함수 | G3 는 B4 뒤 |
| 36·36b·36c·22·12 | B8 만 | 1.3 표 | |

36e·36f 를 합친 병합 순서(한 줄): **G0(=P5a) → B1 → G1 → B2 → B4 → G2 → G3 → B3a → B3b → G4a → G6 → B5·B6 → B8 → B7**, G4b·G5 는 사용자 확인 뒤 별도 게이트. 각 묶음은 구현, 독립 검수, 병합 순서이고, 묶음 보고(`D:/work-github/tmp/<작업명>/REPORT.md`)에 HEAD 해시, 시험 수치, 앵커와 epoch 값, `[미검증]` 을 적는다(저장소 규칙).

### 7.3 통합 브랜치 운용

아침 라이브 시험에 필요한 B1, B2, B3a, B3b, B4 는 main 순차 병합으로는 시간 안에 끝나지 않는다. 그래서 통합 브랜치 `integ/p5-login` 을 둔다(지시자 결정 2026-12-08).

1. `integ/p5-login` 은 P5a 가 들어간 main 에서 만든다. 워크트리는 `D:/worktrees/wow-f/integ-p5-login`.
2. B1 을 먼저 구현·독립 검수하고 통합 브랜치에 병합한다. B1 이후의 묶음 브랜치는 통합 브랜치의 B1 병합 커밋에서 갈라져 병렬로 구현한다.
3. 독립 검수를 통과한 묶음부터 차례로 통합 브랜치에 병합한다(위 한 줄의 순서를 따르되, 검수가 늦은 묶음이 뒤의 묶음을 막지 않게 서로 다른 파일만 고친 묶음은 순서를 바꿔도 된다). 병합마다 전체 시험과 앵커·epoch 확인을 돌린다.
4. 사용자는 아침에 통합 브랜치 체크아웃으로 9절 체크리스트를 진행한다.
5. **main 병합은 아침 라이브 시험 뒤 사용자 판단으로 한다.** 통합 브랜치는 그때 main 으로 fast-forward 또는 병합 커밋으로 들어가고, 실패한 묶음은 통합 브랜치에서 되돌린 뒤 따로 고친다.

## 8. 시험 계획

### 8.1 가짜 CLI (B2·B5·B6)

`testdata/fake_cli/` 에 Python 스크립트 하나와 시나리오 JSON 을 둔다. `CliLocator` 의 사용자 지정 경로로 `[sys.executable, fake_cli.py, --scenario, <이름>]` 을 가리킨다(실제 CLI 를 찾지 않는다).

| 시나리오 | 가짜 출력 | 기대 |
|---|---|---|
| `logged_out` | 상태 종료 코드 1, `authMethod:"none"` | `logged_out`, `setup.reason="logged_out"` |
| `logged_in` | 종료 0, `claude.ai`, 만료 40일 뒤 | `logged_in`, 만료 표시 |
| `expiring` | 만료 2일 뒤 | `expiring`, 강조, `ready=true` |
| `expired` | 만료 지남 | `expired` |
| `api_key` | `authMethod:"api_key"` | `policy_blocked` |
| `env_key` | 부모 환경에 `ANTHROPIC_API_KEY` | 자식 환경에 없음, 행에 이름만, 값은 어디에도 없음 |
| `version_low` | `--version` 이 최소 미만 | `version_unsupported`, 실행 전 차단 |
| `version_high` | 시험한 최고 초과 | 경고만, 실행 |
| `rate_limit` | 질의 실패 + 상태 로그인됨 | "알 수 없는 실행 오류"(문구 픽스처가 모이기 전), salvage 함 |
| `auth_fail` | 질의 실패 + 재확인 로그아웃 | `auth_required`, salvage 없음 |
| `status_garbage` | 파싱 불가 | `unknown` |
| `grandchild` | 손자 프로세스를 띄우고 멈춤 | 취소 뒤 프로세스 0(Job Object) |
| `codex_shell` / `agy_shell` | 셸 실행 이벤트(허용 밖 항목 형식 전반) | `isolation_violation`, 결과 폐기, Route 차단 |
| `login_ok` 외 agy 로그인(`fake_agy.py acp --login`) | 실제 문구대로 주소·붙여 넣기 안내를 내고 stdin 한 줄을 읽는다. 맞는 코드면 0, 틀리면 `invalid_grant` 문구와 1, EOF 면 `login cancelled` 와 1. `login_token_fail`·`login_no_url`·`login_silent`·`login_exit_now`·`login_grandchild`, `usage` 결과(`login_ok_usage_auth`·`login_ok_usage_garbage`) | 사유 코드(`invalid_code`·`token_exchange_failed`·`cancelled`·`login_failed`), 시간 초과, 트리 종료, 성공은 `usage` 1회와 모델 호출 0회, 코드 값은 기록·로그·응답 어디에도 없음(기록에는 맞았는지·길이·줄 끝 모양만) |
| `acp_ok` 외 agy 자동 로그인(`fake_agy.py acp`) | ACP JSON-RPC: `initialize` 에 실제 모양의 `authMethods`, `authenticate` 에 시나리오대로 성공·오류(`acp_error`)·취소 문구 오류(`acp_denied`)·무응답(`acp_silent`)·응답 없는 종료(`acp_exit0`·`acp_exit1`)·`oauth-personal` 없음(`acp_no_oauth`)·initialize 오류·무응답(`acp_init_error`·`acp_noinit`)·손자(`acp_grandchild`)·클라이언트에 요청(`acp_ask`)·잡음 줄(`acp_noisy`)·다른 id 응답 뒤 오류(`acp_stray_error`)·usage 실패(`acp_ok_usage_auth`). EOF 에는 0 으로 끝난다. 기록은 메서드 이름·methodId·클라이언트 답의 오류 코드·환경 변수 이름만 | 결과 코드(`auth_failed`·`cancelled`·`acp_unsupported`·`login_failed`), 취소·시간 초과의 트리 종료, 성공·실패 뒤 트리를 끝내지 않음, 성공은 `usage` 1회와 모델 호출 0회 |

### 8.2 변이 시험

- 인증 변수 거부 목록을 비우면 `env_key` 시험이 실패한다.
- `Job.route` 대신 `self.cache_route` 를 쓰게 되돌리면 "질의 도중 선택 변경" 시험이 실패한다.
- Gate 의 `notice_required` 검사를 빼면 선택 시험이 실패한다.
- agy 붙여 넣기 로그인: stdin 을 `DEVNULL` 로 되돌리거나, 실패 문구 분류를 주소 뒤에서 건너뛰거나, 코드의 공백·제어 문자 정리나 길이 상한을 빼거나, 두 번째 코드를 받거나, 성공 확인을 `status()`(모델 호출)로 바꾸거나, `usage` 종료 코드를 무시하거나, 차단 중 로그인이 상태를 덮거나, 창 없음 플래그·트리 종료·시간 초과를 빼거나, 받기 방식을 loopback 으로 두거나, 예외 문구에 코드를 넣으면 `test_agy_adapter.LoginTest` 가 실패한다.
- agy 자동 로그인: `methodId` 를 바꾸거나, `authMethods` 확인을 빼거나, 응답을 id 로 맞추지 않거나, 에이전트 요청에 답하지 않거나, 오류 응답을 성공으로 읽거나, `usage` 확인을 빼거나, 한도를 빼거나, 취소가 트리를 끝내지 않거나, 성공 뒤 트리를 끝내거나, stderr 를 stdout 에 합치거나, 취소를 EOF(실패)로 읽으면 `test_agy_adapter.AcpChannelTest`·`AcpOutcomeTest`·`AcpLoginTest` 가 실패한다.
- 변이 시험은 원본 워크트리가 아닌 사본 폴더에서 돌린다(저장소 규칙).

### 8.3 모의 OAuth·Messages 서버 (B3a·B3b)

- `mock_oauth.py`: `127.0.0.1` 임의 포트의 `http.server`. 토큰 교환(코드·verifier 검증), 갱신(회전, `invalid_grant`), 폐기. 승인 단계는 시험이 콜백 주소를 직접 불러 흉내 낸다(브라우저를 열지 않는다, `webbrowser.open` 은 주입한 가짜).
- `mock_messages.py`: 대본(턴마다 응답 블록)을 받아 `tool_use` → `tool_result` 순환, `StructuredOutput` 호출, 스키마 위반, 401, 429, 500, 연결 끊김, 느린 응답(취소 시험)을 낸다. 리다이렉트를 주는 모드로 토큰이 다른 출처에 가지 않는지 본다(36b T05).
- 동시성: 스레드 8개와 프로세스 2개가 같은 vault 를 동시에 갱신해도 회전이 한 번(36b T04).
- 비밀 검사: 가짜 토큰 문자열로 전 구간을 돈 뒤 사용자 데이터 폴더 전체를 검색해 vault 파일 밖에 없음을 확인(36b T11).

### 8.4 실행기 시험

- 하네스 쪽은 가짜 실행기로 돈다(36a 2절 4항). 새 실행기는 녹화한 원시 출력(가짜 CLI, 모의 서버)으로 돈다.
- `test_executor_boundary` 에 `loop.py`·`anthropic_messages.py`·`codex_cli.py`·`agy_cli.py` 를 더한다.

### 8.5 FE 화면 시험 (B4)

- `dev_mock.py` 에 `/api/providers*` 목업(시나리오 쿼리로 상태를 바꾼다)을 더하고 로컬 http 서버로 띄워 playwright 로 연다. `file:` 주소는 막혀 있으므로 쓰지 않는다.
- 1280px, 라이트·다크, 테마 자동·호드·얼라이언스. 스크린숏은 임시 폴더(`D:/work-github/tmp/<작업명>/`)에 두고 저장소에 넣지 않는다.
- 확인 항목: 가드 이동과 `나중에`, 고리 없음(목업 404 때), 모든 경로 행의 상태별 문구와 고를 수 없는 이유, 질문에 쓸 경로 라디오의 켜짐·꺼짐과 방향키 선택, `⋯` 메뉴 키보드 조작, 활성 경로 연결 해제 확인, 고지 대화상자의 확인란·버튼 활성, `rev_conflict` 처리, 키보드만으로 선택·로그인·해제, `check_layout_stability.py` 통과. 모바일 폭은 보지 않는다.

## 9. 사용자 아침 라이브 시험 체크리스트

시작 방법(이 빌드, 워크트리 `<워크트리 경로>`, 브랜치 `integ/p5-login`):

- 워크트리에는 `data/`(로컬 DB·슬롯·collected)가 없다. 그 값은 메인 체크아웃 `<저장소 경로>` 에만 있다. dev 배치의 쓰기 위치는 `<--repo>\data\ask` 이고 `--repo` 기본값은 서비스 코드가 있는 저장소(워크트리)다 `[관찰]` `wask_paths.Paths.dev`, `service.py` 의 `--repo`.
- **A. 로그인 화면만 본다(권장 시작점)**: `<워크트리 경로>\tools\wowf_ask` 에서 `python -X utf8 -m wask serve`. 쓰기 위치가 워크트리 안 `data\ask`(저장소에서 제외됨)로 새로 생기므로 설정 파일이 없는 깨끗한 첫 실행 상태다. 게임 질문은 답하지 못한다(로컬 DB 없음). 메인 체크아웃의 서비스와 락 파일 위치가 달라 같이 떠 있어도 되지만 `[미검증]`(코드 읽기), 대시보드 주소가 서로 다르니 아래 주소를 확인한다.
- **B. 게임 질문까지 한다**: 같은 폴더에서 `python -X utf8 -m wask serve --repo <저장소 경로>`. 메인 체크아웃의 `data/` 를 쓴다. 같은 쓰기 위치 락 때문에 그 위치에서 이미 떠 있는 dev 서비스와 트레이를 **먼저 끝내야** 한다. 메인 체크아웃에 설정 파일이 이미 있으면 0단계의 깨끗한 상태는 아니다.
- **`wask app`(트레이)은 B 용으로 쓰지 않는다**: `--repo` 옵션이 없고 `--` 뒤 서비스 옵션으로만 넘기므로, 앱이 보는 `service.json` 위치와 서비스의 쓰기 위치가 갈릴 수 있다 `[미검증]`(코드 읽기). 그래서 `serve` 와 브라우저를 쓴다. 옵션 없는 `wask app` 은 A 와 같은 위치라 단계 0b(트레이)에만 쓴다.
- 대시보드 주소: 콘솔의 `[ask] 대시보드: http://127.0.0.1:<포트>/` 줄, 또는 `<쓰기 위치>\service.json`. 포트는 18000 부터 첫 빈 포트라 실행마다 바뀔 수 있다. 브라우저로 그 주소를 연다.
- 로그 위치: 서비스 로그는 `%LOCALAPPDATA%\wask\logs`(dev 변형 `wask-dev`), 쓰기 감사는 `<쓰기 위치>\ask\audit.jsonl`, 설정은 `<쓰기 위치>\ask\settings.json`.
- **이 빌드에서 할 수 있는 단계**: 0(A), 0b(옵션 없는 `wask app`), C1, X1 의 로그인·상태, G1, G2 의 `연결 확인`, 그리고 C2 의 질문에 쓸 경로 라디오와 게임 질문(B). 연결 해제(`⋯` 메뉴)는 `claude.cli`(서비스가 창 없이 `claude auth logout` 실행)와 `codex.cli`(터미널 `codex logout`)에서 된다. X·G 단계는 설치된 실제 CLI 가 있어야 하고 모델을 부르는 단계(G2 의 `연결 확인`은 모델 호출 1회)는 사용자 승인 뒤에만 한다.
- **이 빌드에서 할 수 없는 단계**: O1~O3(`claude.oauth` 는 `listed=False` 라 행이 없다), agy 로그아웃(서비스가 501 `not_implemented` 를 주고 화면은 `연결 해제` 를 "agy 를 실행해 /logout 을 입력하세요" 사유 문구와 함께 꺼서 보인다. agy 에는 로그아웃 하위 명령이 없고 대화형 안의 슬래시 명령뿐이다). playground(`?view=playground`)는 경로·모델을 골라 질의-답변만 하는 채팅이며 질의별 경로 지정(`options.route`)을 받는다.
- **주의**: 브라우저 승인 화면과 터미널 창에는 코드·주소·계정 정보가 보인다. 화면 공유나 녹화를 끄고 하고, 코드·토큰을 대화나 이슈에 붙여 넣지 않는다. 로그에는 비밀이 남지 않아야 하므로 실패 보고에는 감사 줄과 오류 코드만 보낸다.

| 단계 | 할 일 | 기대 화면 | 실패하면 볼 것 |
|---|---|---|---|
| 0 | A 로 시작해 대시보드를 연다 | 모델 선택 뷰로 이동, "처음 쓰기 전에…" 띠, 모든 경로 행(연동이 끝난 경로만 라디오가 켜짐) | 브라우저 콘솔, `GET /api/providers` 응답 |
| 0b | 옵션 없는 `wask app` 의 트레이 `모델 선택…` | 같은 뷰가 열린다 | 트레이 로그 |
| C1 `claude.cli` | 연결 안 됐으면 행의 `로그인`, 연결됐으면 `⋯` > `재인증` → 브라우저에서 로그인 완료(열리지 않으면 행의 주소를 연다) | `로그인됨`, 만료 표시 | 상태가 `unknown` 이면 CLI 버전(`claude --version`) |
| C1b 연결 해제 | `⋯` > `연결 해제`(활성 경로면 확인 대화상자) → 서비스가 `claude auth logout` 실행 | `로그아웃` 상태, 행이 목록에서 빠진다 | 감사 줄 `provider_logout` |
| C2 | 행의 질문에 쓸 경로 라디오(기본 단계). 질문은 B 로 시작했을 때만: 게임에서 질문 1개 | 선택 표시가 바뀐다. B 에서는 답이 오고 질문 상세의 경로 표시가 `claude_cli` | 질문 상세의 오류 코드 |
| X1 Codex | (설치돼 있으면) `OpenAI · Codex` 행의 `로그인`(브라우저가 열린다. 열리지 않으면 행에 보이는 주소를 연다) → 브라우저에서 승인. 이어서 `⋯` > `연결 해제`(터미널 `codex logout`) | 행이 `로그인됨` 으로 바뀐다(성공 뒤 상태 명령 한 번), 질문에 쓸 경로 라디오가 켜진다(고르면 전송 안내 확인). 해제 뒤 `로그아웃` | 로그인 명령이 창 없이 브라우저를 여는지, 출력 주소 형식(`[미검증]`), `unknown` 이면 `codex login status` 출력 형식 |
| G1 Gemini | `Gemini · Antigravity` 행의 `로그인` → 기본 브라우저에 Google 로그인 탭이 열린다(와스크 화면은 "브라우저 창에서 Google 로그인을 마쳐 주세요", 링크·코드 칸 없음) → 브라우저에서 계정을 고르고 동의 → 브라우저의 완료 화면을 닫고 와스크로 돌아온다 | 잠시 뒤 `로그인했습니다`, 행이 `로그인됨`(모델 호출 없이 `agy usage --json` 으로 확인). 이어서 터미널에서 `agy usage` 를 실행해 로그인돼 있는지, 인자 없는 `agy` 를 열어 다시 로그인하라고 하지 않는지 본다(토큰 공유 확인). `⋯` 메뉴의 `연결 해제` 는 꺼져 있고 "agy 는 와스크에서 로그아웃할 수 없습니다. agy 를 실행해 /logout 을 입력하세요." 가 보인다. 브라우저에서 취소하면 실패 문구와 `다시 시도`·`코드로 로그인` 버튼이 보인다(취소 때의 문구는 `[미검증]`) | 브라우저 탭이 열리지 않으면 `코드로 로그인` → 행의 `이 주소` 링크를 열어 동의 → 마지막 화면의 승인 코드를 `승인 코드` 칸에 붙여 넣고 `코드 보내기`. 그래도 안 되면 화면의 수동 로그인 안내대로 터미널에서 `agy` 로 로그인하고 `연결 확인`. 서비스 로그에는 승인 코드·토큰이 없어야 한다 |
| G2 | `연결 확인(호출 1회)` | `로그인됨` 으로 바뀜 | `authentication required` → 로그인 다시 |
| 불가 | X2, O1~O3, codex·agy 질문 실행, playground 질문, agy 로그아웃 | 이 빌드에서 하지 않는다(위 "할 수 없는 단계") | |
| 끝 | 결과를 조정 목록 A-17·A-18·K 항목에 적는다 | | |

## 10. 조정·결정 후 조정 목록

ID 규칙: `A-<두 자리 번호>`(설계 판단으로 정한 기본값과 열린 결정), `K-<두 자리 번호>`(구현 전 확인할 외부 사실). 번호는 다시 매기지 않고 이어 붙인다. 구현 중 새로 생긴 항목은 다른 에이전트가 표 끝에 다음 번호로 더한다. 결정이 나면 "상태"를 `확정(날짜, 근거)` 로 바꾸고 "선택한 기본값"을 결정 내용으로 고친다.

열 정의: **ID** / **내용**(무엇을 정해야 하나) / **선택한 기본값**(지금 구현이 따르는 것) / **바꿀 때 영향 범위**(파일·묶음·데이터) / **결정 필요 시점**(어느 묶음의 병합 전인가) / **상태**(`열림` 또는 `확정(…)`) / **출처**(36 의 Q·C 번호, 지시 번호).

| ID | 내용 | 선택한 기본값 | 바꿀 때 영향 범위 | 결정 필요 시점 | 상태 | 출처 |
|---|---|---|---|---|---|---|
| A-01 | 답 캐시 epoch 가 실행기 주입 때문에 한 번 바뀌는 것을 받아들이는가 | B1 의 주입 커밋 한 번만 바뀐다(답 캐시가 한 번 비워진다). 복제 대안은 결정 5 위반이라 기각 | 받아들이지 않으면 비 Claude 경로 전부(B3b·B5·B6)를 만들 수 없다 | B1 병합 전 | 확정(2026-12-08, 지시자 결정): 받아들인다. B1 주입 커밋에서 epoch 한 번 변경, 릴리스 메모(`docs/11` 45절)에 적는다 | U1, 36a 8 |
| A-02 | Route id 와 실행기 캐시 id | `claude.oauth`(목록에 없음)·`claude.cli`·`gemini.agy`·`codex.cli`, 실행기 id `claude_cli` 유지 | `claude_cli` 를 바꾸면 모든 답 캐시 무효 | B1 | 확정(2026-12-08, 지시자 기본값 승인) | 36b 2 |
| A-03 | 새 경로 답 서명의 어댑터 해시 | `cache_id` 에 `ROUTE_SIG_FILES` 해시 8자 | 전역 `EPOCH_FILES` 로 넣으면 어댑터 수정 때 전 경로 캐시 무효 | B1 | 확정(2026-12-08, 지시자 기본값 승인) | 2.8 |
| A-04 | 선택이 없을 때 질의 경로 | `claude.cli` 암묵 기본(현행 동작) | 질의 거부로 바꾸면 기존 사용자의 질문이 설정 전까지 실패 | B1 | 확정(2026-12-08, 지시자 기본값 승인) | U4 |
| A-05 | 첫 실행 가드의 강도 | 이동 + 세션 동안 `나중에` 허용 | 강제로 바꾸면 고리·막힘 위험 | B4 | 열림 | U4 |
| A-06 | 경로 순서 | 사용자 지시 순서(claude oauth, claude local, gemini, codex) | C12 순서로 바꾸면 `routes.py` 순서만 | B4 | 열림 | U2, C12 |
| A-07 | `권장` 배지 | `claude.cli` 에 단다(36 Q21 의 읽기: 기본 안내는 CLI) | 문구만 | B4 | 열림 | Q21 |
| A-08 | `claude.oauth` 를 활성 경로로 고를 수 있는가, 고지의 강도 | 고를 수 있다. 선택·로그인 전에 위험 고지 확인 한 번(36b 12 의 "막지 않는 안내"보다 강함) | 막지 않는 안내로 바꾸면 `notice_required` 코드 제거 | B1·B4 | 열림 | U2, 36b 12, 결정 10 |
| A-09 | 위험 고지 범위 | 36 Q6 권고(약관 금지 문구·집행 이력·계정 위험, 자격 증명 읽기 범위는 B7 때) | `notices.py` 문안, 버전 올리면 재확인 | B3a 병합 전 | 열림 | Q6(C32 iii) |
| A-10 | 모델 단계와 tier | 단계 `기본/라이트/미디엄/하이`(`default`·`light`·`medium`·`high`)는 모든 Route 공통 화면 라벨이고 구체 모델은 질의 때 제공자 목록으로 푼다(2.5절). 고른 단계 하나를 모든 tier 에, P5a `tiers` 는 화면에서 쓰지 않음 | tier 별 지정을 켜면 runtime·화면·설정 검증 확장 | B1 | 열림 | U2 |
| A-11b | `gemini.agy` 기본 단계 | 기본 단계는 가벼움(`hydrogen`, 깊이 `low`)을 따른다(`Rule.default_tier`·`tier_groups`·`tier_efforts`). 보통은 `neon` low, 높음은 `neon` high(Neon High 는 높음 단계를 고를 때만). 근거 3문항: hydrogen-low acc 85.5·12.3초, neon-low 82.5·21.7초, neon-medium 81.0·56.6초, neon-high 84.6·103초. 모델 id 는 코드에 없고 `agy models` 목록에서 푼다. 근거: 같은 6문항에서 Neon High 시간 중앙값 90.9초·acc 89.2, hydrogen-low 17.1초·acc 79.5(반복 2) | 규칙 한 줄 | gemspeed | 사용자 결정(2026-12-09) | |
| A-11c | `codex.cli` 기본 단계 | 기본 단계는 라이트(`luna`)를 따르고 깊이를 정하지 않으면 `low` 를 건다(`Rule.default_tier`·`tier_efforts`, 라이트 단계도 같다). 미디엄·하이는 깊이를 덮어쓰지 않는다. 모델 id 는 코드에 없고 `codex debug models` 목록에서 푼다. 목록이 없거나 `luna` 가 `low` 를 지원하지 않으면 그 인자를 붙이지 않는다. 근거 12문항: 모델 인자 없음 acc 80.3·p90 30.6초, luna+low acc 85.2·p90 23.1초 | 규칙 한 줄 | tiercmp | 사용자 지시(2026-12-09: claude 기본과 같은 추론 정도·시간) | |
| A-11 | `claude.oauth` 기본 단계 | 기본 단계는 라이트 단계를 따른다(`Rule.default_tier`, 가장 작은 계열 = 현행 비용대). 모델 id 는 코드에 없고 Models API 목록에서 푼다(2.5절) | 규칙 한 줄 | B1 | 열림 | |
| A-12 | OAuth 전송 방식 | 표준 라이브러리, 비스트리밍 먼저, `anthropic` 패키지 미사용 | SDK 를 넣으면 docs/33 7.1 기록과 의존 추가 컨펌 | B3b | 열림 | 1.2 iii |
| A-13 | OAuth 코드 받기 방식 | 루프백과 붙여넣기 둘 다 지원, 어댑터가 고른다 | 하나로 줄이면 `receive.py`·FE 입력 칸 | B3a | 열림 | 36b 13 표 |
| A-14 | 어댑터 (나)의 값(식별자·헤더·접두·scope)의 출처와 위치 | 문서·로그에 쓰지 않고 `adapters.py` 한 모듈의 상수, 구현 전 확인(K-01~K-04) | 없음 | B3a 착수 전 | 열림 | 36b 13 |
| A-15 | 로그아웃 때 지우는 범위 | 그 Route 의 vault 레코드와 잠금 파일, 원격 폐기 시도. 설정·동의 기록은 유지 | 동의까지 지우면 다음 로그인 때 고지 재확인 | B3a | 열림 | 36b 10.3 |
| A-16 | CLI 경로 로그아웃 | `claude.cli` 는 창 없이 `claude auth logout` 을 직접 실행하고 200 `{kind:"cli"}` 를 준다. `codex.cli` 는 새 터미널에서 `codex logout`. `gemini.agy` 는 하위 명령이 없어 501 `not_implemented`(화면은 "agy 를 실행해 /logout 을 입력하세요") | 안내만으로 바꾸면 `logout` API 가 `command` 만 돌려줌 | B2 | 열림 | 36b 5 |
| A-17 | Codex·agy 활성 선택 | 연동 상태와 전송 고지 확인으로 고른다(4.4절 선택 가능 규칙). 매니페스트 `selectable=False` 경로는 playground 경로 지정으로만 쓴다 | 연동 조건을 바꾸면 `LINKED_STATES`(서비스·화면) | B5·B6 | 확정(2026-12-09 사용자 결정 GATE (a)) | U2, C12 |
| A-18 | `agy` 의 사용 범위 | CLI 가 루프를 소유하는 실행만, salvage 끔(실행기가 `salvage`·`verify`·`judge` 등급을 프로세스 전에 거절한다) | salvage 를 켜면 runtime 의 `agy` ask 함수 한 곳 | B6 | 닫힘 | Q3(C14) |
| A-19 | 기본 제공자 | 기본 제공자를 자동으로 정하지 않는다. 사용자가 고르고, 없으면 A-04 | 자동 추천을 넣으면 FE 문구 | B4 | 열림 | |
| A-20 | 도구 호스트 방식 | 프로세스 안 디스패치, 생성이 확인되지 않은 서버만 stdio | 전부 stdio 로 하면 기동 시간 증가 | B3b | 열림 | 36a 5 |
| A-21 | 시작 때 상태 확인과 주기 확인 | 설치된 CLI 상태 명령 1회(모델 호출 없음)와 240초 주기 확인(`start_status_keeper`). `agy` 는 상태 명령 대신 시작 때 한 번만 `renew()`(`agy usage --json`, 모델 호출 아님)로 읽고, 이후에는 주기로 읽지 않는다. 연결 확인된 agy 의 상태는 TTL 로 만료되지 않고 질의 결과나 사용자의 연결 확인이 바꾼다 | 끄면 행이 처음엔 `확인 안 됨` 이고 5분 뒤 연결된 경로도 `알 수 없음` | B2 | 열림 | |
| A-22 | FE 보기 분리 방식 | 36f 4절의 등록부 `WaskDash.registerView` 하나를 36e·36f 가 같이 쓴다. 보기 파일 `providers.js`·`playground.js` 와 `index.html` 한 줄씩. 등록부는 B4·G3 중 먼저 통합되는 쪽이 넣는다 | 동적 로딩으로 바꾸면 `index.html` 불변이지만 36f G3 설계를 고쳐야 한다 | B4·G3 착수 전 | 열림 | U7, 36f 4절 |
| A-23 | 트레이 | 메뉴 항목 `모델 선택…`, 상태 줄에 준비 안 됨 표시 | 36c 11.2, `test_tray.py` | B4 | 열림 | U4 |
| A-24 | 문서 개정 주체 | B8 한 묶음 | 묶음마다 하면 문서 충돌 | B8 | 확정(1.3절의 문서에 반영됨) | U7 |
| A-25 | C18b 의 시점 | B7 로 분리, 아침 범위 밖 | 앞당기면 B3a 와 동의 화면 | B7 | 열림 | C18b |
| A-26 | 36 7.3 Q21 의 귀속 | 2026-12-08 지시가 "OAuth 는 선택지로 동작"을 정한 것으로 읽음 | 36 7.3, 36b 9.1 문장 | B8 | 확정(2026-12-08, 지시자 결정). B8 이 36 7.3 Q21 과 36b 9.1 에 반영 | Q21 |
| A-27 | Q22(게시 계정의 두 답) | 36e 와 무관. 영향 없음 | 없음 | 해당 없음 | 열림(36e 밖) | Q22 |
| A-28 | 구독 경로의 비용 표시 | 단가표 추정(`cost_estimated`), 일일 한도 그대로 적용 | 한도를 끄면 `CostLog` 분기 | B3b | 열림 | |
| A-29 | salvage 건너뛰기 | `errors.SALVAGE_SKIP`: `auth_required`·`rate_limited`·`policy_blocked`·`cli_missing`·`cli_version_unsupported`·`adapter_missing`·`cli_unsupported_install`·`isolation_violation`·`model_unresolved`. `cmdline_too_long` 은 건너뛰지 않는다 | 집합 한 줄 | B1 | 열림 | 36b 8 |
| A-30 | 선택을 쓰는 길 | `ConnectRuntime.select` 한 함수. 입구는 `POST /api/providers/select`(경로·단계) 와 게임 `SEL set`(36i, 경로만: 단계는 잠금이라 `tier_locked`). `PUT /api/settings` 로는 못 바꿈 | 열면 Gate 검사가 두 곳 | B1 | 열림 | |
| A-31 | `claude.oauth` 의 `expired` 판정 | 갱신이 `invalid_grant` 일 때만 | access 만료를 따로 보이면 상태 값 추가 | B3a | 열림 | 36b 10.2 |
| A-32 | 터미널 | `wt` 우선, 없으면 `cmd /k`, 창을 남김 | 닫히게 하면 결과를 못 봄 | B2 | 열림 | |
| A-33 | CLI 최소·시험한 최고 버전 값 | Claude 최소 2.1.318(`loginExpiresAt` 근거), 시험한 최고 2.1.337(`cli_locate.CLAUDE`). Codex 최소 0.172.0·시험한 최고 0.174.0(`codex_auth.CODEX`), `agy` 최소 1.0.0·시험한 최고 1.5.25(`agy_auth.AGY`) `[미검증: 실제 CLI 로 확인하지 않은 값]` | 값만 | B2·B5·B6 | 열림 | 36b 6.1 |
| A-34 | 명령줄 길이와 stdin 전달 | 계측 결과(32,767자 대비 보통 69.9%, 무거운 88.6%, 상한 110.2%)가 80% 를 넘는 조합과 한도를 넘는 조합이 있다. stdin 전달은 하지 않고 한도를 넘으면 `cmdline_too_long` 으로 끝낸다(바꾸면 argv 골든·epoch 이동). **사용자 결정을 기다린다** | `executors/claude_cli.py`, 골든, epoch | 계측 결과 뒤(나왔음) | 열림(결정 대기) | R21 |
| A-35 | `ask_fn` 밖에서 모델을 부르는 길 | 지금은 없다(2.7절 관찰). verify tier 를 서비스가 부르게 되면 `Resolved.ask_fn` 을 지나게 하고 비 Claude 경로에서는 끈다. `wask doctor` 는 `claude` 만 찾으므로 B2 가 네 경로의 설치·버전 점검을 더한다 | 새 호출 지점이 생기면 그 묶음이 이 규칙을 따른다 | 해당 지점이 생길 때 | 열림 | 36b 8 |
| A-36 | K-01~K-04 를 누가 언제 확인하는가 | 지시자가 맡긴 별도 조사 에이전트가 확인하고 결과를 B3a 구현 에이전트에게 직접 전한다. 값은 저장소 문서에 적지 않는다. 결과가 오기 전에는 B3a·B3b 가 모의 서버까지만 간다 | 결과가 늦으면 아침 O1·O2 라이브 시험을 할 수 없다 | B3a 착수 전 | 확정(담당 지정, 2026-12-08) | U3 |
| A-37 | 오류 본문 형식 | 연결 계층은 `{schema, error, message, …}`, W1~W7 거부는 `{error, message}`(`schema` 없음), 그 밖의 404 는 `{error}` 한 키. 통일하지 않았다 | `dashboard_server.py`, `connect/errors.py`, FE 오류 매핑, 시험 | 36e 후속 | 열림 | 구현 중 발견 |
| A-38 | P5a 쓰기 보안 시험의 공백 | 구현 중 확인한 빈틈은 `[미검증]`(보고 원문의 세부를 이 문서에 옮기지 못했다). 시험을 더하는 일은 이 묶음 밖 | `test_write_security.py`, `testdata/security_cases.json` | P5a 후속 | 열림 | 구현 중 발견 |
| A-39 | 터미널 폴링 후속 | 기본은 5.5절 그대로. 남은 것: (1) 로그아웃 직후 폴링과의 경쟁으로 행 상태가 최대 5초 낡을 수 있다, (2) 세대 번호 판정과 상태 명령 예외 처리를 바꾸는 변이 시험이 없다, (3) 서비스 종료 때 폴링 스레드를 멈추는 장치가 없다(daemon 스레드) | `connect/runtime.py` `start_poll`, 시험 | 36e 후속 | 열림 | 구현 중 발견 |
| A-40 | 도구 호스트 후속 | 도구 인자의 `input_schema` 사전 검사는 보류(서버 오류 본문으로 대신). `tool_host_factory` 가 `ctx.spawn` 의 `runner_kw()["popen"]` 으로 stdio 자식을 띄우는 경로를 서비스 실행에서 확인하지 않았다 `[미검증]` | `tool_host.py`, `executors/loop.py` | B3b 후속 | 열림 | 구현 중 발견 |
| A-41 | 사용자 지정 CLI 경로의 우선순위 | 지정 경로가 **가장 먼저**이고, 지정했는데 쓸 수 없으면 다른 곳을 뒤지지 않고 설치 안 됨(36b 5절의 마지막 순서는 PATH 의 다른 CLI 가 지정 경로를 가리는 문제가 있다) | `connect/cli_locate.py`, 36b 5절 | B2 | 열림(구현이 이 값을 따른다) | 구현 중 발견 |
| A-42 | 첫 실행 가드의 `나중에` 키 | 키가 설정 문서 전체 `rev` 라 선택과 무관한 설정 저장에도 가드가 다시 뜬다. 선택 관련 값만 키로 삼으면 줄어든다 | `app.js` `guardTarget`, `providers.js` `later()` | B4 | 열림 | 구현 중 발견, A-05 |
| A-43 | playground 의 `internal` 500 과 `Job.route` None 대체 | 입구가 접수 도중 예외를 `internal`(500)로 끝내고 세션·대기 수를 푼다. 입구가 낸 Job 은 접수 때 잡은 스냅샷(경로 지정 질의는 `resolve(route, model)` 의 것)을 `Job.route` 에 넣어 접수 시점 고정이 걸린다. `Job.route` 가 None 인 Job(입구 밖에서 직접 만든 Job)만 `_job_route` 가 부를 때마다 새 스냅샷을 잡는다 | `playground.py`, `service.py` `_job_route`, 36f P-24 | G6 | 열림 | 구현 중 발견 |
| A-44 | `claude.oauth` 어댑터(B3a) | 사용자 판단 전까지 만들지 않는다. `routes.ADAPTERS["claude.oauth"]=False` 라 상태 `unavailable`, 선택·로그인·질의 모두 `adapter_missing`. 목록에는 `listed=False` 로 올리지 않는다(사용자 결정). 다시 켜는 방법은 어댑터가 붙은 뒤 `ADAPTERS` 값과 `listed` 를 함께 바꾸는 것 | `routes.py`, `connect/oauth/*`, `claude_oauth_auth.py` | B3a | 열림(사용자 판단 대기) | 1.2 iii, A-14, A-36 |
| A-45 | 위험 고지 문안과 36d 7.3 의 차이 | 코드 문안(`notice.claude.oauth`, 버전 `36e-risk-1`)에는 36d 7.3 이 "반드시 넣는다"고 한 Anthropic 의 금지 문구 요약과 원문 링크가 없다. 외부 전송 고지(`transfer.openai`·`transfer.google`, 버전 `36d-7.2-1`)는 한 줄 초안이다 | `connect/notices.py`, 36d 7.2·7.3 | B3a·B5·B6 병합 전 | 열림 | A-09 |
| A-46 | `Route.auth` 의 웹 로그인 값 | `cli_web`(CLI 가 브라우저 OAuth 를 수행하고 와스크는 창 없는 자식 프로세스로 돌린다). `claude.cli`·`codex.cli`·`gemini.agy` 가 쓰고(받기 방식은 공급자의 `receive`: agy 는 기본 `acp`, 보조 `paste`) `login_kind` 는 `oauth_pkce`·`cli_web` 이면 `browser` 다. Route id 목록 상수는 두지 않는다 | `routes.py` 한 줄 | 통합 | 닫힘 | A-16 |
| A-47 | 인증 주소 검증기 통합 | claude·codex 의 웹 로그인이 `wask/connect/auth_url.py` 하나를 쓴다. 거부 규칙은 두 어댑터가 가진 규칙의 합집합이라 포트는 없거나 `443` 만 받는다(인증 주소는 표준 https 포트). 인증 단서는 `signin`·`sign-in`·`response_type` 까지 센다 | `auth_url.py`, `test_auth_url.py` | 통합 | 닫힘 | 36b 5절 |
| A-48 | 로그인 성공이 카드 상태에 닿는 길 | `AuthContext.status_cache`(runtime 이 `self.status` 로 채운다)로 공급자가 성공 뒤 확정한 상태를 쓴다. codex 는 상태 명령 한 번, agy 는 연결 확인 1회 | `status.py`, `runtime.py`, `test_codex_route.py` | 통합 | 닫힘 | |
| A-49 | 격리 위반 뒤 salvage | `isolation_violation` 은 `SALVAGE_SKIP` 에 든다(결과를 버린 질의를 다른 호출로 되살리지 않는다) | `errors.py` | 통합 | 닫힘 | A-29 |
| K-01 | Anthropic OAuth 승인·토큰·폐기 주소 | 구현 전 확인 `[미검증]` | `adapters.py` | B3a 착수 전 | 조사 중 | 36b 13 |
| K-02 | 클라이언트 식별자(어댑터 (가) 등록 정보, (나) 값) | 구현 전 확인 `[미검증]`. 저장소 문서에 적지 않는다 | `adapters.py` | B3a 착수 전 | 조사 중 | 36b 13 |
| K-03 | scope 와 승인 뒤 코드 전달 방식(루프백·붙여넣기) | 구현 전 확인 `[미검증]` | `adapters.py`, `receive.py` | B3a 착수 전 | 조사 중 | 36b 13 |
| K-04 | OAuth 토큰으로 Messages 를 부를 때 필요한 요청 조건, `GET /v1/models` 가 이 토큰으로 허용되는지와 응답 필드·페이지 한도, 쓸 수 있는 모델 | 구현 전 확인 `[미검증]`, 아침 O2 에서 확인 | `anthropic_messages.py`, `model_tiers.py` 의 `claude.oauth` 규칙 | B3b 착수 전 | 조사 중 | 36b 13 |
| K-05 | 벤더 로그아웃 명령 이름(claude, codex, agy) | claude 는 `claude auth logout`(`claude auth --help` 의 하위 명령 목록에 있는 것을 확인), codex 는 `codex logout` 상수로 두었고 실행해 확인하지 않았다 `[미검증]`. agy 에는 `auth` 하위 명령이 없고 로그아웃은 대화형 안의 `/logout` 이라 와스크가 대신 실행하지 않는다(501 `not_implemented`) `[관찰 agy --help]` | `*_auth.py` 상수 | B2·B5·B6 | 열림 | |
| K-06 | `agy --help` 의 상태 하위 명령 | 없다(`agy --help` 1.5.26 의 하위 명령은 `mcp`·`models` 등이고 `auth`·상태 명령이 없다). 상태는 `unknown` 으로 시작해 `연결 확인`(모델 호출 1회)이 정한다 `[관찰]` | `agy_auth.py` | B6 | 닫힘 | 36b 6.3 라 |

## 11. 확인하지 못한 것

- Anthropic OAuth 의 주소, 식별자, scope, 코드 전달 방식, 토큰으로 Messages 를 부르는 조건, 구독에서 쓸 수 있는 모델(K-01~K-04). 이 문서는 웹을 다시 보지 않았다.
- `anthropic` 패키지 의존의 버전별 Windows 휠과 라이선스(3.5절 표).
- 다섯 MCP 서버를 설정 인자에서 프로세스 안 객체로 만드는 방법(`GameServer`, `ProxyServer`).
- 벤더 로그아웃 명령 이름, `codex login status` 출력 형식, `agy` 상태 명령, 한도 초과 출력(36b 8절).
- `wt.exe` 가 없는 PC 에서 `cmd /k` 창의 동작, Job Object 밖으로 띄운 터미널이 서비스 종료 뒤에도 남는지.
- 터미널 창이 실제로 열리는 동작(`wt` 유무, `cmd /k`), 상태 줄·가드의 화면 확인은 사람이 보지 않았다.
- 12절의 구현 상태는 코드를 읽고 시험 파일의 단언을 확인한 것이다. 이 문서 개정에서 코드 시험을 돌리지 않았다.

## 12. 구현 상태(통합 브랜치 `integ/p5-login`)

| 묶음 | 상태 | 이 빌드의 동작 `[관찰]` |
|---|---|---|
| B1 연결 계층 코어 | 구현됨 | Route 넷, 모델 단계 표, Gate, 오류 분류, 상태 캐시, `selection`, `ConnectRuntime`, `/api/providers*`, 질의별 스냅샷, 실행기 주입 |
| B2 `claude.cli` | 구현됨 | 찾기(`.exe` 만 질의), 자식 환경 거부 목록, Job Object, 웹 로그인(창 없는 자식, `web_login.py`)과 창 없는 로그아웃, 상태 판정, 실패 뒤 재확인, 명령줄 한도 거부, 가짜 CLI(`testdata/fake_cli/`) |
| B3a OAuth 엔진·vault·갱신·어댑터 | 엔진 구현, Claude 어댑터 보류 | 엔진(PKCE, 루프백, DPAPI vault, 갱신 coordinator)과 SIWC 어댑터 상수가 있다(36g). `claude.oauth` 는 어댑터 (나)가 없어 `unavailable`(`adapter_missing`)이고 `listed=False` 라 목록에 없다 |
| SIWC `openai.siwc`(36g W1~W5) | 구현(어댑터 켬) | Responses 전송·`SiwcLoopExecutor`·SIWC 인증 공급자·모델 목록 규칙. 실호출 확인(W7)을 마쳐 `ADAPTERS["openai.siwc"]=True` 이고 일반 선택 가능 규칙을 따른다(36g 9절) |
| B3b Messages 전송·`ToolLoop`·도구 호스트 | 구현됨 | 모의 Messages 서버(`testdata/mock_messages.py`)로 시험. 인증 공급자가 없어 실제 질의에는 연결되지 않는다 |
| B4 FE·가드·트레이 | 구현됨 | 모델 선택 보기, `guardSetup`, `모델 선택…` 메뉴, 상태 줄 |
| B5 Codex | 구현됨 | 웹 OAuth 로그인(창 없는 자식 프로세스, 인증 주소 `url`, `login_state`·취소), 성공 뒤 상태 캐시 기록, 로그아웃은 터미널 `codex logout`, 실행기(허용 항목 형식 밖 이벤트는 `isolation_violation`), 가짜 codex(`testdata/fake_cli/fake_codex.py`). 연동 뒤 전송 고지를 확인하면 활성 경로로 고를 수 있다 |
| B6 `agy` | 구현됨 | 실행기는 실제 agy 1.5.26 의 인자·이벤트 모양에 맞고 도구(MCP)는 실행 폴더의 워크스페이스 플러그인으로 붙인다(36b 6.3). 로그인은 창 없는 `agy acp` 에 ACP `authenticate` 를 보내는 자동 로그인(`receive=acp`, agy 가 브라우저를 연다)과 보조 `코드로 로그인`(창 없는 `agy acp --login` 에 승인 코드 붙여 넣기, B5 와 같은 공용 흐름, `receive=paste`)이고 성공 확인은 둘 다 `agy usage --json`, 상태는 `unknown` 으로 시작하고 질의·`연결 확인`(모델 호출 1회)이 정한다, 로그아웃 501 `not_implemented`, salvage 단발 호출 거절, 가짜 agy(`testdata/fake_cli/fake_agy.py`). 연동 뒤 전송 고지를 확인하면 활성 경로로 고를 수 있다 |
| B7 다른 앱 자격 증명 읽기 | 없음 | |
| Codex app-server 전송 | 구현됨(기본) | `codex.cli` 의 기본 전송(`executors/codex_appserver.py`, 36a 4.5). 환경 변수 `WASK_CODEX_TRANSPORT=exec` 로 exec 전송으로 바꾸고, 시작하지 못하거나 거절되면 그 질의는 exec 로 폴백한다(`timing.fallback`). 답 조각(`partial`)·줄 먼저 쓰기, MCP 기동 실패 관측(`tool_lost`), 한도 알림의 사용량 반영, `turn/interrupt` 취소, 공유 프로세스 재사용. 동적 도구는 `WASK_CODEX_DYNAMIC_TOOLS=1`. 가짜 app-server(`testdata/fake_cli/fake_codex_appserver.py`)와 실제 codex 0.172.0 호출(위치·퀘스트·프로필 문항)로 확인했다 |
| 모델 단계 해석 | 구현됨 | 단계 4개(`default`·`light`·`medium`·`high`)가 모든 Route 의 선택지이고 구체 모델은 질의 때 해석한다(2.5절). `claude.cli` 는 별칭, `codex.cli`·`gemini.agy` 는 읽기 전용 목록 명령(`codex debug models`, `agy models`), 목록은 6시간 TTL 로 `ask/model_cache.json` 에 두고 질의는 기다리지 않는다. 해석 못 하면 모델 인자 없음. 예전 저장값은 읽을 때 단계로 옮긴다. 실제 읽기 전용 명령으로 파서 모양을 확인했고 모델 호출은 하지 않았다 |
| 추론 깊이 축 | 구현됨 | 모델 단계와 독립인 두 번째 축(`default`·`low`·`medium`·`high`·`xhigh`, 2.5절 추론 깊이). `codex.cli` 는 `-c model_reasoning_effort` 로 걸고 허용 값은 고른 모델의 `supported_reasoning_levels`, `gemini.agy` 는 계열이 크기·id 접미사가 깊이, `claude.oauth` 는 깊이 축 없음. 설정 `selection.efforts`, API `efforts`·`effort`, 화면의 "추론 깊이" 선택. 답 캐시 서명은 깊이를 건 질의만 `+<깊이>`. 실제 모델 호출 없이 읽기 전용 명령과 가짜 목록으로 확인했다. 깊이 인자가 모델 호출에서 먹는지는 `[미검증]` |
| B8 문서 개정 | 반영됨 | 1.3절 표의 문서 |

- 이 빌드에서 질의가 실제로 가는 경로는 `claude.cli`·`codex.cli`·`gemini.agy` 다(`claude.oauth` 는 목록에 없고 어댑터도 없다). 선택이 없으면 `claude.cli` 와 서비스 `--model`(기본 `haiku`)을 쓴다(A-04).
- `codex.cli`·`gemini.agy` 는 연동 뒤 전송 고지를 확인하면 활성 경로로 고를 수 있다(4.4절).
- 36f 의 서비스 입구(G1, `wask/playground.py`)와 대시보드 API(G2, `wask/playground_api.py`, `API_EXTENSIONS=[connect_api, playground_api]`)는 들어 있고 보기(G3, `?view=playground`)는 없다. 질의별 경로 지정(G6)은 `feat/g6` 에서 `playground.py` 가 받는다. 연결 해제(`/api/providers/<id>/logout`)는 `gemini.agy` 에서 501 `not_implemented` 이고 화면은 그 경로의 `연결 해제` 를 사유와 함께 꺼서 보인다(`providers.js` 의 `NO_LOGOUT`. 카드에 로그아웃 지원 필드가 없어 경로 id 로 판정한다. 벤더 로그아웃 명령 이름 확인(K-05)이 끝나면 목록에서 뺀다).
