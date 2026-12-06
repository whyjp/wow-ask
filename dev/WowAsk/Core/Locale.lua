-- WowAsk Core/Locale: 화면 문구 언어(한국어/영어). 키는 한국어 원문이고, 한국어이면 원문을 그대로 쓰고 영어이면 A.EN 표에서 찾는다(없으면 원문).
-- 언어 결정: WowAskDB.lang = "ko" | "en" 이면 그 값, 없으면(자동) 클라이언트 로케일이 koKR 일 때 ko, 그 밖에는 en.
-- SavedVariables 는 파일이 로드된 뒤(ADDON_LOADED)에야 생기므로, 파일 맨 위(모듈 수준)에서 L() 을 부르지 않는다.
-- 모듈 수준 표에는 한국어 원문(키)만 담고 만들 때/그릴 때 A.L() 로 바꾼다.
-- 번역하는 것은 화면에 보이는 글뿐이다. 프레임 전송(A.Emit), 슬래시 낱말, intent id, 저장 키는 언어와 무관하다.
-- A.IsKo()(Chat/Refs.lua)는 클라이언트 자료(이름)의 언어이고 이 설정을 따르지 않는다.
local _, A = ...

A.EN = A.EN or {}   -- { [한국어 원문] = 영어 }. 항목은 Locale/En*.lua 가 채운다.
A.LANGS = { "ko", "en" }

-- 저장값이 유효하면 그 값, 아니면 nil(자동)
function A.LangSetting()
  local db = A.G(A.SV)
  if type(db) == "table" and (db.lang == "ko" or db.lang == "en") then return db.lang end
  return nil
end

-- 지금 쓰는 화면 언어: "ko" | "en"
function A.Lang()
  local s = A.LangSetting()
  if s then return s end
  local ok, loc = A.CallG("GetLocale")
  if not ok or loc == nil then return "ko" end   -- 로케일을 읽을 수 없으면 원래 언어(한국어)
  if loc == "koKR" then return "ko" end
  return "en"
end

-- 번역. A.L("원문") -> 문자열, A.L("원문 %s", x) -> string.format 결과(번역문이 형식을 못 맞추면 번역하지 않은 원문으로 만든다)
-- 안내 문구의 슬래시 명령을 지금 변형의 명령으로(docs/36c 14.2). 정식은 그대로, dev 는 /wask -> /waskdev, /wfa -> /wfd.
-- 번역 키(한국어 원문)는 정식 명령으로 두고 보일 때만 바꾼다.
function A.SlashText(s)
  if A.VARIANT ~= "dev" or type(s) ~= "string" then return s end
  s = string.gsub(s, "/wask", A.SLASH_CMDS[1])
  s = string.gsub(s, "/wfa", A.SLASH_CMDS[2])
  return s
end

local function lookup(s, ...)
  local out = s
  if A.Lang() == "en" then
    local e = A.EN[s]
    if type(e) == "string" and e ~= "" then out = e end
  end
  if select("#", ...) > 0 then
    local ok, r = pcall(string.format, out, ...)
    if ok then return r end
    ok, r = pcall(string.format, s, ...)
    if ok then return r end
  end
  return out
end

function A.L(s, ...)
  return A.SlashText(lookup(s, ...))
end

-- 번역 대상 표시(gettext 의 noop): 모듈 수준 표에 원문을 담을 때 쓰고, 화면에 낼 때 A.L(값) 으로 바꾼다. 원문을 그대로 돌려준다.
function A.N(s) return s end

-- 언어 저장: "ko" | "en" | "auto"(저장값 지움). 반환: 저장했는지
function A.SetLangSetting(v)
  local db = A.DB()
  if v == "ko" or v == "en" then db.lang = v
  elseif v == "auto" then db.lang = nil
  else return false end
  return true
end

-- 언어 이름은 그 언어로 쓴다(지금 언어를 몰라도 고를 수 있게)
A.LANG_NAME = { ko = "한국어", en = "English" }
