-- WowfAsk Meta: 질의 내용 수집 (계약 9.2). 미리보기와 Q 프레임이 같은 테이블을 쓴다.
-- Q 메타로 읽지도 보내지도 않는 것: 캐릭터명, 렐름, 길드, 파티원 이름, 골드, 인벤토리/은행, 채팅, 우편, 계정, 친구.
local A = WowfAsk
local L = A.L

A.FRAME_MAX = 3500
A.TEXT_MAX_CHARS = 200
A.QUEST_MAX, A.QUEST_CHARS, A.PROF_MAX = 15, 30, 6   -- 계약 11.1: 퀘스트 15개, 제목 30자

---------------------------------------------------------------------------
-- UTF-8 문자 단위 자르기
---------------------------------------------------------------------------
function A.Utf8Truncate(s, maxChars)
  if type(s) ~= "string" then return "" end
  local i, n, len = 1, 0, string.len(s)
  while i <= len do
    if n >= maxChars then return string.sub(s, 1, i - 1) end
    local c = string.byte(s, i)
    local step = 1
    if c >= 0xF0 then step = 4 elseif c >= 0xE0 then step = 3 elseif c >= 0xC0 then step = 2 end
    i = i + step
    n = n + 1
  end
  return s
end

function A.Utf8Len(s)
  local n = 0
  for _ in string.gmatch(s or "", "[^\128-\191]") do n = n + 1 end
  return n
end

local function trim(s)
  if type(s) ~= "string" then return "" end
  return (string.gsub(string.gsub(s, "^%s+", ""), "%s+$", ""))
end
A.Trim = trim

-- 질문 텍스트 정리: 입력줄 링크를 이름 평문으로, 제어문자 제거, 한 줄, 200자.
-- 전송(Q text), 질문 말풍선, 대화 제목, 미리보기, 전송 버튼 판단이 모두 이 함수를 거친다(이스케이프 코드가 서버로 가지 않는다)
function A.CleanText(s)
  s = A.InputPlain(tostring(s or ""))
  s = string.gsub(s, "[%z\1-\31\127]", " ")   -- %c 는 로캘에 따라 UTF-8 바이트를 잡을 수 있어 명시 범위 사용
  return A.Utf8Truncate(trim(s), A.TEXT_MAX_CHARS)
end

---------------------------------------------------------------------------
-- 입력줄 링크 (계약 40.5): 퀘스트 고르기가 입력줄에 넣는 하이퍼링크 `|cAARRGGBB|Hquest:<id>:<lv>|h[이름]|h|r`.
-- 입력줄 원문(GetText)에는 이스케이프가 들어 있고, 질문 글자 수(0/200)와 전송 글은 링크를 이름 평문으로 바꾼 뒤의 것으로 센다.
-- UI/QuestPicker.lua 가 없어도(TOC 미로드) 이 함수들은 있다(붙여 넣은 링크도 같은 규칙).
---------------------------------------------------------------------------
A.INPUT_RAW_MAX = 1000   -- 입력줄 SetMaxLetters(원문 상한, 이스케이프 포함). 질문 200자 상한은 A.InputRepair 가 평문 길이로 지킨다

-- 원문 -> 평문: 링크는 대괄호 안 이름만 남기고, 나머지 색·링크 코드 조각(|c........, |r, |H...|h, |h)은 지운다.
-- `||`(입력줄에 친 `|` 글자)는 그대로 둔다. 이름에는 `|` 가 없다(A.QuestPickerName 이 지운다).
function A.InputPlain(s)
  if type(s) ~= "string" then return "" end
  if not string.find(s, "|", 1, true) then return s end
  s = string.gsub(s, "||", "\1")
  s = string.gsub(s, "|c%x%x%x%x%x%x%x%x|H[^|]*|h%[([^|]*)%]|h|r", "%1")
  s = string.gsub(s, "|H[^|]*|h%[([^|]*)%]|h", "%1")
  s = string.gsub(s, "|H[^|]*|h", "")
  s = string.gsub(s, "|c%x%x%x%x%x%x%x%x", "")
  s = string.gsub(s, "|[rh]", "")
  return (string.gsub(s, "\1", "||"))
end

-- 평문 길이(문자 수): 입력줄 글자 수 표시와 200자 상한의 기준
function A.InputPlainLen(s)
  return A.Utf8Len(A.InputPlain(s))
end

-- i 번째 바이트의 `|` 가 친 글자(`||` 의 둘째)인가: 바로 앞에 이어진 `|` 가 홀수 개면 이스케이프된 `|` 다
local function escaped(s, i)
  local n = 0
  while i - n - 1 >= 1 and string.byte(s, i - n - 1) == 124 do n = n + 1 end
  return n % 2 == 1
end

-- 원문 안 링크 구간 목록 { {시작 바이트, 끝 바이트}, ... }: `|H...|h...|h` 와 바로 앞 `|c........`, 바로 뒤 `|r` 까지 한 덩어리
function A.InputLinkSpans(s)
  local out, i = {}, 1
  if type(s) ~= "string" then return out end
  while true do
    local a, b = string.find(s, "|H[^|]*|h[^|]*|h", i)
    if not a then break end
    if not escaped(s, a) then                               -- `||H` 는 친 글자
      if a > 10 and string.find(string.sub(s, a - 10, a - 1), "^|c%x%x%x%x%x%x%x%x$") and not escaped(s, a - 10) then a = a - 10 end
      if string.sub(s, b + 1, b + 2) == "|r" then b = b + 2 end
      out[#out + 1] = { a, b }
    end
    i = b + 1
  end
  return out
end

local function isCont(s, i)
  local c = string.byte(s, i)
  return c ~= nil and c >= 0x80 and c < 0xC0
end

-- i 번째 바이트가 글자 가운데인가: UTF-8 연속 바이트이거나 `||`(친 `|` 한 글자)의 둘째 `|`
local function midChar(s, i)
  return isCont(s, i) or (string.byte(s, i) == 124 and escaped(s, i))
end

-- 두 글의 공통 앞부분·뒷부분 바이트 수(UTF-8 글자와 `||` 경계에 맞춤). p + q 는 짧은 글 길이를 넘지 않는다
function A.TextDiff(a, b)
  local la, lb = string.len(a), string.len(b)
  local p = 0
  while p < la and p < lb and string.byte(a, p + 1) == string.byte(b, p + 1) do p = p + 1 end
  while p > 0 and (midChar(a, p + 1) or midChar(b, p + 1)) do p = p - 1 end
  local q, lim = 0, math.min(la, lb) - p
  while q < lim and string.byte(a, la - q) == string.byte(b, lb - q) do q = q + 1 end
  while q > 0 and midChar(a, la - q + 1) do q = q - 1 end   -- 뒷부분은 직전 글 기준(지금 글의 깨진 링크 끝 `|` 와 `||` 가 붙으면 짝을 잘못 센다)
  return p, q
end

-- 링크 경계에 맞춘 공통 앞·뒷부분: 앞부분이 끝나는 곳이나 뒷부분이 시작하는 곳이 두 글 어느 쪽이든 링크 안쪽이면 그 링크 밖까지 물린다
local function alignDiff(a, b, p, q)
  local la, lb = string.len(a), string.len(b)
  local spA, spB = A.InputLinkSpans(a), A.InputLinkSpans(b)
  local moved = true
  while moved do
    moved = false
    for _, sp in ipairs(spA) do if sp[1] <= p and p < sp[2] then p, moved = sp[1] - 1, true end end
    for _, sp in ipairs(spB) do if sp[1] <= p and p < sp[2] then p, moved = sp[1] - 1, true end end
  end
  q = math.min(q, la - p, lb - p)
  moved = true
  while moved do
    moved = false
    for _, sp in ipairs(spA) do local t = la - q + 1 if sp[1] < t and t <= sp[2] then q, moved = la - sp[2], true end end
    for _, sp in ipairs(spB) do local t = lb - q + 1 if sp[1] < t and t <= sp[2] then q, moved = lb - sp[2], true end end
  end
  return p, q
end

-- 글의 `|` 가 모두 완전한 링크 안이거나 `||`(친 글자)인가
local function wholeLinks(s)
  local spans = A.InputLinkSpans(s)
  for k = #spans, 1, -1 do s = string.sub(s, 1, spans[k][1] - 1) .. string.sub(s, spans[k][2] + 1) end
  return not string.find((string.gsub(s, "||", "")), "|", 1, true)
end

-- 링크 하나 -> 데이터(|H 뒤)와 대괄호 글
local function linkParts(l)
  return string.match(l, "|H([^|]*)|h"), string.match(l, "|h(%[[^|]*%])|h")
end

-- 새로 들어간 글(ins)의 링크 중 빠진 글(rem)의 링크와 데이터나 이름이 같은데 원문이 다른 것(고쳐진 링크)이 있는가.
-- 원문이 그대로 같은 링크는 먼저 하나씩 짝지어 빼고(다중집합), 남은 링크끼리만 비교한다
local function editedLink(ins, rem)
  local old = {}
  for _, sp in ipairs(A.InputLinkSpans(rem)) do old[#old + 1] = string.sub(rem, sp[1], sp[2]) end
  if #old == 0 then return false end
  local new = {}
  for _, sp in ipairs(A.InputLinkSpans(ins)) do
    local l, hit = string.sub(ins, sp[1], sp[2]), false
    for k = #old, 1, -1 do if old[k] == l then table.remove(old, k); hit = true; break end end
    if not hit then new[#new + 1] = l end
  end
  for _, l in ipairs(new) do
    local d, t = linkParts(l)
    for _, o in ipairs(old) do
      local od, ot = linkParts(o)
      if od == d or ot == t then return true end
    end
  end
  return false
end

-- 대체 경로에서 새로 들어간 글(cur 의 i..j 바이트)을 고른다: cur 의 링크와 일부만 겹치는 바이트(링크 조각)는 그 링크째 버리고,
-- 통째로 든 링크와 링크 밖 글만 남긴다. 남은 글의 짝 없는 `|` 도 버린다(`||` 는 친 글자라 둔다). 반환: 글, 버린 것이 있었는지
local function insKeep(cur, i, j)
  local ins = string.sub(cur, i, j)
  local drop = {}
  for _, sp in ipairs(A.InputLinkSpans(cur)) do
    local s, e = sp[1], sp[2]
    if s <= j and e >= i and not (s >= i and e <= j) then drop[#drop + 1] = { math.max(s, i) - i + 1, math.min(e, j) - i + 1 } end
  end
  for k = #drop, 1, -1 do ins = string.sub(ins, 1, drop[k][1] - 1) .. string.sub(ins, drop[k][2] + 1) end
  local function lone(t) return (string.gsub((string.gsub((string.gsub(t, "||", "\1")), "|", "")), "\1", "||")) end
  local out, pos = {}, 1
  for _, sp in ipairs(A.InputLinkSpans(ins)) do
    out[#out + 1] = lone(string.sub(ins, pos, sp[1] - 1))
    out[#out + 1] = string.sub(ins, sp[1], sp[2])
    pos = sp[2] + 1
  end
  out[#out + 1] = lone(string.sub(ins, pos))
  local res = table.concat(out)
  return res, res ~= string.sub(cur, i, j)
end

-- 입력줄 정리(OnTextChanged 마다 직전 글 prev 와 지금 글 cur 를 비교). 고칠 것이 없으면 nil, 있으면 새 글과 새 커서(문자 수).
-- 바뀐 구간을 먼저 링크 경계에 맞춰 본다(alignDiff): 들어간 글이 완전한 링크와 평문뿐이고 고쳐진 링크가 없으면 링크 단위의 정상 변경
-- (링크 앞뒤 타자, 링크를 통째로 지우기·넣기, 전체 선택 뒤 덮어 치기)이라 그대로 둔다. 그렇지 않으면 글자 단위 비교로:
-- (1) 링크 일부만 지워졌으면(백스페이스, Delete, 선택 지우기, 붙여 넣어 바꾸기) 그 링크 전체를 지운다. 커서는 지운 자리.
-- (2) 링크 안쪽에 글이 들어갔으면 그 글을 링크 바로 뒤로 옮긴다.
-- (3) 평문 길이가 maxChars 를 넘게 늘었으면 새로 들어간 글을 남는 칸만큼 자르고, 링크 조각이 섞였거나 자를 수 없으면 직전 글로 되돌린다.
-- 클라이언트가 링크를 한 번에 지우면(잔해 없음) (1)(2)는 할 일이 없다. 순수 함수.
function A.InputRepair(prev, cur, maxChars)
  prev = type(prev) == "string" and prev or ""
  cur = type(cur) == "string" and cur or ""
  if prev == cur then return nil end
  local la, lb = string.len(prev), string.len(cur)
  local p, q = A.TextDiff(prev, cur)
  local ap, aq = alignDiff(prev, cur, p, q)
  local ains = string.sub(cur, ap + 1, lb - aq)
  local rs, re, ins
  local changed = false
  if wholeLinks(ains) and not editedLink(ains, string.sub(prev, ap + 1, la - aq)) then
    p, rs, re, ins = ap, ap + 1, la - aq, ains
  else
    rs, re = p + 1, la - q                               -- prev 에서 빠진 바이트 구간(re < rs 면 빈 구간: 끼워 넣기만)
    ins = string.sub(cur, p + 1, lb - q)
    if re >= rs and ins ~= "" then ins, changed = insKeep(cur, p + 1, lb - q) end
    for _, sp in ipairs(A.InputLinkSpans(prev)) do
      local s, e = sp[1], sp[2]
      if re >= rs then
        if rs <= e and re >= s and not (rs <= s and re >= e) then
          rs, re, changed = math.min(rs, s), math.max(re, e), true
        end
      elseif s <= p and p < e then                       -- 링크 안쪽에 끼워 넣음: 링크 뒤로
        rs, re, changed = e + 1, e, true
      end
    end
  end
  local head, tail = string.sub(prev, 1, rs - 1), string.sub(prev, re + 1)
  local out = changed and (head .. ins .. tail) or cur
  if maxChars then
    local n = A.InputPlainLen(out)
    if n > maxChars and n > A.InputPlainLen(prev) then
      local room = maxChars - A.InputPlainLen(head .. tail)
      if room > 0 and not string.find(ins, "|", 1, true) then ins = A.Utf8Truncate(ins, room) else ins = "" end
      out, changed = head .. ins .. tail, true
      if A.InputPlainLen(out) > maxChars then return prev, A.Utf8Len(string.sub(prev, 1, p)) end
    end
  end
  if not changed or out == cur then return nil end
  return out, A.Utf8Len(head .. ins)
end

---------------------------------------------------------------------------
-- 개별 수집기: 값이 불확실하면 nil
---------------------------------------------------------------------------
local function ret1(ok, a) if ok then return a end return nil end
local function str(v) if type(v) == "string" and v ~= "" then return v end return nil end

local function num(v) if type(v) == "number" and v == v and v > -1e12 and v < 1e12 then return v end return nil end

-- 모든 게임 API 는 A.CallG / A.CallP(시크릿 필터 포함)로 부른다
local function zone()
  return str(ret1(A.CallG("GetRealZoneText"))) or str(ret1(A.CallG("GetZoneText")))
end

local function subzone()
  return str(ret1(A.CallG("GetSubZoneText"))) or str(ret1(A.CallG("GetMinimapZoneText")))
end

local function mapPos()
  local ok, v = A.CallP("C_Map.GetBestMapForUnit", "player")
  local mapid = ok and num(v) or nil
  if not mapid or mapid <= 0 then return nil end
  local x, y
  local okp, pos = A.CallP("C_Map.GetPlayerMapPosition", mapid, "player")
  if okp and pos ~= nil then
    local ok2, px, py = A.Filter(pcall(function() return pos:GetXY() end))
    px, py = ok2 and num(px) or nil, ok2 and num(py) or nil
    if px and py and (px > 0 or py > 0) and px <= 1 and py <= 1 then
      x = string.format("%.1f", px * 100)
      y = string.format("%.1f", py * 100)
    end
  end
  return mapid, x, y
end

local function xpPct()
  local xp = num(ret1(A.CallG("UnitXP", "player")))
  local mx = num(ret1(A.CallG("UnitXPMax", "player")))
  if xp and mx and mx > 0 then
    local p = math.floor(xp * 100 / mx)
    if p >= 0 and p <= 100 then return p end
  end
  return nil
end

-- 계약 v13.5(docs/11 32절): 현재 경험치와 이번 레벨 필요 경험치(정수). 둘 다 읽혀야 짝으로 보낸다(레벨업까지 남은 %를 백엔드가 계산)
local function xpRaw()
  local xp = num(ret1(A.CallG("UnitXP", "player")))
  local mx = num(ret1(A.CallG("UnitXPMax", "player")))
  if xp and mx and mx > 0 and xp >= 0 and xp <= mx then
    return math.floor(xp), math.floor(mx)
  end
  return nil
end

-- 계약 10절: C_ClassTalents.HasUnspentTalentPoints() -> available, classPoints, specPoints (1순위)
local function talents()
  if type(A.Lookup("C_ClassTalents.HasUnspentTalentPoints")) == "function" then
    -- 모던 API 가 있으면 그것만 쓴다(값을 읽을 수 없으면 폴백하지 않고 생략)
    local ok, _, cp, sp = A.CallP("C_ClassTalents.HasUnspentTalentPoints")
    cp, sp = ok and num(cp) or nil, ok and num(sp) or nil
    if cp and sp and cp >= 0 and sp >= 0 then return math.floor(cp + sp) end
    return nil
  end
  local v = num(ret1(A.CallG("GetUnspentTalentPoints")))           -- 폴백
  if v and v >= 0 then return v end
  v = num(ret1(A.CallG("UnitCharacterPoints", "player")))           -- 폴백(클래식)
  if v and v >= 0 then return v end
  return nil
end

-- 계약 10절: C_SpecializationInfo.GetSpecialization() -> 인덱스, GetSpecializationInfo(인덱스) -> id, 이름
local function spec()
  local idx = num(ret1(A.CallP("C_SpecializationInfo.GetSpecialization")))
  if not idx or idx <= 0 then return nil end
  local ok, _, name = A.CallP("C_SpecializationInfo.GetSpecializationInfo", idx)
  name = ok and str(name) or nil
  if not name then return nil end
  name = A.Utf8Truncate(trim((string.gsub(name, "[%z\1-\31\127]", ""))), 20)
  if name == "" then return nil end
  return name
end

local function group()
  local okR, raid = A.CallG("IsInRaid")
  local okG, grp = A.CallG("IsInGroup")
  if not okR and not okG then return nil end
  if (okR and raid == nil) and (okG and grp == nil) then return nil end   -- 둘 다 읽을 수 없음
  if okR and raid == true then return "raid" end
  if okG and grp == true then return "party" end
  return "solo"
end

local function combat()
  local ok, v = A.CallG("InCombatLockdown")
  if ok and (v == true or v == false) then return v and 1 or 0 end
  return nil
end

local function cleanName(s)
  return trim((string.gsub(s, "[:,~]", "")))
end

-- 반환: { {name, skill}, ... }. GetProfessions + GetProfessionInfo 1순위, 스킬 라인 헤더 스캔 폴백
local PROF_HEADERS = { ["Professions"] = true, ["Secondary Skills"] = true, ["전문 기술"] = true, ["보조 기술"] = true }
local function profs()
  local out = {}
  if A.G("GetProfessions") and A.G("GetProfessionInfo") then
    local okP, p1, p2, p3, p4, p5, p6 = A.CallG("GetProfessions")
    if okP then
      for _, idx in ipairs({ p1 or false, p2 or false, p3 or false, p4 or false, p5 or false, p6 or false }) do
        if num(idx) then
          local ok, name, _, rank = A.CallG("GetProfessionInfo", idx)
          name, rank = ok and str(name) or nil, ok and num(rank) or nil
          if name and rank then out[#out+1] = { cleanName(name), rank } end
        end
      end
      return out
    end
  end
  local n = num(ret1(A.CallG("GetNumSkillLines")))
  if n and A.G("GetSkillLineInfo") then
    local inProf = false
    for i = 1, math.min(n, 80) do
      local ok, name, isHeader, _, rank = A.CallG("GetSkillLineInfo", i)
      name = ok and str(name) or nil
      if name then
        if isHeader == true then inProf = PROF_HEADERS[name] and true or false
        elseif inProf and num(rank) then out[#out+1] = { cleanName(name), rank } end
      end
    end
  end
  return out
end

-- C_QuestLog.GetInfo(i) 표 1순위, GetQuestLogTitle 은 GetInfo 가 없을 때만
-- 반환: { {id=, lv=, done=0/1, title=}, ... } (계약 11.1)
local function quests()
  local out = {}
  local function add(title, isHeader, id, lv, complete)
    if isHeader == true or not str(title) or #out >= A.QUEST_MAX then return end
    local t = A.Utf8Truncate(trim((string.gsub(title, "[,~]", ""))), A.QUEST_CHARS)
    if t == "" then return end
    local done = (complete == true or complete == 1) and 1 or 0
    out[#out+1] = { id = num(id) and math.floor(id) or 0, lv = num(lv) and math.floor(lv) or 0, done = done, title = t }
  end
  local n = num(ret1(A.CallP("C_QuestLog.GetNumQuestLogEntries"))) or num(ret1(A.CallG("GetNumQuestLogEntries")))
  if not n then return out end
  if type(A.Lookup("C_QuestLog.GetInfo")) == "function" then
    for i = 1, math.min(n, 60) do
      local ok, info = A.CallP("C_QuestLog.GetInfo", i)
      if ok and type(info) == "table" then
        add(A.Field(info, "title"), A.Field(info, "isHeader"), A.Field(info, "questID"), A.Field(info, "level"),
            A.Field(info, "isComplete"))
      end
    end
  elseif A.G("GetQuestLogTitle") then
    for i = 1, math.min(n, 60) do
      -- 클래식 반환 순서: title, level, suggestedGroup, isHeader, isCollapsed, isComplete, frequency, questID
      local ok, title, level, _, isHeader, _, isComplete, _, questID = A.CallG("GetQuestLogTitle", i)
      if ok then add(title, isHeader, questID, level, isComplete) end
    end
  end
  return out
end

-- 장비 (계약 11.1): ilvl = GetAverageItemLevel (장착 기준 우선), items = 착용 아이템 ID (빈 슬롯 제외)
local function gear()
  local ilvl
  if A.G("GetAverageItemLevel") then
    local ok, avg, equipped = A.CallG("GetAverageItemLevel")
    local v = ok and (num(equipped) or num(avg)) or nil
    if v and v > 0 then ilvl = math.floor(v + 0.5) end
  end
  local items = {}
  if A.G("GetInventoryItemID") then
    for slot = 1, 19 do
      local ok, id = A.CallG("GetInventoryItemID", "player", slot)
      if ok and num(id) and id > 0 then items[#items+1] = math.floor(id) end
    end
  end
  return ilvl, items
end

-- 메타 전체 (각 수집기 pcall)
function A.CollectMeta()
  local m = {}
  local function try(fn, apply)
    local ok, a, b, c = pcall(fn)
    if ok then apply(a, b, c) end
  end
  try(zone, function(v) m.zone = v end)
  try(subzone, function(v) m.subzone = v end)
  try(mapPos, function(id, x, y) m.mapid = id; m.x = x; m.y = y end)
  try(xpPct, function(v) m.xp = v end)
  try(xpRaw, function(c, x) m.xpc = c; m.xpm = x end)
  try(talents, function(v) m.talents = v end)
  try(spec, function(v) m.spec = v end)
  try(group, function(v) m.group = v end)
  try(combat, function(v) m.combat = v end)
  try(profs, function(v) if type(v) == "table" and #v > 0 then m.profs = v end end)
  try(quests, function(v)
    if type(v) == "table" and #v > 0 then m.quests = v end
    -- 퀘스트 칩 클릭(super track) 판단용: 현재 로그의 퀘스트 ID 만 저장 (16.3)
    local ids = {}
    if type(v) == "table" then for _, q in ipairs(v) do if q.id and q.id > 0 then ids[#ids+1] = q.id end end end
    A.DB().questIds = ids
  end)
  try(gear, function(il, items) m.ilvl = il; if type(items) == "table" and #items > 0 then m.items = items end end)
  if m.profs then while #m.profs > A.PROF_MAX do table.remove(m.profs) end end
  return m
end

---------------------------------------------------------------------------
-- 질의 테이블 -> Q 프레임 필드 / 미리보기 (같은 테이블)
---------------------------------------------------------------------------
-- 반환: info = { intent, text?, player={race,faction,class,level,locale}, meta={...} }. 위치·상태 메타는 항상 넣는다
function A.CollectQuery(intent, text)
  local info = { intent = intent, player = A.PlayerQuery() }
  if intent == "ask" then
    local t = A.CleanText(text)
    if t ~= "" then info.text = t end
  end
  info.meta = A.CollectMeta()
  -- 24.3: 대화 구분(tid)과 스레드 내 턴 번호(tn). 대화 구분 전송이 꺼지면 둘 다 넣지 않는다
  if type(A.ThreadQueryInfo) == "function" then A.ThreadQueryInfo(info, A.activeTid) end
  return info
end

function A.QueryFields(info, qid, slot)
  local p = info.player
  -- 읽을 수 없는(빈) 기본 필드는 생략한다 (계약 10절)
  local f = { { "qid", qid }, { "intent", info.intent } }
  if p.race ~= "" then f[#f+1] = { "race", p.race } end
  if p.faction ~= "" then f[#f+1] = { "faction", p.faction } end
  if p.class ~= "" then f[#f+1] = { "class", p.class } end
  if p.level and p.level > 0 then f[#f+1] = { "level", p.level } end
  if p.locale ~= "" then f[#f+1] = { "locale", p.locale } end
  f[#f+1] = { "slot", slot }
  f[#f+1] = { "t_epoch", A.Epoch() }
  if info.text then f[#f+1] = { "text", info.text } end
  local m = info.meta
  if m then
    for _, k in ipairs({ "zone", "subzone", "mapid", "x", "y", "xp", "xpc", "xpm", "talents", "spec", "group", "combat" }) do
      if m[k] ~= nil and m[k] ~= "" then f[#f+1] = { k, m[k] } end
    end
    if m.profs and #m.profs > 0 then
      local parts = {}
      for _, pr in ipairs(m.profs) do parts[#parts+1] = pr[1] .. ":" .. pr[2] end
      f[#f+1] = { "profs", table.concat(parts, ",") }
    end
    if m.quests and #m.quests > 0 then
      local parts = {}
      for _, q in ipairs(m.quests) do parts[#parts+1] = q.id .. "," .. q.lv .. "," .. q.done .. "," .. q.title end
      f[#f+1] = { "quests", table.concat(parts, "~") }
    end
    if m.ilvl then f[#f+1] = { "ilvl", m.ilvl } end
    if m.items and #m.items > 0 then
      local parts = {}
      for _, id in ipairs(m.items) do parts[#parts+1] = tostring(id) end
      f[#f+1] = { "items", table.concat(parts, ",") }
    end
  end
  if info.turn then f[#f+1] = { "turn", info.turn } end
  if info.tid then f[#f+1] = { "tid", info.tid } end
  if info.tid and info.tn then f[#f+1] = { "tn", info.tn } end
  if info.nomem then f[#f+1] = { "nomem", 1 } end   -- 26.2 대화 기억 끔
  -- 계약 17.2 / 17.4: pid, sv (위치·상태 메타와 별개인 식별/버전 요약)
  if type(A.Pid) == "function" and A.Pid() then f[#f+1] = { "pid", A.Pid() } end
  if type(A.StateSv) == "function" then
    local sv = A.StateSv()
    if sv ~= "" then f[#f+1] = { "sv", sv } end
  end
  if type(A.RpcEnabled) == "function" and A.RpcEnabled() then f[#f+1] = { "rpc", 1 } end   -- 18.1
  return f
end

function A.QueryLine(info, qid, slot, seq)
  return "WFA|1|" .. (A.sid or "XXXXXXXX") .. "|" .. seq .. "|Q|" .. A.BuildPayload(A.QueryFields(info, qid, slot))
end

-- 3500 바이트 이하가 되도록 items, quests 뒷부분, profs, text 순으로 줄인다(info 를 직접 수정)
function A.FitQuery(info, qid, slot, seq)
  local guard = 0
  while string.len(A.QueryLine(info, qid, slot, seq)) > A.FRAME_MAX and guard < 100 do
    guard = guard + 1
    local m = info.meta
    if m and m.items and #m.items > 0 then
      table.remove(m.items)
      if #m.items == 0 then m.items = nil end
    elseif m and m.quests and #m.quests > 0 then
      table.remove(m.quests)
      if #m.quests == 0 then m.quests = nil end
    elseif m and m.profs and #m.profs > 0 then
      table.remove(m.profs)
      if #m.profs == 0 then m.profs = nil end
    elseif info.text then
      info.text = A.Utf8Truncate(info.text, math.max(0, A.Utf8Len(info.text) - 20))
      if info.text == "" then info.text = nil end
    else
      break
    end
  end
  return info
end

-- 미리보기용 최악 조건(긴 qid/slot/seq)으로 맞춘 info
function A.PreviewQuery(intent, text)
  local info = A.CollectQuery(intent, text)
  local seq = A.seq + 1000
  return A.FitQuery(info, string.rep("X", A.MSGID_LEN_MAX) .. "-99999", 64, seq)
end

local FACTION_KO = { Alliance = A.N("얼라이언스"), Horde = A.N("호드") }
local GROUP_KO = { solo = A.N("솔로"), party = A.N("파티"), raid = A.N("공격대") }

-- 화면 언어 한 줄 미리보기 (info 에 있는 것만)
function A.PreviewText(info)
  local parts = {}
  local okR, raceLoc = A.CallG("UnitRace", "player")
  local okC, classLoc = A.CallG("UnitClass", "player")
  local p = info.player
  local who = {}
  if p.race ~= "" then who[#who+1] = (okR and str(raceLoc)) or p.race end
  if p.class ~= "" then who[#who+1] = (okC and str(classLoc)) or p.class end
  if p.level and p.level > 0 then who[#who+1] = L("%s레벨", p.level) end
  if p.faction ~= "" then who[#who+1] = "(" .. L(FACTION_KO[p.faction] or p.faction) .. ")" end
  if #who > 0 then parts[#parts+1] = table.concat(who, " ") end
  local m = info.meta
  if m then
    local loc = m.zone or ""
    if m.subzone then loc = loc .. (loc ~= "" and "/" or "") .. m.subzone end
    if m.x and m.y then loc = loc .. " (" .. m.x .. ", " .. m.y .. ")" end
    if m.mapid and loc == "" then loc = L("맵 %s", m.mapid) end
    if loc ~= "" then parts[#parts+1] = loc end
    if m.xp then parts[#parts+1] = L("경험치 %s%%", m.xp) end
    if m.spec then parts[#parts+1] = L("특성 %s", m.spec) end
    if m.talents and m.talents > 0 then parts[#parts+1] = L("미사용 특성 %s", m.talents) end
    if m.group then parts[#parts+1] = L(GROUP_KO[m.group] or m.group) end
    if m.combat == 1 then parts[#parts+1] = L("전투 중") end
    if m.quests then parts[#parts+1] = L("퀘스트 %s개", #m.quests) end
    if m.ilvl then parts[#parts+1] = L("장비 템렙 %s", m.ilvl) end
    if m.items then parts[#parts+1] = L("착용 %s부위", #m.items) end
    if m.profs then parts[#parts+1] = L("전문기술 %s개", #m.profs) end
  end
  -- 식별·버전·호출 허용도 보내는 정보이므로 표시한다 (QueryFields 와 같은 함수)
  if type(A.Pid) == "function" and A.Pid() then parts[#parts+1] = L("캐릭터 구분 해시 %s", A.Pid()) end
  if type(A.StateSv) == "function" then
    local sv = A.StateSv()
    if sv ~= "" then
      local n = 1
      for _ in string.gmatch(sv, ",") do n = n + 1 end
      parts[#parts+1] = L("상태 버전 %s종", n)
    end
  end
  if type(A.RpcEnabled) == "function" and A.RpcEnabled() then parts[#parts+1] = L("게임 API 호출 허용") end
  if info.tid then parts[#parts+1] = L("대화 구분 %s", info.tid) end   -- 24.3
  if info.nomem then parts[#parts+1] = L("대화 기억 끔")
  elseif info.hist and info.hist > 0 then parts[#parts+1] = L("이전 대화 %s턴 포함", info.hist) end   -- 9.7
  return L("전송: %s", table.concat(parts, " · "))
end

---------------------------------------------------------------------------
-- 페르소나(호칭·말투) (docs/11 38절). 값의 원천은 백엔드 저장소 하나다(대시보드와 게임이 같은 값을 쓴다).
-- WowfAskDB.persona = { name, style, pending, unconfirmed, at, beforeQid, rejectCode, rejectMsg, seenReject } 는 마지막으로 보낸 값,
-- 또는 끝난 답에 실려 온 현재 값의 거울이다(beforeQid = 마지막 저장 때 진행 중이던 질의의 질의 ID, 없으면 false).
-- 여기서는 길이와 줄바꿈만 미리 점검하고(한도는 서버와 같은 12자/40자), 지시문과 허용 문자 검수는 서버가 한다.
-- 서버가 거부하면 그 뒤 끝난 답 레코드의 pe(사유 코드)/pm(문구)/pr(번호)로 알려 온다. 질문에는 싣지 않는다(서버가 저장소 값을 쓴다).
---------------------------------------------------------------------------
A.PERSONA_NAME_MAX = 12
A.PERSONA_STYLE_MAX = 40
A.PERSONA_PENDING_SEC = 60   -- 보낸 값을 서버 값보다 우선해 보여 주는 시간(서버가 받는 데 걸리는 시간)
-- 샘플 버튼(설정 > 페르소나): 누르면 입력칸만 채우고 저장은 사용자가 한다. 항목 { label, name, style }(이름 12자, 말투 40자 이내, 서버 검수를 통과하는 값).
-- 대시보드의 PERSONA_SAMPLES(tools/wowf_ask/wask/persona.py)와 같은 내용을 두 곳에 둔다(test_persona 가 일치와 검수 통과를 확인한다). 비어 있으면 샘플 줄이 없다.
A.PERSONA_SAMPLES = {}

local function personaDb()
  local db = A.DB()
  if type(db.persona) ~= "table" then db.persona = {} end
  db.persona.afterSid, db.persona.afterQn = nil, nil   -- 질의 번호 기준 판정에 쓰던 키(읽는 곳 없음): 버린다. 지금은 beforeQid
  return db.persona
end

-- 반환: name, style (없으면 빈 문자열). 설정 탭이 입력칸을 채울 때 쓴다
function A.PersonaGet()
  local p = personaDb()
  return type(p.name) == "string" and p.name or "", type(p.style) == "string" and p.style or ""
end

-- 반환: ok, code. code = "newline" | "too_long" | "empty" | "send". 통과한 값만 PERSONA 프레임으로 보낸다(서버가 다시 검수)
function A.PersonaSet(name, style)
  name = type(name) == "string" and name or ""
  style = type(style) == "string" and style or ""
  if string.find(name .. style, "[\r\n\v\f]") then return false, "newline" end
  name, style = trim(name), trim(style)
  if A.Utf8Len(name) > A.PERSONA_NAME_MAX or A.Utf8Len(style) > A.PERSONA_STYLE_MAX then return false, "too_long" end
  if name == "" and style == "" then return false, "empty" end
  if not A.CanSend() then return false, "send" end
  local sent = A.Emit("PERSONA", { { "op", "set" }, { "n", name }, { "s", style } })
  if not sent then return false, "send" end
  local p = personaDb()
  p.name, p.style, p.pending, p.unconfirmed, p.at = name, style, true, true, A.Now()
  p.beforeQid = A.PersonaInflightQid()   -- 이 질의(저장 전에 보낸 질문)의 답은 서버 확인으로 인정하지 않는다
  p.rejectMsg, p.rejectCode = nil, nil   -- 새로 보냈으니 이전 거부 문구는 지난 일이다(번호 seenReject 는 유지)
  return true
end

-- 초기화(서버 저장소를 비운다). 반환: ok, code
function A.PersonaClear()
  if not A.CanSend() then return false, "send" end
  local sent = A.Emit("PERSONA", { { "op", "clear" } })
  if not sent then return false, "send" end
  local p = personaDb()
  p.name, p.style, p.pending, p.unconfirmed, p.at = nil, nil, true, true, A.Now()
  p.beforeQid = A.PersonaInflightQid()
  p.rejectMsg, p.rejectCode = nil, nil
  return true
end

-- 보낸 값을 서버가 받기 전의 거울 보호 구간인가(최대 PERSONA_PENDING_SEC). 이 시간이 지나도 서버 확인이 된 것은 아니다:
-- 서버 확인 여부는 A.PersonaUnconfirmed() 로 본다(설정 탭의 "전송함" 표시 기준).
-- PersonaSet/PersonaClear 가 true 를 돌려준 것은 "보냄"일 뿐이다. 서버 거부는 다음에 끝난 답 레코드로 온다.
function A.PersonaPending()
  local p = personaDb()
  if p.pending and (A.Now() - (p.at or 0)) > A.PERSONA_PENDING_SEC then p.pending = nil end
  return p.pending == true
end

-- 서버가 받았다고 확인하지 못한 값이 있는가. pending 은 60초 뒤 거울 보호가 풀리지만 이 표시는 서버가 같은 값을 돌려주거나 거부하거나,
-- 시간이 지난 뒤 다른 값을 돌려줄 때(= 서버 값이 정답이 됐을 때)까지 남는다. 확인으로 인정하는 것은 저장한 뒤에 보낸 질문의 답 레코드뿐이다
-- (저장 전에 보낸 깊은 답이 늦게 끝나 옛 값을 싣고 와도 거울과 상태를 바꾸지 않는다). 설정 탭은 이 값이 true 인 동안 '저장됨'을 보이지 않는다.
function A.PersonaUnconfirmed()
  return personaDb().unconfirmed == true
end

-- 마지막 서버 거부: 사유 코드, 문구, 번호. 없으면 nil. 설정 탭이 상태 줄에 쓴다(번호가 바뀌면 새 거부)
function A.PersonaRejected()
  local p = personaDb()
  if type(p.rejectCode) ~= "string" then return nil end
  return p.rejectCode, p.rejectMsg or "", p.seenReject
end

-- 저장하는 순간 진행 중인 질의의 질의 ID(28절). 질의는 한 번에 하나뿐이라(state.busy) 저장 전에 보냈는데 저장 뒤에 끝날 수 있는
-- 질의는 이것 하나다. 없으면 false
function A.PersonaInflightQid()
  local S = A.state
  return (type(S) == "table" and S.busy and type(S.q) == "table" and type(S.q.qid) == "string") and S.q.qid or false
end

-- 레코드의 질문이 마지막 저장 뒤에 보낸 것인가: 저장 때 진행 중이던 질의(beforeQid)의 레코드만 아니다.
-- 그보다 앞서 끝난 질의의 레코드는 다시 읽지 않는다(다음 질의는 다른 질의 ID 로 슬롯을 읽는다)
local function personaAfter(qid, p)
  if type(qid) ~= "string" then return false end
  return not (type(p.beforeQid) == "string" and qid == p.beforeQid)
end

-- 끝난 슬롯 레코드(ok/error)에 실려 온 서버 값으로 거울을 맞춘다. Query.lua 가 답을 받을 때마다 부른다.
-- 보낸 값이 아직 확인되지 않았으면(pending) 서버 값이 같아지거나 PERSONA_PENDING_SEC 이 지날 때까지 거울을 바꾸지 않는다.
-- 서버 거부(pe)는 번호(pr)가 새로울 때만 알림 한 줄(A.Notice)로 알린다. 반환: 새 거부 사유 코드 또는 nil
function A.PersonaSync(rec)
  if type(rec) ~= "table" then return nil end
  local p = personaDb()
  local n = type(rec.pn) == "string" and rec.pn or nil
  local s = type(rec.ps) == "string" and rec.ps or nil
  local waiting = p.pending or p.unconfirmed
  local after = personaAfter(rec.qid, p)       -- 이 레코드의 질문이 마지막 저장보다 뒤에 보낸 것인가
  if waiting and after then
    -- 서버 레코드는 빈 필드를 아예 싣지 않는다(nil). 보낸 값의 빈 문자열과 같은 것으로 비교한다
    if ((n or "") == (p.name or "") and (s or "") == (p.style or "")) or (A.Now() - (p.at or 0)) > A.PERSONA_PENDING_SEC then p.pending, p.unconfirmed = nil, nil end
  end
  if not p.pending and (not waiting or after) then p.name, p.style = n, s end   -- 저장 전에 보낸 질문의 옛 값으로 거울을 덮지 않는다
  local pr = tonumber(rec.pr)
  if pr and pr ~= p.seenReject and type(rec.pe) == "string" then
    p.seenReject = pr
    p.pending, p.unconfirmed, p.name, p.style = nil, nil, n, s    -- 거부된 값은 서버에 없다. 거울을 서버 값으로 되돌린다
    p.rejectCode, p.rejectMsg = rec.pe, type(rec.pm) == "string" and rec.pm or ""
    if type(A.Notice) == "function" then
      pcall(A.Notice, type(rec.pm) == "string" and rec.pm ~= "" and L("페르소나를 저장하지 못했습니다. %s", rec.pm) or L("페르소나를 저장하지 못했습니다."))
    end
    if type(A.ui) == "table" and type(A.ui.refreshPersonaTab) == "function" then pcall(A.ui.refreshPersonaTab) end   -- 열려 있는 설정 탭에 거부 문구
    return rec.pe
  end
  if type(rec.pe) ~= "string" and (not waiting or after) then p.rejectCode, p.rejectMsg = nil, nil end   -- 서버에 남은 거부가 없다(그 뒤 대시보드나 게임에서 저장에 성공했다): 지난 거부 문구를 지운다
  if type(A.ui) == "table" and type(A.ui.refreshPersonaTab) == "function" then pcall(A.ui.refreshPersonaTab) end   -- 전송함 -> 저장됨
  return nil
end
