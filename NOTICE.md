# 제3자 고지 (NOTICE) - Wow Ask

Wow Ask(와스크, 저장소 `wow-ask`)의 코드는 GPL-3.0으로 배포한다(`LICENSE`). 예외로 와스크 CSS 패키지(`css/` 폴더의 CSS와 SVG)는 MIT(`css/LICENSE`)이고, 그 안의 Wanted Sans 글꼴은 SIL OFL 1.1이다(아래 "Wanted Sans" 절의 와스크 CSS 항목). 이 문서는 프로젝트가 참고하거나 이용한 제3자 프로젝트, 데이터, 문서와 그 관계를 적는다. 확인 방법과 한계도 함께 적는다.

확인일: 2026-12-03(원천별 고지), 2026-12-05(데이터 팩 고지, Leatrix 포함 결정, 권리 주장 없음 문구), 2026-12-06(압축 데이터 팩 커밋, wago 데이터 고지 문구), 2026-12-11(wago 빌드 71346, 아이템 핫픽스).

와스크는 로컬 DB(`local.sqlite`) 같은 패키징된 데이터에 대한 소유권이나 독점 권리를 주장하지 않는다. 데이터의 권리는 아래 각 원천의 권리자에게 있고, 각 원천의 라이선스와 표기를 따른다. 데이터와 함께 나가는 고지는 `licenses/`(목록은 `THIRD_PARTY.txt`, 생성기 `tools/wowf_db/build.py`)에 있다.

## 요약

| 대상 | 관계 | 저장소에 들어간 것 | 라이선스 |
|---|---|---|---|
| [QuestieDB](https://github.com/Questie/QuestieDB), [Questie](https://github.com/Questie/Questie) | 로컬 DB 생성 원천 | 라이선스 사본, 그리고 압축 데이터 팩(`datapack/local.sqlite.xz`)에 가공한 값이 들어간다 | GPLv3 의도, 과거 기여분 불균일 |
| [OpenMap](https://github.com/openmap-world/openmap) | 지역 레벨대, 던전 입구, 던전 보스 위치 데이터 원천 | 라이선스 사본(`licenses/OpenMap-MIT.txt`), 그리고 압축 데이터 팩(`datapack/local.sqlite.xz`)에 가공한 값이 들어간다 | MIT(Blizzard 아트 제외) |
| [wowsims/forever](https://github.com/wowsims/forever) | 아이템 능력치·무기 피해 수치와 빈 품질 보정 데이터 원천 | 라이선스 사본(`licenses/wowsims-forever-MIT.txt`), 그리고 압축 데이터 팩(`datapack/local.sqlite.xz`)에 가공한 값이 들어간다 | MIT |
| [What's Training](https://github.com/fusionpit/WhatsTraining) | 직업 교관 주문의 배우는 레벨·훈련 비용, 퀘스트로 배우는 직업 주문, 전문기술 숙련 단계·제조법의 요구 숙련도·훈련 비용·획득처(포에버 Camelot 데이터) | 라이선스 사본(`licenses/WhatsTraining-MIT.txt`), 그리고 압축 데이터 팩(`datapack/local.sqlite.xz`)에 가공한 값이 들어간다 | MIT |
| [forever-db](https://github.com/foreverfraddons/forever-db) (ForeverDB) | 드롭 확률, 처치당 골드, 판매처·관측 가격, 이동망, 포에버 전용 행(병합 DB 릴리스) | 원천별 라이선스 사본(`licenses/ForeverDB-*.txt`), 그리고 압축 데이터 팩(`datapack/local.sqlite.xz`)에 가공한 값이 들어간다 | GPL-3.0(forever-db 표기, 병합 데이터 전체. QuestieDB 유래분 단서는 QuestieDB 행, Drop Tables 는 CC BY-SA 4.0 유지. 원천: QuestieDB, VMaNGOS GPL-2.0+, cMaNGOS GPL-3.0, AllTheThings MIT, pfQuest MIT, LegacyForever·Shortest Path Forever GPL-3.0+, Drop Tables CC BY-SA 4.0) |
| [Leatrix Maps](https://www.curseforge.com/wow/addons/leatrix-maps) (작성자 Leatrix) | 지역 레벨과 지도 지점(던전/레이드 입구, 영혼의 치유사, 포털, 이동 수단) 최소 추출 | **추출 값을 포함해 배포함**(`tools/wowf_db/vendor/leatrix/`, 압축 데이터 팩에도 포함). 코드, 번역, 그림은 없음 | **All Rights Reserved**(CurseForge 표기). **저작자 허락 미확인** |
| [wago.tools](https://wago.tools) DB2 내보내기 | 로컬 DB 생성 원천 | 고지문(`licenses/Blizzard-WagoDB2.txt`), 그리고 압축 데이터 팩(`datapack/local.sqlite.xz`)에 가공한 값이 들어간다. 재배포 허락은 확인하지 못했다 `[미검증]` | 오픈소스 라이선스 없음(Blizzard 게임 데이터) |
| Blizzard UI 소스 미러([Gethe/wow-ui-source](https://github.com/Gethe/wow-ui-source) `forever` 브랜치), [Warcraft Wiki](https://warcraft.wiki.gg) | API 문서 참고, 게임 API 사전 배포(`datapack/api/`) | 게임 API 사전(`datapack/api/catalog.json`, 함수·이벤트·표의 이름과 인자·반환 형식), 파생 상수 1개(`dev/WowAsk/Query/RpcDeny.lua`, API 이름 목록). 테스트 표본은 손으로 쓴 모양 흉내 | Blizzard 권리. 위키 라이선스는 각 페이지 표기 참고 |
| [azeroth.wiki](https://azeroth.wiki)(구 wowdb.wiki) | 질문 단위 실시간 조회 | 없음(대량 수집 안 함) | 데이터 라이선스 없음 |
| [wowf.io](https://wowf.io/ko) (비공식 팬 사이트) | 질문 단위 소량 조회(`wowf_io_lookup`, 허용 경로만), 위키 포에버 차이 항목의 출처 | 없음(사실 몇 줄과 URL 을 출처로 인용. 대량 수집·복제 안 함) | 라이선스 고지 없음. 이용약관은 출처를 밝힌 인용 허용, 통째 복제·자동 대량 수집 금지 |
| [pystray](https://github.com/moses-palmer/pystray) 외 실행 의존성(pywebview 등) | 트레이 아이콘, 앱 창(설치 때 PyPI 에서 받음) | 없음(동봉하지 않음. 전문은 `LICENSE-LGPL-3.0`) | pystray LGPL-3.0, 나머지 BSD-3-Clause·MIT 등 |
| 비공식센터(begchi.com) 탈것 가격 글(2026-11-15) | 위키 `forever-mount-costs` 의 훈련비·할인 사실 출처(사용자 제공) | 없음(수치 사실만 인용, 문장·구성은 옮기지 않음) | CC BY-NC-ND(저작자 표시, 비영리, 변경 금지). 출처를 밝히고 사실만 쓴다 |
| games.gg 와우 포에버 탈것 가이드(2026-11-16, 11-25 수정) | 같은 위키 페이지의 훈련비·첫 탈것·직업 탈것 사실 출처(사용자 제공) | 없음(사실만 인용) | 각 작성자 권리. 라이선스 고지는 확인하지 않았다 |
| Blizzard 뉴스 'WoW Forever deep dive panel recap' | 같은 위키 페이지의 탈것 비용 방식(훈련비에 탈것 포함) 출처 | 없음(한 문장 요지만) | Blizzard 권리 |

## QuestieDB와 Questie

- 쓰는 것: `tools/wowf_db/build.py`가 QuestieDB의 Forever 데이터와 한국어 이름을 내려받아 로컬 DB(`data/db/local.sqlite`)를 만든다. 퀘스트, NPC, 아이템, 오브젝트, 한국어 이름, 좌표를 쓴다.
- 고정: QuestieDB `e1850586952b2968cfe17bc2382eb7ece3cdb5af`(2026-12-02, 취득 2026-12-03; 이전 고정 `08d2eaa6`에서 올렸고 `data/Forever/*` 파일의 blob sha는 같았다), 라이선스 참고용 Questie `LICENSE.md`는 `6c70af1cc283ad4821a5a7b5e9d10f061c343754`(이전 `70646dc`; `LICENSE.md` blob sha 는 같다). 잠금 파일은 `tools/wowf_db/SOURCES.lock.json`.
- **포에버 델타(Base + Traces + Fixes)와 Forever/legacy 퀘스트 보정**: 같은 QuestieDB 저장소의 `src/corrections/Forever/`(`legacy/classicQuestFixes.lua`, `generated/foreverBase{Quest,Npc,Object,Item}.lua`, `traces/forever*Traces.lua`, `foreverQuestFixes.lua` 등)와 심볼 해석용 `src/corrections/enum/{zones,quests,npcs,items,expansions}.lua`를 빌드 때 받아(잠금 sha, 파일 단위) 로컬 DB(`origin` 열: base|delta|traces|fixes, legacy 가 고친 기존 행은 `origin` 이 base 이고 `layers` 에 legacy 가 남는다)에만 반영한다. **데이터는 저장소에 넣지 않고** 코드, 시험, 이 고지만 둔다(시험은 합성 Lua만 쓴다). GPL-3.0 의도와 과거 기여분 불균일은 위와 같다. 추가 단서: 델타의 각 항목에는 Wowhead Forever 페이지 주석(`wowhead.com/forever/quest=...`)이 붙어 있어 **Wowhead 유래 데이터를 담고 있고, 그 재배포 권리는 QuestieDB 고지로 정리되지 않았다** `[미검증]`. 트레이스 계층은 플레이어 애드온이 관찰한 기록의 집계다. 그래서 도구는 델타 유래 퀘스트에 `status: community`(포에버 클라이언트 확인 전)를 붙이고, 공개 전환 전 확인 항목을 `docs/release-audit.md` 4절에 뒀다. 적용하지 않은 것: `legacy/` 의 NPC·오브젝트·아이템·평판·itemStart 보정 파일, 진영별 동적 보정(`LoadDynamic`).
- **퀘스트 보상 경험치**: 같은 고정 sha 의 `support/Forever/QuestXP/xpDB-classic.lua`(생성 파일, 클래식 기준 값)와 `xpDB-traces.lua`(플레이어 관찰 집계)를 빌드 때 받아(잠금 sha, 파일 단위) 퀘스트 ID별 `{퀘스트 레벨, 경험치}`만 로컬 DB `quest_xp` 표로 옮긴다(`tools/wowf_db/questxp.py`). traces 는 관찰 집계라 정확한 게임 지급량이 아닐 수 있다. 원본 Lua 는 저장소에 넣지 않는다.
- 변경 고지: 원본 Lua는 실행하지 않고 파싱했다. 필드를 골라 SQLite 표의 행으로 다시 썼고, 한국어 이름을 병합했고, 지역 ID를 uiMapId로 바꿔 spawn·trigger 점마다 `locations` 표에 한 행으로 남겼다(좌표 재투영 없음). 순찰 경로는 연속 중복점을 줄이고 경로당 100점으로 솎아 `waypoints` 표에 남겼다. 델타 계층과 Forever/legacy 퀘스트 보정(`legacy/classicQuestFixes.lua`)만 적용하고, 나머지 `legacy/` 보정 파일과 동적 보정은 적용하지 않았다. 날짜와 상세 내역은 `licenses/CHANGES.txt`. 배포할 때는 생성기 소스를 함께 제공한다.
- **원본 `local.sqlite` 와 생성기 출력(`data/`)은 저장소에 넣지 않는다**(`.gitignore`). 저장소에는 생성기 소스, 라이선스 사본(`licenses/`), 변경 고지(`CHANGES.txt`), 출처 고지(`THIRD_PARTY.txt`), 그리고 `local.sqlite` 를 xz 로 압축한 데이터 팩(`datapack/local.sqlite.xz`와 `manifest.json`)이 있다. 단위 테스트에는 원본 형식을 흉내 낸 몇 줄짜리 표본만 있다.
- 예외적으로 근거 검증 평가 세트 `tools/wowf_ask/eval_grounding/questions.json`(74문항)에는 로컬 DB에서 조회한 일부 이름, ID, 좌표가 정답 조건으로 고정되어 있다(`make_truth.py`로 생성). 소량의 사실 값이며 표 전체를 옮긴 것은 아니다.
- 라이선스 단서: QuestieDB `LICENSE.md`는 데이터와 스키마가 Questie에서 왔고, 과거 기여자 100여 명의 동의를 다 받지 못했으므로 "when in doubt consider QuestieDB content not covered above as 'all rights reserved'"라고 적는다. Questie 팀은 GPLv3 조건의 포크와 복사를 용인하지만 모든 기여자를 대신해 약속할 수 없다고 밝힌다. 그래서 와스크는 이 데이터를 GPL-3.0으로 확정된 데이터로 취급하지 않는다. Questie 이름과 로고는 쓰지 않는다.
- 자세한 내용: `docs/14-local-db.md`, `licenses/THIRD_PARTY.txt`

## wago.tools DB2 (Blizzard 게임 데이터)

- 쓰는 것: wago.tools의 DB2 공개 CSV 내보내기(제품 `wowf`, 빌드 `1.60.1.71346`, 취득 2026-12-11)에서 주문, 직업 기술 랭크, 특성, 제작법, 마법부여, 업적, 평판, 종족, 직업, 던전, 지역 이름, 아이템 품질과 아이콘, 아이템 속성(판매가, 귀속, 착용 부위, 중첩 등), 던전 조율 레벨(ContentTuning, MapDifficulty), 비행 지점과 경로(TaxiNodes, TaxiPath), 클라이언트 NPC·고정 오브젝트 이름(Creature, GameObjects: 빈 한국어 이름 채우기, 2026-12-04), 아이템 세트 구성품과 세트 효과(ItemSet, ItemSetSpell, 2026-12-04), 아이템 영어 핫픽스 값(ItemSparse `useHotfixes=1`, 빈 칸만 채움, 2026-12-11), 주문 수치(재사용 대기시간, 지속시간, 사거리, 비용, 시전 시간, 효과 값과 설명 변수 정의)를 받아 로컬 DB를 만든다. 주문 설명의 `$` 변수는 같은 빌드 값으로 푼 사본을 따로 둔다. 파일 80개의 SHA-256은 `SOURCES.lock.json`의 `wago` 항목에 있다. CSV 경로만 테이블·로케일당 1회 순차로 받았고, 웹 UI나 코드는 쓰지 않았다. 클라이언트에 등록된 항목이 서버에서 개방되었다는 뜻은 아니다.
- 권리: Blizzard Entertainment 게임 데이터다. 오픈소스 라이선스를 주장하지 않으며 권리는 각 권리자에게 있다. 이 데이터는 wago.tools의 공개 DB2 CSV 내보내기에서 받아(CSV 경로만, 순차, 요청 간격을 둠) 가공해 압축 데이터 팩(`datapack/local.sqlite.xz`)에 포함해 배포한다. 권리자가 요청하면 해당 내용을 뺀 새 버전을 낸다. 릴리스 처리(새 버전, yank, 안내)는 `docs/36d-licenses-notices.md` 4절 2~4단계와 같다. wago 값만 뺀 빌드 옵션은 아직 없고 필요해지면 만든다(아래 배포 단서). 고지 전문은 `licenses/Blizzard-WagoDB2.txt`에 있다.
- 배포 단서 `[미검증]`: wago.tools 나 Blizzard Entertainment 가 이 데이터의 재배포를 허락했는지는 확인하지 못했다. 이 고지의 문구는 허락을 받았다는 뜻이 아니다. 와스크를 GPL-3.0으로 공개 배포하면서 Blizzard 게임 데이터를 다시 배포해도 되는지도 확인하지 못했다(`docs/release-audit.md` 15항에 열린 항목으로 둔다). wago 값만 팩에서 빼는 빌드 옵션이 아직 없다(`build --no-leatrix` 는 Leatrix 전용, 필요해지면 만든다).
- 고지 전문의 요청 UA 줄(`Blizzard-WagoDB2.txt`)은 그 파일들을 받을 때 실제로 보낸 값의 기록이다(`SOURCES.lock.json` 의 `wago.user_agent`).
- 게임 클라이언트에서 얻은 한국어 이름: 원천 표에 한국어가 비어 있던 NPC 이름과 퀘스트 제목 일부는 게임 클라이언트에서 얻은 값으로 채우고(사용자 결정 2026-12-05: 로컬 UI 에서 확인한 값의 수기 기록으로 취급), 로컬 DB와 데이터 팩에 그대로 넣는다(사용자 결정 2026-12-05, `docs/release-audit.md` 4절 13항). 이 값도 Blizzard 게임 데이터이며 권리는 Blizzard Entertainment에 있다. 사이드카 파일(`data/db/collected/`)은 저장소에 넣지 않고, 값은 데이터 팩에 들어간다.
- 교차 검증 기록: 빌드한 PC에 갓존슨 통합 애드온이 설치돼 있으면 로컬 DB `value_conflicts` 표에 그 `ItemCatalogData`(wago DB2 변환본) 값 중 우리 값과 다른 것이 비교 값으로 남는다. 갓존슨이 직접 쓴 안내와 좌표는 남기지 않는다(`tools/wowf_db/validate.py`).
- 대시보드 아이콘은 실행 중 필요할 때 wago.tools에서 받아 로컬 캐시(`data/ask/icons/`)에만 두며 배포하지 않는다.

## OpenMap (지역 레벨대와 던전 입구)

- 쓰는 것: `tools/wowf_db/build.py build --openmap`이 OpenMap의 `OpenMap/Data/Forever/Levels.lua`(지역 레벨대), `OpenMap/Data/Forever/Places.lua`(던전 입구와 레벨), `OpenMap/Data/Forever/DungeonBosses.lua`(보스가 던전 지도 그림 위 어느 층 어디인지, 2026-12-04 같은 고정 커밋에서 파일만 추가)를 받아 로컬 DB의 `zone_levels`, `dungeon_entrances`, `dungeon_boss_places` 표를 만든다. 저장소 `https://github.com/openmap-world/openmap`, 고정 커밋 `0c8c81273e454ae2a0079c9cdbe444fcf054d9c0`(2026-11-29), 취득 2026-12-03. 파일 단위로만 받았다(저장소 복제 없음). 잠금은 `tools/wowf_db/SOURCES.lock.json`.
- 라이선스: MIT, `Copyright (c) 2026 OpenMap contributors`. 이 라이선스는 OpenMap의 코드, 데이터 표, 도구에 적용되며 World of Warcraft 아트로 만든 텍스처와 손으로 고친 지도 아트(Blizzard 소유)는 제외한다고 `LICENSE`가 밝힌다. 와스크는 그 텍스처와 아트를 쓰지 않는다. 라이선스 전문은 OpenMap `LICENSE` 그대로 `licenses/OpenMap-MIT.txt`에 있고 아래에도 싣는다.
- 변경 고지: 원본 Lua는 실행하지 않고 값만 파싱했다. 지역 레벨대는 uiMapID로 `areas`와 맞춰 한국어 이름을 붙였고, 던전 입구는 대륙 월드 좌표를 wago `UiMapAssignment` 존 경계로 존 지도 좌표(근사)로 바꿨다. 이름이 맞지 않는 항목은 한국어 이름을 비워 뒀다.
- 상류 `[인용]`: `Levels.lua` 머리말은 레벨대를 Warcraft Wiki "Zones by level (original)" 표에서 손으로 옮겼다고 적는다. 위키 콘텐츠의 라이선스는 이 작업에서 확인하지 않았다 `[미검증]`. MIT로 배포된 파일이 위키 표를 옮긴 것이라는 점만 밝힌다.
- 상류 `[인용]`: `DungeonBosses.lua` 머리말은 위치가 게임 안 입력, MoP 클래식과 리테일 모험 안내서(JournalEncounter), 플레이어 제보에서 왔다고 적는다. 그 원천들의 라이선스는 이 작업에서 확인하지 않았다 `[미검증]`. 값은 포에버 클라이언트로 확인한 것이 아니다. MIT로 배포된 파일이 그 자료를 옮긴 것이라는 점만 밝힌다.
- 같은 목적의 Leatrix Maps 데이터는 아래 Leatrix 항목을 본다(별도 행으로 추출 포함, 허락 미확인).
- 원본 `local.sqlite` 는 저장소에 넣지 않는다(`.gitignore`). 가공한 값은 압축 데이터 팩에 들어간다.

<details>
<summary>OpenMap MIT License 전문 (OpenMap <code>LICENSE</code>)</summary>

```
MIT License

Copyright (c) 2026 OpenMap contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

--------------------------------------------------------------------------------

This licence covers OpenMap's code, data tables and tools. It does not cover the
textures made from World of Warcraft's own art (listed in
OpenMap/Media/Textures/NOTICE.md), nor the hand-edited copies of its map art and
border in art/edits/: that art belongs to Blizzard Entertainment,
and is included only so the addon looks like the game's own map. Bundled
libraries keep their own licences (OpenMap/LICENSES).
```

</details>

## wowsims/forever (아이템 능력치와 무기 피해)

- 쓰는 것: `tools/wowf_db/build.py build --wowsims`가 wowsims/forever의 `assets/database/db.json`, `assets/database/leftover_db.json`(아이템), `proto/common.proto`(능력치 번호와 이름, `enum Stat`), 루트 `LICENSE`를 받아 로컬 DB `items`의 `stats`, `weapon_min_damage`, `weapon_max_damage`, `weapon_dps`, `weapon_speed`, `random_suffix`, `item_set_name` 열을 채우고 비어 있는 품질만 보탠다. 저장소 `https://github.com/wowsims/forever`, 고정 커밋 `6d9f826e21a1a0f5b0a93c79e26f63917aa77cf9`(2026-12-03T08:41:14Z), 취득 2026-12-03. 파일 단위로만 받았다(저장소 복제 없음, 4개 약 4.5MB). 잠금은 `tools/wowf_db/SOURCES.lock.json`.
- 라이선스: MIT, `Copyright (c) 2022 wowsims team`(저장소 `LICENSE`를 직접 읽어 확인, GitHub API `license.spdx_id`도 `MIT`) `[관찰]`. 전문은 `licenses/wowsims-forever-MIT.txt`(바이트 그대로, blob `c056df1b…` 일치)에 있고 아래에도 싣는다.
- 상류 `[관찰]`: wowsims는 `tools/database/generator-settings.json`(Product `wowf`)대로 포에버 클라이언트 DB2에서 이 파일을 만든다. 어느 클라이언트 빌드에서 만들었는지는 저장소에 남지 않는다 `[미검증]`. wowsims 자체 판단 값(`sources`, `phase`, `procRate` 등 AtlasLoot·Questie·wowhead 입력에서 온 값)은 쓰지 않는다.
- 변경 고지: JSON 값만 읽고 능력치 번호를 `enum Stat` 이름으로 바꿨다. 기본 수치(`scalingOptions["0"]`)만 쓴다. 원본 `local.sqlite` 는 저장소에 넣지 않고(`.gitignore`), 가공한 값은 압축 데이터 팩에 들어간다.

<details>
<summary>wowsims/forever MIT License 전문 (wowsims/forever <code>LICENSE</code>)</summary>

```
MIT License

Copyright (c) 2022 wowsims team

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

</details>

## What's Training (직업 교관 훈련 비용)

- 쓰는 것: `tools/wowf_db/build.py build --training`이 What's Training의 `Classes/Camelot/<직업>.lua` 9개(교관 주문의 배우는 레벨, 기본 훈련 비용, 선행 주문, 특성 요구), `Classes/Camelot/QuestSpells.lua`(퀘스트로 배우는 직업 주문), `Crafting/Recipes/Camelot/<전문기술>.lua` 12개(전문기술 숙련 단계와 제조법의 요구 숙련도, 교관 비용, 획득처, 만드는 아이템; 2026-12-04 추가), 루트 `LICENSE`를 받아 로컬 DB `trainer_spells`, `quest_spells`, `profession_spells` 표를 만든다. 저장소 `https://github.com/fusionpit/WhatsTraining`, 고정 커밋 `59763c2105428ccf99926919824c23d850bfbaa4`(2026-11-26), 취득 2026-12-03(전문기술 파일 2026-12-04, 같은 커밋). 파일 단위로만 받았다(23개). 잠금은 `tools/wowf_db/SOURCES.lock.json`.
- 포에버 데이터 `[관찰]`: `Camelot`은 포에버 게임 종류다. TOC가 `[AllowLoadGameType camelot]`에서 ForeverCore와 ClassTrainerPlusForever를 선택 의존으로 두고, 데이터에 포에버 주문 ID(예 1296017)와 스카이본 종족(95, 96)이 있다.
- 라이선스: MIT, `Copyright (c) 2019`(저장소 `LICENSE`를 직접 읽어 확인, GitHub API `license.spdx_id`도 `MIT`) `[관찰]`. 전문은 `licenses/WhatsTraining-MIT.txt`(바이트 그대로, blob `75de305d…` 일치)에 있고 아래에도 싣는다.
- 변경 고지: Lua는 실행하지 않고 리터럴 표 두 종류만 읽었다. 주문 이름은 wago `SpellName`에서 붙였다. 비용은 교관 기본 가격이며 평판 할인은 반영하지 않았다. 원본 `local.sqlite` 는 저장소와 애드온 패키지에 넣지 않고, 가공한 값은 압축 데이터 팩에 들어간다.

<details>
<summary>What's Training MIT License 전문 (<code>LICENSE</code>)</summary>

```
MIT License

Copyright (c) 2019

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

</details>

## forever-db (ForeverDB 병합 DB)

- 쓰는 것: `tools/wowf_db/build.py build --foreverdb`가 `https://github.com/foreverfraddons/forever-db`의 릴리스 `latest` 자산 `forever.json.gz`(버전 `2026.12.03.70`, 태그 `v2026.12.03.70` = 커밋 `32fba96fb55e7a7ee32d6416b37a616e225eec97`, sha256 `19d9e3482d689dee597399ee615fcfbe3d691eecc7df73ac5ccfe98096fce820`, 취득 2026-12-03)를 받아 로컬 DB에 드롭 확률, 처치당 골드, 판매처와 관측 가격, 이동망(비행 지점·경로, 부두·노선, 포털, 순간이동), 비행 조련사, 우리 DB에 없는 npc/object/item/quest 행을 더한다. 동선·거리·경로 도구의 이동망(`taxi_paths.seconds` 비행 시간, `travel_links` 배·비행선 노선과 포털, `travel_teleports` 순간이동 도착 좌표, 지점의 지역을 정하는 지형 칸 `agrid`)도 이 릴리스의 Shortest Path Forever 유래 값과 클라이언트 지형 파생 값을 쓴다(`docs/14` 23절). 우리 값은 덮어쓰지 않는다(`docs/27`).
- 라이선스: forever-db 는 병합 데이터 전체를 GPL-3.0으로 배포한다고 표기한다. 다만 QuestieDB 유래분의 혼재 단서는 위 QuestieDB 절 그대로이고, Drop Tables 자료는 CC BY-SA 4.0 을 유지한다. 원천별 고지는 같은 커밋의 `ForeverDB/LICENSE-DATA.txt`, `LICENSE-AllTheThings.txt`(MIT), `LICENSE-pfQuest.txt`(MIT), `LICENSE-DropTables.txt`(CC BY-SA 4.0)이고 `licenses/ForeverDB-*.txt`에 바이트 그대로 있다. Drop Tables 자료는 권리자가 `LICENSE-DropTables.txt` 에 정한 형식대로 "Forever Drop Tables contributors, https://github.com/valcheffnet/DropTables"(CC BY-SA 4.0)로 표기한다(상류 `LICENSE-DATA.txt` 의 "Drop Tables contributors" 는 짧게 줄인 상류 표기 오류로 보고 따르지 않는다). 이 자료는 Blackthornes Farmer(MIT), "Data from Efficient Games (https://efficient.games), licensed under CC BY 4.0", "Data from Everloot (https://everloot.app), CC BY-SA 4.0"의 집계를 포함한다. 와스크 배포도 GPL-3.0으로 연다(사용자 결정 2026-12-03).
- Wowhead 유래 부분: forever-db README는 QuestieDB의 generated delta-base가 Wowhead 포에버 페이지에서 만들어졌다고 밝힌다. 이 릴리스는 그 부분을 포함한 것으로 본다 `[추정]`(`docs/27` 2절). 우리 QuestieDB 잠금도 같은 계층을 쓰며 위 QuestieDB 항목에 적었다.
- 변경 고지: JSON 값만 읽고, 드롭 확률은 아이템마다 상위 40 출처와 우리 QuestieDB 드롭 쌍만 남겼다. 포에버 전용 아이템 행은 클라이언트 표 값으로 맞췄다. 원본 `local.sqlite` 는 저장소와 애드온 패키지에 넣지 않고, 가공한 값은 압축 데이터 팩에 들어간다.

## Leatrix Maps (지역 레벨과 지도 지점)

- 작성자: **Leatrix**. 프로젝트: https://www.curseforge.com/wow/addons/leatrix-maps . 이 값들은 Leatrix Maps에서 왔다.
- 라이선스: CurseForge 표기 **All Rights Reserved**. **저작자 허락 상태: 미확인**(요청도 아직 보내지 않았다. 요청 문안 초안은 `docs/results/leatrix-permission-request.md`).
- 사용 방식(사용자 결정 2026-12-03): 사용자가 설치한 Leatrix Maps 1.60.39를 읽기 전용으로 읽어 **값만** 추출해 저장소에 포함한다(`tools/wowf_db/vendor/leatrix/leatrix_extract.json`, 파일 맨 앞 `_attribution`에 출처 고지). 추출 대상: 지역 레벨(minLevel/maxLevel), 던전/레이드 입구와 레벨 범위, 영혼의 치유사, 포털, 이동 수단(지도 번호, 좌표, 영문 이름 키, 대상 지도). 포함하지 않는 것: Lua 코드와 주석, 번역 사전, 그림, 발견 타일, 비행 지점과 지역 이동 화살표를 포함한 그 밖의 표. 갓존슨 파일 안의 Leatrix 표는 읽지도 복사하지도 않았다.
- 표기: 로컬 DB 행의 출처는 `leatrix@<버전>`이고 도구 결과에 `Leatrix Maps (Leatrix)`가 붙는다. 이 값이 답에 쓰이면 말풍선 하단 출처 줄과 대시보드 출처에 `리트릭스맵 (Leatrix)`을 표시한다.
- 저장소 안 문안 `docs/results/leatrix-permission-request.md` 는 "설치본을 읽는 방식으로 바꾼다"는 대안을 담고 있어 아래 2026-12-05 결정과 맞지 않는다. 보낼 문안은 저장소 밖 초안을 쓴다.
- 공개 데이터 팩(사용자 결정 2026-12-05): 이 값은 저작자 표기와 함께 공개 데이터 팩(`docs/33` R3의 `local.sqlite`)에도 그대로 들어간다. 허락을 포함 조건으로 두지 않았고, 사용 허락과 이의 여부를 묻는 협조 메일을 보낼 예정이다(초안은 저장소 밖, 발송은 사용자). 허락 없이 공개하는 데 따른 위험은 `docs/release-audit.md` 4절 11항에 적었다.
- 제거: 저작자나 권리자가 요청하면 `tools/wowf_db/vendor/leatrix/` 폴더를 지우고 `build --leatrix`(또는 `--no-leatrix`)로 DB 행을 지운다. 나머지 기능(OpenMap, 게임 API)은 그대로 동작한다. 공개 전환 전 확인: `docs/release-audit.md` 4절.

## Blizzard UI 문서와 API

- 게임 API 사전(`datapack/api/catalog.json`과 `deny_extra.json`)은 `tools/wowf_ask/wask/api_catalog.py`가 Gethe/wow-ui-source `forever` 브랜치(커밋은 `datapack/api/manifest.json`의 `source.sha`)의 `Blizzard_APIDocumentationGenerated` 문서에서 만든 목록이고, 저장소와 wheel(`wask/resources/data/api/`)에 포함한다. 원본 Lua 문서는 넣지 않는다. 배포는 저장소 관리자의 판단이고, 원천의 별도 라이선스 문구는 확인하지 못했으며 재배포 허락을 확인한 사실은 없다. 권리자가 요청하면 해당 내용을 뺀 새 버전을 낸다. 고지 원문은 `datapack/api/NOTICE.txt`.
- 사전을 새로 만드는 것은 선택이다: `api_catalog.py build`가 `gh api`로 문서를 내려받아 `data/ask/api/`에 만들고, `python -X utf8 tools/wowf_db/build.py pack-api`가 `datapack/api/`로 옮긴다.
- `tools/wowf_ask/testdata/api_sample*.lua`는 그 문서의 모양을 손으로 흉내 낸 테스트 표본이다(파일 첫 줄에 명시).
- `dev/WowAsk/Query/RpcDeny.lua`는 그 목록에서 `tools/wowf_ask/gen_rpc_deny.py`가 뽑은 거부 API 이름 상수다. 함수 이름만 담고 문서 본문은 담지 않는다.
- 문서의 API 설명은 공개 문서(Warcraft Wiki, UI 소스 미러)를 읽고 요약한 것이다.
- World of Warcraft와 관련 이름은 Blizzard Entertainment, Inc.의 상표 또는 등록 상표다.

## azeroth.wiki (구 wowdb.wiki)

- 백엔드는 질문마다 필요한 엔티티 몇 건만 azeroth.wiki MCP로 조회한다(`tools/wowf_ask/wask/wowdb.py`). 외부로는 게임 엔티티 이름만 보낸다.
- 약관 검토 결과 대량 수집과 재배포는 하지 않는다(`docs/results/data-source-wowdb.md`). 저장소에 그 사이트의 데이터 사본은 없다.

## wowf.io (와우 포에버 비공식 팬 사이트)

- 성격: 개인이 운영하는 비공식 팬 사이트다. Blizzard 와 무관하다. 게임 화면·아이콘·데이터의 권리는 Blizzard 에, 사이트가 쓴 글·번역·분석·계산 결과의 권리는 운영자에게 있다. 오픈소스나 데이터 라이선스 고지는 없다(2026-12-05 확인).
- 이용 조건(2026-12-05 원문 확인): robots.txt 는 모든 에이전트에 `/` 를 허용하고 `/players/` 아래(캐릭터 등)만 막는다. 이용약관(시행 2026-11-08)은 사이트 이름과 주소를 밝힌 인용·공유를 허용하고, 내용을 통째로 복제하거나 자동 프로그램으로 대량 수집해 다른 곳에 다시 싣는 것과 짧은 시간에 많은 요청을 보내는 것을 금지한다.
- 우리의 사용 방식:
  - 백엔드 도구 `wowf_io_lookup`(`tools/wowf_ask/wask/wowf_io.py`)은 로컬 DB 와 위키 메모에 근거가 없을 때만 부르도록 도구 설명이 지시하고, 코드는 질문당 실제 요청을 최대 2번으로 제한한다(캐시 적중은 세지 않는다). 원격을 허용하는 깊은 답에서만 호출을 허용한다. 리다이렉트는 https://wowf.io 의 허용 경로로 가는 것만 따라간다.
  - 허용 경로 목록(`/ko/level-up/mounts`, `/ko/items/<id>`, `/ko/quests/<id>`, `/ko/news/<slug>`, `/ko/races`, `/ko/zones`, `/ko/legacy`, `/ko/professions`, `/ko/pvp` 아래)만 열고 `/players/` 는 거부한다.
  - 요청 사이 2초 간격, 성공 24시간, 실패(HTTP 오류, 구조를 읽지 못함, 시간 초과, 연결 실패) 10분 디스크 캐시(`data/cache/wowf_io/`, 커밋 안 함), 4.5초 시간 제한을 둔다. User-Agent 에는 프로젝트 이름만 넣는다.
  - 응답은 본문 앞부분의 짧은 사실 줄(최대 3,000바이트)과 출처 URL, 조회 시각이다. 답에는 수치와 이름 같은 사실만 쓰고 출처를 밝힌다. 문장과 구성은 복제하지 않는다.
  - 사이트를 훑거나 로컬 DB 에 적재하지 않는다. 저장소에는 데이터 사본이 없다.
  - 위키 `forever` 항목의 출처로 쓸 때는 URL 과 접근일을 적는다. 등급은 `community` 로 시작하고, 클라이언트 원문 기반 값(이름, 수치)이 로컬 DB·forever-db 와 일치할 때만 `verified` 로 올린다(`wiki/README.md`).
- 사이트 운영자가 삭제나 중단을 요청하면 따른다.

## 공급사 로고 (Claude·OpenAI·Gemini)

- 대시보드의 연결 경로 행과 게임 안 애드온의 사용량 줄·모델 선택 팝업은 Claude, OpenAI, Gemini 의 로고를 경로가 어느 공급사 것인지 알려 주는 표시로만 쓴다. 각 로고는 해당 공급사(Anthropic, OpenAI, Google)의 상표이고 와스크는 그 공급사와 제휴하지 않았다.
- 출처: lobe-icons 의 정적 SVG(`@lobehub/icons-static-svg` 1.107.0, MIT, https://github.com/lobehub/lobe-icons). 파일은 `tools/wowf_ask/dashboard/logo-claude.svg`, `logo-openai.svg`, `logo-gemini.svg` 이고 크기 속성과 인라인 스타일만 정리했다(확인일 2026-12-08). 게임용은 이 SVG 의 첫 도형을 32x32 흰 실루엣 TGA(`dev/WowAsk/Media/wask-vendor-claude.tga`, `wask-vendor-openai.tga`, `wask-vendor-gemini.tga`)로 바꾼 것이고, 색은 게임에서 입힌다(`tools/brand/make_icons.py`).
- 로고 파일은 와스크 CSS 패키지(`css/`, MIT)에 넣지 않았다. CSS 만 따로 가져다 써도 공급사 로고는 따라가지 않는다. 상표 사용 조건은 각 공급사의 브랜드 지침을 따른다 `[미검증: 배포 전 각 지침 확인]`.
- 라이선스: 로고 그림 MIT, 상표는 각 공급사

## 실행 의존성

와스크는 아래 패키지를 동봉하지 않는다. `uv tool install` 이 PyPI 에서 각자 받아 설치 환경에 놓는다. 이름과 버전 하한은 `pyproject.toml`, 표를 정리한 곳은 `docs/36d-licenses-notices.md` 2절이다.

- **트레이 아이콘은 pystray(LGPL-3.0)를 씁니다.** 출처: https://github.com/moses-palmer/pystray , `pystray>=0.19.5`(Windows·macOS 조건. PyPI 의 `License: LGPLv3`, 0.19.5 로 시험, 확인일 2026-12-07). 와스크의 파일 안에 pystray 의 코드는 없고(불러 쓰는 코드는 `wask/tray.py` 한 곳), 사용자의 도구 환경에 따로 설치된 패키지를 실행할 때 불러 쓴다. 사용자는 그 환경에서 pystray 를 다른 버전으로 바꿀 수 있다(교체). 와스크는 pystray 를 고치지 않는다.
- 라이선스: pystray LGPL-3.0, 나머지는 MIT·BSD 계열. pystray 의 전문은 `LICENSE-LGPL-3.0`(저장소 루트, wheel 의 `.dist-info/licenses/`)이고 와스크 자체의 GPL-3.0 전문은 `LICENSE` 다. pystray 가 끌고 오는 Pillow(MIT-CMU `[미검증: HPND 계열과 같은지]`)와 six(MIT)의 조건은 각 패키지의 것을 따른다.
- 앱 창은 pywebview(`>=6.2.1`, BSD-3-Clause)를 쓴다. Windows 에서 pythonnet(MIT), clr-loader(MIT), cffi(MIT-0), pycparser(BSD-3-Clause), bottle(MIT), typing-extensions(PSF-2.0), proxy-tools(MIT)가 따라온다. macOS 에서는 pywebview 와 pystray 가 pyobjc-core 와 pyobjc-framework-Cocoa·Quartz·WebKit·Security·UniformTypeIdentifiers(MIT, PyPI 메타데이터 확인일 2026-12-08)를 끌고 온다. 모두 설치 때 받으며 와스크는 동봉하지 않는다.
- 이 패키지들이 없어도 질문과 답은 돈다: pystray 가 없으면 트레이 없이 창만 열고, pywebview 가 없으면 `msedge --app` 창이나 기본 브라우저로 간다(`docs/36c-packaging.md` 10절, 11절).

## 한계

- `wiki/guides/*.md`가 원문 문장을 옮기지 않았는지는 작성 규칙과 출처 표기로 관리하며, 원문 전체와의 자동 대조는 하지 않았다.
- 제3자 라이선스 해석은 법률 자문이 아니다. 권리자가 문제를 제기하면 해당 내용을 내리고 고친다(`SECURITY.md`의 비공개 신고 경로 또는 이슈).

## Wanted Sans (대시보드·인게임 글꼴)

- 출처: https://github.com/wanteddev/wanted-sans , npm 패키지 `wanted-sans` 1.0.3 (jsdelivr 미러에서 내려받음, 확인일 2026-12-03)
- 라이선스: SIL Open Font License 1.1, `Copyright 2024 The Wanted Sans Project Authors`. 전문은 `css/assets/fonts/OFL.txt`(와스크 CSS 패키지, 이 절의 마지막 항목)
- 저장소에 들어간 것: Regular, Bold, ExtraBold 세 웨이트를 한글 KS X 1001 2350자와 라틴, 기본 기호만 남긴 woff2 서브셋(`WantedSans-*.subset.woff2`, 각 약 195KB, 합계 약 590KB). 글꼴을 단독으로 팔지 않고 OFL 전문과 함께 둔다. 서브셋 생성은 `tools/brand/make_ui_fonts.py`(재현 가능, 원본 sha256 출력)
- 원본 sha256(otf): Regular `1944767d948318570793eda00986d463e07017d9dcc7cef3bd7e77fe032fd2fb`, Bold `bf29dc540812833b954ae2531a119256305849530d8e191def07f4a9cdeea5c7`, ExtraBold `9289a05774bca91bc11687b3a23c763404c712480a52897add693403ba73bea1`
- 서브셋 산출물 sha256: Regular `9782de702f6bb233c71e0bca9a7049b4fc2926852c943041b72b77f5ec680ef6`, Bold `b76b544afa3bcfa24923e799cc7c0e721aef65a2f89fa32d1f7832ba4d5d0db9`, ExtraBold `1906dbc30de8101f3b6c3903da006d73ce89607a0b532968963c6bab182abfb6`
- 인게임(애드온) 글꼴: `dev/WowAsk/Fonts/WantedSans-Regular.ttf` 한 개(약 2.2MB). WoW 클라이언트가 woff2 나 CFF 윤곽 otf 를 읽는지 확인하지 못해(갓존슨이 배포하는 글꼴은 모두 .ttf) Regular otf 를 서브셋하고 TrueType 윤곽으로 변환했다(힌팅과 GSUB/GPOS 제거, 한글 음절 11172자 전부, 라틴 확장·기호 포함 11926자). 원본 otf 는 저장소에 넣지 않고 위 sha256(Regular)으로만 확인한다. OFL 전문과 파생본 표시는 같은 폴더의 `OFL.txt`, `NOTICE.txt`. 생성은 `tools/gen_addon_fonts.py`(결과 sha256 은 `dev/WowAsk/Fonts/NOTICE.txt`).
- 인게임 표기: 설정 > 라이선스 탭에도 Wanted Sans 의 라이선스(SIL OFL 1.1)와 출처가 표기된다(`tools/addon_licenses.json` 의 `wanted-sans` 항목, 생성 파일 `dev/WowAsk/Core/LicenseData.lua`). 이 문서의 모든 항목이 같은 탭에 나온다.
- 와스크 CSS 패키지(`css/`, 대시보드·랜딩 공용): 이 글꼴 서브셋은 `css/assets/fonts/` 에 있고 OFL 그대로다. 패키지의 CSS와 `css/assets/*.svg` 는 저장소의 GPL-3.0 과 달리 MIT(`css/LICENSE`)라 CSS만 따로 가져다 써도 된다. 비공식·비영리 팬메이드이며 Blizzard Entertainment 와 제휴하지 않았고, World of Warcraft 와 관련 상표는 Blizzard Entertainment, Inc. 의 것이다(문구 전문은 한국어·영어로 `css/NOTICE.md`). 게임의 글꼴, 텍스처, 아이콘, 로고, 진영 문장은 넣지 않았다. SVG 는 직접 그린 도형이고 CSS 의 `url()` 은 이 SVG 와 Wanted Sans, 내장 SVG 만 가리킨다(`tools/test_css_package.py`, `docs/35-css-package.md`).
