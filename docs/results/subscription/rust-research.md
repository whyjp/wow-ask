# 백엔드 Rust 바이너리 전환 조사

접속일: 2026-12-03. 범위: `tools/wowf_ask` 백엔드를 Rust 단일 실행 파일로 바꾸는 건의 타당성, 방식, 비용, 단계. 구독 로그인 자체는 `login-research.md`가 다루므로 여기서는 "구독 모델 선택용 프런트엔드/백엔드 인터페이스에 Rust 전환이 주는 영향"만 적는다. 코드·설정은 수정하지 않았고, 크레이트 시험은 scratchpad의 별도 폴더에서만 했다.

**상태(2026-12-05)**: Rust 전환은 **차후로 보류**됐다. 지금의 배포는 uv(Python 서비스 유지)이고, 재검토 조건과 단계적 경로는 [docs/33](../../33-distribution-and-fe-shell.md) 6절이다. 이 문서의 추정(규모, 단계, 스택)은 재검토 때 출발점으로 쓴다.

태그: `[관찰]` 이 PC에서 직접 확인(코드 줄 수, 빌드·실행 시험), `[인용]` 외부 문서·레지스트리에서 확인, `[추정]` 근거를 붙인 계산, `[미검증]` 확인하지 못함.

## 0. 결론

| # | 내용 |
|---|---|
| 1 | Rust 전환은 **성능 때문이 아니라 배포·수명 때문에** 정당화된다. `docs/20`의 실측으로 백엔드 코드는 질의 20.9초 중 약 0.2~0.3초(1.4% 이하)라 속도 이득은 없다 `[인용 docs/20 3.1]`. |
| 2 | 실제 이득은 (a) 파이썬 없이 실행 파일 하나로 설치, (b) 어휘 33MB x 2 같은 메모리 중복 제거, (c) 서브프로세스 트리 종료·스트림 동시성을 한 런타임에서 다루기, (d) 구독 모델 선택 때문에 늘어날 제공자 어댑터 수명이다. 이 PC 하나만 쓰는 동안은 (a)의 가치가 작다. |
| 3 | 재작성 규모는 런타임 코드 약 1.2만 줄(파이썬) -> Rust 약 1.6~2.2만 줄 `[추정]`, 테스트 528건 + db 39건 이식. 한 사람 기준 약 2~3개월 `[추정]`. 가장 큰 회귀 위험은 grounding/autolink의 정규식(룩어라운드 약 25곳)이다 `[관찰]`. |
| 4 | **권고: Rust로 가되 스트랭글러로, 1단계(MCP 서버 4종)를 파일럿 겸 중단 지점으로 둔다.** 전면 재작성은 하지 않고, 슬롯·DB 포맷과 WFA 프로토콜은 바꾸지 않는다. |
| 5 | 구독 모델 선택 API는 어느 언어로든 같다. 다만 대시보드가 읽기 전용에서 쓰기 가능으로 바뀌므로 토큰 헤더·Origin 검사가 필수이고, 이것은 Rust 쪽(axum 미들웨어)에서 새로 짜는 편이 낫다. |

## 1. 동기와 비용 (docs/20 실측으로 검증)

### 1.1 이득이 있는 지점과 없는 지점

| 항목 | 판정 | 근거 |
|---|---|---|
| 질의 지연 단축 | **없음** | 백엔드 전체를 0초로 해도 0.3초(질의의 1.4%). 병목은 폴링 약 2.0초, claude CLI 기동 약 3.0초, 모델 시간, wowdb 2~5초 `[인용 docs/20 0.1, 3.1]` |
| 파이썬 CPU 몫 | 약 40ms(0.2%) | JSON 처리 질의당 수 ms, 정규식·근거 검증 15ms `[인용 docs/20 3.1]` |
| 디스크 쓰기(슬롯 48칸 x 2, 약 100ms) | **언어와 무관** | 파일 시스템·백신 비용. Rust로 바꿔도 줄지 않는다. 줄이려면 docs/20 후보 4(쓰기 대상 축소) `[인용]` |
| 프로세스 기동 | 있음, 의미는 작음 | 시험 실행 파일 `--help` 14ms 대 `python -c "import json, sqlite3"` 78ms(각 30회 평균, 둘 다 PowerShell 기동 포함) `[관찰]`. 서비스는 1회 기동이라 질의 지연에는 영향 없고, claude가 MCP 서버를 질의마다 띄울 때만 이득(각 서버 initialize까지 64~90ms `[인용 docs/20 2.1]`, 병렬이면 최댓값만 `[미검증]`) |
| 메모리 | 있음 | 어휘가 파이썬 객체로 33MB, 서비스에 두 벌 `[인용 docs/20 2.3]`. 메모리 압박으로 서비스가 종료된 사례가 있다 `[인용 작업 지시]`. Rust 값은 측정하지 않았다 `[미검증]`, 구조체 배열이면 수 MB로 줄 가능성 `[추정]`. 어휘 단일 적재(docs/20 후보 5)로 파이썬 안에서도 33MB를 줄일 수 있다 |
| 배포 | 있음(핵심) | 파이썬 설치·`-X utf8` 인자·경로 문제 제거. 시험 빌드 5.5MB 단일 exe(서비스류), rmcp stdio 서버 3.5MB `[관찰]`. 이 PC만 쓰는 동안은 작은 이득이다 `[인용 docs/20 3.1]` |
| 서브프로세스·스트림 | 중립~소폭 | 현재 스레드로 이미 겹쳐 있어 asyncio도 이득 없다고 판정 `[인용 docs/20 2.6]`. Windows 프로세스 트리 종료(고아 MCP 자식)는 docs/21의 열린 위험인데 `[인용 docs/21 9]`, tokio 문서는 `kill_on_drop`이 자손까지 죽이는지 말하지 않는다 `[인용 docs.rs/tokio Command]`. Job Object가 필요하고 이는 파이썬도 같다 |
| 슬롯 쓰기 감소 | **언어와 무관** | 설계 변경(하트비트 3칸, 다음 읽힐 칸 우선)이지 언어 문제가 아니다 |
| 제공자 확장(docs/21) | 중립 | trait로 표현 가능하나 파이썬 Protocol도 같은 역할을 한다. 컴파일 타임 검사로 이벤트 정규화 오류를 줄이는 이점은 있다 `[추정]` |

요약: "Rust가 빨라서"는 이 프로젝트에 해당하지 않는다. 이전 판단(Rust 이득 1% 이하)은 유지하고, 이 건은 **배포·메모리·장기 유지보수** 안건으로 다룬다.

### 1.2 규모와 난이도 (줄 수는 `wc -l`, 테스트 수는 `def test_` 집계 `[관찰]`)

| 영역 | 파이썬 줄 수 | 난이도 | 비고 |
|---|---|---|---|
| `local_mcp.py` + `localdb.py` | 1,269 + 399 | 중 | SQL이 대부분. 결과 바이트 동일성 테스트가 필요하다 |
| `wiki.py` + `wiki_mcp.py` | 550 + 185 | 하 | 청크·검색 |
| `state_mcp.py` + `game_mcp.py` + `profiles.py` + `api_catalog.py` | 309 + 359 + 819 + 827 | 중 | 쓰기 도구(접수함), RPC 슬롯 |
| `slots.py` + `rpc_bridge.py` | 231 + 374 | 중 | Lua 문자열 직렬화(바이트 단위 이스케이프), 계약 프레임 |
| `grounding.py` + `autolink.py` + `prefetch.py` + `progress.py` | 1,070 + 690 + 373 + 353 | **상** | 정규식 약 55개, 룩어라운드 약 25곳, 한국어 조사 처리 |
| `claude_runner.py` + `watchdog.py` + `circuit.py` | 1,785 + 146 + 80 | 상 | stream-json 파서, 부분 JSON 필드 추출(`PartialFields`), 워치독, salvage |
| `service.py` | 2,973 | 상 | 스레드·큐·tail·진행·캐시·옵션 약 40개 |
| `memory.py` + `retention.py` + `wowdb.py` + `iconstore*.py` | 436 + 195 + 251 + 491 | 중 | BLP2 디코더 포함(Pillow 선택 의존) |
| `dashboard_server.py` | 333 | 하 | 엔드포인트 약 10개 + SSE |
| 합계(위 영역, 평가·벤치 제외) | 약 1.2만 | | 전체 `tools/wowf_ask` 비테스트 14,576줄에는 `eval_*`, `gen_rpc_deny`, `bench`가 섞여 있다 `[관찰]` |
| 테스트 | `wowf_ask` 9,114줄·528건, `wowf_db` 1,025줄·39건 | | `dashboard/app.js` 2,138줄은 재사용(이식 없음) |
| `tools/wowf_db`(생성기) | 2,119줄 | - | **이식하지 않는다.** 빌드 시점 1회 도구이고 `local.sqlite`가 산출물이다 |

추정식: 파이썬 -> Rust 줄 수 1.3~1.8배(타입·에러 처리·테스트 보일러플레이트) `[추정]`, 숙련자가 테스트까지 하루 300~500줄 `[추정]` -> 2.2만 줄/400줄 = 약 55일 + 통합·회귀 조사 약 15일 = 약 2.5~3.5개월, 에이전트 보조 시 단축 가능 `[추정]`. 정확한 값은 1단계 파일럿 실측으로 보정한다.

### 1.3 위험

| 위험 | 내용 | 완화 |
|---|---|---|
| 정규식 의미 차이 | Rust `regex`는 룩어라운드·역참조가 없다. `grounding.py`에 `(?<!\d)`, `(?<=[.!?。])`, `(?!...)` 등이 약 14곳, `autolink.py` 약 7곳, `claude_runner.py`·`prefetch.py` 각 1곳 `[관찰 grep]`. `fancy-regex 0.20.2`(2026-11-11)가 룩어라운드를 지원하나 역추적 엔진이라 성능·ReDoS 특성이 달라진다 `[인용 crates.io]`, 지원 범위 `[미검증]` | 정규식을 그대로 옮기지 말고 패턴별 입력/출력 벡터를 파이썬에서 뽑아 고정(골든)하고, 불일치 시 패턴을 파서 코드로 재작성 |
| 유니코드 의미 | `\d`, `\s`, `\b`, 대소문자 접기, NFC/NFD 처리가 두 엔진에서 다를 수 있다 | 한글·전각 입력 벡터를 골든에 포함 |
| 계약 세부 | Lua 문자열 이스케이프(바이트 단위), 프레임 이스케이프, 슬롯 24KB 상한, 원자적 교체 | `test_*`의 기대값을 파일(JSON)로 추출해 양쪽이 공유 |
| 평가 회귀 | 근거 검증 로직이 평가 기준(grounded 95% 이상, wrong 0%)의 일부 | 74문항 평가를 단계마다 재실행(채점은 파이썬 `eval_grounding.py --rescore`를 계속 쓴다) |
| 이중 유지 | 전환 기간 파이썬·Rust 두 구현 | 단계마다 소유 모듈을 한쪽으로 못 박고, 기간을 제한(5절) |
| 동시 수정 | 파이썬 정리 작업이 진행 중이라 대상이 움직인다 | 이식 시작 전 "동결 태그"와 골든 벡터 확정 |

## 2. 기술 스택 후보

버전은 crates.io API 조회값 `[인용]`(2026-12-03). 시험 환경: `rustc 1.100.0`, `cargo 1.100.0`, 호스트 `x86_64-pc-windows-msvc` `[관찰]`.

| 영역 | 후보 | 최신 안정 | 성숙도·Windows | 판정 |
|---|---|---|---|---|
| 비동기 런타임 | `tokio` | 1.54.1 | 사실상 표준, `process`·`io-std`·`fs` 모두 Windows 지원 | **채택** |
| HTTP/SSE | `axum` | 0.8.9 | tokio·hyper 계열, `axum::response::sse`(`Sse`, `Event`, `KeepAlive`) 제공 `[인용 docs.rs]`. 0.x라 마이너 변경이 있다 | **채택**. 대시보드는 읽기 위주 10개 엔드포인트라 `tiny_http` 등 동기 서버도 가능하나 SSE·미들웨어 때문에 axum |
| JSON | `serde` 1.0.229, `serde_json` 1.0.154 | | 표준 | **채택** |
| SQLite | `rusqlite` 0.43.0(`libsqlite3-sys` 0.40.0, `bundled`) | | 동기 API, `Connection`은 스레드 간 이동만(공유는 연결별/`Mutex`) `[미검증: 이번 문서에서 확인 못 함]`. 번들 SQLite 버전은 확인 못 함 `[미검증]` | **채택**. 읽기 전용 45MB DB, 질의 0.3~80ms라 비동기 불필요 |
| | `sqlx` 0.9.1 | | 비동기·컴파일 타임 검사 | 비채택. 동기 읽기 전용에 과함(KISS) |
| 서브프로세스 | `tokio::process` | (tokio) | `kill_on_drop` 기본 false, `creation_flags`로 Windows 플래그 지정 가능, 자손 종료는 문서에 없음 `[인용 docs.rs]` | **채택** + 트리 종료는 `win32job 2.1.0`(Job Object) 또는 `windows-sys 0.101.0` 직접 호출 |
| MCP 서버 | `rmcp` 3.12.1(공식 `modelcontextprotocol/rust-sdk`) | 2026-12-02 | stdio `serve(stdio())`와 `#[tool_router]` 매크로 제공. **시험: MCP `2025-03-26` initialize와 `tools/call`이 응답됨** `[관찰]`. SDK는 MCP 2026-07-28 스펙 구현, 2025-11-25 이전과 호환이라고 밝힌다 `[인용 README]`. 3.0 이후 파괴적 변경 안내(마이그레이션 문서)가 있고 3.6(2026-10-20) -> 3.12(2026-12-02)로 6주에 마이너 7회 `[관찰 crates.io]` | **조건부**. 5종 서버의 도구 스키마가 파이썬에서 이미 dict로 존재하고 도구가 수십 개라 매크로 이득이 작다. 대안은 `serde_json`으로 직접 구현한 JSON-RPC stdio 루프(`initialize`, `tools/list`, `tools/call`, `ping`; 약 300줄 `[추정]`). **권고: 1단계는 직접 구현(변동 없음, 의존 0), xAI 자체 루프처럼 MCP 클라이언트가 필요해지면 `rmcp` 도입** |
| | `rust-mcp-sdk` 2.1.0 | | 비공식, 다운로드 약 36만 | 비채택 |
| 파일 tail | 폴링(현행 20ms) | | `FileTail.poll` 0.065ms, CPU 0.3% `[인용 docs/20]` | **폴링 유지**. `notify 9.0.0`은 이득이 없다 `[인용 docs/20 3.2]` |
| 정규식 | `regex` 1.13.2 + `fancy-regex` 0.20.2 | | 룩어라운드 필요분만 fancy | **채택**(1.3 참고) |
| 한글 | `unicode-normalization` 0.1.26 | | NFC/NFD. 한국어 조사 분리는 현재 코드의 규칙 그대로 이식 | 채택 |
| CLI | `clap` 4.6.10(derive) | | 표준. 하위 명령 정의에 적합 | **채택** |
| 로깅 | `tracing` 0.1.44 + `tracing-subscriber` 0.3.23 | | 표준. 파일 로그는 `tracing-appender` `[미검증]` | **채택** |
| 에러 | `anyhow`, `thiserror` 2.0.21 | | 표준 | 채택(앱 `anyhow`, 라이브러리 `thiserror`) |
| 정적 파일 | `rust-embed` 8.14.0 | | 릴리스 빌드에서 파일 내장(`debug`는 디스크 읽기). 시험: `#[derive(RustEmbed)]` 동작 `[관찰]`. `include_dir 0.7.4`는 2024-06 이후 갱신 없음 | **채택** |
| HTTP 클라이언트 | `reqwest` 0.13.5 | | wowdb 이름 해석·아이콘 받기. rustls/native-tls 선택 `[미검증]` | 채택(필요 단계에서) |
| 서비스 등록 | 작업 스케줄러(로그온 시 실행) | | 대시보드·슬롯 폴더가 사용자 프로필·게임 폴더를 쓰므로 **사용자 세션 프로세스가 적합**. `windows-service 0.8.1`(`service_dispatcher::start`, `service_control_handler`)은 세션 0 서비스용이라 파일·UI 접근에 불리 `[인용 docs.rs, 판단은 추정]` | **작업 스케줄러**(현재 `install.ps1`은 junction 연결만 한다 `[관찰]`). 트레이는 `tray-icon 0.27.0`(선택) |
| 자동 업데이트 | `self_update 1.3.4`(2026-12-01) | | GitHub release 기반 | **보류**. 1차 릴리스는 수동 교체. 서명 전 자동 교체는 위험 |
| 배포 빌드 | `cargo-dist 0.34.0` | | 릴리스 산출물 자동화 | 선택 |
| 테스트 | `assert_cmd`, `insta`(스냅샷), `axum-test` | | 골든 벡터·HTTP 시험 | 채택 |

단일 바이너리 시험 `[관찰]`: `tokio`(rt-multi-thread, process 등) + `axum` + `rusqlite`(bundled) + `regex` + `unicode-normalization` + `rust-embed` + `clap` + `tracing` 구성, release(opt 3, thin LTO, strip). 콜드 빌드 1분 15초, exe 5,473,280바이트. 동적 의존은 `vcruntime140.dll`, `ws2_32.dll`, `bcryptprimitives.dll`, `dbghelp.dll`, `kernel32.dll` 등이고, 실행 파일 문자열에서 확인했다. MSVC CRT까지 정적으로 넣으려면 `-C target-feature=+crt-static` 설정이 필요하다(이번에 시험하지 않음) `[미검증]`. 서명되지 않은 신규 exe의 SmartScreen·백신 오탐 여부도 확인하지 못했다 `[미검증]`.

## 3. 아키텍처 제안

### 3.1 단일 바이너리와 하위 명령

실행 파일 이름은 `wowf-ask.exe`(가칭).

| 하위 명령 | 역할 | 현재 대응 |
|---|---|---|
| `serve` | tail, 슬롯 쓰기, 제공자 실행, 대시보드 HTTP/SSE | `service.py` |
| `mcp-local` | `wowlocal` stdio MCP | `local_mcp.py` |
| `mcp-wiki` | `wowwiki` | `wiki_mcp.py` |
| `mcp-state` | `wowfstate` | `state_mcp.py` |
| `mcp-game` | `wowgame` | `game_mcp.py` |
| `slots init|reset` | 슬롯 폴더 생성·초기화 | `slots.py` CLI |
| `eval`(후순위) | 평가 실행기 | `eval_grounding.py`는 파이썬 유지 |

`mcp_config()`가 만드는 `{"type":"stdio","command":...,"args":[...]}`에서 command만 `wowf-ask.exe`, args를 `["mcp-local", "--db", ...]`로 바꾸면 된다 `[관찰 claude_runner.mcp_config]`. 서비스 하나가 질의마다 자기 자신을 하위 명령으로 호출하는 구조라, 배포물이 exe 하나다. 단점은 서비스 재시작 중 exe 교체가 막히는 것(Windows는 실행 중 파일 교체 불가) -> 업데이트는 `.new` 파일 후 재시작 시 교체.

### 3.2 크레이트 분할 (과설계 방지: 4개로 시작)

```
wowf-ask/ (workspace)
  crates/core      도메인: 슬롯 직렬화, WFA 프레임, grounding, autolink, prefetch, 진행 단계, 정규 이벤트 타입
  crates/store     rusqlite 읽기 전용 DB, 위키, 프로필·스레드 메모리·캐시 파일
  crates/mcp       stdio JSON-RPC 서버 틀 + 도구 4종 서버(core·store 사용)
  crates/app       실행 파일: clap, serve(axum), 제공자 어댑터, 서비스 루프
```

제공자 어댑터(`providers/claude.rs`, `codex.rs` ...)는 `app` 안 모듈로 시작하고, 어댑터가 3개를 넘거나 외부 공개 필요가 생기면 `crates/providers`로 뺀다. 의존 방향: `app -> mcp -> store -> core`, `app -> providers -> core`. `core`는 I/O를 하지 않는다(테스트 용이).

### 3.3 Provider trait (docs/21 정합)

docs/21의 `AgentProvider.run(req, on_event) -> RunResult`, `Capabilities`, 정규 이벤트를 그대로 옮긴다.

```rust
pub trait AgentProvider: Send + Sync {
    fn name(&self) -> &'static str;
    fn caps(&self) -> Capabilities;
    async fn run(&self, req: AgentRequest, on_event: &mut dyn FnMut(CanonEvent)) -> Result<RunResult>;
    fn cancel(&self, handle: &RunHandle);   // 프로세스 트리 종료(Job Object) 또는 스트림 닫기
}
```

`CanonEvent`는 열거형(`ToolStart`, `ToolEnd`, `Text`, `Partial`, `Final`, `Heartbeat`)으로 두고, 이벤트 어댑터 단위 테스트는 docs/21 1단계가 만드는 녹화 stream-json 픽스처를 공유한다. **docs/21의 1단계 리팩터링(`agent_loop` + `providers/claude`)을 파이썬에서 먼저 끝내는 것이 이식의 선행 조건이다.** 정규 이벤트 경계가 생기면 Rust 쪽 `agent_loop`는 그 경계를 따라 옮기면 된다.

### 3.4 대시보드와 로컬 보안

| 항목 | 방침 |
|---|---|
| 정적 파일 | `rust-embed`로 `dashboard/`(`index.html`, `app.js` 2,138줄)와 와스크 CSS `css/` 내장. 현재 CSP(`default-src 'none'; script-src 'self' ...`)를 응답 헤더로 그대로 유지 `[관찰 dashboard_server.py]` |
| 바인딩 | `127.0.0.1:8777`만. `0.0.0.0` 금지 |
| Host 검사 | 현행(Host가 `127.0.0.1:<port>`/`localhost:<port>`가 아니면 421, DNS 리바인딩 방어)을 미들웨어로 이식 `[관찰]` |
| Origin 검사 | **쓰기 엔드포인트에 추가**: `Origin`이 자기 출처가 아니면 403 |
| 토큰 헤더 | 쓰기 엔드포인트는 `X-Wowf-Token` 필수. 토큰은 기동 시 생성해 `data/ask/` 하위 사용자 전용 파일에 저장하고 대시보드가 로드 시 `/api/token`(같은 출처 GET)으로 받거나 HTML에 주입. `[추정]` 방식, 구독 로그인 문서의 CSRF 권고와 같은 방향 `[인용 login-research.md 0-7]` |
| 상태 변경 메서드 | POST/PUT만, GET은 계속 읽기 전용 |
| 로그 | 토큰·키·Bearer 문자열 마스킹(docs/21 5.3) |

## 4. 단계적 이행 (스트랭글러)

공통 전제: **슬롯 파일 포맷, `local.sqlite` 스키마, WFA 프로토콜(프레임·계약), 대시보드 API 응답 형태는 바꾸지 않는다.** 양쪽 구현이 같은 파일·같은 프로토콜을 쓰므로 모듈별로 교체와 되돌리기가 가능하다.

| 단계 | 옮길 모듈 | 파이썬과 공존 방식 | 수용 기준 | 되돌리기 |
|---|---|---|---|---|
| 0. 준비 | (코드 이식 없음) | docs/21 1단계 리팩터링 완료, 동결 태그, **골든 벡터 추출**(MCP 도구 입출력, 슬롯 직렬화, grounding/autolink 입출력, 대시보드 JSON, stream-json 녹화) | 골든 벡터가 파이썬에서 100% 통과, 파이썬 테스트 528+39 통과 | 해당 없음 |
| 1. MCP 서버 4종 | `mcp-local`, `mcp-wiki`(읽기 전용, 상태 없음, 이식 위험 최소) -> 이어서 `mcp-state`, `mcp-game` | `mcp_config()` command 한 줄 교체, 플래그 `--mcp-impl python|rust` | 도구 호출 응답 JSON이 골든과 바이트 동일, `test_local_mcp`·`test_wiki`·`test_state_mcp`·`test_game_mcp` 대응 벡터 100%, 74문항 평가 grounded 95% 이상·wrong 0%(파이썬 기준선 이하로 떨어지지 않음), 도구 호출 p50 지연이 파이썬 이하 | 플래그를 `python`으로(재시작만) |
| 2. 슬롯·RPC I/O | `slots`, `rpc_bridge` | 라이브러리 형태로 두지 않고 `slots init|reset` 같은 CLI와 서비스 안 모듈 | 슬롯 파일이 파이썬 생성물과 바이트 동일(Lua 이스케이프 골든), 애드온 오프라인 테스트 934건(`dev/WowfAsk/tests`)이 Rust 생성 슬롯로 통과 | 파이썬 `slots.py` 사용 |
| 3. 계산 모듈 | `grounding`, `autolink`, `prefetch`, `progress` | 서비스(파이썬)가 하위 프로세스(`wowf-ask eval-text` 같은 stdio 호출)로 부르거나, 3단계는 건너뛰고 4단계와 합침(프로세스 호출 오버헤드 대 이식 안전성 `[추정]`) | 패턴별 입출력 벡터 100%, `eval_grounding --rescore` 결과 동일, 불일치 0 | 파이썬 모듈 사용 |
| 4. 서비스 루프 + 러너 | `service`, `claude_runner`(+ `providers`), `watchdog`, `circuit`, `memory`, `retention` | 이 단계에서 전환 완료. 파이썬 서비스와 Rust 서비스는 **동시 구동 금지**(슬롯 쓰기 경합) | `bench_service`와 같은 합성 stream-json 재생에서 e2e p50 199ms 이하, 실제 claude 질의 1건 스모크, 74문항 평가 통과, 서비스 메모리 상시값이 파이썬 이하 | 파이썬 서비스로 복귀(데이터 파일 포맷이 같으므로 이전 상태 유지) |
| 5. 대시보드 API | `dashboard_server` + 정적 임베드 + 쓰기 API | 4단계와 같은 프로세스 | `test_dashboard`·`test_icon_endpoint` 대응 벡터, CSP·Host 검사 유지, 쓰기 API는 Origin·토큰 검사 통과·거부 시험 | 파이썬 서버 |

중단 규칙: 1단계 파일럿에서 (a) 골든 불일치가 계속 나오거나 (b) 실제 이식 속도가 추정의 2배보다 느리거나 (c) 평가에서 grounded 95% 미만이 되면 이후 단계를 중단하고 파이썬 유지로 돌아간다. 1단계 자체가 가치 있는 결과(설치 시 파이썬 의존이 MCP에서 먼저 사라지고 서비스 프로세스 외 상주 메모리 감소)를 낸다.

### 하지 않는 것

| 항목 | 이유 |
|---|---|
| 한 번에 전면 재작성 | 회귀 원인 분리 불가, 평가·애드온 검증이 한꺼번에 깨짐 |
| WFA 프로토콜·슬롯 포맷·DB 스키마 변경 | 애드온(Lua)과 파이썬 양쪽이 의존. 바꾸면 이식과 계약 변경이 섞여 검증 불가 |
| `wowf_db` 생성기 이식 | 빌드 시점 1회 도구 |
| MCP 서버 상주화(HTTP) | docs/20에서 비권장 판정 `[인용]` |
| asyncio류 구조 변경으로 속도 개선을 기대하는 것 | 병목이 아님 |
| 동시에 구독 로그인·제공자 추가까지 한 PR에 묶기 | 변수 분리를 위해 Rust 단계와 기능 추가를 섞지 않는다 |
| `rmcp`·`axum` 등 의존 버전 자동 추적 | `Cargo.lock` 커밋, 마이너 업데이트는 의도적으로 |
| 서명 없는 자동 업데이트 | 위험 대비 이득 작음 |

## 5. 대안 비교

| 대안 | 단일 배포 | 이식 비용 | 정규식 이식 | 기타 | 판정 |
|---|---|---|---|---|---|
| **Python 유지 + 배포만 개선**(PyInstaller onedir 또는 임베디드 파이썬 zip) | one-dir은 폴더 배포. one-file은 실행 때마다 임시 폴더(`_MEIxxxxxx`)에 압축 해제해 느리고, 강제 종료 시 잔재가 남는다 `[인용 pyinstaller.org]` | **0** | 그대로 | 백신 오탐·압축 해제 비용 `[미검증]`. 메모리 문제는 그대로(어휘 공유는 파이썬 안에서 해결 가능) | 배포만이 목표라면 가장 싸다 |
| Python + uv | 파이썬·uv 설치 필요(단일 exe 아님) | 0 | 그대로 | 현행과 사실상 같음 | 이득 작음 |
| Go | 정적 단일 exe, 크로스 컴파일, 빠른 빌드 | 파이썬 -> Go 약 1.2~1.6배 줄 수 `[추정]` | 표준 `regexp`는 RE2라 룩어라운드 없음(Rust `regex`와 같은 제약) | SQLite는 CGo(`mattn`) 또는 순수 Go 구현 선택 `[미검증]`, MCP 공식 Go SDK 존재 `[미검증]`. 가비지 컬렉션, 에러 처리 관용구 | 합리적 대안. 팀·사용자가 Rust를 지정했으므로 보류 |
| Bun/Node 단일 exe | `bun build --compile --target=bun-windows-x64`로 단일 exe `[인용 bun.sh/docs]`. 크기는 런타임 포함이라 클 것 `[미검증]` | 중 | **JS 정규식은 룩어라운드·룩비하인드 지원** -> grounding/autolink 이식이 가장 쉬움 `[추정]` | 런타임 포함 메모리, `bun:sqlite` 등 `[미검증]` | 정규식 이식이 병목이면 매력적이나 언어 변경 이득이 배포에 한정 |
| Rust | 정적 단일 exe(시험 5.5MB `[관찰]`) | 상(위 1.2) | `fancy-regex` 필요 | 메모리·동시성·타입 안전, 학습·빌드 시간(콜드 1분 15초 `[관찰]`) | **권고안(단계적)** |

**권고안 한 개: Rust 스트랭글러 이행, 1단계 MCP 파일럿에서 go/no-go.** 사유: 사용자가 Rust 전환을 요청했고, MCP 서버 4종은 상태 없는 읽기 전용이라 위험이 가장 작으며, 1단계만으로도 배포 이득이 검증되고, 정규식 위험은 3~4단계 전에 파일럿 결과로 판단할 수 있다. 배포만이 목적이라는 결론이 나오면 "Python 유지 + PyInstaller onedir"로 후퇴하는 것이 가장 단순하다.

### 사용자 결정 항목

| ID | 질문 | 제안 |
|---|---|---|
| R1 | 목적을 "배포 단순화·메모리"로 확정하는가(성능 이득 없음 동의) | 예 |
| R2 | 1단계(MCP 4종) 파일럿 착수와 중단 규칙 동의 | 예 |
| R3 | 이식 전 선행: docs/21 1단계 리팩터링을 파이썬에서 먼저 | 예 |
| R4 | 정규식 처리: `fancy-regex`로 충실 이식 vs 패턴별 파서 코드 재작성 | 패턴별로 골든 불일치 시 재작성 |
| R5 | 서비스 실행 방식: 작업 스케줄러(사용자 세션) vs Windows 서비스 | 작업 스케줄러 |
| R6 | MCP 구현: 직접 JSON-RPC vs `rmcp` | 1단계 직접 구현, 클라이언트 필요 시 `rmcp` |
| R7 | 코드 서명·백신 예외 정책 | 서명 없이 수동 배포, 백신 예외는 권하지 않음(docs/20 U4와 동일) |
| R8 | 이행 기간 동안 파이썬 쪽 신규 기능 동결 여부 | 버그 수정만 허용 |
| R9 | 저장소 구조: `rust/` 하위 워크스페이스 위치와 D: 빌드 캐시 | `CARGO_TARGET_DIR`을 D: 로(C: 여유 72GB, D: 81GB; 시험 빌드 산출물은 D:에 둠) |

## 6. 구독 모델 선택용 프런트엔드·백엔드 인터페이스에 미치는 영향

현재 대시보드는 `GET`만 제공한다(`/api/state`, `/api/queries`, `/api/query/<id>`, `/api/profiles`, `/api/profile/<pid>`, `/api/threads`, `/api/thread/<tid>`, `/api/icon`, `/api/stream`) `[관찰 dashboard_server.py]`. 제공자·모델 선택은 처음으로 **상태를 바꾸는** 동작이다.

| 후보 엔드포인트 | 메서드 | 내용 | 비고 |
|---|---|---|---|
| `/api/providers` | GET | 제공자 목록(`claude`, `codex`, `grok`, `xai`), `Capabilities`, 설치 여부, 버전 | 읽기 전용. 현재 코드에서 거의 변경 없이 추가 가능 |
| `/api/providers/<id>/models` | GET | 모델 목록과 단가(없으면 거부, docs/21 4.8) | 모델 목록의 출처(정적 표 vs CLI 질의)는 별도 결정 `[미검증]` |
| `/api/settings/provider` | GET/PUT | 선택한 제공자·모델·salvage 제공자 | **쓰기**. Origin·토큰 필수. 저장은 `data/ask/settings.json` 같은 단일 파일, 쓰기 주체는 하나 |
| `/api/auth/<id>/status` | GET | 로그인 상태(로그인 여부, 방식: 구독/API 키). 토큰 값은 절대 응답하지 않는다 | 벤더 CLI의 상태 명령을 호출 `[인용 login-research.md]` |
| `/api/auth/<id>/login` | POST | 벤더 CLI 로그인 시작(기기 코드 등), 진행은 SSE 이벤트 | 하위 프로세스 수명 관리 필요 |

Rust 전환의 영향:

1. **계약은 언어와 무관**: JSON 응답 형태만 고정하면 프런트엔드(`app.js`)는 파이썬이든 Rust든 동일하게 동작한다. 정적 파일은 `rust-embed`로 같은 CSP로 서빙된다.
2. **보안 계층을 새로 쓴다**: 쓰기 API용 Origin·토큰 검사는 파이썬 `http.server`에 덧붙이는 것보다 axum 미들웨어가 깔끔하다. 4단계(서비스 전환) 전에 쓰기 API가 필요하면 파이썬에 먼저 얹고 5단계에서 동일 동작을 이식한다.
3. **설정 파일 단일 소유**: 공존 기간에는 `settings.json` 쓰기 주체를 서비스 하나로 못 박아야 한다. 두 구현이 동시에 쓰지 않도록 4단계 "동시 구동 금지" 규칙과 같다.
4. **제공자 어댑터**: 제공자별 CLI 실행·이벤트 파싱·프로세스 트리 종료가 Rust 이행 시 `providers` 모듈로 이전된다. 선택 UI가 의존하는 것은 `Capabilities`와 상태 응답뿐이므로 이전 시기와 무관하게 UI는 안정적이다.
5. **자격 증명**: 토큰·키를 우리 프로세스가 저장하지 않는 방침(벤더 CLI가 로그인 보관)이면 언어와 무관하게 `status` 응답이 로그인 여부만 알려주면 된다. 상세는 `login-research.md`.

## 7. 확인하지 못한 것

| 항목 | 상태 |
|---|---|
| `rusqlite 0.43.0` 번들 SQLite 버전, `Connection`의 스레드 안전성 설명 | 문서 페이지에서 확인 못 함 `[미검증]` |
| Rust 서비스 메모리·질의 e2e 실측 | 시험은 의존 크레이트 링크·빌드·기동·MCP 핸드셰이크까지만. 서비스 이식은 하지 않았다 |
| `fancy-regex` 룩어라운드 범위와 성능, 기존 패턴과의 일치 | 확인 못 함 `[미검증]` |
| `+crt-static` 정적 CRT 빌드, 서명·SmartScreen·백신 오탐 | 확인 못 함 `[미검증]` |
| Go·Bun 쪽 SQLite·MCP SDK 세부와 바이너리 크기 | 확인 못 함 `[미검증]` |
| Claude Code가 MCP `2026-07-28`을 협상하는지(현재 서버는 `2025-03-26`) | 확인 못 함. rmcp는 구버전 협상으로 응답했다 `[관찰]` |
| 서비스 자동 시작 방식 | `install.ps1`은 애드온·슬롯 junction 연결만 하고 작업 스케줄러 등록은 없다 `[관찰]`. 현재 서비스를 누가 어떻게 띄우는지는 확인 못 함 |

## 8. 근거

| 항목 | URL | 접속일 |
|---|---|---|
| 성능 실측 | `docs/20-performance.md`(저장소) | 2026-12-03 |
| 제공자 추상화 | `docs/21-providers.md`(저장소) | 2026-12-03 |
| 크레이트 버전·날짜 | https://crates.io/api/v1/crates/{name} (tokio, axum, serde, serde_json, rusqlite, sqlx, rmcp, notify, clap, tracing, tracing-subscriber, regex, fancy-regex, unicode-normalization, rust-embed, include_dir, windows-service, win32job, self_update, reqwest, tray-icon, rust-mcp-sdk, cargo-dist 등) | 2026-12-03 |
| rmcp 공식 SDK README | https://github.com/modelcontextprotocol/rust-sdk (README, `crates/rmcp/Cargo.toml`) | 2026-12-03 |
| axum SSE | https://docs.rs/axum/latest/axum/response/sse/index.html | 2026-12-03 |
| tokio Command | https://docs.rs/tokio/latest/tokio/process/struct.Command.html | 2026-12-03 |
| windows-service | https://docs.rs/windows-service/latest/windows_service/ | 2026-12-03 |
| PyInstaller one-file | https://pyinstaller.org/en/stable/operating-mode.html | 2026-12-03 |
| Bun 단일 실행 파일 | https://bun.sh/docs/bundler/executables (검색 결과 요약, 직접 열람은 404) | 2026-12-03 |
| 구독 로그인 조사 | `docs/results/subscription/login-research.md`(저장소) | 2026-12-03 |

시험 환경: 시험 코드는 scratchpad의 `probe` 폴더(저장소 밖), 빌드 산출물은 `D:/scratch/probe-target`. 저장소에는 Cargo 파일을 만들지 않았다.
