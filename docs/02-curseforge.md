# 02. CurseForge 인식

## 인식 방식 `[관찰]`
1. 게임 폴더의 숨김 파일 `_forever_\.curseclient` 에 인스턴스 GUID 한 줄이 들어 있다: `<INSTANCE_GUID>(이 PC 값, 저장소에는 적지 않음)`.
2. CurseForge 앱 데이터 `%APPDATA%\CurseForge\agent\GameInstances\AddonGameInstance.json` (143KB, 배열)의 항목 하나와 GUID가 일치한다 (스캐너가 `curseclient_marker_matches: True` 로 검증).
3. 그 항목: `name: "Forever"`, `installPath: C:\World of Warcraft\_forever_\`, `gameTypeID: 1`(WoW), `gameVersion 1.60.1.70959`, `isValid/isEnabled true`, 설치일 2026-11-19, `preferenceAutoInstallUpdates false`(자동 업데이트 꺼짐).
4. 같은 폴더에 SQLite `agent\database\app.db`, `gamesCache.json`, 로그 `agent\logs\CurseClient\*.json`.

## 애드온 매칭 규칙 `[관찰]`
`categorySection.initialInclusionPattern`:
```
(?i)^([^/\\]+)[\\/]\1([\-|_](bcc|tbc|mainline|classic|vanilla|wrath|wotlkc|cata|mists|forever|camelot))?\.toc$
```
→ `폴더/폴더.toc` 또는 `폴더/폴더-forever.toc` 형태(플레이버 접미사 `forever` 지원). **개발 애드온도 `폴더명.toc` 규칙을 지키면 CurseForge가 애드온으로 인식**한다. 추가 포함: `Bindings.xml`.

## 설치된 프로젝트 `[관찰]` (인스턴스의 `installedAddons` = 1건)
| 항목 | 값 |
|---|---|
| 이름 | GodJohnson Integrated Addon |
| 프로젝트 ID / URL | 1707376 / https://www.curseforge.com/wow/addons/godjohnson-portrait-border |
| 설치 파일 | `GodJohnson-5.278.zip`, file id 9663720, 2026-11-17 업로드, 294,146,845 B(≈280MB) |
| 설치 시각 | 2026-11-19 (isModified false) |
| 파일 gameVersion | `1.60.1` (`isCompatibleWithClient: False` 플래그 — 의미 `[미검증]`, 앱 표시 문제일 수 있음) |
| 의존 프로젝트 | addonId 1696795, type 1 (**어떤 프로젝트인지 미확인**, `type 1` 의미 `[미검증]`) |
| 모듈(폴더) | 21개 — 디스크의 AddOns 폴더 21개와 정확히 일치. 미관리(unmanaged) 폴더 없음 |

## 절차
- **상태 확인**: `python -X utf8 tools/scan_addons.py` → `docs/generated/inventory.md` 의 "CurseForge 매핑" (로컬에서 스캐너로 생성, 저장소에는 없음).
- **업데이트**: CurseForge 앱에서 수행(자동 업데이트 꺼짐). 업데이트 후 스캐너 재실행하여 버전(5.278 → ?)과 파일 id 변화를 기록.
- CurseForge가 폴더 전체를 덮어쓰므로 **이 폴더 안을 직접 수정하면 업데이트 때 사라진다**. 개발 애드온은 별도 폴더명 사용 (`05`).
- 직접 수정 여부는 `isModified` 로 앱이 추적.

## TODO
- 의존 프로젝트 1696795 확인 (CurseForge 웹/API, 로컬엔 설치돼 있지 않음 → 선택/필수 의존인지).
- CurseForge API(키 필요) 사용 여부 결정. 현재는 로컬 JSON만 읽는다.
