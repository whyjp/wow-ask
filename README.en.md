[한국어](README.md) | **English**

> **Language notice**: The addon and the service do not support English yet (English client, English UI, English answers are in preparation).  
> This English document is an overview only.

<p align="center"><img src="docs/brand/wask-logo.svg" alt="Wask" width="320"></p>

# Wask (Wow Ask) · 와스크

**Ask an AI that knows your character, right inside WoW Forever, and get checked answers as clickable links.**

`License GPL-3.0` · `Status experimental (v0.0.1)` · `Platform Windows` · `Client WoW Forever, Korean (koKR)`

Wask (Wow Ask) is an in-game AI chat for players of the WoW Forever Korean client.  
It reads your class, level, location and active quests, and answers questions such as "what should I do next?" or "where is this NPC?" for your character as it is right now.  
It is a personal local app that runs on your PC.  
It opens no server to the outside and needs no API key, only a Claude subscription login.

When you ask how to reach a quest objective, quest and place names come back as links.  
A line under the bubble shows confidence, sources, elapsed time and the query ID.

## Features at a glance

| Feature | Details |
|---|---|
| Answers that know your character | Answers use your class, level, location, active quests and talent points.<br>Location and state information is sent with every question. |
| Only what was checked | It writes only what it confirmed from data, and says so when it could not confirm something.<br>Confidence and sources appear under each answer. |
| Links you can use | Quest, NPC, item, spell and place names are links.<br>Hover for a tooltip, click to mark the map or start navigation. |
| A local service on your PC | The service runs on your PC, and character state and memory are stored only on your PC.<br>There is no developer server. |

![An answer with quest progress states and links](docs/img/answer-quests.png)

*The answer to the "quests to do here" button.  
It puts the state first: `[진행 중, 가까운 곳]` (in progress, nearby), `[지금 받을 수 있음]` (available now), `[지금은 보류]` (on hold for now).  
Quests are yellow links, and the NPCs who give them are orange links.*

**Quick links**: [Install](#install) · [Usage](#usage) · [Limits and what is in preparation](#limits-and-what-is-in-preparation) · [Docs](#docs) · [Landing page](https://whyjp.github.io/wow-ask/)

## How it works

![Wask architecture: the in-game addon writes a question to the client log with C_Log, the local service on your PC reads it, builds the answer with claude -p and tools (local DB, wiki, your state, game API), and returns it through slot files. External traffic: Anthropic for each question; azeroth.wiki, wowf.io and the web when needed; GitHub and wago.tools at install time and for dashboard icons.](docs/img/architecture.en.png)

[SVG source](docs/img/architecture.en.svg)

1. The addon writes the question and character state to the client log (`Logs\General.log`) with `C_Log`.
2. The local service on the same PC reads the log and runs an isolated `claude -p`.
3. The agent uses the local DB (`wowlocal`), the LLM wiki (`wowwiki`), your character state (`wowfstate`), game API lookups (`wowgame`) and web search tools.
4. The service checks the references in the answer, turns them into links and writes them to `Data.lua` of 256 pre-made slot addons.
5. The addon reads it with `LoadAddOn` and shows it as a bubble with links.
6. Long summaries, evidence, history and statistics are in the local dashboard. Its address is printed when the service starts (the `대시보드: http://127.0.0.1:<port>/` line) and shown by `wask doctor`; the port is the first free one from 18000, so it changes between runs by design.

The basis and measurements of the channel are in [`docs/08`](docs/08-beyond-wow-ai-architecture.md) and [`docs/html/wow-ipc-research.html`](docs/html/wow-ipc-research.html) (Korean).

## Features

- **Four suggested-question buttons and free input.** Input is limited to 200 characters.
- **Conversation threads.** Split conversations by topic.  
  Follow-up questions send the previous 4 turns of the same thread.  
  The 15 most recently used threads are kept.
- **Progress display.** While you wait, steps such as question analysis and local DB lookup are shown, and you can cancel.
- **Confidence and sources.** Each answer carries confidence (high, medium, low), evidence sources and elapsed time.  
  An answer that no tool confirmed cannot be `high`.
- **Links.** Quests are yellow, NPCs orange, spells light blue, items in quality colors, and map points teal.
- **Quest tooltip.**  
  Hover over a link to a quest in progress to see its level, an in-progress mark, and progress for each objective.  
  A completed 1/1 is green, and a remaining 0/1 is white.  
  The blue text at the bottom says that clicking opens the quest view (opens the log and tracks it).
- **Navigation.** Clicking an NPC or map-point link places the default game waypoint.  
  If GodJohnson is loaded, its navigation starts too, with no extra setup.
- **What you can ask about.** Quest progress and quest chains, NPC locations (including paths of wandering NPCs), travel routes and distances, item and gear suggestions, class growth and spells, dungeon entrances, professions (crafting), reputation rewards.
- **Window.** Resize, ghost (transparent) mode, race color themes, and a form of address and tone (persona) setting.
- **It remembers your character's state.**  
  It remembers your character's current state and its previous state.  
  It collects 22 items such as active and completed quests, known abilities and equipment, and compares them with a time stamp on each item.  
  The memory is stored only on your PC, and you choose which items to remember in Settings > Memory tab.
- **Local dashboard.** Final summaries, question history and pipeline, statistics, console and memory view.  
  It opens on `127.0.0.1` only.

## Install

The release install is a single PyPI package, `wow-ask` (code, addon and data in one package).  
The development method that runs from a repository clone is [below](#development-install-from-a-repository-clone).  
The same guide and the uninstall steps are on the [landing page](https://whyjp.github.io/wow-ask/).  
In the game, the `설치 방법` (install guide) button on the Settings > `기본` (Basic) tab shows this address.

**Requirements**

- Windows and the WoW Forever client.  
  The default path is `C:\World of Warcraft\_forever_`.  
  If yours differs, pass it with `--game-root`.
- [uv](https://docs.astral.sh/uv/getting-started/installation/).  
  Install it in PowerShell with `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`.  
  Python 3.10 or later is required (checked with 3.13).
- Claude Code (`claude`) installed and logged in with a subscription.  
  Install it in PowerShell with `irm https://claude.ai/install.ps1 | iex`, then run `claude` in a new PowerShell and log in.

**1. Install (game closed)**

```
uv tool install wow-ask
wask install
```

- `uv tool install wow-ask` downloads the package from PyPI and creates the `wask` command.  
  If `wask` is not found, run `uv tool update-shell` and open a new PowerShell.
- `wask install` first checks that `Wow.exe` is not running and finds the AddOns folder (in this order: `--game-root`, the value confirmed by an earlier install, the environment variable `WOWF_GAME_ROOT`, the default path).  
  It shows what it will create and asks `[y/N]`.  
  It unpacks the data into `%LOCALAPPDATA%\wask` and creates 256 slots, then creates 257 links (Windows junctions) in the AddOns folder: `WowAsk` and the slots `WowAskSlot001` to `256`.  
  It copies no files, and if a different folder or link already exists, it stops without overwriting.  
  `--dry-run` writes nothing and only shows what it would do, and `--yes` answers the question with yes.
- If a `WowAsk` folder that is not a link (installed from CurseForge) exists, it is left as it is and only the slot links are created.
- The links it creates are recorded in `%LOCALAPPDATA%\wask\addon-links.json`, and `wask uninstall` removes only the links in this record.
- Check the state with `wask doctor` (read-only).

**2. Run the service**

```
wask serve
```

It starts the service (`WowAskService`). If the game folder is not at the default path, add `--game-root "<path>"`.  
See the options with `wask serve --help`.  
The service must be running while you play.  
If it is off, questions get no answer.

**3. Start the game**

Launch the game from Battle.net and check that Wask is enabled in the addon list.  
Type `/wask` in the world or click the speech-bubble W icon to open the window.  
After the addon is newly linked or a TOC file changes, fully restart the client.  
`/reload` is not enough.

**Uninstall**

```
wask uninstall
uv tool uninstall wow-ask
```

With the game closed, `wask uninstall` removes only the links in AddOns that `wask install` created.  
Links with the same name that point elsewhere and real folders are left alone, and the data and slots (`%LOCALAPPDATA%\wask`) are not deleted.  
`--dry-run` only shows what it would do.  
Then `uv tool uninstall wow-ask` removes the program (if you do not remove the links first, broken links stay in AddOns).

### Development install from a repository clone

This runs from a repository clone. The service `WowAskService-dev` and the addon `WowAsk-dev` are a pair, and they can sit next to the release install.  
You do not need this section if you use only the release install.

**Development requirements**

- Windows and the WoW Forever client.  
  The default path is `C:\World of Warcraft\_forever_`.  
  If yours differs, pass it with `-GameRoot`.
- Python 3.10 or later (checked with 3.13), from [python.org/downloads](https://www.python.org/downloads/).  
  It currently runs without external packages, and libraries needed for a feature are added as required ([`docs/33`](docs/33-distribution-and-fe-shell.md)).
- Claude Code (`claude`) installed and logged in with a subscription.  
  Install it in PowerShell with `irm https://claude.ai/install.ps1 | iex`, then run `claude` in a new PowerShell and log in.
- GitHub CLI (`gh`) installed and logged in.  
  It is used only to build the local DB and the game API list (`api_catalog.py`).  
  Run `winget install --id GitHub.cli --source winget`, then `gh auth login`.
- git, or the ZIP download from the GitHub repository page.
- Optional: `Pillow` (speeds up dashboard icon conversion). `python -m pip install Pillow`

**Development 1. Get the repository**

```
git clone https://github.com/whyjp/wow-ask.git
cd wow-ask
```

**Development 2. Prepare (game closed, PowerShell in the repository folder)**

```
pushd tools\wowf_ask; python -X utf8 -m wask.slots init --variant dev; popd
python -X utf8 tools\wowf_db\build.py build
python -X utf8 tools\wowf_db\build.py build --wago
powershell -ExecutionPolicy Bypass -File tools\wowf_ask\install.ps1
```

- `wask.slots init --variant dev` creates the 256 slots used to deliver answers (`dev/WowAskDevSlots`; it moves into `tools\wowf_ask`, runs, and comes back).
- `build.py build` builds the local DB (about 85MB).  
  It needs a `gh` login.  
  Downloading a prebuilt data pack is in preparation.
- `build.py build --wago` adds the wago.tools DB2 tables (spells, talents, achievements and so on).  
  See [`docs/14`](docs/14-local-db.md) section 11.
- `install.ps1` creates 257 entries in the AddOns folder: the development addon folder `WowAsk-dev` (it writes the TOC and a marker file `.wowask-deploy.json` and links the subfolders) and 256 slot links (the pair of the service `WowAskService-dev`).  
  If AddOns holds release-name links made by this repository (`WowAsk`, `WowAskSlot*`), run `uninstall.ps1` first. `install.ps1` notes it when `WowAsk` or `WowAskSlot001` is present (the release and dev addons load together; if it is the release addon installed from CurseForge, just confirm it is intended).  
  It copies no files and does not overwrite an existing folder.  
  If the game folder is not at the default path, add `-GameRoot <path>` at the end.

**Development 3. Run the service**

```
pushd tools\wowf_ask; python -X utf8 -m wask serve --game-root "C:\World of Warcraft\_forever_"
```

It moves into `tools\wowf_ask` and starts the service (`wask serve`). See the options with `python -X utf8 -m wask serve --help`.  
After stopping the service, return to the repository folder with `popd`. Relative paths given to `--repo`, `--data-dir`, `--resource-dir` or `--game-root` resolve from `tools\wowf_ask`, so use absolute paths.  
The service must be running while you play.  
If it is off, questions get no answer.  
Add `--no-claude --fake-delay 3` to check the connection with fake answers and without `claude`.

**Development 4. Start the game**

Launch the game from Battle.net, then type `/wask` in the world or click the speech-bubble W icon to open the window.  
After an update that adds a new TOC file, fully restart the client.  
`/reload` is not enough.

**Development uninstall**

```
powershell -ExecutionPolicy Bypass -File tools\wowf_ask\uninstall.ps1
```

With the game closed, this removes the 257 addon entries in AddOns (the `WowAsk-dev` folder and 256 slot links).  
It does not delete the repository itself.  
Then stop the service and delete the repository folder and the DB file (`data/db/local.sqlite`).

## Usage

1. Start with the suggested-question buttons under the window (`추천 사냥터`, `다음 레벨 성장`, `지금 위치에서 할 퀘스트`, `이 직업의 다음 목표`).  
   They are in Korean for now.
2. To ask your own question, type up to 200 characters and press send.
3. While waiting, the current step is shown.  
   Press cancel if you do not want to wait.  
   Answers usually take around 20 seconds, and sometimes more than 40.
4. Check the `confidence · sources · elapsed time` line under the answer.  
   If confidence is low or you see "근거가 약합니다" (weak evidence), verify in the game.
5. Hover over or click a link to open a tooltip, the quest log or the map.
6. If slots run low, recover them with the `리로드로 슬롯 복구` (reload to recover slots) button that appears in the window, or with `/reload`.

| Command | What it does |
|---|---|
| `/wask` | Open or close the window (aliases `/wowfask`, `/wfa`, `/와스크`) |
| `/wask hunt`, `/wask growth` | Send the suggested hunting-spot or next-level-growth question directly |
| `/wask new` | Start a new chat |
| `/wask 투명` | Toggle ghost mode (`on`, `off`, opacity 0.2 to 0.8) |
| `/wask clearall` | Delete all conversations (settings are kept) |
| `/wask cancel` | Cancel the question in progress |
| `/wask status` | Show connection status and remaining slots |
| `/wask gj (on\|off)` | Show or toggle the GodJohnson navigation integration |

## Memory structure

Wask's memory is verbatim-first and split per conversation (thread).  
Research finds that at small scale, verbatim text is more accurate than summaries or extraction [12][13].  
So recent turns are kept verbatim as the primary source, and summaries and entity lists serve only as guides.  
All recording is done by the service with rules and adds no model call.  
No paper is implemented as published.  
The papers were used as design references, and their ideas were applied in reduced form.

| Component | Contents | Status |
|---|---|---|
| Thread memory | Per conversation: the last 4 turns verbatim (question 200 characters, answer 400), a one-line gist of turns pushed out (up to 10 lines), a list of service-verified entities (up to 24), and unanswered questions (up to 5).<br>Other conversations are never mixed in.<br>Files are in `data/ask/threads/` and are deleted after 30 days of disuse [4][8][12][13] | Implemented |
| Reference resolution | For follow-ups such as "there" or "that quest", it finds candidate entities from the earlier conversation | Implemented |
| Player state and notes | 22 state items sent by the game, and notes the agent leaves with `remember` and reads with the `player_notes` tool (up to 50, 200 characters each).<br>The pattern of a small resident block plus tool lookup on demand was used as a reference [4] | Implemented |
| Memory types | A framework that separates the prompt for this question, conversation history, user notes, game state and knowledge (wiki, DB) [1][2][3] | Design basis |
| Validity intervals for long-term notes | Notes carry `valid_from` and `valid_to`, and when game state disagrees they are closed as invalid and the record is kept [7][11] | Designed, not yet implemented |
| Note selection and lifetime | Notes for the prompt are chosen by recency, importance and relevance, and a note's lifetime is extended each time it is used [5][6] | Designed, not yet implemented |
| Write checks for memory | A `remember` call made in a run that read the web is quarantined, and instruction-like sentences are dropped [14] | Designed, not yet implemented |
| Evaluation plan | Evaluation categories covering follow-ups, thread isolation, stale facts and injection tests [9][10][11] | Designed, not yet implemented |

Details of the design and its basis are in [`docs/19-memory.md`](docs/19-memory.md), sources and reliability grades in [`docs/results/memory/sources.md`](docs/results/memory/sources.md), and per-candidate comparison and benchmark figures in [`docs/results/memory/comparison.md`](docs/results/memory/comparison.md) (all Korean).  
The references are collected [below](#references).

## Limits and what is in preparation

**Limits**

- This is an experimental project.  
  Answers can be wrong, and the confidence label and evidence check do not guarantee correctness.
- Only checked on Windows and the WoW Forever Korean client (build 1.60.1.x).  
  A client update can change log buffering or slot loading and break communication.
- A slot can be used once per UI session, so heavy use needs `/reload`.  
  Adding slot folders requires a client restart.
- Each query writes about 55KB to the client log.
- Generating answers uses your Claude subscription usage.  
  Set a daily cap with `--daily-usd`.
- The local DB is Era baseline data, so new Forever content can be missing.  
  Wiki pages fill some of the gaps.
- It cannot answer prices or auction house values.  
  It does not assert community conventions such as party recruiting rules.
- NPCs and objects without a Korean name may appear with an English name.
- Questie tracking has not been confirmed in the game with Questie enabled.  
  Leatrix Maps has no navigation call to use, so it has no effect.
- An addon that works with an external program can be a gray area under the terms of service ([`docs/07`](docs/07-lua-external-ipc-research.md) section 0).  
  Use is at your own responsibility.

**In preparation**

- **English support.**  
  English client, English UI, English answers.  
  For now only the Korean client is supported.
- **Desktop shortcut** creation (planned for `wask install`).
- **Native window and tray.** A pywebview window and tray icon (decided, not implemented).
- **Other agents.** Codex, Cursor, Grok ([`docs/21`](docs/21-providers.md)).
- **Long-term memory notes.** The "Designed" items in [Memory structure](#memory-structure) above.
- **Action history (time-ordered event log).**  
  In preparation.  
  For now it keeps the current and previous values of the 22 state items, each with a time stamp.
- **CurseForge release.** Not available yet.
- **macOS.** Later.

## Privacy and security

**Summary.**  
Wask runs no developer server and sends no data to a developer server.  
There is no telemetry, analytics or account.  
While processing a question, Claude on your PC (subscription login) sends the question and the material it needs to Anthropic.  
When the model searches the web, the search terms leave your PC.  
Character state and memory are stored only on your PC.

**What leaves your PC.**  
These are the external connections confirmed in the code.  
The [diagram](#how-it-works) groups them by time into three (per question, when needed, install and dashboard).

| When | Where | What is sent |
|---|---|---|
| Every question | Anthropic (`claude -p` on your PC, subscription login) | The question, material needed for the answer (part of the character state: race, faction, class, level, location and coordinates, active quests, equipped item IDs), results the agent looked up with tools (including stored state such as bags, money, currencies and reputation), and for a follow-up the previous 4 turns (truncated original text) |
| Every question | Web search and page reads (when the model decides it needs them) | Search terms the model wrote and addresses of pages to read |
| Only when needed | `azeroth.wiki` (wowdb lookups), `wowf.io` (small per-question lookups) | The service looks up entity names that are not in the local DB.<br>When the model looks something up with a tool, the arguments the model chose are sent as they are.<br>`wowf.io` lookups are not made in quick answers or local-first mode |
| When you view the dashboard | `wago.tools`, `azeroth.wiki` | Icon path (file ID) requests.<br>Downloaded images are cached on your PC |
| At install time | GitHub (`gh`), `wago.tools` | Downloading public data to build the local DB and the game API list. None of your information is sent |

**What is never read or sent.**  
Character name, server name, guild name, party member names, friends list, chat, mail, auction house, account information.  
Game API lookups also filter out these identity-related calls with a deny list.  
Because it is a list, a newly discovered identity API could get through `[unverified]`.  
However, bags (item IDs and counts), money and currencies (amounts) are among the 22 stored state items and are on by default.  
You can turn them off in Settings > Memory tab, and while they are on, the agent may read them when needed and they may be passed to Anthropic.  
Characters are told apart only by a meaningless number (a hash), not by name.  
The question information the game sends to the service is shown in the send preview in the window.  
Stored state that the agent reads when it needs it (bags, money, currencies, reputation and so on; it can be turned off in Settings > Memory) is not shown in the preview.

**What is stored only on your PC.**  
Character state, conversation threads, memory (notes), question records and cost records are stored under `data/ask/`.  
None of it is uploaded to the repository or to the developer.  
The parts needed to build an answer (the previous 4 turns of a follow-up, state and notes the agent looked up) can still be passed to Claude as in the table above.  
Retention is 30 days for conversation threads (from last use) and 180 days for player profiles.  
The question record (`data/ask/queries.jsonl`) keeps the question text (up to 200 characters) for the latest 200 queries.

**How to delete.**  
Delete conversations with the `모든 대화 삭제` (delete all conversations) button at the bottom of the conversation list, or with `/wask clearall`.  
Stop the service, then delete service-side stored information with `wask serve --forget <character number|all>` (it is refused while the service runs).  
To delete the question record, stop the service and delete `data/ask/queries.jsonl`.

**Other security.**  
The dashboard is a mostly read-only page that opens on `127.0.0.1` only.  
The game folder is read-only, and the only writes the code makes there are the links that `wask install` creates in AddOns when you run it yourself (`WowAsk` and the slots `WowAskSlot*`), the `WowAsk-dev` folder that the development `install.ps1` creates (`WowAsk-dev.toc`, `.wowask-deploy.json`, subfolder links) and its slot links.  
It does not read memory, synthesize input or inject code, and uses only documented addon APIs.  
Report vulnerabilities or personal-data exposure through the path in [`SECURITY.md`](SECURITY.md), not in a public issue.

## Docs

Most documents are in Korean.

| Document | Contents |
|---|---|
| [`docs/index.md`](docs/index.md) | Table of contents |
| [`docs/privacy.md`](docs/privacy.md) | Privacy and external-traffic data flow |
| [`docs/11-mvp-contract.md`](docs/11-mvp-contract.md) | Addon and backend contract, feature history |
| [`docs/12-dashboard-contract.md`](docs/12-dashboard-contract.md) | Local dashboard contract |
| [`docs/14-local-db.md`](docs/14-local-db.md) | Local DB sources, schema, how to build |
| [`docs/16-grounding.md`](docs/16-grounding.md) | Sentence-level evidence check of answers |
| [`docs/19-memory.md`](docs/19-memory.md) | Memory design and its basis |
| [`docs/30-data-sources-and-update-guide.md`](docs/30-data-sources-and-update-guide.md) | Data sources and update procedure |
| [`docs/31-godjohnson-integration.md`](docs/31-godjohnson-integration.md) | GodJohnson navigation integration |
| [`docs/33-distribution-and-fe-shell.md`](docs/33-distribution-and-fe-shell.md) | Distribution direction (uv) and window form |
| [`docs/07`](docs/07-lua-external-ipc-research.md), [`docs/08`](docs/08-beyond-wow-ai-architecture.md) | Research on addon-to-external-program channels, comparison with wow-ai |
| [`docs/brand.md`](docs/brand.md) | Name usage, logo, colors |
| [`docs/html/project-overview.html`](docs/html/project-overview.html) | Overview of structure, features and cases (download the repository and open it in a browser) |
| [`tools/wowf_ask/README.md`](tools/wowf_ask/README.md), [`dev/WowAsk/README.md`](dev/WowAsk/README.md) | Service options, addon behavior |
| [`wiki/README.md`](wiki/README.md) | LLM wiki rules |

## Contributing, license and notices

**Contributing and contact.**  
The developer is GitHub `whyjp`.  
Send bugs and suggestions to the repository [Issues](https://github.com/whyjp/wow-ask/issues).  
The development environment, repository layout, tests and rules are in [`CONTRIBUTING.md`](CONTRIBUTING.md).  
There is no CurseForge page yet.

**License.**  
The code is under the [GNU General Public License v3.0](LICENSE).  
As an exception, Wask CSS ([`css/`](css/README.md)), the stylesheet shared by the dashboard and the landing page, is under the MIT License ([`css/LICENSE`](css/LICENSE)), and the Wanted Sans fonts inside it stay under the SIL OFL 1.1.  
Wask CSS is an unofficial, non-commercial fan-made stylesheet, not affiliated with Blizzard Entertainment, and it contains no Blizzard assets ([`css/NOTICE.md`](css/NOTICE.md)).  
Copyright (C) 2026 whyjp.  
This program is free software, and you may redistribute or modify it under the terms of GPL-3.0.  
There is no warranty of any kind.

**Third-party notices.**  
Third-party data and reference projects (QuestieDB, wago.tools DB2, Blizzard UI documentation and others) are listed in [`NOTICE.md`](NOTICE.md).  
The original local DB (`local.sqlite`) and the builder output (`data/`) are not committed. Only the compressed data pack (`datapack/local.sqlite.xz`) is.  
The license caveat for QuestieDB data and the Blizzard game data notice are in [`docs/14-local-db.md`](docs/14-local-db.md) and [`licenses/`](licenses/).  
The LLM wiki (`wiki/`) summarizes only the facts of guide articles in its own words and lists sources on every page ([`wiki/README.md`](wiki/README.md)).

**wow-ai.**  
[wow-ai](https://github.com/chelinho139/wow-ai) (by chelinho139, MIT) is a project that talks to a local coding agent inside WoW Forever.  
Wask read that design and took the load-on-demand slot approach for returning answers as a reference.  
No code was copied.  
For sending questions out, Wask reads the client log.  
The detailed reading and a comparison table are in [`docs/07`](docs/07-lua-external-ipc-research.md) (Korean).

**Disclaimer.**  
This project is unofficial, not affiliated with or endorsed by Blizzard Entertainment.  
World of Warcraft and related names are trademarks of Blizzard Entertainment, Inc.

## References

These are the works used as design references for the memory structure.  
"Used for" is where this project uses the idea, and whether it is implemented follows the [Memory structure](#memory-structure) table above.  
Benchmark figures are not quoted because they are self-reported and disputed.

1. Sumers, Yao, Narasimhan, Griffiths. *Cognitive Architectures for Language Agents (CoALA).* 2023. TMLR 2024. [arXiv:2309.02427](https://arxiv.org/abs/2309.02427)  
   Used for: the conceptual framework separating working, episodic and semantic memory; the basis for Wask's memory layers.
2. Zhang et al. *A Survey on the Memory Mechanism of Large Language Model based Agents.* 2024. [arXiv:2404.13501](https://arxiv.org/abs/2404.13501)  
   Used for: a framework of write, manage and read operations to check the design.
3. Hu et al. *Memory in the Age of AI Agents.* 2025. [arXiv:2512.13564](https://arxiv.org/abs/2512.13564)  
   Used for: scoping to token-level memory placed in the prompt, since an API model is used.
4. Packer et al. *MemGPT: Towards LLMs as Operating Systems.* 2023. [arXiv:2310.08560](https://arxiv.org/abs/2310.08560)  
   Used for: the pattern of a small resident block plus tool lookup on demand (notes via `player_notes`).
5. Park, O'Brien, Cai, Morris, Liang, Bernstein. *Generative Agents: Interactive Simulacra of Human Behavior.* 2023. [arXiv:2304.03442](https://arxiv.org/abs/2304.03442)  
   Used for: the note selection score (recency, importance, relevance).  
   Importance uses fixed values per note kind (designed).
6. Zhong et al. *MemoryBank: Enhancing Large Language Models with Long-Term Memory.* 2023. [arXiv:2305.10250](https://arxiv.org/abs/2305.10250)  
   Used for: the rule that a note's lifetime is extended each time it is used (designed).
7. Rasmussen, Paliychuk, Beauvais, Ryan, Chalef. *Zep: A Temporal Knowledge Graph Architecture for Agent Memory.* 2025. [arXiv:2501.13956](https://arxiv.org/abs/2501.13956)  
   Used for: four time fields (fact time `valid_from`, `valid_to`; record time `t`, `closed_t`) and the principle of closing a note as invalid and keeping the record (designed).
8. Lee, Chen, Furuta, Canny, Fischer. *A Human-Inspired Reading Agent with Gist Memory of Very Long Contexts (ReadAgent).* ICML 2024. [arXiv:2402.09727](https://arxiv.org/abs/2402.09727)  
   Used for: keeping a gist alongside the original text.  
   Turns pushed out of the window leave a one-line gist.  
   Facts are checked against the original.
9. Maharana et al. *Evaluating Very Long-Term Conversational Memory of LLM Agents (LoCoMo).* ACL 2024. [arXiv:2402.17753](https://arxiv.org/abs/2402.17753)  
   Used for: the classification of evaluation question types (designed).
10. Wu et al. *LongMemEval: Benchmarking Chat Assistants on Long-Term Interactive Memory.* ICLR 2025. [arXiv:2410.10813](https://arxiv.org/abs/2410.10813)  
    Used for: evaluation categories and metrics (information extraction, multi-session reasoning, temporal reasoning, knowledge update, abstention), adapted to Wask's situation (designed).
11. Hu, Wang, McAuley. *Evaluating Memory in LLM Agents via Incremental Multi-Turn Interactions (MemoryAgentBench).* ICLR 2026. [arXiv:2507.05257](https://arxiv.org/abs/2507.05257)  
    Used for: the finding that discarding stale facts (selective forgetting) is a weak point, so invalidation is handled by comparison with game state (designed).
12. Pakhomov, Nijkamp, Xiong. *Convomem Benchmark: Why Your First 150 Conversations Don't Need RAG.* 2025. [arXiv:2511.10523](https://arxiv.org/abs/2511.10523)  
    Used for: the finding that putting the whole original text in is better when conversations are few; the decision that thread memory inserts recent turns verbatim.
13. An. *Fidelity Before Structure: Verbatim Chunks Beat Lossy Artifact Extraction in Long-Conversation LLM Memory.* 2025. [arXiv:2601.00821](https://arxiv.org/abs/2601.00821)  
    Used for: the principle of verbatim first, with summaries and extraction as support.
14. Dong et al. *Memory Injection Attacks on LLM Agents via Query-Only Interaction (MINJA).* 2025. [arXiv:2503.03704](https://arxiv.org/abs/2503.03704)  
    Used for: the threat model that memory can be poisoned through queries alone; checks and quarantine before writing memory (designed).
