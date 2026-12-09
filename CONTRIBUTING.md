# 기여 안내

와스크는 개인 실험 프로젝트다. 이슈와 PR은 환영하지만 답이 늦을 수 있다. 문서와 커밋 메시지는 한국어가 기본이며 영어도 받는다.

## 개발 환경

- Windows, Python 3.11 이상(3.13에서 확인). 런타임 코드는 필요한 라이브러리를 `pyproject.toml`의 `dependencies`에 추가해 쓸 수 있다(2026-12-05 방침 변경, `docs/33` D8). 표준 라이브러리로 충분하면 그대로 쓴다. 의존을 추가할 때는 이유, Windows 휠 유무, 라이선스, 없을 때의 동작을 PR에 적는다(기준은 `docs/33` 7.1절).
- 테스트용 선택 의존성: `python -m pip install lupa Pillow` (또는 `python -m pip install ".[dev]"`)
- 한글 출력이 깨지지 않도록 파이썬은 `-X utf8`로 실행한다.
- 실제 답변 확인에는 Claude Code CLI(`claude`), 로컬 DB 생성에는 `gh`가 필요하다. 테스트에는 둘 다 필요 없다.

## 개발 체크아웃 설치

정식 설치(PyPI `wow-ask`, CurseForge `WowAsk`)와 달리, 저장소를 받아 개발용 변형(애드온 `WowAsk-dev`, 서비스 `WowAskService-dev`)으로 설치한다. 정식 안내는 [README](README.md)와 [`docs/install-troubleshooting.md`](docs/install-troubleshooting.md)에 있다.

준비물: 위 개발 환경(Python 3.11 이상), git(또는 GitHub ZIP), Claude Code 구독 로그인, GitHub CLI `gh`(로컬 DB와 게임 API 목록을 만들 때만. `winget install --id GitHub.cli --source winget` 다음 `gh auth login`). 선택으로 Pillow(대시보드 아이콘 변환 가속).

```
git clone https://github.com/whyjp/wow-ask.git
cd wow-ask
```

게임을 끈 상태에서 저장소 폴더의 PowerShell로 한다.

```
pushd tools\wowf_ask; python -X utf8 -m wask.slots init --variant dev; popd
python -X utf8 tools\wowf_db\build.py build
python -X utf8 tools\wowf_db\build.py build --wago
powershell -ExecutionPolicy Bypass -File tools\wowf_ask\install.ps1
pushd tools\wowf_ask; python -X utf8 -m wask serve --game-root "C:\World of Warcraft\_forever_"
```

- `wask.slots init --variant dev`: 응답 전달용 슬롯 256개(`dev/WowAskDevSlots`)를 만든다.
- `build.py build`: 로컬 DB(약 85MB)를 만든다. `gh` 로그인이 필요하다. `--wago`는 wago.tools DB2 표(주문, 특성, 업적 등)를 더한다([`docs/14`](docs/14-local-db.md) 11절).
- `install.ps1`: AddOns에 항목 257개(개발용 애드온 폴더 `WowAsk-dev`와 슬롯 연결 256개)를 만든다. `WowAsk-dev` 폴더에는 TOC와 표시 파일 `.wowask-deploy.json`을 쓰고 하위 폴더를 연결한다. 파일을 복사하지 않고, 이미 다른 폴더가 있으면 덮어쓰지 않으며, 다시 실행해도 결과가 같다(멱등). 게임 폴더가 기본 경로가 아니면 `-GameRoot <경로>`를 붙인다. 정식 이름(`WowAsk`)으로 연결하려면 `-Variant prod`를 준다.
- AddOns에 정식 이름 연결(`WowAsk`, `WowAskSlot*`)이 있으면 정식·dev 애드온이 함께 로드된다. 이 저장소가 만든 연결이면 `uninstall.ps1`을 먼저 실행하고, CurseForge로 설치한 정식 애드온이면 의도한 것인지 확인만 한다(`install.ps1`이 알려 준다).
- `wask serve`는 `tools\wowf_ask` 폴더로 옮겨 실행한다. 끈 뒤 `popd`로 돌아온다. `--repo`, `--data-dir`, `--resource-dir`, `--game-root`에 상대 경로를 주면 `tools\wowf_ask` 기준으로 풀리므로 절대 경로로 쓴다. `--no-claude --fake-delay 3`을 붙이면 `claude` 없이 가짜 응답으로 연결을 확인한다. 옵션은 [`tools/wowf_ask/README.md`](tools/wowf_ask/README.md)와 `python -X utf8 -m wask serve --help`에 있다.
- 새 TOC 파일이 생긴 뒤에는 `/reload`가 아니라 클라이언트를 완전히 다시 시작한다.

제거는 게임을 끈 상태에서 다음을 실행한다. AddOns의 항목 257개를 지우고 저장소 원본은 지우지 않는다. 이어서 서비스를 끄고 저장소 폴더와 DB 파일(`data/db/local.sqlite`)을 지운다. 연결을 끊지 않고 폴더만 지우면 AddOns에 끊긴 연결 257개가 남는다.

```
powershell -ExecutionPolicy Bypass -File tools\wowf_ask\uninstall.ps1
```

## 저장소 구조

| 경로 | 내용 |
|---|---|
| `dev/WowAsk/` | 인게임 애드온(Lua), 오프라인 mock 테스트 포함 |
| `tools/wowf_ask/` | 백엔드 서비스, 격리 `claude -p` 호출기, MCP 서버, 대시보드 서버와 화면 |
| `tools/wowf_db/` | 로컬 DB 생성기(QuestieDB, wago DB2, 위키 연퀘) |
| `licenses/` | 데이터 고지(`THIRD_PARTY.txt`, `CHANGES.txt` 등, 생성기가 다시 쓴다)와 제3자 라이선스 전문 사본 |
| `wiki/` | 에이전트가 읽는 LLM 위키(Markdown) |
| `tools/scan_addons.py` | 설치된 애드온 스캐너(읽기 전용) |
| `docs/` | 설계, 계약, 조사 문서. 시작은 [`docs/index.md`](docs/index.md) |

응답 전달용 슬롯 애드온 256개(`dev/WowAskDevSlots/`, 정식 이름으로 시험할 때는 `dev/WowAskSlots/`)는 실행 중 내용이 바뀌므로 저장소에 넣지 않는다.  
`python -X utf8 -m wask.slots init --variant dev`로 만든다(`install.ps1`도 만든다).

통신 방식은 다음과 같다.
- 질문은 `C_Log`로 `Logs\General.log`에 쓴다.
- 질의 뒤에 약 50KB 패딩(pump)을 붙여 약 20ms 안에 도착시킨다.
- 답은 1회용 LoD 슬롯 256개의 `Data.lua`를 다시 써서 `LoadAddOn`으로 읽는다.

근거와 측정은 [`docs/08`](docs/08-beyond-wow-ai-architecture.md)에 있다.

서비스 옵션과 가짜 응답으로 확인하는 방법(`wask serve --no-claude --fake-delay 3`)은 [`tools/wowf_ask/README.md`](tools/wowf_ask/README.md), 애드온 동작은 [`dev/WowAsk/README.md`](dev/WowAsk/README.md)에 있다.

## 테스트

```
python -X utf8 -m unittest discover -s tools/wowf_ask -p "test_*.py"
python -X utf8 -m unittest discover -s tools/wowf_db -p "test_*.py"
python -X utf8 dev/WowAsk/tests/run_tests.py          # lupa 필요, 애드온 오프라인 mock
```

PR 전에 세 가지를 모두 돌린다. 게임, 네트워크, `claude`를 부르는 테스트는 만들지 않는다(가짜 runner와 mock을 쓴다).

## 규칙

- **게임 폴더와 CurseForge 폴더는 읽기 전용이다.** 코드가 게임 폴더에 쓰는 것은 AddOns 안의 연결뿐이다. 정식은 `wask install`이 만드는 `WowAsk`와 슬롯 연결이고, 개발 체크아웃은 `install.ps1`이 만드는 `WowAsk-dev` 폴더(`WowAsk-dev.toc`, `.wowask-deploy.json`, 하위 junction)와 슬롯 junction이다. WoW 실행 중에는 `WTF` 파일을 고치지 않는다(종료할 때 덮어쓴다).
- **개인정보를 커밋하지 않는다.** 계정 번호(WTF 하위 폴더명), 캐릭터명, 서버명, 길드명, GUID(`Player-...`), 채팅, SavedVariables 값, 사용자 홈 경로가 들어간 파일, 스크린숏, 로그를 올리지 않는다. 문서에는 구조와 키 이름만 적고, 경로는 상대 경로나 `<USER_HOME>`으로 쓴다.
- **생성 데이터를 커밋하지 않는다.** `data/`, `dev/WowAskSlots/`, `docs/generated/`, `*.sqlite`는 `.gitignore`에 있다. 예외는 `local.sqlite`를 압축한 데이터 팩(`datapack/`)이고, 생성기 `python -X utf8 tools/wowf_db/build.py pack`으로만 만든다. 다른 애드온 파일을 저장소에 복사하지 않는다.
- **출처와 라이선스를 적는다.** 외부 자료를 쓰면 출처 URL과 라이선스를 문서에 남기고, 새 데이터 원천은 [`NOTICE.md`](NOTICE.md)와 `docs/14-local-db.md`에 추가한다. 공략 글은 사실만 자기 표현으로 요약하고 원문 문장을 옮기지 않는다([`wiki/README.md`](wiki/README.md)). 라이선스가 없는 저장소의 코드는 복사하지 않는다.
- 문서의 사실은 `[관찰]`(직접 확인)과 `[미검증]`(추정, 외부 확인 필요)으로 구분한다.
- 애드온 ↔ 백엔드 형식을 바꾸면 `docs/11-mvp-contract.md`에 계약 개정으로 적는다.
- 애드온 코드(`dev/WowAsk` 의 TOC·Lua)를 바꾸면 `python -X utf8 tools/gen_build_info.py` 를 실행해 `Core/BuildInfo.lua`(빌드 리비전)를 다시 만든다. 애드온 모의 시험이 `--check` 로 확인한다.
- 제품 버전(서비스·대시보드·애드온·휠)은 하나의 숫자다. `python -X utf8 tools/bump_version.py <새 버전>` 으로 한꺼번에 올리고 `--check` 로 일치를 본다(단일 원천 `wask.__version__`, docs/36c 13절).

## 커밋 메시지

- 제목 한 줄: 무엇을 바꿨는지 한국어로 짧게(예: `백엔드: 슬롯 창 소진 시 재시도 간격 조정`). 앞에 영역(`애드온`, `백엔드`, `대시보드`, `DB`, `위키`, `문서`)을 붙이면 좋다.
- 본문: 왜 바꿨는지, 계약 절 번호, 테스트 결과.
- 한 커밋에는 한 가지 논리적 변경만 담는다.

## PR

[PR 템플릿](.github/PULL_REQUEST_TEMPLATE.md)의 개인정보 체크리스트를 채운다. 기여한 코드는 이 저장소의 라이선스(GPL-3.0)로 배포되는 데 동의한 것으로 본다.

## 랜딩 페이지 배포

랜딩 페이지는 `site/`(한국어 `index.html`, 영문 `en/index.html`, 자산 `assets/`)에 있는 외부 의존이 없는 정적 파일이다. GitHub Pages 프로젝트 페이지(`https://whyjp.github.io/wow-ask/`)로 GitHub Actions(`.github/workflows/pages.yml`)가 올리며, 하위 경로 배포이므로 모든 자산은 상대 경로여야 한다. 설치 단계와 명령의 원천은 `tools/site/install_steps.json` 한 곳이다(게임 안에는 설치 안내가 없고, 설정 `기본` 탭의 `설치 방법` 버튼이 이 페이지 주소만 보여 준다).

`site/index.html`(한국어)과 `site/en/index.html`(English)은 생성물이므로 직접 고치지 않는다. 원천은 `tools/site/`다: `template.html`(구조 하나), `i18n/ko.json`과 `i18n/en.json`(문장), `diagrams/architecture.svg`(구조도, 글자는 `dg.*` 키), 설치 단계는 `install_steps.json`(두 언어의 제목과 설명, 명령). 고친 뒤 `python -X utf8 tools/build_site.py`로 다시 만든다. 두 언어가 어긋나면 `tools/test_site_sync.py`가 실패한다.

```
python -X utf8 tools/build_site.py             # site/index.html, site/en/index.html 생성
python -X utf8 -m unittest tools.test_site_sync
python -X utf8 tools/publish_pages.py          # 검사(상대 경로, 외부 로드 금지, 이메일 평문 금지, 허용 파일과 고아 파일, 명령 일치, 크기)
python -X utf8 -m unittest tools.test_publish_pages
```

그림은 `site/img/` 아래에 있다. 게임 화면을 아직 못 찍은 그림은 `tools/site/pending_images.json`에 적어 두면, 파일이 없는 동안 그 그림이 든 `<figure>`가 빠진 채 페이지가 만들어진다(본문과 캡션은 그림 없이도 읽힌다). 같은 이름으로 파일을 넣고 다시 만들면 그림이 나타난다. 캡션이 그림과 맞는지 그림을 직접 보고 확인한다.

배포는 `main`에 합쳐질 때 `pages.yml`이 한다. 같은 검사(`build_site.py --check`, `publish_pages.py`, 시험)를 다시 돌려 통과하면 `site/` 폴더를 올린다. 풀 리퀘스트에서는 검사만 한다. 저장소 Settings > Pages > Source 는 GitHub Actions 로 정해 둔다(소유자가 한 번 정한다).

이메일은 페이지 원문에 평문으로 두지 않고 스크립트로 조립한다(스팸 수집 방지). 로컬 확인은 `site/` 를 `<임시>/wow-ask/` 로 복사해 `python -m http.server` 로 서빙한다(하위 경로 재현).
