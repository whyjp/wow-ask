-- WowAsk UI/Bubbles: 말풍선 생성·측정·배치(A.LayoutChat), 진행 말풍선. 공용 도구(call, makeFrame, 색 표 등)는 UI/Kit.lua 가 A.ui.kit 으로 내놓는다.
local _, A = ...
local S = A.state
local U = A.ui
local K = U.kit
local L = A.L
local call, makeText, makeFrame, backdrop, makeLink, show, num, FONT, FONT_SMALL, C, CHIP = K.call, K.makeText, K.makeFrame, K.backdrop, K.makeLink, K.show, K.num, K.FONT, K.FONT_SMALL, K.C, K.CHIP

---------------------------------------------------------------------------
-- 말풍선
---------------------------------------------------------------------------
local T = A.Theme
local BUBBLE_PAD, GAP, AVATAR = 10, 10, 26

local function roleColors(role)
  if role == "user" then return "user", "userBorder" end   -- 토큰 이름(테마가 바뀌면 다시 칠한다)
  if role == "error" then return "err", "errBorder" end
  return "bot", "botBorder"
end

local CONF_KO = { high = A.N("신뢰도 높음"), mid = A.N("신뢰도 보통"), low = A.N("신뢰도 낮음") }

-- 말풍선을 놓는 곳(host): 표 하나에 content(프레임)와 measureFS(측정기 캐시)가 있다. 메인 창은 U, 답변 팝업(UI/Popup.lua)은 자기 표를 넘긴다.
-- 본문 줄바꿈용 폭 측정기: 본문과 같은 글꼴의 줄바꿈 없는 FontString (숨겨 둔다)
local function measurer(host)
  host = host or U
  if host.measureFS == nil then
    host.measureFS = false
    if host.content then
      local fs = makeText(host.content, FONT, nil)
      if fs then call(fs, "SetWordWrap", false); call(fs, "Hide"); host.measureFS = fs end
    end
  end
  return host.measureFS or nil
end

local function bubbleText(m, wrapW, host)
  if m.role == "user" then return m.text or "" end
  if m.role == "bot" then
    A.SourcesReset()
    local t
    local fs = wrapW and measurer(host)
    if fs then   -- 들여쓰기 단계와 걸이식 줄바꿈 (UI/Wrap.lua)
      local okL, res = pcall(A.LayoutAnswerLines, m.lines, function(s) return A.RenderTokens(s, m.refs) end, wrapW, function(s)
        call(fs, "SetText", s)
        return num(call(fs, "GetStringWidth")) or 0
      end)
      if okL and type(res) == "string" then t = res end
      call(fs, "SetText", "")   -- 숨긴 측정기에 측정용 글자('가')를 남기지 않는다
    end
    if not t then   -- 폭 측정기가 없거나 줄바꿈 계산이 실패하면 기존 경로(엔진 줄바꿈)
      t = A.RenderTokens(table.concat(m.lines or {}, "\n"), m.refs)   -- 참조 토큰 치환 (13.3)
    end
    m.dsrc = A.SourceLine()   -- 서비스가 로컬 DB 로 채운 값을 쓴 항목이 있으면 자료 줄 (19.4)
    return t
  end
  if m.role == "error" then return m.text or L("오류") end
  return L("생각하는 중")
end

local function metaText(m)
  if m.role == "error" then   -- 오류 말풍선도 같은 ID 줄(28.1): 오류 때 이 ID 로 문의한다
    return (type(m.qid) == "string" and m.qid ~= "") and ("ID " .. m.qid) or nil
  end
  if m.role ~= "bot" then return nil end
  local parts = {}
  if m.conf then parts[#parts+1] = CONF_KO[m.conf] and L(CONF_KO[m.conf]) or L("신뢰도 %s", tostring(m.conf)) end
  if type(m.src) == "string" and m.src ~= "" then parts[#parts+1] = m.src end
  if m.cached then parts[#parts+1] = L("캐시") end
  if type(m.ms) == "number" then parts[#parts+1] = L("%s초", math.floor(m.ms / 1000 + 0.5)) end
  if type(m.qid) == "string" and m.qid ~= "" then parts[#parts+1] = "ID " .. m.qid end   -- 디버깅 요청용 질의 ID(28절)
  local line = table.concat(parts, " · ")
  if type(m.dsrc) == "string" and m.dsrc ~= "" then line = line .. "\n" .. m.dsrc end
  if type(m.noted) == "string" and m.noted ~= "" then line = line .. "\n" .. L("기억함: %s", m.noted) end   -- 26 D5
  return line
end

local function createBubble(m, host)
  host = host or U
  local parent = host.content
  local b = { role = m.role }
  local fr = makeFrame("Frame", nil, parent, { "BackdropTemplate" })
  if not fr then return nil end
  b.frame = fr
  local bg, bd = roleColors(m.role)
  backdrop(fr, bg, bd)
  b.body = makeText(fr, FONT, m.role == "user" and "text" or "body")
  call(b.body, "SetWordWrap", true)
  call(b.body, "SetSpacing", 3)   -- 긴 번호 목록 가독성 (16.1)
  call(b.body, "SetJustifyV", "TOP")
  if m.role == "bot" and type(m.label) == "string" then
    -- '빠른 답' / '자세히 확인한 결과' (작고 옅은 머리 라벨), '일부 확인된 사실만'(시간 초과 폴백, 주황)
    b.label = makeText(fr, FONT_SMALL, m.partialFacts and "hot" or (m.salvaged and "salvage") or "dim")
    call(b.label, "SetText", L(m.label))   -- 라벨은 한국어 원문으로 저장된다(Query.lua)
  end
  if m.role == "bot" or (m.role == "error" and type(m.qid) == "string" and m.qid ~= "") then
    b.meta = makeText(fr, FONT_SMALL, "dim")
    if m.conf == "low" then
      b.warn = makeText(fr, FONT_SMALL, "warn")
      call(b.warn, "SetText", L("근거가 약합니다"))
    end
  end
  if m.role ~= "user" then
    local av = makeFrame("Frame", nil, parent, { "BackdropTemplate" })
    if av then
      call(av, "SetSize", AVATAR, AVATAR)
      backdrop(av, "avatarBg", "border")
      local okx, tex = call(av, "CreateTexture", nil, "ARTWORK")
      local logoOk = false
      if okx and tex then
        call(tex, "SetPoint", "TOPLEFT", av, "TOPLEFT", 1, -1)
        call(tex, "SetPoint", "BOTTOMRIGHT", av, "BOTTOMRIGHT", -1, 1)
        local okt, res = call(tex, "SetTexture", A.BRAND_ICON)
        logoOk = okt and res ~= false
        if not logoOk then call(tex, "Hide") end
      end
      if not logoOk then   -- 로고 텍스처가 없으면 글자
        local t = makeText(av, FONT_SMALL, "text")
        call(t, "SetPoint", "CENTER", av, "CENTER", 0, 0)
        call(t, "SetText", "WF")
      end
      b.avatar, b.avatarTex = av, tex
    end
  end
  if m.role == "bot" or m.role == "pending" then   -- pending: 진행 말풍선의 확인된 사실 링크 (22)
    -- 본문 링크: 말풍선 프레임에서 하이퍼링크 이벤트를 받는다(갓존슨이 같은 빌드에서 Frame:SetHyperlinksEnabled +
    -- OnHyperlinkClick 사용). FontString 자체는 클릭을 받지 못한다.
    call(fr, "EnableMouse", true)
    call(fr, "SetHyperlinksEnabled", true)
    call(fr, "SetScript", "OnHyperlinkClick", function(_, link, _, button) A.OnBodyLink(m, link, button) end)
    call(fr, "SetScript", "OnHyperlinkEnter", function(self, link) A.OnBodyLinkEnter(self, m, link) end)
    call(fr, "SetScript", "OnHyperlinkLeave", function() call(A.G("GameTooltip"), "Hide") end)
  end
  if m.role == "bot" and type(m.refs) == "table" and #m.refs > 0 then
    b.chips = {}
    for _, r in ipairs(m.refs) do
      local c = A.MakeRefChip(r, parent)
      if c then b.chips[#b.chips+1] = c end
    end
  end
  if m.role == "pending" then
    b.link = makeLink(parent, L("취소"), function() A.Cancel() end)
  elseif m.role == "error" and type(m.retry) == "table" then
    local id = m.id
    b.link = makeLink(parent, L("다시 시도"), function() A.Retry(id) end)
  end
  return b
end

local function destroyBubble(b)
  if not b then return end
  show(b.frame, false); show(b.avatar, false); show(b.link, false)
  for _, c in ipairs(b.chips or {}) do show(c, false) end
end

local function textWidth(fs)
  local w = num(call(fs, "GetStringWidth"))
  return w or 0
end

-- 반환: 폭, 높이(링크 제외), 링크 높이, 재측정 필요
local function measureBubble(b, m, maxW, host)
  local inner = maxW - 2 * BUBBLE_PAD
  -- 도우미 답은 한 줄이 너무 길어지지 않게 폭 상한(A.LINE_COLS 한글 자 폭)을 둔다. 놓는 곳(host.lineCap)이 다른 상한을 정할 수 있다(답변 팝업은 상한 없음 = 팝업 폭)
  local wrapW = (m.role == "bot") and math.min(inner, (host and host.lineCap) or (A.LINE_COLS * FONT)) or nil
  local text = bubbleText(m, wrapW, host)
  if m.role == "pending" then
    -- 제목 줄(점 3개 + 초)이 줄바꿈 없이 inner 안에 안 들어가면 시간 문구를 다음 줄로 (끊김 방지)
    local fs = measurer(host)
    b.timeOwnLine = false
    if fs then
      call(fs, "SetText", (A.PendingText(m, true, false) or ""):match("^[^\n]*") or "")
      if (num(call(fs, "GetStringWidth")) or 0) > inner - 4 then b.timeOwnLine = true end
    end
    text = A.PendingText(m, true, b.timeOwnLine)
    b.sizedText = text
  end
  call(b.body, "SetWidth", wrapW or inner)
  call(b.body, "SetText", text)
  local want = textWidth(b.body)
  if m.role == "pending" then want = want + 6 end   -- 글꼴별 자모 폭 차이 여유: 제목 줄이 빠듯하게 맞아 끝 글자만 내려가지 않게
  local meta = metaText(m)
  if b.meta then
    call(b.meta, "SetWidth", inner)
    call(b.meta, "SetText", meta or "")
    want = math.max(want, textWidth(b.meta))
  end
  if b.warn then want = math.max(want, textWidth(b.warn)) end
  if b.label then want = math.max(want, textWidth(b.label)) end
  if b.chips then want = math.max(want, #b.chips * (CHIP + 4)) end
  local innerW = math.max(60, math.min(math.ceil(want) + 2, wrapW or inner))   -- 도우미 답은 폭 상한까지만(GetStringWidth 가 줄바꿈 전 폭을 줘도 상한을 넘지 않게)
  if m.role ~= "user" then innerW = math.max(innerW, math.min(inner, 220)) end
  call(b.body, "SetWidth", innerW)
  local bh = num(call(b.body, "GetStringHeight"))
  local redo = false
  if not bh or bh <= 0 then
    redo = true
    local lines = 1
    for _ in string.gmatch(text, "\n") do lines = lines + 1 end
    bh = lines * (FONT + 4)
  end
  if m.role == "pending" then   -- 줄 수 하한: 글꼴 높이 + 줄 간격 3 이상(인라인 체크 텍스처 줄 포함), 아래 여유 4
    local lines = 1
    for _ in string.gmatch(text, "\n") do lines = lines + 1 end
    bh = math.max(bh, lines * (FONT + 3)) + 4
  end
  local top = BUBBLE_PAD
  if b.label then
    call(b.label, "ClearAllPoints")
    call(b.label, "SetPoint", "TOPLEFT", b.frame, "TOPLEFT", BUBBLE_PAD, -BUBBLE_PAD)
    call(b.label, "SetWidth", innerW)
    top = top + FONT_SMALL + 6
  end
  local h = top + bh
  call(b.body, "ClearAllPoints")
  call(b.body, "SetPoint", "TOPLEFT", b.frame, "TOPLEFT", BUBBLE_PAD, -top)
  b.bodyH = bh
  if b.meta then
    call(b.meta, "SetWidth", innerW)
    local mh = num(call(b.meta, "GetStringHeight"))
    if not mh or mh <= 0 then mh = FONT_SMALL + 4; redo = true end
    call(b.meta, "ClearAllPoints")
    call(b.meta, "SetPoint", "TOPLEFT", b.frame, "TOPLEFT", BUBBLE_PAD, -(h + 4))
    h = h + 4 + mh
  end
  if b.warn then
    call(b.warn, "SetWidth", innerW)
    call(b.warn, "ClearAllPoints")
    call(b.warn, "SetPoint", "TOPLEFT", b.frame, "TOPLEFT", BUBBLE_PAD, -(h + 2))
    h = h + 2 + FONT_SMALL + 4
  end
  h = h + BUBBLE_PAD
  return innerW + 2 * BUBBLE_PAD, h, (b.link and 20 or 0) + ((b.chips and #b.chips > 0) and (CHIP + 6) or 0), redo
end

-- 진행 말풍선 (22): 끝난 단계 체크는 텍스처(갓존슨이 같은 빌드에서 인라인으로 쓰는 UI-CheckBox-Check), 사실 출처 표기
A.CHECK_ICON = "|TInterface\\Buttons\\UI-CheckBox-Check:14:14:0:0|t"
A.FACT_SRC = { ["local"] = A.N("자료: 로컬 DB"), wowdb = A.N("자료: wowdb"), game = A.N("자료: 게임"), web = A.N("자료: 웹"), state = A.N("자료: 저장된 내 정보"),
               wiki = A.N("자료: 위키") }   -- 값은 한국어 원문, 그릴 때 A.L

-- 진행 말풍선의 factrefs 칩을 레코드 갱신에 맞춘다(같은 말풍선 제자리)
function A.SyncProgressChips(b, m)
  local key = {}
  for _, r in ipairs(m.factrefs or {}) do key[#key+1] = r.k .. r.id end
  key = table.concat(key, ",")
  if b.chipsKey == key then return end
  for _, c in ipairs(b.chips or {}) do show(c, false) end
  b.chips = nil
  if #(m.factrefs or {}) > 0 then
    b.chips = {}
    for _, r in ipairs(m.factrefs) do
      local c = A.MakeRefChip(r)
      if c then b.chips[#b.chips+1] = c end
    end
  end
  b.chipsKey = key
end

-- 화면에 보이는 제목(현재 단계 라벨). 자세한 답 대기 말풍선(waitDeep)은 progress.label 이 있어도 제목을 덮어쓴다(20.3).
function A.PendingHead(m)
  if m and m.waitDeep then return A.N("자세한 답 확인 중") end
  if m and m.progress and m.progress.label then return m.progress.label end   -- 22.2 현재 단계 라벨
  return A.N("생각하는 중")
end

-- 끝난 단계 표시 목록 (22.2): 백엔드 steps 는 끝난 단계를 시간 순으로 주고(연속 같은 라벨은 백엔드가 이미 거른다) 이력은 그대로 둔다.
-- 예외 하나: 마지막 끝난 단계가 지금 보이는 제목과 같을 때만 그 한 개를 뺀다. 그 경우는 제목이 이미 그 단계를 말하고 있어
-- (직전 단계가 같은 라벨로 다시 시작) 진행 중인 단계가 체크 완료로도 보이기 때문이다. 앞선 같은 라벨(도구 두 번 호출, 중간 추론 구간)은 남는다.
function A.DoneSteps(m)
  local out = {}
  for _, st in ipairs(m and m.steps or {}) do out[#out+1] = st end
  if #out > 0 and out[#out] == A.PendingHead(m) then out[#out] = nil end
  return out
end

-- sizing=true: 폭·높이 측정용 문자열. 점은 항상 최대(3개), 초는 자릿수만 같은 '0'으로 둬서 0.4초마다 바뀌는 점과 초 때문에 폭이 흔들리지 않게 한다.
-- timeOwnLine=true: 제목 줄이 폭에 안 들어가면 '초' 시간 문구를 통째로 다음 줄로 보내 '11' 과 '초' 사이에서 끊기지 않게 한다(한글은 글자 사이에서도 끊긴다).
function A.PendingText(m, sizing, timeOwnLine)
  local t0 = (m and m.t0) or A.Now()
  local el = math.max(0, A.Now() - t0)
  local dots = sizing and "..." or string.rep(".", (math.floor(el / 0.4 + 0.001) % 3) + 1)
  local head = L(A.PendingHead(m))   -- 기본 제목만 번역 표에 있다(서비스가 보낸 단계 라벨은 그대로)
  local secs = tostring(math.floor(el))
  if sizing then secs = string.rep("0", #secs) end
  local s = head .. dots .. (timeOwnLine and "\n" or "  ") .. L("%s초", secs)
  -- 25.4: 멈춤 후보(stall) / 하트비트 끊김은 주황으로 강조 (이 말풍선의 질의일 때만)
  if m and S.q and S.q.pendingId == m.id and type(A.QueryStageText) == "function" then
    local st, hot = A.QueryStageText(S.q)
    if st and hot then
      if sizing then st = string.gsub(st, "%d", "0") end   -- 멈춤 줄의 초가 매초 바뀌어도 측정 문자열은 자릿수만
      s = s .. "\n|c" .. T.Esc(T.SEMANTIC.text.stall) .. st .. "|r"
    end
  end
  for _, st in ipairs(A.DoneSteps(m)) do s = s .. "\n" .. A.CHECK_ICON .. " " .. st end   -- 끝난 단계 (텍스처 체크)
  if m and m.facts then
    for _, f in ipairs(m.facts) do
      local src = (A.FACT_SRC[f.src or ""] and L(A.FACT_SRC[f.src or ""])) or (f.src and L("자료: %s", f.src)) or nil
      s = s .. "\n|c" .. T.Esc(T.SEMANTIC.text.gray) .. L("확인됨") .. "|r " .. A.RenderTokens(f.text, m.factrefs) .. (src and (" |c" .. T.Esc(T.SEMANTIC.text.gray) .. "(" .. src .. ")|r") or "")
    end
  end
  if S.q and (S.q.rpcCalls or 0) > 0 then
    local n = tostring(S.q.rpcCalls)
    if sizing then n = string.rep("0", #n) end   -- 호출 건수 숫자도 자릿수만 (건수가 바뀔 때마다 재배치하지 않는다)
    s = s .. " · " .. L("게임 API 호출 중 (%s건)", n)
  end
  return s
end

-- 게임 API 호출 진행 (18.5): 상태 줄과 조회 중 말풍선
function A.OnRpcProgress()
  local n = S.q and S.q.rpcCalls or A.rpcCount or 0
  A.Notice(L("게임 API 호출 중 (%s건)", n))
  A.UpdatePending()
end

-- 조회 중 말풍선 글자만 갱신. 폭·줄 수에 영향을 주는 것(초·호출 건수의 자릿수, 단계·사실 목록, 멈춤 줄 유무)이 바뀐 때만 다시 배치한다.
-- 점 개수는 측정 문자열이 최대 3개로 고정이라 배치와 무관하다. 맨 아래를 보고 있었으면 재배치 뒤에도 맨 아래를 따라간다(A.OnChatRefsChanged 와 같다).
function A.UpdatePending()
  local relayout = false
  for _, m in ipairs(A.chat) do
    if m.role == "pending" then
      local b = U.bubbles[m.id]
      if b then
        call(b.body, "SetText", A.PendingText(m, false, b.timeOwnLine))
        if A.PendingText(m, true, b.timeOwnLine) ~= b.sizedText then relayout = true end
      end
    end
  end
  if relayout then
    local wasBottom = A.AtBottom()
    A.LayoutChat()
    if wasBottom then A.ScrollToBottom() end
  end
end

-- 말풍선 하나와 아바타·참조 칩·링크를 host.content 의 (x, y) 에 놓는다. 메인 창 배치(A.LayoutChat)와 답변 팝업이 같이 쓴다.
local function placeBubble(b, host, x, y, bw, bh)
  local content = host.content
  call(b.frame, "ClearAllPoints")
  call(b.frame, "SetPoint", "TOPLEFT", content, "TOPLEFT", x, -y)
  call(b.frame, "SetSize", bw, bh)
  show(b.frame, true)
  if b.avatar then
    call(b.avatar, "ClearAllPoints")
    call(b.avatar, "SetPoint", "TOPLEFT", content, "TOPLEFT", 8, -y)
    show(b.avatar, true)
  end
  if b.chips then
    for i, c in ipairs(b.chips) do
      call(c, "ClearAllPoints")
      call(c, "SetPoint", "TOPLEFT", content, "TOPLEFT", x + (i - 1) * (CHIP + 4), -(y + bh + 4))
      show(c, true)
    end
  end
  if b.link then
    call(b.link, "ClearAllPoints")
    local chipsH = (b.chips and #b.chips > 0) and (CHIP + 6) or 0   -- 칩 줄 아래에 링크
    call(b.link, "SetPoint", "TOPLEFT", content, "TOPLEFT", x + 4, -(y + bh + 2 + chipsH))
    show(b.link, true)
  end
end

-- 답변 팝업(UI/Popup.lua)이 메인 창과 같은 말풍선을 만들고 재고 놓도록 내놓는 도구 모음
A.BubbleKit = { create = createBubble, measure = measureBubble, destroy = destroyBubble, place = placeBubble, GAP = GAP, AVATAR = AVATAR }

function A.LayoutChat()
  if not U.content then return end
  local cw, ch = U.chatW or 0, U.chatH or 0
  local cwb = cw - A.SB_RESERVE   -- 오른쪽 스크롤바 자리는 말풍선이 쓰지 않는다
  local maxW = math.floor((cwb - AVATAR - 16) * 0.78)
  -- 생성/정리
  local alive = {}
  for _, m in ipairs(A.chat) do
    local b = U.bubbles[m.id]
    if b and b.role ~= m.role then destroyBubble(b); b = nil end
    if not b then b = createBubble(m); U.bubbles[m.id] = b end
    alive[m.id] = true
  end
  for id, b in pairs(U.bubbles) do
    -- 다른 대화의 메시지면 숨겨 두었다가 그 대화로 돌아올 때 다시 쓴다(24.4). 지워진 메시지만 버린다.
    if not alive[id] then
      destroyBubble(b)
      if not (A.msgTid and A.msgTid[id]) then U.bubbles[id] = nil end
    end
  end
  -- 배치
  local y = GAP
  local redo = false
  U.layout = {}
  for _, m in ipairs(A.chat) do
    local b = U.bubbles[m.id]
    if b and b.frame then
      if m.role == "pending" then A.SyncProgressChips(b, m) end
      local bw, bh, lh, r = measureBubble(b, m, maxW)
      redo = redo or r
      local x
      if m.role == "user" then x = cwb - bw - 8 else x = 8 + AVATAR + 6 end
      placeBubble(b, U, x, y, bw, bh)
      U.layout[#U.layout+1] = { id = m.id, role = m.role, x = x, y = y, w = bw, h = bh + lh }
      y = y + bh + lh + GAP
    end
  end
  U.contentH = y
  call(U.content, "SetSize", cw, math.max(y, ch))
  U.maxScroll = math.max(0, y - ch)
  if U.scrollPos > U.maxScroll then A.ScrollTo(U.maxScroll) end
  A.UpdateScrollBar()
  A.GhostSweep()   -- 고스트 중 새로 생긴 프레임도 마우스를 끈다
  -- GetStringHeight 가 아직 0 이면 다음 프레임에 재측정 (최대 3회)
  if redo and (U.remeasure or 0) < 3 then
    U.remeasure = (U.remeasure or 0) + 1
    A.After(0, function() A.LayoutChat() end)
  elseif not redo then
    U.remeasure = 0
  end
end

