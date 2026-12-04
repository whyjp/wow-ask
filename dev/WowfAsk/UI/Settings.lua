-- WowfAsk UI/Settings: 설정 화면. 지금은 '연동' 구역(갓존슨, Questie, Leatrix Maps)만 둔다.
-- 켜기/끄기는 슬래시(/wask gj|questie|leatrix on|off)와 같은 저장소·함수(A.Integrations.SetEnabled/Enabled)를 쓴다(단일 진실).
-- 애드온이 없거나 꺼져 있어도 미리 설정할 수 있고, 나중에 애드온이 켜지면 그 설정이 적용된다.
-- 보호 프레임이 아니므로 전투 중에도 열 수 있다. 외부 호출(감지)은 어댑터 안에서 pcall 로 격리된다.
local A = WowfAsk
local U = A.ui
local K = U.kit
local call, makeText, makeFrame, backdrop, makeButton, show, FONT, FONT_SMALL, HEADER_H = K.call, K.makeText, K.makeFrame, K.backdrop, K.makeButton, K.show, K.FONT, K.FONT_SMALL, K.HEADER_H
local PAD, C = K.PAD, K.C

local SET_ROW_H = 62   -- 이름 줄 + 설명 최대 2줄(y-26 부터 32px)
local SET_TOP = 78          -- 안내문 2줄(약 28px) 아래 첫 행 시작(실제 높이가 더 크면 동적으로 내린다)
local SET_STATUS_X = 150     -- 상태 칸 시작 x (이름 칸 40~150, 폭 = 540-150-12 = 378)

local function statusColor(kind)
  if kind == "ok" then return 0.4, 1, 0.4 end
  if kind == "warn" then return C.warn[1], C.warn[2], C.warn[3] end
  return C.dim[1], C.dim[2], C.dim[3]
end

function A.BuildSettings()
  if U.settings then return U.settings end
  if not U.frame or not A.Integrations then return nil end
  A.EnsureShield()
  local p = makeFrame("Frame", "WowfAskSettingsPanel", U.frame, { "BackdropTemplate" }, "overlay")
  if not p then return nil end
  U.settings = p
  backdrop(p, { 0.06, 0.06, 0.08, 1 }, C.border)
  call(p, "EnableMouse", true)
  call(p, "SetScript", "OnShow", function()
    A.EndRename()
    call(U.confirm, "Hide")
    show(U.memShield, true)
    call(U.input, "ClearFocus")
    A.ReapplyZ()
  end)
  call(p, "SetScript", "OnHide", function()
    if not (U.mem and select(2, call(U.mem, "IsShown")) == true) then show(U.memShield, false) end
  end)
  local usf = A.G("UISpecialFrames")
  if type(usf) == "table" then pcall(table.insert, usf, "WowfAskSettingsPanel") end   -- ESC 로 닫힘
  local ads = A.Integrations.adapters
  local pw = 540
  local t = makeText(p, FONT)
  call(t, "SetPoint", "TOPLEFT", p, "TOPLEFT", 12, -10)
  call(t, "SetText", "설정 > 연동")
  local note = makeText(p, FONT_SMALL, C.dim)
  U.setNote = note
  call(note, "SetPoint", "TOPLEFT", p, "TOPLEFT", 12, -34)
  call(note, "SetWidth", pw - 24)
  call(note, "SetWordWrap", true)
  call(note, "SetText", "애드온이 없어도 미리 켜고 끌 수 있고, 나중에 켜지면 적용됩니다." .. "\n" .. "슬래시 /wask gj, questie, leatrix 와 같은 설정입니다.")
  -- 첫 행 위치: 안내문 실제 높이(GetStringHeight)를 읽어 겹치지 않게 정한다(읽지 못하면 2줄 기준 SET_TOP)
  local nh = K.num(call(note, "GetStringHeight"))
  local top = math.max(SET_TOP, 34 + (nh or 0) + 14)
  U.setRows = {}
  for i, ad in ipairs(ads) do
    local y = -(top + (i - 1) * SET_ROW_H)
    local cb = makeFrame("CheckButton", nil, p, { "UICheckButtonTemplate" })
    call(cb, "SetSize", 22, 22)
    call(cb, "SetPoint", "TOPLEFT", p, "TOPLEFT", 12, y)
    call(cb, "SetScript", "OnClick", function(self)
      local ok, v = call(self, "GetChecked")
      A.Integrations.SetEnabled(ad.id, (ok and v) and true or false)   -- SetEnabled 가 화면도 갱신한다
      A.RefreshSettings()
    end)
    local name = makeText(p, FONT)
    call(name, "SetPoint", "TOPLEFT", p, "TOPLEFT", 40, y - 3)
    call(name, "SetText", ad.name)
    local st = makeText(p, FONT_SMALL)
    call(st, "SetPoint", "TOPLEFT", p, "TOPLEFT", SET_STATUS_X, y - 5)
    call(st, "SetWidth", pw - SET_STATUS_X - 12)
    call(st, "SetWordWrap", false)
    local desc = makeText(p, FONT_SMALL, C.dim)
    call(desc, "SetPoint", "TOPLEFT", p, "TOPLEFT", 40, y - 26)
    call(desc, "SetWidth", pw - 52)
    call(desc, "SetWordWrap", true)
    call(desc, "SetText", ad.desc or "")
    U.setRows[#U.setRows + 1] = { ad = ad, check = cb, name = name, status = st, desc = desc }
  end
  local ph = top + #ads * SET_ROW_H + 44
  U.setW, U.setH, U.setStatusW = pw, ph, pw - SET_STATUS_X - 12
  call(p, "SetSize", pw, ph)
  call(p, "SetPoint", "TOPRIGHT", U.frame, "TOPRIGHT", -PAD, -HEADER_H)
  U.setClose = makeButton(p, "WowfAskSettingsClose", "닫기", 70, 24)
  call(U.setClose, "SetPoint", "BOTTOMRIGHT", p, "BOTTOMRIGHT", -12, 10)
  call(U.setClose, "SetScript", "OnClick", function() call(U.settings, "Hide") end)
  call(p, "Hide")
  A.Layout()
  return p
end

-- 상태는 화면을 열 때와 토글할 때 갱신한다
function A.RefreshSettings()
  if not U.settings then return end
  for _, r in ipairs(U.setRows or {}) do
    call(r.check, "SetChecked", A.Integrations.Enabled(r.ad.id))
    local text, kind = A.Integrations.RowStatus(r.ad)
    call(r.status, "SetText", text)
    call(r.status, "SetTextColor", statusColor(kind))
  end
end

function A.ToggleSettings()
  if U.ghost then return end   -- 고스트 중에는 본문이 마우스를 받지 않으므로 열지 않는다
  local f = A.BuildWindow()
  if not f then return end
  local _, winShown = call(f, "IsShown")
  local p = A.BuildSettings()
  if not p then return end
  if not winShown then
    -- 창이 숨겨져 있었으면 창만 열고 설정도 연다(설정이 열린 채 창이 닫혔어도 토글로 닫지 않는다)
    call(f, "Show")
  else
    local ok, sh = call(p, "IsShown")
    if ok and sh then call(p, "Hide"); return end
  end
  call(U.mem, "Hide")
  call(p, "Show")
  A.RefreshSettings()
end
