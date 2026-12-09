-- WowAsk UI/OnboardDialog: 시작 안내 창(Core/Onboard.lua 가 띄운다). 제목, 본문 줄, (선택) 복사용 주소 입력칸과 안내 한 줄, 확인 버튼. 프레임은 하나라 두 안내가 겹치지 않는다.
--   - 블리자드 StaticPopup 을 쓰지 않고 자체 프레임을 쓴다(다른 창과 같은 테마·글꼴·층). 보호 프레임이 없어 전투 중에도 뜨고 닫힌다.
--   - 게임 안에서는 링크를 열 수 없어 주소는 읽기 전용 입력칸(K.lockEdit)에 넣고 눌러서 Ctrl+C 로 복사하게 한다. 입력칸에 포커스를 주지 않는다(걷는 키가 입력칸으로 들어가지 않게).
--   - 확인 버튼, ESC(UISpecialFrames) 모두 닫기만 한다. 다시 보지 않기는 없다(안내는 세션당 1회라 필요 없다).
--   - 층: FULLSCREEN_DIALOG 40(설정 창 overlay 20 위). 층 표 A.Z 에 이 파일이 `onboard` 를 스스로 등록한다.
-- 공용 도구(call, makeFrame, 색 표 등)는 UI/Kit.lua 가 A.ui.kit 으로 내놓는다.
local _, A = ...
local U = A.ui
local K = U.kit
local L = A.L
local call, makeText, makeFrame, backdrop, makeButton, show = K.call, K.makeText, K.makeFrame, K.backdrop, K.makeButton, K.show
local FONT, FONT_SMALL = K.FONT, K.FONT_SMALL

if type(A.Z) == "table" and A.Z.onboard == nil then
  A.Z.onboard = { strata = "FULLSCREEN_DIALOG", level = 40 }   -- 안내 창(+0), 그 자식(+1~)
end

local W = 440                 -- 창 폭
local PAD = 14
local TITLE_Y = 12            -- 제목 위 여백
local BODY_Y = 40             -- 본문 시작
local BTN_W, BTN_H = 96, 24
local EDIT_H = 20
local LINE_H = 16             -- 높이를 못 읽을 때의 줄 높이(글꼴 16 기준 추정)
local GAP = 10

local D = {}                  -- 안내 창 상태
U.onboard = D

local function textHeight(fs, text, width, size)
  local h = K.num(call(fs, "GetStringHeight"))
  if h and h > 0 then return h, false end
  -- 아직 측정되지 않았다: 글자 수로 줄 수를 어림하고 다음 프레임에 다시 잰다
  local per = math.max(1, math.floor(width / (size * 0.6)))
  local n = math.max(1, math.ceil(A.Utf8Len(text or "") / per))
  return n * LINE_H, true
end

local function layout()
  local f = D.frame
  local spec = D.spec
  if not (f and spec) then return end
  local redo = false
  local y = BODY_Y
  call(D.title, "ClearAllPoints")
  call(D.title, "SetPoint", "TOPLEFT", f, "TOPLEFT", PAD, -TITLE_Y)
  local text = table.concat(spec.lines or {}, "\n")
  call(D.body, "SetWidth", W - 2 * PAD)
  call(D.body, "SetText", text)
  local bh, r1 = textHeight(D.body, text, W - 2 * PAD, FONT)
  redo = redo or r1
  call(D.body, "ClearAllPoints")
  call(D.body, "SetPoint", "TOPLEFT", f, "TOPLEFT", PAD, -y)
  y = y + bh + GAP
  local hasUrl = type(spec.url) == "string" and spec.url ~= ""
  show(D.urlLabel, hasUrl); show(D.edit, hasUrl); show(D.hint, hasUrl)
  if hasUrl then
    call(D.urlLabel, "ClearAllPoints")
    call(D.urlLabel, "SetPoint", "TOPLEFT", f, "TOPLEFT", PAD, -y)
    call(D.urlLabel, "SetText", spec.urlLabel or "")
    y = y + 18
    call(D.edit, "ClearAllPoints")
    call(D.edit, "SetPoint", "TOPLEFT", f, "TOPLEFT", PAD + 4, -y)
    call(D.edit, "SetSize", W - 2 * PAD - 8, EDIT_H)
    K.setLocked(D.edit, spec.url)
    y = y + EDIT_H + 6
    call(D.hint, "SetWidth", W - 2 * PAD)
    call(D.hint, "SetText", spec.hint or "")
    local hh, r2 = textHeight(D.hint, spec.hint, W - 2 * PAD, FONT_SMALL)
    redo = redo or r2
    call(D.hint, "ClearAllPoints")
    call(D.hint, "SetPoint", "TOPLEFT", f, "TOPLEFT", PAD, -y)
    y = y + hh + GAP
  end
  call(D.ok, "ClearAllPoints")
  call(D.ok, "SetPoint", "TOP", f, "TOP", 0, -y)
  y = y + BTN_H + PAD
  D.h = y
  call(f, "SetSize", W, y)
  if redo and (D.remeasure or 0) < 3 then   -- GetStringHeight 가 아직 0 이면 다음 프레임에 재측정(최대 3회)
    D.remeasure = (D.remeasure or 0) + 1
    local spec0 = spec
    A.After(0, function() if D.spec == spec0 then layout() end end)
  end
end

local function build()
  if D.frame then return D.frame end
  local f = makeFrame("Frame", A.GName("OnboardDialog"), A.G("UIParent"), { "BackdropTemplate" }, "onboard")
  if not f then return nil end
  D.frame = f
  call(f, "SetSize", W, 120)
  call(f, "SetPoint", "CENTER", A.G("UIParent"), "CENTER", 0, 120)
  call(f, "EnableMouse", true)       -- 창 위 클릭이 게임 월드로 새지 않게
  call(f, "SetToplevel", false)
  call(f, "SetClampedToScreen", true)
  backdrop(f, "bg", "border")
  call(f, "Hide")
  D.title = makeText(f, FONT, "title")
  D.body = makeText(f, FONT, "text")
  call(D.body, "SetWordWrap", true)
  D.urlLabel = makeText(f, FONT_SMALL, "dim")
  D.edit = makeFrame("EditBox", nil, f, { "InputBoxTemplate", "BackdropTemplate" })
  K.lockEdit(D.edit, 200)
  D.hint = makeText(f, FONT_SMALL, "dim")
  call(D.hint, "SetWordWrap", true)
  D.ok = makeButton(f, A.GName("OnboardDialogOk"), L("확인"), BTN_W, BTN_H)
  call(D.ok, "SetScript", "OnClick", function() A.OnboardDialogHide() end)
  call(f, "SetScript", "OnHide", function()
    call(D.edit, "ClearFocus")
    D.spec = nil
  end)
  local usf = A.G("UISpecialFrames")
  if type(usf) == "table" then pcall(table.insert, usf, A.GName("OnboardDialog")) end   -- ESC 로 닫힘
  return f
end

-- spec: { kind, title, lines = {…}, url?, urlLabel?, hint? } (문구는 이미 화면 언어로). 반환: 보였는가
function A.OnboardDialogShow(spec)
  if type(spec) ~= "table" then return false end
  local f = build()
  if not f then return false end
  D.spec = spec
  D.remeasure = 0
  call(D.title, "SetText", spec.title or "")
  call(f, "SetScale", A.ScaleFactor())   -- 크기 단계(소·중·대)는 메인 창과 같다
  layout()
  call(f, "Show")
  if type(A.ReapplyZ) == "function" then A.ReapplyZ() end
  return true
end

function A.OnboardDialogHide()
  if not D.frame then return false end
  local _, shown = call(D.frame, "IsShown")
  if not shown then return false end
  call(D.frame, "Hide")
  return true
end

function A.OnboardDialogOpen()
  if not D.frame then return false end
  local _, shown = call(D.frame, "IsShown")
  return shown == true
end
