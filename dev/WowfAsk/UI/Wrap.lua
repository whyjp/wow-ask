-- WowfAsk UI/Wrap: 답 줄의 들여쓰기 단계와 걸이식(hanging) 줄바꿈. 순수 계산이라 측정 함수와 렌더 함수를 받아 문자열을 돌려준다.
--
-- 줄 표준형(백엔드 tools/wowf_ask/lines_clean.py normalize_indent): 줄 머리 '>' 개수 = 들여쓰기 단계(0~2).
--   '[소제목] 요점' 헤딩, 문장, 단계 0 항목('· ', '1) ')은 전과 같이 그대로 두고(엔진 줄바꿈), 단계가 있거나 표지가 있는 항목 줄만 여기서 줄을 바꾼다.
-- WoW FontString 은 걸이식 들여쓰기를 못 하므로 줄을 직접 끊고, 이어진 줄 앞에 마커 폭만큼의 공백을 붙여 마커 뒤 글자에 맞춘다.
--   * 끊는 자리는 공백(어절) 사이뿐이다. 한국어는 어절 단위, 어절 하나가 한 줄보다 길면 글자 단위로 끊는다(링크가 없는 평문 어절만).
--   * 링크 |Hwfa:...|h...|h, 색 |c........|r, 아이콘 |T...|t 가 들어간 어절은 통째로 한 덩어리다. 색과 링크는 줄을 넘지 않으므로 줄마다 닫고 다시 열 필요가 없다
--     (덩어리가 한 줄보다 넓으면 그 줄을 넘쳐 엔진이 끊을 수 있다. 링크 이름은 짧아 사실상 없다).
local A = WowfAsk

-- 줄 폭 상한 = 한글 38자 폭. 근거: 한 줄이 한글 40자(글꼴 16 기준 약 640px)를 넘으면 눈이 다음 줄을 찾기 어렵다는 일반 가독성 경험치(영문 66자 ≈ 한글 33~40자)에
-- 말풍선 기본 안쪽 폭(창 860 기준 약 580px = 한글 36자)을 합쳐 36~40의 가운데 38로 둔다. 실제 폭은 min(말풍선 안쪽 폭, 이 상한)이다.
A.LINE_COLS = 38
A.WRAP_MARGIN = 4      -- 줄 폭에서 뺄 여유(px). 합산 오차와 반올림으로 엔진이 한 번 더 끊지 않게 한다
A.LEVEL_COLS = 1.5     -- 한 단계 들여쓰기 = 한글 1.5자 폭
A.MAX_LEVEL = 2

-- 줄 머리 '>' -> (단계, 나머지)
function A.ParseLevel(line)
  line = tostring(line or "")
  local gts = string.match(line, "^(>+)") or ""
  local rest = string.sub(line, #gts + 1)
  if #gts == 0 or not A.SplitMarker(rest) then return 0, line end   -- 바로 뒤에 항목 표지가 없으면 단계가 아니라 문장의 일부(">= 10레벨")
  return math.min(#gts, A.MAX_LEVEL), rest
end

-- 항목 표지 분리: '· ', 'N) ' (표준형), 'N. ', '- ', '• ' 도 받는다. -> 표지(뒤 공백 포함), 본문 | nil
function A.SplitMarker(s)
  local mk, rest = string.match(s, "^(%d%d?[%.%)]%s+)(.*)$")
  if mk then return mk, rest end
  mk, rest = string.match(s, "^(\194\183%s+)(.*)$")        -- ·
  if mk then return mk, rest end
  mk, rest = string.match(s, "^(\226\128\162%s+)(.*)$")    -- •
  if mk then return mk, rest end
  mk, rest = string.match(s, "^(%-%s+)(.*)$")
  if mk then return mk, rest end
  return nil
end

-- 렌더된 문자열(링크, 색, 아이콘 포함)을 공백으로 어절 목록으로 나눈다. 링크, 색, 아이콘 안의 공백에서는 나누지 않는다.
function A.SplitWords(s)
  local words, cur, i, n = {}, {}, 1, #s
  local color, link = 0, 0          -- link: 0 밖, 1 |H 데이터 안, 2 링크 글자 안
  local function flush()
    if #cur > 0 then words[#words+1] = table.concat(cur); cur = {} end
  end
  while i <= n do
    local ch = string.sub(s, i, i)
    if ch == "|" then
      local nx = string.sub(s, i + 1, i + 1)
      local step = 2
      if nx == "c" then color = color + 1; step = 10
      elseif nx == "r" then color = math.max(0, color - 1)
      elseif nx == "H" then link = 1
      elseif nx == "h" then link = (link == 1) and 2 or 0
      elseif nx == "T" then
        local e = string.find(s, "|t", i + 2, true)
        step = e and (e + 2 - i) or (n - i + 1)
      end
      cur[#cur+1] = string.sub(s, i, i + step - 1)
      i = i + step
    elseif (ch == " " or ch == "\t") and color == 0 and link == 0 then
      flush()
      i = i + 1
    else
      cur[#cur+1] = ch
      i = i + 1
    end
  end
  flush()
  return words
end

local function utf8chars(s)
  local out = {}
  for ch in string.gmatch(s, "[%z\1-\127\194-\244][\128-\191]*") do out[#out+1] = ch end
  return out
end

-- measure(str) -> 폭(px) | nil. 폭을 못 재면(0 이하, nil) 줄바꿈 없이 단계 들여쓰기만 한다.
-- render(str) -> 토큰 치환된 문자열.
-- 반환: 말풍선 본문 문자열(줄은 '\n' 으로 이음)
function A.LayoutAnswerLines(lines, render, width, measure)
  local spW
  do
    local a, b = measure("\234\176\128 \234\176\128"), measure("\234\176\128\234\176\128")    -- '가 가' - '가가' = 공백 폭
    if type(a) == "number" and type(b) == "number" and a > b then spW = a - b end
  end
  local unit = measure("\234\176\128")                                                   -- 한글 한 자 폭
  local avail = width - A.WRAP_MARGIN
  local out = {}
  for _, raw in ipairs(lines or {}) do
    local lv, rest = A.ParseLevel(raw)
    local mk, body = A.SplitMarker(rest)
    if lv == 0 and not mk then
      out[#out+1] = render(rest)                 -- 헤딩, 문장: 전과 같다(엔진 줄바꿈)
    elseif not spW or not unit or unit <= 0 then
      out[#out+1] = string.rep("  ", lv) .. render(rest)
    else
      local function pad(px) return string.rep(" ", math.max(0, math.floor(px / spW + 0.5))) end
      local lead = pad(lv * A.LEVEL_COLS * unit)
      local prefix = lead .. (mk or "")
      -- 접두 폭: 뒤 공백 폭이 불확실하므로 뒤에 글자를 붙여 재서 뺀다
      local pw = measure(prefix .. "\234\176\128") - unit
      local hang = pad(pw)
      local cur, has = prefix, false
      local words = A.SplitWords(render(body or rest))
      for _, w in ipairs(words) do
        local cand = has and (cur .. " " .. w) or (cur .. w)
        if measure(cand) <= avail or not has then
          if not has and measure(cand) > avail and not string.find(w, "|", 1, true) then
            -- 어절 하나가 한 줄보다 길다: 글자 단위로 끊는다
            for _, ch in ipairs(utf8chars(w)) do
              if has and measure(cur .. ch) > avail then
                out[#out+1] = cur; cur, has = hang, false
              end
              cur = cur .. ch; has = true
            end
          else
            cur, has = cand, true
          end
        else
          out[#out+1] = cur
          cur, has = hang .. w, true
          if measure(cur) > avail and not string.find(w, "|", 1, true) then
            local head = hang
            cur = head
            has = false
            for _, ch in ipairs(utf8chars(w)) do
              if has and measure(cur .. ch) > avail then out[#out+1] = cur; cur, has = hang, false end
              cur = cur .. ch; has = true
            end
          end
        end
      end
      out[#out+1] = cur
    end
  end
  return table.concat(out, "\n")
end
