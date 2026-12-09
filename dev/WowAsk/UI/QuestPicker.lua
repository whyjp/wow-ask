-- WowAsk UI/QuestPicker: 입력줄 옆 `퀘스트` 버튼과 보유 퀘스트 고르기 팝업. 공용 도구(call, makeFrame, 색 표 등)는 UI/Kit.lua 가 A.ui.kit 으로 내놓는다.
local _, A = ...
local L = A.L
local U = A.ui
local K = U.kit
local call, makeText, makeFrame, backdrop, show, num = K.call, K.makeText, K.makeFrame, K.backdrop, K.show, K.num
local FONT_SMALL, WHITE, SHIELD_TOP, PAD, Y_INPUT, ROW_INPUT, C = K.FONT_SMALL, K.WHITE, K.SHIELD_TOP, K.PAD, K.Y_INPUT, K.ROW_INPUT, K.C

---------------------------------------------------------------------------
-- 퀘스트 고르기 (계약 40절): 캐릭터가 지금 퀘스트 일지에 가진 퀘스트를 일지의 지역 헤더별로 묶어 보여 주고,
-- 줄은 `[레벨] 이름` 을 내 레벨 대비 난이도 색으로 칠한다(40.5). 하나를 누르면 입력줄 커서 위치에 그 퀘스트의 링크
-- (이름은 일지에 보이는 현지화 이름)를 넣는다. 전송은 하지 않는다. 전송 글에서는 링크가 이름 평문이 된다(Core/Meta.lua 의 A.InputPlain).
-- 일지는 팝업을 열 때만 읽는다(A.QuestLogRecords, State/State.lua 의 상태 수집과 같은 읽기 경로). 이벤트 구독·폴링 없음.
---------------------------------------------------------------------------
A.QBTN_W, A.QBTN_GAP = 64, 6      -- 입력줄 왼쪽 `퀘스트` 버튼 폭, 입력 칸과의 간격
local POP_W, ROW_H, TITLE_H, POP_PAD = 340, 22, 26, 6
local NOTE_H = 36                  -- 접힌 지역 안내(두 줄) 높이
local NOTE_TEXT = A.N("접힌 지역이 있습니다. 퀘스트 일지에서 펼치면 더 보입니다")
local MIN_ROWS = 3
local SPECIAL_MAIN = A.GName("Frame")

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

-- 일지 레코드({ id, lv, done, zone, title, obj } 목록) -> 지역 묶음 목록 { { zone, current, items = { { name, done, id, lv } } } }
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
      g.items[#g.items + 1] = { name = name, done = (r[3] == 1), id = r[1], lv = r[2] }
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

-- 입력줄 원문과 커서 위치(원문 문자 수, 0 = 맨 앞)에 넣을 글(퀘스트 링크 또는 이름)을 끼운 새 원문과 새 커서 위치. 상한을 넘으면 nil.
-- 상한(maxChars)은 평문 길이(A.InputPlainLen: 링크는 이름 글자 수)로 센다. 커서가 링크 안쪽이면 그 링크 뒤로 옮긴다.
-- 앞 글자가 공백이 아니면 앞에 공백, 뒤 글자가 공백이 아니거나 뒤가 비었으면 뒤에 공백(이어서 문장을 쓸 수 있게).
-- 공백까지 넣으면 상한을 넘고 이름만 들어가면 상한 안이면 뒤 공백만 뺀다. 커서 위치를 읽지 못했거나 범위 밖이면 맨 끝에 붙인다.
-- 못 넣으면 nil 과 이유("plain" = 평문 상한, "raw" = 원문 상한 A.INPUT_RAW_MAX).
function A.QuestPickerCompose(text, pos, name, maxChars)
  text = type(text) == "string" and text or ""
  if type(name) ~= "string" or name == "" then return nil end
  local len = A.Utf8Len(text)
  if type(pos) ~= "number" or pos ~= pos or pos < 0 or pos > len then pos = len end
  pos = math.floor(pos)
  local before = A.Utf8Truncate(text, pos)
  local cut = string.len(before)
  for _, sp in ipairs(A.InputLinkSpans(text)) do
    if sp[1] <= cut and cut < sp[2] then before = string.sub(text, 1, sp[2]); pos = A.Utf8Len(before) end
  end
  local after = string.sub(text, string.len(before) + 1)
  local pre = (before ~= "" and not string.find(before, "%s$")) and " " or ""
  local post = string.find(after, "^%s") and "" or " "
  local cands = { pre .. name .. post }
  if post ~= "" then cands[2] = pre .. name end
  for _, ins in ipairs(cands) do
    local new = before .. ins .. after
    if A.InputPlainLen(new) <= maxChars then
      if A.Utf8Len(new) > A.INPUT_RAW_MAX then return nil, "raw" end   -- 입력줄 SetMaxLetters(원문 상한)를 넘으면 클라이언트가 자른다
      return new, pos + A.Utf8Len(ins)
    end
  end
  return nil, "plain"
end

---------------------------------------------------------------------------
-- 레벨과 난이도 색 (계약 40.5)
---------------------------------------------------------------------------
-- 회색이 되는 내 레벨(퀘스트 레벨 기준, 클래식 Era 표): 퀘스트 레벨 4 이하 +5, 5~13 +6, 14~22 +7, 23~31 +8, 32~40 +9, 41~49 +10, 50~58 +11, 59 이상 +12.
-- 내 레벨이 이 값 이상이면 회색. [관찰] Questie/Modules/Journey/QuestDetailsFrame.lua 의 GetLevelDifficultyRanges(Era, "values observed on wowhead") 와 같은 표.
-- C_QuestLog.GetTrivialRange 가 없을 때의 폴백이다.
function A.QuestGrayLevel(qlv)
  if type(qlv) ~= "number" or qlv <= 0 then return nil end
  local add
  if qlv <= 4 then add = 5 elseif qlv <= 13 then add = 6 elseif qlv <= 22 then add = 7 elseif qlv <= 31 then add = 8
  elseif qlv <= 40 then add = 9 elseif qlv <= 49 then add = 10 elseif qlv <= 58 then add = 11 else add = 12 end
  return qlv + add
end

-- 퀘스트 레벨(qlv)과 내 레벨(plv) -> 난이도 키(Theme.SEMANTIC.questDiff). 0 이하·숫자 아님(가변·특수 레벨)이면 nil. 순수 함수.
-- 레벨 차 d = qlv - plv: d >= 5 impossible(빨강), d >= 3 verydifficult(주황), d >= -2 difficult(노랑),
-- 그 밖은 녹색 범위(green, C_QuestLog.GetTrivialRange)가 있으면 -d <= green 이 standard(초록), 없으면 내 레벨이 A.QuestGrayLevel 미만이면 초록,
-- 나머지는 trivial(회색).
function A.QuestDiffKey(qlv, plv, green)
  if type(qlv) ~= "number" or qlv ~= qlv or qlv <= 0 or type(plv) ~= "number" or plv <= 0 then return nil end
  local d = qlv - plv
  if d >= 5 then return "impossible" end
  if d >= 3 then return "verydifficult" end
  if d >= -2 then return "difficult" end
  if type(green) == "number" and green >= 0 then return (-d <= green) and "standard" or "trivial" end
  return (plv < A.QuestGrayLevel(qlv)) and "standard" or "trivial"
end

local ENUM_DIFF = { Trivial = "trivial", Easy = "standard", Fair = "difficult", Difficult = "verydifficult", Impossible = "impossible" }

-- 클라이언트가 퀘스트 ID 로 주는 난이도(Forever: C_PlayerInfo.GetContentDifficultyQuestForPlayer, 퀘스트 자료가 캐시에 있을 때만) -> 키 또는 nil
local function diffById(id)
  if type(id) ~= "number" or id <= 0 then return nil end
  if type(A.Lookup("C_PlayerInfo.GetContentDifficultyQuestForPlayer")) ~= "function" then return nil end
  local okH, have = A.CallG("HaveQuestData", id)
  if not (okH and have) then return nil end                    -- 캐시에 없으면 Fair 로 나올 수 있다(Questie 주석)
  local ok, v = A.CallP("C_PlayerInfo.GetContentDifficultyQuestForPlayer", id)
  local enum = A.Lookup("Enum.RelativeContentDifficulty")
  if not ok or type(v) ~= "number" or type(enum) ~= "table" then return nil end
  for name, key in pairs(ENUM_DIFF) do
    if A.Field(enum, name) == v then return key end
  end
  return nil
end

-- 퀘스트 한 줄의 난이도 색 { r, g, b } 와 "ffrrggbb"(|c 용). 레벨이 0 이하(가변·특수)면 nil.
-- 순서: (1) 퀘스트 ID 난이도 API, (2) C_QuestLog.GetTrivialRange 가 있으면 그 녹색 범위로 A.QuestDiffKey,
-- (3) GetQuestDifficultyColor(레벨)(게임 FrameXML, 표 { r, g, b }), (4) A.QuestDiffKey(Era 회색 표).
-- Questie 주석이 Forever 의 GetQuestDifficultyColor 는 퀘스트 ID API 와 구간이 다르다고 적어 (3)을 뒤로 둔다. (1)(2)(4)는 Theme.SEMANTIC.questDiff 색.
function A.QuestDiffColor(lv, id)
  if type(lv) ~= "number" or lv <= 0 then return nil end
  local T = A.Theme
  local function fromKey(key)
    local hex = key and T and T.SEMANTIC.questDiff[key]
    local c = hex and T.Parse(hex)
    if not c then return nil end
    return { c[1], c[2], c[3] }, T.Esc(hex)
  end
  local c, esc = fromKey(diffById(id))
  if c then return c, esc end
  local okL, plv = A.CallG("UnitLevel", "player")
  plv = okL and plv or nil
  local okG, green = A.CallP("C_QuestLog.GetTrivialRange")
  if okG and type(green) == "number" then
    c, esc = fromKey(A.QuestDiffKey(lv, plv, green))
    if c then return c, esc end                            -- 내 레벨을 못 읽으면 다음 단계로
  end
  local okC, t = A.CallG("GetQuestDifficultyColor", lv)
  local r, g, b = A.Field(t, "r"), A.Field(t, "g"), A.Field(t, "b")
  if okC and type(r) == "number" and type(g) == "number" and type(b) == "number" then
    local function h(x) return string.format("%02x", math.floor(math.max(0, math.min(1, x)) * 255 + 0.5)) end
    return { r, g, b }, "ff" .. h(r) .. h(g) .. h(b)
  end
  return fromKey(A.QuestDiffKey(lv, plv))
end

-- 입력줄에 넣을 퀘스트 링크: |c<색>|Hquest:<id>:<레벨>|h[<이름>]|h|r (게임 표준 퀘스트 링크 형식). ID 가 없으면 nil(이름 평문으로 넣는다).
-- 색이 없으면(레벨 0 이하) 답의 퀘스트 참조 색(Theme.SEMANTIC.ref.q). 순수 함수.
function A.QuestLinkMake(id, lv, name, esc)
  if type(id) ~= "number" or id <= 0 or id ~= math.floor(id) or type(name) ~= "string" or name == "" then return nil end
  if string.find(name, "|", 1, true) then return nil end
  lv = (type(lv) == "number" and lv == lv) and math.floor(lv) or 0
  if type(esc) ~= "string" or not string.find(esc, "^%x%x%x%x%x%x%x%x$") then
    esc = (A.Theme and A.Theme.Esc(A.Theme.SEMANTIC.ref.q)) or "ffffd100"
  end
  return "|c" .. esc .. "|Hquest:" .. id .. ":" .. lv .. "|h[" .. name .. "]|h|r"
end

-- 팝업 줄 글자: 레벨이 있으면 `[28] 이름`(일지·Questie 와 같은 앞 표기, 긴 이름이 잘려도 레벨은 보인다), 완료면 끝에 `  (완료)`
function A.QuestPickerLabel(item)
  local s = item.name
  if type(item.lv) == "number" and item.lv > 0 then s = "[" .. math.floor(item.lv) .. "] " .. s end
  if item.done then s = L("%s  (완료)", s) end
  return s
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

-- 선택(블록) 풀기: InputBoxTemplate 은 포커스를 얻을 때 글 전체를 선택한다(OnEditFocusGained). 그대로 두면 다음 글자가 글 전체를 덮어쓴다.
local function clearHighlight(input)
  call(input, "HighlightText", 0, 0)
end

-- 퀘스트(팝업 줄 항목 { name, id, lv, esc } 또는 이름 문자열)를 입력줄 커서 위치에 넣고 입력줄에 포커스를 돌려준다(전송은 하지 않는다). 반환: 넣었는지
-- ID 가 있으면 퀘스트 링크(색 있는 한 덩어리), 없으면 이름 평문. 선택 영역이 있어도 대체하지 않는다: 글을 통째로 다시 써서(SetText) 선택이 풀리고,
-- 읽은 커서 위치에 끼운다. 삽입 뒤 선택을 풀고 커서는 넣은 글(링크 + 뒤 공백) 바로 뒤.
function A.QuestPickerInsert(q)
  local input = U.input
  local name = type(q) == "table" and q.name or q
  if not input or type(name) ~= "string" then return false end
  local ins = type(q) == "table" and A.QuestLinkMake(q.id, q.lv, name, q.esc) or name
  local text = A.InputText()
  -- 팝업을 열 때 읽어 둔 커서 위치: 열린 동안 글이 안 바뀌었으면 그 값(버튼을 눌러 포커스가 풀린 클라이언트에서 위치가 바뀌었을 수 있다 [미검증])
  local pos = (U.qpText == text and U.qpPos ~= nil) and U.qpPos or cursorPos()
  local new, newPos = A.QuestPickerCompose(text, pos, ins, A.TEXT_MAX_CHARS)
  local why = new == nil and newPos or nil
  A.CloseQuestPicker()
  if not new then
    if not U.ghost then call(input, "SetFocus"); clearHighlight(input) end
    if why == "raw" then A.Notice(L("입력줄에 퀘스트 링크가 많아 더 넣지 못했습니다 (링크를 지우고 다시 넣으세요)"))
    else A.Notice(L("입력줄이 가득 차서 퀘스트 이름을 넣지 못했습니다 (최대 %d자)", A.TEXT_MAX_CHARS)) end
    return false
  end
  U.inputPrev = new   -- 이 SetText 는 정리(A.InputRepair) 대상이 아니다: 새 링크가 기존 링크와 같은 `|c` 로 시작해 비교가 링크 안에서 갈린다
  call(input, "SetText", new)
  if not U.ghost then
    call(input, "SetFocus")   -- 포커스가 없으면 다음 글자가 게임 키 입력으로 간다
    clearHighlight(input)
    -- 포커스 처리기가 한 프레임 늦게 선택하는 클라이언트 대비: 글이 그대로면 다음 프레임에 한 번 더 푼다 [미검증]
    A.After(0, function() if A.InputText() == new then clearHighlight(input) end end)
  end
  -- 맨 끝에 넣었으면 SetText 가 커서를 끝에 두므로 위치를 따로 정하지 않는다(커서 단위를 몰라도 이어서 쓰는 글이 넣은 글 뒤에 붙는다)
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
    call(r.text, "SetText", A.QuestPickerLabel(item))
    local c = item.color or C.text   -- 난이도 색(레벨 0 이하면 기본 글자색). 완료 줄도 난이도 색, `(완료)` 로 구분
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
    if r.item and r.item.kind == "quest" then A.QuestPickerInsert(r.item) end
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
  call(U.qpHint, "SetText", over and L("휠로 넘기기") or "")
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
  local catch = makeFrame("Button", A.GName("QuestPickerCatcher"), f, {}, "picker", 0)
  if not catch then return nil end
  U.qpCatch = catch
  call(catch, "EnableMouse", true)
  call(catch, "EnableMouseWheel", true)
  call(catch, "SetScript", "OnMouseWheel", function() end)
  call(catch, "SetScript", "OnClick", function() A.CloseQuestPicker() end)
  call(catch, "Hide")
  local p = makeFrame("Frame", A.GName("QuestPicker"), f, { "BackdropTemplate" }, "picker", 1)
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
  call(U.qpNote, "SetText", L(NOTE_TEXT))
  call(U.qpNote, "Hide")
  call(p, "SetScript", "OnShow", function()
    specialRemove(SPECIAL_MAIN)
    specialAdd(A.GName("QuestPicker"))
  end)
  call(p, "SetScript", "OnHide", function()
    call(U.qpCatch, "Hide")
    -- 열고 닫기를 타이머 전에 되풀이해도 마지막 닫힘이 복구를 예약하도록 항상 예약한다(specialAdd 는 중복을 막는다)
    A.After(0, function() if not A.QuestPickerOpen() and not (type(A.SelectMenuOpen) == "function" and A.SelectMenuOpen()) then specialAdd(SPECIAL_MAIN) end end)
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
  if type(A.CloseSelectMenu) == "function" then A.CloseSelectMenu() end   -- 다른 팝업(구독·모델 선택)과 동시에 열리지 않는다
  local recs, collapsed = A.QuestLogRecords()
  U.qpCollapsed = collapsed == true
  local zok, cur = A.CallG("GetRealZoneText")
  local groups = A.QuestPickerGroups(recs, (zok and type(cur) == "string" and cur ~= "") and cur or nil)
  local items, count = {}, 0
  for _, g in ipairs(groups) do
    local z = (g.zone ~= "" and g.zone or L("기타"))
    items[#items + 1] = { kind = "head", zone = g.current and L("%s  · 현재 지역", z) or z, current = g.current }
    for _, q in ipairs(g.items) do
      local color, esc = A.QuestDiffColor(q.lv, q.id)   -- 열 때 한 번 정한다(팝업이 열린 동안 레벨이 올라도 다음에 열 때 반영)
      items[#items + 1] = { kind = "quest", name = q.name, done = q.done, id = q.id, lv = q.lv, color = color, esc = esc }
      count = count + 1
    end
  end
  if recs == nil then
    items = { { kind = "head", zone = L("퀘스트 일지를 읽을 수 없습니다") } }
    U.qpTitleText = L("진행 중 퀘스트")
  elseif count == 0 then
    items = { { kind = "head", zone = L("진행 중인 퀘스트가 없습니다") } }
    U.qpTitleText = L("진행 중 퀘스트")
  else
    U.qpTitleText = L("진행 중 퀘스트 %d개", count)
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
  U.questBtn = K.makeButton(f, A.GName("QuestButton"), L("퀘스트"), A.QBTN_W, ROW_INPUT, "controls")
  call(U.questBtn, "SetScript", "OnClick", function() A.ToggleQuestPicker() end)
  call(U.questBtn, "SetScript", "OnEnter", function(self)
    local tt = A.G("GameTooltip")
    if tt then
      call(tt, "SetOwner", self, "ANCHOR_TOP")
      call(tt, "SetText", L("진행 중인 퀘스트 고르기"))
      call(tt, "AddLine", L("지역별로 묶인 퀘스트 중 하나를 고르면 입력줄 커서 위치에 퀘스트 링크가 들어갑니다. 백스페이스 한 번에 링크 전체가 지워집니다. 전송은 하지 않습니다."), 1, 1, 1, true)
      call(tt, "Show")
    end
  end)
  call(U.questBtn, "SetScript", "OnLeave", function() call(A.G("GameTooltip"), "Hide") end)
end
