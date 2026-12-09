-- WowAsk UI/SelectMenu: 사용량 줄의 이름 글을 눌러 여는 구독·모델 선택 팝업 (계약 11 의 47절, 설계 docs/36i 5절).
-- 왼쪽 열 = 연결이 확인된 구독(사용량 퍼센트), 오른쪽 열 = 활성 구독의 모델 단계(해석된 모델 이름). 누르면 서비스에 SEL set 을 보내고, 응답이 오면 새 선택을 보인다.
-- 로그인·안내(고지) 확인·차단·추론 깊이는 여기서 하지 않는다(서비스 창의 일). 블리자드 드롭다운/메뉴 API 를 쓰지 않는 자체 프레임이다(QuestPicker 와 같은 방식).
-- 이 파일은 TOC 에 새로 추가된 파일이라 /reload 만으로는 로드되지 않는다(클라이언트 재시작). 없으면 창은 그대로 만들어지고 트리거만 빠진다(UI/Window.lua usageCall).
local _, A = ...
local S = A.state
local U = A.ui
local K = U.kit
local L = A.L
local call, makeText, makeFrame, backdrop, show = K.call, K.makeText, K.makeFrame, K.backdrop, K.show
local FONT_SMALL, WHITE, SHIELD_TOP, PAD, Y_USAGE, ROW_USAGE, C = K.FONT_SMALL, K.WHITE, K.SHIELD_TOP, K.PAD, K.Y_USAGE, K.ROW_USAGE, K.C

A.SEL_ARROW = "▼"                 -- 트리거 표시. 게임 글꼴에 없으면 "v" 로 바꾼다 [미검증: 1.60.1 글꼴]
local ARROW_W = 14                -- 화살표 칸 폭(글 오른쪽에 붙는다)
local POP_W, LEFT_W, ROW_H, TITLE_H, HEAD_H, MSG_H, FOOT_H, POP_PAD = 380, 170, 22, 26, 18, 16, 32, 6
local PCT_W, DOT = 64, 6
local SPECIAL_MAIN = A.GName("Frame")
local SPECIAL_SELF = A.GName("SelectMenu")

local TIER_LABEL = { default = A.N("기본 모델"), light = A.N("라이트"), medium = A.N("미디엄"), high = A.N("하이") }
local FOOT_DEFAULT = A.N("다른 구독의 연결은 서비스 창의 '모델 선택' 탭에서 합니다")

---------------------------------------------------------------------------
-- 보기 모델 (순수: 화면 요소 없음). 시험이 이 표로 상태별 문구와 켜짐 여부를 대조한다.
-- { title, stamp, banner = { msg, hint }, rows = { {id, name, active, enabled, right, rightKind, why, tip} }, tiers = { {id, label, model, active, enabled} },
--   foot, footKind, canPick, checking }
---------------------------------------------------------------------------
local function ago(epoch)
  return epoch and K.ago(epoch) or nil
end

local function remainText(sec)
  if type(A.UsageRemain) == "function" then return A.UsageRemain(sec) end
  return tostring(math.floor(sec / 60)) .. "m"
end

function A.SelMenuModel()
  local sel, stale, epoch = A.SelCurrent()
  local checking = A.SelPending() and (U.selFetching == true)
  local m = { rows = {}, tiers = {}, title = L("구독·모델 선택"), checking = checking, canPick = false }
  if checking then m.stamp = L("확인 중…")
  elseif stale and sel then m.stamp = L("확인 전")
  elseif epoch then m.stamp = L("%s 확인", ago(epoch)) end
  -- 보낼 수 있는가: 질문 중·슬롯 부족 등은 목록은 보이고 고르기만 꺼진다
  local can, why = A.SelCanSend("set")
  local blockWhy = (not can) and (why ~= "pending") and A.SelBlockWhy(why) or nil
  -- 배너: 응답 없음 / 연결된 구독 없음 / 애드온 업데이트 필요
  local dead = A.SelDead()
  if sel and sel.tooNew then
    m.banner = { msg = L("애드온을 업데이트해 주세요") }
  elseif (not sel and not checking) or dead then
    m.banner = { msg = L("와스크 서비스가 응답하지 않습니다"), hint = L("서비스가 실행 중인지, 최신으로 업데이트했는지 확인해 주세요") }
  elseif sel and not stale then
    if A.SelLinkedCount(sel) == 0 then
      if A.SelCheckingCount(sel) > 0 then   -- 서비스가 아직 확인하지 못했다: 로그아웃으로 단정하지 않는다
        m.banner = { msg = L("연결 상태를 확인하는 중입니다"), hint = L("잠시 뒤 다시 열어 주세요") }
      else
        m.banner = { msg = L("연결된 구독이 없습니다"), hint = L("서비스 창의 '모델 선택' 탭에서 로그인한 뒤 다시 열어 주세요") }
      end
    end
  end
  m.canPick = (sel ~= nil) and (not stale) and (not dead) and (not sel.tooNew) and (can == true)
  m.dim = (sel == nil) or stale or dead or checking
  local apply = U.selApplying
  local activeRow
  if sel then
    for _, r in ipairs(sel.routes) do
      local active = (r.id == sel.route)
      local row = { id = r.id, name = r.name, active = active, enabled = m.canPick and r.ok == true, why = r.why }
      if apply and apply.rt == r.id and apply.tr == nil then
        row.right, row.rightKind = L("적용 중…"), "dim"
      elseif r.lim then
        row.right, row.rightKind = L("한도 도달"), "danger"
        if r.lr then
          local sec = r.lr - A.Epoch()
          if sec > 0 then row.tip = L("한도 도달, %s 뒤 리셋", remainText(sec)) end
        end
      elseif r.pct then
        row.right, row.rightKind = string.format("%d%%", r.pct), r.level or "ok"
      else
        row.right, row.rightKind = "—", "dim"
      end
      if not r.ok and r.why then row.tip = A.SelWhyText(r.why) end
      m.rows[#m.rows + 1] = row
      if active then activeRow = r end
    end
    if activeRow then
      for _, t in ipairs(activeRow.tiers) do
        local isActive = (t.id == (sel.tier or activeRow.tier))
        local tr = { id = t.id, label = L(TIER_LABEL[t.id] or t.id), model = t.m, active = isActive, enabled = m.canPick and activeRow.ok == true }
        if apply and apply.rt == activeRow.id and apply.tr == t.id then tr.model, tr.applying = L("적용 중…"), true end
        m.tiers[#m.tiers + 1] = tr
      end
      m.routeId = activeRow.id
    end
  end
  -- 아래 안내 한 줄: 방금 한 일의 결과 > 고르기를 막는 이유 > 기본 안내
  local foot = U.selFoot
  if foot then m.foot, m.footKind = foot.text, foot.kind
  elseif blockWhy and sel and not m.banner then m.foot, m.footKind = A.SelWhyText(blockWhy), "dim"
  else m.foot, m.footKind = L(FOOT_DEFAULT), "dim" end
  return m
end

---------------------------------------------------------------------------
-- 고르기
---------------------------------------------------------------------------
local function setFoot(text, kind)
  U.selFoot = text and { text = text, kind = kind or "dim" } or nil
end

local function activeName(rec)
  if not rec then return nil end
  local row
  for _, r in ipairs(rec.routes) do if r.id == rec.route then row = r end end
  if not row then return nil end
  local model
  for _, t in ipairs(row.tiers) do if t.id == (rec.tier or row.tier) then model = t.m end end
  return row.name .. " / " .. (model or L(TIER_LABEL[rec.tier or row.tier or "default"] or "?"))
end

-- 구독(tid 없음: 그 구독의 기억된 단계로) 또는 단계(tid)를 고른다. 반환: 보냈는지
function A.SelPick(rid, tid)
  local sel, stale = A.SelCurrent()
  if not sel or stale or sel.tooNew then return false end
  local row
  for _, r in ipairs(sel.routes) do if r.id == rid then row = r end end
  if not row then return false end
  if not row.ok then setFoot(A.SelWhyText(row.why), "err"); A.RefreshSelectMenu(); return false end
  local tier = tid or row.tier or "default"
  if sel.route == rid and (sel.tier or row.tier) == tier then return false end     -- 이미 이 선택
  local ok, why = A.SelRequest("set", rid, tier, function(res)
    U.selApplying = nil
    if res.ok then
      setFoot(L("다음 질문부터 %s 을(를) 씁니다", activeName(res.rec) or ""), "ok")
    else
      setFoot(A.SelWhyText(res.why), "err")
    end
    A.RefreshSelectMenu()
  end)
  if not ok then
    setFoot(A.SelWhyText(A.SelBlockWhy(why)), "err")
    A.RefreshSelectMenu()
    return false
  end
  U.selApplying = { rt = rid, tr = tid }
  setFoot(nil)
  A.RefreshSelectMenu()
  return true
end

---------------------------------------------------------------------------
-- ESC(CloseSpecialWindows)는 UISpecialFrames 의 보이는 프레임을 전부 닫는다. 팝업이 열린 동안만 메인 창을 목록에서 빼서 ESC 한 번에 팝업만 닫는다
-- (QuestPicker 와 같은 방식). 닫히면 다음 프레임에 되돌리되, 다른 팝업(퀘스트 고르기)이 열려 있으면 되돌리지 않는다.
---------------------------------------------------------------------------
local function specialList()
  local t = A.G("UISpecialFrames")
  return type(t) == "table" and t or nil
end

local function specialRemove(name)
  local t = specialList()
  if not t then return end
  for i = #t, 1, -1 do
    if t[i] == name then pcall(table.remove, t, i) end
  end
end

local function specialAdd(name)
  local t = specialList()
  if not t then return end
  for i = 1, #t do if t[i] == name then return end end
  pcall(table.insert, t, name)
end

function A.SelectMenuOpen()
  local p = U.selPop
  if not p then return false end
  local ok, sh = call(p, "IsShown")
  return ok and sh == true
end

function A.CloseSelectMenu()
  if not U.selPop then return end
  call(U.selPop, "Hide")
  call(U.selCatch, "Hide")
end

---------------------------------------------------------------------------
-- 그리기
---------------------------------------------------------------------------
local function colorOf(kind)
  if kind == "danger" then return C.errBorder or { 0.85, 0.25, 0.25 } end
  if kind == "warn" then return C.warn or { 1, 0.82, 0.2 } end
  if kind == "ok" then return C.ok or { 0.4, 1, 0.4 } end
  if kind == "err" then return C.errBorder or { 0.85, 0.25, 0.25 } end
  if kind == "dim" then return C.dim or { 0.7, 0.7, 0.75 } end
  return C.text or { 1, 1, 1 }
end

local function paintText(fs, text, kind, alpha)
  call(fs, "SetText", text or "")
  local c = colorOf(kind or "text")
  call(fs, "SetTextColor", c[1], c[2], c[3])
  call(fs, "SetAlpha", alpha or 1)
end

local function newRow(list, i, x, w, left)
  if list[i] then return list[i] end
  local b = makeFrame("Button", nil, U.selPop, { "BackdropTemplate" })
  if not b then return nil end
  call(b, "SetSize", w, ROW_H)
  call(b, "SetBackdrop", { bgFile = WHITE })
  call(b, "SetBackdropColor", 0, 0, 0, 0)
  call(b, "EnableMouse", true)
  local r = { frame = b, x = x, w = w }
  local ok, t = call(b, "CreateTexture", nil, "ARTWORK")
  if ok and t then
    r.dot = t
    call(t, "SetTexture", WHITE)
    call(t, "SetSize", DOT, DOT)
    call(t, "SetPoint", "LEFT", b, "LEFT", 4, 0)
    call(t, "Hide")
  end
  if left then      -- 구독 행 앞의 공급사 아이콘(행 프레임의 그림 칸이라 마우스를 받지 않는다). 단계 행에는 없다
    local oki, ic = call(b, "CreateTexture", nil, "ARTWORK")
    if oki and ic then
      r.icon = ic
      call(ic, "SetSize", A.ICON_PX or 14, A.ICON_PX or 14)
      call(ic, "SetPoint", "LEFT", b, "LEFT", 4 + DOT + 4, 0)
      call(ic, "Hide")
    end
  end
  r.text = makeText(b, FONT_SMALL, "text")
  call(r.text, "SetWordWrap", false)
  call(r.text, "SetPoint", "LEFT", b, "LEFT", 4 + DOT + 4, 0)
  r.right = makeText(b, FONT_SMALL, "dim")
  call(r.right, "SetWordWrap", false)
  call(r.right, "SetPoint", "RIGHT", b, "RIGHT", -4, 0)
  call(r.right, "SetJustifyH", "RIGHT")
  call(b, "SetScript", "OnEnter", function(self)
    call(self, "SetBackdropColor", C.sel[1], C.sel[2], C.sel[3], C.sel[4] or 1)
    if r.item and r.item.tip then U.selHover = r.item.tip; A.RefreshSelectFoot() end
  end)
  call(b, "SetScript", "OnLeave", function(self)
    call(self, "SetBackdropColor", 0, 0, 0, 0)
    if U.selHover then U.selHover = nil; A.RefreshSelectFoot() end
  end)
  list[i] = r
  return r
end

local function paintRow(r, item, kind)
  if not item then show(r.frame, false); show(r.icon, false); r.item = nil; return end
  r.item = item
  show(r.frame, true)
  local alpha = item.enabled and 1 or 0.5
  if kind == "route" then
    paintText(r.text, item.name, "text", alpha)
    paintText(r.right, item.right, item.rightKind, alpha)
    -- 공급사 아이콘이 보이면 이름 글이 아이콘 폭만큼 밀리고 좁아진다(행 높이·클릭 영역은 그대로)
    local shown = type(A.PaintRouteIcon) == "function" and A.PaintRouteIcon(r.icon, item.id, alpha)
    local off = shown and ((A.ICON_PX or 14) + (A.ICON_GAP or 4)) or 0
    call(r.text, "ClearAllPoints")
    call(r.text, "SetPoint", "LEFT", r.frame, "LEFT", 4 + DOT + 4 + off, 0)
    call(r.text, "SetWidth", (item.w or (LEFT_W - 8 - DOT - PCT_W)) - off)
  else
    paintText(r.text, item.label, "text", alpha)
    paintText(r.right, item.model or "", item.applying and "dim" or "dim", alpha)
    call(r.text, "SetWidth", 62)
    call(r.right, "SetWidth", item.rw or 120)
  end
  if r.dot then
    local c = C.accent or { 1, 0.82, 0.2 }
    call(r.dot, "SetVertexColor", c[1], c[2], c[3], 1)
    show(r.dot, item.active == true)
  end
  r.kind = kind
end

local function placeRow(r, x, y, w)
  call(r.frame, "ClearAllPoints")
  call(r.frame, "SetPoint", "TOPLEFT", U.selPop, "TOPLEFT", x, -y)
  call(r.frame, "SetSize", w, ROW_H)
end

function A.RefreshSelectFoot()
  if not U.selFootText then return end
  local m = U.selModel
  if not m then return end
  local text, kind = m.foot, m.footKind
  if U.selHover and not U.selFoot then text, kind = U.selHover, "dim" end
  paintText(U.selFootText, text, kind)
end

-- 지금 값으로 팝업 전체를 다시 그린다(열려 있을 때만)
function A.RefreshSelectMenu()
  if not A.SelectMenuOpen() then return end
  -- 확인이 오래됐거나 복원본이면 보낼 수 있는 때 다시 묻는다(질문이 끝나면 이어서)
  if not A.SelFresh() and not A.SelPending() then
    local ok = A.SelRequest("get", nil, nil, function() U.selFetching = false; A.RefreshSelectMenu() end)
    if ok then U.selFetching = true end
  end
  local m = A.SelMenuModel()
  U.selModel = m
  local dimAll = m.dim and 0.55 or 1
  paintText(U.selTitle, m.title, "title")
  paintText(U.selStamp, m.stamp or "", "dim")
  -- 배너(최대 두 줄)
  local y = TITLE_H
  if m.banner then
    paintText(U.selMsg1, m.banner.msg, "text")
    paintText(U.selMsg2, m.banner.hint or "", "dim")
    call(U.selMsg1, "ClearAllPoints"); call(U.selMsg1, "SetPoint", "TOPLEFT", U.selPop, "TOPLEFT", POP_PAD + 2, -y)
    show(U.selMsg1, true)
    y = y + MSG_H
    if m.banner.hint then
      call(U.selMsg2, "ClearAllPoints"); call(U.selMsg2, "SetPoint", "TOPLEFT", U.selPop, "TOPLEFT", POP_PAD + 2, -y)
      y = y + MSG_H
    end
    show(U.selMsg2, m.banner.hint ~= nil)
    y = y + 4
  else
    call(U.selMsg1, "SetText", ""); call(U.selMsg2, "SetText", "")
    show(U.selMsg1, false); show(U.selMsg2, false)
  end
  -- 열 머리와 줄
  local n = math.max(#m.rows, #m.tiers)
  local hasRows = #m.rows > 0
  show(U.selHeadL, hasRows); show(U.selHeadR, #m.tiers > 0)
  if hasRows then
    paintText(U.selHeadL, L("구독"), "dim")
    paintText(U.selHeadR, L("모델 단계"), "dim")
    call(U.selHeadL, "ClearAllPoints"); call(U.selHeadL, "SetPoint", "TOPLEFT", U.selPop, "TOPLEFT", POP_PAD + 4, -y)
    call(U.selHeadR, "ClearAllPoints"); call(U.selHeadR, "SetPoint", "TOPLEFT", U.selPop, "TOPLEFT", LEFT_W + POP_PAD + 4, -y)
    y = y + HEAD_H
  end
  U.selRows, U.selTiers = U.selRows or {}, U.selTiers or {}
  local rightW = POP_W - LEFT_W - 2 * POP_PAD
  for i = 1, math.max(#m.rows, #U.selRows) do
    local item = m.rows[i]
    local r = newRow(U.selRows, i, POP_PAD, LEFT_W - POP_PAD, true)
    if r then
      if item then item.w = LEFT_W - POP_PAD - 8 - DOT - PCT_W end
      paintRow(r, item, "route")
      if item then placeRow(r, POP_PAD, y + (i - 1) * ROW_H, LEFT_W - POP_PAD) end
      call(r.frame, "SetScript", "OnClick", function()
        if r.item then
          if r.item.enabled then A.SelPick(r.item.id, nil)
          else
            local tip = r.item.tip or (U.selModel and U.selModel.foot)
            if tip then setFoot(tip, "err"); A.RefreshSelectMenu() end
          end
        end
      end)
      call(r.frame, "SetAlpha", dimAll)
    end
  end
  for i = 1, math.max(#m.tiers, #U.selTiers) do
    local item = m.tiers[i]
    local r = newRow(U.selTiers, i, LEFT_W + POP_PAD, rightW, false)
    if r then
      if item then item.rw = rightW - 4 - DOT - 4 - 62 - 8 end
      paintRow(r, item, "tier")
      if item then placeRow(r, LEFT_W + POP_PAD, y + (i - 1) * ROW_H, rightW) end
      call(r.frame, "SetScript", "OnClick", function()
        if r.item and r.item.enabled and m.routeId then A.SelPick(m.routeId, r.item.id)
        elseif r.item and not r.item.enabled and U.selModel and U.selModel.foot then A.RefreshSelectFoot() end
      end)
      call(r.frame, "SetAlpha", dimAll)
    end
  end
  y = y + n * ROW_H
  -- 아래 안내
  call(U.selFootText, "ClearAllPoints")
  call(U.selFootText, "SetPoint", "TOPLEFT", U.selPop, "TOPLEFT", POP_PAD + 2, -(y + 4))
  A.RefreshSelectFoot()
  U.selH = y + FOOT_H + POP_PAD
  call(U.selPop, "SetSize", POP_W, U.selH)
  A.RefreshSelectTrigger()
end

-- 팝업과 바깥 클릭 받이를 창 크기에 맞춘다(Layout 이 부른다)
function A.LayoutSelectMenu()
  local f = U.frame
  if not (f and U.selPop) then return end
  local w, h = U.w or A.WIN_W, U.h or A.WIN_H
  call(U.selCatch, "ClearAllPoints")
  call(U.selCatch, "SetPoint", "TOPLEFT", f, "TOPLEFT", 1, -SHIELD_TOP)
  call(U.selCatch, "SetSize", w - 2, h - SHIELD_TOP - 1)
  call(U.selPop, "ClearAllPoints")
  call(U.selPop, "SetPoint", "BOTTOMLEFT", f, "BOTTOMLEFT", PAD, Y_USAGE + ROW_USAGE + 2)   -- 사용량 줄 바로 위에서 위로 펼친다
  if A.SelectMenuOpen() then A.RefreshSelectMenu() end
end

local function build()
  if U.selPop then return U.selPop end
  local f = U.frame
  if not f then return nil end
  -- 바깥 클릭 받이: 창 전체(제목 줄 아래)를 덮는 투명 버튼. 누르면 팝업이 닫힌다(그 클릭은 아래로 가지 않는다)
  local catch = makeFrame("Button", A.GName("SelectMenuCatcher"), f, {}, "picker", 0)
  if not catch then return nil end
  U.selCatch = catch
  call(catch, "EnableMouse", true)
  call(catch, "EnableMouseWheel", true)
  call(catch, "SetScript", "OnMouseWheel", function() end)
  call(catch, "SetScript", "OnClick", function() A.CloseSelectMenu() end)
  call(catch, "Hide")
  local p = makeFrame("Frame", SPECIAL_SELF, f, { "BackdropTemplate" }, "picker", 1)
  if not p then return nil end
  U.selPop = p
  backdrop(p, "panelBg", "border")
  call(p, "EnableMouse", true)
  U.selTitle = makeText(p, FONT_SMALL, "title")
  call(U.selTitle, "SetPoint", "TOPLEFT", p, "TOPLEFT", POP_PAD + 2, -7)
  U.selStamp = makeText(p, FONT_SMALL, "dim")
  call(U.selStamp, "SetPoint", "TOPRIGHT", p, "TOPRIGHT", -(POP_PAD + 2), -7)
  call(U.selStamp, "SetJustifyH", "RIGHT")
  U.selMsg1 = makeText(p, FONT_SMALL, "text")
  U.selMsg2 = makeText(p, FONT_SMALL, "dim")
  U.selHeadL = makeText(p, FONT_SMALL, "dim")
  U.selHeadR = makeText(p, FONT_SMALL, "dim")
  for _, fs in ipairs({ U.selMsg1, U.selMsg2 }) do call(fs, "SetWordWrap", false) end
  U.selFootText = makeText(p, FONT_SMALL, "dim")
  call(U.selFootText, "SetWidth", POP_W - 2 * POP_PAD - 4)
  call(U.selFootText, "SetWordWrap", true)
  call(U.selFootText, "SetJustifyV", "TOP")
  call(p, "SetScript", "OnShow", function()
    specialRemove(SPECIAL_MAIN)
    specialAdd(SPECIAL_SELF)
  end)
  call(p, "SetScript", "OnHide", function()
    call(U.selCatch, "Hide")
    U.selFoot, U.selHover, U.selApplying = nil, nil, nil
    -- 열고 닫기를 타이머 전에 되풀이해도 마지막 닫힘이 복구를 예약하도록 항상 예약한다. 다른 팝업(퀘스트 고르기)이 열려 있으면 그쪽이 복구한다
    A.After(0, function()
      if not A.SelectMenuOpen() and not (type(A.QuestPickerOpen) == "function" and A.QuestPickerOpen()) then specialAdd(SPECIAL_MAIN) end
    end)
  end)
  call(p, "Hide")
  A.LayoutSelectMenu()
  return p
end

function A.OpenSelectMenu()
  if U.ghost then return false end
  local f = A.BuildWindow()
  if not f then return false end
  local p = build()
  if not p then return false end
  if type(A.CloseQuestPicker) == "function" then A.CloseQuestPicker() end    -- 다른 팝업과 동시에 열리지 않는다
  U.selFoot, U.selHover, U.selApplying = nil, nil, nil
  if not A.SelFresh() then
    local ok = A.SelRequest("get", nil, nil, function()
      U.selFetching = false
      A.RefreshSelectMenu()
    end)
    U.selFetching = ok and true or false
  else
    U.selFetching = false
  end
  A.ReapplyZ()
  call(U.selCatch, "Show")
  call(p, "Show")
  A.LayoutSelectMenu()
  A.RefreshSelectMenu()
  return true
end

function A.ToggleSelectMenu()
  if A.SelectMenuOpen() then A.CloseSelectMenu(); return false end
  return A.OpenSelectMenu()
end

-- 응답·진행 상태가 바뀌었다(Query/Select.lua 가 부른다): 열려 있으면 다시 그리고 트리거 표시를 갱신한다
function A.OnSelChanged()
  A.RefreshSelectMenu()
  A.RefreshSelectTrigger()
end

---------------------------------------------------------------------------
-- 트리거: 사용량 줄의 이름 글 위의 투명 버튼 + 오른쪽 `▼`. 막대·퍼센트 쪽은 줄의 툴팁 그대로다(UI/Usage.lua).
---------------------------------------------------------------------------
-- 사용량 줄이 이름 글에서 비워 둘 폭(화살표 칸). 이 모듈이 없으면 줄이 Usage.lua 에 없는 함수라 0 으로 쓴다
function A.SelectArrowReserve()
  return ARROW_W
end

function A.SelectTip(owner)
  local tt = A.G("GameTooltip")
  if not tt then return end
  pcall(function()
    local lines = A.UsageTipLines(A.UsageCurrent and A.UsageCurrent() or S.usage, A.Epoch())
    call(tt, "SetOwner", owner or U.selTrigger, "ANCHOR_TOP")
    call(tt, "SetText", L("다음 질문에 쓰일 구독·모델입니다. 눌러서 바꿉니다"))
    for i, ln in ipairs(lines) do
      local kind = ln[2]
      local c = (kind == "dim" and (C.dim or { 0.7, 0.7, 0.75 })) or ((kind == "ok" or kind == "warn" or kind == "danger") and colorOf(kind)) or { 1, 1, 1 }
      if i == 1 then c = { 1, 0.82, 0 } end
      call(tt, "AddLine", ln[1], c[1], c[2], c[3], true)
    end
    call(tt, "Show")
  end)
end

local function ensureTrigger(row)
  if U.selTrigger then return U.selTrigger end
  local b = makeFrame("Button", A.GName("SelectTrigger"), row, {})
  if not b then return nil end
  U.selTrigger = b
  call(b, "EnableMouse", true)
  U.selArrow = makeText(b, FONT_SMALL, "dim", true)     -- ▼ 는 Wanted Sans 에 없을 수 있어 게임 글꼴로 둔다
  call(U.selArrow, "SetText", A.SEL_ARROW)
  call(b, "SetScript", "OnClick", function() A.ToggleSelectMenu() end)
  call(b, "SetScript", "OnEnter", function(self)
    local c = C.accent or { 1, 0.82, 0.2 }
    call(U.usageText, "SetTextColor", c[1], c[2], c[3])          -- 눌린다는 단서: 이름 글 강조
    A.SelectTip(self)
  end)
  call(b, "SetScript", "OnLeave", function()
    local c = C.text or { 1, 1, 1 }
    call(U.usageText, "SetTextColor", c[1], c[2], c[3])
    call(A.G("GameTooltip"), "Hide")
  end)
  return b
end

-- 서비스 응답이 없으면(구버전·꺼짐) 글은 그대로 두고 화살표만 흐리게 한다
function A.RefreshSelectTrigger()
  if not U.selArrow then return end
  local usable = A.SelCurrent() ~= nil and not A.SelDead()
  call(U.selArrow, "SetAlpha", usable and 1 or 0.4)
end

-- 사용량 줄이 이름 글을 놓은 뒤 부른다. clusterW = 이름 글(또는 이름 글과 안내 문구) 폭
function A.PlaceSelectTrigger(row, textX, clusterW)
  local b = ensureTrigger(row)
  if not b then return end
  if U.ghost then show(b, false); return end
  local w = math.max(1, math.ceil(clusterW)) + ARROW_W
  call(b, "ClearAllPoints")
  call(b, "SetPoint", "LEFT", row, "LEFT", textX or 0, 0)
  call(b, "SetSize", w, ROW_USAGE)
  call(U.selArrow, "ClearAllPoints")
  call(U.selArrow, "SetPoint", "LEFT", b, "LEFT", math.ceil(clusterW) + 2, 0)
  show(b, true)
  A.RefreshSelectTrigger()
end

function A.BuildSelectMenu(f)
  -- 트리거는 사용량 줄을 그릴 때(A.RefreshUsage) 만든다. 팝업은 처음 열 때 만든다.
  return nil
end
