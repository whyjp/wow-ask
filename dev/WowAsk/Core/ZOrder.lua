-- WowAsk ZOrder: UI 층 순서(strata/level)의 유일한 출처. 모든 UI 프레임은 Kit 의 makeFrame 을 거쳐 A.ApplyZ 로 층을 받고,
-- 흩어진 SetFrameStrata/SetFrameLevel 호출은 없다. README "UI 층 순서" 참고.
--
-- 두 겹으로 정한다.
--   1) 애드온 안의 층(A.Z): 프레임 level = 층 level + offset. 층에 등록되지 않은 하위 프레임(템플릿이 만든 것 포함)은 부모 level+1
--      로 재귀 설정한다. 층 사이 간격(10)은 한 층 안의 최대 깊이보다 커야 한다(대화 층: 스크롤 0, 내용 +1, 말풍선 +2, 말풍선의
--      하위 +3). 오버레이(설정 창)와 가림막은 strata 를 한 단계 위로 올려 level 이 흔들려도 대화 위에 있다.
--   2) 애드온 사이의 묶음 순서: 정식(WowAsk)과 dev(WowAsk-dev)가 함께 로드되면 한 전역 등록부(A.Z_GLOBAL)에 서로를 등록하고,
--      가장 최근에 열거나 누른 애드온이 맨 위 묶음이 된다. 묶음 level 기준 = 순위 x SPAN. 한 묶음의 모든 프레임이 연속 구간에
--      모이므로 한 애드온의 패널이 다른 애드온의 패널 사이에 끼지 않는다. 묶음 사이를 strata 로 가를 수는 없어(두 묶음 모두
--      DIALOG 와 FULLSCREEN_DIALOG 를 쓴다) 둘 이상 로드된 동안에는 창 층(DIALOG, FULLSCREEN_DIALOG)을 FULLSCREEN_DIALOG 한
--      strata 로 모으고 FULLSCREEN_DIALOG 층에 BIAS 를 더해 안쪽 순서를 그대로 둔다. 하나만 로드되면 (2)는 아무 일도 하지 않는다.
local _, A = ...

A.Z = {
  launcher = { strata = "MEDIUM", level = 10 },            -- 실행 아이콘 (UIParent 직속)
  window   = { strata = "DIALOG", level = 10 },            -- 메인 창 배경
  chat     = { strata = "DIALOG", level = 20 },            -- 대화 스크롤(+0), 내용(+1), 말풍선/아바타/참조 칩/링크(+2~)
  controls = { strata = "DIALOG", level = 30 },            -- 입력, 전송, 추천 칩, 옵션 체크, i 버튼
  float    = { strata = "DIALOG", level = 40 },            -- '↓ 새 답변' (대화 영역 위에 뜸)
  alert    = { strata = "DIALOG", level = 42 },            -- 슬롯 소진 복구 버튼
  grip     = { strata = "DIALOG", level = 44 },            -- 크기 조절 손잡이
  picker   = { strata = "DIALOG", level = 46 },            -- 퀘스트 고르기: 바깥 클릭 받이(+0), 목록 팝업(+1), 목록 항목(+2)
  header   = { strata = "DIALOG", level = 50 },            -- 제목 줄(+0), 설정/투명 모드/X(+1)
  popup    = { strata = "DIALOG", level = 60 },            -- 답변 팝업(창을 닫았을 때): 바탕(+0), 스크롤(+1), 내용(+2), 말풍선(+3~), 제목 줄(+20), 제목 줄 버튼(+21)
  modal    = { strata = "FULLSCREEN_DIALOG", level = 10 }, -- 설정 창 가림막 (헤더 아래 창 전체, 마우스·휠 흡수)
  overlay  = { strata = "FULLSCREEN_DIALOG", level = 20 }, -- 설정 창(기억 탭 포함, +0)과 그 자식(+1~)
  tooltip  = { strata = "TOOLTIP" },                       -- GameTooltip (클라이언트 기본값, 건드리지 않음)
}
A.zFrames = {}   -- ApplyZ 를 거친 프레임 (적용 순서 = 생성 순서; ReapplyZ 가 같은 순서로 다시 적용)

-- 묶음 간격. 한 묶음의 가장 높은 level(overlay 20 + offset + 하위 깊이, BIAS 포함)이 SPAN 보다 작아야 한다(시험이 지킨다).
-- 한 strata 의 level 상한은 10000 이므로 묶음은 (10000 / SPAN) 개까지 구별된다.
local SPAN = 200
local BIAS = 100   -- 둘 이상 로드된 동안 FULLSCREEN_DIALOG 층(modal, overlay)에 더하는 값: DIALOG 층의 최대 level(popup 60+21+하위)보다 크다
A.Z_SPAN, A.Z_BIAS = SPAN, BIAS

---------------------------------------------------------------------------
-- 애드온 사이의 등록부 (전역 A.Z_GLOBAL). 자료만 담는다: order = 애드온 이름, 뒤에서 앞(마지막이 맨 위 묶음), inst[이름].reapply = 그
-- 애드온이 자기 프레임에 층을 다시 적용하는 함수. 판(v)이 다르면 서로 읽을 수 없으므로 덮어쓰지 않고 이 애드온만의 등록부를 쓴다.
---------------------------------------------------------------------------
local REG_V = 1
local reg = _G[A.Z_GLOBAL]
if type(reg) ~= "table" or reg.v ~= REG_V then
  local fresh = { v = REG_V, order = {}, inst = {} }
  if reg == nil then _G[A.Z_GLOBAL] = fresh end
  reg = fresh
end

local function rankOf(id)
  for i, v in ipairs(reg.order) do
    if v == id then return i end
  end
  return nil
end

-- 반환: 둘 이상 로드됐는가, 내 순위(0 = 맨 뒤 묶음), 로드된 애드온 수
function A.ZInfo()
  local n = #reg.order
  return n > 1, (rankOf(A.ADDON) or 1) - 1, n
end

-- 층 z 가 지금 놓일 (strata, 묶음 기준 level)
local function place(z)
  local multi, rank = A.ZInfo()
  local strata, level = z.strata, z.level
  if not multi then return strata, level end
  if strata == "DIALOG" or strata == "FULLSCREEN_DIALOG" then
    if strata == "FULLSCREEN_DIALOG" then level = level + BIAS end
    strata = "FULLSCREEN_DIALOG"
  end
  return strata, level + rank * SPAN
end

local function zSet(frame, strata, level)
  pcall(function() frame:SetFrameStrata(strata) end)
  if level then pcall(function() frame:SetFrameLevel(level) end) end
end

-- 층이 없는 하위 프레임만 부모 level+1 로 (부모 SetFrameLevel 은 자식에게 전파되지 않는다)
local function zChildren(frame, strata, level)
  local ok, kids = pcall(function() return { frame:GetChildren() } end)
  if not ok or type(kids) ~= "table" then return end
  for _, c in ipairs(kids) do
    local okz, tag = pcall(function() return c.waZ end)
    if okz and tag == nil then
      zSet(c, strata, level + 1)
      zChildren(c, strata, level + 1)
    end
  end
end

-- 프레임을 누르면(마우스 누름) 이 애드온 묶음이 맨 위로 온다. 처음 층을 받을 때 한 번만 건다.
local function onMouseDown() A.ZRaise() end

-- frame 을 layer 층(offset 만큼 위)에 둔다. 반환: 적용한 level (실패 nil)
function A.ApplyZ(frame, layer, offset)
  local z = A.Z[layer]
  if frame == nil or not z or not z.level then return nil end
  offset = offset or 0
  local okt, tag = pcall(function() return frame.waZ end)
  if not okt then return nil end
  if tag == nil then
    A.zFrames[#A.zFrames+1] = frame
    pcall(function() frame:HookScript("OnMouseDown", onMouseDown) end)
  end
  pcall(function() frame.waZ = { layer = layer, offset = offset } end)
  local strata, base = place(z)
  local level = base + offset
  zSet(frame, strata, level)
  zChildren(frame, strata, level)
  return level
end

local function reapplyOwn()
  for _, f in ipairs(A.zFrames) do
    local ok, tag = pcall(function() return f.waZ end)
    if ok and type(tag) == "table" then A.ApplyZ(f, tag.layer, tag.offset) end
  end
end

local function reapplyAll()
  for _, id in ipairs(reg.order) do
    local i = reg.inst[id]
    if i and type(i.reapply) == "function" then pcall(i.reapply) end
  end
end

-- 이 애드온 묶음을 맨 위로. 이미 맨 위(또는 하나뿐)면 아무것도 안 한다. 반환: 순서가 바뀌었는가
function A.ZRaise()
  local o = reg.order
  if #o < 2 or o[#o] == A.ADDON then return false end
  local r = rankOf(A.ADDON)
  if not r then return false end
  table.remove(o, r)
  o[#o+1] = A.ADDON
  reapplyAll()
  return true
end

-- 창/패널이 열릴 때: 이 묶음을 맨 위로 올리고(바뀌면 모든 애드온이 다시 적용) 등록된 모든 프레임에 층을 다시 적용한다
-- (클라이언트가 level 을 바꿔 놓았어도 복구)
function A.ReapplyZ()
  if not A.ZRaise() then reapplyOwn() end
end

-- 등록: 나중에 로드된 애드온이 맨 위 묶음으로 시작한다. 둘 이상이 되면 이미 층을 받은 프레임도 새 방식으로 다시 놓는다.
if not rankOf(A.ADDON) then reg.order[#reg.order+1] = A.ADDON end
reg.inst[A.ADDON] = { reapply = reapplyOwn }
if #reg.order > 1 then reapplyAll() end
