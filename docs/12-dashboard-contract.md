# 12. 대시보드 계약: 백엔드 로컬 웹 콘솔

목적: 게임 밖에서 핑퐁을 눈으로 보고, **게임에 보낸 간결한 3줄과 별개로 확장된 최종 정리를 시각적으로** 읽는다. 처리 과정 전체를 보여 줄 필요는 없다(진행 단계 표시면 충분). 창을 여러 개 띄울 수 있어야 한다(콘솔 창, 정리 창, 이력 창 등).

## 0. 소유권
| 소유자 | 범위 |
|---|---|
| B (서버) | `tools/wowf_ask/dashboard_server.py`, `tools/wowf_ask/service.py` 연동(이벤트 버스, 레코드 저장), `--fake` 러너의 샘플 `report`, `test_dashboard.py` |
| D (화면) | `tools/wowf_ask/dashboard/**` : `index.html`, `app.js`, `style.css`, `dev_mock.py`(서버 없이 화면을 개발하는 가짜 API), `README.md` |
| 완성본 | `tools/wowf_ask/claude_runner.py`(수정 금지) |

게임 폴더에 쓰지 말 것. 커밋 금지. 테스트용 파이썬: `<VENV>\Scripts\python.exe`. 서버는 표준 라이브러리만(`http.server`), 화면은 프레임워크·CDN 없이 바닐라 JS/CSS.

## 1. 데이터: 질의 레코드
`claude_runner.ask(..., on_event=cb)`가 돌려주는 결과(이미 구현):
```
ok, lines[≤3], src, conf("high"|"mid"|"low"), report{title, headline, sections[{heading, items[]}], table{title, columns[], rows[[]]}, caveats[]}, sources[{title,url}], meta{total_cost_usd,duration_ms,num_turns,...}, key
```
- `lines`는 **게임 슬롯에 쓰는 내용 그대로**다. `report`, `sources`는 **게임으로 보내지 않는다**(슬롯 레코드에 넣지 않는다).
- 진행 이벤트(`on_event`): `{type:"init"|"tool_use"|"tool_result"|"text"|"thinking"|"result", ...}`. 화면에는 **단계**만 보여 준다: `접수`(queued) → `조사 중`(첫 `tool_use`부터, 도구별 호출 횟수 칩: `wowdb.search ×3`, `WebFetch ×2`) → `정리 중`(`tool_use` 이름이 `StructuredOutput`) → `완료`/`오류`. `tool_result`, `text`, `thinking` 내용은 화면에 보내지 않는다(횟수 카운트만 선택).
- 캐시 적중 시에도 저장된 `report`, `sources`를 그대로 보여 준다(캐시 엔트리에 포함해서 저장).

## 2. HTTP API (읽기 전용 GET만)
기본 `http://127.0.0.1:8777`. 옵션 `--dashboard-port N`, `--no-dashboard`. **127.0.0.1에만 바인딩**하고 `Host` 헤더가 `127.0.0.1:<port>` 또는 `localhost:<port>`가 아니면 421로 거부한다(DNS 리바인딩 방어). POST 등은 405.

| 경로 | 내용 |
|---|---|
| `/` | `dashboard/index.html` |
| `/static/app.js`, `/static/style.css` | 정적 파일(`dashboard/` 폴더에서만 서빙, 경로 탈출 금지) |
| `/api/state` | `{version, started_at, uptime_s, session:{sid6, build, slots_total, last_hello_t}, queue:{running, pending}, cost:{today_usd, total_usd, count}, cache:{entries, hits, misses}, log:{frames, pump_frames, last_frame_age_s}, game:{connected:bool}}` (`game.connected`는 최근 120초 안에 프레임이 있었는지) |
| `/api/queries?limit=50` | 최신순 요약 배열(2.1) |
| `/api/query/<qid>` | 상세 1건(2.2). 없으면 404 |
| `/api/query/<ID>/report` | 질의 ID 하나로 보는 디버깅 리포트(2.4). `?format=md`(텍스트, `&full=1`이면 전부). 없으면 404, 형식이 틀리면 400 |
| `/api/stream` | Server-Sent Events(2.3) |

### 2.1 질의 요약
```json
{"qid":"ab12cd34-3","n":3,"intent":"hunt","status":"queued|running|done|error","cached":false,"conf":"mid",
 "t_recv":1796200000.1,"t_done":1796200030.5,"ms":30400,"cost_usd":0.021,
 "lines":["...","..."],"headline":"...","zone":"엘윈 숲","level":12,"class":"HUNTER","has_text":false,"err":""}
```
### 2.2 질의 상세
요약에 더해:
```json
{"question":"사용자가 입력한 질문(ask일 때)","context":"종족 Human, 진영 Alliance, 직업 HUNTER, 레벨 12; 현재 위치 엘윈 숲 (41.2, 66.0); 경험치 30%",
 "report":{...}, "sources":[{"title":"","url":""}], "tools":{"wowdb.search":3,"WebFetch":2},
 "stages":[{"name":"queued","t":1.0},{"name":"research","t":1.8},{"name":"compose","t":24.0},{"name":"done","t":30.4}],
 "slots":{"start":7,"end":18,"written_t":1796200030.6},"key_hash":"a1b2c3d4e5"}
```
`stages[].t`는 `t_recv` 기준 경과 초.

질의 상세와 `queries.jsonl`의 `timing`에는 선택 키가 더 있을 수 있다(2026-12-04, `docs/11` 30절): `init_ms`, `result_ms`, `first_out_ms`, `msg_start_ms`, `msgs`, `mcp`, `mcp_failed`, `boot_stalled`, `usage`, `host_cpu_pct`, `exit`. 화면은 이 키를 아직 쓰지 않으므로 모르는 키는 무시한다. `exit` 는 반환 뒤에 채워지는 중첩 dict 라서(`done=false` 인 동안은 값이 null), 같은 `qid` 가 `queries.jsonl` 에 두 줄 있으면 마지막 줄이 기준이다. 대시보드 표시는 후속 작업이다.
### 2.3 SSE (`/api/stream`)
`Content-Type: text/event-stream`, `Cache-Control: no-cache`. 연결 직후 최근 30건 요약을 `query` 이벤트로 보내고 `state`를 한 번 보낸다. 이후 실시간. 15초마다 `: keepalive` 주석 줄. 이벤트 `event:` 이름과 `data:`(JSON 한 줄):
| event | data |
|---|---|
| `state` | `/api/state`와 같은 객체. 5초마다 |
| `query` | 질의 요약(2.1). 접수, 상태 변화, 완료 때 |
| `stage` | `{qid, stage:"research|compose", tools:{...}, t}` |
| `answer` | 질의 상세(2.2) 전체. 완료 때 |
| `log` | `{t, level:"info|warn|error", msg}` 콘솔 한 줄. **질문 텍스트, 지역, 퀘스트, 캐릭터 정보는 넣지 않는다**(글자 수, 의도, 상태만) |
- 느린 클라이언트가 서버를 막지 않게 클라이언트별 큐(최대 200)를 두고 넘치면 가장 오래된 것을 버린다. 연결 끊김은 조용히 정리한다.

## 3. 개인정보와 보관
- 질의 상세는 **메모리에만** 둔다(최근 200건 링 버퍼). 서버를 끄면 사라진다. `--keep-history`를 주면 `data/ask/history.jsonl`에 질문, 컨텍스트, report를 추가한다(기본 꺼짐, git 제외).
- 대시보드는 본인 PC의 127.0.0.1에서만 접근된다. 캐릭터명, sid(전체)는 어디에도 표시하지 않는다(sid는 앞 6자만).
- 응답 헤더: `Content-Security-Policy: default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `Cache-Control: no-store`(API).
- 화면은 **`textContent`만 사용**한다(`innerHTML`, `eval`, 인라인 스크립트/스타일 금지). 모델이 쓴 문자열과 웹에서 온 문자열은 신뢰하지 않는다. 출처 링크는 `http(s)`만, `rel="noopener noreferrer" target="_blank"`.

## 4. 화면 사양 (D)
한국어. 라이트/다크 자동 + 수동 전환. 최소 폭 360px에서도 깨지지 않게(작은 창을 여러 개 띄운다). 외부 폰트·CDN 금지(시스템 한글 폰트 스택).
### 4.1 보기(view) = URL의 `?view=` 값. 창마다 독립 SSE 연결
| view | 내용 |
|---|---|
| `report` | **확장 최종 정리**. 최신 질의를 자동으로 따라가고(상단 토글 `최신 따라가기`), 이력에서 고르면 고정. 본문은 4.2 |
| `console` | `log` 이벤트를 시간순 스트림으로. 레벨 색상, 자동 스크롤(위로 올리면 일시정지), 지우기 버튼, 접수·단계·완료 한 줄씩 |
| `queries` | 이력 표(시각, 의도, 지역/레벨, 상태, 신뢰도, 비용, 시간, 캐시 여부, headline). 행 클릭 시 `report` 보기로 이동(같은 창이면 선택, `새 창` 버튼이면 `?view=report&qid=...`) |
| `stats` | 오늘 비용, 질의 수, 캐시 적중률, 평균·p95 응답 시간, 의도별 건수, 슬롯 진행(`남음` 표시는 서버가 주는 값이 있을 때만). 간단한 막대/스파크라인(SVG, 직접 그림) |
| (없음) | **대시보드**: 위 네 개를 한 화면에 반응형 격자로. 각 패널 제목에 `새 창으로 열기` 버튼(`window.open(url, '_blank', 'popup,width=520,height=720')`) |
- 상단 바에 게임 연결 상태(`game.connected`), 서버 시간, 진행 중 질의 수. SSE 끊김 시 자동 재연결과 "연결 끊김" 배지.
### 4.2 확장 최종 정리 카드(`report` 보기)
위에서 아래로:
1. **헤더**: `report.title`(없으면 의도에 따른 기본 제목), 칩들(의도, 신뢰도 high/mid/low 색상, `캐시`, 비용, 소요 시간, 지역·레벨·직업).
2. **핵심 한 줄**: `report.headline`을 크게.
3. **게임으로 전달한 요약**: `lines`를 "인게임 표시" 박스로(게임 화면처럼 보이는 스타일, 줄 번호). 확장 정리와 구분되게.
4. **섹션 카드들**: `sections[]`마다 소제목과 항목 목록. 항목이 많으면 두 열.
5. **표**: `table`이 있으면 가로 스크롤 가능한 표(지역 비교 등).
6. **주의점**: `caveats[]`는 호박색 경고 상자. `conf==="low"`이면 상단에도 "근거가 약합니다" 배너.
7. **출처**: `sources[]`를 도메인 칩 + 제목 링크로.
8. **진행 단계 막대**(접수 → 조사 중 → 정리 중 → 완료)와 경과 시간, 도구 호출 횟수 칩. 진행 중이면 이 막대가 위에 크게, 완료되면 작게 접힘.
9. 질문(ask)과 컨텍스트: 접힌 `질문과 전달된 상태` 섹션(질문 텍스트, `context` 문장). 기본 접힘.
- 상태별: 대기 중(질의 없음) 안내 문구, 진행 중, 오류(`err` 한국어 번역: timeout, budget, bad_query, claude CLI not found, daily_budget 등).

## 4.3 아이콘 (fileID, 2026-12-03)
로컬 DB(QuestieDB, wago DB2)로 해석한 엔티티는 `ic`(아이콘 fileID)만 있고 wowdb 경로 `ip`가 없다. 화면과 서버는 다음 규칙을 따른다.
- **화면 선택 순서**(기술 `s`, 아이템 `i`만): `ip`가 있으면 `/api/icon?p=<ip>`(기존 wowdb 프록시), 없고 `ic`가 정수 1~10,000,000이면 `/api/icon?f=<ic>`, 메모리 보기의 장비/기술 표는 엔티티가 없으면 `/api/icon?i=<itemID>`/`?s=<spellID>`(서버가 로컬 DB로 fileID를 찾는다). 퀘스트·NPC·지도는 요청하지 않고 CSS 기호를 유지한다.
- **요청 절제**: 화면에 보이는 상자만(IntersectionObserver, 여백 64px) 동시 2개까지 순서대로 요청한다. 주소별 결과를 기억해 다시 그릴 때 재요청하지 않는다. `?f=/?i=/?s=` 실패는 8초 뒤 한 번만 다시 시도하고(서버가 받는 중일 수 있음) 그래도 실패하면 자리표시 글자. `?p=`는 재시도하지 않는다.
- **서버 `GET /api/icon`**: 쿼리 키는 `p`, `f`, `i`, `s` 중 정확히 하나, 값 하나(아니면 400). `f/i/s` 값은 `^[1-9][0-9]{0,7}$`이고 10,000,000 이하(아니면 400). Host 검사(421), GET 전용(405), CSP는 기존과 같다. 성공 `200 image/png`, `Cache-Control: max-age=31536000, immutable`. 실패·대기 초과·fileID 없음은 `404`(`no-store`).
- **저장소 `tools/wowf_ask/iconstore.py`**: 디스크 캐시 `data/ask/icons/f<fileID>.png`(영구, 있으면 네트워크 없음). 없으면 `https://wago.tools/api/casc/<fileID>?version=1.60.1.71139`(계약 19.6 조건 준용: 허용된 `/api/` 경로, UA `wowf-db/1.0 (personal use)`, 순차, 간격 ≥ 1.25초, 같은 호스트 리다이렉트만, 응답 512KB 상한, `BLP2`/PNG 매직 검사). 작업자 스레드 하나가 직렬 큐(최대 64건, 같은 fileID는 합침)로 처리하고, HTTP 스레드는 최대 10초만 기다린다(초과는 실패가 아니며 받기는 계속되어 디스크에 남는다). 실패는 10분 음성 캐시.
- **BLP → PNG**: Pillow가 있으면 Pillow, 없으면 `iconstore_blp.py`(순수 파이썬 BLP2: 팔레트+알파 0/1/4/8, DXT1/3/5, BGRA). 두 경로는 RGB565 확장 방식 차이로 채널당 최대 7 다르다. JPEG BLP는 지원하지 않는다(실패 → 음성 캐시).
- **옵션** `service.py --no-icon-fetch`: 네트워크 없이 디스크 캐시만.
- **프리페치 없음**. 선택 기능 `python -X utf8 tools/wowf_ask/iconstore.py warm --from-profile <pid> [--max 60] [--dry-run]`은 사용자가 실행할 때만 장비/가방/기술 아이콘을 순차로 받는다.
- **고지**: 아이콘 이미지 권리는 Blizzard Entertainment에 있다. 개인 PC 로컬 캐시이며 배포·커밋하지 않는다(`data/ask/`는 gitignore). `[관찰]` 2026-12-03 `/api/casc` 응답은 `application/octet-stream` BLP2(64x64 DXT1, 3,916바이트)였다. `/apis/` 문서는 JS로 그려지는 페이지라 인자 목록과 PNG 변환 옵션 유무는 `[미검증]`(문서 번들 `/build/` 경로는 robots 비허용이라 받지 않았다).

## 4.4 NPC 종류 아이콘 (docs/11 33절, 2026-12-04)
- 엔티티 `k="g"` 는 선택 필드 `nk`(boss, flight, inn, bank, trainer, vendor), `cl`(등급 1~4), `lv`/`lx`, `sub`(직책), `dg`/`dk`(소속 던전, 레이드), `loc="entrance"`(좌표가 던전 입구)를 가질 수 있다. 모두 선택이며 모르는 `nk` 는 일반 NPC 로 그린다. 화면은 값을 문자열로만 쓰고(`textContent`) 종류 이름은 고정 표(`NPC_KIND`)에서만 꺼낸다.
- **아이콘**: NPC 상자는 `ic ic-<크기> ic-g ic-npc ic-npc-<nk|npc>` 클래스의 빈 `span` 이고, `::before` 가 `assets/ic-npc*.svg`(12x12 픽셀, 직접 그림) 마스크를 `--npc-c` 색으로 칠한다. 색은 테마와 무관한 고정 밝은 값(일반 `#ffb070`, 보스 `#ff8a7a`)이다. `.ic` 상자 바탕이 라이트 테마에서도 어두운 `#1a1610` 이라 테마 토큰은 라이트에서 대비가 2.9:1, 2.2:1 로 낮고, 고정 값은 바탕 대비 10.0:1, 7.9:1 이다. 이모지 아이콘, Blizzard 에셋은 쓰지 않는다. 에셋은 `/static/assets/` 한 단계만 서빙한다(기존 규칙).
- **적용 자리**(모두 `iconBox` 한 곳): 본문 인라인 참조, 제목과 핵심 한 줄(compact), 인게임 상자(game), 참조 목록, 확인된 사실의 배지. `ip` 이미지가 없을 때의 NPC 폴백이 이 아이콘이다(글자 상자 없음).
- **참조 목록**: 값 칸 = `보스`, `Lv N`(범위는 `Lv a-b`), 등급, `<직책>`, `던전 이름`(레이드는 `레이드 이름`). 위치 칸 = 좌표가 던전 입구면 `입구 지역 (x, y)`. 마우스 올림(`title`)은 같은 정보를 줄바꿈으로 보인다.
- `dev_mock.py` 의 긴 답변 샘플에 던전 보스(`g:3671`), 비행 조련사(`g:352`), 여관주인(`g:295`)이 있다.

## 5. 테스트
- B: `test_dashboard.py`(unittest, 실제 `ThreadingHTTPServer`를 임시 포트로): `/api/state`, `/api/queries`, `/api/query/<qid>`, 404/405/421, 정적 경로 탈출 차단, 헤더(CSP 등), SSE(연결 시 스냅샷, 질의 흐름의 `query`/`stage`/`answer`/`log`, keepalive는 시간 주입으로), 느린 클라이언트 큐 상한, `log`에 질문 텍스트가 없는지, `--keep-history` 꺼짐 기본.
- D: `dev_mock.py`로 서버를 띄우고(정적 + 가짜 API/SSE, 사냥터/성장/자유 질문 샘플 report, 오류, low 신뢰도, 캐시 적중 포함) Playwright로 각 view 스크린샷을 찍어 확인. 스크린샷은 repo에 두지 말고 scratchpad에만 둔다. 콘솔 오류 0(파비콘 404 제외: `<link rel="icon" href="data:,">`로 제거)과 `innerHTML` 미사용을 grep으로 확인.

## 2.4 질의 ID와 리포트 (개정 2026-12-03)
- **질의 ID** = 요약·상세의 `qid` = `<sid 앞 6자>-<n>`(예: `AbCd12-3`). 대시보드 질문 상세 머리와 이력 표 시각 칸에 `ID …` 칩으로 보이고, 누르면 복사된다. 게임 답변창 말풍선 아래 줄(`신뢰도 · … · ID AbCd12-3`)에도 같은 ID가 나온다.
- **충돌**: 이미 다른 질의(로그 ID가 다름)가 쓰는 ID면 뒤에 `b`, `c`, … 접미사를 붙인다(`AbCd12-3b`). 같은 질의가 다시 오면 같은 ID를 쓴다. 게임은 접미사를 모르므로 리포트를 접미사 없는 ID로 물으면 접미사 형제까지 후보로 보고 **가장 최근** 레코드를 주며 `also_matched`에 나머지를 적는다. 접미사 붙은 ID를 정확히 주면 그 레코드다. `/api/query/<qid>`(대시보드 상세)는 정확한 ID가 먼저다.
- **별칭**: 조회는 대소문자를 무시하고 로그·비용 기록의 `<sid 해시 6자>-<n>`(`log_id`), 애드온 원본 `<sid 8자>-<n>`도 받는다.
- **상세 추가 필드**: `base_id`(접미사 없는 ID), `log_id`, `race`, `faction`, `log`(이 ID가 든 서비스 로그 줄, 최대 40), `restored`(재시작 전 기록), `rpc_n`.
- **영구 기록**: 서비스는 끝난 질의를 `data/ask/queries.jsonl`(gitignore)에 최근 200건 남기고(줄 수가 400을 넘으면 다시 씀, 한 줄 32KB 이하) 시작할 때 다시 읽는다. 화이트리스트 필드만 쓴다. 질문 원문, 맥락 문장(좌표 포함), 게임 호출 결과, 근거 문장, 사실 본문, 보고서 본문은 쓰지 않는다. `--no-query-records`로 끈다.
- **리포트 모양**: `{id, log_id, also_matched, restored, status, intent, conf, cached, err, t_recv_utc, t_done_utc, ms, question:{has_text, chars, text(메모리에 있을 때만), turn, history_turns}, context:{race, faction, class, level, zone}, plan, marks, timing, stages, tier_runs, ttfa_ms, ttff_ms, tools, calls, progress_log, lines, headline, answers, grounding(수치 요약), cost:{usd, rows(costs.jsonl)}, cache:{hit, key_hash, stale_rejected_service_total}, problems:{err, failed_calls, unfinished_calls, failed_tier_runs, stall_events, rpc_denied, contradicted, demoted, salvaged, link_conflict}, rpc_calls, log, repro}`. 좌표, 하위 지역, 캐릭터 이름, sid 8자 원문은 넣지 않는다. ID 자체에 sid 앞 6자가 들어가므로 `queries.jsonl`에는 sid 앞 6자가 남는다(게임 세션마다 새로 만드는 무작위 값, 계정과 무관). costs.jsonl의 "sid는 해시만" 규칙(docs/11 7절)은 그대로다. `stale_rejected`는 서비스 전체 누계다(질의별 값 없음).
- CLI: `python -X utf8 tools/wowf_ask/report.py <ID> [--full] [--json] [--offline]`. 서비스(`--port`, 기본 8777)에 먼저 묻고, 응답이 없으면 `data/ask/queries.jsonl`과 `costs.jsonl`을 읽는다.
