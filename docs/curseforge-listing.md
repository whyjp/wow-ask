# CurseForge 등록 문안 (영어)

CurseForge 의 제목·요약·설명은 영어로 쓴다. 이 파일이 원본이고 Aside 가 프로젝트 화면에 옮긴다([37-curseforge-release](37-curseforge-release.md) 6절). 문장 끝의 `[미검증]` 은 P3b(서비스 패키지) 병합 전이라 확정되지 않은 사실이다. 옮길 때 표지는 지우고, 확정되지 않은 문장은 확정된 뒤에 넣는다.

| 칸 | 값 |
|---|---|
| Game | World of Warcraft (WoW Forever, game version 1.60.1) |
| Class | Addons |
| Main category / extra | Chat & Communication / Quests & Leveling |
| Name | WowAsk |
| License | GNU General Public License v3.0 (GPL-3.0) |
| Logo | `docs/brand/wask-icon-512.png` (512x512) |

## Summary

In-game AI chat for WoW Forever. Ask about your current character and get checked answers with clickable links. Needs the free WowAsk local service on your PC.

## Description

**WowAsk** is an in-game chat window for WoW Forever. It reads your class, level, location and active quests, and answers questions such as "what should I do next?" or "where is this NPC?" for your character as it is right now.

**Important: this addon needs the WowAsk local service.** The addon only provides the chat window. Answers come from a small service that runs on your own PC (the Python package `wow-ask`, installed with `uv tool install wow-ask`) [미검증]. Without the service the addon cannot answer. Install guide: https://github.com/whyjp/wow-ask

**Features**
- Answers that know your character: class, level, location, active quests and talent points.
- Only what was checked: confidence and sources are shown under each answer, and it says so when something could not be confirmed.
- Clickable quest, NPC, item, spell and place names with tooltips.
- Conversation threads and suggested-question buttons.
- Korean and English interface. The language follows your client locale and can be changed in the settings (`/wask lang auto|ko|en`).
- Works well together with the GodJohnson addon suite, Questie and Leatrix Maps (all optional).

**Requirements**
- WoW Forever (Interface 16001). The Korean client (koKR) is the main target: answers are written in Korean, and English answers are not confirmed yet [미검증].
- Windows PC.
- The WowAsk local service and an AI subscription login on your PC (Claude; other providers are planned) [미검증]. The service talks to the addon only through files on your PC and serves its dashboard on localhost. There is no developer server.

**Status:** public beta (alpha builds). Expect rough edges.

**Source and support:** https://github.com/whyjp/wow-ask (GPL-3.0). Bug reports are welcome in GitHub Issues.

The bundled font is Wanted Sans (SIL Open Font License 1.1, see `Fonts/OFL.txt`). WowAsk is a fan-made, non-commercial project and is not affiliated with or endorsed by Blizzard Entertainment.
