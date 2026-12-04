-- WowfAsk UI/Refs: 참조 칩, 본문 링크, 툴팁, 퀘스트 상태·지도 바로가기. 공용 도구(call, makeFrame, 색 표 등)는 UI/Kit.lua 가 A.ui.kit 으로 내놓는다.
local A = WowfAsk
local U = A.ui
local K = U.kit
local call, makeText, makeFrame, backdrop, show, FONT_SMALL, C, CHIP = K.call, K.makeText, K.makeFrame, K.backdrop, K.show, K.FONT_SMALL, K.C, K.CHIP

-- 참조 칩 (24x24 아이콘 버튼 + 툴팁, 13.3)
function A.MakeRefChip(r)
  local c = makeFrame("Button", nil, U.content, { "BackdropTemplate" })
  if not c then return nil end
  c.waRef = r
  call(c, "SetSize", CHIP, CHIP)
  backdrop(c, { 0.1, 0.1, 0.12, 1 }, C.botBorder)
  local ok, tex = call(c, "CreateTexture", nil, "ARTWORK")
  if ok and tex then
    call(tex, "SetPoint", "TOPLEFT", c, "TOPLEFT", 2, -2)
    call(tex, "SetSize", CHIP - 4, CHIP - 4)
    c.waTex = tex
  end
  -- 아이콘을 못 얻었을 때 자리 유지용 종류 글자 (기/템/퀘)
  c.waLetter = makeText(c, FONT_SMALL, C.dim)
  call(c.waLetter, "SetPoint", "CENTER", c, "CENTER", 0, 0)
  if r.k == "i" and r.eq then   -- 장비: 아이콘 아래쪽에 작은 '착용' 글자
    c.waEq = makeText(c, 9, C.text)
    call(c.waEq, "SetPoint", "BOTTOM", c, "BOTTOM", 0, 1)
    call(c.waEq, "SetText", "착용")
  end
  A.UpdateRefChip(c)
  -- 왼쪽 = 기본 동작(퀘스트 보기 등), 오른쪽 또는 Shift+왼쪽 = 지도 (좌표가 있는 퀘스트)
  call(c, "RegisterForClicks", "LeftButtonUp", "RightButtonUp")
  call(c, "SetScript", "OnClick", function(_, button) A.OnRefActivate(r, button) end)
  call(c, "SetScript", "OnEnter", function(self) A.ShowRefTooltip(self, r) end)
  call(c, "SetScript", "OnLeave", function() call(A.G("GameTooltip"), "Hide") end)
  return c
end

-- 칩 아이콘 갱신 (늦게 도착한 아이콘 반영)
function A.UpdateRefChip(c)
  local r = c.waRef
  if not r then return end
  local icon = A.RefIcon(r)
  if icon then
    local ok, res = call(c.waTex, "SetTexture", icon)
    if ok and res == false then   -- 텍스처가 없으면(클라이언트가 false 반환) 폴백 아이콘
      icon = A.UNKNOWN_ICON
      call(c.waTex, "SetTexture", icon)
    end
    local tint = (r.k == "q") and select(2, A.QuestIconInfo(r.id)) or nil
    call(c.waTex, "SetVertexColor", tint and tint[1] or 1, tint and tint[2] or 1, tint and tint[3] or 1, 1)   -- 완료 퀘스트 초록
    show(c.waTex, true)
    call(c.waLetter, "SetText", "")   -- 종류별 아이콘이 서로 달라 글자 겹침은 쓰지 않는다
  else
    show(c.waTex, false)
    call(c.waLetter, "SetText", A.KIND_LETTER[r.k] or "?")
  end
  c.waIcon = icon
end

-- 본문 하이퍼링크 "wfa:<k>:<id>" -> ref (그 답의 refs 에서 찾고, 없으면 종류/ID 만)
function A.LinkRef(m, link)
  if type(link) ~= "string" or not A.Pub(link) then return nil end
  local k, id = string.match(link, "^wfa:([siqgm]):(%d+)$")
  if not k then return nil end
  id = tonumber(id)
  for _, r in ipairs((m and (m.refs or m.factrefs)) or {}) do if r.k == k and r.id == id then return r end end
  return { k = k, id = id }
end

function A.OnBodyLink(m, link, button)
  local r = A.LinkRef(m, link)
  if not r then return end
  if button and button ~= "LeftButton" and button ~= "RightButton" then return end
  A.OnRefActivate(r, button or "LeftButton")
end

local function shiftDown()
  local ok, v = A.CallG("IsShiftKeyDown")
  return ok and v == true
end

-- 칩/본문 링크 공통: 퀘스트에 좌표가 있으면 오른쪽 또는 Shift+왼쪽 = 지도, 그 밖은 기본 동작
function A.OnRefActivate(r, button)
  if r.k == "q" and r.map and r.x and r.y and (button == "RightButton" or shiftDown()) then
    if A.InCombat() then A.Notice("전투 중에는 사용할 수 없습니다"); return end
    return A.MapToRef(r)
  end
  if button == "RightButton" then return end
  A.OnRefChipClick(r)
end

-- 퀘스트 목표 위치 줄: "목표 위치: 지역 (x, y) · 출처"
function A.QuestTargetLine(r)
  if not (r.map and r.x and r.y) then return nil end
  local zone = A.MapName(r.map) or (r.zone and tostring(r.zone)) or ("지도 " .. r.map)
  local line = "목표 위치: " .. zone .. " (" .. string.format("%.1f", r.x) .. ", " .. string.format("%.1f", r.y) .. ")"
  if r.loc == "game" then line = line .. " · 출처: 게임 클라이언트"
  elseif r.loc == "local" and A.localSha7 then line = line .. " · 자료: QuestieDB@" .. A.localSha7
  elseif r.loc == "wowdb" then line = line .. " · 출처: wowdb" end
  return line
end

function A.OnBodyLinkEnter(owner, m, link)
  local r = A.LinkRef(m, link)
  if r then A.ShowRefTooltip(owner, r) end
end

-- 퀘스트 시작 NPC (로컬 DB q[id] = {name_ko, level, min_level, starter_kind, starter_id, ...}, kind 1 = NPC)
function A.QuestStarterRef(qid)
  local D = A.LocalDB and A.LocalDB()
  local row = D and type(D.q) == "table" and D.q[qid]
  if type(row) ~= "table" or row[4] ~= 1 or type(row[5]) ~= "number" then return nil end
  return { k = "g", id = math.floor(row[5]) }
end

function A.ShowRefTooltip(owner, r)
  local tt = A.G("GameTooltip")
  if not tt then return end
  call(tt, "SetOwner", owner, "ANCHOR_RIGHT")
  A.renderLocalHit = false
  -- 툴팁 머리: 칩·본문과 같은 종류별 아이콘
  local function head(text)
    local ic = (r.k == "q") and (A.QuestIconInfo(r.id)) or A.KindIcon(r)
    return ic and (A.InlineIcon(r, ic) .. text) or text
  end
  if r.k == "m" then
    local xy = (r.x and r.y) and (" (" .. string.format("%.1f", r.x) .. ", " .. string.format("%.1f", r.y) .. ")") or ""
    call(tt, "SetText", head((A.RefName(r) or "지도 지점") .. xy), 0.31, 0.85, 0.78)
    local zone = A.MapName(r.map)
    if zone then call(tt, "AddLine", zone, 1, 1, 1) end
    call(tt, "AddLine", "클릭: 지도에 표시", 0.5, 0.8, 1)
  elseif r.k == "g" then
    call(tt, "SetText", head(A.RefName(r) or ("NPC " .. r.id)), A.NpcTipTitleColor(r))
    -- 직책, 레벨·등급, 소속 던전, 위치: A.NPC_TIP_ROWS (필드가 없으면 그 줄은 없다). 한 줄이 실패해도 나머지는 보인다.
    for _, row in ipairs(A.NPC_TIP_ROWS) do
      local okr, text, cr, cg, cb = pcall(row, r)
      if okr and type(text) == "string" and text ~= "" then call(tt, "AddLine", text, cr or 1, cg or 1, cb or 1) end
    end
    -- 지도 클릭 안내는 지도 좌표(또는 지도)가 있을 때만: 좌표가 없는 던전 보스에는 약속하지 않는다
    local mapId, cx, cy = A.RefCoords(r)
    if mapId or (cx and cy) then
      if A.Caps().wp or A.Caps().owm then call(tt, "AddLine", "클릭하면 지도에 표시합니다", 0.5, 0.8, 1)
      else call(tt, "AddLine", "이 클라이언트에서는 좌표만 표시합니다", 0.7, 0.7, 0.7) end
    end
  elseif r.k == "s" then
    call(tt, "SetSpellByID", r.id)
  elseif r.k == "i" then
    -- 장비: 슬롯의 실제 아이템이 같으면 SetInventoryItem(마부·보석·내구도·세트 포함), 다르면 ID 툴팁으로 폴백
    local shown = false
    if r.eq and r.slot then
      local okI, cur = A.CallG("GetInventoryItemID", "player", r.slot)
      if okI and cur == r.id then
        shown = call(tt, "SetInventoryItem", "player", r.slot) and true or false
        if shown then call(tt, "AddLine", "착용 중", 0.4, 1, 0.4) end
      end
    end
    if not shown then
      local ok = call(tt, "SetItemByID", r.id)
      if not ok then call(tt, "SetHyperlink", "item:" .. r.id) end
      if r.bag then call(tt, "AddLine", "가방에 있음", 0.8, 0.8, 0.8) end
      -- Shift: 기본 UI 의 장비 비교(있을 때만)
      local okS, sh = A.CallG("IsShiftKeyDown")
      if okS and sh == true and type(A.G("GameTooltip_ShowCompareItem")) == "function" then
        A.CallG("GameTooltip_ShowCompareItem", tt)
      end
    end
  else
    local name = A.RefName(r) or ("퀘스트 " .. r.id)
    local src = A.QuestLogId(r.id)               -- 로그에 있는 쪽 퀘스트 (자신 또는 택일)
    local inLog = src ~= nil
    local doneId = (not inLog) and A.QuestDoneId(r.id) or nil
    local done = doneId ~= nil
    local function altLine(prefix, id, r, g, b)     -- 택일 퀘스트가 기준일 때 어느 퀘스트인지 밝힘
      local an = A.RefName({ k = "q", id = id }) or ("퀘스트 " .. id)
      call(tt, "AddLine", prefix .. an .. " (같은 목표의 택일 퀘스트)", r, g, b)
    end
    call(tt, "SetText", head(name .. (inLog and "" or (done and " (완료)" or " (진행 중 아님)"))), 1, 0.82, 0)
    if done then call(tt, "AddLine", "완료한 퀘스트", 0.4, 1, 0.4) end
    if done and doneId ~= r.id then altLine("완료: ", doneId, 0.4, 1, 0.4) end
    if r.lv then
      call(tt, "AddLine", "레벨 " .. r.lv .. (r.min and (" (최소 레벨 " .. r.min .. ")") or ""), 1, 1, 1)
    end
    if inLog then
      if src ~= r.id then altLine("진행 중: ", src, 1, 0.82, 0) end
      local qp = A.QuestProgress(src)
      if qp then
        call(tt, "AddLine", qp.status, qp.sr, qp.sg, qp.sb)
        for _, o in ipairs(qp.lines) do
          if o.done then call(tt, "AddLine", o.text, 0.4, 1, 0.4, true)
          else call(tt, "AddLine", o.text, 0.85, 0.85, 0.85, true) end
        end
      end
    end
    local target = A.QuestTargetLine(r)
    if target then call(tt, "AddLine", target, 1, 1, 1) end
    if inLog then
      call(tt, "AddLine", "클릭: 퀘스트 보기 (로그 열기 + 추적)", 0.5, 0.8, 1)
      if target then call(tt, "AddLine", "오른쪽 클릭 또는 Shift+클릭: 목표 위치를 지도에 표시", 0.5, 0.8, 1) end
    elseif target then
      call(tt, "AddLine", "클릭: 목표 위치를 지도에 표시", 0.5, 0.8, 1)
    else
      local st = A.QuestStarterRef(r.id)
      local where = st and A.RefPlace(st)
      if st then
        call(tt, "AddLine", "시작: " .. (A.RefName(st) or ("NPC " .. st.id)) .. (where and (" (" .. where .. ")") or ""), 1, 1, 1)
        if where then call(tt, "AddLine", "클릭: 시작 위치를 지도에 표시", 0.5, 0.8, 1) end
      end
    end
  end
  if r.k == "s" or r.k == "i" then A.RefName(r) end   -- 로컬 해석 여부 판단용
  if A.renderLocalHit and A.LocalSource() then
    call(tt, "AddLine", A.LocalSource(), 0.6, 0.6, 0.6)   -- 출처 (19.4)

  end
  call(tt, "Show")
end

-- 완료한 퀘스트인가 (서버 완료 플래그, 팝업 불필요)
local function flaggedDone(id)
  local ok, v = A.CallP("C_QuestLog.IsQuestFlaggedCompleted", id)
  return ok and v == true
end

-- 택일(상호 배타) 퀘스트 중 같은 목표인 것들: 로컬 DB q[id][8] = { 상대 id, ... } (Questie exclusiveTo 를 대칭화해 걸러낸 표, docs/14).
-- 한쪽이 로그에 있으면 다른 쪽은 받을 수 없으므로, 칩 상태는 로그에 있는 쪽을 기준으로 보인다 (Questie 와 같은 판정). 자료가 없으면 nil.
function A.QuestAlts(id)
  local D = A.LocalDB and A.LocalDB()
  local row = D and type(D.q) == "table" and D.q[id]
  local alts = type(row) == "table" and row[8]
  if type(alts) ~= "table" then return nil end
  return alts
end

-- 퀘스트 로그에 있는 퀘스트 ID: 자기 자신이 먼저, 없으면 택일 퀘스트 중 로그에 있는 것. 없으면 nil.
function A.QuestLogId(id)
  if A.QuestInLogOwn(id) then return id end
  for _, alt in ipairs(A.QuestAlts(id) or {}) do
    if type(alt) == "number" and A.QuestInLogOwn(alt) then return alt end
  end
  return nil
end

-- 완료한 퀘스트 ID: 자기 자신이 먼저, 없으면 택일 퀘스트 중 완료한 것. 없으면 nil.
function A.QuestDoneId(id)
  if flaggedDone(id) then return id end
  for _, alt in ipairs(A.QuestAlts(id) or {}) do
    if type(alt) == "number" and flaggedDone(alt) then return alt end
  end
  return nil
end

function A.QuestDone(id) return A.QuestDoneId(id) ~= nil end

-- 진행 중 퀘스트의 상태와 목표 진행도 (툴팁용, 퀘스트 하나만 조회). 읽을 수 없으면 nil (기존 툴팁 유지).
-- 반환: { status = "진행 중"|"완료 (제출 가능)"|"실패", sr, sg, sb, lines = { {text=, done=} ... } }
A.QUEST_TIP_MAX = 8
local function qIdx(id)
  local ok, idx = A.CallP("C_QuestLog.GetLogIndexForQuestID", id)
  if not (ok and type(idx) == "number" and idx > 0) then ok, idx = A.CallG("GetQuestLogIndexByID", id) end
  if ok and type(idx) == "number" and idx > 0 then return idx end
end
function A.QuestProgress(id)
  local objs
  local ok, list = A.CallP("C_QuestLog.GetQuestObjectives", id)
  if ok and type(list) == "table" then
    objs = {}
    for i = 1, #list do
      local o = list[i]
      if type(o) == "table" then
        local t = A.Field(o, "text")
        local f, n = A.Field(o, "numFulfilled"), A.Field(o, "numRequired")
        local fin = A.Field(o, "finished")
        t = type(t) == "string" and t or ""
        if t ~= "" and not t:find("%d+%s*/%s*%d+") and not t:find("%d+%%") and type(f) == "number" and type(n) == "number" and n > 1 then
          t = t .. ": " .. f .. "/" .. n
        elseif t == "" and type(f) == "number" and type(n) == "number" and n > 0 then
          t = f .. "/" .. n
        end
        if t ~= "" then objs[#objs+1] = { text = t, done = (fin == true or fin == 1) } end
      end
    end
  else
    -- 구버전 폴백: 퀘스트 로그 인덱스 + GetNumQuestLeaderBoards / GetQuestLogLeaderBoard
    local idx = qIdx(id)
    local okn, n = A.CallG("GetNumQuestLeaderBoards", idx)
    if idx and okn and type(n) == "number" then
      objs = {}
      for i = 1, math.min(n, 30) do
        local okb, desc, _, fin = A.CallG("GetQuestLogLeaderBoard", i, idx)
        if okb and type(desc) == "string" and desc ~= "" then objs[#objs+1] = { text = desc, done = (fin == true or fin == 1) } end
      end
    end
  end
  local okc, comp = A.CallP("C_QuestLog.IsComplete", id)
  local okf, failed = A.CallP("C_QuestLog.IsFailed", id)
  if not okc and not okf then
    local idx = qIdx(id)
    local okt, _, _, _, _, _, c = A.CallG("GetQuestLogTitle", idx)
    if idx and okt then comp = (c == 1); failed = (c == -1); okc = true end
  end
  if not objs and not okc and not okf then return nil end
  objs = objs or {}
  local all = #objs > 0
  for _, o in ipairs(objs) do if not o.done then all = false end end
  local status, r, g, b = "진행 중", 1, 0.82, 0
  if failed == true then status, r, g, b = "실패", 1, 0.3, 0.3
  elseif comp == true or (okc == false and okf == false and all) then status, r, g, b = "완료 (제출 가능)", 0.4, 1, 0.4 end
  local max = A.QUEST_TIP_MAX
  local lines = {}
  if #objs <= max then lines = objs
  else
    for i = 1, max - 1 do lines[i] = objs[i] end
    lines[max] = { text = "… 외 " .. (#objs - (max - 1)) .. "개", done = false }
  end
  return { status = status, sr = r, sg = g, sb = b, lines = lines }
end

-- 이 퀘스트 자체가 로그에 있는가 (택일 퀘스트는 보지 않음)
function A.QuestInLogOwn(id)
  local ok, idx = A.CallP("C_QuestLog.GetLogIndexForQuestID", id)
  if ok and type(idx) == "number" and idx > 0 then return true end
  local ids = A.DB().questIds
  if type(ids) == "table" then for _, q in ipairs(ids) do if q == id then return true end end end
  return false
end

-- 칩의 퀘스트(또는 같은 목표의 택일 퀘스트)가 로그에 있는가
function A.QuestInLog(id) return A.QuestLogId(id) ~= nil end

-- 참조 칩 클릭 (하드웨어 이벤트, 비전투일 때만). 월드맵은 사용자 클릭 때만 연다(자동 호출 금지).
-- 퀘스트 보기 (로그에 있는 퀘스트): 퀘스트 로그(지도 퀘스트 상세) 열기 + 추적. 비전투·사용자 클릭 때만.
-- QuestMapFrame_OpenToQuestDetails 는 블리자드 UI 함수라 애드온이 부르면 지도 프레임 오염(taint) 위험이 있다.
-- 그래서 전투 중에는 부르지 않고(보호 동작이 섞이는 상황 회피) pcall 로만 부른다. 없으면 SetSuperTrackedQuestID 폴백.
function A.OpenQuestView(r)
  local name = A.RefName(r) or tostring(r.id)
  local caps = A.Caps()
  local opened = false
  if caps.ql then
    local ok = A.CallG("QuestMapFrame_OpenToQuestDetails", r.id)
    opened = ok and true or false
  end
  local tracked = false
  if caps.sq then tracked = A.CallP("C_SuperTrack.SetSuperTrackedQuestID", r.id) and true or false end
  -- 표준 동작 뒤의 연동: 갓존슨이 활성이면 아무것도 안 하고(훅이 따라감), 아니면 Questie 가 따라오도록 추적 목록에 추가
  local used, already = A.Integrations.TrackQuest(r.id)
  local tail = used and (" · " .. table.concat(used, ", ") .. (already and " 추적 중" or " 추적 연동")) or ""
  if opened then A.Notice("퀘스트 보기: " .. name .. tail)
  elseif tracked then A.Notice("퀘스트를 추적합니다: " .. name .. tail)
  else A.Notice("이 클라이언트에서는 퀘스트를 열 수 없습니다: " .. name .. tail) end
end

function A.OnRefChipClick(r)
  if r.k ~= "g" and r.k ~= "q" and r.k ~= "m" then return end   -- 기술/아이템은 툴팁(마우스 올림)만
  if A.InCombat() then A.Notice("전투 중에는 사용할 수 없습니다"); return end
  if r.k == "q" then
    local src = A.QuestLogId(r.id)
    if src then return A.OpenQuestView(src == r.id and r or { k = "q", id = src }) end
    if r.map and r.x and r.y then return A.MapToRef(r) end   -- 진행 중 아님 + 목표 좌표: 지도
    local st = A.QuestStarterRef(r.id)
    if st and A.RefCoords(st) then return A.OnRefChipClick(st) end   -- 진행 중 아님: 시작 NPC 위치로 지도 바로가기
    A.Notice((A.QuestDone(r.id) and "완료한 퀘스트입니다: " or "진행 중이 아닌 퀘스트입니다: ") .. (A.RefName(r) or r.id))
    return
  end
  return A.MapToRef(r)
end

-- 지도 바로가기 (NPC, 좌표가 있는 퀘스트 공통): 웨이포인트 -> (OpenWorldMap) -> 외부 애드온 연동(갓존슨 등) -> 안내
-- 표준 동작이 항상 먼저다. 연동은 그 뒤에 덧붙고 실패해도 표준 결과를 바꾸지 않는다 (Core/Integrations.lua).
function A.MapToRef(r)
  local where = A.RefPlace(r) or ""
  local caps = A.Caps()
  local map, x, y = A.RefCoords(r)   -- refs 에 좌표가 없으면 로컬 n[id] (19.4)
  if where == "" and not map then   -- 위치를 전혀 모르는 NPC(좌표 없는 던전 보스 등): 빈 지도 안내를 내지 않는다
    A.Notice("위치 정보가 없습니다: " .. (A.RefName(r) or tostring(r.id)))
    return
  end
  local msg
  local ent = r.loc == "entrance" and "던전 입구" or nil   -- 좌표가 보스 자리가 아니라 던전 입구(계약 33절)면 상태 줄에서도 입구라고 밝힌다
  if caps.wp and map and x and y then
    local okp, point = A.CallP("UiMapPoint.CreateFromCoordinates", map, x / 100, y / 100)
    if okp and point ~= nil then
      local okw = A.CallP("C_Map.SetUserWaypoint", point)
      if okw then
        A.CallP("C_SuperTrack.SetSuperTrackedUserWaypoint", true)
        msg = (ent and "던전 입구를 지도에 표시했습니다: " or "지도에 표시했습니다: ") .. where
      end
    end
  end
  if not msg and caps.owm and map then
    local oko = A.CallG("OpenWorldMap", map)
    if oko then msg = (ent and "던전 입구 지도를 열었습니다: " or "지도를 열었습니다: ") .. where end
  end
  local used = (map and x and y) and A.Integrations.NavigateMap(map, x, y, A.RefName(r)) or nil
  local tail = used and (" · " .. table.concat(used, ", ") .. " 길안내 연동") or ""
  if msg then A.Notice(msg .. tail); return end
  A.Print(where)
  A.Notice((ent and "던전 입구 좌표만 표시합니다: " or "좌표만 표시합니다: ") .. where .. tail)
end

-- 비동기 이름 도착: 다시 그린다(맨 아래였으면 유지)
function A.OnChatRefsChanged()
  if not U.frame then return end
  local wasBottom = A.AtBottom()
  for _, b in pairs(U.bubbles) do
    for _, c in ipairs(b.chips or {}) do A.UpdateRefChip(c) end
  end
  A.Layout()
  if wasBottom then A.ScrollToBottom() end
end

