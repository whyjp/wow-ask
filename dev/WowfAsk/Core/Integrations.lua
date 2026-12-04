-- WowfAsk 외부 애드온 연동 어댑터 (docs/31-godjohnson-integration.md).
-- 원칙: 표준 동작(웨이포인트, SetSuperTrackedQuestID)이 항상 먼저다. 연동은 그 뒤에 덧붙는 선택 기능이고,
-- 모든 외부 호출은 pcall 로 격리하며 실패해도 표준 동작은 그대로다. 상대 애드온 코드는 복사하지 않고 공개 전역만 호출한다.
-- 어댑터 표: { id, alias(슬래시), name, addon(애드온 폴더명), state() -> "none"|"nofunc"|"active", detail(), navigateMap(map,x,y,name) }
WowfAsk = WowfAsk or {}
local A = WowfAsk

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
      if ok and res == true then used = used or {}; used[#used + 1] = ad.name end
    end
  end
  return used
end

function I.StatusText(ad)
  local st = I.State(ad)
  if st == "off" then return ad.name .. " 연동: 꺼짐 (/wask " .. ad.alias .. " on 으로 켭니다)" end
  if st == "none" then return ad.name .. " 연동: " .. ad.name .. " 애드온이 없거나 활성 상태가 아닙니다 (없어도 와스크는 그대로 동작합니다)" end
  local okd, ver = pcall(ad.detail)
  local v = (okd and type(ver) == "string" and ver ~= "") and (" v" .. ver) or ""
  if st == "nofunc" then return ad.name .. " 연동: " .. ad.name .. v .. " 감지, 지도 안내 함수를 찾지 못해 연동하지 않습니다" end
  return ad.name .. " 연동: 사용 중" .. v .. " (지도 칩 클릭 시 " .. ad.name .. " 길안내도 함께 켭니다)"
end

function I.Slash(ad, arg)
  if arg == "on" then I.SetEnabled(ad.id, true); A.Print(ad.name .. " 연동을 켰습니다")
  elseif arg == "off" then I.SetEnabled(ad.id, false); A.Print(ad.name .. " 연동을 껐습니다 (/wask " .. ad.alias .. " on 으로 켭니다)")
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
  id = "godjohnson", alias = "gj", name = "갓존슨", addon = GJ_ADDON,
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
