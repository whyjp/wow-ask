# 데이터 흐름과 개인정보

와스크는 개발자가 운영하는 서버를 두지 않고, 개발자나 분석·광고 서버로 데이터를 보내지 않습니다(계정, 텔레메트리, 분석 없음).
질문을 처리하려고 모델 선택 화면에서 고른 경로가 내 로그인으로 질문과 캐릭터 정보 일부를 그 제공자(Anthropic, OpenAI, Google)로 보내고, 웹 조회 때 검색어가 외부로 나갑니다. 보내는 주체는 경로에 따라 내 PC의 `claude`, `codex`, `agy` 프로그램이거나, 실험 경로인 ChatGPT 로그인(`openai.siwc`)에서는 와스크 서비스입니다.
캐릭터 상태와 기억은 내 PC에만 저장됩니다.

이 문서는 위 문장의 근거입니다.
아래 표는 코드 검색과 읽기로 확인한 외부 통신 목적지입니다 `[관찰]`.
코드만으로 확인하지 못한 것은 `[미검증]`으로 표시했습니다.
English summary: [Summary in English](#summary-in-english).

## 1. 외부로 나가는 것

| 어디로 | 무엇이 나가나 | 언제 | 줄이는 방법 | 근거 |
|---|---|---|---|---|
| Anthropic (내 PC의 `claude -p`) | 질문(200자), 설정했다면 호칭(12자)과 말투(40자), 종족·진영·직업·레벨, 위치와 상태 메타(지역, 하위 지역, 지도와 좌표, 경험치, 특성 포인트, 전문화, 파티 형태, 전투 여부, 전문기술, 진행 중 퀘스트 최대 15개, 평균 아이템 레벨, 착용 아이템 번호), 이름 토큰과 저장된 상태의 목차, 대화 기억을 켠 경우 최근 4턴의 질문과 답(질문 200자, 답 400자까지 잘라 보관한 글), 그보다 앞선 턴의 요지(질문 앞 60자씩, 최대 10줄, 전체 300자), 앞선 대화에 나온 지역, 지도 지점, 퀘스트, NPC, 아이템, 기술 이름의 목록(종류당 최대 3개, 합쳐 300자까지), 앞서 답하지 못한 질문 최대 2개(합쳐 150자까지), 모델이 도구(`player_state`)로 읽은 저장 상태, 로컬 DB와 게임 API 조회 결과 | 질문마다 | 위치·상태 메타는 끌 수 없습니다. 설정 > 기억 탭에서 상태 항목별로 끄기, 대화 기억 끄기(`nomem`), 서비스 옵션 `--no-profiles`, `--thread-memory off`, `--no-rpc`, `--no-local` | `wask/claude_runner.py` `build_prompt`, `build_cmd`, `Meta.lua`, `Main.lua` |
| 웹 검색과 페이지 열람(모델의 WebSearch, WebFetch) | 모델이 정한 검색어와 URL. 프롬프트는 영어 엔티티 이름으로 검색하게 하지만, 질문 내용이 검색어에 섞이지 않게 막는 장치는 없습니다. 도메인 제한도 없습니다 | 자세한 답을 만들 때 | 끄는 옵션이 없습니다(`--local-first`는 로컬 조회가 충분한 질문에만 적용되고 기본은 꺼짐) | `wask/claude_runner.py` `--tools WebSearch,WebFetch` |
| azeroth.wiki | 서비스가 직접: 답의 이름 토큰에 든 엔티티 이름(로컬 DB에 없을 때만, 30일 캐시, 질문 문장은 아님). 모델의 도구 호출: 모델이 준 이름과 인자를 그대로 전달. 대시보드: 아이콘 경로 | 답을 만든 뒤, 모델이 도구를 부를 때, 아이콘을 열 때 | `--no-wowdb`는 서비스의 이름 확인만 끕니다. 모델의 도구 호출과 아이콘 요청은 끌 수 없습니다 | `wask/wowdb.py`, `wask/wowdb_proxy_mcp.py`, `wask/dashboard_server.py` |
| wowf.io | 허용된 경로의 GET만(쿼리 없음, `/players/` 거부). 질문당 2회 이하, 요청 간격 2초, 24시간 캐시, 사용자 에이전트에는 프로젝트 이름만 | 자세한 답에서 모델이 부를 때 | 전용 옵션이 없습니다(`--local-first`로 빠질 수 있음) | `wask/wowf_io.py` |
| wago.tools | 대시보드 아이콘의 파일 번호(`?f=`) | 대시보드가 아이콘을 열 때 | `--no-icon-fetch` | `wask/iconstore.py` |
| OpenAI(`auth.openai.com`, `api.openai.com`, `openai.siwc` 경로) | 로그인: 승인 주소(앱 이름, 설치별 무작위 호스트 id, PKCE 값), 코드 교환·토큰 갱신·로그아웃 때 발급 client_id 와 코드·토큰. 질의: 아래 "이 빌드에서 질문이 나가는 경로"의 내용과 직전 응답의 암호화된 추론 항목. 모델 목록: 토큰만 | 이 경로로 로그인·질의할 때만 | 이 경로를 쓰지 않으면 없습니다. 로그아웃하면 갱신 토큰 폐기를 요청합니다 | `wask/connect/siwc_auth.py`, `wask/executors/openai_responses.py`, `wask/connect/oauth/adapters.py` |
| downloads.claude.ai (Anthropic 배포 서버) | 공식 Claude Code 실행 파일을 받는 GET 한 건(주소는 버전과 플랫폼뿐, 이어 받을 때 `Range` 헤더). 내 데이터·계정 정보는 나가지 않고, 사용자 에이전트는 `wask-claude-fetch/1` 입니다 | 모델 선택 화면에서 `공식 Claude Code 받기`를 누르고 동의했을 때 1회(와스크가 받을 버전을 올린 뒤 다시 받을 때 다시 1회). 자동으로 받지 않습니다 | 누르지 않거나 Claude Code 를 직접 설치하면 없습니다(직접 설치한 것을 먼저 씁니다) | `wask/connect/claude_fetch.py`, `wask/connect/install_api.py` |
| GitHub, wago.tools(DB 만들기), GitHub(게임 API 목록 새로 만들기) | DB 만들기: 잠긴 버전의 원천 파일을 받는 요청 주소. 게임 API 목록 새로 만들기(선택. 목록은 와스크에 포함되어 있다, `tools/wowf_ask/wask/api_catalog.py build`): `gh api`로 `Gethe/wow-ui-source`의 `forever` 브랜치 문서를 조회하는 요청 주소. 둘 다 내 데이터는 나가지 않고, GitHub에는 `gh` 로그인 계정으로 요청이 갑니다 | 로컬 DB나 게임 API 목록을 직접 만들 때만 | 만들지 않으면 없습니다 | `tools/wowf_db/`, `tools/wowf_ask/wask/api_catalog.py` |

모든 요청에서 상대 서버는 내 PC의 IP 주소를 봅니다.
Anthropic에서의 보관과 학습 정책은 Anthropic의 약관을 따르며, 와스크는 이를 확인하지 못했습니다 `[미검증]`.
`claude` 프로그램 자체의 통신(로그인, 업데이트, 텔레메트리)은 와스크 코드 밖이라 확인하지 못했습니다 `[미검증]`. 모델 선택 화면의 로그인·로그아웃·상태 확인 버튼은 와스크가 이 프로그램을 창 없이 실행하거나 새 터미널 창으로 여는 것이고, 와스크는 터미널 창의 입출력을 읽지 않으며 창 없는 로그인 실행의 출력에서는 인증 주소(https)만 화면에 넘기고 나머지는 저장하지 않으며 상태 명령의 허용된 필드(로그인 여부, 구독 종류, 만료 시각 등)만 읽습니다 `[관찰]` `wask/connect/claude_cli_auth.py`.

### 이 빌드에서 질문이 나가는 경로

질문은 모델 선택 화면에서 고른 경로(또는 playground에서 지정한 경로)로 나갑니다. 한 질의는 한 경로, 한 제공자로만 나갑니다.
어느 경로든 보내는 내용은 같습니다: 위 표 첫 행의 질문, 호칭과 말투, 위치·상태 메타, 대화 기억(최근 턴과 요지), 그리고 모델이 도구로 읽은 결과(`player_state`의 저장 상태, 로컬 DB, 위키, wowdb, 게임 API 조회 결과)입니다.
playground에서 "사용자 정보"로 저장된 플레이어 프로필을 고르면, 그 질문에도 저장 상태의 목차와 모델이 `player_state`로 읽은 항목이 같은 방식으로 고른 경로의 제공자에게 나갑니다. 고르지 않으면(기본 `없음`) 나가지 않습니다.
경로마다 다른 것은 목적지, 로그인 단위, 프롬프트를 넘기는 방법, 웹 도구입니다 `[관찰]` `wask/connect/routes.py` `ROUTES`·`ADAPTERS`, `wask/executors/`.

| 경로 | 목적지 제공자 | 로그인과 계정 단위 | 프롬프트를 넘기는 방법 | 웹 도구 | 이 빌드의 상태 |
|---|---|---|---|---|---|
| `claude.cli` | Anthropic | 내 PC의 `claude` 프로그램에 로그인한 내 Claude 구독. 토큰은 `claude`가 보관하고 와스크는 읽지 않습니다 | 시스템 프롬프트와 질문을 `claude -p` 명령줄 인자로 | 검색과 페이지 열람 모두 Claude의 `WebSearch`, `WebFetch`(Anthropic 쪽에서 실행) | 기본 경로. 질문이 나갑니다 |
| `codex.cli` | OpenAI | 내 PC의 `codex` 프로그램에 로그인한 내 ChatGPT 계정. 토큰은 `codex`가 보관하고 와스크는 읽지 않습니다 | 질문과 시스템 프롬프트는 표준 입출력(`codex app-server`)으로 전달하고 임시 파일을 만들지 않습니다. 환경 변수 `WASK_CODEX_TRANSPORT=exec` 로 바꾸거나 app-server 를 쓸 수 없을 때는 질문은 표준 입력, 시스템 프롬프트는 작업 폴더 밖 임시 파일(실행이 끝나면 지웁니다)로 전달합니다 | 검색은 OpenAI 내장 검색, 페이지 열람은 내 PC의 `wowweb` 서버가 그 주소에 직접 접속 | 어댑터가 있고 질문이 나갑니다. 로그인돼 있고 전송 안내를 확인하면 활성 경로로도, playground의 경로 지정으로도 고를 수 있습니다 |
| `gemini.agy` | Google | 내 PC의 `agy` 프로그램에 로그인한 내 Google 계정. 토큰은 `agy`가 보관하고 와스크는 읽지 않습니다. 모델 선택 화면의 로그인은 `agy acp`를 창 없이 실행해 로그인을 요청하는 것이고, `agy`가 브라우저를 열어 Google에서 직접 로그인을 처리합니다. 와스크는 토큰·승인 코드를 받지 않습니다. 브라우저가 열리지 않을 때 쓰는 `코드로 로그인`은 `agy acp --login`을 창 없이 실행하고, 브라우저에서 받은 승인 코드를 내가 붙여 넣으면 와스크가 그 값을 `agy`의 표준 입력으로 한 번 넘깁니다. 승인 코드는 보관하지 않고 로그·감사 기록·응답에 남기지 않습니다. 로그인 확인은 `agy usage --json`(모델 호출 아님) 한 번입니다. 모델 선택 화면의 연결 확인은 가장 짧은 `agy -p` 요청을 한 번 Google로 보냅니다 | 시스템 프롬프트와 질문을 합쳐 `agy -p` 명령줄 인자로 | 검색은 `agy` 내장 검색(`search_web`), 페이지 열람은 내 PC의 `wowweb` 서버가 그 주소에 직접 접속 | 어댑터가 있고 질문이 나갑니다. 로그인돼 있고 전송 안내를 확인하면 활성 경로로도, playground의 경로 지정으로도 고를 수 있습니다 |
| `openai.siwc` | OpenAI | Sign in with ChatGPT 로 받은 내 ChatGPT 계정의 토큰(플랜 사용 권한). 토큰은 와스크가 DPAPI 로 암호화해 내 PC에 보관합니다 | 와스크 서비스가 직접 `api.openai.com/v1/responses` 로 보냅니다(`store: false`, 시스템 프롬프트는 `instructions`) | 검색은 없고, 페이지 열람은 내 PC의 `wowweb`(서비스 프로세스 안)가 그 주소에 직접 접속 | 어댑터가 있고 질문이 나갑니다(실호출 확인을 마쳤습니다). 로그인돼 있고 전송 안내를 확인하면 활성 경로로도, playground의 경로 지정으로도 고를 수 있습니다 |

`wowweb`의 페이지 열람은 공인 주소의 http·https만 열고 질의당 4회, 본문 20KB까지입니다. 쿠키·인증 헤더를 보내지 않습니다(`wask/wowweb_mcp.py`).
`openai.siwc` 경로의 사용량은 조회 API 가 없어 와스크가 읽지 않습니다. 사용량 화면에는 ChatGPT 설정의 사용량 화면(`chatgpt.com/settings/usage`) 링크만 둡니다.
`codex`와 `agy` 프로그램 자체의 통신(로그인, 업데이트, 텔레메트리)과 각 제공자의 보관·학습 정책은 와스크 코드 밖이라 확인하지 못했습니다 `[미검증]`.

## 2. 없는 것

- 개발자 서버, 텔레메트리, 분석, 계정, 업데이트 확인, 오류 보고, 업로드 코드는 없습니다.
  `tools/`, `dev/`, `site/`의 `.py`, `.lua`, `.js`, `.ps1`, `.html`, `.json`, `.toml`에서 `analytics`, `telemetry`, `sentry`, `posthog`, `mixpanel`, `amplitude`, `gtag`, `crash report`, `beacon`, `check for update`, `phone home`, `tracking`을 검색했고 해당하는 코드가 없었습니다 `[관찰]`.
- 서비스의 비테스트 코드는 HTTP에 `urllib`과 `http.client`만 쓰고, 위 표의 호스트 외에는 요청하지 않습니다 `[관찰]`.
- 서버 소켓은 대시보드와, `openai.siwc` 로그인 중에만 여는 로그인 응답 수신 소켓(`127.0.0.1` 의 빈 포트, 응답 하나를 받거나 5분이 지나면 닫습니다)뿐이고 모두 `127.0.0.1`에만 열립니다. 대시보드는 18000 부터 비어 있는 첫 포트이고 실행마다 바뀝니다. Host 헤더가 `127.0.0.1:<포트>`나 `localhost:<포트>`가 아니면 거부합니다.
  쓰기는 페르소나 설정, 서비스 설정(`ask/settings.json`), 모델 선택·로그인·로그아웃·고지 확인(`/api/providers*`)뿐이고, 같은 화면에서 보낸 요청(출처와 서비스를 시작할 때마다 새로 만드는 토큰 확인)만 받습니다. 외부 글꼴과 스크립트를 쓰지 않습니다.
- 애드온은 채팅 전송 API(`SendChatMessage`, `C_ChatInfo`, `SendAddonMessage`)를 쓰지 않습니다.
  서비스로 가는 길은 게임 폴더의 `Logs\General.log`에 질문 프레임을 쓰고 서비스가 읽는 방식이고, 답은 슬롯 애드온 파일로 돌려받습니다.
  구독·모델 선택(`SEL` 프레임)도 같은 길입니다. 게임이 보내는 값은 경로 id·모델 단계 id(그 구독의 기억된 단계를 되돌려 보내는 값이고 단계를 바꾸는 값이 아닙니다)·요청 ID·슬롯 번호뿐이고(계정·캐릭터 정보 없음), 서비스는 구독 이름·모델 이름·사용량 퍼센트·리셋 시각만 돌려줍니다. 게임 폴더에는 마지막으로 받은 목록 사본(`WowAskDB.selLast`)만 저장됩니다.
- 랜딩 페이지(`site/`)는 정적 페이지이고 `fetch`, `XMLHttpRequest`, 분석 스크립트가 없습니다. 배포 전 `tools/publish_pages.py`가 이를 검사합니다.
  이 페이지의 언어와 테마 선택은 이 브라우저(`localStorage`)에만 저장되고 서버로 보내지 않습니다.

## 3. 읽지 않는 것과 기억

- 캐릭터 이름, 서버 이름, 길드, 파티원 이름, 채팅, 우편, 경매장, 계정, 친구 목록은 읽지 않습니다.
  캐릭터는 GUID 원문이 아니라 8자리 해시로만 구분합니다.
- 게임 API 프록시는 식별 계통 API를 접두사·이름·필드 규칙으로 거부합니다(`UnitName`, `GetRealmName`, `UnitGUID`, `C_Mail`, `C_ChatInfo`, `C_GuildInfo`, `C_FriendList`, `C_BattleNet` 등).
- 설치 경로와 DB 경로는 게임 화면에 보이지 않습니다(Windows 사용자 이름이 들어갈 수 있습니다).
  서비스는 슬롯 레코드에 이 경로를 싣지 않고, SavedVariables, 로그, 질의 기록, 모델 입력에도 넣지 않습니다.
  애드온은 이 필드를 읽지 않고, 슬롯 레코드에 남아 있으면 읽을 때 메모리에서 지웁니다.
- 저장된 상태 22개 항목은 모두 설정 > 기억 탭에서 끌 수 있고, 끈 항목은 보내지 않습니다.
  처음부터 켜진 12개와, 게임 데이터를 질의에 쓰는 것에 사용자가 동의한 것으로 보고 기본을 켠 10개(가방, 소지금, 화폐 포함)가 있습니다.
  가방은 아이템 번호와 개수, 소지금은 금액만, 화폐는 화폐 번호와 이름과 수량을 담습니다.
- 실행이 격리 위반 등으로 실패하면 질의 기록의 `timing.err_detail` 과 서비스 로그에 위반한 도구 이름(`tool:run_command` 꼴, 64자까지, 영숫자와 `._-:` 외 글자는 `?`)만 남습니다. 도구의 인자, 경로, 질문, 모델 출력은 담지 않습니다. 도구 이름은 질문이나 계정 정보가 아닙니다. 질의 번호(`PL0xxx-nnn`)는 대화마다 만드는 무작위 값이며 화면·로그·질의 기록에서 같은 질의를 찾는 데 씁니다.
- 제공자 사용 한도에 걸린 질의는 질의 기록의 `limit` 과 playground 트레이스에 사유 코드(`quota_exhausted`·`rate_limited`·`overloaded`), 범위(`personal`·`model_group`·`all`), 리셋 시각, 출처 코드(`agy.result` 꼴), 경로 id 만 남습니다. 제공자가 준 오류 문구 원문, 계정·플랜 정보는 남기지 않습니다.
- 내 PC에 남는 것은 모두 `data/ask/` 아래입니다: 대화(기본 30일, 최대 15개), 플레이어 상태(180일), 질의 기록 `queries.jsonl`(질문 원문 포함, 서비스는 최근 200건을 읽고, 줄이 400개를 넘을 때 최근 200건으로 줄이므로 파일에는 최대 400건 안팎이 남을 수 있습니다), 비용 기록, 캐시.
  게임 폴더의 `Logs\General.log`에 질문 프레임이 평문으로 남을 수 있고, 와스크는 이 파일을 지우지 않습니다.
- 설정 파일 `ask/settings.json` 에는 제공자 이름, 고른 경로 id 와 경로별 모델 단계(기본·라이트·미디엄·하이), 확인한 고지의 키·문안 버전·시각, 한도 숫자만 있고 비밀(토큰, 키, 이메일)이 없습니다. 감사 로그 `ask/audit.jsonl` 은 쓰기 요청마다 시각, 동작 이름, 대상 경로 id(`provider`), 결과 코드, 바뀐 항목의 이름만 남기고(값과 질문, 토큰은 남기지 않습니다) 90일이 지난 줄을 지웁니다. 둘 다 내 PC 밖으로 나가지 않습니다. 모델 목록 파일 `ask/model_cache.json` 에는 제공자(codex·agy)의 읽기 전용 목록 명령과 `openai.siwc` 의 모델 목록 요청이 알려 준 모델 id·표시명과 조회 시각만 있습니다. `openai.siwc` 로그인 기록은 `ask/vault/`(설치 환경은 `%LOCALAPPDATA%\wask\vault\`)의 DPAPI 암호화 파일 하나입니다: 발급 client_id, 계정 식별자(sub)와 이메일, 액세스·갱신·id 토큰, 만료 시각, 받은 권한 범위. 로그아웃하면 토큰을 지우고 client_id 와 계정 식별자는 다음 로그인을 위해 남깁니다. 설치별 무작위 호스트 id 는 `ask/siwc_host.json` 에 평문으로 있고(토큰이 아닙니다) 로그에 쓰지 않습니다. 구독 사용량 파일 `ask/usage.json` 에는 경로 id, 창 이름(5시간·주간 등), 사용 퍼센트, 리셋 시각, 상태, 관측 시각, 추가 사용량 사용 여부(참·거짓 하나)만 있고 계정·플랜·크레딧·토큰·대화 id 가 없으며 8일이 지난 항목을 지웁니다.
- 지우는 길: `--forget PID|all`, `--forget-thread TID`, `--no-query-records`, `--no-retention`, `--retention-days`, `--thread-memory disk|ram|off`, `--keep-history`(기본 꺼짐).

## 4. 알려진 한계

- 위치·상태 메타를 끄는 옵션이 없고 항상 보냅니다.
- 웹 검색은 끌 수 없고, 질문 내용이 검색어에 섞일 수 있습니다.
- `--no-icon-fetch`는 wago.tools 아이콘만 막고 azeroth.wiki 아이콘 요청은 막지 못합니다.
- `claude.cli`와 `gemini.agy` 경로는 질문을 `claude`, `agy` 프로그램에 명령줄 인자로 전달합니다(`agy`는 시스템 프롬프트도 함께). 같은 PC의 다른 프로세스가 프로세스 목록에서 볼 수 있습니다. 명령줄이 Windows 한도(32,767자)를 넘기는 질문은 보내지 않고 `cmdline_too_long` 으로 끝냅니다. `codex.cli` 경로는 질문을 표준 입력으로 전달합니다.
- 대시보드 읽기 API에는 인증이 없습니다. `127.0.0.1`에 열려 있어 같은 PC의 프로세스는 읽을 수 있습니다.
- `claude`가 작업 폴더 경로(Windows 사용자 이름 포함)를 모델에 전달하는지는 확인하지 못했습니다 `[미검증]`.

## 5. 신고

취약점과 개인정보 노출은 [SECURITY.md](../SECURITY.md)를 따라 신고합니다.

## Summary in English

Wask has no developer-run server and sends no data to the developer or to third-party analytics or advertising servers (no accounts, telemetry or analytics).
To answer a question, the route you pick sends the question and part of your character state to that provider (Anthropic, OpenAI or Google) with your own login, and web lookups send search terms outside. On three routes the program on your PC (`claude`, `codex` or `agy`) does the sending; on the experimental ChatGPT login route the Wask service does. One question goes through one route and one provider only, and every route sends the same content: the question, persona name and tone, location and state metadata, conversation memory, and the results of the tools the model calls (saved state, local DB, wiki, wowdb and game API lookups).
Routes in this build: `claude.cli` (Anthropic, the default; question and system prompt on the `claude -p` command line); `codex.cli` (OpenAI, your ChatGPT login; question and system prompt on standard input through `codex app-server`, without a temporary file; with `WASK_CODEX_TRANSPORT=exec`, or when the app-server cannot start, the system prompt goes in a temporary file outside the working folder instead) and `gemini.agy` (Google, your Google login, signed in from the model picker by asking `agy acp`, run without a window, to log in: `agy` opens your browser and Google handles the login directly, and Wask receives no token or code; the fallback `Log in with a code` runs `agy acp --login` without a window and passes the authorization code you paste to its standard input once, and the code is not stored or logged; question and system prompt on the `agy -p` command line), which send questions once you are logged in and have confirmed the transfer notice, both as the active route and per question in the playground. `openai.siwc` (OpenAI, Sign in with ChatGPT, an experimental route that needs no CLI) is also on in this build: once you log in with your browser and confirm the transfer notice, the Wask service itself, not a CLI, sends the question to `api.openai.com/v1/responses` with your ChatGPT token, which Wask keeps encrypted with DPAPI on your PC; page reading uses `wowweb` and there is no web search. On `codex.cli` and `gemini.agy`, web search runs on the provider's built-in search and page reading runs on your PC through the `wowweb` server.
If you pick a saved player profile under "User info" in the playground, that question also sends the saved-state index and whatever the model reads through `player_state` to the provider of the chosen route, the same way an add-on question does. With the default (none), nothing from the profile is sent.
Character state and memory stay on your PC.

The table in section 1 lists the outside destinations found by code search: Anthropic, OpenAI (`openai.siwc` login and queries), web search and page reading by the model, azeroth.wiki, wowf.io, wago.tools (dashboard icons), GitHub or wago.tools (only when you build the local DB or the game API list, request addresses only), and downloads.claude.ai (Anthropic's release server: one GET for the official Claude Code executable, only after you press "Get official Claude Code" and agree; no personal data is sent; not used if you installed Claude Code yourself, which always takes priority).
Every request exposes your PC's IP address to the other side.
How Anthropic stores data and whether it trains on it follows Anthropic's terms and has not been verified here.
Wask reads no character name, realm, guild, chat, mail, auction or account data.
The location and state metadata cannot be turned off, web search cannot be turned off, and the saved-state items can be turned off one by one in the Settings > Memory tab.
