-- WowfAsk Rpc: 게임 API 프록시 실행기 (계약 18절, 18.1/18.2/18.5)
-- 슬롯 status="call" 의 calls 를 허용 규칙(18.2)으로 검사하고 읽기 전용 API 만 실행해 RPC 프레임으로 돌려준다.
-- 규칙은 tools/wowf_ask/wask/api_catalog.py 의 is_allowed(entry=None) 와 같은 순서·같은 결과(reason 문자열 포함)로 옮겼다.
local A = WowfAsk

A.RPC_MAX_CALLS = 12
A.RPC_FRAME_MS = 8          -- 한 프레임 실행 시간 한도
A.RPC_RESULT_MAX = 6000     -- 결과 JSON 바이트 상한 (넘으면 자르고 trunc=1)
A.RPC_PART_RAW = 2800
A.RPC_JSON_DEPTH = 4
A.RPC_JSON_ITEMS = 300

---------------------------------------------------------------------------
-- 허용 규칙 (18.2). api_catalog.is_allowed 와 동일
---------------------------------------------------------------------------
local NAME_PREFIXES = { "Get", "Is", "Has", "Can", "Does", "Find", "Num", "Count", "Lookup", "Unit", "RequestLoad" }
local BLOCK_PREFIXES = {
  "UnitName", "UnitFullName", "GetUnitName", "UnitGUID", "GetRealmName", "GetNormalizedRealmName",
  "GetGuild", "GuildRoster", "C_GuildInfo", "C_FriendList", "C_BattleNet", "BNGet", "GetFriendInfo",
  "GetInbox", "GetSendMail", "C_Mail", "C_ChatInfo", "GetChat", "ChatFrame", "GetAuction",
  "C_AuctionHouse", "GetTrade", "C_Club", "C_Calendar", "GetPlayerInfoByGUID", "GetAccount",
  "C_Social", "C_AccountInfo", "GetNumFriends", "C_Contacts", "C_LFGList.GetSearchResultInfo",
  "GetBattlefield", "GetPlayerFacing",
  -- 확장분(다른 플레이어 정보 노출 방지). C_ClubFinder/C_SocialQueue 는 앞의 C_Club/C_Social 에 먼저 걸린다.
  "C_PvP", "C_RecentAllies", "C_Commentator", "C_PartyInfo", "C_LFGInfo", "C_ClubFinder", "C_SocialQueue",
  "C_Reporting", "C_TTSSettings", "C_VoiceChat", "C_WowTokenPublic", "C_StoreSecure",
  -- 확장분(식별 계통): 파티·공격대원·다른 플레이어 이름, 매크로 본문, 채널 이름, 툴팁(제작자 이름)
  "GetRaidRoster", "GetMasterLoot", "GetSummonConfirm", "GetPetition", "GetWho", "GetIgnore",
  "C_LootHistory.GetPlayerInfo", "GetMacro", "GetChannel", "C_TooltipInfo",
  -- 식별 계통 2차: 그룹 찾기 검색 결과·내 공고 설명, 쐐기 기록 파티원, 투기장 팀, 사용자가 붙인 이름, GM 문의
  "C_LFGList.GetSearchResult", "C_LFGList.GetActiveEntryInfo", "C_MythicPlus.GetWeeklyBestForMap",
  "C_MythicPlus.GetSeasonBestForMap", "GetArenaTeam", "GetEquipmentSetInfo", "C_EditMode.GetLayouts", "GetGMTicket",
}
-- R5b: 조회(Get/Find/Lookup) 함수 이름에 식별 낱말이 있으면 거부(api_catalog.IDENT_NAME_WORDS 와 같다, 대소문자 구분)
local IDENT_NAME_WORDS = { "Guild", "Realm", "Leader", "Roster", "Applicant", "Owner", "Author", "Sender", "Petition",
  "Neighborhood", "AutoComplete", "Inspect" }
A.RPC_IDENT_NAME_WORDS = IDENT_NAME_WORDS
-- R5b 예외: 전체 이름이 정확히 같을 때만 면제(api_catalog.IDENT_NAME_EXCEPT 와 같다, 근거는 그쪽 주석).
-- 면제는 R5b 에만 적용되고 차단 접두와 인자 규칙은 그대로 걸린다.
local IDENT_NAME_EXCEPT_LIST = { "GetQuestLogLeaderBoard", "GetNumQuestLeaderBoards", "GetInspectSpecialization",
  "C_SpecializationInfo.GetInspectSpecialization" }
A.RPC_IDENT_NAME_EXCEPT = IDENT_NAME_EXCEPT_LIST
local IDENT_NAME_EXCEPT = {}
for _, n in ipairs(IDENT_NAME_EXCEPT_LIST) do IDENT_NAME_EXCEPT[n] = true end
-- CVar 읽기는 허용 목록 이름만(소문자 비교). api_catalog.CVAR_ALLOW 와 같다. 식별 CVar(accountName, realmName,
-- lastCharacterIndex, portal ...)는 목록에 없어 거부된다.
local CVAR_ALLOW = {}
for _, n in ipairs({ "uiScale", "useUiScale", "nameplateShowAll", "nameplateShowEnemies", "nameplateShowFriends",
  "raidFramesDisplayClassColor", "softTargetEnemy", "softTargetFriend", "softTargetInteract", "targetFrameBuffs",
  "autoLootDefault", "autoQuestWatch", "autoQuestProgress", "showQuestTrackingTooltips", "instantQuestText",
  "cameraDistanceMaxZoomFactor", "Sound_EnableAllSound", "Sound_EnableMusic", "textLocale", "audioLocale",
  "showTargetOfTarget", "UnitNameOwn", "UnitNameNPC", "rotateMinimap", "lootUnderMouse" }) do
  CVAR_ALLOW[string.lower(n)] = true
end
A.RPC_CVAR_ALLOW = CVAR_ALLOW
local FORBIDDEN_PARTS = { _G = true, loadstring = true, load = true, RunScript = true, getfenv = true, setfenv = true,
  rawget = true, rawset = true, getmetatable = true, setmetatable = true, pcall = true, xpcall = true,
  securecall = true, hooksecurefunc = true, dofile = true, require = true }
local SELF_UNITS = { player = true, pet = true }
-- R9c: 문자열 전체가 다른 유닛 토큰일 때만 거부 (API_RULES.md 절차)
local UNIT_WORDS = { focus = true, mouseover = true, npc = true, vehicle = true, softenemy = true, softfriend = true,
  softinteract = true, questnpc = true, anyenemy = true, anyfriend = true, anyinteract = true, spectated = true }
local UNIT_INDEXED = { "partypet", "party", "raidpet", "raid", "arenapet", "arena", "boss", "nameplate", "spectateda",
  "spectatedb" }
local GUID_PREFIXES = { "Player", "Creature", "Pet", "GameObject", "Vehicle", "Vignette", "Item", "BattlePet", "Cast",
  "Corpse", "Instance", "Follower", "Scenario" }
A.RPC_MAX_STR, A.RPC_MAX_ARRAY = 80, 20

local function startsWith(s, p) return string.sub(s, 1, string.len(p)) == p end

-- ^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)?$
local function formatOk(full)
  if type(full) ~= "string" or full == "" then return nil end
  local parts = {}
  local start = 1
  while true do
    local dot = string.find(full, ".", start, true)
    local part = string.sub(full, start, dot and dot - 1 or nil)
    if not string.find(part, "^[A-Za-z_][A-Za-z0-9_]*$") then return nil end
    parts[#parts+1] = part
    if not dot then break end
    start = dot + 1
  end
  if #parts > 2 then return nil end
  return parts
end

local function looksOtherUnit(s)
  -- 1. GUID 접두 + '-' + 숫자
  for _, p in ipairs(GUID_PREFIXES) do
    if startsWith(s, p .. "-") and string.find(string.sub(s, string.len(p) + 2, string.len(p) + 2), "^%d") then return true end
  end
  -- 2. 소문자, 끝의 target 반복 제거
  local low = string.lower(s)
  local stripped = false
  while string.len(low) >= 6 and string.sub(low, -6) == "target" do
    low = string.sub(low, 1, -7)
    stripped = true
  end
  if low == "" then return stripped end                 -- 3. target, targettarget
  if SELF_UNITS[low] then return stripped end           -- 4. playertarget, pettarget
  if UNIT_WORDS[low] then return true end               -- 5
  for _, p in ipairs(UNIT_INDEXED) do                   -- 6. 토큰 + 숫자 1~2자리
    if startsWith(low, p) then
      local rest = string.sub(low, string.len(p) + 1)
      if string.find(rest, "^%d%d?$") then return true end
    end
  end
  return false
end

local function isFinite(v) return v == v and v ~= math.huge and v ~= -math.huge end

-- 배열(1..n 연속 키)인가
local function arrayLen(t)
  local n = 0
  for k in pairs(t) do
    if type(k) ~= "number" or k < 1 or k ~= math.floor(k) then return nil end
    if k > n then n = k end
  end
  for i = 1, n do if t[i] == nil then return nil end end
  return n
end

-- 인자 규칙 (check_args). args: 테이블, n: 인자 수(nil 포함)
function A.RpcCheckArgs(name, args, n)
  for i = 1, n do
    local a = args[i]
    local ta = type(a)
    if a == nil or ta == "boolean" then
      -- ok
    elseif ta == "number" then
      if not isFinite(a) then return false, "arg_type:" .. i end
    elseif ta == "string" then
      if A.Utf8Len(a) > A.RPC_MAX_STR then return false, "arg_string_len:" .. i end
    elseif ta == "table" then
      local len = arrayLen(a)
      if not len then return false, "arg_table:" .. i end
      if len > A.RPC_MAX_ARRAY then return false, "arg_array_len:" .. i end
      for j = 1, len do
        local v = a[j]
        if type(v) ~= "number" or not isFinite(v) then return false, "arg_table:" .. i end
      end
    else
      return false, "arg_type:" .. i
    end
  end
  if startsWith(name, "Unit") then
    local a1 = args[1]
    if n < 1 or type(a1) ~= "string" or not SELF_UNITS[string.lower(a1)] then return false, "other_unit:1" end
  end
  for i = 1, n do
    local a = args[i]
    if type(a) == "string" and looksOtherUnit(a) then return false, "other_unit:" .. i end
  end
  return true, "ok"
end

-- is_allowed(full, entry=nil, args). 반환: ok, reason
function A.RpcAllowed(full, args, n)
  local parts = formatOk(full)
  if not parts then return false, "format" end
  for _, p in ipairs(parts) do if FORBIDDEN_PARTS[p] then return false, "forbidden_path" end end
  local name = parts[#parts]
  local okp = false
  for _, p in ipairs(NAME_PREFIXES) do if startsWith(name, p) then okp = true; break end end
  if not okp then return false, "name_pattern" end
  for _, p in ipairs(BLOCK_PREFIXES) do if startsWith(full, p) then return false, "blocked:" .. p end end
  for _, p in ipairs(BLOCK_PREFIXES) do if startsWith(name, p) then return false, "blocked:" .. p end end
  if startsWith(name, "Unit") and string.find(name, "Name", 1, true) then return false, "unit_name" end
  if not IDENT_NAME_EXCEPT[full] and (startsWith(name, "Get") or startsWith(name, "Find") or startsWith(name, "Lookup")) then
    for _, w in ipairs(IDENT_NAME_WORDS) do
      if string.find(name, w, 1, true) then return false, "ident_name" end
    end
  end
  if startsWith(name, "GetCVar") and args ~= nil then
    local a1 = type(args) == "table" and args[1] or nil
    if type(a1) ~= "string" or not CVAR_ALLOW[string.lower(a1)] then return false, "cvar_not_allowed" end
  end
  -- R10b 대체: 생성 상수 Query/RpcDeny.lua 의 반환 필드 식별 목록
  if type(A.RPC_DENY_IDENT) == "table" and A.RPC_DENY_IDENT[full] then return false, "identity_field" end
  -- R10 대체(R7 자리): 생성 상수 Query/RpcDeny.lua 의 이름 목록
  if type(A.RPC_DENY) == "table" and A.RPC_DENY[full] then return false, "guid_or_player" end
  if args ~= nil and type(args) ~= "table" then return false, "arg_type:args_not_list" end
  if args ~= nil then
    local ok, why = A.RpcCheckArgs(name, args, n or #args)
    if not ok then return false, why end
  end
  return true, "ok:uncataloged"
end

-- _G[ns][fn] 또는 _G[fn] 함수 해석 (점 하나까지)
function A.RpcResolve(full)
  local parts = formatOk(full)
  if not parts then return nil end
  local okG, root = pcall(function() return _G[parts[1]] end)
  if not okG then return nil end
  if #parts == 1 then
    if type(root) == "function" then return root end
    return nil
  end
  if type(root) ~= "table" then return nil end
  local okF, f = pcall(function() return root[parts[2]] end)
  if okF and type(f) == "function" then return f end
  return nil
end

---------------------------------------------------------------------------
-- JSON 직렬화 (깊이 4, 항목 300, 순환 방지, 시크릿 -> "<secret>", 함수/유저데이터/스레드 -> "<function>")
---------------------------------------------------------------------------
local function jstr(s)
  s = string.gsub(s, '[%z\1-\31\\"]', function(c)
    if c == '"' then return '\\"' elseif c == "\\" then return "\\\\"
    elseif c == "\n" then return "\\n" elseif c == "\r" then return "\\r" elseif c == "\t" then return "\\t" end
    return string.format("\\u%04x", string.byte(c))
  end)
  return '"' .. s .. '"'
end

function A.RpcJson(value)
  local items = 0
  local seen = {}
  local truncated = false
  local function enc(v, depth)
    items = items + 1
    if items > A.RPC_JSON_ITEMS then truncated = true; return nil end
    if v == nil then return "null" end
    if not A.Pub(v) then return '"<secret>"' end
    local t = type(v)
    if t == "boolean" then return v and "true" or "false" end
    if t == "number" then
      if not isFinite(v) then return "null" end
      if v == math.floor(v) and v > -1e15 and v < 1e15 then return string.format("%d", v) end
      return string.format("%.10g", v)
    end
    if t == "string" then return jstr(v) end
    if t == "table" then
      if seen[v] then return '"<cycle>"' end
      if depth >= A.RPC_JSON_DEPTH then return '"<depth>"' end
      seen[v] = true
      local out = {}
      local n = arrayLen(v)
      if n then
        for i = 1, n do
          local e = enc(v[i], depth + 1)
          if e == nil then break end
          out[#out+1] = e
        end
        seen[v] = nil
        return "[" .. table.concat(out, ",") .. "]"
      end
      local keys = {}
      for k in pairs(v) do if A.Pub(k) and (type(k) == "string" or type(k) == "number") then keys[#keys+1] = k end end
      table.sort(keys, function(a, b) return tostring(a) < tostring(b) end)
      for _, k in ipairs(keys) do
        local okv, val = pcall(function() return v[k] end)
        local e = enc(okv and val or nil, depth + 1)
        if e == nil then break end
        out[#out+1] = jstr(tostring(k)) .. ":" .. e
      end
      seen[v] = nil
      return "{" .. table.concat(out, ",") .. "}"
    end
    return '"<function>"'
  end
  local s = enc(value, 0) or "null"
  return s, truncated
end

---------------------------------------------------------------------------
-- 설정
---------------------------------------------------------------------------
function A.RpcEnabled()
  local st = A.StateSettings and A.StateSettings() or A.DB()
  return st.rpc ~= false   -- 기본 켜짐(18.5). 사용자가 끈 값(false)만 끔
end

---------------------------------------------------------------------------
-- 실행: calls 를 프레임 분산 실행(8ms), 결과 RPC 프레임, 묶음 끝 pump 1회
---------------------------------------------------------------------------
local function sanitizeId(id)
  local s = tostring(id or "")
  s = string.gsub(s, "[^%w_%-]", "")
  return string.sub(s, 1, 16)
end

local function emitFail(id, err)
  A.Emit("RPC", { { "pid", A.Pid and A.Pid() or "" }, { "id", id }, { "ok", 0 }, { "err", err } })
end

local function emitOk(id, ms, json, trunc)
  local pid = A.Pid and A.Pid() or ""
  local header = "WFA|1|" .. (A.sid or "XXXXXXXX") .. "|" .. (A.seq + 1000) .. "|RPC|pid=" .. pid .. ";id=" .. id
    .. ";ok=1;ms=" .. ms .. (trunc and ";trunc=1" or "") .. ";part=40/40;data="
  local chunks = {}
  local rest = json
  while true do
    local piece = A.Utf8TruncateBytes(rest, A.RPC_PART_RAW)
    -- 이스케이프 후 3500 바이트 이하
    while string.len(header) + string.len(A.Escape(piece)) > 3500 and string.len(piece) > 0 do
      piece = A.Utf8TruncateBytes(piece, string.len(piece) - 100)
    end
    if piece == "" and rest ~= "" then piece = string.sub(rest, 1, 1) end
    chunks[#chunks+1] = piece
    rest = string.sub(rest, string.len(piece) + 1)
    if rest == "" then break end
  end
  for i = 1, #chunks do
    local f = { { "pid", pid }, { "id", id }, { "ok", 1 }, { "ms", ms } }
    if trunc then f[#f+1] = { "trunc", 1 } end
    f[#f+1] = { "part", i .. "/" .. #chunks }
    f[#f+1] = { "data", chunks[i] }
    A.Emit("RPC", f)
  end
end

-- 한 호출 실행. 반환: 없음 (프레임 전송)
function A.RpcRunOne(c)
  local id = sanitizeId(type(c) == "table" and c.id)
  if type(c) ~= "table" then emitFail(id, "badargs"); return end
  local api = c.api
  local args = type(c.args) == "table" and c.args or {}
  local n = tonumber(c.nargs) or (type(c.args) == "table" and #c.args or 0)
  if c.args ~= nil and type(c.args) ~= "table" then emitFail(id, "badargs"); return end
  if not A.RpcEnabled() then emitFail(id, "denied"); return end
  local okc, combat = A.CallG("InCombatLockdown")
  if okc and combat == true then emitFail(id, "combat"); return end
  local ok, why = A.RpcAllowed(api, args, n)
  if not ok then
    local code = (string.find(why, "^arg_") and "badargs") or "denied"
    emitFail(id, code)
    A.rpcLastWhy = why
    return
  end
  local f = A.RpcResolve(api)
  if not f then emitFail(id, "nofunc"); return end
  local t0 = A.Ms()
  local res = { pcall(f, unpack(args, 1, n)) }
  local ms = math.floor(A.Ms() - t0 + 0.5)
  if not res[1] then emitFail(id, "error"); return end
  -- 반환값 목록을 JSON 배열로
  local out = {}
  local nres = 0
  for k in pairs(res) do if k > nres then nres = k end end
  for i = 2, nres do out[i - 1] = res[i] == nil and A.RPC_NULL or res[i] end
  local json, cut = A.RpcJson(out)
  json = string.gsub(json, '"<rpcnull>"', "null")
  local trunc = cut
  if string.len(json) > A.RPC_RESULT_MAX then
    json = A.Utf8TruncateBytes(json, A.RPC_RESULT_MAX)
    trunc = true
  end
  emitOk(id, ms, json, trunc)
end
A.RPC_NULL = "<rpcnull>"

-- calls 실행 (프레임 분산). done 콜백은 모두 끝난 뒤.
function A.RpcRun(calls, done)
  local list = {}
  if type(calls) == "table" then
    for i = 1, math.min(#calls, A.RPC_MAX_CALLS) do list[#list+1] = calls[i] end
  end
  A.rpcActive = (A.rpcActive or 0) + #list
  A.rpcCount = (A.rpcCount or 0) + #list
  if type(A.OnRpcProgress) == "function" then pcall(A.OnRpcProgress) end
  local i = 0
  local function step()
    local t0 = A.Ms()
    while i < #list do
      i = i + 1
      local ok, err = pcall(A.RpcRunOne, list[i])
      if not ok then A.ReportError(err); emitFail(sanitizeId(type(list[i]) == "table" and list[i].id), "error") end
      A.rpcActive = math.max(0, (A.rpcActive or 1) - 1)
      if i < #list and A.Ms() - t0 > A.RPC_FRAME_MS then
        A.rpcFrames = (A.rpcFrames or 0) + 1
        A.After(0, step)    -- 다음 프레임으로 미룸
        return
      end
    end
    if #list > 0 then A.Pump() end   -- 묶음 끝 pump 1회
    if type(A.OnRpcProgress) == "function" then pcall(A.OnRpcProgress) end
    if done then done(#list) end
  end
  step()
end
