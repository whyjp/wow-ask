-- WowfAsk UI/Wrap: 답 줄의 들여쓰기 단계와 걸이식(hanging) 줄바꿈. 순수 계산이라 측정 함수와 렌더 함수를 받아 문자열을 돌려준다.
--
-- 줄 표준형(백엔드 tools/wowf_ask/wask/lines_clean.py normalize_indent): 줄 머리 '>' 개수 = 들여쓰기 단계(0~2).
--   '[소제목] 요점' 헤딩, 문장, 단계 0 항목('· ', '1) ')은 전과 같이 그대로 두고(엔진 줄바꿈), 단계가 있거나 표지가 있는 항목 줄만 여기서 줄을 바꾼다.
-- 서식(2026-12-04, 계약 v13.4): 항목 표지(불릿, 번호)는 금색, '[소제목]' 머리말은 밝은 금색, 골드/실버/코퍼 금액은 화폐 색.
--   헤딩 위(그리고 목록 뒤 문장 위)에는 빈 줄 하나를 둬 단락을 나눈다. 색은 전부 렌더 시점에만 붙인다(백엔드는 '|' 를 지우므로 슬롯 텍스트는 평문).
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
-- 불릿 글리프. 기본은 가운뎃점('·', 라틴-1 이라 어느 글꼴에나 있다). 게임 글꼴에 '•'(U+2022)가 있으면
-- /run WowfAsk.BULLET = "•" 로 바꿔 크기를 비교해 볼 수 있다(다음 배치부터 적용) [미검증: 실제 글꼴 확인 필요]
A.BULLET = "\194\183"
local TH = A.Theme.SEMANTIC.text   -- 값은 Core/Theme.lua 의 의미 색 표
A.COLOR_MARK = A.Theme.Esc(TH.mark)   -- 항목 표지(불릿, 번호)
A.COLOR_HEAD = A.Theme.Esc(TH.head)   -- '[소제목]' 머리말
A.COLOR_GOLD, A.COLOR_SILVER, A.COLOR_COPPER = A.Theme.Esc(TH.gold), A.Theme.Esc(TH.silver), A.Theme.Esc(TH.copper)   -- 게임 화폐 글자색
A.HEAD_MAX_CHARS = 24       -- 머리말로 보는 대괄호 안 글자 수 상한(대시보드 lineKind 와 같다)
A.STATUS_LABELS = {          -- 줄 머리 상태 표지(머리말 아님). 대시보드 app.js STATUS_LABELS 와 같게 유지
  ["진행 중"] = true, ["완료"] = true, ["완료 가능"] = true, ["받을 수 있음"] = true, ["지금 받을 수 있음"] = true,
  ["받을 수 없음"] = true, ["대기"] = true, ["레벨이 모자라 대기"] = true, ["선행 필요"] = true, ["불가"] = true,
}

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

-- 표지(뒤 공백 포함) -> 색을 입힌 표지. 불릿 계열('· ', '• ', '- ')은 A.BULLET, 번호('1) ', '1. ')는 숫자와 부호만 칠하고 뒤 공백은 하나로 맞춘다.
function A.StyleMarker(mk)
  local num = string.match(mk, "^(%d%d?[%.%)])")
  return "|c" .. A.COLOR_MARK .. (num or A.BULLET) .. "|r "
end

-- 머리말 줄 '[소제목] 요점' -> 라벨, 나머지 | nil. 라벨 24자 이하, 대괄호, 중괄호(참조 토큰), 줄바꿈 없음.
function A.SplitHeading(s)
  local label, tail = string.match(s, "^%[([^%[%]{}\n]+)%]%s*(.*)$")
  if not label then return nil end
  local n = 0
  for _ in string.gmatch(label, "[%z\1-\127\194-\244][\128-\191]*") do n = n + 1 end
  if n > A.HEAD_MAX_CHARS then return nil end
  -- 줄 머리 상태 표지는 머리말이 아니다: '[진행 중] {q:1}' 처럼 라벨 바로 뒤에 참조 토큰이 오거나, 라벨이 알려진 상태 낱말이면 제외(대시보드 lineKind 와 같은 규칙)
  if string.sub(tail, 1, 1) == "{" or A.STATUS_LABELS[label] then return nil end
  return label, tail
end

-- 금액('3골드', '30실버', '5코퍼', '1,200골드', '1.5골드', '25-30골드') 강조. 색, 링크, 아이콘 구간 밖의 평문에만 적용하고, 단위마다 따로 색을 여닫는다(어절 단위 줄바꿈이 공백에서 끊을 수 있게).
local MONEY = { { "골드", "COLOR_GOLD" }, { "실버", "COLOR_SILVER" }, { "코퍼", "COLOR_COPPER" } }
function A.EmphasizeMoney(s)
  if type(s) ~= "string" or not string.find(s, "%d") then return s end
  -- 숫자 덩어리(쉼표, 소수점, 범위 '-' '~' 포함)를 단위와 함께 한 번에 칠한다: 1.5골드, 25-30골드, 1,200골드
  local function plain(run)
    for _, u in ipairs(MONEY) do
      local parts, pos = {}, 1
      while true do
        local s1, e1 = string.find(run, u[1], pos, true)
        if not s1 then break end
        local b = s1
        while b > pos and string.find(string.sub(run, b - 1, b - 1), "[%d,%.~%-]") do b = b - 1 end
        while b < s1 and not string.find(string.sub(run, b, b), "%d") do b = b + 1 end   -- 앞쪽 '-', '.', ',' 는 금액이 아니다
        if b < s1 then
          parts[#parts+1] = string.sub(run, pos, b - 1) .. "|c" .. A[u[2]] .. string.sub(run, b, e1) .. "|r"
        else
          parts[#parts+1] = string.sub(run, pos, e1)
        end
        pos = e1 + 1
      end
      parts[#parts+1] = string.sub(run, pos)
      run = table.concat(parts)
    end
    return run
  end
  local out, pos, n = {}, 1, #s
  local color, link = 0, 0
  while pos <= n do
    local bar = string.find(s, "|", pos, true)
    if not bar then
      out[#out+1] = (color == 0 and link == 0) and plain(string.sub(s, pos)) or string.sub(s, pos)
      break
    end
    if bar > pos then
      local run = string.sub(s, pos, bar - 1)
      out[#out+1] = (color == 0 and link == 0) and plain(run) or run
    end
    local nx, step = string.sub(s, bar + 1, bar + 1), 2
    if nx == "c" then color = color + 1; step = 10
    elseif nx == "r" then color = math.max(0, color - 1)
    elseif nx == "H" then link = 1
    elseif nx == "h" then link = (link == 1) and 2 or 0
    elseif nx == "T" then
      local e = string.find(s, "|t", bar + 2, true)
      step = e and (e + 2 - bar) or (n - bar + 1)
    end
    out[#out+1] = string.sub(s, bar, bar + step - 1)
    pos = bar + step
  end
  return table.concat(out)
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
  local prevItem = false       -- 바로 앞 줄이 항목 줄이었나(목록 뒤 문장 위 간격)
  local rawRender = render
  render = function(s) return A.EmphasizeMoney(rawRender(s)) end   -- 금액 강조는 토큰 치환 뒤 평문 구간에만
  for _, raw in ipairs(lines or {}) do
    local lv, rest = A.ParseLevel(raw)
    local mk, body = A.SplitMarker(rest)
    local isItem = lv > 0 or mk ~= nil
    local label, tail
    if not isItem then label, tail = A.SplitHeading(rest) end
    if not isItem and #out > 0 and (label or prevItem) then out[#out+1] = "" end   -- 헤딩 위, 목록 뒤 문장 위에 빈 줄 하나
    prevItem = isItem
    if label then
      out[#out+1] = "|c" .. A.COLOR_HEAD .. "[" .. label .. "]|r" .. (tail ~= "" and (" " .. render(tail)) or "")   -- 머리말: 라벨만 금색(엔진 줄바꿈)
    elseif lv == 0 and not mk then
      out[#out+1] = render(rest)                 -- 문장: 전과 같다(엔진 줄바꿈)
    elseif not spW or not unit or unit <= 0 then
      out[#out+1] = string.rep("  ", lv) .. (mk and (A.StyleMarker(mk) .. render(body)) or render(rest))
    else
      local function pad(px) return string.rep(" ", math.max(0, math.floor(px / spW + 0.5))) end
      local lead = pad(lv * A.LEVEL_COLS * unit)
      local prefix = lead .. (mk and A.StyleMarker(mk) or "")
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
