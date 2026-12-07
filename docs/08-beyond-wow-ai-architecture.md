# 08. wow-ai를 넘는 Lua ↔ 외부 준실시간 통신 아키텍처 조사

조사일: 2026-12-02. 대상: WoW Forever(`wowf`, 1.60.1.71139, Interface `16001`, koKR). `docs/07`의 후속이며 07에서 확립한 내용(채널 카탈로그, wow-ai 프로토콜)은 반복하지 않는다. **실험은 하나도 실행하지 않았다. 게임 폴더에는 아무것도 쓰지 않았고 클라이언트도 실행하지 않았다.** 모든 근거는 (a) 이 PC의 로그·캐시 파일을 읽은 것, (b) Blizzard UI 소스 미러 `forever` 브랜치, (c) 웹 문서다.

태그
- `[관찰]` 이 PC의 파일 또는 저장소 코드를 직접 읽어 확인.
- `[문서]` URL로 인용한 제3자 서술(이 PC에서 재현하지 않음).
- `[미검증]` 추정, 도출한 수치, 이 빌드에서 확인되지 않은 것. 지연·처리량 수치는 전부 측정이 아니라 도출이다.

주요 출처
- Blizzard UI 소스 미러 `forever` 브랜치, 커밋 `d9c22e3` "1.60.1 (71139)" — 이 PC 빌드와 같은 번호 `[관찰]`. https://github.com/Gethe/wow-ui-source/tree/forever (이하 "UI 소스", API 선언은 `Interface/AddOns/Blizzard_APIDocumentationGenerated/*.lua`)
- wow-ai `60165ca`, wow-forever-codex `85953db` (07과 같은 저장소의 최신 커밋)
- https://warcraft.wiki.gg

---

## 1. 요약 판정

**조건부로 존재한다. 다만 개선은 비대칭이다.** 게임→외부 방향은 화면 캡처를 없앨 수 있는 유력한 경로를 찾았다: `C_Log.LogMessage()`가 `Logs\General.log`에 `[N][Lua] <문자열>` 줄을 쓴다는 것을 이 PC의 로그와 UI 소스를 대조해 확인했다 `[관찰]`. 단 관찰된 줄은 전부 로그인·캐릭터 선택 화면의 Blizzard 코드가 쓴 것이고, 월드 진입 뒤 Lua가 쓴 줄은 이 PC 로그에 한 건도 없다. 남은 조건은 두 가지로, 애드온(비보안 코드)에서 호출해도 같은 동작인지와 로그가 줄 단위로 디스크에 내려가는지다. 둘 다 `[미검증]`이고 첫 실험 대상이다. 외부→게임 방향은 "파일 없이, 리로드 없이, 문서화된 경로로" 데이터를 밀어 넣는 구멍을 하나 찾았으나(길드 채팅 ↔ Discord 공식 연동) 봇 메시지가 중계되는지가 `[미검증]`이라 주 채널로 삼을 수 없다. 따라서 인바운드는 여전히 "처음 여는 파일은 디스크에서 읽힌다"는 비문서화 동작에 기대야 하고, 개선은 풀 크기(슬롯 200 → 글꼴 이름 65,535)와 신호 방식(전용 신호 파일 → 로그 ack + 이름 폴링) 쪽에서 나온다. 정리하면 "화면 캡처 제거"는 실험 1~2개로 확정 가능한 수준이고, "슬롯 소진 제거"는 제거가 아니라 **클라이언트 실행 1회당 6만 5천 회 수준으로 완화**이며, "리로드 0회"는 그 한도 안에서 성립한다. 두 조건 중 하나라도 실패하면 아웃바운드는 wow-ai의 픽셀 방식(또는 `Screenshot()`)으로 되돌아가고 우위는 인바운드 완화분만 남는다.

---

## 2. 후보 채널 표

지연·처리량은 `[미검증: 도출]`. "보호"는 UI 소스 API 선언의 `HasRestrictions` 등 표시 기준 `[관찰]`.

### 2.1 게임 → 외부

| # | 후보 | 근거 | 예상 지연·처리량 | 사용자 조작 | 보호 여부 | 정책 위험 | 검증 상태 |
|---|---|---|---|---|---|---|---|
| A1 | `C_Log.LogMessage(msg)` → `Logs\General.log` tail | 이 PC `General.log`에 `[N][Lua] From EnsureValidScreen` 등 6줄이 있고, UI 소스 `Blizzard_GlueParent/Mainline/GlueParent.lua:425-451`의 `C_Log.LogMessage(...)` 문자열과 일치 `[관찰]`. 줄 형식 `M/D HH:MM:SS.mmm  [N][Lua] 본문`, `[N]`/`[W]`는 `Enum.LogPriority`와 대응 `[관찰]`. 인게임 Lua 오류 처리기도 `C_Log.LogErrorMessage`를 호출하며 "tainted면 secret만 못 넘긴다"는 주석이 있음(`Blizzard_ScriptErrors.lua:74-83`) `[관찰]` → 비보안 실행에서도 호출 자체는 허용되는 설계로 읽힘 `[미검증]`. **월드 안에서 Lua가 남긴 `[Lua]` 줄은 관찰되지 않음**(월드 진입 후의 `[Lua]` 2줄은 종료 시 네이티브 `LimitedLuaResources` 줄) `[관찰]` | 플러시가 줄 단위면 수십 ms + tail 주기. 줄 길이 상한 미상. 줄당 200B × 수십 줄/프레임이면 수십 KB/s 이상 | 없음 | 제한 표시 없음. `SecretArguments = "AllowedWhenUntainted"`(secret 인자만 제한) | 낮음~중간 | **부분 확인**: 목적지 파일·형식은 `[관찰]`, 애드온 호출 가능 여부와 플러시 시점은 `[미검증]` |
| A2 | `ConsoleEcho(text)` → `General.log`의 `[Console]` 줄 | `General.log`에 `[N][Console] ...` 줄 다수 `[관찰]`. `ConsoleEcho`는 선언상 제한 없음 `[관찰]`. 콘솔 출력이 전부 로그로 가는지, 공개 빌드에서 동작하는지 `[미검증]` | A1과 같음 | 없음 | 표시 없음 | 낮음~중간 | 미검증 (A1의 예비) |
| A3 | `Screenshot()` → `Screenshots\` 감시 | 인자 없는 함수, 제한 표시 없음 `[관찰: ClientDocumentation.lua]`. 파일명 `WoWScrnShot_MMDDYY_HHMMSS`, `screenshotFormat`은 jpeg(기본)/png/tga `[문서: https://warcraft.wiki.gg/wiki/API_Screenshot]`. 이벤트 `SCREENSHOT_STARTED/SUCCEEDED/FAILED` 존재 `[관찰]` | 파일명이 초 단위라 **초당 1장 이하**로 도출. PNG 무손실 + 4px 셀 + 채널당 8단계면 1440p 한 장에 약 250KB | 없음(타이머 호출 가능 여부 `[미검증]`) | 표시 없음 | 낮음~중간 (게임 자체 기능이 쓴 파일을 읽음) | 미검증. 화면 전체를 덮어야 용량이 나오므로 깜빡임이 생기고 파일이 쌓여 디스크를 쓴다. 대용량 일괄 전송용 예비 |
| A4 | `LoggingChat(true)` + 자기 귓속말 → `WoWChatLog.txt` | `LoggingChat`은 슬래시 핸들러가 그냥 호출 `[관찰: SlashCommands.lua:847]`. 로그는 로그아웃 때까지 안 쓰인다는 보고가 있으나 2007년 글 `[문서: https://wowinterface.com/forums/showpost.php?p=9736&postcount=7]` | 버퍼링이면 채널 불가 | `/chatlog` 1회 | `SendChatMessage`는 `HasRestrictions` `[관찰]` | 중간 (서버 채팅을 데이터 버스로 사용) | 미검증, 우선순위 낮음 |
| A5 | `C_ChatInfo.SendAddonMessageLogged` | **단서가 틀렸다.** "Logged"는 신고 시 GM이 볼 수 있도록 서버 쪽에 남는다는 뜻이고 채팅 로그 파일과 무관 `[문서: https://warcraft.wiki.gg/wiki/API_C_ChatInfo.SendAddonMessageLogged]`. 귓속말 대상에 자기 자신을 쓰는 예제는 있음 `[문서]` | - | - | 인자 secret 불가 | - | **막힘**(외부 프로세스에 닿지 않음) |
| A6 | 계정 데이터 캐시(`edit-mode-cache-account.txt`, `macros-cache.txt`, `config-cache.wtf` 등) | 아래 2.3 표 | 로그아웃 시점 기록이 대부분 | - | - | - | **대부분 막힘** |
| A7 | `Errors\` 덤프 | 이 PC의 3건은 Blizzard UI 코드의 Lua 단언 실패(`ERROR #141 Script assertion failure`)이며 같은 프로세스에서 3초 사이에 3개가 생성됨 `[관찰]` → 세션 중 즉시 기록은 맞음. 그러나 Blizzard 코드에서 오류를 일부러 내야 하고 오류 보고 체계를 오염시킴 | - | - | - | 높음 | **배제**(남용) |
| A8 | `taintLog` CVar → `Logs\taint.log` (전역 변수 이름에 데이터) | "Global variable X tainted by Y" 형식 `[문서: wowinterface 포럼 다수, 오래된 글]`. 기록 시점 불명, 이 PC에는 파일 없음 `[관찰]` | 불명 | CVar 설정 | - | 중간 | 미검증, A1이 되면 불필요 |
| A9 | TTS(`C_VoiceChat.SpeakText`) 오디오를 외부가 캡처 | `SpeakText`는 `AllowedWhenTainted`, 인자 `voiceID,text,rate,volume,overlap` `[관찰]` | 수십 bps | 없음 | 없음 | 중간 | 미검증, 열등 |

### 2.2 외부 → 게임

| # | 후보 | 근거 | 예상 지연·처리량 | 사용자 조작 | 보호 여부 | 정책 위험 | 검증 상태 |
|---|---|---|---|---|---|---|---|
| B1 | 글꼴 이름 풀 + `SetFont`/`GetStringWidth` (wow-forever-codex 방식) | 파일명 65,535개, 한 프로세스에서 한 번 읽은 경로는 캐시, **클라이언트 완전 재시작 후 같은 이름 재사용 가능**(실행 후·첫 사용 전에 쓴 데이터도 전달됨) `[문서: wow-forever-codex docs/font-recycling.md, 빌드 69913]` | 패킷 512B, 측정은 프레임당 32회 제한 `[문서]` → 측정 1회가 1바이트이므로(`16 + byte_value` 폭 `[관찰: README:92]`) 60~144fps에서 약 2~4KB/s로 도출. 07에 적은 "쓰기 창 5~6초, 약 95B/s"는 클라이언트 제약이 아니라, 픽셀 스트립으로 다음 슬롯과 쓰기 가능 시간을 광고하는 그쪽 프로토콜의 여유 시간이다 `[관찰: README:74 "leaves a 750 ms margin, refuses writes with less than one second advertised"]`. 프레임당 32회 상한의 이유는 적혀 있지 않음 `[관찰: docs/architecture.md:47]` | 없음 | 없음 | 중간 | 69913에서 `[문서]`, 71139에서 `[미검증]` |
| B2 | LoD 슬롯 풀 (wow-ai 방식) | 07 2.2절 | 한 번에 수십 KB, 세션당 200회 | 소진 시 `/reload` | 없음 | 중간 (외부가 쓴 Lua 실행) | 07과 같음 |
| B3 | 실행 중 새로 만든 파일 이름 인식 | `C_UIFileAsset.IsKnownFile`/`IsLooseFile`/`GetFileID`가 "알려진 loose file"을 판별하며 "존재·열림 여부는 검증하지 않는다"고 선언 `[관찰: UIFileAssetAPIDocumentation.lua]` → 색인이 따로 있다는 뜻. 그 색인이 실행 중 갱신되는지는 어디에도 없음. wow-forever-codex도 "실행 중 생성 파일 발견"을 미확립으로 명시 `[문서]`. macOS에서 실행 후 만든 `.wav`가 인식됐다는 보고 1건 `[문서: wow-ai 이슈 #15]` | 인식되면 이름 풀이 무한 | 없음 | 없음 | 중간 | **미검증 (핵심 실험)** |
| B4 | 길드 채팅 ↔ Discord 공식 연동 | Discord 채널 메시지가 `CHAT_MSG_GUILD` 이벤트로 들어오고 `specialFlags="DISCORD"`, 18번째 인자 `discordInfo` `[문서: https://warcraft.wiki.gg/wiki/Discord_chat_events]`. Forever에서 2026-11-04부터 제공 `[문서: https://discord.com/blog/link-world-of-warcraft-with-discord]`. UI 소스에 `C_Discord.*`와 `GUILD_DISCORD` 채팅 유형, 이 PC `Utils\discord_partner_sdk.dll` 존재 `[관찰]` | 이벤트 푸시. 메시지 255자, 서버 왕복 1~2초로 도출 | 설정 1회(계정 연결, 길드 연결) | `C_Discord.*`는 `IsEnabled` 외 전부 `HasRestrictions` `[관찰]`. 수신 이벤트의 `text`는 `NeverSecret`이 아님 → 채팅 잠금 상태에서 secret일 수 있음 `[관찰: 선언]` | 중간~높음 (5절) | **부분**: 사람 계정 메시지 중계는 `[문서]`, **봇·웹훅 메시지 중계 여부는 문서에 없음** `[미검증]` |
| B5 | 마이크 입력 에너지 | `C_VoiceChat.BeginLocalCapture(listenToLocalUser)` + 이벤트 `VOICE_CHAT_AUDIO_CAPTURE_ENERGY(isSpeaking, energy)`. 설정 화면의 마이크 테스트가 이 경로 `[관찰: Blizzard_SettingsDefinitions_Shared/Audio.lua:26-91]`, 제한 표시 없음 | 이벤트 푸시, 수~수십 bps | 가상 오디오 장치 설치 | 없음 | 중간~높음 (합성된 입력을 클라이언트에 넣음) | 미검증. 신호용으로만 의미 |
| B6 | 음성 전사 `VOICE_CHAT_CHANNEL_MEMBER_STT_MESSAGE(memberID, channelID, message, language)` | 이벤트 선언 존재 `[관찰]`. 음성 채널 참여 + 전사 활성 필요, 서버 측 인식으로 추정 `[미검증]` | 초 단위, 손실 큼 | 음성 채널 참여 | `ActivateChannelTranscription` 제한 표시 없음 | 사람이 말하면 정상 기능. 합성 음성을 넣으면 B5와 같은 위험 | 미검증, 데이터 채널로 부적합 |
| B7 | 텍스처 픽셀 읽기 | **없다.** `SimpleTextureAPI`/`TextureUtils`에 픽셀을 돌려주는 함수 없음. `SimpleOffScreenFrame:TestPrintToFile`은 "Unavailable in public builds" `[관찰]` | - | - | - | - | **막힘**. 크기(`GetSize`)에 싣는 방법은 파일당 2~3바이트라 글꼴보다 열등 `[미검증]` |
| B8 | URL 텍스처 `C_Texture.SetURLTexture(texture, url)` + `URL_TEXTURE_REQUEST_RESULT` | 클라이언트가 URL에서 텍스처를 받는 기능이 있고 이 PC에 `Cache\URLTextures` 폴더 존재 `[관찰]`. 그러나 `HasRestrictions`, 사용처는 상점 UI뿐 `[관찰]` | - | - | 제한됨 | - | **막힘** |
| B9 | `LaunchURL`, `CopyToClipboard` | 둘 다 `HasRestrictions` `[관찰]` | - | - | 제한됨 | - | **막힘** (07과 같음) |
| B10 | 사용자 붙여넣기(Ctrl+V) | 일반 EditBox | 메시지당 조작 1회 | 매번 | 없음 | 낮음 | 가능. 준실시간 요구와 맞지 않아 수동 예비 |
| B11 | 다른 클라이언트/계정 경유 애드온 메시지, Battle.net 귓속말 | `CHAT_MSG_ADDON`, `BN_CHAT_MSG_ADDON` 이벤트 `[관찰]` | 서버 왕복 | - | - | 높음 (다중 클라이언트 자동화) | 정책 평가만, 채택 안 함 |

정책상 배제(구현·절차를 다루지 않음)
- 가상 게임패드로 `C_GamePad.GetDeviceRawState`에 값을 넣는 방법: 입력 합성에 해당(EULA 1.C.2).
- Windows 음성 엔진(SAPI)으로 TTS 텍스트를 가로채는 방법: Blizzard 프로세스 안에 외부 코드가 로드되는 구조라 DLL 로드에 해당.
- Discord 사용자 계정을 프로그램으로 조작해 B4에 글을 올리는 방법: Discord가 금지하는 사용자 계정 자동화에 해당 `[미검증: 약관 페이지가 403이라 본문 미확인]`.

### 2.3 "리로드 없이 디스크에 반영되는 파일이 있는가" `[관찰: 한 시점의 mtime·로그 대조]`

| 파일 | 관찰 | 해석 |
|---|---|---|
| `config-cache.wtf`, `tts-cache-account.txt`, `cache.md5` | mtime이 마지막 세션 종료 시각(종료 로그와 1초 이내) | 종료 시 기록이 있었다는 것만 확인. 종료 기록이 세션 중 기록을 덮어쓰므로 `SetCVar`가 세션 중 디스크에 반영되는지는 이 자료로 판별 불가 `[미검증]` → X9에서 함께 관측 |
| `macros-cache.txt`, `bindings-cache.wtf`, `chat-frontend-cache.txt` | mtime이 2주 전 | 내용이 바뀔 때만 기록. 세션 중 기록 여부는 알 수 없음 |
| `edit-mode-cache-account.txt` | `EditMode.log`의 "Account Edit Mode Data Saving" 기록과 mtime이 4ms 차이로 일치. 그 저장은 프로세스 재시작 없이 일어났고(앞뒤에 "Opened for Append" 없음) 직전 로드와 크기가 달랐음. 35개 세션 중 32개는 저장이 종료 시 1회뿐, 3개는 2회 | **세션 중 기록이 일어난 사례가 있다.** 원인이 편집 모드 저장인지 `/reload`인지는 구분 못 함 `[미검증]` |
| (위 두 로그의 내용) | 저장·로드 때 데이터 본문을 그대로 기록(레이아웃 이름 포함) | 레이아웃 이름에 데이터를 실으면 로그에 남지만, 서버 동기화 계정 데이터이고 사용자의 실제 레이아웃을 건드림 → 채널로 쓰지 않는다 |
| `General.log`, `gx.log`, `Client.log`, `Sound.log` 등 | 실행마다 새로 시작(첫 줄이 실행 시각). 세션 중간 시각의 줄이 있음(`gx.log`의 5분 주기 GPU 보고 등) | 플러시 시점은 닫힌 파일로는 판별 불가 → 실험 X0 |
| `EditMode.log`, `AccountData.log`, `Movie.log` | 실행을 넘어 이어 붙음("Opened for Append" 구분선, 2주 전 줄이 남아 있음) | 위와 같음 |
| `TTS`의 `tts-cache-account.txt` | 46바이트, 숫자 8줄 | TTS 설정값 캐시(속도·음량 등)로 보임. 텍스트 캐시가 아님 |

---

## 3. 의외의 구멍 상위 5개

1. **클라이언트 진단 로그에 Lua가 직접 쓴다 (`C_Log`)**. 애드온 샌드박스에는 파일 쓰기가 없다는 것이 통념인데, `C_Log.LogMessage/LogWarningMessage/LogErrorMessage/LogMessageWithPriority`는 문자열을 `Logs\General.log`에 그대로 내보낸다 `[관찰]`. Blizzard 자신의 디버그용이라 위키에도 출력 위치 설명이 없다. 막힐 수 있는 지점: (a) 공개 빌드에서 비보안 호출을 조용히 버릴 가능성, (b) 로그 버퍼링, (c) 줄 길이·속도 제한. 셋 다 `[미검증]`.
2. **길드 채팅 ↔ Discord 공식 연동이 양방향 이벤트 채널이 된다**. 게임이 외부 네트워크 서비스의 텍스트를 `CHAT_MSG_GUILD` 이벤트로 애드온에 밀어 주는, 파일도 화면도 쓰지 않는 유일한 경로다 `[문서]`. 막힌 지점: 봇·웹훅 메시지가 게임으로 중계된다는 문서가 없고, 게임→Discord 방향도 계정을 연결한 플레이어의 메시지만 Discord에 표시되며 `[문서: https://news.blizzard.com/en-us/article/24296228]`, 길드와 Discord 서버가 필요하고, 255자 채팅을 데이터 버스로 쓰는 것 자체가 정책 위험이다.
3. **글꼴 이름 풀은 "소진"을 사실상 없앤다**. 슬롯은 세션당 200개지만 글꼴 이름은 65,535개이고 재시작으로 회수된다 `[문서: 69913]`. 요청이 대기 중일 때만 1초에 한 번 읽어도 클라이언트 실행 1회당 18시간 분량이다 `[미검증: 도출]`. 외부가 쓴 Lua를 실행하지 않는다는 점도 다르다. 막힐 수 있는 지점: 71139에서 캐시 규칙이 바뀌었을 가능성, 그리고 Forever 고유의 Lua 자원 한도다. 이 PC `General.log`에 `LimitedLuaResources: Addon capacity for Font changed to 300`과 `Enabled = false`가 찍혀 있다 `[관찰]`. 한도가 켜질 경우 같은 Font 객체에 새 경로를 `SetFont`하는 것이 계수되는지는 `[미검증]`(X4·X5에서 측정).
4. **`C_UIFileAsset`이 loose file 색인의 존재를 드러낸다**. "알려진 loose file"이라는 개념이 API로 노출돼 있고 존재 여부는 검증하지 않는다고 적혀 있다 `[관찰]`. 색인이 실행 중 갱신된다면 실행 후 만든 이름을 바로 읽을 수 있어 풀 자체가 필요 없어진다. 갱신되지 않는다면(현재 두 저장소의 경험칙) 이 구멍은 막힌 것이다. `[미검증]`
5. **세션 중에 디스크로 내려가는 계정 캐시가 있다**. `edit-mode-cache-account.txt`는 프로세스가 살아 있는 동안 기록된 사례가 있고, 그 저장 내용이 `EditMode.log`에 본문째 남는다(2.3절) `[관찰]`. "WTF 캐시는 로그아웃/리로드 때 쓰인다"는 07의 추정(O11)을 좁혀 준다. 막힌 지점: 원인이 편집 모드 저장인지 `/reload`인지 모르고, 서버 동기화 계정 데이터라 사용자의 실제 레이아웃을 건드리며, 애드온이 `C_EditMode.SaveLayouts`를 부를 때의 부작용도 `[미검증]`이다. 채널로 쓰지 않고 A1이 막혔을 때의 단서로만 남긴다.

그 밖에 기록만 해 두는 것: 마이크 테스트 이벤트(B5)는 파일 없는 신호선이 될 수 있으나 합성 입력에 가까워 채택하지 않는다.

틀린 것으로 확인된 단서: `SendAddonMessageLogged`(서버 로그), 텍스처 픽셀 읽기(API 없음), `LaunchURL`·`SetURLTexture`·`CopyToClipboard`(제한됨). 근거를 찾지 못한 단서: 실행 중 새 애드온 폴더 인식(07 I9 유지), `SetCVar`의 세션 중 디스크 반영(`[미검증]`).

---

## 4. 추천 아키텍처

측정(8·9절) 뒤 채택한 구조는 9절 "의미"와 `docs/11` 이다. 아래 4.1 의 글꼴 풀은 이 빌드에서 쓸 수 없어(9절) 외부→게임은 LoD 슬롯으로 대체됐다.

### 4.1 1안: 로그 꼬리 + 글꼴 풀 ("LogTail 브리지")

구성요소
- dev 애드온 `WowfLink`(가칭): `Out.lua`(C_Log 프레이밍), `In.lua`(글꼴 읽기·복호), `Core.lua`(시퀀스·재전송·API). SavedVariables는 세션 간 카운터 보존용으로만 쓴다.
- 글꼴 풀: 애드온 폴더 안 `pool\NNNNN.ttf` 65,535개. 하드링크로 초기 용량 수 MB `[문서: wow-forever-codex 2.81MB]`. 게임 실행 전에 존재해야 한다(B3가 확인되면 불필요).
- 외부 브리지(레포 `tools/`): `Logs\General.log` 읽기 전용 tail, 글꼴 파일 원자적 교체, 요청 처리기.

데이터 흐름
```
[애드온]                                  [디스크]                         [브리지]
요청 생성 → C_Log.LogMessage(프레임) ──▶ Logs\General.log ──(tail)──▶ 디코드·중복 제거
                                                                        │ 처리(LLM 등)
In 폴링(대기 중일 때만 1초 주기)        pool\<n>.ttf ◀──(원자적 교체)── 응답 패킷 기록
SetFont(pool\<n>.ttf) → 글리프 폭 측정
 ├ 유효 패킷: 복호 → C_Log로 ACK ─────▶ General.log ───────────────▶ ack 확인, 다음 조각
 └ 자리표시자: 이름 n 소모, n+1로 진행 → C_Log로 "NEXT n+1" ────────▶ 다음에 쓸 이름 갱신
```

프로토콜
- 아웃바운드 프레임(로그 한 줄): `~WFL1 <sid> <seq> <kind> <i>/<n> <crc32> <payload>`. `sid`는 애드온 로드 때 만드는 무작위 토큰, `seq`는 단조 증가. 본문은 줄바꿈·제어문자만 이스케이프한 UTF-8(로그가 UTF-8임은 `AccountData.log`의 한글로 확인 `[관찰]`, C_Log 경유 한글 통과는 `[미검증]`이므로 실패 시 base64url). 한 줄 페이로드는 실험으로 상한을 찾기 전까지 200바이트로 제한하고 긴 메시지는 `i/n`으로 나눈다.
- 순서·중복: 로그는 추가 전용이고 클라이언트가 ms 타임스탬프를 붙이므로 순서는 파일 순서로 보장된다. 브리지는 `(sid, seq)`로 중복을 버린다. 새 `sid`는 리로드/재접속으로 해석한다.
- 아웃바운드 ack와 재전송: 브리지가 인바운드 패킷 헤더에 `ackOut`(연속으로 받은 최대 seq)을 싣는다. 애드온은 최근 N개 프레임을 링 버퍼에 두고 `ackOut`이 일정 시간 오르지 않으면 다시 로그에 쓴다. 로그 파일은 유실이 거의 없으므로 재전송은 브리지 재시작 대비용이다.
- 인바운드 패킷(글꼴 1개): `magic, sid, inSeq, ackOut, flags(more/final), len, payload, adler32`. 내용은 큐가 아니라 "미확인 조각의 최신 상태"로 구성해 순서 문제를 줄인다(wow-ai의 스냅숏 방식 계승).
- 쓰기 창 없음: wow-forever-codex는 슬롯마다 5~6초의 쓰기 창을 광고하지만, 여기서는 로그가 즉시 닿는다고 가정하므로 창을 두지 않고 원자적 교체(임시 파일 → rename)와 아래 `NEXT` 규칙으로 경합을 처리한다. 이 가정은 X0·X1에 달려 있다.
- 이름 진행: 애드온이 다음에 읽을 이름 번호를 `NEXT n`으로 알린다. 브리지는 항상 그 번호에만 쓴다. 애드온이 자리표시자를 읽었으면 그 이름은 소모된 것으로 보고 `n+1`을 알린다. 브리지가 `NEXT`를 보기 전에 쓴 패킷은 다음 이름에 다시 쓴다.
- 인바운드 ack: 복호에 성공하면 `ACK inSeq`를 로그에 쓴다. wow-ai의 `ack/*.wav`, `sig/*.wav`, `act/*`, `presence/*` 파일군이 전부 필요 없어진다.
- 오류 처리: CRC/Adler 불일치는 버리고 다음 이름에서 재수신. 연속 실패 3회면 폴링 간격을 늘리고 사용자에게 표시. 풀 잔량이 10% 아래면 경고, 0이면 "클라이언트 재시작 필요"를 표시한다(리로드로는 회수되지 않는다고 가정 `[문서]`).
- 스트리밍: 아웃바운드는 줄 단위라 자유롭다. 인바운드는 조각마다 이름 1개와 측정 시간이 들므로 0.5~1초 단위 조각으로 도출된다. 토큰 단위 스트리밍은 여전히 안 된다.
- 왕복 전송 오버헤드(도출): 로그 플러시 + tail(수십 ms로 가정) + 폴링 대기 평균 0.5초 + 측정 0.25초 ≈ 0.3~1.5초. 플러시가 버퍼링이면 이 수치는 성립하지 않는다.

wow-ai 대비

| 항목 | wow-ai (07 2절) | 1안 |
|---|---|---|
| 게임→외부 | 화면 픽셀 + 캡처, 창 모드 필수, 가림·HDR·스케일에 취약 | 로그 파일 tail. 창 모드·가림·최소화와 무관 `[미검증: A1 조건]` |
| 게임→외부 용량 | 메시지 3.2KB, ack까지 스트립 유지 | 줄 단위 연속 스트림, 메시지 크기 제한은 조각 수뿐 |
| 무결성 | Fletcher-16, 오류정정 없음 | 파일이라 비트 오류가 없음. CRC32는 잘림 감지용 |
| 외부→게임 풀 | LoD 슬롯 200/UI 세션, 매번 200개 파일에 기록 | 글꼴 이름 65,535/클라이언트 실행, 한 번에 파일 1개 기록 |
| 외부→게임 용량 | 한 번에 수십 KB | 패킷 512B, 2~4KB/s `[문서·도출]` → **대용량 응답은 wow-ai가 빠르다** |
| 신호 | `.wav` 신호 파일군(macOS에서 깨짐) | 신호 파일 없음. 로그 ack + 이름 폴링 |
| 리로드 | 슬롯 소진 시 필요 | 없음. 풀 소진 시 재시작(도출상 18시간 대기분) |
| 외부 Lua 실행 | 있음(슬롯 `Inbox.lua`) | 없음 |
| 화면 점유 | 좌상단 800×192px | 없음(글꼴 측정용 FontString은 숨김) |
| 빌드 취약도 | 파일 캐시 규칙 + 사운드 반환값 | 파일 캐시 규칙 + `C_Log` 동작. 의존 항목 수는 비슷하나 둘 다 미검증 |
| 정책 | 화면 판독 동반 프로그램 | 화면 판독 없음. 진단 로그를 본래 용도 밖으로 사용 |

단점: 인바운드가 느리다. 진단 로그에 데이터가 쌓인다(세션마다 새로 시작되지만 속도 제한 필요, 오류 보고에 로그가 첨부될 가능성 `[미검증]` → 민감한 내용은 싣지 않는다). 풀 설치에 게임 폴더 쓰기가 필요하다.

### 4.2 대안 A: 대용량 인바운드 혼합
1안에 wow-ai식 LoD 슬롯(소수, 예: 32개)을 더해 수 KB를 넘는 응답만 슬롯으로 보낸다. 신호는 글꼴 패킷의 `flags`로 "슬롯 k를 열어라"를 전달하므로 슬롯을 폴링으로 낭비하지 않는다. 대가로 외부가 쓴 Lua 실행과 세션당 한도가 돌아온다.

### 4.3 대안 B: Discord 길드 중계 (조건부, 채택 보류)
게임→외부는 `SendChatMessage(text, "GUILD")`, 외부→게임은 Discord 채널 메시지 → `CHAT_MSG_GUILD`. 파일·화면·풀이 전혀 없는 이벤트 구동 채널이다. 전제: 본인 전용 길드와 Discord 서버, 공식 봇의 메시지가 게임으로 중계됨 `[미검증]`. 봇 메시지가 중계되지 않으면 외부→게임은 사람이 Discord에 직접 쓸 때만 동작하므로 자동 채널이 아니다. 용도는 1안의 "응답 준비됨" 깨우기 신호 정도로 한정하는 것이 현실적이다(폴링 지연 0.5초를 이벤트로 대체).

### 4.4 아웃바운드 실패 시 폴백
A1·A2가 막히면 게임→외부는 `Screenshot()`(A3, 초당 1장, 깜빡임) 또는 wow-ai의 픽셀 스트립으로 돌아간다. 이 경우 1안의 우위는 인바운드 풀 크기와 Lua 비실행뿐이다.

---

## 5. 정책 평가

판단을 확정하지 않는다. Blizzard가 아래 방식 중 어느 것도 승인했다는 문서를 찾지 못했고, 금지했다는 문서도 찾지 못했다(07 4절과 같은 상태).

근거 문서
- Blizzard EULA 1.C.2(Cheating), 1.C.6(Data Mining): https://www.blizzard.com/en-us/legal/fba4d00f-c7e4-4883-b8b9-1b4500a402ea/blizzard-end-user-license-agreement `[문서: 07에서 조항 요지만 확인]`
- UI Add-On Development Policy: https://us.forums.blizzard.com/en/wow/t/ui-add-on-development-policy/24534 `[문서]`
- 서드파티 소프트웨어 금지 공지(2025-08-05): https://us.forums.blizzard.com/en/wow/t/prohibitions-on-third-party-software/2142972 `[문서]`
- Discord 연동 안내: https://news.blizzard.com/en-us/article/24296228 , https://discord.com/blog/link-world-of-warcraft-with-discord `[문서]`
- 한국 서비스 약관은 확인하지 않았다 `[미검증]`.

| 요소 | 위험 | 이유와 불확실성 |
|---|---|---|
| 로그 파일 tail (A1) | 낮음~중간 | 게임이 스스로 쓴 파일을 읽을 뿐이고 프로세스·메모리·입력에 닿지 않는다. 전투 로그 업로더와 같은 부류. 다만 EULA 1.C.2의 "승인되지 않은 소프트웨어" 문구는 넓고, `C_Log`는 Blizzard 내부 진단용이라 대량 사용이 의도된 용도가 아니다. 진단 로그가 오류 보고에 첨부되면 Blizzard가 그 내용을 보게 된다 `[미검증]` |
| 글꼴/슬롯 파일 교체 (B1, B2) | 중간 | 애드온 폴더의 자기 파일만 바꾸지만 실행 중 쓰기이고 비문서화 캐시 동작에 기댄다. 외부 앱이 애드온 데이터 파일을 갱신하는 관행은 있으나 실행 중 반영을 노리는 것은 다르다 |
| `Screenshot()` 판독 (A3) | 낮음~중간 | 게임 기능이 만든 파일. 화면 내용을 기계가 읽는다는 점은 픽셀 캡처와 같다 |
| 화면 픽셀 캡처 (wow-ai) | 중간 | 07 4절. 화면 판독 동반 프로그램은 자동화 봇과 구조 절반이 같다 |
| 길드 채팅을 데이터 버스로 (B4) | 중간~높음 | 채팅은 서버에 기록되고 필터·신고 대상이다. 인코딩된 문자열을 반복 전송하면 스팸으로 보일 수 있다. Discord 쪽 약관(봇은 공식 API만, 사용자 계정 자동화 금지)이 별도로 적용된다. 데이터가 제3자(Discord)를 거친다 |
| 가상 마이크 신호 (B5), 합성 음성 전사 (B6) | 중간~높음 | 키·마우스는 아니지만 합성된 입력을 클라이언트에 넣는다. 입력 합성 금지의 취지에 가깝다 |
| 다중 클라이언트 중계 (B11) | 높음 | 다중 클라이언트 자동화 |

공통 경계선(07과 같음): 전투 판단·자동화에 쓰지 않는다, 외부에서 게임으로 조작 입력을 넣지 않는다, 프로세스·메모리를 건드리지 않는다, 다른 플레이어에게 보이는 채팅을 남용하지 않는다. 그래도 위험이 0은 아니다.

---

## 7. 열린 질문
- Discord 연동이 봇·웹훅 메시지를 게임으로 중계하는가(B4).
- 진단 로그가 오류 보고에 첨부되는가(실리는 데이터의 민감도 기준).

---

## 8. PoC 1차 측정 (2026-12-02, 빌드 71139, 실행 `20261202-1`)

원자료(`data/poc/20261202-1/`)는 저장소에 없다. 아래는 실제 실행에서 **측정된** 항목만 이 문서의 이전 태그를 갱신한 것이다. 한 번의 실행이므로 재현성은 확인하지 않았다.

| 항목 | 이전 | 측정 결과 |
|---|---|---|
| A1 `C_Log.LogMessage`를 애드온(비보안)에서 호출 | `[미검증]` | **동작** `[측정]`. 이벤트 핸들러, `C_Timer.After`, `C_Timer.NewTicker` 세 컨텍스트에서 4개 함수(`LogMessage`, `LogWarningMessage`, `LogErrorMessage`, `LogMessageWithPriority`) 모두 pcall 성공, 프레임 673개 전부 `General.log`에 `[N][Lua]`(`[W]`, `[E]`는 각 함수별 우선순위)로 기록. 유실 0 |
| A1 한글/제어문자 | `[미검증]` | UTF-8 한글 그대로 통과, `%`/`;`/`=`/`\|` 이스케이프 round-trip 정상 `[측정]` |
| A1 줄 길이 | `[미검증]` | 64~2048바이트 온전. 4096바이트 줄은 4089바이트에서 잘리고 END 미도착 `[측정]` (상한은 4096 근처, 접두 포함 여부는 미구분) |
| A1 처리량 | `[미검증]` | 한 프레임에 500줄(128B)을 쓰는 데 44.9ms, 유실·잘림 0 `[측정]` |
| A1 **플러시 시점** | `[미검증]` | **버퍼링된다** `[측정]`. 파일 증가는 4번뿐: 19:34:24.7(57프레임), 19:34:25.2(312), 19:35:29.3(299), 19:40:02.9(5, 종료 시). 줄 타임스탬프는 쓴 시각이라 도착 지연 p50 1.5초, p95 64초, 최대 258초. `[W]`, `[E]`도 즉시 내려오지 않음 |
| 플러시 규칙 | - | 가설 `[미검증]`: 약 48KiB 버퍼가 차면 내려쓰고 종료 시 마저 쓴다(두 번째·세 번째 증가분이 각 49,233바이트로 49,152에 근접, 312/299프레임). 시간 기준 플러시는 관찰되지 않음 |
| A2 `ConsoleEcho` | `[미검증]` | pcall 3/3 성공, `P02TOKEN-1..3`이 `General.log`에서 관측 `[측정]` |
| A3 `Screenshot()` | `[미검증]` | **동작** `[측정]`. 호출 4회, 이벤트 `SCREENSHOT_STARTED` 4, `SUCCEEDED` 4, 호출 약 205ms 뒤 성공. 파일은 JPEG 약 744KB, 이름 `WoWScrnShot_MMDDYY_HHMMSS`, **같은 초에 2번 호출하면 파일이 1개**(3개 생성) |
| A4 `LoggingChat` | `[미검증]` | 호출·복원은 성공(`was=0`, `set_ok=1`, `restored=1`)했으나 `Logs\WoWChatLog.txt`가 **생성되지 않았다** `[측정]`. 로컬 `AddMessage`는 로그 대상이 아닌 것으로 보이며, 실제 채팅 메시지가 있어야 하는지는 `[미검증]` |
| P00 API 존재 | - | `io`, `os` 없음. `loadstring`, `C_Log.*`, `ConsoleEcho`, `Screenshot`, `LoggingChat/Combat`, `C_UIFileAsset.*`, `C_AddOns.*`, `C_Discord`, `C_VoiceChat.SpeakText`, `debugprofilestop` 모두 존재 `[측정]` |
| B3 `C_UIFileAsset` | `[미검증]` | 시작 전부터 있던 파일: `IsKnownFile=1`, `IsLooseFile=1`, fileID `-1221`. 없던 파일: `0`, `0`, `nil` `[측정]`. **실행 중 생성한 파일의 인식 여부는 측정 실패** (아래) |
| `SetFont` 없는 파일 | `[미검증]` | `false`가 아니라 **Lua 오류**(`Invalid font asset (...): file not found`) `[측정]` |
| B1 글꼴 풀 디코드 | `[미검증]` | **측정 실패**. 시작 전부터 있던 정상 TTF(`K0001`, `Q0001` 등)에서도 `SetFont`가 `false`를 돌려주어 폭을 읽지 못함 `[측정]`. 생성 TTF가 거부됐는지, 반환값 의미가 다른지 구분하지 못함 |
| B2 LoD 슬롯 | `[미검증]` | **측정 실패**. `LoadAddOn` 성공(8개 슬롯 6.3~7.5ms) 했지만 cue가 늦게 도착해 `Data.lua`가 갱신되기 전에 읽음(`s1_seq=0`). 이미 로드된 슬롯에 재로드는 `s3_second_load_ms=0.033`, 값 변화 없음 `[측정]` |
| X6 왕복 | `[미검증]` | **측정 실패**. 로그 플러시 지연(수십 초) 때문에 REQ가 늦게 처리돼 20개 중 3개 요청 후 연속 타임아웃으로 중단 |

### 판정이 바뀐 것
- **게임→외부 채널은 존재한다.** 단, 줄 단위 준실시간이 아니라 플러시 버퍼 크기에 묶인 **배치 채널**이다. 이 형태로는 양방향 왕복 지연이 수십 초이며, 1안(LogTail 브리지)의 "0.3~1.5초" 도출값은 **성립하지 않았다.**
- 같은 관측에서 cue가 늦게 도착한 탓에 **외부→게임 쪽(B1, B2, B3)은 아직 판정할 수 없다.** 실패 원인이 채널이 아니라 타이밍이다.
- 풀 폰트가 `SetFont=false`인 문제는 별도 조사가 필요하다(다음 실험).

---

## 9. PoC 2차 측정 (2026-12-02, 빌드 71139, 실행 `20261202-2`)

원자료(`data/poc/20261202-2/`)는 저장소에 없다. 1차의 판정 불가 항목을 pump(플러시 유도)로 다시 측정했다. 단일 실행이다.

### 확정된 것
| 항목 | 결과 |
|---|---|
| 로그 버퍼 크기 | **약 50KB** `[측정]`. 8KiB 이상 읽기 배치 19개의 중앙값 51,230바이트. 줄 타임스탬프 대신 배치 경계로 확인(51,322 / 51,206 / 51,206 / 51,206) |
| pump 효과 | **유효** `[측정]`. 마커 뒤 56KB, 64KB pump는 도착 지연 16.5ms, 19.7ms. 48KB는 25.1ms. 0KB(pump 없음)는 6.0초, 4KB는 3.0초 |
| 최소 pump | 8KB, 32KB도 23ms, 9.8ms에 도착했으나 **버퍼 잔량이 우연히 작았던 경우**다. 보장하려면 버퍼 크기(약 50KB) 이상을 써야 한다 `[측정으로부터 추정]` |
| 전체 프레임 지연 | p50 0.54초(1차 1.5초). 마커·cue·REQ는 대부분 수십 ms. 이전 프레임이 배치에 걸린 경우(P01 등)는 수 초 |
| cue 처리 | cue 도착 후 처리기 지연 약 22~66ms, cue 최대 도착 지연 1.0초 `[측정]` |
| **LoD 슬롯 신규 로드** (P08) | **`s1_fresh=1`** `[측정]`. 시작 전에 있던 슬롯 폴더의 `Data.lua`를 게임 실행 중에 백엔드가 다시 쓰고(`seq=0x0801`, `run=20261202-2`), 애드온이 그 뒤 처음 `C_AddOns.LoadAddOn`한 것이 **새 내용**으로 로드됨. 로드 6.2~13.8ms |
| 이미 로드된 슬롯 | 다시 `LoadAddOn`해도 내용이 바뀌지 않음(`s3_second_changed=0`) `[측정]`. **슬롯 하나는 세션당 1회용** |
| 슬롯 등록 | `GetAddOnInfo`: `loadable=false`, `reason=DEMAND_LOADED`(이름 그대로 요청 시 로드) `[측정]` |

### 막힌 것
| 항목 | 결과 |
|---|---|
| **글꼴 풀 채널** (B1) | **폐기** `[측정]`. 우리가 만든 폰트 10개(`K0001`, `K0002`, `V01~V08`)가 모두 `SetFont=false`. V05(이미 변환된 갓존슨 `font10.ttf`와 바이트가 같은 복사본)도 false. 반면 게임 폰트 5개와 갓존슨 `font03`은 true |
| `SetFont` 재시도 | 1/3/10초 뒤에도 풀린 것 없음(`retry_ok=0`) `[측정]`. 비동기 변환이 아니다 |
| 실행 중 생성한 파일 인식 (B3) | **불가** `[측정]`. cue 정시(약 0.5초 뒤) 파일이 만들어졌는데 4초 뒤에도 `SetFont`가 "file not found", `IsKnownFile=0`, fileID `nil`. 시작 전에 있던 파일은 `IsKnownFile=1`, fileID `-1223` |
| 왕복 RTT (P09) | 폰트 채널이 막혀 측정 불가 `[측정]`(`n_ok 0/20`) |
| `LoggingChat` | `WoWChatLog.txt`가 생성되지만(83바이트) 로컬 `AddMessage` 토큰은 기록되지 않음 `[측정]` |

### 의미
- **게임→외부**: `C_Log` + 50KB 이상 pump로 약 20ms에 도착 `[측정]`. 비용은 질의당 약 55KB 로그 기록.
- **외부→게임**: 시작 전에 만들어 둔 **LoD 슬롯 폴더의 `Data.lua`를 실행 중 갱신**하고 애드온이 `LoadAddOn`으로 읽는다 `[측정]`. 슬롯은 1회용이라 풀이 필요하고, 슬롯 폴더 추가는 클라이언트 재시작을 요구한다.
- 폰트 채널(B1)과 파일 신규 생성(B3)은 이 빌드에서 쓸 수 없다.
- 이로써 wow-ai와의 구조 차이는 "화면 캡처 대신 로그, 신호 파일 대신 pump" 두 가지이고, 인바운드는 wow-ai와 같은 LoD 슬롯 방식으로 수렴했다.
