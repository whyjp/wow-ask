-- WowAsk UI/Popup: 와스크 창을 닫은 채 질문의 답이 끝났을 때 뜨는 답변 전용 팝업. 공용 도구(call, makeFrame, 색 표 등)는 UI/Kit.lua 가 A.ui.kit 으로 내놓는다.
-- 답변 모양은 메인 창과 같은 말풍선(UI/Bubbles.lua 의 A.BubbleKit: 같은 렌더 함수·테마·글꼴·{g:}{q:}{m:} 링크·참조 칩)이다. 대화 목록·입력줄·사용량 줄은 없다.
--   - 포커스를 빼앗지 않는다(입력칸이 없고 키보드를 받지 않는다). 새 답이 오면 같은 팝업을 갱신한다(쌓지 않는다).
--   - 제목 줄: 이동(끌기, 위치는 WowAskDB.popupPos 에 저장), `투명 모드` 버튼, 닫기 X. ESC 로는 닫지 않는다(ESC 는 게임 메뉴·메인 창 닫기에 쓰이고, 걸으며 읽는 중에 사라지면 안 된다).
--   - 투명 모드: 본문(제목 줄 밖 전부)의 마우스·휠·하이퍼링크를 끄고(클릭이 게임 화면으로 통과) 알파를 낮춘다. 메인 창 투명 모드(UI/Ghost.lua)와 같은 도구·같은 알파(WowAskDB.ghostAlpha)를 쓴다.
--     제목 줄만 남아 `투명 해제`·닫기·이동이 된다. 켠 상태는 저장하지 않는다(팝업이 새로 뜰 때는 항상 불투명). 켜 둔 채로 새 답이 와도 투명 그대로 갱신한다.
--   - 크기: 기본은 자동(내용 맞춤): 높이는 답 내용에 맞춘다(말풍선 높이 + 제목 줄 + 여백 A.POPUP_SLACK, 하한 A.POPUP_MIN_H, 상한 = 화면 70% 와 640 중 작은 값; 넘치면 휠로 넘긴다). 폭은 기본 480.
--     사용자가 오른쪽 아래 손잡이를 끌면 폭을 기억하고(WowAskDB.popupSize.w, 하한 300 ~ 상한 화면 폭 90%), 높이를 눈에 띄게(8 이상) 바꾸면 그 높이로 고정한다(popupSize.h = 고정 높이, 하한 A.POPUP_MIN_H ~ 상한 화면 높이 90%).
--     고정 높이는 내용이 짧아도 그대로이고(빈 칸) 더 길면 스크롤한다. 손잡이 오른쪽 클릭·설정 > 알림의 버튼으로 기본값(자동). 폭이 넓어지면 말풍선 글 폭도 팝업 폭에 맞춰 넓어진다(P.lineCap, 글 폭 38자 상한 없음).
--     배율: 제목 줄 `%` 버튼이 80·90·100·115·130·150% 를 돌고(WowAskDB.popupScale), 메인 창 크기 단계에 곱해진다.
--     손잡이는 투명 모드에서 숨고 마우스도 꺼진다(제목 줄 버튼만 남는다).
--   - 메인 창이 열리면 팝업은 닫힌다(A.PopupHide, Window.lua 의 OnShow). 보호 프레임이 없어 전투 중에도 보이고 닫힌다.
local _, A = ...
local U = A.ui
local K = U.kit
local L = A.L
local call, makeText, makeFrame, backdrop, makeButton, show, num = K.call, K.makeText, K.makeFrame, K.backdrop, K.makeButton, K.show, K.num
local FONT, FONT_SMALL, WHITE, CHIP = K.FONT, K.FONT_SMALL, K.WHITE, K.CHIP

A.POPUP_W = 480            -- 기본 폭(프레임 단위; 크기 단계 배율은 메인 창과 같다). 사용자가 손잡이로 정한 폭이 있으면 그 폭
A.POPUP_MIN_W = 300        -- 최소 폭: 제목 줄(로고·제목·배율 버튼·투명 모드·닫기)이 들어가는 폭
A.POPUP_MIN_H = 110        -- 최소 높이(제목 줄 포함): 한 줄 답도 이보다 작아지지 않는다
A.POPUP_SLACK = 8          -- 내용 아래 여유(말풍선 아래 기본 여백 GAP 에 더한다)
A.POPUP_SCALES = { 80, 90, 100, 115, 130, 150 }   -- 팝업 배율(%) 단계. 제목 줄 버튼이 돈다. 기본 100
local TITLE_H = 28         -- 제목 줄 높이
local MAX_H = 640          -- 자동(내용 맞춤) 높이의 상한(넘치는 답은 휠로 넘긴다; 화면 70% 도 넘지 않는다)
local USER_FRAC = 0.9      -- 사용자가 끌어 정하는 폭·높이의 상한: 화면(프레임 단위, 배율 반영)의 90%
local USER_MAX_FALLBACK = 960   -- 화면 크기를 못 읽을 때 사용자 폭·높이 상한
local HEIGHT_EPS = 8       -- 손잡이를 끌어 높이가 이만큼 이상 달라져야 높이를 고정한다(폭만 바꿀 때 높이가 저장되지 않게)
local GRIP = 20            -- 크기 조절 손잡이 한 변(히트 영역)
local TOP_DEFAULT = 140    -- 저장 위치가 없을 때 화면 위에서 제목 줄까지

local P = {}               -- 팝업 상태. 말풍선 도구가 host.content / host.measureFS / host.lineCap 을 읽는다.
P.lineCap = math.huge      -- 말풍선 글 폭 상한 없음: 글은 팝업 폭(말풍선 안쪽)에 맞춰 줄바꿈한다(메인 창은 A.LINE_COLS 글자 상한)
U.popup = P

local function hasDrag() return type(A.DragBegin) == "function" and type(A.DragEnd) == "function" end

local function screen(f)
  if type(A.ScreenSize) == "function" then return A.ScreenSize(f) end
  return nil
end

local function validNum(v) if type(v) == "number" and v == v then return v end end

---------------------------------------------------------------------------
-- 크기·배율 규칙 (저장값은 WowAskDB.popupSize = { w, h(선택) }, popupScale = 퍼센트(100 이면 없음))
---------------------------------------------------------------------------
-- 팝업 배율(%): 단계 표에 있는 값만 쓴다(그 밖은 100)
function A.PopupScalePct()
  local v = A.DB().popupScale
  for _, p in ipairs(A.POPUP_SCALES) do if p == v then return v end end
  return 100
end

-- 프레임 배율 = 메인 창 크기 단계 x 팝업 배율. 폭이 화면 95% 를 넘으면 그 안에 들도록 줄인다(화면 밖으로 안 나가게).
local function frameScale(w)
  local s = A.ScaleFactor() * A.PopupScalePct() / 100
  local uw = num(call(A.G("UIParent"), "GetWidth"))
  if uw and w and w * s > uw * 0.95 then s = uw * 0.95 / w end
  return s
end

-- 사용자가 정하는 최대 폭: 화면 폭(프레임 단위)의 90%. 프레임 단위 화면 폭 = UIParent 폭 / 프레임 배율(메인 창 크기 단계 x 팝업 배율)이라
-- 배율을 바꾸면 같이 달라지고, 이 폭에서는 frameScale 의 95% 축소가 걸리지 않는다. 화면 오른쪽 끝은 끌기가 따로 지킨다(UI/Drag.lua).
local function maxWidth()
  local uw = num(call(A.G("UIParent"), "GetWidth"))
  local s = A.ScaleFactor() * A.PopupScalePct() / 100
  local w = (uw and s > 0) and math.floor(uw / s * USER_FRAC) or USER_MAX_FALLBACK
  return math.max(A.POPUP_W, w)   -- 아주 작은 화면에서도 기본 폭은 허용(그때는 frameScale 이 배율을 줄여 화면 안에 둔다)
end

-- 자동(내용 맞춤) 높이 상한(제목 줄 포함): 640 과 화면 70% 중 작은 값
local function maxHeight(f)
  local _, sh = screen(f)
  return math.min(MAX_H, sh and math.floor(sh * 0.7) or MAX_H)
end

-- 사용자가 끌어 정하는 최대 높이(제목 줄 포함): 화면 높이(프레임 단위)의 90%
local function maxUserHeight(f)
  local _, sh = screen(f)
  return math.max(A.POPUP_MIN_H, sh and math.floor(sh * USER_FRAC) or USER_MAX_FALLBACK)
end

-- 사용자가 정한 폭·고정 높이(없으면 nil; 높이 nil = 자동). 끌기 중에는 끄는 값이 먼저다.
local function userSize()
  local s = A.DB().popupSize
  local w, h
  if type(s) == "table" then w, h = validNum(s.w), validNum(s.h) end
  local d = P.dragSize
  if d then
    w = d.w or w
    if d.h then h = d.h end
  end
  return w, h
end

local function currentWidth()
  local uw = userSize()
  return math.max(A.POPUP_MIN_W, math.min(maxWidth(), math.floor((uw or A.POPUP_W) + 0.5)))
end

---------------------------------------------------------------------------
-- 위치: 제목 줄 위쪽 모서리(top)를 기억한다. 답 길이에 따라 높이가 바뀌어도 제목 줄이 제자리에 있다.
-- 저장 좌표는 프레임 단위라 저장 때의 배율(s)도 같이 적는다(다른 배율로 뜰 때 화면 자리가 그대로이게 환산).
---------------------------------------------------------------------------
local function savePos()
  if type(P.x) ~= "number" or type(P.top) ~= "number" then return end
  A.DB().popupPos = { x = P.x, top = P.top, s = num(call(P.frame, "GetScale")) or 1 }
end

local function place()
  local f = P.frame
  if not f then return end
  local d = U.drag
  if d and d.f == f and d.mode == "size" then return end   -- 크기 끌기 중에는 끌기가 잡은 앵커(왼쪽 위)를 그대로 둔다
  local sw, sh = screen(f)
  local w = P.w or A.POPUP_W
  local h = P.h or TITLE_H
  local x, top = P.x, P.top
  if type(x) ~= "number" or type(top) ~= "number" then
    local pos = A.DB().popupPos
    if type(pos) == "table" and type(pos.x) == "number" and type(pos.top) == "number" then
      x, top = pos.x, pos.top
      local ps, cs = validNum(pos.s), num(call(f, "GetScale"))
      if ps and cs and ps > 0 and cs > 0 and ps ~= cs then x, top = x * ps / cs, top * ps / cs end
    end
  end
  if type(x) ~= "number" or type(top) ~= "number" then
    if sw and sh then x, top = math.floor((sw - w) / 2), sh - TOP_DEFAULT else
      call(f, "ClearAllPoints")
      call(f, "SetPoint", "TOP", A.G("UIParent"), "TOP", 0, -TOP_DEFAULT)
      return
    end
  end
  local y = top - h
  if type(A.ClampPos) == "function" then x, y = A.ClampPos(x, y, w, h, sw, sh) end
  P.x, P.top = x, y + h
  call(f, "ClearAllPoints")
  call(f, "SetPoint", "BOTTOMLEFT", A.G("UIParent"), "BOTTOMLEFT", x, y)
end

local function remember(l, b)
  if type(l) ~= "number" or type(b) ~= "number" then return end
  P.x, P.top = l, b + (P.h or TITLE_H)
  savePos()
end

local function onMoveEnd(_, changed, l, b)
  if changed then remember(l, b) end
end

-- 프레임 배율을 맞춘다. 떠 있으면 제목 줄 왼쪽 위의 화면 자리를 지키도록 위치(프레임 단위)를 환산한다. 반환: 배율이 바뀌었는가
local function applyScale(w)
  local f = P.frame
  local s1 = frameScale(w)
  local s0 = num(call(f, "GetScale")) or 1
  if math.abs(s0 - s1) < 1e-9 then return false end
  if type(P.x) == "number" and type(P.top) == "number" then P.x, P.top = P.x * s0 / s1, P.top * s0 / s1 end
  call(f, "SetScale", s1)
  return true
end

local function dragStart(soft)
  local f = P.frame
  if not f then return end
  if hasDrag() and A.DragBegin(f, "move", onMoveEnd, soft, nil, "popup") then return end
  P.engineDrag = true   -- 폴백: 엔진 이동
  call(f, "SetClampedToScreen", true)
  call(f, "StartMoving")
end

local function dragStop()
  local f = P.frame
  if not f then return end
  if U.drag and U.drag.f == f and hasDrag() then A.DragEnd()
  elseif P.engineDrag then
    P.engineDrag = nil
    call(f, "StopMovingOrSizing")
    remember(num(call(f, "GetLeft")), num(call(f, "GetBottom")))
  end
end

---------------------------------------------------------------------------
-- 크기 조절: 오른쪽 아래 손잡이(메인 창 손잡이와 같은 커서 델타 방식, UI/Drag.lua). 끄는 동안은 P.dragSize 로 다시 배치하고,
-- 놓을 때 WowAskDB.popupSize 에 저장한다. 높이는 눈에 띄게(HEIGHT_EPS) 바꿨을 때만 고정 높이로 저장한다. 한 번 넘으면 그 끌기 동안은
-- 커서를 그대로 따른다(P.dragFixH). 고정 높이는 놓은 뒤에도 유지된다(내용이 짧아도, 길면 스크롤).
---------------------------------------------------------------------------
local function sizeApply(w, h)
  local d = { w = w }
  if P.dragFixH or math.abs(h - (P.dragH0 or h)) >= HEIGHT_EPS then P.dragFixH = true; d.h = h end
  P.dragSize = d
  A.PopupLayout()
end

local function sizeCommit(changed)
  local d = P.dragSize
  P.dragSize, P.dragFixH = nil, nil
  if changed and d then
    local cur = A.DB().popupSize
    local oh = type(cur) == "table" and validNum(cur.h) or nil
    A.DB().popupSize = { w = d.w, h = d.h or oh }
  end
  A.PopupLayout()
end

local function onSizeEnd(_, changed) sizeCommit(changed) end

local function sizeStart()
  local f = P.frame
  if not f then return end
  P.dragH0, P.dragFixH = P.h, nil
  if hasDrag() and A.DragBegin(f, "size", onSizeEnd, nil, nil, "popupgrip",
      { minW = A.POPUP_MIN_W, minH = A.POPUP_MIN_H, maxW = maxWidth(), maxH = maxUserHeight(f), apply = sizeApply }) then return end
  P.engineSize = true   -- 폴백: 엔진 크기 조절
  call(f, "SetResizable", true)
  if type(f.SetResizeBounds) == "function" then call(f, "SetResizeBounds", A.POPUP_MIN_W, A.POPUP_MIN_H, maxWidth(), maxUserHeight(f))
  else call(f, "SetMinResize", A.POPUP_MIN_W, A.POPUP_MIN_H); call(f, "SetMaxResize", maxWidth(), maxUserHeight(f)) end
  call(f, "SetClampedToScreen", true)
  call(f, "StartSizing", "BOTTOMRIGHT")
end

local function sizeStop()
  local f = P.frame
  if not f then return end
  if U.drag and U.drag.f == f and U.drag.mode == "size" and hasDrag() then A.DragEnd()
  elseif P.engineSize then
    P.engineSize = nil
    call(f, "StopMovingOrSizing")
    call(f, "SetClampedToScreen", false)
    local w, h = num(call(f, "GetWidth")), num(call(f, "GetHeight"))
    if w and h then sizeApply(math.floor(w + 0.5), math.floor(h + 0.5)); sizeCommit(true) end
  end
end

-- 크기·배율을 기본으로(저장값 삭제): 설정 > 알림의 버튼과 손잡이 오른쪽 클릭이 부른다
function A.PopupResetSize()
  local db = A.DB()
  db.popupSize, db.popupScale = nil, nil
  P.dragSize = nil
  if P.scaleBtn then K.setBtnText(P.scaleBtn, A.PopupScalePct() .. "%") end
  if P.frame and A.PopupOpen() then A.PopupLayout() end
  return true
end

-- 배율 지정(단계 표의 값만). 저장하고 떠 있으면 바로 반영한다. 반환: 적용했는가
function A.PopupSetScale(pct)
  local ok = false
  for _, p in ipairs(A.POPUP_SCALES) do if p == pct then ok = true end end
  if not ok then return false end
  A.DB().popupScale = (pct ~= 100) and pct or nil
  if P.scaleBtn then K.setBtnText(P.scaleBtn, pct .. "%") end
  if P.frame and A.PopupOpen() then A.PopupLayout() end
  return true
end

function A.PopupCycleScale()
  local cur, n = A.PopupScalePct(), #A.POPUP_SCALES
  for i, p in ipairs(A.POPUP_SCALES) do
    if p == cur then return A.PopupSetScale(A.POPUP_SCALES[i % n + 1]) end
  end
  return A.PopupSetScale(100)
end

---------------------------------------------------------------------------
-- 투명 모드 (UI/Ghost.lua 의 A.MouseThrough / A.MouseRestore / A.FadeFrame 와 A.GhostAlpha 를 쓴다)
---------------------------------------------------------------------------
local function ghostLabel()
  K.setBtnText(P.ghostBtn, P.ghost and L("투명 해제") or L("투명 모드"))
end

function A.PopupSweep()
  if not (P.ghost and P.frame) then return end
  A.MouseThrough(P.frame, P.ghostSaved, P.titleBar)
  A.FadeFrame(P.frame, P.titleBar, A.GhostAlpha())
  show(P.grip, false)   -- 크기 조절 손잡이는 숨는다(메인 창 투명 모드와 같다)
end

function A.PopupSetGhost(on)
  on = on and true or false
  if not P.frame or on == (P.ghost and true or false) then
    if on then A.PopupSweep() end
    return P.ghost and true or false
  end
  if on then
    P.ghost, P.ghostSaved = true, {}
    A.PopupSweep()
  else
    P.ghost = false
    A.MouseRestore(P.ghostSaved)
    P.ghostSaved = nil
    A.FadeFrame(P.frame, P.titleBar, nil)
    show(P.grip, true)
  end
  ghostLabel()
  return P.ghost
end

function A.PopupToggleGhost() return A.PopupSetGhost(not P.ghost) end

---------------------------------------------------------------------------
-- 만들기
---------------------------------------------------------------------------
local function buildTitleBar(f)
  local bar = makeFrame("Frame", nil, f, { "BackdropTemplate" }, "popup", 20)
  if not bar then return end
  call(bar, "SetPoint", "TOPLEFT", f, "TOPLEFT", 1, -1)
  call(bar, "SetPoint", "TOPRIGHT", f, "TOPRIGHT", -1, -1)
  call(bar, "SetHeight", TITLE_H)
  call(bar, "SetBackdrop", { bgFile = WHITE })
  K.skinBg(bar, "bar")
  call(bar, "EnableMouse", true)
  call(bar, "RegisterForDrag", "LeftButton")
  call(bar, "SetScript", "OnMouseDown", function(_, button) A.ZRaise(); if button == "LeftButton" then dragStart(false) end end)
  call(bar, "SetScript", "OnMouseUp", function() dragStop() end)
  call(bar, "SetScript", "OnDragStart", function() dragStart(true) end)
  call(bar, "SetScript", "OnDragStop", function() dragStop() end)
  P.titleBar = bar
  local okl, logo = call(bar, "CreateTexture", nil, "ARTWORK")
  if okl and logo then
    call(logo, "SetSize", 20, 20)
    call(logo, "SetPoint", "TOPLEFT", bar, "TOPLEFT", 6, -4)
    local okt, res = call(logo, "SetTexture", A.BRAND_ICON)
    if okt and res == false then call(logo, "Hide") end
  end
  P.title = makeText(bar, FONT, "title")
  call(P.title, "SetPoint", "TOPLEFT", bar, "TOPLEFT", 30, -5)
  call(P.title, "SetText", L("와스크") .. A.NAME_TAG)
  P.closeX = makeFrame("Button", A.GName("PopupCloseX"), bar, { "UIPanelCloseButton" }, "popup", 21)
  call(P.closeX, "SetSize", 26, 26)
  call(P.closeX, "SetPoint", "TOPRIGHT", f, "TOPRIGHT", -1, -1)
  call(P.closeX, "SetScript", "OnClick", function()
    local msg = P.msg
    A.PopupHide()
    if type(A.BadgeSeenMsg) == "function" then A.BadgeSeenMsg(msg) end   -- 사용자가 닫았다: 팝업이 보인 그 답은 확인 (Core/Notify.lua)
  end)
  -- 제목 줄 버튼은 투명 모드에서도 마우스가 켜져 있어 같은 버튼으로 해제한다
  P.ghostBtn = makeButton(bar, A.GName("PopupGhostButton"), L("투명 모드"), 84, 22, "popup", 21)
  call(P.ghostBtn, "SetPoint", "TOPRIGHT", f, "TOPRIGHT", -30, -4)
  call(P.ghostBtn, "SetScript", "OnClick", function() A.PopupToggleGhost() end)
  call(P.ghostBtn, "SetScript", "OnEnter", function(self)
    local tt = A.G("GameTooltip")
    if tt then
      call(tt, "SetOwner", self, "ANCHOR_BOTTOM")
      if P.ghost then
        call(tt, "SetText", L("투명 모드 해제"))
      else
        call(tt, "SetText", L("창을 반투명하게 하고 클릭이 창을 통과합니다. 이동하며 글을 읽을 때 쓰세요."))
        call(tt, "AddLine", L("해제: 이 버튼(제목 줄)"), 0.5, 0.8, 1)
      end
      call(tt, "Show")
    end
  end)
  call(P.ghostBtn, "SetScript", "OnLeave", function() call(A.G("GameTooltip"), "Hide") end)
end

-- 제목 줄 배율 버튼(`100%`): 누를 때마다 단계 표를 돈다. 투명 모드에서도 제목 줄이라 쓸 수 있다.
local function buildScaleButton(f)
  P.scaleBtn = makeButton(P.titleBar, A.GName("PopupScaleButton"), A.PopupScalePct() .. "%", 48, 22, "popup", 21)
  call(P.scaleBtn, "SetPoint", "TOPRIGHT", f, "TOPRIGHT", -118, -4)
  call(P.scaleBtn, "SetScript", "OnClick", function() A.PopupCycleScale() end)
  call(P.scaleBtn, "SetScript", "OnEnter", function(self)
    local tt = A.G("GameTooltip")
    if tt then
      call(tt, "SetOwner", self, "ANCHOR_BOTTOM")
      call(tt, "SetText", L("팝업 배율: %s", A.PopupScalePct() .. "%"))
      call(tt, "AddLine", L("누를 때마다 80, 90, 100, 115, 130, 150%로 바뀝니다. 글자와 창이 함께 커집니다."), 0.5, 0.8, 1, true)
      call(tt, "Show")
    end
  end)
  call(P.scaleBtn, "SetScript", "OnLeave", function() call(A.G("GameTooltip"), "Hide") end)
end

-- 크기 조절 손잡이(메인 창 손잡이와 같은 모양·같은 커서 델타 방식). 왼쪽 누름 = 끌기 시작, 오른쪽 누름 = 크기·배율 기본으로.
local function buildGrip(f)
  P.grip = makeFrame("Button", A.GName("PopupResizeGrip"), f, { "BackdropTemplate" }, "popup", 22)
  if not P.grip then return end
  call(P.grip, "SetSize", GRIP, GRIP)
  call(P.grip, "SetPoint", "BOTTOMRIGHT", f, "BOTTOMRIGHT", -1, 1)
  call(P.grip, "SetBackdrop", { bgFile = WHITE })
  K.skinBg(P.grip, "grip")
  call(P.grip, "EnableMouse", true)
  call(P.grip, "SetScript", "OnMouseDown", function(_, button)
    A.ZRaise()
    if P.ghost then return end   -- 투명 모드에서는 크기 조절·기본으로 불가(손잡이도 숨고 마우스가 꺼진다)
    if button == "RightButton" then A.PopupResetSize()
    elseif button == nil or button == "LeftButton" then sizeStart() end
  end)
  call(P.grip, "SetScript", "OnMouseUp", function() sizeStop() end)
  call(P.grip, "SetScript", "OnEnter", function(self)
    local tt = A.G("GameTooltip")
    if tt then
      call(tt, "SetOwner", self, "ANCHOR_TOPLEFT")
      call(tt, "SetText", L("끌어서 팝업 크기 조절"))
      call(tt, "AddLine", L("폭과 높이를 끈 대로 기억합니다. 높이를 끌어 정하면 내용이 짧아도 그 높이를 지키고, 더 길면 스크롤합니다."), 0.5, 0.8, 1, true)
      call(tt, "AddLine", L("오른쪽 클릭: 기본 크기와 배율로"), 0.5, 0.8, 1, true)
      call(tt, "Show")
    end
  end)
  call(P.grip, "SetScript", "OnLeave", function() call(A.G("GameTooltip"), "Hide") end)
end

local function build()
  if P.frame then return P.frame end
  local f = makeFrame("Frame", A.GName("AnswerPopup"), A.G("UIParent"), { "BackdropTemplate" }, "popup")
  if not f then return nil end
  P.frame = f
  call(f, "SetSize", A.POPUP_W, TITLE_H + 40)
  call(f, "SetMovable", true)
  call(f, "EnableMouse", true)   -- 팝업 위 클릭이 게임 월드로 새지 않게(투명 모드에서만 통과)
  call(f, "SetToplevel", false)
  call(f, "SetClampedToScreen", false)
  backdrop(f, "bg", "border")
  call(f, "Hide")
  buildTitleBar(f)
  buildScaleButton(f)
  P.scroll = makeFrame("ScrollFrame", A.GName("AnswerPopupScroll"), f, {}, "popup", 1)
  call(P.scroll, "SetPoint", "TOPLEFT", f, "TOPLEFT", 1, -(TITLE_H + 2))
  P.content = makeFrame("Frame", A.GName("AnswerPopupContent"), P.scroll, {})
  call(P.scroll, "SetScrollChild", P.content)
  A.ApplyZ(P.content, "popup", 2)   -- SetScrollChild 가 level 을 바꿀 수 있어 다시 고정(말풍선은 이 층의 +3)
  call(P.scroll, "EnableMouseWheel", true)
  call(P.scroll, "SetScript", "OnMouseWheel", function(_, delta) A.PopupScrollBy(-(delta or 0) * 48) end)
  P.scrollPos, P.maxScroll = 0, 0
  buildGrip(f)
  call(f, "SetScript", "OnHide", function()
    sizeStop()
    dragStop()
    if P.ghost then A.PopupSetGhost(false) end   -- 닫히면 투명도 해제(상태는 저장하지 않는다)
    call(A.G("GameTooltip"), "Hide")
  end)
  return f
end

---------------------------------------------------------------------------
-- 배치: 말풍선 하나(+ 칩, 링크)를 content 에 놓고 팝업 높이를 맞춘다
---------------------------------------------------------------------------
function A.PopupScrollBy(d)
  local v = math.max(0, math.min(P.maxScroll or 0, (P.scrollPos or 0) + d))
  P.scrollPos = v
  call(P.scroll, "SetVerticalScroll", v)
end

function A.PopupLayout()
  local f, m, b, kit = P.frame, P.msg, P.bubble, A.BubbleKit
  if not (f and m and b and b.frame and kit) then return end
  local w = currentWidth()
  local scaled = applyScale(w)   -- 배율(메인 창 크기 단계 x 팝업 배율, 폭이 화면을 넘으면 줄임). 아래 화면 크기(프레임 단위)가 이 배율을 따른다
  local cw = w - 2
  local x = 8 + kit.AVATAR + 6   -- 말풍선 x: 메인 창과 같은 아바타 칸
  local bw, bh, lh, redo = kit.measure(b, m, cw - x - 8, P)   -- 메인 창과 같은 측정(폭이 바뀌면 줄바꿈이 달라져 높이도 다시 나온다)
  local y = kit.GAP
  kit.place(b, P, x, y, bw, bh)
  local total = y + bh + lh + kit.GAP + A.POPUP_SLACK   -- 내용 높이 + 아래 여유
  local _, uh = userSize()
  local minView = A.POPUP_MIN_H - TITLE_H - 4
  local view
  if uh then   -- 사용자가 정한 높이: 그대로 고정(화면 90% 안, 하한 이상). 내용이 짧아도 늘이거나 줄이지 않고, 길면 스크롤한다
    view = math.max(minView, math.min(uh - TITLE_H - 4, maxUserHeight(f) - TITLE_H - 4))
  else         -- 자동: 내용에 맞춘다(하한 ~ 640·화면 70%)
    local maxView = math.max(minView, maxHeight(f) - TITLE_H - 4)
    view = math.max(minView, math.min(total, maxView))
  end
  call(P.content, "SetSize", cw, total)
  call(P.scroll, "SetSize", cw, view)
  P.maxScroll = math.max(0, total - view)
  if (P.scrollPos or 0) > P.maxScroll then A.PopupScrollBy(0) end
  P.w, P.h = w, TITLE_H + 2 + view + 2
  call(f, "SetSize", w, P.h)
  place()
  if scaled and A.PopupOpen() then savePos() end   -- 배율이 바뀌어 화면 자리를 지키려고 환산한 위치를 저장
  A.PopupSweep()   -- 투명 모드 중 새로 생긴 프레임도 마우스를 끈다
  if redo and (P.remeasure or 0) < 3 then   -- GetStringHeight 가 아직 0 이면 다음 프레임에 재측정(최대 3회)
    P.remeasure = (P.remeasure or 0) + 1
    A.After(0, function() if P.msg == m then A.PopupLayout() end end)
  elseif not redo then
    P.remeasure = 0
  end
end

---------------------------------------------------------------------------
-- 보이기 / 닫기
---------------------------------------------------------------------------
-- 답(또는 오류) 말풍선 하나를 팝업에 보인다. 같은 팝업을 갱신하며 쌓지 않는다. 반환: 보였는가
function A.PopupShow(msg)
  if type(msg) ~= "table" or not A.BubbleKit then return false end
  local f = build()
  if not f then return false end
  A.ZRaise()   -- 다른 애드온(정식/dev)의 창보다 위로 (Core/Core.lua)
  if P.msg ~= msg or not P.bubble then
    if P.bubble then A.BubbleKit.destroy(P.bubble); P.bubble = nil end
    P.bubble = A.BubbleKit.create(msg, P)
    P.msg = msg
    P.scrollPos = 0
    call(P.scroll, "SetVerticalScroll", 0)
  end
  if not P.bubble then return false end
  P.remeasure = 0
  local _, shown = call(f, "IsShown")   -- 배율(메인 창 크기 단계 x 팝업 배율)은 PopupLayout 이 맞춘다
  if not shown then P.h = nil; P.x, P.top = nil, nil end   -- 새로 뜰 때는 저장 위치부터(앞 팝업을 끌어 옮긴 값은 저장소에 있다)
  A.PopupLayout()
  if not shown then
    call(f, "Show")
    if type(A.EnsureOnScreen) == "function" then A.EnsureOnScreen(f) end
  end
  ghostLabel()
  return true
end

function A.PopupHide()
  if not P.frame then return false end
  local _, shown = call(P.frame, "IsShown")
  if not shown then return false end
  call(P.frame, "Hide")   -- OnHide 가 이동·투명 모드를 정리한다
  return true
end

function A.PopupOpen()
  if not P.frame then return false end
  local _, shown = call(P.frame, "IsShown")
  return shown == true
end

-- 비동기 이름·아이콘이 도착했을 때(UI/Refs.lua 의 A.OnChatRefsChanged): 칩 아이콘을 고치고 다시 잰다
function A.PopupRefsChanged()
  if not (P.frame and P.bubble and A.PopupOpen()) then return end
  for _, c in ipairs(P.bubble.chips or {}) do A.UpdateRefChip(c) end
  A.PopupLayout()
end
