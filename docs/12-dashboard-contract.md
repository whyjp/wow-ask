# 12. 대시보드 계약: 백엔드 로컬 웹 콘솔

목적: 게임 밖에서 핑퐁을 눈으로 보고, **게임에 보낸 간결한 3줄과 별개로 확장된 최종 정리를 시각적으로** 읽는다. 처리 과정 전체를 보여 줄 필요는 없다(진행 단계 표시면 충분). 창을 여러 개 띄울 수 있어야 한다(콘솔 창, 정리 창, 이력 창 등).

## 0. 파일 위치
| 범위 | 파일 |
|---|---|
| 서버 | `tools/wowf_ask/wask/dashboard_server.py`, `tools/wowf_ask/wask/service.py` 연동(이벤트 버스, 레코드 저장), `--fake` 러너의 샘플 `report`, `test_dashboard.py` |
| 화면 | `tools/wowf_ask/dashboard/`: `index.html`, `app.js`, `dev_mock.py`(서버 없이 화면을 개발하는 가짜 API), `check_layout_stability.py`, `README.md`, 로고. CSS·에셋·글꼴은 와스크 CSS 원천 `css/`(`fonts.css`, `wow.css`, `dashboard.css`, `faction-horde.css`, `assets/`, docs/35) |
| 러너 | `tools/wowf_ask/wask/claude_runner.py` |

서버는 `http.server`, 화면은 프레임워크·CDN 없이 바닐라 JS/CSS다. 게임 폴더에는 쓰지 않는다.

## 1. 데이터: 질의 레코드
`claude_runner.ask(..., on_event=cb)`가 돌려주는 결과(이미 구현):
```
ok, lines[≤3], src, conf("high"|"mid"|"low"), report{title, headline, sections[{heading, items[]}], table{title, columns[], rows[[]]}, caveats[]}, sources[{title,url}], meta{total_cost_usd,duration_ms,num_turns,...}, key
```
- `lines`는 **게임 슬롯에 쓰는 내용 그대로**다. `report`, `sources`는 **게임으로 보내지 않는다**(슬롯 레코드에 넣지 않는다).
- 진행 이벤트(`on_event`): `{type:"init"|"tool_use"|"tool_result"|"text"|"thinking"|"result", ...}`. 화면에는 **단계**만 보여 준다: `접수`(queued) → `조사 중`(첫 `tool_use`부터, 도구별 호출 횟수 버튼: `웹 DB ×3`, `웹 문서 읽기 ×2`, 도구 키는 한국어 이름으로 바꿔 보이고 원래 키는 `title` 에만 둔다) → `답변 작성 중`(`tool_use` 이름이 `StructuredOutput`) → `완료`/`오류`. `tool_result`, `text`, `thinking` 내용은 화면에 보내지 않는다(횟수 카운트만 선택).
- 캐시 적중 시에도 저장된 `report`, `sources`를 그대로 보여 준다(캐시 엔트리에 포함해서 저장).

## 2. HTTP API (읽기 GET, 쓰기는 `/api/persona`·`/api/settings` 와 연결 계층 확장의 `/api/providers*`)
주소는 서비스를 시작할 때 출력된다(`대시보드: http://127.0.0.1:<포트>/`). 포트는 FE 전용이고 기본(`--dashboard-port auto`)은 18000 부터 1씩 올리며 비어 있는 첫 포트(18000번대가 모두 점유되면 19000번대)라 실행마다 바뀐다(docs/36c 14.8). 옵션 `--dashboard-port auto|N`(N>0 고정, 0 은 임시 포트), `--no-dashboard`. **127.0.0.1에만 바인딩**하고 `Host` 헤더가 `127.0.0.1:<port>` 또는 `localhost:<port>`가 아니면 421로 거부한다(DNS 리바인딩 방어). 쓰기를 받는 경로는 `/api/persona`(PUT, DELETE, docs/11 38절), `/api/settings`(PUT)와 연결 계층 확장의 `/api/providers*`(POST, docs/36e 6.1)이고, 모두 아래 2.5 의 조건(W1~W7)을 통과해야 한다. 그 밖의 경로의 POST·PUT·DELETE·PATCH·OPTIONS·HEAD·TRACE 는 405(`Allow: GET`, 확장 모듈이 받는 메서드가 있으면 함께 적는다)다.

| 경로 | 내용 |
|---|---|
| `/` | `dashboard/index.html` |
| `/static/app.js`, `/static/dashboard.css` 등 | 정적 파일(경로 탈출 금지). `*.css` 와 `assets/`, `assets/fonts/` 는 저장소 `css/` 에서, 나머지(`index.html`, `app.js`, 로고)는 `dashboard/` 에서 서빙한다(docs/35). 진영 색용 `faction-horde.css`, `wask-icon-horde.svg` 도 같은 규칙(4.5절) |
| `/api/state` | `{version, service, variant, dashboard_port, started_at, uptime_s, session:{sid6, build, slots_total, last_hello_t}, queue:{running, pending}, cost:{today_usd, total_usd, count, unknown}, cache:{entries, hits, misses, stale_rejected}, log:{frames, pump_frames, last_frame_age_s}, game:{connected:bool, caps, addon_build}, paused}` 와 `tiers`, `grounding`, `stall`, `salvage`, `wowdb`, `local_db`, `memory`, `retention` 요약, 연결 계층이 있으면 `connect`(활성 경로·모델·`ready`·`setup` 요약, docs/36e 6.1)(`service.py` `state()`). `variant` 가 `dev` 일 때만 화면이 헤더의 "와스크" 옆과 탭 제목에 `(dev)` 를 붙인다(정식은 아무것도 붙이지 않는다. 앱 창 제목과 트레이 이름도 같다). `game.connected`는 최근 120초 안에 프레임이 있었는지 |
| `/api/queries?limit=50` | 최신순 요약 배열(2.1) |
| `/api/query/<qid>` | 상세 1건(2.2). 없으면 404 |
| `/api/query/<ID>/report` | 질의 ID 하나로 보는 디버깅 리포트(2.4). `?format=md`(텍스트, `&full=1`이면 전부). 없으면 404, 형식이 틀리면 400 |
| `/api/stream` | Server-Sent Events(2.3) |
| `/api/icon` | 아이콘 이미지(4.3) |
| `/api/names?q=&s=&i=&m=` | 퀘스트·기술·아이템·지도 ID 를 한국어 이름으로 푼다(로컬 DB, 종류당 100개) |
| `/api/profiles`, `/api/profile/<pid>[/<카테고리>?limit=]` | 플레이어 프로필 목록, 프로필, 카테고리 기록(`pid` 는 8자리 16진, docs/11 17.7) |
| `/api/threads`, `/api/thread/<tid>[/prompt-preview]` | 대화 메모리 목록, 대화 하나, 다음 프롬프트 미리보기(docs/11 26절) |
| `/api/persona` | GET 은 호칭·말투와 글자 수 한도, PUT `{name, style}` 은 저장, DELETE 는 초기화(docs/11 38절) |
| `/api/csrf` | 쓰기 요청에 싣는 토큰 `{schema, token}`(2.5). `Sec-Fetch-Site: same-origin` 이 아니면 403 |
| `/api/settings` | GET 은 설정 문서(`schema`, `rev`, `updated_at`, `default_provider`, `tiers`, `fallback`, `limits`, `ack`, `selection`), PUT 은 저장(2.5). `ack`·`selection` 은 서버가 정하는 키라 PUT 으로 바꿀 수 없다. 설정 저장소가 없는 실행에서는 404 |
| `/api/providers`, `/api/providers/{id}/…` | 모델 선택·로그인·상태·고지 확인. `GET /api/providers` 는 활성 경로·경로별 모델·상태·고지를 한 번에 주고, 쓰기는 `POST /api/providers/select`, `POST /api/providers/{id}/{check,login,logout,ack}` 등이다. 웹 로그인 경로(`claude.cli`·`codex.cli`)는 로그인 응답과 `GET /api/providers/{id}/login/{login_id}` 의 `url`(https 인증 주소 또는 없음)로 인증 주소를 주고, 화면은 https 일 때만 링크로 쓴다. 연결 계층 확장(`wask/connect/api.py`)이 처리하며 경로·응답·오류 코드의 정본은 docs/36e 6.1. 연결 계층이 없는 실행에서는 404 |
| `/api/audit?limit=` | 쓰기 감사 로그의 최근 항목 배열(오래된 것부터, 기본 50, 최대 200, 2.5). 감사 로그가 없는 실행에서는 404 |
| `/api/collect/status` | 퀘스트 제목 수집 진행 상황(제목 내용 없음, docs/11 27절) |

### 2.1 질의 요약
```json
{"qid":"ab12cd34-3","n":3,"intent":"hunt","status":"queued|running|part|done|error","cached":false,"conf":"mid",
 "t_recv":1796200000.1,"t_done":1796200030.5,"ms":30400,"cost_usd":0.021,
 "lines":["...","..."],"headline":"...","zone":"엘윈 숲","level":12,"class":"HUNTER","has_text":false,"err":""}
```
요약에는 `answers`, `tiers_pending`, `ttfa_ms`, `ttff_ms`, `progress`, `gr`, `stall`, `salvaged`, `demoted`, `heartbeat` 같은 선택 키가 더 있다(`service.py` `SUMMARY_KEYS`, 의미는 docs/11 20·22·25절). `part` 는 답이 끝나기 전에 진행 단계와 확인된 사실을 먼저 보내는 상태다(docs/11 22.2).

### 2.2 질의 상세
요약에 더해:
```json
{"question":"사용자가 입력한 질문(ask일 때)","context":"종족 Human, 진영 Alliance, 직업 HUNTER, 레벨 12; 현재 위치 엘윈 숲 (41.2, 66.0); 경험치 30%",
 "report":{...}, "sources":[{"title":"","url":""}], "tools":{"wowdb.search":3,"WebFetch":2},
 "stages":[{"name":"queued","t":1.0},{"name":"research","t":1.8},{"name":"compose","t":24.0},{"name":"done","t":30.4}],
 "slots":{"start":7,"end":18,"written_t":1796200030.6},"key_hash":"a1b2c3d4e5"}
```
`stages[].t`는 `t_recv` 기준 경과 초. 상세에는 `service.py` `DETAIL_KEYS` 의 키(`entities`, `progress_log`, `steps`, `facts`, `grounding`, `tier_runs`, `timing`, `calls`, `plan`, `marks` 등)도 있다.

**질문 원문**: `question` 은 사용자가 입력한 질문(검증 후 값, 200자 이하, 줄바꿈 없음)이다. 버튼 질문(`hunt`/`growth`)은 빈 문자열이다. `queries.jsonl` 에도 저장해 서비스를 재시작한 뒤의 기록(`restored: true`)에도 `question` 이 있다(사용자 결정: 데이터는 이 PC 로컬에만 저장하고, 게임 데이터의 LLM 질의는 동의한 것으로 간주한다, docs/11 26.4). 질문 원문의 삭제 범위 [관찰: `service.py` `--forget`·`--forget-thread`·`on_thread`, `retention.py` `CATS`·`PROFILE_DAYS`]: `--forget all|PID` 는 프로필, 스레드 파일(전부 또는 그 PID 가 낀 것), 게임 호출 캐시를 지운다. `--forget-thread` 와 애드온 `THREAD del` 은 스레드 파일 하나만 지운다. 보관 정리는 스레드를 30일 미사용 시, 프로필을 180일 갱신 없을 때 지운다. 어느 경로도 `queries.jsonl` 은 건드리지 않는다. `nomem=1` 질의도 스레드에 기록되지 않을 뿐 `queries.jsonl` 에는 질문이 남는다. 이 범위는 사용자 방침(로컬 저장, 동의 간주)에 따른 것이고, 삭제 경로를 넓힐지는 사용자 결정을 기다린다. `queries.jsonl` 을 지우려면 서비스를 끈 뒤 파일을 지운다. `--no-query-records` 는 새 기록만 끄고 이미 있는 `queries.jsonl` 은 지우지 않는다. 질문 필드가 없는 기록은 `question: null` 이다(스레드 턴에서 보충하지 않는다). 화면은 질문 상세 **맨 위**에 `질문` 블록을 둔다.
- 원문이 있으면 그대로 보인다. `textContent` 로만 넣어 HTML·참조 토큰을 해석하지 않고, 줄바꿈을 보존하며(`white-space: pre-wrap`), 선택·복사할 수 있다. 4줄을 넘거나 240자를 넘으면 4줄로 접고 `더 보기`/`접기` 버튼을 단다(펼침 상태는 qid 별로 유지).
- 버튼 질문은 `질문 (버튼)` 라벨과 의도 이름(`추천 사냥터`, `다음 레벨 성장`)을 보인다.
- 상세 응답을 받기 전에는 `질문을 불러오는 중입니다.`, 받은 뒤에도 원문이 없으면 `이 질의는 원문이 저장되지 않았습니다.`, 상세 요청이 오류(500, 연결 끊김)로 끝나면 `질문을 불러오지 못했습니다. 잠시 뒤 다시 시도합니다.`(5초 뒤 다시 요청)를 보인다.
- 그 아래 큰 제목은 모델이 붙인 보고서 제목(`report.title`, 없으면 의도 이름)이고, `headline` 은 진행 기록 아래 한 줄 요약이다. 제목이 질문과 공백·문장부호를 빼고 같으면 제목을 생략한다. `질문과 함께 전달된 정보` 접힘에는 맥락 문장(`context`)만 남는다.
- 판단 로직은 `app.js` 의 `@pure-start question` 구간(`questionView`, `sameQuestion`)이고 `test_dashboard.py` 가 node 로 시험한다.

질의 상세와 `queries.jsonl`의 `timing`에는 선택 키가 더 있을 수 있다(`docs/11` 30절): `init_ms`, `result_ms`, `first_out_ms`, `msg_start_ms`, `msgs`, `mcp`, `mcp_failed`, `boot_stalled`, `usage`, `host_cpu_pct`, `exit`, `err_detail`. 화면은 모르는 키를 무시한다. `exit` 는 반환 뒤에 채워지는 중첩 dict 라서(`done=false` 인 동안은 값이 null), 같은 `qid` 가 `queries.jsonl` 에 두 줄 있으면 마지막 줄이 기준이다. `err_detail` 은 실패한 실행에만 있는 짧은 오류 상세(`tool:<도구 이름>` 등, `docs/11` 30.2)이고, 오류 코드 `err`(예: `isolation_violation`)와 함께 읽는다. 질의 ID 하나로 질의 기록(`GET /api/query/<qid>`), 서비스 로그(`질의 실패 <qid> <오류 코드> <오류 상세>` 줄), playground 화면(말풍선의 요청 번호)을 오갈 수 있다.
### 2.3 SSE (`/api/stream`)
`Content-Type: text/event-stream`, `Cache-Control: no-cache`. 연결 직후 최근 30건 요약을 `query` 이벤트로 보내고 `state`를 한 번 보낸다. 이후 실시간. 15초마다 `: keepalive` 주석 줄. 이벤트 `event:` 이름과 `data:`(JSON 한 줄):
| event | data |
|---|---|
| `state` | `/api/state`와 같은 객체. 5초마다 |
| `query` | 질의 요약(2.1). 접수, 상태 변화, 완료 때 |
| `stage` | `{qid, stage:"research|compose", tools:{...}, t}` |
| `answer` | 질의 상세(2.2) 전체. 완료 때 |
| `part` | `{qid, n, tier, ms, conf, cost_usd, lines, nlines, final, tiers_pending, t}` 답이 나올 때마다 |
| `progress` | `{qid, stage, label, n, ms, facts, steps, stall, stage_limits}` 진행 단계와 확인된 사실(docs/11 22.2) |
| `log` | `{t, level:"info|warn|error", msg}` 콘솔 한 줄. **질문 텍스트, 지역, 퀘스트, 캐릭터 정보는 넣지 않는다**(글자 수, 의도, 상태만) |
- 느린 클라이언트가 서버를 막지 않게 클라이언트별 큐(최대 200)를 두고 넘치면 가장 오래된 것을 버린다. 연결 끊김은 조용히 정리한다.

## 3. 개인정보와 보관
- 질의 상세 전체(보고서 본문, 맥락 문장 등)는 **메모리에만** 둔다(최근 200건). 서버를 끄면 사라지고, 끝난 질의의 화이트리스트 필드(질문 원문 포함)만 `queries.jsonl` 에 남는다(2.4). `--keep-history`를 주면 `data/ask/history.jsonl`에 질문, 컨텍스트, report를 추가한다(기본 꺼짐, git 제외).
- 대시보드는 본인 PC의 127.0.0.1에서만 접근된다. 캐릭터명, sid(전체)는 어디에도 표시하지 않는다(sid는 앞 6자만).
- 응답 헤더: `Content-Security-Policy: default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; font-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `Cache-Control: no-store`(API).
- 화면은 **`textContent`만 사용**한다(`innerHTML`, `eval`, 인라인 스크립트/스타일 금지). 모델이 쓴 문자열과 웹에서 온 문자열은 신뢰하지 않는다. 출처 링크는 `http(s)`만, `rel="noopener noreferrer" target="_blank"`.

## 4. 화면 사양
한국어. 라이트/다크 자동 + 수동 전환. 보기마다 팝업 창으로 따로 열 수 있다. 글꼴은 `css/assets/fonts/` 의 자체 호스팅 woff2 이고 외부 폰트·CDN 은 쓰지 않는다.
### 4.1 보기(view) = URL의 `?view=` 값. 창마다 독립 SSE 연결
| view | 내용 |
|---|---|
| `report` | 탭 이름 `질문 상세`. **확장 최종 정리**. 최신 질의를 자동으로 따라가고(상단 토글 `새 질문 자동 표시`), 이력에서 고르면 고정. 본문은 4.2 |
| `console` | 탭 이름 `콘솔`. `log` 이벤트를 시간순 스트림으로. 레벨 색상, 자동 스크롤(위로 올리면 일시정지), 지우기 버튼, 접수·단계·완료 한 줄씩 |
| `queries` | 탭 이름 `질문 이력`. 이력 표(시각, 질문 유형, 지역/레벨, 상태, 신뢰도, 비용, 시간, 저장된 답 여부, 한 줄 요약). 행 클릭 시 `report` 보기로 이동(같은 창이면 선택, `새 창` 버튼이면 `?view=report&qid=...`) |
| `stats` | 탭 이름 `통계`. 오늘 비용, 질의 수, 캐시 적중률, 평균·p95 응답 시간, 의도별 건수, 슬롯 진행(`남음` 표시는 서버가 주는 값이 있을 때만). 간단한 막대/스파크라인(SVG, 직접 그림) |
| `memory` | 탭 이름 `메모리`. 플레이어 상태(프로필 카테고리), 전체 메모리, 대화 메모리 세 탭. `?tab=state|notes|threads`. API 는 2절의 `/api/profile*`, `/api/thread*`(docs/11 17·26절) |
| `persona` | 탭 이름 `페르소나`. 호칭·말투 설정(`/api/persona`, docs/11 38절). 격자에는 없고 단독 보기만 있다 |
| `providers` | 탭 이름 `모델 선택`. 경로 행 넷(Claude · 구독 로그인, Claude · 로컬 CLI, Gemini · Antigravity, OpenAI · Codex)이 상태와 무관하게 늘 보이고, 행마다 질문에 쓸 경로 라디오(연동이 끝난 경로만 켜짐), `로그인`·연결 확인 버튼, `⋯` 메뉴(재인증·연결 해제), 경로별 모델(개발 모드가 켜졌을 때만 단계·추론 깊이를 고르고, 꺼짐이면 지금 적용되는 값이 읽기 전용 문구로만 보인다), 상태와 고를 수 없는 이유, 위험·외부 전송 고지 대화상자. 격자에는 없고 단독 보기만 있다. 서비스 첫 실행에는 가드가 이 보기로 보낸다(`?view=providers&from=setup`). `dashboard/providers.js` 가 `WaskDash.registerView` 로 등록한다(4.1 아래) |
| (없음) | **대시보드**: `report`, `queries`, `console`, `stats`, `memory` 를 한 화면에 반응형 격자로. 각 패널 제목에 `새 창으로 열기` 버튼(`window.open(url, '_blank', 'popup,width=520,height=720')`) |
- 상단 바에 게임 연결 상태(애드온↔서비스, `addon` 요약과 `game.connected`로 `게임 연결됨` | `게임 세션 있음 · 마지막 신호 …` | `게임 신호 없음`), 서버 시간, 진행 중 질의 수. 서비스↔대시보드 연결 배지는 없다(대시보드는 서비스가 내보내는 화면이다). SSE 끊김 시에는 자동 재연결만 한다. `connect.ready=false` 이면 `모델 선택 필요` 배지(누르면 `providers` 보기)가 붙는다.
- **보기 등록부.** `app.js` 가 `window.WaskDash = Object.freeze({registerView, writeFetch, onSse, dev})` 를 노출하고(`dev` 는 아래 하단 줄의 개발 모드 스위치: `isOn()`·`set(on)`·`toggle()`·`subscribe(fn)`)(`createRegistry`, `makeWriteFetch`), 별도 파일의 보기는 `WaskDash.registerView('<id>', mount)` 로 등록한다. 보기 파일은 자기 `EventSource` 를 열지 않고 `onSse` 를 쓰며, 쓰기 요청은 `writeFetch` 가 토큰을 붙인다. 현재 등록하는 보기는 `providers` 하나다. `/api/playground*` 와 `playground` 보기는 없다(docs/36f 는 설계).
- **하단 줄(모든 보기).** `index.html` 의 `<footer class="foot">` 가 본문 아래에 늘 있다: ① 서비스 버전(`GET /api/state` 의 `version`, 받기 전에는 `버전 확인 중`), ② 문의 메일 `whyj.park@gmail.com`(`mailto:` 링크, `app.js` 의 상수 `CONTACT_EMAIL` 한 곳), ③ 개발 모드 전환 버튼(`개발 모드: 꺼짐`/`개발 모드: 켜짐`, `aria-pressed`, 켜짐이면 옆에 `개발 모드` 배지). 높이는 `--foot-h`(34px)이고 본문 최소 높이가 그만큼 줄어 짧은 보기도 한 화면에 들어온다. `check_layout_stability.py` 는 하단 줄의 x/폭/높이가 보기마다 같은지와 본문 틀이 하단 줄을 덮지 않는지를 본다.
- **개발 모드(UI 스위치).** 브라우저별 `localStorage` 키 `wask.devmode`(`'1'` 이면 켜짐, 기본 꺼짐)다. 꺼짐이면 모델 선택 보기와 playground 에 모델 단계·추론 깊이를 고르는 컨트롤이 그려지지 않는다(게임 안 와스크 창의 사용량 줄 팝업은 이 스위치와 무관하게 구독만 고르고 모델 단계는 읽기 전용으로 보인다: 단계 변경은 개발 모드의 대시보드에서만 된다. 36i. "적용 …" 줄 툴팁이 그 사실을 한 줄로 안내한다). 경로 선택·로그인은 그대로이고, 지금 적용되는 모델·깊이는 서버가 푼 이름(`resolved`)을 읽기 전용 문구(예: `예시 모델 (light) · 낮음`)로 보인다. 꺼짐에서는 화면에 남은 모델·깊이 선택을 쓰지 않고(`/api/providers/select` 는 서비스가 기억한 값으로, playground 요청은 `options.model`·`options.effort` 없이) 보낸다. **서비스 API 는 바뀌지 않았다.** 이 스위치는 화면 한정이며 보안 경계가 아니다(API 를 직접 부르면 모델·깊이를 지정할 수 있다). 서비스 쪽 개발 수집기(`wask_dev`, 개발 실행기로 띄운 서비스에만 붙는다. `docs/11` 53절)와 별개다. 다른 탭에서 바꾸면 `storage` 이벤트로 따라간다.
- **첫 실행 가드.** `app.js` 의 `start()` 가 `bootstrap()` 앞에서 `guardSetup()` 을 부르고, `GET /api/providers` 의 `setup.needed` 가 참이면 `?view=providers&from=setup[&back=<보기>]` 로 옮긴다(docs/36e 5.2). 모델 선택 보기는 연결된 경로가 하나도 없으면 3단계 `시작 안내` 카드를 보이고(닫기, 안내 줄의 `시작 안내 보기` 로 다시 열기, 개발 모드와 무관, docs/36e 5.2a), 게임 안 안내는 docs/11 49절이다.
### 4.2 확장 최종 정리 카드(`report` 보기)
위에서 아래로:
1. **헤더**: `report.title`(없으면 의도에 따른 기본 제목), 버튼들(의도, 신뢰도 high/mid/low 색상, `캐시`, 비용, 소요 시간, 지역·레벨·직업).
2. **핵심 한 줄**: `report.headline`을 크게.
3. **게임으로 전달한 요약**: `lines`를 "인게임 표시" 박스로(게임 화면처럼 보이는 스타일, 줄 번호). 확장 정리와 구분되게.
4. **섹션 카드들**: `sections[]`마다 소제목과 항목 목록. 항목이 많으면 두 열.
5. **표**: `table`이 있으면 가로 스크롤 가능한 표(지역 비교 등).
6. **주의점**: `caveats[]`는 호박색 경고 상자. `conf==="low"`이면 상단에도 "근거가 약합니다" 배너.
7. **출처**: `sources[]`를 도메인 버튼 + 제목 링크로.
8. **진행 단계 막대**(접수 → 조사 중 → 답변 작성 중 → 완료)와 경과 시간, 도구 호출 횟수 버튼. 진행 중이면 이 막대가 위에 크게, 완료되면 작게 접힘.
9. 질문 원문은 카드 맨 위 `질문` 블록(2.2). 맨 아래 접힌 `질문과 함께 전달된 정보` 섹션에는 `context` 문장만 있다. 기본 접힘.
- 상태별: 대기 중(질의 없음) 안내 문구, 진행 중, 오류(`err` 한국어 번역: timeout, budget, bad_query, claude CLI not found, daily_budget 등).

## 4.3 아이콘 (fileID)
로컬 DB(QuestieDB, wago DB2)로 해석한 엔티티는 `ic`(아이콘 fileID)만 있고 wowdb 경로 `ip`가 없다. 화면과 서버는 다음 규칙을 따른다.
- **화면 선택 순서**(기술 `s`, 아이템 `i`만): `ip`가 있으면 `/api/icon?p=<ip>`(기존 wowdb 프록시), 없고 `ic`가 정수 1~10,000,000이면 `/api/icon?f=<ic>`, 메모리 보기의 장비/기술 표는 엔티티가 없으면 `/api/icon?i=<itemID>`/`?s=<spellID>`(서버가 로컬 DB로 fileID를 찾는다). 퀘스트·NPC·지도는 요청하지 않고 CSS 기호를 유지한다.
- **요청 절제**: 화면에 보이는 상자만(IntersectionObserver, 여백 64px) 동시 2개까지 순서대로 요청한다. 주소별 결과를 기억해 다시 그릴 때 재요청하지 않는다. `?f=/?i=/?s=` 실패는 8초 뒤 한 번만 다시 시도하고(서버가 받는 중일 수 있음) 그래도 실패하면 자리표시 글자. `?p=`는 재시도하지 않는다.
- **서버 `GET /api/icon`**: 쿼리 키는 `p`, `f`, `i`, `s` 중 정확히 하나, 값 하나(아니면 400). `f/i/s` 값은 `^[1-9][0-9]{0,7}$`이고 10,000,000 이하(아니면 400). Host 검사(421), GET 전용(405), CSP는 기존과 같다. 성공 `200 image/png`, `Cache-Control: max-age=31536000, immutable`. 실패·대기 초과·fileID 없음은 `404`(`no-store`).
- **저장소 `tools/wowf_ask/wask/iconstore.py`**: 디스크 캐시 `data/ask/icons/f<fileID>.png`(영구, 있으면 네트워크 없음). 없으면 `https://wago.tools/api/casc/<fileID>?version=1.60.1.71139`(계약 19.6 조건 준용: 허용된 `/api/` 경로, UA `wowf-db/1.0 (personal use)`, 순차, 간격 ≥ 1.25초, 같은 호스트 리다이렉트만, 응답 512KB 상한, `BLP2`/PNG 매직 검사). 작업자 스레드 하나가 직렬 큐(최대 64건, 같은 fileID는 합침)로 처리하고, HTTP 스레드는 최대 10초만 기다린다(초과는 실패가 아니며 받기는 계속되어 디스크에 남는다). 실패는 10분 음성 캐시.
- **BLP → PNG**: Pillow가 있으면 Pillow, 없으면 `iconstore_blp.py`(순수 파이썬 BLP2: 팔레트+알파 0/1/4/8, DXT1/3/5, BGRA). 두 경로는 RGB565 확장 방식 차이로 채널당 최대 7 다르다. JPEG BLP는 지원하지 않는다(실패 → 음성 캐시).
- **옵션** `wask serve --no-icon-fetch`: 네트워크 없이 디스크 캐시만.
- **프리페치 없음**. 선택 기능 `python -X utf8 -m wask.iconstore warm --from-profile <pid> [--max 60] [--dry-run]`은 사용자가 실행할 때만 장비/가방/기술 아이콘을 순차로 받는다.
- **고지**: 아이콘 이미지 권리는 Blizzard Entertainment에 있다. 개인 PC 로컬 캐시이며 배포·커밋하지 않는다(`data/ask/`는 gitignore). `[관찰]` `/api/casc` 응답은 `application/octet-stream` BLP2(64x64 DXT1, 3,916바이트)였다. `/apis/` 문서는 JS로 그려지는 페이지라 인자 목록과 PNG 변환 옵션 유무는 `[미검증]`(문서 번들 `/build/` 경로는 robots 비허용이라 받지 않았다).

## 4.4 NPC 종류 아이콘 (docs/11 33절)
- 엔티티 `k="g"` 는 선택 필드 `nk`(boss, flight, inn, bank, trainer, vendor), `cl`(등급 1~4), `lv`/`lx`, `sub`(직책), `dg`/`dk`(소속 던전, 레이드), `loc="entrance"`(좌표가 던전 입구)를 가질 수 있다. 모두 선택이며 모르는 `nk` 는 일반 NPC 로 그린다. 화면은 값을 문자열로만 쓰고(`textContent`) 종류 이름은 고정 표(`NPC_KIND`)에서만 꺼낸다.
- **아이콘**: NPC 상자는 `ic ic-<크기> ic-g ic-npc ic-npc-<nk|npc>` 클래스의 빈 `span` 이고, `::before` 가 `css/assets/ic-npc*.svg`(12x12 픽셀, 직접 그림) 마스크를 `--npc-c` 색으로 칠한다. 색은 테마와 무관한 고정 밝은 값(일반 `#ffb070`, 보스 `#ff8a7a`)이다. `.ic` 상자 바탕이 라이트 테마에서도 어두운 `#1a1610` 이라 테마 토큰은 라이트에서 대비가 2.9:1, 2.2:1 로 낮고, 고정 값은 바탕 대비 10.0:1, 7.9:1 이다. 이모지 아이콘, Blizzard 에셋은 쓰지 않는다. 에셋은 `/static/assets/` 한 단계만 서빙한다(기존 규칙).
- **적용 자리**(모두 `iconBox` 한 곳): 본문 인라인 참조, 제목과 핵심 한 줄(compact), 인게임 상자(game), 참조 목록, 확인된 사실의 배지. `ip` 이미지가 없을 때의 NPC 폴백이 이 아이콘이다(글자 상자 없음).
- **참조 목록**: 값 칸 = `보스`, `Lv N`(범위는 `Lv a-b`), 등급, `<직책>`, `던전 이름`(레이드는 `레이드 이름`). 위치 칸 = 좌표가 던전 입구면 `입구 지역 (x, y)`. 마우스 올림(`title`)은 같은 정보를 줄바꿈으로 보인다.
- `dev_mock.py` 의 긴 답변 샘플에 던전 보스(`g:3671`), 비행 조련사(`g:352`), 여관주인(`g:295`)이 있다.

## 4.5 진영/종족 색
상단 바 오른쪽에 두 조작이 떨어져 있다. 혼동이 없도록 이름과 모양을 나눈다.
- **라이트/다크: 아이콘 버튼 하나**(`#mode`, 해/달 SVG). 지금 보이는 모드를 아이콘으로 보인다(다크는 달, 라이트는 해). `aria-label` 과 `title` 은 눌렀을 때 가는 쪽과 지금 상태를 함께 말한다(`라이트 모드로 전환 (시스템 설정을 따름)`, `다크 모드로 전환 (라이트로 고정)`, `라이트 모드로 전환 (다크로 고정)`). 누르면 반대 모드가 된다. 저장값 `wowf-theme` 은 `auto|light|dark` 이고 처음에는 `auto`(시스템 설정을 따름, 아이콘도 시스템 설정을 따라간다)이다. 눌러서 가는 쪽이 시스템 설정과 같으면 `auto` 로 돌아가 시스템 설정을 다시 따른다. 그래서 시스템 설정과 같은 모드로 고정하는 상태는 없다(그 모드가 곧 자동이며, 라벨의 상태 문구로 구분해 보인다).
- **색 테마: `테마` 라벨의 세그먼트 3개**(`#faction`, `role="radiogroup"`, `aria-labelledby` 가 `테마` 라벨). 순서는 `자동 | 호드 | 얼라이언스` 이고 정확히 셋이다(항목은 `COLOR_CHOICES` 가 정한다). 고른 항목은 `aria-checked="true"` 와 금색(호드는 구리색) 면으로 보이고, `자동` 항목은 자동이 실제로 고를 진영을 같이 보인다(`자동 (호드)`, `자동 (얼라이언스)`). 이 진영은 지금 적용된 진영이 아니라 항상 자동 판별 결과(`resolveColor('auto')`)이므로, 호드를 직접 골라 둔 상태에서도 자동 항목은 자동이 고를 쪽을 보인다. 접근 가능한 이름은 보이는 글자 그대로이고 `aria-label` 을 따로 두지 않는다. `자동` 항목 폭은 116px 로 고정이라(`자동 (얼라이언스)` 글자 약 110px 와 안쪽 여백이 들어가는 크기) 해석 결과가 바뀌어도 상태 영역이 움직이지 않는다. 키보드는 Tab 으로 고른 항목에만 멈추고(roving tabindex), 방향키(좌우 상하)는 이웃 항목을 고르며 포커스를 옮기고(처음과 끝은 이어짐), `Home`/`End` 는 양 끝, `Enter`/`Space` 는 누른 항목을 고른다. 선택값은 브라우저 `localStorage` 의 `wowf-faction` 에 `auto|alliance|horde` 로 둔다. 모든 접근은 try/catch 이고 저장하지 못해도 이번 창에는 적용된다.
- **속성(서로 독립)**: `<html data-faction="alliance|horde" data-race="orc|…">`. `data-faction` 은 항상 달고 CSS(`faction-horde.css`)는 `horde` 만 정의한다(`alliance` 와 속성 없음은 `wow.css` 그대로이므로 기본 동작은 바뀌지 않는다). `data-race` 는 종족을 아는 자동 모드에서만 달며 이 속성에 거는 CSS 는 없다. 진영 CSS 와 종족 CSS 는 서로의 속성을 건드리지 않는다.
- **깜빡임 없음**: 속성은 `app.js` 맨 위에서 적용한다(`<script blocking="render">`, CSP 때문에 인라인 스크립트는 못 쓰므로 이 방식이 기존 테마 초기화와 같다). `faction-horde.css` 는 항상 링크하며(약 15KB, 질감과 모서리는 data URI 라 외부 요청 없음, CSP `style-src 'self'`, `img-src data:` 호환), 규칙이 전부 `[data-faction="horde"]` 안이라 속성이 없으면 아무것도 걸리지 않는다.
- **로고와 파비콘**: 같은 시점에 `.brand-logo` 의 `src` 와 `<link rel="icon">` 의 `href` 를 `wask-icon.svg` 또는 `wask-icon-horde.svg` 로 바꾼다(속성별 CSS 가 아니라 JS 한 곳).
- **자동 판별 순서**: 유저 캐릭터의 종족 -> 진영 -> 얼라이언스. 판별 지점은 `app.js` 의 `resolveRaceTheme(detail)` 한 함수다(알려진 종족 토큰 8개 -> 진영 표 `RACE_FACTION`, 모르면 null).
- **자료 위치 `[관찰]`(코드 확인)**: 종족과 진영은 **질문 상세**(`GET /api/query/<qid>` 와 SSE `answer`)의 `race`(애드온이 보낸 raceFile 토큰: `Human`, `NightElf`, `Scourge` …)와 `faction`(`Alliance`/`Horde`/`Neutral`)에만 있다(`service.py` 의 `DETAIL_KEYS`). `/api/state` 와 `/api/queries` 요약에는 없다. 그래서 새 서버 필드 없이, 화면이 이미 받는 질문 상세에서 읽는다. 자동일 때 화면은 시작하면서 가장 최근에 끝난 질문의 상세를 한 번 읽고(기존 읽기 전용 GET), 이후 `answer` 이벤트를 받을 때마다 갱신한다. 질문이 아직 없으면 얼라이언스 색이다. `state` 에는 캐릭터 종족이 없어서 첫 질문 전에는 얼라이언스 색이다.
- **갱신 시점**: 자동 판별 값은 SSE `answer` 이벤트와 시작할 때 가장 최근에 끝난 질문 조회, 이 두 곳에서만 바뀐다. 사용자가 연 오래된 질문 상세나 이력 프리패치는 값을 바꾸지 않는다(응답 도착 순서에 따라 색이 뒤바뀌는 것을 막는다, 시험이 고정). 시작 조회는 SSE 로 이미 정해진 값을 덮지 않는다. 한 계정에 두 진영 캐릭터가 있으면 자동 모드는 마지막 `answer` 마다 색이 바뀐다(가장 최근 질문의 캐릭터를 따르는 것이 의도).
- **종족 표**: `Human, Dwarf, NightElf, Gnome`(얼라이언스), `Orc, Scourge, Undead, Tauren, Troll`(호드). `Undead` 는 `Scourge` 의 별칭이며 `localdb.py`, `local_mcp.py` 의 `RACE_BITS` 와 같다. Skyborne 처럼 표에 없는 토큰은 종족 없음으로 보고 `faction` 으로 판별한다.
- **저장하는 값**: 선택값, 마지막에 본 진영(`wowf-faction-seen`), 마지막에 본 종족 토큰(`wowf-race-seen`, 소문자) 뿐이다. 캐릭터명, 질문, 맥락 문장은 저장하지 않는다. 수동으로 얼라이언스나 호드를 고르면 종족은 쓰지 않는다(`data-race` 없음).
- **인게임 아이콘은 진영 변형이 없다**: 게임 안 애드온 아이콘은 `dev/WowAsk/Media/wask-icon.tga`(64x64), `wask-icon-128.tga` 와 `WowAsk.toc` 의 `## IconTexture`, `dev/WowAsk/UI/Kit.lua` 의 `A.BRAND_ICON` 이고 모두 얼라이언스 색 하나다. `tools/brand/make_icons.py` 의 SVG 는 `pal` 인자로 팔레트(`ALLIANCE`, `HORDE`)를 받지만 TGA 를 그리는 `_render`(Pillow)는 색 상수가 `NAVY_*`, `GOLD*`, `CREAM` 로 고정이다. 호드 변형은 대시보드 SVG 에만 있다.
- **시험**: `test_dashboard.py` 의 `FactionThemeTests`: 테마 컨트롤 마크업(라디오 3개 순서, 아이콘 버튼, 글자 버튼 없음), 라이트/다크 저장 의미, 고른 항목 대비, HTML 에 속성 없음, 호드 CSS 의 모든 규칙이 호드 속성 안, 기본 로고, 토큰 누락(wow.css 의 색 토큰 중 의도적으로 안 덮는 목록 외 전부 덮음), 호드 CSS 에 외부 주소·`@import`·`@font-face` 없음과 data URI 만 사용, 자산 파일 존재, 호드 로고가 마스터와 같은 도형인지, 대비 4.5:1(글자)과 로고 가시성(3:1).

## 5. 테스트
- 서버 `test_dashboard.py`(unittest, 실제 `ThreadingHTTPServer`를 임시 포트로): `/api/state`, `/api/queries`, `/api/query/<qid>`, 404/405/421, 정적 경로 탈출 차단, 헤더(CSP 등), SSE(연결 시 스냅샷, 질의 흐름의 `query`/`stage`/`answer`/`log`, keepalive는 시간 주입으로), 느린 클라이언트 큐 상한, `log`에 질문 텍스트가 없는지, `--keep-history` 꺼짐 기본.
- 화면: `dev_mock.py`로 서버를 띄우고(정적 + 가짜 API/SSE, 사냥터/성장/자유 질문 샘플 report, 오류, low 신뢰도, 캐시 적중 포함) Playwright로 각 view 를 확인한다. 보기를 바꿔도 틀의 위치가 변하지 않는지는 `check_layout_stability.py` 가 본다(데스크톱 폭만). 스크린샷은 repo에 두지 않는다. 콘솔 오류 0(파비콘 404 제외)과 `innerHTML` 미사용은 grep으로 확인한다.

## 2.4 질의 ID와 리포트
- **질의 ID** = 요약·상세의 `qid` = `<스레드 코드>-<일련번호>`(예: `K7R4XQ-003`, 코드 6~7자, 형식·알파벳·발번은 docs/11 28절). 애드온이 Q 로 보낸 `qid` 그대로이고, 질의 기록·비용 기록·로그도 같은 값이다. 대시보드 질문 상세 머리와 이력 표 시각 칸에 `ID …` 버튼으로 보이고, 누르면 복사된다. 스레드 코드는 기본 색, 일련번호는 보조 색으로 나눠 같은 대화의 질의를 묶어 보기 쉽게 한다(`qidParts`, `.qid-code`/`.qid-seq`). 게임 답변창 말풍선 아래 줄(`신뢰도 · … · ID K7R4XQ-003`)과 오류 말풍선 아래 줄(`ID K7R4XQ-003`)에도 같은 ID가 나온다. 대화 식별자(`/api/thread/<tid>` 의 `tid`)는 질의 ID 앞의 스레드 코드와 같다.
- **조회**: 입력을 대문자로 맞춰 같은 ID 하나를 찾는다. 모양(`^[A-Z0-9]{6,7}-\d{3,9}$`)이 아니면 리포트는 400이다. 주소의 `?qid=` 는 적힌 그대로 서버에 묻고, 서버가 돌려준 `qid` 로 선택을 맞춘다.
- **같은 ID 가 다시 올 때**: docs/11 28.4. 끝난 질의와 같은 ID 가 오면 레코드를 새 것으로 덮어쓴다. 화면은 같은 ID 가 다른 `t_recv` 로 오면 그 ID 의 답·진행·상세를 비운다(`isNewRun`, `resetQid`).
- **상세 추가 필드**: `race`, `faction`, `log`(이 ID가 든 서비스 로그 줄, 최대 40), `restored`(재시작 전 기록), `rpc_n`.
- **영구 기록**: 서비스는 끝난 질의를 `data/ask/queries.jsonl`(gitignore)에 최근 200건 남기고(기간 제한 없음, 줄 수가 400을 넘으면 최근 200건으로 다시 씀, 한 줄 32KB 이하) 시작할 때 다시 읽는다. 화이트리스트 필드만 쓴다. 질문 원문(`question`, 200자 이하)은 쓴다(사용자 결정: 데이터는 이 PC 로컬에만 저장하고, 게임 데이터의 LLM 질의는 동의한 것으로 간주한다). 맥락 문장(좌표 포함), 게임 호출 결과, 근거 문장, 사실 본문, 보고서 본문은 쓰지 않는다. `--no-query-records`로 끈다. 스레드 삭제·`--forget`·`nomem` 은 이 파일을 지우지 않는다(2.2).
- **리포트 모양**: `{id, restored, status, intent, conf, cached, err, t_recv_utc, t_done_utc, ms, question:{has_text, chars, text(레코드에 있을 때, 없으면 null), turn, history_turns}, context:{race, faction, class, level, zone}, plan, marks, timing, stages, tier_runs, ttfa_ms, ttff_ms, tools, calls, progress_log, lines, headline, answers, grounding(수치 요약), cost:{usd, rows(costs.jsonl)}, cache:{hit, key_hash, stale_rejected_service_total}, problems:{err, failed_calls, unfinished_calls, failed_tier_runs, stall_events, rpc_denied, contradicted, demoted, salvaged, link_conflict}, rpc_calls, log, repro}`. 좌표, 하위 지역, 캐릭터 이름, sid 8자 원문은 넣지 않는다. 질의 ID의 스레드 코드는 대화마다 만드는 무작위 값이고 계정·sid 와 무관하다. `costs.jsonl` 에도 sid 는 없다(docs/11 7절). `stale_rejected`는 서비스 전체 누계다(질의별 값 없음).
- CLI: `python -X utf8 -m wask.report <ID> [--full] [--json] [--offline]`. 서비스(`--port`, 기본은 상태 파일 `service.json` 의 포트)에 먼저 묻고, 응답이 없으면 `data/ask/queries.jsonl`과 `costs.jsonl`을 읽는다.

## 2.5 쓰기 요청의 보안 조건 (docs/22 5.2 W1~W7)
쓰기 경로는 표 한 곳(`dashboard_server.WRITE_ROUTES`)과 확장 모듈 목록(`API_EXTENSIONS`, 현재 `[connect_api]`)에 있고, 요청은 아래 순서로 판정한다. 본문을 읽기 전의 거부는 연결을 닫는다(`Connection: close`). 닫기 전에 선언된 본문(64KiB 이하)을 연결 전체 1초 마감 안에서 읽어 버려(한 바이트씩 천천히 보내도 마감을 넘기지 못한다), 클라이언트가 응답 대신 연결 끊김을 보지 않게 한다. 요청을 읽는 소켓에는 30초 제한이 있고, 본문을 약속한 길이만큼 보내지 않고 멈춘 연결은 감사에 `read_timeout` 으로 남기고 응답 없이 닫는다. 판정 코드는 `wask/write_guard.py`, 응답에는 CORS 헤더(`Access-Control-*`)가 어디에도 없다.

| 순서 | 조건 | 어기면 |
|---|---|---|
| W2 | `Host` 가 `127.0.0.1:<포트>` 또는 `localhost:<포트>`(모든 메서드, GET 포함) | 421 |
| W1 | 경로·메서드가 쓰기 표에 있어야 한다. 쓰기 표는 `/api/persona` PUT·DELETE, `/api/settings` PUT 과 확장 모듈의 `write_route(path, method)` 가 돌려주는 경로(연결 계층의 `/api/providers*` POST). 쿼리 문자열이 붙으면 거부. `OPTIONS`·`HEAD`·`TRACE`·`PATCH`·`CONNECT` 는 어디서나 | 405(`Allow`) |
| W3 | `Origin` 이 정확히 하나이고 `http://127.0.0.1:<포트>` 또는 `http://localhost:<포트>` 와 글자 그대로 같다. 없음, `null`, 포트 없음, `https`, 끝 `/`, 둘 이상은 모두 거부 | 403 `forbidden_origin` |
| W4 | `Sec-Fetch-Site` 가 있으면 `same-origin` 하나뿐. 없으면 통과(브라우저가 아닌 클라이언트) | 403 `forbidden_fetch_site` |
| W5 | `X-Wowf-Token` 이 정확히 하나이고 서버 토큰과 같다(상수 시간 비교). 토큰은 서버 객체 하나당 `secrets.token_urlsafe(32)`(256비트)이고 메모리에만 있다. 재시작하면 바뀐다 | 403 `bad_token` |
| 본문 | `Transfer-Encoding` 이 있으면 거부. `Content-Length` 가 숫자가 아니거나 음수면 거부 | 400 `transfer_encoding`, `bad_length` |
| W6 | PUT 은 `Content-Type: application/json`(매개변수 허용), `Content-Length` 필수, 본문 16KB 이하(`/api/persona` 는 1024바이트). DELETE 는 본문이 없어야 한다 | 415 `unsupported_media_type`, 411 `length_required`, 413 `body_too_large`, 400 `no_body_expected` |
| W7 | 인증을 통과한 쓰기 요청을 전역 분당 60회로 센다 `[추정]`(거부된 요청은 세지 않는다). 경로별 규칙은 `check_rate(키, (횟수, 초))` 로 붙인다 | 429 `rate_limited` + `Retry-After` |
| 형식 | 본문이 JSON 이 아니면 400. 이후는 각 경로의 검사 | 400 |

오류 본문은 `{"error": "<코드>", "message": "<한국어 한 줄>"}` 이고 요청 값을 되풀이하지 않는다(`/api/persona` 의 기존 거부 코드는 docs/11 38절 그대로).

- **토큰 받기.** `GET /api/csrf` 는 `Sec-Fetch-Site: same-origin` 이 정확히 하나일 때만 `{"schema": 1, "token": "…"}` 를 준다(`Cache-Control: no-store`). 헤더가 없거나 다른 값이면 403 이다(주소창에서 직접 열면 `none` 이라 거부된다). 브라우저는 이 헤더를 페이지 스크립트가 바꿀 수 없다. 대시보드(`app.js` 의 `writeFetch`)는 첫 쓰기 때 토큰을 받아 메모리에만 두고, 403 `bad_token` 을 받으면(서비스를 다시 띄워 토큰이 바뀐 경우) 한 번만 새로 받아 다시 보낸다. 브라우저는 같은 출처의 PUT·DELETE 에 `Origin` 을 자동으로 붙인다.
- **`PUT /api/settings`.** 본문은 설정 문서와 `rev`(필수). 현재 `rev` 와 다르면 409 `rev_conflict`(응답에 현재 `rev`), 값이 틀리면 422 `invalid`(`field`, `reason` 만, 받은 값 없음), 저장하지 못하면 500 `settings_save_failed`(기존 값 유지). 성공하면 200 과 저장된 문서(`rev` 1 증가, `updated_at` 은 서버가 정한다). 문서의 검사는 `wask/settings_store.py` 의 머리말과 같다: `default_provider` 는 `claude`·`codex`·`gemini`, `tiers.deep|salvage|verify` 는 `{provider, model}` 또는 `{same_as_deep: true}`(salvage·verify), `fallback.enabled` 는 `false` 만, `limits` 는 숫자 또는 `null`, `ack` 는 바꿀 수 없고, 알 수 없는 최상위 키는 저장된 값과 같을 때만 받으며 보내지 않으면 유지한다. 제공자·모델이 실제로 쓸 수 있는지, 고지 동의, 기본 제공자 자격, CLI 옵션 고정은 이 경로가 판단하지 않는다(제공자 계층).
- **감사 로그.** 경로가 정해진 모든 쓰기 요청(성공과 거부, 속도 제한 포함)을 `ask/audit.jsonl` 에 한 줄씩 남긴다: `ts`, `req_id`, `action`(`persona_put`, `persona_delete`, `settings_put`, `provider_select`, `provider_check`, `provider_login`, `provider_login_code`, `provider_login_cancel`, `provider_logout`, `provider_ack`), `result`(`ok` 또는 오류 코드), `rev`(설정), `changed_keys`(바뀐 키 이름만, `tiers.deep` 꼴), `provider`(연결 계층의 쓰기에서 Route id). 값, 헤더, 토큰은 기록하지 않는다. 필드는 정규식으로 걸러 받는다. 파일이 1MiB 를 넘으면 `.1` 로 옮긴다. 90일 `[추정]` 보다 오래된 줄은 시작할 때, 옮길 때(옮겨진 `.1` 포함), 마지막 정리 뒤 하루가 지난 뒤 처음 쓸 때 지운다. 인증을 통과한 요청은 모두 한 줄씩 남고, 인증 전 거부(W3~W5)는 (action, 코드)별로 60초 창의 첫 건만 남기고 나머지는 세어 창이 끝난 뒤 `count` 를 단 요약 한 줄로 남긴다(`GET /api/audit` 도 창이 끝난 묶음을 먼저 기록한다). 묶음 창이 끝나기 전에 서비스가 멈추면 그 창에서 센 건수의 요약 줄은 기록되지 않는다(첫 건의 한 줄만 남는다). 묶음 표는 64개 항목까지이고 가득 차면 요약을 먼저 쓰고 비운다.
- **확장 모듈의 쓰기.** 확장 모듈은 `write_route(path, method)` 로 `(action, kind, max_body, rate_rule)` 4튜플(없으면 `None`)을 돌려주고 `handle(handler, method, path, body, req_id) -> bool` 로 처리한다. `rate_rule` 은 `None` 또는 `(횟수, 초, 속도 키)` 이고 속도 키가 없으면 `action` 으로 센다(Route 별 한도는 세 번째 값에 Route id 를 넣는다). `methods_for(path)`·`available(server)` 는 없어도 되는 선택 함수다. 경로를 돌려주는 확장 모듈이 없으면 그 경로는 쓰기 표에 없는 것이라 405 다. 확장 모듈이 경로를 돌려줘도 `available(server)` 가 거짓이면(연결 계층이 붙지 않은 서버) 감사 전에 404 다. W1~W7 판정이 끝난 뒤에만 `handle` 이 불리고 거부는 `_deny`, 처리 결과의 감사는 `handler.finish_write` 가 남긴다. `handle` 이 `False` 를 돌려주면 404 로 끝낸다.
- **새 쓰기 경로를 더하는 법.** (확장 모듈이 아니라 서버 본체에 더할 때) (1) `WRITE_ROUTES` 에 `경로 → 메서드 → (action, "json"|"none", 본문 상한)` 한 줄(새 경로는 POST 나 PUT). (2) `Handler._w_<action>(body)` 를 `(상태 코드, 응답 객체, 감사 추가 필드)` 로 돌려주게 만든다. W2~W7 과 감사는 `_write` 가 이미 해 주므로 경로 쪽에서 되풀이하지 않는다. 경로별 속도 제한은 `check_rate` 에 `(횟수, 초)` 를 넘기는 한 줄이다(Route 별 `login` 분당 3회 `[추정]` 같은 것). 설정 키는 `settings_store.SECTIONS` 에 `Section(기본값, 검사)` 한 줄을 더하면 되고 `schema` 를 올리지 않는다(옛 파일은 기본값으로 읽히고, 옛 코드는 새 키를 보존한다). 서버 안에서 설정을 바꿀 때는 `SettingsStore.patch({...})`(rev 를 받지 않고 현재 rev + 1)를 쓴다.
- 시험: `test_write_security.py` 가 `testdata/security_cases.json`(메서드·헤더 조합과 기대 상태 코드)을 세 쓰기 경로에 모두 적용하고, 속도 제한·토큰·설정 저장소(원자적 쓰기, 쓰다 죽기, `rev` 경합)·감사 로그·`app.js` 의 쓰기 경로를 확인한다.
