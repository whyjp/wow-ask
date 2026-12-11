-- WowAsk Locale/En_Panels: 영어 문구 표. 키 = 한국어 원문(소스의 A.L/A.N 인자와 글자 하나까지 같아야 한다), 값 = 영어. 자세한 규칙은 Core/Locale.lua.
local _, A = ...
local E = A.EN

-- UI/Threads.lua: 대화 목록, 삭제 확인
E["대화 목록 펼치기"] = "Expand chat list"
E["대화 목록 접기"] = "Collapse chat list"
E["대화 목록의 모든 대화만 삭제합니다.\n설정, 페르소나, 기억 탭의 정보는 그대로 둡니다."] = "Deletes only the chats in the chat list.\nSettings, Persona and Memory tab data are kept."
E["삭제할 대화가 없습니다"] = "No chats to delete"
E["모든 대화 삭제"] = "Delete all chats"
E["삭제"] = "Delete"
E["클릭: 열기 · 오른쪽 클릭 또는 더블클릭: 이름 바꾸기"] = "Click: open · Right-click or double-click: rename"
E["최근 사용 순 %d/%d · 휠"] = "Most recent first %d/%d · wheel"
E["최근 사용 순 %d/%d"] = "Most recent first %d/%d"
E["취소"] = "Cancel"
E["'%s' 대화를 삭제할까요?"] = "Delete the chat '%s'?"
E["이 대화를 삭제할까요?"] = "Delete this chat?"
E["삭제하면 되돌릴 수 없습니다."] = "This cannot be undone."
E["정말 지울까요? 대화 %d개를 모두 삭제합니다."] = "Are you sure? This deletes every chat (%d in total)."
E["설정, 페르소나, 기억 탭 정보는 그대로 둡니다."] = "Settings, Persona and Memory tab data are kept."
E["진행 중인 질문은 취소됩니다."] = "The question in progress will be canceled."
E["모두 삭제"] = "Delete all"
E["새 채팅입니다"] = "This is already a new chat"
E["대화 %d개를 삭제했습니다."] = "Chats deleted: %d."

-- UI/QuestPicker.lua: 퀘스트 버튼과 고르기 팝업
E["접힌 지역이 있습니다. 퀘스트 일지에서 펼치면 더 보입니다"] = "Some zones are collapsed. Expand them in the Quest Log to see more"
E["%s  (완료)"] = "%s  (complete)"
E["입력줄에 퀘스트 링크가 많아 더 넣지 못했습니다 (링크를 지우고 다시 넣으세요)"] = "Too many quest links in the input line (remove a link and try again)"
E["입력줄이 가득 차서 퀘스트 이름을 넣지 못했습니다 (최대 %d자)"] = "The input line is full, so the quest name was not added (max %d characters)"
E["휠로 넘기기"] = "Scroll with the wheel"
E["기타"] = "Other"
E["%s  · 현재 지역"] = "%s  · current zone"
E["퀘스트 일지를 읽을 수 없습니다"] = "Cannot read the Quest Log"
E["진행 중인 퀘스트가 없습니다"] = "No active quests"
E["진행 중 퀘스트 %d개"] = "Active quests: %d"
E["퀘스트"] = "Quest"
E["진행 중인 퀘스트 고르기"] = "Pick an active quest"
E["지역별로 묶인 퀘스트 중 하나를 고르면 입력줄 커서 위치에 퀘스트 링크가 들어갑니다. 백스페이스 한 번에 링크 전체가 지워집니다. 전송은 하지 않습니다."] = "Pick one of your quests, grouped by zone, to insert its quest link at the cursor in the input line. One Backspace removes the whole link. Nothing is sent."

-- UI/Memory.lua: 기억 탭 (보내는 정보 안내는 뜻 그대로)
E["선택한 정보만 이 PC의 백엔드에 저장되어 AI 답변에 쓰입니다.\n비행 경로는 비행 관리인에게 말을 걸면 갱신됩니다."] = "Only the selected data is stored by the service on this PC and used for AI answers.\nFlight paths update when you talk to a flight master."
E["지금 모두 보내기"] = "Send all now"
E["전투 중에는 보낼 수 없습니다"] = "Cannot send during combat"
E["기억 정보를 보내는 중입니다"] = "Sending Memory data"
E["대화 기억"] = "Chat memory"
E["대화 구분 전송"] = "Send chat ID"
E["켜면 같은 대화의 최근 4턴(질문은 앞 200자, 답은 앞 400자까지 자른 원문)과 더 앞선 턴의 요지(질문 앞 60자씩, 최대 10줄), 언급된 대상 목록, 답하지 못한 질문이 답변 생성을 위해 전송되고, 대화는 최근 사용한 %d개만 이 PC에 최대 30일 저장됩니다. 원격 저장소로 올리지 않습니다."] = "When on, the last 4 turns of the same chat (original text cut to the first 200 characters of each question and 400 of each answer), a digest of earlier turns (first 60 characters of each question, up to 10 lines), the list of mentioned targets and unanswered questions are sent to generate answers. Only the %d most recently used chats are stored on this PC, for up to 30 days. Nothing is uploaded to remote storage."
-- 기억 탭 카테고리 이름(State/State.lua 의 cat() 한국어 이름, UI/Memory.lua 가 L(c.ko) 로 그린다)은 Locale/En_Chat.lua 에 있다

-- UI/Persona.lua: 페르소나 탭 (사용자가 적는 호칭·말투 값은 번역하지 않는다)
E["줄바꿈은 쓸 수 없습니다. 한 줄로 적어 주세요."] = "Line breaks are not allowed. Please write it on one line."
E["글자 수 한도를 넘었습니다."] = "Character limit exceeded."
E["호칭이나 말투 중 하나는 적어 주세요."] = "Please fill in at least the name or the speech style."
E["지금은 보낼 수 없습니다. 게임 로그 기록이 켜져 있는지 확인해 주세요."] = "Cannot send right now. Please check that game logging is on."
E["저장된 값이 없습니다. 기본 어투(존댓말 합쇼체)로 답합니다."] = "Nothing saved. Answers use the default style (formal and polite)."
E["저장하지 못했습니다. %s"] = "Could not save. %s"
E["내용을 바꿔 다시 시도해 주세요."] = "Please change the text and try again."
E["전송함. 다음 질문의 답이 오면 서버에 저장됐는지 확인합니다."] = "Sent. Whether the server saved it is checked when the next answer arrives."
E["수정 중입니다. 저장하려면 저장 버튼을 누르세요."] = "Editing. Press the Save button to save."
E["서버에 저장됨. 다음 질문부터 적용됩니다."] = "Saved on the server. Applies from your next question."
E["글자 수 한도를 넘었습니다. 호칭 %d자, 말투 %d자까지입니다."] = "Character limit exceeded. Name up to %d characters, speech style up to %d."
E["와스크가 플레이어를 부를 이름과 답변 말투입니다. 지시가 아니라 취향이며, 대시보드와 같은 값을 씁니다."] = "The name Wask calls you and the style of its answers. These are preferences, not instructions, and use the same values as the dashboard."
E["호칭"] = "Name"
E["말투"] = "Speech style"
E["저장"] = "Save"
E["초기화"] = "Reset"
E["샘플"] = "Samples"

-- UI/InfoTab.lua: 정보 탭
E["준비 중"] = "Coming soon"
E["아직 없음"] = "Not yet"
E["이름"] = "Name"
E["버전"] = "Version"
E["개발자"] = "Developer"
E["%s · 빌드 %s"] = "%s · build %s"
E["와스크 정보"] = "About Wask"
E["이메일과 주소는 입력칸을 눌러 Ctrl+C 로 복사합니다. 게임 안에서는 링크를 열 수 없습니다."] = "Click a field and press Ctrl+C to copy the email or address. Links cannot be opened in the game."
-- Core/Info.lua 값(A.INFO.name, A.PRIVACY_NOTE: UI/InfoTab.lua 가 그릴 때 L() 로 바꾼다)은 Locale/En_Core.lua 에 있다

-- UI/License.lua: 라이선스 탭
E["전문 위치(AddOns 폴더 안): %s"] = "Full text (in the AddOns folder): %s"
E["전문 위치(저장소 경로, 게임 폴더에는 없음): %s"] = "Full text (repository path, not in the game folder): %s"
E["출처"] = "Source"
E["이전"] = "Prev"
E["다음"] = "Next"
-- Core/LicenseData.lua 값 (생성 파일은 한국어 그대로 두고, UI/License.lua 가 그릴 때 L() 로 바꾼다. 라이선스 이름·버전·주소는 원문 유지)
E["읽기 전용 목록입니다. 마우스 휠은 한 항목씩, 이전·다음 버튼은 한 쪽씩 넘깁니다. 출처 칸을 눌러 Ctrl+C 로 복사하세요."] = "Read-only list. The mouse wheel scrolls one entry at a time, the Prev and Next buttons one page. Click a Source field and press Ctrl+C to copy."
E["법률 자문이 아닙니다. 항목에 마우스를 올리면 전문 위치가 나옵니다."] = "Not legal advice. Hover over an entry to see where the full text is."
-- wask
E["와스크(Wow Ask) 자체"] = "Wask (Wow Ask) itself"
E["이 애드온과 백엔드 코드"] = "This addon and the backend code"
E["GPL-3.0 배포(LICENSE), 일부 원천은 아래 항목"] = "Distributed under GPL-3.0 (LICENSE); some sources: see entries below"
E["저장소 wow-ask 의 LICENSE 파일"] = "LICENSE file in the wow-ask repository"
E["와스크의 코드는 GPL-3.0으로 배포합니다. 병합 데이터(forever-db)가 GPL-3.0이라 와스크 배포도 GPL-3.0으로 엽니다(프로젝트 결정). Leatrix Maps 같은 일부 원천은 허락이나 조건이 다르니 아래 항목을 참고하세요."] = "Wask's code is distributed under GPL-3.0. Because the merged data (forever-db) is GPL-3.0, Wask is also released under GPL-3.0 (project decision). Some sources, such as Leatrix Maps, have different permissions or terms; see the entries below."
-- wanted-sans
E["대시보드 글꼴, 인게임 선택 글꼴"] = "Dashboard font, optional in-game font"
E["OFL 전문과 함께 두고 글꼴만 따로 팔지 않음"] = "Kept with the full OFL text; the font is not sold on its own"
E["Copyright 2024 The Wanted Sans Project Authors. 인게임은 Regular TTF 한 개(필요한 글자만 남긴 서브셋, TrueType 윤곽으로 변환, 파생본 표시는 Fonts 폴더의 NOTICE.txt), 대시보드는 Regular, Bold, ExtraBold woff2 서브셋입니다. 인게임 글꼴은 기본이 게임 공통 글꼴이고, 설정 > 기본의 글꼴에서 와스크 글꼴을 고르면 Wanted Sans 로 표시합니다."] = "Copyright 2024 The Wanted Sans Project Authors. In game: one Regular TTF (a subset keeping only the needed glyphs, converted to TrueType outlines; the derivative notice is NOTICE.txt in the Fonts folder). Dashboard: Regular, Bold and ExtraBold woff2 subsets. The in-game font defaults to the standard game font; choosing the Wask font under Settings > General > Font displays Wanted Sans."
-- questie
E["퀘스트, NPC, 아이템, 좌표, 한국어 이름"] = "Quests, NPCs, items, coordinates, Korean names"
E["GPLv3 의도(불균일)"] = "Intended GPLv3 (inconsistent)"
E["GPL-3.0 확정 아님, Wowhead 유래분 확인 필요"] = "Not confirmed as GPL-3.0; Wowhead-derived parts need checking"
E["로컬 DB 생성 원천입니다. QuestieDB 는 과거 기여자 100여 명의 동의를 다 받지 못해 데이터를 GPL-3.0으로 확정하지 않습니다. 포에버 델타의 항목에는 Wowhead 페이지 주석이 붙어 있어 Wowhead 유래 데이터의 재배포 권리를 확인해야 합니다. Questie 이름과 로고는 쓰지 않습니다."] = "A source for building the local DB. QuestieDB has not obtained consent from all of its roughly 100 past contributors, so its data is not confirmed as GPL-3.0. Entries in the Forever delta carry Wowhead page comments, so redistribution rights for Wowhead-derived data must be checked. The Questie name and logo are not used."
-- wago
E["주문, 아이템, 지역, 종족 등 게임 데이터"] = "Game data such as spells, items, zones and races"
E["Blizzard 게임 데이터"] = "Blizzard game data"
E["Blizzard 데이터, 재배포 허락 확인 필요"] = "Blizzard data, redistribution permission needs checking"
E["wago.tools 의 DB2 공개 CSV 내보내기(제품 wowf, 빌드 1.60.1.71346)에서 받아 가공해 데이터 팩에 포함해 배포합니다. Blizzard Entertainment 게임 데이터이며 오픈소스 라이선스를 주장하지 않고 권리는 각 권리자에게 있습니다. wago.tools 나 Blizzard 의 재배포 허락은 확인하지 못했습니다. 권리자가 요청하면 해당 내용을 뺀 새 버전을 냅니다."] = "Downloaded from the public DB2 CSV exports of wago.tools (product wowf, build 1.60.1.71346), processed, and shipped in the data pack. This is Blizzard Entertainment game data; no open-source license is claimed and the rights belong to their respective owners. Permission from wago.tools or Blizzard to redistribute it was not confirmed. If a rights holder asks, a new version without that content is released."
-- openmap
E["지역 레벨대, 던전 입구, 보스 위치"] = "Zone level ranges, dungeon entrances, boss locations"
E["MIT(Blizzard 아트 제외)"] = "MIT (excluding Blizzard art)"
E["MIT 고지 유지, 위키 유래 값 라이선스 확인 필요"] = "MIT notice kept; license of wiki-derived values needs checking"
E["Copyright (c) 2026 OpenMap contributors, MIT. 라이선스는 OpenMap 의 코드, 데이터 표, 도구에 적용되고 Blizzard 아트로 만든 텍스처와 지도 아트는 제외이며 와스크는 그것을 쓰지 않습니다. 레벨대와 보스 위치 값이 옮겨 온 상류 자료(Warcraft Wiki 표, 모험 안내서, 플레이어 제보)의 라이선스는 확인하지 못했습니다."] = "Copyright (c) 2026 OpenMap contributors, MIT. The license covers OpenMap's code, data tables and tools; textures and map art made from Blizzard art are excluded, and Wask does not use them. The licenses of the upstream sources the level range and boss location values came from (Warcraft Wiki tables, the Adventure Guide, player reports) have not been confirmed."
-- wowsims
E["아이템 능력치와 무기 피해"] = "Item stats and weapon damage"
E["MIT 고지 유지(wowsims team 저작권)"] = "MIT notice kept (copyright wowsims team)"
E["Copyright (c) 2022 wowsims team, MIT. 아이템 데이터 파일과 능력치 이름 정의만 받아 값을 읽었고, wowsims 자체 판단 값은 쓰지 않습니다."] = "Copyright (c) 2022 wowsims team, MIT. Only the item data files and stat name definitions were taken to read values; wowsims' own evaluation values are not used."
-- whatstraining
E["교관 훈련 비용과 전문기술 숙련"] = "Trainer costs and profession skill levels"
E["MIT 고지 유지"] = "MIT notice kept"
E["Copyright (c) 2019, MIT. 직업 교관 주문의 배우는 레벨과 훈련 비용, 퀘스트로 배우는 직업 주문, 전문기술 숙련 단계와 제조법 데이터(포에버 Camelot)를 읽었습니다."] = "Copyright (c) 2019, MIT. Read the learn levels and training costs of class trainer spells, class spells learned from quests, and profession skill tiers and recipe data (Forever Camelot)."
-- foreverdb
E["드롭 확률, 판매처, 이동망, 포에버 행"] = "Drop rates, vendors, travel network, Forever rows"
E["GPL-3.0(원천별 혼합)"] = "GPL-3.0 (mixed by source)"
E["GPL-3.0으로 배포, 원천별 고지 유지, Wowhead 유래 확인 필요"] = "Distributed under GPL-3.0, per-source notices kept; Wowhead-derived parts need checking"
E["forever-db 는 병합 데이터 전체를 GPL-3.0으로 배포한다고 표기합니다. 원천은 QuestieDB, VMaNGOS, cMaNGOS, AllTheThings(MIT), pfQuest(MIT), LegacyForever, Shortest Path Forever, Drop Tables(CC BY-SA 4.0) 등입니다. QuestieDB 유래분의 단서는 QuestieDB 항목과 같고, Drop Tables 자료는 CC BY-SA 4.0 그대로 Forever Drop Tables contributors 로 표기합니다. Wowhead 유래 부분을 포함한 것으로 추정되어 확인이 필요합니다."] = "forever-db states that the whole merged dataset is distributed under GPL-3.0. Its sources include QuestieDB, VMaNGOS, cMaNGOS, AllTheThings (MIT), pfQuest (MIT), LegacyForever, Shortest Path Forever and Drop Tables (CC BY-SA 4.0). The caveats for QuestieDB-derived parts are the same as in the QuestieDB entry, and Drop Tables data stays under CC BY-SA 4.0, credited to Forever Drop Tables contributors. It is presumed to include Wowhead-derived parts, so this needs checking."
-- leatrix
E["지역 레벨과 지도 지점(값만 추출)"] = "Zone levels and map points (values only)"
E["저작자 허락 확인 필요, 출처 표기, 요청 시 제거"] = "Author's permission needs checking; credited; removed on request"
E["작성자 Leatrix. CurseForge 표기는 All Rights Reserved이고 저작자 허락은 아직 확인하지 못했습니다. 사용자가 설치한 Leatrix Maps 에서 값만 추출해 포함하며 Lua 코드, 번역, 그림은 없습니다. 답에 쓰이면 말풍선 출처 줄에 '리트릭스맵 (Leatrix)'을 표시합니다. 저작자나 권리자가 요청하면 추출 폴더와 DB 행을 지웁니다."] = "Author: Leatrix. CurseForge lists it as All Rights Reserved, and the author's permission has not been confirmed yet. Only values extracted from the user's installed Leatrix Maps are included; there is no Lua code, translation or artwork. When used in an answer, the message's source line shows 'Leatrix Maps (Leatrix)'. If the author or rights holder asks, the extracted folder and DB rows are deleted."
-- blizzard
E["Blizzard UI 문서와 API"] = "Blizzard UI docs and API"
E["허용 API 이름 목록 생성(문서 본문 없음)"] = "Builds the allowed API name list (no doc text)"
E["Blizzard 권리"] = "Blizzard rights"
E["WoW와 관련 이름은 Blizzard 상표, 위키는 페이지별 표기"] = "WoW and related names are Blizzard trademarks; wiki terms vary by page"
E["실행할 때 Gethe/wow-ui-source 의 forever 브랜치 API 문서를 받아 로컬에서 허용 API 목록을 만듭니다. 저장소에는 함수 이름 상수 하나만 있고 문서 본문은 없습니다. 설명은 공개 문서(Warcraft Wiki, UI 소스 미러)를 읽고 요약한 것입니다. World of Warcraft와 관련 이름은 Blizzard Entertainment, Inc.의 상표 또는 등록 상표입니다."] = "At run time, the API docs from the forever branch of Gethe/wow-ui-source are downloaded to build the allowed API list locally. The repository holds only one constant of function names and no doc text. Descriptions are summaries of public documentation (Warcraft Wiki, UI source mirror). World of Warcraft and related names are trademarks or registered trademarks of Blizzard Entertainment, Inc."
-- azeroth-wiki
E["azeroth.wiki (구 wowdb.wiki)"] = "azeroth.wiki (formerly wowdb.wiki)"
E["질문마다 필요한 항목 몇 건만 조회"] = "Looks up only a few needed entries per question"
E["데이터 라이선스 없음"] = "No data license"
E["대량 수집과 재배포 안 함, 게임 이름만 전송"] = "No bulk collection or redistribution; only game names are sent"
E["백엔드가 질문마다 필요한 엔티티 몇 건만 azeroth.wiki 에 조회하고 외부로는 게임 엔티티 이름만 보냅니다. 약관 검토 결과 대량 수집과 재배포는 하지 않으며 그 사이트의 데이터 사본은 저장소에 없습니다."] = "For each question, the backend looks up only the few entities it needs on azeroth.wiki and sends only game entity names outside. Following a review of the terms, there is no bulk collection or redistribution, and no copy of the site's data is in the repository."
-- runtime-deps
E["실행 의존성(트레이 등)"] = "Runtime dependencies (tray, etc.)"
E["트레이 아이콘 pystray, 앱 창 pywebview"] = "Tray icon (pystray), app window (pywebview)"
E["LGPL-3.0 외 MIT"] = "LGPL-3.0 and MIT"
E["동봉 안 함, LGPL 전문 동봉, 교체 가능"] = "Not bundled; LGPL full text included; replaceable"
E["트레이 아이콘은 pystray(LGPL-3.0)를 씁니다. pystray 는 와스크에 들어 있지 않고 설치할 때 PyPI 에서 받으며, 사용자는 다른 버전으로 바꿀 수 있습니다. LGPL-3.0 전문은 저장소의 LICENSE-LGPL-3.0 에 있습니다. 앱 창은 pywebview(BSD-3-Clause)를 쓰고 따라오는 패키지는 MIT·BSD·PSF 계열입니다."] = "The tray icon uses pystray (LGPL-3.0). pystray is not included in Wask; it is downloaded from PyPI at install time, and users can replace it with another version. The full LGPL-3.0 text is in LICENSE-LGPL-3.0 in the repository. The app window uses pywebview (BSD-3-Clause), and the packages it brings along are MIT, BSD or PSF family."
-- vendor-logos
E["공급사 로고"] = "Provider logos"
E["게임 사용량 줄·모델 선택 팝업·대시보드의 공급사 표시"] = "Provider marks in the in-game usage line, model picker and dashboard"
E["MIT, 상표는 각 사"] = "MIT; trademarks belong to each company"
E["경로 표시용, 제휴 아님"] = "Used only to mark routes; not affiliated"
E["게임 안 사용량 줄과 모델 선택 팝업, 대시보드의 연결 경로 행은 Claude, OpenAI, Gemini 로고로 공급사를 알려 줍니다. 그림 파일은 lobe-icons 의 정적 SVG(MIT)이고 게임용은 이를 흰 실루엣 텍스처로 바꾼 것입니다. 각 로고는 해당 공급사의 상표이며 와스크는 그 공급사와 제휴하지 않았습니다."] = "The in-game usage line, the model selection popup and the dashboard's route rows use the Claude, OpenAI and Gemini logos to show which provider a route belongs to. The image files are static SVGs from lobe-icons (MIT); the in-game ones are converted to white silhouette textures. Each logo is a trademark of its provider, and Wask is not affiliated with any of them."
-- wowf-io
E["wowf.io (비공식 팬 사이트)"] = "wowf.io (unofficial fan site)"
E["질문 단위 조회, 위키 포에버 차이 출처"] = "Per-question lookups; source for wiki Forever differences"
E["라이선스 고지 없음"] = "No license notice"
E["질문에 필요할 때만 소량 조회, 출처 표기, 대량 수집 안 함"] = "Small lookups only when a question needs it; credited; no bulk collection"
E["개인이 운영하는 한국어 비공식 팬 사이트입니다. 백엔드 도구는 로컬 DB와 위키 메모에 근거가 없을 때만 부르도록 지시받고 질문당 실제 요청이 최대 2번으로 제한되며, 수치와 이름 같은 사실만 출처와 함께 답에 씁니다. 이용약관은 출처를 밝힌 인용을 허용하고 통째 복제와 자동 대량 수집을 금지하므로 사이트를 훑거나 저장소에 사본을 두지 않습니다. 운영자가 삭제나 중단을 요청하면 따릅니다."] = "An unofficial Korean-language fan site run by an individual. The backend tool is instructed to call it only when the local DB and wiki notes have no basis, is limited to at most 2 actual requests per question, and puts only facts such as numbers and names in answers, with the source. The terms of use allow quotes with attribution and prohibit wholesale copying and automated bulk collection, so the site is not crawled and no copy is kept in the repository. Requests from the operator to remove or stop are honored."
