-- WowAskDevTools NpcNames: NPC 한국어 이름 수집 (계약 43절). 로컬 개발자 전용 디버그 모드이며 배포하지 않는다.
-- 와스크(WowAsk) 원본은 바꾸지 않는다. 공개 전역 WowAsk 의 함수(Slash, CollectPoll, CollectSchedule, CollectStart, Emit, NoteService)를
-- 이 파일 끝에서 감싸서 붙는다. 고정 루틴이며 임의 API 실행 통로가 아니다.
-- 개발자가 `/wask npc start` 뒤 `/wask npc yes` 로 켠 때만 동작한다(기본 꺼짐, WowAskDevToolsDB 에 저장).
-- 켜져 있으면 수집 확인(CP, 27절)에 `nn=1` 을 싣고, 백엔드가 슬롯 레코드(status="collect", kind="npc_names", ids=[…])로
-- 한국어 이름이 빈 NPC id 묶음을 주면 숨은 스캔 툴팁에 `unit:Creature-0-0-0-0-<id>-0` 을 걸고 첫 줄(이름)만 읽어
-- 기존 NAMES 프레임(`nc=<cid>`, `g<id>=이름`)으로 보낸다. 진행은 기존 QS 프레임으로 알린다.
-- 읽는 것은 툴팁 첫 줄 하나뿐이다. 플레이어·대상·파티·위치 정보는 읽지도 보내지도 않는다.
local A = WowAskDev or WowAsk   -- dev 빌드(WowAsk-dev)가 있으면 그것에, 없으면 정식(WowAsk)에 붙는다(docs/36c 14.3)
if type(A) ~= "table" then return end   -- 와스크가 없으면 아무것도 하지 않는다
local D = {}
WowAskDevTools = D
if type(WowAskDevToolsDB) ~= "table" then WowAskDevToolsDB = {} end

D.NPCN = {
  ID_MAX = 500,             -- 한 묶음 id 수 상한(백엔드 BATCH 와 같다)
  ID_HI = 99999999,         -- id 범위 1..ID_HI
  TICK = 0.25,              -- 틱 간격(초)
  PER_TICK = 2,             -- 틱당 툴팁 조회 수 기본값(초당 8회). /wask npc rate 1~4 로 바꾼다
  PER_TICK_MAX = 4,
  TRY_MAX = 3,              -- 한 id 조회 시도 횟수. 그 뒤 실패로 센다
  TRY_GAP = 2.0,            -- 시도 간격(초): 첫 조회가 서버에 이름을 요청하고, 다음 조회가 받은 이름을 읽는다 [미검증]
  INFLIGHT_MAX = 64,        -- 다시 볼 id 대기열 상한(넘으면 새 id 를 시작하지 않는다)
  NAMES_PER_FRAME = 8,      -- NAMES 한 프레임의 이름 수(13.4 와 같다)
  NAME_CHARS = 40,          -- 이름 글자 수 상한(DB 의 한국어 NPC 이름 최대 39자). 넘는 이름은 자르지 않고 보내지 않는다(long).
                            -- 8개 x 40자 x 3바이트 = 약 1KB 라 NAMES 프레임 3500바이트 안이다
  PUMP_BYTES = 12000,       -- 이만큼 쌓였을 때, 일시 중지 때, 끝날 때만 pump(27.2 와 같다)
  TOTAL_LIMIT = 600,        -- 한 묶음 활동 시간 한도(초). 일시 중지 시간은 세지 않는다
  PAUSE_LIMIT = 300,        -- 일시 중지가 이만큼 이어지면 그 묶음을 끝낸다(초)
  CONFIRM_SEC = 60,         -- start 뒤 yes 를 받을 시간(초)
  PROBE_MAX = 10,           -- probe 로 볼 id 수
  PROBE_AT = { 0, 1.5, 4, 8 },   -- probe 조회 시각(초, 시작 기준). 수집과 같은 틱당 상한과 중지 규칙을 따른다
  MORE_DELAY = 3,           -- 묶음이 끝난 뒤 다음 묶음을 묻기까지(초)
}
local K = D.NPCN

-- 이름이 아닌 자리표시 문구(게임 전역 UNKNOWNOBJECT, UNKNOWN 도 함께 거른다)
local PLACEHOLDER = { ["알 수 없음"] = true, ["Unknown"] = true, ["UNKNOWN"] = true, ["???"] = true }

local N = {
  state = "idle",           -- idle | running
  gen = 0,
  confirmUntil = nil,       -- start 뒤 yes 를 기다리는 마감(GetTime)
  probe = nil,
}
D.npcn = N

local function S() return A.state end

-- SavedVariables 는 파일 실행 뒤에 전역을 바꾸므로 매번 전역에서 읽는다
local function settings()
  if type(WowAskDevToolsDB) ~= "table" then WowAskDevToolsDB = {} end
  return WowAskDevToolsDB
end

local function say(msg)   -- 안내의 /wask 는 붙은 쪽(dev 면 /waskdev)의 명령으로 보인다
  local t = tostring(msg)
  if type(A.SlashText) == "function" then t = A.SlashText(t) end
  A.Print("[dev] " .. t)
end

-- 중지 규칙(와스크 COLLECT 27절과 같다): 질문 중, 전투 중, 로딩 중(월드 진입 직후 포함)
function D.Gate()
  if type(A.state) == "table" and A.state.busy then return "query" end
  local ok, combat = A.CallG("InCombatLockdown")
  if ok and combat == true then return "combat" end
  local C = A.collect
  if type(C) ~= "table" or not C.worldAt or A.Now() < C.worldAt then return "loading" end
  return nil
end

function D.NpcNamesEnabled()
  return settings().npcNames == true
end

function D.NpcNamesBusy()
  return N.state == "running" or N.probe ~= nil   -- probe 중에도 CP 를 보내지 않는다(조회가 겹치지 않게)
end

local function perTick()
  local r = tonumber(settings().npcRate)
  if not r or r ~= math.floor(r) or r < 1 or r > K.PER_TICK_MAX then return K.PER_TICK end
  return r
end

---------------------------------------------------------------------------
-- 툴팁 읽기 (전용 스캔 툴팁. 채팅 참조용 A.scanTip 과 따로 쓴다)
---------------------------------------------------------------------------
local function mcall(obj, method, ...)
  if obj == nil then return false end
  local okm, f = pcall(function() return obj[method] end)
  if not okm or type(f) ~= "function" then return false end
  return A.Filter(pcall(f, obj, ...))
end

local function scanTip()
  if N.tip then return N.tip end
  local ok, tip = A.CallG("CreateFrame", "GameTooltip", "WowAskNpcScanTip", nil, "GameTooltipTemplate")
  if ok and tip then N.tip = tip end
  return N.tip
end

-- 이름에 쓸 수 있는 글자(docs/14 43.1, Python client_wdb.addon_name_check 와 같은 목록):
-- ASCII 영문·숫자·공백과 . , ' " - ( ) [ ] : / ! ? & < >, 그리고 아래 코드포인트 범위. 그 밖(이모지, 기호, | % ; = 등)은 거부한다
local ASCII_OK = {}
for c in string.gmatch("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 .,'\"-()[]:/!?&<>", ".") do ASCII_OK[string.byte(c)] = true end
local CP_OK = { { 0xA0, 0xA0 }, { 0xB7, 0xB7 }, { 0xC0, 0xD6 }, { 0xD8, 0xF6 }, { 0xF8, 0x24F }, { 0x1100, 0x11FF }, { 0x2013, 0x2014 },
  { 0x2018, 0x2019 }, { 0x201C, 0x201D }, { 0x2160, 0x217F }, { 0x30FB, 0x30FB }, { 0x3130, 0x318F }, { 0xA960, 0xA97F },
  { 0xAC00, 0xD7A3 }, { 0xD7B0, 0xD7FF } }

-- 반환: 글자가 모두 허용 목록 안인지, 한글 음절(가~힣)이 있는지
local function nameChars(t)
  local i, n, hangul = 1, string.len(t), false
  while i <= n do
    local c = string.byte(t, i)
    local cp, len
    if c < 0x80 then
      if not ASCII_OK[c] then return false end
      cp, len = c, 1
    else
      if c >= 0xC2 and c <= 0xDF then cp, len = c - 0xC0, 2
      elseif c >= 0xE0 and c <= 0xEF then cp, len = c - 0xE0, 3
      elseif c >= 0xF0 and c <= 0xF4 then cp, len = c - 0xF0, 4
      else return false end
      for j = 1, len - 1 do
        local b = string.byte(t, i + j)
        if not b or b < 0x80 or b > 0xBF then return false end
        cp = cp * 64 + (b - 0x80)
      end
      local ok = false
      for _, r in ipairs(CP_OK) do if cp >= r[1] and cp <= r[2] then ok = true; break end end
      if not ok then return false end
      if cp >= 0xAC00 and cp <= 0xD7A3 then hangul = true end
    end
    i = i + len
  end
  return true, hangul
end

-- 반환: 이름 또는 nil, 이유("empty" | "unknown" | "markup" | "symbol" | "nohangul" | "long" | "link" | "notip")
local function cleanNpcName(t)
  if type(t) ~= "string" or not A.Pub(t) then return nil, "empty" end
  t = A.Trim((string.gsub(t, "[%z\1-\31\127]", " ")))
  if t == "" then return nil, "empty" end
  if PLACEHOLDER[t] or t == A.G("UNKNOWNOBJECT") or t == A.G("UNKNOWN") then return nil, "unknown" end
  if string.find(t, "|", 1, true) or string.find(t, "</?[A-Za-z][^<>]*>") then return nil, "markup" end   -- 색 코드·링크·태그
  local okc, hangul = nameChars(t)
  if not okc then return nil, "symbol" end
  if not hangul then return nil, "nohangul" end
  if A.Utf8Len(t) > K.NAME_CHARS then return nil, "long" end
  return t
end
D.NpcNameClean = cleanNpcName   -- 시험용

-- 다시 조회해도 바뀌지 않는 거부(긴 이름, 마크업, 허용 밖 글자)는 바로 실패로 센다
local FINAL = { long = true, markup = true, symbol = true }

local function lookup(id)
  local tip = scanTip()
  if not tip then return nil, "notip" end
  mcall(tip, "SetOwner", A.G("UIParent"), "ANCHOR_NONE")
  mcall(tip, "ClearLines")
  local ok = mcall(tip, "SetHyperlink", "unit:Creature-0-0-0-0-" .. id .. "-0")
  local okt, t = mcall(A.G("WowAskNpcScanTipTextLeft1"), "GetText")
  mcall(tip, "Hide")
  if not ok then return nil, "link" end
  if not okt then return nil, "empty" end
  return cleanNpcName(t)
end
D.NpcNameLookup = lookup   -- 시험·probe 용

---------------------------------------------------------------------------
-- 프레임 (NAMES 와 QS 재사용)
---------------------------------------------------------------------------
local function pumpNow()
  if N.unpumped and N.unpumped > 0 then A.Pump() end
  N.unpumped = 0
end

local function flushNames()
  if not N.buf or #N.buf == 0 then return end
  local f = { { "nc", N.cid } }
  for _, kv in ipairs(N.buf) do f[#f+1] = { "g" .. kv[1], kv[2] } end
  local ok, _, line = A.Emit("NAMES", f)
  N.buf = {}
  if ok then N.frames = N.frames + 1 else N.sendFail = true end
  N.unpumped = N.unpumped + (line and string.len(line) or 0)
  if N.unpumped >= K.PUMP_BYTES then pumpNow() end
end

local function sendQS(fields)
  local ok, _, line = A.Emit("QS", fields)
  N.unpumped = (N.unpumped or 0) + (line and string.len(line) or 0)
  return ok
end

local function got(id, name)
  N.nNames = N.nNames + 1
  N.buf[#N.buf+1] = { id, name }
  if #N.buf >= K.NAMES_PER_FRAME then flushNames() end
end

local function fail(id, why)
  N.nFail = N.nFail + 1
  if why == "long" then N.nLong = N.nLong + 1 end
end

---------------------------------------------------------------------------
-- 실행
---------------------------------------------------------------------------
local function schedule()
  local gen = N.gen
  A.After(K.TICK, function() if N.gen == gen and N.state == "running" then D.NpcNamesStep() end end)
end

local function validIds(list)
  if type(list) ~= "table" then return nil end
  local out, seen = {}, {}
  for i = 1, #list do
    local v = list[i]
    if type(v) ~= "number" or v ~= v or v ~= math.floor(v) or v < 1 or v > K.ID_HI then return nil end
    if not seen[v] then seen[v] = true; out[#out+1] = v end
  end
  if #out == 0 or #out > K.ID_MAX then return nil end
  return out
end

local function finish(why)
  if N.state ~= "running" then return end
  flushNames()
  sendQS({ { "cid", N.cid }, { "ev", "done" }, { "why", why }, { "names", N.nNames }, { "fail", N.nFail },
           { "skip", N.nSkip }, { "fr", N.frames } })
  pumpNow()
  N.state, N.gen = "idle", N.gen + 1
  N.cid, N.wait = nil, nil
  N.lastRun = { names = N.nNames, fail = N.nFail, skip = N.nSkip, long = N.nLong, total = #N.ids, why = why, left = N.left }
  local msg = string.format("NPC 이름 수집: 묶음 끝 (id %d개 중 이름 %d, 못 읽음 %d, 건너뜀 %d)", #N.ids, N.nNames, N.nFail, N.nSkip)
  if why == "done" and N.more and D.NpcNamesEnabled() then
    say(msg .. string.format(", 남은 약 %d개를 이어서 받습니다", N.left or 0))
    A.After(K.MORE_DELAY, function() if type(A.CollectPoll) == "function" then A.CollectPoll("npc") end end)
  elseif why == "done" then
    say(msg)
  else
    say(msg .. " · 멈춤(" .. why .. ")")
  end
end

-- COLLECT 레코드(kind="npc_names") 시작. 켜져 있지 않거나 형식이 틀리면 false (호출한 쪽이 거부 QS 를 보낸다)
function D.NpcNamesRun(rec, cid)
  if N.state == "running" or not D.NpcNamesEnabled() then return false, "off" end
  if type(A.IsKo) == "function" and not A.IsKo() then return false, "locale" end   -- 한국어 클라이언트에서만(영어 이름은 모으지 않는다)
  local ids = validIds(rec.ids)
  if not ids then return false, "bad" end
  N.state, N.gen = "running", N.gen + 1
  N.cid, N.ids, N.next, N.wait = cid, ids, 1, {}
  N.more = rec.more == 1 or rec.more == true
  N.left = tonumber(rec.left)
  N.buf, N.frames, N.unpumped = {}, 0, 0
  N.nNames, N.nFail, N.nSkip, N.nLong, N.calls, N.sendFail = 0, 0, 0, 0, 0, false
  N.active, N.paused, N.pausedFor, N.lastTick = 0, nil, 0, A.Now()
  sendQS({ { "cid", cid }, { "ev", "start" }, { "ids", #ids } })
  schedule()
  return true
end

local function stepInner()
  local now = A.Now()
  local dt = now - (N.lastTick or now)
  N.lastTick = now
  if dt < 0 or dt > 1 then dt = K.TICK end
  local why = D.Gate()
  if why then
    if N.paused == nil then
      flushNames()
      sendQS({ { "cid", N.cid }, { "ev", "pause" }, { "why", why } })
      pumpNow()
    end
    N.paused = why
    N.pausedFor = N.pausedFor + dt
    if N.pausedFor >= K.PAUSE_LIMIT then return finish("pause_limit") end
    return schedule()
  end
  if N.paused then
    sendQS({ { "cid", N.cid }, { "ev", "resume" } })
    N.paused, N.pausedFor = nil, 0
  end
  N.active = N.active + dt
  if N.sendFail then return finish("nosend") end
  if N.active >= K.TOTAL_LIMIT then return finish("limit") end
  local budget = perTick()
  local calls = 0
  -- 1) 다시 볼 id (시도 간격이 지난 것)
  local keep = {}
  for _, w in ipairs(N.wait) do
    if calls < budget and now >= w.at then
      calls = calls + 1
      local name, r = lookup(w.id)
      w.tries = w.tries + 1
      if name then got(w.id, name)
      elseif r == "notip" then return finish("api")
      elseif FINAL[r] or w.tries >= K.TRY_MAX then fail(w.id, r)
      else w.at = now + K.TRY_GAP; keep[#keep+1] = w end
    else
      keep[#keep+1] = w
    end
  end
  N.wait = keep
  -- 2) 새 id
  while calls < budget and #N.wait < K.INFLIGHT_MAX and N.next <= #N.ids do
    local id = N.ids[N.next]
    N.next = N.next + 1
    -- 서비스가 준 id 는 모두 조회한다(건너뛰지 않는다). 서비스는 받은 이름이 있는 id 를 다시 주지 않으므로
    -- 다시 온 id 는 서비스가 이름을 받지 못한 id 다(서비스가 꺼져 있었거나 프레임이 빠짐). skip 필드는 0 으로 보낸다
    calls = calls + 1
    local name, r = lookup(id)
    if name then got(id, name)
    elseif r == "notip" then return finish("api")
    elseif FINAL[r] or K.TRY_MAX <= 1 then fail(id, r)
    else N.wait[#N.wait+1] = { id = id, tries = 1, at = now + K.TRY_GAP } end
  end
  N.calls = N.calls + calls
  if N.next > #N.ids and #N.wait == 0 then return finish("done") end
  schedule()
end

function D.NpcNamesStep()
  if N.state ~= "running" then return end
  local ok, err = pcall(stepInner)
  if not ok then
    A.ReportError(err)
    finish("error")   -- 어떤 오류도 게임 동작을 막지 않는다: 이 묶음만 끝내고 백엔드가 나중에 다시 준다
  end
end

-- 백엔드가 "남은 일 없음"(idle, nnd=1)이라고 답함
function D.NpcNamesFinished()
  if not D.NpcNamesEnabled() then return end
  settings().npcNames = false
  say("NPC 이름 수집: 백엔드에 남은 대상이 없어 마쳤습니다 (수집 꺼짐)")
end

---------------------------------------------------------------------------
-- 명령: /wask npc [start | yes | stop | rate N | probe [id …]]
---------------------------------------------------------------------------
local NOTICE = "NPC 이름 수집(로컬 개발용 디버그 모드): 개발 모드 서비스가 준, 한국어 이름이 빈 NPC id 의 이름을 툴팁에서 읽어 이 PC 의 서비스로만 보낸다. "
  .. "NPC 이름 말고는 읽거나 보내지 않는다. 툴팁 조회는 초당 최대 %d회, 전투·로딩·질문 중에는 멈춤. "
  .. "켜면 stop 전까지 이 계정의 모든 캐릭터에서 켜져 있고 /reload·재접속 뒤에도 이어 가며, 와스크 창을 닫아도 멈추지 않는다."

function D.NpcNamesStatusText()
  local en = D.NpcNamesEnabled() and "켜짐" or "꺼짐"
  if N.state == "running" then
    local done = (N.next or 1) - 1 - #(N.wait or {})
    return string.format("NPC 이름 수집 %s · 이번 묶음 %d/%d, 이름 %d, 못 읽음 %d, 남은 약 %d개%s", en, done, #N.ids, N.nNames, N.nFail,
      N.left or 0, N.paused and (" (일시 중지: " .. N.paused .. ")") or "")
  end
  local r = N.lastRun
  if r then
    return string.format("NPC 이름 수집 %s · 대기 중 (지난 묶음 이름 %d, 못 읽음 %d, 남은 약 %d개)", en, r.names, r.fail, r.left or 0)
  end
  return "NPC 이름 수집 " .. en .. " · 대기 중 (시작: /wask npc start)"
end

local function probeIds(arg)
  local out = {}
  for tok in string.gmatch(arg or "", "%d+") do
    local v = tonumber(tok)
    if v and v >= 1 and v <= K.ID_HI and #out < K.PROBE_MAX then out[#out+1] = v end
  end
  if #out > 0 then return out end
  local D = type(A.LocalDB) == "function" and A.LocalDB() or nil
  local t = type(D) == "table" and D.n or nil
  if type(t) ~= "table" then return out end
  local cand = {}
  for id, row in pairs(t) do
    if type(id) == "number" and type(row) == "table" and row[1] == nil then cand[#cand+1] = id end
  end
  table.sort(cand)
  for i = 1, math.min(#cand, K.PROBE_MAX) do out[i] = cand[i] end
  return out
end

-- 확인용: 보내지 않고 채팅창에만 시도별 결과를 찍는다(게임 안 확인 1단계).
-- 수집과 같은 틱(0.25초)마다 최대 perTick() 회만 조회하고, 전투·로딩·질문 중(D.Gate)에는 멈춘다.
-- 조회 횟수는 id 수 x 4 로 같다. 수집 묶음이 도는 동안에는 시작하지 않고, probe 중에는 CP 를 보내지 않는다(D.NpcNamesBusy)
local function probeEnd(P)
  local hit = 0
  for _, id in ipairs(P.ids) do
    local row = P.res[id] or {}
    local first = nil
    for i = 1, #K.PROBE_AT do if string.sub(row[i] or "", 1, 1) == "'" then first = first or i end end
    if first then hit = hit + 1 end
    say(string.format("  %d: %s", id, table.concat(row, " / ")))
  end
  say(string.format("NPC 이름 확인 끝: %d/%d 개 이름 읽음", hit, #P.ids))
  N.probe = nil
end

local function probeStep(P)
  if N.probe ~= P then return end
  local now = A.Now()
  local dt = now - (P.lastTick or now)
  P.lastTick = now
  if dt < 0 or dt > 1 then dt = K.TICK end
  local why = D.Gate()
  if why then
    P.pausedFor = P.pausedFor + dt
    if P.pausedFor >= K.PAUSE_LIMIT then
      N.probe = nil
      return say("NPC 이름 확인: 일시 중지가 길어 그만둡니다(" .. why .. ")")
    end
    P.base = P.base + dt                       -- 멈춘 시간만큼 조회 시각을 미룬다
    return A.After(K.TICK, function() probeStep(P) end)
  end
  local budget, calls = perTick(), 0
  while calls < budget and P.next <= #P.todo do
    local t = P.todo[P.next]
    if now < P.base + K.PROBE_AT[t.step] then break end
    P.next = P.next + 1
    calls = calls + 1
    local name, r = lookup(t.id)
    P.res[t.id] = P.res[t.id] or {}
    P.res[t.id][t.step] = name and ("'" .. name .. "'") or (r or "empty")
  end
  P.calls = P.calls + calls
  if P.next > #P.todo then return probeEnd(P) end
  A.After(K.TICK, function() probeStep(P) end)
end

local function probe(arg)
  if N.probe then return say("NPC 이름 확인이 이미 진행 중입니다") end
  if N.state == "running" then return say("NPC 이름 수집 묶음이 도는 중에는 확인하지 않습니다. 묶음이 끝난 뒤나 /wask npc stop 뒤에 하세요") end
  local ids = probeIds(arg)
  if #ids == 0 then return say("확인할 id 가 없습니다. 예: /wask npc probe 221471 3100") end
  local todo = {}
  for step = 1, #K.PROBE_AT do for _, id in ipairs(ids) do todo[#todo+1] = { id = id, step = step } end end
  local P = { ids = ids, res = {}, todo = todo, next = 1, base = A.Now(), pausedFor = 0, calls = 0 }
  N.probe = P
  say(string.format("NPC 이름 확인: id %d개를 %d번(0, 1.5, 4, 8초) 조회합니다. 전투·로딩·질문 중에는 멈춥니다. 결과는 보내지 않습니다", #ids, #K.PROBE_AT))
  probeStep(P)
end

function D.NpcNamesSlash(arg)
  arg = A.Trim(tostring(arg or ""))
  local cmd, rest = string.match(arg, "^(%S*)%s*(.-)$")
  if cmd == "start" or cmd == "시작" then
    if D.NpcNamesEnabled() then return say("NPC 이름 수집이 이미 켜져 있습니다. " .. D.NpcNamesStatusText()) end
    N.confirmUntil = A.Now() + K.CONFIRM_SEC
    say(string.format(NOTICE, perTick() * 4))
    say(string.format("시작하려면 %d초 안에 /wask npc yes 를 입력하세요", K.CONFIRM_SEC))
  elseif cmd == "yes" or cmd == "확인" then
    if not N.confirmUntil or A.Now() > N.confirmUntil then
      N.confirmUntil = nil
      return say("먼저 /wask npc start 로 안내를 확인하세요")
    end
    N.confirmUntil = nil
    settings().npcNames = true
    if type(A.collect) == "table" then A.collect.cpDead, A.collect.retry = nil, 0 end   -- 앞서 서비스가 꺼져 CP 를 멈췄어도 다시 묻는다
    say("NPC 이름 수집을 켰습니다. 서비스에 대상 id 를 묻습니다")
    if type(A.CollectPoll) == "function" and not A.CollectPoll("npc") then
      say("지금은 서비스에 물을 수 없습니다(질문 중이거나 수집 확인이 진행 중). 다음 수집 확인 때 이어집니다")
    end
  elseif cmd == "stop" or cmd == "중지" then
    N.confirmUntil = nil
    settings().npcNames = false
    if N.state == "running" then finish("off") end
    say("NPC 이름 수집을 껐습니다")
  elseif cmd == "rate" then
    local r = tonumber(rest)
    if not r or r ~= math.floor(r) or r < 1 or r > K.PER_TICK_MAX then
      return say(string.format("rate 는 1~%d (틱당 조회 수, 틱 0.25초). 지금 %d", K.PER_TICK_MAX, perTick()))
    end
    settings().npcRate = r
    say(string.format("NPC 이름 조회 속도: 초당 최대 %d회", r * 4))
  elseif cmd == "probe" or cmd == "확인시험" then
    probe(rest)
  else
    say(D.NpcNamesStatusText())
    say("사용법: /wask npc start (안내 뒤 yes 로 시작) | stop | rate 1~4 | probe [id …] (보내지 않고 채팅창에 결과만)")
  end
end

---------------------------------------------------------------------------
-- 와스크 공개 함수 감싸기(원본 파일은 바꾸지 않는다)
---------------------------------------------------------------------------
local orig = { Slash = A.Slash, CollectPoll = A.CollectPoll, CollectSchedule = A.CollectSchedule,
               CollectStart = A.CollectStart, Emit = A.Emit, NoteService = A.NoteService, CollectEnabled = A.CollectEnabled }
local inPoll = false   -- 감싼 CollectPoll 안에서만 CP 프레임에 필드를 붙인다

-- 제목 수집이 꺼져 있어도 NPC 이름 수집이 켜져 있으면 CP 를 보내게, 원본 함수를 부르는 동안만 CollectEnabled 를 참으로 둔다
local function withPollOn(fn, ...)
  local forced = D.NpcNamesEnabled() and not orig.CollectEnabled()
  if forced then A.CollectEnabled = function() return true end end
  inPoll = true
  local res = { pcall(fn, ...) }
  inPoll = false
  if forced then A.CollectEnabled = orig.CollectEnabled end
  if not res[1] then error(res[2], 0) end
  return res[2]
end

A.Slash = function(msg)
  local cmd = string.lower(A.Trim(tostring(msg or "")))
  if cmd == "npc" or string.sub(cmd, 1, 4) == "npc " then return D.NpcNamesSlash(string.sub(cmd, 5)) end
  return orig.Slash(msg)
end

A.CollectPoll = function(reason)
  if D.NpcNamesBusy() then return false end
  return withPollOn(orig.CollectPoll, reason)
end

A.CollectSchedule = function()
  return withPollOn(orig.CollectSchedule)
end

A.Emit = function(kind, fields)
  if inPoll and kind == "CP" and type(fields) == "table" and D.NpcNamesEnabled() then
    fields[#fields+1] = { "nn", 1 }                                          -- NPC 이름 수집을 켬
    if not orig.CollectEnabled() then fields[#fields+1] = { "qc", 0 } end    -- 제목 수집은 꺼짐(백엔드가 제목 요청을 보내지 않는다)
  end
  return orig.Emit(kind, fields)
end

-- 와스크 Collect.lua 의 sanitizeCid 와 같다
local function cleanCid(v)
  local c = string.gsub(tostring(v or ""), "[^%w_%-]", "")
  return string.sub(c, 1, 16)
end

A.CollectStart = function(rec)
  if type(rec) ~= "table" or rec.kind ~= "npc_names" then return orig.CollectStart(rec) end
  local C = A.collect
  if type(C) == "table" and C.state == "running" then return false end
  local cid = cleanCid(rec.cid)
  if cid == "" then return false end
  local started, why = D.NpcNamesRun(rec, cid)
  if started then return true end
  -- 거부: 와스크 COLLECT 의 거부와 같은 QS done 프레임
  A.Emit("QS", { { "cid", cid }, { "ev", "done" }, { "why", why or "bad" }, { "chunks", 0 }, { "maps", 0 }, { "titles", 0 }, { "pend", 0 } })
  A.Pump()
  return false
end

-- CP 응답 idle 레코드에 nnd=1 이면 남은 NPC 없음
A.NoteService = function(rec)
  if type(rec) == "table" and rec.status == "idle" and rec.nnd == 1 then
    local ok, err = pcall(D.NpcNamesFinished)
    if not ok then A.ReportError(err) end
  end
  if type(orig.NoteService) == "function" then return orig.NoteService(rec) end
end
