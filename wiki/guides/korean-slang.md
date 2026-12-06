---
title: 한국 유저 은어 사전 개요
slug: korean-slang
kind: glossary
factions: [Alliance, Horde]
tags: [은어, 속어, 줄임말, 별칭, 용어, 은어 사전, 확고, 천골마, 딜야드, 주특입, 나락, 강물터, 뜻, 무슨 말]
sources:
  - {"url": "local:third-party-public-guide-d", "title": "제3자 공개 질문 글 1편(식별 정보 생략)", "accessed": "2026-12-03"}
  - {"url": "https://www.gamemeca.com/view.php?gid=35821", "title": "흑마법사의 꿈 에픽 공포마를 타보자", "date": "2005-04-22", "accessed": "2026-12-03"}
  - {"url": "https://www.gamemeca.com/view.php?gid=36965", "title": "최고의 야드가 되기 위한 지름길! 탱&딜 야드 세부 공략!", "date": "2010-03-04", "accessed": "2026-12-03"}
  - {"url": "local:third-party-public-guide-f", "title": "제3자 공개 질문 글 1편(식별 정보 생략)", "accessed": "2026-12-03"}
  - {"url": "local:third-party-public-guide-e", "title": "제3자 공개 용어 모음 글 1편(작성자가 생성형 AI 목록이며 미검증이라고 밝힘, 식별 정보 생략)", "accessed": "2026-12-03"}
  - {"url": "https://gall.dcinside.com/", "title": "디시인사이드 포에버 마이너 갤러리 (2026-12-03 조사, 개별 글 번호는 적지 않음)", "accessed": "2026-12-03"}
status: unverified
updated: 2026-12-03
game_build: 1.60.1.71139
---

# 한국 유저 은어 사전 개요

## 요약

한국 와우 포에버 유저가 질문에 쓰는 은어, 줄임말, 표기 변형을 정식 이름과 로컬 DB 개체로 풀어 둔 사전이다. 분류별 페이지:

- [직업과 전문화](korean-slang-specs.md): 딜야드, 전탱, 방전, 복술, 악흑, 보기, 징기, 주특, 주특입
- [던전과 지역](korean-slang-places.md): 나락, 강물터, 그송, 혈장, 스칼, 솔름, 화심, 검둥, 구체자 정원
- [시스템과 장비](korean-slang-systems.md): 확고, 천골마, 0.5티어, 침낭퀘, 이중특성, 유산
- [파티, 분배, 커뮤니티](korean-slang-party.md): 주특입, 선입, 차비, 선입차비, 풀퀘팟, 귀족, 도핑, 와린이, 와포

에이전트 규칙: 은어 항목의 등급을 그대로 밝힌다. unverified 항목은 뜻을 단정하지 않고 "확인되지 않음"과 후보를 함께 말한다. 은어 그대로 `local_search`를 부르면 부분 일치로 엉뚱한 항목이 걸린다(나락 → 나락시스, 확고 → 확고한 결심의 건틀릿). 정식 이름이나 ID로 바꾼 뒤 조회한다.

## 자주 묻는 은어 여섯 개

### 확고
평판 최고 단계 확고한 동맹(Exalted)의 줄임. "알터랙 확고"는 스톰파이크 경비대(730)나 서리늑대 부족(729) 확고한 동맹. community. 단계 이름은 DB 업적 377로 확인. 출처 [0].

### 천골마
충돌(conflict). A: 2005년 기사[1]는 흑마법사 공포마를 '천골 에픽마'로 썼다. B: 포에버 갤러리[5]에서는 1000골드짜리 고정 비용 탈것을 사는 일로 쓰인다(추정 등급). 특정 아이템으로 단정하지 않는다.

### 딜야드
딜 역할 야성 드루이드(드루이드 야성, 탭 281). community. 출처 [2].

### 주특입
주특성 아이템만 입찰하는 파티 분배 규칙(community, 포에버 갤러리[5]). 탱커, 힐러가 딜러 아이템에 입찰할 수 있는지는 파티마다 해석이 갈린다. 질문 글[3]도 뜻을 물었다.

### 나락
던전 줄임말. 검은바위 나락(29)과 검은심연 나락(9) 둘 다 이렇게 부른다(conflict). 문맥으로 고르고, 없으면 둘 다 보여 준다. 포에버 고유어가 아니다. 포에버 갤러리 용례는 대부분 검은바위 나락이다.

### 강물터
포에버 신규 지역(Riverglades, AreaTable 16591, 35~45)이고 던전이 아니다(verified). 그 안의 던전은 크롤도크 보루(3275, 40~47)다.

## 충돌과 미확인 목록

| 은어 | 상태 | 남은 일 |
|---|---|---|
| 나락 | conflict | 검은바위 나락과 검은심연 나락 중 문맥 판정 |
| 천골마 | conflict | 흑마법사 공포마(2005) 대 1000골드 고정 비용 탈것(포에버 갤러리 추정). 게임 안 용례 확인 |
| 퀘스트핀, 확고팟, 업글퀘, 안티온, 방전, 야딜, 검심, 검나, 검상, 검하, 상층, 하층, 4대인던, 몰이, 골팟, 방숙, 파템, 앵벌 | unverified | 생성형 AI 목록 [4]이나 단일 용례뿐. 실제 게시글 용례 확인 |

검증 과정과 DB 조회 결과는 저장소의 `docs/results/eval/slang-verification.md`에 있다.

## 별칭표 사용 방법

기계 판독 별칭표는 `wiki/aliases/slang_aliases.json`이다. 항목마다 `alias`(변형 표기 목록), `canonical`(정식 한국어 이름), `kind`(dungeon, zone, spec, item, npc, chain, faction, system, concept 등), `ref`(`{"type": "dungeon", "id": 29}` 같은 DB 참조, 없으면 null), `candidates`(후보가 여럿일 때), `status`, `edition`, `wiki`(설명 페이지), `note`가 있다. `concept`와 `system`은 DB 개체가 없는 말이라 조회 대신 `wiki` 페이지로 연결한다. 후속 통합 지점: `local_mcp.py`의 `local_search`, `local_dungeon`, `local_place`가 이름 조회 전에 이 표에서 alias를 정확히 일치(공백 제거 후)로 찾아 `ref`가 있으면 그 ID로 조회하고, `candidates`면 후보를 모두 돌려주며, 결과에 `alias_of`와 `status`를 붙인다. unverified 항목은 후보로만 쓰고 단정하지 않는다. 이 통합 코드는 아직 없다.

## 출처

- [0] 제3자 공개 질문 글 1편(식별 정보 생략). local:third-party-public-guide-d (접근 2026-12-03)
- [1] 게임메카 흑마법사 공포마 기사, 2005-04-22
- [2] 게임메카 야드 공략, 2010-03-04
- [3] 제3자 공개 질문 글 1편(식별 정보 생략). local:third-party-public-guide-f (접근 2026-12-03)
- [4] 제3자 공개 용어 모음 글 1편(식별 정보 생략). local:third-party-public-guide-e (접근 2026-12-03). 생성형 AI 목록(작성자 밝힘)
- [5] 디시인사이드 포에버 마이너 갤러리 조사 노트(2026-12-03). 등급은 커뮤니티 글 기준이고 글 번호와 본문은 옮기지 않았다
- 나머지 근거는 분류별 페이지의 출처와 로컬 DB, 설치 애드온 `[관찰]` 기록을 본다
- 이 정리 문장은 이 저장소의 것이다. 게임 이름과 데이터의 권리는 Blizzard Entertainment에 있고, 원 글의 권리는 각 작성자에게 있다. 개인 사용 목적
