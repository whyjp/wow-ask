-- WowAsk Core/Notify: 답변 완료 알림. 질문 한 건이 끝날 때 (1) 알림음, (2) 와스크 창이 닫혀 있으면 답변 팝업(UI/Popup.lua)을 정한다.
-- 설정 두 개는 WowAskDB 에 저장한다(없으면 켬): notifySound(답변 완료 알림음), notifyPopup(창을 닫았을 때 답변 팝업). 팝업의 크기·배율(popupSize, popupScale)은 UI/Popup.lua 가 쓰고 여기서는 틀린 값만 지운다.
-- 소리 번호는 Core/Core.lua 의 A.SOUND 한 곳. 음원 파일은 저장소와 애드온에 넣지 않고 번호로만 재생한다(블리자드 자산 비동봉).
-- 게임 소리 CVar 는 읽기만 한다(몰래 바꾸지 않는다). 보호 함수가 없어 전투 중에도 동작한다.
local _, A = ...

---------------------------------------------------------------------------
-- 설정 (저장소는 WowAskDB 한 곳, 값이 없거나 불리언이 아니면 켬)
---------------------------------------------------------------------------
function A.NotifySoundOn() return A.DB().notifySound ~= false end
function A.NotifyPopupOn() return A.DB().notifyPopup ~= false end

function A.SetNotifySound(on)
  A.DB().notifySound = on and true or false
  return A.NotifySoundOn()
end

function A.SetNotifyPopup(on)
  A.DB().notifyPopup = on and true or false
  if not A.NotifyPopupOn() and type(A.PopupHide) == "function" then A.PopupHide() end
  return A.NotifyPopupOn()
end

-- 기본값 이전: 이 값이 생기기 전 저장소(없음)와 잘못된 값은 켬으로 채운다. 접속할 때 한 번(ADDON_LOADED).
function A.NotifyMigrate()
  local db = A.DB()
  if type(db.notifySound) ~= "boolean" then db.notifySound = true end
  if type(db.notifyPopup) ~= "boolean" then db.notifyPopup = true end
  -- 팝업 크기·배율 저장값(UI/Popup.lua): 형식이 틀리면 지운다(없음 = 기본). 배율은 단계 표에 없는 값을 읽을 때 100 으로 본다.
  local ps = db.popupSize
  if ps ~= nil then
    if type(ps) ~= "table" or type(ps.w) ~= "number" or ps.w ~= ps.w then db.popupSize = nil
    elseif ps.h ~= nil and (type(ps.h) ~= "number" or ps.h ~= ps.h) then ps.h = nil end
  end
  if db.popupScale ~= nil and (type(db.popupScale) ~= "number" or db.popupScale ~= db.popupScale) then db.popupScale = nil end
end

---------------------------------------------------------------------------
-- 게임 소리 설정 읽기 (CVar 문자열 "0" = 꺼짐). 읽을 수 없으면 꺼진 것으로 보지 않는다.
---------------------------------------------------------------------------
local function cvarOff(name)
  local ok, v = A.CallG("GetCVar", name)
  return ok and v ~= nil and tostring(v) == "0"
end

function A.SoundAllOff() return cvarOff("Sound_EnableAllSound") end            -- 게임 소리 전체 꺼짐: 재생을 시도하지 않는다
function A.SoundBackgroundOff() return cvarOff("Sound_EnableSoundWhenGameIsInBackground") end   -- 게임 창이 비활성이면 소리가 나지 않는다

---------------------------------------------------------------------------
-- 알림음: PlaySoundFile(번호) 하나. 실패(false 또는 오류, 함수 없음)하면 퀘스트 완료음 PlaySound 로 한 번 더.
-- 반환: "played" | "fallback" | "muted"(게임 소리 꺼짐, 시도 안 함) | "failed"
---------------------------------------------------------------------------
function A.PlayAnswerSound()
  if A.SoundAllOff() then return "muted" end
  local S = A.SOUND
  local pf = A.G("PlaySoundFile")
  if type(pf) == "function" then
    local ok, res = pcall(pf, S.answerDone, S.channel)
    if ok and res ~= false then return "played" end
  end
  local ps = A.G("PlaySound")
  if type(ps) == "function" then
    local ok, res = pcall(ps, S.fallbackKit, S.channel)
    if ok and res ~= false then return "fallback" end
  end
  return "failed"
end

---------------------------------------------------------------------------
-- 질문 한 건의 끝 (Query/Query.lua 의 finish 가 한 번 부른다)
--   status: done | error | timeout | idle | exhausted | cancel (finish 의 상태)
--   msg: 그 질의가 대화에 남긴 마지막 말풍선(답 또는 오류). 없으면 nil
-- 알림음: 답(done + 줄이 있는 bot 말풍선)일 때만, 창이 열려 있든 닫혀 있든 한 번. 오류·취소·시간 초과는 답이 아니라서 소리를 내지 않는다.
-- 팝업: 창이 닫혀 있을 때만. 답과 오류 한 줄을 보인다(취소는 사용자가 한 일이라 보이지 않는다).
-- 같은 질의 ID 는 한 번만 처리한다(디바운스).
---------------------------------------------------------------------------
function A.MainWindowOpen()
  local f = A.ui and A.ui.frame   -- UI/Kit.lua 가 만드는 표라 쓸 때 읽는다
  if not f then return false end
  local ok, shown = pcall(function() return f:IsShown() end)
  return ok and shown == true
end

function A.NotifyQueryEnd(q, status, msg)
  if type(q) ~= "table" or type(q.qid) ~= "string" then return false end
  if A.notifiedQid == q.qid then return false end
  A.notifiedQid = q.qid
  if status == "cancel" or type(msg) ~= "table" then return false end
  if status == "done" then
    if msg.role ~= "bot" or type(msg.lines) ~= "table" or #msg.lines == 0 then return false end
    if A.NotifySoundOn() then A.PlayAnswerSound() end
  elseif msg.role ~= "error" then
    return false
  end
  if A.NotifyPopupOn() and not A.MainWindowOpen() and type(A.PopupShow) == "function" then
    A.PopupShow(msg)
  end
  return true
end
