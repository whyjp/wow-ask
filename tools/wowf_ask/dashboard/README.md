# wowf_ask 대시보드 (화면)

게임 밖에서 질의 흐름을 보고, 게임에 보낸 3줄과 별개로 **확장 최종 정리**를 읽는 로컬 웹 화면. 계약: `docs/12-dashboard-contract.md`.

## 파일
| 파일 | 역할 |
|---|---|
| `index.html` | 뼈대. `/static/fonts.css`, `wow.css`, `dashboard.css`, `dashboard-providers.css`, `dashboard-playground.css`, `dashboard-usage.css`, `faction-horde.css`, `app.js`, `usage.js`, `providers.js`, `playground.js`만 불러온다(인라인 스크립트·스타일 없음) |
| `app.js` | 바닐라 JS. SSE(`/api/stream`) 구독, 보기 렌더, SVG 차트, 첫 실행 가드, 보기 등록부 `window.WaskDash`(`registerView`, `writeFetch`, `onSse`) |
| `usage.js` | 구독 사용량(`GET /api/usage`, docs/36h). 보기를 만들지 않고 읽기 한 곳(20초 폴링, 보이는 동안)과 막대·블록 그리기를 `window.WaskUsage` 로 내놓는다. 상단 요약 줄(`#usage-line`)을 직접 채운다. 막대에 보이는 창은 서비스가 준 `binding`(다음 한도에 가장 가까운 창, 한도에 닿은 창이 있으면 그 창)을 그대로 쓰고 다시 고르지 않는다. 카드에는 모든 창(`NN% 사용 · MM% 남음`, 리셋까지 남은 시간이며 하루가 넘으면 날짜 병기)과 기준 표시를 보이고, 서비스의 `warn` 이 참이면 막대 옆에 작은 경고 표시를 붙인다. 막대는 사용한 양 기준이고, 기준 창이 한도에 닿으면 막대 대신 `한도 도달, N시간 M분 뒤 리셋` 문구를 보인다. 창의 `exhaust` 는 `이 속도면 리셋 전 소진 예상` 줄, 경로의 `extra` 는 `추가 사용량 사용 중` 줄이다(막대 색은 바꾸지 않는다). 흐림은 서비스의 `stale` 만 따르고 값의 나이는 글로만 보인다. 목업 시나리오는 `/api/__mock/usage?s=ok\|empty\|state\|rules\|404` |
| `providers.js` | 모델 선택 보기(`?view=providers`). `WaskDash.registerView('providers', …)` 로 등록하고 자기 `EventSource` 를 열지 않는다 |
| `playground.js` | playground 채팅 보기(`?view=playground`). `WaskDash.registerView('playground', …)` 로 등록하고 `WaskDash.onSse` 로 이벤트(`query`, `stage`, `progress`, `part`, `answer`)를 받는다. 화면 판단(요청 본문, 키 동작, 경로 선택, 오류 문구, 로컬 데이터 표시, 사용자 정보 선택, 질문 상태)은 `@pure-start` 구간이라 node 로 시험한다 |
| CSS·에셋·글꼴 | 이 폴더에 없다. 저장소의 와스크 CSS 원천 `css/`(`fonts.css`, `wow.css`, `dashboard.css`, `dashboard-providers.css`, `dashboard-playground.css`, `dashboard-usage.css`, `faction-horde.css`, `assets/`, `assets/fonts/`)를 서버가 `/static/` 으로 그대로 서빙한다. 구성은 `css/README.md`, 구조는 `docs/35-css-package.md` |
| `wask-icon.svg`, `wask-icon-horde.svg` | 로고(파비콘, 상단 바). 진영 색에 따라 `app.js` 가 고른다. `tools/brand/make_icons.py` 로 생성 |
| `dev_mock.py` | 서버 없이 화면을 개발하는 가짜 API/SSE (표준 라이브러리). 모델 선택 시나리오는 `--providers <first\|ready\|oauth\|allok\|404>` 또는 실행 중 `/api/__mock/providers?s=…&set=<경로>:<상태>` 로 바꾼다. `adapter=0\|1` 은 claude.oauth 어댑터 유무(0 이면 상태 `unavailable`·사유 `adapter_missing`, 기본은 first·ready 에서 0, oauth·allok 에서 1) |

## 보기
`?view=` 값으로 고른다. 창마다 SSE를 따로 연결한다.

| 주소 | 내용 |
|---|---|
| `/` | 대시보드: 정리·이력·통계·콘솔 격자. 패널마다 `새 창으로 열기` |
| `/?view=report` | 확장 최종 정리. `최신 따라가기`가 켜져 있으면 새 질의를 자동으로 따라간다 |
| `/?view=report&qid=<qid>` | 특정 질의에 고정 |
| `/?view=queries` | 이력 표. 행을 누르면 열린 정리 창(같은 브라우저)이 그 질의로 바뀐다. 정리 창이 없으면 이 창이 정리 보기로 이동. `새 창` 버튼은 그 질의를 팝업으로 연다 |
| `/?view=console` | 서버 `log` + 화면이 만든 흐름 줄(접수·조사 시작·정리 중·완료/오류). 위로 스크롤하면 자동 스크롤이 멈춘다 |
| `/?view=memory` | 플레이어 메모리(docs/11 17.8, 읽기 전용): 프로필 선택(`pid` 앞 4자만), 카테고리 표(건수, 마지막 갱신, 최신/오래됨/꺼짐), 메모, 선택 카테고리 레코드(퀘스트, 비행 경로, 장비, 기술, 그 밖 일반 표). 아이템·기술 ID는 그 창이 받은 entities에 있을 때만 이름·아이콘. 15초마다 다시 읽음. 지우기는 CLI `--forget` |
| `/?view=persona` | 페르소나 설정: 와스크가 플레이어를 부르는 호칭(12자)과 말투/성격(40자) 입력칸 두 개, 글자 수 카운터, 저장하기·초기화하기 버튼, 서버가 거부했을 때의 사유 문구. 한도 숫자는 `GET /api/persona` 응답의 `limits` 에서 받아 `maxlength` 로 건다(화면에 숫자를 따로 두지 않는다). 게임 안에서 저장한 값도 같은 저장소라 창으로 돌아오면 다시 읽는다 |
| `/?view=providers` | 모델 선택: 경로 넷(Claude OAuth, Claude 로컬 CLI, Gemini agy, OpenAI Codex)이 처음부터 모두 행으로 보이고, 행마다 상태·모델·로그인·연결 확인과 질문에 쓸 경로 라디오(연동이 끝난 경로만 켜짐), 안내(고지) 대화상자. 준비가 안 된 처음 실행이면 서비스 첫 화면이 이 보기(`from=setup`)로 이동하고 `나중에` 로 이번 세션 동안 건너뛴다. 상단 `모델 선택 필요` 배지와 트레이 `모델 선택…` 도 이 보기를 연다. 응답에 비밀(토큰, 승인 코드, 계정 정보)은 없고 화면에도 표시하지 않는다 |
| `/?view=playground` | playground 채팅: 게임과 애드온 없이 질문 한 줄을 서비스 하네스로 보내는 일반 챗 화면. 위에 `경로`·모델 선택(`GET /api/providers` 의 행, 서버가 준 `selectable` 을 그대로 따르고 사유를 함께 보임), `사용자 정보` 선택(`capabilities.profile.available` 일 때만, `GET /api/profiles` 의 프로필을 `프로필 <id 앞 6자리> · 정보 N종 · 갱신 …` 으로 보이고, 고르면 제공자 전달 안내 한 줄)과 `새 대화`, 가운데에 대화 열(질문 말풍선, 진행에 따라 채워지는 답, 오류 말풍선), 아래에 고정된 입력창(Enter 전송, Shift+Enter 줄바꿈, 진행 중에는 중지 버튼, Esc 중지)과 `로컬 데이터` 한 줄(`capabilities` 의 `local_data` 또는 `wowlocal` 상태, `toggle` 이 켜진 서비스에서만 스위치). 캐릭터 값은 보내지 않고, 사용자 정보를 고르면 `options.profile` 로 그 id 만 보낸다(docs/36f 2.11). 경로를 지정한 질문은 답 캐시를 쓰지 않는다. 보내기는 `POST /api/playground/ask`, 중지는 `/cancel` |
| `/?view=stats` | 오늘 비용, 질의 수, 캐시 적중률, 평균/p95, 의도별 막대, 응답 시간 스파크라인, 슬롯·세션 |

## 용어집
화면 문구는 아래 표기만 쓴다. 같은 개념에는 한 낱말만 쓰고(애드온 말풍선과 같은 개념은 같은 말), 영어 내부 키는 본 라벨에 쓰지 않는다(필요하면 툴팁에만 `(내부 키: ...)`). 안내문은 합쇼체, 버튼은 `~기` 동사형 명사로 통일한다. 시험(`test_dashboard.py`)이 `화면 표기` 열이 `index.html`/`app.js`/CSS 에 실제로 있는지 검사한다.

| 개념 | 이전 | 화면 표기 | 뜻 / 내부 키 |
|---|---|---|---|
| 한 질문의 상세 화면(탭) | 정리, 최종 정리 | `질문 상세` | 질문 하나의 전달 요약, 진행 단계, 시간 구성, 근거 검증, 사용 자료 (`?view=report`) |
| 질문 목록(탭) | 이력, 질의 이력 | `질문 이력` | `?view=queries` |
| 사용자가 게임에서 던진 요청 | 질의 | `질문` | 애드온도 `질문`을 쓴다 |
| 질문 요약 한 문장 | 핵심 한 줄, 핵심 | `한 줄 요약` | `headline` |
| 게임 말풍선에 보낸 줄 | 같음 | `게임으로 전달한 요약` | `lines` |
| 먼저 도착하는 답 | 빠른 답 | `빠른 답` | tier `fast`. 애드온 `자세한 답 확인 중`과 같은 계열 |
| 나중에 도착하는 자세한 답 | 깊은 답, 자세한 답 | `자세한 답` | tier `deep` |
| 두 답의 섹션 제목 | 답 타임라인 | `빠른 답과 자세한 답` | |
| 답을 쓰는 단계 | 정리 중 | `답변 작성 중` | stage `compose` |
| 백엔드가 살아 있다는 신호 | 하트비트 | `작동 신호` | `hb` |
| 멈춘 뒤 수집 자료로 낸 답 | salvage, 구조 | `수집된 자료로 정리한 답` | `salvaged`. 지표는 `수집 자료 정리 비율` |
| 이미 저장된 답을 다시 씀 | 캐시, 캐시 적중률 | `저장된 답 재사용률` | cache hit. 서버 보관 항목(응답 캐시 등)은 기술 용어 `캐시`를 유지 |
| 느린 쪽 응답 시간 | p95 | `응답 시간 95번째 백분위` | 전체의 95%가 끝난 시간 |
| 분포 지표 | p90, p50 | `90% 이내`, `중앙값` | p90, p50 |
| 첫 사실이 나오기까지 | 첫 확인된 사실까지 | `첫 확인 사실까지` | ttff |
| 근거 검증 | 같음 | `근거 문장 비율` | 정답률이 아님 |
| 질문 분류 | 의도 | `질문 유형` | intent: `사냥터`, `성장`, `자유 질문` |
| 새 질문 자동 표시(토글) | 최신 따라가기 | `새 질문 자동 표시` | 켜면 새 질문이 들어올 때 자동으로 그 상세를 보여 줌, 끄면 지금 보는 질문에 머묾 |
| 서비스 연결 상태 | 실시간 | `와스크 서비스 연결됨` | SSE 연결 |
| 대화 보관 기간 | ⏳ N일 남음 | `삭제까지` | |
| 자료 한 줄 | 레코드 | `기록` | 메모리 카테고리의 항목 |
| 모델 선택 탭 | 로그인 | `모델 선택` | `?view=providers`. 경로(Route)를 고르고 로그인하는 화면 |
| 경로를 활성으로 정하는 라디오 | 선택, 사용하기 | `질문에 사용` | 행 맨 앞의 라디오(접근성 이름 `<경로> 질문에 사용`). 연동(로그인·연결 확인)이 끝난 경로만 켜지고, 고르면 질문에 쓸 경로를 저장한다(`POST /api/providers/select`) |
| 첫 실행 안내를 미루는 버튼 | 건너뛰기 | `나중에` | 이번 세션 동안 같은 설정 판에서는 다시 안내하지 않는다 |
| 상태를 다시 읽는 버튼 | 새로고침, 상태 확인 | `연결 확인` | `POST /api/providers/<경로>/check` |
| 회사로 전송되는 내용 안내 | 개인정보 안내 | `전송 내용 보기` | 고지 문안(`notices`)을 읽기 전용으로 보인다 |
| 준비 안 됨 표지 | 로그인 필요 | `모델 선택 필요` | `/api/state` 의 `connect.ready` 가 false 일 때 상단 줄과 트레이 상태 줄에 붙는다 |
| 버튼 어형 | 명사/동사 혼용 | `지우기`, `새 창으로 열기`, `맨 아래로 이동` | `~기`/`~로 이동` 동사형 |
| 로컬 DB 도구 | wowlocal | `로컬 DB` | 툴팁에 키 |
| 웹 DB 도구 | wowdb | `웹 DB` | |
| 위키 도구 | wowwiki | `위키` | |
| 내 정보 도구 | wowfstate | `내 정보` | |
| 게임 조회 도구 | wowgame | `게임 조회` | |
| 웹 검색 도구 | WebSearch | `웹 검색` | |
| 웹 문서 읽기 도구 | WebFetch | `웹 문서 읽기` | |
| playground 탭 | 디버그 채팅, 시험 화면 | `playground` | `?view=playground`. 질문 이력에서 playground 에서 보낸 질문(질의 ID 가 `PL0` 으로 시작)에 같은 배지가 붙는다 |
| 질문마다 고르는 경로 | 제공자 선택 | `경로` | `options.route`·`options.model`. 비워 두면 설정에서 고른 `기본 경로` |
| 도구를 하나도 쓰지 않은 답 | | `신뢰 낮음` | 하네스가 신뢰도를 낮춰 표시한다. 답 옆에 작게 보인다 |
| 로컬 데이터 한 줄 | 로컬 DB 상태 | `로컬 데이터` | `포함됨` 또는 `없음(사유)`. 서비스가 `toggle` 을 켜 준 때만 스위치가 보이고 `options.local_data` 로 보낸다 |
| 메모리 카테고리 `quest_pois` | quest_pois | `퀘스트 위치` | 진행 중 퀘스트의 다음 목표 지도 좌표(출처 `wp`, `wpm`, `poi`는 표에서 `게임이 알려 준 다음 목표` 등으로 표기) |
| 그 밖 카테고리 | 영어 키 | 앱 상단 `CAT_NAME`, `CAT_DESC` | 22개 전부 한국어 이름과 설명(애드온 `State.lua` 라벨과 같은 말). 새 키는 `자료 종류(키)` 로 보임 |

## 디자인 (와우 UI 어휘)
애드온 UI 를 닮게: 어두운 가죽 패널 + 바깥 검정 선/안쪽 금선 이중 테두리 + 모서리 장식, 금색 구분선, 툴팁형 상자(답 카드, 항목), 빨간 베벨 버튼(눌림 상태), 캐릭터창식 탭, 금속 스크롤바, 금색 수치(Consolas). 게임으로 전달한 요약 상자(`.game-box`, `.game-lines`, `.gref-*`, `.mpt-game`)는 게임 말풍선 모양이라 건드리지 않는다. 색 값표, 품질 색 사용 규칙, 금지 목록은 `docs/brand.md` 의 "UI 팔레트".

| 토큰 | 뜻 |
|---|---|
| `--surface`, `--surface-2`, `--tip-bg` | 패널 / 패인 면 / 툴팁 면 |
| `--title`, `--head-ink`, `--link` | 제목(금) / 표 머리 / 링크(하늘) |
| `--gold-hi`, `--gold`, `--gold-lo`, `--gold-dim` | 금속 테두리와 구분선 |
| `--q-poor`, `--q-uncommon`, `--q-rare`, `--q-epic`, `--q-legend` | 품질 색(신뢰도, 답 카드, 종류 표지에만) |
| `--high`, `--mid`, `--low`, `--err`, `--warn`(+`-bg`) | 의미 색 |
| `--tex`, `--divider` | 가죽/양피지 질감, 금색 구분선 이미지 |

### 에셋 재생성
```
python -X utf8 tools/brand/make_ui_assets.py
```
`css/assets/` 에 `corner-{tl,tr,bl,br}.svg`(모서리), `divider.svg`(금색 구분선), `tex-leather.svg`/`tex-parchment.svg`(feTurbulence 질감 타일), `ic-*.svg`(12x12 도트 아이콘: 탭용 6종은 현재 쓰지 않음, 확인, 취소, 모래시계, 경고, 점, 화살, 핀)를 만든다. 아이콘은 단색 마스크라 CSS 에서 `currentColor` 로 색을 입힌다. 서버는 `/static/assets/<이름>.svg` 한 단계만 서빙한다(`dashboard_server.py`, `dev_mock.py`). 에셋을 추가하면 이름은 `[A-Za-z0-9_-]` 와 `.svg` 만 쓴다.

### 글꼴 재생성
```
pip install fonttools brotli
python -X utf8 tools/brand/make_ui_fonts.py
```
Wanted Sans 1.0.3 공식 릴리스를 내려받아 한글(KS X 1001 2350자)+라틴만 남긴 woff2 를 `css/assets/fonts/` 에 쓴다(합계 약 590KB). 서버 CSP 에 `font-src 'self'` 가 있고 `/static/assets/fonts/<이름>.woff2` 만 서빙한다. 제목·탭·버튼은 ExtraBold + 1px 검은 그림자, 본문은 Regular.

### 레이아웃 규칙
패널 높이는 내용에 맞추고 페이지가 스크롤한다(고정 높이 + 안쪽 스크롤 금지). 안쪽 스크롤은 목록·로그·통계 패널의 `.panel-body` 뿐이며, 이 영역은 금색 틀에서 7px 안쪽에 두고 `scrollbar-gutter: stable`, 스크롤바 10px, 바닥 여백 + 흐려지는 끝으로 항목이 잘려 보이지 않게 한다. 이력 표는 패널이 좁으면(컨테이너 760px 이하) 의도·비용·시간·캐시·핵심 열을 숨기고, 이력 보기(`?view=queries`)는 최대 1240px 로 넓힌다.

라이트/다크는 상단 오른쪽 끝의 해/달 아이콘 버튼으로 바꾼다(지금 모드가 아이콘, 처음에는 시스템 설정을 따르고 눌러서 시스템 설정과 같아지면 다시 따른다. 브라우저 `localStorage`에 창 공통으로 기억).

진영/종족 색은 `테마` 라벨의 세그먼트 `자동 | 호드 | 얼라이언스` 로 고른다(기본 자동, 자동일 때는 `자동 (호드)` 처럼 해석된 진영을 보인다). 자동은 가장 최근 질문 상세의 캐릭터 종족, 없으면 진영, 그것도 없으면 얼라이언스다. `<html>` 에 `data-faction`(alliance|horde)과 `data-race`(종족을 알 때만)가 독립 속성으로 달리고, 지금 CSS 가 있는 것은 `data-faction="horde"` 뿐이다. 종족 판별은 `app.js` 의 `resolveRaceTheme` 한 곳. 계약은 `docs/12` 4.5절. 화면 확인은 `dev_mock.py --faction Horde` 또는 `--race Orc` 로 가짜 질문 상세의 값을 바꿔 본다.

## 화면 개발 (서버 없이)
```
python -X utf8 tools/wowf_ask/dashboard/dev_mock.py --port 8799 --interval 6
```
`http://127.0.0.1:8799/` 를 연다. 몇 초마다 새 질의가 접수 → 조사 중 → 정리 중 → 완료/오류로 진행한다. 샘플: 사냥터(표 포함), 성장, 자유 질문(잘못된 `javascript:` 출처 포함), low 신뢰도(질문에 `<script>` 포함), timeout 오류, 캐시 적중, giveup(취소). 응답 헤더(CSP 포함)와 Host 검사는 실서버와 같다.

`--icon-fail`을 주면 `…-deadbeef.webp` 아이콘이 404가 되어 화면이 아이콘을 숨기는지 볼 수 있다(이때 브라우저 콘솔에 의도된 404 한 줄이 찍힌다). 가짜 아이콘은 PNG 바이트를 실서버와 같은 `image/webp` 헤더로 보낸다(브라우저가 내용으로 디코드).

## 참조 토큰 (docs/11 13.6)
`lines`, `report` 문자열 속 `{s:ID}`(기술), `{q:ID}`(퀘스트), `{i:ID}`(아이템)를 상세의 `entities`(키 `"s:116"`)로 노드 치환한다.
- 이름은 로케일 하나만(docs/11 14.2): `ko`가 있으면 `ko`만, 없으면 `n`만. 병기하지 않고 툴팁에도 영어 원제를 넣지 않는다.
- 아이콘 자리는 크기가 고정된 상자라 로딩 중에도 줄이 흔들리지 않는다. 아이콘이 없거나 로드에 실패하면 같은 크기의 종류 글자 사각형(`기`/`퀘`/`템`)을 보인다.
- 본문: `기술`/`퀘스트`/`아이템` 글자 표지 + 종류 색 + 아이콘(24px, `/api/icon?p=<ip>`) + 이름 + 값 칩(`Lv N`, `템렙 N`, `랭크 N`).
- 제목·핵심 한 줄: 아이콘 + 이름만(값은 마우스 올림 title).
- 인게임 상자: 게임 말풍선처럼 16px 아이콘, 기술 하늘색·퀘스트 노랑·아이템 연두, 회색 `(Lv N, 랭크 N)`.
- 정리 카드 `참조 목록` 표: 종류, 아이콘, 이름(하나), 값(퀘스트는 `최소 Lv M` 포함).
- 이력 표의 핵심 한 줄은 텍스트라 토큰을 이름으로 바꾼다(그 창이 한 번이라도 받은 entities 기준, 모르면 `기술 116`).
- `entities`에 없는 토큰은 `기술 116`처럼 종류와 ID로 보인다. 아이콘 경로는 `^/assets/forever/icons/\d+-[0-9a-f]{6,16}\.webp$`만 요청한다.

### NPC와 wowdb 링크 (docs/11 16.5)
- `{g:ID}`(NPC): 종류별 픽셀 아이콘(일반 말풍선, 보스 해골, 비행 날개, 여관 침대, 은행 상자, 교관 책, 상인 자루. 엔티티 `nk`, docs/12 4.4), 이름, `지역 (x, y)`(던전 보스는 `입구 지역 (x, y)`). 보스는 붉은 주황, 참조 목록 값 칸에 `보스`, `Lv`, 등급, `<직책>`, `던전 이름`. 지역은 `zone_ko`가 있으면 한글만, 없으면 영어 `zone`만. 인게임 상자는 게임 표기 `(지역 x, y)`.
- `hp`가 `/forever/` 또는 `/ko/forever/`로 시작하면 이름이 `https://azeroth.wiki<hp>` 링크(새 창, `noopener noreferrer`)가 되고 참조 목록에 `wowdb에서 보기`가 붙는다. 그 밖의 값(`javascript:`, 다른 호스트, `//`)은 링크를 만들지 않는다.
- 참조 목록 표: 종류, 아이콘, 이름, 값, 위치(NPC만), 링크.
- 게임으로 전달한 요약은 최대 16줄까지 길어지므로 상자 안에서 스크롤한다(줄 번호 유지, 긴 줄은 줄바꿈).

### 1Q-N답 (docs/11 20절)
- 질문 상세 맨 위 `질문` 블록: 사용자가 입력한 질문 원문(줄바꿈 보존, 복사 가능, 4줄이나 240자를 넘으면 접고 `더 보기` 버튼). 원문은 `queries.jsonl` 에도 남아 서비스를 재시작해도 보인다. 질문 필드가 없는 기록은 `이 질의는 원문이 저장되지 않았습니다.` 상세 요청이 오류로 끝나면 `질문을 불러오지 못했습니다. 잠시 뒤 다시 시도합니다.`(5초 뒤 다시 요청). 버튼 질문은 `질문 (버튼)` 과 의도 이름. 그 아래 큰 제목은 모델이 붙인 요약 제목이다(질문과 같으면 생략). 계약은 `docs/12` 2.2절. `dev_mock.py` 에 원문 있음, 긴 여러 줄 원문(HTML 문자 포함), 원문 없음 샘플이 있다.
- 정리 보기 상단 `답 타임라인`: `빠른 답 (8.2초)` → `자세한 답 (41.0초)` 카드(신뢰도, 줄 수, 비용, 줄 본문). 기다리는 단계는 점선 카드 `자세한 답 확인 중`. 최종 `err`가 `deep_timeout`/`deep_fail`이면 `자세한 답 시간 초과 (빠른 답만 전달됨)` 칩.
- SSE `part` 이벤트로 이력(상태 `◑ 빠른 답 전달`)과 콘솔(`빠른 답 도착 (N초)`, `자세한 답 도착 (N초)`, `자세한 답 시간 초과(빠른 답 유지)`)을 바로 갱신. 같은 답은 `(qid, n)`으로 한 번만 기록.
- 통계: `첫 답까지 중앙값` 타일과 `답 단계별 소요` 표(빠른 답, 자세한 답, 첫 답까지의 건수, 중앙값, p90). 값이 없으면 `-`.
- dev_mock 샘플: 빠른 답 → 자세한 답, 자세한 답만(빠른 답 실패), 빠른 답만(자세한 답 시간 초과).

### 진행 단계와 확인된 사실 (docs/11 22절, 빠른 답 폐지)
- 정리 보기 상단 `진행 단계`(완료 후 `진행 기록`): 단계별 색 막대(SVG)와 목록(✓/● 표시, 단계 종류 글자, 라벨, 시작 `+N초`, 걸린 시간). 진행 중 단계는 1초마다 갱신.
- `도구가 확인한 사실` 카드: 도구 결과로 만든 줄만, 출처 칩(`로컬 DB`/`wago`/`위키`/`게임`), 토큰 배지 규칙 동일.
- 칩: `err="deep_timeout"`이고 빠른 답이 없으면 `일부 확인된 사실만 전달됨`, `demoted`면 `신뢰도 강등(도구 근거 없음)`. 빠른 답 카드는 `tier="fast"` 답이 있을 때만.
- SSE `progress`: 이력 행에 `단계: <라벨>`, 콘솔에 `#N 단계: <라벨>`. 통계 타일 `첫 확인된 사실까지`, `깊은 답 p50 / p90`, `시간 초과율`.

### 근거 검증 (관찰 모드, 관찰용)
- 정리 보기 `근거 검증` 카드(게임 요약 아래): 근거 문장 비율(숫자+막대), 근거 있음/근거 없음/모순 칩, 판정 목록(주장 요약, 판정 칩, 기준 `조회 결과/내 정보/참고 DB/없음`, `N번째 줄 보기`로 게임 요약 줄 강조), 의견·일반 상식·확인 불가는 접힘, 증거 목록(도구, 크기, 건수). 안내문: 근거 문장 비율이며 정답률이 아님. 답변에는 반영하지 않는다.
- 이력 행 신뢰도 칸에 `근거 N%` 칩(모순이 있으면 `⚠ 근거 N%, 모순 k` 경고색). 통계 `근거 비율 평균`, `모순 건수`, `검증 시간 평균`.

### 멈춤 감지와 salvage (docs/11 25절)
- 정리 보기 `단계별 소요와 한도`: 단계마다 막대(공통 눈금, 세로선 = 한도)와 `22.4/20.0초 (112%)`. 한도를 넘으면 빨간색과 `한도 초과`, 멈춘 단계는 `⚠ 멈춤`으로 강조, 진행 중 단계는 `대기 N초 / 한도 L초`(1초마다 갱신).
- 진행 중 질의에 `♥ 하트비트 N초 전`, 10초 이상 끊기면 `⚠ 하트비트 끊김`. `⟲ 수집된 자료로 정리한 답`(salvaged), `✕ 멈춤으로 중단 (도구)`(stall_events 있고 salvage 아님).
- 이력 행: `단계: <라벨> (응답 대기: wowdb 18초)`, `⟲ 구조`/`✕ 멈춤` 칩. 콘솔: `멈춤 후보: <stall>`.
- 통계: `시간 초과율`(멈춤은 별도 집계), `멈춤 발생률`, `salvage 비율`, `평균 구조 시간`, `도구별 멈춤` 표.
- dev_mock: wowdb 22초 멈춤 후 salvage, WebFetch 멈춤 후 증거 없음 오류, 90초 정상 장시간.

### 메모리 탭과 보관 정책 (docs/11 26절)
- `?view=memory&tab=state|notes|threads`: `플레이어 상태`(기존), `전체 메모리`(2단계 전, 빈 노트 표: 종류, 키, 내용, 출처, 유효 구간, 상태), `대화 메모리`(스레드 목록: ID(스레드 코드 전체, 질의 ID 앞부분과 같다), 제목, 턴, 갱신, 보관 남은 일수(3일 미만 강조) → 턴(질문 200자, 답 요약 400자), 다른 캐릭터 턴 표지, 언급된 대상 칩, 앞부분 요지, 미해결, 다음 질의 맥락 미리보기(글자 수, 최악 한도 4,550자 대비 막대)). 읽기 전용, 삭제는 `wask serve --forget-thread <tid>`.
- 통계 `보관 정책` 카드: 마지막 실행, 현재 저장 용량, 범주별 삭제 건수, 꺼짐 표시. dev_mock `--no-retention`으로 꺼짐 상태 확인.

## 실서버로 보기
`service.py`가 `dashboard_server.py`로 이 폴더를 서빙한다(기본 `http://127.0.0.1:8765`). 가짜 러너로 확인할 때:
```
python -X utf8 -m wask serve --fake --fake-mix --dashboard-port 8765 --game-root <임시폴더>
```
(`<임시폴더>\Logs\General.log`에 프레임을 써 넣어 질의를 흉내 낸다. 실제 게임 폴더에 쓰지 말 것.)

## 보안 규칙
- 모델·웹에서 온 문자열은 `textContent`/텍스트 노드로만 넣는다. `innerHTML`, `insertAdjacentHTML`, `eval`, `new Function`, `document.write`, `style=` 속성을 쓰지 않는다(CSP `script-src 'self'; style-src 'self'`).
- 출처 링크는 `http(s)`만, `target="_blank" rel="noopener noreferrer"`. 그 밖의 URL은 텍스트로만 보인다.
- 확인: `rtk grep -nE "innerHTML|outerHTML|insertAdjacentHTML|eval\(|new Function|document.write" tools/wowf_ask/dashboard`

## 오류 문구
`err` 코드는 한국어로 풀어 보인다: `giveup`(취소됨), `timeout`, `budget`/`error_max_budget_usd`(요청당 예산), `daily_budget`, `bad_query`, `claude CLI not found`. 모르는 코드는 원문 코드를 그대로 붙여 보인다.

## 페르소나 API (쓰기 경로 둘 중 하나)
이 서버의 쓰기는 `/api/persona`(PUT, DELETE)와 `/api/settings`(PUT)뿐이다. 쓰기 요청의 공통 조건(Origin, `X-Wowf-Token`, 속도 제한, 감사 로그)은 `docs/12-dashboard-contract.md` 2.5. 대시보드는 `app.js` 의 `writeFetch` 로 `GET /api/csrf` 의 토큰을 받아 헤더에 싣는다(`dev_mock.py` 도 같은 흐름이다). 계약과 검수 규칙은 `docs/11-mvp-contract.md` 38절(기본 어투는 37절).

| 메서드 | 동작 | 응답 |
|---|---|---|
| `GET /api/persona` | 현재 값과 한도, 샘플 | `{"persona": {"name", "style"}, "limits": {"name": 12, "style": 40}, "samples": [{"label", "name", "style"}]}`(`samples` 는 `persona.py` 의 `PERSONA_SAMPLES`, 비어 있으면 `[]` 이고 화면에 샘플 줄이 없다. 샘플 버튼은 입력칸만 채우고 저장하지 않는다) (값이 없으면 `persona` 가 빈 객체) |
| `PUT /api/persona` | `{"name": "...", "style": "..."}` 저장(필드 하나만 보내도 됨, 나머지는 비움) | 200 위와 같은 모양. 거부하면 400 `{"error": "persona_rejected", "code", "field", "message"}` (입력 원문은 되돌리지 않는다) |
| `DELETE /api/persona` | 초기화 | 200 빈 값 |

- 검수는 서버가 한 곳(`persona.py`)에서 규칙으로 한다. 화면의 `maxlength` 는 편의일 뿐이고 API 를 직접 불러도 같은 검사를 거친다.
- 저장 파일을 쓰지 못하면(권한, 다른 프로그램이 파일을 열어 둠) 500 `{"error": "persona_save_failed", "code": "save", "message"}` 이고 기존 값은 그대로다(`DELETE` 도 같다).
- `Transfer-Encoding`(chunked) 요청은 400 으로 거부하고 연결을 닫는다.
- 본문은 `application/json`, 1024바이트 이하(넘으면 413, 형식이 다르면 415). `Origin` 이 이 서버 자신이 아니거나 없으면 403, `X-Wowf-Token` 이 없거나 틀리면 403 이다. `Host` 검사(421)는 그대로다.
- 이 경로의 POST 와 다른 경로의 PUT, DELETE, POST 는 405 이다(`Allow` 에 허용 메서드).
