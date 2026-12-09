-- WowAsk UI/Usage: 구독 사용량 한 줄 (입력 줄 아래, 상태 줄 위). 계약: docs/11 46절, 설계: docs/36h 6절.
-- 서비스가 끝난 레코드(ok/error)에 얹는 `usage` 필드를 A.NoteUsage 가 검증해 받고(S.usage, WowAskDB.usageLast), 줄이 읽어 그린다.
-- 줄 모양: `제공자 / 모델 / 추론단계 / [막대] NN%`. 값이 없으면 막대 없이 회색 `사용량 정보 없음`.
-- 줄 맨 앞에는 경로의 공급사 아이콘(Media/wask-vendor-*.tga, 흰 실루엣을 공급사 색으로 칠함)이 붙는다. 모르는 경로·경로 없음·읽기 실패면 아이콘 없이 글이 맨 앞에서 시작한다.
-- 이 파일은 TOC 에 새로 추가된 파일이라 /reload 만으로는 로드되지 않는다(클라이언트 재시작). 없으면 창은 그대로 만들어지고 이 줄만 빠진다(UI/Window.lua usageCall).
local _, A = ...
local S = A.state
local U = A.ui
local K = U.kit
local L = A.L
local call, makeText, makeFrame, show, C = K.call, K.makeText, K.makeFrame, K.show, K.C
local FONT_SMALL, WHITE, PAD, Y_USAGE, ROW_USAGE = K.FONT_SMALL, K.WHITE, K.PAD, K.Y_USAGE, K.ROW_USAGE

A.USAGE_WARN, A.USAGE_DANGER = 70, 90          -- 주의/위험 기준(%)
A.USAGE_STALE_COMMAND = 900                    -- 오래됨 기준(초): 명령형(codex, agy) 값. 이벤트형(claude)은 값이 바뀔 때만 오므로 나이로 오래됨을 정하지 않는다(나이만 보인다)
local MAX_WINDOWS, MAX_STR = 6, 40
local BAR_W, BAR_H, PCT_W, GAP = 80, 8, 40, 6      -- 막대 폭·높이, 퍼센트 글자 칸 폭, 막대와 글자 사이
local WARN_W, LABEL_MAX = 10, 40                 -- 경고 표시 칸 폭(경고가 있을 때만 퍼센트 오른쪽에 붙는다), 창 라벨 표시 상한(글자)
local DAY = 86400
local STATES = { ok = true, empty = true, unsupported = true, not_ready = true }
local SOURCES = { event = true, command = true, none = true }
local LEVELS = { ok = true, warn = true, danger = true }
local WSTATUS = { ok = true, warn = true, full = true }      -- 창 상태(서비스 값): full 은 한도 도달

---------------------------------------------------------------------------
-- 받기: 검증하고 저장한다. 개인정보는 싣지 않는 계약이라 허용 필드만 이름으로 골라 읽는다(나머지는 버린다).
---------------------------------------------------------------------------
local function str(t, k)
  local v = A.Field(t, k)
  if type(v) ~= "string" then return nil end
  v = string.gsub(v, "[%z\1-\31\127|]", "")   -- 제어 문자와 이스케이프 시작(|)은 뺀다
  v = A.Utf8Truncate(v, MAX_STR)
  if v == "" then return nil end
  return v
end

local function int(t, k, lo, hi)
  local v = A.Field(t, k)
  if type(v) ~= "number" or v ~= v or v == math.huge or v == -math.huge then return nil end
  v = math.floor(v)
  if v < lo then return nil end
  if v > hi then v = hi end
  return v
end

local EPOCH_MAX = 4102444800   -- 2100-01-01

local function cleanWindow(w)
  if type(w) ~= "table" then return nil end
  local out = { id = str(w, "id"), label = str(w, "label"), pct = int(w, "pct", 0, 100), resets = int(w, "resets", 1, EPOCH_MAX) }
  local status = str(w, "status")
  if status and WSTATUS[status] then out.status = status end
  if A.Field(w, "passed") == true then out.passed = true end
  if A.Field(w, "ex") == true then out.ex = true end         -- 이 속도면 리셋 전 소진 예상(참일 때만 온다)
  if not (out.id or out.label) then return nil end
  return out
end

-- 반환: 정리된 표 또는 nil(받을 수 없는 모양)
function A.UsageClean(u)
  if type(u) ~= "table" then return nil end
  local state = str(u, "state")
  if not (state and STATES[state]) then return nil end
  local out = {
    state = state,
    route = str(u, "route"), provider = str(u, "provider"), model = str(u, "model"),
    tier = str(u, "tier"), tier_label = str(u, "tier_label"), effort = str(u, "effort"), effort_label = str(u, "effort_label"),
    binding = str(u, "binding"), pct = int(u, "pct", 0, 100), as_of = int(u, "as_of", 1, EPOCH_MAX),
  }
  local source = str(u, "source")
  out.source = (source and SOURCES[source]) and source or "none"
  local level = str(u, "level")
  if level and LEVELS[level] then out.level = level end
  if A.Field(u, "stale") == true then out.stale = true end
  if A.Field(u, "warn") == true then out.warn = true end   -- 막대에 보이지 않는 다른 창이 90% 이상(참일 때만 온다)
  if A.Field(u, "extra") == true then out.extra = true end  -- 추가 사용량 사용 중(참일 때만 온다)
  local ws = A.Field(u, "windows")
  if type(ws) == "table" then
    local list = {}
    for i = 1, MAX_WINDOWS do
      local w = cleanWindow(A.Field(ws, i))
      if w then list[#list + 1] = w end
    end
    if #list > 0 then out.windows = list end
  end
  return out
end

-- 끝난 레코드의 usage 를 받는다. 받을 수 없으면(없음, 모양 이상) 마지막 값을 그대로 둔다. 반환: 저장했는지
function A.NoteUsage(u)
  local clean = A.UsageClean(u)
  if not clean then return false end
  S.usage, S.usageLoaded = clean, true
  local db = A.DB()
  if type(db) == "table" then db.usageLast = clean end
  if U.frame and type(A.RefreshUsage) == "function" then A.RefreshUsage() end
  return true
end

-- 저장된 마지막 값(로그인·리로드 뒤). 한 번만 읽는다.
local function current()
  if not S.usageLoaded then
    S.usageLoaded = true
    local db = A.DB()
    if type(db) == "table" then S.usage = A.UsageClean(db.usageLast) end
  end
  return S.usage
end
A.UsageCurrent = current

---------------------------------------------------------------------------
-- 보기 계산 (순수: 화면 요소 없음)
---------------------------------------------------------------------------
local function levelOf(pct)
  if pct >= A.USAGE_DANGER then return "danger" end
  if pct >= A.USAGE_WARN then return "warn" end
  return "ok"
end
A.UsageLevel = levelOf

-- 서비스가 주는 한국어 라벨을 번역한다. 모르는 라벨은 그대로 둔다. "기본" 은 설정 탭 이름("General")과 뜻이 달라 문맥 키를 쓴다.
local function word(label, ctx)
  if type(label) ~= "string" then return nil end
  if label == "기본" then return ctx == "effort" and L("기본 추론") or L("기본 모델") end
  return L(label)
end

local function staleLimit(source)
  if source == "command" then return A.USAGE_STALE_COMMAND end
  return nil
end

local function remain(sec)
  local m = math.max(0, math.floor(sec / 60))
  local h = math.floor(m / 60)
  if h >= 24 then return L("%s일 %s시간", math.floor(h / 24), h % 24) end
  if h > 0 then return L("%s시간 %s분", h, m % 60) end
  return L("%s분", m)
end

A.UsageRemain = remain

local function windowPassed(w, now)
  return w.passed == true or (type(w.resets) == "number" and now >= w.resets)
end

-- 보기 표. u 는 A.UsageClean 결과(또는 nil), now 는 epoch 초.
-- { provider, model, effort, hasBar, pct, level, dim, age, stale, note, windows = {...} }
function A.UsageView(u, now)
  local v = { hasBar = false, dim = false }
  if not u then v.note = "none"; return v end
  v.route = u.route
  v.provider = u.provider
  v.model = u.model or word(u.tier_label, "tier")
  v.effort = word(u.effort_label, "effort") or "—"
  v.source = u.source
  if u.as_of then v.age = math.max(0, now - u.as_of) end
  local limit = staleLimit(u.source)
  v.stale = (u.stale == true) or (limit ~= nil and v.age ~= nil and v.age > limit)
  v.windows = {}
  for i, w in ipairs(u.windows or {}) do
    v.windows[i] = { id = w.id, label = A.Utf8Truncate(word(w.label or w.id, "window") or "?", LABEL_MAX), pct = w.pct, resets = w.resets, passed = windowPassed(w, now),
                     level = w.pct and levelOf(w.pct) or ((w.status == "full") and "danger" or w.status), binding = (u.binding ~= nil and w.id == u.binding), ex = (w.ex == true), full = (w.status == "full") }
  end
  v.extra = (u.extra == true)
  if u.state ~= "ok" then v.note = u.state; return v end
  local bw
  for _, w in ipairs(v.windows) do
    if w.binding then bw = w end
    if w.binding and w.passed then v.stale = true end   -- 기준 창이 리셋된 뒤 새 값이 없으면 지금 값은 믿을 수 없다
  end
  -- 한도 도달: 기준 창이 가득 찼으면 막대 대신 문구(퍼센트를 몰라도 상태가 full 이면 도달)
  v.limit = (bw ~= nil and not bw.passed and bw.full == true) or (type(u.pct) == "number" and u.pct >= 100 and not (bw and bw.passed))
  if v.limit then
    local sec = bw and type(bw.resets) == "number" and (bw.resets - now) or nil
    v.limitText = (sec and sec > 0) and L("한도 도달, %s 뒤 리셋", remain(sec)) or L("한도 도달")
    v.pct = 100
  elseif type(u.pct) ~= "number" then v.note = "empty"; return v
  else v.pct = u.pct end
  v.hasBar = true
  v.warn = (u.warn == true)
  v.level = v.limit and "danger" or u.level or levelOf(u.pct)
  v.dim = v.stale
  return v
end

-- 막대가 없을 때 줄 끝 문구와 툴팁 설명(상태별)
local function noteText(note)
  if note == "unsupported" then return L("이 경로는 사용량을 알 수 없습니다") end
  if note == "not_ready" then return L("연결이 확인되면 표시됩니다") end
  if note == "empty" then return L("아직 받은 값이 없습니다. 질문을 한 번 하면 채워집니다") end
  return L("아직 받은 값이 없습니다. 질문을 한 번 하면 채워집니다")
end

-- 툴팁 줄 목록: { { text, kind }, ... } kind = title | line | ok | warn | danger | dim
function A.UsageTipLines(u, now)
  local v = A.UsageView(u, now)
  local out = { { L("구독 사용량"), "title" } }
  local head = {}
  for _, p in ipairs({ v.provider, v.model, v.effort }) do if p and p ~= "" then head[#head + 1] = p end end
  if #head > 0 then out[#out + 1] = { table.concat(head, " / "), "line" } end
  if not v.hasBar and #v.windows == 0 then
    out[#out + 1] = { L("사용량 정보 없음"), "dim" }
    out[#out + 1] = { noteText(v.note), "dim" }
    return out
  end
  local exLabels = {}
  for _, w in ipairs(v.windows) do
    local pct = "—"
    if w.pct and not w.passed then
      pct = L("%s%% 사용", w.pct) .. " · " .. L("%s%% 남음", math.max(0, 100 - w.pct))
    end
    local reset = ""
    if w.passed then reset = L("리셋됨(확인 전)")
    elseif type(w.resets) == "number" then
      reset = L("리셋까지 %s", remain(w.resets - now))
      if w.resets - now > DAY then      -- 하루가 넘게 남으면 날짜도 병기
        local ok, d = A.CallG("date", "%m/%d %H:%M", w.resets)
        if ok and type(d) == "string" and d ~= "" then reset = reset .. " (" .. d .. ")" end
      end
    end
    local line = string.format("%s  %s", w.label or "?", pct)
    if reset ~= "" then line = line .. "  " .. reset end
    if w.binding then line = line .. "  " .. L("기준") end
    out[#out + 1] = { line, (w.passed and "dim") or w.level or "line" }
    if w.ex and not w.passed then exLabels[#exLabels + 1] = w.label or "?" end
  end
  if #exLabels > 0 then out[#out + 1] = { L("이 속도면 리셋 전 소진 예상") .. ": " .. table.concat(exLabels, ", "), "warn" } end
  if v.extra then out[#out + 1] = { L("추가 사용량 사용 중"), "line" } end
  if v.age then out[#out + 1] = { L("%s 값", K.ago(now - v.age)), "dim" } end
  if v.warn then out[#out + 1] = { L("다른 창이 거의 찼습니다"), "warn" } end
  if v.stale then out[#out + 1] = { L("오래된 값일 수 있습니다"), "warn" } end
  if v.source == "event" then out[#out + 1] = { L("다른 곳에서 쓴 사용량은 반영되지 않을 수 있습니다"), "dim" } end
  if not v.hasBar then out[#out + 1] = { noteText(v.note), "dim" } end
  return out
end

---------------------------------------------------------------------------
-- 그리기
---------------------------------------------------------------------------
local function col(name, fallback)
  local c = C[name]
  if type(c) == "table" then return c end
  return fallback
end

local LEVEL_COLOR = {
  ok = function() return col("ok", { 0.4, 1, 0.4 }) end,
  warn = function() return col("warn", { 1, 0.82, 0.2 }) end,
  danger = function() return col("errBorder", { 0.85, 0.25, 0.25 }) end,
}
local function levelColor(level) return (LEVEL_COLOR[level] or LEVEL_COLOR.ok)() end

local function setColor(fs, c) if fs and c then call(fs, "SetTextColor", c[1], c[2], c[3]) end end

-- 공급사 아이콘: 경로 id -> 공급사(정확히 맞는 id 만). 색은 TGA 가 흰 실루엣이라 게임에서 입힌다: Claude/Gemini 는 로고 공식 색, OpenAI 는 원본이 검정이라 어두운 면에서 보이게 글자색.
A.ICON_PX, A.ICON_GAP = 14, 4                 -- 아이콘 한 변(글자 높이 13 에 맞춤), 아이콘과 글 사이
local ROUTE_VENDOR = { ["claude.cli"] = "claude", ["claude.oauth"] = "claude", ["codex.cli"] = "openai", ["openai.siwc"] = "openai", ["gemini.agy"] = "gemini" }
local VENDOR_RGB = { claude = { 0.851, 0.467, 0.341 }, gemini = { 0.192, 0.525, 1 } }   -- #D97757, #3186FF
-- { tex, rgb } 또는 nil(모르는 경로)
function A.RouteIcon(route)
  local v = type(route) == "string" and ROUTE_VENDOR[route] or nil
  if not v then return nil end
  return { tex = A.ADDON_PATH .. "Media\\wask-vendor-" .. v, rgb = VENDOR_RGB[v] or col("text", { 1, 1, 1 }) }
end

-- 텍스처 t 에 경로의 공급사 아이콘을 칠하고 보인다(alpha 는 흐림). 모르는 경로이거나 텍스처를 못 읽으면 숨기고 false(흰 네모 폴백 없음)
function A.PaintRouteIcon(t, route, alpha)
  if not t then return false end
  local ic = A.RouteIcon(route)
  if ic then
    local ok, res = call(t, "SetTexture", ic.tex)
    if ok and res ~= false then
      call(t, "SetVertexColor", ic.rgb[1], ic.rgb[2], ic.rgb[3], alpha or 1)
      show(t, true)
      return true
    end
  end
  show(t, false)
  return false
end

local function tex(row)
  local ok, t = call(row, "CreateTexture", nil, "ARTWORK")
  if not ok or not t then return nil end
  call(t, "SetTexture", WHITE)
  return t
end

function A.BuildUsage(f)
  if U.usageRow then return U.usageRow end
  local row = makeFrame("Frame", nil, f, {})
  if not row then return nil end
  U.usageRow = row
  call(row, "EnableMouse", true)
  U.usageText = makeText(row, FONT_SMALL)
  U.usageNote = makeText(row, FONT_SMALL, "dim")
  U.usagePct = makeText(row, FONT_SMALL)
  U.usageWarn = makeText(row, FONT_SMALL)
  for _, fs in ipairs({ U.usageText, U.usageNote, U.usagePct, U.usageWarn }) do call(fs, "SetWordWrap", false) end
  U.usageBg, U.usageFill = tex(row), tex(row)
  local oki, icon = call(row, "CreateTexture", nil, "ARTWORK")    -- 줄의 그림 칸이라 마우스를 받지 않는다(클릭은 줄·트리거가 그대로 받는다)
  if oki and icon then
    U.usageIcon = icon
    call(icon, "SetSize", A.ICON_PX, A.ICON_PX)
    call(icon, "SetPoint", "LEFT", row, "LEFT", 0, 0)
    call(icon, "Hide")
  end
  call(row, "SetScript", "OnEnter", function(self) A.UsageTip(self) end)
  call(row, "SetScript", "OnLeave", function() call(A.G("GameTooltip"), "Hide") end)
  call(row, "Hide")
  return row
end

function A.UsageTip(owner)
  local tt = A.G("GameTooltip")
  if not tt then return end
  pcall(function()
    local lines = A.UsageTipLines(current(), A.Epoch())
    call(tt, "SetOwner", owner or U.usageRow, "ANCHOR_TOP")
    for i, ln in ipairs(lines) do
      local kind = ln[2]
      if i == 1 then call(tt, "SetText", ln[1])
      else
        local c = (kind == "dim" and col("dim", { 0.7, 0.7, 0.75 })) or ((kind == "ok" or kind == "warn" or kind == "danger") and levelColor(kind)) or { 1, 1, 1 }
        call(tt, "AddLine", ln[1], c[1], c[2], c[3], true)
      end
    end
    call(tt, "Show")
  end)
end

local function textWidth(fs)
  local ok, w = call(fs, "GetStringWidth")
  if ok and type(w) == "number" then return w end
  return 0
end

-- 맞는 가장 긴 글: 추론단계를 먼저 줄이고(…), 그다음 모델, 마지막에 제공자만. suffix 는 막대 없는 줄에서 붙는 " /".
local function fitIdentity(fs, v, maxW, suffix)
  local function try(text)
    call(fs, "SetText", text .. suffix)
    return textWidth(fs) <= maxW
  end
  local p, m, e = v.provider or "", v.model or "", v.effort or "—"
  local function join(mm, ee)
    local parts = {}
    for _, x in ipairs({ p, mm, ee }) do if x ~= "" then parts[#parts + 1] = x end end
    return table.concat(parts, " / ")
  end
  if try(join(m, e)) then return join(m, e) end
  local en = A.Utf8Len(e)
  for n = en - 1, 1, -1 do
    local t = join(m, A.Utf8Truncate(e, n) .. "…")
    if try(t) then return t end
  end
  local mn = A.Utf8Len(m)
  local ee = en > 1 and (A.Utf8Truncate(e, 1) .. "…") or e
  for n = mn - 1, 2, -1 do
    local t = join(A.Utf8Truncate(m, n) .. "…", ee)
    if try(t) then return t end
  end
  if try(join("", "")) then return join("", "") end
  local pn = A.Utf8Len(p)
  for n = pn - 1, 1, -1 do
    local t = A.Utf8Truncate(p, n) .. "…"
    if try(t) then return t end
  end
  return ""
end

local function place(o, x, y, w)
  call(o, "ClearAllPoints")
  call(o, "SetPoint", "LEFT", U.usageRow, "LEFT", x, y or 0)
  if w then call(o, "SetWidth", w) end
end

-- 줄 전체를 지금 값으로 다시 놓고 그린다(레이아웃과 갱신이 같다).
function A.RefreshUsage()
  local row = U.usageRow
  if not row then return end
  if U.ghost then show(row, false); return end   -- 투명 모드(읽기 전용)에서는 입력 영역과 같이 숨긴다
  local w = U.w or A.WIN_W
  local avail = math.max(60, w - 2 * PAD)
  local f = U.frame
  call(row, "ClearAllPoints")
  call(row, "SetPoint", "BOTTOMLEFT", f, "BOTTOMLEFT", PAD, Y_USAGE)
  call(row, "SetSize", avail, ROW_USAGE)
  local v = A.UsageView(current(), A.Epoch())
  local geom = { w = avail }
  local reserve = (type(A.SelectArrowReserve) == "function") and A.SelectArrowReserve() or 0   -- 선택 트리거 화살표 칸(UI/SelectMenu.lua 가 있을 때만)
  local alpha = v.dim and 0.55 or 1
  call(U.usageText, "SetAlpha", alpha)
  call(U.usagePct, "SetAlpha", alpha)
  call(U.usageWarn, "SetAlpha", alpha)
  setColor(U.usageText, col("text", { 1, 1, 1 }))
  -- 공급사 아이콘: 이름이 있고 아는 경로일 때만. 보이면 글 시작이 아이콘 폭만큼 밀린다
  local iconOff = 0
  if (v.provider or v.model) ~= nil and A.PaintRouteIcon(U.usageIcon, v.route, alpha) then iconOff = A.ICON_PX + A.ICON_GAP
  else show(U.usageIcon, false) end
  geom.iconX, geom.iconW = iconOff > 0 and 0 or nil, iconOff > 0 and A.ICON_PX or nil
  if v.hasBar and v.limit then
    -- 한도 도달: 막대와 퍼센트 대신 위험 색 문구를 막대 자리(오른쪽)에 둔다. 폭이 모자라면 글자를 줄이고, 이름 글은 남는 칸에 맞춘다.
    show(U.usageBg, false); show(U.usageFill, false); show(U.usagePct, false); show(U.usageWarn, false)
    local maxW = math.max(BAR_W + GAP + PCT_W, math.floor(avail * 0.55))
    local msg = v.limitText
    call(U.usageNote, "SetText", msg)
    local n = A.Utf8Len(msg)
    while n > 1 and textWidth(U.usageNote) > maxW do
      n = n - 1
      call(U.usageNote, "SetText", A.Utf8Truncate(msg, n) .. "…")
    end
    local noteW = math.ceil(textWidth(U.usageNote)) + 1
    local noteX = avail - noteW
    local text = fitIdentity(U.usageText, v, math.max(0, noteX - 10 - reserve - iconOff), "")
    call(U.usageText, "SetText", text)
    geom.textX, geom.textW, geom.text = iconOff, math.max(1, noteX - 10 - iconOff), text
    place(U.usageText, iconOff, 0, geom.textW)
    geom.noteX, geom.noteW = noteX, noteW
    place(U.usageNote, noteX, 0, noteW)
    setColor(U.usageNote, levelColor("danger"))
    call(U.usageNote, "SetAlpha", alpha)
    show(U.usageNote, true)
    geom.limit = true
  elseif v.hasBar then
    local warnW = v.warn and WARN_W or 0
    local rightW = BAR_W + GAP + PCT_W + warnW
    local rightX = avail - rightW
    local text = fitIdentity(U.usageText, v, math.max(0, rightX - 10 - reserve - iconOff), "")
    geom.textX, geom.textW = iconOff, math.max(1, rightX - 10 - iconOff)
    place(U.usageText, iconOff, 0, geom.textW)
    call(U.usageText, "SetText", text)
    geom.barX, geom.barW, geom.pctX, geom.pctW = rightX, BAR_W, rightX + BAR_W + GAP, PCT_W
    local c = levelColor(v.level)
    for _, t in ipairs({ U.usageBg, U.usageFill }) do
      call(t, "SetPoint", "LEFT", row, "LEFT", rightX, 0)   -- 같은 앵커를 다시 지정하면 바뀐다(ClearAllPoints 불필요)
    end
    local bg = col("sbTrack", { 0.2, 0.2, 0.23, 0.6 })
    call(U.usageBg, "SetSize", BAR_W, BAR_H)
    call(U.usageBg, "SetVertexColor", bg[1], bg[2], bg[3], 1)
    call(U.usageFill, "SetSize", math.max(1, math.floor(BAR_W * v.pct / 100)), BAR_H)
    call(U.usageFill, "SetVertexColor", c[1], c[2], c[3], v.dim and 0.5 or 1)
    show(U.usageBg, true); show(U.usageFill, true)
    place(U.usagePct, geom.pctX, 0, PCT_W)
    call(U.usagePct, "SetText", string.format("%d%%", v.pct))
    setColor(U.usagePct, c)
    show(U.usagePct, true)
    if v.warn then      -- 다른 창이 거의 찼다는 신호: 퍼센트 오른쪽에 위험 색 "!"
      geom.warnX, geom.warnW = rightX + BAR_W + GAP + PCT_W, WARN_W
      place(U.usageWarn, geom.warnX, 0, WARN_W)
      call(U.usageWarn, "SetText", "!")
      setColor(U.usageWarn, levelColor("danger"))
    else
      geom.warnX, geom.warnW = nil, nil
    end
    show(U.usageWarn, v.warn == true)
    show(U.usageNote, false)
    call(U.usageNote, "SetAlpha", 1)
    geom.text = text
  else
    show(U.usageBg, false); show(U.usageFill, false); show(U.usagePct, false); show(U.usageWarn, false)
    local note = L("사용량 정보 없음")
    call(U.usageNote, "SetText", note)
    local noteW = textWidth(U.usageNote)
    local hasId = (v.provider or v.model) ~= nil
    local text, textW = "", 0
    call(U.usageText, "SetText", "")
    if hasId then
      text = fitIdentity(U.usageText, v, math.max(0, avail - noteW - 10 - reserve - iconOff), " /")
      call(U.usageText, "SetText", text .. " /")
      textW = textWidth(U.usageText)
    end
    geom.textX, geom.textW = iconOff, math.ceil(textW) + 1
    place(U.usageText, iconOff, 0, geom.textW)
    local noteX = hasId and (iconOff + geom.textW + 6) or 0
    geom.noteX, geom.noteW = noteX, math.min(avail - noteX, math.ceil(noteW) + 1)
    place(U.usageNote, noteX, 0, geom.noteW)
    setColor(U.usageNote, col("dim", { 0.7, 0.7, 0.75 }))
    call(U.usageNote, "SetAlpha", 1)
    show(U.usageNote, true)
    geom.text = text
  end
  U.usageGeom, U.usageView = geom, v
  show(row, true)
  -- 구독·모델 선택 트리거: 이름 글(막대 없는 줄은 안내 문구까지) 위에 투명 버튼과 오른쪽 화살표. 막대·퍼센트 쪽 툴팁은 줄이 그대로 맡는다
  if reserve > 0 and type(A.PlaceSelectTrigger) == "function" then
    local cluster = geom.noteW and not geom.limit and not v.hasBar and (geom.noteX + geom.noteW) or (iconOff + math.ceil(textWidth(U.usageText)))
    local okp, err = pcall(A.PlaceSelectTrigger, row, 0, math.min(cluster, math.max(1, avail - reserve - (v.hasBar and (BAR_W + GAP + PCT_W) or 0))))
    if not okp then A.ReportError(err) end
  end
end

A.LayoutUsage = A.RefreshUsage
