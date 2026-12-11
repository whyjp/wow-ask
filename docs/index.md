# WoW Forever 위키 — 목차

태그: `[관찰]` 이 PC에서 직접 확인 · `[미검증]` 추정/외부 확인 필요.

모듈 경로: 문서에 접두 없이 적힌 서비스 모듈 이름(`claude_runner.py`, `executors/` 등)은 `tools/wowf_ask/wask/` 아래 파일로 읽는다.

명령: 설치 환경은 `wask <하위 명령>`(`serve`, `install`, `doctor`), 개발 체크아웃은 `tools/wowf_ask` 폴더에서 `python -X utf8 -m wask serve`, `python -X utf8 -m wask.<이름>`(`slots`, `report`, `iconstore`)으로 적는다. 개발 전용 수집기(NPC 이름 수집, 한국어 이름 워머)는 이웃 패키지 `wask_dev`(`tools/wowf_ask_dev/`)에 있고 `tools/wowf_ask_dev` 폴더에서 `python -X utf8 -m wask_dev serve` 로 띄운다.

| 페이지 | 내용 |
|---|---|
| [01-client-environment](01-client-environment.md) | 클라이언트 폴더, 빌드/버전, 로케일, Config.wtf, 로그 |
| [02-curseforge](02-curseforge.md) | CurseForge 인스턴스 인식 방식, 프로젝트/파일 매핑, 갱신 절차 |
| [03-godjohnson-suite](03-godjohnson-suite.md) | 설치된 애드온 21개 전체 정리, 로드 구조, 기능 카테고리, 데이터/미디어, 라이선스 |
| [04-wtf-savedvariables](04-wtf-savedvariables.md) | WTF 레이아웃, SavedVariables, 캐릭터별 활성 상태 해석 주의점 |
| [05-dev-conventions](05-dev-conventions.md) | 개발용 애드온 작업 규약 (TOC, Interface 번호, 배포, 테스트), 서비스 코드의 경로 규약(`Paths`) |
| [06-known-issues-and-todos](06-known-issues-and-todos.md) | 확인된 이슈, 모순점, 다음 조사 TODO |
| [07-lua-external-ipc-research](07-lua-external-ipc-research.md) | Lua 애드온 ↔ 외부 프로세스 통신(IPC) 조사: 채널 카탈로그, wow-ai 프로토콜, 도전 과제와 샌드박스 경계 평가, 와스크와 wow-ai 비교 |
| [08-beyond-wow-ai-architecture](08-beyond-wow-ai-architecture.md) | wow-ai를 넘는 준실시간 채널 연구: 후보 채널 표, 정책 평가, PoC 1·2차 측정과 채택한 전송 구조(`C_Log`+pump→`General.log` tail, LoD 슬롯) |
| [11-mvp-contract](11-mvp-contract.md) | 애드온 ↔ 백엔드 계약(절마다 `v<번호>` 계약 번호). 전송 규약(2~4절), 질의 ID(28절), 답 텍스트 서식(31절), NPC 종류 아이콘(33절), 종족 색(34절), 글꼴(35절), 설정 창 탭 6개(36·41·42절), 기본 어투(37절), 페르소나(38절), 라이선스 탭(39절), 하네스·실행기 경계(44절), 답 캐시 서명과 epoch 재료(45절) |
| [12-dashboard-contract](12-dashboard-contract.md) | 대시보드(로컬 웹 콘솔) 계약. 2.2절 질문 상세 맨 위 질문 원문(`queries.jsonl` 에 저장해 재시작 뒤에도 표시), 2.4절 질의 ID와 리포트(질의 ID 하나, 대문자 조회, 코드·번호 색 구분), 4.5절 진영/종족 색(라이트/다크 아이콘 버튼, `테마` 세그먼트 자동·호드·얼라이언스, 호드 변형, 자동 판별 자료 위치) |
| [13-backlog](13-backlog.md) | 백로그: 열린 후속 일(점수 못 올린 문항 4-4·5번 잔여, 순찰 NPC, 연퀘·탈것·경험치 후속), 배포 잔여 단계, 클래식 대 포에버 정합성 비교·보강(지속) |
| [14-local-db](14-local-db.md) | 로컬 DB: QuestieDB·wago 원천, 라이선스 단서, 스키마, 필터, 지명, 체인, 던전 보스·몬스터 기술 조사와 보스 위치·몬스터 목록(32절), 퀘스트 NPC가 자리에 없을 때의 조사와 `local_npc_absent`(33절), 전문기술 숙련 단계 상한(150 이상) 질문과 `local_recipe_range`(34절), 클래식 기반 데이터와 포에버가 다른 곳을 계속 비교해 채우는 정합성 보강(위키의 존재 이유)을 위한 위키 메모 `forever_notes`와 도구 응답 `forever_note`(35절), 연퀘(퀘스트 시리즈) 자동 도출과 `local_quest_series`(36절, 위키 체인 우선), 탈것 비용(타기 교관 훈련비와 아이템 구매가)과 wowf.io 질문별 조회 `wowf_io_lookup`(37절), 압축 데이터 팩 `datapack/`의 생성·manifest·개인 정보 감사·검사(44절) |
| [15-wiki-rag-plan](15-wiki-rag-plan.md) | LLM 위키(핵심 목적은 클래식 기반 데이터와 포에버의 차이를 비교해 채우는 정합성 보강)와 RAG 확장 계획 (설계 메모) |
| [16-grounding](16-grounding.md) | 답변의 문장 단위 근거 검증 설계와 74문항 기준선 |
| [17-ontology-cq](17-ontology-cq.md) | 질의 온톨로지, 역량 질문(CQ), 질문 분석 하네스 검토 |
| [18-web-search](18-web-search.md) | 에이전트 웹 검색 성능 향상 검토와 설계안 |
| [19-memory](19-memory.md) | 와스크 백엔드 메모리 조사와 설계 (스레드/전체 분리) |
| [20-performance](20-performance.md) | LLM 호출 시간을 뺀 성능 점검과 구조 개선(언어·구현·라이브러리·DB·검색 원천 검토, 로드맵, 측정 `results/performance/`) |
| [21-providers](21-providers.md) | 다중 에이전트 백엔드(Codex, Cursor, Grok) 확장 설계: 1단계(실행기 인터페이스 분리)는 [36a](36a-harness-executor.md) 로 구현, 제공자 범위는 [36](36-public-beta-plan.md) 이 우선. MCP 클라이언트 연결 안내(7절), 격리 처방, 약관 점검 항목 |
| [22-subscription-login-and-rust](22-subscription-login-and-rust.md) | 구독 로그인 연동(벤더 CLI 서브프로세스), Claude Agent SDK 판정, 대시보드 제공자·모델 선택, 쓰기 API 보안(릴리스 HTTP에도 적용), OS 추상화 (배포·FE 형태는 [33](33-distribution-and-fe-shell.md)) (부속 [login-research](results/subscription/login-research.md)) |
| [34-rpc-api-dictionary](34-rpc-api-dictionary.md) | RPC API 사전 설계와 현황 감사: 허용·거부 판정 집계(5147개), 오판 표본(`Cancel*`·`Unit*` 쓰기 허용, 카탈로그 밖 908개 통과), 정보원 비교(Blizzard 문서·Ketho·위키), 두 계층 위협 모델(L1 애드온 내부 / L2 서비스 RPC)과 규칙 번호, 식별자 변환·솔트 해시, 사전 버전 핸드셰이크, 기본 허용 + 블랙리스트 운영(잔여 위험과 완화책, 갱신 주기), LLM 검수 파이프라인, PR 단계 |
| [33-distribution-and-fe-shell](33-distribution-and-fe-shell.md) | 배포·FE 형태 결정(2026-12-05): 일반 플레이어 대상, uv tool 배포(Python 서비스 유지), PyPI 공개, FE는 pywebview 창과 트레이(폴백은 `--app` 창), Rust 전환·npm 배포·Tauri는 보류와 재검토 조건, 구현 단계 R1~R8(36의 단계와 대응), 결정 기록 |
| [35-css-package](35-css-package.md) | 와스크 CSS 패키지(`css/`): 대시보드·랜딩 CSS 현황 조사 표, 한 폴더 통합 구조, 서빙·빌드 경로, MIT·OFL·GPL 이중 구조, 비제휴·비영리 고지, 블리자드 자산 점검, 시험 |
| [36-public-beta-plan](36-public-beta-plan.md) | 공개 베타 설계와 구현 계획(일부 확정 29/31, 열린 항목 2개와 열린 질문은 7.3): 사용자 결정 1~13, 컨펌 항목 31개(C1~C32, C7 번호 없음) 중 2026-12-06 에 29개 확정·열린 2개(C14, C32 의 (iii)), 사용자 결정이 필요한 사항 모음(7.3, 열린 항목·확정 항목의 열린 세부·항목에 귀속되지 않은 질문), 단계 P0~P7 과 게이트(패키지는 단일 `wow-ask`, 단계적 패키지화, P1~P4c 병합 완료, 남은 것 P4d·P5~P7), 위험 대장, 개정 대상 문서 목록, 새 세션 인계. 부록 [36a](36a-harness-executor.md) 하네스·실행기 분리, [36b](36b-login.md) 로그인·자격 증명(기본 CLI 경로와 실험 OAuth 경로), [36c](36c-packaging.md) 패키징·설치·갱신·앱 창과 트레이(5절은 구현된 경로 계층 `Paths` 의 위치 표와 P2 수용 기준 증거), [36d](36d-licenses-notices.md) 라이선스·약관 이행·고지 문구. docs/21, 22, 33 과 어긋나는 곳은 이 문서가 우선 |
| [36e-default-login-impl](36e-default-login-impl.md) | 기본 경로 로그인·모델 선택 구현 설계(2026-12-08 지시): 목록에 보이는 선택지(`claude.cli`, `gemini.agy`, `codex.cli`, `openai.siwc`; `claude.oauth` 는 `listed=False`), 상태·Gate·오류 분류, 설정 `selection`, 질의별 경로 스냅샷과 답 캐시 서명, Claude OAuth(PKCE·DPAPI vault·갱신·표준 라이브러리 전송·`ToolLoop`), 첫 실행 가드와 모델 선택 뷰·트레이 `모델 선택…`, API 표, 작업 묶음 B1~B8 과 병합 규칙, 시험 계획, 아침 라이브 시험 체크리스트, 조정 목록(A-·K- 항목). playground 는 36f |
| [36f-playground](36f-playground.md) | 서비스 FE 의 독립 debug playground 채팅과 단독 하네스 시험 설계(애드온·게임 데이터 없이): 질의 흐름과 데이터 부재 동작 조사, 애드온 프레임을 거치지 않는 입구와 슬롯 쓰기 차단, 가정 캐릭터 컨텍스트, 답 캐시 토글, 트레이스·원시 이벤트(마스킹), 화면 구성과 등록부, API 표, 답 캐시 앵커 불변 논증, 시험 계획, 작업 묶음 G1~G6, 조정 목록 P-01~P-23, 36e(제공자·로그인) 와의 접점 |
| [36g-direct-oauth-agent](36g-direct-oauth-agent.md) | CLI 설치 없는 OAuth 에이전트 방식 조사와 설계 방향(2026-12-08): 참고 구현 4종(opencode·pi·hermes·Aside)의 로그인·호출 사실, 제공자별 직접 호출 계약(OpenAI SIWC 확정 기본·Claude·Google), 약관·위험(2차 출처 표기), 우리 코드 현황, `LoopExecutor`(`openai_responses.py`·ToolLoop 중립화·SIWC 인증) 설계, 라이브러리 비교, 작업 분해 W1~W7, 결정 D1~D7, 미검증 목록. 36e 3절 OAuth 계층과 36a 실행기 경계의 후속 |
| [36h-subscription-usage](36h-subscription-usage.md) | 구독 사용량 표시(2026-12-08 지시): 제공자별 값의 출처(claude 질의 중 `rate_limit_event`, codex `app-server` `account/rateLimits/read`, agy `usage --json`, oauth·SIWC 후보), 통일 창 스키마·binding·stale·리셋 지남 처리, 슬롯 필드 `usage`(계약 11 46절) 전달, 애드온 막대, 대시보드 `GET /api/usage`, 개인정보 판단, 시험 계획, 작업 묶음 U1~U4 |
| [36i-addon-model-select](36i-addon-model-select.md) | 애드온 채팅창 모델 선택(2026-12-09 지시, 구현됨): 현 창 레이아웃·슬롯 운반·사용량 줄·`selection` 조사, 공유 `selection` 하나와 게임 입구(`SEL` 프레임, CP 방식 예약 슬롯, 응답 `status="sel"`), 상태별 동작·호환·진행 중 질의·답 캐시, UI 후보 비교와 사용량 줄 팝업 선택안(목업·문구 koKR/enUS), 변경 파일·시험·단계 S1~S5, 미검증·위험, 결정 D1 |
| [37-curseforge-release](37-curseforge-release.md) | CurseForge 릴리스(정식 애드온 `WowAsk` 만): 프로젝트 사실(Project ID, 실험 프로젝트, 게임 버전 id), 저장소 안 zip 빌드·검사 스크립트를 택한 이유, 워크플로(`v*` 태그와 수동 dry-run, 시크릿 `CF_API_KEY`), 태그·버전 규칙과 절차, 시크릿 등록·토큰 재발급, 롤백과 Aside·사용자의 몫. 영어 등록 문안 [curseforge-listing](curseforge-listing.md). 정식·dev 이름은 [36c](36c-packaging.md) 14절 |
| [39-db-fill-research](39-db-fill-research.md) | 로컬 DB 빈 칸 채우기: 한글 이름·속성 빈 칸 현황, 클라이언트 DB2 캐시 `DBCache.bin` 형식과 채움 양, 개발용 애드온 워머(`/wask warm`), 결정과 구현(10절)·운영 절차 |
| [32-agent-session-and-boot-cost-research](32-agent-session-and-boot-cost-research.md) | 에이전트 세션 유지와 CLI 기동 비용 조사: 질의 시간 분해(기동·모델·도구·종료 대기), 세션 방식 후보 비교(예비 프로세스, 상주 다중 턴, SDK 재검토), 구독 로그인 제공자별 상주 프로토콜, Supervisor 설계안, 파일럿 실험 계획 |
| [23-question-categories-harness](23-question-categories-harness.md) | 질문 범주 분류와 범주별 하네스, 선행 퀘스트(gate), 좌표 비표시 정책, 파이프라인 화면과 로컬 우선 모드, 두 세대 기억 |
| [26-godjohnson-data-inventory](26-godjohnson-data-inventory.md) | 갓존슨·Questie·Leatrix 설치본 데이터 인벤토리(라이선스, 우리 DB 대비 공백·충돌), 공백 우선순위, 취합 교차 검증 설계(후보 ①②③과 교차 검증은 구현, ④는 받아 고정만) |
| [30-data-sources-and-update-guide](30-data-sources-and-update-guide.md) | 로컬 DB 데이터 출처(고정·라이선스·신뢰 순위), 표별 현황·한국어 빈 칸·알려진 공백(던전 몬스터 기술 없음 포함), 새 빌드·새 출처 갱신 절차와 흔한 실패, 표↔도구 응답 연결 |
| [31-godjohnson-integration](31-godjohnson-integration.md) | 와스크의 갓존슨 연동(지도 버튼 길안내 호출 계약, 퀘스트는 훅으로 충분한 이유, 설정·진단), 갓존슨 작성자에게 보내는 협업 요청, 라이선스·표기 |
| [27-forever-db-import](27-forever-db-import.md) | forever-db(ForeverDB, GPL-3.0) 릴리스 가져오기: 형식, 겹침·충돌, 우선순위(덮어쓰지 않음), 드롭 확률·판매처·이동망·포에버 전용 행, 교차 검증 |
| [28-harness-routing](28-harness-routing.md) | 질문 범주별 도구 라우팅 구조, 캐시 접두 원칙(도구는 `local_mcp.TOOLS` 끝에만 더한다), 결정적 시험, 도구 응답 규칙 |
| [29-distance-route-tools](29-distance-route-tools.md) | 거리·이동 경로 도구 설계 메모(`local_distance`, `local_route`): 지도 좌표→야드(UiMapAssignment), 비행·배·포털·순간이동 그래프, 속도 상수, 시험 |
| [brand](brand.md) | 와스크 브랜딩: 이름 표기 규칙, 로고 파일, 색상, 호드 변형(방향 B 팔레트, 로고 규칙), 타이포그래피(Wanted Sans, 인게임 TTF 포함) |
| [release-audit](release-audit.md) | 공개 전 점검 보고서: 비밀·개인정보 점검, 제3자 자료·라이선스 항목, 사용자 확인 항목, 저장소 위생, 의존성 |
| [curseforge-listing](curseforge-listing.md) | CurseForge 프로젝트 등록 문안(영어) |
| [privacy](privacy.md) | 데이터 흐름과 개인정보: 외부로 나가는 통신의 전체 표(Anthropic, 웹 검색, azeroth.wiki, wowf.io, wago.tools, GitHub), 없는 것(개발자 서버, 텔레메트리 등)의 확인 근거, 읽지 않는 정보, 끄는 방법, 알려진 한계, English summary |
| [install-troubleshooting](install-troubleshooting.md) | 설치 상세와 문제 해결: 요구 사항, 설치 순서(CurseForge 애드온 다음 `wask install`), `wask install`·`uninstall`·`serve` 상세와 종료 코드, 증상별 해결(`wask` 못 찾음, 게임 실행 중, AddOns 겹침, 스마트 앱 컨트롤), 확인하지 못한 것 |
| [랜딩 페이지](../site/index.html) | `site/`: GitHub Pages 로 배포하는 소개와 설치 안내 정적 페이지(한국어, English). 배포 전 검사는 `python -X utf8 tools/publish_pages.py`, 배포는 main 병합 때 GitHub Actions, 절차는 [CONTRIBUTING](../CONTRIBUTING.md)의 "랜딩 페이지 배포" |
| `generated/inventory.md` | 자동 생성 인벤토리 (폴더/TOC/CF/기능/슬래시/Media/WTF). 로컬에서 `python -X utf8 tools/scan_addons.py` 로 생성, 저장소에는 없음 |

## 결과 자료 (`results/`)
| 파일 | 내용 |
|---|---|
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
