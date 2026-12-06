-- WowAsk UI/Persona: 설정 > 페르소나 탭 본문 (docs/11 38.9). 호칭(12자)과 말투(40자) 입력칸, 글자 수, 저장, 초기화, 샘플 버튼 줄, 상태 줄.
-- 값의 원천은 백엔드 저장소 하나다. 이 화면은 A.PersonaGet/Set/Clear(Core/Meta.lua)만 부르고 서버 검수 결과는 거울(WowAskDB.persona)로 받는다.
-- "보냄 != 저장됨": 저장 버튼은 PERSONA 프레임을 보낼 뿐이다. 서버가 받았는지는 다음 질문의 답 레코드로 확인되므로,
--   그 전에는 '전송함', 서버 값과 같아지면 '서버에 저장됨', 서버가 거부하면 거부 문구를 보여 준다(A.PersonaUnconfirmed / A.PersonaRejected).
-- Settings.lua 가 U.buildPersonaTab(parent) 를 부르고(parent 폭 540, 내용 높이 상한 384), 설정을 열거나 거울이 바뀔 때마다 U.refreshPersonaTab() 을 부른다.
local _, A = ...
local L = A.L
local U = A.ui
local K = U.kit
local call, makeText, makeFrame, makeButton, show, FONT, FONT_SMALL = K.call, K.makeText, K.makeFrame, K.makeButton, K.show, K.FONT, K.FONT_SMALL
local C = K.C

local PW = 540
local PAD = 12
local NAME_W, STYLE_W = 200, PW - 2 * PAD - 64   -- 입력칸 폭(오른쪽에 글자 수 칸 56 + 간격 8)
local EDIT_H = 22
local BTN_W, BTN_H, BTN_GAP = 100, 24, 8
local SAMPLE_COLS, SAMPLE_W, SAMPLE_ROW_H = 4, 120, 30
local SAMPLE_ROWS_MAX = 3                       -- 내용 높이 상한(384) 안에서 샘플 버튼 3줄(12개)까지
local Y_TITLE, Y_HINT = 10, 34
local Y_NAME_LABEL, Y_NAME_EDIT = 74, 92
local Y_STYLE_LABEL, Y_STYLE_EDIT = 122, 140
local Y_BTN = 176
local Y_STATUS = 210
local Y_SAMPLES = 252                           -- 상태 줄 두 줄(약 30px) 아래

-- 사전 점검 실패 문구(서버로 가지 않은 것). A.PersonaSet 의 반환 코드
local LOCAL_MSG = {
  newline = A.N("줄바꿈은 쓸 수 없습니다. 한 줄로 적어 주세요."),
  too_long = A.N("글자 수 한도를 넘었습니다."),
  empty = A.N("호칭이나 말투 중 하나는 적어 주세요."),
  send = A.N("지금은 보낼 수 없습니다. 게임 로그 기록이 켜져 있는지 확인해 주세요."),
}
local STATUS_DEFAULT = A.N("저장된 값이 없습니다. 기본 어투(존댓말 합쇼체)로 답합니다.")

local function colorize(fs, kind)
  local c = kind == "warn" and C.warn or kind == "ok" and C.ok or C.dim
  if c then call(fs, "SetTextColor", c[1], c[2], c[3]) end
end

local function editText(e)
  local ok, t = call(e, "GetText")
  return (ok and type(t) == "string") and t or ""
end

-- 프로그램이 칸을 채울 때는 '사용자가 고쳤다'로 세지 않는다(OnTextChanged 가 SetText 에도 불린다)
local function fill(e, text)
  U.personaFilling = true
  call(e, "SetText", text or "")
  U.personaFilling = false
end

local function updateCounters()
  local n, s = editText(U.personaName), editText(U.personaStyle)
  local nl, sl = A.Utf8Len(n), A.Utf8Len(s)
  call(U.personaNameCount, "SetText", nl .. "/" .. A.PERSONA_NAME_MAX)
  call(U.personaStyleCount, "SetText", sl .. "/" .. A.PERSONA_STYLE_MAX)
  colorize(U.personaNameCount, nl >= A.PERSONA_NAME_MAX and "warn" or "dim")
  colorize(U.personaStyleCount, sl >= A.PERSONA_STYLE_MAX and "warn" or "dim")
end

-- 상태 줄: (문구, 종류). 사전 점검 실패 > 서버 거부 > 전송함 > 서버에 저장됨 > 값 없음
local function statusLine()
  if U.personaLocal then return U.personaLocal, "warn" end
  local code, msg = A.PersonaRejected()
  if code then
    return L("저장하지 못했습니다. %s", (msg ~= "" and msg or L("내용을 바꿔 다시 시도해 주세요."))), "warn"   -- msg 는 서버가 준 거부 문구(그대로)
  end
  if A.PersonaUnconfirmed() then return L("전송함. 다음 질문의 답이 오면 서버에 저장됐는지 확인합니다."), "dim" end   -- 60초가 지나도 서버 확인 전에는 저장됨이라 하지 않는다
  local n, s = A.PersonaGet()
  if n ~= "" or s ~= "" then
    if U.personaDirty then return L("수정 중입니다. 저장하려면 저장 버튼을 누르세요."), "dim" end
    return L("서버에 저장됨. 다음 질문부터 적용됩니다."), "ok"
  end
  if U.personaDirty then return L("수정 중입니다. 저장하려면 저장 버튼을 누르세요."), "dim" end
  return L(STATUS_DEFAULT), "dim"
end

-- 설정을 열거나 거울이 바뀔 때마다. 사용자가 고치는 중이거나 방금 서버가 거부한 값은 입력칸에 그대로 둔다
function U.refreshPersonaTab()
  if not U.personaName then return end
  local _, _, rseq = A.PersonaRejected()
  if rseq ~= U.personaRejSeen then
    U.personaRejSeen = rseq
    if rseq then U.personaDirty = true end      -- 거부된 값은 서버에 없으므로 칸에서 지우지 않는다(고쳐서 다시 보내게)
  end
  local n, s = A.PersonaGet()
  if not U.personaDirty then
    fill(U.personaName, n)
    fill(U.personaStyle, s)
  elseif editText(U.personaName) == n and editText(U.personaStyle) == s then
    U.personaDirty = false                      -- 고친 값이 서버 값과 같아졌다
  end
  updateCounters()
  local text, kind = statusLine()
  call(U.personaStatus, "SetText", text)
  colorize(U.personaStatus, kind)
end

local function onEdited()
  if U.personaFilling then return end
  U.personaDirty = true
  U.personaLocal = nil
  U.refreshPersonaTab()
end

local function onSave()
  local ok, code = A.PersonaSet(editText(U.personaName), editText(U.personaStyle))
  if ok then
    U.personaLocal = nil
    U.personaDirty = false
  else
    U.personaLocal = L(LOCAL_MSG[code] or LOCAL_MSG.send)
    if code == "too_long" then
      U.personaLocal = L("글자 수 한도를 넘었습니다. 호칭 %d자, 말투 %d자까지입니다.", A.PERSONA_NAME_MAX, A.PERSONA_STYLE_MAX)
    end
  end
  U.refreshPersonaTab()
end

local function onClear()
  local ok, code = A.PersonaClear()
  if ok then
    U.personaLocal = nil
    U.personaDirty = false
  else
    U.personaLocal = L(LOCAL_MSG[code] or LOCAL_MSG.send)
  end
  U.refreshPersonaTab()
end

local function onSample(sm)
  fill(U.personaName, sm.name or "")
  fill(U.personaStyle, sm.style or "")
  U.personaDirty = true
  U.personaLocal = nil
  U.refreshPersonaTab()
end

local function makeEdit(parent, name, x, y, w, limit)
  local e = makeFrame("EditBox", name, parent, { "InputBoxTemplate", "BackdropTemplate" })
  if not e then return nil end
  call(e, "SetAutoFocus", false)
  call(e, "SetMaxLetters", limit)
  K.setFont(e, FONT, "ChatFontNormal")
  call(e, "SetSize", w, EDIT_H)
  call(e, "SetPoint", "TOPLEFT", parent, "TOPLEFT", x, -y)
  call(e, "SetScript", "OnTextChanged", onEdited)
  call(e, "SetScript", "OnEnterPressed", function() onSave() end)
  call(e, "SetScript", "OnEscapePressed", function(self) call(self, "ClearFocus") end)
  return e
end

local function label(parent, y, text)
  local t = makeText(parent, FONT_SMALL, "text")
  call(t, "SetPoint", "TOPLEFT", parent, "TOPLEFT", PAD, -y)
  call(t, "SetText", text)
  return t
end

-- 반환: 내용 높이(닫기 줄 제외). 샘플 버튼 줄이 있으면 그만큼 늘어난다
function U.buildPersonaTab(parent)
  local t = makeText(parent, FONT)
  call(t, "SetPoint", "TOPLEFT", parent, "TOPLEFT", PAD, -Y_TITLE)
  call(t, "SetText", L("페르소나"))
  local hint = makeText(parent, FONT_SMALL, "dim")
  call(hint, "SetPoint", "TOPLEFT", parent, "TOPLEFT", PAD, -Y_HINT)
  call(hint, "SetWidth", PW - 2 * PAD)
  call(hint, "SetWordWrap", true)
  call(hint, "SetText", L("와스크가 플레이어를 부를 이름과 답변 말투입니다. 지시가 아니라 취향이며, 대시보드와 같은 값을 씁니다."))

  label(parent, Y_NAME_LABEL, L("호칭"))
  U.personaName = makeEdit(parent, A.GName("PersonaName"), PAD, Y_NAME_EDIT, NAME_W, A.PERSONA_NAME_MAX)
  U.personaNameCount = makeText(parent, FONT_SMALL, "dim")
  call(U.personaNameCount, "SetPoint", "TOPLEFT", parent, "TOPLEFT", PAD + NAME_W + 8, -(Y_NAME_EDIT + 4))

  label(parent, Y_STYLE_LABEL, L("말투"))
  U.personaStyle = makeEdit(parent, A.GName("PersonaStyle"), PAD, Y_STYLE_EDIT, STYLE_W, A.PERSONA_STYLE_MAX)
  U.personaStyleCount = makeText(parent, FONT_SMALL, "dim")
  call(U.personaStyleCount, "SetPoint", "TOPLEFT", parent, "TOPLEFT", PAD + STYLE_W + 8, -(Y_STYLE_EDIT + 4))

  U.personaSave = makeButton(parent, A.GName("PersonaSave"), L("저장"), BTN_W, BTN_H)
  call(U.personaSave, "SetPoint", "TOPLEFT", parent, "TOPLEFT", PAD, -Y_BTN)
  call(U.personaSave, "SetScript", "OnClick", onSave)
  U.personaClear = makeButton(parent, A.GName("PersonaClear"), L("초기화"), BTN_W, BTN_H)
  call(U.personaClear, "SetPoint", "TOPLEFT", parent, "TOPLEFT", PAD + BTN_W + BTN_GAP, -Y_BTN)
  call(U.personaClear, "SetScript", "OnClick", onClear)

  U.personaStatus = makeText(parent, FONT_SMALL, "dim")
  call(U.personaStatus, "SetPoint", "TOPLEFT", parent, "TOPLEFT", PAD, -Y_STATUS)
  call(U.personaStatus, "SetWidth", PW - 2 * PAD)
  call(U.personaStatus, "SetWordWrap", true)

  -- 샘플 줄: 목록이 비어 있으면 만들지 않는다. 누르면 입력칸만 채우고 저장은 하지 않는다
  local h = Y_SAMPLES - 2
  U.personaSampleBtns = {}
  local list = type(A.PERSONA_SAMPLES) == "table" and A.PERSONA_SAMPLES or {}
  local n = math.min(#list, SAMPLE_COLS * SAMPLE_ROWS_MAX)
  if n > 0 then
    label(parent, Y_SAMPLES, L("샘플"))
    local top = Y_SAMPLES + 20
    for i = 1, n do
      local sm = list[i]
      local col, row = (i - 1) % SAMPLE_COLS, math.floor((i - 1) / SAMPLE_COLS)
      local b = makeButton(parent, A.GName("PersonaSample") .. i, sm.label and L(sm.label) or sm.name or "", SAMPLE_W, BTN_H)
      call(b, "SetPoint", "TOPLEFT", parent, "TOPLEFT", PAD + col * (SAMPLE_W + BTN_GAP), -(top + row * SAMPLE_ROW_H))
      call(b, "SetScript", "OnClick", function() onSample(sm) end)
      U.personaSampleBtns[i] = b
    end
    h = top + math.ceil(n / SAMPLE_COLS) * SAMPLE_ROW_H + 4
  end

  U.personaDirty, U.personaLocal = false, nil
  local _, _, rseq = A.PersonaRejected()
  U.personaRejSeen = rseq                         -- 열기 전에 온 거부는 칸을 건드리지 않는다
  U.refreshPersonaTab()
  return h
end
