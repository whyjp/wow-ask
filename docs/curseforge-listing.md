# CurseForge 등록 문안 (영어)

CurseForge 의 제목·요약·설명은 영어로 쓴다. 이 파일이 원본이고 Aside 가 프로젝트 화면에 옮긴다([37-curseforge-release](37-curseforge-release.md) 6절). 워크플로는 파일만 올리고 이 문안을 바꾸지 않는다.

- 화면에 보이는 제품 이름은 브랜딩대로 "와스크"/"Wask" 이고, `WowAsk` 는 폴더·식별자·패키지 이름이다. 검색에 걸리도록 이름, 요약, 설명에 `WowAsk`, `Wask`, `Wow Ask`, `와스크` 를 모두 넣는다.
- 설명의 설치 문장은 README와 랜딩의 4단계(준비물, 애드온, 서비스, 실행과 로그인)와 제거 한 줄의 요지다. `wask install`과 `wask uninstall`이 들어 있는 `wow-ask` 버전이 PyPI에 게시된 뒤에 화면에 옮긴다.
- 화면에 옮기는 문안은 아래 "Description" 절 전체(영어)다. Summary 는 요약 칸에, 갤러리는 "갤러리 순서와 캡션(영어)" 절을 따른다.

## 확정 값 (2026-12-06, Aside 가 프로젝트에 저장)

| 칸 | 값 |
|---|---|
| Game | World of Warcraft (WoW Forever, game version 1.60.1, id 17053) |
| Name | `WowAsk`(변경 완료) |
| Slug | `wowask`(변경 완료). 이전 슬러그 `wask-wow-ask` 는 새 주소로 넘겨준다 |
| 공개 주소 | `https://www.curseforge.com/wow/addons/wowask`. 모더레이션 승인됨. 설치 안내(README, 랜딩, 문제 해결)의 링크는 이 주소 하나다(원천 `tools/site/install_steps.json` 의 addon 단계 `link`, 시험이 같은 값인지 본다) |
| Project ID | `1855158`(바뀌지 않는다) |
| 주 분류 | Chat & Communication |
| 추가 분류 | Quests & Leveling, Tooltip, Miscellaneous. 이 분류가 실제 기능과 심사에 맞는지는 확인하지 않았다 `[미검증]` |
| 태그 | CurseForge 에 태그 칸이 없다. 아래 키워드를 설명 맨 아래 한 줄로 대신한다 |
| License | GNU General Public License v3.0 (GPL-3.0) |
| Logo | `docs/brand/wask-icon-512.png` (512x512) |

검색 키워드: AI assistant, ask, chat, quest guide, tooltip, Korean, koKR, WoW Forever, Classic, GodJohnson, Claude, Codex, OpenAI, Gemini, Antigravity.

## Summary (256자 이하)

WowAsk (Wask, 와스크): in-game AI chat for the WoW Forever Korean client. Log in to Claude, OpenAI Codex or Gemini Antigravity in your browser, then ask about your current character and get checked answers with links. Needs the free local Wask service.

## Description

WowAsk (Wask, 와스크) is an in-game chat window for players of the WoW Forever Korean client (koKR). It reads your class, level, location and active quests, and answers questions such as "what should I do next?" or "where is this NPC?" for your character as it is right now.

**Log in with the AI subscription you already have.** Choose Claude, OpenAI Codex (ChatGPT subscription) or Gemini Antigravity (Google account) on the model screen of the Wask app and log in with your browser. No API key and no terminal window. There is also an experimental ChatGPT login route that needs no command-line tool: the Wask service talks to OpenAI directly and keeps the token it receives on your PC, encrypted with Windows DPAPI. Your question and its context go to the company of the route you pick (Anthropic, OpenAI or Google), one route at a time.

**Important: this addon needs the Wask local service.** The addon only provides the chat window. Answers come from a small service that runs on your own PC, and without it the addon cannot answer. Setup takes four steps:
1. Have Windows, the WoW Forever client, [uv](https://docs.astral.sh/uv/getting-started/installation/) and one AI subscription (Claude, ChatGPT (Codex) or Google (Antigravity)). The app guides you through the login in step 4.
2. Install this addon.
3. With the game closed, run `uv tool install wow-ask`, then `wask install` (answer `y` to its questions; it creates links in your AddOns folder and a desktop icon, then starts the service once).
4. Run the Wask (와스크) icon on your desktop. The dashboard opens: on its Model selection screen pick a route and log in with your browser, then type `/wask` in the game. If you pick Codex or Antigravity, install its CLI (`codex`, `agy`) first; the screen shows how. The experimental ChatGPT login needs no CLI. Run the icon again after you restart your PC.

To remove it, with the game closed, stop the service with Exit in the tray menu (if there is no tray icon, run the Wask icon first, then Exit). Then run `wask uninstall` and `uv tool uninstall wow-ask`, and remove this addon here.

Full guide: https://whyjp.github.io/wow-ask/ (source and details: https://github.com/whyjp/wow-ask).

**Features**
- Choose your AI: Claude, OpenAI Codex or Gemini Antigravity, with a browser login (plus an experimental ChatGPT login route without a CLI). If Claude Code is not on your PC, the app can download the official one after you agree.
- Pick a subscription right in the chat window: click the name in the usage line under the input box to choose among your connected subscriptions. See the usage in percent and its reset time, with a notice when you reach a limit. The choice applies from your next question.
- Never miss an answer: while the main window is closed, a finished answer shows in a small popup (resizable, scalable and transparent), with a completion sound and an unread +n badge on the launcher icon. Turn them on or off in Settings > Alerts.
- Answers that know your character: class, level, location, active quests and talent points.
- Only what was checked: confidence and sources are shown under each answer, and it says so when something could not be confirmed.
- Clickable quest, NPC, item, spell and place names with tooltips.
- Conversation threads and suggested-question buttons.
- Addon screens in Korean and English. The language follows your client locale and can be changed with `/wask lang auto|ko|en`. Answers and the dashboard are in Korean.
- Works well together with the GodJohnson addon suite, Questie and Leatrix Maps (all optional).

**Requirements**
- WoW Forever (Interface 16001). The Korean client (koKR) is the main target: answers are written in Korean.
- Windows PC.
- One AI subscription: Claude, ChatGPT (Codex) or Google (Antigravity). Codex and Antigravity also need their command-line tools (`codex`, `agy`) installed on your PC; the experimental ChatGPT login needs none.
- The Wask local service on your PC (PyPI package `wow-ask`, installed with uv). The service talks to the addon only through files on your PC and serves its dashboard on localhost. There is no developer server.

**Status:** public beta. Expect rough edges.

**Source and support:** https://github.com/whyjp/wow-ask (GPL-3.0). Bug reports are welcome in GitHub Issues.

The bundled font is Wanted Sans (SIL Open Font License 1.1, see `Fonts/OFL.txt`). WowAsk is a fan-made, non-commercial project and is not affiliated with or endorsed by Blizzard Entertainment.

Also known as: WowAsk, Wask, Wow Ask, 와스크. Keywords: AI assistant, ask, chat, quest guide, tooltip, Korean, koKR, WoW Forever, Classic, GodJohnson, Claude, Codex, OpenAI, Gemini, Antigravity.

## 갤러리 순서와 캡션 (영어)

설명 칸이 아니라 프로젝트의 이미지 갤러리에 올린다. 순서는 위에서 아래이고 첫 장이 대표 이미지다. 올릴 때는 아래 "파일" 칸의 저장소 경로(`site/img/user/…`, `docs/img/…`)의 파일을 그대로 올린다(번호는 `D:/work-github/tmp/release004` 의 BRIEF 이미지 계획과 같다). 본문에는 모델 단계·추론 깊이를 나열하지 않는다. 3번 그림(선택 팝업)에 보이는 읽기 전용 단계 표는 그림 안의 '선택시 표현'이라 허용한다.

| 순서 | 파일(저장소 경로) | 상태 | 캡션 |
|---|---|---|---|
| 1 | `site/img/user/29-window-answer.png` | 있음 | An answer in the Wask chat window, with quest states and clickable links. |
| 2 | `docs/img/dash-providers.png` | 있음 | The model selection screen: choose Claude, OpenAI Codex or Gemini Antigravity, log in with your browser and see your subscription usage. |
| 3 | `site/img/user/27-model-select-popup.png` | 있음 | Click the usage line under the input box to switch between your connected subscriptions. |
| 4 | `site/img/user/28-answer-popup.png` | 있음 | With the main window closed, a finished answer appears in a small popup and the launcher icon shows an unread badge. |
