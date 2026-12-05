-- WowfAsk Collect: 퀘스트 한국어 제목 수집 루틴 (계약 27절). 고정 루틴이며 임의 API 실행 통로가 아니다.
-- 백엔드가 슬롯 레코드(status="collect")로 "수집 실행"을 요청하면(전용 동사 COLLECT), 아래 허용 API 6개만 호출하고
-- 결과(questID, 제목, uiMapID, questLineID, 퀘스트라인 이름, 빌드, 시각)만 QT 프레임으로 스트리밍한다.
-- 퀘스트 로그·진행·완료 여부는 읽지도 보내지도 않는다(필드 허용 목록 밖은 접근하지 않는다).
-- 일반 RPC 규칙(Rpc.lua 의 RpcAllowed, Request* 거부)은 건드리지 않는다. 이 파일은 RpcAllowed 를 쓰지 않는다.
local A = WowfAsk

A.COLLECT = {
  MAX_MAPS = 40,            -- 한 요청 지도 수 상한
  ID_MAX = 100,             -- ID 직접 조회 요청의 questID 수 상한(maps 에는 가상 번호 IDS_MARK 하나)
  IDS_MARK = 99999,         -- ID 묶음을 나타내는 가상 지도 번호(백엔드와 같은 값)
  MAP_MIN = 1, MAP_MAX = 99999,
  CP_DELAYS = { 12, 600, 1800 },   -- HELLO 후 CP(수집 확인) 시각(초). 슬롯 1개씩. 테스트가 {} 로 끌 수 있다
  SLOT_RESERVE = 64,        -- 질문용으로 남겨 둘 슬롯 수: 남은 슬롯이 이보다 적으면 CP 를 보내지 않는다
  WORLD_SETTLE = 8,         -- 월드 진입/로딩 직후 대기(초)
  TICK = 0.25,              -- 수집 틱 간격
  REQ_WAIT = 1.5,           -- RequestQuestLinesForMap 뒤 서버 응답 대기(활동 시간, 초)
  MAP_LIMIT = 20,           -- 지도 한 곳당 활동 시간 한도(초). 일시 중지 시간은 세지 않는다
  TOTAL_LIMIT = 600,        -- 요청 전체 활동 시간 한도(초)
  PAUSE_LIMIT = 300,        -- 일시 중지가 이만큼 이어지면 중단(초). 남은 지도는 백엔드가 다음에 다시 요청한다
  LOAD_MAX = 3,             -- RequestLoadQuestByID 시도 횟수(제목 nil 퀘스트). 그 뒤 pending
  LOAD_GAP = 2.5,           -- 시도 간격(초)
  LOAD_BATCH = 8,           -- 틱당 RequestLoadQuestByID 호출 수
  LINES_MAX = 30,           -- 지도당 퀘스트라인 수
  IDS_MAX = 400,            -- 지도당 퀘스트 수
  TITLES_MAX = 5000,        -- 요청당 제목 수
  CHUNK_ESC = 2800,         -- QT d 필드 이스케이프 후 바이트 상한
  TITLE_CHARS = 60, TITLE_BYTES = 200,
  PUMP_BYTES = 12000,       -- pump 를 아끼기 위해 이만큼 쌓였을 때(또는 일시 중지·끝) pump
  PENDING_LIST = 30,        -- QS map 에 싣는 pending questID 수
  RETRY_MAX = 3,            -- 백엔드가 busy 라고 한 CP 재시도 횟수
}
local K = A.COLLECT

-- 허용 API 목록 (하드코딩). 이 밖의 이름은 api() 가 nil 을 돌려준다.
local ALLOWED_API = {
  ["C_QuestLine.RequestQuestLinesForMap"] = true,
  ["C_QuestLine.GetAvailableQuestLines"] = true,
  ["C_QuestLine.GetQuestLineQuests"] = true,
  ["C_QuestLog.GetQuestsOnMap"] = true,
  ["C_QuestLog.RequestLoadQuestByID"] = true,
  ["C_QuestLog.GetTitleForQuestID"] = true,
}
A.COLLECT_API = ALLOWED_API

-- 읽는 필드 허용 목록. inProgress, isAccountCompleted, 좌표, 중요도 등 나머지는 접근하지 않는다.
local LINE_FIELDS = { questID = true, questName = true, questLineID = true, questLineName = true }
local POI_FIELDS = { questID = true }

local C = {
  state = "idle",          -- idle | cp | running
  cpn = 0, gen = 0,
  sent = {},               -- 이 세션에서 이미 보낸 questID -> 제목 (재요청하지 않는다)
  sentLines = {},          -- 이 세션에서 이미 보낸 questLineID
  worldAt = nil,           -- 이 시각(GetTime) 이후에만 호출
  retry = 0,
}
A.collect = C

local function S() return A.state end

local function api(path)
  if not ALLOWED_API[path] then return nil end
  local f = A.Lookup(path)
  if type(f) == "function" then return f end
  return nil
end

-- 허용 API 호출. 반환: ok, ...  (api 없음/pcall 실패면 false). 시크릿 값은 A.Filter 가 nil 로 바꾼다.
local function callApi(path, ...)
  local f = api(path)
  if not f then return false, "missing" end
  return A.Filter(pcall(f, ...))
end

local function field(t, k, allowed)
  if not allowed[k] then error("collect: field not allowed " .. tostring(k)) end
  return A.Field(t, k)
end

local function intId(v, lo, hi)
  if type(v) ~= "number" or v ~= v or v ~= math.floor(v) then return nil end
  if v < lo or v > hi then return nil end
  return v
end

local function cleanTitle(s)
  if type(s) ~= "string" or not A.Pub(s) then return nil end
  s = string.gsub(s, "[%z\1-\31\127]", " ")
  s = A.Trim(s)
  if s == "" then return nil end
  s = A.Utf8Truncate(s, K.TITLE_CHARS)
  s = A.Utf8TruncateBytes(s, K.TITLE_BYTES)
  if s == "" then return nil end
  return s
end

function A.CollectEnabled()
  local st = A.StateSettings and A.StateSettings() or A.DB()
  return st.collect ~= false
end

---------------------------------------------------------------------------
-- 프레임 (애드온 -> 백엔드)
---------------------------------------------------------------------------
local function build()
  local ok, _, b = A.CallG("GetBuildInfo")
  return (ok and b) and tostring(b) or ""
end

local function sendQS(fields)
  local ok = A.Emit("QS", fields)
  return ok
end

local function flush()
  if C.bufN == 0 then return true end
  C.chunks = C.chunks + 1
  local d = table.concat(C.buf, "\n")
  local ok, _, line = A.Emit("QT", { { "cid", C.cid }, { "k", C.chunks }, { "b", C.build }, { "t", A.Epoch() }, { "d", d } })
  C.unpumped = C.unpumped + (line and string.len(line) or 0)
  C.buf, C.bufN, C.bufBytes = {}, 0, 0
  if not ok then C.sendFail = true end
  return ok
end

local function pumpNow()
  if C.unpumped > 0 then A.Pump() end
  C.unpumped = 0
end

local function addEntry(e)
  local n = string.len(A.Escape(e)) + 3
  if C.bufBytes + n > K.CHUNK_ESC and C.bufN > 0 then flush() end
  C.bufN = C.bufN + 1
  C.buf[C.bufN] = e
  C.bufBytes = C.bufBytes + n
end

---------------------------------------------------------------------------
-- 요청 시작/끝
---------------------------------------------------------------------------
local function schedule()
  local gen = C.gen
  A.After(K.TICK, function() if C.gen == gen and C.state == "running" then A.CollectStep() end end)
end

local function finish(why)
  if C.state ~= "running" then return end
  flush()
  sendQS({ { "cid", C.cid }, { "ev", "done" }, { "why", why }, { "chunks", C.chunks }, { "maps", C.mapsDone },
           { "titles", C.nTitles }, { "pend", C.nPending } })
  C.unpumped = C.unpumped + 120
  pumpNow()
  local more = C.more
  C.state, C.gen = "idle", C.gen + 1
  C.cid = nil
  if more and why == "done" and A.CollectEnabled() then
    A.After(3, function() A.CollectPoll("more") end)   -- 이어서 남은 지도 (슬롯 1개)
  end
end

local function validMaps(list)
  if type(list) ~= "table" then return nil end
  local out, seen = {}, {}
  for i = 1, #list do
    local m = intId(list[i], K.MAP_MIN, K.MAP_MAX)
    if not m then return nil end
    if not seen[m] then seen[m] = true; out[#out+1] = m end
  end
  if #out == 0 or #out > K.MAX_MAPS then return nil end
  return out
end

-- ID 직접 조회: 허용 API(GetTitleForQuestID, RequestLoadQuestByID)로 이 questID 들의 제목만 확인한다
local function validIds(list)
  if type(list) ~= "table" then return nil end
  local out, seen = {}, {}
  for i = 1, #list do
    local q = intId(list[i], 1, 99999999)
    if not q then return nil end
    if not seen[q] then seen[q] = true; out[#out+1] = q end
  end
  if #out == 0 or #out > K.ID_MAX then return nil end
  return out
end

local function sanitizeCid(v)
  local s = tostring(v or "")
  s = string.gsub(s, "[^%w_%-]", "")
  return string.sub(s, 1, 16)
end

-- COLLECT 동사 처리. rec: 슬롯 레코드. 반환: 시작했으면 true
function A.CollectStart(rec)
  if C.state == "running" then return false end
  local cid = sanitizeCid(rec.cid)
  if cid == "" then return false end
  local function reject(why)
    C.cid, C.chunks, C.mapsDone, C.nTitles, C.nPending, C.unpumped = cid, 0, 0, 0, 0, 0
    sendQS({ { "cid", cid }, { "ev", "done" }, { "why", why }, { "chunks", 0 }, { "maps", 0 }, { "titles", 0 }, { "pend", 0 } })
    A.Pump()
    C.cid = nil
    return false
  end
  if rec.kind == "npc_names" then   -- 43절: NPC 이름 수집(사용자가 켠 때만, NpcNames.lua)
    if type(A.NpcNamesRun) ~= "function" then return reject("kind") end
    local started, why = A.NpcNamesRun(rec, cid)
    if not started then return reject(why or "bad") end
    return true
  end
  if not A.CollectEnabled() then return reject("off") end
  if rec.kind ~= "quest_titles" then return reject("kind") end
  local maps = validMaps(rec.maps)
  if not maps then return reject("bad") end
  local ids = nil
  if rec.ids ~= nil then
    ids = validIds(rec.ids)
    if not ids or #maps ~= 1 or maps[1] ~= K.IDS_MARK then return reject("bad") end
  end
  C.state, C.gen = "running", C.gen + 1
  C.cid, C.maps, C.mi, C.ids = cid, maps, 0, ids
  C.more = rec.more == 1 or rec.more == true
  C.build = build()
  C.buf, C.bufN, C.bufBytes, C.chunks, C.unpumped = {}, 0, 0, 0, 0
  C.mapsDone, C.nTitles, C.nPending, C.sendFail = 0, 0, 0, false
  C.active, C.paused, C.pausedFor, C.lastTick = 0, nil, 0, A.Now()
  C.map = nil
  C.loadedEvt = {}
  sendQS({ { "cid", cid }, { "ev", "start" }, { "maps", #maps } })
  C.unpumped = C.unpumped + 60
  schedule()
  return true
end

---------------------------------------------------------------------------
-- 게이트: 질문 중, 전투 중, 로딩 중에는 호출하지 않는다
---------------------------------------------------------------------------
local function gate()
  if S().busy then return "query" end
  local ok, combat = A.CallG("InCombatLockdown")
  if ok and combat == true then return "combat" end
  if not C.worldAt or A.Now() < C.worldAt then return "loading" end
  return nil
end
A.CollectGate = gate   -- NPC 이름 수집(43절)도 같은 중지 규칙을 쓴다

function A.CollectOnWorld(entering)
  if entering then
    C.worldAt = A.Now() + K.WORLD_SETTLE
  else
    C.worldAt = nil   -- 로딩 화면 시작: PLAYER_ENTERING_WORLD 가 다시 올 때까지 호출 없음
  end
end

function A.CollectOnQuestData(id, success)
  if C.state == "running" and type(id) == "number" and C.loadedEvt then C.loadedEvt[id] = true end
end

function A.CollectOnQuestLineUpdate()
  if C.state == "running" and C.map and C.map.phase == "wait_req" then C.map.reqEvt = true end
end

---------------------------------------------------------------------------
-- 지도 하나 처리
---------------------------------------------------------------------------
local function addId(M, id)
  id = intId(id, 1, 99999999)
  if not id or M.seen[id] or #M.ids >= K.IDS_MAX then return end
  M.seen[id] = true
  M.ids[#M.ids+1] = id
end

local function recordTitle(M, id, title, lineId)
  if C.sent[id] ~= nil or M.got[id] then return end
  if C.nTitles >= K.TITLES_MAX then return end
  M.got[id] = title
  M.nTitles = M.nTitles + 1
  C.nTitles = C.nTitles + 1
  C.sent[id] = title
  addEntry(string.format("T,%d,%d,%d,%s", id, M.mapId, lineId or 0, title))
end

local function startMap()
  C.mi = C.mi + 1
  local mapId = C.maps[C.mi]
  if not mapId then return false end
  C.map = { mapId = mapId, phase = "request", t0Active = C.active, ids = {}, seen = {}, got = {}, need = {}, attempts = {},
            nextTry = {}, lineOf = {}, nTitles = 0, lines = {}, reqAt = nil }
  if C.ids and mapId == K.IDS_MARK then       -- ID 묶음: 지도 요청과 읽기 단계를 건너뛰고 바로 제목 확인
    for _, q in ipairs(C.ids) do C.map.ids[#C.map.ids+1] = q; C.map.seen[q] = true end
    C.map.phase = "titles"
  end
  return true
end

local function endMap(res)
  local M = C.map
  local pend = {}
  for _, id in ipairs(M.ids) do
    if C.sent[id] == nil and not M.got[id] then pend[#pend+1] = id end
  end
  C.nPending = C.nPending + #pend
  local list = {}
  for i = 1, math.min(#pend, K.PENDING_LIST) do list[i] = pend[i] end
  flush()
  local f = { { "cid", C.cid }, { "ev", "map" }, { "m", M.mapId }, { "res", res }, { "n", M.nTitles }, { "p", #pend },
              { "c", C.chunks } }
  if #list > 0 then f[#f+1] = { "pi", table.concat(list, ",") } end
  sendQS(f)
  C.unpumped = C.unpumped + 100
  if res == "ok" or res == "empty" then C.mapsDone = C.mapsDone + 1 end
  C.map = nil
  if C.unpumped >= K.PUMP_BYTES then pumpNow() end
end

-- 제목이 아직 없는 id 를 GetTitleForQuestID 로 확인한다
local function titleOf(id)
  local ok, t = callApi("C_QuestLog.GetTitleForQuestID", id)
  if ok then return cleanTitle(t) end
  return nil
end

local function phaseRequest(M)
  local ok = callApi("C_QuestLine.RequestQuestLinesForMap", M.mapId)   -- 함수가 없으면 건너뜀
  M.reqAt = C.active
  M.phase = ok and "wait_req" or "read"
end

local function phaseRead(M)
  local ok, infos = callApi("C_QuestLine.GetAvailableQuestLines", M.mapId)
  local lineIds, lineSeen = {}, {}
  if ok and type(infos) == "table" then
    local n = 0
    for i = 1, #infos do
      local info = infos[i]
      if type(info) == "table" and n < K.IDS_MAX then
        n = n + 1
        local qid = intId(field(info, "questID", LINE_FIELDS), 1, 99999999)
        local lid = intId(field(info, "questLineID", LINE_FIELDS), 1, 99999999)
        local name = cleanTitle(field(info, "questName", LINE_FIELDS))
        local lname = cleanTitle(field(info, "questLineName", LINE_FIELDS))
        if lid and not lineSeen[lid] and #lineIds < K.LINES_MAX then
          lineSeen[lid] = true
          lineIds[#lineIds+1] = lid
          if lname and not C.sentLines[lid] then
            C.sentLines[lid] = true
            addEntry(string.format("L,%d,%d,%s", lid, M.mapId, lname))
          end
        end
        if qid then
          addId(M, qid)
          if lid then M.lineOf[qid] = lid end
          if name then recordTitle(M, qid, name, lid) end
        end
      end
    end
  end
  for _, lid in ipairs(lineIds) do
    local okq, qs = callApi("C_QuestLine.GetQuestLineQuests", lid)
    if okq and type(qs) == "table" then
      for i = 1, #qs do
        local id = intId(qs[i], 1, 99999999)
        if id then addId(M, id); M.lineOf[id] = M.lineOf[id] or lid end
      end
    end
  end
  local okp, pois = callApi("C_QuestLog.GetQuestsOnMap", M.mapId)
  if okp and type(pois) == "table" then
    for i = 1, #pois do
      local p = pois[i]
      if type(p) == "table" then addId(M, field(p, "questID", POI_FIELDS)) end
    end
  end
  M.phase = "titles"
end

local function phaseTitles(M)
  for _, id in ipairs(M.ids) do
    if C.sent[id] == nil and not M.got[id] then
      local t = titleOf(id)
      if t then recordTitle(M, id, t, M.lineOf[id]) else M.need[#M.need+1] = id end
    end
  end
  M.phase = "load"
end

-- 반환: 지도가 끝났으면 true
local function phaseLoad(M)
  local now = A.Now()
  local waiting, called = 0, 0
  local still = {}
  for _, id in ipairs(M.need) do
    if C.sent[id] == nil and not M.got[id] then
      local evt = C.loadedEvt[id]
      local att = M.attempts[id] or 0
      if evt or (att > 0 and now >= (M.nextTry[id] or 0)) then
        local t = titleOf(id)
        C.loadedEvt[id] = nil
        if t then recordTitle(M, id, t, M.lineOf[id]) end
      end
      if C.sent[id] == nil and not M.got[id] then
        if att < K.LOAD_MAX then
          waiting = waiting + 1
          if now >= (M.nextTry[id] or 0) and called < K.LOAD_BATCH then
            callApi("C_QuestLog.RequestLoadQuestByID", id)
            called = called + 1
            M.attempts[id] = att + 1
            M.nextTry[id] = now + K.LOAD_GAP
          end
          still[#still+1] = id
        elseif now < (M.nextTry[id] or 0) then
          waiting = waiting + 1       -- 마지막 시도의 응답을 기다리는 중
          still[#still+1] = id
        end
      end
    end
  end
  M.need = still
  return waiting == 0
end

function A.CollectStep()
  if C.state ~= "running" then return end
  local now = A.Now()
  local dt = now - (C.lastTick or now)
  C.lastTick = now
  if dt < 0 or dt > 1 then dt = K.TICK end
  local why = gate()
  if why then
    if C.paused ~= why then
      if C.paused == nil then
        sendQS({ { "cid", C.cid }, { "ev", "pause" }, { "why", why } })
        C.unpumped = C.unpumped + 60
        pumpNow()
      end
      C.paused = why
    end
    C.pausedFor = C.pausedFor + dt
    if C.pausedFor >= K.PAUSE_LIMIT then
      if C.map then endMap("timeout") end
      return finish("pause_limit")
    end
    return schedule()
  end
  if C.paused then
    sendQS({ { "cid", C.cid }, { "ev", "resume" } })
    C.unpumped = C.unpumped + 40
    C.paused, C.pausedFor = nil, 0
  end
  C.active = C.active + dt
  if C.sendFail then return finish("nosend") end
  if C.active >= K.TOTAL_LIMIT then
    if C.map then endMap("timeout") end
    return finish("limit")
  end
  if not C.map then
    if not startMap() then return finish("done") end
  end
  local M = C.map
  if C.active - M.t0Active >= K.MAP_LIMIT then
    endMap("timeout")
    return schedule()
  end
  if M.phase == "request" then
    phaseRequest(M)
  elseif M.phase == "wait_req" then
    if M.reqEvt or C.active - M.reqAt >= K.REQ_WAIT then M.phase = "read" end
  elseif M.phase == "read" then
    phaseRead(M)
  elseif M.phase == "titles" then
    phaseTitles(M)
  elseif M.phase == "load" then
    if phaseLoad(M) then
      endMap((M.nTitles > 0 or #M.ids > 0) and "ok" or "empty")
    end
  end
  schedule()
end

---------------------------------------------------------------------------
-- CP: 수집 확인 (애드온 -> 백엔드 1프레임 + 슬롯 1~2개)
---------------------------------------------------------------------------
local function cpFinish()
  C.cp = nil
  if C.state == "cp" then C.state = "idle" end
end

local function cpLoad()
  local cp = C.cp
  if not cp or C.state ~= "cp" then return end
  local s = S()
  if cp.tries >= 1 then
    -- 두 번째 시도는 다음 슬롯이 아직 비어 있을 때만(질문이 끼어들었으면 포기)
    if s.busy or s.nextSlot ~= cp.slot + cp.tries then return cpFinish() end
    cp.slot2 = s.nextSlot
    s.nextSlot = s.nextSlot + 1
  end
  local n = (cp.tries == 0) and cp.slot or cp.slot2
  cp.tries = cp.tries + 1
  local rec = A.LoadSlot(n)
  if rec and rec.qid == cp.id then
    local st = rec.status
    if type(A.NoteService) == "function" then A.NoteService(rec) end   -- 서비스가 응답했다(기본 탭의 서비스 연결 상태)
    cpFinish()
    if st == "collect" then
      A.CollectStart(rec)
    elseif st == "idle" then
      if rec.nnd == 1 and type(A.NpcNamesFinished) == "function" then A.NpcNamesFinished() end   -- 43절: 남은 NPC 없음
      local again = tonumber(rec.again)
      if again and again >= 10 and again <= 3600 and C.retry < K.RETRY_MAX then
        C.retry = C.retry + 1
        A.After(again, function() A.CollectPoll("again") end)
      end
    end
    return
  end
  if cp.tries >= 2 then
    C.cpDead = true   -- 응답 없음: 구버전 서비스(CP 를 모름). 이 세션에서는 더 묻지 않는다
    return cpFinish()
  end
  A.After(3, cpLoad)
end

local function npcOn() return type(A.NpcNamesEnabled) == "function" and A.NpcNamesEnabled() end

function A.CollectPoll(reason)
  if C.cpDead or C.state ~= "idle" then return false end
  if type(A.NpcNamesBusy) == "function" and A.NpcNamesBusy() then return false end
  if not (A.CollectEnabled() or npcOn()) or not A.CanSend() or not A.CanLoad() then return false end
  local s = S()
  if s.busy or A.SlotsLeft() < K.SLOT_RESERVE then return false end
  A.EnsureSid()
  local n = s.nextSlot
  s.nextSlot = n + 1
  C.cpn = C.cpn + 1
  local id = A.sid .. "-c" .. C.cpn
  C.state = "cp"
  C.cp = { id = id, slot = n, tries = 0 }
  local f = { { "cpid", id }, { "slot", n }, { "cv", 1 } }
  if npcOn() then f[#f+1] = { "nn", 1 } end                       -- 43절: NPC 이름 수집을 켬
  if not A.CollectEnabled() then f[#f+1] = { "qc", 0 } end         -- 제목 수집은 꺼짐(백엔드가 제목 요청을 보내지 않는다)
  A.Emit("CP", f)
  A.Pump()
  A.After(2, cpLoad)
  return true
end

-- HELLO 직후 호출: CP 시각 예약
function A.CollectSchedule()
  if not (A.CollectEnabled() or npcOn()) then return end
  C.retry = 0
  for _, sec in ipairs(K.CP_DELAYS) do
    A.After(sec, function() A.CollectPoll("timer") end)
  end
end

-- 상태 한 줄 (/wfa collect status)
function A.CollectStatusText()
  local en = A.CollectEnabled() and "켜짐" or "꺼짐"
  local st = C.state
  if st == "running" then
    return string.format("수집 %s · 진행 중 지도 %d/%d, 제목 %d%s", en, C.mi or 0, C.maps and #C.maps or 0, C.nTitles or 0,
      C.paused and (" (일시 중지: " .. C.paused .. ")") or "")
  end
  return "수집 " .. en .. " · 대기 중 (이번 세션 제목 " .. (function() local n = 0 for _ in pairs(C.sent) do n = n + 1 end return n end)() .. "개)"
end

function A.CollectSetEnabled(on)
  local st = A.StateSettings()
  st.collect = on and true or false
  if not on and C.state == "running" then
    if C.map then endMap("timeout") end
    finish("off")
  end
end
