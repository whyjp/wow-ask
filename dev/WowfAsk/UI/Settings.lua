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
local THEME_COLS, THEME_BTN_W = 4, 120   -- 종족 색 선택 버튼 격자(4열 x 3줄)
local SET_STATUS_X = 150     -- 상태 칸 시작 x (이름 칸 40~150, 폭 = 540-150-12 = 378)

local function statusColor(kind)
  if kind == "ok" then return C.ok[1], C.ok[2], C.ok[3] end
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
  backdrop(p, "panelBg", "border")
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
  local note = makeText(p, FONT_SMALL, "dim")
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
    local desc = makeText(p, FONT_SMALL, "dim")
    call(desc, "SetPoint", "TOPLEFT", p, "TOPLEFT", 40, y - 26)
    call(desc, "SetWidth", pw - 52)
    call(desc, "SetWordWrap", true)
    call(desc, "SetText", ad.desc or "")
    U.setRows[#U.setRows + 1] = { ad = ad, check = cb, name = name, status = st, desc = desc }
  end
  -- 화면 구역: 종족 색 선택 (자동, 끄기, 종족). 저장과 반영은 A.Theme.SetSetting 한 곳.
  local sy = top + #ads * SET_ROW_H + 6
  local tt = makeText(p, FONT)
  call(tt, "SetPoint", "TOPLEFT", p, "TOPLEFT", 12, -sy)
  call(tt, "SetText", "설정 > 화면: 종족 색")
  U.themeStatus = makeText(p, FONT_SMALL, "dim")
  call(U.themeStatus, "SetPoint", "TOPLEFT", p, "TOPLEFT", 12, -(sy + 24))
  call(U.themeStatus, "SetWidth", pw - 24)
  call(U.themeStatus, "SetWordWrap", false)
  U.themeBtns = {}
  for i, ch in ipairs(A.Theme.Choices()) do
    local col, row = (i - 1) % THEME_COLS, math.floor((i - 1) / THEME_COLS)
    local b = makeButton(p, "WowfAskTheme_" .. ch.id, ch.label, THEME_BTN_W, 24)
    call(b, "SetPoint", "TOPLEFT", p, "TOPLEFT", 12 + col * (THEME_BTN_W + 8), -(sy + 46 + row * 30))
    call(b, "SetScript", "OnClick", function() A.Theme.SetSetting(ch.id) end)   -- 바뀌면 Kit 이 창 전체를 다시 칠하고 이 화면도 갱신한다
    call(b, "SetScript", "OnEnter", function(self)
      local g = A.G("GameTooltip")
      if g then
        call(g, "SetOwner", self, "ANCHOR_TOP")
        call(g, "SetText", ch.id == "auto" and "캐릭터의 종족에 맞춥니다. 종족을 못 읽으면 진영, 그것도 못 읽으면 기본 색입니다."
          or ch.id == "off" and "종족 색을 쓰지 않고 기본 얼라이언스 색으로 둡니다."
          or ("창 색을 " .. ch.label .. " 색으로 직접 고릅니다. 캐릭터 종족과 상관없이 적용됩니다."))
        call(g, "Show")
      end
    end)
    call(b, "SetScript", "OnLeave", function() call(A.G("GameTooltip"), "Hide") end)
    U.themeBtns[ch.id] = b
  end
  local ph = sy + 46 + 3 * 30 + 12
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
  -- 종족 색: 현재 선택은 대괄호로 표시(색만으로 구분하지 않는다)
  local cur = A.Theme.Setting()
  for id, b in pairs(U.themeBtns or {}) do
    for _, ch in ipairs(A.Theme.Choices()) do
      if ch.id == id then K.setBtnText(b, id == cur and ("[" .. ch.label .. "]") or ch.label) end
    end
  end
  call(U.themeStatus, "SetText", "지금: " .. A.Theme.StatusText())
end

-- /wask 종족색 [auto|off|종족]: 값이 없으면 상태와 사용법
function A.ThemeSlash(arg)
  local T = A.Theme
  if arg == nil or arg == "" then
    A.Print("종족 색 - " .. T.StatusText() .. " | 사용법: /wask 종족색 auto | off | Human, Dwarf, NightElf, Gnome, Orc, Scourge, Tauren, Troll, Skyborne (한글 이름도 가능)")
    return
  end
  local id = T.ParseChoice(arg)
  if not id then A.Print("알 수 없는 값입니다: " .. arg .. " (auto, off, 종족 키 또는 한글 이름)"); return end
  T.SetSetting(id)
  A.Print("종족 색 - " .. T.StatusText())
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
