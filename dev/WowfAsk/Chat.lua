-- WowfAsk Chat: 대화 스레드와 메시지 모델, 저장 (계약 12.2, 24절 v10.0). 표시는 UI.lua.
-- 메시지: { id, role = "user"|"bot"|"pending"|"error", text?, lines?, refs?, conf?, src?, cached?, ms?, retry?, t0? }
-- 스레드: WowfAskDB.threads[tid] = { id, title, created, updated, unread, auto, turns = { {q, lines, refs, conf, src, ts, qid}, ... } }
--         WowfAskDB.order = { tid, ... } (최근 갱신 순), WowfAskDB.activeTid.
-- 메시지(세션)는 스레드별 목록 A.threadChat[tid] 에 있고, A.chat 은 활성 스레드 목록을 가리킨다.
-- 저장은 턴 단위(화면 표시용 최근 A.THREAD_TURNS_SHOWN 턴), 스레드는 최근 사용한 A.THREAD_MAX 개(LRU). 캐릭터명·메타는 넣지 않는다. 이전 형식 WowfAskDB.chat 은 지우지 않고 한 번 이전한다.
local A = WowfAsk

A.CHAT_MEM = 60
-- 상수 (24.2 사용자 정정 2026-12-03): "10" 은 스레드 수(LRU)다. 모델로 보내는 이전 대화(4턴)와 화면 표시용 턴은 별개.
A.THREAD_MAX = 10            -- 채팅 스레드는 최근 사용한 10개만 유지(LRU: 질문하거나 열면 맨 앞으로)
A.THREAD_TURNS_SHOWN = 10    -- 스레드 안 화면 표시용 이력(영속 저장 턴 수). 모델 전송 맥락과 무관
A.HIST_SEND_MAX = 4          -- 서비스가 모델에 보내는 이전 대화 턴 수(미리보기 N 상한). 애드온은 본문을 보내지 않는다
A.TURN_LINES_BYTES = 3072
A.TURN_REFS = 8
A.THREAD_BYTES = 40960
A.ALL_BYTES = 409600
A.TITLE_MAX = 24
A.NEW_TITLE = "새 채팅"

A.chat = {}
A.chatSeq = 0
A.threadChat = {}   -- tid -> 메시지 목록 (세션)
A.msgTid = {}       -- 메시지 id -> tid
A.activeTid = nil

local function changedActive(msg)
  if type(A.OnChatChanged) == "function" then
    local ok, err = pcall(A.OnChatChanged, msg)
    if not ok then A.ReportError(err) end
  end
end

local function threadsChanged()
  if type(A.OnThreadsChanged) == "function" then
    local ok, err = pcall(A.OnThreadsChanged)
    if not ok then A.ReportError(err) end
  end
end

-- 메시지가 활성 스레드면 다시 그리고, 아니면 데이터만 갱신하고 읽지 않음 표시
local function changed(msg, tid)
  tid = tid or (msg and A.msgTid[msg.id]) or A.activeTid
  if tid == A.activeTid then
    changedActive(msg)
  elseif msg and (msg.role == "bot" or msg.role == "error") then
    local t = A.Thread(tid)
    if t then t.unread = true end
    threadsChanged()
  end
end

---------------------------------------------------------------------------
-- 저장소
---------------------------------------------------------------------------
local function store()
  local db = A.DB()
  db.global = type(db.global) == "table" and db.global or {}
  if db.global.schema == nil then db.global.schema = 10 end
  db.threads = type(db.threads) == "table" and db.threads or {}
  db.order = type(db.order) == "table" and db.order or {}
  return db
end
A.ThreadStore = store

function A.Thread(tid)
  if not tid then return nil end
  local t = store().threads[tid]
  if type(t) == "table" then return t end
  return nil
end

-- 대화 구분 전송 (전체 설정, 기본 켜짐)
function A.SendTid()
  return store().global.sendTid ~= false
end

function A.NewTid()
  local db = store()
  for _ = 1, 20 do
    local seed = math.floor((A.Ms() * 7919) % 2147483647) + A.Epoch() + A.chatSeq * 104729
    local okr, r = pcall(math.random, 0, 65535)
    local v = ((okr and r or 0) * 65536 + seed) % 4294967296
    local tid = string.format("%08x", v)
    if not db.threads[tid] then return tid end
    A.chatSeq = A.chatSeq + 1
  end
  return string.format("%08x", (A.Epoch() * 31 + A.chatSeq) % 4294967296)
end

local function orderRemove(tid)
  local order = store().order
  for i = #order, 1, -1 do if order[i] == tid then table.remove(order, i) end end
end

function A.ThreadTouch(tid)
  local t = A.Thread(tid)
  if not t then return end
  t.updated = A.Epoch()
  orderRemove(tid)
  table.insert(store().order, 1, tid)
end

-- THREAD 프레임 (24.3): op=new|del|ren, tid, (ren) title. pump 없음. 대화 구분 전송이 꺼지면 보내지 않음.
function A.SendThreadFrame(op, tid, title)
  if not A.SendTid() or not A.CanSend() then return false end
  local f = { { "op", op }, { "tid", tid } }
  if op == "ren" and title then f[#f+1] = { "title", title } end
  A.Emit("THREAD", f)
  return true
end

local function cleanTitle(s)
  s = tostring(s or "")
  s = string.gsub(s, "[%z\1-\31\127|]", " ")
  s = A.Trim(s)
  if s == "" then return nil end
  return A.Utf8Truncate(s, A.TITLE_MAX)
end
A.CleanTitle = cleanTitle

-- 새 스레드. send=false 면 THREAD new 를 보내지 않는다(처음 실행·이전 때)
function A.ThreadCreate(title, send)
  local db = store()
  local tid = A.NewTid()
  local now = A.Epoch()
  db.threads[tid] = { id = tid, title = cleanTitle(title) or A.NEW_TITLE, created = now, updated = now, unread = false,
                      auto = (title == nil), turns = {} }
  table.insert(db.order, 1, tid)
  A.threadChat[tid] = nil   -- 메시지 목록은 처음 볼 때 저장 턴에서 만든다(이전 때 턴을 나중에 채우므로)
  -- 10개 상한(LRU): 가장 오래 사용하지 않은 스레드(활성·진행 중 질의 제외)를 지우고 알림 + THREAD del
  while #db.order > A.THREAD_MAX do
    local victim
    for i = #db.order, 1, -1 do
      local v = db.order[i]
      local busyTid = A.state and A.state.q and A.state.q.tid
      if v ~= tid and v ~= A.activeTid and v ~= busyTid then victim = v; break end
    end
    if not victim then break end
    local vt = db.threads[victim]
    A.ThreadDelete(victim, true)
    if type(A.Notice) == "function" then pcall(A.Notice, "대화가 " .. A.THREAD_MAX .. "개를 넘어 가장 오래 사용하지 않은 대화를 지웠습니다: " .. ((vt and vt.title) or victim)) end
  end
  if send ~= false then A.SendThreadFrame("new", tid) end
  threadsChanged()
  return tid
end

function A.ThreadRename(tid, title)
  local t = A.Thread(tid)
  local clean = cleanTitle(title)
  if not t or not clean then return false end
  t.title = clean
  t.auto = false
  A.SendThreadFrame("ren", tid, clean)
  threadsChanged()
  return true
end

-- 스레드 삭제 (백엔드 스레드 메모리 삭제 요청 THREAD del). quiet: 상한 정리용
function A.ThreadDelete(tid, quiet)
  local db = store()
  if not db.threads[tid] then return false end
  if A.state and A.state.q and A.state.q.tid == tid and type(A.Cancel) == "function" then A.Cancel() end
  for _, m in ipairs(A.threadChat[tid] or {}) do A.msgTid[m.id] = nil end
  db.threads[tid] = nil
  A.threadChat[tid] = nil
  orderRemove(tid)
  A.SendThreadFrame("del", tid)
  if A.activeTid == tid then
    local nextTid = db.order[1]
    if not nextTid then nextTid = A.ThreadCreate(nil, true) end
    A.SwitchThread(nextTid)
  end
  if not quiet then threadsChanged() end
  return true
end

---------------------------------------------------------------------------
-- 메시지 (스레드별)
---------------------------------------------------------------------------
-- 저장된 턴에서 메시지 목록을 만든다 (refs 가 있는 만큼 링크, 없으면 평문)
local function buildFromTurns(tid)
  local list = {}
  local t = A.Thread(tid)
  for _, turn in ipairs((t and t.turns) or {}) do
    if type(turn) == "table" then
      if type(turn.q) == "string" then
        A.chatSeq = A.chatSeq + 1
        list[#list+1] = { id = A.chatSeq, role = "user", text = turn.q }
        A.msgTid[A.chatSeq] = tid
      end
      if type(turn.lines) == "table" and #turn.lines > 0 then
        A.chatSeq = A.chatSeq + 1
        list[#list+1] = { id = A.chatSeq, role = "bot", lines = A.CleanLines(turn.lines), refs = A.CopyRefs(turn.refs),
                          conf = turn.conf, src = turn.src, qid = turn.qid, truncated = turn.cut }
        A.msgTid[A.chatSeq] = tid
      end
    end
  end
  return list
end

function A.ThreadMsgs(tid)
  if not tid then return {} end
  local list = A.threadChat[tid]
  if not list then
    list = buildFromTurns(tid)
    A.threadChat[tid] = list
  end
  return list
end

function A.ChatFind(id)
  local tid = A.msgTid[id]
  local list = tid and A.threadChat[tid]
  if not list then return nil end
  for i = 1, #list do if list[i].id == id then return list[i], i, tid end end
  return nil
end

function A.ChatAdd(msg, tid)
  tid = tid or A.activeTid
  local list = A.ThreadMsgs(tid)
  A.chatSeq = A.chatSeq + 1
  msg.id = A.chatSeq
  list[#list+1] = msg
  A.msgTid[msg.id] = tid
  while #list > A.CHAT_MEM do
    local old = table.remove(list, 1)
    A.msgTid[old.id] = nil
  end
  local t = A.Thread(tid)
  if t and msg.role == "user" then
    msg.ts = msg.ts or A.Epoch()
    t.tn = (t.tn or 0) + 1
    A.ThreadTouch(tid)   -- LRU: 질문하면 맨 앞으로
    -- 질문 이력 10개(24.2): 11번째 질문이 생기면 가장 오래된 턴(질문과 그 답)을 화면에서도 뺀다
    local users = 0
    for _, m in ipairs(list) do if m.role == "user" then users = users + 1 end end
    while users > A.THREAD_TURNS_SHOWN and #list > 1 do
      local old = table.remove(list, 1)
      A.msgTid[old.id] = nil
      if old.role == "user" then users = users - 1 end
      while #list > 1 and list[1].role ~= "user" do
        local o2 = table.remove(list, 1)
        A.msgTid[o2.id] = nil
      end
    end
    -- 첫 질문으로 제목 자동 생성
    if t.auto and t.title == A.NEW_TITLE and type(msg.text) == "string" then
      t.title = cleanTitle(msg.text) or t.title
      threadsChanged()
    end
  end
  A.ChatSave(tid)
  changed(msg, tid)
  return msg.id
end

function A.ChatReplace(id, msg)
  local _, i, tid = A.ChatFind(id)
  tid = tid or A.msgTid[id] or A.activeTid
  local list = A.ThreadMsgs(tid)
  msg.id = id
  A.msgTid[id] = tid
  if i then list[i] = msg else list[#list+1] = msg end
  A.ChatSave(tid)
  changed(msg, tid)
end

function A.ChatRemove(id)
  local _, i, tid = A.ChatFind(id)
  if not i then return end
  table.remove(A.threadChat[tid], i)
  A.msgTid[id] = nil
  A.ChatSave(tid)
  if tid == A.activeTid then changedActive(nil) end
end

-- 대화 지우기: 현재 스레드의 대화만 (설정·캐릭터 상태·다른 스레드는 그대로)
function A.ChatClear()
  local tid = A.activeTid
  for _, m in ipairs(A.threadChat[tid] or {}) do A.msgTid[m.id] = nil end
  A.threadChat[tid] = {}
  A.chat = A.threadChat[tid]
  local t = A.Thread(tid)
  if t then t.turns = {}; t.title = A.NEW_TITLE; t.auto = true end
  changedActive(nil)
  threadsChanged()
end

-- 전체 지우기: 모든 스레드만 (설정·캐릭터 상태는 그대로)
function A.ChatClearAll()
  local db = store()
  if A.state and A.state.busy and type(A.Cancel) == "function" then A.Cancel() end
  for _, tid in ipairs(db.order) do A.SendThreadFrame("del", tid) end
  db.threads, db.order = {}, {}
  A.activeTid = nil
  A.threadChat, A.msgTid = {}, {}
  local tid = A.ThreadCreate(nil, true)
  A.SwitchThread(tid)
  threadsChanged()
end

---------------------------------------------------------------------------
-- 턴 저장 (24.2): 화면 표시용 최근 A.THREAD_TURNS_SHOWN 턴, 답 줄 합 3KB(넘으면 자르고 cut 표시), refs 8, 스레드 40KB, 전체 400KB
---------------------------------------------------------------------------
local function turnSize(turn)
  local n = string.len(turn.q or "") + 40
  for _, l in ipairs(turn.lines or {}) do n = n + string.len(l) + 4 end
  for _, r in ipairs(turn.refs or {}) do n = n + 24 + string.len(r.n or "") + string.len(r.ko or "") end
  return n
end

local function capLines(lines)
  local out, total, cut = {}, 0, false
  for _, l in ipairs(lines or {}) do
    if total + string.len(l) > A.TURN_LINES_BYTES then
      local rest = A.TURN_LINES_BYTES - total
      if rest > 3 then out[#out+1] = A.Utf8TruncateBytes(l, rest - 3) .. "…" end
      cut = true
      break
    end
    out[#out+1] = l
    total = total + string.len(l)
  end
  return out, cut
end

local function threadSize(t)
  local n = 0
  for _, turn in ipairs(t.turns or {}) do n = n + turnSize(turn) end
  return n
end

function A.ChatSave(tid)
  tid = tid or A.activeTid
  local t = A.Thread(tid)
  if not t then return end
  local list = A.threadChat[tid] or {}
  local turns = {}
  local cur
  for i = 1, #list do
    local m = list[i]
    if m.role == "user" then
      cur = { q = m.text, ts = m.ts or A.Epoch() }
      turns[#turns+1] = cur
    elseif m.role == "bot" and cur and not m.superseded and not m.partialFacts then
      -- 시간 초과 폴백(확인된 사실만)과 중간 답은 저장하지 않는다(질문만 남는다)
      local lines, cut = capLines(A.CleanLines(m.lines))
      local refs = A.CopyRefs(m.refs)
      while #refs > A.TURN_REFS do table.remove(refs) end
      cur.lines, cur.refs, cur.conf, cur.src, cur.qid, cur.cut = lines, refs, m.conf, m.src, m.qid, (cut or m.truncated) and true or nil
    end
  end
  while #turns > A.THREAD_TURNS_SHOWN do table.remove(turns, 1) end
  local before = #(t.turns or {})
  t.turns = turns
  while #t.turns > 1 and threadSize(t) > A.THREAD_BYTES do table.remove(t.turns, 1) end
  if #turns > 0 or before > 0 then t.updated = A.Epoch() end   -- 마지막 시각만(목록 순서는 질문/열기 때 ThreadTouch, LRU)
  -- 전체 400KB: 가장 오래 갱신되지 않은 스레드의 오래된 턴부터
  local db = store()
  local total = 0
  for _, tt in pairs(db.threads) do total = total + threadSize(tt) end
  local guard = 0
  while total > A.ALL_BYTES and guard < 1000 do
    guard = guard + 1
    local victim
    for i = #db.order, 1, -1 do
      local vt = db.threads[db.order[i]]
      if vt and #vt.turns > 0 and db.order[i] ~= tid then victim = vt; break end
    end
    victim = victim or t
    if #victim.turns == 0 then break end
    total = total - turnSize(table.remove(victim.turns, 1))
  end
end

-- 질문 번호 tn: 그 스레드에서 이번 질문의 번호(누적, 10턴 정리와 무관하게 증가)
function A.ThreadTurnNo(tid)
  local t = A.Thread(tid)
  return t and ((t.tn or 0) + 1) or 1
end

-- 대화 기억 (26.2 / 9.7, 기본 켜짐): 끄면 Q 에 nomem=1 (백엔드가 이전 대화를 보내지도 저장하지도 않음)
function A.MemoryOn()
  return store().global.memory ~= false
end

-- Q 의 tid / tn (24.3), nomem, 미리보기용 이전 대화 턴 수(hist = min(턴 수, 4)). 대화 구분 전송이 꺼져 있으면 tid/tn 을 넣지 않는다.
-- 이전 대화 내용 자체는 Q 로 보내지 않는다: 서비스가 이 PC 의 스레드 메모리(L1)에서 조립한다(26.1~26.2, Q 3500바이트 한도).
function A.ThreadQueryInfo(info, tid)
  if not A.MemoryOn() then
    info.nomem = 1
  else
    local t = tid and A.Thread(tid)
    info.hist = t and math.min(#(t.turns or {}), A.HIST_SEND_MAX) or 0
  end
  if not tid or not A.SendTid() or not A.Thread(tid) then return info end
  info.tid = tid
  info.tn = A.ThreadTurnNo(tid)
  return info
end

---------------------------------------------------------------------------
-- 활성 스레드 전환 / 로드(이전 형식 이전)
---------------------------------------------------------------------------
function A.SwitchThread(tid)
  if not A.Thread(tid) then return false end
  if type(A.OnThreadLeave) == "function" and A.activeTid then pcall(A.OnThreadLeave, A.activeTid) end
  A.activeTid = tid
  store().activeTid = tid
  A.ThreadTouch(tid)   -- LRU: 열면 맨 앞으로 (updated 도 갱신)
  A.chat = A.ThreadMsgs(tid)
  local t = A.Thread(tid)
  t.unread = false
  if type(A.OnThreadEnter) == "function" then
    local ok, err = pcall(A.OnThreadEnter, tid)
    if not ok then A.ReportError(err) end
  else
    changedActive(nil)
  end
  threadsChanged()
  return true
end

-- 이전 형식(WowfAskDB.chat: {r="u",t}/{r="b",lines,...}) -> 스레드 "이전 대화" (원본은 지우지 않는다)
local function migrate(db)
  local old = db.chat
  if type(old) ~= "table" or #old == 0 then return nil end
  local tid = A.ThreadCreate("이전 대화", false)
  local t = db.threads[tid]
  t.auto = false
  local turns = {}
  local cur
  for _, e in ipairs(old) do
    if type(e) == "table" then
      if e.r == "u" and type(e.t) == "string" then
        cur = { q = e.t, ts = A.Epoch() }
        turns[#turns+1] = cur
      elseif e.r == "b" and cur then
        cur.lines, cur.refs, cur.conf, cur.src = A.CleanLines(e.lines), A.CopyRefs(e.refs), e.conf, e.src
      end
    end
  end
  while #turns > A.THREAD_TURNS_SHOWN do table.remove(turns, 1) end
  t.turns = turns
  db.global.migratedChat = true
  return tid
end

function A.ChatLoad()
  local db = store()
  A.threadChat, A.msgTid = {}, {}
  local first = (next(db.threads) == nil)
  local active = db.activeTid
  if first then
    active = (not db.global.migratedChat) and migrate(db) or nil
    if not active then active = A.ThreadCreate(nil, false) end
  end
  if not A.Thread(active) then active = db.order[1] end
  if not active then active = A.ThreadCreate(nil, false) end
  -- order 정리(없는 tid 제거, 빠진 tid 추가)
  local seen, order = {}, {}
  for _, tid in ipairs(db.order) do if db.threads[tid] and not seen[tid] then seen[tid] = true; order[#order+1] = tid end end
  for tid in pairs(db.threads) do if not seen[tid] then order[#order+1] = tid end end
  db.order = order
  A.activeTid = active
  db.activeTid = active
  A.chat = A.ThreadMsgs(active)
  changedActive(nil)
end
