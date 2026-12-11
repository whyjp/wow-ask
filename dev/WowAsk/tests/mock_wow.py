"""WowAsk 오프라인 mock (lupa Lua 5.1). WowfProbe 에 의존하지 않는다.

- 가상 시계 하나로 GetTime/time/debugprofilestop. C_Timer.After(0) 은 다음 가상 프레임.
- C_Log.LogMessage: flush_bytes>0 이면 버퍼링 모델(쌓인 바이트가 기준 이상일 때만 파일로 내려쓰고 훅 호출).
- C_AddOns.LoadAddOn: slots_dir/<name>/Data.lua 를 처음 로드할 때만 실행(1회용). preloaded 로 시작 상태 지정.
- 위젯: Frame/Button/EditBox/CheckButton/FontString 의 명시적 메서드만 제공. 없는 메서드에 접근하면 기록(missing).
- 금지 API(UnitName, GetRealmName, GetGuildInfo, SendChatMessage 등)는 호출되면 기록(forbidden). GetMoney 는 호출 수만 센다(moneyHits).
문자열은 latin-1 로 주고받아 Lua 바이트를 보존한다.
"""
from __future__ import annotations

import datetime as _dt
import os

import lupa.lua51 as lua51

# 계약 10절: 이 클라이언트에서 근거가 있는 템플릿만 (BasicFrameTemplateWithInset 없음)
TEMPLATES = ["BackdropTemplate", "UIPanelButtonTemplate", "InputBoxTemplate", "UICheckButtonTemplate", "UIPanelCloseButton",
             "GameTooltipTemplate"]

LUA_MOCK = r"""
local PY = ...
local _loadstring, _pcall = loadstring, pcall
MOCK = { timers = {}, frames = {}, frameNo = 0, seqT = 0, loaded = {}, combat = false, templates = {},
         calls = {}, forbidden = {}, missing = {} }

function GetTime() return PY.now() end
function time() return PY.epoch() end
function debugprofilestop() return PY.ms() end
function date(fmt, t) return "D(" .. tostring(fmt) .. "," .. tostring(t) .. ")" end   -- 시험용: 형식과 시각을 그대로 보여 준다(실제 date 는 형식대로 글을 만든다)

local function schedule(at, fn)
  MOCK.seqT = MOCK.seqT + 1
  MOCK.timers[#MOCK.timers + 1] = { at = at, fn = fn, frame = MOCK.frameNo, order = MOCK.seqT }
end
C_Timer = {}
function C_Timer.After(sec, fn)
  if type(fn) ~= "function" then error("C_Timer.After: fn") end
  schedule(GetTime() + (sec or 0), fn)
end
function MOCK.NextDue()
  local best
  for i = 1, #MOCK.timers do local a = MOCK.timers[i].at if best == nil or a < best then best = a end end
  return best
end
function MOCK.HasOnUpdate()
  for i = 1, #MOCK.frames do local f = MOCK.frames[i] if f._scripts.OnUpdate and f._shown then return true end end
  return false
end
function MOCK.Step(dt)
  MOCK.frameNo = MOCK.frameNo + 1
  local now = GetTime()
  local due, keep = {}, {}
  for i = 1, #MOCK.timers do
    local it = MOCK.timers[i]
    if it.at <= now + 1e-9 and it.frame < MOCK.frameNo then due[#due + 1] = it else keep[#keep + 1] = it end
  end
  MOCK.timers = keep
  table.sort(due, function(a, b) if a.at ~= b.at then return a.at < b.at end return a.order < b.order end)
  for i = 1, #due do local ok, err = _pcall(due[i].fn) if not ok then PY.lua_error("timer: " .. tostring(err)) end end
  for i = 1, #MOCK.frames do
    local f = MOCK.frames[i]
    if f._scripts.OnUpdate and f._shown then
      local ok, err = _pcall(f._scripts.OnUpdate, f, dt)
      if not ok then PY.lua_error("OnUpdate: " .. tostring(err)) end
    end
  end
end
function MOCK.Fire(event, ...)
  for i = 1, #MOCK.frames do
    local f = MOCK.frames[i]
    if f._events[event] and f._scripts.OnEvent then
      local ok, err = _pcall(f._scripts.OnEvent, f, event, ...)
      if not ok then PY.lua_error("OnEvent " .. event .. ": " .. tostring(err)) end
    end
  end
end
function MOCK.Script(f, name, ...)
  local s = f._scripts[name]
  if s then local ok, err = _pcall(s, f, ...) if not ok then PY.lua_error(name .. ": " .. tostring(err)) end end
  local hooks = f._hooks and f._hooks[name]   -- HookScript: 본 핸들러 뒤에 차례로 부른다(비관 모델: SetScript 를 나중에 부르면 후크는 지워진다)
  if hooks then
    for i = 1, #hooks do
      local ok, err = _pcall(hooks[i], f, ...)
      if not ok then PY.lua_error(name .. " hook: " .. tostring(err)) end
    end
  end
end

-- 위젯 메서드 (명시적). 없는 메서드 접근은 MOCK.missing 에 기록
local function strict(methods)
  return { __index = function(t, k)
    local m = methods[k]
    if m ~= nil then return m end
    if type(k) == "string" and string.match(k, "^%u") then MOCK.missing[#MOCK.missing + 1] = (rawget(t, "_type") or "?") .. ":" .. k end
    return nil
  end }
end

local FS = {}
function FS:SetFont(path, size, flags) if type(path) ~= "string" then error("SetFont") end if MOCK.fontFail and MOCK.fontFail[path] then return false end self._font = path; self._size = size; return true end
function FS:SetFontObject(o) self._fontObj = o end
function FS:GetFont() return self._font or "Fonts/FRIZQT__.TTF", self._size or 12, "" end
function FS:SetText(t) self._text = t end
function FS:GetText() return self._text end
function FS:SetPoint(...) self._points = { ... } end
function FS:ClearAllPoints() self._points = nil end
function FS:SetSize(w, h) self._w = w; self._h = h end
-- 폭 모델: ASCII 0.55*size, 그 외(UTF-8 문자) 1.0*size. 줄바꿈 = 폭 / SetWidth
local function textW(s, size)
  local w = 0
  s = string.gsub(s or "", "|T.-|t", function() w = w + 16; return "" end)   -- 인라인 아이콘 16px
  s = string.gsub(s, "|H.-|h", "")   -- 하이퍼링크 시작 표식(폭 없음)
  s = string.gsub(s, "|h", "")
  s = string.gsub(s, "|c%x%x%x%x%x%x%x%x", "")
  s = string.gsub(s, "|r", "")
  for ch in string.gmatch(s or "", "[%z\1-\127\194-\244][\128-\191]*") do
    if string.len(ch) == 1 then w = w + 0.55 * size else w = w + 1.0 * size end
  end
  return w
end
function FS:GetStringHeight()
  MOCK.heightCalls = (MOCK.heightCalls or 0) + 1
  if (MOCK.lazyHeight or 0) > 0 then MOCK.lazyHeight = MOCK.lazyHeight - 1; return 0 end
  local size = self._size or 14
  local lines = 0
  for para in string.gmatch((self._text or "") .. "\n", "([^\n]*)\n") do
    local w = textW(para, size)
    local per = self._w or 1e9
    lines = lines + math.max(1, math.ceil(w / per))
  end
  return lines * (MOCK.lineH or math.floor(size * 1.25)) + (lines - 1) * (self._spacing or 0)   -- MOCK.lineH: 시험이 줄 높이를 작게 고정할 때(줄 수 하한 시험)
end
function FS:SetWidth(w) self._w = w end
function FS:SetHeight(h) self._h = h end
function FS:SetJustifyH() end
function FS:SetSpacing(v) self._spacing = v end
function FS:SetJustifyV() end
function FS:SetWordWrap() end
function FS:SetTextColor(...) self._tc = { ... } end
function FS:SetAlpha(v) self._alpha = v end
function FS:Show() self._shown = true end
function FS:Hide() self._shown = false end
function FS:IsShown() return self._shown ~= false end
function FS:GetStringWidth() return textW(self._text, self._size or 14) end
local FSmeta = strict(FS)

local F = {}
function F:RegisterEvent(e)
  if type(e) ~= "string" then error("RegisterEvent") end
  if MOCK.unknownEvents and MOCK.unknownEvents[e] then error("Frame:RegisterEvent(): Attempt to register unknown event \"" .. e .. "\"") end   -- 클라이언트가 모르는 이벤트 (예: GLOBAL_MOUSE_*)
  self._events[e] = true
end
function F:UnregisterEvent(e) self._events[e] = nil end
function F:SetScript(n, fn) self._scripts[n] = fn; if self._hooks then self._hooks[n] = nil end end   -- 비관 모델: SetScript 가 같은 이름의 HookScript 후크를 지운다([미검증] 실제 클라이언트 동작은 확인하지 못했다)
function F:GetScript(n) return self._scripts[n] end
function F:HookScript(n, fn)
  if type(fn) ~= "function" then error("HookScript") end
  self._hooks = self._hooks or {}
  self._hooks[n] = self._hooks[n] or {}
  table.insert(self._hooks[n], fn)
end
function F:Show() local was = self._shown; self._shown = true if not was then MOCK.Script(self, "OnShow") end end
function F:Hide() local was = self._shown; self._shown = false if was then MOCK.Script(self, "OnHide") end end
function F:IsShown() return self._shown end
function F:SetSize(w, h)
  local changed = (self._w ~= w or self._h ~= h)
  self._w = w; self._h = h
  if changed then MOCK.Script(self, "OnSizeChanged", w, h) end
end
function F:GetWidth() return self._w end
function F:GetHeight() return self._h end
function F:SetResizable(v) self._resizable = v end
function F:SetResizeBounds(a, b, c, d) self._bounds = { a, b, c, d } end
function F:StartSizing(p) self._sizing = p end
function F:EnableMouseWheel(v) self._wheel = v end
function F:SetHyperlinksEnabled(v) self._hyper = v end
-- 스케일 모델: 유효 스케일 = 자기 스케일 x 부모 유효 스케일 (UIParent 의 _scale 이 UI 스케일, 기본 1)
function F:SetScale(v) self._scale = v end
function F:GetScale() return self._scale or 1 end
function F:GetEffectiveScale()
  local s = self._scale or 1
  if self._parent then s = s * self._parent:GetEffectiveScale() end
  return s
end
MOCK.cursorX, MOCK.cursorY = 0, 0
function GetCursorPosition() return MOCK.cursorX, MOCK.cursorY end
-- 왼쪽 마우스 버튼 상태 (기본 눌림). MOCK.mouseDown = false 로 '마우스 업을 놓친' 상황을 만든다.
MOCK.mouseDown = true
-- 마우스 포커스/화면 정보 (dragdebug 시험용). MOCK.focus = 프레임 또는 nil
function GetMouseFoci() if MOCK.focus then return { MOCK.focus } end return {} end
MOCK.cvars = {}   -- 시험이 게임 CVar 를 정한다(예: Sound_EnableAllSound = "0")
function GetCVar(n) if n == "uiScale" then return MOCK.uiScaleCVar or "0.7" end return MOCK.cvars[n] end
-- 소리: 호출 기록 { 종류("file"|"kit"), 번호, 채널 }. MOCK.soundFileResult = false 이면 PlaySoundFile 이 재생 실패(false)를 돌려준다(폴백 시험)
MOCK.sounds, MOCK.soundFileResult, MOCK.soundKitResult = {}, true, true
function PlaySoundFile(id, channel) MOCK.sounds[#MOCK.sounds + 1] = { "file", id, channel }; return MOCK.soundFileResult end
function PlaySound(id, channel) MOCK.sounds[#MOCK.sounds + 1] = { "kit", id, channel }; return MOCK.soundKitResult end
function GetScreenWidth() return UIParent._w end
function GetScreenHeight() return UIParent._h end
function GetPhysicalScreenSize() return 1920, 1080 end
function IsMouseButtonDown(b) if MOCK.noMouseApi then return nil end return MOCK.mouseDown end
-- ScrollChild 는 실제 클라이언트에서 ScrollFrame 보다 높은 level 로 잡히는 경우가 있다 (비관 모델: +4)
function F:SetScrollChild(c) self._child = c; if c then c._level = (self._level or 0) + 4 end end
function F:SetVerticalScroll(v) self._vscroll = v end
function F:GetVerticalScroll() return self._vscroll or 0 end
function F:SetWidth(w) self._w = w end
function F:SetHeight(h) self._h = h end
function F:SetPoint(p, rel, rp, x, y)
  if type(rel) == "number" then x, y, rel, rp = rel, rp, nil, p end
  self._point = { p, rel, rp or p, x or 0, y or 0 }
end
function F:ClearAllPoints() self._point = nil end
function F:GetPoint(i) local p = self._point if not p then return nil end return p[1], p[2], p[3], p[4], p[5] end
-- 층 모델 (실제 클라이언트의 비관적 동작): strata 는 명시하지 않으면 부모 체인에서 상속, level 은 생성 시 부모+1 로만
-- 정해지고 부모의 SetFrameLevel 이 자식에게 전파되지 않는다. GetChildren 은 가변 반환.
local STRATA = { BACKGROUND = 1, LOW = 2, MEDIUM = 3, HIGH = 4, DIALOG = 5, FULLSCREEN = 6, FULLSCREEN_DIALOG = 7, TOOLTIP = 8 }
MOCK.STRATA = STRATA
function F:SetFrameStrata(s) if not STRATA[s] then error("SetFrameStrata: " .. tostring(s)) end self._strata = s end
function F:GetFrameStrata()
  local f = self
  while f do if f._strata then return f._strata end f = f._parent end
  return "MEDIUM"
end
function F:SetFrameLevel(l) if type(l) ~= "number" then error("SetFrameLevel") end self._level = math.max(0, math.min(10000, l)) end
function F:GetFrameLevel() return self._level or 0 end
function F:GetParent() return self._parent end
function F:GetChildren() return unpack(self._children) end
function F:SetClampedToScreen(v) self._clamped = v and true or false end
function F:IsClampedToScreen() return self._clamped and true or false end
function F:GetClampRectInsets() return 0, 0, 0, 0 end
function F:GetName() return self._name end
function F:GetObjectType() return self._type end
function F:SetMovable(v) self._movable = v end
function F:EnableMouse(v) self._mouse = v and true or false end
function F:RegisterForDrag() end
function F:StartMoving() self._moving = true; self._startMoving = (self._startMoving or 0) + 1 end
function F:SetToplevel(v) self._toplevel = v and true or false end
function F:Raise() self._raised = (self._raised or 0) + 1 end
-- 좌표 모델: UIParent 크기(_w x _h, UIParent 단위)와 스케일에서 프레임 단위 (left, bottom) 를 계산한다.
-- 앵커는 UIParent 에 대한 9점 앵커만 지원 (오프셋은 프레임 자신의 스케일 단위)
local function screenUnits(self)
  local ui = UIParent
  local fe = self:GetEffectiveScale()
  return ui._w * ui:GetEffectiveScale() / fe, ui._h * ui:GetEffectiveScale() / fe
end
local FRAC = { BOTTOMLEFT = { 0, 0 }, TOPLEFT = { 0, 1 }, TOPRIGHT = { 1, 1 }, BOTTOMRIGHT = { 1, 0 }, CENTER = { .5, .5 },
               LEFT = { 0, .5 }, RIGHT = { 1, .5 }, TOP = { .5, 1 }, BOTTOM = { .5, 0 } }
local function rectOf(self)
  local p = self._point if not p then return nil end
  local sw, sh = screenUnits(self)
  local me, rel = FRAC[p[1]], FRAC[p[3] or p[1]]
  if not me or not rel then return nil end
  local x, y, w, h = rel[1] * sw + p[4] + (self._shiftX or 0), rel[2] * sh + p[5], self._w or 0, self._h or 0   -- _shiftX: 엔진이 위치를 밀어 놓은 상황 모사(시험용)
  return x - me[1] * w, y - me[2] * h, w, h
end
function F:GetLeft() local l = rectOf(self) return l end
function F:GetBottom() local _, b = rectOf(self) return b end
function F:GetTop()
  if self._absTop then return self._absTop end
  local _, b, _, h = rectOf(self)
  if b then return b + h end
end
function F:StopMovingOrSizing()
  self._moving = false
  if self._point and MOCK.dragTo then self._point = { MOCK.dragTo[1], nil, MOCK.dragTo[1], MOCK.dragTo[2], MOCK.dragTo[3] } end
end
function F:SetAlpha(v) self._alpha = v end
function F:GetAlpha() return self._alpha or 1 end
function F:IsMouseEnabled() return self._mouse and true or false end
function F:IsMouseWheelEnabled() return self._wheel and true or false end
function F:IsHyperlinksEnabled() return self._hyper and true or false end
MOCK.fstrings = {}
function F:CreateFontString() local fs = setmetatable({ _type = "FontString", _owner = self }, FSmeta); MOCK.fstrings[#MOCK.fstrings + 1] = fs; return fs end   -- 시험이 프레임 아래 글자 칸 문구를 훑는다
local TX = {}
MOCK.missingTextures = {}
function TX:SetTexture(t) self._texture = t; if MOCK.missingTextures[t] then return false end return true end
function TX:SetPoint(...) self._points = { ... } end
function TX:SetSize(w, h) self._w = w; self._h = h end
function TX:SetTexCoord() end
function TX:SetVertexColor(...) self._vc = { ... } end
function TX:SetHeight(h) self._h = h end
function TX:SetDesaturated(v) self._desat = v and true or false end
function TX:Show() self._shown = true end
function TX:Hide() self._shown = false end
-- 마스크 텍스처(원형 로고용): MOCK.noMask 가 켜지면 마스크 API 가 없는 클라이언트처럼 오류를 낸다(call 의 pcall 이 false 로 받는다)
MOCK.noMask = false
function TX:AddMaskTexture(mask) if MOCK.noMask then error("AddMaskTexture") end self._masks = self._masks or {}; self._masks[#self._masks + 1] = mask end
function TX:SetAllPoints(r) self._allPoints = r end
local TXmeta = strict(TX)
function F:CreateTexture(name, layer, tpl, sub) return setmetatable({ _type = "Texture", _layer = layer, _sub = sub, _parent = self }, TXmeta) end
function F:CreateMaskTexture(name, layer) if MOCK.noMask then error("CreateMaskTexture") end return setmetatable({ _type = "MaskTexture", _layer = layer, _parent = self }, TXmeta) end
-- Button
function F:GetFontString()
  if self._template ~= "UIPanelButtonTemplate" then return nil end
  self._fs = self._fs or setmetatable({ _type = "FontString" }, FSmeta)
  return self._fs
end
function F:GetNormalTexture() return self._tx and self._tx.normal end
function F:GetPushedTexture() return self._tx and self._tx.pushed end
function F:SetPushedTexture(path) self._pushedPath = path end
function F:SetHighlightTexture(path) self._highlightPath = path end
function F:GetDisabledTexture() return self._tx and self._tx.disabled end
function F:Enable() self._enabled = true end
function F:RegisterForClicks(...) self._clicks = { ... } end
MOCK.shift = false
function IsShiftKeyDown() return MOCK.shift end
MOCK.alt, MOCK.ctrl = false, false
function IsAltKeyDown() return MOCK.alt end
function IsControlKeyDown() return MOCK.ctrl end
function F:Disable() self._enabled = false end
function F:SetMotionScriptsWhileDisabled(v) self._motionWhileDisabled = v and true or false end   -- 꺼진 버튼도 OnEnter/OnLeave(툴팁)
function F:IsEnabled() return self._enabled end
local function utf8len(t) local n = 0 for _ in string.gmatch(t or "", "[^\128-\191]") do n = n + 1 end return n end
function F:SetText(t)
  -- EditBox 는 SetMaxLetters 상한(문자 수, 이스케이프 포함으로 본다 [미검증: 클라이언트])을 넘는 글을 자른다.
  -- 시험이 켠 입력칸(_clip = true)만 자른다(기존 시나리오는 상한을 넘는 글을 넣어 애드온 쪽 점검을 시험한다)
  if self._clip and self._type == "EditBox" and type(t) == "string" and type(self._max) == "number" and self._max > 0 and utf8len(t) > self._max then
    local n, i = 0, 1
    while i <= #t and n < self._max do
      local c = string.byte(t, i)
      i = i + ((c >= 0xF0 and 4) or (c >= 0xE0 and 3) or (c >= 0xC0 and 2) or 1)
      n = n + 1
    end
    t = string.sub(t, 1, i - 1)
  end
  self._text = t
  if self._type == "EditBox" then
    self._cursor = utf8len(t)   -- 글을 통째로 바꾸면 커서는 끝(문자 단위)
    MOCK.Script(self, "OnTextChanged", true)
  end
end
function F:GetText() return self._text or "" end
function F:Click()
  if self._type == "CheckButton" then self._checked = not self._checked end
  if self._enabled ~= false then MOCK.Script(self, "OnClick", "LeftButton") end
end
-- EditBox
function F:SetAutoFocus() end
function F:SetMaxLetters(n) self._max = n end
function F:SetFont(...) return FS.SetFont(self, ...) end
function F:SetFontObject(o) self._fontObj = o end
function F:ClearFocus() self._focus = false end
function F:SetFocus()
  local was = self._focus
  self._focus = true
  -- 포커스를 새로 얻을 때: 스크립트가 있으면 그것, 없으면 InputBoxTemplate 기본 동작(글 전체 선택) [미검증: 클라이언트 템플릿 모델]
  if not was and self._type == "EditBox" then
    if self._scripts.OnEditFocusGained then MOCK.Script(self, "OnEditFocusGained")
    elseif self._templated then self._hl = { 0, utf8len(self._text) } end
  end
end
-- 선택 구간 기록: 인자 없으면 전체, (0, 0) 이면 선택 없음
function F:HighlightText(a, b) self._highlighted = (self._highlighted or 0) + 1; self._hl = { a or 0, b or utf8len(self._text) } end
function F:HasFocus() return self._focus == true end
function F:IsInIMECompositionMode() return MOCK.ime == true end
function F:IsMouseOver() return self._mouseOver == true end
function F:SetMultiLine(v) self._multi = v and true or false end
function F:SetTextInsets(...) self._insets = { ... } end
-- 커서 단위: 기본은 문자(UTF-8 글자, `_cursor` 도 문자 수). MOCK.cursorBytes = true 면 GetCursorPosition/SetCursorPosition 만 바이트 단위(GetUTF8CursorPosition 은 계속 문자).
-- [미검증: 실제 클라이언트의 단위. 한글 글에서 Shift+Enter 뒤 커서가 글 가운데로 튄다는 보고는 바이트 단위일 때의 모습과 맞는다]
local function utf8step(c) return (c >= 0xF0 and 4) or (c >= 0xE0 and 3) or (c >= 0xC0 and 2) or 1 end
local function utf8bytes(t, chars)   -- 앞 chars 글자의 바이트 수
  local i, n, len = 1, 0, #t
  while n < chars and i <= len do i = i + utf8step(string.byte(t, i)); n = n + 1 end
  return math.min(i - 1, len)
end
local function utf8chars(t, bytes)   -- 앞 bytes 바이트 안에 통째로 든 글자 수(글자 가운데면 그 글자 앞)
  local i, n, len = 1, 0, #t
  while i <= len do
    local step = utf8step(string.byte(t, i))
    if i + step - 1 > bytes then break end
    i = i + step; n = n + 1
  end
  return n
end
function F:SetCursorPosition(p)
  if MOCK.cursorBytes and type(p) == "number" then p = utf8chars(self._text or "", p) end
  self._cursor = p
  if self._scripts and self._scripts.OnCursorChanged then MOCK.Script(self, "OnCursorChanged") end
end
function F:GetCursorPosition()
  local c = self._cursor or utf8len(self._text)
  if MOCK.cursorBytes then return utf8bytes(self._text or "", c) end
  return c   -- 문자 단위 [미검증: 클라이언트]
end
function F:GetUTF8CursorPosition() return self._cursor or utf8len(self._text) end   -- 문자 단위
-- 커서 자리에 글을 넣고 커서를 그 뒤로(클라이언트의 Insert 와 같다. 시험에서 사용자가 글을 치거나 클라이언트가 줄바꿈을 넣는 것도 이것으로 흉내낸다)
function F:Insert(s)
  if MOCK.noInsert then error("Insert: 이 클라이언트에는 없다(시험용)") end   -- 폴백 시험
  if type(s) ~= "string" or self._type ~= "EditBox" then return end
  local t = self._text or ""
  local c = math.min(self._cursor or utf8len(t), utf8len(t))
  local b = utf8bytes(t, c)
  self._text = string.sub(t, 1, b) .. s .. string.sub(t, b + 1)
  self._cursor = c + utf8len(s)
  MOCK.Script(self, "OnTextChanged", true)
  if self._scripts and self._scripts.OnCursorChanged then MOCK.Script(self, "OnCursorChanged") end
end
-- CheckButton
function F:SetChecked(v) self._checked = v and true or false end
function F:GetChecked() return self._checked end
-- 스캔용 GameTooltip 프레임: SetHyperlink("unit:Creature-0-0-0-0-<id>-0") -> <name>TextLeft1 에 NPC 이름
function F:SetOwner(o, anchor) self._owner = o end
function F:ClearLines() if self._left1 then self._left1._text = nil end end
function F:SetHyperlink(link)
  MOCK.scanLinks = MOCK.scanLinks or {}
  MOCK.scanLinks[#MOCK.scanLinks + 1] = link
  local id = tonumber(string.match(link, "^unit:Creature%-0%-0%-0%-0%-(%d+)%-0$") or "")
  if self._left1 then self._left1._text = id and MOCK.sv("npcname" .. id, MOCK.npcKo[id]) or nil end
end
-- Backdrop (BackdropTemplate 일 때만 붙인다)
local function SetBackdrop(self, t) self._backdrop = t end
local function SetBackdropColor(self, ...) self._bdcolor = { ... } end
local function SetBackdropBorderColor(self, ...) self._bdborder = { ... } end

local ALLOWED = {
  Frame = { "RegisterEvent","UnregisterEvent","SetScript","GetScript","HookScript","Show","Hide","IsShown","SetSize","SetWidth",
            "SetHeight","SetPoint","ClearAllPoints","GetPoint","SetFrameStrata","SetClampedToScreen","SetMovable","EnableMouse",
            "RegisterForDrag","StartMoving","StopMovingOrSizing","SetAlpha","CreateFontString",
            "SetFrameLevel","GetFrameLevel","GetFrameStrata","GetParent","GetChildren","GetAlpha","IsMouseEnabled","IsMouseWheelEnabled","IsHyperlinksEnabled",
            "GetWidth","GetHeight","SetResizable","SetResizeBounds","StartSizing","EnableMouseWheel","CreateTexture","CreateMaskTexture",
            "SetHyperlinksEnabled","GetEffectiveScale","GetTop","SetToplevel","Raise","GetLeft","GetBottom","SetScale","GetScale","IsClampedToScreen","GetClampRectInsets","GetName","GetObjectType","IsMouseOver" },
  ScrollFrame = { "SetScrollChild","SetVerticalScroll","GetVerticalScroll" },
  GameTooltip = { "SetOwner","ClearLines","SetHyperlink" },
  Button = { "Enable","Disable","IsEnabled","SetText","GetText","Click","RegisterForClicks","GetNormalTexture","GetPushedTexture","SetPushedTexture","SetHighlightTexture","GetDisabledTexture","GetFontString","SetMotionScriptsWhileDisabled" },
  EditBox = { "SetText","GetText","SetAutoFocus","SetMaxLetters","SetFont","SetFontObject","ClearFocus","SetFocus","Enable","Disable","HighlightText","SetMultiLine","SetTextInsets","HasFocus","SetCursorPosition","GetCursorPosition","GetUTF8CursorPosition","IsInIMECompositionMode","Insert" },
  CheckButton = { "SetChecked","GetChecked","Click","Enable","Disable" },
}
local metas = {}
local function metaFor(ftype, backdrop)
  local key = ftype .. (backdrop and "+bd" or "")
  if metas[key] then return metas[key] end
  local m = {}
  for _, n in ipairs(ALLOWED.Frame) do m[n] = F[n] end
  for _, n in ipairs(ALLOWED[ftype] or {}) do m[n] = F[n] end
  if backdrop then m.SetBackdrop = SetBackdrop; m.SetBackdropColor = SetBackdropColor; m.SetBackdropBorderColor = SetBackdropBorderColor end
  metas[key] = strict(m)
  return metas[key]
end

function CreateFrame(ftype, name, parent, template)
  if template ~= nil and not MOCK.templates[template] then
    error("CreateFrame: Couldn't find inherited node \"" .. tostring(template) .. "\"")
  end
  if ftype ~= "Frame" and ftype ~= "Button" and ftype ~= "EditBox" and ftype ~= "CheckButton" and ftype ~= "ScrollFrame" and ftype ~= "GameTooltip" then error("CreateFrame type " .. tostring(ftype)) end
  local bd = template == "BackdropTemplate"
  local f = setmetatable({ _type = ftype, _events = {}, _scripts = {}, _shown = true, _enabled = true, _template = template,
                           _parent = parent, _children = {}, _level = parent and ((parent._level or 0) + 1) or 0 }, metaFor(ftype, bd))
  if template == "UIPanelButtonTemplate" or template == "InputBoxTemplate" then f._templated = true end
  if template == "UIPanelButtonTemplate" then   -- 버튼 그림 텍스처 모델: Left/Middle/Right(옛 템플릿)과 Get*Texture(새 템플릿). 종족 색 틴트 시험용
    f._tx = { normal = setmetatable({ _type = "Texture" }, TXmeta), pushed = setmetatable({ _type = "Texture" }, TXmeta), disabled = setmetatable({ _type = "Texture" }, TXmeta) }
    for _, k in ipairs({ "Left", "Middle", "Right" }) do rawset(f, k, setmetatable({ _type = "Texture" }, TXmeta)) end
  end
  MOCK.frames[#MOCK.frames + 1] = f
  if parent and parent._children then parent._children[#parent._children + 1] = f end
  -- 템플릿이 만드는 하위 프레임 모델 (zorder 시나리오에서만 켠다: 기존 시나리오의 프레임 목록 불변)
  if MOCK.templateSub and (template == "UICheckButtonTemplate" or template == "UIPanelButtonTemplate") then
    f._sub = CreateFrame("Frame", nil, f)
  end
  if type(name) == "string" then _G[name] = f; f._name = name end
  if ftype == "GameTooltip" and type(name) == "string" then
    f._left1 = setmetatable({ _type = "FontString" }, FSmeta)
    _G[name .. "TextLeft1"] = f._left1
  end
  return f
end
for _, t in ipairs(PY.templates()) do MOCK.templates[t] = true end
UIParent = CreateFrame("Frame", "UIParent")
UIParent._w, UIParent._h = 2743, 1543   -- 1920x1080 / UI 스케일 0.70
MOCK.tt = {}
GameTooltip = { SetOwner = function(self, o) self._owner = o; MOCK.tt = {}; MOCK.ttc = {} end,
                SetText = function(self, t) self._text = t; MOCK.tt[#MOCK.tt + 1] = "text:" .. tostring(t) end,
                AddLine = function(self, t, r, g, b, wrap) if type(t) == "string" and (string.find(t, "Alt+", 1, true) == 1) then MOCK.tthint = (MOCK.tthint or 0) + 1; return end; MOCK.tt[#MOCK.tt + 1] = "line:" .. tostring(t); MOCK.ttc = MOCK.ttc or {}; MOCK.ttc[#MOCK.tt] = { r, g, b, wrap } end,
                SetSpellByID = function(self, id) MOCK.tt[#MOCK.tt + 1] = "spell:" .. id end,
                SetItemByID = function(self, id) MOCK.tt[#MOCK.tt + 1] = "item:" .. id end,
                SetInventoryItem = function(self, u, slot) MOCK.tt[#MOCK.tt + 1] = "inv:" .. u .. ":" .. slot return true end,
                SetHyperlink = function(self, l) MOCK.tt[#MOCK.tt + 1] = "link:" .. l end,
                Show = function(self) self._shown = true end, Hide = function(self) self._shown = false end }
STANDARD_TEXT_FONT = "Fonts\\2002.TTF"
UISpecialFrames = {}
-- 공통 글꼴 객체: MOCK.gameFont 가 있으면 그 경로를 돌려준다(없으면 nil -> STANDARD_TEXT_FONT 로 대체되는 경로를 시험)
GameFontNormal = { GetFont = function(self) return MOCK.gameFont, 14, "" end }
SlashCmdList = {}
DEFAULT_CHAT_FRAME = { AddMessage = function(self, msg) PY.chat(tostring(msg)) end }

-- 로그
C_Log = { LogMessage = function(s) if type(s) ~= "string" then error("LogMessage: string") end PY.log("N", s) end }

-- 시크릿 값 모델 (계약 10절): MOCK.S[key] = "secret" | "noaccess" 이면 그 반환값을 감춘다.
-- 감춘 값은 연결/비교/인덱스/tostring 시 에러를 낸다(필터 누락을 잡기 위해).
local function boom() error("secret value used") end
local secretMeta = { __concat = boom, __lt = boom, __le = boom, __index = boom, __newindex = boom, __tostring = boom,
                     __call = boom, __add = boom, __sub = boom, __mul = boom, __div = boom, __unm = boom, __len = boom }
MOCK.secret = setmetatable({}, secretMeta)
MOCK.noaccess = setmetatable({}, secretMeta)
MOCK.S = {}
function issecretvalue(v) return rawequal(v, MOCK.secret) end
function canaccessvalue(v) return not rawequal(v, MOCK.noaccess) end
local function sv(key, v)
  local f = MOCK.S[key]
  if f == "secret" then return MOCK.secret elseif f == "noaccess" then return MOCK.noaccess end
  return v
end
MOCK.sv = sv

-- 플레이어 (표시용 로컬 이름 + 영어 토큰)
function UnitRace(u) if MOCK.noRace then return nil end return MOCK.raceLoc or "오크", sv("race", MOCK.raceFile or "Orc"), 2 end
function UnitClass(u) return "전사", "WARRIOR", 1 end
function UnitLevel(u) return sv("level", 12) end
function UnitFactionGroup(u) if MOCK.noFaction then return nil end return MOCK.faction or "Horde", "호드" end
MOCK.locale = "koKR"
function GetLocale() return MOCK.locale end
function GetBuildInfo() return "1.16.1", sv("build", "99999"), "Dec  1 2026", 16001 end
function InCombatLockdown() return MOCK.combat end
-- 메타
function GetRealZoneText() return sv("zone", "듀로타") end
function GetZoneText() return sv("zone", "듀로타") end
function GetSubZoneText() return sv("subzone", "센진 마을") end
function GetMinimapZoneText() return "미니맵 지역" end
C_Map = {
  GetBestMapForUnit = function(u) return sv("mapid", 1411) end,
  GetPlayerMapPosition = function(id, u) return { GetXY = function(self) return 0.4123, 0.6648 end } end,
}
function UnitXP() return sv("xp", 300) end
-- 모던 API (1순위 경로): 폴백과 값이 달라 어느 경로를 썼는지 구별된다
C_ClassTalents = { HasUnspentTalentPoints = function() return true, sv("classPts", 1), 2 end }
C_SpecializationInfo = {
  GetSpecialization = function() return sv("specidx", 2) end,
  GetSpecializationInfo = function(i) return 72, sv("specname", "분노"), "설명", 0, "DAMAGER", 1 end,
}
function GetProfessions() return 1, 2, nil, nil, nil end
function GetProfessionInfo(i)
  if i == 1 then return "채광", 0, 80, 150 end
  if i == 2 then return "대장기술", 0, 75, 150 end
end
MOCK.cquests = { { "듀로타", true }, { "가시덩굴 골짜기 토벌", false, 9, false }, { "센진의 부탁; 100% = 확실|함, ~끝", false, 10, true },
                 { "멧돼지 사냥", false, 8, false } }
C_QuestLog = {
  GetNumQuestLogEntries = function() return #MOCK.cquests, #MOCK.cquests end,
  GetInfo = function(i)
    local q = MOCK.cquests[i]
    if not q then return nil end
    return { questID = 100 + i, title = sv("quest" .. i, q[1]), isHeader = q[2], level = q[3] or 0, isComplete = q[4] and true or false, isCollapsed = q[5] and true or false }
  end,
}
function UnitXPMax() return 1000 end
function UnitCharacterPoints() return 2, 0 end
function IsInGroup() return false end
function IsInRaid() return false end
MOCK.skills = {
  { "전문 기술", true }, { "약초채집", false, 45 }, { "연금술", false, 30 },
  { "보조 기술", true }, { "요리", false, 12 },
  { "무기 기술", true }, { "도끼", false, 60 },
}
function GetNumSkillLines() return #MOCK.skills end
function GetSkillLineInfo(i) local s = MOCK.skills[i] return s[1], s[2], false, s[3] end
MOCK.quests = { { "듀로타", true }, { "[구] 공포의 서리늑대", false }, { "[구] 멧돼지 사냥", false } }
function GetNumQuestLogEntries() return #MOCK.quests, #MOCK.quests end
function GetQuestLogTitle(i) local q = MOCK.quests[i] return q[1], 10, nil, q[2], q[3] end

-- 게임 DB 이름 (13.3): 기술은 즉시, 아이템/퀘스트는 비동기(첫 조회 nil -> 0.3초 뒤 이벤트)
MOCK.spellKo = { [116] = "서리 화살", [120] = "냉기 돌풍" }
MOCK.itemKo = { [2589] = "리넨 천" }
MOCK.questKo = { [8888] = "숲의 그림자" }
MOCK.itemLoaded, MOCK.questLoaded, MOCK.questRequests = {}, {}, {}
C_Spell = {
  GetSpellName = function(id) return sv("spellname" .. id, MOCK.spellKo[id]) end,
  GetSpellTexture = function(id) return 135800 + id end,
}
C_Item = {
  GetItemNameByID = function(id)
    if not MOCK.itemKo[id] then return nil end
    if not MOCK.itemLoaded[id] then
      MOCK.itemLoaded[id] = "loading"
      schedule(GetTime() + 0.3, function() MOCK.itemLoaded[id] = true; MOCK.Fire("GET_ITEM_INFO_RECEIVED", id, true) end)
      return nil
    end
    if MOCK.itemLoaded[id] == "loading" then return nil end
    return sv("itemname" .. id, MOCK.itemKo[id])
  end,
  GetItemIconByID = function(id) return 132000 + id end,
  RequestLoadItemDataByID = function(id)
    MOCK.itemRequests = MOCK.itemRequests or {}
    MOCK.itemRequests[#MOCK.itemRequests + 1] = id
    schedule(GetTime() + 0.2, function() MOCK.itemLoaded[id] = true; MOCK.Fire("ITEM_DATA_LOAD_RESULT", id, true) end)
  end,
}
C_QuestLog.GetTitleForQuestID = function(id) if MOCK.questLoaded[id] then return MOCK.questKo[id] end return nil end
C_QuestLog.RequestLoadQuestByID = function(id)
  MOCK.questRequests[#MOCK.questRequests + 1] = id
  schedule(GetTime() + 0.3, function() MOCK.questLoaded[id] = true; MOCK.Fire("QUEST_DATA_LOAD_RESULT", id, true) end)
end
-- 지도 / 추적 (16.3): 호출 기록
MOCK.calls = {}
local function rec(s) MOCK.calls[#MOCK.calls + 1] = s end
MOCK.npcKo = { [246] = "버니스 스톤필드 아줌마" }
MOCK.mapKo = { [1429] = "엘윈 숲" }
MOCK.mapParent = { [1411] = 1414, [1414] = 947 }
MOCK.mapType = { [947] = 1, [1414] = 2, [1411] = 3 }
MOCK.mapChildren = {}          -- [map] = { childMapID, ... }
MOCK.childFilterIgnored = false -- true: 필터 인자를 무시하고 직계 하위만 (재귀 폴백 시험)
MOCK.childCalls = 0
MOCK.childFilterEmpty = false
C_Map.GetMapInfo = function(map) return { mapID = map, name = sv("mapname" .. map, MOCK.mapKo[map]), parentMapID = MOCK.mapParent[map], mapType = MOCK.mapType[map] } end
C_Map.GetMapChildrenInfo = function(map, mtype, all)
  MOCK.childCalls = MOCK.childCalls + 1
  local out = {}
  if MOCK.childFilterEmpty and mtype ~= nil then return out end   -- 필터를 주면 빈 목록인 클라이언트 (재귀 폴백 시험)
  local function walk(m, deep)
    for _, c in ipairs(MOCK.mapChildren[m] or {}) do
      if MOCK.childFilterIgnored or mtype == nil or MOCK.mapType[c] == mtype then out[#out + 1] = { mapID = c, mapType = MOCK.mapType[c], parentMapID = m } end
      if deep and not MOCK.childFilterIgnored then walk(c, true) end
    end
  end
  walk(map, all and true or false)
  return out
end
C_Map.SetUserWaypoint = function(p) rec("SetUserWaypoint:" .. p.map .. ":" .. p.x .. ":" .. p.y) end
UiMapPoint = { CreateFromCoordinates = function(map, x, y) return { map = map, x = x, y = y } end }
C_SuperTrack = {
  SetSuperTrackedUserWaypoint = function(v) rec("SuperTrackWaypoint:" .. tostring(v)) end,
  SetSuperTrackedQuestID = function(id) rec("SuperTrackQuest:" .. id) end,
}
function OpenWorldMap(map) rec("OpenWorldMap:" .. tostring(map)) end
MOCK.itemQuality = { [2493] = 4, [6125] = 2 }
C_Item.GetItemQualityByID = function(id) return MOCK.itemQuality[id] end
ITEM_QUALITY_COLORS = { [0] = { r = 0.62, g = 0.62, b = 0.62, hex = "|cff9d9d9d" }, [1] = { hex = "|cffffffff" },
                        [2] = { hex = "|cff1eff00" }, [3] = { hex = "|cff0070dd" }, [4] = { r = 0.64, g = 0.21, b = 0.93, hex = "|cffa335ee" } }
function GameTooltip_ShowCompareItem(tt) MOCK.tt[#MOCK.tt + 1] = "compare" end
function GetAverageItemLevel() return sv("ilvl", 31.4), 30.6 end
MOCK.items = { [1] = 7413, [3] = 2589, [5] = 6125, [16] = 2493 }
function GetInventoryItemID(u, slot) return sv("item" .. slot, MOCK.items[slot]) end
-- v5.0 상태 수집 API
MOCK.guid = "Player-4321-0A1B2C3D"
function UnitGUID(u) if u == "player" then return MOCK.sv("guid", MOCK.guid) end return nil end
MOCK.completed = { 100, 101, 102, 103, 150, 200, 201 }
C_QuestLog.GetAllCompletedQuestIDs = function() return MOCK.completed end
C_QuestLog.IsQuestFlaggedCompleted = function(id) return (MOCK.flagged and MOCK.flagged[id]) and true or false end
C_QuestLog.GetQuestObjectives = function(id)
  if id == 102 then return { { text = "멧돼지 0/8", finished = false }, { text = "가죽, 0/4", finished = false } } end
  return {}
end
Enum = Enum or {}
Enum.FlightPathState = { Current = 0, Reachable = 1, Unreachable = 2 }
Enum.UIMapType = { Cosmic = 0, World = 1, Continent = 2, Zone = 3, Dungeon = 4, Micro = 5, Orphan = 6 }
MOCK.taxiNodes = { [1411] = { { nodeID = 23, name = "오그리마", state = 0 }, { nodeID = 25, name = "크로스로드", state = 1 },
                              { nodeID = 77, name = "가젯잔", state = 2 } } }
C_TaxiMap = { GetAllTaxiNodes = function(map) return MOCK.taxiNodes[map] or {} end }
MOCK.slotTaxi = { { "CURRENT", "오그리마" }, { "REACHABLE", "센진 마을 비행" }, { "NONE", "모르는 곳" } }
function NumTaxiNodes() return #MOCK.slotTaxi end
function TaxiNodeGetType(i) return MOCK.slotTaxi[i] and MOCK.slotTaxi[i][1] end
function TaxiNodeName(i) return MOCK.slotTaxi[i] and MOCK.slotTaxi[i][2] end
function GetInventoryItemLink(u, slot)
  local id = MOCK.items[slot]
  if not id then return nil end
  if slot == 16 then return "|cffffffff|Hitem:" .. id .. ":1897:41:0:0:0:0:0|h[x]|h|r" end
  return "|cffffffff|Hitem:" .. id .. "::::::::|h[x]|h|r"
end
function UnitStat(u, i) return 20 + i, 20 + i end
function UnitAttackPower(u) return 100, 10, -5 end
function UnitArmor(u) return 300, 320 end
function UnitHealthMax(u) return 900 end
function UnitPowerMax(u) return 100 end
MOCK.factions = { { "호드", true }, { "오그리마", false, 5, 3000, 9000, 4500, 76 }, { "센진", false, 4, 0, 3000, 1200, 530 } }
function GetNumFactions() return #MOCK.factions end
function GetFactionInfo(i)
  local f = MOCK.factions[i]
  return f[1], "", f[3], f[4], f[5], f[6], false, false, f[2], false, false, false, false, f[7]
end
-- 평판 창 모의(접힌 머리글 포함). MOCK.rep = { headers = { { name, id?, rep?, collapsed, kids = { {id,name,standing,min,max,value,war?,inactive?} } } } }
-- MOCK.RepInstall(mode): "modern"(C_Reputation 만) | "legacy"(구형 전역만) | "both" | "none". 펼침/접힘은 UPDATE_FACTION 을 즉시 쏜다(실제 클라이언트처럼).
function MOCK.RepRows()
  local rows = {}
  local function walk(h)   -- kids 안에 kids 가 있는 항목은 안쪽 머리글
    rows[#rows + 1] = { h = h }
    if not h.collapsed then
      for _, k in ipairs(h.kids) do
        if k.kids then walk(k) else rows[#rows + 1] = { f = k, parent = h } end
      end
    end
  end
  for _, h in ipairs(MOCK.rep.headers) do walk(h) end
  return rows
end
function MOCK.RepInstall(mode)
  MOCK.repCalls = { expand = 0, collapse = 0 }
  local function toggle(i, want)
    local r = MOCK.RepRows()[i]
    if r and r.h and r.h.collapsed == want then
      r.h.collapsed = not want
      if want then MOCK.repCalls.expand = MOCK.repCalls.expand + 1 else MOCK.repCalls.collapse = MOCK.repCalls.collapse + 1 end
      if MOCK.repDefer then C_Timer.After(MOCK.repDefer, function() MOCK.Fire("UPDATE_FACTION") end) else MOCK.Fire("UPDATE_FACTION") end
    end
  end
  local function fields(i)
    local r = MOCK.RepRows()[i]
    if not r then return nil end
    if r.h then
      return { name = r.h.name, header = true, collapsed = r.h.collapsed, hasRep = r.h.rep or false, id = r.h.id or 0,
               standing = 4, min = 0, max = 3000, value = 0 }
    end
    local f = r.f
    return { name = MOCK.sv("repname" .. f.id, f.name), header = false, collapsed = false, hasRep = false, id = f.id,
             standing = f.standing, min = f.min, max = f.max, value = MOCK.sv("repvalue", f.value), war = f.war or false }
  end
  local function inactive(i) local r = MOCK.RepRows()[i] return r ~= nil and r.f ~= nil and r.f.inactive == true end
  local function count() return #MOCK.RepRows() end
  local modern = (mode == "modern" or mode == "both")
  local legacy = (mode == "legacy" or mode == "both")
  C_Reputation = nil
  GetNumFactions, GetFactionInfo, ExpandFactionHeader, CollapseFactionHeader, IsFactionInactive = nil, nil, nil, nil, nil
  if modern then
    C_Reputation = {
      GetNumFactions = count,
      GetFactionDataByIndex = function(i)
        MOCK.repReads = (MOCK.repReads or 0) + 1
        local d = fields(i)
        if not d then return nil end
        return { name = d.name, factionID = d.id, reaction = d.standing, currentReactionThreshold = d.min, nextReactionThreshold = d.max,
                 currentStanding = d.value, atWarWith = d.war, isHeader = d.header, isCollapsed = d.collapsed, isHeaderWithRep = d.hasRep }
      end,
      ExpandFactionHeader = function(i) toggle(i, true) end,
      CollapseFactionHeader = function(i) toggle(i, false) end,
      IsFactionActive = function(i) return not inactive(i) end,
    }
  end
  if legacy then
    GetNumFactions = count
    GetFactionInfo = function(i)
      local d = fields(i)
      if not d then return nil end
      return d.name, "", d.standing, d.min, d.max, d.value, d.war, false, d.header and 1 or nil, d.collapsed and 1 or nil, d.hasRep, false, false, d.id
    end
    ExpandFactionHeader = function(i) toggle(i, true) end
    CollapseFactionHeader = function(i) toggle(i, false) end
    IsFactionInactive = function(i) return inactive(i) end
  end
end
MOCK.groupN = 0
function GetNumGroupMembers() return MOCK.groupN end
local _UnitClass = UnitClass
function UnitClass(u) if u == "party1" then return "마법사", "MAGE", 8 end return _UnitClass(u) end
C_UnitAuras = { GetAuraDataByIndex = function(u, i, f)
  if f == "HELPFUL" and i <= 2 then return { spellId = 1000 + i } end
  if f == "HARMFUL" and i == 1 then return { spellId = 2001 } end
  return nil
end }
MOCK.spellTabs = { { 0, 3 }, { 3, 2 } }
MOCK.spellIds = { 6603, 78, 772, 100, 6343 }
function GetNumSpellTabs() return #MOCK.spellTabs end
function GetSpellTabInfo(t) local x = MOCK.spellTabs[t] return "탭", "", x[1], x[2] end
function GetSpellBookItemInfo(i, bank) return "SPELL", MOCK.spellIds[i] end
C_Container = {
  GetContainerNumSlots = function(bag) if bag == 0 then return 4 end return 0 end,
  GetContainerItemInfo = function(bag, s) if s <= 2 then return { itemID = 2589, stackCount = 5 } end if s == 3 then return { itemID = 117, stackCount = 2 } end return nil end,
}
MOCK.rpcHits = 0
function GetSecretThing() return MOCK.secret end
function GetErrorThing() error("boom") end
function GetBigThing()
  local t = { fn = function() end, list = {} }
  t.self = t
  t.deep = { a = { b = { c = { d = { e = 1 } } } } }
  for i = 1, 400 do t.list[i] = i end
  return t, "second", nil, 4
end
function QuestMapFrame_OpenToQuestDetails(id) rec("OpenQuest:" .. id) return true end
MOCK.waypoints = { [102] = { 1411, 0.4512, 0.6234 }, [103] = { 1411, 45.5, 62.1 }, [104] = { 1411, 0, 0 } }
C_QuestLog.GetNextWaypoint = function(id) local w = MOCK.waypoints[id] if w then return w[1], w[2], w[3] end return nil end
MOCK.wpForMap, MOCK.questsOnMap = {}, {}
C_QuestLog.GetNextWaypointForMap = function(id, map) local w = MOCK.wpForMap[id] and MOCK.wpForMap[id][map] if w then return w[1], w[2] end return nil end
C_QuestLog.GetQuestsOnMap = function(map) return MOCK.questsOnMap[map] or {} end
C_SuperTrack.GetSuperTrackedQuestID = function() return 102 end
C_QuestLog.GetNextWaypointText = function(id) if id == 102 then return "센진 마을의 쿨 진에게 가기, ~ 보고" end return nil end
function GetProbeThing(x) MOCK.rpcHits = MOCK.rpcHits + 1 return x end
MOCK.reloads = 0
function ReloadUI() MOCK.reloads = MOCK.reloads + 1 end

-- 금지 API: 호출되면 기록
-- GetMoney 는 게임 데이터(2단계 money, 기본 켜짐)라 금지 목록이 아니다. 호출 수만 센다(꺼져 있으면 0 이어야 함)
MOCK.moneyHits = 0
function GetMoney() MOCK.moneyHits = MOCK.moneyHits + 1 return 98765 end
for _, n in ipairs({ "UnitName", "GetRealmName", "GetGuildInfo", "SendChatMessage", "ChatFrame_OpenChat",
                     "GetUnitName", "UnitFullName", "BNGetInfo", "GetNumFriends" }) do
  _G[n] = function(...) MOCK.forbidden[#MOCK.forbidden + 1] = n return nil end
end

-- 애드온 (슬롯)
local function loadAddOn(name)
  if MOCK.loaded[name] then return true, nil end
  local src = PY.slot_source(name)
  if not src then return false, "MISSING" end
  local chunk, err = _loadstring(src, "@" .. name .. "/Data.lua")
  if not chunk then PY.lua_error("slot parse " .. name .. ": " .. tostring(err)) return false, "CORRUPT" end
  local ok, e2 = _pcall(chunk, name, {})
  if not ok then PY.lua_error("slot " .. name .. ": " .. tostring(e2)) end
  MOCK.loaded[name] = true
  PY.slot_loaded(name)
  return true, nil
end
C_AddOns = { LoadAddOn = loadAddOn, IsAddOnLoaded = function(name) return MOCK.loaded[name] == true end }
MOCK.loadAddOn = loadAddOn

-- WoW 처럼 애드온마다 이름 공간 표 하나를 모든 파일의 `...` 두 번째 값으로 준다(docs/36c 14.1)
MOCK.ns = {}
function MOCK.LoadFile(src, chunkname, addon)
  local chunk, err = _loadstring(src, "@" .. chunkname)
  if not chunk then return false, err end
  addon = addon or "WowAsk"
  MOCK.ns[addon] = MOCK.ns[addon] or {}
  return _pcall(chunk, addon, MOCK.ns[addon])
end
function MOCK.Slash(msg, key) return SlashCmdList[key or "WOWASK"](msg) end
"""

STRIP = ["io", "os", "require", "dofile", "loadfile", "package", "debug"]


def L(s):
    return s.decode("latin-1") if isinstance(s, bytes) else s.encode("utf-8").decode("latin-1")


def U(s):
    return "" if s is None else str(s).encode("latin-1").decode("utf-8", errors="replace")


class MockWoW:
    def __init__(self, addon_dir, work_dir, *, flush_bytes=0, preloaded=(), remove=(), templates=None,
                 combat=False, log_path=None, collect_poll=False, onboard=False, extra_addons=()):
        # extra_addons: WowAsk 다음에 같은 세계에 로드할 애드온 폴더(폴더 이름 = 애드온 이름, <이름>.toc 의 순서대로)
        self.extra_addons = [os.path.abspath(d) for d in extra_addons]
        self.addon_name = os.path.basename(os.path.abspath(addon_dir))   # 폴더 이름 = 애드온 이름(WowAsk, WowAsk-dev)
        self.collect_poll = collect_poll   # False: 애드온의 자동 CP(수집 확인) 시각을 비운다(기존 시나리오의 슬롯 번호 보존)
        self.onboard = onboard             # False: 시작 안내의 자동 SEL 확인을 끈다(같은 이유. 49절 시험만 True)
        self.addon_dir = os.path.abspath(addon_dir)
        self.work_dir = os.path.abspath(work_dir)
        self.slots_dir = os.path.join(self.work_dir, "slots")
        self.log_path = log_path or os.path.join(self.work_dir, "Logs", "General.log")
        os.makedirs(os.path.dirname(self.log_path), exist_ok=True)
        self.flush_bytes = flush_bytes
        self.on_line = []
        self.tick_hooks = []
        self.t0 = 1000.0
        self.now_s = self.t0
        self.cpu = 0.0
        self.cpu_step = 0.003    # debugprofilestop 호출당 흐르는 ms (프레임 예산 테스트에서 키운다)
        self.epoch_base = 1796200000
        self.lines, self.file_lines, self.buf, self.flushes = [], [], [], []
        self.buf_bytes = 0
        self.chat, self.lua_errors, self.slot_loads = [], [], []
        tpls = TEMPLATES if templates is None else templates
        self.lua = lua51.LuaRuntime(unpack_returned_tuples=True, encoding="latin-1")
        py = self.lua.table_from({
            "now": lambda: self.now_s,
            "epoch": lambda: int(self.epoch_base + (self.now_s - self.t0)),
            "ms": self._ms,
            "log": self._log,
            "chat": lambda s: self.chat.append(U(s)),
            "lua_error": lambda e: self.lua_errors.append(U(e)),
            "slot_source": self._slot_source,
            "slot_loaded": lambda n: self.slot_loads.append((self.now_s - self.t0, U(n))),
            "templates": lambda: self.lua.table_from(list(tpls)),
        })
        self.lua.execute(L(LUA_MOCK), py)
        self.g = self.lua.globals()
        self.mock = self.g.MOCK
        self.mock.combat = combat
        for n in STRIP:
            self.g[n] = None
        for name in preloaded:
            self.mock.loaded[name] = True
        for path in remove:
            parts = path.split(".")
            if len(parts) == 1:
                self.g[parts[0]] = None
            elif self.g[parts[0]] is not None:
                self.g[parts[0]][parts[1]] = None

    def _ms(self):
        self.cpu += self.cpu_step
        return (self.now_s - self.t0) * 1000.0 + self.cpu

    def _stamp(self):
        t = _dt.datetime.fromtimestamp(self.epoch_base + (self.now_s - self.t0))
        ms = int(((self.now_s - self.t0) % 1) * 1000)
        return f"{t.month}/{t.day} {t.hour:02d}:{t.minute:02d}:{t.second:02d}.{ms:03d}"

    def _log(self, prio, s):
        raw = str(s).encode("latin-1")
        text = raw.decode("utf-8", errors="replace")
        self.lines.append(text)
        data = f"{self._stamp()}  [{prio}][Lua] ".encode("utf-8") + raw + b"\n"
        self.buf.append((data, text))
        self.buf_bytes += len(data)
        if self.flush_bytes <= 0 or self.buf_bytes >= self.flush_bytes:
            self.flush()

    def flush(self):
        if not self.buf:
            return
        batch, n = self.buf, self.buf_bytes
        self.buf, self.buf_bytes = [], 0
        with open(self.log_path, "ab") as f:
            f.write(b"".join(d for d, _ in batch))
        self.flushes.append((self.now_s - self.t0, n))
        for _, text in batch:
            self.file_lines.append(text)
            if "WFA|1|" in text:
                for cb in list(self.on_line):
                    cb(self, text)

    def _slot_source(self, name):
        p = os.path.join(self.slots_dir, U(name), "Data.lua")
        if not os.path.exists(p):
            return None
        with open(p, "rb") as f:
            return f.read().decode("latin-1")

    @staticmethod
    def read_toc(addon_dir, name):
        with open(os.path.join(addon_dir, name + ".toc"), encoding="utf-8") as f:
            return [ln.strip() for ln in f if ln.strip() and not ln.startswith("#")]

    def toc_files(self):
        return self.read_toc(self.addon_dir, self.addon_name)

    def _load_dir(self, addon_dir, addon):
        for name in (self.toc_files() if addon_dir == self.addon_dir else self.read_toc(addon_dir, addon)):
            rel = name.replace("\\", "/")   # TOC 는 하위 폴더를 백슬래시로 쓴다 (Core\\Core.lua)
            if addon_dir != self.addon_dir and not os.path.exists(os.path.join(addon_dir, *rel.split("/"))):
                continue   # WoW 처럼 확장 애드온의 없는 TOC 파일은 조용히 건너뛴다(생성 파일 WarmIds.lua 등). 본 애드온은 엄격하다
            with open(os.path.join(addon_dir, *rel.split("/")), "rb") as f:
                src = f.read()
            res = self.mock.LoadFile(src.decode("latin-1"), addon + "/" + rel, addon)
            ok = res[0] if isinstance(res, tuple) else res
            if not ok:
                raise AssertionError(f"load error {addon}/{name}: {U(res[1])}")

    def load_addon(self, sv_source=None):
        if sv_source:
            self.lua.execute(L(sv_source))
        self._load_dir(self.addon_dir, self.addon_name)
        for d in self.extra_addons:
            self._load_dir(d, os.path.basename(d))
        if not self.collect_poll:
            for name in [self.addon_name] + [os.path.basename(d) for d in self.extra_addons]:
                ns = self.mock.ns[name]
                if ns is not None and ns.COLLECT is not None:
                    ns.COLLECT.CP_DELAYS = self.lua.table_from([])
        if not self.onboard:
            for name in [self.addon_name] + [os.path.basename(d) for d in self.extra_addons]:
                ns = self.mock.ns[name]
                if ns is not None and ns.ONBOARD is not None:
                    ns.ONBOARD.ENABLED = False

    def boot(self, sv_source=None):
        self.load_addon(sv_source)
        self.mock.Fire("ADDON_LOADED", self.addon_name)
        for d in self.extra_addons:
            self.mock.Fire("ADDON_LOADED", os.path.basename(d))
        self.mock.Fire("PLAYER_ENTERING_WORLD", True, False)

    def slash(self, msg):
        self.mock.Slash(L(msg))

    def run_until(self, pred, max_sec=300.0, dt=1 / 60):
        end = self.now_s + max_sec
        while self.now_s < end:
            if pred(self):
                return True
            nxt = self.mock.NextDue()
            step = dt
            hasu = self.mock.HasOnUpdate()
            if nxt is not None and not hasu and nxt - self.now_s > dt:
                step = nxt - self.now_s
            elif nxt is None and not hasu:
                step = 1.0
            for h in self.tick_hooks:
                hd = h.next_due()
                if hd is not None:
                    step = min(step, max(hd - self.now_s, dt))
            step = min(step, max(end - self.now_s, 1e-6))
            self.now_s += step
            for h in self.tick_hooks:
                h.tick(self)
            self.mock.Step(step)
        return pred(self)

    def advance(self, sec):
        self.run_until(lambda m: False, max_sec=sec)

    def to_py(self, obj, depth=0):
        tp = self.lua.eval("type")(obj)
        if tp == "table":
            return {(U(k) if isinstance(k, str) else k): self.to_py(v, depth + 1) for k, v in obj.items()}
        if tp == "string":
            return U(obj)
        if tp in ("number", "boolean", "nil"):
            return obj
        raise AssertionError(f"non-serializable {tp}")
