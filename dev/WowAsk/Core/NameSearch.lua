-- WowAsk Core/NameSearch: 입력줄 이름 추천의 검색(계약 51절). 서비스 없이 애드온만으로 `Data/Names_<종류>.lua` 색인(A.NAMEIDX)을 찾는다.
-- 색인은 종류마다 정렬된 긴 문자열 하나(`\n이름\t<id>\n` 줄 모음)다. 접두는 `"\n" .. 접두` 평문 find(줄 시작 찾기)로, 이름 가운데는 패턴 gmatch 로 찾는다.
-- 정렬 비교에 기대지 않는다(바이트 일치만). 키 입력마다 불러도 되게 종류마다 후보를 찾는 대로 멈춘다.
local _, A = ...

A.NAME_KINDS = { "q", "g", "s", "a" }   -- 표시 순서: 퀘스트, NPC, 기술·버프, 지역
A.NAME_LABEL = { q = A.N("퀘스트"), g = A.N("NPC"), s = A.N("기술"), a = A.N("지역") }
A.NAME_MIN_CHARS = 2     -- 이보다 짧은 검색어는 찾지 않는다(한글 두 글자)
A.NAME_PER_KIND = 30     -- 종류마다 찾는 최대 개수(실제 개수는 전체 상한이 정한다)
A.NAME_MAX_ROWS = 30     -- 추천 전체 상한(팝업은 A.SUGGEST_VIEW 줄씩 보이고 나머지는 스크롤)
local CAND_MAX = 300     -- 종류마다 모으는 후보(짧은 이름 순으로 고르기 전). 흔한 접두에서도 앞쪽만 자르지 않도록 넉넉히 둔다
local MAX_WORDS = 3      -- 검색어에 쓰는 마지막 단어 수(이름에 공백이 있어서: `쿠르젠의 비`)

local function magic(q) return (string.gsub(q, "[%^%$%(%)%%%.%[%]%*%+%-%?]", "%%%0")) end

local function lessLen(a, b)
  if a.len ~= b.len then return a.len < b.len end
  return a.name < b.name
end

-- 한 종류에서 검색어 q 로 찾은 { name, id } 목록(접두 일치 먼저, 모자라면 이름 가운데 일치), 짧은 이름이 앞. 색인이 없으면 빈 목록.
function A.NameSearchKind(kind, q, per)
  local blob = A.NAMEIDX and A.NAMEIDX[kind]
  local out = {}
  if type(blob) ~= "string" or type(q) ~= "string" or q == "" then return out end
  per = per or A.NAME_PER_KIND
  local cand, seen = {}, {}
  local pat, init = "\n" .. q, 1
  while #cand < CAND_MAX do
    local s = string.find(blob, pat, init, true)
    if not s then break end
    local e = string.find(blob, "\n", s + 1, true) or (string.len(blob) + 1)
    local name, id = string.match(string.sub(blob, s + 1, e - 1), "^(.-)\t(%d+)$")
    if name then cand[#cand + 1] = { name = name, id = tonumber(id), len = A.Utf8Len(name) }; seen[name] = true end
    init = e
  end
  table.sort(cand, lessLen)
  for i = 1, math.min(per, #cand) do out[i] = cand[i] end
  if #out < per then   -- 이름 가운데 일치
    local mid = {}
    for name, id in string.gmatch(blob, "\n([^\t\n]-" .. magic(q) .. "[^\t\n]*)\t(%d+)") do
      if not seen[name] then mid[#mid + 1] = { name = name, id = tonumber(id), len = A.Utf8Len(name) } end
      if #mid >= CAND_MAX then break end
    end
    table.sort(mid, lessLen)
    for i = 1, math.min(per - #out, #mid) do out[#out + 1] = mid[i] end
  end
  return out
end

-- 모든 종류의 추천: 종류마다 최대 per 개를 돌려 가며(퀘스트, NPC, 기술, 지역 순으로 한 개씩) 전체 A.NAME_MAX_ROWS 까지 고른 뒤 종류 순서로 묶는다.
-- 반환: { { k, name, id }, ... }
function A.NameSearch(q, per)
  local lists, total = {}, 0
  for _, k in ipairs(A.NAME_KINDS) do lists[k] = A.NameSearchKind(k, q, per) end
  local take = {}
  for round = 1, (per or A.NAME_PER_KIND) do
    for _, k in ipairs(A.NAME_KINDS) do
      local it = lists[k][round]
      if it and total < A.NAME_MAX_ROWS then take[k] = (take[k] or 0) + 1; total = total + 1 end
    end
  end
  local out = {}
  for _, k in ipairs(A.NAME_KINDS) do
    for i = 1, take[k] or 0 do local it = lists[k][i]; out[#out + 1] = { k = k, name = it.name, id = it.id } end
  end
  return out
end

-- 커서 앞에서 검색어 후보를 뽑는다(긴 것부터): 마지막 단어 1~A.NAME_MAX_WORDS 개. 커서 앞이 공백이거나 링크 안쪽이면 없다.
-- 반환: { { q = 검색어, s = 입력줄 원문에서 시작 바이트 }, ... }, 끝 바이트(커서 앞 끝). 링크와 줄바꿈 뒤부터만 본다.
function A.NameQueries(text, pos)
  text = type(text) == "string" and text or ""
  local len = A.Utf8Len(text)
  if type(pos) ~= "number" or pos ~= pos or pos < 0 or pos > len then pos = len end
  local cut = string.len(A.Utf8Truncate(text, math.floor(pos)))
  local segStart = 1
  for _, sp in ipairs(A.InputLinkSpans(text)) do
    if sp[1] <= cut and cut < sp[2] then return nil end   -- 커서가 링크 안쪽
    if sp[2] <= cut and sp[2] + 1 > segStart then segStart = sp[2] + 1 end
  end
  for i = cut, 1, -1 do
    if string.byte(text, i) == 10 then if i + 1 > segStart then segStart = i + 1 end; break end
  end
  local seg = string.sub(text, segStart, cut)
  if seg == "" or string.find(seg, "%s$") then return nil end
  local starts = {}
  for p in string.gmatch(seg, "()%S+") do starts[#starts + 1] = p end
  local out = {}
  for n = 1, math.min(MAX_WORDS, #starts) do
    local sb = starts[#starts - n + 1]
    local q = string.sub(seg, sb)
    if A.Utf8Len(q) >= A.NAME_MIN_CHARS and not string.find(q, "|", 1, true) and not string.find(q, "^%d+$") then
      out[#out + 1] = { q = q, s = segStart + sb - 1 }
    end
  end
  if #out == 0 then return nil end
  table.sort(out, function(a, b) return a.s < b.s end)   -- 긴 것(시작이 앞인 것)부터
  return out, cut
end

-- 입력줄 글과 커서 위치로 추천을 만든다. 반환: 추천 목록, 그 검색어의 시작 바이트, 끝 바이트(커서 앞). 없으면 nil.
function A.NameSuggest(text, pos)
  local qs, cut = A.NameQueries(text, pos)
  if not qs then return nil end
  for _, c in ipairs(qs) do
    local list = A.NameSearch(c.q)
    if #list > 0 then return list, c.s, cut, c.q end
  end
  return nil
end
