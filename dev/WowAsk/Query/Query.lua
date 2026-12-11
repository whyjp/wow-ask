-- WowAsk Query: HELLO, 질의(Q), 슬롯 윈도우 폴링, GIVEUP, 기록. (계약 3~4절, 6절)
local _, A = ...
local L = A.L

A.state = {
  nextSlot = 1,          -- 다음 질의의 시작 슬롯 (A.SLOT_COUNT 를 넘으면 소진)
  loadedSet = {},        -- 이 세션에서 로드된(또는 시작 시 이미 로드된) 슬롯
  loadedCount = 0,
  slotsLoaded = 0,       -- 시작 시 이미 로드돼 있던 슬롯 수
  busy = false,
  q = nil,               -- 진행 중 질의
  token = 0,
  status = "idle",       -- idle | busy | done | error | timeout | exhausted | cancel | unavailable
  statusText = A.N("대기"),   -- 모듈 수준이라 원문 키. 화면(Main 상태 줄)이 A.L 로 바꾼다. 실행 중에 넣는 값은 이미 번역한 글
  result = nil,          -- 마지막 응답 레코드(표시용)
  helloSent = false,
}
local S = A.state

local function refresh()
  if type(A.Refresh) == "function" then
    local ok, err = pcall(A.Refresh)
    if not ok then A.ReportError(err) end
  end
end
A.RefreshSafe = refresh

---------------------------------------------------------------------------
-- 슬롯 API
---------------------------------------------------------------------------
function A.SlotName(n) return string.format(A.SLOT_PREFIX .. "%03d", n) end
function A.SlotKey(n) return string.format("%03d", n) end

local function addonApi(name)
  local CA = A.G("C_AddOns")
  if type(CA) == "table" and type(CA[name]) == "function" then return CA[name] end
  local g = A.G(name)
  if type(g) == "function" then return g end
  return nil
end

function A.CanLoad() return addonApi("LoadAddOn") ~= nil end

function A.IsSlotLoaded(n)
  local f = addonApi("IsAddOnLoaded")
  if not f then return nil end
  local ok, v = A.Filter(pcall(f, A.SlotName(n)))
  if not ok or v == nil then return nil end
  return v == true or (v ~= false and v ~= nil)
end

-- 구버전 서비스가 슬롯 레코드에 싣는 경로 필드(ipath, dbpath)를 읽는 즉시 걷어낸다(42.3절).
-- 같은 레코드 표를 전역 WowAskSlotData 와 A.state.result 가 함께 가리키므로 여기서 지우면 둘 다 경로가 남지 않는다.
local PATH_FIELDS = { "ipath", "dbpath" }
local function stripPathFields(rec)
  if type(rec) ~= "table" then return end
  for i = 1, #PATH_FIELDS do pcall(function() rec[PATH_FIELDS[i]] = nil end) end
end
local function stripAllSlotPaths(data)
  if type(data) ~= "table" then return end
  pcall(function() for _, r in pairs(data) do stripPathFields(r) end end)
end

-- 반환: record(table 또는 nil), loaded, reason
function A.LoadSlot(n)
  local f = addonApi("LoadAddOn")
  if not f then return nil, false, "no LoadAddOn" end
  local ok, loaded, reason = A.Filter(pcall(f, A.SlotName(n)))
  if not ok then return nil, false, "err:" .. tostring(loaded) end
  if loaded and not S.loadedSet[n] then
    S.loadedSet[n] = true
    S.loadedCount = S.loadedCount + 1
    A.SaveReloadProbe()
  end
  local data = A.G(A.SLOT_DATA)
  local rec = nil
  stripAllSlotPaths(data)
  if type(data) == "table" then
    local okr, r = pcall(function() return data[A.SlotKey(n)] end)
    if okr and type(r) == "table" then rec = r end
  end
  return rec, loaded and true or false, reason
end

-- 시작 시 슬롯 로드 상태 확인 (리로드 뒤 초기화되는지 [미검증])
function A.ScanSlots()
  local loaded, firstFree = 0, nil
  for n = 1, A.SLOT_COUNT do
    local l = A.IsSlotLoaded(n)
    if l then loaded = loaded + 1; S.loadedSet[n] = true elseif firstFree == nil then firstFree = n end
  end
  S.slotsLoaded = loaded
  S.loadedCount = loaded
  -- 리로드 전후 측정: 이전 세션이 남긴 before 와 지금 값을 비교
  local db = A.DB()
  local rp = db.reloadProbe
  if type(rp) == "table" and type(rp.before) == "number" then
    S.reloadBefore, S.reloadAfter = rp.before, loaded
  end
  A.SaveReloadProbe()
  S.nextSlot = firstFree or (A.SLOT_COUNT + 1)
  if S.nextSlot > A.SLOT_COUNT then
    S.status = "exhausted"
    S.statusText = L("슬롯이 소진되었습니다. /reload 후 다시 시도하세요")
  end
  return loaded
end

-- 현재 세션에서 로드된 슬롯 수를 SV 에 남긴다(리로드/종료 시 그대로 저장됨)
function A.SaveReloadProbe()
  A.DB().reloadProbe = { before = S.loadedCount, t = A.Epoch() }
end

-- 폴링 시각 (25.4): 질의 후 2초, 이후 4초 간격 60초까지, 이후 8초 간격, 절대 상한 300초까지
-- (2, 6, 10 ... 58, 62, 70, 78 ... 294, 300: 46회, ask 윈도우 48칸 안). 판정은 무활동 25초 / 절대 300초.
A.IDLE_LIMIT_SEC = 25    -- 하트비트(3초) 대비 여유
A.ABS_LIMIT_SEC = 300
A.IDLE_TEXT = A.N("백엔드 응답이 없습니다(서비스 확인 필요)")   -- 원문 키: 쓸 때 L(A.IDLE_TEXT)
function A.PollTimes()
  local times, t = {}, 2
  while t <= A.ABS_LIMIT_SEC + 1e-9 do
    times[#times+1] = t
    t = t + ((t < 60) and 4 or 8)
  end
  if times[#times] < A.ABS_LIMIT_SEC then times[#times+1] = A.ABS_LIMIT_SEC end   -- 300초에 마지막 판정
  return times
end

function A.SlotsLeft()
  local left = A.SLOT_COUNT - S.nextSlot + 1
  if left < 0 then left = 0 end
  return left
end

-- 슬롯 부족 규칙(한 곳): 남은 슬롯이 전체(A.SLOT_COUNT)의 10% 미만이면 부족이다(256 이면 25 이하).
-- A.SLOT_WARN = 그 경계값(10% 올림)이고 `남은 슬롯 < A.SLOT_WARN` 이 부족이다. 상태 줄의 `(부족)`·붉은 글, 채팅 슬롯 소진 refresh 버튼, SEL 전송 가드가 모두 이 규칙을 쓴다.
A.SLOT_LOW_PCT = 10
A.SLOT_WARN = math.floor((A.SLOT_COUNT * A.SLOT_LOW_PCT + 99) / 100)
function A.SlotLow(left)
  return left < A.SLOT_WARN
end

---------------------------------------------------------------------------
-- 서비스 연결 판정 (설정 기본 탭의 서비스 연결 구역, 계약 41절과 42절). 새 신호를 만들지 않고 이미 있는 것만 쓴다:
--   이 질의의 슬롯 레코드(하트비트, 진행, 답)나 제목 수집 확인(CP)의 응답 레코드를 읽으면 서비스가 살아 있다(A.NoteService).
--   무활동 한도(A.IDLE_LIMIT_SEC)로 끝난 질의는 응답 없음(S.svcFail). 가장 최근 사건이 이긴다.
-- 구버전 서비스가 슬롯 레코드에 싣던 경로 필드(ipath, dbpath)는 읽지 않고 슬롯을 읽을 때 지운다(A.LoadSlot): 경로에 Windows 사용자 이름이 들어갈 수 있다(42.3절).
---------------------------------------------------------------------------

-- 기본 탭이 열려 있으면 상태가 바뀐 때만 다시 그린다(레코드마다 다시 그리지 않는다)
local function statusRefresh() if type(A.RefreshServiceStatus) == "function" then pcall(A.RefreshServiceStatus) end end

function A.NoteService(rec)
  if type(rec) ~= "table" then return end
  local was = A.ServiceConn()
  S.svc = { at = A.Epoch() }
  if was ~= "connected" then statusRefresh() end
end

local function noteNoResponse()
  S.svcFail = A.Epoch()
  statusRefresh()
end
A.NoteNoResponse = noteNoResponse   -- 설정 기본 탭의 '연결 확인' 버튼이 응답 없음을 기록한다(UI/Settings.lua)

-- 반환: "connected" | "down" | "checking", 연결됨일 때 { at }(마지막 응답 시각)
function A.ServiceConn()
  local svc, fail = S.svc, S.svcFail
  if svc and (not fail or svc.at >= fail) then return "connected", svc end
  if fail then return "down", nil end
  return "checking", nil
end

---------------------------------------------------------------------------
-- 플레이어 정보 (캐릭터명 API 는 쓰지 않는다)
---------------------------------------------------------------------------
local function second(ok, a, b) if ok then return b end return nil end
local function first(ok, a) if ok then return a end return nil end

-- 전송용: 영어 토큰만
function A.PlayerQuery()
  local race = second(A.CallG("UnitRace", "player"))
  local faction = first(A.CallG("UnitFactionGroup", "player"))
  local class = second(A.CallG("UnitClass", "player"))
  local level = first(A.CallG("UnitLevel", "player"))
  local locale = first(A.CallG("GetLocale"))
  return {
    race = type(race) == "string" and race or "",
    faction = type(faction) == "string" and faction or "",
    class = type(class) == "string" and class or "",
    level = type(level) == "number" and level or 0,
    locale = type(locale) == "string" and locale or "",
  }
end

local FACTION_KO = { Alliance = A.N("얼라이언스"), Horde = A.N("호드"), Neutral = A.N("중립") }
-- 표시용: 로컬 이름
function A.PlayerDisplay()
  local race = first(A.CallG("UnitRace", "player"))
  local class = first(A.CallG("UnitClass", "player"))
  local level = first(A.CallG("UnitLevel", "player"))
  local faction = first(A.CallG("UnitFactionGroup", "player"))
  local parts = {}
  if type(race) == "string" then parts[#parts+1] = race end
  if type(class) == "string" then parts[#parts+1] = class end
  if type(level) == "number" then parts[#parts+1] = L("%s레벨", level) end
  if type(faction) == "string" then parts[#parts+1] = L(FACTION_KO[faction] or faction) end
  if #parts == 0 then return L("캐릭터 정보 없음") end
  return table.concat(parts, " · ")
end

---------------------------------------------------------------------------
-- HELLO
---------------------------------------------------------------------------
function A.SendHello()
  local ok, _, build = A.CallG("GetBuildInfo")
  local b = (ok and build) and tostring(build) or ""
  local fields = {
    { "build", b }, { "slots", A.SLOT_COUNT }, { "ver", A.VERSION },
    { "slots_loaded", S.slotsLoaded }, { "t_epoch", A.Epoch() }, { "caps", A.CapsString() },
  }
  if type(A.CollectEnabled) == "function" and A.CollectEnabled() then fields[#fields+1] = { "col", 1 } end   -- 27절: 제목 수집(COLLECT) 지원
  if A.Pid() then fields[#fields+1] = { "pid", A.Pid() } end   -- 계약 17.2 (GUID 해시, GUID 는 보내지 않음)
  if type(A.BUILD) == "string" and A.BUILD ~= "" then fields[#fields+1] = { "bld", A.BUILD } end   -- 애드온 빌드 리비전(Core/BuildInfo.lua)
  if S.reloadBefore ~= nil then
    fields[#fields+1] = { "reload_before", S.reloadBefore }
    fields[#fields+1] = { "reload_after", S.reloadAfter }
  end
  local sent = A.Emit("HELLO", fields)
  A.Pump()
  S.helloSent = true
  -- 계약 17.1: HELLO 8초 뒤 기본 카테고리 분산 전송
  if type(A.StatePushLogin) == "function" then A.After(A.STATE_PUSH_DELAY or 8, function() A.StatePushLogin() end) end
  return sent
end

-- 능력 보고 (계약 16.3): wp(SetUserWaypoint+UiMapPoint), owm(OpenWorldMap), sq(SetSuperTrackedQuestID), un(GameTooltip.SetHyperlink)
function A.Caps()
  local function fn(path) return type(A.Lookup(path)) == "function" end
  return {
    wp = fn("C_Map.SetUserWaypoint") and fn("UiMapPoint.CreateFromCoordinates"),
    owm = fn("OpenWorldMap"),
    sq = fn("C_SuperTrack.SetSuperTrackedQuestID"),
    un = fn("GameTooltip.SetHyperlink"),
    -- ql: 퀘스트 로그(지도 퀘스트 상세) 열기. 갓존슨이 같은 빌드에서 type 확인 + pcall 로 쓰는 QuestMapFrame_OpenToQuestDetails
    ql = fn("QuestMapFrame_OpenToQuestDetails"),
  }
end

function A.CapsString()
  local c = A.Caps()
  local b = function(v) return v and "1" or "0" end
  return "wp" .. b(c.wp) .. ";owm" .. b(c.owm) .. ";sq" .. b(c.sq) .. ";un" .. b(c.un) .. ";ql" .. b(c.ql)
end

---------------------------------------------------------------------------
-- 기록 (SV)
---------------------------------------------------------------------------
local function median(list)
  local n = #list
  if n == 0 then return nil end
  table.sort(list)
  if n % 2 == 1 then return list[(n + 1) / 2] end
  return math.floor((list[n / 2] + list[n / 2 + 1]) / 2 + 0.5)
end

function A.Record(intent, ms, used, ok)
  local db = A.DB()
  db.history = db.history or {}
  table.insert(db.history, { intent = intent, ms = ms, slotsUsed = used, ok = ok and true or false })
  while #db.history > 20 do table.remove(db.history, 1) end
  local list = {}
  for _, h in ipairs(db.history) do if h.ok and type(h.ms) == "number" then list[#list+1] = h.ms end end
  db.medianMs = median(list)
end

function A.DB()
  local db = A.G(A.SV)
  if type(db) ~= "table" then
    db = {}
    _G[A.SV] = db
  end
  return db
end

---------------------------------------------------------------------------
-- 오류 문구
---------------------------------------------------------------------------
local ERR_KO = {   -- 백엔드 오류 코드 -> 표시 문구(원문 키, 쓸 때 L)
  timeout = A.N("응답 생성 시간이 초과되었습니다"),
  budget = A.N("비용 상한에 도달했습니다"),
  daily_budget = A.N("오늘의 비용 상한에 도달했습니다"),
  ["claude CLI not found"] = A.N("백엔드 설정 오류(claude 없음)"),
  invalid = A.N("질의 형식이 올바르지 않습니다"),
}
function A.ErrorText(code)
  code = tostring(code or "")
  if ERR_KO[code] then return L(ERR_KO[code]) end
  return L("백엔드 오류: %s", code ~= "" and code or L("알 수 없음"))
end

---------------------------------------------------------------------------
-- 답변 한도 (계약 16.1): 초과분은 자른다
---------------------------------------------------------------------------
A.MAX_LINES, A.MAX_LINE_CHARS, A.MAX_LINES_BYTES = 16, 700, 8000

-- UTF-8 문자 경계에서 maxBytes 이하로 자르기
function A.Utf8TruncateBytes(s, maxBytes)
  if string.len(s) <= maxBytes then return s end
  local i, last = 1, 0
  local len = string.len(s)
  while i <= len do
    local c = string.byte(s, i)
    local step = 1
    if c >= 0xF0 then step = 4 elseif c >= 0xE0 then step = 3 elseif c >= 0xC0 then step = 2 end
    if i + step - 1 > maxBytes then break end
    last = i + step - 1
    i = i + step
  end
  return string.sub(s, 1, last)
end

function A.CleanLines(lines)
  local out, total = {}, 0
  if type(lines) ~= "table" then return out end
  for i = 1, A.MAX_LINES do
    local l = lines[i]
    if type(l) ~= "string" then break end
    l = A.Utf8Truncate(l, A.MAX_LINE_CHARS)
    local room = A.MAX_LINES_BYTES - total
    if room <= 0 then break end
    l = A.Utf8TruncateBytes(l, room)
    total = total + string.len(l)
    out[#out+1] = l
  end
  return out
end

---------------------------------------------------------------------------
-- 질의 (말풍선 대화와 연동, 계약 12절)
---------------------------------------------------------------------------
A.PRESET_LABEL = { hunt = A.N("추천 사냥터"), growth = A.N("다음 레벨 성장") }   -- 원문 키: 화면은 L(값)
local EXHAUSTED = A.N("슬롯이 소진되었습니다. /reload 후 다시 시도하세요")   -- 원문 키: 쓸 때 L(EXHAUSTED)

-- 백엔드가 이번 답으로 기억한 것(26, D5): 선택 필드 noted (문자열 또는 문자열 목록). 없으면 nil
local function notedOf(...)
  for i = 1, select("#", ...) do
    local v = select(i, ...)
    if type(v) == "table" then
      local parts = {}
      for k = 1, math.min(#v, 3) do if type(v[k]) == "string" then parts[#parts+1] = v[k] end end
      v = (#parts > 0) and table.concat(parts, ", ") or nil
    end
    if type(v) == "string" then
      v = A.Trim((string.gsub(v, "[%z\1-\31\127|]", " ")))
      if v ~= "" then return A.Utf8Truncate(v, 120) end
    end
  end
  return nil
end

-- 진행 중 말풍선을 결과로 바꾼다
local function resolveBubble(q, status, rec, text)
  if not q or q.resolved or not q.pendingId then return end
  local elapsed = math.floor((A.Now() - q.t0) * 1000 + 0.5)
  local retry = { intent = q.intent, text = q.text }
  local msg
  if status == "done" and rec then
    msg = { role = "bot", lines = {}, conf = rec.conf, src = rec.src, cached = rec.cached and true or false, ms = elapsed,
            qid = q.qid }   -- 질의 ID(28절): 말풍선 아래 줄 끝에 보이고 대시보드·기록과 같은 값
    msg.lines = A.CleanLines(rec.lines)   -- 16줄 / 700자 / 8000바이트 검증 (계약 16.1)
    msg.refs = A.CopyRefs(rec.refs)   -- 토큰 원문 + refs 를 그대로 보관 (계약 13.3)
    msg.noted = notedOf(rec.noted)
  elseif status == "error" then
    msg = { role = "error", text = A.ErrorText(rec and rec.err), retry = retry, qid = q.qid }
  elseif status == "timeout" then
    msg = { role = "error", text = L("응답 시간이 초과되었습니다"), retry = retry, qid = q.qid }
  elseif status == "idle" then
    msg = { role = "error", text = L(A.IDLE_TEXT), retry = retry, qid = q.qid }
  elseif status == "cancel" then
    msg = { role = "error", text = L("취소했습니다"), retry = retry, qid = q.qid }
  else
    msg = { role = "error", text = text or L("오류"), qid = q.qid }
  end
  A.ChatReplace(q.pendingId, msg)
  if msg.refs and #msg.refs > 0 then A.LearnNames(msg.refs) end   -- 새 한글 이름 -> NAMES (13.4)
end

local function finish(status, text, giveupReason, rec)
  local q = S.q
  S.busy = false
  S.q = nil
  S.token = S.token + 1
  S.status = status
  S.statusText = text
  if q and giveupReason then
    A.Emit("GIVEUP", { { "qid", q.qid }, { "reason", giveupReason } })
  end
  if q then
    local pendingId = (not q.resolved) and q.pendingId or nil   -- 이 끝에서 오류·답으로 바뀌는 진행 말풍선(resolveBubble 이 비운다)
    -- 다음 시작 슬롯 = 실제로 읽은 가장 큰 슬롯 + 1 (S.nextSlot 이 이미 그 값). 질의가 끝나면 백엔드는
    -- 그 윈도우에 더 쓰지 않으므로(GIVEUP 시 kill, 최종 뒤 쓰기 없음) 읽지 않은 잔여 칸을 다음 질의가 재사용한다.
    -- 질의는 한 번에 하나뿐이라(S.busy) 윈도우 겹침 예약(+20)은 필요 없다. 남은 이전 레코드는 qid 검사로 무시된다.
    local ms = math.floor((A.Now() - q.t0) * 1000 + 0.5)
    A.Record(q.intent, ms, q.used, status == "done")
    resolveBubble(q, status, rec, text)
    if q.partial and type(A.Notice) == "function" then pcall(A.Notice, "") end   -- '자세한 답 확인 중…' 제거
    -- 답변 완료 알림(Core/Notify.lua): 질문 한 건의 끝에서 한 번. 답이면 알림음, 창이 닫혀 있으면 팝업(답 또는 오류 한 줄)
    if type(A.NotifyQueryEnd) == "function" then
      local msg = A.ChatFind(pendingId or (q.botIds and q.botIds[#q.botIds]))
      local okn, err = pcall(A.NotifyQueryEnd, q, status, msg)
      if not okn then A.ReportError(err) end
    end
  end
  refresh()
end

---------------------------------------------------------------------------
-- 1Q-N답 (계약 20.2/20.3): answers 누적 배열을 n 순서로 새 말풍선에 표시
---------------------------------------------------------------------------

local function answersOf(rec)
  local list = {}
  if type(rec.answers) == "table" and #rec.answers > 0 then
    for i = 1, #rec.answers do
      local a = rec.answers[i]
      if type(a) == "table" then
        list[#list+1] = { n = tonumber(a.n) or i, tier = (type(a.tier) == "string") and a.tier or nil,
                          lines = a.lines, refs = a.refs, conf = a.conf, ms = tonumber(a.ms) }
      end
    end
    table.sort(list, function(x, y) return x.n < y.n end)
  elseif rec.answers == nil and (rec.status == "ok" or rec.status == "part") and type(rec.lines) == "table" and #rec.lines > 0 then
    -- 구버전 레코드: 최상위 lines/refs 가 단일 답
    list[1] = { n = 1, lines = rec.lines, refs = rec.refs, conf = rec.conf }   -- ms 는 경과 시간(기존 동작)
  end
  return list
end

local function showAnswers(q, rec)
  local shown = 0
  for _, a in ipairs(answersOf(rec)) do
    if a.n > (q.shownN or 0) then
      local label, partialFacts
      if a.tier == "fast" then label = L("빠른 답")   -- tier == "fast" 중간 답에만
      elseif (q.shownN or 0) > 0 then label = L("자세히 확인한 결과") end
      -- 시간 초과 폴백(22.1): 확인된 사실만 담은 최종 답 -> 주황 라벨, 대화 저장 제외
      if rec.status == "ok" and rec.err == "deep_timeout" then label, partialFacts = L("일부 확인된 사실만"), true end
      -- 25.2: 멈춤 뒤 수집된 증거로 정리한 답 (주황 계열 작은 라벨, 저장은 일반 답과 같다)
      local salvaged = (rec.status == "ok" and rec.salvaged == true and not partialFacts) or nil
      if salvaged then label = L("수집된 자료로 정리한 답") end
      local msg = { role = "bot", lines = A.CleanLines(a.lines), refs = A.CopyRefs(a.refs), conf = a.conf or rec.conf,
                    src = rec.src, cached = rec.cached and true or false,
                    ms = a.ms or math.floor((A.Now() - q.t0) * 1000 + 0.5), tier = a.tier, label = label, n = a.n,
                    partialFacts = partialFacts, salvaged = salvaged, qid = q.qid,
                    noted = (rec.status == "ok") and notedOf(a.noted, rec.noted) or notedOf(a.noted) }
      -- 앞선 답은 중간 답(저장·이력에서 제외)
      for _, id in ipairs(q.botIds or {}) do
        local m = A.ChatFind(id)
        if m then m.superseded = true end
      end
      q.botIds = q.botIds or {}
      if q.pendingId then
        A.ChatReplace(q.pendingId, msg)
        q.botIds[#q.botIds+1] = q.pendingId
        q.pendingId = nil
      else
        q.botIds[#q.botIds+1] = A.ChatAdd(msg, q.tid)
      end
      q.shownN = a.n
      shown = shown + 1
      if msg.refs and #msg.refs > 0 then A.LearnNames(msg.refs) end
    end
  end
  return shown
end

-- 진행 말풍선 제자리 갱신 (22.2): 단계 라벨, 끝난 단계(최근 6), 확인된 사실(최대 6, 누적), factrefs
local function cleanShort(s, n)
  if type(s) ~= "string" then return nil end
  s = string.gsub(s, "[%z\1-\31\127|]", " ")
  s = A.Trim(s)
  if s == "" then return nil end
  return A.Utf8Truncate(s, n)
end

function A.UpdateProgress(q, rec)
  if not q.pendingId then return end
  local m = A.ChatFind(q.pendingId)
  if not m or m.role ~= "pending" then return end
  local p = type(rec.progress) == "table" and rec.progress or {}
  m.progress = { label = cleanShort(p.label, 60), stage = cleanShort(p.stage, 12) }
  local steps = {}
  if type(rec.steps) == "table" then
    for i = 1, #rec.steps do local t = cleanShort(rec.steps[i], 60); if t then steps[#steps+1] = t end end
  end
  while #steps > 6 do table.remove(steps, 1) end   -- 최근 6개
  m.steps = steps
  -- 사실은 누적(한 번 나온 사실 유지), 최대 6
  m.facts = m.facts or {}
  local seen = {}
  for _, f in ipairs(m.facts) do seen[f.text] = true end
  if type(rec.facts) == "table" then
    for i = 1, #rec.facts do
      local f = rec.facts[i]
      local t = type(f) == "table" and cleanShort(f.text, 160) or nil
      if t and not seen[t] and #m.facts < 6 then
        seen[t] = true
        m.facts[#m.facts+1] = { text = t, src = cleanShort(f.src, 16), kind = cleanShort(f.kind, 16) }
      end
    end
  end
  if type(rec.factrefs) == "table" then m.factrefs = A.CopyRefs(rec.factrefs) end
  A.ChatSave(q.tid)
  -- 제자리 갱신: 맨 아래에 있을 때만 따라 내려간다(새 말풍선 추가가 아니므로 강제 스크롤 없음).
  -- 다른 스레드를 보고 있으면 데이터만 갱신한다(24.1)
  if q.tid ~= nil and q.tid ~= A.activeTid then return end
  if type(A.OnChatRefsChanged) == "function" then pcall(A.OnChatRefsChanged) end
  if type(A.Notice) == "function" and m.progress.label then pcall(A.Notice, m.progress.label) end
end

-- 최종이 아닌 상태에서 진행 말풍선을 끝에 둔다
local function ensureWaitBubble(q)
  if q.pendingId then return end
  q.pendingId = A.ChatAdd({ role = "pending", t0 = q.t0, waitDeep = true }, q.tid)
end

local function dropWaitBubble(q)
  if q.pendingId then A.ChatRemove(q.pendingId); q.pendingId = nil end
end

-- 답이 이미 있는 상태에서 시간 초과/무활동: 답은 유지하고 마친다
local function partTimeout(q, reason)
  dropWaitBubble(q)
  q.resolved = true
  if reason == "idle" then return finish("done", L("백엔드 응답이 없어 지금까지의 답으로 마쳤습니다"), "idle") end
  return finish("done", L("자세한 답을 기다리다 시간이 지나 마쳤습니다"), "timeout")
end

-- 활동 서명 (25.4): hb, progress.n, steps, facts, answers, el 중 하나라도 바뀌면 활동
local function cnt(t) return type(t) == "table" and #t or 0 end
local function activitySig(rec)
  local p = type(rec.progress) == "table" and rec.progress or {}
  local steps = type(rec.steps) == "table" and rec.steps or {}
  return table.concat({ tostring(rec.status), tostring(rec.hb), tostring(p.n), cnt(steps), tostring(steps[#steps]),
                        cnt(rec.facts), cnt(rec.answers), tostring(rec.el) }, "|")
end

local function noteActivity(q, rec)
  local sig = activitySig(rec)
  if sig ~= q.lastSig then
    q.lastSig = sig
    q.lastAct = A.Now()
  end
  if rec.hb ~= nil then q.hbSeen = true end
  q.stall = (type(rec.stall) == "string" and rec.stall ~= "") and rec.stall or nil
  q.el = tonumber(rec.el)
  local p = type(rec.progress) == "table" and rec.progress or nil
  if p and type(p.label) == "string" then q.stageLabel = p.label end
end

-- 진행 표시 (25.4): 경과 초 + 현재 단계 라벨, stall 이 있으면 "응답 대기 중 (wowdb 18초)", 하트비트 끊김이면 "백엔드 응답 대기…"
function A.ElapsedSec(q)
  if not q then return 0 end
  return math.floor(A.Now() - q.t0)
end

function A.QueryStageText(q)
  if not q then return nil end
  if q.stall then
    local s = string.gsub(q.stall, "[%z\1-\31\127|]", " ")
    return L("응답 대기 중 (%s)", A.Utf8Truncate(s, 40)), true
  end
  if q.lastAct and A.Now() - q.lastAct >= 9 and (q.hbSeen or A.Now() - q.t0 >= 9) then
    return L("백엔드 응답 대기…"), true
  end
  if q.stageLabel then return A.Utf8Truncate((string.gsub(q.stageLabel, "[%z\1-\31\127|]", " ")), 60), false end
  return nil
end

local poll

-- 다음 폴 예약: override 초가 있으면 그때, 아니면 경과 시각 이후의 첫 스케줄 시각. 없으면 시간 초과.
local function scheduleNext(q, override)
  q.gen = (q.gen or 0) + 1
  local gen = q.gen
  local delay = override
  if not delay then
    local el = A.Now() - q.t0
    for _, t in ipairs(q.schedule) do
      if t > el + 0.05 then delay = t - el; break end
    end
  end
  if not delay then return false end
  A.After(delay, function() if q.gen == gen then poll(q) end end)
  return true
end

-- RPC 모드 폴링 (18.1): 2초, 이후 3초 간격 14초까지, 그 뒤는 적응형 시각 중 14초 이후
function A.RpcPollTimes()
  local t = { 2, 5, 8, 11, 14 }
  for _, x in ipairs(A.PollTimes()) do if x > 14.05 then t[#t+1] = x end end
  return t
end

poll = function(q)
  if S.q ~= q then return end
  if S.nextSlot > A.SLOT_COUNT then
    return finish("exhausted", L(EXHAUSTED), "slots")
  end
  local n = S.nextSlot
  S.nextSlot = n + 1
  q.used = q.used + 1
  local rec = A.LoadSlot(n)
  if rec and rec.qid == q.qid then noteActivity(q, rec); A.NoteService(rec) end
  -- 중간 답 (20.3): 표시하고 계속 폴링
  if rec and rec.qid == q.qid and rec.status == "part" then
    if type(rec.want) == "table" and type(A.HandleWant) == "function" and not q.wantDone then
      q.wantDone = true
      A.HandleWant(rec.want)
    end
    showAnswers(q, rec)
    q.partial = true   -- answers 가 없어도 part (22.1)
    if (q.shownN or 0) > 0 then
      ensureWaitBubble(q)
      if type(A.Notice) == "function" then pcall(A.Notice, L("자세한 답 확인 중…")) end
    else
      A.UpdateProgress(q, rec)
    end
  end
  if rec and rec.qid == q.qid and (rec.status == "ok" or rec.status == "error") then
    S.result = rec
    if type(A.PersonaSync) == "function" then pcall(A.PersonaSync, rec) end   -- 페르소나 거울과 거부 알림 (docs/11 38절)
    if type(A.NoteUsage) == "function" then pcall(A.NoteUsage, rec.usage) end   -- 구독 사용량 (docs/11 46절, UI/Usage.lua)
    local answers = answersOf(rec)
    if #answers > 0 and (rec.status == "ok" or (q.shownN or 0) > 0 or rec.answers) then
      -- 최종: 아직 표시하지 않은 답을 추가하고 진행 말풍선을 치운다
      -- 앞선 답 뒤에 붙은 대기 말풍선만 치운다. 진행 말풍선(답 없음)은 최종 답으로 제자리 교체된다.
      if q.partial and (q.shownN or 0) > 0 then dropWaitBubble(q) end
      showAnswers(q, rec)
      if (q.shownN or 0) > 0 and q.pendingId == nil then q.resolved = true end
    end
    if type(rec.want) == "table" and type(A.HandleWant) == "function" and not q.wantDone then A.HandleWant(rec.want) end   -- 17.5
    local db = A.DB()
    db.last = { intent = q.intent, status = rec.status, lines = rec.lines, src = rec.src, conf = rec.conf,
                cached = rec.cached and true or false, t = rec.t }
    if rec.status == "ok" then
      return finish("done", L("완료"), nil, rec)
    else
      return finish("error", L("오류: %s", A.ErrorText(rec.err)), nil, rec)
    end
  end
  -- 게임 API 호출 슬롯 (18.1): 같은 호출 묶음은 한 번만 실행하고, 다음 폴을 1.5초 뒤로 당긴다(연속 3회까지)
  if rec and rec.qid == q.qid and rec.status == "call" and type(rec.calls) == "table" then
    local key = {}
    for i = 1, math.min(#rec.calls, A.RPC_MAX_CALLS or 12) do
      local c = rec.calls[i]
      key[#key+1] = tostring(type(c) == "table" and c.id or "?")
    end
    key = table.concat(key, ",")
    q.callsDone = q.callsDone or {}
    if not q.callsDone[key] then
      q.callsDone[key] = true
      q.rpcCalls = (q.rpcCalls or 0) + #rec.calls
      if type(A.RpcRun) == "function" then A.RpcRun(rec.calls) end
    end
    if (q.fast or 0) < 3 and not q.partial then   -- part 중에는 1.5초 당김 없음
      q.fast = (q.fast or 0) + 1
      refresh()
      scheduleNext(q, 1.5)
      return
    end
  else
    q.fast = 0
  end
  refresh()
  -- 활동 기반 판정 (25.4): 절대 300초, 무활동 25초. 백엔드가 일하는 동안(활동이 바뀌는 동안)은 끊지 않는다.
  local now = A.Now()
  if now - q.t0 >= A.ABS_LIMIT_SEC - 0.05 then
    if (q.shownN or 0) > 0 then return partTimeout(q) end
    return finish("timeout", L("시간 초과"), "timeout")
  end
  if now - (q.lastAct or q.t0) >= A.IDLE_LIMIT_SEC - 0.05 then
    noteNoResponse()
    if (q.shownN or 0) > 0 then return partTimeout(q, "idle") end
    return finish("idle", L(A.IDLE_TEXT), "idle")
  end
  if not scheduleNext(q) then
    if (q.shownN or 0) > 0 then return partTimeout(q) end
    return finish("timeout", L("시간 초과"), "timeout")
  end
end

-- 반환: ok, 이유
-- intent: hunt | growth | ask(text 필수)
function A.Ask(intent, text)
  if intent ~= "hunt" and intent ~= "growth" and intent ~= "ask" then return false, "intent" end
  if intent == "ask" and A.CleanText(text) == "" then return false, "empty" end
  if S.busy then return false, "busy" end
  if S.nextSlot > A.SLOT_COUNT then
    S.status = "exhausted"
    S.statusText = L(EXHAUSTED)
    refresh()
    return false, "exhausted"
  end
  if not A.CanSend() or not A.CanLoad() then
    S.status = "unavailable"
    S.statusText = L("오류: 이 클라이언트에서 필요한 기능(C_Log/LoadAddOn)을 쓸 수 없습니다")
    refresh()
    return false, "unavailable"
  end
  A.EnsureSid()
  S.turn = (S.turn or 0) + 1
  local rpc = type(A.RpcEnabled) == "function" and A.RpcEnabled()
  -- 질의 ID(28절) `<스레드 코드>-<일련번호>`: 보내기 전에 번호를 올리고 되돌리지 않는다
  local q = { qid = A.NextMsgId(A.activeTid), intent = intent, start = S.nextSlot, t0 = A.Now(), used = 0, rpc = rpc, lastAct = A.Now(),
              schedule = rpc and A.RpcPollTimes() or A.PollTimes(), tid = A.activeTid }   -- 결과는 시작한 스레드로 (24.1)
  S.lastSchedule = q.schedule
  -- 수집 함수 하나가 만든 테이블을 전송과 미리보기에 같이 쓴다 (계약 9.3)
  local info = A.CollectQuery(intent, text)
  info.turn = S.turn
  info = A.FitQuery(info, q.qid, q.start, A.seq + 1)
  q.text = info.text
  S.sentPreview = A.PreviewText(info)
  S.sentText = info.text
  local ok, err = A.Emit("Q", A.QueryFields(info, q.qid, q.start))
  A.Pump()
  if not ok then
    S.status = "error"
    S.statusText = L("오류: 질의를 보내지 못했습니다")
    A.ReportError(err)
    refresh()
    return false, "send"
  end
  S.busy = true
  S.q = q
  S.result = nil
  S.status = "busy"
  S.statusText = L("조회 중 %s초", 0)
  -- 말풍선: 사용자(칩이면 칩 이름) + 조회 중
  A.ChatAdd({ role = "user", text = (intent == "ask") and info.text or L(A.PRESET_LABEL[intent]) }, q.tid)
  q.pendingId = A.ChatAdd({ role = "pending", t0 = q.t0 }, q.tid)
  refresh()
  scheduleNext(q)
  -- 조회 중 표시 갱신 (점 애니메이션 0.4초, 경과 초)
  local function tick()
    if S.q ~= q then return end
    local stage = A.QueryStageText(q)
    S.statusText = L("조회 중 %s초", A.ElapsedSec(q)) .. (stage and (" · " .. stage) or "")
    if type(A.UpdatePending) == "function" then pcall(A.UpdatePending) end
    A.After(0.4, tick)
  end
  A.After(0.4, tick)
  return true
end

function A.Cancel()
  if not S.busy then return false end
  finish("cancel", L("취소됨"), "cancel")
  return true
end

-- 오류 말풍선의 '다시 시도'
function A.Retry(msgId)
  local m = A.ChatFind(msgId)
  if not m or type(m.retry) ~= "table" then return false, "noretry" end
  return A.Ask(m.retry.intent, m.retry.text)
end
