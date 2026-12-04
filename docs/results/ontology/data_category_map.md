# 데이터 범주 지도: 로컬 DB 표, 플레이어 상태, 그 밖의 원천이 답할 수 있는 CQ 유형

상위 문서: [`docs/17-ontology-cq.md`](../../17-ontology-cq.md). CQ 카탈로그: [`competency_questions.csv`](competency_questions.csv).

수치는 2026-12-03에 `data/db/local.sqlite`를 읽기 전용으로 열어 센 값이다 `[관찰]`. 목록 열은 JSON 문자열이므로 `[]`, `{}`, `null`, 빈 문자열을 뺀 "비어 있지 않은 행"으로 셌다. CQ 유형 이름은 `docs/17` 3절의 14종(`fact, list, count, compare, filter, relation, location, procedure, state, recommend, premise, troubleshoot, explain, out_of_scope`)이다.

판본 표기: `Q` = QuestieDB Forever 변환본(Era 기준선을 포에버 좌표로 변환, 고정 sha `08d2eaa`, 대상 빌드 1.60.1.69893), `W` = wago.tools DB2(제품 `wowf`, 빌드 1.60.1.71139), `C` = 큐레이션 위키(`wiki/guides`).

## 1. SQLite 표별 범주

| 표 | 행 | 한국어 이름 보유 | 판본 | 필터 차원 | `wowlocal` 도구 | 답할 수 있는 CQ 유형 | 한계 |
|---|---:|---|---|---|---|---|---|
| `quests` | 4,244 | 4,205 (99.1%) | Q | 진영·종족(`race_mask`), 직업(`class_mask` 804건), 레벨(`level`, `min_level`), 지역(`zone_id`, 지도 연결 2,795건) | `local_quest`, `local_search`, `local_place`(시작 퀘스트 표본) | fact, relation, premise, state(로그·완료 목록과 결합), filter | 보상은 아이템 역참조(1,792건)뿐이고 경험치·골드·유형(정예, 반복)이 없다. 포에버 신규 퀘스트가 빠져 있을 수 있다. 종족 제한 보정 미적용 |
| `quests`의 연결 열 | 선행(single) 2,232, 선행(group) 42, 다음 1,431, 시작 아이템 1,025, 목표 문구(ko) 3,552 | - | Q | - | `local_quest` | relation, procedure(한 단계씩) | 연쇄를 끝까지 전개하는 조회가 없다 |
| `npcs` | 10,119 | 9,107 (90.0%), 칭호 2,130 | Q | 진영(`friendly_to` 5,955건, NULL 4,164건은 적대), 레벨, 등급(`rank` 0 7,587 / 1 1,977 / 2 134 / 3 151 / 4 270), 시설(`npc_flags` 3,404건) | `local_npc`, `local_search`, `local_place`(시설) | location, fact, relation(주는/받는 퀘스트 1,504/1,361건), premise | 칭호, 등급, 시설 종류로 거르는 조회가 없다. 종족 정보 없음. 등급 값의 뜻은 `[미검증]` |
| `npcs.npc_flags` 시설 | 비행 조련사 61, 여관주인 56, 상인 920, 교관 499, 은행 26, 경매인 31, 마구간 46, 수리 297 | - | Q | 진영 | `local_place` | location, fact, list | 현재 좌표 기준 최근접 조회가 없다 |
| `items` | 23,566 | 22,437 (95.2%) | Q 14,889 + W 8,677 | 품질(18,749건), 아이템 레벨·착용 레벨(전 행), 분류(`class_id` 14,889건) | `local_item`, `local_search` | fact, relation | 능력치, 효과, 판매가, 가방 칸 수, 세트가 없다. `start_quest`와 `teaches_spell`은 0건 |
| `items`의 출처 열 | NPC 드롭 4,010, 오브젝트 드롭 2,905, 아이템 드롭 2,052, 판매 1,751, 퀘스트 보상 2,138 | - | Q | 진영(판매·드롭 NPC) | `local_item` | relation, location | 드롭률과 가격이 없다. Era 기준 |
| `objects` | 6,645 | 1,367 (20.6%) | Q | 지역 | `local_search`, `local_get` | location, relation(퀘스트 시작 194, 종료 176) | 한국어 이름이 가장 부족한 표 |
| `locations` | 106,113 (NPC 57,454 / 오브젝트 48,618 / 퀘스트 트리거 41) | - | Q | 지도(`ui_map_id`), 상태(`ok` 103,270 / `instance` 2,843) | `local_npc`, `local_item`, `local_get` | location | 인스턴스 안은 좌표가 없다. 던전 입구 좌표 미변환 |
| `names_ko` | 49,993 (item 28,773 / npc 10,200 / object 6,763 / quest 4,257) | 검색 색인 | Q | 종류 | `local_search` | 개체 연결(전 유형의 앞 단계) | 주문, 지명, 제작법은 이 색인에 없다(각 표의 이름 열로 찾는다). 별칭·줄임말 없음 |
| `areas` | 1,464 (area 1,404 / uimap 60) | 1,411 (96.4%) | W | 진영(`faction_group_mask`: 0 1,333 / 2 33 / 4 37 / 6 1), 상위 지역(1,271건), 대륙, `exploration_level`(0 초과 706건) | `local_place` | fact, relation, premise, list | 마스크 0은 분쟁과 중립을 구분하지 못한다. 하위 마을은 상위 값을 상속한다. 지역 권장 레벨 원천 없음 |
| `spells` | 30,748 | 29,843 (97.1%), 설명 17,915 | W | 레벨(`base_level`, `spell_level`) | `local_spell` | fact | 설명의 `$` 변수 미해석. 재사용 대기시간, 소모 자원 없음. 시전 시간·사거리는 색인 값만 |
| `abilities` | 3,783 (직업 기술 3,680 / 종족·부가 103) | 3,780 (99.9%) | W | 직업(`class_mask` 0 아닌 2,916건), 종족(155건), 습득 레벨(0 초과 2,043건), 특성 여부(518건) | `local_ability`, `local_spell`, `local_race` | fact, state(플레이어 레벨과 결합), filter, list, premise | 훈련 비용 없음. 서버 개방 여부 미검증 |
| `talent_tabs`, `talents` | 27 / 432 | 27 / 416 (96.3%) | W | 직업, 트리 | `local_talent` | list, relation(선행 65건) | 실제 특성 창이 Talent 표인지 Trait 표인지 `[미검증]` |
| `traits_raw` | 1,234 (TraitNode 559 / TraitDefinition 665 / ChrSpecialization 10) | - | W | - | 없음 | 없음(원본 보관) | 해석하지 않았다 |
| `recipes` | 2,626 | 2,619 (99.7%) | W | 전문기술(가죽세공 604, 대장기술 520, 재봉술 479, 기계공학 291, 마법부여 271, 연금술 204, 요리 141, 응급치료 40, 채광 33, 약초채집 17, 낚시 14, 무두질 12), 숙련 구간(`trivial_low/high` 전 행) | `local_recipe` | relation, fact, list | 재료 2,496건, 결과 아이템 2,312건, 도안 2,039건, 습득 숙련 1,810건. 재료에서 제작법으로 가는 역조회와 숙련 구간 필터가 없다 |
| `skill_lines` | 151 | 151 (100%) | W | 범주(직업 62, 전문기술 18 등), 직업·종족 마스크 | 없음(다른 도구가 내부에서 사용) | filter | 직접 보는 도구가 없다 |
| `enchants` | 2,220 | 2,213 (99.7%) | W | 요구 기술(3건) | `local_enchant` | fact | 효과 2,197건, 거는 주문 280건 |
| `achievements` | 474 | 403 (85.0%), 설명 394, 보상 130 | W | 진영(Alliance 2 / Horde 2 / both 470), 분류 | `local_achievement` | fact | 달성 기준(criteria) 없음. 포에버 개방 여부 `[미검증]` |
| `factions`, `faction_templates` | 249 / 454 | 243 (97.6%), 설명 57 | W | 소속(Alliance 7 / Horde 6 / 없음 236), 상위 세력 24건 | `local_faction` | fact, state(평판 수치와 결합) | 평판 획득원과 보상 없음 |
| `races` | 58 (포에버 플레이 가능 10) | 58 (100%) | W | 진영, 플레이 가능 여부 | `local_race` | fact, filter, explain | 시작 지역, 종족-직업 조합 없음 |
| `classes` | 9 | 9 (100%) | W | - | 없음(필터 인자로만 사용) | explain | 직접 보는 도구가 없다 |
| `dungeons` | 76 | 76 (100%) | W | 진영(Alliance 7 / Horde 6 / both 63), 인원 | `local_dungeon` | fact, list | `level_min/max` 0건, 보스 목록 26건, 지역 연결 14건, 설명 0건, 입구 좌표 없음 |
| `chains`, `chain_steps` | 1 / 14 (진영별 7) | 단계 이름은 확인된 것만 | C | 진영, 진행 상태(`--profile`) | `local_chain` | procedure, state, location, fact | 체인 1개뿐. 단계 등급이 community/conflict |
| `sources`, `meta` | 82,623 / 16 | - | - | - | 결과의 `source` 필드 | 출처 표기 | - |

### 1.1 표에 없는 것(원천 자체가 없음) `[관찰]`

이동 경로 그래프(배, 비행선, 비행 노드 연결), 던전 레벨대와 입구, 평판 보상과 획득원, 훈련 비용, 탈것 비용, 아이템 능력치와 판매가, 주문 수치(재사용 대기시간, 소모 자원), 퀘스트 경험치, 종족-직업 조합, 야수 계열과 펫 기술, PvP, 게임 용어 사전, 별칭·줄임말 사전, 서버 개방 상태(판본 사실).

## 2. 플레이어 상태 카테고리

`profiles.CATEGORIES`에는 22개가 정의돼 있다 `[관찰]`. 계약 17.4의 표는 21개이고, 코드에는 `quest_pois`가 더 있다. 메모(`notes`)는 카테고리가 아니라 별도 도구(`player_notes`)다.

| 카테고리 | 단계 | 필드 | TTL | 답할 수 있는 CQ 유형 | 로컬 DB와 결합 |
|---|---|---|---|---|---|
| `quests` | 1 | id, lv, done, zone, title, obj | 10분 | state, location, recommend, troubleshoot | `quests`(시작/완료 NPC, 선행), `chain_steps` |
| `quest_pois` | 1 | questID, mapID, x, y, text, src | 10분 | location | 게임이 준 좌표라 로컬 DB에 없는 신규 퀘스트도 답한다 |
| `quests_done` | 1 | id(최대 6,000) | 없음 | state(이미 했는지), filter(남은 퀘스트), troubleshoot(선행 미완료) | `quests.pre_quest_*`, `chain_steps` |
| `taxi` | 1 | nodeID, name, map | 없음 | state, location | 비행 조련사 NPC 61건. 노드 연결은 없음 |
| `skills` | 1 | name, rank, max, kind | 30분 | state, filter(숙련 구간 제작법), recommend | `recipes.trivial_*`, `learn_skill_rank` |
| `spells` | 1 | id(최대 3,000) | 없음 | state(미습득 기술), troubleshoot | `abilities` |
| `talents` | 1 | nodeID, rank (+트리, 미사용 포인트) | 없음 | state | `talents`와의 ID 대응은 `[미검증]` |
| `equipment` | 1 | slot, itemID, ench, gem1~4 (+ilvl) | 10분 | state, compare(약한 부위) | `items.item_level`, `enchants` |
| `stats` | 1 | name, value | 10분 | state | 판단 기준치 원천 없음 |
| `reputation` | 1 | factionID, standing, value, max, name, grade, total, parent, flags | 없음 | state | `factions` |
| `group` | 1 | key, value | 없음 | state, recommend | - |
| `buffs` | 1 | id, kind | 없음 | state | `spells` |
| `bags` | 2 | itemID, count | 없음 | state, count | `items`, `recipes.reagents` |
| `money` | 2 | copper | 없음 | state | 가격 원천 없음 |
| `currency` | 2 | id, quantity, name | 없음 | state | - |
| `recipes` | 2 | id | 없음 | state(배운 제작법) | `recipes` |
| `instances` | 2 | name, diff, reset, locked | 없음 | state | `dungeons` |
| `mounts` | 2 | id | 없음 | state | 이름 표 없음 |
| `pets` | 2 | total, owned | 없음 | state(개수만) | - |
| `achievements` | 2 | points | 없음 | state(점수만) | - |
| `explored` | 2 | map, count | 없음 | state | `areas` |
| `bind` | 2 | name | 없음 | state | - |

2단계 카테고리는 기본 켜짐이다(계약 17.4, 기억 탭에서 끌 수 있음). CQ 카탈로그에서 이 카테고리에만 의존하는 문항의 `gap_reason` `state:` 접두는 2단계를 끈 측정 조건에서 붙였다.

`[캐릭터]` 블록(질의마다 오는 값): 종족, 진영, 직업, 레벨, 지역/하위 지역, 좌표, 지도 ID, 경험치 %, 특성 트리, 미사용 특성 포인트, 그룹 상태, 전문기술, 장비 요약, 진행 중 퀘스트. 이 값만으로 풀리는 문항은 카탈로그에서 `needs_player_state=false`, 원천 `ctx`로 적었다.

## 3. 그 밖의 원천

| 원천 | 규모 | 답할 수 있는 CQ 유형 | 한계 |
|---|---|---|---|
| 위키 `wowwiki` | 공략 페이지 3개(체인 1개) | procedure, troubleshoot(자주 묻는 질문), location | 주제가 1개뿐 |
| 게임 API `wowgame` | 카탈로그 5,147개 중 허용 2,671개 `[관찰]`. 이 클라이언트에 실제로 있는지는 `[미검증]` | location(진행 중 퀘스트 목표), state(현재 값) | 왕복 3~8초, 질문당 2라운드 24호출, 설정 기본 켜짐, 전투 중 불가 |
| wowdb | 종류 15개(item, recipe, ability, spell, enchant, talent, legacy, race, quest, giver, camp, dungeon, achievement, faction, guide) | 로컬 공백 보충: 가이드(recommend, explain), 신규 퀘스트(location), 아이템 판매가(fact), 던전(fact) | 대량 수집 금지(질문 단위 조회만). 한국어는 preview만. 응답 지연과 중단 사례(서킷 브레이커) |
| 웹 | - | 판본 사실, 이동 경로, 평판, 공략 | 판본 혼동 위험이 가장 크다 |

관련 게임 API 함수군(허용 함수 수 `[관찰]`): `C_QuestLog` 75, `C_Map` 34, `C_SuperTrack` 11, `C_AreaPoiInfo` 8, `C_TaxiMap` 2, `C_Spell` 58, `C_SpellBook` 43, `C_Traits` 33, `C_ClassTalents` 15, `C_SpecializationInfo` 26, `C_Item` 95, `C_TooltipInfo` 73, `C_Container` 25, `C_MerchantFrame` 6, `C_TradeSkillUI` 57, `C_SkillInfo` 4, `C_Reputation` 12, `C_CurrencyInfo` 31, `C_UnitAuras` 22, `C_MountJournal` 31, `C_PetJournal` 11, `C_StableInfo` 12, `C_AchievementInfo` 4, `C_MapExplorationInfo` 2, `C_GossipInfo` 13, 전역 `Unit*` 156. 허용 0개(차단): `C_PvP`, `C_Calendar`, `C_AuctionHouse`, `C_GuildInfo`, `C_FriendList`, `C_ChatInfo`, `C_PartyInfo`, `C_LFGInfo`. TTL 분류는 character 2,333, volatile 307, static 31이다.

## 4. CQ 유형에서 본 역방향 색인

| CQ 유형 | 1순위 범주 | 보조 |
|---|---|---|
| fact | `areas`, `quests`, `npcs`, `items`, `abilities`, `dungeons`, `enchants`, `achievements` | wowdb(능력치, 판매가, 던전 레벨) |
| relation | `quests`의 연결 열, `items`의 출처 열, `recipes`, `npcs.quest_starts/ends` | - |
| location | `locations`, `npcs.npc_flags`, `quest_pois`, 게임 API | 웹(신규 퀘스트) |
| list / count / filter | `local_place`의 집계, `local_ability(class, level)`, `local_talent`, `local_recipe(profession)` | 대부분 표본 또는 12KB 절단. 집계·정렬 조회 없음 |
| state | 상태 카테고리 + 위 표 | 조인 조회 없음(모델이 두 결과를 직접 맞춘다) |
| procedure | `chains`, 위키 | wowdb guide, 웹 |
| recommend | 로컬 원천 거의 없음 | wowdb guide, 웹 |
| premise | `areas`(진영), `abilities`(습득 레벨), `quests`(레벨, 진영) | `grounding.Lexicon`이 같은 값을 이미 메모리에 싣는다 |
| compare | `quests.level`, `items.item_level` | 능력치 비교는 원천 없음 |
| explain / troubleshoot | `races.lore_ko`, 위키 FAQ | 용어 사전 없음 |
