-- WowAsk Select: 게임 안 구독·모델 선택의 프로토콜 쪽 (계약 11 의 47절, 설계 docs/36i).
-- 애드온이 프레임 1개(`SEL`, 예약 슬롯 번호 포함)를 보내고 2초 뒤 그 슬롯을 읽는다(제목 수집 CP 와 같은 방식). 응답은 전용 레코드 status="sel":
-- 연결이 확인된 구독의 목록(구독별 모델 단계), 지금 활성 선택, 활성 구독의 사용량. 선택은 대시보드와 같은 설정 하나이고 애드온 전용 선택은 없다.
-- 이 파일은 TOC 에 새로 추가된 파일이라 /reload 만으로는 로드되지 않는다(클라이언트 재시작). 없으면 사용량 줄의 선택 트리거만 빠진다(UI/Window.lua usageCall).
-- 로그인·고지 확인·차단·추론 깊이는 보내지 않는다(프레임에 그 필드가 없다). 보내는 값은 경로 id·기억된 단계 id(되돌려 보냄, 지정이 아니다)·요청 ID·슬롯 번호뿐이다(모델 단계는 애드온에서 바꿀 수 없다).
local _, A = ...
local S = A.state

A.SEL = {
  V_MAX = 1,             -- 이 애드온이 아는 응답 레코드 버전. 더 크면 알려진 필드만 읽고 고르기를 끈다
  ROUTES_MAX = 5,        -- 구독 수 상한
  TIERS_MAX = 4,         -- 구독당 모델 단계 수 상한
  MAX_STR = 40,          -- 문자열 상한(글자)
  CACHE_SEC = 60,        -- 마지막 응답이 이 안이면 메뉴를 열 때 다시 묻지 않는다
  DEAD_SEC = 60,         -- 응답이 없으면 이 시간 동안 다시 보내지 않는다
  READ_WAIT = 2,         -- 보낸 뒤 첫 읽기까지(초)
  RETRY_WAIT = 3,        -- 응답이 없을 때 다음 칸을 한 번 더 읽기까지(초)
}
local K = A.SEL

local TIERS = { default = true, light = true, medium = true, high = true }
A.SEL_TIER_ORDER = { "default", "light", "medium", "high" }
local LEVELS = { ok = true, warn = true, danger = true }
local EPOCH_MAX = 4102444800   -- 2100-01-01

local Z = { n = 0, pending = nil, deadUntil = nil }
A.sel = Z

---------------------------------------------------------------------------
-- 받기: 허용 필드만 이름으로 읽어 정리한다(나머지는 버린다). 개인정보는 오지 않는 계약이라 모르는 필드는 그냥 무시한다.
---------------------------------------------------------------------------
local function str(t, k, pattern)
  local v = A.Field(t, k)
  if type(v) ~= "string" then return nil end
  v = string.gsub(v, "[%z\1-\31\127|]", "")   -- 제어 문자와 이스케이프 시작(|)은 뺀다
  v = A.Utf8Truncate(v, K.MAX_STR)
  if v == "" then return nil end
  if pattern and not string.find(v, pattern) then return nil end
  return v
end

local function int(t, k, lo, hi)
  local v = A.Field(t, k)
  if type(v) ~= "number" or v ~= v or v == math.huge or v == -math.huge then return nil end
  v = math.floor(v)
  if v < lo then return nil end
  if v > hi then v = hi end
  return v
end

local function bool(t, k)
  return A.Field(t, k) == true
end

local function cleanTier(t)
  if type(t) ~= "table" then return nil end
  local id = str(t, "id")
  if not (id and TIERS[id]) then return nil end
  return { id = id, m = str(t, "m") }
end

local function cleanRoute(r)
  if type(r) ~= "table" then return nil end
  local id = str(r, "id", "^[a-z]+%.[a-z]+$")
  if not id then return nil end
  local out = { id = id, name = str(r, "name") or id, ok = bool(r, "ok"), lim = bool(r, "lim") }
  local tier = str(r, "tier")
  if tier and TIERS[tier] then out.tier = tier end
  local why = str(r, "why", "^[a-z_]+$")
  if why and not out.ok then out.why = why end
  out.pct = int(r, "pct", 0, 100)
  local level = str(r, "level")
  if level and LEVELS[level] then out.level = level end
  out.lr = int(r, "lr", 1, EPOCH_MAX)
  local tiers, seen = {}, {}
  local ts = A.Field(r, "tiers")
  if type(ts) == "table" then
    for i = 1, K.TIERS_MAX do
      local t = cleanTier(A.Field(ts, i))
      if t and not seen[t.id] then seen[t.id] = true; tiers[#tiers + 1] = t end
    end
  end
  out.tiers = tiers
  return out
end

-- 응답 레코드 하나를 정리한 표로. 받을 수 없으면 nil. usage 는 여기서 다루지 않는다(A.NoteSel 이 A.NoteUsage 로 넘긴다).
function A.SelClean(rec)
  if type(rec) ~= "table" or A.Field(rec, "status") ~= "sel" then return nil end
  local out = { v = int(rec, "v", 0, 1000000) or 1, op = str(rec, "op"), res = str(rec, "res"), why = str(rec, "why", "^[a-z_]+$"),
                rev = int(rec, "rev", 0, 2147483647), route = str(rec, "route", "^[a-z]+%.[a-z]+$"), routes = {} }
  local tier = str(rec, "tier")
  if tier and TIERS[tier] then out.tier = tier end
  out.tooNew = out.v > K.V_MAX
  out.chk = int(rec, "chk", 0, K.ROUTES_MAX) or 0   -- 서비스가 아직 상태를 확인하지 못한 구독 수(없으면 0: 옛 서비스도 같다)
  local rs = A.Field(rec, "routes")
  if type(rs) == "table" then
    local seen = {}
    for i = 1, K.ROUTES_MAX do
      local r = cleanRoute(A.Field(rs, i))
      if r and not seen[r.id] then seen[r.id] = true; out.routes[#out.routes + 1] = r end
    end
  end
  return out
end

-- 마지막 응답. S.sel = 정리된 표, S.selStale = 확인 전(/reload 뒤 복원본 또는 오래됨), S.selAt = 받은 시각(GetTime), S.selEpoch = epoch
local function restored()
  if not S.selLoaded then
    S.selLoaded = true
    local db = A.DB()
    if type(db) == "table" and type(db.selLast) == "table" then
      local clean = A.SelClean(db.selLast)
      if clean then
        S.sel, S.selStale, S.selEpoch = clean, true, int(db.selLast, "at", 1, EPOCH_MAX)
      end
    end
  end
  return S.sel
end

-- 지금 보일 선택 목록(정리본)과 확인 전 여부, 확인 시각(epoch)
function A.SelCurrent()
  local sel = restored()
  return sel, S.selStale == true, S.selEpoch
end

-- 응답 레코드를 받는다(서비스가 응답했다). 반환: 정리된 표 또는 nil. 사용량 줄도 같이 갱신한다.
function A.NoteSel(rec)
  local clean = A.SelClean(rec)
  if not clean then return nil end
  S.selLoaded = true
  S.sel, S.selStale, S.selAt, S.selEpoch = clean, false, A.Now(), A.Epoch()
  Z.deadUntil = nil
  local db = A.DB()
  if type(db) == "table" then
    -- 저장본은 정리된 표 + 시각(원본 레코드를 그대로 두지 않는다)
    db.selLast = { status = "sel", v = clean.v, route = clean.route, tier = clean.tier, rev = clean.rev, routes = clean.routes, chk = clean.chk, at = S.selEpoch }
  end
  local usage = A.Field(rec, "usage")
  if usage ~= nil and type(A.NoteUsage) == "function" then pcall(A.NoteUsage, usage) end
  if type(A.OnSelChanged) == "function" then pcall(A.OnSelChanged) end
  return clean
end

-- 연결이 확인된 구독의 수(로그인된 모델 수). 연결이 풀렸거나(unlinked) 이 빌드에 어댑터가 없거나(missing) 아직 확인하지 못한(checking) 줄은 세지 않는다.
-- 구독·모델 메뉴의 `연결된 구독이 없습니다` 배너와 시작 안내(Core/Onboard.lua)가 같은 판정을 쓴다.
function A.SelLinkedCount(sel)
  local n = 0
  if type(sel) == "table" and type(sel.routes) == "table" then
    for _, r in ipairs(sel.routes) do
      if r.why ~= "unlinked" and r.why ~= "missing" and r.why ~= "checking" then n = n + 1 end
    end
  end
  return n
end

-- 서비스가 아직 상태를 확인하지 못한 구독의 수(확인 중). 0 이 아니면 "연결된 구독 없음" 은 확정이 아니다(로그아웃과 알 수 없음은 다르다).
function A.SelCheckingCount(sel)
  if type(sel) ~= "table" then return 0 end
  local n = tonumber(sel.chk) or 0
  if n < 1 and type(sel.routes) == "table" then   -- 옛 응답 호환: 줄에 확인 중 사유만 있어도 하나로 센다
    for _, r in ipairs(sel.routes) do
      if r.why == "checking" then return 1 end
    end
  end
  return n
end

-- 마지막 응답이 60초 안인가(메뉴를 열 때 다시 묻지 않는다)
function A.SelFresh()
  return S.sel ~= nil and S.selStale == false and S.selAt ~= nil and (A.Now() - S.selAt) < K.CACHE_SEC
end

-- 응답 없음으로 쉬는 중인가
function A.SelDead()
  return Z.deadUntil ~= nil and A.Now() < Z.deadUntil
end

function A.SelPending() return Z.pending ~= nil end

---------------------------------------------------------------------------
-- 보내기 전 확인: 하나라도 어기면 보내지 않는다(슬롯 예약이 질문·CP 와 겹치지 않게)
---------------------------------------------------------------------------
-- 반환: ok, 이유. 이유: "send"(전송 수단 없음), "busy"(질문 중), "cp"(제목 수집 확인 중), "pending"(SEL 진행 중), "slots"(남은 슬롯 부족), "dead"(응답 없음 쉬는 중)
function A.SelCanSend(op)
  if not A.CanSend() or not A.CanLoad() then return false, "send" end
  if S.busy then return false, "busy" end
  local c = A.collect
  if type(c) == "table" and c.state == "cp" then return false, "cp" end
  if Z.pending then return false, "pending" end
  if A.SlotsLeft() < A.SLOT_WARN then return false, "slots" end
  if op == "get" and A.SelDead() then return false, "dead" end
  return true
end

---------------------------------------------------------------------------
-- 보내고 읽기
---------------------------------------------------------------------------
local function finish(p, result)
  if Z.pending == p then Z.pending, S.selPending = nil, nil end
  if type(A.OnSelChanged) == "function" then pcall(A.OnSelChanged) end
  if type(p.done) == "function" then
    local ok, err = pcall(p.done, result)
    if not ok then A.ReportError(err) end
  end
end

local function load(p)
  if Z.pending ~= p then return end
  if p.tries >= 1 then
    -- 두 번째 시도는 다음 슬롯이 아직 비어 있을 때만(질문이 끼어들었으면 포기)
    if S.busy or S.nextSlot ~= p.slot + p.tries then return finish(p, { ok = false, why = "lost" }) end
    p.slot2 = S.nextSlot
    S.nextSlot = S.nextSlot + 1
  end
  local n = (p.tries == 0) and p.slot or p.slot2
  p.tries = p.tries + 1
  local rec = A.LoadSlot(n)
  if rec and rec.qid == p.id and A.Field(rec, "status") == "sel" then
    if type(A.NoteService) == "function" then A.NoteService(rec) end   -- 서비스가 응답했다
    local clean = A.NoteSel(rec)
    if not clean then return finish(p, { ok = false, why = "bad" }) end
    if p.op == "set" and clean.res ~= "ok" then
      return finish(p, { ok = false, why = clean.why or "rejected", rec = clean })
    end
    return finish(p, { ok = true, rec = clean })
  end
  if p.tries >= 2 then
    Z.deadUntil = A.Now() + K.DEAD_SEC   -- 응답 없음: 구버전 서비스(SEL 을 모름)이거나 서비스가 꺼져 있다. 한동안 더 묻지 않는다
    return finish(p, { ok = false, why = "noresp" })
  end
  A.After(K.RETRY_WAIT, function() load(p) end)
end

-- op = "get" | "set". set 은 rt(경로 id)와 tr 가 필요하다. 모델 단계는 애드온에서 바꿀 수 없다(잠금): tr 는 그 구독의 **기억된 단계를 되돌려 보내는 값**이다
-- (단계 지정이 아니다. 단계를 지정하지 않으면 거부하는 잠금 이전의 서비스와도 구독 바꾸기가 되게 하려는 것이고, 잠금 서비스는 기억된 단계와 같은 값만 받는다, 계약 47.3).
-- done(result) 는 끝났을 때 한 번: { ok, why, rec }.
-- 반환: 보냈는지, 못 보낸 이유(A.SelCanSend 의 이유 또는 "invalid")
function A.SelRequest(op, rt, tr, done)
  if op ~= "get" and op ~= "set" then return false, "invalid" end
  if op == "set" and not (type(rt) == "string" and string.find(rt, "^[a-z]+%.[a-z]+$") and TIERS[tr]) then return false, "invalid" end
  local ok, why = A.SelCanSend(op)
  if not ok then return false, why end
  A.EnsureSid()
  local n = S.nextSlot
  S.nextSlot = n + 1
  Z.n = Z.n + 1
  local id = A.sid .. "-s" .. Z.n
  local p = { id = id, slot = n, tries = 0, op = op, done = done }
  Z.pending, S.selPending = p, true
  local f = { { "sq", id }, { "slot", n }, { "op", op } }
  if op == "set" then f[#f + 1] = { "rt", rt }; f[#f + 1] = { "tr", tr } end
  local sent = A.Emit("SEL", f)
  if not sent then
    Z.pending, S.selPending = nil, nil
    return false, "send"
  end
  A.Pump()
  A.After(K.READ_WAIT, function() load(p) end)
  if type(A.OnSelChanged) == "function" then pcall(A.OnSelChanged) end
  return true
end

---------------------------------------------------------------------------
-- 거부 사유 문구 (계약 47.3). 모르는 코드는 일반 문구.
---------------------------------------------------------------------------
local WHY_TEXT = {
  invalid = A.N("고를 수 없는 항목입니다"),
  not_linked = A.N("연결이 확인되지 않은 구독입니다"),
  notice_required = A.N("서비스 창에서 안내를 확인한 뒤 고를 수 있습니다"),
  notice = A.N("서비스 창에서 안내를 확인한 뒤 고를 수 있습니다"),
  policy_blocked = A.N("이 구독은 지금 고를 수 없습니다"),
  not_eligible = A.N("이 구독은 지금 고를 수 없습니다"),
  blocked = A.N("이 구독은 지금 고를 수 없습니다"),
  adapter_missing = A.N("이 버전에서 지원하지 않는 구독입니다"),
  missing = A.N("이 버전에서 지원하지 않는 구독입니다"),
  model_unresolved = A.N("모델 목록을 받지 못했습니다"),
  unresolved = A.N("모델 목록을 받지 못했습니다"),
  unlinked = A.N("연결이 풀렸습니다. 서비스 창에서 다시 로그인해 주세요"),
  checking = A.N("연결 상태를 확인하는 중입니다"),
  tier_locked = A.N("모델 단계는 대시보드(개발 모드)에서 바꿉니다"),
  rate = A.N("지금은 바꿀 수 없습니다. 잠시 뒤 다시 시도해 주세요"),
  busy = A.N("지금은 바꿀 수 없습니다. 잠시 뒤 다시 시도해 주세요"),
  save_failed = A.N("지금은 바꿀 수 없습니다. 잠시 뒤 다시 시도해 주세요"),
  -- 애드온 쪽 사유(보내지 못함)
  noresp = A.N("와스크 서비스가 응답하지 않습니다"),
  lost = A.N("지금은 바꿀 수 없습니다. 잠시 뒤 다시 시도해 주세요"),
  slots = A.N("슬롯이 부족합니다. /reload 뒤에 고를 수 있습니다"),
  cp = A.N("지금은 바꿀 수 없습니다. 잠시 뒤 다시 시도해 주세요"),
  pending = A.N("지금은 바꿀 수 없습니다. 잠시 뒤 다시 시도해 주세요"),
  send = A.N("와스크 서비스가 응답하지 않습니다"),
  dead = A.N("와스크 서비스가 응답하지 않습니다"),
}
local WHY_QUERY = A.N("답을 기다리는 중에는 바꿀 수 없습니다")
local WHY_GENERIC = A.N("지금은 고를 수 없습니다")

function A.SelWhyText(why)
  if why == "busy_query" then return A.L(WHY_QUERY) end
  local t = WHY_TEXT[why]
  return A.L(t or WHY_GENERIC)
end

-- 보내지 못한 이유(A.SelCanSend)를 문구 코드로: 질문 중은 "busy_query"
function A.SelBlockWhy(reason)
  if reason == "busy" then return "busy_query" end
  return reason
end
