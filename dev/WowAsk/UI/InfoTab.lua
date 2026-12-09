-- WowAsk UI/InfoTab: 설정 창의 정보 탭 본문(읽기 전용). 항목: 이름, 버전(빌드 리비전 포함), 개발자, GitHub 저장소, CurseForge. 값은 Core/Info.lua(A.INFO), A.VERSION, A.BUILD(Core/BuildInfo.lua, 생성)에서 온다.
-- 게임 안에서는 링크를 열 수 없으므로 이메일과 주소는 읽기 전용 입력칸에 넣어 눌러서 Ctrl+C 로 복사하게 한다(K.lockEdit, 라이선스 탭과 같은 부품).
-- 주소가 없으면(http 로 시작하지 않으면) 입력칸 대신 글자만 보인다: 저장소는 '준비 중', CurseForge 는 '아직 없음'(주소를 비웠을 때).
-- 설정 창이 만든 본문 프레임(parent)에 채우고 내용 높이(닫기 줄 제외)를 돌려준다. 가림막, ESC, 닫기 버튼은 설정 창이 맡는다.
local _, A = ...
local L = A.L
local U = A.ui
local K = U.kit
local call, makeText, makeFrame, show = K.call, K.makeText, K.makeFrame, K.show
local FONT, FONT_SMALL = K.FONT, K.FONT_SMALL

local PW = 540                       -- 설정 창 폭(Settings.lua 와 같음)
local LABEL_X, VALUE_X = 12, 112
local VALUE_W = PW - VALUE_X - 12
local ROW_Y0, ROW_PITCH = 40, 40
local SOON = A.N("준비 중")
local NONE = A.N("아직 없음")
local PRIVACY_H = 104             -- 데이터 안내 카드 높이(작은 글꼴로 6줄 안팎). 탭 전체 높이가 Settings 의 PERSONA_MAX_H(384) 안에 들어와야 한다

-- 줄 정의(위에서 아래). kind: text = 글자만, copy = 복사용 입력칸(값이 있을 때), url = 주소가 http 로 시작할 때만 입력칸. empty = 주소가 없을 때 보이는 글자(기본 준비 중)
local ROWS = {
  { key = "name", label = A.N("이름"), kind = "text" },
  { key = "version", label = A.N("버전"), kind = "text" },
  { key = "developer", label = A.N("개발자"), kind = "copy" },
  { key = "repo", label = "GitHub", kind = "url" },
  { key = "curse", label = "CurseForge", kind = "url", empty = NONE },
}

local function valueOf(key)
  local I = A.INFO or {}
  if key == "name" then return I.name and (L(I.name) .. A.NAME_TAG) or "" end   -- dev 변형만 이름 뒤에 (dev)
  if key == "version" then   -- 예: 0.0.1 · 빌드 a1b2c3d (지금 로드된 애드온 코드의 빌드 리비전)
    local v = tostring(A.VERSION or "")
    if type(A.BUILD) == "string" and A.BUILD ~= "" then v = L("%s · 빌드 %s", v, A.BUILD) end
    return v
  end
  if key == "developer" then return I.developer or "" end
  if key == "repo" then return I.repoUrl or "" end
  if key == "curse" then return I.curseUrl or "" end
  return ""
end

local function isUrl(v) return type(v) == "string" and string.sub(v, 1, 4) == "http" end

function U.buildInfoTab(body)
  local t = makeText(body, FONT)
  call(t, "SetPoint", "TOPLEFT", body, "TOPLEFT", 12, -10)
  call(t, "SetText", L("와스크 정보"))
  U.infoRows = {}
  for i, def in ipairs(ROWS) do
    local y = ROW_Y0 + (i - 1) * ROW_PITCH
    local r = { key = def.key, kind = def.kind, empty = def.empty or SOON }
    r.label = makeText(body, FONT_SMALL, "dim")
    call(r.label, "SetPoint", "TOPLEFT", body, "TOPLEFT", LABEL_X, -(y + 2))
    call(r.label, "SetText", L(def.label))
    r.text = makeText(body, FONT_SMALL, "text")
    call(r.text, "SetPoint", "TOPLEFT", body, "TOPLEFT", VALUE_X, -(y + 2))
    call(r.text, "SetWidth", VALUE_W)
    call(r.text, "SetWordWrap", false)
    if def.kind ~= "text" then
      r.edit = makeFrame("EditBox", nil, body, { "InputBoxTemplate", "BackdropTemplate" })
      call(r.edit, "SetSize", VALUE_W, 18)
      call(r.edit, "SetPoint", "TOPLEFT", body, "TOPLEFT", VALUE_X, -y)
      K.lockEdit(r.edit, 200)
    end
    U.infoRows[i] = r
  end
  local n = makeText(body, FONT_SMALL, "dim")
  call(n, "SetPoint", "TOPLEFT", body, "TOPLEFT", 12, -(ROW_Y0 + #ROWS * ROW_PITCH + 4))
  call(n, "SetWidth", PW - 24)
  call(n, "SetWordWrap", true)
  call(n, "SetText", L("이메일과 주소는 입력칸을 눌러 Ctrl+C 로 복사합니다. 게임 안에서는 링크를 열 수 없습니다."))
  -- 데이터 안내 카드(보안 고지): 문구는 Core/Info.lua 의 A.PRIVACY_NOTE
  local card = makeFrame("Frame", nil, body, { "BackdropTemplate" })
  U.infoPrivacyCard = card
  local cy = ROW_Y0 + #ROWS * ROW_PITCH + 4 + 30
  call(card, "SetSize", PW - 24, PRIVACY_H)
  call(card, "SetPoint", "TOPLEFT", body, "TOPLEFT", 12, -cy)
  K.backdrop(card, "panelBg", "border")
  local pt = makeText(card, FONT_SMALL, "text")
  U.infoPrivacy = pt
  call(pt, "SetPoint", "TOPLEFT", card, "TOPLEFT", 8, -6)
  call(pt, "SetWidth", PW - 24 - 16)
  call(pt, "SetWordWrap", true)
  call(pt, "SetText", A.PRIVACY_NOTE and L(A.PRIVACY_NOTE) or "")
  U.refreshInfoTab()
  U.infoTabH = cy + PRIVACY_H + 4
  return U.infoTabH
end

function U.refreshInfoTab()
  for _, r in ipairs(U.infoRows or {}) do
    local v = valueOf(r.key)
    local copy = r.edit ~= nil and ((r.kind == "url" and isUrl(v)) or (r.kind == "copy" and v ~= ""))
    if copy then
      K.setLocked(r.edit, v)
      call(r.text, "SetText", "")
    else
      call(r.text, "SetText", (v ~= "" and r.kind ~= "url") and v or L(r.empty))
    end
    show(r.edit, copy)
    show(r.text, not copy)
  end
end
