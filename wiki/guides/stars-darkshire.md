---
title: 별 관측 연퀘 (다크샤이어 빅토리, 얼라이언스, 퀘스트 체인)
slug: stars-darkshire
kind: guide
factions: [Alliance]
tags: [별 관측, 별관측, Look To The Stars, 빅토리 프리즘안트라스, 청동관, 눈 먼 매리, 광기어린 구울, 짜르크불, 오우거의 외눈안경, 별자리 장갑, 별빛 허리띠, 다크샤이어, 그늘숲, 퀘스트 체인, 연퀘]
sources:
  - {"url": "local:data/db/local.sqlite", "title": "로컬 DB(QuestieDB 포에버 레이어 e185058): 퀘스트 174, 175, 177, 181, NPC 276, 300, 302, 511, 아이템 4371, 1946, 1968, 7106, 7107", "accessed": "2026-12-04"}
  - {"url": "https://www.wowhead.com/forever/quest=174", "title": "Look to the Stars - Quest - WoW Forever (Wowhead 포에버 174, 181)", "accessed": "2026-12-04"}
  - {"url": "https://wowforever.wclbox.com/en/renwu/181", "title": "WCLBox WoW Forever Database 퀘스트 174, 177, 181", "accessed": "2026-12-04"}
  - {"url": "https://forevercampfire.com/quest/175-look-to-the-stars", "title": "Look To The Stars: WoW Forever Quest Guide (ForeverCampfire)", "accessed": "2026-12-04"}
  - {"url": "https://games.gg/world-of-warcraft/guides/wow-forever-duskwood-guide/", "title": "WoW Forever Duskwood Guide (games.gg)", "accessed": "2026-12-04"}
  - {"url": "https://warcraft.wiki.gg/wiki/Look_To_The_Stars", "title": "Look To The Stars - Warcraft Wiki (대격변 이후 3단계 개편판)", "accessed": "2026-12-04"}
  - {"url": "https://wow.inven.co.kr/dataninfo2/chainquest/detail.php?page=popup&code=266831", "title": "[22] 별 관측 - 퀘스트 정보 - 와우 인벤 (3단계 개편판)", "accessed": "2026-12-04"}
status: verified
updated: 2026-12-04
game_build: 1.60.1.71139
chain: stars-darkshire
---

# 별 관측(Look To The Stars) 연퀘 (다크샤이어 빅토리, 얼라이언스, 퀘스트 체인)

## 요약

- 그늘숲 다크샤이어 언덕 위의 빅토리 프리즘안트라스(NPC 276, 79.8, 48.0)가 별을 보는 장치를 만들 재료를 모아 오라고 시키는 4단계 얼라이언스 연퀘이다. 모두 이름이 `별 관측`이다.
- 로컬 DB(QuestieDB 포에버 레이어)와 포에버 퀘스트 DB 세 곳(Wowhead 포에버, WCLBox, ForeverCampfire)이 같은 4단계(174 → 175 → 177 → 181)를 보여 준다. WCLBox는 174, 177, 181 페이지마다 포에버가 클래식과 같다고 적는다. games.gg 포에버 그늘숲 글은 원래 퀘스트가 모두 남는다고만 적는다.
- 다른 표기: `별관측`, look to the stars.
- 확인한 범위에서 포에버 전용 숨은 단계, 다른 시작점, 진영 분기, 후속 퀘스트는 찾지 못했다(아래 미확인 목록 참고). 침낭 연퀘처럼 신규 확장이라는 사용자 관찰은 이 조사로 뒷받침되지 않았다.
- 보상: 마지막 단계에서 별자리 장갑(7106) 또는 별빛 허리띠(7107) 중 하나. 연퀘 경험치 합계는 6,950(WCLBox 기준).

## 진행 순서 표

| 순서 | 퀘스트 | ID | 지역 | 좌표 | 등급 |
|---|---|---|---|---|---|
| 1 | 별 관측 | 174 | 그늘숲 | 79.8, 48 | verified |
| 2 | 별 관측 | 175 | 그늘숲 | 82, 59.1 | verified |
| 3 | 별 관측 | 177 | 그늘숲 | 79.8, 48 | verified |
| 4 | 별 관측 | 181 | 그늘숲 | 36.8, 83.9 | verified |

## 단계별 상세

네 단계가 이름이 같아 퀘스트 로그에서는 ID가 아니라 목표 문구로 구분한다. 좌표는 지역 지도의 x, y 백분율이다.

### 1. 별 관측 (174, 레벨 25, 시작 가능 20)

- 시작과 완료: 빅토리 프리즘안트라스(79.8, 48.0)
- 할 일: 청동관(아이템 4371) 1개를 가져온다. 기술자가 만들거나 상인에게서 살 수 있다(WCLBox 기준 상인 위즐 브라스볼츠, 몬스터 드롭).
- 보상: 경험치 2,000, 스톰윈드 평판 100(WCLBox, Wowhead 포에버 기준)
- 획득 방법(로컬 DB 사실): 청동관은 귀속이 없어 경매장 거래 후보다(귀속 유형 기준, 실제 등록 가능 여부는 미확인). 시세는 로컬 DB에 없고 게임 내 경매장에서 확인한다. 기계공학으로 만들 수 있다(청동 주괴 2, 약한 융해촉진제 1). 105와 155는 숙련도 색 구간 경계값이고 배우는 데 필요한 숙련도가 아니다. 상점 판매 NPC 기록이 24곳(forever-db, 진영 구분 없음), 드롭 기록은 forever-db 기준 24곳(NPC 22, 오브젝트 2)이며 가장 높은 기록은 부품 상자의 약 31%다.
- 참고: 연퀘 시작이 기술자 제작품이라 청동관이 없으면 건너뛰라는 포에버 글이 있다(games.gg).

### 2. 별 관측 (175, 레벨 25)

- 시작: 빅토리. 완료: 눈 먼 매리(NPC 302, 82.0, 59.1)
- 할 일: 매리를 찾아 반사면으로 쓸 물건을 빌려 달라고 설득한다.
- 선행: 174. 경험치는 합계에서 거꾸로 센 1,000이지만 직접 확인하지 못했다.
- 참고: 로컬 DB의 선행 단계 필드로 175는 174 완료 뒤에만 열린다.

### 3. 별 관측 (177, 레벨 25)

- 시작: 눈 먼 매리. 완료: 빅토리(79.8, 48.0)
- 할 일: 광기어린 구울(NPC 511, 약 80.9, 72.0)에게서 매리의 거울(아이템 1946)을 얻어 빅토리에게 가져간다.
- 보상: 경험치 1,500, 스톰윈드 평판 75(WCLBox 기준)

### 4. 별 관측 (181, 레벨 30)

- 시작과 완료: 빅토리(79.8, 48.0)
- 할 일: 그늘숲 남쪽 오우거 언덕의 짜르크불(NPC 300, 36.8, 83.9 부근 등 3곳 소환 지점)을 처치하고 오우거의 외눈안경(아이템 1968)을 가져온다.
- 보상: 별자리 장갑(7106) 또는 별빛 허리띠(7107) 중 택일, 경험치 2,450, 스톰윈드 평판 100(WCLBox 기준)
- 참고: 짜르크불은 레벨 33이라 단독으로는 31레벨 전후에 조심해서 당기라는 글이 있다(games.gg).

## 주의사항과 분기

- 얼라이언스 전용이다(빅토리는 얼라이언스 우호 NPC). 호드 캐릭터용 별도 연퀘는 찾지 못했다.
- 이 연퀘는 클래식 4단계 그대로이고, 대격변 이후 개편판(3단계, 레벨 10-30 표기)은 포에버 데이터에 없다. 인벤 DB의 `별 관측`(레벨 22, 광기어린 구울, 오우거의 외눈안경)과 Warcraft Wiki의 퀘스트 ID 26683은 이 개편판 이야기다.

## 자주 묻는 질문

### 별 관측 다음 퀘스트가 있나요?
확인된 후속은 없다. 로컬 DB에서 181의 다음 퀘스트가 비어 있고, Wowhead 포에버도 4단계 중 마지막이라 한다. 게임에서 181을 마친 뒤 빅토리에게 새 퀘스트가 보이면 퀘스트 이름과 ID를 알려 달라.

### 청동관이 없으면요?
기술자가 만들거나 상인에게서 산다. 귀속이 없어 경매장 거래 후보로 볼 수 있지만(실제 등록 가능 여부는 미확인) 시세는 로컬 DB에 없으니 게임 내 경매장에서 확인한다. 1단계를 받지 않으면 연퀘가 시작되지 않는다.

## 충돌과 미확인 목록

| 항목 | 값 A | 값 B | 상태 |
|---|---|---|---|
| 연퀘 단계 수 | 4단계 174, 175, 177, 181 (로컬 DB, Wowhead 포에버, WCLBox, ForeverCampfire) | 3단계 (인벤 DB, Warcraft Wiki, 대격변 개편판) | 포에버는 A로 확인(verified) |
| 포에버 숨은 단계, 후속, 다른 시작점 | 찾지 못함 | 사용자 관찰 있음 | unverified, 게임 확인 필요 |
| 175 경험치 | 1,000 (합계 6,950에서 역산) | 직접 표시 없음 | unverified |
| 검색 요약 속 `181 시작이 데드윈드 고개` | 검색 결과 요약 한 줄 | 같은 요약의 다른 곳과 DB는 다크샤이어 | 원문 열람 불가(403), 채택 안 함 |

## 출처

- [0] 로컬 DB(QuestieDB 포에버 레이어와 한국어 이름). 접근 2026-12-04
- [1] Wowhead 포에버 퀘스트 174, 181. 접근 2026-12-04(성공). 175와 NPC 276 페이지는 내용 없음
- [2] WCLBox 퀘스트 174, 177, 181. 접근 2026-12-04(성공)
- [3] ForeverCampfire 175. 접근 2026-12-04(성공)
- [4] games.gg 그늘숲 가이드. 접근 2026-12-04(성공)
- [5] Warcraft Wiki Look To The Stars. 접근 2026-12-04(성공, 개편판)
- [6] 와우 인벤 DB 체인 266831. 접근 2026-12-04(성공, 개편판)
- 접근 실패: Icy Veins DB, metaforge(403), forever.warcraftdb(스크립트 렌더링으로 내용 없음), Warcraft Wiki NPC 페이지(퀘스트 ID 없음)

```chain
{
 "chain": "stars-darkshire",
 "name_ko": "별 관측",
 "name_en": "Look To The Stars",
 "faction": "Alliance",
 "summary": "그늘숲 다크샤이어 빅토리 프리즘안트라스의 4단계 얼라이언스 연퀘. 청동관, 눈 먼 매리의 거울, 짜르크불의 외눈안경을 모아 별자리 장갑 또는 별빛 허리띠를 받는다. 포에버에서 클래식과 같다고 확인된 4단계만 있고 신규 확장은 찾지 못했다.",
 "steps": [
  {
   "ordinal": 1,
   "segment": "common",
   "quest_id": 174,
   "name_ko": "별 관측",
   "name_en": "Look To The Stars",
   "giver": {
    "kind": "npc",
    "id": 276,
    "name": "빅토리 프리즘안트라스 (다크샤이어, 79.8, 48.0)"
   },
   "location": {
    "zone": "그늘숲",
    "map_id": 1431,
    "x": 79.8,
    "y": 48.0
   },
   "objective": "청동관(아이템 4371) 1개를 빅토리에게 가져다 준다.",
   "requires": "레벨 20 이상(퀘스트 레벨 25)",
   "rewards": "경험치 2,000, 스톰윈드 평판 100(WCLBox 기준)",
   "notes": "ID와 이름은 로컬 DB로 확인. 이 단계만 시작 NPC와 완료 NPC가 같다. 청동관 획득 방법(로컬 DB, local_item acquire): 귀속 없음이라 경매장 거래 후보(미확인, 시세는 DB에 없어 게임 내 확인), 기계공학 제작(청동 주괴 2, 약한 융해촉진제 1, 숙련도 색 구간 105~155는 습득 요구치가 아님), 상점 판매 NPC 기록 24곳, 드롭 기록 24곳(forever-db, NPC 22·오브젝트 2, 최고 약 31% 부품 상자).",
   "status": "verified",
   "source_idx": 0
  },
  {
   "ordinal": 2,
   "segment": "common",
   "quest_id": 175,
   "name_ko": "별 관측",
   "name_en": "Look To The Stars",
   "giver": {
    "kind": "npc",
    "id": 276,
    "name": "빅토리 프리즘안트라스 (다크샤이어, 79.8, 48.0)"
   },
   "location": {
    "zone": "그늘숲",
    "map_id": 1431,
    "x": 82.0,
    "y": 59.1
   },
   "objective": "눈 먼 매리를 찾아 반사면으로 쓸 물건을 빌려 달라고 설득한다.",
   "requires": "174 완료",
   "rewards": "경험치(WCLBox 합계에서 역산하면 1,000이나 미확인)",
   "notes": "완료 NPC 302 눈 먼 매리(로컬 DB 소환 지점 81.99, 59.09).",
   "status": "verified",
   "source_idx": 0
  },
  {
   "ordinal": 3,
   "segment": "common",
   "quest_id": 177,
   "name_ko": "별 관측",
   "name_en": "Look To The Stars",
   "giver": {
    "kind": "npc",
    "id": 302,
    "name": "눈 먼 매리 (그늘숲, 82.0, 59.1)"
   },
   "location": {
    "zone": "그늘숲",
    "map_id": 1431,
    "x": 79.8,
    "y": 48.0
   },
   "objective": "광기어린 구울(약 80.9, 72.0)에게서 매리의 거울(아이템 1946)을 얻어 빅토리에게 가져간다.",
   "requires": "175 완료",
   "rewards": "경험치 1,500, 스톰윈드 평판 75(WCLBox 기준)",
   "notes": "완료는 빅토리(79.8, 48.0). 구울 위치는 로컬 DB(NPC 511) 소환 지점.",
   "status": "verified",
   "source_idx": 0
  },
  {
   "ordinal": 4,
   "segment": "common",
   "quest_id": 181,
   "name_ko": "별 관측",
   "name_en": "Look To The Stars",
   "giver": {
    "kind": "npc",
    "id": 276,
    "name": "빅토리 프리즘안트라스 (다크샤이어, 79.8, 48.0)"
   },
   "location": {
    "zone": "그늘숲",
    "map_id": 1431,
    "x": 36.8,
    "y": 83.9
   },
   "objective": "그늘숲 남쪽 오우거 언덕의 짜르크불을 찾아 오우거의 외눈안경(아이템 1968)을 얻어 빅토리에게 가져간다.",
   "requires": "177 완료(퀘스트 레벨 30)",
   "rewards": "별자리 장갑(7106) 또는 별빛 허리띠(7107) 택일, 경험치 2,450, 스톰윈드 평판 100(WCLBox 기준)",
   "notes": "목표 지점은 짜르크불 소환 지점(로컬 DB NPC 300 세 곳 중 하나, 36.8, 83.9). 완료는 빅토리(79.8, 48.0). 다음 퀘스트는 확인되지 않음(로컬 DB, Wowhead 포에버).",
   "status": "verified",
   "source_idx": 0
  }
 ]
}
```
