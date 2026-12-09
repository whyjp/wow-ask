-- WowAsk Core/Onboard: 시작 안내(온보딩) 판정. 로그인 뒤 서비스와 모델 상태를 한 번 확인해 필요한 안내를 한 번만 띄운다. 계약 11 의 49절.
--   - 서비스 미연결: 안내 창(UI/OnboardDialog.lua)에 "서비스와 연결되어 있지 않습니다…" 와 설치 안내 주소(복사용 입력칸), 확인 버튼.
--   - 서비스 연결됨 + 연결된 구독(모델) 0개: 로그인 안내(와스크 서비스 창의 '모델 선택'에서 구독을 고르고 로그인).
--     단 서비스가 아직 상태를 확인하지 못한 구독이 있으면(응답의 `chk`, 로그아웃이 아니라 알 수 없음) 안내하지 않는다: CHECK_SEC 간격으로
--     최대 CHECK_MAX 번 다시 묻고, 그래도 확인 중이면 이번 세션은 조용히 보류한다. 로그인 안내는 모든 구독이 확정적으로 연결되지 않았을 때만 뜬다.
-- 새 신호를 만들지 않는다: 이미 있는 `SEL get`(계약 47)을 로그인 뒤 한 번 보내 응답이 없으면 미연결, 있으면 응답의 구독 목록으로 0개를 판정한다.
--   응답이 없는 이유가 서비스 꺼짐이든 SEL 을 모르는 구버전이든 같아 보이므로, 이 세션에 서비스가 이미 응답한 적이 있으면(A.ServiceConn() == "connected",
--   예: 제목 수집 확인 CP 의 응답) 미연결로 보지 않는다.
-- 규칙: 안내 종류마다 세션당 한 번(창을 띄운 때 표시. 확인·ESC·X 로 닫아도 같다), 안내 창은 하나뿐이라 두 안내가 겹치지 않는다.
--   질문 중·전투 중·다른 안내가 열려 있으면 띄우지 않고 RETRY_SEC 뒤에 다시 본다(최대 RETRY_MAX 번, 넘으면 이번 세션은 포기).
--   서비스가 나중에 연결돼도 열린 안내를 닫거나 다시 띄우지 않는다. /reload 는 새 세션이라 다시 판정한다.
-- 이 파일과 UI/OnboardDialog.lua 는 TOC 에 새로 추가된 파일이라 /reload 만으로는 로드되지 않는다(클라이언트 재시작). 없으면 안내만 빠진다(Core/Main.lua 가 함수 유무를 본다).
local _, A = ...
local S = A.state
local L = A.L

A.ONBOARD = {
  ENABLED = true,    -- 시험의 mock 이 false 로 끈다(자동 확인이 슬롯을 1~2칸 써서 기존 시나리오의 슬롯 번호가 밀린다)
  PROBE_DELAY = 20,  -- HELLO 뒤 SEL 확인까지(초). 제목 수집 확인(CP, HELLO 12초 뒤, 늦어도 17초에 끝)과 예약 슬롯 읽기가 겹치지 않는 시각
  RETRY_SEC = 10,    -- 질문 중·전투 중 등으로 미룬 확인을 다시 보기까지(초)
  RETRY_MAX = 6,     -- 미룸 횟수 상한
  CHECK_SEC = 20,    -- 서비스가 구독 상태를 아직 확인하지 못했을 때(확인 중) 다시 묻기까지(초). 서비스의 백그라운드 확인은 몇 초 안에 끝난다
  CHECK_MAX = 4,     -- 확인 중 재조회 횟수 상한(미룸 횟수 RETRY_MAX 와 따로 센다. 넘으면 이번 세션은 조용히 보류)
}
local K = A.ONBOARD

local O = { shown = {}, tries = 0, checkTries = 0, scheduled = false }
A.onboard = O

---------------------------------------------------------------------------
-- 문구 (한국어 원문, 화면은 A.L). 영어는 Locale/En_UI.lua.
---------------------------------------------------------------------------
local DOWN = {
  title = A.N("와스크 서비스 연결 안 됨"),
  lines = { A.N("서비스와 연결되어 있지 않습니다. 서비스를 설치하거나 서비스를 실행하셔야 합니다.") },
  urlLabel = A.N("서비스 설치 안내 주소"),
  hint = A.N("입력칸을 눌러 Ctrl+C 로 복사한 뒤 브라우저에 붙여 넣으세요. 게임 안에서는 링크를 열 수 없습니다."),
}
local LOGIN = {
  title = A.N("연결된 모델이 없습니다"),
  lines = {
    A.N("서비스는 연결되었지만 로그인된 모델이 없습니다."),
    A.N("1. 와스크 서비스 창(트레이 아이콘의 '모델 선택…' 또는 대시보드의 '모델 선택' 탭)을 엽니다."),
    A.N("2. 사용할 구독을 고르고 로그인합니다."),
    A.N("3. 연결이 확인되면 게임에서 질문하세요."),
  },
}
A.ONBOARD_TEXT = { down = DOWN, login = LOGIN }   -- 시험이 문구를 대조한다

---------------------------------------------------------------------------
-- 띄우기: 안내 종류별 1회, 방해 금지(질문 중, 전투 중, 다른 안내 열림)
---------------------------------------------------------------------------
local function dialogReady()
  return type(A.OnboardDialogShow) == "function" and type(A.OnboardDialogOpen) == "function"
end

-- 지금 방해해도 되는가
local function quiet()
  if S.busy then return false end
  if type(A.InCombat) == "function" and A.InCombat() then return false end
  if A.OnboardDialogOpen() then return false end
  return true
end

local function show(kind)
  local t = (kind == "down") and DOWN or LOGIN
  local lines = {}
  for i, ln in ipairs(t.lines) do lines[i] = L(ln) end
  local spec = { kind = kind, title = L(t.title), lines = lines }
  if kind == "down" then
    spec.url = (A.INFO and A.INFO.installUrl) or ""
    spec.urlLabel = L(t.urlLabel)
    spec.hint = L(t.hint)
  end
  O.shown[kind] = true   -- 띄운 때 표시한다: 확인·ESC·X 어느 쪽으로 닫아도 다시 띄우지 않는다
  return A.OnboardDialogShow(spec)
end

-- 마지막 확인 결과 res({ ok, why, rec })로 지금 필요한 안내를 정한다. 반환: "down" | "login" | nil(안내 없음) | "wait"(나중에 다시 본다)
-- | "checking"(서비스가 구독 상태를 아직 확인하지 못했다: 로그아웃과 다르므로 안내하지 않고 일정 간격으로 다시 묻는다)
function A.OnboardVerdict(res)
  if type(res) ~= "table" then return "wait" end
  if res.ok then
    local rec = res.rec
    if type(rec) == "table" and A.SelLinkedCount(rec) == 0 then
      if A.SelCheckingCount(rec) > 0 then return "checking" end
      return "login"
    end
    return nil
  end
  if res.why == "noresp" then
    if A.ServiceConn() == "connected" then return nil end   -- 서비스는 살아 있다(SEL 을 모르는 구버전): 판정할 수 없다
    return "down"
  end
  return "wait"   -- lost, bad 등: 판정할 근거가 없다
end

local function retry(fn)
  if O.tries >= K.RETRY_MAX then return false end
  O.tries = O.tries + 1
  A.After(K.RETRY_SEC, fn)
  return true
end

-- 미룬 사이에 상황이 바뀌었을 수 있어 띄우기 직전에 필요한지 다시 본다(서비스가 그새 연결됐거나, 로그인했거나)
local function stillNeeded(kind)
  if kind == "down" then return A.ServiceConn() ~= "connected" end
  local sel, stale = A.SelCurrent()
  return A.ServiceConn() == "connected" and sel ~= nil and not stale and A.SelLinkedCount(sel) == 0 and A.SelCheckingCount(sel) == 0
end

local function present(kind)
  if O.shown[kind] or not dialogReady() then return end
  if not stillNeeded(kind) then return end
  if not quiet() then retry(function() present(kind) end); return end
  show(kind)
end
A.OnboardPresent = present   -- 시험용 진입점: 판정이 정해진 안내를 방해 금지 규칙으로 띄운다

-- 확인 중 재조회: 미룸(retry)과 별도 횟수. 다 쓰면 더 묻지 않고 안내도 하지 않는다
local probe
local function recheck()
  if O.checkTries >= K.CHECK_MAX then return false end
  O.checkTries = O.checkTries + 1
  A.After(K.CHECK_SEC, probe)
  return true
end

function probe()
  if not K.ENABLED then return end
  local ok, why = A.SelRequest("get", nil, nil, function(res)
    local v = A.OnboardVerdict(res)
    if v == "down" or v == "login" then present(v)
    elseif v == "checking" then recheck()
    elseif v == "wait" then retry(probe) end
  end)
  if not ok and why ~= "send" then retry(probe) end   -- 질문 중, 수집 확인 중, 진행 중, 슬롯 부족, 응답 없음 쉬는 중: 나중에 다시. 전송 수단이 없으면(send) 안내할 수 없다
end

-- HELLO 직후(Core/Main.lua) 부른다: 확인 시각 예약. 세션당 한 번.
function A.OnboardSchedule()
  if not K.ENABLED or O.scheduled then return false end
  O.scheduled = true
  A.After(K.PROBE_DELAY, probe)
  return true
end
