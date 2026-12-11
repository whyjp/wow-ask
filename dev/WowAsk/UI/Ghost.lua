-- WowAsk UI/Ghost: 투명 모드(읽기 전용). 공용 도구(call, makeFrame, 색 표 등)는 UI/Kit.lua 가 A.ui.kit 으로 내놓는다.
local _, A = ...
local U = A.ui
local K = U.kit
local L = A.L
local call, show, C = K.call, K.show, K.C

---------------------------------------------------------------------------
-- 고스트 모드(투명 모드): 이동하면서 글을 읽을 때 창을 반투명 + 마우스 통과로 둔다. 답변 팝업(UI/Popup.lua)도 아래 MouseThrough/MouseRestore/FadeFrame 와 같은 알파를 쓴다. 해제는 창 밖 수단만(/wfa ghost, 실행 아이콘).
-- 상태(U.ghost)는 저장하지 않는다: 로그인/리로드는 항상 해제 상태. 알파만 WowAskDB.ghostAlpha 에 저장(0.2~0.8).
---------------------------------------------------------------------------
A.GHOST_ALPHA_DEFAULT, A.GHOST_ALPHA_MIN, A.GHOST_ALPHA_MAX = 0.45, 0.2, 0.8

function A.ClampGhostAlpha(v)
  v = tonumber(v)
  if not v or v ~= v then return A.GHOST_ALPHA_DEFAULT end
  return math.max(A.GHOST_ALPHA_MIN, math.min(A.GHOST_ALPHA_MAX, v))
end

function A.GhostAlpha() return A.ClampGhostAlpha(A.DB().ghostAlpha) end

-- 마우스 통과(메인 창과 답변 팝업이 같이 쓴다): f 와 그 하위(템플릿 하위 포함)의 마우스/휠/하이퍼링크를 끄고 원래 값을 saved[프레임] 에 기억한다.
-- skip 프레임과 그 하위(제목 줄: 해제·닫기·이동)는 건드리지 않는다. 이미 처리한 프레임은 건너뛴다(투명 중 새로 생긴 말풍선/칩/링크는 다시 훑어 처리한다).
function A.MouseThrough(f, saved, skip)
  if f == skip then return end
  if not saved[f] then
    local _, m = call(f, "IsMouseEnabled")
    local _, w = call(f, "IsMouseWheelEnabled")
    local _, h = call(f, "IsHyperlinksEnabled")
    saved[f] = { mouse = m == true, wheel = w == true, hyper = h == true }
    call(f, "EnableMouse", false)
    call(f, "EnableMouseWheel", false)
    if h == true then call(f, "SetHyperlinksEnabled", false) end
  end
  local ok, kids = pcall(function() return { f:GetChildren() } end)
  if ok and type(kids) == "table" then for _, c in ipairs(kids) do A.MouseThrough(c, saved, skip) end end
end

-- 기억해 둔 마우스/휠/하이퍼링크 값을 되돌린다
function A.MouseRestore(saved)
  for fr, st in pairs(saved or {}) do
    call(fr, "EnableMouse", st.mouse)
    call(fr, "EnableMouseWheel", st.wheel)
    if st.hyper then call(fr, "SetHyperlinksEnabled", true) end
  end
end

-- 루트 프레임의 배경·테두리와 (keep 을 뺀) 하위 프레임 알파를 ga 배로 낮춘다. ga 가 nil 이면 원래대로(하위 전부 알파 1, 배경 원래 값).
-- keep(제목 줄)은 낮출 때 건드리지 않는다.
function A.FadeFrame(root, keep, ga)
  call(root, "SetBackdropColor", C.bg[1], C.bg[2], C.bg[3], (C.bg[4] or 1) * (ga or 1))
  call(root, "SetBackdropBorderColor", C.border[1], C.border[2], C.border[3], (C.border[4] or 1) * (ga or 1))
  local ok, kids = pcall(function() return { root:GetChildren() } end)
  if ok and type(kids) == "table" then
    for _, c in ipairs(kids) do if not ga or c ~= keep then call(c, "SetAlpha", ga or 1) end end
  end
end

-- 루트 프레임 알파는 1 그대로(제목 줄이 같이 흐려지지 않게). 본문 최상위 프레임들의 알파와 루트 배경 알파를 낮춘다.
local BODY_TEXTS = { "char", "slots", "notice", "count", "preview" }
function A.GhostApplyAlpha()
  local f = U.frame
  if not (U.ghost and f) then return end
  local ga = A.GhostAlpha()
  A.FadeFrame(f, U.titleBar, ga)
  for _, k in ipairs(BODY_TEXTS) do call(U[k], "SetAlpha", ga) end
end

-- 투명 모드에서 숨기는 입력/조작 요소 (읽기 전용이라 쓸 수 없다). 칩/미리보기/복구 버튼/패널은 Layout·Refresh 가 모드에 맞춰 정한다.
local GHOST_HIDE = { "questBtn", "input", "send", "count", "info", "preview", "slots", "notice", "slotReload", "grip" }
local GHOST_SHOW = { "questBtn", "input", "send", "count", "info", "slots", "notice", "grip" }

function A.GhostChrome(on)
  for _, k in ipairs(on and GHOST_HIDE or GHOST_SHOW) do show(U[k], not on) end
  for _, b in pairs(U.chips or {}) do if on then show(b, false) end end
end

function A.GhostSweep()
  if not (U.ghost and U.frame) then return end
  A.MouseThrough(U.frame, U.ghostSaved, U.titleBar)
  A.GhostApplyAlpha()
end

local function ghostLabel()
  local b, text = U.ghostBtn, U.ghost and L("투명 해제") or L("투명 모드")
  if b and b.waLabel then call(b.waLabel, "SetText", text) else call(b, "SetText", text) end
end

function A.SetGhost(on, quiet)
  on = on and true or false
  if on == (U.ghost and true or false) then
    if on then A.GhostApplyAlpha() end
    return on
  end
  if on then
    local f = A.BuildWindow()
    if not f then return false end
    local _, shown = call(f, "IsShown")
    if not shown then call(f, "Show") end   -- 숨김(닫힘)과 구분: 고스트는 보이는 창에서만 켠다
    A.EndRename()
    if type(A.CloseQuestPicker) == "function" then A.CloseQuestPicker() end
    if type(A.CloseSelectMenu) == "function" then A.CloseSelectMenu() end
    if type(A.SuggestHide) == "function" then A.SuggestHide() end
    call(U.input, "ClearFocus")   -- 이동 키가 입력줄에 먹히지 않게
    call(U.settings, "Hide")
    call(U.confirm, "Hide")
    local wasBottom = A.AtBottom()
    U.ghost, U.ghostSaved = true, {}
    A.GhostChrome(true)
    A.Layout()   -- 대화 영역을 패널/입력 자리까지 넓힌다 (LayoutChat 끝에서 GhostSweep)
    if wasBottom then A.ScrollToBottom() end
    A.GhostSweep()
    ghostLabel()
    if not quiet then
      A.Print(L("투명 모드: 제목 줄의 `투명 해제` 버튼 또는 /wfa ghost 로 해제"))
      A.Notice(L("투명 모드: 제목 줄의 `투명 해제` 버튼 또는 /wfa ghost 로 해제"))
    end
  else
    local wasBottom = A.AtBottom()
    U.ghost = false
    A.MouseRestore(U.ghostSaved)
    U.ghostSaved = nil
    A.FadeFrame(U.frame, U.titleBar, nil)
    for _, k in ipairs(BODY_TEXTS) do call(U[k], "SetAlpha", 1) end
    ghostLabel()
    A.GhostChrome(false)
    A.Layout()   -- 칩/미리보기/패널(접힘 저장값대로)/대화 영역 폭을 원래대로
    if wasBottom then A.ScrollToBottom() end
    A.RefreshSafe()
    if not quiet then A.Notice(L("투명 모드를 해제했습니다")) end
  end
  return on
end

function A.ToggleGhost() return A.SetGhost(not U.ghost) end

-- /wfa ghost [on|off|0.2~0.8]  (1 보다 큰 수는 퍼센트로 본다)
function A.GhostSlash(arg)
  arg = A.Trim(tostring(arg or ""))
  if arg == "" then return A.ToggleGhost() end
  if arg == "on" then return A.SetGhost(true) end
  if arg == "off" then return A.SetGhost(false) end
  local v = tonumber(arg)
  if not v then A.Print(L("사용법: /wfa ghost 또는 /wfa 투명 [on|off|0.2~0.8]  (투명 모드)")); return end
  if v > 1 then v = v / 100 end
  A.DB().ghostAlpha = A.ClampGhostAlpha(v)
  if U.ghost then A.GhostApplyAlpha(); A.Notice(L("투명 모드 투명도 %s", A.GhostAlpha()))
  else A.SetGhost(true) end
end

