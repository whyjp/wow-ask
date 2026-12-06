# 34. RPC API 사전(dictionary) 설계와 현황 감사

작성일 2026-12-05.
설계와 감사만 다룹니다.
구현·병합은 이 문서의 범위 밖입니다.
코드와 수치는 `main`의 계약 v13.17(`docs/11` 42절) 기준으로 대조했습니다.
태그: `[관찰]` 이 PC에서 직접 실행·확인 · `[인용]` 외부 문서·저장소에서 읽음 · `[추정]` 근거 있는 추정 · `[미검증]` 확인 필요.

## 0. 결론

1. **현재 규칙은 "이름 접두 허용 + 차단 목록"이라 허용 쪽에 구조적 구멍이 있습니다.**
   접두 `Can`이 낱말 경계 없이 `Cancel*`에 걸려 `CancelTrade`, `CancelLogout`, `C_SummonInfo.CancelSummon`, `C_CraftingOrders.CancelOrder` 등 쓰기 동작 18개가 카탈로그 안에서 허용이고, 접두 `Unit`은 `UnitSwitchToVehicleSeat`(차량 좌석 전환)를 허용합니다 `[관찰]`.
   카탈로그에 없는 전역 함수는 `ok:uncataloged`로 통과하며, 포에버 전역 함수 목록(Ketho, 6906개) 기준 카탈로그 밖 1863개 중 908개가 이 경로로 허용됩니다 `[관찰]`.
   **결정(사용자 2026-12-05): 기본 허용 + 블랙리스트(거부 목록) 관리를 유지합니다**(default-deny 채택 안 함).
   사전은 전수 인덱스와 거부 항목(규칙 번호, 이유 코드, 검수 상태)을 관리하고, 거부 목록에 없고 읽기 구조 규칙(낱말 경계 적용)을 통과한 이름은 허용합니다.
   이 모델의 **잔여 위험**(신규·카탈로그 밖 함수가 검수 전에 통과)은 §4.6.1에 명시하고, 완화책으로 (i) 빌드 때 전수 분류로 쓰기 동사·위험 낱말 항목을 거부 목록에 먼저 채우고(카탈로그 안 새 거부 약 100~120개 `[추정]`), (ii) Ketho·위키·census로 카탈로그 밖 이름까지 인덱스하며, (iii) 신규 이름을 shadow 로그로 발견해 거부 목록에 추가하는 운영 절차와 갱신 주기·버전을 둡니다(§4.6.2~4.6.3).
2. **사전은 두 계층 판정을 가집니다.**
   (가) **L1 애드온 내부 사용**: 호출해도 데이터가 PC 밖으로 나가지 않으므로 **제한 없음**(쓰기 동사도 막지 않고 `write_verb` 태그만 표시).
   대신 항목마다 "서비스로 나갈 때의 변환"(`pass`/`hash`/`drop`/`forbid`)을 필드 단위로 지정합니다.
   (나) **L2 서비스 요청 RPC**: 모델에 노출되는 경로이며 기본 허용 + 거부 목록, 결과 필드 정책을 씁니다.
   규칙 번호도 계층별로 분리합니다(§4.2).
3. **전수 인덱싱은 Ketho `forever` 6906개 ∪ Blizzard 생성 문서 5147개 ∪ 위키 포에버 7094개 합집합(7169개)** 을 DB 표에 넣고 모든 항목에 규칙 번호와 이유 코드를 붙입니다.
   구조 규칙을 통과한 약 3470개를 LLM 2회 독립 분류(약 180호출)로 검수해 **거부 목록에 올릴 것을 찾고**, 모호하면 `pending` 임시 거부, 사람은 예외 큐만 봅니다(§4.8).
   솔트 HMAC 구분 키의 서비스 전달은 허용으로 확정됐습니다(§4.4).
4. **감사 중 발견한 사실 하나**: 로컬 `catalog.json`은 생성 시점(2026-12-02)의 규칙으로 판정한 열을 저장하고 있어(허용 2671, 거부 2476) **현재 코드로 다시 판정하면 허용 2557, 거부 2590**입니다 `[관찰]`.
   카탈로그 파일에 규칙 버전이 기록되지 않아 같은 입력이 시점에 따라 다른 결과를 냅니다.
   사전은 규칙 버전과 내용 해시를 스스로 가져야 합니다.
5. **서비스(Python)와 애드온(Lua)의 요청 경로(L2)는 이름 끝 개행 한 가지를 빼고 일치합니다**: (i) 카탈로그 항목 없이(`entry=None`) 이름 7861개 × 인자 10종 78,610건을 두 구현에 넣으면 차이가 10건이고 전부 끝 개행이 붙은 이름 `GetFoo\n` 하나입니다(서비스는 `FORMAT_RE`의 `$`가 끝 개행을 통과시켜 허용, 애드온은 `format`으로 거부).
   (ii) 서비스가 실제로 쓰는 카탈로그 항목 포함 호출(`GameServer._prepare`, `RpcBridge._scan`) 카탈로그 5147개 × 인자 10종 51,470건에서 **서비스가 허용하고 애드온이 거부하는 경우 0건**(서비스가 더 엄격한 경우 432건: R6 193, R9b 232, R7 7) `[관찰]`(§3.5).
   서비스가 허용하고 애드온이 거부하면 라운드가 낭비되므로 이 방향이 0건인 것이 중요한 성질이고, (i)의 끝 개행 이름이 이 방향의 유일한 예외입니다(애드온이 거부하므로 게임 쪽 노출은 없습니다).
   위험은 구현 차이가 아니라 서비스에만 있는 카탈로그 항목 규칙의 비대칭과, 카탈로그·생성 목록이 규칙 버전과 따로 낡는 것입니다.

확정된 해석: "배틀넷 혹은 애드온 api document"는 **Blizzard의 애드온 API 문서**(Blizzard 생성 문서, warcraft.wiki.gg 등)를 가리킵니다.
Battle.net 웹 API는 범위 밖입니다(사용자 확인 2026-12-05).

---

## 1. 요구와 전제

- 요구 원문(2026-12-05): "RPC api 를 모두 전수 검수 해서 우리 코드(db) 에 인덱싱 합니다. 각 용도를 모두 … 검수하고, RPC 허용 목록과 비 허용목록을 구분해서 라우팅하도록 dictionary 를 구축 합니다. 확실한 룰을 세웁니다."
- 추가 지시(2026-12-05): 애드온 자체 호출은 허용합니다(데이터가 PC 밖으로 나가지 않음).
  제한 대상은 서비스(모델 경로)가 호출을 요청하는 경우뿐입니다.
  데이터 정제와 서비스 전달 시 ID 처리는 애드온 로직이 맡고, 계정·캐릭터를 구분하려면 애드온이 식별자를 다시 해싱해 전달하면 됩니다.
  서비스는 사전 구현 상태(버전·해시·항목 상태)를 알고 애드온은 코드 구현 때 그 상태로 분기합니다.
- 프로젝트 원칙: 개인용 로컬 앱, 게임·CurseForge 폴더 읽기 전용, 로컬 DB는 생성물, 생성 규칙과 검수 결과는 커밋, 외부 데이터 라이선스는 NOTICE에서 관리.
- 식별 데이터 원칙의 해석 **[사용자 결정 2026-12-05로 확정]**: "**원본 식별자(계정·캐릭터 이름, GUID, 다른 플레이어 이름, 길드·친구·우편·채팅 내용)는 PC 밖으로 나가지 않는다. 애드온이 솔트 HMAC으로 해싱한 구분 키는 PC 밖(모델 API 호출 전 단계가 아니라 서비스 DB·프로필 키)으로 전달해도 된다. 이름 문자열은 해시든 원본이든 모델 입력에 넣지 않는다.**"
- 사용자 결정(2026-12-05, 개정): L2는 **기본 허용 + 블랙리스트**, 솔트 HMAC 구분 키 전달 허용, LLM 검수 약 180호출·Ketho 목록·위키 호환 표(판정 입력)·census 허용(게임 로그인·월드 진입은 사용자가 직접 또는 사전 승인 후), L1은 쓰기 동사도 제한 없음(§7).

## 2. 현재 구현 요약 `[관찰]`

| 구성 | 위치 | 내용 |
|---|---|---|
| 흐름 | `docs/11-mvp-contract.md` 18절 | 모델 → `wowgame` MCP(`game_mcp.py`) → `rpc_bridge.py` → 슬롯 `status="call"` → 애드온 `Query/Rpc.lua` → `RPC` 프레임 → 서비스 → 모델. 한 번에 12호출, 결과 6000바이트 상한, 질문당 2라운드 24호출 |
| 서비스 규칙 | `tools/wowf_ask/wask/api_catalog.py`(약 940줄) `is_allowed(full, entry, args)` | R1 형식, R2 금지 경로, R3 이름 접두, R4 차단 접두(`BLOCK_PREFIXES` 63개), R5 `Unit*Name*`, R5b 식별 낱말(정확 일치 예외 `IDENT_NAME_EXCEPT` 4개), R5c CVar 허용 목록(25개), R10b 반환 필드 식별(`api_deny_ident.json` 15개 + 카탈로그 플래그), R6 restricted, R7 environment, R10 GUID·플레이어(카탈로그 플래그), R8 인자 형식, R9a/b/c 다른 유닛 거부 |
| 서비스 검사 지점 | `game_mcp.py` `GameServer._prepare`(`wow_call`, `wow_batch` 실행 경로), `rpc_bridge.py` `RpcBridge._scan`(`service.py` `make_rpc`가 넣은 `check`, 같은 `is_allowed`), `GameServer.t_info`(`wow_api_info`, 보고용) | 실행 경로 두 곳(MCP 서버 쪽 `_prepare`, 브리지 쪽 `_scan`)이 같은 `is_allowed(full, entry, args)`를 부릅니다. 평가 스크립트 `eval_quest_location.py`도 같은 `check`로 자기 브리지를 만듭니다(평가 전용). `make_rpc`는 `api_catalog`를 불러오지 못하면 브리지의 `check`를 `None`으로 두고, 그러면 브리지 단계에는 `API_RE`와 `FORBIDDEN_PARTS`(14개)만 남습니다. MCP 서버 쪽 `_prepare`와 애드온 `RpcAllowed`는 그대로 거부합니다 `[관찰]`. `local_mcp.py`, `state_mcp.py`, `prefetch.py`는 `RpcBridge`, `status="call"`, `is_allowed`를 쓰지 않습니다(`collect.py`는 `CollectChannel`을 통한 별도 고정 동사) |
| 애드온 규칙 | `dev/WowfAsk/Query/Rpc.lua`(약 390줄) `A.RpcAllowed(full, args, n)` | 같은 순서의 Lua 이중 구현(R5b 예외는 `A.RPC_IDENT_NAME_EXCEPT`). 카탈로그가 없어 R6, R7, R9b는 생략하고 R10은 생성 상수 `Query/RpcDeny.lua`(`RPC_DENY` 119개, `RPC_DENY_IDENT` 15개, 7KB)로 대신합니다. 통과하면 항상 `ok:uncataloged` |
| 생성 | `gen_rpc_deny.py` | `deny_extra.json`(카탈로그 빌드 산출, 비커밋) + 카탈로그 → `RpcDeny.lua` + `api_deny_ident.json` |
| 규칙 표 | `API_RULES.md` | 판정 순서와 reason 코드 |
| 시험 | `test_api_catalog.py`(약 470줄, CASES 109 + BLOCK_EXAMPLES 63 + IDENT_REPRO 19), `test_rpc.py`, `test_game_mcp.py`, `dev/WowfAsk/tests/run_tests.py`(lupa로 `RpcAllowed`를 Python과 대조하는 `rpc_rules` 시나리오, 전체 3048개 통과) | |
| 설정 | `UI/Memory.lua`(기억 탭), `Query/Rpc.lua` `A.RpcEnabled` | `게임 API 호출 허용`은 기본 켜짐이고 사용자가 끈 값(`false`)만 끕니다. 꺼져 있으면 `call` 슬롯의 모든 호출에 `err=denied`로 답합니다 |
| 카탈로그 | `data/ask/api/catalog.json`(로컬 생성, 2.9MB). 저장소와 wheel 에 싣는 사본은 `datapack/api/catalog.json`(docs/36c 3.3.7) | 원천 `Gethe/wow-ui-source@forever` sha `d9c22e32cb24…`(2026-12-02) 문서 파일 642개(`raw/`, 파싱 실패 0). 함수 5147, 이벤트 1816, 구조체 1759 |

R5b의 정확 일치 예외 4개(`GetQuestLogLeaderBoard`, `GetNumQuestLeaderBoards`, `GetInspectSpecialization`, `C_SpecializationInfo.GetInspectSpecialization`)는 `api_catalog.IDENT_NAME_EXCEPT`와 애드온 `A.RPC_IDENT_NAME_EXCEPT`에 같은 목록으로 있습니다(`ac86187`) `[관찰]`.
`run_tests.py`의 `rpc_rules`가 두 목록의 동일성과 예외·비예외 이름의 판정을 검사합니다.
이 설계에서는 그 예외가 사전의 항목별 판정(`api_decisions`)으로 흡수됩니다.

## 3. 현황 감사

감사 스크립트는 repo에 넣지 않았고 임시 폴더(`D:/tmp-*`)에서만 돌렸습니다.
이 절의 수치는 현재 `main` 코드로 카탈로그 원천 사본(`data/ask/api/raw`)을 다시 파싱·재판정한 값입니다.
Ketho 목록(`bac27281…`)과 위키 호환 표(페이지 머리말 기준 2026-12-04)도 다시 내려받아 계산했습니다.
저장된 `catalog.json`의 판정 열은 쓰지 않습니다(§3.1).

### 3.1 판정 집계 (현재 코드로 재판정, 5147개)

| 이유 | 수 | 비고 |
|---|---:|---|
| `ok` 허용 | 2557 | 저장된 카탈로그는 2671(생성 시점의 규칙). 사유가 다른 항목 140개 중 허용→거부 114개(`C_TooltipInfo` 73, `ident_name` 24, `identity_field` 4, 기타 접두 13), 거부→허용은 0개 |
| `name_pattern` | 1769 | 이름이 읽기 접두로 시작하지 않음. 반환값 있는 것 574, 없는 것 1195 |
| `blocked:<접두>` | 641 | `C_PvP` 98, `C_TooltipInfo` 82, `C_Commentator` 70, `C_Club` 59, `C_AuctionHouse` 57, `C_VoiceChat` 47, `C_ChatInfo` 31, `C_PartyInfo` 30, `C_Calendar` 23 등 |
| `guid_or_player` | 100 | 원인: 인자 형식·이름 63, 반환 WOWGUID 37 |
| `ident_name` | 30 | 낱말 부분 문자열. R5b 예외 4개 중 카탈로그에 있는 `C_SpecializationInfo.GetInspectSpecialization`은 `ok` |
| `restricted` | 29 | 문서 `HasRestrictions` |
| `identity_field` | 15 | 반환 필드 |
| `unit_name` | 4 | |
| `environment` / `forbidden_path` | 1 / 1 | |

네임스페이스는 263개, 그중 55개는 전부 거부입니다.
허용 폭이 큰 네임스페이스(전체/허용): 전역 735/468, `C_Item` 121/95, `C_QuestLog` 93/75, `C_TradeSkillUI` 90/57, `C_TransmogCollection` 84/53, `C_ActionBar` 73/62, `C_Spell` 71/58 `[관찰]`.
허용 2557 중 `ttl_class`는 `character` 2229, `volatile` 297, `static` 31입니다.
**문서 설명(`doc`)이 있는 함수는 5147 중 660개(12.8%)** 이고 허용 중에서는 324개입니다.
나머지 용도는 서명과 필드 이름에서 읽거나 다른 문서(위키)로 보강해야 합니다 `[관찰]`.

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
| 문자열 반환 필드 `description` 79개, `text` 29개, `tooltip` 25개 허용(구조체 필드 포함) | 자유 텍스트라 사람 이름이 섞일 수 있음(예: UI 위젯 텍스트) | 자유 텍스트 |

허용 2557개 중 함수 이름이나 반환 필드 이름(구조체 필드 포함)에 `guid`, `account`, `realm`, `guild`, `friend`, `mail`, `chat`, `auction`, `owner`, `sender`가 들어간 것은 59개입니다(`name`, `party`, `raid`까지 넣으면 393개).
대부분은 무해합니다(`C_Item.IsItemBindToAccount`, `C_Reputation.IsAccountWideReputation` 같은 불리언, 종족 이름 등).
**낱말 일치만으로는 진짜 위험과 오탐을 가를 수 없어** 필드 단위 `ident_class`(§4.3)와 검수가 필요합니다 `[관찰]`.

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
| `C_Housing.GetUIMapIDForNeighborhood`, `GetAutoDeclineGuildInvites`(전역) | `ident_name` | 지도 번호·설정 값. 낱말 부분 문자열 오탐 |
| `C_PlayerChoice.GetCurrentPlayerChoiceInfo`, `C_GamePad.GetConfig` | `identity_field` | 필드명 `player`·`target`이 UI 용어 |

`name_pattern` 1769개 중 반환값이 있고 읽기 동사(`Should/Are/Fetch/Calculate/Compare/Contains/Convert/Check/Player/Spell/Item/Target`)로 시작하는 것은 152개, 사회·통신 네임스페이스(`C_Club`, `C_Chat*`, `C_Mail`, `C_Friend*`, `C_Guild*`, `C_Auction*`, `C_Calendar`, `C_PartyInfo`, `C_BattleNet`, `C_Social*`, `C_Voice*`)를 뺀 133개가 후보입니다 `[관찰]`.
나머지 1195개는 반환값이 없는 쓰기·행동 함수가 압도적이므로 거부가 맞습니다.

**(c) 카탈로그에 없는데 현재 `ok:uncataloged`로 통과하는 것**

- 갓존슨 설치본 읽기 전용 대조(`api_catalog.py coverage --godjohnson`): 호출 API 267개 중 카탈로그에 245개(91.8%), 없는 것 22개 `[관찰]`.
  그중 이름 규칙상 통과하는 것은 14개: `IsInRaid`, `IsInGroup`, `IsModifiedClick`, `GetBindingKey`, `GetConvertedKeyOrButton`, `GetActionBarToggles`, `GetAuraDataByIndex`, `GetNumAuctionItems`(이름상 숫자 반환 `[추정]`), `C_TradeSkillUI.GetAllRecipeIDs`, `C_CombatLog.GetCurrentEntryInfo`, `C_QuestLog.GetQuestLink`, `C_Seasons.GetActiveSeason`, `GetNumSpellTabs`, `GetSpellTabInfo`.
  이 스캔의 정규식은 `Get/Is/Has/Unit` 전역과 `C_` 호출만 봅니다.
- 포에버 전역 목록(§3.3)에서 카탈로그에 없는 1863개를 현재 규칙에 넣으면 허용 908, `name_pattern` 거부 832, 차단 접두 97, `ident_name` 24, 금지 경로 2입니다(R5b 예외 두 이름 `GetQuestLogLeaderBoard`, `GetNumQuestLeaderBoards`가 이 집합에 있어 허용에 들어갑니다).
  같은 검사를 위키 기준 카탈로그 밖 2022개에 하면 허용이 911개이고, 그중 이름에 `Name`, `Guid`, `Friend`, `Mail`, `Chat`, `Party`, `Raid`, `Trade`, `Loot`, `Account`, `Store`, `Macro`, `Binding`이 들어간 것이 125개입니다 `[관찰]`.
  표본: `CancelSpellByName`, `CancelUnitBuff`, `CancelDuel`, `CancelMasterLootRoll`, `CancelTradeAccept`, `CancelShapeshiftForm`(`Cancel*` 쓰기 11개), `CanGuildInvite`, `CanSignPetition`, `C_PetJournal.FindPetIDByName`, `C_Garrison.GetFollowerName`, `C_WoWLabsMatchmaking.GetPartyInviteByIndex`, `C_WoWLabsMatchmaking.IsPartyLeader`, `C_AccountServices.GetPreferredPlaySettings`, `C_BlackMarket.GetItemInfoByIndex`, `GetPersonalRatedInfo`, `GetRatedBattleGroundInfo`.

### 3.3 카탈로그 밖 규모와 정보원 비교

포에버(빌드 1.60.1)에서 어떤 함수가 실제로 존재하는지는 `[미검증]`입니다.
존재 판정에 쓸 수 있는 정보원은 세 가지이고 서로 다릅니다.

| 정보원 | 규모 | 신뢰도 | 라이선스 | 조회 방식 |
|---|---|---|---|---|
| (1) Blizzard 생성 문서 `Gethe/wow-ui-source@forever` `Blizzard_APIDocumentationGenerated` | 함수 5147(전역 735 + `C_*`) | 높음: 클라이언트와 함께 배포되는 문서. 단 **문서에 없는 함수가 있고 문서 항목이 실제로는 비어 있을 수 있음** `[미검증]`. 인자·반환·플래그를 기계가 읽을 수 있는 유일한 원천 | 미러 저장소의 라이선스 `[미검증]`(`NOTICE.md`의 Blizzard UI 소스 미러 행이 취급을 정하며 파생 상수로 `RpcDeny.lua` 하나만 적혀 있습니다, 사전 산출물도 같은 정책으로 추가) | `gh api`, 642개 파일, 이미 구현 |
| (2) `Ketho/BlizzardInterfaceResources@forever` `Resources/GlobalAPI.lua` | 전역 함수 6906 + Lua 표준 188 | 중간: 클라이언트 `_G`와 문서에서 뽑은 목록으로 보이나 생성 방식은 `[미검증]`. **전역 별칭이 빠진 사례가 있습니다**: `GetCVar`, `GetItemInfo`(우리 애드온이 쓰는 전역)가 목록에 없음 `[관찰]`. 포함: `GetQuestLogLeaderBoard`, `UnitName`, `C_QuestLog.GetInfo`. 불포함: `GetSpellInfo`, `GetQuestLogTitle`, `GetNumQuestLogEntries`, `GetContainerItemInfo` | 저장소 라이선스 표기 없음(`license: null`) `[관찰]`. 이름 목록(사실 정보)만 쓰고 사본은 repo에 넣지 않는 것을 권고 | `gh api` 파일 1개(240KB), sha 고정 가능. sha `bac27281…`(2026-11-30) |
| (3) warcraft.wiki.gg `World of Warcraft API/Classic`(버전 호환 표, WowDoc가 생성) | 함수 7770개, 포에버 열 7094 `[인용]` | 중간: 페이지 머리말 기준 2026-12-04판, 포에버는 패치 1.60.1. 열 순서는 머리말에서 읽음(Midnight, Forever, MoP, BCC, Era). 포에버 비트를 `0x2`로 해석했고, Ketho 포에버 목록 6906개가 **전부** 이 비트가 켜져 있어 해석과 일치합니다 `[관찰]`. 문서화 여부가 아니라 "그 버전에 있음"의 의미인지 `[미검증]` | CC BY-SA 4.0 `[인용]`(`siteinfo`), robots는 `ai-train=no, use=reference, search=yes`. 판정 입력 사용은 허용(결정 D3), 본문 인용 없이 근거 키워드만 기록(§4.8-b). `NOTICE.md`에 Warcraft Wiki 행이 있으나 이 용도(판정 입력, 근거 키워드)에 맞춰 P1에서 문구를 보강 | MediaWiki API/`action=raw` 1개 페이지(560KB, 한 번에 가져옴). 함수별 페이지 수천 개를 순회하는 방식은 쓰지 않습니다 |
| (4) 실제 클라이언트 `_G` 열거 | 정답 | 가장 높음 | 해당 없음 | **RPC로는 불가**(`_G`는 `FORBIDDEN_PARTS`). 별도 읽기 전용 "census" 동사를 애드온에 추가하면 이름만 모을 수 있습니다(§4.9). 사용자가 로그인한 상태에서 한 번 실행해야 함 `[미검증]` |

교차 `[관찰]`: 카탈로그 5147 중 Ketho 포에버 목록에 5043(97.9%), 위키 포에버 비트에 5072(98.5%)가 있습니다(카탈로그 밖 75~104개는 클라이언트에 없거나 믹스인 메서드로 보이며 `[추정]`).
**Ketho 포에버 목록 6906개(점 포함 `C_*` 형식 4926, 전역 1980) 중 카탈로그에 있는 것은 5043개(73.0%)**, 없는 것은 1863개입니다.
위키 포에버 비트 7094 중 카탈로그 밖은 2022개(전역 1416, `C_*` 606)로 규모가 비슷합니다.
위키 기준 카탈로그 밖 `C_*`의 대부분은 `C_Garrison` 187, `C_TradeSkillUI` 57, `C_PetJournal` 55, `C_PetBattles` 51, `C_LFGList` 36, `C_ToyBox` 26 등 지난 확장팩 기능 네임스페이스입니다.

사용자가 든 예시의 존재 여부: Ketho 포에버 목록에서 `GetQuestLogLeaderBoard` 있음, `GetSpellInfo`·`GetItemInfo`·`GetQuestLogTitle` 없음.
그러나 `GetItemInfo`가 우리 애드온 코드(폴백 경로)에 쓰이고 `GetCVar`가 목록에 없는 점으로 **목록이 클라이언트 `_G`와 일치한다고 단정할 수 없습니다** `[관찰]`.
애드온 소스(`dev/WowfAsk/**`)에서 `A.CallG`, `A.CallP`, `A.G`, `fexists`의 문자열 인자로 호출 이름을 뽑으면(정규식에 따라 ±1개가 나옵니다) 161개(프레임·상수·SavedVariables 이름 포함)이고, 114개가 Ketho 포에버 목록에, 94개가 카탈로그에 있습니다.
목록에 없는 실제 API는 28개 안팎입니다(`GetFactionInfo`, `GetNumFactions`, `GetSpellInfo`, `GetQuestLogTitle`, `GetNumQuestLogEntries`, `GetSkillLineInfo`, `GetSpellBookItemInfo`, `GetSpellTexture`, `GetItemInfo`, `GetUnspentTalentPoints`, `GetCVar` 등).
`A.CallG`와 `A.CallP`는 없는 함수를 `missing`으로 돌려주므로(`Core/Core.lua`) 목록에 없어도 호출이 깨지지 않습니다 `[관찰]`.

**위키 접근 방식의 제한**: `warcraft.wiki.gg`의 robots.txt는 `/index.php`, `/api.php`, `/*?action=`, `/*?title=Special:` 경로를 금지합니다.
따라서 `action=raw`, `api.php`, `Special:Export` 배치로 위키를 받는 방법은 robots 방침과 `docs/18-web-search.md`의 "API는 쓰지 않는다"와 충돌합니다.
D3은 위키 호환 표를 판정 입력으로 쓰는 것을 허용했을 뿐 받는 방법까지 정하지 않았습니다.
이 문서의 위키 기반 수치(7770, 7094, 합집합 7169 등)는 위 방법으로 받은 사본을 쓴 값이며 `[미검증: 접근 방식 사용자 확인 전]`입니다.
방법은 `/wiki/<페이지>` 일반 열람 경로로 바꾸거나 사용자가 확인한 뒤에 씁니다.

**정보원 조합 권고**: 존재·이름 전수 = (2) Ketho 포에버 ∪ (1) 문서 ∪ (3) 위키 포에버 비트(교차 표시), 서명·타입 = (1), 문서 없는 함수의 서명·설명 = 필요한 항목만 (3)의 함수별 페이지(§4.8, 허용 후보 약 900개를 50개 단위 `Special:Export`로 약 20회, 요청 간 2초 이상), 최종 존재 확인 = (4) census.

### 3.4 실제 사용된 호출 `[관찰]`

- `data/ask/queries.jsonl` 111건 중 RPC를 쓴 질문은 9건(8.1%)입니다.
이 값은 측정 시점의 것이고 기록이 계속 늘어납니다.
  도구 호출은 `wow_batch` 6회, `wow_call` 1회, 질문당 `rpc_n`은 1, 3, 4.
- **호출한 API 이름은 디스크에 남지 않습니다**: `queries.jsonl`에는 건수(`rpc_n`)만 있습니다.
  이름은 서비스 메모리의 대시보드 레코드 `rpc` 목록(`RpcBridge._respond`가 쌓는 `items`)에 있다가 서비스를 끄면 사라지고, 질문별 `rpc/<qid>/` 요청 파일에도 있으나 질문이 끝나면 지우며, 결과 캐시 `data/ask/rpc_cache.json`의 키(`<pid>|api:<api>:<args해시>`)에는 TTL이 있는 호출의 이름이 TTL 동안 남습니다(이 PC에는 지금 파일이 없습니다).
  `rpc_bridge.py` 머리말은 로그에 건수만 남기도록 정합니다.
  따라서 "모델이 실제로 쓰던 호출이 막히는가"는 지금 측정할 수 없습니다.
- 프롬프트(`claude_runner.GAME_PROMPT`)와 평가 코드가 이름으로 언급하는 API는 모두 허용입니다: `C_QuestLog.GetQuestsOnMap`, `C_QuestLog.GetNextWaypoint`, `C_QuestLog.GetNextWaypointForMap`, `C_QuestLog.GetNextWaypointText`, `C_QuestLog.GetQuestObjectives`, `C_QuestLog.GetMapForQuestPOIs`, `C_QuestLog.GetLogIndexForQuestID`, `C_QuestLog.IsOnMap`, `C_Map.GetMapInfo`, `C_Map.GetBestMapForUnit`, `C_SuperTrack.GetSuperTrackedQuestID`(11개).
- 따라서 **1단계는 호출 이름만(인자 없이) 빈도로 남기는 로그를 추가**하는 것입니다(§5, P0).
  거부 목록을 새로 채우면 막히는 호출이 생기므로, 사용량 없이 `enforce`로 가면 막힌 호출을 모른 채 기능이 줄 수 있습니다.

### 3.5 서비스·애드온 불일치 감사 (L2 요청 경로 중심)

사용자 지시에 따라 비교 대상은 "서비스가 요청 경로에서 `is_allowed(full, entry, args)`를 부르는 것"(`game_mcp.py` `GameServer._prepare`, `rpc_bridge.py` `RpcBridge._scan`)과 "애드온 `A.RpcAllowed(full, args, n)`"입니다.
애드온 내부 사용(L1)은 비교 대상이 아니다.

**차이 시험 1(카탈로그 항목 없음)** `[관찰]`: 임시 스크립트가 `run_tests.py`의 mock으로 `Rpc.lua`+`RpcDeny.lua`를 lupa에 올려, 카탈로그 5147 + 위키 7770 + 비정상 이름 16개의 합집합 **7861개 이름 × 인자 10종**(없음, `[]`, `["player"]`, `["target"]`, `["Dalaran"]`, `[1]`, `["accountName"]`, `["uiScale"]`, `["party1"]`, `["Player-1-ABC"]`) = 78,610건에서 `is_allowed(name, None, args)`(R10 대체는 `RPC_DENY` 목록으로 맞춤)와 `RpcAllowed`의 `(허용, reason)`을 비교했습니다.
비정상 이름 16개는 `_G.x`, `a.b.c`, `Get Foo`, `GetÅ`, `C_Map.pcall`, 빈 문자열, `.`, `C_Map.`, `.GetX`, `GetX.`, `C_Map..GetMapInfo`, `1Get`, `Get-Foo`, 끝 개행 `GetFoo\n`, 끝 공백 `C_Map.GetMapInfo `, `C_Map.load`입니다.
**78,600건이 일치하고 10건이 다르며, 10건은 전부 `GetFoo\n` 하나입니다**: 서비스는 `FORMAT_RE`(`^…$`를 `match`로 적용)의 `$`가 끝 개행 앞에서도 맞아 형식 검사를 통과시키므로 7건은 `ok:uncataloged`로 허용하고 3건은 다른 사유로 거부하는 반면, 애드온은 10건 모두 `format`으로 거부합니다.
`rpc_bridge.py`의 `API_RE`도 같은 방식입니다.
애드온이 최종 권한이라 실행되지 않으므로 노출은 없습니다.
생성 상수는 같습니다(`RPC_DENY_IDENT` 15 = `api_deny_ident.json` 15, `RPC_DENY` 119 = `deny_extra.json` 119).

**차이 시험 2(서비스 실제 경로, 카탈로그 항목 포함)** `[관찰]`: 현재 코드로 `guidOrPlayer`/`identityFields` 플래그를 다시 계산한 카탈로그 5147개 항목 × 위 인자 10종 = 51,470건에서 `is_allowed(full, entry, args)`와 `RpcAllowed`를 비교했습니다.
서비스 허용 & 애드온 거부 0건, 서비스 거부 & 애드온 허용 432건입니다(R6 `restricted` 193, R9b 다른 유닛 인자 232, R7 `environment` 7).
이 비대칭은 카탈로그 전용 규칙이 서비스에만 있어서 생기며 의도된 것입니다.
서비스가 `api_catalog.lookup`으로 실제로 쓰는 저장본 `catalog.json`의 항목으로 같은 시험을 해도 수치가 같습니다(0건, 432건).

**기존 시험의 범위**: `run_tests.py`의 `rpc_rules`는 입력 288개(CASES 109 + BLOCK_EXAMPLES 63 + IDENT_REPRO 19 + RULE_VECTORS + 생성 목록 표본)를 대조하고, CVar 허용 목록·식별 낱말·R5b 예외 목록·`RPC_DENY_IDENT`가 Python과 같은지도 검사합니다.
80자 문자열 경계(영문과 한글 80·81자)도 벡터에 있습니다.
위 대량 차이 시험은 기존 시험에 없습니다.

**분기가 생길 수 있는 곳**

| # | 곳 | 설명 |
|---|---|---|
| 1 | 카탈로그 항목 규칙 R6, R7, R9b | 서비스만 검사. 애드온은 `restricted`/`SecureOnly` 함수를 호출 시도하면 클라이언트 오류(`error`)로 끝납니다. 서비스 우회 경로가 없으므로 노출은 서비스 검사에 달려 있습니다(API_RULES.md 명시) |
| 2 | R10 vs `RPC_DENY` | 애드온은 카탈로그 빌드가 만든 목록 사본. 카탈로그를 다시 빌드하고 `gen_rpc_deny.py`를 돌리지 않으면 서비스(플래그)와 애드온(목록)이 달라집니다. `--check` 옵션은 있으나 CI(`.github/workflows/pages.yml`은 사이트 검사와 사이트 시험 둘만 돌립니다)에 연결되어 있지 않습니다 `[관찰]`. `rpc_rules`는 `data/`가 있을 때만 `deny_extra.json`과 대조합니다 |
| 3 | 저장된 카탈로그의 규칙 버전 | 서비스는 `catalog.json`의 저장된 `allowed`/`reason`을 `search`에서 쓰고(`search`는 `e["allowed"]`로 거름) `is_allowed`는 재계산합니다. 저장 값과 재계산 값이 140개 다르고(사유 기준) 그중 114개는 저장 값이 허용이라 `wow_api_search`에 나오지만 호출하면 거부됩니다 `[관찰]` |
| 4 | `ok` vs `ok:uncataloged` | reason 문자열이 다릅니다. 같은 허용이지만 로그 비교 시 혼동 |
| 5 | 문자열 길이 | Python `len`(문자), Lua `A.Utf8Len`. 시험 벡터에 영문·한글 80·81자 경계가 있습니다 `[관찰]` |
| 6 | 이름 끝 개행 | 서비스의 `FORMAT_RE`·`API_RE`는 `$` 때문에 끝 개행이 붙은 이름을 형식 통과로 봅니다. 애드온은 `format`으로 거부합니다(§3.5 차이 시험 1) `[관찰]` |
| 7 | 서비스 쪽 사전 필터 | `rpc_bridge.py`의 `FORBIDDEN_PARTS`는 14개, `api_catalog.py`는 16개(`dofile`, `require` 추가)입니다. 브리지에서는 `check`가 이어서 거부하므로 결과는 같습니다. `make_rpc`가 `check=None`이 되는 경우에도 MCP 서버 쪽 `_prepare`의 `is_allowed`와 애드온이 두 이름을 거부하므로 노출은 없고 브리지 단계의 방어만 줄어듭니다 `[관찰]` |
| 8 | 규칙 변경 반영 순서 | 주석과 `API_RULES.md`가 "표, 파이썬, 애드온을 함께 고친다"를 사람에게 맡김. 이번 사전은 이 수동 동기화를 생성 단일 원천으로 대체합니다 |

### 3.6 `pid`(캐릭터 구분 키)의 현재 상태 `[관찰]`

`A.Pid()`는 `UnitGUID("player")`에 **32비트 FNV-1a(솔트 없음)** 를 적용한 8자리 16진입니다(`State/State.lua`).
서비스 쪽 프로필 파일 이름(`data/ask/profiles/<pid>.json`)과 RPC 결과 캐시 키(`<pid>|api:…`)로 쓰입니다.
32비트라 충돌이 약 6만 개 캐릭터 규모에서 현실적이고, 솔트가 없어 GUID 공간(서버 번호 + 순번)을 전수 대입하면 역추적할 수 있습니다 `[추정]`.
현재는 이 값이 PC 밖으로 나가지 않으므로 문제 없으나, "해시 처리 후 전달 허용"을 확정하면 §4.4의 솔트 HMAC으로 교체해야 합니다.

## 4. 설계

### 4.1 위협 모델: 두 계층

| 계층 | 호출 주체 | 데이터 경로 | 막을 것 | 허용 폭 |
|---|---|---|---|---|
| **L1 애드온 내부** | 애드온 코드(`dev/WowfAsk/**`)가 자기 로직으로 호출 | 게임 프로세스 안 → (변환 후) 로그 프레임·SavedVariables → 서비스 | 원본 식별자가 로그·서비스 DB로 새는 것(방출 시점 변환). 호출 자체는 막지 않습니다 | **제한 없음**(결정 2026-12-05). 클라이언트가 거부하는 함수는 어차피 실패하므로 표시만 합니다 |
| **L2 서비스 요청(RPC)** | 모델이 `wow_call`/`wow_batch`로 요청 | 모델 → 서비스 → 슬롯 → 애드온 실행 → 결과 → **모델 입력** | 모델 API로 나가는 모든 것: 식별자, 사회·통신, 계정·결제, 쓰기, 비용 | **기본 허용 + 블랙리스트**(결정 2026-12-05). 거부 목록에 없고 읽기 구조 규칙을 통과한 호출만 허용 |

원칙:

1. L1은 "호출해도 PC 밖으로 나가지 않는다"는 전제 위에 있으므로 **호출을 막지 않습니다.**
   쓰기·행동 동사(`Cancel*`, `Set*`, `Use*` 등)도 L1에서는 제한하지 않고 사전에 `write_verb` **태그만** 남깁니다(감사·코드 리뷰에서 눈에 띄게 하는 용도).
   클라이언트가 거부하는 호출(`restricted`, 전투 중 보호 함수)은 `blocked_client`로 표시해 폴백을 쓰게 합니다.
   식별 데이터는 **호출이 아니라 방출(emit) 시점**에 필드 단위 변환으로 막습니다(§4.4).
2. L1 데이터가 서비스로 가는 순간부터 L2의 정책이 아니라 `xform_l1`이 적용됩니다(서비스는 받은 값을 DB에 쌓고, 모델 입력은 L2/프롬프트 단계가 따로 거릅니다).
3. L2는 L1과 독립입니다.
   L1이 어떤 API를 써서 얻은 값이 서비스 DB에 있어도 모델이 같은 API를 직접 부를 수 있다는 뜻이 아니다.
   L2 허용 폭은 L1보다 좁습니다.
4. 사전 판정은 항목마다 L1과 L2를 각각 갖습니다.
   서비스와 애드온은 같은 생성 산출물을 읽습니다(§4.7).
5. L2 호출은 모두 서비스가 만듭니다(슬롯은 백엔드만 씁니다).
   따라서 **서비스 검사가 즉시 적용되는 1차 방어선**이고 애드온 검사는 2차 방어선입니다.
   거부 목록 핫픽스는 서비스만 갱신하면 즉시 효력이 있습니다(§4.6).

### 4.2 규칙 체계와 번호

**모델(결정 2026-12-05)**: L2는 "**거부 목록에 없고 읽기 구조 규칙을 통과한 이름은 허용**"입니다.
사전이 하는 일은 (i) 전수 인덱스, (ii) 거부 항목(규칙 번호, 이유 코드, 검수 상태)과 조건부 항목 관리, (iii) 구조 규칙의 정확 일치 예외 관리, (iv) 규칙 버전과 해시 보유입니다.

**원칙**: (i) 모든 판정은 규칙 하나로 설명합니다(`rule_id`).
허용도 `A01`/`A02`로 설명합니다.
(ii) 같은 입력은 같은 결과입니다(분류는 빌드 때 한 번, 런타임은 조회와 짧은 구조 규칙뿐).
(iii) 규칙은 번호 순서로 평가하고 처음 걸린 규칙이 판정과 이유 코드를 정합니다.
나중 규칙에 또 걸리는 것은 `also_rules`에 기록만 합니다.
(iv) 거부 규칙이 허용 규칙보다 앞섭니다.
(v) 예외는 규칙이 아니라 **항목별 오버라이드**(`overrides.json`, 근거·검수자·날짜 필수)로만 둡니다.

**구조 규칙 S (빌드와 런타임이 같은 코드·같은 생성 상수를 씁니다)** — 이름만으로 판정합니다.
현행 R3~R5b의 정리판이며 CamelCase 낱말 경계로 비교합니다.

| 번호 | 규칙 | 거부 reason |
|---|---|---|
| S1 | 함수 이름의 **첫 CamelCase 낱말**이 읽기 동사 집합(`verbs.json`의 `read`: 현행 접두 `Get, Is, Has, Can, Does, Find, Num, Count, Lookup, Unit`, `RequestLoad`는 두 낱말 조합)에 있어야 합니다. `Cancel`은 한 낱말 `Cancel`이지 `Can`이 아니다. `Cannot` 같은 읽기 낱말은 집합에 명시해 추가합니다 | `name_pattern` |
| S2 | `Unit` 접두 이름의 두 번째 낱말이 쓰기 동사(`verbs.json`의 `write`)이면 거부(`UnitSwitchToVehicleSeat`) | `write` |
| S3 | 차단 접두·네임스페이스(현 `BLOCK_PREFIXES` 63개를 `rules.json`으로 이관해 생성): 친구, 길드, 우편, 채팅, 경매, 거래, 커뮤니티, 일정, 파티, PvP, 음성, 신고, 해설자, 툴팁 등 | `blocked:<접두>` |
| S4 | `Unit*Name*` 거부, 조회(`Get`/`Find`/`Lookup`) 이름의 식별 낱말(`Guild, Realm, Leader, Roster, Applicant, Owner, Author, Sender, Petition, Neighborhood, AutoComplete, Inspect`) 거부. **정확 일치 예외 목록**(`name_except`)이 이 규칙만 풀 수 있습니다(현행 `IDENT_NAME_EXCEPT` 4개 `GetQuestLogLeaderBoard`, `GetNumQuestLeaderBoards`, `GetInspectSpecialization`, `C_SpecializationInfo.GetInspectSpecialization`을 그대로 옮깁니다) | `ident_name` |

**분류 규칙 C (빌드 때, 문서화된 함수에 대한 거부 목록 채우기)** — 서명·플래그·반환 필드 구조를 보고 **거부 항목을 만듭니다.**
결과는 `api_decisions`에 거부(`deny`)와 태그로 저장되고 서비스·애드온 산출물로 나갑니다.
구조 규칙만으로는 못 거르는 것(반환 필드 단위 식별, 문서에 드러난 쓰기·결제)이 대상입니다.

| 번호 | 조건 | L2 효과 | L1 효과 | 이유 코드 |
|---|---|---|---|---|
| C01 | 문서 `HasRestrictions`, `Environment`가 `All`/`Client`가 아님, 금지 경로(`_G`, `loadstring` 등), 형식 위반 | deny | `blocked_client` 표시 | `secure`, `format`, `forbidden_path` |
| C02 | 사회·통신 네임스페이스(S3에서 못 잡은 것 포함) | deny | `ok_xform`(반환 이름·내용 `forbid`) | `social` |
| C03 | 계정·결제·상점·보안(`C_CatalogShop`, `C_AccountStore`, `C_StorePublic`, `C_WowToken*`, `C_SecureTransfer`, `C_BlackMarket`, 계정 잠금 등) | deny | `ok`(수치·불리언) 또는 `ok_xform` | `account_pay` |
| C04 | 반환 필드 중 `ident_class`가 `other_name`, `guid_other`, `char_name_self`, `account`, `realm`, `free_text_unknown`인 것이 있고 최상위 반환이거나 필드 단위 `drop`이 불가 | deny | `ok_xform` | `identity` |
| C05 | 같은 조건이지만 문제 필드가 구조체 하위 필드라 `drop` 가능 | `allow_if`(결과 정책 `drop: [경로…]`) | `ok_xform` | `identity_droppable` |
| C06 | 쓰기·행동 동사 낱말이 있고 문서상 반환이 없음(`Cancel*`로 S1에 이미 걸리는 것 외: 낱말 경계를 통과한 `Get…Set…`류 등) | deny | `write_verb` 태그만 | `write` |
| C07 | 서버 요청·비동기 부수효과(반환 없는 `Get*`, `RequestLoad*` 외 `Request*`) | deny(예외: `RequestLoad*` 4개는 `allow_exact`, 숫자 인자 하나) | `ok` | `server_request` |
| C08 | 장치·환경 정보(`C_AddOns`, `C_VideoOptions`, `C_MacOptions`, `C_GamePad`, `C_GamepadUI`, `C_KeyBindings`, `C_ClickBindings`, `GetFonts` 등) | deny | `ok` | `device` |
| C09 | 비용 큼(`GetAll*` 같은 전체 순회, 반환 목록이 큼) | deny 또는 `allow_if`(결과 크기 상한) | `ok` | `bulk` |
| C10 | 문서 없음 | **거부하지 않습니다.** `undocumented` 태그를 붙이고 LLM 검수의 우선 대상으로 올립니다 | `ok` | (태그) |

C06~C09는 자동 후보이므로 §4.8의 LLM·사람 확정 전에도 거부 목록에 **임시(`pending`)로 등재**합니다.
거부 목록 항목은 값이 쌉니다(수요가 없는 항목을 막아도 기능 손실이 없음).

**기본 허용 규칙**

| 번호 | 규칙 | 이유 코드 |
|---|---|---|
| A01 | 위 S1~S4, C01~C09에 걸리지 않고 거부 목록에도 없습니다 → 허용 | `ok` (사전에 인덱스된 이름), `ok:unindexed`(인덱스에 없는 신규 이름, 로그 대상 §4.6) |
| A02 | 구조 규칙(S4)에만 걸리고 정확 일치 예외 목록에 있습니다 → 허용 | `ok:except` |

**실행 규칙(런타임, 서비스와 애드온 양쪽이 같은 짧은 코드, 생성 상수 사용)** — 번호 `X`.

| 번호 | 규칙 | 거부 reason |
|---|---|---|
| X01 | 이름 형식 `^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)?$`. 서비스는 전체 일치(`fullmatch`)로 적용해 끝 개행을 거부합니다(현행 `FORMAT_RE.match`와 `API_RE.match`는 `$`가 끝 개행을 통과시킵니다, §3.5) | `format` |
| X02 | 금지 경로 조각(`_G`, `loadstring`, `load`, `RunScript`, `getfenv`, `setfenv`, `rawget`, `rawset`, `getmetatable`, `setmetatable`, `pcall`, `xpcall`, `securecall`, `hooksecurefunc`, `dofile`, `require`) | `forbidden_path` |
| X03 | **거부 목록 조회**(정확 이름과 차단 접두). 걸리면 거부. 서비스는 사전의 `rule_id:reason_code`를 reason으로 돌려주고 애드온은 같은 코드를 상수로 가집니다 | `dict:<rule_id>:<code>` |
| X04 | 구조 규칙 S1, S2 (낱말 경계) | `name_pattern`, `write` |
| X05 | 구조 규칙 S4(식별 낱말), 단 정확 일치 예외 목록이면 통과 | `ident_name` |
| X06 | 조건부 허용 `cond_json`: 인자 허용 집합(`GetCVar*`는 `cvar_allow` 25개), 숫자 범위, 인자 개수 | `cond:<code>:<i>` |
| X07 | 인자 형식(현 R8: nil, 불리언, 유한 숫자, 80자 이하 문자열, 숫자 배열 20개 이하) | `arg_*:<i>` |
| X08 | 유닛 인자: 유닛 자리는 `player`/`pet`만(현 R9a/b/c를 인자 `role`로 일반화), 문자열 전체가 다른 유닛 토큰이면 거부 | `other_unit:<i>` |
| X09 | 결과 정책: `drop` 경로 삭제, 자기 식별자 일치 값 가림(§4.6 M6), 크기 상한 | (거부 아님, `dropped=n` 기록) |

현재 규칙과의 대응: R1→X01, R2→X02, R4→S3/X03, R3·R5→S1·S2·S4(X04, X05, 낱말 경계로 정리), R5b→S4, R5c→X06, R10·R10b→C04/C05 거부 항목(X03), R6·R7→C01, R8→X07, R9→X08.
현행 방식과 가장 큰 차이는 **(i) 낱말 경계, (ii) 반환 필드 규칙이 빌드 때 거부 항목으로 바뀌는 것, (iii) 모든 판정이 번호와 이유 코드를 갖고 허용도 설명된다는 것**입니다.
서비스와 애드온의 이중 구현은 X01~X09와 구조 규칙(약 100줄)로 남고, 이름 목록·낱말·접두 상수는 `rules.json`에서 생성해 수동 동기화를 없앱니다.
일치 시험(§4.8-d)이 이중 구현을 상시 대조합니다.

### 4.3 스키마 초안 (SQLite, `tools/wowf_db` 스타일)

기존 `build.py`의 `SCHEMA` 스타일(문자열 `executescript`, `meta(key,value)`, `sources` 표, 색인 별도 선언)을 따릅니다.
새 모듈 `tools/wowf_db/apidict.py`가 `build.py`에 `--apidict` 단계로 붙습니다(다른 모듈 `leatrix.py`, `wowsims.py`, `foreverdb.py`와 같은 방식, 고정 sha는 `SOURCES.lock.json`에 추가).
로컬 DB(`data/db/local.sqlite`)는 생성물이라 커밋하지 않습니다.

```sql
CREATE TABLE api_sources(source_id TEXT PRIMARY KEY, kind TEXT, url TEXT, ref TEXT, sha TEXT, license TEXT,
                         accessed TEXT, n_items INTEGER, note TEXT);
CREATE TABLE api_functions(
  full TEXT PRIMARY KEY, ns TEXT, name TEXT, kind TEXT,            -- namespaced | global
  in_blizz_doc INTEGER, in_ketho INTEGER, in_wiki_forever INTEGER, -- 출처별 존재
  doc_text TEXT, purpose_ko TEXT, category TEXT,                    -- 용도(검수가 채움)
  ttl_class TEXT, flags_json TEXT,                                  -- restricted, environment, secret* 등
  tags TEXT,                                                        -- write_verb|undocumented|social|account_pay|device|identity …(표시용)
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
-- L1 verdict: ok|ok_xform|blocked_client (제한 없음, 표시만)     L2 verdict: allow(기본, 인덱스 항목은 A01/A02)|allow_if|deny
-- review_state 추가 값: pending(검수 대기 임시 거부)
CREATE TABLE api_impl(full TEXT PRIMARY KEY, l1_state TEXT, addon_files TEXT, since_dict TEXT, note TEXT);
-- l1_state: unused|planned|implemented|deprecated  (애드온 코드가 이 API를 쓰는지)
CREATE TABLE api_review_log(full TEXT, run_id TEXT, reviewer TEXT, model TEXT, input_hash TEXT,
                            verdict TEXT, category TEXT, identity_risk TEXT, purpose TEXT, reason TEXT, confidence REAL);
CREATE INDEX api_functions_ns ON api_functions(ns);
CREATE INDEX api_decisions_verdict ON api_decisions(layer, verdict);
CREATE INDEX api_review_full ON api_review_log(full);
```

`meta`에는 `dict_version`(예 `2026.12.1`), `dict_hash`(생성 산출물의 정규화 해시), `rules_version`, 각 원천 sha를 둡니다.

**표와 커밋 파일의 역할 분리**

| 종류 | 위치 | 커밋 | 내용 |
|---|---|---|---|
| 규칙·동사 사전 | `tools/wowf_ask/api_dict/rules.json`, `verbs.json` | 예 | 사람이 쓰는 규칙(§4.2), 차단 접두, 식별 낱말, 낱말 분류(read/write) |
| **검수 결과** | `tools/wowf_ask/api_dict/review/<ns 또는 g>.json` | 예 | LLM·사람 판정(함수별 `purpose`, `category`, `identity_risk`, `verdict`, `reviewer`, `input_hash`). 생성물이 아니라 검증된 결과 |
| 오버라이드 | `tools/wowf_ask/api_dict/overrides.json` | 예 | 거부 항목 핫픽스(`deny`), 정확 일치 예외(`name_except`, `allow_exact`), 조건, `xform`, L1 구현 상태. 근거 필수 |
| 원천 사본·카탈로그 | `data/ask/api/` | 아니오 | 지금과 같음(고정 sha로 재생성) |
| DB | `data/db/local.sqlite` | 아니오 | 위 표 전체 |
| **서비스 산출물** | `tools/wowf_ask/api_dict.json`(JSON, 이름 → `[verdict, rule, reason, cond, drop]`) | 예(생성물이지만 서비스·애드온 일치 시험을 위해) | `gen_api_dict.py --check`로 신선도 검증 |
| **애드온 산출물** | `dev/WowfAsk/Query/ApiDict.lua` | 예 | 아래 4.7 |

생성물을 커밋하는 이유: 지금의 `RpcDeny.lua`, `api_deny_ident.json`과 같습니다.
데이터(`data/`)가 없는 새 환경에서도 테스트가 돕니다.
검수 결과는 원천(`rules` + `review` + `overrides` + 고정 sha된 문서)에서 결정적으로 합성되므로 생성물은 재현 가능합니다.

### 4.4 서비스 전달 시 변환(identity transform)과 해시 규칙

**필드 단위 열 `xform_l1`**(애드온이 값을 로그 프레임·SavedVariables로 내보낼 때 적용).
`api_returns`의 `path`는 반환 위치(`2`, `info.name`, `members[].name`)입니다.

| 값 | 의미 | 허용되는 `ident_class` |
|---|---|---|
| `pass` | 그대로 전달 | `none`, `self_attr`(자기 캐릭터 레벨·직업·종족 등), 비식별 `free_text` |
| `hash` | 솔트 HMAC 구분 키로 변환해 전달(원본은 전송·저장 금지). **DB 구분 키 용도로만** | `guid_self`, `account` |
| `drop` | 필드를 보내지 않음 | 모든 식별 클래스 |
| `forbid` | 애드온 코드가 이 값을 읽어 전송 경로에 넣는 것 자체를 금지(코드 검사 대상) | `other_name`, `guid_other`, `char_name_self`, `realm`, 사회·통신 내용 |

`char_name_self`(자기 캐릭터 이름)는 `hash`가 아니라 `drop`/`forbid`입니다.
이름은 DB 구분이 필요하면 `guid_self`의 해시를 쓰면 되고, 이름은 사용자에게 보여 줄 때만 로컬 애드온 UI에서 씁니다.
**이름 문자열은 어떤 형태로도 모델 입력에 들어가지 않습니다.**
`xform_l2`는 모델 결과용이며 `pass`/`drop`만 있습니다(해시는 모델에 주지 않습니다).

**해시 규칙(`ck`: 캐릭터 구분 키, 도메인 `char`)**

| 항목 | 규칙 |
|---|---|
| 입력 | `UnitGUID("player")` 문자열 그대로(예 `Player-<서버>-<16진>`). 이름은 쓰지 않습니다(개명·이전으로 바뀜). 도메인 접두를 넣어 키 용도 간 값이 겹치지 않게 합니다 |
| 함수 | `HMAC-SHA256(pc_salt, "wowf-id|v1|" + domain + "|" + raw)`의 앞 12바이트를 소문자 base32(20자) + 도메인 한 글자 접두(`c_`, `a_`). 96비트라 충돌은 현실적으로 없습니다 |
| 솔트 `pc_salt` | 서비스가 최초 실행 때 `secrets.token_bytes(32)`로 생성(`data/ask/` 아래, 커밋 금지), 핸드셰이크(§4.5)로 애드온에 한 번 전달하고 애드온은 `WowfAskDB`(SavedVariables)에 저장. **솔트는 PC 밖으로 나가지 않고 로그 프레임에도 싣지 않습니다.** 사용자가 `--rotate-salt`로 교체할 수 있고 교체하면 모든 구분 키가 바뀝니다(연속성 끊김, 문서화) |
| 재현성 | 같은 PC·같은 솔트·같은 GUID → 같은 키(결정적). 다른 PC는 다른 솔트라 키가 다릅니다 |
| 역추적 불가 | GUID 공간(서버 번호 × 순번)은 작아 **솔트 없는 해시는 전수 대입으로 복원됩니다**(현 `pid` FNV-1a 32비트가 그렇습니다 §3.6). 솔트가 비밀이면 HMAC은 복원할 수 없습니다 `[추정, 표준 성질]`. 솔트가 해시와 함께 유출되면 대입이 가능하므로 솔트 비유출이 안전의 전제입니다 |
| 계정 키 `ak` | 계정 식별 API 없이도 구분 가능: **계정 단위 SavedVariables(`WowfAskDB`는 `WTF/Account/<계정>/SavedVariables`에 저장됨 `[인용: docs/04-wtf-savedvariables.md 계정 공용 SavedVariables]`)에 첫 로드 때 난수 `acct_nonce`를 만들어 저장**합니다. 같은 계정의 캐릭터는 같은 파일을 보므로 같은 `acct_nonce`를 얻습니다. 해시할 원본 식별자가 없고 API도 필요 없습니다. 계정 이름·BattleTag·이메일은 어떤 경로로도 읽지 않습니다 |
| 계정 키 한계 | SavedVariables를 삭제·이전하면 키가 바뀝니다 `[미검증: 계정 폴더 이동 시 동작]`. 안정성이 더 필요하면 서비스가 `acct_nonce`를 DB에 저장해 두었다가 재설치 때 되돌려 보냅니다(핸드셰이크 필드 `an`) |
| 구현 | WoW Lua 5.1에는 SHA-256이 내장되어 있지 않습니다 `[미검증]`. `bit` 라이브러리로 순수 Lua 구현(약 100줄)을 `Core/Hash.lua`에 두고 서비스 Python `hmac`과의 일치를 대조 시험합니다. 호출은 로그인·`HELLO` 때 1회이고 캐릭터당 값이 하나라 성능 영향은 작습니다 `[추정, 인게임 측정 필요]` |
| 기존 `pid` | 호환을 위해 병행합니다. 새 필드 `ck`를 `HELLO`·`Q`·`STATE`에 추가하고, 서비스가 `pid`→`ck` 매핑을 한 번 만든 뒤 `pid`를 제거합니다(P6) |

**결정(2026-12-05)**: 해시 처리한 구분 키(`ck`, `ak`)가 서비스 DB·프로필로 전달되는 것은 허용입니다.

### 4.5 사전 상태 핸드셰이크와 애드온 분기

사전은 빌드 산출물이므로 런타임에 내려받지 않습니다.
서비스와 애드온은 **같은 `dict_version`/`dict_hash`를 서로 알려 주고** 분기합니다.

| 단계 | 방향 | 내용 |
|---|---|---|
| H1 | 애드온 → 서비스 `HELLO` | 기존 필드(`build`, `slots`, `ver`, `slots_loaded`, `t_epoch`, `caps`와 선택 필드 `col`, `pid`, `bld`(애드온 빌드 리비전), `reload_before`, `reload_after`, `A.SendHello`)에 `dv`(사전 버전), `dh`(사전 해시 앞 16자) 추가. 기능 유무를 알리는 `caps`(`wp1;owm1;…`)는 서비스 `parse_caps`가 읽는 0/1 목록이라 버전·해시는 별도 필드로 둡니다. 사전이 없는 애드온은 이 필드를 보내지 않습니다 |
| H2 | 서비스 판정 | `dh`가 서비스 사전과 같음 → `sync`. 다르고 `dv`가 더 낮음 → `addon_old`. 더 높음 → `addon_new`. 필드 없음 → `legacy` |
| H3 | 서비스 → 애드온 슬롯(`status="dict"`) | `mode`(`enforce`/`shadow`/`legacy`), 서비스 `dv`, 필요하면 `pc_salt`(최초 1회), `an`(계정 난수 복구) |
| H4 | 모드별 동작 | `sync`: 서비스와 애드온이 같은 거부 목록·구조 규칙을 씁니다. `addon_old`/`legacy`: 서비스가 **L2를 구규칙(`is_allowed`)과 새 판정의 합집합 거부**로 요청합니다(한쪽이라도 거부면 거부, 거부 목록 중심이므로 이 방향이 안전합니다). `addon_new`: 서비스는 자기 거부 목록으로 1차 검사하고 애드온의 더 새로운 목록이 2차로 거릅니다. `shadow`: 새 판정과 구규칙을 둘 다 계산해 불일치를 로그에 남기고 **구규칙으로 실행** |

**애드온의 분기 방식(코드 구현 때)**: 사전 항목에는 `api_impl.l1_state`가 있습니다.
애드온 코드가 새 API를 쓰려면 (1) 사전 오버라이드에 L1 항목과 필드 `xform`을 추가하고 (2) 생성 시험이 통과해야 합니다.
코드 검사 시험(§4.8-f)이 `dev/WowfAsk/**`의 호출 이름을 뽑아 사전의 L1 표시를 대조합니다: `blocked_client` 호출이 폴백 없이 있으면 실패, `ok_xform` 항목의 반환값이 `A.Xform` 없이 방출되면 실패, `write_verb` 태그 호출은 **목록 보고만 합니다(실패 아님)**.
런타임 분기는 `ApiDict.l1[full]`(상태 코드 1글자)로 합니다: `blocked_client`면 호출을 생략하고 폴백을 씁니다(지금의 `fexists` 폴백과 같은 역할을 사전이 설명).
사전 미적용 구버전 애드온은 `legacy`로 취급합니다.

핸드셰이크 필드 추가는 계약 `docs/11-mvp-contract.md`에 새 절(현재 마지막은 42절 v13.17이므로 43절 이후)로 씁니다.
`HELLO` 추가 필드는 서비스 `on_hello`가 필요한 키만 `payload.get`으로 읽으므로 구버전 서비스가 무시합니다 `[관찰]`.
구버전 애드온이 새 서비스와 만나는 경우의 거동은 시험으로 확인합니다(P5).

### 4.6 기본 허용 + 블랙리스트 운영 설계 (결정 2026-12-05)

**결정**: default-deny는 채택하지 않습니다.
L2도 "거부 목록에 없고 읽기 구조 규칙을 통과한 것은 허용"입니다.
비교 근거는 다음과 같습니다(분석 기록).

| 항목 | 기본 허용 + 블랙리스트(**결정**) | 기본 거부 + 허용 목록(채택 안 함) |
|---|---|---|
| 신규·미문서 함수 | 구조 규칙을 통과하면 검수 전에 허용됨(**잔여 위험**) | 검수 전까지 거부 |
| 기능 손실 | 거의 없음. 거부 목록에 올린 항목만 막힘 | 신규·미검수 항목이 막혀 기능 감소 위험 |
| 유지 비용 | 거부 항목만 관리. 검수 대기가 기능을 막지 않음 | 허용 항목 수천 개를 근거와 함께 관리 |
| 설명 가능성 | 거부는 `rule_id`와 이유, 허용은 `A01`/`A02` | 허용에도 검수 증거 |
| 미탐 구조 | 구조 규칙·분류기가 놓친 위험이 통과 | 검수 오류로 한정 |

#### 4.6.1 잔여 위험 (문서에 명시)

| 번호 | 잔여 위험 | 현재 규모 |
|---|---|---|
| RR1 | 포에버 패치로 생긴 **신규 이름**이 검수 전에 구조 규칙만 통과해 허용됩니다 | 패치마다 발생. 크기 `[미검증]` |
| RR2 | **카탈로그 밖 함수**(문서 없음)는 반환 필드를 못 봐서 이름 규칙만으로 판정됩니다 | Ketho 포에버 목록 기준 카탈로그 밖 1863개 중 908개가 허용 상태 `[관찰]` |
| RR3 | 분류기·LLM이 놓친 **식별·쓰기·결제 함수**가 허용으로 남습니다 | 감사에서 카탈로그 안 허용 2557개 중 부적절 표본 다수(§3.2-a) `[관찰]` |
| RR4 | 반환 **자유 텍스트**에 다른 플레이어 이름이 섞입니다(위젯 텍스트, 설명, 툴팁) | 허용 중 `description` 79, `text` 29, `tooltip` 25(구조체 필드를 포함한 함수 수) `[관찰]` |
| RR5 | 거부 목록 갱신 지연(발견 → 등재 사이 호출이 통과) | 운영 절차로 줄임(§4.6.3) |

#### 4.6.2 완화책

| 번호 | 완화책 | 줄이는 위험 |
|---|---|---|
| M1 | **빌드 때 전수 분류로 거부 목록을 먼저 채웁니다**: 낱말 경계 수정만으로 `Cancel*` 18개(카탈로그) + 11개(카탈로그 밖)가 거부로 바뀌고, 쓰기 동사 C06(`UnitSwitchToVehicleSeat` 등), 상점·계정 C03(카탈로그 안 31개), 장치 C08(약 62개: `C_AddOns` 20, `C_GamePad` 10, `C_VideoOptions` 9 등 7개 네임스페이스 61개와 `GetFonts`), 채팅 말풍선 1개를 더해 **카탈로그 안 허용에서 거부로 바뀌는 항목이 약 100~120개** 나옵니다 `[추정]`(수치는 P2 diff 보고가 확정) | RR3 |
| M2 | **카탈로그 밖 함수도 인덱스**: Ketho 포에버 목록(전역 포함 6906개), 위키 호환 표(7094개), 인게임 census로 이름을 전수 인덱스하고 구조 규칙 + 이름 위험 낱말(위키 기준 카탈로그 밖 허용 911개 중 125개가 걸린 `Name, Guid, Friend, Mail, Chat, Party, Raid, Trade, Loot, Account, Store, Macro, Binding`)로 거부 후보를 채웁니다. 문서 없는 허용 후보는 LLM 검수 우선 대상 | RR2 |
| M3 | **신규 이름을 shadow 로그로 발견**: 런타임이 인덱스에 없는 이름을 구조 규칙으로 허용하면 `unindexed_allow` 한 줄을 남깁니다(이름, 횟수, 처음 본 시각, `dict_version`만. 인자·결과 없음) | RR1, RR5 |
| M4 | **임시 거부(`pending`)**: LLM 2회 불일치, 식별 위험 불명, 자동 후보(C06~C09)는 확정 전에도 거부 목록에 올립니다. 신규 이름 중 이름 위험 낱말이 있는 것도 즉시 `pending` | RR3, RR5 |
| M5 | **인자 제약 유지**: 유닛 인자는 `player`/`pet`만, 문자열 80자, 다른 유닛 토큰 거부. 반환이 다른 플레이어 정보를 담는 경로가 인자로 먼저 막힙니다 | RR3, RR4 |
| M6 | **결과 안전망**: 결과 JSON을 서비스로 보내기 전에 애드온이 **자기 식별자**(자기 캐릭터 이름, 서버 이름, GUID 문자열)와 정확히 같은 문자열 값을 `<redacted>`로 바꾸고, 문자열 하나 80자·결과 6000바이트 상한을 유지합니다. 다른 플레이어 이름은 일반적으로 못 잡습니다(한계) `[추정]` | RR3, RR4 |

M6의 한계: 다른 사람의 이름은 정확 일치 대상이 없어 걸러지지 않습니다.
RR4는 M5, C04의 `free_text_unknown` 거부, LLM 검수의 `identity_risk`로 줄이고 남는 부분은 위험으로 둡니다.

#### 4.6.3 운영 절차(신규 이름 발견 → 거부 목록 반영)

1. 서비스와 애드온 런타임이 `unindexed_allow`를 `data/ask/rpc_names.jsonl`에 집계합니다(이름, 횟수, 처음 본 시각, 사전 버전).
2. **발견 즉시 판정(자동)**: 새 이름이 이름 위험 낱말이나 쓰기 동사를 포함하면 서비스가 `pending` 거부로 등재합니다(`overrides.json`의 `deny` 항목, 서비스는 재시작 없이 파일 변경을 읽음).
3. **정기 검토**: 주 1회 또는 포에버 빌드 변경 시(HELLO `build`가 마지막 인덱스 빌드와 다름), 원천(Blizzard 문서, Ketho, 위키 표, census)을 다시 받아 **이름 diff**를 만들고 신규 이름을 분류기 + LLM(§4.8)으로 검수합니다.
4. 결과를 `review/*.json`과 `overrides.json`에 커밋하고 사전을 재생성합니다.
   서비스가 즉시 읽고, 애드온 산출물은 다음 애드온 릴리스에 반영됩니다(1차 방어선이 서비스이므로 지연이 노출을 만들지 않습니다).
5. 같은 이름이 `unindexed_allow`에 계속 나오면 인덱스가 낡은 것이므로 재빌드합니다.

| 항목 | 규칙 |
|---|---|
| 버전 | `dict_version = YYYY.MM.N`(전체 재빌드마다 N 증가), 거부 목록만 바꾼 핫픽스는 `YYYY.MM.N+hK`. `dict_hash`는 정규화한 산출물의 해시 |
| 갱신 주기 | 포에버 빌드 변경 시 즉시, 그 밖에는 주 1회 `unindexed_allow` 검토, 규칙 변경 시 `rules_version` 증가와 전체 재빌드 |
| 서비스 반영 | 파일 변경 즉시(재시작 불필요), `api_dict.json`의 `dict_hash`가 바뀌면 로그에 한 줄 |
| 애드온 반영 | 다음 애드온 릴리스. 서비스는 `HELLO`의 `dh`로 애드온 버전을 알고 `addon_old`이면 서비스 판정만 신뢰 |
| 감시 | `gen_api_dict.py --check`(산출물 신선도)와 일치 시험을 CI 대상으로 |

#### 4.6.4 이행 단계 (거부 목록 중심)

1. P2: 새 분류기와 구조 규칙(낱말 경계)으로 **현행 `is_allowed`와의 diff 보고**를 만듭니다.
   보고는 세 갈래입니다: (가) 새 거부(현행 허용): M1의 약 100~120개, (나) 새 허용(현행 거부): 없어야 함.
   `Should*` 등 읽기 동사 약 130개는 P3 검수 후 항목별 `allow_exact`로만 풉니다(동사 집합 자체는 넓히지 않음), (다) 사유만 바뀜.
2. P4 `shadow`: 서비스가 **새 판정과 구규칙을 동시에 계산하고 구규칙으로 실행**합니다.
   (가)·(나) 불일치를 로그에 남기고 목록과 일치하는지 확인합니다(의도한 차이 외 0건이 목표).
3. P7 `enforce`: (가)를 사람이 한 번 승인(항목 약 100~120개를 규칙별로 묶어 보여 줌)한 뒤 새 판정이 실제 결정을 합니다.
   구규칙은 `legacy`·`addon_old` 합집합 거부에만 씁니다.
4. 기존 시험(CASES, BLOCK_EXAMPLES, IDENT_REPRO)은 새 판정의 허용·거부 기대로 그대로 이관합니다.
   모델 프롬프트의 API 예시(`claude_runner.GAME_PROMPT`)는 골든 허용 목록에 넣습니다.
   `wow_api_search`의 `e["allowed"]` 저장 값 의존은 사전 조회로 교체해 §3.5-3의 차이(저장 값 허용 114개가 거부되는 경우)를 없앱니다.

### 4.7 산출물과 크기

- **서비스**: `tools/wowf_ask/api_dict.json`.
  전수 인덱스(이름 → `[verdict, rule, reason, tags, cond, drop]`) 약 7170개, 약 0.5MB.
서비스가 `is_allowed`를 이 조회 + 구조 규칙으로 바꿉니다.
  `search`용 서명·설명은 계속 카탈로그(`data/ask/api`)에서 읽습니다.
- **애드온**: `dev/WowfAsk/Query/ApiDict.lua` 생성 파일 하나(`RpcDeny.lua`를 대체).
  내용은 **거부 항목(정확 이름, 이유 코드 1~2글자), 차단 접두, 조건부 항목(`API_COND`, `API_DROP`), 구조 규칙 상수(읽기·쓰기 동사, 식별 낱말, 정확 일치 예외)**입니다.
  허용 항목은 싣지 않습니다(허용이 기본이므로).
  거부 이름은 네임스페이스 접두(`C_Club`, `C_AuctionHouse` 등)로 덮이는 것이 많아 정확 이름 목록은 줄어듭니다.
- **크기 측정**: 6906개 이름 전부를 1글자 코드와 함께 담은 샘플 표가 285,525바이트, lupa(PUC Lua 5.1, 이 PC) 로드 6.95ms/회 `[관찰]`.
  거부 항목만 담으면 그 절반 이하로 보이며 접두로 덮이는 항목을 빼면 **약 50~150KB**, 로드 약 1~4ms `[추정]`.
  게임 안 로드 시간은 `[미검증]`(측정 방법: `ApiDict.lua` 앞뒤에 `debugprofilestop()`, 로그인 시 `/reload` 5회 평균, 목표 30ms 이하).
  메모리는 약 0.1~0.4MB `[추정]`.
- 애드온의 L1 표는 별도이며 `api_impl`의 `implemented`/`planned` 항목(약 145개)만 담아 크기가 무시할 수준입니다(§4.5의 `ApiDict.l1[full]`은 이 표).

### 4.8 검수 파이프라인

대상: 전수 ∪ = 카탈로그 5147 ∪ Ketho 포에버 6906 ∪ 위키 포에버 7094의 합집합(7169개, 중복 제거).
블랙리스트 모델에서 검수의 목적은 **"구조 규칙을 통과해 지금 허용 상태인 이름 중 거부 목록에 올릴 것을 찾는 것"** 입니다.

**(a) 결정적 구조 분석(전수, LLM 없음)**.
입력: 서명, 인자·반환 타입, 플래그, 이름 CamelCase 낱말, 네임스페이스, 구조체 재귀 필드.
출력: S1~S4와 C01~C10 중 걸린 규칙, `also_rules`, 태그(`write_verb`, `undocumented`, `social`, `account_pay`, `device` 등).
구조 규칙·C01~C09에 걸린 이름은 규칙 자체가 판정이고 용도는 이름·서명에서 자동 기술합니다(검수 상태 `auto`).
걸리지 않은 이름이 **LLM 검수 대상**이며 현재 기준 2557(카탈로그 `ok`) + 카탈로그 밖 908~911 = **약 3470개**이고 M1로 거부가 되는 약 100~120개를 빼면 약 3350개입니다 `[추정]`.

**(b) LLM 검수(구조 규칙 통과 이름)**.
입력 한 항목: 전체 이름, 서명(인자 이름·타입), 반환 필드 트리(이름·타입), Blizzard 문서 설명(있으면), 플래그.
문서가 없는 이름은 위키 함수 페이지(§3.3의 `Special:Export` 배치, 접근 방식 제한은 §3.3 참고)를 **판정 입력**으로 추가합니다.
**위키 텍스트 처리 규칙(한 줄 확정)**: 위키는 `ai-input`이 미지정이므로 **본문을 인용·요약해 어디에도 옮기지 않고, 출력의 `reason`·`evidence`에는 판정 근거 키워드(예: "returns party member names")만 기록하며, 커밋되는 `purpose`는 Blizzard 문서와 서명만으로 씁니다**(선택 (a), 권고안, 위키 사본·추출 텍스트는 `data/`에만 두고 커밋하지 않습니다).
위키 텍스트를 모델 학습에 쓰지 않습니다(`ai-train=no` 준수).
출력(JSON 스키마 고정, 자유 텍스트 금지):

```json
{"full": "...", "purpose": "한 문장, 한국어(Blizzard 문서·서명에서만)", "category": "quest|map|item|spell|unit_state|ui_state|social|account|pay|write|device|other",
 "identity_risk": "none|self_only|possible_other|certain_other|unknown", "side_effect": "none|server_request|state_change",
 "verdict": "ok|deny|unsure", "evidence_keywords": ["..."], "confidence": 0.0}
```

프롬프트에는 규칙표(S, C)와 식별 클래스 정의, "거부 목록에 올릴 이유가 있는지만 판단하고, 애매하면 `unsure`"라는 지시를 둡니다.
같은 입력을 **독립 2회**(다른 순서·다른 배치 구성) 돌려 `verdict`/`identity_risk`/`side_effect`가 다르면 사람 큐로 올립니다.
모델은 구독 로그인 CLI(`claude -p`)를 쓰고 API 키는 쓰지 않습니다.
개발·테스트용 유료 호출 허용(프로젝트 방침, 사용자 결정 2026-12-05: 약 180호출).

비용·시간 `[추정]`: 배치 40개/호출, 항목 입력 약 150토큰 + 규칙 프롬프트 1.5K, 출력 항목당 약 70토큰 → 호출당 입력 약 7.5K, 출력 약 2.8K토큰.
3500개(상한) = 88호출/회, 2회 = 약 180호출, 합계 약 1.8M토큰.
호출당 30~60초이면 직렬 1.5~3시간, 6개 병렬 약 20~30분.
규칙 변경이나 문서 갱신 시에는 `input_hash`가 바뀐 항목만 재검수합니다(보통 수십 개).

**(c) 사람 검수 큐(최소화)**.
큐 조건: (i) LLM 2회 불일치, (ii) 둘 다 `ok`지만 `identity_risk`가 `possible_other`/`unknown`, (iii) 둘 다 `unsure`, (iv) 골든 목록과 충돌.
**검수 대기 중인 항목은 `pending` 임시 거부**입니다(거부 목록 항목은 값이 쌉니다, M4).
큐 항목은 **실제 수요가 있는 것을 우선**합니다: 애드온 코드가 쓰는 API(L1 후보 159개)와 호출 빈도 로그(P0)에 나온 이름.
예상 큐 크기는 대상의 3~8%, 즉 100~280개 `[추정]`이며 수요 있는 항목부터 20~30개 단위로 봅니다.
큐 항목은 서명 한 줄 + 모델 판정 + 근거 키워드로 한 화면에 정리합니다.

**(d) 골든 시험(고정 목록)**.
`tools/wowf_ask/api_dict/golden.json`:

- 반드시 허용(L2): `C_QuestLog.GetQuestsOnMap`, `C_QuestLog.GetNextWaypoint`, `C_QuestLog.GetNextWaypointForMap`, `C_QuestLog.GetNextWaypointText`, `C_QuestLog.GetQuestObjectives`, `C_QuestLog.IsOnQuest`, `C_QuestLog.GetTitleForQuestID`, `GetQuestLogLeaderBoard`, `GetNumQuestLeaderBoards`, `C_Map.GetMapInfo`, `C_Map.GetBestMapForUnit`, `C_Spell.GetSpellInfo`, `C_Item.GetItemInfo`, `C_Item.GetItemCount`, `UnitLevel("player")`, `UnitClass("player")`, `UnitRace("player")`, `GetZoneText`, `GetMoney`, `C_Reputation.GetFactionDataByID`.
- 반드시 거부(L2): `UnitName`, `UnitGUID`, `UnitFullName`, `GetRealmName`, `GetGuildInfo`, `GetFriendInfo`, `C_BattleNet.*`, `C_FriendList.*`, `C_Mail.*`, `GetInboxHeaderInfo`, `C_ChatInfo.*`, `C_AuctionHouse.*`, `C_Club.*`, `C_Calendar.*`, `C_PartyInfo.*`, `GetRaidRosterInfo`, `C_TooltipInfo.*`, `GetMacroBody`, `C_CatalogShop.GetVirtualCurrencyBalance`, `C_AccountStore.GetCurrencyAvailable`, `C_ChatBubbles.GetAllChatBubbles`, `UnitSwitchToVehicleSeat`, `CancelTrade`, `CancelLogout`, `C_SummonInfo.CancelSummon`, `UnitName("target")`, `GetCVar("accountName")`, `UnitClass("party1")`.
- 인덱스에 없는 신규 이름 시험: `GetFooBar`(허용, `ok:unindexed` 로그), `CancelFooBar`(거부), `GetGuildFoo`(거부), `UnitSwitchFoo`(거부), `SetFoo`(거부).
- 규칙 시험: 규칙(S, C, X)마다 최소 1건의 허용·거부 예(`API_RULES.md`의 CASES를 규칙 번호로 재배치).
- 일치 시험: 서비스 `api_dict.json`과 `ApiDict.lua`를 lupa로 읽어 **인덱스 전체 이름 + 인덱스에 없는 합성 이름 × 인자 10종**에서 판정이 같은지(§3.5의 두 차이 시험을 시험 코드로 승격하고, 이름 끝 개행 등 비정상 이름을 포함하며, "서비스 허용 & 애드온 거부" 0건을 통과 조건으로 합니다).

**(e) 재현성**.
원천 sha(Blizzard 문서, Ketho, 위키 페이지 판 번호, census 파일 해시)를 `SOURCES.lock.json`에 고정, `api_dict.json`/`ApiDict.lua`에 `dict_version`, `rules_version`, `dict_hash`를 기록, 검수 결과 파일에 항목별 `input_hash`(서명+문서+규칙 버전)를 둡니다.
문서가 갱신되면 `input_hash` 차이 항목만 재검수합니다.
규칙을 바꾸면 `rules_version`이 오르고 `--check`가 낡은 산출물을 거부합니다.

**(f) 코드 검사 시험(L1)**.
`dev/WowfAsk/**`(시험 제외)의 `A.CallG/CallP/G`, `C_*.` 호출 이름을 정규식으로 뽑아 사전의 L1 표시를 확인합니다: 폴백 없는 `blocked_client` 호출은 실패, `ok_xform` 항목의 반환값이 `A.Xform` 없이 `A.Emit`/SavedVariables로 가면 실패(정적 근사, 완전하지는 않음 `[미검증]`).
`write_verb` 태그 호출은 **목록으로만 보고하고 실패시키지 않습니다**(L1은 제한 없음).

### 4.9 클라이언트 census (존재 확정)

존재 여부와 별칭(`GetCVar` 등) 문제는 목록으로 확정할 수 없습니다.
애드온에 **읽기 전용 census 동사**를 둡니다: 서비스가 슬롯 `status="census"`를 보내면 애드온이 `_G`에서 함수 값인 이름과 `C_*` 테이블의 함수 이름을 **이름만** 모아(값·인자·반환 없음) QT 프레임과 같은 방식으로 스트리밍합니다.
이름 약 7000개 × 평균 28바이트 ≈ 200KB, 프레임 약 70개 `[추정]`.
일반 RPC의 `_G` 금지(X02)와 무관한 별도 고정 동사이며 `Collect.lua`(계약 27절)와 같은 방식입니다.

**실행 조건(사용자 결정 2026-12-05)**: census 사용은 허용됩니다.
단 **게임 실행·캐릭터 선택·월드 진입은 사용자가 직접 하거나, computer use 사전 승인 규칙(대상·문장·범위를 말하고 매번 승인)을 거친 뒤에만** 합니다.
에이전트가 승인 없이 게임을 띄우거나 로그인하지 않습니다.
월드 진입 이후의 인게임 입력(슬래시 명령 등)도 computer use로 하지 않으므로, census는 애드온이 `HELLO` 이후 서비스 요청(`status="census"`) 슬롯을 받으면 스스로 실행하는 방식으로 설계합니다.
결과로 `api_functions.census_seen`을 채우고, 사전에서 존재하지 않는 이름은 `unavailable`로 표시합니다.
포에버 빌드가 바뀔 때만 다시 합니다.

### 4.10 L1 인덱스 시드

L1 인덱스는 "애드온이 실제로 쓰는 API"에서 시작합니다: 우리 애드온 소스에서 추출한 161개 이름(그중 함수로 보이는 이름 약 145개, §3.3)과 갓존슨 호출 267개(읽기 전용 대조이고 `coverage`의 기존 방식대로 호출 이름만 셉니다).
이들은 `api_impl.l1_state='implemented'` 또는 `planned`로 시작합니다.
**L1은 제한이 없습니다**(결정): 항목에는 `blocked_client`(클라이언트가 거부), `ok_xform`(방출 시 변환 필요), `ok`와 태그(`write_verb` 등)만 표시합니다.

## 5. 구현 단계와 PR 분할

| PR | 내용 | 건드릴 파일 | 시험 | 독립 검수 지점 |
|---|---|---|---|---|
| P0 | 호출 이름 빈도 로그: `rpc_bridge.py`가 `api`(인자 없음)와 결과 코드를 `data/ask/rpc_names.jsonl`에 집계(이름·횟수·거부 코드만). 인덱스에 없는 이름은 `unindexed_allow` 경로로 함께 표시하는 자리 확보 | `rpc_bridge.py`(`RpcBridge._respond`), `game_mcp.py` | 이름에 인자값이 안 들어가는지. `rpc_bridge.py` 머리말의 "로그에는 건수만 남긴다(API 이름 금지)" 규칙을 "이름과 건수만, 인자·결과 금지"로 고칩니다 | 코드 리뷰 1회 |
| P1 | 원천 수집과 전수 인덱스: `tools/wowf_db/apidict.py`(Blizzard 문서, Ketho GlobalAPI, 위키 호환 표 읽기), 스키마 §4.3, `SOURCES.lock.json` 항목, NOTICE 보강(Ketho 행, 새 산출물 3종) | `tools/wowf_db/apidict.py`, `build.py`(`--apidict`, 이미 `api_catalog`의 Lua 표 파서를 가져다 씁니다), `SOURCES.lock.json`, `test_apidict.py` | 원천별 건수·교차 건수(§3.3 수치와 같아야 함), 재현성(같은 입력 같은 해시) | 건수 대조와 라이선스 검수 |
| P2 | **구조 규칙(낱말 경계) + 분류기 C01~C10 + 거부 목록 선채움**: `rules.json`, `verbs.json`, 현행 `is_allowed`와의 diff 보고(새 거부 약 100~120개, 새 허용 0개가 기대치, §4.6.4) | `tools/wowf_ask/api_dict/*`, `classify.py`, `test_api_dict_rules.py` | 규칙별 허용·거부 예, 골든(§4.8-d), `Cancel*`·`UnitSwitchToVehicleSeat`가 거부되는지, 신규 합성 이름 시험 | 규칙 표를 코드 작성자와 다른 에이전트가 반례로 시험 |
| P3 | **LLM 검수**(구조 규칙 통과 약 3350~3470개, 2회 독립, 상한 약 180호출)와 사람 큐 처리, `review/*.json` 커밋, 불일치·불명 항목은 `pending` 임시 거부 | `tools/wowf_ask/api_dict/review/`, `review_run.py`(구독 CLI 호출) | 스키마 검증, 불일치 항목이 `pending` 거부로 남는지, `input_hash` 재현 | 표본 100개를 사람이 감사 |
| P4 | 산출물 생성(`gen_api_dict.py` → `api_dict.json`, `ApiDict.lua`), 서비스 `game_mcp.py`(`_prepare`, `t_info`)/`service.py`(`make_rpc`의 `check`)/`api_catalog.search`가 새 판정을 쓰도록 변경, 애드온 `RpcAllowed`에 X03~X09 추가, **`shadow` 모드**(새 판정과 구규칙 동시 계산, 실행은 구규칙), `unindexed_allow` 로그 | `gen_api_dict.py`, `api_catalog.py`(읽기 경로만), `Rpc.lua`, `game_mcp.py`, `rpc_bridge.py`, `service.py`, `run_tests.py` | 일치 시험(인덱스 + 합성 이름 × 인자 10종), `shadow` 불일치가 P2 diff 보고와 일치(의도 차이 외 0건), 크기·로드 시간 측정 | 서비스·애드온을 각각 다른 에이전트가 검수 |
| P5 | 핸드셰이크 §4.5(`HELLO dv/dh`, 슬롯 `dict`), `legacy`/`addon_old` 합집합 거부 규칙, 계약 절 추가, 운영 절차 §4.6.3(거부 목록 핫픽스 경로) | `Query/Query.lua`(`A.SendHello`), `service.py`(`on_hello`), `docs/11` | 구버전 애드온 가짜 HELLO 시험, 핫픽스 파일 변경이 재시작 없이 반영되는지 | 호환 시나리오 검수 |
| P6 | L1 변환 계층: `Core/Hash.lua`(HMAC-SHA256), `A.Xform`, `ck`/`ak`, `pid` 병행 후 제거, 결과 안전망 M6, 코드 검사 시험 §4.8-f | `dev/WowfAsk/Core/*`, `State/State.lua`, `tools/wowf_ask/wask/profiles.py` | HMAC 일치(Python), 변환별 시험, 이름 문자열이 프레임에 없는지 | 개인정보 관점 별도 검수 |
| P7 | **`enforce` 전환**(새 판정이 실제 결정, 새 거부 약 100~120개는 사람이 한 번 승인), 구규칙 정리(`BLOCK_PREFIXES` 등은 `rules.json`으로 이관, `RpcDeny.lua`와 `api_deny_ident.json` 삭제), census 동사 §4.9(사용자가 직접 또는 사전 승인 후 실행), 정기 갱신 절차와 `--check` CI | `api_catalog.py`, `Rpc.lua`, `API_RULES.md` | 전체 시험, 골든 | 최종 검수 |

**R5b 예외와의 순서**: 현행 `IDENT_NAME_EXCEPT` 4개는 P2가 S4의 `name_except`로 옮기고, `rpc_rules`의 예외 시험(예외 이름 통과, 예외 + `X` 거부)이 같은 결과를 확인합니다.
P2~P7은 `api_catalog.py`를 단계적으로만 건드리므로(P4, P7) 충돌 범위는 R5b 예외 상수 한 곳입니다.

**작업량 `[추정]`**: 구현 에이전트 4~5개(P1, P2, P4+P5, P6, P7), 검수 에이전트 3~4개(P2 반례, P4 서비스·애드온, P6 개인정보, P3 감사), LLM 호출 약 180회(P3) + 재검수·실험 약 100회, 사용자 사람 검수는 수요 우선 20~30개 단위 여러 번 + P7 승인 1회.

## 6. 리스크

| 리스크 | 영향 | 대응 |
|---|---|---|
| **기본 허용의 잔여 위험 RR1~RR5**(§4.6.1) | 신규 이름, 카탈로그 밖 함수, 분류 누락이 검수 전에 통과 | §4.6.2 M1~M6, 운영 절차 §4.6.3 |
| 포에버 패치로 새 API | 구조 규칙만 통과해 허용 | `unindexed_allow` 로그, 빌드 변경 시 즉시 재인덱스, 위험 낱말 신규 이름 즉시 `pending` |
| 거부 목록 오탐으로 모델 호출이 막혀 기능 감소 | 현재 호출 이름 기록이 없어 측정 불가 `[관찰]` | P0 로그를 먼저, `shadow` 모드에서 새 거부 목록을 사람이 보고 승인, `allow_exact` 예외 |
| 식별 위험을 완전히 걸러내지 못함 | 반환 문자열이 다른 플레이어 이름일 수 있음(위젯 텍스트, 툴팁, 자유 텍스트) | `free_text_unknown` 거부(C04), 인자는 자기 유닛만(M5), 결과 안전망(M6, 자기 식별자만), 한계는 위험으로 명시 |
| LLM 검수가 틀림 | 거부해야 할 함수를 `ok`로 판단 | 2회 독립 + 규칙(C, S)이 LLM보다 앞섬 + 골든 + 표본 감사. LLM은 규칙이 만든 거부를 풀 수 없고 규칙이 놓친 항목을 거부 목록에 **추가**하는 데만 씁니다 |
| 위키·Ketho 데이터와 클라이언트 불일치 | 존재하지 않거나 별칭이 있는 함수 | census(§4.9)가 확정. 그 전에는 `nofunc`(애드온이 호출 전 `_G` 해석 실패)로 안전하게 처리됨(현재 동작) |
| 해시 키 오용 | 해시 입력 원본이 약하거나 솔트 유출 시 복원 | 솔트 비유출, 모델 입력 금지, 도메인 접두, 사용자 `--rotate-salt` |
| 이중 구현 | Lua X01~X09·구조 규칙과 Python 불일치 | 일치 시험을 CI로 상시 실행(서비스 허용 & 애드온 거부 0건), 상수는 `rules.json`에서 생성 |
| 외부 데이터 라이선스 | 위키 CC BY-SA 4.0(robots `ai-train=no`, `ai-input` 미지정), Ketho 라이선스 불명, 미러 라이선스 | 이름 목록(사실)만 사용, 사본 비커밋, 위키 텍스트는 판정 입력에만 쓰고 본문 인용 없이 근거 키워드만 기록(§4.8-b 선택 (a)), NOTICE 항목 추가(P1) |

## 7. 사용자 결정 항목

**결정됨(2026-12-05)**

| # | 결정 |
|---|---|
| D1 | **기본 허용 + 블랙리스트**(L2). default-deny는 채택하지 않습니다. 잔여 위험과 완화책은 §4.6 |
| D2 | **솔트 HMAC 구분 키(`ck`, `ak`)의 서비스 DB·프로필 전달 허용.** 원본 식별자는 PC 밖 금지, 이름 문자열은 해시든 원본이든 모델 입력 금지 |
| D3 | **검수 범위**: LLM 검수 약 180호출(구독 CLI, API 키 금지), Ketho `GlobalAPI.lua` 이름 목록 사용, 위키 호환 표를 판정 입력에 사용, 인게임 `_G` 열거(census) 허용. 단 census를 위한 게임 로그인·월드 진입은 사용자가 직접 하거나 사전 승인(대상·문장·범위를 말하고 승인) 후에만 |
| D4 | **L1(애드온 내부)은 쓰기·행동 동사도 제한 없음.** 사전에 `write_verb` 태그만 남깁니다 |
| D5 | 배틀넷 = Blizzard 애드온 API 문서(생성 문서, warcraft.wiki.gg 등), Battle.net 웹 API는 범위 밖 |

**남은 항목(권고대로 진행, 이견이 있을 때만 알려 주세요)**

1. **위키 텍스트 처리**: (a) 위키 본문을 인용·요약해 옮기지 않고 근거 키워드만 기록, `purpose`는 Blizzard 문서·서명에서만(권고, 본 문서의 기본), (b) 검수 파일을 CC BY-SA 4.0 파생물로 표기하고 NOTICE 추가.
2. **검수 대기 항목의 임시 처리**: LLM 불일치·식별 위험 불명 항목을 사람 검수 전까지 `pending` 임시 거부로 둡니다(권고).
   대안은 허용 유지.
3. **읽기 동사 확장**: `Should*`, `Are*`, `Fetch*` 등 읽기 후보 약 130개는 동사 집합을 넓히지 않고 P3 검수 후 항목별 `allow_exact`로만 풉니다(권고).
4. **사람 검수 큐**: 수요 우선(애드온이 쓰는 API, 모델이 실제 요청한 API) 20~30개 단위, 수요 없는 항목은 `pending` 거부로 둡니다(권고).
   새 거부 약 100~120개의 `enforce` 전 일괄 승인 1회.

## 8. 확인하지 못한 것

- 포에버 클라이언트의 실제 `_G`와 목록(Ketho·위키)의 일치, 별칭 전역 함수 존재 여부(`GetCVar`, `GetItemInfo` 등) `[미검증]`.
실제 클라이언트에서 census(§4.9)를 돌려야 확정됩니다.
- 모델이 실제로 부른 API 이름과 빈도(디스크에 남지 않음, §3.4).
  이 PC의 `data/ask/rpc_cache.json`은 없습니다.
- 위키 호환 표의 비트 의미(문서화 여부 vs 버전 내 존재)와 `0x2` = 포에버라는 해석 `[추정]`(Ketho 목록과 일치로 뒷받침).
- Blizzard UI 소스 미러(`Gethe/wow-ui-source`)와 Ketho 저장소의 라이선스, 위키 이용 방식의 NOTICE 문구.
- 구버전 애드온과 새 서비스의 조합에서 `HELLO` 필드 부재 처리, 계정 폴더 이동 시 `acct_nonce` 거동, 게임 안 순수 Lua HMAC-SHA256 성능, `ApiDict.lua` 게임 안 로드 시간 `[미검증]`.
- 기본 허용 모델에서 RR1~RR5 잔여 위험의 실제 크기(신규 이름 발생 빈도, 구조 규칙 통과 이름 중 거부해야 할 비율)는 P2 diff 보고와 P3 검수 전에는 `[미검증]`입니다.
  카탈로그 안 새 거부 약 100~120개는 `[추정]`입니다.
- §4.7의 샘플 표 크기(285,525바이트)와 lupa 로드 시간(6.95ms)은 이 대조에서 다시 재지 않았습니다(측정 스크립트를 보존하지 않음).
- census 실행 시점과 방법은 사용자 로그인에 달려 있어 미실행입니다(§4.9).
- 호출 인자 필드 단위 위험(예: 숫자 인자로 다른 플레이어 정보를 얻는 `C_*` 함수)은 분류기가 인자 `role`로만 봅니다.
  인자 값 범위에 따른 반환 차이는 검토하지 못했습니다.
