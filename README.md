**한국어** | [English](README.en.md)

> **언어 안내**: 애드온과 서비스의 영문 지원은 아직 준비되지 않았습니다(영문 클라이언트, 영문 화면, 영문 답변은 준비 중입니다).  
> 영문 README는 개요 안내용입니다.

<p align="center"><img src="docs/brand/wask-logo.svg" alt="Wask" width="320"></p>

# 와스크 (와우 애스크) · Wow Ask

**WoW 포에버 게임 안에서 내 캐릭터를 아는 AI에게 묻고, 확인된 답을 링크로 받습니다.**

`라이선스 GPL-3.0` · `상태 실험 중 (v0.0.1)` · `플랫폼 Windows` · `클라이언트 WoW Forever 한국어(koKR)`

와스크(와우 애스크, Wow Ask)는 WoW 포에버(WoW Forever) 한국어 클라이언트 플레이어를 위한 게임 안 AI 채팅입니다.  
직업, 레벨, 위치, 진행 중인 퀘스트를 읽어 두고, "다음에 뭘 해야 하지", "이 NPC는 어디 있지" 같은 질문에 지금 내 상태에 맞춰 답합니다.  
내 PC에서 도는 개인용 로컬 앱입니다.  
외부에 서버를 열지 않고, API 키 없이 Claude 구독 로그인만 씁니다.

퀘스트 목표까지 가는 방법을 물으면 퀘스트와 장소 이름이 링크로 나옵니다.  
말풍선 아래에는 신뢰도, 출처, 걸린 시간, 질의 ID가 붙습니다.

## 특징

| 특징 | 내용 |
|---|---|
| 내 캐릭터를 아는 답 | 직업, 레벨, 위치, 진행 중 퀘스트, 특성 포인트를 바탕으로 답합니다.<br>위치와 상태 정보는 질문마다 함께 보냅니다. |
| 확인한 것만 답함 | 자료로 확인한 내용만 적고, 확인하지 못한 것은 확인하지 못했다고 적습니다.<br>답 아래에 신뢰도와 출처가 붙습니다. |
| 링크로 이용 | 퀘스트, NPC, 아이템, 주문, 장소 이름이 링크입니다.<br>마우스를 올리면 툴팁이 뜨고, 누르면 지도에 표시되거나 길안내가 시작됩니다. |
| 내 PC의 로컬 서비스 | 서비스는 내 PC에서 돌고, 캐릭터 상태와 기억은 내 PC에만 저장됩니다.<br>개발자 서버는 없습니다. |

![퀘스트 진행 상태와 링크가 있는 답변](docs/img/answer-quests.png)

*"지금 위치에서 할 퀘스트" 버튼의 답입니다.  
`[진행 중, 가까운 곳]`, `[지금 받을 수 있음]`, `[지금은 보류]`처럼 상태를 먼저 적습니다.  
퀘스트는 노란색, 퀘스트를 주는 NPC는 주황색 링크입니다.*

**바로가기**: [설치](#설치) · [사용법](#사용법) · [현재 한계와 준비 중](#현재-한계와-준비-중) · [문서](#문서) · [랜딩 페이지](https://whyjp.github.io/wow-ask/)

## 작동 방식

![와스크 구조도: 게임 안 애드온이 C_Log로 질문을 내보내면 내 PC의 로컬 서비스가 로그를 읽고 claude -p와 도구(로컬 DB, 위키, 내 상태, 게임 API)로 답을 만들어 슬롯 파일로 돌려줍니다. 외부와 통신하는 곳은 질문마다 Anthropic, 필요할 때 azeroth.wiki, wowf.io와 웹, 설치와 대시보드에서 GitHub, wago.tools입니다.](docs/img/architecture.png)

[SVG 원본](docs/img/architecture.svg)

1. 애드온이 질문과 캐릭터 상태를 `C_Log`로 클라이언트 로그(`Logs\General.log`)에 씁니다.
2. 같은 PC의 로컬 서비스가 로그를 읽고 격리된 `claude -p`를 실행합니다.
3. 에이전트는 로컬 DB(`wowlocal`), LLM 위키(`wowwiki`), 내 캐릭터 상태(`wowfstate`), 게임 API 조회(`wowgame`), 웹 검색 도구를 씁니다.
4. 서비스가 답의 참조를 검증하고 링크로 바꿔, 미리 만들어 둔 슬롯 애드온 256개의 `Data.lua`에 씁니다.
5. 애드온이 `LoadAddOn`으로 읽어 말풍선과 링크로 보여 줍니다.
6. 긴 정리와 근거, 이력, 통계는 로컬 대시보드에서 봅니다. 주소는 서비스를 시작할 때 출력되는 `대시보드: http://127.0.0.1:<포트>/` 줄이나 `wask doctor` 에 나옵니다(포트는 18000 부터 비어 있는 첫 포트라 실행마다 바뀌는 것이 정상입니다).

통신 방식의 근거와 측정은 [`docs/08`](docs/08-beyond-wow-ai-architecture.md)과 [`docs/html/wow-ipc-research.html`](docs/html/wow-ipc-research.html)에 있습니다.

## 기능

- **추천 질문 버튼 4개와 직접 입력.** 입력은 200자까지입니다.
- **대화 스레드.**  
  주제별로 대화를 나누고, 후속 질문에서는 같은 대화의 이전 4턴을 함께 보냅니다.  
  최근 사용한 15개 대화를 유지합니다.
- **진행 단계 표시.** 기다리는 동안 질문 분석, 로컬 DB 조회 같은 단계가 보이고, 취소할 수 있습니다.
- **신뢰도와 출처.**  
  답 아래에 신뢰도(높음, 보통, 낮음), 근거 출처, 걸린 시간이 붙습니다.  
  도구가 하나도 확인하지 않은 답은 `높음`이 될 수 없습니다.
- **링크.**  
  퀘스트는 노란색, NPC는 주황색, 주문은 하늘색, 아이템은 품질 색입니다.  
  지도 지점은 청록색입니다.
- **퀘스트 툴팁.**  
  진행 중인 퀘스트 링크에 마우스를 올리면 레벨, 진행 중 표시, 목표별 진행도가 나옵니다.  
  1/1 완료는 초록색, 0/1 남은 것은 흰색입니다.  
  맨 아래 파란 글자는 클릭하면 퀘스트 보기(로그 열기 + 추적)가 된다는 안내입니다.
- **길안내 연동.**  
  NPC나 지도 지점 링크를 누르면 게임 기본 웨이포인트를 찍습니다.  
  갓존슨이 로드돼 있으면 별도 설정 없이 갓존슨 길안내도 함께 시작됩니다.
- **답할 수 있는 질문.** 퀘스트 진행과 연계 퀘스트, NPC 위치(돌아다니는 NPC의 경로 포함), 이동 경로와 거리, 아이템과 장비 추천, 직업 성장과 주문, 던전 입구, 전문기술(제작), 평판 보상.
- **창 사용.** 크기 조절, 투명 모드, 종족 색 테마, 호칭과 말투(페르소나) 설정.
- **내 캐릭터의 상태를 기억합니다.**  
  내 캐릭터의 지금 상태와 직전 상태를 기억합니다.  
  진행 중·완료 퀘스트, 알고 있는 기술, 장비 같은 22개 항목을 수집하고 항목마다 시각을 붙여 비교합니다.  
  기억은 내 PC 안에만 저장되고, 어떤 항목을 기억할지는 설정 > 기억 탭에서 항목별로 고릅니다.
- **로컬 대시보드.**  
  최종 정리, 질문 이력과 파이프라인, 통계, 콘솔, 기억 보기.  
  주소는 `127.0.0.1`에서만 열립니다.

## 설치

정식 설치는 PyPI 의 `wow-ask` 패키지 하나로 합니다(코드, 애드온, 데이터가 한 덩어리입니다).  
저장소를 받아 직접 실행하는 개발용 방법은 [아래](#개발용-저장소를-받아-설치)에 있습니다.  
같은 안내와 제거 방법이 [랜딩 페이지](https://whyjp.github.io/wow-ask/)에 있습니다.  
게임 안에서는 설정 > `기본` 탭의 `설치 방법` 버튼을 누르면 이 주소가 나타납니다.

**준비물**

- Windows와 WoW Forever 클라이언트.  
  기본 경로는 `C:\World of Warcraft\_forever_`이고, 다르면 `--game-root`로 지정합니다.
- [uv](https://docs.astral.sh/uv/getting-started/installation/).  
  PowerShell에서 `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`로 설치합니다.  
  Python 3.10 이상이 필요하고 3.13에서 확인했습니다.
- Claude Code(`claude`) 설치와 구독 로그인.  
  PowerShell에서 `irm https://claude.ai/install.ps1 | iex`로 설치하고, 새 PowerShell에서 `claude`를 실행해 로그인합니다.

**1. 설치 (게임을 끈 상태)**

```
uv tool install wow-ask
wask install
```

- `uv tool install wow-ask`는 PyPI에서 패키지를 받아 `wask` 명령을 만듭니다.  
  `wask`를 찾지 못하면 `uv tool update-shell`을 실행하고 새 PowerShell을 엽니다.
- `wask install`은 먼저 `Wow.exe`가 꺼져 있는지 확인하고 AddOns 폴더를 찾습니다(`--game-root`, 이전 설치에서 확인한 값, 환경 변수 `WOWF_GAME_ROOT`, 기본 경로 순서).  
  만들 것을 보여 주고 `[y/N]`로 묻습니다.  
  데이터를 `%LOCALAPPDATA%\wask`에 풀고 슬롯 256개를 만든 뒤, AddOns 폴더에 연결(Windows junction) 257개(`WowAsk` 1개와 슬롯 `WowAskSlot001`~`256`)를 만듭니다.  
  파일을 복사하지 않고, 이미 다른 폴더나 연결이 있으면 덮어쓰지 않고 멈춥니다.  
  `--dry-run`은 아무것도 쓰지 않고 할 일만 보이고, `--yes`는 질문에 예로 답합니다.
- CurseForge로 설치한 `WowAsk` 폴더(링크가 아닌 폴더)가 있으면 그대로 두고 슬롯 연결만 만듭니다.
- 만든 연결은 `%LOCALAPPDATA%\wask\addon-links.json`에 기록되고, `wask uninstall`은 이 기록에 있는 연결만 지웁니다.
- 상태는 `wask doctor`로 점검합니다(읽기만 합니다).

**2. 서비스 실행**

```
wask serve
```

서비스(`WowAskService`)를 시작합니다. 게임 폴더가 기본 경로가 아니면 `--game-root "<경로>"`를 붙입니다.  
옵션은 `wask serve --help`로 봅니다.  
게임을 하는 동안 서비스가 켜져 있어야 합니다.  
서비스가 꺼져 있으면 질문을 보내도 답이 오지 않습니다.

**3. 게임 시작**

Battle.net에서 게임을 실행하고, 애드온 목록에서 와스크가 켜져 있는지 봅니다.  
월드에서 `/wask`를 입력하거나 말풍선 모양 W 아이콘을 눌러 창을 엽니다.  
애드온이 새로 연결되었거나 TOC 파일이 바뀐 뒤에는 `/reload`가 아니라 클라이언트를 완전히 다시 시작해야 합니다.

**제거**

```
wask uninstall
uv tool uninstall wow-ask
```

게임을 끈 상태에서 `wask uninstall`이 `wask install`이 만든 AddOns의 연결만 지웁니다.  
같은 이름이어도 다른 곳을 가리키는 연결과 연결이 아닌 폴더는 건드리지 않고, 데이터와 슬롯(`%LOCALAPPDATA%\wask`)도 지우지 않습니다.  
`--dry-run`은 할 일만 보입니다.  
그다음 `uv tool uninstall wow-ask`로 프로그램을 지웁니다(연결을 먼저 끊지 않으면 AddOns에 끊긴 연결이 남습니다).

### 개발용: 저장소를 받아 설치

저장소를 받아 직접 실행하는 방법입니다. 서비스 `WowAskService-dev`와 애드온 `WowAsk-dev`가 짝이고 정식 설치와 함께 둘 수 있습니다.  
정식 설치만 쓴다면 이 절은 필요 없습니다.

**개발용 준비물**

- Windows와 WoW Forever 클라이언트.  
  기본 경로는 `C:\World of Warcraft\_forever_`이고, 다르면 `-GameRoot`로 지정합니다.
- Python 3.10 이상(3.13에서 확인).  
  [python.org/downloads](https://www.python.org/downloads/)에서 설치합니다.  
  지금은 외부 패키지 없이 동작하며, 기능에 필요한 라이브러리는 추가해 씁니다([`docs/33`](docs/33-distribution-and-fe-shell.md)).
- Claude Code(`claude`) 설치와 구독 로그인.  
  PowerShell에서 `irm https://claude.ai/install.ps1 | iex`로 설치하고, 새 PowerShell에서 `claude`를 실행해 로그인합니다.
- GitHub CLI(`gh`) 설치와 로그인.  
  로컬 DB와 게임 API 목록(`api_catalog.py`)을 만들 때만 씁니다.  
  `winget install --id GitHub.cli --source winget` 다음 `gh auth login`을 실행합니다.
- git, 또는 GitHub 저장소 페이지의 ZIP 내려받기.
- 선택: `Pillow`(대시보드 아이콘 변환 가속). `python -m pip install Pillow`

**개발 1. 저장소 받기**

```
git clone https://github.com/whyjp/wow-ask.git
cd wow-ask
```

**개발 2. 준비 (게임을 끈 상태, 저장소 폴더의 PowerShell)**

```
pushd tools\wowf_ask; python -X utf8 -m wask.slots init --variant dev; popd
python -X utf8 tools\wowf_db\build.py build
python -X utf8 tools\wowf_db\build.py build --wago
powershell -ExecutionPolicy Bypass -File tools\wowf_ask\install.ps1
```

- `wask.slots init --variant dev`는 응답 전달용 슬롯 256개(`dev/WowAskDevSlots`)를 만듭니다(`tools\wowf_ask` 폴더로 옮겨 실행하고 돌아옵니다).
- `build.py build`는 로컬 DB(약 85MB)를 만듭니다.  
  `gh` 로그인이 필요합니다.  
  데이터 팩 내려받기는 준비 중입니다.
- `build.py build --wago`는 wago.tools DB2 표(주문, 특성, 업적 등)를 추가합니다([`docs/14`](docs/14-local-db.md) 11절).
- `install.ps1`은 AddOns 폴더에 개발용 애드온 폴더 `WowAsk-dev`(TOC와 표시 파일 `.wowask-deploy.json`을 쓰고 하위 폴더를 연결)와 슬롯 연결 256개, 항목 257개를 만듭니다(서비스 `WowAskService-dev`의 짝).  
  AddOns에 이 저장소가 만든 정식 이름 연결(`WowAsk`, `WowAskSlot*`)이 있으면 `uninstall.ps1`을 먼저 실행합니다. `WowAsk`나 `WowAskSlot001`이 있으면 `install.ps1`이 알립니다(정식·dev 애드온이 함께 로드됩니다. CurseForge로 설치한 정식 애드온이면 의도한 것인지 확인만 하면 됩니다).  
  파일을 복사하지 않고, 이미 다른 폴더가 있으면 덮어쓰지 않습니다.  
  게임 폴더가 기본 경로가 아니면 끝에 `-GameRoot <경로>`를 붙입니다.

**개발 3. 서비스 실행**

```
pushd tools\wowf_ask; python -X utf8 -m wask serve --game-root "C:\World of Warcraft\_forever_"
```

`tools\wowf_ask` 폴더로 옮겨 서비스(`wask serve`)를 시작합니다. 옵션은 `python -X utf8 -m wask serve --help`로 봅니다.  
서비스를 끈 뒤 `popd` 로 저장소 폴더로 돌아옵니다. `--repo`, `--data-dir`, `--resource-dir`, `--game-root` 에 상대 경로를 주면 `tools\wowf_ask` 기준으로 풀리므로 절대 경로로 씁니다.  
게임을 하는 동안 서비스가 켜져 있어야 합니다.  
서비스가 꺼져 있으면 질문을 보내도 답이 오지 않습니다.  
`--no-claude --fake-delay 3`을 붙이면 `claude` 없이 가짜 응답으로 연결만 확인할 수 있습니다.

**개발 4. 게임 시작**

Battle.net에서 게임을 실행하고, 월드에서 `/wask`를 입력하거나 말풍선 모양 W 아이콘을 눌러 창을 엽니다.  
새 TOC 파일이 있는 업데이트 뒤에는 `/reload`가 아니라 클라이언트를 완전히 다시 시작해야 합니다.

**개발용 제거**

```
powershell -ExecutionPolicy Bypass -File tools\wowf_ask\uninstall.ps1
```

게임을 끈 상태에서 AddOns의 와스크 항목 257개(`WowAsk-dev` 폴더와 슬롯 연결 256개)를 제거합니다.  
저장소 원본은 지우지 않습니다.  
이어서 서비스를 끄고 저장소 폴더와 DB 파일(`data/db/local.sqlite`)을 지웁니다.

## 사용법

1. 창 아래의 추천 질문 버튼(`추천 사냥터`, `다음 레벨 성장`, `지금 위치에서 할 퀘스트`, `이 직업의 다음 목표`)부터 눌러 봅니다.
2. 직접 물으려면 입력칸에 200자까지 쓰고 전송을 누릅니다.
3. 답을 기다리는 동안 지금 하는 일이 단계별로 보입니다.  
   기다리기 싫으면 취소를 누릅니다.  
   응답은 보통 20초 안팎이고, 길면 40초를 넘기도 합니다.
4. 답 아래의 `신뢰도 · 근거 출처 · 걸린 시간`을 확인합니다.  
   신뢰도가 낮거나 "근거가 약합니다"가 보이면 게임에서 직접 확인해야 합니다.
5. 링크에 마우스를 올리거나 눌러 툴팁, 퀘스트 로그, 지도를 엽니다.
6. 슬롯이 모자라면 창에 나타나는 `리로드로 슬롯 복구` 버튼이나 `/reload`로 복구합니다.

| 명령 | 하는 일 |
|---|---|
| `/wask` | 창 열기와 닫기(별칭 `/wowfask`, `/wfa`, `/와스크`) |
| `/wask hunt`, `/wask growth` | 추천 사냥터, 다음 레벨 성장 질문을 바로 보냅니다 |
| `/wask new` | 새 채팅을 시작합니다 |
| `/wask 투명` | 투명 모드 켜고 끄기(`on`, `off`, 투명도 0.2~0.8) |
| `/wask clearall` | 모든 대화를 지웁니다(설정은 유지) |
| `/wask cancel` | 진행 중인 질문을 취소합니다 |
| `/wask status` | 연결 상태와 남은 슬롯을 봅니다 |
| `/wask gj (on\|off)` | 갓존슨 길안내 연동 상태를 보거나 켜고 끕니다 |

## 메모리 구조

와스크의 메모리는 대화(스레드)마다 나뉜 원문 중심 구조입니다.  
작은 데이터에서는 원문을 그대로 넣는 쪽이 요약이나 추출보다 정확하다는 연구 결과가 있습니다[12][13].  
그래서 최근 턴 원문을 1차 자료로 두고, 요약과 대상 목록은 길잡이로만 씁니다.  
모든 기록은 서비스가 규칙으로 처리하며 모델 호출을 더하지 않습니다.  
논문의 방식을 구현한 것은 아닙니다.  
설계 근거로 참고해 아이디어를 축소해 적용했습니다.

| 구성 | 내용 | 상태 |
|---|---|---|
| 스레드 메모리 | 대화마다 최근 4턴 원문(질문 200자, 답 400자), 밀려난 턴의 한 줄 요지(최대 10줄), 서비스가 검증한 대상 목록(최대 24개), 답하지 못한 질문(최대 5개).<br>다른 대화의 내용은 섞이지 않습니다.<br>파일은 `data/ask/threads/`에 있고 30일 쓰지 않으면 지웁니다 [4][8][12][13] | 구현됨 |
| 지시어 해소 | "거기", "그 퀘스트" 같은 후속 질문에서 앞 대화에 나온 대상을 후보로 찾아 줍니다 | 구현됨 |
| 플레이어 상태와 메모 | 게임이 보낸 상태 22개 항목과, 에이전트가 `remember`로 남기고 `player_notes` 도구로 읽는 메모(최대 50개, 200자).<br>작은 상주 블록과 필요할 때 도구 조회라는 구도를 참고했습니다 [4] | 구현됨 |
| 메모리 유형 구분 | 이번 질문의 프롬프트, 대화 이력, 사용자 메모, 게임 상태, 지식(위키·DB)으로 나누는 틀 [1][2][3] | 설계 기준 |
| 전체 메모리 노트의 유효 구간 | 노트에 `valid_from`, `valid_to`를 두고, 게임 상태와 어긋나면 무효로 닫고 기록은 남깁니다 [7][11] | 설계됨, 구현 전 |
| 노트 선택과 수명 | 최신성, 중요도, 관련성 점수로 프롬프트에 넣을 노트를 고르고, 쓰일 때마다 수명을 연장합니다 [5][6] | 설계됨, 구현 전 |
| 기억 쓰기 검사 | 웹을 읽은 같은 실행에서 나온 `remember`는 격리하고, 지시문 꼴 문장은 버립니다 [14] | 설계됨, 구현 전 |
| 평가 계획 | 후속 질문, 스레드 격리, 낡은 사실 처리, 주입 시험을 나눈 평가 범주 [9][10][11] | 설계됨, 구현 전 |

상세한 설계와 근거는 [`docs/19-memory.md`](docs/19-memory.md), 출처와 신뢰도 등급은 [`docs/results/memory/sources.md`](docs/results/memory/sources.md), 후보별 비교와 벤치마크 수치는 [`docs/results/memory/comparison.md`](docs/results/memory/comparison.md)에 있습니다.  
참고 문헌은 [아래](#참고-문헌)에 모았습니다.

## 현재 한계와 준비 중

**한계**

- 실험 프로젝트입니다.  
  답이 틀릴 수 있고, 신뢰도 표시와 근거 검증은 정답률을 보장하지 않습니다.
- Windows와 WoW Forever 한국어 클라이언트(빌드 1.60.1.x)에서만 확인했습니다.  
  클라이언트 업데이트로 로그 버퍼나 슬롯 로드 동작이 바뀌면 통신이 깨질 수 있습니다.
- 슬롯은 UI 세션당 1회용이라 많이 쓰면 `/reload`가 필요합니다.  
  슬롯 폴더 추가는 클라이언트 재시작을 요구합니다.
- 질의마다 약 55KB를 클라이언트 로그에 씁니다.
- 답변 생성은 Claude 구독 사용량을 씁니다.  
  일일 상한은 `--daily-usd`로 정합니다.
- 로컬 DB는 Era 기준선 데이터라 포에버 신규 콘텐츠는 빠질 수 있습니다.  
  위키 페이지로 보완합니다.
- 가격과 경매장 시세는 답하지 못합니다.  
  파티 모집 규칙 같은 커뮤니티 관행도 단정하지 않습니다.
- 한국어 이름이 비어 있는 NPC와 오브젝트는 영어 이름으로 나올 수 있습니다.
- Questie 추적은 Questie가 켜진 상태에서 게임 동작을 확인하지 못했습니다.  
  Leatrix Maps는 호출할 길안내 방법이 없어 효과가 없습니다.
- 외부 프로그램과 연동하는 애드온은 약관상 회색 지대일 수 있습니다([`docs/07`](docs/07-lua-external-ipc-research.md) 0절).  
  사용 책임은 사용자에게 있습니다.

**준비 중**

- **영문 지원.**  
  영문 클라이언트, 영문 화면, 영문 답변.  
  지금은 한국어 클라이언트만 지원합니다.
- **바탕화면 바로가기** 만들기(`wask install`이 맡을 예정입니다).
- **네이티브 창과 트레이.** pywebview 창과 트레이 아이콘(결정됨, 미구현).
- **다른 에이전트 지원.** Codex, Cursor, Grok([`docs/21`](docs/21-providers.md)).
- **전체 메모리 노트.** 위 [메모리 구조](#메모리-구조)의 설계됨 항목.
- **행동 이력(시간순 이벤트 기록).**  
  준비 중입니다.  
  지금은 22개 상태 항목의 현재값과 직전값을 시각과 함께 보관합니다.
- **CurseForge 배포.** 아직 없습니다.
- **macOS.** 추후입니다.

## 개인정보와 보안

**요약.**  
와스크는 개발자 서버를 운영하지 않으며, 개발자의 서버로 데이터를 보내지 않습니다.  
텔레메트리, 분석, 계정도 없습니다.  
질문을 처리하는 과정에서 내 PC의 Claude(구독 로그인)가 질문과 필요한 자료를 Anthropic으로 보냅니다.  
웹 조회 때는 검색어가 외부로 나갑니다.  
캐릭터 상태와 기억은 내 PC에만 저장됩니다.

**밖으로 나가는 것.**  
코드로 확인한 외부 통신은 아래 표와 같습니다.  
[구조도](#작동-방식)에는 시점별로 세 묶음(질문마다, 필요할 때, 설치와 대시보드)으로 표시했습니다.

| 시점 | 어디로 | 무엇이 나가나요 |
|---|---|---|
| 질문마다 | Anthropic(내 PC의 `claude -p`, 구독 로그인) | 질문, 답에 필요한 자료(종족, 진영, 직업, 레벨, 지역과 좌표, 진행 중 퀘스트, 장비 아이템 ID 등 캐릭터 상태 일부), 에이전트가 도구로 조회한 결과(저장된 상태의 가방, 소지금, 화폐, 평판 등 포함), 후속 질문이면 이전 4턴(잘라낸 원문) |
| 질문마다 | 웹 검색과 열람(모델이 필요하다고 판단할 때) | 모델이 만든 검색어와 열람할 주소 |
| 필요할 때만 | `azeroth.wiki`(wowdb 조회), `wowf.io`(질문별 소량 조회) | 서비스는 로컬 DB에 없는 엔티티 이름을 조회합니다.<br>모델이 도구로 조회할 때는 모델이 정한 인자가 그대로 나갑니다.<br>`wowf.io` 조회는 빠른 답과 로컬 우선 모드에서는 호출하지 않습니다 |
| 대시보드를 볼 때 | `wago.tools`, `azeroth.wiki` | 아이콘 경로(파일 ID) 요청.<br>받은 이미지는 이 PC에 캐시합니다 |
| 설치할 때 | GitHub(`gh`), `wago.tools` | 로컬 DB와 게임 API 목록을 만들기 위한 공개 데이터 내려받기.<br>내 정보는 보내지 않습니다 |

**읽지도 보내지도 않는 것.**  
캐릭터 이름, 서버 이름, 길드 이름, 파티원 이름, 친구 목록, 채팅 내용, 우편, 경매장, 계정 정보입니다.  
게임 API 조회에서도 이런 식별 계통은 차단 목록으로 거릅니다.  
목록 방식이라 새로 발견되는 식별 API가 통과할 수 있습니다 `[미검증]`.  
다만 가방(아이템 번호와 개수), 소지금, 화폐(수량)는 저장된 상태 22개 항목에 들어 있고 기본으로 켜져 있습니다.  
설정 > 기억 탭에서 끌 수 있고, 켜 두면 에이전트가 필요할 때 읽어 Anthropic으로 전달될 수 있습니다.  
캐릭터는 의미 없는 번호(해시)로만 구분합니다.  
게임에서 서비스로 보내는 질문 정보는 창의 전송 미리보기에 보입니다.  
에이전트가 필요할 때 읽는 저장된 상태(가방, 소지금, 화폐, 평판 등, 설정 > 기억에서 끌 수 있음)는 미리보기에 내용이 나오지 않습니다.

**내 PC에만 저장되는 것.**  
캐릭터 상태, 대화 스레드, 기억(메모), 질문 기록, 비용 기록이 `data/ask/` 아래에 저장됩니다.  
이 내용은 저장소나 개발자에게 올라가지 않습니다.  
다만 답을 만들 때 필요한 부분(후속 질문의 이전 4턴, 에이전트가 조회한 상태와 메모)은 위 표대로 Claude로 전달될 수 있습니다.  
저장 기간은 대화 스레드 30일(마지막 사용 기준), 플레이어 프로필 180일입니다.  
질문 기록(`data/ask/queries.jsonl`)에는 질문 원문(200자 이하)이 최근 200건까지 남습니다.

**지우는 방법.**  
대화 목록 맨 아래 `모든 대화 삭제` 버튼이나 `/wask clearall`로 대화를 지웁니다.  
서비스 쪽 저장 정보는 서비스를 끈 뒤 `wask serve --forget <캐릭터 번호|all>`로 지웁니다(서비스가 떠 있으면 거부합니다).  
질문 기록을 지우려면 서비스를 끈 뒤 `data/ask/queries.jsonl`을 지웁니다.

**그 밖의 보안.**  
대시보드는 `127.0.0.1`에서만 열리는 읽기 중심 화면입니다.  
게임 폴더는 읽기만 하고, 코드가 게임 폴더에 쓰는 것은 사용자가 직접 실행한 `wask install`이 AddOns에 만드는 연결(`WowAsk`와 슬롯 `WowAskSlot*`), 개발용 `install.ps1`이 만드는 `WowAsk-dev` 폴더(`WowAsk-dev.toc`, `.wowask-deploy.json`, 하위 연결)와 슬롯 연결뿐입니다.  
메모리 읽기, 입력 합성, 코드 주입을 하지 않고 문서화된 애드온 API만 씁니다.  
취약점이나 개인정보 노출은 공개 이슈 대신 [`SECURITY.md`](SECURITY.md)의 경로로 알려 주시기 바랍니다.

## 문서

| 문서 | 내용 |
|---|---|
| [`docs/index.md`](docs/index.md) | 문서 목차 |
| [`docs/privacy.md`](docs/privacy.md) | 개인정보와 외부 통신 데이터 흐름 |
| [`docs/11-mvp-contract.md`](docs/11-mvp-contract.md) | 애드온과 백엔드 계약, 기능 이력 |
| [`docs/12-dashboard-contract.md`](docs/12-dashboard-contract.md) | 로컬 대시보드 계약 |
| [`docs/14-local-db.md`](docs/14-local-db.md) | 로컬 DB 원천, 스키마, 생성 방법 |
| [`docs/16-grounding.md`](docs/16-grounding.md) | 답변의 문장 단위 근거 검증 |
| [`docs/19-memory.md`](docs/19-memory.md) | 메모리 설계와 근거 |
| [`docs/30-data-sources-and-update-guide.md`](docs/30-data-sources-and-update-guide.md) | 데이터 출처와 갱신 절차 |
| [`docs/31-godjohnson-integration.md`](docs/31-godjohnson-integration.md) | 갓존슨 길안내 연동 |
| [`docs/33-distribution-and-fe-shell.md`](docs/33-distribution-and-fe-shell.md) | 배포 방향(uv)과 화면 형태 |
| [`docs/07`](docs/07-lua-external-ipc-research.md), [`docs/08`](docs/08-beyond-wow-ai-architecture.md) | 애드온과 외부 프로그램의 통신 연구, wow-ai 비교 |
| [`docs/brand.md`](docs/brand.md) | 이름 표기, 로고, 색 |
| [`docs/html/project-overview.html`](docs/html/project-overview.html) | 구조, 기능, 사례를 정리한 개요(저장소를 받아 브라우저로 엽니다) |
| [`tools/wowf_ask/README.md`](tools/wowf_ask/README.md), [`dev/WowAsk/README.md`](dev/WowAsk/README.md) | 서비스 옵션, 애드온 동작 |
| [`wiki/README.md`](wiki/README.md) | LLM 위키 규칙 |

## 기여, 라이선스, 고지

**기여와 문의.**  
개발자는 GitHub `whyjp`입니다.  
버그와 제안은 저장소 [Issues](https://github.com/whyjp/wow-ask/issues)로 보내 주시기 바랍니다.  
개발 환경, 저장소 구조, 테스트, 규칙은 [`CONTRIBUTING.md`](CONTRIBUTING.md)에 있습니다.  
CurseForge 페이지는 아직 없습니다.

**라이선스.**  
코드는 [GNU General Public License v3.0](LICENSE)입니다.  
예외로 대시보드와 랜딩이 함께 쓰는 와스크 CSS([`css/`](css/README.md))는 MIT([`css/LICENSE`](css/LICENSE))이고, 그 안의 Wanted Sans 글꼴은 SIL OFL 1.1입니다.  
와스크 CSS는 Blizzard Entertainment와 제휴하지 않은 비공식·비영리 팬메이드 CSS이며 블리자드 자산을 넣지 않았습니다([`css/NOTICE.md`](css/NOTICE.md)).  
Copyright (C) 2026 whyjp.  
이 프로그램은 자유 소프트웨어이며 GPL-3.0 조건에 따라 재배포하거나 수정할 수 있습니다.  
어떤 보증도 하지 않습니다.

**제3자 고지.**  
제3자 데이터와 참고 프로젝트(QuestieDB, wago.tools DB2, Blizzard UI 문서 등)는 [`NOTICE.md`](NOTICE.md)에 정리했습니다.  
원본 로컬 DB(`local.sqlite`)와 생성기 출력(`data/`)은 저장소에 넣지 않고, 압축한 데이터 팩(`datapack/local.sqlite.xz`)만 커밋합니다.  
QuestieDB 데이터의 라이선스 단서와 Blizzard 게임 데이터 고지는 [`docs/14-local-db.md`](docs/14-local-db.md)와 [`licenses/`](licenses/)에 있습니다.  
LLM 위키(`wiki/`)는 공략 글의 사실만 자기 표현으로 요약하고 페이지마다 출처를 적습니다([`wiki/README.md`](wiki/README.md)).

**wow-ai.**  
[wow-ai](https://github.com/chelinho139/wow-ai)(chelinho139, MIT)는 WoW Forever 안에서 로컬 코딩 에이전트와 대화하는 프로젝트입니다.  
와스크는 그 설계를 읽고, 응답 전달용 LoD 슬롯 방식을 참고했습니다.  
코드는 복사하지 않았습니다.  
질문을 내보내는 방식은 클라이언트 로그 읽기입니다.  
자세한 정독과 비교표는 [`docs/07`](docs/07-lua-external-ipc-research.md)에 있습니다.

**면책.**  
이 프로젝트는 Blizzard Entertainment와 관련이 없고 승인받지 않은 비공식 도구입니다.  
World of Warcraft와 관련 이름은 Blizzard Entertainment, Inc.의 상표입니다.

## 참고 문헌

메모리 구조의 설계 근거로 참고한 문헌입니다.  
각 항목의 "쓰인 곳"은 이 프로젝트에서 그 아이디어를 쓴 자리이고, 구현 여부는 위 [메모리 구조](#메모리-구조) 표를 따릅니다.  
벤치마크 수치는 자체 보고와 논쟁이 있어 싣지 않았습니다.

1. Sumers, Yao, Narasimhan, Griffiths. *Cognitive Architectures for Language Agents (CoALA).* 2023. TMLR 2024. [arXiv:2309.02427](https://arxiv.org/abs/2309.02427)  
   쓰인 곳: 작업, 에피소드, 시맨틱 메모리를 나누는 개념 틀.  
   와스크의 메모리 계층 구분의 기준.
2. Zhang 외. *A Survey on the Memory Mechanism of Large Language Model based Agents.* 2024. [arXiv:2404.13501](https://arxiv.org/abs/2404.13501)  
   쓰인 곳: 쓰기, 관리, 읽기 연산으로 설계를 점검하는 틀.
3. Hu 외. *Memory in the Age of AI Agents.* 2025. [arXiv:2512.13564](https://arxiv.org/abs/2512.13564)  
   쓰인 곳: API 모델을 쓰므로 프롬프트에 넣는 토큰 수준 메모리만 다룬다는 범위 설정.
4. Packer 외. *MemGPT: Towards LLMs as Operating Systems.* 2023. [arXiv:2310.08560](https://arxiv.org/abs/2310.08560)  
   쓰인 곳: 작은 상주 블록과 필요할 때 도구로 꺼내는 구도(메모 `player_notes`).
5. Park, O'Brien, Cai, Morris, Liang, Bernstein. *Generative Agents: Interactive Simulacra of Human Behavior.* 2023. [arXiv:2304.03442](https://arxiv.org/abs/2304.03442)  
   쓰인 곳: 노트 선택 점수식(최신성, 중요도, 관련성).  
   중요도는 종류별 고정값을 씁니다(설계).
6. Zhong 외. *MemoryBank: Enhancing Large Language Models with Long-Term Memory.* 2023. [arXiv:2305.10250](https://arxiv.org/abs/2305.10250)  
   쓰인 곳: 노트가 쓰일 때마다 수명을 연장하는 규칙(설계).
7. Rasmussen, Paliychuk, Beauvais, Ryan, Chalef. *Zep: A Temporal Knowledge Graph Architecture for Agent Memory.* 2025. [arXiv:2501.13956](https://arxiv.org/abs/2501.13956)  
   쓰인 곳: 사실 시간(`valid_from`, `valid_to`)과 기록 시간(`t`, `closed_t`)의 4필드, 그리고 무효로 닫고 기록은 남기는 원칙(설계).
8. Lee, Chen, Furuta, Canny, Fischer. *A Human-Inspired Reading Agent with Gist Memory of Very Long Contexts (ReadAgent).* ICML 2024. [arXiv:2402.09727](https://arxiv.org/abs/2402.09727)  
   쓰인 곳: 요지와 원문을 함께 두는 구도.  
   밀려난 턴은 한 줄 요지로 남기고 사실은 원문에서 확인합니다.
9. Maharana 외. *Evaluating Very Long-Term Conversational Memory of LLM Agents (LoCoMo).* ACL 2024. [arXiv:2402.17753](https://arxiv.org/abs/2402.17753)  
   쓰인 곳: 평가 질문 유형 분류(설계).
10. Wu 외. *LongMemEval: Benchmarking Chat Assistants on Long-Term Interactive Memory.* ICLR 2025. [arXiv:2410.10813](https://arxiv.org/abs/2410.10813)  
    쓰인 곳: 평가 범주와 지표(정보 추출, 다중 세션 추론, 시간 추론, 지식 갱신, 기권)를 와스크 상황으로 옮김(설계).
11. Hu, Wang, McAuley. *Evaluating Memory in LLM Agents via Incremental Multi-Turn Interactions (MemoryAgentBench).* ICLR 2026. [arXiv:2507.05257](https://arxiv.org/abs/2507.05257)  
    쓰인 곳: 낡은 사실 버리기(선택적 망각)가 약점이라는 근거로, 무효화는 게임 상태 대조 규칙으로 처리합니다(설계).
12. Pakhomov, Nijkamp, Xiong. *Convomem Benchmark: Why Your First 150 Conversations Don't Need RAG.* 2025. [arXiv:2511.10523](https://arxiv.org/abs/2511.10523)  
    쓰인 곳: 대화 수가 적을 때는 전체 원문을 넣는 쪽이 낫다는 근거.  
    스레드 메모리가 최근 턴 원문을 그대로 넣는 결정의 바탕입니다.
13. An. *Fidelity Before Structure: Verbatim Chunks Beat Lossy Artifact Extraction in Long-Conversation LLM Memory.* 2025. [arXiv:2601.00821](https://arxiv.org/abs/2601.00821)  
    쓰인 곳: 원문 우선, 요약과 추출은 보조라는 원칙.
14. Dong 외. *Memory Injection Attacks on LLM Agents via Query-Only Interaction (MINJA).* 2025. [arXiv:2503.03704](https://arxiv.org/abs/2503.03704)  
    쓰인 곳: 질문만으로 기억을 오염시킬 수 있다는 위협 모델.  
    기억 쓰기 전 검사와 격리의 바탕입니다(설계).
