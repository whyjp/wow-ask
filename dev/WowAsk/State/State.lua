-- WowAsk State: 플레이어 상태 기억 (계약 17절)
-- pid, 카테고리 수집기, STATE 프레임(조각/묶음/pump), 이벤트 dirty/버전, 접속 시 밀기, 슬롯 want 처리, 비행 경로 누적.
-- 수집하지 않는 것: 캐릭터명, 서버명, 길드, 파티원 이름, 친구, 채팅, 우편, 경매, 계정.
local _, A = ...

A.STATE_PART_RAW = 2800     -- 조각당 원문 바이트
A.STATE_FRAME_MAX = 3500    -- 이스케이프 후 프레임 전체
A.STATE_MAX_PARTS = 40
A.STATE_BATCH = 4           -- 묶음당 카테고리
A.STATE_BATCH_GAP = 2       -- 묶음 사이 초
A.STATE_PUSH_DELAY = 8      -- HELLO 뒤 밀기 시작
A.STATE_RESEND_SEC = 1800   -- sentAt 30분 이내면 다시 보내지 않음(변경 없을 때)
A.STATE_DEBOUNCE = 1
A.STATE_FRAME_MS = 6        -- 큰 카테고리 수집·직렬화의 프레임당 시간 예산

-- 수집·직렬화 루프 안에서 부른다: 이번 프레임 예산을 넘으면 다음 프레임으로 양보(코루틴 안일 때만)
function A.StateYield()
  if not A.stateInCo then return end
  if A.Ms() - (A.stateFrameStart or 0) > A.STATE_FRAME_MS then
    coroutine.yield()
  end
end

---------------------------------------------------------------------------
-- 공용
---------------------------------------------------------------------------
local function num(v) if type(v) == "number" and v == v and v > -1e12 and v < 1e12 then return v end return nil end
local function int(v) v = num(v); if v then return math.floor(v + 0.5) end return nil end
local function str(v) if type(v) == "string" and v ~= "" then return v end return nil end
local function ret1(ok, a) if ok then return a end return nil end
local function fexists(path) return type(A.Lookup(path)) == "function" end

local function wcall(obj, method, ...)
  if obj == nil then return false end
  local okm, f = pcall(function() return obj[method] end)
  if not okm or type(f) ~= "function" then return false end
  return A.Filter(pcall(f, obj, ...))
end

---------------------------------------------------------------------------
-- pid = UnitGUID("player") 의 FNV-1a 32비트 해시 8자리 16진 (GUID 자체는 보내지 않는다)
---------------------------------------------------------------------------
local function xor8(a, b)
  local r, p = 0, 1
  for _ = 1, 8 do
    local x, y = a % 2, b % 2
    if x ~= y then r = r + p end
    a, b, p = math.floor(a / 2), math.floor(b / 2), p * 2
  end
  return r
end

function A.Fnv1a(s)
  local h = 2166136261
  for i = 1, string.len(s) do
    local low = h % 256
    h = h - low + xor8(low, string.byte(s, i))
    -- h * 16777619 mod 2^32, 16777619 = 2^24 + 403 (정밀도 유지)
    h = ((h % 256) * 16777216 + h * 403) % 4294967296
  end
  return string.format("%08x", h)
end

function A.Pid()
  if A.pid ~= nil then return A.pid or nil end
  local ok, guid = A.CallG("UnitGUID", "player")
  if ok and str(guid) then A.pid = A.Fnv1a(guid) else A.pid = false end
  return A.pid or nil
end

function A.CharDB()
  local pid = A.Pid() or "nopid"
  local db = A.DB()
  db.chars = type(db.chars) == "table" and db.chars or {}
  local c = db.chars[pid]
  if type(c) ~= "table" then c = {}; db.chars[pid] = c end
  c.ver = type(c.ver) == "table" and c.ver or {}
  c.sentAt = type(c.sentAt) == "table" and c.sentAt or {}
  c.sentVer = type(c.sentVer) == "table" and c.sentVer or {}
  c.taxi = type(c.taxi) == "table" and c.taxi or {}
  return c
end

---------------------------------------------------------------------------
-- 카테고리 카탈로그 (1·2단계 모두 기본 켜짐. 저장된 선택이 있으면 그 값을 쓴다)
-- 수집기는 레코드 목록(각 레코드 = 필드 배열)을 돌려준다. nil = 이 클라이언트에서 불가(조용히 생략).
---------------------------------------------------------------------------
local C = {}
A.STATE_CATS = {}
-- ko(이름)·note(갱신 안내)는 화면 문구의 한국어 원문이다. 보일 때 A.L(c.ko), A.L(c.note)
local function cat(name, ko, tier, fn, note)
  local c = { name = name, ko = ko, tier = tier, collect = fn, note = note }
  A.STATE_CATS[#A.STATE_CATS+1] = c
  C[name] = c
end

-- quests: id,lv,done,zone,title,obj
local function objectives(qid)
  if not fexists("C_QuestLog.GetQuestObjectives") then return "" end
  local ok, list = A.CallP("C_QuestLog.GetQuestObjectives", qid)
  if not ok or type(list) ~= "table" then return "" end
  local parts = {}
  for i = 1, #list do
    local o = list[i]
    local t = type(o) == "table" and str(A.Field(o, "text")) or nil
    if t then parts[#parts+1] = t end
  end
  return A.Utf8Truncate(table.concat(parts, "; "), 120)
end

-- 퀘스트 일지 읽기(상태 수집 quests 와 UI/QuestPicker.lua 가 함께 쓴다): 레코드 { id, lv, done, zone, title, obj }, 일지를 읽을 수 없으면 nil.
-- 둘째 반환값 collapsed: 접힌 지역 헤더가 있으면 true(클래식 계열은 접힌 헤더 아래 퀘스트를 열거하지 않을 수 있다 [미검증]). 일지 상태를 바꾸는 호출(ExpandQuestHeader 등)은 쓰지 않는다.
-- zone 은 일지의 지역 헤더 이름. withObj=false 면 퀘스트마다 목표 문구(obj)를 읽는 호출을 하지 않는다(obj = "").
local function readQuestLog(withObj)
  local n = int(ret1(A.CallP("C_QuestLog.GetNumQuestLogEntries"))) or int(ret1(A.CallG("GetNumQuestLogEntries")))
  if not n then return nil end
  local out, zone, collapsed = {}, "", false
  if fexists("C_QuestLog.GetInfo") then
    for i = 1, math.min(n, 200) do
      A.StateYield()
      local ok, info = A.CallP("C_QuestLog.GetInfo", i)
      if ok and type(info) == "table" then
        local title = str(A.Field(info, "title"))
        if A.Field(info, "isHeader") == true then
          zone = title or ""
          if A.Field(info, "isCollapsed") == true then collapsed = true end
        elseif title then
          local id = int(A.Field(info, "questID")) or 0
          local done = A.Field(info, "isComplete")
          out[#out+1] = { id, int(A.Field(info, "level")) or 0, (done == true or done == 1) and 1 or 0, zone, title,
                          (withObj and id > 0) and objectives(id) or "" }
        end
      end
    end
  elseif A.G("GetQuestLogTitle") then
    for i = 1, math.min(n, 200) do
      A.StateYield()
      local ok, title, level, _, isHeader, isCollapsedHeader, isComplete, _, questID = A.CallG("GetQuestLogTitle", i)
      if ok and str(title) then
        if isHeader == true or isHeader == 1 then
          zone = title
          if isCollapsedHeader == true or isCollapsedHeader == 1 then collapsed = true end
        else
          local id = int(questID) or 0
          out[#out+1] = { id, int(level) or 0, (isComplete == true or isComplete == 1) and 1 or 0, zone, title,
                          (withObj and id > 0) and objectives(id) or "" }
        end
      end
    end
  else
    return nil
  end
  return out, collapsed
end

cat("quests", A.N("진행 중 퀘스트"), 1, function() local recs = readQuestLog(true); return recs end)

-- UI 클릭에서 부른다: 상태 수집 코루틴이 아닌 곳이므로 중간에 양보(A.StateYield)하지 않도록 플래그를 잠시 내린다.
function A.QuestLogRecords()
  local inCo = A.stateInCo
  A.stateInCo = false
  local ok, res, collapsed = pcall(readQuestLog, false)
  A.stateInCo = inCo
  if ok then return res, collapsed end
  A.ReportError(res)
  return nil
end

-- quest_pois: 로그 퀘스트별 게임이 아는 다음 목표 위치 questID,mapID,x,y,text
-- C_QuestLog.GetNextWaypoint(questID) -> mapID, x, y. x,y 가 둘 다 0~1 이면 비율로 보고 ×100, 이미 0~100 이면 그대로.
-- (0,0)·범위 밖·mapID 없음·시크릿은 생략. text = GetNextWaypointText (120자, 없으면 빈 값)
function A.NormalizeXY(x, y)
  if type(x) ~= "number" or type(y) ~= "number" or x ~= x or y ~= y then return nil end
  if x < 0 or y < 0 then return nil end
  if x <= 1 and y <= 1 then x, y = x * 100, y * 100 end
  if x > 100 or y > 100 or (x == 0 and y == 0) then return nil end
  return math.floor(x * 10 + 0.5) / 10, math.floor(y * 10 + 0.5) / 10
end

local function logQuestIds()
  local ids = {}
  local n = int(ret1(A.CallP("C_QuestLog.GetNumQuestLogEntries"))) or int(ret1(A.CallG("GetNumQuestLogEntries")))
  if not n then return nil end
  if fexists("C_QuestLog.GetInfo") then
    for i = 1, math.min(n, 200) do
      A.StateYield()
      local ok, info = A.CallP("C_QuestLog.GetInfo", i)
      if ok and type(info) == "table" and A.Field(info, "isHeader") ~= true then
        local id = int(A.Field(info, "questID"))
        if id and id > 0 then ids[#ids+1] = id end
      end
    end
  elseif A.G("GetQuestLogTitle") then
    for i = 1, math.min(n, 200) do
      A.StateYield()
      local ok, _, _, _, isHeader, _, _, _, questID = A.CallG("GetQuestLogTitle", i)
      if ok and not (isHeader == true or isHeader == 1) and int(questID) and int(questID) > 0 then ids[#ids+1] = int(questID) end
    end
  else
    return nil
  end
  return ids
end

-- 현재 지도와 상위 지도(최대 3단계, C_Map.GetMapInfo(map).parentMapID)
function A.MapChain(map)
  local chain = {}
  local seen = {}
  local cur = map
  for _ = 1, 4 do
    if not cur or seen[cur] then break end
    seen[cur] = true
    chain[#chain+1] = cur
    local ok, info = A.CallP("C_Map.GetMapInfo", cur)
    local parent = (ok and type(info) == "table") and int(A.Field(info, "parentMapID")) or nil
    if not parent or parent <= 0 then break end
    cur = parent
  end
  return chain
end

-- C_QuestLog.GetQuestsOnMap(map) -> { [questID] = {x, y} } (지도 위 퀘스트 표시 좌표)
function A.QuestsOnMap(map)
  local out = {}
  if not map then return out end
  local ok, list = A.CallP("C_QuestLog.GetQuestsOnMap", map)
  if not ok or type(list) ~= "table" then return out end
  for i = 1, math.min(#list, 200) do
    local e = list[i]
    if type(e) == "table" then
      local id = int(A.Field(e, "questID"))
      if id then out[id] = { A.Field(e, "x"), A.Field(e, "y") } end
    end
  end
  return out
end

-- 퀘스트 하나의 목표 위치: GetNextWaypoint(wp) -> GetNextWaypointForMap(현재+상위 지도, wpm) -> GetQuestsOnMap(poi)
function A.QuestPoi(id, chain, onMap, cur)
  local ok, map, x, y = A.CallP("C_QuestLog.GetNextWaypoint", id)
  map = ok and int(map) or nil
  local nx, ny = A.NormalizeXY(x, y)
  if map and map > 0 and nx then return map, nx, ny, "wp" end
  if fexists("C_QuestLog.GetNextWaypointForMap") then
    for _, m in ipairs(chain) do
      local ok2, wx, wy = A.CallP("C_QuestLog.GetNextWaypointForMap", id, m)
      local ax, ay = A.NormalizeXY(ok2 and wx or nil, ok2 and wy or nil)
      if ax then return m, ax, ay, "wpm" end
    end
  end
  local p = onMap[id]
  if p and cur then
    local ax, ay = A.NormalizeXY(p[1], p[2])
    if ax then return cur, ax, ay, "poi" end
  end
  return nil
end

---------------------------------------------------------------------------
-- 지도 순회 (인게임 진단 [관찰]: 이 빌드에서 GetNextWaypoint 계열은 비고 GetQuestsOnMap 만 값을 준다).
-- 순서: 현재 지도 + 상위 3단계 -> 같은 대륙의 지역 지도 -> 다른 대륙(과 그 지역). 퀘스트마다 가장 작은 지도
-- (mapType 이 큰 쪽: 지역 > 대륙)의 핀을 채택한다. 결과는 세션 캐시(questID -> map,x,y,rank,t; SV 에 저장 안 함).
-- 전체 순회: 접속 후(로그인 푸시) / 퀘스트 수락·포기·완료 / want 요청 때만, 최소 10분 간격. 그 밖(지도 이동,
-- 로그 갱신)은 현재 지도 사슬만. 상태 수집 코루틴 안에서 돌아 프레임당 6ms 예산·전투 중 보류를 그대로 따른다.
---------------------------------------------------------------------------
A.POI_FULL_MIN_SEC = 600
A.POI_MAX_MAPS = 400
A.poiCache = {}
A.poiStats = nil
A.poiFullWanted = false

-- Enum.UIMapType: Cosmic 0, World 1, Continent 2, Zone 3, Dungeon 4, Micro 5, Orphan 6(지역급으로 본다)
local MAP_RANK = { [0] = 0, [1] = 1, [2] = 2, [3] = 3, [4] = 4, [5] = 5, [6] = 3 }

local function mapType(map)
  local ok, info = A.CallP("C_Map.GetMapInfo", map)
  if ok and type(info) == "table" then return int(A.Field(info, "mapType")), int(A.Field(info, "parentMapID")) end
  return nil
end

local function enumMapType(name, default)
  local v = A.Lookup("Enum.UIMapType." .. name)
  return int(v) or default
end

local function childMaps(map, mtype, all)
  local ok, list
  if mtype ~= nil then ok, list = A.CallP("C_Map.GetMapChildrenInfo", map, mtype, all)
  else ok, list = A.CallP("C_Map.GetMapChildrenInfo", map) end
  local out = {}
  if not ok or type(list) ~= "table" then return out end
  for i = 1, math.min(#list, 300) do
    local e = list[i]
    local id = type(e) == "table" and int(A.Field(e, "mapID")) or nil
    if id and id > 0 then out[#out+1] = id end
  end
  return out
end

-- 순회할 지도 목록 (full 이 아니면 현재 지도 사슬만)
function A.PoiMapOrder(cur, full)
  local order, seen = {}, {}
  local function add(m) if m and not seen[m] and #order < A.POI_MAX_MAPS then seen[m] = true; order[#order+1] = m end end
  local chain = cur and A.MapChain(cur) or {}
  for _, m in ipairs(chain) do add(m) end
  if not full or not fexists("C_Map.GetMapChildrenInfo") then return order end
  local ZONE, CONT = enumMapType("Zone", 3), enumMapType("Continent", 2)
  local cont, world
  for _, m in ipairs(chain) do
    local t = mapType(m)
    if t == CONT and not cont then cont = m end
    if t == 1 and not world then world = m end
  end
  local function zonesOf(c)
    local list = childMaps(c, ZONE, true)
    if #list > 0 then for _, z in ipairs(list) do add(z) end; return end
    -- 필터 인자를 무시하는 클라이언트: 하위 지도를 직접 3단계까지 내려간다
    local frontier = { c }
    for _ = 1, 3 do
      local nextF = {}
      for _, f in ipairs(frontier) do
        A.StateYield()
        for _, k in ipairs(childMaps(f)) do if not seen[k] then add(k); nextF[#nextF+1] = k end end
      end
      frontier = nextF
      if #frontier == 0 then break end
    end
  end
  if cont then
    zonesOf(cont)
    if not world then local _, parent = mapType(cont); world = parent end
  end
  if world then
    for _, c in ipairs(childMaps(world, CONT, false)) do
      if c ~= cont then add(c); zonesOf(c) end
    end
  end
  return order
end

-- 순회해서 세션 캐시를 갱신하고 요약(A.poiStats)을 남긴다
function A.PoiScan(ids, cur, full)
  local t0 = A.Ms()
  local inLog = {}
  for _, id in ipairs(ids) do inLog[id] = true end
  local maps = A.PoiMapOrder(cur, full)
  local found, visited, perMap = {}, {}, {}
  if fexists("C_QuestLog.GetQuestsOnMap") then
    for _, map in ipairs(maps) do
      A.StateYield()
      visited[map] = true
      local rank = MAP_RANK[mapType(map) or -1] or 0
      for id, p in pairs(A.QuestsOnMap(map)) do
        if inLog[id] then
          local x, y = A.NormalizeXY(p[1], p[2])
          if x then
            perMap[map] = (perMap[map] or 0) + 1
            local f = found[id]
            if not f or rank > f.rank then found[id] = { map = map, x = x, y = y, rank = rank } end
          end
        end
      end
    end
  end
  local now = A.Now()
  for id, c in pairs(A.poiCache) do
    -- 로그에 없는 퀘스트, 다시 본 지도에서 핀이 사라진 퀘스트는 버린다
    if not inLog[id] or (visited[c.map] and not found[id]) then A.poiCache[id] = nil end
  end
  for id, f in pairs(found) do
    local c = A.poiCache[id]
    if not c or visited[c.map] or f.rank >= c.rank then
      A.poiCache[id] = { map = f.map, x = f.x, y = f.y, rank = f.rank, t = now }
    end
  end
  local n = 0
  for _ in pairs(A.poiCache) do n = n + 1 end
  A.poiStats = { full = full and true or false, found = n, log = #ids, maps = #maps, perMap = perMap, ms = A.Ms() - t0, t = now }
  return A.poiStats
end

-- 전체 순회 요청 (10분 간격은 수집 때 판정, force 는 /wfa poi all)
function A.PoiRequestFull(force)
  A.poiFullWanted = true
  if force then A.poiForce = true end
end

local function poiWantFull()
  if not A.poiFullWanted then return false end
  if A.poiForce or not A.poiLastFull or A.Now() - A.poiLastFull >= A.POI_FULL_MIN_SEC then
    A.poiFullWanted, A.poiForce = false, false
    A.poiLastFull = A.Now()
    return true
  end
  return false
end

cat("quest_pois", A.N("퀘스트 위치"), 1, function()
  if not fexists("C_QuestLog.GetNextWaypoint") and not fexists("C_QuestLog.GetQuestsOnMap") then return nil end
  local ids = logQuestIds()
  if not ids then return nil end
  local cur = int(ret1(A.CallP("C_Map.GetBestMapForUnit", "player")))
  local chain = cur and A.MapChain(cur) or {}
  A.PoiScan(ids, cur, poiWantFull())
  local out = {}
  for _, id in ipairs(ids) do
    A.StateYield()
    -- NextWaypoint 계열은 값이 있을 때만(wp/wpm), 없으면 순회 캐시(poi). 핀이 없는 퀘스트는 레코드에서 뺀다
    local map, nx, ny, src = A.QuestPoi(id, chain, {}, nil)
    if not map then
      local c = A.poiCache[id]
      if c then map, nx, ny, src = c.map, c.x, c.y, "poi" end
    end
    if map then
      local t = str(ret1(A.CallP("C_QuestLog.GetNextWaypointText", id))) or ""
      -- 레코드: questID,mapID,x,y,text,src (src = wp | wpm | poi, 6번째 칸)
      out[#out+1] = { id, map, nx, ny, A.Utf8Truncate(t, 120), src }
    end
  end
  if type(A.poiOnDone) == "function" then
    local f = A.poiOnDone
    A.poiOnDone = nil
    pcall(f)
  end
  return out
end)
-- quests_done: 범위 압축 "100-250" / "300" (최대 6000개)
function A.CompressRanges(ids)
  table.sort(ids)
  local out, i = {}, 1
  while i <= #ids do
    local a = ids[i]
    local b = a
    while i < #ids and (ids[i + 1] == b + 1 or ids[i + 1] == b) do i = i + 1; b = ids[i] end
    out[#out+1] = { (a == b) and tostring(a) or (a .. "-" .. b) }
    i = i + 1
  end
  return out
end

cat("quests_done", A.N("완료한 퀘스트"), 1, function()
  if not fexists("C_QuestLog.GetAllCompletedQuestIDs") then return nil end
  local ok, list = A.CallP("C_QuestLog.GetAllCompletedQuestIDs")
  if not ok or type(list) ~= "table" then return nil end
  local ids = {}
  for i = 1, #list do
    if i % 200 == 0 then A.StateYield() end
    local v = list[i]
    if A.Pub(v) and int(v) and int(v) > 0 then ids[#ids+1] = int(v) end
    if #ids >= 6000 then break end
  end
  return A.CompressRanges(ids)
end)

-- taxi: 저장본 (TAXIMAP_OPENED 에서 누적) nodeID,name,map
cat("taxi", A.N("비행 경로"), 1, function()
  local out = {}
  local keys = {}
  for k in pairs(A.CharDB().taxi) do keys[#keys+1] = k end
  table.sort(keys, function(a, b) return tostring(a) < tostring(b) end)
  for _, k in ipairs(keys) do
    local t = A.CharDB().taxi[k]
    if type(t) == "table" then out[#out+1] = { t.id or 0, t.name or "", t.map or 0 } end
  end
  return out
end, A.N("비행 관리인에게 말을 걸면 갱신됩니다"))

-- skills: name,rank,max,kind
local SKILL_KIND = { ["Professions"] = "prof", ["전문 기술"] = "prof", ["Secondary Skills"] = "secondary", ["보조 기술"] = "secondary",
                     ["Weapon Skills"] = "weapon", ["무기 기술"] = "weapon" }
cat("skills", A.N("기술 숙련"), 1, function()
  local out, seen, any = {}, {}, false
  if A.G("GetProfessions") and A.G("GetProfessionInfo") then
    any = true
    local ok, p1, p2, p3, p4, p5, p6 = A.CallG("GetProfessions")
    if ok then
      for _, idx in ipairs({ p1 or false, p2 or false, p3 or false, p4 or false, p5 or false, p6 or false }) do
        if num(idx) then
          local ok2, name, _, rank, max = A.CallG("GetProfessionInfo", idx)
          if ok2 and str(name) and not seen[name] then seen[name] = true; out[#out+1] = { name, int(rank) or 0, int(max) or 0, "prof" } end
        end
      end
    end
  end
  if A.G("GetNumSkillLines") and A.G("GetSkillLineInfo") then
    any = true
    local n = int(ret1(A.CallG("GetNumSkillLines"))) or 0
    local kind = "other"
    for i = 1, math.min(n, 120) do
      local ok, name, isHeader, _, rank, _, _, max = A.CallG("GetSkillLineInfo", i)
      if ok and str(name) then
        if isHeader == true or isHeader == 1 then kind = SKILL_KIND[name] or "other"
        elseif not seen[name] then seen[name] = true; out[#out+1] = { name, int(rank) or 0, int(max) or 0, kind } end
      end
    end
  end
  if not any then return nil end
  return out
end)

-- spells: 알고 있는 기술 ID (최대 3000)
cat("spells", A.N("알고 있는 기술"), 1, function()
  local out, seen = {}, {}
  local function add(id) id = int(id); if id and id > 0 and not seen[id] and #out < 3000 then seen[id] = true; out[#out+1] = { id } end end
  if fexists("C_SpellBook.GetNumSpellBookSkillLines") and fexists("C_SpellBook.GetSpellBookItemInfo") then
    local bank = A.Field(A.Lookup("Enum.SpellBookSpellBank"), "Player") or 0
    local n = int(ret1(A.CallP("C_SpellBook.GetNumSpellBookSkillLines"))) or 0
    for l = 1, math.min(n, 40) do
      local ok, info = A.CallP("C_SpellBook.GetSpellBookSkillLineInfo", l)
      if ok and type(info) == "table" then
        local off, cnt = int(A.Field(info, "itemIndexOffset")) or 0, int(A.Field(info, "numSpellBookItems")) or 0
        for i = off + 1, off + math.min(cnt, 300) do
          A.StateYield()
          local ok2, it = A.CallP("C_SpellBook.GetSpellBookItemInfo", i, bank)
          if ok2 and type(it) == "table" then add(A.Field(it, "spellID") or A.Field(it, "actionID")) end
        end
      end
    end
    return out
  end
  if A.G("GetNumSpellTabs") and A.G("GetSpellTabInfo") and A.G("GetSpellBookItemInfo") then
    local n = int(ret1(A.CallG("GetNumSpellTabs"))) or 0
    for t = 1, math.min(n, 12) do
      local ok, _, _, off, cnt = A.CallG("GetSpellTabInfo", t)
      off, cnt = int(off) or 0, int(cnt) or 0
      if ok then
        for i = off + 1, off + math.min(cnt, 300) do
          A.StateYield()
          local ok2, kind, id = A.CallG("GetSpellBookItemInfo", i, "spell")
          if ok2 and kind == "SPELL" then add(id) end
        end
      end
    end
    return out
  end
  return nil
end)

-- talents: "t,<트리 이름>,<미사용>" + "n,<nodeID>,<rank>" (최대 300)
cat("talents", A.N("특성"), 1, function()
  if not fexists("C_ClassTalents.GetActiveConfigID") or not fexists("C_Traits.GetConfigInfo") then return nil end
  local out = {}
  local specName = ""
  local idx = int(ret1(A.CallP("C_SpecializationInfo.GetSpecialization")))
  if idx and idx > 0 then
    local ok, _, name = A.CallP("C_SpecializationInfo.GetSpecializationInfo", idx)
    specName = (ok and str(name)) or ""
  end
  local unspent = 0
  local okU, _, cp, sp = A.CallP("C_ClassTalents.HasUnspentTalentPoints")
  if okU then unspent = (int(cp) or 0) + (int(sp) or 0) end
  out[1] = { "t", specName, unspent }
  local cfg = int(ret1(A.CallP("C_ClassTalents.GetActiveConfigID")))
  if not cfg then return out end
  local ok, info = A.CallP("C_Traits.GetConfigInfo", cfg)
  local trees = (ok and type(info) == "table") and A.Field(info, "treeIDs") or nil
  if type(trees) ~= "table" then return out end
  -- HasUnspentTalentPoints 가 남은 포인트를 0 으로 주는 클라이언트가 있어(관찰), 트리 통화의 quantity 로 보정한다(큰 쪽을 쓴다)
  if fexists("C_Traits.GetTreeCurrencyInfo") then
    local cu = 0
    for t = 1, #trees do
      local okc, cur = A.CallP("C_Traits.GetTreeCurrencyInfo", cfg, int(trees[t]), false)
      if okc and type(cur) == "table" then
        for i = 1, math.min(#cur, 8) do
          local q = type(cur[i]) == "table" and int(A.Field(cur[i], "quantity")) or nil
          if q and q > 0 and q < 200 then cu = cu + q end
        end
      end
    end
    if cu > unspent then out[1][3] = cu end
  end
  for t = 1, #trees do
    local tree = int(trees[t])
    local okn, nodes = A.CallP("C_Traits.GetTreeNodes", tree)
    if okn and type(nodes) == "table" then
      for i = 1, #nodes do
        local nid = int(nodes[i])
        if nid then
          local okI, ni = A.CallP("C_Traits.GetNodeInfo", cfg, nid)
          local rank = (okI and type(ni) == "table") and (int(A.Field(ni, "ranksPurchased")) or int(A.Field(ni, "currentRank"))) or nil
          if rank and rank > 0 then out[#out+1] = { "n", nid, rank } end
          if #out > 300 then return out end
        end
      end
    end
  end
  return out
end)

-- equipment: slot,itemID,enchant,gems(공백 구분) + "ilvl,<평균>"
cat("equipment", A.N("장비"), 1, function()
  if not A.G("GetInventoryItemID") then return nil end
  local out = {}
  for slot = 1, 19 do
    local id = int(ret1(A.CallG("GetInventoryItemID", "player", slot)))
    if id and id > 0 then
      local enchant, gems = "", ""
      local link = str(ret1(A.CallG("GetInventoryItemLink", "player", slot)))
      if link then
        -- item:<id>:<enchant>:<gem1>:<gem2>:<gem3>:<gem4>
        local e, g1, g2, g3, g4 = string.match(link, "item:%d+:(%d*):(%d*):(%d*):(%d*):(%d*)")
        enchant = (e and e ~= "" and e ~= "0") and e or ""
        local gs = {}
        for _, g in ipairs({ g1 or "", g2 or "", g3 or "", g4 or "" }) do if g ~= "" and g ~= "0" then gs[#gs+1] = g end end
        gems = table.concat(gs, " ")
      end
      out[#out+1] = { slot, id, enchant, gems }
    end
  end
  if A.G("GetAverageItemLevel") then
    local ok, avg, eq = A.CallG("GetAverageItemLevel")
    local v = ok and (num(eq) or num(avg)) or nil
    if v and v > 0 then out[#out+1] = { "ilvl", math.floor(v + 0.5), "", "" } end
  end
  return out
end)

-- stats: name,value
cat("stats", A.N("능력치"), 1, function()
  local out = {}
  local names = { "str", "agi", "sta", "int", "spi" }
  if A.G("UnitStat") then
    for i = 1, 5 do
      local ok, _, eff = A.CallG("UnitStat", "player", i)
      if ok and num(eff) then out[#out+1] = { names[i], int(eff) } end
    end
  end
  if A.G("UnitAttackPower") then
    local ok, base, pos, neg = A.CallG("UnitAttackPower", "player")
    if ok and num(base) then out[#out+1] = { "ap", int(base + (num(pos) or 0) + (num(neg) or 0)) } end
  end
  if A.G("UnitArmor") then
    local ok, _, eff = A.CallG("UnitArmor", "player")
    if ok and num(eff) then out[#out+1] = { "armor", int(eff) } end
  end
  local hp = int(ret1(A.CallG("UnitHealthMax", "player")))
  if hp then out[#out+1] = { "hpmax", hp } end
  local pw = int(ret1(A.CallG("UnitPowerMax", "player")))
  if pw then out[#out+1] = { "powmax", pw } end
  if #out == 0 then return nil end
  return out
end)

-- reputation: factionID,standing,value,max,name,grade,total,parent,flags  (앞 4개는 기존 형식)
--   standing = 단계 번호 1~8(내부 비교용, 낮음 ... 8=확고한 동맹), value = 단계 안에서 쌓은 값, max = 그 단계의 폭, total = 절대 평판 수치,
--   grade = 게임 UI 와 같은 단계 이름(FACTION_STANDING_LABELn), parent = 평판 창의 머리글,
--   flags = w(전쟁 중) i(비활성) f(grade 가 클라이언트 문자열이 아니라 아래 내장 표. 백엔드가 fallback 으로 표시)
--   x,<전체 진영 수>,<보낸 수> 한 줄은 상한 때문에 잘렸다는 표시(맨 끝). 행이 없거나 읽을 수 있는 진영이 0개면 보내지 않는다(저장된 값을 빈 목록으로 덮지 않음).
-- API: C_Reputation.GetNumFactions/GetFactionDataByIndex(포에버 클라이언트 형태, 갓존슨·Questie 가 쓰는 쪽)를 먼저 쓰고,
--      없으면 구형 전역 GetNumFactions/GetFactionInfo. 접힌 머리글은 펼쳐 읽고 읽은 뒤 원래대로 접는다.
A.REP_MAX = 120               -- 보내는 진영 상한(넘으면 높은 단계, 높은 값 순으로 남김)
A.REP_ROWS = 600              -- 평판 창 행 순회 상한
A.REP_GUILD_ID = 1168         -- 길드 평판은 길드 이름이 들어가므로 제외
-- 전역 문자열이 없을 때만 쓰는 한국어 표. 값은 tools/wowf_ask/wask/rep_standing.py STANDING_KO 와 같아야 한다(시험이 대조). 출처: 갓존슨 단계 표 [관찰], 1~3 과 4 는 [미검증]
local REP_STANDING_KO = { "매우 적대적", "적대적", "약간 적대적", "중립적", "약간 우호적", "우호적", "매우 우호적", "확고한 동맹" }

-- 단계 이름과 출처(true = 클라이언트 문자열이 아니라 내장 표)
local function repStanding(id, female)
  if not id or id < 1 or id > 8 then return "", false end
  local s
  if female then s = str(A.G("FACTION_STANDING_LABEL" .. id .. "_FEMALE")) end
  s = s or str(A.G("FACTION_STANDING_LABEL" .. id))
  if s then return s, false end
  return REP_STANDING_KO[id], true
end

local function repCount()
  if fexists("C_Reputation.GetNumFactions") then
    local n = int(ret1(A.CallP("C_Reputation.GetNumFactions")))
    if n then return n end
  end
  if A.G("GetNumFactions") then return int(ret1(A.CallG("GetNumFactions"))) end
  return nil
end

local function isTrue(v) return v == true or v == 1 end

-- 평판 창 한 행. 없거나 읽을 수 없으면 nil
local function repRow(i)
  if fexists("C_Reputation.GetFactionDataByIndex") then
    local ok, d = A.CallP("C_Reputation.GetFactionDataByIndex", i)
    if ok and type(d) == "table" then
      return { name = str(A.Field(d, "name")), standing = int(A.Field(d, "reaction")),
               bmin = int(A.Field(d, "currentReactionThreshold")), bmax = int(A.Field(d, "nextReactionThreshold")),
               value = int(A.Field(d, "currentStanding")), atWar = isTrue(A.Field(d, "atWarWith")),
               header = isTrue(A.Field(d, "isHeader")), collapsed = isTrue(A.Field(d, "isCollapsed")),
               hasRep = isTrue(A.Field(d, "isHeaderWithRep")), id = int(A.Field(d, "factionID")) }
    end
    if ok then return nil end
  end
  if A.G("GetFactionInfo") then
    local ok, name, _, standing, bmin, bmax, value, atWar, _, isHeader, isCollapsed, hasRep, _, _, factionID = A.CallG("GetFactionInfo", i)
    if ok and (str(name) or int(factionID)) then
      return { name = str(name), standing = int(standing), bmin = int(bmin), bmax = int(bmax), value = int(value),
               atWar = isTrue(atWar), header = isTrue(isHeader), collapsed = isTrue(isCollapsed), hasRep = isTrue(hasRep),
               id = int(factionID) }
    end
  end
  return nil
end

local function repInactive(i)
  if fexists("C_Reputation.IsFactionActive") then
    local ok, v = A.CallP("C_Reputation.IsFactionActive", i)
    return ok and v == false
  end
  if A.G("IsFactionInactive") then
    local ok, v = A.CallG("IsFactionInactive", i)
    return ok and isTrue(v)
  end
  return false
end

local function repCanCollapse()
  return fexists("C_Reputation.CollapseFactionHeader") or type(A.G("CollapseFactionHeader")) == "function"
end

-- 머리글 펼침/접힘. 성공 여부
local function repToggle(expand, i)
  local fn = expand and "ExpandFactionHeader" or "CollapseFactionHeader"
  if fexists("C_Reputation." .. fn) then return (A.CallP("C_Reputation." .. fn, i)) end
  if A.G(fn) then return (A.CallG(fn, i)) end
  return false
end

local function repKey(r) return (r.id or 0) .. ":" .. (r.name or "") end

-- expanded: 펼친 머리글 기록(호출자가 만든 표). 도중에 에러가 나도 호출자가 이 표로 복원한다.
local function repScan(expanded)
  local n = repCount()
  if not n or n <= 0 then return nil end
  local female = ret1(A.CallG("UnitSex", "player")) == 3
  local recs, parent, total = {}, "", 0
  local i = 1
  while i <= n and i <= A.REP_ROWS do
    local r = repRow(i)
    if r then
      if r.header then
        parent = r.name or parent
        if r.collapsed and repCanCollapse() and repToggle(true, i) then   -- 다시 접을 수 없으면 펼치지 않는다
          expanded[#expanded+1] = { i = i, key = repKey(r) }
          n = repCount() or n
        end
      end
      if r.id and r.id ~= A.REP_GUILD_ID and r.name and r.value and r.bmin and r.bmax and (not r.header or r.hasRep) then   -- 읽을 수 없는(시크릿) 값은 건너뜀
        local st = r.standing or 0
        local base = r.bmin
        local grade, fallback = repStanding(st, female)
        local flags = (r.atWar and "w" or "") .. (repInactive(i) and "i" or "") .. (fallback and "f" or "")
        total = total + 1
        recs[#recs+1] = { st = st, v = r.value - base, idx = total,
                          rec = { r.id, st, r.value - base, r.bmax - base, r.name, grade,
                                  r.value, r.header and "" or parent, flags } }
      end
    end
    i = i + 1
  end
  return recs, total
end

-- 펼친 머리글을 뒤에서부터 접는다(앞쪽 행 번호가 바뀌지 않고, 안쪽 머리글이 바깥보다 먼저 접힌다).
-- 한 머리글에서 에러가 나도 나머지를 계속하고, 첫 에러를 돌려준다.
local function repRestore(expanded)
  local firstErr
  for k = #expanded, 1, -1 do
    local e = expanded[k]
    local okE, errE = pcall(function()
      local r = repRow(e.i)
      if r and r.header and not r.collapsed and repKey(r) == e.key then repToggle(false, e.i) end
    end)
    if not okE and firstErr == nil then firstErr = errE end
  end
  return firstErr
end

cat("reputation", A.N("평판"), 1, function()
  A.repBusy = true                 -- 펼침/접힘이 쏘는 UPDATE_FACTION 이 다시 수집을 부르지 않게
  local expanded = {}
  local ok, recs, total = pcall(repScan, expanded)
  local okR, errR = pcall(repRestore, expanded)   -- 스캔이 에러로 끝나도 펼친 머리글은 되돌린다
  A.repBusy = false                                -- 어떤 경로에서도 해제
  if #expanded > 0 then A.repMuteUntil = A.Now() + 1 end   -- 펼침/접힘 이벤트가 늦게 도착하는 클라이언트 대비
  if not ok then error(recs, 0) end
  if not okR or errR ~= nil then error(errR, 0) end
  if not recs or #recs == 0 then return nil end  -- API 없음, 아직 준비 전(로그인 직후), 읽을 수 있는 진영 0개: 보내지 않고 want/UPDATE_FACTION 으로 다시
  table.sort(recs, function(a, b)
    if a.st ~= b.st then return a.st > b.st end
    if a.v ~= b.v then return a.v > b.v end
    return a.idx < b.idx
  end)
  local out = {}
  for k = 1, math.min(#recs, A.REP_MAX) do out[k] = recs[k].rec end
  if total > #out then out[#out+1] = { "x", total, #out } end
  return out
end)

-- group: n,<인원> / raid,<0|1> / class,<직업 토큰> (이름 제외)
cat("group", A.N("파티"), 1, function()
  if not A.G("GetNumGroupMembers") then return nil end
  local n = int(ret1(A.CallG("GetNumGroupMembers"))) or 0
  local raid = ret1(A.CallG("IsInRaid")) == true
  local out = { { "n", n }, { "raid", raid and 1 or 0 } }
  local prefix, count = raid and "raid" or "party", raid and n or math.max(0, n - 1)
  for i = 1, math.min(count, 40) do
    local ok, _, token = A.CallG("UnitClass", prefix .. i)
    if ok and str(token) then out[#out+1] = { "class", token } end
  end
  return out
end)

-- buffs: spellID,kind(b|d) (전투 중에는 보내지 않음: 묶음 전송 자체가 비전투)
cat("buffs", A.N("버프"), 1, function()
  if not fexists("C_UnitAuras.GetAuraDataByIndex") then return nil end
  local out = {}
  for _, f in ipairs({ { "HELPFUL", "b" }, { "HARMFUL", "d" } }) do
    for i = 1, 40 do
      local ok, aura = A.CallP("C_UnitAuras.GetAuraDataByIndex", "player", i, f[1])
      if not ok or type(aura) ~= "table" then break end
      local sid = int(A.Field(aura, "spellId"))
      if sid then out[#out+1] = { sid, f[2] } end
    end
  end
  return out
end)

-- 2단계 (기본 켜짐)
cat("bags", A.N("가방"), 2, function()
  if not fexists("C_Container.GetContainerNumSlots") or not fexists("C_Container.GetContainerItemInfo") then return nil end
  local counts, order = {}, {}
  for bag = 0, 4 do
    local slots = int(ret1(A.CallP("C_Container.GetContainerNumSlots", bag))) or 0
    for s = 1, math.min(slots, 40) do
      A.StateYield()
      local ok, info = A.CallP("C_Container.GetContainerItemInfo", bag, s)
      if ok and type(info) == "table" then
        local id, c = int(A.Field(info, "itemID")), int(A.Field(info, "stackCount")) or 1
        if id then
          if not counts[id] then order[#order+1] = id; counts[id] = 0 end
          counts[id] = counts[id] + c
        end
      end
    end
  end
  local out = {}
  for i = 1, math.min(#order, 300) do out[#out+1] = { order[i], counts[order[i]] } end
  return out
end)

cat("money", A.N("소지금"), 2, function()
  if not A.G("GetMoney") then return nil end
  local v = int(ret1(A.CallG("GetMoney")))
  if not v then return nil end
  return { { v } }
end)

cat("currency", A.N("화폐"), 2, function()
  if not fexists("C_CurrencyInfo.GetCurrencyListSize") or not fexists("C_CurrencyInfo.GetCurrencyListInfo") then return nil end
  local n = int(ret1(A.CallP("C_CurrencyInfo.GetCurrencyListSize"))) or 0
  local out = {}
  for i = 1, math.min(n, 100) do
    if i % 50 == 0 then A.StateYield() end
    local ok, info = A.CallP("C_CurrencyInfo.GetCurrencyListInfo", i)
    if ok and type(info) == "table" and A.Field(info, "isHeader") ~= true then
      local id = int(A.Field(info, "currencyID"))
      local q = int(A.Field(info, "quantity"))
      if q then out[#out+1] = { id or 0, q, str(A.Field(info, "name")) or "" } end
    end
  end
  return out
end)

cat("recipes", A.N("제작법"), 2, function()
  local r = A.CharDB().recipes
  if type(r) ~= "table" then return {} end
  local out = {}
  for i = 1, math.min(#r, 3000) do out[#out+1] = { r[i] } end
  return out
end, A.N("제작 창을 열면 갱신됩니다"))

cat("instances", A.N("귀속 던전"), 2, function()
  if not A.G("GetNumSavedInstances") or not A.G("GetSavedInstanceInfo") then return nil end
  local n = int(ret1(A.CallG("GetNumSavedInstances"))) or 0
  local out = {}
  for i = 1, math.min(n, 50) do
    if i % 50 == 0 then A.StateYield() end
    local ok, name, _, reset, _, locked, _, _, _, _, diffName = A.CallG("GetSavedInstanceInfo", i)
    if ok and str(name) then out[#out+1] = { name, str(diffName) or "", int(reset) or 0, (locked == true) and 1 or 0 } end
  end
  return out
end)

cat("mounts", A.N("탈것"), 2, function()
  if not fexists("C_MountJournal.GetMountIDs") or not fexists("C_MountJournal.GetMountInfoByID") then return nil end
  local ok, ids = A.CallP("C_MountJournal.GetMountIDs")
  if not ok or type(ids) ~= "table" then return nil end
  local out = {}
  for i = 1, math.min(#ids, 1000) do
    if i % 50 == 0 then A.StateYield() end
    local okI, _, _, _, _, _, _, _, _, _, _, collected = A.CallP("C_MountJournal.GetMountInfoByID", ids[i])
    if okI and collected == true and int(ids[i]) then out[#out+1] = { int(ids[i]) } end
  end
  return out
end)

cat("pets", A.N("애완동물"), 2, function()
  if not fexists("C_PetJournal.GetNumPets") then return nil end
  local ok, total, owned = A.CallP("C_PetJournal.GetNumPets")
  if not ok then return nil end
  return { { int(total) or 0, int(owned) or 0 } }
end)

cat("achievements", A.N("업적"), 2, function()
  if not A.G("GetTotalAchievementPoints") then return nil end
  local v = int(ret1(A.CallG("GetTotalAchievementPoints")))
  if not v then return nil end
  return { { v } }
end)

cat("explored", A.N("탐험"), 2, function()
  if not fexists("C_MapExplorationInfo.GetExploredMapTextures") then return nil end
  local map = int(ret1(A.CallP("C_Map.GetBestMapForUnit", "player")))
  if not map then return nil end
  local ok, list = A.CallP("C_MapExplorationInfo.GetExploredMapTextures", map)
  if not ok or type(list) ~= "table" then return nil end
  return { { map, #list } }
end)

cat("bind", A.N("귀환석 위치"), 2, function()
  if not A.G("GetBindLocation") then return nil end
  local v = str(ret1(A.CallG("GetBindLocation")))
  if not v then return nil end
  return { { v } }
end)

---------------------------------------------------------------------------
-- 설정 (체크박스)
---------------------------------------------------------------------------
-- 기본값 판 (17.4). 2 = 1·2단계 모두 켜짐. 이 값보다 낮은 저장본은 한 번만 이전한다.
A.STATE_DEFAULTS_V = 2

function A.StateSettings()
  local db = A.DB()
  db.state = type(db.state) == "table" and db.state or {}
  db.state.enabled = type(db.state.enabled) == "table" and db.state.enabled or {}
  local en = db.state.enabled
  for _, c in ipairs(A.STATE_CATS) do
    if en[c.name] == nil then en[c.name] = true end   -- 값이 없을 때만 기본(켜짐). 저장된 true/false 는 그대로
  end
  -- 일회성 이전: defaultsV 가 없거나 낮은 저장본은 2단계 false 를 켠다. 1단계 false 는 사용자가 끈 값이라 두고,
  -- 이전 뒤 사용자가 다시 끈 2단계 값은 플래그 때문에 다시 건드리지 않는다.
  if (tonumber(db.state.defaultsV) or 0) < A.STATE_DEFAULTS_V then
    for _, c in ipairs(A.STATE_CATS) do
      if c.tier == 2 then en[c.name] = true end
    end
    db.state.defaultsV = A.STATE_DEFAULTS_V
  end
  return db.state
end

function A.StateEnabled(name) return A.StateSettings().enabled[name] == true end

---------------------------------------------------------------------------
-- 버전 / dirty (이벤트, 디바운스 1초)
---------------------------------------------------------------------------
A.statePendingBump = {}
function A.StateBump(name)
  if not C[name] then return end
  if A.statePendingBump[name] then return end
  A.statePendingBump[name] = true
  A.After(A.STATE_DEBOUNCE, function()
    A.statePendingBump[name] = nil
    local ch = A.CharDB()
    ch.ver[name] = (ch.ver[name] or 0) + 1
  end)
end

function A.StateVer(name) return A.CharDB().ver[name] or 0 end

-- Q 의 sv: 1단계 켜진 카테고리의 로컬 버전 (300바이트 이하)
function A.StateSv()
  local parts, len = {}, 0
  for _, c in ipairs(A.STATE_CATS) do
    if c.tier == 1 and A.StateEnabled(c.name) then
      local p = c.name .. ":" .. A.StateVer(c.name)
      if len + string.len(p) + 1 > 300 then break end
      parts[#parts+1] = p
      len = len + string.len(p) + 1
    end
  end
  return table.concat(parts, ",")
end

---------------------------------------------------------------------------
-- 직렬화와 조각
---------------------------------------------------------------------------
local function cleanField(v)
  local s = tostring(v == nil and "" or v)
  s = string.gsub(s, "[~,]", " ")
  s = string.gsub(s, "[%z\1-\31\127]", " ")
  return s
end

function A.StateRecords(records)
  local recs = {}
  for i = 1, #records do
    if i % 50 == 0 then A.StateYield() end
    local r = records[i]
    local f = {}
    for j = 1, #r do f[j] = cleanField(r[j]) end
    recs[i] = table.concat(f, ",")
  end
  return recs
end

local function frameLen(header, chunk)
  return string.len(header) + string.len(A.Escape(chunk))
end

-- 레코드 문자열 목록 -> 조각 목록 (원문 2800, 프레임 3500, 최대 40)
function A.StateChunks(recs, header)
  local chunks, cur = {}, ""
  local function push()
    chunks[#chunks+1] = cur
    cur = ""
  end
  for idx, r in ipairs(recs) do
    if idx % 50 == 0 then A.StateYield() end
    local cand = (cur == "") and r or (cur .. "~" .. r)
    if string.len(cand) <= A.STATE_PART_RAW and frameLen(header, cand) <= A.STATE_FRAME_MAX then
      cur = cand
    else
      if cur ~= "" then push() end
      if #chunks >= A.STATE_MAX_PARTS then return chunks, true end
      -- 레코드 하나가 너무 크면 잘라 넣는다
      local r2 = A.Utf8TruncateBytes(r, A.STATE_PART_RAW)
      while frameLen(header, r2) > A.STATE_FRAME_MAX and string.len(r2) > 0 do
        r2 = A.Utf8TruncateBytes(r2, string.len(r2) - 100)
      end
      cur = r2
    end
  end
  if cur ~= "" or #chunks == 0 then push() end
  local cut = false
  while #chunks > A.STATE_MAX_PARTS do table.remove(chunks); cut = true end
  return chunks, cut
end

-- 한 카테고리 전송 (pump 는 묶음 끝에서). 반환: 보낸 조각 수, nil 이면 생략
function A.SendStateCat(name)
  local c = C[name]
  if not c then return nil end
  local ok, records
  if A.stateInCo then ok, records = true, c.collect()   -- 코루틴 안: 에러는 resume 이 잡는다
  else ok, records = pcall(c.collect) end
  if not ok then A.ReportError(records); return nil end
  if type(records) ~= "table" then return nil end   -- 이 클라이언트에서 불가: 조용히 생략
  local ch = A.CharDB()
  local v = ch.ver[name] or 0
  local pid = A.Pid() or ""
  local t = A.Epoch()
  local recs = A.StateRecords(records)
  -- 변경 시에만 보내는 요청(지도 이동 재수집): 직전에 보낸 내용과 같으면 생략(pump 도 없음)
  ch.lastData = type(ch.lastData) == "table" and ch.lastData or {}
  local joined = table.concat(recs, "~")
  if A.stateIfChanged and A.stateIfChanged[name] then
    A.stateIfChanged[name] = nil
    if ch.lastData[name] == joined then return nil end
  end
  ch.lastData[name] = joined
  local header = A.MARKER .. (A.sid or "XXXXXXXX") .. "|" .. (A.seq + 1000) .. "|STATE|pid=" .. pid .. ";cat=" .. name
    .. ";v=" .. v .. ";t=" .. t .. ";part=40/40;data="
  local chunks = A.StateChunks(recs, header)
  local n = #chunks
  for i = 1, n do
    A.Emit("STATE", { { "pid", pid }, { "cat", name }, { "v", v }, { "t", t }, { "part", i .. "/" .. n }, { "data", chunks[i] } })
  end
  ch.sentAt[name] = t
  ch.sentVer[name] = v
  A.stateLastCount = A.stateLastCount or {}
  A.stateLastCount[name] = #records
  return n
end

function A.SendStateOff(name)
  A.Emit("STATE", { { "pid", A.Pid() or "" }, { "cat", name }, { "off", 1 } })
end

---------------------------------------------------------------------------
-- 전송 대기열: 묶음 4개, 묶음 뒤 pump 1회, 묶음 사이 2초, 전투 중 보류
---------------------------------------------------------------------------
A.stateQueue = {}
A.stateRunning = false

local function inCombat()
  local ok, v = A.CallG("InCombatLockdown")
  return ok and v == true
end

local function queued(name)
  for _, it in ipairs(A.stateQueue) do if it.name == name then return true end end
  return false
end

-- items: { {name=, off=bool}, ... }, batch = 묶음 크기
function A.StateEnqueue(items, batch)
  for _, it in ipairs(items) do
    if not queued(it.name) then it.batch = batch or A.STATE_BATCH; A.stateQueue[#A.stateQueue+1] = it end
  end
  A.StateRun()
end

-- 묶음 하나를 코루틴으로 실행: 프레임당 6ms 예산, 전투 진입 시 멈췄다가 비전투에서 재개
local function batchBody(items)
  local sent = 0
  for _, it in ipairs(items) do
    if it.off then A.SendStateOff(it.name); sent = sent + 1
    else
      local parts = A.SendStateCat(it.name)
      if parts then sent = sent + 1 end
    end
  end
  return sent
end

local function finishBatch(sent)
  A.stateCo = nil
  if sent > 0 then A.Pump() end   -- 묶음당 pump 1회
  A.stateBatches = (A.stateBatches or 0) + 1
  if type(A.OnStateSent) == "function" then pcall(A.OnStateSent) end
  if #A.stateQueue > 0 then
    A.After(A.STATE_BATCH_GAP, function() A.stateRunning = false; A.StateRun() end)
  else
    A.stateRunning = false
  end
end

local function stepBatch()
  local co = A.stateCo
  if not co then return end
  if inCombat() then A.stateWaitCombat = true; return end   -- 수집 도중 전투: 멈춤
  A.stateFrameStart = A.Ms()
  A.stateInCo = true
  local ok, res = coroutine.resume(co)
  A.stateInCo = false
  A.stateFrames = (A.stateFrames or 0) + 1
  if not ok then
    A.ReportError(res)
    return finishBatch(0)
  end
  if coroutine.status(co) == "dead" then
    return finishBatch(res or 0)
  end
  A.After(0, stepBatch)   -- 다음 프레임에 이어서
end

function A.StateRun()
  if A.stateRunning or #A.stateQueue == 0 then return end
  if not A.CanSend() then return end
  if inCombat() then A.stateWaitCombat = true; return end   -- PLAYER_REGEN_ENABLED 에서 재개
  A.stateRunning = true
  local size = A.stateQueue[1].batch or A.STATE_BATCH
  local items = {}
  while #A.stateQueue > 0 and #items < size do items[#items+1] = table.remove(A.stateQueue, 1) end
  local co = type(coroutine) == "table" and type(coroutine.create) == "function" and coroutine.create(function() return batchBody(items) end)
  if not co then
    return finishBatch(batchBody(items))   -- 코루틴이 없으면 한 번에
  end
  A.stateCo = co
  stepBatch()
end

function A.StateOnCombatEnd()
  if A.stateWaitCombat then
    A.stateWaitCombat = false
    if A.stateCo then stepBatch() else A.StateRun() end
  end
end

---------------------------------------------------------------------------
-- 밀기 (HELLO 8초 뒤, 카테고리당 2초 = 묶음 1개씩) / want / 지금 모두 보내기
---------------------------------------------------------------------------
function A.StatePushLogin()
  local ch = A.CharDB()
  local now = A.Epoch()
  local items = {}
  for _, c in ipairs(A.STATE_CATS) do
    if A.StateEnabled(c.name) then
      local fresh = ch.sentAt[c.name] and (now - ch.sentAt[c.name] < A.STATE_RESEND_SEC)
      local changed = (ch.sentVer[c.name] or -1) ~= (ch.ver[c.name] or 0)
      if not fresh or changed then items[#items+1] = { name = c.name } end
    end
  end
  -- 접속 후 quest_pois 전체 지도 순회 1회 (바뀌었을 때만 전송)
  if A.StateEnabled("quest_pois") then
    A.PoiRequestFull()
    local has = false
    for _, it in ipairs(items) do if it.name == "quest_pois" then has = true end end
    if not has then
      A.stateIfChanged = A.stateIfChanged or {}
      A.stateIfChanged.quest_pois = true
      items[#items+1] = { name = "quest_pois" }
    end
  end
  A.StateEnqueue(items, A.STATE_BATCH)   -- 4개씩 한 묶음, 묶음당 pump 1회
end

-- 슬롯 레코드 want 처리 (0.5초 뒤 수집). 체크가 꺼진 카테고리는 off=1 빈 응답
function A.HandleWant(want)
  if type(want) ~= "table" then return 0 end
  local items = {}
  for i = 1, math.min(#want, 4) do
    local name = want[i]
    if type(name) == "string" and C[name] then
      if name == "quest_pois" then A.PoiRequestFull() end   -- want: 전체 순회(10분 간격)
      if A.StateEnabled(name) then items[#items+1] = { name = name }
      else items[#items+1] = { name = name, off = true } end
    end
  end
  if #items == 0 then return 0 end
  A.After(0.5, function() A.StateEnqueue(items, A.STATE_BATCH) end)
  return #items
end

function A.StateSendAll()
  if inCombat() then return false end
  local items = {}
  for _, c in ipairs(A.STATE_CATS) do if A.StateEnabled(c.name) then items[#items+1] = { name = c.name } end end
  A.StateEnqueue(items, A.STATE_BATCH)
  return true
end

---------------------------------------------------------------------------
-- 비행 경로 (TAXIMAP_OPENED): C_TaxiMap.GetAllTaxiNodes(map).state == Current/Reachable, 슬롯 API 보강
---------------------------------------------------------------------------
function A.CollectTaxi()
  local ch = A.CharDB()
  local added = 0
  local maps = {}
  local cur = int(ret1(A.CallP("C_Map.GetBestMapForUnit", "player")))
  if cur then maps[cur] = true end
  for _, fname in ipairs({ "FlightMapFrame", "TaxiFrame" }) do
    local fr = A.G(fname)
    if fr then
      local ok, id = wcall(fr, "GetMapID")
      if ok and int(id) then maps[int(id)] = true end
    end
  end
  local states = A.Lookup("Enum.FlightPathState")
  local CUR = (type(states) == "table" and A.Field(states, "Current")) or 0
  local REACH = (type(states) == "table" and A.Field(states, "Reachable")) or 1
  local byName = {}
  if fexists("C_TaxiMap.GetAllTaxiNodes") then
    for map in pairs(maps) do
      local ok, list = A.CallP("C_TaxiMap.GetAllTaxiNodes", map)
      if ok and type(list) == "table" then
        for i = 1, #list do
          local v = list[i]
          if type(v) == "table" then
            local st, id, name = A.Field(v, "state"), int(A.Field(v, "nodeID")), str(A.Field(v, "name"))
            if id and (st == CUR or st == REACH) then
              if not ch.taxi[id] then added = added + 1 end
              ch.taxi[id] = { id = id, name = name or (ch.taxi[id] and ch.taxi[id].name) or "", map = map }
            end
            if id and name then byName[name] = { id = id, map = map } end
          end
        end
      end
    end
  end
  -- 클래식 슬롯 API: 이름으로 확정된 ID 가 있으면 그 ID, 없으면 이름만 키로 저장
  if A.G("NumTaxiNodes") and A.G("TaxiNodeGetType") and A.G("TaxiNodeName") then
    local n = int(ret1(A.CallG("NumTaxiNodes"))) or 0
    for i = 1, math.min(n, 500) do
      local kind = ret1(A.CallG("TaxiNodeGetType", i))
      if kind == "CURRENT" or kind == "REACHABLE" then
        local name = str(ret1(A.CallG("TaxiNodeName", i)))
        if name then
          local hit = byName[name]
          local key = hit and hit.id or ("n:" .. name)
          if not ch.taxi[key] then
            added = added + 1
            ch.taxi[key] = { id = hit and hit.id or 0, name = name, map = hit and hit.map or (cur or 0) }
          end
        end
      end
    end
  end
  if added > 0 then A.StateBump("taxi") end
  return added
end

-- 제작 창 (TRADE_SKILL_SHOW): 제작법 ID 저장 (2단계)
function A.CollectRecipes()
  if not fexists("C_TradeSkillUI.GetAllRecipeIDs") then return 0 end
  local ok, ids = A.CallP("C_TradeSkillUI.GetAllRecipeIDs")
  if not ok or type(ids) ~= "table" then return 0 end
  local ch = A.CharDB()
  local set, list = {}, {}
  for _, v in ipairs(type(ch.recipes) == "table" and ch.recipes or {}) do if not set[v] then set[v] = true; list[#list+1] = v end end
  for i = 1, #ids do local v = int(ids[i]); if v and not set[v] then set[v] = true; list[#list+1] = v end end
  ch.recipes = list
  A.StateBump("recipes")
  return #list
end

---------------------------------------------------------------------------
-- 이벤트 -> 카테고리
---------------------------------------------------------------------------
A.STATE_EVENTS = {
  QUEST_ACCEPTED = { "quests", "quest_pois" }, QUEST_TURNED_IN = { "quests", "quests_done", "quest_pois" },
  QUEST_REMOVED = { "quests", "quest_pois" }, QUEST_LOG_UPDATE = { "quest_pois" }, QUEST_POI_UPDATE = { "quest_pois" },
  SKILL_LINES_CHANGED = { "skills" }, SPELLS_CHANGED = { "spells" }, LEARNED_SPELL_IN_TAB = { "spells" },
  TRAIT_CONFIG_UPDATED = { "talents" }, CHARACTER_POINTS_CHANGED = { "talents" }, PLAYER_TALENT_UPDATE = { "talents" },
  PLAYER_EQUIPMENT_CHANGED = { "equipment", "stats" }, PLAYER_LEVEL_UP = { "stats", "spells" },
  UPDATE_FACTION = { "reputation" }, GROUP_ROSTER_UPDATE = { "group" },
  BAG_UPDATE_DELAYED = { "bags" }, PLAYER_MONEY = { "money" }, CURRENCY_DISPLAY_UPDATE = { "currency" },
  UPDATE_INSTANCE_INFO = { "instances" },
}

-- 진단 (/wfa poi): 퀘스트 위치 API 반환값을 채팅창에 한 줄씩 (읽기 전용, 전투 중에도 안전, 개인 정보 없음)
local function desc(ok, ...)
  if not ok then return A.L("오류") end
  local n = select("#", ...)
  if n == 0 then return A.L("(반환 없음)") end
  local parts = {}
  for i = 1, n do
    local v = select(i, ...)
    if v == nil then parts[#parts+1] = "nil"
    elseif not A.Pub(v) then parts[#parts+1] = "<secret>"
    elseif type(v) == "number" then parts[#parts+1] = "number:" .. string.format("%.4g", v)
    elseif type(v) == "table" then parts[#parts+1] = "table"
    else parts[#parts+1] = type(v) end
  end
  return table.concat(parts, ", ")
end

-- 순회 요약 (한 줄씩): 찾은 퀘스트 N/로그 M, 순회한 지도 수, 소요 ms, 지도별 건수 상위 5
function A.PoiSummary(say)
  local st = A.poiStats
  if not st then say(A.L("순회: 아직 없음 (/wfa poi all 로 전체 순회)")); return end
  say(A.L("순회(%s): 찾은 퀘스트 %d/로그 %d, 지도 %d개, %dms", st.full and A.L("전체") or A.L("현재 지도"), st.found, st.log, st.maps, math.floor(st.ms + 0.5)))
  local list = {}
  for map, n in pairs(st.perMap or {}) do list[#list+1] = { map, n } end
  table.sort(list, function(a, b) if a[2] ~= b[2] then return a[2] > b[2] end return a[1] < b[1] end)
  local parts = {}
  for i = 1, math.min(5, #list) do parts[#parts+1] = list[i][1] .. ":" .. list[i][2] end
  say(A.L("지도별 핀 상위: %s", (#parts > 0) and table.concat(parts, ", ") or A.L("없음")))
end

function A.PoiDiagnose(all)
  local out = {}
  local function say(s) out[#out+1] = s; A.Print(s) end
  if all then
    -- 강제 전체 순회(상태 수집 코루틴, 6ms 예산) 뒤 요약
    if not A.StateEnabled("quest_pois") then
      -- 수집이 꺼져 있으면 보내지 않고 순회만 (진단용)
      local okm, cur = A.CallP("C_Map.GetBestMapForUnit", "player")
      A.PoiScan(logQuestIds() or {}, okm and int(cur) or nil, true)
      A.PoiSummary(say)
      return out
    end
    A.PoiRequestFull(true)
    A.poiOnDone = function() A.PoiSummary(function(s) A.Print(s) end) end
    A.stateIfChanged = A.stateIfChanged or {}
    A.stateIfChanged.quest_pois = true
    A.StateEnqueue({ { name = "quest_pois" } }, A.STATE_BATCH)
    say(A.L("poi: 전체 지도 순회를 시작합니다"))
    return out
  end
  local okm, cur = A.CallP("C_Map.GetBestMapForUnit", "player")
  cur = okm and int(cur) or nil
  say(A.L("poi 진단: 현재 지도 %s, 상위 %s", desc(okm, cur), table.concat(cur and A.MapChain(cur) or {}, ">")))
  if fexists("C_QuestLog.GetQuestsOnMap") and cur then
    local ok, list = A.CallP("C_QuestLog.GetQuestsOnMap", cur)
    local n = (ok and type(list) == "table") and #list or 0
    local first = (n > 0 and type(list[1]) == "table") and list[1] or nil
    say(A.L("GetQuestsOnMap(%s): %s건", cur, n) .. (first and A.L(", 첫 항목 %s", desc(true, A.Field(first, "questID"), A.Field(first, "x"), A.Field(first, "y"))) or ""))
  else
    say("GetQuestsOnMap: " .. A.L("없음"))
  end
  say("GetSuperTrackedQuestID: " .. (fexists("C_SuperTrack.GetSuperTrackedQuestID") and desc(A.CallP("C_SuperTrack.GetSuperTrackedQuestID")) or A.L("없음")))
  local ids = logQuestIds() or {}
  say(A.L("로그 퀘스트 %d개 (최대 5개 표시)", #ids))
  for k = 1, math.min(5, #ids) do
    local id = ids[k]
    local title = str(ret1(A.CallP("C_QuestLog.GetTitleForQuestID", id))) or ""
    local wp = fexists("C_QuestLog.GetNextWaypoint") and desc(A.CallP("C_QuestLog.GetNextWaypoint", id)) or A.L("없음")
    local wpm = (fexists("C_QuestLog.GetNextWaypointForMap") and cur) and desc(A.CallP("C_QuestLog.GetNextWaypointForMap", id, cur)) or A.L("없음")
    local wpt = fexists("C_QuestLog.GetNextWaypointText") and desc(A.CallP("C_QuestLog.GetNextWaypointText", id)) or A.L("없음")
    say(id .. " " .. title .. " | wp: " .. wp .. " | wpm: " .. wpm .. " | text: " .. wpt)
  end
  A.PoiSummary(say)
  return out
end

-- 지도 이동(ZONE_CHANGED_NEW_AREA / NEW_WMO_CHUNK): 3초 디바운스 후 quest_pois 재수집, 바뀌었을 때만 전송(전투 중 보류는 대기열 규칙)
function A.StateMapMoved()
  if A.stateMapPending then return end
  A.stateMapPending = true
  A.After(3, function()
    A.stateMapPending = nil
    if not A.StateEnabled("quest_pois") then return end
    A.StateBump("quest_pois")
    A.stateIfChanged = A.stateIfChanged or {}
    A.stateIfChanged.quest_pois = true
    A.StateEnqueue({ { name = "quest_pois" } }, A.STATE_BATCH)
  end)
end

function A.StateOnEvent(event, arg1)
  if event == "UPDATE_FACTION" and (A.repBusy or A.Now() < (A.repMuteUntil or 0)) then return end   -- 수집이 일으킨 이벤트
  if event == "ZONE_CHANGED_NEW_AREA" or event == "NEW_WMO_CHUNK" then A.StateMapMoved(); return end
  if event == "TAXIMAP_OPENED" then A.CollectTaxi(); return end
  if event == "TRADE_SKILL_SHOW" then A.CollectRecipes(); return end
  if event == "UNIT_AURA" then if arg1 == "player" then A.StateBump("buffs") end; return end
  if event == "PLAYER_REGEN_ENABLED" then A.StateOnCombatEnd(); return end
  if event == "QUEST_ACCEPTED" or event == "QUEST_REMOVED" or event == "QUEST_TURNED_IN" then
    A.PoiRequestFull()   -- 전체 지도 순회(10분 간격), 3초 디바운스 후 재수집(바뀌었을 때만 전송)
    A.StateMapMoved()
  end
  local cats = A.STATE_EVENTS[event]
  if cats then for _, c in ipairs(cats) do A.StateBump(c) end end
end

do
  local ok, f = A.CallG("CreateFrame", "Frame", A.GName("StateFrame"))
  if ok and f then
    A.stateFrame = f
    local evs = { "TAXIMAP_OPENED", "TRADE_SKILL_SHOW", "UNIT_AURA", "PLAYER_REGEN_ENABLED", "ZONE_CHANGED_NEW_AREA", "NEW_WMO_CHUNK" }
    for e in pairs(A.STATE_EVENTS) do evs[#evs+1] = e end
    for _, e in ipairs(evs) do pcall(f.RegisterEvent, f, e) end
    pcall(f.SetScript, f, "OnEvent", function(self, event, arg1)
      local okh, err = pcall(A.StateOnEvent, event, arg1)
      if not okh then A.ReportError(err) end
    end)
  end
end
