-- WowfAsk Main: 이벤트(ADDON_LOADED, PLAYER_ENTERING_WORLD), 슬래시 명령.
local ADDON = ...
if type(ADDON) ~= "string" then ADDON = "WowfAsk" end
local A = WowfAsk
local S = A.state

local ok, ev = A.CallG("CreateFrame", "Frame", "WowfAskEventFrame")
if ok and ev then
  A.eventFrame = ev
  pcall(ev.RegisterEvent, ev, "ADDON_LOADED")
  pcall(ev.RegisterEvent, ev, "PLAYER_ENTERING_WORLD")
  pcall(ev.RegisterEvent, ev, "PLAYER_REGEN_DISABLED")   -- 복구 버튼 전투 중 비활성 갱신
  pcall(ev.RegisterEvent, ev, "PLAYER_REGEN_ENABLED")
  pcall(ev.RegisterEvent, ev, "GET_ITEM_INFO_RECEIVED")   -- 아이템 한글 이름 비동기 도착 (13.3)
  pcall(ev.RegisterEvent, ev, "QUEST_DATA_LOAD_RESULT")   -- 퀘스트 제목 비동기 도착
  pcall(ev.RegisterEvent, ev, "ITEM_DATA_LOAD_RESULT")    -- 아이템 데이터(아이콘) 비동기 도착 (v3.1)
  pcall(ev.SetScript, ev, "OnEvent", function(self, event, arg1)
    local okh, err = pcall(function()
      if event == "ADDON_LOADED" and arg1 == ADDON then
        A.DB()   -- SavedVariables 는 이 시점에 로드돼 있다
        A.IncludeMeta()
        A.ChatLoad()   -- 최근 대화 복원 (계약 12.2)
      elseif event == "GET_ITEM_INFO_RECEIVED" or event == "ITEM_DATA_LOAD_RESULT" then
        if A.Pub(arg1) then A.OnNameData("i", arg1) end
      elseif event == "QUEST_DATA_LOAD_RESULT" then
        if A.Pub(arg1) then A.OnNameData("q", arg1) end
      elseif event == "PLAYER_REGEN_DISABLED" or event == "PLAYER_REGEN_ENABLED" then
        A.RefreshSafe()
      elseif event == "PLAYER_ENTERING_WORLD" then
        if A.started then return end     -- 로딩 화면마다 오므로 1회만
        A.started = true
        A.EnsureSid()
        A.ScanSlots()
        A.BuildLauncher()
        A.After(2, function()
          if A.CanSend() then A.SendHello() end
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
  elseif cmd == "new" then
    A.NewChat()   -- 새 채팅 (24.4)
  elseif cmd == "clearall" then
    A.ClearAllThreads()   -- 모든 대화 스레드 지우기(설정·캐릭터 상태는 유지)
  elseif cmd == "clear" then
    A.ResetChat()
  elseif cmd == "cancel" then
    if not A.Cancel() then A.Print("진행 중인 조회가 없습니다") end
  elseif cmd == "status" then
    A.Print(string.format("%s · 다음 슬롯 %d · 남은 슬롯 %d", S.statusText or "", S.nextSlot, A.SlotsLeft()))
  else
    A.Print("와스크(Wask) 사용법: /wask 또는 /wfa (창 열기/닫기) | hunt | growth | new (새 채팅) | ghost 또는 투명 (투명 모드 토글) | clear (현재 대화 지우기) | clearall (모든 대화 지우기) | cancel | status | poi")
  end
end

do
  local scl = A.G("SlashCmdList")
  if type(scl) == "table" then
    _G.SLASH_WOWFASK1 = "/wowfask"
    _G.SLASH_WOWFASK2 = "/wask"
    _G.SLASH_WOWFASK3 = "/wfa"
    _G.SLASH_WOWFASK4 = "/와스크"   -- 한글 슬래시 별칭(지원되는 클라이언트에서만 동작)
    scl["WOWFASK"] = function(msg)
      local okc, err = pcall(A.Slash, msg)
      if not okc then A.ReportError(err) end
    end
  end
end
