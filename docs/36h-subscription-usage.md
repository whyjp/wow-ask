# 36h. 구독 사용량 표시: 제공자별 출처 조사, 통일 스키마, 애드온·대시보드 표시

## 문서 정보
- 작성: 2026-12-08. 상태: **조사 완료, 구현 진행.** 구현 단위는 9절.
- 상위 문서: [36e](36e-default-login-impl.md)(경로·상태·API), [36f](36f-playground.md)(playground), [36g](36g-direct-oauth-agent.md)(직접 호출 경로). 계약: [11](11-mvp-contract.md) 46절(슬롯 필드 `usage`).
- 사용자 요구(2026-12-08): 구독 사용량을 애드온과 대시보드에 보인다. 애드온은 하단 채팅 줄 근처에 **현재 제공자 / 모델 / 추론단계 / 사용량(막대) %** 한 줄. 시간(5시간)·주간 사용량의 방식이 제공자마다 다르므로 유의한다.
- 표기: `[관찰]` 이 PC 에서 직접 확인(실행·파일·바이너리 문자열), `[미검증]` 확인하지 못함, `[결정]` 이 문서의 설계 판단.
- 조사는 읽기 전용이다. 모델 호출과 로그인은 하지 않았다. 실제 값(퍼센트, 시각, 계정 식별자)은 이 문서에 쓰지 않는다.

## 0. 요약
1. **세 경로 모두 값을 줄 길이 있다.** claude.cli 는 질의 중 stream-json 에 오는 `rate_limit_event`, codex.cli 는 공식 `codex app-server` 의 `account/rateLimits/read`, gemini.agy 는 `agy usage --json`. 모두 CLI 가 자기 로그인으로 읽어 주는 값이고, 우리가 저장된 토큰을 읽어 제공자 API 를 부르지 않는다.
2. **창 모델이 구독마다 다르다.** claude(Pro·Max 등)·codex·agy 는 플랜에 따라 5시간 창이 있거나 없고, 주간 창이 하나이거나 모델별로 더 있다. 그래서 창 종류와 개수를 코드에 고정하지 않는다: 제공자가 알려 준 종류를 그대로 창으로 쓰고 모르는 종류는 원문 라벨로 보인다. 통일 스키마는 창 목록과, 막대에 보일 창(binding)이다. binding 은 **다음 한도에 가장 가까운 창**(리셋이 가장 이른 창, 이미 한도에 닿은 창이 있으면 그 창)이고 퍼센트가 큰 창이 아니다(3절).
3. **수집 방식이 다르다.** claude 는 질의 중 딸려 오는 값을 우리가 받아 둔다(이벤트). codex·agy 는 명령을 백그라운드로 돌린다(명령, TTL 300초, 실패 시 60초 쉼). 둘 다 질의 경로에 지연을 더하지 않는다.
4. **미지원:** SIWC(`openai.siwc`, 조회 API 가 없다). `claude.oauth` 는 목록에 없다(`listed=False`). SIWC 보기는 `manage_url`(ChatGPT 사용량 화면)을 싣는다(2.4절).
5. **전달:** 서비스 → 애드온은 슬롯 레코드 하나뿐이라(게임 안에서 서비스를 직접 부르지 못한다) 끝난 레코드(`ok`/`error`)에 선택 필드 `usage` 를 얹는다. 갱신 시점은 질의가 끝날 때다. 대시보드는 새 `GET /api/usage`.

## 1. 하네스 경계와 손대지 않는 것
- 바이트 불변 파일(`prompts.py`, `claude_runner.py`, `executors/claude_cli.py`, `harness_*.py`, `service.py` 본문)은 고치지 않는다. 앵커(SYSTEM_PROMPT `62daab772287`, CACHE_SCHEMA 3, 본문 해시 `39dd3875000d451e`, epoch `e0684fc534b8`)는 `test_playground.AnchorTest` 가 고정한다.
- `executors/codex_cli.py`·`agy_cli.py` 는 `ROUTE_SIG_FILES` 재료라 바이트가 바뀌면 그 경로의 답 캐시 id 가 바뀐다. 이 기능은 어댑터를 고치지 않는다(다른 브랜치가 고치는 중이기도 하다).
- 새 모듈은 `service.EPOCH_EXCLUDED` 에 이유와 함께 올려야 한다(`test_cache_route`가 요구). 이 목록은 epoch 재료가 아니라 service.py 의 사전 한 곳이고, 본문 해시(`EPOCH_SERVICE_NAMES`)에는 들어가지 않는다. 이 사전에 줄을 더하는 것이 service.py 에서 바뀌는 전부다.

## 2. 제공자별 사실

### 2.1 claude.cli: 질의 중 이벤트 `[관찰]` + 줄 모양 `[미검증]`
- CLI 2.1.339(이 PC)의 바이너리 문자열에서 확인: 스트림 메시지 종류 `rate_limit_event`(필드 `rate_limit_info`), 그 안의 상태 `allowed` / `allowed_warning` / `rejected`, `rateLimitType`(`five_hour`, `seven_day`, `seven_day_opus`, `seven_day_sonnet`, `overage`), `utilization`, `resetsAt`(epoch 초), `surpassedThreshold`, 초과 사용(`isUsingOverage`, `overageStatus`). 내장 문서 문구: 창별 사용률은 5시간 세션·7일 주간·초과 포함 주간(모델 묶음) 구독 창이고 `anthropic-ratelimit-unified-*` 응답 헤더에서 읽으며, `utilization` 은 창을 채운 비율(보통 0~1, 한도를 넘으면 1 초과), `resetsAt` 은 epoch 초, **API 키·Bedrock·Vertex 세션에서는 늘 없다**. 창의 값은 퍼센트·리셋·상태·임계가 움직일 때마다 이벤트로 나온다.
- 우리 쪽: `executors/claude_cli.RawEventParser.feed` 는 `rate_limit_event` 를 만들 정규 이벤트가 없어 `heartbeat` 로만 처리한다(내용 버림, 테스트 픽스처 `executor_claude_fixtures.json` 에 종류 이름만 있다). 이 파일은 바이트 불변이다.
- **길 `[결정]`:** 연결 계층이 질의에 넘기는 `popen`(`spawn.runner_kw()` → `claude_runner.ask(popen=…)` → `ClaudeCliExecutor(popen=…)`, 확인함)을 감싸 돌려받은 프로세스의 `stdout` 만 얇은 줄 중계기로 바꾼다. 중계기는 원래 줄을 그대로 흘리고(반복·`readline`·`read`·`close` 전달), `"rate_limit_event"` 가 든 줄만 따로 읽어 `usage` 저장소에 넣는다. 실패해도 줄 전달은 그대로다. 실행기·러너 바이트는 그대로다.
- 실제 모양 `[관찰: @anthropic-ai/claude-agent-sdk 0.3.337 타입 정의]`: `{type:"rate_limit_event", rate_limit_info:{status, resetsAt?, rateLimitType?, utilization?, overageStatus?, isUsingOverage?, surpassedThreshold?, …}}`. **이벤트 하나는 창 하나(`rateLimitType`)** 를 말하고 5시간·주간을 한 번에 주지 않는다. 그래서 저장소가 종류별로 받은 창을 누적해 병합한다. `utilization` 은 0~1 비율(출처별로 스케일을 고정하고 값으로 추정하지 않는다), `resetsAt` 은 epoch 초. 종류 값은 `five_hour`, `seven_day`, `seven_day_opus`, `seven_day_sonnet`, `seven_day_overage_included`(내장 문서는 "초과 포함 주간, 모델 묶음별"이라 부른다 `[관찰]`. 모델별 버킷의 주간 창일 가능성이 높아 라벨을 확정하지 않고 id 원문을 그대로 보인다 `[미검증]`), `overage`(추가 사용량) 와 그 밖의 값이다. **플랜 이름(Pro·Max)을 가정하지 않는다.** 아는 종류는 id·라벨 표(3절)로, 모르는 종류는 원문을 id·라벨로 그대로 쓴다(버리지 않는다).
- 스트리밍 질의에만 있다(`tier=deep` 또는 `proc_holder` 가 있는 질의. fast·salvage 는 JSON 한 덩어리라 이벤트가 없다).
- 실제 줄 `[관찰: CLI 2.1.340, claude -p --output-format stream-json --verbose, 구독 로그인]`: `rate_limit_info` 의 키는 `status`, `resetsAt`, `rateLimitType`, `overageStatus`, `overageDisabledReason`, `isUsingOverage`, `unifiedWindows` 이고 **최상위에 `utilization` 이 없다.** 퍼센트는 `unifiedWindows.<종류>.{utilization, resetsAt, status}` 안에만 온다(마스킹한 줄이 `tools/wowf_ask/testdata/claude_rate_limit_event_2_1_340.jsonl`). `utilization` 이 0~1 비율이라는 근거는 Agent SDK Python 문서(`RateLimitInfo.utilization` "0.0 to 1.0")와 실제 값 0.25(주간 25%) 정황이다 `[미검증: 화면의 퍼센트와 직접 대조하지 못함]`. 상태줄 JSON 의 `rate_limits.<five_hour|seven_day>.used_percentage`(0~100)는 같은 수치의 다른 표면이고 상태줄 설정을 바꿔야 해서 쓰지 않는다.
- 파서는 관대하게 만든다: 최상위 `rateLimitType`+`utilization`+`resetsAt`+`status`(경고·한도 도달 때의 옛 모양), `rate_limit_info` 안의 창별 맵(`unifiedWindows` 와 `windows`: 키가 `five_hour`·`seven_day`·`seven_day_opus`·`seven_day_sonnet`·`seven_day_overage_included` 인 사전 또는 `type`·`rateLimitType` 이 든 목록)을 읽는다. 맵의 창이 최상위와 같은 id 면 맵의 값이 이기고 맵에 없는 항목(상태·리셋)은 최상위 값으로 채운다. 읽지 못하면 무시한다.
- 퍼센트가 없고 상태만 오면 `rejected` 는 100%, `allowed_warning` 은 퍼센트 모름·경고(주의 색), `allowed` 는 모름(정상)이다.
- **쓰지 않는 길(공식 제어 요청 `get_usage`):** SDK 타입 정의에 실험 표시로 있는 `control_request` `get_usage`(응답: `subscription_type`, `rate_limits{five_hour, seven_day, seven_day_opus, seven_day_sonnet, model_scoped[]…}`, 퍼센트 0~100·리셋 ISO)는 질의 전에도 값을 줄 수 있으나, CLI 가 `/api/oauth/usage` 를 대신 부르는 것이라 호출 한도(429, 최대 1시간 대기)가 보고되어 있고 이름·모양이 바뀔 수 있다 `[2차, 미검증]`. 구현하지 않는다.
- **쓰지 않는 길:** Claude CLI 가 저장한 구독 OAuth 토큰을 읽어 `/api/oauth/usage` 를 직접 부르는 방법(바이너리에 같은 경로 문자열이 있다 `[관찰]`). 구독 자격 증명 중계라 약관상 금지 쪽이다(36g 3.1). 대화형 `/usage` 슬래시 명령을 `claude -p` 로 돌리는 방법은 모델 호출이 될 수 있어 확인하지 않았다 `[미검증]`.

### 2.2 codex.cli: `codex app-server` 의 `account/rateLimits/read` `[관찰]`
- `codex exec --json` 이벤트에는 토큰 사용량(`turn.completed.usage`)만 있고 한도 정보가 없다(어댑터 정규화와 `scenarios_codex.json` 확인). 그래서 질의 중 값은 없다.
- `codex app-server`(codex-cli 0.172.0, 실험적, 표준 입출력 JSON-RPC)에 `initialize` → `initialized` → `account/rateLimits/read` 를 보내면 한도 스냅샷을 준다(이 PC 에서 1회 실행 확인, 스키마는 `codex app-server generate-json-schema` 로 확인). 응답: `rateLimits.primary`, `rateLimits.secondary` 각 `{usedPercent(정수), windowDurationMins, resetsAt(epoch 초)}`, 이 PC 에서 primary 300분(5시간)·secondary 10080분(주간). `rateLimitsByLimitId` 에 한도 묶음별 사본이 있다. 모델 호출이 아니다.
- 응답에는 `accountId`, `planType`, 크레딧 잔액(`credits.balance`), 리셋 크레딧 목록이 같이 온다. **쓰는 값은 창의 세 값뿐이고 나머지는 읽는 즉시 버린다.**
- 창 이름은 primary/secondary 가 아니라 `windowDurationMins` 로 정한다(표: 300 → `5h`, 1440 → `day`, 10080 → `week`, 약 월 → `month`, 표 길이의 ±5% 는 같은 창, 표에 없는 길이는 `m<분>` 이고 라벨은 "N시간"·"N일"로 자동 표기, 길이를 모르면 primary/secondary 원문). 플랜에 따라 창이 하나뿐이거나 길이가 다를 수 있어 개수·길이를 서비스가 준 대로 쓴다.
- 기본 버킷은 `rateLimitsByLimitId["codex"]`(없으면 단일 `rateLimits`)이고, 다른 버킷(모델별 한도, `limitName`)이 있으면 `<버킷 id>.<창 id>` 로 뒤에 붙이고 라벨에 버킷 이름을 쓴다(창은 모두 합쳐 최대 6개). 한도 도달은 `ordinaryUsageAllowed == false` 또는 스냅샷의 `rateLimitReachedType` 이 있을 때 가장 많이 찬 창을 `full` 로 올려 표시한다 `[관찰: openai/codex app-server 프로토콜 정의]`. `usedPercent` 는 0~100(100 초과 가능)이다.
- 어댑터는 이 경로를 쓰지 않는다. 연결 계층이 그 Route 의 찾기·자식 환경·Job Object·`CREATE_NO_WINDOW` 로 `codex app-server` 를 15초 제한으로 띄우고 읽은 뒤 끝낸다. 실험 기능이라 형식이 바뀔 수 있다: 파싱에 실패하면 그 수집은 없는 것으로 보고 60초 쉰다.

### 2.3 gemini.agy: `agy usage --json` `[관찰]`
- `agy usage [--json | --output-format text|json|stream-json]`(agy 1.5.26). 이 PC 에서 JSON 으로 1회, 텍스트로 1회 실행. 모델 호출이 아니다(`num_turns` 0, 토큰 0). 저장된 대화 목록은 늘지 않았다.
- JSON: `status`(`SUCCESS`), `command.data.groups[]` 각 `{name, description, buckets[]}`, 버킷 `{id, name, description, window("weekly"), remaining_fraction(0~1, **남은** 비율), reset_time(ISO 8601 UTC)}`. 응답 최상위의 `conversation_id` 와 `response` 문자열은 버린다. 이 PC 에서는 버킷 하나(Gemini 묶음의 주간 한도)다. 설명 문구는 "그룹 안의 모델은 한도를 공유하고 비용에 비례해 소모한다"는 뜻이다.
- 사용률은 `round((1 - remaining_fraction) * 100)`, 리셋은 ISO 를 epoch 초로 바꾼다. 창 주기는 `window`·버킷 id·이름에서 알아낸다(`five-hour`·`5h` → `5h`, `weekly` → `week`, `daily` → `day`, `monthly` → `month`, 모르면 버킷 id). 키는 snake_case 와 camelCase 둘 다 읽는다. 이 PC 의 값은 주간 버킷 하나지만 유료 플랜은 묶음("Gemini Models" 등)마다 5시간과 주간 버킷이 온다 `[2차: 외부 도구 문서, 값 미검증]`: 버킷이 여럿이면 버킷 id 를 창 id 로, 묶음 이름과 주기를 라벨로 쓴다. `remaining_fraction` 이 없는 버킷은 사용량 모름(퍼센트 없음, 가득 찬 것으로 그리지 않는다), `disabled` 버킷은 건너뛴다.
- 유료 플랜 출력 `[관찰 2026-12-09, 실행은 main]`: 묶음 둘("Gemini Models", "Claude and GPT models")마다 주간 버킷과 5시간 버킷("Five Hour Limit Remaining")이 온다. 주기는 버킷 `window`·id·이름에서 읽고, id 가 없으면 창 id 를 `<묶음 계열>-<주기>` 로 만든다(두 묶음의 주간이 같은 id 가 되지 않게). 쓰지 않은 묶음의 `reset_time` 은 `1970-01-01T00:00:00Z`(epoch 0)이고 리셋 모름(`null`)으로 읽는다(남은 시간·날짜를 보이지 않는다). 버킷의 정확한 키 이름(id 유무)은 기록된 원문이 없어 `[미검증]` 이다.
- 실행 시점: agy 질의가 **끝난 뒤**와 대시보드가 보고 있을 때만(질의 중 동시 실행이 되는지는 `[미검증]`이라 질의 중에는 돌리지 않는다).
- 로그아웃 상태에서의 출력은 확인하지 않았다 `[미검증]`: `status` 가 `SUCCESS` 가 아니거나 모양이 다르면 수집 실패로 본다.

### 2.4 후보만 적고 구현하지 않는 경로
| 경로 | 후보 | 상태 |
|---|---|---|
| `claude.oauth` | `/v1/messages` 응답의 `anthropic-ratelimit-unified-*` 헤더(CLI 가 읽는 것과 같은 헤더 이름이 바이너리에 있다 `[관찰]`). 어댑터가 없다(`ADAPTERS`) | 표시 "미지원", 어댑터가 생기면 헤더를 `usage` 이벤트로 올린다 |
| SIWC `openai.siwc` | 공식 문서상 사용량·한도 조회 API 가 없다. `/v1/responses` 의 `usage` 는 토큰 수뿐이다. 한도는 오류(`subscription_sharing_usage_limit_exceeded`, 429 또는 스트림 중 `response.failed`)로만 알고 리셋 시각을 알려 주지 않는다 | 수집기 없음(`source=none`, `unsupported`). `UsageStore.view` 가 `manage_url`(`https://chatgpt.com/settings/usage`, `usage.MANAGE_LINKS`)을 싣고 화면은 "Manage usage" 링크를 보인다. 한도 오류는 질의 결과의 한도 신호(`reason=quota_exhausted`, `resets_at=null`)로 간다(36g 4.1) |

## 3. 통일 스키마
```
usage(route) = {
  route, as_of(epoch 초|null), source: "event"|"command"|"none", stale(bool),
  state: "ok"|"empty"|"unsupported"|"not_ready",
  windows: [ {id, label, used_pct(0~100 정수|null), resets_at(epoch 초|null), status("ok"|"warn"|"full"|null), reset_passed(bool), scope(null|"opus"|"sonnet"|"gemini"|"claude_gpt"), exhaust(bool)} ],
  binding: <창 id|null>, pct(binding 창의 used_pct|null), level("ok"|"warn"|"danger"|null),
  warn(bool: 막대에 보이지 않는 다른 창이 90% 이상이거나 한도에 닿았다), extra(bool: 추가 사용량 사용 중, claude 이벤트의 불리언 하나)
}
```
- `state`: `ok` 값이 있다. `empty` 지원하는 경로인데 아직 받은 값이 없다(claude 는 질의를 한 번 하기 전, 명령형은 첫 수집 전). `unsupported` 수집기가 없는 경로(`claude.oauth`, SIWC). `not_ready` 경로 상태가 연결(`logged_in`·`expiring`·`rate_limited`)이 아니다: 로그인되지 않았거나 설치되지 않았거나, 아직 확인하지 못해 `unknown` 이다(값이 있어도 보이지 않는다). 서비스가 상태를 주기로 다시 확인하므로(36e 2.2절) 로그인된 경로가 TTL 만료로 `not_ready` 에 머무르지 않는다. 연결이 확인된 claude 가 첫 질의 전에 보이는 값 없음은 `empty` 다(정상).
- 창 id 와 라벨(한국어, 애드온은 영문 키로 번역):

| id | 라벨 | 출처 |
|---|---|---|
| `5h` | 5시간 | claude `five_hour`, codex 300분 |
| `week` | 주간 | claude `seven_day`, codex 10080분, agy `weekly` |
| `week_opus`, `week_sonnet` | 주간 Opus, 주간 Sonnet | claude `seven_day_opus`, `seven_day_sonnet`(scope 가 같은 모델일 때만 binding 에 든다) |
| 원문 | 원문 그대로 | claude 의 그 밖의 `rateLimitType`(`seven_day_overage_included`, `overage`, 모델별 새 종류) |
| `day`, `month` | 일간, 월간 | codex 1440분, agy `daily`·`monthly` |
| `m<분>` | N일·N시간·N분 | codex 표에 없는 분 창 |
| `<버킷>.<창>` | 버킷 이름 + 창 | codex 모델별 버킷 |
| `<버킷 id>` | 버킷 이름 | agy 그 밖의 버킷 |
- 사용률 표기는 정수 반올림, 0~100 으로 자른다(claude 의 1 초과는 100). 변환: claude `utilization` × 100, codex `usedPercent` 그대로, agy `(1 - remaining) × 100`.
- `reset_passed`: `resets_at` 이 지금보다 이르거나 같다. 그 창은 0% 로 간주하지 않고, 새 값을 받기 전까지 이전 퍼센트와 상태를 내보내지 않는다("리셋됨(확인 전)" 표시, binding 에서 제외). 저장소에는 마지막 관측값이 남는다. 모든 창이 이렇다면 `binding` 은 null, `level` 은 null.
- **binding(막대에 보일 창)** = 지나지 않은 창 중 **리셋 시각이 가장 이른 창**(다음 한도에 가장 가까운 창, 보통 5시간 창이 먼저 찬다). 퍼센트가 큰 창을 고르지 않는다. 예외: 이미 한도에 닿아 지금 질의를 막는 창(상태 `full` 또는 사용률 100 이상)이 있으면 그 창(여럿이면 리셋이 이른 창)이 우선이다. 리셋 시각을 모르는 창은 뒤로 가고, 동률이거나 모두 모르면 짧은 창 먼저(`5h` < `day` < `week` < `month`, 그 밖은 뒤). scope 가 있는 창은 지금 쓰는 모델이 그 계열일 때만 후보다(claude: 모델 이름에 `opus`/`sonnet` 포함 여부, agy: 묶음 "Gemini Models" → `gemini`, "Claude and GPT models" → `claude_gpt`. 후보가 없거나 모델을 모르면 리셋 전 창 전부). 모델 계열을 알 때만, 그 계열과 무관하고 사용량이 0% 인 묶음의 창을 보기에서 접어 숨긴다(저장소에는 남는다). 모델 계열을 모르면(agy 기본 모델처럼 표시명에 계열이 없을 때) 모든 묶음의 창을 보이고 경고도 모든 창을 본다. 5시간 창이 없는 구독은 남은 창 중 같은 규칙으로 정해진다.
- **warn:** binding 이 아닌 다른 창(리셋 전)이 90% 이상이거나 한도에 닿았으면 참. 가까운 창이 한가해도 주간이 거의 찼다는 신호를 놓치지 않게 막대 옆에 작은 경고 표시를 붙인다. 지금 모델 계열의 창만 센다(다른 모델 묶음의 창이 차 있어도 경고하지 않고 툴팁에만 보인다).
- `level`(binding 창의 값): 70% 이상 `warn`(주의), 90% 이상 `danger`(위험) — 기존 대시보드·애드온 색 체계의 임계. 퍼센트를 모르면 상태 `warn`→`warn`, `full`→`danger`.
- **오래됨(stale):** 명령형(codex·agy)은 관측 시각 `as_of` 가 15분(수집 주기 5분의 3배)을 넘으면 참이다. **이벤트형(claude)은 나이로 오래됨을 정하지 않는다**: 이벤트는 값이 바뀔 때만 오므로 "질의는 했는데 이벤트가 없다"는 오래됨의 근거가 아니다. 마지막 값을 유지하고 나이("N분 전 값")만 보인다. 이벤트형은 다른 곳(대화형 CLI·다른 PC)에서 쓴 양을 모를 수 있다는 점을 툴팁에 밝힌다. 오래됨이면 값은 지우지 않고 막대를 흐리게 한다.
- **한도 도달 표시:** binding 창이 한도에 닿았으면(상태 `full` 또는 100%) 막대 대신 "한도 도달, N시간 M분 뒤 리셋"(리셋을 모르면 "한도 도달")을 위험 색으로 보인다. 한도에 닿았다는 신호는 퍼센트보다 우선한다(claude `rejected`, codex `rateLimitReachedType`·`ordinaryUsageAllowed=false`, agy 남은 비율 0). 질의 전에도 사용량 조회 값이 한도 도달이면 이 표시가 나온다. 한도 오류(36a 4.4 의 `limit`)로 만든 창: 사용량 출처가 없는 경로(`claude.oauth`)나 아직 창이 없는 경로에서 리셋 시각을 아는 한도 오류가 오면 `limit`(라벨 "사용 한도") 창 하나를 만든다. 출처가 없는 경로는 그 창이 리셋 전일 때만 `state=ok` 로 보이고 리셋이 지나면 다시 `unsupported` 다. `at_limit(보기)` 는 binding 창이 리셋 전이고 한도에 닿았는지를 돌려준다(연결 계층의 차단 해제 판정이 쓴다).
- **소진 예상(`exhaust`):** 창 길이(id 에서 알아낸다: 5시간·주간·일·월·`m<분>`)와 리셋 시각으로 지난 비율을 구해 `사용률 ÷ 지난 비율 ≥ 100` 이고 사용 10% 이상 100% 미만, 지난 비율 2% 이상일 때만 참. 툴팁에만 "이 속도면 리셋 전 소진 예상"을 보이고 막대 색에는 쓰지 않는다. 페이스 예측(알림 포함)은 후속 후보다.
- **단위 고정:** 값 크기로 단위를 추정하지 않는다. claude `utilization` 은 0~1 비율(음수는 버리고 1 초과는 100), codex `usedPercent` 는 0~100(0~101 밖은 다른 단위가 샌 값이라 버린다), agy `remaining_fraction` 은 0~1(밖은 모름).
- 병합: 이벤트는 같은 id 의 창만 바꾸고 다른 창은 유지한다. 명령형은 받은 창 집합으로 통째 바꾼다.
- 저장소(`usage.json`, 설정 폴더, 허용 키 고정): `{"schema":1, "routes": {<route>: {"as_of", "source", "windows":[{"id","used_pct","resets_at","status","scope","label"}], "extra"(참일 때만)}}}` 만. 이메일·계정 id·플랜·크레딧·대화 id·토큰은 어느 단계에서도 저장하지 않는다. 8일이 지난 항목은 읽을 때 버린다.

## 4. 수집·갱신 규칙
- 수집기는 경로별 작은 어댑터다: `event`(claude 줄 중계기가 호출), `command`(codex·agy 가 주입된 실행 함수로 수집). 파서는 순수 함수다(입력 문자열·사전 → 창 목록).
- 명령형은 백그라운드 스레드 한 개씩(경로당), 최소 간격 300초, 질의가 끝날 때(`_note_result`)는 60초, 실패 뒤 60초 쉼, 로그인 상태가 `logged_in`·`expiring`·`rate_limited` 일 때만, `--fake` 서비스와 `WASK_USAGE=0` 에서는 돌지 않는다. `GET /api/usage` 가 오래된 값을 보면 같은 규칙으로 갱신을 시작한다(응답은 기다리지 않는다).
- 서비스의 주기 상태 확인(`refresh_statuses`, 36e 2.2절)이 끝날 때마다 활성 경로의 명령형 갱신을 건다(`ConnectRuntime._kick_active_usage` → `refresh_async`, 위 최소 간격·준비 판정·실패 쉼이 그대로 적용된다). 그래서 상태가 복구된 뒤 첫 질문이 끝난 레코드부터 활성 codex·agy 의 값이 담긴다. 활성이 아닌 경로는 이 갱신으로 수집하지 않는다(대시보드가 볼 때의 `GET /api/usage` 갱신만).
- 질의가 `rate_limited` 로 끝나면 그 한도의 창을 `full` 로 올리고 갱신을 시작한다. 한도 오류에 리셋 시각이 있으면 리셋이 30분 안쪽인 창(agy 의 "Resets in …" 와 `reset_time` 은 1분 안에서 맞는다 `[관찰]`), 없으면 가장 많이 찬 창이다. 한도 차단 중이라 부르지 않은 질의(`limit.held`)는 값을 바꾸지 않고 갱신만 시작한다.
- codex·agy 의 값은 질의가 끝난 뒤에 갱신되므로, 그 질의의 애드온 레코드는 직전 값을 담는다(`as_of` 로 알 수 있다). claude 는 질의 중에 값이 오므로 같은 질의의 레코드에 반영된다.

## 5. 전달 경로(서비스 → 애드온)
- 확인: 애드온이 서비스에서 받는 길은 슬롯 `Data.lua` 한 가지(1회용 `LoadAddOn`)이고 질의가 있을 때만 읽는다(계약 11 4절). 그래서 사용량은 **끝난 레코드의 선택 필드**로 얹는다. 새 프레임·새 슬롯 종류가 없다.
- 구현 `[결정]`: `slots.SlotStore.write_window` 가 서비스의 `decorate` 뒤에 부르는 교체 가능한 제공 함수 하나(`slots.set_extra`)를 둔다. 연결 계층이 만든 저장소가 그 함수를 등록하고, `status` 가 `ok`/`error` 인 레코드에만 필드를 더한다. service.py 는 건드리지 않는다. 진행 레코드(`part`)에는 넣지 않는다.
- 애드온은 마지막으로 받은 값을 `WowAskDB` 에 남겨 /reload 뒤에도 막대를 보인다. 값이 없는 첫 질의 전에는 "사용량 정보 없음" 회색이다.
- 필드 모양과 한도는 계약 11 46절. 개인정보·구독 계정 정보는 보내지 않는다: 제공자 이름, 모델 표시명, 단계 라벨, 퍼센트, 리셋 시각, 창 라벨만.

## 6. 애드온 UI(`dev/WowAsk`)
- 위치: 입력 줄 아래 상태 줄 위. 한 줄 막대 `제공자 / 모델 / 추론단계 / [막대] NN%`(막대는 binding 창의 사용한 양, `warn` 이면 퍼센트 옆에 작은 `!`, 한도 도달이면 막대 대신 "한도 도달, N시간 M분 뒤 리셋"). 글자 줄이 모자라면 추론단계, 모델 순으로 줄인다. 블리자드 기본 채팅은 가리지 않는다(와스크 창 안이다).
- 값: 제공자 짧은 이름(Claude, Codex, Gemini), 모델 = 해석한 모델 표시명(없으면 단계 라벨 "기본·라이트·미디엄·하이"), 추론단계 = 선택의 `efforts` 라벨(없으면 "—").
- 막대 색: 70% 이상 주의, 90% 이상 위험(기존 `C.hot` 등 색 체계). 오래됐으면 흐리게. 정보가 없거나 미지원이면 막대 없이 "사용량 정보 없음"(회색).
- 툴팁: 모든 창의 "NN% 사용 · MM% 남음"과 리셋까지 남은 시간(하루가 넘으면 날짜도, 막대에 보인 창에 "기준" 표시, 리셋된 창은 "—"와 "리셋됨(확인 전)", 소진 예상 창 이름 줄, 추가 사용량 사용 중 줄, `warn` 이면 "다른 창이 거의 찼습니다" 줄), 마지막 갱신 시각 이후 경과, 오래됨·리셋됨 표시. 영문 번역 키는 모든 한국어 문구에 같은 키로 `Locale/En_*.lua` 에 둔다.
- 이름 글(`제공자 / 모델 / 추론단계`)은 구독 선택 팝업(모델 단계는 읽기 전용)의 트리거이고 오른쪽에 `▼` 가 붙는다([36i](36i-addon-model-select.md)). 막대·퍼센트 쪽 툴팁은 위 그대로다. 선택 응답의 `usage` 가 이 줄을 바로 바꾼다(`A.NoteSel` → `A.NoteUsage`). 이름 글은 화살표 칸(14)만큼 좁혀 맞춘다.
- 이름 글 앞에 경로의 공급사 아이콘(14x14, Claude·OpenAI·Gemini)이 붙고 글 시작이 아이콘 폭 + 간격(18)만큼 밀린다. 아는 경로 id(`claude.cli`·`claude.oauth`·`codex.cli`·`openai.siwc`·`gemini.agy`)일 때만 보이고 모르는 경로·경로 없음·텍스처 읽기 실패면 숨겨 글이 원래 자리에서 시작한다. 줄의 그림 칸이라 마우스를 받지 않고 트리거가 아이콘부터 덮는다(설계 36i 5절, 원본 SVG·라이선스는 NOTICE.md "공급사 로고").
- 새 TOC 파일(`UI/Usage.lua`)은 /reload 만으로는 로드되지 않는다(클라이언트 재시작 필요). 파일이 없으면 창은 그대로 만들어지고 막대만 빠진다(`qpCall` 방식).

## 7. 대시보드(FE)
- API: `GET /api/usage`(8절 표). `/api/providers` 응답은 바꾸지 않는다. 새 `usage.js`(`@pure` 구간 있음, node 시험)가 표시 함수와 폴링(20초, 보이는 동안)을 맡고 세 곳에 끼운다.
  1. 제공자 카드(`providers.js`): 경로 행에 binding 창의 막대와 모든 창의 사용률·리셋까지 남은 시간(binding 창에 "기준" 표시, `warn` 이면 경고 표시), 마지막 갱신 시각.
  2. 상단 상태 줄: 지금 쓰는 경로의 한 줄 요약(`제공자 · NN%`), 색은 같은 임계.
  3. playground 모델 선택 줄: 고른 경로 옆 작은 막대.
- 한도 도달 표시(36e 2.3 의 한도 처리와 짝): 제공자 화면의 상태 줄은 경로 상태 `rate_limited` 의 `resets_at` 으로 "사용 한도에 도달함 · 12/15 14:17 리셋(6일 16시간 뒤)"(리셋을 모르면 "사용 한도에 도달함"), 질의 목록·상세는 기록의 `limit` 으로 "⊘ 한도 도달"(설명 "사용 한도에 도달해 답 대신 안내를 보냈습니다 · 12/15 14:17 리셋(6일 16시간 뒤)", 혼잡은 "⊘ 서버 혼잡") 표지를 일반 실패와 따로 붙인다. playground 는 그 경로의 사용량이 한도 도달이면 보내기 전에 "이 경로는 사용 한도에 도달했습니다. 12/15 14:17(6일 16시간 뒤) 리셋 예정입니다. 보내도 한도 안내만 받습니다." 한 줄을, 경로 상태가 `rate_limited` 면 "이 경로는 사용 한도에 도달했습니다. 보내도 한도 안내만 받습니다." 를 보인다(보내기는 막지 않는다). 시각은 브라우저 지역 시각, 남은 시간은 "6일 16시간" 꼴이다. 순수 함수 `limitBadge`, `limitStatusText`, `sendWarning`(`usage.js` 의 `@pure-start usage`, node 시험).
- 표시 문구는 한국어, 한도 도달은 "한도 도달, N시간 M분 뒤 리셋", 사용·남음은 "NN% 사용 · MM% 남음", 소진 예상은 "이 속도면 리셋 전 소진 예상", 추가 사용량은 "추가 사용량 사용 중", 리셋은 "N시간 M분 뒤"(하루가 넘으면 날짜 병기)/"리셋됨(확인 전)", 오래됨은 "N분 전 값", 미지원은 "이 경로는 사용량을 알 수 없습니다", 값 없음은 "아직 받은 값이 없습니다. 질문을 한 번 하면 채워집니다"(claude) 또는 "곧 받아옵니다"(명령형, 대시보드). 애드온 줄은 막대 없이 늘 "사용량 정보 없음"이고 이유는 툴팁에 있다: `not_ready` "연결이 확인되면 표시됩니다", `empty` "아직 받은 값이 없습니다. 질문을 한 번 하면 채워집니다"(claude·명령형 모두).

## 8. API 표
| 메서드 경로 | 설명 | 응답 |
|---|---|---|
| `GET /api/usage` | 전 경로의 사용량 보기(캐시만 읽고 오래된 명령형 값은 백그라운드 갱신을 시작) | `{"schema":1, "now", "active": <경로 id|null>, "routes": [usage 보기…]}`. 연결 계층이 없으면 404 |
- 읽기 전용이라 쓰기 경로 표와 W1~W7 에 들어가지 않는다. 응답에 계정·플랜·토큰 값이 없다.

## 9. 작업 묶음과 파일
| 묶음 | 내용 | 파일 |
|---|---|---|
| U1 서비스 | `usage.py`(스키마·창 정규화·binding·stale·저장소·허브), `usage_sources.py`(파서 3종·claude 줄 중계기·codex/agy 수집기), `usage_api.py`(`GET /api/usage`), `slots.set_extra`, `runtime` 연결(`spawn_kw`·`_note_result`·`__init__`), `dashboard_server` 한 줄, `EPOCH_EXCLUDED` 항목, `wheel_files.txt` | `tools/wowf_ask/wask/usage*.py` 외 |
| U2 애드온 | `UI/Usage.lua`, 슬롯 필드 읽기, 레이아웃 한 줄, 영문 키, 모의 환경 시험 | `dev/WowAsk/**` |
| U3 FE | `usage.js`, `index.html`, `providers.js`·`playground.js` 호출 줄, CSS(`dashboard-usage.css`), `dev_mock.py`, node·페이지 시험 | `tools/wowf_ask/dashboard/**`, `css/**` |
| U4 문서 | 이 문서, 계약 11 46절, `docs/index.md`, 개인정보 문서에 한 줄 | `docs/**` |

## 10. 개인정보 판단
- 저장·전송하는 값: 경로 id, 퍼센트, 리셋·관측 시각, 창 id·라벨, 상태. 제공자 이름·모델 표시명·단계 라벨은 화면 표시용이다.
- 받지만 버리는 값: codex 응답의 계정 id·플랜·크레딧·리셋 크레딧, agy 의 대화 id·응답 문장, claude 줄의 세션 id·uuid·초과 사용 관련 값. 파서는 허용 키를 이름으로 골라 읽는다(나머지를 훑어 저장하지 않는다).
- 로그에는 수집 성공·실패의 종류만 남기고 값은 남기지 않는다.
- `docs/privacy.md` 의 "저장하는 것" 목록에 `usage.json` 한 줄을 더한다.

## 11. 시험 계획
- 파서: claude 가짜 줄(최상위형, 창 맵형, 상태만, 1 초과, 모르는 `rateLimitType` 은 원문 보존, 모르는 형식), codex 가짜 응답(300·10080·1440·그 밖 분·±5%, 모델별 버킷, 한도 도달 표시, 필드 누락), agy 가짜 출력(주간 하나, 5시간+주간 여러 버킷, 사용량 모름 버킷, camelCase, 실패 상태, 모르는 모양). 모든 파서가 허용 밖 키를 결과에 싣지 않음.
- 통일: binding(리셋이 이른 창 우선·퍼센트 큰 창 아님·한도 도달 예외·리셋 모름은 뒤·동률·scope·리셋 지남), `warn`(90% 경계, 리셋 지난 창 제외), 창 개수 1~6, stale, `reset_passed`, 병합(이벤트 부분 갱신/명령 통째 교체), 저장소 허용 키 고정과 8일 만료, 손상 파일 무시.
- 수집: 줄 중계기가 원래 줄을 바꾸지 않음과 파서 오류에도 계속 흐름, 질의 경로가 수집기를 기다리지 않음(수집기가 막혀도 질의 반환), 쉼·간격·단일 스레드, `--fake`·`WASK_USAGE=0` 에서 실행 없음, 실제 CLI 를 띄우지 않음(주입).
- 전달: 끝난 레코드에만 `usage` 가 붙음, 진행 레코드·빈 레코드 제외, 한도(24KB) 안, Lua 로 읽히는 모양, 기존 레코드 키 불변.
- API: 형식, 연결 계층 없음 404, 응답에 금지 값 없음.
- 애드온: `dev/WowAsk/tests/run_tests.py` 모의 환경에서 슬롯 필드 읽기, 줄 표시, 색 임계, 없음·미지원·오래됨, 영문 키 완전성(기존 시험).
- FE: `@pure` 구간 node 시험(퍼센트·색·남은 시간·binding 표시), 페이지 시험(`test_dashboard`)과 `dev_mock` 응답.
- 변이 시험 12종 이상(복사본), 앵커 4종, 지정 묶음과 전체 1회.

## 11a. 채택한 개선과 하지 않는 것
| 항목 | 결정 |
|---|---|
| 한도 닿음 신호를 퍼센트보다 우선(claude `rejected`, codex `rateLimitReachedType`·`ordinaryUsageAllowed=false`) | 채택: binding 예외 |
| 리셋 상대 시간 + 하루 넘으면 날짜, 리셋 직후 이전 퍼센트 미표시 | 채택 |
| 막대는 사용한 양 기준, 툴팁에 남은 양 병기, 한도 도달 문구, 쓰지 않는 0% 묶음은 숨김 | 채택 |
| 출처별 단위 고정과 범위 밖 값 버림 | 채택 |
| 소진 예상 한 줄(툴팁만, 사용 10% 미만 판정 안 함) | 채택 |
| 추가 사용량 사용 중 불리언 하나 | 채택 |
| 플랜 감지, 알림 재무장, 크레딧·잔액 금액, 쿠키·토큰 경로 | 하지 않음 |
| claude `get_usage` 제어 요청(stream-json 입력, 실험 표시, `claude_cli.py` 입력 방식 변경 필요) | 후속 후보 |
| codex `account/rateLimits/updated` 부분 알림 병합 | 쓰지 않음(폴링만) |
| 페이스 예측·알림, 사용량 API 폴링(429 사례) | 후속 후보 / 하지 않음 |

## 12. 열린 항목 `[미검증]`
1. claude `rate_limit_event` 의 실제 줄(타입 정의와 내장 문서로 모양은 알지만 이 PC 의 실제 줄은 확인하지 않았다). 실제 질의 한 번이면 확정된다.
2. 사용자의 구독에서 모델별 주간 창이 오는지.
3. `codex app-server` 의 실험 API 가 버전이 바뀌어도 같은지(0.172.0 에서 확인).
4. agy 질의 중 `agy usage` 동시 실행 가능 여부, 로그아웃 상태 출력.
5. 인게임: 막대 배치·툴팁·영문 표시·/reload 뒤 복원(사용자 확인).
6. 추론단계(`efforts`)는 `feat/tiers2` 병합 뒤에 채워진다. 그 전에는 "—".
