-- WowfAsk 외부 애드온 연동 어댑터 (docs/31-godjohnson-integration.md).
-- 원칙: 표준 동작(웨이포인트, SetSuperTrackedQuestID)이 항상 먼저다. 연동은 그 뒤에 덧붙는 선택 기능이고,
-- 모든 외부 호출은 pcall 로 격리하며 실패해도 표준 동작은 그대로다. 상대 애드온 코드는 복사하지 않고 공개 전역만 호출한다.
-- 표시 글(name, desc, nofuncShort, nofuncText, activeText)은 한국어 원문 키(A.N)이고 화면에 낼 때 A.L 로 바꾼다.
-- 어댑터 표: { id, alias(슬래시), name, addon(애드온 폴더명), state() -> "none"|"nofunc"|"active", detail(), navigateMap(map,x,y,name),
--   followsQuest(퀘스트 추적을 스스로 따라가는 어댑터: 활성이면 다른 어댑터의 trackQuest 를 부르지 않는다),
--   trackQuest(questID) -> true|false, noEffect(효과 없음 표기), desc, nofuncShort(설정 화면용), nofuncText, activeText }
-- 우선순위는 등록 순서다: 갓존슨 > Questie > Leatrix.
WowfAsk = WowfAsk or {}
local A = WowfAsk
local L = A.L

local I = {}
A.Integrations = I
I.adapters = {}

function I.Register(ad) I.adapters[#I.adapters + 1] = ad end

function I.Get(key)
  for _, ad in ipairs(I.adapters) do
    if ad.id == key or ad.alias == key then return ad end
  end
  return nil
end

-- 설정: WowfAskDB.integrations[id] (기본 true. 명시적 false 만 끈다)
function I.Enabled(id)
  local t = A.DB().integrations
  return not (type(t) == "table" and t[id] == false)
end

function I.SetEnabled(id, on)
  local db = A.DB()
  if type(db.integrations) ~= "table" then db.integrations = {} end
  db.integrations[id] = on and true or false
  if type(A.RefreshSettings) == "function" then pcall(A.RefreshSettings) end   -- 설정 화면과 슬래시는 같은 저장소(단일 진실)
end

-- "off" 설정 꺼짐 | "none" 상대 애드온 없음/비활성 | "nofunc" 감지됐으나 필요한 함수 없음 | "active"
function I.State(ad)
  if not I.Enabled(ad.id) then return "off" end
  local ok, st = pcall(ad.state)
  if not ok or type(st) ~= "string" then return "none" end
  return st
end

-- 지도 지점 안내를 활성 어댑터에 위임. 좌표는 와스크 규약(0~100). 전투 중에는 호출하지 않는다.
-- 반환: 호출에 성공한 어댑터 이름 목록(없으면 nil)
function I.NavigateMap(map, x, y, name)
  if A.InCombat() then return nil end
  local used
  for _, ad in ipairs(I.adapters) do
    if I.State(ad) == "active" and type(ad.navigateMap) == "function" then
      local ok, res = pcall(ad.navigateMap, map, x, y, name)
      if ok and res == true then used = used or {}; used[#used + 1] = L(ad.name) end
    end
  end
  return used
end

-- 로그에 있는 퀘스트를 추적할 때의 연동. 표준 추적(SetSuperTrackedQuestID)은 호출자가 이미 했다.
-- 갓존슨처럼 추적을 스스로 따라가는 어댑터가 활성이면 아무것도 하지 않는다(중복 안내 금지).
-- 반환: 호출에 성공한 어댑터 이름 목록(없으면 nil)
function I.TrackQuest(questID)
  if A.InCombat() then return nil end
  if type(questID) ~= "number" or questID <= 0 or questID % 1 ~= 0 then return nil end
  for _, ad in ipairs(I.adapters) do
    if ad.followsQuest and I.State(ad) == "active" then
      -- followsQuest 는 함수일 수 있다(예: 갓존슨이 Questie 활성이라 SuperTrack 을 따라가지 않는 경우 false)
      local follows = ad.followsQuest
      if type(follows) == "function" then
        local okf, rf = pcall(follows)
        follows = not okf or rf ~= false
      end
      if follows then return nil end
    end
  end
  for _, ad in ipairs(I.adapters) do
    if type(ad.trackQuest) == "function" and I.State(ad) == "active" then
      local ok, res = pcall(ad.trackQuest, questID)
      if ok and (res == true or res == "tracked") then return { L(ad.name) }, res == "tracked" end
    end
  end
  return nil
end

-- 설정 화면용: 연동 설정과 무관한 감지 상태. 미리 설정할 수 있도록 설정이 꺼져 있어도 실제 감지 결과를 돌려준다.
function I.Detect(ad)
  local ok, st = pcall(ad.state)
  if not ok or type(st) ~= "string" then return "none" end
  return st
end

-- 설치 여부: 설치돼 있으면 true, 아니면 false, 알 수 없으면 nil
local function installed(name)
  local ok, v = A.CallP("C_AddOns.DoesAddOnExist", name)
  if ok and type(v) == "boolean" then return v end
  return nil
end

-- 설정 화면 한 행의 상태 문구와 색 종류("ok"|"dim"|"warn")
function I.RowStatus(ad)
  local st = I.Detect(ad)
  local on = I.Enabled(ad.id)
  local text, kind
  if st == "none" then
    local ins = installed(ad.addon)
    text = (ins == true and L("설치됨, 꺼져 있음")) or (ins == false and L("미설치")) or L("없음 또는 꺼져 있음")
    kind = "dim"
  elseif st == "nofunc" then
    text = ad.nofuncShort and L(ad.nofuncShort) or L("감지됨, 연동 함수 없음")
    kind = "warn"
  else
    text = L("활성")
    kind = "ok"
  end
  if ad.noEffect then text = L("%s · 효과 없음", text) end
  return (on and L("연동 켜짐 · %s", text) or L("연동 꺼짐 · %s", text)), kind   -- 핵심(연동 켜짐/꺼짐)을 앞에 둔다
end

function I.StatusText(ad)
  local st = I.State(ad)
  local name = L(ad.name)
  if st == "off" then return L("%s 연동: 꺼짐 (/wask %s on 으로 켭니다)", name, ad.alias) end
  if st == "none" then return L("%s 연동: %s 애드온이 없거나 활성 상태가 아닙니다 (없어도 와스크는 그대로 동작합니다)", name, name) end
  local okd, ver = pcall(ad.detail)
  local v = (okd and type(ver) == "string" and ver ~= "") and (" v" .. ver) or ""
  if st == "nofunc" then
    return L("%s 연동: %s%s 감지, %s", name, name, v, ad.nofuncText and L(ad.nofuncText) or L("지도 안내 함수를 찾지 못해 연동하지 않습니다"))
  end
  return L("%s 연동: 사용 중%s (%s)", name, v, ad.activeText and L(ad.activeText) or L("지도 버튼 클릭 시 %s 길안내도 함께 켭니다", name))
end

function I.Slash(ad, arg)
  if arg == "on" then I.SetEnabled(ad.id, true); A.Print(L("%s 연동을 켰습니다", L(ad.name)))
  elseif arg == "off" then I.SetEnabled(ad.id, false); A.Print(L("%s 연동을 껐습니다 (/wask %s on 으로 켭니다)", L(ad.name), ad.alias))
  end
  A.Print(I.StatusText(ad))
end

---------------------------------------------------------------------------
-- 갓존슨 어댑터 (GodJohnsonGoldBorder, 전역 GJCompanion)
-- 호출 계약: GJCompanion.NavigateMapLocation(uiMapID, x01, y01, name) -> true|false
--   uiMapID 양의 정수, x/y 0~1(와스크 좌표 0~100 을 100으로 나눔), name 문자열 또는 nil. 도트 호출(self 없음).
-- 퀘스트: 갓존슨이 C_SuperTrack.SetSuperTrackedQuestID 를 hooksecurefunc 로 따라가므로 추가 호출 없음(문서 참고).
---------------------------------------------------------------------------
local GJ_ADDON = "GodJohnsonGoldBorder"

local function gjLoaded()
  local ok, v = A.CallP("C_AddOns.IsAddOnLoaded", GJ_ADDON)
  if not ok then ok, v = A.CallG("IsAddOnLoaded", GJ_ADDON) end
  return ok and v == true
end

local function gjTable()
  local t = A.G("GJCompanion")
  if type(t) == "table" then return t end
  return nil
end

local function gjFunc()
  local f = A.Field(gjTable(), "NavigateMapLocation")
  if type(f) == "function" then return f end
  return nil
end

I.Register({
  id = "godjohnson", alias = "gj", name = A.N("갓존슨"), addon = GJ_ADDON,
  desc = A.N("지도 버튼 길안내를 함께 켭니다. 퀘스트는 갓존슨이 따라옵니다 (원본 Questie 활성 시 Questie 가 이어받음)"), nofuncShort = A.N("감지됨, 지도 안내 함수 없음"),
  -- 갓존슨은 GJCompanion.IsOriginalAddonActive('Questie') 가 참이면 SuperTrack 훅을 달지 않는다(Navigation.lua:1443, 1462).
  -- 그때는 퀘스트를 따라가지 않는 것으로 보고 Questie 어댑터가 이어받게 한다. 함수가 없거나 오류면 따라가는 것으로 본다.
  followsQuest = function()
    local f = A.Field(gjTable(), "IsOriginalAddonActive")
    if type(f) ~= "function" then return true end
    local ok, res = A.Filter(pcall(f, "Questie"))
    if ok and res == true then return false end
    return true
  end,
  state = function()
    if not gjLoaded() or not gjTable() then return "none" end
    if not gjFunc() then return "nofunc" end
    return "active"
  end,
  detail = function() return A.Field(gjTable(), "version") end,
  navigateMap = function(map, x, y, name)
    local f = gjFunc()
    if not f then return false end
    if type(map) ~= "number" or map <= 0 or map % 1 ~= 0 then return false end
    if type(x) ~= "number" or type(y) ~= "number" or x < 0 or x > 100 or y < 0 or y > 100 then return false end
    if type(name) ~= "string" or name == "" then name = nil end
    local ok, res = A.Filter(pcall(f, map, x / 100, y / 100, name))
    return ok and res == true
  end,
})

---------------------------------------------------------------------------
-- Questie 어댑터 (폴더 Questie, Forever 판 Questie_Forever.toc, 전역 Questie)
-- 공개 인터페이스(Questie.API)에는 추적/지도 핀 함수가 없다(이벤트·준비 확인·유닛 아이콘뿐, docs/31 3절).
-- 그래서 표준 API 로만 연동한다: C_QuestLog.AddQuestWatch(questID). Questie 가 Forever 에서 이 함수를
-- hooksecurefunc 로 따라가 추적창을 갱신한다(추적창을 끈 경우 지도 핀만) (QuestieTracker.lua:1270-1277).
-- 감지: IsAddOnLoaded("Questie") + 전역 Questie.API 표 + Questie.API.isReady == true (Interface 0 스텁은 이 표를 만들지 않는다).
---------------------------------------------------------------------------
local QUESTIE_ADDON = "Questie"

local function addonLoaded(name)
  local ok, v = A.CallP("C_AddOns.IsAddOnLoaded", name)
  if not ok then ok, v = A.CallG("IsAddOnLoaded", name) end
  return ok and v == true
end

local function questieApi()
  local q = A.G("Questie")
  if type(q) ~= "table" then return nil end
  local api = A.Field(q, "API")
  if type(api) == "table" then return api end
  return nil
end

local function addWatchFunc()
  local f = A.Lookup("C_QuestLog.AddQuestWatch")
  if type(f) == "function" then return f end
  return nil
end

I.Register({
  id = "questie", alias = "questie", name = "Questie", addon = QUESTIE_ADDON,
  desc = A.N("퀘스트 버튼 클릭 시 추적에 등록해 Questie 가 따라오게 합니다 (하나씩 전환)"), nofuncShort = A.N("감지됨, 준비 중 또는 추적 함수 없음"),
  nofuncText = A.N("아직 준비 중이거나 퀘스트 추적 함수(C_QuestLog.AddQuestWatch)가 없어 연동하지 않습니다"),
  activeText = A.N("퀘스트 버튼 클릭 시 퀘스트 로그 추적에 추가(이전에 와스크가 추가한 퀘스트는 전환)해 Questie 가 따라오게 합니다(추적창, 추적창을 껐다면 지도 핀만)"),
  state = function()
    if not addonLoaded(QUESTIE_ADDON) then return "none" end
    local api = questieApi()
    if not api then return "none" end
    if A.Field(api, "isReady") ~= true or not addWatchFunc() then return "nofunc" end
    return "active"
  end,
  detail = function()
    local ok, v = A.CallP("C_AddOns.GetAddOnMetadata", QUESTIE_ADDON, "Version")
    if ok and type(v) == "string" then return v end
    return nil
  end,
  -- 단일 추적(갓존슨과 같은 전환 동작): 새 퀘스트를 추적하면 와스크가 추가했던 이전 퀘스트만 해제한다.
  -- 사용자가 원래 추적하던 퀘스트(클릭 직전 GetQuestWatchType 이 non-nil)는 기억하지 않으므로 절대 해제하지 않는다.
  -- 같은 퀘스트 재클릭은 유지. 이전 퀘스트가 로그에서 사라졌으면 조용히 건너뛴다. 기억은 세션 변수(비영속).
  trackQuest = function(questID)
    if not addWatchFunc() then return false end
    local prev = I.questieAdded
    if prev and prev ~= questID then
      I.questieAdded = nil
      local okl, idx = A.CallP("C_QuestLog.GetLogIndexForQuestID", prev)
      local okp, pw = A.CallP("C_QuestLog.GetQuestWatchType", prev)
      if okl and type(idx) == "number" and idx > 0 and okp and pw ~= nil then
        A.CallP("C_QuestLog.RemoveQuestWatch", prev)
      end
    end
    local okw, wt = A.CallP("C_QuestLog.GetQuestWatchType", questID)
    if okw and wt ~= nil then return "tracked" end   -- 이미 추적 중: 다시 부르지 않음(연속 클릭 안전). 원래 추적이면 기억하지 않는다
    local ok, res = A.CallP("C_QuestLog.AddQuestWatch", questID)
    if ok and res ~= false then I.questieAdded = questID; return true end
    return false
  end,
})

---------------------------------------------------------------------------
-- Leatrix Maps 어댑터 (폴더 Leatrix_Maps): 감지만 하고 호출할 기능은 없다(설정은 저장되지만 효과 없음).
-- 공개 전역 함수/API 가 없고 슬래시 /ltm setmap <id> 는 C_Map.OpenWorldMap(id) 한 줄이다(Leatrix_Maps.lua:13318-13327).
-- 와스크 표준 동작이 이미 같은 API 를 쓰므로(UI/Refs.lua A.MapToRef) 호출할 것이 없다. 사용자 웨이포인트·퀘스트 추적 훅도 없다.
---------------------------------------------------------------------------
I.Register({
  id = "leatrix", alias = "leatrix", name = "Leatrix Maps", addon = "Leatrix_Maps", noEffect = true,
  desc = A.N("공개 인터페이스가 없어 연동할 기능이 없습니다 (감지만 합니다)"), nofuncShort = A.N("감지됨, 지원 안 함"),
  nofuncText = A.N("추적/길안내 공개 인터페이스가 없어 연동하지 않습니다 (표준 웨이포인트와 지도 열기는 그대로 Leatrix 지도에 표시됩니다)"),
  state = function()
    if not addonLoaded("Leatrix_Maps") then return "none" end
    return "nofunc"
  end,
  detail = function()
    local ok, v = A.CallP("C_AddOns.GetAddOnMetadata", "Leatrix_Maps", "Version")
    if ok and type(v) == "string" then return v end
    return nil
  end,
})
