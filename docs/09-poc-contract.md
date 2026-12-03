# 09. PoC 계약: WowfProbe 애드온 ↔ wowf_poc 백엔드

목표: `docs/07`, `docs/08`의 `[미검증]` 항목을 **한 번의 게임 실행**으로 최대한 측정한다. 에이전트는 인게임 테스트를 할 수 없으므로 이 문서가 유일한 공유 기준이다. 문서와 다르게 구현하지 말고, 모호하면 가장 단순한 쪽으로 구현한 뒤 `docs/09-poc-notes.md`가 아니라 **자기 디렉터리의 README에** 가정을 적는다.

## 0. 디렉터리 소유권 (겹치지 않는다)
| 소유자 | 디렉터리 | 내용 |
|---|---|---|
| A 애드온 | `dev/WowfProbe/**` (단 `pool/`, `Plan.lua`는 생성물) | Lua 애드온, 오프라인 mock 테스트 |
| B 백엔드 | `tools/wowf_poc/**` (단 `fontgen.py`, `slotgen.py`, `assets.py`는 C 소유) | 로그 watcher, cue 처리기, 실행기, 결과 수집·리포트, selftest |
| C 에셋 | `tools/wowf_poc/fontgen.py`, `slotgen.py`, `assets.py`, `dev/WowfSlots/**` | TTF 생성기, 슬롯 애드온 생성, 풀 생성 |
| 메인(나) | `tools/wowf_poc/install.ps1`, `uninstall.ps1`, 이 문서, 통합 테스트 | |

게임 폴더(`C:\World of Warcraft\_forever_`)에는 **쓰지 않는다.** 설치는 메인이 junction으로 한다. 에이전트는 게임을 실행하지 않는다. 테스트용 파이썬: `<VENV>\Scripts\python.exe` (lupa, fonttools 설치됨. 필요하면 이 venv에 pillow 등을 pip install 해도 된다). 저장소에 쓰는 스크립트는 표준 라이브러리만 쓰되 fontgen만 `fonttools`를 쓴다(`requirements-poc.txt`에 기록).

## 1. 설치 구조
```
AddOns\WowfProbe        ← junction → <repo>\dev\WowfProbe
AddOns\WowfSlot001..008 ← junction → <repo>\dev\WowfSlots\WowfSlot001..008
```
- 접두는 `Wowf`. `GodJohnson*` 금지. 새 폴더이므로 **클라이언트 시작 전에 모두 존재해야** 한다.
- 모든 Lua 파일은 TOC에 미리 선언한다. TOC `## Interface: 16001`.
- 파일은 UTF-8, BOM 없음.

## 2. 실행 흐름
1. `run_poc.py prepare --run <RID>`: `Plan.lua` 생성, `pool/`·슬롯 초기 파일 생성, `Logs\*.log` 크기·mtime 기준선 기록.
2. `run_poc.py watch --run <RID>`: **게임 시작 전에** 먼저 켠다. `Logs\General.log` 등을 tail(매 폴링마다 stat + 열기-읽기-닫기, 핸들을 쥐고 있지 않는다. 클라이언트가 시작할 때 로그를 새로 만들기 때문).
3. 메인이 게임을 실행하고 로그인한다(사용자 또는 computer use).
4. 애드온이 `PLAYER_ENTERING_WORLD` 후 `Plan.startDelaySec`(기본 8) 뒤 프로브를 순차 자동 실행한다.
5. 프로브가 `CUE`를 로그로 보내면 watcher가 해당 처리기를 실행한다(파일 생성·교체).
6. 애드온이 `DONE` 프레임을 쓰면 watcher가 종료 대기 상태로 전환한다. 사용자가 로그아웃(또는 `/reload`가 아닌 **종료/로그아웃**)하면 `collect`가 `WTF\...\SavedVariables\WowfProbe.lua`를 읽는다.
7. `run_poc.py collect --run <RID>`: SV + 로그 관측을 병합해 `data/poc/<RID>/results.json`, `docs/results/poc-<RID>.md` 생성.

## 3. 출력 프레임 (애드온 → 로그)
한 줄 형식 (`C_Log.LogMessage(line)`의 `line`):
```
WFP|1|<RID>|<seq>|<probe>|<kind>|<payload>
```
- `RID`: 영숫자+`-`. `seq`: 애드온 실행 중 단조 증가 정수(1부터).
- `probe`: `P00`..`P09` 또는 `SYS`. `kind` ∈ `START`, `DATA`, `RESULT`, `CUE`, `ERR`, `DONE`.
- `payload`: `k=v` 쌍을 `;`로 연결. 값은 `%`→`%25`, `;`→`%3B`, `=`→`%3D`, `|`→`%7C`, 개행→`%0A` 로 이스케이프(그 외 UTF-8 그대로).
- 로그의 실제 줄은 `12/2 18:03:11.123  [N][Lua] WFP|1|...` 처럼 앞에 접두가 붙는다. watcher는 줄에서 `WFP|1|`을 찾아 그 뒤만 파싱한다. 우선순위 표시(`[N]`,`[W]`,`[E]`)와 `[Lua]` 태그는 기록만 한다.
- 모든 프레임은 `t_game`(`GetTime()` 소수 3자리)과 `t_epoch`(`time()`)를 payload에 포함한다.
- RESULT 프레임 필수 필드: `status`(`pass`|`fail`|`skip`|`error`), `notes`. 그 외 필드는 프로브별.
- `CUE` 프레임 필수 필드: `name`, `id`(프로브 내 유일). watcher는 cue를 처리한 뒤 `data/poc/<RID>/cues.jsonl`에 `{name,id,t_seen,t_done,ok}`를 남긴다.

## 4. SavedVariables (ground truth)
`## SavedVariables: WowfProbeDB`
```lua
WowfProbeDB = {
  runs = {
    [RID] = {
      env = { build=..., version=..., tocversion=..., locale=..., interface=16001 },
      results = { P00 = { status=..., notes=..., t_game=..., t_epoch=..., data = { k = v, ... } }, ... },
      events  = { { seq=, t_game=, probe=, kind=, payload= }, ... },  -- 보낸 모든 프레임(상한 2000개)
    },
  },
}
```
로그 채널이 죽어도 결과가 SV에 남는다. 한 실행당 한 `RID`.

## 5. Plan.lua (백엔드가 시작 전 생성, 애드온 폴더 안)
`dev/WowfProbe/Plan.lua`는 TOC에서 `Core.lua`보다 앞에 로드된다.
```lua
WowfProbePlan = {
  runId = "20261202-1",
  startDelaySec = 8,
  probes = { P00=true, P01=true, P02=true, P03=true, P04=true, P05=true, P06=true, P07=true, P08=true, P09=true },
  pollMs = 500,                 -- 인바운드 폴링 주기 (P07, P09)
  pool = {                      -- C가 만든 파일 이름 (애드온 상대 경로는 "Interface\\AddOns\\WowfProbe\\pool\\<name>")
    known   = { "K0001.ttf", "K0002.ttf" },
    cases   = { C1="Q0001.ttf", C2="Q0002.ttf", C3="Q0003.ttf", C4="Q0004.ttf" },  -- C3은 시작 시 존재하지 않는다
    rtt     = { "R0001.ttf", ... "R0040.ttf" },
    runtime = "RT0001.ttf",     -- P06: 시작 시 존재하지 않는다. cue 후 백엔드가 생성
  },
  slots = { "WowfSlot001", ..., "WowfSlot008" },
  rttCount = 20,
  rate = { lengths = {64,128,256,512,1024,2048,4096}, bursts = {1,10,100,500} },
}
```
`Plan.lua`가 없거나 `runId`가 비면 애드온은 자동 실행하지 않고 `/wowfprobe run`만 허용한다.

## 6. 풀 폰트 패킷 규약 (A 디코더 ↔ C 인코더)
- 폰트 1개 = 패킷 1개. 글리프 48개, 글리프 `k`(0..47)는 문자 `string.char(0x41 + k)` (`A`..`p`).
- **(개정 v2)** units-per-em **1024**, 글리프 `k`의 advance width = `(16 + v[k]) * 16` units (v는 0..255 바이트). 디코드: 폰트 크기 **64**로 `SetFont(path, 64, "")` 한 뒤, 숨은 FontString에 문자 1개를 `SetText`하고 `w = GetStringWidth()` → `v = round(w) - 16`. 이때 `w`는 `16+v` 픽셀로 **1px 단위**다. (개정 이유: 크기 100에서 0.1px 해상도를 요구하면 FreeType 힌팅이 advance를 정수 px로 반올림해 디코드가 깨진다는 Pillow 관찰이 있었다. 참고 저장소 wow-forever-codex도 1단계 = 1px 구성을 쓴다.) 허용오차: `|w - round(w)| > 0.2`이면 해당 글리프를 `unclean`으로 표시하고 `v`는 반올림값으로 쓰되 `c<n>_unclean` 개수를 결과에 기록한다. 한 프레임에 최대 12글리프 측정(상수), 다음 프레임에 이어 측정.
- 바이트 배치: `v[0]=0xA5`(유효 패킷 매직), `v[1..2]=seq`(big-endian 16비트), `v[3]=len`(0..42), `v[4..4+len-1]=payload`, 나머지는 0, `v[47]=checksum` = 앞 47바이트 합 mod 256.
- **placeholder 패킷**: `v[0]=0x00`, 나머지 0 (checksum 0). 유효하지만 "빈" 패킷.
- `SetFont`가 false/에러면 `read=fail`로 기록한다. 존재하지 않는 파일에 `SetFont`가 어떤 값을 돌려주는지 자체가 측정 대상이다.
- 각 풀 파일 이름은 **프로세스당 1회만 읽는 것으로 가정**한다. 같은 이름을 다시 읽는 것은 P07의 `C2`처럼 의도된 케이스에서만 한다.

## 7. 프로브 명세
모든 프로브는 `pcall`로 감싸고 API 존재 여부를 먼저 확인한다. 실패해도 다음 프로브로 진행한다. 프로브 사이 간격은 최소 1초(`C_Timer.After`).

| ID | 이름 | 동작 | RESULT 필드 |
|---|---|---|---|
| P00 | env/api survey | `GetBuildInfo()`, `GetLocale()`, `issecure()`. 존재 조사: `io`, `os`, `loadstring`, `C_Log.{LogMessage,LogWarningMessage,LogErrorMessage,LogMessageWithPriority}`, `ConsoleEcho`, `Screenshot`, `LoggingChat`, `LoggingCombat`, `C_UIFileAsset.{IsKnownFile,IsLooseFile,GetFileID}`, `C_AddOns.{LoadAddOn,GetNumAddOns,GetAddOnInfo,IsAddOnLoaded}`, `C_Discord`, `C_VoiceChat.SpeakText`, `C_Timer`, `debugprofilestop` | `build`, `tocversion`, `locale`, `exists_<name>=0/1` |
| P01 | C_Log in addon context | 네 가지 `C_Log` 함수 각각을 (a) 이벤트 핸들러 안, (b) `C_Timer.After` 콜백, (c) `C_Timer.NewTicker` 콜백(3회)에서 `pcall` 호출, 토큰 `P01-<ctx>-<fn>-<n>`을 보낸다. 실제로는 프레임 자체가 `C_Log`이므로 **프레임이 로그에 도착하는지가 곧 결과**다. 추가로 토큰 전용 줄(프레임 형식이 아닌 `P01TOKEN-<ctx>-<n>`)도 한 번 쓴다 | `ok_<ctx>_<fn>`(pcall 결과), `err_*` |
| P02 | ConsoleEcho | `ConsoleEcho("P02TOKEN-<n>")` 3회 | `ok`, `err` |
| P03 | Screenshot() | `SCREENSHOT_SUCCEEDED/FAILED/STARTED` 이벤트 등록 후 `C_Timer.After`에서 `Screenshot()` 1회, 3초 뒤 1회 더, 같은 초에 2회(`Screenshot(); Screenshot()`) 1회. 비전투에서만 | `called`, `ev_started`, `ev_succeeded`, `ev_failed`, `t_*` |
| P04 | chat log | `local was = LoggingChat()` 저장 → `LoggingChat(true)` → `DEFAULT_CHAT_FRAME:AddMessage("P04TOKEN-<n>")`(로컬 전용, 서버로 안 감) → 3초 뒤 `LoggingChat(was)`로 복원. **`SendChatMessage`·귓속말은 쓰지 않는다** | `was`, `set_ok`, `restored` |
| P05 | log rate/limits | 길이 `Plan.rate.lengths`의 줄(영문 + 한글 + 이스케이프 문자 섞음, 헤더에 `len=<N>` 포함, 끝에 `END`)을 1줄씩, 그 다음 한 프레임에 `bursts` 개수만큼 연속 호출. 총량 1MB 이하. 각 줄에 `burst=<b>;i=<i>`로 번호를 붙여 유실·잘림을 백엔드가 센다 | `sent_lengths`, `sent_total_bytes`, `frame_ms`(burst별 `debugprofilestop` 차) |
| P06 | UIFileAsset | 파일 3종에 `C_UIFileAsset.IsKnownFile`, `IsLooseFile`, `GetFileID`와 `SetFont` 반환값을 기록: (a) `K0001.ttf`(시작 전 존재), (b) `RT0001.ttf`(미존재, **cue 전에 한 번 조회 = 음성 캐시 테스트**), (c) cue `P06_CREATE` 후 백엔드가 `RT0001.ttf`를 만들면 3초 뒤 같은 API 재조회, 그리고 이어서 `RT0001.ttf` 읽기(`SetFont`+측정)도 시도 | `a_known,a_loose,a_fid,a_setfont`, `b0_*`(생성 전), `b1_*`(생성 후), `b1_decoded` |
| P07 | font pool (X4) | 케이스 4개. 각 케이스는 **서로 다른 이름**. C1: cue `P07_REPLACE_C1`(백엔드가 `Q0001.ttf`를 유효 패킷으로 교체) 후 **첫 읽기** → 신선한 값이 읽히는가. C2: 먼저 `Q0002.ttf`(placeholder)를 읽고, cue `P07_REPLACE_C2` 후 **다시 읽기** → 캐시(placeholder 그대로)인가 신선한가. C3: 시작 시 없던 `Q0003.ttf`를 cue `P07_CREATE_C3` 후 읽기. C4: `Q0004.ttf`를 읽기 전에 cue `P07_REPLACE_C4`로 교체하고 5초 대기 후 읽기 | 케이스별 `c<n>_setfont`, `c<n>_valid`, `c<n>_seq`, `c<n>_payload_hex`, `c<n>_ms`, `c<n>_fresh=0/1/unknown` |
| P08 | LoD slot | `WowfSlot001` 로드 전 `C_AddOns.IsAddOnLoaded`/`GetAddOnInfo` 확인(존재 확인). 슬롯 001은 cue `P08_WRITE_001` 후 `C_AddOns.LoadAddOn("WowfSlot001")`(없으면 `LoadAddOn`)로 로드하고 `WowfSlotData["001"]` 읽기. 슬롯 002는 cue **없이** 로드(기준선). 슬롯 003은 로드 후 cue로 파일을 바꾸고 `LoadAddOn` 재호출(재로드 불가 확인). 슬롯 004~008은 연속 로드 비용(`debugprofilestop`) 측정 | `s1_loaded`,`s1_seq`,`s1_fresh`, `s2_*`, `s3_second_load_*`, `load_ms_<n>` |
| P09 | RTT (X6) | `Plan.rttCount`회 반복: `REQ i` 프레임(`DATA`, `kind=DATA`, probe `P09`, payload `req=<i>`)을 `C_Log`로 보내고 즉시 `Plan.pool.rtt[i]`를 `pollMs` 주기로 폴링. 읽은 패킷의 `seq`가 `i`와 같으면 `ACK i`를 로그로 보내고 왕복 `rtt_ms`(`debugprofilestop` 기준)를 기록. 요청당 타임아웃 15초. 백엔드는 REQ를 보면 `R<i>.ttf`를 응답 패킷(`seq=i`, payload=`echo:<i>`)으로 교체한다 | `n_ok`, `n_timeout`, `rtt_ms_list`, `rtt_p50`, `rtt_p95` |

프로브 실행 순서: P00 → P01 → P02 → P05 → P04 → P06 → P07 → P08 → P09 → P03 → `DONE`. (P03은 스크린샷 파일이 생기므로 마지막.)

## 8. cue 처리기 (백엔드)
cue `name` → 동작:
| name | 동작 |
|---|---|
| `P06_CREATE` | `pool/RT0001.ttf`를 유효 패킷(`seq=0x0606`, payload `runtime`)으로 원자적 생성(임시 파일 → `os.replace`) |
| `P07_REPLACE_C1` / `_C4` | 해당 `Q000x.ttf`를 유효 패킷(`seq=n`, payload `fresh-Cn`)으로 원자적 교체 |
| `P07_REPLACE_C2` | `Q0002.ttf`를 유효 패킷으로 교체(애드온이 이미 placeholder를 읽은 상태) |
| `P07_CREATE_C3` | `Q0003.ttf` 생성 |
| `P08_WRITE_001` | `dev/WowfSlots/WowfSlot001/Data.lua`를 `seq=0x0801`, payload `fresh` 로 교체 |
| `P08_WRITE_003` | `WowfSlot003/Data.lua` 교체 (이미 로드된 뒤) |
| REQ(P09 DATA `req=<i>`) | `pool/R<i>.ttf` 교체. cue가 아니라 DATA 프레임으로 트리거 |
처리기 지연(`t_done - t_seen`)을 `cues.jsonl`에 기록한다. 처리기는 **프레임을 본 직후 가능한 한 빨리** 실행한다(폴링 주기 20ms 이하).

## 9. 백엔드 관측 (watcher)
- `General.log` 외에도 `Logs\WoWChatLog.txt`(P04), `Screenshots\` 디렉터리(P03)를 관측한다.
- 파일 크기·mtime 시계열을 50ms 주기로 `data/poc/<RID>/logstat.jsonl`에 남긴다(X0). 프레임 도착 지연 = (watcher가 줄을 읽은 시각) − (줄의 `HH:MM:SS.mmm` 타임스탬프). 줄 타임스탬프가 로컬 시각이므로 같은 시계 기준임에 유의한다.
- `P03`: 실행 전 `Screenshots\` 목록 기준선, 실행 후 새 파일의 이름·크기·확장자·생성 시각을 기록. 새 파일은 **복사본을 scratchpad(`--scratch` 인자)에 두고** 원본은 삭제 대상 목록(`created_files.json`)에만 올린다. 삭제는 `run_poc.py cleanup`이 사용자가 지정한 RID의 목록에 있는 것만 지운다. 스크린샷 이미지는 repo에 두지 않는다.
- repo에는 개인 정보(계정 번호, 캐릭터명, 스크린샷, 채팅)를 쓰지 않는다. SV 경로에 계정 번호가 있으므로 리포트에는 경로를 싣지 않는다.

## 10. 완료 기준
- 에이전트 산출물은 **오프라인 테스트가 통과**해야 한다: A는 lupa mock으로 전체 프로브 시퀀스가 `DONE`까지 도는 것, B는 가짜 로그로 selftest, C는 fonttools로 만든 폰트를 다시 열어 advance가 규약대로인 것.
- 최종 결과는 빌드 번호와 **측정값**을 담은 `docs/results/poc-<RID>.md`.

---

## 11. 계약 v3 (2차 실행: 로그 버퍼링 대응 + SetFont 원인 조사)

1차 실행(`20261202-1`) 결과: `General.log`는 약 48KiB 단위로 버퍼링되어 내려온다는 가설이 있다(도착 지연 p50 1.5초, p95 64초). cue가 늦게 도착해 P06~P09가 판정 불가였고, 시작 전부터 있던 생성 TTF에서도 `SetFont`가 `false`를 돌려줬다.

### 11.1 Plan 추가 키
```lua
WowfProbePlan.pump = { lines = 14, len = 3900 }   -- 플러시 유도용 패딩 (줄 수 × 줄 길이, 3900은 1차에서 온전했던 2048~4089 사이의 안전값)
WowfProbePlan.cueWaitSec = 4                       -- cue 후 pump → 이 시간 뒤 읽기
WowfProbePlan.pool.variants = { "V01.ttf", ..., "V08.ttf" }   -- P11 진단용 폰트 변형 (C가 생성)
WowfProbePlan.gameFonts = { "Fonts\ARIALN.TTF", ... }        -- 백엔드가 _forever_\Fonts\ 를 스캔해 채운다 (최대 12개, 확장자 ttf/otf)
WowfProbePlan.extFonts  = { "Interface\AddOns\GodJohnsonGoldBorder\Media\Fonts\<이름>", ... }  -- 백엔드가 갓존슨 Media\Fonts 를 읽기 전용 스캔 (최대 4개). 읽기만 하고 어떤 것도 복사하지 않는다
```
프로브 실행 순서(v3): `P00 → P01 → P02 → P10 → P11 → P05 → P04 → P06 → P07 → P08 → P09 → P03 → DONE`.

### 11.2 pump 규약
- `W.Flush(reason)`: `Plan.pump.lines`줄을 한 프레임에 연속 기록. 각 줄: `WFP|1|<RID>|<seq>|PUMP|DATA|n=<i>;pad=<xxxx...>` 전체 길이가 정확히 `Plan.pump.len`바이트(접두 제외 기준, 프레임 부분)가 되게 ASCII 패딩. PUMP 프레임은 SV `events`에 저장하지 않고 개수만 센다(`pump_count`, `pump_bytes`). 총 로그 상한 계산에는 포함하되, **CUE/REQ 직후의 pump는 상한과 무관하게 항상 보낸다**(최대 한도 4MB).
- **CUE를 보낸 직후, REQ를 보낸 직후에 `W.Flush`를 호출**한다. `cueWaitSec` 뒤에 읽는다.
- 백엔드는 `PUMP` 프레임을 `frames.jsonl`에 저장하지 않고 카운터만 센다(성능).

### 11.3 P10 flush 측정 (애드온)
각 `k` ∈ {0, 4, 8, 16, 32, 48, 56, 64} (KB)에 대해: `P10 DATA marker=<k>;pump_kb=<k>;t_game=...;t_epoch=...` 한 프레임을 보내고, `k>0`이면 `ceil(k*1024/len)`줄 pump를 보내고, 3초 대기. 마지막에 RESULT(`status=pass`, `markers=8`). 백엔드는 마커별 `latency_ms`와 read 배치 경계, 배치별 바이트(`batches.jsonl`: `t_read, bytes, first_seq, last_seq`)로 **버퍼 크기 추정**(누적 바이트가 플러시될 때마다 기록)과 최소 유효 pump 크기를 리포트에 낸다.

### 11.4 P11 font compat (애드온)
`SetFont`가 `false`인 원인 분리 실험. 각 후보에 대해 `local fs = W.GetFontStrings()[1]`로 `SetFont(path, 64, "")` → 반환값, 이어서 `SetFont(path, 12, "")` 반환값, 성공이면 `GetStringWidth`로 `A`, `B`, `Z` 폭(소수 3자리)과 `GetFont()`가 돌려준 경로를 기록한다.
- 후보: (1) `Plan.gameFonts` 전체, (2) `Plan.extFonts` 전체, (3) `Plan.pool.known` 2개, (4) `Plan.pool.variants` 전체.
- 필드: `<tag><n>_name`, `_ret64`, `_ret12`, `_wA`, `_wB`, `_wZ`, `_getfont`, `_err`. `tag` ∈ `g`(game), `x`(ext), `k`(known), `v`(variant).
- 한 후보가 에러를 던져도 다음으로 진행. 후보 사이 `C_Timer.After(0)`로 프레임 분산. RESULT는 `status=pass`(실험 자체의 판정은 하지 않음), `n_true`, `n_false`, `n_err` 집계.

### 11.5 P06~P09 변경 (애드온)
- cue 직후 `W.Flush`, 그 뒤 `cueWaitSec`(기본 4초) 대기 후 읽는다(P07 C4는 이 대기 + 기존 5초).
- P09 REQ: REQ 프레임 직후 `W.Flush`. 타임아웃은 15초 유지. 3회 연속 타임아웃 시 중단은 유지.
- 상태 필드 추가: 각 프로브에 `pump_used=1`.

### 11.6 mock (A)
mock `C_Log`는 `--flush-bytes N`(기본 49152)만큼 쌓였을 때만 파일에 내려쓰는 **버퍼링 모델**을 지원한다(종료 시 flush). 시나리오 추가: `buffered`(pump 사용: 모든 프로브 DONE), `buffered_nopump`(pump 비활성: cue가 늦어 P06~P09가 실패하는 것이 정상임을 assert).

### 11.7 C 추가 산출물
`fontgen.make_variants(repo, plan)`: `pool/V01.ttf`..`V08.ttf`. 각 변형은 `SetFont=false` 원인에 대한 서로 다른 가설을 검증한다(가설을 README에 표로). 제안 후보: V01 기존 v2 폰트, V02 post 포맷 3, V03 upem 2048, V04 cmap 포맷 12 포함, V05 hinting 테이블(`fpgm/prep/cvt `) 추가, V06 name 테이블 확장 + OS/2 v4, V07 **게임 폰트를 `pyftsubset` 으로 48글리프로 줄이고 advance만 수정**(소스는 `<game>\Fonts\`에서 읽기만, 결과물은 `pool/`에만 쓰고 repo에 커밋하지 않는다), V08 같은 소스에서 서브셋 없이 `hmtx`의 A..p만 수정. 소스 게임 폰트가 없으면 V07/V08은 건너뛰고 `variants_skipped`에 사유를 기록. `assets.prepare_assets`는 `plan["pool"]["variants"]`가 있으면 이를 호출한다.

### 11.8 B 추가 산출물
- `prepare`: `Plan.pump`, `cueWaitSec`, `pool.variants`, `gameFonts`, `extFonts`를 Plan에 포함.
- watcher: `batches.jsonl` 기록, PUMP 프레임 카운터만 유지, 마커 프레임(`P10`)의 지연 기록.
- `collect`: P10 표(마커별 지연, 배치 경계, 누적 바이트, 버퍼 크기 추정), P11 표(후보별 ret64/ret12/폭), P06~P09 재판정.
