# WoW Forever 위키 — 목차

스냅샷: 2026-11-21 (갱신: `tools/scan_addons.py`). 태그: `[관찰]` 이 PC에서 직접 확인 · `[미검증]` 추정/외부 확인 필요.

모듈 경로: 문서에 접두 없이 적힌 서비스 모듈 이름(`claude_runner.py`, `executors/` 등)은 `tools/wowf_ask/wask/` 아래 파일로 읽는다명령: 설치 환경은 `wask <하위 명령>`(`serve`, `install`, `doctor`), 개발 체크아웃은 `tools/wowf_ask` 폴더에서 `python -X utf8 -m wask serve`, `python -X utf8 -m wask.<이름>`(`slots`, `report`, `iconstore`, `npc_names`)으로 적는다.

| 페이지 | 내용 |
|---|---|
| [01-client-environment](01-client-environment.md) | 클라이언트 폴더, 빌드/버전, 로케일, Config.wtf, 로그 |
| [02-curseforge](02-curseforge.md) | CurseForge 인스턴스 인식 방식, 프로젝트/파일 매핑, 갱신 절차 |
| [03-godjohnson-suite](03-godjohnson-suite.md) | 설치된 애드온 21개 전체 정리, 로드 구조, 기능 카테고리, 데이터/미디어, 라이선스 |
| [04-wtf-savedvariables](04-wtf-savedvariables.md) | WTF 레이아웃, SavedVariables, 캐릭터별 활성 상태 해석 주의점 |
| [05-dev-conventions](05-dev-conventions.md) | 개발용 애드온 작업 규약 (TOC, Interface 번호, 배포, 테스트), 서비스 코드의 경로 규약(`Paths`) |
| [06-known-issues-and-todos](06-known-issues-and-todos.md) | 확인된 이슈, 모순점, 다음 조사 TODO |
| [07-lua-external-ipc-research](07-lua-external-ipc-research.md) | Lua 애드온 ↔ 외부 프로세스 통신(IPC) 조사: 채널 카탈로그, wow-ai 프로토콜, 권고 아키텍처, 실험 계획 |
| [08-beyond-wow-ai-architecture](08-beyond-wow-ai-architecture.md) | wow-ai를 넘는 준실시간 채널 연구: C_Log→General.log tail, 글꼴 이름 풀, 실험 X0~X4 |
| [09-poc-contract](09-poc-contract.md) | PoC 계약: WowfProbe ↔ wowf_poc (코드는 저장소 밖 보관, 결과는 `results/poc-*`) |
| [10-mvp-design](10-mvp-design.md) | MVP 설계: 인게임 질의 → `claude -p` → 표시, 전송 경로 확정 |
| [11-mvp-contract](11-mvp-contract.md) | 애드온 ↔ 백엔드 계약 (v1.0 ~ v13.20, 계약 변경 이력 = 기능 이력). 11.2 창 기본값과 창 크기 단계(제목 줄 `크기` 버튼 소/중/대 순환, `/wask 크기`), 24절 대화 스레드(최근 사용한 15개 유지, LRU; 24.6 대화 목록 맨 아래 `모든 대화 삭제` 버튼과 범위), 28절 질의 ID(`<스레드 코드>-<일련번호>`, 예 `K7R4XQ-001`: 애드온·서비스·기록·비용·로그가 쓰는 ID 하나, 대화 식별자 = 스레드 코드, 알파벳, 6자→7자 발번, 저장 형식 버전, 같은 ID 가 다시 올 때 덮어쓰기), 29절 들여쓰기·걸이식 줄바꿈, 31절 답 텍스트 서식 규칙(대시보드 대 인게임 렌더 비교표, 목록·머리말·금액 서식), 33절 NPC 종류 아이콘과 툴팁, 34절 인게임 창 종족 색(v13.7: 색 표 `Core/Theme.lua`, 종족별 팔레트와 대비비, 웹 재사용 JSON `tools/wowf_ask/themes/race-palettes.json`), 35절 인게임 글꼴(v13.8: 기본 전체 공통 글꼴, 선택 시 Wanted Sans TTF `dev/WowAsk/Fonts`, 설정 `글꼴`, 게임 글꼴 대체, 인게임 확인 항목), 36절 설정 창 탭(기본·페르소나·연동·기억, 39절에서 라이선스 추가)과 종족 색 진영 제한(v13.9: 진영별 선택 목록, 진영 공통, 저장값 무시 규칙, 글꼴 구역을 포함한 기본 탭, 다른 기능이 끼우는 연결 지점, 36.5절(v13.13) 표기 정리: 구역 제목 `테마 / 종족 색`·`글꼴`, 끄기 버튼 없음과 저장값 `off` 읽기 호환, 슬래시 `공통`, 제목 줄 기억 버튼 없음), 37절 기본 어투를 시스템 프롬프트 맨 끝에 명시(v13.10, 하네스가 해라체라 어체가 끌려가는 문제와 캐시 접두 불변 근거), 38절 페르소나(호칭·말투) 계약(설정 > 페르소나 탭과 샘플 버튼 38.9): 백엔드 저장소 단일 원천, 규칙 기반 검수, `PERSONA` 프레임, 대시보드 `/api/persona`, 슬롯 필드 `pn`/`ps`/`pe`/`pm`/`pr`, 애드온 함수, 인게임 `[미검증]` 목록(v13.11), 39절 설정 > 라이선스 탭(v13.14: 12개 항목, 데이터 원천·애드온·Wanted Sans 라이선스 표기, 단일 원천 `tools/addon_licenses.json` 과 NOTICE.md 줄 단위 검증, 읽기 전용 출처 칸, 인게임 `[미검증]` 목록), 41절 설정 > 정보, 설치 탭(v13.16: 탭 7개와 폭, 정보 값 `Core/Info.lua`, uv 설치 안내와 준비 중 구분, 서비스 연결 판정, 슬롯 필드 `ipath`/`dbpath` 와 개인정보 취급), 42절 설치 탭 폐지(v13.17: 탭 6개, 기본 탭의 서비스 연결 상태와 `설치 방법` 버튼, 경로는 애드온이 읽지 않음, 설치 단계 원천 `tools/site/install_steps.json`), 44절 하네스와 실행기 경계(v13.19: 하네스·실행기 책임, 의존 방향, 파사드·인자·프롬프트 해시 고정 시험, 평가 도구가 읽는 필드), 45절 답 캐시 서명과 epoch 재료(v13.20: 서명 `경로|모델|cache_sig`, 빈 모델 `-`, 재료 목록 `service.EPOCH_FILES` 와 제외 목록, 누락 시험, 기존 답 캐시가 한 번 비워지는 릴리스 메모) |
| [12-dashboard-contract](12-dashboard-contract.md) | 대시보드(로컬 웹 콘솔) 계약. 2.2절 질문 상세 맨 위 질문 원문(`queries.jsonl` 에 저장해 재시작 뒤에도 표시), 2.4절 질의 ID와 리포트(질의 ID 하나, 대문자 조회, 코드·번호 색 구분), 4.5절 진영/종족 색(라이트/다크 아이콘 버튼, `테마` 세그먼트 자동·호드·얼라이언스, 호드 변형, 자동 판별 자료 위치) |
| [13-backlog](13-backlog.md) | 백로그: 응답 시간, 기능 후보, 클래식 대 포에버 정합성 비교·보강(지속) |
| [14-local-db](14-local-db.md) | 로컬 DB: QuestieDB·wago 원천, 라이선스 단서, 스키마, 필터, 지명, 체인, 던전 보스·몬스터 기술 조사와 보스 위치·몬스터 목록(32절), 퀘스트 NPC가 자리에 없을 때의 조사와 `local_npc_absent`(33절), 전문기술 숙련 단계 상한(150 이상) 질문과 `local_recipe_range`(34절), 클래식 기반 데이터와 포에버가 다른 곳을 계속 비교해 채우는 정합성 보강(위키의 존재 이유)을 위한 위키 메모 `forever_notes`와 도구 응답 `forever_note`(35절), 연퀘(퀘스트 시리즈) 자동 도출과 `local_quest_series`(36절, 위키 체인 우선), 탈것 비용(타기 교관 훈련비와 아이템 구매가)과 wowf.io 질문별 조회 `wowf_io_lookup`(37절), 압축 데이터 팩 `datapack/`의 생성·manifest·개인 정보 감사·검사(44절) |
| [15-wiki-rag-plan](15-wiki-rag-plan.md) | LLM 위키(핵심 목적은 클래식 기반 데이터와 포에버의 차이를 비교해 채우는 정합성 보강)와 RAG 확장 계획 (설계 메모) |
| [16-grounding](16-grounding.md) | 답변의 문장 단위 근거 검증 설계와 74문항 기준선 |
| [17-ontology-cq](17-ontology-cq.md) | 질의 온톨로지, 역량 질문(CQ), 질문 분석 하네스 검토 |
| [18-web-search](18-web-search.md) | 에이전트 웹 검색 성능 향상 검토와 설계안 |
| [19-memory](19-memory.md) | 와스크 백엔드 메모리 조사와 설계 (스레드/전체 분리) |
| [20-performance](20-performance.md) | LLM 호출 시간을 뺀 성능 점검과 구조 개선(언어·구현·라이브러리·DB·검색 원천 검토, 로드맵, 측정 `results/performance/`) |
| [22-subscription-login-and-rust](22-subscription-login-and-rust.md) | 구독 로그인 연동(벤더 CLI 서브프로세스), Claude Agent SDK 판정, 대시보드 제공자·모델 선택, 쓰기 API 보안(릴리스 HTTP에도 적용), OS 추상화. Rust 이행과 Tauri 셸 설계는 보류로 보존 (배포·FE 형태는 [33](33-distribution-and-fe-shell.md)) (부속 [login-research](results/subscription/login-research.md), [rust-research](results/subscription/rust-research.md), [fe-research](results/subscription/fe-research.md)) |
| [34-rpc-api-dictionary](34-rpc-api-dictionary.md) | RPC API 사전 설계와 현황 감사: 허용·거부 판정 집계(5147개), 오판 표본(`Cancel*`·`Unit*` 쓰기 허용, 카탈로그 밖 908개 통과), 정보원 비교(Blizzard 문서·Ketho·위키), 두 계층 위협 모델(L1 애드온 내부 / L2 서비스 RPC)과 규칙 번호, 식별자 변환·솔트 해시, 사전 버전 핸드셰이크, 기본 허용 + 블랙리스트 운영(잔여 위험과 완화책, 갱신 주기), LLM 검수 파이프라인, PR 단계 |
| [33-distribution-and-fe-shell](33-distribution-and-fe-shell.md) | 배포·FE 형태 결정(2026-12-05): 일반 플레이어 대상, uv tool 배포(Python 서비스 유지), PyPI 공개, FE는 pywebview 창과 트레이(폴백은 `--app` 창), Rust 전환·npm 배포·Tauri는 보류와 재검토 조건, 구현 전 할 일(패키징, 데이터 팩, 설치·갱신 명령), 랜딩페이지 문구 수정안 |
| [35-css-package](35-css-package.md) | 와스크 CSS 패키지(`css/`): 대시보드·랜딩 CSS 현황 조사 표, 한 폴더 통합 구조, 서빙·빌드 경로, MIT·OFL·GPL 이중 구조, 비제휴·비영리 고지, 블리자드 자산 점검, 시험 |
| [36-public-beta-plan](36-public-beta-plan.md) | 공개 베타 설계와 구현 계획(일부 확정 29/31, 열린 항목 2개와 열린 질문은 7.3): 사용자 결정 1~13, 컨펌 항목 31개(C1~C32, C7 번호 없음) 중 2026-12-06 에 29개 확정·열린 2개(C14, C32 의 (iii)), 사용자 결정이 필요한 사항 모음(7.3, 열린 항목·확정 항목의 열린 세부·항목에 귀속되지 않은 질문), 단계 P0~P7 과 게이트(패키지는 단일 `wow-ask`, 단계적 패키지화, P1·P1b 병합 완료), 위험 대장, 개정 대상 문서 목록, 새 세션 인계. 부록 [36a](36a-harness-executor.md) 하네스·실행기 분리, [36b](36b-login.md) 로그인·자격 증명(기본 CLI 경로와 실험 OAuth 경로), [36c](36c-packaging.md) 패키징·설치·갱신·앱 창과 트레이(5절은 구현된 경로 계층 `Paths` 의 위치 표와 P2 수용 기준 증거), [36d](36d-licenses-notices.md) 라이선스·약관 이행·고지 문구. docs/21, 22, 33 과 어긋나는 곳은 이 문서가 우선 |
| [37-curseforge-release](37-curseforge-release.md) | CurseForge 릴리스(정식 애드온 `WowAsk` 만): 프로젝트 사실(Project ID, 실험 프로젝트, 게임 버전 id), 저장소 안 zip 빌드·검사 스크립트를 택한 이유, 워크플로(`v*` 태그와 수동 dry-run, 시크릿 `CF_API_KEY`), 태그·버전 규칙과 절차, 시크릿 등록·토큰 재발급, 롤백과 Aside·사용자의 몫. 영어 등록 문안 [curseforge-listing](curseforge-listing.md). 정식·dev 이름은 [36c](36c-packaging.md) 14절 |
| [32-agent-session-and-boot-cost-research](32-agent-session-and-boot-cost-research.md) | 에이전트 세션 유지와 CLI 기동 비용 조사: 질의 시간 분해(기동·모델·도구·종료 대기), 세션 방식 후보 비교(예비 프로세스, 상주 다중 턴, SDK 재검토), 구독 로그인 제공자별 상주 프로토콜, Supervisor 설계안, 파일럿 실험 계획 |
| [23-question-categories-harness](23-question-categories-harness.md) | 질문 범주 분류와 범주별 하네스, 선행 퀘스트(gate), 좌표 비표시 정책, 파이프라인 화면과 로컬 우선 모드, 두 세대 기억 |
| [24-remote-data-gap](24-remote-data-gap.md) | 원격 wowdb 대 로컬 DB 공백 분석, 1차 출처 채움 계획(승인 전), 원격 호출 줄이기 설계 |
| [26-godjohnson-data-inventory](26-godjohnson-data-inventory.md) | 갓존슨·Questie·Leatrix 설치본 데이터 인벤토리(라이선스, 우리 DB 대비 공백·충돌), 공백 우선순위, 취합 교차 검증 설계(승인 전) |
| [30-data-sources-and-update-guide](30-data-sources-and-update-guide.md) | 로컬 DB 데이터 출처(고정·라이선스·신뢰 순위), 표별 현황·한국어 빈 칸·알려진 공백(던전 몬스터 기술 없음 포함), 새 빌드·새 출처 갱신 절차와 흔한 실패, 표↔도구 응답 연결 |
| [31-godjohnson-integration](31-godjohnson-integration.md) | 와스크의 갓존슨 연동(지도 버튼 길안내 호출 계약, 퀘스트는 훅으로 충분한 이유, 설정·진단), 갓존슨 작성자에게 보내는 협업 요청, 라이선스·표기 |
| [27-forever-db-import](27-forever-db-import.md) | forever-db(ForeverDB, GPL-3.0) 릴리스 가져오기: 형식, 겹침·충돌, 우선순위(덮어쓰지 않음), 드롭 확률·판매처·이동망·포에버 전용 행, 교차 검증 |
| [29-distance-route-tools](29-distance-route-tools.md) | 거리·이동 경로 도구 설계 메모(`local_distance`, `local_route`): 지도 좌표→야드(UiMapAssignment), 비행·배·포털·순간이동 그래프, 속도 상수, 시험 |
| [brand](brand.md) | 와스크 브랜딩: 이름 표기 규칙, 로고 파일, 색상, 호드 변형(방향 B 팔레트, 로고 규칙), 타이포그래피(Wanted Sans, 인게임 TTF 포함) |
| [privacy](privacy.md) | 데이터 흐름과 개인정보: 외부로 나가는 통신의 전체 표(Anthropic, 웹 검색, azeroth.wiki, wowf.io, wago.tools, GitHub), 없는 것(개발자 서버, 텔레메트리 등)의 확인 근거, 읽지 않는 정보, 끄는 방법, 알려진 한계, English summary |
| [install-troubleshooting](install-troubleshooting.md) | 설치 상세와 문제 해결: 요구 사항, 설치 순서(CurseForge 애드온 다음 `wask install`), `wask install`·`uninstall`·`serve` 상세와 종료 코드, 증상별 해결(`wask` 못 찾음, 게임 실행 중, AddOns 겹침, 스마트 앱 컨트롤), 확인하지 못한 것 |
| [랜딩 페이지](../site/index.html) | `site/`: GitHub Pages 로 배포하는 소개와 설치 안내 정적 페이지(한국어, English). 배포 전 검사는 `python -X utf8 tools/publish_pages.py`, 배포는 main 병합 때 GitHub Actions, 절차는 [CONTRIBUTING](../CONTRIBUTING.md)의 "랜딩 페이지 배포" |
| [html/project-overview.html](html/project-overview.html) | **와스크 프로젝트 개요**: 구조, 구현 방식, 구현 기능, 예정 기능, 캡처 (브라우저로 열기) |
| [html/wow-ipc-research.html](html/wow-ipc-research.html) | 07·08 요약 시각화 (브라우저로 열기) |
| `generated/inventory.md` | 자동 생성 인벤토리 (폴더/TOC/CF/기능/슬래시/Media/WTF). 로컬에서 `python -X utf8 tools/scan_addons.py` 로 생성, 저장소에는 없음 |

## 결과 자료 (`results/`)
| 파일 | 내용 |
|---|---|
| [poc-20261202-1](results/poc-20261202-1.md), [poc-20261202-2](results/poc-20261202-2.md) | PoC 1·2차 인게임 측정 |
| [data-source-wowdb](results/data-source-wowdb.md) | wowdb(azeroth.wiki) 이용 조건: 대량 수집 금지 판정 |
| [data-source-matrix](results/data-source-matrix.md) | 로컬 DB 확장용 공개 원천과 이용 조건 |
| [mount-cost-audit](results/mount-cost-audit.md) | 탈것 비용 감사(HCAa1p-1): 타기 훈련비 대 탈것 아이템 구매가, 출처 체인, wowf.io 교차 확인, 하네스 보강 |
| [ontology/](results/ontology/data_category_map.md) | 17 부속: 데이터 범주 지도, [CQ 카탈로그](results/ontology/competency_questions.csv), [출처](results/ontology/sources.md) |
| [web-search/](results/web-search/benchmark.md) | 18 부속: 웹 검색 실측, [출처](results/web-search/sources.md) |
| [memory/](results/memory/comparison.md) | 19 부속: 메모리 후보 비교, [출처](results/memory/sources.md) |

## LLM 위키 (`../wiki/`)
에이전트가 MCP `wowwiki`로 읽는 커밋 대상 위키. 규칙 [`wiki/README.md`](../wiki/README.md), 확장 자리 [`wiki/_plan.md`](../wiki/_plan.md), 페이지 [`guides/cozy-bedroll`](../wiki/guides/cozy-bedroll.md) · [`-alliance`](../wiki/guides/cozy-bedroll-alliance.md) · [`-horde`](../wiki/guides/cozy-bedroll-horde.md).

## 한 줄 요약
- 클라이언트는 **WoW Forever(`wowf`, 한국 `koKR`, 빌드 1.60.1.x, Interface `16001`)**.
- 설치된 애드온은 **전부 CurseForge 프로젝트 #1707376 "GodJohnson Integrated Addon" v5.278 한 묶음(폴더 21개)**. 타사 애드온 없음.
- CurseForge 앱이 `.curseclient` GUID로 이 폴더를 "Forever" 게임 인스턴스로 인식한다.
