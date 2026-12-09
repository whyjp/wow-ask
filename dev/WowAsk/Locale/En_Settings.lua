-- WowAsk Locale/En_Settings: 설정 창(UI/Settings.lua)과 슬래시(Core/Main.lua)의 영어 문구. 키 = 한국어 원문(소스의 A.L/A.N 인자와 같아야 한다).
local _, A = ...
local E = A.EN

-- 탭 이름(버튼 폭 70 에 들어가도록 짧게)
E["기본"] = "General"
E["페르소나"] = "Persona"
E["연동"] = "Addons"
E["알림"] = "Alerts"
E["기억"] = "Memory"
E["라이선스"] = "License"
E["정보"] = "About"
E["닫기"] = "Close"

-- 기본 탭: 테마, 글꼴
E["테마 / 종족 색"] = "Theme / Race color"
E["지금: %s"] = "Current: %s"
E["캐릭터의 종족에 맞춥니다. 종족을 못 읽으면 진영, 그것도 못 읽으면 기본 색입니다."] = "Matches your character's race. If the race can't be read, uses the faction color, then the default color."
E["종족 강조색 없이 %s 기본 색으로 둡니다."] = "Uses the plain %s color with no race accent."
E["창 색을 %s 색으로 직접 고릅니다. 캐릭터 종족과 상관없이 적용됩니다."] = "Sets the window color to %s, whatever your character's race."
E["글꼴"] = "Font"
E["전체 공통 글꼴(게임 전역 글꼴 따르기)"] = "Game font (follow the global game font)"
E["와스크 글꼴(Wanted Sans, 대시보드와 같음)"] = "Wask font (Wanted Sans, same as the dashboard)"
E["게임의 공통 글꼴(GameFontNormal 이 쓰는 글꼴, 읽지 못하면 STANDARD_TEXT_FONT)을 따릅니다. 다른 애드온이 공통 글꼴을 바꿨으면 그 글꼴로 표시됩니다. 기본값입니다."] = "Follows the game's common font (the one GameFontNormal uses, or STANDARD_TEXT_FONT if it can't be read). If another addon changes the common font, that font is used. This is the default."
E["대시보드와 같은 Wanted Sans(OFL 1.1)로 표시합니다."] = "Uses Wanted Sans (OFL 1.1), the same font as the dashboard."

-- 기본 탭: 언어
E["언어"] = "Language"
E["자동(와우 로케일)"] = "Auto (WoW locale)"
E["지금: 자동(와우 로케일) - %s"] = "Current: Auto (WoW locale) - %s"
E["와우 클라이언트 로케일을 따릅니다. 한국어 클라이언트는 한국어, 그 밖에는 영어입니다."] = "Follows the WoW client locale: Korean on a Korean client, English otherwise."
E["화면 문구 언어를 고정합니다. 다시 불러온 뒤 적용됩니다."] = "Fixes the interface language. Applies after a UI reload."
E["지금 다시 불러오기"] = "Reload UI now"
E["언어 변경"] = "Language change"
E["다시 불러오면 적용됩니다."] = "Reload the UI to apply."
E["전투 중에는 리로드할 수 없습니다"] = "Can't reload during combat"
E["질문을 조회 중입니다. 끝난 뒤에 다시 불러오세요."] = "A question is in progress. Reload after it finishes."
E["ReloadUI 를 쓸 수 없습니다. /reload 를 입력하세요"] = "ReloadUI is unavailable. Type /reload"
E["언어 - %s | 사용법: /wask lang auto(와우 로케일) | ko | en"] = "Language - %s | Usage: /wask lang auto (WoW locale) | ko | en"
E["알 수 없는 값입니다: %s (auto, ko, en)"] = "Unknown value: %s (auto, ko, en)"
E["언어 - %s"] = "Language - %s"
E["다시 불러오면 적용됩니다. 설정 > 기본의 '지금 다시 불러오기' 버튼 또는 /reload"] = "Reload the UI to apply: the 'Reload UI now' button in Settings > General, or /reload"

-- 기본 탭: 서비스 연결
E["서비스 연결"] = "Service connection"
E["연결됨. 마지막 응답: %s."] = "Connected. Last response: %s."
E["연결 안 됨. 서비스가 응답하지 않았습니다. 서비스를 켜고 질문을 한 번 해 보세요."] = "Not connected. The service did not respond. Start the service and ask a question."
E["확인 중. 서비스를 켜 두고 질문을 한 번 하면 표시됩니다."] = "Checking. Keep the service running and ask a question to see the status."
E["설치 방법"] = "How to install"
E["설치와 제거 방법은 와스크 웹 페이지에 있습니다. 누르면 주소가 선택된 채 나타나니 Ctrl+C 로 복사해 브라우저에서 여세요."] = "Install and uninstall instructions are on the Wask web page. Click to show the address selected, copy it with Ctrl+C and open it in a browser."
E["누르면 설치 안내 페이지 주소가 나타납니다."] = "Click to show the install guide address."

-- 탭 안내문
E["페르소나 설정은 준비 중입니다"] = "Persona settings are coming soon"
E["애드온이 없어도 미리 켜고 끌 수 있고, 나중에 켜지면 적용됩니다."] = "You can turn these on or off even if the addon isn't installed; they apply once it loads."
E["슬래시 /wask gj, questie, leatrix 와 같은 설정입니다."] = "Same setting as the slash commands /wask gj, questie, leatrix."
E["라이선스 목록을 불러오지 못했습니다. NOTICE.md 에서 확인하세요."] = "Couldn't load the license list. See NOTICE.md."
E["정보를 불러오지 못했습니다. README.md 에서 확인하세요."] = "Couldn't load the info. See README.md."

-- 슬래시: 테마, 글꼴
E["테마 - %s | 사용법: /wask theme auto%s (한글 이름도 가능, 이 캐릭터의 진영에서 고를 수 있는 것만)"] = "Theme - %s | Usage: /wask theme auto%s (only choices available to this character's faction)"
E["알 수 없는 값입니다: %s (auto, 공통, 이 진영의 종족 키 또는 한글 이름)"] = "Unknown value: %s (auto, faction, or a race key of this faction)"
E["진영을 확인한 뒤 고를 수 있습니다."] = "You can choose once your faction is known."
E["이 캐릭터의 진영에서는 고를 수 없는 선택입니다."] = "This choice isn't available to this character's faction."
E["이 캐릭터의 진영에서는 고를 수 없는 종족입니다."] = "This race isn't available to this character's faction."
E["알 수 없는 값입니다: %s"] = "Unknown value: %s"
E["테마 - %s"] = "Theme - %s"
E["글꼴 - %s | 사용법: /wask 글꼴 game(게임 공통 글꼴, 기본) | wask(와스크 글꼴)"] = "Font - %s | Usage: /wask font game (game font, default) | wask (Wask font)"
E["알 수 없는 값입니다: %s (game 또는 wask)"] = "Unknown value: %s (game or wask)"
E["글꼴 - %s"] = "Font - %s"

-- 슬래시: 그 밖
E["창 이동 진단(dragdebug)은 새 파일(UI/Drag.lua)이라 클라이언트를 완전히 다시 시작해야 로드됩니다"] = "Window drag diagnostics (dragdebug) is a new file (UI/Drag.lua); restart the game client completely to load it"
E["제목 수집을 껐습니다 (/wfa collect on 으로 켭니다)"] = "Title collection is off (turn it on with /wfa collect on)"
E["제목 수집을 켰습니다"] = "Title collection is on"
E["알 수 없는 탭입니다: %s (기본, 페르소나, 연동, 알림, 기억, 라이선스, 정보)"] = "Unknown tab: %s (general, persona, addons, alerts, memory, license, about)"
E["진행 중인 조회가 없습니다"] = "No lookup in progress"
E["%s · 다음 슬롯 %d · 남은 슬롯 %d"] = "%s · next slot %d · slots left %d"
E["와스크(Wask) 사용법: /wask 또는 /wfa (창 열기/닫기) | hunt | growth | new (새 채팅) | ghost 또는 투명 (투명 모드 토글) | clearall (모든 대화 지우기) | cancel | status | poi | collect (off/on) | 설정 또는 options (설정 창: 기본, 페르소나, 연동, 알림, 기억, 라이선스, 정보 탭. 예: 설정 연동) | theme 또는 테마 (테마: 종족 색 auto/공통/종족) | font 또는 글꼴 (game/wask) | lang 또는 언어 (화면 언어 auto/ko/en) | scale 또는 크기 (창 크기 소/중/대/다음) | gj (갓존슨 연동 상태, on/off) | questie (Questie 연동, on/off) | leatrix (Leatrix Maps 상태) | dragdebug (창 이동·크기 진단 출력 on/off)"] = "Wask usage: /wask or /wfa (open/close window) | hunt | growth | new (new chat) | ghost (toggle transparent mode) | clearall (delete all chats) | cancel | status | poi | collect (off/on) | settings or options (tabs: general, persona, addons, alerts, memory, license, about; e.g. settings addons) | theme (race color: auto/faction/race) | font (game/wask) | lang (interface language: auto/ko/en) | scale (window size: small/medium/large/next) | gj (GodJohnson link status, on/off) | questie (Questie link, on/off) | leatrix (Leatrix Maps status) | dragdebug (window move/resize diagnostics on/off)"

-- 알림 탭(답변 완료 알림음, 창을 닫았을 때 답변 팝업) — UI/Settings.lua, 팝업은 UI/Popup.lua
E["답변 완료 알림음"] = "Answer-done sound"
E["미리 듣기"] = "Preview"
E["질문의 답이 끝나면 소리를 한 번 냅니다. 와스크 창이 열려 있든 닫혀 있든 납니다. 오류나 취소로 끝나면 나지 않습니다."] = "Plays a sound once when an answer is done, whether the Wask window is open or closed. No sound when it ends in an error or a cancel."
E["창을 닫았을 때 답변 팝업 표시"] = "Show answer popup when the window is closed"
E["질문한 뒤 와스크 창을 닫은 상태에서 답이 끝나면, 답변만 보이는 작은 창을 띄웁니다. 팝업의 `투명 모드` 버튼을 누르면 반투명이 되고 클릭이 게임으로 통과합니다."] = "If the Wask window is closed when an answer is done, a small window shows just the answer. The popup's `Transparent` button makes it translucent and lets clicks pass through to the game."
E["실행 아이콘에 새 답변 개수 표시"] = "Show new-answer count on the launcher icon"
E["보지 못한 새 답이 있으면 실행 아이콘 오른쪽 위에 +숫자를 붙입니다. 창을 닫았거나, 창이 열려 있어도 위로 스크롤해 새 답이 안 보일 때 셉니다. 새 답이 보이는 위치가 되면 사라집니다. 오류나 취소로 끝난 질문은 세지 않습니다."] = "When there are answers you have not seen, a +number appears at the top right of the launcher icon. It counts while the window is closed, or open but scrolled up so the new answer is out of view. It clears once the new answer is in view. Questions that ended in an error or were canceled are not counted."
E["게임 소리가 꺼져 있어 알림음이 들리지 않습니다(Sound_EnableAllSound=0). 게임 옵션의 소리 설정에서 켜세요."] = "Game sound is off, so the alert cannot be heard (Sound_EnableAllSound=0). Turn it on in the game's sound options."
E["게임 창이 활성 상태가 아니면(다른 창을 보고 있으면) 소리가 나지 않습니다(Sound_EnableSoundWhenGameIsInBackground=0). 게임 옵션의 소리 설정에서 배경 소리 재생을 켜면 들립니다."] = "No sound while the game window is inactive (viewing another window) (Sound_EnableSoundWhenGameIsInBackground=0). Turn on background sound in the game's sound options to hear it."
E["해제: 이 버튼(제목 줄)"] = "To turn off: this button (title bar)"
E["팝업 배율: %s"] = "Popup scale: %s"
E["누를 때마다 80, 90, 100, 115, 130, 150%로 바뀝니다. 글자와 창이 함께 커집니다."] = "Each click steps through 80, 90, 100, 115, 130, 150%. Text and window grow together."
E["끌어서 팝업 크기 조절"] = "Drag to resize the popup"
E["폭과 높이를 끈 대로 기억합니다. 높이를 끌어 정하면 내용이 짧아도 그 높이를 지키고, 더 길면 스크롤합니다."] = "The width and height are remembered as you drag them. A height you set stays even when the answer is shorter, and longer answers scroll."
E["오른쪽 클릭: 기본 크기와 배율로"] = "Right-click: back to the default size and scale"
E["팝업 크기·배율 기본으로"] = "Reset popup size and scale"
E["크기·배율 기본으로"] = "Reset size/scale"
E["팝업 크기는 오른쪽 아래 손잡이를 끌어, 배율은 제목 줄의 배율 버튼으로 바꿉니다. 이 버튼은 바꾼 크기와 배율을 지우고 기본(폭 480, 100%, 높이는 내용에 맞춤)으로 되돌립니다."] = "Drag the bottom-right handle to resize the popup and use the scale button in its title bar to change the scale. This button clears both and goes back to the default (width 480, 100%, height fits the content)."
