-- WowAsk UI/Drag: 창/아이콘 이동과 크기조절을 엔진 StartMoving/StartSizing 없이 직접 한다 (커서 델타 방식), `/wask dragdebug` 진단.
-- 시작 때 커서(GetCursorPosition 원시)와 프레임의 BOTTOMLEFT(이동) 또는 TOPLEFT(크기조절) 고정점·크기를 기록하고, OnUpdate 마다
-- (현재 커서 - 시작 커서) / 프레임 유효 스케일 = 프레임 좌표 단위 델타만큼 SetPoint/SetSize 한다. 엔진의 커서 오프셋 환산을 쓰지 않으므로
-- UI 스케일(0.70 등)·앵커 종류·클램프와 무관하게 커서와 창이 1:1 로 움직인다.
-- 종료: OnMouseUp, OnDragStop, 창 숨김, 그리고 OnUpdate 에서 왼쪽 버튼이 눌려 있지 않으면(IsMouseButtonDown) 즉시 (플래그 고착 방지).
-- 합성 클릭(눌렀다 뗌이 한 번에 오고 포인터가 그 순간 튐)에서 '아이콘이 포인터에 붙은 채 남는' 것을 막는 보강 [가설, docs/11]:
--   (1) 눌린 지점에서 DRAG_THRESHOLD(4px, 원시 커서) 이상 움직이기 전에는 프레임을 움직이지 않는다 (단순 클릭은 이동·저장 없음).
--   (2) 움직임이 시작되기 전에 끝나는 드래그는 취소(원래 위치 복원)다. 움직인 뒤 버튼이 떼어진 것이 관측되면 정상 종료(저장).
--   (3) 드래그 중 전역 마우스 이벤트(GLOBAL_MOUSE_DOWN/UP, 클라이언트가 지원할 때만): 다른 곳의 새 왼쪽 누름이 오면 취소·복원, 뗌이 오면 종료.
-- 모든 호출은 call(pcall) 로 격리한다. 커서/스케일/사각형을 읽지 못하면 A.DragBegin 이 false 를 돌려주고 호출부가 엔진 폴백을 쓴다.
local _, A = ...
local U = A.ui
local K = U.kit
local L = A.L
local call, num = K.call, K.num

local SAMPLES, SAMPLE_DT = 5, 0.1   -- dragdebug: 드래그 한 번당 OnUpdate 샘플 수와 간격(초)
local DRAG_THRESHOLD = 4              -- 이 거리(원시 커서 px)만큼 움직여야 프레임이 따라 움직인다
A.DRAG_THRESHOLD = DRAG_THRESHOLD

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

-- 두 원시 커서 점 사이 거리(px). 점이 없으면 nil
function A.CursorDist(x0, y0, x1, y1)
  if type(x0) ~= "number" or type(y0) ~= "number" or type(x1) ~= "number" or type(y1) ~= "number" then return nil end
  local dx, dy = x1 - x0, y1 - y0
  return math.sqrt(dx * dx + dy * dy)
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
  local okc, cl = call(f, "IsClampedToScreen")
  A.Print(string.format("dragdebug [%s] cursor=%s,%s uiEff=%s fEff=%s fScale=%s left=%s bottom=%s w=%s h=%s pt1=%s%s ui=%sx%s%s",
    tag, fmt(cx), fmt(cy), fmt(num(call(p, "GetEffectiveScale")), 3), fmt(num(call(f, "GetEffectiveScale")), 3), fmt(num(call(f, "GetScale")), 3),
    fmt(l), fmt(b), fmt(w), fmt(h), pts, (okc and type(cl) == "boolean") and (" clamped=" .. tostring(cl)) or "",
    fmt(num(call(p, "GetWidth")), 0), fmt(num(call(p, "GetHeight")), 0), extra and (" " .. extra) or ""))
end

-- 프레임 이름 (이름 없으면 종류<부모 체인 최대 3단계의 첫 이름). 개인정보 없음: 프레임 이름·종류만
local function frameDesc(fr)
  if type(fr) ~= "table" then return "none" end
  local okn, name = call(fr, "GetName")
  if okn and type(name) == "string" and name ~= "" then return name end
  local okt, typ = call(fr, "GetObjectType")
  local cur = fr
  for _ = 1, 3 do
    local okp, par = call(cur, "GetParent")
    if not (okp and type(par) == "table") then break end
    local ok2, n2 = call(par, "GetName")
    if ok2 and type(n2) == "string" and n2 ~= "" then return (okt and tostring(typ) or "?") .. "<" .. n2 end
    cur = par
  end
  return okt and tostring(typ) or "anon"
end

-- 지금 마우스를 받는 프레임 (GetMouseFoci 목록 중 위쪽 2개, 없으면 GetMouseFocus)
local function mouseFocus()
  local g = A.G("GetMouseFoci")
  if type(g) == "function" then
    local ok, list = pcall(function() return { g() } end)
    if ok and type(list) == "table" then
      -- 클라이언트에 따라 프레임 여러 개를 돌려주거나 프레임 목록 표 하나를 돌려준다: 첫 값이 프레임(GetName 있음)이 아니면 목록으로 본다
      if type(list[1]) == "table" then
        local okg, gn = pcall(function() return list[1].GetName end)
        if okg and gn == nil then list = list[1] end
      end
      local out = {}
      for i = 1, math.min(2, #list) do out[#out + 1] = frameDesc(list[i]) end
      return #out > 0 and table.concat(out, ",") or "none"
    end
  end
  local ok, fr = A.CallG("GetMouseFocus")
  if ok then return frameDesc(fr) end
  return nil
end

-- 시작 줄 보강: 환경 값 (API 없으면 생략)
local function envExtra()
  local t = {}
  local okc, ci, cj, ck, cl = call(A.ui.frame, "GetClampRectInsets")
  if okc and type(ci) == "number" then t[#t + 1] = "clampInsets=" .. fmt(ci) .. "," .. fmt(cj) .. "," .. fmt(ck) .. "," .. fmt(cl) end
  local okp, pw, ph = A.CallG("GetPhysicalScreenSize")
  if okp and type(pw) == "number" then t[#t + 1] = "physical=" .. fmt(pw, 0) .. "x" .. fmt(ph, 0) end
  local okv, v = A.CallG("GetCVar", "uiScale")
  if okv and v ~= nil then t[#t + 1] = "uiScaleCVar=" .. tostring(v) end
  local okw, sw = A.CallG("GetScreenWidth")
  local okh, sh = A.CallG("GetScreenHeight")
  if okw and okh and type(sw) == "number" and type(sh) == "number" then t[#t + 1] = "screen=" .. fmt(sw, 0) .. "x" .. fmt(sh, 0) end
  return table.concat(t, " ")
end

-- 엔진 폴백 등 다른 경로가 같은 형식으로 남길 때 (꺼져 있으면 아무것도 안 한다)
function A.DragDebugNote(tag, f, extra)
  if U.dragDebug and f then debugLine(tag, f, extra) end
end

-- 마우스 눌림 프로브: dragdebug 가 켜진 동안 와스크 드래그와 무관하게 왼쪽 버튼 상승 엣지마다 누가 마우스를 받았는지 한 줄 남긴다.
-- (시작 줄이 안 나오는 경우에도 원인 구분용.) OnUpdate 는 켜져 있을 때만 걸고 끄면 지운다.
local function probeTick()
  local down = leftDown()
  if down == true and not U.probeDown then
    local f = A.ui.frame
    local cx, cy = cursor()
    local l, b, _, w, h = rect(f)
    local fe = effScale(f)
    local inWin = "?"
    if cx and cy and fe and l and b and w and h then
      local x, y = cx / fe, cy / fe
      inWin = tostring(x >= l and x <= l + w and y >= b and y <= b + h)
    end
    local fo = mouseFocus()
    A.Print(string.format("dragdebug [" .. L("클릭") .. "] focus=%s cursor=%s,%s win=%s,%s,%s,%s inWin=%s", fo or "?", fmt(cx), fmt(cy), fmt(l), fmt(b), fmt(w), fmt(h), inWin))
  end
  U.probeDown = (down == true)
end

local function probeSet(on)
  if on then
    if U.dragProbe == nil then U.dragProbe = K.makeFrame("Frame", nil, nil, {}) or false end
    U.probeDown = leftDown() == true
    call(U.dragProbe, "SetScript", "OnUpdate", function()
      local ok, err = pcall(probeTick)
      if not ok then A.ReportError(err); call(U.dragProbe, "SetScript", "OnUpdate", nil) end
    end)
  else
    call(U.dragProbe, "SetScript", "OnUpdate", nil)
  end
end

function A.DragDebugSet(on)
  U.dragDebug = on and true or false
  probeSet(U.dragDebug)
  A.Print(U.dragDebug and L("dragdebug 켬: 창을 옮기거나 크기를 바꾼 뒤 채팅창의 dragdebug 줄을 복사해 알려주세요 (/wask dragdebug off 로 끄기)")
    or L("dragdebug 끔"))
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
-- start = { x, y } 를 주면 그 원시 커서 좌표를 기준으로 한다 (눌렀을 때의 좌표). who = 시작한 핸들러 이름(dragdebug 용: bar/f/grip/launcher).
-- bounds (크기조절 전용, 선택) = { minW, minH, maxW, maxH, apply(w, h) }: 메인 창이 아닌 프레임(답변 팝업)이 자기 최소·최대 크기와 크기 적용 함수를 쓴다.
--   없으면 메인 창 규칙(A.ClampSize, A.MIN_W/MIN_H, SetSize + A.OnResized)이다. apply 는 SetSize 대신 불리고(취소 때는 시작 크기로), 크기 반영은 apply 가 맡는다.
function A.DragBegin(f, mode, onEnd, soft, start, who, bounds)
  if not f then return false end
  A.ZRaise()   -- 끌기·크기 조절을 시작한 창의 애드온 묶음을 위로 (순서가 안 바뀌면 아무 일도 없다)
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
              onEnd = onEnd, x = l, y = b, n = 0, t = 0, changed = false, bounds = (mode == "size") and bounds or nil }
  if mode == "size" then D.x, D.y = w, h end   -- 크기조절에서 x,y 는 마지막으로 적용한 너비,높이
  U.drag = D
  if U.dragDebug then debugLine(L("%s 시작", mode), f, "by=" .. tostring(who or "?") .. " start=" .. fmt(cx) .. "," .. fmt(cy) .. " " .. envExtra()) end   -- 앵커 절대화 전의 원래 앵커(pt1)를 보이기 위해 먼저
  -- 시작 앵커를 절대 좌표로 고정: 이동은 BOTTOMLEFT, 크기조절은 TOPLEFT (반대편 모서리가 움직이지 않는다)
  call(f, "ClearAllPoints")
  if mode == "size" then call(f, "SetPoint", "TOPLEFT", up, "BOTTOMLEFT", l, t) else place(D, l, b) end
  call(f, "SetClampedToScreen", false)   -- 화면 경계는 우리가 같은 규칙(A.ClampPos)으로 보정한다. 엔진 클램프는 끝난 뒤에도 켜지 않는다 (앵커와 어긋나 끼어들 수 있음)
  call(d, "SetScript", "OnUpdate", A.DragTick)
  D.ev = A.DragWatchEvents(d, true)
  return true
end

local function tick(elapsed)
  local D = U.drag
  if not D then
    call(U.dragDriver, "SetScript", "OnUpdate", nil)
    return
  end
  D.ticks = (D.ticks or 0) + 1
  if leftDown() == false then A.DragEnd(); return end   -- 마우스 업을 놓쳤을 때 (움직임이 시작되기 전이면 DragEnd 가 취소로 처리)
  local cx, cy = cursor()
  if not cx then return end
  if not D.active then   -- 문턱 전에는 움직이지 않는다: 단순 클릭/합성 클릭이 위치를 바꾸지 못하게
    local dist = A.CursorDist(D.cx0, D.cy0, cx, cy)
    if not dist or dist < DRAG_THRESHOLD then return end
    D.active = true
  end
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
    local bd = D.bounds
    local w, h
    if bd then
      w = math.floor(math.max(bd.minW, math.min(bd.maxW, D.w0 + dx)) + 0.5)
      h = math.floor(math.max(bd.minH, math.min(bd.maxH, D.h0 - dy)) + 0.5)
    else
      w, h = A.ClampSize(D.w0 + dx, D.h0 - dy)
    end
    if D.sw and D.sh then   -- 화면 밖으로 커지지 않게 (오른쪽 끝, 아래쪽 끝). 최소 크기가 우선
      w = math.max(bd and bd.minW or A.MIN_W, math.min(w, math.floor(D.sw - D.left0)))
      h = math.max(bd and bd.minH or A.MIN_H, math.min(h, math.floor(D.top0)))
    end
    tx, ty = w, h
    if w ~= D.x or h ~= D.y then
      D.x, D.y, D.changed = w, h, true
      if bd then bd.apply(w, h)
      else
        call(f, "SetSize", w, h)
        A.OnResized()
      end
    end
  end
  if U.dragDebug and D.n < SAMPLES then
    D.t = D.t + (elapsed or 0)
    if D.t >= SAMPLE_DT * (D.n + 1) then
      D.n = D.n + 1
      local ax, ay
      if D.mode == "move" then ax, ay = num(call(f, "GetLeft")), num(call(f, "GetBottom"))
      else ax, ay = num(call(f, "GetWidth")), num(call(f, "GetHeight")) end
      local delta = (ax and ay) and (" delta=" .. fmt(ax - tx) .. "," .. fmt(ay - ty)) or ""
      local fo = mouseFocus()
      debugLine(D.mode .. " #" .. D.n, f, string.format("d=%s,%s target=%s,%s%s%s", fmt(dx), fmt(dy), fmt(tx), fmt(ty), delta, fo and (" focus=" .. fo) or ""))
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

-- 전역 마우스 이벤트 구독 (드래그 중에만). 클라이언트에 이 이벤트가 없으면 조용히 건너뛴다 [미검증: 게임 내 확인 전]. 반환: 구독했는가
function A.DragWatchEvents(d, on)
  if not d then return false end
  local okd = false
  if on then
    local ok1 = call(d, "RegisterEvent", "GLOBAL_MOUSE_DOWN")
    local ok2 = call(d, "RegisterEvent", "GLOBAL_MOUSE_UP")
    okd = ok1 and ok2 and true or false
    if okd then
      call(d, "SetScript", "OnEvent", function(_, event, button) A.DragOnGlobalMouse(event, button) end)
    else   -- 한쪽만 등록됐으면 남기지 않는다 (DOWN 만 남으면 끝난 뒤에도 구독이 새고, UP 이 없으면 짝이 안 맞는다)
      call(d, "UnregisterEvent", "GLOBAL_MOUSE_DOWN")
      call(d, "UnregisterEvent", "GLOBAL_MOUSE_UP")
    end
  else
    call(d, "UnregisterEvent", "GLOBAL_MOUSE_DOWN")
    call(d, "UnregisterEvent", "GLOBAL_MOUSE_UP")
    call(d, "SetScript", "OnEvent", nil)
  end
  return okd
end

-- 전역 마우스 이벤트 처리. 시작 직후(첫 OnUpdate 전)의 이벤트는 드래그를 시작시킨 바로 그 누름의 것일 수 있어 무시한다.
function A.DragOnGlobalMouse(event, button)
  local D = U.drag
  if not D or (D.ticks or 0) < 1 then return end
  if button ~= nil and button ~= "LeftButton" then return end
  if event == "GLOBAL_MOUSE_DOWN" then A.DragEnd(true)   -- 드래그 중 새 왼쪽 누름 = 앞 누름의 뗌을 놓쳤다: 취소하고 복원
  elseif event == "GLOBAL_MOUSE_UP" then A.DragEnd() end
end

-- 종료 (이미 끝났으면 무시). 크기조절은 TOPLEFT 고정 앵커를 BOTTOMLEFT 로 되돌려 저장 형식을 하나로 유지한다.
-- cancel = true 이면 이미 움직인 위치/크기를 원래대로 복원한다. 문턱 미달로 움직임이 시작되지 않았다면 복원할 것이 없다(위치 불변).
function A.DragEnd(cancel)
  local D = U.drag
  if not D then return end
  U.drag, U.dragging = nil, false
  call(U.dragDriver, "SetScript", "OnUpdate", nil)
  A.DragWatchEvents(U.dragDriver, false)   -- 구독 여부와 무관하게 항상 해제 (해제는 안전)
  local f = D.f
  if cancel == true and D.changed then   -- 취소: 이미 움직인 만큼 되돌린다
    if D.mode == "size" then
      if D.bounds then D.bounds.apply(D.w0, D.h0) else call(f, "SetSize", D.w0, D.h0); A.OnResized() end
    else place(D, D.left0, D.bottom0) end
    D.x, D.y, D.changed = (D.mode == "size") and D.w0 or D.left0, (D.mode == "size") and D.h0 or D.bottom0, false
  end
  -- 저장 좌표는 마지막으로 직접 적용한 값 (엔진이 덮어썼는지는 dragdebug 의 delta 로 본다). 엔진 SetClampedToScreen 은 되돌리지 않는다.
  local l, b = D.x, D.y
  if D.mode == "size" then
    l, b = D.left0, D.top0 - (num(call(f, "GetHeight")) or D.h0)
    call(f, "ClearAllPoints")
    call(f, "SetPoint", "BOTTOMLEFT", A.G("UIParent"), "BOTTOMLEFT", l, b)
  end
  if not (l and b) then l, b = num(call(f, "GetLeft")), num(call(f, "GetBottom")) end   -- nil 일 때만 재조회
  if U.dragDebug then debugLine(L("%s 끝", D.mode), f, "changed=" .. tostring(D.changed)) end
  if D.onEnd then
    local ok, err = pcall(D.onEnd, f, D.changed, l, b)
    if not ok then A.ReportError(err) end
  end
end

-- 엔진 클램프를 쓰지 않으므로 창/아이콘을 보일 때·만들 때 현재 화면 밖이면 안으로 옮긴다 (해상도/UI 스케일이 바뀐 뒤). 드래그 중에는 건드리지 않는다.
function A.EnsureOnScreen(f)
  if not f or U.drag then return end
  local l, b, _, w, h = rect(f)
  local sw, sh = A.ScreenSize(f)
  if not (l and b and w and h and sw and sh) then return end
  local x, y = A.ClampPos(l, b, w, h, sw, sh)
  if x ~= l or y ~= b then
    call(f, "ClearAllPoints")
    call(f, "SetPoint", "BOTTOMLEFT", A.G("UIParent"), "BOTTOMLEFT", x, y)
  end
end
