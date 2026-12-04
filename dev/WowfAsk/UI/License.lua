-- WowfAsk UI/License: 설정 창의 라이선스 탭 본문(읽기 전용 목록). 공용 도구(call, makeFrame, 색 표 등)는 UI/Kit.lua 가 A.ui.kit 으로 내놓는다.
-- 항목은 Core/LicenseData.lua(생성 파일, A.LICENSES)에서 온다: 이름, 쓰는 곳, 라이선스, 조건 한 줄, 출처, 마우스를 올리면 자세한 설명과 전문 위치(AddOns 폴더 안 경로와 저장소 경로를 나눠 적는다).
-- 한 번에 LIC_ROWS 개를 보이고 마우스 휠(한 항목씩)이나 이전/다음 버튼(한 쪽씩)으로 넘긴다. 게임 안에서는 URL 을 누를 수 없어 출처는 읽기 전용 입력칸에 넣는다(눌러서 Ctrl+C).
-- 설정 창이 만든 본문 프레임(body)에 채워 넣고 필요한 높이(닫기 줄 포함)를 돌려준다. 가림막, ESC, 닫기 버튼은 설정 창이 맡는다.
local A = WowfAsk
local U = A.ui
local K = U.kit
local call, makeText, makeFrame, backdrop, makeButton, setEnabled, show = K.call, K.makeText, K.makeFrame, K.backdrop, K.makeButton, K.setEnabled, K.show
local FONT, FONT_SMALL, C = K.FONT, K.FONT_SMALL, K.C

local PW = 540                       -- 설정 창 폭(Settings.lua 와 같음)
local ROW_W = PW - 24                -- 목록 항목 폭
local LIC_ROWS, ROW_PITCH, ROW_H = 4, 76, 74
local NOTE_Y, LIST_Y = 8, 44         -- 안내문(두 줄) 위치, 목록 시작
local FOOT_NOTE_Y = LIST_Y + LIC_ROWS * ROW_PITCH + 4   -- 목록 아래 한 줄
local FOOT_H = 36                    -- 닫기 버튼 줄(페이지 버튼과 위치 글자도 여기에 들어간다)
local LIC_H = FOOT_NOTE_Y + 16 + 4 + FOOT_H
local SRC_X, SRC_W = 44, ROW_W - 44 - 8   -- 출처 입력칸

local function entries() return type(A.LICENSES) == "table" and A.LICENSES or {} end

local function maxOffset() return math.max(0, #entries() - LIC_ROWS) end

-- 읽기 전용 입력칸: 글자를 고쳐도 되돌린다(복사는 된다). 눌러서 포커스를 받으면 전체 선택
local function lockEdit(eb)
  call(eb, "SetAutoFocus", false)
  call(eb, "SetMaxLetters", 200)
  K.setFont(eb, FONT_SMALL, "ChatFontNormal")
  call(eb, "SetScript", "OnTextChanged", function(self, user)
    if user and not self.waBusy and self.waText then
      self.waBusy = true
      call(self, "SetText", self.waText)
      self.waBusy = false
      call(self, "HighlightText")
    end
  end)
  call(eb, "SetScript", "OnEditFocusGained", function(self) call(self, "HighlightText") end)
  call(eb, "SetScript", "OnEscapePressed", function(self) call(self, "ClearFocus") end)
  call(eb, "SetScript", "OnEnterPressed", function(self) call(self, "ClearFocus") end)
end

local function setSrc(eb, s)
  eb.waText = s
  eb.waBusy = true
  call(eb, "SetText", s)
  eb.waBusy = false
  call(eb, "SetCursorPosition", 0)
end

local function showTip(row)
  local e = row.waEntry
  local g = A.G("GameTooltip")
  if not e or not g then return end
  call(g, "SetOwner", row, "ANCHOR_TOP")
  call(g, "SetText", e.name)
  call(g, "AddLine", e.tip, 1, 1, 1, true)
  -- 전문 위치: 설치한 AddOns 폴더 안의 파일과 저장소에만 있는 파일을 구분해 적는다(저장소 경로는 게임 폴더에 없다)
  if #e.files > 0 then call(g, "AddLine", "전문 위치(AddOns 폴더 안): " .. table.concat(e.files, ", "), 0.5, 0.8, 1, true) end
  local repo = (#e.repo > 0) and table.concat(e.repo, ", ") or ((#e.files == 0) and "NOTICE.md" or nil)
  if repo then call(g, "AddLine", "전문 위치(저장소 경로, 게임 폴더에는 없음): " .. repo, 0.5, 0.8, 1, true) end
  call(g, "Show")
end

function A.LicenseScroll(d)
  U.licOffset = math.max(0, math.min((U.licOffset or 0) + d, maxOffset()))
  A.RefreshLicense()
end

function A.BuildLicenseTab(body)
  if U.licBody then return U.licH end
  if not body then return nil end
  U.licBody = body
  U.licOffset = 0
  U.licH = LIC_H
  local wheel = function(_, delta) A.LicenseScroll(-(delta or 0)) end
  call(body, "EnableMouseWheel", true)
  call(body, "SetScript", "OnMouseWheel", wheel)
  local note = makeText(body, FONT_SMALL, "dim")
  call(note, "SetPoint", "TOPLEFT", body, "TOPLEFT", 12, -NOTE_Y)
  call(note, "SetWidth", ROW_W)
  call(note, "SetWordWrap", true)
  call(note, "SetText", A.LICENSE_NOTE or "")
  U.licRows = {}
  for i = 1, LIC_ROWS do
    local row = makeFrame("Button", nil, body, { "BackdropTemplate" })
    call(row, "SetSize", ROW_W, ROW_H)
    call(row, "SetPoint", "TOPLEFT", body, "TOPLEFT", 12, -(LIST_Y + (i - 1) * ROW_PITCH))
    backdrop(row, "panelBg", "border")
    call(row, "EnableMouse", true)
    call(row, "EnableMouseWheel", true)
    call(row, "SetScript", "OnMouseWheel", wheel)
    call(row, "SetScript", "OnEnter", function(self) showTip(self) end)
    call(row, "SetScript", "OnLeave", function() call(A.G("GameTooltip"), "Hide") end)
    local r = { frame = row }
    r.name = makeText(row, FONT, "text")
    call(r.name, "SetPoint", "TOPLEFT", row, "TOPLEFT", 8, -4)
    call(r.name, "SetWidth", 300)
    call(r.name, "SetWordWrap", false)
    r.lic = makeText(row, FONT_SMALL, "text")
    call(r.lic, "SetPoint", "TOPRIGHT", row, "TOPRIGHT", -8, -6)
    call(r.lic, "SetWidth", 190)
    call(r.lic, "SetJustifyH", "RIGHT")
    call(r.lic, "SetWordWrap", false)
    r.use = makeText(row, FONT_SMALL, "dim")
    call(r.use, "SetPoint", "TOPLEFT", row, "TOPLEFT", 8, -26)
    call(r.use, "SetWidth", ROW_W - 16)
    call(r.use, "SetWordWrap", false)
    r.cond = makeText(row, FONT_SMALL, "text")
    call(r.cond, "SetPoint", "TOPLEFT", row, "TOPLEFT", 8, -43)
    call(r.cond, "SetWidth", ROW_W - 16)
    call(r.cond, "SetWordWrap", false)
    r.srcLabel = makeText(row, FONT_SMALL, "dim")
    call(r.srcLabel, "SetPoint", "TOPLEFT", row, "TOPLEFT", 8, -58)
    call(r.srcLabel, "SetText", "출처")
    r.src = makeFrame("EditBox", nil, row, { "InputBoxTemplate", "BackdropTemplate" })
    call(r.src, "SetSize", SRC_W, 18)
    call(r.src, "SetPoint", "TOPLEFT", row, "TOPLEFT", SRC_X, -54)
    lockEdit(r.src)
    U.licRows[i] = r
  end
  local fn = makeText(body, FONT_SMALL, "dim")
  call(fn, "SetPoint", "TOPLEFT", body, "TOPLEFT", 12, -FOOT_NOTE_Y)
  call(fn, "SetWidth", ROW_W)
  call(fn, "SetWordWrap", false)
  call(fn, "SetText", A.LICENSE_FOOTER or "")
  -- 페이지 버튼과 위치(닫기 줄 왼쪽)
  U.licPrev = makeButton(body, "WowfAskLicensePrev", "이전", 60, 24)
  call(U.licPrev, "SetPoint", "BOTTOMLEFT", body, "BOTTOMLEFT", 12, 10)
  call(U.licPrev, "SetScript", "OnClick", function() A.LicenseScroll(-LIC_ROWS) end)
  U.licNext = makeButton(body, "WowfAskLicenseNext", "다음", 60, 24)
  call(U.licNext, "SetPoint", "BOTTOMLEFT", body, "BOTTOMLEFT", 78, 10)
  call(U.licNext, "SetScript", "OnClick", function() A.LicenseScroll(LIC_ROWS) end)
  U.licPos = makeText(body, FONT_SMALL, "dim")
  call(U.licPos, "SetPoint", "BOTTOMLEFT", body, "BOTTOMLEFT", 150, 15)
  call(U.licPos, "SetWidth", 120)
  call(U.licPos, "SetWordWrap", false)
  return LIC_H
end

function A.RefreshLicense()
  if not U.licBody then return end
  local list = entries()
  U.licOffset = math.max(0, math.min(U.licOffset or 0, maxOffset()))
  local first = U.licOffset
  for i, r in ipairs(U.licRows) do
    local e = list[first + i]
    r.frame.waEntry = e
    if e then
      call(r.name, "SetText", e.name)
      call(r.lic, "SetText", e.license)
      call(r.use, "SetText", e.use)
      call(r.cond, "SetText", e.cond)
      local c = e.check and C.warn or C.text   -- 확인이 필요한 항목은 색과 함께 문구('확인 필요')로도 알린다
      call(r.cond, "SetTextColor", c[1], c[2], c[3])
      setSrc(r.src, e.src)
    end
    show(r.frame, e ~= nil)
  end
  setEnabled(U.licPrev, first > 0)
  setEnabled(U.licNext, first < maxOffset())
  local last = math.min(first + LIC_ROWS, #list)
  call(U.licPos, "SetText", (#list > 0) and (string.format("%d-%d / %d", first + 1, last, #list)) or "0 / 0")
end
