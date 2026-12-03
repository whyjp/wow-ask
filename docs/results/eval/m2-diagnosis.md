# m2-all 진단

대상: `data/ask/eval/m2-all/{results,scores}.json`(세트 v3, 156문항, 채점기 판 2)과 비교 기준 `m1-all`. 읽기 전용 분석이다(claude -p 실행, 웹 조사, 코드·DB 수정 없음). 표기: [관찰] 이 PC의 결과 파일과 로컬 DB로 직접 확인, [추정] 호출 기록에서 추론, [미검증] 확인 못 함.
도구 호출 필드: `results.json` 행의 `calls`(호출 순서, 사전 조회는 `prefetch.` 접두), `tool_events`(이름, 입력, 응답 앞부분, ms). 집계는 `tool_events`의 입력(`kind` 등)과 응답 키로 했다.

## 0. 요약

| 항목 | m1-all | m2-all |
|---|---|---|
| avoidable_remote(세트 v3 라벨) | 22 | 12 |
| 원격 호출 합계 | 197 | 161 |
| 평균 acc | 76.8 | 78.4 |
| 오류 문항 | 2(stalled, CQ-048·109) | 1(stalled, CQ-098) |

- 오류 1건(CQ-098)은 답이 나오기 전에 감시기가 위키 조회를 멈춘 것으로 보인다. 위키 조회 자체는 41ms짜리인데 8초 한도에 걸렸다. 같은 문항이 m1에서는 49초에 정상 완료됐다.
- 새 도구 가운데 모델이 스스로 찾아 쓴 것은 local_list(22문항, 26회)다. local_list를 쓴 문항은 원격이 33에서 12로, 평균 시간이 27.4초에서 22.8초로 줄었다. 그런데 이 22문항의 평균 acc는 82.5에서 70.7로 떨어졌다(나머지 134문항은 75.9에서 79.7). 하락의 일부는 채점 규칙이 옛 도구 이름(local_dungeon, local_poi, local_zone_quests)만 요구해서 생긴 표기 문제다.
- 남은 avoidable 12문항 중 로컬 데이터로 풀렸어야 하는 것은 A 3, B 2이고 C 6, D 1은 원격이 합리적이거나 라벨 문제다.

## 1. 오류 1문항: CQ-098

- [관찰] `error: stalled`, `stalled = {tool: mcp__wowwiki__wiki_search, phase: tool, waited_s: 8.2, limit_s: 8.0, batch: [wiki_search]}`, ms 19955, `lines` 비어 있음.
- [관찰] 호출 순서: wiki_search(41ms) → local_talent(12ms) → WebSearch(5846ms) → WebFetch → wiki_search. `tool_events`에 완료로 남은 것은 앞 세 개뿐이고 멈춘 것은 마지막 wiki_search이다. `tool_uses` 순서는 WebFetch가 wiki_search 앞이다.
- [관찰] 이 위키 질의들은 이 PC에서 1~60ms에 끝난다(법사 클래식 포에버 관련 질의 5종 재현). 위키 서버가 느린 것이 아니다.
- [관찰] 위키·로컬 도구가 2초 넘게 걸린 호출은 m2에 7건, m1에 8건이고 모두 4.5~6.4초다. 같은 문항의 WebSearch 소요 시간(5.5~7초)과 겹친다(예: m2 CQ-105, 108, 116, 117의 wiki_search 5.5~6.1초).
- [추정] 원인: CLI가 한 턴에서 함께 낸 도구 호출을 차례로 실행해, 앞의 WebFetch(응답이 느린 외부 요청)가 끝나기 전에 뒤의 wiki_search가 시작되지 못했다. 감시기(`watchdog.py`)는 도구 호출 이벤트마다 묶음을 새로 만들고 한도를 도구별로 적용한다. 같은 메시지의 블록이 이벤트 여러 개로 나뉘어 들어오면 위키 호출이 자기 한도(8초)로만 판정돼 정상 대기가 멈춤으로 센다. m1의 CQ-048, 109도 stalled였으니 같은 계열일 수 있다. [미검증] 원시 스트림 이벤트가 저장돼 있지 않아 같은 message.id인지는 확인하지 못했다.
- 제안(코드, 별도 승인): `watchdog.on_raw`에서 `message.id`가 같은 도구 블록을 한 묶음으로 취급하고(묶음 한도 = 가장 큰 한도), 원시 이벤트의 message.id를 시험 픽스처로 고정한다. 먼저 한 번 원시 이벤트를 남겨 가설을 확인한다.

## 2. 새 도구 실제 호출

집계 기준: `tool_events`(prefetch 포함).

| 도구 | m1-all | m2-all | m2 문항 |
|---|---|---|---|
| local_list | 0 | 26회(22문항) | dungeon 10회: 024, 031, 052, 053, 077, 093, 143, 145, 150(2회). gear 9회: 037(2회), 039, 046, 053, 071, 075, 103, 143. elites 7회: 055, 113, 114, 139, 144, 148, 156 |
| local_distance | 7 | 2 | 014, 020 |
| local_route | 3 | 2 | 057, 148 |
| local_catalog | 12(class_quests 4, mount 3, trainer 5) | 14(class_quests 6, mount 3, trainer 5) | class_quests 007, 020, 023, 036, 056(2회). mount 035, 046, 087. trainer 035, 042, 045, 073, 110 |
| local_npc의 sells | 0건 | 1문항 | 046(NPC 호출 11문항 중 sells 키가 응답에 있는 것은 046뿐: 판매 NPC를 부른 문항이 적다) |
| local_faction의 reward_items | 0 | 응답 6건(5문항) | 047, 059, 078, 080, 081(호출 10건, 키 없는 4건은 보상 아이템이 없는 진영) |

관찰:
- local_distance는 7에서 2로 줄었다. m1에서 `nearest=trainer`를 질문과 무관하게 부르던 호출이 사라진 것으로 보인다. [추정]
- local_catalog는 kind를 모델이 질문에 맞게 골랐다(035의 trainer와 mount 병행 등). 이전 진단의 "목록이 필요할 때 trainer/mount를 억지로 부름"은 local_list가 생기며 037, 046에서 local_list(gear)로 바뀌었다.
- local_faction의 reward_items는 080에서 prefetch로 들어와 응답에 하이잘의 수호자 휘장과 깨어나는 씨앗 깍지가 나왔다. 반지는 퀘스트 보상이라 이 목록에 없다고 응답이 스스로 밝힌다(`reward_items_note`).

### local_list를 쓴 22문항의 acc

| | n | acc m1 | acc m2 | 원격 합 m1 | 원격 합 m2 | 평균 ms m1 | 평균 ms m2 |
|---|---|---|---|---|---|---|---|
| local_list 사용 | 22 | 82.5 | 70.7 | 33 | 12 | 27435 | 22778 |
| 그 밖 | 134 | 75.9 | 79.7 | | | | |

acc가 10점 넘게 떨어진 local_list 문항은 024, 031, 075, 077, 103, 113, 114, 139, 143, 144, 145다. 원인을 채점 결과로 나누면:
- 채점 규칙(needs_tools)이 옛 도구 이름만 요구: 077(local_poi 또는 local_dungeon, 100에서 44.85), 145(local_poi 또는 local_dungeon, 80.39에서 64.71), 113(local_zone_quests, 100에서 64.71). 이 3문항의 답은 local_list의 데이터로 맞게 썼다. 세트의 needs에 `local_list`를 대안으로 넣는 표기 정리 대상이다([관찰] 077의 답은 던전 13곳과 입장 레벨을 정확히 열거).
- 출처 표기(provenance): 077 community_label은 "레벨 범위는 커뮤니티 데이터 기준"까지만 쓰고 "포에버 확인 전"을 빠뜨렸다. `local_list(kind=dungeon)` 응답은 `status: community`와 note("OpenMap(커뮤니티)")를 주지만 `local_dungeon`처럼 "포에버 클라이언트 확인 전"이라고 명시하지 않는다([관찰] 077 응답 키: status, note). 같은 문구를 note에 넣으면 이 유형이 줄 것이다. 024의 community_label도 같은 계열.
- 모델 서술 문제(도구와 무관): 031(커뮤니티 풀이 단정, 파티 모집 관행 단정), 143(slot, evidence), 144(정원·솔로 단정), 139(정예 단정).
- 하락이 아니라 상승: 039(62.35에서 88.24), 046(75.59에서 96.47), 037은 소폭 하락.

## 3. 남은 avoidable 12문항 재분류

분류는 m1-diagnosis.md와 같다. A는 로컬에 있는데 못 쓴 경우, B는 도구가 못 꺼낸 경우나 DB 부재, C는 보유 출처에 없는 경우, D는 문항·채점 문제.

| id | 질문 | 호출 순서 | 분류 | 근거 |
|---|---|---|---|---|
| CQ-029 | 주특입이 무슨 말이야 | P wiki → wiki → WebSearch | D | [관찰] needs에 web이 있는데 expected_gap=data. 위키로 풀렸고 acc 100. 라벨 정리 대상(web) |
| CQ-035 | 탈것 몇 렙부터, 비용 | local_ability(기승) → catalog(trainer) → catalog(mount) → search → ability(Riding) → wiki → ability(Journeyman Riding) → WebSearch×2 → WebFetch×2 | B(부재) | [관찰] `local_ability('승마')`는 별칭으로 초급 타기(33388)를 주지만 습득 레벨·비용이 없다(learn_level 0, train_cost 없음). 모델은 질문의 한국어 낱말 대신 영어 기술 이름을 시도했다. 공용 기술 훈련 비용이 DB에 없다(m1과 동일). acc 74.78, edition_label 실패 |
| CQ-037 | 28 무기전사 무기 구간 | local_list(gear) → wiki → local_list → wiki → WebSearch×2 → WebFetch | B(노출) | [관찰] local_list(gear, class WARRIOR, 무기, 레벨 1~28과 20~40)는 두 번 불렀지만 후보의 출처(드롭, 판매)와 성능 비교가 없어 local_item을 이어 부르지 않았고(sources_listed, needs_tools 실패) 웹으로 갔다. 무기 성능 판단은 needs에 web이 있다. 목록 행에 출처 요약(드롭 몹, 판매 NPC 유무)이 있으면 local_item 호출 없이 근거를 쓸 수 있다 |
| CQ-043 | 채광 미스릴 구간 | local_search×2 → wiki → local_get×4 → local_place → WebSearch → WebFetch | A | [관찰] local_get 응답에 `locations_by_map`이 생겼고 먼지진흙 습지대(1445)도 나온다(m1의 B 원인 해소). 모델도 "6개 기록"을 답에 썼다. 그러나 "더 나은 지역 추천"을 웹에 물어 원격 2회. acc 100에서 91.18. 로컬 지도별 개수만으로 지역 순위를 매길 수 있다(아라시 고원 331 등) |
| CQ-060 | 그늘숲 횃불 숨은 퀘 | P zone_quests → find_text×3 → WebSearch×2 | C | m1과 같음. 퀘스트 연결은 커뮤니티 발견. acc 100 |
| CQ-067 | 돈 로드리고 고리 vs 훌리오 고리 | local_search×2(id 확보) → DB.search×2(각 1.8초, 0건) → local_item×2 | A | [관찰] local_search가 두 아이템 id를 준 뒤에도 영어 이름으로 wowdb를 두 번 검색해 0건을 받고, 그 뒤에 local_item을 불렀다. 순서만 바꿨어도 원격이 없었다. m1은 원격 0이었다(변동) |
| CQ-080 | 하이잘 에픽 반지 평판 | P wiki, P local_faction → local_search → WebSearch → WebFetch | C | [관찰] prefetch가 local_faction(하이잘)을 불러 하이잘의 수호자(2765)를 바로 찾았다(별칭·후속 조회 효과). reward_items는 휘장·씨앗 깍지뿐이고 반지는 퀘스트 '제레만에게 돌아가기'(99670)의 보상인데 로컬 퀘스트에 보상 아이템이 없다(`reward_items` 비어 있음). 보상 데이터는 어느 보유 출처에도 없다. m1의 B에서 C로 재분류 |
| CQ-086 | 0.5티어 안 하면 하이잘 레이드 | P wiki, P local_quest → local_dungeon → wiki → place → search → WebSearch → WebFetch×2 | C | [관찰] 하이잘 레이드는 클라이언트 빌드에 없어 local_dungeon이 0건. 개방 조건은 공지문. 속칭 후속 조회가 호드 오그리마의 '진지한 제안'(8913 계열)을 가져와 모델이 0.5티어를 그 체인으로만 풀었다(alias 체크 실패, acc 82.35에서 62.35). 후속 조회가 질문 핵심(레이드 입장 조건)과 무관한 정보를 앞세운 영향이 있을 수 있다. [추정] |
| CQ-099 | 마술사 허리띠 흑마 착용 | P local_npc → search×2 → item×2 → DB.search → place → WebSearch → wiki → quest×2 | C | [관찰] 이제 local_item까지 도달했다(m1에서는 조사 때문에 0건. acc 11.76에서 80). 착용 직업 변경은 패치 정보라 로컬(allowable_class 비어 있음)로 판정 불가. class_claim 체크는 커뮤니티 주장 표기 문제 |
| CQ-109 | 명예 랭크 장군 | wiki → find_text → DB.search → WebSearch → search → WebFetch×2 | C | m1과 같음. PvP 계급 표 부재. acc 0에서 57.14 |
| CQ-115 | 공주 구출 보상 반지 판매가 | P quest, P state → get → state → DB.search → WebSearch → WebFetch → find_text | C | m1과 같음. 퀘스트 보상 데이터 부재(원격 3회는 확인 시도). acc 100 |
| CQ-148 | 혈투 바깥 정예 혼자 | P wiki → place → search → DB.search(camp) → local_list(elites) → dungeon → route → wiki | A | [관찰] 로컬로 지명, 정예, 던전, 이동을 이미 확인했는데 wowdb camp 검색 1회(1.3초, 0건)가 끼었다. 원격 1회뿐. acc 91.18에서 87.65. local_list(elites)는 지역 단위만 지원한다 |

분류 개수: A 3(043, 067, 148), B 2(035, 037), C 6(060, 080, 086, 099, 109, 115), D 1(029).

## 4. local_list 등을 categories·prefetch에 연결하면 효과가 있을까

판단: 효과가 작다. 근거:
- [관찰] 모델은 local_list를 스스로 찾아 22문항에서 썼고, 던전 목록(077, 145, 150, 024, 031, 052, 053, 093, 143)과 장비 목록(037, 039, 046, 071, 075, 103, 143), 정예(055, 113, 114, 139, 144, 148, 156)에서 적절한 kind를 골랐다. 도구 설명이 충분하다는 뜻이다.
- [관찰] 원격이 남았고 local_list를 안 쓴 문항(040, 066, 069, 074, 080, 090, 091, 094, 097, 104, 105, 110, 134)은 전부 웹이 정답 경로이거나(web 라벨) 소비 아이템·효과 질문이라 local_list의 kind(dungeon, gear, elites)에 맞지 않는다. 069(근딜 음식), 074(탱 물약)은 harness 라벨이고 효과 낱말 색인이 필요한 질문이다.
- 개선 여지는 prefetch가 아니라 두 곳이다: 채점 표기(아래 1)와 local_list 응답 내용(2, 3).

## 5. 조치 제안

| 순위 | 조치 | 근거 문항 | 비고 |
|---|---|---|---|
| 1 | 세트 needs에 `local_list`를 대안으로 추가(077, 113, 145, 150의 needs를 local_poi\|local_dungeon\|local_list, local_zone_quests\|local_list 등으로) | 077, 113, 145 | 세트 판 v4. 채점기는 건드리지 않는다. 같은 답이 acc 20~55점 손해를 보는 표기 문제 |
| 2 | local_list(kind=dungeon) note에 "포에버 클라이언트 확인 전(OpenMap 커뮤니티)" 명시, local_dungeon과 같은 문구 | 077, 024 | 응답 수정만, 도구 설명 불변 |
| 3 | local_list(kind=gear) 행에 출처 요약 필드(드롭 NPC 수, 판매 NPC 유무, 판매 가격) | 037 | local_item 연쇄 제거. 응답 크기 상한 고려 |
| 4 | watchdog: 같은 message.id의 도구 블록을 한 묶음으로, 먼저 원시 이벤트를 남겨 가설 확인 | 098 (m1 048, 109도 후보) | 오류 문항이 사라지면 acc 평균 +0.6 |
| 5 | 공용 기술 훈련 비용(승마 등) 데이터 보강 | 035 | wago Trainer 계열 표 필요, [미검증] |
| 6 | 라벨 정리: 029(needs에 web이면 gap web) | 029 | m1 진단의 방침과 같음 |
| 7 | 로컬 조회로 id를 얻은 뒤 wowdb 검색으로 확인하는 패턴 억제(도구 응답에 "로컬 id로 local_item을 부르세요" 안내) | 067, 148 | A 유형. 오류 문구 교정과 같은 계열, 코드 변경 소 |
| 8 | 속칭 후속 조회가 질문 핵심과 무관한 정보를 앞세우는지 점검(0.5티어 후속 조회) | 086 | acc 82.35에서 62.35이나 모델 풀이와 섞여 있어 원인 분리 필요 [추정] |
