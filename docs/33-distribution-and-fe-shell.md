# 33. 배포 형태와 FE 실행 형태 결정 (uv 배포, `--app` 창, Rust 전환 보류)

## 문서 정보
- 작성: 2026-12-05. 상태: **결정됨, 미구현**. 이 문서는 코드를 바꾸지 않는다. 구현은 진행 중인 기능 수정이 끝난 뒤 이 문서를 기준으로 시작한다.
- 이 문서의 범위: (1) 일반 플레이어가 와스크를 설치하고 갱신하는 방법, (2) 설치된 서비스를 사람이 보는 FE 창의 형태, (3) Rust 전환과 npm 배포의 위치. 구독 로그인과 모델 선택은 별건이며 [22-subscription-login-and-rust](22-subscription-login-and-rust.md)가 다룬다.
- 근거 자료: [results/subscription/rust-research.md](results/subscription/rust-research.md)(이하 RR), [results/subscription/fe-research.md](results/subscription/fe-research.md)(이하 FR), `docs/20`(성능 실측), `docs/release-audit.md`(공개 전 점검), 2026-12-05 논의의 웹 조사(3절 출처).
- 표기: `[관찰]` 이 PC에서 확인, `[인용]` 외부 문서에서 확인, `[추정]` 근거를 붙인 판단, `[미검증]` 확인하지 못함.

## 0. 결정 요약 (사용자, 2026-12-05)

| ID | 결정 | 한 줄 이유 |
|---|---|---|
| D1 | 설치 대상은 **일반 플레이어까지** 고려한다. | Python, Node, `gh`를 갖췄다고 가정할 수 없다. |
| D2 | 지금의 배포는 **uv(`uv tool install`)** 로 한다. 서비스는 Python 그대로다. | Node 기술이 없고, uv는 Python을 자동으로 받아 오며 갱신 명령이 있다. |
| D3 | FE는 **`--app` 창**(브라우저 앱 창, 이하 B')으로 기록한다. 서비스는 지금처럼 로컬 웹서버이고, 사용자는 브라우저 탭이 아닌 앱 모양 창으로 연다. | 코드 변경이 거의 없고 되돌리기 쉽다. |
| D4 | **Rust 전환과 npm 배포는 차후**로 한다. Tauri 셸도 Rust와 함께 보류한다. 재검토 조건은 6절이다. | 지금 이득이 큰 것은 설치와 갱신 경로이고 Rust 이식은 2.5~3.5개월이 든다 `[추정 RR]`. |
| D5 | 구독 로그인은 이 논의와 **분리**해 docs/22에서 별건으로 진행한다. | 방침(구독 로그인 전용, API 키 없음, 개인용 로컬 앱)은 바뀌지 않는다. |
| D6 | 랜딩페이지 설치 문구는 저장소에서 찾지 못했다. 수정안만 8절에 둔다. | `[관찰]` 저장소에 랜딩페이지가 없다. |

표기 메모: D3의 사용자 표기는 "B --app"이었다. 이 문서는 이를 Tauri 창(B)이 아니라 **`--app` 모드 창(B')** 으로 해석했다. Tauri는 D4에 따라 보류다. 해석이 다르면 3.2절과 D3만 고친다.

## 1. 현재 상태 `[관찰]`

| 항목 | 내용 |
|---|---|
| 서비스 | `python -X utf8 tools\wowf_ask\service.py --game-root <경로>` 한 프로세스. 대시보드는 같은 프로세스의 `ThreadingHTTPServer`(`dashboard_server.py`), 기본 포트 8777, `127.0.0.1` 바인딩. |
| 게임 연동 | `Logs/General.log`를 tail해 질문을 읽고, 답은 슬롯 애드온 256개의 `Data.lua`에 쓴다. 서비스는 게임이 꺼져 있어도 떠 있을 수 있다. |
| 설치 절차 | README: 저장소 clone, `slots.py init`, `build.py build`(QuestieDB 때문에 `gh` 필요), `install.ps1`(AddOns에 junction 258개). 파일 복사는 없다. |
| 런타임 의존 | Python 3.10 이상(표준 라이브러리만), `claude` CLI. `pyproject.toml`은 "설치형 패키지가 아니라 스크립트 모음"이고 `packages = []`다. |
| 데이터 | `data/db/local.sqlite` 85.5MB, git 제외. 사용자가 `build.py`로 만든다. 위키(`wiki/`)와 애드온 데이터(`dev/WowfAskData`)는 별도다. |
| 이 PC 도구 | Python 3.13, Node 24.13, npm 11.12, uv, winget, cargo. pipx와 scoop은 없다. `claude`는 npm이 아닌 네이티브 설치다(`~/.local/bin/claude.exe`). |
| 랜딩페이지 | 없다. `docs/html/`에는 `project-overview.html`과 `wow-ipc-research.html`만 있고, 설치 안내는 README와 project-overview 11절에 있다. |

## 2. 기존 결정과의 관계

| 기존 결정(docs/22) | 이번 결정의 영향 |
|---|---|
| S4 Rust 이행 승인과 1단계 파일럿 | **보류**. P6, P8은 보류다. 단, 이식 순서의 근거(계약 우선, 스트랭글러, 1단계가 되돌리기 쉬운 첫걸음)는 그대로 유효하다. |
| S12 셸은 Tauri v2, 로컬 HTTP 없음 | **보류**. 릴리스는 Python 서비스의 로컬 HTTP다. FR의 시험 결과(두 probe 모두 `app.js` 0줄 수정)는 Rust 이행 때 재사용한다. |
| 5.2 쓰기 API 보안 7조건(W1~W7) | 범위가 **넓어진다**. HTTP가 릴리스에 남으므로 구독 로그인의 쓰기 API(설정 저장, 로그인 시작)를 열기 전에 W1~W7이 릴리스에도 필요하다. docs/22 5.2에 반영했다. |
| S13 macOS는 추후 | 변동 없다. 단 uv는 mac에서도 같은 명령이라 Rust보다 mac 이행이 쉽다 `[추정]`. |
| S14 Claude Agent SDK 미채택, S1 개인용 로컬 앱 | 변동 없다. |
| 5.5의 OS 추상화 규칙 | 지금 적용하는 규칙으로 유지한다(경로, `claude` 탐색, 슬롯 연결 등을 한 곳에 모은다). 패키징 작업에서도 필요하다. |

## 3. 조사 요약

### 3.1 배포와 업데이트

| 안 | 사용자가 먼저 갖춰야 할 것 | 설치와 갱신 | 평가 |
|---|---|---|---|
| GitHub zip | Python, `gh` | 수동 교체 | 업데이트 감지와 롤백이 없다. 일반 플레이어에게 부적합하다. |
| **uv tool(채택)** | uv(Python은 자동) | `uv tool install`, `uv tool upgrade` | 아래 설명. |
| npm 전역 설치 + Python 코드 | Node와 Python | `npm i -g`, `npm update -g` | 래퍼일 뿐이고 Python이 따로 필요하다. Node 기술이 없다. |
| npm + 플랫폼 바이너리 | Node | `npm i -g` | Rust 이행 이후의 안이다(D4). |
| 자체 업데이터 + 바이너리 | 없음 | 앱이 직접 갱신 | 서명과 업데이터를 직접 만들어야 한다. RR은 1차 릴리스에서 보류했다. |

uv 근거 `[인용]`: `uv tool install`은 패키지 이름이나 git URL로 격리된 가상 환경에 설치하고 실행 파일을 도구 bin 폴더에 연결한다. Python이 없으면 자동으로 받아 오고, `uv tool upgrade`로 갱신하며 설치 때의 버전 제약을 유지한다. git URL로 설치한 도구의 `upgrade` 동작과 롤백(고정 버전 재설치)은 이 PC에서 시험하지 않았다 `[미검증]`.

npm 근거 `[인용, 2차 자료]`: 플랫폼별 바이너리를 `optionalDependencies`로 거는 방식이 esbuild, Sentry 등이 쓰는 표준이다. `--no-optional`로 설치하면 깨진다. 패키지 크기 상한과 85MB급 데이터 동봉 가능 여부는 확인하지 못했다 `[미검증]`.

Claude Code 근거 `[인용]`: 네이티브 설치는 백그라운드에서 스스로 갱신하고 Homebrew·WinGet 설치는 수동이다. 와스크 사용자는 `claude`를 이미 갖고 있어야 하지만 Node를 갖는다는 보장은 없다. 그래서 npm 배포는 일반 플레이어에게 추가 설치를 요구한다.

### 3.2 FE 실행 형태

| 안 | 상태 |
|---|---|
| A. 브라우저 탭(현재) | 코드 변경 없음. 탭을 닫아도 서비스는 돈다. |
| **B'. `--app` 창(채택)** | 브라우저의 앱 모드(`--app=<url>`)로 같은 대시보드를 탭 없는 창에 띄운다. `app.js` 변경 0, 새 의존 0. 이 PC에서 동작을 시험하지 않았다 `[미검증]`. |
| B. Tauri v2 창 | 서비스가 Rust일 때 이득이 크다(포트 없음, 트레이, 단일 인스턴스). Python 서비스 위에서는 얇은 창일 뿐이라 Rust 툴체인 부담만 늘어난다. 보류(D4). |

WebView2 근거 `[인용]`: Windows 11에는 Evergreen WebView2 런타임이 OS에 포함된다. Microsoft는 없는 경우를 대비해 확인과 설치를 권한다. Tauri를 쓰게 되는 시점의 근거다. `tauri build --no-bundle`은 설치 프로그램 없이 실행 파일만 만든다.

### 3.3 서명과 보안 경고 `[인용, 2차 자료]`

브라우저로 받은 파일에는 Mark-of-the-Web이 붙고, 패키지 관리자가 받은 파일에는 안 붙는다는 것이 2차 자료의 설명이다. 다만 Windows 11의 Smart App Control은 평판이 없는 미서명 실행 파일을 MOTW와 무관하게 막을 수 있다. 이 PC에서 시험하지 않았다 `[미검증]`. uv가 만드는 `.exe` 시작 파일(entry point shim)의 서명 여부와 백신 반응도 확인하지 못했다 `[미검증]`.

### 3.4 출처
- uv 도구: https://docs.astral.sh/uv/guides/tools/ , Python 자동 설치: https://docs.astral.sh/uv/concepts/python-versions/
- npm 플랫폼 바이너리: https://www.github.com/evanw/esbuild/issues/789 , https://blog.sentry.io/publishing-binaries-on-npm/
- WebView2 배포: https://learn.microsoft.com/microsoft-edge/webview2/concepts/distribution
- Tauri CLI(`--no-bundle`): https://v2.tauri.app/reference/cli/
- Claude Code 설치와 갱신: https://code.claude.com/docs/en/setup
- Mark-of-the-Web, 평판: https://textslashplain.com/2016/04/04/downloads-and-the-mark-of-the-web/ , https://learn.microsoft.com/windows/apps/package-and-deploy/smartscreen-reputation

## 4. 선택한 구조

```
사용자 PC
  uv(설치 1회)  ──>  wask 패키지(Python, uv tool 환경)  ──>  `wask` 명령
                            │
   ┌────────────────────────┼─────────────────────────────┐
   wask serve               wask app                      wask install / update
   (서비스, 로컬 HTTP)       (--app 창 열기)               (애드온 연결, 데이터 팩)
        │
        └─ General.log tail, 슬롯 쓰기, claude -p 서브프로세스
```

- 서비스와 창은 **별개 프로세스**다. 게임 로그를 계속 읽어야 하므로 창을 닫아도 서비스는 살아 있어야 한다. 창은 서비스에 접속하는 클라이언트다.
- 명령 이름(`wask`, `wask serve` 등)은 가칭이다. 확정은 패키징 착수 때 한다.

## 5. 구현 전 할 일 (착수 순서, 모두 미구현)

규모 표기는 docs/22 6절과 같다: `S` 1~2일, `M` 3~5일, `L` 1~2주 `[추정]`.

| 단계 | 내용 | 규모 |
|---|---|---|
| R1 시험 | (a) `--app` 창이 이 PC의 Edge와 Chrome에서 뜨는지, 크기와 위치 기억, 팝업(`window.open`) 동작, 앱 전용 프로필(`--user-data-dir`) 격리, 서비스 포트 충돌 처리. (b) 로컬 경로로 `uv tool install`한 뒤 `upgrade`와 고정 버전 재설치(롤백)가 되는지. (c) uv가 만든 시작 파일이 Smart App Control·SmartScreen·백신에서 막히는지. | S |
| R2 패키징 | 평면 구조(`tools/`, `dev/`, `docs/`, `wiki/`)를 설치 가능한 패키지로 바꾼다. `pyproject.toml`의 `packages = []`와 저장소 상대 경로(`data/ask/`, 대시보드 정적 파일, 위키, 애드온 소스)를 정리한다. 사용자 데이터는 `%LOCALAPPDATA%` 아래로 옮기고 5.5의 `Paths` 추상화를 쓴다. | L |
| R3 데이터 팩 | `local.sqlite`와 `WowfAskData`는 사용자가 만들 수 없다(`gh`와 QuestieDB가 필요). 릴리스 자산으로 미리 빌드해 두고 `sha256`을 붙여 `wask update-data`로 내려받는다. **공개 전 선행 조건**: `docs/release-audit.md` 11항(Leatrix 추출 데이터의 허락 미확인), QuestieDB 라이선스 혼재 단서, wago 권리(개인 사용 목적)를 확인하고, GPL-3.0 배포 방침에 따라 고지·사본·생성기 소스를 동봉한다. **압축**: 릴리스 자산은 `local.sqlite`를 xz(파이썬 표준 `lzma`, 프리셋 6)로 압축해 올리고 `wask update-data`가 내려받은 뒤 `sha256`을 확인하고 한 번 풀어 `%LOCALAPPDATA%`의 일반 SQLite 파일로 둔다. 실행 중에는 압축하지 않은 파일을 그대로 읽으므로 질의 속도에 영향이 없다. 압축 풀기는 설치와 갱신 때 한 번이다. 측정 [관찰, 2026-12-05, 이 PC의 `data/db/local.sqlite` 85.5MB]: xz 6 → 10.8MB(12.7%, 압축 16.1초, 풀기 0.57초), gzip 9 → 18.2MB(21.3%, 압축 4.2초, 풀기 0.17초). 파이썬 3.13 표준 라이브러리에는 zstd가 없어서(3.14의 `compression.zstd`부터) xz를 고른다. DB 안에서 칼럼 단위로 압축하는 방식은 질의마다 풀어야 해서 채택하지 않는다. 해시는 압축 파일과 풀린 파일 둘 다 적는다. | M~L |
| R4 설치 명령 | `install.ps1`을 `wask install`로 옮긴다. 게임 종료 확인, AddOns junction, 슬롯 생성은 지금과 같고 게임 폴더는 읽기만 하는 원칙을 유지한다. 패키지 폴더가 갱신 때 바뀌어도 junction이 끊기지 않는지가 쟁점이다 `[미검증]`. 끊기면 복사 방식으로 바꾼다. | M |
| R5 갱신과 롤백 | `wask update`(코드는 `uv tool upgrade`, 데이터는 R3), 시작 때 새 버전 확인, 실패 시 고정 버전으로 되돌리기. | M |
| R6 FE 창 | `wask app`: 서비스가 없으면 띄우고 `--app` 창을 연다. 브라우저가 없을 때 안내, 두 번 실행해도 창 하나. | S~M |
| R7 문서 | README 설치 절 개정, 랜딩페이지(8절), `project-overview.html` 11절. | S |
| 병행 | docs/22 P3: 쓰기 API 보안 W1~W7을 릴리스 HTTP에 적용한다(구독 로그인 쓰기 API 전에 필수). | M |

**첫 설치 마찰**: 일반 플레이어는 uv도 `claude`도 없다. 설치 안내는 (1) uv 설치, (2) `claude` 설치와 로그인(구독 로그인은 docs/22 소관), (3) `uv tool install ...`과 `wask install`의 순서가 된다. uv 설치 방법(공식 설치 스크립트, winget)과 winget 패키지 이름은 R1에서 확인한다 `[미검증]`. 이 마찰이 일반 플레이어에게 큰지는 6절의 재검토 조건 ①로 판단한다.

## 6. 보류한 안과 재검토 조건

| 보류한 안 | 재검토 조건 |
|---|---|
| Rust 전환(단일 실행 파일, npm 플랫폼 패키지 배포) | 아래 중 둘 이상이 성립할 때. ① uv 설치 단계 자체나 Python 환경 문제로 일반 플레이어의 설치 실패가 실제로 반복된다. ② Python 서비스의 메모리·프로세스 수명 문제가 사용에 지장을 준다(어휘 33MB x 2 중복 등 `[인용 RR 1.1]`). ③ 기능이 안정돼 이식 기간 동안 Python 기능 동결이 가능하다. ④ Node 배포 경험이 생겼거나 npm 대신 다른 실행 파일 배포 수단을 고를 수 있다. ⑤ 서명 인증서가 생겼다. |
| Tauri v2 셸 | Rust 서비스가 생길 때 함께 재검토한다. 포트 없는 구조, 트레이, 단일 인스턴스가 필요해지는 것이 계기다. FR의 시험 세트를 다시 돌린다. |
| npm 래퍼(Python 코드를 npm으로 배포) | 채택하지 않는다. Python이 어차피 필요해 이득이 없다. |
| 자체 업데이터 | 서명 인증서와 Rust 이행 이후. |

**되돌리기 쉬운 단계적 경로**: uv 배포(지금) → 필요하면 RR의 1단계(MCP 서버 4종만 Rust, 되돌림은 `--mcp-impl python`) → 서비스·대시보드 이식 → Tauri 셸과 npm 플랫폼 패키지. 각 단계는 계약 우선 순서(docs/22 5.3)를 따르므로 앞 단계에서 만든 패키징, 데이터 팩, `wask` 명령 이름은 뒤 단계에서도 유지된다 `[추정]`.

## 7. 위험과 열린 질문

| 위험 | 내용 | 완화 |
|---|---|---|
| uv 설치 마찰 | 일반 플레이어가 uv, `claude` 설치와 로그인을 거쳐야 한다. | 설치 안내를 3단계로 줄이고 R1에서 가장 짧은 경로를 확인한다. |
| 미서명 시작 파일 | uv의 `.exe` 시작 파일이 Smart App Control에서 막힐 수 있다 `[미검증]`. | R1(c)에서 시험하고 결과에 따라 안내문을 쓴다. 막히면 Rust 재검토 조건 ⑤의 비중이 커진다. |
| 데이터 팩 배포 권리 | Leatrix 허락, QuestieDB 혼재, wago 권리가 해결되지 않으면 일반 배포를 못 한다. | R3 선행 조건. 데이터 팩 없이는 첫 질문이 돌지 않으므로 일정의 병목이다. |
| 갱신 중 서비스 | 서비스가 떠 있는 동안 코드를 갱신하면 파일이 잠기거나 반쪽 상태가 된다. | `wask update`가 서비스를 먼저 멈추고 갱신한다(R5). |
| 슬롯 연결 | junction이 패키지 폴더를 가리키면 갱신 때 끊길 수 있다. | R4에서 확인하고 복사 방식으로 전환한다. |
| HTTP 보안 | 로컬 HTTP가 릴리스에 남는다. | docs/22 5.2의 W1~W7, 그리고 `127.0.0.1` 바인딩. |
| `--app` 의존 | 브라우저가 없거나 앱 모드가 막힌 환경이 있다 `[미검증]`. | 브라우저 탭 열기(A)로 되돌아간다. 둘 다 같은 대시보드다. |

열린 질문: 패키지를 PyPI에 공개할지 git URL로 설치하게 할지, 공개 시 이름은 무엇인지(미결정). 갱신 확인 주기. 데이터 팩을 코드와 같은 릴리스에 둘지 따로 둘지.

## 8. 랜딩페이지 설치 문구 수정안 `[미검증: 대상 페이지를 저장소에서 찾지 못함]`

대상 페이지가 정해지면 아래 흐름으로 쓴다. 명령어는 R2 이후 확정된 것으로 바꾼다.

1. 필요한 것: Windows, 와우 포에버 클라이언트, Claude 구독(Claude Code 설치).
2. 설치: uv를 설치하고 `uv tool install <패키지>`를 실행한다. Python은 uv가 자동으로 받는다.
3. 연결: 게임을 끈 상태에서 `wask install`(애드온 연결과 데이터 내려받기).
4. 실행: `wask app`. 갱신은 `wask update`.

피해야 할 문구: npm, npx 명령(Node 불필요), "Python 3.10 이상을 설치하세요", "clone 후 `build.py` 실행".

## 9. 결정 기록

- 2026-12-05 사용자: 설치 대상은 일반 플레이어까지 고려한다. Node 기술이 없으므로 배포는 uv로 진행하고 문서를 수정한다. Rust 전환(npm 배포)은 차후로 결정해 문서를 갱신한다. FE 형태는 "B --app"으로 기록한다. 이 결정에 맞춰 문서를 갱신하고 병합한다. 진행 중인 기능 수정이 끝난 뒤 이 문서를 사용한다.
- 영향받은 문서: docs/22(S4, S12, 5.2, 5.4, 5.5, P6, P8, P10 표기), docs/13(백로그 항목), docs/index.md, docs/results/subscription의 `fe-research.md`와 `rust-research.md`(상태 안내), `project-overview.html`(예정 기능 표). docs/11에는 배포·FE 형태를 다루는 절이 없어 변경하지 않았다.
