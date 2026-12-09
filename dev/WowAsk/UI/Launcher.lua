-- WowAsk UI/Launcher: 실행 아이콘. 공용 도구(call, makeFrame, 색 표 등)는 UI/Kit.lua 가 A.ui.kit 으로 내놓는다.
local _, A = ...
local U = A.ui
local K = U.kit
local L = A.L
local call, makeText, makeFrame, backdrop, FONT, C = K.call, K.makeText, K.makeFrame, K.backdrop, K.FONT, K.C

---------------------------------------------------------------------------
-- 실행 아이콘 (계약 11.2: 좌측 기본, 36x36 이상, 툴팁, 위치 저장 pos2, 옛 위치는 한 번만 이전)
---------------------------------------------------------------------------
A.LAUNCHER_DEFAULT = { point = "LEFT", relPoint = "LEFT", x = 12, y = 120 }
A.LAUNCHER_MAX_JUMP = 150   -- 누른 지점에서 OnDragStart 시점의 커서까지 허용 거리(원시 px). 넘으면 합성 입력으로 보고 드래그를 시작하지 않는다

function A.BuildLauncher()
  if U.launcher then return U.launcher end
  local parent = A.G("UIParent")
  local b = makeFrame("Button", A.GName("Launcher"), parent, { "BackdropTemplate" }, "launcher")
  if not b then return nil end
  U.launcher = b
  call(b, "SetSize", 40, 40)
  -- 아이콘 텍스처가 곧 버튼 모양. 텍스처를 못 읽으면(파일 목록 캐시 등) 글자 WA 와 테두리로 폴백
  local t = makeText(b, FONT, "launcherText")
  call(t, "SetPoint", "CENTER", b, "CENTER", 0, 0)
  call(t, "SetText", "WA")
  b.waLabel = t
  local oki, icon = call(b, "CreateTexture", nil, "ARTWORK")
  if oki and icon then
    call(icon, "SetAllPoints", b)
    local okt, res = call(icon, "SetTexture", A.BRAND_ICON)
    if okt and res ~= false then call(t, "SetText", "") else backdrop(b, "launcherBg", "border"); call(icon, "Hide") end
    b.waIcon = icon
  else
    backdrop(b, "launcherBg", "border")
  end
  if type(A.DragBegin) ~= "function" then call(b, "SetClampedToScreen", true) end   -- Drag.lua 가 있으면 화면 보정은 직접(A.EnsureOnScreen)
  call(b, "SetMovable", true)
  call(b, "EnableMouse", true)
  call(b, "RegisterForDrag", "LeftButton")
  -- 이동도 창과 같은 커서 델타 헬퍼(UI/Drag.lua). 클릭(OnClick)과 구분되도록 시작은 엔진 OnDragStart 로 하되 기준 커서는 누른 시점의 좌표를 쓴다.
  -- 이동은 실제로 움직였을 때만(changed) pos2 를 저장한다: 취소·문턱 미달이면 저장된 위치를 다시 쓰지 않는다.
  -- 헬퍼가 시작하지 못하면(커서/스케일을 읽을 수 없음) 엔진 StartMoving 으로 폴백한다.
  -- 합성 클릭(눌렀다 뗌이 한 번에 오고 포인터가 그 순간 튐)에서 아이콘이 포인터에 붙은 채 남지 않게 하는 방어 [가설, 게임 내 확인 전]:
  --   누름 표식(U.launcherHeld): OnMouseDown=true, OnMouseUp/OnClick/OnDragStop=false. 뗌이 이미 보인 뒤 늦게 온 OnDragStart 는 무시한다.
  --   눌린 지점에서 LAUNCHER_MAX_JUMP 보다 멀리 커서가 이미 가 있으면(포인터가 튐) OnDragStart 를 무시한다. 시작 문턱(4px)은 Drag.lua.
  --   OnMouseUp 은 드래그를 끝낸다(정상 뗌). OnClick 이 왔는데 아직 움직임이 시작되지 않은 드래그는 취소한다 (클릭은 이동이 아니다).
  local function endOwnDrag(self, cancel)
    if U.drag and U.drag.f == self and type(A.DragEnd) == "function" then A.DragEnd(cancel) return true end
    return false
  end
  call(b, "SetScript", "OnMouseDown", function(self)
    A.ZRaise()
    endOwnDrag(self, true)   -- 앞 드래그가 남아 있다면(뗌을 놓침) 먼저 취소하고 복원
    local ok, x, y = A.CallG("GetCursorPosition")
    U.launcherPress = (ok and type(x) == "number" and type(y) == "number") and { x = x, y = y } or nil
    U.launcherHeld = true
  end)
  call(b, "SetScript", "OnMouseUp", function(self)
    U.launcherHeld, U.launcherPress = false, nil
    endOwnDrag(self, false)
  end)
  call(b, "SetScript", "OnDragStart", function(self)
    if U.launcherHeld == false then return end   -- 이미 뗌을 봤다: 늦게 온 드래그 시작 (합성 클릭 순서)
    if U.engineLauncher then call(self, "StopMovingOrSizing"); U.engineLauncher = nil end
    local helper = type(A.DragBegin) == "function"   -- Drag.lua 는 새 TOC 파일: /reload 만 한 경우엔 없다
    if helper and U.launcherPress and type(A.CursorDist) == "function" then
      local ok, x, y = A.CallG("GetCursorPosition")
      local dist = ok and A.CursorDist(U.launcherPress.x, U.launcherPress.y, x, y)
      if dist and dist > A.LAUNCHER_MAX_JUMP then return end   -- 포인터가 튄 합성 입력: 드래그로 보지 않는다
    end
    if not (helper and A.DragBegin(self, "move", function(_, changed) if changed then A.SaveLauncherPos() end end, true, U.launcherPress, "launcher")) then
      U.engineLauncher = true
      call(self, "SetClampedToScreen", true)
      call(self, "StartMoving")
      if helper then A.DragDebugNote(L("launcher 폴백(StartMoving)"), self) end
    end
  end)
  call(b, "SetScript", "OnDragStop", function(self)
    U.launcherHeld, U.launcherPress = false, nil
    if U.drag and U.drag.f == self and type(A.DragEnd) == "function" then A.DragEnd()
    else
      call(self, "StopMovingOrSizing")
      U.engineLauncher = nil
      A.SaveLauncherPos()
    end
  end)
  call(b, "RegisterForClicks", "LeftButtonUp", "RightButtonUp")
  -- 왼쪽: 창 열기/닫기 (고스트 중에는 고스트 해제), 오른쪽: 고스트 토글
  call(b, "SetScript", "OnClick", function(self, button)
    U.launcherHeld, U.launcherPress = false, nil
    if U.drag and U.drag.f == self and not U.drag.active then endOwnDrag(self, true) end   -- 움직임 없이 클릭이 끝난 드래그는 취소
    if button == "RightButton" then A.ToggleGhost()
    elseif U.ghost then A.SetGhost(false)
    else A.Toggle() end
  end)
  call(b, "SetScript", "OnEnter", function(self)
    local tt = A.G("GameTooltip")
    if tt then
      call(tt, "SetOwner", self, "ANCHOR_RIGHT")
      call(tt, "SetText", L("와스크 Wow Ask (/wask)") .. A.NAME_TAG)
      call(tt, "AddLine", U.ghost and L("클릭: 투명 모드 해제") or L("오른쪽 클릭: 투명 모드 (반투명, 클릭 통과)"), 0.5, 0.8, 1)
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

