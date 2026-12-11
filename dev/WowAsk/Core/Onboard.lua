-- WowAsk Core/Onboard: 서비스 연결 확인과 안내(노티). 계약 11 의 49절.
-- 확인과 안내는 나뉜다. 확인은 백그라운드에서 한 번 해 두고(A.OnboardSchedule, 로그인 BG_DELAY 초 뒤, 알리지 않는다) 결과를 연결 플래그에 적어 두며,
-- 안내는 메인 창이 열릴 때 그 플래그를 보고 정한다.
--   연결 플래그 A.onboard.link: "not-check"(아직 확인하지 않음) → "off"(확인했고 연결 안 됨) → "on"(연결됨). off 라도 서비스가 그 뒤 응답하면 on 으로 바뀐다
--   (A.OnboardLink 가 A.ServiceConn() 으로 되살핀다). 마지막 판정은 A.onboard.verdict("down"|"login"|"ok"|"okmodel"|"okchk").
--   1. 애드온이 시작된 뒤 메인 창을 처음 수동으로 열 때(A.OnboardFirstOpen, UI/Window.lua 의 A.Toggle 과 UI/Settings.lua 의 A.ToggleSettings). 세션당 한 번:
--      플래그가 off 면 바로 `연결 안 됨` 안내, on 이고 모델이 없으면 로그인 안내, on 이면 채팅창에 한 줄. not-check 이면 백그라운드 확인이 끝나는 대로 알린다
--      (확인이 아직 시작 전이면 지금 시작한다).
--   2. 설정 기본 탭의 `연결 확인` 버튼(A.ServiceCheckNow). 지금 확인하고 누를 때마다 결과를 안내 창으로 알린다(연결됨, 연결 안 됨, 연결된 모델 없음).
-- 안내 창(UI/OnboardDialog.lua):
--   - 서비스 미연결: "서비스와 연결되어 있지 않습니다…" 와 설치 안내 주소(복사용 입력칸), 확인 버튼.
--   - 서비스 연결됨 + 연결된 구독(모델) 0개: 로그인 안내(와스크 서비스 창의 '모델 선택'에서 구독을 고르고 로그인).
--     단 서비스가 아직 상태를 확인하지 못한 구독이 있으면(응답의 `chk`, 로그아웃이 아니라 알 수 없음) 로그인 안내를 하지 않는다: 첫 열기 확인은 CHECK_SEC 간격으로
--     최대 CHECK_MAX 번 다시 묻고 그래도 확인 중이면 조용히 보류하며, 버튼 확인은 `연결됨(구독 확인 중)` 으로 알린다.
--   - 서비스 연결됨: 버튼 확인에서만 `연결됨` 안내 창.
-- 새 신호를 만들지 않는다: 이미 있는 `SEL get`(계약 47)을 보내 응답이 없으면 미연결, 있으면 응답의 구독 목록으로 0개를 판정한다.
--   응답이 없는 이유가 서비스 꺼짐이든 SEL 을 모르는 구버전이든 같아 보이므로, 이 세션에 서비스가 이미 응답한 적이 있으면(A.ServiceConn() == "connected",
--   예: 제목 수집 확인 CP 의 응답) 미연결로 보지 않는다.
-- 미연결은 두 번 확인한 뒤에만 안내한다. 서비스가 게임보다 늦게 켜졌거나 중간에 다시 켜지면 게임이 보낸 HELLO 를 서비스가 못 받아서
--   서비스가 살아 있는데도 SEL 에 답하지 못하기 때문이다(질문 프레임은 HELLO 와 무관하게 처리되지만 SEL 은 현재 세션의 것만 답한다).
--   첫 확인에서 응답이 없으면 HELLO 를 한 번 다시 보내 서비스가 세션을 잡게 하고, REHELLO_WAIT 뒤 한 번 더 확인한다. 그래도 응답이 없을 때만 안내한다.
-- 규칙: 첫 열기 확인의 안내는 종류마다 세션당 한 번(창을 띄운 때 표시), 질문 중·전투 중·다른 안내가 열려 있으면 띄우지 않고 RETRY_SEC 뒤에 다시 본다(최대 RETRY_MAX 번).
--   버튼 확인은 누른 사용자에게 바로 알리므로 이 제한을 받지 않는다(열린 안내가 있으면 내용을 바꾼다). 안내 창은 하나뿐이라 두 안내가 겹치지 않는다.
--   응답 없음 쉬는 시간(A.sel.deadUntil)은 따르지 않는다(확인은 드물게 사용자 동작으로만 보낸다). /reload 는 새 세션이라 다시 판정한다.
local _, A = ...
local S = A.state
local L = A.L

A.ONBOARD = {
  ENABLED = true,    -- 시험의 mock 이 false 로 끈다(자동 확인이 슬롯을 1~2칸 써서 기존 시나리오의 슬롯 번호가 밀린다)
  RETRY_SEC = 10,    -- 질문 중·전투 중 등으로 미룬 확인을 다시 보기까지(초)
  RETRY_MAX = 6,     -- 미룸 횟수 상한
  CHECK_SEC = 20,    -- 서비스가 구독 상태를 아직 확인하지 못했을 때(확인 중) 다시 묻기까지(초). 서비스의 백그라운드 확인은 몇 초 안에 끝난다
  CHECK_MAX = 4,     -- 확인 중 재조회 횟수 상한(미룸 횟수 RETRY_MAX 와 따로 센다. 넘으면 이번 세션은 조용히 보류)
  BG_DELAY = 20,     -- 로그인(HELLO)부터 백그라운드 확인까지(초). 제목 수집 확인 CP(HELLO 12~17초 뒤)와 겹치면 RETRY_SEC 뒤로 미룬다
  REHELLO_WAIT = 8,  -- 첫 확인에서 응답이 없을 때 HELLO 를 다시 보내고 서비스가 읽고 세션을 잡을 때까지 기다리는 시간(초). 그 뒤 마지막 확인
}
local K = A.ONBOARD

local O = { shown = {}, tries = 0, firstDone = false, running = false, link = "not-check" }
A.onboard = O

-- 연결 플래그. off 인데 서비스가 그 뒤 응답했으면 on 으로 되살핀다. 반환: "not-check" | "off" | "on"
function A.OnboardLink()
  if O.link == "off" and type(A.ServiceConn) == "function" and A.ServiceConn() == "connected" then O.link, O.verdict = "on", nil end
  return O.link
end
local function setLink(link, verdict) O.link, O.verdict = link, verdict end

---------------------------------------------------------------------------
-- 문구 (한국어 원문, 화면은 A.L). 영어는 Locale/En_UI.lua.
---------------------------------------------------------------------------
local DOWN = {
  title = A.N("와스크 서비스 연결 안 됨"),
  lines = { A.N("서비스와 연결되어 있지 않습니다. 서비스를 설치하거나 서비스를 실행하셔야 합니다.") },
  urlLabel = A.N("서비스 설치 안내 주소"),
  hint = A.N("입력칸을 눌러 Ctrl+C 로 복사한 뒤 브라우저에 붙여 넣으세요. 게임 안에서는 링크를 열 수 없습니다."),
}
-- dev 애드온(WowAsk-dev)은 dev 서비스(WowAskService-dev)와만 짝이다. 정식 서비스만 켜져 있으면 연결되지 않으므로 안내에 한 줄 더한다.
local DEV_PAIR = A.N("이 애드온은 dev 변형이라 dev 서비스와만 짝입니다. 정식 서비스만 켜져 있으면 연결되지 않습니다.")
-- 서비스 연결이 안 되는 이유는 설치 전만이 아니라 설치했지만 실행하지 않은 경우도 있다. 설치 안내와 OS 에 맞는 실행 방법을 함께 안내한다.
-- 설치된 와스크는 바탕화면의 '와스크' 아이콘(맥은 '와스크.command')이나 `wask app`(서비스가 없으면 시작하고 대시보드를 연다)으로 실행한다.
-- dev 서비스는 아이콘이 없고 저장소의 tools/wowf_ask 에서 직접 실행한다.
local DOWN_INSTALL = A.N("아직 설치 전이라면 아래 주소의 설치 안내를 따라 설치해 주세요.")
local DOWN_RUN = {
  win = A.N("이미 설치하셨다면 바탕화면의 '와스크' 아이콘을 더블클릭하거나, cmd 또는 PowerShell 에서 다음 명령을 실행해 주세요: wask app"),
  mac = A.N("이미 설치하셨다면 바탕화면의 '와스크.command' 를 더블클릭하거나, 터미널에서 다음 명령을 실행해 주세요: wask app"),
  dev = A.N("dev 서비스는 저장소의 tools/wowf_ask 폴더에서 cmd 또는 PowerShell 로 다음 명령을 실행해 주세요: python -X utf8 -m wask serve"),
}
local function runKey()
  if A.VARIANT == "dev" then return "dev" end
  local f = A.G("IsMacClient")
  if type(f) == "function" then
    local ok, mac = pcall(f)
    if ok and mac then return "mac" end
  end
  return "win"
end
local LOGIN = {
  title = A.N("연결된 모델이 없습니다"),
  lines = {
    A.N("서비스는 연결되었지만 로그인된 모델이 없습니다."),
    A.N("1. 와스크 서비스 창(트레이 아이콘의 '모델 선택…' 또는 대시보드의 '모델 선택' 탭)을 엽니다."),
    A.N("2. 사용할 구독을 고르고 로그인합니다."),
    A.N("3. 연결이 확인되면 게임에서 질문하세요."),
  },
}
local OK = {
  title = A.N("와스크 서비스 연결됨"),
  lines = { A.N("서비스와 연결되어 있습니다.") },
}
local OK_MODEL = A.N("로그인된 모델이 있어 게임에서 질문할 수 있습니다.")
local OK_CHECKING = A.N("구독의 로그인 상태를 확인하는 중입니다. 잠시 뒤 다시 확인해 주세요.")
local OK_LINE = A.N("와스크 서비스와 연결되었습니다.")
A.ONBOARD_TEXT = { downInstall = DOWN_INSTALL, downRun = DOWN_RUN, down = DOWN, login = LOGIN, devPair = DEV_PAIR, ok = OK, okModel = OK_MODEL, okChecking = OK_CHECKING, okLine = OK_LINE }   -- 시험이 문구를 대조한다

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

-- 안내 창을 띄운다. kind: "down" | "login" | "ok" | "okchk"(연결됨, 구독 확인 중) | "okmodel"(연결됨, 모델 있음)
local function show(kind)
  local t = (kind == "down") and DOWN or (kind == "login") and LOGIN or OK
  local lines = {}
  for i, ln in ipairs(t.lines) do lines[i] = L(ln) end
  if kind == "okchk" then lines[#lines + 1] = L(OK_CHECKING) elseif kind == "okmodel" then lines[#lines + 1] = L(OK_MODEL) end
  local spec = { kind = kind, title = L(t.title), lines = lines }
  if kind == "down" then
    if A.VARIANT == "dev" then lines[#lines + 1] = L(DEV_PAIR) else lines[#lines + 1] = L(DOWN_INSTALL) end
    lines[#lines + 1] = L(DOWN_RUN[runKey()])
    spec.url = (A.INFO and A.INFO.installUrl) or ""
    spec.urlLabel = L(t.urlLabel)
    spec.hint = L(t.hint)
  end
  if kind == "down" or kind == "login" then O.shown[kind] = true end   -- 띄운 때 표시한다: 확인·ESC·X 어느 쪽으로 닫아도 첫 열기 확인이 다시 띄우지 않는다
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

---------------------------------------------------------------------------
-- 연결 확인: SEL get 을 보내 판정하고 알린다. opts = { manual = 버튼 확인인가, done = function(kind) }
--   kind(끝난 결과): "ok" | "okmodel" | "okchk" | "login" | "down" | "busy"(지금은 보낼 수 없음) | "quiet"(안내 없이 끝남)
---------------------------------------------------------------------------
local function finish(ctx, kind)
  O.running, O.ctx = false, nil
  if kind == "down" and A.ServiceConn() ~= "connected" and type(A.NoteNoResponse) == "function" then A.NoteNoResponse() end   -- 설정 기본 탭의 상태 글도 연결 안 됨으로
  if type(ctx.done) == "function" then
    local ok, err = pcall(ctx.done, kind)
    if not ok then A.ReportError(err) end
  end
end

-- 결과를 알린다(노티). 첫 열기 확인은 문제가 있을 때만 안내 창(세션당 한 번, 방해 금지), 연결됨은 채팅 한 줄. 버튼 확인은 항상 안내 창.
local function notify(ctx, kind)
  if ctx.manual then
    if dialogReady() then show(kind) end
  elseif not ctx.announce then
    return finish(ctx, "quiet")   -- 백그라운드 확인: 플래그만 적고 알리지 않는다
  elseif kind == "down" or kind == "login" then
    present(kind)
  elseif kind == "ok" or kind == "okmodel" then
    A.Print(L(OK_LINE))
  end
  finish(ctx, ctx.manual and kind or ((kind == "down" or kind == "login") and kind or "quiet"))
end

local attempt
local function again(ctx, sec)
  A.After(sec, function() attempt(ctx) end)
end

function attempt(ctx)
  if type(A.sel) == "table" then A.sel.deadUntil = nil end
  local ok, why = A.SelRequest("get", nil, nil, function(res)
    local v = A.OnboardVerdict(res)
    if v == "down" then
      if not ctx.rehello then   -- 서비스가 HELLO 를 놓쳤을 수 있다: 한 번 다시 보내 세션을 잡게 하고 마지막으로 확인한다
        ctx.rehello = true
        if not S.busy and type(A.SendHello) == "function" then pcall(A.SendHello) end
        again(ctx, K.REHELLO_WAIT)
      else
        setLink("off", "down")
        notify(ctx, "down")
      end
    elseif v == "login" then
      setLink("on", "login")
      notify(ctx, "login")
    elseif v == "checking" then
      setLink("on", "okchk")
      if ctx.manual then notify(ctx, "okchk")
      elseif (ctx.checks or 0) < K.CHECK_MAX then ctx.checks = (ctx.checks or 0) + 1; again(ctx, K.CHECK_SEC)
      else finish(ctx, "quiet") end   -- 끝내 확인 중이면 이번 세션은 조용히 보류
    elseif v == "wait" then
      if ctx.manual or O.tries >= K.RETRY_MAX then finish(ctx, ctx.manual and "busy" or "quiet")
      else O.tries = O.tries + 1; again(ctx, K.RETRY_SEC) end
    else   -- 연결됨(모델 있음, 또는 SEL 을 모르는 구버전이지만 서비스는 응답했다)
      local k = (type(res) == "table" and res.ok) and "okmodel" or "ok"
      setLink("on", k)
      notify(ctx, k)
    end
  end)
  if not ok then
    if why == "send" or ctx.manual or O.tries >= K.RETRY_MAX then   -- 전송 수단 없음, 또는 사용자가 누른 확인(지금은 안 된다고 알린다), 미룸 소진
      finish(ctx, (why == "send") and "quiet" or (ctx.manual and "busy" or "quiet"))
    else
      O.tries = O.tries + 1   -- 질문 중, 수집 확인 중, 진행 중, 슬롯 부족: 나중에 다시
      again(ctx, K.RETRY_SEC)
    end
  end
end

-- 반환: 시작했는가, 못 한 이유("off" | "running")
--   opts = { manual = 버튼 확인인가, announce = 끝나면 알리는가(첫 열기), done = function(kind) }. manual 도 announce 도 아니면 백그라운드 확인이다.
--   도는 확인에 버튼이 오면 그 확인을 버튼 확인으로 바꾼다(새 확인은 시작하지 않는다).
function A.ConnectionCheck(opts)
  if not K.ENABLED then return false, "off" end
  opts = type(opts) == "table" and opts or {}
  local manual = opts.manual == true
  local done = opts.done
  if O.running then
    local cur = O.ctx
    if manual and cur and not cur.manual then
      cur.manual = true
      local prev = cur.done
      cur.done = function(kind)
        if type(prev) == "function" then pcall(prev, kind) end
        if type(done) == "function" then done(kind) end
      end
      return true
    end
    return false, "running"
  end
  O.running = true
  O.ctx = { manual = manual, announce = opts.announce == true, done = done }
  attempt(O.ctx)
  return true
end

-- 로그인 BG_DELAY 초 뒤 백그라운드 확인(알리지 않는다). 그 전에 창을 열어 확인이 이미 시작됐거나 끝났으면 하지 않는다.
function A.OnboardSchedule()
  if not K.ENABLED then return end
  A.After(K.BG_DELAY, function()
    if O.running or O.link ~= "not-check" then return end
    A.ConnectionCheck({})
  end)
end

-- 메인 창을 수동으로 처음 열 때 한 번: 연결 플래그를 보고 알린다. 아직 확인 전이면 확인이 끝나는 대로 알린다.
function A.OnboardFirstOpen()
  if not K.ENABLED or O.firstDone then return false end
  O.firstDone = true
  local link = A.OnboardLink()
  if link == "not-check" then
    if O.running and O.ctx then O.ctx.announce = true; return true end   -- 백그라운드 확인이 도는 중: 끝나면 알린다
    return A.ConnectionCheck({ announce = true })
  end
  if link == "off" then present("down")
  elseif O.verdict == "login" then present("login")
  elseif O.verdict == "ok" or O.verdict == "okmodel" or O.verdict == nil then A.Print(L(OK_LINE)) end
  return true
end
