<p align="center"><img src="docs/brand/wask-logo.png" alt="Wask" width="320"></p>

# 와스크 (와우 애스크) · Wow Ask

**WoW Forever 게임 안에서 자연어로 묻고, 현재 캐릭터 상태를 근거로 답을 받는 실험용 도우미.**

> **English summary.** Wask ("Wow Ask", repository `wow-ask`) is an experimental in-game question assistant for *World of Warcraft: Forever*. A Lua addon sends your question together with a snapshot of the current character (race, class, level, zone, quests), and a local Python service runs an isolated `claude -p` agent that answers from a local quest/NPC/spell database, an LLM wiki and the web. Answers come back into the game within the addon sandbox: no memory reading, no input injection, no code injection. It builds on ideas from [wow-ai](https://github.com/chelinho139/wow-ai) and is not affiliated with Blizzard Entertainment. Code is licensed under GPL-3.0; documentation is mostly in Korean.

![와스크: 퀘스트와 주문 이름이 아이콘이 붙은 링크로 표시되는 인게임 답변 화면](docs/img/addon-answer-links.png)

*"이 직업의 다음 목표" 버튼 하나로 받은 답변. 캐릭터의 현재 상태(종족, 직업, 레벨, 진영, 지역)를 함께 보내고, 주문과 퀘스트 이름은 아이콘이 붙은 링크가 된다(주문은 하늘색, 퀘스트는 노란색). 링크에 마우스를 올리면 툴팁이 뜨고 퀘스트는 클릭하면 퀘스트 로그가 열린다. 말풍선 아래에 `신뢰도 · 근거 출처 · 걸린 시간`이 표시된다.*

## 무엇인가

와스크(와우 애스크, Wow Ask)는 WoW 포에버(WoW Forever, 한국어 클라이언트 `koKR`) 플레이어가 게임을 떠나지 않고 "다음에 뭘 해야 하지", "이 퀘스트 NPC는 어디 있지" 같은 질문을 할 수 있게 하는 도우미다.

- 인게임 애드온(Lua)이 질문과 현재 캐릭터 상태를 모은다.
- 같은 PC에서 도는 백엔드 서비스(Python)가 격리된 `claude -p`를 실행한다. 에이전트는 로컬 DB, LLM 위키, 게임 API 조회, 웹 검색을 도구로 써서 답을 만든다.
- 답은 짧게 게임에 표시되고, 긴 정리와 근거는 로컬 대시보드에서 본다.

개인 실험 프로젝트이며 공식 도구가 아니다.

## wow-ai 와의 관계

[wow-ai](https://github.com/chelinho139/wow-ai)(chelinho139, MIT)는 WoW Forever 안에서 Claude Code, Codex 같은 로컬 코딩 에이전트와 대화하게 해 주는 애드온과 브리지다. 애드온이 메시지를 화면 왼쪽 위의 색 픽셀 띠로 그리면 브리지가 화면을 캡처해 읽고, 답은 미리 만들어 둔 LoadOnDemand 슬롯 애드온에 써서 게임이 읽게 한다. 캐릭터, 레벨, 지역, 특성, 전문 기술, 퀘스트 로그도 에이전트에 넘길 수 있고, 지도에 경로를 그리거나 매크로를 만들어 준다. 애드온 샌드박스 안에서 외부 에이전트와 실용적으로 왕복하는 방법을 보여 준 프로젝트다. 조사 기준 버전은 v0.5.0이고, 저장소의 마지막 push는 2026-11-04다(2026-12-03 확인).

와스크는 이 설계를 자세히 읽고(`docs/07` 2절) 이 PC의 빌드에서 직접 측정해(`docs/08` 9절) 이어받을 부분과 바꿀 부분을 정했다. 코드는 복사하지 않았다. wow-ai가 남긴 연구를 이어받아 더 넓은 실험으로 키우는 것이 이 저장소의 목표다.

| 항목 | wow-ai | wow-ask |
|---|---|---|
| 목적 | 게임 안에서 범용 코딩 에이전트와 대화(캐릭터 정보 첨부 가능) | 게임 질문 응답에 특화 |
| 게임 → 외부 | 화면 픽셀 띠 + 화면 캡처(250ms 주기) | `C_Log.LogMessage` → `Logs\General.log` tail + 약 50KB 패딩(pump)으로 약 20ms 도착 `[측정]` |
| 외부 → 게임 | LoD 슬롯 풀 200개 + `.wav` 준비 신호 | **같은 LoD 슬롯 방식 계승**(256개). 신호 파일 대신 pump와 적응형 폴링 |
| 화면 의존 | 창 모드 필요, 가려지면 실패 | 화면 캡처 없음 |
| 답의 근거 | 에이전트의 지식과 도구, 선택적으로 캐릭터·퀘스트 로그 | 캐릭터 상태 + 로컬 DB(QuestieDB, wago DB2 기반), LLM 위키, 게임 API 실시간 조회, 웹 검색 |
| 검증 | - | 문장 단위 근거 검증(관찰 모드), 74문항 기준선 |
| 기억 | 채팅별 에이전트 세션 | 대화 스레드 메모리(로컬, 30일), 플레이어 프로필 |
| 화면 밖 | - | 로컬 대시보드(정리, 이력, 통계, 콘솔) |
| 에이전트 | Claude Code, Codex, Grok Build 등 여러 개 | 현재 `claude -p`만. 다른 에이전트는 예정 |
| 플랫폼 | Windows, Linux(Wine), macOS | Windows만 확인 |
| 지도 표시, 매크로 생성 | 있음 | 없음 |

## 주요 기능

- 자유 질문과 빠른 질문 버튼(사냥터, 성장, 직업 목표 등), 여러 턴 대화와 대화 스레드
- 현재 캐릭터 상태 수집: 종족, 직업, 레벨, 진영, 지역, 진행 중 퀘스트, 장비, 전문 기술(감춘 값은 읽지 않음)
- 답 안의 주문, 퀘스트, NPC, 아이템 이름을 아이콘 링크로 바꾸고 툴팁, 퀘스트 로그, 위치 버튼과 연결
- 백엔드 에이전트 도구: 로컬 DB(`wowlocal`), LLM 위키(`wowwiki`), 게임 API 허용 목록 조회(`wowgame`), 웹 검색
- 근거 검증, 신뢰도 표시, 시간 초과 시 확인된 사실로 답하는 폴백
- 로컬 대시보드: 확장 최종 정리, 이력, 통계, 콘솔, 플레이어 메모리 보기

현재 기능, 구조, 사례, 로드맵 전체 정리는 [`docs/html/project-overview.html`](docs/html/project-overview.html)에 있다. GitHub에서는 HTML이 소스로 보이므로 저장소를 받아 브라우저로 연다.

예정 기능 중 하나로 다른 에이전트(Codex, Cursor, Grok) 지원을 설계하고 있다([`docs/21-providers.md`](docs/21-providers.md)).

## 구조

```
인게임 애드온 (Lua)            백엔드 서비스 (Python)               대시보드 (로컬 웹)
질문 + 현재 상태 수집  --C_Log + pump-->  로그 tail, 캐시,        --SSE-->  확장 최종 정리,
말풍선으로 3줄 답 표시 <--LoD 슬롯 --  격리된 claude -p                      이력, 통계, 콘솔
                                      + 로컬 DB / 위키 / 웹 검색 MCP
```

- 질문 전달: 애드온이 `C_Log`로 쓴 줄을 클라이언트가 약 50KB 단위로 `General.log`에 내려쓴다. 질의 뒤에 패딩(pump)을 써서 20ms 안에 도착시킨다.
- 답 전달: 백엔드가 미리 만들어 둔 LoD 슬롯 애드온의 `Data.lua`를 실행 중에 다시 쓰고, 애드온이 `LoadAddOn`으로 읽는다(슬롯은 1회용, 256개).
- 근거와 측정은 [`docs/08`](docs/08-beyond-wow-ai-architecture.md), 결과 요약은 [`docs/html/wow-ipc-research.html`](docs/html/wow-ipc-research.html).

| 경로 | 내용 |
|---|---|
| `dev/WowfAsk/` | 인게임 애드온(Lua), 오프라인 mock 테스트 포함 |
| `dev/WowfAskData/` | 애드온용 로컬 DB(LoD). 저장소에는 TOC, 로더, `Licenses/`만 있고 데이터 파일은 생성한다 |
| `tools/wowf_ask/` | 백엔드 서비스, 격리 `claude -p` 호출기, MCP 서버, 대시보드 서버와 화면 |
| `tools/wowf_db/` | 로컬 DB 생성기(QuestieDB, wago DB2, 위키 체인) |
| `wiki/` | 에이전트가 읽는 LLM 위키(Markdown) |
| `tools/scan_addons.py` | 설치된 애드온 스캐너(읽기 전용) |
| `docs/` | 설계, 계약, 조사 문서. 시작은 [`docs/index.md`](docs/index.md) |

응답 전달용 슬롯 애드온 256개(`dev/WowfAskSlots/`)는 실행 중 내용이 바뀌므로 저장소에 넣지 않고 아래 설치 단계에서 만든다.

## 요구 사항

- Windows, WoW Forever 클라이언트(기본 경로 `C:\World of Warcraft\_forever_`, 다르면 인자로 지정)
- Python 3.10 이상(3.13에서 확인). 지금은 외부 패키지 없이 동작하며, 기능에 필요한 라이브러리는 추가해 쓴다(`docs/33`)
- [Claude Code](https://claude.com/claude-code) CLI(`claude`) 로그인 상태. 답변 생성에 쓴다
- GitHub CLI(`gh`): 로컬 DB 생성과 게임 API 목록 생성에만 쓴다
- 선택: `lupa`(애드온 mock 테스트), `Pillow`(대시보드 아이콘 변환 가속). `python -m pip install lupa Pillow`

## 설치와 실행

게임을 끈 상태에서 한 번 준비한다.

```
python -X utf8 tools\wowf_ask\slots.py init                                  # 응답 슬롯 256개 생성(멱등)
python -X utf8 tools\wowf_db\build.py build                                  # 로컬 DB와 애드온 데이터 생성(QuestieDB, gh 필요)
python -X utf8 tools\wowf_db\build.py build --wago                           # wago.tools DB2 표 추가(주문, 특성, 업적 등)
powershell -ExecutionPolicy Bypass -File tools\wowf_ask\install.ps1 [-GameRoot <경로>]   # AddOns 에 junction 258개 연결
```

`install.ps1`은 파일을 복사하지 않고 junction만 만든다(애드온 1, 데이터 애드온 1, 슬롯 256). 이미 다른 폴더가 있으면 덮어쓰지 않는다. 되돌릴 때는 `tools\wowf_ask\uninstall.ps1`.

서비스와 대시보드를 띄운다.

```
python -X utf8 tools\wowf_ask\service.py --game-root "C:\World of Warcraft\_forever_"
# 대시보드: http://127.0.0.1:8777  (?view=report | console | queries | stats | memory)
python -X utf8 tools\wowf_ask\service.py --no-claude --fake-delay 3          # claude 없이 가짜 응답으로 확인
```

게임 안 설정 창의 `설치` 탭(`/wask 설정 설치`)에도 같은 안내(uv 설치 방법, 서비스 연결 상태와 설치·DB 경로)가 있다. uv로 한 번에 설치하는 방식(`uv tool install`, `wask`)과 바탕화면 바로가기는 아직 준비 중이라 위 절차가 현재 방법이다. 새 TOC 파일이 있는 업데이트는 클라이언트를 완전히 다시 시작해야 로드된다(`/reload`로는 새 파일이 로드되지 않는다).

게임은 Battle.net에서 실행하고, 월드에서 `/wask`로 창을 연다. 옵션 전체는 [`tools/wowf_ask/README.md`](tools/wowf_ask/README.md), 애드온 동작은 [`dev/WowfAsk/README.md`](dev/WowfAsk/README.md)에 있다.

## 테스트

```
python -X utf8 -m unittest discover -s tools/wowf_ask -p "test_*.py"
python -X utf8 -m unittest discover -s tools/wowf_db -p "test_*.py"
python -X utf8 dev/WowfAsk/tests/run_tests.py          # lupa 필요
```

게임 클라이언트, `claude`, 네트워크 없이 돈다. 로컬 DB(`data/db/local.sqlite`)나 슬롯 폴더, `lupa`가 없으면 그것을 쓰는 테스트는 건너뛴다.

## 개인정보와 외부 전송

- 캐릭터명, 서버명, 길드명, 골드, 가방, 채팅은 수집하지 않는다.
- 외부(Anthropic API, 웹 검색, azeroth.wiki 조회)로 나가는 정보 목록은 [`docs/11`](docs/11-mvp-contract.md) 9.5절에 있다. azeroth.wiki로는 게임 엔티티 이름만 보낸다.
- 대화 스레드 메모리는 이 PC의 `data/ask/threads/`에만 저장되고(마지막 갱신 후 30일 지나면 삭제) 원격 저장소나 외부 서비스로 올리지 않는다. 같은 스레드의 최근 4턴(질문과 답 요약)은 답변 생성을 위해 Anthropic API로 전달된다. 대화 스레드는 최근 사용한 15개만 유지된다. 대화 목록 맨 아래 `모든 대화 삭제` 버튼으로 모든 대화를 한 번에 지울 수 있다(`대화 구분 전송`이 켜져 있으면 서비스의 스레드 파일도 함께 삭제).
- 계정 번호, SavedVariables 값, 실행 데이터(`data/`)는 저장소에 두지 않는다.

## 알려진 한계

- 실험 프로젝트다. 답이 틀릴 수 있고, 신뢰도 표시와 근거 검증은 정답률을 보장하지 않는다.
- Windows와 WoW Forever 한국어 클라이언트(빌드 1.60.1.x)에서만 확인했다. 클라이언트 업데이트로 로그 버퍼나 슬롯 로드 동작이 바뀌면 통신이 깨질 수 있다.
- 슬롯은 UI 세션당 1회용이라 많이 쓰면 `/reload`가 필요하다. 슬롯 폴더 추가는 클라이언트 재시작을 요구한다.
- 질의마다 약 55KB를 클라이언트 로그에 쓴다.
- 답변 생성은 Claude Code 사용량(비용)을 쓴다. 일일 상한은 `--daily-usd`로 정한다.
- 로컬 DB는 Era 기준선 데이터라 포에버 신규 콘텐츠는 빠질 수 있다. 위키 페이지로 보완한다.

## 면책

- 이 프로젝트는 Blizzard Entertainment와 관련이 없고 승인받지 않은 비공식 도구다. World of Warcraft와 관련 이름은 Blizzard Entertainment, Inc.의 상표다.
- 게임 클라이언트 폴더는 읽기만 한다(로그 읽기, 설치 시 junction 생성 제외). 메모리 읽기, 입력 합성, 코드 주입을 하지 않고 문서화된 애드온 API만 쓴다.
- 그래도 외부 프로그램과 연동하는 애드온은 약관상 회색 지대일 수 있다(`docs/07` 0절). 사용 책임은 사용자에게 있다.

## 라이선스

코드: [GNU General Public License v3.0](LICENSE). Copyright (C) 2026 whyjp.

이 프로그램은 자유 소프트웨어이며 GPL-3.0 조건에 따라 재배포하거나 수정할 수 있다. 어떤 보증도 하지 않는다. 자세한 조건은 [`LICENSE`](LICENSE)에 있다.

제3자 데이터와 참고 프로젝트(QuestieDB, wago.tools DB2, Blizzard UI 문서 등)는 [`NOTICE.md`](NOTICE.md)에 정리했다. 생성 데이터(로컬 DB, 애드온 데이터 파일)는 저장소에 넣지 않으며, QuestieDB 데이터의 라이선스 단서와 Blizzard 게임 데이터 고지는 [`docs/14-local-db.md`](docs/14-local-db.md)와 `dev/WowfAskData/Licenses/`에 있다. LLM 위키(`wiki/`)는 공략 글의 사실만 자기 표현으로 요약하고 페이지마다 출처를 적는다([`wiki/README.md`](wiki/README.md)).

## 기여

[`CONTRIBUTING.md`](CONTRIBUTING.md)를 본다. 보안 문제나 개인정보 노출은 공개 이슈 대신 [`SECURITY.md`](SECURITY.md)의 경로로 알린다.

## English (Wow Ask)

Wow Ask (Wask) lets a *World of Warcraft: Forever* player ask questions in natural language without leaving the game. The addon collects the question and a snapshot of the character, writes it to the client log via `C_Log.LogMessage`, and a local Python service tails that log, runs an isolated `claude -p` agent with local tools (a SQLite database generated from QuestieDB and wago.tools DB2 exports, a Markdown wiki, an allow-listed in-game API query channel, web search), and writes the answer into pre-created load-on-demand "slot" addons that the game loads at runtime. A local dashboard shows the long-form answer, history, costs and logs.

The inbound slot-pool design is inherited from [wow-ai](https://github.com/chelinho139/wow-ai) (MIT, by chelinho139); the outbound channel replaces screen capture with log tailing. No code was copied. Requirements: Windows, Python 3.10+, the Claude Code CLI, and `gh` for building the local database. Setup and tests are listed above (commands are the same). License: GPL-3.0. Not affiliated with or endorsed by Blizzard Entertainment.
