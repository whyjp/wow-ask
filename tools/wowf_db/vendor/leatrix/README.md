# Leatrix Maps 최소 추출 (표기와 함께 포함, 허락 미확인)

이 폴더에는 [Leatrix Maps](https://www.curseforge.com/wow/addons/leatrix-maps)(작성자 Leatrix)에서 기계적으로 읽은 **값만** 들어 있다. 라이선스는 CurseForge 표기로 **All Rights Reserved**이고 **저작자 허락은 아직 확인하지 못했다**(요청 문안 `docs/results/leatrix-permission-request.md`). 사용자 결정(2026-12-03)으로 저작자 표기와 함께 최소 추출만 포함한다.

| 파일 | 내용 |
|---|---|
| `leatrix_extract.json` | `_attribution`(출처 고지, 맨 앞), 지역 레벨(`zone_levels`: uiMapID → [최소, 최대]), 지점(`pois`: 던전/레이드/복합 입구, 영혼의 치유사, 포털, 이동 수단. 지도 번호, 좌표, 레벨, 영문 이름 키, 대상 지도) |
| `NOTICE.txt` | 짧은 출처 고지 |

포함하지 않는 것: Leatrix의 Lua 코드와 주석, 번역 사전(`Leatrix_Maps_Locale.lua`), 그림(BLP), 발견 타일, 비행 지점과 지역 이동 화살표를 포함한 그 밖의 모든 표.

## 재생성 (명시 명령일 때만 이 폴더의 파일을 다시 쓴다)
```
python -X utf8 tools/wowf_db/build.py build --leatrix --update      # 설치본 읽기 전용 → leatrix_extract.json
python -X utf8 tools/wowf_db/build.py build --leatrix               # 추출 파일 → data/db/local.sqlite (leatrix@버전 행)
```
설치 경로는 `--game-root`, 환경변수 `WOWF_GAME_ROOT`, 기본 `C:\World of Warcraft\_forever_` 순이다. 기본 `build`는 이 폴더의 파일을 바꾸지 않는다.

## 제거 (저작자나 권리자가 요청할 때, 사용자 결정 2026-12-05)
1. 이 폴더(`tools/wowf_db/vendor/leatrix/`)를 지운다. 코드는 파일이 없으면 Leatrix 행 없이 정상 동작한다.
2. `python -X utf8 tools/wowf_db/build.py build --leatrix` (또는 `build --no-leatrix`)로 DB의 Leatrix 행(`zone_levels`의 `leatrix@…`, `map_pois`)을 지운다.
3. 데이터 고지에서 Leatrix 를 뺀다: `dev/WowfAskData/Licenses/Leatrix-NOTICE.txt` 를 지운다(생성기는 오래된 고지 파일을 지우지 않는다). `THIRD_PARTY.txt` 의 Leatrix 항목은 1번 뒤 고지를 다시 만들면 빠진다(`build.py build` 의 애드온 단계).
4. 인게임 라이선스 탭 항목(`tools/addon_licenses.json` 의 `leatrix`, `python -X utf8 tools/gen_addon_licenses.py`)과 랜딩 `tools/site/i18n/*.json` 의 Leatrix 절을 정리한다.
5. `NOTICE.md`의 Leatrix 항목과 `docs/14-local-db.md` 15절, `docs/results/data-source-matrix.md`의 Leatrix 줄을 되돌린다(`docs/release-audit.md`의 확인 항목 참고).
