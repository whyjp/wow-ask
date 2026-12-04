-- WowfAsk UI/Launcher: 실행 아이콘. 공용 도구(call, makeFrame, 색 표 등)는 UI/Kit.lua 가 A.ui.kit 으로 내놓는다.
local A = WowfAsk
local U = A.ui
local K = U.kit
local call, makeText, makeFrame, backdrop, FONT, C = K.call, K.makeText, K.makeFrame, K.backdrop, K.FONT, K.C

---------------------------------------------------------------------------
-- 실행 아이콘 (계약 11.2: 좌측 기본, 36x36 이상, 툴팁, 위치 저장 pos2, 옛 위치는 한 번만 이전)
---------------------------------------------------------------------------
A.LAUNCHER_DEFAULT = { point = "LEFT", relPoint = "LEFT", x = 12, y = 120 }

function A.BuildLauncher()
  if U.launcher then return U.launcher end
  local parent = A.G("UIParent")
  local b = makeFrame("Button", "WowfAskLauncher", parent, { "BackdropTemplate" }, "launcher")
  if not b then return nil end
  U.launcher = b
  call(b, "SetSize", 40, 40)
  -- 아이콘 텍스처가 곧 버튼 모양. 텍스처를 못 읽으면(파일 목록 캐시 등) 글자 WA 와 테두리로 폴백
  local t = makeText(b, FONT, { 1, 0.85, 0.4 })
  call(t, "SetPoint", "CENTER", b, "CENTER", 0, 0)
  call(t, "SetText", "WA")
  b.waLabel = t
  local oki, icon = call(b, "CreateTexture", nil, "ARTWORK")
  if oki and icon then
    call(icon, "SetAllPoints", b)
    local okt, res = call(icon, "SetTexture", A.BRAND_ICON)
    if okt and res ~= false then call(t, "SetText", "") else backdrop(b, { 0.12, 0.1, 0.05, 0.95 }, C.border); call(icon, "Hide") end
    b.waIcon = icon
  else
    backdrop(b, { 0.12, 0.1, 0.05, 0.95 }, C.border)
  end
  if type(A.DragBegin) ~= "function" then call(b, "SetClampedToScreen", true) end   -- Drag.lua 가 있으면 화면 보정은 직접(A.EnsureOnScreen)
  call(b, "SetMovable", true)
  call(b, "EnableMouse", true)
  call(b, "RegisterForDrag", "LeftButton")
  -- 이동도 창과 같은 커서 델타 헬퍼(UI/Drag.lua). 클릭(OnClick)과 구분되도록 시작은 엔진 OnDragStart 로 하되 기준 커서는 누른 시점의 좌표를 쓴다.
  -- 헬퍼가 시작하지 못하면(커서/스케일을 읽을 수 없음) 예전 StartMoving 으로 폴백한다.
  call(b, "SetScript", "OnMouseDown", function()
    local ok, x, y = A.CallG("GetCursorPosition")
    U.launcherPress = (ok and type(x) == "number" and type(y) == "number") and { x = x, y = y } or nil
  end)
  call(b, "SetScript", "OnDragStart", function(self)
    if U.engineLauncher then call(self, "StopMovingOrSizing"); U.engineLauncher = nil end
    local helper = type(A.DragBegin) == "function"   -- Drag.lua 는 새 TOC 파일: /reload 만 한 경우엔 없다
    if not (helper and A.DragBegin(self, "move", function() A.SaveLauncherPos() end, true, U.launcherPress, "launcher")) then
      U.engineLauncher = true
      call(self, "SetClampedToScreen", true)
      call(self, "StartMoving")
      if helper then A.DragDebugNote("launcher 폴백(StartMoving)", self) end
    end
  end)
  call(b, "SetScript", "OnDragStop", function(self)
    if U.drag and U.drag.f == self and type(A.DragEnd) == "function" then A.DragEnd()
    else
      call(self, "StopMovingOrSizing")
      U.engineLauncher = nil
      A.SaveLauncherPos()
    end
  end)
  call(b, "RegisterForClicks", "LeftButtonUp", "RightButtonUp")
  -- 왼쪽: 창 열기/닫기 (고스트 중에는 고스트 해제), 오른쪽: 고스트 토글
  call(b, "SetScript", "OnClick", function(_, button)
    if button == "RightButton" then A.ToggleGhost()
    elseif U.ghost then A.SetGhost(false)
    else A.Toggle() end
  end)
  call(b, "SetScript", "OnEnter", function(self)
    local tt = A.G("GameTooltip")
    if tt then
      call(tt, "SetOwner", self, "ANCHOR_RIGHT")
      call(tt, "SetText", "와스크 Wow Ask (/wask)")
      call(tt, "AddLine", U.ghost and "클릭: 투명 모드 해제" or "오른쪽 클릭: 투명 모드 (반투명, 클릭 통과)", 0.5, 0.8, 1)
      call(tt, "Show")
    end
  end)
  call(b, "SetScript", "OnLeave", function() call(A.G("GameTooltip"), "Hide") end)
  A.PlaceLauncher()
  if type(A.EnsureOnScreen) == "function" then A.EnsureOnScreen(b) end
  call(b, "Show")
  return b
end

function A.LauncherPos()
  local db = A.DB()
  if type(db.pos2) ~= "table" then
    -- 옛 위치(우측, db.pos)는 한 번만 기본 위치로 이전
    if db.pos ~= nil then db.posMigrated = true end
    db.pos = nil
    local d = A.LAUNCHER_DEFAULT
    db.pos2 = { point = d.point, relPoint = d.relPoint, x = d.x, y = d.y }
  end
  return db.pos2
end

function A.PlaceLauncher()
  local b = U.launcher
  if not b then return end
  local parent = A.G("UIParent")
  local pos = A.LauncherPos()
  call(b, "ClearAllPoints")
  if type(pos.point) == "string" and type(pos.x) == "number" and type(pos.y) == "number" then
    call(b, "SetPoint", pos.point, parent, pos.relPoint or pos.point, pos.x, pos.y)
  else
    local d = A.LAUNCHER_DEFAULT
    call(b, "SetPoint", d.point, parent, d.relPoint, d.x, d.y)
  end
end

function A.SaveLauncherPos()
  local b = U.launcher
  if not b then return end
  local ok, point, _, relPoint, x, y = call(b, "GetPoint", 1)
  if ok and type(point) == "string" and type(x) == "number" and type(y) == "number" then
    A.DB().pos2 = { point = point, relPoint = relPoint or point, x = math.floor(x + 0.5), y = math.floor(y + 0.5) }
  end
end

