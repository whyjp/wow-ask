-- WowAsk Main: 이벤트(ADDON_LOADED, PLAYER_ENTERING_WORLD), 슬래시 명령.
local _, A = ...
local ADDON = A.ADDON
local S = A.state
local L = A.L

local ok, ev = A.CallG("CreateFrame", "Frame", A.GName("EventFrame"))
if ok and ev then
  pcall(ev.RegisterEvent, ev, "ADDON_LOADED")
  pcall(ev.RegisterEvent, ev, "PLAYER_ENTERING_WORLD")
  pcall(ev.RegisterEvent, ev, "PLAYER_REGEN_DISABLED")   -- 복구 버튼 전투 중 비활성 갱신
  pcall(ev.RegisterEvent, ev, "PLAYER_REGEN_ENABLED")
  pcall(ev.RegisterEvent, ev, "GET_ITEM_INFO_RECEIVED")   -- 아이템 한글 이름 비동기 도착 (13.3)
  pcall(ev.RegisterEvent, ev, "QUEST_DATA_LOAD_RESULT")   -- 퀘스트 제목 비동기 도착
  pcall(ev.RegisterEvent, ev, "PLAYER_LEAVING_WORLD")     -- 로딩 화면: 수집 호출 중지 (27절)
  pcall(ev.RegisterEvent, ev, "QUESTLINE_UPDATE")         -- 퀘스트라인 정보 도착 (27절, 수집 대기 단축)
  pcall(ev.RegisterEvent, ev, "ITEM_DATA_LOAD_RESULT")    -- 아이템 데이터(아이콘) 비동기 도착
  pcall(ev.SetScript, ev, "OnEvent", function(self, event, arg1)
    local okh, err = pcall(function()
      if event == "ADDON_LOADED" and arg1 == ADDON then
        A.DB()   -- SavedVariables 는 이 시점에 로드돼 있다
        if type(A.NotifyMigrate) == "function" then A.NotifyMigrate() end   -- 알림 설정 기본값(없으면 켬)
        A.langLoaded = A.Lang()   -- 이번 접속에서 글자 칸을 만들 언어(바꾼 언어는 다시 불러온 뒤 적용, 설정 > 기본 > 언어)
        A.DB().includeMeta = nil   -- 쓰지 않는 키: 위치·상태 메타는 항상 보낸다(남은 저장값은 지운다)
        A.ChatLoad()   -- 최근 대화 복원 (계약 12.2)
        A.Theme.Reload()   -- 저장된 종족 색 선택 반영(파일 로드 때는 SavedVariables 가 아직 없다)
      elseif event == "GET_ITEM_INFO_RECEIVED" or event == "ITEM_DATA_LOAD_RESULT" then
        if A.Pub(arg1) then A.OnNameData("i", arg1) end
      elseif event == "QUEST_DATA_LOAD_RESULT" then
        if A.Pub(arg1) then A.OnNameData("q", arg1) end
        if A.Pub(arg1) and type(A.CollectOnQuestData) == "function" then A.CollectOnQuestData(arg1) end
      elseif event == "PLAYER_LEAVING_WORLD" then
        if type(A.CollectOnWorld) == "function" then A.CollectOnWorld(false) end
      elseif event == "QUESTLINE_UPDATE" then
        if type(A.CollectOnQuestLineUpdate) == "function" then A.CollectOnQuestLineUpdate() end
      elseif event == "PLAYER_REGEN_DISABLED" or event == "PLAYER_REGEN_ENABLED" then
        A.RefreshSafe()
      elseif event == "PLAYER_ENTERING_WORLD" then
        if type(A.CollectOnWorld) == "function" then A.CollectOnWorld(true) end   -- 로딩이 끝날 때마다(27절)
        A.Theme.Reload()   -- 플레이어 종족·진영은 월드 진입 뒤에야 읽히는 경우가 있어 다시 고른다(바뀐 때만 다시 칠함)
        if A.started then return end     -- 로딩 화면마다 오므로 1회만
        A.started = true
        A.EnsureSid()
        A.ScanSlots()
        A.BuildLauncher()
        A.After(2, function()
          if A.CanSend() then A.SendHello() end
          if type(A.OnboardSchedule) == "function" then A.OnboardSchedule() end   -- 서비스 연결 백그라운드 확인(알리지 않고 플래그만, 49절)
          if type(A.CollectSchedule) == "function" then A.CollectSchedule() end   -- 수집 확인 CP 예약 (27절)
          A.RefreshSafe()
        end)
      end
    end)
    if not okh then A.ReportError(err) end
  end)
end

function A.Slash(msg)
  local cmd = string.lower(A.Trim(tostring(msg or "")))
  if cmd == "" then
    A.Toggle()
  elseif cmd == "hunt" or cmd == "growth" then
    A.Ask(cmd)
  elseif cmd == "poi" or cmd == "poi all" then
    A.PoiDiagnose(cmd == "poi all")   -- 퀘스트 위치 진단 (/wfa poi, /wfa poi all = 강제 전체 순회 후 요약)
  elseif cmd == "ghost" or string.sub(cmd, 1, 6) == "ghost " then
    A.GhostSlash(string.sub(cmd, 7))   -- 투명 모드 (반투명 + 클릭 통과; 토글/on/off/투명도)
  elseif cmd == "투명" or string.sub(cmd, 1, 7) == "투명 " then
    A.GhostSlash(string.sub(cmd, 8))   -- 한글 별칭
  elseif cmd == "dragdebug" or string.sub(cmd, 1, 10) == "dragdebug " then
    if type(A.DragDebugSlash) == "function" then
      A.DragDebugSlash(string.sub(cmd, 11))   -- 창 이동/크기조절 진단 줄 출력 (꺼짐이 기본, 저장 안 함)
    else
      A.Print(L("창 이동 진단(dragdebug)은 새 파일(UI/Drag.lua)이라 클라이언트를 완전히 다시 시작해야 로드됩니다"))
    end
  elseif cmd == "new" then
    A.NewChat()   -- 새 채팅 (24.4)
  elseif cmd == "clearall" then
    A.ClearAllThreads()   -- 모든 대화 스레드 지우기(설정·캐릭터 상태는 유지)
  elseif cmd == "collect" or string.sub(cmd, 1, 8) == "collect " then
    local arg = string.sub(cmd, 9)
    if arg == "off" then A.CollectSetEnabled(false); A.Print(L("제목 수집을 껐습니다 (/wfa collect on 으로 켭니다)"))
    elseif arg == "on" then A.CollectSetEnabled(true); A.Print(L("제목 수집을 켰습니다"))
    else A.Print(A.CollectStatusText()) end
  elseif string.match(cmd, "^(%S+)") == "추천" or string.match(cmd, "^(%S+)") == "suggest" then
    local arg = A.Trim(string.match(cmd, "^%S+%s*(.*)$") or "")   -- 입력줄 이름 추천 (on | off)
    if arg == "off" then A.DB().suggest = false; if A.SuggestHide then A.SuggestHide() end; A.Print(L("이름 추천을 껐습니다 (/wfa 추천 on 으로 켭니다)"))
    elseif arg == "on" then A.DB().suggest = nil; A.Print(L("이름 추천을 켰습니다"))
    elseif arg == "진단" or arg == "debug" then   -- 한글 조합 중 글·커서 값을 검색마다 채팅에 한 줄로 보인다(다시 부르면 끔)
      A.ui.sgDebug = not A.ui.sgDebug
      A.Print(A.ui.sgDebug and "suggest debug on: text / cursor / ime / effective" or "suggest debug off")
    else A.Print(L(A.DB().suggest == false and "이름 추천: 꺼짐 (/wfa 추천 on)" or "이름 추천: 켜짐 (/wfa 추천 off)")) end
  elseif string.match(cmd, "^(%S+)") == "설정" or string.match(cmd, "^(%S+)") == "options" or string.match(cmd, "^(%S+)") == "settings" then
    -- 설정 창. 탭 이름을 주면 그 탭으로 연다: /wfa 설정 연동 (기본, 페르소나, 연동, 알림, 기억, 라이선스, 정보)
    local arg = A.Trim(string.match(cmd, "^%S+%s*(.*)$") or "")
    if arg == "" then A.ToggleSettings()
    elseif A.SettingsTabId(arg) then A.ToggleSettings(A.SettingsTabId(arg))
    else A.Print(L("알 수 없는 탭입니다: %s (기본, 페르소나, 연동, 알림, 기억, 라이선스, 정보)", arg)) end
  elseif A.Integrations.Get(string.match(cmd, "^(%S+)") or "") then
    -- 외부 애드온 연동 상태/켜기/끄기: gj, questie, leatrix
    A.Integrations.Slash(A.Integrations.Get(string.match(cmd, "^(%S+)")), A.Trim(string.match(cmd, "^%S+%s*(.*)$") or ""))
  elseif string.match(cmd, "^(%S+)") == "theme" or string.match(cmd, "^(%S+)") == "테마" or string.match(cmd, "^(%S+)") == "종족색" then
    A.ThemeSlash(A.Trim(string.match(cmd, "^%S+%s*(.*)$") or ""))   -- 테마(종족 색) (auto | 공통 | 종족 키)
  elseif string.match(cmd, "^(%S+)") == "font" or string.match(cmd, "^(%S+)") == "글꼴" then
    A.FontSlash(A.Trim(string.match(cmd, "^%S+%s*(.*)$") or ""))   -- 글꼴 (game | wask)
  elseif string.match(cmd, "^(%S+)") == "lang" or string.match(cmd, "^(%S+)") == "language" or string.match(cmd, "^(%S+)") == "언어" then
    A.LangSlash(A.Trim(string.match(cmd, "^%S+%s*(.*)$") or ""))   -- 화면 언어 (auto | ko | en)
  elseif string.match(cmd, "^(%S+)") == "scale" or string.match(cmd, "^(%S+)") == "크기" then
    A.ScaleSlash(A.Trim(string.match(cmd, "^%S+%s*(.*)$") or ""))   -- 창 크기 단계 (소 | 중 | 대 | 다음)
  elseif cmd == "cancel" then
    if not A.Cancel() then A.Print(L("진행 중인 조회가 없습니다")) end
  elseif cmd == "status" then
    A.Print(L("%s · 다음 슬롯 %d · 남은 슬롯 %d", L(S.statusText or ""), S.nextSlot, A.SlotsLeft()))
  else
    A.Print(L("와스크(Wask) 사용법: /wask 또는 /wfa (창 열기/닫기) | hunt | growth | new (새 채팅) | ghost 또는 투명 (투명 모드 토글) | clearall (모든 대화 지우기) | cancel | status | poi | collect (off/on) | 설정 또는 options (설정 창: 기본, 페르소나, 연동, 알림, 기억, 라이선스, 정보 탭. 예: 설정 연동) | theme 또는 테마 (테마: 종족 색 auto/공통/종족) | font 또는 글꼴 (game/wask) | lang 또는 언어 (화면 언어 auto/ko/en) | scale 또는 크기 (창 크기 소/중/대/다음) | gj (갓존슨 연동 상태, on/off) | questie (Questie 연동, on/off) | leatrix (Leatrix Maps 상태) | dragdebug (창 이동·크기 진단 출력 on/off)"))
  end
end

do
  local scl = A.G("SlashCmdList")
  if type(scl) == "table" then
    for i, cmd in ipairs(A.SLASH_CMDS) do _G["SLASH_" .. A.SLASH_KEY .. i] = cmd end   -- 변형별 명령(Core.lua)
    scl[A.SLASH_KEY] = function(msg)
      local okc, err = pcall(A.Slash, msg)
      if not okc then A.ReportError(err) end
    end
  end
end
