# 01. 클라이언트 환경

## 폴더 `[관찰]`
```
C:\World of Warcraft\                 ← 블리자드 런처 루트 (.build.info, Data, World of Warcraft Launcher.exe)
└─ _forever_\                         ← WoW Forever 클라이언트
   ├─ Wow.exe, wow_loader.dll, libxell.dll, icudt78l.dat, BlizzardError.exe, GFSDK_Aftermath_Lib.x64.dll
   ├─ .flavor.info    "Product Flavor!STRING:0 / wowf"
   ├─ .curseclient    CurseForge 인스턴스 GUID (36B)  → 02-curseforge.md
   ├─ Interface\AddOns\   애드온 21개 (Interface 에는 AddOns 외 폴더 없음)
   ├─ WTF\            Config.wtf, Account\<계정>\..., SavedVariables\ (Glue 계열)
   ├─ Errors\         Lua 오류 덤프 3개 (2026-11-19)
   ├─ Logs\           Client/Hotfix/QuestCache/EditMode 등 22개 로그
   └─ Cache, D3D12, Fonts, Speech, Utils
```

## 버전 `[관찰]` — 출처별로 값이 다름
| 출처 | 값 |
|---|---|
| `.build.info` (Branch `kr`, Product `wowf`) | `1.60.1.71139` (2026-12-02 재확인, 11-21엔 71037) |
| CurseForge 인스턴스 `gameVersion` | `1.60.1.70959` |
| Errors 덤프 헤더 (2026-11-19) | `build 70938` ("Retail Build" 라벨) |
| 갓존슨 README/CHANGELOG 대상 | `WoW 포에버 1.60.1.70938` |
| TOC `## Interface:` | `16001,120105` |

클라이언트는 패치되어 왔고(70938 → 70959 → 71037), 애드온 5.278은 70938 기준으로 작성됐다. 빌드가 올라가면 API가 바뀔 수 있으므로 업데이트 확인이 필요하다 (`06` TODO).
Interface `16001` = 1.60.1로 보이는 인코딩 `[미검증: 규칙 추정]`, `120105`는 리테일 12.1.5 계열 번호로 추정 `[미검증]`.

## 로케일/설정 `[관찰]` (`WTF\Config.wtf`, CVar 126개)
- `textLocale`/`audioLocale` = `koKR`, `portal` = `KR`, `agentUID` = `wowf`
- 그래픽: `GxApi D3D12`, `graphicsQuality 9`, `targetFPS 200`, `vsync 1`, `uiScale 0.70`(`useUiScale 1`), `userFontScale 1.1429`
- `currentGameMode 14`(의미 `[미검증]`), `lastCharacterIndex 3`
- Config.wtf 는 게임이 종료할 때 다시 쓰므로 편집은 게임 종료 상태에서만 한다.

## 로그 `[관찰]`
- `Logs\Client.log` 마지막 세션 종료 기록 2026-11-21 00:22. `Hotfix.log` 약 9.7만 줄, `AccountData.log` 8.6천 줄(대용량이니 grep으로만).
- `Errors\` 3건: 모두 `Blizzard_SharedTalentUI/Blizzard_SharedTalentUtil.lua:699 invalid option in 'format'`. 상세는 `06`.

## 확인한 사실이 아닌 것 (하지 말 것)
- "WoW Forever"의 정체(클래식 기반/별도 서버 등)와 API 차이는 로컬 파일만으로 단정할 수 없다. `06` TODO(웹 조사)로 둔다.
- `wow_loader.dll`, `libxell.dll` 의 역할은 확인하지 않았다 (읽기만 했고 분석 안 함).
