-- WowfAsk UI: 말풍선 채팅 창(계약 12절), 실행 아이콘(11.2). 모든 위젯 호출은 pcall + 시크릿 필터.
-- 위젯 근거(계약 10절): BackdropTemplate + Interface\Buttons\WHITE8X8, UIPanelButtonTemplate, InputBoxTemplate,
-- UICheckButtonTemplate, UIPanelCloseButton. 레이아웃은 창 크기에서 직접 계산한 고정 좌표(겹침 없음).
local A = WowfAsk
local S = A.state

A.ui = { bubbles = {} }
local U = A.ui

-- 크기 / 글꼴 (계약 11.2: 기본 860x720, 최소 640x520, 최대 화면 90%, 글꼴 한 단계 크게; UI 스케일 0.70 감안)
A.WIN_W, A.WIN_H, A.MIN_W, A.MIN_H = 860, 720, 640, 520
local FONT, FONT_TITLE, FONT_SMALL = 16, 18, 13
local WHITE = "Interface\\Buttons\\WHITE8X8"
-- 브랜드 아이콘 텍스처(경로 상수는 이 한 곳, 확장자 없음). 64x64 wask-icon.tga, 큰 것은 wask-icon-128.tga
A.BRAND_ICON = "Interface\\AddOns\\WowfAsk\\Media\\wask-icon"
local HEADER_H = 64
local SHIELD_TOP = 33   -- 기억 패널 가림막의 위쪽 끝: 제목 줄(1 + 30)과 닫기 X(UIPanelCloseButton 기본 32px) 아래
local PAD = 12
A.THR_PW, A.THR_GAP, A.THR_TAB_W = 160, 16, 12   -- 좌측 대화 목록 패널 폭, 대화 영역과의 간격(접기 탭이 들어간다), 접기 탭 폭 (24.4)
-- 하단 줄 y (창 아래에서)
local Y_STATUS, Y_OPT, Y_INPUT, Y_CHIPS, Y_PREVIEW = 10, 40, 72, 108, 142
local ROW_STATUS, ROW_OPT, ROW_INPUT, ROW_CHIPS, ROW_PREVIEW = 24, 26, 28, 28, 44

-- 색 토큰
local C = {
  bg = { 0.05, 0.05, 0.07, 0.94 }, border = { 0.55, 0.45, 0.2, 1 }, bar = { 0.18, 0.14, 0.06, 1 },
  chatBg = { 0.08, 0.08, 0.1, 1 }, chatBorder = { 0.25, 0.25, 0.28, 1 },
  user = { 0.11, 0.24, 0.45, 1 }, userBorder = { 0.3, 0.5, 0.85, 1 },
  bot = { 0.17, 0.17, 0.19, 1 }, botBorder = { 0.36, 0.36, 0.4, 1 },
  err = { 0.22, 0.09, 0.09, 1 }, errBorder = { 0.85, 0.25, 0.25, 1 },
  text = { 1, 1, 1 }, dim = { 0.72, 0.72, 0.75 }, warn = { 1, 0.82, 0.2 }, salvage = { 1, 0.66, 0.35 }, link = { 0.45, 0.72, 1 }, hot = { 1, 0.5, 0.15 },
}

local function call(obj, method, ...)
  if obj == nil then return false end
  local okm, f = pcall(function() return obj[method] end)
  if not okm or type(f) ~= "function" then return false end
  return A.Filter(pcall(f, obj, ...))   -- 반환값 시크릿 필터
end
A.UICall = call

local function has(obj, method)
  local ok, f = pcall(function() return rawget(obj, method) or obj[method] end)
  return ok and type(f) == "function"
end

local function fontPath()
  local s = A.G("STANDARD_TEXT_FONT")
  if type(s) == "string" and s ~= "" then return s end
  return "Fonts\\2002.TTF"
end

local function setFont(fs, size)
  local ok, ret = call(fs, "SetFont", fontPath(), size or FONT, "")
  if not ok or ret == false then call(fs, "SetFontObject", "GameFontHighlight") end
end

local function makeText(parent, size, color)
  local ok, fs = call(parent, "CreateFontString", nil, "OVERLAY")
  if not ok or not fs then return nil end
  setFont(fs, size)
  call(fs, "SetJustifyH", "LEFT")
  if color then call(fs, "SetTextColor", color[1], color[2], color[3]) end
  return fs
end

-- 층 적용 (Core/Core.lua A.Z): layer 를 주면 그 층, 안 주면 부모 층의 offset+1 을 물려받는다.
local function zApply(f, parent, layer, offset)
  if layer then A.ApplyZ(f, layer, offset); return end
  local ok, tag = pcall(function() return parent and parent.waZ end)
  if ok and type(tag) == "table" then A.ApplyZ(f, tag.layer, (tag.offset or 0) + 1) end
end

-- 모든 UI 프레임은 여기서 만든다 (생성 직후 층 적용: 동적으로 생기는 말풍선/칩/링크 포함)
local function makeFrame(ftype, name, parent, templates, layer, offset)
  for _, tpl in ipairs(templates or {}) do
    local ok, f = A.CallG("CreateFrame", ftype, name, parent, tpl)
    if ok and f then zApply(f, parent, layer, offset); return f, tpl end
  end
  local ok, f = A.CallG("CreateFrame", ftype, name, parent)
  if ok and f then zApply(f, parent, layer, offset); return f, nil end
  return nil
end

local function backdrop(f, bg, border)
  call(f, "SetBackdrop", { bgFile = WHITE, edgeFile = WHITE, edgeSize = 1, insets = { left = 1, right = 1, top = 1, bottom = 1 } })
  if bg then call(f, "SetBackdropColor", bg[1], bg[2], bg[3], bg[4] or 1) end
  if border then call(f, "SetBackdropBorderColor", border[1], border[2], border[3], border[4] or 1) end
end

local function makeButton(parent, name, text, w, h, layer, offset)
  local b, tpl = makeFrame("Button", name, parent, { "UIPanelButtonTemplate" }, layer, offset)
  if not b then return nil end
  call(b, "SetSize", w, h)
  if tpl then
    call(b, "SetText", text)
  else
    local fs = makeText(b, FONT_SMALL)
    if fs then call(fs, "SetPoint", "CENTER", b, "CENTER", 0, 0); call(fs, "SetText", text); b.waLabel = fs end
  end
  return b
end

-- 글자 링크(취소, 다시 시도)
local function makeLink(parent, text, onClick)
  local b = makeFrame("Button", nil, parent, {})
  if not b then return nil end
  local fs = makeText(b, FONT_SMALL, C.link)
  call(fs, "SetPoint", "LEFT", b, "LEFT", 0, 0)
  call(fs, "SetText", text)
  b.waLabel = fs
  call(b, "SetSize", 90, 18)
  call(b, "SetScript", "OnClick", onClick)
  return b
end

local function setEnabled(b, on)
  if not b then return end
  if on then call(b, "Enable") else call(b, "Disable") end
end

local function show(o, on) if o then if on then call(o, "Show") else call(o, "Hide") end end end

local function num(ok, v) if ok and type(v) == "number" and v == v then return v end return nil end

---------------------------------------------------------------------------
-- 창 크기
---------------------------------------------------------------------------
function A.MaxSize()
  local p = A.G("UIParent")
  local w = num(call(p, "GetWidth")) or 1600
  local h = num(call(p, "GetHeight")) or 1000
  return math.floor(w * 0.9), math.floor(h * 0.9)
end

function A.ClampSize(w, h)
  local mw, mh = A.MaxSize()
  w = math.max(A.MIN_W, math.min(w or A.WIN_W, math.max(mw, A.MIN_W)))
  h = math.max(A.MIN_H, math.min(h or A.WIN_H, math.max(mh, A.MIN_H)))
  return math.floor(w + 0.5), math.floor(h + 0.5)
end

function A.SavedSize()
  local s = A.DB().size
  if type(s) == "table" and type(s.w) == "number" and type(s.h) == "number" then return A.ClampSize(s.w, s.h) end
  return A.ClampSize(A.WIN_W, A.WIN_H)
end

---------------------------------------------------------------------------
-- 창 생성
---------------------------------------------------------------------------
function A.BuildWindow()
  if U.frame then return U.frame end
  local parent = A.G("UIParent")
  local f, tpl = makeFrame("Frame", "WowfAskFrame", parent, { "BackdropTemplate" }, "window")
  if not f then return nil end
  U.frame, U.template = f, tpl
  U.w, U.h = A.SavedSize()
  call(f, "SetSize", U.w, U.h)
  call(f, "SetPoint", "CENTER", parent, "CENTER", 0, 0)
  call(f, "SetClampedToScreen", true)
  call(f, "SetMovable", true)
  call(f, "SetResizable", true)
  local mw, mh = A.MaxSize()
  if has(f, "SetResizeBounds") then call(f, "SetResizeBounds", A.MIN_W, A.MIN_H, mw, mh)
  else call(f, "SetMinResize", A.MIN_W, A.MIN_H); call(f, "SetMaxResize", mw, mh) end
  call(f, "EnableMouse", true)
  call(f, "RegisterForDrag", "LeftButton")
  call(f, "SetScript", "OnDragStart", function(self) call(self, "StartMoving") end)
  call(f, "SetScript", "OnDragStop", function(self) call(self, "StopMovingOrSizing") end)
  call(f, "SetScript", "OnSizeChanged", function() A.OnResized() end)
  backdrop(f, C.bg, C.border)
  call(f, "Hide")
  local usf = A.G("UISpecialFrames")
  if type(usf) == "table" then pcall(table.insert, usf, "WowfAskFrame") end

  -- 1. 헤더
  local bar = makeFrame("Frame", nil, f, { "BackdropTemplate" }, "header")
  if bar then
    call(bar, "SetPoint", "TOPLEFT", f, "TOPLEFT", 1, -1)
    call(bar, "SetPoint", "TOPRIGHT", f, "TOPRIGHT", -1, -1)
    call(bar, "SetHeight", 30)
    call(bar, "SetBackdrop", { bgFile = WHITE })
    call(bar, "SetBackdropColor", C.bar[1], C.bar[2], C.bar[3], 1)
    call(bar, "EnableMouse", true)
    call(bar, "RegisterForDrag", "LeftButton")
    call(bar, "SetScript", "OnDragStart", function() call(f, "StartMoving") end)
    call(bar, "SetScript", "OnDragStop", function() call(f, "StopMovingOrSizing") end)
    U.titleBar = bar
  end
  -- 제목 줄 왼쪽 24px 로고 (텍스처가 없으면 숨김)
  local okl, logo = call(bar or f, "CreateTexture", nil, "ARTWORK")
  if okl and logo then
    call(logo, "SetSize", 24, 24)
    call(logo, "SetPoint", "TOPLEFT", f, "TOPLEFT", PAD, -4)
    local okt, res = call(logo, "SetTexture", A.BRAND_ICON)
    if okt and res == false then call(logo, "Hide") end
    U.logo = logo
  end
  U.title = makeText(bar or f, FONT_TITLE)
  call(U.title, "SetPoint", "TOPLEFT", f, "TOPLEFT", PAD + 2 + 24 + 4, -7)
  call(U.title, "SetText", "와스크")
  -- 부제 (24.4): 작은 글씨 Wow Ask
  U.subtitle = makeText(bar or f, FONT_SMALL, C.dim)
  call(U.subtitle, "SetPoint", "BOTTOMLEFT", U.title, "BOTTOMRIGHT", 6, 1)
  call(U.subtitle, "SetText", "Wow Ask")
  U.closeX = makeFrame("Button", "WowfAskCloseX", bar or f, { "UIPanelCloseButton" }, "header", 1)
  call(U.closeX, "SetPoint", "TOPRIGHT", f, "TOPRIGHT", 0, 0)
  call(U.closeX, "SetScript", "OnClick", function() call(U.frame, "Hide") end)
  -- 대화 스레드 (24.4): 목록 접기 탭(패널 옆, 창 직속; 목록 패널은 대화 영역 옆에서 만든다)
  A.BuildThreadBar(f)
  -- 기억 버튼 (계약 17.6)
  U.memBtn = makeButton(bar or f, "WowfAskMemoryButton", "기억", 60, 22, "header", 1)
  call(U.memBtn, "SetPoint", "TOPRIGHT", f, "TOPRIGHT", -36, -4)
  call(U.memBtn, "SetScript", "OnClick", function() A.ToggleMemory() end)
  -- 투명 모드(내부 이름 ghost) 켜기/해제: 제목 줄 버튼은 고스트 중에도 마우스가 켜져 있어 같은 버튼으로 해제한다
  U.ghostBtn = makeButton(bar or f, "WowfAskGhostButton", "투명 모드", 84, 22, "header", 1)
  call(U.ghostBtn, "SetPoint", "TOPRIGHT", f, "TOPRIGHT", -36 - 60 - 4, -4)
  call(U.ghostBtn, "SetScript", "OnClick", function() A.ToggleGhost() end)   -- 켜진 동안 라벨은 '투명 해제'
  call(U.ghostBtn, "SetScript", "OnEnter", function(self)
    local tt = A.G("GameTooltip")
    if tt then
      call(tt, "SetOwner", self, "ANCHOR_BOTTOM")
      if U.ghost then
        call(tt, "SetText", "투명 모드 해제")
      else
        call(tt, "SetText", "창을 반투명하게 하고 클릭이 창을 통과합니다. 이동하며 글을 읽을 때 쓰세요.")
        call(tt, "AddLine", "해제: 이 버튼(제목 줄) 또는 /wfa ghost", 0.5, 0.8, 1)
      end
      call(tt, "Show")
    end
  end)
  call(U.ghostBtn, "SetScript", "OnLeave", function() call(A.G("GameTooltip"), "Hide") end)
  U.char = makeText(f, FONT_SMALL, C.dim)
  call(U.char, "SetPoint", "TOPLEFT", f, "TOPLEFT", PAD + 2, -40)

  -- 2. 대화 영역 (스크롤)
  U.scroll = makeFrame("ScrollFrame", "WowfAskScroll", f, { "BackdropTemplate" }, "chat")
  backdrop(U.scroll, C.chatBg, C.chatBorder)
  U.content = makeFrame("Frame", "WowfAskScrollContent", U.scroll, {})
  call(U.scroll, "SetScrollChild", U.content)
  A.ApplyZ(U.content, "chat", 1)   -- SetScrollChild 가 level 을 바꿀 수 있어 다시 고정 (말풍선은 이 층의 +2)
  call(U.scroll, "EnableMouseWheel", true)
  call(U.scroll, "SetScript", "OnMouseWheel", function(_, delta) A.ScrollBy(-(delta or 0) * 48) end)
  U.scrollPos, U.maxScroll = 0, 0
  A.BuildThreadPanel(f)   -- 좌측 세로 대화 목록 (controls 층)
  -- 스크롤바 (직접 만든 얇은 트랙 + 썸, controls 층: 말풍선 위, 기억 패널/가림막 아래)
  A.BuildScrollBar(f)
  U.newBtn = makeButton(f, "WowfAskNewButton", "↓ 새 답변", 110, 22, "float")
  call(U.newBtn, "SetScript", "OnClick", function() A.ScrollToBottom() end)
  call(U.newBtn, "Hide")

  -- 3. 추천 질문 칩
  U.chips = {}
  U.chipOrder = {
    { key = "hunt", label = "추천 사냥터", w = 130, intent = "hunt" },
    { key = "growth", label = "다음 레벨 성장", w = 150, intent = "growth" },
    { key = "ex1", label = "지금 위치에서 할 퀘스트", w = 210, text = "지금 위치에서 할 퀘스트", example = true },
    { key = "ex2", label = "이 직업의 다음 목표", w = 190, text = "이 직업의 다음 목표", example = true },
  }
  for _, c in ipairs(U.chipOrder) do
    local b = makeButton(f, "WowfAskChip_" .. c.key, c.label, c.w, ROW_CHIPS, "controls")
    call(b, "SetScript", "OnClick", function() A.OnChip(c) end)
    U.chips[c.key] = b
  end

  -- 4. 입력 줄 + 옵션
  U.input = makeFrame("EditBox", "WowfAskInput", f, { "InputBoxTemplate", "BackdropTemplate" }, "controls")
  if U.input then
    call(U.input, "SetAutoFocus", false)
    call(U.input, "SetMaxLetters", A.TEXT_MAX_CHARS)
    local okf = call(U.input, "SetFont", fontPath(), FONT, "")
    if not okf then call(U.input, "SetFontObject", "ChatFontNormal") end
    call(U.input, "SetScript", "OnEnterPressed", function() A.OnSendClick() end)
    call(U.input, "SetScript", "OnEscapePressed", function(self) call(self, "ClearFocus") end)
    call(U.input, "SetScript", "OnTextChanged", function() A.RefreshSafe() end)
  end
  U.send = makeButton(f, "WowfAskSendButton", "전송", 90, ROW_INPUT, "controls")
  call(U.send, "SetScript", "OnClick", function() A.OnSendClick() end)
  U.count = makeText(f, FONT_SMALL, C.dim)

  U.check = makeFrame("CheckButton", "WowfAskMetaCheck", f, { "UICheckButtonTemplate" }, "controls")
  if U.check then
    call(U.check, "SetSize", 24, 24)
    call(U.check, "SetChecked", A.IncludeMeta())
    call(U.check, "SetScript", "OnClick", function(self)
      local ok, v = call(self, "GetChecked")
      A.DB().includeMeta = (ok and v) and true or false
      A.RefreshSafe()
    end)
  end
  U.checkLabel = makeText(f, FONT_SMALL)
  call(U.checkLabel, "SetText", "위치·상태 정보 포함")
  U.info = makeButton(f, "WowfAskInfoButton", "i", 26, 22, "controls")
  call(U.info, "SetScript", "OnClick", function()
    U.previewOpen = not U.previewOpen
    A.Layout()
    A.RefreshSafe()
  end)
  U.preview = makeText(f, FONT_SMALL, C.dim)
  call(U.preview, "SetWordWrap", true)
  call(U.preview, "SetJustifyV", "TOP")

  -- 5. 상태 줄
  U.slots = makeText(f, FONT_SMALL)
  U.notice = makeText(f, FONT_SMALL, C.link)
  U.recover = makeButton(f, "WowfAskRecoverButton", "리로드로 슬롯 복구", 176, ROW_STATUS, "alert")
  call(U.recover, "SetScript", "OnClick", function() A.OnRecoverClick() end)
  call(U.recover, "Hide")
  -- 크기 조절 손잡이 (하단 오른쪽)
  U.grip = makeFrame("Button", "WowfAskResizeGrip", f, { "BackdropTemplate" }, "grip")
  if U.grip then
    call(U.grip, "SetSize", 16, 16)
    call(U.grip, "SetPoint", "BOTTOMRIGHT", f, "BOTTOMRIGHT", -2, 2)
    call(U.grip, "SetBackdrop", { bgFile = WHITE })
    call(U.grip, "SetBackdropColor", 0.55, 0.45, 0.2, 0.8)
    call(U.grip, "EnableMouse", true)
    call(U.grip, "SetScript", "OnMouseDown", function() call(U.frame, "StartSizing", "BOTTOMRIGHT") end)
    call(U.grip, "SetScript", "OnMouseUp", function() call(U.frame, "StopMovingOrSizing"); A.OnResized() end)
  end

  call(f, "SetScript", "OnShow", function() A.ReapplyZ(); A.Layout(); A.RefreshSafe() end)
  call(f, "SetScript", "OnHide", function() if U.ghost then A.SetGhost(false, true) end end)   -- 닫으면(ESC 등) 고스트도 해제
  A.Layout()
  A.ScrollToBottom()   -- 복원된 대화는 맨 아래부터
  return f
end

---------------------------------------------------------------------------
-- 레이아웃 (창 크기 -> 모든 좌표)
---------------------------------------------------------------------------
-- 칩 4개는 항상 표시한다(대화 유무와 무관). 폭이 모자라면 다음 줄로 줄바꿈.
-- 반환: { {key, x, row}, ... }, 줄 수
local CHIP_GAP, CHIP_ROW_GAP = 8, 6
function A.ChipLayout(w)
  local out, row, cx = {}, 1, PAD
  for _, c in ipairs(U.chipOrder or {}) do
    if cx > PAD and cx + c.w > w - PAD then row = row + 1; cx = PAD end
    out[#out+1] = { key = c.key, x = cx, row = row }
    cx = cx + c.w + CHIP_GAP
  end
  return out, row
end

-- 칩 줄이 늘어난 만큼 위쪽(미리보기, 대화 영역)을 올린다
local function chipExtra(w)
  local _, rows = A.ChipLayout(w)
  return (rows - 1) * (ROW_CHIPS + CHIP_ROW_GAP), rows
end

function A.ChatRect()
  local w, h = U.w or A.WIN_W, U.h or A.WIN_H
  local extra = chipExtra(w)
  local bottom = Y_PREVIEW + extra + (U.previewOpen and (ROW_PREVIEW + 4) or 0)
  local x = PAD + (A.ThreadsCollapsed() and 0 or (A.THR_PW + A.THR_GAP))   -- 대화 목록이 접히면 전체 폭
  if U.ghost then   -- 투명 모드(읽기 전용): 목록·입력 영역을 숨기므로 제목 줄 아래 전부가 현재 대화 (접힘 저장값은 건드리지 않는다)
    x, bottom = PAD, PAD
  end
  return x, HEADER_H, w - PAD - x, h - HEADER_H - bottom - 6, bottom
end

function A.OnResized()
  local f = U.frame
  if not f then return end
  local w = num(call(f, "GetWidth")) or U.w
  local h = num(call(f, "GetHeight")) or U.h
  local cw, ch = A.ClampSize(w, h)
  if cw ~= w or ch ~= h then call(f, "SetSize", cw, ch) end
  if cw == U.w and ch == U.h then return end
  U.w, U.h = cw, ch
  A.DB().size = { w = cw, h = ch }
  A.Layout()
end

function A.Layout()
  local f = U.frame
  if not f then return end
  local w = U.w
  local x, top, cw, ch = A.ChatRect()
  U.chatW, U.chatH = cw, ch
  call(U.scroll, "ClearAllPoints")
  call(U.scroll, "SetPoint", "TOPLEFT", f, "TOPLEFT", x, -top)
  call(U.scroll, "SetSize", cw, ch)
  call(U.content, "SetWidth", cw)
  call(U.newBtn, "ClearAllPoints")
  call(U.newBtn, "SetPoint", "BOTTOMRIGHT", f, "TOPLEFT", x + cw - 8 - A.SB_RESERVE, -(top + ch - 8))
  call(U.sbTrack, "ClearAllPoints")
  call(U.sbTrack, "SetPoint", "TOPLEFT", f, "TOPLEFT", x + cw - A.SB_W - 3, -(top + 3))
  call(U.sbTrack, "SetSize", A.SB_W, math.max(10, ch - 6))
  call(U.char, "SetWidth", w - 2 * PAD - 140)
  -- 미리보기
  call(U.preview, "ClearAllPoints")
  local extra, rows = chipExtra(w)
  call(U.preview, "SetPoint", "BOTTOMLEFT", f, "BOTTOMLEFT", PAD, Y_PREVIEW + extra)
  call(U.preview, "SetSize", w - 2 * PAD, ROW_PREVIEW)
  show(U.preview, U.previewOpen and not U.ghost)
  -- 칩: 항상 4개, 줄바꿈 (1줄째가 위)
  U.chipRows = rows
  for _, pos in ipairs((A.ChipLayout(w))) do
    local b = U.chips[pos.key]
    call(b, "ClearAllPoints")
    call(b, "SetPoint", "BOTTOMLEFT", f, "BOTTOMLEFT", pos.x, Y_CHIPS + (rows - pos.row) * (ROW_CHIPS + CHIP_ROW_GAP))
    show(b, not U.ghost)
  end
  -- 입력 줄
  local countW, sendW = 70, 90
  local inputW = w - 2 * PAD - sendW - countW - 16 - 8
  call(U.input, "ClearAllPoints")
  call(U.input, "SetPoint", "BOTTOMLEFT", f, "BOTTOMLEFT", PAD + 8, Y_INPUT)   -- InputBoxTemplate 왼쪽 테두리 여백
  call(U.input, "SetSize", inputW, ROW_INPUT)
  call(U.send, "ClearAllPoints")
  call(U.send, "SetPoint", "BOTTOMLEFT", f, "BOTTOMLEFT", PAD + 8 + inputW + 8, Y_INPUT)
  call(U.count, "ClearAllPoints")
  call(U.count, "SetPoint", "BOTTOMLEFT", f, "BOTTOMLEFT", PAD + 8 + inputW + 8 + sendW + 8, Y_INPUT + 6)
  call(U.count, "SetWidth", countW)
  -- 옵션 줄
  call(U.check, "ClearAllPoints")
  call(U.check, "SetPoint", "BOTTOMLEFT", f, "BOTTOMLEFT", PAD, Y_OPT)
  call(U.checkLabel, "ClearAllPoints")
  call(U.checkLabel, "SetPoint", "BOTTOMLEFT", f, "BOTTOMLEFT", PAD + 28, Y_OPT + 5)
  call(U.checkLabel, "SetWidth", 170)
  call(U.info, "ClearAllPoints")
  call(U.info, "SetPoint", "BOTTOMLEFT", f, "BOTTOMLEFT", PAD + 28 + 176, Y_OPT + 2)
  -- 상태 줄
  call(U.slots, "ClearAllPoints")
  call(U.slots, "SetPoint", "BOTTOMLEFT", f, "BOTTOMLEFT", PAD, Y_STATUS + 5)
  call(U.slots, "SetWidth", 260)
  call(U.recover, "ClearAllPoints")
  call(U.recover, "SetPoint", "BOTTOMLEFT", f, "BOTTOMLEFT", PAD + 268, Y_STATUS)
  -- 알림: 복구 버튼이 보이면 그 오른쪽, 아니면 같은 자리
  U.noticeShift = (A.SlotsLeft() == 0)
  local nx = PAD + 268 + (U.noticeShift and 184 or 0)
  call(U.notice, "ClearAllPoints")
  call(U.notice, "SetPoint", "BOTTOMLEFT", f, "BOTTOMLEFT", nx, Y_STATUS + 5)
  call(U.notice, "SetSize", math.max(60, w - nx - PAD - 20), 16)
  -- 기억 패널 가림막: 제목 줄(기억/X) 아래 창 전체
  if U.memShield then
    call(U.memShield, "ClearAllPoints")
    call(U.memShield, "SetPoint", "TOPLEFT", f, "TOPLEFT", 1, -SHIELD_TOP)
    call(U.memShield, "SetSize", w - 2, U.h - SHIELD_TOP - 1)
  end
  A.LayoutThreadPanel()
  A.LayoutChat()
end

---------------------------------------------------------------------------
-- 말풍선
---------------------------------------------------------------------------
local BUBBLE_PAD, GAP, AVATAR = 10, 10, 26

local function roleColors(role)
  if role == "user" then return C.user, C.userBorder end
  if role == "error" then return C.err, C.errBorder end
  return C.bot, C.botBorder
end

local CONF_KO = { high = "높음", mid = "보통", low = "낮음" }

local function bubbleText(m)
  if m.role == "user" then return m.text or "" end
  if m.role == "bot" then
    A.renderLocalHit = false
    local t = A.RenderTokens(table.concat(m.lines or {}, "\n"), m.refs)   -- 참조 토큰 치환 (13.3)
    m.localHit = A.renderLocalHit   -- 로컬 DB 로 해석한 항목이 있으면 출처 줄 (19.4)
    return t
  end
  if m.role == "error" then return m.text or "오류" end
  return "생각하는 중"
end

local function metaText(m)
  if m.role ~= "bot" then return nil end
  local parts = {}
  if m.conf then parts[#parts+1] = "신뢰도 " .. (CONF_KO[m.conf] or tostring(m.conf)) end
  if type(m.src) == "string" and m.src ~= "" then parts[#parts+1] = m.src end
  if m.cached then parts[#parts+1] = "캐시" end
  if type(m.ms) == "number" then parts[#parts+1] = math.floor(m.ms / 1000 + 0.5) .. "초" end
  local line = table.concat(parts, " · ")
  if m.localHit and A.LocalSource() then line = line .. "\n" .. A.LocalSource() end
  if type(m.noted) == "string" and m.noted ~= "" then line = line .. "\n기억함: " .. m.noted end   -- 26 D5
  return line
end

local function createBubble(m)
  local b = { role = m.role }
  local fr = makeFrame("Frame", nil, U.content, { "BackdropTemplate" })
  if not fr then return nil end
  b.frame = fr
  local bg, bd = roleColors(m.role)
  backdrop(fr, bg, bd)
  b.body = makeText(fr, FONT, m.role == "user" and C.text or { 0.92, 0.92, 0.92 })
  call(b.body, "SetWordWrap", true)
  call(b.body, "SetSpacing", 3)   -- 긴 번호 목록 가독성 (16.1)
  call(b.body, "SetJustifyV", "TOP")
  if m.role == "bot" and type(m.label) == "string" then
    -- '빠른 답'(예전 레코드) / '자세히 확인한 결과' (작고 옅은 머리 라벨), '일부 확인된 사실만'(시간 초과 폴백, 주황)
    b.label = makeText(fr, FONT_SMALL, m.partialFacts and C.hot or (m.salvaged and C.salvage) or C.dim)
    call(b.label, "SetText", m.label)
  end
  if m.role == "bot" then
    b.meta = makeText(fr, FONT_SMALL, C.dim)
    if m.conf == "low" then
      b.warn = makeText(fr, FONT_SMALL, C.warn)
      call(b.warn, "SetText", "근거가 약합니다")
    end
  end
  if m.role ~= "user" then
    local av = makeFrame("Frame", nil, U.content, { "BackdropTemplate" })
    if av then
      call(av, "SetSize", AVATAR, AVATAR)
      backdrop(av, { 0.45, 0.35, 0.12, 1 }, C.border)
      local t = makeText(av, FONT_SMALL, C.text)
      call(t, "SetPoint", "CENTER", av, "CENTER", 0, 0)
      call(t, "SetText", "WF")
      b.avatar = av
    end
  end
  if m.role == "bot" or m.role == "pending" then   -- pending: 진행 말풍선의 확인된 사실 링크 (22)
    -- 본문 링크: 말풍선 프레임에서 하이퍼링크 이벤트를 받는다(갓존슨이 같은 빌드에서 Frame:SetHyperlinksEnabled +
    -- OnHyperlinkClick 사용). FontString 자체는 클릭을 받지 못한다.
    call(fr, "EnableMouse", true)
    call(fr, "SetHyperlinksEnabled", true)
    call(fr, "SetScript", "OnHyperlinkClick", function(_, link, _, button) A.OnBodyLink(m, link, button) end)
    call(fr, "SetScript", "OnHyperlinkEnter", function(self, link) A.OnBodyLinkEnter(self, m, link) end)
    call(fr, "SetScript", "OnHyperlinkLeave", function() call(A.G("GameTooltip"), "Hide") end)
  end
  if m.role == "bot" and type(m.refs) == "table" and #m.refs > 0 then
    b.chips = {}
    for _, r in ipairs(m.refs) do
      local c = A.MakeRefChip(r)
      if c then b.chips[#b.chips+1] = c end
    end
  end
  if m.role == "pending" then
    b.link = makeLink(U.content, "취소", function() A.Cancel() end)
  elseif m.role == "error" and type(m.retry) == "table" then
    local id = m.id
    b.link = makeLink(U.content, "다시 시도", function() A.Retry(id) end)
  end
  return b
end

local function destroyBubble(b)
  if not b then return end
  show(b.frame, false); show(b.avatar, false); show(b.link, false)
  for _, c in ipairs(b.chips or {}) do show(c, false) end
end

-- 참조 칩 (24x24 아이콘 버튼 + 툴팁, 13.3)
local CHIP = 24
A.SLOT_WARN = 24   -- 남은 슬롯 경고 기준. 1Q-N답(20.3) 중간 답 폴링이 질문당 슬롯을 더 써서 약 두 질문분으로 잡았다
function A.MakeRefChip(r)
  local c = makeFrame("Button", nil, U.content, { "BackdropTemplate" })
  if not c then return nil end
  c.waRef = r
  call(c, "SetSize", CHIP, CHIP)
  backdrop(c, { 0.1, 0.1, 0.12, 1 }, C.botBorder)
  local ok, tex = call(c, "CreateTexture", nil, "ARTWORK")
  if ok and tex then
    call(tex, "SetPoint", "TOPLEFT", c, "TOPLEFT", 2, -2)
    call(tex, "SetSize", CHIP - 4, CHIP - 4)
    c.waTex = tex
  end
  -- 아이콘을 못 얻었을 때 자리 유지용 종류 글자 (기/템/퀘)
  c.waLetter = makeText(c, FONT_SMALL, C.dim)
  call(c.waLetter, "SetPoint", "CENTER", c, "CENTER", 0, 0)
  if r.k == "i" and r.eq then   -- 장비: 아이콘 아래쪽에 작은 '착용' 글자
    c.waEq = makeText(c, 9, C.text)
    call(c.waEq, "SetPoint", "BOTTOM", c, "BOTTOM", 0, 1)
    call(c.waEq, "SetText", "착용")
  end
  A.UpdateRefChip(c)
  -- 왼쪽 = 기본 동작(퀘스트 보기 등), 오른쪽 또는 Shift+왼쪽 = 지도 (좌표가 있는 퀘스트)
  call(c, "RegisterForClicks", "LeftButtonUp", "RightButtonUp")
  call(c, "SetScript", "OnClick", function(_, button) A.OnRefActivate(r, button) end)
  call(c, "SetScript", "OnEnter", function(self) A.ShowRefTooltip(self, r) end)
  call(c, "SetScript", "OnLeave", function() call(A.G("GameTooltip"), "Hide") end)
  return c
end

-- 칩 아이콘 갱신 (늦게 도착한 아이콘 반영)
function A.UpdateRefChip(c)
  local r = c.waRef
  if not r then return end
  local icon = A.RefIcon(r)
  if icon then
    local ok, res = call(c.waTex, "SetTexture", icon)
    if ok and res == false then   -- 텍스처가 없으면(클라이언트가 false 반환) 폴백 아이콘
      icon = A.UNKNOWN_ICON
      call(c.waTex, "SetTexture", icon)
    end
    local tint = (r.k == "q") and select(2, A.QuestIconInfo(r.id)) or nil
    call(c.waTex, "SetVertexColor", tint and tint[1] or 1, tint and tint[2] or 1, tint and tint[3] or 1, 1)   -- 완료 퀘스트 초록
    show(c.waTex, true)
    call(c.waLetter, "SetText", "")   -- 종류별 아이콘이 서로 달라 글자 겹침은 쓰지 않는다
  else
    show(c.waTex, false)
    call(c.waLetter, "SetText", A.KIND_LETTER[r.k] or "?")
  end
  c.waIcon = icon
end

-- 본문 하이퍼링크 "wfa:<k>:<id>" -> ref (그 답의 refs 에서 찾고, 없으면 종류/ID 만)
function A.LinkRef(m, link)
  if type(link) ~= "string" or not A.Pub(link) then return nil end
  local k, id = string.match(link, "^wfa:([siqgm]):(%d+)$")
  if not k then return nil end
  id = tonumber(id)
  for _, r in ipairs((m and (m.refs or m.factrefs)) or {}) do if r.k == k and r.id == id then return r end end
  return { k = k, id = id }
end

function A.OnBodyLink(m, link, button)
  local r = A.LinkRef(m, link)
  if not r then return end
  if button and button ~= "LeftButton" and button ~= "RightButton" then return end
  A.OnRefActivate(r, button or "LeftButton")
end

local function shiftDown()
  local ok, v = A.CallG("IsShiftKeyDown")
  return ok and v == true
end

-- 칩/본문 링크 공통: 퀘스트에 좌표가 있으면 오른쪽 또는 Shift+왼쪽 = 지도, 그 밖은 기본 동작
function A.OnRefActivate(r, button)
  if r.k == "q" and r.map and r.x and r.y and (button == "RightButton" or shiftDown()) then
    if A.InCombat() then A.Notice("전투 중에는 사용할 수 없습니다"); return end
    return A.MapToRef(r)
  end
  if button == "RightButton" then return end
  A.OnRefChipClick(r)
end

-- 퀘스트 목표 위치 줄: "목표 위치: 지역 (x, y) · 출처"
function A.QuestTargetLine(r)
  if not (r.map and r.x and r.y) then return nil end
  local zone = A.MapName(r.map) or (r.zone and tostring(r.zone)) or ("지도 " .. r.map)
  local line = "목표 위치: " .. zone .. " (" .. string.format("%.1f", r.x) .. ", " .. string.format("%.1f", r.y) .. ")"
  if r.loc == "game" then line = line .. " · 출처: 게임 클라이언트"
  elseif r.loc == "local" and A.localSha7 then line = line .. " · 자료: QuestieDB@" .. A.localSha7
  elseif r.loc == "wowdb" then line = line .. " · 출처: wowdb" end
  return line
end

function A.OnBodyLinkEnter(owner, m, link)
  local r = A.LinkRef(m, link)
  if r then A.ShowRefTooltip(owner, r) end
end

-- 퀘스트 시작 NPC (로컬 DB q[id] = {name_ko, level, min_level, starter_kind, starter_id, ...}, kind 1 = NPC)
function A.QuestStarterRef(qid)
  local D = A.LocalDB and A.LocalDB()
  local row = D and type(D.q) == "table" and D.q[qid]
  if type(row) ~= "table" or row[4] ~= 1 or type(row[5]) ~= "number" then return nil end
  return { k = "g", id = math.floor(row[5]) }
end

function A.ShowRefTooltip(owner, r)
  local tt = A.G("GameTooltip")
  if not tt then return end
  call(tt, "SetOwner", owner, "ANCHOR_RIGHT")
  A.renderLocalHit = false
  -- 툴팁 머리: 칩·본문과 같은 종류별 아이콘
  local function head(text)
    local ic = (r.k == "q") and (A.QuestIconInfo(r.id)) or A.KIND_ICON[r.k]
    return ic and (A.InlineIcon(r, ic) .. text) or text
  end
  if r.k == "m" then
    local xy = (r.x and r.y) and (" (" .. string.format("%.1f", r.x) .. ", " .. string.format("%.1f", r.y) .. ")") or ""
    call(tt, "SetText", head((A.RefName(r) or "지도 지점") .. xy), 0.31, 0.85, 0.78)
    local zone = A.MapName(r.map)
    if zone then call(tt, "AddLine", zone, 1, 1, 1) end
    call(tt, "AddLine", "클릭: 지도에 표시", 0.5, 0.8, 1)
  elseif r.k == "g" then
    call(tt, "SetText", head(A.RefName(r) or ("NPC " .. r.id)), 1, 0.65, 0.3)
    local where = A.RefPlace(r)
    if where then call(tt, "AddLine", where, 1, 1, 1) end
    if A.Caps().wp or A.Caps().owm then call(tt, "AddLine", "클릭하면 지도에 표시합니다", 0.5, 0.8, 1)
    else call(tt, "AddLine", "이 클라이언트에서는 좌표만 표시합니다", 0.7, 0.7, 0.7) end
  elseif r.k == "s" then
    call(tt, "SetSpellByID", r.id)
  elseif r.k == "i" then
    -- 장비: 슬롯의 실제 아이템이 같으면 SetInventoryItem(마부·보석·내구도·세트 포함), 다르면 ID 툴팁으로 폴백
    local shown = false
    if r.eq and r.slot then
      local okI, cur = A.CallG("GetInventoryItemID", "player", r.slot)
      if okI and cur == r.id then
        shown = call(tt, "SetInventoryItem", "player", r.slot) and true or false
        if shown then call(tt, "AddLine", "착용 중", 0.4, 1, 0.4) end
      end
    end
    if not shown then
      local ok = call(tt, "SetItemByID", r.id)
      if not ok then call(tt, "SetHyperlink", "item:" .. r.id) end
      if r.bag then call(tt, "AddLine", "가방에 있음", 0.8, 0.8, 0.8) end
      -- Shift: 기본 UI 의 장비 비교(있을 때만)
      local okS, sh = A.CallG("IsShiftKeyDown")
      if okS and sh == true and type(A.G("GameTooltip_ShowCompareItem")) == "function" then
        A.CallG("GameTooltip_ShowCompareItem", tt)
      end
    end
  else
    local name = A.RefName(r) or ("퀘스트 " .. r.id)
    local inLog = A.QuestInLog(r.id)
    local done = (not inLog) and A.QuestDone(r.id)
    call(tt, "SetText", head(name .. (inLog and "" or (done and " (완료)" or " (진행 중 아님)"))), 1, 0.82, 0)
    if done then call(tt, "AddLine", "완료한 퀘스트", 0.4, 1, 0.4) end
    if r.lv then
      call(tt, "AddLine", "레벨 " .. r.lv .. (r.min and (" (최소 레벨 " .. r.min .. ")") or ""), 1, 1, 1)
    end
    local target = A.QuestTargetLine(r)
    if target then call(tt, "AddLine", target, 1, 1, 1) end
    if inLog then
      call(tt, "AddLine", "클릭: 퀘스트 보기 (로그 열기 + 추적)", 0.5, 0.8, 1)
      if target then call(tt, "AddLine", "오른쪽 클릭 또는 Shift+클릭: 목표 위치를 지도에 표시", 0.5, 0.8, 1) end
    elseif target then
      call(tt, "AddLine", "클릭: 목표 위치를 지도에 표시", 0.5, 0.8, 1)
    else
      local st = A.QuestStarterRef(r.id)
      local where = st and A.RefPlace(st)
      if st then
        call(tt, "AddLine", "시작: " .. (A.RefName(st) or ("NPC " .. st.id)) .. (where and (" (" .. where .. ")") or ""), 1, 1, 1)
        if where then call(tt, "AddLine", "클릭: 시작 위치를 지도에 표시", 0.5, 0.8, 1) end
      end
    end
  end
  if r.k == "s" or r.k == "i" then A.RefName(r) end   -- 로컬 해석 여부 판단용
  if A.renderLocalHit and A.LocalSource() then
    call(tt, "AddLine", A.LocalSource(), 0.6, 0.6, 0.6)   -- 출처 (19.4)

  end
  call(tt, "Show")
end

-- 상태 줄 알림 (지도 바로가기 결과 등)
function A.Notice(msg)
  U.noticeText = msg
  call(U.notice, "SetText", msg or "")
end

-- 완료한 퀘스트인가 (서버 완료 플래그, 팝업 불필요)
function A.QuestDone(id)
  local ok, v = A.CallP("C_QuestLog.IsQuestFlaggedCompleted", id)
  return ok and v == true
end

function A.QuestInLog(id)
  local ok, idx = A.CallP("C_QuestLog.GetLogIndexForQuestID", id)
  if ok and type(idx) == "number" and idx > 0 then return true end
  local ids = A.DB().questIds
  if type(ids) == "table" then for _, q in ipairs(ids) do if q == id then return true end end end
  return false
end

-- 참조 칩 클릭 (하드웨어 이벤트, 비전투일 때만). 월드맵은 사용자 클릭 때만 연다(자동 호출 금지).
-- 퀘스트 보기 (로그에 있는 퀘스트): 퀘스트 로그(지도 퀘스트 상세) 열기 + 추적. 비전투·사용자 클릭 때만.
-- QuestMapFrame_OpenToQuestDetails 는 블리자드 UI 함수라 애드온이 부르면 지도 프레임 오염(taint) 위험이 있다.
-- 그래서 전투 중에는 부르지 않고(보호 동작이 섞이는 상황 회피) pcall 로만 부른다. 없으면 SetSuperTrackedQuestID 폴백.
function A.OpenQuestView(r)
  local name = A.RefName(r) or tostring(r.id)
  local caps = A.Caps()
  local opened = false
  if caps.ql then
    local ok = A.CallG("QuestMapFrame_OpenToQuestDetails", r.id)
    opened = ok and true or false
  end
  local tracked = false
  if caps.sq then tracked = A.CallP("C_SuperTrack.SetSuperTrackedQuestID", r.id) and true or false end
  if opened then A.Notice("퀘스트 보기: " .. name)
  elseif tracked then A.Notice("퀘스트를 추적합니다: " .. name)
  else A.Notice("이 클라이언트에서는 퀘스트를 열 수 없습니다: " .. name) end
end

function A.OnRefChipClick(r)
  if r.k ~= "g" and r.k ~= "q" and r.k ~= "m" then return end   -- 기술/아이템은 툴팁(마우스 올림)만
  if A.InCombat() then A.Notice("전투 중에는 사용할 수 없습니다"); return end
  if r.k == "q" then
    if A.QuestInLog(r.id) then return A.OpenQuestView(r) end
    if r.map and r.x and r.y then return A.MapToRef(r) end   -- 진행 중 아님 + 목표 좌표: 지도
    local st = A.QuestStarterRef(r.id)
    if st and A.RefCoords(st) then return A.OnRefChipClick(st) end   -- 진행 중 아님: 시작 NPC 위치로 지도 바로가기
    A.Notice((A.QuestDone(r.id) and "완료한 퀘스트입니다: " or "진행 중이 아닌 퀘스트입니다: ") .. (A.RefName(r) or r.id))
    return
  end
  return A.MapToRef(r)
end

-- 지도 바로가기 (NPC, 좌표가 있는 퀘스트 공통): 웨이포인트 -> OpenWorldMap -> 좌표 출력
function A.MapToRef(r)
  local where = A.RefPlace(r) or ""
  local caps = A.Caps()
  local map, x, y = A.RefCoords(r)   -- refs 에 좌표가 없으면 로컬 n[id] (19.4)
  if caps.wp and map and x and y then
    local okp, point = A.CallP("UiMapPoint.CreateFromCoordinates", map, x / 100, y / 100)
    if okp and point ~= nil then
      local okw = A.CallP("C_Map.SetUserWaypoint", point)
      if okw then
        A.CallP("C_SuperTrack.SetSuperTrackedUserWaypoint", true)
        A.Notice("지도에 표시했습니다: " .. where)
        return
      end
    end
  end
  if caps.owm and map then
    local oko = A.CallG("OpenWorldMap", map)
    if oko then A.Notice("지도를 열었습니다: " .. where); return end
  end
  A.Print(where)
  A.Notice("좌표만 표시합니다: " .. where)
end

-- 비동기 이름 도착: 다시 그린다(맨 아래였으면 유지)
function A.OnChatRefsChanged()
  if not U.frame then return end
  local wasBottom = A.AtBottom()
  for _, b in pairs(U.bubbles) do
    for _, c in ipairs(b.chips or {}) do A.UpdateRefChip(c) end
  end
  A.Layout()
  if wasBottom then A.ScrollToBottom() end
end

local function textWidth(fs)
  local w = num(call(fs, "GetStringWidth"))
  return w or 0
end

-- 반환: 폭, 높이(링크 제외), 링크 높이, 재측정 필요
local function measureBubble(b, m, maxW)
  local inner = maxW - 2 * BUBBLE_PAD
  local text = bubbleText(m)
  if m.role == "pending" then text = A.PendingText(m) end
  call(b.body, "SetWidth", inner)
  call(b.body, "SetText", text)
  local want = textWidth(b.body)
  local meta = metaText(m)
  if b.meta then
    call(b.meta, "SetWidth", inner)
    call(b.meta, "SetText", meta or "")
    want = math.max(want, textWidth(b.meta))
  end
  if b.warn then want = math.max(want, textWidth(b.warn)) end
  if b.label then want = math.max(want, textWidth(b.label)) end
  if b.chips then want = math.max(want, #b.chips * (CHIP + 4)) end
  local innerW = math.max(60, math.min(math.ceil(want) + 2, inner))
  if m.role ~= "user" then innerW = math.max(innerW, math.min(inner, 220)) end
  call(b.body, "SetWidth", innerW)
  local bh = num(call(b.body, "GetStringHeight"))
  local redo = false
  if not bh or bh <= 0 then
    redo = true
    local lines = 1
    for _ in string.gmatch(text, "\n") do lines = lines + 1 end
    bh = lines * (FONT + 4)
  end
  local top = BUBBLE_PAD
  if b.label then
    call(b.label, "ClearAllPoints")
    call(b.label, "SetPoint", "TOPLEFT", b.frame, "TOPLEFT", BUBBLE_PAD, -BUBBLE_PAD)
    call(b.label, "SetWidth", innerW)
    top = top + FONT_SMALL + 6
  end
  local h = top + bh
  call(b.body, "ClearAllPoints")
  call(b.body, "SetPoint", "TOPLEFT", b.frame, "TOPLEFT", BUBBLE_PAD, -top)
  b.bodyH = bh
  if b.meta then
    call(b.meta, "SetWidth", innerW)
    local mh = num(call(b.meta, "GetStringHeight"))
    if not mh or mh <= 0 then mh = FONT_SMALL + 4; redo = true end
    call(b.meta, "ClearAllPoints")
    call(b.meta, "SetPoint", "TOPLEFT", b.frame, "TOPLEFT", BUBBLE_PAD, -(h + 4))
    h = h + 4 + mh
  end
  if b.warn then
    call(b.warn, "SetWidth", innerW)
    call(b.warn, "ClearAllPoints")
    call(b.warn, "SetPoint", "TOPLEFT", b.frame, "TOPLEFT", BUBBLE_PAD, -(h + 2))
    h = h + 2 + FONT_SMALL + 4
  end
  h = h + BUBBLE_PAD
  return innerW + 2 * BUBBLE_PAD, h, (b.link and 20 or 0) + ((b.chips and #b.chips > 0) and (CHIP + 6) or 0), redo
end

-- 진행 말풍선 (22): 끝난 단계 체크는 텍스처(갓존슨이 같은 빌드에서 인라인으로 쓰는 UI-CheckBox-Check), 사실 출처 표기
A.CHECK_ICON = "|TInterface\\Buttons\\UI-CheckBox-Check:14:14:0:0|t"
A.FACT_SRC = { ["local"] = "자료: 로컬 DB", wowdb = "자료: wowdb", game = "자료: 게임", web = "자료: 웹", state = "자료: 저장된 내 정보",
               wiki = "자료: 위키" }

-- 진행 말풍선의 factrefs 칩을 레코드 갱신에 맞춘다(같은 말풍선 제자리)
function A.SyncProgressChips(b, m)
  local key = {}
  for _, r in ipairs(m.factrefs or {}) do key[#key+1] = r.k .. r.id end
  key = table.concat(key, ",")
  if b.chipsKey == key then return end
  for _, c in ipairs(b.chips or {}) do show(c, false) end
  b.chips = nil
  if #(m.factrefs or {}) > 0 then
    b.chips = {}
    for _, r in ipairs(m.factrefs) do
      local c = A.MakeRefChip(r)
      if c then b.chips[#b.chips+1] = c end
    end
  end
  b.chipsKey = key
end

function A.PendingText(m)
  local t0 = (m and m.t0) or A.Now()
  local el = math.max(0, A.Now() - t0)
  local dots = string.rep(".", (math.floor(el / 0.4 + 0.001) % 3) + 1)
  local head = "생각하는 중"
  if m and m.progress and m.progress.label then head = m.progress.label end   -- 22.2 현재 단계 라벨
  local s = head .. dots .. "  " .. math.floor(el) .. "초"
  if m and m.waitDeep then s = "자세한 답 확인 중" .. dots .. "  " .. math.floor(el) .. "초" end   -- 20.3
  -- 25.4: 멈춤 후보(stall) / 하트비트 끊김은 주황으로 강조 (이 말풍선의 질의일 때만)
  if m and S.q and S.q.pendingId == m.id and type(A.QueryStageText) == "function" then
    local st, hot = A.QueryStageText(S.q)
    if st and hot then s = s .. "\n|cffff8020" .. st .. "|r" end
  end
  if m and m.steps then
    for _, st in ipairs(m.steps) do s = s .. "\n" .. A.CHECK_ICON .. " " .. st end   -- 끝난 단계 (텍스처 체크)
  end
  if m and m.facts then
    for _, f in ipairs(m.facts) do
      local src = A.FACT_SRC[f.src or ""] or (f.src and ("자료: " .. f.src)) or nil
      s = s .. "\n|cff9d9d9d확인됨|r " .. A.RenderTokens(f.text, m.factrefs) .. (src and (" |cff9d9d9d(" .. src .. ")|r") or "")
    end
  end
  if S.q and (S.q.rpcCalls or 0) > 0 then s = s .. " · 게임 API 호출 중 (" .. S.q.rpcCalls .. "건)" end
  return s
end

-- 게임 API 호출 진행 (18.5): 상태 줄과 조회 중 말풍선
function A.OnRpcProgress()
  local n = S.q and S.q.rpcCalls or A.rpcCount or 0
  A.Notice("게임 API 호출 중 (" .. n .. "건)")
  A.UpdatePending()
end

-- 조회 중 말풍선 글자만 갱신(전체 재배치 없음)
function A.UpdatePending()
  for _, m in ipairs(A.chat) do
    if m.role == "pending" then
      local b = U.bubbles[m.id]
      if b then call(b.body, "SetText", A.PendingText(m)) end
    end
  end
end

function A.LayoutChat()
  if not U.content then return end
  local cw, ch = U.chatW or 0, U.chatH or 0
  local cwb = cw - A.SB_RESERVE   -- 오른쪽 스크롤바 자리는 말풍선이 쓰지 않는다
  local maxW = math.floor((cwb - AVATAR - 16) * 0.78)
  -- 생성/정리
  local alive = {}
  for _, m in ipairs(A.chat) do
    local b = U.bubbles[m.id]
    if b and b.role ~= m.role then destroyBubble(b); b = nil end
    if not b then b = createBubble(m); U.bubbles[m.id] = b end
    alive[m.id] = true
  end
  for id, b in pairs(U.bubbles) do
    -- 다른 대화의 메시지면 숨겨 두었다가 그 대화로 돌아올 때 다시 쓴다(24.4). 지워진 메시지만 버린다.
    if not alive[id] then
      destroyBubble(b)
      if not (A.msgTid and A.msgTid[id]) then U.bubbles[id] = nil end
    end
  end
  -- 배치
  local y = GAP
  local redo = false
  U.layout = {}
  for _, m in ipairs(A.chat) do
    local b = U.bubbles[m.id]
    if b and b.frame then
      if m.role == "pending" then A.SyncProgressChips(b, m) end
      local bw, bh, lh, r = measureBubble(b, m, maxW)
      redo = redo or r
      local x
      if m.role == "user" then x = cwb - bw - 8 else x = 8 + AVATAR + 6 end
      call(b.frame, "ClearAllPoints")
      call(b.frame, "SetPoint", "TOPLEFT", U.content, "TOPLEFT", x, -y)
      call(b.frame, "SetSize", bw, bh)
      show(b.frame, true)
      if b.avatar then
        call(b.avatar, "ClearAllPoints")
        call(b.avatar, "SetPoint", "TOPLEFT", U.content, "TOPLEFT", 8, -y)
        show(b.avatar, true)
      end
      if b.chips then
        for i, c in ipairs(b.chips) do
          call(c, "ClearAllPoints")
          call(c, "SetPoint", "TOPLEFT", U.content, "TOPLEFT", x + (i - 1) * (CHIP + 4), -(y + bh + 4))
          show(c, true)
        end
      end
      if b.link then
        call(b.link, "ClearAllPoints")
        local chipsH = (b.chips and #b.chips > 0) and (CHIP + 6) or 0   -- 칩 줄 아래에 링크
        call(b.link, "SetPoint", "TOPLEFT", U.content, "TOPLEFT", x + 4, -(y + bh + 2 + chipsH))
        show(b.link, true)
      end
      U.layout[#U.layout+1] = { id = m.id, role = m.role, x = x, y = y, w = bw, h = bh + lh }
      y = y + bh + lh + GAP
    end
  end
  U.contentH = y
  call(U.content, "SetSize", cw, math.max(y, ch))
  U.maxScroll = math.max(0, y - ch)
  if U.scrollPos > U.maxScroll then A.ScrollTo(U.maxScroll) end
  A.UpdateScrollBar()
  A.GhostSweep()   -- 고스트 중 새로 생긴 프레임도 마우스를 끈다
  -- GetStringHeight 가 아직 0 이면 다음 프레임에 재측정 (최대 3회)
  if redo and (U.remeasure or 0) < 3 then
    U.remeasure = (U.remeasure or 0) + 1
    A.After(0, function() A.LayoutChat() end)
  elseif not redo then
    U.remeasure = 0
  end
end

---------------------------------------------------------------------------
-- 스크롤바: 내용이 보이는 영역보다 길 때만 표시. 썸 높이 = 트랙 × 보이는 높이 / 내용 높이, 위치 = 스크롤 비율.
-- 썸 드래그, 트랙 클릭(한 화면씩), 휠(트랙/썸에서도) 지원. UIPanelScrollFrameTemplate 은 스크롤 프레임 자체를
-- 바꿔야 해서(갓존슨은 그 템플릿의 ScrollBar 를 씀) 기존 수동 스크롤과 층 규칙을 유지하려고 직접 만들었다.
---------------------------------------------------------------------------
A.SB_W = 8
A.SB_RESERVE = A.SB_W + 6
A.SB_MIN_THUMB = 24

local function cursorY(frame)
  local ok, _, y = A.CallG("GetCursorPosition")
  if not ok or type(y) ~= "number" then return nil end
  local oks, sc = call(frame, "GetEffectiveScale")
  if oks and type(sc) == "number" and sc > 0 then y = y / sc end
  return y
end

function A.BuildScrollBar(f)
  local tr = makeFrame("Button", "WowfAskScrollTrack", f, { "BackdropTemplate" }, "controls", 0)
  if not tr then return end
  U.sbTrack = tr
  call(tr, "SetBackdrop", { bgFile = WHITE })
  call(tr, "SetBackdropColor", 0.2, 0.2, 0.23, 0.6)
  call(tr, "EnableMouse", true)
  call(tr, "EnableMouseWheel", true)
  call(tr, "SetScript", "OnMouseWheel", function(_, delta) A.ScrollBy(-(delta or 0) * 48) end)
  -- 트랙 클릭: 커서가 썸 위면 한 화면 위로, 아래면 한 화면 아래로
  call(tr, "SetScript", "OnMouseDown", function(self)
    local cy = cursorY(self)
    local okt, topY = call(self, "GetTop")
    local dir = 1
    if cy and okt and type(topY) == "number" then
      local thumbMid = topY - (U.sbThumbY or 0) - (U.sbThumbH or 0) / 2
      dir = (cy > thumbMid) and -1 or 1
    end
    A.ScrollBy(dir * (U.chatH or 100))
  end)
  local th = makeFrame("Button", "WowfAskScrollThumb", tr, { "BackdropTemplate" })
  U.sbThumb = th
  call(th, "SetBackdrop", { bgFile = WHITE })
  call(th, "SetBackdropColor", 0.7, 0.6, 0.35, 0.9)
  call(th, "SetWidth", A.SB_W)
  call(th, "EnableMouse", true)
  call(th, "EnableMouseWheel", true)
  call(th, "SetScript", "OnMouseWheel", function(_, delta) A.ScrollBy(-(delta or 0) * 48) end)
  call(th, "SetScript", "OnMouseDown", function(self)
    local cy = cursorY(self)
    if not cy then return end
    U.sbDrag = { y0 = cy, pos0 = U.scrollPos or 0 }
    call(self, "SetScript", "OnUpdate", function(me)
      local d = U.sbDrag
      local y = cursorY(me)
      if not d or not y then return end
      local room = (U.sbTrackH or 1) - (U.sbThumbH or 0)
      if room <= 0 then return end
      A.ScrollTo(d.pos0 + (d.y0 - y) * (U.maxScroll or 0) / room)
    end)
  end)
  call(th, "SetScript", "OnMouseUp", function(self)
    U.sbDrag = nil
    call(self, "SetScript", "OnUpdate", nil)
  end)
  call(tr, "Hide")
end

function A.UpdateScrollBar()
  local tr, th = U.sbTrack, U.sbThumb
  if not tr or not th then return end
  local ch, total, maxS = U.chatH or 0, U.contentH or 0, U.maxScroll or 0
  if maxS <= 0 or total <= 0 then
    show(tr, false)
    return
  end
  local trackH = math.max(10, ch - 6)
  local thumbH = math.max(A.SB_MIN_THUMB, math.floor(trackH * ch / total))
  if thumbH > trackH then thumbH = trackH end
  local y = math.floor((trackH - thumbH) * (U.scrollPos or 0) / maxS + 0.5)
  U.sbTrackH, U.sbThumbH, U.sbThumbY = trackH, thumbH, y
  call(th, "SetHeight", thumbH)
  call(th, "ClearAllPoints")
  call(th, "SetPoint", "TOPLEFT", tr, "TOPLEFT", 0, -y)
  show(tr, true)
end

function A.ScrollTo(v)
  v = math.max(0, math.min(v or 0, U.maxScroll or 0))
  U.scrollPos = v
  call(U.scroll, "SetVerticalScroll", v)
  A.UpdateScrollBar()
  if v >= (U.maxScroll or 0) - 4 then show(U.newBtn, false) end
end

function A.ScrollBy(d) A.ScrollTo((U.scrollPos or 0) + d) end

function A.ScrollToBottom()
  A.ScrollTo(U.maxScroll or 0)
  show(U.newBtn, false)
end

function A.AtBottom() return (U.scrollPos or 0) >= (U.maxScroll or 0) - 4 end

-- 대화 변경 알림 (Chat/Chat.lua). 맨 아래에 있었거나 내가 보낸 말이면 자동 스크롤, 아니면 '새 답변' 버튼.
function A.OnChatChanged(msg)
  if not U.frame then return end
  local wasBottom = A.AtBottom()
  A.Layout()
  if msg == nil then A.ScrollToBottom(); return end
  if wasBottom or msg.role == "user" or msg.role == "pending" then
    A.ScrollToBottom()
  elseif msg.role == "bot" or msg.role == "error" then
    show(U.newBtn, true)
  end
end

---------------------------------------------------------------------------
-- 실행 아이콘 (계약 11.2: 좌측 기본, 36x36 이상, 툴팁, 위치 저장 pos2, 옛 위치는 한 번만 이전)
---------------------------------------------------------------------------
A.LAUNCHER_DEFAULT = { point = "LEFT", relPoint = "LEFT", x = 12, y = 120 }

function A.BuildLauncher()
  if U.launcher then return U.launcher end
  local parent = A.G("UIParent")
  local b = makeFrame("Button", "WowfAskLauncher", parent, { "BackdropTemplate" }, "launcher")
  if not b then return nil end
  U.launcher = b
  call(b, "SetSize", 40, 40)
  -- 아이콘 텍스처가 곧 버튼 모양. 텍스처를 못 읽으면(파일 목록 캐시 등) 글자 WA 와 테두리로 폴백
  local t = makeText(b, FONT, { 1, 0.85, 0.4 })
  call(t, "SetPoint", "CENTER", b, "CENTER", 0, 0)
  call(t, "SetText", "WA")
  b.waLabel = t
  local oki, icon = call(b, "CreateTexture", nil, "ARTWORK")
  if oki and icon then
    call(icon, "SetAllPoints", b)
    local okt, res = call(icon, "SetTexture", A.BRAND_ICON)
    if okt and res ~= false then call(t, "SetText", "") else backdrop(b, { 0.12, 0.1, 0.05, 0.95 }, C.border); call(icon, "Hide") end
    b.waIcon = icon
  else
    backdrop(b, { 0.12, 0.1, 0.05, 0.95 }, C.border)
  end
  call(b, "SetClampedToScreen", true)
  call(b, "SetMovable", true)
  call(b, "EnableMouse", true)
  call(b, "RegisterForDrag", "LeftButton")
  call(b, "SetScript", "OnDragStart", function(self) call(self, "StartMoving") end)
  call(b, "SetScript", "OnDragStop", function(self)
    call(self, "StopMovingOrSizing")
    A.SaveLauncherPos()
  end)
  call(b, "RegisterForClicks", "LeftButtonUp", "RightButtonUp")
  -- 왼쪽: 창 열기/닫기 (고스트 중에는 고스트 해제), 오른쪽: 고스트 토글
  call(b, "SetScript", "OnClick", function(_, button)
    if button == "RightButton" then A.ToggleGhost()
    elseif U.ghost then A.SetGhost(false)
    else A.Toggle() end
  end)
  call(b, "SetScript", "OnEnter", function(self)
    local tt = A.G("GameTooltip")
    if tt then
      call(tt, "SetOwner", self, "ANCHOR_RIGHT")
      call(tt, "SetText", "와스크 Wow Ask (/wask)")
      call(tt, "AddLine", U.ghost and "클릭: 투명 모드 해제" or "오른쪽 클릭: 투명 모드 (반투명, 클릭 통과)", 0.5, 0.8, 1)
      call(tt, "Show")
    end
  end)
  call(b, "SetScript", "OnLeave", function() call(A.G("GameTooltip"), "Hide") end)
  A.PlaceLauncher()
  call(b, "Show")
  return b
end

function A.LauncherPos()
  local db = A.DB()
  if type(db.pos2) ~= "table" then
    -- 옛 위치(우측, db.pos)는 한 번만 기본 위치로 이전
    if db.pos ~= nil then db.posMigrated = true end
    db.pos = nil
    local d = A.LAUNCHER_DEFAULT
    db.pos2 = { point = d.point, relPoint = d.relPoint, x = d.x, y = d.y }
  end
  return db.pos2
end

function A.PlaceLauncher()
  local b = U.launcher
  if not b then return end
  local parent = A.G("UIParent")
  local pos = A.LauncherPos()
  call(b, "ClearAllPoints")
  if type(pos.point) == "string" and type(pos.x) == "number" and type(pos.y) == "number" then
    call(b, "SetPoint", pos.point, parent, pos.relPoint or pos.point, pos.x, pos.y)
  else
    local d = A.LAUNCHER_DEFAULT
    call(b, "SetPoint", d.point, parent, d.relPoint, d.x, d.y)
  end
end

function A.SaveLauncherPos()
  local b = U.launcher
  if not b then return end
  local ok, point, _, relPoint, x, y = call(b, "GetPoint", 1)
  if ok and type(point) == "string" and type(x) == "number" and type(y) == "number" then
    A.DB().pos2 = { point = point, relPoint = relPoint or point, x = math.floor(x + 0.5), y = math.floor(y + 0.5) }
  end
end

---------------------------------------------------------------------------
-- 표시 갱신
---------------------------------------------------------------------------
function A.InCombat()
  local ok, v = A.CallG("InCombatLockdown")
  return ok and v == true
end

local function locationText()
  local ok1, z = A.CallG("GetRealZoneText")
  local ok2, sz = A.CallG("GetSubZoneText")
  z = (ok1 and type(z) == "string" and z ~= "") and z or nil
  sz = (ok2 and type(sz) == "string" and sz ~= "") and sz or nil
  if z and sz then return z .. "/" .. sz end
  return z or sz
end

function A.InputText()
  if not U.input then return "" end
  local ok, t = call(U.input, "GetText")
  if ok and type(t) == "string" then return t end
  return ""
end

function A.Refresh()
  local f = U.frame
  if not f then return end
  local who = A.PlayerDisplay()
  local loc = locationText()
  call(U.char, "SetText", loc and (who .. " · " .. loc) or who)
  local left = A.SlotsLeft()
  local st = "슬롯 남음 " .. left .. "/" .. A.SLOT_COUNT
  if left == 0 then st = st .. " (/reload 필요)" elseif left <= A.SLOT_WARN then st = st .. " (부족)" end
  call(U.slots, "SetText", st)
  if left <= A.SLOT_WARN then call(U.slots, "SetTextColor", C.hot[1], C.hot[2], C.hot[3])
  else call(U.slots, "SetTextColor", C.dim[1], C.dim[2], C.dim[3]) end
  local can = (not S.busy) and left > 0
  for _, c in ipairs(U.chipOrder or {}) do setEnabled(U.chips[c.key], can) end
  local text = A.InputText()
  setEnabled(U.send, can and A.CleanText(text) ~= "")
  call(U.count, "SetText", A.Utf8Len(text) .. "/" .. A.TEXT_MAX_CHARS)
  call(U.check, "SetChecked", A.IncludeMeta())
  show(U.recover, left == 0 and not S.busy and not U.ghost)
  A.RefreshMemory()
  A.RefreshThreads()
  if (left == 0) ~= (U.noticeShift and true or false) then A.Layout() end   -- 복구 버튼이 생기거나 사라질 때만
  setEnabled(U.recover, not A.InCombat())
  -- 전송 미리보기 (조회 중이면 실제로 보낸 내용)
  if U.previewOpen then
    local pv, pt
    if S.busy and S.sentPreview then pv, pt = S.sentPreview, S.sentText
    else
      local intent = (A.CleanText(text) ~= "") and "ask" or "hunt"
      local okp, info = pcall(A.PreviewQuery, intent, text)
      if okp and info then pv, pt = A.PreviewText(info), info.text else pv = "전송: (미리보기 오류)" end
    end
    call(U.preview, "SetText", (pv or "") .. (pt and ("\n질문: " .. pt) or ""))
  end
end

---------------------------------------------------------------------------
-- 기억 패널 (계약 17.6): 카테고리 체크박스, 마지막 전송 시각, 지금 모두 보내기, 안내
---------------------------------------------------------------------------
local MEM_ROW = 24
local MEM_THREAD_H = 66   -- 대화 기억/대화 구분 전송 줄 + 안내 두 줄
function A.BuildMemory()
  if U.mem then return U.mem end
  if not U.frame or not A.STATE_CATS then return nil end
  -- 가림막: 패널이 열린 동안 아래 대화/칩/입력이 마우스·휠을 받지 않게 덮는다 (반투명)
  A.EnsureShield()
  -- 자식은 모두 makeFrame 으로 만들어 overlay 층 +1 이상을 물려받는다
  local p = makeFrame("Frame", "WowfAskMemoryPanel", U.frame, { "BackdropTemplate" }, "overlay")
  if not p then return nil end
  U.mem = p
  backdrop(p, { 0.06, 0.06, 0.08, 1 }, C.border)   -- 불투명: 아래 말풍선이 비치지 않게
  call(p, "EnableMouse", true)
  call(p, "SetScript", "OnShow", function()
    A.EndRename()
    show(U.memShield, true)
    call(U.input, "ClearFocus")
    A.ReapplyZ()
  end)
  call(p, "SetScript", "OnHide", function() show(U.memShield, false) end)
  local usf = A.G("UISpecialFrames")
  if type(usf) == "table" then pcall(table.insert, usf, "WowfAskMemoryPanel") end   -- ESC 로 닫힘
  local half = math.ceil(#A.STATE_CATS / 2)
  local pw, ph = 540, 96 + half * MEM_ROW + 44 + MEM_THREAD_H
  U.memW, U.memH = pw, ph
  call(p, "SetSize", pw, ph)
  call(p, "SetPoint", "TOPRIGHT", U.frame, "TOPRIGHT", -PAD, -HEADER_H)
  local t = makeText(p, FONT)
  call(t, "SetPoint", "TOPLEFT", p, "TOPLEFT", 12, -10)
  call(t, "SetText", "기억할 정보")
  local note = makeText(p, FONT_SMALL, C.dim)
  call(note, "SetPoint", "TOPLEFT", p, "TOPLEFT", 12, -34)
  call(note, "SetWidth", pw - 24)
  call(note, "SetWordWrap", true)
  call(note, "SetText", "선택한 정보만 이 PC의 백엔드에 저장되어 AI 답변에 쓰입니다.\n비행 경로는 비행 관리인에게 말을 걸면 갱신됩니다.")
  U.memRows = {}
  for i, c in ipairs(A.STATE_CATS) do
    local col = (i <= half) and 0 or 1
    local row = (i <= half) and (i - 1) or (i - half - 1)
    local x, y = 12 + col * 264, -(82 + row * MEM_ROW)
    local cb = makeFrame("CheckButton", nil, p, { "UICheckButtonTemplate" })
    call(cb, "SetSize", 22, 22)
    call(cb, "SetPoint", "TOPLEFT", p, "TOPLEFT", x, y)
    call(cb, "SetScript", "OnClick", function(self)
      local ok, v = call(self, "GetChecked")
      A.StateSettings().enabled[c.name] = (ok and v) and true or false
      A.RefreshMemory()
    end)
    local lbl = makeText(p, FONT_SMALL)
    call(lbl, "SetPoint", "TOPLEFT", p, "TOPLEFT", x + 26, y - 4)
    call(lbl, "SetText", c.ko .. ((c.tier == 2) and " (선택)" or ""))
    local when = makeText(p, FONT_SMALL, C.dim)
    call(when, "SetPoint", "TOPLEFT", p, "TOPLEFT", x + 160, y - 4)
    call(when, "SetWidth", 96)
    U.memRows[#U.memRows+1] = { cat = c, check = cb, label = lbl, when = when }
  end
  U.memSend = makeButton(p, "WowfAskMemorySend", "지금 모두 보내기", 150, 24)
  call(U.memSend, "SetPoint", "BOTTOMLEFT", p, "BOTTOMLEFT", 12, 10)
  call(U.memSend, "SetScript", "OnClick", function()
    if not A.StateSendAll() then A.Notice("전투 중에는 보낼 수 없습니다") else A.Notice("기억 정보를 보내는 중입니다") end
    A.RefreshMemory()
  end)
  -- 게임 API 호출 허용 (18.5, 기본 꺼짐)
  U.rpcCheck = makeFrame("CheckButton", "WowfAskRpcCheck", p, { "UICheckButtonTemplate" })
  call(U.rpcCheck, "SetSize", 22, 22)
  call(U.rpcCheck, "SetPoint", "BOTTOMLEFT", p, "BOTTOMLEFT", 172, 11)
  call(U.rpcCheck, "SetScript", "OnClick", function(self)
    local ok, v = call(self, "GetChecked")
    A.StateSettings().rpc = (ok and v) and true or false
    A.RefreshSafe()
  end)
  U.rpcLabel = makeText(p, FONT_SMALL)
  call(U.rpcLabel, "SetPoint", "BOTTOMLEFT", p, "BOTTOMLEFT", 198, 15)
  call(U.rpcLabel, "SetText", "게임 API 호출 허용")
  -- 전체 설정(24.1/26): 대화 기억(기본 켜짐), 대화 구분 전송(기본 켜짐) + 보관 안내(9.7)
  U.threadMemCheck = makeFrame("CheckButton", "WowfAskThreadMemCheck", p, { "UICheckButtonTemplate" })
  call(U.threadMemCheck, "SetSize", 22, 22)
  call(U.threadMemCheck, "SetPoint", "BOTTOMLEFT", p, "BOTTOMLEFT", 12, 42)
  call(U.threadMemCheck, "SetScript", "OnClick", function(self)
    local ok, v = call(self, "GetChecked")
    A.ThreadStore().global.memory = (ok and v) and true or false
    A.RefreshSafe()
  end)
  U.threadMemLabel = makeText(p, FONT_SMALL)
  call(U.threadMemLabel, "SetPoint", "BOTTOMLEFT", p, "BOTTOMLEFT", 38, 46)
  call(U.threadMemLabel, "SetText", "대화 기억")
  U.sendTidCheck = makeFrame("CheckButton", "WowfAskSendTidCheck", p, { "UICheckButtonTemplate" })
  call(U.sendTidCheck, "SetSize", 22, 22)
  call(U.sendTidCheck, "SetPoint", "BOTTOMLEFT", p, "BOTTOMLEFT", 172, 42)
  call(U.sendTidCheck, "SetScript", "OnClick", function(self)
    local ok, v = call(self, "GetChecked")
    A.ThreadStore().global.sendTid = (ok and v) and true or false
    A.RefreshSafe()
  end)
  U.sendTidLabel = makeText(p, FONT_SMALL)
  call(U.sendTidLabel, "SetPoint", "BOTTOMLEFT", p, "BOTTOMLEFT", 198, 46)
  call(U.sendTidLabel, "SetText", "대화 구분 전송")
  U.threadMemNote = makeText(p, FONT_SMALL, C.dim)
  call(U.threadMemNote, "SetPoint", "BOTTOMLEFT", p, "BOTTOMLEFT", 12, 70)
  call(U.threadMemNote, "SetWidth", pw - 24)
  call(U.threadMemNote, "SetWordWrap", true)
  call(U.threadMemNote, "SetText", "켜면 같은 대화의 최근 4턴(질문과 답 요약)이 답변 생성을 위해 전송되고, 대화는 최근 사용한 10개만 이 PC에 최대 30일 저장됩니다. 원격 저장소로 올리지 않습니다.")
  U.memClose = makeButton(p, "WowfAskMemoryClose", "닫기", 70, 24)
  call(U.memClose, "SetPoint", "BOTTOMRIGHT", p, "BOTTOMRIGHT", -12, 10)
  call(U.memClose, "SetScript", "OnClick", function() call(U.mem, "Hide") end)
  call(p, "Hide")
  A.Layout()
  return p
end

local function ago(t)
  if type(t) ~= "number" then return "-" end
  local d = math.max(0, A.Epoch() - t)
  if d < 60 then return "방금" end
  if d < 3600 then return math.floor(d / 60) .. "분 전" end
  if d < 86400 then return math.floor(d / 3600) .. "시간 전" end
  return math.floor(d / 86400) .. "일 전"
end

function A.RefreshMemory()
  if not U.mem then return end
  local ch = A.CharDB()
  for _, r in ipairs(U.memRows or {}) do
    call(r.check, "SetChecked", A.StateEnabled(r.cat.name))
    call(r.when, "SetText", ago(ch.sentAt[r.cat.name]))
  end
  setEnabled(U.memSend, not A.InCombat())
  call(U.rpcCheck, "SetChecked", A.RpcEnabled())
  call(U.threadMemCheck, "SetChecked", A.MemoryOn())
  call(U.sendTidCheck, "SetChecked", A.SendTid())
end

function A.ToggleMemory()
  if U.ghost then return end   -- 고스트 중에는 본문이 마우스를 받지 않으므로 기억 패널을 열지 않는다
  local p = A.BuildMemory()
  if not p then return end
  local ok, shown = call(p, "IsShown")
  if ok and shown then call(p, "Hide") else call(p, "Show"); A.RefreshMemory() end
end

function A.OnStateSent() A.RefreshMemory() end

---------------------------------------------------------------------------
-- 고스트 모드: 이동하면서 글을 읽을 때 창을 반투명 + 마우스 통과로 둔다. 해제는 창 밖 수단만(/wfa ghost, 실행 아이콘).
-- 상태(U.ghost)는 저장하지 않는다: 로그인/리로드는 항상 해제 상태. 알파만 WowfAskDB.ghostAlpha 에 저장(0.2~0.8).
---------------------------------------------------------------------------
A.GHOST_ALPHA_DEFAULT, A.GHOST_ALPHA_MIN, A.GHOST_ALPHA_MAX = 0.45, 0.2, 0.8

function A.ClampGhostAlpha(v)
  v = tonumber(v)
  if not v or v ~= v then return A.GHOST_ALPHA_DEFAULT end
  return math.max(A.GHOST_ALPHA_MIN, math.min(A.GHOST_ALPHA_MAX, v))
end

function A.GhostAlpha() return A.ClampGhostAlpha(A.DB().ghostAlpha) end

-- 제목 줄(U.titleBar)과 그 하위(고스트 해제, 닫기 X, 이동)는 원래대로 둔다. 나머지 본문의 마우스/휠/하이퍼링크를 끈다
-- (템플릿 하위 포함). 이미 처리한 프레임은 건너뛴다(고스트 중 새로 생긴 말풍선/칩/링크는 A.LayoutChat 끝에서 다시 훑는다).
local function ghostWalk(f)
  if f == U.titleBar then return end
  if not U.ghostSaved[f] then
    local _, m = call(f, "IsMouseEnabled")
    local _, w = call(f, "IsMouseWheelEnabled")
    local _, h = call(f, "IsHyperlinksEnabled")
    U.ghostSaved[f] = { mouse = m == true, wheel = w == true, hyper = h == true }
    call(f, "EnableMouse", false)
    call(f, "EnableMouseWheel", false)
    if h == true then call(f, "SetHyperlinksEnabled", false) end
  end
  local ok, kids = pcall(function() return { f:GetChildren() } end)
  if ok and type(kids) == "table" then for _, c in ipairs(kids) do ghostWalk(c) end end
end

-- 루트 프레임 알파는 1 그대로(제목 줄이 같이 흐려지지 않게). 본문 최상위 프레임들의 알파와 루트 배경 알파를 낮춘다.
local BODY_TEXTS = { "char", "slots", "notice", "count", "checkLabel", "preview" }
function A.GhostApplyAlpha()
  local f = U.frame
  if not (U.ghost and f) then return end
  local ga = A.GhostAlpha()
  call(f, "SetBackdropColor", C.bg[1], C.bg[2], C.bg[3], (C.bg[4] or 1) * ga)
  call(f, "SetBackdropBorderColor", C.border[1], C.border[2], C.border[3], (C.border[4] or 1) * ga)
  local ok, kids = pcall(function() return { f:GetChildren() } end)
  if ok and type(kids) == "table" then
    for _, c in ipairs(kids) do if c ~= U.titleBar then call(c, "SetAlpha", ga) end end
  end
  for _, k in ipairs(BODY_TEXTS) do call(U[k], "SetAlpha", ga) end
end

-- 투명 모드에서 숨기는 입력/조작 요소 (읽기 전용이라 쓸 수 없다). 칩/미리보기/복구 버튼/패널은 Layout·Refresh 가 모드에 맞춰 정한다.
local GHOST_HIDE = { "input", "send", "count", "check", "checkLabel", "info", "preview", "slots", "notice", "recover", "grip" }
local GHOST_SHOW = { "input", "send", "count", "check", "checkLabel", "info", "slots", "notice", "grip" }

function A.GhostChrome(on)
  for _, k in ipairs(on and GHOST_HIDE or GHOST_SHOW) do show(U[k], not on) end
  for _, b in pairs(U.chips or {}) do if on then show(b, false) end end
end

function A.GhostSweep()
  if not (U.ghost and U.frame) then return end
  ghostWalk(U.frame)
  A.GhostApplyAlpha()
end

local function ghostLabel()
  local b, text = U.ghostBtn, U.ghost and "투명 해제" or "투명 모드"
  if b and b.waLabel then call(b.waLabel, "SetText", text) else call(b, "SetText", text) end
end

function A.SetGhost(on, quiet)
  on = on and true or false
  if on == (U.ghost and true or false) then
    if on then A.GhostApplyAlpha() end
    return on
  end
  if on then
    local f = A.BuildWindow()
    if not f then return false end
    local _, shown = call(f, "IsShown")
    if not shown then call(f, "Show") end   -- 숨김(닫힘)과 구분: 고스트는 보이는 창에서만 켠다
    A.EndRename()
    call(U.input, "ClearFocus")   -- 이동 키가 입력줄에 먹히지 않게
    call(U.mem, "Hide")
    local wasBottom = A.AtBottom()
    U.ghost, U.ghostSaved = true, {}
    A.GhostChrome(true)
    A.Layout()   -- 대화 영역을 패널/입력 자리까지 넓힌다 (LayoutChat 끝에서 GhostSweep)
    if wasBottom then A.ScrollToBottom() end
    A.GhostSweep()
    ghostLabel()
    if not quiet then
      A.Print("투명 모드: 제목 줄의 `투명 해제` 버튼 또는 /wfa ghost 로 해제")
      A.Notice("투명 모드: 제목 줄의 `투명 해제` 버튼 또는 /wfa ghost 로 해제")
    end
  else
    local wasBottom = A.AtBottom()
    U.ghost = false
    for fr, st in pairs(U.ghostSaved or {}) do
      call(fr, "EnableMouse", st.mouse)
      call(fr, "EnableMouseWheel", st.wheel)
      if st.hyper then call(fr, "SetHyperlinksEnabled", true) end
    end
    U.ghostSaved = nil
    call(U.frame, "SetBackdropColor", C.bg[1], C.bg[2], C.bg[3], C.bg[4] or 1)
    call(U.frame, "SetBackdropBorderColor", C.border[1], C.border[2], C.border[3], C.border[4] or 1)
    local ok, kids = pcall(function() return { U.frame:GetChildren() } end)
    if ok and type(kids) == "table" then for _, c in ipairs(kids) do call(c, "SetAlpha", 1) end end
    for _, k in ipairs(BODY_TEXTS) do call(U[k], "SetAlpha", 1) end
    ghostLabel()
    A.GhostChrome(false)
    A.Layout()   -- 칩/미리보기/패널(접힘 저장값대로)/대화 영역 폭을 원래대로
    if wasBottom then A.ScrollToBottom() end
    A.RefreshSafe()
    if not quiet then A.Notice("투명 모드를 해제했습니다") end
  end
  return on
end

function A.ToggleGhost() return A.SetGhost(not U.ghost) end

-- /wfa ghost [on|off|0.2~0.8]  (1 보다 큰 수는 퍼센트로 본다)
function A.GhostSlash(arg)
  arg = A.Trim(tostring(arg or ""))
  if arg == "" then return A.ToggleGhost() end
  if arg == "on" then return A.SetGhost(true) end
  if arg == "off" then return A.SetGhost(false) end
  local v = tonumber(arg)
  if not v then A.Print("사용법: /wfa ghost 또는 /wfa 투명 [on|off|0.2~0.8]  (투명 모드)"); return end
  if v > 1 then v = v / 100 end
  A.DB().ghostAlpha = A.ClampGhostAlpha(v)
  if U.ghost then A.GhostApplyAlpha(); A.Notice("투명 모드 투명도 " .. A.GhostAlpha())
  else A.SetGhost(true) end
end

function A.Toggle()
  local f = A.BuildWindow()
  if not f then A.Print("창을 만들 수 없습니다"); return end
  local ok, shown = call(f, "IsShown")
  if ok and shown then call(f, "Hide") else call(f, "Show"); A.RefreshSafe() end
end

function A.OnChip(c)
  if c.intent then A.Ask(c.intent) else A.Ask("ask", c.text) end
  A.RefreshSafe()
end

-- 자유 질문 전송. 채팅 API 는 쓰지 않는다.
function A.OnSendClick()
  local text = A.InputText()
  if A.CleanText(text) == "" then return end
  local ok, why = A.Ask("ask", text)
  if ok then
    call(U.input, "SetText", "")
    call(U.input, "ClearFocus")
  elseif why == "busy" then
    A.Print("이미 조회 중입니다")
  end
  A.RefreshSafe()
end

-- 사용자가 클릭했을 때만 리로드한다 (자동 리로드 금지)
function A.OnRecoverClick()
  if A.InCombat() then A.Print("전투 중에는 리로드할 수 없습니다"); return end
  if A.SlotsLeft() > 0 then return end
  A.SaveReloadProbe()
  local ok = A.CallG("ReloadUI")
  if not ok then A.Print("ReloadUI 를 쓸 수 없습니다. /reload 를 입력하세요") end
end

---------------------------------------------------------------------------
-- 대화 스레드 UI (24.4): 창 좌측 세로 패널(항상 표시, 접기 가능, controls 층). 최근 사용 순 최대 A.THREAD_MAX 개.
-- 항목: 읽지 않음 점, 제목, 마지막 시각, 삭제(한 번 더 눌러 확인). 클릭 = 전환, 오른쪽 클릭/더블클릭 = 이름 바꾸기(항목 위 입력).
-- 접기 탭(◀/▶)은 패널 바로 옆에 있고 접힘 상태는 WowfAskDB.thrCollapsed 에 저장한다. 모든 대화 지우기는 /wfa clearall.
---------------------------------------------------------------------------
local THR_ROW = 36            -- 항목 높이: 제목 줄 + (시각, 삭제) 줄
local THR_TOP, THR_BOTTOM = 32, 22   -- 패널 위(새 채팅 버튼), 아래(안내) 예약 높이

-- 기억 패널이 쓰는 가림막 (헤더 아래 창 전체, 마우스·휠 흡수)
function A.EnsureShield()
  if U.memShield or not U.frame then return U.memShield end
  local sh = makeFrame("Frame", "WowfAskMemoryShield", U.frame, { "BackdropTemplate" }, "modal")
  if sh then
    call(sh, "SetBackdrop", { bgFile = WHITE })
    call(sh, "SetBackdropColor", 0, 0, 0, 0.55)
    call(sh, "EnableMouse", true)
    call(sh, "EnableMouseWheel", true)
    call(sh, "SetScript", "OnMouseWheel", function() end)
    call(sh, "Hide")
    U.memShield = sh
  end
  return sh
end

local function dot(parent)
  local ok, t = call(parent, "CreateTexture", nil, "OVERLAY")
  if not ok or not t then return nil end
  call(t, "SetTexture", WHITE)
  call(t, "SetVertexColor", C.hot[1], C.hot[2], C.hot[3], 1)
  call(t, "SetSize", 8, 8)
  call(t, "Hide")
  return t
end

local function setBtnText(b, text)
  if b and b.waLabel then call(b.waLabel, "SetText", text) else call(b, "SetText", text) end
end

function A.ThreadsCollapsed() return A.DB().thrCollapsed == true end

-- 패널 옆 접기 탭(세로 버튼 ◀/▶). 읽지 않은 다른 대화가 있고 패널이 접혀 있으면 주황 점
function A.BuildThreadBar(parent)
  U.thrToggle = makeFrame("Button", "WowfAskThreadToggle", parent, { "BackdropTemplate" }, "controls", 1)
  if not U.thrToggle then return end
  call(U.thrToggle, "SetSize", A.THR_TAB_W, 48)
  backdrop(U.thrToggle, C.bar, C.border)
  call(U.thrToggle, "EnableMouse", true)
  U.thrToggle.waLabel = makeText(U.thrToggle, 11, C.text)
  call(U.thrToggle.waLabel, "SetPoint", "CENTER", U.thrToggle, "CENTER", 0, 0)
  call(U.thrToggle.waLabel, "SetText", "◀")
  call(U.thrToggle, "SetScript", "OnClick", function() A.ToggleThreadPanel() end)
  call(U.thrToggle, "SetScript", "OnEnter", function(self)
    local tt = A.G("GameTooltip")
    if tt then
      call(tt, "SetOwner", self, "ANCHOR_RIGHT")
      call(tt, "SetText", A.ThreadsCollapsed() and "대화 목록 펼치기" or "대화 목록 접기")
      call(tt, "Show")
    end
  end)
  call(U.thrToggle, "SetScript", "OnLeave", function() call(A.G("GameTooltip"), "Hide") end)
  U.thrDot = dot(U.thrToggle)
  call(U.thrDot, "SetPoint", "TOP", U.thrToggle, "TOP", 0, -3)
end

-- 좌측 패널: 새 채팅 버튼(위), 항목 최대 THREAD_MAX 개, 안내(아래)
function A.BuildThreadPanel(f)
  if U.thr then return U.thr end
  local p = makeFrame("Frame", "WowfAskThreadPanel", f, { "BackdropTemplate" }, "controls")
  if not p then return nil end
  U.thr = p
  backdrop(p, C.chatBg, C.chatBorder)
  call(p, "EnableMouse", true)
  call(p, "EnableMouseWheel", true)
  call(p, "SetScript", "OnMouseWheel", function(_, delta)
    U.thrOffset = (U.thrOffset or 0) - (delta or 0)
    A.RefreshThreads()
  end)
  local pw = A.THR_PW
  U.thrNew = makeButton(p, "WowfAskThreadNew", "새 채팅", pw - 8, 24)
  call(U.thrNew, "SetPoint", "TOPLEFT", p, "TOPLEFT", 4, -4)
  call(U.thrNew, "SetScript", "OnClick", function() A.NewChat() end)
  U.thrHint = makeText(p, 11, C.dim)
  call(U.thrHint, "SetPoint", "BOTTOMLEFT", p, "BOTTOMLEFT", 8, 6)
  call(U.thrHint, "SetWidth", pw - 16)
  -- 이름 바꾸기 입력: 바꿀 항목 제목 자리에 겹쳐 놓는다 (Enter 저장, Esc 취소)
  U.thrEdit = makeFrame("EditBox", "WowfAskThreadRename", p, { "InputBoxTemplate", "BackdropTemplate" })
  if U.thrEdit then
    call(U.thrEdit, "SetAutoFocus", false)
    call(U.thrEdit, "SetMaxLetters", A.TITLE_MAX)
    call(U.thrEdit, "SetSize", pw - 8 - 22, 20)
    call(U.thrEdit, "SetScript", "OnEnterPressed", function() A.CommitRename() end)
    call(U.thrEdit, "SetScript", "OnEscapePressed", function() A.EndRename() end)
    call(U.thrEdit, "SetScript", "OnEditFocusLost", function() A.EndRename() end)
    call(U.thrEdit, "Hide")
  end
  U.thrRows = {}
  for i = 1, A.THREAD_MAX do
    local row = makeFrame("Button", nil, p, { "BackdropTemplate" })
    if row then
      call(row, "SetSize", pw - 8, THR_ROW - 2)
      call(row, "SetBackdrop", { bgFile = WHITE })
      call(row, "SetBackdropColor", 0, 0, 0, 0)
      call(row, "EnableMouse", true)
      call(row, "RegisterForClicks", "LeftButtonUp", "RightButtonUp")
      local r = { frame = row }
      r.dot = dot(row)
      call(r.dot, "SetPoint", "TOPLEFT", row, "TOPLEFT", 3, -7)
      r.title = makeText(row, FONT_SMALL, C.text)
      call(r.title, "SetPoint", "TOPLEFT", row, "TOPLEFT", 14, -3)
      call(r.title, "SetWidth", pw - 8 - 14 - 4)
      call(r.title, "SetWordWrap", false)
      r.when = makeText(row, 11, C.dim)
      call(r.when, "SetPoint", "BOTTOMLEFT", row, "BOTTOMLEFT", 14, 5)
      call(r.when, "SetWidth", 60)
      r.del = makeButton(row, nil, "삭제", 40, 18)
      call(r.del, "SetPoint", "BOTTOMRIGHT", row, "BOTTOMRIGHT", -2, 2)
      call(row, "SetScript", "OnClick", function(_, button)
        if not r.tid then return end
        if button == "RightButton" then A.BeginRename(r.tid) else A.SelectThread(r.tid) end
      end)
      call(row, "SetScript", "OnDoubleClick", function() if r.tid then A.BeginRename(r.tid) end end)
      call(row, "SetScript", "OnEnter", function(self)
        local tt = A.G("GameTooltip")
        if tt then
          call(tt, "SetOwner", self, "ANCHOR_RIGHT")
          call(tt, "SetText", "클릭: 열기 · 오른쪽 클릭 또는 더블클릭: 이름 바꾸기")
          call(tt, "Show")
        end
      end)
      call(row, "SetScript", "OnLeave", function() call(A.G("GameTooltip"), "Hide") end)
      call(r.del, "SetScript", "OnClick", function() if r.tid then A.OnThreadDeleteClick(r.tid) end end)
      call(row, "Hide")
      U.thrRows[i] = r
    end
  end
  return p
end

-- 패널 위치/표시 (A.Layout 에서 호출). 접히면 패널을 숨기고 대화 영역이 전체 폭을 쓴다(A.ChatRect).
function A.LayoutThreadPanel()
  if not U.thrToggle then return end
  local collapsed = A.ThreadsCollapsed()
  if U.ghost then   -- 투명 모드: 목록과 접기 탭을 숨긴다 (thrCollapsed 는 그대로)
    A.EndRename()
    show(U.thr, false)
    show(U.thrToggle, false)
    return
  end
  show(U.thrToggle, true)
  call(U.thrToggle, "ClearAllPoints")
  local tx = collapsed and 0 or (PAD + A.THR_PW + 1)   -- 접힘: 창 좌측 가장자리(PAD 안), 펼침: 패널과 대화 영역 사이
  call(U.thrToggle, "SetPoint", "TOPLEFT", U.frame, "TOPLEFT", tx, -(HEADER_H + 6))
  setBtnText(U.thrToggle, collapsed and "▶" or "◀")
  if U.thr then
    if collapsed then
      A.EndRename()
      show(U.thr, false)
    else
      call(U.thr, "ClearAllPoints")
      call(U.thr, "SetPoint", "TOPLEFT", U.frame, "TOPLEFT", PAD, -HEADER_H)
      call(U.thr, "SetSize", A.THR_PW, math.max(THR_TOP + THR_BOTTOM + THR_ROW, U.chatH or 0))
      show(U.thr, true)
    end
  end
  A.RefreshThreads()
end

function A.ToggleThreadPanel(collapse)
  local db = A.DB()
  if collapse == nil then collapse = not (db.thrCollapsed == true) end
  db.thrCollapsed = collapse and true or false
  local wasBottom = A.AtBottom()
  A.Layout()
  if wasBottom then A.ScrollToBottom() end
end

-- 패널에 한 번에 보이는 항목 수 (창이 낮으면 휠로 넘긴다)
local function rowCap()
  local ph = math.max(THR_TOP + THR_BOTTOM + THR_ROW, U.chatH or 0)
  return math.max(1, math.min(A.THREAD_MAX, math.floor((ph - THR_TOP - THR_BOTTOM) / THR_ROW)))
end

-- 읽지 않은 다른 대화가 있는지
local function anyUnreadElsewhere()
  for _, tid in ipairs(A.ThreadStore().order) do
    local o = A.Thread(tid)
    if o and o.unread and tid ~= A.activeTid then return true end
  end
  return false
end

function A.RefreshThreads()
  local collapsed = A.ThreadsCollapsed()
  show(U.thrDot, collapsed and anyUnreadElsewhere())
  if not U.thr then return end
  local order = A.ThreadStore().order
  local cap = rowCap()
  local maxOff = math.max(0, #order - cap)
  U.thrOffset = math.max(0, math.min(U.thrOffset or 0, maxOff))
  if U.thrEditTid and not A.Thread(U.thrEditTid) then   -- 이름 바꾸던 대화가 사라짐
    U.thrEditTid = nil
    call(U.thrEdit, "ClearFocus")
    show(U.thrEdit, false)
  end
  local editRow
  for i, r in ipairs(U.thrRows or {}) do
    local tid = (i <= cap) and order[i + U.thrOffset] or nil
    local t = tid and A.Thread(tid)
    r.tid = t and tid or nil
    if t then
      call(r.frame, "ClearAllPoints")
      call(r.frame, "SetPoint", "TOPLEFT", U.thr, "TOPLEFT", 4, -(THR_TOP + (i - 1) * THR_ROW))
      call(r.title, "SetText", t.title or A.NEW_TITLE)
      call(r.when, "SetText", ago(t.updated))
      show(r.dot, t.unread and tid ~= A.activeTid)
      local active = (tid == A.activeTid)
      if active then call(r.frame, "SetBackdropColor", 0.3, 0.25, 0.1, 0.8)
      else call(r.frame, "SetBackdropColor", 0, 0, 0, 0) end
      if active then call(r.title, "SetTextColor", C.warn[1], C.warn[2], C.warn[3])
      else call(r.title, "SetTextColor", C.text[1], C.text[2], C.text[3]) end
      setBtnText(r.del, (U.thrConfirm == tid) and "확인" or "삭제")
      show(r.frame, true)
      if tid == U.thrEditTid then editRow = r end
    else
      show(r.frame, false)
    end
  end
  if U.thrEditTid and U.thrEdit then
    if editRow then
      call(U.thrEdit, "ClearAllPoints")
      call(U.thrEdit, "SetPoint", "TOPLEFT", editRow.frame, "TOPLEFT", 14, -2)
      show(U.thrEdit, true)
    else
      show(U.thrEdit, false)   -- 넘긴 항목이라 화면에 없음
    end
  end
  call(U.thrHint, "SetText", "최근 사용 순 " .. #order .. "/" .. A.THREAD_MAX .. ((maxOff > 0) and " · 휠" or ""))
end

function A.SelectThread(tid)
  if tid ~= A.activeTid then A.SwitchThread(tid) end
end

function A.OnThreadDeleteClick(tid)
  if U.thrConfirm ~= tid then
    U.thrConfirm = tid   -- 확인 한 번 (24.4)
    A.RefreshThreads()
    return
  end
  U.thrConfirm = nil
  A.ThreadDelete(tid)
  A.RefreshSafe()
end

function A.BeginRename(tid)
  if not A.Thread(tid) or not U.thrEdit or A.ThreadsCollapsed() then return end
  U.thrConfirm = nil
  U.thrEditTid = tid
  call(U.thrEdit, "SetText", A.Thread(tid).title or "")
  A.RefreshThreads()
  call(U.thrEdit, "SetFocus")
end

function A.CommitRename()
  local tid = U.thrEditTid
  local ok, text = call(U.thrEdit, "GetText")
  if tid and ok and type(text) == "string" then A.ThreadRename(tid, text) end
  A.EndRename()
end

function A.EndRename()
  if not U.thrEditTid then return end
  U.thrEditTid = nil
  call(U.thrEdit, "ClearFocus")
  show(U.thrEdit, false)
  A.RefreshThreads()
end

-- 새 채팅: 지금 대화가 비어 있으면 그대로 쓴다(빈 대화가 쌓이지 않게)
function A.NewChat()
  local cur = A.Thread(A.activeTid)
  if cur and #(cur.turns or {}) == 0 and #A.ThreadMsgs(A.activeTid) == 0 then
    A.Notice("새 채팅입니다")
  else
    A.SwitchThread(A.ThreadCreate(nil, true))
  end
  if not U.ghost then call(U.input, "SetFocus") end   -- 투명 모드의 숨긴 입력줄은 포커스를 갖지 않는다
  A.RefreshSafe()
end

function A.ClearAllThreads()
  U.thrConfirmAll = nil
  A.EndRename()
  A.ChatClearAll()
  S.status = "idle"
  S.statusText = "대기"
  A.Notice("모든 대화를 지웠습니다 (설정과 기억 정보는 유지)")
  A.RefreshSafe()
end

-- Chat/Chat.lua 알림
function A.OnThreadsChanged() A.RefreshThreads() end

function A.OnThreadLeave(tid)
  U.scrollByTid = U.scrollByTid or {}
  U.scrollByTid[tid] = { pos = U.scrollPos or 0, bottom = A.AtBottom() }
end

-- 대화 전환: 말풍선 영역을 다시 그리고 그 대화의 스크롤 위치로 (처음이면 맨 아래)
function A.OnThreadEnter(tid)
  show(U.newBtn, false)
  if not U.frame then return end
  A.Layout()
  local sp = U.scrollByTid and U.scrollByTid[tid]
  if sp and not sp.bottom then A.ScrollTo(sp.pos) else A.ScrollToBottom() end
  A.RefreshSafe()
end