# 31. 갓존슨 연동 (와스크 ↔ 갓존슨 애드온)

와스크(WowfAsk)는 갓존슨 애드온(`GodJohnsonGoldBorder`)이 로드되어 있으면 안내·지도 길안내를 갓존슨에게도 알린다. 없거나 꺼져 있으면 아무 일도 하지 않고 와스크 단독 동작은 그대로다. 근거 표기: `[관찰]` = 이 PC 갓존슨 v6.0.1 코드를 읽어 확인, `[미검증]` = 인게임 확인 전.

## 1. 와스크가 갓존슨을 호출하는 방법 (현재 구현)

구현: `dev/WowfAsk/Core/Integrations.lua`(어댑터 표 `A.Integrations`), 호출 지점 `UI/Refs.lua` `A.MapToRef`.

### 1.1 감지 (세 조건 모두)
1. `C_AddOns.IsAddOnLoaded("GodJohnsonGoldBorder")` 가 `true` (없으면 전역 `IsAddOnLoaded` 폴백).
2. `type(_G.GJCompanion) == "table"` `[관찰: CompanionCore.lua:1]`.
3. `type(GJCompanion.NavigateMapLocation) == "function"`.

세 번째만 빠지면 "감지됐으나 함수 없음"으로 연동하지 않는다(버전 차이 대비).

### 1.2 지도 길안내 (지도 버튼 `{m:}`, NPC 버튼, 좌표가 있는 퀘스트 버튼)
호출 순서는 항상 다음과 같다.
1. 표준 동작: `C_Map.SetUserWaypoint` + `SetSuperTrackedUserWaypoint(true)` (없으면 `OpenWorldMap`). 갓존슨 유무와 무관하다.
2. 그 뒤에 `GJCompanion.NavigateMapLocation(uiMapID, x, y, name)` 를 도트 호출(self 없음)로 한 번.
   - `uiMapID`: 양의 정수. 아니면 호출하지 않는다 `[관찰: Navigation.lua:608-609 이 같은 조건으로 false]`.
   - `x`, `y`: 와스크 좌표(0~100)를 100으로 나눈 0~1. 범위를 벗어나면 호출하지 않는다(보정하지 않는다).
   - `name`: 문자열(버튼 이름). 없거나 빈 문자열이면 `nil` (갓존슨은 nil 을 허용 `[관찰: 같은 조건식]`).
   - 5번째 인자 `questOffer` 는 쓰지 않는다.
   - 반환 `true` 이면 상태 줄 끝에 ` · 갓존슨 길안내 연동`을 붙인다. `false`/에러여도 표준 결과와 문구는 그대로다.
3. 호출은 `pcall` 로 격리하고, 전투 중(`InCombatLockdown`)에는 호출하지 않는다(버튼 클릭 자체도 기존 가드가 전투 중에는 막는다).

갓존슨 쪽 동작 `[관찰: Navigation.lua:608-609, 597-607]`: `NavigateMapLocation` 은 `{id=map, loc={x*100,y*100}, source='guide'}` 목적지를 만들어 `C.ActivateNavigation` 으로 지도 핀과 HUD 를 켠다. 갓존슨은 사용자 웨이포인트를 만들거나 훅하지 않는다(`Navigation.lua:1311` 주석). 그래서 와스크 표준 웨이포인트(블리자드 화살표)와 갓존슨 핀/HUD 가 같은 지점에 둘 다 생긴다. 화면이 혼란스러우면 `/wask gj off` 로 끈다(`[미검증]`: 인게임에서 어느 쪽이 거슬리는지 확인 후 갓존슨 사용 시 표준 웨이포인트를 생략하는 선택지를 검토).

### 1.3 퀘스트 버튼: 추가 호출 없음 (결정과 근거)
퀘스트 버튼(로그에 있음)은 기존대로 `QuestMapFrame_OpenToQuestDetails` + `C_SuperTrack.SetSuperTrackedQuestID(로그 기준 id)` 만 한다. 갓존슨은 이를 이미 따라간다.
- `C_SuperTrack.SetSuperTrackedQuestID` 에 `hooksecurefunc(api, key, C.OnNativeQuestTrackingSet)` `[관찰: Navigation.lua:1484-1488]` → `C.QueueQuestTrackingChange(id)` 로 길안내가 따라온다 `[관찰: Navigation.lua:1442-1457]`.
- 명시 호출 후보 `C.Navigate(q)` 는 `q` 가 갓존슨 내부 퀘스트 표 항목(table)이어야 하고, 이미 같은 퀘스트를 안내 중이면 취소(토글)한다 `[관찰: Navigation.lua:1270-1273]`. 훅과 함께 부르면 이중 안내 또는 즉시 취소가 될 수 있어 부르지 않는다.
- 택일 퀘스트는 와스크가 `A.QuestLogId` 로 로그 기준 id 를 고르고, 훅이 받는 id 도 같은 값이다(시험으로 확인).
- 예외: 갓존슨에서 Questie 가 활성이면 갓존슨은 이 훅 자체를 달지 않는다 `[관찰: Navigation.lua:1443, 1462]`. 이 경우 퀘스트 길안내는 Questie 가 맡는다.

### 1.4 설정과 진단
- `WowfAskDB.integrations.godjohnson` (기본 `true`, 명시적 `false` 만 끔).
- `/wask gj`: 감지 결과 출력(꺼짐 / 없음·비활성 / 감지됐으나 함수 없음 / 사용 중 + 갓존슨 버전). `/wask gj off`, `/wask gj on`.

## 2. 갓존슨 쪽에 요청하고 싶은 공식 훅 (제안)
현재는 비공개 내부 함수(`C.*`)를 호출한다. 이름·인자가 바뀌면 와스크는 조용히 연동만 끈다(깨지지는 않음). 다음을 안정된 공개 계약으로 약속해 주시면 좋겠다.
1. `GJCompanion.API` 같은 안정 표와 `GJCompanion.API.version`(정수 계약 버전). 와스크는 이 값이 있으면 그것을 우선 본다.
2. `GJCompanion.API.NavigateMapLocation(uiMapID, x01, y01, name) -> boolean` (현재 `C.NavigateMapLocation` 과 동일 의미). 좌표 계약은 "0~1, 잘못된 입력은 에러 없이 false" 로 문서화.
3. 갓존슨이 대신 처리한 경우를 알 수 있는 반환값 규약(`true` = 길안내를 켬)과, 같은 목적지를 다시 부르면 토글인지 유지인지 명시(`NavigateMapService` 는 토글 `[관찰: Navigation.lua:627-628]`).
4. 퀘스트: 퀘스트 id 만으로 길안내를 켜는 공개 함수(`API.NavigateQuest(questID) -> boolean`)가 있으면 훅 의존 없이 쓸 수 있다. 지금은 불필요하다.

## 3. 갓존슨이 와스크를 호출할 수 있게 하는 선택 공개 함수 (제안만, 이번에는 구현하지 않음)
KISS 로 두 개만 제안한다. 와스크가 합의되면 `_G.WowfAskAPI` 표로 노출한다.
- `WowfAskAPI.Open()`: 와스크 창 열기(전투 중이면 `false`).
- `WowfAskAPI.Ask(text) -> boolean`: 입력창에 질문을 넣고 전송(전송 불가 상태면 `false`). 갓존슨 UI 의 "와스크에게 묻기" 버튼용.
- 공통: `WowfAskAPI.version`(정수), 모든 함수는 에러 없이 boolean 반환.

## 4. 라이선스와 표기
- 갓존슨은 GPL-3.0(원본 코드) `[관찰: docs/03, TOC]`. 와스크는 갓존슨 코드를 복사하지 않는다. 공개 전역(`GJCompanion`)을 런타임에 호출할 뿐이며, 읽은 코드는 계약 확인용이다.
- 와스크 TOC 의 `Notes`/`Notes-koKR` 에 "이 애드온은 갓존슨 애드온과 연동에 최적화되어 있습니다" / "Optimized to work together with the GodJohnson addon." 를 표기하고 `OptionalDeps: GodJohnsonGoldBorder` 로 로드 순서만 갓존슨 뒤로 둔다(필수 의존 아님).
- 갓존슨 작성자와 협의하면 이 문서의 2, 3절을 공식 계약으로 확정하고, 갓존슨 쪽 문서에 와스크 연동 안내를 넣는 것은 작성자 결정에 맡긴다.

## 5. 갓존슨이 없을 때: Questie / Leatrix Maps 대체 연동

우선순위: 갓존슨 > Questie > Leatrix. 갓존슨이 퀘스트를 따라가는 동안(`/wask gj` 가 "사용 중"이고 `GJCompanion.IsOriginalAddonActive("Questie")` 가 참이 아닐 때) 아래 연동은 하지 않는다(중복 안내 금지). 갓존슨이 없거나, 비활성이거나, `/wask gj off` 이거나, 함수가 없거나, 갓존슨이 `IsOriginalAddonActive("Questie")` 참으로 SuperTrack 을 따라가지 않을 때 Questie 로 넘어간다. 근거 표기는 이 PC 코드를 읽은 `[관찰: 파일:줄]` 이다(경로 기준: `Interface/AddOns/Questie`, `Interface/AddOns/Leatrix_Maps`). 조사는 읽기 전용이었고 상대 코드는 복사하지 않았다.

### 5.1 Questie (v12.18.0) 조사 결과
- 활성 형태: `Questie_Forever.toc` 가 `## Interface: 16001` 로 이 클라이언트에서 로드된다 `[관찰: Questie_Forever.toc:1]`. `Questie.toc` 는 `Interface: 00000` 지원 불가 스텁으로 `Modules\GameVersionError.lua` 만 싣는다 `[관찰: Questie.toc:4,8]`. 같은 폴더 이름 `Questie` 이므로 `IsAddOnLoaded("Questie")` 만으로는 스텁과 구분되지 않아, 전역 `Questie.API` 표와 `isReady` 를 함께 본다. `QuestieDB`, `QuestieTrace` 는 별도 데이터/진단 애드온이다.
- 전역 `Questie` 는 Ace 애드온 객체이고 `Questie.API = { isReady = false }` 를 만든다 `[관찰: Modules/VersionCheck.lua:45-49]`. 초기화가 끝나면 `Questie.API.isReady = true` `[관찰: Modules/QuestieInit.lua:390]`.
- 공개 인터페이스(`Public/README.md:3` "Everything that is exposed via `Questie.API` should be considered stable") 는 네 가지뿐이다: `Questie.API.isReady`, `RegisterOnReady(cb)` `[Public/RegisterOnReady.lua:10]`, `RegisterForQuestUpdates(cb)` `[Public/RegisterForQuestUpdates.lua:10]`(퀘스트 갱신 알림 수신), `GetQuestObjectiveIconForUnit(guid)` `[Public/GetQuestObjectiveIconForUnit.lua:8]`. **퀘스트를 추적하거나 지도 핀을 강조/표시하는 공개 함수는 없다.** 핀을 그리는 `QuestieMap`, 추적창 `QuestieTracker`, 초점 `TrackerUtils:FocusQuest` 는 `QuestieLoader:ImportModule` 로 얻는 비공개 모듈이라 전역이 아니다. 와스크는 이것들을 호출하지 않는다.
- 슬래시 `/questie`, `/questieclassic`, `/q` `[Modules/QuestieSlash.lua:35-37]`: 하위 명령은 `doable flex help journey minimap search tracker toggle tomap options` `[Modules/QuestieSlash.lua:69]`. 지도 핀과 관련된 것은 `tomap`(NPC/오브젝트 id 나 이름으로 마커를 추가하고 `reset` 으로만 지움)이다. 퀘스트 id 로 핀을 강조하는 명령은 없고, `tomap` 은 사용자 지도에 남는 마커를 만들며 NPC id 를 확정할 수 없는 버튼이 있어 쓰지 않는다.
- 표준 API 후킹 `[관찰]`: Forever 에서 `hooksecurefunc(C_QuestLog, "AddQuestWatch", ...)` 가 `QuestieTracker:AQW_Insert` 로 추적창에 퀘스트를 넣고 `Questie.db.char.TrackedQuests`/`AutoUntrackedQuests` 를 갱신한다 `[Modules/Tracker/QuestieTracker.lua:1270-1277, 1405-1460]`. `RemoveQuestWatch` 도 따라간다 `[:1278-1290]`. 추적창을 꺼 둔 경우에는 같은 두 함수에 지도 아이콘 갱신 훅이 달린다 `[:189-191]`. 따라서 **`C_QuestLog.AddQuestWatch(questID)` 가 Questie 추적창(추적창을 끈 경우 지도 핀 표시만)이 따라오는 표준 경로**다. 조건: 퀘스트가 로그에 있어야 한다(`AQW_Insert` 는 `QuestEventHandler.IsQuestAccepted(questId)` 를 확인 `[:1414]`).
- `C_SuperTrack.SetSuperTrackedQuestID` 는 Questie 가 후킹하지 않는다. `OnSuperTrackingChanged` 는 옵션 `trackerFollowSuperTracking`(기본 `false` `[Modules/Options/QuestieOptionsDefaults.lua:114]`)이 켜진 때만 반응한다 `[Modules/Tracker/TrackerSuperTrack.lua:32-35]`. 그래서 SuperTrack 만으로는 기본 설정의 Questie 가 따라오지 않고, 블리자드 화살표만 움직인다.
- `C_Map.SetUserWaypoint` 후킹: 없음(Questie 전체에서 `SetUserWaypoint` 문자열 없음). 지도 버튼 쪽에는 Questie 연동 경로가 없다. TomTom 연동 코드(`TrackerUtils:SetTomTomTarget`)는 있으나 이 PC 에 TomTom 이 없다.

### 5.2 Leatrix Maps (1.60.39) 조사 결과
- 폴더 `Leatrix_Maps` 있음, `Interface: 16001` `[Leatrix_Maps.toc:1]`.
- 슬래시 `/ltm`, `/leamaps` `[Leatrix_Maps.lua:13938-13939]`. `setmap <id>`(및 id 만 주는 형태) 는 `C_Map.OpenWorldMap(id)` 한 줄(전투 중 거부)이다 `[Leatrix_Maps.lua:13318-13327, 13400-13410]`. 이 함수는 와스크의 표준 대체 경로(`OpenWorldMap`, `UI/Refs.lua` `A.MapToRef`)가 이미 호출하므로 `/ltm setmap` 을 따로 부를 이유가 없다.
- 공개 전역 함수/표: `LeaMapsDB`(저장 변수), `LeaMapsGlobalMiniBtnClickFunc`(미니 버튼 클릭 처리) 정도뿐이다 `[Leatrix_Maps.lua:9, 11729]`. 웨이포인트, 퀘스트 추적, 핀 표시 인터페이스 없음. `SetUserWaypoint`/`SuperTrack`/`QuestWatch`/`Questie` 문자열이 Leatrix 코드에 없다.
- 결론: Leatrix Maps 로 자동 추적하는 경로는 **없다**(지원 안 함). 표준 웨이포인트는 블리자드 지도에 찍히고 Leatrix 는 그 지도 창을 꾸밀 뿐이다 `[미검증: 인게임에서 Leatrix 지도에도 웨이포인트 핀이 보이는지]`.

### 5.3 구현 (Core/Integrations.lua, UI/Refs.lua `A.OpenQuestView`)
퀘스트 버튼(로그에 있는 퀘스트) 클릭 순서: 표준(`QuestMapFrame_OpenToQuestDetails` + `SetSuperTrackedQuestID`) -> `Integrations.TrackQuest(logId)`.
1. 전투 중이거나 id 가 양의 정수가 아니면 하지 않는다.
2. 갓존슨 어댑터(`followsQuest`)가 활성이면 하지 않는다(갓존슨 훅이 따라감, 기존 동작 그대로).
3. Questie 가 설정 켜짐 + 활성이면: 감지 = `IsAddOnLoaded("Questie")` + 전역 `Questie.API` 표 + `Questie.API.isReady == true` + `C_QuestLog.AddQuestWatch` 존재. 이미 추적 중(`C_QuestLog.GetQuestWatchType(id) ~= nil`)이면 호출하지 않고, 아니면 `pcall(C_QuestLog.AddQuestWatch, id)` 1회. 성공하면 상태 줄 끝에 ` · Questie 추적 연동`, 이미 추적 중이라 호출하지 않았으면 ` · Questie 추적 중`. 에러/`false`(추적 한도 등)여도 표준 결과는 그대로다. 해제는 5.5절의 전환 때만 한다.
4. 지도 버튼 `A.MapToRef`: Questie 에는 호출할 공개 지도 함수가 없고 Leatrix 도 없으므로 기존 표준 웨이포인트만 한다(변경 없음).
5. 설정: `WowfAskDB.integrations.questie`(기본 `true`). `/wask questie` 상태, `/wask questie on|off`. `/wask leatrix [on|off]` 도 같은 방식으로 저장되지만 연동할 기능이 없어 효과는 없다(감지 상태만 출력).
6. TOC `OptionalDeps: GodJohnsonGoldBorder, Questie, Leatrix_Maps` (로드 순서만, 필수 아님). Notes 문구는 바꾸지 않았다.

### 5.4 한계
- 사용자 추적 목록(블리자드 퀘스트 로그 추적)이 바뀐다. 그래서 끌 수 있게 했다. 단일 추적 전환(5.5절)으로 와스크가 추가한 항목만 다음 추적 때 해제된다.
- 로그에 없는 퀘스트(미수락)는 Questie 에 넘길 공개 함수가 없어 기존 동작(지도 버튼이면 표준 웨이포인트, 아니면 안내 문구)만 한다.
- Questie 의 "초점"(`FocusQuest`)과 `trackerFollowSuperTracking` 은 Questie 내부/사용자 옵션이라 건드리지 않는다. 옵션을 켠 사용자는 SuperTrack 도 따라간다.
- 갓존슨과 Questie 가 둘 다 활성일 때: 갓존슨은 Questie 가 활성이면 SuperTrack 훅을 달지 않으므로(1.3절) `GJCompanion.IsOriginalAddonActive('Questie')` 가 참이면 갓존슨의 `followsQuest` 를 거짓으로 취급해(pcall, 함수가 없거나 오류면 기존대로 따라가는 것으로 봄) Questie 어댑터가 이어받는다 `[관찰: OriginalAddonPriority.lua:28, Navigation.lua:1443, 1462]`. 이때 갓존슨 안내 호출은 와스크가 추가로 하지 않는다. 이 PC 는 현재 WTF AddOns.txt 에서 Questie/Leatrix_Maps 가 disabled 라 Questie 를 켠 뒤에만 효과가 있다.
- 추적창을 끈 경우(`trackerEnabled=false`)에는 Questie 가 지도 핀 표시만 갱신한다(`QuestieTracker.lua:189-191`). 추적은 하나씩 전환되므로 목록이 계속 늘지 않는다(5.5절).
- Leatrix Maps 는 지원 안 함(5.2).

### 5.5 단일 추적 전환 (Questie)
갓존슨이 추적을 바꿀 때마다 이전 추적을 끄고 전환하는 것과 같게 맞춘다. 와스크는 Questie 연동으로 `AddQuestWatch` 한 퀘스트 id 하나를 세션 변수(`Integrations.questieAdded`, 비영속)로만 기억한다.
- 새 퀘스트를 추적할 때: 기억한 이전 퀘스트가 있고 다른 id 이며, 아직 로그에 있고(`GetLogIndexForQuestID > 0`) 추적 중(`GetQuestWatchType ~= nil`)이면 `pcall(C_QuestLog.RemoveQuestWatch, 이전)`. 로그에서 사라졌거나(완료 제출·포기) 이미 추적 해제됐으면 조용히 건너뛴다.
- 새 퀘스트가 클릭 직전에 이미 추적 중이었으면(사용자가 원래 추적하던 것) 기억하지 않는다. 즉 사용자가 원래 추적하던 퀘스트는 절대 해제하지 않는다.
- 같은 퀘스트를 다시 클릭하면 해제하지 않고 유지한다.
- 갓존슨이 퀘스트를 따라가는 동안(5.3절 조건)에는 이 경로 전체가 동작하지 않는다(갓존슨 경로 영향 없음). `IsOriginalAddonActive("Questie")` 가 참이면 갓존슨이 따라가지 않으므로 Questie 가 이어받는다. 설정을 끄면 호출도 해제도 없다. 전투 중에는 호출하지 않는다. 와스크를 다시 로드하면 기억이 없으므로 이전 항목은 그대로 남는다(비영속의 한계).

### 5.6 설정 화면 (설정 > 연동)
- 열기: 제목 줄 `설정` 버튼, `/wask 설정`, `/wask options`(`/wask settings`). 같은 방법으로 닫는다(ESC 포함). 설정 창은 탭 5개(기본, 페르소나, 연동, 기억, 라이선스)이고 이 문서의 연동은 `연동` 탭이다(`/wask 설정 연동` 으로 바로 연다). 기억 탭은 같은 창의 탭이며 `/wask 설정 기억` 으로도 연다. 보호 프레임이 아니라 전투 중에도 열린다. 투명 모드에서는 열지 않는다.
- 행: 갓존슨, Questie, Leatrix Maps(어댑터 등록 순서). 체크박스 = `Integrations.Enabled(id)`, 상태 문구 = `Integrations.RowStatus`(어댑터 `state()` 를 pcall 로 감지하고 연동 설정과 분리해 표기: `연동 켜짐|꺼짐 · ` 뒤에 미설치 / 설치됨, 꺼져 있음 / 활성 / 감지됨 사유 / `· 효과 없음`; 핵심을 앞에 두어 칸이 좁아도 잘리지 않는다).
- 레이아웃: 안내문은 2줄이고 첫 행 위치는 `max(78, 34 + 안내문 높이 + 14)` 로 정한다. 상태 칸은 x=150, 폭 378.
- 창을 닫은 채 `/wask 설정` 을 하면 창을 열고 설정도 연다(설정이 열린 채 창이 닫혔던 경우 포함). 설치 여부는 `C_AddOns.DoesAddOnExist` 로 구분하고 없으면 "없음 또는 꺼져 있음".
- 저장: 슬래시와 같은 `Integrations.SetEnabled(id, on)` 이며 값은 `WowfAskDB.integrations.<godjohnson|questie|leatrix>` 불리언(저장값이 없으면 켜짐). 기존 SavedVariables 와 호환을 위해 `integrations.<이름>.enabled` 중첩 구조로 바꾸지 않았다. 애드온이 없어도 미리 저장되고, 나중에 애드온이 켜지면 그 값이 적용된다. 슬래시로 바꾸면 열린 화면도 즉시 갱신된다.
- Leatrix Maps 행은 토글은 저장하지만 연동할 기능이 없어(5.2) "효과 없음"으로 표시한다.
