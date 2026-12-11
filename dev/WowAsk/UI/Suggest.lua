-- WowAsk UI/Suggest: 입력줄 이름 추천 팝업(계약 51절). 입력줄에 단어를 칠 때마다 로컬 색인(Core/NameSearch.lua)에서 찾아
-- `[퀘스트] 이름` 같은 종류 표기와 함께 입력줄 위에 보인다. 입력은 그대로 두고, 하나를 누르거나 Tab 을 누르면 친 단어를 그 이름의 링크로 바꾼다.
-- 서비스·네트워크 없이 애드온만으로 동작한다. 공용 도구(call, makeFrame, 색 표 등)는 UI/Kit.lua 가 A.ui.kit 으로 내놓는다.
local _, A = ...
local L = A.L
local U = A.ui
local K = U.kit
local call, makeText, makeFrame, backdrop, show = K.call, K.makeText, K.makeFrame, K.backdrop, K.show
local FONT_SMALL, WHITE, C = K.FONT_SMALL, K.WHITE, K.C

A.SUGGEST_DELAY = 0.12   -- 입력이 멈춘 뒤 검색까지(초). 타자마다 바로 찾지 않고 마지막 입력만 찾는다
A.SUGGEST_VIEW = 10      -- 한 번에 보이는 줄 수(더 있으면 위/아래 키·마우스 휠로 넘긴다)
local ROW_H, POP_PAD, POP_MIN_W, POP_MAX_W, FOOT_H = 20, 4, 260, 460, 16
local COLOR_KEY = { q = "q", g = "g", s = "s", a = "m" }   -- Theme.SEMANTIC.ref 의 색 키(지역은 지도 색)

-- 추천 사용 여부: 저장값 A.DB().suggest 가 false 일 때만 끈다(기본 켬). `/wfa 추천` 으로 바꾼다.
function A.SuggestEnabled()
  local db = A.DB()
  return not (type(db) == "table" and db.suggest == false)
end

function A.SuggestOpen()
  local p = U.sgPop
  if not p then return false end
  local ok, sh = call(p, "IsShown")
  return ok and sh == true
end

function A.SuggestHide()
  U.sgToken = (U.sgToken or 0) + 1   -- 기다리는 검색을 취소한다
  U.sgItems, U.sgSpan, U.sgSel, U.sgTop = nil, nil, nil, 0
  if U.sgPop then call(U.sgPop, "Hide") end
end

local function labelOf(it)
  local T = A.Theme
  local esc = T and T.Esc(T.SEMANTIC.ref[COLOR_KEY[it.k]] or "#ffffff") or "ffffffff"
  return "|c" .. esc .. "[" .. L(A.NAME_LABEL[it.k]) .. "]|r " .. it.name
end

local function paintSel()
  for i, r in ipairs(U.sgRows or {}) do
    local c = ((U.sgTop or 0) + i == U.sgSel) and C.sel or nil
    if c then call(r.frame, "SetBackdropColor", c[1], c[2], c[3], c[4] or 1) else call(r.frame, "SetBackdropColor", 0, 0, 0, 0) end
  end
end

local function ensureRow(i)
  U.sgRows = U.sgRows or {}
  if U.sgRows[i] then return U.sgRows[i] end
  local row = makeFrame("Button", nil, U.sgPop, { "BackdropTemplate" })
  if not row then return nil end
  call(row, "SetBackdrop", { bgFile = WHITE })
  call(row, "SetBackdropColor", 0, 0, 0, 0)
  call(row, "SetHeight", ROW_H)
  call(row, "SetPoint", "TOPLEFT", U.sgPop, "TOPLEFT", POP_PAD, -(POP_PAD + (i - 1) * ROW_H))
  local r = { frame = row }
  r.text = makeText(row, FONT_SMALL, "text")
  call(r.text, "SetWordWrap", false)
  call(r.text, "SetPoint", "LEFT", row, "LEFT", 6, 0)
  call(row, "SetScript", "OnClick", function() A.SuggestAccept((U.sgTop or 0) + i) end)
  call(row, "SetScript", "OnEnter", function() U.sgSel = (U.sgTop or 0) + i; paintSel() end)
  U.sgRows[i] = r
  return r
end

local function build()
  if U.sgPop then return U.sgPop end
  local f = U.frame
  if not (f and U.input) then return nil end
  local p = makeFrame("Frame", A.GName("Suggest"), f, { "BackdropTemplate" }, "picker", 1)
  if not p then return nil end
  U.sgPop = p
  backdrop(p, "panelBg", "border")
  call(p, "EnableMouse", true)
  call(p, "EnableMouseWheel", true)
  call(p, "SetScript", "OnMouseWheel", function(_, delta) A.SuggestScroll(delta > 0 and -1 or 1) end)
  p.foot = makeText(p, FONT_SMALL, "text")
  call(p.foot, "SetPoint", "BOTTOMRIGHT", p, "BOTTOMRIGHT", -POP_PAD - 6, POP_PAD + 1)
  call(p, "Hide")
  return p
end

-- 지금 쥔 추천(U.sgItems)대로 줄과 크기를 다시 그린다. 입력줄 바로 위에 붙는다(입력줄이 자라면 따라 올라간다).
function A.SuggestPaint()
  local p = U.sgPop
  if not p then return end
  local items = U.sgItems or {}
  local w = math.max(POP_MIN_W, math.min(POP_MAX_W, math.floor(U.inputW or POP_MIN_W)))
  call(p, "ClearAllPoints")
  call(p, "SetPoint", "BOTTOMLEFT", U.input, "TOPLEFT", 0, 4)
  local view = math.min(#items, A.SUGGEST_VIEW)
  local more = #items > view
  local top = math.max(0, math.min(U.sgTop or 0, #items - view))
  U.sgTop = top
  call(p, "SetSize", w, view * ROW_H + 2 * POP_PAD + (more and FOOT_H or 0))
  for i = 1, view do
    local r = ensureRow(i)
    if r then
      call(r.frame, "SetWidth", w - 2 * POP_PAD)
      call(r.text, "SetWidth", w - 2 * POP_PAD - 12)
      call(r.text, "SetText", labelOf(items[top + i]))
      call(r.text, "SetTextColor", C.text[1], C.text[2], C.text[3])
      show(r.frame, true)
    end
  end
  for i = view + 1, #(U.sgRows or {}) do show(U.sgRows[i].frame, false) end
  if p.foot then
    call(p.foot, "SetText", more and L("%d/%d (↓ 더 보기)", U.sgSel or 1, #items) or "")
    call(p.foot, "SetTextColor", C.dim and C.dim[1] or 0.7, C.dim and C.dim[2] or 0.7, C.dim and C.dim[3] or 0.7)
    show(p.foot, more)
  end
  paintSel()
end

-- 추천을 다시 찾는다(입력 멈춘 뒤). 입력줄에 포커스가 있고 추천이 켜져 있고 퀘스트 팝업이 닫혀 있을 때만 보인다.
function A.SuggestUpdate()
  if not (A.SuggestEnabled() and U.input) or U.ghost then return A.SuggestHide() end
  local okF, focused = call(U.input, "HasFocus")
  if not (okF and focused == true) then return A.SuggestHide() end
  if type(A.QuestPickerOpen) == "function" and A.QuestPickerOpen() then return A.SuggestHide() end
  local text = A.InputText()
  if U.sgDebug then A.Print(string.format("[suggest] text=%q cursor=%s ime=%s eff=%s", text, tostring(A.InputCursorPos()), tostring(A.InputComposing()), tostring(A.InputEffectivePos(text)))) end
  local list, s, e = A.NameSuggest(text, A.InputEffectivePos(text))
  if not list then return A.SuggestHide() end
  local p = build()
  if not p then return false end
  U.sgItems, U.sgSpan, U.sgSel, U.sgTop = list, { s = s, e = e, text = text }, 1, 0
  A.SuggestPaint()
  call(p, "Show")
  return true
end

-- 입력이 바뀔 때마다 부른다: 마지막 입력 뒤 A.SUGGEST_DELAY 초에 한 번만 찾는다. 글이 비면 바로 닫는다.
function A.SuggestSchedule()
  U.sgToken = (U.sgToken or 0) + 1
  local t = U.sgToken
  if A.InputText() == "" then return A.SuggestHide() end
  A.After(A.SUGGEST_DELAY, function() if U.sgToken == t then A.SuggestUpdate() end end)
end

-- 추천 i(기본: 고른 줄)로 친 단어를 바꾼다. 반환: 바꿨는지
function A.SuggestAccept(i)
  local it = U.sgItems and U.sgItems[i or U.sgSel or 1]
  local span = U.sgSpan
  if not (it and span) then return false end
  if A.InputText() ~= span.text then A.SuggestHide(); return false end   -- 그새 글이 바뀌었다
  local ins = A.InputLinkText(it.k, it.id, it.name)
  A.SuggestHide()
  return A.InputReplace(span.s, span.e, ins)
end

-- 위/아래: 고른 줄을 옮긴다(입력줄이 한 줄일 때만. 여러 줄이면 위/아래는 커서 이동이다). 반환: 처리했는지
function A.SuggestMove(delta)
  if not A.SuggestOpen() or not U.sgItems or (U.inputRows or 1) > 1 then return false end
  local n = #U.sgItems
  U.sgSel = ((((U.sgSel or 1) - 1 + delta) % n) + 1)
  local view, top = math.min(n, A.SUGGEST_VIEW), U.sgTop or 0
  if U.sgSel <= top then top = U.sgSel - 1 elseif U.sgSel > top + view then top = U.sgSel - view end
  U.sgTop = top
  A.SuggestPaint()
  return true
end

-- 마우스 휠: 보이는 창만 넘긴다(고른 줄은 창 안으로 끌어온다)
function A.SuggestScroll(delta)
  if not A.SuggestOpen() or not U.sgItems then return false end
  local n = #U.sgItems
  local view = math.min(n, A.SUGGEST_VIEW)
  U.sgTop = math.max(0, math.min(n - view, (U.sgTop or 0) + delta))
  U.sgSel = math.max(U.sgTop + 1, math.min(U.sgTop + view, U.sgSel or 1))
  A.SuggestPaint()
  return true
end

-- 포커스를 잃고도 팝업 위에 마우스가 없으면 닫는다(팝업을 누르는 동안 포커스가 풀리는 클라이언트 대비로 잠시 기다린다)
function A.SuggestFocusLost()
  A.After(0.25, function()
    if not A.SuggestOpen() then return end
    local okF, focused = call(U.input, "HasFocus")
    if okF and focused == true then return end
    local okM, over = call(U.sgPop, "IsMouseOver")
    if okM and over == true then return end
    A.SuggestHide()
  end)
end
