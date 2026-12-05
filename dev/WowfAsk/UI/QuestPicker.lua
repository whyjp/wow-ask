-- WowfAsk UI/QuestPicker: 입력줄 옆 `퀘스트` 버튼과 보유 퀘스트 고르기 팝업. 공용 도구(call, makeFrame, 색 표 등)는 UI/Kit.lua 가 A.ui.kit 으로 내놓는다.
local A = WowfAsk
local U = A.ui
local K = U.kit
local call, makeText, makeFrame, backdrop, show, num = K.call, K.makeText, K.makeFrame, K.backdrop, K.show, K.num
local FONT_SMALL, WHITE, SHIELD_TOP, PAD, Y_INPUT, ROW_INPUT, C = K.FONT_SMALL, K.WHITE, K.SHIELD_TOP, K.PAD, K.Y_INPUT, K.ROW_INPUT, K.C

---------------------------------------------------------------------------
-- 퀘스트 고르기 (계약 40절): 캐릭터가 지금 퀘스트 일지에 가진 퀘스트를 일지의 지역 헤더별로 묶어 보여 주고,
-- 하나를 누르면 입력줄 커서 위치에 그 퀘스트의 이름(일지에 보이는 현지화 이름)을 넣는다. 전송은 하지 않는다.
-- 일지는 팝업을 열 때만 읽는다(A.QuestLogRecords, State/State.lua 의 상태 수집과 같은 읽기 경로). 이벤트 구독·폴링 없음.
---------------------------------------------------------------------------
A.QBTN_W, A.QBTN_GAP = 64, 6      -- 입력줄 왼쪽 `퀘스트` 버튼 폭, 입력 칸과의 간격
local POP_W, ROW_H, TITLE_H, POP_PAD = 340, 22, 26, 6
local NOTE_H = 36                  -- 접힌 지역 안내(두 줄) 높이
local NOTE_TEXT = "접힌 지역이 있습니다. 퀘스트 일지에서 펼치면 더 보입니다"
local MIN_ROWS = 3
local SPECIAL_MAIN = "WowfAskFrame"

---------------------------------------------------------------------------
-- 순수 함수 (프레임 없음)
---------------------------------------------------------------------------
-- 일지 제목 -> 입력줄에 넣을 이름. 일지가 주는 제목을 그대로 쓰고, `|`(이스케이프 시작 글자)와 제어 문자만 공백으로 바꾼 뒤
-- 연속 공백을 하나로 줄여 앞뒤를 다듬는다. 남는 것이 없으면 nil. 레벨 접두·완료 접미를 떼는 규칙은 없다(API 는 제목에 붙이지 않는다).
function A.QuestPickerName(title)
  if type(title) ~= "string" then return nil end
  local s = string.gsub(title, "[%z\1-\31\127|]", " ")
  s = A.Trim((string.gsub(s, "%s+", " ")))
  if s == "" then return nil end
  return s
end

-- 일지 레코드({ id, lv, done, zone, title, obj } 목록) -> 지역 묶음 목록 { { zone, current, items = { { name, done } } } }
-- 순서는 일지 순서. 지금 있는 지역(curZone)과 이름이 같은 묶음은 맨 앞으로 올린다. 헤더 없는 퀘스트의 묶음 이름은 "".
function A.QuestPickerGroups(records, curZone)
  local groups, byZone = {}, {}
  for _, r in ipairs(records or {}) do
    local name = A.QuestPickerName(r[5])
    if name then
      local z = type(r[4]) == "string" and r[4] or ""
      local g = byZone[z]
      if not g then
        g = { zone = z, current = (curZone ~= nil and z ~= "" and z == curZone), items = {} }
        byZone[z] = g
        groups[#groups + 1] = g
      end
      g.items[#g.items + 1] = { name = name, done = (r[3] == 1) }
    end
  end
  for i, g in ipairs(groups) do
    if g.current and i > 1 then
      table.remove(groups, i)
      table.insert(groups, 1, g)
      break
    end
  end
  return groups
end

-- 입력줄 텍스트와 커서 위치(문자 수, 0 = 맨 앞)에 이름을 끼운 새 텍스트와 새 커서 위치. 글자수 상한(maxChars)을 넘으면 nil.
-- 앞 글자가 공백이 아니면 앞에 공백, 뒤 글자가 공백이 아니거나 뒤가 비었으면 뒤에 공백(이어서 문장을 쓸 수 있게).
-- 공백까지 넣으면 상한을 넘고 이름만 들어가면 상한 안이면 뒤 공백만 뺀다. 커서 위치를 읽지 못했거나 범위 밖이면 맨 끝에 붙인다.
function A.QuestPickerCompose(text, pos, name, maxChars)
  text = type(text) == "string" and text or ""
  if type(name) ~= "string" or name == "" then return nil end
  local len = A.Utf8Len(text)
  if type(pos) ~= "number" or pos ~= pos or pos < 0 or pos > len then pos = len end
  pos = math.floor(pos)
  local before = A.Utf8Truncate(text, pos)
  local after = string.sub(text, string.len(before) + 1)
  local pre = (before ~= "" and not string.find(before, "%s$")) and " " or ""
  local post = string.find(after, "^%s") and "" or " "
  local cands = { pre .. name .. post }
  if post ~= "" then cands[2] = pre .. name end
  for _, ins in ipairs(cands) do
    if len + A.Utf8Len(ins) <= maxChars then
      return before .. ins .. after, pos + A.Utf8Len(ins)
    end
  end
  return nil
end

---------------------------------------------------------------------------
-- 입력줄에 넣기
---------------------------------------------------------------------------
-- 커서 위치(문자 수). 문자 단위인 GetUTF8CursorPosition 이 있으면 그것을 먼저 쓴다(바이트 단위일 수 있는 GetCursorPosition 은 폴백) [미검증]
local function cursorPos()
  local getter = K.has(U.input, "GetUTF8CursorPosition") and "GetUTF8CursorPosition" or "GetCursorPosition"
  local ok, p = call(U.input, getter)
  if ok then return num(true, p) end
  return nil
end

-- 이름을 입력줄 커서 위치에 넣고 입력줄에 포커스를 돌려준다(전송은 하지 않는다). 반환: 넣었는지
-- 선택 영역이 있어도 대체하지 않는다: 글을 통째로 다시 써서(SetText) 선택이 풀리고, 읽은 커서 위치에 이름을 끼운다.
function A.QuestPickerInsert(name)
  local input = U.input
  if not input or type(name) ~= "string" then return false end
  local text = A.InputText()
  -- 팝업을 열 때 읽어 둔 커서 위치: 열린 동안 글이 안 바뀌었으면 그 값(버튼을 눌러 포커스가 풀린 클라이언트에서 위치가 바뀌었을 수 있다 [미검증])
  local pos = (U.qpText == text and U.qpPos ~= nil) and U.qpPos or cursorPos()
  local new, newPos = A.QuestPickerCompose(text, pos, name, A.TEXT_MAX_CHARS)
  A.CloseQuestPicker()
  if not new then
    if not U.ghost then call(input, "SetFocus") end
    A.Notice("입력줄이 가득 차서 퀘스트 이름을 넣지 못했습니다 (최대 " .. A.TEXT_MAX_CHARS .. "자)")
    return false
  end
  call(input, "SetText", new)
  if not U.ghost then call(input, "SetFocus") end   -- 포커스가 없으면 다음 글자가 게임 키 입력으로 간다
  -- 맨 끝에 넣었으면 SetText 가 커서를 끝에 두므로 위치를 따로 정하지 않는다(커서 단위를 몰라도 이어서 쓰는 글이 이름 뒤에 붙는다)
  if newPos < A.Utf8Len(new) then call(input, "SetCursorPosition", newPos) end
  return true
end

---------------------------------------------------------------------------
-- 팝업
---------------------------------------------------------------------------
-- ESC(CloseSpecialWindows)는 UISpecialFrames 의 보이는 프레임을 전부 닫는다. 팝업이 열린 동안만 메인 창을 목록에서 빼서
-- ESC 한 번에 팝업만 닫히게 하고, 팝업이 닫히면(다음 프레임에) 되돌린다. 닫는 도중 목록을 바꾸면 되돌린 창이 같은 ESC 에 닫히므로 한 프레임 미룬다.
local function specialList()
  local t = A.G("UISpecialFrames")
  return type(t) == "table" and t or nil
end

local function specialRemove(name)
  local t, hit = specialList(), false
  if not t then return false end
  for i = #t, 1, -1 do
    if t[i] == name then pcall(table.remove, t, i); hit = true end
  end
  return hit
end

local function specialAdd(name)
  local t = specialList()
  if not t then return end
  for i = 1, #t do if t[i] == name then return end end
  pcall(table.insert, t, name)
end

function A.QuestPickerOpen()
  local p = U.qpPop
  if not p then return false end
  local ok, sh = call(p, "IsShown")
  return ok and sh == true
end

function A.CloseQuestPicker()
  if not U.qpPop then return end
  call(U.qpPop, "Hide")
  call(U.qpCatch, "Hide")
end

-- 항목 하나(헤더 줄 또는 퀘스트 줄)를 그린다
local function paintRow(r, item)
  if not item then show(r.frame, false); r.item = nil; return end
  r.item = item
  show(r.frame, true)
  if item.kind == "quest" then
    call(r.text, "SetText", item.done and (item.name .. "  (완료)") or item.name)
    local c = item.done and C.dim or C.text
    call(r.text, "SetTextColor", c[1], c[2], c[3])
    call(r.text, "SetPoint", "LEFT", r.frame, "LEFT", 14, 0)
    call(r.text, "SetWidth", POP_W - 2 * POP_PAD - 14 - 6)
    call(r.frame, "EnableMouse", true)
  else
    call(r.text, "SetText", item.zone)
    local c = item.current and C.accent or C.dim
    call(r.text, "SetTextColor", c[1], c[2], c[3])
    call(r.text, "SetPoint", "LEFT", r.frame, "LEFT", 4, 0)
    call(r.text, "SetWidth", POP_W - 2 * POP_PAD - 8)
    call(r.frame, "EnableMouse", false)   -- 헤더 줄은 누를 수 없다
  end
  call(r.frame, "SetBackdropColor", 0, 0, 0, 0)
end

local function ensureRow(i)
  U.qpRows = U.qpRows or {}
  if U.qpRows[i] then return U.qpRows[i] end
  local row = makeFrame("Button", nil, U.qpPop, { "BackdropTemplate" })
  if not row then return nil end
  call(row, "SetSize", POP_W - 2 * POP_PAD, ROW_H)
  call(row, "SetBackdrop", { bgFile = WHITE })
  call(row, "SetBackdropColor", 0, 0, 0, 0)
  call(row, "SetPoint", "TOPLEFT", U.qpPop, "TOPLEFT", POP_PAD, -(TITLE_H + (i - 1) * ROW_H))
  local r = { frame = row }
  r.text = makeText(row, FONT_SMALL, "text")
  call(r.text, "SetWordWrap", false)
  call(row, "SetScript", "OnClick", function()
    if r.item and r.item.kind == "quest" then A.QuestPickerInsert(r.item.name) end
  end)
  call(row, "SetScript", "OnEnter", function(self)
    if r.item and r.item.kind == "quest" then call(self, "SetBackdropColor", C.sel[1], C.sel[2], C.sel[3], C.sel[4] or 1) end
  end)
  call(row, "SetScript", "OnLeave", function(self) call(self, "SetBackdropColor", 0, 0, 0, 0) end)
  U.qpRows[i] = r
  return r
end

-- 한 번에 보이는 줄 수: 입력줄 위에서 제목 줄 아래까지 들어가는 만큼(최소 3줄)
local function maxRows()
  local avail = (U.h or A.WIN_H) - SHIELD_TOP - (Y_INPUT + ROW_INPUT + 4) - 6
  local note = U.qpCollapsed and NOTE_H or 0
  return math.max(MIN_ROWS, math.floor((avail - TITLE_H - POP_PAD - note) / ROW_H))
end

-- 지금 쥔 목록(U.qpItems)과 스크롤 위치(U.qpOffset)대로 줄과 높이를 다시 그린다
function A.RefreshQuestPicker()
  local p = U.qpPop
  if not p then return end
  local items = U.qpItems or {}
  local cap = maxRows()
  local n = #items
  local over = n > cap
  local rows = over and cap or n
  local maxOff = math.max(0, n - rows)
  U.qpOffset = math.max(0, math.min(U.qpOffset or 0, maxOff))
  for i = 1, rows do
    local r = ensureRow(i)
    if r then paintRow(r, items[U.qpOffset + i]) end
  end
  for i = rows + 1, #(U.qpRows or {}) do paintRow(U.qpRows[i], nil) end
  call(p, "SetSize", POP_W, TITLE_H + rows * ROW_H + (U.qpCollapsed and NOTE_H or 0) + POP_PAD)
  show(U.qpNote, U.qpCollapsed and true or false)
  call(U.qpTitle, "SetText", U.qpTitleText or "")
  call(U.qpHint, "SetText", over and "휠로 넘기기" or "")
end

-- 팝업과 바깥 클릭 받이를 창 크기에 맞춘다(Layout 이 부른다)
function A.LayoutQuestPicker()
  local f = U.frame
  if not (f and U.qpPop) then return end
  local w, h = U.w or A.WIN_W, U.h or A.WIN_H
  call(U.qpCatch, "ClearAllPoints")
  call(U.qpCatch, "SetPoint", "TOPLEFT", f, "TOPLEFT", 1, -SHIELD_TOP)
  call(U.qpCatch, "SetSize", w - 2, h - SHIELD_TOP - 1)
  call(U.qpPop, "ClearAllPoints")
  call(U.qpPop, "SetPoint", "BOTTOMLEFT", f, "BOTTOMLEFT", PAD, Y_INPUT + ROW_INPUT + 4)
  if A.QuestPickerOpen() then A.RefreshQuestPicker() end
end

local function build()
  if U.qpPop then return U.qpPop end
  local f = U.frame
  if not f then return nil end
  -- 바깥 클릭 받이: 창 전체(제목 줄 아래)를 덮는 투명 버튼. 누르면 팝업이 닫힌다(그 클릭은 아래로 가지 않는다)
  local catch = makeFrame("Button", "WowfAskQuestPickerCatcher", f, {}, "picker", 0)
  if not catch then return nil end
  U.qpCatch = catch
  call(catch, "EnableMouse", true)
  call(catch, "EnableMouseWheel", true)
  call(catch, "SetScript", "OnMouseWheel", function() end)
  call(catch, "SetScript", "OnClick", function() A.CloseQuestPicker() end)
  call(catch, "Hide")
  local p = makeFrame("Frame", "WowfAskQuestPicker", f, { "BackdropTemplate" }, "picker", 1)
  if not p then return nil end
  U.qpPop = p
  backdrop(p, "panelBg", "border")
  call(p, "EnableMouse", true)
  call(p, "EnableMouseWheel", true)
  call(p, "SetScript", "OnMouseWheel", function(_, delta)
    U.qpOffset = (U.qpOffset or 0) - (delta or 0)
    A.RefreshQuestPicker()
  end)
  U.qpTitle = makeText(p, FONT_SMALL, "title")
  call(U.qpTitle, "SetPoint", "TOPLEFT", p, "TOPLEFT", POP_PAD + 2, -7)
  U.qpHint = makeText(p, FONT_SMALL, "dim")
  call(U.qpHint, "SetPoint", "TOPRIGHT", p, "TOPRIGHT", -(POP_PAD + 2), -7)
  -- 접힌 지역 안내: 팝업 맨 아래 고정 두 줄(목록이 넘쳐도 항상 보인다)
  U.qpNote = makeText(p, FONT_SMALL, "dim")
  call(U.qpNote, "SetPoint", "BOTTOMLEFT", p, "BOTTOMLEFT", POP_PAD + 2, POP_PAD + 2)
  call(U.qpNote, "SetWidth", POP_W - 2 * POP_PAD - 4)
  call(U.qpNote, "SetWordWrap", true)
  call(U.qpNote, "SetJustifyV", "BOTTOM")
  call(U.qpNote, "SetText", NOTE_TEXT)
  call(U.qpNote, "Hide")
  call(p, "SetScript", "OnShow", function()
    specialRemove(SPECIAL_MAIN)
    specialAdd("WowfAskQuestPicker")
  end)
  call(p, "SetScript", "OnHide", function()
    call(U.qpCatch, "Hide")
    -- 열고 닫기를 타이머 전에 되풀이해도 마지막 닫힘이 복구를 예약하도록 항상 예약한다(specialAdd 는 중복을 막는다)
    A.After(0, function() if not A.QuestPickerOpen() then specialAdd(SPECIAL_MAIN) end end)
  end)
  call(p, "Hide")
  A.LayoutQuestPicker()
  return p
end

-- 팝업을 열 때마다 일지를 다시 읽는다
function A.OpenQuestPicker()
  if U.ghost then return false end
  local f = A.BuildWindow()
  if not f then return false end
  local p = build()
  if not p then return false end
  local recs, collapsed = A.QuestLogRecords()
  U.qpCollapsed = collapsed == true
  local zok, cur = A.CallG("GetRealZoneText")
  local groups = A.QuestPickerGroups(recs, (zok and type(cur) == "string" and cur ~= "") and cur or nil)
  local items, count = {}, 0
  for _, g in ipairs(groups) do
    items[#items + 1] = { kind = "head", zone = (g.zone ~= "" and g.zone or "기타") .. (g.current and "  · 현재 지역" or ""), current = g.current }
    for _, q in ipairs(g.items) do
      items[#items + 1] = { kind = "quest", name = q.name, done = q.done }
      count = count + 1
    end
  end
  if recs == nil then
    items = { { kind = "head", zone = "퀘스트 일지를 읽을 수 없습니다" } }
    U.qpTitleText = "진행 중 퀘스트"
  elseif count == 0 then
    items = { { kind = "head", zone = "진행 중인 퀘스트가 없습니다" } }
    U.qpTitleText = "진행 중 퀘스트"
  else
    U.qpTitleText = "진행 중 퀘스트 " .. count .. "개"
  end
  U.qpItems, U.qpOffset = items, 0
  U.qpText, U.qpPos = A.InputText(), cursorPos()
  A.ReapplyZ()
  A.LayoutQuestPicker()
  A.RefreshQuestPicker()
  call(U.qpCatch, "Show")
  call(p, "Show")
  return true
end

function A.ToggleQuestPicker()
  if A.QuestPickerOpen() then A.CloseQuestPicker(); return false end
  return A.OpenQuestPicker()
end

-- 입력줄 왼쪽 `퀘스트` 버튼 (Window.lua 의 입력 줄 만들기에서 부른다)
function A.BuildQuestButton(f)
  U.questBtn = K.makeButton(f, "WowfAskQuestButton", "퀘스트", A.QBTN_W, ROW_INPUT, "controls")
  call(U.questBtn, "SetScript", "OnClick", function() A.ToggleQuestPicker() end)
  call(U.questBtn, "SetScript", "OnEnter", function(self)
    local tt = A.G("GameTooltip")
    if tt then
      call(tt, "SetOwner", self, "ANCHOR_TOP")
      call(tt, "SetText", "진행 중인 퀘스트 고르기")
      call(tt, "AddLine", "지역별로 묶인 퀘스트 중 하나를 고르면 입력줄 커서 위치에 정확한 이름이 들어갑니다. 전송은 하지 않습니다.", 1, 1, 1, true)
      call(tt, "Show")
    end
  end)
  call(U.questBtn, "SetScript", "OnLeave", function() call(A.G("GameTooltip"), "Hide") end)
end
