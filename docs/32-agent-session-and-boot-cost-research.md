# 32. 에이전트 세션 유지와 CLI 기동 비용 조사 (조사·설계, 미구현)

## 문서 정보
- 작성: 2026-12-04. 상태: **조사와 설계안**. 제품 코드는 바꾸지 않았다. 구현은 Rust 앱·서비스 개선 뒤로 예정돼 있다.
- 계기(사용자 관찰, 2026-12-04, 파이프라인 대시보드): LLM CLI를 부팅하는 시간이 크다(기동 1.5초 등). 턴마다 부팅 비용이 든다면 3턴에서 턴당 1초만 줄여도 3초다. 에이전트는 원래 한 번의 호출이나 같은 채팅 스레드에서 세션을 닫지 않는다.
- 관련 문서: [20-performance](20-performance.md)(LLM 제외 성능), [21-providers](21-providers.md)(`AgentProvider`, 정규 이벤트), [22-subscription-login-and-rust](22-subscription-login-and-rust.md)(구독 로그인, S1~S14), [28-harness-routing](28-harness-routing.md)(캐시 접두), `docs/11` 22·23·25·26(진행 단계, 사전 조회, 워치독·salvage, 스레드 메모리).
- 표기: `[관찰]` 이 PC의 로그·코드·명령으로 확인, `[문서]` 공식 문서에서 확인(8절 출처 표), `[추정]` 근거를 붙인 계산이나 해석, `[미검증]` 확인하지 못함.
- 약관 판정은 필자 해석이며 법률 자문이 아니다.
- 개인정보: 질의 이력은 집계 수치만 썼다. 질문 본문, 캐릭터, 계정 정보는 싣지 않았다.

## 0. 요약

1. **기동 비용의 단위는 "모델 턴"이 아니라 "질의(프로세스)"다.** 질의 하나는 `claude -p` 프로세스 하나이고, 그 안에서 모델 턴 여러 개(중앙값 API 메시지 3개, CLI 집계 턴 6)가 재기동 없이 돈다 `[관찰]`. 그래서 "3턴에 3초"는 한 질의 안에서는 성립하지 않고, 스레드에서 질문을 3번 하면 성립한다.
2. **질의당 고정 비용은 기동 약 1.2초(실서비스 중앙값, p90 1.9초)와 종료 대기 약 0.4~0.8초다.** 실서비스 질의 중앙값 17.5초의 약 6%(p90 11.5%)가 기동이다 `[관찰]`. 시간의 대부분은 모델 생성(평가 실행 합계의 74%)과 도구 대기(21%)다. docs/20이 인용한 "기동 3.0초"는 wowdb 원격 MCP 접속을 기다리던 시절의 값이고 지금 수치와 다르다.
3. **권고 1순위는 세션과 무관한 두 가지다.** (가) 결과 이벤트를 받으면 프로세스 종료를 기다리지 않고 반환한다(최종 기록 −0.4~0.8초). (나) 1회용 예비 프로세스(웜 스탠바이)를 미리 띄워 두고 질문을 stdin으로 넣는다(기동 −0.9~1.9초, 격리 원칙 유지). (나)는 CLI가 입력 전에 초기화를 끝내는지가 문서에 없어 파일럿으로 먼저 확인한다 `[미검증]`.
4. **다중 턴 상주 세션은 2순위다.** 기동 절감은 웜 스탠바이와 같고, 추가 이득은 대화 접두 캐시뿐이다. 대신 질의별로 달라지는 인자(프로필별 MCP, 질의별 RPC 폴더, 범주 하네스)를 세션 시작 뒤에는 바꿀 수 없고, 이전 턴의 도구 결과가 다음 질문의 근거로 섞이며(계약 26.2 위반), 멈춤 감지와 스키마 거부 확정이 쓰는 프로세스 종료를 턴 취소로 바꿔야 한다.
5. **Claude Agent SDK 미채택(S14)은 유지한다.** SDK의 스트리밍 입력, 사전 기동(`startup()`), 취소는 모두 CLI의 stream-json 입출력 위에 얹은 것이라 Rust에서 CLI를 직접 다루면 같은 기능을 쓴다. 정책 문구는 SDK로 제품을 만드는 개발자에게 API 키를 요구하고, 사용자가 수정하지 않은 Claude Code 바이너리에 본인 구독으로 로그인하는 것은 막지 않는다고 적는다 `[문서]`.
6. **다른 제공자도 한 프로세스 다중 턴 수단이 있다.** Codex는 `codex app-server`, Antigravity CLI는 `--input-format stream-json`과 `agy acp`, Grok Build는 `grok agent stdio`다 `[문서]`. Gemini CLI의 개인 구독 경로는 2026-06-18에 끝났고 Antigravity CLI로 옮겨졌다. Antigravity 약관은 헤드리스 사용과 제3자 UI 래핑을 명시해 허용한다 `[문서]`. docs/22 S3의 "Gemini 제외"는 "Antigravity CLI 후보"로 다시 볼 만하다.

## 1. 현재 구조 `[관찰]`

- 질의 하나에 `claude -p <프롬프트>` 프로세스 하나를 새로 띄운다(`claude_runner.ask_stream`). 실서비스 26건 모두 실행 프로세스는 1개였고 salvage는 0건이었다. salvage와 verify는 필요할 때 별도 프로세스로 뜬다.
- 격리 옵션: 빈 작업 폴더(`sandbox_dir()`), `--setting-sources ""`, `--strict-mcp-config`와 `--mcp-config`, `--disable-slash-commands`, `--no-chrome`, `--no-session-persistence`, `--tools`와 `--allowedTools` 허용 목록. `--exclude-dynamic-system-prompt-sections`도 붙이지만 `--system-prompt`를 쓰면 무시된다고 도움말에 적혀 있어 지금은 효과가 없다.
- MCP는 모두 stdio이고 CLI가 질의마다 띄운다. `wowlocal`, `wowwiki`, `wowfstate`, `wowgame`, `wowdb`(로컬 프록시) 가운데 질의에 필요한 것만 붙는다. 실서비스에서 실제로 쓰인 서버 조합은 0~3개였다.
- 자식 환경은 `dict(os.environ)`에 `MCP_TOOL_TIMEOUT`만 더한 것이다. docs/22 I6의 허용 목록 방식은 아직 구현돼 있지 않다.
- 스레드 맥락은 세션이 아니라 프롬프트로 전달한다. 서비스가 L1 메모리에서 최근 4턴(질문 200자, 답 요약 400자)과 요지, 대상, 미해결 블록을 조립한다(계약 26.2). "이전 답은 근거가 아니다"가 프롬프트 규칙이다.
- 프로세스를 강제 종료하는 지점이 세 곳이다. 워치독 멈춤(`ask_stream` 1572행), 거부된 구조화 출력으로 결과를 확정한 뒤 CLI의 재작성을 끊는 곳(1701행), 서비스의 tier 취소(`service.py` 1348행).
- `ask_stream`은 `result` 이벤트를 받은 뒤에도 stdout이 닫히고 `proc.wait()`가 끝나야 반환한다. `lines` 선전달(계약 23.2)은 그 전에 나가지만 최종 기록은 종료를 기다린다.

질의마다 달라지는 명령 인자는 아래와 같다. 상주 세션과 예비 프로세스는 프로세스 시작 시점에 이 값들이 고정되므로, 이 표가 두 방식의 설계 조건이다.

| 인자 | 무엇에 따라 달라지나 | 프로세스 시작 뒤 변경 |
| --- | --- | --- |
| `-p` 프롬프트 | 질문, 캐릭터 메타, 스레드 블록, 사전 조회 결과 | stream-json 입력이면 사용자 메시지로 전달 가능 |
| `--system-prompt` | 붙은 MCP 조합(위키, 로컬, 상태, 게임), wowdb 서킷 상태, 로컬 우선 모드, **범주 하네스(질문마다)** | 불가. 대화 첫 요청에서 기록되고 이후 같은 값을 쓴다(`--system-prompt-snapshot` 기본 on) |
| `--tools`, `--allowedTools` | 원격 허용 여부, MCP 조합 | 불가 |
| `--mcp-config` | `wowfstate --profile <프로필>`(캐릭터별), `wowgame --rpc-dir <질의별 폴더>`, `wowlocal --faction --race --class --profile`(질의별) | 불가 |
| `--json-schema`, `--model`, `--max-turns` | tier | 불가 |

## 2. 현상 측정과 분해 (과제 A)

### 2.1 자료와 한계
| 자료 | 내용 | 한계 |
| --- | --- | --- |
| 실서비스 `data/ask/queries.jsonl` | 2026-12-04 질의 26건(캐시 적중 1건 제외 25건). `marks`(spawn, first_output, compose_start), `calls`(도구 시작·끝), `tier_runs` | 표본 25건, 하루, 한 사용자. 모델 턴별 시각 없음 |
| 평가 `data/ask/eval/m3-all` | 156문항, haiku, 동시 2개, CPU 37%. `watchdog_trace`(이벤트 종류와 시각), `usage` | 평가 문항이라 실사용 분포와 다르다. 동시 실행 |
| 평가 9개 실행의 `marks` | 실행별 50~156건 | `iter-01`은 50건 중 25건이 멈춤으로 실패해 기동 값이 깨져 있어 뺐다 |
| 최소 호출 10회(이번 조사) | `ok 한 단어로 답`, haiku, MCP 없음 5회와 `wowlocal`+`wowwiki` 5회를 번갈아 실행 | CPU 91%, 다른 에이전트 세션 다수 실행 중, 이 조사 세션의 셸에서 실행. 절댓값은 실서비스와 비교할 수 없다(2.4) |

### 2.2 질의 한 건의 시간 분해

실서비스(25건) `[관찰]`:

| 구간 | 정의 | 중앙값 | p90 |
| --- | --- | --- | --- |
| 전체 | 수신부터 완료까지 | 17.5초 | 38.0초 |
| 기동 | 프로세스 시작 표시부터 첫 출력(`system/init`)까지. CLI 초기화와 MCP 연결 포함 | 1.22초 | 1.89초 |
| 도구 대기 | 모델이 부른 도구의 시작부터 끝까지(겹침 합침, 사전 조회 제외) | 0.16초 | 11.9초 |
| 모델 | 실행 시간에서 기동과 도구 대기를 뺀 값 | 16.3초 | 26.6초 |
| 그중 답 작성 | 구조화 출력 시작부터 실행 끝까지 | 5.5초 | 7.6초 |
| 기동 비중 | 기동 ÷ 전체 | 5.9% | 11.5% |

기동은 최소 0.90초, 최대 2.08초였다. 사용자가 본 "1.5초"는 이 분포 안에 있다.

평가 m3-all(156건) `[관찰]`:

| 구간 | 정의 | 중앙값 | p90 | 전체 합계 대비 |
| --- | --- | --- | --- | --- |
| 실행 전 | 사전 조회, 명령 구성 | 21ms | 46ms | 0.1% |
| 기동 | 프로세스 시작부터 첫 이벤트까지 | 0.72초 | 0.77초 | 3.2% |
| 첫 토큰 | 첫 이벤트부터 첫 스트림 이벤트까지 | 0.92초 | 1.05초 | (모델에 포함) |
| 모델 | 기동과 도구 대기를 뺀 실행 시간. 첫 토큰 포함 | 14.8초 | 25.6초 | 73.7% |
| 도구 대기 | 도구 호출 묶음의 시작부터 마지막 결과까지 | 0.37초 | 14.3초 | 21.0% |
| 종료 대기 | `result` 이벤트부터 프로세스 종료까지 | 0.44초 | 0.59초 | 2.0% |
| 전체 | | 20.2초 | 38.3초 | 100% |

- 한 질의의 API 메시지 수는 중앙값 3개(p90 5개), CLI가 보고한 턴 수는 중앙값 6이다. 이 턴들은 한 프로세스 안에서 돌며 턴마다 기동이 반복되지 않는다.
- 다른 평가 실행의 기동 중앙값은 0.71~0.91초(동시 2~3개)였고, 초기 두 실행(`base-01`, `iter-01b`)은 1.36~1.37초였다.
- 종료 대기는 워치독 시계(프로세스 생성 직후 시작)와 실행 시계(생성 직전 시작)의 차를 포함한다. 두 시계 사이에는 사전 조회 이벤트 재생만 있어 차이는 수 ms~수십 ms로 본다 `[추정]`. 최소 호출 측정에서는 `result`부터 stdout 종료까지 0.78~0.97초, 그 뒤 프로세스 종료까지 0.03~0.05초였다(10회).

### 2.3 프롬프트 캐시와 호출 간격
- 평가에서 캐시 읽기 비율은 평균 0.89(중앙값 0.92)다. 질의의 첫 요청에서 접두 전체(2만 토큰 이상)를 새로 쓴 경우는 156건 중 25건이었다 `[관찰]`.
- 최소 호출에서 `wowlocal`+`wowwiki` 두 서버의 도구 27개와 한 줄짜리 시스템 프롬프트가 캐시 17,893토큰을 차지했다. 같은 인자의 다음 호출은 이를 전부 캐시에서 읽었다 `[관찰]`. 프로세스를 새로 띄워도 접두가 같으면 캐시는 이어진다.
- 실서비스 질의 사이 간격은 중앙값 210초였다. 25개 간격 중 13개가 5분 이하, 24개가 1시간 이하였다 `[관찰]`. 구독 로그인에서 플랜 포함 사용량 안이면 `-p` 실행의 캐시 TTL은 1시간이다 `[문서]`. 그러면 접두가 같은 질의는 대부분 캐시를 읽을 수 있다. 실서비스가 실제로 1시간 TTL로 쓰는지는 재지 않았다 `[미검증]`(`usage.cache_creation.ephemeral_1h_input_tokens`로 확인 가능 `[문서]`).
- 캐시를 깨는 요인 `[문서]`: 도구 정의 변경(MCP 조합이 바뀌면 접두 전체), 시스템 프롬프트 변경, 모델 변경, Claude Code 업그레이드. 이 PC의 CLI는 12-02, 12-03, 12-04에 매일 새 버전(2.1.334~336)으로 바뀌었다 `[관찰]`.

### 2.4 최소 호출 측정(10회) `[관찰]`

| 조건 | 횟수 | 시작→init | init→첫 메시지 시작 | result→stdout 종료 |
| --- | --- | --- | --- | --- |
| MCP 없음 | 5 | 3.81~4.33초(중앙값 3.96) | 0.98~2.04초(중앙값 1.37) | 0.80~0.97초 |
| `wowlocal`+`wowwiki` | 5 | 4.34~4.56초(중앙값 4.45) | 0.98~1.09초(중앙값 1.04) | 0.78~0.86초 |

- MCP 두 서버를 붙이면 init이 약 0.5초 늦어졌다. docs/20은 서버별 초기화 64~90ms, 4개 동시 111ms로 쟀으므로 CLI 쪽 연결 처리 시간이 더 든다고 본다 `[추정]`. `-p`는 `--mcp-config`의 서버 연결을 첫 턴 전에 기다리고, `allowedTools`에 이름이 오른 서버는 최소 2초까지 기다린다고 문서에 있다 `[문서]`.
- 절댓값(3.8~4.5초)은 같은 날 같은 바이너리로 돈 실서비스(0.9~2.1초)의 2~4배다. 측정 때 CPU 사용률이 91%였고 `claude.exe` 5개와 python 8개가 돌고 있었다. 인자도 달랐다(`--tools ""`, 스키마 없음). 원인은 가리지 못했다 `[미검증]`. `claude --version`은 55ms 안팎이라 실행 파일 적재 문제는 아니다. 환경 변수에서 `CLAUDE*`와 `ORCA_*`를 뺀 4회도 같은 범위였다.
- 이 측정에서 쓸 수 있는 것은 조건 간 차이(MCP +0.5초)와 종료 대기(약 0.8초)다. 허용된 10회를 모두 썼다.

### 2.5 계측이 더 필요한 지점
| 계측 | 이유 | 방법 |
| --- | --- | --- |
| 턴별 `message_start` 시각 | 턴마다의 첫 토큰 시간과 생성 시간을 나눌 수 없다. 워치독 진단은 이벤트 종류만 기록한다 | `stream_event`의 하위 종류를 진단 기록에 추가 |
| `init`의 `mcp_servers` 상태와 서버별 연결 시각 | 기동 가운데 MCP 몫을 실서비스에서 알 수 없다 | init 이벤트에서 이름과 상태만 기록, MCP 서버가 `initialize` 수신 시각을 파일에 남김 |
| `result`부터 stdout 종료, 프로세스 종료까지 | 종료 대기를 실서비스에서 직접 잰 값이 없다 | `ask_stream`에 표시 2개 추가 |
| 실서비스 `usage`(캐시 생성·읽기, 1시간·5분 구분) | 실사용 간격에서 캐시가 맞는지 모른다 | `queries.jsonl`에 `usage` 집계 필드 추가 |
| 기동 시간과 CPU 부하의 관계 | 2.4의 차이를 설명하지 못했다 | 질의 시작 때 CPU 사용률과 `claude` 프로세스 수를 함께 기록 |

## 3. 세션 유지 방식 후보 비교 (과제 B)

### 3.1 후보별 사실
| # | 방식 | 확인된 사실 | 기동 절감 기대 |
| --- | --- | --- | --- |
| 1 | 질의마다 새 프로세스(현재) | 격리가 가장 단순하다. 접두가 같으면 프로세스가 달라도 캐시를 읽는다 `[관찰]` | 기준 |
| 1b | 현재 구조 + `result`에서 바로 반환 | 종료 대기 0.4~0.8초가 최종 기록에 더해지고 있다 `[관찰]` | 최종 기록 −0.4~0.8초. 첫 줄 표시는 그대로 |
| 2 | `--resume`, `--continue` | 재개 예시는 모두 새 프로세스다 `[문서]`. `--no-session-persistence`와 함께 쓸 수 없고 대화 기록이 `~/.claude/projects/` 아래 파일로 남는다 `[문서]` | 0. 기동은 그대로이고 대화 접두 캐시만 얻는다 |
| 3 | 상주 프로세스 + stream-json 입력(다중 턴) | `--input-format stream-json`은 `-p` 전용 실시간 입력이다 `[관찰: 도움말]`. 사용자 메시지를 JSON 한 줄씩 넣고 응답마다 `result`가 나온다. 오류 `result` 뒤에도 세션이 산다. 턴 취소는 `control_request`의 `interrupt`다 `[문서: SDK 문서와 소스]`. 원시 CLI의 입력 프로토콜을 설명한 공식 페이지는 없다 `[미검증]` | 둘째 질문부터 −0.9~1.9초, 종료 대기 없음 |
| 4 | Claude Agent SDK 스트리밍 입력 | SDK는 Claude Code 바이너리를 하위 프로세스로 띄우고 3번과 같은 입출력을 쓴다. TS `startup()`은 초기화까지 끝낸 대기 프로세스를 준다. 대기 프로세스 하나가 약 230~260MB다 `[문서]` | 3번, 5번과 같다 |
| 5 | 예비 프로세스(웜 스탠바이, 1회용) | 다음 질의용 프로세스를 미리 띄우고 질문을 stdin으로 넣은 뒤 버린다. 원시 CLI가 입력 전에 init과 MCP 연결을 끝내는지는 문서에 없다 `[미검증]` | 예측이 맞으면 −0.9~1.9초 |
| 6 | MCP 서버 상주화 | `--mcp-config`는 `"type":"http"`를 받는다 `[문서]`. MCP 몫은 0.1초(docs/20)~0.5초(2.4) | −0.1~0.5초. 5번을 쓰면 이미 숨겨진다 |
| 7 | 프롬프트 캐시 활용 | 구독의 `-p` 실행은 1시간 TTL이 기본이다 `[문서]`. 캐시 범위는 사실상 머신과 작업 폴더 단위다 | 기동과 무관. 첫 토큰 시간과 사용량에 영향 |

3번과 5번에서 `--json-schema`가 턴마다 적용되는지는 문서에 없다 `[미검증]`. 계약 23.2의 `lines` 선전달과 거부된 시도 확정이 `StructuredOutput` 도구 호출에 기대므로 파일럿의 첫 확인 항목이다.

`--bare`는 훅, 플러그인 동기화, 키체인 읽기를 건너뛰는 최소 모드지만 OAuth를 읽지 않고 API 키만 받는다 `[관찰: 도움말]`. 구독 전용 방침(S1)과 맞지 않아 후보에서 뺐다.

### 3.2 위험과 비용
| 항목 | 1b | 3 상주 다중 턴 | 5 예비 1회용 | 6 MCP 상주 |
| --- | --- | --- | --- | --- |
| 컨텍스트 오염 | 없음 | 이전 턴의 질문, 답, 도구 결과 전체가 다음 요청에 실린다. 지금의 4턴 요약 방식(계약 26.2)과 달라지고 "이전 답은 근거가 아니다" 규칙이 약해진다 | 없음(한 번 쓰고 버림) | 없음 |
| 캐릭터·스레드 간 누수 | 없음 | 세션을 스레드와 캐릭터에 묶지 않으면 다른 캐릭터의 상태 조회 결과가 남는다. `wowfstate`가 프로필 하나에 고정되므로 세션 키에 프로필을 넣어야 한다 | 예비 프로세스를 프로필별로 준비해야 한다. 프로필이 다르면 버리고 새로 띄운다 | 서버가 요청마다 프로필을 받아야 한다. 지금은 프로세스 인자다 |
| 질의별 인자 | 그대로 | 하네스, 서킷 상태, 로컬 우선 여부를 사용자 메시지로 옮겨야 한다. 시스템 프롬프트가 바뀌므로 평가 재검증이 필요하다 | 같은 문제. 하네스를 메시지로 옮기거나, 하네스 없이 띄우고 범주가 맞을 때만 쓴다 | 없음 |
| `wowgame`의 질의별 RPC 폴더 | 그대로 | 폴더를 세션 단위로 고정하거나 질의 ID를 도구 인자로 넘기게 바꿔야 한다 | 같은 문제 | 같은 문제 |
| 도구 권한·격리 옵션 | 그대로 | 시작 때 준 `--strict-mcp-config`, `--setting-sources ""`, 허용 목록이 세션 동안 유지된다. 세션 중 바꿀 수 없다는 점은 격리에는 유리하다 | 그대로 | HTTP면 리스닝 포트가 생긴다. 릴리스에 로컬 HTTP를 두지 않는 S12와 충돌한다 |
| 멈춤·취소 | 그대로(kill) | kill 대신 `interrupt`. 응답이 없으면 kill 뒤 새로 띄운다. 취소 뒤 세션 상태가 온전한지 시험이 필요하다 | kill 그대로 | 해당 없음 |
| 스키마 거부 확정 | 그대로(kill) | kill 대신 `interrupt`. 끊긴 턴이 대화에 남는다 | kill 그대로 | 해당 없음 |
| 프로세스 죽음 | 다음 질의는 새 프로세스 | 감지 뒤 새 세션. 대화 맥락은 L1 메모리에서 다시 조립할 수 있어야 한다 | 예비가 죽으면 현재 방식으로 돌아간다 | 서버 재시작 관리 필요 |
| 컨텍스트 한도 | 해당 없음 | 길어지면 자동 압축이 돈다. 압축은 캐시를 다시 쓴다. `/clear`를 사용자 메시지로 보내 초기화할 수 있다는 것은 추정이다 `[추정]` | 해당 없음 | 해당 없음 |
| 동시 질의 | 프로세스 N개 | 스레드별 세션 N개. 한 세션은 한 번에 한 턴이다 | 예비 1개 + 실행 N개 | 서버가 동시 요청을 처리해야 한다 |
| 메모리 | 실행 중에만 | 세션당 CLI 약 230~260MB `[문서]` + MCP 서버 프로세스. 스레드 10개를 다 붙들면 2GB를 넘는다 `[추정]` | 예비 1개분 상시 | 서버 1개 상시 |
| 구독 사용량 | 기준 | 턴이 쌓일수록 요청당 입력 토큰이 는다. 캐시 읽기라도 사용량에 든다. 유휴 압축이 추가 요청을 만든다 | 예측이 틀려 버리는 프로세스는 모델 호출이 없어 사용량이 없다 `[추정]` | 없음 |
| 약관 | 기준 | 상시 대기 프로세스가 늘어난다. "통상적 개인 사용" 범위인지 기준이 없다 `[미검증]` | 같다 | 없음 |
| 구현 난이도 | 낮음 | 높음 | 중간 | 중간 |

### 3.3 판정
- **1b는 바로 채택할 만하다.** 세션 구조와 무관하고 격리에 영향이 없다. `result`를 받으면 결과를 넘기고, 프로세스 정리는 뒤에서 한다.
- **5번(예비 1회용)이 기동 절감의 1순위다.** 절감 폭은 3번과 같고 질의 간 격리가 그대로 남는다. 조건은 두 가지다. 입력 전에 초기화가 끝나야 하고(파일럿), 질의별 인자 가운데 프로세스 인자로 남는 것을 줄여야 한다(하네스를 메시지로 옮기기, `wowgame` 폴더 고정).
- **3번(다중 턴)은 5번이 안정된 뒤 스레드 후속 질문에 한해 검토한다.** 추가 이득은 대화 접두 캐시와 종료 대기 제거다. 스레드 메모리 계약(26.2)을 바꾸는 일이라 평가로 정확도 불변을 확인해야 한다.
- **2번(재개)은 채택하지 않는다.** 기동이 줄지 않고 대화 기록 파일이 보관 정책(계약 26.4) 밖에 생긴다.
- **6번은 HTTP 상주가 아니라 Rust 단일 MCP 프로세스로 푼다**(5절).
- **4번(SDK)은 채택하지 않는다**(3.4).

### 3.4 Claude Agent SDK 미채택(S14) 재검토
이전 결정의 이유는 docs/22 2.5에 있다. 정책 문구가 SDK 기반 제품에 API 키를 요구하고, 개인 로컬 사용은 명시 허용도 금지도 없으며, 공식 SDK가 Python과 TypeScript뿐이라 Rust 단일 바이너리와 맞지 않는다는 것이다.

이번에 다시 확인한 것:

| 항목 | 내용 |
| --- | --- |
| 정책 문구 `[문서, 2026-12-04 직접 열람]` | OAuth 인증은 구독 구매자의 Claude Code와 네이티브 앱 통상 사용을 위한 것이다. Agent SDK를 포함해 제품을 만드는 개발자는 API 키를 쓴다. 제3자 개발자가 자기 앱에 Claude.ai 로그인을 제공하거나 사용자 대신 구독 자격으로 요청을 보내는 것, 자격을 수집·저장·중개하는 것은 허용하지 않는다. 최종 사용자가 수정하지 않은 Claude Code 바이너리에 본인 구독으로 로그인하는 것은 막지 않는다. 페이지에 개정일은 없다 |
| 새로 본 절 `[문서]` | 제품 안에 Claude Code를 미리 설치하거나 실행하려면 Commercial Terms 동의, 바이너리 무수정, 최종 사용자 각자의 자격(API 키, 구독, 클라우드 제공자)으로 인증이 조건이다. 우리처럼 사용자가 따로 설치한 CLI를 호출하는 개인 로컬 앱이 이 절의 대상인지는 문구로 가릴 수 없다 `[미검증]` |
| 사용량 `[문서]` | Agent SDK, `claude -p`, 제3자 앱 사용은 구독 한도에서 차감된다. SDK 사용량 변경은 보류됐다는 공지가 있다 |
| SDK가 주는 기능 | 스트리밍 입력, `startup()` 사전 기동, `interrupt()`, 타입 있는 메시지, 프로세스 안 MCP 서버 |
| Rust 호스트에서의 차이 | 앞의 넷은 CLI stream-json 입출력과 control 메시지로 직접 쓸 수 있다. 프로세스 안 MCP만 SDK 고유 기능인데 Node나 Python 사이드카가 필요하다 |

판정: **기동 비용 관찰만으로는 S14를 다시 열 이유가 없다.** 기동 절감에 필요한 기능은 CLI 서브프로세스로 얻는다. 남는 위험은 원시 stream-json 입력 프로토콜이 공식 문서에 없어 CLI 버전에 따라 바뀔 수 있다는 점이다. 대응은 버전 범위 검사와, 프로토콜이 깨지면 현재 방식(인자 프롬프트, 1회 실행)으로 내려가는 폴백이다. 프로토콜 변경이 잦아 유지 비용이 커지면 그때 SDK 사이드카를 다시 본다.

## 4. 구독 로그인과 멀티 제공자 (과제 C)

제공자별 CLI 기동 시간은 재지 않았다. 이 PC에는 `codex-cli 0.172.0`만 설치돼 있고 `agy`, `gemini`, `grok`은 없다 `[관찰]`.

| | Claude Code | Codex CLI | Antigravity CLI(`agy`) | Gemini CLI | Grok Build(`grok`) |
| --- | --- | --- | --- | --- | --- |
| 구독 로그인 헤드리스 | 가능(`claude -p`) `[관찰]` | 가능(`codex exec`, 저장된 ChatGPT 로그인 재사용) `[문서]` | 가능(대화형으로 한 번 로그인한 뒤 캐시된 자격) `[문서]` | 개인 구독은 2026-06-18 종료 `[문서]` | 가능(`grok login`, `--device-auth`) `[문서]` |
| 스트리밍 JSON | `--output-format stream-json` | `--json`(JSONL) | `--output-format stream-json` | `--output-format stream-json` | `--output-format streaming-json`, `streaming-messages-json`(Claude 형식) |
| 세션 재개(새 프로세스) | `--resume`, `--continue` | `codex exec resume` | `--continue`, `--conversation <ID>` | `--resume` | `-r`, `-c`, `-s` |
| 한 프로세스 다중 턴 | `--input-format stream-json` | `codex app-server`(stdio JSON-RPC, 여러 스레드·턴, `turn/interrupt`). 실험적 표기 | `--input-format stream-json`(문서에 명시), `agy acp` | ACP 플래그(문서 간 이름 불일치) | `grok agent stdio`(ACP). 다중 세션 여부 `[미검증]` |
| MCP 클라이언트 | stdio, http | stdio, Streamable HTTP | stdio, Streamable HTTP | stdio, HTTP | stdio, HTTP |
| 구조화 출력 | `--json-schema` | `--output-schema`, SDK `outputSchema` | `--json-schema` | `[미검증]` | `--json-schema` `[미검증]` |
| 내장 도구 차단 | `--tools ""`로 완전 | `features.shell_tool = false`, `--sandbox`, `enabled_tools` `[문서]`. docs/21 조사에서는 0.172에서 셸이 모델 가시 목록에 남았다 `[관찰]` | `permissions` 규칙(deny 우선), `--sandbox` | `tools.core`, `tools.exclude` | `--tools`, `--disallowed-tools`, `--deny` |
| 공식 SDK와 구독 인증 | SDK는 API 키 안내. 구독 자격으로 동작은 하나 제품용 금지 `[문서]` | TS `@openai/codex-sdk`는 CLI를 띄운다. 구독 로그인 동작을 적은 문장은 없다 `[추정: 동작]` | Python SDK는 API 키와 Vertex만 `[문서]` | 해당 없음 | 확인된 SDK 없음 |
| 구독으로 못 하는 것 | `--bare`, 베타 헤더 | CI에서의 ChatGPT 인증은 신뢰된 사설 환경 한정 | SDK 사용 | 개인 구독 전체 | 문서가 자동화에는 API 키를 권한다 |
| 로컬 앱의 서브프로세스 호출 위험(해석) | 중간. 무수정 바이너리와 본인 로그인은 막지 않는다. 상시 대기의 "통상적 개인 사용" 범위는 기준이 없다 | 낮음~중간. 로컬·오픈소스 앱의 app-server 인증은 계속 쓸 수 있고 상업·호스팅은 불가라고 적는다. 자동화 기본은 API 키라는 문구가 반복된다 | 낮음. 약관이 헤드리스 사용, ACP로 제3자 UI에 감싸기, MCP 구성을 허용한다. 자격을 공식 런타임 밖에서 직접 쓰는 것과 프록시 전용은 금지다 | 높음. 제3자 소프트웨어의 OAuth 이용을 위반으로 적는다 | 평가 불가. 약관 페이지 접근 실패 |

docs/22와 달라진 점:
- `codex mcp-server`는 없어졌고 대체가 `codex app-server`다 `[문서]`. app-server는 페이지에 따라 실험적, 예고 없이 변경 가능으로 표기돼 있다.
- Antigravity CLI가 구독 로그인 헤드리스와 stream-json 입력을 문서로 지원하고 약관이 이 사용을 허용한다. docs/22 S3은 Gemini를 제외했는데, 그 판단의 근거(Gemini CLI 약관)는 Antigravity CLI에는 해당하지 않는다. Windows 지원 범위와 헤드리스 쿼터는 확인하지 못했다 `[미검증]`.
- 네 제공자 모두 "벤더 CLI를 무수정 서브프로세스로 실행, 로그인은 벤더 CLI가 수행, 우리는 토큰을 읽지 않음"(docs/22 I1~I5)과 맞는 경로가 있다. 구독 전용 방침과 양립하지 않는 것은 각 벤더의 SDK 직접 사용(API 키 필요)과 `--bare`다.

불확실성: Grok 약관 본문, Codex SDK의 구독 로그인 명시, 각 CLI의 상주 프로토콜에서 한 프로세스가 세션 여러 개를 받는지, 각 벤더가 게임 중 상시 대기하는 호출을 통상 사용으로 보는지.

## 5. Rust 앱·서비스와의 접점 (과제 D)

docs/21의 `AgentProvider.run(request, on_event)`은 호출 한 번에 프로세스 한 번을 전제한다. 세션을 다루려면 실행 단위를 "프로세스 준비"와 "턴 실행"으로 나눈다. 아래는 설계안이고 구현은 RR 4단계(서비스 루프와 러너 이식)에 맞춘다.

### 5.1 제공자 추상화
```rust
/// 프로세스 시작 시점에 고정되는 값. 같으면 예비 프로세스나 세션을 재사용할 수 있다.
struct SessionSpec { provider: ProviderId, model: String, system: String, tools: Vec<String>,
                     mcp: Vec<McpServer>, schema: Option<Value>, workdir: PathBuf, env: EnvAllowlist }
impl SessionSpec { fn signature(&self) -> Sig }          // 위 값의 해시

trait AgentProvider {
    fn caps(&self) -> Capabilities;                      // docs/21 + multi_turn, prewarm, interrupt
    async fn spawn(&self, spec: &SessionSpec) -> Result<Box<dyn AgentSession>>;
}
trait AgentSession {
    async fn ready(&mut self) -> Result<()>;             // 초기화 끝(Claude: system/init)
    async fn send_turn(&mut self, user: TurnInput) -> Result<EventStream>;  // CanonEvent 스트림
    async fn cancel(&mut self, how: Cancel) -> Result<()>;  // Interrupt | Kill
    fn health(&self) -> Health;                          // Alive | Busy | Dead, 마지막 이벤트 시각
    async fn close(self);                                // stdin 닫기 → 유예 → 트리 종료
}
```
- `multi_turn=false`인 제공자는 `send_turn` 한 번 뒤 `close`만 허용한다. 그러면 현재 방식(1회 실행)이 같은 인터페이스의 가장 단순한 구현이 된다.
- 재개(`resume`)는 trait에 넣지 않는다. 3.3에서 채택하지 않았고, 스레드 맥락은 L1 메모리가 프롬프트로 전달한다.
- 제공자별 대응: Claude는 `claude -p --input-format stream-json`, Codex는 `codex app-server`의 `thread/start`와 `turn/start`, Antigravity는 `agy -p --input-format stream-json` 또는 `agy acp`, Grok은 `grok agent stdio`.

### 5.2 Supervisor
| 관심사 | 설계 |
| --- | --- |
| 정책(설정값) | `per_query`(현재, 기본), `warm_standby`(예비 1개, 1회용), `per_thread`(스레드별 다중 턴). 제공자 능력이 없으면 아래 단계로 내려간다 |
| 예비 프로세스 | 마지막 질의의 `SessionSpec`으로 1개를 띄워 둔다. 새 질의의 서명이 같으면 쓰고, 다르면 버리고 새로 띄운다(그 질의는 현재와 같은 기동 시간). 사용한 뒤 다음 예비를 뒤에서 띄운다 |
| 스레드↔세션 | `per_thread`에서 키는 (스레드 ID, 프로필 ID, 서명). 캐릭터가 바뀌면 세션을 닫는다. 한 세션은 한 번에 한 턴 |
| 수명 | 유휴 타임아웃(초안 10분), 최대 상주 수(초안 2), 세션당 최대 턴(초안 8)과 컨텍스트 토큰 상한을 넘으면 닫고 새로 연다. 게임이 꺼지면 모두 닫는다. 값은 파일럿으로 정한다 `[추정]` |
| 장애 | `health`가 Dead면 버리고 현재 방식으로 그 질의를 처리한다. 연속 실패는 제공자 서킷 브레이커(docs/22 4.6)로 넘긴다 |
| 취소·타임아웃 | 워치독은 그대로 CanonEvent를 본다. 멈춤이면 `cancel(Interrupt)` 뒤 유예(초안 2초), 응답이 없으면 `cancel(Kill)`. 1회용 세션은 바로 Kill |
| 누수 방지 | 세션을 프로필에 묶고, 1회용이 기본이다. `per_thread`는 턴 입력에 지금과 같은 스레드 블록을 넣지 않는다(대화에 이미 있음). 대신 "이전 답은 근거가 아니다" 규칙은 시스템 프롬프트에 남는다 |
| 로그·대시보드 | 세션 이벤트(`session_spawn`, `session_ready`, `session_reuse`, `session_discard{reason}`, `session_dead`)를 SSE `log`와 질의 레코드 `marks`에 싣는다. 내용은 서명 해시, 소요 ms, 사유뿐이다 |

### 5.3 이벤트 정규화
- 경계는 docs/21의 CanonEvent(`tool_start`, `tool_end`, `text`, `partial`, `final`)다. 세션용으로 `ready`와 `turn_end{usage, cost}`를 더한다. Claude의 `result`가 `turn_end`와 `final`에 대응한다.
- 기존 계약과의 호환: 진행 단계와 확인된 사실(계약 22)은 `tool_start`/`tool_end`에서, 워치독(25.1)은 모든 이벤트에서, `lines` 선전달(23.2)은 `partial`에서, salvage(25.2)는 `tool_end`의 본문에서 나온다. 세션 방식에서도 입력이 같으므로 이 계층은 바뀌지 않는다.
- 파이프라인 화면의 `marks`는 그대로 쓴다. 예비 프로세스를 쓴 질의는 `spawn`이 질의 수신보다 앞서므로 "기동" 구간 대신 `session_reuse` 표시를 그린다.
- 다중 턴 세션에서는 `result` 뒤에 다른 이벤트가 올 수 있다 `[문서]`. 턴 경계는 이벤트 종류로 찾는다.

### 5.4 MCP 서버 통합
- 지금은 질의마다 python 프로세스 2~5개가 뜬다(서버별 초기화 64~90ms, 인터프리터 35~55ms `[관찰 docs/20]`).
- 안: Rust 실행 파일의 하위 명령 하나(`mcp`)가 `wowlocal`, `wowwiki`, `wowfstate`, `wowgame` 도구를 한 stdio 서버로 제공한다. CLI가 띄우는 자식이 1개가 되고 리스닝 포트는 없다(S12 유지).
- 도구 이름이 `mcp__<서버>__<도구>`로 코드와 프롬프트에 박혀 있다(docs/21 3절). 서버를 합치면 이름이 바뀌고 도구 정의 바이트와 캐시 접두가 달라진다. 그래서 1차는 **서버 이름 4개를 유지하고 실행 파일만 하나로** 한다(RR 3.1의 `mcp-local` 등). 서버 통합은 평가 재검증과 함께 따로 결정한다.
- 서비스 프로세스 안에서 도구를 직접 처리하는 방식(in-process)은 Claude에서는 SDK가 필요하고, Codex app-server와 ACP 계열은 클라이언트가 MCP 서버를 넘기는 방식이 제각각이라 채택하지 않는다.
- 프로필과 RPC 폴더처럼 질의마다 달라지는 값은 프로세스 인자에서 빼고, 서비스가 쓰는 포인터 파일(현재 질의의 프로필 ID, RPC 폴더)을 서버가 호출마다 읽게 한다. 이 변경이 5번과 3번의 전제다. 동시 질의에서 포인터가 섞이지 않게 세션별 파일로 둔다.

### 5.5 프로세스 격리
| 항목 | Windows | macOS(추후) |
| --- | --- | --- |
| 자식 트리 정리 | 세션마다 Job Object(`KILL_ON_JOB_CLOSE`). 서비스가 죽어도 CLI와 MCP 자식이 남지 않는다 | 프로세스 그룹과 `killpg` |
| 작업 폴더 | 세션별 빈 폴더. 캐시 범위가 작업 폴더 단위이므로 `[문서]` 경로는 고정 이름을 쓴다 | 같다 |
| 환경 변수 | 허용 목록(docs/22 I6). 지금의 전체 상속을 바꾼다. `MCP_TOOL_TIMEOUT`, `DISABLE_AUTOUPDATER`, `PATH`, 프로필 경로 정도만 넘긴다 | GUI 앱은 셸 PATH가 없으므로 `CliLocator`로 경로를 정한다 |
| 표준 입출력 | stdin, stdout 파이프. stderr는 읽어서 버린다(docs/22 I3) | 같다 |
| 자동 업데이트 | 상주 중인 프로세스는 옛 버전으로 남는다. 버전이 바뀌면 캐시 접두도 바뀐다 `[문서]`. 세션을 닫고 다시 띄우는 시점을 Supervisor가 정한다 | 같다 |

### 5.6 Tauri 앱과의 연결
- GUI 프로세스가 서비스이므로 Supervisor는 그 안의 작업이다. 창을 닫아 트레이로 가도 세션 정책은 유지하고, 앱 종료 때 모든 세션을 닫는다.
- 설정 화면(docs/22 3절 제공자 보기)에 더할 항목: 세션 정책(질의마다, 예비 1개, 스레드 유지), 유휴 타임아웃, 현재 상주 프로세스 수와 메모리, 마지막 폐기 사유. `settings.json`에는 `session: {policy, idle_s, max_live}`를 더한다.
- 로그인 상태가 `expired`가 되면 세션을 모두 닫는다. 제공자를 바꾸면 예비 프로세스를 버린다.
- IPC 작업은 읽기(`sessions.list`)와 쓰기(`sessions.close_all`) 둘이면 된다.

### 5.7 단계
| 단계 | 내용 | 조건 |
| --- | --- | --- |
| 0 | 계측 추가(2.5)와 `result`에서 바로 반환(1b). Python에서 가능 | 사용자 승인. 힐클라임 재개 여부와 무관 |
| 1 | Python에서 파일럿(6절). 판단용 실험이며 기본값은 바꾸지 않는다 | 0단계 계측 |
| 2 | Rust 이관(RR 4단계) 때 `AgentSession`과 Supervisor를 정식 구현. 정책 기본값은 `per_query` | 파일럿 결과, P6 go |
| 3 | `warm_standby`를 기본으로 전환 | 2단계 안정, 누수 시험 통과 |
| 4 | `per_thread`와 다른 제공자의 상주 프로토콜 | 평가로 정확도 불변 확인 |

## 6. 파일럿 실험 계획 (과제 E, 실행하지 않음)

| 항목 | 내용 |
| --- | --- |
| 가설 H1 | `result`에서 바로 반환하면 최종 기록이 중앙값 0.4초 이상 빨라진다 |
| 가설 H2 | `claude -p --input-format stream-json`은 입력 전에 `system/init`과 MCP 연결을 끝낸다. 그러면 예비 프로세스로 질문 입력부터 첫 스트림 이벤트까지가 지금의 기동+첫 토큰(중앙값 약 2.1초)에서 첫 토큰 수준(약 1.0초)으로 준다 |
| 가설 H3 | 같은 프로세스의 둘째 턴은 기동이 없고, `--json-schema`가 턴마다 적용된다 |
| 가설 H4 | `control_request`의 `interrupt`가 2초 안에 턴을 끝내고 다음 턴이 정상 동작한다 |
| 측정 지표 | 질문 입력→첫 스트림 이벤트, 질문 입력→`lines` 선전달, 질문 입력→`result`, 최종 기록까지, 프로세스 상주 메모리, 요청당 입력 토큰과 캐시 읽기·쓰기, 폐기된 예비 프로세스 수 |
| 대조군 | 같은 문항, 같은 순서, 같은 시간대에 현재 방식. 조건을 번갈아 실행하고 CPU 사용률을 함께 기록한다 |
| 표본 | 1차는 합성 문항 20개(평가 세트 아님, 로컬 도구만 쓰는 질문)로 H1~H4를 본다. 2차는 평가 세트 일부로 정확도 불변을 본다. 평가 실행은 사용자가 힐클라임 재개를 승인한 뒤에만 한다 |
| 안전 가드 | 표식 누수 시험: 턴 1의 도구 결과에 고유 표식을 넣고 턴 2(다른 프로필, 다른 스레드)의 프롬프트·답·도구 입력에 그 표식이 없는지 본다. 1회용 방식은 프로세스가 다르므로 0이어야 하고, 다중 턴 방식은 같은 스레드 안에서만 허용한다. 격리 옵션 확인: init 이벤트의 도구 수와 MCP 서버 목록이 현재 방식과 같다. 파일럿은 실서비스(8777)와 별도 프로세스, 별도 임시 데이터 폴더에서 돈다 |
| 회귀 기준 | 도구 정의 바이트와 시스템 프롬프트 접두가 현재와 같다(`bench/eval_prompt_size.py`). 하네스를 메시지로 옮기는 변형은 별도 실험으로 분리하고 평가 점수(정합성, 속도, 재시도, 캐시 적중)를 따로 낸다. 구조화 출력 거부율과 salvage 비율이 늘지 않는다 |
| 성공 기준 | H1: 최종 기록 중앙값 −400ms 이상. H2: 질문 입력→첫 스트림 이벤트 중앙값 −700ms 이상, p90 −1,000ms 이상, 예비 적중률 70% 이상(실서비스 조합 기준). 누수 0건. 정확도 지표 불변 |
| 중단 기준 | 입력 전 초기화가 안 된다(H2 기각), 스키마가 둘째 턴에 적용되지 않는다, 취소 뒤 세션이 깨진다, 누수 1건 이상, 상주 메모리가 프로세스당 400MB를 넘는다 |
| 롤백 | 정책을 `per_query`로 되돌리는 설정 하나. 파일럿 코드는 별도 모듈과 옵션 뒤에 두고 기본 경로를 바꾸지 않는다 |
| 비용 | 1차는 haiku 호출 약 80회(합성 20문항 × 조건 2 × 반복 2). 구독 사용량으로 차감된다. 사용자 승인 후 실행 |

## 7. 권고, 결정 트리, 위험

### 7.1 우선순위
| 순위 | 항목 | 기대 효과 | 난이도 | 선행 |
| --- | --- | --- | --- | --- |
| 1 | `result`에서 바로 반환 | 최종 기록 −0.4~0.8초 | 낮음 | 없음 |
| 2 | 계측 추가(2.5) | 이후 판단의 근거 | 낮음 | 없음 |
| 3 | 예비 프로세스 파일럿(H2~H4) | 채택 여부 판단 | 중간 | 2 |
| 4 | 질의별 인자를 프로세스 인자에서 빼기(프로필·RPC 폴더 포인터, 하네스 위치) | 예비 적중률, 캐시 접두 안정 | 중간. 평가 재검증 필요 | 3 통과 |
| 5 | Rust `AgentSession`과 Supervisor, `warm_standby` | 질의당 −0.9~1.9초 | 높음 | RR 4단계 |
| 6 | Rust 단일 실행 파일 MCP(서버 이름 유지) | 기동 −0.1~0.5초, 메모리 | 중간 | RR 1단계 |
| 7 | `per_thread` 다중 턴, 다른 제공자 상주 프로토콜 | 대화 접두 캐시 | 높음 | 5 안정 |

합계 기대치: 1과 5를 더하면 질의당 약 1.3~2.7초, 실서비스 중앙값 17.5초의 7~15%다 `[추정]`. 모델 생성과 도구 대기(합계 95%)는 이 작업으로 줄지 않는다. 그쪽은 docs/20과 docs/28의 후보(원격 호출 줄이기, 턴 수 줄이기)가 맡는다.

### 7.2 결정 트리
```
입력 전에 CLI 초기화가 끝나는가? (H2)
├─ 아니오 → 예비 프로세스 포기. 1b와 MCP 단일 실행 파일만 진행
└─ 예 → 둘째 턴에도 --json-schema가 적용되는가? (H3)
        ├─ 아니오 → warm_standby(1회용)만 채택. per_thread는 보류
        └─ 예 → interrupt가 안정적인가? (H4)
                ├─ 아니오 → warm_standby만 채택(취소는 kill)
                └─ 예 → warm_standby를 먼저 채택하고,
                        평가로 정확도 불변을 확인한 뒤 per_thread를 스레드 후속 질문에 한정해 검토
```

### 7.3 위험 등록부
| # | 위험 | 가능성 | 영향 | 완화 |
| --- | --- | --- | --- | --- |
| R1 | 원시 stream-json 입력과 control 프로토콜이 문서에 없어 CLI 버전에 따라 바뀐다 | 중간 | 높음 | 버전 범위 검사, 실패 시 `per_query` 폴백, 가짜 CLI 시험 |
| R2 | 상주 세션에서 캐릭터·스레드 간 맥락 누수 | 다중 턴에서 중간 | 높음 | 1회용 기본, 세션 키에 프로필, 표식 누수 시험 |
| R3 | 이전 턴 내용이 근거처럼 쓰여 정확도가 떨어진다 | 다중 턴에서 중간 | 높음 | 다중 턴은 평가 통과 뒤에만, 턴 수 상한 |
| R4 | 하네스를 메시지로 옮기면 답 품질이 달라진다 | 중간 | 중간 | 별도 실험, 채택 기준은 기존 힐클라임 규칙 |
| R5 | 예비 프로세스 예측이 자주 빗나가 이득이 없다 | 중간 | 낮음 | 서명에서 질의별 값 제거(7.1의 4), 적중률 계측 |
| R6 | 상주 프로세스 메모리(프로세스당 약 230~260MB)로 게임과 경합 | 중간 | 중간 | 최대 상주 수, 유휴 종료, 게임 종료 시 정리 |
| R7 | 상시 대기 프로세스가 약관의 통상 사용 범위를 벗어난다고 해석될 가능성 | 낮음~중간 `[미검증]` | 높음 | 예비 프로세스는 모델 호출 없이 대기, 게임 실행 중에만 유지, 필요하면 벤더에 문의 |
| R8 | 취소 뒤 세션 상태가 깨져 다음 턴이 오작동 | 중간 | 중간 | 취소한 세션은 재사용하지 않고 닫는다 |
| R9 | 고아 프로세스(서비스 비정상 종료) | 중간 | 중간 | Job Object, 시작 시 잔여 프로세스 점검 |
| R10 | CLI 자동 업데이트로 상주 프로세스와 새 프로세스의 버전이 달라져 캐시가 깨진다 | 높음(매일 갱신 관찰) | 낮음 | `DISABLE_AUTOUPDATER`, 버전 변경 감지 시 세션 재기동 |
| R11 | 유휴 압축 같은 백그라운드 요청이 구독 사용량을 쓴다 | 다중 턴에서 중간 | 낮음 | 유휴 타임아웃을 짧게, `idleCompaction` 끄기 |
| R12 | 이번 측정의 기동 절댓값이 부하에 따라 2~4배 달라졌다. 절감 기대치가 환경에 따라 변한다 | 높음 | 낮음 | 부하와 함께 계측(2.5) |

### 7.4 열린 질문
- 원시 CLI가 프롬프트 없이 init과 MCP 연결을 끝내고 대기하는가.
- 다중 턴 stdin 세션에서 `--json-schema`, `--max-turns`가 턴마다 어떻게 적용되는가.
- 사용자 메시지로 보낸 `/clear`가 원시 CLI 세션을 초기화하는가.
- 우리 MCP 도구가 `-p`에서 tool search로 지연 로딩되는가(되면 조회 한 번이 더 든다).
- 실서비스가 1시간 캐시 TTL을 실제로 받는가.
- 2.4의 기동 3.8~4.5초와 실서비스 0.9~2.1초의 차이 원인.
- "제품 안에서 Claude Code 실행" 조항이 사용자가 따로 설치한 CLI를 호출하는 공개 배포 앱에도 적용되는가.
- Codex app-server, `agy acp`, `grok agent stdio`가 한 프로세스에서 세션 여러 개를 받는가. 클라이언트가 넘긴 MCP 서버를 어떻게 다루는가.
- Antigravity CLI의 Windows 지원 범위와 헤드리스 쿼터. xAI 약관의 자동화 조항.

### 7.5 사용자 결정이 필요한 것
| ID | 질문 | 권고 |
| --- | --- | --- |
| A1 | `result`에서 바로 반환과 계측 추가를 Rust 이관 전에 Python에 넣을지 | 넣는다. 작고 되돌리기 쉽다 |
| A2 | 예비 프로세스 파일럿(haiku 약 80회, 합성 문항)을 실행할지와 시점 | 계측 뒤 실행 |
| A3 | 상주 프로세스 메모리 상한(예비 1개 약 250MB 상시)을 받아들일지 | 게임 실행 중에만 유지하는 조건으로 수용 |
| A4 | 하네스를 시스템 프롬프트에서 사용자 메시지로 옮기는 실험을 힐클라임 항목으로 올릴지 | 올린다. 캐시 접두 안정에도 이득이다 |
| A5 | docs/22 S3의 제공자 범위에 Antigravity CLI를 후보로 넣을지 | 넣되 설치와 평가는 별도 승인 |
| A6 | `DISABLE_AUTOUPDATER`로 CLI 갱신 시점을 앱이 관리할지 | 상주 방식을 채택할 때 함께 결정 |

## 8. 출처 (접근일 2026-12-04)

`직접`은 필자가 페이지를 열어 확인한 것, `위임`은 조사 에이전트가 요약 도구로 읽은 것이다. 위임 항목의 플래그 철자는 구현 전에 원문에서 다시 확인한다.

| # | URL | 결과 | 확인 내용 |
| --- | --- | --- | --- |
| 1 | https://code.claude.com/docs/en/legal-and-compliance | 성공(직접) | 인증 정책, 제품 내 실행 조건, 개정일 없음 |
| 2 | https://code.claude.com/docs/en/prompt-caching | 성공(직접) | TTL 구분, 무효화 요인, 캐시 범위, 확인 방법 |
| 3 | https://code.claude.com/docs/en/headless | 성공(위임) | init, MCP 연결 대기, `--bare`, 종료 신호 |
| 4 | https://code.claude.com/docs/en/cli-reference | 성공(위임) | 플래그 |
| 5 | https://code.claude.com/docs/en/agent-sdk/streaming-vs-single-mode | 성공(위임) | 스트리밍 입력 메시지 형태, interrupt |
| 6 | https://code.claude.com/docs/en/agent-sdk/overview | 성공(위임) | 제3자 문구, 바이너리 실행 |
| 7 | https://code.claude.com/docs/en/authentication | 성공(위임) | 인증 우선순위, `setup-token` |
| 8 | https://code.claude.com/docs/en/agent-sdk/sessions | 성공(위임) | 재개, 저장 위치 |
| 9 | https://code.claude.com/docs/en/agent-sdk/mcp | 성공(위임) | 전송 타입, 연결 대기 변수 |
| 10 | https://code.claude.com/docs/en/agent-sdk/agent-loop | 성공(위임) | 턴, 압축, `/clear` |
| 11 | https://code.claude.com/docs/en/agent-sdk/typescript | 부분(위임) | `startup()`, `prewarm()`, 대기 메모리 |
| 12 | https://code.claude.com/docs/en/agent-sdk/python, /mcp, /env-vars, /model-config, /commands | 부분(위임) | 클라이언트 메서드, http 설정, 일부 변수 |
| 13 | https://support.claude.com/en/articles/15036540-use-the-claude-agent-sdk-with-your-claude-plan | 성공(위임) | 구독 한도 차감 |
| 14 | https://raw.githubusercontent.com/anthropics/claude-agent-sdk-python/main/src/claude_agent_sdk/_internal/transport/subprocess_cli.py, .../query.py | 성공(위임) | CLI 플래그, `control_request` 형태 |
| 15 | https://learn.chatgpt.com/docs/non-interactive-mode, /auth, /app-server, /extend/mcp, /codex-sdk, /mcp-server, /agent-approvals-security, /auth/ci-cd-auth | 성공(위임) | exec, 로그인, app-server, MCP, SDK, 샌드박스 |
| 16 | https://learn.chatgpt.com/docs/cli/reference, /config-file/config-reference | 부분(위임, 앞 10만 자) | resume, `features.shell_tool` |
| 17 | https://openai.com/policies/terms-of-use/, /service-terms/ | 성공(위임) | 추출·공유 금지 조항 |
| 18 | https://github.com/google-gemini/gemini-cli (README, docs/cli/headless.md, cli-reference.md, acp-mode.md, resources/tos-privacy.md) | 성공(위임) | 2026-06-18 이전 공지, 헤드리스, ACP, 약관 |
| 19 | https://developers.googleblog.com/an-important-update-transitioning-gemini-cli-to-antigravity-cli/ | 성공(위임) | 발표일, 종료일 |
| 20 | https://antigravity.google/terms, /docs/plans/, /docs/cli/headless, /docs/cli/acp/, /docs/mcp/, /docs/permissions/, /docs/sdk/overview/ | 성공(위임) | 6조 허용·금지, 헤드리스, ACP, MCP, 권한 |
| 21 | https://grok.com/news/grok-build-cli, https://docs.grok.com/build/overview, /build/cli/headless-scripting, /build/cli/reference, /build/features/mcp-servers | 성공(위임) | 발표, 로그인, 헤드리스, ACP, MCP |
| 22 | https://github.com/xai-org/grok-build (README, user-guide 02, 14, 15) | 성공(위임) | 인증, 헤드리스, agent 모드 |
| 23 | https://x.ai/legal/terms-of-service | 실패(403) | 없음 |
| 24 | https://grok.com/legal/terms-of-service | 실패(404) | 없음 |
| 25 | https://antigravity.google/docs/cli/overview, /docs/ide/extensions/other-editors/ | 실패(리다이렉트 스텁, 404) | 없음 |

로컬 확인: `claude --help`(2.1.336), `claude --version`, `where`, `codex --version`. 측정 스크립트와 원시 결과는 저장소에 넣지 않았다.
