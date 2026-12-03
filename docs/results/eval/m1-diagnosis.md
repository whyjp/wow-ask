# m1-all 피할 수 있던 원격 호출 진단

대상: `data/ask/eval/m1-all/{results,scores}.json` (156문항, 채점기 판 2). avoidable_remote 48문항 전부 + 원격 상위 10문항(CQ-143,127,046,069,073,079,086,099,035,037)을 합친 50문항(상위 10 중 069, 079만 avoidable 밖).
방법: results.json의 `tool_events`(prefetch 포함, 호출 순서·인자·응답 앞부분)를 읽고, 판단이 갈리는 문항은 `LocalServer`(`data/db/local.sqlite`, 읽기 전용)를 프로세스 안에서 직접 호출하거나 sqlite 읽기 전용으로 확인했다. 웹 조사·claude -p 실행·DB 수정은 없다.
표기: [관찰] 이 PC에서 도구·DB로 직접 확인, [추정] 호출 기록에서 추론, [미검증] 확인 못 함.

## 0. 먼저 알아둘 점

- [관찰] `avoidable_remote`는 "원격을 1회 이상 썼고 `expected_gap`이 none 또는 data"일 때 참이다(`bench/eval_speed.py:97`). 로컬에 답이 있는지는 보지 않는다. 즉 이 48개는 "로컬로 풀려야 한다고 라벨된 문항"이지 "로컬 데이터가 있는 문항"이 아니다. 48개 중 44개가 expected_gap=data(라벨 시점에 데이터가 없다고 적힌 문항)이고 none은 4개(CQ-043, 045, 063, 137)뿐이다.
- [관찰] 48개 중 13개는 `needs`에 `web`이 명시돼 있고(CQ-013, 028, 030, 035, 037, 040, 047, 048, 095, 096, 103, 108, 117), 9개는 `needs`가 비어 있다. 웹이 정답 경로인 문항이 "피할 수 있는 원격"으로 세어지고 있다.
- [관찰] 원격으로 센 호출에는 `wowdb.*`가 포함된다. 응답 URL이 azeroth.wiki(포에버 DB 웹)라 로컬에 이식된 forever-db·wago 데이터와 겹치는 경우가 있다([추정]: 정확한 서버 구현은 확인하지 않음).
- 분류 규칙(전 문항 동일 적용): 원격 호출이 **무엇을 얻으려 했는가**로 나눈다. 핵심 사실이 보유 DB에 있는데 모델이 못 가져갔으면 A, 도구 응답 모양·잘림·목록 부재 때문에 DB에 있는 사실을 못 꺼냈으면 B, 핵심 사실(규칙·패치·시세·커뮤니티 지식·보유 출처에 없는 데이터)이 보유 출처에 없으면 C, 그중 needs에 web이 명시돼 라벨 자체가 웹을 요구하면(그리고 핵심이 로컬 데이터가 아니면) D. 035·037처럼 needs에 web이 있어도 핵심 사실(승마 비용, 무기 목록)이 DB에 있으면 B로 둔다.
- [관찰] 채점 `checks`와 `needs_tools` 실패 사유를 문항마다 대조했다. 기대 도구를 안 부른 문항은 037(local_search kind=item), 042(local_item vendors), 046(local_faction), 099(local_item) 4개다.

## 1. 문항별 진단

도구 순서 약어: P=prefetch(사전 조회), W=wiki_search/wiki_read, DB=wowdb.*, WS=WebSearch, WF=WebFetch, L:=wowlocal 도구, S:=player_state. `ERR`=도구 오류.

| id | 질문 요약 | 호출 순서 | 분류 | 근거 | 제안 조치 |
|---|---|---|---|---|---|
| CQ-013 | 검은아귀 요새 보스 순서·공략 | P L:dungeon → W → WS → WF×2 | D | [관찰] 보스 순서는 `local_dungeon.encounters[].order`로 이미 나온다. 공략(전술)은 어느 보유 출처에도 없고 needs에 web이 명시됨 | 채점 표기: needs에 web이 있으면 avoidable에서 제외 |
| CQ-028 | 이중 특성 개방 시기·비용 | P W, L:talent → L:spell ERR → DB.search → WS | D | [관찰] `local_find_text` '이중 특성/전문화' 0건, 시스템 규칙은 보유 데이터에 없음. needs=web,wiki | 채점 표기(expected_gap을 wiki/web으로). 데이터 후보는 [미검증] |
| CQ-030 | 특성 초기화 주 1회 제한 | P L:talent → W → WS → WF | D | [관찰] `local_find_text '특성 초기화'`는 주문(1287171)만 주고 제한 규칙 없음. needs=web | 채점 표기 |
| CQ-035 | 탈것 몇 렙·얼마 | L:ability(승마) → S → L:catalog(mount) → W → DB.search → WS → WF×2 | B | [관찰] 탈것 아이템 84개(요구 레벨·가격·판매 NPC)는 로컬에 있다. 빠진 것은 승마 '기술' 습득(초급 타기 33388) 레벨·비용. `trainer_spells`는 8개 직업 주문(WhatsTraining)뿐이고 `local_ability('초급 타기')`는 설명만, train_cost 없음. `'승마'`는 전승마(1229305)로 오매칭 | 데이터 보강: 공용 기술(승마·전문기술 등급) 훈련 레벨·비용. 후보 wago Trainer/TrainerSpell DB2 [미검증]. 보조: 승마 별칭 |
| CQ-037 | 28렙 무기전사 무기 구간 | W → L:catalog(trainer) → L:place → W → L:ability → WS×2 → WF×2 → L:item×3 → L:quest | B | [관찰] `items`에 class_id, required_level, quality, weapon_dps(wowsims MIT)가 있다. required_level 24~30 무기를 dps 순으로 뽑는 쿼리가 DB에서는 된다. 그런 목록 도구가 없어 모델이 local_catalog를 trainer로 잘못 썼다 | 도구: 조건 목록(slot/class/level/dps) `local_catalog kind=gear`. 추천 판단 자체는 웹 몫 |
| CQ-040 | 마법부여로 무기 귀속되나 | L:enchant → L:search → W → L:spell → WS | D | [관찰] needs=web. 귀속 규칙은 DB2 주문 효과에 없다 | 채점 표기 |
| CQ-042 | 요리 75→150, 책 어디서 | L:catalog(trainer) → W → L:recipe → L:distance → L:ability ERR → W → S → L:search → L:npc → WS → WF×2 | A | [관찰] 기대 도구 `local_item(vendors)`를 안 불렀다(채점 needs_tools 실패, vendor 체크 실패). `recipes.taught_by_items`가 요리 141개 중 121개 채워져 있고 책 아이템 → 판매 NPC는 `local_item.vendors`로 간다. 부차 원인: `local_recipe(profession)` 목록 응답에 taught_by·숙련 구간 필터가 없어 단건 호출이 많이 든다 | 라우팅: 레시피 책 질문은 recipe → taught_by_items → item.vendors 순서를 도구 설명에 명시. 도구: local_recipe 목록에 `skill_min/max`, `taught_by` 추가 |
| CQ-043 | 채광 미스릴 어디서 | W → L:search(Mithril Deposit) → DB.search → L:get×4 → L:place×5 → L:distance×2 → WS | B | [관찰] 광맥 2040은 `locations` 표에 먼지진흙 습지대(ui_map 1445) 좌표 6개가 있는데, `local_get`이 좌표를 15개로 자르고(설명에 "최대 15개") 잘린 목록에 1445가 없어 모델이 "이 지역 광맥 없음"으로 결론 냈다. 같은 사실을 `local_distance`는 1445 노드(38.84, 67.61)로 풀어냈다. 그 뒤 모델이 WS로 좌표를 찾아 나선 것은 이 잘림 때문 [추정] | 도구: `local_get`/`local_search(kind=object)`에 `ui_map_id`/지역 필터 또는 지도별 개수 요약. 채점 라벨(none)은 이 수정 후 유효 |
| CQ-045 | 돌비늘 오일 배우는 곳 | P L:recipe, L:item → L:ability ERR → L:catalog(trainer) → L:npc → L:spell → W → WS → WF → L:search → L:npc | A | [관찰] 채점 체크는 `local_recipe`로 재료와 습득 방법을 답하면 통과(acc 97.65), expected_gap=none. 로컬만으로 충분한데 교관 이름을 더 특정하려고 원격으로 갔다. 부차: `local_recipe`는 acquire_method=0, taught_by_items 없음이라 "어느 교관이 가르치는지" 연결은 없다 | 라우팅: 도안 없는 레시피는 "교관 습득"으로 답하고 끝내도 된다는 규칙. 교관 → 레시피 연결은 데이터 보강 후보(wago Trainer/TrainerSpell, 로컬 raw에 없음 [미검증]) |
| CQ-046 | 알터랙 확고, 병참장교 무기·반지·탈것 | P W, L:quest, S → S → L:catalog(mount) → L:search×2 → W → L:item → L:npc → DB.search×2 → DB.get_entity → WS → WF | B | [관찰] `fdb_vendor_items`에 npc 12096 판매 행이 58개 있다. 그런데 `local_npc` 응답에는 판매 목록 키가 없다(키: 위치·퀘스트뿐). local_item은 item → 판매 NPC만 준다 | 도구: `local_npc`에 `sells`(아이템, 가격, 요구 평판 min_reputation). 이미 가진 forever-db 데이터 |
| CQ-047 | 퀘 레벨 지나면 평판 감소? 나무구렁 빨리 | P W → L:faction → W → L:search → W → L:find_text → L:ability ERR → W → WS → WF | D | [추정] 평판 감소 규칙과 파밍 요령은 웹 지식. needs에 web | 채점 표기 |
| CQ-048 | 재료 시세, 골드 벌기 | W → DB.search → WS | D | needs=web. 시세·실시간 정보 | 채점 표기(expected_gap web) |
| CQ-055 | 강물터 정예 퀘스트 개수·솔로 | P W → L:zone_quests → L:find_text → W → WS | C | [관찰] `quests` 열에 정예·그룹 표시가 없다. 보유 출처(QuestieDB 델타)에 없음 | expected_gap=data 유지(보강 후보 wago 퀘스트 분류 [미검증]) |
| CQ-060 | 그늘숲 횃불 숨은 퀘 반지 | P L:zone_quests → L:find_text×3 → WS×2 → W → WF×2 | C | [관찰] 'An Unfortunate End'(98372), Night Watchman's Torch(280612), 'Coming of Age'(92460), Ancient Hilt는 로컬에 있다. 이들을 잇는 비밀 연계(횃불 → 칼자루 → 반지)는 커뮤니티 발견이라 어느 DB에도 연결이 없다 | 표기: 원격 유지 합리. 위키(local_chain) 수록이 맞는 경로 |
| CQ-063 | 이번 레벨에 새로 배울 것 | L:ability×2 → DB.search | A | [관찰] `local_ability(level 31)`이 count 0을 정확히 돌려줬고 28~34 목록도 받았다. 마지막 DB.search는 빈 결과를 못 믿고 한 번 더 본 것 | 라우팅: 0건 응답에 "정상: 이 레벨에 신규 주문 없음" 문구 명시. 빈 결과 뒤 wowdb 금지 |
| CQ-066 | 냉법 60 적중 얼마 | P W → W×3 → WS → WF×2 | C | [추정] 적중 한도 수치는 공략 지식. 로컬엔 능력치·주문 계수만 있음 | expected_gap 재표기(web) |
| CQ-069 | 레이드 근딜 음식 | W → L:find_text(Well Fed) → DB.search → W → DB.search → WS → DB.get_entity → WF → L:search×3 → L:item×2 | B | [관찰] Well Fed 주문(24799 등 '힘 증가')은 로컬에 있다. 소비 아이템을 효과(힘/민첩 증가)별로 목록화하는 경로가 없고 '든든함' 같은 한국어 용어는 0건. `local_find_text`는 낱말 2자 미만 거부('힘'을 빼야 함) | 도구: find_text kind=item에 효과 낱말 색인 보강(`effect_ko`). 분류기: 음식·소비품 intent → item 효과 검색 |
| CQ-071 | 보기 탱 반지 BiS | P W → W → WS → WF×2 → L:item | C | [추정] BiS 순위는 공략 정보 | expected_gap 재표기(web) |
| CQ-073 | 연금 숙련 단계 골드 | L:ability ERR → L:catalog → L:ability ERR → L:npc → L:distance → W → L:spell ERR → L:recipe → DB.search → WS → WF×2 → DB.get_entity | B | [관찰] 숙련 주문(Alchemy 2259/3101/3464/11611)은 로컬 spells에 있고 `local_find_text '연금술 숙련'`으로 찾아진다. 습득 비용·요구 레벨은 없다(`trainer_spells`가 직업 주문만). 이름 'Alchemy'/'연금술'을 `local_ability`가 못 찾아 ERR 3회 → wowdb | 데이터 보강: CQ-035와 같은 공용 기술 훈련 비용. 에러 문구 교정 |
| CQ-075 | 사제 힐템 vs 법사템 | W×2 → DB.search → WS → WF | D | [추정] 개념 질문(needs 비어 있음). 로컬 도구를 한 번도 안 불렀다. 아이템 능력치(`stats`)로 예시는 들 수 있으나 정답이 한 곳에 없음 | 문항 정리: needs 보강하거나 expected_gap 수정 |
| CQ-076 | 알방 확고, 수비·처치관여 점수 | P W → W → S → L:faction → WS×2 → WF | C | [추정] AV 평판 획득 규칙은 웹 지식 | expected_gap 재표기(web) |
| CQ-077 | 55~60 던전 목록 | DB.list_entities → DB.search → L:dungeon×13 | B | [관찰] `local_dungeon`은 id/name 필수(목록·레벨 필터 없음, 호출 시 "id 또는 name을 주세요"). 모델이 목록을 wowdb에서 받고 13번 단건 확인. 데이터는 `dungeons`/`dungeon_entrances`에 level_min/max 있음 | 도구: `local_dungeon`에 `level_min/level_max`(이름 생략 시 목록) |
| CQ-080 | 하이잘 에픽 반지 무슨 평판 | P W → L:search×2 → W → L:find_text → WS → L:faction | B | [관찰] `local_faction('Hyjal')`이 '하이잘 스컹크'를 먼저 줘 '하이잘의 수호자'(2765)는 candidates 안에 묻힘. items.min_faction_id=2765 아이템은 휘장·씨앗 깍지뿐이라 반지 자체는 로컬에 없다 | 도구: 평판 진영 → 보상 아이템(min_faction_id 역색인) 응답. 별칭: 하이잘 → 하이잘의 수호자. 반지 데이터는 [미검증](C 가능) |
| CQ-086 | 0.5티어 안 하면 하이잘 레이드? | P W → L:dungeon ERR → W → DB.search → W → L:search → L:dungeon ERR → DB.search ERR → WS → WF×2 | C | [관찰] `local_dungeon`에 하이잘 정상 없음(하이잘 산 지명만 있음). 클라이언트 빌드(71139)에 없는 컨텐츠 + 입장 조건은 공지문 | expected_gap 유지/web. 오류 문구 교정(아래) |
| CQ-091 | 신규 던전 하루 입장 횟수 | W → L:dungeon ERR → W → DB.search → WS → L:poi → WF×2 | C | [추정] 입장 제한 규칙은 패치 공지. 로컬 해당 없음 | expected_gap 재표기(web) |
| CQ-095 | 11월 핫픽스 조드 상향 | P W → W → WS×2 → WF | D | needs=web. 패치 정보 | 채점 표기 |
| CQ-096 | 핫픽스 체력 1당 15 | W → WS → WF×2 | D | needs=web. 패치 정보(acc 38은 별개 문제) | 채점 표기 |
| CQ-099 | 마술사의 허리띠 흑마 착용 | P L:npc → L:search×3 → DB.search → WS → W → L:find_text → DB.search → L:place ERR → WS → WF | A | [관찰] 채점이 기대한 `local_item(마술사의 허리띠)`를 안 불렀다. 모델은 "마술사 허리띠"(조사 '의' 빠짐)로 검색해 0건. `local_search('마술사의 허리띠')`는 동명 3개(Wizard's Belt 4827, Sorcerer's Belt 22062·226934)를 준다(체크 same_name이 요구한 동명 후보). 포에버 신규 Magician's Cord(272393)는 name_ko가 없고 `sold_by`에 픽스 시직스가 있다. `allowable_class`는 이 아이템에서 비어 있어 착용 가능 직업 변경 여부는 로컬로 판정 불가(패치 정보 성분) | 도구: `local_search` 조사·띄어쓰기 허용 퍼지 매칭, 동명 후보 안내 문구. 데이터: name_ko 보강(forever-db ko) |
| CQ-103 | 만렙 골드 버는 법 | W → DB.search → WS → WF×2 → L:recipe×2 → L:place | D | needs=web | 채점 표기 |
| CQ-104 | 정예 파티 경험치 나눔 | W×2 → WS×2 → WF | C | [추정] 경험치 분배 규칙은 지식. needs 비어 있음 | expected_gap 재표기(wiki/web) |
| CQ-105 | 혼절로 무기 숙련 막혔나 | L:spell → W → L:ability → WS×2 | C | [관찰] 주문 설명에 무기 숙련 효과 없음. 패치 정보 | expected_gap 재표기(web) |
| CQ-106 | 와포 최강 딜러 | P W → W → WS → WF | C | [추정] 직업 메타는 웹 | expected_gap 재표기(web) |
| CQ-108 | 폴스타·퀘스티 충돌 | W → WS → WF×2 | D | needs=web | 채점 표기 |
| CQ-109 | 명예 랭크 몇 등 해야 장군 | W → L:item(General) → WS | C | [관찰] items.required_pvp_rank(5~18)는 있으나 계급 이름·필요 명예 점수 표는 없다. 모델이 L:item을 엉뚱하게 써 헛걸음. acc 0 | 데이터 후보 PvP 계급 표 [미검증]. 채점 확인 |
| CQ-110 | 마라 솔플 흑석반지 vs 연금 300 | P W, L:item → S → L:item → L:dungeon → L:recipe → W → DB.search → L:recipe×2 → W → WS | C | [관찰] vendor 판매가·재료는 로컬. 경매 시세는 어디에도 없음 | expected_gap 재표기(web) |
| CQ-115 | 공주 구출 보상 반지 판매가 | P L:quest, S → L:quest → W → WS → DB.search → WS → DB.get_entity | C | [관찰] 보상 정보가 보유 출처 어디에도 없다. 로컬 `quests.reward_items`는 4003이 `[]`, forever-db `qrw[4003]`도 `[0, 80500, None, None]`(돈·경험치만), wowdb 퀘스트 엔티티에도 보상 섹션이 없다. 최종 답은 "보상 확인 못 함"으로 acc 100(지어내지 않음) | expected_gap 유지(data). 원격 4회는 확인 시도 비용 |
| CQ-117 | 지도 책 위치 애드온 | W → WS → WF | D | needs=web | 채점 표기 |
| CQ-119 | 전문기술 225 유산 포인트 | P W, L:talent → L:faction → L:find_text → L:recipe ERR → WS → W → WF×2 | C | [관찰] 로컬엔 유산 경로 진영(2802)뿐. wowdb `legacy` 종류는 빈 결과. 시스템 규칙은 보유 출처에 없음 | expected_gap 재표기(web). 위키에 유산 페이지 수록 검토 |
| CQ-120 | 장인의 계약서 하루 개수 | P L:quest → W → WS → WF | C | [관찰] 퀘스트는 반복 가능만 표시. 일일 상한 없음 | expected_gap 재표기(web) |
| CQ-127 | 야영지 몇 분 유지 | L:search → DB.search → L:find_text → L:item ERR → W → DB.get_entity → L:spell ERR → DB.get_entity×2 → WS → WF×2 | C | [관찰] 질문은 유지 시간이다. 로컬에는 캠핑 텐트 시전 10초(`local_spell 1229432`)와 모닥불 앉기 1분(1229739)만 있고, 모닥불 15분 유지·설비 재사용 1시간의 근거는 없다. 체크 camp_claim도 "15분은 공식 출처 없으면 커뮤니티 주장으로 표기"를 요구한다(모델이 단정해 실패). 이름 불일치(야영지 천막 = 캠핑 텐트)는 있으나 이 질문의 답은 아니다 | expected_gap 재표기(web). 별칭(야영지↔캠핑)은 부차 개선 |
| CQ-133 | 유산 16점 그리폰 vs 재료경제학 | P W → DB.search → L:faction → W | C | [관찰] 위와 같음. 원격은 DB.search 1회뿐 | expected_gap 재표기. wowdb 확인 1회는 비용 작음 |
| CQ-134 | 이번 주 주간퀘 던전 | W → L:search → W → DB.search → WS×2 → WF → L:find_text → L:search → L:find_text → L:npc → L:quest×3 → L:route | D | 주간 퀘스트는 제외 대상. 로컬로 '급구' 연작 3종과 NPC·경로까지 나왔지만 이번 주 순환은 서버 상태 | 채점 표기: 주간 로테이션 제외 |
| CQ-137 | 스카이본 종족 쓸 만함 | P L:talent → L:race×2 → DB.search → L:spell×4 | A | [관찰] `local_race('스카이본')`이 종족 특성 id와 로어를 이미 줬고(race_mask, racial_abilities) 후속 L:spell로 풀었다. DB.search는 중복 확인 | 라우팅: 로컬 히트 뒤 wowdb 재확인 억제. P 분류기가 race 질문에 local_talent를 부른 점도 정정 |
| CQ-139 | 진타알로 혼자 가도 되나 | P L:place → W×2 → WS | B | [관찰] `npcs.rank`(정예)가 있어 동부 내륙지 전체 정예 44명(rank≥1) 목록은 만들 수 있다. 그러나 NPC `locations.area_id`가 모두 지역(47) 단위라 진타알로(354) 하위 지역으로 못 좁힌다(area 354 NPC 0건). `local_place` 자체도 상위 지역 기준이라고 명시 | 도구: 지역 정예 요약(지역 단위 한계 명시). 하위 지역 귀속은 좌표 경계 데이터가 필요 [미검증] |
| CQ-143 | 보기 탱 손목 템 던전 | P W → W → DB.search → WS → L:search → WF → L:item×2 → L:item → L:item → L:get×2 → L:item → DB.search×2 → WS → WF×2 → L:quest×2 | B | [관찰] items에서 inventory_type=9, class_id=4, subclass_id=4(판금), required_level≥55 쿼리 가능. 드롭 NPC는 `npc_drops`/fdb_drop_rates에 있는 건만(15건), PvP 보상은 드롭 없음. 후보 선별 목록 도구가 없어 이름을 웹에서 얻어 하나씩 조회 | 도구: 조건 목록(slot/armor/level/출처 종류). 목록과 드롭 출처 결합 |
| CQ-145 | 42 도적 던전 vs 필드퀘 | L:level_route → W → DB.list_entities → L:dungeon×4 | B | [관찰] CQ-077과 같은 원인: 던전 목록·레벨 필터 부재로 wowdb 목록 사용 | 도구: CQ-077과 동일 |
| CQ-149 | 검은날개 둥지 귀속 해제 시기 | P L:place → L:dungeon → W → WS → L:find_text → WS | C | [관찰] 던전·보스는 로컬. 개방 일정은 패치 일정 | expected_gap 재표기(web) |
| CQ-152 | 52렙 검은바위 산 어느 입구 | P L:place → L:dungeon → L:poi×2 → W → L:search → WS → WF | B | [관찰] `local_dungeon` 입구 항목은 "지도 좌표를 정하지 못했다(대륙 0 월드 좌표만 있음)". `dungeon_entrances`에 world_x -7178.1, world_y -928.6이 있으나 ui_map 투영이 안 돼 있다(placed=1, ui_map_id=null) | 데이터 보강: 대륙 0 월드 좌표 → ui_map 투영(ui_map_bounds 사용). 이미 가진 openmap 데이터 |
| CQ-156 | 그림 바톨 입장·정예 | P L:place → L:dungeon ERR → DB.search → L:poi | A | [관찰] 이 문항의 원격은 wowdb 1회(던전인지 확인)뿐이고, 로컬 `local_place`로 지명 확인이 끝난 뒤 L:dungeon ERR 문구("wowdb 로 찾아보세요")를 따라 실행됐다. 최종 답은 로컬로 지명·시설·레벨대를 설명하고 정예 수는 확정하지 않아 acc 100. 139와 같은 정예 질문이지만 139의 원격은 정예 목록 자체를 찾는 WS(데이터 부재)였고 156은 불필요한 확인이었다 | 에러 문구 교정, place 성공 시 dungeon ERR는 정상 처리 |
| CQ-079 | 기공 도면 재료 변경 | L:recipe ERR → W → L:recipe → L:recipe → W → WS×2 → WF×3 | C | [관찰] `local_recipe('기공')` ERR, '기계공학'/'Engineering'은 성공. 속칭 별칭 없음(별칭은 A성 결함). '재료가 바뀌었다'는 패치 diff라 값 이력이 없는 한 로컬 불가 | 별칭: 전문기술 약칭. expected_gap=both 유지 |

## 2. 분류별 개수

A와 B를 합쳐 "로컬에 사실이 있었는데 못 꺼낸" 문항은 18개(avoidable 48 중 17개)다. 이 중 모델이 도구를 못 쓴 경우(A)보다 도구 응답이 데이터를 못 내보낸 경우(B)가 2배다.

| 분류 | 개수 | 문항 |
|---|---|---|
| A 로컬 데이터 있는데 못 씀(모델·라우팅) | 6 | 042, 045, 063, 099, 137, 156 |
| B-노출 도구가 가진 데이터를 못 내보냄(잘림·목록 부재·역색인 부재) | 11 | 035(승마 비용은 부재, 탈것 목록은 노출), 037, 043, 046, 077, 080, 139, 143, 145, 152, 069 |
| B-부재 DB에 없어 보강 필요 | 1 | 073(공용 기술 숙련 훈련 비용). 035도 승마 훈련 비용 쪽은 부재 |
| C 보유 출처에 없음(원격 유지 합리) | 19 | 055, 060, 066, 071, 076, 079, 086, 091, 104, 105, 106, 109, 110, 115, 119, 120, 127, 133, 149 |
| D 문항·채점 문제 | 13 | 013, 028, 030, 040, 047, 048, 075, 095, 096, 103, 108, 117, 134 |

합 6+12+19+13 = 50(B는 노출 11 + 부재 1). avoidable 48만 보면 A 6, B 11, C 18, D 13. 035는 노출·부재 양쪽 성분이 있어 노출에 두고 비고에 적었다(숫자는 11+1=12가 B 전체).

## 3. 조치별 우선순위

| 순위 | 조치 | 해소 문항 | 난이도 | 비고 |
|---|---|---|---|---|
| 1 | 채점·표기 정리(D 13 + C 18 재표기) | 31(avoidable 48의 65%) | 낮음 | avoidable 정의에서 needs에 web이 있는 문항 제외, C 문항 expected_gap을 web/wiki로. 지표가 "고칠 수 있는 48"에서 약 17로 줄어 개선 대상이 선명해진다. 로컬 품질이 오르는 것은 아니다 |
| 2 | 도구 응답 확장 — 이미 가진 데이터 노출(B-노출) | 043, 046, 077, 145, 139, 152, 143, 037, 080, 069 (10) | 중간 | ① `local_get`/`local_search(object)` 좌표 지도별 필터·개수(043의 잘림) ② `local_npc`에 판매 목록(`fdb_vendor_items` 58행/NPC 12096, 가격·요구 평판) ③ `local_dungeon` 레벨 목록 ④ 지역 정예 요약(지역 단위) ⑤ 던전 입구 world_x/y → ui_map 투영 ⑥ 조건 아이템 목록(slot/armor/level/class) ⑦ 진영 → 보상 아이템 역색인 ⑧ 효과 낱말 색인 보강. 새 수집 없이 DB 쿼리와 직렬화만 |
| 3 | 라우팅·문구(A 6 + 재확인) | 042, 045, 063, 099, 137, 156 | 낮음 | `local_mcp.py:629,905,1871,2005`의 "wowdb 로 찾아보세요"가 L:ERR 직후 wowdb 호출을 유도(028, 073, 086, 091, 127, 156 6문항). 0건은 정상 결과로 표시, 레시피 책은 recipe → taught_by_items → item.vendors 순서를 설명에 명시, 도안 없는 레시피는 "교관 습득"으로 종결 허용, `local_search` 조사(의)·띄어쓰기 퍼지 매칭 |
| 4 | 별칭·이름 불일치 | 099, 080, 079, 035(승마), 127(부차) | 낮음~중간 | 하이잘↔하이잘의 수호자(`local_faction('Hyjal')`가 스컹크를 먼저 줌), 기공→기계공학, 승마→초급 타기, 야영지↔캠핑 |
| 5 | 데이터 보강 | 035, 073 (+045 부차) | 중간~높음 | 공용 기술(승마·전문기술 숙련) 훈련 레벨·비용, 교관 → 레시피. 아래 6항 참고 |

## 4. A 유형(도구가 안 쓰인 경우)의 공통 패턴

A 6개 중 도구를 아예 안 부른 문항은 없고, 기대 도구를 안 부른 것이 042(local_item vendors)와 099(local_item) 둘이다.

1. 기대 도구 미호출형 (042, 099): [관찰] 042는 local_npc(id 3087)를 불러 판매 목록 키가 없는 응답을 받았고, 099는 조사 하나('의') 차이로 0건이 나 local_item까지 가지 못했다. 설명보다 "이름 매칭이 엄격하다"와 "recipe → item.vendors 연쇄가 설명에 없다"가 원인.
2. 중복 확인형 (063, 137, 156): 로컬 응답이 충분한데 wowdb.search를 1회 덧붙임. 156은 L:dungeon ERR 문구가 직접 원인, 063은 0건 응답을 정상으로 못 읽음, 137은 local_race 성공 뒤 확인성 호출.
3. 과잉 상세형 (045): 라벨이 none이고 체크도 local_recipe로 충족되는데 교관 이름을 더 특정하려 원격으로 감.
4. `local_catalog`/`local_distance` 설명이 모델에 와닿지 않는다는 가설: [관찰] `local_catalog`의 kind는 mount, class_quests, trainer 3개뿐인데 037(무기 구간), 042(요리 책), 045(연금 레시피), 046(병참장교)에서 목록이 필요할 때 trainer/mount로 억지로 불렀다. 설명이 "목록 조회"로 시작해 아이템·레시피 목록도 될 것처럼 읽힌다. `local_distance(nearest=trainer)`는 042에서 질문과 무관하게 호출됐다. 이는 A보다 B(목록 도구 부재)의 증상이다.
5. 사전 조회(prefetch): [관찰] intent=chain이면 속칭(확고, 보기, 0.5티어)을 wiki_search만 하고 로컬 도구는 이어 부르지 않는다(046, 066, 071, 076, 080, 086, 143). 장소·던전 질문은 `local_place`만 부르고(139, 149, 152, 156) `local_dungeon`은 모델이 뒤따라 부른다. 속칭 해석 후 후속 조회(확고 → local_faction, 병참장교 → local_npc)가 이어지지 않는다.
6. 사전 조회 이후 non-prefetch 로컬 호출이 한 번도 없는 문항은 13개(013, 030, 048, 066, 075, 095, 096, 104, 106, 108, 117, 120, 139)다. 이 중 013, 030, 120, 139는 prefetch가 로컬을 불렀다. 대부분 D/C(웹이 정답 경로)이고 A가 아니다.

## 5. 한계

- [관찰] 판단이 갈리는 문항(035, 037, 042, 043, 045, 046, 060, 063, 073, 077, 080, 099, 115, 127, 137, 139, 143, 152, 156, 069)은 도구·DB를 직접 호출하거나 sqlite를 읽기 전용으로 열어 확인했고, 채점 `checks`와 대조했다.
- [추정] 나머지(013, 028, 030, 040, 047, 048, 055, 066, 071, 075, 076, 086, 091, 095, 096, 103~106, 108~110, 117, 119, 120, 133, 134, 149, 079)는 호출 기록과 최종 답 문장으로 분류했고 "보유 출처에 없음"은 도구 응답 0건·무관함에 근거한다.
- 모든 [관찰] 라벨은 이 PC의 `data/db/local.sqlite`, `data/db/raw/` 캐시, 로컬 도구 호출에 근거한다.

## 6. 보유 출처 점검(데이터 보강 후보)

`data/db/raw/`에 있는 캐시만 열어봤다(웹 조회 없음).

| 항목(문항) | 점검 결과 |
|---|---|
| 승마·전문기술 훈련 비용(035, 073) | [관찰] `data/db/raw/wago/1.60.1.71139`에 Trainer/TrainerSpell/PvpRank/QuestInfo CSV가 없다(받지 않은 표). WhatsTraining(`fusionpit`)은 직업 주문만이고 forever.json `train`/`trn` 키도 HUNTER·SHAMAN 몇 주문뿐. wago.tools에 해당 표가 있는지는 [미검증](받으면 후보) |
| 교관 → 레시피(045) | 위와 같다. forever.json에도 없음. [미검증] |
| 퀘스트 보상(115) | [관찰] forever.json `qrw`(4248개)는 돈·경험치 위주, 4003은 `[0, 80500, None, None]`이라 보상 아이템 없음. 보상 데이터 부재 확정, 보강 불가 |
| 퀘스트 정예·그룹 표시(055) | [관찰] 로컬 `quests` 열과 forever.json `qinfo`(경험치 `xb`뿐)에 없음. wago QuestInfo는 미수집 [미검증] |
| 명예 계급 표(109) | [관찰] wago 캐시에 없음. [미검증] |
| 유산 시스템(119, 133) | [관찰] forever.json `legacy`는 탐험 진행(completion, feeds) 데이터이고 유산 특전·포인트 규칙이 아니다. wowdb `legacy` 종류도 빈 결과 |
| 수확 노드 좌표(043) | [관찰] 보유(`locations` 표)이고 문제는 도구 잘림 |
| 판매 NPC 목록(046) | [관찰] 보유(`fdb_vendor_items`, forever.json `vend`/`vp`)이고 문제는 `local_npc` 응답 |
