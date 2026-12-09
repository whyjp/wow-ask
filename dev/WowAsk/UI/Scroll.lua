-- WowAsk UI/Scroll: 대화 스크롤과 스크롤바, 대화 변경 알림. 공용 도구(call, makeFrame, 색 표 등)는 UI/Kit.lua 가 A.ui.kit 으로 내놓는다.
local _, A = ...
local U = A.ui
local K = U.kit
local call, makeFrame, show, WHITE = K.call, K.makeFrame, K.show, K.WHITE

---------------------------------------------------------------------------
-- 스크롤바: 내용이 보이는 영역보다 길 때만 표시. 썸 높이 = 트랙 × 보이는 높이 / 내용 높이, 위치 = 스크롤 비율.
-- 썸 드래그, 트랙 클릭(한 화면씩), 휠(트랙/썸에서도) 지원. UIPanelScrollFrameTemplate 은 스크롤 프레임 자체를
-- 바꿔야 해서(갓존슨은 그 템플릿의 ScrollBar 를 씀) 기존 수동 스크롤과 층 규칙을 유지하려고 직접 만들었다.
---------------------------------------------------------------------------
A.SB_W = 8
A.SB_RESERVE = A.SB_W + 6
A.SB_MIN_THUMB = 24

local function cursorY(frame)
  local ok, _, y = A.CallG("GetCursorPosition")
  if not ok or type(y) ~= "number" then return nil end
  local oks, sc = call(frame, "GetEffectiveScale")
  if oks and type(sc) == "number" and sc > 0 then y = y / sc end
  return y
end

function A.BuildScrollBar(f)
  local tr = makeFrame("Button", A.GName("ScrollTrack"), f, { "BackdropTemplate" }, "controls", 0)
  if not tr then return end
  U.sbTrack = tr
  call(tr, "SetBackdrop", { bgFile = WHITE })
  K.skinBg(tr, "sbTrack")
  call(tr, "EnableMouse", true)
  call(tr, "EnableMouseWheel", true)
  call(tr, "SetScript", "OnMouseWheel", function(_, delta) A.ScrollBy(-(delta or 0) * 48) end)
  -- 트랙 클릭: 커서가 썸 위면 한 화면 위로, 아래면 한 화면 아래로
  call(tr, "SetScript", "OnMouseDown", function(self)
    A.ZRaise()
    local cy = cursorY(self)
    local okt, topY = call(self, "GetTop")
    local dir = 1
    if cy and okt and type(topY) == "number" then
      local thumbMid = topY - (U.sbThumbY or 0) - (U.sbThumbH or 0) / 2
      dir = (cy > thumbMid) and -1 or 1
    end
    A.ScrollBy(dir * (U.chatH or 100))
  end)
  local th = makeFrame("Button", A.GName("ScrollThumb"), tr, { "BackdropTemplate" })
  U.sbThumb = th
  call(th, "SetBackdrop", { bgFile = WHITE })
  K.skinBg(th, "sbThumb")
  call(th, "SetWidth", A.SB_W)
  call(th, "EnableMouse", true)
  call(th, "EnableMouseWheel", true)
  call(th, "SetScript", "OnMouseWheel", function(_, delta) A.ScrollBy(-(delta or 0) * 48) end)
  call(th, "SetScript", "OnMouseDown", function(self)
    A.ZRaise()
    local cy = cursorY(self)
    if not cy then return end
    U.sbDrag = { y0 = cy, pos0 = U.scrollPos or 0 }
    call(self, "SetScript", "OnUpdate", function(me)
      local d = U.sbDrag
      local y = cursorY(me)
      if not d or not y then return end
      local room = (U.sbTrackH or 1) - (U.sbThumbH or 0)
      if room <= 0 then return end
      A.ScrollTo(d.pos0 + (d.y0 - y) * (U.maxScroll or 0) / room)
    end)
  end)
  call(th, "SetScript", "OnMouseUp", function(self)
    U.sbDrag = nil
    call(self, "SetScript", "OnUpdate", nil)
  end)
  call(tr, "Hide")
end

function A.UpdateScrollBar()
  local tr, th = U.sbTrack, U.sbThumb
  if not tr or not th then return end
  local ch, total, maxS = U.chatH or 0, U.contentH or 0, U.maxScroll or 0
  if maxS <= 0 or total <= 0 then
    show(tr, false)
    return
  end
  local trackH = math.max(10, ch - 6)
  local thumbH = math.max(A.SB_MIN_THUMB, math.floor(trackH * ch / total))
  if thumbH > trackH then thumbH = trackH end
  local y = math.floor((trackH - thumbH) * (U.scrollPos or 0) / maxS + 0.5)
  U.sbTrackH, U.sbThumbH, U.sbThumbY = trackH, thumbH, y
  call(th, "SetHeight", thumbH)
  call(th, "ClearAllPoints")
  call(th, "SetPoint", "TOPLEFT", tr, "TOPLEFT", 0, -y)
  show(tr, true)
end

function A.ScrollTo(v)
  v = math.max(0, math.min(v or 0, U.maxScroll or 0))
  U.scrollPos = v
  call(U.scroll, "SetVerticalScroll", v)
  A.UpdateScrollBar()
  if v >= (U.maxScroll or 0) - 4 then show(U.newBtn, false) end
  if type(A.BadgeCheckSeen) == "function" then A.BadgeCheckSeen() end   -- 맨 아래가 보이면 실행 아이콘의 미확인 답 배지 해소 (Core/Notify.lua)
end

function A.ScrollBy(d) A.ScrollTo((U.scrollPos or 0) + d) end

function A.ScrollToBottom()
  A.ScrollTo(U.maxScroll or 0)
  show(U.newBtn, false)
end

function A.AtBottom() return (U.scrollPos or 0) >= (U.maxScroll or 0) - 4 end

-- 대화 변경 알림 (Chat/Chat.lua). 맨 아래에 있었거나 내가 보낸 말이면 자동 스크롤, 아니면 '새 답변' 버튼.
function A.OnChatChanged(msg)
  if not U.frame then return end
  local wasBottom = A.AtBottom()
  A.Layout()
  if msg == nil then A.ScrollToBottom(); return end
  if wasBottom or msg.role == "user" or msg.role == "pending" then
    A.ScrollToBottom()
  elseif msg.role == "bot" or msg.role == "error" then
    show(U.newBtn, true)
  end
end

