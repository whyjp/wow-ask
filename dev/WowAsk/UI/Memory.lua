-- WowAsk UI/Memory: 기억 탭(설정 창의 탭 본문). 공용 도구(call, makeFrame, 색 표 등)는 UI/Kit.lua 가 A.ui.kit 으로 내놓는다.
local _, A = ...
local L = A.L
local U = A.ui
local K = U.kit
local call, makeText, makeFrame, makeButton, setEnabled, ago, FONT_SMALL = K.call, K.makeText, K.makeFrame, K.makeButton, K.setEnabled, K.ago, K.FONT_SMALL

---------------------------------------------------------------------------
-- 기억 탭 (계약 17.6): 카테고리 체크박스, 마지막 전송 시각, 지금 모두 보내기, 안내.
-- 설정 창(UI/Settings.lua)의 '기억' 탭 본문이다. 설정 창이 만든 본문 프레임(body)에 채워 넣고 필요한 높이를 돌려준다.
-- 가림막, ESC, 닫기 버튼은 설정 창이 맡는다(기억 탭은 설정 창의 탭으로만 열린다. 바깥 버튼은 없다).
---------------------------------------------------------------------------
local MEM_ROW = 22   -- 행 간격(체크 상자 22). 최소 창 높이(520)에서 탭 줄 36 + 본문이 창 안에 들어가도록 줄였다
local MEM_THREAD_H = 80   -- 대화 기억/대화 구분 전송 줄 + 안내 네 줄
function A.BuildMemoryTab(body)
  if U.mem then return U.memH end
  if not body or not A.STATE_CATS then return nil end
  -- 자식은 모두 makeFrame 으로 만들어 body 의 층 +1 이상을 물려받는다
  local p = body
  U.mem = p
  local half = math.ceil(#A.STATE_CATS / 2)
  local pw, ph = 540, 54 + half * MEM_ROW + 44 + MEM_THREAD_H   -- 안내문 + 행들 + 아래 줄(보내기, 대화 기억 체크, 안내)
  U.memW, U.memH = pw, ph
  local note = makeText(p, FONT_SMALL, "dim")
  call(note, "SetPoint", "TOPLEFT", p, "TOPLEFT", 12, -8)
  call(note, "SetWidth", pw - 24)
  call(note, "SetWordWrap", true)
  call(note, "SetText", L("선택한 정보만 이 PC의 백엔드에 저장되어 AI 답변에 쓰입니다.\n비행 경로는 비행 관리인에게 말을 걸면 갱신됩니다."))
  U.memRows = {}
  for i, c in ipairs(A.STATE_CATS) do
    local col = (i <= half) and 0 or 1
    local row = (i <= half) and (i - 1) or (i - half - 1)
    local x, y = 12 + col * 264, -(44 + row * MEM_ROW)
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
    call(lbl, "SetText", L(c.ko))   -- 카테고리 이름(State/State.lua 의 한국어 원문)을 화면 언어로
    local when = makeText(p, FONT_SMALL, "dim")
    call(when, "SetPoint", "TOPLEFT", p, "TOPLEFT", x + 160, y - 4)
    call(when, "SetWidth", 96)
    U.memRows[#U.memRows+1] = { cat = c, check = cb, label = lbl, when = when }
  end
  U.memSend = makeButton(p, A.GName("MemorySend"), L("지금 모두 보내기"), 150, 24)
  call(U.memSend, "SetPoint", "BOTTOMLEFT", p, "BOTTOMLEFT", 12, 10)
  call(U.memSend, "SetScript", "OnClick", function()
    if not A.StateSendAll() then A.Notice(L("전투 중에는 보낼 수 없습니다")) else A.Notice(L("기억 정보를 보내는 중입니다")) end
    A.RefreshMemory()
  end)
  -- 게임 API 호출 허용 (18.5, 기본 켜짐)
  U.rpcCheck = makeFrame("CheckButton", A.GName("RpcCheck"), p, { "UICheckButtonTemplate" })
  call(U.rpcCheck, "SetSize", 22, 22)
  call(U.rpcCheck, "SetPoint", "BOTTOMLEFT", p, "BOTTOMLEFT", 172, 11)
  call(U.rpcCheck, "SetScript", "OnClick", function(self)
    local ok, v = call(self, "GetChecked")
    A.StateSettings().rpc = (ok and v) and true or false
    A.RefreshSafe()
  end)
  U.rpcLabel = makeText(p, FONT_SMALL)
  call(U.rpcLabel, "SetPoint", "BOTTOMLEFT", p, "BOTTOMLEFT", 198, 15)
  call(U.rpcLabel, "SetText", L("게임 API 호출 허용"))
  -- 전체 설정(24.1/26): 대화 기억(기본 켜짐), 대화 구분 전송(기본 켜짐) + 보관 안내(9.7)
  U.threadMemCheck = makeFrame("CheckButton", A.GName("ThreadMemCheck"), p, { "UICheckButtonTemplate" })
  call(U.threadMemCheck, "SetSize", 22, 22)
  call(U.threadMemCheck, "SetPoint", "BOTTOMLEFT", p, "BOTTOMLEFT", 12, 42)
  call(U.threadMemCheck, "SetScript", "OnClick", function(self)
    local ok, v = call(self, "GetChecked")
    A.ThreadStore().global.memory = (ok and v) and true or false
    A.RefreshSafe()
  end)
  U.threadMemLabel = makeText(p, FONT_SMALL)
  call(U.threadMemLabel, "SetPoint", "BOTTOMLEFT", p, "BOTTOMLEFT", 38, 46)
  call(U.threadMemLabel, "SetText", L("대화 기억"))
  U.sendTidCheck = makeFrame("CheckButton", A.GName("SendTidCheck"), p, { "UICheckButtonTemplate" })
  call(U.sendTidCheck, "SetSize", 22, 22)
  call(U.sendTidCheck, "SetPoint", "BOTTOMLEFT", p, "BOTTOMLEFT", 172, 42)
  call(U.sendTidCheck, "SetScript", "OnClick", function(self)
    local ok, v = call(self, "GetChecked")
    A.ThreadStore().global.sendTid = (ok and v) and true or false
    A.RefreshSafe()
  end)
  U.sendTidLabel = makeText(p, FONT_SMALL)
  call(U.sendTidLabel, "SetPoint", "BOTTOMLEFT", p, "BOTTOMLEFT", 198, 46)
  call(U.sendTidLabel, "SetText", L("대화 구분 전송"))
  U.threadMemNote = makeText(p, FONT_SMALL, "dim")
  call(U.threadMemNote, "SetPoint", "BOTTOMLEFT", p, "BOTTOMLEFT", 12, 70)
  call(U.threadMemNote, "SetWidth", pw - 24)
  call(U.threadMemNote, "SetWordWrap", true)
  call(U.threadMemNote, "SetText", L("켜면 같은 대화의 최근 4턴(질문은 앞 200자, 답은 앞 400자까지 자른 원문)과 더 앞선 턴의 요지(질문 앞 60자씩, 최대 10줄), 언급된 대상 목록, 답하지 못한 질문이 답변 생성을 위해 전송되고, 대화는 최근 사용한 %d개만 이 PC에 최대 30일 저장됩니다. 원격 저장소로 올리지 않습니다.", A.THREAD_MAX))
  return ph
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

function A.OnStateSent() A.RefreshMemory() end

