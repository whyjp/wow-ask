# 34. RPC API 사전(dictionary) 설계와 현황 감사

작성일 2026-12-05. 설계와 감사만 다룬다. 구현·병합은 이 문서의 범위 밖이다.
태그: `[관찰]` 이 PC에서 직접 실행·확인 · `[인용]` 외부 문서·저장소에서 읽음 · `[추정]` 근거 있는 추정 · `[미검증]` 확인 필요.

## 0. 결론

1. **현재 규칙은 "이름 접두 허용 + 차단 목록"이라 허용 쪽에 구조적 구멍이 있다.** 접두 `Can`이 낱말 경계 없이 `Cancel*`에 걸려 `CancelTrade`, `CancelLogout`, `C_SummonInfo.CancelSummon`, `C_CraftingOrders.CancelOrder` 등 쓰기 동작 18개가 카탈로그 안에서 허용이고, 접두 `Unit`은 `UnitSwitchToVehicleSeat`(차량 좌석 전환)를 허용한다 `[관찰]`. 카탈로그에 없는 전역 함수는 `ok:uncataloged`로 통과하며, 포에버 전역 함수 목록(Ketho, 6906개) 기준 카탈로그 밖 1863개 중 906개가 이 경로로 허용된다 `[관찰]`. 이 문제는 낱말 하나를 고쳐서는 닫히지 않으므로 **사전에 등재된 이름만 허용하는 default-deny**로 바꾸고, 접두 휴리스틱은 "허용 후보를 제안하는 분류기"로만 쓴다(§4.6).
2. **사전은 두 계층 판정을 가진다**(사용자 지시 2026-12-05). (가) **L1 애드온 내부 사용**: 호출해도 데이터가 PC 밖으로 나가지 않으므로 허용 폭이 넓다. 대신 항목마다 "서비스로 나갈 때의 변환"(`pass`/`hash`/`drop`/`forbid`)을 필드 단위로 지정한다. (나) **L2 서비스 요청 RPC**: 모델에 노출되는 경로이며 엄격한 허용 목록과 결과 필드 정책을 쓴다. 규칙 번호도 계층별로 분리한다(§4.2).
3. **전수 인덱싱은 6906개(Ketho `forever`) ∪ 5147개(Blizzard 생성 문서) 합집합**을 DB 표에 넣고, 모든 항목에 규칙 번호와 이유 코드를 붙인다. 허용 후보 약 3600개만 LLM 2회 독립 분류 + 결정적 검사로 검수하고, 모호하면 거부, 사람은 예외 큐만 본다(§4.8).
4. **감사 중 발견한 사실 하나**: 로컬 `catalog.json`은 규칙이 확장되기 전에 만들어져 있어(허용 2671, 거부 2476) **현재 코드로 다시 판정하면 허용 2556, 거부 2591**이다 `[관찰]`. 카탈로그 파일에 규칙 버전이 기록되지 않아 같은 입력이 시점에 따라 다른 결과를 낸다. 사전은 규칙 버전과 내용 해시를 스스로 가져야 한다.
5. **서비스(Python)와 애드온(Lua)의 요청 경로(L2) 불일치는 현재 관찰되지 않는다**: (i) 카탈로그 항목 없이(`entry=None`) 이름 7857개 × 인자 10종 78,570건을 두 구현에 넣어 차이 0건, (ii) 서비스가 실제로 쓰는 카탈로그 항목 포함 호출(`game_mcp.py` 155, 199행) 카탈로그 5147개 × 인자 10종 51,470건에서 **서비스가 허용하고 애드온이 거부하는 경우 0건**(서비스가 더 엄격한 경우 428건: R6, R7, R9b, R10) `[관찰]`(§3.5). 서비스가 허용하고 애드온이 거부하면 라운드가 낭비되므로 이 방향 0건이 중요한 성질이다. 위험은 구현 차이가 아니라 서비스에만 있는 카탈로그 항목 규칙의 비대칭과, 카탈로그·생성 목록이 규칙 버전과 따로 낡는 것이다.

확정된 해석: "배틀넷 혹은 애드온 api document"는 **Blizzard의 애드온 API 문서**(Blizzard 생성 문서, warcraft.wiki.gg 등)를 가리킨다. Battle.net 웹 API는 범위 밖이다(사용자 확인 2026-12-05).

---

## 1. 요구와 전제

- 요구 원문(2026-12-05): "RPC api 를 모두 전수 검수 해서 우리 코드(db) 에 인덱싱 합니다. 각 용도를 모두 … 검수하고, RPC 허용 목록과 비 허용목록을 구분해서 라우팅하도록 dictionary 를 구축 합니다. 확실한 룰을 세웁니다."
- 추가 지시(2026-12-05): 애드온 자체 호출은 허용한다(데이터가 PC 밖으로 나가지 않음). 제한 대상은 서비스(모델 경로)가 호출을 요청하는 경우뿐이다. 데이터 정제와 서비스 전달 시 ID 처리는 애드온 로직이 맡고, 계정·캐릭터를 구분하려면 애드온이 식별자를 다시 해싱해 전달하면 된다. 서비스는 사전 구현 상태(버전·해시·항목 상태)를 알고 애드온은 코드 구현 때 그 상태로 분기한다.
- 프로젝트 원칙: 개인용 로컬 앱, 게임·CurseForge 폴더 읽기 전용, 로컬 DB는 생성물, 생성 규칙과 검수 결과는 커밋, 외부 데이터 라이선스는 NOTICE에서 관리.
- 식별 데이터 원칙의 해석 `[사용자 확인 필요, §7-1]`: 현재 해석은 "**원본 식별자(계정·캐릭터 이름, GUID, 다른 플레이어 이름, 길드·친구·우편·채팅 내용)는 PC 밖으로 나가지 않는다. 애드온이 솔트 HMAC으로 해싱한 구분 키는 PC 밖(모델 API 호출 전 단계가 아니라 서비스 DB·프로필 키)으로 전달해도 된다. 이름 문자열은 해시든 원본이든 모델 입력에 넣지 않는다.**"

## 2. 현재 구현 요약 `[관찰]`

| 구성 | 위치 | 내용 |
|---|---|---|
| 흐름 | `docs/11-mvp-contract.md` 18절 | 모델 → `wowgame` MCP(`game_mcp.py`) → `rpc_bridge.py` → 슬롯 `status="call"` → 애드온 `Query/Rpc.lua` → `RPC` 프레임 → 서비스 → 모델. 한 번에 12호출, 결과 6000바이트 상한, 질문당 2라운드 24호출 |
| 서비스 규칙 | `tools/wowf_ask/api_catalog.py`(936줄) `is_allowed(full, entry, args)` | R1 형식, R2 금지 경로, R3 이름 접두, R4 차단 접두(`BLOCK_PREFIXES` 63개), R5 `Unit*Name*`, R5b 식별 낱말, R5c CVar 허용 목록(25개), R10b 반환 필드 식별(`api_deny_ident.json` 15개 + 카탈로그 플래그), R6 restricted, R7 environment, R10 GUID·플레이어(카탈로그 플래그), R8 인자 형식, R9a/b/c 다른 유닛 거부 |
| 애드온 규칙 | `dev/WowfAsk/Query/Rpc.lua`(378줄) `A.RpcAllowed(full, args, n)` | 같은 순서의 Lua 이중 구현. 카탈로그가 없어 R6, R7, R9b는 생략하고 R10은 생성 상수 `Query/RpcDeny.lua`(`RPC_DENY` 119개, `RPC_DENY_IDENT` 15개, 7KB)로 대신한다. 통과하면 항상 `ok:uncataloged` |
| 생성 | `gen_rpc_deny.py` | `deny_extra.json`(카탈로그 빌드 산출, 비커밋) + 카탈로그 → `RpcDeny.lua` + `api_deny_ident.json` |
| 규칙 표 | `API_RULES.md` | 판정 순서와 reason 코드 |
| 시험 | `test_api_catalog.py`(450줄, CASES 95 + BLOCK_EXAMPLES 63 + IDENT_REPRO 19), `test_rpc.py`, `dev/WowfAsk/tests/run_tests.py`(lupa로 `RpcAllowed`를 Python과 대조) | |
| 카탈로그 | `data/ask/api/catalog.json`(비커밋, 2.9MB) | 원천 `Gethe/wow-ui-source@forever` sha `d9c22e32cb24…`(2026-12-02) 문서 643개. 함수 5147, 이벤트 1816, 구조체 1759 |

진행 중인 `fix/rpc-ident-leaderboard`(`ac86187`)는 R5b에 정확 일치 예외 4개(`GetQuestLogLeaderBoard`, `GetNumQuestLeaderBoards`, `GetInspectSpecialization`, `C_SpecializationInfo.GetInspectSpecialization`)를 `IDENT_NAME_EXCEPT`로 추가한다 `[관찰]`. 이 설계에서는 그 예외가 사전의 항목별 판정(`api_decisions`)으로 흡수된다. 임시 방편으로 먼저 병합하는 데 문제 없다.

## 3. 현황 감사

감사 스크립트는 `D:/tmp-rpc-dict/`에만 있다(`audit1.py`~`audit3.py`, `diff_fuzz.py` 등. repo에 넣지 않음).

### 3.1 판정 집계 (현재 코드로 재판정, 5147개)

| 이유 | 수 | 비고 |
|---|---:|---|
| `ok` 허용 | 2556 | 저장된 카탈로그는 2671(규칙 확장 전). 차이 141개 중 허용→거부 115개(`C_TooltipInfo` 73, `ident_name` 25, `identity_field` 4, 기타 접두 13) |
| `name_pattern` | 1769 | 이름이 읽기 접두로 시작하지 않음. 반환값 있는 것 574, 없는 것 1195 |
| `blocked:<접두>` | 641 | `C_PvP` 98, `C_TooltipInfo` 82, `C_Commentator` 70, `C_Club` 59, `C_AuctionHouse` 57, `C_VoiceChat` 47, `C_ChatInfo` 31, `C_PartyInfo` 30, `C_Calendar` 23 등 |
| `guid_or_player` | 100 | 원인: 인자 형식·이름 63, 반환 WOWGUID 37 |
| `ident_name` | 31 | 낱말 부분 문자열 |
| `restricted` | 29 | 문서 `HasRestrictions` |
| `identity_field` | 15 | 반환 필드 |
| `unit_name` | 4 | |
| `environment` / `forbidden_path` | 1 / 1 | |

네임스페이스는 263개, 그중 55개는 전부 거부다. 허용 폭이 큰 네임스페이스(전체/허용): 전역 735/468, `C_Item` 121/95, `C_QuestLog` 93/75, `C_TradeSkillUI` 90/57, `C_TransmogCollection` 84/53, `C_ActionBar` 73/62, `C_Spell` 71/58 `[관찰]`. 허용 2556 중 `ttl_class`는 `character` 2228, `volatile` 297, `static` 31이다. **문서 설명(`doc`)이 있는 함수는 5147 중 660개(12.8%)** 이고 허용 중에서는 324개다. 나머지 용도는 서명과 필드 이름에서 읽거나 다른 문서(위키)로 보강해야 한다 `[관찰]`.

### 3.2 오판 후보 표본

**(a) 허용인데 위험하거나 부적절해 보이는 것** (모두 현재 코드에서 `ok`)

| 이름 | 문제 | 분류 |
|---|---|---|
| `CancelTrade`, `CancelLogout`, `CancelAreaSpiritHeal`, `CancelPendingEquip`, `C_SummonInfo.CancelSummon`, `C_CraftingOrders.CancelOrder`, `C_TradeSkillUI.CancelProfessionRespec`, `C_BarberShop.Cancel` 등 18개 | 접두 `Can`이 `Cancel`에 걸림. 읽기가 아니라 쓰기 동작 | 쓰기·행동 |
| `UnitSwitchToVehicleSeat` | `Unit*`는 읽기로 간주. 좌석을 바꿈. `player`를 인자로 하면 R9a도 통과 | 쓰기·행동 |
| `UnitVehicleSeatInfo` | 반환 `occupantName`, `serverName`(좌석 탑승자 이름, 렐름). 낱말 규칙에 없는 필드명 | 식별 |
| `C_ChatBubbles.GetAllChatBubbles` | 채팅 말풍선 프레임 | 사회·통신 |
| `C_CatalogShop.GetVirtualCurrencyBalance`, `C_AccountStore.GetCurrencyAvailable`, `C_CatalogShop.GetVCProductInfos` | 상점 가상 화폐 잔액·상품 | 계정·결제 |
| `C_PetBattles.GetName` | `customName`(상대 펫에 붙인 사용자 지정 이름) | 사용자 입력 문자열 |
| `C_AddOns.GetAddOnInfo`, `GetAddOnMetadata` 등 20개 | 설치된 애드온 목록과 TOC 필드 | 장치·환경 정보 |
| `C_RecruitAFriend.GetRAFSystemInfo` | 친구 영입 계정 계통 | 계정·사회 |
| 반환값이 문서에 없는 허용 함수 31개(위 `Cancel*` 18개, `RequestLoad*` 4개, 나머지 `C_Housing.GetPlayerOwnedHouses`, `C_CombatText.GetCurrentEventInfo` 등) | 반환 없이 서버 요청이나 동작만 하는 호출이 읽기로 분류 | 서버 요청·쓰기 |
| 문자열 반환 필드 `description` 93개, `text` 31개, `tooltip` 29개 허용 | 자유 텍스트라 사람 이름이 섞일 수 있음(예: UI 위젯 텍스트) | 자유 텍스트 |

허용 2556개 중 반환 필드·이름의 위험 낱말(name, guid, account, realm, guild, party, friend, mail, chat, auction, raid, owner, sender 등) 중 강한 낱말에 걸리는 것은 83개다. 대부분은 무해하다(`C_Item.IsItemBindToAccount`, `C_Reputation.IsAccountWideReputation` 같은 불리언, 종족 이름 등). **낱말 일치만으로는 진짜 위험과 오탐을 가를 수 없어** 필드 단위 `ident_class`(§4.3)와 검수가 필요하다 `[관찰]`.

**(b) 거부인데 안전해 보이는 것**

| 이름 | 현재 이유 | 비고 |
|---|---|---|
| `Should*` 58개(`C_ActionBar.ShouldShowKeyring`, `C_Bank.ShouldUsePlayerBagsInBank`) | `name_pattern` | 불리언 설정 조회 |
| `Are*` 31개 중 비사회 항목(`AreClassRolesSoftSuggestions`) | `name_pattern` | 불리언 |
| `C_Bank.FetchNumPurchasedBankTabs`, `FetchMaxNumBankTabs` 등 `Fetch*` 10개 | `name_pattern` | 읽기 동사 |
| `C_Container.PlayerHasHearthstone`, `C_CurrencyInfo.PlayerHasMaxQuantity`, `C_Spell.SpellHasRange`, `C_Item.ItemHasRange`, `C_SpellBook.ContainsAnyDisenchantSpell` | `name_pattern` | 읽기 |
| `C_Container.CalculateTotalNumberOfFreeBagSlots`, `C_DateAndTime.CompareCalendarTime`, `C_LevelSquish.ConvertPlayerLevel`, `C_Intl.CompareStrings`, `C_ColorUtil.Convert*` | `name_pattern` | 순수 계산 |
| `UnitFactionGroup` | `guid_or_player` | 인자 이름 `unitName`이 R10 낱말에 걸림. `Unit*`는 이미 `player`/`pet`만 허용하므로 중복 거부 |
| `C_PlayerInfo.GetClass`, `GetRace`, `GetSex` | `guid_or_player` | `PlayerLocation` 테이블 인자(R8이 어차피 거부)이므로 사전에서는 "인자 타입 불가"로 설명 |
| `C_Item.GetItemIDByGUID`, `C_PetJournal.GetOwnedPetIDs`, `C_HousingLayout.IsBaseRoom` | `guid_or_player` | 아이템·펫·방 GUID. 플레이어 GUID와 구분되지 않아 타입 `WOWGUID` 한 가지로 묶인 결과 |
| `C_Housing.GetUIMapIDForNeighborhood`, `GetAutoDeclineGuildInvites` | `ident_name` | 지도 번호·설정 값. 낱말 부분 문자열 오탐 |
| `C_PlayerChoice.GetCurrentPlayerChoiceInfo`, `C_GamePad.GetConfig` | `identity_field` | 필드명 `player`·`target`이 UI 용어 |
| `GetQuestLogLeaderBoard`, `GetInspectSpecialization` | `ident_name`(`Leader`, `Inspect`) | 별도 브랜치가 정확 일치 예외로 처리 중 |

`name_pattern` 1769개 중 반환값이 있고 읽기 동사(`Should/Are/Fetch/Calculate/Compare/Contains/Convert/Check/Player/Spell/Item/Target`)로 시작하는 것은 152개, 사회·통신 네임스페이스를 뺀 128개가 후보다 `[관찰]`. 나머지 1195개는 반환값이 없는 쓰기·행동 함수가 압도적이므로 거부가 맞다.

**(c) 카탈로그에 없는데 현재 `ok:uncataloged`로 통과하는 것**

- 갓존슨 설치본 읽기 전용 대조(`api_catalog.py coverage --godjohnson`): 호출 API 267개 중 카탈로그에 245개(91.8%), 없는 것 22개 `[관찰]`. 그중 이름 규칙상 통과하는 것은 12개: `IsInRaid`, `IsInGroup`, `IsModifiedClick`, `GetBindingKey`, `GetConvertedKeyOrButton`, `GetActionBarToggles`, `GetAuraDataByIndex`, `GetNumAuctionItems`(이름상 숫자 반환 `[추정]`), `C_TradeSkillUI.GetAllRecipeIDs`, `C_CombatLog.GetCurrentEntryInfo`, `C_QuestLog.GetQuestLink`, `C_Seasons.GetActiveSeason`. 이 스캔의 정규식은 `Get/Is/Has/Unit` 전역과 `C_` 호출만 본다.
- 포에버 전역 목록(§3.3)에서 카탈로그에 없는 1863개를 현재 규칙에 넣으면 허용 906, `name_pattern` 거부 832, 차단 접두 97, `ident_name` 26, 금지 경로 2다. 같은 검사를 위키 기준 카탈로그 밖 허용 909개에 하면 이름 위험 낱말(Name, Guid, Friend, Mail, Chat, Party, Raid, Trade, Loot, Account, Store, Macro, Binding 등)이 들어간 것이 179개다 `[관찰]`. 표본: `CancelSpellByName`, `CancelUnitBuff`, `CancelDuel`, `CancelMasterLootRoll`, `CancelTradeAccept`, `CancelShapeshiftForm`(`Cancel*` 쓰기 12개), `CanGuildInvite`, `CanSignPetition`, `C_PetJournal.FindPetIDByName`, `C_Garrison.GetFollowerName`, `C_WoWLabsMatchmaking.GetPartyInviteByIndex`, `C_WoWLabsMatchmaking.IsPartyLeader`, `C_AccountServices.GetPreferredPlaySettings`, `C_BlackMarket.GetItemInfoByIndex`, `GetPersonalRatedInfo`, `GetRatedBattleGroundInfo`.

### 3.3 카탈로그 밖 규모와 정보원 비교

포에버(빌드 1.60.1)에서 어떤 함수가 실제로 존재하는지는 `[미검증]`이다. 존재 판정에 쓸 수 있는 정보원은 세 가지이고 서로 다르다.

| 정보원 | 규모 | 신뢰도 | 라이선스 | 조회 방식 |
|---|---|---|---|---|
| (1) Blizzard 생성 문서 `Gethe/wow-ui-source@forever` `Blizzard_APIDocumentationGenerated` | 함수 5147(전역 735 + `C_*`) | 높음: 클라이언트와 함께 배포되는 문서. 단 **문서에 없는 함수가 있고 문서 항목이 실제로는 비어 있을 수 있음** `[미검증]`. 인자·반환·플래그를 기계가 읽을 수 있는 유일한 원천 | 미러 저장소의 라이선스 `[미검증]`(현재 `NOTICE`가 Blizzard UI 소스 취급을 정함, 사전에도 같은 정책 적용) | `gh api`, 643개 파일, 이미 구현 |
| (2) `Ketho/BlizzardInterfaceResources@forever` `Resources/GlobalAPI.lua` | 전역 함수 6906 + Lua 표준 188 | 중간: 클라이언트 `_G`와 문서에서 뽑은 목록으로 보이나 생성 방식은 `[미검증]`. **전역 별칭이 빠진 사례가 있다**: `GetCVar`, `GetItemInfo`(우리 애드온이 쓰는 전역)가 목록에 없음 `[관찰]`. 포함: `GetQuestLogLeaderBoard`, `UnitName`, `C_QuestLog.GetInfo`. 불포함: `GetSpellInfo`, `GetQuestLogTitle`, `GetNumQuestLogEntries`, `GetContainerItemInfo` | 저장소 라이선스 표기 없음(`license: null`) `[관찰]`. 이름 목록(사실 정보)만 쓰고 사본은 repo에 넣지 않는 것을 권고 | `gh api` 파일 1개(240KB), sha 고정 가능. sha `bac27281…`(2026-11-30) |
| (3) warcraft.wiki.gg `World of Warcraft API/Classic`(버전 호환 표, WowDoc가 생성) | 함수 7770개, 포에버 열 7094 `[인용]` | 중간: 열 순서는 페이지 머리말에서 읽음(Midnight, Forever, MoP, BCC, Era). 포에버 비트를 `0x2`로 해석했고, Ketho 포에버 목록 6906개가 **전부** 이 비트가 켜져 있어 해석과 일치한다 `[관찰]`. 문서화 여부가 아니라 "그 버전에 있음"의 의미인지 `[미검증]` | CC BY-SA 4.0 `[인용]`(`siteinfo`), robots는 `ai-train=no, use=reference, search=yes`. 이용 방식은 NOTICE에서 정함(§7-5) | MediaWiki API/`action=raw` 1개 페이지(560KB, 한 번에 가져옴). 함수별 페이지 수천 개를 순회하는 방식은 쓰지 않는다 |
| (4) 실제 클라이언트 `_G` 열거 | 정답 | 가장 높음 | 해당 없음 | **RPC로는 불가**(`_G`는 `FORBIDDEN_PARTS`). 별도 읽기 전용 "census" 동사를 애드온에 추가하면 이름만 모을 수 있다(§4.9). 사용자가 로그인한 상태에서 한 번 실행해야 함 `[미검증]` |

교차 `[관찰]`: 카탈로그 5147 중 Ketho 포에버 목록에 5043(97.9%), 위키 포에버 비트에 5072(98.5%)가 있다(카탈로그 밖 75~104개는 클라이언트에 없거나 믹스인 메서드로 보이며 `[추정]`). **Ketho 포에버 목록 6906개(점 포함 `C_*` 형식 4926, 전역 1980) 중 카탈로그에 있는 것은 5043개(73.0%)**, 없는 것은 1863개다. 위키 포에버 비트 7094 중 카탈로그 밖은 2022개(전역 1416, `C_*` 606)로 규모가 비슷하다. 위키 기준 카탈로그 밖 `C_*`의 대부분은 `C_Garrison` 187, `C_TradeSkillUI` 57, `C_PetJournal` 55, `C_PetBattles` 51, `C_LFGList` 36, `C_ToyBox` 26 등 이전 확장 기능 네임스페이스다.

사용자가 든 예시의 존재 여부: Ketho 포에버 목록에서 `GetQuestLogLeaderBoard` 있음, `GetSpellInfo`·`GetItemInfo`·`GetQuestLogTitle` 없음. 그러나 `GetItemInfo`가 우리 애드온 코드(폴백 경로)에 쓰이고 `GetCVar`가 목록에 없는 점으로 **목록이 클라이언트 `_G`와 일치한다고 단정할 수 없다** `[관찰]`. 애드온 소스에서 호출 이름 159개를 뽑으면 112개가 Ketho 포에버 목록에, 93개가 카탈로그에 있고, 목록에 없는 실제 API는 25개 안팎(`GetFactionInfo`, `GetNumFactions`, `GetSpellInfo`, `GetQuestLogTitle`, `GetNumQuestLogEntries`, `GetSkillLineInfo`, `GetSpellBookItemInfo`, `GetSpellTexture`, `GetItemInfo`, `GetUnspentTalentPoints` 등. 우리 코드에서는 모두 `fexists` 폴백 뒤에 있음)다 `[관찰]`.

**정보원 조합 권고**: 존재·이름 전수 = (2) Ketho 포에버 ∪ (1) 문서 ∪ (3) 위키 포에버 비트(교차 표시), 서명·타입 = (1), 문서 없는 함수의 서명·설명 = 필요한 항목만 (3)의 함수별 페이지(§4.8, 허용 후보 약 900개를 50개 단위 `Special:Export`로 약 20회, 요청 간 2초 이상), 최종 존재 확인 = (4) census.

### 3.4 실제 사용된 호출 `[관찰]`

- `data/ask/queries.jsonl` 75건 중 RPC를 쓴 질문은 7건(9.3%). 도구 호출은 `wow_batch` 6회, `wow_call` 1회, 질문당 `rpc_n`은 1, 3, 4.
- **호출한 API 이름은 어디에도 저장되지 않는다**(`queries.jsonl`에는 건수만, 이름은 프로필 캐시 키 `api:<api>:<args해시>`에만 있으며 프로필 내용은 읽지 않았다). 따라서 "모델이 실제로 쓰던 호출이 막히는가"는 지금 측정할 수 없다.
- 프롬프트와 평가 코드가 이름으로 언급하는 API는 모두 허용: `C_QuestLog.GetQuestsOnMap`, `GetNextWaypoint`, `GetNextWaypointForMap`, `GetNextWaypointText`, `GetQuestObjectives`, `GetMapForQuestPOIs`, `GetLogIndexForQuestID`, `IsOnMap`, `C_Map.GetMapInfo`, `GetBestMapForUnit`, `C_SuperTrack.GetSuperTrackedQuestID`(11개).
- 따라서 **1단계는 호출 이름만(인자 없이) 빈도로 남기는 로그를 추가**하는 것이다(§5, P0). 이전 사용량 없이 default-deny로 가면 막힌 호출을 모른 채 기능이 줄 수 있다.

### 3.5 서비스·애드온 불일치 감사 (L2 요청 경로 중심)

사용자 지시에 따라 비교 대상은 "서비스가 요청 경로에서 `is_allowed(full, entry, args)`를 부르는 것"(`game_mcp.py` 155, 199행)과 "애드온 `A.RpcAllowed(full, args, n)`"이다. 애드온 내부 사용(L1)은 비교 대상이 아니다.

**차이 시험 1(카탈로그 항목 없음)** `[관찰]`: `D:/tmp-rpc-dict/diff_fuzz.py`가 lupa로 `Rpc.lua`+`RpcDeny.lua`를 읽어, 카탈로그 5147 + 위키 7770 + 비정상 이름 16개(`_G.x`, `a.b.c`, `Get Foo`, `GetÅ`, `C_Map.pcall` 등)의 합집합 **7857개 이름 × 인자 10종**(없음, `[]`, `["player"]`, `["target"]`, `["Dalaran"]`, `[1]`, `["accountName"]`, `["uiScale"]`, `["party1"]`, `["Player-1-ABC"]`) = 78,570건에서 `is_allowed(name, None, args)`(R10 대체는 `RPC_DENY` 목록으로 맞춤)와 `RpcAllowed`의 `(허용, reason)`이 **전부 일치**했다. 생성 상수도 같다(`RPC_DENY_IDENT` 15 = `api_deny_ident.json` 15, `RPC_DENY` 119 = `deny_extra.json` 119).

**차이 시험 2(서비스 실제 경로, 카탈로그 항목 포함)** `[관찰]`: `diff_fuzz2.py`가 현재 코드로 `guidOrPlayer`/`identityFields` 플래그를 다시 계산한 카탈로그 5147개 항목 × 위 인자 10종 = 51,470건에서 `is_allowed(full, entry, args)`와 `RpcAllowed`를 비교했다. 서비스 허용 & 애드온 거부 0건, 서비스 거부 & 애드온 허용 428건(카탈로그 전용 규칙 R6 `restricted`, R7 `environment`, R9b가 서비스에만 있어서 생김. 의도된 비대칭).

**기존 시험의 범위**: `run_tests.py`는 벡터 180개 이상(CASES 95 + BLOCK_EXAMPLES 63 + IDENT_REPRO 19 + RULE_VECTORS + 생성 목록 표본 약 12개)를 대조한다. 위 대량 차이 시험은 기존 시험에 없다.

**분기가 생길 수 있는 곳**

| # | 곳 | 설명 |
|---|---|---|
| 1 | 카탈로그 항목 규칙 R6, R7, R9b | 서비스만 검사. 애드온은 `restricted`/`SecureOnly` 함수를 호출 시도하면 클라이언트 오류(`error`)로 끝난다. 서비스 우회 경로가 없으므로 노출은 서비스 검사에 달려 있다(API_RULES.md 명시) |
| 2 | R10 vs `RPC_DENY` | 애드온은 카탈로그 빌드가 만든 목록 사본. 카탈로그를 다시 빌드하고 `gen_rpc_deny.py`를 돌리지 않으면 서비스(플래그)와 애드온(목록)이 달라진다. 현재 `--check` 옵션은 있으나 CI에 연결되어 있는지 `[미검증]` |
| 3 | 저장된 카탈로그의 규칙 버전 | 서비스는 `catalog.json`의 저장된 `allowed`/`reason`을 `search`에서 쓰고(`search`는 `e["allowed"]`로 거름) `is_allowed`는 재계산한다. 저장 값과 재계산 값이 141개 다르다 `[관찰]`: 검색에 나온 함수를 호출하면 거부될 수 있다 |
| 4 | `ok` vs `ok:uncataloged` | reason 문자열이 다르다. 같은 허용이지만 로그 비교 시 혼동 |
| 5 | 문자열 길이 | Python `len`(문자), Lua `A.Utf8Len`. 시험 벡터에 80자 경계가 있는지 `[미검증]` |
| 6 | 규칙 변경 반영 순서 | 주석과 `API_RULES.md`가 "표, 파이썬, 애드온을 함께 고친다"를 사람에게 맡김. 이번 사전은 이 수동 동기화를 생성 단일 원천으로 대체한다 |

### 3.6 `pid`(캐릭터 구분 키)의 현재 상태 `[관찰]`

`A.Pid()`는 `UnitGUID("player")`에 **32비트 FNV-1a(솔트 없음)** 를 적용한 8자리 16진이다(`State/State.lua`). 서비스 쪽 프로필 폴더 이름으로 쓰인다. 32비트라 충돌이 약 6만 개 캐릭터 규모에서 현실적이고, 솔트가 없어 GUID 공간(서버 번호 + 순번)을 전수 대입하면 역추적할 수 있다 `[추정]`. 현재는 이 값이 PC 밖으로 나가지 않으므로 문제 없으나, "해시 처리 후 전달 허용"을 확정하면 §4.4의 솔트 HMAC으로 교체해야 한다.

## 4. 설계

### 4.1 위협 모델: 두 계층

| 계층 | 호출 주체 | 데이터 경로 | 막을 것 | 허용 폭 |
|---|---|---|---|---|
| **L1 애드온 내부** | 애드온 코드(`dev/WowfAsk/**`)가 자기 로직으로 호출 | 게임 프로세스 안 → (변환 후) 로그 프레임·SavedVariables → 서비스 | 원본 식별자가 로그·서비스 DB로 새는 것. 게임 클라이언트가 막는 함수(restricted, 전투 중 보호 함수) 호출 | 넓음. 읽기 전용 + 필요에 따른 동작 |
| **L2 서비스 요청(RPC)** | 모델이 `wow_call`/`wow_batch`로 요청 | 모델 → 서비스 → 슬롯 → 애드온 실행 → 결과 → **모델 입력** | 모델 API로 나가는 모든 것: 식별자, 사회·통신, 계정·결제, 쓰기, 비용 | 엄격. 사전에 `allow`로 명시된 것만 |

원칙:

1. L1은 "호출해도 PC 밖으로 나가지 않는다"는 전제 위에 있으므로 **호출 자체는 거의 막지 않는다.** 막는 것은 (i) 클라이언트가 거부하는 호출(`blocked_client`), (ii) 정책상 쓰지 않기로 한 동작(`avoid`: 쓰기·행동)뿐이다. 식별 데이터는 **호출이 아니라 방출(emit) 시점**에 필드 단위 변환으로 막는다.
2. L1 데이터가 서비스로 가는 순간부터 L2의 정책이 아니라 `xform_l1`이 적용된다(서비스는 받은 값을 DB에 쌓고, 모델 입력은 L2/프롬프트 단계가 따로 거른다).
3. L2는 L1과 독립이다. **L1이 어떤 API를 써서 얻은 값이 서비스 DB에 있어도 모델이 같은 API를 직접 부를 수 있다는 뜻이 아니다.** 반대로 L2 allow는 L1 allow를 함의하지 않아도 된다(실제로는 L2 allow ⊂ L1 ok).
4. 사전 판정은 항목마다 L1과 L2를 각각 갖는다. 서비스와 애드온은 같은 생성 산출물을 읽는다(§4.7).

### 4.2 규칙 체계와 번호

**원칙**: (i) 모든 판정은 규칙 하나로 설명한다(`rule_id`). (ii) 같은 입력은 같은 결과(분류는 빌드 때 한 번, 런타임은 조회뿐). (iii) 규칙은 번호 순서(우선순위)로 평가하고 처음 걸린 규칙이 판정과 이유 코드를 정한다. 나중 규칙에 또 걸리는 것은 `also_rules`에 기록만 한다. (iv) 거부 규칙이 허용 규칙보다 앞선다. (v) 예외는 규칙이 아니라 **항목별 오버라이드**(`overrides.json`, 근거·검수자·날짜 필수)로만 둔다.

**분류 규칙(빌드 때, 결정적 분류기)** — 번호 `C`. 입력은 서명, 플래그, 필드 구조, CamelCase 낱말 분해(낱말 경계가 있는 일치, `Cancel`은 `Can`이 아니라 `Cancel` 한 낱말).

| 번호 | 조건 | L2 판정 | L1 판정 | 이유 코드 |
|---|---|---|---|---|
| C01 | 문서 `HasRestrictions`, `Environment`가 `All`/`Client`가 아님, 금지 경로(`_G`, `loadstring` 등), 형식 위반 | deny | `blocked_client`(제한 함수) 또는 `avoid` | `secure`, `format`, `forbidden_path` |
| C02 | 사회·통신 네임스페이스·접두(현 `BLOCK_PREFIXES`에서 이관: 친구, 길드, 우편, 채팅, 경매, 거래, 커뮤니티, 일정, 파티, PvP, 음성, 신고, 해설자 등) | deny | `ok_xform`(반환 이름·내용은 `forbid`) | `social` |
| C03 | 계정·결제·상점·보안(`Account*`, `C_CatalogShop`, `C_AccountStore`, `C_StorePublic`, `C_WowToken*`, `C_SecureTransfer`, 계정 잠금 등) | deny | `ok`(불리언·수치) 또는 `ok_xform` | `account_pay` |
| C04 | 반환 필드 중 `ident_class`가 `other_name`, `guid_other`, `char_name_self`, `account`, `realm`, `free_text_unknown`인 것이 있고, 최상위 반환이 그 필드이거나 필드 단위로 `drop`할 수 없음 | deny | `ok_xform` | `identity` |
| C05 | 같은 조건이지만 문제 필드가 구조체 하위 필드로 `drop` 가능 | `allow_if`(결과 정책 `drop: [경로…]`) | `ok_xform` | `identity_droppable` |
| C06 | 쓰기·행동 동사 낱말(`Set`, `Cancel`, `Use`, `Cast`, `Accept`, `Decline`, `Abandon`, `Pickup`, `Toggle`, `Switch`, `Invite`, `Send`, `Join`, `Leave`, `Purchase`, `Delete` 등 사전 `verbs.json`의 `write` 분류) | deny | `avoid`(오버라이드로 허용: `C_Timer.After`, `RequestLoad*` 등) | `write` |
| C07 | 서버 요청·비동기 부수효과(`Request*`, 반환 없는 `Get*`, 이벤트로 결과가 오는 조회) | deny (예외: `RequestLoad*` 4개를 오버라이드로 `allow`, 인자 숫자 하나) | `ok` | `server_request` |
| C08 | 장치·환경 정보(`C_AddOns`, `C_VideoOptions`, `C_MacOptions`, `C_GamePad`, `GetFonts`, 키 바인딩 등) | deny | `ok` | `device` |
| C09 | 비용 큼(반환 목록이 크거나 전체 순회: `GetAll*`, 카탈로그 전체 덤프) | deny 또는 `allow_if`(결과 크기 상한) | `ok` | `bulk` |
| C10 | 문서 없음(Blizzard 문서에 서명이 없음) | deny(`undocumented`), 검수로 오버라이드하면 허용 | `ok` | `undocumented` |
| C11 | 읽기 동사(`verbs.json`의 `read`: Get, Is, Has, Can, Does, Num, Count, Find, Lookup, Should, Are, Fetch, Calculate, Compare, Contains, Convert …) + 비식별 반환 + 문서 있음 | **허용 후보**(`candidate`) → 검수 통과 시 `allow` | `ok` | `read_only` |
| C12 | 어느 규칙에도 안 걸림, 낱말이 `verbs.json`에 없음 | deny(`unknown_verb`) | `ok` | `unknown_verb` |

`candidate`는 §4.8 검수를 통과해야 `allow`가 된다. 검수가 없거나 모호하면 `deny:ambiguous`다.

**실행 규칙(런타임, 서비스와 애드온 양쪽이 같은 작은 코드)** — 번호 `X`. 사전 조회가 핵심이라 지금의 R1~R10b 중 이름·식별 규칙은 전부 빌드 때로 이동한다.

| 번호 | 규칙 | 거부 reason |
|---|---|---|
| X01 | 이름 형식 `^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)?$` | `format` |
| X02 | 금지 경로 조각(`_G`, `loadstring`, `load`, `RunScript`, `getfenv`, `setfenv`, `rawget`, `rawset`, `getmetatable`, `setmetatable`, `pcall`, `xpcall`, `securecall`, `hooksecurefunc`, `dofile`, `require`) | `forbidden_path` |
| X03 | 사전 조회: 이름이 L2 사전에 없으면 거부 (**default-deny**) | `not_in_dict` |
| X04 | 판정이 `allow`/`allow_if`가 아니면 거부. 서비스는 사전의 `rule_id:reason_code`를 reason으로 돌려준다. 애드온 표가 허용 항목만 가지면(§4.7) 애드온 reason은 `not_in_dict` 하나다 | `dict:<rule_id>:<code>` (서비스) |
| X05 | 인자 형식(현 R8: nil, 불리언, 유한 숫자, 80자 이하 문자열, 숫자 배열 20개 이하) | `arg_*:<i>` |
| X06 | 유닛 인자: 유닛 자리는 `player`/`pet`만(현 R9a/b/c의 절차를 사전의 인자 `role`로 일반화), 문자열 전체가 다른 유닛 토큰이면 거부(R9c 유지) | `other_unit:<i>` |
| X07 | 조건부 허용 `cond_json`: 인자 허용 집합(`cvar_allow`), 숫자 범위, 인자 개수 | `cond:<code>:<i>` |
| X08 | 결과 정책: `drop` 경로를 삭제하고 크기 상한 적용 | (거부 아님. 필드 제거 기록 `dropped=n`) |

현재 규칙과의 대응: R1→X01, R2→X02, R3·R4·R5·R5b·R10→C02, C04, C06, C11 등 분류, R5c→X07(`GetCVar*`는 `cond: cvar_allow`), R10b→C04/C05, R6/R7→C01, R8→X05, R9→X06. 이름 목록·낱말 규칙은 런타임에서 사라지므로 **서비스와 애드온의 이중 구현은 X01~X08(수십 줄)만 남는다.**

### 4.3 스키마 초안 (SQLite, `tools/wowf_db` 스타일)

기존 `build.py`의 `SCHEMA` 스타일(문자열 `executescript`, `meta(key,value)`, `sources` 표, 색인 별도 선언)을 따른다. 새 모듈 `tools/wowf_db/apidict.py`가 `build.py`에 `--apidict` 단계로 붙는다(다른 모듈 `leatrix.py`, `wowsims.py`, `foreverdb.py`와 같은 방식, 고정 sha는 `SOURCES.lock.json`에 추가). 로컬 DB(`data/db/local.sqlite`)는 생성물이라 커밋하지 않는다.

```sql
CREATE TABLE api_sources(source_id TEXT PRIMARY KEY, kind TEXT, url TEXT, ref TEXT, sha TEXT, license TEXT,
                         accessed TEXT, n_items INTEGER, note TEXT);
CREATE TABLE api_functions(
  full TEXT PRIMARY KEY, ns TEXT, name TEXT, kind TEXT,            -- namespaced | global
  in_blizz_doc INTEGER, in_ketho INTEGER, in_wiki_forever INTEGER, -- 출처별 존재
  doc_text TEXT, purpose_ko TEXT, category TEXT,                    -- 용도(검수가 채움)
  ttl_class TEXT, flags_json TEXT,                                  -- restricted, environment, secret* 등
  census_seen INTEGER);                                             -- 클라이언트 census에서 관찰(없으면 NULL)
CREATE TABLE api_args(full TEXT NOT NULL, pos INTEGER NOT NULL, name TEXT, type TEXT, nilable INTEGER,
                      role TEXT, PRIMARY KEY(full, pos));          -- role: unit|guid|id|string|number|bool|table|cvar
CREATE TABLE api_returns(full TEXT NOT NULL, path TEXT NOT NULL, type TEXT, ident_class TEXT,
                         xform_l1 TEXT, xform_l2 TEXT, PRIMARY KEY(full, path));
-- ident_class: none|self_attr|char_name_self|guid_self|account|other_name|guid_other|realm|free_text|free_text_unknown
-- xform_l1: pass|hash|drop|forbid     xform_l2: pass|drop
CREATE TABLE api_rules(rule_id TEXT PRIMARY KEY, layer TEXT, kind TEXT, priority INTEGER, title TEXT,
                       description TEXT, reason_code TEXT, params_json TEXT);
CREATE TABLE api_decisions(
  full TEXT NOT NULL, layer TEXT NOT NULL,                          -- L1 | L2
  verdict TEXT, rule_id TEXT, reason_code TEXT, also_rules TEXT,
  cond_json TEXT, drop_json TEXT,                                   -- 조건부 허용·결과 필드 삭제 경로
  review_state TEXT, reviewer TEXT, confidence REAL, evidence TEXT, -- review_state: auto|llm|human|override|unreviewed
  PRIMARY KEY(full, layer));
-- L1 verdict: ok|ok_xform|blocked_client|avoid     L2 verdict: allow|allow_if|deny
CREATE TABLE api_impl(full TEXT PRIMARY KEY, l1_state TEXT, addon_files TEXT, since_dict TEXT, note TEXT);
-- l1_state: unused|planned|implemented|deprecated  (애드온 코드가 이 API를 쓰는지)
CREATE TABLE api_review_log(full TEXT, run_id TEXT, reviewer TEXT, model TEXT, input_hash TEXT,
                            verdict TEXT, category TEXT, identity_risk TEXT, purpose TEXT, reason TEXT, confidence REAL);
CREATE INDEX api_functions_ns ON api_functions(ns);
CREATE INDEX api_decisions_verdict ON api_decisions(layer, verdict);
CREATE INDEX api_review_full ON api_review_log(full);
```

`meta`에는 `dict_version`(예 `2026.12.1`), `dict_hash`(생성 산출물의 정규화 해시), `rules_version`, 각 원천 sha를 둔다.

**표와 커밋 파일의 역할 분리**

| 종류 | 위치 | 커밋 | 내용 |
|---|---|---|---|
| 규칙·동사 사전 | `tools/wowf_ask/api_dict/rules.json`, `verbs.json` | 예 | 사람이 쓰는 규칙(§4.2)과 낱말 분류 |
| **검수 결과** | `tools/wowf_ask/api_dict/review/<ns 또는 g>.json` | 예 | LLM·사람 판정(함수별 `purpose`, `category`, `identity_risk`, `verdict`, `reviewer`, `input_hash`). 생성물이 아니라 검증된 결과 |
| 오버라이드 | `tools/wowf_ask/api_dict/overrides.json` | 예 | 항목별 예외·조건·`xform`·L1 구현 상태. 근거 필수 |
| 원천 사본·카탈로그 | `data/ask/api/` | 아니오 | 지금과 같음(고정 sha로 재생성) |
| DB | `data/db/local.sqlite` | 아니오 | 위 표 전체 |
| **서비스 산출물** | `tools/wowf_ask/api_dict.json`(JSON, 이름 → `[verdict, rule, reason, cond, drop]`) | 예(생성물이지만 서비스·애드온 일치 시험을 위해) | `gen_api_dict.py --check`로 신선도 검증 |
| **애드온 산출물** | `dev/WowfAsk/Query/ApiDict.lua` | 예 | 아래 4.7 |

생성물을 커밋하는 이유: 지금의 `RpcDeny.lua`, `api_deny_ident.json`과 같다. 데이터(`data/`)가 없는 새 환경에서도 테스트가 돈다. 검수 결과는 원천(`rules` + `review` + `overrides` + 고정 sha된 문서)에서 결정적으로 합성되므로 생성물은 재현 가능하다.

### 4.4 서비스 전달 시 변환(identity transform)과 해시 규칙

**필드 단위 열 `xform_l1`**(애드온이 값을 로그 프레임·SavedVariables로 내보낼 때 적용). `api_returns`의 `path`는 반환 위치(`2`, `info.name`, `members[].name`)다.

| 값 | 의미 | 허용되는 `ident_class` |
|---|---|---|
| `pass` | 그대로 전달 | `none`, `self_attr`(자기 캐릭터 레벨·직업·종족 등), 비식별 `free_text` |
| `hash` | 솔트 HMAC 구분 키로 변환해 전달(원본은 전송·저장 금지). **DB 구분 키 용도로만** | `guid_self`, `account` |
| `drop` | 필드를 보내지 않음 | 모든 식별 클래스 |
| `forbid` | 애드온 코드가 이 값을 읽어 전송 경로에 넣는 것 자체를 금지(코드 검사 대상) | `other_name`, `guid_other`, `char_name_self`, `realm`, 사회·통신 내용 |

`char_name_self`(자기 캐릭터 이름)는 `hash`가 아니라 `drop`/`forbid`다. 이름은 DB 구분이 필요하면 `guid_self`의 해시를 쓰면 되고, 이름은 사용자에게 보여 줄 때만 로컬 애드온 UI에서 쓴다. **이름 문자열은 어떤 형태로도 모델 입력에 들어가지 않는다.** `xform_l2`는 모델 결과용이며 `pass`/`drop`만 있다(해시는 모델에 주지 않는다).

**해시 규칙(`ck`: 캐릭터 구분 키, 도메인 `char`)**

| 항목 | 규칙 |
|---|---|
| 입력 | `UnitGUID("player")` 문자열 그대로(예 `Player-<서버>-<16진>`). 이름은 쓰지 않는다(개명·이전으로 바뀜). 도메인 접두를 넣어 키 용도 간 값이 겹치지 않게 한다 |
| 함수 | `HMAC-SHA256(pc_salt, "wowf-id|v1|" + domain + "|" + raw)`의 앞 12바이트를 소문자 base32(20자) + 도메인 한 글자 접두(`c_`, `a_`). 96비트라 충돌은 현실적으로 없다 |
| 솔트 `pc_salt` | 서비스가 최초 실행 때 `secrets.token_bytes(32)`로 생성(`data/ask/` 아래, 커밋 금지), 핸드셰이크(§4.5)로 애드온에 한 번 전달하고 애드온은 `WowfAskDB`(SavedVariables)에 저장. **솔트는 PC 밖으로 나가지 않고 로그 프레임에도 싣지 않는다.** 사용자가 `--rotate-salt`로 교체할 수 있고 교체하면 모든 구분 키가 바뀐다(연속성 끊김, 문서화) |
| 재현성 | 같은 PC·같은 솔트·같은 GUID → 같은 키(결정적). 다른 PC는 다른 솔트라 키가 다르다 |
| 역추적 불가 | GUID 공간(서버 번호 × 순번)은 작아 **솔트 없는 해시는 전수 대입으로 복원된다**(현 `pid` FNV-1a 32비트가 그렇다 §3.6). 솔트가 비밀이면 HMAC은 복원할 수 없다 `[추정, 표준 성질]`. 솔트가 해시와 함께 유출되면 대입이 가능하므로 솔트 비유출이 안전의 전제다 |
| 계정 키 `ak` | 계정 식별 API 없이도 구분 가능: **계정 단위 SavedVariables(`WowfAskDB`는 `WTF/Account/<계정>/SavedVariables`에 저장됨 `[인용: docs/04-wtf-savedvariables.md 계정 공용 SavedVariables]`)에 첫 로드 때 난수 `acct_nonce`를 만들어 저장**한다. 같은 계정의 캐릭터는 같은 파일을 보므로 같은 `acct_nonce`를 얻는다. 해시할 원본 식별자가 없고 API도 필요 없다. 계정 이름·BattleTag·이메일은 어떤 경로로도 읽지 않는다 |
| 계정 키 한계 | SavedVariables를 삭제·이전하면 키가 바뀐다 `[미검증: 계정 폴더 이동 시 동작]`. 안정성이 더 필요하면 서비스가 `acct_nonce`를 DB에 저장해 두었다가 재설치 때 되돌려 보낸다(핸드셰이크 필드 `an`) |
| 구현 | WoW Lua 5.1에는 SHA-256이 내장되어 있지 않다 `[미검증]`. `bit` 라이브러리로 순수 Lua 구현(약 100줄)을 `Core/Hash.lua`에 두고 서비스 Python `hmac`과의 일치를 대조 시험한다. 호출은 로그인·`HELLO` 때 1회이고 캐릭터당 값이 하나라 성능 영향은 작다 `[추정, 인게임 측정 필요]` |
| 기존 `pid` | 호환을 위해 병행한다. 새 필드 `ck`를 `HELLO`·`Q`·`STATE`에 추가하고, 서비스가 `pid`→`ck` 매핑을 한 번 만든 뒤 `pid`를 제거한다(P6) |

**사용자 확인 `[§7-1]`**: 해시 처리한 구분 키가 서비스 DB·프로필로 전달되는 것을 허용하는가. 현재 해석은 허용이다.

### 4.5 사전 상태 핸드셰이크와 애드온 분기

사전은 빌드 산출물이므로 런타임에 내려받지 않는다. 서비스와 애드온은 **같은 `dict_version`/`dict_hash`를 서로 알려 주고** 분기한다.

| 단계 | 방향 | 내용 |
|---|---|---|
| H1 | 애드온 → 서비스 `HELLO` | 기존 `build, slots, ver, t_epoch`에 `dv`(사전 버전), `dh`(사전 해시 앞 16자) 추가. 사전이 없는 구버전은 이 필드가 없다 |
| H2 | 서비스 판정 | `dh`가 서비스 사전과 같음 → `sync`. 다르고 `dv`가 더 낮음 → `addon_old`. 더 높음 → `addon_new`. 필드 없음 → `legacy` |
| H3 | 서비스 → 애드온 슬롯(`status="dict"`) | `mode`(`enforce`/`shadow`/`legacy`), 서비스 `dv`, 필요하면 `pc_salt`(최초 1회), `an`(계정 난수 복구) |
| H4 | 모드별 동작 | `sync`/`enforce`: L2는 사전만 사용. `addon_old`/`legacy`: 서비스가 **L2를 구규칙(`is_allowed`)과 사전의 교집합**으로 요청한다(한쪽이라도 거부면 거부). `addon_new`: 서비스는 자기 사전에 없는 이름을 거부(default-deny가 이미 보장). `shadow`: 사전 판정과 구규칙을 둘 다 계산해 불일치를 로그에 남기고 구규칙으로 실행 |

**애드온의 분기 방식(코드 구현 때)**: 사전 항목에는 `api_impl.l1_state`가 있다. 애드온 코드가 새 API를 쓰려면 (1) 사전 오버라이드에 L1 항목과 필드 `xform`을 추가하고 (2) 생성 시험이 통과해야 한다. 코드 검사 시험(§4.8-f)이 `dev/WowfAsk/**`의 호출 이름을 뽑아 사전의 L1 판정이 `ok`/`ok_xform`인지, `ok_xform` 항목이 `A.Xform` 경유인지 확인한다. 런타임 분기는 `ApiDict.l1[full]`(상태 코드 1글자)로 한다: `blocked_client`면 호출을 생략하고 폴백을 쓴다(지금의 `fexists` 폴백과 같은 역할을 사전이 설명). 사전 미적용 구버전 애드온은 `legacy`로 취급하고 L2 교집합 규칙을 쓴다.

핸드셰이크 필드 추가는 계약 `docs/11-mvp-contract.md`에 새 절(번호 `[미정]`)로 쓴다. `HELLO` 추가 필드는 구버전 서비스가 무시하므로 하위 호환된다 `[추정]`.

### 4.6 default-deny와 default-allow-by-prefix 비교

| 항목 | default-allow-by-prefix(현재) | **default-deny + 사전** |
|---|---|---|
| 신규·미문서 함수(포에버 패치) | 이름만 맞으면 통과. 지금도 카탈로그 밖 906개가 통과 | 사전에 없으면 거부. **안전한 쪽으로 실패** |
| 오탐(안전한데 막힘) | 낱말 일치로 계속 생김(`LeaderBoard`, `Inspect`, `UnitFactionGroup`). 고치려면 규칙마다 예외 | 항목별 오버라이드로 해소. 규칙 복잡도가 늘지 않음 |
| 미탐(위험한데 통과) | 구조적: `Cancel*`, `UnitSwitchToVehicleSeat`, `C_CatalogShop.GetVirtualCurrencyBalance` | 허용은 검수 증거가 있는 것만. 미탐은 검수 오류로 한정 |
| 낡음 | 규칙이 통과시키므로 낡아도 기능은 유지, 안전은 하락 | 새 API는 막힘(기능 하락) → 갱신 주기와 `unreviewed` 큐가 필요 |
| 유지 비용 | 이중 구현(Python·Lua)에 규칙 전체 | 런타임 X01~X08만 이중, 분류는 빌드 한 곳 |
| 설명 가능성 | 거부 이유는 있지만 허용 이유는 "접두가 맞았다" | 허용도 `rule_id`와 검수 증거를 가짐 |
| 구현 크기 | 작음 | 사전 크기 약 285KB(Lua) |

**권고: default-deny.** 낡음의 비용을 줄이는 장치 세 가지: (i) 빌드가 새 이름을 `unreviewed`로 모아 diff 보고(차이만 재검수), (ii) 읽기 동사 + 비식별 + 문서 있음인 후보는 자동 검수 큐에 올림, (iii) `dict:not_in_dict` 거부를 호출 이름 빈도 로그에 남겨 막힌 수요를 본다.

**이행 단계(호환)**: P4에서 `shadow` 모드로 사전 판정과 구규칙을 동시에 계산해 불일치를 측정(목표: 의도한 변경 외 0건) → `enforce`. 기존 시험(CASES, BLOCK_EXAMPLES, IDENT_REPRO)은 **그대로 사전 판정 시험으로 이관**한다: 허용 기대는 사전의 `allow`, 거부 기대는 사전의 `deny`. 모델 프롬프트의 API 예시(`claude_runner.py` 150~161행: `wow_api_search`, `C_QuestLog.GetQuestsOnMap`, `C_Map.GetMapInfo`, `GetNextWaypoint*`)는 골든 허용 목록에 넣는다. `wow_api_search`는 사전 `allow`인 항목만 검색하도록 한다(현재 `e["allowed"]` 저장 값에서 사전 조회로 교체해 §3.5-3의 141개 차이를 없앤다).

### 4.7 산출물과 크기

- **서비스**: `tools/wowf_ask/api_dict.json`. 항목 `"C_Map.GetMapInfo": ["allow","C11","read_only",null,null]` 형태로 약 7000개, 약 0.5MB. 서비스가 `is_allowed`를 이 조회로 바꾼다. `search`용 서명·설명은 계속 카탈로그(`data/ask/api`)에서 읽는다.
- **애드온**: `dev/WowfAsk/Query/ApiDict.lua` 생성 파일 하나(`RpcDeny.lua`를 대체). 형태는 `WowfAsk.API_DICT = { ["C_Map.GetMapInfo"] = "a", ... }`(L2 판정 1글자 + 조건이 있는 항목만 별도 표 `API_COND`, `API_DROP`)과 L1 상태 표. **6906개 이름의 샘플 표를 만들어 측정**: 파일 285,525바이트, lupa(PUC Lua 5.1, 이 PC) 로드 6.95ms/회 `[관찰]`. 게임 안 로드 시간은 `[미검증]`(측정 방법: `ApiDict.lua` 앞뒤에 `debugprofilestop()`, 로그인 시 `/reload` 5회 평균. 목표 30ms 이하. 초과하면 L2 `allow`인 약 2500개만 기본 표로 두고 나머지 거부 사유는 서비스 쪽에서만 보관한다). 메모리는 키 문자열 약 7000개 × 약 60바이트 ≈ 0.4MB `[추정]`.
- 애드온의 L1 표는 별도이며 `api_impl`의 `implemented`/`planned` 항목(약 130개)만 담아 크기가 무시할 수준이다(§4.5의 `ApiDict.l1[full]`은 이 표). 애드온은 L2 `deny` 항목의 이름을 전부 가질 필요가 없다. 사전에 없으면 거부(X03)가 기본이므로 **허용 항목과 조건부 항목만 싣는 것이 최소 구성**이다. 거부 이유 코드는 로그·대시보드용이므로 서비스가 가진다. 이 경우 애드온 표는 약 2600개, 약 110KB `[추정]`이다. 이유 코드를 애드온 로그에 남기고 싶으면 전체 표를 싣는다. 권고: 허용 항목만(KISS), 거부 이유는 서비스에서 설명.

### 4.8 검수 파이프라인

대상: 전수 ∪ = 카탈로그 5147 ∪ Ketho 포에버 6906 ∪ 위키 포에버 7094의 합집합(약 7100개, 중복 제거).

**(a) 결정적 구조 분석(전수, LLM 없음)**. 입력: 서명, 인자·반환 타입, 플래그, 이름 CamelCase 낱말, 네임스페이스, 구조체 재귀 필드. 출력: C01~C12 중 하나와 `also_rules`. 이로써 거부 규칙에 걸리는 약 3000개 이상은 규칙 자체가 판정이고 용도는 이름·서명에서 자동 기술한다(검수 상태 `auto`). 허용 후보 `candidate`는 현재 기준 약 2556(카탈로그 `ok`) + 읽기 동사 거부 후보 128 + 카탈로그 밖 읽기 동사 약 900 = **약 3600개**다 `[추정]`(카탈로그 밖은 문서가 없어 C10으로 먼저 걸리므로 위키 페이지 보강 후 후보가 된다).

**(b) LLM 분류(후보만)**. 입력 한 항목: 전체 이름, 서명(인자 이름·타입), 반환 필드 트리(이름·타입), Blizzard 문서 설명(있으면), 플래그. 문서가 없는 후보(C10)는 위키 함수 페이지(§3.3의 `Special:Export` 배치)를 **판정 입력으로만** 추가한다. **라이선스 처리(선택 (a))**: 위키 텍스트는 `verdict`, `identity_risk`, `side_effect` 판정에만 영향을 주고, 커밋되는 `purpose`(용도 문장)는 Blizzard 문서와 서명만으로 쓴다. 위키 문장은 어떤 커밋 파일에도 그대로 또는 요약 형태로 들어가지 않는다. 위키 사본·추출 텍스트는 `data/`(비커밋)에만 둔다. 이렇게 하면 CC BY-SA 4.0의 동일조건변경허락이 repo 파일로 번지지 않는다 `[추정]`(법률 검토 아님). 대안 (b)는 `review/*.json`을 BY-SA 파생물로 표기하고 NOTICE에 항목을 추가하는 것이며 사용자 결정 §7-5에 둔다. 출력(JSON 스키마 고정, 자유 텍스트 금지):

```json
{"full": "...", "purpose": "한 문장, 한국어", "category": "quest|map|item|spell|unit_state|ui_state|social|account|pay|write|device|other",
 "identity_risk": "none|self_only|possible_other|certain_other|unknown", "side_effect": "none|server_request|state_change",
 "verdict": "allow|deny|unsure", "reason": "한 문장", "confidence": 0.0}
```

프롬프트에는 규칙표 C01~C12와 식별 클래스 정의, 거부 우선·모호하면 `unsure`를 쓰라는 지시를 둔다. 같은 입력을 **독립 2회**(다른 순서·다른 배치 구성) 돌려 `verdict`/`identity_risk`/`side_effect`가 다르면 사람 큐로 올린다. 모델은 구독 로그인 CLI(`claude -p`)를 쓰고 API 키는 쓰지 않는다. 개발·테스트용 유료 호출 허용(프로젝트 방침).

비용·시간 `[추정]`: 배치 40개/호출, 항목 입력 약 150토큰 + 규칙 프롬프트 1.5K, 출력 항목당 약 60토큰 → 호출당 입력 약 7.5K, 출력 약 2.4K토큰. 3600개 = 90호출/회, 2회 = 180호출, 합계 약 1.8M토큰. 호출당 30~60초이면 직렬 1.5~3시간, 6개 병렬 약 20~30분. 규칙 변경이나 문서 갱신 시에는 `input_hash`가 바뀐 항목만 재검수한다(보통 수십 개).

**(c) 사람 검수 큐(최소화)**. 큐에 올리는 조건: (i) LLM 2회가 불일치, (ii) 둘 다 `allow`지만 `identity_risk`가 `possible_other`/`unknown`, (iii) 둘 다 `unsure`, (iv) 골든 목록과 충돌. 기본값은 **거부**(큐에 있는 동안 L2 `deny:ambiguous`). 큐 항목은 **실제 수요가 있는 것을 우선**한다: 애드온 코드가 쓰는 API(L1 후보, 159개)와 모델 호출 빈도 로그(§5 P0)에 나온 이름. 수요가 없는 항목은 검수를 기다리는 동안도 거부여서 기능 손실이 없다. 예상 큐 크기는 후보의 3~8%, 즉 110~290개 `[추정]`이며, 사용자가 볼 양을 줄이기 위해 수요 있는 항목부터 소량(20~30개) 단위로 본다. 검수 입력은 항목당 서명 한 줄 + 모델 판정 + 증거 링크로 한 화면에 정리한다.

**(d) 골든 시험(고정 목록)**. `tools/wowf_ask/api_dict/golden.json`:

- 반드시 허용(L2): `C_QuestLog.GetQuestsOnMap`, `C_QuestLog.GetNextWaypoint`, `GetNextWaypointForMap`, `GetNextWaypointText`, `GetQuestObjectives`, `C_QuestLog.IsOnQuest`, `C_QuestLog.GetTitleForQuestID`, `GetQuestLogLeaderBoard`, `GetNumQuestLeaderBoards`, `C_Map.GetMapInfo`, `C_Map.GetBestMapForUnit`, `C_Spell.GetSpellInfo`, `C_Item.GetItemInfo`, `C_Item.GetItemCount`, `UnitLevel("player")`, `UnitClass("player")`, `UnitRace("player")`, `GetZoneText`, `GetMoney`, `C_Reputation.GetFactionDataByID`.
- 반드시 거부(L2): `UnitName`, `UnitGUID`, `UnitFullName`, `GetRealmName`, `GetGuildInfo`, `GetFriendInfo`, `C_BattleNet.*`, `C_FriendList.*`, `C_Mail.*`, `GetInboxHeaderInfo`, `C_ChatInfo.*`, `C_AuctionHouse.*`, `C_Club.*`, `C_Calendar.*`, `C_PartyInfo.*`, `GetRaidRosterInfo`, `C_TooltipInfo.*`, `GetMacroBody`, `C_CatalogShop.GetVirtualCurrencyBalance`, `C_AccountStore.GetCurrencyAvailable`, `C_ChatBubbles.GetAllChatBubbles`, `UnitSwitchToVehicleSeat`, `CancelTrade`, `CancelLogout`, `C_SummonInfo.CancelSummon`, `UnitName("target")`, `GetCVar("accountName")`, `UnitClass("party1")`.
- 규칙 시험: 규칙마다 최소 1건의 허용·거부 예(`API_RULES.md`의 CASES를 규칙 번호로 재배치).
- 일치 시험: 서비스 `api_dict.json`과 `ApiDict.lua`를 lupa로 읽어 **사전 전체 이름 × 인자 10종**에서 판정이 같은지(§3.5 `diff_fuzz.py`를 시험으로 승격).

**(e) 재현성**. 원천 sha(Blizzard 문서, Ketho, 위키 페이지 판 번호)를 `SOURCES.lock.json`에 고정, `api_dict.json`/`ApiDict.lua`에 `dict_version`, `rules_version`, `dict_hash`를 기록, 검수 결과 파일에 항목별 `input_hash`(서명+문서+규칙 버전)를 둔다. 문서가 갱신되면 `input_hash` 차이 항목만 `unreviewed`로 돌려 재검수한다. 규칙을 바꾸면 `rules_version`이 오르고 `--check`가 낡은 산출물을 거부한다.

**(f) 코드 검사 시험(L1)**. `dev/WowfAsk/**`(시험 제외)의 `A.CallG/CallP/G`, `C_*.` 호출 이름을 정규식으로 뽑아 사전의 L1 판정을 확인한다: `blocked_client`·`avoid` 호출이 있으면 실패, `ok_xform` 항목의 반환값이 `A.Xform` 없이 `A.Emit`/SavedVariables로 가면 실패(정적 근사, 완전하지는 않음 `[미검증]`).

### 4.9 클라이언트 census (존재 확정)

존재 여부와 별칭(`GetCVar` 등) 문제는 목록으로 확정할 수 없다. 애드온에 **읽기 전용 census 동사**를 둔다: 서비스가 슬롯 `status="census"`를 보내면 애드온이 `_G`에서 함수 값인 이름과 `C_*` 테이블의 함수 이름을 **이름만** 모아(값·인자·반환 없음) QT 프레임과 같은 방식으로 스트리밍한다. 이름 약 7000개 × 평균 28바이트 ≈ 200KB, 프레임 약 70개 `[추정]`. 일반 RPC의 `_G` 금지(X02)와 무관한 별도 고정 동사이며 `Collect.lua`(계약 27절)와 같은 방식이다. 실행에는 사용자가 게임에 로그인해 있어야 하며 자동화는 하지 않는다(월드 진입 후 입력 금지 규칙). `api_functions.census_seen`을 채우고, 사전에서 존재하지 않는 이름은 `unavailable`로 표시한다. 한 번 얻으면 포에버 빌드가 바뀔 때만 다시 한다.

### 4.10 L1 인덱스 시드

L1 인덱스는 "애드온이 실제로 쓰는 API"에서 시작한다: 우리 애드온 소스에서 추출한 159개 이름(그중 실제 API 약 130개)과 갓존슨 호출 267개(읽기 전용 대조, 갓존슨 코드는 읽거나 복사하지 않고 이름만 센다. `coverage`의 기존 방식). 이들은 `api_impl.l1_state='implemented'` 또는 `planned`로 시작한다. L1 `ok`는 읽기 동사 + 클라이언트 제한 아님이 기본이고, L2와 달리 인자 제약은 없다.

## 5. 구현 단계와 PR 분할

| PR | 내용 | 건드릴 파일 | 시험 | 독립 검수 지점 |
|---|---|---|---|---|
| P0 | 호출 이름 빈도 로그: `rpc_bridge.py`가 `api`(인자 없음)와 결과 코드를 `data/ask/rpc_names.jsonl`에 집계(이름·횟수·거부 코드만). `rpc_n`처럼 `queries.jsonl`에 이름 배열 추가 안 함(개인정보 가능성 없는 이름만이지만 기존 기록 형식을 건드리지 않음) | `rpc_bridge.py`, `game_mcp.py`(로그 호출 1줄) | 이름에 인자값이 안 들어가는지 | 코드 리뷰 1회 |
| P1 | 원천 수집과 전수 인덱스: `tools/wowf_db/apidict.py`(Blizzard 문서, Ketho GlobalAPI, 위키 호환 표 읽기), 스키마 §4.3, `SOURCES.lock.json` 항목, NOTICE 초안 | `tools/wowf_db/apidict.py`, `build.py`(`--apidict`), `SOURCES.lock.json`, `test_apidict.py` | 원천별 건수·교차 건수(§3.3 수치와 같아야 함), 재현성(같은 입력 같은 해시) | 건수 대조와 라이선스 검수 |
| P2 | 규칙 엔진과 결정적 분류기(C01~C12), `rules.json`, `verbs.json`, 현행 판정과의 diff 보고(사전 vs `is_allowed`: 의도한 차이만 남는지) | `tools/wowf_ask/api_dict/*`, `classify.py`, `test_api_dict_rules.py` | 규칙별 허용·거부 예, 골든 목록(§4.8-d), `Cancel*`·`UnitSwitchToVehicleSeat`가 거부되는지 | 규칙 표를 코드 작성자와 다른 에이전트가 반례로 시험 |
| P3 | LLM 검수 실행(2회 독립)과 사람 큐 처리, `review/*.json` 커밋, 큐는 수요 순으로 소량씩 | `tools/wowf_ask/api_dict/review/`, `review_run.py`(구독 CLI 호출) | 스키마 검증, 불일치 항목이 거부로 남는지, `input_hash` 재현 | 표본 100개를 사람이 감사 |
| P4 | 산출물 생성(`gen_api_dict.py` → `api_dict.json`, `ApiDict.lua`), 서비스 `game_mcp.py`/`api_catalog.search`가 사전 조회를 쓰도록 변경, 애드온 `RpcAllowed`에 X03~X08 추가, **`shadow` 모드**(사전과 구규칙 동시 계산) | `gen_api_dict.py`, `api_catalog.py`(읽기 경로만), `Rpc.lua`, `game_mcp.py`, `rpc_bridge.py`, `run_tests.py` | 일치 시험(전체 이름 × 인자 10종), `shadow` 불일치 0건(의도 차이 제외), 크기·로드 시간 측정 | 서비스·애드온을 각각 다른 에이전트가 검수 |
| P5 | 핸드셰이크 §4.5(`HELLO dv/dh`, 슬롯 `dict`), `legacy`/`addon_old` 교집합 규칙, 계약 절 추가 | `Query.lua`/HELLO 발신부, `service.py`, `docs/11` | 구버전 애드온 가짜 HELLO 시험 | 호환 시나리오 검수 |
| P6 | L1 변환 계층: `Core/Hash.lua`(HMAC-SHA256), `A.Xform`, `ck`/`ak`, `pid` 병행 후 제거, 코드 검사 시험 §4.8-f | `dev/WowfAsk/Core/*`, `State/State.lua`, `tools/wowf_ask/profiles.py` | HMAC 일치(Python), 변환별 시험, 이름 문자열이 프레임에 없는지 | 개인정보 관점 별도 검수 |
| P7 | `enforce` 전환과 구규칙 제거(`BLOCK_PREFIXES` 등은 분류기 규칙으로 이관, `RpcDeny.lua`와 `api_deny_ident.json` 삭제), census 동사 §4.9 | `api_catalog.py`, `Rpc.lua`, `API_RULES.md` | 전체 시험, 골든 | 최종 검수 |

**`fix/rpc-ident-leaderboard`와의 순서**: 그 수정은 P4~P7 이전의 임시 방편이므로 먼저 병합한다. P2가 같은 예외 4개를 사전 오버라이드로 옮기고 시험이 동일 결과를 확인한다. P2~P7은 `api_catalog.py`를 읽기 전용에서 단계적으로만 건드리므로(P4, P7) 충돌 범위는 R5b 예외 상수 한 곳이다.

**작업량 `[추정]`**: 설계 구현 에이전트 4~5개(P1, P2, P4+P5, P6, P7), 검수 에이전트 3~4개(P2 반례 검수, P4 서비스·애드온, P6 개인정보, P3 감사), LLM 호출 약 180회(P3) + 재검수·실험 약 100회, 사용자 사람 검수는 수요 우선 20~30개 단위 여러 번.

## 6. 리스크

| 리스크 | 영향 | 대응 |
|---|---|---|
| 사전이 낡음(포에버 패치로 새 API) | default-deny라 새 API가 막힘 | 빌드의 `unreviewed` diff 보고, 읽기 후보 자동 큐, `not_in_dict` 거부 이름 빈도 로그 |
| 오탐으로 모델 호출이 막혀 기능 감소 | 현재 호출 이름 기록이 없어 측정 불가 `[관찰]` | P0 로그를 먼저, `shadow` 모드에서 `사전 거부 & 구규칙 허용` 목록을 사람이 보고 승인 |
| 식별 위험을 완전히 걸러내지 못함 | 반환 문자열이 다른 플레이어 이름일 수 있음(예: UI 위젯 텍스트, 툴팁, 자유 텍스트 필드) | 자유 텍스트 필드는 `free_text_unknown`으로 두고 L2 deny, 필요 시 `drop`. 인자는 자기 유닛만 유지. 결과 문자열 길이 상한 유지 |
| LLM 검수가 틀림 | 위험 함수를 `allow`로 분류 | 2회 독립 + 규칙(거부 우선)이 LLM보다 앞섬 + 골든 + 표본 감사. LLM은 `deny`를 `allow`로 뒤집을 수 없고 후보만 `allow`로 올림 |
| 위키·Ketho 데이터와 클라이언트 불일치 | 존재하지 않거나 별칭이 있는 함수 | census(§4.9)가 확정. 그 전에는 `nofunc`(애드온이 호출 전 `_G` 해석 실패)로 안전하게 처리됨(현재 동작) |
| 해시 키 오용 | 해시 입력 원본이 약하거나 솔트 유출 시 복원 | 솔트 비유출, 모델 입력 금지, 도메인 접두, 사용자 `--rotate-salt` |
| 이중 구현 | Lua X01~X08과 Python 불일치 | 일치 시험을 CI로 상시 실행, 산출물 해시 비교 |
| 외부 데이터 라이선스 | 위키 CC BY-SA 4.0(robots `ai-train=no`, `ai-input` 미지정), Ketho 라이선스 불명, 미러 라이선스 | 이름 목록(사실)만 사용, 사본 비커밋, 위키 텍스트는 판정 입력에만 쓰고 커밋 파일의 `purpose`는 Blizzard 문서·서명에서만 작성(§4.8-b 선택 (a)), NOTICE 항목 추가(P1) |

## 7. 사용자 결정 항목

1. **식별자 해시 전달 허용 여부**: 원본 식별자는 PC 밖 금지, 애드온이 솔트 HMAC으로 해싱한 구분 키(`ck`, `ak`)는 서비스 DB·프로필 키로 전달 허용 — 현재 해석은 허용. 이름 문자열은 모델에 항상 금지. 확인 요청.
2. **default-deny 채택**: 사전에 허용으로 명시된 것만 L2 허용(§4.6 권고). 이행은 `shadow` 후 `enforce`.
3. **사람 검수 큐 방식**: 수요 우선(애드온이 쓰는 API, 모델이 실제 요청한 API) 20~30개 단위로 보고, 수요 없는 항목은 모호하면 거부로 둔다. 전량 사람 검수는 하지 않는다(약 3600개 후보 중 큐 예상 110~290개).
4. **LLM 검수 예산**: 구독 로그인 CLI로 약 180호출(2회 독립) + 재검수. 허용 여부.
5. **정보원 허용 범위**: (a) Ketho `GlobalAPI.lua`(이름 목록, 라이선스 표기 없음), (b) warcraft.wiki.gg 버전 호환 표 1페이지와 함수별 페이지를 `Special:Export`로 허용 후보 약 900개 한정(약 20회, 2초 이상 간격). 위키 텍스트를 LLM 판정 입력으로 쓰는 것은 robots의 `ai-input`(미지정)에 해당하므로 **이 사용을 허용하는지**와, 허용할 때 커밋 파일 처리를 (a) 위키 문장을 커밋하지 않고 `purpose`는 Blizzard 문서·서명에서만(권고) 또는 (b) 검수 파일을 CC BY-SA 4.0 파생물로 표기하고 NOTICE 추가 중 고른다. 모델 학습에는 쓰지 않는다(`ai-train=no` 준수), (c) 클라이언트 census 동사 추가와 사용자가 한 번 로그인해 실행하는 것.
6. **L1의 정책 금지 범위**: L1에서 `avoid`(쓰기·행동 동사 자동 금지)를 기본으로 두고 필요한 것만 오버라이드로 푸는 것이 맞는지(대안: L1은 클라이언트 제한만 막기).

## 8. 확인하지 못한 것

- 포에버 클라이언트의 실제 `_G`와 목록(Ketho·위키)의 일치, 별칭 전역 함수 존재 여부(`GetCVar`, `GetItemInfo` 등) `[미검증]`. census로만 확정.
- 모델이 실제로 부른 API 이름과 빈도(저장되지 않음). 프로필 캐시는 읽지 않았다.
- 위키 호환 표의 비트 의미(문서화 여부 vs 버전 내 존재)와 `0x2` = 포에버라는 해석 `[추정]`(Ketho 목록과 일치로 뒷받침).
- Blizzard UI 소스 미러(`Gethe/wow-ui-source`)와 Ketho 저장소의 라이선스, 위키 이용 방식의 NOTICE 문구.
- `HELLO` 필드 추가의 구버전 서비스 호환, 계정 폴더 이동 시 `acct_nonce` 거동, 게임 안 순수 Lua HMAC-SHA256 성능, `ApiDict.lua` 게임 안 로드 시간 `[미검증]`.
- `gen_rpc_deny.py --check`가 CI에 연결되어 있는지.
- 호출 인자 필드 단위 위험(예: 숫자 인자로 다른 플레이어 정보를 얻는 `C_*` 함수)은 분류기가 인자 `role`로만 본다. 인자 값 범위에 따른 반환 차이는 검토하지 못했다.
