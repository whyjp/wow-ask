# wowgame MCP 서버와 파일 IPC (계약 18.3)

`wask/game_mcp.py`는 `claude -p`가 stdio로 띄우는 MCP 서버다. 줄 단위 JSON-RPC 2.0을 쓰고 프로토콜 버전은 `2025-03-26`이며, `initialize`, `notifications/initialized`, `tools/list`, `tools/call`, `ping`을 처리한다. 네트워크는 쓰지 않는다. 읽는 것은 카탈로그와 `--rpc-dir`뿐이고 쓰는 것은 `--rpc-dir` 안의 요청 파일뿐이다. 입출력은 스크립트 안에서 UTF-8로 고정하므로 `-X utf8` 없이 띄워도 된다.

`tools/wowf_ask` 폴더에서 실행한다(또는 `PYTHONPATH` 에 그 폴더를 둔다).

```
python -m wask.game_mcp --rpc-dir data/ask/rpc/<qid> --catalog data/ask/api/catalog.json \
    --max-rounds 2 --max-calls 24 --timeout 15
```

- `--rpc-dir`: 질의 하나의 IPC 폴더. 없으면 만든다. 서비스(B)가 질의마다 새 폴더를 준다.
- `--catalog`: `api_catalog.py build` 결과. 없으면 `wow_api_search`는 `catalog_missing` 오류를 내고, `wow_call`은 카탈로그 없이 이름·인자 규칙만으로 사전 검사한다.
- `--timeout`: 한 라운드(묶음)의 대기 한도(초, 실수 가능).

## 도구

| 도구 | 게임 호출 | 한도 소모 | 결과(`content[0].text`의 JSON) |
|---|---|---|---|
| `wow_api_search(query, namespace?, limit?)` | 아니오 | 없음 | `{"count", "results":[{"sig","doc","ttl_class"}]}`. 허용되는 함수만, 최대 20개 |
| `wow_api_info(api)` | 아니오 | 없음 | `{"api","in_catalog","sig","allowed","reason","ttl_class","default_ttl","args","returns","flags","doc"}`. 구조체 반환·인자는 `fields`로 한 단계 펼친다. 카탈로그에 없으면 `in_catalog:false`와 허용 판정만 |
| `wow_call(api, args?, ttl?)` | 예 | 1라운드, 1호출 | 호출 결과 하나 + `round`, `rounds_left`, `calls_left` |
| `wow_batch(calls[])` | 예 | 1라운드, 허용된 항목 수만큼 호출 | `{"round","rounds_left","calls_left","results":[호출 결과...]}` (입력 순서) |

호출 결과 하나의 형식은 다음과 같다.
`{"id":"c3","api":"C_Map.GetMapInfo","ok":true,"ms":4,"cached":false,"data":<JSON>}`
실패하면 `{"id","api","ok":false,"err":"<코드>"}`이다. 잘린 경우 `"trunc":true`가 붙고 `data`는 원래 JSON 텍스트 앞부분 문자열이 된다.

오류 처리는 두 층이다.
- **도구 오류**(`isError: true`, `{"error": "..."}`): `rounds_exceeded`, `calls_exceeded`, `batch_too_large`(13개 이상), 인자 형식 오류, `catalog_missing`. 이때는 요청 파일을 하나도 만들지 않는다.
- **항목 오류**(`ok:false`): `denied:<reason>`(허용 규칙 사전 검사, 파일 없음, 한도 소모 없음), `badargs:*`, `timeout`, `bad_response`(응답 id 불일치), 그리고 애드온/서비스가 준 `err`(`denied`, `nofunc`, `combat`, `badargs`, `error`, `slots` 등).

## 한도 집계 (서버 자체)

- 허용된 항목이 하나라도 있는 `wow_call`/`wow_batch` 한 번이 **1라운드**다. 캐시 적중 여부와 관계없이 센다. 거부 항목만 있는 호출은 라운드를 쓰지 않는다.
- 호출 수는 요청 파일을 만든 항목 수다. 라운드나 호출 수가 한도를 넘을 것 같으면 **파일을 쓰기 전에** 도구 오류로 거절한다.
- 서버가 다시 시작되면 폴더의 기존 `c<n>.req.json`을 세어 호출 수, 최대 `round`, 다음 번호를 이어받는다.

## 파일 형식 (`<rpc-dir>/`)

| 파일 | 쓰는 쪽 | 내용 |
|---|---|---|
| `c<n>.req.json` | game_mcp | `{"id":"c<n>","api":"C_Map.GetMapInfo","args":[1415],"ttl":86400,"round":1,"batch_id":"b1"}` |
| `c<n>.res.json` | 서비스(B) | `{"id":"c<n>","ok":true,"ms":4,"data":<JSON>,"cached":false}` 또는 `{"id":"c<n>","ok":false,"ms":0,"err":"combat","cached":false}`. 선택 필드 `"trunc":true` |

- `id`는 `c` 뒤에 1~6자리 십진수(앞자리 0 없음)이며 서버가 질의 폴더 안에서 1부터 매긴다. `^c[1-9][0-9]{0,5}$`가 아니거나 경로가 `--rpc-dir` 바로 아래가 아니면 열지 않는다.
- `batch_id`는 `b<round>`다. 같은 `batch_id`의 요청은 한 슬롯(최대 12개)에 묶으라는 뜻이다(18.4의 150ms 대기는 보조 수단).
- `args`는 JSON 배열이고 원소는 `null`, 불리언, 숫자, 문자열(80자 이하), 숫자 배열(20개 이하)뿐이다. `ttl`은 0~86400 정수이며 0이면 캐시를 쓰지 않는다. 기본값은 카탈로그 `ttl_class` 기준이고 카탈로그에 없으면 0이다.
- **원자적 쓰기**: 양쪽 모두 `<이름>.tmp`에 쓴 뒤 `os.replace`로 바꾼다. 임시 파일 이름은 `*.req.json`/`*.res.json` 패턴에 걸리지 않는다. 서버는 읽다가 JSON 오류나 권한 오류가 나면 아직 쓰는 중으로 보고 다시 읽는다.
- 서버는 라운드 안의 모든 `res.json`을 50ms 간격으로 확인하고, `--timeout`초가 지나도 없는 항목은 `err:"timeout"`으로 답한다. 늦게 도착한 `res.json`은 무시한다(파일 정리는 서비스 몫).
- 응답 본문은 UTF-8 12KB 이하다. 항목별 예산은 `(12288 - 400) / 항목 수` 바이트이고, 넘는 `data`는 JSON 텍스트를 잘라 문자열로 바꾸고 `trunc:true`를 단다.
