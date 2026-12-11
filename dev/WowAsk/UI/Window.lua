-- WowAsk UI/Window: 창 골격(BuildWindow), 레이아웃(A.Layout/A.ChatRect), 표시 갱신(A.Refresh), 열기/전송 핸들러. 공용 도구(call, makeFrame, 색 표 등)는 UI/Kit.lua 가 A.ui.kit 으로 내놓는다.
local _, A = ...
local S = A.state
local U = A.ui
local K = U.kit
local L = A.L
local call, has, makeText, makeFrame, backdrop, makeButton, setEnabled, show, num, FONT = K.call, K.has, K.makeText, K.makeFrame, K.backdrop, K.makeButton, K.setEnabled, K.show, K.num, K.FONT
local FONT_TITLE, FONT_SMALL, WHITE, HEADER_H, SHIELD_TOP, PAD, Y_STATUS, Y_INPUT, Y_CHIPS = K.FONT_TITLE, K.FONT_SMALL, K.WHITE, K.HEADER_H, K.SHIELD_TOP, K.PAD, K.Y_STATUS, K.Y_INPUT, K.Y_CHIPS
local Y_PREVIEW, ROW_STATUS, ROW_INPUT, ROW_CHIPS, ROW_PREVIEW, C = K.Y_PREVIEW, K.ROW_STATUS, K.ROW_INPUT, K.ROW_CHIPS, K.ROW_PREVIEW, K.C

---------------------------------------------------------------------------
-- 퀘스트 고르기(UI/QuestPicker.lua)는 TOC 에 새로 추가된 파일이라 /reload 만으로는 로드되지 않는다(클라이언트 재시작 필요).
-- 없으면 창은 그대로 만들어지고 이 버튼과 팝업만 빠진다.
---------------------------------------------------------------------------
local INPUT_PAD_H, INPUT_PAD_V, INPUT_MIN_CHAT = 6, 5, 120   -- 입력 칸 안쪽 여백, 줄이 늘어나도 남겨 두는 대화 영역 최소 높이
A.INPUT_MAX_LINES = 8

local function qpCall(name, ...)
  local fn = A[name]
  if type(fn) == "function" then return fn(...) end
  return nil
end

-- 구독 사용량 줄(UI/Usage.lua)도 TOC 에 새로 추가된 파일이다. 없으면 창은 그대로 만들어지고 이 줄만 빠진다.
local function usageCall(name, ...)
  local fn = A[name]
  if type(fn) == "function" then
    local ok, err = pcall(fn, ...)
    if not ok then A.ReportError(err) end
  end
end

---------------------------------------------------------------------------
-- 창 크기
---------------------------------------------------------------------------
-- 최대 크기는 창 좌표 단위(UIParent 단위 / 크기 단계 배율). 대에서는 같은 화면 90% 안에 들도록 작아진다.
function A.MaxSize()
  local p = A.G("UIParent")
  local w = num(call(p, "GetWidth")) or 1600
  local h = num(call(p, "GetHeight")) or 1000
  local s = A.ScaleFactor()
  return math.floor(w * 0.9 / s), math.floor(h * 0.9 / s)
end

---------------------------------------------------------------------------
-- 창 크기 단계 (소/중/대, 계약 11.2): 메인 창 하나에 SetScale. 설정 창·대화 목록·확인 팝업·가림막은 모두 이 창의 자식이라 같이 커진다.
-- 실행 아이콘(UIParent 직속, pos2 는 아이콘 자신의 단위)은 제외한다. 저장 WowAskDB.scaleStep = "s" | "l" (중은 저장하지 않는다, 그 밖의 값은 중).
---------------------------------------------------------------------------
local function stepIndex(id)
  for i, st in ipairs(A.SCALE_STEPS) do if st.id == id then return i end end
  return nil
end

function A.ScaleStep()
  local v = A.DB().scaleStep
  if type(v) == "string" and stepIndex(v) then return v end
  return A.SCALE_DEFAULT
end

function A.ScaleStepInfo(id)
  return A.SCALE_STEPS[stepIndex(id or A.ScaleStep()) or stepIndex(A.SCALE_DEFAULT)]
end

function A.ScaleFactor() return A.ScaleStepInfo().factor end

function A.NextScaleStep(id)
  local i = stepIndex(id or A.ScaleStep()) or stepIndex(A.SCALE_DEFAULT)
  return A.SCALE_STEPS[i % #A.SCALE_STEPS + 1].id
end

-- 크기 버튼 고정점: 버튼 오른쪽 끝(세로는 가운데)의 위치를 창 오른쪽 끝·위쪽 끝에서 잰 거리(프레임 단위)로 돌려준다.
-- 실제 앵커(설정 버튼 TOPRIGHT -> 창, 크기 버튼 TOPRIGHT -> 설정 버튼 TOPLEFT)와 폭에서 계산한다. 하나라도 못 읽으면 창 오른쪽 위 모서리(0, 0).
-- 오른쪽 끝을 고정하면 배율이 바뀌어도 버튼 위 지점은 오른쪽(설정 버튼 쪽)으로 움직이지 않는다: 확대에서는 모두 버튼 위에 남고, 축소에서는 버튼 위에 남거나 왼쪽 제목 줄로 간다.
function A.ScaleButtonAnchor()
  local sb, cb = U.setBtn, U.scaleBtn
  local ok1, _, _, _, sx, sy = call(sb, "GetPoint", 1)
  local ok2, _, _, _, cx, cy = call(cb, "GetPoint", 1)
  local sw, ch = num(call(sb, "GetWidth")), num(call(cb, "GetHeight"))
  if not (ok1 and ok2 and type(sx) == "number" and type(sy) == "number" and type(cx) == "number" and type(cy) == "number" and sw and ch) then return 0, 0 end
  return -sx + sw - cx, -sy - cy + ch / 2
end

-- 단계를 창에 반영한다. 크기 버튼 오른쪽 끝을 화면에서 제자리에 두어(연달아 눌러도 커서가 설정 버튼으로 넘어가지 않게) 앵커를 다시 잡고,
-- 최대 크기를 새 단위로 다시 맞춘 뒤 화면 밖이면 안으로 옮기고 위치를 새 단위로 저장한다(화면 끝에 닿으면 보정이 고정점보다 우선). Layout/OnShow/Refresh 에서는 부르지 않는다.
-- 화면에 맞춰 줄이는 것은 표시만 한다: 저장 크기(WowAskDB.size)는 그대로 두고, 단계를 바꿀 때마다 저장 크기에서 다시 맞춘다.
-- U.scaleFit 은 배율·한계·크기를 바꾸는 동안(엔진이 OnSizeChanged 를 동기로 쏠 수 있는 구간 전체) 켜고, 오류가 나도 반드시 끈다.
local function fitScale(f, s1)
  call(f, "SetScale", s1)
  local mw, mh = A.MaxSize()
  if has(f, "SetResizeBounds") then call(f, "SetResizeBounds", A.MIN_W, A.MIN_H, mw, mh)
  else call(f, "SetMaxResize", mw, mh) end
  local cw, ch = A.SavedSize()
  if cw ~= U.w or ch ~= U.h then
    call(f, "SetSize", cw, ch)
    A.OnResized()
  end
end

function A.ApplyScale()
  local f = U.frame
  if not f then return end
  if U.drag and type(A.DragEnd) == "function" then A.DragEnd() end
  if U.engineDrag then call(f, "StopMovingOrSizing"); U.engineDrag = nil; U.dragging = false end   -- 엔진 폴백 이동·크기조절도 멈춘다
  local s1 = A.ScaleFactor()
  local s0 = num(call(f, "GetScale")) or 1
  local l, b = num(call(f, "GetLeft")), num(call(f, "GetBottom"))
  local w0, h0 = num(call(f, "GetWidth")) or U.w, num(call(f, "GetHeight")) or U.h
  if not (l and b) then   -- 사각형을 못 읽으면 저장 위치로 계산(없으면 앵커를 그대로 두고 배율만 바꾼다)
    local pos = A.DB().pos
    if type(pos) == "table" and type(pos.x) == "number" and type(pos.y) == "number" then l, b = pos.x, pos.y end
  end
  local rx, ty = A.ScaleButtonAnchor()
  U.scaleFit = true   -- OnResized 가 화면에 맞춘 크기를 저장하지 않게
  local ok, err = pcall(fitScale, f, s1)
  U.scaleFit = nil
  if not ok then A.ReportError(err) end
  if l and b and w0 and h0 then
    -- 크기 버튼 오른쪽 끝의 UIParent 좌표(= 프레임 좌표 x 배율)를 유지
    local px, py = (l + w0 - rx) * s0, (b + h0 - ty) * s0
    local x, y = px / s1 - U.w + rx, py / s1 - U.h + ty
    local sw, sh = A.ScreenSize(f)
    x, y = A.ClampPos(x, y, U.w, U.h, sw, sh)
    call(f, "ClearAllPoints")
    call(f, "SetPoint", "BOTTOMLEFT", A.G("UIParent"), "BOTTOMLEFT", x, y)
    A.DB().pos = { x = x, y = y }
  elseif type(A.EnsureOnScreen) == "function" then
    A.EnsureOnScreen(f)
  end
end

local function pct(st) return math.floor(st.factor * 100 + 0.5) .. "%" end

-- 제목 줄 크기 버튼 문구: 단계 이름 없이 배율만(`90%` `100%` `125%`). 답변 팝업의 배율 버튼과 같은 모양
local function scaleLabel() return pct(A.ScaleStepInfo()) end

-- 단계 지정(저장 + 즉시 반영). 잘못된 값이면 false. 창이 아직 없어도 저장해 두면 창을 만들 때 적용된다.
function A.SetScaleStep(id)
  if type(id) ~= "string" or not stepIndex(id) then return false end
  A.DB().scaleStep = (id ~= A.SCALE_DEFAULT) and id or nil
  A.ApplyScale()
  K.setBtnText(U.scaleBtn, scaleLabel())
  return true
end

function A.CycleScaleStep() return A.SetScaleStep(A.NextScaleStep()) end

function A.ScaleStatusText()
  local st = A.ScaleStepInfo()
  return L(st.label) .. " (" .. pct(st) .. ")"
end

-- 슬래시 입력 -> 단계 id | "next" | nil
local SCALE_ALIAS = { ["소"] = "s", s = "s", small = "s", ["작게"] = "s", ["중"] = "m", m = "m", medium = "m", ["보통"] = "m", ["기본"] = "m",
  ["대"] = "l", l = "l", large = "l", ["크게"] = "l", ["다음"] = "next", next = "next" }
function A.ParseScaleChoice(s)
  return SCALE_ALIAS[string.lower(string.gsub(tostring(s or ""), "%s", ""))]
end

-- /wask 크기 [소|중|대|다음]: 값이 없으면 상태와 사용법
function A.ScaleSlash(arg)
  if arg == nil or arg == "" then
    A.Print(L("창 크기 - %s | 사용법: /wask 크기 소 | 중 | 대 | 다음 (제목 줄 `크기` 버튼과 같음, 소 90%% · 중 100%% · 대 125%%)", A.ScaleStatusText()))
    return
  end
  local v = A.ParseScaleChoice(arg)
  if not v then A.Print(L("알 수 없는 값입니다: %s (소, 중, 대, 다음)", arg)); return end
  if v == "next" then A.CycleScaleStep() else A.SetScaleStep(v) end
  A.Print(L("창 크기 - %s", A.ScaleStatusText()))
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
-- 창 이동/크기조절: 엔진 StartMoving/StartSizing 대신 UI/Drag.lua 의 커서 델타 방식을 쓴다 (마우스 다운에서 시작, 업/드래그 정지/숨김/
-- OnUpdate 의 버튼 상태 확인으로 종료). 제목 줄 bar 와 창 본체 f 와 grip 이 같은 핸들러를 공유한다. 층(strata/level/Raise)은 건드리지 않는다.
-- 엔진 API 로 커서/스케일/사각형을 읽지 못하면(A.DragBegin 이 false) 엔진 방식(앵커 절대화 + StartMoving/StartSizing)으로 폴백한다.
local function hasDrag() return type(A.DragBegin) == "function" and type(A.DragEnd) == "function" end

local function saveRect(f, changed, l, b)
  if not changed then return end
  if type(l) == "number" and type(b) == "number" then A.DB().pos = { x = l, y = b } end
end

-- 폴백 전용: 시작 전에 앵커를 UIParent BOTTOMLEFT 절대 좌표로 바꾼다
local function normalizeAnchor(f)
  local p = A.G("UIParent")
  local _, l = call(f, "GetLeft")
  local _, b = call(f, "GetBottom")
  if type(l) == "number" and type(b) == "number" and p then
    call(f, "ClearAllPoints")
    call(f, "SetPoint", "BOTTOMLEFT", p, "BOTTOMLEFT", l, b)
    return true
  end
  return false
end

local function engineStop(f)
  call(f, "StopMovingOrSizing")
  U.engineDrag = nil
  local _, l = call(f, "GetLeft")
  local _, b = call(f, "GetBottom")
  saveRect(f, true, num(true, l), num(true, b))
end

-- soft: OnDragStart(엔진 지연 이벤트)에서 불렸을 때. 마우스 다운으로 이미 시작했다면 그대로 둔다.
function A.DragStart(soft, who)
  local f = U.frame
  if not f then return end
  if U.engineDrag then engineStop(f) end   -- 이전 폴백 이동의 정지 이벤트가 오지 않았어도 막히지 않게
  if hasDrag() and A.DragBegin(f, "move", saveRect, soft, nil, who or "f") then U.dragging = true; return end
  U.dragging, U.engineDrag = true, true
  call(f, "SetClampedToScreen", true)   -- 폴백(엔진 이동)은 엔진 클램프를 쓴다
  normalizeAnchor(f)
  call(f, "StartMoving")
  if hasDrag() then A.DragDebugNote(L("move 폴백(StartMoving)"), f) end
end

function A.DragStop()
  local f = U.frame
  if not f then return end
  if U.drag and hasDrag() then A.DragEnd() elseif U.engineDrag then engineStop(f) end
  U.dragging = false
end

-- 크기조절 손잡이: 오른쪽 아래 모서리를 커서에 맞추고 왼쪽 위는 고정
function A.SizeStart()
  local f = U.frame
  if not f then return end
  if U.engineDrag then engineStop(f) end
  if hasDrag() and A.DragBegin(f, "size", saveRect, nil, nil, "grip") then U.dragging = true; return end
  U.dragging, U.engineDrag = true, true
  call(f, "SetClampedToScreen", true)
  call(f, "StartSizing", "BOTTOMRIGHT")
  if hasDrag() then A.DragDebugNote(L("size 폴백(StartSizing)"), f) end
end

function A.SizeStop()
  local f = U.frame
  if not f then return end
  if U.drag and hasDrag() then A.DragEnd() elseif U.engineDrag then call(f, "StopMovingOrSizing"); U.engineDrag = nil end
  U.dragging = false
  A.OnResized()
end

-- 저장된 위치 복원 (없으면 CENTER 기본값). 해상도/UI 스케일이 바뀌어 화면 밖이 되지 않게 현재 화면 안으로 보정한다.
local function restorePos(f, parent)
  local pos = A.DB().pos
  if type(pos) == "table" and type(pos.x) == "number" and type(pos.y) == "number" then
    local x, y = pos.x, pos.y
    if type(A.ScreenSize) == "function" and type(A.ClampPos) == "function" then
      local sw, sh = A.ScreenSize(f)
      x, y = A.ClampPos(pos.x, pos.y, U.w, U.h, sw, sh)
    end
    call(f, "ClearAllPoints")
    call(f, "SetPoint", "BOTTOMLEFT", parent, "BOTTOMLEFT", x, y)
    return true
  end
  return false
end

-- 원판 하나: 흰 원판에 게임 내장 원형 마스크(CreateMaskTexture + AddMaskTexture)를 걸고 테마 색을 칠한다.
-- 마스크 API 가 없거나 마스크 그림을 못 읽으면 네모 판이 되므로 숨기고 nil 을 돌려준다(아이콘만 남는다). sub = OVERLAY 안의 그리는 순서
local function logoDisc(parent, anchor, sub, d, token)
  local ok, tex = call(parent, "CreateTexture", nil, "OVERLAY", nil, sub)
  if not (ok and tex) then return nil end
  call(tex, "SetSize", d, d)
  call(tex, "SetPoint", "CENTER", anchor, "TOPLEFT", A.LOGO_D / 2 - A.LOGO_OUT, -(A.LOGO_D / 2 - A.LOGO_OUT))
  call(tex, "SetTexture", WHITE)
  K.skin(tex, function(o) local c = C[token]; if c then call(o, "SetVertexColor", c[1], c[2], c[3], c[4] or 1) end end)
  local okm, mask = call(parent, "CreateMaskTexture", nil, "ARTWORK")
  local masked = false
  if okm and mask then
    call(mask, "SetAllPoints", tex)
    local okt, res = call(mask, "SetTexture", A.LOGO_MASK, "CLAMPTOBLACKADDITIVE", "CLAMPTOBLACKADDITIVE")
    if okt and res ~= false then masked = call(tex, "AddMaskTexture", mask) and true or false end
  end
  if not masked then call(tex, "Hide"); return nil end
  return tex
end

-- 제목 줄 왼쪽 위 원형 로고(메달리온): 동전처럼 겹친 원판 넷(금색 바깥 테두리 > 어두운 홈 > 어두운 금색 안쪽 선 > 바탕) 위에 브랜드 아이콘.
-- 아이콘도 같은 원형 마스크로 자르고 방패 말풍선의 안쪽(파란 바탕과 W)만 원에 꽉 차게 보인다(모서리와 꼬리는 원 밖이라 잘린다).
-- 마스크를 쓸 수 없으면 원판 없이 작은 아이콘(A.LOGO_ICON, 마스크 없음)만 같은 자리에 남는다. 아이콘 그림이 없으면 전체(테두리 포함)를 숨긴다.
-- 창 왼쪽 위 모서리에 걸쳐 일부가 창 밖으로 나온다. 마우스를 받는 프레임이 없어 제목 줄 이동에 영향이 없다.
-- 전부 제목 줄(header 층) 안의 OVERLAY 텍스처다: 제목 줄 밑줄(OVERLAY 하위 0)보다 위에 그려 밑줄이 원을 가로지르지 않는다. 새 층이나 프레임이 없다.
-- U.logo = 아이콘, U.logoRing = 바깥 테두리, U.logoField = 바탕(맨 안쪽 원판), U.logoDiscs = 원판 전부(마스크를 쓸 수 없으면 비어 있다)
A.LOGO_ART = A.LOGO_D - 2 * A.LOGO_RING                      -- 마스크가 걸린 아이콘의 지름(바탕 원과 같다)
A.LOGO_ART_COORD = { 0.16, 0.84, 0.11, 0.79 }                 -- 아이콘 그림에서 잘라 쓰는 범위(좌, 우, 위, 아래): 말풍선 안쪽의 W 가 원 중앙에 오도록
A.LOGO_DISCS = { { A.LOGO_D, "frameHi" }, { A.LOGO_D - 5, "bg" }, { A.LOGO_D - 7, "border" }, { A.LOGO_ART, "bar" } }   -- 지름, 색 토큰(바깥 -> 안)
local function buildLogo(parent, f)
  U.logoDiscs = {}
  for i, d in ipairs(A.LOGO_DISCS) do
    local disc = logoDisc(parent, f, i, d[1], d[2])
    if not disc then                                          -- 이 클라이언트에서 마스크가 안 된다: 만든 원판은 모두 숨기고 아이콘만
      for _, x in ipairs(U.logoDiscs) do call(x, "Hide") end
      U.logoDiscs = {}
      break
    end
    U.logoDiscs[i] = disc
  end
  U.logoRing, U.logoField = U.logoDiscs[1], U.logoDiscs[#A.LOGO_DISCS]
  local okl, logo = call(parent, "CreateTexture", nil, "OVERLAY", nil, #A.LOGO_DISCS + 1)
  if not (okl and logo) then return end
  local okt, res = call(logo, "SetTexture", A.BRAND_ICON)
  if okt and res == false then
    call(logo, "Hide")
    for _, x in ipairs(U.logoDiscs) do call(x, "Hide") end
    U.logo = logo
    return
  end
  local masked = false
  if U.logoField then                                          -- 원판이 만들어졌다 = 이 클라이언트에서 마스크가 된다
    local okm, mask = call(parent, "CreateMaskTexture", nil, "ARTWORK")
    if okm and mask then
      call(mask, "SetAllPoints", logo)
      local okk, r2 = call(mask, "SetTexture", A.LOGO_MASK, "CLAMPTOBLACKADDITIVE", "CLAMPTOBLACKADDITIVE")
      if okk and r2 ~= false then masked = call(logo, "AddMaskTexture", mask) and true or false end
    end
  end
  local size = masked and A.LOGO_ART or A.LOGO_ICON
  call(logo, "SetSize", size, size)
  if masked then local c = A.LOGO_ART_COORD; call(logo, "SetTexCoord", c[1], c[2], c[3], c[4]) end
  call(logo, "SetPoint", "CENTER", f, "TOPLEFT", A.LOGO_D / 2 - A.LOGO_OUT, -(A.LOGO_D / 2 - A.LOGO_OUT))
  U.logo = logo
end

-- 제목 줄: 로고, 제목, 닫기 X, 투명 모드, 설정, 크기 단계, 캐릭터 줄
local function buildTitleBar(f)
  local bar = makeFrame("Frame", nil, f, { "BackdropTemplate" }, "header")
  if bar then
    call(bar, "SetPoint", "TOPLEFT", f, "TOPLEFT", 1, -1)
    call(bar, "SetPoint", "TOPRIGHT", f, "TOPRIGHT", -1, -1)
    call(bar, "SetHeight", 30)
    call(bar, "SetBackdrop", { bgFile = WHITE })
    K.skinBg(bar, "bar")
    call(bar, "EnableMouse", true)
    call(bar, "RegisterForDrag", "LeftButton")
    call(bar, "SetScript", "OnMouseDown", function(_, button) A.ZRaise(); if button == "LeftButton" then A.DragStart(false, "bar") end end)
    call(bar, "SetScript", "OnMouseUp", function() A.DragStop() end)
    call(bar, "SetScript", "OnDragStart", function() A.DragStart(true, "bar") end)
    call(bar, "SetScript", "OnDragStop", function() A.DragStop() end)
    U.titleBar = bar
  end
  -- 제목 줄 아래 선(2px): 종족·진영 강조색. 색이 없는 팔레트(Alliance 기본)에서는 숨긴다.
  local okb, line = call(bar or f, "CreateTexture", nil, "OVERLAY")
  if okb and line then
    call(line, "SetPoint", "BOTTOMLEFT", bar or f, "BOTTOMLEFT", 0, 0)
    call(line, "SetPoint", "BOTTOMRIGHT", bar or f, "BOTTOMRIGHT", 0, 0)
    call(line, "SetHeight", 2)
    call(line, "SetTexture", WHITE)
    K.skin(line, function(o)
      local c = C.barLine
      if c then call(o, "SetVertexColor", c[1], c[2], c[3], c[4] or 1); call(o, "Show") else call(o, "Hide") end
    end)
    U.titleLine = line
  end
  buildLogo(bar or f, f)
  U.title = makeText(bar or f, FONT_TITLE, "title")
  call(U.title, "SetPoint", "TOPLEFT", f, "TOPLEFT", A.TITLE_X, -7)
  call(U.title, "SetText", L("와스크") .. A.NAME_TAG)   -- dev 변형만 "와스크 (dev)"
  -- 부제 (24.4): 작은 글씨 Wow Ask
  U.subtitle = makeText(bar or f, FONT_SMALL, "dim")
  call(U.subtitle, "SetPoint", "BOTTOMLEFT", U.title, "BOTTOMRIGHT", 6, 1)
  call(U.subtitle, "SetText", "Wow Ask")
  U.closeX = makeFrame("Button", A.GName("CloseX"), bar or f, { "UIPanelCloseButton" }, "header", 1)
  call(U.closeX, "SetPoint", "TOPRIGHT", f, "TOPRIGHT", 0, 0)
  call(U.closeX, "SetScript", "OnClick", function() call(U.frame, "Hide") end)
  -- 대화 스레드 (24.4): 목록 접기 탭(패널 옆, 창 직속; 목록 패널은 대화 영역 옆에서 만든다)
  A.BuildThreadBar(f)
  -- 설정 버튼: 설정 창(기본 탭)
  U.setBtn = makeButton(bar or f, A.GName("SettingsButton"), L("설정"), A.Lang() == "en" and 64 or 48, 22, "header", 1)   -- 영어 `Settings` 는 48 에 들어가지 않는다
  call(U.setBtn, "SetPoint", "TOPRIGHT", f, "TOPRIGHT", -36 - 84 - 4, -4)
  call(U.setBtn, "SetScript", "OnClick", function() A.ToggleSettings() end)
  -- 크기 단계 버튼: 설정 버튼 바로 왼쪽 6px(설정 버튼 기준 상대 앵커라 다른 제목 줄 버튼이 빠져도 따라간다). 누를 때마다 소 -> 중 -> 대 -> 소
  U.scaleBtn = makeButton(bar or f, A.GName("ScaleButton"), scaleLabel(), A.SCALE_BTN_W, 22, "header", 1)
  call(U.scaleBtn, "SetPoint", "TOPRIGHT", U.setBtn, "TOPLEFT", -A.SCALE_BTN_GAP, 0)
  call(U.scaleBtn, "SetScript", "OnClick", function() A.CycleScaleStep() end)
  call(U.scaleBtn, "SetScript", "OnEnter", function(self)
    local tt = A.G("GameTooltip")
    if tt then
      local nxt = A.ScaleStepInfo(A.NextScaleStep())
      call(tt, "SetOwner", self, "ANCHOR_BOTTOM")
      call(tt, "SetText", L("창 크기: %s", A.ScaleStatusText()))
      call(tt, "AddLine", L("누르면 %s(%s)로 바뀝니다. 소 -> 중 -> 대 순서로 돕니다.", L(nxt.label), pct(nxt)), 1, 1, 1, true)
      call(tt, "AddLine", L("와스크 창 전체(설정 창, 대화 목록 포함)를 키우거나 줄입니다. /wask 크기 소|중|대"), 0.5, 0.8, 1, true)
      call(tt, "Show")
    end
  end)
  call(U.scaleBtn, "SetScript", "OnLeave", function() call(A.G("GameTooltip"), "Hide") end)
  -- 투명 모드(내부 이름 ghost) 켜기/해제: 제목 줄 버튼은 고스트 중에도 마우스가 켜져 있어 같은 버튼으로 해제한다
  U.ghostBtn = makeButton(bar or f, A.GName("GhostButton"), L("투명 모드"), 84, 22, "header", 1)
  call(U.ghostBtn, "SetPoint", "TOPRIGHT", f, "TOPRIGHT", -36, -4)
  call(U.ghostBtn, "SetScript", "OnClick", function() A.ToggleGhost() end)   -- 켜진 동안 라벨은 '투명 해제'
  call(U.ghostBtn, "SetScript", "OnEnter", function(self)
    local tt = A.G("GameTooltip")
    if tt then
      call(tt, "SetOwner", self, "ANCHOR_BOTTOM")
      if U.ghost then
        call(tt, "SetText", L("투명 모드 해제"))
      else
        call(tt, "SetText", L("창을 반투명하게 하고 클릭이 창을 통과합니다. 이동하며 글을 읽을 때 쓰세요."))
        call(tt, "AddLine", L("해제: 이 버튼(제목 줄) 또는 /wfa ghost"), 0.5, 0.8, 1)
      end
      call(tt, "Show")
    end
  end)
  call(U.ghostBtn, "SetScript", "OnLeave", function() call(A.G("GameTooltip"), "Hide") end)
  U.char = makeText(f, FONT_SMALL, "dim")
  call(U.char, "SetPoint", "TOPLEFT", f, "TOPLEFT", A.TITLE_X, -40)   -- 로고(원형, 아래로 y -46 까지) 오른쪽
end

-- 대화 영역(스크롤), 스레드 패널, 스크롤바, '새 답변' 버튼
local function buildChatArea(f)
  U.scroll = makeFrame("ScrollFrame", A.GName("Scroll"), f, { "BackdropTemplate" }, "chat")
  backdrop(U.scroll, "chatBg", "chatBorder")
  U.content = makeFrame("Frame", A.GName("ScrollContent"), U.scroll, {})
  call(U.scroll, "SetScrollChild", U.content)
  A.ApplyZ(U.content, "chat", 1)   -- SetScrollChild 가 level 을 바꿀 수 있어 다시 고정 (말풍선은 이 층의 +2)
  call(U.scroll, "EnableMouseWheel", true)
  call(U.scroll, "SetScript", "OnMouseWheel", function(_, delta) A.ScrollBy(-(delta or 0) * 48) end)
  U.scrollPos, U.maxScroll = 0, 0
  A.BuildThreadPanel(f)   -- 좌측 세로 대화 목록 (controls 층)
  -- 스크롤바 (직접 만든 얇은 트랙 + 썸, controls 층: 말풍선 위, 설정 창/가림막 아래)
  A.BuildScrollBar(f)
  U.newBtn = makeButton(f, A.GName("NewButton"), L("↓ 새 답변"), 110, 22, "float")
  call(U.newBtn, "SetScript", "OnClick", function() A.ScrollToBottom() end)
  call(U.newBtn, "Hide")
end

-- 추천 질문 칩
local function buildChips(f)
  U.chips = {}
  U.chipOrder = {
    { key = "hunt", label = A.N("추천 사냥터"), w = 130, intent = "hunt" },
    { key = "growth", label = A.N("다음 레벨 성장"), w = 150, intent = "growth" },
    { key = "ex1", label = A.N("지금 위치에서 할 퀘스트"), w = 210, text = A.N("지금 위치에서 할 퀘스트"), example = true },
    { key = "ex2", label = A.N("이 직업의 다음 목표"), w = 190, text = A.N("이 직업의 다음 목표"), example = true },
  }
  for _, c in ipairs(U.chipOrder) do
    local b = makeButton(f, A.GName("Chip_") .. c.key, L(c.label), c.w, ROW_CHIPS, "controls")
    call(b, "SetScript", "OnClick", function() A.OnChip(c) end)
    U.chips[c.key] = b
  end
end

-- 입력 줄과 옵션
local function buildInputRow(f)
  -- 여러 줄 입력: 템플릿(InputBoxTemplate)의 테두리 그림은 한 줄 높이라 쓰지 않고 와스크 테두리를 칠한다. Enter = 전송, Shift+Enter = 줄바꿈,
  -- 줄 수만큼 높이가 자란다(A.UpdateInputRows, 최대 A.INPUT_MAX_LINES 줄).
  U.input = makeFrame("EditBox", A.GName("Input"), f, { "BackdropTemplate" }, "controls")
  if U.input then
    call(U.input, "SetMultiLine", true)
    call(U.input, "SetTextInsets", INPUT_PAD_H, INPUT_PAD_H, INPUT_PAD_V, INPUT_PAD_V)
    backdrop(U.input, "chipBg", "botBorder")
    U.inputMeasure = makeText(f, FONT, nil)   -- 줄 수를 재는 숨긴 글자(입력줄과 같은 글꼴, 줄바꿈 켬)
    if U.inputMeasure then call(U.inputMeasure, "SetWordWrap", true); call(U.inputMeasure, "Hide") end
    call(U.input, "SetAutoFocus", false)
    call(U.input, "SetMaxLetters", A.INPUT_RAW_MAX)   -- 원문 상한(링크 이스케이프 포함). 질문 200자는 A.OnInputTextChanged 가 평문으로 센다
    K.setFont(U.input, FONT, "ChatFontNormal")   -- 글꼴 결정은 Kit 한 곳(와스크 글꼴 -> 게임 글꼴 -> 글꼴 객체)
    call(U.input, "SetScript", "OnEnterPressed", function() A.InputEnter() end)
    call(U.input, "SetScript", "OnEscapePressed", function(self)
      if qpCall("SuggestOpen") then qpCall("SuggestHide"); return end   -- 이름 추천이 열려 있으면 ESC 한 번에 추천만 닫는다
      if qpCall("QuestPickerOpen") then qpCall("CloseQuestPicker"); return end   -- 퀘스트 팝업이 열려 있으면 ESC 한 번에 팝업만 닫는다
      if qpCall("SelectMenuOpen") then qpCall("CloseSelectMenu"); return end    -- 구독·모델 선택 팝업도 같다
      call(self, "ClearFocus")
    end)
    call(U.input, "SetScript", "OnTextChanged", function() A.OnInputTextChanged() end)
    call(U.input, "SetScript", "OnCursorChanged", function() qpCall("InputNoteCursor") end)   -- 칩을 눌러 포커스가 풀려도 마지막 커서 위치에 넣는다(UI/InputLink.lua)
    call(U.input, "SetScript", "OnEditFocusLost", function() qpCall("InputNoteCursor"); qpCall("SuggestFocusLost") end)
    call(U.input, "SetScript", "OnTabPressed", function() if qpCall("SuggestOpen") then qpCall("SuggestAccept") end end)   -- 이름 추천: Tab = 고른 줄로 바꾸기
    call(U.input, "SetScript", "OnKeyDown", function(_, key)   -- 위/아래 = 추천 줄 고르기(한 줄 입력일 때)
      if key == "UP" then qpCall("SuggestMove", -1) elseif key == "DOWN" then qpCall("SuggestMove", 1) end
    end)
  end
  qpCall("BuildQuestButton", f)   -- 입력 칸 왼쪽 `퀘스트` 버튼 (UI/QuestPicker.lua)
  U.send = makeButton(f, A.GName("SendButton"), L("전송"), 90, ROW_INPUT, "controls")
  call(U.send, "SetScript", "OnClick", function() A.OnSendClick() end)
  U.count = makeText(f, FONT_SMALL, "dim")
  U.info = makeButton(f, A.GName("InfoButton"), "i", 26, 22, "controls")
  call(U.info, "SetScript", "OnClick", function()
    U.previewOpen = not U.previewOpen
    A.Layout()
    A.RefreshSafe()
  end)
  U.preview = makeText(f, FONT_SMALL, "dim")
  call(U.preview, "SetWordWrap", true)
  call(U.preview, "SetJustifyV", "TOP")
end

-- 상태 줄과 크기 조절 손잡이
-- 상태 줄 배치 상수: 슬롯 글 최대 폭 / 알림 기본 x(슬롯 글 폭 + 간격) / 슬롯 리로드 아이콘 크기, 글과의 간격, 안쪽 새로고침 그림 크기
local SLOT_TEXT_W, SLOT_NOTICE_X, SLOT_ICON, SLOT_ICON_GAP, SLOT_ICON_TEX_SIZE = 260, 268, 24, 6, 18
local SLOT_ICON_TEX = "Interface\\Buttons\\UI-RefreshButton"   -- 게임 내장 새로고침 그림(새 파일 없음). 없으면 글자 R 로 자리를 지킨다 [미검증: 이 클라이언트에 있는지]

-- 슬롯 리로드 아이콘의 툴팁: 무슨 버튼인지, 누르면 어떻게 되는지, 전투 중이면 왜 안 되는지
local function slotReloadTip(self)
  local tt = A.G("GameTooltip")
  if not tt then return end
  call(tt, "SetOwner", self, "ANCHOR_TOP")
  local left = A.SlotsLeft()
  call(tt, "SetText", left == 0 and L("채팅 슬롯 소진: 클릭하면 게임을 리로드합니다 (/reload 필요)") or L("채팅 슬롯 소진: 클릭하면 게임을 리로드합니다 (남음 %s/%s)", left, A.SLOT_COUNT))
  call(tt, "AddLine", L("확인 팝업에서 리로드를 확인해야 실제로 리로드합니다."), 1, 1, 1, true)
  if A.InCombat() then call(tt, "AddLine", L("전투 중에는 리로드할 수 없습니다"), C.hot[1], C.hot[2], C.hot[3], true) end
  call(tt, "Show")
end

local function buildSlotReload(f)
  -- 슬롯이 부족할 때(A.SlotLow) 슬롯 글 오른쪽에 나타나는 새로고침 아이콘 하나. 글자는 없고 설명은 툴팁이다.
  -- 눌러도 바로 리로드하지 않고 확인 팝업(A.ConfirmReload)을 거친다.
  local b = makeFrame("Button", A.GName("SlotReloadButton"), f, { "BackdropTemplate" }, "alert")
  U.slotReload = b
  if not b then return end
  call(b, "SetSize", SLOT_ICON, SLOT_ICON)
  backdrop(b, "chipBg", "hot")
  local ok, tex = call(b, "CreateTexture", nil, "ARTWORK")
  if ok and tex then
    call(tex, "SetPoint", "CENTER", b, "CENTER", 0, 0)
    call(tex, "SetSize", SLOT_ICON_TEX_SIZE, SLOT_ICON_TEX_SIZE)
    local okt, res = call(tex, "SetTexture", SLOT_ICON_TEX)
    if not okt or res == false then call(tex, "Hide"); b.waNoTex = true end
    b.waTex = tex
  end
  b.waLetter = makeText(b, FONT_SMALL, "hot")   -- 그림이 없을 때만 쓰는 자리 지킴 글자
  call(b.waLetter, "SetPoint", "CENTER", b, "CENTER", 0, 0)
  call(b.waLetter, "SetText", b.waNoTex and "R" or "")
  call(b, "RegisterForClicks", "LeftButtonUp")
  call(b, "SetMotionScriptsWhileDisabled", true)   -- 전투 중 꺼진 상태에서도 이유를 툴팁으로 보인다
  call(b, "SetScript", "OnClick", function() A.OnSlotReloadClick() end)
  call(b, "SetScript", "OnEnter", slotReloadTip)
  call(b, "SetScript", "OnLeave", function() call(A.G("GameTooltip"), "Hide") end)
  call(b, "Hide")
end

local function buildStatusRow(f)
  U.slots = makeText(f, FONT_SMALL)
  call(U.slots, "SetWordWrap", false)
  U.notice = makeText(f, FONT_SMALL, "link")
  buildSlotReload(f)
  -- 크기 조절 손잡이 (하단 오른쪽)
  U.grip = makeFrame("Button", A.GName("ResizeGrip"), f, { "BackdropTemplate" }, "grip")
  if U.grip then
    call(U.grip, "SetSize", 16, 16)
    call(U.grip, "SetPoint", "BOTTOMRIGHT", f, "BOTTOMRIGHT", -2, 2)
    K.gripArt(U.grip)
    call(U.grip, "EnableMouse", true)
    call(U.grip, "SetScript", "OnMouseDown", function(_, button) A.ZRaise(); if button == nil or button == "LeftButton" then A.SizeStart() end end)
    call(U.grip, "SetScript", "OnMouseUp", function() A.SizeStop() end)
  end
end

-- 상태 줄 배치: 슬롯 글(잰 폭에 맞춘다) -> 부족하면 그 바로 오른쪽에 새로고침 아이콘 -> 알림(기본 x, 아이콘이 더 오른쪽까지 오면 그 오른쪽).
-- 슬롯 글이 바뀔 때마다(A.Refresh) 다시 부른다.
function A.LayoutStatusRow()
  local f = U.frame
  if not f or not U.slots then return end
  local ok, sw = call(U.slots, "GetStringWidth")
  local tw = (ok and type(sw) == "number" and sw > 0) and math.min(SLOT_TEXT_W, math.ceil(sw) + 4) or SLOT_TEXT_W
  call(U.slots, "ClearAllPoints")
  call(U.slots, "SetPoint", "BOTTOMLEFT", f, "BOTTOMLEFT", PAD, Y_STATUS + 5)
  call(U.slots, "SetWidth", tw)
  local nx = PAD + SLOT_NOTICE_X
  if U.slotReload then
    local ix = PAD + tw + SLOT_ICON_GAP
    call(U.slotReload, "ClearAllPoints")
    call(U.slotReload, "SetPoint", "BOTTOMLEFT", f, "BOTTOMLEFT", ix, Y_STATUS)
    if A.SlotLow(A.SlotsLeft()) then nx = math.max(nx, ix + SLOT_ICON + SLOT_ICON_GAP) end
  end
  call(U.notice, "ClearAllPoints")
  call(U.notice, "SetPoint", "BOTTOMLEFT", f, "BOTTOMLEFT", nx, Y_STATUS + 5)
  call(U.notice, "SetSize", math.max(60, (U.w or 0) - nx - PAD - 20), 16)
end

function A.BuildWindow()
  if U.frame then return U.frame end
  local parent = A.G("UIParent")
  local f, tpl = makeFrame("Frame", A.GName("Frame"), parent, { "BackdropTemplate" }, "window")
  if not f then return nil end
  U.frame, U.template = f, tpl
  call(f, "SetScale", A.ScaleFactor())   -- 크기 단계: 저장 크기·위치(프레임 단위)와 최대 크기 계산보다 먼저
  U.w, U.h = A.SavedSize()
  call(f, "SetSize", U.w, U.h)
  call(f, "SetPoint", "CENTER", parent, "CENTER", 0, 0)   -- 저장 위치는 아래 SetMovable 뒤 restorePos 로 덮는다
  -- 화면 경계는 Drag.lua 가 직접 보정한다(A.ClampPos, A.EnsureOnScreen). Drag.lua 가 없을 때(새 TOC 파일인데 /reload 만 한 경우)만 엔진 클램프를 쓴다.
  if not hasDrag() then call(f, "SetClampedToScreen", true) end
  call(f, "SetMovable", true)
  call(f, "SetResizable", true)
  restorePos(f, parent)
  local mw, mh = A.MaxSize()
  if has(f, "SetResizeBounds") then call(f, "SetResizeBounds", A.MIN_W, A.MIN_H, mw, mh)
  else call(f, "SetMinResize", A.MIN_W, A.MIN_H); call(f, "SetMaxResize", mw, mh) end
  call(f, "EnableMouse", true)
  call(f, "RegisterForDrag", "LeftButton")
  call(f, "SetToplevel", false)   -- 클릭만으로 다른 창 위로 올라오지 않게 (층은 A.Z 가 정한다)
  call(f, "SetScript", "OnMouseDown", function(_, button) A.ZRaise(); if button == "LeftButton" then A.DragStart(false, "f") end end)
  call(f, "SetScript", "OnMouseUp", function() A.DragStop() end)
  call(f, "SetScript", "OnDragStart", function() A.DragStart(true, "f") end)
  call(f, "SetScript", "OnDragStop", function() A.DragStop() end)
  call(f, "SetScript", "OnSizeChanged", function() A.OnResized() end)
  backdrop(f, "bg", "border")
  call(f, "Hide")
  local usf = A.G("UISpecialFrames")
  if type(usf) == "table" then pcall(table.insert, usf, A.GName("Frame")) end

  buildTitleBar(f)
  buildChatArea(f)
  buildChips(f)
  buildInputRow(f)
  buildStatusRow(f)
  usageCall("BuildUsage", f)   -- 입력 줄 아래 구독 사용량 줄 (UI/Usage.lua)
  call(f, "SetScript", "OnShow", function()
    if type(A.PopupHide) == "function" then A.PopupHide() end   -- 메인 창이 열리면 답변 팝업은 닫는다(중복 방지, UI/Popup.lua)
    if type(A.EnsureOnScreen) == "function" then A.EnsureOnScreen(f) end   -- 엔진 클램프를 쓰지 않으므로 화면이 바뀌었으면 안으로
    A.ReapplyZ(); A.Layout(); A.RefreshSafe()
    if type(A.BadgeCheckSeen) == "function" then A.BadgeCheckSeen() end   -- 열었을 때 최신 답이 보이면 미확인 배지 해소 (Core/Notify.lua)
  end)
  call(f, "SetScript", "OnHide", function() A.DragStop(); qpCall("CloseQuestPicker"); qpCall("CloseSelectMenu"); if U.ghost then A.SetGhost(false, true) end end)   -- 닫으면(ESC 등) 고스트도 해제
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
  local bottom = Y_PREVIEW + extra + (U.inputExtra or 0) + (U.previewOpen and (ROW_PREVIEW + 4) or 0)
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
  if not U.scaleFit then A.DB().size = { w = cw, h = ch } end   -- 단계 변경으로 화면에 맞춘 크기는 저장하지 않는다
  A.Layout()
end

function A.Layout()
  local f = U.frame
  if not f then return end
  local w = U.w
  A.UpdateInputRows()   -- 입력줄 줄 수(높이)를 먼저 정한다: 대화 영역·칩·미리보기 위치가 그 높이를 따른다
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
  call(U.char, "SetWidth", w - A.TITLE_X - 150)   -- 오른쪽 끝은 로고가 없던 때와 같다(창 오른쪽에서 150)
  -- 미리보기
  call(U.preview, "ClearAllPoints")
  local extra, rows = chipExtra(w)
  call(U.preview, "SetPoint", "BOTTOMLEFT", f, "BOTTOMLEFT", PAD, Y_PREVIEW + extra + (U.inputExtra or 0))
  call(U.preview, "SetSize", w - 2 * PAD, ROW_PREVIEW)
  show(U.preview, U.previewOpen and not U.ghost)
  -- 칩: 항상 4개, 줄바꿈 (1줄째가 위)
  U.chipRows = rows
  for _, pos in ipairs((A.ChipLayout(w))) do
    local b = U.chips[pos.key]
    call(b, "ClearAllPoints")
    call(b, "SetPoint", "BOTTOMLEFT", f, "BOTTOMLEFT", pos.x, Y_CHIPS + (rows - pos.row) * (ROW_CHIPS + CHIP_ROW_GAP) + (U.inputExtra or 0))
    show(b, not U.ghost)
  end
  -- 입력 줄: 퀘스트 버튼, 입력 칸, 전송, i(전송 미리보기 펼치기), 글자 수
  local countW, sendW, infoW = 70, 90, 26
  local qW = (A.QBTN_W or 0) + (A.QBTN_GAP or 0)
  local inputW = A.InputWidth(w)
  local inputX = PAD + qW + 8   -- InputBoxTemplate 왼쪽 테두리 여백
  local sendX = inputX + inputW + 8
  call(U.questBtn, "ClearAllPoints")
  call(U.questBtn, "SetPoint", "BOTTOMLEFT", f, "BOTTOMLEFT", PAD, Y_INPUT)
  call(U.input, "ClearAllPoints")
  call(U.input, "SetPoint", "BOTTOMLEFT", f, "BOTTOMLEFT", inputX, Y_INPUT)
  call(U.input, "SetSize", inputW, ROW_INPUT + (U.inputExtra or 0))
  call(U.send, "ClearAllPoints")
  call(U.send, "SetPoint", "BOTTOMLEFT", f, "BOTTOMLEFT", sendX, Y_INPUT)
  call(U.info, "ClearAllPoints")
  call(U.info, "SetPoint", "BOTTOMLEFT", f, "BOTTOMLEFT", sendX + sendW + 8, Y_INPUT + 3)
  call(U.count, "ClearAllPoints")
  call(U.count, "SetPoint", "BOTTOMLEFT", f, "BOTTOMLEFT", sendX + sendW + 8 + infoW + 8, Y_INPUT + 6)
  call(U.count, "SetWidth", countW)
  A.LayoutStatusRow()
  -- 설정 창 가림막: 제목 줄(설정/X) 아래 창 전체
  if U.memShield then
    call(U.memShield, "ClearAllPoints")
    call(U.memShield, "SetPoint", "TOPLEFT", f, "TOPLEFT", 1, -SHIELD_TOP)
    call(U.memShield, "SetSize", w - 2, U.h - SHIELD_TOP - 1)
  end
  usageCall("LayoutUsage")
  A.LayoutThreadPanel()
  qpCall("LayoutQuestPicker")
  usageCall("LayoutSelectMenu")
  A.LayoutChat()
end

-- 테마가 바뀐 뒤(Kit 의 retheme 가 위젯을 다시 칠한 다음) 색이 값에서 오는 곳을 다시 그린다: 투명 모드 알파, 설정 화면, 선택 항목·슬롯 글자 색
function A.OnThemeChanged()
  if type(A.PopupSweep) == "function" then A.PopupSweep() end   -- 답변 팝업이 투명 모드면 알파를 다시(UI/Popup.lua)
  if U.ghost and type(A.GhostApplyAlpha) == "function" then A.GhostApplyAlpha() end
  if type(A.RefreshSettings) == "function" then A.RefreshSettings() end
  if U.frame then A.RefreshSafe() end
end

-- 상태 줄 알림 (지도 바로가기 결과 등)
function A.Notice(msg)
  U.noticeText = msg
  call(U.notice, "SetText", msg or "")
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

---------------------------------------------------------------------------
-- 여러 줄 입력줄: 줄 수 재기, Enter / Shift+Enter
---------------------------------------------------------------------------
-- 입력 칸 폭(창 폭 w 로부터): 퀘스트 버튼, 전송, i, 글자 수 사이
function A.InputWidth(w)
  local countW, sendW, infoW = 70, 90, 26
  local qW = (A.QBTN_W or 0) + (A.QBTN_GAP or 0)
  return w - 2 * PAD - qW - sendW - infoW - countW - 16 - 8 - 8
end

-- 입력줄 글이 차지하는 줄 수(줄바꿈 + 자동 줄바꿈, 1..A.INPUT_MAX_LINES)와 한 줄 높이. 숨긴 글자로 잰다(링크 글자도 같은 글꼴로 그려진다).
-- 마지막 줄바꿈 뒤가 비어 있어도 한 줄로 세도록 끝에 점을 붙여 잰다.
local function measureRows(text)
  local fs = U.inputMeasure
  if not fs then return 1, nil end
  call(fs, "SetWidth", math.max(20, (U.inputW or 200) - 2 * INPUT_PAD_H - 6))
  call(fs, "SetText", "가")
  local _, h1 = call(fs, "GetStringHeight")
  if type(h1) ~= "number" or h1 <= 0 then return 1, nil end
  call(fs, "SetText", (text or "") .. ".")
  local _, h = call(fs, "GetStringHeight")
  if type(h) ~= "number" then return 1, h1 end
  return math.max(1, math.min(A.INPUT_MAX_LINES, math.floor(h / h1 + 0.5))), h1
end

-- 줄 수와 그에 따른 늘어난 높이(U.inputExtra)를 다시 정한다. 반환: 높이가 바뀌었는가. 창이 낮으면 대화 영역이 최소(INPUT_MIN_CHAT)보다 줄지 않게 줄인다.
function A.UpdateInputRows()
  if not U.input then return false end
  local w, h = U.w or A.WIN_W, U.h or A.WIN_H
  U.inputW = A.InputWidth(w)
  local rows, lineH = measureRows(A.InputText())
  local extra = (rows - 1) * (lineH or 0)
  local _, chipRows = A.ChipLayout(w)
  local base = Y_PREVIEW + (chipRows - 1) * (ROW_CHIPS + CHIP_ROW_GAP) + (U.previewOpen and (ROW_PREVIEW + 4) or 0)
  extra = math.max(0, math.min(extra, h - HEADER_H - base - INPUT_MIN_CHAT))
  extra = math.floor(extra)
  local changed = extra ~= (U.inputExtra or 0)
  U.inputRows, U.inputExtra = rows, extra
  return changed
end

function A.InputExtra() return U.inputExtra or 0 end

-- Enter: 전송. Shift+Enter: 줄바꿈. 줄바꿈이 글에 직접 들어오는 클라이언트(여러 줄 EditBox 기본)와 OnEnterPressed 만 오는 클라이언트 둘 다 견디게 한다 [미검증: 클라이언트]
-- 같은 키 입력에서 두 처리기가 모두 와도 한 번만 처리한다(0.3초 안): OnEnterPressed 가 먼저면 다음 프레임에 글이 달라져 있어 넣지 않고,
-- 글 변경이 먼저면 A.InputNewline 이 적어 둔 시각(U.nlClientAt)을 보고 넣지 않는다.
function A.InputEnter()
  local now = A.Now()
  if U.enterAt and now - U.enterAt < 0.3 then return end
  U.enterAt = now
  if A.ModifierShiftDown() then
    if U.nlClientAt and now - U.nlClientAt < 0.3 then return end   -- 클라이언트가 이미 줄바꿈을 넣었다
    -- Shift+Enter: 클라이언트가 줄바꿈을 넣었으면 그대로, 안 넣었으면(OnEnterPressed 만 온 경우) 다음 프레임에 커서 위치에 넣는다
    local snap = A.InputText()
    A.After(0, function() if A.InputText() == snap then A.InputInsertNewline() end end)
    return
  end
  A.OnSendClick()
end

function A.ModifierShiftDown()
  local ok, v = A.CallG("IsShiftKeyDown")
  return ok and v == true
end

local function countNL(s) return select(2, string.gsub(s, "\n", "")) end

-- 입력줄 커서 위치에 줄바꿈 하나(줄 수 상한과 글자 수 상한 안에서). 자리와 커서는 클라이언트의 Insert 가 정한다: 글을 다시 쓰고 SetCursorPosition(문자 수)로 커서를
-- 옮기면, 그 단위가 바이트인 클라이언트에서 한글 글의 커서가 글 가운데로 튄다 [미검증: 단위]. Insert 를 못 쓰면 글을 다시 쓰는 폴백(끝이 아닌 자리의 커서는 같은 한계).
function A.InputInsertNewline()
  local text = A.InputText()
  if countNL(text) + 1 >= A.INPUT_MAX_LINES or A.InputPlainLen(text) + 1 > A.TEXT_MAX_CHARS then return false end
  U.nlOwnAt = A.Now()   -- 곧 오는 글 변경은 Shift 를 이미 놓았어도 Enter 가 아니다(A.InputNewline)
  if call(U.input, "Insert", "\n") then return true end
  local pos = A.InputCursorPos() or A.Utf8Len(text)
  local before = A.Utf8Truncate(text, pos)
  local new = before .. "\n" .. string.sub(text, string.len(before) + 1)
  U.inputPrev = new
  call(U.input, "SetText", new)
  if pos < A.Utf8Len(text) then call(U.input, "SetCursorPosition", pos + 1) end   -- 끝이면 SetText 가 둔 끝 그대로
  return true
end

-- OnTextChanged 맨 앞: 글자 하나(줄바꿈)가 Shift 없이 들어왔으면 Enter 로 본다 -> 되돌리고 전송. 줄바꿈이 상한을 넘게 들어왔으면 되돌린다.
-- 반환: 지금 글(되돌렸으면 되돌린 글)
function A.InputNewline(cur)
  local prev = U.inputPrev or ""
  if cur == prev then return cur end
  local nl, pnl = countNL(cur), countNL(prev)
  if nl > pnl then
    local single = string.len(cur) == string.len(prev) + 1
    local own = U.nlOwnAt ~= nil and A.Now() - U.nlOwnAt < 0.3   -- 애드온이 Insert 로 넣은 줄바꿈
    if single and not own and not A.ModifierShiftDown() then   -- Enter 가 글에 줄바꿈으로 들어왔다
      U.inputFixing = true
      call(U.input, "SetText", prev)
      U.inputFixing = false
      A.InputEnter()
      return prev
    end
    if nl >= A.INPUT_MAX_LINES then   -- 줄 수 상한
      U.inputFixing = true
      call(U.input, "SetText", prev)
      U.inputFixing = false
      A.Notice(L("입력줄은 최대 %d줄입니다", A.INPUT_MAX_LINES))
      return prev
    end
    if single and not own then U.nlClientAt = A.Now() end   -- 클라이언트가 Shift+Enter 로 직접 넣은 줄바꿈: 뒤따르는 OnEnterPressed 가 또 넣지 않게(A.InputEnter)
  end
  return cur
end

function A.InputText()
  if not U.input then return "" end
  local ok, t = call(U.input, "GetText")
  if ok and type(t) == "string" then return t end
  return ""
end

-- 입력줄 글이 바뀔 때마다(타자, 붙여 넣기, SetText): 직전 글과 비교해 깨진 퀘스트 링크를 통째로 지우고 평문 200자 상한을 지킨다(A.InputRepair).
-- userInput 인자에 기대지 않는다(프로그램이 바꾼 글도 비교하지만, 링크를 깨지 않는 변경은 그대로 둔다). 고쳐 쓰는 SetText 는 다시 들어오지 않게 막는다.
function A.OnInputTextChanged()
  if U.inputFixing then return end
  U.inputChangedAt = A.Now()   -- 한글 조합 판정 보조(A.InputEffectivePos)
  local cur = A.InputText()
  cur = A.InputNewline(cur)   -- Enter 로 들어간 줄바꿈은 전송으로, 줄 수 상한을 넘는 줄바꿈은 되돌린다
  if cur ~= (U.inputPrev or "") then
    local ok, fixed, pos = pcall(A.InputRepair, U.inputPrev or "", cur, A.TEXT_MAX_CHARS)
    if ok and type(fixed) == "string" then
      U.inputFixing = true
      call(U.input, "SetText", fixed)
      U.inputFixing = false
      if type(pos) == "number" and pos < A.Utf8Len(fixed) then call(U.input, "SetCursorPosition", pos) end   -- 끝이면 SetText 가 둔 끝 그대로
      cur = fixed
    end
  end
  U.inputPrev = cur
  if A.UpdateInputRows() then A.Layout() end   -- 줄 수가 바뀌면 높이를 다시 맞춘다
  qpCall("SuggestSchedule")   -- 이름 추천(UI/Suggest.lua): 입력이 멈추면 찾는다
  A.RefreshSafe()
end

function A.Refresh()
  local f = U.frame
  if not f then return end
  local who = A.PlayerDisplay()
  local loc = locationText()
  call(U.char, "SetText", loc and (who .. " · " .. loc) or who)
  local left = A.SlotsLeft()
  local low = A.SlotLow(left)
  local st
  if left == 0 then st = L("슬롯 남음 %s/%s (/reload 필요)", left, A.SLOT_COUNT)
  elseif low then st = L("슬롯 남음 %s/%s (부족)", left, A.SLOT_COUNT)
  else st = L("슬롯 남음 %s/%s", left, A.SLOT_COUNT) end
  call(U.slots, "SetText", st)
  A.LayoutStatusRow()
  if low then call(U.slots, "SetTextColor", C.hot[1], C.hot[2], C.hot[3])
  else call(U.slots, "SetTextColor", C.dim[1], C.dim[2], C.dim[3]) end
  local can = (not S.busy) and left > 0
  for _, c in ipairs(U.chipOrder or {}) do setEnabled(U.chips[c.key], can) end
  local text = A.InputText()
  setEnabled(U.send, can and A.CleanText(text) ~= "")
  call(U.count, "SetText", A.InputPlainLen(text) .. "/" .. A.TEXT_MAX_CHARS)   -- 링크는 이름 글자 수로 센다(전송되는 글 기준)
  show(U.slotReload, low and not U.ghost)
  A.RefreshMemory()
  A.RefreshThreads()
  local canReload = not A.InCombat()
  setEnabled(U.slotReload, canReload)
  if U.slotReload and U.slotReload.waTex and not U.slotReload.waNoTex then local g = canReload and 1 or 0.45; call(U.slotReload.waTex, "SetVertexColor", g, g, g, 1) end   -- 전투 중에는 어둡게
  if type(A.RefreshReloadConfirm) == "function" then A.RefreshReloadConfirm() end   -- 열린 리로드 확인 팝업의 전투·질문 중 표시(UI/Threads.lua)
  usageCall("RefreshUsage")
  -- 전송 미리보기 (조회 중이면 실제로 보낸 내용)
  if U.previewOpen then
    local pv, pt
    if S.busy and S.sentPreview then pv, pt = S.sentPreview, S.sentText
    else
      local intent = (A.CleanText(text) ~= "") and "ask" or "hunt"
      local okp, info = pcall(A.PreviewQuery, intent, text)
      if okp and info then pv, pt = A.PreviewText(info), info.text else pv = L("전송: (미리보기 오류)") end
    end
    call(U.preview, "SetText", (pv or "") .. (pt and ("\n" .. L("질문: %s", pt)) or ""))
  end
end

function A.Toggle()
  local f = A.BuildWindow()
  if not f then A.Print(L("창을 만들 수 없습니다")); return end
  local ok, shown = call(f, "IsShown")
  if ok and shown then call(f, "Hide")
  else
    call(f, "Show"); A.RefreshSafe()
    if type(A.OnboardFirstOpen) == "function" then A.OnboardFirstOpen() end   -- 수동으로 처음 열 때 한 번: 서비스 연결 확인과 안내(49절)
  end
end

function A.OnChip(c)
  if c.intent then A.Ask(c.intent) else A.Ask("ask", L(c.text)) end
  A.RefreshSafe()
end

-- 자유 질문 전송. 채팅 API 는 쓰지 않는다.
function A.OnSendClick()
  qpCall("SuggestHide")
  local text = A.InputText()
  if A.CleanText(text) == "" then return end
  local ok, why = A.Ask("ask", text)
  if ok then
    call(U.input, "SetText", "")
    call(U.input, "ClearFocus")
  elseif why == "busy" then
    A.Print(L("이미 조회 중입니다"))
  end
  A.RefreshSafe()
end

-- 슬롯 리로드 버튼: 확인 팝업만 연다. 리로드는 팝업에서 사용자가 확인했을 때만 한다(자동 리로드 금지, A.ConfirmReload).
function A.OnSlotReloadClick()
  if not A.SlotLow(A.SlotsLeft()) then return end
  A.ConfirmReload(L("채팅 슬롯 소진"))
end

