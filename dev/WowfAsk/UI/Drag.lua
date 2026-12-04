-- WowfAsk UI/Drag: 창/아이콘 이동과 크기조절을 엔진 StartMoving/StartSizing 없이 직접 한다 (커서 델타 방식), `/wask dragdebug` 진단.
-- 시작 때 커서(GetCursorPosition 원시)와 프레임의 BOTTOMLEFT(이동) 또는 TOPLEFT(크기조절) 고정점·크기를 기록하고, OnUpdate 마다
-- (현재 커서 - 시작 커서) / 프레임 유효 스케일 = 프레임 좌표 단위 델타만큼 SetPoint/SetSize 한다. 엔진의 커서 오프셋 환산을 쓰지 않으므로
-- UI 스케일(0.70 등)·앵커 종류·클램프와 무관하게 커서와 창이 1:1 로 움직인다.
-- 종료: OnMouseUp, OnDragStop, 창 숨김, 그리고 OnUpdate 에서 왼쪽 버튼이 눌려 있지 않으면(IsMouseButtonDown) 즉시 (플래그 고착 방지).
-- 모든 호출은 call(pcall) 로 격리한다. 커서/스케일/사각형을 읽지 못하면 A.DragBegin 이 false 를 돌려주고 호출부가 엔진 폴백을 쓴다.
local A = WowfAsk
local U = A.ui
local K = U.kit
local call, num = K.call, K.num

local SAMPLES, SAMPLE_DT = 5, 0.1   -- dragdebug: 드래그 한 번당 OnUpdate 샘플 수와 간격(초)

---------------------------------------------------------------------------
-- 순수 계산 (테스트 대상)
---------------------------------------------------------------------------
-- 창 전체가 화면 안에 있도록 BOTTOMLEFT 좌표를 보정한다 (창이 화면보다 크면 한쪽 끝을 맞춘다). sw/sh 를 모르면 그대로.
function A.ClampPos(x, y, w, h, sw, sh)
  if type(sw) == "number" and type(w) == "number" then
    local lo, hi = math.min(0, sw - w), math.max(0, sw - w)
    x = math.max(lo, math.min(hi, x))
  end
  if type(sh) == "number" and type(h) == "number" then
    local lo, hi = math.min(0, sh - h), math.max(0, sh - h)
    y = math.max(lo, math.min(hi, y))
  end
  return x, y
end

---------------------------------------------------------------------------
-- 읽기 도우미
---------------------------------------------------------------------------
local function cursor()
  local ok, x, y = A.CallG("GetCursorPosition")
  if ok and type(x) == "number" and type(y) == "number" and x == x and y == y then return x, y end
  return nil
end

-- 프레임 자신의 유효 스케일 (GetLeft/SetPoint/SetSize 단위의 기준). 못 읽으면 UIParent 값, 그것도 못 읽으면 nil
local function effScale(f)
  local s = num(call(f, "GetEffectiveScale"))
  if not s or s <= 0 then s = num(call(A.G("UIParent"), "GetEffectiveScale")) end
  if s and s > 0 then return s end
  return nil
end

-- 왼쪽 버튼 상태: true/false, API 가 없으면 nil (그 경우 OnUpdate 자동 종료는 하지 않는다)
local function leftDown()
  local ok, v = A.CallG("IsMouseButtonDown", "LeftButton")
  if ok and type(v) == "boolean" then return v end
  return nil
end

-- 화면(UIParent) 크기를 f 의 좌표 단위로. 못 읽으면 nil
function A.ScreenSize(f)
  local p = A.G("UIParent")
  local pw, ph = num(call(p, "GetWidth")), num(call(p, "GetHeight"))
  local ps, fs = num(call(p, "GetEffectiveScale")), f and effScale(f)
  if not (pw and ph) then return nil end
  if ps and fs and ps > 0 and fs > 0 then return pw * ps / fs, ph * ps / fs end
  return pw, ph
end

local function rect(f)
  return num(call(f, "GetLeft")), num(call(f, "GetBottom")), num(call(f, "GetTop")), num(call(f, "GetWidth")), num(call(f, "GetHeight"))
end

---------------------------------------------------------------------------
-- dragdebug: 켜면 시작/종료와 OnUpdate 샘플에 한 줄씩 채팅창으로 (개인정보 없음). 꺼짐이 기본이고 저장하지 않는다.
---------------------------------------------------------------------------
local function fmt(v, d)
  if type(v) ~= "number" then return tostring(v) end
  return string.format("%." .. (d or 1) .. "f", v)
end

local function debugLine(tag, f, extra)
  local cx, cy = cursor()
  local p = A.G("UIParent")
  local l, b, _, w, h = rect(f)
  local okp, pt, _, rp, px, py = call(f, "GetPoint", 1)
  local pts = okp and (tostring(pt) .. "/" .. tostring(rp) .. " " .. fmt(px) .. "," .. fmt(py)) or "-"
  A.Print(string.format("dragdebug [%s] cursor=%s,%s uiEff=%s fEff=%s fScale=%s left=%s bottom=%s w=%s h=%s pt1=%s ui=%sx%s%s",
    tag, fmt(cx), fmt(cy), fmt(num(call(p, "GetEffectiveScale")), 3), fmt(num(call(f, "GetEffectiveScale")), 3), fmt(num(call(f, "GetScale")), 3),
    fmt(l), fmt(b), fmt(w), fmt(h), pts, fmt(num(call(p, "GetWidth")), 0), fmt(num(call(p, "GetHeight")), 0),
    extra and (" " .. extra) or ""))
end

-- 엔진 폴백 등 다른 경로가 같은 형식으로 남길 때 (꺼져 있으면 아무것도 안 한다)
function A.DragDebugNote(tag, f, extra)
  if U.dragDebug and f then debugLine(tag, f, extra) end
end

function A.DragDebugSet(on)
  U.dragDebug = on and true or false
  A.Print(U.dragDebug and "dragdebug 켬: 창을 옮기거나 크기를 바꾼 뒤 채팅창의 dragdebug 줄을 복사해 알려주세요 (/wask dragdebug off 로 끄기)"
    or "dragdebug 끔")
  return U.dragDebug
end

function A.DragDebugSlash(arg)
  arg = A.Trim(tostring(arg or ""))
  if arg == "on" then return A.DragDebugSet(true) end
  if arg == "off" then return A.DragDebugSet(false) end
  return A.DragDebugSet(not U.dragDebug)
end

---------------------------------------------------------------------------
-- 드래그 본체
---------------------------------------------------------------------------
local function driver()
  if U.dragDriver == nil then
    -- 부모 없는 보조 프레임: 창이 숨겨져도(UIParent 숨김 포함) 업데이트가 돈다. OnUpdate 는 드래그 중에만 건다.
    U.dragDriver = K.makeFrame("Frame", nil, nil, {}) or false
  end
  return U.dragDriver or nil
end

local function place(D, x, y)
  call(D.f, "SetPoint", "BOTTOMLEFT", A.G("UIParent"), "BOTTOMLEFT", x, y)
end

-- 시작. mode = "move" | "size". onEnd(f, changed, left, bottom) 는 종료 때 한 번. soft = true 이면 이미 같은 드래그가 진행 중일 때
-- 다시 시작하지 않고 그대로 둔다 (OnMouseDown 으로 시작한 뒤 엔진의 OnDragStart 가 늦게 오는 경우). 반환: 직접 구현으로 시작했는가
-- start = { x, y } 를 주면 그 원시 커서 좌표를 기준으로 한다 (눌렀을 때의 좌표).
function A.DragBegin(f, mode, onEnd, soft, start)
  if not f then return false end
  local old = U.drag
  if old then
    if soft and old.f == f and old.mode == mode and leftDown() ~= false then return true end
    A.DragEnd()   -- 남은 드래그를 먼저 정상 종료 (저장 포함): 이전 종료 이벤트가 오지 않아도 고착되지 않는다
  end
  local d = driver()
  local cx, cy = cursor()
  if start and type(start.x) == "number" and type(start.y) == "number" then cx, cy = start.x, start.y end
  local fe = effScale(f)
  local l, b, t, w, h = rect(f)
  local up = A.G("UIParent")
  if not (d and cx and cy and fe and l and b and w and h and up) then return false end
  if mode == "size" and not t then t = b + h end
  local sw, sh = A.ScreenSize(f)
  local D = { f = f, mode = mode, cx0 = cx, cy0 = cy, fe = fe, left0 = l, bottom0 = b, top0 = t, w0 = w, h0 = h, sw = sw, sh = sh,
              onEnd = onEnd, x = l, y = b, n = 0, t = 0, changed = false }
  if mode == "size" then D.x, D.y = w, h end   -- 크기조절에서 x,y 는 마지막으로 적용한 너비,높이
  U.drag = D
  if U.dragDebug then debugLine(mode .. " 시작", f, "start=" .. fmt(cx) .. "," .. fmt(cy)) end   -- 앵커 절대화 전의 원래 앵커(pt1)를 보이기 위해 먼저
  -- 시작 앵커를 절대 좌표로 고정: 이동은 BOTTOMLEFT, 크기조절은 TOPLEFT (반대편 모서리가 움직이지 않는다)
  call(f, "ClearAllPoints")
  if mode == "size" then call(f, "SetPoint", "TOPLEFT", up, "BOTTOMLEFT", l, t) else place(D, l, b) end
  call(f, "SetClampedToScreen", false)   -- 드래그 중 화면 경계는 우리가 같은 규칙으로 보정한다 (엔진 클램프가 앵커와 어긋나 끼어들지 않게)
  call(d, "SetScript", "OnUpdate", A.DragTick)
  return true
end

local function tick(elapsed)
  local D = U.drag
  if not D then
    call(U.dragDriver, "SetScript", "OnUpdate", nil)
    return
  end
  if leftDown() == false then A.DragEnd(); return end   -- 마우스 업을 놓쳤을 때
  local cx, cy = cursor()
  if not cx then return end
  local dx, dy = (cx - D.cx0) / D.fe, (cy - D.cy0) / D.fe
  local f = D.f
  local tx, ty
  if D.mode == "move" then
    tx, ty = A.ClampPos(D.left0 + dx, D.bottom0 + dy, D.w0, D.h0, D.sw, D.sh)
    if tx ~= D.x or ty ~= D.y then
      place(D, tx, ty)
      D.x, D.y, D.changed = tx, ty, true
    end
  else
    local w, h = A.ClampSize(D.w0 + dx, D.h0 - dy)
    if D.sw and D.sh then   -- 화면 밖으로 커지지 않게 (오른쪽 끝, 아래쪽 끝). 최소 크기가 우선
      w = math.max(A.MIN_W, math.min(w, math.floor(D.sw - D.left0)))
      h = math.max(A.MIN_H, math.min(h, math.floor(D.top0)))
    end
    tx, ty = w, h
    if w ~= D.x or h ~= D.y then
      call(f, "SetSize", w, h)
      D.x, D.y, D.changed = w, h, true
      A.OnResized()
    end
  end
  if U.dragDebug and D.n < SAMPLES then
    D.t = D.t + (elapsed or 0)
    if D.t >= SAMPLE_DT * (D.n + 1) then
      D.n = D.n + 1
      debugLine(D.mode .. " #" .. D.n, f, string.format("d=%s,%s target=%s,%s", fmt(dx), fmt(dy), fmt(tx), fmt(ty)))
    end
  end
end

-- OnUpdate 본체. 에러가 나면 매 프레임 반복되지 않게 보고하고 드래그를 끝낸다.
function A.DragTick(_, elapsed)
  local ok, err = pcall(tick, elapsed)
  if not ok then
    A.ReportError(err)
    pcall(A.DragEnd)
  end
end

-- 종료 (이미 끝났으면 무시). 크기조절은 TOPLEFT 고정 앵커를 BOTTOMLEFT 로 되돌려 저장 형식을 하나로 유지한다.
function A.DragEnd()
  local D = U.drag
  if not D then return end
  U.drag, U.dragging = nil, false
  call(U.dragDriver, "SetScript", "OnUpdate", nil)
  local f = D.f
  if D.mode == "size" then
    call(f, "ClearAllPoints")
    call(f, "SetPoint", "BOTTOMLEFT", A.G("UIParent"), "BOTTOMLEFT", D.left0, D.top0 - (num(call(f, "GetHeight")) or D.h0))
  end
  call(f, "SetClampedToScreen", true)
  local l, b = num(call(f, "GetLeft")), num(call(f, "GetBottom"))
  if not (l and b) then   -- 재조회 실패 시 마지막으로 적용한 좌표로 대체
    if D.mode == "size" then l, b = D.left0, D.top0 - (num(call(f, "GetHeight")) or D.h0) else l, b = D.x, D.y end
  end
  if U.dragDebug then debugLine(D.mode .. " 끝", f, "changed=" .. tostring(D.changed)) end
  if D.onEnd then
    local ok, err = pcall(D.onEnd, f, D.changed, l, b)
    if not ok then A.ReportError(err) end
  end
end

function A.DragActive() return U.drag ~= nil end
