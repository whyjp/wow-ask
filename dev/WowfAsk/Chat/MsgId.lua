-- WowfAsk MsgId: 질의 ID `<스레드 코드>-<일련번호>` (계약 28절).
-- 이 ID 하나가 Q 의 qid(전송 키), 슬롯 레코드 qid 검사, 말풍선 아래 `ID …`, 서비스 내부 키, 대시보드, 질의 기록, 비용 기록,
-- 로그에 모두 그대로 쓰인다. 다른 ID 계통은 없다.
-- 스레드 코드: 대화를 만들 때 한 번 발번(대문자·숫자 6자, 피하지 못하면 7자). 일련번호: 그 대화 안에서 질의마다 1부터
-- 증가, 3자리 0 채움(001~999), 999 다음은 1000, 1001 ... 코드와 마지막 번호는 스레드 레코드(threads[tid].code / .mseq)에
-- 있어 /reload·재접속 뒤에도 이어진다. 번호는 질의를 보내기 전에 올리고 되돌리지 않는다.
local A = WowfAsk

-- 알파벳(한 곳): 2-9 와 A-Z 에서 작은 글꼴에서 헷갈리는 묶음 0/O, 1/I/L, 2/Z, 5/S, 8/B, U/V 의 숫자 0·1 과 글자
-- O·I·L·Z·S·B·U·V 를 뺐다. 26개, 6자 조합 26^6 = 308,915,776.
A.MSGID_ALPHABET = "23456789ACDEFGHJKMNPQRTWXY"
A.MSGID_LEN = 6          -- 기본 코드 길이
A.MSGID_LEN_MAX = 7      -- 6자로 MSGID_TRIES 번 뽑아도 겹치면 7자로 늘린다(8자 이상으로 늘리지 않는다)
A.MSGID_TRIES = 20       -- 길이마다 다시 뽑는 횟수 상한
A.MSGID_USED_MAX = 200   -- 지운 대화의 코드도 최근 200개까지 기억해 다시 뽑지 않는다(WowfAskDB.global.msgCodes)
A.MSGID_V = 1            -- 저장 형식 버전(WowfAskDB.global.msgIdV). 다르면 대화 기록을 버린다(A.MsgIdStoreCheck)

-- 001 ~ 999, 그다음 1000 ...
function A.MsgSerial(n)
  return string.format("%03d", n)
end

local function usedCodes(db)
  local used = {}
  for _, t in pairs(db.threads) do
    if type(t) == "table" and type(t.code) == "string" then used[t.code] = true end
  end
  if type(db.global.msgCodes) == "table" then
    for _, c in ipairs(db.global.msgCodes) do if type(c) == "string" then used[c] = true end end
  end
  if A.msgSession and A.msgSession.code then used[A.msgSession.code] = true end
  return used
end

local mix = 0
local function draw(len)
  local alpha = A.MSGID_ALPHABET
  local n = string.len(alpha)
  -- math.random 시드를 바꿀 수 없을 때를 대비해 시계 값을 섞는다(A.MakeSid 와 같은 방식)
  mix = mix + 1
  local seed = math.floor((A.Ms() * 1000) % 2147483647) + A.Epoch() + mix * 104729
  local out = {}
  for i = 1, len do
    local ok, v = pcall(math.random, 1, n)
    local r = (ok and type(v) == "number") and v or 1
    seed = (seed * 1103515245 + 12345) % 2147483648
    r = ((r - 1 + seed) % n) + 1
    out[i] = string.sub(alpha, r, r)
  end
  return table.concat(out)
end

-- 새 코드: 저장된 모든 스레드 코드, 최근 발번한 코드, 이 세션 코드와 겹치지 않게 뽑고 최근 코드에 기록한다.
-- 6자로 A.MSGID_TRIES 번 안에 못 피하면 7자로 늘려 같은 방식으로 뽑는다.
function A.NewMsgCode()
  local db = A.ThreadStore()
  local used = usedCodes(db)
  local code
  for len = A.MSGID_LEN, A.MSGID_LEN_MAX do
    for _ = 1, A.MSGID_TRIES do
      code = draw(len)
      if not used[code] then
        local ring = type(db.global.msgCodes) == "table" and db.global.msgCodes or {}
        ring[#ring+1] = code
        while #ring > A.MSGID_USED_MAX do table.remove(ring, 1) end
        db.global.msgCodes = ring
        return code
      end
    end
  end
  return code   -- 7자(조합 26^7)에서도 20번 연속 충돌은 사실상 없다. 서비스는 같은 ID 를 28.4 규칙으로 다룬다
end

-- 다음 질의 ID. 대화 구분 전송이 꺼져 있거나(서비스에 대화 묶음을 알리지 않기로 한 경우) 스레드가 없으면
-- 이 세션에서만 쓰는 코드와 번호를 쓴다.
function A.NextMsgId(tid)
  local t = tid and A.Thread(tid)
  if t and A.SendTid() and type(t.code) == "string" then
    t.mseq = (tonumber(t.mseq) or 0) + 1
    return t.code .. "-" .. A.MsgSerial(t.mseq)
  end
  if not A.msgSession then A.msgSession = { code = A.NewMsgCode(), n = 0 } end
  A.msgSession.n = A.msgSession.n + 1
  return A.msgSession.code .. "-" .. A.MsgSerial(A.msgSession.n)
end

-- 저장 형식 확인(A.ChatLoad 맨 앞, 한 곳): msgIdV 가 다른 저장값의 대화 기록(threads, order, activeTid, chat)은 옮기지 않고
-- 버린다. 설정(global 의 sendTid·memory 등, 페르소나, 창 위치, 캐릭터 상태)은 그대로 둔다.
function A.MsgIdStoreCheck(db)
  if db.global.msgIdV == A.MSGID_V then return false end
  db.threads, db.order, db.activeTid = {}, {}, nil
  db.chat = nil
  db.global.migratedChat = nil
  db.global.msgCodes = nil
  db.global.msgIdV = A.MSGID_V
  return true
end
