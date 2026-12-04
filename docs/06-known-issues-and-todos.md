# 06. 알려진 이슈 · 모순 · TODO

## 확인된 이슈
1. **Blizzard 특성 UI format 오류** `[관찰]` `Errors\` 3건 (2026-11-19 02:03~02:04), 모두 `Blizzard_SharedTalentUI/Blizzard_SharedTalentUtil.lua:699: invalid option in 'format'`. 인자 문자열이 koKR 현지화 `"%20 특성에 %1활성화되어 있는 포인트 더 사용"`(포맷 지시자 `%20 `, `%1활` 이 잘못됨). **번역 문자열 포맷 문제로 보이며, 덤프에 `GodJohnson` 문자열은 0건**. 현재로선 애드온 원인 아님(Blizzard 코드/로케일). 단 갓존슨 `TooltipTranslation438.lua` 등 번역 계열이 간접 영향 주는지는 미검증.
2. **버전 불일치** `[관찰]` `01` 표 참고(70938/70959/71037). 애드온 호환성 플래그 `isCompatibleWithClient: False`(CurseForge)와의 관계 미확인.
3. **TOC 콘솔 깨짐** — PowerShell/cp949 에서 한글이 mojibake. 파일 자체는 정상 UTF-8 (스캔으로 확인). 항상 `python -X utf8` / `utf-8-sig`.
4. 갓존슨 본체 OptionalDeps(`Prat-3.0`, `Questie`, `Leatrix_Maps`, `GodJohnsonFont`)는 미설치이며 정상(선택)이다.

5. 기반 데이터(QuestieDB 기본)와 포에버가 다르거나 목표문과 데이터가 어긋난 퀘스트·NPC 는 위키 `forever` 블록으로 적는다(`wiki/README.md` 포에버 차이 항목 작성법, `docs/14` 35절). 첫 항목 국왕 알현 396: 목표문은 국왕 바리안 린, 완료 NPC 데이터는 1749 여군주 카트라나 프레스톨 `[관찰]`.

## 의문/모순
- AddOns.txt 명시 vs SV 존재 불일치 → `04` 해석 참고.
- `Interface: 16001,120105` 의 두 번째 값 의미.
- CurseForge 설치 파일 280MB vs 디스크 485MB (zip 압축 + `Media/Maps/MapSources4120.zip` 등 동봉 압축본 포함, 추정 `[미검증]`).

## 다음 조사 TODO (우선순위순)
1. 웹 조사: WoW Forever(`wowf`, 1.60.1)의 정체·API 차이·애드온 정책, Interface 번호 규칙.
2. CurseForge 프로젝트 1707376 / 의존 1696795 확인, 업데이트 알림 방식(자동 업데이트 꺼짐).
3. 갓존슨 본체 아키텍처 정독: `CompanionCore.lua`, `MainShell5010.lua`, `FeatureDirectory500.lua`, `SafeData.lua`; 기능별 소스 지식 페이지 (`docs/features/*.md`).
4. SavedVariables 스키마 추출기(값 제외).
5. 개발 애드온 첫 번째 대상 선정 및 `dev/` 스캐폴딩 (`05`).
6. Forever 클라이언트에서 Lua API 차이 실측(io/os 제거, SavedVariables 기록 시점, LoggingChat/print 로그, C_ChatInfo)을 하는 점검용 dev 애드온.
7. 위키 확장: 직업/던전/퀘스트 데이터 모듈(`*Data*.lua`, `*-sources.txt`)의 출처·갱신 방식 문서화. "CurseForge 및 애드온 관련 질의" 용도다.
