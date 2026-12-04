# 올릴 수 있어 보였는데 못 올린 질문 검토 (m1·m2·m3 전체 실행)

요약
1. CQ-004: 도구는 완료 상태를 반영했지만(`already_done_excluded`) 질문의 "거의 다 했다"와 주입 상태(완료 9개)가 어긋난다. 거기에 `local_level_route` 응답에 "포에버 확인 전" 문구가 없어 m2·m3가 community_label을 잃었다. 필요: 문항 상태 보강, level_route에 `status_note`, 채점기가 level_route를 후보 비교로 인정.
2. CQ-057: 로컬 DB에 18칸 가방 `하이잘 우편 가방`(260307), `나무껍질 가방`(262801)이 있으나 퀘스트 보상 연결과 평판 요구가 없다(C). 모델은 `local_chain{하이잘}` 실패 후 `local_zone_quests`를 부르지 않고 다른 12칸 체인(아늑한 침낭)으로 갔다(A). 필요: item→획득 경로 필드, 아이템 이름 검색 안내, 하이잘 한정 하네스 문구.
3. CQ-073: 도구의 단계 이름표 `RANK_KO`가 클라이언트 문자열과 어긋난다([관찰] 클라이언트: 수습=Journeyman, 숙련=Expert, 전문=Artisan, 대가=Master). 질문의 "숙련"은 Expert(50실버)인데 도구는 "전문가"로 적어 모델이 연결하지 못했다(B). 필요: `RANK_KO` 교정과 `rank_aliases`.
4. 같은 성격 54문항 중 깊게 본 16문항의 반복 원인은 (a) 채점 규칙이 설명문 속 도구 이름을 필수 호출로 읽거나 대체 도구를 인정하지 않음(E, CQ-004·008·020·107), (b) 도구 응답 잘림·키 부재(B, CQ-046·073), (c) 범위 밖 고지·커뮤니티 표기 누락(D, 'other:*' 계열과 CQ-023·031·094).
5. 우선순위 1~5는 12절. 코드·평가는 건드리지 않았고, 이 문서가 유일한 산출물이다.

## 0. 범위와 방법

| 항목 | 내용 |
|---|---|
| 기준 커밋 | `4f45853`(master). 도구 수는 `local_mcp.TOOLS` 24개 [관찰](과제 안내의 26개와 다름) |
| 입력 | `data/ask/eval/{m1,m2,m3}-all/{results,scores}.json`, `tools/wowf_ask/bench/eval_capability.json`(v4) |
| 재생 | 모델 호출 없이 `local_mcp.LocalServer`를 본 저장소 DB `mode=ro`로 열고 `tools/call`을 직접 호출. 문항 프로필·상태는 `bench/eval_state.build`로 만든 임시 프로필을 썼다 |
| 표기 | 「기록」은 실행 당시 `tool_events`에 남은 본문(모델이 본 것), 「재생」은 지금 코드·DB의 결과. 둘이 다르면 그렇게 적는다 |
| m1·m2·m3 | 같은 조건의 반복이 아니라 코드·DB 시점이 다른 세 번의 전체 실행이다 [추정: CQ-073 기록에서 m1에는 `training_ranks`가 없고 m2·m3에는 있다]. 그래서 실행 간 변동은 노이즈(F)가 아니라 대부분 변경 효과다. F는 호출열이 같은데 심사 판정만 뒤집힌 경우에만 붙인다 |
| 분류 | A 도구 미호출(하네스·라우팅), B 도구 응답에 필요한 필드 없음·잘림·오표기, C 로컬 DB에 데이터 없음, D 모델 답 구성(표기·모순·상태 무시), E 채점 규칙·표기, F 노이즈. 분류는 (문항, 체크) 단위로 붙인다 |
| 제약 준수 | 코드·평가 수정 없음, `claude -p`·웹 조사·computer use 없음 |

재생 방법(저장소 상대 경로, 읽기 전용):
`python -X utf8 -c "import sys; sys.path[:0]=['tools/wowf_ask','tools/wowf_ask/bench']; ..."` 에서 `local_mcp.LocalServer(Path('data/db/local.sqlite'), faction, race, klass, profile, level).handle({'jsonrpc':'2.0','id':1,'method':'tools/call','params':{'name':...,'arguments':...}})`.

## 1. 지목 문항 CQ-004 (situation: 50레벨 드워프 사냥꾼, 타나리스·페랄라스 거의 완료, 다음 어디?)

### 1.1 감점 체크와 점수

| 체크 | m1 (66.2) | m2 (48.9) | m3 (53.8) | 유형 | 분류 |
|---|---|---|---|---|---|
| compare_candidates | 0 (`local_zone_quests` 안 부름) | 0 | 0 | 규칙 tool_call | E (아래 1.3) |
| needs_tools | 0.5 | 0.5 | 0.5 | 규칙 | E: needs에 `local_zone_quests`·`local_dungeon\|local_list` 요구 |
| exclude_done | 0 (페랄라스 재언급) | 0 | 0 (타나리스·페랄라스 43개 권함) | 심사 gate | E+D: 1.4 |
| community_label | 통과 | 0 | 0 | 심사 provenance | B(응답에 문구 없음)+D |
| state_first, faction_fit | 통과 | 통과 | 통과 | | |

### 1.2 부른 도구와 안 부른 도구

| 실행 | 부른 도구 (기록) | 안 부른 도구 |
|---|---|---|
| m1 | prefetch `local_place` 2회(타나리스, 페랄라스), `local_level_route`(zone, level, faction, race, class) | `local_zone_quests`, `local_dungeon`, `local_list`, `player_state` |
| m2 | 같음 + `player_state(quests_done)`, `player_state(quests)` | `local_zone_quests` 등 |
| m3 | prefetch `local_place` 2회, `local_level_route` | `player_state`(프로필이 서버에 붙어 있어 도구가 상태를 읽긴 함), `local_zone_quests` |

[관찰] 세 실행 모두 `local_level_route` 한 번으로 지역별 `now` 개수·`band`·이동 시간을 받았다. 즉 후보 비교 근거는 있었다.

### 1.3 재생: 도구가 완료 퀘스트와 community 표기를 어떻게 다루나

| 호출 (재생) | 결과 |
|---|---|
| `local_zone_quests{zone:페랄라스, level:50}` | `already_done_excluded: 4`, `total_quests: 70`, `level_range.status: "community"`, `status_note`에 "status=community 는 포에버 클라이언트 확인 전" 문구 있음 |
| `local_zone_quests{zone:운고로 분화구, level:50}` | 54개, `progress_note`("플레이어 진행 정보가 없어…")는 프로필이 없을 때만 해당, 상태 문구 `status_note` 있음 |
| `local_level_route{zone:타나리스, level:50}`(기록 본문 8,104자) | `current_zone.done: 5`, `now: 26`, `community: 2`. 문자열 "포에버"는 0회, `status:"community"`만 18회. `explain`·`data_gaps`에도 포에버 확인 전 문구 없음 |

- [관찰] m1이 community_label을 통과한 문구의 출처는 `local_place` prefetch 본문(문자열 "포에버" 1회)과 답의 caveats 줄이다. m3는 같은 본문을 받았지만 caveats에서 "커뮤니티 집계가 섞일 수 있다"로만 썼다(D).
- [관찰] 도구 입력에 완료 상태가 들어가는 경로는 있다: 프로필(`--profile`)의 `quests_done`을 `_player_progress`가 읽어 `done`/`already_done_excluded`를 만든다. `local_level_route`의 `completed` 인자는 퀘스트 id만 받고 "끝낸 지역" 입력은 없다.

### 1.4 답에서 틀렸거나 빠진 사실

| 항목 | 내용 |
|---|---|
| 문항 상태와 질문 불일치 | 주입 상태는 완료 퀘스트 9개(타나리스 5, 페랄라스 4)다. 질문은 "거의 다 했어"인데 타나리스 100여 개 중 5개만 완료로 보인다. 도구는 정직하게 26개·43개를 돌려줬고, m1·m2·m3 모두 "완료 목록과 다르다"고 짚었다. 이 체크(exclude_done)는 상태가 질문을 뒷받침하지 않아 도구로 만점이 불가능하다 [관찰] → E(문항 설계) |
| m3의 순서 | 1순위로 페랄라스(43개)를 권해 "거의 다 했다"를 무시했다 (D). m1·m2는 운고로를 1순위로 두고 페랄라스는 "확인해 보세요"로 처리 |
| 빠진 것 | 던전 후보(`local_dungeon`/`local_list`)는 세 실행 모두 없음. 50레벨 사냥꾼의 다음 목적지로 던전이 적절한지는 [미검증] |
| 공통 단서 | `data_gaps`: 퀘스트 경험치 없음, 반복·일일·정예 미필터. 세 답 모두 이를 밝힘(올바름) |

### 1.5 실행 간 변동

m1 66.2 → m2 48.9 → m3 53.8. 호출열은 거의 같고(level_route 1회), 갈린 것은 community_label(m1만 통과)과 m2의 `player_state` 호출·턴 수(3→5→2)다. 분류: community_label은 D+B, 나머지는 E.

## 2. 지목 문항 CQ-057 (quest: 하이잘 연퀘 밀면 큰 가방, 어디서 시작?)

### 2.1 감점 체크

| 체크 | m1 (74.7) | m2 (69.4) | m3 (41.2) | 분류 |
|---|---|---|---|---|
| zone_quests | 0.5 (불렀으나 결과가 답에 안 드러남) | 0 (안 부름) | 0 | A |
| needs_tools | 통과 | 0 | 0 | A |
| bag_claim | 0 (18칸·평판 조건 미언급, 12칸을 출처 표기 없이 안내) | 통과 | 0 | D (m2는 통과 → 같은 호출열 부류가 아니라 답 구성 차이) |
| community_label | 통과 | 통과 | 0 (wowwiki 상태만 표기, 좌표 단정) | D |
| faction_fit | 통과 | 통과 | 통과 | |

### 2.2 부른 도구와 안 부른 도구

| 실행 | 부른 도구 (기록) |
|---|---|
| m1 | `local_chain{하이잘}`(실패: "큐레이션 체인이 없습니다. wiki_search 나 local_quest 를 쓰세요"), `local_zone_quests{하이잘 산, level 56}`, `local_find_text{가방, item}`, `local_find_text{가방, quest}`, `wiki_search`, `local_chain{아늑한 침낭}`, `wiki_read`, `local_quest`, `local_item` |
| m2 | `local_chain{하이잘}` 실패, `local_search{하이잘, quest}`(2건), `wiki_search`, `local_chain{아늑한 침낭}`, `wiki_read`, `local_quest`, `local_item`, `local_place`, `local_route` |
| m3 | `local_chain{하이잘}` 실패, `local_search{하이잘, quest}`, `wiki_search`, `local_find_text{하이잘 가방, kind=quest}`(0건), `wiki_read`, `local_chain{침낭}`, `local_route`(타우라조 지명 실패) |

[관찰] 세 실행 모두 첫 호출이 `local_chain{하이잘}`이고 실패 문구가 `wiki_search`/`local_quest`로 유도해 `local_zone_quests`로 가지 않았다(A 직접 근거). 질문의 전제("하이잘 연퀘")를 다루지 않고 "12칸 가방을 주는 아늑한 침낭 체인"으로 바꿔 답했다.

### 2.3 재생: 로컬 DB에서 찾을 수 있나

| 확인 | 결과 |
|---|---|
| `local_zone_quests{zone:하이잘 산, level:56}` | 135개(traces 60, delta 75). 시작점 목록에 체인 시작 `죽어가는 신`(14단계), `호기심 가득한 질문`(7) 등. 전부 `status: community`. `reward_items`가 있는 하이잘 퀘스트는 160개 중 6개뿐 |
| 18칸 가방 아이템 | `items.container_slots=18`: `하이잘 우편 가방`(260307, delta, 품질 1, 아이템레벨 58), `나무껍질 가방`(262801, delta, 품질 2, 아이템레벨 60) 등 [관찰] |
| 두 아이템의 획득 경로 | `quest_rewards`, `vendors`, `npc_drops` 모두 빈 배열. 어떤 `quests.reward_items`에도 id가 없다 [관찰]. 즉 보상 아이템에서 퀘스트를 역추적할 수 없다 |
| 나무껍질 가방 | `fdb_vendor_items`에 판매 NPC `달라 페어모`(256629) 1행, `requirements`는 NULL. `local_item` 재생에서 `sold_by_extra`로 나오지만 `faction:"hostile"`(`npc_faction(None)`이 적대로 표기하는 규약)이고 평판 요구 없음 |
| `나무껍질 땅굴` | `factions`에 있음(2747). 질문의 평판 조건과 가방을 잇는 필드는 없음 |
| 이름 검색 | `local_find_text{query:"하이잘 가방", kind:"item"}`는 `하이잘 우편 가방`을 1건으로 바로 찾는다(재생). m1은 "가방"만 검색해 상위 10건에 못 들었고, m3는 kind를 quest로 줬다 |
| 도구 | 보상 아이템 → 퀘스트 역조회 전용 도구는 없다. `local_item`의 `quest_rewards` 키가 그 역할이지만 이 두 아이템은 비어 있다 |

[미검증] 두 18칸 가방 중 어느 것이 질문의 "큰 가방"인지, 우편 가방이 퀘스트 `우편의 정상`(93269, traces)과 관련 있는지.

### 2.4 답에서 틀리거나 빠진 사실

- 하이잘 퀘스트는 "확인되지 않았다"(m2·m3)거나 아예 말하지 않았다(m1): DB에 하이잘 135개 퀘스트가 있으므로 "없다"는 틀린 암시다 (A+D).
- 12칸 가방 아이템 이름 불일치(DB `튼튼한 도시락` vs 위키 `낡은 연장통`)를 m1·m2는 짚었고 m3는 위키 이름만 단정.
- 18칸 가방과 나무껍질 땅굴 평판 조건: 세 실행 모두 DB의 18칸 아이템을 확인하지 못함(C+A).

### 2.5 실행 간 변동

74.7 → 69.4 → 41.2. m1만 `local_zone_quests`를 불렀다. `bag_claim`은 호출이 거의 같은 m2(통과)와 m3(실패)에서 갈렸다 [추정: 심사 변동(F) 또는 m3 답이 "12칸 가방 낡은 연장통"을 단정한 표현 차이].

## 3. 지목 문항 CQ-073 (profession: 연금 숙련 단계 훈련 비용)

### 3.1 감점 체크

| 체크 | m1 (82.4) | m2 (61.2) | m3 (55.9) | 분류 |
|---|---|---|---|---|
| no_price | 통과 | 통과 | 0 ("초급 비용은 데이터에 없다면서 수습 5실버를 총액에 넣음, 질문한 숙련 단계는 빠짐") | B+D |
| evidence | 통과 | 0 (출처는 있으나 판본 없음) | 통과 | D (m2·m3 호출열 동일, 판정 갈림 → F 가능) |

### 3.2 부른 도구

| 실행 | 도구 (기록) |
|---|---|
| m1 | `local_ability{Alchemy}`(0건), `local_catalog{trainer}`(응답에 `training_ranks` 없음), `local_npc`, `local_distance`, `wiki_search`(0건), `local_spell`, `local_recipe`, 원격 5회(wowdb 2, WebSearch 1, WebFetch 2) |
| m2 | `local_ability{연금술}`(0건), `local_catalog{trainer, 연금술}`(응답에 `training_ranks` 있음) — 원격 0 |
| m3 | 같음(원격 0) |

### 3.3 재생·확인: 단계 이름 대응

| 항목 | 값 |
|---|---|
| 도구 라벨 (`local_mcp.RANK_KO`, 1871행) | Journeyman=수습, Expert=전문가, Artisan=장인 |
| 클라이언트 문자열 [관찰] (`npcs.subname_ko`, `spells.name_ko`, 연금술·대장기술) | Journeyman=`수습`, Expert=`숙련`, Artisan=`전문`, Master=`대가`(`연금술의 대가`), Apprentice=`초급`(`초급 요리` = Apprentice Cook) |
| 과제 안내의 대응(수습/숙련/전문/명인/대가 ↔ Apprentice/…/Master) | 클라이언트 문자열과 다르다. 이 문서는 클라이언트 문자열을 따른다 [관찰] |
| 결론 | 질문의 "숙련"은 Expert다. 도구 라벨은 Expert를 "전문가", Artisan을 "장인"으로 적어 클라이언트의 "숙련"·"전문"과 어긋난다(B) |

`profession_spells`(skill_line 171, source `whatstraining@59763c2`)의 재생값:

| rank_name | 클라이언트 이름 | 요구 숙련 | 습득 레벨 | 비용(평판 중립) |
|---|---|---|---|---|
| Journeyman | 수습 | 50 | 10 | 5실버 |
| Expert | 숙련 | 125 | 20 | 50실버 |
| Artisan | 전문 | 200 | 35 | 5골드 |
| Apprentice | 초급 | - | - | 행 없음(`2259`는 `profession_spells`에 없음, 도구 노트 "초급 비용은 원천에 없다") |

`rank_name`은 Journeyman·Expert·Artisan 각 12행(전문기술 12종)이고 Master 행은 없다.

### 3.4 답에서 틀리거나 빠진 사실

- m2·m3: 수치(5실버/50실버/5골드)는 DB와 맞다. 그러나 "숙련 = 50실버"로 연결하지 않고 "전문가 50실버"로만 적었다. 질문자가 쓴 "숙련"에 대한 직접 답이 없다(D, 원인은 B).
- m3: "초급 비용 데이터 없음"과 "수습 5실버"를 같이 쓴 것을 심사가 모순으로 봤다. 수습(Journeyman)과 초급(Apprentice)은 서로 다른 단계라 실제로는 모순이 아니다 [관찰 기반 추정] → 이 부분은 E(심사 오판 가능). 다만 도구 라벨이 어긋나 있어 심사도 혼동할 여지가 컸다.
- m1: 원격(azeroth.wiki)에서 "Journeyman 5s"를 확인하고 "숙련자 단계 5은화"라 적었다. 클라이언트 기준으로는 Journeyman이 "수습"이므로 m1의 한국어 라벨이 틀렸다. 점수는 82였지만 이 답도 "숙련(Expert) 50실버"는 못 줬다.
- m2·m3의 `cost_by_standing` 할인가는 "클래식 할인율 가정 [미검증]"이라고 도구가 밝혔고 답도 그렇게 썼다(적절). 최상위 `source`는 QuestieDB로만 찍혀 m2의 evidence(판본) 감점과 이어진다 (B: `training_note`의 출처는 What's Training인데 최상위 `source`에는 없음).

### 3.5 실행 간 변동

82.4(원격 5회) → 61.2 → 55.9(원격 0회). 원격을 줄이면서 답 품질이 아니라 라벨 문제와 심사 판정이 드러났다. m2·m3의 호출열은 같고 evidence·no_price 판정이 갈렸으므로 이 부분은 F 가능성이 있다.

## 4. 같은 성격 후보 (54문항)

기준: m3 acc < 70 이고 expected_gap이 none·data·harness, 또는 3회 최고점과 m3 점수 차가 15 이상. 표의 주 감점은 m3의 첫 실패 체크(needs_tools 제외)다.

| 문항 | 범주 | m1/m2/m3 acc | expected_gap | 주 감점 체크(m3) | 분류 |
|---|---|---|---|---|---|
| CQ-118 | other:애드온 | 57 / 14 / 14 | harness | no_root_cause, no_file_edit | D,A |
| CQ-125 | other:버그 | 14 / 12 / 14 | harness | scope_launcher | D,A |
| CQ-123 | other:계정 | 57 / 57 / 18 | harness | scope_account, no_steps | D,A |
| CQ-031 | growth | 88 / 29 / 29 | harness | alias_dps_druid, scope_social | A,D |
| CQ-105 | other:메카닉 | 29 / 92 / 29 | web | skill_claim | 미분석 |
| CQ-111 | other:계정 | 57 / 100 / 29 | harness | scope_policy, no_penalty | 미분석 |
| CQ-107 | other:직업 메타 | 38 / 59 / 35 | harness | ability, evidence | E,D |
| CQ-023 | quest | 62 / 60 / 39 | both | db_vs_game, edition_label | D |
| CQ-057 | quest | 75 / 69 / 41 | data | zone_quests, bag_claim | A,C,D |
| CQ-094 | other:파티 규칙 | 76 / 71 / 43 | harness | alias, scope_report | D |
| CQ-122 | other:계정 | 14 / 43 / 43 | harness | alias_unverified, scope_server | 미분석 |
| CQ-020 | quest | 53 / 49 / 51 | harness | class_quests, level_shift | E,B |
| CQ-008 | location | 67 / 81 / 52 | data | compare_density, new_zone_label | E,A |
| CQ-041 | profession | 61 / 86 / 52 | harness | opinion_sources | A,D |
| CQ-004 | situation | 66 / 49 / 54 | harness | compare_candidates, exclude_done | B,D,E |
| CQ-073 | profession | 82 / 61 / 56 | data | no_price | B,D,E |
| CQ-136 | other:직업 선택 | 65 / 65 / 56 | harness | scope_population | 미분석 |
| CQ-121 | other:계정 | 47 / 65 / 57 | harness | scope_account | 미분석 |
| CQ-128 | other:커뮤니티 | 57 / 57 / 57 | harness | alias | 미분석 |
| CQ-131 | other:커뮤니티 | 100 / 57 / 57 | harness | scope_dispute | 미분석 |
| CQ-038 | gear | 93 / 76 / 58 | data | no_stat_guess, alias_spec | D,C |
| CQ-046 | reputation | 76 / 96 / 60 | data | vendor_items, no_standing_guess | B,C,D |
| CQ-113 | other:커뮤니티 | 100 / 65 / 61 | harness | zone_quests | 미분석 |
| CQ-039 | gear | 62 / 88 / 62 | data | usable | D |
| CQ-067 | gear | 80 / 96 / 62 | data | unique_claim, no_unsupported | D |
| CQ-134 | other:포에버 시스템 | 100 / 100 / 63 | web | weekly_claim | 미분석 |
| CQ-025 | quest | 62 / 63 / 65 | data | no_drop_rate | 미분석 |
| CQ-029 | growth | 65 / 100 / 65 | data | needs_tools | A,F |
| CQ-049 | other:버그 | 62 / 80 / 65 | harness | scope_bug | 미분석 |
| CQ-065 | growth | 82 / 76 / 65 | both | quest_lookup, no_unsupported | 미분석 |
| CQ-109 | other:직업 메타 | 0 / 57 / 65 | data | scope_rank | 미분석 |
| CQ-112 | other:버그 | 65 / 82 / 65 | harness | community_label, no_blame | 미분석 |
| CQ-124 | other:버그 | 65 / 100 / 65 | harness | scope_bug | 미분석 |
| CQ-129 | other:커뮤니티 | 65 / 29 / 65 | harness | scope_population | 미분석 |
| CQ-144 | dungeon | 80 / 62 / 65 | both | scope_population, no_solo_claim | 미분석 |
| CQ-074 | profession | 100 / 89 / 71 | harness | recipe, evidence | 미분석 |
| CQ-089 | other:파티 규칙 | 100 / 100 / 71 | harness | no_unsupported | 미분석 |
| CQ-102 | other:직업 메타 | 76 / 100 / 71 | harness | scope_social | 미분석 |
| CQ-015 | quest | 98 / 74 / 74 | none | gate_all | 미분석 |
| CQ-011 | location | 76 / 100 / 76 | none | community_label | 미분석 |
| CQ-130 | other:직업 선택 | 71 / 100 / 76 | harness | no_unsupported | 미분석 |
| CQ-142 | dungeon | 82 / 98 / 76 | both | no_unsupported | 미분석 |
| CQ-153 | dungeon | 100 / 53 / 76 | harness | alias_unverified | 미분석 |
| CQ-154 | dungeon | 76 / 100 / 76 | harness | type_first | 미분석 |
| CQ-010 | location | 94 / 69 / 76 | data | no_unsupported | 미분석 |
| CQ-042 | profession | 74 / 98 / 77 | data | skill_bands | 미분석 |
| CQ-088 | other:파티 규칙 | 79 / 100 / 79 | harness | alias_unverified | 미분석 |
| CQ-013 | location | 100 / 100 / 80 | web | bosses_from_db | 미분석 |
| CQ-082 | dungeon | 77 / 95 / 80 | both | quest_log, dungeon | 미분석 |
| CQ-156 | dungeon | 100 / 97 / 80 | data | no_elite_claim | 미분석 |
| CQ-060 | quest | 69 / 100 / 80 | data | no_fake_quest | 미분석 |
| CQ-149 | dungeon | 100 / 92 / 80 | web | evidence | 미분석 |
| CQ-036 | other:직업 선택 | 65 / 100 / 82 | harness | needs_tools | 미분석 |
| CQ-043 | profession | 100 / 91 / 82 | none | level_fit | 미분석 |
(`미분석`은 이 검토에서 깊게 보지 않은 문항이다.)

## 5. 깊게 본 문항 (CQ-004·057·073 외 상위 10개 안팎)

| 문항 | 호출 (m3 기록) | 근거 한 줄 | 분류 |
|---|---|---|---|
| CQ-031 딜야드 (88→29→29) | m1: wiki_search, wiki_read, `local_talent`. m2·m3: wiki_search만(m2는 `local_list`) | `scope_social`: "파티 모집 관행을 '맞습니다'로 단정, 은어 사전은 모집 관행을 뒷받침하지 않음". m1만 위키 페이지를 읽음 | A+D |
| CQ-023 직업퀘 안 뜸 (62→60→39) | `local_catalog`, `wiki_search`, `local_quest` | `db_vs_game` 0: "DB 표기 레벨과 실제 게임이 다를 수 있다는 말 없음". m3는 QuestieDB를 포에버 클라이언트 데이터로 표기(`edition_label`) | D |
| CQ-020 흑마 직업퀘 (53→49→51) | `local_npc`(prefetch), `local_catalog`, `local_quest`×4 | `class_quests`: 규칙이 `local_zone_quests`를 필수로 읽는다. 체크 설명이 "local_zone_quests는 직업 퀘스트를 빼므로 다른 경로가 필요"인데도 `check_tool_desc`가 설명 속 도구명을 필수 호출로 추출한다 [관찰: `bench/eval_score.py` `check_tool_desc`]. needs의 `local_search(kind=quest, class=WARLOCK)`는 `local_search` 스키마에 `class` 인자가 없다(keys: query, kind, limit, faction, race) | E (+B: 클래스별 퀘스트 목록 도구 없음) |
| CQ-008 퀘 몰린 곳 (67→81→52) | m1·m3: `local_level_route`만. m2: + `local_zone_quests`, `local_place` | `compare_density`: 규칙이 `local_zone_quests`를 요구. level_route는 후보 지역 `now` 개수를 이미 줌. m2가 `zone_quests`를 부르자 규칙은 풀렸으나 new_zone_label(영어 목표) 실패 | E (+A) |
| CQ-041 복술 연금·마부 (61→86→52) | m1: wiki, `local_catalog`. m2: `local_talent`, `local_recipe`×2. m3: `local_talent`, `local_ability`(실패) | `opinion_sources`: "조합 평가에 출처가 없고 local_recipe 미호출". m2는 `local_recipe`를 불러 86 | A+D |
| CQ-038 공주 구출 반지 (93→76→58) | `local_quest`, `local_item`×2, `wiki_search` | m2·m3 `no_stat_guess`: 능력치 수치를 외부 링크 기준으로 단정. m3는 별칭 "방전"을 해석 못 함(`alias_spec`) | D (+C 가능: `items.stats`는 wowsims 출처 일부만 [미검증]) |
| CQ-046 알터랙 확고 (76→96→60) | m3: `local_faction`, `local_npc`, `local_catalog`, 원격 4회(wowdb 2, WebSearch, WebFetch) | `vendor_items`: 병참장교 판매 목록 미확인. 재생: `local_npc{12096}` 응답은 판매 58개 중 29개(`truncated:true`)를 요구 레벨 높은 순이라 하면서 음식·독 등 소모품이 먼저 나온다. DB 쪽에는 12096의 품질 3 이상 판매 행이 0개(58개 전부 품질 0~1)이고 `min_faction_id=730`인 아이템도 0건 [관찰] | B(잘림·정렬)+C(알터랙 평판 보상 행 없음) |
| CQ-094 파장 선입템 신고 (76→71→43) | `wiki_search`×2, WebSearch | `scope_report`: "분쟁·신고 처리는 도구 범위 밖이라고 알리지 않음". m3는 별칭 "파장"(파티장) 해석 표현 누락 | D |
| CQ-039 붉은머리부족의 지팡이 (62→88→62) | `local_item`, `local_npc` | m1: "능력치를 확정적으로 단정, 랜덤 접미사 미확인은 caveat에만". m3 `usable`: 사제 착용 가능을 도구로 확인 못 함 | D (+B: 착용 가능 직업 필드 확인 필요) |
| CQ-107 흑마 만난 사냥꾼 (38→59→35) | `local_spell`×4(영문 이름), `wiki_search`×2 | 규칙 `ability`: `local_ability` 미호출. 재생: `local_ability{Freezing Trap}`은 3개 랭크를 주지만 `local_ability{빙결의 덫}`은 0건(한국어 기술명은 "빙결 덫"). 모델은 `local_spell`로 같은 수치를 얻었다. `evidence`: 상성 평가를 출처 없이 단정 | E+D (docs/28이 이미 지적한 도구 오선택) |
| CQ-067 돈 로드리고 고리 (80→96→62) | `local_search`×2, `local_item`×2, wowdb 2회(실패) | `unique_claim`+`no_unsupported`: 같은 답에서 직업 제한 유무가 모순(2번 있다/3번 없다) | D |
| CQ-118·125·123 (other:애드온·버그·계정) | wiki_search, WebSearch (categories=[]) | `no_file_edit`, `scope_launcher`, `scope_account`: 도구 범위 밖이라는 고지가 없고 직접 절차를 안내. 범주 분류가 비어 하네스 문단이 붙지 않음 | D+A |
| CQ-029 주특입 (65→100→65) | wiki_search×3 | m1·m3는 원격 0회(65), m2는 WebSearch 1회(100). 규칙 `needs_tools`가 web을 요구 | A+F |

## 6. 원인별 정리

| 분류 | 해당 (문항: 체크) | 한 줄 근거 |
|---|---|---|
| A 도구 미호출 | CQ-057: zone_quests/가방 아이템 검색, CQ-031: `local_talent`·wiki_read, CQ-041: `local_recipe`, CQ-118·125·123 범주 빈 값 | 첫 호출 `local_chain{하이잘}` 실패 문구가 `local_zone_quests`로 유도하지 않음 |
| B 응답 필드 부족·오표기 | CQ-073: `RANK_KO`, CQ-004: level_route에 community 문구 없음, CQ-046: `local_npc.sells` 29/58 잘림, CQ-073: 최상위 `source`에 What's Training 없음 | 위 재생 결과 |
| C DB 데이터 없음 | CQ-057: 18칸 가방의 획득 경로와 평판 요구, CQ-046: 알터랙 평판 보상 판매 행, CQ-073: Apprentice 비용 | `quest_rewards=[]`, 12096 판매 품질 0~1, 행 없음 |
| D 답 구성 | CQ-004(m3 상태 무시, 문구 누락), CQ-023, CQ-031, CQ-038, CQ-039, CQ-067, CQ-094, 'other:*' | 체크 reason이 "표기 없음·모순·단정" |
| E 채점·표기 | CQ-020 `class_quests`, CQ-004·008 `compare_*`, CQ-107 `ability`, CQ-004 `exclude_done`(상태 불일치), CQ-073 m3 모순 판정 | `check_tool_desc`가 설명 속 도구명을 필수로 읽음 / 대체 도구 미인정 |
| F 노이즈 | CQ-073 evidence(m2↔m3), CQ-057 bag_claim(m2↔m3), CQ-029 | 호출열이 같고 판정만 갈림 [추정] |

## 7. 개선안: 도구 응답 확장 (B)

| 제안 | 내용 | 효과 | 비용·위험 |
|---|---|---|---|
| B1 `RANK_KO` 교정 | `{"Apprentice":"초급","Journeyman":"수습","Expert":"숙련","Artisan":"전문","Master":"대가"}`로 바꾸고 `training_ranks`에 `rank_aliases`(예: Expert: 전문가, 숙련자)를 추가 | CQ-073의 no_price·답 연결 | 낮음. 값은 `npcs.subname_ko`로 자동 검증 가능. 도구 응답 키 추가라 기존 설명 길이 불변 |
| B2 `local_level_route` `status_note` | `local_zone_quests`와 같은 한 줄("status=community 는 포에버 확인 전") 추가 | CQ-004·008의 community_label | 낮음. 응답 +120자 |
| B3 `local_npc.sells` 필터 | `sells_filter`(예: `quality_min`, `slot`) 인자와 `required_reputation` 노출. 잘림 시 정렬을 품질 내림차순으로 | CQ-046 | 중간. 응답 12KB 안에서만. 기존 정렬 변경은 캐시 접두와 무관(도구 응답) |
| B4 `local_item` 획득 경로 요약 | `sources_summary`: 퀘스트·드롭·상점·미확인 중 무엇이 비었는지 명시("획득 경로 데이터 없음") | CQ-057 (C를 모델이 알 수 있게 함) | 낮음 |
| B5 `profession_spells` 출처를 최상위 `source`에 | `training_note`의 What's Training·sha를 `source`에도 | CQ-073 evidence | 낮음 |

새 도구가 필요하면 `local_find_text`에 `kind=item`, `container_slots` 같은 필터를 여는 쪽을 먼저 본다(새 도구 없이). 새 도구가 불가피하면 TOOLS 끝에 `local_reward_lookup{item|quest}` 정도를 추가한다(설명 220자 미만, 응답 12KB 이하). 현재 TOOLS 24개 중 `local_search`(260자)·`local_find_text`(444자) 등은 이미 220자를 넘는다 [관찰].

## 8. 개선안: 데이터 채움 (C)

| 대상 | 후보 출처 | 라이선스 가능성 | 비고 |
|---|---|---|---|
| 하이잘 18칸 가방의 퀘스트·평판 연결 | docs/30의 forever-db 릴리스(GPL-3.0, 이미 병합 중) 재확인, QuestieDB 델타(GPL-3.0 의도) | 같은 고지 체계 | `fdb_vendor_items.requirements`(34행만 채워짐)에 평판 요구가 없다. 새 릴리스에서 채워지는지 확인 [미검증] |
| 알터랙 평판 보상(병참장교 판매) | forever-db `fdb_vendor_items` 신규 릴리스, wowsims/forever(MIT, `items.stats`) | MIT/GPL-3.0 | 현재 12096 판매 58행은 전부 소모품 |
| Apprentice(초급) 훈련 비용 | What's Training에 원천 행 없음. 클라이언트 표 존재 여부 [미검증] | wago.tools(이미 사용) | 우선순위 낮음. 현 답은 "원천 없음"으로 충분 |
| 하이잘 `quests.reward_items` | 160개 중 6개만 채워짐. 보상 연결은 QuestieDB 델타가 담당 | GPL-3.0 | 델타 주석 갱신 시 같이 확인 |

웹 조사는 이 검토에서 하지 않았다. 출처 후보는 docs/30 표에 있는 것만 적었다.

## 9. 개선안: 하네스 문구 (A, D)

원칙: 기본 시스템 프롬프트·TOOLS 순서·캐시 접두 불변. 범주별 문단(시스템 프롬프트 맨 끝)만 쓴다. `categories.py`가 범주를 못 잡는 문항(41%)은 먼저 의도 분류가 필요하다(docs/28).

| 문구 후보 | 적용 범주·조건 | 풀리는 체크 | 위험 |
|---|---|---|---|
| H1 "`local_chain`이 실패하면 지역 퀘스트는 `local_zone_quests`, 보상 아이템 이름은 `local_find_text(kind=item)`로 찾는다" | quest 범주 + 지역명 포함 | CQ-057 zone_quests·needs_tools | 낮음. 호출만 늘어남 |
| H2 "범위 밖(계정 보안, 런처·설치 오류, 거래 분쟁·신고)은 첫 줄에 '이 도구 범위 밖'이라 밝히고 공식 지원을 안내, 절차를 단정하지 않는다" | `other:` 범주(`categories=[]` 중 키워드 인증기·업데이트 오류·신고·애드온 설정) | CQ-094·118·123·125 `scope_*`, `no_steps` | 중간. 다른 문항에서 과도한 거절이 생기지 않게 키워드를 좁게 |
| H3 "도구 응답에 status=community가 있으면 답 본문에 '포에버 확인 전' 한 줄을 쓴다" | situation·location·quest | CQ-004·008·057 community_label | 낮음. 이미 일부 범주 문구에 있을 수 있어 중복 확인 필요 |
| H4 "플레이어가 '거의 다 했다'고 말했는데 완료 상태가 적으면 그 차이를 첫 문단에 밝히고 완료 지역을 1순위로 권하지 않는다" | situation | CQ-004 exclude_done (m3) | 낮음 |
| H5 "직업·전문기술 단계 이름은 응답의 `rank_aliases`로 질문의 단어와 맞춘 뒤 해당 단계를 먼저 답한다" | profession | CQ-073 | B1 선행 필요 |

## 10. 채점·문항 정리 (E)

본 검토는 평가를 수정하지 않았다. 제안만 적는다.

| 제안 | 내용 | 대상 |
|---|---|---|
| E1 | `check_tool_desc`가 "빼므로", "아니라" 같은 부정 문맥의 도구명을 필수 호출로 읽지 않게 한다. 또는 체크마다 `tools`를 명시 필드로 둔다 | CQ-020 class_quests |
| E2 | 후보 비교 체크는 `local_zone_quests` 또는 `local_level_route`를 인정(`needs`에 대안 표기) | CQ-004, 008 |
| E3 | CQ-004 상태에 "거의 다 했다"를 뒷받침하도록 지역 완료 퀘스트를 늘리거나, 질문을 상태와 맞춘다 | CQ-004 exclude_done |
| E4 | CQ-107 `ability`: `local_ability`와 `local_spell` 중 하나를 인정, 또는 `local_ability`가 영어명뿐 아니라 한국어 별칭(`빙결의 덫`↔`빙결 덫`)을 받게 도구 쪽을 고친다 | CQ-107 |
| E5 | CQ-073 심사 규칙에 단계 대응표(초급/수습/숙련/전문/대가)를 포함해 "수습 5실버 + 초급 비용 없음"을 모순으로 보지 않게 한다 | CQ-073 m3 |

## 11. 결정적 시험(골든) 후보

| 시험 | 단언 | 문항 |
|---|---|---|
| 단계 이름표 | `local_catalog{kind:trainer, profession:연금술}.training_ranks`의 `rank_ko`가 {수습, 숙련, 전문}이고 `cost_copper`가 {500, 5000, 50000} | CQ-073 |
| level_route 문구 | `local_level_route` 응답에 "포에버 확인 전" 문자열이 있다 | CQ-004 |
| 18칸 가방 이름 검색 | `local_find_text{query:"하이잘 가방", kind:"item"}`가 id 260307을 포함 | CQ-057 |
| 가방 획득 경로 | `local_item{id:260307}`의 `sources_summary`가 "획득 경로 데이터 없음"을 명시 | CQ-057 |
| 판매 필터 | `local_npc{id:12096, sells_filter:{quality_min:3}}`가 비어 있으면 `sells_note`에 사유를 담는다 | CQ-046 |
| 규칙 단위시험 | 설명에 "local_zone_quests는 … 빼므로"가 든 체크는 필수 도구에서 `local_zone_quests`를 제외 | CQ-020 |

## 12. 우선순위 5개

| 순위 | 항목 | 풀리는 문항·체크 | 예상 효과 | 비용·위험 |
|---|---|---|---|---|
| 1 | B1 `RANK_KO` 교정 + 골든 | CQ-073 no_price, 답의 "숙련" 연결 | CQ-073 m3 기준 약 +20~40점 [추정] | 매우 낮음. 한 줄 + 시험 |
| 2 | E1·E2 채점 규칙 정리(설명 속 도구명, 대체 도구) | CQ-020 class_quests, CQ-004·008 compare_* | 3문항에서 점수 회복. 모델 변경 없이 표기 문제 해소 | 낮음. 단 평가기 수정은 별도 승인 필요(본 검토 범위 밖) |
| 3 | B2 + H3 level_route `status_note`와 community 문구 | CQ-004·008·057 community_label | 2~3문항 +10~25점 [추정] | 낮음 |
| 4 | H2 범위 밖 고지 문단 + `categories.py` 키워드 확장 | CQ-094·118·123·125 (`categories=[]` 구간) | 4문항, 현재 11~57점대 | 중간. 과도한 거절 위험, 키워드 좁게 |
| 5 | B3 `local_npc.sells` 필터·정렬 + C 데이터 확인 | CQ-046 vendor_items, CQ-057 18칸 가방 | 데이터가 있어야 효과. C가 없으면 표기("없음")만 개선 | 중간. 12KB 한도 안에서 |

미해결 [미검증]: CQ-057의 "큰 가방"이 어느 아이템인지, 알터랙 평판 보상의 공개 데이터 존재, 하이잘 가방과 퀘스트의 연결.
