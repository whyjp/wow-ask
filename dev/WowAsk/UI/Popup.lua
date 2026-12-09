-- WowAsk UI/Popup: 와스크 창을 닫은 채 질문의 답이 끝났을 때 뜨는 답변 전용 팝업. 공용 도구(call, makeFrame, 색 표 등)는 UI/Kit.lua 가 A.ui.kit 으로 내놓는다.
-- 답변 모양은 메인 창과 같은 말풍선(UI/Bubbles.lua 의 A.BubbleKit: 같은 렌더 함수·테마·글꼴·{g:}{q:}{m:} 링크·참조 칩)이다. 대화 목록·입력줄·사용량 줄은 없다.
--   - 포커스를 빼앗지 않는다(입력칸이 없고 키보드를 받지 않는다). 새 답이 오면 같은 팝업을 갱신한다(쌓지 않는다).
--   - 제목 줄: 이동(끌기, 위치는 WowAskDB.popupPos 에 저장), `투명 모드` 버튼, 닫기 X. ESC 로는 닫지 않는다(ESC 는 게임 메뉴·메인 창 닫기에 쓰이고, 걸으며 읽는 중에 사라지면 안 된다).
--   - 투명 모드: 본문(제목 줄 밖 전부)의 마우스·휠·하이퍼링크를 끄고(클릭이 게임 화면으로 통과) 알파를 낮춘다. 메인 창 투명 모드(UI/Ghost.lua)와 같은 도구·같은 알파(WowAskDB.ghostAlpha)를 쓴다.
--     제목 줄만 남아 `투명 해제`·닫기·이동이 된다. 켠 상태는 저장하지 않는다(팝업이 새로 뜰 때는 항상 불투명). 켜 둔 채로 새 답이 와도 투명 그대로 갱신한다.
--   - 메인 창이 열리면 팝업은 닫힌다(A.PopupHide, Window.lua 의 OnShow). 보호 프레임이 없어 전투 중에도 보이고 닫힌다.
local _, A = ...
local U = A.ui
local K = U.kit
local L = A.L
local call, makeText, makeFrame, backdrop, makeButton, show, num = K.call, K.makeText, K.makeFrame, K.backdrop, K.makeButton, K.show, K.num
local FONT, FONT_SMALL, WHITE, CHIP = K.FONT, K.FONT_SMALL, K.WHITE, K.CHIP

A.POPUP_W = 480            -- 팝업 폭(프레임 단위; 크기 단계 배율은 메인 창과 같다)
local TITLE_H = 28         -- 제목 줄 높이
local MAX_H = 640          -- 팝업 높이 상한(넘치는 답은 휠로 넘긴다; 화면 70% 도 넘지 않는다)
local TOP_DEFAULT = 140    -- 저장 위치가 없을 때 화면 위에서 제목 줄까지

local P = {}               -- 팝업 상태. 말풍선 도구가 host.content / host.measureFS 를 읽는다.
U.popup = P

local function hasDrag() return type(A.DragBegin) == "function" and type(A.DragEnd) == "function" end

---------------------------------------------------------------------------
-- 위치: 제목 줄 위쪽 모서리(top)를 기억한다. 답 길이에 따라 높이가 바뀌어도 제목 줄이 제자리에 있다.
---------------------------------------------------------------------------
local function screen(f)
  if type(A.ScreenSize) == "function" then return A.ScreenSize(f) end
  return nil
end

local function place()
  local f = P.frame
  if not f then return end
  local sw, sh = screen(f)
  local w = A.POPUP_W
  local h = P.h or TITLE_H
  local x, top = P.x, P.top
  if type(x) ~= "number" or type(top) ~= "number" then
    local pos = A.DB().popupPos
    if type(pos) == "table" and type(pos.x) == "number" and type(pos.top) == "number" then x, top = pos.x, pos.top end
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
  A.DB().popupPos = { x = P.x, top = P.top }
end

local function onMoveEnd(_, changed, l, b)
  if changed then remember(l, b) end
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
-- 투명 모드 (UI/Ghost.lua 의 A.MouseThrough / A.MouseRestore / A.FadeFrame 와 A.GhostAlpha 를 쓴다)
---------------------------------------------------------------------------
local function ghostLabel()
  K.setBtnText(P.ghostBtn, P.ghost and L("투명 해제") or L("투명 모드"))
end

function A.PopupSweep()
  if not (P.ghost and P.frame) then return end
  A.MouseThrough(P.frame, P.ghostSaved, P.titleBar)
  A.FadeFrame(P.frame, P.titleBar, A.GhostAlpha())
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
  P.scroll = makeFrame("ScrollFrame", A.GName("AnswerPopupScroll"), f, {}, "popup", 1)
  call(P.scroll, "SetPoint", "TOPLEFT", f, "TOPLEFT", 1, -(TITLE_H + 2))
  P.content = makeFrame("Frame", A.GName("AnswerPopupContent"), P.scroll, {})
  call(P.scroll, "SetScrollChild", P.content)
  A.ApplyZ(P.content, "popup", 2)   -- SetScrollChild 가 level 을 바꿀 수 있어 다시 고정(말풍선은 이 층의 +3)
  call(P.scroll, "EnableMouseWheel", true)
  call(P.scroll, "SetScript", "OnMouseWheel", function(_, delta) A.PopupScrollBy(-(delta or 0) * 48) end)
  P.scrollPos, P.maxScroll = 0, 0
  call(f, "SetScript", "OnHide", function()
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
  local w = A.POPUP_W
  local cw = w - 2
  local x = 8 + kit.AVATAR + 6   -- 말풍선 x: 메인 창과 같은 아바타 칸
  local bw, bh, lh, redo = kit.measure(b, m, cw - x - 8, P)
  local y = kit.GAP
  kit.place(b, P, x, y, bw, bh)
  local total = y + bh + lh + kit.GAP
  local _, sh = screen(f)
  local maxView = math.max(60, math.min(MAX_H, sh and math.floor(sh * 0.7) or MAX_H) - TITLE_H - 4)
  local view = math.min(total, maxView)
  call(P.content, "SetSize", cw, total)
  call(P.scroll, "SetSize", cw, view)
  P.maxScroll = math.max(0, total - view)
  if (P.scrollPos or 0) > P.maxScroll then A.PopupScrollBy(0) end
  P.h = TITLE_H + 2 + view + 2
  call(f, "SetSize", w, P.h)
  place()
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
  call(f, "SetScale", A.ScaleFactor())   -- 크기 단계(소·중·대)는 메인 창과 같다
  local _, shown = call(f, "IsShown")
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
