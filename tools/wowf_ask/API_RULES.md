# 게임 API 허용 규칙 (계약 18.2, 기준 구현 `api_catalog.is_allowed`)

애드온(A, Lua)이 최종 권한이고 백엔드(`game_mcp.py`)는 같은 규칙으로 사전 검사한다. 두 구현은 **아래 순서대로 검사하고 처음 걸린 규칙의 reason을 돌려준다.** 백엔드가 더 엄격하면 라운드만 아끼고, 더 느슨하면 라운드를 낭비하므로 규칙을 바꿀 때는 이 표, `api_catalog.py`, 애드온을 함께 고친다. 판정 예시 70여 건은 `test_api_catalog.py`의 `CASES`, `BLOCK_EXAMPLES`에 있으므로 Lua 구현도 같은 표로 확인하면 된다.

## 판정 순서

| # | 규칙 | 검사 대상 | 거부 reason | 근거 |
|---|---|---|---|---|
| R1 | 문자열이고 형식 `^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)?$`에 맞아야 한다(점은 최대 1개). | `api` 전체 | `format` | 18.2 |
| R2 | 점으로 나눈 조각 중 하나라도 `_G`, `loadstring`, `load`, `RunScript`, `getfenv`, `setfenv`, `rawget`, `rawset`, `getmetatable`, `setmetatable`, `pcall`, `xpcall`, `securecall`, `hooksecurefunc`, `dofile`, `require`이면 거부한다. | 각 조각 | `forbidden_path` | 18.2 본문의 임의 코드 실행 금지. 목록 확장은 F 추가분이다. |
| R3 | 함수 이름(점 뒤 조각, 점이 없으면 전체)이 `Get`, `Is`, `Has`, `Can`, `Does`, `Find`, `Num`, `Count`, `Lookup`, `Unit`, `RequestLoad` 중 하나로 시작해야 한다(대소문자 구분, 단순 접두 비교). | 함수 이름 | `name_pattern` | 18.2-1 |
| R4 | 차단 접두 목록(아래) 중 하나로 시작하면 거부한다. **전체 이름과 함수 이름 양쪽에** 비교한다(`C_Foo.GetGuildX`도 차단). | 전체 이름, 함수 이름 | `blocked:<접두>` | 18.2-3. 함수 이름에도 적용하는 것은 F 추가분이다. |
| R5 | 함수 이름이 `Unit`로 시작하고 `Name`을 포함하면 거부한다(`UnitPVPName` 등). | 함수 이름 | `unit_name` | 18.2-3 |
| R5b | 함수 이름이 `Get`, `Find`, `Lookup`으로 시작하고 `Guild`, `Realm`, `Leader`, `Roster`, `Applicant`, `Owner`, `Author`, `Sender`, `Petition`, `Neighborhood`, `AutoComplete`, `Inspect` 중 하나를 포함하면 거부한다(대소문자 구분). 카탈로그 유무와 무관하다. 카탈로그에 없는 전역 함수(`GetAutoCompleteResults`, `GetInspectGuildInfo`, `C_LFGList.GetApplicantMemberInfo`)를 막는 구조 규칙이다. `Is`/`Has`/`Can`(불리언)은 대상이 아니다. **예외**: 전체 이름이 `IDENT_NAME_EXCEPT`(애드온 `A.RPC_IDENT_NAME_EXCEPT`, 같은 목록)와 정확히 같은 `GetQuestLogLeaderBoard`, `GetNumQuestLeaderBoards`(퀘스트 목표 줄 조회), `GetInspectSpecialization`, `C_SpecializationInfo.GetInspectSpecialization`(전문화 번호)만 이 규칙을 면제한다. 낱말 경계 일치로 바꾸지 않고 정확 일치 목록으로 둔 것은 풀리는 범위를 최소로 하기 위해서다. 면제는 R5b에만 적용되고 R4·인자 규칙·R10b는 그대로 걸린다. | 함수 이름 | `ident_name` | 18.2-3 식별 계통(재검수) |
| R5c | 함수 이름이 `GetCVar`로 시작하고 인자 목록이 있으면 첫 인자(소문자)가 허용 목록 `CVAR_ALLOW`(애드온 `A.RPC_CVAR_ALLOW`, 같은 집합)에 있어야 한다. `accountName`, `realmName`, `lastCharacterIndex`, `portal`은 목록에 없다. | 인자 1 | `cvar_not_allowed` | 18.2-3 식별 계통 |
| R10b | 생성 목록 `api_deny_ident.json`(애드온 `RPC_DENY_IDENT`)에 있거나 카탈로그 항목의 `flags.identityFields`가 참이면 거부한다. 목록은 `gen_rpc_deny.py`가 카탈로그 반환 구조를 구조체까지 따라가 만든다(`api_catalog.identity_fields`): 문자열 필드 이름에 `guild`, `realm`, `leader`, `owner`, `member`, `comment`, `author`, `sender`, `player`, `target`가 있거나, 필드 이름에 `realm`이 있거나(숫자 `realmID` 포함), 문자열 필드 `name`/`fullName`의 상위 필드나 함수 이름에 그 낱말이 있으면 해당한다. 오탐은 `IDENT_FIELD_EXCEPT`에 근거와 함께 둔다(종족 이름, 조건 안내문, 지도 층 이름 등). | 카탈로그, 생성 목록 | `identity_field` | 18.2-3 식별 계통(재검수) |
| R6 | 카탈로그 항목이 있고 `HasRestrictions = true`이면 거부한다. | 카탈로그 | `restricted` | 18.2-2 |
| R7 | 카탈로그 항목이 있고 `Environment`(함수별 값, 없으면 시스템 값, 없으면 `All`)가 `All`/`Client`가 아니면 거부한다(예: `SecureOnly`, `Glue`). | 카탈로그 | `environment:<값>` | 18.2-2 |
| R10 | **(백엔드 전용, 카탈로그 필요)** 반환값 어디에든(구조체 필드를 재귀로, `InnerType` 포함) `WOWGUID`가 있거나, 인자 형식이 `WOWGUID`/`PlayerLocation`이거나, 인자 이름(소문자)에 `unitname`, `playername`, `charactername`, `fullname`, `guid`, `playerlocation`이 들어가면 거부한다. R7 다음, R8 앞에 검사한다. | 카탈로그 | `guid_or_player` | 18.2-3 확장(코디네이터 결정) |
| R8 | 인자 값: `nil`(JSON `null`), 불리언, 유한한 숫자, 길이 80 이하 문자열, 숫자만 든 배열(20개 이하)만 허용한다. 객체(테이블)나 중첩 배열, 숫자가 아닌 원소가 든 배열은 거부한다. `args`가 배열이 아니어도 거부한다. | 인자 i(1부터) | `arg_string_len:i`, `arg_array_len:i`, `arg_table:i`, `arg_type:i`, `arg_type:args_not_list` | 18.2-4 |
| R9a | 함수 이름이 `Unit`로 시작하면 첫 인자가 `player` 또는 `pet`(대소문자 무시)이어야 한다. 인자가 없거나 문자열이 아니어도 거부한다. | 인자 1 | `other_unit:1` | 18.2-3 |
| R9b | **(백엔드 전용, 카탈로그 필요)** 카탈로그상 인자 형식이 `UnitToken`, `UnitTokenVariant`, `UnitTokenRestrictedForAddOns`, `UnitTokenPvPRestrictedForAddOns`, `UnitTokenNamePlate`, `uiUnit`, `WOWGUID`이거나 인자 이름(소문자)이 `unit`, `unittoken`, `unitname`, `unitstring`, `unittokenstring`, `unitguid`, `guid`인 자리에 `nil`이 아닌 값이 오면 `player`/`pet`(대소문자 무시)이어야 한다. | 인자 i | `other_unit:i` | 18.2-3 |
| R9c | 카탈로그와 무관하게, 문자열 인자 **전체**가 다른 유닛 토큰이면 거부한다(아래 절차). 접두만 같은 문자열(`nameplateShowAll`, `Focus Magic`)은 통과한다. | 인자 i | `other_unit:i` | 18.2-3. 형식 정보가 없는 전역 함수를 위한 F 추가분이다. |

**R9b의 결과**: 애드온은 카탈로그가 없으므로 R9b를 검사하지 못한다. 예를 들어 `C_Foo.GetX("Dalaran")`처럼 유닛 자리에 토큰이 아닌 임의 문자열(다른 플레이어 이름 등)이 오면 백엔드는 거부하지만 애드온은 R9c만 보므로 통과시킨다. 백엔드를 거치지 않는 호출 경로는 없으므로(슬롯은 백엔드만 씀) 실제 노출은 백엔드 검사에 달려 있다.

**R9c 절차** (Lua로 그대로 옮길 수 있게 정규식 교대 없이 적음):
1. 문자열이 GUID 접두 `Player-`, `Creature-`, `Pet-`, `GameObject-`, `Vehicle-`, `Vignette-`, `Item-`, `BattlePet-`, `Cast-`, `Corpse-`, `Instance-`, `Follower-`, `Scenario-`(대소문자 구분) 바로 뒤에 숫자가 오면 거부한다.
2. 소문자로 바꾸고, 끝이 `target`이면 떼어 내기를 반복한다(한 번이라도 뗐으면 "뗌" 표시).
3. 남은 것이 빈 문자열(`target`, `targettarget`)이면 거부한다.
4. 남은 것이 `player`/`pet`이면 "뗌"일 때만 거부(`playertarget`, `pettarget`), 아니면 통과한다.
5. 남은 것이 `focus`, `mouseover`, `npc`, `vehicle`, `softenemy`, `softfriend`, `softinteract`, `questnpc`, `anyenemy`, `anyfriend`, `anyinteract`, `spectated` 중 하나와 같으면 거부한다.
6. 남은 것이 `partypet`, `party`, `raidpet`, `raid`, `arenapet`, `arena`, `boss`, `nameplate`, `spectateda`, `spectatedb` 중 하나 + 숫자 1~2자리와 정확히 같으면 거부한다(`party1`, `raid25`, `nameplate12`).
7. 나머지는 통과한다.
| — | 모두 통과: 카탈로그 항목이 있으면 `ok`, 없으면 `ok:uncataloged`(클라이언트 고유 함수, 실제 존재 여부는 애드온이 `nofunc`로 판단). | | 허용 | |

검사 순서는 R1~R5, R5b, R5c, R10b, R6, R7, R10, R8~R9c다. R6, R7, R10, R9b는 카탈로그 항목이 있을 때만 검사한다. R10b는 생성 목록 덕분에 카탈로그 없이도 같다. **한계**: 차단은 목록과 낱말 방식이라 새로 발견되는 식별 API가 통과할 수 있다. 목록은 카탈로그 반환 필드 기준으로 만들었고 `[관찰]`, 실제 클라이언트가 돌려주는 값은 `[미검증]`이다. 새로 발견되면 접두나 예외를 고치고 `gen_rpc_deny.py`를 다시 돌린다. 애드온은 카탈로그를 갖고 있지 않으므로 R6·R7·R9b를 생략하고, **R10 대신 `data/ask/api/deny_extra.json`(빌드가 만드는 정렬된 full 이름 배열, R1~R7을 통과하고 R10에만 걸린 함수)을 정적 상수로 넣어 R7 자리에서 `guid_or_player`로 거부한다.** 빌드할 때마다 목록이 바뀔 수 있으므로 애드온 상수도 같이 갱신한다. 나머지는 같은 순서로 검사한다. 차단 접두에 `C_`로 시작하는 네임스페이스 이름이 있어 R4를 전체 이름에 비교해야 하는데, Lua에서는 `full:sub(1, #p) == p`로 비교하면 된다(정규식 교대 없이 표현할 수 있다).

## R4 차단 접두 목록 (18.2-3 원문 순서)

`UnitName`, `UnitFullName`, `GetUnitName`, `UnitGUID`, `GetRealmName`, `GetNormalizedRealmName`, `GetGuild`, `GuildRoster`, `C_GuildInfo`, `C_FriendList`, `C_BattleNet`, `BNGet`, `GetFriendInfo`, `GetInbox`, `GetSendMail`, `C_Mail`, `C_ChatInfo`, `GetChat`, `ChatFrame`, `GetAuction`, `C_AuctionHouse`, `GetTrade`, `C_Club`, `C_Calendar`, `GetPlayerInfoByGUID`, `GetAccount`, `C_Social`, `C_AccountInfo`, `GetNumFriends`, `C_Contacts`, `C_LFGList.GetSearchResultInfo`, `GetBattlefield`, `GetPlayerFacing`

식별 계통 확장분: `GetRaidRoster`, `GetMasterLoot`, `GetSummonConfirm`, `GetPetition`, `GetWho`, `GetIgnore`, `C_LootHistory.GetPlayerInfo`, `GetMacro`, `GetChannel`, `C_TooltipInfo`, `C_LFGList.GetSearchResult`, `C_LFGList.GetActiveEntryInfo`, `C_MythicPlus.GetWeeklyBestForMap`, `C_MythicPlus.GetSeasonBestForMap`, `GetArenaTeam`, `GetEquipmentSetInfo`, `C_EditMode.GetLayouts`, `GetGMTicket`(파티·공격대원·다른 플레이어 이름, 사용자가 쓴 설명과 이름, 매크로, 채널, 툴팁 제작자 이름).

확장분(코디네이터 결정, 다른 플레이어 정보 노출 방지): `C_PvP`, `C_RecentAllies`, `C_Commentator`, `C_PartyInfo`, `C_LFGInfo`, `C_ClubFinder`, `C_SocialQueue`, `C_Reporting`, `C_TTSSettings`, `C_VoiceChat`, `C_WowTokenPublic`, `C_StoreSecure`. `C_EncounterJournal`은 넣지 않는다(허용 유지). `C_ClubFinder`와 `C_SocialQueue`는 원문 `C_Club`, `C_Social` 접두에 먼저 걸리므로 reason은 `blocked:C_Club`, `blocked:C_Social`로 나온다(목록 순서대로 처음 맞는 접두).

이유: 다른 플레이어의 이름·GUID, 길드·친구·배틀넷, 채팅, 우편, 경매, 거래, 커뮤니티, 일정, 계정 정보는 외부(모델 API)로 나가면 안 되는 개인 정보다. `GetTrade` 접두는 `GetTradeSkill*`(전문 기술)도 막는다. 원문 그대로 둔 결과이며, 필요하면 계약 개정으로 예외를 둔다.

## reason 코드 요약

| reason | 의미 |
|---|---|
| `ok` / `ok:uncataloged` | 허용(카탈로그에 있음 / 없음) |
| `format` | 이름 형식 위반, 점 2개 이상, 문자열이 아님 |
| `forbidden_path` | `_G`, `loadstring` 같은 실행 경로 |
| `name_pattern` | 읽기 전용 접두가 아님(`Set*`, `C_Timer.After` 등) |
| `blocked:<접두>` | 개인·사회·통신 정보 차단 목록 |
| `unit_name` | `Unit*Name*` |
| `ident_name` | R5b: 조회 함수 이름에 식별 낱말 |
| `cvar_not_allowed` | R5c: 허용 목록 밖 CVar |
| `identity_field` | R10b: 반환 필드가 식별 계통(생성 목록) |
| `restricted` | 문서의 `HasRestrictions = true` |
| `guid_or_player` | R10: GUID 반환 또는 이름/GUID/PlayerLocation 인자(애드온은 `deny_extra.json` 목록) |
| `environment:<값>` | 문서 `Environment`가 All/Client가 아님 |
| `arg_*:<i>` | 인자 형식 위반 |
| `other_unit:<i>` | 자기 캐릭터(`player`, `pet`)가 아닌 유닛 인자 |

`game_mcp.py`는 거부된 호출을 `err = "denied:<reason>"`으로 돌려주고 요청 파일을 만들지 않는다. 애드온의 `RPC` 프레임 오류 코드는 18.1대로 `denied`(사유 없이)다.

## 캐시 분류 `ttl_class` (휴리스틱, 기본 TTL)

다음 순서로 판정한다. `static`은 86400초, `character`는 300초, `volatile`은 0초(캐시 안 함)다.

1. 이름에 위치·시간·전투·버프·재사용 대기 단어(아래 3번 목록)가 들어가면 무엇보다 먼저 `volatile`이다(`GetPlayerMapPosition`, `GetBestMapForUnit`, `UnitPosition`, `GetPlayerFacing` 포함).
2. **명시 목록에 있는 이름만** `static`이다(`STATIC_NAMES`: `GetMapInfo`, `GetSpellInfo`, `GetItemInfo`, `GetAtlasInfo`, `GetItemInfoInstant`, `GetAreaInfo`, `GetClassInfo` 등 순수 정의 조회). 보유량·완료 여부가 섞이는 `GetCurrencyInfo`, `GetAchievementInfo`, `GetFactionInfoByID` 등은 넣지 않는다. 틀린 `static`은 하루 묵은 답이 되지만 틀린 `character`는 라운드 하나만 손해이기 때문이다.
3. (1번의 단어 목록) 이름에 `Position`, `Time`, `Cooldown`, `Aura`, `Buff`, `Debuff`, `Combat`, `Health`, `Power`, `Cast`, `Threat`, `Speed`, `Facing`, `Latency`, `Framerate`, `Coords`, `BestMap`, `Zone`, `Moving`, `Mounted`, `Resting`, `Swimming`, `Flying`, `Falling`, `Charges`, `Range`, `Visible`, `InInstance`가 들어가면 `volatile`이다.
4. 그 밖에는 모두 `character`다(`Unit*`, `GetQuestLog*`, `C_QuestLog` 등 캐릭터 상태 포함).

카탈로그에 없는 함수는 기본 TTL이 0이다. 에이전트는 `wow_call`/`wow_batch`의 `ttl`로 덮어쓸 수 있다(0~86400).
