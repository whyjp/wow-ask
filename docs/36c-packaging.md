# 36c. 패키징·설치·갱신·앱 셸 설계 (36 부록)

## 문서 정보
- 상위 문서: [36-public-beta-plan](36-public-beta-plan.md) 4절. 작성 2026-12-05. 상태: **일부 확정(29/31), 열린 항목 2개와 열린 질문은 36 의 7.3**. 이 문서는 코드, `pyproject.toml`, 설치 스크립트를 바꾸지 않는다.
- 근거: 패키징 기술 조사 보고서(이하 PK. 시험 환경 Windows 11 Pro 10.0.26300, Python 3.13.17, uv 0.11.1, WebView2 런타임 158. uv 시험은 도구·캐시 폴더를 임시 위치로 돌려서 했고 전역 환경에 남긴 것이 없다), `docs/33-distribution-and-fe-shell.md`, `docs/35-css-package.md`, 코드 직접 확인.
- 표기: `[시험 PK]` 보고서가 이 PC 에서 실행, `[인용 PK]` 보고서의 웹 출처(접속 2026-12-05), `[관찰]` 이 문서 작성 중 코드·파일로 확인, `[추정]`, `[미검증]`, `[설계 판단]`.
- 확정 전제(사용자 결정 2026-12-05·2026-12-06, 36의 1.3절): 데이터는 압축 상태로 PyPI 에 올린다. 설치는 `uv tool install` 뿐이고 독립 `.exe` 는 만들지 않는다. 프런트는 pywebview 창(폴백 `--app`). 설치 때 바탕화면 바로가기를 권하며 묻는다. 트레이 아이콘과 메뉴를 둔다. Python 과 uv 를 유지한다. 데이터 애드온은 배포하지 않는다(결정 9). 코드와 데이터는 **단일 패키지 `wow-ask`**(명령 `wask`)로 내고, 패키지 구성은 단계적으로 바꾸고 단계마다 시험하며 가능한 범위에서 이번에 패키지화하고(전면 이전은 `[설계 판단]`), 설계는 Windows·macOS 를 모두 고려한다(결정 11, C2·C3·C4·C6).

## 1. 근거 사실

| 주제 | 사실 | 근거 |
|---|---|---|
| PyPI 한도 | 파일당 100MB, 프로젝트 총 10GB. 상향은 한도 안의 릴리스를 먼저 올린 뒤 신청한다. yank 는 용량을 줄이지 않고 삭제는 영구다 | `[인용 PK 1.1]` |
| 크기 | `local.sqlite` 85,958,656 B → xz(프리셋 6) 10,907,072 B(10.9MB). 풀기 0.57초. 코드와 데이터를 합친 단일 wheel 약 15MB: 코드 쪽 약 2.8MB(`css`·`dashboard`·`dev/WowAsk`·`tools/wowf_ask/*.py` 의 zip 크기 합), 데이터 쪽 약 11.8MB(`local.sqlite.xz` 10.9 + `wiki`·`data/ask/api` 의 zip 크기 합) | `[시험 PK 1.2]`, 풀기 시간은 `[관찰 docs/33 R3]`, wheel 크기는 아래 묶음별 크기를 필자가 합산한 `[추정]` 이다(새 모듈과 고지 파일은 빠져 있다) |
| 묶음별 zip 크기 | `css` 0.63MB, `dashboard` 0.10, `wiki` 0.05, `dev/WowAsk` 1.41, `dev/WowfAskData` 0.82, `tools/wowf_ask/*.py` 0.70, `data/ask/api` 0.89 | `[시험 PK 1.2]` |
| 갱신과 롤백 | `uv tool upgrade` 가 새 버전으로 올리고, 고정 버전 재설치(`uv tool install "<이름>==<버전>"`)로 되돌아간다. 보고서는 코드·데이터 두 패키지 구성으로 시험했다. 와스크는 단일 패키지(C3)라 두 패키지 사이의 의존 처리는 쓰지 않는다 | `[시험 PK 1.3]`(로컬 폴더 인덱스) |
| 패키지 안 파일 | `importlib.resources.files()` 는 site-packages 안의 일반 파일 경로를 준다. uv 는 캐시에서 하드링크로 설치하므로 패키지 폴더 안 파일을 고쳐 쓰면 캐시 사본도 바뀐다 | `[시험]`, 하드링크의 영향은 `[추정 PK 1.3]` |
| 압축 | `lzma` 는 3.13 표준 라이브러리에 있다. `compression.zstd` 는 3.13 에 없다 | `[시험 PK 1.4]` |
| 시작 파일 | `[project.scripts]` 는 콘솔 서브시스템 exe, `[project.gui-scripts]` 는 GUI 서브시스템 exe 가 된다. 둘 다 **서명이 없다**. `uv tool install` 은 PATH 를 바꾸지 않고 경고만 한다(`uv tool update-shell` 이 바꾼다) | `[시험 PK 2.1, 1.3]` |
| 실행 중 갱신 | 환경의 프로세스가 파일을 연 채 재설치하면 `os error 32` 로 실패하고 환경이 반쯤 지워진다. GUI 시작 파일이 실행 중이면 패키지는 올라가도 시작 파일 설치가 실패한다. 복구는 `uv tool install --force` 또는 `uv tool uninstall` 뒤 `install` | `[시험 PK 2.4]` |
| junction | site-packages 안 폴더를 가리키는 junction 은 재설치 뒤에도 유지되고 새 내용을 가리킨다. uninstall 하면 대상 없는 junction 이 남는다 | `[시험 PK 2.5]` |
| pywebview | 6.2.1(BSD-3). 의존까지 전부 wheel 로 설치된다(pythonnet 3.2.1 은 Python 3.11 이상). `EventSource` 정상. `localStorage` 는 같은 고정 포트에 `private_mode=False` 와 `storage_path` 를 줄 때 유지된다. `window.open` 은 `None` 을 돌려주고 기본 설정에서는 기본 브라우저로 열린다. 창 크기·위치 기억과 단일 인스턴스가 없다. WebView2 가 없으면 MSHTML 로 내려간다 | `[시험 PK 4.1]`, `[인용 PK 4.2]` |
| 창과 트레이 | `pystray.Icon.run_detached()` 뒤 메인 스레드에서 `webview.start()` 가 돈다(화면은 보지 못함). 공식 예제는 pystray 를 메인에 두고 창을 별도 프로세스로 띄운다 | `[시험 PK 4.1]`, `[인용 PK 4.2]` |
| pystray | 0.19.5(2023-09), LGPL-3.0, 의존 Pillow·six. Windows 11 은 새 트레이 아이콘을 기본으로 오버플로 영역에 둔다 | `[인용 PK 5]` |
| 바로가기 | Pillow 로 512 PNG 를 `.ico`(16~256, 7크기, 50,815 B)로 만들 수 있다. PowerShell `WScript.Shell` 로 만든 `.lnk` 는 다시 읽었을 때 값이 일치한다(임시 위치에서 시험). Pillow 는 SVG 를 읽지 못한다. **저장소에 `.ico` 가 없다** | `[시험 PK 6]`, `[관찰 PK 10.4]` |
| 버전 확인 | `GET https://pypi.org/pypi/<이름>/json` 의 `info.version`. 요청에는 프로젝트 이름만 들어가고 상대는 IP 와 사용자 에이전트를 본다 | `[인용 PK 7]`, 전송 범위는 `[추정]` |
| Smart App Control | uv 이슈 #22869(열림): SAC 가 uv 관리 Python 의 서명 없는 `python.exe` 를 막는다. 공식 설치판 Python 으로 우회했다는 보고가 있다. #7324(열림): 보안 제품이 gui-scripts 시작 파일을 격리 | `[인용 PK 2.3]`. 이 PC 에서 실제로 막히는지는 `[미검증]` |
| 이름 | `wask`, `wow-ask`, `wowask`, `wask-wow`, `wowf-ask`, `wask-app` 등 14개가 미등록(404). `wasp`, `wak`, `wow` 는 등록돼 있다. 2026-12-06 에 `https://pypi.org/pypi/<이름>/json` 을 다시 조회해 `wow-ask`, `wask`, `wow-ask-data` 가 모두 404(미등록)임을 확인했다. 404 는 예약이 아니다. 유사 이름 거부 기준은 문서가 없다 | `[시험 PK 8]`, 2026-12-06 조회는 `[관찰]`, 거부 기준과 게시 시점의 선점은 `[미검증]` |
| 게시 | Trusted Publishing 은 첫 게시 때 프로젝트를 만든다. yank 한 릴리스도 `==` 로 맞추면 설치된다. 삭제한 파일의 이름은 다시 쓸 수 없고 삭제된 프로젝트 이름은 남이 쓸 수 있다 | `[인용 PK 9]` |
| 현재 저장소 | `pyproject.toml` 은 `name="wow-ask"`, `version="0.0.1"`, `requires-python=">=3.11"`, `dependencies=["pywebview>=6.2.1; sys_platform == 'win32' or sys_platform == 'darwin'", "pystray>=0.19.5; sys_platform == 'win32' or sys_platform == 'darwin'"]`(2026-12-08 에 macOS 조건을 더했다, 6.1.1), `[project.gui-scripts] waskw`. 앱 창 코드(10절)와 트레이 코드(11.4: `tray.py`, `tray_app.py`, `service_control.py`, `proc_identity.py`)가 있다 | `[관찰]` |

## 2. 이름 (C2 확정)

사용자 답(2026-12-06): "단일 패키지로 합니다 - wow-ask / wask 를 사용 합니다 사용 불가능 할때 말해주세요".

| | 값 | 상태 | 비고 |
|---|---|---|---|
| PyPI 프로젝트 | `wow-ask`(코드와 데이터를 함께 담는 하나) | 확정 | 저장소 이름과 지금의 `pyproject.toml` 과 같다. 2026-12-06 조회에서 미등록 `[관찰]` |
| 콘솔 명령 | `wask` | 확정 | docs/33 4절의 가칭 그대로 |
| 창 명령(GUI 시작 파일) | `waskw` | 확정(Q8, 권고대로) | 바로가기와 트레이가 콘솔 창 없이 뜨려면 창 없는 시작 파일이 필요해 둔다. 이름 자체는 필자의 안이다 `[설계 판단]` |

- 사용자의 조건("사용 불가능 할때 말해주세요"): 2026-12-06 조회에서 `wow-ask`, `wask`, `wow-ask-data` 모두 404 다 `[관찰]`. 404 는 예약이 아니고, 유사 이름 거부 여부와 게시 시점까지의 선점은 `[미검증]` 이다. **게시 직전에 다시 조회하고, 쓸 수 없게 되면 사용자에게 알린다.**
- 이름은 첫 업로드 때 점유된다. 빈 패키지로 이름만 잡아 두는 것은 제거 사유다(PEP 541) `[인용 PK 8]`. 그래서 이름 확보는 P3 의 첫 실제 게시와 같은 시점이다.

## 3. 패키지 구조

### 3.1 단일 패키지 (C3 확정)

사용자 답(2026-12-06): "단일패키지로 합시다 심플이즈베스트". 코드와 데이터를 한 wheel(PyPI 프로젝트 `wow-ask` 하나)로 낸다.

| 항목 | 단일 패키지에서의 결과 |
|---|---|
| 한 번의 갱신으로 받는 양 | 코드만 고쳐도 약 15MB `[추정]` |
| PyPI 한도 | 파일당 100MB 안이다. 프로젝트 총량 10GB 는 릴리스 약 700회분이다 `[추정]`. 상향은 한도 안의 릴리스를 먼저 올린 뒤 신청한다 `[인용 PK 1.1]` |
| 버전 호환 | 코드와 데이터가 늘 같은 wheel 이라 둘 사이의 버전 불일치가 없다. 실행 때 검사는 풀기의 무결성과 스키마 번호 확인만 남긴다(4절) |
| 권리 문제가 생겼을 때 | 그 내용을 뺀 새 버전(코드 포함 전체)을 먼저 내고, 해당 내용을 담은 릴리스를 yank 한다(36d 4절, C24). 앱 릴리스 전체가 대상이다 |
| 롤백 | 한 덩어리로 되돌린다(`uv tool install "wow-ask==<버전>"`) |
| 운영 | 프로젝트 하나, 게시 설정 하나, 이름 하나 |

### 3.2 저장소에서 배포 패키지로

| 저장소 | 배포 위치 | 비고 |
|---|---|---|
| `tools/wowf_ask/*.py` 가운데 런타임 모듈 | wheel(코드) | 시험(`test_*.py`), 평가(`eval_*`, `eval_grounding/`, `bench/`), `testdata/`, 개발 도구(`report.py`, `gen_rpc_deny.py`), `install.ps1`·`uninstall.ps1` 은 넣지 않는다 |
| `tools/wowf_ask/dashboard/`(`dev_mock.py`, `check_layout_stability.py` 제외), `themes/` | wheel(코드) | |
| `css/` | wheel(코드) | 저장소에서는 루트에 그대로 둔다(docs/35: 대시보드와 랜딩이 함께 쓰는 한 폴더). 빌드 때 패키지 안으로 대응시킨다 |
| `dev/WowAsk/`(`tests/` 제외) | wheel(코드) | 애드온은 서비스와 프로토콜을 맞춰야 하므로 코드와 같이 간다 |
| `dev/WowAskDevTools/` | **넣지 않는다** | NPC 이름 수집은 개발 전용이다(결정 6). 서버 쪽 수집기는 개발 패키지 `wask_dev`(`tools/wowf_ask_dev/`)에 있고 wheel 에 넣지 않는다. 제품 `wask` 는 확장 지점(`wask/extensions.py`)만 갖고 개발 실행기(`python -m wask_dev serve`)가 수집기를 붙인다 `[관찰 test_wheel.test_no_dev_tools_package_in_the_wheel, test_wask_package.DevSeparationTest]` |
| `tools/wowf_ask_dev/` (`wask_dev`) | **넣지 않는다** | 개발 전용 수집기(NPC 이름 수집, 한국어 이름 워머)와 개발 실행기. `pyproject.toml` 의 어느 포함 목록에도 없다 `[관찰]` |
| 새 코드(진입점, 경로, 설치기, 갱신, 창, 트레이) | wheel(코드) | P2~P4 에서 만든다 |
| 로그인·실험 경로 모듈(`connect/`, `executors/`, Claude 실험 경로의 두 어댑터) | wheel(코드, 포함) | 사용자 결정(결정 10, C19)으로 Claude 실험 경로를 **배포물에 넣고 기본 켬**이다(C32 i). 이 빌드의 활성 기본은 `claude.cli` 이고 `claude.oauth` 는 어댑터가 없어 `adapter_missing` 으로 선택할 수 없다(36e 12절). 두 어댑터(공식 등록 경로·사례와 같은 방식)를 함께 싣는다. 식별자·헤더·접두·scope 같은 사칭 값은 소스·저장소에 두지 않는다(36b 13절). `connect/` 와 Claude 실험 경로 어댑터는 P5·P6 에서 만들어진다(`executors/` 는 P1 으로 있다). 그래서 그 전 단계(P3)의 wheel 과 골든은 그때까지 만들어진 만큼만 담는다. P6 은 P7 의 선행 조건이 아니라서, P7 시점에 P6 이 끝나지 않았으면 그때까지 만들어진 모듈만 배포물에 실린다 |
| `data/db/local.sqlite` | wheel 의 데이터 폴더에 `local.sqlite.xz` | 미리 빌드해 저장소 `datapack/`(`local.sqlite.xz` + `manifest.json`)에 커밋해 둔 것을 그대로 담는다(`build.py pack`, docs/14 44절). 사용자는 만들 수 없다(`gh` 와 원천이 필요, docs/33 R3) |
| `wiki/` | wheel(데이터) | DB 의 `forever_notes` 가 위키에서 만들어지므로 같은 커밋의 것을 함께 싣는다 `[설계 판단]` |
| `datapack/api/catalog.json`(게임 API 사전), `manifest.json`, `NOTICE.txt` | wheel 의 `data/api/` | `api_catalog.py` 가 Blizzard UI 문서에서 만든 파생물(함수·이벤트·표의 이름, 인자·반환 형식, 플래그)이다. 저장소에 추적하고(`build.py pack-api`) 그대로 싣는다(3.3.7). 원본 Lua 와 `deny_extra.json`(개발 도구 입력)은 싣지 않는다. 재배포 허락은 `[미검증]`(36d 1절) |
| `licenses/`(데이터 고지, 라이선스 사본) | wheel 의 `licenses/` 로 담는다 | 저장소 루트의 이 한 폴더가 원본이다(36d 1절) |
| 고지·라이선스 파일 | wheel | 36d |
| `dev/WowAskSlots/` | 배포하지 않는다 | 설치 때 사용자 데이터 폴더에 만든다 |
| `tools/wowf_db/`, `tools/brand/`, `tools/site/`, `build_site.py`, `publish_pages.py`, `scan_addons.py`, `docs/`, `site/` | wheel 에 넣지 않는다 | 데이터의 생성기 소스(`tools/wowf_db/`)는 sdist 에 넣는다(36d 3절) |

개발 도구를 wheel 에서 빼고 데이터 생성기를 sdist 에 넣는 것은 C22 로 확정됐다(2026-12-06). 단일 패키지(C3)라 그 sdist 는 `wow-ask` 의 sdist 하나다 `[설계 판단]`. wheel 의 파일 목록은 골든 파일로 고정하고 빌드 때 비교한다(목록에 없는 파일이 들어가면 실패).

### 3.3 구성 방식 (C4 확정: 단계적 패키지화)

사용자 답(2026-12-06): "단계적으로 변경-테스트 하며 최대한 이번에 리펙토링 합니다". 확정된 것은 단계적으로 바꾸고 시험하며 가능한 범위에서 이번에 패키지화한다는 방향이고, 아래의 단계 K0~K5 는 사용자가 승인했다(Q15 "승인하고 시작", 2026-12-06). 모든 런타임 모듈을 패키지 `wask` 아래로 옮겨 import 를 패키지 경로로 바꾸는 전면 이전과 단계 안의 세부는 `[설계 판단]` 이다. 규모는 XL 이고 시험 파일의 대량 수정이 따른다.

현재 상태 `[관찰]`: 런타임 모듈은 모두 `wask/` 안에 있고 `import wask.<이름> as <이름>` 으로 가져온다(3.3.3~3.3.5). 패키지 안 모듈은 최상위 모듈(시작 파일 포함)을 가져오지 않는다. `tools/wowf_ask` 바로 아래에 시험이 아닌 `.py` 10개(시작 파일 5개, 평가·개발 도구 5개)와 시험 파일(`test_*.py`) 121개가 있고, `tools/wowf_ask/wask/` 에 모듈 48개와 `__init__`·`__main__`·`cli`, 하위 패키지 `executors/` 가 있다. 시험 파일에서 `sys.path` 가 나오는 줄은 152곳이다. MCP 자식 5개는 `python -m wask.<모듈>` 로 실행된다(3.3.4).

**단계 구성(승인됨).** 사용자가 단계 K0~K5 를 승인했다(Q15). P3a 는 P2 병합 뒤에 시작한다(36의 6절 P3a). 단계 안의 세부는 `[설계 판단]` 이다.

| 단계 | 내용 | 그 단계의 안전망(통과해야 다음 단계) |
|---|---|---|
| K0 기준선 | 전체 시험, P1 의 안전망(`test_prompt_hashes.py`, `test_argv_golden.py`, `test_rawloop_golden.py`, `test_executor_boundary.py`·`test_executor_claude.py`·`test_executor_run.py`), 애드온 시험, 문서 시험의 결과를 기록한다. 이미 실패하는 시험(36의 9.3)을 따로 적는다 | 기록만 |
| K1 골격 | 패키지 폴더 `wask/` 와 진입점, P2 의 `Paths` 를 둔다. 기존 모듈은 옮기지 않는다 | 기존 시험 전부, 새 진입점의 `--version` |
| K2 잎 모듈 | 다른 우리 모듈을 import 하지 않는 모듈(상수, 파서, 유틸)부터 옮기고, 그 모듈을 쓰는 런타임·시험의 import 줄만 바꾼다. 의존 순서대로 몇 묶음으로 나눈다 | 기존 시험 전부(시험의 단언은 고치지 않고 import 줄과 경로 설정만 고친다), 해시 시험, argv 골든, 원시 루프 골든 동일 |
| K3 MCP 서버 5개 | 자식 실행을 스크립트 경로에서 패키지 모듈 실행(`python -m wask.<모듈>` 형태)으로 바꾼다. 명령은 `Paths.mcp_command(이름)` 한 곳에서 만든다 | 위와 같다. 단 argv 골든의 `--mcp-config` 부분은 **의도한 변경**이라 골든을 고치고 차이를 커밋에 기록한다(경로는 이미 자리 표시로 비교한다 `[관찰 test_argv_golden.py]`). MCP 서버를 실제로 띄워 `tools/list` 응답이 같은지 본다(결과 3.3.4) |
| K4 하네스·서비스·대시보드 | `claude_runner.py`(파사드), `executors/`, `service.py`, `dashboard_server.py` 와 나머지를 옮긴다(5묶음, 결과 3.3.5) | 위 안전망 전부, `--fake` 서비스와 대시보드 응답 |
| K5 명령줄 도구와 표기 정리 | `slots`, `report`, `iconstore` 는 `wask/` 에 있고 명령은 `python -m wask.<이름>` 이다(시작 파일은 없다, 3.3.7). 예외 목록이 없고 모듈 경로 표기는 `wask/` 아래로 적는다(결과 3.3.6). 시험 탐색 경로의 `sys.path` 줄은 개발 체크아웃이 `wask` 를 찾는 데 필요해서 둔다 | 전체 시험, 문서 시험, 설치 환경 방식의 모듈 이름 검사(우리 모듈이 우리 파일로 풀린다) |

- 접두 캐시 해시: 해시 대상은 문자열 상수와 도구 정의 JSON 이라 파일 이동과 독립이다. 상수의 내용이 한 글자라도 바뀌면 해시 시험이 잡는다.
- 답 캐시 epoch: 재료는 `service.EPOCH_FILES` 가 이름으로 가리키는 파일의 이름과 바이트다(`service.compute_cache_epoch`). 모듈을 옮기거나 import 줄을 바꾸면 이름이나 바이트가 달라져 epoch 가 바뀌고 캐시가 한 번 비워진다 `[관찰 20b1970]`. 옮긴 모듈은 `EPOCH_FILES` 나 `EPOCH_EXCLUDED` 의 이름도 함께 고쳐야 하고 `test_cache_route.py` 가 누락을 잡는다(36a 8절). 릴리스 메모(`docs/11` 45절)에 적는다.
- 위험: 단계마다 수십 개 파일을 건드리므로 진행 중인 다른 브랜치와 부딪힌다(36의 R23). 이동 커밋 묶음은 다른 기능 변경과 섞지 않고, 같은 파일을 고치는 P5 작업은 그 묶음이 병합된 위에서 한다 `[설계 판단]`. 시험 파일의 대량 수정이 단언을 바꾸는 실수를 숨길 수 있어, K2~K5 의 시험 변경은 import 줄과 경로 설정에 한정하고 그 밖의 줄이 바뀌면 검수에서 따로 본다 `[설계 판단]`.
- 저장소 구조: `tools/wowf_ask/` 를 패키지 폴더로 옮기는 위치(예: 저장소 루트의 `src/wask/`)는 K1 에서 정한다 `[설계 판단]`. 빌드 백엔드는 "저장소의 다른 폴더(`css/`, `dev/WowAsk/`, 데이터)를 패키지 안의 경로로 대응시키고 일부 파일을 빼는" 기능이 필요하다. setuptools 로 불편하면 hatchling(`force-include`, `exclude`)으로 바꾼다. 수용 기준은 wheel 파일 목록 골든이다 `[설계 판단]`.
- 규모: XL(3주 이상) `[추정]`.

#### 3.3.1 K0 기준선 `[관찰]`

기준: main `64d1af9`(P2 병합 직후). 서비스 시험의 로컬 DB 는 `data/db/local.sqlite` 사본(sha256 앞 8자 `673fdfbd`)과 `data/ask/api/` 사본을 gitignored `data/` 에 두어 썼다.

| 시험·검사 | 결과 |
|---|---|
| 서비스 `python -X utf8 -m unittest discover -s tools/wowf_ask -p "test_*.py"` | 2095건, 실패 1건(`test_npc_absent.HarnessSignal.test_repository_json_strings_have_no_signal`, 36 의 9.3 이 적은 기준 실패와 같다), 건너뜀 4, 예상 실패 1. 다른 시험 세 개와 같이 돌려 613초 |
| 애드온 mock `dev/WowAsk/tests/run_tests.py` | 3226/3226 |
| 개발 애드온 `dev/WowAskDevTools/tests/run_dev_tests.py` | 155/155 |
| `tools/wowf_db` | 335건 통과 |
| 문서 시험 `tools.test_site_sync tools.test_publish_pages tools.wowf_ask.test_addon_licenses` | 106건 통과(`tools.test_css_package` 를 더하면 124건) |
| `build_site.py --check`, `gen_addon_fonts.py --check`, `gen_addon_licenses.py --check`, `gen_build_info.py --check`, `gen_race_palettes.py --check`, `wowf_ask/gen_rpc_deny.py --check` | 모두 통과 |
| `tools/wowf_db/build.py pack --check` | 팩 해제와 `licenses/` 는 일치하고 "팩이 현재 local.sqlite 와 다름"으로 종료 코드 1. 이 PC 의 DB 가 팩 이후 바뀐 것이고 K 단계와 무관하다(메인 체크아웃의 DB 로 같은 결과) |

접두 캐시 해시 앵커(K 단계 내내 같아야 한다): `SYSTEM_PROMPT` sha256 앞 12자 `62daab772287`, `TOOLS` 29개와 `ba121ed2`(정렬 `debfaf1d`), `QUEST_HARNESS` 994자, `ZONE_QUEST_NOTICE` 220자, `deep_system_prompt(local_mcp=True, wiki_mcp=True, wowdb=True)` 10320자. `test_rpc` 는 부하에서 시간 초과로 흔들리는 기존 시험이다(단독 실행은 통과).

#### 3.3.2 K1 골격: 결정 `[설계 판단]`

| 항목 | 결정 | 근거 |
|---|---|---|
| 패키지 위치 | `tools/wowf_ask/wask/`(저장소 루트의 `src/wask/` 가 아니다) | 스크립트(`service.py` 등), 시험 121개(`sys.path` 가 나오는 줄 152곳), MCP 자식 5개, 설치 환경 시험(`test_installed_layout` 이 `tools/wowf_ask` 를 통째로 복사한다)이 모두 `tools/wowf_ask` 를 모듈 경로의 기준으로 쓴다. 그 폴더 안의 패키지는 경로 줄을 하나도 더하지 않고 `import wask.<이름>` 이 된다. 루트 `src/` 는 위 파일 대부분에 경로 줄을 더하고 실행기 경계 시험(`harness_modules`)의 범위를 바꾼다. 패키지 밖에 남는 것(시험, 평가, `bench/`, `testdata/`)이 위치로 wheel 밖이 되어 3.2 의 제외가 목록이 아니라 구조로 정해진다. K5 에서 `src/` 가 낫다고 판단하면 폴더 이동 한 번이다. 단점: 저장소 루트에서 `python -m wask` 는 코드 폴더가 모듈 경로에 없어 실패한다(`tools/wowf_ask` 에서 실행하거나 `PYTHONPATH=tools/wowf_ask`). 설치한 환경에서는 해당 없다 |
| 이름 | import·명령·패키지 폴더 `wask`, PyPI 프로젝트 `wow-ask`(2절) | |
| 빌드 백엔드 | hatchling | 3.2 가 요구하는 "저장소의 다른 폴더(`css/`, `dev/WowAsk/`, `wiki/`, `datapack/`)를 패키지 안 경로로 대응시키고 일부(`tests/`)를 빼는" 일이 `force-include`·`exclude` 선언이다. setuptools 는 패키지 밖 폴더를 담으려면 심볼릭 링크나 `build_py` 확장이 필요하다. 같은 일을 setuptools 로 해 보고 비교하지는 않았다 `[미검증]` |
| `pyproject.toml` 골격 | `[build-system] hatchling`, `[project] dynamic = ["version"]`, `[project.scripts] wask = "wask.cli:main"`, `[tool.hatch.build.targets.wheel] packages = ["tools/wowf_ask/wask"]`. 이름, 설명, `requires-python`(`>=3.11`), `dependencies`, 선택 의존성은 그대로 | css·애드온·데이터 폴더의 대응과 제외, 라이선스 표기, 의존 추가는 P3b 의 일이다 |
| 버전 | `wask/__init__.py` 의 `__version__` 한 곳. `pyproject.toml` 은 이 파일을 가리킨다 | 값을 두 곳에 두면 어긋난다 |
| 진입점 | `wask/cli.py` 의 `main`(지금은 `--version`), `python -m wask`(`wask/__main__.py`) | 하위 명령(`doctor`, `serve`, `install`)은 P3b 이후 |
| `wask_paths` | 이름을 바꾸지 않고 `wask/wask_paths.py` 로 옮긴다(`wask.wask_paths`). `Paths.code_dir` 는 `wask_paths.CODE_DIR`(= `tools/wowf_ask`, `wask` 의 부모. 패키지 밖에 남는 서비스 시작 파일·K5 모듈·`dashboard/` 정적 파일·도구가 있는 폴더)이다. 서비스가 `wask/` 로 옮겨져도 이 값은 같고, 답 캐시 epoch 의 재료 이름이 이 폴더 기준이다 | 호출 지점과 시험과 문서가 이 이름을 쓴다. 이름 변경은 K5 에서 본다 |
| import 형태 | 옮긴 모듈은 `import wask.<이름> as <이름>`(또는 `from wask.<이름> import …`) | 호출 지점(`<이름>.함수`)이 그대로이고, 답 캐시 epoch 시험의 import 스캐너가 `wask/<이름>.py` 로 푼다. 패키지 안 모듈은 절대 경로로만 가져오고 아직 옮기지 않은 최상위 모듈을 import 하지 않는다(`test_wask_package`) |
| 호환 층 | 만들지 않는다 | 전면 이전이 목표다(`test_wask_package.test_no_stale_compat_shims`) |

`[관찰]` 검증: `uv build --wheel` 을 임시 폴더에 만들어 파일 목록(`wask/` 4개 파일, 메타데이터, 진입점 `wask = wask.cli:main`)을 보고, 임시 가상 환경에 설치해 `wask --version`, `python -I -m wask --version` 이 `wask 0.0.1` 을 출력한다. 전역 환경에는 설치하지 않았고 업로드하지 않았다. 새 시험은 `test_wask_package`(버전, `python -m wask --version`, pyproject 대응, 의존 방향).

#### 3.3.3 K2 잎 모듈 `[관찰]` `[설계 판단]`

`tools/wowf_ask/*.py` 의 import 그래프를 AST 로 뽑았다(함수 안 import 와 `executors/` 하위 패키지 import 포함, K1 뒤 최상위에 있던 시험이 아닌 모듈 52개). 다른 우리 모듈을 import 하지 않는 잎에서 시작해 의존 순서대로 한 묶음씩 옮기고, 묶음 하나가 커밋 하나다. 묶음 안 모듈은 앞 묶음에서 옮긴 모듈과 표준 라이브러리만 import 한다(`test_wask_package` 가 패키지 안 모듈의 최상위 모듈 import 와 상대 import 를 막는다). 괄호의 두 수는 그 모듈을 import 하는 런타임·도구 파일 수와 시험 파일 수다(`tools/`, `dev/` 전체, 이동 전 기준, 모듈 자신 제외).

| 묶음 | 옮긴 모듈(런타임/시험 파일 수) |
|---|---|
| B1 문구·후처리·판정 | `prompts`(4/0), `persona`(3/2), `lines_clean`(4/2), `term_yeonque`(1/1), `attribution`(1/1), `qhistory`(4/2), `circuit`(1/1) |
| B2 계산·조회 | `stat_effects`(4/1), `rep_standing`(2/2), `routing_geo`(1/4), `leveling_route`(1/1), `xp_estimate`(1/1), `zone_xp`(1/2), `wowf_io`(1/1), `wiki`(5/3), `grounding`(8/7), `iconstore_blp`(1/1) |
| B3 글 정리 파이프라인 | `answer_clean`(3/0), `autolink`(3/10), `harness_events`(2/1), `categories`(4/18), `thread_policy`(1/1) |
| B4 데이터 사용 | `profiles`(6/8), `collect`(2/3), `localdb`(3/7) |
| B5 하네스 조립 | `entities`(2/0) |

옮기지 않은 것과 이유(K2 가 끝난 때 남은 최상위 모듈 26개. K3 가 `api_catalog` 와 MCP 자식 5개를 옮겨 20개가 됐고, K4 가 11개와 `executors/` 를 옮겨 시작 파일을 포함해 10개가 남았다. 남은 것은 3.3.5):

| 모듈 | 이유 | 갈 단계 |
|---|---|---|
| `slots`, `report`, `iconstore` | 명령줄 진입(`__main__`)이 있고 README·랜딩·설치 안내가 그 명령으로 안내한다 | `wask/` 에 있다. 명령 표기는 3.3.7 |
| `rpc_bridge`, `watchdog`, `harness_run`, `claude_runner`, `service`, `dashboard_server`, `memory`, `retention`, `wowdb`, `progress`, `prefetch`, `executors/` | 하네스·서비스·대시보드. 의존 그래프와 묶음은 3.3.5 | K4(옮김) |
| `eval_grounding`, `eval_place_knowledge`, `eval_quest_location`, `gen_rpc_deny`, `persona_cases`, `bench/`, `eval_grounding/` | 평가·개발 도구와 시험 자료. 패키지 밖에 남는다 | 남는다(3.3.6) |

K2 가 끝난 때 MCP 자식 5개는 스크립트 경로로 실행됐다. 옮긴 모듈이 `tools/wowf_ask/wask/` 에 있어서 자식 스크립트가 시작하면 스크립트 폴더(`sys.path[0]`)에서 `wask` 패키지를 찾았다. 그래서 자식이 import 하는 잎(`stat_effects`, `rep_standing`, `routing_geo`, `leveling_route`, `xp_estimate`, `zone_xp`, `wowf_io`, `wiki`, `profiles`)도 옮길 수 있어서 K3 로 미룬 모듈은 없다. 각 묶음 뒤에 5개 자식을 `Paths.mcp_command` 로 띄워 `initialize` 와 `tools/list` 를 보내 확인한다. 도구 수는 `wowlocal` 29, `wowwiki` 3, `wowfstate` 6, `wowgame` 4, `wowdb-proxy` 3 이고 정의 해시는 이동 전과 같다 `[관찰]`.

묶음에서 import 줄 말고 달라진 곳은 다음뿐이다.

- 이중 import 블록(`try: import X` / `except ImportError: from . import X`): 옮긴 모듈은 블록 밖의 일반 `import wask.X` 이고 상대 import 사본은 없다. 옮기지 않은 모듈(`executors` 등)의 블록은 그대로다. `entities` 의 `autolink` 가져오기는 같은 패키지에 항상 있으므로 stub 없이 일반 import 다.
- `prompts._local_has` 는 `local_mcp` 원문에서 도구 이름을 찾는다(K3 가 읽는 방식을 모듈 로더로 바꿨다, 3.3.4).
- `service.EPOCH_FILES`·`EPOCH_EXCLUDED`, `test_cache_route` 의 `REACHABLE_NOT_MATERIAL`·`CORE_MATERIAL`: 이름이 `wask/<이름>.py` 다.
- 시험의 단언·경로 다섯 곳: `test_cache_route` 의 import 스캐너 자체 시험 기대 문자열(`wask/zone_xp.py`), `test_term_yeonque_post` 의 `service.py` 원문 단언(`import wask.term_yeonque as term_yeonque`), `test_query_id`·`test_dup_evidence` 가 모듈 원문을 읽는 경로(`wask/…`), `test_path_sources` 의 허용 목록 이름. 그 밖의 시험 파일은 import 줄만 다르다.

결과(묶음마다 별도 워크트리에서 전체를 돌린다):

| 항목 | 값 |
|---|---|
| 서비스 시험 | 2104건(K0 의 2095건 + `test_wask_package` 9건). 실패는 기준 실패 1건뿐이고 건너뜀 4, 예상 실패 1이 K0 과 같다 |
| 애드온 mock / dev / `tools/wowf_db` / 문서 시험 3종 | 3226 / 155 / 335 / 106 통과 |
| `build_site.py --check`, `gen_*.py --check` | 통과 |
| 접두 캐시 해시 앵커(3.3.1) | 모든 묶음에서 같다 |
| `CACHE_SCHEMA` | 2 그대로 |
| `EPOCH_SERVICE_NAMES` 본문 해시 | 모든 묶음에서 같다(함수 본문 안에 옮긴 모듈의 import 줄이 없다) |

답 캐시 epoch 는 `EPOCH_FILES` 의 이름과 바이트가 묶음마다 달라지고, 이 변경을 처음 실행하면 기존 답 캐시가 한 번 비워진다(docs/11 45절 릴리스 메모).

문서의 `tools/wowf_ask/<이름>.py` 표기는 옮긴 모듈에서 `tools/wowf_ask/wask/<이름>.py` 로 읽는다(목록은 `tools/wowf_ask/README.md`). 일괄 갱신은 K5 에서 한다(`docs/14`, `docs/18` 은 다른 브랜치가 고치는 중이다).

#### 3.3.4 K3 MCP 서버 5개 `[관찰]` `[설계 판단]`

**범위.** `local_mcp`, `wiki_mcp`, `state_mcp`, `game_mcp`, `wowdb_proxy_mcp` 를 `wask/` 로 옮기고 자식 실행을 `python -m wask.<이름>` 으로 바꾼다. 5개 가운데 `game_mcp` 만 최상위 `api_catalog` 를 import 했다(K2 에서 명령줄 진입 때문에 미룬 모듈). 패키지 안 모듈은 최상위 모듈을 import 할 수 없고 wheel 에도 최상위 `api_catalog` 가 없으므로 `api_catalog` 와 그것이 같은 폴더에서 읽는 `api_deny_ident.json` 을 먼저 옮겼다(커밋 하나). 5개 가운데 `executors/` 를 참조하는 것은 없다. `wowdb_proxy_mcp` 가 같은 폴더에서 읽는 `wowdb_tools.json` 도 옮겼다(패키지 자료로 wheel 에 실린다). `api_catalog` 의 명령줄 안내는 `tools/wowf_ask` 폴더에서 `python -X utf8 -m wask.api_catalog build` 로 바뀌었다(NOTICE.md, `docs/privacy.md`, `docs/release-audit.md`, 랜딩 원천 `tools/site/i18n/*.json` 과 산출물 `site/` 의 해당 문장. 나머지 문서의 경로 표기는 K5).

**실행 방식.** `wask_paths.mcp_command(이름, *인자)`(`Paths.mcp_command` 가 부른다) 한 곳이 `{"command": 인터프리터, "args": ["-m", "wask.<이름>", *인자]}` 를 만든다. 코드 폴더(`wask_paths.CODE_DIR`)가 이 인터프리터의 site-packages(`purelib`, `platlib`, 사용자 site)가 아니면 `"env": {"PYTHONPATH": <코드 폴더>}` 를 더한다. 개발 체크아웃이 이 경우이고, wheel 설치 환경은 env 가 없다. 자식 5개는 `sys.path` 에 `HERE` 를 삽입하지 않는다. `mcp_source` 가 소스를 읽지 못하면(바이트코드만 있는 설치 등) 예외 없이 `""` 를 돌려주어 선택 도구가 프롬프트에서 빠진다. 현재 구성의 hatchling wheel 은 `.py` 원문을 싣기 때문에 해당 없다 `[관찰]`.

| 결정 `[설계 판단]` | 이유 |
|---|---|
| 모듈 실행(`-m`) + 설정의 `env` | 자식의 작업 폴더는 클로드의 빈 작업 폴더라 `wask` 를 찾을 곳이 없다. 설정의 `env` 로 모듈 경로를 주면 부모 프로세스 환경의 상속에 기대지 않는다. 스크립트 경로 실행(`<폴더>/wask/<이름>.py`)은 스크립트 폴더(`wask/`)가 `sys.path[0]` 가 돼 패키지 안 모듈 이름이 최상위로 보이므로 쓰지 않는다 |
| 실행기에 `McpServer.env` 필드(기본 비어 있음) | `--mcp-config` JSON 은 `wask/executors/claude_cli.mcp_config_json` 이 `McpServer` 에서 만든다. env 가 비면 JSON 은 이전과 같고 있을 때만 `"env"` 를 낸다. 실행기 패키지를 건드리는 유일한 K3 변경이다 |
| 서버 파일 확인은 `mcp_available`(모듈 찾기), 서버 소스 원문은 `mcp_source`(모듈 로더의 `get_source`) | 코드 폴더의 `<이름>.py` 파일에 기대지 않는다. 같은 문자열 포함 검사(`prompts._local_has` 의 `"<도구>"`, 서비스의 `--faction` 등 인자 지원 확인)를 그대로 하되 원문을 모듈로 읽으므로 wheel 배치에서 값이 같다. `local_mcp` 를 import 해 `TOOLS` 를 보는 방식은 6.7천 줄 모듈을 프롬프트 import 때 실행하게 되고 판정 의미(원문 문자열)가 달라져 택하지 않았다 |
| `mcp_script` 폐지 | 호출하는 쪽은 `mcp_command`·`mcp_available`·`mcp_source` 만 쓴다 |
| `claude_runner.WOWDB_PROXY_SCRIPT` 이름 유지 | 파사드 골든(`runner_facade.json`)이 이름을 고정한다. 값은 프록시 모듈 파일 경로이고 쓰이지 않는다 |

**결과.** 이동 전(main 의 K2 상태)과 이동 후에 5개 서버를 `Paths.mcp_command` 로 띄워 `initialize` 와 `tools/list` 를 보낸 결과가 같다.

| 서버 | 도구 수 | 정의 해시(sha256 12자) | 이동 전 | 이동 후 |
|---|---|---|---|---|
| `wowlocal` | 29 | `debfaf1d562d` | 같음 | 같음 |
| `wowwiki` | 3 | `bffae6763ca8` | 같음 | 같음 |
| `wowfstate` | 6 | `ddfd1ac29da1` | 같음 | 같음 |
| `wowgame` | 4 | `46f4b133f8ef` | 같음 | 같음 |
| `wowdb-proxy` | 3 | `4d8c61012818` | 같음 | 같음 |

- 실제 클로드 CLI(2.1.337)에 `--mcp-config` 로 `wowdb` 프록시와 `wowwiki` 를 주고 빈 작업 폴더에서 한 번 띄워 두 서버가 `connected` 로 시작하고 도구가 보이는 것을 확인했다 `[관찰]`(모델 호출 1회, 약 0.001달러). 서비스·게임은 쓰지 않았다.
- 골든 변경(의도한 변경): `argv_golden.json` 과 `rawloop_golden.json` 은 `--mcp-config` 값의 `wowdb` 프록시 항목만 바뀐다. `"args": ["<TOOLS>\\wowdb_proxy_mcp.py", "--url", …]` 가 `"args": ["-m", "wask.wowdb_proxy_mcp", "--url", …], "env": {"PYTHONPATH": "<TOOLS>"}` 가 되어 인수 길이가 33자 늘어난다. 바뀐 인자는 argv 골든 82개(80개는 `--mcp-config` 값, 2개는 `mcp_config` 단독 사례)와 원시 루프 골든 14개이고 다른 인자는 같다.
- 설치 환경 시험 `test_installed_layout.ModuleRunTest`: `wask/` 패키지 폴더만 복사한 폴더(`site`)를 모듈 경로로 하고(부모 `PYTHONPATH` 는 없다) 빈 작업 폴더에서 5개 자식을 `mcp_command` 가 만든 명령으로 띄운다. 프로브의 `CODE_DIR`(`site`)가 이 인터프리터의 purelib·platlib·사용자 site 가 아니라서 `mcp_command` 는 5개 설정 모두에 `"env": {"PYTHONPATH": <site>}` 를 붙이고, 자식은 env 가 있는 상태로 뜬다. 이 시험이 보증하는 것: 코드 폴더에 `wask/` 외 파일이 없어도(`local_mcp.py` 등 스크립트와 `tools/wowf_ask` 의 다른 파일 없이) 자식 5개의 도구 수·정의 해시와 `prompts` 의 선택 도구(`LOCAL_TOOLS` 28개, `local_place` 포함, `NET_LOCAL_TOOLS` 1개)가 개발 배치와 같다(K2 의 이월 항목이던 조용한 누락이 없다). env 없는 분기(wheel 설치 환경에서 자식이 인터프리터 자신의 site 에서 `wask` 를 찾는 것)는 `test_wheel.WheelInstallTest` 가 가상환경에 설치한 wheel 로 확인한다(3.3.7) `[관찰]`.
- `test_wask_paths` 에 모듈 존재 확인, 소스 읽기, site-packages 판정(env 없음)을 더했다.

답 캐시 epoch 는 `EPOCH_FILES` 의 이름과 바이트가 바뀌어 달라지고(재료 이름은 `wask/<이름>.py`, `wask/wowdb_tools.json`, `wask/executors/*.py` 처럼 코드 폴더 기준 경로다), 처음 실행하면 답 캐시가 한 번 비워진다. `CACHE_SCHEMA`(2)와 `EPOCH_SERVICE_NAMES` 본문 해시는 같다.

K4 가 이어받은 항목(처리는 3.3.5).

- `McpServer.env` 는 `wask/executors/base.py` 의 필드다. `mcp_config_json` 의 env 출력과 `test_executor_claude.py` 의 설정 검사가 같이 옮겨졌다(3.3.5).
- `mcp_env()` 는 `wask_paths.CODE_DIR` 가 site-packages 인지로 정한다. K4 는 서비스를 옮겨도 `CODE_DIR`(`wask` 의 부모)의 뜻을 바꾸지 않아 이 판정과 `PYTHONPATH` 값이 그대로다(3.3.2 `wask_paths` 행).
- `wask/prefetch.py` 는 자식 설정의 `args` 를 이름으로 찾아 읽고(`_args_of`) 앞의 두 칸(`-m`, 모듈)과 무관하다. `service.local_mcp_for` 는 `env` 를 그대로 복사한다.
- `rpc_bridge` 는 `api_catalog` 가 `wask/` 에 있어 잎이 됐다. `gen_rpc_deny`(K5)는 `wask/api_deny_ident.json` 을 쓴다.
- 평가·개발 도구(`bench/`, `eval_*`)는 자식 설정을 `wask_paths.mcp_command` 로 만든다. `bench_spawn` 은 자식 환경에 `mcp_env()` 를 더한다.
- `McpServer.env` 지원은 `Capabilities` 로 알리지 않기로 했다(보류, 3.3.5).
- `test_cache_route` 는 `.py` 외 데이터 파일(`wask/wowdb_tools.json` 등)의 `EPOCH_FILES` 등록도 감시한다(3.3.6).
- 자식은 `python -m` 이라 작업 폴더가 모듈 경로 맨 앞에 든다. 클로드가 주는 작업 폴더는 빈 폴더라 영향이 없지만, 다른 곳에서 자식을 띄울 때는 작업 폴더에 `wask` 이름의 폴더가 없게 한다.

#### 3.3.5 K4 하네스·서비스·대시보드 `[관찰]` `[설계 판단]`

**의존 그래프(AST, K3 가 끝난 때).** `tools/wowf_ask` 바로 아래 시험이 아닌 모듈과 `executors/` 가 서로 가져오는 관계다(`*` 는 함수 안 import). 패키지 `wask/` 안 모듈은 최상위 모듈을 가져오지 않는다(`test_wask_package`).

| 모듈 | 가져오는 최상위 모듈 |
|---|---|
| `executors.base`, `prefetch`, `rpc_bridge`, `slots`, `report`, `iconstore`, `extensions` | 없음(잎) |
| `executors.claude_cli` | `executors.base` |
| `harness_run`, `watchdog` | `executors.base`, `executors.claude_cli*` |
| `claude_runner` | `executors`, `harness_run`, `watchdog`, `prefetch`(모두 함수 안) |
| `memory`, `progress`, `wowdb` | `claude_runner`(`wowdb` 는 맨 위, 나머지는 함수 안) |
| `retention` | `memory` |
| `dashboard_server` | `memory`, `claude_runner*`, `iconstore*`, `report*` |
| `service` | `claude_runner`, `slots`, `rpc_bridge`, `memory`, `retention`, `extensions`, `executors.claude_cli`, `progress*`, `report*`, `wowdb*`, `dashboard_server*` |

안쪽(잎)에서 바깥 순서로 5묶음으로 옮겼다. 묶음마다 서비스 시험 전체, 애드온 mock·dev, `wowf_db`, 문서, css 시험, `--check` 도구들, 앵커(프롬프트 해시, `EPOCH_SERVICE_NAMES` 본문 해시)를 샤딩으로 돌렸다. 시험 파일은 import 줄과 경로 설정만 바꿨고, 그 밖의 변경은 아래 `[설계 판단]` 과 커밋 메시지에 적었다.

| 묶음 | 옮긴 모듈 | 파일 수(런타임 .py/시험) |
|---|---|---|
| K4-a 1 | `executors/`(→ `wask/executors/`), `harness_run`, `watchdog`, `prefetch` | 10/20 |
| K4-a 2 | `claude_runner` | 17/49 |
| K4-b 1 | `memory`, `retention`, `wowdb`, `progress`, `rpc_bridge` | 12/15 |
| K4-b 2 | `dashboard_server` | 3/9 |
| K4-b 3 | `service`(시작 명령은 3.3.7) | 9/39 |

`prefetch` 는 `claude_runner` 가 함수 안에서 가져오는 잎이라 K4-a 에 함께 옮겼다. 정적 파일 폴더 `dashboard/` 는 옮기지 않는다. 경로 계층의 `dashboard_dir`(코드 폴더 아래)이 가리키고 서비스가 `start(static_dir=…)` 로 넘기기 때문이고, wheel 에 싣는 대응은 P3b 의 구성 몫이다(3.2).

패키지 밖에 남는 것(`tools/wowf_ask` 의 코드 폴더):

| 파일 | 이유 | 갈 단계 |
|---|---|---|
| (시작 파일) | 없다. 서비스는 `wask serve`(설치 환경), `python -X utf8 -m wask serve`·`python -X utf8 -m wask.service`(개발 체크아웃)로 시작한다 | 3.3.7 |
| `slots`, `report`, `iconstore` | 3.3.3 의 이유(명령줄 진입 안내). `wask/` 에 있고 `python -m wask.<이름>` 으로 실행한다 | 3.3.6, 3.3.7 |
| `eval_grounding`, `eval_place_knowledge`, `eval_quest_location`, `gen_rpc_deny`, `persona_cases`, `bench/`, `eval_grounding/`, `dashboard/` | 평가·개발 도구, 시험 자료, 정적 파일 | 도구는 패키지 밖에 있다(3.3.6). 정적 파일은 wheel 의 `wask/resources/dashboard/`(3.3.7) |

| 결정 `[설계 판단]` | 이유 |
|---|---|
| 서비스 시작 파일을 두지 않는다. 서비스 모듈은 `wask.service` 하나이고 `wask serve`(설치 환경), `python -X utf8 -m wask serve`·`python -X utf8 -m wask.service`(개발 체크아웃, 코드 폴더에서)로 시작한다 | 호환 층 금지에 예외가 없다. 최상위 이름 `service` 로 가져오는 곳이 없고(`test_wask_package.EntryCommandTest`), `python -m wask.service` 로 뜬 `__main__` 과 가져온 `wask.service` 가 둘이 되지 않는다(`test_no_module_in_the_package_imports_service`, 예외는 명령 진입 `cli.py`). 시작 명령 표기와 시험은 3.3.7 |
| 패키지 안 모듈은 최상위 모듈(시작 파일 포함)을 가져오지 않는다 | `slots`, `report`, `iconstore` 가 `wask/` 에 있어 예외 목록이 없다. 안쪽이 바깥을 가져오는 방향이 없음을 `test_wask_package` 가 고정한다(3.3.6) |
| 답 캐시 epoch 의 재료 기준 폴더는 코드 폴더(`wask_paths.CODE_DIR`)이고 `EPOCH_SERVICE_NAMES` 원문은 `<코드 폴더>/wask/service.py` 에서 읽는다 | 재료 이름이 모두 `wask/<이름>` 이라 기준은 `wask` 의 부모이고, 서비스 모듈이 `wask/` 안에 있어 원문 경로가 `wask/service.py` 다. 재료의 이름과 바이트가 바뀌는 묶음에서 epoch 가 바뀌고, 함수 본문 해시는 파일 경로를 넣지 않아 경로와 무관하다 |
| 실행기 경계 시험(`test_executor_boundary`)은 새 위치에서 같은 규칙을 쓴다 | `wask/executors/` 가 `wask.executors` 밖의 우리 모듈(`wask.<이름>`)과 패키지 밖 최상위 모듈을 가져오지 않고, 실행기만 가져와도 그것들이 로드되지 않는다. 옮기면서 `wask.executors.*` 는 허용하도록 가져온 이름을 이름 단위로 세분화했고, 상대 import 는 수준 1 이상을 모두 금지로 강화했다. 한계 `[관찰]`: 이 시험은 정적 AST 라 `importlib.import_module` 같은 동적 import 는 잡지 못한다(실행 시점의 `sys.modules` 검사가 일부를 보완한다) |
| `McpServer.env` 지원은 `Capabilities` 필드로 알리지 않는다(보류) | 비교. 안 A: `Capabilities.mcp_env` 를 더한다. 하네스가 분기할 코드가 없고(36a 6절은 하네스가 실제로 분기하는 것만 둔다) 쓰는 곳이 없는 필드가 된다. 안 B(채택): 계약으로만 둔다. `McpServer.env` 는 stdio 서버가 받을 환경이고, 어댑터는 stdio 서버를 띄울 때 이를 줘야 한다(Claude 어댑터는 설정 JSON 의 `"env"`). 두 번째 어댑터(P5)가 `env` 를 전달하지 못하면 그때 필드와 하네스 분기를 함께 더한다. 동작 변화 0 이다(36a 6절 참고) |
| 패키지 안 `try/except ImportError` 상대 import 대체 경로를 한 줄 절대 import 로 합친다(`claude_cli`, `harness_run`, `watchdog`, `claude_runner`) | 패키지 안 상대 import 금지(`test_wask_package`). 대체 경로는 최상위 모듈 시절의 것이고 동작이 같다 |

명령 진입(모듈 실행은 코드 폴더 `tools/wowf_ask` 에서, 또는 `PYTHONPATH` 에 그 폴더를 두고 한다):

| 할 일 | 명령 |
|---|---|
| 서비스 시작 | 설치 환경 `wask serve …`. 개발 체크아웃 `python -X utf8 -m wask serve …` 또는 `python -X utf8 -m wask.service …` |
| 러너 직접 호출 | `python -X utf8 -m wask.claude_runner --intent … --show-cmd`(`wask.report` 의 재현 문구) |
| wowdb 한 건 조회 | `python -X utf8 -m wask.wowdb s "Frostbolt" --level 20` |

**결과.** 서비스 시험 2107 → 2111(`test_wask_package` 의 시험 4개 추가. 지금 그 자리의 시험은 3.3.7 의 `EntryCommandTest` 다). 애드온 mock 3226, dev 155, `wowf_db` 351, 문서 106, css 18 은 그대로 통과한다. 기준 실패 1건(`test_npc_absent…test_repository_json_strings_have_no_signal`)은 K3 이전부터 같고, 병렬 샤드에서는 `test_wowdb_proxy.test_failures_become_iserror`(시간 제한 단언)가 부하에 따라 실패할 수 있고 단독 실행은 통과한다 `[미검증: 원인]`. 앵커와 해시는 모든 묶음에서 같다: `SYSTEM_PROMPT 62daab772287`, `TOOLS 29 296982fd 33037393`, `QH 994`, `ZQN 220`, `deep 10320`, `EPOCH_SERVICE_NAMES` 본문 해시 `2ecca5dae80e2413`, `CACHE_SCHEMA 2`. 본문 해시 산출: `tools/wowf_ask` 폴더에서 `python -B -X utf8 -c "import hashlib, pathlib, wask.service as sv; p = sv.service_name_sources(pathlib.Path('wask/service.py').read_text(encoding='utf-8')); h = hashlib.sha256(); [h.update(n.encode() + b'\0' + (p[n] or '-').encode() + b'\0') for n in sorted(p)]; print(h.hexdigest()[:16])"` (이름별 소스 구간을 이름 순으로 `이름 NUL 본문 NUL` 로 이어 sha256, 앞 16자. 없는 이름은 `-`). K3 가 끝난 `service.py` 에서도 같은 식이 같은 값을 낸다. argv 골든, 원시 루프 골든, 파사드 골든, 프롬프트 해시 골든은 갱신하지 않았다(고칠 변경이 없다).

답 캐시 epoch 는 `EPOCH_FILES` 의 이름과 바이트가 바뀌는 묶음(K4-a 1·2, K4-b 1)에서 바뀌고, 재료가 아닌 모듈만 옮긴 묶음(K4-b 2 대시보드, K4-b 3 서비스. 본문 해시가 같다)에서는 바뀌지 않는다. 이 변경을 처음 실행하면 답 캐시가 한 번 비워진다(docs/11 45절). `epoch(no db)` 값(위키 수정 시각 포함)은 묶음 순서대로 `389e0af00865`, `19b4a51b3385`, `42486ba21b2b`, `42486ba21b2b`, `42486ba21b2b` 이다.

K5 가 넘겨받은 항목의 처리는 3.3.6 이다.

#### 3.3.6 K5 명령줄 도구와 표기 정리 `[관찰]` `[설계 판단]`

**범위.** `slots`, `report`, `iconstore` 는 `wask/` 에 있고, 패키지 안 모듈에는 최상위 모듈을 가져오는 예외가 없으며, 문서·랜딩·주석의 모듈 경로는 `wask/` 아래로 적는다. 이동은 순수하다. 모듈 내용이 바뀐 곳은 import 경로, `report`·`iconstore` 의 `HERE`/`sys.path` 블록 제거, `wask/service.py` 의 제외 목록 키뿐이다.

| 묶음 | 내용 |
|---|---|
| K5-a | 4개 이동, 경계 시험 정리, `test_cache_route` 데이터 파일 감시 |
| K5-b | 모듈 경로 표기 정리, 랜딩 재생성, 애드온 주석과 `BuildInfo`, 이 절과 릴리스 메모 |

**시작 명령 표기.** 시작 파일 없이 설치 환경은 `wask <하위 명령>`, 개발 체크아웃은 `tools/wowf_ask` 폴더에서 `python -X utf8 -m wask …`·`python -X utf8 -m wask.<이름>` 으로 안내한다. 표기, 시험, 재시작 절차는 3.3.7 의 "시작 파일 제거"다.

| 결정 `[설계 판단]` | 이유 |
|---|---|
| 시작 파일이 없다. 명령줄 진입이 있는 패키지 모듈은 `service`, `slots`, `report`, `iconstore` 다 | `test_wask_package.EntryCommandTest` 가 시험이 아닌 최상위 파일이 평가·개발 도구 5개뿐임, 최상위 이름으로 가져오는 곳이 없음, `wask serve --help` 와 `python -m wask.service --help` 의 인자 목록이 같음, 네 모듈의 `python -m wask.<이름> --help` 가 뜸을 고정한다 |
| 패키지 안 모듈의 최상위 import 예외가 없다(`SCRIPT_MODULES_KEPT_FOR_K5` 목록과 그 잎 확인·목록 고정 시험이 없다) | 패키지 안 모듈은 최상위 모듈(시작 파일 포함)을 가져오지 않는다는 규칙(`test_package_modules_do_not_import_script_modules`)이 예외 없이 선다. `test_no_module_in_the_package_imports_service` 는 `wask/` 안 어디서도(함수 안 포함) `service` 계열을 가져오지 못하게 막고, `test_nobody_imports_an_entry_module_by_its_top_level_name` 이 다섯 이름을 최상위로 가져오는 곳이 없음을 막는다 |
| 평가·개발 도구(`eval_*`, `gen_rpc_deny`, `persona_cases`, `bench/`, `eval_grounding/`)와 `dashboard/`(정적 파일과 `dev_mock`)는 패키지 밖에 둔다 | 배포물에 들어가지 않는 개발 자료다(3.2). 이들과 시험의 `sys.path` 삽입 줄(시험 파일 중 117개가 가진다)은 개발 체크아웃에서 `wask` 를 찾는 데 필요하고, 설치 환경 방식의 시험(`test_installed_layout`)이 패키지 폴더만으로 서비스와 MCP 자식이 뜨는 것을 따로 확인한다. 줄을 없애려면 시험 실행기(`python -m unittest` 의 기준 폴더)를 바꿔야 하는데 이득이 작아 두지 않는다 |
| 접두가 있는 모듈 경로 표기(`tools/wowf_ask/<모듈>.py`, `…/executors/`)는 모두 `tools/wowf_ask/wask/…` 로 적는다 | 대상: `NOTICE.md`, docs 11·12·13·14·15·16·17·21·29·30·34·35·36·36d, `release-audit`, `privacy.md` 의 근거 열, 랜딩 문구(`tools/site/i18n` 두 줄과 `build_site` 로 만드는 `site/`), `tools/wowf_db` 도구 주석 3곳, 애드온 Lua 주석 5곳과 애드온 README. 시작 파일 5개의 `.py` 표기는 그대로 맞다 |
| 접두 없는 모듈 이름(`claude_runner.py`, `executors/` 등)은 문서마다 읽는 규칙으로 처리한다 | `tools/wowf_ask/README.md` 와 36a 의 머리에 "목록의 이름은 `tools/wowf_ask/wask/` 아래로 읽는다"가 있다. 문서 수십 개의 수백 곳을 정규식으로 바꾸면 `wiki/`·`memory/` 같은 폴더 이름과 섞여 오탈 위험이 크고 진행 중인 위키·docs 브랜치와 겹친다 |
| 애드온 Lua 주석의 경로 5곳은 `wask/` 아래로 적고 `BuildInfo.lua` 는 그 바이트로 만든다(빌드 `10add59`) | 동작은 같다. 애드온 파일의 바이트가 내용 해시에 들어가므로 설정 정보 탭의 빌드 표시가 주석 경로 표기에 따라 달라진다 |
| `test_cache_route` 가 `wask/` 아래 데이터 파일(`.md` 제외)도 재료 목록이나 제외 목록(이유)에 있는지 감시한다 | `wowdb_tools.json` 은 재료이고 `api_deny_ident.json` 은 게임 API 거부 이름 데이터라 제외 목록에 이유와 함께 있다. 게임 호출을 쓴 답은 캐시하지 않는다. 새 데이터 파일을 두면 어느 쪽인지 정해야 시험이 통과한다 |

**결과.** 서비스 시험 2113(샤드 6개) 가운데 실패는 기준 실패 1건(`test_npc_absent…test_repository_json_strings_have_no_signal`)뿐이다. 애드온 mock 3226, dev 155, `wowf_db` 351, 문서 106, css 18, `--check` 6개는 통과한다. 앵커와 해시는 같다: `SYSTEM_PROMPT 62daab772287`, `TOOLS 29 296982fd 33037393`, `QH 994`, `ZQN 220`, `deep 10320`, `EPOCH_SERVICE_NAMES` 본문 해시 `2ecca5dae80e2413`, `CACHE_SCHEMA 2`. 답 캐시 epoch 는 DB·위키를 뺀 재료만으로 이동 전(main)과 같은 값(`056f4746b55f`)이라 답 캐시가 비워지지 않는다(docs/11 45절). 골든은 갱신하지 않았다. 애드온 `BuildInfo` 의 빌드 표시는 `10add59` 이고, 주석의 경로 표기가 달라 K4 가 끝난 때의 `93615a9` 와 다르다.

시작 명령(`wask` 명령), 대시보드 정적 파일의 wheel 대응(`Paths.dashboard_dir`), 애드온 README·시험 주석의 모듈 경로(`tools/wowf_ask/wask/service.py`)는 3.3.7 의 상태다. 접두 없는 모듈 이름은 읽는 규칙으로 처리하므로 문서가 바뀔 때 접두를 붙이면 된다.

#### 3.3.7 P3b 단일 wheel 구성 `[관찰]` `[설계 판단]`

**wheel 의 모양.** `uv build --wheel` 이 만드는 `wow_ask-<버전>-py3-none-any.whl` 의 최상위 이름은 `wask` 와 `wow_ask-<버전>.dist-info` 둘뿐이다. 코드 밖 읽기 자원은 모두 `wask/resources/`(`wask_paths.RESOURCES_DIR`) 아래에 있다.

| wheel 안 위치 | 저장소 원본 | 제외 |
|---|---|---|
| `wask/` | `tools/wowf_ask/wask/` | `__pycache__` |
| `wask/resources/dashboard/` | `tools/wowf_ask/dashboard/` | `dev_mock.py`, `check_layout_stability.py` |
| `wask/resources/css/` | `css/` | |
| `wask/resources/addon/WowAsk/` | `dev/WowAsk/` | `tests/` |
| `wask/resources/data/wiki/` | `wiki/` | `.gitignore` 가 막는 것(`wiki/_user/`) |
| `wask/resources/data/local.sqlite.xz`, `manifest.json` | `datapack/` 두 파일(바이트 그대로) | |
| `wask/resources/data/licenses/` | `licenses/` | |
| `wask/resources/data/api/catalog.json`, `manifest.json`, `NOTICE.txt` | `datapack/api/` 세 파일(바이트 그대로) | `deny_extra.json`(개발 도구 입력) |
| `wask/resources/wowf_db/quest_alts.py` | `tools/wowf_db/quest_alts.py` | |
| `wow_ask-<버전>.dist-info/licenses/` | `LICENSE`, `NOTICE.md`, `licenses/*`, `datapack/api/NOTICE.txt`(`license-files`) | |

`dev/WowAskDevTools/`, `tools/wowf_ask_dev/`, 시험, 평가·개발 도구, `tools/wowf_db/` 의 나머지, `docs/`, `site/` 는 들어가지 않는다. 파일 목록은 골든(`tools/wowf_ask/testdata/wheel_files.txt`)으로 고정한다(P3b 수용 기준 (2), `test_wheel`).

| 결정 `[설계 판단]` | 이유와 대안 |
|---|---|
| 담는 방식은 hatchling 의 `only-include` + `sources`(경로 앞부분 바꾸기) | `force-include` 는 `exclude` 와 `.gitignore` 를 적용하지 않는다 `[관찰: 임시 프로젝트로 시험]`. 그러면 `dev/WowAsk/tests` 를 빼려면 하위 폴더를 하나씩 나열해야 하고, 작업 폴더에 남은 `wiki/_user/`(개인 노트, gitignore) 같은 것이 그대로 실린다. `sources` 는 일반 선택 규칙이라 둘 다 적용된다 |
| 읽기 자원의 뿌리는 패키지 안 `wask/resources/` | 대안은 wheel 최상위에 `css/`, `dashboard/` 를 두는 것인데 site-packages 에 우리 것이 아닌 이름처럼 보이는 폴더가 생기고 다른 배포물과 부딪칠 수 있다. `Paths.installed` 의 `dashboard_dir` 는 코드 폴더(`wask` 의 부모, 설치 환경에서는 site-packages) 아래가 아니라 `<resource>/dashboard` 다 |
| 데이터는 wheel 에 압축본(`local.sqlite.xz`)으로 싣고 `wask install`·`wask serve` 가 처음 쓸 때 사용자 데이터 폴더에 푼다(4절) | 4절의 설계 그대로다. 내려받기 없는 첫 실행 해제라 설치 뒤 네트워크가 필요 없다 |
| 데이터 버전(풀어 두는 폴더 이름)은 풀린 DB 의 sha256 앞 12자(`wask_paths.resource_data_version`) | 대안은 매니페스트에 날짜 기반 버전 칸을 더하는 것(13절)인데 매니페스트는 생성기(`packer.py`)의 산출물이고 `pack --check` 가 지킨다. 칸을 더하려면 생성기와 빌드 훅을 바꿔야 한다. 내용 주소는 같은 데이터면 같은 폴더라 다시 풀지 않고, 다른 데이터는 다른 폴더라 섞이지 않는다. 사람이 읽는 날짜 버전은 필요해질 때 생성기에 더한다 |
| 게임 API 사전은 데이터 팩처럼 저장소에 추적하고(`datapack/api/`: `catalog.json`, `deny_extra.json`, `manifest.json`, `NOTICE.txt`) wheel 의 `data/api/` 에 `catalog.json`·`manifest.json`·`NOTICE.txt` 를 싣는다(사용자 결정 2026-12-06: 게임 API 호출 기능이 설치 환경에서 켜져야 한다). 압축하지 않은 평문이다 | 사전이 없으면 서비스는 `wowgame` MCP 자식을 붙이지 않는다(`catalog_path.is_file()`). 저장 형식 비교: xz 는 212,148 B, wheel 의 zip 압축(deflate)은 258,012 B 로 차이가 작고, 평문이면 설치 뒤 풀기 단계가 없어 서비스가 읽는 위치(`Paths.installed` 의 `<resource>/data/api/catalog.json`)와 코드가 그대로이며 갱신 차이를 읽을 수 있다. 생성·점검은 `python -X utf8 tools/wowf_db/build.py pack-api [--check]`(개인 정보 패턴과 금지 값 검사, manifest 의 sha256·크기·원천 커밋, 개발 체크아웃의 `data/ask/api` 와 일치). `deny_extra.json` 의 줄바꿈(CRLF)을 바이트 그대로 두려고 `.gitattributes` 에 `datapack/api/*.json -text` 가 있다. 개발 체크아웃은 `data/ask/api/catalog.json`(로컬에서 새로 만든 것)이 있으면 그것을, 없으면 `datapack/api/catalog.json` 을 읽는다(`Paths.dev`). 고지는 `licenses/` 가 아니라 `datapack/api/NOTICE.txt` 다: `licenses/` 는 DB 원천의 고지를 생성기(`build.py`)가 쓰고 데이터 팩 매니페스트가 그 해시를 고정해 파일을 더하면 데이터 팩을 다시 만들어야 한다. 원천의 별도 라이선스 문구는 확인하지 못했고 허락을 받았다고 쓰지 않는다. 갱신 절차: `tools/wowf_ask` 에서 `python -X utf8 -m wask.api_catalog build`(`gh` 필요) → 저장소 루트에서 `python -X utf8 tools/wowf_db/build.py pack-api` → `datapack/api/` 커밋. `pack-api --check` 는 `data/ask/api/catalog.json` 이 있으면 추적본과 sha256 을 대조하고, 없으면 추적본 manifest 만 검증하고 대조를 건너뛴 사실을 출력한다. `gen_rpc_deny.py` 는 `data/ask/api/` 에 입력이 없으면 추적본 `datapack/api/` 를 읽는다(머리글의 원천 표기는 `data/ask/api/…` 그대로라 애드온 파일의 바이트가 같다) |
| `tools/wowf_db/quest_alts.py` 한 파일을 `wask/resources/wowf_db/` 로 싣고 `wask_paths.wowf_db_dir()` 가 그 폴더를 먼저 찾는다 | 5.5 의 택일 퀘스트가 설치 환경에서 조용히 비는 문제를 막는다. 대안(판정 결과를 DB 에 싣기)은 DB 를 다시 만들어야 한다. 이 파일은 표준 라이브러리만 쓰는 판정 함수다. `localdb.py`(답 캐시 재료)의 바이트는 그대로다 |
| 라이선스 표기는 `license = "GPL-3.0-only AND LicenseRef-wask-mixed-data"`, `license-files = ["LICENSE", "NOTICE.md", "licenses/*"]`, `hatchling>=1.27` | 36d 3.2 의 서식 후보(Q14). hatchling 1.27 부터 SPDX 식과 `license-files` 를 받고, `LicenseRef-` 를 담은 식이 메타데이터 `License-Expression` 에 그대로 들어간다 `[관찰]`. PyPI 가 이 식을 받는지는 게시 전이라 `[미검증]`. 서식은 법률 검토 전까지 후보이고 검토 전에는 게시하지 않는다. `license-files` 를 적으면 hatchling 의 기본 목록이 바뀌므로 `NOTICE.md` 도 적는다 |
| `requires-python` 은 `>=3.11`, 의존은 `pywebview>=6.2.1`과 `pystray>=0.19.5`(둘 다 Windows 조건), 시작 파일 `waskw`(P4b) | 앱 창 코드(10절)가 `pywebview` 를 쓰고 그 휠이 3.11 이상이다(10.1). 트레이 코드(11절)가 `pystray` 를 쓰고 `Pillow`·`six` 는 `pystray` 가 끌고 온다(10.2) |
| sdist 는 `[tool.hatch.build.targets.sdist]` 의 `only-include` 로 고른다: `pyproject.toml`, README 두 개, `LICENSE`, `NOTICE.md`, `licenses/`, `datapack/`(압축 데이터 팩과 API 사전), `css/`, `wiki/`, `dev/WowAsk/`, `tools/wowf_ask/wask/`, `tools/wowf_ask/dashboard/`, `tools/wowf_db/`(데이터 생성기) | 36d 3절의 sdist(코드, 데이터 생성기, 원천 잠금 파일, 고지)다. 85MB 원본 DB 와 내려받은 원천(`data/`, gitignore)은 들어가지 않고, 추적하지 않는 파일도 들어가지 않는다(`test_wheel.SdistTest`). 옵션 없는 `uv build` 는 이 sdist 에서 wheel 을 만들고, 그 wheel 의 파일 목록이 골든과 같다. 압축 데이터 팩을 넣어 sdist 만으로 같은 wheel 을 다시 만들 수 있다 |

**명령(`wask/cli.py`).** 콘솔 명령 `wask`(`[project.scripts]`)와 `python -m wask` 가 같은 진입점이다. 배치는 읽기 자원으로 정한다: `--resource-dir` → 환경 변수 `WASK_RESOURCE_DIR` → wheel 의 `wask/resources`(매니페스트가 있을 때) 순이고, 셋 다 없으면 개발 체크아웃이다.

| 명령 | 하는 일 |
|---|---|
| `wask --version` | `wask <버전>` |
| `wask doctor` | 읽기 전용 점검: 프로그램 버전과 배치, 데이터 팩(매니페스트 형식, 압축본 sha256), 풀린 DB(크기, sha256, 스키마), 슬롯 256개, 게임 API 사전(원천 커밋, 함수 수, 매니페스트와 sha256 대조. 다르면 실패, 없으면 경고), AddOns 의 연결 257개(`WowAsk` 와 슬롯. 없음, 우리 원본, 다른 곳, 끊김, 일부만 있음)와 연결 기록의 일치(6.1), 대시보드 포트, Claude CLI. 문제마다 고치는 명령을 보이고, 실패가 하나라도 있으면 종료 코드 1 이다. `--json`, `--game-root`, `--port` |
| `wask install` | 정식 변형: 게임이 꺼져 있는지 보고 AddOns 폴더를 찾아 할 일을 `[y/N]` 로 묻고, 데이터를 사용자 데이터 폴더(`--data-dir`, 기본 `%LOCALAPPDATA%\wask`)에 풀고 슬롯 256개를 만든 뒤 AddOns 에 연결 257개를 만든다(7절). `--dry-run`, `--yes`, `--game-root`. 바로가기는 이 명령에 없다. 개발 체크아웃에서는 안내만 하고 종료 코드 2 다 |
| `wask uninstall` | 연결 기록에 있는 AddOns 연결만 지운다(6.1, 7절). 데이터와 슬롯은 지우지 않는다. 개발 체크아웃에서는 `uninstall.ps1` 을 안내하고 종료 코드 2 다 |
| `wask serve` | 서비스(`wask.service.main`)의 옵션을 그대로 받는다(`wask serve --help` 는 서비스 도움말). 설치 환경이면 `--resource-dir` 를 붙이고 데이터를 먼저 푼다. 풀지 못하거나 스키마가 범위 밖이면 안내를 찍고 `--no-local` 로 시작한다. 개발 체크아웃에서는 `data/db/local.sqlite` 의 스키마만 본다 |

| 결정 `[설계 판단]` | 이유와 대안 |
|---|---|
| 해제와 스키마 검사는 명령(`serve`, `install`, `doctor`)이 하고 서비스 모듈은 바꾸지 않는다 | 서비스는 DB 가 없으면 로컬 DB 없이 돈다. 서비스의 시작 배선을 그대로 두어 답 캐시 재료(`EPOCH_SERVICE_NAMES`)와 서비스 시험이 바뀌지 않는다. 대안(서비스 `main` 에서 풀기)은 같은 일을 하지만 서비스 시작 배선과 그 시험을 바꾼다. `python -m wask.service --resource-dir …` 를 직접 실행하면 풀린 DB 가 있을 때만 로컬 DB 가 켜진다 |
| 해제 모듈 `wask/datapack.py`: 같은 폴더의 임시 파일(`.unpack-<pid>-<임의>.tmp`)에 풀며 sha256 을 계산하고, 압축본 sha256·크기와 풀린 sha256·크기가 매니페스트와 같을 때만 `os.replace` 로 놓는다 | 손상·잘림·매니페스트 해시 변이는 거부되고 대상 파일이 생기지 않는다. 남은 임시 파일은 다음 실행이 지운다(중단 뒤 재실행) `[관찰 test_datapack]` |
| 이미 풀린 파일은 크기만 비교하고(빠른 경로) 바이트 전체 대조는 `wask doctor` 가 한다 | 4절 2번의 설계 그대로다. 85MB 의 sha256 은 이 PC 에서 0.08초라 비용 때문은 아니다. 실행 중인 서비스가 DB 를 연 채로 다른 `serve` 가 다시 풀려 하면 Windows 에서 교체가 실패하므로, 크기가 같으면 손대지 않는다 |
| 이전 데이터 버전은 가장 최근 것 하나만 남긴다(데이터 버전 모양인 16진 12자 폴더만 지운다) | 4절 5번. 롤백(고정 버전 재설치)하면 그 버전의 폴더를 다시 쓴다 |
| 스키마 범위는 `datapack.DB_SCHEMAS`(지금 `"1"`)이고, 매니페스트의 `schema.meta_schema` 와 풀린 DB 의 `meta.schema` 를 둘 다 본다 | 안내 문구는 "데이터가 프로그램과 맞지 않습니다(DB 스키마 …, 이 버전이 읽는 스키마 …). 로컬 DB 기능을 끄고 시작합니다. `wask doctor` 를 실행해 고칠 방법을 보세요"다. 4절의 `wask update` 는 아직 없어(P4) 안내하지 않는다. 저장소 데이터 팩의 스키마가 범위 안인지는 시험이 본다 |
| 명령은 표준 출력·오류를 UTF-8(`errors="replace"`)로 다시 설정한다 | `wask.exe` 는 `-X utf8` 없이 뜬다. 파이프나 파일로 보낼 때 시스템 코드 페이지로 쓰다 멈추는 것을 막고, 로그 파일을 지금처럼 UTF-8 로 둔다. 런타임 코드의 파일 입출력과 자식 프로세스 입출력은 모두 인코딩을 명시한다 `[관찰: grep]` |
| 패키지 안에서 `wask.service` 를 가져오는 곳은 `cli.py` 하나다(`test_wask_package` 의 예외) | 그 프로세스의 `__main__` 은 `wask` 이고 서비스는 한 번만 가져와진다. 서비스를 포함한 다른 패키지 모듈은 `wask.cli` 를 가져오지 않는다 |

**wheel 시험(`tools/wowf_ask/test_wheel.py`, uv 가 없으면 건너뜀).** 저장소에서 `uv build --wheel` 로 임시 폴더에 wheel 을 만들어 본다.

| 시험 | 보는 것 |
|---|---|
| 파일 목록 골든 | `testdata/wheel_files.txt` 와 같다(버전은 `<버전>` 으로 바꿔 비교). 대시보드 정적 파일(`wask/resources/dashboard/`)과 애드온(`wask/resources/addon/WowAsk/`)은 파일 이름 대신 `@folder` 규칙(허용 확장자, 최소 개수, 꼭 있어야 할 파일)으로 고정해 번역·Locale 파일이 더해져도 골든이 깨지지 않는다. 갱신은 `python -X utf8 tools/wowf_ask/test_wheel.py --update-golden`(규칙 줄은 손으로 고치고 최소 개수만 다시 센다) 폴더 규칙은 수용 기준 (2) 의 파일 단위 고정보다 느슨하다(두 폴더 안에서 허용 확장자의 파일이 더해지면 골든이 그대로 통과한다). 번역 파일 추가를 견디려는 의도한 교환이고, 개발 전용 파일(`tests/`, `dev_mock.py`, `check_layout_stability.py` 등)은 `test_nothing_dev_only` 정규식이 따로 잡는다 |
| 입력이 모두 추적 파일 | wheel 의 파일마다 `sources` 를 거꾸로 따라간 저장소 원본이 `git ls-files` 에 있다. gitignore 대상(`data/`, `wiki/_user/`)이 섞이면 실패한다. 깨끗한 클론에서 같은 wheel 이 나온다는 조건이다 |
| 개발 전용 없음 | 시험, `testdata/`, `bench/`, `eval_*`, `__pycache__`, `WowAskDevTools`, `wask_dev`, `npc_names`, `warm_names`, `dev_mock.py`, `check_layout_stability.py`, `gen_rpc_deny.py`, `persona_cases.py`, `install.ps1`, `uninstall.ps1`, `_user/` 가 없고, 최상위 이름은 `wask` 와 `.dist-info` 둘이다 |
| 개발 패키지가 들어가지 않음 | wheel 의 파일 이름에 `wask_dev`·`wowf_ask_dev`·`npc_names`·`warm_names` 가 없고, 코드 파일(py·js·json·lua·toc)의 글에 그 이름과 `WASK_DEV`·`WarmCollector`·`NpcNameCollector` 가 없다(`test_no_dev_tools_package_in_the_wheel`). 소스 쪽은 `test_wask_package.DevSeparationTest` 가 `wask/` 와 대시보드 소스에 같은 어휘가 없음, `wask` 가 `wask_dev` 를 가져오지 않음, `pyproject.toml` 이 `wask_dev` 를 가리키지 않음을 고정한다 |
| 개인정보 0건 | 글 파일 전부에서 윈도 사용자 폴더(`X:\Users\` 다음의 실제 이름), 유닉스 홈, 게임 계정 폴더(`WTF/Account/` 다음의 값), 이메일, 이 PC 의 사용자 이름(환경 변수, 실행 때만 읽는다), 저장소 금지 값 목록(`tools/wowf_db/forbidden.py`)을 찾는다. 자리 표시(`<이름>`, `%LOCALAPPDATA%`)는 통과한다. 허용은 (파일, 값의 sha256 앞 16자) 쌍으로만 두고 지금은 애드온 정보 탭의 개발자 연락처(`Core/Info.lua` 의 `A.INFO.developer`) 하나다. 심어 둔 값을 찾는지 보는 변이 시험이 함께 있다 |
| 데이터 팩 | wheel 의 `local.sqlite.xz`, `manifest.json` 이 저장소 `datapack/` 와 바이트가 같고, 매니페스트가 적은 고지 사본의 해시가 맞다. 압축본의 개인정보 감사는 팩을 만들 때 한다(`build.py pack`, docs/14) |
| 라이선스 메타데이터 | `License-Expression`, `License-File`(LICENSE, NOTICE.md, licenses/*), 진입점 `wask = wask.cli:main` |
| 설치 환경(1) | (가상환경과 풀린 DB 85MB 를 `WASK_TEST_TMP` 아래, 없으면 저장소가 C: 가 아닐 때 `local/test-tmp/` 아래에 만든다. 저장소가 C: 에 있고 변수도 없으면 건너뛰고 이유를 skip 메시지로 남긴다. 전체 시험 명령은 `tools/wowf_ask/README.md`) 임시 가상환경에 색인 없이 설치(`uv pip install --offline --no-index`)하고, utf8 모드 없이 `wask.exe` 로 `--version`, `install`(데이터 해제와 슬롯), `doctor --json`, `serve --fake`(질의 3건, 임의 포트의 대시보드 `/`, `/static/wow.css`, `/static/app.js` 200, `로컬 DB: 연결`, `제목 수집: 끔`) |
| 모듈 이름(6) | 설치 환경에서 `wask` 와 하위 모듈 전부가 그 환경 site-packages 의 `wask/` 안 파일로 풀리고, 코드 폴더는 site-packages, 읽기 자원은 `wask/resources`, `wowf_db_dir()` 는 `wask/resources/wowf_db`, 서비스가 읽는 사전(`Paths.installed(...).catalog`)은 wheel 에 실린 `wask/resources/data/api/catalog.json` 이고 바이트가 `datapack/api/catalog.json` 과 같다. `doctor` 의 게임 API 사전 점검이 `ok` 다 |
| MCP 자식(6a) | 설치 환경의 `mcp_command` 에 `env` 가 없고 인터프리터는 가상환경의 것이다. 빈 작업 폴더에서 5개를 띄운 `tools/list` 의 도구 수·정의 해시가 3.3.4 의 표(`wowlocal` 29 `debfaf1d562d`, `wowwiki` 3 `bffae6763ca8`, `wowfstate` 6 `ddfd1ac29da1`, `wowgame` 4 `46f4b133f8ef`, `wowdb-proxy` 3 `4d8c61012818`)와 개발 배치의 실행 결과와 같다 `[관찰]` |

**시작 파일 제거(P3b 수용 기준 (8)) `[관찰]`.** `tools/wowf_ask` 바로 아래의 시작 파일(`service.py`, `slots.py`, `report.py`, `iconstore.py`)이 없다. 시작 명령은 다음과 같다.

| 할 일 | 설치 환경 | 개발 체크아웃(`tools\wowf_ask` 폴더에서) |
|---|---|---|
| 서비스 시작 | `wask serve …` | `python -X utf8 -m wask serve …`(옵션은 그대로) |
| 슬롯 만들기 | `wask install` | `python -X utf8 -m wask.slots init` |
| 질의 리포트 | (대시보드 `/api/query/<ID>/report`) | `python -X utf8 -m wask.report <ID>` |
| 아이콘 미리 받기 | | `python -X utf8 -m wask.iconstore warm …` |
| NPC 이름 수집 상태(개발 전용) | | `python -X utf8 -m wask_dev.npc_names`(`tools/wowf_ask_dev` 폴더에서) |

- README 두 개와 랜딩(`tools/site/install_steps.json` 에서 `build_site.py` 로 만드는 `site/`)은 저장소 폴더에서 한 줄로 실행하도록 `pushd tools\wowf_ask; python -X utf8 -m wask.slots init --variant dev; popd`, `pushd tools\wowf_ask; python -X utf8 -m wask serve --game-root "…"` 로 적는다. 다른 단계(`tools\wowf_db\build.py`, `install.ps1`, `uninstall.ps1`)의 명령은 저장소 폴더 기준 그대로다. 정식 설치 단계의 명령(`uv tool install wow-ask`, `wask install`, `wask uninstall`, `uv tool uninstall wow-ask`. 서비스는 `wask install` 이 한 번 시작하고 평소에는 `와스크` 아이콘(`waskw`)으로 켠다. PyPI 의 wow-ask 0.0.1 게시를 확인했다)은 랜딩의 명령 칸에 쓰고, 저장소에서 받아 쓰는 개발용 단계의 명령 칸에는 설치 환경의 `wask` 명령을 쓰지 않는다(`test_publish_pages`).
- 서비스가 찍는 재현 명령(`wask.report.repro`)과 슬롯 폴더가 없을 때의 경고, 대시보드의 스레드 삭제 안내, 모듈 머리글의 사용 예는 위 명령이다.
- 시험: `test_wask_package.EntryCommandTest` 가 시험이 아닌 최상위 파일이 평가·개발 도구 5개뿐임, 최상위 이름(`service` 등)으로 가져오는 곳이 없음, `wask serve --help` 와 `python -m wask.service --help` 의 인자 목록이 같음, 다섯 모듈의 `python -m wask.<이름> --help` 가 뜸을 본다. 설치 환경 시험(`test_installed_layout`)은 감사 훅 아래에서 `wask.service` 모듈을 실행한다(`python -m wask.service` 와 같다).
- 서비스 재시작 절차: 서비스를 끈 뒤(Ctrl+C) 저장소 폴더에서 `pushd tools\wowf_ask; python -X utf8 -m wask serve <이전과 같은 옵션>` 으로 다시 띄운다. 답 캐시 epoch 는 바뀌지 않는다(docs/11 45절 릴리스 메모).

**결과 `[관찰]`.** wheel `wow_ask-0.0.1-py3-none-any.whl` 13,836,616 바이트, 파일 207개, sdist `wow_ask-0.0.1.tar.gz` 14,197,466 바이트(데이터 팩 10,907,028 바이트, 게임 API 사전 2,872,191 바이트 포함). 글 파일의 개인정보 패턴 0건(허용 1건). 풀린 DB 에 생성기의 개인정보 감사(`packer.audit_privacy`, `audit_file_bytes`, 금지 값 목록 포함)를 다시 돌려 0건. 정리 작업의 금지 값 목록(저장소 밖, 값은 어디에도 옮기지 않음) 177개로 wheel 의 글 파일과 풀린 DB 를 찾아 1개 값이 2곳에 나왔고, 그 값은 그 작업이 "일반 낱말이라 고쳐 쓰지 않는다"로 분류한 목록의 것이다.

**갱신과 롤백 `[관찰]`(수용 기준 (4)).** 로컬 폴더 색인(`--no-index --find-links <폴더>`)에 0.0.1 과, 저장소 사본에서 버전만 올려 만든 0.0.2 를 두고 도구·실행 파일·캐시 폴더를 임시 위치(`UV_TOOL_DIR`, `UV_TOOL_BIN_DIR`, `UV_CACHE_DIR`)로 돌려 시험했다.

| 단계 | 결과 |
|---|---|
| `uv tool install … wow-ask`(0.0.1 만 있을 때) | `wask 0.0.1`. 설치 영수증(`uv-receipt.toml`)에 `no-index` 와 `find-links` 가 남는다 |
| `uv tool upgrade wow-ask`(색인 옵션 없이) | 영수증의 색인으로 0.0.2 로 올라간다 |
| `uv tool install … "wow-ask==0.0.1"` | 0.0.1 로 되돌아간다(영수증에 `==0.0.1` 고정) |
| 고정 뒤 `uv tool upgrade` | "Nothing to upgrade" 와 고정 안내. 안내대로 `wow-ask@latest` 로 설치해도 이 색인에서는 0.0.1 그대로였다 |
| `uv tool install --reinstall … wow-ask` | 0.0.2 로 올라가고 고정이 풀린다 |
| 버전을 바꿔도 데이터가 같으면 | `wask install` 이 "이미 있습니다"(같은 데이터 버전 폴더) |

**한계 `[관찰]`.**

- C: 에 있는 저장소에서 `WASK_TEST_TMP`·`UV_CACHE_DIR` 없이 `WheelContentsTest`·`SdistTest` 를 돌리면 sdist(약 14MB), wheel(약 14MB), uv 빌드 임시물이 시스템 임시 폴더(C:)에 생긴다(85MB 해제는 없다). 표준 전체 시험 명령은 두 변수를 D: 로 준다(`tools/wowf_ask/README.md`).
- 서비스는 시작할 때 wheel 에 실린 게임 API 사전의 sha256 을 검사하지 않고 `catalog_path.is_file()` 만 본다. 사전이 손상됐으면 `wask doctor` 만 실패로 알린다.

### 3.4 `pyproject.toml` 목표 형태 (스케치)

```toml
[project]
name = "wow-ask"                       # C2(확정)
version = "0.1.0"                      # 첫 공개는 0.x(docs/33 R8)
description = "와스크(Wask, Wow Ask): WoW Forever 인게임 질문 도우미"
readme = "README.md"
license = "<C31 의 표기. 아래 목록 참고>"  # 지금은 license = { file = "LICENSE" }
license-files = ["LICENSE", "<데이터 폴더>/licenses/*"]
requires-python = ">=3.11"             # C5(확정)
dependencies = [
  "pywebview>=6.2.1; sys_platform == 'win32'",
  "pystray>=0.19.5; sys_platform == 'win32'",
  "Pillow>=13; sys_platform == 'win32'",
]

[project.scripts]
wask = "wask.cli:main"                 # 콘솔: install, uninstall, doctor, update, serve

[project.gui-scripts]
waskw = "wask.cli:main_gui"            # 창 없는 시작 파일. 바로가기가 가리킨다(이름은 Q8 로 확정, 2절)

[project.optional-dependencies]
dev = ["lupa>=2.0", "fonttools>=4.40"]

[project.urls]
Homepage = "<랜딩 페이지 주소>"
Source = "<저장소 주소>"
```

- `requires-python>=3.11`(C5): pythonnet 3.2.1 의 wheel 이 cp311 부터이고 Pillow 13 이 3.11 이상이다 `[인용 PK 4.2, E3]`. 선언은 3.11 이상이고 실제로 확인한 것은 3.13 뿐이다 `[관찰 release-audit 7.4]`(3.11·3.12 는 `[미검증]`). 설치 안내는 `uv tool install --python 3.13 wow-ask` 로 시험한 버전을 지정한다. 상한은 두지 않는다 `[설계 판단]`.
- GUI 의존은 기본 의존성이다(docs/33 D8). import 에 실패하면 `--app` 창, 그다음 탭으로 내려간다(10절).
- 실험 경로가 새 의존(`httpx` 등)을 요구하게 되면 그때 docs/33 7.1 의 기준으로 더한다. 지금은 없다.
- 데이터는 같은 패키지의 데이터 폴더(4절)로 들어가고 별도 `pyproject.toml` 이 없다. 데이터 버전은 매니페스트에만 적는다.
- 라이선스 표기(C31 확정: 단일 `GPL-3.0` 을 적지 않고 `LicenseRef` 식별자와 원천별 `licenses/`). 단일 wheel 은 GPL-3.0-only 인 코드와 원천이 섞인 데이터를 함께 담으므로 메타데이터 한 칸에 둘을 모두 나타내야 한다. 후보는 `GPL-3.0-only AND LicenseRef-wask-mixed-data` 같은 결합 표현과 `license-files` 로 `LICENSE` 와 `licenses/` 를 모두 싣는 형태다 `[설계 판단]`. 결합 표현 자체가 데이터의 조건에 관한 표시가 되므로 구체 서식은 법률 검토 전까지 열어 둔다(36d 3.2). 빌드 백엔드와 PyPI 가 `LicenseRef-` 를 담은 표현을 받는지는 P3 에서 확인한다 `[미검증]`.

## 4. wheel 안의 데이터와 첫 실행 해제

wheel 의 데이터 폴더(패키지 안 위치와 이름은 3.3 의 K1 에서 정한다 `[설계 판단]`)의 내용:

```
<데이터 폴더>/
  manifest.json          데이터 버전, 스키마 번호, 만든 커밋, 원천 잠금 파일의 해시, 파일별 sha256·크기(압축본과 풀린 파일 둘 다). 저장소 `datapack/manifest.json` 의 항목에 데이터 버전을 더한 것(docs/14 44.2)
  local.sqlite.xz        약 10.9MB (저장소 `datapack/local.sqlite.xz` 와 바이트가 같다)
  wiki/                  LLM 위키
  api/catalog.json       게임 API 사전
  licenses/              데이터 원천별 고지와 라이선스 사본(36d 1절)
```

해제와 검사 `[설계 판단]`:

1. `wask serve`(또는 `wask install`) 때 `manifest.json` 을 읽는다. `importlib.metadata.version()` 은 깨진 환경에서 `None` 을 줄 수 있으므로 `[시험 PK 2.4]` 패키지 메타데이터가 아니라 이 파일을 기준으로 삼는다.
2. `%LOCALAPPDATA%\wask\db\<데이터 버전>\local.sqlite` 가 있고 크기가 매니페스트와 같으면 그대로 쓴다. 없으면 임시 파일로 풀고 sha256 을 확인한 뒤 `os.replace` 로 놓는다. 한 번이고 1초 안쪽이다.
3. 패키지 폴더 밖에 푸는 이유: 패키지 폴더가 갱신 때 교체되고 캐시와 하드링크로 묶여 있으며, 서비스가 DB 를 연 채로는 갱신이 실패한다(1절).
4. 스키마 검사: 코드와 데이터가 한 wheel 이라 둘의 버전은 어긋나지 않는다. 그래도 코드는 자신이 읽을 수 있는 스키마 번호 범위를 상수(`datapack.DB_SCHEMAS`)로 갖고, 매니페스트나 풀린 DB 의 번호가 범위 밖이면(손상, 개발 체크아웃의 다른 DB) DB 기능을 켜지 않고 안내를 보인다(문구는 3.3.7). 저장소 데이터 팩의 스키마가 범위 안인지를 시험으로 건다.
5. 이전 버전의 풀린 DB 는 하나만 남기고 지운다(롤백용).
6. 답 캐시의 epoch 는 DB 의 크기와 수정 시각, 위키 페이지의 최신 수정 시각을 쓴다(`compute_cache_epoch`). 풀 때마다 DB 의 수정 시각이 바뀌므로 같은 데이터를 다시 풀면(폴더를 지운 뒤 등) 답 캐시가 한 번 비워진다. 설치 환경의 위키 파일 수정 시각은 설치한 시각이라, 재설치하면 내용이 같아도 epoch 가 한 번 바뀐다. 매니페스트 sha256 기준으로 바꾸는 것(36a 8절)은 남은 일이다(서비스의 epoch 계산을 바꾼다).

서비스는 실행 중에 `local.sqlite` 에 쓰지 않는다. 런타임 코드의 `sqlite3.connect` 는 모두 읽기 전용(`mode=ro`)이다 `[관찰, 5.5절]`.

## 5. 저장소 경로 의존 이관 (P2 구현: `tools/wowf_ask/wask/wask_paths.py`)

경로는 `wask_paths.Paths` 한 곳에서 계산한다 `[관찰]`. 읽기 자원(코드와 같이 오는 것)과 쓰기 데이터(실행 중 바뀌는 것)가 필드로 갈라져 있고, 서비스와 MCP 자식은 이 필드만 쓴다. 배치(layout)는 둘이다. docs/22 5.5 의 OS 추상화 규칙을 따른다.

| 배치 | 만드는 법 | 읽기 | 쓰기 |
|---|---|---|---|
| 개발 체크아웃(기본) | `Paths.dev(repo=None, data_dir=None)` | 저장소 | 저장소 아래 `data/ask/…`, `dev/WowAskSlots`. 위치는 `--repo` 기준 그대로다 |
| 설치 환경 | `Paths.installed(resource_dir, data_dir=None, data_version="current")` | `resource_dir`(패키지 폴더) | 사용자 데이터 폴더(Windows `%LOCALAPPDATA%\wask\`) |

서비스 옵션: `--resource-dir`(또는 환경 변수 `WASK_RESOURCE_DIR`)가 있으면 설치 환경, 없으면 개발 체크아웃(`--repo`, 기본은 이 저장소). `--data-dir`(또는 `WASK_DATA_DIR`)는 쓰기 폴더만 옮긴다. 개발 배치에 `--data-dir` 를 주면 읽기는 저장소에서, 쓰기는 그 폴더에서 하고 제목 수집은 끈다. 옵션이 환경 변수보다 앞선다. `--cache`, `--costs`, `--persona`, `--slots-root` 는 그대로 개별 덮어쓰기이고, 상대 경로는 `Paths.base_dir`(개발은 저장소, 설치 환경은 쓰기 폴더) 기준이다.

### 5.1 읽기 자원

| 항목 | `Paths` 필드 | 개발 배치 | 설치 환경 배치(`<resource>` 는 wheel 의 `wask/resources`, 3.3.7) |
|---|---|---|---|
| 코드 폴더 | `code_dir` | `tools/wowf_ask/` | 모듈이 있는 폴더. 서비스는 `mcp_source("local_mcp")` 원문(모듈 로더로 읽는다)에서 `--faction` 지원 여부를 검사하고(`AskService.__init__`), 답 캐시 epoch 은 코드 폴더의 재료 파일(`compute_cache_epoch` 와 `EPOCH_FILES`)을 읽는다 |
| 대시보드 정적 파일 | `dashboard_dir` | `<코드 폴더>/dashboard` | `<resource>/dashboard`(wheel 의 `wask/resources/dashboard`, 3.3.7) |
| 와스크 CSS | `css_dir` | `<저장소>/css`(코드와 같이 오는 것은 이 파일 기준이라 `--repo` 와 무관) | `<resource>/css` |
| LLM 위키 | `wiki_dir` | `<repo>/wiki` | `<resource>/data/wiki` |
| 애드온 소스(junction 대상, P4) | `addon_dir` | `<저장소>/dev/WowAsk` | `<resource>/addon/WowAsk` |
| 게임 API 사전 | `api_dir`, `catalog` | `<repo>/data/ask/api/catalog.json`(로컬에서 만든 것), 없으면 `<저장소>/datapack/api/catalog.json` | `<resource>/data/api/catalog.json`(wheel 에 실린 사전) |
| 로컬 DB | `db_path` | `<repo>/data/db/local.sqlite` | `<쓰기 루트>/db/<data_version>/local.sqlite`(패키지 밖에 풀어 둔 것. 풀기와 검사는 P3, 4절) |
| MCP 자식 5개 | `mcp_command(이름, *인자)` | `{"command": 인터프리터, "args": ["-m", "wask.<이름>", …], "env": {"PYTHONPATH": <코드 폴더>}}`(env 는 코드 폴더가 site-packages 가 아닐 때만) | `{"command": 인터프리터, "args": ["-m", "wask.<이름>", …]}`(wheel 설치 환경은 env 없음) |

MCP 자식(`state_mcp`, `local_mcp`, `game_mcp`, `wiki_mcp`, `wowdb_proxy_mcp`)의 명령은 `wask_paths.mcp_command` 한 곳에서 만든다 `[관찰]`. 인터프리터는 `sys.executable` 문자열 그대로이고, `pythonw.exe` 이면서 옆에 `python.exe` 가 있으면 그것으로 바꾼다. GUI 서브시스템 인터프리터로 stdio MCP 서버를 띄우면 어떻게 되는지는 확인하지 못했다 `[미검증]`(docs/22 5.5).

### 5.2 쓰기 데이터

| 항목 | `Paths` 필드 | 개발 배치(기본, `--repo` 기준 그대로) | 설치 환경 배치(`<쓰기 루트>` = `%LOCALAPPDATA%\wask\` 또는 `--data-dir`) |
|---|---|---|---|
| 답 캐시, 비용, 페르소나 | `cache`, `costs`, `persona` | `data/ask/cache.json`, `costs.jsonl`, `persona.json` | `ask\` |
| 게임 호출 왕복과 캐시 | `rpc_dir`, `rpc_cache` | `data/ask/rpc/`, `rpc_cache.json` | `ask\` |
| 플레이어 프로필(개인정보) | `profiles_dir` | `data/ask/profiles/` | `ask\profiles\` |
| 스레드 메모리 | `threads_dir` | `data/ask/threads/` | `ask\threads\` |
| 엔티티 캐시, 이름 사전 | `entities_cache`, `names_ko` | `data/ask/entities_cache.json`, `names_ko.json` | `ask\` |
| 질의 기록(질문 원문 포함), 이력(기본 꺼짐) | `queries`, `history` | `data/ask/queries.jsonl`, `history.jsonl` | `ask\` |
| 아이콘 캐시 | `icons_dir` | `data/ask/icons/` | `ask\icons\` |
| 슬롯 256개(실행 중 `Data.lua` 를 다시 쓴다) | `slots_root` | dev 변형(기본) `dev/WowAskDevSlots/`, 정식 변형(`--variant prod`) `dev/WowAskSlots/` | `slots\`(패키지 폴더 안에 두면 안 된다, 1절) |
| 빈 작업 폴더 | `sandbox_dir` | dev 변형(기본) `%LOCALAPPDATA%\wask-dev\sandbox-<쓰기 루트 해시 8자>`, 정식 변형 `%LOCALAPPDATA%\wowf_ask\sandbox-<쓰기 루트 해시 8자>`(`LOCALAPPDATA` 가 없으면 `TEMP`). 14.8 | `sandbox\`(폴더 이름 하나) |
| 단일 실행 락 | `lock` | `data/ask/service.lock`(`--data-dir` 를 주면 그 폴더의 `service.lock`) | `service.lock`(쓰기 루트 바로 아래). 14.8 |
| wowf.io 질문별 조회 캐시 `[이 표에 없던 항목, 코드를 읽어 보탰다]` | `wowf_io_cache` | `data/cache/wowf_io/` | `cache\wowf_io\` |
| 수집(개발 전용): 요청·상태 파일, 사이드카 | `collect_dir`, `collected_dir` | `data/ask/collect/`, `data/db/collected/` | **없음(`None`)**. 서비스는 제목 수집과 NPC 이름 수집을 붙이지 않는다 |
| 설정, 감사 로그(쓰기 API, docs/12 2.5) | `settings`, `audit` | `data/ask/settings.json`, `audit.jsonl`(`audit.jsonl.1` 은 옮겨 둔 이전 파일) | `ask\settings.json`, `ask\audit.jsonl` |
| 창 저장소, 창 크기·위치, 로그, vault | 아직 없음 | 없음 | P4·P5 가 만든다(`webview\`, `window.json`, `logs\`, `vault\`) |

- 샌드박스는 하네스(`wask/claude_runner.py`)가 `RunRequest.workdir` 에 `sandbox_dir()` 를 담아 실행기에 준다. 실행기(`wask/executors/`)는 경로 계층을 import 하지 않는다(P1 경계). 실행기의 마지막 기본값(`workdir` 없이 부를 때)은 개발 위치와 같은 값이다.
- `local_mcp` 자식은 캐시 위치가 개발 기본(이 체크아웃의 `data/cache/wowf_io`)과 다를 때 `--wowf-io-cache <폴더>` 를 받는다. 설치 환경 배치에서는 항상 붙고, 개발 배치에서는 `--repo` 가 이 체크아웃과 다르거나 `--data-dir` 를 줬을 때 붙는다(`Paths.wowf_io_args`). 환경 변수가 MCP 자식에게 닿는다고 가정하지 않고 인자로 준다.
- 질문 원문이 든 `queries.jsonl`, 프로필, 스레드 메모리는 쓰기 폴더에만 있다.

### 5.3 중복된 기본 경로(게임 폴더)

`wask_paths.resolve_game_root(explicit, saved, environ)` 한 함수다: 명시한 값 → 설정에 저장된 값(설치 때 확인한 것. 설정 파일은 P4 에서 생기므로 자리만 있다) → 환경 변수 `WOWF_GAME_ROOT` → 기본 `C:\World of Warcraft\_forever_`. 빈 값은 건너뛴다. 게임 폴더는 읽기 전용이다.

| 곳 | 상태 `[관찰]` |
|---|---|
| `wask serve --game-root` | 한 함수를 부른다(옵션 기본값 없음) |
| `bench/_common.py`, `bench/eval_common.py` | 한 함수를 부른다 |
| `tools/scan_addons.py` | 한 함수를 부른다. 환경 변수는 `WOWF_GAME_ROOT` 다 |
| `install.ps1`, `uninstall.ps1` | 같은 환경 변수 `WOWF_GAME_ROOT` 를 기본값으로 읽는다(junction 대상과 만드는 방식은 그대로, 36 의 Q10) |
| `tools/wowf_db/` 의 `client_wdb.py`, `godjohnson.py`, `leatrix.py`, `build.py` | **보류**: 각자 기본 경로 문자열을 갖고 환경 변수 이름은 이미 `WOWF_GAME_ROOT` 다. 데이터 생성기라 wheel 에 싣지 않고(3.2), 서비스 쪽 모듈을 import 하게 하면 의존 방향이 거꾸로다. 공용 잎 모듈은 K1 에서 둔다 |

### 5.4 OS 경계

사용자 데이터 폴더 계산은 `wask_paths.user_data_root()` 한 함수 뒤에 있다. Windows 는 `%LOCALAPPDATA%\wask`(없으면 `~/AppData/Local/wask`), macOS 는 `$HOME/Library/Application Support/wask`(`HOME` 이 없으면 `Path.home()`)이고, 그 밖의 OS 는 `NotImplementedError` 다. OS 별 기준 폴더는 `wask/host.py` 가 정한다(6.1.1). 36 의 Q9 는 베타의 구현·시험을 Windows 로 정했다. macOS 경로를 확인하는 수단은 단위 시험과 GitHub Actions 의 macOS 작업이다(6.1.1). 개발 배치는 이 함수를 부르지 않는다(시험이 막는다). 샌드박스와 junction, `.lnk`, DPAPI 같은 OS 동작은 6.1 의 표대로 경계 뒤에 두는 것이고 P2 는 사용자 데이터 폴더만 다룬다.

### 5.5 P2 에서 새로 찾은 의존(P3 가 이어받는다)

| 의존 `[관찰]` | 영향 | P3 에서 할 일 |
|---|---|---|
| `localdb.quest_alts` 가 `tools/wowf_db/quest_alts.py` 를 파일 경로로 읽는다. 읽지 못하면 `OSError` 를 삼켜 빈 목록이 된다 | 설치 환경(3.2 가 `tools/wowf_db` 를 wheel 에서 뺀다)에서는 택일 퀘스트(`alt`)가 조용히 비어 나온다 | `quest_alts.py` 를 wheel 에 넣거나 그 결과를 DB 에 싣는 쪽을 정한다. 경로는 `wask_paths.wowf_db_dir()` 한 곳이다 |
| `game_mcp.py` 가 맨 위에서 `import api_catalog as ac` 한다. 3.2 는 `api_catalog.py` 를 wheel 에서 뺀다 | 설치 환경에서 `game_mcp` 자식이 시작하지 못해 **게임 호출이 통째로 꺼진다**(검사 없이 나가지 않는다). 요청 파일(`c<번호>.req.json`)을 쓰는 것은 `game_mcp` 뿐이고(평가 도구 `eval_quest_location.py` 는 wheel 에 들어가지 않는다) 쓰기 전에 `ac.is_allowed` 를 스스로 부른다(`GameServer._prepare`). `service.make_rpc` 는 `import api_catalog` 에 실패하면 `check=None` 으로 브리지를 만들지만(`rpc_bridge` 는 `check` 가 `None` 이면 검사를 건너뛴다) 그 앞에서 요청이 만들어지지 않는다. 자식이 시작하지 못할 때 `claude` CLI 가 MCP 도구 없이 답을 이어 가는지는 `[미검증]` | `api_catalog` 는 `wask/` 안에 있어 패키지에 들어간다(런타임 모듈로 분류, K3) |
| `api_catalog._load_ident_deny` 가 같은 폴더의 `api_deny_ident.json` 을 읽고, 없으면 오류 없이 빈 집합이 된다. 3.2 의 제외 목록은 이 파일을 적지 않았다 | `api_catalog.py` 만 싣고 이 파일을 빼면 식별 필드 거부 목록이 조용히 비어 있다. 개인정보 거부의 한 층(백엔드 `IDENT_DENY`, `api_catalog._load_ident_deny`)이 꺼진다. 카탈로그 `flags.identityFields` 검사(`api_catalog.is_allowed`)와 애드온 `RPC_DENY_IDENT` 는 남는다 | `api_deny_ident.json` 은 `wask/api_catalog.py` 와 같은 폴더에 있어 같이 들어간다(K3) |
| `service.query_report` 와 `dashboard_server` 의 `format=md` 경로가 호출할 때 `import report` 한다. 3.2 는 `report.py` 를 wheel 에서 뺀다 | 설치 환경에서 대시보드의 질의 리포트(`/api/query/<ID>/report`)가 import 실패로 오류가 난다. 서비스 시작과 질의 처리는 막히지 않는다 | `report.py` 를 wheel 에 넣는다(`report.py` 는 `qhistory`, `wask_paths` 만 쓴다) |
| `gen_rpc_deny.py` 는 런타임 모듈이 import 하지 않는다(`service.py` 의 설명 표에 이름만 있다) | 3.2 의 제외가 맞다. 이 도구가 만드는 `api_deny_ident.json` 은 위의 런타임 입력이다 | 없음 |
| 개발 수집기 `wask_dev.npc_names` 가 `tools/wowf_db/client_wdb.py` 를 읽는다 | 설치 환경에는 개발 패키지도 그 파일도 없다 | wheel 에 들어가지 않아 설치 환경의 서비스 import 와 무관하다(개발 체크아웃에서는 처음 쓸 때 읽는다, `_LazyModule`) |
| `local_mcp` 가 wowf.io 조회 캐시를 저장소 아래에 쓴다(5.2 표에 없던 항목) | 설치 환경에서 패키지 폴더에 쓰려 한다 | **`--wowf-io-cache` 인자로 쓰기 폴더를 받는다** |
| 서비스가 실행 중에 `local.sqlite` 에 쓰는가 | 4절의 `[미검증]` | **쓰지 않는다**: 런타임 코드의 `sqlite3.connect` 는 모두 `mode=ro` URI 다(`service.chain_counts`, `localdb`, `local_mcp`, `prefetch`, `grounding`, `collect`, `npc_names`, `iconstore`). 수집 사이드카는 DB 가 아니라 별도 JSON 이다 |

3.2 의 제외 목록(`report.py`, `gen_rpc_deny.py`. `api_catalog.py` 는 K3 에서 패키지 안으로 옮겨 제외가 아니다)은 위 줄에서 보듯 코드 의존과 맞지 않는다. P3 가 wheel 구성을 만들 때 이 목록을 코드 의존에 맞춰 다시 정한다. `InstalledRunTest` 는 `tools/wowf_ask` 를 통째로 복사하는 시험이라 `api_catalog.py`, `report.py`, `gen_rpc_deny.py` 도 패키지 사본에 들어간다. 3.2 의 wheel 구성을 재현하지 않으므로 이 의존들은 그 시험에 걸리지 않는다 `[관찰]`. wheel 구성을 만드는 P3 가 구성 시험을 더한다.

### 5.6 P2 의 결정과 설계 판단

- 개발 배치의 쓰기 위치는 바꾸지 않는다 `[설계 판단]`. 개발자가 위치를 옮기려면 `--data-dir` 를 준다. 쓰기 기본 위치를 `%LOCALAPPDATA%` 로 바꾸는 것은 개발 흐름(대시보드, 평가 도구, 이 PC 의 실행 중 서비스)을 건드리므로 하지 않았다.
- 설치 환경에서는 제목 수집(계약 27)과 NPC 이름 수집을 끈다(5.2 의 권고를 확정). 수집값은 DB 를 다시 만들 때만 쓰이고 DB 는 미리 빌드해 싣는다.
- 경로를 받을 수 없는 곳(실행기의 작업 폴더 등)만 `wask_paths.active()` 를 읽는다. 서비스가 시작할 때 `activate(paths)` 로 한 번 정하고, 정하지 않으면 개발 배치다. 숨은 전역이므로 쓰는 곳을 늘리지 않는다(지금은 `claude_runner.sandbox_dir` 하나).
- 개발 배치에서도 `--repo` 가 이 파일의 저장소와 다르면 데이터·위키·슬롯은 그 `--repo` 를 따르고, css 와 애드온 소스는 코드와 같이 오는 것이라 이 파일의 저장소를 따른다(`--repo` 의 의미는 그대로다).
- 답 캐시 epoch: 재료 파일(`wask/claude_runner.py`, `wask/local_mcp.py`, `wask/localdb.py`)의 바이트가 바뀌어 새 코드의 첫 실행에서 기존 답 캐시가 한 번 비워진다. 저장 전 후처리 함수 본문(`EPOCH_SERVICE_NAMES`)과 `CACHE_SCHEMA` 는 바꾸지 않았다. 새 모듈 `wask_paths.py` 는 `EPOCH_EXCLUDED` 에 있다(경로 계산뿐).

### 5.7 수용 기준 (P2)와 증거

| 수용 기준 | 증거 `[관찰]` |
|---|---|
| 개발 체크아웃 방식에서 기존 시험이 전부 통과한다 | 서비스는 기준선 2048건(실패 1건: `test_npc_absent.test_repository_json_strings_have_no_signal`)에서 새 시험 47건을 더한 2095건이고 같은 1건만 실패한다. 애드온 mock 3226/3226(애드온 영문 UI 를 병합한 main 96958e5 를 합친 뒤의 수), `tools/wowf_db` 335건 통과(데이터 팩 시험을 병합한 main 8c11deb 기준), 문서 시험(`test_site_sync`, `test_publish_pages`, `test_css_package` 103건, `build_site.py --check`) 통과. 기준선은 P2 이전 main `20b1970` 을 별도 워크트리에서 같은 DB 사본으로 쟀다. 전체 실행에서 `test_rpc.test_timeout_and_window_exhausted` 가 한 번 시간 초과로 실패했고 단독 재실행 3회는 통과한다(부하에 민감, 기준선 main 도 단독 통과) `[관찰]`. 개발 배치의 위치 시험 `test_wask_paths.DevLayoutTest` 와 실행 시험 `test_installed_layout.DevRunTest` |
| 설치 환경 방식으로 `--fake` 서비스를 돌렸을 때 읽기 전용 패키지 사본 아래 쓰기 0건 | `test_installed_layout.InstalledRunTest`: 코드와 읽기 자원을 임시 사본에 복사해 파일을 읽기 전용으로 만들고, 그 사본의 `python -m wask.service --fake --resource-dir … --data-dir …` 를 별도 프로세스로 돌린다(작업 폴더는 빈 폴더, 질의 3건. `data/db/local.sqlite` 가 있으면 그 스키마와 `meta` 표만 담은 작은 DB 를 `db/current/` 에 만들어 로컬 DB 를 켠 채로 돈다(이 시험은 DB 가 없으면 건너뜀으로 표시된다). `--no-local` 실행은 별도 시험(`test_fake_service_without_local_db`)이고 항상 돈다. 85MB 사본을 임시 폴더에 복사하지 않는다. 임시 루트는 환경 변수 `WASK_TEST_TMP` 가 있으면 그 아래다). 감사 훅이 쓰기 계열 호출(쓰기 모드 열기, mkdir, rename, remove, rmdir, truncate, chmod, utime, symlink, link, shutil 의 복사·이동·삭제, 읽기 전용 URI 가 아닌 `sqlite3.connect`)을 기록해 **사용자 데이터 폴더 밖 0건**(`sqlite3.connect` 는 위치와 무관하게 0건), 실행 전후 패키지 사본과 게임 폴더의 (경로, 크기, 수정 시각) 같음, 임시 루트에 `data/`·`dev/` 가 생기지 않음. 같은 실행에서 대시보드 `/`, `/static/wow.css`, `/static/app.js` 가 200 |
| 런타임 코드에서 `repo / "data"`, `HERE.parent.parent` 같은 직접 조합이 0건 | `test_path_sources`: AST 로 `X / "data"|"dev"|"css"|"wiki"|"docs"|"tools"|"wowf_db"`, `.parent.parent`, `.parents[n]`, `os.path.dirname(os.path.dirname(…))`, `os.path.join(…, "data"|…|"..")`, `"../../data"` 같은 `..` 구간을 품은 문자열, `LOCALAPPDATA`·`World of Warcraft` 문자열, 저장소 상대 argparse 기본값을 찾는다. 허용은 이유를 달아 두 단위로 둔다. 파일 단위: 경로 계층, 실행기의 마지막 기본값, 개발·평가 도구(`bench/`, `eval_*`, `eval_grounding/`, `gen_rpc_deny.py`, `dashboard/dev_mock.py`). 옵션 단위: `local_mcp.py` 의 `--db` 기본값과 `wiki_mcp.py` 의 `--wiki-dir` 기본값(직접 실행용. 그 파일의 다른 곳이나 다른 옵션은 걸린다). 허용 목록에서 더 이상 걸리지 않는 항목은 시험이 실패한다 |

변이 확인(원복함): 설치 환경 배치의 `cache` 를 `resource_dir` 아래로 바꾸면 쓰기 0건 시험이 실패하고, 개발 배치의 `cache` 파일 이름을 바꾸면 위치 시험 4건이 실패하고, 런타임 모듈에 `.parent.parent / "data"` 를 넣거나 `os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", …)` 를 넣으면 소스 검사가 실패하고, `local_mcp.py` 에 `/ "data"` 를 더하거나 `wiki_mcp.py` 에 다른 옵션의 저장소 상대 기본값을 더해도 실패하며(옵션 단위 허용), 설치 환경 실행의 서비스 코드에서 `os.chmod`, `os.utime`, `os.symlink`, `os.link`, 읽기 전용이 아닌 `sqlite3.connect` 를 부르면 실행 시험이 각각 그 호출을 위반으로 보고하며 실패한다(`mode=ro` 연결은 통과한다). 소스 검사에 `"../../data/x.json"` 문자열을 더해도 실패한다.

## 6. 애드온 배포

### 6.1 링크 대상과 플랫폼 경계 (C6 확정)

사용자 답(2026-12-06): "WowAsk는 설치 환경 폴더로 junction을 만들고 - windows/mac 모두 고려한 설계를 해야 합니다". `WowAsk` 는 설치 환경(패키지) 폴더를 가리키는 링크로 연결하고, 설계는 Windows 와 macOS 를 모두 고려한다.

연결은 257개다(`WowAsk` 하나와 슬롯 256개). 데이터 애드온(`WowfAskData`)은 배포하지 않으므로 연결하지 않는다(6.2절, 결정 9).

| 애드온 폴더 | 원본 위치 | 이유 |
|---|---|---|
| `WowAsk` | 설치 환경(패키지) 안의 애드온 폴더 | 읽기만 한다. 갱신하면 링크가 새 내용을 가리킨다 `[시험 PK 2.5]`(Windows junction) |
| `WowAskSlot001`~`256` | 사용자 데이터 폴더의 `slots\` | 서비스가 실행 중에 다시 쓴다 |

- 애드온 파일을 사용자 데이터 폴더에 복사해 그곳을 가리키는 방식은 쓰지 않는다. 게임이 애드온 파일을 연 채로 있을 때 갱신이 막히는지는 `[미검증]` 이고, 9절의 갱신은 게임이 꺼진 상태를 전제로 한다.
- `uv tool uninstall` 만 하면 대상 없는 junction 이 남는다 `[시험]`. 그래서 제거는 `wask uninstall` 을 먼저 실행하게 안내하고, `wask doctor` 가 끊긴 링크를 찾아 알려 준다.
- 게임 폴더에 쓰는 것은 이 링크뿐이고, **사용자가 `wask install` 을 직접 실행했을 때만** 만든다. 창이나 트레이가 스스로 만들지 않는다(Q10 으로 확정, 36의 1.4절).
- **만들 때는 덮어쓰지 않는다**(`wask/addon_link.py`의 `plan_install`). 이미 같은 대상의 링크가 있으면 건너뛴다. 다른 대상의 링크나 연결이 아닌 폴더·파일이 있으면 그 이름과 대상을 보이고, 아무것도 만들지 않은 채 멈춘다(겹침 검사는 데이터를 풀기 전에 끝난다). 예외 두 가지: (1) 링크가 아닌 `WowAsk` 폴더에 `WowAsk.toc` 가 있으면 CurseForge 등 다른 방법으로 설치된 애드온이라 그대로 두고 슬롯 연결만 만든다(CurseForge 로 받은 사용자가 슬롯을 얻는 길이다. 이 폴더의 애드온 버전이 서비스와 다르면 6.2 의 표시 차이가 생길 수 있다 `[미검증]`). (2) 연결 기록에 있는 우리 연결이 같은 대상을 그대로 가리키지만 원본이 옮겨진 경우(패키지 폴더가 바뀜)는 링크만 지우고 다시 연결한다.
- **연결 기록** `<쓰기 루트>\addon-links.json`: `{schema, tool, version, variant, addons, links: [{name, target}]}`. 쓰기 루트 바로 아래에 두는 이유: 슬롯과 같은 위치라 `--data-dir` 로 설치 위치를 옮기면 기록도 함께 옮겨가고, 쓰기 루트마다 기록이 따로라 설치마다 자기 연결만 안다. 임시 파일에 쓴 뒤 교체한다. 만들었거나 이미 같은 대상으로 있던 연결을 적는다(이미 같은 대상으로 있던 것은 우리가 만들 것과 같으므로 기록에 넣는다). 링크가 아닌 `WowAsk` 폴더는 적지 않는다. 기록의 `addons` 는 설치 때 확인한 AddOns 폴더이고, 그 부모의 부모가 다음 실행의 `저장된 게임 폴더`(7절 2번)다. 바로가기를 만들었으면 같은 파일에 `shortcuts` 항목이 더해진다: `{icon, files: [{kind, path, folder, target}]}`(`kind` 는 `desktop` 또는 `programs`, `folder` 는 만들 때 셸 API 가 알려 준 폴더, `target` 은 `waskw.exe`. macOS 는 `desktop` 하나이고 `target` 은 `waskw`, 8절). `shortcuts` 항목이 없는 기록(바로가기를 만들지 않은 설치)도 그대로 읽힌다. 연결과 바로가기가 모두 비면 기록 파일을 지운다.
- **제거 경계**(`plan_uninstall`): 연결 기록에 있는 이름만 본다. 그 이름이 `WowAsk` 또는 `WowAskSlot001`~`256` 이어야 하고(기록이 손으로 바뀌어도 경로를 만들지 않는다), 지금 AddOns 의 그 이름이 링크이며, 지금 대상이 기록한 대상과 같고, 그 대상이 이 설치의 패키지 애드온 폴더(`WowAsk`) 또는 `<슬롯 루트>\<이름>`(슬롯)과 **정확히 같을 때** 링크 자체만 지운다(`os.rmdir` 이 junction 만 지운다). 기록에 없는 이름, 연결이 아닌 폴더·파일, 남의 대상, 형제 접두 이름(`WowAskSlot0010`, `WowAsk-dev`, `WowAskDevSlot001`)은 건드리지 않는다. 지운 것과 이미 없던 것은 기록에서 빼고, 건너뛴 것은 기록에 남긴다. 기록이 없으면 지우지 않는다(같은 대상의 연결이 있어도). 패키지 폴더가 옮겨진 뒤에는 `wask install` 이 우리 연결을 다시 연결하고, 그다음 `wask uninstall` 이 지운다.
- **점검**(`wask doctor`, 읽기만): 정식 변형이면 연결 257개를 각각 `ok`(원본을 가리킴), `missing`, `broken`(끊긴 연결), `wrong`(다른 곳을 가리키거나 연결이 아님), `external`(링크가 아닌 `WowAsk` 폴더)로 센다. 끊긴 것이 있으면 실패(종료 코드 1), 일부만 있거나 다른 곳을 가리키는 것이 있으면 경고, 모두 있으면 정상이다. 설치 환경이면 `연결 기록` 줄이 따로 있어 기록과 연결의 불일치(기록에는 있으나 연결이 없거나 다른 것, 연결은 있으나 기록에 없는 것, 기록 없음, 기록 손상)를 경고로 알리고, `바로가기` 줄이 바로가기와 아이콘의 상태를 알린다(8절). 체크아웃에서 `--variant prod` 로 점검하면 기록이 없어도 원본 경로(`dev/WowAsk`, `dev/WowAskSlots`)와 대조한다. dev 변형은 `WowAsk-dev` 폴더와 TOC 만 본다.

**플랫폼 경계 `[설계 판단]`.** OS 에 묶인 동작은 한 모듈(예: `wask/platform/`)의 인터페이스 뒤에 두고 Windows 구현과 macOS 구현을 나란히 붙인다(docs/22 5.5 는 OS 코드를 `platform/{windows,unix}` 한 곳에 모으는 방향을 적는다). 나머지 코드는 인터페이스만 부른다.

| 경계 | Windows | macOS |
|---|---|---|
| 애드온 링크 | 디렉터리 junction(관리자 권한 불필요) `[시험 PK 2.5]` | 심볼릭 링크(`addon_link.make_link`). 클라이언트가 링크된 애드온 폴더를 읽는지, 패키지 갱신 뒤 유지되는지 `[미검증]` |
| 게임 클라이언트 경로와 실행 확인 | 기본 경로(5.3 의 `DEFAULT_GAME_ROOT`), `Wow.exe` 실행 확인 | `ps -ax -o comm=` 의 줄마다 마지막 경로 이름이 `Wow`, `Wow.exe`, `World of Warcraft` 중 하나면 실행 중으로 본다. 이 이름들은 `[미검증]` 이다. 기본 경로는 Windows 경로 그대로라 `--game-root` 나 `WOWF_GAME_ROOT` 로 준다. 클라이언트 경로와 포에버 클라이언트의 mac 제공 여부 `[미검증]` |
| 사용자 데이터 폴더(슬롯, DB, 설정, 로그) | `%LOCALAPPDATA%\wask\` | `$HOME/Library/Application Support/wask/`. 개발 체크아웃의 빈 작업 폴더는 `$TMPDIR`(없으면 `/tmp`) 아래 |
| 바로가기와 아이콘(C8) | `.lnk`(PowerShell `WScript.Shell` COM), `.ico` | 바탕화면의 `와스크.command` 하나(8절). Finder 에서 열 때의 모양 `[미검증]` |
| 트레이(C9) | pystray, Windows 트레이 | pystray 는 macOS 메뉴 막대를 지원한다고 알려져 있다 `[인용 PK 5]`. 실제 Mac 의 메뉴 막대 표시, 메인 스레드 요구와 11.1 의 프로세스 모델이 맞는지 `[미검증]` |
| 창 | pywebview + WebView2, 폴백 `msedge --app` | pywebview(WebKit, WebView2 확인은 건너뛴다). 폴백은 `/Applications`·`~/Applications` 의 Chrome, Edge, Chromium 을 `--app` 창으로, 그다음 기본 브라우저. 실제 창 `[미검증]` |
| 창 단일 인스턴스, 오류 상자 | 이름 있는 뮤텍스와 기존 창 앞으로 가져오기, `MessageBoxW` | 사용자 임시 폴더의 잠금 파일에 `flock`. 기존 창을 앞으로 가져오지 못하고(두 번째 실행은 3초 기다린 뒤 "이미 실행 중" 안내로 끝난다) 오류는 상자 없이 로그에만 남는다(`wask app` 으로 콘솔에서 띄웠으면 콘솔에도). 창 포커스 `[미검증]` |
| 실험 경로 자격 증명(C17) | DPAPI 암호화 파일 | Keychain 후보(36b 10.1) `[미검증]` |
| 프로세스 트리 정리, 갱신 헬퍼 | Job Object, PowerShell 헬퍼(9절) | 서비스는 새 세션(`start_new_session`)으로 띄운다. `taskkill` 이 없어 트레이 `종료` 는 창에 닫기 요청을 보내지 못하고, 띄운 창 프로세스를 기다린 뒤 끝낸다. 종료 요청에 응하지 않는 서비스는 정체를 확인하지 못해 끝내지 않는다. 갱신 헬퍼 `[미검증]` |

- 이 표에서 Windows 열은 베타의 구현 대상이고, macOS 열은 인터페이스가 그 구현을 막지 않는지 보는 설계 기준이다. **베타의 구현·시험은 Windows 만이다**(Q9, 사용자가 "Windows만(권고)"로 확정). macOS 는 인터페이스가 막지 않는지만 본다. 1.4절의 "macOS 후순위" 정책은 그대로다.
- C8(`.lnk` 의 PowerShell COM), C17(DPAPI), Job Object, PowerShell 헬퍼는 Windows 전용이다.

#### 6.1.1 macOS 호스트 (2026-12-08)

macOS 호스트를 구현했다. 확인 수단은 GitHub Actions `macos-latest` 의 wheel 빌드·설치와 단위 시험(`.github/workflows/macos.yml`)이다. 실제 Mac 의 WoW 클라이언트로는 보지 않았다.

- 경계 모듈은 `wask/host.py` 하나다. 위 문단의 `wask/platform/` 패키지나 OS 별 클래스 계층이 아니라, `Host(id, platform)` 값 하나와 `host_for()` 가 OS 를 한 번 가르고 사용자 데이터·빈 작업 폴더의 기준, 게임 실행 확인, 창 모드 브라우저 찾기와 명령줄, 오류 상자, 자식 프로세스 생성 인자, 폴더 열기를 맡는다. 디렉터리 링크는 `addon_link`, 바로가기 모양은 `shortcuts.launcher`, 창 잠금은 `app_lock.native_api` 가 그 값으로 고른다.
- macOS 에서 Windows 의 프로세스 생성 플래그(`creationflags`)를 주면 `subprocess` 가 `ValueError` 를 낸다. `Host.popen_kwargs` 가 플래그를 빼고 새 프로세스 그룹은 `start_new_session` 으로 바꾼다(서비스 시작, 트레이의 창 시작과 `taskkill` 호출).
- `pywebview`·`pystray` 의 의존 조건에 macOS 를 넣었다. macOS 에서는 pyobjc 계열(MIT)이 따라온다. 직접 선언하지 않는다(10.1, 10.2).
- `[미검증]`: 실제 Mac 의 메뉴 막대와 창, WoW 클라이언트가 심볼릭 링크로 연결한 애드온 폴더를 읽는지, Mac 클라이언트의 실행 파일 이름, 기존 창 포커스, 기본 게임 경로.

### 6.2 데이터 애드온을 배포하지 않는다 (결정 9)

**사용자 결정 2026-12-05**: 데이터 애드온(`WowfAskData`, `Data_*.lua`)을 배포하지 않는다. 출처 줄은 서비스가 DB 출처 필드로 올려 보내 표시한다. 인게임 라이선스 탭의 전문 위치는 저장소 경로로 표기한다. 갱신 직후 저장된 대화 기록의 일시적 표시 저하를 받아들인다.

데이터 고지와 라이선스 사본은 저장소 루트 `licenses/` 에 있다. 게임 AddOns 에는 연결하지 않는다.

구현(동작의 정본은 docs/11 13.2·19.4, docs/14 5절):

| 항목 | 구현 |
|---|---|
| 데이터 애드온 | 연결하지 않는다. 애드온 폴더 안에는 입력줄 이름 추천용 이름표 `Data/Names_*.lua` 만 있다. 서비스와 같은 로컬 DB(없으면 데이터 팩)에서 `tools/gen_name_index.py` 가 뽑는 빌드 산출물이고 git 이 추적하지 않는다. zip 빌드·dev 배포가 만들어 넣는다(계약 51절) |
| 로컬 DB 값의 전달 | 서비스가 슬롯 refs 를 만드는 한 지점 `_slot_refs`(게임용 필터 + `_addon_fields`)에서 빈칸을 채운다. 답 줄 먼저 쓰기(`_on_lines`), `_finish`, 누적 답, 진행 레코드의 사실 버튼이 모두 이 지점을 지난다 |
| 한국어 이름 | 순서: `ko` → 이름 사전 → 클라이언트 API → `lk`(서비스가 채운 로컬 한국어) → 영어 |
| NPC 좌표 | 서비스가 참조에 좌표 묶음을 채운다 |
| 퀘스트 시작 NPC, 택일 퀘스트 | 참조의 `st`, `alt`(같은 목표의 택일만, 생성기와 같은 판정 `tools/wowf_db/quest_alts.py`) |
| 출처 줄 `자료: …` | 서비스가 DB 필드(이름: 행의 `ko_source`·`origin`·퀘스트 제목 사이드카, 좌표: `locations.origin`, 원천 이름과 버전: `meta`)로 `ds`/`dx` 를 싣고, 애드온이 그 값으로 말풍선 메타 아래와 버튼 툴팁 끝에 표시한다 |
| HELLO | `caps` 에 `db` 항목이 없다. 애드온 빌드 리비전 `bld` 를 보내고 서비스는 `/api/state` 의 `game.addon_build` 로 보인다 |
| 인게임 라이선스 탭의 전문 위치 | `licenses/…` 를 "전문 위치(저장소 경로, 게임 폴더에는 없음)" 로 표기한다 |
| 연결 | `install.ps1` 은 257개(`WowAsk`, 슬롯 256)를 만들고, `uninstall.ps1` 은 AddOns 에 `WowfAskData` 연결이 남아 있으면 그것도 지운다 |
| 개발 전용 NPC 이름 수집의 후보 | `dev/WowAskDevTools/NpcNames.lua` 는 로컬 표(`A.LocalDB`)에서 후보를 고르는데 그 표가 없어 id 를 주지 않으면 후보가 빈 목록이다(가드로 오류는 없다). 후보의 원천은 개발 쪽에서 따로 둔다. 배포와 무관하다 |

사실:

- NAMES 프레임은 애드온에서 서비스로 가는 단방향이다. 애드온이 클라이언트 API 로 새로 확인한 이름만 보낸다. 서비스가 채운 `lk` 는 보내지 않는다.
- 게임 API 로는 이름만 일부 얻을 수 있고(캐시에 있을 때), 임의 NPC 의 위치, 퀘스트의 시작 NPC, 택일 관계는 얻을 수 없다 `[미검증]`.
- `wask/claude_runner.py`, `wask/local_mcp.py`, `wask/categories.py` 는 이 동작과 무관하고 접두 해시가 같다.
- 배포에서 데이터 파일 2,868,134바이트가 빠지고, 접속 때 데이터 표를 올리지 않는다.
- 슬롯 레코드가 커진다: 합성 표본에서 평균 +34~68%, 누적 답 3개 × 참조 16개가 최대 19,433B(상한 24,576B 의 79%). 상한을 넘을 때의 절단 순서는 docs/11 19.4.

알려진 동작(결정 9 에 포함):

| 동작 | 처리 |
|---|---|
| 웨이포인트 좌표가 소수 첫째 자리다(지도 폭의 0.05% 이하) | 받아들인다 |
| refs 밖의 id(택일 줄 등)는 이번 세션에 refs 로 받은 이름(`lk`)만 쓴다 | 받아들인다 |
| 출처 필드가 없는 대화 기록은 영어 이름·시작 NPC 없음·택일 없음·자료 줄 없음으로 보인다 | 받아들인다 |
| 서비스와 애드온의 버전이 다르면 이름·시작 NPC·택일·자료 줄 표시가 빠진다 | 코드와 애드온을 같은 wheel 로 배포해 버전을 맞춘다(3.2절). 애드온 빌드는 설정 > 정보 탭과 `game.addon_build` 로 확인한다 |

## 7. `wask` 명령

| 명령 | 하는 일 |
|---|---|
| `wask install` | 아래 절차(끝에서 서비스를 한 번 시작한다) |
| `wask uninstall` | 연결 기록(6.1)에 있는 AddOns 연결과 바로가기(8절)와 아이콘만 지운다. 게임이 실행 중이면 멈춘다. `--dry-run`, `--yes`, `--game-root`. 사용자 데이터 폴더의 데이터와 슬롯은 지우지 않는다(데이터를 지우는 옵션은 없다). 끝에 `uv tool uninstall wow-ask` 를 안내한다(실행 중인 환경이 자신을 지울 수 없다) |
| `wask doctor` | 읽기 전용 점검: 프로그램·데이터 버전과 스키마, 풀린 DB, 슬롯, 게임 API 사전, 애드온 연결 257개(끊긴 것, 다른 곳을 가리키는 것, 일부만 있는 것)와 연결 기록의 일치, 바로가기와 아이콘(8절), 포트, 벤더 CLI 설치 여부. 문제마다 고치는 명령을 보여 준다 |
| `wask update` | 9절(설계) |
| `wask serve` | 콘솔에서 서비스를 실행한다(진단용. 지금의 `service.py` 옵션을 그대로 받고, `--variant prod|dev` 로 정식 `WowAskService` 와 dev `WowAskService-dev` 를 고른다. 14.8) |
| `wask app` | 서비스가 떠 있는지 확인하고(없으면 창 없는 분리 프로세스로 시작) 대시보드를 앱 창으로 연다. 창은 하나만 열린다. `--backend`, `--no-window`, `--wait`, `-- 서비스 옵션`(10절) |
| `waskw` | 콘솔 창 없는 같은 동작(`[project.gui-scripts]`, `wask.cli:main_gui`). 기본 동작은 트레이 프로세스다(11절) |

`wask install` 절차(정식 변형, 설치 환경. `wask/cli.py` 의 `cmd_install` 과 `wask/addon_link.py`):

1. `Wow.exe` 가 실행 중이면 멈춘다(종료 코드 2). `tasklist` 출력을 바이트로 받아 줄 머리의 이미지 이름(ASCII)만 찾는다(콘솔 코드 페이지 cp949 를 해석하지 않는다). 실행 여부를 확인하지 못해도(`tasklist` 가 없거나, 종료 코드가 0 이 아니거나, 15초 안에 끝나지 않거나, 출력이 비어 있을 때) 멈춘다(실행 안 함으로 보지 않는다). `--dry-run` 은 알리기만 하고 계속한다.
2. AddOns 폴더를 찾는다: `--game-root` → 연결 기록에 적힌 값(설치 때 확인한 게임 폴더. 설정 파일이 생기기 전의 `저장된 값` 자리) → 환경 변수 `WOWF_GAME_ROOT` → 기본 경로(5.3). 게임 루트 아래 `Interface\AddOns` 가 폴더로 있어야 하고(루트로 `Interface\AddOns` 자체를 줘도 받는다), 없으면 오류와 `--game-root` 안내로 끝난다(종료 코드 2). 드라이브를 뒤지거나 레지스트리를 읽지 않는다.
3. 연결 기록이 있고 그 AddOns 폴더가 아직 있는데 이번에 찾은 AddOns 폴더가 그것과 다르면(다른 `--game-root`) 이전 연결이 기록에서 빠져 남지 않도록 `wask uninstall` 을 먼저 하라고 알리고 멈춘다(종료 코드 1, `--dry-run` 도 같다). 연결 257개의 상태를 읽어 계획을 세운다(읽기만 한다). 겹치는 것(다른 대상의 링크, 연결이 아닌 폴더·파일)이 하나라도 있으면 그 이름과 대상을 보이고 **아무것도 만들거나 풀지 않고** 멈춘다(종료 코드 1). 할 일을 보이고 `[y/N]` 로 묻는다(`--yes` 는 건너뜀, 입력이 없으면 아니오). 예외: 링크가 아닌 `WowAsk` 폴더에 `WowAsk.toc` 가 있으면 CurseForge 로 설치된 애드온이므로 겹침으로 보지 않고 그대로 둔 채 슬롯 256개만 연결한다(`wask uninstall` 도 그 폴더를 지우지 않는다). 연결 기록에 있는 우리 연결의 원본이 옮겨졌으면 그 링크만 지우고 다시 연결한다. 기록에 없는 남의 링크는 어느 경우에도 건드리지 않는다.
연결 계획 다음에 바로가기 계획을 세운다(읽기만 한다. 8절): 창 시작 파일 `waskw.exe` 가 있으면 바탕화면과 시작 메뉴 위치를 셸 API 로 얻고 각 위치의 `와스크.lnk` 상태(새로, 이미 같은 대상, 대상이 옮겨져 다시 만듦, 건드리지 않음)를 보인다. 창 시작 파일이 없으면 "창 시작 파일(waskw.exe)이 없어 바로가기를 만들지 않습니다(이 판에는 앱 창이 없습니다)" 라고 알리고 바로가기 단계를 건너뛴다. `--no-shortcuts` 이거나 위치를 얻지 못해도 건너뛴다(연결과 데이터는 그대로 진행한다).
`--dry-run` 은 여기서 끝나고 게임 폴더, 데이터 폴더, 바탕화면, 시작 메뉴에 아무것도 쓰지 않는다.
4. 연결 질문(`[y/N]`) 다음에, 만들 바로가기가 있으면 `[Y/n]`(기본 예)로 한 번 더 묻는다(`--yes` 는 묻지 않고 만든다. 아니오이거나 입력이 없으면 바로가기만 건너뛰고 설치는 계속한다. 이미 같은 대상으로 있는 것만 있으면 묻지 않고 기록에만 넣는다).
5. 데이터를 풀고(4절) 슬롯 256개를 만든다(`python -m wask.slots init` 과 같다).
6. junction 을 만든다(`_winapi.CreateJunction`, 관리자 권한 불필요). 같은 대상이면 건너뛰고, 다른 것이 있으면 덮어쓰지 않는다. 만든 만큼 연결 기록에 쓴다(중간에 실패하거나 Ctrl+C 로 멈춰도 만든 것은 기록되어 `wask uninstall` 이 지운다. Ctrl+C 의 종료 코드는 130). 기록에 있던 `WowAsk` 가 그사이 링크가 아닌 폴더(CurseForge 등)로 바뀌었으면 폴더는 두고 기록에서만 뺀다.
7. 연결이 모두 끝났으면 바로가기를 만든다(8절): 만들기 전에 기록부터 쓰고, `.ico` 를 복사하고, `.lnk` 를 만든 뒤 대상을 다시 읽어 확인한 것만 남긴 기록을 쓴다. 실패하거나 Ctrl+C 로 멈춰도 그때까지 만든 것은 기록돼 있다. 연결이 실패하거나 멈췄으면 바로가기는 만들지 않는다.
8. 서비스를 한 번 시작한다(정식 변형, 설치 환경만). 연결이 끝난 뒤에는 바로가기 단계의 결과와 상관없이 시작한다: 바로가기 단계가 실패해 종료 코드가 1 이어도 연결은 끝났고 서비스는 사용자에게 도움이 되므로 시작한다(바로가기 단계를 Ctrl+C 로 멈추면 130 으로 끝나 시작하지 않는다). 연결과 바로가기 기록이 끝난 뒤, `service.json` 으로 이미 떠 있는 서비스가 있으면 건너뛰고(그 사실과 pid 를 알린다), 없으면 10절의 `ensure_service` 를 그대로 불러(`spawn_service`: `CREATE_NO_WINDOW` 분리 프로세스, 새 분리 실행 코드는 없다) 최대 30초(`INSTALL_START_WAIT_S`) 기다리고 대시보드 주소와 `service.log` 경로를 알린다. 서비스에는 연결한 AddOns 의 게임 폴더(`--game-root`)와 명시한 `--resource-dir`·`--data-dir`·`--variant` 를 넘긴다. 경로 값은 `os.path.abspath` 로 절대 경로로 바꿔 넘긴다(`cli._service_forward`. 서비스의 작업 폴더는 사용자 데이터 폴더라 상대 경로를 그대로 주면 `--data-dir user` 가 `user\user` 가 된다. `wask app`·`waskw` 가 시작하는 서비스의 인자도 같다). 설치가 띄운 서비스의 `service.log` 시작 표시줄은 `--- wask install 이 서비스를 시작합니다 ---` 이고 `wask app` 이 띄우면 `wask app` 이다(10절의 "이번 시작" 찾기는 두 경우 모두 `이 서비스를 시작합니다` 로 찾는다). `--dry-run`(8 앞에서 끝남), `--no-start`, dev 변형, 연결이 취소·실패·중단된 경우에는 시작하지 않는다. 시작하지 못해도 설치는 되돌리지 않는다: 설치는 끝났다는 사실 문장, `service.log` 경로, 그 로그의 마지막 줄(최대 2줄, 10절 `표준 입출력과 로그`)만 알리고 종료 코드는 위의 규칙을 그대로 따른다(시작 실패만으로 1 이 되지 않는다). 30초 안에 준비되지 않았을 때(`app.ServiceTimeout`)는 서비스가 죽은 것이 아니라 아직 뜨는 중일 수 있으므로 "아직 준비되지 않았습니다"로 알리고, `wask serve` 는 뜨는 중인 서비스와 겹쳐 종료 코드 3 이 되므로 안내하지 않는다. 시작을 기다리다 Ctrl+C 를 누르면 130 이다(연결은 이미 기록돼 있다). 개발 체크아웃의 `wask install` 은 안내만 하고 아무것도 하지 않으며 종료 코드 2 로 끝난다.
9. 결과와 다음 할 일(게임에서 애드온 확인, `wask doctor`, 창 열기(`waskw`). 서비스가 끝났거나 `--no-start` 였다면 `wask serve` 안내, 제한 시간을 넘겼다면 `wask doctor` 로 상태를 보고 잠시 뒤 실제로 만들어진 바로가기를 실행하라는 안내: 바탕화면 바로가기가 있으면 "바탕화면의 와스크 아이콘(또는 `waskw`)", 시작 메뉴만 있으면 "시작 메뉴의 와스크(또는 `waskw`)", 바로가기를 만들지 않았거나(`--no-shortcuts`, 질문에 아니오, 실패, `waskw.exe` 없음) 없으면 `waskw` 만)을 보여 준다.

`[미검증]` 설치가 시작한 서비스는 트레이 없이 떠 있어(끄는 길은 작업 관리자에서 명령줄이 `-m wask serve` 인 `python.exe` 프로세스 종료, 또는 `waskw` 를 실행해 트레이의 `종료`. `WowAskService` 는 프로세스 이름이 아니라 그 프로세스의 숨은 콘솔 제목이다) 그 상태로 `uv tool upgrade wow-ask`·`uv tool uninstall wow-ask` 를 하면 Windows 가 실행 중인 `python.exe` 를 잡고 있어 갱신·제거가 막힐 수 있다. 이 PC 에서 시험하지 않았다. `wask uninstall` 은 서비스를 끄지 않는다.

`[관찰]` 상대 경로로 설치하면(`--game-root`, `--resource-dir`, `--data-dir`) `addon-links.json` 의 AddOns 폴더와 링크 대상에도 상대 경로가 기록된다(`addon_link.find_addons`, `save_marker` 가 절대화하지 않는다). 다른 작업 폴더에서 `wask uninstall` 을 하면 기록한 연결을 찾지 못할 수 있다 `[미검증]`. 서비스에 넘기는 옵션 값만 절대 경로로 바꾼다(8단계).

`wask uninstall` 도 같은 경우(기록에 있는 `WowAsk` 가 링크가 아닌 폴더로 바뀜)에 폴더를 지우지 않고 기록에서만 뺀다. 패키지 폴더를 옮겼으면 `wask install` 로 다시 연결한 뒤 `wask uninstall`, 그다음 `uv tool uninstall wow-ask` 순서로 한다.

옵션: `--yes`, `--dry-run`, `--no-shortcuts`, `--no-start`, `--game-root`, `--resource-dir`, `--data-dir`, `--variant`. 정식 변형만 AddOns 연결과 바로가기를 만든다: `--variant dev` 는 데이터와 슬롯만 만들고 `WowAsk-dev` 는 `tools/addon_deploy.py`(14.4)에 맡긴다(dev 변형의 바로가기는 없다). 종료 코드: 0 정상(`--dry-run`, 바로가기를 만들지 않은 경우 포함), 1 겹치는 것이 있어 멈춤·기록과 다른 AddOns 폴더·취소·실패(바로가기를 만들다 실패한 경우 포함), 130 Ctrl+C, 2 게임 실행 중·AddOns 폴더 없음·개발 체크아웃(안내만 하고 아무것도 하지 않는다).

`wask uninstall` 은 연결 기록의 연결을 지운 다음 같은 기록의 바로가기와 아이콘을 지운다(8절). 확인 질문은 하나이고(`[y/N]`, `--yes` 는 건너뜀) 바로가기가 있으면 문구에 개수가 들어간다. 종료 코드: 0 정상(`--dry-run`, 지울 것 없음 포함), 1 취소·연결이나 바로가기를 지우지 못한 것이 있음·기록 손상, 2 게임 실행 중(연결과 바로가기 모두 지우지 않는다)·`--game-root` 경로 오류·개발 체크아웃·AddOns 폴더가 없고 지울 바로가기도 없음. 바로가기 하나가 실패해도(읽기 전용 속성 등. 속성을 풀어서 지우지 않는다) 나머지를 계속 지우고, 지우지 못한 것만 기록에 남기고 1 로 끝난다.

AddOns 폴더가 없을 때(게임을 지웠거나 옮김): 기록에 바로가기가 있고 `--game-root` 를 주지 않았으면(기록의 AddOns 폴더를 쓸 때) 연결은 "지울 것이 없음"으로 알리고 연결 기록은 그대로 두며(게임 폴더를 옮긴 것이면 `--game-root` 로 다시 실행해 지운다), 바로가기와 아이콘은 지우고 0 으로 끝난다. 잘못 준 `--game-root` 로 연결 기록이 빠지지 않도록, `--game-root` 를 줬는데 폴더가 없으면 아무것도 하지 않고 2 로 끝난다. 지울 바로가기가 기록에 없으면 2 다.

`uv tool install` 직후에는 `wask` 가 PATH 에 없을 수 있다 `[시험 PK 1.3]`. 설치 안내에 `uv tool update-shell` 과 "새 터미널 열기"를 넣는다.

## 8. 바로가기와 아이콘 (C8 확정, 권고대로. 구현: `wask/shortcuts.py`)

`wask install`(7절)은 연결 257개를 만든 뒤 바탕화면과 시작 메뉴에 바로가기 `와스크`(`와스크.lnk`)를 만들고 아이콘을 사용자 데이터 폴더에 복사한다. 정식 변형만 만든다(`--variant dev` 는 바로가기가 없다). 아래 표는 Windows 의 동작이고, macOS 는 표 아래 "macOS" 문단이다. 그 밖의 OS 는 만들지 않는다.

| 항목 | 동작 | 근거 |
|---|---|---|
| `.ico` 원본 | 아이콘 생성기 `tools/brand/make_icons.py` 가 도형 정의에서 SVG, PNG, TGA, ICO 를 직접 그린다(SVG 를 읽어 변환하는 것이 아니다). `.ico` 는 16, 24, 32, 48, 64, 128, 256 의 7크기를 PNG 로 담고, 결과를 `docs/brand/wask.ico` 와 대시보드 폴더 `tools/wowf_ask/dashboard/wask.ico` 에 커밋한다(대시보드 폴더의 사본이 wheel 의 `wask/resources/dashboard/wask.ico` 로 실린다. 다른 SVG 사본과 같은 방식). 만들려면 Pillow 가 필요하고 없으면 생성기가 건너뛴다 | `[관찰 make_icons.py]`, `[시험 PK 6]`. `.gitignore` 는 `*.png` 만 막는다 `[관찰]` |
| 검사 | `test_brand_ico.py`: 두 사본이 같고 7크기를 RGBA PNG 로 담았는지 컨테이너를 직접 읽어 확인하고, Pillow 가 있으면 생성기를 다시 돌려 크기별 그림이 커밋된 것과 같은지 본다 | |
| 바로가기가 쓰는 아이콘 경로 | 설치 때 패키지의 `.ico` 를 사용자 데이터 폴더(`Paths.write_root`)의 `wask.ico` 로 복사하고(임시 파일에 쓴 뒤 교체, 같은 내용이면 쓰지 않는다. 연결이나 폴더가 그 이름을 차지하면 복사하지 않고 실패) 그 경로를 바로가기에 준다 | 패키지 폴더의 파일은 갱신 때 교체된다. uv 시작 파일에는 아이콘 리소스가 없을 것이다 `[추정 PK 6]` |
| `.lnk` 만들기 | PowerShell 의 `WScript.Shell` COM(Windows PowerShell 5.1, 시스템 폴더의 것을 직접 지정). 대상은 `waskw.exe`, 작업 폴더는 사용자 데이터 폴더, 설명은 한 줄. 스크립트는 한 줄이고 값은 환경 변수로 받고 결과는 base64 로 받는다(콘솔 코드 페이지와 한글 경로 문제를 피한다). 실행 정책 우회 옵션이나 인코딩한 명령은 쓰지 않는다. 자식 프로세스를 띄우는 곳은 `shortcuts._ps` 한 곳이고, PowerShell 은 `wask install`·`uninstall` 만 부른다(`wask doctor` 는 `wask.shortcuts` 를 가져와 파일만 보고, 서비스 실행 경로는 `wask.shortcuts` 를 가져오지 않는다) | `[시험 PK 6]`. 새 의존이 없다 |
| 대상 `waskw.exe` | 실행 중인 인터프리터와 같은 폴더(uv 도구 환경의 `Scripts`, `wask.exe` 가 있는 곳)에서 찾는 함수 하나(`shortcuts.window_exe`)다. 없으면 바로가기를 만들지 않고 "창 시작 파일(waskw.exe)이 없어 바로가기를 만들지 않습니다(이 판에는 앱 창이 없습니다)" 라고 알린다(묻지도 않는다) | 창 시작 파일은 P4b 가 만든다 |
| 위치 | 바탕화면과 시작 메뉴 프로그램 폴더를 셸 API(`[Environment]::GetFolderPath('Desktop'/'Programs')`)로 얻는다(바탕화면이 OneDrive 로 옮겨져 있을 수 있다). 시작 메뉴는 프로그램 폴더 바로 아래에 둔다. 폴더가 없거나 얻지 못하면 바로가기만 건너뛴다 | `[인용 PK 6]` |
| 덮어쓰기 | 같은 이름의 것이 있으면 (1) 지금 대상이 `waskw.exe` 와 같으면 건너뛰고(같음, 기록에는 넣는다), (2) 연결 기록에 있는 우리 것이고 지금 대상이 기록한 대상과 같으면(건드리지 않은 것) 다시 만들고, (3) 그 밖에는 남의 것(다른 대상의 바로가기, 바로가기가 아닌 파일, 폴더, 연결)으로 보고 그 위치만 건드리지 않는다. 다른 위치는 계속 만든다 | 연결 만들기와 같은 원칙(6.1) |
| 질문 | 연결 질문 다음에 `[Y/n]`(기본 예). `--yes` 는 묻지 않고 만들고, `--no-shortcuts` 는 묻지 않고 건너뛰고, `--dry-run` 은 위치와 상태만 보이고 쓰지 않는다. 아니오나 입력 없음은 바로가기만 건너뛴다 | C8 확정 |
| 연결 기록 | 바로가기마다 `{kind, path, folder, target}` 과 아이콘 경로를 연결 기록(6.1)의 `shortcuts` 에 쓴다. 만들기 전에 먼저 기록하고 만든 뒤 대상을 읽어 확인한 것만 남긴다 | |
| 제거 | `wask uninstall` 이 기록에 있는 바로가기만 지운다. 조건: 이름이 정확히 `와스크.lnk`, 종류가 `desktop`·`programs`, 위치가 기록한 폴더 바로 아래, 지금 연결이 아닌 보통 파일, 지금 대상이 기록한 대상과 같다(PowerShell 로 읽는다. 읽지 못하면 모두 건드리지 않는다). 파일 하나씩 `os.remove` 만 쓴다. 폴더, 연결, 남의 바로가기, 기록에 없는 것, 이름 변형은 건드리지 않고 기록에 남긴다. 이미 없는 것은 기록에서 뺀다. 파일 하나를 지우지 못해도 나머지를 계속 지우고 지우지 못한 것만 기록에 남긴다. `.ico` 는 기록한 경로가 이 설치의 사용자 데이터 폴더 `wask.ico` 이고 연결이 아닌 보통 파일이며 남은 바로가기가 없을 때만 지운다 | 연결 제거와 같은 경계(6.1) |
| 한계 | (1) 제거는 연결 기록의 `path`·`folder` 를 믿는다. 기록 파일(`addon-links.json`)을 손으로 고치면 보호가 약해진다: 고친 위치의 `와스크.lnk` 가 진짜 `.lnk` 이고 대상이 기록과 같을 때 지울 수 있다. 지금 셸 API 가 알려 주는 바탕화면·시작 메뉴 폴더와 대조하지 않는 이유는, 설치 뒤 OneDrive 이전 등으로 폴더가 합법적으로 바뀐 경우 설치가 만든 바로가기를 못 지우게 되기 때문이다. 더 약한 완화 후보(구현하지 않음): 기록한 폴더 이름이 `Desktop`·`Programs` 계열(지역화 이름 포함)이 아니면 거절. 지역화 이름과 OneDrive 이름(`바탕 화면`)을 모두 담아야 해서 거짓 거절 위험이 있다. (2) 같은 이름·같은 대상이지만 사용자가 인수나 단축키를 덧붙인 `.lnk` 도 "같음"으로 보고 지운다: 대상 외 속성(작업 폴더, 아이콘)은 셸이 고정·이동 때 다시 쓸 수 있어 안정적인 비교가 어렵다. (3) 바로가기를 만든 뒤 대상을 다시 읽는 확인이 실패하면(`wask install` 은 1 로 끝난다) 방금 만든 새 `.lnk` 는 파일이 있으면 기록에 남긴다. 만들기 전에 "만들 예정" 기록을 먼저 쓰고, 확인한 뒤의 기록이 그것을 대체하되 확인하지 못한 새 파일은 빼지 않는다. 제거는 기록한 대상을 다시 확인하므로 잘못 남은 항목은 지워지지 않고 건너뛴다 | |
| 점검 | `wask doctor` 의 `바로가기` 줄(읽기만 하고 자식 프로세스를 띄우지 않는다): 기록이 없으면 정상(선택 기능), 있으면 바로가기 파일, 대상 시작 파일, 아이콘이 있는지만 보고 없으면 경고와 `wask install` 안내 | |
| AUMID | 프로세스에서 `SetCurrentProcessExplicitAppUserModelID` 를 UI 전에 부르는 일은 P4b 에서 **구현하지 않았다**(코드에 호출이 없다). 작업 표시줄의 묶음·고정과 아이콘에 영향이 있을 수 있다 `[미검증]`. 후속 단계에서 하기로 하고 36 의 P4 표 "남은 것"에 적었다. `.lnk` 에 같은 값을 넣으려면 `IPropertyStore` 가 필요하다(pywin32 6.9MB 또는 직접 COM) | `[인용 PK 6]`. `.lnk` 쪽은 베타에서 하지 않는다 `[설계 판단]` |
| 남는 확인 | 바로가기 모양과 아이콘이 탐색기·시작 메뉴·바탕화면에서 우리 것으로 나오는지, 작업 표시줄에 고정했을 때 다시 실행이 `waskw` 로 되는지, 창과 작업 표시줄 아이콘이 우리 것으로 나오는지. 바탕화면·시작 메뉴 위치가 OneDrive 로 옮겨진 PC. `uv tool upgrade` 뒤에도 `Scripts\waskw.exe` 위치가 유지되는지. PowerShell 은 Windows PowerShell 5.1 에서만 시험했다. 256 크기 `.ico` 항목의 표시(이 PC 의 `System.Drawing` 은 256 을 128 로 읽는다). AddOns 폴더가 없을 때의 제거는 시험으로 확인했고(7절) 실제 게임 삭제 뒤의 동작은 사용자가 보지 않았다 | `[미검증]` P4 화면 확인 항목 |

시험(`test_shortcuts.py`): 임시 폴더와 주입한 바탕화면·시작 메뉴 위치에서 설치, 재실행, 질문, `--no-shortcuts`, `--dry-run`, 남의 바로가기·파일·폴더·junction, 대상이 옮겨진 우리 것, 위치를 얻지 못함, 만들기 실패, Ctrl+C, 제거 경계(남의 바로가기, 파일, 폴더, junction, 기록에 없는 것, 기록 밖 위치, 이름 변형, 아이콘 변조), 점검을 본다. `RealPowerShellTest` 는 실제 PowerShell 로 임시 폴더에서 `.lnk` 를 만들고 읽고 지운다.

권고대로 확정(2026-12-06): 설치 때 묻고 기본 예, `.ico` 는 생성기로 만들어 커밋, `.lnk` 는 PowerShell COM. 이 방식은 Windows 전용이다.

**macOS (2026-12-08).** 바탕화면(`~/Desktop`)에 `와스크.command` 하나만 만든다. 시작 메뉴에 해당하는 것은 없다.

- 내용은 `#!/bin/bash` 와 `exec '<waskw 경로>'` 두 줄이다. 경로는 `shlex.quote` 로 감싸 셸이 아무것도 펼치지 않는다. 실행 권한은 0755 다. 대상 `waskw` 는 `wask` 와 같은 `bin` 폴더에서 찾는다.
- 연결 기록은 같은 모양이다(`kind` 는 `desktop`, `target` 은 `waskw`). `.ico` 는 파일에 쓰지 않지만 기록 모양과 제거 규칙을 Windows 와 같게 두려고 복사한다.
- 덮어쓰기와 제거의 규칙은 위 표와 같다. 대상은 PowerShell 대신 파일을 직접 읽는다. 쓴 모양 그대로인 파일만 우리 것으로 보고, 줄이 하나라도 다르면 남의 파일로 둔다. 자식 프로세스는 띄우지 않는다.
- `wask doctor` 의 `바로가기` 줄은 Windows 와 같이 파일, 대상, 아이콘이 있는지 본다.
- 시험: `test_shortcuts.MacInstallTest`(임시 바탕화면에서 설치, 재실행, 남의 파일, 옮겨진 대상, 제거, 점검)와 `CommandFileTest`(모양, 실행 권한, bash 로 실제 실행해 경로의 `$(…)`·역따옴표가 펼쳐지지 않음).
- `[미검증]`: Finder 에서 두 번 눌렀을 때 터미널 창이 함께 뜨는 모양과 앱이 끝날 때까지 남는지, 서명 없는 `.command` 에 대한 Gatekeeper 의 반응.

## 9. 갱신, 복구, 롤백 (C10 확정)

사용자 답(2026-12-06): "애드온의 업데이트 때 자동으로 업데이트 되도록 하고 싶습니다 그게 안된다면 권고대로 합시다". 목표는 패키지 갱신이 사용자 손 없이 애드온까지 갱신되는 것이고(이 해석은 Q11 에서 권고대로 확정), 안 되면 권고(조회 하루 1회 이하·끌 수 있음, 자동 갱신 없음, 환경 밖 헬퍼)다.

판단 `[설계 판단]`(헬퍼 방식은 필자의 설계로 사용자가 확정하지 않았다. 자동 적용 방향과 확인·알림·조회 기본값은 확정이다):

- `WowAsk` 는 설치 환경 폴더를 가리키는 링크라(6.1) 패키지 갱신이 곧 애드온 갱신이다 `[시험 PK 2.5]`. 애드온만 따로 갱신하는 단계는 없다.
- 자동 갱신을 막는 것은 두 가지다. (가) 환경의 프로세스가 파일을 잡은 채 갱신하면 `os error 32` 로 실패하고 환경이 반쯤 지워진다 `[시험 PK 2.4]`. (나) 게임 중에 애드온 파일이 바뀌면 게임이 읽는 애드온과 서비스의 프로토콜이 어긋날 수 있다 `[추정]`.
- 그래서 가능한 형태는 "게임, 서비스·트레이, 창이 모두 꺼진 시점에 환경 밖 헬퍼가 갱신을 적용"하는 것이다. 예: 트레이 메뉴의 `종료` 때 새 버전이 있으면 헬퍼가 적용하고 다음 실행에서 새 버전이 뜬다.
- 방향(확정, Q11·Q12): 자동 적용(게임·서비스·창이 모두 꺼진 시점에 환경 밖 헬퍼가 적용)을 기본 방향으로 P4 에서 설계·구현한다. 적용 전 한 번 확인하고 실패하면 다음 실행 때 알린다. 새 버전 조회의 기본값은 켬이다(하루 1회 이하, 설정으로 끔. pypi.org 로 가는 새 통신이라 `docs/privacy.md` 개정이 따른다). P4 수용 기준 (7)(실행 정책, job 이탈, 복구 3종)을 통과하지 못하면 권고안으로 돌아가고 사용자에게 알린다 `[설계 판단]`(36 의 9.5 Q11).
- 아래 표는 헬퍼가 갱신을 적용하는 절차다. 자동 적용에서도 같은 헬퍼와 복구 단계를 쓴다.

전제: 환경의 프로세스가 하나라도 살아 있으면 갱신이 환경을 망가뜨린다 `[시험 PK 2.4]`. 대상은 트레이·서비스, 창, MCP 자식, 벤더 CLI 자식, 그리고 `wask.exe` 자신(시작 파일과 그 Python)이다.

| 단계 | 내용 |
|---|---|
| 새 버전 확인 | 앱이 시작할 때 하루 한 번 이하로 PyPI JSON 을 조회한다. 기본값은 켬이고(Q12) 설정으로 끌 수 있다. 사용자 정보를 보내지 않는다(요청에는 프로젝트 이름만 있고 상대는 IP 와 사용자 에이전트를 본다 `[추정 PK 7]`). 새 버전이 있으면 트레이 메뉴와 창에 표시한다. 자동 적용(기본 방향)이면 게임·서비스·창이 모두 꺼진 시점(예: 트레이 `종료`)에 헬퍼가 적용한다(적용 전 한 번 확인한다, Q11). 권고안으로 돌아간 경우에는 표시만 한다 |
| 시작 | 트레이의 `업데이트 확인` → 확인 → 갱신, 콘솔의 `wask update`, 또는 트레이 `종료` 때의 자동 적용 |
| 헬퍼 | 갱신은 **환경 밖의 헬퍼**가 한다. PowerShell 스크립트를 `%LOCALAPPDATA%\wask\update\` 에 써 두고 분리된 프로세스로 띄운다. 헬퍼는 Python 을 쓰지 않는다 |
| 종료 | 앱이 서비스·창·자식을 정리하고 끝난다. 헬퍼는 넘겨받은 프로세스 번호들이 사라질 때까지 기다린다(제한 시간 뒤에는 중단하고 알린다) |
| 헬퍼의 실행 | 디스크에 쓴 `.ps1` 은 Windows 의 기본 실행 정책에서 실행되지 않는다 `[추정: 일반 지식]`. `powershell -NoProfile -ExecutionPolicy Bypass -File <스크립트>` 로 띄워야 하고, 이 형태(숨은 창, 정책 우회 옵션, 스크립트 파일)는 보안 제품이 의심 동작으로 볼 수 있다 `[추정]`. 대안은 스크립트 파일 없이 짧은 명령 한 줄로 넘기는 것, 또는 헬퍼를 띄우지 않고 "앱을 끄고 이 명령을 실행하세요"만 안내하는 것이다. P4 에서 시험해 고른다 |
| 헬퍼의 수명 | 서비스 프로세스에 건 바깥 job(36b 7절)은 닫힐 때 안의 프로세스를 모두 끝낸다. 헬퍼가 앱이 끝난 뒤에도 살아 있으려면 job 밖에서 떠야 한다: 헬퍼를 `CREATE_BREAKAWAY_FROM_JOB` 로 만들고 job 에는 `JOB_OBJECT_LIMIT_BREAKAWAY_OK` 를 걸어 둔다 `[인용 PK E2: 플래그 값]`, 동작은 `[추정]`. uv 시작 파일이 자식을 자체 job 에 넣는다면 그 job 에는 우리가 플래그를 줄 수 없다 `[미검증]`. 그 경우의 우회(예약 작업, 셸 실행)는 P4 에서 확인한다 |
| `uv` 의 위치 | 헬퍼를 만들 때 앱이 `uv` 의 절대 경로를 찾아 넣는다: PATH → 알려진 설치 위치(`%USERPROFILE%\.local\bin` 등). 찾지 못하면 헬퍼를 띄우지 않고 사용자가 직접 실행할 명령을 보여 준다 |
| 갱신 | `uv tool upgrade <이름>` |
| 확인 | `wask --version` 과 `wask doctor` 가 성공하는지 본다 |
| 복구 1 | 실패하면 `uv tool install --force "<이름>==<목표 버전>"`(시작 파일 설치 실패의 복구 `[시험]`) |
| 복구 2 | 그래도 실패하면 `uv tool uninstall <이름>` 뒤 `uv tool install "<이름>==<이전 버전>"`(반쯤 지워진 환경의 복구 `[시험]`) |
| 마무리 | 결과를 `logs\update.log` 에 남기고 `waskw` 를 다시 띄운다. 실패했으면 사용자가 직접 칠 명령을 보여 준다 |

- 롤백: `uv tool install "wow-ask==<버전>"`. 고정한 뒤의 `upgrade` 는 안내만 하고 올리지 않으며, 고정을 풀려면 `--reinstall` 이다 `[시험 PK 1.3]`.
- 사용자 데이터는 `%LOCALAPPDATA%` 에 있어 갱신과 무관하다. 설정 파일은 알 수 없는 키를 보존하고(docs/22 4.2), 형식을 바꾸는 릴리스는 바꾸기 전에 사본을 남긴다.
- junction 은 갱신 뒤에도 유지된다 `[시험 PK 2.5]`.
- uv 캐시에는 이전 버전의 wheel(약 15MB `[추정]`)이 남는다 `[시험 PK 1.3]`. `uv cache prune` 을 안내한다.
- 게임이 실행 중일 때의 갱신: 애드온 파일이 바뀌므로 헬퍼가 `Wow.exe` 를 발견하면 자동 적용은 하지 않고 다음 종료 시점으로 미룬다. 수동 갱신(`wask update`)이면 게임을 끄라고 안내하고 멈춘다.

## 10. 앱 셸

`waskw`(콘솔 창 없는 GUI 시작 파일)와 `wask app`(콘솔이 보이는 같은 동작)이 서비스를 확인·시작하고 대시보드를 앱 창으로 연다. 구현은 `wask/app.py`(흐름과 폴백), `app_window.py`(pywebview 창), `app_lock.py`(단일 인스턴스), `webview2.py`(WebView2 확인과 `msedge` 위치), `window_state.py`(`window.json`), `file_log.py`(파일 로그, 표준 입출력 대체)다. 이 모듈들은 `cli` 가 `app` 명령 안에서만 불러온다: `wask serve` 경로는 `ctypes`·분리 실행·창 모듈을 import 하지 않는다(`test_app_shell.LazyImportTest`). 이 절은 창 프로세스(`--window-only`)와 서비스 시작의 동작이다. 기본 `wask app`·`waskw` 는 트레이 프로세스(11절)가 되어 이 창 프로세스를 필요할 때 띄우고, 갱신 헬퍼(9절)는 이 절의 범위가 아니다.

`wask app [--resource-dir R] [--data-dir D] [--variant V] [--backend auto|webview|edge|browser] [--no-window] [--window-only] [--open-path 경로] [--wait 초] [-- 서비스 옵션 …]`. `--window-only` 는 트레이 없이 이 절의 창 프로세스만 돌린다(트레이가 창을 띄울 때 쓰는 모드). `--open-path` 는 대시보드 주소 뒤에 붙일 경로(`/?view=providers` 같은 것)다. 종료 코드: 0 정상(창을 닫음, 이미 열린 창을 앞으로 가져옴, `--no-window` 로 서비스만 확인), 1 서비스를 못 띄움 또는 창을 못 엶, 2 쓸 수 없는 환경(Windows·macOS 가 아님, 잘못된 변형). `--` 뒤의 인자는 시작할 `wask serve` 에 그대로 전달한다. `--no-window` 는 창과 뮤텍스 없이 서비스만 확인·시작해 대시보드 주소를 출력한다(진단용). `waskw` 는 `wask.cli:main_gui`(`[project.gui-scripts]`)이고 같은 인자를 받는다.

| 항목 | 동작 | 근거 |
|---|---|---|
| 흐름 | (1) 창 뮤텍스를 얻는다(없으면 기존 창을 앞으로 가져오고 종료 코드 0 으로 끝난다). (2) `service.json` 으로 떠 있는 서비스를 찾고 없으면 분리해서 띄워 제한 시간(기본 60초) 안에서 기다린다. (3) 폴백 순서로 창을 연다. (4) 창이 닫히면 뮤텍스를 놓고 끝난다. 서비스는 끄지 않는다 | `[설계 판단]` |
| 서비스 시작 | 창 프로세스가 `wask serve` 를 **창 없는 분리 프로세스**로 띄운다: `CREATE_NO_WINDOW`(+`CREATE_NEW_PROCESS_GROUP`, job 이 허용하면 `CREATE_BREAKAWAY_FROM_JOB`), `stdin` 은 비움, `stdout`·`stderr` 는 `<로그 폴더>\service.log`, 작업 폴더는 사용자 데이터 폴더(앱 폴더), 환경 변수 `PYTHONUTF8=1`·`PYTHONUNBUFFERED=1`. 인터프리터는 콘솔 서브시스템인 `python.exe` 다(창 없는 시작 파일의 `pythonw.exe` 라면 옆의 `python.exe`, `wask_paths.mcp_python`). 그다음 `service.json` 이 유효하고 `url` 이 있을 때까지 0.25초 간격으로 읽는다. 시작한 서비스가 먼저 끝나면(종료 코드 3 = 같은 서비스가 이미 뜨는 중은 제외) 바로 실패하고 `service.log` 경로를 알린다. 락은 쥔 서비스가 있는데 `service.json` 이 아직 없으면(시작 중) 새로 띄우지 않고 기다리기만 한다. 서비스 단일 락(`single_instance`)이 둘째 서비스를 막는다. 앱 셸은 서비스 코드를 수정하지 않고 `wask serve` 를 자식 프로세스로 부를 뿐이다. `CREATE_BREAKAWAY_FROM_JOB` 을 job 이 막아 접근 거부(오류 5)가 나면 그 플래그 없이 한 번 더 시도하고, 그 밖의 시작 실패(파일 없음 등)와 재시도의 실패는 사실 문장과 `service.log` 경로를 보이며 종료 코드 1 이다. `service.json` 의 `url` 은 `http://127.0.0.1:<1~65535>/` 모양일 때만 창·`msedge`·브라우저에 준다(아니면 사실 문장과 종료 코드 1). `--wait` 는 0 보다 큰 유한한 초만 받는다(그 밖은 사용 오류, 종료 코드 2). `service.log` 는 서비스를 띄울 때만 1MB 를 넘는지 보고 한 세대로 넘기므로 오래 사는 서비스의 로그에는 크기 상한이 없다. 여러 실행이 동시에 서비스를 띄워도 줄이 덮이지 않는다(추가 전용으로 연다, 10.3) | `[관찰]` 시험 `AppProcessTest`: 분리 실행 뒤 앱이 끝나도 서비스가 살고, 두 번째 실행은 같은 pid 를 쓴다 |
| `CREATE_NO_WINDOW` 를 고른 이유 | `DETACHED_PROCESS` 는 서비스가 콘솔이 없는 프로세스가 되어 서비스가 띄우는 콘솔 자식(벤더 CLI, MCP)마다 새 콘솔 창이 뜬다. `CREATE_NO_WINDOW` 는 숨은 콘솔을 쥐므로 자식이 그 콘솔을 물려받아 창이 뜨지 않는다 | `[관찰 P4-0, P4b]`: `CREATE_NO_WINDOW` 로 띄운 프로세스의 `creationflags=0` 콘솔 자식(`ping`)은 새 최상위 창을 만들지 않았다. 반대쪽(콘솔 없는 부모의 자식에 창이 뜸)은 P4-0 의 관찰이다. 실제 벤더 CLI 자식의 화면은 `[미검증]` |
| 창 | pywebview 창이 `http://127.0.0.1:<포트>/` 를 연다. 제목은 정식 `와스크`, dev 변형 `와스크 (dev)`(14.6 의 서비스 이름 표와 달리 사용자에게 보이는 제목은 짧게 둔다 `[설계 판단]`). `private_mode=False`, `storage_path=<앱 폴더>\webview`, 최소 크기 640x480, 아이콘은 `<앱 폴더>\wask.ico` 가 있을 때만 준다(없으면 생략. `.ico` 는 8절의 설치기가 복사한다). `webview.settings` 는 바꾸지 않는다 | `[시험 PK 4.1]`, `[관찰 P4b]`: 실제 pywebview 6.2.1 창에서 대시보드가 로드되고 `shown`·`closing` 이벤트가 오며 `localStorage` 값이 같은 포트의 다음 실행에서 남았다 |
| 포트 | FE 전용 포트이고 고정이 아니다: `127.0.0.1` 의 18000 부터 1씩 올리며 bind 에 성공한 첫 포트(18000번대가 모두 점유되면 19000번대로 이어서 19999 까지, `--dashboard-port auto` 가 기본)라서 실행마다 바뀌는 것이 정상이다. 정식과 dev 가 같은 규칙이다. 숫자 N>0 은 고정(사용 중이면 오류), 0 은 OS 가 고르는 임시 포트(시험용). 포트가 바뀌면 출처가 달라져 `localStorage`(테마 등)가 비워진다. 창은 포트를 가정하지 않고 상태 파일 `service.json` 으로 안다(14.8). 서비스가 떠 있는 동안 창을 닫았다 열면 같은 포트라 값이 이어지고, 서비스를 껐다 켜면 포트가 달라질 수 있어 비워질 수 있다 | `[시험 PK 4.1]`, `[관찰 service.py:3292]`, `[관찰 P4-0]` |
| WebView2 | pywebview 를 부르기 **전에** 레지스트리를 확인한다: .NET Framework 4.6.2 이상(`Release` ≥ 394802)이고 WebView2 런타임(안정·베타·개발·카나리 채널 중 하나)의 `pv` 가 86.0.622.0 이상(HKLM `WOW6432Node`, HKLM, HKCU 순). pywebview 6.2.1 의 선택 규칙과 같게 맞췄다. 없으면 pywebview 를 부르지 않고 폴백으로 가며 로그에 Microsoft 의 설치 안내 주소를 남긴다(설치는 대신 하지 않는다) | `[인용 PK 4.2, 4.3]`, 시험 `WebView2Test`(가짜 레지스트리) |
| 폴백 | 순서: pywebview 창 → `msedge --app=<주소> --user-data-dir=<앱 폴더>\edge-profile --no-first-run --no-default-browser-check` → 기본 브라우저 탭. 앞의 방식이 `Unavailable`(WebView2·pywebview 없음, pythonnet 불러오기 실패, 창이 표시되지 않고 끝남, `msedge` 없음, `msedge` 가 3초 안에 오류 코드로 끝남)이면 다음으로 간다. `msedge.exe` 는 PATH 에 없을 수 있어 `App Paths` 레지스트리(HKLM → HKCU), PATH, 고정 설치 경로(`Program Files (x86)`, `Program Files`) 순으로 찾는다. `--backend` 로 하나만 고르면 안 될 때 다른 방식으로 넘어가지 않고 실패한다. 기본 브라우저 탭은 창 닫힘을 알 수 없어 열고 바로 끝나므로 단일 인스턴스가 없다. pywebview 창이 **표시된 뒤** 오류로 끝나면(`ShownError`) 같은 대시보드 창을 하나 더 열지 않도록 폴백하지 않고 로그에 사실만 남긴다. `[미검증]` 같은 `--user-data-dir` 의 Edge 가 이미 살아 있으면 새 `msedge` 가 기존 프로세스에 일을 넘기고 종료 코드 0 으로 바로 끝나, 와스크는 창이 닫혔다고 보고 뮤텍스를 놓는데 창은 열려 있어 다음 실행에서 창이 중복으로 열릴 수 있다(Edge 폴백 경로에서만, 데이터 손실 없음. 실제 Edge 로 확인하지 않았다) | `[시험 PK 4.4]`, `[관찰 P4-0]`: 창이 1.5초에 뜨고 전용 프로필은 약 28MB |
| 창 크기·위치 | 닫을 때(`events.closing`) `x`, `y`, `width`, `height` 를 읽어 `<앱 폴더>\window.json` 에 저장하고 열 때 복원한다. 최소화된 창(좌표 -32000)이거나 너무 작은 값은 저장하지 않는다. 복원할 때 창이 모든 모니터를 합친 영역과 120x60 이상 겹치지 않으면 좌표를 버려 OS 가 놓게 하고, 크기는 화면 안으로 줄인다. 저장 실패는 닫기를 막지 않는다. 최대화 여부는 저장하지 않는다(pywebview 에 읽는 방법이 없다). `msedge --app` 폴백의 크기는 Edge 프로필이 기억하는 대로다. `window.json` 이 NaN·무한대·범위 밖(절댓값 100만 초과)이거나, 형식이 틀리거나, 64KiB 를 넘거나, JSON 이 너무 깊게 중첩돼 읽지 못하면 파일이 없는 것과 같게 기본 크기로 연다(위치 값만 틀리면 크기는 쓴다). 저장도 같은 값은 쓰지 않는다. 좌표와 크기는 pywebview 가 주는 단위 그대로다: 주 모니터의 배율에서는 저장·복원 단위가 맞고, 배율이 다른 모니터가 섞인 구성에서는 어긋날 수 있다 `[미검증]` | pywebview 에 기억 기능이 없다 `[인용 PK 4.2]`, `[관찰 P4-0, P4b]`: 닫을 때 읽은 값으로 위치와 크기가 복원됐다. 시험 `WindowStateTest` |
| 팝업 | 대시보드는 `window.open` 을 두 곳에서 쓴다(`app.js` 988, 2180). `app.js` 는 고치지 않는다(docs/33 D3). pywebview 의 기본 동작을 그대로 둔다: `window.open` 과 `target=_blank` 는 기본 브라우저로 열린다. `OPEN_EXTERNAL_LINKS_IN_BROWSER=False` 는 대시보드 창 자체가 팝업 주소로 이동하므로 쓰지 않는다(시험이 설정이 바뀌지 않았음을 확인한다). 사용자에게 보이는 결과: 질의 상세나 보고 팝업을 누르면 앱 창이 아니라 기본 브라우저의 새 탭에 열리고, 그 탭의 테마 저장은 앱 창과 따로 논다 | `[관찰 P4-0]` 기본 설정에서 새 창이 생기지 않고 `webbrowser.open` 으로 간다. `[미검증: 화면 확인]` 두 팝업(번호 988, 2180)을 실제 앱 창에서 눌렀을 때의 모습 |
| 단일 인스턴스 | 서비스: 쓰기 위치의 락 파일(`Paths.lock`)이 잠금이다(변형마다 위치가 달라 정식과 dev 는 서로 막지 않는다, 14.8). 창: 이름 있는 뮤텍스 `Local\wask-app-<변형>-<쓰기 위치 해시 8자>`(`ctypes`, kernel32)를 창이 닫힐 때까지 쥔다. 같은 쓰기 위치의 창은 하나이고 정식과 dev(또는 `--data-dir` 가 다른 시험)는 서로 막지 않는다. 뮤텍스를 얻은 프로세스는 낡은 `app.json` 을 지우고 창을 열기 직전에 자기 pid(`msedge` 폴백이면 Edge 프로세스의 pid)를 `<앱 폴더>\app.json` 에 적는다(그 pid 의 생성 시각 `created` 와 실행 파일 전체 경로 `exe` 를 함께 적는다. 트레이의 `종료` 가 pid 재사용을 가리는 데 쓴다, 11.4). 두 번째 실행은 뮤텍스를 얻지 못하면 `app.json` 의 pid 가 가진 보이는 최상위 창(소유자 없음, 제목 있음)을 복원해 앞으로 가져오고(`ShowWindow`·`SetForegroundWindow`, 거절되면 Alt 키 입력을 흉내 내어 재시도) 종료 코드 0 으로 끝난다. 정보 파일이 아직 없으면 3초까지 기다린다. 첫 실행이 서비스를 기다리는 동안(`app.json` 을 쓰기 전)에 `waskw` 를 다시 실행하면 두 번째는 3초 뒤에도 창을 찾지 못하므로 "이미 실행 중이거나 시작하는 중입니다" 안내(창 없는 실행은 메시지 상자, 콘솔은 출력, 로그에도 남김)를 보이고 종료 코드 0 으로 끝난다. 서비스는 건드리지 않는다 | pywebview 6.2.1 에 기능이 없다 `[인용 PK 4.2]`. `[설계 판단]`. `[관찰 P4b]`: 실제 이름 있는 뮤텍스가 같은 프로세스와 다른 프로세스의 두 번째 획득을 막고 쥔 프로세스가 끝나면 풀린다. `[미검증: 화면 확인]` 기존 창이 실제로 앞으로 나오는지(포그라운드 잠금), 작업 표시줄 고정으로 다시 실행했을 때 |
| 창을 닫아도 서비스는 산다 | 창 프로세스가 끝나도 서비스를 끄지 않는다(11.1 의 나). 사용자에게 보이는 결과: 창을 닫아도 트레이 아이콘과 서비스가 남아 게임의 질문에 계속 답하고, 서비스를 끄는 길은 트레이의 `종료`(11.2)다. `wask app --window-only` 나 `--no-window` 로 트레이 없이 띄운 경우에는 서비스를 끄는 메뉴가 없고, 서비스 프로세스(명령줄 `-m wask serve` 의 `python.exe`. `WowAskService` 는 숨은 콘솔 제목이다)를 작업 관리자에서 끝내거나 `wask serve` 를 콘솔에서 띄웠다면 그 콘솔의 Ctrl+C 다 | `[설계 판단]`. 시험이 `app.py` 에 `terminate`·`kill` 호출이 없음을 확인한다 |
| 콘솔 창 | 창 없는 프로세스가 콘솔 자식을 띄울 때 콘솔 창이 깜박이지 않게 프로세스 생성 플래그를 준다. `waskw` 가 띄우는 서비스는 위 `CREATE_NO_WINDOW` 로 숨은 콘솔을 쥐므로 그 자식은 창을 만들지 않는다. 트레이 프로세스는 서비스를 스레드로 품지 않고 같은 분리 프로세스(위 `CREATE_NO_WINDOW`)로 띄우므로(11.4) 서비스 프로세스는 숨은 콘솔을 쥐고 자식 콘솔 창은 같은 이유로 뜨지 않는다. 그래서 벤더 CLI 와 MCP 자식을 띄우는 서비스 코드(답 캐시 앵커에 닿는다)에 `CREATE_NO_WINDOW` 를 더하지 않는다. 실제 벤더 CLI 자식의 화면은 `[미검증]` 이다 | `[관찰 P4-0]`: 창 없는 프로세스(`pythonw`)가 콘솔 자식을 `creationflags=0` 으로 띄우면 Windows Terminal 창이 새로 뜨고, `CREATE_NO_WINDOW` 나 `DETACHED_PROCESS` 를 주면 뜨지 않는다. 실제 CLI 자식의 화면 확인은 `[미검증]` |
| 환경 변수 `SSLKEYLOGFILE` | 진입점(`cli.main`, `cli.main_gui`)이 가장 먼저 `os.environ` 에서 지우고(`wask_paths.scrub_process_env`, 이름의 대소문자는 가리지 않는다), 서비스·창 프로세스를 띄우는 환경도 같은 목록으로 거른다(`wask_paths.child_env` → `app.spawn_service`, 트레이의 `spawn_window`). 서비스가 띄우는 MCP 와 `claude` 자식은 서비스의 환경을 물려받으므로 진입점에서 지운 것으로 충분하고 서비스·실행기 코드(답 캐시 앵커)는 바꾸지 않는다. 이유: 이 변수가 있으면 키 로그 파일을 열려다 OpenSSL 이 죽는다. 사용자에게 보이는 결과: 이 변수가 설정된 PC 에서도 `wask`·`waskw` 와 서비스가 시작한다. 와스크는 TLS 키 로그를 쓰지 않으므로 잃는 기능이 없다. 끄는 스위치: TLS 디버깅 때문에 변수를 유지하려면 환경 변수 `WASK_KEEP_SSLKEYLOGFILE` 를 켜는 값(예: `1`)으로 둔다. `0`·`false`·`no`·`off`(대소문자 무시)와 빈 값은 끔이다(`wask_paths.keep_unsafe_env` 한 곳의 판단을 진입점·서비스 시작·트레이의 창 시작이 같이 쓴다). 그러면 변수를 지우지 않으므로 위 오류가 날 수 있다. 값이 없거나 비어 있으면 기본대로 지운다. 한계: `python -m wask.service` 처럼 `cli.main` 을 거치지 않는 개발용 직접 진입은 변수를 거르지 않는다(`wask`·`waskw` 경로는 안전하다) | `[관찰]` uv 가 관리하는 Python 에서 `SSLKEYLOGFILE` 가 있으면 ssl 사용 때 `OPENSSL_Applink` 오류로 종료한다. 이 PC 의 환경 변수 `SSLKEYLOGFILE=C:\keylog\ssl.log`: uv 관리 Python 3.12.13(OpenSSL 3.5.5)이 `ssl.create_default_context()` 에서(첫 HTTPS 연결에서도 같다) `OPENSSL_Uplink(…): no OPENSSL_Applink` 를 내고 종료 코드 1 로 끝났고, 변수를 지우면 정상이다. 서비스는 이 때문에 시작하지 못했고 `service.log` 의 마지막 줄이 이 문장뿐이었다. 같은 Python 에서 `wask.cli.main(['--version'])` 뒤에는 `ssl.create_default_context().keylog_filename` 이 `None` 이다. 시험 `test_service_start`: 변수를 준 자식 프로세스가 진입점을 거친 뒤 자신과 손자 프로세스의 환경, `claude_env()` 에 변수가 없음 |
| 서비스 시작 실패 안내 | 서비스가 시작하지 못하고 끝나거나(종료 코드) 제한 시간 안에 준비되지 않으면 오류 상자와 호출한 프로세스의 로그(`tray.log` 또는 `window.log`. `show_error` 가 같은 글을 남긴다)에 `service.log` 의 마지막 의미 있는 줄을 최대 2줄 더한다(`app.with_log_tail`). 이번 시작이 남긴 줄만 본다(`service.log` 의 마지막 `… 이 서비스를 시작합니다` 표시줄 뒤. 표시줄은 `--- wask app 이 서비스를 시작합니다 ---` 또는 설치가 띄운 `--- wask install 이 서비스를 시작합니다 ---`). 빈 줄, 구분선, 예외 추적의 뼈대(`Traceback`, 들여쓴 줄)는 건너뛰고(예외의 마지막 줄 `ValueError: …` 은 남는다) ESC 시퀀스(색 코드 `ESC[31m`, 매개 문자 `:`·`>`·`=`·`<` 가 든 CSI, 줄 끝에서 잘린 CSI, 8비트 CSI, 끝이 없는 OSC, `ESC(B` 같은 짧은 시퀀스. ESC 없는 일반 글자 `[31m`·`[ok]` 는 남는다)는 지우고 한 줄은 160자로 자른다. 보이기 직전 한 곳(`file_log.meaningful_tail`)에서 비밀 값을 `***` 로 가린다(자르기 앞에서 가려 잘린 토큰의 앞부분이 남지 않는다): `sk-` 로 시작하는 긴 토큰(앞이 영숫자·`_`·`/`·역슬래시·`.` 인 경로 조각 `…/sk-learn-…` 은 제외)과 GitHub·Slack·Google 키·JWT 모양, `Bearer <토큰 모양 값>`, `Authorization`·`api_key`·`token`·`secret`·`password` 로 끝나는 이름(`ANTHROPIC_API_KEY`, `GITHUB_TOKEN`, `MY_SECRET` 처럼 접두가 붙어도 된다. 이름과 구분 문자는 남기고 값만 `***`) 바로 뒤 `:`·`=` 의 값. 따옴표로 시작하는 값은 짝 따옴표까지(`password="my pass phrase"`, 안의 이스케이프된 `\"` 는 건너뛰고, JSON 안의 JSON `\"…\"` 도 한 값)를 가린다. 보존: `:` 나 앞뒤 공백이 있는 `=` 뒤의 소문자·`_` 낱말(`^[a-z_]+$`. 이름이 `token` 으로 끝나면 23자까지: `token: expired`, `token = invalid`, `invalid_grant`, 그 밖의 이름(`authorization`·`api_key`·`secret`·`password`)은 11자까지: `password: incorrect`, `authorization: failed`)과 `None`·`null`·`true`·`false`·`undefined`·`nil`, 빈 값(`ANTHROPIC_API_KEY=`), 이름이 다른 낱말(`max_tokens=4096`). 대소문자가 섞인 값(`Authorization: Basic dXNlcjpwYXNz`), `Basic`·`Bearer` 접두가 붙은 값, 길이 한도를 넘는 낱말, 한글 낱말, 숫자로 시작하는 값(`token=1234 exceeded`)은 보존하지 않고 가린다(의도). 그 밖의 경로·사용자 이름은 지우지 않는다. 가리기는 모양 기반이라 모든 비밀을 잡지 못한다(그 모양이 아닌 값, 여러 줄에 걸친 값). 보일 줄이 없으면 시작 실패 문장만 보인다. 사용자에게 보이는 결과: `…(종료 코드 1). 로그: …\service.log` 아래에 `서비스 로그의 마지막 줄:` 과 `OPENSSL_Uplink(…): no OPENSSL_Applink` 같은 줄 | 시험 `FailureShownTest`(상자 글·표준 출력·콘솔 모두 같은 줄), `MeaningfulTailTest`. `[미검증]` 실제 메시지 상자의 모습과 줄 길이(160자 한 줄이 상자에서 어떻게 접히는지) |
| 표준 입출력과 로그 | 창 없는 시작 파일로 뜬 프로세스에는 표준 입출력 핸들이 없다. `waskw` 는 진입 직후 `sys.stdout`·`sys.stderr` 가 `None` 이면 역할별 로그(`--window-only` 는 `<로그 폴더>\window.log`, 그 밖은 `tray.log`. UTF-8, 줄 단위, 추가 전용, 1MB 를 넘으면 열 때 한 세대 `.1` 로 넘김. 10.3)로, `sys.stdin` 이 `None` 이면 `os.devnull` 로 바꿔 끼운다(`file_log.ensure_stdio`). 이후의 `print` 와 예외 추적이 파일에 남는다. 예기치 않은 예외는 로그에 쓰고 메시지 상자로도 알린다(환경 변수 `WASK_NO_DIALOG` 가 비어 있지 않으면 상자 없이 로그에만 남긴다. 자동 시험이 쓴다). 서비스의 `print` 는 `<로그 폴더>\service.log` 로 가고, `wask install` 의 출력은 콘솔과 `install.log` 로 간다. 로그 폴더는 설치 환경에서 `%LOCALAPPDATA%\wask\logs`(dev 변형 `wask-dev`), 개발 체크아웃에서 `data/ask/logs` 다. 자식 CLI 를 띄울 때 `stdin` 을 명시하는 일은 서비스 코드(`claude_runner.py` 1894-1895)를 바꾸므로 P5 의 일이다 | `[관찰 P4-0]`(Python 3.13, `pythonw`): `sys.stdout`·`sys.stderr`·`sys.stdin` 이 모두 `None` 이라 `print()` 는 조용히 사라지고 `sys.stdout.write`·`flush` 는 `AttributeError` 다. `stdin` 을 주지 않은 `subprocess.run`·`Popen` 은 정상이라 "stdin 미지정 시 실패"는 재현되지 않았다. `[관찰 P4b]` `pythonw` 로 띄운 `main_gui` 에서 (None, None, None) 이 로그 파일로 바뀌었다. **창 없는 시작 파일에서 질문 한 건이 끝까지 처리되는지(수용 기준 (8))는 `[미검증]`**: 실제 `claude` 자식과 게임이 필요해 이 단계의 자동 시험은 서비스 시작과 로그만 본다 |
| 로그인 페이지 | 제공자 로그인은 이 창에서 열지 않는다. 터미널(기본 경로) 또는 시스템 브라우저(실험 경로)다 | 36b 5절, 9.1 E4 |

### 10.1 `pywebview` 의존 추가 기준 (docs/33 7.1)

| 기준 | 내용 |
|---|---|
| 1. 이유 | 앱 창(주소창 없는 전용 창, 창 크기 복원, 작업 표시줄 항목)을 표준 라이브러리로 만들려면 WebView2 COM 을 직접 다뤄야 한다. 같은 일을 `msedge --app` 으로도 할 수 있지만(폴백) 창 이벤트(닫힘)와 값 저장 위치 지정이 없다 |
| 2. Windows 설치 | `pywebview` 6.2.1(BSD-3-Clause)은 휠이 있다. Windows 에서 끌려오는 의존: `pythonnet` 3.2.1(MIT, cp311 이상, cp313 휠 있음), `clr_loader`(MIT), `cffi`, `pycparser`, `bottle`, `typing_extensions`, `proxy_tools`. **`proxy_tools` 는 휠이 없고 sdist 뿐이라 설치 때 빌드한다** `[관찰 P4b: uv 가 임시 가상환경에서 sdist 를 빌드해 설치했다]`. 빌드가 필요한 것이 곧 위험이다: 빌드 도구를 받지 못하는 환경(오프라인, 프록시)에서는 설치가 실패할 수 있다 `[미검증]`. 설치 안내와 랜딩의 문제 해결에 이 위험을 적는 일은 `waskw` 안내와 함께 P4b·P4c 병합 뒤에 한다 `[미검증]` |
| 3. 라이선스 | 패키지 메타데이터의 표기 `[관찰 P4b]`: `pywebview` BSD-3-Clause, `pythonnet` MIT, `clr_loader` MIT(저장소 LICENSE), `cffi` MIT-0, `pycparser` BSD-3-Clause, `bottle` MIT, `typing_extensions` PSF-2.0, `proxy_tools` MIT. 모두 GPL-3.0 배포와 양립하는 허용형이고 36d 2절의 의존성 표와 같다. 와스크는 이 패키지들을 동봉하지 않는다(`uv tool install` 이 PyPI 에서 받는다). `NOTICE.md` 의 "실행 의존성" 절(36d 2절이 정한 것)이 이 목록과 `pystray` 를 함께 적는다 |
| 4. 폴백 | 없어도 핵심 기능(질문과 답)은 돈다: 코드는 `pywebview` 를 지연 import 하고, 설치되지 않았거나 WebView2 가 없거나 창이 뜨지 못하면 `msedge --app` 창, 기본 브라우저 탭으로 간다. 시험이 pywebview import 를 막은 채 `wask --version`·`wask doctor` 가 도는 것을 확인한다 |
| 5. 버전 | `pywebview>=6.2.1; sys_platform == 'win32' or sys_platform == 'darwin'`(시험한 버전이 하한. macOS 조건은 2026-12-08 에 더했고 그쪽에서 끌려오는 pyobjc 계열은 직접 선언하지 않는다, 6.1.1). `requires-python` 은 `>=3.11`(C5, pythonnet 3.2.1 이 3.11 이상이다 `[관찰 P4b: 패키지 메타데이터 Requires-Python]`) |
| 6. 크기와 시작 시간 | 임시 가상환경(Python 3.13)에 `pywebview` 와 끌려오는 의존 8개를 설치하면 site-packages 가 약 5MB 다 `[관찰 P4b]`(P4-0 의 18.6MB 는 Pillow 와 pystray 를 포함한 값). `pywebview` 는 `waskw`·`wask app` 이 창을 열 때만 불러오므로 서비스 기동과 질의 경로에는 import 비용이 얹히지 않는다 |

`NOTICE.md` 의 "실행 의존성" 절(36d 2절)이 이 패키지들의 이름·버전 하한·라이선스를 적는다. `pystray` 와 `Pillow` 는 10.2 가 따로 다룬다.

### 10.2 `pystray` 의존 추가 기준 (docs/33 7.1)

| 기준 | 내용 |
|---|---|
| 1. 이유 | Windows 알림 영역(트레이) 아이콘, 메뉴, 풍선 알림을 표준 라이브러리로 만들려면 `Shell_NotifyIconW` 와 메시지 루프를 `ctypes` 로 직접 다뤄야 한다(11.3 의 비교에서 직접 쓸 코드 200줄대). `pystray` 는 이를 한 클래스(`Icon`)로 준다 |
| 2. Windows 설치 | `pystray` 0.19.5 는 순수 Python wheel(`pystray-0.19.5-py2.py3-none-any.whl`, 49KB)이고 Windows 에서 `Pillow`(13.0.0)와 `six`(1.17.0)를 끌어온다 `[관찰 P4c: 임시 가상환경(D:, Python 3.13)에서 `uv pip install` 이 sdist 빌드 없이 끝났다]`. 빌드가 필요한 것이 없다. (`python-xlib`·`pyobjc-framework-Quartz` 는 각각 Linux·macOS 조건이라 Windows 에 설치되지 않는다 `[인용 PyPI 메타데이터]`) |
| 3. 라이선스 | `pystray` LGPL-3.0(설치된 메타데이터 `License: LGPLv3`), `Pillow` MIT-CMU(메타데이터 `License-Expression`) `[미검증: HPND 계열과 같은지]`, `six` MIT `[관찰 P4c]`. 와스크는 이 패키지들을 동봉하지 않고 `uv tool install` 이 PyPI 에서 받는다. LGPL-3.0 4절의 이행은 36d 3.1 이고 `NOTICE.md` "실행 의존성" 절, 저장소 루트 `LICENSE-LGPL-3.0`(wheel 의 `.dist-info/licenses/`)이 그 증거다 |
| 4. 폴백 | 없어도 핵심 기능(질문과 답)은 돈다: 코드는 `pystray`·`Pillow` 를 `wask/tray.py` 한 모듈에서만, 아이콘을 만드는 시점에 지연 import 한다. 불러오지 못하면(`TrayUnavailable`) 트레이 없이 창 프로세스(10절)만 연다. 시험이 둘의 import 를 막은 채 `wask --version`·`wask doctor`·`wask serve` 경로가 트레이 모듈을 부르지 않고 도는 것, 트레이 없음 폴백이 창을 여는 것을 확인한다 |
| 5. 버전 | `pystray>=0.19.5; sys_platform == 'win32' or sys_platform == 'darwin'`(시험한 버전이 하한. macOS 조건은 2026-12-08 에 더했다, 6.1.1). `Pillow` 는 직접 선언하지 않고 `pystray` 의 의존으로만 받는다 `[설계 판단]`: 직접 선언하면 하한을 두 곳에서 관리하게 된다. 와스크가 `PIL` 을 쓰는 곳은 두 곳이다: `tray.py` 의 아이콘 읽기(필수), `iconstore.py` 의 BLP→PNG 변환(`_pillow_png`, 선택: 없으면 순수 파이썬 디코더 `iconstore_blp` 로 간다). 시험 `LazyImportTest` 가 함수 안의 import 까지 세어 이 두 모듈만 `PIL` 을 쓰는지 검사한다 |
| 6. 크기와 시작 시간 | 임시 가상환경(Python 3.13)에 설치한 크기: `pystray` 약 138KB, `six` 약 37KB, `Pillow` 약 14.2MB(합계 약 14.4MB) `[관찰 P4c]`(P4-0 의 18.6MB 는 `pywebview` 와 그 의존을 포함한 전체 `[관찰 P4-0]`). 트레이 프로세스에서만 불러오므로 서비스 기동과 질의 경로에는 import 비용이 없다(시험: `wask.cli`·`wask.service` 를 불러도 `pystray`·`PIL`·`wask.tray` 가 `sys.modules` 에 없다) |

위험 `[관찰 P4c]`·`[인용 pystray 소스]`:

- 동작 변화 `[설계 판단]`: `Pillow` 가 `pystray` 와 함께 설치되므로 아이콘 저장소(`iconstore`)의 BLP 변환은 `Pillow` 경로를 쓴다(이전에는 `Pillow` 가 보통 없어 순수 파이썬 디코더만 썼다). 두 경로의 결과는 RGB565 채널에서 최대 7 차이가 난다(시험 `test_iconstore.test_pillow_and_pure_agree` 가 이 허용치를 고정한다). 변환 결과는 대시보드의 아이콘 화면에 쓰이고 답 캐시 재료가 아니다. `Pillow` 가 읽지 못하는 BLP 는 같은 순수 파이썬 디코더로 넘어간다. 화면에서 두 경로의 아이콘이 구별되는지는 `[미검증: 화면 확인]`.
- 0.19.5 가 2023-09 릴리스이고 이후 릴리스가 없다(저장소 마지막 변경 2025-03, 36 의 R24). 코드를 `tray.py` 한 모듈에 가두어 라이브러리를 바꿔도 `tray_app.py` 와 시험은 그대로다(시험 `LazyImportTest` 가 `pystray`·`PIL` 을 쓰는 모듈이 `pystray` 는 `tray` 하나, `PIL` 은 `tray` 와 `iconstore` 뿐임을 검사한다).
- `Icon.stop()` 뒤에도 `icon.visible` 이 `True` 로 남는다. 와스크는 이 값을 믿지 않고 `종료` 의 마지막에 `stop()` 을 부른 뒤 트레이 프로세스를 끝내 아이콘이 사라지게 한다. 트레이 프로세스를 작업 관리자로 끝내는 비정상 종료에서는 아이콘이 알림 영역에 남았다가 마우스를 올릴 때 사라질 수 있다 `[미검증: 화면 확인]`.
- `pystray` 에는 `__version__` 이 없다(`hasattr(pystray, '__version__')` 가 거짓 `[관찰 P4c]`). 버전이 필요하면 `importlib.metadata.version("pystray")` 로 읽고, 와스크 코드는 버전을 읽지 않는다.
- Win32 메뉴는 `update_menu()` 를 불러야 바뀐다. 상태 줄과 `질문 처리 멈춤`/`다시 시작` 글자는 상태가 바뀔 때 `tray.refresh()` 가 이를 부른다.
- 메뉴 동작 함수는 인자 수를 `__code__.co_argcount` 로 읽어 판별하므로 기본 인자가 있는 람다를 거부한다. `tray.py` 가 항목마다 정해진 인자 수의 함수로 감싼다.

### 10.3 프로세스별 로그 `[설계 판단]`

로그 폴더(설치 환경 `%LOCALAPPDATA%\wask\logs`, dev 변형 `wask-dev`, 개발 체크아웃 `data/ask/logs`)의 파일은 프로세스의 역할마다 하나다. 구현은 `wask/file_log.py`(열기, 순환, 줄 정리)와 파일 이름을 한 곳에서 정하는 `wask_paths.Paths`(`tray_log`, `window_log`, `install_log`, `service_log`)다.

| 파일 | 쓰는 프로세스 | 무엇이 간다 | 상한과 순환 |
|---|---|---|---|
| `tray.log` | 트레이 프로세스: `waskw`·`wask app` 의 기본 동작(`--no-window` 포함). `waskw` 는 표준 입출력이 없어 `file_log.ensure_stdio` 가 `sys.stdout`·`sys.stderr` 를 이 파일로 바꿔 끼운다 | `file_log.say` 진행 줄, 트레이 오류, 처리하지 못한 예외의 추적, `show_error` 가 남기는 줄 | 1MB(1,000,000 B)를 넘으면 **열 때** `tray.log.1` 로 넘기고 새로 시작한다. 한 세대만 둔다 |
| `window.log` | 창 프로세스: `--window-only`. 트레이가 띄운 창은 트레이가 연 핸들을 `stdout`·`stderr` 로 물려받고(`tray_app.spawn_window`), 직접 실행한 `waskw --window-only` 는 스스로 연다. 둘째 트레이와 트레이를 못 쓰는 폴백에서 창 일을 맡은 프로세스도 이 파일로 옮겨 쓴다(아래 둘째 실행) | 창 흐름의 진행 줄(대시보드 주소, 창을 닫음, 폴백 사유), 예외 추적 | `tray.log` 와 같다 |
| `install.log` | `wask install` 프로세스(콘솔에서 실행). 콘솔에 나가는 `print` 와 오류 출력을 같은 줄 그대로 시각을 붙여 따로 기록한다 | 설치 절차의 출력, 시작과 끝 표시줄(`--- wask install 시작 ---`, `--- wask install 끝(종료 코드 N) ---`, 예외로 끝나면 `--- wask install 예외로 끝남(예외 종류) ---`. 예외의 문장은 적지 않는다) | `tray.log` 와 같다 |
| `service.log` | `wask serve` 분리 프로세스: 앱 셸·트레이·설치가 서비스를 띄울 때 `app.spawn_service` 가 여는 핸들이 서비스의 `stdout`·`stderr` 다. 시작 표시줄(`--- wask app 이 서비스를 시작합니다 ---`, 설치가 띄우면 `wask install`)은 띄우는 쪽이 쓴다 | 서비스의 모든 출력 | 서비스를 띄울 때 연 시점에만 순환한다. 서비스가 사는 동안에는 순환하지 않는다(아래 순환) |

콘솔에서 실행한 `wask app`, `wask serve`, `wask doctor`, `wask uninstall` 은 표준 출력이 콘솔이라 파일을 쓰지 않는다(`ensure_stdio` 는 표준 입출력이 `None` 일 때만 바꾼다). `wask install` 만 콘솔 출력을 파일로도 남긴다. `--dry-run` 은 아무것도 쓰지 않는 약속이라 `install.log` 도 만들지 않는다. 데이터 폴더가 생기기 전에 멈추는 처음 설치(게임 실행 중, AddOns 폴더 없음, 겹침, 질문에 아니오)도 같은 약속을 지키려고 파일과 로그 폴더를 만들지 않는다: 줄을 메모리에 모아 두었다가 데이터 폴더가 있게 되는 순간(`Paths.write_root` 가 생김) 한꺼번에 쓰고 이어서 쓴다. 데이터 폴더가 이미 있는 두 번째 이후의 실행은 멈춰도 기록한다. 개발 체크아웃의 `wask install`(데이터 팩이 없어 안내만 하고 끝난다)도 쓰지 않는다. 입력한 답은 기록하지 않는다(콘솔에서 실행하면 질문 문구도 기록되지 않고, 출력을 파일로 돌려 실행하면 질문 문구는 기록된다). 줄은 시각을 붙이고 ANSI 시퀀스와 제어 문자를 지우고 빈 줄은 적지 않는다(`file_log.tee_stdio`).

**같은 파일에 쓰는 프로세스가 둘 이상인 경우를 모두 따졌다.** 파일을 역할별로 나눠도 겹침이 남는다.

| 파일 | 겹칠 수 있는 경우 |
|---|---|
| `window.log` | 살아 있는 창 프로세스와, 같은 순간에 뜬 둘째 창 프로세스(뮤텍스를 못 얻어 기존 창을 앞으로 가져오고 곧 끝난다). 둘째 트레이가 창 일을 맡으며 옮겨 온 줄 |
| `tray.log` | 살아 있는 트레이와 둘째 트레이가 남기는 첫 줄 |
| `service.log` | 서비스(상속한 핸들)와 시작 표시줄을 쓰는 호출자. 트레이, 창 프로세스, 설치는 `held_by` 확인과 `spawn` 사이의 틈에서 동시에 서비스를 띄울 수 있고, 이때 둘째 서비스는 단일 락에 막혀 종료 코드 3 으로 끝나며 그 한 줄도 같은 파일에 간다 |
| `install.log` | 설치를 두 번 동시에 실행한 경우 |

**겹침을 막는 것은 파일 분리가 아니라 파일을 여는 방식이다.** `[관찰]`(Python 3.13.17, 이 PC, NTFS): 내장 `open(경로, "a")` 로 연 파일에 프로세스 8개가 100자 줄을 4,000개씩(합계 32,000줄) 쓰자 **16,888줄만 남았다**. 섞인 줄이 아니라 덮어써서 사라진 줄이다(Windows 의 C 런타임은 추가 모드를 쓰기 전의 끝으로 이동으로 흉내 내므로 두 프로세스가 같은 끝을 본다). `CreateFileW` 로 `FILE_APPEND_DATA`(쓰기 권한 없이 추가만)로 연 핸들을 `msvcrt.open_osfhandle`·`os.fdopen` 으로 감싸 쓰자 같은 시험에서 **32,000줄이 모두**, 줄이 깨지지 않고 남았다. 부모가 연 핸들을 자식 6개가 `stdout` 으로 상속하고 부모가 별도 핸들로도 쓰는 시험도 **28,000/28,000줄**이었다. 그래서 `file_log.open_log` 는 Windows 에서 이 방식으로 연다(공유는 읽기·쓰기 허용, 삭제 불허). 이 핸들로 쓴 줄은 커널이 끝에 붙이므로 줄 단위(줄 버퍼, 한 번의 쓰기 호출)로는 어느 프로세스와 겹쳐도 덮이지 않는다. Windows 가 아니거나 열기에 실패하면 내장 `open(경로, "a")` 로 물러난다(이 경우 덮어쓰기가 가능하다 `[미검증]`: 지원 대상이 Windows 라 시험하지 않았다). 한 번에 쓰는 글이 한 줄이 아닌 큰 덩어리(예외 추적 전체)는 버퍼 크기(8KB)를 넘으면 여러 번의 쓰기로 나뉘어 다른 프로세스의 줄이 그 사이에 들어갈 수 있다. 줄이 사라지지는 않는다.

**둘째 실행(뮤텍스를 못 얻은 실행)의 처리.** 둘째 실행도 자기 역할의 로그에 쓴다. 겹침은 위의 열기 방식이 막으므로 별도 파일을 두지 않는다. 어느 프로세스의 줄인지 가르도록 둘째 실행이 남기는 줄에는 pid 를 적는다.

| 상황 | 쓰는 로그 | 남기는 줄 |
|---|---|---|
| 창 뮤텍스를 못 얻음(창이 이미 열려 있음) | `window.log` | `이미 열린 창이 있어 앞으로 가져옵니다 (이 프로세스 pid N)`. 기존 창을 못 찾으면 한 줄 더, 그리고 사용자에게 `window.log` 경로를 알린다 |
| 트레이 뮤텍스를 못 얻음(둘째 트레이) | 첫 줄은 `tray.log`(`트레이가 이미 실행 중이라 창만 엽니다 (이 프로세스 pid N)`), 그 뒤 창 일은 `window.log` | 창 일을 시작하기 전에 표준 출력과 오류를 `window.log` 로 옮긴다(`file_log.redirect_stdio`, 창 없는 실행에서만 바꾼다). 이 프로세스가 창을 열어 오래 살아도 `tray.log` 에는 더 쓰지 않는다 |
| 트레이를 쓸 수 없음(`TrayUnavailable`) | 사유 한 줄은 `tray.log`, 그 뒤 창 일은 `window.log` | 위와 같다 |
| 둘째 서비스(단일 락) | `service.log` | `wask serve` 가 락 때문에 종료 코드 3 으로 끝나며 남기는 줄. 서비스 코드는 바꾸지 않는다 |
| 둘째 설치 | `install.log` | 일반 설치와 같다 |

**순환은 여는 시점에 한 번 확인한다**(`file_log.rotate`, 1MB 를 넘었으면 `<이름>.1` 로 바꿈. 이전 `.1` 은 덮어쓴다). 쓰는 도중에는 하지 않는다. 이유 `[설계 판단]`: (1) 서비스와 창 프로세스의 출력은 부모가 연 핸들을 자식이 상속해 쓰므로 프로세스 밖에서 쓰는 도중에 파일을 바꿀 수 없고, 서비스 쪽을 고치지 않는다는 제약(답 캐시 앵커)이 있다. (2) 트레이·창·설치의 줄은 실행당 수십 줄이다 `[미검증]`(증가 속도를 재지 않았다). 열기 공유에서 **삭제를 허용하지 않으므로**, 다른 프로세스가 그 파일을 쥐고 있으면 이름 바꾸기가 실패하고 순환을 건너뛴다(로그가 시작을 막지 않는다. 줄이 다른 프로세스의 파일에서 이름이 바뀌어 `.1` 로 흘러가는 일도 없다). 그 파일을 쥔 프로세스가 끝난 뒤 처음 여는 실행이 순환한다. 같은 순간에 두 프로세스가 열어도 첫째가 새 파일을 쥐고 있는 동안에는 둘째의 이름 바꾸기가 실패하거나 원본이 이미 없어 실패하므로 한 세대가 덮이지 않는다. 첫째가 새 파일을 쥐었다 놓은 뒤에 둘째가 낡은 크기 판정으로 이름을 바꾸는 경합 구간에서는 아주 드물게 `.1` 이 덮일 수 있다 `[미검증]`(시험은 핸들을 쥔 상태의 스레드 경합만 다룬다). 한계: 서비스가 오래 살면 `service.log` 는 1MB 를 넘어 계속 커지고(서비스가 사는 동안 누가 열지도 않는다) 다음 서비스 시작 때 순환한다. 오래 사는 트레이도 같다.

**`service.log` 꼬리 안내와 마스킹은 그대로다.** `app.service_log_tail`·`app.with_log_tail`·`file_log.meaningful_tail` 은 `service.log` 를 읽는 쪽이고 읽는 파일 이름만 `Paths.service_log` 로 바뀐다. 마지막 시작 표시줄 뒤만 본다는 규칙과 가리기(`mask_secrets`)·ESC 제거·160자 자르기는 같다. 오류 상자에 붙는 `서비스 로그의 마지막 줄` 도 같다. 다만 이 글을 남기는 `show_error` 의 줄은 호출한 프로세스의 로그(`tray.log` 또는 `window.log`)로 간다. 서비스를 동시에 띄운 두 호출자의 시작 표시줄이 `service.log` 에 연달아 있으면 앞선 호출자는 뒤 표시줄 앞의 줄을 보지 못한다 `[설계 판단]`(드문 경합이고 원인 줄은 파일에 남는다).

**개인정보.** 새로 쓰는 줄(둘째 실행, 시작·끝 표시줄)에는 경로와 사용자 이름을 넣지 않고 pid·종료 코드만 쓴다. 기존 줄은 로그에 들어가기 전 한 곳(`file_log.scrub`)을 거친다: 사용자 프로필 아래 폴더의 접두(환경 변수 `LOCALAPPDATA`, `APPDATA`, `USERPROFILE`, `HOMEPATH`(드라이브 없는 `\Users\<이름>`)의 값, 대소문자 무시, `\`·`/` 모두)를 `%LOCALAPPDATA%` 같은 이름으로 바꾸고 `mask_secrets` 로 비밀 모양 값을 가린다. 거치는 곳: `file_log.say`, `install.log` 의 기록, `main_gui` 가 남기는 예외 추적과 스레드의 처리하지 못한 예외 추적(`file_log.thread_excepthook`, 창 없는 진입이 `threading.excepthook` 에 건다). 한계 `[설계 판단]`: `service.log` 에 가는 서비스의 출력과 상속한 핸들로 가는 자식 프로세스의 직접 출력(C 수준 출력)은 우리가 거르지 못한다(서비스 코드를 바꾸지 않는다). 다음은 바꾸지 못한다: Git Bash 꼴의 `/c/Users/<이름>`, URL 인코딩된 경로, 8.3 짧은 이름(`BOB~1`), `say` 를 거치지 않고 표준 출력·오류로 바로 가는 `print` 와 라이브러리 출력, 경로 밖에 나오는 사용자 이름. 줄은 로컬 파일에만 있고 어디로도 보내지 않는다.

**`app.log`.** 로그 폴더의 `app.log`·`app.log.1` 은 어느 프로세스도 쓰거나 읽거나 지우지 않는다. 지워도 된다.

**사용자 안내와의 맞춤.** `로그 폴더 열기`(11.4)는 폴더를 연다. 파일 이름과 역할은 `docs/install-troubleshooting.md` 에 같은 표로 있다. 오류 상자·풍선 문구가 가리키는 파일은 그 오류를 낸 프로세스의 로그다(창을 못 열었다 → `tray.log`, 둘째 창 → `window.log`, 서비스 시작 실패 → `service.log`).

시험 `test_log_split.py`(순환, 프로세스별 파일, 동시 쓰기, 둘째 실행, 마스킹), `test_app_shell.FileLogTest`.

## 11. 트레이 (C9 확정, 권고대로)

### 11.1 프로세스 모델

| | 가. 한 프로세스 | **나. 트레이·서비스 프로세스 + 창 프로세스(권고)** |
|---|---|---|
| 구성 | `pystray.Icon.run_detached()` 뒤 메인 스레드에서 `webview.start()`. 서비스는 스레드 | 트레이 프로세스가 pystray 를 메인 스레드에서 돌리고, 서비스는 분리 프로세스로 확인·시작해 쓰며(11.4), 창은 필요할 때 띄우는 별도 프로세스이고 닫으면 끝난다 |
| 근거 | 동작한다 `[시험 PK 4.1]`, `[관찰 P4-0]`(메인 스레드 `webview.start()` 와 `run_detached()` 동시 사용, 창을 닫은 뒤 `webview.start()` 재호출 1회 성공. 화면 확인은 안 함) | pywebview 공식 예제의 구성 `[인용 PK 4.2]`. docs/33 4절이 정한 구조 |
| 창을 닫았을 때 | 프로세스를 살려 두려면 창을 닫지 않고 숨겨야 한다. 숨긴 웹뷰가 메모리에 남는다. 닫은 뒤 `webview.start()` 를 다시 부를 수 있는지 `[미검증]` | 창 프로세스가 끝나고 서비스는 그대로다 |
| 창이 죽었을 때 | 서비스도 같이 죽는다 | 서비스는 산다 |
| macOS(후순위) | 두 라이브러리가 모두 메인 스레드를 요구할 수 있다 | 문제가 덜할 것으로 보이는 후보 `[미검증]` |
| 갱신 전에 멈출 것 | 프로세스 하나 | 둘 |

나를 권한다. 게임 로그를 계속 읽어야 하는 서비스의 수명이 창과 달라야 한다는 docs/33 D7 의 이유가 그대로다.

### 11.2 메뉴

| 항목 | 동작 |
|---|---|
| `열기`(기본 항목, 아이콘 클릭) | 창 프로세스(`wask app --window-only`)를 띄운다. 이미 열려 있으면 그 창을 앞으로 가져온다(10절의 창 뮤텍스가 정한다) |
| 상태 줄(누를 수 없음) | `서비스 실행 중 · 게임 연결됨`처럼 한 줄. 게임 쪽은 `게임 연결됨`/`게임 연결 안 됨`, 멈춤 중이면 `질문 처리 멈춤`이 붙고 서비스가 없으면 `서비스 중지됨`이다. 3초마다 `service.json` 과 `/api/state` 로 새로 읽는다. 서비스가 `/api/state` 의 `connect.ready=false` 로 모델 경로 준비 안 됨을 알리면 끝에 `모델 선택 필요` 가 붙는다(예: `서비스 실행 중 · 게임 연결됨 · 질문 처리 멈춤 · 모델 선택 필요`). `connect` 값이 없으면 그 칸은 붙이지 않는다. 로그인 계정이나 토큰은 상태 줄에 넣지 않는다(36e 5.4) `[관찰 tray_app.py]` |
| `모델 선택…` | 창을 모델 선택 화면(`/?view=providers`)으로 연다(`--open-path`). 선택·로그인·상태 확인이 이 화면에 있다(36e 5절) |
| `질문 처리 멈춤` / `다시 시작` | 서비스가 새 질의 프레임을 받지 않게 하거나 다시 받게 한다. 이미 받은 질의는 끝까지 처리하고 대시보드는 계속 열린다. 제어 파일로 전한다(11.4) |
| `로그 폴더 열기` | 로그 폴더(`%LOCALAPPDATA%\wask\logs`, dev 변형 `wask-dev`)를 탐색기로 연다 |
| `업데이트 확인` | 이 판에는 새 버전 확인이 없다. 풍선으로 "트레이를 종료한 뒤 `uv tool upgrade wow-ask` 를 실행하세요"를 알린다(9절의 자동 확인·적용은 P4d) |
| `종료` | 창 프로세스 닫기 → 서비스 끄기 → 아이콘 제거 → 트레이 프로세스 끝. 세 단계 순서와 시간 제한은 11.4 |

- 첫 실행 때 풍선 알림 한 번으로 "아이콘이 숨은 영역에 있을 수 있다, 설정 > 개인 설정 > 작업 표시줄 > 기타 시스템 트레이 아이콘에서 켠다"를 알린다 `[인용 PK 5]`. 보였다는 기록은 앱 폴더의 `tray.json`(`first_run_notice` 시각)이고 이후 실행에서는 다시 보이지 않는다. 풍선이 실제로 나가지 못했으면(트레이가 아직 없음) 기록하지 않아 다음 실행이 다시 시도한다. 창 안의 안내는 없다(대시보드 FE 를 바꾸지 않는다).
- 로그인할 때 자동으로 시작하는 기능은 베타에서 만들지 않는다(C28 확정). 사용자는 "애드온과연동되도록 할 수 없나요? 그렇다면 베타에서는 만들지 않습니다"라고 답했다. 애드온이 서비스를 시작하게 할 방법은 설계상 없다는 필자의 판정에 사용자가 동의했다(Q13 "동의(권고)") `[설계 판단]`. 근거: 애드온에서 서비스로 가는 길은 게임 로그 줄(`C_Log.LogMessage`)이고 서비스에서 애드온으로 가는 길은 슬롯 `Data.lua` 파일이라(docs/11 2절) `[관찰]`, 둘 다 서비스가 이미 떠 있어야 읽히고, WoW 애드온(Lua)에는 외부 프로세스를 실행하는 API 가 없다 `[미검증: 이 PC 에서 시험하지 않은 알려진 제약]`. 후속 후보: OS 작업 스케줄러의 게임 프로세스 시작 트리거로 서비스를 띄우는 방식, 와스크 바로가기가 서비스와 게임 실행기(또는 Battle.net)를 함께 여는 방식 `[미검증]`(둘 다 시험한 것이 없다).
- 트레이를 끈 뒤 게임에서 질문하면 답이 오지 않는다. 애드온의 서비스 연결 상태 표시(docs/11 42절)가 이 경우를 알려 준다.

### 11.3 라이브러리

| | pystray(권고) | infi.systray | pywin32 | ctypes 직접 |
|---|---|---|---|---|
| 라이선스 | LGPL-3.0 | BSD-3 | PSF | 없음 |
| 상태 | 0.19.5(2023-09), 저장소 마지막 변경 2025-03 | 0.1.12.1, 정체 | 312(2026-06) | |
| 추가 크기 | 작다(Pillow 는 이미 필요) | 작다 | wheel 6.9MB | 0 |
| 직접 쓸 코드 | 적다 | 적다 | 메시지 루프 100줄대 | 200줄대 |
| macOS(후순위) | 지원한다고 알려진 후보 `[미검증]` | Windows 전용 | Windows 전용 | Windows 전용 |

근거 `[인용 PK 5, E3]`. pystray 를 권한다. 유지 상태가 느린 점은 위험으로 적는다. LGPL-3.0 의 이행은 36d 3절이다.

### 11.4 구현 (P4c) `[관찰]` `[설계 판단]`

구현은 `wask/tray.py`(pystray 와 Pillow 를 지연 import 하는 유일한 모듈, 메뉴 항목 표현과 아이콘 읽기), `wask/tray_app.py`(메뉴 동작, 상태 줄, 첫 실행 안내, 종료 순서), `wask/service_control.py`(제어 파일)다. 조립은 `cli._cmd_tray` 가 하고 `tray_app` 은 필요한 함수를 `Deps` 로 주입받는다(`app`·`app_window` 같은 셸 모듈을 직접 부르지 않는다). 수정한 기존 코드는 `cli.py`(`--window-only`, `--open-path`, 기본 동작을 트레이로), `app.py`(`open_path`), `service.py`(제어 파일 읽기와 멈춤)다.

| 항목 | 동작 | 근거 |
|---|---|---|
| 기본 동작 | `wask app`·`waskw` 는 트레이 프로세스다. 순서: (1) 트레이 뮤텍스(`Local\wask-tray-<변형>-<쓰기 위치 해시 8자>`, 창 뮤텍스 이름의 접두만 바꾼 것)를 얻는다. 얻지 못하면 트레이가 이미 있으므로 새 트레이를 만들지 않고 창 프로세스 경로(10절)로 가서 창을 열거나 앞으로 가져온다. (2) 서비스를 확인·시작한다(10절의 `ensure_service`, 못 띄우면 풍선으로 알리고 종료 코드 1). (3) 아이콘을 만들어 메인 스레드에서 pystray 루프를 돈다. (4) 아이콘이 보이면 상태 갱신 스레드, 첫 실행 안내, 첫 창 열기를 한다. `--no-window` 와 `--window-only` 는 트레이 없이 10절의 동작이다 | 시험 `RunTest`, `CliTrayTest` |
| 프로세스 모델 | 트레이 프로세스(pystray, 메인 스레드), 서비스(분리 프로세스, `CREATE_NO_WINDOW`), 창(별도 프로세스, `python -X utf8 -c "…main_gui" --window-only …`). 서비스를 트레이의 스레드로 품지 않는 이유 `[설계 판단]`: 서비스 코드와 답 캐시 앵커를 건드리지 않고(`wask serve` 는 그대로다), 트레이가 죽어도 서비스와 게임 질문이 이어지며, 다음 트레이가 같은 서비스(`service.json`)를 다시 쓴다. 대가: `종료` 가 서비스를 끄는 길이 따로 필요하다(아래 제어 파일) | 시험 `TrayProcessTest`: 가짜 트레이로 `종료` 를 눌러 실제 `--fake` 서비스가 꺼지고 `service.json` 이 지워짐 |
| 창 열기 | `열기` 는 창마다 새 프로세스를 띄운다. 이미 창이 있으면 그 프로세스가 창 뮤텍스를 얻지 못해 기존 창을 앞으로 가져오고 끝난다(10절). 트레이는 띄운 창 프로세스를 기억해 `종료` 때 닫는다 | 시험 `MenuTest` |
| 제어 파일 | `<쓰기 위치>/control.json`(`service.json` 옆): `{"schema":1,"started":<서비스 started>,"seq":<증가 번호>,"cmd":"pause\|resume\|stop"}`. 서비스(`service_control.Receiver`)가 0.25초 간격으로 파일 크기·수정 시각이 바뀌었을 때만 읽고, `started` 가 자기 시작 시각과 같고 `seq` 가 마지막으로 처리한 값보다 클 때만 따른다(지난 서비스의 낡은 파일과 되풀이를 무시). 쓰기는 임시 파일 뒤 바꿔치기(원자적)이고 `seq` 는 시각(마이크로초)과 이전 값+1 중 큰 값이다(이전 값이 상한 2^53 에 닿았으면 잇지 않고 시각을 쓴다. 이어 가면 수신자가 거절하는 값이 되기 때문이다. 한계: 실행 중인 수신자가 이미 `seq` 가 2^53 인 파일을 읽었다면 이후의 `send` 는 시각 값이 더 작아 여전히 무시된다. 로컬 사용자가 파일을 일부러 이 값으로 쓰는 적대적인 경우이고, 이때 `종료` 는 제어 파일에 응하지 않은 서비스를 15초 뒤 강제 경로로 끝낸다). 읽을 때 `seq` 는 0 이상 2^53 이하의 정수만 받는다(그 밖의 값이 든 파일은 명령 없음으로 보고, 거대한 값이 마지막 `seq` 를 밀어 올려 뒤의 정상 명령을 가리지 못하게 한다). 대시보드 서버는 읽기 전용으로 두고(docs/33 의 FE 방침) 새 쓰기 길을 만들지 않는다 | 시험 `ServiceControlTest`, `ServicePauseTest`. 서비스 코드 변경은 `EPOCH_FILES` 와 `EPOCH_SERVICE_NAMES` 밖이라 답 캐시 epoch 가 그대로다(`a1760857daba`, 시험 `test_cache_route`) |
| 멈춤 | `pause` 이후 새 `Q` 프레임은 처리하지 않고 로그에 "질문 처리가 멈춰 있어 질의를 받지 않았습니다"를 남긴다(대기열에 쌓지 않는다). 이미 받은 질의는 끝낸다. `/api/state` 의 `paused` 가 상태 줄에 쓰인다. `resume` 이후 도착한 질의부터 처리한다. 멈춘 동안 게임에서 보내는 질문은 응답 없이 버려지고(다시 보내지 않는다), 애드온은 약 25초 뒤 "백엔드 응답이 없습니다(서비스 확인 필요)"(`Query.lua` 의 `IDLE_TEXT`)를 보여 준다 `[관찰: 문구와 상수는 코드, 25초는 애드온 대기 시간 설정값이고 실제 화면은 확인하지 않았다]`. 멈춤 중이라는 사실은 사용자가 트레이 상태 줄과 툴팁에서만 안다. 서비스가 멈춤을 애드온에 알리는 응답 프레임은 만들지 않았다 `[설계 판단]`: 애드온 문구와 프레임 규약(docs/11)은 이 단계의 범위 밖이다. 후속 후보: 멈춤 중 질문에 전용 안내 프레임, 상태 줄에 마지막으로 버려진 질문 수 `[미검증]` | 시험 `ServicePauseTest` |
| `종료` 순서 | 정리는 별도 스레드에서 한다(메뉴 콜백이 메시지 루프를 막지 않게). (1) 창: 우리가 띄운 창 프로세스에는 닫기 요청(`taskkill /PID`)을 보내고 6초 기다린 뒤 남으면 `terminate`, 그래도 남으면 `kill` 한다(`Popen` 핸들을 쥐고 있어 pid 가 재사용될 수 없다). 다른 곳(두 번째 실행)이 연 창은 `app.json` 의 pid 를 **기록한 생성 시각과 실행 파일 전체 경로가 지금 그 pid 의 것과 정확히 같을 때만**(아래 `프로세스 정체` 행) 닫기 요청을 보내고, 응하지 않으면 끝내기 직전에 한 번 더 확인한 뒤 그 프로세스 하나만(`taskkill /F`, `/T` 없이) 끝낸다. 하나라도 다르거나 기록에 정체가 없거나 읽지 못하면 아무것도 보내지 않고 "기록한 생성 시각·실행 파일과 달라 건드리지 않고 기록을 지웁니다"를 로그에 남기고 `app.json` 을 지운다. (2) 서비스: 제어 파일에 `stop` 을 쓰고 락이 풀릴 때까지 15초 기다린다(제어 파일을 쓰지 못하면 곧바로 다음). 응하지 않으면 **처음 읽었을 때 적어 둔 서비스의 정체가 지금도 그 pid 의 것일 때만** `taskkill /F /T` 로 서비스 프로세스 트리를 끝내고 3초 기다린다(`/T` 는 서비스가 띄운 `claude`·MCP 자식도 함께 끝내려는 것이고 서비스에만 쓴다). 정체가 달라졌거나 읽지 못했으면 끝내지 않고 사실만 로그에 남긴다. (3) 아이콘 제거(`stop()`) 뒤 프로세스가 끝난다. 앞 단계가 예외를 내도 (3)은 실행한다. 서비스가 `stop` 으로 끝날 때(`AskService.stop`)는 진행 중인 질문 상태(`_active`)에 든 `claude` 와 그 자식(MCP 서버)을 기존 취소 경로의 트리 종료(`claude_runner.kill_tree`)로 먼저 끝낸다 `[설계 판단]`: 이 변경은 `EPOCH_SERVICE_NAMES` 에 든 함수 본문을 건드리지 않아 답 캐시 지문이 그대로다. **적용 범위는 `--fast-answer` 를 켠 병렬 경로(`_run_multi`)뿐이다.** 기본 설정(`fast_enabled=False`)의 단일 질문 경로는 `proc_holder` 를 넘기지 않아 `_active` 가 비어 있고 이 정리는 아무 일도 하지 않는다 `[관찰: 가짜 ask_fn 재현]`. 그래서 기본 경로에서는 일반 종료(제어 파일 `stop` 에 응한 종료) 때 진행 중이던 `claude` 자식이 상한 없이 남을 수 있다 `[미검증]`: 서비스 프로세스가 끝나면 호출의 제한 시간(`DEEP_TIMEOUT`)을 지켜 줄 감시자가 없고, 자식은 호출이 스스로 끝나거나 사용자가 끝낼 때까지 산다. 응하지 않아 `stop_service` 가 `taskkill /F /T` 로 끝내는 강제 경로만 트리 전체를 끝낸다. 실제 `claude` 로의 재현은 `[미검증]`. 단일 경로에 `proc_holder` 를 연결하는 일은 질문 경로 코드를 건드려 답 캐시 앵커 영향 평가가 필요하므로 P5 로 미룬다 | 시험 `ShutdownTest`(순서, 시간 제한, 강제 종료, 예외, 정체 확인), `StalePidProcessTest`(실제 프로세스와 실제 `taskkill`: 생성 시각이 다른 남의 `python.exe` 는 살고 기록과 같은 창 프로세스는 끝남), `TrayProcessTest`(실제 서비스와 말을 듣지 않는 창 프로세스) |
| 프로세스 정체 `[설계 판단]` | pid 만으로는 다른 프로그램의 재사용을 가릴 수 없고(창 프로세스가 비정상 종료해 낡은 `app.json` 이 남은 뒤 같은 pid 를 사용자의 다른 `python.exe`·Edge 가 받을 수 있다) 실행 파일 이름만으로도 가릴 수 없다. 정체는 `GetProcessTimes` 의 생성 시각(FILETIME 정수)과 `QueryFullProcessImageNameW` 의 전체 경로(소문자)다(`wask/proc_identity.py`, `OpenProcess` 는 `PROCESS_QUERY_LIMITED_INFORMATION` 만 쓴다). 창 프로세스가 `app.json` 을 쓸 때 자기 pid 의 정체를 `created`·`exe` 로 함께 적고(`app_lock.write_info`), 종료 때 지금 그 pid 의 정체가 기록과 정확히 같을 때만 닫기 요청이나 끝내기를 보낸다. 닫기 요청(`taskkill /PID`, WM_CLOSE)도 남의 창에 닿으므로 같은 조건 아래에 둔다. 트레이 모듈(`tray_app.py`)에서 `taskkill`·`kill_tree`·`kill_process`·`terminate`·`kill` 을 부르는 곳은 `close_windows`(창)와 `stop_service`(서비스) 둘뿐이고 시험이 이를 센다(시험은 `tray_app.py` 한 파일을 본다). 서비스 쪽의 기존 코드는 이 범위 밖이다: `executors/claude_cli.kill_tree` 는 취소·시간 초과 때 자기가 띄운 `claude` 트리를 끝내고(`taskkill /T /F`), `service.py` 는 질문별 상태의 `p.kill()` 로 자기 자식을 끝낸다. 이번 변경은 서비스가 끝날 때 같은 `kill_tree` 를 한 번 더 부르는 것뿐이다(M2). `taskkill` 인자는 시험 `TaskkillArgumentsTest` 가 그대로 단언한다(창에는 `/T` 가 없고 서비스에만 `/F /T`) `app.json` 이 가리키는 창을 앞으로 가져오는 두 번째 실행(10절 `단일 인스턴스`, `app_lock.activate_existing`)은 정체를 확인하지 않는다 `[관찰: 코드]`. 그 호출이 하는 일은 대상 창의 최소화 해제(`SW_RESTORE`)와 앞으로 가져오기이고, 포그라운드 잠금으로 거절되면 전역 Alt 키 누름·뗌을 한 번 보내 포그라운드 앱에 닿는다. 종료·닫기 메시지, 문자 키, 클릭은 보내지 않는다. 이 경로에 닿는 조건은 창 뮤텍스를 얻지 못했을 때뿐이라 낡은 `app.json` 의 pid 를 다른 프로그램이 쓰고 있는 이론상의 경합이고 영향은 경미하다. P4b 소유 로직이라 이번 단계에서는 바꾸지 않는다 `[설계 판단]` `[미검증: 실제 경합 재현은 하지 않았다]` | 시험 `ProcIdentityTest`, `ShutdownTest` |
| 제어 파일 방어 | 제어 파일의 어떤 내용도 서비스를 죽이지 못한다. 읽기는 64KB 상한(넘으면 열지 않음)을 두고 JSON 오류, 깊이 중첩(`RecursionError`), 큰 수(`OverflowError`), UTF-8 이 아닌 바이트, 형식 오류, NaN 을 모두 "받을 명령 없음"으로 바꾼다. 서비스 루프의 확인 호출(`AskService.poll_control`)도 예외를 막아 처음 한 번만 로그에 남기고 계속한다. 읽기가 일시적으로 실패(공유 위반)하면 서명(수정 시각, 크기)을 저장하지 않아 다음 확인(0.25초 뒤)에서 같은 파일을 다시 읽는다. 쓰기의 `os.replace` 는 수신자가 읽는 순간의 `PermissionError` 를 20ms 간격으로 최대 5번 다시 시도한다. 같은 방식으로 `app.json`(64KB 상한), `service.json`, 첫 실행 기록 `tray.json`(64KB 상한), `/api/state` 응답(1MB 상한)의 읽기도 `RecursionError`·`OverflowError` 를 형식 오류로 본다 | 시험 `ServiceControlTest`, `ServicePauseTest`, `ProcIdentityTest` |
| 트레이 없음 폴백 | `pystray`·`Pillow` 가 없거나 아이콘 루프가 시작하지 못하면 `TrayUnavailable` 로 로그를 남기고 트레이 뮤텍스를 놓은 뒤 창 프로세스 경로(10절)로 간다. 이때 서비스는 창이 닫혀도 산다 | 시험 `RunTest` |
| 알림 문구 | 풍선 알림과 메시지 상자에는 고정 문구만 쓴다. `OSError` 같은 예외의 문자열(경로와 사용자 이름이 들 수 있다)은 알림에 넣지 않고 `tray.log` 에만 남긴다(`file_log.say` 가 프로필 폴더 접두를 `%LOCALAPPDATA%` 같은 이름으로 바꿔 쓴다, 10.3). 예외는 서비스 시작 실패(`ServiceUnavailable`, 앱이 만든 정리된 문구)만 그대로 보여 준다 | 시험 `NoticeTextTest` |
| 첫 실행 기록 | `tray.json` 을 쓰지 못하면(읽기 전용 폴더, 권한 없음) 풍선을 보인 기록이 남지 않아 **실행할 때마다 첫 실행 안내가 다시 나온다**. 안내를 못 보게 막는 것보다 반복되는 쪽을 택했다 `[설계 판단]`. 쓰기 실패는 로그에 한 줄 남긴다 | 시험 `FirstRunNoticeTest` |
| 로그 | 트레이 프로세스의 `print` 와 오류는 `tray.log` 로 가고(`file_log`), 트레이가 띄운 창 프로세스의 출력은 `window.log` 로 간다(10.3). 종료 단계마다 한 줄을 남긴다. `로그 폴더 열기` 는 두 파일이 든 폴더를 연다 | 시험 `test_log_split` |
| 시험 | `test_tray` 의 가짜 `pystray` 가 메뉴 7항목, 기본 항목, 첫 실행 안내 한 번, 종료 순서, 폴백, 둘째 실행의 트레이 없음을 본다. 자동 시험은 실제 트레이 아이콘, 풍선 알림, 메시지 상자, 탐색기, 브라우저, pywebview 창을 띄우지 않는다. `test_tray` 의 모든 시험은 시작할 때 `app.show_error`·`os.startfile`·`webbrowser.open` 을 기록용 가짜로 바꾸고 `sys.modules["pystray"]` 에 감시 모듈을 두며, 끝날 때 기록이 비어 있지 않으면 실패한다(시험 `GuardTest`). 창 프로세스를 띄우는 `spawn` 은 가짜 아니면 `python -c sleep` 이다 | |

`[미검증: 화면 확인]`: 아이콘의 위치와 모양(Windows 11 의 오버플로 영역), 메뉴의 모습, 풍선 알림이 실제로 나오는지, 아이콘 클릭이 `열기` 를 부르는지, `종료` 뒤 알림 영역의 잔상, 제어 파일 방식의 `종료` 가 실제 게임 중에도 15초 안에 끝나는지.

## 12. 서명 없는 시작 파일과 Smart App Control

- 우리가 서명할 대상이 없다. 시작 파일은 uv 가 만들고 Python 은 uv 가 받는다. 둘 다 서명이 없고, SAC 는 판단이 불확실하면 유효한 서명만 허용하며 앱별 예외가 없다 `[인용 PK 2.3]`.
- 이 PC 의 SAC 는 꺼져 있다(`VerifiedAndReputablePolicyState`=0). uv 가 만든 GUI·콘솔 시작 파일과 uv 관리 Python 은 서명이 없고 이 PC 에서 막히지 않았다. SAC 를 켠 환경은 확인하지 못했다 `[관찰 P4-0]`, `[미검증]`.
- uv 는 시스템에 Python 3.13 이 있어도 서명 없는 uv 관리 Python(3.11.16)을 골랐다. `uv tool install --python <python.org 설치판 python.exe>` 로 설치하면 서명이 유효한 Python 을 가리키고 시작 파일도 정상 동작했다(우회가 성립한다) `[관찰 P4-0]`. GUI 시작 파일은 3단 프로세스다: 시작 파일 → `Scripts\pythonw.exe`(uv 트램펄린) → 기반 `pythonw.exe` (9절 갱신 헬퍼가 기다릴 프로세스의 범위).
- 이 PC 의 SAC 상태와 실제 차단 여부는 확인하지 못했다 `[미검증]`. uv 가 자신의 Python 실행 파일에 서명을 넣겠다고 밝혔으나 시점은 없다 `[인용]`.
- 안내(랜딩의 문제 해결 절): 증상(설치는 됐는데 `wask` 가 실행되지 않고 Windows 보안 알림이 뜬다), 확인 방법(Windows 보안 > 앱 및 브라우저 컨트롤 > 스마트 앱 컨트롤), 우회(python.org 의 공식 설치판 Python 을 깔고 uv 가 시스템 Python 을 쓰게 해서 다시 설치). uv 의 정확한 옵션은 P3 에서 확인해 적는다 `[미검증]`. SAC 를 끄라고 안내하지 않는다(끄면 다시 켤 수 없다고 알려져 있다 `[미검증]`).
- gui-scripts 시작 파일만 막히는 환경: 바로가기 대상을 콘솔 시작 파일(`wask app`)로 바꾸는 선택지를 `wask install` 에 둔다(콘솔 창이 잠깐 보인다).
- P3·P4 의 시험 항목: SAC 가 켜진 Windows 11 환경에서 설치와 실행. 환경을 구하지 못하면 `[미검증]` 으로 남기고 베타 안내에 그 사실을 적는다.

## 13. 게시 보안과 릴리스 절차

원칙: 올린 것은 되돌릴 수 없다고 보고 움직인다.

| 항목 | 내용 |
|---|---|
| 계정 | PyPI 와 TestPyPI 는 계정이 따로다. 둘 다 2단계 인증이 의무다 `[인용 PK 9]`. 로그인, 코드 발급, 게시 설정은 Aside 와 협업한다(13.1절) |
| 게시 방식 | 첫 업로드는 로컬에서 API 토큰으로 한다(`uv publish` 또는 `twine upload --config-file .pypi/.pypirc`). 토큰 `wask-publish`(업로드 권한, 계정 전체 범위)는 Aside 가 발급해 저장소 루트의 `.pypi/`(git 제외)에 두었다 `[관찰 2026-12-06, Aside 보고]`. 업로드는 매번 사용자의 승인 뒤에 한다 `[설계 판단]`. 첫 업로드 뒤에는 토큰을 `wow-ask` 전용으로 바꾸거나 Trusted Publishing(저장소에 토큰을 두지 않는다. 워크플로에 `id-token: write`, `pypa/gh-action-pypi-publish` 또는 `uv publish`)으로 옮긴다. 옮길 때 게시 작업에 사람의 승인을 거는 환경 보호를 건다 `[설계 판단]` |
| 순서 | 로컬 폴더 인덱스 설치 시험 → TestPyPI 게시와 설치 시험 → PyPI 게시. TestPyPI 와 PyPI 를 섞어 설치할 때의 인덱스 옵션은 P3 에서 확인한다 `[미검증]` |
| 제품 버전 통합 | 서비스(대시보드 하단 줄의 버전), 애드온 두 개(`WowAsk`, `WowAskDevTools`), 휠은 같은 숫자 하나다. 하나라도 오르면 모두 같이 오른다. 단일 원천은 `wask.__version__`(`tools/wowf_ask/wask/__init__.py`)이고, 서비스 `VERSION` 과 휠 메타데이터는 거기서 가져온다. 올릴 때는 `python -X utf8 tools/bump_version.py <새 버전>` 한 줄이다(바꿀 내용을 diff 로 보이고 쓴 뒤 애드온 TOC 두 개, `Core.lua` 의 `A.VERSION`, README 상태 배지를 올리고 `Core/BuildInfo.lua` 와 `site/` 를 다시 만든다. `--dry-run` 은 diff 만 보인다). `--check` 와 `tools.test_version_sync` 가 일치를 본다. 개발 도구 애드온도 `-dev` 꼬리 없이 같은 숫자를 쓴다. MCP 서버 버전(`SERVER_INFO`), 프로토콜 번호, 데이터 팩 버전은 제품 버전이 아니라 이 도구의 대상이 아니다 |
| 버전 | `0.1.0` 부터의 일반 버전(사전 릴리스 표기를 쓰면 설치 명령에 옵션이 더 필요해질 수 있다 `[미검증]`). 데이터 버전은 매니페스트에 날짜 기반으로 적는다 |
| Claude Code 버전을 올릴 때 | `connect/claude_fetch.py` 의 `RELEASES` 표(버전·크기·sha256)를 Anthropic 공식 `manifest.json` 의 값으로 갱신하고 같은 와스크 릴리스에 싣는다(36g 5.3). 표의 값과 같은 파일만 설치하고 실행 중에 최신 버전을 조회하지 않는다. Authenticode 서명 검증(`verify_signature`)은 기본 꺼짐이다 |
| 게시 전 검사 | wheel 파일 목록 골든, wheel 안에서 개인정보 패턴 검색(사용자 홈 경로, 계정 폴더 이름 형태), 고지·라이선스 파일 존재, 크기, 새 환경 설치·갱신·롤백 |
| 잘못 올렸을 때 | 고친 다음 버전을 먼저 올린 뒤 잘못 올린 릴리스를 yank 한다. 삭제하지 않는다. yank 한 릴리스도 `==` 로는 설치된다. 같은 파일 이름은 다시 올릴 수 없으므로 "고쳐서 다시 올리기"는 없다 |
| 권리 문제로 내려야 할 때 | 36d 4절의 절차(그 내용을 뺀 새 버전 → 해당 내용을 담은 릴리스를 yank → 요청이 삭제까지 요구하면 삭제) |
| 프로젝트 삭제 | 하지 않는다. 삭제된 이름은 남이 가져갈 수 있다 `[인용 PK 9]` |

게시 전 점검 목록은 docs/33 7.2절과 `docs/release-audit.md` 에 있고 이 절은 거기에 위 표의 항목을 더한다.

### 13.1 계정, 코드 발급, 게시 설정의 실행 방식 (Aside 협업, 36 결정 12)

사용자 지시(2026-12-06): **"pypi login 및 코드발급등 배포는 asdie 와 협업하도록해"**. `asdie` 는 Aside 로 읽었다. 같은 날 후속 답에서 Q19 에 "권고대로"가 한 번 더 왔다(원 권고: 계정과 설정은 사용자가 만들고 게시 워크플로에 환경 보호(사람 승인)를 건다). 아래 `게시 승인 주체` 행의 환경 보호는 두 답이 모두 가리키는 것이다. 그 밖의 세부는 사용자가 정하지 않았고 `[설계 판단]` 이며, 두 답이 겹치는지의 확인은 36 의 7.3 Q22 다.

| 항목 | 내용 |
|---|---|
| 도구 | Aside(사용자의 로그인된 브라우저를 제어하는 에이전트). `aside exec --permission guard "<지시>"` 로 맡기고 `full-access` 는 쓰지 않는다. 사용자가 Aside 화면을 보면서 진행한다. 계정과 프로필은 사용자 본인의 것을 쓴다(`--account`, `--profile`). `aside exec` 의 옵션은 2026-12-06 에 `--help` 로 확인했다 `[관찰]` |
| Aside 가 화면에서 하는 일 | (1) TestPyPI·PyPI 의 로그인과 가입 화면으로 이동하고 비밀이 아닌 칸을 채운다. (2) 2단계 인증 설정 화면으로 이동한다. (3) 게시자(Trusted Publisher) 등록 화면에 프로젝트 이름 `wow-ask`, 저장소 소유자와 이름, 워크플로 파일 이름, 환경 이름을 입력한다. 첫 게시가 프로젝트를 만들므로 PyPI 의 "아직 없는 프로젝트(pending)" 게시자로 등록한다 `[인용 PK 9, 확인 필요]`. (4) GitHub 저장소의 환경 보호 규칙(필수 검토자)을 설정한다. (5) 게시 뒤 프로젝트 페이지와 릴리스 파일 목록을 읽어 확인한다. (6) API 토큰을 발급해 `.pypi/` 에 쓰고, 첫 업로드 뒤 전용 토큰으로 교체하고 이전 토큰을 삭제한다(`토큰 범위와 교체` 행) |
| 사용자가 직접 하는 일 | 비밀번호 입력, 2단계 인증 앱 등록과 인증 코드 입력, **복구 코드 보관**(비밀번호 관리자 등 저장소 밖), 이메일 인증 링크, 캡차, 약관 동의, 결제·권한 승인 화면. Aside 는 이 화면의 값을 입력하거나 읽지 않는다 |
| 제출 확정 | 되돌리기 어려운 제출(계정 생성, 게시자 등록, 환경 보호 규칙 저장, 게시 워크플로 승인)은 Aside 가 제출 직전에 멈추고 사용자가 화면을 확인한 뒤 누른다. 작업마다 대상, 입력할 값, 범위를 먼저 말하고 승인을 받는다 |
| 비밀 | 비밀번호, 인증 코드, 복구 코드는 지시문, Aside 결과 파일, 저장소, 메모리, 로그에 쓰지 않고 Aside 도 입력하지 않는다(사용자가 직접 한다). API 토큰은 Aside 가 발급 화면을 열어 값을 `.pypi/token` 과 `.pypi/.pypirc` 에만 쓴다(사용자 결정 2026-12-06, 36 결정 13). 토큰 값은 지시문, Aside 결과의 최종 답, 문서, 메모리, 대화에 옮기지 않는다. 에이전트는 업로드 명령에서만 파일을 읽어 환경 변수로 넘기고 값을 출력하지 않는다. `.pypi/` 는 `.gitignore` 에 있어야 하고 커밋 전에 `git status` 에 나오지 않는지 확인한다 |
| 토큰 범위와 교체 | 계정 전체 범위인 까닭은 `wow-ask` 가 PyPI 에 아직 없어 프로젝트 전용 토큰을 만들 수 없기 때문이다(Aside 보고). 첫 업로드가 끝나면 Aside 에 요청해 (1) `wow-ask` 전용 토큰 발급, (2) `.pypi/` 의 토큰 교체, (3) 계정 전체 토큰 삭제를 한다. 새 토큰도 `.pypi/token` 과 `.pypi/.pypirc` 에만 쓴다. 유출이 의심되면 바로 삭제한다(`https://pypi.org/manage/account/token/`). 인증 시험: 파일 없는 요청에 인증 오류(403)가 아니라 메타데이터 오류(400)가 돌아왔다 `[관찰 2026-12-06]`. 유효성의 최종 확인은 첫 업로드다 |
| 결과 기록 | Aside 결과의 최종 답(마크다운)만 `docs/results/` 에 노트로 저장하고 작업 로그는 저장하지 않는다. 저장 전에 비밀 패턴(토큰 접두 `pypi-`, 6자리 코드, 복구 코드 형태)과 계정 이메일·사용자 이름을 검색해 지운다 |
| 시점 | TestPyPI 계정과 게시자 등록은 P3b 전, PyPI 계정과 게시자 등록과 환경 보호는 P7 전이다. 각 작업 직전에 승인을 받는다. 그 전에는 외부 서비스에 쓰지 않는다. 이름은 게시 직전에 다시 조회한다(2절) |
| 에이전트의 몫 | Aside 지시문 작성, Aside 결과 읽기, 공개 읽기 조회(`https://pypi.org/pypi/wow-ask/json`)로 확인. 게시 워크플로와 `pyproject.toml` 변경은 컨펌 뒤에 구현한다 |
| 게시 승인 주체 | 사용자. 게시 작업의 환경 보호에서 필수 검토자를 사용자로 둔다 |
| 막힐 때 | 캡차, 추가 본인 확인, 약관 동의 화면에서는 Aside 가 멈추고 사용자에게 넘긴다. 우회하지 않는다 |
| 확인하지 못한 것 | 이 PC 의 Aside 가 두 사이트의 2단계 인증 설정, 게시자 등록, GitHub 환경 보호 화면을 실제로 조작할 수 있는지 시험하지 않았다 `[미검증]`. 두 사이트가 자동화된 브라우저 조작을 어떻게 다루는지 확인하지 못했다 `[미검증]` |

## 14. 애드온 이름 WowAsk 와 정식·dev 나란히 설치

사용자 결정(2026-12-06): 애드온의 정식 이름은 **WowAsk** 다. 정식과 dev 를 구분해 같은 PC 에 나란히 설치하고 쓰고 로컬에서 시험할 수 있어야 한다. CurseForge 에는 정식 `WowAsk` 만 올리고, 배포는 GitHub Actions 로 한다(릴리스 절차는 [37-curseforge-release](37-curseforge-release.md)).

| | 정식 | dev |
|---|---|---|
| 애드온 | `WowAsk` | `WowAsk-dev` |
| 서비스 | `WowAskService` | `WowAskService-dev` |
| 만드는 곳 | wheel 설치(`wask install` 이 패키지 안 애드온 폴더로 연결), CurseForge | 저장소 체크아웃에서 로컬 배포 스크립트(`tools/addon_deploy.py`) |

**필수 요구(사용자 확정 2026-12-06, 14.6):** 정식과 dev 가 같은 PC·같은 AddOns 에서 동시에 떠도 서로 충돌하지 않고, 서로 다른 버전(정식 설치본과 체크아웃 개발본)을 동시에 돌릴 수 있으며, 게임에 정식 애드온이 켜져 있으면 정식 서비스에만 연결된다(반대도 같다). 화면에 보이는 제품 이름은 브랜딩대로 "와스크"/"Wask" 이고 `WowAsk` 는 폴더·식별자·패키지 이름이다(사용자 결정 2026-12-06). 개발 도구 애드온 이름 `WowAskDevTools` 도 사용자가 확정했다.

아래 표의 세부 값은 `[설계 판단]` 이다. 애드온 쪽 결정이다. 서비스 쪽(서비스 이름, 시작 명령, 프레임 표지와 슬롯 이름을 변형별로 고르는 부분, 대시보드 포트)은 P3b 병합 뒤 별도 단계(14.5)에서 한다.

### 14.1 원칙: 이름은 애드온 폴더 이름 한 곳에서 정한다

소스는 `dev/WowAsk/` 하나다. 소스 안에는 변형별 사본이나 분기 파일이 없다. 모든 Lua 파일은 WoW 가 애드온마다 따로 주는 이름 공간(`local ADDON, A = ...`)을 쓰고(포에버 클라이언트가 이 이름 공간을 주는지는 mock 시험까지만 확인했다 `[미검증]`), 첫 파일 `Core/Core.lua` 가 폴더 이름 `ADDON` 으로 변형을 정해 변형별 값(14.2)을 `A` 에 둔다. 이름 끝이 `-dev` 이면 dev, 아니면 정식이다. 그래서 dev 배포는 **TOC 하나만 새로 쓰고** 나머지 파일은 소스 그대로 쓴다.

| 대안 | 택하지 않은 이유 |
|---|---|
| 소스를 둘 둔다(`dev/WowAsk`, `dev/WowAsk-dev`) | 같은 코드가 두 벌이 되어 고칠 때마다 맞춰야 한다 |
| 배포 때 Lua 본문의 이름을 글자 치환한다 | 치환 규칙이 코드 모양에 묶여 깨지기 쉽고, 배포본과 소스의 바이트가 달라 빌드 리비전(`A.BUILD`)과 시험이 배포본을 대표하지 못한다 |

### 14.2 이름 표

| 항목 | 정식 `WowAsk` | dev `WowAsk-dev` | 정하는 곳 |
|---|---|---|---|
| 폴더·TOC 파일 | `WowAsk/WowAsk.toc` | `WowAsk-dev/WowAsk-dev.toc` | 정식은 저장소 파일, dev 는 배포 스크립트가 만든다 |
| `## Title` / `## Title-koKR` | `Wow Ask` / `와스크` | `Wow Ask (dev)` / `와스크 (dev)` | TOC |
| 화면에 보이는 이름 옆 표시 | 없다(`A.NAME_TAG` 는 빈 글) | `(dev)`: 메인 창 제목 `와스크 (dev)`, 런처 툴팁, 설정 > 정보 탭 이름 줄, 채팅 머리말 | `Core.lua` 의 `A.NAME_TAG`(폴더 이름이 `-dev` 로 끝날 때만 ` (dev)`). 다른 파일은 글자를 쓰지 않고 이 값을 붙인다. 애드온 목록의 제목 꼬리(TOC `Title`, 슬롯 TOC)와 같은 글이다. 정식 폴더(`WowAsk`, wheel 에 담기는 사본 포함)는 폴더 이름으로 정식이 되어 붙지 않는다 |
| `## SavedVariables` | `WowAskDB` | `WowAskDevDB` | TOC, 코드는 `A.SV` 로 읽는다 |
| 전역 Lua 표 | `WowAsk` | `WowAskDev` | `Core.lua` 가 `_G[A.GLOBAL] = A` 로 내보낸다(하이픈은 Lua 식별자에 쓸 수 없어 `-dev` 를 `Dev` 로 쓴다). 매크로·`/dump`·개발 도구가 이 이름으로 찾는다 |
| 이름 붙은 프레임 | `WowAskEventFrame`, `WowAskLauncher` 등 | `WowAskDevEventFrame` 등 | `A.GLOBAL .. "<접미>"` |
| 슬래시 명령 | `/wask`, `/wowfask`, `/wfa`, `/와스크`(키 `WOWASK`) | `/waskdev`, `/wfd`(키 `WOWASKDEV`) | `Core.lua` 의 변형 표. 두 변형이 함께 켜져도 명령과 키가 겹치지 않는다. 안내 문구 속 명령은 `A.L` 이 보일 때 변형의 명령으로 바꾼다(`A.SlashText`, 번역 키는 정식 명령 그대로) |
| 아이콘·글꼴 경로 | `Interface\AddOns\WowAsk\Media\…`, `…\WowAsk\Fonts\…` | `Interface\AddOns\WowAsk-dev\Media\…` | `"Interface\\AddOns\\" .. ADDON .. …`. TOC 의 `## IconTexture` 는 배포 스크립트가 폴더 이름으로 쓴다 |
| 로케일 | `Locale/En_*.lua` | 같은 파일 | 변형과 무관하다 |
| 창 층 순서 등록부 | 전역 `WaskZOrder`(두 변형이 공유) | 같은 전역 | `Core/Core.lua`(UI 층 순서 구역). 함께 로드되면 애드온 단위 묶음으로 쌓이고 가장 최근에 누르거나 연 애드온이 위다. 하나만 로드되면 층 값은 바뀌지 않는다(`dev/WowAsk/README.md` "UI 층 순서") |
| 슬롯 애드온(256개) | `WowAskSlot001`~`256`, 전역 `WowAskSlotData` | `WowAskDevSlot001`~`256`, 전역 `WowAskDevSlotData` | 애드온은 `A.SLOT_PREFIX`, `A.SLOT_DATA` 로 읽는다. 슬롯 폴더는 `python -X utf8 -m wask.slots init [--variant dev]`(`tools/wowf_ask` 폴더에서) 와 `tools/addon_deploy.py`(배포 때 그 변형의 슬롯을 만들고 연결한다)가 만든다. 이름 표는 `wask.slots.VARIANTS` 와 `tools/addon_deploy.VARIANTS` 에 있고 `tools/test_addon_deploy.py` 가 `Core.lua` 의 값과 대조한다 |
| 로그 프레임 표지 | `WFA\|1\|` | `WFD\|1\|` | `A.MARKER`. 두 변형이 같은 `Logs\General.log` 에 쓰므로 표지로 갈라 읽는다 |
| `## X-Curse-Project-ID` | 있다 | 없다(배포 스크립트가 지운다) | CurseForge 앱이 dev 폴더를 자기 프로젝트로 여기지 않게 한다 |
| 빌드 리비전 `A.BUILD` | 소스 빌드 | 같은 값 | `Core/BuildInfo.lua` 는 소스의 `WowAsk.toc` 와 파일로 만든다. dev 는 같은 소스를 쓰므로 같은 빌드를 보인다 |
| 라이선스 탭의 전문 위치 | `WowAsk/Fonts/OFL.txt` 등 | `WowAsk-dev/Fonts/OFL.txt` 등 | 생성 자료 `Core/LicenseData.lua` 는 정식 폴더 기준이고, 화면(`UI/License.lua`)이 첫 폴더를 `A.ADDON` 으로 바꿔 보인다 |

애드온과 서비스 사이의 통로가 섞이지 않는 방법: 애드온 → 서비스는 `General.log` 의 프레임이고 표지(`WFA`/`WFD`)로 가른다. 서비스 → 애드온은 슬롯 애드온이고 폴더 이름과 전역 표가 변형마다 달라 서로의 슬롯을 읽지 않는다. 게임 호출 왕복 파일(`rpc_dir`)과 답 캐시 같은 쓰기 데이터는 서비스마다 쓰기 폴더가 다르다(정식은 사용자 데이터 폴더, dev 는 저장소 `data/ask/`, 5.2).

### 14.3 개발 도구 애드온 이름: `WowAskDevTools`

NPC 이름 수집용 개발 전용 애드온(배포하지 않음)은 `WowAskDevTools` 다(전역 `WowAskDevTools`, `## SavedVariables: WowAskDevToolsDB`, 소스 `dev/WowAskDevTools/`). dev 빌드 `WowAsk-dev` 와 이름이 겹치지 않게 하고, 하는 일(개발용 도구)을 이름에 드러낸다. `## OptionalDeps: WowAsk-dev, WowAsk` 로 둘 뒤에 로드되고 `WowAskDev` 가 있으면 그것에, 없으면 `WowAsk` 에 붙는다. 수집은 개발 실행기(`python -m wask_dev serve`)로 띄운 서비스에서만 켜진다(5.6).

### 14.4 로컬 배포

| 변형 | 방법 |
|---|---|
| dev | `python -X utf8 tools/addon_deploy.py --variant dev --addons <AddOns 폴더>`. `<AddOns>/WowAsk-dev/` 에 `WowAsk-dev.toc` 를 쓰고, 소스의 하위 폴더(`Core`, `UI` 등, `tests` 제외)를 junction 으로 연결한다(`--mode copy` 는 복사). 소스를 고치고 `/reload` 하면 바로 반영된다. 슬롯은 `--slots-root`(기본 `dev/WowAskDevSlots`)에 `WowAskDevSlot001`~`256` 을 만들고 같은 AddOns 에 연결한다. `--remove` 는 이 스크립트가 놓은 것만 지운다(링크는 대상이 소스나 슬롯 원본 폴더 아래일 때만 링크만 지운다, `uninstall.ps1` 과 같은 기준). `--addons` 는 이름이 `AddOns` 인 폴더만 받고, `Wow.exe` 가 실행 중이면 대상과 무관하게 멈춘다 |
| 정식 | wheel 설치 뒤 `wask install`(7절). 체크아웃에서 정식 이름으로 시험할 때는 `--variant prod`(폴더 `WowAsk`, 저장소의 `WowAsk.toc` 그대로)이고 `install.ps1 -Variant prod` 가 이를 부른다 |

- 클라이언트가 하위 폴더 junction 으로 이루어진 `WowAsk-dev` 를 읽는지는 게임에서 확인하지 않았다 `[미검증]`. 읽지 못하면 `--mode copy` 를 쓴다.
- 체크아웃을 가리키는 정식 이름 연결(`install.ps1 -Variant prod`, `--variant prod --mode link`)에는 소스 TOC 의 `## X-Curse-Project-ID` 가 그대로 보인다. CurseForge 앱이 이 폴더를 자기 프로젝트로 보고 갱신하면 저장소의 `dev/WowAsk` 에 쓸 수 있다 `[미검증]`. 체크아웃 연결을 둔 동안에는 CurseForge 앱이 `WowAsk` 를 관리하지 않게 한다(앱에서 이 애드온을 설치·갱신하지 않는다).
- 같은 이름의 폴더가 다른 대상(다른 junction, 일반 폴더)으로 이미 있으면 덮어쓰지 않고 멈춘다. 두 변형은 폴더·TOC·전역·저장 변수·슬래시·슬롯 이름이 모두 달라 같은 AddOns 에 둘 다 있어도 서로 덮어쓰지 않는다(시험 `tools/test_addon_deploy.py`).
- 게임 폴더에 쓰는 것은 사용자가 이 스크립트를 직접 실행했을 때뿐이다.
- `tools/wowf_ask/install.ps1`·`uninstall.ps1` 은 체크아웃의 개발 흐름이고 기본 배포가 `WowAsk-dev` 다(14.8). `uninstall.ps1` 은 옛 이름의 연결(`WowfAsk`, `WowfAskSlot001`~`256`, 대상이 없어진 연결 포함)도 지운다.

### 14.5 서비스가 변형별로 정하는 것

| 항목 | 내용 |
|---|---|
| 프레임 표지 | 서비스의 `MARKER`(`WFA\|1\|`)를 변형별로 고른다(정식 `WFA`, dev `WFD`) |
| 슬롯 이름과 폴더 | 서비스가 슬롯을 쓸 때 변형별 접두(`WowAskSlot`/`WowAskDevSlot`)와 전역 표 이름을 쓴다. dev 슬롯 폴더 `dev/WowAskDevSlots` |
| 서비스 이름과 시작 명령 | `WowAskService`, `WowAskService-dev`. wheel 이름·명령(`wow-ask`/`wask`)과의 관계 |
| 대시보드 포트 | 변형과 무관하게 18000 부터 비어 있는 첫 포트(18000번대가 모두 점유되면 19000번대, FE 전용, 14.8) |

서비스는 위 값을 변형 하나로 정한다. `WowAsk-dev` 는 `WowAskService-dev` 와, 정식 `WowAsk` 는 `WowAskService` 와만 대화한다(14.6, 14.8).

### 14.6 정식·dev 동시 실행 (필수 요구)

**짝을 정하는 규칙.** 애드온과 서비스의 짝은 이름 규칙 하나로 정한다. 정식 애드온 `WowAsk` 는 `WFA|1|` 표지로 쓰고 `WowAskSlot001`~`256` 을 읽는다. dev 애드온 `WowAsk-dev` 는 `WFD|1|` 로 쓰고 `WowAskDevSlot001`~`256` 을 읽는다. 정식 서비스는 `WFA` 프레임만 읽고 `WowAskSlot*` 에만 쓰며, dev 서비스는 `WFD` 프레임만 읽고 `WowAskDevSlot*` 에만 쓴다. 두 서비스가 같은 `Logs\General.log` 를 읽어도 상대 애드온의 프레임은 표지가 달라 무시되고, 답은 상대 애드온이 읽지 않는 슬롯 폴더에만 간다. 개발자가 정식 애드온으로 게임을 하는 동안 dev 서비스가 떠 있어도 정식 서비스만 답한다(14.8).

| 분리할 것 | 정식(`WowAskService`) | dev(`WowAskService-dev`) | 지금 상태 |
|---|---|---|---|
| 애드온 폴더·TOC·전역·SavedVariables·슬래시·프레임 이름 | 14.2 정식 열 | 14.2 dev 열 | 애드온 구현됨, 시험 `tools/test_addon_deploy.py` |
| 로그 프레임 표지 | 읽기 `WFA\|1\|` | 읽기 `WFD\|1\|` | 서비스가 자기 변형의 표지만 읽는다(`wask.service.MARKERS`, `parse_frame(line, variant)`) |
| 슬롯 폴더와 이름 | `<쓰기 루트>\slots\WowAskSlot*` | 저장소 `dev/WowAskDevSlots/WowAskDevSlot*` | `SlotStore(variant=…)` 가 서비스의 변형을 정한다. `wask.slots` 명령의 기본 폴더도 변형을 따른다(`--variant dev` 는 `dev/WowAskDevSlots`) |
| 게임 호출 왕복(RPC)·수집 폴더 | `<쓰기 루트>\ask\rpc\` | 저장소 `data/ask/rpc/`(수집 `data/ask/collect/`) | 배치(5.2)가 이미 다르다 |
| 답 캐시·비용·질의 기록·프로필·스레드·아이콘 캐시 | `<쓰기 루트>\ask\` | 저장소 `data/ask/` | 배치가 이미 다르다 |
| 로컬 DB | `<쓰기 루트>\db\<버전>\local.sqlite`(읽기 전용 연결) | 저장소 `data/db/local.sqlite` | 둘 다 `mode=ro` 로만 연다 |
| 빈 작업 폴더(sandbox) | 설치 환경 `<쓰기 루트>\sandbox`, 체크아웃에서 정식을 돌리면 `%LOCALAPPDATA%\wowf_ask\sandbox-<쓰기 루트 해시>` | `%LOCALAPPDATA%\wask-dev\sandbox-<쓰기 루트 해시>` | 쓰기 루트마다 다르다(14.8) |
| 대시보드 포트 | 18000 부터 비어 있는 첫 포트(18000번대가 모두 점유되면 19000번대) | 같은 규칙 | FE 전용, 실행마다 바뀐다(14.8) |
| 로그·설정·창 저장소·vault | `<쓰기 루트>\…`(P4·P5) | 저장소 `data/ask/…` | 만들 때 이 표의 규칙을 따른다 |
| 단일 실행 락·pid 파일 | `<쓰기 루트>\service.lock` | 저장소 `data/ask/service.lock` | 같은 쓰기 위치의 서비스는 하나만 뜬다(`wask/single_instance.py`). 정식과 dev 는 서로 막지 않는다(14.8) |
| 프로세스·창·트레이 이름 | `WowAskService` | `WowAskService-dev` | 콘솔 제목·로그·`wask doctor`·대시보드 `state()` 에 보인다. 앱 창 제목은 정식 `와스크`, dev `와스크 (dev)` 로 짧게 둔다(10절 `[설계 판단]`). 트레이 아이콘의 풍선 제목과 툴팁 첫머리도 같은 짧은 이름이고 툴팁은 `<이름> · 서비스 실행 중 · 게임 연결됨` 모양이다(11.4) |
| 시작 명령 | 설치 환경의 `wask`/`waskw` | 체크아웃의 모듈 실행 | 체크아웃은 `tools/wowf_ask` 에서 `python -X utf8 -m wask serve`(기본 dev, 정식 이름은 `--variant prod`). 설치 환경은 `wask serve` |

**서로 다른 버전.** 정식은 wheel 설치본(설치 환경 배치, 읽기는 패키지 폴더), dev 는 체크아웃(개발 배치)이라 코드·자원·쓰기 위치가 처음부터 다르다. 애드온도 정식은 패키지 안 애드온 폴더로, dev 는 체크아웃 소스로 연결되므로 두 버전이 함께 있을 수 있다.

**서비스의 변형 구현(목록).**
1. 서비스에 변형 선택을 둔다(설치 환경 배치는 정식, 개발 배치는 dev 가 기본). 변형이 프레임 표지(`MARKER`), 슬롯 `SlotStore(variant=…)`, 슬롯 폴더 기본값, 대시보드 기본 포트, 프로세스·창 이름을 정한다.
2. `parse_frame` 이 변형의 표지만 받는다(dev 서비스가 `WFA` 를 무시).
3. 변형별 쓰기 루트 아래 단일 실행 락.
4. sandbox 는 쓰기 위치마다 따로 둔다.
5. 체크아웃의 기본 배포는 `WowAsk-dev`(`install.ps1`)이고 `tools/test_service_pair.py` 의 dev 서비스 시험(dev 서비스가 dev 애드온만 처리)이 켜져 있다.

**시험 `tools/test_service_pair.py`.** 같은 `General.log` 하나에 정식(`WFA`)과 dev(`WFD`) 애드온 프레임을 섞어 두고, `--fake` 서비스 두 개를 각자의 임시 저장소 루트와 OS 가 고른 임시 포트로 동시에 띄운다(떠 있는 실제 서비스의 포트는 쓰지 않는다). 단언: 둘 다 정상 종료, 같은 프로세스 안 Python 쓰기 계열 호출(감사 훅)이 각자 허용한 폴더 밖(상대 인스턴스 폴더 포함) 0건이고 자식 프로세스 실행·네이티브 라이브러리 로드(`subprocess.Popen`, `os.system`, `os.startfile`, `ctypes.dlopen` 등, 훅을 우회할 수 있는 통로)도 0건, 포트가 서로 다름, 게임 폴더 바뀌지 않음, 정식 짝 서비스가 정식 질의만 처리(`costs.jsonl` 의 질의 ID 와 슬롯 `Data.lua`). dev 짝 서비스도 dev 질의만 처리한다. 서비스는 정식 짝을 `--variant prod` 로, dev 짝을 기본 변형으로 띄운다.

### 14.7 확정한 것 (사용자 결정 2026-12-06)

| 항목 | 값과 이유 |
|---|---|
| SavedVariables 이전 | 하지 않는다. WoW 는 저장 변수를 애드온 폴더 이름별 파일(`WTF\Account\<계정>\SavedVariables\<폴더>.lua`)로 둔다고 알려져 있어(포에버에서 확인하지 않았다 `[미검증]`) 폴더 이름이 바뀌면 이전 파일을 읽지 않는다. 0.0.1 사용자는 대화 기록과 설정이 새로 시작한다. 이전하려면 WTF 파일을 옮겨야 하는데 이 저장소는 WTF 에 쓰지 않는다 |
| 슬래시 명령 | dev `/waskdev`, `/wfd`. 정식은 `/wask`, `/wfa`, `/와스크` 와 함께 `/wowfask` 별칭을 유지한다 |
| GPL-3.0 전문의 위치 | CurseForge zip 은 `WowAsk/LICENSE.txt` 를 담지만 저장소의 `dev/WowAsk` 와 체크아웃 연결에는 없다. 라이선스 탭은 와스크 항목의 전문을 저장소 경로(`LICENSE`)로 보인다. 이 차이를 받아들인다: 전문은 CurseForge zip 에만 넣고 저장소의 애드온 폴더에는 두지 않는다 |

### 14.8 서비스 변형 구현

14.5 와 14.6 목록의 내용(변형 선택, 표지, 슬롯, 포트, 락, sandbox, 이름, 체크아웃 기본 배포)이 모두 구현된 상태다.

**변형 선택.** 서비스는 변형(`prod` 정식 `WowAskService`, `dev` `WowAskService-dev`)을 하나 갖는다. 고르는 순서: `--variant`(`wask serve`, `wask doctor`, `wask install`, `python -m wask.report`) → 환경 변수 `WASK_VARIANT` → 배치의 기본(설치 환경 배치는 `prod`, 개발 체크아웃 배치는 `dev`). 잘못된 값은 오류다(서비스는 종료 코드 2). 변형이 정하는 값의 표는 `wask/wask_paths.py` 의 `VARIANTS` 한 곳이고, 값이 애드온 쪽(`wask.slots.VARIANTS`, `tools/addon_deploy.py`, `Core.lua` 의 `A.MARKER`)과 같은지는 `test_service_variant.VariantTableTest` 가 대조한다.

| 변형이 정하는 것 | 정식 `WowAskService` | dev `WowAskService-dev` |
|---|---|---|
| 읽는 프레임 표지(`wask.service.MARKERS`) | `WFA\|1\|` | `WFD\|1\|` |
| 슬롯 이름과 전역 표(`SlotStore(variant=…)`) | `WowAskSlotNNN`, `WowAskSlotData` | `WowAskDevSlotNNN`, `WowAskDevSlotData` |
| 슬롯 폴더 기본값 | 설치 환경 `<쓰기 루트>\slots`, 개발 체크아웃에서 정식을 돌릴 때 `dev/WowAskSlots`(`wask.slots init` 의 기본, `SlotStore()` 의 기본) | 개발 체크아웃 `dev/WowAskDevSlots`(`wask.slots init --variant dev` 의 기본), 설치 환경에서 dev 를 돌릴 때 `<쓰기 루트>\slots` |
| 설치 환경의 쓰기 루트 | `%LOCALAPPDATA%\wask` | `%LOCALAPPDATA%\wask-dev` |
| 단일 실행 락 파일(`Paths.lock`) | 설치 환경 `<쓰기 루트>\service.lock` | 개발 체크아웃 `data/ask/service.lock` |

- **프레임.** `parse_frame(line, variant)` 와 `encode_frame(..., variant)` 는 변형의 표지만 다룬다(기본 `prod`, 시험과 호환). `AskService` 의 변형은 받은 `SlotStore` 의 변형이다. 슬롯 이름과 표지가 따로 어긋날 수 없다(14.6 의 짝 규칙을 코드 한 곳으로 만들었다). `AskService.variant`, `service_name`, 대시보드 `state()` 의 `service`·`variant` 로 읽을 수 있다.
- **대시보드 포트는 FE 전용이고 실행마다 바뀐다**(`wask/ports.py`, `wask/service_info.py`). 서비스와 FE(대시보드·창·트레이)만 이 포트로 연결한다. 애드온·게임과 서비스는 포트가 아니라 로그 프레임과 슬롯 폴더로 통신한다. 기본(`--dashboard-port auto`)은 `127.0.0.1` 에서 18000, 18001, … 순서로 실제 bind 를 시도해 처음 성공한 **소켓을 그대로 대시보드에 넘긴다**(검사 뒤 bind 하는 경합이 없다. 18000~18999 를 먼저, 모두 점유면 19000~19999 로 이어서 시도하고 상한은 19999). 정식과 dev 는 변형별 번호가 없이 같은 규칙이라 함께 뜨면 서로 다른 포트를 얻는다. 8xxx 같은 4자리 고정 포트는 다른 프로그램이 점유할 가능성이 높아 쓰지 않는다. 숫자 N>0 은 고정이고 사용 중이면 오류, 0 은 OS 가 고르는 임시 포트(시험용)다. 포트를 얻지 못하면(고정 포트 사용 중, 18000~19999 소진) 종료 코드 6 으로 끝난다. **고정 포트를 가정하지 않는다**(북마크·고정 URL 안내 금지): 주소는 시작 로그의 `[ask] 대시보드: http://127.0.0.1:<포트>/`, `wask doctor`, `/api/state` 의 `dashboard_port`, 상태 파일로 안다.
- **콘솔 제목.** 서비스는 표준 출력이나 표준 오류가 콘솔(tty)에 붙어 있을 때만 창 제목을 서비스 이름으로 바꾼다(`SetConsoleTitleW`). 파이프·파일로 돌리는 실행(시험, `--fake` 점검, 자식 프로세스)은 ctypes 를 불러오지 않는다. 서비스가 상시 쓰는 네이티브 호출은 이것 하나뿐이고(`single_instance.pid_alive` 의 OpenProcess 는 시험에서만 쓴다), 실제 `claude` 실행 때의 CPU 측정(`claude_cli._cpu_times`, GetSystemTimes)은 시험 경로에서 실행되지 않는다.
- **상태 파일(발견 계약).** 서비스는 준비를 마치면 `<쓰기 루트>/service.json`(개발 체크아웃 `data/ask/service.json`, 락 파일 옆. `Paths.info_file`)에 `schema`, `service`, `variant`, `pid`, `started`, `version`, `port`, `url` 을 임시 파일 후 교체로 원자적으로 쓰고 정상 종료하면 지운다(대시보드를 끄면 `port`·`url` 은 null). 강제 종료로 남은 낡은 파일은 락으로 무효 판정한다: 락을 쥔 서비스가 있고 파일의 `started` 가 락 정보의 `started` 와 같을 때만 유효하다(pid 를 비교하지 않는다). 읽는 쪽은 `wask.service_info.read(paths)` 하나이고 `wask doctor`(`대시보드 포트` 줄), `wask.report`(`--port` 를 주지 않았을 때)가 쓴다. P4 의 창·트레이도 같은 계약으로 읽는다(`service.json` 이 없거나 `read` 가 None 이면 서비스가 떠 있지 않은 것이다).
- **개발 체크아웃의 기본이 dev 다.** 체크아웃에서 `python -X utf8 -m wask serve` 를 그냥 돌리면 `WowAskService-dev` 가 뜨고 `WFD` 프레임과 `WowAskDevSlot*` 를 쓴다. `install.ps1` 의 기본 배포가 `WowAsk-dev` 이므로 기본값 그대로 짝이 맞는다. 체크아웃을 정식 이름 `WowAsk`(`WFA`)로 쓰려면 `install.ps1 -Variant prod` 로 연결하고 서비스에 `--variant prod` 를 붙인다. 같은 저장소의 두 변형은 같은 `data/ask` 를 쓰므로 같은 락을 쓴다(함께 뜨지 않는다). 정식과 dev 를 동시에 돌리려면 정식은 설치 환경(wheel), dev 는 체크아웃이다(쓰기 위치가 처음부터 다르다).
- **어긋남을 알린다.** (1) 서비스가 자기 표지의 프레임은 한 번도 못 받고 상대 변형의 표지만 30초(`FOREIGN_GRACE_S`) 넘게 보면 한 번만 경고한다(`경고: WFD 프레임만 보이고 WFA 프레임은 없습니다 …`). 정식·dev 애드온이 함께 떠 있으면 자기 표지가 곧 오므로 경고하지 않고, 상대 프레임은 처리하지 않는다. (2) 변형이 환경 변수 `WASK_VARIANT` 에서 왔고 그 배치의 기본과 다르면 시작 줄 끝에 `[변형: 환경 변수 WASK_VARIANT, 이 배치의 기본 dev 와 다름]` 을 적는다(`wask_paths.variant_source`). (3) 개발 체크아웃 서비스가 같은 변형의 설치 환경 서비스(`%LOCALAPPDATA%\wask\service.lock` 또는 `wask-dev`)와 함께 뜨면 `경고: 같은 변형(prod)의 설치 환경 WowAskService 가 실행 중입니다 …` 를 시작 때 보인다(거부하지 않는다. 둘이 같은 표지를 처리해 답이 두 번 나올 수 있다). 판단은 그 락 파일을 읽기 전용으로 열어 잠금을 시도하고 푸는 것이다(`single_instance.held_by`, 쓰기 계열 호출이 없다).
- **단일 실행 락**(`wask/single_instance.py`). 같은 변형의 서비스를 같은 쓰기 위치에서 두 번 띄우면 두 번째는 `<락을 쥔 서비스의 이름> 가 이미 실행 중입니다(pid …)` 를 보이고 종료 코드 3 으로 끝난다. 정식과 dev 는 락 파일이 달라 서로 막지 않는다. 방식은 락 파일을 열어 둔 채 OS 의 파일 잠금(Windows `msvcrt.locking`, 그 밖 `fcntl.flock`)을 프로세스가 끝날 때까지 쥐는 것이다. 프로세스가 죽으면(강제 종료 포함) OS 가 잠금을 풀어 주므로 낡은 락 파일을 따로 회수하지 않고 pid 재사용도 문제가 되지 않는다. pid 로 살아 있는지를 묻는 방식은 쓰지 않았다(Windows 에서 `os.kill(pid, 0)` 은 그 프로세스를 끝낸다). 락 파일에는 안내용 정보(pid, 이름, 변형, 시작 시각)만 적고, 정상 종료하면 pid 를 비운다. 락 파일은 지우지 않는다. `wask doctor` 의 `서비스` 줄은 락 파일을 읽기 전용으로 열어 잠금을 시도하고 곧바로 푸는 방식(`single_instance.held_by`)으로 실행 중인지 판단하고, 락 정보의 이름·변형·pid 를 보인다(같은 저장소의 정식이 돌고 있으면 그 이름과 변형이 보이고 점검의 변형과 다르다는 말을 덧붙인다). pid 로 묻지 않는다. `--forget`·`--forget-thread` 실행도 같은 락을 잡는다: 서비스가 떠 있으면 `서비스를 끈 뒤 --forget / --forget-thread 를 실행하세요` 를 보이고 종료 코드 4 로 거부한다(실행 중인 서비스가 지운 것을 다시 저장해 되살리기 때문이다). 락 파일을 열 수 없으면(읽기 전용 위치, 권한, 락 자리에 폴더) traceback 없이 `락 파일을 열 수 없습니다(쓰기 위치 …)` 를 보이고 종료 코드 5 로 끝난다. **락 확인은 서비스 시작을 막지 않는다**(`held_by`, `wask doctor`·`wask.report`·`service_info.read`·시작 때 설치 환경 서비스 확인): Windows 는 잠금 구간(파일 첫 바이트)을 읽어 보아 다른 핸들의 잠금을 알므로 잠금을 잡지 않고 판정한다. 비잡금 질의가 없는 그 밖의 OS 는 공유 잠금을 잠깐 시도하므로 `acquire` 가 충돌하면 50ms 간격으로 3회 다시 시도한다(진짜 이중 시작은 최대 150ms 늦게 종료 코드 3 이 된다). 시험은 확인을 반복하는 프로세스와 시작·해제를 반복하는 프로세스를 함께 돌려 거짓 충돌 0건을 본다. 종료 코드: 2 옵션 오류, 3 이미 실행 중, 4 삭제 실행이 서비스와 겹침, 5 락 파일을 열 수 없음, 6 대시보드 포트를 얻지 못함.
- **sandbox 위치 결정.** dev 변형의 빈 작업 폴더는 `%LOCALAPPDATA%\wask-dev\sandbox-<쓰기 루트(저장소 또는 `--data-dir`)의 sha1 앞 8자>` 다(`wask_paths.checkout_sandbox_dir`). 이유: (1) 폴더 하나를 모든 인스턴스가 같이 쓰면(`%LOCALAPPDATA%\wowf_ask\sandbox`, 정식 변형의 위치) dev 인스턴스 둘이 같은 폴더를 쓴다. 쓰기 루트마다 폴더가 다르면 겹치지 않는다. (2) 저장소 아래(`data/ask/sandbox`)에 두면 안 된다: claude CLI 는 작업 폴더의 상위 폴더에서도 `CLAUDE.md` 와 `.claude` 를 읽으므로 폴더가 비어 있다는 전제(`claude_runner` 의 설명)가 깨진다. 개발 체크아웃에서 정식 변형을 돌릴 때도 쓰기 루트마다 다르다: `%LOCALAPPDATA%\wowf_ask\sandbox-<해시>`(워크트리 둘이 같은 폴더를 쓰지 않는다. 함수는 `wask_paths.checkout_sandbox_dir`). 서비스를 시작하지 않은 프로세스(평가·하네스)의 `wask_paths.active()` 기본은 정식 배치(슬롯 `dev/WowAskSlots`, sandbox `%LOCALAPPDATA%\wowf_ask\sandbox`)다. 설치 환경은 이미 쓰기 루트 아래 `sandbox\` 라서 변형별 루트(`wask`, `wask-dev`)가 곧 변형별 sandbox 다. `sandbox_dir()` 는 `claude_runner` 가 `wask_paths.active()` 에서 읽으므로 답 캐시 재료 파일(`EPOCH_FILES`)이 아니다.
- **이름 표기.** 서비스 시작 때 `[ask] WowAskService-dev: 변형 dev, 프레임 WFD|1|, 쓰기 위치 …` 를 찍고, `서비스 시작: WowAskService-dev, WFD|1| 프레임, …` 를 로그와 대시보드 로그에 보인다. Windows 콘솔이 있으면 콘솔 창 제목을 서비스 이름으로 한다(`SetConsoleTitleW`, 콘솔이 없는 실행에서는 아무 일도 하지 않는다. 화면에서 확인하지 않았다 `[미검증]`). 프로세스의 이미지 이름은 `python.exe` 그대로다(서비스 이름은 창 제목, 로그, `wask doctor`, 대시보드 `state()` 에 보인다). `wask doctor` 는 `서비스` 줄(이름, 변형, 표지, 쓰기 위치, 실행 중 여부)과 변형의 기본 포트·슬롯 이름·애드온 폴더(`WowAsk-dev` 는 폴더와 `WowAsk-dev.toc` 가 있는지)를 점검한다. `wask install` 은 변형의 슬롯을 만든다. 제품 화면 문구 "와스크"/"Wask" 와 패키지·명령 이름(`wow-ask`, `wask`)은 바꾸지 않았다.
- **시험.** `tools/wowf_ask/test_service_variant.py`: 변형 표 대조, 표지별 `parse_frame`, `AskService` 가 자기 변형의 프레임만 처리, 경로 분리(슬롯·쓰기 위치·락·sandbox·포트), 락(같은 위치 이중 실행 거부, 정식·dev 동시 허용, 낡은 락 파일·강제 종료된 프로세스의 락 회수, 정상 종료 뒤 재획득, 삭제 실행의 거부와 락을 열 수 없을 때의 한 줄 오류, 락 판정 `held_by`), 슬롯 기본 폴더와 이름 접두가 같은 변형(`SlotStore()`, `wask.slots` 명령), 변형 출처 표시, 상대 표지 경고, 설치 환경 서비스 동시 실행 경고, `wask doctor` 의 서비스·대시보드 포트 줄, 대시보드 포트(18000 부터 점유를 건너뛰며 오름, 소켓을 쥔 채 넘김, 고정 포트 사용 중·범위 소진 오류, 정식·dev 가 서로 다른 포트), 상태 파일(원자적 쓰기, 정상 종료 때 삭제, 락으로 낡은 파일 무효), 실제 서비스 프로세스 둘이 한 `General.log` 로 동시에 돌아 각자의 질의만 각자의 슬롯과 `costs.jsonl` 에 남김(감사 훅으로 쓰기 계열 호출이 각자 허용한 폴더 밖 0건, 포트 서로 다름, 게임 폴더 불변). 환경 변수 `LOCALAPPDATA`·`TEMP` 와 포트를 모두 임시로 돌린다. `tools/test_service_pair.py` 는 정식 서비스를 `--variant prod` 로, dev 서비스를 기본 변형으로 돌려 양쪽(정식은 정식 질의만, dev 는 dev 질의만)을 단언한다. 정식 위치(`WFA`, `dev/WowAskSlots`)를 보는 `test_installed_layout.DevRunTest` 두 개와 `test_wask_paths` 의 기본 위치 단언은 정식 변형(`--variant prod`, `variant="prod"`)으로 돈다.
- **체크아웃의 기본 배포(`install.ps1`, `uninstall.ps1`).** `install.ps1` 은 `Wow` 가 실행 중이면 멈추고, 기본(`-Variant dev`)으로 `tools/addon_deploy.py --variant dev --addons <게임>\Interface\AddOns` 를 불러 `WowAsk-dev`(소스 하위 폴더 연결과 `WowAsk-dev.toc`)와 `WowAskDevSlot001`~`256`(원본 `dev/WowAskDevSlots`, 배포 도구가 `SlotStore(variant="dev").init()` 으로 먼저 만든다)을 놓는다. 슬롯은 `install.ps1` 이 직접 만든다. `python -X utf8 -m wask.slots init --variant dev` 도 같은 폴더 `dev/WowAskDevSlots` 를 기본으로 쓴다. 같은 이름의 다른 것이 있으면 덮어쓰지 않고 멈춘다. `-Variant prod` 는 정식 이름 `WowAsk`(소스 폴더 통째 연결)와 `WowAskSlot*` 를 놓는다. `-Mode copy` 와 `-WhatIf` 가 있다. `uninstall.ps1` 은 `WowAsk-dev`, `WowAsk`, `WowAskDevSlot*`, `WowAskSlot*`, 옛 이름(`WowfAsk`, `WowfAskSlot*`, `WowfAskData`)만 지운다. 연결은 대상이 이 저장소의 `dev\` 또는 `data\` 폴더 안일 때만(경로 경계까지 맞아야 한다: 접두만 같은 형제 폴더는 아니다) 연결만 지우고, 배포 폴더는 표시 파일(`.wowask-deploy.json`)의 소스가 그 안일 때만 안의 링크는 링크만 지운 뒤 폴더를 지운다. `install.ps1`(dev)은 정식 이름 연결(`WowAsk`, `WowAskSlot001`)이 남아 있으면 경고한다(막지 않는다. 정식·dev 애드온이 함께 로드되므로 `uninstall.ps1` 을 먼저 실행한다). 그 밖을 가리키는 연결(저장소 밖, 저장소 안의 `tools\` 등)과 표시 없는 폴더는 경고하고 둔다. 시험(`test_service_variant.InstallScriptsTest`)은 임시 저장소 사본과 이름이 `Interface\AddOns` 인 임시 폴더에서만 돌고 실제 게임 폴더는 쓰지 않는다. `wask doctor` 의 dev 애드온 안내도 `install.ps1` 을 먼저 보인다. 대시보드의 `Server` 헤더는 서비스 이름(`WowAskService`, `WowAskService-dev`)이다. `dashboard_server.py` 는 `EPOCH_EXCLUDED` 라서 답 캐시 재료가 아니다(앵커 불변).
- **한계 `[미검증]`.** (1) 콘솔 창 제목(`SetConsoleTitleW`)은 화면에서 확인하지 않았다. (2) 정식·dev 두 서비스를 실제 게임과 같은 PC 에서 오래 동시에 돌린 것은 확인하지 않았다(시험은 `--fake` 서비스와 합성 로그다). (3) 설치 환경에서 dev 변형(`%LOCALAPPDATA%\wask-dev`)을 wheel 로 돌리는 경로는 단위 시험까지만 봤다. (4) 락의 네트워크 드라이브와 macOS 동작은 확인하지 않았다. (5) `install.ps1` 은 실제 게임 폴더에서 돌려 보지 않았다(임시 `AddOns` 에서만). (6) 실제 `claude` 실행 때의 CPU 측정(`claude_cli._cpu_times`, `ctypes.windll.kernel32.GetSystemTimes`)은 시험의 쓰기 감사 훅 아래에서 실행해 보지 않았다(`--fake` 시험은 이 경로를 지나지 않는다). 그 경로를 훅 아래에서 돌리면 `ctypes.dlopen` 위반으로 기록될 수 있다.
