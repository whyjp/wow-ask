# 04. WTF / SavedVariables

## 레이아웃 `[관찰]`
```
WTF\
├─ Config.wtf                          전역 CVar (126개)
├─ gamecontrollerdb.txt, GamePadConfig_Default.json
├─ SavedVariables\                     Glue(로그인 화면) 계열: Blizzard_AddOnList / Console / GlueSavedVariables (+ .bak)
└─ Account\
   ├─ SavedVariables\                  (비어 있거나 글로벌 — 스캐너는 계정 폴더 안의 것을 기록)
   └─ <계정번호>#1\                    ← 계정 ID는 폴더명에 들어있어 git/문서에 쓰지 않는다
      ├─ SavedVariables\               계정 공용: Blizzard_* 8종 + GodJohnsonEngineStartup.lua + GodJohnsonGoldBorder.lua (각 .bak 동반)
      ├─ bindings-cache.wtf, config-cache.wtf, edit-mode-cache-account.txt, macros-cache.txt, ...
      └─ 92\                           서버 폴더(`92`) → 캐릭터 폴더 6개
         └─ <캐릭터-서버>\  AddOns.txt, config-cache.wtf, chat-cache.txt, layout-local.txt, edit-mode-cache-character.txt, SavedVariables\
```
`.bak` 은 게임이 쓰기 전에 만드는 직전 백업. `Blizzard_Console.lua` 는 154KB (콘솔 기록).

## `AddOns.txt` 해석 주의 (중요) `[관찰 + 추론]`
- 캐릭터별 `AddOns.txt`는 **명시적으로 바꾼 항목만** 기록한다. 캐릭터 6명 중 5명은 `Blizzard_ObjectiveTracker`, `Blizzard_CompactRaidFrames` 2줄뿐이다.
- 1명만 GodJohnson 21항목이 기록되어 있다 (21항목 중 11 enabled / 10 disabled, damage_2,4 + world_1,2 + 엔진·본체·데이터 5종 enabled).
- 그러나 GodJohnson SavedVariables 는 **다른 1명(AddOns.txt 2줄)** 에도 존재한다. 애드온은 `DefaultState` 에 따라 기본 활성이었던 것이다. **"AddOns.txt에 없다 = 꺼짐"이 아니다.**
- 따라서 캐릭터별 실제 활성 상태는 인게임(`/gjaddons` 또는 애드온 목록)에서만 확정 가능. 스캐너는 "명시 건수"와 "SV 존재"를 각각 기록한다.

## 다루는 법
- 편집 금지 구간: 게임 실행 중 / `.bak` 존재 시 덮어쓰기 주의. 수정 전 폴더 복사 백업(D: 로).
- 이 repo에는 **값을 복사하지 않는다**(채팅기록·재고·경매 DB 포함). 필요하면 키 이름/구조만 읽는 스크립트를 `tools/`에 추가.
- 계정/캐릭터 식별자는 문서에서 해시 라벨로 대체(`scan_addons.py` 참고).

## TODO
- `GodJohnsonGoldBorder.lua`(계정 SV)의 최상위 키 목록 추출기 (값 제외) → 설정 스키마 문서화.
- 설정 백업/복원 기능(`SettingsBackup.lua`, `SettingsTransfer.lua`)과 SV 파일의 관계 조사.
