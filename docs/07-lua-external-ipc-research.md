# 07. Lua 애드온 ↔ 외부 프로세스 통신(IPC) 조사

조사일: 2026-12-02. 대상: WoW Forever(`wowf`, 1.60.1.x, Interface `16001`, koKR). 이 문서는 조사 시점의 자료 정리이며, 이 PC 빌드에서 측정한 값은 `docs/08` 8·9절에 있다.

태그 규칙
- `[관찰]` 이 PC의 파일, 또는 참고 저장소의 코드·문서를 직접 읽어 확인한 것(코드 상수, API 문서 선언 등).
- `[문서]` URL로 인용한 제3자 보고. 참고 저장소가 "라이브 클라이언트에서 이렇게 동작했다"고 적은 내용은 모두 여기에 속한다(우리 PC에서 재현하지 않음).
- `[미검증]` 추정, 계산으로 도출한 수치, 이 클라이언트 빌드에서 확인되지 않은 것.

빌드 주의 `[관찰]`: 이 PC의 `.build.info`와 `Logs\Sound.log`는 현재 `1.60.1.71139`를 가리킨다. 참고 저장소들의 라이브 검증 빌드는 `69913`, `69977`이다. 따라서 아래의 "파일 최초 로드 시 디스크에서 읽음", "사운드 파일 신호", "글꼴 메트릭" 같은 캐시 동작은 전부 **그 빌드에 대한 `[문서]`이고 이 PC 빌드에 대해서는 `[미검증]`** 이다.

참고 자료
- wow-ai: https://github.com/chelinho139/wow-ai (MIT, v0.5.0)
- wow-forever-codex: https://github.com/0xinuarashi/wow-forever-codex (v0.4.7, wow-ai `docs/ARCHITECTURE.md`가 캐시 규칙의 출처로 인용)
- wow-agent: https://github.com/Oighty/wow-agent (SavedVariables + `/reload` 방식, Forever 미지원)
- Blizzard UI 소스 미러 `forever` 브랜치: https://github.com/Gethe/wow-ui-source/tree/forever (`Interface/AddOns/Blizzard_APIDocumentationGenerated/*.lua`)
- API 위키: https://warcraft.wiki.gg

---

## 0. 결론

**판정: 조건부로 넘을 수 있다.** 진짜 IPC(소켓, 파이프, 런타임 파일 I/O)는 없고 만들 수도 없다. 대신 문서화된 애드온 API의 부수 효과를 조합한 **우회 채널**로 요청/응답 RPC 의미론을 흉내 낼 수 있고, 실제로 Forever 클라이언트에서 동작하는 구현이 둘 있다 `[문서]`.

- 리로드를 허용하면(사용자 키 입력 1회) 채널은 단순하고 대용량이며 공식 동작에 가깝다: `SavedVariables`(게임→외부) + 애드온 Lua 파일 재생성(외부→게임) `[문서: 위키·wow-ai, 이 PC 빌드에서는 미검증]`.
- 리로드 없이 하려면 화면 픽셀(게임→외부)과 "처음 쓰는 기존 파일은 디스크에서 새로 읽힌다"는 **문서화되지 않은 캐시 동작**(외부→게임)에 의존해야 한다 `[문서]`. 자원이 유한하고(UI 세션당 슬롯 200개 등), 창 모드가 필요하며, 빌드가 바뀌면 깨질 수 있다 `[미검증: 추론]`.
- 왕복 지연은 리로드 방식이 "리로드 2회", 무리로드 방식이 전송 오버헤드 기준 대략 0.3~2.5초로 계산된다 `[미검증: 코드 상수에서 도출, 측정값 없음]`.
- 정책상 회색 지대다. 메모리 접근·입력 합성·코드 주입이 없다는 점에서 명백한 금지 항목과는 다르지만, EULA 문구는 "승인되지 않은 소프트웨어 일체"를 포괄할 만큼 넓다(4절).

---

## 1. 채널 카탈로그

표기: 대역폭과 지연은 별도 표시가 없으면 `[미검증: 도출값]`. "보호"는 API에 hardware event / secure 전용 / 전투 제한이 걸려 있는지.

### 1.1 게임 → 외부

| # | 채널 | 분류 | 대역폭 | 지연 | 신뢰성 | 전투 중 | 사용자 행동 | 보호 여부 | 근거 / 확인 방법 |
|---|---|---|---|---|---|---|---|---|---|
| O1 | `SavedVariables` + `/reload`(또는 로그아웃) | 가능 | MB 단위 (이 PC 계정 SV 4.97MB `[관찰]`) | 리로드 1회(수 초~수십 초) | 높음. 단 베타에서 SV 초기화 보고(3.5절) | 리로드는 비전투에서만 하는 것이 관례 `[관찰: 갓존슨 ReloadUI 호출 4곳 전부와 wow-ai가 InCombatLockdown 확인]` | 리로드마다 키/클릭 1회 | `C_UI.Reload`는 `#hwevent` `[문서]` | https://warcraft.wiki.gg/wiki/API:C_UI.Reload |
| O2 | 화면 픽셀 스트립 + 외부 화면 캡처 | 가능 `[문서: 69913/69977]` | wow-ai 프레임당 3.2KB `[관찰: Codec.lua]`, wow-forever-codex 프레임당 40바이트 페이로드 `[문서: README]` | 캡처 주기 250ms `[관찰: capture.ps1 IntervalMs]` | 체크섬 검출 + 재전송. 창 가림·전체화면에 취약 | 일반 프레임의 `SetColorTexture`는 보호 대상이 아님 `[미검증: 전투 중 실측 없음]` | 없음 | 없음 | wow-ai `docs/ARCHITECTURE.md` |
| O3 | `Screenshot()` + Screenshots 폴더 감시 (**신규 후보**) | 미검증 | 무손실(TGA/PNG)이면 화면 전체를 데이터로 쓸 수 있어 한 장에 수백 KB 이상 | 파일 기록 시간(수백 ms 추정) | 무손실이라 감마 영향 없음. JPEG은 값이 깨짐 `[문서]` | 미검증 | 타이머에서 호출 가능한지 미검증(보고된 성공 사례는 슬래시 핸들러 = 키 입력 경로) | 위키에 보호 태그 없음 `[문서]` | wow-ai PR #12(닫힘, 미병합): macOS Forever에서 애드온 코드로 호출 성공 보고 https://github.com/chelinho139/wow-ai/issues/12 , https://warcraft.wiki.gg/wiki/API:Screenshot . 이 PC에는 `Screenshots` 폴더가 아직 없음 `[관찰]` |
| O4 | `/chatlog` = `LoggingChat()` → `Logs\WoWChatLog.txt` tail | 미검증 | 실제 채팅 메시지 단위(255자). 애드온이 임의 텍스트를 로그에 넣으려면 자기 자신에게 귓속말 등 서버 왕복이 필요 | 버퍼링/플러시 시점 불명 | 불명 | 불명 | `/chatlog` 1회 또는 애드온이 `LoggingChat(true)` 호출 | 보호 표시 없음 `[관찰: forever SlashCommands.lua가 직접 호출]` | https://warcraft.wiki.gg/wiki/API:LoggingChat (Forever 1.60.1 목록에 있음). 이 PC `Logs\`에 `WoWChatLog*` 없음 `[관찰]`. `print()`/`AddMessage` 로컬 출력이 로그에 남는지 `[미검증]` |
| O5 | `/combatlog` = `LoggingCombat()` → `Logs\WoWCombatLog*.txt` tail | 미검증 | 전투 이벤트만. 애드온이 임의 데이터를 넣을 수 없음 | 준실시간으로 알려짐 `[미검증]` | 높음(읽기 전용 관측용) | 전투 데이터 자체가 대상 | `/combatlog` 1회 | 12.0 계열에서 전투 로그 접근 제한이 추가됨 `[문서]`, Forever 적용 범위 `[미검증]` | https://warcraft.wiki.gg/wiki/Patch_12.0.0/API_changes , forever 브랜치에 `C_CombatLog.IsCombatLogRestricted` 존재 `[관찰]` |
| O6 | `C_Log.LogMessage()` → 클라이언트 로그 파일 (**신규 후보**) | 미검증 | 불명 | 불명 | 불명 | 불명 | 없음(추정) | `SecretArguments = "AllowedWhenUntainted"` 외 제한 표시 없음 `[관찰: forever LogDocumentation.lua]` | 위키에 출력 위치 설명 없음 https://warcraft.wiki.gg/wiki/API:C_Log.LogMessage . 이 PC `Logs\DeveloperLog.log`는 Init/Shutdown 2줄뿐 `[관찰]` → 목적지 후보. 실험 E5로 확인 |
| O7 | 사용자 수동 복사(EditBox → Ctrl+C) | 가능 | 수 KB~수십 KB | 사람 속도 | 높음 | 무관 | 매번 선택+복사+붙여넣기 | `CopyToClipboard`는 `HasRestrictions` `[관찰: forever OsDocumentation.lua]`, 위키는 secure 전용으로 표기 `[문서]` → 애드온이 클립보드에 직접 쓰는 것은 **불가능** | https://warcraft.wiki.gg/wiki/API:CopyToClipboard |
| O8 | TTS/사운드 출력 + 외부 오디오 루프백 캡처 (**신규 후보**) | 미검증 (이론상 가능) | 매우 낮음(수십 bps 수준 추정) | 수백 ms | 낮음(볼륨·음소거 의존) | 미검증 | 없음 | 미검증 | 로컬 확인: `Speech\` 폴더 존재 `[관찰]`. 픽셀보다 나은 점이 없어 비권장 |
| O9 | 애드온 메시지 `C_ChatInfo.SendAddonMessage` (길드/파티/귓속말 중계) (**신규 후보**) | 외부 통신으로는 **불가능** | 메시지 255바이트, 접두 16자, 접두당 10개 버스트 후 초당 1개 `[문서]` | 서버 왕복 | 서버 스로틀 | forever 브랜치에 `AddOnRestrictionType.Chat` 존재 `[관찰]` → 제한 상태에서 차단 가능성 `[미검증]` | 없음 | `SecretArguments = "NotAllowed"` `[관찰]` | 수신 측도 같은 샌드박스의 WoW 클라이언트라 외부 프로세스에 닿지 못한다. 다른 계정/클라이언트로의 데이터 이동일 뿐. 체험/휴면 계정은 Forever에서 송신 불가 `[문서]` https://warcraft.wiki.gg/wiki/API:C_ChatInfo.SendAddonMessage |
| O10 | URL/브라우저 열기 (`LaunchURL`, Browser 위젯) (**신규 후보**) | 불가능(추정) | - | - | - | - | - | `LaunchURL`은 `HasRestrictions` `[관찰: forever URLDocumentation.lua]` | 이 PC `Utils\`에 `BlizzardBrowser.exe`와 CEF가 있음 `[관찰]`. 그러나 애드온이 임의 URL을 열 수 있다는 근거는 찾지 못함 `[미검증]`. wow-forever-codex도 "restricted URL APIs"를 쓰지 않는다고 명시 `[문서]` |
| O11 | WTF 캐시 파일(`config-cache.wtf`, `macros-cache.txt`, `bindings-cache.wtf`) (**신규 후보**) | 미검증, SV보다 열등 | CVar/매크로 크기(매크로 본문 255바이트) | 로그아웃/리로드 시점 기록으로 추정 | 서버 측 설정 동기화가 덮어쓸 수 있음 `[미검증]` | 매크로 편집은 전투 중 불가 | 리로드 | 매크로/바인딩 API 일부 보호 | 로컬 확인: 리로드 전후 해당 파일 mtime 비교(값은 읽지 않음). SV로 충분하므로 우선순위 낮음 |
| O12 | `Errors\` 오류 덤프 | 비권장 | - | - | - | - | - | - | 이 PC에 오류 3건이 서로 다른 시각의 파일로 남아 있음 `[관찰]` → 오류 시점 기록으로 보이나 의도적 오류 유발은 남용에 해당. 채널로 쓰지 않는다 |

### 1.2 외부 → 게임

| # | 채널 | 분류 | 대역폭 | 지연 | 신뢰성 | 전투 중 | 사용자 행동 | 근거 / 확인 방법 |
|---|---|---|---|---|---|---|---|---|
| I1 | 애드온 Lua 파일 재작성 + `/reload` | 가능 | MB 단위 (갓존슨 LoD 데이터 파일 6.3MB 로드 `[관찰: docs/03]`) | 리로드 1회 | 높음. "이미 로드된 애드온 Lua는 `/reload` 때 다시 읽힌다" `[문서]` | 비전투에서만 | 키/클릭 1회 | wow-ai `docs/ARCHITECTURE.md`, `docs/WOW-ADDON-PRIMER.md`; https://warcraft.wiki.gg/wiki/API:C_UI.Reload (요지: 이미 로드된 애드온 파일은 갱신되고 새 파일·새 애드온은 재시작이 필요) |
| I2 | LoadOnDemand 슬롯 애드온 풀 (`C_AddOns.LoadAddOn`) | 가능 `[문서: 69913/69977]` | 슬롯 1개에 60KB 응답도 문제 없다고 기술 `[문서]`. 상한 미측정 | 신호 사용 시 틱 2초 이내, 미사용 시 폴링 일정(5초~) `[관찰: 코드 상수]` | UI 세션당 슬롯 수만큼만. 리로드로 회수 | `LoadAddOn`에 전투 제한 표시 없음 `[관찰: forever AddOnsDocumentation.lua]`, 전투 중 실측은 `[미검증]` | 없음 | 2절 |
| I3 | 사운드 파일 신호 (`PlaySoundFile` 반환값) | 가능하나 플랫폼별 차이 | 파일 1개 = 1비트 일회성 플래그 | 폴링 주기(2초 틱) | Windows에서는 "빈 파일=재생 불가" 전제로 동작 `[문서]`, macOS Forever에서는 빈 파일도 `willPlay=true` → 자체 테스트가 기능을 끔 `[문서: 이슈 #15]`. 음소거 채널이면 `willPlay=nil` `[문서: 위키]` | 미검증 | 없음 | https://github.com/chelinho139/wow-ai/issues/15 , https://warcraft.wiki.gg/wiki/API:PlaySoundFile . 갓존슨도 `PlaySoundFile`을 사용 `[관찰: 1개 파일]` |
| I4 | 글꼴 메트릭 (`SetFont` + `GetStringWidth`) (**신규 후보**) | 가능 `[문서: 69913]` | 글꼴 1개 = 512바이트 패킷(페이로드 476바이트), 쓰기 창 5~6초 → 약 95B/s | 5~6초 + 측정 시간 | Adler-32 검출, 재시도 10/20/30초. 파일명 65,535개 유한 | 미검증 | 없음 | wow-forever-codex README, `docs/architecture.md` |
| I5 | 텍스처 파일 교체 후 최초 로드 (**신규 후보**) | 표시 전용으로 가능, 데이터 채널로는 미검증 | Lua가 텍스처 픽셀을 읽을 수 없어 사람에게 보여 주는 용도뿐 | - | 같은 "최초 로드" 캐시 규칙 | - | 없음 | wow-forever-codex가 초기 "image response" 구현을 진단용으로 남겨 둠 `[문서]`. 텍스처 크기(`GetSize`)에 값을 싣는 방법은 `[미검증]` |
| I6 | 사용자 수동 붙여넣기(EditBox Ctrl+V) | 가능 | EditBox 한도(수 KB 이상) | 사람 속도 | 높음 | 무관 | 매번 붙여넣기 | 일반 EditBox 동작. 프로필 공유 문자열 방식(갓존슨 `ProfileShare`도 같은 부류로 추정 `[미검증]`) |
| I7 | WTF 파일(`Config.wtf`, `macros-cache.txt` 등) 외부 편집 | 가능하나 재시작 필요 | 작음 | **클라이언트 재시작** | 게임이 종료 시 덮어씀 `[관찰: docs/01]` | - | 재시작 | 실행 중 편집 금지 규칙과 충돌. 채널로 부적합 |
| I8 | 게임 내 브라우저/웹 콘텐츠 | 불가능(추정) | - | - | - | - | - | O10과 동일 |
| I9 | 실행 중 새 파일/새 애드온 폴더 생성 | 불가능 `[문서]` | - | - | - | - | - | "파일은 실행 시점에만 색인된다" (wow-ai, wow-forever-codex 공통). 예외 보고: 실행 후 만든 `.wav`는 인식됨(macOS, 이슈 #15) → 자원 종류별로 다를 수 있음 `[미검증]` |

요약: 새로 찾은 후보는 O3, O6, O8, O9, O10, O11, I4, I5의 8개다(O4·O5는 기존에 알려진 채널의 상세화). 이 중 실용 가치가 있어 보이는 것은 **O3(`Screenshot()`), I4(글꼴 메트릭), O6(`C_Log`)** 이고, O9·O10은 외부 통신 수단이 되지 못한다.

---

## 2. wow-ai 프로토콜 정독

출처: `docs/ARCHITECTURE.md`, `addon/WoWAI/Codec.lua`, `addon/WoWAI/WoWAI.lua`, `bridge/install-slots.js`, `bridge/capture.ps1`, `tests/codec_test.js`, `CHANGELOG.md`, `README.md` (v0.5.0). 코드 상수는 `[관찰]`, 동작 주장은 `[문서]`.

### 2.1 픽셀 코덱 (게임 → 외부)
- 프레임 구조 `[관찰: Codec.lua]`: `[0xC7 0x1A] [id hi, lo] [len hi, lo] [payload] [Fletcher-16 s1, s2]`. 체크섬 범위는 id~payload. 메시지 id는 16비트.
- 셀: 4×4픽셀 정사각형, R/G/B 각 채널을 완전 켬/끔 → 셀당 3비트(8색). 행당 200셀, 최대 48행 → 9,600셀 = 28,800비트 = 3,600바이트. `MAX_PAYLOAD = 3200` `[관찰]`.
- 중간 밝기 4단계를 쓰던 초기 버전은 일부 디스플레이 설정에서 오독이 있어 순수 원색으로 바꿈 `[문서]`.
- 위치: `UIParent` 좌상단, 프레임 스케일을 `768 / physicalScreenHeight`로 맞춰 UI 단위 1 = 1픽셀 `[문서]`.
- 캡처: `capture.ps1`이 프로세스 이름으로 창을 찾아 좌상단 800×192px을 GDI `CopyFromScreen`으로 가져와 셀 중심 픽셀을 샘플링. 주기 `IntervalMs = 250` `[관찰]`.
- **오류 정정은 없다.** Fletcher-16 검출과 재전송만 있다 `[관찰]`. 스트립은 브리지가 ack할 때까지, 또는 `STRIP_SECONDS = 40`초까지 표시되고 `STRIP_TRIES = 3`회 재표시 후 리로드 폴백으로 넘어감 `[관찰]`.
- 테스트 `[관찰: tests/codec_test.js]`: 실제 `Codec.lua`를 Lua VM에서 돌려 PNG로 렌더링하고 디코더에 넣는 왕복 4건. 조건은 노이즈 ±0/60/100/120, 감마 1/0.6/1.8/1. 이는 **모델 테스트**이고 라이브 처리량·오류율 측정값은 저장소에 없다.
- 처리량 `[미검증: 도출]`: 메시지 1건(최대 3.2KB)이 캡처 1회(≤250ms)에 실려 나간다. 연속 전송 속도는 ack 감지(애드온 틱 `TICK_SECONDS = 2`초)에 묶이므로 지속 처리량은 대략 1.6~3.2KB/2초 수준으로 계산된다.
- 레코드 형식: `session \x1F chat \x1F id \x1F cwd \x1F flags \x1F name \x1F [context \x1F] text`, 레코드 구분 `\x1E` `[문서]`.

### 2.2 슬롯 풀 (외부 → 게임)
- `install-slots.js`가 `WoWAI_S001`~`WoWAI_S200`을 만든다. 각 폴더는 TOC(`## LoadOnDemand: 1`, `## Dependencies: WoWAI`)와 `Inbox.lua` 하나 `[관찰]`.
- 로드 트리거: 전송 후 `POLL_SCHEDULE = {5,10,16,24,34,46,60,80,100,130,160,200,240,300}`초, 이후 60초마다. 준비 신호(`sig/NNN.wav`)가 감지되면 즉시 `[관찰]`.
- 왜 200개인가: 슬롯은 **UI 세션당 한 번만** 로드된다. 한 번 로드된 애드온은 다시 로드할 수 없고 `/reload`가 전부 해제한다 `[문서]`. 200은 설정 기본값(`cfg.slots || 200`)이며 신호 번호 `((id − 1) mod 200) + 1`과 맞물린다 `[관찰]`. 응답 1건당 신호가 동작하면 슬롯 1개, 아니면 약 4개 소모 `[문서]` → 세션당 약 50~200건 `[미검증: 도출]`.
- 브리지는 게임이 다음에 어느 슬롯을 열지 모르므로 **매번 200개 파일 전부에 같은 내용**을 쓴다(파일별 원자적 rename, 합계 약 1MB) `[문서]`.
- 내용은 메시지 큐가 아니라 **모든 채팅의 최신 상태 스냅숏**(`WoWAI_SlotData = { now, replies = {...}, ... }`)이고 애드온이 `(chat, id)`로 대조한다 `[문서]`. 중복·순서 문제를 상태 전송으로 피하는 설계다.
- 회수/재사용: `/reload`(사용자 키 입력) 시 풀 전체가 다시 사용 가능. 풀이 소진되면 "다음 키 입력에 리로드"를 건다 `[관찰: ArmAutoRefresh]`.
- TOC/LoD 제약: 폴더와 파일은 **게임 실행 전에** 존재해야 한다. 설치 후 완전 재시작 필요 `[문서]`.

### 2.3 `.wav` 신호
- `PlaySoundFile(path, "Master")`의 `willPlay`로 파일 상태를 읽고 즉시 `StopSound` `[관찰]`.
- 파일군: `sig/NNN`(응답 준비), `ack/NNN`(수신 확인), `act/NNN/kk`(에이전트 동작 하트비트, 메시지당 60개), `presence/kkkk`(30초마다, 2000개), `ctl/empty`·`ctl/valid`(자체 테스트) `[관찰]`.
- 한 번 "유효"로 읽힌 파일은 클라이언트를 완전히 재시작할 때까지 유효로 남는다 → 200개를 돌아 재사용하는 번호는 신호를 잃는다(자체 감지 후 슬롯 폴링으로 폴백) `[문서]`.
- 일부 클라이언트는 빈 파일도 재생 가능으로 보고한다. macOS Forever 실측에서 missing만 `nil`, empty/garbage/truncated/valid 모두 `true` → "빈 파일" 대신 "파일 존재 여부"로 바꾸자는 제안이 열려 있다 `[문서: 이슈 #15]`.

### 2.4 수치 요약

| 항목 | 값 | 태그 |
|---|---|---|
| 송신 메시지 상한 | 3,200바이트 | `[관찰]` |
| 스트립 크기 | 200×48셀, 셀 4px, 캡처 영역 800×192px | `[관찰]` |
| 캡처 주기 | 250ms (README "four times a second") | `[관찰]` |
| 애드온 틱 | 2초 | `[관찰]` |
| 진행 상황 게시 | 3초에 1회로 제한 | `[문서]` |
| 응답 크기 | 3KB 메시지에 60KB 응답 가능, 브리지 기록은 메시지당 4,000자 | `[문서]` |
| 슬롯 | UI 세션당 200개 | `[관찰]` |
| 검증 빌드 | 1.60.1.69913, 69977 | `[문서]` |
| macOS 캡처 비용 | 프레임당 518ms → 21ms로 개선 제안 | `[문서: 이슈 #16]` |
| 왕복 지연 측정값 | **저장소에 없음** | - |

### 2.5 알려진 한계와 실패 모드 `[문서]`
- 독점 전체화면은 GDI 캡처를 막는다. 창 모드/테두리 없는 창만 지원. 이 PC `Config.wtf`에는 `GxMaximize "1"`이 있고 전체화면 여부를 직접 나타내는 CVar는 찾지 못했다 `[관찰]` → 현재 창 모드 종류는 인게임에서 확인 필요.
- HDR 미검증. 최소화된 창은 캡처 불가. 스트립이 가려지면 거부된다.
- Linux Wayland는 다른 창 읽기를 막고, 합성기가 오래된 프레임을 줄 수 있다.
- 클라이언트의 SV 초기화(베타에서 관찰)는 애드온이 통제할 수 없다(3.5절).
- 클라이언트 업데이트: 베타→정식에서 폴더(`_classic_beta_`→`_forever_`)와 실행 파일(`WowB.exe`→`Wow.exe`)이 바뀌었고, 리테일도 `Wow.exe`라 캡처가 엉뚱한 창에 붙는 버그가 있었다(0.5.0에서 수정).
- 애드온이 채팅 입력창 메서드를 감싸면 taint로 `/tar` 같은 보호 슬래시 명령이 막힌다(이슈 #29). 같은 원인으로 `/run`도 막혀 `Screenshot()`이 보호된 것처럼 잘못 보였다(이슈 #12).

### 2.6 비교: wow-forever-codex `[문서]`
- 송신: 128×4 흑백 셀, 프레임당 64바이트(헤더 20 + 페이로드 40 + Adler-32 4), 최대 32조각 = 프롬프트 1,280바이트, 약 250ms 주기. 최근 8개 프롬프트의 조각을 순환 재전송.
- 수신: 글꼴 파일의 글리프 advance width에 바이트를 싣고 `GetStringWidth`로 읽는다(I4). 패킷 512바이트, 페이로드 476바이트, 쓰기 창 5~6초, 미리보기 상한 60,000바이트.
- 파일명 65,535개 풀(NTFS 하드링크로 초기 2.81MB). 같은 프로세스에서 이미 로드한 경로는 캐시된 값을 계속 돌려주고, **완전 재시작 후에는 같은 파일명이 새 데이터를 전달**함을 2026-09-21에 진단 파일 2개로 확인. `/reload`·로그아웃으로 회수되는지는 미확립.
- 슬롯 풀과 달리 애드온 목록을 오염시키지 않고, 수신 데이터가 Lua 코드로 실행되지 않는다는 점이 다르다.

---

## 3. 도전 과제 평가

### 3.1 (a) 양방향 요청/응답 RPC
**가능하다.** 두 저장소 모두 요청 id, 세션 토큰, ack, 재시도를 갖춘 요청/응답 모델을 구현했다 `[문서]`.

| 구성 | 요청 크기 | 응답 크기 | 왕복 전송 오버헤드 | 사용자 조작 |
|---|---|---|---|---|
| A. SV + Lua 재생성 + `/reload` | MB | MB | 리로드 2회(요청 플러시 1회, 응답 로드 1회). 배치로 묶으면 요청당 1회로 수렴 | 리로드마다 키/클릭 1회 |
| B. 픽셀 + LoD 슬롯 + 신호 (wow-ai) | 3.2KB | 수십 KB | 캡처 ≤0.25초 + 신호 폴링 ≤2초 ≈ 0.3~2.5초. 신호 없으면 5초 이상 | 0 |
| C. 픽셀 + 글꼴 메트릭 (wow-forever-codex) | 1,280바이트(조각당 250ms → 최대 약 8초) | 조각 476바이트/5~6초, 최대 60KB(약 10분) | 6초 이상 | 0 |
| D. `Screenshot()` + LoD 슬롯 | 수백 KB 이상(추정) | 수십 KB | 미측정 | 0 또는 미검증 |

지연 수치는 전부 코드 상수에서 계산한 `[미검증]` 값이다. 외부 처리 시간(LLM 호출 등)은 별도다.

### 3.2 (b) 스트리밍 응답
- 토큰 단위 스트리밍은 **불가능에 가깝다.** 인바운드가 "파일 1개 = 1회 읽기"라서 청크마다 자원 1개를 소모한다 `[미검증: 두 저장소의 설계에서 추론]`.
- 가능한 것은 **수 초 단위의 거친 청크**: wow-ai는 진행 상황을 3초에 1회로 묶어 슬롯에 쓰고, 세밀한 생존 신호는 슬롯을 쓰지 않는 `act` 신호 파일(메시지당 60개)로 보낸다 `[문서]`. 예산은 UI 세션당 슬롯 200개.
- wow-forever-codex는 상태 필드(waiting/queued/working/streaming/done)와 리비전 체크섬으로 부분 응답을 다루지만 "토큰 단위 스트리밍은 보장하지 않는다"고 명시 `[문서]`.

### 3.3 (c) 신뢰성
- 중복: `(session, id)` 키로 브리지가 중복 제거 `[문서]`. id는 SV 초기화 시 재시작하므로 세션 토큰이 필수.
- 순서: 채널 자체는 순서를 보장하지 않는다 `[미검증: 추론]`. wow-ai는 "최신 상태 스냅숏"을 보내 순서 문제를 없앴다 `[문서]`. 새로 설계한다면 이 방식을 따르는 것이 단순하다.
- 재전송: 스트립은 ack까지 유지, 40초×3회, 이후 리로드 폴백. 글꼴 채널은 10/20/30초 백오프, 연속 3회 실패 시 수신 중단 `[문서]`.
- 무결성: 16비트(Fletcher-16) 또는 32비트(Adler-32) 체크섬. 암호화·인증이 아니므로 같은 PC의 다른 프로그램이 위조할 수 있다 `[문서: wow-forever-codex]`. 16비트 체크섬은 손상 프레임이 약 1/65,000 확률로 통과할 수 있다 `[미검증: 일반론]`.
- 보안 경계: 슬롯 방식은 **외부 프로세스가 쓴 Lua를 게임이 실행**한다. 브리지가 문자열을 이스케이프해 데이터 테이블만 쓰도록 해야 하고(`protocol.luaStr`), 응답 텍스트를 `loadstring`/`RunScript`에 넣으면 안 된다.

### 3.4 (d) 전투 중 / 메모리 / GC
- 리로드 계열은 전투 중 쓰지 않는다(wow-ai와 갓존슨의 `ReloadUI()` 호출 4곳 모두 `InCombatLockdown()`을 먼저 확인 `[관찰]`).
- 픽셀 스트립은 최대 9,600개 텍스처를 풀로 유지한다 `[관찰]`. 표시 중 프레임 비용은 미측정.
- 슬롯 로드마다 전체 상태 테이블을 새로 할당하고 이전 것은 GC 대상이 된다. 로드된 슬롯 애드온 200개가 애드온 목록과 메모리 통계에 남는다 `[미검증: 영향 크기]`.
- 글꼴 채널은 프레임당 측정 32회로 제한 `[문서]`.
- forever 브랜치 API 문서에 `AddOnRestrictionType`(Combat, Encounter, ChallengeMode, PvPMatch, Map, Chat)과 secret value 관련 선언이 있다 `[관찰]`. 12.0에서는 `COMBAT_LOG_EVENT_UNFILTERED` 등록이 오류가 된다고 하나 `[문서]`, wow-ai 프라이머는 Forever에서 이 이벤트를 쓸 수 있는 것처럼 적는다 → **Forever에서 실제로 어떤 제한이 켜져 있는지는 `[미검증]`** (실험 E1).
- 이 PC 고유 위험: 갓존슨 계정 SV가 4.97MB라 `/reload` 한 번의 직렬화·파싱 비용이 크다 `[관찰: 크기]`, 소요 시간 `[미검증]`. 리로드 기반 RPC의 체감 지연은 이 값이 좌우한다.

### 3.5 (e) `/reload` 시 데이터 소실 위험
확인된 것
- wow-ai README: "the beta client sometimes wipes addon saved data", "Chats vanished after a reload — the beta client sometimes wipes addon saved data" `[문서]`.
- wow-ai `docs/ARCHITECTURE.md`: "The client's saved-data wipe (observed on the beta) is outside the addon's control" `[문서]`.
- wow-forever-codex: "Beta settings restoration has sometimes lost that counter" `[문서]`.
- 대응 설계: 애드온이 SV 생성 시 무작위 세션 토큰을 만들고, 브리지는 처음 보는 토큰을 "SV가 새로 만들어졌다"로 해석해 다음 3회 게시에 복원 묶음(채팅 16개, 각 40메시지, 메시지당 2,000자)을 실어 보낸다 `[문서]`. `tests/restore_test.js`는 이 묶음의 Lua 직렬화만 검증한다 `[관찰]`.

확인되지 않은 것
- 원인, 빈도, 조건. 두 저장소 모두 "가끔"이라고만 적었고 이슈 제목에서 재현 절차나 전용 보고를 찾지 못했다 `[관찰: wow-ai 이슈/PR 제목 37건만 확인, 본문은 #12·#15·#16만 읽음. wow-forever-codex 트래커는 0건]`.
- **정식 `_forever_` 빌드에서도 일어나는지.** 관련 문구는 모두 베타 시점 서술이다.
- 이 PC에서는 관찰되지 않았다: 갓존슨 SV 파일과 `.bak`이 모두 존재하고 크기가 거의 같다(4,967,487 / 4,968,320바이트) `[관찰: 크기·mtime만 확인]`. 한 시점의 스냅숏이므로 "초기화가 일어나지 않는다"는 증거는 아니다.

설계 함의: SV를 **유일한 저장소로 쓰지 않는다.** 외부(레포 쪽)가 정본을 갖고, 애드온은 세션 토큰 + 단조 증가 id를 내보내며, 리로드 전후로 외부가 `.bak`과 본 파일을 모두 읽어 비교한다.

---

## 4. 샌드박스 경계 평가 (구현·설명하지 않음)

네이티브 DLL 로드, Lua 샌드박스 탈출, 게임 메모리 읽기, 키/마우스 입력 합성은 이 조사에서 방법을 다루지 않으며 선택지가 아니다. Blizzard EULA 1.C.2(Cheating: 명시적으로 승인되지 않은 방법·코드·소프트웨어, 플랫폼 소프트웨어에 대한 승인되지 않은 접근/수정)와 1.C.6(Data Mining: 승인되지 않은 프로세스로 정보를 가로채거나 수집·판독)에 정면으로 해당하고 `[문서: https://www.blizzard.com/en-us/legal/fba4d00f-c7e4-4883-b8b9-1b4500a402ea/blizzard-end-user-license-agreement , 조항 번호와 요지만 확인, 원문 전체 대조는 안 함]`, 2025-08-05 Blizzard 공지는 클라이언트를 수정하거나 보안을 우회하는 서드파티 소프트웨어를 제거하라고 요구하며 정지·폐쇄를 경고한다 `[문서: https://us.forums.blizzard.com/en/wow/t/prohibitions-on-third-party-software/2142972]`. 안티치트 탐지에 의한 계정 제재 위험이 있고, 계정은 복구가 어렵다. 한국 서비스 약관의 해당 조항은 별도로 확인하지 않았다 `[미검증]`.

화면 캡처·로그 tail 접근의 위치 (불확실성 포함)
- 허용 쪽에 가까운 근거: 게임 프로세스에 접근하지 않고, 입력을 만들지 않으며, 애드온 쪽은 공개 API만 쓴다. 애드온 정책(UI Add-On Development Policy)은 무료·코드 공개·타 플레이어에 악영향 금지·ToU/EULA 준수 등을 요구할 뿐 화면 표시 내용을 제한하지 않는다 `[문서: https://us.forums.blizzard.com/en/wow/t/ui-add-on-development-policy/24534]`. 전투 로그 파일을 읽는 외부 도구(로그 업로더류)가 오래 쓰여 왔다 `[미검증: 공식 허용 문서를 찾지 못함]`.
- 금지 쪽에 가까운 근거: EULA 1.C.2의 "명시적으로 승인되지 않았고 플랫폼과 관련해 쓸 수 있는 모든 코드/소프트웨어"와 1.C.6 문구는 문자 그대로 읽으면 화면을 판독하는 동반 프로그램도 포함할 수 있다. "픽셀로 상태를 내보내고 외부 프로그램이 읽는" 구조는 자동 전투 봇이 쓰는 구조와 앞 절반이 같다. 차이는 외부 프로그램이 게임에 입력을 넣지 않는다는 점뿐이다. 전투 로그를 이용한 실시간 오버레이 도구를 Blizzard가 제한하겠다고 했다는 2025년 보도가 검색 요약에 나왔으나 원문을 열지 못했다 `[미검증: https://www.pcgamer.com/wows-ui-arms-race-rages-on-as-blizzard-says-theyll-crack-down-on-sparkly-new-combat-overlays 본문 미확인]`.
- 정리: **Blizzard가 이 방식을 승인했다는 문서도, 금지했다는 문서도 찾지 못했다.** wow-forever-codex도 "문서화된 API 사용이 Blizzard의 승인을 뜻하지 않는다"고 적는다 `[문서]`. 위험을 줄이는 경계선은 (1) 전투 판단·자동화에 쓰지 않는다, (2) 외부에서 게임으로 입력을 넣지 않는다, (3) 게임 프로세스·메모리를 건드리지 않는다, (4) 다른 플레이어에게 영향을 주는 채팅 남용을 하지 않는다 이다. 그래도 위험이 0은 아니다.
- 덧붙임: 외부 프로세스가 `/reload`를 대신 눌러 주는 것은 입력 합성이므로 설계에서 제외한다. 리로드는 항상 사용자가 직접 한다.

---

## 5. 열린 질문
- 이 PC 빌드(71139)에서 LoD 최초 로드·사운드 신호·글꼴 캐시 규칙이 69913/69977과 같은가.
- 정식 Forever 빌드에서 SV 초기화가 재현되는가, 조건은 무엇인가.
- Blizzard(특히 한국 서비스)가 화면 판독 동반 프로그램을 어떻게 취급하는가. 공식 답을 찾지 못했다.
- Forever에서 12.x 애드온 제한(secret values, 전투 로그 이벤트, 애드온 채팅 잠금)이 실제로 어디까지 켜져 있는가.

## 부록. 와스크와 wow-ai 비교
README에 있던 비교표를 옮겼다. wow-ai는 조사 기준 v0.5.0, 저장소의 마지막 push 2026-11-04(2026-12-03 확인)다. 와스크 열의 측정값은 `docs/08` 9절을 따른다.

| 항목 | wow-ai | wow-ask |
|---|---|---|
| 목적 | 게임 안에서 범용 코딩 에이전트와 대화(캐릭터 정보 첨부 가능) | 게임 질문 응답에 특화 |
| 게임 → 외부 | 화면 픽셀 띠 + 화면 캡처(250ms 주기) | `C_Log.LogMessage` → `Logs\General.log` tail + 약 50KB 패딩(pump)으로 약 20ms 도착 `[측정]` |
| 외부 → 게임 | LoD 슬롯 풀 200개 + `.wav` 준비 신호 | **같은 LoD 슬롯 방식 계승**(256개). 신호 파일 대신 pump와 적응형 폴링 |
| 화면 의존 | 창 모드 필요, 가려지면 실패 | 화면 캡처 없음 |
| 답의 근거 | 에이전트의 지식과 도구, 선택적으로 캐릭터·퀘스트 로그 | 캐릭터 상태 + 로컬 DB(QuestieDB, wago DB2 기반), LLM 위키, 게임 API 실시간 조회, 웹 검색 |
| 검증 | - | 문장 단위 근거 검증(관찰 모드), 74문항 기준선 |
| 기억 | 채팅별 에이전트 세션 | 대화 스레드 메모리(로컬, 30일), 플레이어 프로필 |
| 화면 밖 | - | 로컬 대시보드(정리, 이력, 통계, 콘솔) |
| 에이전트 | Claude Code, Codex, Grok Build 등 여러 개 | 현재 `claude -p`만. 다른 에이전트는 예정 |
| 플랫폼 | Windows, Linux(Wine), macOS | Windows만 확인 |
| 지도 표시, 매크로 생성 | 있음 | 없음 |

