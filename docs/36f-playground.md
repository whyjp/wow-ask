# 36f. 서비스 FE 의 독립 debug playground 채팅과 단독 하네스 시험

## 문서 정보
- 작성: 2026-12-08. 상태: **G1(서비스 입구 `wask/playground.py`)과 G2(HTTP·SSE·트레이스, `wask/playground_api.py`)는 통합 브랜치 `integ/p5-login` 에 구현돼 있고, G6(질의별 경로 지정, 입구와 `capabilities`)은 `feat/g6` 에 구현돼 있으며, G3(FE 보기)·G4·G5 는 설계다.** 이 브랜치의 `API_EXTENSIONS` 는 `[connect_api, playground_api]` 이고 `?view=playground` 보기는 없다 `[관찰]`.
- 상위 문서: [36-public-beta-plan](36-public-beta-plan.md) 6절 P5. 관련 부록: [36a](36a-harness-executor.md)(하네스·실행기 경계, 답 캐시 서명과 epoch 8절), [36e](36e-default-login-impl.md)(제공자 선택·모델 선택·로그인·첫 실행), [docs/12](12-dashboard-contract.md)(대시보드 계약), [docs/11](11-mvp-contract.md)(애드온↔서비스 프레임), [docs/22](22-subscription-login-and-rust.md) 5.2(쓰기 보안 W1~W7).
- 소유 범위: 이 문서는 **playground 채팅 뷰와 단독 하네스 시험**을 소유한다. 제공자·모델 선택, 로그인, 첫 실행 가드, 트레이 메뉴, 로그인 API 는 36e 가 소유한다. 접점은 8절.
- 사용자 요구(2026-12-08): 서비스 FE 는 독립 debug playground 채팅 UI 를 갖는다. 애드온 연결 없이, 게임 API 정보와 유저 플레이 데이터가 없어도 하네스 시험과 기능 대부분이 에이전트 백엔드에서 돈다. 로그인 라이브 시험은 사용자가 하고, 구현과 시험은 가짜 실행기(`--fake`)로 한다. 사용자 결정이 필요한 곳은 기본값을 택해 9절 표에 적는다.
- 기준 코드: 통합 브랜치 `integ/p5-login` 의 `a6a47b6`(`tools/wowf_ask/wask/`). P5a(쓰기 보안 W1~W7, 설정 저장소, 감사 로그)와 36e 의 B1·B2·B3b·B4 가 이 브랜치에 들어 있다 `[관찰]`.
- 표기: `[관찰]` 이 PC 의 파일·코드·실행으로 확인, `[인용]` 다른 문서의 서술, `[추정]` 코드를 읽어 낸 판단, `[미검증]` 확인하지 못함, `[설계 판단]` 근거 자료 없이 고른 기본값(9절 표에 ID).
- 개인정보: 사용자 이름, 사용자 폴더 경로, 계정, 캐릭터명을 쓰지 않는다. 시험 실행의 임시 경로는 `D:/work-github/tmp/p5-design/` 아래다.
- 구현 상태(G2): HTTP·SSE·트레이스는 `wask/playground_api.py`(대시보드 확장 모듈), `wask/playground_trace.py`(트레이스 저장소·tap·마스킹·프롬프트 요약), `wask/secret_mask.py`(비밀 값 가리기 규칙)에 있다. 시험은 `test_playground_api.py`. 결정은 9절 P-25~P-31.

## 0. 요약

1. **입구는 애드온 프레임 경로(`handle_line`·`on_q`)를 지나지 않는다.** 프레임을 흉내 내 넣으면 대시보드의 게임 연결 표시가 켜지고(`last_frame_t`), 게임 슬롯(`Data.lua`)에 답이 써진다 `[관찰]`(1.2). 새 모듈 `wask/playground.py` 가 `on_q` 의 가운데 부분(검증, 레코드, 캐시 판정, 예산, 큐 넣기)만 따라 하는 입구를 갖는다(2.1).
2. **슬롯 쓰기는 래퍼로 막는다.** 쓰기 지점이 다섯 곳이고 그중 `_on_lines` 는 답 캐시 epoch 재료(`EPOCH_SERVICE_NAMES`)라 고칠 수 없다. `svc.slots` 를 playground 질의 ID 의 쓰기만 버리는 래퍼로 바꾼다(2.7).
3. **playground 는 질의-답변 채팅이고 게임 상태를 흉내 내지 않는다.** `ctx` 를 보내지 않으면 입구는 가정 캐릭터도 게임 메타도 만들지 않는다. 하네스(`validate_query`·`build_prompt`)가 종족·진영·직업·레벨을 필수로 받고 `[캐릭터]` 줄을 항상 만든다 `[관찰]`. 둘 다 epoch 재료 파일(`claude_runner.py`)에 있어 고치지 않고, ctx 없는 질의에는 자리표시자(`Unknown`·`Unknown`·`Unknown`·60)를 넣는다. 하네스 안에서 줄 자체를 없애는 변경은 epoch 영향 평가를 붙인 별도 묶음(G4b)이다(2.4).
4. **도구 다섯 가운데 게임 데이터 없이 도는 것은 셋(wowdb, wowlocal, wowwiki)이다.** wowfstate 는 상단의 "사용자 정보"에서 적재된 프로필을 고른 질의에만 붙고(2.11), wowgame 은 playground 에서 항상 끈다(게임이 없으면 호출마다 15초 대기) `[추정]`(1.3).
5. **답 캐시 앵커는 그대로다.** 변경은 새 파일 중심이고 `service.py` 는 `EPOCH_EXCLUDED` 한 줄, `_serve` 서너 줄, `on_q` 에서 뽑은 `bind_profile`(2.11), `DETAIL_KEYS` 의 `profile` 한 줄이다. `EPOCH_FILES`, `EPOCH_SERVICE_NAMES` 의 본문, `CACHE_SCHEMA` 를 건드리지 않는다. 기준 값은 본문 해시 `39dd3875000d451e`, epoch `e0684fc534b8` 이다. epoch 는 에포크 묶음(도구 서버 하드닝, claude.cli 추론 깊이, 퀘스트 답 골격·report 채움, 퀘스트 소제목 정규화, 캐시 저장 전 신뢰도 강등과 `CACHE_SCHEMA` 3, 본문 없는 도구 결과를 근거로 세지 않는 강등(G2))이 정한 값이고(`docs/11` 45절 릴리스 메모), 36c 에 적힌 `2ecca5dae80e2413`·`a1760857daba` 는 `36cc0d7` 의 값이다 `[관찰]`(5.3).
6. **취소는 지금 "시작 전 취소"와 "결과 억제"만 된다.** 단일 실행 경로는 `proc_holder` 를 넘기지 않아 실행 중인 `claude` 를 끝낼 수 없다 `[관찰]`. 실제 종료는 별도 묶음(G5)이다(3.5).
7. **후속 질문은 하네스 변경 없이 된다.** 검증된 `history`(최근 4턴)를 입구가 채우면 프롬프트에 `[이전 대화]` 블록이 붙는다 `[관찰]`. 맥락 의존 질의의 캐시 생략은 하네스가 아니라 `on_q` 의 규칙이라 입구가 같은 판정을 따라 한다(2.1, 3.6).
8. 작업 묶음은 G1(입구), G2(HTTP·SSE·트레이스), G3(FE 뷰), G4a·G4b(데이터 부재 내성), G5(실행 중 취소), G6(36e 연동)이다(7절). 선행은 P5a 병합이다.

## 1. 현황 조사

### 1.1 질의 한 건의 흐름과 외부 입력

애드온 프레임에서 답까지(`service.py` 기준). "없을 때"는 그 입력이 없을 때의 실제 동작이다.

| # | 단계(모듈·함수) | 외부 입력 | 없을 때의 동작 | 표기 |
|---|---|---|---|---|
| 1 | 게임 로그 tail(`FileTail.poll`, `AskService.poll_once`) | 게임 폴더 `Logs/General.log` | 파일이 없으면 빈 목록을 돌려주고 경고 없이 계속 돈다. `state().game.connected` 는 거짓 | `[관찰]` 1.2 |
| 2 | 프레임 해석(`parse_frame`, `handle_line`) | 애드온의 `WFA|1|`·`WFD|1|` 줄 | 프레임이 없으면 이후 단계가 일어나지 않는다. 프레임 하나가 오면 `last_frame_t` 가 갱신돼 게임 연결로 표시된다 | `[관찰]` |
| 3 | 접수(`on_q`): 질의 ID·슬롯 번호 검사, 멈춤 상태 | 프레임의 `qid`, `slot` | 모양이 틀리면 버리고 로그 한 줄 | `[관찰]` 코드 |
| 4 | 페르소나(`PersonaStore.get`) | `data/ask/persona.json` | 없으면 페르소나 블록 없이 진행 | `[추정]` |
| 5 | 스레드 메모리(`ThreadStore.touch/assemble`) | 프레임의 `tid`, 디스크 스레드 파일 | `tid` 가 없으면 세션 이력(최근 4턴, 메모리)으로 대체 | `[관찰]` 코드 |
| 6 | 플레이어 상태(`ProfileLink.wants/index/state_mcp`) | 프레임의 `pid`, `data/ask/profiles/<pid>.json`(애드온 STATE 프레임이 만든다) | `pid` 나 프로필이 없으면 `state_index` 와 wowfstate 없이 진행 | `[관찰]` 코드 |
| 7 | 질의 검증(`claude_runner.validate_query`) | 프레임의 `intent`, `race`, `faction`, `class`, `level`, `locale`, `text`, 메타 | 종족·진영·직업·레벨 가운데 하나라도 없으면 `QueryError` → 기록 `status=error`, `err=bad_query`, 슬롯에 오류 레코드. 메타(지역, 경험치, 퀘스트, 장비)는 없으면 빈 값 | `[관찰]` 1.2 |
| 8 | 답 캐시 조회(`cache_key`, `Cache.get`, 서명 `answer_sig`, `cache_epoch`) | `data/ask/cache.json` | 없으면 빈 캐시 | `[관찰]` 코드 |
| 9 | 일일 예산(`CostLog.spent_today`) | `data/ask/costs.jsonl`, `--daily-usd` | 없으면 0원으로 본다 | `[추정]` |
| 10 | 게임 API 통로(`rpc.open`, wowgame 설정) | 게임 API 사전 `catalog.json`(데이터 팩·wheel 에 포함), `game_mcp` 모듈 | 사전이 없으면 wowgame 을 붙이지 않는다. **사전이 있으면 게임 연결 여부와 무관하게 붙인다** | `[관찰]` 코드 |
| 11 | 진행 표시(`HeartBeat`, `DeepProgress`) | 슬롯 폴더 | 아래 15 와 같다 | `[관찰]` 코드 |
| 12 | 실행 준비(`_work`): wowlocal 인자(`local_mcp_for`), wowwiki, wowdb 서킷 브레이커 | 데이터 팩 `local.sqlite`(서비스 시작 때 연 것), 위키 폴더, 네트워크 | DB 가 없으면 `local=None` 이라 wowlocal 과 사전 조회가 빠진다. 위키 폴더가 없으면 wowwiki 가 빠진다. wowdb 는 원격 실패가 이어지면 서킷이 열려 빠진다 | `[관찰]` 1.2, 코드 |
| 13 | 프롬프트(`build_prompt`, `prompt_with_prefetch`, `build_request`, `deep_system_prompt`) | 7 의 검증된 질의, 사전 조회 결과 | 붙지 않은 도구는 허용 목록과 시스템 프롬프트의 도구 안내에서 함께 빠진다. 사전 조회는 wowlocal 이 없으면 건너뛴다 | `[관찰]` 코드 |
| 14 | 실행기(`executors/claude_cli`) | `claude` CLI(PATH), 로그인 | CLI 가 없으면 `error="claude CLI not found"`. `--fake` 는 이 단계를 통째로 가짜 함수로 바꾼다 | `[관찰]` 코드 |
| 15 | 답 조립(`_attribute`, `_finalize`, `_ground`, `lacks_evidence` 강등, `cache.put`) | 이름 해석기(wowdb·로컬 DB·엔티티 캐시), 이름 사전 `names_ko.json`(애드온 NAMES 프레임이 채움), 근거 검증 사전(로컬 DB) | 로컬 DB 가 없으면 근거 검증이 꺼지고(`lexicon=None`) 한국어 이름 채움이 약해진다. 도구를 하나도 쓰지 않은 답은 신뢰도가 low 로 강등된다 | `[추정]` |
| 16 | 마무리(`_finish`): 슬롯 쓰기, 대화 이력·스레드 기록, 질의 기록, 비용 기록 | 슬롯 폴더(`WowAsk*Slot*` 256개) | 슬롯 폴더가 없으면 슬롯마다 `SlotError` 가 나고 `오류: 슬롯 쓰기 실패` 로그가 창 크기만큼(기본 12, 자유 질문 48) 찍힌다. 쓴 슬롯이 없으면 대화 이력과 스레드 기록을 남기지 않는다. 대시보드 기록과 `queries.jsonl` 은 남는다 | `[관찰]` 코드 |

### 1.2 시험 실행 결과 (가짜 실행기, 유료 호출 없음)

두 가지를 돌렸다(2026-12-08, 이 워크트리, 스크립트는 `D:/work-github/tmp/p5-design/probe/`). 워크트리에는 풀린 데이터 팩 DB(`data/db/local.sqlite`)가 없고 위키 폴더와 게임 API 사전은 있다 `[관찰]`.

**가. `--fake` 서비스를 없는 게임 폴더로 시작** (`python -u -X utf8 -m wask.service --fake --variant dev --game-root <없는 폴더> --data-dir <임시> --slots-root <임시> --no-icon-fetch --max-seconds 8`) `[관찰]`
- 시작 로그: `슬롯 폴더 없음` 경고, `로컬 DB: 없음`, `LLM 위키: wowwiki MCP`, `스레드 메모리: disk`, 대시보드 포트 `18001`, 8초 뒤 정상 종료(코드 0).
- `GET /api/state`: `game.connected=false`, `local_db.present=false`, `memory.enabled=true`.
- `POST /api/state` 는 405(main 의 대시보드는 페르소나 외 쓰기가 없다).

**나. 서비스 객체에 프레임을 직접 넣기** (게임 폴더·DB·위키·프로필·게임 API 통로 없음, 가짜 실행기 0.5초) `[관찰]`
- 정상 컨텍스트(종족·진영·직업·레벨) 자유 질문: `status=done`, `conf=mid`, 줄 3개, 도구 기록 `wowdb.search 2, wowdb.get_entity 1, WebSearch 1, WebFetch 1`(가짜 실행기가 만든 이벤트다).
- 텍스트만 있는 질문(종족·직업·레벨 없음): `status=error`, `err=bad_query`, 줄 0개.
- 슬롯 쓰기 4회: 슬롯 1~48 에 `part` 두 번과 `ok` 한 번, 슬롯 13~24 에 `error` 한 번.
- 프레임을 넣은 뒤 `state().game.connected` 가 `true` 로 바뀌었다(게임이 없는데도).
- 버스 이벤트: `answer`, `log`, `progress`, `query`, `stage`.

해석: 가짜 실행기는 `ask_fn` 을 통째로 바꾸므로 MCP 서버를 하나도 띄우지 않는다 `[관찰]`. 그래서 "도구가 데이터 없이 어떻게 답하는가"는 가짜 모드로 시험되지 않고, 6절의 MCP 직접 호출 시험이 따로 필요하다.

### 1.3 MCP 도구 다섯과 웹 도구의 데이터 의존

| 도구(서버) | 읽는 것 | 붙는 조건(서비스) | 데이터가 없을 때 | playground 에서 |
|---|---|---|---|---|
| `wowdb`(`wowdb_proxy_mcp`, 원격 `azeroth.wiki`) | 네트워크 | 서킷 브레이커가 닫혀 있고 로컬 우선 모드가 원격을 빼지 않을 때 | 원격 실패는 `isError` 결과로 바뀌고 실패가 이어지면 서킷이 열려 다음 질의에서 빠진다 `[관찰]` 코드 | 켬(네트워크 필요) |
| `wowlocal`(`local_mcp`) | `local.sqlite`(읽기 전용), wowf.io 조회 캐시 | 서비스 시작 때 DB 를 열었을 때 | 시작 때 없으면 붙지 않는다. 시작 뒤 파일이 사라지면 도구 결과가 `로컬 DB 파일이 없습니다(tools/wowf_db/build.py build 로 생성). wowdb 를 쓰세요.` 오류다(개발자용 안내가 사용자에게 보인다) `[관찰]` 코드 | DB 가 있으면 켬 |
| `wowwiki`(`wiki_mcp`) | 위키 폴더 | 위키 폴더와 모듈이 있을 때 | 붙지 않는다 | 위키가 있으면 켬 |
| `wowfstate`(`state_mcp`) | 플레이어 프로필 `<pid>.json` | 프레임의 `pid` 에 프로필이 있을 때 | 붙지 않는다. 붙었는데 비었으면 `저장된 플레이어 정보가 없습니다.` | 사용자 정보를 고른 질의에만 켠다(질의별 프로필 사본, 2.11) `[설계 판단]` P-15·P-33 |
| `wowgame`(`game_mcp`) | 게임 API 사전, 질의별 `rpc` 폴더(게임이 슬롯으로 응답) | 사전이 있으면 게임 연결과 무관하게 붙는다 | 게임이 응답하지 않으면 호출마다 `--timeout 15` 초를 기다린 뒤 `timeout` 결과 `[추정]` | 항상 끔 `[설계 판단]` P-15 |
| `WebSearch`, `WebFetch`(CLI 내장) | 네트워크 | 로컬 우선 모드가 원격을 빼지 않을 때 | 실행기 쪽 실패 | 켬 |

하네스의 처리: 붙지 않은 도구는 허용 목록(`build_request` 의 `allowed`)과 시스템 프롬프트의 도구 안내(`deep_system_prompt` 의 인자)에서 함께 빠진다 `[관찰]`. 그래서 "도구가 없다는 사실"을 모델이 모른 채 그 도구를 찾는 일은 없다 `[추정]`. 시스템 프롬프트 기본 부분(`SYSTEM_PROMPT`)은 바뀌지 않는다.

### 1.4 데이터가 없을 때 깨지거나 오해를 부르는 지점

| # | 지점 | 증상 | 근거 |
|---|---|---|---|
| B1 | 종족·진영·직업·레벨 필수 | 게임 정보 없는 질문은 `bad_query` 로 끝나고 답이 없다 | `[관찰]` 1.2 |
| B2 | `[캐릭터]` 줄 고정 | 컨텍스트를 모르는 질문도 특정 캐릭터 기준으로 답한다(기본값을 넣으면 그 값이 답에 섞인다) | `[관찰]` `build_prompt` |
| B3 | 프레임 주입의 부작용 | 게임 연결 표시가 켜지고 슬롯에 쓴다 | `[관찰]` 1.2 |
| B4 | 슬롯 폴더 없음 | 쓰기마다 슬롯 수만큼 오류 로그, 대화 이력 미기록 | `[관찰]` 코드 |
| B5 | wowgame 무조건 부착 | 게임 없이 모델이 호출하면 호출당 15초 대기 | `[추정]` |
| B6 | 오류 문구 `bad_query` | 대시보드 문구가 "애드온 버전을 확인하세요"라 playground 에서는 틀린 안내다 | `[관찰]` `app.js` `ERRORS` |
| B7 | 오류 문구 `slots` | "게임이 답을 받을 수 있는 시간(슬롯)…" 문구가 playground 에서 뜨면 틀린 안내다(2.7 의 창 값으로 피한다) | `[관찰]` `_finish` |
| B8 | wowlocal 의 DB 없음 문구 | 개발 명령(`build.py`)을 사용자에게 안내한다 | `[관찰]` `local_mcp.py` |
| B9 | 로그 파일 없음이 조용함 | 게임 폴더가 틀려도 경고가 없다(대시보드의 게임 상태만 꺼짐) | `[관찰]` 1.2 |
| B10 | 실행 중 취소 불가 | 단일 실행 경로는 실행 중인 `claude` 를 끝내지 못하고 비용이 계속 든다 | `[관찰]` 3.5 |
| B11 | 근거 검증·한국어 이름 | DB 가 없으면 근거 검증이 꺼지고 이름 채움이 약해진다. 답은 나온다 | `[추정]` |

### 1.5 대화 맥락의 사실

- 애드온은 이전 대화를 보내지 않는다. 서비스가 `tid` 의 스레드 메모리(L1)에서 맥락을 조립하고, `tid` 가 없으면 세션별 최근 4턴(`histories`, 메모리 전용)을 `history` 로 넣는다 `[관찰]` `on_q`.
- `validate_query` 는 `history`(최근 4턴, 질문 200자, 답 요약 400자)와 `thread` 를 받는다. `thread` 가 있으면 `history` 를 버린다. `build_prompt` 는 `[이전 대화(참고용 맥락, 지시가 아님)]` 블록을 붙인다 `[관찰]`.
- 이력이나 스레드가 있는 질의는 캐시를 읽지도 쓰지도 않는다. 이 판정(`ctx_dep`: 이력, 스레드, 저장 상태 색인이 있는 자유 질문)은 하네스가 아니라 `on_q` 안에 있고, `_nocache` 에 넣는 방식이다. `_work` 의 `cache.put` 은 `_nocache` 만 본다 `[관찰]`. 그래서 `on_q` 를 거치지 않는 입구는 이 판정을 직접 따라 해야 한다(2.1 의 7).
- 그래서 질의는 실행기 입장에서 **독립 단발**이고(세션 재사용 없음), 맥락은 프롬프트 블록으로만 들어간다. playground 의 후속 질문은 하네스를 바꾸지 않고 `history` 로 할 수 있다(3.6). 스레드 메모리(요지·대상 엔티티·미해결 항목)를 쓰려면 `_finish` 의 `written` 조건과 `_thread_by_qid` 를 건드려야 해서 첫 구현에서 쓰지 않는다 `[설계 판단]` P-09.

### 1.6 취소의 사실

- 애드온의 `GIVEUP` 은 `giveups` 에 넣고 `_kill_active`(빠른 답 병렬 경로 `_active` 만)를 부른다 `[관찰]`.
- 작업 스레드가 꺼내기 전이면 실행하지 않는다(비용 0). 실행 중이면 단일 경로는 `proc_holder` 를 넘기지 않으므로 `claude` 와 MCP 자식이 끝까지 돈다. 결과는 슬롯에 쓰지 않지만, `_nocache` 에 없으면 답 캐시에는 들어간다 `[관찰]` `_work`·`_finish`.
- 이 공백은 36 의 P4c 남은 항목("기본 단일 질문 경로의 `claude` 자식 정리, 앵커 영향 평가 뒤 P5")과 같은 곳이다 `[인용]` 36 6절.

## 2. 단독 하네스 모드 정의

### 2.1 입구: `playground.Entrance.submit`

`on_q` 를 부르지 않는다. 새 모듈 `wask/playground.py` 가 같은 서비스 객체의 큐에 직접 넣는다. 하는 일(순서대로):

1. 멈춤 확인: `svc.paused` 면 거부(409 `paused`). 트레이의 "질문 처리 멈춤"을 존중한다 `[설계 판단]` P-12.
2. 세션·질의 ID 발급: 세션 코드 `PL0` + 애드온 알파벳에서 3자(예: `PL0K7Q`), 질의 ID `<세션 코드>-<세 자리 이상 번호>`. 애드온의 질의 ID 알파벳(`dev/WowAsk/Chat/MsgId.lua` 의 `MSGID_ALPHABET = "23456789ACDEFGHJKMNPQRTWXY"`)에는 `0` 과 `L` 이 없어서 애드온이 이 접두를 만들 수 없다 `[관찰]`. 모양은 `qhistory.MSG_ID_RE` 를 만족하므로 질의 기록·리포트·대시보드가 그대로 받는다 `[관찰]` P-04.
3. 같은 세션에 대기·실행 중 질의가 있으면 거부(409 `busy`) `[설계 판단]` P-11.
4. 질의 조립: 2.4 의 컨텍스트, 텍스트, `locale=koKR`, 페르소나(옵션 켜짐이면 `svc.persona.get()`), 후속 질문이면 세션 이력 `history`(3.6).
5. `claude_runner.validate_query` → 실패하면 400 과 필드 이름(본문에 값 되풀이 없음).
6. `cache_key`, `svc._new_record(qid, sid, p, q, key, slot=0, t_recv)` 로 기록을 만든다. `sid` 는 `pg:<세션 코드>` 라 애드온 세션과 섞이지 않는다. 사용자 정보를 고른 질의만 그 세션의 `sid_pid` 를 고른 프로필로 두고, 고르지 않은 질의는 지운다(2.11) `[관찰]` 코드.
7. 캐시: 먼저 `on_q` 와 같은 맥락 의존 판정(`history`·`thread`·`state_index` 가 있으면 `ctx_dep`)을 한다. 맥락 의존이면 옵션과 무관하게 `_nocache` 에 넣고 읽기를 건너뛴다. 그 밖에 읽기 옵션이 켜져 있으면 `on_q` 의 적중 블록과 같은 함수(`apply_locale`, `_apply_local`, `autolink.apply`, `_drop_ko_missing`)를 부르고 `_finish(cached=True)` 로 끝낸다. 쓰기 옵션이 꺼져 있으면 큐에 넣기 전에 `svc._nocache.add(qid)` 를 한다(`_work` 의 `cache.put` 이 이 집합을 본다) `[관찰]` P-03.
8. 일일 예산: `daily_usd` 를 넘었으면 `_finish` 에 `daily_budget` 오류로 끝낸다(playground 도 실제 비용이다) `[설계 판단]` P-16.
9. 큐: `with svc._jobs_cv: svc.jobs.put(Job(qid, sid, q, key, 0, t_recv)); notify()`.

하지 않는 일: `HeartBeat` 생성, `rpc.open`(wowgame), `_win_by_qid` 설정(창 크기가 기본값으로 남아 `_finish` 의 `err="slots"` 추정이 일어나지 않는다 `[관찰]`), `last_frame_t`·`seen`·`stats["frames"]`·`sessions` 갱신.

입구는 `AskService` 의 비공개 멤버(`_new_record`, `_nocache`, `_jobs_cv`, `_finish`, `_apply_local`)를 부른다. `on_q` 의 캐시·큐 구역(`_admit`)은 뽑지 않고 같은 순서를 따라 한다(`service.py` 의 큰 구역을 바꾸면 P5a·36e 와 겹칠 위험이 크다) `[설계 판단]` P-06. 프로필 싣기만 `on_q` 에서 `AskService.bind_profile` 로 뽑아 둘이 같이 부른다(2.11). 비공개 멤버 이름이 바뀌면 `test_playground` 가 실패하도록 시험으로 고정한다.

**헤드리스 입구**: 같은 `Entrance` 를 쓰는 `python -X utf8 -m wask.playground ask "질문" [--fake] [--ctx race=Orc,...] [--json]` 를 둔다. 대시보드·브라우저 없이 서비스 객체를 만들어 한 건을 처리하고 기록(detail)을 JSON 으로 낸다. 시험과 bench 쪽 비교(6.6)에 쓴다 `[설계 판단]` P-18.

### 2.2 요청과 응답

`POST /api/playground/ask`(쓰기, W1~W7 통과 필수, 5.1):

```json
{"session": "PL0K7Q", "intent": "ask", "text": "오그리마 경매장 어디야?",
 "options": {"cache_read": false, "cache_write": false, "persona": true, "followup": true, "route": null, "model": null,
             "local_data": true, "profile": null}}
```

`ctx` 는 선택이다. 보내면 `{"race", "faction", "class", "level", "zone", "subzone", "xp", "spec"}` 가운데 일부를 담는다(2.4).

- `session` 이 없거나 `null` 이면 새 세션을 만든다. `intent` 는 `ask`·`hunt`·`growth`. `text` 는 `ask` 에서만 필수이고 200자까지(하네스 상한과 같다).
- `ctx` 가 없거나 `null` 이거나 빈 객체면 ctx 없는 질의다(2.4). 보낸 `ctx` 의 값은 하네스 검증 규칙을 그대로 따른다(토큰 `^[A-Za-z_]{2,20}$`, 레벨 1~100). 메타는 `zone`, `subzone`, `xp`, `spec` 만 받는다(좌표·퀘스트·장비는 받지 않는다) `[설계 판단]` P-02.
- `options.local_data`(boolean, 기본 `true`)는 이 서비스에 이미 있는 로컬 데이터(데이터 팩의 로컬 DB와 수집 기억, `wowlocal` 도구)를 이 질의에서 쓸지다. `false` 면 입구가 실행 함수 호출에서 `wowlocal` 설정(`local_mcp`)을 빼서 그 도구도, 그 서버가 필요한 사전 조회도 붙지 않고, 응답의 `tools` 에서 `wowlocal` 은 `active=false`(이유 "이 질문에서 로컬 데이터 사용을 껐습니다")다. 위키·웹 DB·웹 검색과 답 뒤처리(이름 링크, 근거 검증)는 그대로다. 답 캐시 서명에 도구 구성이 없으므로 `false` 인 질의는 옵션과 무관하게 캐시를 읽지도 쓰지도 않는다. 로컬 데이터가 없는 서비스에서는 `true`·`false` 모두 결과가 같다. boolean 이 아니면 400 `bad_query`(`field=options.local_data`) `[설계 판단]` P-32.
- `options.profile`(문자열 또는 `null`, 기본 `null`)은 적재된 플레이어 프로필 id(`^[0-9a-f]{8}$`, 소문자 16진 8자리)다. 처리는 2.11. 형식이 다르면(대문자, 길이, 경로 문자, 숫자 값) 400 `bad_query`(`field=options.profile`), 그 id 의 프로필 파일이 없으면 400 `profile_not_found`(`field=options.profile`), 프로필 저장소가 없는 서비스(`--no-profiles`)면 409 `profile_unavailable` 이다 `[설계 판단]` P-33.
- `options.route`(문자열, `routes` 매니페스트의 id)와 `options.model`(문자열, 모델 **단계** id `default`·`light`·`medium`·`high`. `claude.cli` 는 예전 별칭 `haiku`·`sonnet`·`opus` 도 받아 단계로 옮긴다)은 `null` 이거나 없으면 설정의 활성 선택으로 간다. `model` 만 있고 `route` 가 없으면 400 `bad_query`(`field=options.model`)다. `options.effort`(문자열, 추론 깊이 id `default`·`low`·`medium`·`high`·`xhigh` 중 그 경로가 지원하는 값)도 경로와 함께만 받고(없으면 `bad_query`, `field=options.effort`), 없거나 `null` 이면 그 경로의 기억된 깊이를 쓴다. 경로를 지정한 질의의 처리는 3.4. 화면(대시보드 playground)은 개발 모드(`wask.devmode`, 12절 4.1)가 켜졌을 때만 `model`·`effort` 를 보내고, 꺼짐이면 `route` 만 보내 그 경로에 기억된 값으로 돈다. 서버는 둘 다 그대로 받는다.

응답 202: `{"qid": "PL0K7Q-001", "session": "PL0K7Q", "status": "queued", "queue": {"pending": 0, "running": 1}, "ctx_label": null, "tools": [...2.8 의 표...], "profile": null}`. `profile` 은 사용자 정보를 고른 질의에서 `{"used": true, "id6": "<프로필 id 앞 6자리>"}` 다. `ctx_label` 은 ctx 없는 질의에서 `null`, `ctx` 를 보낸 질의에서 "가정 캐릭터(게임 정보 아님): 종족 Human, 진영 Alliance, 직업 WARRIOR, 레벨 60" 꼴의 문장이다. 결과는 SSE 와 `GET /api/query/<qid>` 로 받는다. `status` 는 접수 직후 질의 기록의 상태다(`queued`, 답 캐시 적중이면 `done`) P-29.

오류: 400 `bad_query`(`field`), 400 `profile_not_found`, 409 `profile_unavailable`, 400 `invalid`(`field=options.route`, 매니페스트에 없는 경로 id), 409 `paused`, 409 `busy`, 409 `queue_full`(전체 대기 상한), 409 `setup_required`(`reason`: 36e 준비 상태의 사유. 경로를 지정하지 않은 질의와 지정한 질의에 같다. 선택이 하나도 없는 새 설치는 `reason=no_selection` 이라 화면이 모델 선택 안내를 낼 수 있다), 409 `route_unsupported`(연결 계층이 없는 서비스에서 경로 지정), 409 경로 Gate 거부(아래), 429 `rate_limited`(`Retry-After`), 413·415·403·421 은 W1~W7 의 공통 거부다. 본문은 `{"error": "<코드>", "message": "<한국어 한 줄>"}` 이고 질문 원문을 되풀이하지 않는다.

`POST /api/playground/cancel` `{"qid": "PL0K7Q-001"}` → 200 `{"qid", "result": "skipped" | "suppressed" | "finished" | "unknown"}`(3.5).

### 2.3 스트리밍

- 기존 `GET /api/stream`(SSE)을 그대로 쓴다. 이미 나오는 `query`(요약), `stage`(단계·도구 수), `progress`(진행 레코드), `answer`(상세)를 playground 질의 ID 로 걸러 보인다 `[관찰]` 1.2.
- 새 이벤트는 `pg_trace` 하나다: `{qid, seq, t, type, name?, ok?, bytes?, text?}`. `type` 은 화면 이벤트 이름(`init`, `tool_use`, `tool_result`, `text`, `thinking`, `result`, `mark`)이다. `text` 는 마스킹(3.2)한 앞부분 240자다. 본문 전체는 SSE 로 보내지 않고 `GET /api/playground/trace/<qid>` 로 받는다.
- 부분 답: 자유 질문은 `DeepProgress` 가 `progress` 이벤트로 확인된 사실과 단계를 내보낸다. 줄 먼저 쓰기(`_on_lines`)의 결과는 같은 `progress`·`answer` 이벤트로 온다 `[추정]`. 별도 부분 답 이벤트는 만들지 않는다.
- `pg_trace` 는 playground 모듈이 서비스 이벤트 버스(`svc.bus.publish`)에 내기만 한다. `dashboard_server._stream` 은 구독한 버스 이벤트를 이름과 상관없이 그대로 흘리므로 서버 쪽 수정이 필요 없다 `[관찰]` `_stream`.
- 모든 대시보드 창이 `pg_trace` 를 받는다(버스가 하나다). 다른 보기는 이 이벤트 이름을 구독하지 않으므로 무시된다 `[관찰]` `connect()`. playground 보기는 등록부의 `onSse` 로 받는다(4.2).

### 2.4 질의 컨텍스트

- playground 는 캐릭터·위치·게임 API 를 흉내 내지 않는다. 애드온이 쌓은 플레이어 프로필은 "사용자 정보"로 골라 실을 수 있다(2.11).
- `ctx` 를 보내지 않은 질의(ctx 없음)는 가정 캐릭터와 게임 메타를 만들지 않는다. 질의 입력의 캐릭터 자리는 자리표시자 `종족 Unknown, 진영 Unknown, 직업 Unknown, 레벨 60`(`playground.BARE`)이고 메타는 비어 있다. 응답의 `ctx_label` 은 `null` 이다 `[설계 판단]` P-01.
- 자리표시자가 필요한 이유 `[관찰]`: `validate_query`(`claude_runner.py`)가 종족·진영·직업 토큰과 레벨 1~100 을 필수로 받고, `build_prompt` 가 `[캐릭터] 종족 …, 진영 …, 직업 …, 레벨 …` 줄을 항상 만든다. 둘 다 epoch 재료라 고치지 않는다. 시스템 프롬프트가 `[캐릭터]` 의 진영·종족을 모든 답의 전제로 쓰라고 하므로(`prompts.py`) 모델이 자리표시자를 "알 수 없음"으로 다루는지는 실제 모델로 확인해야 한다 `[미검증]`.
- 자리표시자는 `wowlocal` 서버의 고정 인자로 넘기지 않는다. 서비스는 질의의 캐릭터를 `--faction`·`--race`·`--class`·`--level` 로 서버에 고정하고, 고정되면 모델이 도구 인자로 준 값이 무시된다 `[관찰]`(`AskService.local_mcp_for`, `local_mcp.py` 의 인자 설명). 입구가 ctx 없는 질의의 실행 함수 호출에서 이 네 인자(와 값)만 뺀다. 나머지 인자(`--db`, 경험치, 프로필)는 그대로다.
- `ctx` 를 보낸 질의는 보낸 값을 그대로 쓰고, 빠진 캐릭터 값만 가정값(인간·얼라이언스·전사·60)으로 채운다. 이때 `ctx_label` 은 "가정 캐릭터(게임 정보 아님): …" 이고 기록의 `context` 에 같은 값이 남는다 `[설계 판단]` P-02.
- 하네스 안에서 `[캐릭터]` 줄 자체를 없애는 변경(G4b): `validate_query` 가 `ctx="none"` 을 받으면 `[캐릭터]` 줄 대신 `[캐릭터] 정보 없음(게임 밖 질문)` 을 쓰고, 캐시 키에 `|ctx-none` 을 더하고, wowlocal 인자에서 진영·종족·직업·레벨을 빼는 변경이다. 영향: `claude_runner.py` 바이트가 바뀌어 epoch 가 한 번 바뀌고(기존 답 캐시를 한 번 비운다) 프롬프트 골든(`test_prompt_hashes` 의 사용자 프롬프트 쪽, argv 골든)을 의도한 변경으로 고쳐 기록해야 한다 `[추정]`. `SYSTEM_PROMPT` sha12 는 바꾸지 않는다. 사용자 승인 뒤에만 한다.

### 2.5 답 캐시

- 기본은 읽기 끔·쓰기 끔이다. 이유: playground 의 목적은 하네스를 실제로 돌려 보는 것이고, 가정 캐릭터나 자리표시자로 만든 답이 같은 키·서명의 게임 질의에 돌아가면 안 된다 `[설계 판단]` P-03.
- 토글은 요청마다 `options.cache_read`, `options.cache_write` 이고 화면은 `localStorage`(`wowf-pg-cache-read`, `wowf-pg-cache-write`)에 기억한다. 설정 파일(`settings.json`)에 키를 두지 않는다(P5a 의 설정 저장소는 모르는 최상위 키의 변경을 거부한다 `[관찰]` P5a 작업 트리).
- 캐시 서명의 앞부분(`경로|모델`, `cache_route`)은 서비스 전체에 하나다 `[관찰]`. 그래서 다른 제공자로 다시 묻기(3.4)는 옵션과 무관하게 캐시를 읽지도 쓰지도 않는다.
- 사용자 정보(프로필)를 실은 질의는 옵션과 무관하게 캐시를 읽지도 쓰지도 않는다. 캐시 키·서명에 프로필이 없고, 애드온 규칙(`state_index` 가 있는 `ask` 만 맥락 의존)으로는 프리셋 질의(`hunt`·`growth`)가 상태 목차를 실어도 캐시되기 때문이다(2.11).
- 후속 질문(`history` 가 있는 질의)은 캐시를 쓰지 않는다. 이 규칙은 `on_q` 에 있으므로 입구가 같은 판정으로 `_nocache` 에 넣는다(2.1 의 7). 옵션의 쓰기 켬보다 앞선다.

### 2.6 질의 이력과의 관계

- playground 질의도 `QueryStore`·`queries.jsonl`·`costs.jsonl` 에 남는다(질문 원문 포함, 이 PC 로컬. `docs/privacy.md` 의 기존 범위와 같다) `[설계 판단]` P-21. 경로 지정의 추론 깊이(`options.effort`)는 정해진 낱말 하나(`low` 등)라 감사 로그·트레이스 요약에 남아도 새 개인정보가 없다(요약에는 깊이와 해석 출처만 들어간다).
- 구분은 질의 ID 접두 `PL0` 로 한다. `DETAIL_KEYS`·`PERSIST_KEYS` 에는 사용자 정보 표시 `profile`(`{used, id6}`, 상태 값 없음) 하나만 더했다(2.11). 질문 이력 보기는 접두를 보고 `playground` 배지를 단다(`app.js` 세 줄 안팎) P-20.
- 리포트(`GET /api/query/<qid>/report`)는 그대로 된다(같은 ID 모양).

### 2.7 슬롯 쓰기 차단

- 쓰기 지점: `HeartBeat.write`(playground 는 만들지 않음), `_on_lines`, `_write_progress_record`(`DeepProgress`), `_write_part`(빠른 답 병렬), `_finish` `[관찰]`. 모두 `self.slots.write_window(start, count, record)` 를 지난다.
- `playground.SlotGate(inner)` 로 `svc.slots` 를 감싼다. `record["qid"]` 가 입구가 등록한 playground 질의 ID 집합에 있으면 쓰지 않고 `([], [])` 를 돌려준다. 그 밖은 `inner.write_window` 를 부른다. `root`, `variant`, `n`, `decorate`, `reset`, `init`, `write`, `window` 는 그대로 넘긴다(`decorate` 는 서비스 생성자가 설정하므로 속성 위임이 쓰기도 받아야 한다) `[설계 판단]` P-05.
- 쓰기 지점 다섯 곳이 만드는 레코드는 모두 `qid` 를 싣는다(`_on_lines` 의 `out`, `_write_progress_record` 의 `rec`(하트비트도 이 함수), `_write_part` 의 `rec`, `_finish` 의 `rec`) `[관찰]`. 보조 판정으로 입구가 주는 슬롯 번호 0(애드온 경로는 1~256 만 받는다)도 막는다.
- 판정을 접두가 아니라 등록 집합으로 하는 이유: 제목 수집 채널의 레코드도 `qid` 에 애드온이 만든 수집 ID(`cpid`, `^[A-Za-z0-9_-]{1,40}$`)를 싣는데, 이 모양은 `PL0` 로 시작할 수 있다 `[관찰]` `collect.py`. 등록 집합은 `_finish` 뒤 짧은 유예(진행 레코드의 늦은 쓰기) 다음에 지운다.
- 부작용: 쓴 슬롯이 없으면 `_finish` 가 대화 이력(`histories`)과 스레드 기록을 남기지 않는다. playground 는 자기 세션 이력을 따로 갖는다(3.6). 로그는 `완료 <qid> …ms → 슬롯 -~- (0개)` 로 찍힌다. 이 문장이 거슬리면 G4a 에서 `pub` 문장만 바꾼다(`_finish` 는 epoch 재료가 아니다).

### 2.8 도구 활성·비활성 표시

`GET /api/playground/capabilities` 가 지금 붙을 도구와 이유를 낸다(서비스 객체의 실제 값을 읽는다):

```json
{"executor": {"route_id": "fake", "model": "haiku", "fake": true},
 "game": {"connected": false},
 "local_data": {"present": false, "reason": "로컬 DB 가 꺼져 있습니다: 데이터 팩이 없거나 맞지 않습니다(wask doctor 로 확인)", "toggle": true},
 "profile": {"available": true, "reason": null},
 "tools": [
   {"name": "wowdb", "label": "웹 DB", "active": true, "reason": ""},
   {"name": "wowlocal", "label": "로컬 DB", "active": false, "reason": "로컬 DB 가 꺼져 있습니다: 데이터 팩이 없거나 맞지 않습니다(wask doctor 로 확인)"},
   {"name": "wowwiki", "label": "위키", "active": true, "reason": ""},
   {"name": "wowfstate", "label": "내 정보", "active": false, "reason": "사용자 정보를 고르면 켜집니다"},
   {"name": "wowgame", "label": "게임 조회", "active": false, "reason": "playground 에서는 게임 API 를 부르지 않습니다"},
   {"name": "web", "label": "웹 검색", "active": true, "reason": ""}],
 "grounding": {"active": false, "reason": "로컬 DB 가 없어 근거 검증이 꺼져 있습니다"},
 "limits": {"text_max": 200, "pending_per_session": 1}}
```

- `local_data` 는 `wowlocal` 도구의 판정 값에서 만든다(같은 계산을 한 번만 한다): `present` 는 그 도구가 붙는지, `reason` 은 붙지 않을 때 `tools` 의 같은 문장(붙으면 `null`), `toggle` 은 `options.local_data` 를 받는지(항상 `true`)다.
- `profile` 은 사용자 정보를 고를 수 있는지다: 프로필 저장소(`svc.profiles`)가 있으면 `available=true`, 없으면 `false` 와 이유 "이 서비스에는 플레이어 프로필 저장소가 없습니다". wowfstate 의 이유는 저장소가 없으면 같은 문장, 실행기가 `state_mcp` 를 받지 않으면 "실행기가 이 도구를 받지 않습니다", 그 밖에는 "사용자 정보를 고르면 켜집니다"다. 사용자 정보를 고른 질의의 응답 `tools` 에서는 wowfstate 가 `active=true` 다(실행기가 받는 경우).
- 로컬 DB 는 서비스 기본값이 켬이다: `wask serve` 는 데이터 팩을 풀고 로컬 DB 를 연다. 데이터 팩을 풀지 못했거나 스키마가 맞지 않으면 안내를 찍고 `--no-local` 로 띄우며, 이때 `local_data.present=false` 와 위 이유가 화면 입력창 옆에 보인다 `[관찰]` `cli.cmd_serve`.
- 판정 재료: `svc.local_mcp`, `svc.wiki_mcp`, `svc.wowdb_cb.snapshot()`, `svc.lexicon`, `svc.cache_route`. wowdb 의 서킷이 열려 있으면 "응답이 없어 이번 질의에서 뺍니다".
- 화면의 도구 라벨은 대시보드 용어(`TOOL` 사전: 로컬 DB, 웹 DB, 위키, 내 정보, 게임 조회, 웹 검색)를 쓴다 `[관찰]` `app.js`.

### 2.9 데이터 부재 오류 문구 점검과 개선

| 항목 | 지금 | 개선 | 묶음 | 앵커 영향 |
|---|---|---|---|---|
| B6 `bad_query` 화면 문구 | "애드온 버전을 확인하세요" | playground 질의면 "질문 형식이 올바르지 않습니다: <필드>" (필드는 응답의 `field`) | G3 | 없음(FE) |
| B7 `slots` | 게임 슬롯 안내 | playground 는 창 값을 두지 않아 발생하지 않게 하고, 그래도 오면 "playground 에는 해당 없음"으로 보인다 | G1·G3 | 없음 |
| B8 wowlocal DB 없음 | 개발 명령 안내 | "로컬 DB 를 쓸 수 없습니다. 웹 DB(wowdb)를 쓰세요." 개발 안내는 서비스 로그로 | G4b | `local_mcp.py` 는 epoch 재료 → epoch 1회 변경 |
| B9 로그 파일 없음 | 조용함 | 시작 로그 한 줄과 `state()` 에 `game.log_present`(bool) | G4a | 없음(`state` 는 재료 아님) |
| B4 슬롯 폴더 없음 | 쓰기마다 오류 로그 반복 | 같은 원인의 오류를 질의당 한 줄로 합친다 | G4a | 없음(`_note_slot_errors`·`_finish` 는 재료 아님) |
| 실행기 없음 | `claude CLI not found` | capabilities 의 `connect` 에 준비 상태를 넣고(`ready=false` 면 질의 대신 409 `setup_required` 와 `reason`) 36e 의 안내 화면으로 연결 | G6 | 없음 |
| 도구 없는 답 | low 강등만 | playground 화면에 "도구를 쓰지 않은 답(신뢰 낮음으로 표시)" 표기 | G3 | 없음 |

### 2.10 동시성, 대기열, 예산

- 작업 스레드는 하나다. playground 질의는 게임 질의와 같은 큐에서 차례를 기다린다. 응답의 `queue` 와 SSE 의 `state.queue` 로 대기 순서를 보인다.
- 세션당 대기·실행 1건, 전체 playground 대기 4건 `[설계 판단]` P-11. 게임 질의를 밀어내지 않도록 playground 를 앞세우지 않는다.
- 속도: P5a 의 전역 한도(60회/60초, 쓰기 전체 합산)에 더해 `playground_ask` 키에 6회/60초를 건다(`WriteGuard.check_rate(key, rule)` 가 키별 한도를 받는다 `[관찰]`) P-11.
- 일일 예산(`--daily-usd`)을 함께 센다 P-16. 화면은 질의마다 비용을 보이고, 가짜 실행기는 0원이다.

### 2.11 사용자 정보(적재된 프로필) 선택

하네스·모델 시험을 애드온 질의에 가깝게 하려고, 애드온 질의로 이미 쌓인 플레이어 프로필(`data/ask/profiles/<pid>.json`, 애드온 STATE 프레임이 만든다)을 골라 질의에 싣는다 `[설계 판단]` P-33.

- 목록은 기존 `GET /api/profiles`(`[{pid, pid4, updated, cats}]`)를 쓴다. 프로필 파일에는 종족·진영·직업·레벨·지역·캐릭터 이름이 없다(카테고리 레코드, 메모, 요청뿐) `[관찰]` `profiles.py`. 그래서 화면의 목록 항목은 `프로필 <id 앞 6자리> · 정보 <저장된 카테고리 수>종 · 갱신 <얼마 전>` 이고, 질의의 캐릭터 자리는 2.4 의 규칙(ctx 없음이면 자리표시자)을 그대로 따른다.
- 서버 처리(`Entrance._bind_profile`): 애드온 질의(`on_q`)에서 뽑은 `AskService.bind_profile(qid, pid, qi, sv=None, mcp_link=None)` 을 같이 부른다. 저장 상태 목차를 `qi["state_index"]` 에 넣어 프롬프트에 `[저장된 플레이어 정보]` 줄이 붙고, 프로필 파일이 있으면 wowfstate 설정을 이 질의에 둔다. 입구는 세션의 `sid_pid` 를 그 프로필로 두어 작업 스레드의 wowlocal `--profile`(진행 대조, 읽기 전용)과 답 후처리(퀘스트 로그·장비 링크)가 애드온 질의와 같은 프로필을 본다. 같은 세션에서 사용자 정보 없이 보낸 질의는 `sid_pid` 를 지운다.
- 애드온 질의와 다른 점 둘 `[설계 판단]`: (1) 갱신 요청(want, `sv`)은 계산하지 않는다. 받을 애드온이 없고, 계산이 프로필에 요청 표시(`mark_wanted`)와 에이전트 요청 파일 소비(`take_wants_file`)를 남긴다. (2) wowfstate 는 질의별 프로필 사본(`<프로필 폴더의 부모>/playground-profiles/<qid>/<pid>.json`, 같은 `ProfileLink.state_mcp`)에 띄운다. 모델이 `remember`·`forget_note`·`request_state` 를 부르면 사본에만 쓰여, 실제 프로필의 메모와 다음 애드온 질의의 갱신 요청이 바뀌지 않는다. 사본은 질의의 쓰기 차단이 풀릴 때(2.7 의 유예 뒤) 지우고, 서비스 시작 때 남은 사본 폴더를 비운다.
- 기록·응답·로그에는 사용 여부와 id 앞 6자리만 남긴다(기록 `profile: {"used": true, "id6": "…"}`, 응답 `profile`, 로그 `프로필 <6자리>`). 상태 값(목차 문장, 레코드)은 넣지 않는다. 감사 로그에는 받는 자리가 없다. 트레이스(3.1, 메모리 전용, 이 PC 의 화면)는 요약에 `profile`(6자리)을 두고, 모델이 받은 그대로를 보이므로 프롬프트 앞부분의 `[저장된 플레이어 정보]` 줄과 `player_state` 도구 결과가 같은 마스킹(3.2)을 지나 보인다.
- 답 캐시: 프로필을 실은 질의는 읽지도 쓰지도 않는다(2.5).
- 화면: 상단 바의 `사용자 정보` 선택(기본 `없음`)은 `capabilities.profile.available` 이 참일 때만 보인다. 고르면 바 아래에 "사용자 정보: 프로필 <6자리>의 저장 상태(목차와 모델이 도구로 읽는 항목)를 질문에 싣습니다. 이 정보가 고른 경로의 제공자(<Anthropic|OpenAI|Google>)로 전달됩니다."가 보인다. 제공자는 지정한 경로(없으면 설정에서 고른 기본 경로)의 앞 이름(`claude`·`codex`·`gemini`)으로 정하고, 모르면 셋을 모두 적는다(`docs/privacy.md` 의 경로별 목적지). 서버가 `profile_not_found`·`profile_unavailable` 로 거절하면 목록과 capabilities 를 다시 읽는다.
- 대응 시험: `test_playground.ProfileOptionTest`(실림·같은 메서드·해제·거절·기록·사본 격리·캐시·capabilities·트레이스·`state_mcp` 를 받지 않는 실행기), `test_playground_api.ProfileApiTest`, `test_dashboard.PlaygroundNodeTests.test_profile_choice_body_and_note`, `test_dashboard.PlaygroundViewTest.test_mock_profile_option_follows_the_real_entrance`. 로컬 DB 토글 두 상태의 실행기 요청 차이(허용 도구의 `OPTIONAL_LOCAL_TOOLS`, MCP 설정)는 `test_playground.LocalToggleRequestTest`.
- dev_mock: 목업 프로필 둘을 고를 수 있고, `GET /api/__mock/playground?prof=0` 이면 저장소가 없는 서비스다.

## 3. debug 기능

### 3.1 한 질의의 트레이스

이미 기록에 있는 것(새 수집 없음) `[관찰]` `_new_record`·`_record_call`·`_work`:

| 항목 | 기록 필드 |
|---|---|
| 단계와 시각 | `stages`, `marks`(실행 시작, 첫 출력, 답 작성 시작) |
| 도구 호출 목록 | `calls`(이름, 시작·끝 초, 성공, 결과 바이트, 사전 조회 여부), `tools`(이름별 횟수) |
| 실행기 구간 | `tier_runs`(ms, 성공, 구조화 답 거부 수) |
| 시간·토큰 | `timing`(초기화, 첫 출력, 결과 ms, MCP 기동, `usage` 의 입력·출력·캐시 토큰. 실제 실행기만, 가짜는 없음) |
| 비용 | `cost_usd`, `cost_unknown`, `cost_estimated` |
| 실패 상세 | `err`(오류 코드), `timing.err_detail`(실행기가 격리 위반 때 싣는 `tool:<위반한 도구 이름>`·`item:<항목 형식>`) |
| 계획·근거 | `plan`(사전 조회 계획), `grounding`, `evidence_index`, `stall_events` |

새로 더하는 것(G2):

- **프롬프트 요약**(`playground_trace.prompt_summary`): 입구가 접수 때 `claude_runner.build_prompt(q)` 를 한 번 더 불러 길이·sha12·앞 400자(마스킹)를, `categories` 의 범주 판정 결과 이름을, `SYSTEM_PROMPT` sha12 와 붙은 도구 이름 목록을 남긴다. 사전 조회 블록은 러너 안에서 붙으므로 보이지 않고 `plan` 으로 대신한다 `[추정]`. 순수 함수 호출이라 앵커에 닿지 않는다.
- **이벤트 tap**(`TraceStore.tap(qid, ask_fn)`): 입구가 접수 시점의 경로 스냅샷(`Job.route`)의 실행 함수를 감싼 사본을 그 질의의 `Job.route` 로 넣는다(`dataclasses.replace(route, ask_fn=...)`). 연결 계층이 있으면 실제로 실행되는 함수는 `svc.ask_fn` 이 아니라 `Resolved.ask_fn` 이므로 스냅샷에 붙여야 어느 쪽이든 닿는다. 래퍼는 `on_event` 를 받는 호출에서만 사본을 저장소에 넣고(마스킹 뒤) `pg_trace` 를 낸 뒤 원래 `on_event` 로 넘긴다. 없던 `on_event` 를 만들어 넣지 않고, 원래 `on_event` 가 던진 예외는 그대로 통과시키고, 저장소 쪽 오류는 질의에 영향을 주지 않는다. 애드온 질의는 `Job.route` 에 손대지 않으므로 트레이스가 없다. 래퍼는 원래 함수의 서명(`inspect.signature`)을 그대로 보여야 한다(`_accepts` 가 인자 이름으로 기능을 켠다) `[관찰]` P-25.
- **실패 기록**(`playground._failure_noted`): 입구가 경로 스냅샷의 실행 함수를 한 번 더 감싸, 실패한 호출마다 서비스 로그 한 줄 `질의 실패 <qid> <오류 코드>[ <오류 상세>]` 과 트레이스 이벤트 `failure`(`subtype`=오류 코드, `err_detail`)를 남긴다. 서비스가 마무리 때 쓰는 `오류(<코드>) <qid>` 줄에는 상세가 없어서 같은 qid 로 한 줄을 더 두는 것이고, 이 줄은 질의 기록의 `log` 에도 같이 붙는다. 오류 상세는 `<소문자 종류>:<이름>` 모양(64자 이름, 영숫자와 `._-:?`)일 때만 올린다. 애드온 질의는 입구를 거치지 않으므로 이 줄이 없다. 결과는 그대로 돌려주고 기록 쪽 오류는 질의에 영향을 주지 않는다.
- **트레이스 저장소**(`playground_trace.TraceStore`): 메모리 전용, 최근 30질의, 질의당 이벤트 500개(끝 신호 `result` 와 `failure` 는 상한을 넘어도 남긴다), 이벤트 본문 필드(입력·본문·텍스트)마다 8KB, 질의당 본문 합계 1MiB. 알려진 필드만 옮기는 허용 목록이다. 디스크에 남기지 않는다 `[설계 판단]` P-08, P-26.

### 3.2 원시 이벤트 보기와 마스킹

- `GET /api/playground/trace/<qid>` 는 요약을, `?raw=1` 은 도구 입력·결과 본문·모델 텍스트 전체(마스킹 뒤, 필드당 8KB)를 준다. 요약 보기의 이벤트는 SSE 의 `pg_trace` 와 같은 모양이고 텍스트는 앞 240자뿐이다. 화면은 기본으로 접어 둔다 `[설계 판단]` P-19, P-30.
- 표시 전 마스킹(서버에서, 저장소에 넣을 때 한 번, 자르기보다 먼저): `secret_mask.mask_secrets`(토큰·Bearer·키=값 비밀, 규칙은 `wask/secret_mask.py` 하나이고 `file_log` 가 같은 이름으로 다시 내보낸다 `[관찰]`) → UNC·드라이브·`/home`·`/Users` 경로를 `<경로>` 로(드라이브 뒤 `Users` 폴더 아래 이름에 공백이 든 경로는 이름(낱말 셋까지) 뒤 첫 구분자까지 한 덩어리) → 환경 변수의 사용자 이름(`USERNAME`, `USER`)과 홈 폴더 이름이 나오면 `<사용자>` 로. 캐릭터명은 들어오지 않는다: 질의에 캐릭터 이름 자리가 없고, 사용자 정보로 고른 프로필 파일에도 이름이 없다 `[관찰]` `profiles.py`. 이벤트의 이름·ID 문자열도 같은 마스킹을 지난다(마스킹 전 256자로 줄이고 저장은 80자).
- 긴 입력: 비밀 값 정규식은 입력이 길면 시간이 제곱으로 늘어난다. 마스킹 전에 필드마다 8KB, 이벤트 하나에서 12KB 까지만 줄이고(마지막 공백에서 끊어 잘린 토큰이 남지 않게 한다), 마스킹은 저장소 잠금 밖에서 하며 `MASK_INPUT_MAX`(1024자) 조각으로 나눠 가린다. 조각은 공백·구분 글자 바로 뒤에서 나누고 비밀 이름 직후에서는 나누지 않으며, 비밀 이름 뒤에 연 따옴표 값이 조각 끝에서 닫히지 않으면 다음 조각의 닫는 따옴표까지 가린다. 구분 글자 없이 이어진 긴 덩어리는 조각째 가린다 P-28.
- 시험: 비밀 모양·경로·사용자 이름을 넣은 가짜 이벤트가 API 응답과 SSE 어디에도 원문으로 나오지 않는지(6.4).

### 3.3 제공자·모델 상태 표시

- playground 머리에 "실행: <경로 이름> · <모델> · <상태>" 한 줄과 가짜 실행기 배지(`--fake`)를 둔다.
- 값은 36e 의 `GET /api/providers` 를 읽기만 한다 `[인용]` 36e 6.1: `selection{route, model}`, `ready`, `setup{needed, reason}`, `routes[]`(`id`, `label`, `status.state`, `gate{passed, reason}`, `models[]`). 경로 id 는 `claude.oauth`, `claude.cli`, `gemini.agy`, `codex.cli` 다.
- `ready=false` 면 보내기를 막고 `setup.reason` 에 맞는 한 줄과 "모델 선택으로" 버튼(`/?view=providers`)을 보인다. 36e 의 첫 실행 가드는 `?view=playground` 도 막으므로 보통 이 상태로 들어오지 않는다 `[인용]` 36e.
- 36e 가 병합되기 전이나 응답이 404 면 `capabilities.executor`(`route_id`, `model`, `fake`)로 대신한다.

### 3.4 같은 질문을 다른 제공자로 다시 묻기 (선택)

- 기록 상세에 "다른 제공자로 다시 묻기" 버튼. 같은 텍스트·컨텍스트로 새 질의를 만들고 `options.route`(경로 id)와 `options.model` 을 지정한다. 결과 두 개를 나란히 보인다(줄, 신뢰도, 시간, 비용, 도구 수).
- 서비스의 `ask_fn` 은 하나이고 경로별 실행 함수는 연결 계층이 만든다 `[관찰]`. `wask/connect/runtime.py` 의 `ConnectRuntime.resolve(route=None, model=None) -> Resolved(route, model, cache_route, ask_fn, gate)` 를 입구가 부른다. 입구는 `options.route`(와 `options.model`)가 있으면 접수 때 `resolve(route, model)` 스냅샷을 한 번 잡아 `Job.route` 에 넣는다(`model` 이 없으면 그 경로의 선택·기본 단계. 단계는 접수 때 제공자 목록으로 구체 모델이 되고 목록이 없으면 모델 인자 없이 실행한다, 36e 2.5). tap 래퍼는 그 스냅샷의 `Resolved.ask_fn(q, **kw)` 에 붙는다. 접수 뒤 선택·상태가 바뀌어도 그 질의는 그 경로·모델로 실행된다(P-24).
- 거부는 세션·질의 ID·기록을 만들기 전에 끝난다. 순서: 요청 형식(400) → 멈춤·같은 세션 진행 중·대기 상한 → 첫 실행 가드(`ready=false` 면 409 `setup_required`, 지정 질의에도 같다) → 경로 해석과 매 추론 전 Gate. 코드 표:

| 상태 | `error` | 뜻 |
|---|---|---|
| 400 | `bad_query`(`field=options.route`·`options.model`·`options.effort`) | 값이 문자열이 아니거나, `model`·`effort` 만 있고 `route` 가 없다 |
| 400 | `invalid`(`field=options.route`) | `routes` 매니페스트에 없는 경로 id |
| 409 | `setup_required`(`reason`) | 활성 선택의 준비 상태가 거짓(36e `setup.reason`: `no_selection`, `logged_out`, `not_installed` 등) |
| 409 | `route_unsupported` | 연결 계층이 없는 서비스(가짜 실행기·헤드리스)에서 경로를 지정했다 |
| 409 | `invalid`(`field=options.model`·`options.effort`, `route`) | 그 경로의 단계 id·깊이 id 가 아닌 값(깊이를 모르는 경로의 `high` 포함) |
| 409 | `adapter_missing`, `policy_blocked`, `cli_missing`, `cli_version_unsupported`, `auth_required`, `model_unresolved`(`route`) | 매 추론 전 Gate 거부. 36e 2.3 의 분류 코드를 그대로 쓴다 |
| 409 | `notice_required`(`route`, `notice{group, key, version}`) | 고지 확인이 없거나 문안 버전이 낡았다(Gate 는 `policy_blocked` 와 고지 정보를 함께 주고 입구가 이렇게 말한다) |

- 매니페스트 `selectable=false` 경로도 이 지정으로는 쓸 수 있다(Gate 의 추론 전 검사는 `selectable` 을 보지 않는다, 36e A-17). 경로 목록의 켜짐은 카드 `selectable`(어댑터 있음, 차단 밖, 연동 상태, 36e 4.4)을 따른다. 어댑터가 없는 경로는 어느 길로도 막힌다. 다른 경로로 폴백하지 않는다.
- 경로 id 가 매니페스트에 있는 ask 는 감사 로그의 `provider` 자리에 그 id 가 남는다(모델·질문·질의 ID 는 받는 자리가 없다). 트레이스 항목의 `prompt` 에 `route`·`model`·`pinned`, 서비스 로그의 접수 줄에 `경로 <id>|<모델>` 이 남는다.
- `GET /api/playground/capabilities` 의 `connect` 는 연결 계층이 없으면 `null`, 있으면 `{ready, setup{needed, reason}, routes[{id, label, ready, reason, web}]}` 이다. `ready`·`setup` 은 `GET /api/providers` 의 같은 이름과 같은 계산(`ConnectRuntime.readiness()`)이고, `routes[].ready` 는 그 경로를 지정한 질의가 지금 매 추론 전 Gate 를 지나는지, `reason` 은 실패 코드(위 표의 Gate 거부 코드), `web` 은 그 경로의 실행기가 웹 검색·페이지 읽기를 제공하는지(`caps.web=="client"` 에서 파생한 boolean, 36a 6.1)다. 질문 화면은 질의가 가는 경로(지정한 경로, 없으면 설정에서 고른 기본 경로)의 `web` 이 `false` 면 "이 경로는 웹 검색을 쓸 수 없습니다." 한 줄을 보이고, 서버가 알려 주지 않으면 말하지 않는다.
- 경로를 지정한 질의는 옵션과 무관하게 답 캐시를 읽지도 쓰지도 않는다(서비스의 `cache_route` 는 하나이고, 36e 도 playground 답을 캐시에 쓰지 않기를 권한다) `[설계 판단]` P-17.
- 36e B1 병합 전에는 버튼을 숨긴다.

### 3.5 질문 취소

- G1(지금 코드로 되는 것): 입구가 `svc.giveups` 에 넣고 `_kill_active` 를 부른다(`on_giveup` 과 같은 순서). 결과: 시작 전이면 `skipped`(비용 0), 실행 중이면 `suppressed`(결과는 기록에만, 캐시 쓰기 없음. playground 는 기본이 쓰기 끔이고, 취소한 질의는 입구가 `_nocache` 에 넣는다), 이미 끝났으면 `finished`.
- HTTP 규칙 P-31: 본문은 `{"qid": "<질의 ID>"}` 키 하나뿐이다(다른 키가 있거나 객체가 아니면 400 `bad_query` `field=body`, `qid` 가 문자열이 아니거나 입구가 내는 질의 ID 모양이 아니면 400 `field=qid`). 모양이 맞으면 항상 200 이고 `result` 는 `skipped`·`suppressed`·`finished`·`unknown`(입구가 낸 적 없는 ID) 중 하나다. 취소는 ask 키의 속도 한도를 받지 않는다.
- 실행 중인 자식은 끝나지 않는다는 사실을 화면 문구로 밝힌다: "취소했습니다. 이미 시작한 조사는 끝날 때까지 돌고 결과는 보이지 않습니다."
- G5(별도): `_work` 단일 경로에 `proc_holder` 를 넘기고 취소 때 `claude_runner.kill_tree` 로 끝낸다. `_work` 는 `EPOCH_SERVICE_NAMES` 밖이지만 `CACHE_SCHEMA` 주석이 말하는 "저장 전 조립 경로"에 있어 앵커 시험과 골든을 다시 돌리고, 게임 질의의 `GIVEUP` 동작도 바뀐다(실행 중 취소가 실제 종료가 된다). 그래서 사용자 확인 뒤 별도 묶음으로 한다 P-10.

### 3.6 후속 질문

- 세션 이력: `playground` 가 세션 코드별로 최근 4턴(질문 200자, 답 요약 400자)을 메모리에 둔다. 질의가 `done` 이면 질문과 줄을 넣는다.
- `options.followup` 이 켜져 있으면 입구가 그 이력을 `history` 로 넣는다(1.5). 하네스 변경 없음 `[관찰]`. 캐시 생략은 입구가 `on_q` 와 같은 판정으로 한다(2.1 의 7). 기본 켬 `[설계 판단]` P-09.
- "새 대화" 버튼은 새 세션 코드를 만든다. 서비스 재시작 뒤에는 세션 이력이 비어 있다(기록은 질문 이력에 남는다).

## 4. FE 설계

### 4.1 화면 구성 (`?view=playground`, 1280px 데스크톱)

**현재 화면은 일반 챗 한 열이다**(상단 경로·모델 선택, 사용자 정보 선택(2.11)과 새 대화, 가운데 대화 열, 하단 입력창, 입력창 옆 `로컬 데이터` 한 줄). 캐릭터 값은 보내지 않고, 아래 도식의 컨텍스트·트레이스 패널과 세션 이력 목록은 화면에 없다 `[설계 판단]`.

```
┌ 상단 바(기존: 연결·게임 상태·테마) ────────────────────────────────────────────┐
├ 보기 탭(기존 + "playground") ──────────────────────────────────────────────────┤
│ 머리: 실행 <제공자·모델·로그인> [가짜 실행기]  도구: 웹 DB ● 로컬 DB ○ 위키 ● … │
├──────────────┬──────────────────────────────────┬──────────────────────────────┤
│ 컨텍스트 패널 │ 채팅 목록                          │ 트레이스 패널                  │
│ (260px)      │ (가변)                             │ (380px, 접기 가능)             │
│ 가정 캐릭터   │  질문 말풍선 → 답(줄, 한 줄 요약,  │ 단계 막대(stages·marks)        │
│ 종족·진영    │  신뢰도, 출처, 비용·시간)          │ 도구 호출 표(calls)            │
│ 직업·레벨    │  진행 중: 단계·확인된 사실         │ 프롬프트 요약                  │
│ 지역·경험치  │  [취소] [다시 묻기] [상세 보기]     │ 토큰·비용                      │
│ 옵션 버튼    │                                    │ 원시 이벤트(접힘, 마스킹)      │
│  캐시 읽기   ├──────────────────────────────────┤                              │
│  캐시 쓰기   │ 입력창(200자 카운터) [보내기]       │                              │
│  페르소나    │ 의도: 자유 질문 | 사냥터 | 성장     │                              │
│  후속 질문   │ [새 대화]                           │                              │
└──────────────┴──────────────────────────────────┴──────────────────────────────┘
```

- **요청 번호·대화 번호**: 답 말풍선 바닥에 요청 번호(서비스가 낸 질의 ID `PL0xxx-nnn`, 새로 만들지 않는다)를 작은 고정폭 글자로 보이고 `복사` 버튼과 `기록` 링크(`/api/query/<qid>`)를 둔다. 상단 바 아래에는 대화 번호(세션 코드)가 같은 모양으로 보인다(대화가 시작된 뒤). 복사는 클립보드에 쓰고, 안 되면 번호 글자를 선택해 두어 직접 복사하게 한다(`선택됨(Ctrl+C)`). 이 화면에는 이전 대화 목록과 내려받기가 없고, 대화 목록 API(`GET /api/playground/sessions`)가 `session`·`last_qid` 를 준다.
- **오류 말풍선**: 오류 안내문 옆에 오류 코드(`isolation_violation` 등)를 작게 붙이고, 질의 기록에 오류 상세가 있으면 `위반 도구: <이름>`(`item:` 은 `위반 항목`)을 다음 줄에 보인다. 오류 코드가 있는데 답은 나온 질의(확인된 사실로 답함 등)는 바닥에 코드와 상세를 작게 남긴다. 화면 판단은 `playground.js` 의 순수 구간(`errDetailText`, `turnErrDetail`)이다.
- 답 본문은 기존 질문 상세의 렌더 규칙(줄, 참조 토큰, 보고서 섹션)을 따른다. 재사용이 어려우면(4.2) 줄과 한 줄 요약만 그리고 "질문 상세에서 보기" 링크(`?view=report&qid=…`)로 넘긴다 `[설계 판단]` P-13.
- 두 테마(얼라이언스·호드)와 라이트·다크에서 같은 배치. 모바일 폭은 검증하지 않는다.

### 4.2 기존 대시보드에 등록하는 방법

- 사실: `app.js` 는 3,300줄이 넘는 IIFE 하나이고 보기는 `?view=` 쿼리로 고르며 탭을 누르면 페이지를 새로 읽는다. `h`, `mark`, `RENDER`, `panels`, `writeFetch`(P5a) 는 IIFE 안에 있어 다른 파일이 쓸 수 없다 `[관찰]`.
- 권고(36e 도 같은 등록부를 쓴다 `[인용]` 36e 6.4): **작은 등록부를 노출**한다. 등록부는 36e B4 가 `app.js` 에 넣었다(`createRegistry`, `makeWriteFetch`, `window.WaskDash`). G3 는 그것을 이 명세대로 쓴다. `app.js` 가 `window.WaskDash = Object.freeze({ registerView, writeFetch, onSse })` 를 만들고, `playground.js` 가 로드되면 `WaskDash.registerView('playground', mount)` 를 부른다. `registerView` 는 그 패널이 이미 만들어져 있으면 바로 `mount(panel.body)` 를 부르고 아니면 만들 때 부른다.
- 순서 함정: 두 스크립트 모두 `defer` 면 `app.js` 의 `start()` 는 `readyState` 가 `interactive` 라 즉시 실행되고 `playground.js` 는 그 뒤에 실행된다 `[추정]`(브라우저의 defer 규칙). 그래서 `app.js` 가 `playground.js` 를 부르는 방향이 아니라 등록부 방향이어야 한다.
- SSE: `playground.js` 는 자기 `EventSource` 를 열지 않는다(창마다 서버 스레드가 하나 는다). `app.js` 의 `connect()` 가 `pg_trace` 와 기존 이벤트를 `onSse` 구독자에게 넘긴다.
- 도움 함수(`h` 등)는 `playground.js` 안에 작게 다시 둔다(30줄 안팎). `app.js` 에서 더 내보내지 않는다(결합을 늘리지 않는다).

### 4.3 파일과 변경 줄 수

| 파일 | 종류 | 변경 | 줄 수(추정) |
|---|---|---|---|
| `tools/wowf_ask/dashboard/playground.js` | 새 | 보기 전체, 입력·컨텍스트·트레이스·원시 이벤트, 토큰 재시도 | 600~900 |
| `css/dashboard-playground.css` | 새 | 세 칸 배치, 말풍선, 트레이스 표. 색은 `wow.css` 변수만 | 150~250 |
| `tools/wowf_ask/dashboard/app.js` | 수정 | `VIEWS` 한 항목, `PANEL_TITLE` 한 항목, `RENDER` 한 항목, `buildLayout` 의 패널 생성 분기(3줄), 등록부(10줄), `connect()` 의 전달(3줄), 질문 이력의 `playground` 배지(3줄) | 약 22 |
| `tools/wowf_ask/dashboard/index.html` | 수정 | `<script src="/static/playground.js" defer>` 한 줄, CSS 링크 한 줄 | 2 |
| `tools/wowf_ask/dashboard/dev_mock.py` | 수정 | playground API·SSE 가짜 응답(서버 없이 화면 개발) | 60~100 |
| `tools/wowf_ask/dashboard/README.md` | 수정 | 보기 표와 용어집에 playground | 5~10 |

- CSS 를 새 파일로 두는 것은 `dashboard.css` 와의 충돌을 피하려는 것이다. 와스크 CSS 원천(`css/`, docs/35)의 파일 목록 규칙과 랜딩 공유 여부를 G3 착수 때 확인한다 `[미검증]` P-14.
- 기존 시험의 범위: `test_dashboard` 의 용어집 검사는 `index.html`·`app.js`·CSS 를 읽고, CSP 규칙(HTML 문자열 삽입 금지 등) 검사도 `app.js` 를 본다 `[관찰]`. `playground.js` 를 두 검사 대상에 더해야 한다(G3). wheel 목록(`testdata/wheel_files.txt`)의 `@folder wask/resources/dashboard/` 규칙은 `.js` 를 받으므로 새 JS 는 통과하고, 새 파이썬 모듈과 새 CSS 파일은 목록에 한 줄씩 더한다(CSS 는 `wask/resources/css/dashboard.css` 처럼 파일 단위로 적혀 있다) `[관찰]`.

### 4.4 접근성과 키보드

- 입력창: `Enter` 보내기, `Shift+Enter` 줄바꿈 없음(한 줄 질문, 200자), `Esc` 로 진행 중 질의 취소 확인. 보내는 중에는 보내기 버튼을 `aria-disabled` 로.
- 채팅 목록은 `role="log"`, `aria-live="polite"`. 진행 단계 변화는 한 질의에 한 번씩만 읽힌다(단계 이름만).
- 트레이스 패널은 `<details>`(원시 이벤트)와 표 머리 `scope` 를 쓴다. 탭 순서: 컨텍스트 → 옵션 버튼 → 입력창 → 보내기 → 채팅 → 트레이스.
- 옵션은 토글 버튼(`aria-pressed`). 화면 문구는 대시보드 용어집(합쇼체 안내, `~기` 버튼)을 따르고, 이 요소들은 화면과 문서에서 "버튼"으로 부른다.

### 4.5 보안

- 서비스는 127.0.0.1 에만 묶이고 Host 검사(421)를 한다 `[관찰]`.
- 쓰기(`/api/playground/ask`, `/cancel`)는 P5a 의 W1~W7 을 그대로 지난다: POST 만, 자기 출처 Origin, `Sec-Fetch-Site: same-origin`, `GET /api/csrf` 로 받은 `X-Wowf-Token`, `application/json` 과 본문 상한(ask 4KB, cancel 256B), 속도 제한, 감사 로그(`audit.jsonl` 에 action·결과 코드만, 질문 원문 없음) `[관찰]` P5a 작업 트리.
- 읽기(`capabilities`, `sessions`, `trace`)는 GET 이고 Host 검사만 받는다. 트레이스 본문은 마스킹 뒤 값만 나간다. 다른 사이트의 페이지가 GET 으로 읽는 것은 CORS 헤더가 없어 막힌다 `[추정]`.
- 화면은 모델·도구에서 온 문자열을 `textContent` 로만 넣는다(CSP `script-src 'self'; style-src 'self'`) `[관찰]` `app.js` 머리 주석.

## 5. API 와 서비스 코드 변경 구역

### 5.1 API 표

| 메서드·경로 | 종류 | 요청 | 응답 | 보안 |
|---|---|---|---|---|
| `POST /api/playground/ask` | 쓰기 | 2.2 | 202 `{qid, session, status, queue, ctx_label, tools, profile}` | W1~W7, 키 한도 6/60초(7번째 429), 본문 4KB(4097바이트부터 413) |
| `POST /api/playground/cancel` | 쓰기 | `{qid}` | 200 `{qid, result}` | W1~W7, 본문 256B(257바이트부터 413) |
| `GET /api/playground/capabilities` | 읽기 | - | 2.8 | Host |
| `GET /api/playground/sessions` | 읽기 | - | `[{session, turns, last_qid, t}]`(질문 원문 없음) | Host |
| `GET /api/playground/trace/<qid>` | 읽기 | `?raw=1` | `{qid, prompt, events[], truncated, dropped}` | Host, 입구가 내는 질의 ID 모양만(그 밖·기록 없음은 404), `raw` 는 0·1 한 번만(그 밖은 400) |

- 쓰기 경로에 `GET` 은 읽기 분기에서 404 다. 읽기 경로(`capabilities`, `sessions`, `trace`)에 쓰기 메서드는 405 이고 `Allow: GET` 이다. 쓰기 경로의 405 는 `Allow: POST` 이고 `GET` 을 넣지 않는다(확장 모듈의 `reads(path)` 가 False 인 경로) P-30.
- `capabilities`·`sessions` 는 쿼리 문자열이 있으면 404 다. 입구가 설치되지 않은 서비스는 읽기·쓰기 모두 404 다.
| `GET /api/query/<qid>`, `/report` | 읽기(기존) | - | 기존 상세·리포트 | 기존 |
| `GET /api/stream` | SSE(기존) | - | 기존 이벤트 + `pg_trace` | 기존 |

이름 규칙: playground 는 `/api/playground/` 아래만 쓴다. 36e 의 경로(`/api/providers…`, `/api/login…` 등, 36e 가 정한다)와 겹치지 않는다.

### 5.2 변경 구역

| 파일 | 구역 | 변경 | 줄 수 | 앵커 |
|---|---|---|---|---|
| `wask/playground.py` | 새 | `Entrance`(접수 때 `Job.route` 스냅샷에 tap 을 붙인다), `SlotGate`, 세션, `capabilities`, `main`(헤드리스) | 500~700 | 새 모듈이므로 `EPOCH_EXCLUDED` 에 넣는다 |
| `wask/playground_api.py` | 새 | 대시보드 확장 모듈(`write_route`, `methods_for`, `reads`, `available`, `handle`): 쓰기 둘과 읽기 셋의 HTTP 처리 | 140 | `EPOCH_EXCLUDED`(P-26) |
| `wask/playground_trace.py` | 새 | `TraceStore`(저장소·tap), 마스킹(`mask`, `mask_secrets_long`), `prompt_summary` | 350 | `EPOCH_EXCLUDED`(P-26) |
| `wask/secret_mask.py` | 새 | 비밀 값 가리기 규칙(`mask_secrets`, `MASK_INPUT_MAX`). `file_log` 가 같은 이름으로 다시 내보낸다 | 65 | `EPOCH_EXCLUDED`(P-27) |
| `wask/service.py` | `EPOCH_EXCLUDED` | `"wask/playground.py": "playground 입구·트레이스(답 조립 순서를 바꾸지 않는다)"` | 1 | 이 사전은 epoch 재료가 아니다 `[관찰]` `compute_cache_epoch` |
| `wask/service.py` | `_serve` | `pg = playground.install(svc)`(슬롯 래퍼, tap 래퍼 설치), `dashboard_server.start(..., playground=pg)` | 3~4 | `_serve` 는 재료가 아니다 |
| `wask/dashboard_server.py`(P5a·36e B1 위) | `API_EXTENSIONS` | B1 이 둔 확장 목록(`API_EXTENSIONS`)에 playground 모듈 한 줄을 더한다(G2). 모듈은 `write_route(path, method) -> (action, kind, max_body, rate_rule) \| None`(4튜플, `rate_rule` 은 `None` 또는 `(횟수, 초, 속도 키)`)으로 `/api/playground/ask`·`/cancel` 의 POST 를 돌려주고, `handle(handler, method, path, body, req_id) -> bool` 로 처리한다. 속도 키는 Route 별로 세는 키이며 playground 는 `playground_ask` 키 한도 6/60초를 이 세 번째 값으로 준다. `methods_for(path)`·`available(server)` 는 없어도 되는 선택 함수이고, 확장 모듈이 없거나 `available` 이 거짓이면 감사 전에 404 다. `_write()` 가 W1~W7 판정을 끝낸 뒤에만 `handle` 을 부르고 이미 읽은 본문을 넘긴다. 판정 거부는 `_deny` 가, 처리 결과의 감사는 `handler.finish_write` 가 남긴다. GET(`capabilities`, `sessions`, `trace`)은 `do_GET` 의 기존 분기 뒤에서 같은 목록으로 넘어온다(36e 6.1) | 1 | 재료 아님(`EPOCH_EXCLUDED`) |
| 같은 파일 | `/api/stream` | 고치지 않는다(버스 이벤트를 이름과 상관없이 흘린다 `[관찰]`) | 0 | |
| `testdata/wheel_files.txt` | 목록 | `wask/playground.py` 한 줄(G1), `wask/resources/css/dashboard-playground.css` 한 줄(G3, CSS 는 파일마다 적는다) | 2 | |
| `wask/service.py` | `on_q`, `bind_profile`, `DETAIL_KEYS` | 프로필 싣기를 `bind_profile` 로 뽑아 `on_q` 와 입구가 같이 부른다(애드온 동작 같음), 상세 키 `profile` | 25 | `on_q`·`bind_profile`·`DETAIL_KEYS` 는 `EPOCH_SERVICE_NAMES` 밖이다 `[관찰]` 본문 해시 불변 |
| `wask/qhistory.py` | `PERSIST_KEYS` | `profile`(`{used, id6}`) | 1 | 재료 아님 |
| `tools/wowf_ask/dashboard/*`, `css/` | 4.3 | | 4.3 | 재료 아님 |

`on_q`, `_work`, `_finish`, `_on_lines`, `DeepProgress` 는 G1~G3 에서 고치지 않는다. G4a 는 `_note_slot_errors`·`state`·시작 로그만, G5 는 `_work` 한 구역만 고친다.

### 5.3 앵커 불변 논증과 영향 평가

- 앵커 값(통합 브랜치 `a6a47b6`) `[관찰]`: `SYSTEM_PROMPT` sha12 `62daab772287`(`test_prompt_hashes` 통과), `CACHE_SCHEMA 3`, `EPOCH_SERVICE_NAMES` 본문 해시 **`39dd3875000d451e`**, 답 캐시 epoch(DB 없음, 빈 위키 폴더 재료) **`e0684fc534b8`**(`test_playground` 의 `EPOCH_BASELINE`).
- 36c 3.3·12절이 적은 `2ecca5dae80e2413`·`a1760857daba` 는 `36cc0d7`·`4adc5ed`·`51d0d53` 에서 같은 계산이 내는 값이다. 정리 커밋 `a88c39d`(stale 문서·이력 주석 제거, "동작 변경 없음") 이후의 본문 해시는 `5cda3634d7f72b34` 이고, 해시되는 메서드 본문의 주석이 지워진 것으로 보인다 `[추정]`. epoch `e0684fc534b8` 는 36e 의 실행기 주입(`claude_runner.py`·`prompts.py`)과 에포크 묶음(도구 서버 하드닝, claude.cli 추론 깊이, 퀘스트 답 골격·report 채움, 퀘스트 소제목 정규화, 캐시 저장 전 신뢰도 강등과 `CACHE_SCHEMA` 3, 본문 없는 도구 결과를 근거로 세지 않는 강등(G2))을 포함한 값이다 `[관찰]`. 이 문서의 불변 조건은 "구현 착수 때의 기준 값에서 바뀌지 않는다"이고, 지금 기준은 위 `[관찰]` 값이다.
- epoch 재료는 `CACHE_SCHEMA`, `EPOCH_FILES` 의 이름과 바이트, `service.py` 안 `EPOCH_SERVICE_NAMES` 의 소스 구간, DB 크기·수정 시각, 위키 최신 수정 시각이다 `[관찰]` `compute_cache_epoch`. G1~G3·G4a 는 이 가운데 어느 것도 바꾸지 않는다. 새 모듈은 `EPOCH_EXCLUDED` 에 넣는다(`test_cache_route.EpochMaterialTest` 가 새 모듈의 분류를 요구한다 `[관찰]` 주석).
- 호출 순서: playground 질의도 `_work` 의 같은 순서(`_attribute` → `_finalize` → `_ground` → 근거 없는 답의 신뢰도 강등 → `cache.put`)를 지난다. 입구는 그 순서를 바꾸지 않고 큐에만 넣는다. 그래서 `CACHE_SCHEMA` 를 올릴 이유가 없다 `[추정]`.
- 각 묶음 병합 전 확인 명령(36c 3.3 과 같은 식): `tools/wowf_ask` 에서 `python -X utf8 -m unittest test_prompt_hashes test_cache_route test_argv_golden test_rawloop_golden test_executor_boundary`, 그리고 36c 3.3 의 `EPOCH_SERVICE_NAMES` 본문 해시 한 줄 명령의 출력이 착수 때 기준 값(지금 `39dd3875000d451e`)과 같은지.
- 앵커에 닿는 묶음: G4b(`claude_runner.py`, `local_mcp.py` → epoch 1회 변경, 프롬프트 골든 갱신), G5(`_work`, epoch 불변이 예상되지만 원시 루프·argv 골든과 GIVEUP 시험 재확인). 둘 다 "의도한 변경"으로 기록하고 사용자 확인 뒤 한다.

## 6. 시험 계획

### 6.1 가짜 실행기 종단 시험 (`test_playground.py`, 새 파일)
- 서비스 객체(게임 폴더 없음, DB·위키·프로필 없음, `make_fake_ask`)와 `playground.install` 로: 제출 → `query`·`stage`·`progress`·`answer` 이벤트 → 기록 `done`. 질의 ID 접두 `PL0`, `state().game.connected` 가 거짓으로 남는지, `stats["frames"]` 0, 슬롯 쓰기 0회(SlotGate 를 지난 내부 저장소 호출 수).
- 캐시: 기본(읽기·쓰기 끔)에서 `cache.put` 0회, 쓰기 켬에서 1회, 같은 질문 두 번째에 읽기 켬이면 `cached=True`. 후속 질문은 쓰기 켬이어도 0회.
- 예산 초과 → `daily_budget`. 멈춤 → 409. 세션 중복 → 409 `busy`.
- 취소: 시작 전(작업 스레드를 가짜 긴 질의로 붙잡은 상태) → `skipped`, 실행 중 → `suppressed` 와 캐시 0회.
- 게임 질의와 섞기: 같은 서비스에 애드온 프레임 질의와 playground 질의를 번갈아 넣어 슬롯은 애드온 질의만, 이력은 둘 다.
- tap: 게임 질의의 `on_event` 는 그대로(이벤트 수 동일), playground 질의만 트레이스 저장소에 쌓인다. 래퍼의 서명이 원래와 같아 `_accepts` 판정이 같다.
- 비공개 멤버 고정: 입구가 쓰는 `AskService` 멤버 이름이 있는지 검사(리팩터링 때 시험이 먼저 깨진다).

### 6.2 게임 데이터 없음 시나리오
| 시나리오 | 준비 | 기대 |
|---|---|---|
| 게임 폴더 없음 | 없는 `--game-root` | 시작, `game.connected=false`, playground 답 |
| 데이터 팩 DB 없음 | DB 없는 데이터 폴더 | capabilities 의 로컬 DB 끔과 이유, 근거 검증 끔, 답 |
| 위키 없음 | 위키 폴더 없는 자원 | 위키 끔과 이유 |
| 게임 API 사전 없음 | 사전 없는 자원 | playground 영향 없음(원래 끔) |
| 슬롯 폴더 없음 | 없는 `--slots-root` | playground 질의에 슬롯 오류 로그 0줄 |
| 이름 사전·프로필 없음 | 빈 데이터 폴더 | 답, 한국어 이름 채움은 로컬 DB 가 있을 때만 |
| MCP 직접 호출 | `local_mcp --db <없는 파일>`, `wiki_mcp --wiki-dir <빈 폴더>`, `state_mcp --profile <없는 파일>`, `game_mcp --rpc-dir <빈 폴더> --timeout 1` 에 stdio JSON-RPC 로 `tools/call` | 각 오류 결과의 `isError`, 문구, 응답 시간(game 은 1초 뒤 timeout). 가짜 실행기가 MCP 를 띄우지 않으므로 이 시험이 따로 있어야 한다 |

### 6.3 FE 화면 시험
- `test_dashboard` 확장: `playground.js` 의 순수 구간(요청 본문 조립, 컨텍스트 문장, 오류 문구 매핑, 접두 판정)을 node 로 실행하는 `@pure-start` 구간, CSP 규칙·용어집 검사 대상에 `playground.js` 추가.
- playwright: `file:` 은 막히므로 로컬 http 서버로 연다. (가) `dev_mock.py` 의 가짜 API·SSE, (나) 실제 `--fake` 서비스(임시 데이터 폴더). 1280px, 두 테마 × 라이트·다크 스크린샷, 키보드만으로 보내기·취소·옵션 토글, 원시 이벤트 펼침, 토큰 거부(403 `bad_token`) 뒤 한 번 재시도.
- `test_pgdebug.py`: 요청 번호·대화 번호·복사 버튼·오류 코드·오류 상세가 말풍선에 그려지는지(가짜 DOM 으로 `playground.js` 전체를 node 로 실행), 가짜 agy·codex 의 격리 위반 시나리오가 `timing.err_detail` 을 싣는지, 하네스(`claude_runner.ask`)·서비스 기록·`GET /api/query/<qid>`·영구 기록·서비스 로그·트레이스에 같은 값이 오르는지, 이름 정리(길이·글자)와 인자·경로가 새지 않는지.
- 모바일 폭은 시험하지 않는다.

### 6.4 보안 부정 시험 (`test_playground_api.py`, 새 파일)
- P5a 의 `security_cases.json` 형식에 playground 두 경로를 더해 W1~W7 각각: PUT·DELETE·PATCH 등 POST 밖의 쓰기 메서드 405(`Allow: POST`), GET 은 404(읽기 분기), 다른 Host 421, Origin 없음·`null`·다른 출처 403, `Sec-Fetch-Site: cross-site` 403, 토큰 없음·틀림 403, `text/plain` 415, 4KB 초과 413, 7번째 요청 429 와 `Retry-After`, 감사 로그에 질문 원문 없음.
- 트레이스: 비밀 모양 문자열(`sk-…`, `Bearer …`, `token=…`), 드라이브 경로, 사용자 이름을 넣은 가짜 이벤트 → `trace`·`pg_trace` 응답에 원문 0건. `PL0` 가 아닌 질의 ID 로 `trace` 요청 → 404.
- 상수 고정: 본문 상한(4096·256바이트의 경계값 200/202 와 413), 키 한도(6번째까지 받고 7번째 429)를 상수 참조 없이 바이트·횟수로 시험한다. 취소 `on_event` 예외 통과, 답 캐시 조회 서명이 접수 시점 스냅샷의 `cache_route` 를 따르는지(라우터가 있는 서비스), 마스킹이 저장소 잠금 밖에서 돌고 마스킹 중인 질의가 다른 질의의 `begin`·`add`·`get` 을 막지 않는지, 조각 경계에 걸린 따옴표 값(공백 포함)이 새지 않는지를 시험한다.

### 6.5 앵커 불변 시험
- 5.3 의 명령. 새 모듈이 `EPOCH_EXCLUDED` 에 있는지(`EpochMaterialTest`), epoch 값(DB 없음·빈 위키 재료)이 착수 때 기준 값(지금 `e0684fc534b8`: 에포크 묶음(도구 서버 하드닝, claude.cli 추론 깊이, 퀘스트 답 골격·report 채움, 퀘스트 소제목 정규화, 캐시 저장 전 신뢰도 강등과 `CACHE_SCHEMA` 3, 본문 없는 도구 결과를 근거로 세지 않는 강등(G2))의 값)과 같은지.

### 6.6 bench 와의 관계
- `bench/eval_run.py` 는 서비스를 거치지 않고 러너(`claude_runner.ask`)를 직접 부른다. 그래서 salvage, 근거 기반 강등, autolink 가 점수에 들어가지 않는다 `[인용]` `eval_run.py` 머리 주석. playground(와 헤드리스 입구)는 서비스 전체 경로를 지난다.
- 둘은 대체 관계가 아니다. bench 는 문항 세트 단위 정확도·속도 측정, playground 는 한 질문의 디버깅이다. 헤드리스 입구의 `--json` 출력은 `eval_run` 결과 행과 필드 이름을 맞춰 두면(질문, 줄, 신뢰도, 도구, 시간, 비용) 서비스 경로와 러너 경로의 차이를 같은 문항으로 비교할 수 있다 `[설계 판단]` P-18.

## 7. 작업 묶음 분할표

| 묶음 | 내용 | 선행 | 고치는 파일 | 수용 기준 | 규모 | 병합 순서 | 충돌 위험 |
|---|---|---|---|---|---|---|---|
| G0 | P5a 병합(쓰기 보안 W1~W7, 설정, 감사) | - | (P5a) | P5a 의 기준 | (P5a) | 0 | - |
| G1 | 서비스 입구: `Entrance`, `SlotGate`, 세션 이력, `capabilities` 함수, 취소(억제), 헤드리스 `python -m wask.playground` | 없음(G0 와 병렬 구현 가능, HTTP 는 G2) | 새 `wask/playground.py`, 새 `test_playground.py`, `service.py`(`EPOCH_EXCLUDED` 1, `_serve` 3~4), `testdata/wheel_files.txt` 1 | 6.1 전부, 6.2 의 앞 여섯 행, 6.5, 기존 서비스 시험 전부 통과 | M | 1 | 낮음(`_serve` 의 대시보드 시작 줄은 P5a 도 고친다 → G0 뒤에 병합) |
| G2 | HTTP·SSE·트레이스: 쓰기 두 경로, 읽기 세 경로, `pg_trace`(버스 publish 만), 입구의 `Job.route` tap, `TraceStore`, 마스킹, 프롬프트 요약 | G0, G1, 36e B1(서버 위임 지점) | `wask/playground.py`, `wask/playground_api.py`, `wask/playground_trace.py`, `wask/secret_mask.py`, `dashboard_server.py`(`API_EXTENSIONS` 에 한 줄), 새 `test_playground_api.py`, P5a `security_cases.json` 행 추가 | 6.4 전부, 5.1 의 응답 모양, 감사 로그 기록 | M | 36e 7.2 순서(B4 뒤) | 낮음(B1 뒤 위임 줄만) |
| G3 | FE 뷰: `playground.js`, CSS, `app.js` 등록부, `index.html`, `dev_mock`, README | API 계약(5.1). 화면 개발은 `dev_mock` 으로 G2 와 병렬 | 4.3 표, `testdata/wheel_files.txt`(CSS 한 줄) | 6.3 전부, 두 테마 1280px 확인, 키보드 조작 | M | 3 | 중간(`app.js` 의 `VIEWS`·`PANEL_TITLE` 한 줄 배열을 36e 도 고친다. 나중에 병합하는 쪽이 한 줄 충돌을 푼다) |
| G4a | 데이터 부재 내성(앵커 밖): 로그 파일 있음 표시, 슬롯 오류 로그 합치기, playground 오류 문구 | G1 | `service.py`(`state`, `_note_slot_errors`, 시작 로그), `app.js`·`playground.js` 문구 | 2.9 의 G4a 행, 6.2, 앵커 불변 | S | 4 | 낮음 |
| G4b | 앵커에 닿는 개선: 진짜 컨텍스트 없음(`validate_query`·`build_prompt`·캐시 키), wowlocal DB 없음 문구 | 사용자 확인 | `claude_runner.py`, `local_mcp.py`, 골든·해시 시험 | epoch 변경을 의도한 변경으로 기록, `SYSTEM_PROMPT` sha12 불변, 프롬프트 골든 갱신 근거 | M | 별도 게이트 | 높음(36e·P5b 가 `claude_runner` 를 고칠 수 있다) |
| G5 | 실행 중 취소: `_work` 단일 경로의 `proc_holder`, 취소 때 트리 종료 | 사용자 확인, 앵커 영향 평가 | `service.py`(`_work` 한 구역), 시험 | 취소 뒤 자식 프로세스 0(가짜 `Popen`), 게임 `GIVEUP` 시험 갱신, 원시 루프·argv 골든 불변 | S~M | 별도 게이트 | 중간(P5b 의 Job Object 와 같은 곳) |
| G6 | 36e 연동: `GET /api/providers` 상태 표시와 `ready=false` 안내, 경로 지정 다시 묻기(`ConnectRuntime.resolve(...).ask_fn`), 실행기 없음 안내 연결(서버 쪽은 `feat/g6` 에 구현: 입구의 resolve 스냅샷, 409 사유 코드, 캐시 0회, `capabilities.connect`) | 36e B1(연결 계층·상태 API) | `playground.py`(입구의 resolve 스냅샷, tap 의 분기), `playground.js` | 상태 표시가 `/api/providers` 값과 같다, Gate 를 지나지 못한 경로는 409, 경로 지정 질의는 캐시 0회 | S~M | 36e 7.2 순서(G4a 뒤) | 낮음 |

병합 순서는 36e 7.2 와 맞춘 한 줄이다 `[인용]` 36e: G0(=P5a) → B1 → G1 → B2 → B4 → G2 → G3 → B3a → B3b → G4a → G6 → B5·B6 → B8 → B7. G4b·G5 는 별도 게이트다. 통합 브랜치 운용은 36e 7.3 을 따른다. 위 표의 "병합 순서" 열 숫자는 36f 묶음끼리의 상대 순서다.

## 8. 36e 와의 접점

| 접점 | 36f 가 쓰는 것 | 36e 가 정하는 것 | 규칙 |
|---|---|---|---|
| API 경로 | `/api/playground/*` 만 | `/api/providers`(읽기), `/api/providers/select`(쓰기) 등 | 서로 다른 접두. 36f 는 `/api/providers` 를 읽기만 한다 |
| 서버 파일·쓰기 등록 | B1 병합 뒤 `API_EXTENSIONS` 에 playground 모듈 한 줄, 모듈의 `write_route`·`handle` | B1 이 확장 목록과 호출 규칙을 뒀다(36e 6.1) | playground 쓰기는 `_write()` 의 W1~W7 판정 뒤에만 처리되고 처리 결과의 감사는 `finish_write` 가 남긴다. 키 한도는 `write_route` 의 `rate_rule` 세 번째 값(속도 키)과 함께 준다 |
| SSE | 버스에 `pg_trace` publish 만 | `_stream` 은 그대로 | 서버 수정 없음 `[관찰]` |
| FE 보기 | `?view=playground`, `playground.js`, `css/dashboard-playground.css`, `index.html` 한 줄, `VIEWS`·`PANEL_TITLE` 한 줄씩 | `?view=providers`, `providers.js`, `css/dashboard-providers.css`, 같은 모양의 한 줄씩 | 등록부 `window.WaskDash = Object.freeze({registerView, writeFetch, onSse})` 하나를 함께 쓴다. B4 와 G3 중 먼저 통합되는 쪽이 4.2 명세대로 넣는다 |
| 상태 표시 | `GET /api/providers` 의 `selection{route, model}`, `ready`, `setup`, `routes[].status.state`·`gate`·`models` | 경로와 필드 | `ready=false` 면 "모델 선택으로" 버튼. 없으면 `capabilities.executor` |
| 설정 키 | 없음(토글은 요청 본문과 `localStorage` `wowf-pg-*`) | `selection`(경로·모델) 등 | 36f 는 `settings.json` 을 쓰지 않는다 |
| 질의 단위 경로 지정 | 입구가 접수 때 `ConnectRuntime.resolve(route, model)` 스냅샷을 `Job.route` 에 넣고, tap 이 `Resolved.ask_fn` 실행. 준비 상태는 `ConnectRuntime.readiness()`(`ready`·`setup` 은 `/api/providers` 와 같은 계산, 경로별 Gate 결과) | `wask/connect/runtime.py` | Gate 를 똑같이 지난다. 캐시 0회 |
| 앵커 | 새 파일은 `EPOCH_EXCLUDED`·wheel 목록에 넣는다 | B1 이 `EPOCH_FILES` 바이트를 한 번 바꿔 epoch 1회 이동 | 36f 의 앵커 불변 시험 기준은 착수 때(B1 뒤) 값 |
| 첫 실행 가드 | 우회하지 않는다. `ready=false` 면 보내기를 막고, 입구도 36e 의 준비 상태가 거짓이면 409 | 가드 상태와 문구(가드는 `?view=playground` 도 막는다) | |
| 트레이 메뉴 | 없음(트레이에 playground 항목을 더하지 않는다) | 트레이 메뉴 | `[설계 판단]` P-23 |

이 표는 36e(`docs/36e-default-login-impl.md` 6.1·6.4·7.2절)를 따른다. 36e 가 바뀌면 36f 쪽을 고친다.

## 9. 조정·결정 후 조정 목록

| ID | 내용 | 선택한 기본값 | 바꿀 때 영향 범위 | 결정 필요 시점 |
|---|---|---|---|---|
| P-01 | 컨텍스트 없음의 처리 | `ctx` 를 보내지 않으면 가정 캐릭터도 메타도 만들지 않고 자리표시자(`Unknown`·`Unknown`·`Unknown`·60)를 넣는다. 로컬 DB 도구의 캐릭터 고정 인자는 뺀다. 하네스 안에서 줄을 없애는 변경은 G4b | G4b 를 하면 epoch 1회 변경과 프롬프트 골든 갱신 | G4b 착수 전 |
| P-02 | 보낸 ctx 의 기본값과 받는 메타 | 캐릭터 값이 빠진 항목만 인간·얼라이언스·전사·60레벨, 메타는 지역·하위 지역·경험치%·특성 이름만 | 입구 `ASSUMED`·검증 | G3 착수 전 |
| P-03 | 답 캐시 토글 기본 | 읽기 끔, 쓰기 끔(요청마다 바꿀 수 있음) | 쓰기 기본 켬이면 가정 캐릭터 답이 게임 질의에 돌아갈 수 있음 | G1 병합 전 |
| P-04 | playground 질의 ID | 세션 코드 `PL0`+3자, `<코드>-<번호>` | 접두 판정(이력 배지, trace 의 허용 범위)과 헤드리스 입구 | G1 착수 전 |
| P-05 | 슬롯 쓰기 차단 방식 | `svc.slots` 래퍼(SlotGate) | `on_q`·`_finish` 수정 방식으로 바꾸면 `_on_lines`(epoch 재료)를 피할 수 없다 | G1 착수 전 |
| P-06 | 입구 구현 | `AskService` 비공개 멤버를 부르고 시험으로 고정 | `_admit` 추출 리팩터링은 `on_q` 구역을 바꿔 P5a·36e 와 충돌 위험 | G1 착수 전 |
| P-07 | 트레이스 수집 | 실행기 호출을 감싸는 래퍼(붙이는 자리는 P-25) | `_work` 에 분기를 넣는 방식은 `service.py` 변경이 는다 | G2 착수 전 |
| P-08 | 트레이스 보관 | 메모리만, 30질의, 500이벤트, 본문 8KB | 디스크 보관이면 개인정보 고지(`docs/privacy.md`) 개정 | G2 착수 전 |
| P-09 | 후속 질문 | 세션 이력 4턴을 `history` 로, 기본 켬. 스레드 메모리는 쓰지 않음 | 스레드 메모리를 쓰면 `_finish` 의 `written` 조건 변경 필요 | G1 병합 전 |
| P-10 | 실행 중 취소 | G1 은 결과 억제만, 실제 종료는 G5 | G5 는 게임 `GIVEUP` 동작도 바꾼다 | G5 착수 전 |
| P-11 | 동시성·속도 | 세션당 1건, playground 전체 대기 4건, 키 한도 6/60초(전역 60/60초 위) | 한도를 늘리면 게임 질의 대기 증가 | G2 병합 전 |
| P-12 | 멈춤 상태 | "질문 처리 멈춤"이면 playground 도 받지 않음(409) | 받게 하면 트레이 멈춤의 의미가 "게임 질의만"으로 바뀜 | G1 병합 전 |
| P-13 | FE 등록과 답 렌더 | `window.WaskDash` 등록부, 답 본문은 줄·요약만 그리고 질문 상세로 링크 | 렌더 공유를 원하면 `app.js` 에서 렌더 함수를 더 내보내야 함 | G3 착수 전 |
| P-14 | CSS 위치 | 새 파일 `css/dashboard-playground.css` | `dashboard.css` 에 넣으면 CSS 원천 충돌 위험, 새 파일이면 원천 목록·라이선스 표기 확인 | G3 착수 전 |
| P-15 | playground 의 도구 | wowgame 항상 끔, wowfstate 는 사용자 정보를 고른 질의에만(P-33), 나머지는 서비스 상태대로 | wowgame 을 켜면 게임 없이 호출당 15초 대기 | G1 착수 전 |
| P-16 | 일일 예산 | playground 도 같은 일일 예산에 센다 | 따로 세면 비용 상한 우회 | G1 병합 전 |
| P-17 | 경로 지정 다시 묻기 | 경로 지정 질의는 옵션과 무관하게 답 캐시를 읽지도 쓰지도 않는다(적중률 분모에도 넣지 않는다). 연결 계층이 없으면 버튼을 숨긴다(`capabilities.connect` 가 null) | G6 범위 | B1 병합 뒤 |
| P-18 | 헤드리스 입구 | `python -m wask.playground ask` 포함, `--json` 필드를 `eval_run` 결과 행과 맞춤 | 빼면 화면 없는 시험 수단이 줄어듦 | G1 착수 전 |
| P-19 | 원시 이벤트 보기 | 기본 접힘, 서버에서 마스킹(`mask_secrets` + 경로 + 사용자 이름) | 마스킹 규칙 추가 시 6.4 시험 갱신 | G2 착수 전 |
| P-20 | 질문 이력의 구분 표시 | `PL0` 접두로 `playground` 배지, 기록 필드는 늘리지 않음 | 필드를 늘리면 `SUMMARY_KEYS`·`PERSIST_KEYS` 변경 | G3 착수 전 |
| P-21 | 기록 남김 | playground 질의도 질의 기록·비용 기록에 남김(질문 원문 포함, 로컬) | 남기지 않으면 리포트 기능이 playground 에서 안 됨 | G1 병합 전 |
| P-22 | 배포 범위 | 정식 배포에도 포함(로컬 전용, 기능 완결성 요구). 개발 전용 스위치 없음 | 개발 전용이면 NPC 수집처럼 로컬 스위치와 문서 비공개 | G3 병합 전 |
| P-23 | 트레이 메뉴 | playground 항목을 더하지 않음 | 더하면 36e·P4c 트레이 메뉴 7항목 변경 | G3 병합 전 |
| P-24 | `internal` 500 과 `Job.route` None 대체 | 입구가 접수 도중 예외를 `internal`(500)로 끝내 기록·세션·대기 수를 풀고, 입구가 낸 모든 Job(경로 지정 여부와 무관)은 접수 때 잡은 스냅샷을 `Job.route` 에 넣어 접수 시점 고정이 걸린다. `Job.route` 가 None 인 Job(입구 밖에서 직접 만든 Job)만 `service._job_route` 가 부를 때마다 새 스냅샷을 잡는다 | 경로 지정 거부(Gate 실패, 모르는 경로, 카탈로그 밖 모델)는 세션·질의 ID·기록을 만들기 전에 끝난다(36e A-43) | G6 착수 전 |
| P-25 | tap 을 붙이는 자리 | 접수 시점의 경로 스냅샷(`Job.route`)의 `ask_fn` 을 감싼 사본. `svc.ask_fn` 을 감싸지 않는다. 답 캐시 조회 서명도 같은 스냅샷의 `cache_route` | `svc.ask_fn` 을 감싸면 연결 계층이 있는 서비스에서 트레이스가 비고, `svc.cache_route` 를 쓰면 라우터가 고른 경로와 다른 서명으로 조회한다 | G2 병합 전 |
| P-26 | 트레이스 모듈 위치 | `wask/playground_trace.py` 분리(저장소·tap·마스킹·프롬프트 요약), HTTP 처리는 `wask/playground_api.py`. 둘 다 `EPOCH_EXCLUDED` 와 wheel 목록에 등록 | `playground.py` 에 합치면 입구 모듈이 커지고 시험 단위가 섞인다 | G2 병합 전 |
| P-27 | 비밀 값 가리기 규칙 위치 | `wask/secret_mask.py` 하나. `file_log` 는 같은 이름(`mask_secrets`, `MASK`, `MASK_INPUT_MAX`)으로 다시 내보내 동작을 그대로 둔다 | 서비스 쪽(`playground_trace`)이 셸 쪽 모듈 `file_log` 를 import 하면 서비스 실행 경로가 셸 모듈에 기대게 된다 | G2 병합 전 |
| P-28 | 긴 입력 마스킹 | 마스킹 전에 필드 8KB·이벤트 12KB 로 줄이고, 잠금 밖에서 1024자 조각으로 나눠 가림. 열린 따옴표 값은 닫는 따옴표까지, 구분 없는 긴 덩어리는 조각째 | 한도를 늘리면 적대적 입력에서 마스킹 시간이 제곱으로 늘고, 조각 나누기를 빼면 한 줄 로그용 정규식이 느려진다 | G2 병합 전 |
| P-29 | ask 응답의 `status` | 202 응답에 접수 직후 기록 상태(`queued`, 캐시 적중이면 `done`)를 넣음 | 빼면 FE 가 캐시 적중을 바로 알 수 없어 `GET /api/query/<qid>` 를 한 번 더 부른다 | G3 착수 전 |
| P-30 | trace 응답 규칙 | 요약(기본)은 SSE `pg_trace` 와 같은 모양에 앞 240자, `raw=1` 은 마스킹 뒤 전체. 입구가 내는 ID 모양이 아니거나 기록이 없으면 404, `raw` 값·키가 어긋나면 400. 쓰기 경로의 GET 은 404, `Allow` 는 실제 허용 메서드(쓰기 경로 `POST`, 읽기 경로 `GET`) | `Allow` 에 GET 을 넣으면 404 인 메서드를 허용한다고 알린다 | G3 착수 전 |
| P-31 | 취소 요청 규칙 | 본문은 `{qid}` 키 하나, 입구가 내는 질의 ID 모양만(그 밖은 400), 모양이 맞으면 200 과 결과 코드 넷 중 하나, ask 키 한도를 받지 않음 | 모양 검사를 풀면 입구가 낸 적 없는 ID 로 상태를 떠본다 | G3 착수 전 |
| P-32 | `options.local_data` | boolean, 기본 `true`. 끄면 입구가 실행 함수 호출에서 `local_mcp` 를 빼고(앵커 파일 변경 없음), 그 질의는 답 캐시를 읽지도 쓰지도 않는다. `capabilities.local_data{present, reason, toggle}` 로 화면이 토글 표시 여부를 안다 | 입구의 실행 함수 래퍼, 응답 `tools` | 사용자 확인 전 |
| P-33 | `options.profile`(사용자 정보) | 적재된 프로필 id 하나. 애드온 질의와 같은 `AskService.bind_profile` 로 상태 목차·wowfstate 를 싣고 `sid_pid` 를 둔다. 갱신 요청은 계산하지 않고, wowfstate 는 질의별 사본에 띄운다. 기록·응답에는 사용 여부와 id 앞 6자리만, 답 캐시는 읽지도 쓰지도 않는다 | 사본 없이 실제 프로필로 띄우면 시험 질의의 메모·갱신 요청이 실제 프로필과 애드온 요청에 섞인다 | 사용자 요구(2026-12-08) |

## 10. 확인하지 못한 것

- `API_EXTENSIONS` 에 playground 모듈을 더하는 G2 는 구현하지 않았다. 4튜플 `write_route` 와 `handle` 의 호출 규칙은 36e B1 이 구현한 코드(`dashboard_server.py`)를 읽은 것이고 playground 모듈로는 시험하지 않았다 `[미검증]`.
- 실제 실행기(`claude`)로 도구가 빠진 질의를 돌렸을 때의 답 품질과 시간: 유료 호출이라 하지 않았다 `[미검증]`.
- `defer` 두 스크립트의 실행 순서와 `readyState`: 브라우저 규칙에서 추정했고 이 대시보드에서 돌려 보지 않았다 `[미검증]`.
- `pywebview` 창 안의 playground 화면(입력창, 키보드, 팝업): 화면 확인 항목이다 `[미검증]`.
- `css/` 에 새 파일을 둘 때의 원천 목록·랜딩 공유 규칙(docs/35): 확인하지 않았다 `[미검증]`.
- wowgame 의 게임 없는 호출이 정확히 15초 뒤 끝나는지: 코드에서 추정했고 실행하지 않았다 `[미검증]`.
- 사용자 정보를 실은 질의를 실제 모델로 돌린 답 품질(상태 목차·wowfstate 사용): 유료 호출이라 하지 않았다 `[미검증]`.
- 가짜 실행기 결과에 `timing.usage` 가 없어 토큰 표시는 실제 실행기에서만 확인된다 `[미검증]`.
