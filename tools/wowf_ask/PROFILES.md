# 플레이어 상태 프로필 저장소와 상태 MCP 서버 (계약 17절)

`profiles.py`(저장소), `state_mcp.py`(stdio MCP 서버). 둘 다 표준 라이브러리만 쓴다.

## 파일
- 프로필: `data/ask/profiles/<pid>.json` (pid = `^[0-9a-f]{8}$`, 그 밖은 거부)
  ```
  {pid, created, updated,
   cats: {<cat>: {v, t(애드온 수집 시각), n, received(백엔드 수신 시각), changed(이 내용이 처음 나타난 시각), data: [필드 사전...],
                  t_utc, received_utc, changed_utc(위 시각의 UTC 문자열 `2026-12-03T06:40:12Z`),
                  old?: {v, t, n, received, changed, data, *_utc, meta?, trimmed?}(직전 세대),
                  meta?: {...}, disabled?: true, trimmed?: true}},
   notes: [{text, t, ts_utc}], wants: [cat...]}
  ```
  `quests_done.data`는 정수 목록(최대 6000)이다. 조회할 때 `100-250~300` 범위 문자열로 다시 압축한다.
- 요청 파일: `<pid>.wants.json` = `{"wants": [cat...], "t": epoch}`. `state_mcp --wants`가 쓰고, 서비스가 `take_wants_file`로 비운다.
- 모든 쓰기는 병합 쓰기다. 디스크에서 다시 읽고, 해당 키만 바꾼 뒤, 임시 파일에 쓰고 `os.replace`로 교체한다.
  파일이 있는데 읽을 수 없으면 `ProfileUnreadable`을 내고 덮어쓰지 않는다. 한 프로필은 최대 2MB이고, 넘으면 가장 큰 카테고리의 레코드를 뒤쪽부터 자른다(`trimmed`).
- 파일 잠금은 없다. 두 프로세스가 같은 순간에 쓰면 한쪽 갱신이 사라질 수 있지만, 파일이 깨지지는 않는다.

## 두 세대 기억(old와 current, 2026-12-03)
같은 카테고리를 갱신할 때 무조건 덮어쓰지 않는다. 내용(`data`, `meta`)이 바뀌었으면 지금 값을 `old`로 밀어 두고 새 값을 현재로 둔다. 내용이 같으면 `old`와 `changed`를 그대로 두고 수신 시각(`received`)만 갱신한다. 세 번째 갱신이 오면 가장 오래된 세대는 사라진다(두 세대만 기억). `off`로 꺼지면 `old`도 지운다.
- 시각은 모두 UTC다. epoch 초(`t`, `received`, `changed`)와 같은 시각의 ISO 문자열(`*_utc`)을 함께 둔다. 2001년 이전이나 2100년 이후 값은 UTC 문자열을 만들지 않는다.
- 조회: `category_from(..., which="current"|"old")`. 현재 조회에는 `old` 요약(건수와 UTC 시각)과 `changes`(`n_added`, `n_removed`, `n_changed`, `added`, `removed`, `changed[{old,new}]`, `unchanged`, 목록은 30개까지)가 붙는다. 같은 항목인지는 `CAT_KEYS`(예: quests는 `id`, equipment는 `slot`)로 가린다. 키가 없는 카테고리는 레코드 전체가 같아야 같은 항목이고, 한 줄 카테고리(money 등)는 값이 바뀌면 `changed` 한 건이다. quests_done은 정수 집합 비교다.
- 목차(`index_strings`): 이전 세대가 있고 내용이 달라졌으면 `quests 12건(3분 전, 직전 대비 +2 -1 ~0)`처럼 변화량이 붙는다.
- MCP: `player_state`에 `which`(current|old)가 생겼고 응답에 `now_utc`가 있다. `player_state_index`의 끝줄은 `현재 시각(UTC) …`다. 프로필이 2MB를 넘으면 `old`부터 비운다.
- `[미검증]` 이전 세대는 한 단계 전뿐이라 오래 전 변화나 시간대별 추이는 알 수 없다. 더 긴 이력이 필요하면 별도 이력 저장소가 필요하다.

## 레코드 형식 (애드온 `dev/WowfAsk/README.md` 표 기준)
`CATEGORIES[cat]["fields"]`에 정의돼 있다. 숫자 필드는 정수로 바꾸고, 바꿀 수 없거나 필수 필드가 비어 있으면 그 레코드를 버린다. 스키마보다 많은 필드는 무시한다.
특수 형식:
- `talents`: `t,<트리>,<미사용>` → `meta.tree`/`meta.unused`, `n,<nodeID>,<rank>` → 레코드
- `equipment`: 보석 칸(공백으로 구분)을 `gem1..gem4`로 나눈다. `ilvl,<N>,,` → `meta.ilvl`
- `quest_pois`: `questID,mapID,x,y,text[,src]`. x와 y는 0~100(정수나 소수 모두 받고 소수 1자리로 반올림)이고, 범위를 벗어나거나 숫자가 아니면 레코드를 버린다. text는 120자까지다.
  src는 `wp`(GetNextWaypoint), `wpm`(GetNextWaypointForMap), `poi`(GetQuestsOnMap) 중 하나다. 구형 5칸 레코드이거나 값이 열거형 밖이면 src 키를 생략하고 레코드는 남긴다.
  출처별 건수를 `index_strings`(`quest_pois 5건(방금, wp1 wpm1 poi1)`)와 `summary().cats.quest_pois.src`(`{"wp":1,...}`)에 넣는다. 출처가 하나도 없으면 생략한다.
  sv가 자주 오르므로 '저장된 적 없음'이나 '버전 뒤처짐'만으로는 요청하지 않는다. 에이전트 요청이 있거나 TTL(10분)이 지났을 때만 요청하고, 다시 요청하기까지 최소 60초를 둔다.
- `stats`: `name,value`. `group`: `key,value`. `buffs`: `id,kind(b|d)`

## 공개 인터페이스 (`profiles`)
- `ProfileStore(root, now=time.time)`
  - `apply_part(pid, cat, v, t, part, n, data) -> dict|None` (조각이 다 모이면 `{"cat","n","v"}`)
  - `mark_off(pid, cat) -> bool`: 저장된 레코드를 지우고 `disabled`로 표시한다.
  - `index_strings(pid) -> list[str]`, `summary(pid) -> dict|None`, `list_profiles() -> list`
  - `get_category(pid, cat, contains=None, limit=50) -> dict` (`{cat, n, t, received, v, status, matched, data, ...}`, limit 상한 200)
  - `stale_categories(pid, sv, limit=4) -> list[str]`, `mark_wanted(pid, cats)`, `add_wants(pid, cats)`, `pop_wants(pid)`
  - `notes(pid)`, `add_note(pid, text) -> bool`, `forget_note(pid, index) -> bool` (index는 0부터)
  - `forget(pid|None) -> int`, `path(pid) -> Path`
- 모듈 함수: `take_wants_file(path)`, `add_wants_file(path, cats)`, `read_wants_file(path)`, `index_from`, `category_from`, `parse_records`, `expand_ranges`, `compress_ranges`, `valid_pid`
- `status`: 꺼져 있으면 `off`, TTL이 지났으면 `stale`, 그 밖에는 `fresh`(조회할 때 저장된 적이 없으면 `missing`)

## want 결정 (`stale_categories`)
우선순위는 에이전트 요청(`wants`) > 저장된 적 없음(1단계 또는 `sv`에 있는 카테고리) > 저장 버전 < `sv` > TTL 경과 순이다.
`disabled`는 제외한다. 다만 `sv`에 다시 나오면 사용자가 다시 켠 것이므로 '저장된 적 없음'으로 본다.
조각 모음은 `(pid, cat)`마다 하나다. `v`, `n`, `t` 중 하나라도 다르면 새 전송으로 보고 이전 조각을 버린다. `v`가 더 낮은 조각은 버린다. `mark_wanted` 뒤 30초 안에는 같은 카테고리를 다시 싣지 않는다. 응답 없이 요청이 반복되면 간격을 30초에서 2배씩 늘려 최대 30분까지 둔다. 응답이 오면 간격이 초기화된다.

## MCP 서버
`python -m wask.state_mcp --profile <파일> [--wants <파일>]`(`tools/wowf_ask` 폴더에서 실행한다. 또는 `PYTHONPATH` 에 그 폴더를 둔다). 줄 단위 JSON-RPC 2.0, 프로토콜 `2025-03-26`.
도구는 `player_state_index`, `player_state(category, contains?, limit?)`(최대 50개, 응답 12KB 이하, 넘으면 레코드 단위로 자르고 `truncated`·`shown` 표시. quests_done 범위 문자열은 `~` 경계에서 자르고 `contains` 사용을 안내), `player_notes`(0부터 번호), `remember(note)`, `forget_note(index)`, `request_state(categories)`(최대 8개)다.
입력이 틀리면 `isError: true`로 답한다. 쓰기는 `notes`(와 `--wants`가 없을 때 `wants`)뿐이다.
