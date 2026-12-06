-- WowAsk Refs: wowdb 참조 토큰 {s:ID}/{i:ID}/{q:ID}/{g:ID} 치환, 이름 해석, NAMES 프레임 (계약 13, 14, 16절)
-- 이름(단일 언어): koKR 이면 refs.ko -> WowAskDB.names -> 클라이언트 API -> refs.lk -> refs.n, 그 외 로케일은 API -> refs.n
-- 로컬 DB 값(로컬 한국어 이름 lk, NPC 좌표, 퀘스트 시작 NPC st, 택일 퀘스트 alt, 출처 ds/dx)은 서비스가 refs 에 채운다(계약 19.4)
-- 아이콘: 클라이언트 API 가 1순위, 그다음 refs.ic, 끝까지 없으면 종류 글자(기/템/퀘) 자리 표시
local _, A = ...
local L = A.L

A.NAMES_MAX = 300
A.NAMES_PER_FRAME = 8
A.REF_MAX = 16   -- 계약 16.1
A.UNKNOWN_ICON = "Interface\\Icons\\INV_Misc_QuestionMark"

-- 종류별 색과 아이콘(한 표): 칩, 본문 인라인 링크, 툴팁 머리가 같이 쓴다. 지도 지점(m)은 청록.
local SEM = A.Theme.SEMANTIC   -- 의미 색은 Core/Theme.lua 한 곳(종족·진영과 무관)
local COLOR = {}
for k, v in pairs(SEM.ref) do COLOR[k] = "|c" .. A.Theme.Esc(v) end
-- 갓존슨이 이 빌드에서 쓰는 경로만 (GossipFrame\GossipGossipIcon, Icons\INV_Misc_Map_01)
A.KIND_ICON = {
  q = "Interface\\GossipFrame\\AvailableQuestIcon",   -- 퀘스트 "!"
  g = "Interface\\GossipFrame\\GossipGossipIcon",     -- NPC (대화 말풍선)
  m = "Interface\\Icons\\INV_Misc_Map_01",            -- 지도 지점
}
-- NPC 종류(nk, 백엔드가 로컬 DB npc_flags/rank/던전 보스 목록으로 정한다, 계약 33절)별 색과 아이콘 후보. 이 표 한 곳만 고치면 버튼,
-- 본문 링크, 툴팁 머리가 함께 바뀐다(A.KindIcon, A.KindColor). icons 는 앞쪽부터 클라이언트에 있는 첫 경로를 쓰고(A.TextureUsable),
-- 하나도 없거나 nk 가 없는 일반 NPC 는 KIND_ICON.g(대화 말풍선)다. 색이 없으면 g 기본 주황.
-- 경로 근거: UI-TargetingFrame-Skull 은 설치된 GodJohnsonGoldBorder(DungeonPortrait221.lua)와 Leatrix_Maps 소스에, INV_Misc_Bone_Skull_02 는 Leatrix_Maps 소스에 있다 [관찰: 소스에 경로가 있음, 클라이언트 파일 존재 자체는 게임에서 보기 전까지 미확인].
-- GossipFrame 의 Taxi/Binder/Banker/Trainer/Vendor 는 기본 UI 이름이지만 이 클라이언트에 있는지는 게임에서 보기 전까지 [미검증]이라 후보 하나뿐이고 없으면 g 기본으로 떨어진다.
A.NPC_KIND = {
  boss    = { color = COLOR.boss, icons = { "Interface\\TargetingFrame\\UI-TargetingFrame-Skull", "Interface\\Icons\\INV_Misc_Bone_Skull_02" } },
  flight  = { icons = { "Interface\\GossipFrame\\TaxiGossipIcon" } },
  inn     = { icons = { "Interface\\GossipFrame\\BinderGossipIcon" } },
  bank    = { icons = { "Interface\\GossipFrame\\BankerGossipIcon" } },
  trainer = { icons = { "Interface\\GossipFrame\\TrainerGossipIcon" } },
  vendor  = { icons = { "Interface\\GossipFrame\\VendorGossipIcon" } },
}
A.NPC_GRADE = { [1] = A.N("엘리트"), [2] = A.N("희귀 엘리트"), [3] = A.N("보스"), [4] = A.N("희귀") }   -- refs.cl (Questie rank). 값은 한국어 원문, 보일 때 A.L
-- 퀘스트 상태별 아이콘(한 표): todo = 로그에 없고 미완료(아직 안 받음, 회색 ?), active = 로그에 있음(받음, 노란 !),
-- done = 완료(노란 ! + 초록 틴트). tint 는 칩 텍스처에는 SetVertexColor, 본문/툴팁 인라인 |T 에는 r:g:b 확장 인자로 준다
-- (클라이언트가 인라인 색을 못 받으면 A.QUEST_ICON_INLINE_TINT = false 로 끈다). 상태는 A.QuestInLog / A.QuestDone 만 쓴다(같은 목표의 택일 퀘스트가 로그에 있거나 완료면 그쪽 기준, UI/Refs.lua A.QuestLogId).
A.QUEST_STATE_ICON = {
  todo   = { tex = "Interface\\GossipFrame\\IncompleteQuestIcon" },
  active = { tex = "Interface\\GossipFrame\\AvailableQuestIcon" },
  done   = { tex = "Interface\\GossipFrame\\AvailableQuestIcon", tint = A.Theme.SEMANTIC.tint.done },
}
A.QUEST_ICON_INLINE_TINT = true

function A.QuestState(id)
  if type(A.QuestInLog) == "function" and A.QuestInLog(id) then return "active" end
  if type(A.QuestDone) == "function" and A.QuestDone(id) then return "done" end
  return "todo"
end

-- 퀘스트 토큰/칩의 아이콘 텍스처와 틴트 (퀘스트가 아니면 nil)
function A.QuestIconInfo(id)
  local e = A.QUEST_STATE_ICON[A.QuestState(id)]
  return e.tex, e.tint
end

-- 인라인 아이콘 마크업 |T..|t (퀘스트 done 은 틴트 인자 포함)
function A.InlineIcon(r, ic)
  local tint = (r and r.k == "q") and select(2, A.QuestIconInfo(r.id)) or nil
  if tint and A.QUEST_ICON_INLINE_TINT then
    return "|T" .. ic .. ":16:16:0:0:64:64:0:64:0:64:" .. math.floor(tint[1] * 255) .. ":" .. math.floor(tint[2] * 255) .. ":" .. math.floor(tint[3] * 255) .. "|t "
  end
  return "|T" .. ic .. ":16:16:0:0|t "
end
local GRAY = "|c" .. A.Theme.Esc(SEM.text.gray)

A.refPending = {}     -- "i2589" = true : 비동기 이름 대기 중
A.questRequested = {} -- RequestLoadQuestByID 를 이미 부른 퀘스트
A.itemRequested = {}  -- C_Item.RequestLoadItemDataByID 를 이미 부른 아이템
A.KIND_LETTER = { s = A.N("기"), i = A.N("템"), q = A.N("퀘"), g = A.N("인"), m = A.N("지") }   -- 값은 한국어 원문, 보일 때 A.L

function A.IsKo()
  local ok, loc = A.CallG("GetLocale")
  return ok and loc == "koKR"
end

local function requestItem(id)
  if A.itemRequested[id] then return end
  A.itemRequested[id] = true
  A.CallP("C_Item.RequestLoadItemDataByID", id)   -- GET_ITEM_INFO_RECEIVED / ITEM_DATA_LOAD_RESULT
end

local function num(v) if type(v) == "number" and v == v and v >= 1 and v < 1e9 then return math.floor(v) end return nil end
local function str(v) if type(v) == "string" and v ~= "" then return v end return nil end
local function coord(v) if type(v) == "number" and v == v and v >= 0 and v <= 100 then return math.floor(v * 10 + 0.5) / 10 end return nil end

-- 표시용 이름 정리: | 와 제어문자 제거, 30자
local function cleanName(s)
  s = string.gsub(s, "|", "")
  s = string.gsub(s, "[%z\1-\31\127]", "")
  return A.Utf8Truncate(A.Trim(s), 30)
end

-- 택일 퀘스트 표 { [퀘스트 id] = { 상대 id, ... } }: 받은 refs 의 alt 로 채운다(세션 동안, 대화 기록 복원도 CopyRefs 를 지난다)
A.questAlts = A.questAlts or {}
-- 로컬 한국어 이름 { ["q324"] = 이름 } 과 그 출처 { ["q324"] = "QuestieDB@e185058" }: 받은 refs 의 lk/ds(ref, 시작 NPC, 택일 퀘스트)를
-- 모아 refs 밖의 같은 id(택일 줄, refs 에 없는 토큰)에도 쓴다
A.localNames, A.localNameSrc = A.localNames or {}, A.localNameSrc or {}
A.LOCAL_NAMES_MAX = 300
local localNamesN = 0
function A.RememberLocalName(k, id, name, ds)
  if type(name) ~= "string" or name == "" or type(id) ~= "number" then return end
  if type(A.localNames) ~= "table" or type(A.localNameSrc) ~= "table" then A.localNames, A.localNameSrc, localNamesN = {}, {}, 0 end
  local key = k .. id
  if A.localNames[key] == nil then
    if localNamesN >= A.LOCAL_NAMES_MAX then A.localNames, A.localNameSrc, localNamesN = {}, {}, 0 end   -- 상한: 비우고 다시 모은다(다음 refs 가 다시 채움)
    localNamesN = localNamesN + 1
  end
  A.localNames[key] = name
  A.localNameSrc[key] = ds
end

-- 자료 출처 줄: 서비스가 로컬 DB 로 채운 값(lk 이름 ds, 좌표 dx)을 이번 렌더에서 실제로 썼을 때만 그 출처를 모은다.
-- 표기는 서비스가 DB 필드에서 만든 문자열 그대로다. 한 줄 = "자료: " + 처음 나온 순서의 고유 출처를 ", " 로 이은 것, A.SOURCE_LINE_MAX 글자에서 자른다.
A.SOURCE_LINE_MAX = 60
A.renderSources = {}
function A.SourcesReset() A.renderSources = {} end
function A.NoteSource(label)
  if type(label) ~= "string" or label == "" then return end
  for _, v in ipairs(A.renderSources) do if v == label then return end end
  A.renderSources[#A.renderSources + 1] = label
end
function A.SourceLine()
  if #A.renderSources == 0 then return nil end
  return A.Utf8Truncate(L("자료: %s", table.concat(A.renderSources, ", ")), A.SOURCE_LINE_MAX)
end
local function srcLabel(v) if type(v) == "string" and v ~= "" then return A.Utf8Truncate(string.gsub(v, "[|%c]", ""), 30) end return nil end

-- 슬롯 레코드의 refs 를 검증된 평범한 테이블로 복사 (최대 8)
function A.CopyRefs(refs)
  local out = {}
  if type(refs) ~= "table" then return out end
  for i = 1, #refs do
    local r = refs[i]
    -- 지도 지점(m)은 ID 가 없다: refs 안 순번을 id 로 쓴다(본문 링크 wfa:m:<순번>)
    if type(r) == "table" and r.k == "m" and (str(r.n) or str(r.ko)) and coord(r.x) and coord(r.y) then
      r = { k = "m", id = #out + 1, n = r.n, ko = r.ko, map = r.map, x = r.x, y = r.y, loc = r.loc }
    end
    if type(r) == "table" and (r.k == "s" or r.k == "i" or r.k == "q" or r.k == "g" or r.k == "m") and num(r.id) then
      local c = { k = r.k, id = num(r.id), n = str(r.n), ko = str(r.ko), lk = str(r.lk), lv = num(r.lv), min = num(r.min),
                  ic = num(r.ic), rk = num(r.rk), ds = srcLabel(r.ds), dx = srcLabel(r.dx) }
      if r.k == "i" then
        -- 장비/가방 아이템 (백엔드 자동 링크): 품질, 인벤토리 슬롯, 착용/가방 표시
        local qv = r.q
        c.qual = (type(qv) == "number" and qv == qv and qv >= 0 and qv <= 8) and math.floor(qv) or nil
        local sl = num(r.slot)
        c.slot = (sl and sl <= 19) and sl or nil
        c.eq = (r.eq == 1 or r.eq == true) and true or nil
        c.bag = (r.bag == 1 or r.bag == true) and true or nil
      end
      if r.k == "g" then
        -- NPC 종류와 툴팁 선택 필드(계약 33절): 없거나 모르는 값이면 키를 두지 않는다(일반 NPC 로 폴백)
        c.nk = (type(r.nk) == "string" and A.NPC_KIND[r.nk]) and r.nk or nil
        local cl, lx = num(r.cl), num(r.lx)
        c.cl = (cl and cl <= 4) and cl or nil
        if c.lv and c.lv > 100 then c.lv = nil end   -- 자리표시 레벨(9999)은 버린다
        c.lx = (lx and lx <= 100) and lx or nil
        c.sub, c.dg = str(r.sub) and cleanName(r.sub) or nil, str(r.dg) and cleanName(r.dg) or nil
        c.dk = (r.dk == "raid") and "raid" or nil
        if type(r.ab) == "table" then   -- 보스 기술 이름(예약, 계약 33.4): 지금 툴팁은 쓰지 않는다(A.NPC_TIP_ROWS 에 한 줄 더하면 보인다)
          local ab = {}
          for j = 1, math.min(#r.ab, 6) do if str(r.ab[j]) then ab[#ab+1] = cleanName(r.ab[j]) end end
          c.ab = #ab > 0 and ab or nil
        end
      end
      if r.k == "g" or r.k == "q" or r.k == "m" then
        -- NPC 위치, 퀘스트 목표 위치(백엔드가 게임 API 로 얻은 값 등). loc = "game" | "local" | "wowdb" ...
        c.map, c.x, c.y, c.zone = num(r.map), coord(r.x), coord(r.y), str(r.zone)
        local loc = str(r.loc)
        c.loc = loc and string.sub(loc, 1, 10) or nil
      end
      if r.k == "q" then
        -- 시작 NPC(st) 와 같은 목표의 택일 퀘스트(alt): 서비스가 로컬 DB 로 채운다(계약 19.4)
        local st = type(r.st) == "table" and r.st or nil
        if st and num(st.id) then
          c.st = { k = "g", id = num(st.id), n = str(st.n), lk = str(st.lk), map = num(st.map), x = coord(st.x), y = coord(st.y),
                   ds = srcLabel(st.ds), dx = srcLabel(st.dx) }
        end
        if type(r.alt) == "table" then   -- 항목: { id = 상대 퀘스트, lk = 로컬 한국어 이름 } (숫자만 와도 받는다)
          local alt, keep = {}, {}
          for j = 1, math.min(#r.alt, 8) do
            local e = r.alt[j]
            local v = num(type(e) == "table" and e.id or e)
            if v and v ~= c.id then
              local lk = type(e) == "table" and str(e.lk) or nil
              local ds = type(e) == "table" and srcLabel(e.ds) or nil
              alt[#alt+1] = v
              keep[#keep+1] = { id = v, lk = lk, ds = ds }   -- 대화 기록(SV)에 이름까지 남겨 /reload 뒤에도 택일 줄 이름이 같다
              A.RememberLocalName("q", v, lk, ds)
            end
          end
          if #alt > 0 then
            c.alt = keep
            if type(A.questAlts) ~= "table" then A.questAlts = {} end
            A.questAlts[c.id] = alt
          end
        end
      end
      A.RememberLocalName(c.k, c.id, c.lk, c.ds)
      if c.st then A.RememberLocalName("g", c.st.id, c.st.lk, c.st.ds) end
      out[#out+1] = c
      if #out >= A.REF_MAX then break end
    end
  end
  return out
end

function A.RefKey(k, id) return k .. id end

local function findRef(refs, k, id)
  if type(refs) ~= "table" then return nil end
  for _, r in ipairs(refs) do if r.k == k and r.id == id then return r end end
  return nil
end

---------------------------------------------------------------------------
-- 클라이언트 API (모두 시크릿 필터 통과)
---------------------------------------------------------------------------
local function wcall(obj, method, ...)
  if obj == nil then return false end
  local okm, f = pcall(function() return obj[method] end)
  if not okm or type(f) ~= "function" then return false end
  return A.Filter(pcall(f, obj, ...))
end

-- NPC 현지화 이름: 숨은 스캔 툴팁에 unit 하이퍼링크를 걸고 첫 줄을 읽는다 (16.3)
function A.NpcName(id)
  if not A.scanTip then
    local ok, tip = A.CallG("CreateFrame", "GameTooltip", A.GName("ScanTip"), nil, "GameTooltipTemplate")
    if not ok or not tip then return nil end
    A.scanTip = tip
  end
  local tip = A.scanTip
  wcall(tip, "SetOwner", A.G("UIParent"), "ANCHOR_NONE")
  wcall(tip, "ClearLines")
  local ok = wcall(tip, "SetHyperlink", "unit:Creature-0-0-0-0-" .. id .. "-0")
  if not ok then return nil end
  local line = A.G(A.GName("ScanTipTextLeft1"))
  local okt, t = wcall(line, "GetText")
  wcall(tip, "Hide")
  if okt and str(t) then return t end
  return nil
end

-- 지역 이름 (클라이언트 현지화): C_Map.GetMapInfo(map).name
-- 플레이어가 지금 있는 지도(uiMapID). 못 구하면 nil
function A.CurrentMapID()
  local ok, v = A.CallP("C_Map.GetBestMapForUnit", "player")
  if ok and type(v) == "number" then return v end
  return nil
end

function A.MapName(map)
  if not num(map) then return nil end
  local ok, info = A.CallP("C_Map.GetMapInfo", map)
  if ok and type(info) == "table" then return str(A.Field(info, "name")) end
  return nil
end

local function apiName(k, id)
  local key = A.RefKey(k, id)
  if k == "g" then
    return A.NpcName(id)
  elseif k == "s" then
    local ok, n = A.CallP("C_Spell.GetSpellName", id)
    if not (ok and str(n)) then ok, n = A.CallG("GetSpellInfo", id) end
    return ok and str(n) or nil
  elseif k == "i" then
    local ok, n = A.CallP("C_Item.GetItemNameByID", id)
    if not (ok and str(n)) then ok, n = A.CallG("GetItemInfo", id) end   -- 비동기: 없으면 GET_ITEM_INFO_RECEIVED
    n = ok and str(n) or nil
    if not n then A.refPending[key] = true; requestItem(id) end
    return n
  elseif k == "q" then
    local ok, n = A.CallP("C_QuestLog.GetTitleForQuestID", id)
    n = ok and str(n) or nil
    if not n and not A.questRequested[id] and type(A.Lookup("C_QuestLog.RequestLoadQuestByID")) == "function" then
      A.questRequested[id] = true
      A.CallP("C_QuestLog.RequestLoadQuestByID", id)   -- QUEST_DATA_LOAD_RESULT 에서 다시 그림
    end
    if not n then A.refPending[key] = true end
    return n
  end
  return nil
end

local function tex(ok, v) if ok and (num(v) or str(v)) then return v end return nil end
local function tenth(ok, ...) if not ok then return nil end return (select(10, ...)) end

-- 텍스처 경로가 이 클라이언트에 있는가: 숨은 텍스처에 SetTexture 해 보고 false 를 돌려주면 없는 것(UI/Refs.lua 의 칩 폴백과 같은 가정 [미검증]).
-- 반환값이 없거나 호출이 실패하면 있다고 본다(확인 못 한 경로를 막지는 않는다). 경로마다 한 번만 확인한다.
A.texProbe = {}
function A.TextureUsable(path)
  if type(path) ~= "string" or path == "" then return false end
  local c = A.texProbe[path]
  if c ~= nil then return c end
  local usable = true
  if not A.probeTex then
    local okp, t = wcall(A.G("UIParent"), "CreateTexture", nil, "BACKGROUND")
    if okp and t then
      wcall(t, "SetSize", 1, 1)
      wcall(t, "Hide")
      A.probeTex = t
    end
  end
  if A.probeTex then
    local ok, res = wcall(A.probeTex, "SetTexture", path)
    if ok and res == false then usable = false end
  end
  A.texProbe[path] = usable
  return usable
end

-- 참조의 종류 아이콘(퀘스트 제외, 퀘스트는 상태별 A.QuestIconInfo). NPC 는 종류(nk)별 첫 사용 가능 경로, 없으면 KIND_ICON.g.
-- 버튼, 본문 링크, 툴팁 머리가 모두 이 함수 하나를 쓴다.
function A.KindIcon(r)
  if r and r.k == "g" then
    local e = A.NPC_KIND[r.nk]
    for _, p in ipairs(e and e.icons or {}) do
      if A.TextureUsable(p) then return p end
    end
  end
  return r and A.KIND_ICON[r.k] or nil
end

-- 이름 글자색(|c..): NPC 종류 색(보스 붉은 주황 등), 없으면 종류 기본색
function A.KindColor(r)
  local e = r.k == "g" and A.NPC_KIND[r.nk] or nil
  return (e and e.color) or COLOR[r.k] or ""
end

local function apiIcon(k, id, r)
  if k == "s" then
    return tex(A.CallP("C_Spell.GetSpellTexture", id)) or tex(A.CallG("GetSpellTexture", id))
  elseif k == "i" then
    local ic = tex(A.CallP("C_Item.GetItemIconByID", id)) or tex(A.CallG("GetItemIcon", id))
    if not ic then
      local v = tenth(A.CallP("C_Item.GetItemInfo", id))
      if not (num(v) or str(v)) then v = tenth(A.CallG("GetItemInfo", id)) end
      if num(v) or str(v) then ic = v end
    end
    if not ic then A.refPending[A.RefKey(k, id)] = true; requestItem(id) end
    return ic
  elseif k == "q" then
    return (A.QuestIconInfo(id))   -- 상태별 (아직 안 받음 ? / 받음 ! / 완료 초록 !)
  elseif A.KIND_ICON[k] then
    return A.KindIcon(r or { k = k })
  end
  return nil
end

-- 좌표: refs 의 값만 쓴다(NPC 좌표가 없으면 백엔드가 로컬 대표 좌표를 채워 보낸다)
function A.RefCoords(r)
  return r.map, r.x, r.y
end

-- 반환: 이름, 출처("ko"|"dict"|"api"|"local"|"en"|nil)
function A.RefName(r)
  if r.k == "m" then   -- 지도 지점: 백엔드가 준 이름(한국어 로케일이면 ko 우선), 사전/API 없음
    local n = (A.IsKo() and r.ko) or r.n or r.ko
    if n then return cleanName(n), "ref" end
    return nil, nil
  end
  local key = A.RefKey(r.k, r.id)
  if A.IsKo() then
    if r.ko then
      A.NoteSource(r.ds)   -- 서비스가 로컬 DB 이름과 같다고 확인한 ko 면 ds 가 있다(자료 줄)
      return cleanName(r.ko), "ko"
    end
    local names = A.DB().names
    if type(names) == "table" and type(names[key]) == "string" and names[key] ~= "" then return names[key], "dict" end
  end
  local n = apiName(r.k, r.id)
  if n then
    A.refPending[key] = nil
    return cleanName(n), "api"
  end
  -- 로컬 한국어 이름(백엔드가 로컬 DB 로 채운 lk): 한국어 로케일에서만, 클라이언트 이름이 없을 때. NAMES 로 보내지 않는다
  if A.IsKo() then
    local lk, ds = r.lk, r.ds
    if not lk and type(A.localNames) == "table" then lk, ds = A.localNames[key], type(A.localNameSrc) == "table" and A.localNameSrc[key] or nil end
    if type(lk) == "string" and lk ~= "" then
      A.NoteSource(ds)   -- 자료 줄(서비스가 준 출처)
      return cleanName(lk), "local"
    end
  end
  if r.n then return cleanName(r.n), "en" end
  return nil, nil
end

-- 클라이언트 API -> refs.ic (퀘스트는 전용 텍스처). 없으면 nil (호출자가 종류 글자로 자리 유지)
function A.RefIcon(r)
  local ic = apiIcon(r.k, r.id, r)
  if ic then return ic end
  return r.ic
end

-- 아이템 품질 색: C_Item.GetItemQualityByID -> refs.q -> 기본 아이템 색. ITEM_QUALITY_COLORS 가 있으면 그 색
local QUALITY_HEX = { [0] = "9d9d9d", [1] = "ffffff", [2] = "1eff00", [3] = "0070dd", [4] = "a335ee", [5] = "ff8000",
                      [6] = "e6cc80", [7] = "00ccff", [8] = "00ccff" }
function A.ItemQuality(r)
  local ok, q = A.CallP("C_Item.GetItemQualityByID", r.id)
  if ok and type(q) == "number" and q >= 0 and q <= 8 then return math.floor(q) end
  return r.qual
end

function A.QualityColor(q)
  if type(q) ~= "number" then return nil end
  local t = A.G("ITEM_QUALITY_COLORS")
  local e = type(t) == "table" and A.Field(t, q) or nil
  if type(e) == "table" then
    local hex = A.Field(e, "hex")
    if type(hex) == "string" and string.find(hex, "^|c%x%x%x%x%x%x%x%x$") then return hex end
    local r_, g_, b_ = A.Field(e, "r"), A.Field(e, "g"), A.Field(e, "b")
    if type(r_) == "number" and type(g_) == "number" and type(b_) == "number" then
      return string.format("|cff%02x%02x%02x", math.floor(r_ * 255 + 0.5), math.floor(g_ * 255 + 0.5), math.floor(b_ * 255 + 0.5))
    end
  end
  return QUALITY_HEX[q] and ("|cff" .. QUALITY_HEX[q]) or nil
end

-- 한 토큰 -> 표시 문자열 (|T아이콘|t 색 이름 |r 회색 값)
function A.FormatRef(r)
  local name = A.RefName(r)
  if not name then return "" end
  local ic = A.RefIcon(r)
  local s
  if ic then s = A.InlineIcon(r, ic)
  else s = GRAY .. "[" .. (A.KIND_LETTER[r.k] and L(A.KIND_LETTER[r.k]) or "?") .. "]|r " end   -- 아이콘 자리 유지
  if r.k == "m" then
    -- 위치는 지도 핀 아이콘 하나로 보인다(사용자 결정 2026-12-03). 이름과 좌표는 마우스를 올리면 툴팁에, 클릭하면 지도에 표시한다.
    -- 목표가 지금 있는 지역이 아니면 지역 이름을 글자로 함께 보인다(지금 지역을 모르거나 지도가 없으면 이름을 보인다).
    local here = r.map ~= nil and A.CurrentMapID() == r.map
    if here then return "|Hwfa:m:" .. r.id .. "|h" .. string.gsub(s, " $", "") .. "|h" end
    return "|Hwfa:m:" .. r.id .. "|h" .. s .. COLOR.m .. "[" .. name .. "]|r|h"
  end
  -- 본문 링크(퀘스트 보기 등): |Hwfa:<k>:<id>|h ... |h 로 감싸 말풍선 프레임의 OnHyperlinkClick 으로 받는다.
  -- 이름은 칩과 같은 색의 [대괄호] 하이퍼링크 모양으로 plain text 가 남지 않게 한다.
  local color = A.KindColor(r)
  if r.k == "i" then
    color = A.QualityColor(A.ItemQuality(r)) or color
    if r.eq then s = s .. GRAY .. L("착용") .. "|r " end   -- 장비: 아이콘 옆 작은 '착용' 표식(글자)
  end
  s = "|Hwfa:" .. r.k .. ":" .. r.id .. "|h" .. s .. color .. "[" .. name .. "]|r|h"
  if r.k == "g" then
    -- NPC 위치(지역 x, y)는 본문에 쓰지 않는다: 툴팁(A.RefPlace)과 클릭 지도 표시로 본다(사용자 결정 2026-12-03).
    -- RefPlace 는 좌표 출처(dx)를 말풍선 자료 줄에 모으므로 계산만 해 둔다.
    A.RefPlace(r)
  elseif r.k == "i" and r.lv then s = s .. " " .. GRAY .. L("(템렙 %s)", r.lv) .. "|r"
  elseif r.lv then s = s .. " " .. GRAY .. "(Lv " .. r.lv .. ")|r" end
  return s
end

-- NPC 위치 표기 "지역 x, y" (지역: 클라이언트 이름 -> refs.zone, 단일 언어)
function A.RefPlace(r)
  local map, x, y = A.RefCoords(r)
  if x and y then A.NoteSource(r.dx) end   -- 서비스가 로컬 DB 로 채운 좌표면 그 출처(dx)를 자료 줄에
  local zone = A.MapName(map) or (r.zone and cleanName(r.zone))
  local xy = (x and y) and (string.format("%.1f", x) .. ", " .. string.format("%.1f", y)) or nil
  if zone and xy then return zone .. " " .. xy end
  return zone or xy
end

-- NPC 툴팁 줄(계약 33절): 이름 머리 아래에 위에서부터 한 줄씩. 각 행은 f(r) -> 글자, [r, g, b] 이고 nil 이면 그 줄을 건너뛴다
-- (필드가 없는 NPC 는 위치 줄만 남는다). 줄을 더하려면(보스 기술 "기술: 가, 나" 등) 이 목록에 행 하나를 끼워 넣으면 된다.
-- 지도 클릭 안내 줄은 UI/Refs.lua 가 맨 끝에 따로 붙인다.
function A.NpcTipTitleColor(r)
  if r.nk == "boss" then return 1, 0.42, 0.35 end
  return 1, 0.65, 0.3
end

A.NPC_TIP_ROWS = {
  function(r) if r.sub then return "<" .. r.sub .. ">", 0.75, 0.75, 0.75 end end,                -- 직책
  function(r)                                                                                      -- 레벨, 등급
    local parts = {}
    if r.lv then parts[#parts+1] = L("레벨 %s", r.lv .. ((r.lx and r.lx > r.lv) and ("-" .. r.lx) or "")) end
    if r.nk == "boss" and r.cl ~= 3 then parts[#parts+1] = L("보스") end
    if A.NPC_GRADE[r.cl] then parts[#parts+1] = L(A.NPC_GRADE[r.cl]) end
    if #parts > 0 then return table.concat(parts, ", "), 1, 1, 1 end
  end,
  function(r) if r.dg then return (r.dk == "raid" and L("레이드: %s", r.dg) or L("던전: %s", r.dg)), 1, 0.82, 0 end end,   -- 소속 던전
  function(r)                                                                                      -- 위치 (던전 보스의 좌표는 입구)
    local where = A.RefPlace(r)
    if where then return (r.loc == "entrance" and L("입구: %s", where) or where), 1, 1, 1 end
  end,
}

-- 문자열 안의 토큰 치환. refs 에 없는 ID 는 방어적으로 API 이름만 시도, 없으면 지운다.
-- {m:이름@x,y} -> refs 의 같은 이름 지도 지점(좌표가 가장 가까운 것). 없으면 링크 없이 색과 아이콘만.
local function renderMapToken(refs, name, xs, ys)
  local x, y = tonumber(xs), tonumber(ys)
  local best, bd
  for _, r in ipairs(refs or {}) do
    if r.k == "m" and (r.n == name or r.ko == name) then
      local d = (x and y and r.x and r.y) and math.abs(r.x - x) + math.abs(r.y - y) or 0
      if not best or d < bd then best, bd = r, d end
    end
  end
  if best then
    local ok, s = pcall(A.FormatRef, best)
    if ok then return s end
  end
  return "|T" .. A.KIND_ICON.m .. ":16:16:0:0|t " .. COLOR.m .. "[" .. cleanName(name) .. "]|r"   -- 좌표는 본문에 쓰지 않는다(링크가 없으니 이름만)
end

function A.RenderTokens(text, refs)
  if type(text) ~= "string" then return "" end
  text = string.gsub(text, "{m:([^@}]+)@([%d%.]+),([%d%.]+)}", function(name, xs, ys)
    return renderMapToken(refs, name, xs, ys)
  end)
  return (string.gsub(text, "{([siqg]):(%d%d?%d?%d?%d?%d?%d?%d?)}", function(k, ids)
    local id = tonumber(ids)
    local r = findRef(refs, k, id) or { k = k, id = id }
    local ok, s = pcall(A.FormatRef, r)
    if ok then return s end
    return ""
  end))
end

---------------------------------------------------------------------------
-- NAMES 프레임 (13.4)
---------------------------------------------------------------------------
local function rememberName(key, name)
  local db = A.DB()
  db.names = type(db.names) == "table" and db.names or {}
  db.namesOrder = type(db.namesOrder) == "table" and db.namesOrder or {}
  if db.names[key] == nil then table.insert(db.namesOrder, key) end
  db.names[key] = name
  while #db.namesOrder > A.NAMES_MAX do
    local old = table.remove(db.namesOrder, 1)
    db.names[old] = nil
  end
end

-- refs 에서 클라이언트 API 로 새로 확인된 한글 이름(영어 n 과 다른 것)을 모아 NAMES 1개로 보낸다
function A.LearnNames(refs)
  if type(refs) ~= "table" or not A.IsKo() then return 0 end   -- 한글 이름 학습은 koKR 에서만
  local db = A.DB()
  local names = type(db.names) == "table" and db.names or {}
  local fields = {}
  for _, r in ipairs(refs) do
    local key = A.RefKey(r.k, r.id)
    if names[key] == nil and not r.ko then
      local name, src = A.RefName(r)
      if src == "api" and name and name ~= r.n and #fields < A.NAMES_PER_FRAME then
        fields[#fields+1] = { key, name }
      end
    end
  end
  -- 지역 이름 m<map> (16.3): 클라이언트 이름이 영어 zone 과 다를 때만
  for _, r in ipairs(refs) do
    if r.k == "g" and r.map and #fields < A.NAMES_PER_FRAME then
      local key = "m" .. r.map
      local dup = false
      for _, kv in ipairs(fields) do if kv[1] == key then dup = true end end
      local mn = A.MapName(r.map)
      if not dup and names[key] == nil and mn and mn ~= r.zone then fields[#fields+1] = { key, cleanName(mn) } end
    end
  end
  if #fields == 0 then return 0 end
  for _, kv in ipairs(fields) do rememberName(kv[1], kv[2]) end
  if A.CanSend() then
    A.Emit("NAMES", fields)
    A.Pump()
  end
  return #fields
end

-- 비동기 이름 도착 (GET_ITEM_INFO_RECEIVED / QUEST_DATA_LOAD_RESULT)
function A.OnNameData(kind, id)
  id = num(id)
  if not id then return end
  local key = A.RefKey(kind, id)
  if not A.refPending[key] then return end
  -- 대화의 모든 도우미 메시지에서 다시 학습하고 다시 그린다
  for _, m in ipairs(A.chat) do
    if m.role == "bot" and m.refs then A.LearnNames(m.refs) end
  end
  if type(A.OnChatRefsChanged) == "function" then pcall(A.OnChatRefsChanged) end
end
