# 29. 거리와 이동 경로 도구 설계 메모 (`local_distance`, `local_route`)

작성 2026-12-04. 상태: **구현됨**(2026-12-04, `feat/route-tools`). 결정: 속도는 클래식 상수(`routing_geo.SPEEDS` 한 곳), 플레이어 위치 입력(`me`)은 프로필에 지도·좌표 범주가 없어 이번에 뺐다, 순간이동은 기본 제외(`modes`로 켬). 프로필이 있으면 아는 비행 지점(`taxi`)과 아는 주문(`spells`)으로 거른다. 근거 백로그: `docs/13` "거리와 이동 경로 도구·로직". 라우팅(어떤 질문에 이 도구를 먼저 쓰는가)은 `docs/28`(diag-iter03) 담당이다.
표기: `[관찰]` 이 PC 로컬 DB와 캐시에서 확인, `[추정]`, `[미검증]`(포에버 서버에서 확인 필요).

## 1. 데이터로 할 수 있는 것과 없는 것

| 필요 | 데이터 | 상태 |
|---|---|---|
| 지도 좌표 → 야드 | 클라이언트 `UiMapAssignment`(wago, 이미 받음): 지도마다 월드 좌표 경계 `Region_0..4`. 예: 엘윈 숲 1429 = 3,470.8 × 2,314.6 야드, 스톰윈드 1453 = 1,737.5 × 1,158.3, 듀로타 1411 = 5,287.5 × 3,525.0 `[관찰]` | **가능**. 지도 % 1칸 = 폭/100 야드. 61개 할당 중 존 지도(Type 3) 51개, 대륙 4. 던전 안 지도에는 월드 경계가 없다 → 던전 안 거리는 unknown |
| NPC·오브젝트 위치 | `locations` 154,334행(53개 지도, 0..100 좌표). 포에버 전용 행은 forever-db `spm` 지점(120) | **가능**(대표 좌표 여러 개 중 가장 가까운 것을 고름) |
| 같은 대륙 안 지도 간 거리 | 위 경계로 두 점을 월드 야드로 바꿔 직선 거리 | **가능, 직선만**. 지형·산·물은 모른다(실제 걷는 길보다 짧게 나온다) |
| 점이 어느 지역인가 | forever-db `agrid`(클라이언트 지형 33야드 칸 → 지역 ID) | **가능**(빌드의 이동망 단계가 이미 씀) |
| 비행 | `taxi_nodes` 81(월드 좌표, 진영별 탈것, 지역), `taxi_paths` 296(그중 비행 시간 288, forever-db) `[관찰]` | **가능**. 비행 지점 발견 여부는 플레이어 상태라 모름(가정 표시) |
| 배·비행선 | `travel_links` 25(노선 구간 탑승 시간, 노선 주기 = 최대 대기) | **가능**. 대기 시간은 주기의 절반을 기댓값으로 둔다(가정) |
| 포털·통로 | `travel_links` 포털 2(+ 다르나서스 등). forever-db `Portals` 7 중 지역이 정해진 것 | **부분**. 심층 지하철(맵 369)은 지역이 없어 빠짐 |
| 순간이동(직업·귀환석) | forever-db `Teleports` 9(주문 id, 도착 좌표, 시전 시간, 시약) | **부분**: 직업·귀속 장소(귀환석)는 플레이어 상태다. 쓸 수 있는지 모르면 후보로만 낸다 |
| 던전 입구 | `dungeon_entrances` 34(존 지도 좌표) | **가능** |
| 지역 경계 통과 지점 | forever-db `zcross`(플레이어가 실제로 지나간 경계 지점, 녹화), `spf.Walks` 3 | **참고만**: 수가 적어 경로 계산에는 쓰지 않는다 |
| 걷기·탈것 속도 | 데이터 없음. 상수: 걷기(뛰기) 7.0 야드/초, 탈것 60% 11.2, 100% 14.0 `[추정: 클래식 규칙]`. 포에버 값과 탈것 레벨은 `[미검증]` | **상수**로 분리하고 결과에 `assumed_speed` 근거를 붙인다 |
| 대륙 횡단 | 배·비행선 노선과 포털만 | 근거 있는 구간만 잇고, 없으면 `unknown` |

정리하면 거리는 직선 거리만 낸다. 시간은 상수 속도 × 직선 거리에 비행·배 시간을 더한 근사다. 길 찾기(지형), 비행 지점 발견 여부, 실제 배 대기, 탈것 보유는 모른다. 그래서 출력에 `assumptions`로 적는다.

## 2. 새로 둘 표 (빌드 이동망 단계에서 함께 만듦)

- `ui_map_bounds(ui_map_id PK, continent_id, x0, x1, y0, y1, type)`: `UiMapAssignment`의 존·도시·대륙 지도 경계(월드 야드). 변환식은 `openmap.candidates_ui`의 역이다. 월드 X = x1 − (y% / 100) × (x1 − x0), 월드 Y = y1 − (x% / 100) × (y1 − y0). 61행, 크기는 무시할 만하다.
- `taxi_nodes`, `taxi_paths`, `travel_links`는 지금 그대로 쓴다(`docs/14` 23절).
- 순간이동: `travel_teleports(spell_id, to_continent, to_x, to_y, to_area, cast_ms, reagent_item, kind)`. forever-db `Teleports` 9행이다. 직업 제한은 `spells`/`abilities`로 붙인다.

## 3. 도구 입출력

공통 지점 입력(`point`)은 아래 중 하나다.
- `{"npc": id}`, `{"object": id}`, `{"quest": id}`(시작 NPC/오브젝트), `{"place": "이름"}`(지역 중심 또는 마을 POI), `{"ui_map_id": 1429, "x": 42.1, "y": 65.0}`
- 서버에 플레이어 위치가 있으면 `{"me": true}`(프로필의 지도·좌표, 읽기 전용)

여러 좌표가 있는 NPC는 상대 지점에 가장 가까운 좌표를 고른다. 진영·종족 필터는 다른 local_* 도구와 같다.

### 3.1 `local_distance(from, to)`
```json
{"from": {...해석된 지점: 이름, ui_map_id, x, y, 지역}, "to": {...},
 "same_map": true, "same_continent": true,
 "yards": 412.6, "basis": "straight_line(UiMapAssignment)",
 "estimate": {"walk_minutes": 1.0, "mount60_minutes": 0.6, "mount100_minutes": 0.5},
 "assumptions": ["직선 거리(지형 무시)", "속도 상수 걷기 7.0·탈것 11.2/14.0 야드/초(클래식 규칙, 포에버 미검증)"],
 "unknown": null}
```
- 다른 대륙이거나 던전 안 지도면 `yards: null, unknown: "other_continent" | "no_world_bounds"`.

`local_distance(from, kind, limit)`처럼 쓰는 **가장 가까운 X**: `kind`는 vendor, trainer(+profession), flight_master, innkeeper, spirit_healer, mailbox(forever-db `Mailboxes` 59) 중 하나다. 같은 대륙 안에서 직선 거리순으로 `limit`(기본 5)개를 준다. 같은 지도 안을 먼저 보고, 없으면 같은 대륙 전체를 본다.

### 3.2 `local_route(from, to, modes?, mount?)`
- `modes`: `walk`, `flight`, `boat`, `portal`, `teleport`의 부분집합. 기본은 `teleport`를 뺀 전부다.
- `mount`: `none | 60 | 100`. 기본은 `none`이고, 플레이어 레벨이 있으면 레벨로 정한다 `[미검증 규칙]`.
- 그래프:
  - 노드: 출발, 도착, 진영이 쓸 수 있는 비행 지점, 정박지, 포털 양 끝.
  - 간선(같은 대륙의 점끼리): 걷기/탈것 = 직선 야드 ÷ 속도. 후보를 줄이려고 각 점에서 가까운 비행 지점 3개와 정박지 3개만 잇는다.
  - 간선(비행): `taxi_paths`. 시간은 `seconds`, 없으면 그 구간은 `seconds: null`로 두고 합계를 `partial: true`로 표시한다.
  - 간선(배·비행선): `travel_links`. 탑승 시간 + 노선 주기의 절반(기대 대기).
  - 간선(포털): `travel_links` 포털.
- 계산: 다익스트라(합계 시간 최소).
- 출력:
```json
{"legs": [{"mode": "walk", "from": "…", "to": "감시의 언덕 비행 조련사", "yards": 320, "seconds": 46, "basis": "straight_line"},
          {"mode": "flight", "from": "감시의 언덕", "to": "사우스쇼어", "legs": 3, "seconds": 404, "basis": "forever-db SPF"},
          {"mode": "boat", "route": "route 11167", "from": "힐스브래드 구릉지", "to": "어둠의 해안", "ride_seconds": 84, "wait_expected_seconds": 243, "basis": "forever-db SPF"}],
 "total_seconds": 1200, "total_minutes": 20.0, "partial": false,
 "assumptions": [...], "unknown": null}
```
- 구현은 `alternatives`를 내지 않는다(다익스트라 최적 경로 하나만 `legs`로 준다). 같은 이동 수단을 "대안"으로 한 번 더 내면 비행 경로가 둘로 보여 혼란이므로 의도적으로 뺐다(2026-12-04 `fix/route-dup`).
- 지역 이름만 준 도착(`{place}`, `to.basis=map_center`): 지도 중심은 길 없는 한복판이라, 그 지역 지도(`taxi_nodes.ui_map_id`)에서 진영이 쓸 수 있고 `taxi_paths` 간선이 하나라도 있는 비행 지점 전체를 도착 후보로 두고, 출발지 기준 총 시간이 가장 짧은 지점으로 도착하는 경로를 낸다(`to.basis=zone_flight_node`, 비행 구간은 하나로 합쳐 `hops`). 프로필이 있으면 후보 중 아는 지점만 쓰고(하나라도 알면 그 지점들 중 최적), 하나도 모를 때만 중심 도착을 그대로 두고 `zone_flight: {name, known: false}`(중심에 가장 가까운 후보 이름) 한 줄만 붙인다. 후보가 없는 지역(도시 포함)은 응답이 이전과 바이트까지 같다. 응답은 지역 안 목적지가 아니라 비행 지점까지의 경로이므로 지역 안 목적지까지 더 걸을 수 있다(하네스 문장).
- `[관찰]` 간선이 없는 지점(`taxi_nodes.ui_map_id`가 있는 7곳: 노스샤이어 대성당, 무법항(가시덤불 골짜기, id 9 중복), 동부 역병지대 id 15, 텔드랏실 id 57, 타이드기어 해안, 화약심지 항구 2곳)은 도착 후보에서 뺀다. 한 지역에 지점이 여럿인 지도가 22개(동부 역병지대 7, 가시덤불 골짜기 4 등)라 중심에 가장 가까운 하나만 고르면 느린 지점이 뽑혔다.
- `[관찰·한계]` 도시 비행 지점은 `ui_map_id`가 주변 지역에 배정돼 있다(예: 아이언포지 노드 6은 던 모로 지도 1426). 그래서 `{place:"던 모로"}` 도착은 아이언포지 비행 지점이 후보가 되어, 도시와 지역의 구분이 없다. 해결하지 않았다.
- 비행 구간 시간은 방향마다 다르다(`taxi_paths` 행의 from→to). 반대 방향 행이 없는 쌍만 같은 시간으로 채운다(전에는 반대 행이 먼저 나오면 그 시간이 새어 스톰윈드→아이언포지가 259초 대신 210초로 나왔다).
- 지점 이름에는 내부 지도 번호를 쓰지 않는다(`{ui_map_id}` 입력의 이름은 지도 이름). `local_distance(nearest)` 결과에는 `map_name`(지역 이름)이 붙고, 결과 NPC는 `{g:ID}` 토큰으로 풀린다(`autolink.harvest_local`).
- 대륙을 넘는데 근거 간선이 없으면 `legs: [], unknown: "no_cross_continent_link"`이다. 지어내지 않는다.

### 3.3 도구 설명
설명은 짧게 둔다(220자 미만, `local_catalog`와 같은 기준). 기본 프롬프트(`LOCAL_PROMPT`)는 늘리지 않는다. 선택 도구 허용 목록에만 넣는다.

## 4. 구현 위치

- `tools/wowf_db/travel.py`: `ui_map_bounds`, `travel_teleports` 표를 같은 단계에서 만든다(입력: `UiMapAssignment`, `UiMap`, forever-db `Teleports`).
- `tools/wowf_ask/wask/routing_geo.py`(새 파일, 순수 함수):
  - `to_world(bounds, ui, x, y)`, `to_map(bounds, ui, wx, wy)`
  - `distance(a, b)`
  - `resolve_point(con, spec)`
  - `route(con, a, b, modes, mount, faction)`
- `local_mcp.py`: 두 도구의 인자 검사와 출력만 둔다(`local_level_route`처럼 얇게).
- `local_level_route`의 `travel.flight.minutes`도 같은 모듈을 쓰도록 나중에 합칠 수 있다(지금 동작은 바꾸지 않는다).

## 5. 시험 (결정적, LLM 없음)

1. 지도 좌표 ↔ 월드 왕복 오차 0.01% 미만(합성 경계).
2. 알려진 지점 쌍:
   - 엘윈 숲 안 두 NPC 직선 거리: 지도 % 차이 × 3,470.8/100으로 계산한 값과 0.5야드 안
   - 같은 대륙 다른 지도(엘윈 ↔ 서부 몰락지대): 월드 좌표로 계산한 값과 같아야 함
3. 비행 경로: 합성 그래프에서 구간 수와 시간 합. 실제 DB(있으면): 감시의 언덕 → 레이크샤이어 1구간.
4. 대륙 횡단:
   - 노선이 없는 합성 DB에서 `unknown`
   - 노선을 넣으면 boat 구간이 생기고 대기 = 주기/2
5. 진영: 반대 진영 전용 비행 지점·노선을 쓰지 않는다.
6. 던전 안 지도(경계 없음) → `no_world_bounds`.
7. 출력 크기 상한(`MAX_TEXT_BYTES`) 안.

## 6. 열린 질문 (결정 필요)

1. 탈것 속도와 탈것 레벨: 클래식 값(40레벨 60%, 60레벨 100%, 걷기 7.0)을 상수로 둘까? 포에버 값은 웹 확인이 필요하다(team-lead 경유 Aside 질문 후보).
2. 플레이어 위치 입력(`me`): 프로필에 지도·좌표가 있는지 확인이 필요하다(`profiles.py` 범주). 없으면 이번에는 빼고 지명·NPC 입력만 받는다.
3. 순간이동(마법사 순간이동, 귀환석)을 기본 수단에 넣을지. 기본은 넣지 않고 `modes`로 켜는 쪽을 제안한다.

## 7. 구현 결과 `[관찰]` (2026-12-04 작업 폴더 빌드)

- 표: `ui_map_bounds` 55행(대륙·존·도시), `travel_teleports` 7행(귀환·귀속 장소 순간이동 2개는 뺌), `travel_links`에 정박지·포털 월드 좌표 열.
- 예(얼라이언스):
  - 서부 몰락지대 중심 → 어둠의 해안 중심: 감시의 언덕에서 스톰윈드까지 비행, 스톰윈드 배, 걷기로 10.2분. 탈것 60%면 7.9분.
  - 서부 몰락지대 → 듀로타: 무법항까지 비행, 무법항 ↔ 톱니항 배, 12.3분.
  - 걷기만으로 서부 몰락지대 → 어둠의 해안: `no_cross_continent_link`.
- 예(호드 마법사, `modes`에 teleport): 순간이동: 오그리마 + 걷기, 3.7분.
- 가까운 여관주인(엘윈 숲 NPC 240 기준): 57.7야드 1명, 스톰윈드 846.9야드, 서부 몰락지대 1,613.9야드.
- 시험: `tools/wowf_ask/test_routing_geo.py` 8개, `tools/wowf_db/test_travel.py`의 경계 시험.
