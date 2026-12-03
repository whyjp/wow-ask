-- WowfAsk UI/Kit: UI 파일들이 같이 쓰는 도구(call, makeFrame, makeButton …), 크기·색 상수, A.ui 생성. 맨 먼저 로드되고 A.ui.kit 으로 내놓는다.
-- 말풍선 채팅 창(계약 12절), 실행 아이콘(11.2). 모든 위젯 호출은 pcall + 시크릿 필터.
-- 위젯 근거(계약 10절): BackdropTemplate + Interface\Buttons\WHITE8X8, UIPanelButtonTemplate, InputBoxTemplate,
-- UICheckButtonTemplate, UIPanelCloseButton. 레이아웃은 창 크기에서 직접 계산한 고정 좌표(겹침 없음).
local A = WowfAsk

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
local CHIP = 24   -- 참조 칩(24x24 아이콘 버튼)
A.SLOT_WARN = 24   -- 남은 슬롯 경고 기준: 1Q-N답(20.3) 중간 답 폴링이 질문당 슬롯을 더 써서 약 두 질문분
A.THR_PW, A.THR_GAP, A.THR_TAB_W = 160, 16, 12   -- 좌측 대화 목록 패널 폭, 대화 영역과의 간격(접기 탭이 들어간다), 접기 탭 폭 (24.4)
-- 하단 줄 y (창 아래에서)
local Y_STATUS, Y_OPT, Y_INPUT, Y_CHIPS, Y_PREVIEW = 10, 40, 72, 108, 142
local ROW_STATUS, ROW_INPUT, ROW_CHIPS, ROW_PREVIEW = 24, 28, 28, 44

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

local function ago(t)
  if type(t) ~= "number" then return "-" end
  local d = math.max(0, A.Epoch() - t)
  if d < 60 then return "방금" end
  if d < 3600 then return math.floor(d / 60) .. "분 전" end
  if d < 86400 then return math.floor(d / 3600) .. "시간 전" end
  return math.floor(d / 86400) .. "일 전"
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


-- 다른 UI 파일이 가져다 쓰는 공용 도구와 상수
U.kit = {
  call = call,
  has = has,
  fontPath = fontPath,
  makeText = makeText,
  makeFrame = makeFrame,
  backdrop = backdrop,
  makeButton = makeButton,
  makeLink = makeLink,
  setEnabled = setEnabled,
  show = show,
  num = num,
  ago = ago,
  dot = dot,
  setBtnText = setBtnText,
  FONT = FONT,
  FONT_TITLE = FONT_TITLE,
  FONT_SMALL = FONT_SMALL,
  WHITE = WHITE,
  HEADER_H = HEADER_H,
  SHIELD_TOP = SHIELD_TOP,
  PAD = PAD,
  Y_STATUS = Y_STATUS,
  Y_OPT = Y_OPT,
  Y_INPUT = Y_INPUT,
  Y_CHIPS = Y_CHIPS,
  Y_PREVIEW = Y_PREVIEW,
  ROW_STATUS = ROW_STATUS,
  ROW_INPUT = ROW_INPUT,
  ROW_CHIPS = ROW_CHIPS,
  ROW_PREVIEW = ROW_PREVIEW,
  C = C,
  CHIP = CHIP,
}
