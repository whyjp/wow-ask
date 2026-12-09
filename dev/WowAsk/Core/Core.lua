-- WowAsk Core: 안전 접근, 시계, 이스케이프, 프레임 전송(C_Log + pump), 타이머.
-- 계약: docs/11-mvp-contract.md 2~3절. PoC 애드온에 의존하지 않는다.
-- 이름(docs/36c 14절): 모든 파일은 WoW 가 애드온마다 주는 이름 공간(`local _, A = ...`)을 쓰고, 변형별 이름은 이 한 곳에서
-- 애드온 폴더 이름으로 정한다. 폴더 이름 끝이 `-dev` 이면 dev(WowAsk-dev), 아니면 정식(WowAsk).
local ADDON, A = ...
if type(ADDON) ~= "string" then ADDON = "WowAsk" end   -- WoW 밖(생성 도구)에서 읽을 때
if type(A) ~= "table" then A = {} end
local DEV = string.sub(ADDON, -4) == "-dev"
A.ADDON = ADDON
A.VARIANT = DEV and "dev" or "prod"
A.GLOBAL = DEV and "WowAskDev" or "WowAsk"        -- 전역 표 이름(하이픈은 Lua 식별자에 쓸 수 없다)
A.SV = A.GLOBAL .. "DB"                            -- SavedVariables(TOC 의 ## SavedVariables 와 같아야 한다)
A.SLOT_PREFIX = A.GLOBAL .. "Slot"                 -- 슬롯 애드온 WowAskSlot001.. / WowAskDevSlot001..
A.SLOT_DATA = A.GLOBAL .. "SlotData"               -- 슬롯 Data.lua 가 채우는 전역 표
A.MARKER = DEV and "WFD|1|" or "WFA|1|"            -- General.log 프레임 표지: 두 변형이 같은 로그에 쓰므로 갈라 읽는다
A.NAME_TAG = DEV and " (dev)" or ""                -- 화면에 보이는 이름 "와스크" 옆의 변형 표시. dev(WowAsk-dev)에서만 붙고 정식은 빈 글이다(애드온 목록 제목의 꼬리는 배포 도구가 TOC 에 쓴다)
A.SLASH_KEY = string.upper(A.GLOBAL)
A.SLASH_CMDS = DEV and { "/waskdev", "/wfd" } or { "/wowfask", "/wask", "/wfa", "/와스크" }   -- 한글 별칭은 지원되는 클라이언트에서만
A.ADDON_PATH = "Interface\\AddOns\\" .. ADDON .. "\\"
function A.GName(suffix) return A.GLOBAL .. suffix end   -- 이름 붙은 프레임 등 전역 이름
_G[A.GLOBAL] = A                                    -- 매크로·/dump·개발 도구가 찾는 공개 전역

A.VERSION = "0.0.4"    -- TOC ## Version 과 같은 값(tools/bump_version.py 가 함께 올린다)
A.SLOT_COUNT = 256   -- 계약 18.1: 슬롯 풀 256 (A.SLOT_PREFIX .. 001..256)
-- 슬롯 윈도우 (한 곳에서 관리): 백엔드가 응답을 쓰는 칸 수. 애드온은 크기를 가정하지 않고(empty/다른 qid 면 다음 칸)
-- 다음 질의는 "읽은 가장 큰 슬롯 + 1" 부터 시작한다(잔여 칸 재사용). 상수는 문서·테스트 기준값.
A.WINDOW_SINGLE = 12   -- 프리셋/캐시 적중 단일 답 (계약 4절)
A.WINDOW_MULTI = 48    -- ask 질의 (25.4: 백엔드 slot..slot+47, 256에서 잘림; 2~300초 폴링 약 45회)
A.WINDOW = A.WINDOW_SINGLE
A.PUMP_LINES = 14
A.PUMP_LEN = 3900          -- PUMP payload("n=<i>;pad=...") 바이트 수
-- 소리 번호(이 표 한 곳). 음원 파일은 저장소와 애드온에 넣지 않고 번호로만 재생한다(블리자드 자산 비동봉).
A.SOUND = {
  answerDone = 558127,   -- 답변 완료 알림음: fileDataID, sound/creature/peasant/ 계열 12개 중 11번째. 진영과 무관한 단일 음원(진영별 분기 없음)
  channel = "Master",    -- 재생 채널
  fallbackKit = 878,     -- PlaySoundFile 이 재생하지 못할 때(false): SOUNDKIT.IG_QUEST_LIST_COMPLETE (퀘스트 완료음)
}
-- 폴링 시각은 적응형: Query/Query.lua 의 A.PollTimes()

---------------------------------------------------------------------------
-- 안전 접근
---------------------------------------------------------------------------
function A.G(name)
  local ok, v = pcall(function() return _G[name] end)
  if ok then return v end
  return nil
end

-- 점 경로 조회: "C_Map.GetBestMapForUnit"
function A.Lookup(path)
  local cur = _G
  for part in string.gmatch(path, "[^%.]+") do
    if type(cur) ~= "table" then return nil end
    local ok, v = pcall(function() return cur[part] end)
    if not ok then return nil end
    cur = v
  end
  return cur
end

-- 점 경로 함수 호출 + 필터
function A.CallP(path, ...)
  local f = A.Lookup(path)
  if type(f) ~= "function" then return false, "missing " .. path end
  return A.Filter(pcall(f, ...))
end

-- 시크릿 값 (계약 10절): issecretvalue(v) 가 참이거나 canaccessvalue(v) 가 거짓이면 읽을 수 없는 값.
-- 함수가 없으면 통과. 검사 자체도 pcall.
function A.Pub(v)
  if v == nil then return true end
  local isf = A.G("issecretvalue")
  if type(isf) == "function" then
    local ok, r = pcall(isf, v)
    if not ok or r then return false end
  end
  local caf = A.G("canaccessvalue")
  if type(caf) == "function" then
    local ok, r = pcall(caf, v)
    if not ok or not r then return false end
  end
  return true
end

local unpack = unpack or table.unpack

-- pcall 결과 필터: 성공이면 읽을 수 없는 반환값을 nil 로 바꾼다
function A.Filter(ok, ...)
  if not ok then return false, ... end
  local n = select("#", ...)
  if n == 0 then return true end
  local t = { ... }
  for i = 1, n do
    if not A.Pub(t[i]) then t[i] = nil end
  end
  return true, unpack(t, 1, n)
end

-- 전역 함수 호출 + 반환값 필터. 반환: ok, ...
function A.CallG(name, ...)
  local f = A.G(name)
  if type(f) ~= "function" then return false, "missing " .. name end
  return A.Filter(pcall(f, ...))
end

-- 테이블 필드 안전 읽기 (읽을 수 없으면 nil)
function A.Field(t, k)
  if type(t) ~= "table" then return nil end
  local ok, v = pcall(function() return t[k] end)
  if ok and A.Pub(v) then return v end
  return nil
end

---------------------------------------------------------------------------
-- 시계
---------------------------------------------------------------------------
function A.Now()
  local ok, v = A.CallG("GetTime")
  if ok and type(v) == "number" then return v end
  return 0
end

function A.Epoch()
  local ok, v = A.CallG("time")
  if ok and type(v) == "number" then return v end
  return 0
end

function A.Ms()
  local ok, v = A.CallG("debugprofilestop")
  if ok and type(v) == "number" then return v end
  return A.Now() * 1000
end

---------------------------------------------------------------------------
-- 이스케이프 (PoC 규약과 동일). CR 은 줄 분리 방지를 위해 %0A 로 보낸다.
---------------------------------------------------------------------------
local ESC = { ["%"]="%25", [";"]="%3B", ["="]="%3D", ["|"]="%7C", ["\n"]="%0A", ["\r"]="%0A" }
function A.Escape(v)
  local s
  if v == nil then s = "" elseif v == true then s = "1" elseif v == false then s = "0"
  elseif type(v) == "number" then
    if v == math.floor(v) and v > -1e15 and v < 1e15 then s = string.format("%d", v) else s = string.format("%.3f", v) end
  else s = tostring(v) end
  return (string.gsub(s, "[%%;=|\n\r]", ESC))
end

-- fields: { {k,v}, ... } 순서 유지
function A.BuildPayload(fields)
  local parts = {}
  for i = 1, #fields do
    parts[#parts+1] = A.Escape(fields[i][1]) .. "=" .. A.Escape(fields[i][2])
  end
  return table.concat(parts, ";")
end

---------------------------------------------------------------------------
-- 세션 id (8자 영숫자)
---------------------------------------------------------------------------
local ALNUM = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
function A.MakeSid()
  local seed = math.floor((A.Ms() * 1000) % 2147483647) + A.Epoch()
  local rnd = math.random
  local out = {}
  for i = 1, 8 do
    local r
    local ok, v = pcall(rnd, 1, 62)
    if ok and type(v) == "number" then r = v else r = 1 end
    -- math.random 시드를 바꿀 수 없을 때를 대비해 시계 값을 섞는다
    seed = (seed * 1103515245 + 12345) % 2147483648
    r = ((r - 1 + seed) % 62) + 1
    out[i] = string.sub(ALNUM, r, r)
  end
  return table.concat(out)
end

---------------------------------------------------------------------------
-- 전송
---------------------------------------------------------------------------
A.sid = nil
A.seq = 0
A.sent = { frames = 0, pump = 0, fail = 0 }

function A.LogLine(line)
  local C = A.G("C_Log")
  if type(C) ~= "table" or type(C.LogMessage) ~= "function" then return false, "no C_Log.LogMessage" end
  local ok, err = pcall(C.LogMessage, line)
  if not ok then A.sent.fail = A.sent.fail + 1; return false, tostring(err) end
  return true
end

function A.CanSend()
  local C = A.G("C_Log")
  return type(C) == "table" and type(C.LogMessage) == "function"
end

function A.EnsureSid()
  if not A.sid then A.sid = A.MakeSid() end
  return A.sid
end

-- WFA|1|<sid>|<seq>|<kind>|<payload>
function A.Emit(kind, fields)
  A.EnsureSid()
  A.seq = A.seq + 1
  local line = A.MARKER .. A.sid .. "|" .. A.seq .. "|" .. kind .. "|" .. A.BuildPayload(fields or {})
  local ok, err = A.LogLine(line)
  if ok then A.sent.frames = A.sent.frames + 1 end
  return ok, err, line
end

-- pump: 14줄, 각 줄 payload "n=<i>;pad=xxx..." 가 정확히 PUMP_LEN 바이트
function A.Pump()
  A.EnsureSid()
  local n = 0
  for i = 1, A.PUMP_LINES do
    A.seq = A.seq + 1
    local head = "n=" .. i .. ";pad="
    local payload = head .. string.rep("x", A.PUMP_LEN - string.len(head))
    local ok = A.LogLine(A.MARKER .. A.sid .. "|" .. A.seq .. "|PUMP|" .. payload)
    if ok then n = n + 1 end
  end
  A.sent.pump = A.sent.pump + n
  return n
end

---------------------------------------------------------------------------
-- 타이머: C_Timer 우선, 없으면 OnUpdate 대체
---------------------------------------------------------------------------
local fallbackQueue = {}
local fallbackFrame

local function fallbackAfter(sec, fn)
  if not fallbackFrame then
    local ok, f = A.CallG("CreateFrame", "Frame")
    if not ok or not f then return false end
    fallbackFrame = f
    pcall(f.SetScript, f, "OnUpdate", function()
      local now = A.Now()
      local snap = fallbackQueue
      fallbackQueue = {}
      for i = 1, #snap do
        if snap[i].at <= now then pcall(snap[i].fn) else fallbackQueue[#fallbackQueue+1] = snap[i] end
      end
    end)
  end
  fallbackQueue[#fallbackQueue+1] = { at = A.Now() + (sec or 0), fn = fn }
  return true
end

function A.After(sec, fn)
  local wrapped = function()
    local ok, err = pcall(fn)
    if not ok then A.ReportError(err) end
  end
  local CT = A.G("C_Timer")
  if type(CT) == "table" and type(CT.After) == "function" then
    if pcall(CT.After, sec, wrapped) then return true end
  end
  return fallbackAfter(sec, wrapped)
end

---------------------------------------------------------------------------
-- UI 층 순서 (strata / level). 모든 UI 프레임의 기준은 이 표 한 곳. README "UI 층 순서" 참고.
-- 규칙: 프레임 level = 층 level + offset. 층에 등록되지 않은 하위 프레임(템플릿이 만든 것 포함)은 부모 level+1
-- 로 재귀 설정한다. 층 사이 간격(10)은 한 층 안의 최대 깊이보다 커야 한다(대화 층: 스크롤 0, 내용 +1, 말풍선 +2,
-- 말풍선의 하위 +3). 오버레이(설정 창)와 가림막은 strata 를 한 단계 위로 올려 level 이 흔들려도 대화 위에 있다.
---------------------------------------------------------------------------
A.Z = {
  launcher = { strata = "MEDIUM", level = 10 },            -- 실행 아이콘 (UIParent 직속)
  window   = { strata = "DIALOG", level = 10 },            -- 메인 창 배경
  chat     = { strata = "DIALOG", level = 20 },            -- 대화 스크롤(+0), 내용(+1), 말풍선/아바타/참조 칩/링크(+2~)
  controls = { strata = "DIALOG", level = 30 },            -- 입력, 전송, 추천 칩, 옵션 체크, i 버튼
  float    = { strata = "DIALOG", level = 40 },            -- '↓ 새 답변' (대화 영역 위에 뜸)
  alert    = { strata = "DIALOG", level = 42 },            -- 슬롯 소진 복구 버튼
  grip     = { strata = "DIALOG", level = 44 },            -- 크기 조절 손잡이
  picker   = { strata = "DIALOG", level = 46 },            -- 퀘스트 고르기: 바깥 클릭 받이(+0), 목록 팝업(+1), 목록 항목(+2)
  header   = { strata = "DIALOG", level = 50 },            -- 제목 줄(+0), 설정/투명 모드/X(+1)
  popup    = { strata = "DIALOG", level = 60 },            -- 답변 팝업(창을 닫았을 때): 바탕(+0), 스크롤(+1), 내용(+2), 말풍선(+3~), 제목 줄(+20), 제목 줄 버튼(+21)
  modal    = { strata = "FULLSCREEN_DIALOG", level = 10 }, -- 설정 창 가림막 (헤더 아래 창 전체, 마우스·휠 흡수)
  overlay  = { strata = "FULLSCREEN_DIALOG", level = 20 }, -- 설정 창(기억 탭 포함, +0)과 그 자식(+1~)
  tooltip  = { strata = "TOOLTIP" },                       -- GameTooltip (클라이언트 기본값, 건드리지 않음)
}
A.zFrames = {}   -- ApplyZ 를 거친 프레임 (적용 순서 = 생성 순서; ReapplyZ 가 같은 순서로 다시 적용)

local function zSet(frame, strata, level)
  pcall(function() frame:SetFrameStrata(strata) end)
  if level then pcall(function() frame:SetFrameLevel(level) end) end
end

-- 층이 없는 하위 프레임만 부모 level+1 로 (부모 SetFrameLevel 은 자식에게 전파되지 않는다)
local function zChildren(frame, strata, level)
  local ok, kids = pcall(function() return { frame:GetChildren() } end)
  if not ok or type(kids) ~= "table" then return end
  for _, c in ipairs(kids) do
    local okz, tag = pcall(function() return c.waZ end)
    if okz and tag == nil then
      zSet(c, strata, level + 1)
      zChildren(c, strata, level + 1)
    end
  end
end

-- frame 을 layer 층(offset 만큼 위)에 둔다. 반환: 적용한 level (실패 nil)
function A.ApplyZ(frame, layer, offset)
  local z = A.Z[layer]
  if frame == nil or not z or not z.level then return nil end
  offset = offset or 0
  local okt, tag = pcall(function() return frame.waZ end)
  if not okt then return nil end
  if tag == nil then A.zFrames[#A.zFrames+1] = frame end
  pcall(function() frame.waZ = { layer = layer, offset = offset } end)
  local level = z.level + offset
  zSet(frame, z.strata, level)
  zChildren(frame, z.strata, level)
  return level
end

-- 등록된 모든 프레임에 층을 다시 적용 (창/패널이 열릴 때: 클라이언트가 level 을 바꿔 놓았어도 복구)
function A.ReapplyZ()
  for _, f in ipairs(A.zFrames) do
    local ok, tag = pcall(function() return f.waZ end)
    if ok and type(tag) == "table" then A.ApplyZ(f, tag.layer, tag.offset) end
  end
end

A.errors = {}
function A.ReportError(err)
  local e = tostring(err)
  A.errors[#A.errors+1] = e
  if #A.errors > 20 then table.remove(A.errors, 1) end
  local db = A.G(A.SV)
  if type(db) == "table" then db.lastError = e end
end

function A.Print(msg)
  local cf = A.G("DEFAULT_CHAT_FRAME")
  if cf and type(cf.AddMessage) == "function" then
    local name = type(A.L) == "function" and A.L("와스크") or "와스크"   -- Core 는 Locale 보다 먼저 로드된다(호출 때 찾는다)
    pcall(cf.AddMessage, cf, "|cff66ccff" .. name .. A.NAME_TAG .. "|r " .. tostring(msg))
  end
end
