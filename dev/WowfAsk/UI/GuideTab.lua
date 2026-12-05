-- WowfAsk UI/GuideTab: 설정 창의 설치 탭 본문(읽기 전용 안내). 맨 위에 서비스 연결 상태 3칸(연결 상태, 설치 경로, DB 경로), 그 아래 설치 단계 카드(A.GUIDE_STEPS, Core/Info.lua).
-- 설치 자동화는 없다: 글과 복사용 명령만 보여 준다. 게임 안에서는 링크를 열 수 없어 명령과 경로는 읽기 전용 입력칸(K.lockEdit)에 넣어 눌러서 Ctrl+C 로 복사한다.
-- 연결 상태는 A.ServiceConn()(Query/Query.lua: 질의와 제목 수집 확인에서 서비스 레코드를 읽었는지)을 그대로 쓴다. 경로는 서비스가 슬롯 레코드에 실어 보낸 값이고 메모리에만 두며 저장하지 않는다.
-- 한 번에 GUIDE_ROWS 칸을 보이고 마우스 휠(한 칸씩)이나 이전/다음 버튼(한 쪽씩)으로 넘긴다(라이선스 탭과 같은 방식).
-- 설정 창이 만든 본문 프레임(parent)에 채우고 내용 높이(닫기 줄 제외)를 돌려준다.
local A = WowfAsk
local U = A.ui
local K = U.kit
local call, makeText, makeFrame, backdrop, makeButton, setEnabled, show = K.call, K.makeText, K.makeFrame, K.backdrop, K.makeButton, K.setEnabled, K.show
local FONT, FONT_SMALL, C = K.FONT, K.FONT_SMALL, K.C

local PW = 540
local ROW_W = PW - 24
local GUIDE_ROWS, ROW_PITCH, ROW_H = 4, 88, 86   -- 설명은 최대 3줄
local LIST_Y = 8
local FOOT_H = 36
local GUIDE_H = LIST_Y + GUIDE_ROWS * ROW_PITCH + 4        -- 닫기 줄 제외한 내용 높이
local EDIT_X, EDIT_W = 8, ROW_W - 16
local PATH_MAX = 400

local function ago(t) return K.ago(t) end

-- 상태 3칸 + 단계 카드를 합친 목록. 칸 = { title, tag, tagKind(ok|warn|dim), desc, cmd }
function A.GuideCards()
  local st, info = "checking", nil
  if type(A.ServiceConn) == "function" then st, info = A.ServiceConn() end
  local cards = {}
  local conn = {
    connected = { "연결됨", "ok", "서비스 응답을 받았습니다. 마지막 응답: " .. ago(info and info.at) .. "." },
    down = { "연결 안 됨", "warn", "서비스가 응답하지 않았습니다. 서비스를 켜고 질문을 한 번 해 보세요." },
    checking = { "확인 중", "dim", "서비스를 켜 두고 질문을 한 번 하면 표시됩니다." },
  }
  local c = conn[st] or conn.checking
  cards[#cards + 1] = { title = "서비스 연결 상태", tag = c[1], tagKind = c[2], desc = c[3] }
  local ip, dp = info and info.ipath, info and info.dbpath
  local noPath = (st == "connected") and "서비스를 갱신하면 표시됩니다." or "서비스 연결 후 표시됩니다."
  cards[#cards + 1] = { title = "설치 경로", tagKind = "dim", desc = ip and "제거할 때 지울 폴더입니다. 폴더만 지우면 게임 AddOns 에 끊긴 연결 258개가 남으니 먼저 제거 안내의 uninstall.ps1 을 실행하세요. 경로에 Windows 사용자 이름이 들어갈 수 있으니 스크린샷을 공유할 때 가리세요." or noPath, cmd = ip }
  local dbNone = ip and "서비스가 연 로컬 DB 가 없습니다." or noPath
  cards[#cards + 1] = { title = "DB 경로", tagKind = "dim", desc = dp and "제거할 때 지울 파일입니다(서비스가 연 local.sqlite). 경로에 Windows 사용자 이름이 들어갈 수 있으니 스크린샷을 공유할 때 가리세요." or dbNone, cmd = dp }
  for _, s in ipairs(A.GUIDE_STEPS or {}) do
    cards[#cards + 1] = { title = s.title, tag = (s.state == "soon") and "준비 중" or "지금 가능", tagKind = (s.state == "soon") and "warn" or "ok", desc = s.desc, cmd = s.cmd }
  end
  return cards
end

local function maxOffset() return math.max(0, #A.GuideCards() - GUIDE_ROWS) end

function A.GuideScroll(d)
  U.guideOffset = math.max(0, math.min((U.guideOffset or 0) + d, maxOffset()))
  A.RefreshGuide()
end

function U.buildGuideTab(body)
  U.guideBody = body
  U.guideOffset = 0
  local wheel = function(_, delta) A.GuideScroll(-(delta or 0)) end
  call(body, "EnableMouseWheel", true)
  call(body, "SetScript", "OnMouseWheel", wheel)
  U.guideRows = {}
  for i = 1, GUIDE_ROWS do
    local row = makeFrame("Button", nil, body, { "BackdropTemplate" })
    call(row, "SetSize", ROW_W, ROW_H)
    call(row, "SetPoint", "TOPLEFT", body, "TOPLEFT", 12, -(LIST_Y + (i - 1) * ROW_PITCH))
    backdrop(row, "panelBg", "border")
    call(row, "EnableMouse", true)
    call(row, "EnableMouseWheel", true)
    call(row, "SetScript", "OnMouseWheel", wheel)
    local r = { frame = row }
    r.title = makeText(row, FONT_SMALL, "text")
    call(r.title, "SetPoint", "TOPLEFT", row, "TOPLEFT", 8, -5)
    call(r.title, "SetWidth", 340)
    call(r.title, "SetWordWrap", false)
    r.tag = makeText(row, FONT_SMALL, "dim")
    call(r.tag, "SetPoint", "TOPRIGHT", row, "TOPRIGHT", -8, -5)
    call(r.tag, "SetWidth", 120)
    call(r.tag, "SetJustifyH", "RIGHT")
    call(r.tag, "SetWordWrap", false)
    r.desc = makeText(row, FONT_SMALL, "dim")
    call(r.desc, "SetPoint", "TOPLEFT", row, "TOPLEFT", 8, -22)
    call(r.desc, "SetWidth", ROW_W - 16)
    call(r.desc, "SetWordWrap", true)
    r.edit = makeFrame("EditBox", nil, row, { "InputBoxTemplate", "BackdropTemplate" })
    call(r.edit, "SetSize", EDIT_W, 18)
    call(r.edit, "SetPoint", "TOPLEFT", row, "TOPLEFT", EDIT_X, -64)
    K.lockEdit(r.edit, PATH_MAX)
    U.guideRows[i] = r
  end
  U.guidePrev = makeButton(body, "WowfAskGuidePrev", "이전", 60, 24)
  call(U.guidePrev, "SetPoint", "BOTTOMLEFT", body, "BOTTOMLEFT", 12, 10)
  call(U.guidePrev, "SetScript", "OnClick", function() A.GuideScroll(-GUIDE_ROWS) end)
  U.guideNext = makeButton(body, "WowfAskGuideNext", "다음", 60, 24)
  call(U.guideNext, "SetPoint", "BOTTOMLEFT", body, "BOTTOMLEFT", 78, 10)
  call(U.guideNext, "SetScript", "OnClick", function() A.GuideScroll(GUIDE_ROWS) end)
  U.guidePos = makeText(body, FONT_SMALL, "dim")
  call(U.guidePos, "SetPoint", "BOTTOMLEFT", body, "BOTTOMLEFT", 150, 15)
  call(U.guidePos, "SetWidth", 120)
  call(U.guidePos, "SetWordWrap", false)
  return GUIDE_H
end

function U.refreshGuideTab()
  if not U.guideBody then return end
  local list = A.GuideCards()
  U.guideOffset = math.max(0, math.min(U.guideOffset or 0, math.max(0, #list - GUIDE_ROWS)))
  local first = U.guideOffset
  for i, r in ipairs(U.guideRows) do
    local e = list[first + i]
    if e then
      call(r.title, "SetText", e.title)
      call(r.tag, "SetText", e.tag or "")
      local c = C[e.tagKind or "dim"] or C.dim
      call(r.tag, "SetTextColor", c[1], c[2], c[3])
      call(r.desc, "SetText", e.desc or "")
      if e.cmd then K.setLocked(r.edit, e.cmd) end
      show(r.edit, e.cmd ~= nil)
    end
    show(r.frame, e ~= nil)
  end
  setEnabled(U.guidePrev, first > 0)
  setEnabled(U.guideNext, first < math.max(0, #list - GUIDE_ROWS))
  local last = math.min(first + GUIDE_ROWS, #list)
  call(U.guidePos, "SetText", (#list > 0) and string.format("%d-%d / %d", first + 1, last, #list) or "0 / 0")
end

function A.RefreshGuide() U.refreshGuideTab() end
