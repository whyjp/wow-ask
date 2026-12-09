-- WowAsk UI/Threads: 대화 스레드 패널, 접기 탭, 확인 팝업(대화 삭제, 게임 리로드). 공용 도구(call, makeFrame, 색 표 등)는 UI/Kit.lua 가 A.ui.kit 으로 내놓는다.
local _, A = ...
local L = A.L
local S = A.state
local U = A.ui
local K = U.kit
local call, makeText, makeFrame, backdrop, makeButton, show, ago, dot, setBtnText, FONT, FONT_SMALL = K.call, K.makeText, K.makeFrame, K.backdrop, K.makeButton, K.show, K.ago, K.dot, K.setBtnText, K.FONT, K.FONT_SMALL
local WHITE, HEADER_H, PAD, C = K.WHITE, K.HEADER_H, K.PAD, K.C
local setEnabled = K.setEnabled

---------------------------------------------------------------------------
-- 대화 스레드 UI (24.4): 창 좌측 세로 패널(항상 표시, 접기 가능, controls 층). 최근 사용 순 최대 A.THREAD_MAX 개.
-- 항목: 읽지 않음 점, 제목, 마지막 시각, 삭제(확인 팝업). 클릭 = 전환, 오른쪽 클릭/더블클릭 = 이름 바꾸기(항목 위 입력).
-- 접기 탭(◀/▶)은 패널 바로 옆에 있고 접힘 상태는 WowAskDB.thrCollapsed 에 저장한다.
-- 패널 맨 아래 고정 `모든 대화 삭제` 버튼(24.6): 같은 확인 팝업을 거쳐 A.ClearAllThreads. /wfa clearall 은 확인 없이 같은 동작.
---------------------------------------------------------------------------
A.THR_ROW = 36                             -- 항목 높이: 제목 줄 + (시각, 삭제) 줄
A.THR_TOP = 32                             -- 패널 위 예약 높이(새 채팅 버튼)
A.THR_CLEAR_H = 22                         -- 맨 아래 `모든 대화 삭제` 버튼 높이
A.THR_BOTTOM = 4 + A.THR_CLEAR_H + 26      -- 패널 아래 예약 높이: 버튼(아래 여백 4) + 안내 줄
local THR_ROW, THR_TOP, THR_BOTTOM = A.THR_ROW, A.THR_TOP, A.THR_BOTTOM

-- 설정 창(기억 탭 포함)이 쓰는 가림막 (헤더 아래 창 전체, 마우스·휠 흡수)
function A.EnsureShield()
  if U.memShield or not U.frame then return U.memShield end
  local sh = makeFrame("Frame", A.GName("MemoryShield"), U.frame, { "BackdropTemplate" }, "modal")
  if sh then
    call(sh, "SetBackdrop", { bgFile = WHITE })
    call(sh, "SetBackdropColor", C.shade[1], C.shade[2], C.shade[3], C.shade[4])
    call(sh, "EnableMouse", true)
    call(sh, "EnableMouseWheel", true)
    call(sh, "SetScript", "OnMouseWheel", function() end)
    call(sh, "SetScript", "OnShow", function()   -- 설정 창·확인 팝업이 열리면 퀘스트·구독 선택 팝업을 닫는다
      if type(A.CloseQuestPicker) == "function" then A.CloseQuestPicker() end
      if type(A.CloseSelectMenu) == "function" then A.CloseSelectMenu() end
    end)
    call(sh, "Hide")
    U.memShield = sh
  end
  return sh
end

function A.ThreadsCollapsed() return A.DB().thrCollapsed == true end

-- 패널 옆 접기 탭(세로 버튼 ◀/▶). 읽지 않은 다른 대화가 있고 패널이 접혀 있으면 주황 점
function A.BuildThreadBar(parent)
  U.thrToggle = makeFrame("Button", A.GName("ThreadToggle"), parent, { "BackdropTemplate" }, "controls", 1)
  if not U.thrToggle then return end
  call(U.thrToggle, "SetSize", A.THR_TAB_W, 48)
  backdrop(U.thrToggle, "bar", "border")
  call(U.thrToggle, "EnableMouse", true)
  U.thrToggle.waLabel = makeText(U.thrToggle, 11, "text", true)   -- ◀ ▶ 는 Wanted Sans 에 없어 게임 글꼴로 둔다
  call(U.thrToggle.waLabel, "SetPoint", "CENTER", U.thrToggle, "CENTER", 0, 0)
  call(U.thrToggle.waLabel, "SetText", "◀")
  call(U.thrToggle, "SetScript", "OnClick", function() A.ToggleThreadPanel() end)
  call(U.thrToggle, "SetScript", "OnEnter", function(self)
    local tt = A.G("GameTooltip")
    if tt then
      call(tt, "SetOwner", self, "ANCHOR_RIGHT")
      call(tt, "SetText", L(A.ThreadsCollapsed() and "대화 목록 펼치기" or "대화 목록 접기"))
      call(tt, "Show")
    end
  end)
  call(U.thrToggle, "SetScript", "OnLeave", function() call(A.G("GameTooltip"), "Hide") end)
  U.thrDot = dot(U.thrToggle)
  call(U.thrDot, "SetPoint", "TOP", U.thrToggle, "TOP", 0, -3)
end

local CLEAR_TIP_ON = A.N("대화 목록의 모든 대화만 삭제합니다.\n설정, 페르소나, 기억 탭의 정보는 그대로 둡니다.")
local CLEAR_TIP_OFF = A.N("삭제할 대화가 없습니다")

-- 좌측 패널: 새 채팅 버튼(위), 항목 최대 THREAD_MAX 개, 안내와 `모든 대화 삭제` 버튼(아래 고정)
function A.BuildThreadPanel(f)
  if U.thr then return U.thr end
  local p = makeFrame("Frame", A.GName("ThreadPanel"), f, { "BackdropTemplate" }, "controls")
  if not p then return nil end
  U.thr = p
  backdrop(p, "chatBg", "chatBorder")
  call(p, "EnableMouse", true)
  call(p, "EnableMouseWheel", true)
  call(p, "SetScript", "OnMouseWheel", function(_, delta)
    U.thrOffset = (U.thrOffset or 0) - (delta or 0)
    A.RefreshThreads()
  end)
  local pw = A.THR_PW
  U.thrNew = makeButton(p, A.GName("ThreadNew"), L("새 채팅"), pw - 8, 24)
  call(U.thrNew, "SetPoint", "TOPLEFT", p, "TOPLEFT", 4, -4)
  call(U.thrNew, "SetScript", "OnClick", function() A.NewChat() end)
  -- 맨 아래 고정: 목록을 휠로 넘겨도 항목 영역 밖이라 늘 보인다
  U.thrClearAll = makeButton(p, A.GName("ThreadClearAll"), L("모든 대화 삭제"), pw - 8, A.THR_CLEAR_H)
  call(U.thrClearAll, "SetPoint", "BOTTOMLEFT", p, "BOTTOMLEFT", 4, 4)
  call(U.thrClearAll, "SetScript", "OnClick", function() A.OnClearAllClick() end)
  call(U.thrClearAll, "SetMotionScriptsWhileDisabled", true)   -- 꺼진(회색) 상태에서도 툴팁 `삭제할 대화가 없습니다` 를 띄운다
  call(U.thrClearAll, "SetScript", "OnEnter", function(self)
    local tt = A.G("GameTooltip")
    if tt then
      call(tt, "SetOwner", self, "ANCHOR_RIGHT")
      call(tt, "SetText", L(A.ThreadsHaveContent() and CLEAR_TIP_ON or CLEAR_TIP_OFF))
      call(tt, "Show")
    end
  end)
  call(U.thrClearAll, "SetScript", "OnLeave", function() call(A.G("GameTooltip"), "Hide") end)
  U.thrHint = makeText(p, 11, "dim")
  call(U.thrHint, "SetPoint", "BOTTOMLEFT", p, "BOTTOMLEFT", 8, 4 + A.THR_CLEAR_H + 8)
  call(U.thrHint, "SetWidth", pw - 16)
  -- 이름 바꾸기 입력: 바꿀 항목 제목 자리에 겹쳐 놓는다 (Enter 저장, Esc 취소)
  U.thrEdit = makeFrame("EditBox", A.GName("ThreadRename"), p, { "InputBoxTemplate", "BackdropTemplate" })
  if U.thrEdit then
    call(U.thrEdit, "SetAutoFocus", false)
    call(U.thrEdit, "SetMaxLetters", A.TITLE_MAX)
    K.setFont(U.thrEdit, FONT_SMALL, "ChatFontNormal")   -- 입력창과 같은 경로(와스크 글꼴 -> 게임 글꼴 -> 글꼴 객체), 글꼴 선택과 함께 바뀐다
    call(U.thrEdit, "SetSize", pw - 8 - 22, 20)
    call(U.thrEdit, "SetScript", "OnEnterPressed", function() A.CommitRename() end)
    call(U.thrEdit, "SetScript", "OnEscapePressed", function() A.EndRename() end)
    call(U.thrEdit, "SetScript", "OnEditFocusLost", function() A.EndRename() end)
    call(U.thrEdit, "Hide")
  end
  U.thrRows = {}
  for i = 1, A.THREAD_MAX do
    local row = makeFrame("Button", nil, p, { "BackdropTemplate" })
    if row then
      call(row, "SetSize", pw - 8, THR_ROW - 2)
      call(row, "SetBackdrop", { bgFile = WHITE })
      call(row, "SetBackdropColor", 0, 0, 0, 0)
      call(row, "EnableMouse", true)
      call(row, "RegisterForClicks", "LeftButtonUp", "RightButtonUp")
      local r = { frame = row }
      r.dot = dot(row)
      call(r.dot, "SetPoint", "TOPLEFT", row, "TOPLEFT", 3, -7)
      r.title = makeText(row, FONT_SMALL, "text")
      call(r.title, "SetPoint", "TOPLEFT", row, "TOPLEFT", 14, -3)
      call(r.title, "SetWidth", pw - 8 - 14 - 4)
      call(r.title, "SetWordWrap", false)
      r.when = makeText(row, 11, "dim")
      call(r.when, "SetPoint", "BOTTOMLEFT", row, "BOTTOMLEFT", 14, 5)
      call(r.when, "SetWidth", 60)
      r.del = makeButton(row, nil, L("삭제"), 40, 18)
      call(r.del, "SetPoint", "BOTTOMRIGHT", row, "BOTTOMRIGHT", -2, 2)
      call(row, "SetScript", "OnClick", function(_, button)
        if not r.tid then return end
        if button == "RightButton" then A.BeginRename(r.tid) else A.SelectThread(r.tid) end
      end)
      call(row, "SetScript", "OnDoubleClick", function() if r.tid then A.BeginRename(r.tid) end end)
      call(row, "SetScript", "OnEnter", function(self)
        local tt = A.G("GameTooltip")
        if tt then
          call(tt, "SetOwner", self, "ANCHOR_RIGHT")
          call(tt, "SetText", L("클릭: 열기 · 오른쪽 클릭 또는 더블클릭: 이름 바꾸기"))
          call(tt, "Show")
        end
      end)
      call(row, "SetScript", "OnLeave", function() call(A.G("GameTooltip"), "Hide") end)
      call(r.del, "SetScript", "OnClick", function() if r.tid then A.OnThreadDeleteClick(r.tid) end end)
      call(row, "Hide")
      U.thrRows[i] = r
    end
  end
  return p
end

-- 패널 위치/표시 (A.Layout 에서 호출). 접히면 패널을 숨기고 대화 영역이 전체 폭을 쓴다(A.ChatRect).
function A.LayoutThreadPanel()
  if not U.thrToggle then return end
  local collapsed = A.ThreadsCollapsed()
  if U.ghost then   -- 투명 모드: 목록과 접기 탭을 숨긴다 (thrCollapsed 는 그대로)
    A.EndRename()
    show(U.thr, false)
    show(U.thrToggle, false)
    return
  end
  show(U.thrToggle, true)
  call(U.thrToggle, "ClearAllPoints")
  local tx = collapsed and 0 or (PAD + A.THR_PW + 1)   -- 접힘: 창 좌측 가장자리(PAD 안), 펼침: 패널과 대화 영역 사이
  call(U.thrToggle, "SetPoint", "TOPLEFT", U.frame, "TOPLEFT", tx, -(HEADER_H + 6))
  setBtnText(U.thrToggle, collapsed and "▶" or "◀")
  if U.thr then
    if collapsed then
      A.EndRename()
      show(U.thr, false)
    else
      call(U.thr, "ClearAllPoints")
      call(U.thr, "SetPoint", "TOPLEFT", U.frame, "TOPLEFT", PAD, -HEADER_H)
      call(U.thr, "SetSize", A.THR_PW, math.max(THR_TOP + THR_BOTTOM + THR_ROW, U.chatH or 0))
      show(U.thr, true)
    end
  end
  A.RefreshThreads()
end

function A.ToggleThreadPanel(collapse)
  local db = A.DB()
  if collapse == nil then collapse = not (db.thrCollapsed == true) end
  db.thrCollapsed = collapse and true or false
  local wasBottom = A.AtBottom()
  A.Layout()
  if wasBottom then A.ScrollToBottom() end
end

-- 패널에 한 번에 보이는 항목 수 (창이 낮으면 휠로 넘긴다)
local function rowCap()
  local ph = math.max(THR_TOP + THR_BOTTOM + THR_ROW, U.chatH or 0)
  return math.max(1, math.min(A.THREAD_MAX, math.floor((ph - THR_TOP - THR_BOTTOM) / THR_ROW)))
end

-- 비어 있는 대화(저장 턴도 화면 말풍선도 없음)는 지울 내용이 없다
local function threadEmpty(tid)
  local t = A.Thread(tid)
  return t ~= nil and #(t.turns or {}) == 0 and #A.ThreadMsgs(tid) == 0
end

-- 지울 내용이 있는 대화가 하나라도 있는지 (`모든 대화 삭제` 버튼 켜짐 조건). 목록은 늘 빈 대화 하나 이상을 갖는다.
function A.ThreadsHaveContent()
  for _, tid in ipairs(A.ThreadStore().order) do
    if not threadEmpty(tid) then return true end
  end
  return false
end

-- 읽지 않은 다른 대화가 있는지
local function anyUnreadElsewhere()
  for _, tid in ipairs(A.ThreadStore().order) do
    local o = A.Thread(tid)
    if o and o.unread and tid ~= A.activeTid then return true end
  end
  return false
end

function A.RefreshThreads()
  local collapsed = A.ThreadsCollapsed()
  show(U.thrDot, collapsed and anyUnreadElsewhere())
  if not U.thr then return end
  local order = A.ThreadStore().order
  local cap = rowCap()
  local maxOff = math.max(0, #order - cap)
  U.thrOffset = math.max(0, math.min(U.thrOffset or 0, maxOff))
  if U.thrEditTid and not A.Thread(U.thrEditTid) then   -- 이름 바꾸던 대화가 사라짐
    U.thrEditTid = nil
    call(U.thrEdit, "ClearFocus")
    show(U.thrEdit, false)
  end
  local editRow
  for i, r in ipairs(U.thrRows or {}) do
    local tid = (i <= cap) and order[i + U.thrOffset] or nil
    local t = tid and A.Thread(tid)
    r.tid = t and tid or nil
    if t then
      call(r.frame, "ClearAllPoints")
      call(r.frame, "SetPoint", "TOPLEFT", U.thr, "TOPLEFT", 4, -(THR_TOP + (i - 1) * THR_ROW))
      call(r.title, "SetText", A.ThreadTitle(t))   -- 기본 제목만 화면 언어로 (사용자·자동 제목은 그대로)
      call(r.when, "SetText", ago(t.updated))
      show(r.dot, t.unread and tid ~= A.activeTid)
      local active = (tid == A.activeTid)
      if active then call(r.frame, "SetBackdropColor", C.sel[1], C.sel[2], C.sel[3], C.sel[4])
      else call(r.frame, "SetBackdropColor", 0, 0, 0, 0) end
      if active then call(r.title, "SetTextColor", C.selText[1], C.selText[2], C.selText[3])
      else call(r.title, "SetTextColor", C.text[1], C.text[2], C.text[3]) end
      show(r.del, not threadEmpty(tid))   -- 빈 대화(새 채팅)에는 삭제 버튼을 두지 않는다
      show(r.frame, true)
      if tid == U.thrEditTid then editRow = r end
    else
      show(r.frame, false)
    end
  end
  if U.thrEditTid and U.thrEdit then
    if editRow then
      call(U.thrEdit, "ClearAllPoints")
      call(U.thrEdit, "SetPoint", "TOPLEFT", editRow.frame, "TOPLEFT", 14, -2)
      show(U.thrEdit, true)
    else
      show(U.thrEdit, false)   -- 넘긴 항목이라 화면에 없음
    end
  end
  call(U.thrHint, "SetText", (maxOff > 0) and L("최근 사용 순 %d/%d · 휠", #order, A.THREAD_MAX) or L("최근 사용 순 %d/%d", #order, A.THREAD_MAX))
  setEnabled(U.thrClearAll, A.ThreadsHaveContent())
end

function A.SelectThread(tid)
  if tid ~= A.activeTid then A.SwitchThread(tid) end
end

-- 삭제 확인 팝업: 블리자드 StaticPopup 은 애드온이 항목을 넣으면 기본 UI 가 오염(taint)될 수 있어 같은 모양의 자체 프레임을 쓴다.
-- 문구에는 이름을 직접 바꾼 제목만 넣는다(자동 제목은 첫 질문에서 온 것이라 넣지 않는다).
-- 같은 팝업(U.confirm) 하나를 두 쓰임이 나눠 쓴다: 대화 삭제(U.confirmTid / U.confirmAll)와 게임 리로드(U.confirmReload). 한 번에 한 쓰임만 열려 중복 팝업이 없다.
local CONFIRM_W, CONFIRM_H = 360, 132

-- ESC(CloseSpecialWindows)는 UISpecialFrames 의 보이는 프레임을 전부 닫는다. 팝업이 열린 동안만 메인 창과 설정 창을 목록에서 빼서
-- ESC 한 번에 팝업만 닫히게 하고, 닫히면(다음 프레임에) 뺐던 것을 되돌린다(QuestPicker 와 같은 방식).
local escHeld = {}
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
local function confirmOpen()
  local ok, sh = call(U.confirm, "IsShown")
  return ok and sh == true
end

-- 팝업을 연 쓰임을 정한다. 다른 쓰임의 상태를 지우고 확인 버튼을 되살린다.
local function confirmMode(tid, all, reload)
  U.confirmTid, U.confirmAll, U.confirmReload = tid, all, reload
  setEnabled(U.confirmOk, true)
  -- 확인 버튼의 동작은 연 쓰임에 묶는다(열려 있는 동안 다른 상태 변화가 쓰임 정보를 지워도 리로드 확인이 삭제 확인으로 바뀌지 않는다)
  call(U.confirmOk, "SetScript", "OnClick", reload and function() A.ConfirmReloadAccept() end or function() A.ConfirmDeleteAccept() end)
end

function A.BuildConfirm()
  if U.confirm then return U.confirm end
  if not U.frame then return nil end
  A.EnsureShield()
  local p = makeFrame("Frame", A.GName("Confirm"), U.frame, { "BackdropTemplate" }, "overlay", 5)
  if not p then return nil end
  U.confirm = p
  backdrop(p, "panelBg", "border")
  call(p, "SetSize", CONFIRM_W, CONFIRM_H)
  call(p, "SetPoint", "CENTER", U.frame, "CENTER", 0, 0)
  call(p, "EnableMouse", true)
  call(p, "SetScript", "OnShow", function()
    show(U.memShield, true)
    call(U.input, "ClearFocus")
    A.ReapplyZ()
    for _, name in ipairs({ A.GName("Frame"), A.GName("SettingsPanel") }) do
      if specialRemove(name) then escHeld[name] = true end
    end
  end)
  call(p, "SetScript", "OnHide", function()
    -- 쓰임 정보는 닫을 때 지우지 않는다(부모 창이 숨었다 다시 보일 때 같은 팝업이 같은 쓰임으로 다시 열린다). 다음에 여는 쪽이 confirmMode 로 새로 정한다.
    if not (U.settings and select(2, call(U.settings, "IsShown")) == true) then show(U.memShield, false) end
    -- 열고 닫기를 타이머 전에 되풀이해도 마지막 닫힘이 복구를 예약하도록 항상 예약한다(specialAdd 는 중복을 막는다)
    A.After(0, function()
      if confirmOpen() then return end
      for name in pairs(escHeld) do specialAdd(name); escHeld[name] = nil end
    end)
  end)
  local usf = A.G("UISpecialFrames")
  if type(usf) == "table" then pcall(table.insert, usf, A.GName("Confirm")) end   -- ESC 로 취소
  U.confirmText = makeText(p, FONT)
  call(U.confirmText, "SetPoint", "TOPLEFT", p, "TOPLEFT", 16, -16)
  call(U.confirmText, "SetWidth", CONFIRM_W - 32)
  call(U.confirmText, "SetWordWrap", true)
  call(U.confirmText, "SetJustifyV", "TOP")
  U.confirmOk = makeButton(p, A.GName("ConfirmOk"), L("삭제"), 110, 26)
  call(U.confirmOk, "SetPoint", "BOTTOMRIGHT", p, "BOTTOM", -8, 14)
  call(U.confirmOk, "SetScript", "OnClick", function() A.ConfirmAccept() end)
  U.confirmCancel = makeButton(p, A.GName("ConfirmCancel"), L("취소"), 110, 26)
  call(U.confirmCancel, "SetPoint", "BOTTOMLEFT", p, "BOTTOM", 8, 14)
  call(U.confirmCancel, "SetScript", "OnClick", function() call(U.confirm, "Hide") end)
  call(p, "Hide")
  return p
end

function A.ConfirmDeleteThread(tid)
  local t = A.Thread(tid)
  if not t or U.ghost then return end
  local p = A.BuildConfirm()
  if not p then return end
  A.EndRename()
  confirmMode(tid, nil, nil)
  local named = (t.auto == false) and t.title and t.title ~= "" and t.title ~= A.NEW_TITLE
  local head = named and L("'%s' 대화를 삭제할까요?", A.Utf8Truncate(t.title, 14)) or L("이 대화를 삭제할까요?")
  call(U.confirmText, "SetText", head .. "\n" .. L("삭제하면 되돌릴 수 없습니다."))
  call(p, "SetSize", CONFIRM_W, CONFIRM_H)
  setBtnText(U.confirmOk, L("삭제"))
  call(p, "Show")
end

-- 모든 대화 삭제 확인 (24.6): 개별 삭제와 같은 팝업. N = 내용 있는 대화 수(빈 새 채팅은 세지 않는다)
-- 팝업 높이: 문구 위 16 + 문구 + 간격 8 + 버튼(26, 아래 14). 문구 높이는 GetStringHeight 로 재고, 재지 못하면(0) 줄마다 두 줄로 접힌다고 보고 잡는다.
A.CONFIRM_LINE_H = math.ceil(FONT * 1.25)
A.CONFIRM_PAD_H = 16 + 8 + 26 + 14
function A.ConfirmHeightFor(nLines, measured)
  local th = (type(measured) == "number" and measured > 0) and measured or (nLines * 2 * A.CONFIRM_LINE_H)
  return math.max(CONFIRM_H, math.ceil(th) + A.CONFIRM_PAD_H)
end

function A.ThreadsContentCount()
  local n = 0
  for _, tid in ipairs(A.ThreadStore().order) do
    if not threadEmpty(tid) then n = n + 1 end
  end
  return n
end

function A.ConfirmDeleteAll()
  if U.ghost or not A.ThreadsHaveContent() then return end
  local p = A.BuildConfirm()
  if not p then return end
  A.EndRename()
  confirmMode(nil, true, nil)
  local lines = { L("정말 지울까요? 대화 %d개를 모두 삭제합니다.", A.ThreadsContentCount()),
                  L("설정, 페르소나, 기억 탭 정보는 그대로 둡니다.") }
  if S.busy then lines[#lines+1] = L("진행 중인 질문은 취소됩니다.") end
  lines[#lines+1] = L("삭제하면 되돌릴 수 없습니다.")
  call(U.confirmText, "SetText", table.concat(lines, "\n"))
  local ok, th = call(U.confirmText, "GetStringHeight")
  call(p, "SetSize", CONFIRM_W, A.ConfirmHeightFor(#lines, ok and th or nil))
  setBtnText(U.confirmOk, L("모두 삭제"))
  call(p, "Show")
end

function A.OnClearAllClick()
  if not A.ThreadsHaveContent() then return end
  A.ConfirmDeleteAll()
end

-- 확인 버튼: 열린 쓰임에 따라 리로드 또는 삭제
function A.ConfirmAccept()
  if U.confirmReload then A.ConfirmReloadAccept() else A.ConfirmDeleteAccept() end
end

function A.ConfirmDeleteAccept()
  local tid, all = U.confirmTid, U.confirmAll
  call(U.confirm, "Hide")
  if all then
    A.ClearAllThreads()
    return
  end
  if tid and A.Thread(tid) then A.ThreadDelete(tid) end   -- 서비스에는 THREAD del 로 알린다
  A.RefreshSafe()
end

function A.OnThreadDeleteClick(tid)
  if threadEmpty(tid) then return end
  A.ConfirmDeleteThread(tid)
end

function A.BeginRename(tid)
  if not A.Thread(tid) or not U.thrEdit or A.ThreadsCollapsed() then return end
  U.thrEditTid = tid
  call(U.thrEdit, "SetText", A.Thread(tid).title or "")
  A.RefreshThreads()
  call(U.thrEdit, "SetFocus")
end

function A.CommitRename()
  local tid = U.thrEditTid
  local ok, text = call(U.thrEdit, "GetText")
  if tid and ok and type(text) == "string" then A.ThreadRename(tid, text) end
  A.EndRename()
end

function A.EndRename()
  if not U.thrEditTid then return end
  U.thrEditTid = nil
  call(U.thrEdit, "ClearFocus")
  show(U.thrEdit, false)
  A.RefreshThreads()
end

-- 새 채팅: 지금 대화가 비어 있으면 그대로 쓴다(빈 대화가 쌓이지 않게)
function A.NewChat()
  if threadEmpty(A.activeTid) then
    A.Notice(L("새 채팅입니다"))
  else
    A.SwitchThread(A.ThreadCreate(nil, true))
  end
  if not U.ghost then call(U.input, "SetFocus") end   -- 투명 모드의 숨긴 입력줄은 포커스를 갖지 않는다
  A.RefreshSafe()
end

-- 모든 대화 삭제 실행 (24.6): 스레드마다 THREAD del, 빈 새 대화 하나로 시작. 설정·페르소나·기억 탭 정보는 그대로.
function A.ClearAllThreads()
  A.EndRename()
  local n = A.ThreadsContentCount()   -- 알림의 N 은 내용 있는 대화 수. 실행은 빈 대화까지 모두 지운다(대화마다 THREAD del)
  A.ChatClearAll()
  U.thrOffset = 0
  U.scrollByTid = {}
  S.status = "idle"
  S.statusText = "대기"
  A.Notice(n > 0 and L("대화 %d개를 삭제했습니다.", n) or L("삭제할 대화가 없습니다"))
  A.RefreshSafe()
  return n
end

-- Chat/Chat.lua 알림
function A.OnThreadsChanged() A.RefreshThreads() end

function A.OnThreadLeave(tid)
  U.scrollByTid = U.scrollByTid or {}
  U.scrollByTid[tid] = { pos = U.scrollPos or 0, bottom = A.AtBottom() }
end

-- 대화 전환: 말풍선 영역을 다시 그리고 그 대화의 스크롤 위치로 (처음이면 맨 아래)
function A.OnThreadEnter(tid)
  show(U.newBtn, false)
  if not U.frame then return end
  A.Layout()
  local sp = U.scrollByTid and U.scrollByTid[tid]
  if sp and not sp.bottom then A.ScrollTo(sp.pos) else A.ScrollToBottom() end
  A.RefreshSafe()
end

---------------------------------------------------------------------------
-- 게임 리로드 확인: 리로드를 사용자에게 보이는 기능으로 쓰는 모든 곳이 이 한 곳(A.ConfirmReload)을 거친다.
--   쓰는 곳: 상태 줄의 슬롯 리로드 아이콘(UI/Window.lua), 설정 > 기본 > 언어 `지금 다시 불러오기`(UI/Settings.lua).
--   규칙: 호출은 사용자가 누른 때만(자동 리로드 금지). 팝업은 사유 한 줄과 `이 기능은 게임을 리로드합니다` 경고를 보이고, 확인할 때만 리로드한다.
--   전투 중, 질문 조회 중에는 팝업은 열리되 확인 버튼이 꺼지고 이유 문구가 붙는다(상태가 바뀌면 A.Refresh 가 다시 그린다. 확인 때도 한 번 더 막는다).
---------------------------------------------------------------------------
-- 리로드를 막는 이유: "combat" | "busy" | nil
function A.ReloadBlockReason()
  if A.InCombat() then return "combat" end
  if S.busy then return "busy" end
  return nil
end

-- 리로드의 유일한 실행 지점: 슬롯 측정값을 남기고 ReloadUI. ReloadUI 를 쓸 수 없으면 안내만 한다. 반환: 불렀는가
function A.DoReload()
  A.SaveReloadProbe()
  local ok = A.CallG("ReloadUI")
  if not ok then A.Print(L("ReloadUI 를 쓸 수 없습니다. /reload 를 입력하세요")) end
  return ok
end

local function reloadLines(reason)
  local lines = { L("게임 리로드") }
  if type(reason) == "string" and reason ~= "" then lines[#lines + 1] = L("사유: %s", reason) end
  lines[#lines + 1] = L("이 기능은 게임을 리로드합니다. 진행 중인 입력과 일부 화면이 초기화될 수 있습니다. 계속할까요?")
  local why = A.ReloadBlockReason()
  if why == "combat" then lines[#lines + 1] = L("전투 중에는 리로드할 수 없습니다")
  elseif why == "busy" then lines[#lines + 1] = L("질문을 조회 중입니다. 끝난 뒤에 다시 불러오세요.") end
  return lines, why
end

-- 열린 리로드 팝업의 문구, 높이, 확인 버튼 상태를 지금 상태로 맞춘다(열려 있지 않으면 아무 일도 안 한다)
function A.RefreshReloadConfirm()
  local r = U.confirmReload
  if not r or not U.confirm then return end
  local lines, why = reloadLines(r.reason)
  call(U.confirmText, "SetText", table.concat(lines, "\n"))
  local ok, th = call(U.confirmText, "GetStringHeight")
  call(U.confirm, "SetSize", CONFIRM_W, A.ConfirmHeightFor(#lines, ok and th or nil))
  setEnabled(U.confirmOk, why == nil)
end

-- 리로드 확인 팝업을 연다. reason: 사용자에게 보일 사유(이미 번역된 글). 반환: 팝업이 열렸는가(투명 모드이거나 창이 없으면 false)
function A.ConfirmReload(reason)
  if U.ghost then return false end
  local p = A.BuildConfirm()
  if not p then return false end
  A.EndRename()
  if U.confirmReload and confirmOpen() then   -- 이미 열려 있으면 새로 만들지 않고 사유만 갱신한다
    U.confirmReload.reason = reason
    A.RefreshReloadConfirm()
    return true
  end
  confirmMode(nil, nil, { reason = reason })
  setBtnText(U.confirmOk, L("리로드"))
  A.RefreshReloadConfirm()
  call(p, "Show")
  return true
end

function A.ConfirmReloadAccept()
  if A.ReloadBlockReason() then A.RefreshReloadConfirm(); return false end   -- 열려 있는 동안 전투·질문이 시작됐다
  call(U.confirm, "Hide")
  return A.DoReload()
end
