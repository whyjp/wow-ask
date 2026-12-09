-- WowAsk UI/Kit: UI 파일들이 같이 쓰는 도구(call, makeFrame, makeButton …), 크기·색 상수, A.ui 생성. 맨 먼저 로드되고 A.ui.kit 으로 내놓는다.
-- 말풍선 채팅 창(계약 12절), 실행 아이콘(11.2). 모든 위젯 호출은 pcall + 시크릿 필터.
-- 위젯 근거(계약 10절): BackdropTemplate + Interface\Buttons\WHITE8X8, UIPanelButtonTemplate, InputBoxTemplate,
-- UICheckButtonTemplate, UIPanelCloseButton. 레이아웃은 창 크기에서 직접 계산한 고정 좌표(겹침 없음).
local _, A = ...

A.ui = { bubbles = {} }
local U = A.ui
local L = A.L

-- 크기 / 글꼴 (계약 11.2: 기본 860x720, 최소 640x520, 최대 화면 90%, 글꼴 한 단계 크게; UI 스케일 0.70 감안)
A.WIN_W, A.WIN_H, A.MIN_W, A.MIN_H = 860, 720, 640, 520
-- 창 크기 단계(계약 11.2): 메인 창 SetScale 배율. 순환 순서 = 표 순서(소 -> 중 -> 대 -> 소). 중(1.0)이 기본이다. 배율은 이 표만 바꾸면 된다.
-- 픽셀 환산: UIParent 높이는 768 / UI 스케일 단위라 1080p·UI 스케일 0.7 에서 1단위 ≈ 0.98px. 본문 16 은 중 ≈15.7px, 대 ≈19.7px, 보조 13 은 소 ≈11.5px.
-- 대 1.25: UIParent 90% 높이는 691 / UI 스케일 단위라 대의 최대 창 높이는 553 / UI 스케일. 1.5 는 UI 스케일 1.0 에서 최소 창(520 x 1.5 = 780)도 화면 90% 를 넘는다.
A.SCALE_STEPS = {
  { id = "s", label = A.N("소"), factor = 0.9 },
  { id = "m", label = A.N("중"), factor = 1.0 },
  { id = "l", label = A.N("대"), factor = 1.25 },
}
A.SCALE_DEFAULT = "m"
A.SCALE_BTN_W, A.SCALE_BTN_GAP = 48, 4   -- 제목 줄 크기 단계 버튼 폭(문구는 `90%` `100%` `125%`, 답변 팝업 배율 버튼과 같은 폭), 설정 버튼과의 간격(팝업 제목 줄과 같음)
local FONT, FONT_TITLE, FONT_SMALL = 16, 18, 13
local WHITE = "Interface\\Buttons\\WHITE8X8"
-- 브랜드 아이콘 텍스처(경로 상수는 이 한 곳, 확장자 없음). 64x64 wask-icon.tga, 큰 것은 wask-icon-128.tga
A.BRAND_ICON = A.ADDON_PATH .. "Media\\wask-icon"
-- 제목 줄 원형 로고(메달리온): 창 왼쪽 위 모서리에 걸친다. 바깥 지름, 창 가장자리 밖으로 나오는 길이(왼쪽·위 같음), 원판 테두리 전체 두께(금색 바깥 테두리 + 홈 + 안쪽 선), 아이콘이 작게 남을 때의 지름.
-- 제목·캐릭터 줄은 로고 오른쪽 끝(LOGO_D - LOGO_OUT)에서 8px 띄워 시작한다(A.TITLE_X). 원은 게임 내장 원형 마스크로 만든다(새 그림 파일 없음).
A.LOGO_D, A.LOGO_OUT, A.LOGO_RING, A.LOGO_ICON = 60, 14, 5, 44
A.TITLE_X = A.LOGO_D - A.LOGO_OUT + 8
A.LOGO_MASK = "Interface\\CharacterFrame\\TempPortraitAlphaMask"
local HEADER_H = 64
local SHIELD_TOP = 33   -- 설정 창 가림막의 위쪽 끝: 제목 줄(1 + 30)과 닫기 X(UIPanelCloseButton 기본 32px) 아래
local PAD = 12
local CHIP = 24   -- 참조 칩(24x24 아이콘 버튼)
A.THR_PW, A.THR_GAP, A.THR_TAB_W = 160, 16, 12   -- 좌측 대화 목록 패널 폭, 대화 영역과의 간격(접기 탭이 들어간다), 접기 탭 폭 (24.4)
-- 하단 줄 y (창 아래에서)
local Y_STATUS, Y_USAGE, Y_INPUT, Y_CHIPS, Y_PREVIEW = 10, 36, 58, 94, 128   -- 사용량 줄(Y_USAGE)은 입력 줄 바로 아래, 상태 줄 위
local ROW_STATUS, ROW_USAGE, ROW_INPUT, ROW_CHIPS, ROW_PREVIEW = 24, 18, 28, 28, 44

-- 색 토큰: 값은 Core/Theme.lua 의 표 한 곳에서 온다. C 는 표 하나로 유지하고(다른 파일이 참조를 들고 있다) 테마가 바뀌면 안의 값만 바꾼다.
local T = A.Theme
local C = {}
local function fillC(pal)
  for k in pairs(C) do C[k] = nil end
  for k, v in pairs(pal) do C[k] = v end
end
fillC((T.Current()))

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

-- 테마가 바뀌면 다시 칠해야 하는 위젯 표(약한 키: 위젯이 사라지면 같이 사라진다). 위젯마다 칠하는 함수 하나.
-- 색은 토큰 이름(문자열, 예 "bg")으로 주면 C[이름] 을 칠할 때마다 읽는다. 고정 색은 { r, g, b, a } 표로 준다.
local skins = setmetatable({}, { __mode = "k" })

local function skin(obj, fn)
  if obj == nil then return end
  skins[obj] = fn
  pcall(fn, obj)
end

local function colorOf(v)
  if type(v) == "string" then return C[v] end
  return v
end

-- 종족 색 버튼 틴트: 버튼 그림을 흑백으로 만든 뒤 버튼 색을 곱한다(곱셈이라 흑백 그림이 필요하다). 틴트 없는 팔레트(Alliance 기본)는 원래 그림으로 되돌린다.
-- 접근 경로가 클라이언트마다 다를 수 있어(Left/Middle/Right 하위 텍스처, Get*Texture) 닿는 것만 칠하고, 하나도 못 찾으면 아무것도 하지 않는다 [미검증].
local function buttonTextures(b)
  local out = {}
  for _, m in ipairs({ "GetNormalTexture", "GetPushedTexture", "GetDisabledTexture" }) do
    local ok, t = call(b, m)
    if ok and type(t) == "table" then out[m] = t end
  end
  for _, k in ipairs({ "Left", "Middle", "Right" }) do
    local ok, t = pcall(function() return b[k] end)
    if ok and type(t) == "table" then out[k] = t end
  end
  return out
end

local function tintOne(t, c)
  if not t then return end
  if c then
    local g = T.BTN_GAIN
    call(t, "SetDesaturated", true)
    call(t, "SetVertexColor", math.min(1, c[1] * g), math.min(1, c[2] * g), math.min(1, c[3] * g), 1)
  else
    call(t, "SetDesaturated", false)
    call(t, "SetVertexColor", 1, 1, 1, 1)
  end
end

local function tintButton(b)
  if C.btnTint then
    local tx = buttonTextures(b)
    for k, t in pairs(tx) do
      if k == "GetPushedTexture" then tintOne(t, C.btnLo)
      elseif k == "GetDisabledTexture" then tintOne(t, C.disabledTint)
      else tintOne(t, C.btnHi) end
    end
    -- 글자색은 켜진 버튼에만 칠한다. 꺼진 버튼은 클라이언트의 비활성 회색 글자를 그대로 둔다(setEnabled 가 켤 때 다시 칠함)
    local oke, enabled = call(b, "IsEnabled")
    local okf, fs = call(b, "GetFontString")
    if okf and fs and C.btnText and not (oke and enabled == false) then call(fs, "SetTextColor", C.btnText[1], C.btnText[2], C.btnText[3]) end
    b.waTinted = true
  elseif b.waTinted then
    for _, t in pairs(buttonTextures(b)) do tintOne(t, nil) end
    local oke, enabled = call(b, "IsEnabled")
    local okf, fs = call(b, "GetFontString")
    if okf and fs and not (oke and enabled == false) then local n = T.Parse(T.BASE.Alliance.btnText); call(fs, "SetTextColor", n[1], n[2], n[3]) end   -- 기본 버튼 글자색(금색)으로 되돌린다
    b.waTinted = nil
  end
end

-- 글꼴 결정은 이 구역 한 곳이다. 저장값 WowAskDB.font: 없음(기본, 게임 공통 글꼴: GameFontNormal 의 글꼴, 읽지 못하면 STANDARD_TEXT_FONT) | "wask"(대시보드와 같은 Wanted Sans, 계약 35절).
-- 다른 UI 글꼴과 섞여 이질감이 없도록 기본은 게임 공통 글꼴이다. "wask" 만 와스크 글꼴이고 그 밖의 값은 모두 게임 공통 글꼴로 읽는다.
-- Lua 에서는 글꼴 파일이 있는지 알 수 없으므로 후보 경로를 차례로 SetFont 해 보고, 모두 안 되면 글꼴 객체로 떨어진다.
A.FONT_WASK = A.ADDON_PATH .. "Fonts\\WantedSans-Regular.ttf"
local fontUsed = nil          -- 마지막으로 적용된 단계: "wask" | "game" | "object" (설정 화면 상태 문구용)
local fonts = setmetatable({}, { __mode = "k" })   -- 글꼴이 바뀌면 다시 적용할 글자 칸 표(약한 키): { size, fallback, symbol }

local function fontSetting()
  local db = A.G(A.SV)   -- 읽기만 한다(T.Setting 과 같음). 알 수 없는 값은 기본(game)
  if type(db) == "table" and db.font == "wask" then return "wask" end
  return "game"
end

-- 게임 공통 글꼴 경로: 공통 글꼴 객체(GameFontNormal)가 지금 쓰는 글꼴을 먼저 읽고(글꼴 애드온은 전역 STANDARD_TEXT_FONT 보다 글꼴 객체를 바꾼다),
-- 못 읽으면 STANDARD_TEXT_FONT, 그것도 없으면 기본 글꼴. 갓존슨 소스는 STANDARD_TEXT_FONT 를 읽기만 하고 대입하지 않는다 [관찰].
local function gameFontPath()
  local ok, path = call(A.G("GameFontNormal"), "GetFont")
  if ok and type(path) == "string" and path ~= "" then return path end
  local s = A.G("STANDARD_TEXT_FONT")
  if type(s) == "string" and s ~= "" then return s end
  return "Fonts\\2002.TTF"
end

-- 쓸 경로 후보(앞이 우선). symbol=true 는 Wanted Sans 에 없는 기호(◀ ▶)를 쓰는 글자 칸이라 항상 게임 글꼴이다.
local function fontPaths(symbol)
  if symbol or fontSetting() == "game" then return { gameFontPath() } end
  return { A.FONT_WASK, gameFontPath() }
end

local function fontPath() return fontPaths()[1] end

-- obj(FontString, Button 글자, EditBox)에 글꼴을 적용하고 표에 등록한다. 반환: 글꼴 객체로 떨어지지 않았는지
local function applyFont(obj, size, fallback, symbol)
  for _, path in ipairs(fontPaths(symbol)) do
    local ok, ret = call(obj, "SetFont", path, size, "")
    if ok and ret ~= false then
      if not symbol then fontUsed = (path == A.FONT_WASK) and "wask" or "game" end
      return true
    end
  end
  call(obj, "SetFontObject", fallback or "GameFontHighlight")
  if not symbol then fontUsed = "object" end
  return false
end

local function setFont(obj, size, fallback, symbol)
  if obj == nil then return false end
  size = size or FONT
  fonts[obj] = { size = size, fallback = fallback, symbol = symbol }
  return applyFont(obj, size, fallback, symbol)
end

-- symbol: Wanted Sans 에 없는 기호를 쓰는 칸(항상 게임 글꼴)
local function makeText(parent, size, color, symbol)
  local ok, fs = call(parent, "CreateFontString", nil, "OVERLAY")
  if not ok or not fs then return nil end
  setFont(fs, size, nil, symbol)
  call(fs, "SetJustifyH", "LEFT")
  if type(color) == "string" then
    skin(fs, function(o) local c = C[color]; if c then call(o, "SetTextColor", c[1], c[2], c[3]) end end)
  elseif color then
    call(fs, "SetTextColor", color[1], color[2], color[3])
  end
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

-- bg, border: 토큰 이름(문자열) 또는 { r, g, b, a } 표. 토큰이면 테마가 바뀔 때 다시 칠한다.
local function backdrop(f, bg, border)
  call(f, "SetBackdrop", { bgFile = WHITE, edgeFile = WHITE, edgeSize = 1, insets = { left = 1, right = 1, top = 1, bottom = 1 } })
  local function paint(o)
    local b, e = colorOf(bg), colorOf(border)
    if b then call(o, "SetBackdropColor", b[1], b[2], b[3], b[4] or 1) end
    if e then call(o, "SetBackdropBorderColor", e[1], e[2], e[3], e[4] or 1) end
  end
  if type(bg) == "string" or type(border) == "string" then skin(f, paint) else paint(f) end
end

-- 배경색만 있는 프레임(제목 줄, 스크롤바 등)에 토큰 색을 칠하고 테마를 따르게 한다
local function skinBg(f, key)
  skin(f, function(o) local c = C[key]; if c then call(o, "SetBackdropColor", c[1], c[2], c[3], c[4] or 1) end end)
end

local function makeButton(parent, name, text, w, h, layer, offset)
  local b, tpl = makeFrame("Button", name, parent, { "UIPanelButtonTemplate" }, layer, offset)
  if not b then return nil end
  call(b, "SetSize", w, h)
  if tpl then
    call(b, "SetText", text)
    -- 버튼 글자는 템플릿의 크기를 그대로 두고 글꼴만 바꾼다(읽지 못하면 FONT_SMALL)
    local okf, fs = call(b, "GetFontString")
    if okf and fs then
      local okg, _, sz = call(fs, "GetFont")
      b.waFS = fs
      setFont(fs, (okg and type(sz) == "number" and sz > 0) and sz or FONT_SMALL)
    end
  else
    local fs = makeText(b, FONT_SMALL)
    if fs then call(fs, "SetPoint", "CENTER", b, "CENTER", 0, 0); call(fs, "SetText", text); b.waLabel = fs end
  end
  if tpl then skin(b, tintButton) end   -- 기본 버튼 그림이 있을 때만(직접 만든 버튼는 그림이 없다)
  return b
end

-- 글자 링크(취소, 다시 시도)
local function makeLink(parent, text, onClick)
  local b = makeFrame("Button", nil, parent, {})
  if not b then return nil end
  local fs = makeText(b, FONT_SMALL, "link")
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
  -- 버튼은 켜짐/꺼짐이 바뀔 때 클라이언트가 글꼴 객체를 되돌릴 수 있어(미검증) 상태가 바뀐 때만 다시 적용한다
  if b.waFS and b.waEn ~= (on and true or false) then
    b.waEn = on and true or false
    local e = fonts[b.waFS]
    if e then applyFont(b.waFS, e.size, e.fallback, e.symbol) end
  end
  local fn = skins[b]
  if fn then pcall(fn, b) end   -- 틴트 버튼의 글자색을 켜짐 상태에 맞춰 다시 정한다
end

local function show(o, on) if o then if on then call(o, "Show") else call(o, "Hide") end end end

local function num(ok, v) if ok and type(v) == "number" and v == v then return v end return nil end

local function ago(t)
  if type(t) ~= "number" then return "-" end
  local d = math.max(0, A.Epoch() - t)
  if d < 60 then return L("방금") end
  if d < 3600 then return L("%s분 전", math.floor(d / 60)) end
  if d < 86400 then return L("%s시간 전", math.floor(d / 3600)) end
  return L("%s일 전", math.floor(d / 86400))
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


-- 읽기 전용 복사용 입력칸(라이선스 출처, 정보 탭의 주소, 기본 탭의 설치 방법 주소): 글자를 고쳐도 setLocked 로 넣은 문구로 되돌린다(복사는 된다).
-- 눌러서 포커스를 받으면 전체 선택(Ctrl+C), ESC 와 Enter 는 포커스만 푼다. maxLetters 기본 200.
local function lockEdit(eb, maxLetters)
  call(eb, "SetAutoFocus", false)
  call(eb, "SetMaxLetters", maxLetters or 200)
  setFont(eb, FONT_SMALL, "ChatFontNormal")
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

local function setLocked(eb, s)
  eb.waText = s
  eb.waBusy = true
  call(eb, "SetText", s)
  eb.waBusy = false
  call(eb, "SetCursorPosition", 0)
end

-- 크기 조절 손잡이 그림: 게임 내장 채팅 창 크기 조절 그림(대각선 줄 세 개)을 쓴다. 이 클라이언트의 다른 애드온이 같은 그림을 쓰는 것을 확인했다
-- [관찰: GodJohnsonGoldBorder/QuestTrackerSettings248.lua]. 누름·마우스 올림 그림도 같은 폴더의 내장 그림. 색은 테마 토큰 grip 이라 종족색을 따른다.
-- 그림을 못 읽으면 예전의 색 판(backdrop)으로 돌아가 손잡이가 사라지지 않는다. 반환: 그림을 썼는가
local GRIP_UP = "Interface\\ChatFrame\\UI-ChatIM-SizeGrabber-Up"
local GRIP_DOWN = "Interface\\ChatFrame\\UI-ChatIM-SizeGrabber-Down"
local GRIP_HI = "Interface\\ChatFrame\\UI-ChatIM-SizeGrabber-Highlight"
local function gripArt(btn)
  local ok, tex = call(btn, "CreateTexture", nil, "ARTWORK")
  if ok and tex then
    call(tex, "SetAllPoints", btn)
    local okt, res = call(tex, "SetTexture", GRIP_UP)
    if okt and res ~= false then
      skin(tex, function(o) local c = C.grip; if c then call(o, "SetVertexColor", c[1], c[2], c[3], 1) end end)
      call(btn, "SetPushedTexture", GRIP_DOWN)
      call(btn, "SetHighlightTexture", GRIP_HI)
      btn.waGripTex = tex
      return true
    end
    call(tex, "Hide")
  end
  call(btn, "SetBackdrop", { bgFile = WHITE })
  skinBg(btn, "grip")
  return false
end

-- 다른 UI 파일이 가져다 쓰는 공용 도구와 상수
U.kit = {
  call = call,
  has = has,
  fontPath = fontPath,
  setFont = setFont,
  makeText = makeText,
  makeFrame = makeFrame,
  backdrop = backdrop,
  skin = skin,
  skinBg = skinBg,
  colorOf = colorOf,
  makeButton = makeButton,
  makeLink = makeLink,
  setEnabled = setEnabled,
  show = show,
  num = num,
  ago = ago,
  dot = dot,
  setBtnText = setBtnText,
  lockEdit = lockEdit,
  gripArt = gripArt,
  setLocked = setLocked,
  FONT = FONT,
  FONT_TITLE = FONT_TITLE,
  FONT_SMALL = FONT_SMALL,
  WHITE = WHITE,
  HEADER_H = HEADER_H,
  SHIELD_TOP = SHIELD_TOP,
  PAD = PAD,
  Y_STATUS = Y_STATUS,
  Y_USAGE = Y_USAGE,
  Y_INPUT = Y_INPUT,
  Y_CHIPS = Y_CHIPS,
  Y_PREVIEW = Y_PREVIEW,
  ROW_STATUS = ROW_STATUS,
  ROW_USAGE = ROW_USAGE,
  ROW_INPUT = ROW_INPUT,
  ROW_CHIPS = ROW_CHIPS,
  ROW_PREVIEW = ROW_PREVIEW,
  C = C,
  CHIP = CHIP,
}

-- 테마가 바뀌면(설정, 종족·진영을 뒤늦게 읽음) C 를 새 값으로 채우고 등록된 위젯을 다시 칠한다.
-- 그 뒤 창이 보여 주는 값(투명 모드 알파, 선택 항목, 슬롯 글자 색 등)은 A.OnThemeChanged(Window.lua)가 다시 그린다.
function U.kit.retheme()
  fillC((T.Current()))
  for obj, fn in pairs(skins) do pcall(fn, obj) end
  if type(A.OnThemeChanged) == "function" then pcall(A.OnThemeChanged) end
end
T.OnChange(function() U.kit.retheme() end)

-- 등록된 글자 칸을 모두 다시 SetFont 하고, 글자 폭이 달라지므로 창 배치와 말풍선을 다시 계산한다.
function U.kit.refont()
  fontUsed = nil
  for obj, e in pairs(fonts) do applyFont(obj, e.size, e.fallback, e.symbol) end
  if type(A.Layout) == "function" then pcall(A.Layout) end
  if type(A.OnThemeChanged) == "function" then pcall(A.OnThemeChanged) end   -- 상태 줄과 설정 화면 문구 갱신
end

-- 글꼴 선택(저장 + 즉시 반영). v = "wask" | "game". 잘못된 값이면 false. 기본값(game)은 저장하지 않는다.
function U.kit.setFontSetting(v)
  if v ~= "wask" and v ~= "game" then return false end
  A.DB().font = (v == "wask") and "wask" or nil
  U.kit.refont()
  return true
end

function U.kit.fontSetting() return fontSetting() end

-- 슬래시 입력 -> "wask" | "game" | nil
function U.kit.parseFontChoice(s)
  s = string.lower(string.gsub(tostring(s or ""), "%s", ""))
  if s == "wask" or s == "와스크" or s == "wanted" then return "wask" end
  if s == "game" or s == "게임" or s == "전체" or s == "공통" or s == "전체공통" or s == "default" or s == "기본" then return "game" end
  return nil
end

-- 지금 상태 한 줄(설정 화면, 슬래시). 실제로 적용된 단계를 보고한다(저장값만 읽지 않는다).
function U.kit.fontStatusText()
  if fontSetting() == "game" then return L("전체 공통 글꼴 (게임 전역 글꼴을 따름)") end
  if fontUsed == "game" or fontUsed == "object" then
    return L("와스크 글꼴을 읽지 못해 게임 글꼴을 쓰는 중")
  end
  return L("와스크 글꼴 (Wanted Sans, 대시보드와 같음)")
end
