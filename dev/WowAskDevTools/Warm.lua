-- WowAskDevTools Warm: 캐시 워머 (docs/39-db-fill-research.md 4절). 로컬 개발자 전용 디버그 모드이며 배포하지 않는다.
--
-- 목적: 로컬 DB 에서 한국어 이름이 빈 아이템·주문·퀘스트·오브젝트 id 에 대해 "읽기 요청"만 보내, 게임 클라이언트가 서버에서 받은 이름을
-- 캐시(DBCache.bin, *.wdb)에 남기게 한다. 캐시 파일은 게임을 끈 뒤 별도 수확 스크립트(tools/wowf_db)가 읽는다.
-- 애드온이 요청 뒤 API 로 읽어 볼 수 있는 이름은 보조 원천으로 SavedVariables 에도 적는다.
--
-- 개발 전용: 와스크(WowAsk)의 공개 전역 `Slash`, `CollectPoll`, `CollectStart` 만 감싸서 붙는다(NpcNames.lua 와 같은 방식, 원본 파일은 바꾸지 않는다).
-- 두 가지 방식이 같은 엔진(요청, 이벤트, 읽기, 재시도, 게이트, 속도, 이름 규칙)을 쓴다. 둘은 함께 돌지 않는다(busy).
--
-- (1) 입력 방식(기본): `/wask warm items|spells|quests|objects|all` 로 계획을 본 뒤 60초 안에 `/wask warm yes` 를 입력해야 시작한다.
--     실행 상태는 저장하지 않는다(/reload·재접속 뒤에는 멈춘 상태). 같은 명령을 다시 실행하면 응답받은 id 는 건너뛰고 이어 받는다.
--     와스크 서비스로는 아무것도 보내지 않는다(Emit/Pump 를 쓰지 않는다).
-- (2) 서비스 구동 방식(계약 docs/11 52절): 서비스가 수집 확인(CP)의 응답으로 슬롯 레코드
--     `{ status="collect", kind="warm_names", wk="items"|"spells"|"quests", ids={…}, more, left, rate }` 를 주면 그 id 묶음을 입력 방식의
--     계획 대신 실행하고, 결과를 기존 로그 프레임(NAMES `nc=<cid>`, QS)으로 서비스에 돌려준다. 게임 안 입력이 없다.
--     저장 값 WowAskDevToolsDB.warmAuto(기본 켜짐, `/wask warm auto [on|off]`)가 false 면 `QS done why=off` 로 거부한다.
--     CP 프레임은 바뀌지 않는다(새 필드 없음). 배포 애드온만 로드하면 이 레코드는 `why=kind` 로 거부된다.
--     결과는 서비스가 보관한다: 이 방식은 저장 변수 warm 표를 쓰지 않는다.
-- 채팅 전송 API, 보호 함수, 보안 코드, 게임 조작은 쓰지 않는다.
--
-- id 목록: 생성 파일 WarmIds.lua (tools/gen_warm_ids.py 가 만든다. 없어도 애드온은 정상이고, 명령이 안내 문구를 찍는다).
--   WowAskDevToolsWarmIds = { build = "2026-12-11T...", items = {1,2,3}, spells = {...}, quests = {...}, objects = {...} }
-- 목록은 명령을 실행할 때마다 전역에서 읽는다(파일 적재 시점에 읽지 않는다).
--
-- SavedVariables WowAskDevToolsDB (NpcNames 와 같은 표):
--   warmRate     = 1~4           (틱당 요청 수, 기본 2, 틱 0.25초. NpcNames 의 npcRate 와 별개)
--   objectMethod = "a"|"b"|"c1"|"c2"  (probe 가 찾은 오브젝트 이름 읽기 방법. warm reset 은 지우지 않는다)
--   warm = {
--     done  = { items = {[id]=코드}, spells = {...}, quests = {...}, objects = {...} },
--               코드 1 = 응답을 받음(이름이 있든 없든), 2 = 서버가 모른다고 답함(success=false, 최종),
--               3 = 응답이 끝내 안 옴(다시 실행하면 다시 요청한다). 1·2 만 "응답함"이라 다시 요청하지 않는다.
--     names = { items = {[id]="이름"}, spells = {...}, quests = {...}, objects = {...} },
--     stats = { items = { requests = 요청 호출 누계, rejected = 이름 규칙에 걸려 버린 수 }, ... },
--     lastRun = "YYYY-MM-DD",
--   }
--   이름은 규칙을 통과한 것만 적는다: 문자열, 비어 있지 않음, 제어문자·`|` 없음, 자리표시(알 수 없음, Unknown, UNKNOWN, ???, 전역
--   UNKNOWNOBJECT) 아님, 100자 이하, 한글 음절 포함. 플레이어·대상·렐름·위치는 읽지도 적지도 않는다.
--
-- 안전: 질문 중·전투 중·로딩 중(월드 진입 직후 포함)에는 멈춘다(D.Gate). 틱당 요청 수 상한, 응답 못 받은 요청 64개 상한,
-- 한 번 실행의 활동 시간 상한 20분, 로그아웃 때 멈춤. NPC 이름 수집이 도는 동안에는 시작하지 않고, 도는 동안 수집 확인(CP)도 미룬다.
--
-- [미검증] 게임 안에서 확인하지 못한 가정 (오프라인 mock 시험만 통과):
--   - Classic 계열 클라이언트에 C_Item.RequestLoadItemDataByID / C_Spell.RequestLoadSpellData / C_QuestLog.RequestLoadQuestByID 가 있고,
--     결과 이벤트 ITEM_DATA_LOAD_RESULT·GET_ITEM_INFO_RECEIVED / SPELL_DATA_LOAD_RESULT / QUEST_DATA_LOAD_RESULT 가 (id, success) 로 온다.
--   - 요청이 서버에서 받은 데이터를 캐시 파일에 남기고, 서버가 대량 요청을 제한하지 않는다. 제한이 있으면 rate 를 낮춘다.
--   - 읽기 함수: C_Item.GetItemNameByID(없으면 C_Item.GetItemInfo), C_Spell.GetSpellName, C_QuestLog.GetTitleForQuestID.
--   - 오브젝트는 id 로 요청하는 문서화된 API 가 없다. probe 가 숨은 툴팁 SetHyperlink 의 unit:GameObject-0-0-0-0-<id>-0, object:<id>,
--     C_TooltipInfo.GetHyperlink 를 차례로 시험한다. 어느 것이 되는지, 첫 조회가 빈 줄이고 나중에 이름이 오는지는 모른다.
--   - 5초 안에 응답이 오는지(첫 이벤트·한 번 다시 요청)는 모른다.
local A = WowAskDev or WowAsk   -- dev 빌드(WowAsk-dev)가 있으면 그것에, 없으면 정식(WowAsk)에 붙는다(NpcNames.lua 와 같다)
if type(A) ~= "table" then return end   -- 와스크가 없으면 아무것도 하지 않는다
local D = WowAskDevTools
if type(D) ~= "table" then return end   -- NpcNames.lua 가 먼저 적재돼야 한다(D.Gate 를 쓴다)
if type(WowAskDevToolsDB) ~= "table" then WowAskDevToolsDB = {} end

D.WARM = {
  TICK = 0.25,              -- 틱 간격(초)
  PER_TICK = 2,             -- 틱당 요청 수 기본값(초당 8회). /wask warm rate 1~4 로 바꾼다
  PER_TICK_MAX = 4,
  INFLIGHT_MAX = 64,        -- 응답을 못 받은 요청 상한(넘으면 새 id 를 시작하지 않는다)
  RETRY_AFTER = 5,          -- 응답이 안 오면 이 초 뒤 읽어 보고, 없으면 한 번만 다시 요청한다. 또 이만큼 지나도 없으면 실패(코드 3)
  TOTAL_LIMIT = 1200,       -- 한 번 실행의 활동 시간 한도(초, 20분). 일시 중지 시간은 세지 않는다
  PAUSE_LIMIT = 300,        -- 일시 중지가 이만큼 이어지면 실행을 끝낸다(초)
  CONFIRM_SEC = 60,         -- 계획을 본 뒤 yes 를 받을 시간(초)
  PROGRESS_EVERY = 250,     -- 응답 id 가 이만큼 늘 때마다 채팅 한 줄
  NAME_CHARS = 100,         -- 이름 글자 수 상한
  ID_HI = 99999999,         -- id 범위 1..ID_HI
  API_ERR_MAX = 5,          -- 요청 함수 호출 오류가 연달아 이만큼이면 실행을 끝낸다
  POLL_DELAY = 3,           -- 실행이 끝난 뒤 NPC 수집 확인을 다시 묻기까지(초)
  PROBE_MAX = 10,           -- probe 로 볼 오브젝트 id 수
  PROBE_AT = { 0, 3, 8 },   -- probe 조회 시각(초, 시작 기준). 첫 조회가 서버에 요청하고 뒤 조회가 읽는다는 가정 [미검증]
  PAUSE_PROBE_LIMIT = 300,  -- probe 일시 중지 한도(초)
  -- 서비스 구동 방식(계약 52절)
  SVC_ID_MAX = 500,         -- 한 묶음 id 수 상한(서비스 BATCH 와 같다)
  MORE_DELAY = 3,           -- more=1 이면 묶음이 끝난 뒤 다음 묶음을 묻기까지(초)
  FRAME_BYTES = 3500,       -- 프레임 한 줄 상한(이스케이프 뒤 바이트)
  HEAD_RESERVE = 64,        -- 머리글(WFA|1|<sid>|<seq>|NAMES|) 몫. 내용은 FRAME_BYTES - HEAD_RESERVE 안에 둔다
  PAIRS_PER_FRAME = 8,      -- NAMES 한 프레임의 이름 수
  IDS_PER_LIST = 40,        -- 결과 코드 목록(o2·o3·o4) 한 필드의 id 수
  PUMP_BYTES = 12000,       -- 이만큼 쌓였을 때, 일시 중지 때, 끝날 때만 pump(27.2 와 같다)
  RS_MAX = 3,               -- QS done 의 거부된 원문 표본 수
  RS_CHARS = 40,            -- 표본 원문 글자 수
  NAME_MAX = { items = 80, spells = 80, quests = 100 },   -- 서비스 방식의 이름 길이 상한(tools/wowf_db/client_cache.py NAME_MAX 와 같다)
}
local K = D.WARM

-- 종류별 요청·읽기·이벤트. 오브젝트는 요청 함수가 없어 툴팁 조회가 요청이자 읽기다(poll)
local KIND = {
  items   = { req = "C_Item.RequestLoadItemDataByID", events = { "ITEM_DATA_LOAD_RESULT", "GET_ITEM_INFO_RECEIVED" },
              reads = { "C_Item.GetItemNameByID", "C_Item.GetItemInfo" } },
  spells  = { req = "C_Spell.RequestLoadSpellData", events = { "SPELL_DATA_LOAD_RESULT" },
              reads = { "C_Spell.GetSpellName", "C_Spell.GetSpellInfo" } },
  quests  = { req = "C_QuestLog.RequestLoadQuestByID", events = { "QUEST_DATA_LOAD_RESULT" },
              reads = { "C_QuestLog.GetTitleForQuestID" } },
  objects = { poll = true, events = {} },
}
local ORDER = { "items", "spells", "quests", "objects" }
local EV_KIND = { ITEM_DATA_LOAD_RESULT = "items", GET_ITEM_INFO_RECEIVED = "items", SPELL_DATA_LOAD_RESULT = "spells",
                  QUEST_DATA_LOAD_RESULT = "quests" }

-- 이름이 아닌 자리표시 문구(게임 전역 UNKNOWNOBJECT, UNKNOWN 도 함께 거른다)
local PLACEHOLDER = { ["알 수 없음"] = true, ["알수없음"] = true, ["Unknown"] = true, ["UNKNOWN"] = true, ["???"] = true }   -- 서비스 검사기(client_wdb.PLACEHOLDERS)가 거르는 두 표기를 모두 거른다

local W = {
  state = "idle",           -- idle | running
  gen = 0,
  confirm = nil,            -- { action = "run"|"reset", kinds = {...}, untilAt = GetTime }
  probe = nil,
  svc = nil,                -- 서비스 구동 묶음이 도는 동안의 상태(52절). 입력 방식으로 도는 동안은 nil
}
D.warm = W

local function settings()
  if type(WowAskDevToolsDB) ~= "table" then WowAskDevToolsDB = {} end
  return WowAskDevToolsDB
end

local function say(msg)
  local t = tostring(msg)
  if type(A.SlashText) == "function" then t = A.SlashText(t) end
  A.Print("[dev] " .. t)
end

-- 저장 표(SavedVariables 는 파일 실행 뒤에 전역을 바꾸므로 매번 전역에서 읽고, 모양을 보정한다)
local function store()
  local db = settings()
  if type(db.warm) ~= "table" then db.warm = {} end
  local w = db.warm
  for _, k in ipairs({ "done", "names", "stats" }) do
    if type(w[k]) ~= "table" then w[k] = {} end
    for _, kind in ipairs(ORDER) do
      if type(w[k][kind]) ~= "table" then w[k][kind] = {} end
    end
  end
  return w
end

-- 읽기 전용 접근: 계획·상태를 볼 때는 저장 변수에 아무것도 만들지 않는다(시작 승인 전에는 쓰지 않는다)
local EMPTY = {}
local function peek(field, kind)
  local w = settings().warm
  local t = type(w) == "table" and type(w[field]) == "table" and w[field][kind] or nil
  return type(t) == "table" and t or EMPTY
end

local function bump(kind, key)
  if W.svc then return end   -- 서비스 묶음은 저장 변수에 쓰지 않는다(서비스가 보관한다)
  local s = store().stats[kind]
  s[key] = (tonumber(s[key]) or 0) + 1
end

local function perTick()
  if W.svc and W.svc.rate then return W.svc.rate end   -- 서비스가 준 rate(1~4)는 그 묶음에만 쓴다
  local r = tonumber(settings().warmRate)
  if not r or r ~= math.floor(r) or r < 1 or r > K.PER_TICK_MAX then return K.PER_TICK end
  return r
end

function D.WarmBusy()
  return W.state == "running" or W.probe ~= nil
end

local function fcall(obj, method, ...)   -- 위젯 메서드를 안전하게 호출. 반환: ok, 값…
  if obj == nil then return false end
  local okm, f = pcall(function() return obj[method] end)
  if not okm or type(f) ~= "function" then return false end
  return A.Filter(pcall(f, obj, ...))
end

---------------------------------------------------------------------------
-- 이름 규칙
---------------------------------------------------------------------------
-- 한글 음절(U+AC00~U+D7A3)이 있는지: UTF-8 바이트 EA B0.. ~ ED 9E A3
local function hasHangul(t)
  return string.find(t, "\234[\176-\191][\128-\191]") ~= nil or string.find(t, "[\235\236][\128-\191][\128-\191]") ~= nil
    or string.find(t, "\237[\128-\157][\128-\191]") ~= nil or string.find(t, "\237\158[\128-\163]") ~= nil
end

-- 반환: 이름 또는 nil, 이유("empty" | "ctrl" | "markup" | "unknown" | "long" | "nohangul")
local function cleanName(t)
  if type(t) ~= "string" or not A.Pub(t) then return nil, "empty" end
  if string.find(t, "[%z\1-\31\127]") then return nil, "ctrl" end
  t = A.Trim(t)
  if t == "" then return nil, "empty" end
  if string.find(t, "|", 1, true) then return nil, "markup" end
  if PLACEHOLDER[t] or t == A.G("UNKNOWNOBJECT") or t == A.G("UNKNOWN") then return nil, "unknown" end
  if A.Utf8Len(t) > K.NAME_CHARS then return nil, "long" end
  if not hasHangul(t) then return nil, "nohangul" end
  return t
end
D.WarmNameClean = cleanName   -- 시험용

local function pickName(v)
  if type(v) == "string" then return v end
  if type(v) == "table" then
    local n = A.Field(v, "name") or A.Field(v, "itemName")
    if type(n) == "string" then return n end
  end
  return nil
end

-- 서비스 구동 방식의 이름 규칙(52.3절): 입력 방식의 cleanName 에 서비스가 다시 확인하는 규칙(tools/wowf_db/client_cache.py check_name)을
-- 더한다. 서비스가 거부할 이름을 애드온이 먼저 거르면 done 의 ok 가 서비스가 받은 이름 수와 맞는다.
--   - 허용 글자와 태그 모양: NpcNames.lua 의 D.NpcNameClean 을 쓴다(한글·마크업·기호·길이 순으로 보고 마지막이 40자 제한이라,
--     "long" 으로만 거부된 이름은 글자 규칙을 모두 통과한 것이다)
--   - 길이: 아이템·주문 80자, 퀘스트 100자(40자 제한은 쓰지 않는다)
--   - 주문의 개발용 내부 이름(`1.60.0 - …`)
-- 반환: 이름 또는 nil, 이유("empty" | "ctrl" | "markup" | "unknown" | "long" | "nohangul" | "symbol" | "internal")
local function svcCleanName(t, kind)
  local name, why = cleanName(t)
  if not name then return nil, why end
  if type(D.NpcNameClean) == "function" then
    local ok, n2, w2 = pcall(D.NpcNameClean, name)
    if ok and not n2 and w2 ~= "long" then return nil, w2 or "symbol" end
  end
  if A.Utf8Len(name) > (K.NAME_MAX[kind] or 80) then return nil, "long" end
  -- 서비스의 정리(NBSP 같은 공백을 일반 공백으로)를 거친 뒤의 모양으로 본다: `1.60.0\194\160- …` 도 내부 이름이다
  if kind == "spells" and string.find(A.Trim((string.gsub(name, "\194\160", " "))), "^%d+%.%d+%.%d+%s*%-") then return nil, "internal" end
  return name
end

-- 요청 뒤 API 로 이름을 읽는다(아이템·주문·퀘스트). 반환: 이름 또는 nil, 이유, 거부된 원문(있을 때만)
local function readName(kind, id)
  local why, keep = "empty", nil
  local clean = W.svc and svcCleanName or cleanName
  for _, path in ipairs(KIND[kind].reads) do
    local ok, v = A.CallP(path, id)
    if ok then
      local raw = pickName(v)
      if raw then
        local name, w2 = clean(raw, kind)
        if name then return name end
        why = w2
        if A.Pub(raw) then keep = raw end
      end
    end
  end
  return nil, why, keep
end

---------------------------------------------------------------------------
-- 오브젝트 이름 읽기: 숨은 툴팁 첫 줄. 후보는 probe 가 고른다
---------------------------------------------------------------------------
local function scanTip()
  if W.tip then return W.tip end
  local ok, tip = A.CallG("CreateFrame", "GameTooltip", "WowAskWarmScanTip", nil, "GameTooltipTemplate")
  if ok and tip then W.tip = tip end
  return W.tip
end

local function tipText(link)
  local tip = scanTip()
  if not tip then return nil, "notip" end
  fcall(tip, "SetOwner", A.G("UIParent"), "ANCHOR_NONE")
  fcall(tip, "ClearLines")
  local ok = fcall(tip, "SetHyperlink", link)
  local okt, t = fcall(A.G("WowAskWarmScanTipTextLeft1"), "GetText")
  fcall(tip, "Hide")
  if not ok then return nil, "link" end
  if not okt then return nil, "empty" end
  return t
end

local function infoText(link)
  if type(A.Lookup("C_TooltipInfo.GetHyperlink")) ~= "function" then return nil, "noapi" end
  local ok, info = A.CallP("C_TooltipInfo.GetHyperlink", link)
  if not ok then return nil, "link" end
  local lines = A.Field(info, "lines")
  local l1 = type(lines) == "table" and A.Field(lines, 1) or nil
  local t = A.Field(l1, "leftText")
  if type(t) ~= "string" then return nil, "empty" end
  return t
end

local function unitLink(id) return "unit:GameObject-0-0-0-0-" .. id .. "-0" end
local function objectLink(id) return "object:" .. id end
local CAND = {
  { key = "a",  label = "툴팁 SetHyperlink unit:GameObject", text = tipText,  link = unitLink },
  { key = "b",  label = "툴팁 SetHyperlink object:",        text = tipText,  link = objectLink },
  { key = "c1", label = "C_TooltipInfo unit:GameObject",    text = infoText, link = unitLink },
  { key = "c2", label = "C_TooltipInfo object:",            text = infoText, link = objectLink },
}
local CAND_BY = {}
for _, c in ipairs(CAND) do CAND_BY[c.key] = c end

-- 반환: 이름 또는 nil, 이유, 원문(규칙에 걸렸을 때 보여 주려고)
local function tryCand(c, id)
  local raw, why = c.text(c.link(id))
  if not raw then return nil, why or "empty" end
  local name, w2 = cleanName(raw)
  if name then return name end
  return nil, w2, raw
end

local function objectName(id)
  local c = CAND_BY[settings().objectMethod]
  if not c then return nil, "nomethod" end
  return tryCand(c, id)
end

---------------------------------------------------------------------------
-- 목록과 계획
---------------------------------------------------------------------------
-- 반환: 정리된 id 배열(1..ID_HI 의 정수, 중복 없음) 또는 nil, 이유("noids" | "nolist")
local function idList(kind)
  local G = A.G("WowAskDevToolsWarmIds")
  if type(G) ~= "table" then return nil, "noids" end
  local list = G[kind]
  if type(list) ~= "table" then return nil, "nolist" end
  local out, seen = {}, {}
  for i = 1, #list do
    local v = list[i]
    if type(v) == "number" and v == v and v == math.floor(v) and v >= 1 and v <= K.ID_HI and not seen[v] then
      seen[v] = true
      out[#out+1] = v
    end
  end
  return out
end

local function answered(code) return code == 1 or code == 2 end

-- 응답받지 않은 id (코드 3 은 다시 요청한다)
local function pendingIds(kind)
  local ids, why = idList(kind)
  if not ids then return nil, why end
  local done = peek("done", kind)
  local out = {}
  for _, id in ipairs(ids) do
    if not answered(done[id]) then out[#out+1] = id end
  end
  return out
end

-- 반환: 지원하면 true, 아니면 false, 이유("api" | "nomethod")
local function kindSupported(kind)
  local d = KIND[kind]
  if d.poll then
    local c = CAND_BY[settings().objectMethod]
    if not c then return false, "nomethod" end
    if c.text == infoText and type(A.Lookup("C_TooltipInfo.GetHyperlink")) ~= "function" then return false, "api" end
    return true
  end
  if type(A.Lookup(d.req)) ~= "function" then return false, "api" end
  return true
end

local WHY = {
  api = "이 클라이언트에 요청 함수가 없음(미지원)",
  nomethod = "읽는 방법을 아직 못 찾음(/wask warm probe objects)",
  noids = "id 목록(WarmIds.lua)이 없음",
  nolist = "목록에 이 종류가 없음",
  done = "남은 id 없음(모두 응답함)",
}

-- 반환: 실행할 단계 {{kind=, ids=}}, 건너뛴 것 {{kind=, why=}}
local function buildPlan(kinds)
  local plan, skipped = {}, {}
  for _, kind in ipairs(kinds) do
    local ok, why = kindSupported(kind)
    if not ok then
      skipped[#skipped+1] = { kind = kind, why = why }
    else
      local ids, w2 = pendingIds(kind)
      if not ids then skipped[#skipped+1] = { kind = kind, why = w2 }
      elseif #ids == 0 then skipped[#skipped+1] = { kind = kind, why = "done" }
      else plan[#plan+1] = { kind = kind, ids = ids } end
    end
  end
  return plan, skipped
end

local function etaText(n)
  local sec = math.ceil(n / (perTick() * 4)) + K.RETRY_AFTER
  if sec < 90 then return string.format("약 %d초", sec) end
  return string.format("약 %d분", math.ceil(sec / 60))
end

---------------------------------------------------------------------------
-- 이벤트 프레임 (실행 중에만 등록한다)
---------------------------------------------------------------------------
local function ensureFrame()
  if W.frame then return W.frame end
  local ok, f = A.CallG("CreateFrame", "Frame")
  if not ok or not f then return nil end
  fcall(f, "SetScript", "OnEvent", function(_, event, a1, a2)
    local okp, err = pcall(D.WarmOnEvent, event, a1, a2)
    if not okp then A.ReportError(err) end
  end)
  W.frame = f
  return f
end

local function setEvents(on, kinds)
  if on then W.evOk = 0 end   -- QS start 의 api 목록(ev)에 쓴다. 프레임을 못 만들면 0 으로 남는다
  local f = ensureFrame()
  if not f then return end
  if on then
    W.evList = { "PLAYER_LOGOUT" }
    for _, kind in ipairs(kinds) do
      for _, ev in ipairs(KIND[kind].events) do W.evList[#W.evList+1] = ev end
    end
    W.evMiss = {}
    for _, ev in ipairs(W.evList) do
      if not fcall(f, "RegisterEvent", ev) then W.evMiss[#W.evMiss+1] = ev   -- 모르는 이벤트 이름은 오류가 난다. 읽기로만 확인
      elseif ev ~= "PLAYER_LOGOUT" then W.evOk = W.evOk + 1 end
    end
    if #W.evMiss > 0 then say("받지 못하는 이벤트: " .. table.concat(W.evMiss, ", ") .. " (응답은 읽어서만 확인합니다)") end
  else
    for _, ev in ipairs(W.evList or {}) do fcall(f, "UnregisterEvent", ev) end
    W.evList = nil
  end
end

---------------------------------------------------------------------------
-- 서비스 구동 방식의 프레임 (기존 NAMES 와 QS 를 쓴다, 계약 52.3절. 새 프레임 없음)
--   NAMES: nc=<cid> 다음에 이름 i|s|q<id>=<이름>(최대 8개), 결과 코드 o2|o3|o4=<id,id,…>(필드당 40개까지). 한 줄 3500바이트 안.
--   QS: start(ids, api), pause(why), resume, done(why, ok, none, rej, to, fr, rs)
-- 수집 NAMES 는 프레임마다 pump 하지 않고 쌓인 바이트가 PUMP_BYTES 이상일 때, 일시 중지 때, 묶음 끝에서 pump 한다(27.2절과 같다).
---------------------------------------------------------------------------
local KEY = { items = "i", spells = "s", quests = "q" }   -- 이름 키 글자는 묶음의 wk 와 같아야 한다(다르면 서비스가 버린다)

local function svcPumpNow(s)
  if s.unpumped > 0 then A.Pump() end
  s.unpumped = 0
end

local function svcSendQS(s, fields)
  local ok, _, line = A.Emit("QS", fields)
  s.unpumped = s.unpumped + (line and string.len(line) or 0)
  return ok
end

-- 쌓인 이름·결과 코드를 NAMES 프레임 하나로 보낸다
local function svcFlush(s)
  if #s.pairs == 0 and #s.o[2] == 0 and #s.o[3] == 0 and #s.o[4] == 0 then return end
  local f = { { "nc", s.cid } }
  for _, p in ipairs(s.pairs) do f[#f+1] = { KEY[s.wk] .. p[1], p[2] } end
  for code = 2, 4 do
    if #s.o[code] > 0 then f[#f+1] = { "o" .. code, table.concat(s.o[code], ",") } end
  end
  local ok, _, line = A.Emit("NAMES", f)
  s.pairs, s.o, s.bytes = {}, { [2] = {}, [3] = {}, [4] = {} }, s.base
  if ok then s.frames = s.frames + 1 else s.sendFail = true end
  s.unpumped = s.unpumped + (line and string.len(line) or 0)
  if s.unpumped >= K.PUMP_BYTES then svcPumpNow(s) end
end

local function svcAddName(s, id, name)
  local cost = 1 + string.len(KEY[s.wk]) + string.len(tostring(id)) + 1 + string.len(A.Escape(name))   -- ;<키><id>=<이름>
  if s.bytes + cost > K.FRAME_BYTES - K.HEAD_RESERVE then svcFlush(s) end
  s.pairs[#s.pairs+1] = { id, name }
  s.bytes = s.bytes + cost
  if #s.pairs >= K.PAIRS_PER_FRAME then svcFlush(s) end
end

local function svcAddCode(s, code, id)
  local idlen = string.len(tostring(id))
  if s.bytes + idlen + 4 > K.FRAME_BYTES - K.HEAD_RESERVE then svcFlush(s) end   -- 새 목록(";o2=")이 되는 가장 큰 경우로 어림한다
  local list = s.o[code]
  s.bytes = s.bytes + idlen + (#list == 0 and 4 or 1)
  list[#list+1] = id
  if #list >= K.IDS_PER_LIST then svcFlush(s) end
end

-- 거부된 원문 표본 `<id>:<이유>:<원문 40자 이하>` (표본끼리는 `~` 로 잇는다. 원문의 `~`·제어 문자는 바꾼다. 프레임 이스케이프는 A.Emit 이 한다)
local function svcSample(id, why, raw)
  local t = ""
  if type(raw) == "string" then
    t = A.Utf8Truncate(raw, K.RS_CHARS)
    t = (string.gsub(t, "[%z\1-\31\127]", "?"))
    t = (string.gsub(t, "~", "-"))
  end
  return tostring(id) .. ":" .. tostring(why or "empty") .. ":" .. t
end

-- 요청 하나가 끝났다(서비스 방식). code: 1 응답함(name 이 있으면 이름, 없으면 이름으로 쓸 수 없음), 2 서버가 모른다고 답함(최종), 3 응답이 안 옴
-- 이름이 온 id 는 코드 1 로 보며 o* 에 넣지 않는다. 이름으로 쓸 수 없는 응답은 코드 4(최종)로 보낸다.
local function svcOutcome(s, id, code, name, why, raw)
  if code == 1 and name then
    s.ok = s.ok + 1
    svcAddName(s, id, name)
  elseif code == 2 then
    s.none = s.none + 1
    svcAddCode(s, 2, id)
  elseif code == 3 then
    s.to = s.to + 1
    svcAddCode(s, 3, id)
  else
    s.rej = s.rej + 1
    svcAddCode(s, 4, id)
    if #s.rs < K.RS_MAX then s.rs[#s.rs+1] = svcSample(id, why, raw) end
  end
end

local function svcPause(s, why)
  svcFlush(s)   -- 멈추기 전에 받은 결과는 먼저 보낸다
  svcSendQS(s, { { "cid", s.cid }, { "ev", "pause" }, { "why", why } })
  svcPumpNow(s)
end

local function svcResume(s)
  svcSendQS(s, { { "cid", s.cid }, { "ev", "resume" } })
end

-- 묶음 끝: 남은 결과를 보내고 done 을 보낸다. 채팅에는 한 줄만 쓴다
local function svcEnd(s, why)
  if why == "logout" then why = "off" end   -- 계약의 done why 목록에 logout 이 없다
  svcFlush(s)
  local f = { { "cid", s.cid }, { "ev", "done" }, { "why", why }, { "ok", s.ok }, { "none", s.none }, { "rej", s.rej },
              { "to", s.to }, { "fr", s.frames } }
  if #s.rs > 0 then f[#f+1] = { "rs", table.concat(s.rs, "~") } end
  svcSendQS(s, f)
  svcPumpNow(s)
  W.lastSvc = { wk = s.wk, n = s.n, ok = s.ok, none = s.none, rej = s.rej, to = s.to, why = why, left = s.left }
  local msg = string.format("warm(서비스) 묶음 끝: %s %d개 중 이름 %d, 서버에 없음 %d, 이름 못 씀 %d, 응답 없음 %d", s.wk, s.n, s.ok, s.none, s.rej, s.to)
  if why == "done" and s.more and settings().warmAuto ~= false then
    say(msg .. string.format(", 남은 약 %d개를 이어서 받습니다", s.left or 0))
    A.After(K.MORE_DELAY, function() if type(A.CollectPoll) == "function" then A.CollectPoll("more") end end)
  elseif why == "done" then
    say(msg)
  else
    say(msg .. " · 멈춤(" .. why .. ")")
  end
end

---------------------------------------------------------------------------
-- 실행
---------------------------------------------------------------------------
local function today()
  local ok, s = A.CallG("date", "%Y-%m-%d", A.Epoch())
  if ok and type(s) == "string" then return s end
  return nil
end

local function phaseLine(cur, tail)
  return string.format("warm %s %d/%d 이름 %d 실패 %d%s", cur.kind, cur.answered, #cur.todo, cur.named, cur.failed, tail or "")
end

local function schedule()
  local gen = W.gen
  A.After(K.TICK, function() if W.gen == gen and W.state == "running" then D.WarmStep() end end)
end

-- 요청 하나가 끝났다. code: 1 응답함, 2 서버가 모른다고 답함(최종), 3 응답이 안 옴(다음 실행에서 다시)
local function settle(cur, rec, code, name, why, raw)
  if cur.out[rec.id] ~= rec then return end
  cur.out[rec.id] = nil
  cur.nout = cur.nout - 1
  local sv = W.svc
  if sv then   -- 서비스 묶음: 저장 변수에 쓰지 않고 프레임으로 보낸다(서비스가 보관한다)
    if answered(code) then cur.answered = cur.answered + 1 end
    if code == 2 or code == 3 then cur.failed = cur.failed + 1 end
    if name then cur.named = cur.named + 1 end
    return svcOutcome(sv, rec.id, code, name, why, raw)
  end
  local w = store()
  w.done[cur.kind][rec.id] = code
  if answered(code) then cur.answered = cur.answered + 1 end
  if code == 2 or code == 3 then cur.failed = cur.failed + 1 end
  if name then
    w.names[cur.kind][rec.id] = name
    cur.named = cur.named + 1
  elseif code == 1 and why and why ~= "empty" then
    bump(cur.kind, "rejected")
  end
  if answered(code) and cur.answered >= cur.nextReport then
    cur.nextReport = cur.nextReport + K.PROGRESS_EVERY
    say(phaseLine(cur))
  end
end

local function finish(why)
  if W.state ~= "running" then return end
  local cur, sv = W.cur, W.svc
  if cur and why ~= "done" and not sv then say(phaseLine(cur, " · 멈춤(" .. why .. ")")) end
  W.state, W.gen = "idle", W.gen + 1
  W.cur, W.plan, W.paused, W.svc = nil, nil, nil, nil
  W.last = why
  setEvents(false)
  if sv then return svcEnd(sv, why) end   -- 서비스 묶음: done 프레임을 보내고 끝낸다(lastRun·입력 방식 안내는 쓰지 않는다)
  local day = today()
  if day then store().lastRun = day end
  if why == "done" then
    say("warm 끝: 계획을 모두 마쳤습니다")
  else
    say("warm 멈춤(" .. why .. "): 같은 명령을 다시 실행하면 응답받지 못한 id 부터 이어 받습니다")
  end
  if D.NpcNamesEnabled() then   -- 도는 동안 미룬 NPC 수집 확인을 다시 묻는다
    A.After(K.POLL_DELAY, function() if type(A.CollectPoll) == "function" then A.CollectPoll("warm") end end)
  end
end

local function nextPhase()
  W.pi = W.pi + 1
  local ph = W.plan[W.pi]
  if not ph then return finish("done") end
  W.cur = { kind = ph.kind, todo = ph.ids, next = 1, out = {}, nout = 0, answered = 0, named = 0, failed = 0, nextReport = K.PROGRESS_EVERY }
  if not W.svc then say(string.format("warm %s 시작: %d개", ph.kind, #ph.ids)) end
end

local function endPhase()
  if not W.svc then say(phaseLine(W.cur, " (끝)")) end
  nextPhase()
end

-- 서비스 방식에서 응답 이벤트 없이 읽은 값이 이 이유로 거부되면 응답은 온 것이다(자리표시·빈 값은 아직 안 온 것으로 본다)
local UNUSABLE = { ctrl = true, markup = true, long = true, nohangul = true, symbol = true, internal = true }

local function requestOk(kind, id)
  local ok = A.CallP(KIND[kind].req, id)
  return ok and true or false
end

local function stepInner()
  local now = A.Now()
  local dt = now - (W.lastTick or now)
  W.lastTick = now
  if dt < 0 or dt > 1 then dt = K.TICK end
  local why = D.Gate()
  if why then
    if W.paused == nil then
      if W.svc then svcPause(W.svc, why) else say("warm 일시 중지(" .. why .. ")") end
      W.gap = 0
    end
    W.paused = why
    W.pausedFor = W.pausedFor + dt
    W.gap = W.gap + dt
    if W.pausedFor >= K.PAUSE_LIMIT then return finish("pause_limit") end
    return schedule()
  end
  if W.paused then
    if W.svc then svcResume(W.svc) else say("warm 재개") end
    for _, rec in pairs(W.cur.out) do rec.at = rec.at + W.gap end   -- 멈춘 시간은 기다린 시간으로 세지 않는다
    W.paused, W.pausedFor, W.gap = nil, 0, 0
  end
  W.active = W.active + dt
  if W.svc and W.svc.sendFail then return finish("nosend") end
  if W.active >= K.TOTAL_LIMIT then return finish("limit") end
  local cur = W.cur
  local d = KIND[cur.kind]
  local budget, calls = perTick(), 0
  -- 1) 오래 기다린 요청: 읽어 보고, 없으면 한 번만 다시 요청, 그래도 없으면 실패(코드 3)
  for id, rec in pairs(cur.out) do
    if now - rec.at >= K.RETRY_AFTER then
      if d.poll then
        if calls < budget then
          calls = calls + 1
          local name, r = objectName(id)
          if r == "notip" or r == "noapi" or r == "nomethod" then return finish("api") end
          if name then settle(cur, rec, 1, name)
          elseif rec.tries >= 2 then settle(cur, rec, 3)
          else rec.tries, rec.at = 2, now end
        end
      else
        local name, rwhy, rraw = readName(cur.kind, id)
        if name then settle(cur, rec, 1, name)
        elseif W.svc and UNUSABLE[rwhy] then settle(cur, rec, 1, nil, rwhy, rraw)   -- 읽혔지만 이름으로 쓸 수 없음: 서비스에는 최종(코드 4)
        elseif rec.tries >= 2 then settle(cur, rec, 3)
        elseif calls < budget then
          calls = calls + 1
          rec.tries, rec.at = 2, now
          bump(cur.kind, "requests")
          if not requestOk(cur.kind, id) then
            W.apiErr = W.apiErr + 1
            if W.apiErr >= K.API_ERR_MAX then return finish("api") end
          else
            W.apiErr = 0
          end
        end
      end
    end
  end
  -- 2) 새 id
  while calls < budget and cur.nout < K.INFLIGHT_MAX and cur.next <= #cur.todo do
    local id = cur.todo[cur.next]
    cur.next = cur.next + 1
    calls = calls + 1
    local rec = { id = id, at = now, tries = 1 }
    cur.out[id] = rec        -- 요청 전에 올린다: 캐시에 있으면 이벤트가 요청 안에서 바로 올 수 있다
    cur.nout = cur.nout + 1
    bump(cur.kind, "requests")
    if d.poll then
      local name, r = objectName(id)
      if r == "notip" or r == "noapi" or r == "nomethod" then return finish("api") end
      if name then settle(cur, rec, 1, name) end
    elseif requestOk(cur.kind, id) then
      W.apiErr = 0
    else
      if cur.out[id] == rec then cur.out[id] = nil; cur.nout = cur.nout - 1 end   -- 요청 함수 오류: 완료 표시 없이 버린다
      W.apiErr = W.apiErr + 1
      if W.apiErr >= K.API_ERR_MAX then return finish("api") end
    end
  end
  if cur.next > #cur.todo and cur.nout == 0 then
    endPhase()
    if W.state ~= "running" then return end
  end
  schedule()
end

function D.WarmStep()
  if W.state ~= "running" then return end
  local ok, err = pcall(stepInner)
  if not ok then
    A.ReportError(err)
    finish("error")   -- 어떤 오류도 게임 동작을 막지 않는다: 이번 실행만 끝낸다
  end
end

-- 결과 이벤트: 우리가 요청한 id 만 본다(다른 애드온이 요청한 id 의 이벤트도 자주 온다)
function D.WarmOnEvent(event, id, success)
  if event == "PLAYER_LOGOUT" then
    if W.state == "running" then finish("logout") end
    return
  end
  local cur = W.cur
  if W.state ~= "running" or not cur or EV_KIND[event] ~= cur.kind or type(id) ~= "number" then return end
  local rec = cur.out[id]
  if not rec then return end   -- 이미 처리한 id(같은 id 의 두 번째 이벤트 포함)
  if A.Pub(success) and success == false then return settle(cur, rec, 2) end
  local name, why, raw = readName(cur.kind, id)
  settle(cur, rec, 1, name, why, raw)
end

local function startRun(plan, svc)
  W.state, W.gen = "running", W.gen + 1
  W.plan, W.pi, W.svc = plan, 0, svc
  W.active, W.paused, W.pausedFor, W.gap, W.lastTick, W.apiErr = 0, nil, 0, 0, A.Now(), 0
  if not svc then store() end   -- 승인한 뒤에야 저장 표를 만든다(계획·상태 보기는 쓰지 않는다). 서비스 묶음은 저장 변수에 쓰지 않는다
  local kinds = {}
  for _, ph in ipairs(plan) do kinds[#kinds+1] = ph.kind end
  setEvents(true, kinds)
  nextPhase()
  schedule()
end

---------------------------------------------------------------------------
-- 서비스 구동 방식의 시작 (계약 52.2절): 슬롯 레코드 kind="warm_names" 한 묶음
---------------------------------------------------------------------------
local function warmAutoOn()
  return settings().warmAuto ~= false   -- 기본 켜짐: 저장 값이 false 일 때만 꺼짐
end

-- 와스크 Collect.lua 의 sanitizeCid 와 같다
local function cleanCid(v)
  local c = string.gsub(tostring(v or ""), "[^%w_%-]", "")
  return string.sub(c, 1, 16)
end

-- 반환: wk, 정리한 id 배열, rate(없으면 nil). 형식이 틀리면 nil
local function svcValidate(rec)
  local wk = rec.wk
  if wk ~= "items" and wk ~= "spells" and wk ~= "quests" then return nil end
  local list = rec.ids
  if type(list) ~= "table" or #list < 1 or #list > K.SVC_ID_MAX then return nil end
  local ids, seen = {}, {}
  for i = 1, #list do
    local v = list[i]
    if type(v) ~= "number" or v ~= v or v ~= math.floor(v) or v < 1 or v > K.ID_HI then return nil end
    if not seen[v] then seen[v] = true; ids[#ids+1] = v end
  end
  local rate = nil
  if rec.rate ~= nil then
    local r = rec.rate
    if type(r) ~= "number" or r ~= math.floor(r) or r < 1 or r > K.PER_TICK_MAX then return nil end
    rate = r
  end
  return wk, ids, rate
end

local function readable(kind)
  for _, path in ipairs(KIND[kind].reads) do
    if type(A.Lookup(path)) == "function" then return true end
  end
  return false
end

-- QS start 의 api: 애드온이 확인한 기능 목록(req 요청 함수, ev 결과 이벤트 등록, rd 읽기 함수). 없는 것은 뺀다
local function svcApi(kind)
  local out = {}
  if type(A.Lookup(KIND[kind].req)) == "function" then out[#out+1] = "req" end
  if (W.evOk or 0) > 0 then out[#out+1] = "ev" end
  if readable(kind) then out[#out+1] = "rd" end
  return table.concat(out, ",")
end

-- 반환: true, 또는 false 와 거부 이유("off" | "locale" | "bad" | "busy" | "api"). 거부하면 호출한 쪽이 QS done 을 보낸다
function D.WarmSvcRun(rec, cid)
  if not warmAutoOn() then return false, "off" end
  if type(A.IsKo) == "function" and not A.IsKo() then return false, "locale" end   -- 한국어 클라이언트에서만(영어 이름은 모으지 않는다)
  local wk, ids, rate = svcValidate(rec)
  if not wk then return false, "bad" end
  local C = A.collect
  if W.state == "running" or W.probe ~= nil or D.NpcNamesBusy() or (type(C) == "table" and C.state == "running") then
    return false, "busy"   -- 입력 방식·probe·NPC 이름 수집·제목 수집과 함께 돌지 않는다
  end
  if type(A.Lookup(KIND[wk].req)) ~= "function" or not readable(wk) then return false, "api" end
  local s = { cid = cid, wk = wk, n = #ids, more = rec.more == 1 or rec.more == true, left = tonumber(rec.left), rate = rate,
              ok = 0, none = 0, rej = 0, to = 0, frames = 0, unpumped = 0, sendFail = false,
              pairs = {}, o = { [2] = {}, [3] = {}, [4] = {} }, rs = {} }
  s.base = 3 + string.len(A.Escape(cid))   -- "nc=<cid>"
  s.bytes = s.base
  startRun({ { kind = wk, ids = ids } }, s)
  svcSendQS(s, { { "cid", cid }, { "ev", "start" }, { "ids", #ids }, { "api", svcApi(wk) } })
  say(string.format("warm(서비스) 묶음 시작: %s %d개%s", wk, #ids, s.left and string.format(", 남은 약 %d개", s.left) or ""))
  return true
end

---------------------------------------------------------------------------
-- 오브젝트 probe: 읽는 방법 후보를 시험한다(보내지 않고 채팅창에만 결과를 찍는다)
---------------------------------------------------------------------------
local function cut(raw)
  return (string.gsub(A.Utf8Truncate(raw, 24), "|", "||"))
end

local function probeEnd(P)
  local first
  for _, id in ipairs(P.ids) do
    local row, parts = P.res[id], {}
    for _, c in ipairs(CAND) do
      local r = row[c.key]
      parts[#parts+1] = c.key .. "=" .. (r.name and ("'" .. r.name .. "'") or (r.why .. (r.raw and ("(" .. cut(r.raw) .. ")") or "")))
    end
    say(string.format("  %d: %s", id, table.concat(parts, " ")))
  end
  local sum = {}
  for _, c in ipairs(CAND) do
    sum[#sum+1] = string.format("%s %d/%d", c.key, P.hits[c.key], #P.ids)
    if not first and P.hits[c.key] > 0 then first = c.key end
  end
  say("오브젝트 이름 확인 끝: " .. table.concat(sum, " · "))
  if first then
    settings().objectMethod = first
    say(string.format("읽는 방법 %s(%s)을 저장했습니다. 이제 /wask warm objects 를 쓸 수 있습니다", first, CAND_BY[first].label))
  else
    say("이름을 읽은 방법이 없습니다. 저장하지 않았고, warm objects 는 쓸 수 없습니다 [미검증: 오브젝트는 id 로 요청하는 API 가 없음]")
  end
  W.probe = nil
end

local function probeStep(P)
  if W.probe ~= P then return end
  local now = A.Now()
  local dt = now - (P.lastTick or now)
  P.lastTick = now
  if dt < 0 or dt > 1 then dt = K.TICK end
  local why = D.Gate()
  if why then
    P.pausedFor = P.pausedFor + dt
    if P.pausedFor >= K.PAUSE_PROBE_LIMIT then
      W.probe = nil
      return say("오브젝트 이름 확인: 일시 중지가 길어 그만둡니다(" .. why .. ")")
    end
    P.base = P.base + dt                       -- 멈춘 시간만큼 조회 시각을 미룬다
    return A.After(K.TICK, function() probeStep(P) end)
  end
  local budget, calls = perTick(), 0
  while calls < budget and P.next <= #P.todo do
    local t = P.todo[P.next]
    if now < P.base + K.PROBE_AT[t.round] then break end
    P.next = P.next + 1
    calls = calls + 1
    local name, r, raw = tryCand(t.cand, t.id)
    local slot = P.res[t.id][t.cand.key]
    if name and not slot.name then
      slot.name = name
      P.hits[t.cand.key] = P.hits[t.cand.key] + 1
    elseif not name and not slot.name then
      slot.why, slot.raw = r or "empty", raw
    end
  end
  if P.next > #P.todo then return probeEnd(P) end
  A.After(K.TICK, function() probeStep(P) end)
end

local function koOk()
  if type(A.IsKo) == "function" and not A.IsKo() then
    say("한국어 클라이언트에서만 합니다(영어 이름은 모으지 않습니다)")
    return false
  end
  return true
end

local function probe(arg)
  if arg ~= "objects" then return say("사용법: /wask warm probe objects") end
  if W.probe then return say("오브젝트 이름 확인이 이미 진행 중입니다") end
  if W.state == "running" then return say("warm 이 도는 중에는 확인하지 않습니다. /wask warm stop 뒤에 하세요") end
  if D.NpcNamesBusy() then return say("NPC 이름 수집이 도는 중에는 확인하지 않습니다") end
  if not koOk() then return end
  local list, why = idList("objects")
  if not list then return say(WHY[why] .. ". tools/gen_warm_ids.py 로 만든 뒤 클라이언트를 다시 시작하세요") end
  if #list == 0 then return say("objects 목록이 비어 있습니다") end
  local ids = {}
  for i = 1, math.min(#list, K.PROBE_MAX) do ids[i] = list[i] end
  local P = { ids = ids, res = {}, hits = {}, todo = {}, next = 1, base = A.Now(), pausedFor = 0 }
  for _, c in ipairs(CAND) do P.hits[c.key] = 0 end
  for _, id in ipairs(ids) do
    P.res[id] = {}
    for _, c in ipairs(CAND) do P.res[id][c.key] = { why = "empty" } end
  end
  for round = 1, #K.PROBE_AT do
    for _, id in ipairs(ids) do
      for _, c in ipairs(CAND) do P.todo[#P.todo+1] = { id = id, cand = c, round = round } end
    end
  end
  W.probe = P
  say(string.format("오브젝트 이름 확인: id %d개를 후보 %d가지로 %d번씩 조회합니다. 전투·로딩·질문 중에는 멈춥니다. 결과는 저장하지 않고 채팅창에만 보입니다(읽은 방법만 저장)",
    #ids, #CAND, #K.PROBE_AT))
  probeStep(P)
end

---------------------------------------------------------------------------
-- 명령: /wask warm [items|spells|quests|objects|all | yes | stop | status | rate N | probe objects | reset]
---------------------------------------------------------------------------
local NOTICE = "캐시 워머(로컬 개발용 디버그 모드): 지정한 id 의 읽기 요청만 보내 게임이 이름을 캐시에 받아 두게 하고, 읽어 본 이름은 이 PC 의 저장 변수에만 적는다. "
  .. "이름 말고는 읽거나 저장하지 않는다(플레이어·대상·파티·위치 없음). 요청은 초당 최대 %d회, 전투·로딩·질문 중에는 멈춘다."
local USAGE = "사용법: /wask warm items|spells|quests|objects|all (계획 확인 뒤 yes 로 시작) | yes | stop | status | rate 1~4 | probe objects | reset | auto [on|off]"

local function countKeys(t)
  local n = 0
  for _ in pairs(t) do n = n + 1 end
  return n
end

local function kindCounts(kind)
  local c = { requested = 0, answered = 0, failed = 0, named = countKeys(peek("names", kind)) }
  for _, code in pairs(peek("done", kind)) do
    c.requested = c.requested + 1
    if answered(code) then c.answered = c.answered + 1 end
    if code == 2 or code == 3 then c.failed = c.failed + 1 end
  end
  if W.state == "running" and W.cur and W.cur.kind == kind then c.requested = c.requested + W.cur.nout end
  return c
end

function D.WarmStatus()
  local G = A.G("WowAskDevToolsWarmIds")
  local out = {}
  local head
  if W.state == "running" and W.cur then
    head = string.format("warm 실행 중%s: %s %d/%d%s", W.svc and "(서비스)" or "", W.cur.kind, W.cur.answered, #W.cur.todo, W.paused and (" (일시 중지: " .. W.paused .. ")") or "")
  elseif W.probe then
    head = "warm 오브젝트 이름 확인 중"
  else
    head = "warm 멈춤" .. (W.last and (" (지난 실행: " .. W.last .. ")") or "")
  end
  local build = type(G) == "table" and type(G.build) == "string" and ("목록 " .. G.build) or "목록 없음"
  out[#out+1] = string.format("%s · %s · 속도 틱당 %d회 · 오브젝트 읽기 방법 %s · 서비스 구동 %s", head, build, perTick(), tostring(settings().objectMethod or "미확인"),
    warmAutoOn() and "켜짐" or "꺼짐")
  local r = W.lastSvc
  if r and not (W.state == "running" and W.svc) then
    out[#out+1] = string.format("  지난 서비스 묶음: %s %d개 중 이름 %d, 서버에 없음 %d, 이름 못 씀 %d, 응답 없음 %d (%s)", r.wk, r.n, r.ok, r.none, r.rej, r.to, r.why)
  end
  for _, kind in ipairs(ORDER) do
    local list = type(G) == "table" and type(G[kind]) == "table" and #G[kind] or nil
    local c = kindCounts(kind)
    out[#out+1] = string.format("  %s: 전체 %s · 요청 %d · 응답 %d · 이름 %d · 실패 %d", kind, list and tostring(list) or "-", c.requested, c.answered, c.named, c.failed)
  end
  return out
end

local function showPlan(kinds)
  local plan, skipped = buildPlan(kinds)
  for _, s in ipairs(skipped) do say(string.format("  건너뜀 %s: %s", s.kind, WHY[s.why] or s.why)) end
  if #plan == 0 then
    W.confirm = nil
    for _, s in ipairs(skipped) do
      if s.why == "noids" then
        say("id 목록(WowAskDevToolsWarmIds)이 없습니다. tools/gen_warm_ids.py 로 dev/WowAskDevTools/WarmIds.lua 를 만든 뒤 클라이언트를 다시 시작하세요")
        break
      end
    end
    return say("warm: 시작할 것이 없습니다")
  end
  local total, parts = 0, {}
  for _, ph in ipairs(plan) do
    total = total + #ph.ids
    parts[#parts+1] = string.format("%s %d개", ph.kind, #ph.ids)
  end
  W.confirm = { action = "run", kinds = kinds, untilAt = A.Now() + K.CONFIRM_SEC }
  say(string.format(NOTICE, perTick() * 4))
  say(string.format("계획: %s · 틱당 %d회(초당 %d회) · 예상 %s (활동 한도 %d분, 응답받은 id 는 다음 실행에서 건너뜀)",
    table.concat(parts, " · "), perTick(), perTick() * 4, etaText(total), K.TOTAL_LIMIT / 60))
  say(string.format("시작하려면 %d초 안에 /wask warm yes 를 입력하세요", K.CONFIRM_SEC))
end

local function confirmYes()
  local c = W.confirm
  W.confirm = nil
  if not c or A.Now() > c.untilAt then return say("먼저 /wask warm items|spells|quests|objects|all (또는 reset) 으로 계획을 확인하세요") end
  if c.action == "reset" then
    if W.state == "running" then return say("실행 중에는 reset 하지 않습니다. 먼저 /wask warm stop") end
    settings().warm = nil
    return say("warm 기록(응답·이름·통계)을 지웠습니다. 읽는 방법과 속도 설정은 그대로입니다")
  end
  if W.state == "running" then return say("이미 실행 중입니다. " .. D.WarmStatus()[1]) end
  if W.probe then return say("오브젝트 이름 확인이 끝난 뒤에 시작하세요") end
  if D.NpcNamesBusy() then return say("NPC 이름 수집이 도는 중에는 시작하지 않습니다. 끝난 뒤에 하세요") end
  if not koOk() then return end
  local plan = buildPlan(c.kinds)
  if #plan == 0 then return say("warm: 시작할 것이 없습니다") end
  local parts = {}
  for _, ph in ipairs(plan) do parts[#parts+1] = string.format("%s %d개", ph.kind, #ph.ids) end
  say("warm 시작: " .. table.concat(parts, " · "))
  startRun(plan)
end

function D.WarmSlash(arg)
  arg = A.Trim(tostring(arg or ""))
  local cmd, rest = string.match(arg, "^(%S*)%s*(.-)$")
  if cmd == "items" or cmd == "spells" or cmd == "quests" or cmd == "objects" then
    if W.state == "running" then return say("이미 실행 중입니다. " .. D.WarmStatus()[1]) end
    if W.probe then return say("오브젝트 이름 확인이 끝난 뒤에 하세요") end
    showPlan({ cmd })
  elseif cmd == "all" then
    if W.state == "running" then return say("이미 실행 중입니다. " .. D.WarmStatus()[1]) end
    if W.probe then return say("오브젝트 이름 확인이 끝난 뒤에 하세요") end
    showPlan(ORDER)
  elseif cmd == "yes" or cmd == "확인" then
    confirmYes()
  elseif cmd == "stop" or cmd == "중지" then
    W.confirm = nil
    if W.probe then W.probe = nil; say("오브젝트 이름 확인을 그만뒀습니다") end
    if W.state == "running" then finish("off") else say("warm 은 멈춰 있습니다") end
  elseif cmd == "status" or cmd == "상태" then
    for _, line in ipairs(D.WarmStatus()) do say(line) end
  elseif cmd == "rate" then
    local r = tonumber(rest)
    if not r or r ~= math.floor(r) or r < 1 or r > K.PER_TICK_MAX then
      return say(string.format("rate 는 1~%d (틱당 요청 수, 틱 0.25초). 지금 %d", K.PER_TICK_MAX, perTick()))
    end
    settings().warmRate = r
    say(string.format("warm 요청 속도: 초당 최대 %d회", r * 4))
  elseif cmd == "probe" or cmd == "확인시험" then
    probe(rest)
  elseif cmd == "auto" or cmd == "자동" then
    if rest == "on" then
      settings().warmAuto = true
      say("warm 서비스 구동: 켜짐. 개발 모드 서비스가 요청을 두면 id 묶음을 받아 게임 안 입력 없이 실행합니다(끄기: /wask warm auto off)")
    elseif rest == "off" then
      settings().warmAuto = false
      if W.svc then finish("off") end   -- 도는 서비스 묶음은 off 로 끝낸다
      say("warm 서비스 구동: 꺼짐. 서비스가 준 묶음은 거부합니다(켜기: /wask warm auto on)")
    elseif rest == "" then
      say("warm 서비스 구동: " .. (warmAutoOn() and "켜짐" or "꺼짐") .. " (/wask warm auto on|off)")
    else
      say("사용법: /wask warm auto [on|off]")
    end
  elseif cmd == "reset" or cmd == "초기화" then
    if W.state == "running" then return say("실행 중에는 reset 하지 않습니다. 먼저 /wask warm stop") end
    W.confirm = { action = "reset", untilAt = A.Now() + K.CONFIRM_SEC }
    say(string.format("warm 기록(응답한 id·읽은 이름·통계)을 모두 지웁니다. 계속하려면 %d초 안에 /wask warm yes 를 입력하세요", K.CONFIRM_SEC))
  else
    for _, line in ipairs(D.WarmStatus()) do say(line) end
    say(USAGE)
  end
end

---------------------------------------------------------------------------
-- 와스크 공개 함수 감싸기(원본 파일은 바꾸지 않는다)
---------------------------------------------------------------------------
local orig = { Slash = A.Slash, CollectPoll = A.CollectPoll, CollectStart = A.CollectStart }

A.Slash = function(msg)
  local cmd = string.lower(A.Trim(tostring(msg or "")))
  if cmd == "warm" or string.sub(cmd, 1, 5) == "warm " then return D.WarmSlash(string.sub(cmd, 6)) end
  return orig.Slash(msg)
end

-- 워머가 도는 동안(probe 포함)에는 수집 확인(CP)을 보내지 않는다: NPC 이름 조회와 요청이 겹쳐 속도가 두 배가 되지 않게
A.CollectPoll = function(reason)
  if D.WarmBusy() then return false end
  return orig.CollectPoll(reason)
end

-- COLLECT 레코드(kind="warm_names") 시작. 거부하면 와스크 COLLECT 의 거부와 같은 모양의 QS done 을 보낸다(52.2절).
-- 다른 종류의 레코드는 그대로 아래 함수(NPC 이름 수집, 배포 애드온의 제목 수집)로 넘긴다
A.CollectStart = function(rec)
  if type(rec) ~= "table" or rec.kind ~= "warm_names" then return orig.CollectStart(rec) end
  local cid = cleanCid(rec.cid)
  if cid == "" then return false end
  local ok, started, why = pcall(D.WarmSvcRun, rec, cid)
  if not ok then
    A.ReportError(started)
    if W.state == "running" and W.svc and W.svc.cid == cid then finish("error"); return false end   -- 시작은 했는데 오류: 묶음만 끝낸다
    started, why = false, "error"
  end
  if started then return true end
  A.Emit("QS", { { "cid", cid }, { "ev", "done" }, { "why", why or "bad" }, { "ok", 0 }, { "none", 0 }, { "rej", 0 }, { "to", 0 }, { "fr", 0 } })
  A.Pump()
  return false
end
