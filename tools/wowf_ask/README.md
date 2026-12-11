# tools/wowf_ask — WowAsk 백엔드 (B)

기준 문서: `docs/11-mvp-contract.md`(2~4, 7, 9절). 통신 방식의 근거: `docs/08-beyond-wow-ai-architecture.md`.
B가 소유하는 파일은 `wask/service.py`, `wask/slots.py`, `test_service.py`, 이 README, 그리고 `dev/WowAskSlots/**`다.
`claude_runner.py`, `test_claude_runner.py`는 완성본이라 import만 한다. `install.ps1`, `uninstall.ps1`은 메인 소유다.
모두 표준 라이브러리만 쓴다. tail과 이스케이프 코드는 초기 PoC(통신 방식 검증용, 코드는 저장소 밖 보관함으로 옮김)에서 가져와 단순화했다.

## 패키지 `wask/` (docs/36c 3.3)
런타임 모듈은 모두 이 폴더의 하위 패키지 `wask/` 에 있다. 모듈은 `import wask.<이름> as <이름>` 또는 `from wask.<이름> import …` 로 가져온다(스크립트와 시험 모두 이 폴더가 모듈 경로에 있으면 된다). 이 README 와 다른 문서에 접두 없이 `<이름>.py` 로 적힌 모듈(예: `claude_runner.py`, `executors/`)은 아래 목록에 있으면 `tools/wowf_ask/wask/<이름>.py` 로 읽는다.

- 경로 계층: `wask_paths`
- 프롬프트·후처리·판정: `prompts`, `persona`, `lines_clean`, `term_yeonque`, `attribution`, `qhistory`, `circuit`
- 계산·조회: `stat_effects`, `rep_standing`, `routing_geo`, `leveling_route`, `xp_estimate`, `zone_xp`, `wowf_io`, `wiki`, `grounding`, `iconstore_blp`
- 글 정리: `answer_clean`, `autolink`, `harness_events`, `categories`, `thread_policy`
- 데이터 사용: `profiles`, `collect`, `localdb`
- 하네스 조립: `entities`, `claude_runner`(파사드), `harness_run`, `watchdog`, `prefetch`, `executors/`(실행기 어댑터, `wask.executors`)
- 서비스와 대시보드: `service`, `dashboard_server`, `memory`, `retention`, `wowdb`, `progress`, `rpc_bridge`
- 명령줄 도구: `slots`, `report`, `iconstore`(`python -X utf8 -m wask.<이름>`), 명령 진입 `cli`(`wask`, `python -m wask`), 데이터 팩 해제 `datapack`, 게임 AddOns 연결 `addon_link`, 서비스 확장 지점 `extensions`(프레임 처리기·상태·시작 훅. 개발 전용 수집기가 이웃 패키지 `tools/wowf_ask_dev/` 에서 붙는 자리, `docs/11` 53절)
- 게임 API 카탈로그: `api_catalog`(+ `api_deny_ident.json`)
- 앱 셸(`waskw`, `wask app`, docs/36c 10절): `app`(흐름과 폴백), `app_window`(pywebview 창, 지연 import), `app_lock`(창 뮤텍스), `webview2`, `window_state`, `file_log`. `cli` 가 `app` 명령 안에서만 불러오고 `wask serve` 경로는 import 하지 않는다
- 트레이(`wask app` 의 기본 동작, docs/36c 11절): `tray`(pystray·Pillow 를 지연 import 하는 유일한 모듈), `tray_app`(메뉴 동작, 종료 순서, 첫 실행 안내. 필요한 함수는 `cli` 가 주입), `service_control`(서비스가 읽는 제어 파일 `control.json`), `proc_identity`(프로세스의 생성 시각·실행 파일 경로. `종료` 가 pid 재사용으로 남의 프로세스를 건드리지 않게 한다)
- MCP 자식 5개(`python -m wask.<이름>` 으로 실행): `local_mcp`, `wiki_mcp`, `state_mcp`, `game_mcp`, `wowdb_proxy_mcp`(+ `wowdb_tools.json`)

패키지 밖(`tools/wowf_ask` 바로 아래)에 남은 것: 평가·개발 도구(`eval_*`, `gen_rpc_deny`, `persona_cases`, `bench/`, `eval_grounding/`), 대시보드 정적 파일(`dashboard/`), 시험(`test_*.py`). 시작 파일은 없다. 이유와 묶음 표는 docs/36c 3.3.3·3.3.5·3.3.7.

명령은 `tools/wowf_ask` 폴더에서 `python -X utf8 -m wask …`(설치한 환경에서는 `wask …`)로 실행한다. 코드 폴더가 모듈 경로에 있어야 `wask` 를 찾으므로 다른 폴더에서는 `PYTHONPATH` 에 이 폴더를 둔다. 버전 확인은 `python -m wask --version`. 패키지 안 모듈은 최상위 모듈을 import 하지 않는다(`test_wask_package`).

## `wask app`·`waskw` 구현 기준
사용자 안내는 README 의 설치와 [`docs/install-troubleshooting.md`](../../docs/install-troubleshooting.md) 5절에 있다. 아래는 구현 기준이다(docs/36c 10·11절).
- `wask app`(콘솔)과 `waskw`(콘솔 창 없는 GUI 시작 파일, `wask.cli:main_gui`)는 같은 동작이다. 기본은 트레이 프로세스다: 트레이 뮤텍스(이미 있으면 창만 열거나 앞으로 가져오고 끝) → 서비스 확인·시작(`service.json`, 없으면 `wask serve` 를 `CREATE_NO_WINDOW` 분리 프로세스로) → 트레이 아이콘(메뉴 7항목) → 창은 `열기` 때 별도 프로세스(`wask app --window-only`)로. `종료` 는 창, 서비스(제어 파일 `control.json` 의 `stop`, 응하지 않으면 강제), 트레이 순서로 끝낸다. `pystray` 가 없으면 트레이 없이 창 프로세스만 돈다.
- 창 프로세스(`--window-only`)의 흐름: 창 뮤텍스 → 서비스 확인·시작 → 창(pywebview → `msedge --app` → 기본 브라우저). 서비스는 창을 닫아도 계속 산다.
- 옵션: `--resource-dir`, `--data-dir`, `--variant`, `--backend auto|webview|edge|browser`, `--no-window`(서비스만 확인하고 주소 출력), `--window-only`(트레이 없이 창만), `--open-path 경로`(주소 뒤에 붙일 경로), `--wait 초`, `-- 서비스 옵션`(시작할 `wask serve` 에 전달). 개발 체크아웃에서 시험할 때는 `--data-dir` 로 쓰기 폴더를 옮기고 `-- --fake --no-local --dashboard-port 0` 을 준다.
- 파일: 로그 `<앱 폴더>\logs\tray.log`·`window.log`·`install.log`·`service.log`(프로세스마다 한 파일, 추가 전용으로 열고 1MB 를 넘으면 열 때 `.1` 로 순환, docs/36c 10.3), 창 크기 `window.json`, 창 정보 `app.json`, 첫 실행 안내 기록 `tray.json`, 서비스 제어 `control.json`(쓰기 위치, `service.json` 옆), 웹 저장소 `webview\`, Edge 폴백 프로필 `edge-profile\`. 앱 폴더는 설치 환경에서 사용자 데이터 폴더, 개발 체크아웃에서 `data/ask` 다(`Paths.shell_dir`).
- 시험: `test_app_shell`(가짜 pywebview, 가짜 레지스트리, 실제 이름 있는 뮤텍스, `--no-window` 로 실제 `--fake` 서비스를 분리 실행), `test_tray`(가짜 pystray 로 메뉴·종료 순서·첫 실행 안내·폴백, 제어 파일, 실제 `--fake` 서비스를 끄는 프로세스 시험). 실제 pywebview 창과 실제 트레이 아이콘은 자동 시험에서 띄우지 않는다.
- 메뉴 7항목: `열기`(기본), 상태 줄, `모델 선택…`, `질문 처리 멈춤`/`다시 시작`, `로그 폴더 열기`, `업데이트 확인`, `종료`. 멈춤 중에는 새 질의 프레임을 받지 않고(`/api/state` 의 `paused`) 받은 질의는 끝낸다.

## `wask install`·`uninstall` 동작(wheel 로 설치한 정식 변형)
사용자 안내(설치 순서, 제거 순서, 문제 해결)는 저장소 README 의 설치와 [`docs/install-troubleshooting.md`](../../docs/install-troubleshooting.md) 에 있고, 개발 체크아웃 설치는 [`CONTRIBUTING.md`](../../CONTRIBUTING.md) 에 있다. 아래는 명령의 구현 기준이다.
- `wask install`: `Wow.exe` 가 실행 중이면 멈춘다. AddOns 폴더는 `--game-root` → 연결 기록에 적힌 값 → 환경 변수 `WOWF_GAME_ROOT` → 기본 경로 순으로 찾고(드라이브 검색·레지스트리 읽기 없음) 끝이 `Interface\AddOns` 여야 한다. 만들 것을 보여 주고 `[y/N]` 로 묻는다(`--yes` 는 건너뜀, `--dry-run` 은 아무것도 쓰지 않고 할 일만 보임). 같은 대상이면 건너뛰고, 다른 링크나 폴더·파일이 있으면 아무것도 만들지 않고 이름과 대상을 보이며 멈춘다. 링크가 아닌 `WowAsk` 폴더(`WowAsk.toc` 있음, CurseForge 설치)는 그대로 두고 슬롯만 연결한다. 개발 체크아웃에서는 안내만 하고 종료 코드 2 다. 정식 변형은 모든 단계가 끝난 뒤 서비스를 한 번 시작한다: 이미 떠 있으면(`service.json`) 건너뛰고, 아니면 앱 셸과 같은 `app.ensure_service`(`CREATE_NO_WINDOW` 분리 프로세스)로 띄우고 최대 30초 기다려 대시보드 주소를 알린다. `--dry-run` 과 `--no-start`, dev 변형, 연결이 멈추거나 취소된 설치에서는 시작하지 않는다(연결이 끝난 뒤 바로가기 단계가 실패해 종료 코드가 1 이어도 시작한다). 서비스에 넘기는 `--game-root`·`--resource-dir`·`--data-dir` 는 절대 경로로 바꿔 넘긴다(서비스의 작업 폴더는 데이터 폴더라 상대 경로는 엉뚱한 폴더가 된다. `wask app` 도 같다). 시작 표시줄은 `service.log` 에 `--- wask install 이 서비스를 시작합니다 ---` 로 남는다. 시작 실패는 설치를 되돌리지 않고 사실 문장, `service.log` 경로와 그 로그의 마지막 줄(최대 2줄)만 알리며 종료 코드는 그대로다. 30초 안에 준비되지 않으면 아직 뜨는 중일 수 있어 `wask serve` 대신 `wask doctor` 로 확인하고 잠시 뒤 실제로 만들어진 바로가기(바탕화면의 와스크 아이콘, 없으면 시작 메뉴, 바로가기가 없으면 `waskw`)를 실행하라고 안내한다(구현 `cli.start_service_after_install`, 시험 `test_service_start`).
- 연결 기록: `<데이터 폴더>\addon-links.json`(만든 이름과 대상, AddOns 폴더, 설치 버전). `wask uninstall` 은 이 기록에 있는 이름만, 지금 연결이 기록한 대상을 가리키고 그 대상이 이 설치의 패키지 애드온 폴더(`WowAsk`)나 `<데이터 폴더>\slots\<이름>`(슬롯)과 정확히 같을 때만 연결 자체를 지운다. 남의 연결, 연결이 아닌 폴더, 기록에 없는 이름은 건드리지 않는다. 구현은 `wask/addon_link.py`.
- 환경 변수 `SSLKEYLOGFILE`: 진입점(`cli.main`, `cli.main_gui`)이 지운다. uv 가 관리하는 Python 에서 `SSLKEYLOGFILE` 가 있으면 ssl 사용 때 `OPENSSL_Applink` 오류로 종료한다 `[관찰]`(OpenSSL 3.5.5, 서비스가 시작하지 못한다. docs/36c 10절). wask 는 이를 환경에서 지운다. TLS 디버깅 때문에 유지하려면 `WASK_KEEP_SSLKEYLOGFILE=1`, 그러면 위 오류가 날 수 있다(`0`·`false`·`no`·`off` 와 빈 값은 끔). 서비스·MCP·`claude` 자식은 정리된 환경을 물려받는다. `python -m wask.service` 처럼 `cli.main` 을 거치지 않는 개발용 직접 진입은 거르지 않는다.
- 서비스 시작 실패: 오류 상자와 호출한 프로세스의 로그(`tray.log`·`window.log`)에 `service.log` 의 이번 시작 뒤 마지막 의미 있는 줄 최대 2줄(예외 추적의 뼈대와 ESC 색 시퀀스 제외, 160자까지)을 함께 보인다(`app.with_log_tail`, `file_log.meaningful_tail`). 보이기 직전에 `sk-…` 토큰, `Bearer <토큰>`, `Authorization`·`api_key`·`token`·`secret`·`password` 뒤의 값은 `***` 로 가린다(모양 기반이라 모든 비밀을 잡지는 못한다).
- 종료 코드: 0 정상(`--dry-run` 포함), 1 겹치는 것이 있어 멈춤·기록과 다른 AddOns 폴더·취소·실패, 130 Ctrl+C(그때까지 만든 연결은 기록한다), 2 게임 실행 중이거나 AddOns 폴더를 못 찾음·개발 체크아웃.

## 사용법(`tools/wowf_ask` 폴더에서, 개발 체크아웃)
```
# 설치: 정식(wheel)은 저장소 README 의 설치, 개발 체크아웃(install.ps1 로 AddOns 연결)은 CONTRIBUTING.md 의 "개발 체크아웃 설치"
python -X utf8 -m wask serve --game-root "C:\World of Warcraft\_forever_"
python -X utf8 -m wask serve --no-claude --fake-delay 3          # 가짜 runner (claude 실행 안 함)
# 체크아웃의 기본은 dev 변형(WowAskService-dev, 프레임 WFD). 정식 이름으로 돌리면 --variant prod (WowAskService, WFA). 대시보드 포트는 변형과 무관하게 18000 부터 비어 있는 첫 포트(--dashboard-port auto, 기본)
python -X utf8 -m unittest discover -s . -p "test_*.py"   # 전체 시험. 아래 환경 변수를 먼저 정한다
```
전체 시험의 환경 변수: `WASK_TEST_TMP`(시험 임시 폴더, C: 가 아닌 곳)와 `UV_CACHE_DIR`(wheel 빌드 캐시)를 정한다. 예: PowerShell `$env:WASK_TEST_TMP = "D:/work-github/tmp/<이름>"; $env:UV_CACHE_DIR = "D:/work-github/tmp/<이름>/uv-cache"`. `WASK_TEST_TMP` 가 없으면 저장소가 C: 가 아닐 때 gitignore 폴더 `local/test-tmp/` 를 쓰고, 저장소가 C: 에 있으면 설치 환경 wheel 시험(가상환경과 풀린 DB 85MB)을 건너뛰고 그 이유를 skip 메시지로 남긴다(`test_wheel`).

service 옵션:
- 경로: `--cache data/ask/cache.json`, `--costs data/ask/costs.jsonl`, `--persona data/ask/persona.json`(페르소나 호칭·말투 한 벌, 상대 경로는 `--repo` 기준, git 제외; 계약 `docs/11` 38절), `--slots-root`, `--from-start`
- 비용·호출: `--daily-usd`, `--budget`(요청당 `--max-budget-usd`), `--model`, `--timeout 120`
- 가짜 runner: `--no-claude`/`--fake`, `--fake-delay`, `--fake-conf`, `--fake-fail <err>`
- 테스트용: `--max-seconds`

`--game-root`는 `Logs\General.log`를 읽는 데만 쓴다. 기본값은 환경 변수 `WOWF_GAME_ROOT`, 없으면 `C:\World of Warcraft\_forever_` 이고 한 함수(`wask_paths.resolve_game_root`)가 계산한다. 서비스가 쓰는 위치는 슬롯 폴더와 `data/ask/`뿐이다(개발 배치. 아래 경로 계층).

## 경로 계층 (`wask/wask_paths.py`, docs/36c 5절)
서비스와 MCP 자식이 읽고 쓰는 경로는 `wask_paths.Paths` 한 곳에서 계산한다. 읽기 자원(css, 대시보드 정적 파일, 위키, 게임 API 사전, 로컬 DB, 애드온 소스)과 쓰기 데이터(캐시, 비용, 프로필, 스레드 메모리, 질의 기록, 아이콘, 슬롯, 작업 폴더, wowf.io 조회 캐시)가 필드로 갈라져 있다.
- 개발 체크아웃(기본): 위치는 `--repo` 기준 그대로다(`data/ask/…`, `dev/WowAskSlots`, `data/db/local.sqlite`). `--repo` 로 저장소를 바꾼다.
- 설치 환경: `--resource-dir <패키지 폴더>`(또는 `WASK_RESOURCE_DIR`)를 주면 읽기는 그 폴더에서, 쓰기는 사용자 데이터 폴더(Windows `%LOCALAPPDATA%\wask\`)에서 한다. 제목 수집과 NPC 이름 수집은 붙이지 않는다. 패키지 안의 폴더 이름(`css/`, `data/wiki/`, `data/api/`, `addon/WowAsk/`)은 K1 에서 확정한다(`[설계 판단]`).
- `--data-dir <폴더>`(또는 `WASK_DATA_DIR`): 쓰기 폴더만 옮긴다(`ask/`, `slots/`, `sandbox/`, `cache/wowf_io/`). 개발 배치와 함께 쓰면 읽기는 저장소에서 한다.
- 새 경로가 필요하면 `Paths` 에 필드를 두고 읽기·쓰기 중 한쪽에 분류한다(`test_wask_paths.test_every_field_is_classified`). 런타임 모듈에서 `repo / "data"`, `.parent.parent` 같은 조합을 쓰면 `test_path_sources` 가 실패한다.
- 시험: `test_wask_paths`(경로 표), `test_installed_layout`(읽기 전용 패키지 사본에서 `--fake` 서비스를 별도 프로세스로 돌려 쓰기 호출을 감사 훅으로 기록, 사용자 데이터 폴더 밖 0건), `test_path_sources`.
- macOS: 사용자 데이터 폴더 함수가 `NotImplementedError` 를 낸다(인터페이스만, 후보 위치는 `[미검증]`). 개발 배치는 그 함수를 부르지 않는다.

슬롯 TOC 표시: 애드온 목록에서 슬롯 256개는 와스크와 별개의 최상위 항목으로 보인다. 클라이언트는 `AddOns/<폴더>/<폴더>.toc` 를 최상위 한 단계만 찾으므로 슬롯 폴더를 `WowAsk` 안으로 넣으면 발견되지 않아 답 전달이 끊긴다(그래서 중첩하지 않는다). 대신 슬롯 TOC 에 읽기 좋은 표시를 넣었다: `## Title: Wask Slot NNN`/`Title-koKR: 와스크 슬롯 NNN`, `Notes`(와스크가 답을 전달하는 데이터 슬롯, 끄지 말 것), `IconTexture`(와스크 로고), 그리고 목록 그룹화용 `## Group: 와스크`/`## Category: 와스크`. Group/Category 는 이 클라이언트가 지원하는지 `[미검증]`이며 시험용이다(지원하지 않으면 무시된다). `## Dependencies: WowAsk` 는 목록에서 슬롯을 와스크 아래로 묶는 효과가 있을 수 있으나, LoadOnDemand 로드 조건이 바뀔 위험이 있어 적용하지 않았다. TOC 변경은 `python -X utf8 -m wask.slots init` 을 다시 실행해야 반영되고(TOC 는 내용이 다를 때만 다시 쓰고 기존 `Data.lua` 는 건드리지 않는다), 클라이언트 재시작이 필요하다.

## 동작
- **tail**: 20ms마다 stat → 열기 → 읽기 → 닫기를 한다. 시작은 파일 끝에서 한다.
  파일 ID 변경, 크기 < offset, 머리 64바이트 불일치 중 하나면 재생성으로 보고 처음부터 읽는다.
- **프레임**: `WFA|1|sid|seq|kind|payload`를 `find`로 찾아 파싱하고, `(sid, seq)`가 같으면 중복으로 버린다. `PUMP`는 개수만 센다.
- **HELLO**: 슬롯 64개의 `Data.lua`를 `status="empty"`로 되돌리고 세션 상태를 초기화한다. 다른 sid의 대기·진행 작업은 슬롯에 쓰지 않는다(캐시는 저장).
- **Q 처리 순서**:
  1. `query_input`으로 payload를 `validate_query` 입력 형태로 바꾼다. 메타 필드를 읽고, `profs`는 `이름:숙련도` 쉼표 분리, `quests`는 `~` 분리다.
  2. `claude_runner.validate_query`로 검증한다. 실패하면 `err="bad_query"` 응답을 쓴다.
  3. `cache_key`로 캐시를 조회한다. 항목의 서명(`경로|모델|cache_sig`, `service.answer_sig`)과 지문(`compute_cache_epoch`, 재료는 `service.EPOCH_FILES` 와 `service.EPOCH_SERVICE_NAMES`)이 지금 값과 같을 때만 적중한다(docs/11 45절). TTL은 프리셋 7일, ask 1일, `conf=low` 1시간이다.
  4. 일일 상한을 확인한다. 넘었으면 `err="daily_budget"`.
  5. 큐에 넣으면 작업 스레드 1개가 `claude_runner.ask`를 실행한다.
  6. 결과를 슬롯 `slot..min(slot+11, 64)`에 쓴다. 임시 파일 → `os.replace`로 쓰고, PermissionError면 약 0.5초 재시도한다.
- **GIVEUP**: 진행 중인 작업은 끝까지 돌려 캐시에 저장하고, 슬롯 쓰기만 생략한다. 아직 시작하지 않은 작업은 호출하지 않는다(비용 0).
- **costs.jsonl**: `{t, qid, intent, has_text, key_hash, cached, ok, cost_usd, ms, err}`.
  qid의 sid 부분은 sha256 앞 6자로 바꾼다. 질문 텍스트와 메타 내용은 남기지 않는다.
- **콘솔**: 한국어 한 줄 요약만 출력한다. 질문은 글자 수, 메타는 항목 수만 쓴다.

## 대화 이어가기와 퀘스트·장비 (계약 11.1, 12.3)
- `Q` 파싱 규칙:
  - `quests`는 `~`로 항목을 나누고, 항목은 `id,lv,done,title`이다. 쉼표가 3개 미만이면 옛 형식(제목만)으로 본다.
  - 장비는 `ilvl` 필드와 `items` 필드(쉼표 구분)를 받아 `meta.gear`로 만든다.
  - 그 밖에 `spec`, `turn`을 받는다.
- 대화 이력:
  - sid마다 최근 4턴(`{q, a}`)을 메모리에만 둔다.
  - `q`는 질문 텍스트이고, 프리셋이면 `추천 사냥터`/`다음 레벨 성장`이다. `a`는 슬롯에 쓴 `lines`를 이은 400자 이하 문장이다.
  - 이력에 추가하는 것은 슬롯에 실제로 쓴 성공 응답뿐이다. 오류, GIVEUP, 캐시 적중이 아닌 실패는 넣지 않는다.
- `ask` 의도에만 `history`를 붙인다. `history`가 있는 질의는 캐시 조회와 저장을 하지 않는다. 프리셋은 이력 없이 캐시를 쓰지만 그 턴은 이력에 추가한다.
- 이력 삭제:
  - `RESET` 프레임(payload 없음)이 오면 그 sid의 이력을 지운다.
  - `HELLO`가 오면 **모든 sid의 이력**을 지운다. 게임 세션은 하나뿐이라 이전 sid 이력도 쓸모가 없다고 보았다.
- 기록 범위: 질문 텍스트와 퀘스트 제목은 콘솔, 대시보드 `log`, `costs.jsonl`에 남기지 않는다(글자 수와 이력 턴 수만 남긴다).
  대시보드 상세에는 `context`(메모리 전용), `question`, `turn`, `history_turns`가 있다.
  `question`(200자 이하)은 대시보드 질문 상세 맨 위에 보이고 `data/ask/queries.jsonl` 에도 남아 재시작 뒤에도 보인다(사용자 결정: 데이터는 이 PC 로컬에만 저장하고, 게임 데이터의 LLM 질의는 동의한 것으로 간주한다). `queries.jsonl` 은 끝난 질의 최근 200건을 기간 제한 없이 둔다. 질문 원문의 삭제 범위 [관찰: `service.py` `--forget`·`--forget-thread`·`on_thread`, `retention.py` `CATS`·`PROFILE_DAYS`]: `--forget all|PID` 는 프로필, 스레드 파일(전부 또는 그 PID 가 낀 것), 게임 호출 캐시를 지운다. `--forget-thread` 와 애드온 `THREAD del` 은 스레드 파일 하나만 지운다. 보관 정리는 스레드를 30일 미사용 시, 프로필을 180일 갱신 없을 때 지운다. 어느 경로도 `queries.jsonl` 은 건드리지 않는다. `nomem=1` 질의도 스레드에 기록되지 않을 뿐 `queries.jsonl` 에는 질문이 남는다. 이 범위는 사용자 방침(로컬 저장, 동의 간주)에 따른 것이고, 삭제 경로를 넓힐지는 사용자 결정을 기다린다. `queries.jsonl` 을 지우려면 서비스를 끈 뒤 파일을 지운다. `--no-query-records` 는 새 기록만 끄고 이미 있는 `queries.jsonl` 은 지우지 않는다. 질문 필드가 없는 기록은 원문을 보충하지 않는다(`question: null`, docs/11 26.4).

## 참조 토큰과 한글 이름 (계약 13)
- **토큰 검증:** 성공 응답이 오면 `claude_runner.finalize_refs(res, meta, ko=names_ko)`로 토큰을 검증한다.
  확인되지 않은 토큰은 지운다. 그 결과 `lines`가 비면 `err="empty answer"`로 처리한다.
- **슬롯과 캐시:**
  - 슬롯 `Data.lua`에 `refs`(최대 8개)를 `{ k=, id=, n=, lv=, min=, ic=, rk=, ko= }` 순서로 쓴다. 아이콘 경로 `ip`는 쓰지 않는다.
  - 캐시 엔트리에는 `refs`, `entities_used`, 정리된 `report`를 저장한다.
  - 캐시 적중 때는 최신 `names_ko`와 현재 퀘스트 로그 제목으로 `ko`를 다시 채운다.
- **NAMES 프레임:** `s116=서리 화살` 형식으로 받으며 프레임당 8개, 이름은 30자까지다. 키가 잘못된 항목과 빈 이름은 버린다.
  받은 이름은 `data/ask/names_ko.json`에 원자적으로 저장하고, 5000개를 넘으면 가장 오래 갱신되지 않은 것부터 지운다.
  로그에는 건수만 남긴다.
- **대화 이력:** 이력의 답 요약에서는 토큰을 이름으로 바꾼다. `ko`가 있으면 `ko`, 없으면 `n`을 쓰고, 모르는 토큰은 지운다.
- **대시보드:**
  - 상세에 `entities`(`entities_used` + `ko`, `ip` 포함)가 들어 있다.
  - `/api/icon?p=`는 `claude_runner.icon_path`를 통과한 경로만 `https://azeroth.wiki<경로>`에서 받는다.
    - 요청 UA는 `Mozilla/5.0 (compatible; wowf-ask)`다. 2026-12-02에 확인한 결과, 기본 urllib UA는 403이고 이 UA는 200이다.
    - 10초, 1MB 제한이 있고, 받은 데이터가 WEBP 매직(`RIFF....WEBP`)이 아니면 거부한다.
    - `data/ask/icons/`에 캐시하고, 캐시가 있으면 네트워크를 쓰지 않는다. 실패하면 404다.
    - 응답 캐시 헤더는 `private, max-age=86400`이다.
- **가짜 runner:** 응답에 `{s:116}`, `{i:2589}`, 지어낸 `{s:99999999}`, 플레이어 퀘스트 토큰을 넣고, report에도 `{s:120}`, `{q:7777}`과 지어낸 토큰을 넣는다.
  `FAKE_ENTITIES`의 아이콘 경로는 `icon_path` 형식이다. 해시가 가짜라 실제 아이콘은 404가 난다.

## 이름 토큰 확정 (계약 15, `wowdb.py`)
- **토큰 형식:** 모델은 `{s:영어 이름}` 형식으로 토큰을 쓴다.
- **해석 대상과 방식:** 서비스가 `claude_runner.collect_name_tokens`로 이름 토큰을 모은다.
  이 중 이미 수집된 엔티티 이름에 없는 것만 `wowdb.Resolver.resolve_many`로 해석한다(병렬 6개, 질의당 12초 한도).
- **확정:** 해석한 결과로 dict resolver를 만들어 `finalize_refs`에 넘긴다. 해석에 실패하면 본문에 이름 글자만 남는다.
- **wowdb 조회 절차:**
  1. 종류는 `s`→ability, `i`→item, `q`→quest로 바꿔 `search`한다.
  2. 대소문자를 무시하고 이름이 정확히 같은 항목만 채택한다.
  3. `get_entity` 결과를 `harvest_entities`로 엔티티로 만든다.
  4. 기술 랭크는 질의 레벨 이하에서 가장 높은 것을 쓰고, 없으면 가장 낮은 것을 쓴다.
- **퀘스트 결과 형식:** 퀘스트 `get_entity`는 `data`가 배열로 온다(2026-12-02 실측). `harvest_entities`는 dict만 받으므로 `wowdb._split_records`가 레코드마다 감싸서 넘긴다.
- **캐시:** `data/ask/entities_cache.json`에 이름 → 엔티티 목록(기술은 전 랭크)을 저장한다.
  TTL 30일, 실패는 10분, 5000개 상한이고 원자적으로 쓴다.
- **로그:** `이름 확정 N/M건` 숫자만 남긴다.
- **로케일:** `locale`이 `koKR`이 아니면 `refs`와 `entities`의 `ko`를 모두 뺀다. 캐시 적중일 때도 같다.
- **옵션:**
  - `--no-wowdb`: 이름 해석을 끈다.
  - `--fake`: 기본적으로 해석하지 않는다. `--fake-wowdb`를 주면 실제 wowdb를 쓴다.
- **수동 확인:** `python -X utf8 -m wask.wowdb s "Frostbolt" --level 20`(`tools/wowf_ask` 폴더에서).

## 한도 상향과 NPC 위치 (계약 16, v4.0)
- **한도:** `lines`는 최대 16줄, 줄당 700자, 합계 8000바이트다(`claude_runner`가 자른다). `refs`는 최대 16개다.
  `slots.fit_record`는 `Data.lua`가 24KB를 넘으면 `refs`를 뒤에서부터 줄이고, 그래도 넘으면 뒤쪽 `lines`를 줄인다(첫 줄은 남긴다).
- **NPC `{g:이름}`:** wowdb `giver`로 해석한다. 슬롯 `refs`에는 `map`, `x`, `y`, `zone`(영어)을 쓴다. 게임용 `refs`에서는 `hp`와 `ip`를 뺀다.
- **NAMES `m<map>`:** 지역 이름을 `names_ko.json`의 `"m:1429"` 키로 저장한다.
  대시보드 `entities`(키 객체 `{"g:246": {...}}`)에는 `hp`와 `zone_ko`를 넣는다. `zone_ko`는 koKR 질의일 때만 넣는다.
- **`HELLO.caps`:** `wp1;owm1;sq1;un1` 형식을 `/api/state`의 `game.caps`(`{"wp":1,...}`)로 노출한다.
  값 안의 `;`가 이스케이프돼 오든 안 돼 오든 받는다. 콘솔에는 한 줄 요약을 남긴다.
- **가짜 runner:** 기본으로 13줄 답변(NPC 참조, 번호 목록)을 낸다. `--fake-short`를 주면 3줄이다.

## 플레이어 상태 기억 (계약 17, v5.0)
- **STATE 프레임:** 조각을 `ProfileLink.receive`로 E의 `profiles.ProfileStore.apply_part`에 넘긴다. `off=1`이면 `mark_off`를 부른다.
  `pid`(8자리 16진)와 `cat`(`[a-z_]`)의 형식이 틀리면 버린다. 로그에는 `STATE quests 15건 수신`처럼 건수만 남긴다.
- **pid:** `HELLO`와 `Q`의 `pid`를 sid에 묶는다. `Q`에 `pid`가 없으면 그 sid의 마지막 pid를 쓴다.
- **want:** `Q`를 받으면 `sv`를 파싱하고 `stale_categories` + `pop_wants`(에이전트 요청)를 합쳐 최대 4개를 고른다.
  고른 결과로 `mark_wanted`를 부르고, 그 질의의 슬롯 레코드(성공·오류 모두)에 `want = { "quests", ... }`를 쓴다.
- **질의 입력과 캐시:** `index_strings`를 `state_index`로 질의에 넣는다.
  - 프로필 파일이 있으면 `ask_fn(..., state_mcp={"command": python, "args": ["-m", "wask.state_mcp", "--profile", 경로, "--wants", 경로]})`로 호출한다.
  - `state_index`가 있는 ask는 캐시 조회와 저장을 하지 않는다. 프리셋은 그대로 캐시를 쓴다.
- **페르소나 API(`/api/persona`, 쓰기 경로 둘 중 하나. 다른 하나는 `/api/settings`. 쓰기 조건은 docs/12 2.5, 시험 `test_write_security.py`):** `GET`/`PUT`/`DELETE`. 검수는 `persona.py` 한 곳(규칙 기반, LLM 아님), 게임의 `PERSONA` 프레임도 같은 검수·같은 저장소를 쓴다. 자세한 규칙과 시험은 `docs/11` 38절, 화면과 응답 모양은 `dashboard/README.md`. 시험: `test_persona.py`(검수 규칙), `test_persona_flow.py`(프롬프트 합성, 캐시 키, API, 프레임, 새어 나감).
- **대시보드 API(GET):**
  - `/api/profiles`: `pid`, `pid4`, `updated`, 카테고리 수.
  - `/api/profile/<pid>`: `{pid, pid4, updated, cats: {cat: {v, t, n, received, status: fresh|stale|off, label}}, notes, wants}`. 데이터 본문은 넣지 않는다.
  - `/api/profile/<pid>/<cat>?limit=50`: `{cat, n, t, data: [레코드], fields, status}`. ProfileStore 상한 때문에 최대 50개다.
  - 오류: `pid`가 `^[0-9a-f]{8}$`가 아니거나 경로가 더 길면 400, 없는 프로필이나 카테고리는 404다(dev_mock과 같다).
- **CLI:** `--forget <pid|all>`, `--no-profiles`.
- **E 연동:** `profiles.ProfileStore` 호출은 `service.ProfileLink` 한 곳에 모았고, E 구현과 대조했다.
  - `stale_categories`가 에이전트 요청 우선순위와 30초 반복 금지를 이미 처리하므로, 서비스는 `mark_wanted`만 부른다.
  - 에이전트의 `request_state` 요청 파일은 `<pid>.wants.json`으로 가정했다. 다음 질의 때 `take_wants_file` → `add_wants`로 옮긴다.
    `state_mcp.py`(E)에 `--wants`로 넘기는 경로가 이 파일이다.
  - `profiles.py`를 import하지 못하면 경고를 내고 기능을 끈다.

## 게임 API 프록시 브리지 (계약 18, v6.0, `rpc_bridge.py`)
- **wowgame MCP 연결:** 작업 스레드로 넘어가는 질의마다 `data/ask/rpc/<qid>/`를 만든다.
  `data/ask/api/catalog.json`과 `wask/game_mcp.py`가 둘 다 있을 때만 `ask_fn(..., game_mcp={"command": python, "args": ["-m", "wask.game_mcp", "--rpc-dir", 폴더, "--catalog", 카탈로그]})`로 wowgame MCP를 붙인다. `--no-rpc`면 끈다.
- **요청 처리:** 서비스 루프가 폴더를 100ms마다 본다. `<id>.req.json`이 오면 다음 순서로 처리한다.
  1. `Q`에 `rpc=1`이 없으면 `err=rpc_off`로 답한다.
  2. 형식 오류는 `badargs`다. `_G`, `loadstring` 같은 경로나 `api_catalog.is_allowed`에 걸리면 `denied`다.
  3. 캐시(`data/ask/rpc_cache.json`, 키 `<pid>|api:<api>:<args 해시>`)에 있으면 즉시 `cached=true`로 답한다.
     TTL은 요청의 `ttl`, 없으면 카탈로그 `ttl_class`(static 1일, character 5분, volatile 0)를 따른다.
  4. 나머지는 150ms 모아 최대 12개를 한 묶음으로 질의 윈도우 슬롯 12개에 `status="call", calls={...}`로 쓴다.
     이미 로드된 슬롯을 덮어써도 애드온은 다시 읽지 않으므로, 결과적으로 아직 로드되지 않은 슬롯에 실린다.
- **결과 수신:**
  - 애드온의 `RPC` 프레임 조각(`part=i/n`)을 모아 `<id>.res.json`(`{id, ok, ms, data|err, cached, trunc?}`)을 쓰고 캐시에 저장한다.
  - 호출당 15초가 지나면 `err=timeout`이다.
  - 묶음이 다 끝나면 윈도우를 `status="empty"`로 되돌려, 애드온이 다음 슬롯에서 같은 호출을 다시 실행하지 않게 한다. 남은 요청이 있으면 바로 다음 묶음을 쓴다.
- **최종 답:** 기존처럼 윈도우에 쓴다. 호출 묶음을 쓴 질의에서 폴링 스케줄상 윈도우가 이미 소진됐다고 추정되면 `status="error", err="slots"`로 쓴다.
  추정은 RPC 폴링 2/5/8/11/14초와 이후 기존 스케줄을 세고, 호출 처리 뒤 당겨진 폴링을 최대 3회 더한다.
- **캐시 정책:** 게임 호출을 한 번이라도 한 답변은 응답 캐시에 저장하지 않는다.
- **정리와 기록:**
  - 질의가 끝나면 rpc 폴더를 지운다.
  - 대시보드 상세의 `rpc`: `[{api, args(요약 60자), ok, ms, bytes, cached, err}]`.
  - SSE `rpc` 이벤트를 보내고, 로그에는 `게임 호출 N건(캐시 M건) 완료`처럼 건수만 남긴다.
- **슬롯 풀:** 256개다(`slots.N_SLOTS`). `python -X utf8 -m wask.slots init`으로 `dev/WowAskSlots/WowAskSlot001..256`을 만든다.

## 1Q-N답: fast/deep 병렬 (계약 20, v8.0)
- **적용 범위:** 자유 질문(`intent=ask`)이고 `ask_fn`이 `tier`를 받을 때만 `fast`와 `deep`을 스레드 두 개로 동시에 시작한다. 프리셋, 응답 캐시 적중, `--no-fast`는 기존 단일 답이다.
- **타임아웃:** fast는 `--fast-timeout 25`, deep은 `--timeout 55`(기본값 120에서 바꿈)다.
- **tier별 차이:**
  - 이름 해석: fast는 캐시만 쓰고(`Resolver.resolve_many(remote=False)`), deep은 원격 wowdb도 쓴다.
  - MCP: 상태 MCP는 두 tier에 같은 프로필 인자로 넘긴다(fast의 쓰기 도구는 러너가 뺀다). 게임 API(`game_mcp`)와 진행 이벤트는 deep에만 넘긴다.
- **결과 처리 순서:**
  - **fast가 먼저 성공:** `status="part"` 레코드를 쓴다(누적 `answers`, `tiers_pending={"deep"}`, `total_ms`, 최상위 `lines`/`refs`/`src`/`conf`는 최신 답).
  - **deep 성공:** `status="ok"` 최종 레코드에 `answers`를 누적해 쓴다. 응답 캐시에는 deep 답만 저장한다.
  - **deep이 먼저 성공:** fast 프로세스를 kill하고 단일 최종 답을 쓴다.
  - **fast 실패:** deep 답만 쓴다. fast 실패는 대시보드 `tier_runs`에만 남는다.
  - **deep 실패·시간 초과인데 fast 답이 있으면:** `status="ok"`, `err="deep_timeout"|"deep_fail"`로 쓰고 answers는 유지한다.
  - **둘 다 실패:** 기존 오류 경로다.
- **슬롯 윈도우:** 멀티 앤서 질의는 윈도우가 `WINDOW_MULTI=20`칸이다(part, 최종, 호출 레코드 모두). 일반 질의와 프리셋은 12칸이다.
  - 시작 슬롯은 애드온이 `Q.slot`으로 준다. 백엔드는 할당하지 않고 `slot..slot+19`(256에서 잘림)에 쓴다.
  - 최종 전에 윈도우가 소진됐다고 추정되면 `err="slots"`다. 추정은 첫 답을 본 폴링까지는 4절(또는 RPC) 스케줄, 그 뒤는 4초 간격으로 센다.
  - `answers`가 24KB를 넘으면 앞선 답의 refs, 그다음 줄 순으로 줄인다(`slots.fit_record`). 최신 답은 줄이지 않는다.
- **취소:** `GIVEUP` 또는 그 sid의 `RESET`이 오면 진행 중인 두 tier 프로세스를 kill한다. 실제 runner에서 kill하려면 Popen을 받아야 하므로 `proc_holder`가 있으면 스트리밍 경로로 호출한다.
- **기록:**
  - `costs.jsonl`: tier별 행(`tier`)을 쓰고, kill된 fast는 행을 쓰지 않는다.
  - 대시보드 상세 `answers`: `[{n, tier, ms(t_recv 기준), lines, cost_usd, conf}]`. 그 밖에 `tiers_pending`, `ttfa_ms`, `tier_runs`(실패 포함)가 있다.
  - 대시보드 요약 `answers`: 본문 없이 `nlines`만 넣는다. 답 하나 뒤 대기 중이면 `status:"part"`다.
  - SSE: 답마다 `part` 이벤트(`{qid, n, tier, ms, conf, cost_usd, lines, nlines, final, tiers_pending, t}`)를 보내고 이어서 `query` 요약을 보낸다.
  - 로그: `빠른 답 도착 (N초)`, `자세한 답 도착 (N초)`, `자세한 답 시간 초과(빠른 답 유지)`.
  - `/api/state.tiers`: fast/deep별 n, p50, p90과 TTFA.
- **가짜 runner:** `--fake-fast-delay`(기본은 deep 지연의 1/3)를 지원한다. 가짜 fast는 kill되면 즉시 끝난다.

## 자동 링크 (`autolink.py`)
모델이 토큰을 빠뜨린 이름을 답 줄에서 결정적으로 토큰으로 바꾼다. 후보는 퀘스트 로그와 이번 질의의 로컬 DB·도구 결과에서 모으고, 한 이름이 하나의 (종류, id)로만 정해질 때만 바꾼다.
- **영어 이름 변환**(`link_english`): 답 속 영어 이름(`english_phrases`가 대문자로 시작하는 낱말 연속에서 뽑는다)을 `localdb.lookup_english`로 조회해 토큰으로 바꾼다. 아이템과 기술(`name_en`, 대소문자 무시)이 대상이고, 한국어 이름이 있으며 같은 영어 이름이 하나의 ID로만 매핑될 때만 쓴다. 토큰 밖의 낱말 경계에 맞는 것만 바꾼다.
- **NPC 한 글자 오타 보정**(`link_fuzzy`): 이번 질의 도구 결과의 NPC 이름(한글 4자 이상)과 한 글자만 다른 구절을 그 NPC 토큰으로 바꾼다. 한 구절이 둘 이상의 NPC와 한 글자 차이로 맞으면 건드리지 않는다.
- **모호한 긴 이름 차단**(`Cands.blockers`): 후보에서 뺀 모호한 이름은 `blockers`에 남겨, 더 긴 이름 안에 든 짧은 이름이 링크되는 것을 막는다.
- **오브젝트 위치 지도 토큰**(`link_maps`): `이름(N번 지도, x, y)` 또는 `이름(지도 N, x, y)`를 `{m:이름@x,y}` 토큰으로 바꾼다. 같은 줄에서 앞서 지도가 밝혀졌으면 `이름(x, y)`도 그 지도로 바꾼다. `(지도 N)` 같은 내부 번호 표기는 지운다.
- **좌표 문장 정리**(`cleanup_line`): `좌표는 (x, y)`가 같은 줄 토큰의 좌표와 같으면 그 문장을 지운다.

## 로컬 DB 연결 (docs/14, `localdb.py`)
- **연결 조건:** `data/db/local.sqlite`가 있으면 `LocalDb`(읽기 전용, `mode=ro`, `query_only`)를 연다. `tools/wowf_ask/wask/local_mcp.py`까지 있으면 `local_mcp`를 fast와 deep 두 tier 모두와 단일 경로에 붙인다. `--no-local`이면 끈다.
- **위키 검색 관련도 하한**(`wiki.py`의 `MIN_COVER`=0.25): BM25 검색에서 청크가 8개 이상(`MIN_CHUNKS_FOR_GATE`)이면, 질의 토큰(2글자 조각 포함) 중 일치한 비율이 하한보다 낮은 청크는 관련 없는 것으로 보고 거른다. 흔한 낱말 하나만 겹친 청크가 모든 질문에 걸리는 것을 막는다.
- **상태 노출:** `/api/state.local_db`는 `{present, source_sha7, acquired, quests, npcs, items}`이고, DB가 없으면 `{present:false}`다.
- **지역 레벨대와 던전 입구**(`local_place`의 `level_range`, `local_dungeon`의 `level_range`/`entrances`, docs/14 14절): 원천은 OpenMap(MIT) 고정 sha의 `Levels.lua`/`Places.lua`(`build --openmap`), 결과는 `status: community`(포에버 클라이언트 확인 전)와 `openmap@sha` 출처를 함께 낸다. 월드 좌표에서 계산한 입구는 `approx: true`. 시험: `test_local_mcp.py`(`TestOpenMapTools`).
- **지도 지점과 출처 표시**(`local_poi`: 영혼의 치유사, 포털, 배/비행선/지하철, 던전 입구. `local_place`/`local_dungeon`의 `level_range.sources`에 OpenMap과 Leatrix 값을 나란히, docs/14 15절): Leatrix 값이 도구 결과에 실제로 들어오면 `attribution.py`가 서비스에서 답의 `src`와 대시보드 `sources`에 `리트릭스맵 (Leatrix)`을 붙인다(캐시에도 보존). 시험: `test_attribution.py`, `test_local_mcp.py`(`TestLeatrixTools`).
- **지역 퀘스트 목록**(`local_zone_quests(zone|ui_map_id, level?, limit?)`, docs/14 16절): 하위 지역을 합친 퀘스트 수, 레벨 분포, 주요 퀘스트(체인 시작점, 레벨 ±3, 시작 NPC 위치 우선). QuestieDB 델타(`origin` delta/traces/fixes)는 `status: community`이고 한국어 이름이 없으면 `display_name`이 `영문(한국어 이름 미확인)`이다. `prefetch.py`는 지명 + 퀘스트 낱말 질문에서 이 도구를 미리 부른다. 시험: `test_zone_quests.py`, `tools/wowf_db/test_delta.py`.
- **레벨업 동선 근거**(`local_level_route(zone, level, completed?)`, `leveling_route.py`, docs/23 3.1절): 현재 지역(하위 지역은 상위 지역으로 합침)에서 완료 목록과 선행을 반영해 지금 할 수 있는 퀘스트 수와 소진(`exhausted`), 레벨이 높아 못 하는 남은 퀘스트가 열리는 레벨(`return_at_level`, `new_quests_by_level`), 같은 레벨대의 다른 지역 후보(반대 진영과 동떨어진 레벨대는 `excluded_zones`로 빼고, `band`, 지금 할 수 있는 퀘스트 수와 샘플)를 준다. 이동은 `map_pois` 배·비행선, `taxi_nodes`/`taxi_paths`(비행 경로와 비행 시간), `travel_links`(배·비행선 노선, 포털)만 근거로 쓰고(빌드 이동망 단계, docs/14 23절), 대륙을 넘는 이동은 노선 근거가 있을 때만 `cross_continent`로 낸다. 근거가 없으면 `travel: "unknown"`이다. 퀘스트 경험치는 데이터가 없어 `xp: null`과 `data_gaps`로 알린다. 계산은 정적 데이터만 쓰고 고르는 일은 모델이 한다. 시험: `test_leveling_route.py`(합성 DB + 실제 DB 읽기 전용).
- **내용으로 찾기**(`local_find_text(query, kind?, limit?)`, docs/14 17절): 퀘스트 이름과 목표, 아이템 이름과 설명, 주문 이름과 설명에서 모든 낱말이 들어 있는 항목을 찾는다. 진영과 종족 필터를 적용하고 `snippet`을 준다. 시험: `test_find_text.py`.
- **특성 도구**(`local_talent`, docs/14 11.8): 직업의 Trait 특성 트리(노드 이름, row/col, 최대 랭크, 필요 포인트, 선행)를 주고, `--profile`이 있으면 현재 랭크와 지금 찍을 수 있는 노드(`available`)를 대조한다. 특성/포인트/빌드 질문은 `local_ability`보다 먼저 쓰며(도구 설명과 `LOCAL_PROMPT`, `prefetch.py`가 안내), 이름을 모르는 노드는 `unknown_nodes`로만 알린다. 시험: `test_talent.py`.
- **이름 해석 순서**(`wowdb.Resolver(local=...)`): 퀘스트(q)·NPC(g)·아이템(i)은 로컬 DB에서 영어 이름(대소문자 무시)으로 먼저 찾는다.
  - 로컬 결과에는 `{id, n, ko, lv, min, map, x, y, src:"local"}`이 들어간다. 같은 이름이 여럿이면 좌표가 있는 것, 그다음 작은 ID를 고른다.
  - 캐시에 같은 ID가 있으면 아이콘(`ic`, `ip`)과 `hp`만 보탠다.
  - 로컬에 없으면 기존 순서(EntityCache → 원격 wowdb)로 넘어간다. 기술(s)은 처음부터 기존 경로다.
  - fast tier와 `--fake`(또는 `--no-wowdb`)에서는 원격 조회 없이 로컬과 캐시만 쓴다(`OfflineClient`).
- **보강**(`_apply_local`): `finalize_refs` 뒤와 캐시 적중 시에 적용한다.
  - q/g/i의 `ko`를 로컬 한국어 이름으로 덮는다(learned `names_ko`보다 우선, koKR일 때만). NPC는 `map`, `x`, `y`도 로컬 값으로 덮는다.
  - 게임 슬롯 refs에서는 `src`를 뺀다. 대시보드 `entities`에는 `src:"local"`을 남긴다.
- **슬롯 refs 한 지점**(`_slot_refs`): 슬롯 레코드를 쓰는 모든 경로(답 줄 먼저 쓰기 `_on_lines`, `_finish`, 누적 답, 진행 `factrefs`)가 게임용 필터와 로컬 DB 보강(`_addon_fields`: `lk`, `ds`, `dx`, `st`, `alt`, 계약 19.4)을 여기서 거친다.
- **진단 로그**(환경 변수 `WASK_REFS_LOG=1`, 기본 꺼짐): 슬롯에 싣기 직전 refs 요약 한 줄 `refs q=<질의 ID> n=<개수> bytes=<바이트> | g197 ko lk- ds17 dx17 xy | q7 ko lk- ds17 dx- xy- st(ds,dx) alt0`. 필드 유무와 값 길이만 싣고 이름·좌표 값과 대화 원문은 싣지 않는다.

## 하트비트·멈춤 감지·구조 답 (계약 25)
- **하트비트:** ask 질의마다 `HeartBeat` 스레드가 3초(`HB_SEC`)마다 진행 레코드(`status="part"`)를 다시 쓴다. 슬롯에는 `hb`(횟수), `el`(경과 초), `progress`, `steps`, `facts`, 멈춤 중이면 `stall`(한국어 설명)이 들어간다. 답이 끝나거나 GIVEUP(사유 무관, `idle` 포함)이 오거나 서비스가 멈추면 스레드도 멈춘다.
- **윈도우와 상한:** ask 윈도우는 48칸(`WINDOW_MULTI`), preset·캐시는 12칸이다. 깊은 답에는 전체 시간 한도 대신 하드 상한만 둔다(`--hard-cap`, 기본 180초). 단계별 멈춤은 러너 watchdog이 판단한다(로컬 DB·위키·저장된 정보 8초, wowdb 20초, 웹·게임 25초, 모델 생성 25초).
- **구조 답(salvage):** 러너가 `stalled`나 `timeout`으로 끝나면 이미 모은 도구 결과를 요약(최대 12KB)해 `tier="salvage"`로 20초 안에 짧은 답을 다시 받는다. 결과는 `salvaged = true`, `conf`는 최대 `mid`이고 캐시하지 않는다. 실패하면 확인된 사실 폴백(계약 22.1), 증거가 없으면 `status="error"`, `err="stall"`이다. `--no-salvage`로 끈다.
- **대시보드 모양:** 요약에 `stall`(출처 이름 또는 null), `salvaged`, `heartbeat:{hb, last_hb_age_s}`를 넣고 진행 중에는 하트비트마다 `query` 이벤트로 다시 보낸다. 상세에는 기존 `stages`(`{name,t}`)와 별도로 `stage_limits:[{label, tool, ms, limit_ms, stalled, running, start_ms}]`, `stall_events:[{tool, phase, waited_s, source, limit_s}]`가 있다. `/api/state.stall`은 `{tools:[{tool, calls, stalls, rate}], queries, total}`, `/api/state.salvage`는 `{count, attempts, avg_ms, rate}`이다.
- wowdb 멈춤은 서킷 브레이커 실패로도 센다.

## 답 줄 먼저 쓰기 (러너 `on_lines`)
- ask 질의에서 `ask_fn(..., on_lines=cb)`를 넘긴다. 러너는 스트림 스레드에서 질의당 최대 1회 `cb(lines, conf, src)`를 부른다. 서비스는 이 줄로 토큰을 확정(원격 조회 없이)하고 autolink, 도구 0회 강등, 근거 검증을 거쳐 최종 `status="ok"` 슬롯을 먼저 쓴다. 이때 하트비트를 멈추고, 이후 진행 레코드는 쓰지 않는다.
- 최종 결과가 오면 report/sources를 대시보드 레코드에 채운다. lines가 같으면 슬롯을 다시 쓰지 않고, 다르면 다시 쓴다. 러너가 그 뒤 실패해도 먼저 쓴 답을 최종으로 둔다. `timing.lines_ms`는 대시보드 상세에 남는다.
- 근거 검증에는 이번 질의의 도구 결과만 넣는다. 스레드와 이전 대화는 증거로 쓰지 않는다(계약 26.7).

## 구조화 출력 스키마와 거부 처리
- `--json-schema`(SCHEMA, FAST_SCHEMA, SALVAGE_SCHEMA, VERIFY_SCHEMA)에는 형식 안내만 둔다. `maxItems`, `maxLength`, `minItems`, 하위 `required`, `additionalProperties:false`는 두지 않고, 한도는 `description`으로 알린다. 강제하는 것은 `lines`(문자열 배열), `conf`(enum), 최상위 `required: [lines, conf]`뿐이다. report/sources 아래 값은 타입도 강제하지 않는다.
- 이유: CLI가 스키마 위반을 거부하면 모델이 답 전체를 다시 써서 6~20초가 더 들었다(2026-12-03 측정 16회 중 6회 [관찰]). 거부 원인은 17~18줄, 객체 항목, url 없는 sources, 객체가 아닌 table, JSON 끝 찌꺼기였다.
- 한도와 형식은 서버가 맞춘다. `clamp_lines`가 16줄(빠른 답은 6줄)과 길이로 자르고, `clean_report`가 객체 항목을 값만 이은 문자열(`flat_text`)로 바꾸고, 레코드 배열 table은 표로 바꾸고, 그 밖의 모양은 버린다. `clean_sources`는 http(s) url이 있는 항목만 남긴다.
- 그래도 거부되면(주로 JSON 파싱 실패) 러너는 거부된 시도의 입력 전체, 없으면 부분 필드(`PartialFields`)로 결과를 확정하고 CLI 프로세스를 끝낸다(`ACCEPT_REJECTED`). `lines`가 비지 않은 문자열 배열이고 `conf`가 enum일 때만 확정한다. 아니면 CLI 재시도를 기다린다. 이렇게 확정한 결과는 `meta.subtype="accepted_rejected"`다. result 이벤트 전에 끝내므로 `duration_ms`는 경과 시간, `num_turns`는 스트림의 메시지 수, `total_cost_usd`는 메시지별 usage 토큰과 `PRICE_PER_MTOK`로 추정하고 `cost_estimated: true`를 단다. 가격표에 없는 모델이면 `total_cost_usd: null`, `cost_unknown: true`이고, 비용 기록(`costs.jsonl`)에는 0.0 대신 `null`과 표시로 남아 합계에 섞이지 않는다(`/api/state.cost.unknown`이 그 행 수). 평가 채점은 비용 항목을 빼고 계산한다.
- CLI가 재시도 상한(`error_max_structured_output_retries` 등)으로 오류 result를 내도 마지막 시도의 부분 필드로 확정한다(`subtype="accepted_after_error"`, 비용은 result 값).
- 줄 자르기: `clamp_lines`는 줄 길이·바이트 한도로 자를 때 닫히지 않은 참조 토큰(`… {q:1`)이 끝에 남지 않게 그 `{` 앞에서 자른다. 자르거나 버린 줄 수는 `timing.lines_truncated`에 남는다.
- 빈 답(`lines: []`)은 확정하지 않는다. 단일 실행 경로는 salvage로, 빠른 답과 동시 실행 경로는 빠른 답으로 넘어간다. 두 답이 모두 실패한 동시 실행에는 salvage가 없다(기존 오류 경로).
- 한계: `on_lines`로 게임에 먼저 나간 줄은 첫 시도 기준이다. 확정하지 못하고 CLI 재시도가 다른 줄을 내면 최종 줄과 어긋날 수 있다(서비스는 다르면 슬롯을 다시 쓴다, 기존 동작).
- 모니터링: 결과 `timing`(실패 결과 포함)에 `schema_rejects`(횟수), `schema_errors`(거부마다 오류 종류와 JSON 경로만, 예 `max_items /lines, type /report/table`, 최대 3개, 각 200자 이하), `schema_accepted`를 남긴다. JSON 파싱 실패 문구는 모델 출력 앞 200바이트를 인용하므로 `parse`만, 모르는 형식은 종류만 남긴다. 오류 원문은 저장하지 않는다. 서비스는 이를 `tier_runs` 항목에 붙이고(0회도 `schema_rejects: 0`으로 남겨 미기록과 구분), 대시보드 파이프라인 요약 칩에 "구조화 출력 거부 N회"로 보인다.

## 스레드 메모리와 보관 정리 (계약 26, `memory.py`, `retention.py`)
- **저장:** `data/ask/threads/<tid>.json`(L1). 턴 ≤4(질문 200자, 답 400자, conf, qid(질의 ID), pid4, t; 5번째가 생기면 가장 오래된 턴을 요지 줄로), 대상 ≤24(답의 refs ID와 사전 일치 지역), 밀려난 턴 요지 ≤10줄(질문 앞 60자), 미해결 ≤5(오류·시간 초과 폴백). 읽을 때는 그 tid 파일 하나만 연다. `--thread-memory disk|ram|off`(기본 disk, off면 기존 세션 이력 4턴 경로).
- **프로토콜:** `Q`의 `tid`(없으면 `default`), `tn`, `nomem=1`(맥락을 보내지도 저장하지도 않음). 처음 보는 tid는 Q에서 만든다. `THREAD op=new|del|ren`(ren 제목 ≤24자), `RESET tid=`(그 스레드 비우기, 빈 값이면 default). `HELLO`는 스레드 메모리를 지우지 않는다.
- **러너 입력:** ask 질의에 `q["thread"]={turns(최근 4), digest, entities, unresolved}`를 넣는다(애드온은 이전 대화를 보내지 않는다). 다른 캐릭터(pid4 다름)의 턴은 `other=1`. thread가 붙은 질의는 캐시하지 않는다. ask_fn이 `thread` 인자를 이름으로 선언했을 때만 키워드로도 넘긴다.
- **기록:** 답을 슬롯에 쓴 뒤 기록한다(모델 호출 없음). 로그에는 tid와 건수만 남긴다. 슬롯에는 선택 필드 `noted`(문자열 또는 목록)를 둔다. 2단계 노트에서 채운다.
- **보관 정리:** 서비스 시작 시 1회, 6시간마다, 스레드 기록 직후(스레드만) 실행한다. 스레드는 30일(`--retention-days`)이 지나면 지운다. 최근 사용한 15개 상한(`memory.THREADS_MAX`, 애드온 `A.THREAD_MAX` 와 같은 값. LRU: 질문에 쓰일 때 `updated`가 갱신되고, 16개 이상이면 가장 오래 사용하지 않은 것부터 지운다. 진행 중 질의의 스레드는 지우지 않는다. 애드온이 `THREAD del`로 먼저 정리하므로 서비스 쪽은 안전망이다. 애드온의 `모든 대화 삭제`도 스레드마다 같은 `THREAD del` 을 보낸다)과 4MB 상한도 지킨다. 응답 캐시와 게임 호출 캐시는 만료 항목을 지운다. 프로필은 180일 동안 갱신이 없으면, `history.jsonl`은 30일이 지나면 지운다. `--no-retention`으로 끈다.
- **삭제 CLI:** `--forget <pid|all>`은 프로필, 그 pid가 낀 스레드, 게임 호출 캐시를 지운다. `--forget-thread <tid>`는 스레드 하나를 지운다(`tid` = 스레드 코드, 계약 28절). `--forget all` 은 스레드 코드 모양이 아닌 이름의 스레드 파일도 지운다. 두 명령 모두 서비스와 같은 락을 잡으므로 서비스가 떠 있으면 거부하고(종료 코드 4) 서비스를 끈 뒤 실행해야 한다.
- **대시보드(읽기 전용):** `/api/threads`(`lru_rank` 1=가장 최근 포함), `/api/thread/<tid>`, `/api/thread/<tid>/prompt-preview`(`{text, chars, max_chars}`, max_chars는 러너의 4턴 기준 블록 상한), `/api/state.retention`(`{last_run, enabled, size_bytes, deleted:{threads,cache,rpc,profiles,history}}`), `/api/state.memory`.
- **원격 업로드 없음:** 메모리와 보관 모듈은 네트워크 코드를 쓰지 않는다. 밖으로 나가는 것은 Anthropic 프롬프트에 들어가는 맥락 블록뿐이다.


## 퀘스트 한국어 제목 수집 (계약 27, `collect.py`, `rpc_bridge.CollectChannel`)
게임 클라이언트만 한국어 퀘스트 제목을 준다. 애드온 `Query/Collect.lua` 의 고정 루틴을 백엔드가 `COLLECT` 슬롯 레코드로 시작시키고 결과(`QT`/`QS` 프레임)를 받아 사이드카에 병합한다. 일반 RPC 허용 규칙은 바뀌지 않았다.
- 시작: `python -X utf8 -m wask serve --collect quests` 로 서비스를 시작한 뒤 게임을 `/reload`(또는 접속)하면 첫 HELLO 에서 기본 지도 목록(강물터 2548 우선)으로 한 번 시작한다. 지도에 보이지 않는 퀘스트는 `--collect ids`(한국어 제목이 없는 퀘스트 ID 를 100개씩 직접 조회, 계약 27.8a)로 받는다. 또는 서비스가 떠 있는 동안 `data/ask/collect/request.json` 을 만든다: `{"kind":"quest_titles","maps":[2548],"force":false}` 또는 `{"kind":"quest_titles","ids":"missing"}`(`maps`, `force` 생략 가능; 처리하면 `request.done.json` 으로 바뀜). 서비스는 게임 로그의 새 줄만 읽으므로 **서비스를 먼저 시작하고 나서 `/reload`** 해야 HELLO 를 본다. 끄기: `--no-collect`.
- 진행 확인: `data/ask/collect/status.json`(`state`, `maps_done/maps_total`, `titles_received`, `pending_count`, `last_error`), 또는 서비스가 출력한 대시보드 주소의 `/api/collect/status`(읽기 전용. 주소는 시작 로그나 `wask doctor` 에 나오고 포트는 실행마다 바뀐다). 서비스 콘솔에 `[수집] …` 줄도 나온다.
- 결과: `data/db/collected/quest_titles_ko.json` = `{"_meta":{"build","collected_at","source":"game-client"},"titles":{"<questID>":"제목"}}`. 기존 파일과 병합(기존 제목 유지, 값이 다르면 최신으로 교체하고 `titles_changed` 에 셈), 원자적 쓰기, `data/` 는 gitignore. 부가로 `quest_lines_ko.json`(퀘스트라인 이름과 questID → [uiMapID, questLineID]).
- 질문이 우선이다: 질문 처리 중이면 수집 요청 레코드를 쓰지 않고 보류 응답을 준다. 애드온도 질문·전투·로딩 중에는 호출하지 않는다. 슬롯 소비는 요청 1건(지도 ≤40개)당 1~2칸이다.
- 개인정보: 받는 항목은 questID, 제목, uiMapID, questLineID, 퀘스트라인 이름, 빌드, 시각뿐이다(퀘스트 진행·완료는 애드온이 읽지 않으며 백엔드 파서도 그 밖의 항목을 버린다).
- 게임 안에서 끄기: `/wfa collect off`.
## 디버깅 요청: 질의 ID 하나로 (docs/12 2.4)
질의마다 ID `<스레드 코드>-<일련번호>`(예: `K7R4XQ-003`, docs/11 28절)가 붙는다. 같은 대화의 질의는 앞의 코드가 같고 번호만 001, 002, … 로 늘어난다. 애드온이 보내는 `qid`, 서비스 내부 키, 대시보드, `queries.jsonl`, `costs.jsonl`, 로그가 모두 이 값 하나를 쓴다. 게임 답변 말풍선 아래 줄 끝(`… · ID K7R4XQ-003`)과 대시보드 질문 상세 머리, 이력 표에 보이고 대시보드에서는 눌러서 복사한다. 조회는 대소문자를 가리지 않는다.
문제가 있으면 "ID `K7R4XQ-003` 봐 줘"라고만 알려 주면 된다. 담당자는 다음 한 번으로 결과, 구간 시간, 호출, 비용, 캐시, 오류, 로그 줄, 재현 방법을 본다.
```
python -X utf8 -m wask.report K7R4XQ-003        # 한 화면 요약
python -X utf8 -m wask.report K7R4XQ-003 --full # 전부 (--json, --offline)
```
같은 내용이 `GET /api/query/<ID>/report`(JSON, `?format=md`)로도 나온다. 서비스를 재시작해도 끝난 질의 최근 200건은 `data/ask/queries.jsonl`에 남아 ID로 다시 열린다(질문 원문은 200자 이하로 남기고, 좌표·맥락 문장·게임 호출 결과는 남기지 않음, `--no-query-records`로 끔). 리포트의 질문 원문은 레코드에 있으면 보인다. 질문 필드가 없는 기록은 원문을 보충하지 않는다.

## 대시보드 (docs/12, 서버만 B)
- 서비스와 함께 `http://127.0.0.1:8765/`가 켜진다(`--dashboard-port N`, `--no-dashboard`). 화면 파일은 D 소유의 `dashboard/` 폴더에 있고, 폴더가 없으면 `/`와 `/static/*`는 404를 돌려준다.
- 서버 `dashboard_server.py`:
  - 메서드: GET만 받고 그 밖은 405다.
  - 접근 제한: 127.0.0.1에만 바인딩한다. Host 헤더가 `127.0.0.1:<port>`나 `localhost:<port>`가 아니면 421이다.
  - 보안 헤더: CSP, nosniff, no-referrer를 붙이고, API 응답에는 `no-store`를 붙인다.
  - 정적 파일: 이름 하나만 받고 폴더 밖 경로는 차단한다.
  - SSE: 클라이언트별 큐는 200개이고 넘치면 오래된 것부터 버린다. state는 5초, keepalive는 15초마다 보낸다(시계 주입 가능).
- 진행 단계는 `claude_runner.ask(..., on_event=)`의 `tool_use` 이름으로 정한다.
  - 첫 도구 호출부터 `research`, `StructuredOutput`부터 `compose`다.
  - 도구 이름별 호출 횟수를 센다. `tool_result`, `text`, `thinking` 내용은 쓰지 않는다.
  - 가짜 runner가 `on_event` 인자를 받지 않는 함수여도 동작한다(시그니처를 검사한다).
- 데이터 저장 위치:
  - `report`, `sources`는 캐시 엔트리와 대시보드 레코드에만 저장하고 슬롯에는 쓰지 않는다.
  - 질의 레코드는 메모리 링 버퍼(200건)에만 있다. `--keep-history`를 주면 `data/ask/history.jsonl`에도 추가한다(기본 꺼짐).
  - 대시보드 `qid`는 애드온이 보낸 질의 ID 그대로다. sid 는 어디에도 표시하지 않는다(콘솔의 세션 표시는 sid 해시 6자).
  - `data/ask/queries.jsonl` 에서 질의 ID 모양이 아닌 줄은 읽을 때 건너뛴다. `costs.jsonl` 의 그런 줄은 조회에 쓰이지 않는다. `threads/` 에서 스레드 코드 모양이 아닌 이름의 파일은 목록·조립·보관 정리에 나오지 않으며 `--forget all` 로 지운다(계약 28.3).
- `log` 이벤트에는 질문, 지역, 퀘스트, 종족·직업·레벨을 넣지 않는다. 의도, 질문 글자 수, 상태만 넣는다.
  콘솔 로그에는 직업과 레벨이 남지만, 대시보드에는 별도 문장(`pub`)을 보낸다.
- `--fake --fake-mix`: 호출마다 conf high/mid를 돌려 쓰고, 4번째마다 low, 5번째마다 timeout을 낸다.
  샘플 report는 의도마다 모양이 다르다: hunt는 표 포함(표시 안전 검증용 `<script>` 문자열 포함), growth는 섹션 3개, ask는 caveats 포함.

## 외부로 나가는 정보 (사용자 고지, 계약 9.5)
**데이터 흐름 요약.** 와스크는 개발자 서버를 운영하지 않으며 개발자나 분석·광고 서버로 데이터를 보내지 않습니다(텔레메트리, 분석, 계정 없음). 질문을 처리하려고 내 PC의 Claude(구독 로그인)가 질문과 캐릭터 정보 일부를 Anthropic으로 보내고, 웹 조회 때 검색어가 외부로 나갑니다. 캐릭터 상태와 기억은 내 PC에만 저장됩니다. 외부 통신 목적지의 전체 표와 근거, 끄는 방법은 [docs/privacy.md](../../docs/privacy.md)에 있다. 아래 wowdb 항목은 서비스가 직접 보내는 요청이고, 모델이 도구로 조회할 때의 인자는 모델이 정한다. 웹 검색(WebSearch, WebFetch)의 검색어도 모델이 정한다.

`claude -p`(Anthropic API)와 웹 검색으로 전달되는 정보:
- 캐릭터 기본 정보: 종족, 진영, 직업, 레벨
- 선택 메타: 지역과 좌표, 경험치, 미사용 특성 수, 파티 형태, 전문기술, 진행 중 퀘스트 제목
- 사용자가 쓴 질문(후속 질문이면 같은 스레드의 최근 4턴: 턴마다 질문 200자와 답 요약 400자 이내. 다른 스레드의 내용은 보내지 않는다, 계약 9.7)
- 같은 스레드의 앞부분 요지, 언급된 대상(게임 ID와 이름), 미해결 질문(계약 26.2). 대화 기억을 끄면(`nomem=1`) 보내지도 저장하지도 않는다

스레드 메모리는 이 PC의 `data/ask/threads/`에만 저장한다(질문 원문 일부와 답 요약 포함). 원격 저장소나 외부 서비스로 올리지 않는다. 30일 동안 쓰지 않으면 지우고, 사용자가 스레드를 삭제하면 그 스레드 파일을 즉시 지운다(계약 9.7, 26.4). 질의 기록 `data/ask/queries.jsonl` 의 질문 원문은 이 삭제 범위 밖이라 남는다.
- 진행 중 퀘스트의 ID·레벨·제목, 장비의 평균 템렙과 아이템 ID(11.1절)
- 저장된 플레이어 상태 카테고리(퀘스트, 비행 경로, 장비, 골드, 가방 등; 17절. 1·2단계 모두 기본 켜짐, 사용자 동의 간주(사용자 결정). 에이전트가 wowfstate MCP로 필요한 것만 읽는다)
- 게임 API 호출 결과(허용된 읽기 전용 API만; 18절. 설정 `게임 API 호출 허용`이 켜진 경우, 기본 켜짐)

그 밖에 백엔드가 직접 보내는 외부 요청이 두 가지 있다:
- **wowdb 이름 조회**(`https://azeroth.wiki/api/mcp`): 게임 엔티티 영어 이름(기술·아이템·퀘스트)만 보낸다. 질문 텍스트와 캐릭터 정보는 보내지 않는다.
- **아이콘 경로 요청**(`https://azeroth.wiki/assets/forever/icons/...`): 대시보드에서 처음 보는 아이콘마다 한 번 요청한다.

두 요청 모두 UA는 `Mozilla/5.0 (compatible; wowf-ask)`다.

에이전트의 wowdb 도구(`mcp__wowdb__search`, `get_entity`, `list_entities`)는 로컬 stdio 프록시 `wowdb_proxy_mcp.py`를 거친다. `claude -p`가 원격 HTTP MCP 접속을 기다리느라 질문마다 기동이 수 초 늦어지는 문제를 피하려는 것이다.
- `initialize`와 `tools/list`는 원격에 묻지 않고 `wowdb_tools.json`(원격 `tools/list` 응답 그대로)으로 답한다. 원격에는 `tools/call`이 올 때만, 모델이 준 도구 이름과 인자만 보낸다(같은 UA).
- 원격 시간 초과(호출당 12초), 연결 실패, HTTP 오류, 잘못된 JSON은 `isError` 도구 결과로 돌려준다. 러너의 `wd_calls`가 이것을 실패로 세어 서킷 브레이커가 동작한다.
- 원격 스키마가 바뀌었는지는 `python -X utf8 -m wask.wowdb_proxy_mcp --check-schema`(`tools/wowf_ask` 폴더에서, 원격 1회)로 확인하고, 다르면 `wask/wowdb_tools.json`을 갱신한다.
- `WOWF_WOWDB_PROXY=0`이면 프록시 없이 CLI가 원격 HTTP MCP에 직접 붙는다(되돌리기와 지연 비교용).

캐릭터명과 계정 정보는 전달되지 않는다. 로컬 `data/ask/cache.json`의 키에는 지역 이름과 질문 해시가 들어가고, 답변 본문도 저장된다.

## 가정과 계약 해석
1. `costs.jsonl`은 계약 7절의 `key` 대신 `key_hash`(sha256 앞 10자)를 기록한다. 캐시 키에 지역 이름(메타)이 들어가므로 9.4절의 "메타 내용 기록 금지"를 우선했다.
2. 슬롯 레코드의 `ms`는 Q 수신부터 슬롯 쓰기까지 걸린 시간이다. 캐시 적중이면 거의 0이다. costs의 `ms`는 claude 호출 시간이다.
3. 캐시 적중, 검증 실패, 일일 상한 초과는 작업 스레드를 거치지 않고 프레임을 처리하는 스레드에서 바로 슬롯에 쓴다.
4. 형식이 잘못된 `qid`(영숫자, `-`, `_`, 1~40자가 아님)나 범위 밖 `slot`이 오면 응답을 쓸 곳이 없으므로 버리고 로그만 남긴다.
5. 슬롯 폴더가 없으면 만들지 않는다. 실행 중 새로 만든 폴더는 클라이언트가 인식하지 못하므로 오류 로그만 남긴다. 폴더 생성은 `wask.slots init`만 한다.
6. 슬롯 폴더 `dev/WowAskSlots/`는 gitignore 대상이라 저장소에 없고, 런타임 응답이 그 안의 `Data.lua`를 바꿔도 작업 트리는 dirty해지지 않는다. 새 환경에서는 `wask.slots init`으로 다시 만든다.
7. `wask.slots init`은 TOC는 내용이 다를 때만, `Data.lua`는 없을 때만 쓴다. `reset`은 내용이 다른 `Data.lua`만 다시 쓴다.
