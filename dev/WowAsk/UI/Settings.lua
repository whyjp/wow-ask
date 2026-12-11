-- WowAsk UI/Settings: 설정 창. 탭 7개: 기본 / 페르소나 / 연동 / 알림 / 기억 / 라이선스 / 정보. 창 하나(U.settings)에 탭 버튼 줄과 탭별 본문 프레임이 들어 있고, 한 번에 한 탭만 보인다.
--   기본: 구역 목록(A.SettingsBasicSections)을 위에서 아래로 쌓는다. 지금은 '테마'(종족 색), '글꼴', '서비스 연결'(연결 상태와 설치 방법 버튼). 새 구역은 목록에 { build, refresh } 를 하나 더하면 붙는다.
--   페르소나: 연결 구멍 U.buildPersonaTab(parent) 하나. 함수가 없으면 안내 한 줄만 보인다.
--   연동: 갓존슨, Questie, Leatrix Maps 체크박스. 켜기/끄기는 슬래시(/wask gj|questie|leatrix on|off)와 같은 저장소·함수(A.Integrations.SetEnabled/Enabled)를 쓴다(단일 진실).
--   알림: 답변 완료 알림음(켜기/끄기, 미리 듣기), 창을 닫았을 때 답변 팝업(켜기/끄기), 실행 아이콘 새 답변 배지(켜기/끄기). 저장은 A.SetNotifySound/A.SetNotifyPopup/A.SetNotifyBadge(Core/Notify.lua) 한 곳. 팝업 크기·배율 기본으로 버튼(A.PopupResetSize, UI/Popup.lua). 게임 소리가 꺼져 있으면 안내 한 줄.
--   기억: UI/Memory.lua 가 본문을 채운다. 기억 탭은 이 창의 탭으로만 열린다(`/wask 설정 기억`).
--   라이선스: UI/License.lua 가 본문(읽기 전용 목록)을 채운다. 항목은 Core/LicenseData.lua(생성 파일).
--   정보: U.buildInfoTab(parent) (UI/InfoTab.lua). 이름, 버전, 개발자, 저장소, CurseForge. 값은 Core/Info.lua. 함수가 없거나 오류면 안내 한 줄.
-- 설치와 제거 방법은 게임 안에 두지 않는다: 기본 탭의 '설치 방법' 버튼이 랜딩 페이지 주소(A.INFO.landingUrl)를 복사용 입력칸에 보여 준다.
-- 애드온이 없거나 꺼져 있어도 미리 설정할 수 있고, 나중에 애드온이 켜지면 그 설정이 적용된다.
-- 보호 프레임이 아니므로 전투 중에도 열 수 있다. 외부 호출(감지)은 어댑터 안에서 pcall 로 격리된다.
local _, A = ...
local U = A.ui
local K = U.kit
local call, makeText, makeFrame, backdrop, makeButton, show, FONT, FONT_SMALL, HEADER_H = K.call, K.makeText, K.makeFrame, K.backdrop, K.makeButton, K.show, K.FONT, K.FONT_SMALL, K.HEADER_H
local PAD, C = K.PAD, K.C
local L, N = A.L, A.N

local PW = 540                  -- 창 폭
-- 탭 버튼 줄: 위 여백, 버튼 크기, 간격. 탭 7개가 한 줄에 들어가야 한다: 12 + 7 x 70 + 6 x 4 = 526 <= 창 폭 540 - 12(오른쪽 여백)
local TAB_TOP, TAB_BTN_W, TAB_BTN_H, TAB_GAP = 6, 70, 24, 4
local TAB_H = 36                -- 탭 줄이 차지하는 높이(본문은 이 아래). 선택 표시 줄(3px)이 버튼 바로 아래에 들어간다
local FOOT_H = 36               -- 본문 맨 아래 닫기 버튼 줄
A.SETTINGS_CLOSE_OFFSET = 4    -- 닫기 버튼의 층 offset(overlay 기준). 본문 위젯의 깊이(+1~+3)보다 크고 그 위의 팝업(확인·시작 안내)보다는 아래다
local SET_ROW_H = 62            -- 연동 행: 이름 줄 + 설명 최대 2줄(y-26 부터 32px)
local SET_TOP = 78              -- 안내문 2줄(약 28px) 아래 첫 행 시작(실제 높이가 더 크면 동적으로 내린다)
local THEME_COLS, THEME_BTN_W = 4, 120   -- 종족 색 선택 버튼 격자(4열)
local SET_STATUS_X = 150        -- 상태 칸 시작 x (이름 칸 40~150, 폭 = 540-150-12 = 378)
local SECTION_GAP = 14          -- 기본 탭 구역 사이 간격
local FONT_BTN_W, FONT_BTN_H, FONT_BTN_GAP = PW - 24, 24, 6   -- 글꼴 버튼 둘은 세로로 쌓는다: 긴 문구(와스크 글꼴(Wanted Sans, 대시보드와 같음))가 어느 글꼴에서도 잘리지 않는 전체 폭
local FONT_CHOICES = {   -- 기본값(game)을 위에 둔다
  { id = "game", label = N("전체 공통 글꼴(게임 전역 글꼴 따르기)"), tip = N("게임의 공통 글꼴(GameFontNormal 이 쓰는 글꼴, 읽지 못하면 STANDARD_TEXT_FONT)을 따릅니다. 다른 애드온이 공통 글꼴을 바꿨으면 그 글꼴로 표시됩니다. 기본값입니다.") },
  { id = "wask", label = N("와스크 글꼴(Wanted Sans, 대시보드와 같음)"), tip = N("대시보드와 같은 Wanted Sans(OFL 1.1)로 표시합니다.") },
}
local PERSONA_H = 80            -- 페르소나 탭 안내 한 줄 + 여백(연결 함수가 높이를 안 돌려줄 때의 기본 높이)
-- 연결 함수가 돌려주는 내용 높이의 상한: 최소 창 높이 - 제목 줄 - 탭 줄 - 닫기 줄. 넘기면 이 값으로 줄인다(창이 최소 크기에서도 창 안에 들어간다)
local PERSONA_MAX_H = A.MIN_H - HEADER_H - 36 - 36

local function statusColor(kind)
  if kind == "ok" then return C.ok[1], C.ok[2], C.ok[3] end
  if kind == "warn" then return C.warn[1], C.warn[2], C.warn[3] end
  return C.dim[1], C.dim[2], C.dim[3]
end

---------------------------------------------------------------------------
-- 기본 탭: 구역 목록. 구역 = { id, build(body, y) -> 구역 아래 y (양수), refresh() 선택 }.
-- 다른 기능(예: 글꼴)은 이 표에 구역을 하나 더하면 된다(BuildSettings 가 처음 불리기 전에).
---------------------------------------------------------------------------
A.SettingsBasicSections = A.SettingsBasicSections or {}   -- 이 파일보다 먼저 로드된 파일이 구역을 넣어 둘 수도 있다

-- 테마(종족 색): 자동, 진영 공통, 이 진영의 종족. 버튼은 모든 선택에 대해 한 번 만들고, 지금 캐릭터의 진영에서 고를 수 있는 것만 보인다.
-- 저장과 반영은 A.Theme.SetSetting 한 곳.
local function themeTip(ch)
  local T = A.Theme
  if ch.id == "auto" then return L("캐릭터의 종족에 맞춥니다. 종족을 못 읽으면 진영, 그것도 못 읽으면 기본 색입니다.") end
  if T.BASE[ch.id] then return L("종족 강조색 없이 %s 기본 색으로 둡니다.", L(T.FACTION_KO[ch.id] or ch.id)) end
  return L("창 색을 %s 색으로 직접 고릅니다. 캐릭터 종족과 상관없이 적용됩니다.", L(ch.label))
end

local function maxThemeChoices()
  local n = 0
  for _, f in ipairs(A.Theme.FACTIONS) do n = math.max(n, #A.Theme.ChoicesFor(f)) end
  return n
end

local function layoutThemeButtons()
  local vis = {}
  for i, ch in ipairs(A.Theme.Choices()) do
    vis[ch.id] = true
    local b = U.themeBtns[ch.id]
    local col, row = (i - 1) % THEME_COLS, math.floor((i - 1) / THEME_COLS)
    call(b, "ClearAllPoints")
    call(b, "SetPoint", "TOPLEFT", U.themeBody, "TOPLEFT", 12 + col * (THEME_BTN_W + 8), -(U.themeBtnTop + row * 30))
    show(b, true)
  end
  for id, b in pairs(U.themeBtns) do
    if not vis[id] then show(b, false) end
  end
end

local function buildRaceTheme(body, y)
  U.themeBody = body
  local tt = makeText(body, FONT)
  call(tt, "SetPoint", "TOPLEFT", body, "TOPLEFT", 12, -y)
  call(tt, "SetText", L("테마 / 종족 색"))
  U.themeStatus = makeText(body, FONT_SMALL, "dim")
  call(U.themeStatus, "SetPoint", "TOPLEFT", body, "TOPLEFT", 12, -(y + 24))
  call(U.themeStatus, "SetWidth", PW - 24)
  call(U.themeStatus, "SetWordWrap", false)
  U.themeBtnTop = y + 46
  U.themeBtns = {}
  for _, ch in ipairs(A.Theme.AllChoices()) do
    local b = makeButton(body, A.GName("Theme_") .. ch.id, L(ch.label), THEME_BTN_W, 24)
    call(b, "SetScript", "OnClick", function() A.Theme.SetSetting(ch.id) end)   -- 바뀌면 Kit 이 창 전체를 다시 칠하고 이 화면도 갱신한다
    call(b, "SetScript", "OnEnter", function(self)
      local g = A.G("GameTooltip")
      if g then
        call(g, "SetOwner", self, "ANCHOR_TOP")
        call(g, "SetText", themeTip(ch))
        call(g, "Show")
      end
    end)
    call(b, "SetScript", "OnLeave", function() call(A.G("GameTooltip"), "Hide") end)
    U.themeBtns[ch.id] = b
  end
  layoutThemeButtons()
  return U.themeBtnTop + math.ceil(maxThemeChoices() / THEME_COLS) * 30
end

local function refreshRaceTheme()
  layoutThemeButtons()
  -- 현재 선택은 대괄호로 표시(색만으로 구분하지 않는다)
  local cur = A.Theme.Setting()
  for _, ch in ipairs(A.Theme.AllChoices()) do
    K.setBtnText(U.themeBtns[ch.id], ch.id == cur and ("[" .. L(ch.label) .. "]") or L(ch.label))
  end
  call(U.themeStatus, "SetText", L("지금: %s", A.Theme.StatusText()))
end

A.SettingsBasicSections[#A.SettingsBasicSections + 1] = { id = "theme", build = buildRaceTheme, refresh = refreshRaceTheme }

-- 글꼴 구역: 제목, 상태 한 줄, 버튼 둘(세로, 기본인 전체 공통 글꼴이 위). 저장과 반영은 K.setFontSetting 한 곳(바뀌면 Kit 이 글자 칸을 다시 적용하고 이 화면도 갱신한다).
-- 상태 문구와 현재 선택 표시는 refreshFont 가 갱신한다(A.RefreshSettings -> 구역 refresh).
local function buildFont(body, y)
  local t = makeText(body, FONT)
  call(t, "SetPoint", "TOPLEFT", body, "TOPLEFT", 12, -y)
  call(t, "SetText", L("글꼴"))
  U.fontStatus = makeText(body, FONT_SMALL, "dim")
  call(U.fontStatus, "SetPoint", "TOPLEFT", body, "TOPLEFT", 12, -(y + 24))
  call(U.fontStatus, "SetWidth", PW - 24)
  call(U.fontStatus, "SetWordWrap", false)
  U.fontBtns = {}
  for i, ch in ipairs(FONT_CHOICES) do
    local b = makeButton(body, A.GName("Font_") .. ch.id, L(ch.label), FONT_BTN_W, FONT_BTN_H)
    call(b, "SetPoint", "TOPLEFT", body, "TOPLEFT", 12, -(y + 46 + (i - 1) * (FONT_BTN_H + FONT_BTN_GAP)))
    call(b, "SetScript", "OnClick", function() K.setFontSetting(ch.id) end)
    call(b, "SetScript", "OnEnter", function(self)
      local g = A.G("GameTooltip")
      if g then
        call(g, "SetOwner", self, "ANCHOR_TOP")
        call(g, "SetText", L(ch.tip))
        call(g, "Show")
      end
    end)
    call(b, "SetScript", "OnLeave", function() call(A.G("GameTooltip"), "Hide") end)
    U.fontBtns[ch.id] = { btn = b, label = L(ch.label) }
  end
  return y + 46 + #FONT_CHOICES * (FONT_BTN_H + FONT_BTN_GAP)
end

local function refreshFont()
  if not U.fontBtns then return end
  local cur = K.fontSetting()
  for id, e in pairs(U.fontBtns) do K.setBtnText(e.btn, id == cur and ("[" .. e.label .. "]") or e.label) end
  call(U.fontStatus, "SetText", L("지금: %s", K.fontStatusText()))
end

A.SettingsBasicSections[#A.SettingsBasicSections + 1] = { id = "font", build = buildFont, refresh = refreshFont }

---------------------------------------------------------------------------
-- 언어 구역: 자동(와우 로케일 따르기) / 한국어 / English. 저장은 A.SetLangSetting 한 곳(WowAskDB.lang, 자동이면 지움).
-- 글자 칸은 만들 때 한 번 정해지므로 바뀐 언어는 UI 를 다시 불러온 뒤 적용된다. 바뀌어 있으면 '지금 다시 불러오기' 버튼을 보인다(자동 리로드 없음).
---------------------------------------------------------------------------
local LANG_CHOICES = { { id = "auto" }, { id = "ko" }, { id = "en" } }   -- 언어 이름은 그 언어로 쓴다(A.LANG_NAME)
local LANG_X0, LANG_AUTO_W, LANG_BTN_W, LANG_RELOAD_W = 84, 130, 76, 140   -- 한 줄 배치: 12 + 제목 72 -> 버튼들(84~) -> 다시 불러오기. 맨 오른쪽 끝 84 + 130 + 76 x 2 + 4 x 3 + 140 = 518 <= 창 폭 540 - 12

function A.LangChoiceLabel(id)
  if id == "auto" then return L("자동(와우 로케일)") end
  if id == "ko" and A.Lang() == "en" then return "Korean" end   -- 영어 화면에서는 영어로(영어 클라이언트의 글꼴에 한글 글리프가 없을 수 있다)
  return A.LANG_NAME[id] or id
end

-- 지금 저장된 선택: "auto" | "ko" | "en"
function A.LangChoice() return A.LangSetting() or "auto" end

function A.LangStatusText()
  local cur = A.LangChoice()
  local eff = A.LANG_NAME[A.Lang()]
  if cur == "auto" then return L("지금: 자동(와우 로케일) - %s", eff) end
  return L("지금: %s", eff)
end

-- 이번 접속에서 글자 칸을 만든 언어와 지금 고른 언어가 다른가
function A.LangReloadPending()
  return A.langLoaded ~= nil and A.langLoaded ~= A.Lang()
end

-- `지금 다시 불러오기`: 공통 리로드 확인 팝업(UI/Threads.lua A.ConfirmReload)을 연다. 리로드는 팝업에서 확인할 때만 한다. 반환: 팝업이 열렸는가
function A.ReloadForLang()
  return A.ConfirmReload(L("언어 변경"))
end

-- 선택을 저장하고 화면(설정 창)을 갱신한다. 반환: 저장했는지
function A.ChooseLang(id)
  if not A.SetLangSetting(id) then return false end
  if A.RefreshSettings then A.RefreshSettings() end
  return true
end

local function buildLang(body, y)
  -- 한 줄: 제목, 자동/한국어/English 버튼, (언어가 바뀌어 있을 때만) 다시 불러오기 버튼. 현재 선택은 대괄호로 표시한다.
  local t = makeText(body, FONT)
  call(t, "SetPoint", "TOPLEFT", body, "TOPLEFT", 12, -(y + 4))
  call(t, "SetText", L("언어"))
  U.langBtns = {}
  local x = LANG_X0
  for _, ch in ipairs(LANG_CHOICES) do
    local w = ch.id == "auto" and LANG_AUTO_W or LANG_BTN_W
    local b = makeButton(body, A.GName("Lang_") .. ch.id, A.LangChoiceLabel(ch.id), w, 24)
    call(b, "SetPoint", "TOPLEFT", body, "TOPLEFT", x, -y)
    x = x + w + 4
    call(b, "SetScript", "OnClick", function() A.ChooseLang(ch.id) end)
    call(b, "SetScript", "OnEnter", function(self)
      local g = A.G("GameTooltip")
      if g then
        call(g, "SetOwner", self, "ANCHOR_TOP")
        call(g, "SetText", ch.id == "auto" and L("와우 클라이언트 로케일을 따릅니다. 한국어 클라이언트는 한국어, 그 밖에는 영어입니다.") or L("화면 문구 언어를 고정합니다. 다시 불러온 뒤 적용됩니다."))
        call(g, "Show")
      end
    end)
    call(b, "SetScript", "OnLeave", function() call(A.G("GameTooltip"), "Hide") end)
    U.langBtns[ch.id] = b
  end
  U.langReload = makeButton(body, A.GName("LangReload"), L("지금 다시 불러오기"), LANG_RELOAD_W, 24)
  call(U.langReload, "SetPoint", "TOPLEFT", body, "TOPLEFT", x, -y)
  call(U.langReload, "SetScript", "OnClick", function() A.ReloadForLang() end)
  show(U.langReload, false)
  return y + 28
end

local function refreshLang()
  if not U.langBtns then return end
  local cur = A.LangChoice()
  for id, b in pairs(U.langBtns) do
    local label = A.LangChoiceLabel(id)
    K.setBtnText(b, id == cur and ("[" .. label .. "]") or label)
  end
  show(U.langReload, A.LangReloadPending())
end

A.SettingsBasicSections[#A.SettingsBasicSections + 1] = { id = "lang", build = buildLang, refresh = refreshLang }

-- 서비스 연결 구역: 제목, 상태 글(A.ServiceConn, Query/Query.lua), '설치 방법' 버튼과 복사용 입력칸.
-- 경로(설치 폴더, DB 파일)는 보이지 않는다: Windows 사용자 이름이 들어갈 수 있다(계약 42절).
-- 게임 안에서는 링크를 열거나 클립보드에 쓸 수 없으므로, 버튼을 누르면 주소가 읽기 전용 입력칸에 선택된 채 나타나 Ctrl+C 로 복사한다.
local SVC_BTN_W, SVC_EDIT_MAX = 96, 200
local SVC_STATUS = {
  connected = { "ok", N("연결됨. 마지막 응답: %s.") },
  down = { "warn", N("연결 안 됨. 서비스가 응답하지 않았습니다. 서비스를 켜고 '연결 확인' 버튼을 눌러 보세요.") },
  checking = { "dim", N("확인 중. '연결 확인' 버튼을 누르거나, 서비스를 켜 두고 질문을 한 번 하면 표시됩니다.") },
}
-- dev 애드온은 dev 서비스와만 짝이다(Core/Onboard.lua 의 DEV_PAIR 와 같은 사실). 연결 안 됨일 때 한 줄 더한다.
local SVC_DEV_DOWN = N("이 애드온은 dev 변형이라 dev 서비스와만 짝입니다. 정식 서비스만 켜져 있으면 연결되지 않습니다.")
local SVC_PROBING = N("연결을 확인하는 중입니다…")
local SVC_NOPROBE = N("지금은 확인할 수 없습니다(질문 중이거나 잠시 뒤 다시). 잠시 뒤 다시 눌러 주세요.")

function A.ServiceStatusText()
  if U.svcProbe == "probing" then return L(SVC_PROBING), "dim" end
  if U.svcProbe == "busy" then return L(SVC_NOPROBE), "warn" end
  local st, info = "checking", nil
  if type(A.ServiceConn) == "function" then st, info = A.ServiceConn() end
  local e = SVC_STATUS[st] or SVC_STATUS.checking
  local msg = L(e[2])
  if st == "connected" then msg = string.format(msg, K.ago(info and info.at)) end
  if st == "down" and A.VARIANT == "dev" then msg = msg .. "\n" .. L(SVC_DEV_DOWN) end
  return msg, e[1]
end

-- '연결 확인' 버튼: 서비스에 SEL get 을 보내(읽기 전용) 결과를 상태 글과 안내 창(Core/Onboard.lua A.ConnectionCheck)으로 알린다.
-- 응답이 없으면 HELLO 를 한 번 다시 보내고 마지막으로 확인한 뒤 `연결 안 됨` 안내를 띄운다. 서비스가 이미 응답한 적이 있으면 무응답으로 연결 안 됨이라 하지 않는다.
function A.ServiceCheckNow()
  if type(A.ConnectionCheck) ~= "function" then return false end
  U.svcProbe = "probing"
  local ok, why = A.ConnectionCheck({ manual = true, done = function(kind)
    U.svcProbe = (kind == "busy") and "busy" or nil
    A.RefreshServiceStatus()
  end })
  if not ok and why ~= "running" then U.svcProbe = nil end   -- 이미 도는 확인이 있으면 그 결과를 기다린다
  A.RefreshServiceStatus()
  return ok
end

-- 상태 글만 다시 쓴다(주소 입력칸은 건드리지 않는다: 다시 쓰면 선택이 풀린다). 서비스 응답 상태가 바뀔 때 Query.lua 가 부른다.
function A.RefreshServiceStatus()
  if not U.svcStatus then return end
  local msg, kind = A.ServiceStatusText()
  call(U.svcStatus, "SetText", msg)
  call(U.svcStatus, "SetTextColor", statusColor(kind))
end

function A.ShowInstallUrl()
  if not U.svcEdit then return end
  K.setLocked(U.svcEdit, (A.INFO and A.INFO.landingUrl) or "")
  show(U.svcHint, false)
  show(U.svcEdit, true)
  call(U.svcEdit, "SetFocus")       -- 포커스를 받으면 전체 선택(K.lockEdit)
  call(U.svcEdit, "HighlightText")
end

local function buildService(body, y)
  local t = makeText(body, FONT)
  call(t, "SetPoint", "TOPLEFT", body, "TOPLEFT", 12, -y)
  call(t, "SetText", L("서비스 연결"))
  U.svcStatus = makeText(body, FONT_SMALL, "dim")
  call(U.svcStatus, "SetPoint", "TOPLEFT", body, "TOPLEFT", 12, -(y + 24))
  call(U.svcStatus, "SetWidth", PW - 24)
  call(U.svcStatus, "SetWordWrap", true)
  local by = y + 56 + (A.VARIANT == "dev" and 26 or 0)   -- dev 는 연결 안 됨 문구가 한 줄 더 길다(정식 짝 서비스 안내)
  U.svcBtn = makeButton(body, A.GName("InstallGuide"), L("설치 방법"), SVC_BTN_W, 24)
  call(U.svcBtn, "SetPoint", "TOPLEFT", body, "TOPLEFT", 12, -by)
  call(U.svcBtn, "SetScript", "OnClick", function() A.ShowInstallUrl() end)
  call(U.svcBtn, "SetScript", "OnEnter", function(self)
    local g = A.G("GameTooltip")
    if g then
      call(g, "SetOwner", self, "ANCHOR_TOP")
      call(g, "SetText", L("설치와 제거 방법은 와스크 웹 페이지에 있습니다. 누르면 주소가 선택된 채 나타나니 Ctrl+C 로 복사해 브라우저에서 여세요."))
      call(g, "Show")
    end
  end)
  call(U.svcBtn, "SetScript", "OnLeave", function() call(A.G("GameTooltip"), "Hide") end)
  U.svcCheck = makeButton(body, A.GName("ServiceCheck"), L("연결 확인"), SVC_BTN_W, 24)
  call(U.svcCheck, "SetPoint", "TOPLEFT", body, "TOPLEFT", 12 + SVC_BTN_W + 6, -by)
  call(U.svcCheck, "SetScript", "OnClick", function() A.ServiceCheckNow() end)
  call(U.svcCheck, "SetScript", "OnEnter", function(self)
    local g = A.G("GameTooltip")
    if g then
      call(g, "SetOwner", self, "ANCHOR_TOP")
      call(g, "SetText", L("서비스에 확인 신호를 한 번 보내 응답이 오는지 봅니다. 게임 상태는 바뀌지 않습니다."))
      call(g, "Show")
    end
  end)
  call(U.svcCheck, "SetScript", "OnLeave", function() call(A.G("GameTooltip"), "Hide") end)
  local ex = 12 + SVC_BTN_W + 6 + SVC_BTN_W + 10
  U.svcHint = makeText(body, FONT_SMALL, "dim")
  call(U.svcHint, "SetPoint", "TOPLEFT", body, "TOPLEFT", ex, -(by + 6))
  call(U.svcHint, "SetWidth", PW - ex - 12)
  call(U.svcHint, "SetWordWrap", false)
  call(U.svcHint, "SetText", L("누르면 설치 안내 페이지 주소가 나타납니다."))
  U.svcEdit = makeFrame("EditBox", nil, body, { "InputBoxTemplate", "BackdropTemplate" })
  call(U.svcEdit, "SetSize", PW - ex - 16, 18)
  call(U.svcEdit, "SetPoint", "TOPLEFT", body, "TOPLEFT", ex + 4, -(by + 3))
  K.lockEdit(U.svcEdit, SVC_EDIT_MAX)
  show(U.svcEdit, false)
  return by + 24
end

A.SettingsBasicSections[#A.SettingsBasicSections + 1] = { id = "service", build = buildService, refresh = A.RefreshServiceStatus }

local function buildBasic(body)
  local y = 10
  for i, sec in ipairs(A.SettingsBasicSections) do
    if i > 1 then y = y + SECTION_GAP end
    y = sec.build(body, y)
  end
  return y + 4 + FOOT_H
end

local function refreshBasic()
  for _, sec in ipairs(A.SettingsBasicSections) do
    if sec.refresh then pcall(sec.refresh) end
  end
end

---------------------------------------------------------------------------
-- 페르소나 탭: 입력 화면은 다른 곳에서 만든다. U.buildPersonaTab(parent) -> (선택) 내용 높이(닫기 줄 제외, 상한 PERSONA_MAX_H). parent 는 탭 본문 안의 전용 상자.
-- 함수가 없거나 오류를 내면 안내 한 줄. U.refreshPersonaTab() 이 있으면 설정을 열고 바꿀 때마다 불린다.
---------------------------------------------------------------------------
local function buildPersona(body)
  local h
  if type(U.buildPersonaTab) == "function" then
    -- 연결 함수는 전용 상자(host)에 만든다: 오류가 나면 상자를 통째로 숨겨 반쯤 만든 위젯이 남지 않게 한다
    local host = makeFrame("Frame", nil, body, {})
    call(host, "SetPoint", "TOPLEFT", body, "TOPLEFT", 0, 0)
    call(host, "SetSize", PW, PERSONA_MAX_H)
    local ok, ret = pcall(U.buildPersonaTab, host)
    if ok then
      h = (type(ret) == "number" and ret == ret and ret > 0) and math.min(ret, PERSONA_MAX_H) or PERSONA_H
      U.personaHost = host
    else
      call(host, "Hide")
      U.personaHost = nil
    end
  end
  if not h then
    local t = makeText(body, FONT)
    call(t, "SetPoint", "TOPLEFT", body, "TOPLEFT", 12, -10)
    call(t, "SetText", L("페르소나"))
    U.personaNote = makeText(body, FONT_SMALL, "dim")
    call(U.personaNote, "SetPoint", "TOPLEFT", body, "TOPLEFT", 12, -34)
    call(U.personaNote, "SetWidth", PW - 24)
    call(U.personaNote, "SetWordWrap", true)
    call(U.personaNote, "SetText", L("페르소나 설정은 준비 중입니다"))
    h = PERSONA_H
  end
  return h + FOOT_H
end

local function refreshPersona()
  if type(U.refreshPersonaTab) == "function" then pcall(U.refreshPersonaTab) end
end

---------------------------------------------------------------------------
-- 연동 탭: 갓존슨, Questie, Leatrix Maps
---------------------------------------------------------------------------
local function buildIntegrations(body)
  local ads = A.Integrations.adapters
  local t = makeText(body, FONT)
  call(t, "SetPoint", "TOPLEFT", body, "TOPLEFT", 12, -10)
  call(t, "SetText", L("연동"))
  local note = makeText(body, FONT_SMALL, "dim")
  U.setNote = note
  call(note, "SetPoint", "TOPLEFT", body, "TOPLEFT", 12, -34)
  call(note, "SetWidth", PW - 24)
  call(note, "SetWordWrap", true)
  call(note, "SetText", L("애드온이 없어도 미리 켜고 끌 수 있고, 나중에 켜지면 적용됩니다.") .. "\n" .. L("슬래시 /wask gj, questie, leatrix 와 같은 설정입니다."))
  -- 첫 행 위치: 안내문 실제 높이(GetStringHeight)를 읽어 겹치지 않게 정한다(읽지 못하면 2줄 기준 SET_TOP)
  local nh = K.num(call(note, "GetStringHeight"))
  local top = math.max(SET_TOP, 34 + (nh or 0) + 14)
  U.setRows = {}
  for i, ad in ipairs(ads) do
    local y = -(top + (i - 1) * SET_ROW_H)
    local cb = makeFrame("CheckButton", nil, body, { "UICheckButtonTemplate" })
    call(cb, "SetSize", 22, 22)
    call(cb, "SetPoint", "TOPLEFT", body, "TOPLEFT", 12, y)
    call(cb, "SetScript", "OnClick", function(self)
      local ok, v = call(self, "GetChecked")
      A.Integrations.SetEnabled(ad.id, (ok and v) and true or false)   -- SetEnabled 가 화면도 갱신한다
      A.RefreshSettings()
    end)
    local name = makeText(body, FONT)
    call(name, "SetPoint", "TOPLEFT", body, "TOPLEFT", 40, y - 3)
    call(name, "SetText", L(ad.name))
    local st = makeText(body, FONT_SMALL)
    call(st, "SetPoint", "TOPLEFT", body, "TOPLEFT", SET_STATUS_X, y - 5)
    call(st, "SetWidth", PW - SET_STATUS_X - 12)
    call(st, "SetWordWrap", false)
    local desc = makeText(body, FONT_SMALL, "dim")
    call(desc, "SetPoint", "TOPLEFT", body, "TOPLEFT", 40, y - 26)
    call(desc, "SetWidth", PW - 52)
    call(desc, "SetWordWrap", true)
    call(desc, "SetText", L(ad.desc or ""))
    U.setRows[#U.setRows + 1] = { ad = ad, check = cb, name = name, status = st, desc = desc }
  end
  U.setStatusW = PW - SET_STATUS_X - 12
  return top + #ads * SET_ROW_H + 6 + FOOT_H
end

local function refreshIntegrations()
  for _, r in ipairs(U.setRows or {}) do
    call(r.check, "SetChecked", A.Integrations.Enabled(r.ad.id))
    local text, kind = A.Integrations.RowStatus(r.ad)
    call(r.status, "SetText", text)
    call(r.status, "SetTextColor", statusColor(kind))
  end
end

---------------------------------------------------------------------------
-- 알림 탭: 답변 완료 알림음(켜기/끄기 + 미리 듣기), 창을 닫았을 때 답변 팝업(켜기/끄기), 실행 아이콘의 새 답변 개수 배지(켜기/끄기). 기본은 모두 켬.
-- 게임 소리 CVar 는 읽기만 한다(몰래 바꾸지 않는다): 전체 소리가 꺼져 있거나 창이 비활성일 때 소리가 안 난다는 안내 줄을 보인다.
---------------------------------------------------------------------------
local NOTE_PREVIEW_W = 110
local NOTE_ROW1, NOTE_ROW2, NOTE_ROW3, NOTE_WARN = 40, 112, 184, 262   -- 행 y: 알림음, 팝업, 실행 아이콘 배지, 소리 안내 줄(둘)
local NOTE_RESET_W = 150   -- 팝업 행 오른쪽 `크기·배율 기본으로` 버튼 폭(미리 듣기 버튼과 같은 자리 규칙)

local function buildNotify(body)
  local t = makeText(body, FONT)
  call(t, "SetPoint", "TOPLEFT", body, "TOPLEFT", 12, -10)
  call(t, "SetText", L("알림"))
  local function row(y, name, label, desc, onClick)
    local cb = makeFrame("CheckButton", A.GName(name), body, { "UICheckButtonTemplate" })
    call(cb, "SetSize", 22, 22)
    call(cb, "SetPoint", "TOPLEFT", body, "TOPLEFT", 12, -y)
    call(cb, "SetScript", "OnClick", function(self)
      local ok, v = call(self, "GetChecked")
      onClick((ok and v) and true or false)
      A.RefreshSettings()
    end)
    local nm = makeText(body, FONT)
    call(nm, "SetPoint", "TOPLEFT", body, "TOPLEFT", 40, -(y + 3))
    call(nm, "SetText", L(label))
    local d = makeText(body, FONT_SMALL, "dim")
    call(d, "SetPoint", "TOPLEFT", body, "TOPLEFT", 40, -(y + 28))
    call(d, "SetWidth", PW - 52)
    call(d, "SetWordWrap", true)
    call(d, "SetText", L(desc))
    return cb
  end
  U.notifySoundCheck = row(NOTE_ROW1, "NotifySoundCheck", N("답변 완료 알림음"),
    N("질문의 답이 끝나면 소리를 한 번 냅니다. 와스크 창이 열려 있든 닫혀 있든 납니다. 오류나 취소로 끝나면 나지 않습니다."),
    function(on) A.SetNotifySound(on) end)
  U.notifyPreview = makeButton(body, A.GName("NotifyPreview"), L("미리 듣기"), NOTE_PREVIEW_W, 24)
  call(U.notifyPreview, "SetPoint", "TOPLEFT", body, "TOPLEFT", PW - 12 - NOTE_PREVIEW_W, -(NOTE_ROW1 - 1))
  call(U.notifyPreview, "SetScript", "OnClick", function()
    A.PlayAnswerSound()
    A.RefreshSettings()
  end)
  U.notifyPopupCheck = row(NOTE_ROW2, "NotifyPopupCheck", N("창을 닫았을 때 답변 팝업 표시"),
    N("질문한 뒤 와스크 창을 닫은 상태에서 답이 끝나면, 답변만 보이는 작은 창을 띄웁니다. 팝업의 `투명 모드` 버튼을 누르면 반투명이 되고 클릭이 게임으로 통과합니다."),
    function(on) A.SetNotifyPopup(on) end)
  U.notifyPopupReset = makeButton(body, A.GName("NotifyPopupReset"), L("크기·배율 기본으로"), NOTE_RESET_W, 24)
  call(U.notifyPopupReset, "SetPoint", "TOPLEFT", body, "TOPLEFT", PW - 12 - NOTE_RESET_W, -(NOTE_ROW2 - 1))
  call(U.notifyPopupReset, "SetScript", "OnClick", function()
    if type(A.PopupResetSize) == "function" then A.PopupResetSize() end
    A.RefreshSettings()
  end)
  call(U.notifyPopupReset, "SetScript", "OnEnter", function(self)
    local tt = A.G("GameTooltip")
    if tt then
      call(tt, "SetOwner", self, "ANCHOR_BOTTOM")
      call(tt, "SetText", L("팝업 크기·배율 기본으로"))
      call(tt, "AddLine", L("팝업 크기는 오른쪽 아래 손잡이를 끌어, 배율은 제목 줄의 배율 버튼으로 바꿉니다. 이 버튼은 바꾼 크기와 배율을 지우고 기본(폭 480, 100%, 높이는 내용에 맞춤)으로 되돌립니다."), 0.5, 0.8, 1, true)
      call(tt, "Show")
    end
  end)
  call(U.notifyPopupReset, "SetScript", "OnLeave", function() call(A.G("GameTooltip"), "Hide") end)
  U.notifyBadgeCheck = row(NOTE_ROW3, "NotifyBadgeCheck", N("실행 아이콘에 새 답변 개수 표시"),
    N("보지 못한 새 답이 있으면 실행 아이콘 오른쪽 위에 +숫자를 붙입니다. 창을 닫았거나, 창이 열려 있어도 위로 스크롤해 새 답이 안 보일 때 셉니다. 새 답이 보이는 위치가 되면 사라집니다. 오류나 취소로 끝난 질문은 세지 않습니다."),
    function(on) A.SetNotifyBadge(on) end)
  U.notifyMuted = makeText(body, FONT_SMALL, "warn")
  call(U.notifyMuted, "SetPoint", "TOPLEFT", body, "TOPLEFT", 12, -NOTE_WARN)
  call(U.notifyMuted, "SetWidth", PW - 24)
  call(U.notifyMuted, "SetWordWrap", true)
  U.notifyBg = makeText(body, FONT_SMALL, "warn")
  call(U.notifyBg, "SetPoint", "TOPLEFT", body, "TOPLEFT", 12, -(NOTE_WARN + 34))
  call(U.notifyBg, "SetWidth", PW - 24)
  call(U.notifyBg, "SetWordWrap", true)
  return NOTE_WARN + 68 + FOOT_H
end

local function refreshNotify()
  if not U.notifySoundCheck then return end
  call(U.notifySoundCheck, "SetChecked", A.NotifySoundOn())
  call(U.notifyPopupCheck, "SetChecked", A.NotifyPopupOn())
  call(U.notifyBadgeCheck, "SetChecked", A.NotifyBadgeOn())
  local muted, bg = A.SoundAllOff(), A.SoundBackgroundOff()
  call(U.notifyMuted, "SetText", muted and L("게임 소리가 꺼져 있어 알림음이 들리지 않습니다(Sound_EnableAllSound=0). 게임 옵션의 소리 설정에서 켜세요.") or "")
  call(U.notifyBg, "SetText", (bg and not muted) and L("게임 창이 활성 상태가 아니면(다른 창을 보고 있으면) 소리가 나지 않습니다(Sound_EnableSoundWhenGameIsInBackground=0). 게임 옵션의 소리 설정에서 배경 소리 재생을 켜면 들립니다.") or "")
end

---------------------------------------------------------------------------
local TAB_FALLBACK_H = 120

-- 라이선스 탭: 연결 함수가 오류를 내도 설정 창 전체를 못 만들지 않게 전용 상자(host)에 만들고, 오류면 상자를 숨기고 보고한 뒤 안내 한 줄만 보인다
local function buildLicense(body)
  local host = makeFrame("Frame", nil, body, {})
  call(host, "SetPoint", "TOPLEFT", body, "TOPLEFT", 0, 0)
  call(host, "SetSize", PW, TAB_FALLBACK_H)
  local ok, ret = pcall(A.BuildLicenseTab, host)
  if ok and type(ret) == "number" and ret == ret and ret > 0 then
    call(host, "SetSize", PW, ret)
    return ret
  end
  if not ok then A.ReportError(ret) end
  call(host, "Hide")
  U.licBody, U.licRows = nil, nil   -- 반쯤 만들어졌어도 새로고침이 건드리지 않게
  local t = makeText(body, FONT_SMALL, "dim")
  call(t, "SetPoint", "TOPLEFT", body, "TOPLEFT", 12, -10)
  call(t, "SetText", L("라이선스 목록을 불러오지 못했습니다. NOTICE.md 에서 확인하세요."))
  return TAB_FALLBACK_H
end

-- 정보 탭: 연결 함수 U[name](parent)를 전용 상자(host)에 만든다. 함수가 없거나 오류면 상자를 숨기고(오류는 보고) 안내 한 줄만 보인다.
-- 연결 함수는 내용 높이(닫기 줄 제외)를 돌려준다(상한 PERSONA_MAX_H).
local function buildHooked(body, name, fallbackText)
  local host = makeFrame("Frame", nil, body, {})
  call(host, "SetPoint", "TOPLEFT", body, "TOPLEFT", 0, 0)
  call(host, "SetSize", PW, PERSONA_MAX_H)
  if type(U[name]) == "function" then
    local ok, ret = pcall(U[name], host)
    if ok and type(ret) == "number" and ret == ret and ret > 0 then
      local h = math.min(ret, PERSONA_MAX_H)
      call(host, "SetSize", PW, h)
      return h + FOOT_H
    end
    if not ok then A.ReportError(ret) end
  end
  call(host, "Hide")
  U.infoRows = nil   -- 반쯤 만들어졌어도 새로고침이 건드리지 않게
  local t = makeText(body, FONT_SMALL, "dim")
  call(t, "SetPoint", "TOPLEFT", body, "TOPLEFT", 12, -10)
  call(t, "SetText", L(fallbackText))
  return TAB_FALLBACK_H
end

local function buildInfo(body) return buildHooked(body, "buildInfoTab", N("정보를 불러오지 못했습니다. README.md 에서 확인하세요.")) end

---------------------------------------------------------------------------
-- 탭 목록 (순서 = 화면 순서). build(body) -> 본문 높이(닫기 줄 포함), refresh()
---------------------------------------------------------------------------
local TAB_SPECS = {
  { id = "basic", label = N("기본"), build = buildBasic, refresh = refreshBasic },
  { id = "persona", label = N("페르소나"), build = buildPersona, refresh = refreshPersona },
  { id = "integrations", label = N("연동"), build = buildIntegrations, refresh = refreshIntegrations },
  { id = "notify", label = N("알림"), build = buildNotify, refresh = refreshNotify },
  { id = "memory", label = N("기억"), build = function(body) return A.BuildMemoryTab(body) end, refresh = function() A.RefreshMemory() end },
  { id = "license", label = N("라이선스"), build = buildLicense, refresh = function() A.RefreshLicense() end },
  { id = "info", label = N("정보"), build = buildInfo, refresh = function() if type(U.refreshInfoTab) == "function" then U.refreshInfoTab() end end },
}

-- 슬래시 인자(한글 이름, 영문 id) -> 탭 id. 모르면 nil
local TAB_ALIAS = { ["기본"] = "basic", basic = "basic", ["페르소나"] = "persona", persona = "persona",
  ["연동"] = "integrations", integrations = "integrations", ["기억"] = "memory", memory = "memory",
  ["라이선스"] = "license", ["라이센스"] = "license", license = "license", licenses = "license",
  ["정보"] = "info", info = "info",
  ["알림"] = "notify", notify = "notify", alerts = "notify", sound = "notify",
  general = "basic", addons = "integrations", about = "info" }   -- 영어 탭 이름(General, Addons, About)도 받는다
function A.SettingsTabId(s)
  return TAB_ALIAS[string.lower(tostring(s or ""))]
end

local function tabById(id)
  for _, t in ipairs(U.setTabs or {}) do if t.id == id then return t end end
  return nil
end

-- 탭을 고른다: 본문 하나만 보이고, 선택한 탭 버튼은 대괄호와 강조색 줄로 표시, 창 높이는 그 탭 본문에 맞춘다
function A.SelectSettingsTab(id)
  local p = U.settings
  if not p then return false end
  local tab = tabById(id) or U.setTabs[1]
  for _, t in ipairs(U.setTabs) do
    show(t.body, t == tab)
    K.setBtnText(t.btn, t == tab and ("[" .. L(t.label) .. "]") or L(t.label))
  end
  U.setTab = tab.id
  call(U.setTabMark, "ClearAllPoints")
  call(U.setTabMark, "SetPoint", "TOPLEFT", p, "TOPLEFT", 12 + (tab.index - 1) * (TAB_BTN_W + TAB_GAP), -(TAB_TOP + TAB_BTN_H + 1))
  show(U.setTabMark, true)
  U.setH = TAB_H + tab.h
  call(p, "SetSize", PW, U.setH)
  pcall(tab.refresh)
  return true
end

function A.BuildSettings()
  if U.settings then return U.settings end
  if not U.frame or not A.Integrations then return nil end
  A.EnsureShield()
  local p = makeFrame("Frame", A.GName("SettingsPanel"), U.frame, { "BackdropTemplate" }, "overlay")
  if not p then return nil end
  U.settings = p
  backdrop(p, "panelBg", "border")
  call(p, "EnableMouse", true)
  call(p, "SetScript", "OnShow", function()
    A.EndRename()
    call(U.confirm, "Hide")
    show(U.memShield, true)
    call(U.input, "ClearFocus")
    A.SelectSettingsTab("basic")   -- 닫았다 열면 기본 탭(ToggleSettings 가 탭을 지정하면 바로 뒤에 그 탭으로 옮긴다)
    A.ReapplyZ()
  end)
  call(p, "SetScript", "OnHide", function()
    show(U.memShield, false)
    if type(A.BadgeCheckSeen) == "function" then A.BadgeCheckSeen() end   -- 설정 창이 가렸던 대화가 다시 보임 (Core/Notify.lua)
  end)
  local usf = A.G("UISpecialFrames")
  if type(usf) == "table" then pcall(table.insert, usf, A.GName("SettingsPanel")) end   -- ESC 로 닫힘
  U.setW = PW
  U.setTabs = {}
  for i, spec in ipairs(TAB_SPECS) do
    local tab = { id = spec.id, label = spec.label, index = i, refresh = spec.refresh }
    tab.btn = makeButton(p, A.GName("SettingsTab_") .. spec.id, L(spec.label), TAB_BTN_W, TAB_BTN_H)
    call(tab.btn, "SetPoint", "TOPLEFT", p, "TOPLEFT", 12 + (i - 1) * (TAB_BTN_W + TAB_GAP), -TAB_TOP)
    call(tab.btn, "SetScript", "OnClick", function() A.SelectSettingsTab(spec.id) end)
    tab.body = makeFrame("Frame", A.GName("SettingsTab_") .. spec.id .. "_Body", p, {})
    call(tab.body, "SetPoint", "TOPLEFT", p, "TOPLEFT", 0, -TAB_H)
    tab.h = spec.build(tab.body) or TAB_FALLBACK_H
    call(tab.body, "SetSize", PW, tab.h)
    call(tab.body, "Hide")
    U.setTabs[i] = tab
  end
  U.setTabMark = makeFrame("Frame", nil, p, { "BackdropTemplate" })   -- 선택한 탭 아래 강조색 줄
  call(U.setTabMark, "SetSize", TAB_BTN_W, 3)
  backdrop(U.setTabMark, "accent", "accent")
  -- 닫기 버튼은 탭 본문의 어떤 자식(층 +2 이상)보다도 위에 둔다: 본문 위젯이 닫기 줄 자리를 덮어도 눌리게(탭마다 위젯이 달라 같은 층이면 가려질 수 있다)
  U.setClose = makeButton(p, A.GName("SettingsClose"), L("닫기"), 70, 24, "overlay", A.SETTINGS_CLOSE_OFFSET)
  call(U.setClose, "SetPoint", "BOTTOMRIGHT", p, "BOTTOMRIGHT", -12, 10)
  call(U.setClose, "SetScript", "OnClick", function() call(U.settings, "Hide") end)
  call(p, "SetPoint", "TOPRIGHT", U.frame, "TOPRIGHT", -PAD, -HEADER_H)
  A.SelectSettingsTab("basic")
  call(p, "Hide")
  A.Layout()
  return p
end

-- 상태는 화면을 열 때와 토글할 때 갱신한다(모든 탭)
function A.RefreshSettings()
  if not U.settings then return end
  for _, t in ipairs(U.setTabs or {}) do pcall(t.refresh) end
end

-- /wask theme|테마|종족색 [auto|공통|종족]: 값이 없으면 상태와 사용법. 공통 = 이 캐릭터 진영의 공통(off 도 받지만 안내하지 않는다)
function A.ThemeSlash(arg)
  local T = A.Theme
  if arg == nil or arg == "" then
    local ids = {}
    for _, ch in ipairs(T.Choices()) do
      if ch.id ~= "auto" then ids[#ids + 1] = ch.id end
    end
    A.Print(L("테마 - %s | 사용법: /wask theme auto%s (한글 이름도 가능, 이 캐릭터의 진영에서 고를 수 있는 것만)", T.StatusText(), (#ids > 0 and (" | " .. table.concat(ids, ", ")) or "")))
    return
  end
  local id = T.ParseChoice(arg)
  if not id then A.Print(L("알 수 없는 값입니다: %s (auto, 공통, 이 진영의 종족 키 또는 한글 이름)", arg)); return end
  local ok, why = T.SetSetting(id)
  if not ok then
    if why == "nofaction" then A.Print(L("진영을 확인한 뒤 고를 수 있습니다."))
    elseif why == "faction" then A.Print(T.BASE[id] and L("이 캐릭터의 진영에서는 고를 수 없는 선택입니다.") or L("이 캐릭터의 진영에서는 고를 수 없는 종족입니다."))
    else A.Print(L("알 수 없는 값입니다: %s", arg)) end
    return
  end
  A.Print(L("테마 - %s", T.StatusText()))
end

-- 설정 창 토글. tab(탭 id)을 주면 그 탭으로 연다: 닫혀 있으면 그 탭으로 열고, 다른 탭이 열려 있으면 그 탭으로 옮기고, 같은 탭이면 닫는다
function A.ToggleSettings(tab)
  if U.ghost then return end   -- 고스트 중에는 본문이 마우스를 받지 않으므로 열지 않는다
  local f = A.BuildWindow()
  if not f then return end
  local _, winShown = call(f, "IsShown")
  local p = A.BuildSettings()
  if not p then return end
  if not winShown then
    -- 창이 숨겨져 있었으면 창만 열고 설정도 연다(설정이 열린 채 창이 닫혔어도 토글로 닫지 않는다)
    call(f, "Show")
    if type(A.OnboardFirstOpen) == "function" then A.OnboardFirstOpen() end   -- 설정으로 창이 처음 열려도 수동으로 처음 여는 것이다(Toggle 과 같다)
  else
    local ok, sh = call(p, "IsShown")
    if ok and sh then
      if tab and U.setTab ~= tab then A.SelectSettingsTab(tab); return end
      call(p, "Hide")
      return
    end
  end
  call(p, "Show")
  A.SelectSettingsTab(tab or "basic")   -- 창만 다시 열린 경우처럼 OnShow 가 안 불려도 탭을 정한다
  A.RefreshSettings()
end

-- /wask lang|언어 [auto|ko|en]: 값이 없으면 상태와 사용법. 바뀌면 다시 불러온 뒤 적용된다(설정 > 기본의 버튼, 또는 /reload)
function A.LangSlash(arg)
  arg = string.lower(tostring(arg or ""))
  if arg == "" then
    A.Print(L("언어 - %s | 사용법: /wask lang auto(와우 로케일) | ko | en", A.LangStatusText()))
    return
  end
  local map = { auto = "auto", ["자동"] = "auto", ko = "ko", ["한국어"] = "ko", en = "en", english = "en", ["영어"] = "en" }
  local id = map[arg]
  if not id then A.Print(L("알 수 없는 값입니다: %s (auto, ko, en)", arg)); return end
  A.ChooseLang(id)
  A.Print(L("언어 - %s", A.LangStatusText()))
  if A.LangReloadPending() then A.Print(L("다시 불러오면 적용됩니다. 설정 > 기본의 '지금 다시 불러오기' 버튼 또는 /reload")) end
end

-- /wask 글꼴 [game|wask]: 값이 없으면 상태와 사용법
function A.FontSlash(arg)
  if arg == nil or arg == "" then
    A.Print(L("글꼴 - %s | 사용법: /wask 글꼴 game(게임 공통 글꼴, 기본) | wask(와스크 글꼴)", K.fontStatusText()))
    return
  end
  local v = K.parseFontChoice(arg)
  if not v then A.Print(L("알 수 없는 값입니다: %s (game 또는 wask)", arg)); return end
  K.setFontSetting(v)
  A.Print(L("글꼴 - %s", K.fontStatusText()))
end
