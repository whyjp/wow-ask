# 31. 갓존슨 연동 (와스크 ↔ 갓존슨 애드온)

와스크(WowfAsk)는 갓존슨 애드온(`GodJohnsonGoldBorder`)이 로드되어 있으면 안내·지도 길안내를 갓존슨에게도 알린다. 없거나 꺼져 있으면 아무 일도 하지 않고 와스크 단독 동작은 그대로다. 근거 표기: `[관찰]` = 이 PC 갓존슨 v6.0.1 코드를 읽어 확인, `[미검증]` = 인게임 확인 전.

## 1. 와스크가 갓존슨을 호출하는 방법 (현재 구현)

구현: `dev/WowfAsk/Core/Integrations.lua`(어댑터 표 `A.Integrations`), 호출 지점 `UI/Refs.lua` `A.MapToRef`.

### 1.1 감지 (세 조건 모두)
1. `C_AddOns.IsAddOnLoaded("GodJohnsonGoldBorder")` 가 `true` (없으면 전역 `IsAddOnLoaded` 폴백).
2. `type(_G.GJCompanion) == "table"` `[관찰: CompanionCore.lua:1]`.
3. `type(GJCompanion.NavigateMapLocation) == "function"`.

세 번째만 빠지면 "감지됐으나 함수 없음"으로 연동하지 않는다(버전 차이 대비).

### 1.2 지도 길안내 (지도 칩 `{m:}`, NPC 칩, 좌표가 있는 퀘스트 칩)
호출 순서는 항상 다음과 같다.
1. 표준 동작: `C_Map.SetUserWaypoint` + `SetSuperTrackedUserWaypoint(true)` (없으면 `OpenWorldMap`). 갓존슨 유무와 무관하다.
2. 그 뒤에 `GJCompanion.NavigateMapLocation(uiMapID, x, y, name)` 를 도트 호출(self 없음)로 한 번.
   - `uiMapID`: 양의 정수. 아니면 호출하지 않는다 `[관찰: Navigation.lua:608-609 이 같은 조건으로 false]`.
   - `x`, `y`: 와스크 좌표(0~100)를 100으로 나눈 0~1. 범위를 벗어나면 호출하지 않는다(보정하지 않는다).
   - `name`: 문자열(칩 이름). 없거나 빈 문자열이면 `nil` (갓존슨은 nil 을 허용 `[관찰: 같은 조건식]`).
   - 5번째 인자 `questOffer` 는 쓰지 않는다.
   - 반환 `true` 이면 상태 줄 끝에 ` · 갓존슨 길안내 연동`을 붙인다. `false`/에러여도 표준 결과와 문구는 그대로다.
3. 호출은 `pcall` 로 격리하고, 전투 중(`InCombatLockdown`)에는 호출하지 않는다(칩 클릭 자체도 기존 가드가 전투 중에는 막는다).

갓존슨 쪽 동작 `[관찰: Navigation.lua:608-609, 597-607]`: `NavigateMapLocation` 은 `{id=map, loc={x*100,y*100}, source='guide'}` 목적지를 만들어 `C.ActivateNavigation` 으로 지도 핀과 HUD 를 켠다. 갓존슨은 사용자 웨이포인트를 만들거나 훅하지 않는다(`Navigation.lua:1311` 주석). 그래서 와스크 표준 웨이포인트(블리자드 화살표)와 갓존슨 핀/HUD 가 같은 지점에 둘 다 생긴다. 화면이 혼란스러우면 `/wask gj off` 로 끈다(`[미검증]`: 인게임에서 어느 쪽이 거슬리는지 확인 후 갓존슨 사용 시 표준 웨이포인트를 생략하는 선택지를 검토).

### 1.3 퀘스트 칩: 추가 호출 없음 (결정과 근거)
퀘스트 칩(로그에 있음)은 기존대로 `QuestMapFrame_OpenToQuestDetails` + `C_SuperTrack.SetSuperTrackedQuestID(로그 기준 id)` 만 한다. 갓존슨은 이를 이미 따라간다.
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
