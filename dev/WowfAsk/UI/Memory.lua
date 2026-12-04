-- WowfAsk UI/Memory: 기억 패널. 공용 도구(call, makeFrame, 색 표 등)는 UI/Kit.lua 가 A.ui.kit 으로 내놓는다.
local A = WowfAsk
local U = A.ui
local K = U.kit
local call, makeText, makeFrame, backdrop, makeButton, setEnabled, show, ago, FONT, FONT_SMALL, HEADER_H = K.call, K.makeText, K.makeFrame, K.backdrop, K.makeButton, K.setEnabled, K.show, K.ago, K.FONT, K.FONT_SMALL, K.HEADER_H
local PAD, C = K.PAD, K.C

---------------------------------------------------------------------------
-- 기억 패널 (계약 17.6): 카테고리 체크박스, 마지막 전송 시각, 지금 모두 보내기, 안내
---------------------------------------------------------------------------
local MEM_ROW = 24
local MEM_THREAD_H = 66   -- 대화 기억/대화 구분 전송 줄 + 안내 두 줄
function A.BuildMemory()
  if U.mem then return U.mem end
  if not U.frame or not A.STATE_CATS then return nil end
  -- 가림막: 패널이 열린 동안 아래 대화/칩/입력이 마우스·휠을 받지 않게 덮는다 (반투명)
  A.EnsureShield()
  -- 자식은 모두 makeFrame 으로 만들어 overlay 층 +1 이상을 물려받는다
  local p = makeFrame("Frame", "WowfAskMemoryPanel", U.frame, { "BackdropTemplate" }, "overlay")
  if not p then return nil end
  U.mem = p
  backdrop(p, { 0.06, 0.06, 0.08, 1 }, C.border)   -- 불투명: 아래 말풍선이 비치지 않게
  call(p, "EnableMouse", true)
  call(p, "SetScript", "OnShow", function()
    A.EndRename()
    call(U.confirm, "Hide")
    show(U.memShield, true)
    call(U.input, "ClearFocus")
    A.ReapplyZ()
  end)
  call(p, "SetScript", "OnHide", function() show(U.memShield, false) end)
  local usf = A.G("UISpecialFrames")
  if type(usf) == "table" then pcall(table.insert, usf, "WowfAskMemoryPanel") end   -- ESC 로 닫힘
  local half = math.ceil(#A.STATE_CATS / 2)
  local pw, ph = 540, 96 + half * MEM_ROW + 44 + MEM_THREAD_H
  U.memW, U.memH = pw, ph
  call(p, "SetSize", pw, ph)
  call(p, "SetPoint", "TOPRIGHT", U.frame, "TOPRIGHT", -PAD, -HEADER_H)
  local t = makeText(p, FONT)
  call(t, "SetPoint", "TOPLEFT", p, "TOPLEFT", 12, -10)
  call(t, "SetText", "기억할 정보")
  local note = makeText(p, FONT_SMALL, C.dim)
  call(note, "SetPoint", "TOPLEFT", p, "TOPLEFT", 12, -34)
  call(note, "SetWidth", pw - 24)
  call(note, "SetWordWrap", true)
  call(note, "SetText", "선택한 정보만 이 PC의 백엔드에 저장되어 AI 답변에 쓰입니다.\n비행 경로는 비행 관리인에게 말을 걸면 갱신됩니다.")
  U.memRows = {}
  for i, c in ipairs(A.STATE_CATS) do
    local col = (i <= half) and 0 or 1
    local row = (i <= half) and (i - 1) or (i - half - 1)
    local x, y = 12 + col * 264, -(82 + row * MEM_ROW)
    local cb = makeFrame("CheckButton", nil, p, { "UICheckButtonTemplate" })
    call(cb, "SetSize", 22, 22)
    call(cb, "SetPoint", "TOPLEFT", p, "TOPLEFT", x, y)
    call(cb, "SetScript", "OnClick", function(self)
      local ok, v = call(self, "GetChecked")
      A.StateSettings().enabled[c.name] = (ok and v) and true or false
      A.RefreshMemory()
    end)
    local lbl = makeText(p, FONT_SMALL)
    call(lbl, "SetPoint", "TOPLEFT", p, "TOPLEFT", x + 26, y - 4)
    call(lbl, "SetText", c.ko .. ((c.tier == 2) and " (선택)" or ""))
    local when = makeText(p, FONT_SMALL, C.dim)
    call(when, "SetPoint", "TOPLEFT", p, "TOPLEFT", x + 160, y - 4)
    call(when, "SetWidth", 96)
    U.memRows[#U.memRows+1] = { cat = c, check = cb, label = lbl, when = when }
  end
  U.memSend = makeButton(p, "WowfAskMemorySend", "지금 모두 보내기", 150, 24)
  call(U.memSend, "SetPoint", "BOTTOMLEFT", p, "BOTTOMLEFT", 12, 10)
  call(U.memSend, "SetScript", "OnClick", function()
    if not A.StateSendAll() then A.Notice("전투 중에는 보낼 수 없습니다") else A.Notice("기억 정보를 보내는 중입니다") end
    A.RefreshMemory()
  end)
  -- 게임 API 호출 허용 (18.5, 기본 꺼짐)
  U.rpcCheck = makeFrame("CheckButton", "WowfAskRpcCheck", p, { "UICheckButtonTemplate" })
  call(U.rpcCheck, "SetSize", 22, 22)
  call(U.rpcCheck, "SetPoint", "BOTTOMLEFT", p, "BOTTOMLEFT", 172, 11)
  call(U.rpcCheck, "SetScript", "OnClick", function(self)
    local ok, v = call(self, "GetChecked")
    A.StateSettings().rpc = (ok and v) and true or false
    A.RefreshSafe()
  end)
  U.rpcLabel = makeText(p, FONT_SMALL)
  call(U.rpcLabel, "SetPoint", "BOTTOMLEFT", p, "BOTTOMLEFT", 198, 15)
  call(U.rpcLabel, "SetText", "게임 API 호출 허용")
  -- 전체 설정(24.1/26): 대화 기억(기본 켜짐), 대화 구분 전송(기본 켜짐) + 보관 안내(9.7)
  U.threadMemCheck = makeFrame("CheckButton", "WowfAskThreadMemCheck", p, { "UICheckButtonTemplate" })
  call(U.threadMemCheck, "SetSize", 22, 22)
  call(U.threadMemCheck, "SetPoint", "BOTTOMLEFT", p, "BOTTOMLEFT", 12, 42)
  call(U.threadMemCheck, "SetScript", "OnClick", function(self)
    local ok, v = call(self, "GetChecked")
    A.ThreadStore().global.memory = (ok and v) and true or false
    A.RefreshSafe()
  end)
  U.threadMemLabel = makeText(p, FONT_SMALL)
  call(U.threadMemLabel, "SetPoint", "BOTTOMLEFT", p, "BOTTOMLEFT", 38, 46)
  call(U.threadMemLabel, "SetText", "대화 기억")
  U.sendTidCheck = makeFrame("CheckButton", "WowfAskSendTidCheck", p, { "UICheckButtonTemplate" })
  call(U.sendTidCheck, "SetSize", 22, 22)
  call(U.sendTidCheck, "SetPoint", "BOTTOMLEFT", p, "BOTTOMLEFT", 172, 42)
  call(U.sendTidCheck, "SetScript", "OnClick", function(self)
    local ok, v = call(self, "GetChecked")
    A.ThreadStore().global.sendTid = (ok and v) and true or false
    A.RefreshSafe()
  end)
  U.sendTidLabel = makeText(p, FONT_SMALL)
  call(U.sendTidLabel, "SetPoint", "BOTTOMLEFT", p, "BOTTOMLEFT", 198, 46)
  call(U.sendTidLabel, "SetText", "대화 구분 전송")
  U.threadMemNote = makeText(p, FONT_SMALL, C.dim)
  call(U.threadMemNote, "SetPoint", "BOTTOMLEFT", p, "BOTTOMLEFT", 12, 70)
  call(U.threadMemNote, "SetWidth", pw - 24)
  call(U.threadMemNote, "SetWordWrap", true)
  call(U.threadMemNote, "SetText", "켜면 같은 대화의 최근 4턴(질문과 답 요약)이 답변 생성을 위해 전송되고, 대화는 최근 사용한 10개만 이 PC에 최대 30일 저장됩니다. 원격 저장소로 올리지 않습니다.")
  U.memClose = makeButton(p, "WowfAskMemoryClose", "닫기", 70, 24)
  call(U.memClose, "SetPoint", "BOTTOMRIGHT", p, "BOTTOMRIGHT", -12, 10)
  call(U.memClose, "SetScript", "OnClick", function() call(U.mem, "Hide") end)
  call(p, "Hide")
  A.Layout()
  return p
end

function A.RefreshMemory()
  if not U.mem then return end
  local ch = A.CharDB()
  for _, r in ipairs(U.memRows or {}) do
    call(r.check, "SetChecked", A.StateEnabled(r.cat.name))
    call(r.when, "SetText", ago(ch.sentAt[r.cat.name]))
  end
  setEnabled(U.memSend, not A.InCombat())
  call(U.rpcCheck, "SetChecked", A.RpcEnabled())
  call(U.threadMemCheck, "SetChecked", A.MemoryOn())
  call(U.sendTidCheck, "SetChecked", A.SendTid())
end

function A.ToggleMemory()
  if U.ghost then return end   -- 고스트 중에는 본문이 마우스를 받지 않으므로 기억 패널을 열지 않는다
  local p = A.BuildMemory()
  if not p then return end
  call(U.settings, "Hide")
  local ok, shown = call(p, "IsShown")
  if ok and shown then call(p, "Hide") else call(p, "Show"); A.RefreshMemory() end
end

function A.OnStateSent() A.RefreshMemory() end

