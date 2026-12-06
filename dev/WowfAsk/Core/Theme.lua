-- WowfAsk Core/Theme: 창 색의 단일 표(진실 공급원). 진영 기본 팔레트 2개(Alliance, Horde) 위에 종족별 강조색을 덧씌운다.
-- 이 파일은 UI 프레임을 만들지 않는다(자료 + 선택 규칙 + 변경 알림). 위젯에 칠하는 일은 UI/Kit.lua 가 한다.
-- 같은 값을 웹(대시보드, 사용 가이드)이 쓰도록 tools/gen_race_palettes.py 가 이 표를 읽어 JSON 으로 내보낸다.
--
-- 색 표기: "#rrggbb" 또는 "#rrggbbaa". 종족 키는 UnitRace 두 번째 반환값(raceFile)과 같다(웹 data-race 속성도 같은 키).
-- 의미 색(SEMANTIC)은 종족과 상관없이 같다: 오류/경고/품질/금액/참조 종류. 팔레트 표에는 두지 않는다.
local A = WowfAsk

local T = {}
A.Theme = T

---------------------------------------------------------------------------
-- 의미 색: 종족·진영과 무관하게 고정
---------------------------------------------------------------------------
T.SEMANTIC = {
  ui = {          -- 팔레트에도 같은 이름으로 들어간다(C.err 등)
    err = "#381717", errBorder = "#d94040",   -- 오류 말풍선
    warn = "#ffd133",                         -- 근거가 약합니다, 경고
    salvage = "#ffa859",                      -- 일부 확인된 사실만
    hot = "#ff8026",                          -- 슬롯 부족, 안 읽은 점, 멈춤 후보
    shade = "#0000008c",                      -- 설정 창 가림막(검정 55%)
    disabledTint = "#454545",                 -- 틴트한 버튼의 비활성 그림 곱셈 색
    link = "#73b8ff",                         -- 취소, 다시 시도, 알림 글(클릭할 수 있음 = 파랑)
    ok = "#66ff66",                           -- 설정 화면 '활성'
  },
  text = {        -- |cAARRGGBB 로 쓰는 본문 안 색(UI/Wrap.lua, UI/Bubbles.lua)
    mark = "#c8a24a",                         -- 항목 표지(불릿, 번호)
    head = "#ffd100",                         -- [소제목] 머리말
    gold = "#ffd100", silver = "#c7c7cf", copper = "#eda55f",   -- 게임 화폐 글자색
    gray = "#9d9d9d",                         -- 확인됨, 출처, 템렙
    stall = "#ff8020",                        -- 멈춤 후보 줄
  },
  tint = { done = { 0.35, 1, 0.35 } },        -- 완료한 퀘스트 아이콘 틴트(0~1 실수: 본문 인라인 |T 가 정수로 내림해서 쓴다)
  ref = { s = "#71d5ff", i = "#9de89d", q = "#ffd100", g = "#ffa64d", m = "#4fd8c8", boss = "#ff6a5a" },   -- 참조 종류(기술, 아이템, 퀘스트, NPC, 지도)와 보스 NPC
  -- 퀘스트 난이도 색(내 레벨 대비): 게임 표준 QuestDifficultyColors 와 같은 값(회색 매우 낮음, 초록 낮음, 노랑 비슷함, 주황 높음, 빨강 훨씬 높음).
  -- 퀘스트 고르기 팝업 줄과 입력줄 퀘스트 링크가 쓴다(UI/QuestPicker.lua). 웹 팔레트(JSON)로는 내보내지 않는다.
  questDiff = { trivial = "#808080", standard = "#40bf40", difficult = "#ffd100", verydifficult = "#ff8040", impossible = "#ff1a1a" },
}

---------------------------------------------------------------------------
-- 진영 기본 팔레트. Alliance = 종족 색 도입 전의 값 그대로(진영 공통 = 이 값, 진영을 모를 때의 기본 색).
---------------------------------------------------------------------------
T.BASE = {
  Alliance = {
    bg = "#0d0d12f0", border = "#8c7333", frameHi = "#c8a24a", frameLo = "#5c4a1c",
    bar = "#2e240f", barHi = "#2e240f", barLo = "#2e240f", barLine = false,
    chatBg = "#141419", chatBorder = "#404047", panelBg = "#0f0f14",
    user = "#1c3d73", userBorder = "#4d80d9", bot = "#2b2b30", botBorder = "#5c5c66",
    text = "#ffffff", body = "#ebebeb", dim = "#b8b8bf", title = "#ffffff",
    sel = "#4d401acc", selText = "#ffd133", accent = "#ffd133",
    btnHi = "#a8281d", btnLo = "#5a0e08", btnText = "#ffd100", btnTint = false,   -- 기본 버튼 그림 그대로(틴트 없음). 값은 웹용
    avatarBg = "#73591f", launcherBg = "#1f1a0df2", launcherText = "#ffd966", chipBg = "#1a1a1f",
    sbTrack = "#33333b99", sbThumb = "#b39959e6", grip = "#8c7333cc",
  },
  Horde = {   -- 오그리마 불꽃
    bg = "#0e0a07f0", border = "#c4672c", frameHi = "#f0a468", frameLo = "#8a3f18",
    bar = "#5a2008", barHi = "#98390c", barLo = "#451606", barLine = "#f0a468",
    chatBg = "#130d09", chatBorder = "#4a2a18", panelBg = "#150e0a",
    user = "#3d1708", userBorder = "#c4672c", bot = "#231712", botBorder = "#5a3822",
    text = "#fff4e6", body = "#f0e6dc", dim = "#c9b49f", title = "#ff9a3c",
    sel = "#4a2410cc", selText = "#ffb878", accent = "#ff9a3c",
    btnHi = "#a1390d", btnLo = "#5e1d06", btnText = "#fff0c0", btnTint = true,
    avatarBg = "#5a2a10", launcherBg = "#1c0f08f2", launcherText = "#ffb067", chipBg = "#1c120d",
    sbTrack = "#3a221499", sbThumb = "#c4672ce6", grip = "#c4672ccc",
  },
}

---------------------------------------------------------------------------
-- 종족별 강조색 (accent = 제목 글자·제목 줄 선·본인 말풍선 테두리·선택 항목 글자·스크롤 썸·크기 손잡이, btn = 버튼 색 둘)
-- faction=nil 이면 플레이어의 진영을 따른다(Skyborne 는 양 진영). listed=false 는 설정 목록에는 없고 자동 선택에만 쓴다.
-- 포에버에서 실제로 고를 수 있는 종족: 고전 8종족 + Skyborne [관찰: docs/14 11.2, QuestieDB raceKeys]. BloodElf, Draenei 는 [미검증]이라 목록에서 뺐다.
-- 한국어 이름은 로컬 DB races 표의 name_ko(ChrRaces koKR) [관찰]: 인간, 스카이본(진영별 정식명은 고등 마법원/바람구체자 스카이본). 게임 안 표시는 [미검증].
---------------------------------------------------------------------------
T.RACE = {
  Human    = { name = "인간",       faction = "Alliance", listed = true,  accent = "#ffe27a", btnHi = "#1d4ba3", btnLo = "#0e2658" },   -- 왕실 청색과 금
  Dwarf    = { name = "드워프",     faction = "Alliance", listed = true,  accent = "#c99a5b", btnHi = "#46586a", btnLo = "#26303b" },   -- 강철과 청동
  NightElf = { name = "나이트 엘프", faction = "Alliance", listed = true,  accent = "#8fe3d8", btnHi = "#1a6565", btnLo = "#0d3a3c" },   -- 달빛 청록과 은색
  Gnome    = { name = "노움",       faction = "Alliance", listed = true,  accent = "#f07a3a", btnHi = "#11656f", btnLo = "#0a3a41" },   -- 구리와 청록
  Orc      = { name = "오크",       faction = "Horde",    listed = true,  accent = "#ff7048", btnHi = "#565a62", btnLo = "#2a2c31" },   -- 불꽃 주황과 철
  Scourge  = { name = "언데드",     faction = "Horde",    listed = true,  accent = "#b5dc96", btnHi = "#3f5a2c", btnLo = "#1f2d15" },   -- 병든 녹색과 뼈색
  Tauren   = { name = "타우렌",     faction = "Horde",    listed = true,  accent = "#e6c27a", btnHi = "#7a5230", btnLo = "#3e2916" },   -- 흙 황토
  Troll    = { name = "트롤",       faction = "Horde",    listed = true,  accent = "#52d8bb", btnHi = "#106757", btnLo = "#083a31" },   -- 정글 청록
  Skyborne = { name = "스카이본",   faction = nil,        listed = true,  accent = "#7fc4ff", btnHi = "#275e91", btnLo = "#153454" },   -- 하늘빛 [미검증: 토큰, 이름]
  BloodElf = { name = "블러드 엘프", faction = "Horde",    listed = false, accent = "#f0b6a0", btnHi = "#a31535", btnLo = "#55091c" },   -- 진홍과 로즈골드 [미검증]
  Draenei  = { name = "드레나이",   faction = "Alliance", listed = false, accent = "#f0e2a8", btnHi = "#185f90", btnLo = "#0d3857" },   -- 수정 청색과 흰 금 [미검증]
}
T.ORDER = { "Human", "Dwarf", "NightElf", "Gnome", "Orc", "Scourge", "Tauren", "Troll", "Skyborne" }   -- 설정 목록 순서(listed=true)
T.ALIAS = { Undead = "Scourge" }   -- localdb 와 같은 별칭(토큰)
T.NAME_ALIAS = { ["휴먼"] = "Human", ["하늘종"] = "Skyborne" }   -- 슬래시에서 받는 한글 별칭(표시 이름은 T.RACE[키].name)
T.FACTIONS = { "Alliance", "Horde" }
T.FACTION_KO = { Alliance = "얼라이언스", Horde = "호드" }
T.COMMON_LABEL = { Alliance = "얼라 공통", Horde = "호드 공통" }   -- 설정 버튼: 진영 기본 팔레트(종족 강조색 없음). 저장값은 진영 키(Alliance, Horde)
T.DEFAULT_FACTION = "Alliance"
T.TINT_LABEL = "#fff0c0"   -- 틴트한 버튼의 글자색(밝은 금색): 기본 금색(#ffd100)은 밝은 버튼 색 위에서 4.5:1 에 모자란다
T.BTN_GAIN = 2   -- 버튼 틴트 = 버튼 색 x 이 값(1 로 자름). 흑백으로 만든 버튼 그림의 밝기를 약 0.5 로 본 값 [미검증]

-- 웹 CSS 토큰 이름 (옮겨 쓰기용 매핑: Lua 토큰 -> CSS 변수). 값이 필요 없는 토큰은 넣지 않는다.
T.CSS = {
  bg = "--bg", panelBg = "--surface", chatBg = "--surface-2", chatBorder = "--surface-edge",
  text = "--ink", dim = "--muted", title = "--title", border = "--gold", frameHi = "--gold-hi", frameLo = "--gold-lo",
  link = "--link", btnHi = "--btn-hi", btnLo = "--btn-lo", accent = "--accent", bar = "--bar", barHi = "--bar-hi", barLo = "--bar-lo",
  sel = "--sel", selText = "--sel-ink", user = "--bubble-me", userBorder = "--bubble-me-edge", bot = "--bubble-bot", botBorder = "--bubble-bot-edge",
  body = "--ink-body", warn = "--warn", hot = "--hot",
}

---------------------------------------------------------------------------
-- 변환
---------------------------------------------------------------------------
-- "#rrggbb[aa]" -> { r, g, b, a } (0~1). 잘못된 값이면 nil
local function parse(s)
  if type(s) ~= "string" then return nil end
  local h = string.match(s, "^#(%x%x%x%x%x%x)$") or string.match(s, "^#(%x%x%x%x%x%x%x%x)$")
  if not h then return nil end
  local function ch(i) return tonumber(string.sub(h, i, i + 1), 16) / 255 end
  return { ch(1), ch(3), ch(5), string.len(h) == 8 and ch(7) or 1 }
end
T.Parse = parse

-- "#rrggbb" -> "ffrrggbb" (|c 이스케이프용)
function T.Esc(s)
  return "ff" .. string.lower(string.match(s or "", "^#(%x%x%x%x%x%x)") or "ffffff")
end

local function mix(a, b, t, alpha)
  return { a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t, a[3] + (b[3] - a[3]) * t, alpha or 1 }
end

---------------------------------------------------------------------------
-- 팔레트 만들기: 진영 기본 + (있으면) 종족 강조색 + 의미 색
---------------------------------------------------------------------------
function T.Build(factionKey, raceKey)
  local base = T.BASE[factionKey] or T.BASE[T.DEFAULT_FACTION]
  local p = {}
  for k, v in pairs(base) do
    if type(v) == "string" then p[k] = parse(v) else p[k] = v end   -- v == false/true(barLine, btnTint)는 그대로
  end
  for k, v in pairs(T.SEMANTIC.ui) do p[k] = parse(v) end
  local r = raceKey and T.RACE[raceKey]
  if r then
    local ac = parse(r.accent)
    p.accent, p.title, p.userBorder, p.barLine, p.selText = ac, ac, ac, ac, ac
    p.sel = mix(p.chatBg, ac, 0.25, 0.85)
    p.sbThumb = { ac[1], ac[2], ac[3], 0.9 }
    p.grip = { ac[1], ac[2], ac[3], 0.8 }
    p.btnHi, p.btnLo, p.btnText, p.btnTint = parse(r.btnHi), parse(r.btnLo), parse(T.TINT_LABEL), true
  end
  return p
end

---------------------------------------------------------------------------
-- 선택 규칙
---------------------------------------------------------------------------
local function cleanToken(v)
  if type(v) ~= "string" or v == "" or string.len(v) > 24 or not string.match(v, "^%a+$") then return nil end
  return v
end

-- 플레이어 종족 토큰(raceFile)과 진영. 못 읽거나 감춘 값이면 nil (A.CallG 가 시크릿 값을 걸러 준다)
function T.Detect()
  local okR, _, file = A.CallG("UnitRace", "player")
  local okF, fac = A.CallG("UnitFactionGroup", "player")
  local race = okR and cleanToken(file) or nil
  if race and T.ALIAS[race] then race = T.ALIAS[race] end
  local faction = okF and cleanToken(fac) or nil
  if faction ~= "Alliance" and faction ~= "Horde" then faction = nil end
  return race, faction
end

-- 저장된 선택(원본): "auto"(기본, 저장 안 함), 진영 키(공통 팔레트), 종족 키, 또는 저장된 "off". 알 수 없는 값은 auto.
-- "off"(끄기 버튼은 없다)는 읽을 때 플레이어 진영의 공통으로 해석한다(effective). 저장 키 이름은 바꾸지 않는다.
-- 진영 제한은 여기서 보지 않는다(T.Allowed 가 읽을 때 건다: 저장값은 지우지 않고 무시만 한다).
local function stored()
  local db = A.G("WowfAskDB")   -- A.DB() 는 SavedVariables 가 오기 전에 빈 표를 만들 수 있어 읽기만 한다
  local v = type(db) == "table" and db.raceTheme or nil
  if type(v) ~= "string" then return "auto" end
  if T.ALIAS[v] then v = T.ALIAS[v] end
  if v == "off" or T.BASE[v] or (T.RACE[v] and T.RACE[v].listed) then return v end
  return "auto"
end

-- 이 진영의 플레이어가 v 를 고를 수 있는가. 자동(과 저장값 off)은 항상, 진영 공통은 자기 진영만, 종족은 그 종족의 진영(faction=nil 이면 양 진영)만.
-- 진영을 모르면(nil) 자동만 된다. 종족의 진영은 T.RACE[키].faction 이 단일 출처다.
function T.Allowed(v, faction)
  if v == "auto" or v == "off" then return true end
  if faction ~= "Alliance" and faction ~= "Horde" then return false end
  if T.BASE[v] then return v == faction end
  local r = T.RACE[v]
  return r ~= nil and r.listed == true and (r.faction == nil or r.faction == faction)
end

local function effective(faction)
  local v = stored()
  if v == "off" then return faction or "off" end   -- 진영을 알면 그 진영 공통, 모르면 off(기본 얼라이언스 색, 아래 Resolve)
  return T.Allowed(v, faction) and v or "auto"
end

-- 유효한 선택: 저장값이 이 캐릭터의 진영에서 고를 수 없으면 "auto". 저장된 "off" 는 진영 공통(진영 모름이면 "off")
function T.Setting()
  local _, faction = T.Detect()
  return effective(faction)
end

-- 결과 { race=키|nil, faction=팔레트 바탕 진영, detected=플레이어 진영|nil, source="off"(진영 모름)|"common"|"manual"|"race"|"faction"|"default", setting=유효 선택 }
function T.Resolve()
  local race, faction = T.Detect()
  local setting = effective(faction)
  if setting == "off" then return { faction = T.DEFAULT_FACTION, detected = faction, source = "off", setting = setting } end
  if T.BASE[setting] then return { faction = setting, detected = faction, source = "common", setting = setting } end
  local key, source
  if setting ~= "auto" then key, source = setting, "manual"
  elseif race and T.RACE[race] then key, source = race, "race" end
  if key then
    local r = T.RACE[key]
    return { race = key, faction = r.faction or faction or T.DEFAULT_FACTION, detected = faction, source = source, setting = setting }
  end
  if faction then return { faction = faction, detected = faction, source = "faction", setting = setting } end
  return { faction = T.DEFAULT_FACTION, detected = faction, source = "default", setting = setting }
end

---------------------------------------------------------------------------
-- 현재 팔레트와 변경 알림
---------------------------------------------------------------------------
local listeners = {}
function T.OnChange(fn) listeners[#listeners + 1] = fn end

-- 팔레트가 같아도 플레이어 진영(detected)이 바뀌면 알린다: 설정 화면의 선택 목록이 진영에 따라 달라진다(공통, 직접 선택 중에도)
local function infoKey(i) return (i.faction or "") .. "|" .. (i.race or "") .. "|" .. (i.detected or "") end

-- 현재 { palette, info }. 처음 부르면 계산한다.
function T.Current()
  if not T.cur then
    local info = T.Resolve()
    T.cur = { palette = T.Build(info.faction, info.race), info = info, key = infoKey(info) }
  end
  return T.cur.palette, T.cur.info
end

-- 선택·종족·진영이 바뀌었으면 다시 만들고 알린다. force 면 같아도 알린다. 반환: 바뀌었는지
function T.Reload(force)
  local info = T.Resolve()
  local key = infoKey(info)
  local was = T.cur
  local changed = (not was) or was.key ~= key
  T.cur = { palette = (changed or not was) and T.Build(info.faction, info.race) or was.palette, info = info, key = key }
  if changed or force then
    for _, fn in ipairs(listeners) do pcall(fn, T.cur.palette, info) end
  end
  return changed
end

-- 저장하고 즉시 반영. v = "auto" | 진영 키(공통) | 종족 키 | "off"(슬래시 호환: 진영을 알면 진영 공통으로 저장, 모르면 "off" 저장).
-- 실패하면 false, 이유: "unknown"(모르는 값) | "faction"(이 캐릭터의 진영에서 고를 수 없음) | "nofaction"(진영을 읽지 못해 고를 수 없음)
function T.SetSetting(v)
  if T.ALIAS[v] then v = T.ALIAS[v] end
  if not (v == "auto" or v == "off" or T.BASE[v] or (T.RACE[v] and T.RACE[v].listed)) then return false, "unknown" end
  local _, faction = T.Detect()
  if v == "off" and faction then v = faction end
  if not T.Allowed(v, faction) then return false, (faction == "Alliance" or faction == "Horde") and "faction" or "nofaction" end
  local db = A.DB()
  db.raceTheme = (v ~= "auto") and v or nil
  T.Reload(true)
  return true
end

-- 설정 목록 { { id, label }, ... }: 자동, (진영을 알면) 진영 공통, 그 진영에서 고를 수 있는 종족. faction 은 T.Detect 의 두 번째 값
function T.ChoicesFor(faction)
  local out = { { id = "auto", label = "자동" } }
  if faction ~= "Alliance" and faction ~= "Horde" then return out end
  out[#out + 1] = { id = faction, label = T.COMMON_LABEL[faction] }
  for _, k in ipairs(T.ORDER) do
    if T.Allowed(k, faction) then out[#out + 1] = { id = k, label = T.RACE[k].name } end
  end
  return out
end

function T.Choices()
  local _, faction = T.Detect()
  return T.ChoicesFor(faction)
end

-- 어느 진영에서든 나올 수 있는 선택 전부(설정 화면이 버튼을 한 번 만들고 보이기만 바꾼다): 자동, 진영 공통들, 종족들
function T.AllChoices()
  local out, seen = {}, {}
  for _, f in ipairs({ "Alliance", "Horde" }) do
    for _, ch in ipairs(T.ChoicesFor(f)) do
      if not seen[ch.id] then seen[ch.id] = true; out[#out + 1] = ch end
    end
  end
  return out
end

-- 슬래시 입력 -> 선택 id. 영문 키는 대소문자 무시, 한글 이름은 공백 무시. 모르면 nil
function T.ParseChoice(s)
  s = string.lower(tostring(s or ""))
  s = string.gsub(s, "^%s+", ""); s = string.gsub(s, "%s+$", "")
  if s == "" then return nil end
  if s == "auto" or s == "자동" then return "auto" end
  if s == "off" or s == "끄기" or s == "끔" then return "off" end
  local flat = string.gsub(s, "%s", "")
  if flat == "공통" or flat == "common" then   -- 이 캐릭터 진영의 공통. 진영을 모르면 아무 진영 키나 돌려 SetSetting 이 nofaction 으로 거절한다
    local _, fac = T.Detect()
    return (fac == "Alliance" or fac == "Horde") and fac or T.FACTIONS[1]
  end
  for _, f in ipairs(T.FACTIONS) do
    if flat == string.lower(f) or flat == string.gsub(T.COMMON_LABEL[f], "%s", "") or flat == (T.FACTION_KO[f] .. "공통") then return f end
  end
  local na = T.NAME_ALIAS[s] or T.NAME_ALIAS[flat]
  if na then return na end
  for _, k in ipairs(T.ORDER) do
    if string.lower(k) == flat or string.gsub(T.RACE[k].name, "%s", "") == flat then return k end
  end
  for alias, k in pairs(T.ALIAS) do if string.lower(alias) == flat then return k end end
  -- 영어 표시 이름(A.EN, 예: "night elf", "alliance common")도 받는다. 이 파일만 읽는 도구(A.EN 없음)에서는 건너뛴다
  local EN = type(A.EN) == "table" and A.EN or nil
  if EN then
    local function en(ko) local e = EN[ko]; return type(e) == "string" and string.lower((string.gsub(e, "%s", ""))) or nil end
    for _, f in ipairs(T.FACTIONS) do
      if flat == en(T.COMMON_LABEL[f]) or flat == en(T.FACTION_KO[f]) or flat == string.lower(f) .. "common" then return f end
    end
    for _, k in ipairs(T.ORDER) do if flat == en(T.RACE[k].name) then return k end end
  end
  return nil
end

-- 지금 상태를 화면 언어 한 줄로 (설정 화면, 슬래시)
-- 표(T.RACE[].name, FACTION_KO, COMMON_LABEL, ChoicesFor 의 label)는 한국어 원문 키 그대로 둔다: tools/gen_race_palettes.py 가
-- 이 파일만 따로 읽고(A.L 없음) ParseChoice 가 한글 이름을 맞춘다. 화면에 낼 때 A.L(값)으로 바꾼다.
function T.StatusText()
  local L = A.L
  local _, info = T.Current()
  local fk = L(T.FACTION_KO[info.faction] or info.faction)
  if info.source == "off" then return L("공통: 진영을 몰라 기본 색 (얼라이언스)") end
  if info.source == "common" then return L("직접 선택: %s", L(T.COMMON_LABEL[info.faction])) end
  if info.race then
    local rn = L(T.RACE[info.race].name)
    if info.source == "manual" then return L("직접 선택: %s (%s 바탕)", rn, fk) end
    return L("자동: %s (%s 바탕)", rn, fk)
  end
  if info.source == "faction" then return L("자동: 종족을 몰라 진영 색 (%s)", fk) end
  return L("자동: 종족과 진영을 몰라 기본 색 (얼라이언스)")
end
