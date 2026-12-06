# CurseForge 등록 문안 (영어)

CurseForge 의 제목·요약·설명은 영어로 쓴다. 이 파일이 원본이고 Aside 가 프로젝트 화면에 옮긴다([37-curseforge-release](37-curseforge-release.md) 6절). 워크플로는 파일만 올리고 이 문안을 바꾸지 않는다.

- 화면에 보이는 제품 이름은 브랜딩대로 "와스크"/"Wask" 이고, `WowAsk` 는 폴더·식별자·패키지 이름이다. 검색에 걸리도록 이름, 요약, 설명에 `WowAsk`, `Wask`, `Wow Ask`, `와스크` 를 모두 넣는다.
- 문장 끝의 `[확정 전]` 은 서비스 설치 가이드와 PyPI 게시가 끝난 뒤 갱신하는 문장이다. 옮길 때 표지는 지운다.

## 확정 값 (2026-12-06, Aside 가 프로젝트에 저장)

| 칸 | 값 |
|---|---|
| Game | World of Warcraft (WoW Forever, game version 1.60.1, id 17053) |
| Name | `WowAsk`(변경 완료) |
| Slug | `wowask`(변경 완료). 이전 슬러그 `wask-wow-ask` 는 새 주소로 넘겨준다 |
| 공개 주소 | `https://www.curseforge.com/wow/addons/wowask`. 모더레이션 승인 전이라 지금은 404 다 `[관찰 2026-12-06, Aside 보고]` |
| Project ID | `1855158`(바뀌지 않는다) |
| 주 분류 | Chat & Communication |
| 추가 분류 | Quests & Leveling, Tooltip, Miscellaneous. 이 분류가 실제 기능과 심사에 맞는지는 확인하지 않았다 `[미검증]` |
| 태그 | CurseForge 에 태그 칸이 없다. 아래 키워드를 설명 맨 아래 한 줄로 대신한다 |
| License | GNU General Public License v3.0 (GPL-3.0) |
| Logo | `docs/brand/wask-icon-512.png` (512x512) |

검색 키워드: AI assistant, ask, chat, quest guide, tooltip, Korean, koKR, WoW Forever, Classic, GodJohnson.

## Summary (256자 이하)

WowAsk (Wask, 와스크): in-game AI chat for the WoW Forever Korean client. Ask about your current character and get checked answers with clickable links. Needs the free local Wask service.

## Description

WowAsk (Wask, 와스크) is an in-game chat window for players of the WoW Forever Korean client (koKR). It reads your class, level, location and active quests, and answers questions such as "what should I do next?" or "where is this NPC?" for your character as it is right now.

**Important: this addon needs the Wask local service.** The addon only provides the chat window. Answers come from a small service that runs on your own PC. Without the service the addon cannot answer. Install guide: https://github.com/whyjp/wow-ask [확정 전: 설치 가이드·PyPI 게시 뒤 갱신]

**Features**
- Answers that know your character: class, level, location, active quests and talent points.
- Only what was checked: confidence and sources are shown under each answer, and it says so when something could not be confirmed.
- Clickable quest, NPC, item, spell and place names with tooltips.
- Conversation threads and suggested-question buttons.
- Korean and English interface. The language follows your client locale and can be changed with `/wask lang auto|ko|en`.
- Works well together with the GodJohnson addon suite, Questie and Leatrix Maps (all optional).

**Requirements**
- WoW Forever (Interface 16001). The Korean client (koKR) is the main target: answers are written in Korean.
- Windows PC.
- The Wask local service on your PC and an AI subscription login [확정 전: 설치 가이드·PyPI 게시 뒤 갱신]. The service talks to the addon only through files on your PC and serves its dashboard on localhost. There is no developer server.

**Status:** public beta (alpha builds). Expect rough edges.

**Source and support:** https://github.com/whyjp/wow-ask (GPL-3.0). Bug reports are welcome in GitHub Issues.

The bundled font is Wanted Sans (SIL Open Font License 1.1, see `Fonts/OFL.txt`). WowAsk is a fan-made, non-commercial project and is not affiliated with or endorsed by Blizzard Entertainment.

Also known as: WowAsk, Wask, Wow Ask, 와스크. Keywords: AI assistant, ask, chat, quest guide, tooltip, Korean, koKR, WoW Forever, Classic, GodJohnson.
