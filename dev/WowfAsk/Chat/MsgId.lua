-- WowfAsk MsgId: 사람이 읽는 메시지 ID `<스레드 코드>-<일련번호>` (계약 28절).
-- 스레드 코드: 대화마다 한 번 발번(대문자·숫자 6자, 헷갈리는 문자 제외). 일련번호: 그 대화 안에서 질의마다 1부터
-- 증가, 3자리 0 채움(001~999), 999 다음은 1000, 1001 ... (자릿수만 늘어남). 코드와 마지막 번호는 스레드 레코드
-- (WowfAskDB.threads[tid].code / .mseq)에 있어 /reload·재접속 뒤에도 이어진다. 번호는 질의를 보내기 전에 올리고
-- 되돌리지 않는다(오류·취소·다시 시도·삭제로 재사용하지 않음).
-- 이 ID 는 표시·조회용이다. 전송 키(Q 의 qid = <sid>-<세션 번호>)는 그대로 두고 Q 의 qref 필드로 함께 보낸다.
local A = WowfAsk

-- 알파벳(한 곳): 2-9 와 A-Z 에서 0/O, 1/I/L, 2/Z, 5/S, 8/B, U/V 처럼 작은 글꼴에서 헷갈리는 쌍의 글자 쪽을 뺐다.
-- 26개, 6자 조합 26^6 = 308,915,776. 엄밀한 16진수(0-9A-F)를 원하면 이 상수만 바꾸면 된다.
A.MSGID_ALPHABET = "23456789ACDEFGHJKMNPQRTWXY"
A.MSGID_LEN = 6
A.MSGID_USED_MAX = 200   -- 지운 대화의 코드도 최근 200개까지 기억해 다시 뽑지 않는다(WowfAskDB.global.msgCodes)

-- 001 ~ 999, 그다음 1000 ...
function A.MsgSerial(n)
  return string.format("%03d", n)
end

local function usedCodes()
  local db = A.ThreadStore()
  local used = {}
  for _, t in pairs(db.threads) do
    if type(t) == "table" and type(t.code) == "string" then used[t.code] = true end
  end
  local ring = db.global.msgCodes
  if type(ring) == "table" then
    for _, c in ipairs(ring) do if type(c) == "string" then used[c] = true end end
  end
  if A.msgSession and A.msgSession.code then used[A.msgSession.code] = true end
  return used, db
end

local mix = 0
local function draw()
  local alpha = A.MSGID_ALPHABET
  local n = string.len(alpha)
  -- math.random 시드를 바꿀 수 없을 때를 대비해 시계 값을 섞는다(A.MakeSid 와 같은 방식)
  mix = mix + 1
  local seed = math.floor((A.Ms() * 1000) % 2147483647) + A.Epoch() + mix * 104729
  local out = {}
  for i = 1, A.MSGID_LEN do
    local ok, v = pcall(math.random, 1, n)
    local r = (ok and type(v) == "number") and v or 1
    seed = (seed * 1103515245 + 12345) % 2147483648
    r = ((r - 1 + seed) % n) + 1
    out[i] = string.sub(alpha, r, r)
  end
  return table.concat(out)
end

-- 지금 저장된 모든 스레드 코드, 최근 쓴 코드, 이 세션 코드와 겹치지 않는 새 코드. 기록은 호출한 쪽이 한다.
function A.NewMsgCode()
  local used = usedCodes()
  local code
  for _ = 1, 50 do
    code = draw()
    if not used[code] then return code end
  end
  return code   -- 50번 연속 충돌은 사실상 없다(조합 3억). 서비스가 접미사(b, c, …)로 한 번 더 가른다
end

local function remember(db, code)
  local ring = type(db.global.msgCodes) == "table" and db.global.msgCodes or {}
  ring[#ring+1] = code
  while #ring > A.MSGID_USED_MAX do table.remove(ring, 1) end
  db.global.msgCodes = ring
end

-- 스레드의 코드(없으면 발번해 저장). 처음 질문할 때 발번하므로 이전 형식·이전된 스레드도 같은 길을 탄다.
function A.ThreadCode(tid)
  local t = A.Thread(tid)
  if not t then return nil end
  if type(t.code) ~= "string" or t.code == "" then
    local _, db = usedCodes()
    t.code = A.NewMsgCode()
    remember(db, t.code)
  end
  return t.code
end

-- 다음 메시지 ID. 스레드가 없거나 대화 구분 전송이 꺼져 있으면(서비스에 대화 묶음을 알리지 않기로 한 경우)
-- 이 세션에서만 쓰는 코드와 번호를 쓴다.
function A.NextMsgId(tid)
  local t = tid and A.Thread(tid)
  if t and A.SendTid() then
    local code = A.ThreadCode(tid)
    t.mseq = (tonumber(t.mseq) or 0) + 1
    return code .. "-" .. A.MsgSerial(t.mseq)
  end
  if not A.msgSession then
    local _, db = usedCodes()
    A.msgSession = { code = A.NewMsgCode(), n = 0 }
    remember(db, A.msgSession.code)
  end
  A.msgSession.n = A.msgSession.n + 1
  return A.msgSession.code .. "-" .. A.MsgSerial(A.msgSession.n)
end
