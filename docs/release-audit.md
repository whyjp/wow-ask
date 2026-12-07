# 공개 전 점검 보고서 (release audit)

점검일: 2026-12-03. 대상: GitHub 비공개 저장소 `wow-ask`로 처음 올릴 작업 트리 전체(아직 커밋 없음, 로컬 브랜치 `master`).
점검 범위: `.gitignore`로 제외되지 않는 모든 파일(= `git ls-files --others --exclude-standard`). 보강한 `.gitignore` 기준 **180개**(이 문서 포함, 작성 시점. 다른 작업자가 파일을 더하고 있어 바뀔 수 있음).
이 문서는 저장소에 남겨도 되는 내용만 담는다. 개인정보와 비밀 값은 위치만 적고 값은 적지 않는다.

태그: `[관찰]` 직접 확인, `[미검증]` 확인하지 못함, `[결정]` 이번 점검에서 정한 것(되돌릴 수 있음).

## 0. 요약

| 영역 | 판정 | 남은 일 |
|---|---|---|
| 비밀 값(API 키, 토큰, 비밀번호) | 발견 없음 `[관찰]` | - |
| 개인 이메일 | 없음. 공개 사이트 운영 주소 1건(`docs/results/data-source-wowdb.md`, 약관 인용)만 있음 | - |
| 계정 번호, 캐릭터명 | 후보 커밋 파일에서 발견 없음 `[관찰]` | 이미지는 사용자 확인(4절) |
| 서버명, 길드명 | 로컬 설정에서 비교 값을 찾지 못해 부분 확인만 함 `[미검증]` | 사용자 확인 |
| 사용자 홈 경로, 스크래치패드 경로 | 문서 3곳에서 발견해 치환함 | - |
| 이 PC 식별자(CurseForge 인스턴스 GUID) | `docs/02` 1곳 치환. 스캐너 산출물 2개는 제외 대상으로 돌림 | - |
| 생성 데이터 | `data/`, 슬롯 풀, 스캐너 산출물이 커밋 후보였음 → `.gitignore` 보강 | - |
| 제3자 저작물 | 코드·데이터 복사 없음. 라이선스 사본과 고지만 있음 | 위키 원문 대조는 사용자 확인 |
| 저장소 위생 | 1MB 넘는 파일 없음, 바이너리는 PNG 16개, 한글 파일명 없음, 비 UTF-8 없음 | 줄 끝 혼재(20개 CRLF) → `.gitattributes` 제안 |
| 새 환경 테스트 | 백엔드·DB 테스트 통과. 애드온 테스트 1건이 `data/` 없이 실패 | 테스트 최소 수정 제안(5.3) |

## 1. 비밀·개인정보

### 1.1 확인한 패턴과 결과 `[관찰]`

| 검사 | 방법 | 결과 |
|---|---|---|
| 키·토큰 | `sk-…`, `ghp_…`, `github_pat_`, `AKIA…`, `Bearer …`, `xoxb-`, PEM 헤더 정규식 | 0건 |
| `password`/`secret`/`token=`/`api_key` | 대소문자 무시 검색 | 값 없음. 모두 WoW "시크릿 값"(`issecretvalue`) 처리 코드와 테스트, 웹 검색 설계 문서의 환경 변수 이름 설명 |
| 이메일 | 일반 이메일 정규식 | 1건: `docs/results/data-source-wowdb.md` 141행, 사이트 약관의 공개 연락 주소. 개인 이메일 없음 |
| 계정 번호와 계정 폴더명 | 이 PC `WTF\Account` 하위 폴더명을 읽어 값을 출력하지 않고 전체 후보 파일과 비교 | 0건 |
| 캐릭터명 | 같은 방식으로 캐릭터 폴더명과 그 일부를 비교 | 0건. 짧은 조각이 일반 한국어 단어 안에서 우연히 겹친 경우 3건만 있음(문제 없음) |
| 서버명, 길드명 | `Config.wtf`, 계정 캐시, SavedVariables에서 `realmName`/길드 키를 찾아 비교 | 비교할 값을 찾지 못함(`realmName` 미저장). 문서에는 "서버명 수집 안 함" 같은 일반 문장만 있음 `[미검증]` |
| GUID(`Player-`) | 정규식 | 테스트 파일 안의 가짜 값과 GUID 접두 목록을 설명하는 규칙 문서. 실제 값 없음 |
| SavedVariables 값 | 문서 검토 | `docs/04`는 레이아웃과 키 이름만 적음 |
| 사용자 홈 경로 | `Users\<이름>`, `AppData\Local\Temp`, 스크래치패드 폴더 이름 | 3건 발견 → 치환(2절). 남은 `%APPDATA%`, `%LOCALAPPDATA%` 표기는 환경 변수라 문제 없음 |
| 이 PC 식별자 | UUID 정규식 | `docs/02` 4행의 CurseForge 인스턴스 GUID → 치환. 나머지 UUID는 Blizzard EULA 공개 URL의 일부 |

### 1.2 커밋 후보였던 개인 환경 정보

| 파일 | 내용 | 조치 |
|---|---|---|
| `data/addons.json` | 이 PC의 게임 경로, CurseForge 인스턴스 GUID, 설치 시각, 애드온 목록 | `.gitignore`에 `data/` 전체 추가 |
| `docs/generated/inventory.md` | 같은 정보와 캐릭터 단위 애드온 활성 상태 | `.gitignore`에 `docs/generated/` 추가(재생성 가능) |
| `dev/WowAskSlots/*/Data.lua` (256개 슬롯, 512파일) | 실행 중 백엔드가 쓴 응답 레코드(질의 id, 시각, 오류 코드). 질문·답 본문이 들어갈 수 있음 | `.gitignore`에 `dev/WowAskSlots/` 추가 `[결정]`(3.2) |

### 1.3 코드의 기본 경로 (수정하지 않음, 제안)

| 위치 | 기본값 | 바꾸는 방법 | 제안 |
|---|---|---|---|
| `tools/wowf_ask/wask/service.py` `DEFAULT_GAME_ROOT` | `C:\World of Warcraft\_forever_` | `--game-root` | 그대로 둬도 됨. 선택: 환경 변수(`WOWF_GAME_ROOT`)도 읽기 |
| `tools/wowf_ask/install.ps1`, `uninstall.ps1` | 같은 경로 | `-GameRoot` | 그대로 |
| `tools/scan_addons.py` | 같은 경로 | 환경 변수 `WOWF_GAME_ROOT` | 그대로 |
| `tools/wowf_db/build.py` `DEFAULT_BUILD_INFO` | `C:\World of Warcraft\.build.info` | 인자 없음. 파일이 없으면 빌드 번호만 빈 값 | 선택: 같은 환경 변수에서 유도 |
| `tools/wowf_ask/wask/claude_runner.py` | `%LOCALAPPDATA%\wowf_ask\sandbox` | 환경 변수 | 문제 없음 |

기본값이 Windows 표준 설치 경로이고 모두 덮어쓸 수 있으므로 공개를 막는 문제는 아니다.

## 2. 이번에 고친 것

| 파일 | 변경 |
|---|---|
| `.gitignore` | 보강: `data/` 전체, `*.sqlite*`, `dev/WowAskSlots/`, `docs/generated/`, `wiki/_user/`, `*.py[cod]`, `tmp_*`, `*.tmp`, `*.log`, `.playwright-mcp/`, `.pytest_cache/`, `.venv/`, `venv/`, `.env`, 편집기·OS 부산물, `.claude/settings.local.json` |
| `docs/09-poc-contract.md` 13행, `docs/11-mvp-contract.md` 12행, `docs/12-dashboard-contract.md` 12행 | 스크래치패드 venv 절대 경로(사용자 홈 포함) → `<VENV>\Scripts\python.exe`. 줄 끝은 원래대로 유지 |
| `docs/02-curseforge.md` 4행 | CurseForge 인스턴스 GUID → `<INSTANCE_GUID>` |
| 새 파일 | `LICENSE`(GPL-3.0 전문, `gh api licenses/gpl-3.0`), `NOTICE.md`, `README.md`(전면 재작성), `CONTRIBUTING.md`, `SECURITY.md`, `.github/ISSUE_TEMPLATE/bug.md`, `.github/ISSUE_TEMPLATE/feature.md`, `.github/PULL_REQUEST_TEMPLATE.md`, `pyproject.toml`, 이 문서 |

`pyproject.toml`은 메타데이터와 선택 의존성(`dev = lupa>=2.0, Pillow>=9`)만 둔다. 평면 구조라 `[tool.setuptools] packages = []`로 자동 탐색을 껐다. 새 venv에서 `python -m pip install --dry-run ".[dev]"`가 `lupa-2.8 pillow-13.0.0 wow-ask-0.1.0`을 설치 대상으로 계산하는 것을 확인했다 `[관찰]`.

## 3. 저작권·라이선스

### 3.1 제3자 자료 `[관찰]`

- **wow-ai**: `tools/`, `dev/`, `wiki/`에서 wow-ai 식별자(`WoWAI`, `WoWAI_S`, `Fletcher`, `0xC7`)를 찾지 못했다. `POLL_SCHEDULE`은 우리 `BASE_POLL_SCHEDULE`, `RPC_POLL_SCHEDULE`(`service.py`, `rpc_bridge.py`)에 이름만 부분 일치하고 값이 다르다. `docs/07` 2절은 프로토콜 분석, `docs/08` 9절은 우리 측정 결과다. 관계는 "영감과 설계 참고"이고 코드는 복사하지 않았다. 저장소의 마지막 push는 2026-11-04이며 보관(archived) 상태는 아니다(GitHub API, 2026-12-03).
- **wow-forever-codex**: GitHub API 기준 라이선스 파일이 없다. 문서만 읽었고 코드나 자료는 없다.
- **갓존슨**: `docs/03`은 설치된 애드온의 구조, TOC 메타데이터, 라이선스 표기를 요약한다. 긴 코드 블록(15줄 이상)이나 데이터 사본은 없다. 문서 이미지 16개 중 갓존슨 UI 캡처라고 설명된 것은 없다(캡션 기준). 인게임 캡처에 갓존슨 UI 요소가 함께 찍혔는지는 4절 확인 항목에 포함했다.
- **QuestieDB / wago DB2**: 원본 `local.sqlite` 와 생성기 출력(`data/db/`)은 제외 대상이다. 압축 데이터 팩 `datapack/`(15항)과 데이터 고지·라이선스 사본(저장소 루트 `licenses/`)은 커밋한다. 테스트 표본은 원본 형식을 흉내 낸 몇 줄이다.
- **Blizzard API 문서**: `tools/wowf_ask/testdata/api_sample*.lua` 3개(합계 294줄)는 첫 줄에 "손으로 흉내냄"이라고 적힌 표본이다. 실행 시 내려받는 원본은 `data/ask/api/`(제외 대상)에 저장된다. 커밋 대상 중 파생물은 `dev/WowAsk/Query/RpcDeny.lua`(거부 API 이름 상수)뿐이며 NOTICE에 적었다.
- **평가 세트**: `tools/wowf_ask/eval_grounding/questions.json`(74문항, 60KB)은 로컬 DB에서 뽑은 이름, ID, 좌표 일부를 정답 조건으로 담는다. 소량 파생이라 NOTICE에 예외로 적었다.
- **Warcraft Wiki**: 문서와 위키 페이지가 사실 출처로 인용한다. 페이지 문장 복사 여부와 사이트 라이선스 조건은 확인하지 않았다 `[미검증]`.
- **azeroth.wiki(wowdb)**: 대량 복제물 없음. `docs/results/data-source-wowdb.md`가 약관 검토와 "질문 단위 조회만" 결정을 기록한다. `tools/wowf_ask/test_wowdb.py`는 `FakeClient`(손으로 쓴 몇 건)만 쓴다(파일 머리말과 코드로 확인).
- **pfQuest, WhatsTraining, wowsims**: `docs/results/data-source-matrix.md`에서 후보로 조사만 했다. `tools/`, `dev/`, `wiki/`에 이름이 나오지 않는다.
- **HTML 문서**: `docs/html/*.html` 2개에 `data:image` 내장 이미지는 없다(이미지는 모두 `docs/img/` 참조).
- **LLM 위키** `wiki/guides/*.md` 3개: 모두 frontmatter `sources`에 접근일이 있고, 개인이 쓴 공개 글은 작성자 닉네임, 글 제목, 주소 없이 중립 항목(`local:third-party-public-guide-*`)으로 적는다. `tools/wowf_db/forbidden_sources.json`(값 없는 해시 목록)과 시험 `test_forbidden` 이 저장소 전체를 확인한다. 본문에서 25자 넘는 따옴표 인용과 `>` 인용 블록은 찾지 못했다. **원문과의 문장 대조는 하지 않았다** `[미검증]`.

### 3.2 슬롯 풀을 저장소에서 뺀 이유 `[결정]`

- 백엔드가 실행 중 `Data.lua`를 다시 쓰므로 커밋해 두면 작업 트리가 항상 더러워지고, 응답 내용이 실수로 커밋될 수 있다.
- `python -X utf8 -m wask.slots init`(`tools/wowf_ask` 폴더에서)은 빈 폴더에서 256개 폴더, TOC, 빈 `Data.lua`를 만든다(멱등). README 설치 절차의 첫 줄에 넣었다.
- 영향: `install.ps1`은 슬롯 폴더가 없으면 경고하고 건너뛴다. 그래서 `wask.slots init`을 먼저 실행해야 한다. `test_service.RepoSlotsTest`는 슬롯 폴더가 없으면 건너뛴다.
- 되돌리려면 `.gitignore`의 `dev/WowAskSlots/` 줄을 지우고 `python -X utf8 -m wask.slots reset`으로 비운 뒤 커밋한다.

## 4. 사용자 확인이 필요한 항목

1. **이미지 16개(`docs/img/`)**: 직접 열어 보지 않았다. 메타데이터 청크(`tEXt`, `iTXt`, `zTXt`, `eXIf`, `tIME`)는 모두 없다 `[관찰]`. 캡션(`docs/html/project-overview.html`) 기준 분류는 아래와 같다. 인게임 캡처 10개는 캐릭터 이름표, 대상 프레임, 채팅창, 서버명, 길드명, 미니맵 지명이 찍혔는지 직접 확인해야 한다.

   | 분류 | 파일 | 크기 |
   |---|---|---|
   | 인게임 캡처(확인 필수) | `addon-answer-links.png`(README 대표 이미지) | 267KB |
   | | `addon-chat-ui-draft.png`(`docs/html/wow-ipc-research.html`에서만 사용) | 213KB |
   | | `ui-early-multiturn.png` | 186KB |
   | | `answer-quest-links.png` | 156KB |
   | | `answer-auberdine-fast.png`, `answer-plain-bedroll.png`, `answer-equipment-plain.png` | 95KB, 94KB, 60KB |
   | | `ui-bug-memory-panel.png`(캡션에 "3분 전 전송 시각" 표시 언급) | 131KB |
   | | `diag-poi-map.png`, `diag-poi-waypoint.png`(진단 출력, 채팅 프레임일 가능성) | 126KB, 183KB |
   | 대시보드(캡션상 모의 데이터) | `dash-progress-live`, `dash-progress-timeout`, `dash-grounding-contradiction`, `dash-memory-view`, `dash-report-refs`, `dash-stats` | 40~125KB |

   대시보드 캡처도 플레이어 메모리 보기(`dash-memory-view`)에 프로필 id 앞부분이 보이는지 한 번 확인하면 좋다.
2. **서버명·길드명**: 로컬에서 비교 값을 찾지 못했다. 알고 있는 서버명과 길드명으로 `git grep -n "<값>"`을 한 번 돌려 확인한다(이 명령은 커밋 뒤 실행).
3. **위키 공략 원문 대조**: `wiki/guides/cozy-bedroll*.md`가 제3자 공개 글(공략 글 1건, 후기 글 2건) 원문 문장을 옮기지 않았는지 원문과 한 번 비교한다. 글의 주소는 저장소에 없으므로 사용자가 직접 찾는다. 공개 전환 전에 확인하면 된다.
4. **`docs/generated/inventory.md` 제외**: 제외하면 `docs/index.md` 28행, `docs/02-curseforge.md` 28행, `docs/html/project-overview.html` 950행, `CLAUDE.md` 15·19행의 링크가 새 clone에서 끊긴다. 제안: `docs/index.md` 표의 그 줄을 "로컬 생성(`tools/scan_addons.py`), 저장소 미포함"으로 바꾼다. 커밋해야 한다면 GUID와 설치 시각을 지운 공개용 판을 따로 만든다.
5. **새 문서 `docs/21-providers.md`와 `docs/results/providers/`**: 점검 중에 다른 작업자가 추가했다. 이 시점 기준 비밀, 홈 경로, 캐릭터명 검사는 통과했다. 커밋 직전에 6절 검증 명령을 다시 돌린다.
6. **`CLAUDE.md` 공개 여부**: 5절 참고. 일반화하기 전까지는 마지막 묶음으로 미루거나 빼는 것을 권한다.
7. **라이선스 변형**: `LICENSE`는 GPL-3.0 전문이다. "3.0만(GPL-3.0-only)"인지 "3.0 이상(GPL-3.0-or-later)"인지는 정하지 않았다. README에는 변형을 적지 않았다. 정하면 README 라이선스 절과 `pyproject.toml`에 SPDX 식별자를 적는다.
8. **wow-ai를 "멈춘 프로젝트"로 부를지**: GitHub API 기준 마지막 push는 2026-11-04, 보관(archived) 아님, 별 197개다(2026-12-03). 공개 문서에서는 "멈춘"이라는 표현을 빼고 날짜만 적었다. 원 저자에게 알리거나 표현을 정하는 것은 사용자 판단이다.
9. **비공개 취약점 신고**: GitHub 문서 기준 이 기능은 공개 저장소에서 소유자가 켜는 것이다. 공개 전환 뒤 Settings → Advanced Security에서 켠다. `SECURITY.md`는 그 전제로 썼다.
10. **기본 브랜치 이름**: 로컬은 `master`다. 원격 기본 브랜치를 `main`으로 둘 생각이면 첫 push 전에 `git branch -m master main`. `SECURITY.md`는 `main` 기준으로 썼다.
11. **Leatrix 추출 데이터(`tools/wowf_db/vendor/leatrix/`) 허락 상태.** Leatrix Maps는 All Rights Reserved이고 저작자 허락은 미확인이다(사용자 결정 2026-12-03: 표기와 함께 최소 추출 포함).
    - **사용자 결정 2026-12-05: 표기 후 포함, 허락 미확보.** 저작자 표기와 함께 공개 데이터 팩(`docs/33` R3의 `local.sqlite`)에도 그대로 넣는다. 허락을 포함 조건으로 두지 않았고, 사용 사실을 알리며 허락과 이의 여부를 묻는 협조 메일을 보낸다(초안은 저장소 밖, 발송은 사용자). 이 결정은 허락을 대신하지 않는다. 그래서 이 항목은 해결된 것이 아니다.
    - 남은 위험: (a) 권리자 이의. All Rights Reserved 자료를 허락 없이 공개 배포하므로 이의가 오면 즉시 빼야 한다. (b) 노출 제한. 저장소와 데이터 팩은 공개라 누구나 받을 수 있고, 표기만으로 사용 범위를 줄이지 못한다. (c) PyPI 영구 게시. 데이터 팩이나 wheel 에 들어간 파일은 PyPI 에서 삭제하거나 숨길(yank) 수 있어도 이미 받은 사본과 미러는 회수할 수 없다 `[추정]`. 같은 파일 이름·버전은 다시 올릴 수 없다 `[미검증: PyPI 문서에서 이 문장을 직접 확인하지 못함]`.
    - 지우는 조건은 저작자나 권리자의 요청이다(2026-12-05 결정. 제거 절차는 그 폴더의 `README.md`, 문안 `docs/results/leatrix-permission-request.md` 는 "설치본을 읽는 방식으로 바꾼다"는 대안을 담고 있고, 그 대안은 2026-12-05 결정과 맞지 않는다).
    확인 명령(검증):
    - `git ls-files tools/wowf_db/vendor/leatrix` (추출 파일과 README/NOTICE가 같이 있는지, 뺄 때는 비어야 한다)
    - `git ls-files licenses/Leatrix-NOTICE.txt` (데이터 고지 사본. 뺄 때는 이 파일도 지워 비어야 한다. 생성기는 오래된 고지 파일을 지우지 않는다)
    - `python -X utf8 -m unittest tools/wowf_db/test_leatrix.py` (`test_leatrix_attribution`: `_attribution` 필수 필드, README, NOTICE 항목 확인. 폴더를 지우면 이 시험은 건너뛴다)
    - `git grep -n "Leatrix" -- . ':!tools/wowf_db/vendor' ':!docs'`로 코드와 고지 외에 Leatrix 값이 퍼지지 않았는지 본다.
12. **공개 전환 전 확인: 델타(Wowhead 유래) 사용.** 로컬 DB 는 QuestieDB `src/corrections/Forever/`의 델타(Base/Traces/Fixes)를 받아 `quests`/`npcs`/`items`/`objects`에 반영한다(`origin` 열, docs/14 16절). 델타 항목에는 Wowhead Forever 주석이 붙어 있고 재배포 권리는 정리되지 않았다(`NOTICE.md` QuestieDB 항목). **저장소에는 델타 데이터가 없다**(코드 `tools/wowf_db/delta.py`, 합성 Lua 시험, 고지만). 공개 전환 전에 확인할 것: (a) `git grep -n "wowhead.com/forever/" -- tools dev`가 비어 있다(원본 주석이 코드, 시험, 애드온에 복사되지 않았다. 조사 문서 `docs/results/`에는 URL 형식 설명이 있다), (b) 도구가 델타 유래 항목에 `status: community`를 붙이는지(`python -X utf8 -m unittest tools/wowf_ask/test_zone_quests.py`), (c) 공개 후 배포 시 Wowhead 유래 데이터의 허용 여부를 사용자가 판단했는지. 문제가 되면 `tools/wowf_db/delta.py`의 계층 목록(`LAYERS`)을 비워 델타 없이 빌드할 수 있다(기본 DB 만 남는다).

13. **데이터 팩의 수집·학습값(사용자 결정 2026-12-05).** 클라이언트 캐시(`creaturecache.wdb`)에서 학습한 값과 게임 안에서 수집한 값(NPC 한국어 이름, 퀘스트 제목)은 로컬 UI 에서 확인한 값의 수기 기록으로 보고 데이터 팩에 포함한다. 데이터 팩을 만들 때 거르는 단계를 두지 않는다(`docs/14` 41.5, `docs/33` R3). 이 값들은 Blizzard 게임 클라이언트 데이터에서 온다. 와스크는 패키징된 DB 에 대한 데이터 권리를 주장하지 않는다. 포함 여부의 권리 판단은 사용자가 내렸고 근거 문서는 없다 `[미검증]`. 이 결정은 11항(Leatrix 허락), 12항(델타), QuestieDB 혼재, wago 권리 점검을 대신하지 않는다.

14. **QuestieDB 혼재와 GPL-3.0 범위(2026-12-05 점검, 해결 아님).** 와스크 코드는 GPL-3.0이고 forever-db 병합 데이터도 GPL-3.0이라 데이터 팩을 GPL-3.0 조건(고지, 사본, 생성기 소스)으로 낸다. 그러나 QuestieDB `LICENSE.md` 는 과거 기여분을 "의심스러우면(when in doubt) all rights reserved"로 보라고 적으므로, GPL-3.0 조건을 지킨다고 그 부분의 권리가 정리되지는 않는다. forever-db 안의 Drop Tables 자료는 CC BY-SA 4.0이고, Creative Commons 는 BY-SA 4.0 에서 GPLv3 로 한 방향 호환을 인정한다(https://creativecommons.org/share-your-work/licensing-considerations/compatible-licenses/ , 2026-12-05 확인). 데이터 팩 전체를 어느 라이선스로 표기할지(예: "각 원천 라이선스를 따름"과 GPL-3.0 의 관계)는 사용자가 정한다.
15. **데이터 팩 고지 동봉(2026-12-05).** `licenses/THIRD_PARTY.txt`(생성기 `tools/wowf_db/build.py` `license_files`)가 QuestieDB, wago, wowsims 외에 forever-db, OpenMap, What's Training, Leatrix, 게임 클라이언트에서 확인한 한국어 이름, 교차 검증 기록을 적고, 고지 사본(`ForeverDB-LICENSE-*.txt`, `OpenMap-MIT.txt`, `WhatsTraining-MIT.txt`, `Leatrix-NOTICE.txt`)을 같은 폴더에 둔다. R3 데이터 팩(`local.sqlite` xz) 생성기가 있다(`build.py pack`, `tools/wowf_db/packer.py`). 팩은 `datapack/local.sqlite.xz` 와 `manifest.json` 으로 커밋하고(사용자 결정 2026-12-06), manifest 가 이 `licenses/` 폴더의 파일 해시를 적으며 `build.py check` 가 어긋남을 실패로 알린다(`docs/14` 44절). 팩에 개인 정보가 없음을 읽기 전용으로 훑어 확인했다(`docs/14` 44.3). wago 데이터 고지 문구는 정했다: `Blizzard-WagoDB2.txt`, `NOTICE.md`, 인게임 라이선스 탭, 랜딩 `license.41` 은 "공개 DB2 CSV 에서 받아 가공해 데이터 팩에 포함해 배포한다, 권리자가 요청하면 해당 내용을 뺀 새 버전을 낸다, 재배포 허락은 확인하지 못했다"고 적는다. 요청 User-Agent 는 데이터 팩을 만드는 wago 요청에서 `wowf-db/1.0 (open-source data build)` 이고, 잠금에 기록된 이미 보낸 요청의 값(`wowf-db/1.0 (personal use)`)과 사용자 PC 에서 아이콘을 받는 `iconstore.py` 의 값(사용자가 자기 PC 에서 보내는 요청)은 그 값 그대로다. **열린 항목: wago.tools 나 Blizzard 가 이 데이터의 재배포를 허락했는지는 확인하지 못했다.** wago 값만 뺀 빌드 옵션은 아직 없고(`build --no-leatrix` 같은 것은 Leatrix 전용) 필요해지면 만든다 `[미검증]`. 문구를 정한 것은 허락을 받았다는 뜻이 아니고, 확인되기 전까지 공개 전 선행 조건으로 남는다. 팩은 git 이력에 남으므로 이의가 오면 새 버전을 내도 이미 올린 사본은 회수할 수 없다.
16. **갓존슨 비교 값과 랜딩 문구의 모순(2026-12-05, 사용자 결정 대기).** 빌드한 PC 에 갓존슨 통합 애드온이 있으면 로컬 DB `value_conflicts` 표에 그 `ItemCatalogData`(wago DB2 변환본) 값 중 우리 값과 다른 것이 비교 값으로 남고(`tools/wowf_db/validate.py` `chk_gj_item_catalog`), 이 표는 데이터 팩(`local.sqlite`)에 들어간다. 랜딩 `license.31`("데이터로 포함하지 않음")과 `license.33`("견주는 데만 씁니다")은 이와 맞지 않는다. 데이터 팩에 이 값을 남길지(남기면 랜딩 문구를 고친다), R3 에서 뺄지는 사용자가 정한다.

## 5. `CLAUDE.md`를 공개할 때의 문제와 일반화 안 (제안, 수정하지 않음)

문제 `[관찰]`:

- 개인 작업 환경 규칙: 모든 셸 명령에 `rtk` 접두(개인 전역 도구), 워크트리는 `D:` 드라이브, C: 용량 부족 같은 이 PC 사정
- 게임 실행 루트가 개인 자동화(Battle.net 창 클릭, computer use 스킬, 작업 메모리 이름 `wow-launch-route`)에 묶여 있음
- 경로 표에 이 PC 기준 절대 경로(`C:\World of Warcraft\_forever_`)가 있음. 공개되어도 위험은 낮지만 "기본값" 표기가 필요
- 슬롯과 스캐너 산출물 제외 같은 이번 변경이 반영되지 않음

일반화 안(그대로 붙여 넣을 수 있는 초안):

```markdown
# wow-ask — 에이전트 작업 지침

이 저장소는 WoW Forever 인게임 질문 도우미 와스크(애드온 + 로컬 `claude -p` 백엔드 + 로컬 DB/위키)다. 한국어 문서가 기본이다.

## 먼저 읽을 것
`README.md` → `docs/index.md` → 필요한 문서. 애드온 ↔ 백엔드 형식은 `docs/11-mvp-contract.md`가 기준이다.

## 경로 (저장소 밖, 기본값)
| 대상 | 기본 경로 | 바꾸는 법 |
|---|---|---|
| 클라이언트 루트 | `C:\World of Warcraft\_forever_` | `wask serve --game-root`, `install.ps1 -GameRoot`, `WOWF_GAME_ROOT` |
| 설정/SavedVariables | `<클라이언트 루트>\WTF` | - |
| CurseForge 앱 데이터 | `%APPDATA%\CurseForge\agent\GameInstances\AddonGameInstance.json` | - |

## 규칙
- 게임/CurseForge 폴더는 읽기 전용. 쓰기는 `install.ps1`의 junction뿐. WoW 실행 중 WTF 수정 금지.
- 다른 애드온 파일을 저장소에 복사하지 않는다.
- 개인정보 커밋 금지: 계정 번호(WTF 하위 폴더명), 캐릭터명, 서버명, 길드명, GUID, 채팅, SavedVariables 값, 사용자 홈 경로.
- 생성 데이터 커밋 금지: `data/`, `dev/WowAskSlots/`, `docs/generated/`.
- 문서의 사실은 `[관찰]` / `[미검증]`으로 구분한다.
- 커밋은 사용자가 요청할 때만.
- 파이썬은 `python -X utf8`로 실행한다(콘솔 코드 페이지 때문에 한글이 깨짐).
- 게임 실행과 인게임 조작은 자동화하지 않는다. 사람이 실행하고, 에이전트는 로그와 대시보드로 결과를 본다.

## 명령
python -X utf8 -m wask.slots init
python -X utf8 tools/scan_addons.py          # 로컬 인벤토리(저장소에 커밋하지 않음)
python -X utf8 -m unittest discover -s tools/wowf_ask -p "test_*.py"
python -X utf8 dev/WowAsk/tests/run_tests.py
```

개인 규칙(`rtk`, D: 워크트리, Battle.net 실행 루트, 테스트 캐릭터)은 공개 저장소 밖의 사용자 전역 설정(`~/.claude/CLAUDE.md`)이나 커밋하지 않는 `CLAUDE.local.md`로 옮기는 것을 권한다.

## 6. 저장소 위생

| 항목 | 결과 `[관찰]` |
|---|---|
| 1MB 넘는 파일 | 없음. 가장 큰 파일은 `docs/img/addon-answer-links.png`(267KB) |
| 바이너리 | PNG 16개(`docs/img/`, 합계 약 2.0MB)뿐 |
| `__pycache__` | 디스크에 3곳 있으나 이미 제외됨 |
| `.playwright-mcp`, `*.bak`, `.omc`, `local/` | 작업 트리에 없음. 제외 규칙 있음 |
| 임시 파일 | 점검 초기에 루트의 `tmp_t.txt`가 후보에 있었으나 점검 중 사라졌다. `tmp_*` 규칙 추가 |
| PoC 잔재 | `dev/WowfProbe`, `tools/wowf_poc`, `data/poc/`는 작업 트리에 없음. 문서의 언급(`docs/09`, `docs/10` 92행, `docs/index.md` 15행, `docs/results/poc-*`, `dev/WowAsk/tests/mock_wow.py` 1행)은 "저장소 밖 보관"을 밝힌 이력 서술이라 그대로 둔다 |
| 죽은 코드 | 명확한 미사용 모듈은 찾지 못함. `tools/wowf_ask/eval_*.py`, `eval_grounding/`, `dashboard/dev_mock.py`는 평가·개발 도구로 문서에서 쓰임 |
| 중복 문서 | README와 `docs/html/project-overview.html`이 구조 설명을 일부 겹쳐 담는다(README는 요약, 개요 HTML이 정본). 제3자 고지 내용은 NOTICE, `docs/14`, `licenses/THIRD_PARTY.txt`에 나뉘어 있고 NOTICE가 나머지를 가리킨다. 지울 중복은 없음 |
| 옛 안내 | `tools/wowf_ask/README.md` 259행이 "커밋 전에 `python -X utf8 -m wask.slots reset`"을 안내한다. 슬롯 풀을 제외했으므로 이 줄은 더 이상 필요 없다(수정 제안). 같은 파일 10행의 "001..064"도 256개로 바뀐 사실과 다르다 |
| `.gitignore` 동작 | `git check-ignore -v`로 `data/ask`, `data/addons.json`, `dev/WowAskSlots`, `docs/generated`, `__pycache__`, `eval_grounding/runs`가 의도한 규칙에 걸리는 것을 확인 |
| 작업 중 변화 | 점검 중 다른 작업자가 `docs/21-providers.md`, `docs/results/providers/`, `tools/wowf_ask/bench/`(작성 시점 `_common.py` 1개, 비밀·경로 검사 통과)를 만들었다 |
| 한글 파일명 | 없음 |
| 인코딩 | 모두 UTF-8. BOM 1개(`docs/results/ontology/competency_questions.csv`, 엑셀 호환용으로 보임) |
| 줄 끝 | `core.autocrlf=false`, `.gitattributes` 없음. CRLF 파일 20개: `docs/11-mvp-contract.md`, `docs/results/memory/comparison.md`, `docs/results/memory/sources.md`, `docs/results/ontology/competency_questions.csv`, `docs/results/poc-20261202-1.md`, `docs/results/poc-20261202-2.md`, `tools/wowf_ask/wask/claude_runner.py`, `tools/wowf_ask/dashboard/style.css`, `tools/wowf_ask/eval_grounding.py`, `tools/wowf_ask/eval_grounding/questions.json`, `tools/wowf_ask/eval_quest_location.py`, `tools/wowf_ask/wask/game_mcp.py`, `tools/wowf_ask/wask/prefetch.py`, `tools/wowf_ask/wask/progress.py`, `tools/wowf_ask/test_memory_prompt.py`, `tools/wowf_ask/test_prefetch.py`, `tools/wowf_ask/test_progress.py`, `tools/wowf_ask/test_quest_location.py`, `tools/wowf_ask/test_watchdog.py`, `tools/wowf_ask/wask/watchdog.py`. 나머지는 LF |

`.gitattributes` 제안(첫 커밋 전에 추가하면 저장소에는 LF로 들어간다):

```
* text=auto eol=lf
*.ps1 text eol=crlf
*.png binary
```

`*.ps1`을 CRLF로 두는 것은 Windows PowerShell 5.1 호환을 위한 선택이다. 추가한 뒤 `git add --renormalize .`로 확인한다.

## 7. 새 환경 테스트

스냅숏: 테스트 뒤 `tools/`, `dev/`, `wiki/`를 작업 트리와 다시 비교해 코드 파일이 같음을 확인했다(차이는 `__pycache__`와 빈 `bench/` 폴더뿐).

방법: 그 시점 커밋 후보 169개(보강한 `.gitignore` 기준, 새 문서 일부는 아직 없던 때)와 `pyproject.toml`, `.gitignore`만 임시 폴더에 복사하고(`data/`, 슬롯, 생성 데이터 없음) 거기서 실행했다. 게임 폴더는 이 PC에 있으나, 테스트 코드에서 게임 경로, `gh`, 네트워크를 부르는 곳은 찾지 못했다(`subprocess`는 테스트 자신의 MCP 서버와 가짜 `claude` 시간 초과 흉내뿐) `[관찰]`.

### 7.1 결과

| 스위트 | 파이썬 | 결과 |
|---|---|---|
| `python -X utf8 -m unittest discover -s tools/wowf_ask -p "test_*.py"` | 표준(lupa 없음, Pillow 있음) | 528개 통과, 14개 건너뜀 |
| 같음 | lupa 2.8 + Pillow | 528개 통과, 8개 건너뜀 |
| `python -X utf8 -m unittest discover -s tools/wowf_db -p "test_*.py"` | lupa 2.8 | 39개 통과, 건너뜀 없음 |
| `python -X utf8 dev/WowAsk/tests/run_tests.py` | 표준(lupa 없음) | 시작 실패: `import lupa.lua51` (lupa 필수) |
| 같음 | lupa 2.8 | **1150/1151**. `rpc_rules` 1건 실패 |
| 같음(비교: 실제 작업 트리, `data/` 있음) | lupa 2.8 | 1151/1151 |

### 7.2 `data/` 없이 건너뛰는 테스트

| 이유 | 개수 | 테스트 |
|---|---|---|
| 로컬 DB(`data/db/local.sqlite`) 없음 | 7 | `test_autolink2.RealDbSkillTest`, `test_chain_ids.RealChainTest`, `test_grounding.RealDb`(3), `test_local.RealDbTest`, `test_prefetch.RunTest.test_from_configs_filters` |
| 슬롯 폴더 없음 | 1 | `test_service.RepoSlotsTest.test_committed_initial_slots` |
| lupa 없음 | 6 | `test_rpc.RpcFlowTest`(5), `test_service.SlotTest.test_lua_roundtrip_lupa` |

로컬 DB 테스트는 `tools/wowf_db/build.py build`(gh와 네트워크 필요)를 한 뒤에만 돈다.

### 7.3 실패 원인과 최소 수정 제안

- 테스트: `dev/WowAsk/tests/run_tests.py`의 `sc_rpc_rules`
- 원인: 기대값을 만들 때 실행 데이터 `data/ask/api/deny_extra.json`을 읽는다. 파일이 없으면 거부 목록을 빈 집합으로 둔다. 그런데 애드온 쪽은 저장소에 커밋된 생성물 `dev/WowAsk/Query/RpcDeny.lua`(그 JSON에서 생성)를 그대로 쓰므로, 목록에 있는 API(예: `CanInspect`)에서 기대값과 실제값이 어긋난다.
- 최소 수정 제안: `deny_extra.json`이 없으면 애드온이 로드한 `WowAsk.RPC_DENY` 상수(=`Query/RpcDeny.lua`)를 거부 목록으로 쓴다. 즉 기준을 커밋된 파일로 바꾼다. `tools/wowf_ask/gen_rpc_deny.py --check`로 두 값의 일치는 따로 검사한다.
- 선택: `test_service.RepoSlotsTest`는 슬롯을 커밋하지 않기로 했으므로 임시 폴더에 `SlotStore.init()`을 돌려 검사하도록 바꾸거나 테스트를 지운다.

### 7.4 의존성

- 런타임: 표준 라이브러리와 `pywebview`(앱 창, Windows 조건, 없으면 폴백. docs/36c 10.1), `pystray`(트레이, Windows 조건, LGPL-3.0, 없으면 트레이 없이 창만. docs/36c 10.2, 36d 3.1). Python 3.11 이상 선언, 3.13에서만 확인 `[미검증: 3.11~3.12]`.
- 외부 프로그램: `claude`(답변 생성), `gh`(`tools/wowf_db/build.py`의 원천 내려받기, `tools/wowf_ask/wask/api_catalog.py`의 API 문서 내려받기). 테스트에는 필요 없다.
- 선택 파이썬 패키지: `lupa>=2.0`(`lupa.lua51` 모듈, 애드온 mock과 슬롯 Lua 왕복 테스트), `Pillow`(아이콘 변환 가속, 없으면 순수 파이썬 경로).

## 8. 커밋 계획 (실행하지 않음)

전제: 4절 1~2번 확인과 `.gitattributes` 결정을 먼저 한다. `.gitattributes`를 추가하면 1번 묶음에 넣는다. 파일 수와 크기는 이 문서 작성 시점의 `git add -n` 결과이며, 다른 작업자가 문서를 더 추가하면 달라진다. 각 중간 커밋이 단독으로 모든 테스트를 통과하지는 않는다(예: 백엔드 테스트 일부가 `tools/wowf_db` 표본을 씀). 마지막 상태 기준으로 검증한다.

| 순서 | 묶음 | `git add` 경로 | 파일 수 | 크기 |
|---|---|---|---:|---:|
| 1 | 저장소 기본 파일 | `.gitignore LICENSE NOTICE.md README.md CONTRIBUTING.md SECURITY.md pyproject.toml .github` | 10 | 67KB |
| 2 | 문서 | `docs` | 53 | 2.9MB(PNG 2.0MB 포함) |
| 3 | 백엔드 | `tools/wowf_ask tools/scan_addons.py ':!tools/wowf_ask/dashboard' ':!tools/wowf_ask/wask/dashboard_server.py' ':!tools/wowf_ask/test_dashboard.py'` | 72 | 1.3MB |
| 4 | 위키와 로컬 DB 생성기 | `wiki tools/wowf_db dev/WowfAskData` | 22 | 270KB |
| 5 | 애드온 | `dev/WowAsk` | 15 | 514KB |
| 6 | 대시보드 | `tools/wowf_ask/dashboard tools/wowf_ask/wask/dashboard_server.py tools/wowf_ask/test_dashboard.py` | 7 | 252KB |
| 7 | 에이전트 지침(조건부) | `CLAUDE.md` (5절 일반화 후) | 1 | 3KB |

합계 180개(이 문서 포함). 백엔드 묶음에는 점검 막바지에 생긴 `tools/wowf_ask/bench/`가 들어 있다. 커밋 직전에 `git add -n`으로 다시 센다. `dev/WowAsk`는 경로 경계로 매칭되므로 `dev/WowfAskData`를 포함하지 않는다.

커밋 메시지 초안:

1. `저장소 기본 파일: GPL-3.0 라이선스, 제3자 고지, README, 기여·보안 안내`
   본문: 공개 저장소용 README(한국어 우선, 영어 요약)와 wow-ai 관계 정리, NOTICE(QuestieDB·wago 단서), CONTRIBUTING, SECURITY, 이슈·PR 템플릿, 최소 pyproject(선택 의존성 lupa, Pillow), 생성 데이터와 슬롯 풀을 제외하는 .gitignore.
2. `문서: 설계·계약·조사 문서와 캡처`
   본문: docs/01~21 위키, 애드온 ↔ 백엔드 계약(docs/11), 대시보드 계약, 로컬 DB, 근거 검증, 웹 검색, 메모리 조사, 결과 자료(results/), 개요 HTML과 캡처 16장, 공개 전 점검 보고서. 절대 경로와 이 PC 식별자는 치환함.
3. `백엔드: 로그 tail 서비스, 격리 claude -p 실행기, MCP 서버`
   본문: C_Log 로그 tail과 슬롯 쓰기, 캐시·비용·워치독, wowlocal·wowwiki·wowgame·상태 MCP, 근거 검증, 메모리와 보존 기간, 설치 스크립트, 애드온 스캐너, 단위 테스트(표준 라이브러리만).
4. `로컬 DB와 LLM 위키: QuestieDB·wago 생성기, 위키 체인`
   본문: 고정 sha 잠금 파일, 리터럴 파서 기반 생성기, wago DB2 변환, 위키 체인 적용, 생성기 출력 로더와 라이선스 사본. 생성 데이터는 포함하지 않음.
5. `애드온: WowAsk 인게임 UI와 오프라인 mock 테스트`
   본문: 질문·상태 수집, C_Log 프레임과 pump, 슬롯 폴링, 링크·아이콘, 대화 스레드, RPC 허용 규칙, lupa 기반 mock 테스트.
6. `대시보드: 로컬 웹 화면과 서버`
   본문: 127.0.0.1 전용 읽기 서버, SSE, 정리·이력·통계·콘솔·메모리 보기, 개발용 모의 서버.
7. `에이전트 지침: 공개용 CLAUDE.md`
   본문: 개인 환경 규칙을 빼고 저장소 규칙만 남김.

각 묶음 전후 확인:

```
git add -n <경로>                    # 넣을 파일 목록 미리 보기
git add <경로> && git status --short  # 남은 파일 확인
```

커밋 뒤 검증 명령:

```
git status --short                                   # 비어 있어야 한다(7번을 미룬 경우 CLAUDE.md 1줄만)
git ls-files | wc -l                                 # 180 (또는 7번을 미루면 179). 작성 뒤 파일이 늘었으면 그만큼 더한다
git ls-files | grep -E '^(data/|docs/generated/|dev/WowAskSlots/)|Data_[a-z0-9]+\.lua$|\.sqlite|__pycache__|\.bak$|\.omc/|^local/|tmp_' ; echo "exit=$? (1이면 제외 대상 없음)"
git ls-files '*.png' | grep -v '^docs/img/'          # 출력 없어야 한다
git ls-files -z | xargs -0 du -k | sort -rn | head -5 # 1MB 넘는 파일 없음 확인
git grep -nIE 'sk-[A-Za-z0-9_-]{16,}|ghp_[A-Za-z0-9]{20,}|github_pat_|AKIA[0-9A-Z]{12}|-----BEGIN' -- ':!docs/release-audit.md' ; echo "exit=$?"
git grep -nIE 'Users[\\/]+[^<\\/]+[\\/]AppData|scratchpad[\\/]' ; echo "exit=$?"
git grep -nIE 'Player-[0-9]+-[0-9A-F]{8}' -- ':!dev/WowAsk/tests' ':!tools/wowf_ask/test_*'   # 테스트 밖 실제 GUID 없음
git check-ignore -v data/ask dev/WowAskSlots docs/generated
```

캐릭터명, 서버명, 길드명, 계정 번호는 값을 저장소에 적을 수 없으므로 위 목록에 없다. 커밋 뒤 터미널에서 직접 `git grep -n "<값>"`으로 확인한다.
