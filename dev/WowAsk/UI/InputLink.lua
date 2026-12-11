-- WowAsk UI/InputLink: 입력줄에 링크 넣기. 답변의 칩·본문 링크를 Alt+클릭(맥은 Option+클릭)하면 입력줄 커서 위치에 링크(색 있는 한 덩어리)로 들어간다.
-- 퀘스트 고르기 팝업의 퀘스트 넣기(UI/QuestPicker.lua)도 같은 삽입(A.InputInsert)을 쓴다. 링크는 입력줄 정리(A.InputRepair)가 한 덩어리로 다룬다:
-- 지울 때 통째로 사라지고, 글자 수는 이름 평문으로 센다(계약 40.5). 채팅 입력줄 링크 형식을 종류별로 맞춘다:
--   퀘스트 |Hquest:id:lv|h, 아이템 |Hitem:id|h, 기술 |Hspell:id|h, NPC·지도 |Hwfa:g|m:id|h. 게임이 링크를 주면(아이템 품질색, 기술) 그 링크를 쓴다.
local _, A = ...
local U = A.ui
local K = U.kit
local L = A.L
local call, num = K.call, K.num

-- 넣기 키: Alt(맥은 Option). Shift 는 퀘스트 지도 바로가기, 맥의 Ctrl+클릭은 오른쪽 클릭으로 바뀌므로 쓰지 않는다 [미검증: 맥]
function A.AltDown()
  local ok, v = A.CallG("IsAltKeyDown")
  return ok and v == true
end

-- 입력줄 커서 위치(문자 수). 문자 단위인 GetUTF8CursorPosition 이 있으면 그것을 먼저 쓴다(바이트 단위일 수 있는 GetCursorPosition 은 폴백) [미검증]
function A.InputCursorPos()
  local getter = K.has(U.input, "GetUTF8CursorPosition") and "GetUTF8CursorPosition" or "GetCursorPosition"
  local ok, p = call(U.input, getter)
  if ok then return num(true, p) end
  return nil
end

-- 한글 등 IME 조합 중인가. 조합 중인 글자는 글(GetText)에 들어 있지만 커서는 그 글자 앞에 머문다(조합이 끝나야 뒤로 간다).
function A.InputComposing()
  if not K.has(U.input, "IsInIMECompositionMode") then return false end
  local ok, v = call(U.input, "IsInIMECompositionMode")
  return ok and v == true
end

-- 글의 마지막 글자가 한글(음절 또는 자모)인가
local function endsWithHangul(text)
  local ch = string.match(text or "", "[\192-\255][\128-\191]*$")
  if not ch or #ch ~= 3 then return false end
  local b1, b2, b3 = string.byte(ch, 1, 3)
  local cp = (b1 - 224) * 4096 + (b2 - 128) * 64 + (b3 - 128)
  return (cp >= 0xAC00 and cp <= 0xD7A3) or (cp >= 0x3130 and cp <= 0x318F) or (cp >= 0x1100 and cp <= 0x11FF)
end

-- 이름 추천이 보는 커서: 조합 중이면 조합 중인 글자까지 친 것으로 본다(커서 + 1). 그래야 `쿠르` 의 `르` 를 짓는 중에도 `쿠르` 로 찾는다.
-- 조합 중 판정은 IME 표시(IsInIMECompositionMode)이고, 그 표시를 믿지 못하는 클라이언트를 위해 보조 판정을 둔다:
-- 방금(1초 안) 글이 바뀌었는데 커서가 글 끝에서 정확히 한 글자 모자라고 마지막 글자가 한글이면 조합 중으로 본다.
function A.InputEffectivePos(text)
  text = text or A.InputText()
  local pos = A.InputCursorPos()
  local len = A.Utf8Len(text)
  if not pos or pos >= len then return pos end
  if A.InputComposing() then return pos + 1 end
  if pos == len - 1 and U.inputChangedAt and A.Now() - U.inputChangedAt < 1.0 and endsWithHangul(text) then return pos + 1 end
  return pos
end

-- 선택(블록) 풀기: 포커스를 얻을 때 글 전체를 선택하는 클라이언트가 있다. 그대로 두면 다음 글자가 글 전체를 덮어쓴다.
local function clearHighlight(input)
  call(input, "HighlightText", 0, 0)
end

-- 마지막 커서 위치를 적어 둔다(입력줄 OnCursorChanged, OnEditFocusLost, OnTextChanged). 칩을 눌러 포커스가 풀려도 마지막 위치에 넣기 위해서다.
function A.InputNoteCursor()
  local p = A.InputCursorPos()
  if p then U.inputPos, U.inputPosText = p, A.InputText() end
end

-- 넣을 위치: 퀘스트 팝업이 열릴 때 읽어 둔 위치(글이 그대로일 때) > 포커스가 있으면 지금 커서 > 마지막으로 적어 둔 위치(글이 그대로일 때) > 맨 끝(nil)
local function insertPos(text)
  if U.qpText == text and U.qpPos ~= nil and type(A.QuestPickerOpen) == "function" and A.QuestPickerOpen() then return U.qpPos end
  local okF, focused = call(U.input, "HasFocus")
  if okF and focused == true then return A.InputCursorPos() end
  if U.inputPosText == text and U.inputPos ~= nil then return U.inputPos end
  return A.InputCursorPos()
end

-- 입력줄 커서 위치에 ins(링크 또는 이름 평문)를 넣고 입력줄에 포커스를 돌려준다(전송은 하지 않는다). 반환: 넣었는지
-- 선택 영역이 있어도 대체하지 않는다(글을 통째로 다시 써서 선택이 풀리고, 읽은 커서 위치에 끼운다). 삽입 뒤 커서는 넣은 글(링크 + 뒤 공백) 바로 뒤.
-- opts.quest: 실패 안내를 퀘스트 문구로(퀘스트 고르기 팝업)
function A.InputInsert(ins, opts)
  local input = U.input
  if not input or type(ins) ~= "string" or ins == "" then return false end
  local text = A.InputText()
  local pos = insertPos(text)
  local new, newPos = A.QuestPickerCompose(text, pos, ins, A.TEXT_MAX_CHARS)
  local why = new == nil and newPos or nil
  if type(A.CloseQuestPicker) == "function" then A.CloseQuestPicker() end
  if not new then
    if not U.ghost then call(input, "SetFocus"); clearHighlight(input) end
    local quest = type(opts) == "table" and opts.quest
    if why == "raw" then
      A.Notice(quest and L("입력줄에 퀘스트 링크가 많아 더 넣지 못했습니다 (링크를 지우고 다시 넣으세요)") or L("입력줄에 링크가 많아 더 넣지 못했습니다 (링크를 지우고 다시 넣으세요)"))
    else
      A.Notice(quest and L("입력줄이 가득 차서 퀘스트 이름을 넣지 못했습니다 (최대 %d자)", A.TEXT_MAX_CHARS) or L("입력줄이 가득 차서 넣지 못했습니다 (최대 %d자)", A.TEXT_MAX_CHARS))
    end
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
  A.InputNoteCursor()
  return true
end

-- 게임이 주는 링크(아이템 품질색 링크, 기술 링크)를 쓴다: 이름은 클라이언트 언어, 색은 품질. 못 얻으면 nil
local function gameLink(r)
  local link
  if r.k == "i" then
    local ok, _, l = A.CallG("GetItemInfo", r.id)
    link = ok and l or nil
  elseif r.k == "s" then
    local ok, l = A.CallP("C_Spell.GetSpellLink", r.id)
    if not (ok and type(l) == "string") then ok, l = A.CallG("GetSpellLink", r.id) end
    link = ok and l or nil
  end
  if type(link) ~= "string" or not string.find(link, "^|c%x%x%x%x%x%x%x%x|H[^|]*|h%[[^|]+%]|h|r$") then return nil end
  return link
end

local DATA = { i = "item:%d", s = "spell:%d", g = "wfa:g:%d", m = "wfa:m:%d", a = "wfa:a:%d" }
local COLOR = { a = "m" }   -- 색 키가 종류 글자와 다른 것(지역은 지도 색)

-- 종류(k)·id·이름으로 링크 글을 만든다(참조 칩과 이름 추천이 함께 쓴다). 퀘스트는 난이도를 모르면 참조색. 만들 수 없으면(이름에 `|`, 모르는 종류) 이름 평문.
function A.InputLinkText(k, id, name)
  if type(name) ~= "string" or name == "" then return nil end
  if string.find(name, "|", 1, true) then return nil end
  id = tonumber(id)
  if not id or id <= 0 or id ~= math.floor(id) then return name end
  if k == "q" then return A.QuestLinkMake(id, 0, name, nil) or name end
  if not DATA[k] then return name end
  local T = A.Theme
  local esc = T and T.Esc(T.SEMANTIC.ref[COLOR[k] or k] or "#ffffff") or "ffffffff"
  return "|c" .. esc .. "|H" .. string.format(DATA[k], id) .. "|h[" .. name .. "]|h|r"
end

-- 입력줄 원문의 바이트 구간 [s, e] 를 ins(링크 또는 이름)로 바꾸고(이름 추천이 친 단어를 바꿀 때) 뒤에 공백을 붙인다. 커서는 넣은 글 뒤, 포커스를 돌려준다.
-- 평문 200자와 원문 상한을 넘으면 바꾸지 않고 알린다. 반환: 바꿨는지
function A.InputReplace(s, e, ins)
  local input = U.input
  if not input or type(ins) ~= "string" or ins == "" then return false end
  local text = A.InputText()
  local before, after = string.sub(text, 1, s - 1), string.sub(text, e + 1)
  local post = string.find(after, "^%s") and "" or " "
  local new = before .. ins .. post .. after
  if A.InputPlainLen(new) > A.TEXT_MAX_CHARS then
    A.Notice(L("입력줄이 가득 차서 넣지 못했습니다 (최대 %d자)", A.TEXT_MAX_CHARS)); return false
  end
  if A.Utf8Len(new) > A.INPUT_RAW_MAX then
    A.Notice(L("입력줄에 링크가 많아 더 넣지 못했습니다 (링크를 지우고 다시 넣으세요)")); return false
  end
  U.inputPrev = new
  call(input, "SetText", new)
  if not U.ghost then
    call(input, "SetFocus")
    clearHighlight(input)
    A.After(0, function() if A.InputText() == new then clearHighlight(input) end end)
  end
  local pos = A.Utf8Len(before .. ins .. post)
  if pos < A.Utf8Len(new) then call(input, "SetCursorPosition", pos) end
  A.InputNoteCursor()
  return true
end

-- 참조(r = { k, id, ... })를 입력줄에 넣을 글로 만든다: 링크, 못 만들면 이름 평문. 이름이 없으면 nil. 종류가 같은 이름이 여럿이어도 ID 가 링크에 있다.
function A.RefLinkMake(r)
  if type(r) ~= "table" then return nil end
  local name = A.RefName(r)
  if type(name) ~= "string" or name == "" then return nil end
  if string.find(name, "|", 1, true) then return nil end
  local id = tonumber(r.id)
  if not id or id <= 0 or id ~= math.floor(id) then return name end
  if r.k == "q" then
    local _, esc = A.QuestDiffColor(r.lv, id)
    return A.QuestLinkMake(id, r.lv, name, esc) or name
  end
  local g = gameLink(r)
  if g then return g end
  if not DATA[r.k] then return name end
  return A.InputLinkText(r.k, id, name)
end

-- Alt+클릭: 참조를 입력줄 커서 위치에 넣는다. 반환: 넣었는지
function A.InsertRef(r)
  if U.ghost then return false end   -- 투명 모드는 입력줄을 숨긴다
  local ins = A.RefLinkMake(r)
  if not ins then A.Notice(L("넣을 이름이 없습니다")); return false end
  local f = U.frame
  local okS, shown = call(f, "IsShown")
  if f and okS and not shown then A.Toggle() end   -- 답변 팝업에서 눌렀는데 메인 창이 닫혀 있으면 연다
  return A.InputInsert(ins, nil)
end
