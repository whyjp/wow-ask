# 33. 배포 형태와 FE 실행 형태 결정 (uv 배포, pywebview 창과 트레이, Rust 전환 보류)

> **안내(2026-12-05)**: 데이터 배포 방식(PyPI 데이터 패키지), 설치·갱신 절차, 구현 단계(R1~R8)는 [36-public-beta-plan](36-public-beta-plan.md)이 대체한다. 이 문서에서 바뀌는 문장의 목록은 36의 8.1절에 있다.

## 문서 정보
- 작성: 2026-12-05. 개정: 2026-12-05(FE를 `--app` 창에서 pywebview 창과 트레이로 변경, D3·D7). 상태: **결정됨, 미구현**. 이 문서는 코드를 바꾸지 않는다. 구현은 진행 중인 기능 수정이 끝난 뒤 이 문서를 기준으로 시작한다.
- 이 문서의 범위: (1) 일반 플레이어가 와스크를 설치하고 갱신하는 방법, (2) 설치된 서비스를 사람이 보는 FE 창의 형태, (3) Rust 전환과 npm 배포의 위치. 구독 로그인과 모델 선택은 별건이며 [22-subscription-login-and-rust](22-subscription-login-and-rust.md)가 다룬다.
- 근거 자료: [results/subscription/rust-research.md](results/subscription/rust-research.md)(이하 RR), [results/subscription/fe-research.md](results/subscription/fe-research.md)(이하 FR), `docs/20`(성능 실측), `docs/release-audit.md`(공개 전 점검), 2026-12-05 논의의 웹 조사(3절 출처).
- 표기: `[관찰]` 이 PC에서 확인, `[인용]` 외부 문서에서 확인, `[추정]` 근거를 붙인 판단, `[미검증]` 확인하지 못함.

## 0. 결정 요약 (사용자, 2026-12-05)

| ID | 결정 | 한 줄 이유 |
|---|---|---|
| D1 | 설치 대상은 **일반 플레이어까지** 고려한다. | Python, Node, `gh`를 갖췄다고 가정할 수 없다. |
| D2 | 지금의 배포는 **uv(`uv tool install`)** 로 한다. 서비스는 Python 그대로다. | Node 기술이 없고, uv는 Python을 자동으로 받아 오며 갱신 명령이 있다. |
| D3 | **개정(사용자 2026-12-05)**: FE는 **pywebview 네이티브 창**(이하 P)으로 한다. 서비스는 지금처럼 로컬 웹서버(`127.0.0.1`)이고, 창은 OS 웹뷰(Windows는 WebView2)로 그 주소를 연다. 처음 기록은 `--app` 창(B')이었고, 이제는 pywebview를 쓸 수 없을 때의 **폴백**이다(탭 열기 A가 그 다음). | Tauri와 같은 렌더러를 Rust 없이 Python 의존만으로 쓰고, 브라우저 종류에 기대지 않으며, `app.js`는 그대로다. |
| D7 | **트레이 아이콘을 계획에 포함한다**(사용자 2026-12-05). 서비스는 트레이 프로세스가 맡고, 창을 닫아도 서비스와 트레이는 남는다. 종료는 트레이 메뉴에서 한다. | 서비스는 게임 로그를 계속 읽어야 하므로 창과 수명이 달라야 한다. |
| D8 | **"표준 라이브러리만 쓴다"는 원칙을 폐기한다**(사용자 2026-12-05). 필요한 라이브러리는 `pyproject.toml`의 `dependencies`에 추가해 쓴다. | pywebview, pystray처럼 앱 방식 실행과 트레이에 필요한 것을 직접 만들 이유가 없다. |
| D9 | **PyPI 공개 배포를 계획에 포함한다**(사용자 2026-12-05). 일반 게이머(비개발자)가 `uv tool install <이름>` 한 줄로 설치하게 한다. 개발과 시험은 로컬 경로·git URL로 하고, 공개 전 점검(7.2절)이 끝난 뒤 PyPI에 올린다. | 비개발자에게 git URL과 `git` 설치를 요구할 수 없고, `uv tool upgrade`의 정석 경로가 PyPI다. |
| D4 | **Rust 전환과 npm 배포는 차후**로 한다. Tauri 셸도 Rust와 함께 보류한다. 재검토 조건은 6절이다. | 지금 이득이 큰 것은 설치와 갱신 경로이고 Rust 이식은 2.5~3.5개월이 든다 `[추정 RR]`. |
| D5 | 구독 로그인은 이 논의와 **분리**해 docs/22에서 별건으로 진행한다. | 방침(구독 로그인 전용, API 키 없음, 개인용 로컬 앱)은 바뀌지 않는다. |
| D6 | 랜딩페이지는 `site/index.html`(GitHub Pages `https://whyjp.github.io/wow-ask/`)이다. 설치 문구는 정식 설치 절차(CurseForge 애드온, `uv tool install wow-ask`, `wask install`, `와스크` 아이콘 실행)이고 개발 체크아웃 절차(저장소 받기, `python` 스크립트)는 `CONTRIBUTING.md` 에 있다. 8절의 수정안은 R2 이후에 반영한다. | `[관찰]` `site/index.html` 이 있고 설치 단계의 원천은 `tools/site/install_steps.json` 한 곳이다(`tools/publish_pages.py` 가 페이지의 명령과 제목이 원천과 같은지 검사). 배포는 GitHub Actions(`.github/workflows/pages.yml`)가 main 병합 때 한다. |

표기 메모: 처음 D3의 사용자 표기는 "B --app"이었고 문서는 이를 `--app` 모드 창(B')으로 해석했다. 같은 날 사용자가 Python 안에서 앱 방식으로 실행하는 길을 물었고, 그 답으로 pywebview(P)와 트레이를 택했다. Tauri(B)는 D4에 따라 계속 보류다. 서비스, 로컬 HTTP, uv 배포는 바뀌지 않는다.

## 1. 현재 상태 `[관찰]`

| 항목 | 내용 |
|---|---|
| 서비스 | `python -X utf8 -m wask serve --game-root <경로>` 한 프로세스. 대시보드는 같은 프로세스의 `ThreadingHTTPServer`(`dashboard_server.py`), `127.0.0.1` 바인딩, 포트는 18000 부터 비어 있는 첫 포트(18000번대가 모두 점유되면 19000번대, 실행마다 바뀌고 FE 는 상태 파일 `service.json` 로 안다). |
| 게임 연동 | `Logs/General.log`를 tail해 질문을 읽고, 답은 슬롯 애드온 256개의 `Data.lua`에 쓴다. 서비스는 게임이 꺼져 있어도 떠 있을 수 있다. |
| 설치 절차 | README: 저장소 clone, `wask.slots init`, `build.py build`(QuestieDB 때문에 `gh` 필요), `install.ps1`(AddOns에 junction 257개). 파일 복사는 없다. |
| 런타임 의존 | Python 3.11 이상, `claude` CLI. 외부 패키지는 앱 창의 `pywebview`(Windows 조건, 7.1 의 기록) 하나이고 나머지는 표준 라이브러리다("표준 라이브러리만" 원칙은 D8로 폐기했고, 이미 있는 모듈을 다시 쓰자는 뜻은 아니다). 코드와 데이터는 단일 wheel `wow-ask` 로 묶인다(docs/36c 3절). |
| 데이터 | `data/db/local.sqlite` 85.5MB, git 제외. 사용자가 `build.py`로 만든다. 위키(`wiki/`)와 데이터 고지(`licenses/`)는 별도다. |
| 이 PC 도구 | Python 3.13, Node 24.13, npm 11.12, uv, winget, cargo. pipx와 scoop은 없다. `claude`는 npm이 아닌 네이티브 설치다(`~/.local/bin/claude.exe`). |
| 랜딩페이지 | `site/index.html`과 `site/en/index.html`(자급형 정적 페이지, main 에 합쳐질 때 `.github/workflows/pages.yml` 이 검사(`build_site.py --check`, `publish_pages.py`, 시험)를 돌린 뒤 `site/` 를 GitHub Pages 로 올린다. 저장소 Settings > Pages > Source 는 GitHub Actions. 원천은 `tools/site/`: 구조 템플릿 하나와 `i18n/ko.json`, `i18n/en.json`, 구조도 `diagrams/architecture.svg`를 `tools/build_site.py`가 합쳐 두 페이지를 만든다. CSS는 대시보드와 같은 와스크 CSS 원천 `css/`에서 `build_site.py`가 `site/css/`로 옮긴다(손으로 고치지 않는다, docs/35). 가이드의 구조도(게임, 로컬 서비스, AI·자료·이력·인터넷)는 README의 `docs/img/architecture*.svg`(외부 통신 표시 중심)와 내용이 달라 원천을 합치지 않고 따로 둔다. 목적지와 용어는 두 도형이 같은 말을 쓰도록 유지한다). 설치 안내는 README, project-overview 11절, 랜딩페이지에 있고 명령은 같다. 게임 안에는 설치 안내가 없고, 설정 `기본` 탭의 `설치 방법` 버튼이 랜딩페이지 주소를 복사용 입력칸에 보여 준다(사용자 2026-12-05, docs/11 42절). |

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
| **uv tool + PyPI 공개(채택, D2·D9)** | uv(Python은 자동) | `uv tool install <이름>`, `uv tool upgrade` | 아래 설명. 개발·시험 단계는 로컬 경로나 git URL에서 설치한다. |
| npm 전역 설치 + Python 코드 | Node와 Python | `npm i -g`, `npm update -g` | 래퍼일 뿐이고 Python이 따로 필요하다. Node 기술이 없다. |
| npm + 플랫폼 바이너리 | Node | `npm i -g` | Rust 이행 이후의 안이다(D4). |
| 자체 업데이터 + 바이너리 | 없음 | 앱이 직접 갱신 | 서명과 업데이터를 직접 만들어야 한다. RR은 1차 릴리스에서 보류했다. |

uv 근거 `[인용]`: `uv tool install`은 패키지 이름이나 git URL로 격리된 가상 환경에 설치하고 실행 파일을 도구 bin 폴더에 연결한다. Python이 없으면 자동으로 받아 오고, `uv tool upgrade`로 갱신하며 설치 때의 버전 제약을 유지한다. git URL로 설치한 도구의 `upgrade` 동작과 롤백(고정 버전 재설치)은 이 PC에서 시험하지 않았다 `[미검증]`.

npm 근거 `[인용, 2차 자료]`: 플랫폼별 바이너리를 `optionalDependencies`로 거는 방식이 esbuild, Sentry 등이 쓰는 표준이다. `--no-optional`로 설치하면 깨진다. 패키지 크기 상한과 85MB급 데이터 동봉 가능 여부는 확인하지 못했다 `[미검증]`.

Claude Code 근거 `[인용]`: 네이티브 설치는 백그라운드에서 스스로 갱신하고 Homebrew·WinGet 설치는 수동이다. 와스크 사용자는 `claude`를 이미 갖고 있어야 하지만 Node를 갖는다는 보장은 없다. 그래서 npm 배포는 일반 플레이어에게 추가 설치를 요구한다.

### 3.2 FE 실행 형태

| 안 | 상태 |
|---|---|
| A. 브라우저 탭(현재) | 코드 변경 없음. 탭을 닫아도 서비스는 돈다. 마지막 폴백이다. |
| **P. pywebview 창 + 트레이(채택, D3·D7)** | `pywebview`가 OS 웹뷰(Windows는 WebView2, mac은 WKWebView)로 같은 대시보드 주소를 자체 제목과 아이콘의 네이티브 창에 연다 `[인용]`. Rust가 필요 없고 `app.js` 변경은 0을 목표로 한다. 트레이는 `pystray`로 만든다. 새 의존이 생긴다(아래). 이 PC에서 동작을 시험하지 않았다 `[미검증]`. |
| B'. `--app` 창(폴백) | 브라우저의 앱 모드(`--app=<url>`)로 같은 대시보드를 탭 없는 창에 띄운다. 새 의존 0. pywebview를 쓸 수 없을 때(의존 설치 실패, WebView2 없음) 쓴다. 이 PC에서 동작을 시험하지 않았다 `[미검증]`. |
| B. Tauri v2 창 | 서비스가 Rust일 때 이득이 크다(포트 없음, 트레이, 단일 인스턴스). Python 서비스 위에서는 얇은 창일 뿐이라 Rust 툴체인 부담만 늘어난다. 보류(D4). |

WebView2 근거 `[인용]`: Windows 11에는 Evergreen WebView2 런타임이 OS에 포함된다. Microsoft는 없는 경우를 대비해 확인과 설치를 권한다. pywebview(P)가 Windows에서 쓰는 렌더러이고, Tauri를 쓰게 되는 시점의 근거이기도 하다. `tauri build --no-bundle`은 설치 프로그램 없이 실행 파일만 만든다.

P안의 의존과 쟁점 `[인용 또는 추정, 모두 이 PC에서 미검증]`:
- **의존**: `pywebview`(Windows에서는 `pythonnet` 같은 바이너리 휠에 기댄다), `pystray`(아이콘 이미지에 `Pillow` 필요). "표준 라이브러리만" 원칙은 D8로 폐기했으므로 기본 의존성으로 추가한다. 다만 설치와 동작이 되는지(Python 3.13용 `pythonnet` 휠 등)는 R1에서 확인한다.
- **진입점**: `pyproject.toml`의 `[project.gui-scripts]`로 콘솔 창이 없는 시작 파일을 만든다. uv가 이를 `uv tool install`에서 창 없는 시작 파일로 만드는지 R1에서 확인한다. 바로가기(`.lnk`)는 이 시작 파일을 가리킨다.
- **창 상태**: 크기·위치 기억은 pywebview가 해 주지 않을 수 있어 직접 저장한다(`%LOCALAPPDATA%`). 대시보드의 브라우저 저장소 값(테마 등)이 창을 닫아도 유지되는지(비영구 모드가 기본일 수 있다)와 저장 경로 지정이 필요한지 확인한다.
- **팝업과 이벤트**: `window.open` 팝업, `EventSource`(서버 푸시)가 pywebview 창에서 지금과 같이 도는지 확인한다(docs/22 P10의 팝업 연결 배지와 같은 시험).
- **스레드**: pywebview는 보통 메인 스레드에서 창 루프를 돈다. `pystray`도 일부 OS(mac)에서는 메인 스레드를 요구한다. 그래서 4절은 창과 트레이를 **별개 프로세스**로 나눈다.
- **WebView2가 없을 때**: Windows 10 등에서 pywebview의 동작은 확인하지 못했다. 없으면 B'(`--app`)로 되돌린다.

### 3.3 서명과 보안 경고 `[인용, 2차 자료]`

브라우저로 받은 파일에는 Mark-of-the-Web이 붙고, 패키지 관리자가 받은 파일에는 안 붙는다는 것이 2차 자료의 설명이다. 다만 Windows 11의 Smart App Control은 평판이 없는 미서명 실행 파일을 MOTW와 무관하게 막을 수 있다. 이 PC에서 시험하지 않았다 `[미검증]`. uv가 만드는 `.exe` 시작 파일(entry point shim)의 서명 여부와 백신 반응도 확인하지 못했다 `[미검증]`.

### 3.4 출처
- uv 도구: https://docs.astral.sh/uv/guides/tools/ , Python 자동 설치: https://docs.astral.sh/uv/concepts/python-versions/
- npm 플랫폼 바이너리: https://www.github.com/evanw/esbuild/issues/789 , https://blog.sentry.io/publishing-binaries-on-npm/
- WebView2 배포: https://learn.microsoft.com/microsoft-edge/webview2/concepts/distribution
- Tauri CLI(`--no-bundle`): https://v2.tauri.app/reference/cli/
- pywebview(웹뷰 창): https://pywebview.flowrl.com/ , pystray(트레이): https://pystray.readthedocs.io/ . 2026-12-05 개정에서는 이 페이지들을 열어 확인하지 않았고 일반 지식으로 적었다. R1에서 문서와 실제 동작을 확인한다 `[미검증]`.
- Claude Code 설치와 갱신: https://code.claude.com/docs/en/setup
- Mark-of-the-Web, 평판: https://textslashplain.com/2016/04/04/downloads-and-the-mark-of-the-web/ , https://learn.microsoft.com/windows/apps/package-and-deploy/smartscreen-reputation

## 4. 선택한 구조

```
사용자 PC
  uv(설치 1회)  ──>  wask 패키지(Python, uv tool 환경)
                            │
   ┌──────────────┬─────────┴───────────┬──────────────────────┐
   wask(콘솔)      waskw(GUI 시작 파일)    (내부) 트레이 프로세스    (내부) 창 프로세스
   install·update  바탕화면·시작 메뉴      서비스 스레드 + 트레이   pywebview 창
   serve           바로가기가 가리킴       (로컬 HTTP 127.0.0.1)    (없으면 --app, 탭)
                            │                    ▲                      │
                            └─ 단일 인스턴스 ────┘ ◄── 창이 이 주소에 접속 ┘
        서비스: General.log tail, 슬롯 쓰기, claude -p 서브프로세스
```

- 서비스와 창은 **별개 프로세스**다. 게임 로그를 계속 읽어야 하므로 창을 닫아도 서비스는 살아 있어야 한다. 창은 서비스에 접속하는 클라이언트다.
- **트레이 프로세스(D7)** 가 서비스를 스레드로 품고 `pystray` 아이콘을 띄운다. 메뉴는 `열기`, 서비스 상태(읽기 전용 표시), `종료`로 최소화한다. 종료는 서비스를 정리하고 창 프로세스에 닫기를 알린다. 로그인 때 자동 시작은 선택 기능으로 두고 지금 정하지 않는다(7절 열린 질문).
- **`waskw`(GUI 시작 파일)** 는 단일 인스턴스를 확인하고, 트레이 프로세스가 없으면 띄운 뒤 창을 연다. 이미 있으면 새 서비스 없이 창만 연다(또는 기존 창을 앞으로 가져온다). 창은 pywebview가 되면 P, 아니면 B'(`--app`), 그것도 안 되면 A(탭) 순으로 연다.
- 창과 트레이를 한 프로세스에 넣지 않는 이유: pywebview와 `pystray`가 둘 다 메인 스레드를 요구할 수 있고(특히 mac), 창이 죽어도 서비스는 남아야 하기 때문이다 `[추정]`.
- 명령 이름(`wask`, `waskw`, `wask serve` 등)은 가칭이다. 콘솔 `wask`로 앱을 열면 콘솔 창이 보이므로 바로가기는 GUI 시작 파일을 가리킨다. 확정은 패키징 착수 때 한다.

## 5. 구현 전 할 일 (착수 순서, 모두 미구현)

규모 표기는 docs/22 6절과 같다: `S` 1~2일, `M` 3~5일, `L` 1~2주 `[추정]`.

| 단계 | 내용 | 규모 |
|---|---|---|
| R1 시험 | (a) **pywebview 창**: 이 PC(Python 3.13, WebView2)에서 `pythonnet` 포함 설치와 창 표시, 대시보드 로드, `EventSource`와 `window.open` 팝업, 브라우저 저장소 값 유지, 창 크기·위치 저장, 서비스 포트 충돌 처리. (a') **폴백**: `--app` 창이 Edge와 Chrome에서 뜨는지, 앱 전용 프로필(`--user-data-dir`) 격리. (b) 로컬 경로로 `uv tool install`한 뒤 `upgrade`와 고정 버전 재설치(롤백)가 되는지. (c) uv가 만든 **콘솔·GUI 시작 파일**이 Smart App Control·SmartScreen·백신에서 막히는지, `[project.gui-scripts]`가 콘솔 창 없는 시작 파일이 되는지. (d) **트레이**: `pystray` 아이콘 표시·메뉴·종료, 서비스 스레드와 창 프로세스의 수명 분리, 두 번 실행해도 인스턴스 하나. | S~M |
| R2 패키징 | 평면 구조(`tools/`, `dev/`, `docs/`, `wiki/`)를 설치 가능한 패키지로 바꾼다. `pyproject.toml`의 `packages = []`와 저장소 상대 경로(`data/ask/`, 대시보드 정적 파일, 위키, 애드온 소스)를 정리한다. 진입점은 콘솔 `wask`와 `[project.gui-scripts]`의 GUI 시작 파일 둘이다. GUI 의존(`pywebview`, `pystray`, `Pillow`)은 D8에 따라 **기본 의존성(Windows 조건)** 으로 `dependencies`에 둔다. 코드는 가져오기 실패 시 폴백(B', A)으로 동작한다. 하한 버전을 적고, 의존 추가 기준은 7절 아래에 둔다. 사용자 데이터는 `%LOCALAPPDATA%` 아래로 옮기고 5.5의 `Paths` 추상화를 쓴다. 개발 전용 애드온 `dev/WowAskDevTools`(로컬 디버그, `docs/14` 43.0)는 wheel·릴리스 자산·설치 단계 어디에도 넣지 않는다. 애드온 파일을 담을 때는 `dev/WowAsk` 를 이름으로 고르고 `dev/` 를 통째로 담지 않는다. | L |
| R3 데이터 팩 | `local.sqlite`는 사용자가 만들 수 없다(`gh`와 QuestieDB가 필요). 미리 빌드해 저장소 `datapack/`(`local.sqlite.xz` + `manifest.json`)에 커밋해 둔다(사용자 결정 2026-12-06, 생성 `build.py pack`, `docs/14` 44절). 사용자 PC 에는 wheel 의 데이터 폴더(`docs/36c` 4절)로 들어가고, 별도 내려받기(`wask update-data`)를 둘 때도 같은 파일에 `sha256`을 붙인다. **공개 전 선행 조건**: `docs/release-audit.md` 11항(Leatrix 추출 데이터: 사용자 결정 2026-12-05로 표기 후 포함, 허락 미확보, 남은 위험은 그 항목), 14항(QuestieDB 라이선스 혼재), 15항(wago 재배포 허락 미확인, 고지 문구는 정함)을 확인하고, GPL-3.0 배포 방침에 따라 고지·사본·생성기 소스를 동봉한다. 고지는 `licenses/`(목록 `THIRD_PARTY.txt`) 폴더를 데이터 팩에 그대로 넣는다. **압축**: 팩은 `local.sqlite`를 xz(파이썬 표준 `lzma`, 프리셋 6)로 압축한 것이고, 설치 쪽이 `sha256`을 확인하고 한 번 풀어 `%LOCALAPPDATA%`의 일반 SQLite 파일로 둔다. 실행 중에는 압축하지 않은 파일을 그대로 읽으므로 질의 속도에 영향이 없다. 압축 풀기는 설치와 갱신 때 한 번이다. 측정 [관찰, 2026-12-05, 이 PC의 `data/db/local.sqlite` 85.5MB]: xz 6 → 10.8MB(12.7%, 압축 16.1초, 풀기 0.57초; 2026-12-06 `build.py pack` 이 만든 팩은 10,907,072 B), gzip 9 → 18.2MB(21.3%, 압축 4.2초, 풀기 0.17초). 파이썬 3.13 표준 라이브러리에는 zstd가 없어서(3.14의 `compression.zstd`부터) xz를 고른다. DB 안에서 칼럼 단위로 압축하는 방식은 질의마다 풀어야 해서 채택하지 않는다. 해시는 압축 파일과 풀린 파일 둘 다 적는다. **수집·학습값**(사용자 결정 2026-12-05, `docs/14` 41.5절): 캐시 학습·게임 안 수집값(`ko_source LIKE 'client-wdb@%'`·`'addon-tooltip@%'` 행 이름, 같은 id 의 `names_ko`, `value_fills` 의 `policy_id='ko_fill_client_wdb'` 행, 표 `client_wdb_prev` 와 `meta.client_wdb_report`, 퀘스트 제목 사이드카 값)은 로컬 UI 에서 확인한 값의 수기 기록으로 보고 데이터 팩에 그대로 넣는다. 거르는 단계를 두지 않는다. 와스크는 패키징된 DB 에 대한 데이터 권리를 주장하지 않는다. | M~L |
| R4 설치 명령 | `install.ps1`을 `wask install`로 옮긴다. 게임 종료 확인, AddOns junction, 슬롯 생성은 지금과 같고 게임 폴더는 읽기만 하는 원칙을 유지한다. 패키지 폴더가 갱신 때 바뀌어도 junction이 끊기지 않는지가 쟁점이다 `[미검증]`. 끊기면 복사 방식으로 바꾼다. | M |
| R5 갱신과 롤백 | `wask update`(코드는 `uv tool upgrade`, 데이터는 R3), 시작 때 새 버전 확인, 실패 시 고정 버전으로 되돌리기. | M |
| R6 FE 창과 트레이 | (1) 창 프로세스: pywebview 창을 열고, 안 되면 `--app`, 그것도 안 되면 탭으로 내려간다(브라우저가 없을 때 안내). 창 크기·위치와 저장소 값 유지. (2) 트레이 프로세스: 서비스 스레드 + `pystray` 아이콘(`열기`, 상태, `종료`), 단일 인스턴스, 종료 때 서비스 정리와 창 닫기. (3) GUI 시작 파일: 인스턴스 확인 후 트레이를 띄우고 창을 연다. (4) `wask install`이 시작 메뉴·바탕화면 바로가기(`.lnk`)를 GUI 시작 파일로 만든다. | M |
| R7 문서 | README 설치 절 개정, 랜딩페이지(8절), `project-overview.html` 11절. | S |
| R8 PyPI 공개 | 7.2절의 공개 전 점검을 끝낸다. 배포 이름을 확정한다. TestPyPI에 올려 `uv tool install`(인덱스 지정)과 `upgrade`, 롤백을 시험한다. GitHub Actions 등에서 자동으로 올리는 구성(PyPI의 신뢰할 수 있는 게시)을 정한다. 첫 공개는 0.x 버전으로 한다. `wask update`의 새 버전 확인은 PyPI의 공개 버전 조회만 쓰고 사용자 정보를 보내지 않는다. | M |
| 병행 | docs/22 P3: 쓰기 API 보안 W1~W7을 릴리스 HTTP에 적용한다(구독 로그인 쓰기 API 전에 필수). | M |

**첫 설치 마찰**: 일반 플레이어는 uv도 `claude`도 없다. 설치 안내는 (1) uv 설치, (2) `claude` 설치와 로그인(구독 로그인은 docs/22 소관), (3) `uv tool install ...`과 `wask install`의 순서가 된다. uv 설치 방법(공식 설치 스크립트, winget)과 winget 패키지 이름은 R1에서 확인한다 `[미검증]`. 이 마찰이 일반 플레이어에게 큰지는 6절의 재검토 조건 ①로 판단한다.

## 6. 보류한 안과 재검토 조건

| 보류한 안 | 재검토 조건 |
|---|---|
| Rust 전환(단일 실행 파일, npm 플랫폼 패키지 배포) | 아래 중 둘 이상이 성립할 때. ① uv 설치 단계 자체나 Python 환경 문제로 일반 플레이어의 설치 실패가 실제로 반복된다. ② Python 서비스의 메모리·프로세스 수명 문제가 사용에 지장을 준다(어휘 33MB x 2 중복 등 `[인용 RR 1.1]`). ③ 기능이 안정돼 이식 기간 동안 Python 기능 동결이 가능하다. ④ Node 배포 경험이 생겼거나 npm 대신 다른 실행 파일 배포 수단을 고를 수 있다. ⑤ 서명 인증서가 생겼다. |
| Tauri v2 셸 | Rust 서비스가 생길 때 함께 재검토한다. 트레이와 단일 인스턴스는 pywebview+`pystray`(P, D7)로 이미 다루므로, 리스닝 포트 없는 구조와 단일 실행 파일 배포가 필요해지는 것이 계기다. FR의 시험 세트를 다시 돌린다. |
| npm 래퍼(Python 코드를 npm으로 배포) | 채택하지 않는다. Python이 어차피 필요해 이득이 없다. |
| 자체 업데이터 | 서명 인증서와 Rust 이행 이후. |

**되돌리기 쉬운 단계적 경로**: uv 배포(지금) → 필요하면 RR의 1단계(MCP 서버 4종만 Rust, 되돌림은 `--mcp-impl python`) → 서비스·대시보드 이식 → Tauri 셸과 npm 플랫폼 패키지. 각 단계는 계약 우선 순서(docs/22 5.3)를 따르므로 앞 단계에서 만든 패키징, 데이터 팩, `wask` 명령 이름은 뒤 단계에서도 유지된다 `[추정]`.

## 7. 위험과 열린 질문

| 위험 | 내용 | 완화 |
|---|---|---|
| uv 설치 마찰 | 일반 플레이어가 uv, `claude` 설치와 로그인을 거쳐야 한다. | 설치 안내를 3단계로 줄이고 R1에서 가장 짧은 경로를 확인한다. |
| 미서명 시작 파일 | uv의 `.exe` 시작 파일이 Smart App Control에서 막힐 수 있다 `[미검증]`. | R1(c)에서 시험하고 결과에 따라 안내문을 쓴다. 막히면 Rust 재검토 조건 ⑤의 비중이 커진다. |
| 데이터 팩 배포 권리 | Leatrix 는 허락 미확보 상태로 표기 후 포함하기로 했다(사용자 결정 2026-12-05). 권리자 이의, 공개 노출, PyPI·릴리스 사본 회수 불가의 위험이 남는다(`docs/release-audit.md` 11항). QuestieDB 혼재와 wago 권리도 해결된 것이 아니다(14·15항). | R3 선행 조건. 데이터 팩 없이는 첫 질문이 돌지 않으므로 일정의 병목이다. |
| 갱신 중 서비스 | 서비스가 떠 있는 동안 코드를 갱신하면 파일이 잠기거나 반쪽 상태가 된다. | `wask update`가 서비스를 먼저 멈추고 갱신한다(R5). |
| 슬롯 연결 | junction이 패키지 폴더를 가리키면 갱신 때 끊길 수 있다. | R4에서 확인하고 복사 방식으로 전환한다. |
| HTTP 보안 | 로컬 HTTP가 릴리스에 남는다. | docs/22 5.2의 W1~W7, 그리고 `127.0.0.1` 바인딩. |
| GUI 의존 | `pywebview`(`pythonnet` 휠 포함)와 `pystray`, `Pillow`가 설치되지 않거나 Python 3.13에서 안 돌 수 있다 `[미검증]`. | R1(a)에서 먼저 확인한다. 폴백은 `--app`(B'), 탭(A) 순이고 모두 같은 대시보드다. 휠 문제가 있으면 버전을 고정하거나 대체 라이브러리를 고른다. |
| PyPI 공개의 비가역성 | 올린 파일과 버전 번호는 다시 쓸 수 없고 문제가 있으면 숨김(yank)만 된다 `[인용, 일반 지식]`. 공개된 내용(위키, 데이터 파일, 고지)에 권리 문제가 있으면 되돌리기 어렵다. 일반 게이머가 설치하므로 계정 탈취나 악성 버전 게시의 피해가 크다 `[추정]`. | 7.2절 점검 후 공개, 계정 2단계 인증, 자동 게시는 신뢰할 수 있는 게시(토큰 저장 없음)로, 첫 공개는 TestPyPI 시험 뒤. |
| PyPI 파일 크기 | 85MB 데이터 파일을 패키지에 넣으면 PyPI의 파일 크기 제한(기본 100MB 안팎 `[인용, 일반 지식]`)에 걸리거나 아슬아슬하다. | 데이터 팩은 압축본(약 10.9MB)을 저장소 `datapack/` 에 커밋하고(R3) wheel 데이터 폴더로 넣는다. 원본 85MB 파일은 넣지 않는다. R2에서 wheel 크기를 잰다. |
| uv 설치 자체의 마찰 | PyPI로 명령은 짧아져도 uv 설치(PowerShell 한 줄이나 winget)와 `claude` 설치가 비개발자에게 남는 가장 큰 마찰이다 `[추정]`. | 랜딩페이지에 복사 가능한 한 줄과 화면 안내를 둔다. 설치 실패가 반복되면 6절의 재검토 조건 ①로 판단한다. |
| 의존 라이선스·재배포 | 기본 의존성이 늘면 GPL-3.0 배포 방침과 `release-audit.md`의 라이선스 점검 범위에 의존 라이브러리가 들어온다. 각 라이선스와 고지 의무를 확인하지 못했다 `[미검증]`. | 의존을 추가할 때 라이선스를 적고, 공개 전 점검(R3 선행 조건)에 의존 라이브러리를 포함한다. |
| WebView2·`--app` 의존 | WebView2가 없거나 브라우저 앱 모드가 막힌 환경이 있다 `[미검증]`. | 한 단계씩 낮춘다(P, B', A). |
| 창 안의 동작 차이 | 팝업, `EventSource`, 저장소 값 유지, 창 크기·위치 기억이 브라우저와 다를 수 있다 `[미검증]`. | R1(a)의 시험 항목이다. 안 되는 항목은 서비스 쪽 우회(팝업 대신 패널 등)보다 폴백을 먼저 고려한다. |
| 트레이와 수명 | 트레이 프로세스가 죽으면 서비스도 죽는다. 종료 메뉴와 창 프로세스의 정리 순서가 어긋나면 고아 프로세스가 남는다. 트레이 아이콘은 기본적으로 숨김 영역에 들어가 눈에 띄지 않는다 `[추정]`. | 단일 인스턴스와 정상 종료 경로를 R1(d)에서 시험한다. 첫 실행에 아이콘 고정을 안내하거나, 창이 열려 있을 때는 작업 표시줄 버튼이 보이게 한다. |
| 서비스 중단 안내 | 트레이 종료 후 게임에서 질문하면 답이 오지 않는다. | 애드온이 서비스 연결 상태를 이미 구분하는지 확인해 문구를 맞춘다 `[미검증]`. |

열린 질문: 배포 이름(PyPI 이름과 명령 이름을 같게 할지. `wask`, `wow-ask`, `wowask`, `wask-wow`는 2026-12-05에 PyPI에 등록돼 있지 않았다 `[관찰]`. 이름은 첫 업로드 때 점유되고 지금의 확인은 예약이 아니다). 갱신 확인 주기. 데이터 팩을 코드와 같은 릴리스에 둘지 따로 둘지. 트레이의 로그인 때 자동 시작(시작 프로그램 바로가기)을 제공할지와 기본값. 트레이 메뉴에 더 넣을 항목(데이터 갱신 확인, 로그 폴더 열기 등)은 필요가 생기면 추가한다.

### 7.1 의존 라이브러리를 추가하는 기준 (D8)
원칙은 "필요하면 쓴다"이지 "무엇이든 쓴다"가 아니다. 추가할 때 아래를 PR이나 문서에 한 줄씩 적는다 `[추정, 제안]`.
1. **이유**: 표준 라이브러리나 몇십 줄 코드로 안 되는 이유.
2. **Windows 설치**: Python 3.13용 휠이 있는지(없으면 컴파일러가 필요해 일반 플레이어에게 부적합).
3. **라이선스**: GPL-3.0 배포와 양립하는지, 고지 의무가 있는지.
4. **폴백**: 없어도 핵심 기능(질문과 답)은 도는지. 안 되면 필수 의존으로 표시한다.
5. **버전**: `pyproject.toml`에 하한을 쓰고, 재현이 필요하면 `uv.lock`을 쓴다.
6. **크기와 시작 시간**: 서비스 기동과 질의 경로에 import 비용이 얹히지 않는지(docs/20의 측정 기준).
기존 표준 라이브러리 모듈을 라이브러리로 갈아타는 일은 이 결정의 범위가 아니다. 이득이 측정되는 곳만 건별로 한다.

추가한 의존의 기록(항목별 내용은 한 곳에 둔다):
- `pywebview>=6.2.1; sys_platform == 'win32'`(앱 창, P4b, 사용자 승인 2026-12-07): 이유, Windows 휠(`proxy_tools` 만 sdist), 라이선스, 폴백(지연 import, `msedge --app`, 기본 브라우저), 하한, 크기는 docs/36c 10.1 에 6항으로 적었다. `requires-python` 은 `>=3.11` 이다(C5).
- `pystray>=0.19.5; sys_platform == 'win32'`(트레이, P4c, 사용자 승인 2026-12-07): 이유(`Shell_NotifyIconW` 와 메시지 루프를 직접 쓰지 않음), Windows wheel(`pystray` 순수 Python, `Pillow`·`six` 가 따라옴, 빌드 없음), 라이선스(LGPL-3.0, 이행은 docs/36d 3.1), 폴백(지연 import, 없으면 트레이 없이 창만), 하한, 크기는 docs/36c 10.2 에 6항으로 적었다. `Pillow` 는 `pystray` 의 의존으로만 받는다.

### 7.2 PyPI 공개 전 점검 (D9, R8)
공개는 되돌리기 어렵다. 아래가 모두 끝나기 전에는 올리지 않는다 `[추정, 제안]`.
1. `docs/release-audit.md`의 공개 전 점검 전부. 특히 11항(Leatrix 추출 데이터: 표기 후 포함 결정, 허락 미확보), 14항(QuestieDB 라이선스 혼재), 15항(데이터 팩 고지와 wago 권리).
2. 패키지에 들어가는 파일의 목록과 라이선스. wheel에 위키, 애드온 소스, 아이콘, 글꼴이 들어가면 각각의 출처와 고지를 확인한다(생성기 소스와 GPL-3.0 사본 동봉 포함). 대시보드 서버는 저장소 루트의 `css/`(와스크 CSS, MIT, 글꼴은 OFL)를 읽으므로(`dashboard_server.CSS_DIR`) wheel에 이 폴더를 패키지 데이터로 넣고 경로를 맞춘다(docs/35 5절).
3. 의존 라이브러리의 라이선스와 고지 의무(7.1절 3항).
4. 배포 이름 확정과 `pyproject.toml`의 메타데이터(이름, 버전, 설명, 라이선스, 프로젝트 주소, 지원 Python 범위, 분류).
5. 로컬 경로 설치, TestPyPI 설치, `upgrade`, 고정 버전 재설치(R1(b), R8) 통과.
6. 프라이버시: 패키지와 로그에 이 PC의 경로, 계정 ID, 캐릭터명이 들어가지 않았는지(프로젝트 규칙의 개인정보 제외).
7. 게시 계정 2단계 인증, 자동 게시는 토큰을 저장하지 않는 방식.

## 8. 랜딩페이지 설치 문구 수정안 `[미검증: 대상 페이지를 저장소에서 찾지 못함]`

대상 페이지가 정해지면 아래 흐름으로 쓴다. 명령어는 R2 이후 확정된 것으로 바꾼다.

1. 필요한 것: Windows, 와우 포에버 클라이언트, Claude 구독(Claude Code 설치).
2. 설치: uv를 설치하고 `uv tool install <이름>`을 실행한다(PyPI에서 받는다, D9). Python은 uv가 자동으로 받는다. 이름은 R8에서 확정한다.
3. 연결: 게임을 끈 상태에서 `wask install`(애드온 연결과 데이터 내려받기).
4. 실행: 바탕화면이나 시작 메뉴의 와스크 아이콘(`wask install`이 만든다). 창을 닫아도 트레이에 남고, 종료는 트레이 메뉴에서 한다. 갱신은 `wask update`.

피해야 할 문구: npm, npx 명령(Node 불필요), "Python 3.10 이상을 설치하세요", "clone 후 `build.py` 실행".

## 9. 결정 기록

- 2026-12-05 사용자: 설치 대상은 일반 플레이어까지 고려한다. Node 기술이 없으므로 배포는 uv로 진행하고 문서를 수정한다. Rust 전환(npm 배포)은 차후로 결정해 문서를 갱신한다. FE 형태는 "B --app"으로 기록한다. 이 결정에 맞춰 문서를 갱신하고 병합한다. 진행 중인 기능 수정이 끝난 뒤 이 문서를 사용한다.
- 2026-12-05 사용자(후속): Python과 uv 배포에서도 Tauri처럼 앱 방식으로 실행할 수 있는지 물었고, **pywebview 네이티브 창으로 문서를 갱신하고 트레이까지 계획에 포함**하라고 지시했다(D3 개정, D7). `--app`은 폴백으로 내렸다. Rust, Tauri, npm 보류(D4)와 uv 배포(D2)는 그대로다.
- 2026-12-05 사용자(후속 2): **"표준 라이브러리만 쓴다"는 가정을 더 이상 유지하지 않고 필요한 라이브러리를 확장해 쓴다**(D8). GUI 의존은 선택 설치가 아니라 기본 의존성이다. 영향: CONTRIBUTING, README, `pyproject.toml` 주석, docs/19(제약 목록), docs/20 3.3절. 과거 계약·평가 문서(docs/09, 11, 12, 17, results/memory)의 "표준 라이브러리만"은 당시 제약의 기록이라 고치지 않았다.
- 2026-12-05 사용자(후속 3): 앱은 **비개발자인 일반 게이머**도 쓸 수 있어야 하므로 **PyPI 공개 배포를 계획에 포함**하라고 지시했다(D9, R8). git URL 설치는 개발·시험용으로 내렸다.
- 2026-12-05 사용자(후속 4): 게임 안 설정의 `설치` 탭을 없애고(탭 7개 -> 6개) 서비스 연결 상태는 `기본` 탭으로, 설치·제거 방법은 랜딩페이지로 옮겼다. 이유: 설치 탭은 정보가 많고 설치 경로·DB 경로에 Windows 사용자 이름이 보인다. 설치 안내를 웹 한 곳에서 관리하면 파편화가 없다. 설치 단계의 원천은 애드온(`Core/Info.lua` 의 설치 단계)에서 `tools/site/install_steps.json` 으로 옮겼다. 영향: docs/11 42절, README, 랜딩페이지 설정 탭 표, CONTRIBUTING.
- 영향받은 문서(후속): docs/22(S12, 서두 개정 기록, P10 표기), docs/13(배포와 FE 항목), docs/index.md, `results/subscription/fe-research.md` 상태 안내.
- 영향받은 문서: docs/22(S4, S12, 5.2, 5.4, 5.5, P6, P8, P10 표기), docs/13(백로그 항목), docs/index.md, docs/results/subscription의 `fe-research.md`와 `rust-research.md`(상태 안내), `project-overview.html`(예정 기능 표). docs/11에는 배포·FE 형태를 다루는 절이 없어 변경하지 않았다.
