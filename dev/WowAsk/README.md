# 와스크 (와우 애스크, Wow Ask)

이름: 화면·툴팁·안내·TOC 표기의 제품 이름은 브랜딩대로 `와스크`/`Wask` 다. 폴더·식별자·패키지 이름은 `WowAsk` 계열이다. 정식 빌드는 폴더 `WowAsk`(전역 `WowAsk`, SavedVariables `WowAskDB`, 슬롯 애드온 `WowAskSlotNNN`, 로그 표지 `WFA`, 슬래시 `/wask`, `/wfa`, `/wowfask`, `/와스크`(지원 클라이언트만)), dev 빌드는 폴더 `WowAsk-dev`(전역 `WowAskDev`, `WowAskDevDB`, `WowAskDevSlotNNN`, `WFD`, `/waskdev`, `/wfd`)다. 변형별 이름은 `Core/Core.lua` 가 폴더 이름으로 정한다(`docs/36c-packaging.md` 14절). dev 빌드의 로컬 배포는 `tools/addon_deploy.py`.

## 화면 언어 (한국어/영어)

화면 문구는 한국어와 영어 두 가지다. 기본(자동)은 와우 클라이언트 로케일을 따른다: koKR 이면 한국어, 그 밖에는 영어. 설정 > 기본 > 언어의 `자동`/`한국어`/`English` 버튼 또는 `/wask lang auto|ko|en`(별칭 `/wask 언어`)으로 고정할 수 있고, 선택은 `WowAskDB.lang`(`ko`/`en`, 자동이면 없음)에 저장한다. 글자 칸은 만들 때 한 번 정해지므로 바뀐 언어는 UI 를 다시 불러온 뒤 적용된다(바뀌어 있으면 `지금 다시 불러오기` 버튼이 나타난다. 자동 리로드는 없다).

- **구조**: `Core/Locale.lua` 가 `A.L(원문, ...)`(번역, 인자가 있으면 `string.format`), `A.N(원문)`(번역 표시만 하고 원문을 그대로 돌려줌, 모듈 수준 표용), `A.Lang()`, `A.LangSetting()` 을 둔다. **키는 한국어 원문**이고 한국어일 때는 원문을 그대로 쓴다. 영어는 `Locale/En_*.lua` 의 `E["원문"] = "English"` 표(`A.EN`)에서 찾고, 없으면 원문이 나온다.
- **SavedVariables 는 파일이 로드된 뒤에야 생기므로** 파일 맨 위(모듈 수준)에서 `A.L()` 을 부르지 않는다. 모듈 수준 표에는 `A.N("원문")` 으로 원문만 담고 화면에 낼 때 `A.L(값)` 을 부른다.
- **번역하는 것은 화면에 보이는 글뿐이다.** 서비스로 가는 프레임(`A.Emit`), 슬래시 낱말, intent id, 저장 키는 언어와 무관하다. 서비스가 보낸 답, 단계 이름, 이미 저장된 대화 제목은 받은 그대로 보인다. 클라이언트 자료(이름) 언어를 뜻하는 `A.IsKo()` 는 이 설정을 따르지 않는다.
- **시험**: `locale_keys`(소스의 `A.L`/`A.N` 원문이 모두 영어 표에 있고 값이 비어 있지 않으며 `%` 자리표시가 원문과 같다), `locale_sweep`(영어 클라이언트 자동, 한국 클라이언트에 저장한 영어 설정 두 경우 모두 모든 설정 탭·툴팁·슬래시 출력에 한글이 남지 않는다).
- 영어 화면 확인: 게임에서 설정 > 기본 > 언어의 `English` 버튼을 누르고 `지금 다시 불러오기`(경고 팝업에서 `리로드` 확인, 또는 `/wask lang en` 후 `/reload`). 영어 클라이언트에서 쓰면 게임 글꼴에 한글 글리프가 없을 수 있으니 서비스 답(한국어)이 깨져 보이면 설정 > 기본 > 글꼴에서 `와스크 글꼴`을 고른다.

## 슬롯 폴더 표시

애드온 목록에서 슬롯 256개는 와스크와 별개의 최상위 항목으로 보인다. 클라이언트는 `AddOns/<폴더>/<폴더>.toc` 를 최상위 한 단계만 찾으므로 슬롯 폴더를 `WowAsk` 안으로 넣으면 발견되지 않아 답 전달이 끊긴다(그래서 중첩하지 않는다). 대신 슬롯 TOC 에 읽기 좋은 표시를 넣었다: `## Title: Wask Slot NNN`/`Title-koKR: 와스크 슬롯 NNN`, `Notes`(와스크가 답을 전달하는 데이터 슬롯, 끄지 말 것), `IconTexture`(와스크 로고), 그리고 목록 그룹화용 `## Group: 와스크`/`## Category: 와스크`. Group/Category 는 이 클라이언트가 지원하는지 `[미검증]`이며 시험용이다(지원하지 않으면 무시된다). `## Dependencies: WowAsk` 는 목록에서 슬롯을 와스크 아래로 묶는 효과가 있을 수 있으나, LoadOnDemand 로드 조건이 바뀔 위험이 있어 적용하지 않았다. TOC 변경은 `python -X utf8 -m wask.slots init` 을 다시 실행해야 반영되고(TOC 는 내용이 다를 때만 다시 쓰고 기존 `Data.lua` 는 건드리지 않는다), 클라이언트 재시작이 필요하다.

## 폴더 구조

```
WowAsk/                  폴더 이름은 그대로(게임이 읽는 애드온 이름)
├── WowAsk.toc           파일 선언과 로드 순서(하위 폴더는 백슬래시: Core\Core.lua)
├── README.md
├── Core/                 기반: 안전 접근·시계·`Emit`/`Pump`·층 표(`Core.lua`), 색 표·종족 색 선택(`Theme.lua`), 질의 수집(`Meta.lua`), 이벤트·슬래시(`Main.lua`)
├── Query/                질의 경로: 슬롯 API·HELLO·폴링(`Query.lua`), 게임 API 프록시(`Rpc.lua`), 제목 수집 루틴(`Collect.lua`), 생성 거부 목록(`RpcDeny.lua`)
├── Chat/                 대화: 스레드와 메시지 모델(`Chat.lua`), 참조 토큰·이름 해석(`Refs.lua`)
├── State/                상태 수집과 STATE 프레임(`State.lua`)
├── UI/                   창과 화면(공용 도구는 `Kit.lua` 가 `A.ui.kit` 으로 내놓는다)
│                         `Kit.lua` 도구·상수 · `Drag.lua` 창 이동·크기조절·dragdebug · `Window.lua` 창 골격·레이아웃·갱신 · `Bubbles.lua` 말풍선 · `Refs.lua` 참조 버튼·링크·툴팁
│                         `Scroll.lua` 스크롤바 · `Launcher.lua` 실행 아이콘 · `Memory.lua` 기억 탭 본문(설정 창 안) · `License.lua` 라이선스 탭 본문(설정 창 안) · `Ghost.lua` 투명 모드 · `Usage.lua` 구독 사용량 줄 · `Threads.lua` 스레드 패널·삭제 확인 · `QuestPicker.lua` 퀘스트 고르기(입력줄 옆 버튼·팝업) · `Popup.lua` 창을 닫았을 때 답변 팝업 · `SelectMenu.lua` 구독·모델 선택 팝업(사용량 줄 이름 글이 트리거)
├── Media/                아이콘 TGA
├── Fonts/                Wanted Sans Regular TTF, OFL.txt, NOTICE.txt (`tools/gen_addon_fonts.py` 로 생성, TOC 에는 없다)
└── tests/                lupa mock, 가짜 백엔드, 시나리오 테스트
```

TOC 로드 순서는 `Core, Theme, Meta, Query, Chat, Refs, State, RpcDeny, Rpc, Collect, Select, Notify, UI(Kit, Window, Usage, Bubbles, Refs, Scroll, Launcher, Memory, Persona, License, Settings, Ghost, Popup, Threads, QuestPicker, SelectMenu), Main` 이다(앞 파일이 만든 `WowAsk` 전역을 뒤 파일이 쓴다). 폴더는 읽기 쉽게 나눈 것이고 파일 분할은 하지 않았다.
**파일 위치를 바꾸면 TOC 의 파일 목록이 달라지므로 게임에서 `/reload` 만으로는 반영되지 않는다. 클라이언트를 다시 시작해야 한다.**

## v10.0 대화 스레드와 메모리 분리 (계약 24절, 26.2, 9.7) — 새 Lua 파일 없음
- **스레드**: `tid` = 스레드 코드(대문자·숫자 6~7자, 질의 ID 앞부분, 무작위, pid 와 독립, 계약 28절). 제목 ≤24자, 첫 질문에서 자동, 이름 바꾸기(항목 오른쪽 클릭 또는 더블클릭). 창 좌측에 **세로 대화 패널**(폭 160, `controls` 층)을 항상 보이고, 패널 바로 옆의 세로 접기 탭 `◀`/`▶`(펼침: 패널과 대화 영역 사이, 접힘: 창 좌측 가장자리)로 접을 수 있다(`WowAskDB.thrCollapsed` 에 저장, 접히면 대화 영역이 전체 폭, 읽지 않은 다른 대화가 있으면 토글에 주황 점). 패널 위 `새 채팅`(빈 대화면 `새 채팅입니다` 알림만), 항목은 **최근 사용 순**(안내 `최근 사용 순 N/15`) = 읽지 않음 점, 제목, 마지막 시각, `삭제`(내용이 있는 대화에만 표시, 누르면 자체 확인 팝업 `WowAskConfirm`: 삭제/취소. 블리자드 StaticPopup 은 애드온이 항목을 넣으면 기본 UI 가 오염될 수 있어 쓰지 않았다. 문구에는 이름을 직접 바꾼 제목만 넣는다), 활성 항목 강조, 창이 낮아 항목이 다 안 들어가면 휠로 넘김. 패널 맨 아래에는 `모든 대화 삭제` 버튼이 고정돼 있다(아래 **모든 대화 삭제**).
- **투명 모드**(내부 이름 ghost, 읽기 전용): 제목 줄 `투명 모드` 버튼(켜지면 `투명 해제`로 바뀐다) 또는 `/wask ghost`(= `/wfa ghost`, 별칭 `/wfa 투명`; 인자 `on`, `off`, `0.2~0.8`)로 켠다. **제목 줄과 현재 대화만 보인다.** 제목 줄은 그대로(알파 1, 마우스 켜짐, 제목 줄 자체가 `OnDragStart` 로 창을 옮긴다). 루트 프레임 알파는 건드리지 않고, 루트 배경 알파와 대화 영역의 알파만 낮추며, 제목 줄과 그 하위를 뺀 모든 프레임의 `EnableMouse`/휠/하이퍼링크를 끈다(원래 값은 기억해 두었다가 복원). 쓸 수 없는 UI는 숨긴다: 좌측 스레드 목록·접기 탭, `퀘스트` 버튼·입력줄·`전송`·`i`·글자 수·빠른 질문 버튼 4개·전송 미리보기·슬롯/알림 줄·`리로드로 슬롯 복구`·크기 손잡이(`A.GhostChrome`; 빠른 질문 버튼·미리보기·패널은 `A.Layout` 이 모드에 맞춰 정한다). 대화 영역은 `A.ChatRect` 에서 투명 모드이면 x=PAD, 아래 여백=PAD 로 계산해 그 자리까지 넓힌다(말풍선 폭·스크롤바·진행 말풍선은 같은 `U.chatW/chatH` 를 따른다). 상태 줄은 숨긴다: 오류는 대화 안의 오류 말풍선으로 남고, 슬롯 경고는 전송할 수 없는 모드에서 의미가 없다. 숨긴 입력줄은 포커스를 갖지 않는다(켤 때 `ClearFocus`, 투명 중 `/wfa new` 도 `SetFocus` 안 함). 해제하면 숨긴 요소와 폭이 그대로 돌아오고 접힘 저장값(`thrCollapsed`)은 바꾸지 않는다. 투명 중 `기억` 패널은 열리지 않는다. 켤 때 채팅창에 `투명 모드: 제목 줄의 `투명 해제` 버튼 또는 /wfa ghost 로 해제`. 해제: 제목 줄 `투명 해제`, `/wfa ghost`, 실행 아이콘 왼쪽 클릭(오른쪽 클릭은 토글), 창 닫기. 켠 상태는 저장하지 않고 알파만 `WowAskDB.ghostAlpha`(0.2~0.8로 보정)에 둔다. 보호 프레임이 아니라 전투 중에도 동작한다. 키 바인딩은 `Bindings.xml` 없이는 불가해 생략.
- **진행 질의 1개**(busy 규칙 그대로). 질의 중 다른 대화로 옮겨도 폴링·진행 말풍선·타이머는 계속되고 결과는 질의를 시작한 대화(`q.tid`)에 들어간다. 보고 있지 않은 대화에 답이 오면 그 대화에 읽지 않음 표시.
- **화면**: 대화를 바꾸면 말풍선 영역을 다시 그린다. 다른 대화의 말풍선 프레임은 숨겨 두었다가 돌아올 때 다시 쓰고, 지워진 메시지 것만 버린다. 스크롤 위치는 대화별로 기억한다(맨 아래였으면 맨 아래).
- **저장**: `WowAskDB.global`(대화 설정 `sendTid`, `memory`, `schema=10`, 저장 형식 버전 `msgIdV`, 최근 코드 `msgCodes`), `threads[tid] = {id, title, created, updated, unread, auto, tn, mseq, turns = {{q, lines, refs, conf, src, ts, qid, cut}} ≤10}`(`tid`: 스레드 코드, `mseq`: 마지막 일련번호, 턴의 `qid`: 그 답의 질의 ID, 계약 28절), `order`(최근 사용 순, LRU: 그 대화에서 질문하거나 대화를 열면 맨 앞), `activeTid`. 기존 설정 키(`state`, `size`, `pos2` …)와 `chars[pid]` 는 제자리 유지. 상수는 `Chat/Chat.lua` 한 곳. 상한: 스레드 `A.THREAD_MAX`=15개(최근 사용한 15개만 유지; 새 대화로 16개째가 되면 가장 오래 사용하지 않은 대화를 지우고 알림 한 줄 + `THREAD del`, 활성 대화와 진행 중 질의의 대화는 지우지 않는다. 서비스 쪽 같은 값은 `tools/wowf_ask/wask/memory.py` 의 `THREADS_MAX` 이고 `test_memory.py` 가 두 값이 같은지 확인한다), **화면 표시용** 턴 `A.THREAD_TURNS_SHOWN`=10개(영속 저장 턴 수, 사용자 지정이 없어 기존값; 11번째 질문이 생기면 가장 오래된 턴 삭제, 화면에서도. 모델로 보내는 이전 대화 4턴과 무관), 턴의 답 줄 합 3KB(넘으면 잘라 저장하고 끝에 `…`, `cut=true`), refs 8, 스레드 40KB, 전체 400KB. 시간 초과 폴백·중간 답·오류는 턴으로 저장하지 않는다. 복원된 답은 저장된 refs 만큼 링크, 없으면 평문.
- **저장 형식 버전**: `global.msgIdV` 가 다르면 대화 기록(`threads`, `order`, `activeTid`, `chat`)을 옮기지 않고 버린다. 설정은 유지한다(`Chat/MsgId.lua` `A.MsgIdStoreCheck`, 계약 28.2).
- **대화 지우기**: 제목 줄의 `대화 지우기` 버튼과 `/wfa clear` 는 없다. 대화는 스레드 단위이므로 좌측 패널의 `삭제`(확인 팝업)가 그 역할을 하고, 서비스에는 `THREAD del`로 알린다. 빈 스레드에서 새 채팅은 기존 규칙(`새 채팅입니다`)대로다. **모든 대화 삭제**(계약 24.6): 좌측 패널 맨 아래 고정 버튼 `모든 대화 삭제`. 내용 있는 대화가 하나도 없으면 회색(툴팁 `삭제할 대화가 없습니다`). 누르면 개별 삭제와 같은 확인 팝업(`정말 지울까요? 대화 N개를 모두 삭제합니다.` + `설정, 페르소나, 기억 탭 정보는 그대로 둡니다.`, 질의 중이면 `진행 중인 질문은 취소됩니다.`, 버튼 `모두 삭제`/`취소`)이 뜨고, `모두 삭제`를 누르면 진행 중 질의를 취소(GIVEUP)한 뒤 스레드마다 `THREAD del` 을 보내고(`대화 구분 전송`이 켜져 있을 때만 보내며, 그때만 서비스의 스레드 파일도 지워진다) 빈 새 대화 하나로 시작한다. N 은 내용 있는 대화 수(빈 새 채팅은 세지 않음), 알림 `대화 N개를 삭제했습니다.` 팝업 높이는 문구 높이(`GetStringHeight`)에 맞추고, 재지 못하면 줄마다 두 줄로 접힌다고 보고 잡는다. 대화 목록의 대화만 지우고 설정(`global`), 페르소나, `chars`(기억 탭), 창 위치·크기, 접힘 상태는 그대로다. `/wfa clearall` 은 확인 없이 같은 동작(내용 있는 대화가 없으면 알림 `삭제할 대화가 없습니다`).
- **설정(설정 창 기억 탭)**: `대화 기억`(기본 켜짐; 끄면 Q 에 `nomem=1`) + 안내 `켜면 같은 대화의 최근 4턴(질문은 앞 200자, 답은 앞 400자까지 자른 원문)과 더 앞선 턴의 요지(질문 앞 60자씩, 최대 10줄), 언급된 대상 목록, 답하지 못한 질문이 답변 생성을 위해 전송되고, 대화는 최근 사용한 15개만 이 PC에 최대 30일 저장됩니다. 원격 저장소로 올리지 않습니다.`, `대화 구분 전송`(기본 켜짐; 끄면 Q 에 tid/tn 을 넣지 않고 THREAD 를 보내지 않으며 RESET 은 빈 payload).
- 이전 대화 본문은 Q 로 보내지 않는다. 서비스가 이 PC 의 스레드 메모리(L1)에서 최근 4턴을 조립한다(26.1~26.2). 애드온은 미리보기에 `이전 대화 N턴 포함`(대화 기억 켜짐, N = min(그 대화의 저장 턴 수, `A.HIST_SEND_MAX`=4)) 또는 `대화 기억 끔` 을 보인다.
- 답 레코드(또는 answers 항목)에 선택 필드 `noted`(문자열 또는 문자열 목록)가 있으면 답 말풍선 아래 메타 줄에 `기억함: …`(120자). 없으면 아무것도 하지 않는다.
- **프레임**(백엔드가 맞출 형식):
  - `Q`: 기존 필드 뒤 `turn` 다음에 `tid=<8hex>`, `tn=<그 대화의 누적 질문 번호, 1부터>`, (대화 기억 끔) `nomem=1`. tid 가 없으면 백엔드는 `tid="default"`.
  - `THREAD`: `op=new;tid=<8hex>` / `op=del;tid=<8hex>` / `op=ren;tid=<8hex>;title=<≤24자, 이스케이프>`. pump 없음, 미리보기 대상 아님. 첫 실행과 이전 때는 `new` 를 보내지 않는다(백엔드는 처음 보는 tid 의 Q 에서 스레드를 만든다).
  - `RESET`: 애드온은 보내지 않는다. 서비스 쪽 처리는 호환을 위해 둔다.

## v11.0 활동 기반 타임아웃 (계약 25.4) — 새 Lua 파일 없음
- 고정 60초 GIVEUP 폐지. 우리 qid 레코드의 `status`, `hb`, `progress.n`, `steps`(개수·마지막), `facts` 개수, `answers` 개수, `el` 중 하나라도 이전에 읽은 값과 다르면 무활동 타이머 리셋. 질의 시작부터(또는 마지막 활동부터) **25초** 무활동이면: 답이 없으면 오류 말풍선 `백엔드 응답이 없습니다(서비스 확인 필요)` + `GIVEUP reason=idle`, 이미 답이 있으면 답을 두고 마침(`백엔드 응답이 없어 지금까지의 답으로 마쳤습니다`, `GIVEUP idle`). **절대 300초**에는 `GIVEUP timeout`. 취소는 언제나 가능.
- 폴링: 2, 6, 10 … 58, 62초(4초 간격), 이후 70, 78 … 294초(8초 간격), 마지막 300초. 46회라 ask 윈도우(`A.WINDOW_MULTI` 48, 프리셋/캐시 단일 12) 안이다. 판정은 폴 시각에만 하므로 무활동 오류는 마지막 활동 + 25초 이후 첫 폴에 난다. RPC 모드는 2, 5, 8, 11, 14 다음 18, 22 …(1.5초 당김 유지). medianMs 는 기록만 하고 폴링에 쓰지 않는다.
- 표시: 진행 말풍선은 0.4초마다 경과 초를 갱신한다(8초 간격 구간에도 1초 단위). 상태 줄은 `조회 중 N초 · <현재 단계 라벨>`. 레코드에 `stall` 이 있으면 `응답 대기 중 (wowdb 18초)`, 하트비트 없이 9초 이상 활동이 없으면 `백엔드 응답 대기…` 를 말풍선(주황)과 상태 줄에 보인다.
- 최종 `ok` 에 `salvaged=true` 면 말풍선 머리 `수집된 자료로 정리한 답`(주황 계열, `일부 확인된 사실만` 과 다른 색). 저장은 일반 답과 같다.

## quest_pois 지도 순회 (인게임 진단 [관찰]: NextWaypoint 계열 반환 없음, GetQuestsOnMap 만 값)
- 순서: 현재 지도 + 상위 3단계 → 같은 대륙의 지역(`C_Map.GetMapChildrenInfo(대륙, Enum.UIMapType.Zone, true)`, 결과가 없으면 하위 지도를 직접 3단계까지) → 같은 세계의 다른 대륙과 그 지역. 최대 400개 지도. 퀘스트마다 가장 작은 지도(mapType 이 큰 쪽: 지역 > 대륙)에서 찾은 핀을 채택하고 그 지도 mapID 를 레코드에 넣는다(x,y 0~1 → 0~100). 핀을 못 찾은 퀘스트는 레코드에서 뺀다.
- NextWaypoint(`wp`)/ForMap(`wpm`)은 값이 있을 때 먼저 쓰고, 없으면 순회 결과(`poi`). 6번째 칸 규칙 그대로.
- 전체 순회는 접속 후(로그인 상태 밀기, 약 10초), 퀘스트 수락·포기·완료(3초 디바운스 뒤 재수집), want 요청 때만, 최소 10분 간격. 지도 이동과 퀘스트 로그 갱신은 현재 지도 사슬만 다시 본다. 순회 결과는 세션 캐시(questID → map, x, y, rank, 시각; SV 에 저장하지 않음). 다시 본 지도에서 핀이 사라진 퀘스트와 로그에서 빠진 퀘스트는 캐시에서 버린다. 상태 수집 코루틴 안에서 돌아 프레임당 6ms 예산과 전투 중 보류를 따른다.
- `/wfa poi`: 기존 진단 + `순회(전체|현재 지도): 찾은 퀘스트 N/로그 M, 지도 K개, Xms`, `지도별 핀 상위: map:n, …`(5개). `/wfa poi all`: 강제 전체 순회를 시작하고 끝나면 요약을 출력(수집이 꺼져 있으면 보내지 않고 순회만).


## v13.4 답 서식 폴리싱 (계약 31절) — 새 Lua 파일 없음
- 답 줄 중 `· `(백엔드가 `- `, `*`, `•` 를 이것으로 통일), `1) ` 로 시작하는 줄은 항목, `[소제목] 요점` 은 머리말이다. 항목 표지는 금색, 이어진 줄은 표지 뒤 글자에 맞춘다(걸이식).
- 머리말 라벨은 금색이고 첫 줄이 아니면 위에 빈 줄 하나, 목록이 끝나고 이어지는 문장 위에도 빈 줄 하나가 들어간다. 항목 사이에는 빈 줄이 없다.
- `3골드`, `30실버`, `5코퍼` 같은 금액은 단위마다 화폐 색(링크·색 구간 안은 제외)이다.
- 색은 렌더 시점에만 붙고 저장·슬롯 텍스트는 평문이다. 불릿 글리프는 `WowAsk.BULLET`(기본 `·`)이라 게임에서 `/run WowAsk.BULLET = "•"` 로 바꿔 볼 수 있다(`•` 글꼴 지원은 `[미검증]`).
- 서식 함수가 실패하면 줄을 그대로 잇는 기존 경로로 돌아간다. 시험: `format`, `format_edge`, `format_growth`, `format_status`(오프라인 테스트 절).

## v13.11 페르소나 저장·전송과 설정 탭 (계약 38절)
저장·전송 함수는 `Core/Meta.lua` 끝, 입력 화면은 `UI/Persona.lua`(`U.buildPersonaTab(parent)`, `U.refreshPersonaTab()`)에 있고 설정 탭(`UI/Settings.lua`)이 부른다. 호칭·말투 입력칸(12/40자와 글자 수), 저장, 초기화, 샘플 버튼 줄(`A.PERSONA_SAMPLES`, 비면 줄 없음, 누르면 칸만 채움), 상태 줄('전송함' 대 '서버에 저장됨', 서버 거부 문구)이다(계약 38.9).
- 값의 원천은 백엔드 저장소 하나다(대시보드와 같은 값). 질문(`Q`)에는 싣지 않는다. 게임에서 저장하면 `PERSONA` 프레임(`op=set|clear`, `n`, `s`)을 보내고, 서버가 같은 검수를 한다. 프레임은 pump 없이 다음 질문의 pump 와 함께 나간다.
- `A.PersonaGet()` → `name, style`(거울). `A.PersonaSet(name, style)` → `true` 또는 `false, code`(`newline`, `too_long`, `empty`, `send`; 한도 `A.PERSONA_NAME_MAX`=12, `A.PERSONA_STYLE_MAX`=40, `A.Utf8Len` 기준). `A.PersonaClear()`. `A.PersonaSync(rec)` 는 `Query.lua` 가 끝난 레코드마다 부른다(`pn`/`ps` 로 거울, `pe`/`pm`/`pr` 이면 `A.Notice` 한 줄).
- 저장: `WowAskDB.persona = { name, style, pending, at, seenReject }`(거울, 원천이 아님).
- 시험: `run_tests.py --only persona`(사전 점검, 프레임 필드와 순서, Q 에 값이 없음, 거울 동기화, 거부 알림 한 번, 초기화). `persona_tab`(설정 탭: 입력칸, 글자 수, 전송함과 저장됨 구분, 거부 문구, 샘플 줄, 창 높이). `[미검증]` 목록은 `docs/11` 38.8.

## v13.7 종족 색 (계약 34절) — 새 Lua 파일 `Core/Theme.lua`
창 색을 캐릭터 종족에 맞춘다. **색 표는 `Core/Theme.lua` 한 곳**이다(진영 기본 팔레트 2개 + 종족별 강조색 + 의미 색). 창 색을 칠하는 UI 파일은 색 숫자 대신 토큰 이름(`"bg"`, `"userBorder"` …)만 쓴다. 숫자로 남은 곳은 두 종류뿐이다: 게임 툴팁 줄 색(`UI/Refs.lua`, `UI/Window.lua`, `UI/Launcher.lua` 의 하늘색 안내·회색 보조·종류별 제목)과 채팅 창 `와스크` 접두 색(`Core/Core.lua`). 둘 다 종족과 무관한 의미 색이라 옮기지 않았다.

| 구분 | 위치 | 내용 |
|---|---|---|
| 진영 기본 | `Theme.BASE.Alliance` / `.Horde` | Alliance = 얼라 공통 값, Horde = 오그리마 불꽃(바탕 `#0e0a07`, 제목 줄 `#98390c`→`#451606`, 틀 `#f0a468` `#c4672c` `#8a3f18`, 제목 `#ff9a3c`, 버튼 `#a1390d`→`#5e1d06`. 지정 `#a93c0e` 는 기본 금색 글자 `#ffd100` 대비가 4.3 이라 4.63 이 되게 조금 어둡게 했다) |
| 종족 강조 | `Theme.RACE[raceFile]` | `accent`(제목 글자, 제목 줄 선, 본인 말풍선 테두리, 선택 항목 글자, 스크롤 썸, 크기 손잡이)와 `btnHi`/`btnLo`(버튼 평소/눌림). 선택 항목 배경은 강조색을 대화 영역 색에 25% 섞어 만든다 |
| 의미 색 | `Theme.SEMANTIC` | 오류, 경고, 주의, 링크, 금·은·동, 머리말, 항목 표지, 참조 종류, 가림막, 완료 퀘스트 틴트. **종족과 상관없이 같다** |
| 웹 매핑 | `Theme.CSS` | Lua 토큰 -> CSS 변수(`--gold`, `--title`, `--link`, `--btn-hi`, `--btn-lo`, `--accent` …) |

- **선택 규칙**: 설정 `자동`(기본) = `UnitRace("player")` 두 번째 반환값(raceFile)으로 종족 팔레트, 모르는 종족이면 `UnitFactionGroup` 으로 진영 기본, 둘 다 못 읽으면(또는 비밀 값) 기본 Alliance(현재 색). 진영 공통(`얼라 공통`/`호드 공통`) = 그 진영 기본 팔레트, 종족 강조 없음. `끄기` 버튼은 없다. 저장값 `off` 는 읽을 때 플레이어 진영의 공통으로 해석하고(진영을 모르면 기본 Alliance), 저장 키 이름은 바꾸지 않는다. 호드 캐릭터는 얼라이언스 기본 색을 고를 방법이 없다. 직접 선택 = 그 종족 팔레트(바탕 진영은 그 종족의 진영, Skyborne 는 캐릭터 진영). 별칭 `Undead` = `Scourge`. 종족·진영은 월드 진입(`PLAYER_ENTERING_WORLD`)마다 다시 읽어 바뀐 때만 다시 칠한다.
- **설정**: 설정 창 `기본` 탭의 `테마 / 종족 색` 구역 버튼(현재 선택은 `[대괄호]`)이나 슬래시 `/wask 테마 [auto|공통|Alliance|Horde|Human|휴먼|…]`(`공통` = 이 캐릭터 진영의 공통)(`/wask theme …`, `/wask 종족색 …`)로 바꾼다. **고를 수 있는 것은 캐릭터 진영 안으로 제한된다**: 얼라이언스 = 자동, 얼라 공통, 얼라이언스 종족(스카이본 포함), 호드 = 자동, 호드 공통, 호드 종족(스카이본 포함), 진영을 모르면 자동뿐이다. 반대 진영 종족은 버튼이 없고 슬래시도 `이 캐릭터의 진영에서는 고를 수 없는 종족입니다.` 로 거부한다. 저장은 `WowAskDB.raceTheme`(진영 키 `Alliance`/`Horde`(= 진영 공통 팔레트), 종족 키. 자동이면 키 없음. 저장된 `"off"` 와 `"auto"` 도 읽는다). 반대 진영이거나 알 수 없는 저장값은 읽을 때만 자동으로 보고 지우지 않는다(계약 36절).
- **즉시 반영**: `A.Theme.SetSetting` -> `Theme.Reload` -> `Kit.retheme` 가 `C` 표를 새 값으로 채우고 등록된 위젯(`skin` 표, 약한 키)을 다시 칠한다. 창을 다시 열 필요가 없고 프레임은 새로 만들지 않는다. 투명 모드 알파, 선택 항목, 슬롯 글자 색은 `A.OnThemeChanged` 가 다시 그린다. 레이아웃과 글꼴 크기는 건드리지 않는다.
- **버튼 틴트**: 기본 버튼 그림(`UIPanelButtonTemplate`)을 흑백으로 만든 뒤 `btnHi`(눌림은 `btnLo`)를 곱한다. 닿는 텍스처(`Left/Middle/Right`, `GetNormal/Pushed/DisabledTexture`)만 칠하고 못 찾으면 아무것도 하지 않는다. 얼라이언스 기본 팔레트는 틴트가 없다(그림 그대로). `[미검증]` 게임에서 눈으로 확인할 것(`Theme.BTN_GAIN`).
- **색을 늘리거나 바꿀 때**: `Theme.lua` 만 고치고 `python -X utf8 tools/gen_race_palettes.py` 로 `tools/wowf_ask/themes/race-palettes.json` 을 다시 만든다(웹 대시보드·가이드가 같은 값을 쓴다). 시험 `race_theme` 이 JSON 일치, 대비비(글자 4.5:1, 선 3:1), 종족별 선택·폴백·저장값 `off` 읽기·즉시 반영·의미 색 불변을 고정한다.
- 의미 색이라서 팔레트 밖에 둔 것: 오류 말풍선, 경고, 주의, 링크, 금·은·동, 머리말, 항목 표지, 참조 종류, 완료 퀘스트 틴트. 채팅 창에 찍는 `와스크` 접두 색(`Core/Core.lua`)도 종족과 무관하다.

## v13.8 글꼴 (계약 35절) — 새 Lua 파일 없음, 새 폴더 `Fonts/`
- **기본은 전체 공통 글꼴**(게임 공통 글꼴: `GameFontNormal:GetFont()` 경로, 읽지 못하면 `STANDARD_TEXT_FONT`). 와스크 글꼴과 다른 UI 글꼴이 섞여 보이는 이질감을 피하려고 기본으로 정했다. 설정 창 `기본` 탭의 `글꼴` 구역(버튼 둘을 세로로 쌓고 기본인 전체 공통 글꼴이 위. 계약 36절)에서 `와스크 글꼴`(`Fonts/WantedSans-Regular.ttf`, Wanted Sans Regular, OFL 1.1, 대시보드와 같음, 약 2.2MB)로 바꿀 수 있다. 폴더에는 `OFL.txt`, `NOTICE.txt`(출처, 원본 sha256, 변경 내용)도 있다. 저장값은 `WowAskDB.font` 이고 `"wask"` 만 와스크 글꼴, 없음·`"game"`·그 밖의 값은 전체 공통 글꼴로 읽는다. 저장값이 없는 사용자는 앞서 와스크 글꼴을 썼더라도 구분할 수 없어 전체 공통 글꼴로 시작한다 `[관찰: 코드]`. 와스크 글꼴을 다시 고르면 `"wask"` 로 저장된다.
- **글꼴 결정은 `UI/Kit.lua` 한 곳**(`fontPaths`, `applyFont`, `setFont`). 전체 공통 글꼴은 게임 공통 글꼴 -> 글꼴 객체, 와스크 글꼴은 와스크 TTF -> 게임 공통 글꼴 -> 글꼴 객체 순으로 `SetFont` 를 시도한다. 입력창, 이름 바꾸기 입력창, 버튼 글자도 같은 경로를 쓴다. `◀ ▶` 접기 탭은 Wanted Sans 에 없는 기호라 `makeText(..., symbol=true)` 로 항상 게임 글꼴이다.
- **즉시 반영**: `Kit.setFontSetting(v)` -> `Kit.refont()` 가 등록된 글자 칸(`fonts` 약한 키 표, 크기와 대체 객체 보관)을 다시 `SetFont` 하고 `A.Layout()`, `A.OnThemeChanged()` 로 다시 배치한다. 창을 다시 열 필요가 없다. 설정 구역은 `UI/Settings.lua` 의 `buildFont(body, y)`, 슬래시는 `/wask 글꼴 [game|wask]`(`font` 도 같음, `기본` 은 game).
- **설치**: `install.ps1` 이 폴더를 junction 으로 연결하므로 `Fonts/` 가 따라간다.
- **생성과 검사**: `python -X utf8 tools/gen_addon_fonts.py --src <WantedSans-Regular.otf>`, 검사는 `--check`. 인게임 렌더링은 확인하지 못했다. 확인 항목은 계약 35.7절.

## v13.14 설정 > 라이선스 탭 (계약 39절) — 새 파일 `UI/License.lua`, `Core/LicenseData.lua`(생성)
- 설정 창 다섯째 탭. 쓰는 데이터 원천, 애드온, Wanted Sans 의 라이선스와 조건을 게임 안에서 읽는다(13개 항목, 읽기 전용). 열기: 탭 버튼, `/wfa 설정 라이선스`(별칭 `라이센스`, `license`).
- **단일 원천**: `tools/addon_licenses.json` -> `python -X utf8 tools/gen_addon_licenses.py` -> `Core/LicenseData.lua`. 검사는 `--check`(NOTICE.md 의 모든 `##` 절에 항목이 있는지, 문구가 NOTICE 에 있는지, 칸 폭, 파일 존재, 생성 파일이 최신인지). `Core/LicenseData.lua` 는 직접 고치지 않는다.
- 확인하지 못한 항목(Leatrix Maps, QuestieDB, OpenMap, forever-db)은 조건 줄에 `확인 필요` 로 쓰고 경고색으로 칠한다.
- **TOC 가 바뀌었다**(`Core\LicenseData.lua`, `UI\License.lua`)이므로 게임에서 `/reload` 만으로는 반영되지 않는다. 클라이언트를 다시 시작한다.
- 인게임 렌더링은 확인하지 못했다(`[미검증]`). 확인 항목은 계약 39.4절.

## v13.15 퀘스트 고르기 (계약 40절) — 새 파일 `UI/QuestPicker.lua`
- 입력 칸 왼쪽 `퀘스트` 버튼(폭 64)을 누르면 입력줄 위에 팝업이 열린다. 지금 퀘스트 일지에 있는 퀘스트를 **일지의 지역 헤더별**로 묶어 보여 주고(지금 있는 지역은 맨 위, `· 현재 지역`), 퀘스트 줄은 `[레벨] 이름` 이고 내 레벨 대비 난이도 색(회색, 초록, 노랑, 주황, 빨강)으로 칠한다(레벨 0 이하는 표기 없이 기본색). 하나를 누르면 **입력줄 커서 위치에 그 퀘스트의 링크**(`|c<난이도 색>|Hquest:<ID>:<레벨>|h[이름]|h|r`, 색 있는 한 덩어리)가 들어간다. 전송은 하지 않는다(질문은 이어서 쓰고 직접 보낸다). 조회 중에도 쓸 수 있다.
- **전송 글은 평문 이름**(일지에 보이는 현지화 이름). 입력줄의 링크는 `A.CleanText` 맨 앞의 `A.InputPlain`(`Core/Meta.lua`)이 이름 평문으로 바꿔 Q `text`, 질문 말풍선, 대화 제목, 미리보기에 이스케이프가 가지 않는다. 서비스는 질문 안의 `{q:ID}` 를 해석하지 않으므로 토큰은 쓰지 않는다. 퀘스트 ID 가 없으면 입력줄에도 이름 평문으로 넣는다. 일지가 주는 제목을 그대로 쓰고(접두·접미를 떼지 않는다), `|` 와 제어 문자만 공백으로 바꾼 뒤 연속 공백을 하나로 줄인다. 앞 글자가 공백이 아니면 앞에, 뒤 글자가 공백이 아니거나 뒤가 비었으면 뒤에 공백을 붙인다. 선택 영역은 대체하지 않고(글을 다시 쓰면 선택이 풀린다) 커서 위치에 끼운다. 커서가 링크 안쪽이면 그 링크 뒤에 끼운다. 질문 상한(200자)은 평문 길이로 세고, 넘으면 넣지 않고 상태 줄에 알린다(링크와 앞 공백만 들어가면 뒤 공백만 뺀다).
- **난이도 색**(`A.QuestDiffColor`): 퀘스트 ID 난이도(`C_PlayerInfo.GetContentDifficultyQuestForPlayer`, `HaveQuestData` 일 때만) → `C_QuestLog.GetTrivialRange` 가 있으면 그 녹색 범위로 `A.QuestDiffKey` → `GetQuestDifficultyColor(레벨)` → `A.QuestDiffKey`(Era 회색 표 `A.QuestGrayLevel`).
  구간은 레벨 차 +5 빨강, +3 주황, -2~+2 노랑, 그 아래 초록 또는 회색이다.
  색 값은 `Theme.SEMANTIC.questDiff`(게임 `QuestDifficultyColors` 와 같고 Questie 팔레트와는 다르다).
  구간, 순서, 근거는 계약 40.5.
- **백스페이스와 글자 수**: 입력줄 `OnTextChanged` 마다 `A.OnInputTextChanged`(`UI/Window.lua`)가 `A.InputRepair`(`Core/Meta.lua`)로 직전 글과 비교해, 바뀐 구간을 먼저 링크 경계에 맞춰 보고(링크 앞에 새 링크 넣기, 전체 선택 뒤 덮어 치기는 그대로 둔다), 링크 일부만 지워졌으면(백스페이스, Delete, 선택 지우기, 붙여 넣기) 링크 전체를 지우고 링크 안쪽에 친 글은 링크 뒤로 옮긴다.
  퀘스트를 넣는 `SetText` 는 직전 글을 미리 맞춰 두어 정리 대상이 아니다.
  `SetMaxLetters` 는 원문 상한 `A.INPUT_RAW_MAX`=1000 이고 200자는 평문 길이로 지킨다(넘게 늘면 남는 칸만큼 자르거나 되돌림).
  넣은 뒤 원문이 1000자를 넘을 퀘스트는 넣지 않고 상태 줄에 `입력줄에 퀘스트 링크가 많아 더 넣지 못했습니다` 를 보인다.
  링크 조각이 생기는 붙여 넣기는 그 링크를 통째로 버리고, `||`(친 `|`)는 한 글자로 본다.
  알려진 한계와 게임 안 확인 8항목은 계약 40.4.
  글자 수 표시 `n/200` 도 평문 길이다.
- **포커스**: 삽입 뒤 입력줄에 `SetFocus` 를 부르고 `HighlightText(0, 0)` 으로 선택을 푼 뒤(`InputBoxTemplate` 이 포커스를 얻을 때 전체를 선택하는 것을 막는다, 한 프레임 뒤 한 번 더) 커서를 삽입한 글(링크 + 뒤 공백) 뒤로 둔다(맨 끝에 넣었으면 `SetText` 가 둔 끝 위치 그대로, 중간이면 `SetCursorPosition`). 팝업을 열 때 읽어 둔 커서 위치를 쓴다(열린 동안 글이 바뀌었으면 지금 커서).
- **일지 읽기**: `State/State.lua` 의 `readQuestLog` 를 상태 수집 `quests` 와 `A.QuestLogRecords()` 가 함께 쓴다(후자는 목표 문구 호출 없음, 수집 코루틴 밖에서 부르므로 양보하지 않는다). 팝업을 열 때만 읽는다(이벤트 구독·폴링 없음). 일지가 비면 `진행 중인 퀘스트가 없습니다` 한 줄. **접힌 지역**: 클래식 계열은 접힌 지역 헤더 아래 퀘스트를 열거하지 않을 수 있어(`[미검증]`), 접힌 헤더가 하나라도 있으면(`GetInfo` 의 `isCollapsed`, 구형 `GetQuestLogTitle` 5번째 반환) 팝업 맨 아래에 흐린 두 줄 `접힌 지역이 있습니다. 퀘스트 일지에서 펼치면 더 보입니다` 를 보이고(팝업 높이와 보이는 줄 수에 포함), 제목의 `N개` 는 열거된 퀘스트만 센다. 일지 상태를 바꾸는 호출(`ExpandQuestHeader` 등)은 쓰지 않는다. 인게임 확인: 일지에서 지역을 접어 둔 채 팝업 열기.
- **높이**: 줄 22. 창 높이에서 입력 줄·제목 줄을 뺀 만큼(최소 3줄)만 보이고 넘치면 휠로 넘긴다(`휠로 넘기기`). 기본 창 26줄, 최소 창 약 17줄.
- **닫기**: 줄 선택, 바깥 클릭(창 전체를 덮는 투명 받이), 버튼 다시 누름, ESC(입력줄 포커스 중이면 입력줄 `OnEscapePressed` 가 팝업만 닫는다. 포커스가 없으면 팝업이 열린 동안만 메인 창을 `UISpecialFrames` 에서 빼서 ESC 한 번에 팝업만 닫고, 닫히면 다음 프레임에 되돌린다), 설정 창·삭제 확인 팝업 열림, 투명 모드 켜짐(버튼도 숨음), 창 닫힘.
- 새 층 `picker`(DIALOG 46: 받이 +0, 팝업 +1, 줄 +2), 색은 `Theme` 토큰만(`panelBg`, `border`, `title`, `text`, `dim`, `accent`, `sel`, `SEMANTIC.questDiff`). 설정 탭 옵션은 없다(항상 표시).
- `UI/QuestPicker.lua` 가 로드되지 않아도 창은 만들어지고 `퀘스트` 버튼과 팝업만 빠진다(`Window.lua` 의 `qpCall`).
- 시험: `python -X utf8 dev/WowAsk/tests/run_tests.py --only quest_picker`, `--only quest_tag`(난이도 구간, 링크 문자열, 평문 변환, 정리 함수, 200자, 전송 글). 게임 안 동작(입력줄 포커스, 커서 위치 단위, ESC, 입력줄의 링크 그리기, 클라이언트의 링크 백스페이스)은 `[미검증: 게임 내 확인 전]`, 확인 항목은 계약 40.4절과 40.5절.

## 입력줄: 결과 넣기와 여러 줄 (계약 50절) — 새 파일 `UI/InputLink.lua`
- **Alt+왼쪽 클릭**(맥은 Option+클릭, 칩·본문 링크): 참조(아이템, 퀘스트, 지역, NPC, 기술)를 입력줄 **커서 위치**에 링크로 넣는다(`A.OnRefActivate` → `A.InsertRef`). 다른 수정 키와 겹치지 않게 Alt 하나만 쓴다: Shift+클릭은 퀘스트 지도 바로가기이고, 맥의 Ctrl+클릭은 오른쪽 클릭으로 바뀐다. 그냥 왼쪽 클릭은 기본 동작(퀘스트 보기, 지도), 오른쪽 클릭은 지도(좌표가 있는 퀘스트)이며 Alt 가 같이 눌려도 넣지 않는다 `[미검증: 맥]`.
- **링크 형식**: `|c<색>|H…|h[이름]|h|r` 한 덩어리. 아이템은 `GetItemInfo` 링크(품질색)·기술은 `GetSpellLink`, 못 얻으면 `Theme.SEMANTIC.ref` 색의 `|Hitem:id|h`, `|Hspell:id|h`, NPC·지도는 `|Hwfa:g|m:id|h`, 퀘스트는 난이도 색 `|Hquest:id:lv|h`. 퀘스트 고르기와 같은 삽입(`A.InputInsert`)을 쓰므로 앞뒤 공백, 글자 수(이름 평문 200자), 지울 때 통째로 사라짐(`A.InputRepair`)이 같다. 전송 글은 이름 평문이다(id 는 서비스로 가지 않는다).
- **커서 위치**: 퀘스트 팝업이 열릴 때 읽어 둔 위치 > 포커스가 있으면 지금 커서 > 마지막으로 적어 둔 위치(`OnCursorChanged`, `OnEditFocusLost`, 글이 그대로일 때) > 맨 끝. 칩을 눌러 포커스가 풀려도 마지막 위치에 넣는다 `[미검증: 클라이언트]`.
- **여러 줄**: 입력 칸은 여러 줄 EditBox(`SetMultiLine`, 템플릿 대신 와스크 테두리)다. **Enter = 전송, Shift+Enter = 줄바꿈**. 숨긴 글자로 줄 수(줄바꿈 + 자동 줄바꿈)를 재서 줄 수만큼 높이가 자라고(최대 `A.INPUT_MAX_LINES` 8줄, 대화 영역은 최소 120 남긴다) 대화 영역·칩·미리보기·퀘스트 팝업이 그만큼 올라간다. 전송 글은 줄바꿈을 공백으로 바꾼 한 줄이다.
  클라이언트가 Enter 를 글에 줄바꿈으로 넣는 경우(Shift 없이 한 글자 줄바꿈이 들어옴)는 되돌리고 전송하고, `OnEnterPressed` 만 오는 경우는 Shift+Enter 에서 다음 프레임에 줄바꿈을 직접 넣는다 `[미검증: 어느 쪽인지]`.
- 새 TOC 파일 `UI/InputLink.lua` 는 `/reload` 만으로는 로드되지 않는다(클라이언트 완전 재시작). 시험: `run_tests.py --only input_link`, `--only input_multiline`.

## 입력줄 이름 추천 (계약 51절) — 새 파일 `Core/NameSearch.lua`, `UI/Suggest.lua`
- 입력줄에 두 글자 이상 치면 입력이 멈춘 뒤 입력줄 위에 `[퀘스트] 이름`, `[NPC] 이름`, `[기술] 이름`, `[지역] 이름` 후보(최대 10줄)가 뜬다. 위/아래로 고르고 **Tab 이나 클릭**으로 친 단어를 링크로 바꾼다. ESC 는 추천만 닫는다. 끄기: `/wfa 추천 off`.
- 이름표 `Data/Names_*.lua` 는 서비스와 같은 로컬 DB 에서 뽑는 빌드 산출물이다(git 미추적). 만들기: `python -X utf8 tools/gen_name_index.py`(zip 빌드·dev 배포·시험이 알아서 부른다). 새 TOC 파일이므로 클라이언트를 완전히 다시 켠다.

## v13.16 설정 > 정보 탭, 기본 탭의 서비스 연결 (계약 41~42절) — `Core/Info.lua`, `UI/InfoTab.lua`
- 설정 창 탭은 7개다(기본, 페르소나, 연동, 알림, 기억, 라이선스, 정보). 정보 탭 열기: 탭 버튼, `/wask 설정 정보`(별칭 `info`). `/wask 설정 설치` 는 알 수 없는 탭 안내가 된다.
- **정보 탭**: 이름, 버전(`A.VERSION`), 개발자 이메일, GitHub 저장소, CurseForge. 값은 `Core/Info.lua` 의 `A.INFO` 한곳이다. 이메일과 주소는 읽기 전용 복사용 입력칸(눌러서 Ctrl+C, `UI/Kit.lua` 의 `K.lockEdit`/`K.setLocked`)이고, 주소가 http 로 시작하지 않으면 글자만 보인다(저장소는 `준비 중`, CurseForge 는 `아직 없음`). 저장소 주소는 `https://github.com/whyjp/wow-ask` 이고 CurseForge 주소는 `https://www.curseforge.com/wow/addons/wowask` 이다(`curseUrl`. 설치 안내 원천 `tools/site/install_steps.json` 의 addon 단계 `link.url` 과 같은 값이며 시험이 확인한다).
- **기본 탭 맨 아래 `서비스 연결` 구역**(`UI/Settings.lua`, 구역 목록 `A.SettingsBasicSections` 의 `service`): 상태 글 한 줄(`연결됨. 마지막 응답: …`, `연결 안 됨. …`, `확인 중. …`, 판정은 v13.16 과 같은 `A.ServiceConn()`)과 `설치 방법` 버튼.
  버튼을 누르면 옆의 읽기 전용 입력칸(`K.lockEdit`)에 랜딩 페이지 주소(`A.INFO.landingUrl` = `https://whyjp.github.io/wow-ask/`)가 포커스와 전체 선택을 받은 채 나타나 Ctrl+C 로 복사한다(게임 안에서는 링크를 열거나 클립보드에 쓸 수 없다).
- 서비스 응답 상태가 바뀔 때만 상태 글을 다시 쓴다(`A.RefreshServiceStatus`).
  주소 입력칸은 다시 쓰지 않아 선택이 풀리지 않는다.
- **경로는 보이지 않는다**: 설치 폴더와 DB 파일 경로에는 Windows 사용자 이름이 들어갈 수 있다.
  서비스는 슬롯 레코드에 `ipath`, `dbpath` 를 싣지 않는다.
  애드온도 읽지 않고 `A.state.svc` 에 두지 않으며, 슬롯을 읽을 때(`A.LoadSlot`) 전역 `WowAskSlotData` 의 모든 레코드에서 두 필드를 지워 `A.state.result` 에도 남지 않는다.
- 설치와 제거 방법(준비물 uv·claude, CurseForge 애드온, `uv tool install wow-ask`·`wask install`, `와스크` 아이콘 실행, 제거 `wask uninstall`·`uv tool uninstall wow-ask`)은 랜딩 페이지 2절에 있다. 개발 체크아웃 설치는 저장소의 `CONTRIBUTING.md` 에 있다.
  원천은 `tools/site/install_steps.json` 이다.
- 기본 탭 본문 높이 370(닫기 줄 포함), 설정 창 406.
  최소 창(520)에서 제목 줄 64 를 더해도 들어간다.
- 인게임 확인 항목은 계약 42.5절이다(`[미검증: 게임 내 확인 전]`).

## v13.0 퀘스트 제목 수집 COLLECT (계약 27절) — 새 파일 `Query/Collect.lua`
- 백엔드가 요청하는 **고정 수집 루틴**이다(전용 동사 COLLECT, 슬롯 레코드 `status="collect"`). 임의 API 실행 통로가 아니고 일반 RPC 규칙(`Rpc.lua`, `Request*` 거부)은 그대로다. 호출 API 는 `C_QuestLine.RequestQuestLinesForMap`, `GetAvailableQuestLines`, `GetQuestLineQuests`, `C_QuestLog.GetQuestsOnMap`, `RequestLoadQuestByID`, `GetTitleForQuestID` 6개뿐(`A.COLLECT_API` 하드코딩, 존재 검사 뒤 `pcall`).
- 흐름: HELLO 뒤 `A.CollectSchedule()` 가 12초/10분/30분에 `CP` 프레임(수집 확인, 슬롯 1~2칸)을 보내고, 백엔드 응답에 `maps`(≤40)가 있으면 지도마다 요청 → 읽기 → 제목 `nil` 은 `RequestLoadQuestByID` 최대 3회 → `QT`(제목 조각 ≤2800바이트)·`QS`(진행) 프레임으로 스트리밍한다. 질문 중·전투 중·로딩 화면·월드 진입 8초 동안은 호출하지 않고 일시 중지한다. 지도 20초, 전체 600초 한도.
- **읽는 것**: `questID`, `questName`, `questLineID`, `questLineName`(퀘스트라인 목록)과 `questID`(지도 퀘스트)뿐. 진행·완료·로그·좌표는 읽지도 보내지도 않는다.
- 슬래시: `/wfa collect`(상태), `/wfa collect off`/`on`(설정 `collect`, 기본 켜짐, 끄면 CP 도 안 보냄). HELLO 선택 필드 `col=1`(caps 문자열은 그대로).
- **새 Lua 파일이므로 TOC 파일 목록이 바뀐다: 최초 1회는 `/reload` 가 아니라 클라이언트를 다시 시작해야 한다.** 이후 수정은 `/reload`.
- 시험 훅: `MockWoW(collect_poll=False)` 가 기본이라 기존 시나리오는 자동 CP 를 보내지 않는다(`A.COLLECT.CP_DELAYS = {}`).
`docs/11-mvp-contract.md`(v1.1 자유 질문·메타, v1.2 적응형 폴링·슬롯 복구, v1.3 이 클라이언트에서 검증된 API 근거 포함)를 구현한 MVP 애드온이다. 현재 캐릭터 기준으로 "추천 사냥터", "다음 레벨 성장", 자유 질문을 백엔드(`tools/wowf_ask`)에 보내고, LoD 슬롯 애드온(`WowAskSlotNNN`)으로 답을 받아 표시한다. PoC 애드온(WowfProbe)의 검증된 코드(C_Log 래퍼, pump, 이스케이프, 타이머 대체, mock)를 단순화해 옮겼으며, WowfProbe에 의존하지 않는다.

## 외부로 나가는 정보 (사용자 고지)
**데이터 흐름 요약.** 와스크는 개발자 서버를 운영하지 않으며 개발자나 분석·광고 서버로 데이터를 보내지 않습니다(텔레메트리, 분석, 계정 없음). 질문을 처리하려고 내 PC의 Claude(구독 로그인)가 질문과 캐릭터 정보 일부를 Anthropic으로 보내고, 웹 조회 때 검색어가 외부로 나갑니다. 캐릭터 상태와 기억은 내 PC에만 저장됩니다. 외부 통신 목적지의 전체 표와 근거는 [docs/privacy.md](../../docs/privacy.md)에 있고, 이 내용은 설정 > 정보 탭의 데이터 안내 카드(`A.PRIVACY_NOTE`)로도 보인다.

`claude -p`(Anthropic API)와 웹 검색으로 전달되는 정보:
- 종족, 진영, 직업, 레벨
- 위치·상태(항상 보낸다. 게임이 값을 주지 않으면 그 항목만 빠지고, 프레임이 3500바이트를 넘으면 착용 아이템, 퀘스트, 전문기술 순으로 줄인다): 지역과 하위 지역, 지도 ID와 좌표, 경험치(%와 현재/필요 값), 미사용 특성 수, 전문화, 파티 형태(솔로·파티·공격대), 전투 중 여부, 전문기술 이름과 숙련도, 퀘스트 로그의 퀘스트(ID, 레벨, 완료 여부, 제목 30자, 최대 15개), 평균 장비 레벨, 착용 아이템 ID
- 사용자가 쓴 질문
- 저장된 플레이어 상태 중 모델이 도구로 읽은 것(아래 문단, 계약 17절)
- 게임 API 호출 결과(허용 규칙을 통과한 읽기 전용 API만, 설정 `게임 API 호출 허용`, 기본 켜짐, 계약 18절)

Q 메타(위 목록)에는 캐릭터명, 서버명, 길드, 파티원 이름, 골드, 가방·은행 인벤토리, 채팅, 계정 정보가 없다. 위치·상태 정보는 켜고 끄는 옵션 없이 항상 보낸다. 창의 `전송:` 미리보기 줄이 실제 전송 내용과 같은 테이블에서 만들어진다.

저장된 플레이어 상태(`STATE`, 계약 17절)는 따로 보낸다. 게임 API로 얻는 게임 데이터 카테고리는 골드(`money`), 가방(`bags`), 화폐(`currency`)를 포함해 모두 기본 켜짐이다. 근거는 사용자 결정(게임 데이터의 LLM 질의는 사용자 동의로 간주)이다. 이 데이터는 이 PC의 로컬 백엔드에만 저장하고 원격 저장소로 올리지 않으며, 답을 만들 때 모델이 `player_state` 도구로 읽는다. 기억 탭에서 카테고리별로 끌 수 있다. 계정 ID, GUID 원문, 인증 정보, API 키, 캐릭터명, 서버명, 길드, 파티원 이름, 채팅은 어느 카테고리도 읽거나 보내지 않는다 `[관찰]`(`State/State.lua` 수집기 22개 확인. 캐릭터는 GUID의 FNV-1a 해시 `pid`로만 구분).

설치 경로와 DB 경로(`ipath`, `dbpath`, 계약 41.5)는 서비스가 슬롯 레코드에 싣지 않고, 애드온은 읽지 않으며 게임 화면에도 보이지 않는다(계약 42.3절). 이 값은 Anthropic API, 웹 검색, 로그, 저장소로 나가지 않는다.

## 파일
| 파일 | 역할 |
|---|---|
| `WowAsk.toc` | Interface 16001, `SavedVariables: WowAskDB`, 모든 파일 선언 |
| `Core/Core.lua` | 안전 접근, 시계, 이스케이프, `Emit`(WFA 프레임), `Pump`(14×3900), 타이머(C_Timer, 없으면 OnUpdate), UI 층 순서(층 표 `A.Z`, `A.ApplyZ`/`A.ReapplyZ`, 정식·dev 가 함께 로드될 때의 묶음 순서: 전역 등록부 `WaskZOrder`, `A.ZRaise`) |
| `Core/BuildInfo.lua` | **생성 파일**(`python -X utf8 tools/gen_build_info.py`, 검사 `--check`). `A.BUILD` = TOC 와 적재 파일 내용 해시 앞 7자. 설정 > 정보 탭 버전 줄(`0.0.1 · 빌드 a1b2c3d`)과 HELLO `bld` 필드. 애드온 코드를 바꾸면 다시 만든다 |
| `Core/Theme.lua` | 색 표 한 곳(진영 기본 2 + 종족 강조 + 의미 색), 종족·진영 선택 규칙, 변경 알림(`A.Theme`) |
| `Core/Meta.lua` | 질의 수집(`CollectQuery`), Q 필드 생성, 3500바이트 맞추기(`FitQuery`), 한국어 미리보기 |
| `Core/Info.lua` | 정보 탭 값 `A.INFO`(이름, 개발자, 저장소·CurseForge 주소, 기본 탭 `설치 방법` 버튼의 랜딩 페이지 주소 `landingUrl`)와 데이터 안내 `A.PRIVACY_NOTE`. 값을 바꿀 때 고치는 곳 |
| `Core/Integrations.lua` | 외부 애드온 연동 어댑터(`A.Integrations`). 갓존슨 어댑터: 지도 버튼 클릭 시 표준 웨이포인트 뒤에 `GJCompanion.NavigateMapLocation` 호출, `/wask gj`. Questie 어댑터(갓존슨이 없거나 꺼졌을 때): 퀘스트 버튼 클릭 시 `C_QuestLog.AddQuestWatch`, `/wask questie`. Leatrix Maps 는 감지만(`/wask leatrix [on|off]` 저장, 효과 없음). 설정 화면은 `UI/Settings.lua`. 계약은 `docs/31-godjohnson-integration.md` |
| `Query/Query.lua` | 슬롯 API, 시작 시 슬롯 스캔, HELLO, 질의·적응형 폴링·GIVEUP, history/medianMs, reloadProbe |
| `Chat/Chat.lua` | 대화 스레드(v10.0)와 메시지 모델(user/bot/pending/error), 스레드별 턴 10개 저장·복원 |
| `Chat/Refs.lua` | 참조 토큰 `{s:ID}/{i:ID}/{q:ID}` 치환, 한글 이름 해석(비동기), NAMES 프레임, 이름 사전 |
| `State/State.lua` | pid, 상태 카테고리 수집기(퀘스트 일지 읽기 `readQuestLog` 는 `A.QuestLogRecords` 로도 쓴다), STATE 프레임, 이벤트 버전, 접속 밀기, want, 비행 경로 누적 |
| `Query/RpcDeny.lua` | **생성 파일**(`python -X utf8 tools/wowf_ask/gen_rpc_deny.py`, 입력 `data/ask/api/deny_extra.json`). R10 대체 거부 목록(`WowAsk.RPC_DENY`). TOC에서 `Query/Rpc.lua` 앞 → 게임 재시작 필요 |
| `Query/Rpc.lua` | 게임 API 프록시 실행기: 허용 규칙, `_G` 해석, 인자 검증, JSON 직렬화, RPC 프레임 |
| `UI/Kit.lua` | UI 공용 도구(`call`, `makeFrame`, `makeButton` …), 크기 상수, 색 표 `C`(값은 `Theme` 에서), 테마 변경 때 다시 칠하는 `skin`/`retheme`, `A.ui`/`A.ui.kit` |
| `UI/Drag.lua` | 창·아이콘 이동과 크기조절을 커서 델타로 직접 구현(`A.DragBegin/DragTick/DragEnd`), 화면 보정(`A.ClampPos`), `/wask dragdebug` |
| `UI/Window.lua` | 창 골격(헤더, 입력 줄, 상태 줄, 크기 조절), 레이아웃(`A.Layout`, `A.ChatRect`), `A.Refresh`, 열기·전송 핸들러 |
| `UI/Bubbles.lua` | 말풍선 생성·측정·배치(`A.LayoutChat`), 진행 말풍선 |
| `UI/Wrap.lua` | 답 줄 서식(v13.4): 항목·번호 표지 색, `[소제목]` 머리말 색과 위 간격, 금액 색, 들여쓰기 단계와 걸이식 줄바꿈(v13.2) |
| `UI/Refs.lua` | 참조 버튼, 본문 링크, 툴팁, 퀘스트 상태 아이콘·지도 바로가기 |
| `UI/Scroll.lua` | 대화 스크롤과 스크롤바, 대화 변경 알림 |
| `UI/Launcher.lua` | 실행 아이콘 |
| `UI/Memory.lua` | 기억 탭 본문(`A.BuildMemoryTab(body)`, 설정 창이 만든 프레임에 채운다). 기억 탭은 설정 창의 탭으로만 열린다(제목 줄에 기억 버튼은 없다. 탭 버튼 또는 `/wask 설정 기억` = `A.ToggleSettings("memory")`) |
| `UI/License.lua` | 라이선스 탭 본문(`A.BuildLicenseTab(body)`, 설정 창이 만든 프레임에 채운다). 한 번에 4항목, 휠과 이전/다음으로 넘김, 출처는 읽기 전용 입력칸(복사용). 항목은 `Core/LicenseData.lua`(생성 파일) |
| `UI/InfoTab.lua` | 정보 탭 본문(`U.buildInfoTab(parent)`), 읽기 전용 복사용 입력칸 |
| `UI/Usage.lua` | 구독 사용량 한 줄(입력 줄 아래, 상태 줄 위). `A.NoteUsage(rec.usage)` 가 받은 값을 검증해 `S.usage`·`WowAskDB.usageLast` 에 두고, 줄(`제공자 / 모델 / 추론단계 / [막대] NN%`)과 툴팁(창별 사용률·리셋까지 시간·몇 분 전 값)을 그린다. 계약 docs/11 46절 |
| `UI/Ghost.lua` | 투명 모드(읽기 전용) |
| `UI/Threads.lua` | 좌측 스레드 패널, 접기 탭, 확인 팝업(대화 삭제, 게임 리로드 `A.ConfirmReload`), 이름 바꾸기 |
| `UI/QuestPicker.lua` | 입력 칸 왼쪽 `퀘스트` 버튼과 보유 퀘스트 팝업(지역 헤더별), 선택하면 입력줄 커서 위치에 퀘스트 링크 삽입(`A.QuestPickerName/Groups/Compose/Insert/Label`, `A.QuestDiffKey/QuestDiffColor/QuestLinkMake`, `A.OpenQuestPicker`) |
| `Query/Select.lua` | 구독·모델 선택의 프로토콜 쪽: `SEL` 프레임 보내기(`A.SelRequest`), 예약 슬롯 읽기(2초, 다음 칸 +3초), 응답 레코드 `status="sel"` 검증(`A.SelClean`·`A.NoteSel`), 보내기 전 확인(`A.SelCanSend`), 60초 캐시·60초 쉼, `WowAskDB.selLast`. 계약 docs/11 47절 |
| `UI/SelectMenu.lua` | 사용량 줄 이름 글 위의 투명 트리거(`▼`)와 선택 팝업(왼쪽 구독 열·오른쪽 모델 단계 열(읽기 전용)·아래 안내 한 줄). 보기 모델 `A.SelMenuModel`, 구독 고르기 `A.SelPick(rid)`. 블리자드 메뉴 API 를 쓰지 않는 자체 프레임 |
| `Core/Main.lua` | 이벤트, 슬래시 명령 |
| `tests/` | lupa mock + 가짜 백엔드 + 시나리오 테스트 |

## 사용
- 이 애드온은 갓존슨 애드온과 연동에 최적화되어 있습니다. 갓존슨이 켜져 있으면 지도 버튼({m}, NPC, 좌표가 있는 퀘스트)을 눌렀을 때 갓존슨 길안내도 함께 켠다. `/wask gj` 로 감지 상태 확인, `/wask gj off|on` 으로 끄고 켠다(기본 켜짐). 갓존슨이 없어도 와스크는 그대로 동작한다.
- 갓존슨이 없거나 꺼져 있고(`/wask gj off` 포함) Questie 가 활성이면, 로그에 있는 퀘스트 버튼을 누를 때 퀘스트 로그 추적에 추가(`C_QuestLog.AddQuestWatch`)해 Questie 가 따라오게 한다(추적창이 켜져 있으면 추적창, 꺼져 있으면 지도 핀만 갱신). 이미 추적 중이면 `· Questie 추적 중`으로 표기한다. 추적은 갓존슨처럼 하나씩 전환된다: 와스크가 추가한 이전 퀘스트는 다음 추적 때 해제하고, 사용자가 원래 추적하던 퀘스트는 건드리지 않는다. 사용자 추적 목록이 바뀌므로 `/wask questie off` 로 끌 수 있다(기본 켜짐). 갓존슨이 퀘스트를 따라가는 동안에는 이 연동을 하지 않지만, 갓존슨이 `IsOriginalAddonActive("Questie")` 참으로 SuperTrack 을 따라가지 않을 때는 Questie 가 이어받는다. Leatrix Maps 는 연동할 공개 인터페이스가 없어 감지만 하고 `/wask leatrix on|off` 는 저장되지만 효과가 없다. 근거와 한계는 `docs/31-godjohnson-integration.md` 5절.
- **설정 창(탭)**: 제목 줄 `설정` 버튼 또는 `/wask 설정`(`/wask options`)으로 연다. 탭 7개 `기본`(종족 색, 글꼴, 서비스 연결과 `설치 방법` 버튼, 구역 목록 `A.SettingsBasicSections`), `페르소나`(연결 함수 `U.buildPersonaTab(parent)`, 내용 높이 상한 384, 오류 시 만들던 상자를 숨기고 안내 한 줄. 없으면 `페르소나 설정은 준비 중입니다`), `연동`, `알림`(`UI/Settings.lua`, 계약 48절), `기억`, `라이선스`(`UI/License.lua`, 계약 39절), `정보`(계약 41절). 설치 탭은 없다(계약 42절). 닫았다 열면 `기본` 탭이다. 기억은 제목 줄에 버튼이 없고 설정 창의 `기억` 탭이나 `/wask 설정 기억` 으로 연다(`/wask 설정 [기본|페르소나|연동|알림|기억|라이선스|정보]`). 계약 36절. 연동 탭: 갓존슨, Questie, Leatrix Maps 세 행이 있고 각 행은 체크박스(켜기/끄기), 감지 상태(미설치 / 설치됨, 꺼져 있음 / 활성 / 준비 중 / 지원 안 함 사유 + 연동 켜짐·꺼짐), 한 줄 설명이다. 애드온이 없거나 꺼져 있어도 미리 설정할 수 있고 값은 `WowAskDB.integrations.<godjohnson|questie|leatrix>`(없으면 켜짐)에 저장돼 나중에 애드온이 켜지면 적용된다. 슬래시 `/wask gj|questie|leatrix [on|off]` 와 같은 저장소·함수를 쓴다. Leatrix Maps 는 연동할 기능이 없어 '효과 없음'으로 표시한다. 구현은 `UI/Settings.lua`.
- `/wowfask` 또는 `/wask`: 창 열기/닫기. 화면 오른쪽의 `WA` 버튼으로도 연다(드래그로 이동하며 위치는 SV에 저장된다).
- `/wask hunt`, `/wask growth`: 프리셋 질의. `/wask cancel`: 조회 취소(GIVEUP cancel). `/wask status`: 상태 출력.
- `/wask dragdebug [on|off]`: 창 이동·크기조절 진단 출력(꺼짐이 기본, 저장 안 함). 아래 `창 이동·크기조절` 항목 참고.
- `/wask 크기 [소|중|대|다음]`(별칭 `/wask scale`): 창 크기 단계. 값 없이 치면 현재 단계와 사용법을 보여 준다. 제목 줄 크기 버튼(`100%` 형식)과 같다(아래 `창 크기 단계`).
- `/wask ghost`(별칭 `/wask 투명`): 투명 모드 토글(반투명 + 클릭 통과), `/wask ghost 0.3` 투명도 지정. 아래 `투명 모드` 항목 참고.
- 창 구성:
  - 캐릭터 정보, 프리셋 버튼 2개, 질문 입력 칸(Enter 또는 `질문하기`), 전송 미리보기를 펼치는 `i` 버튼
  - 전송 미리보기, 상태 줄, 결과 3줄, 출처·신뢰도·캐시 표시, `슬롯 남음 N/256`, `닫기`
- 남은 슬롯이 전체(256)의 10% 미만(25 이하, `A.SlotLow`)이면 상태 줄에 `(부족)` 강조가 붙고, 슬롯 글 오른쪽에 글자 없는 새로고침 아이콘(24x24, 게임 내장 텍스처 `Interface\Buttons\UI-RefreshButton`, 없으면 글자 `R`)이 나온다. 마우스를 올리면 툴팁 `채팅 슬롯 소진: 클릭하면 게임을 리로드합니다 (남음 n/256)`(영문 `Chat slots low: click to reload the game (n/256 left)`)와 남은 슬롯·확인 안내가 뜬다. 0개일 때도 같은 아이콘 하나다. 아이콘은 전투 중 어둡고 비활성이며(툴팁에 이유), 눌러도 바로 리로드하지 않는다: 공통 리로드 확인 팝업(`A.ConfirmReload`)이 `이 기능은 게임을 리로드합니다` 경고를 보이고, `리로드`를 눌러야 `ReloadUI()`를 부른다(취소와 ESC 는 아무것도 하지 않는다). 전투 중이거나 질문 조회 중이면 팝업의 `리로드`가 꺼지고 이유가 붙는다. 설정 > 기본 > 언어의 `지금 다시 불러오기`도 같은 팝업을 거친다.

## 전송 (계약 2~3절)
- **프레임 형식**: `WFA|1|<sid>|<seq>|<kind>|<payload>`.
  - `sid`는 로드마다 새로 만드는 8자 영숫자다.
  - `seq`는 PUMP를 포함해 1부터 증가한다.
- **pump**: `HELLO`와 `Q` 직후에만 보낸다. 14줄이며, 각 줄은 `WFA|1|<sid>|<seq>|PUMP|n=<i>;pad=xxx…` 형식이고 **payload(`n=…;pad=…`)가 정확히 3900바이트**다.
- **보내는 프레임**:
  - `HELLO`: 첫 `PLAYER_ENTERING_WORLD` 2초 뒤. 필드는 `build`, `slots=256`, `ver`, `slots_loaded`, `t_epoch`. 이전 세션 기록이 있으면 `reload_before`, `reload_after`를 더한다.
  - `Q`: 기본 필드 `qid`(질의 ID `<스레드 코드>-<일련번호>`, 예: `K7R4XQ-001`, 계약 28절), `intent`, `race`, `faction`, `class`, `level`, `locale`, `slot`, `t_epoch`. 여기에 `text`(ask일 때)와 메타 필드가 붙는다.
  - `GIVEUP`: `qid`, `reason`(`timeout`/`slots`/`cancel`).
- **메타 필드**: zone, subzone, mapid, x, y, xp, xpc, xpm(현재 경험치와 이번 레벨 필요 경험치, 정수 짝, v13.5), talents, spec, group, combat, profs, quests. 값이 없거나 불확실하면 필드를 생략한다(빈 문자열도 보내지 않는다). 프레임이 3500바이트를 넘으면 quests, profs, text 순으로 줄인다.

## 퀘스트 보기, 본문 링크, 스크롤바 — 새 Lua 파일 없음
- **본문 링크**: 토큰을 `|Hwfa:<k>:<id>|h<아이콘> |cff..[이름]|r|h`로 바꿔 버튼과 같은 색의 대괄호 하이퍼링크로 보인다(plain text 이름이 남지 않는다).
  - 도우미 말풍선 프레임에 `EnableMouse` + `SetHyperlinksEnabled(true)`를 켜고 `OnHyperlinkClick`/`OnHyperlinkEnter`/`OnHyperlinkLeave`를 단다. 갓존슨이 이 빌드에서 같은 방식을 쓴다. FontString은 클릭을 받지 못한다.
  - 왼쪽 클릭은 버튼 클릭과 같은 동작이고, 마우스를 올리면 버튼과 같은 툴팁이 뜬다. `wfa:`가 아니거나 형식이 틀린 링크와 오른쪽 클릭은 무시한다.
- **참조 버튼**: 모든 refs가 refs 순서대로 버튼을 가진다(퀘스트, NPC `지`, 아이템, 기술).
- **퀘스트 보기**: 로그에 있는 퀘스트(`C_QuestLog.GetLogIndexForQuestID` 또는 `WowAskDB.questIds`)를 클릭하면 `QuestMapFrame_OpenToQuestDetails(id)`(로그/지도 퀘스트 상세 열기, pcall) 다음 `C_SuperTrack.SetSuperTrackedQuestID(id)`를 부른다.
  - 상태 줄 알림은 `퀘스트 보기: 이름`이다.
  - 열기 함수가 없으면 추적만 하고(`퀘스트를 추적합니다`), 둘 다 없으면 안내만 띄운다.
  - 비전투·사용자 클릭일 때만 동작한다. 블리자드 지도 함수를 애드온이 부르면 taint 위험이 있어 전투 중에는 부르지 않는다.
  - caps `ql`은 `QuestMapFrame_OpenToQuestDetails`가 있는지다.
- **퀘스트 목표 좌표**: refs의 q 항목에 `map/x/y/loc`가 있으면 `A.CopyRefs`가 함께 복사한다(16개 한도는 그대로).
  - 버튼은 하나뿐이다. 왼쪽 클릭은 퀘스트 보기이고, **오른쪽 클릭이나 Shift+왼쪽 클릭은 목표 위치 지도**다(NPC와 같은 경로: 웨이포인트 → OpenWorldMap → 좌표 출력, 전투 중 거부). 버튼은 `RegisterForClicks("LeftButtonUp","RightButtonUp")`로 오른쪽 클릭을 받는다.
  - 본문 링크의 오른쪽 클릭도 같다. 진행 중이 아닌 퀘스트에 좌표가 있으면 왼쪽 클릭도 지도다.
  - 툴팁에 `목표 위치: <C_Map.GetMapInfo(map).name> (x, y) · 출처: 게임 클라이언트`(`loc=="game"`)를 붙인다. `loc=="local"`이면 `· 자료: <dx>`(서비스가 DB 필드로 만든 출처), `wowdb`이면 `· 출처: wowdb`다.
- **종류별 아이콘·색(한 표)**: `A.KIND_ICON`(q 는 상태별이라 `A.QUEST_STATE_ICON` 이 대신한다, g `GossipFrame\GossipGossipIcon`, m `Icons\INV_Misc_Map_01`, 모두 갓존슨이 이 빌드에서 쓰는 경로)과 색(Chat/Refs.lua 의 `COLOR`: 기술 파랑, 아이템 품질 색, 퀘스트 노랑, NPC 주황, 지도 지점 청록)을 버튼, 본문 링크, 툴팁 머리(아이콘 접두)가 함께 쓴다. NPC 종류별(v13.6)은 `A.NPC_KIND` 가 더한다.
  - **NPC 종류 아이콘(계약 33절)**: refs 의 `nk`(boss, flight, inn, bank, trainer, vendor)에 따라 `A.NPC_KIND[nk].icons` 후보 중 클라이언트에 있는 첫 경로를 쓴다(`A.TextureUsable`, 숨은 텍스처 `SetTexture` 가 false 면 없는 것). 보스는 해골(`UI-TargetingFrame-Skull`, 없으면 `INV_Misc_Bone_Skull_02`)과 붉은 주황 이름. 후보가 모두 없거나 `nk` 가 없으면 대화 말풍선이다. 버튼, 본문 링크, 툴팁 머리는 모두 `A.KindIcon(r)`/`A.KindColor(r)` 하나를 거친다.
  - **NPC 툴팁**: `A.NPC_TIP_ROWS` 의 행이 `<직책>`, `레벨 N, 보스, 엘리트`, `던전: 이름`(레이드면 `레이드:`), 위치(`loc=entrance` 면 `입구:`)를 위에서부터 한 줄씩 보인다. 필드가 없으면 그 줄이 없고, 지도 안내 줄은 좌표(입구 포함)가 있을 때만 붙는다. 좌표 없는 보스를 눌러도 지도 호출 없이 `위치 정보가 없습니다` 만 보인다. 좌표가 던전 입구면 상태 줄이 `던전 입구를 지도에 표시했습니다: …` 로 입구임을 밝힌다.
  - **보스 기술 확장 지점**: refs 선택 필드 `ab`(문자열 배열, 6개)는 `A.CopyRefs` 가 통과시키지만 지금 툴팁 행이 없어 보이지 않는다. 나중에 `A.NPC_TIP_ROWS` 에 한 행을 끼우면 `기술: ...` 줄이 생긴다.
  - 아이템과 기술은 고유 아이콘(클라이언트 API → refs `ic`)이다.
  - 버튼 `SetTexture`가 false를 돌려주면 물음표 아이콘으로 폴백한다. 글자 겹침은 없앴고, 아이콘을 아예 못 얻을 때만 종류 글자(퀘/인/지/템/기)를 쓴다.
- **지도 지점 `{m:이름@x,y}`**: refs `{k="m", n, ko, map, x, y}`를 받으면 refs 안 위치(1~16)를 id로 삼는다. 본문은 `|Hwfa:m:<위치>|h<지도 아이콘> [이름 (x, y)]|h`(청록, 좌표 소수 1자리)이다.
  - 이름은 한국어 로케일이면 `ko`, 아니면 `n`이다. refs에 같은 이름이 없으면 링크 없이 아이콘과 색만 붙인다.
  - 클릭은 NPC와 같은 지도 경로(웨이포인트 → OpenWorldMap → 좌표 출력, 전투 중 거부)다.
  - 툴팁은 `이름 (x, y)` / 지역 이름(`C_Map.GetMapInfo`) / `클릭: 지도에 표시`다.
- **아이템**: refs의 `q`(품질), `slot`, `eq`, `bag`을 복사한다.
  - 품질은 `C_Item.GetItemQualityByID`가 먼저이고 없으면 refs `q`다. 색은 `ITEM_QUALITY_COLORS`(hex 또는 r/g/b)를 쓰고, 없으면 내장 표를 쓴다. 본문 `[이름]`이 품질 색이다.
  - 장비(`eq`)는 본문 아이콘 옆에 회색 `착용`, 버튼 아래에 작은 `착용` 글자를 붙인다.
  - 툴팁: 장비이고 `GetInventoryItemID("player", slot)`이 같으면 `SetInventoryItem("player", slot)` + `착용 중`이다. 다르면 `SetItemByID` 폴백이다. 가방 아이템은 `SetItemByID` + `가방에 있음`이다.
  - Shift를 누르면 `GameTooltip_ShowCompareItem`이 있을 때 비교를 붙인다. 전투 중에도 툴팁은 허용한다.
  - 미적재 아이템은 기존 `RequestLoadItemDataByID`·이벤트 경로로 갱신한다.
  - `착용 중`은 툴팁 첫 줄이 아니라 마지막 줄에 붙는다(SetInventoryItem 뒤에는 머리를 바꿀 수 없음).
- **진행 중 아닌 퀘스트**: 툴팁 제목에 `(진행 중 아님)`을 붙이고, 로컬 DB에 시작 NPC가 있으면 `시작: NPC (지역 x, y)`를 보인다. 클릭하면 그 NPC 위치로 지도 바로가기를 하고, 시작 정보가 없으면 안내만 띄운다. 서버 완료 플래그(`C_QuestLog.IsQuestFlaggedCompleted`)가 참이면 `(완료)`와 초록 `완료한 퀘스트` 줄, 버튼 클릭 안내는 `완료한 퀘스트입니다: 이름`(퀘스트 로그에 있으면 그대로).
- **NPC와 아이템**: NPC는 기존 지도 바로가기, 아이템과 기술은 툴팁(클릭 동작 없음)이다.
- **스크롤바**: 대화 영역 오른쪽 안쪽에 8px 트랙(`WowAskScrollTrack`)과 썸(`WowAskScrollThumb`)을 둔다. 층은 `controls`(말풍선 위, 설정 창·가림막 아래)이고, 말풍선은 오른쪽 `A.SB_RESERVE`(14px)를 비워 둔다.
  - 내용이 보이는 영역보다 길 때만 표시한다. 썸 높이는 트랙 × 보이는 높이 ÷ 내용 높이(최소 24px)이고, 위치는 스크롤 비율이다.
  - 썸 드래그(`GetCursorPosition` ÷ 유효 스케일), 트랙 클릭(썸 위/아래로 한 화면씩), 휠(트랙·썸에서도)을 지원한다.
  - 말풍선 추가, 창 크기 변경, 스크롤 때마다 갱신한다. 자동 추적과 `↓ 새 답변`은 기존 규칙 그대로다.
  - 블리자드 `UIPanelScrollFrameTemplate`(갓존슨이 사용)은 스크롤 프레임 자체를 템플릿으로 바꿔야 해서, 수동 스크롤과 층 규칙을 유지하려고 직접 만들었다.

## 로컬 DB 값 표시 (계약 19.4)
- 애드온은 데이터 패키지를 읽지 않는다. 로컬 DB 값은 서비스가 슬롯에 쓰기 직전 refs 의 빈칸에 채운다(`tools/wowf_ask/wask/service.py` `_addon_fields`). HELLO `caps` 에 `db` 항목은 없다.
- **이름 순서**: 한국어 로케일은 `refs.ko` → 이름 사전 → 클라이언트 API(스캔 툴팁, GetItemNameByID 등) → `refs.lk`(서비스가 채운 로컬 한국어, 같은 id 를 세션 동안 기억) → `refs.n`(영어) 순이다. 영어 로케일은 `lk`를 쓰지 않는다. `lk`는 NAMES로 보내지 않는다.
- **NPC 좌표**: 서비스가 refs 에 `x/y`가 없을 때 로컬 대표 좌표 묶음(`map, x, y`)을 채운다. 애드온은 refs 값만 쓴다(`A.RefCoords`).
- **퀘스트 시작 NPC**: 퀘스트 ref 의 `st = { id, n?, lk?, ds?, map?, x?, y?, dx? }`(목표 좌표가 없을 때만 온다). 툴팁 `시작:` 줄과 클릭 지도 이동에 쓴다.
- **택일 퀘스트**: 퀘스트 ref 의 `alt = { { id, lk?, ds? }, ... }`(같은 목표 판정은 `tools/wowf_db/quest_alts.py`). `A.CopyRefs`가 `A.questAlts`에 모아 상태 아이콘·툴팁·클릭이 로그에 있는 쪽을 따른다. 대화 기록 복원도 같은 경로다.
- **자료 줄**: 렌더에서 `ds` 가 있는 이름(`ko` 또는 `lk`)이나 `dx` 가 있는 좌표를 쓰면 그 출처를 모아(`A.NoteSource`) 말풍선 메타 아래와 버튼 툴팁 끝에 `자료: <출처>` 한 줄을 붙인다. 처음 나온 순서의 고유 값을 `, ` 로 잇고 `A.SOURCE_LINE_MAX`(60자)에서 자른다. 출처 문자열은 서비스가 DB 필드로 만든 값 그대로다(계약 19.4 표).

## v9.0 진행 단계와 확인된 사실 (계약 22) — 새 Lua 파일 없음
- `status="part"`인데 `answers`가 없거나 비어 있으면 **진행 말풍선**(조회 중 말풍선 자리)을 같은 말풍선 그대로 갱신한다. 새 말풍선은 추가하지 않는다.
  - 첫 줄: `progress.label`(60자) + 점 애니메이션 + 경과 초. 상태 줄 알림에도 라벨을 띄운다.
  - 끝난 단계(`steps`, 최근 6개): 텍스처 체크 `|TInterface\Buttons\UI-CheckBox-Check:14:14|t`(갓존슨이 이 빌드에서 인라인으로 쓰는 경로, 이모지 없음).
  - 단계 표시 순서와 현재 단계: 백엔드 `steps`는 끝난 단계를 시간 순으로 주고 도구 사이마다 `확인한 자료로 추론·답 작성`이 반복된다. 현재 단계(`progress.label`)는 첫 줄에만 있고 체크가 없다. 끝난 단계 이력은 백엔드 순서 그대로 모두 보이고(같은 도구를 두 번 부른 이력, 중간 추론 구간 포함, 합치지 않는다), 예외는 하나다: 마지막 끝난 단계가 지금 보이는 제목(`A.PendingHead`; 자세한 답 대기 말풍선은 `자세한 답 확인 중`)과 같을 때만 그 한 개를 뺀다(`A.DoneSteps`).
  - 크기와 줄바꿈: 말풍선 폭·높이는 점 3개·초 자릿수만 같은 측정 문자열(`A.PendingText(m, true)`)로 정하고, 0.4초 틱(`A.UpdatePending`)은 글자만 바꾼다. 측정 문자열이 달라질 때(초·호출 건수 자릿수, 단계·사실 목록, 멈춤 줄 유무)만 다시 배치하고, 맨 아래를 보고 있었으면 배치 뒤에도 맨 아래를 따라간다. 높이는 `GetStringHeight`와 줄 수 하한 중 큰 값에 아래 여유 4를 더한다. 제목 줄(점 3개+초)이 폭에 안 들어가면 `N초`를 통째로 다음 줄로 보낸다(한글은 글자 사이에서도 끊겨 `11`과 `초`가 갈라지기 때문).
  - 확인된 사실(`facts`, 최대 6개, 160자, **누적**: 한 번 나온 사실은 유지): 회색 `확인됨` + 토큰 해석된 사실 + `(자료: 로컬 DB|wowdb|게임|웹|저장된 내 정보|위키)`.
  - `factrefs`는 진행 말풍선 아래 버튼 줄과 사실 속 링크에 쓴다. 버튼이 갱신될 때마다 다시 만든다. `취소` 링크는 버튼 줄 아래에 둔다.
  - 갱신 때 스크롤은 맨 아래에 있었을 때만 따라 내려간다(강제 스크롤 없음).
  - 세부 출처 툴팁은 아직 없고 출처 종류만 표기한다.
- answers가 없는 part도 part로 처리한다(4초 폴링, GIVEUP은 60초에서만). 진행만 있다가 60초가 되면 기존 시간 초과(오류 말풍선)다. 최종 `ok`가 오면 진행 말풍선을 같은 자리에서 답 말풍선으로 교체한다(라벨 없음).
- `빠른 답` 라벨은 `tier=="fast"` 답이 실제로 올 때만 붙는다.
- **시간 초과 폴백**(`status="ok"`, `err="deep_timeout"`): 일반 답처럼 표시하되 말풍선 머리에 주황 `일부 확인된 사실만`을 붙이고, `WowAskDB.chat`에 저장하지 않는다(다음 질문 맥락 보호).
- 구레코드 호환: `answers` 키가 없고 최상위 `lines`가 있을 때만 단일 답으로 본다.

## v8.0 1Q-N답 (계약 20.2, 20.3) — 새 Lua 파일 없음
- **레코드 처리**: 같은 qid의 `status="part"`이면 `answers` 누적 배열에서 아직 표시하지 않은 `n`을 순서대로 새 말풍선으로 추가한다. `ok`이면 남은 답을 추가하고 마친다.
  - `answers`가 없는 레코드(구버전)는 최상위 `lines/refs`를 단일 답으로 처리한다.
  - 중간 레코드를 건너뛰어도 최신 누적 레코드 하나로 모두 복원되고, `n`으로 중복 표시를 막는다. 다른 qid 레코드는 무시한다.
  - `status="call"`(게임 API)은 별개 레코드로 기존대로 처리한다.
- **폴링**: 첫 답 이후 `part` 상태에서는 4초 간격으로 폴링한다(슬롯 소모 절감, 질의 후 60초 한도, 마지막 폴은 정확히 60초). `part` 중에는 call 슬롯을 처리해도 1.5초 당김을 하지 않는다. 윈도우 크기는 가정하지 않고, empty이거나 다른 qid인 슬롯을 읽으면 다음 슬롯으로 계속 진행한다(백엔드 멀티 앤서 윈도우 20칸과 무관하게 동작).
  - part 중에는 GIVEUP을 내지 않는다. 60초가 되면 답은 유지하고 진행 말풍선만 치운 뒤, 상태를 `자세한 답을 기다리다 시간이 지나 마쳤습니다`로 하고 `GIVEUP timeout` 1회를 보낸다.
  - 답이 하나도 없으면 기존 시간 초과(오류 말풍선)로 처리한다.
- **표시**:
  - `tier=="fast"` 말풍선 머리에 작고 옅은 라벨 `빠른 답`을 붙이고, 그 뒤의 답에는 `자세히 확인한 결과`를 붙인다. 자세한 답 하나만 오면 라벨이 없다.
  - 중간 답 뒤에는 진행 말풍선 `자세한 답 확인 중...`(기존 점 애니메이션, 경과 초)을 두고, 상태 줄 알림에도 `자세한 답 확인 중…`을 띄운다. 끝나면 둘 다 없앤다.
  - 각 답의 버튼, 툴팁, 토큰 해석, 한도는 그 답의 `refs`/`lines` 기준이다. NAMES 학습도 답 단위로 한다.
- **저장/이력**: 뒤따른 답이 있는 중간 답에는 `superseded` 표시를 하고 `WowAskDB.chat`에 저장하지 않는다(최종 답만). `history`(통계)는 질문당 1건이다. 라벨은 저장하지 않는다.
- **윈도우 상수**(`Core/Core.lua`): `A.WINDOW_SINGLE = 12`(프리셋/캐시 단일 답), `A.WINDOW_MULTI = 20`(ask 멀티 앤서, 백엔드 slot..slot+19, 256에서 잘림).
  - 다음 질의의 시작 슬롯은 모든 질의(ask와 프리셋)에서 **실제로 읽은 가장 큰 슬롯 + 1**이다. 읽지 않은 윈도우 잔여 칸은 다음 질의가 재사용한다.
  - 이렇게 해도 되는 근거: 질의가 끝나면(완료, 시간 초과, 취소, 오류) 백엔드는 그 윈도우에 더 쓰지 않는다(GIVEUP 시 프로세스를 종료하고, 최종 레코드 뒤에는 쓰기가 없다). 또 질의는 한 번에 하나뿐이라(`busy`) 동시 진행이 없으므로 +20 예약은 하지 않는다.
  - 재사용 칸에 이전 질의의 레코드가 남아 있어도 qid가 다르면 무시하고 다음 칸으로 진행한다. 새 질의의 윈도우는 백엔드가 덮어쓴다.
  - 질의당 소비는 읽은 폴 수(보통 2~3, 1Q-N답에서 자세한 답을 끝까지 기다리면 최대 약 12)다.
  - 경고 기준 24는 최악의 멀티 앤서 질의 약 2회 분량이고, 보통 질의로는 약 8~12회 분량이다.
- **슬롯 경고**: 남은 슬롯이 전체의 10% 미만이면 부족이다(규칙은 `A.SlotLow` 한 곳, `A.SLOT_WARN` = 26 = 256 의 10% 올림, 약 두 질문분). 상태 줄 `(부족)`, 슬롯 리로드 버튼, `SEL` 보내기 확인이 이 규칙을 같이 쓴다.

## v6.0 게임 API 프록시 (계약 18.1, 18.2, 18.5)
- **슬롯 풀 256**: `A.SLOT_COUNT = 256`(`WowAskSlot001..256`)이다. HELLO는 `slots=256`, 남은 슬롯 표시는 `N/256`이다. 소진·복구 문구는 그대로다.
- **설정**: 설정 창 기억 탭의 `게임 API 호출 허용`(`WowAskDB.state.rpc`, 기본 켜짐)이다. 값이 없으면 켜짐이고, 사용자가 끈 값(`false`)이 저장돼 있으면 그 값을 쓴다(`A.RpcEnabled` = `rpc ~= false`). 켜져 있으면 Q에 `rpc=1`이 붙고, 미리보기에 `게임 API 호출 허용`이 나온다. 켜져 있어도 허용 규칙(`A.RpcAllowed`)을 통과한 읽기 전용 API만 실행한다. 식별 계통(공격대·전리품·소환·청원·누구·차단 목록 이름, 매크로, 채널, 툴팁 등)은 차단 접두, 조회 함수 이름의 식별 낱말(`ident_name`), 생성 목록 `RPC_DENY_IDENT`(`identity_field`)로, CVar는 허용 목록 `A.RPC_CVAR_ALLOW`로 거른다(계약 18.2, `tools/wowf_ask/API_RULES.md`). 목록 방식이라 새로 발견되는 식별 API가 통과할 수 있다 `[미검증]`. 켜져 있으면 폴링은 `A.RpcPollTimes()`(2, 5, 8, 11, 14초 뒤 일반 스케줄, 47회)를 쓴다. 꺼져 있으면 call 슬롯을 받아도 모두 `ok=0;err=denied`로 답하고 실행하지 않는다.
- **허용 규칙**: `A.RpcAllowed(api, args, n)`. `tools/wowf_ask/wask/api_catalog.py`의 `is_allowed(full, entry=None, args)`를 같은 순서로 옮겼다.
  - 검사 순서: 형식 → 금지 경로 → 이름 접두 → 차단 목록(전체 이름, 함수 이름 순) → Unit+Name → 인자(타입, 문자열 80자, 숫자 배열 20개, Unit 함수는 첫 인자가 player/pet, 다른 유닛·GUID 문자열 거부)
  - reason 문자열까지 같고, 테스트가 64개 입력 표로 Python 기준 구현과 대조한다.
  - 애드온에는 카탈로그가 없으므로 성공 reason은 `ok:uncataloged`다. 실패는 `arg_*`이면 `badargs`, 나머지는 `denied`로 응답한다.
- **F 기준 구현 동기화(API_RULES.md)**:
  - R4 차단 접두 확장분(C_PvP, C_RecentAllies, C_Commentator, C_PartyInfo, C_LFGInfo, C_ClubFinder, C_SocialQueue, C_Reporting, C_TTSSettings, C_VoiceChat, C_WowTokenPublic, C_StoreSecure)을 넣었다. 전체 이름과 함수 이름 양쪽에 목록 순서대로 비교하므로 `C_ClubFinder`는 `blocked:C_Club`, `C_SocialQueue`는 `blocked:C_Social`로 나온다.
  - R9c: 문자열 전체가 다른 유닛 토큰일 때만 거부한다. GUID 접두 + `-` + 숫자, 끝의 `target`을 반복해 떼어 내는 처리, 단독 토큰, 토큰+숫자 1~2자리를 본다.
  - R10 대체: 카탈로그가 없으므로 생성 상수 `Query/RpcDeny.lua`(119개)를 이름으로 조회해 R7 자리에서 `guid_or_player`로 거부한다. 카탈로그를 다시 빌드하면 `gen_rpc_deny.py`를 다시 돌린다(`--check`로 최신인지 확인).
  - args가 배열이 아니면 `arg_type:args_not_list`다.
  - 테스트 `rpc_rules`는 `test_api_catalog.py`의 `CASES`·`BLOCK_EXAMPLES`와 자체 표, deny 목록 표본을 `is_allowed(entry=None)`와 reason 문자열까지 대조한다(deny 이름은 `guid_or_player` 기대).
- **함수 해석**: `_G[ns]` 테이블 안의 함수 또는 `_G[name]` 함수만 쓴다. 점은 하나까지이고, `loadstring`·`RunScript`·`_G` 경로는 금지다.
- **실행**:
  - 슬롯 레코드 `status="call"`의 `calls`(최대 12개)를 실행한다. 인자 수는 `nargs`가 있으면 그것, 없으면 `#args`다.
  - 반환값 목록을 JSON 배열로 보낸다. 중간 `nil`은 `null`이다.
  - 직렬화: 깊이 4, 항목 300(넘으면 `trunc=1`), 순환은 `"<cycle>"`, 깊이 초과는 `"<depth>"`, 시크릿은 `"<secret>"`, 함수·유저데이터·스레드는 `"<function>"`이다.
  - 결과는 6000바이트에서 잘라 `trunc=1`을 붙인다.
  - 호출마다 pcall을 쓰고, 한 프레임 실행 시간이 8ms를 넘으면 남은 호출은 다음 프레임에 실행한다. 전투 중에는 `err=combat`을 돌려준다.
  - 같은 호출 묶음(id 목록)은 여러 윈도우 슬롯에서 읽혀도 한 번만 실행한다.
- **RPC 프레임**: 성공은 `pid;id;ok=1;ms;[trunc=1;]part=i/n;data`(조각 원문 2800바이트, 프레임 3500바이트 이하), 실패는 `pid;id;ok=0;err`이다. 묶음이 끝나면 pump 1회.
- **RPC 모드 폴링**: 2, 5, 8, 11, 14초, 그 뒤는 적응형 시각 중 14초 이후다. call 슬롯을 처리하면 다음 폴을 1.5초 뒤로 당긴다(연속 3회까지). 폴링은 경과 시각 기준 스케줄로 바꿨다.
- **표시**: 상태 줄 알림과 조회 중 말풍선에 `게임 API 호출 중 (N건)`을 보인다.
- **미리보기(정책)**: Q로 보내는 `pid`와 `sv`도 `캐릭터 구분 해시 ab12cd34`, `상태 버전 N종`으로 미리보기에 표시한다.
- **큰 카테고리 분할 수집**(로그·끊김 절감): STATE 묶음을 코루틴으로 실행한다.
  - quests, quests_done, spells, bags 수집 루프와 레코드 직렬화·조각 나누기 루프에서 프레임당 6ms 예산을 넘으면 `coroutine.yield`로 다음 프레임(`C_Timer.After(0)`)에 이어 간다.
  - 전투에 들어가면 멈추고 `PLAYER_REGEN_ENABLED`에서 재개한다.
  - Lua 5.1은 pcall을 건너 yield할 수 없으므로, 코루틴 안에서는 수집기를 pcall 없이 부르고 에러는 `coroutine.resume`이 잡는다.

## v5.0 플레이어 상태 기억 (계약 17절)
- **pid**: `UnitGUID("player")`를 FNV-1a 32비트로 해시한 8자리 16진수다. GUID, 이름, 서버는 보내지 않는다. GUID를 읽을 수 없으면(시크릿) pid 필드를 생략한다. `HELLO`, `Q`, `STATE`에 pid가 붙는다.
- **캐릭터별 저장**: `WowAskDB.chars[pid] = { ver, sentAt, sentVer, taxi, recipes }`. 카테고리 켜짐 설정은 `WowAskDB.state.enabled`에 둔다.
- **STATE 프레임**: `pid;cat;v;t;part=i/n;data`. `data`는 레코드를 `~`, 필드를 `,`로 잇고, 값 안의 `~`·`,`·제어문자는 공백으로 바꾼다.
  - 조각은 원문 2800바이트 이하이고, 이스케이프 후 프레임 전체가 3500바이트 이하다. 최대 40조각(넘는 레코드는 버림)이며, 레코드 경계에서 자른다.
  - 체크가 꺼진 카테고리를 요청받으면 `pid;cat;off=1`로 응답한다.
- **전송 규칙**:
  - 대기열에서 묶음(최대 4개 카테고리)을 보내고, 묶음 뒤 pump 1회, 묶음 사이 2초를 둔다. 전투 중에는 보류하고 `PLAYER_REGEN_ENABLED`에서 재개한다.
  - 접속 밀기: `HELLO` 8초 뒤 켜진 카테고리를 4개씩 한 묶음으로, 묶음당 pump 1회, 묶음 사이 2초로 보낸다(v6 지시로 로그 절감). `sentAt` 30분 이내이고 버전이 바뀌지 않았으면 생략한다.
  - `want`: 슬롯 레코드의 want(최대 4개)를 0.5초 뒤 처리한다. 모르는 이름은 무시하고, 꺼진 카테고리는 off로 응답한다.
- **버전(dirty)**: 이벤트가 오면 1초 디바운스 뒤 `ver[cat]`를 1 올린다. Q의 `sv`는 1단계에서 켜진 카테고리의 `cat:ver`를 쉼표로 이은 것(300바이트 이하)이다.
- **레코드 필드**(백엔드 파서용):
  | cat | 레코드 |
  |---|---|
  | quests | `id,lv,done,zone,title,obj` (헤더 제목이 zone, obj는 목표 텍스트를 `; `로 이어 120자) |
  | quest_pois | `questID,mapID,x,y,text,src` — 로그 퀘스트별 목표 위치. **src(6번째 칸, 추가됨)**: `wp` = `GetNextWaypoint(questID)`, `wpm` = 그게 없을 때 `GetNextWaypointForMap(questID, 지도)`를 현재 지도와 상위 지도(`GetMapInfo().parentMapID`, 최대 3단계)에 차례로 시도해 처음 성공한 지도, `poi` = 둘 다 없을 때 `C_QuestLog.GetQuestsOnMap(현재 지도)`의 그 퀘스트 x,y(mapID는 현재 지도). 셋 다 없으면 레코드를 생략한다. 지도 이동(`ZONE_CHANGED_NEW_AREA`, `NEW_WMO_CHUNK`) 뒤 3초 디바운스로 다시 수집해 **내용이 바뀌었을 때만** 보낸다(전투 중 보류). 진단은 `/wfa poi`(또는 `/wask poi`). x·y 정수는 소수점 없이 직렬화된다(예 `30`). 아래는 공통 규칙: x·y는 0~100(소수 1자리)이고, API가 준 x·y가 **둘 다 0~1이면 비율로 보고 ×100**, 이미 0~100이면 그대로 쓴다. (0,0)·음수·100 초과·mapID 없음·시크릿은 레코드 자체를 생략한다. text는 `C_QuestLog.GetNextWaypointText`(없으면 빈 칸, 120자). 1단계(기본 켜짐), 패널 이름 `퀘스트 위치`, 버전 이벤트 `QUEST_LOG_UPDATE`·`QUEST_POI_UPDATE`·`QUEST_ACCEPTED`·`QUEST_TURNED_IN`·`QUEST_REMOVED`(1초 디바운스) |
  | quests_done | `100-103` / `150` (범위 압축 한 칸) |
  | taxi | `nodeID,name,map` (슬롯 API로만 확인된 이름은 nodeID 0) |
  | skills | `name,rank,max,kind` (kind = prof / secondary / weapon / other) |
  | spells | `spellID` (최대 3000) |
  | talents | `t,<트리 이름>,<미사용 포인트>` 1개 + `n,<nodeID>,<rank>` 여러 개 |
  | equipment | `slot,itemID,enchant,gems(공백 구분)` + `ilvl,<평균>,,` |
  | stats | `name,value` (str, agi, sta, int, spi, ap, armor, hpmax, powmax) |
  | reputation | `factionID,standing,value,max,name,grade,total,parent,flags` (value와 max는 현재 단계 기준, grade는 클라이언트 단계 이름(인게임 표기, 문자열이 없으면 내장 한국어 표 이름이고 flags에 f), standing 1~8은 내부 비교용 번호, total은 절대 수치, flags w=전쟁 i=비활성 f=내장 표 이름, 상한 120개에 `x,전체,보낸 수`) |
  | group | `n,<인원>` / `raid,<0/1>` / `class,<직업 토큰>` (이름 없음) |
  | buffs | `spellID,b|d` |
  | bags | `itemID,count` (2단계) |
  | money | `<코퍼>` (2단계) |
  | currency | `id,quantity,name` (2단계) |
  | recipes | `recipeID` (TRADE_SKILL_SHOW에서 누적, 2단계) |
  | instances | `name,difficulty,reset,locked` (2단계) |
  | mounts | `mountID`, pets: `total,owned`, achievements: `points`, explored: `map,count`, bind: `name` (2단계) |
- **수집 API**: 존재 확인, pcall, 시크릿 검사를 거친다. API가 없으면 그 카테고리는 조용히 생략한다(mock에서는 talents가 이렇게 생략된다).
  - quests: `C_QuestLog.GetInfo`가 1순위이고, 없으면 `GetQuestLogTitle`. 목표는 `C_QuestLog.GetQuestObjectives`로 얻는다.
  - spells: `C_SpellBook`이 1순위이고, 없으면 `GetSpellTabInfo` + `GetSpellBookItemInfo`.
  - reputation: `C_Reputation.GetNumFactions/GetFactionDataByIndex`가 1순위(갓존슨·Questie 와 같은 쪽)이고, 없으면 구형 `GetNumFactions/GetFactionInfo`. 접힌 머리글은 `ExpandFactionHeader`로 펼쳐 읽고 `CollapseFactionHeader`로 되돌린다(접는 함수가 없으면 펼치지 않는다). 수집이 쏜 `UPDATE_FACTION`은 버전을 올리지 않는다.
- **비행 경로**:
  - `TAXIMAP_OPENED`에서 현재 맵과 `FlightMapFrame`/`TaxiFrame`의 `GetMapID`를 모은다.
  - `C_TaxiMap.GetAllTaxiNodes(map)` 중 `state`가 `Enum.FlightPathState.Current`/`Reachable`인 노드를 저장한다.
  - `NumTaxiNodes`/`TaxiNodeGetType`(CURRENT/REACHABLE)/`TaxiNodeName`으로 보강한다. 같은 이름이 있으면 그 ID를 쓰고, 없으면 `n:<이름>` 키로 저장한다.
  - 저장본은 누적되며 접속할 때 전송한다.
- **UI**: 설정 창의 `기억` 탭(또는 `/wask 설정 기억`)에서 연다. 제목 줄에는 기억 버튼이 없다.
  - 카테고리 22개(1단계 12개, 2단계 10개. 모두 기본 켜짐)와 `마지막 전송`(방금 / N분 전)을 보여 준다.
  - `지금 모두 보내기` 버튼은 전투 중 비활성이다.
  - 기본값과 저장된 선택 `[관찰]`: `A.StateSettings()`는 `WowAskDB.state.enabled`에 값이 없는 카테고리만 `true`로 채우고, 채운 값은 SavedVariables에 저장된다. `WowAskDB.state.defaultsV`가 없거나 2보다 작은 저장본은 한 번만 2단계 10개를 `true`로 바꾸고 `defaultsV = 2`를 저장한다(`A.STATE_DEFAULTS_V`). 1단계 `false`는 사용자가 끈 값이라 두고, 이전 뒤 다시 끈 2단계 값도 그대로 둔다. `게임 API 호출 허용`, `대화 기억`, `대화 구분 전송`은 처음 실행 때 값을 채우지 않으므로, 사용자가 끈 적이 없으면 기존 설치본에서도 켜짐이다.
  - 안내 문구로 개인 저장 범위와 비행 경로 갱신 방법을 표시한다.

## v4.0 답변 한도, NPC 위치, 지도 바로가기 (계약 16절)
- **답변 한도**: 상수는 `A.MAX_LINES=16`, `A.MAX_LINE_CHARS=700`, `A.MAX_LINES_BYTES=8000`, `A.REF_MAX=16`이다.
  - 슬롯을 로드할 때 `A.CleanLines`로 검증하고, 넘는 부분은 UTF-8 문자 경계에서 자른다.
  - 말풍선 높이는 제한하지 않고 대화 영역 스크롤로 처리한다. 본문에는 `SetSpacing(3)`으로 줄 간격을 둔다.
- **NPC 토큰 `{g:ID}`**:
  - 이름은 숨은 스캔 툴팁(`CreateFrame("GameTooltip","WowAskScanTip",nil,"GameTooltipTemplate")`)에 `unit:Creature-0-0-0-0-<id>-0`을 걸고 첫 줄을 읽는다. 단일 언어 규칙은 14.2와 같다.
  - 인라인은 퀘스트 텍스처 + 주황 이름 + 회색 `(지역 x, y)`이다. 지역은 `C_Map.GetMapInfo(map).name`, 없으면 `refs.zone`을 쓴다.
- **NPC 버튼**:
  - 퀘스트 텍스처에 `지`를 겹친다.
  - 툴팁: 이름, `지역 x, y`, 그리고 `클릭하면 지도에 표시합니다` 또는 `이 클라이언트에서는 좌표만 표시합니다`
  - 클릭은 비전투일 때만 동작한다. 1순위는 `UiMapPoint.CreateFromCoordinates` + `C_Map.SetUserWaypoint`, 이어서 `C_SuperTrack.SetSuperTrackedUserWaypoint(true)`(있으면)다. 2순위는 `OpenWorldMap(map)`이고 사용자가 클릭했을 때만 부른다. 둘 다 안 되면 좌표를 채팅창에 출력한다.
  - 결과는 상태 줄 알림(`U.notice`)에 한 줄로 보인다.
- **퀘스트 버튼**: 현재 로그에 있는 퀘스트(`C_QuestLog.GetLogIndexForQuestID` 또는 `WowAskDB.questIds`)이면 클릭할 때 `C_SuperTrack.SetSuperTrackedQuestID`를 부른다.
- **NAMES**: `g<id>`(NPC)와 `m<map>`(지역, 영어 zone과 다를 때만)을 추가했다. koKR에서만 보낸다.
- **HELLO `caps`**: `wp<0|1>;owm<0|1>;sq<0|1>;un<0|1>` 형식이며, payload 이스케이프 때문에 `;`는 `%3B`로 나간다. `wp`는 SetUserWaypoint와 UiMapPoint가 둘 다 있으면 1이다.

## v3.1 아이콘 우선순위·단일 언어 (계약 14절)
- **아이콘**: 클라이언트 API가 1순위다.
  - 기술: `C_Spell.GetSpellTexture` → `GetSpellTexture` → `ic`
  - 아이템: `C_Item.GetItemIconByID` → `GetItemIcon` → `C_Item.GetItemInfo`/`GetItemInfo`의 10번째 값 → `ic`. 아이콘이 없으면 `C_Item.RequestLoadItemDataByID`를 1회 부르고, `GET_ITEM_INFO_RECEIVED`와 `ITEM_DATA_LOAD_RESULT` 양쪽에서 말풍선과 버튼을 다시 그린다.
  - 퀘스트: 퀘스트 아이콘은 상태별: 로그에 없고 미완료(아직 안 받음) = 회색 `?`(`GossipFrame\IncompleteQuestIcon`), 로그에 있음(받음) = 노란 `!`(`AvailableQuestIcon`), 완료(`C_QuestLog.IsQuestFlaggedCompleted`) = 노란 `!`에 초록 틴트. 표는 `Chat/Refs.lua`의 `A.QUEST_STATE_ICON` 한 곳, 상태는 `A.QuestInLog`/`A.QuestDone`만 쓰고 다음 레이아웃에서 갱신된다.
  - 텍스처는 숫자 파일 ID와 경로 문자열을 모두 받는다. 끝까지 못 얻으면 인라인은 회색 `[기]`/`[템]`/`[퀘]`, 버튼은 텍스처를 숨기고 종류 글자를 보여 자리를 유지한다(물음표 아이콘은 쓰지 않는다).
- **이름**: 한 언어로만 표기한다.
  - `GetLocale()=="koKR"`이면 `ko` → 사전 → API → `n` 순서이고, 그 외 로케일은 API → `n`이다(ko와 사전은 무시).
  - 툴팁의 영어 원제 줄을 없앴다. NAMES 학습은 koKR에서만 한다.
- **장비 템렙**: `GetAverageItemLevel`이 없으면 `ilvl`을 생략한다.

## v3.0 참조 토큰 (계약 13절)
- **토큰 치환**: 말풍선 본문의 토큰을 `|T<ic>:16:16:0:0|t |cffRRGGBB이름|r |cff9d9d9d(Lv N)|r`로 바꾼다.
  - 색: 기술 `71d5ff`, 아이템 `9de89d`(연초록), 퀘스트 `ffd100`
  - 값 표기: 아이템은 `(템렙 N)`, 기술과 퀘스트는 `(Lv N)`
  - 아이콘은 `ic`가 있으면 그것을 쓰고, 없으면 `C_Spell.GetSpellTexture` / `C_Item.GetItemIconByID`로 얻는다. 둘 다 없으면 아이콘 없이 이름만 쓴다.
- **refs에 없는 토큰(방어)**: 클라이언트 API 이름만 시도하고, 그것도 없으면 지운다. 형식이 틀린 토큰(예: `{x:5}`)은 그대로 둔다.
- **이름 우선순위**: `refs.ko` → `WowAskDB.names["s116"]` → 클라이언트 API → `refs.n`.
  - 기술: `C_Spell.GetSpellName`, 없으면 `GetSpellInfo`
  - 아이템: `C_Item.GetItemNameByID`, 없으면 `GetItemInfo`. 결과가 nil이면 대기 표시를 하고 `GET_ITEM_INFO_RECEIVED`에서 다시 그린다.
  - 퀘스트: `C_QuestLog.GetTitleForQuestID`가 nil이면 `RequestLoadQuestByID`를 id당 1회만 부르고 `QUEST_DATA_LOAD_RESULT`에서 다시 그린다.
  - 모든 반환값은 시크릿 필터를 거친다. 이름에서 `|`와 제어문자를 지우고 30자로 자른다.
- **참조 버튼 줄**: 도우미 말풍선 아래에 24x24 아이콘을 둔다. 퀘스트 버튼은 `Interface\GossipFrame\AvailableQuestIcon`이다.
  - 툴팁: 기술은 `SetSpellByID`, 아이템은 `SetItemByID`(실패하면 `SetHyperlink("item:id")`)
  - 퀘스트 툴팁: 한글 제목, `레벨 N (최소 레벨 M)`, 영어 원제
- **NAMES 프레임**: 클라이언트 API로 새로 확인한 이름 중 `n`과 다른 것만 보낸다. `ko`나 사전에서 얻은 이름은 보내지 않는다.
  - payload는 `s116=서리 화살;i2589=리넨 천` 형식으로 최대 8개이고, 보낸 뒤 pump한다.
  - 보낸 이름은 `WowAskDB.names`(+`namesOrder`, 300개 상한, 오래된 것부터 삭제)에 저장해 다시 보내지 않는다.
  - 답이 도착했을 때와 비동기 이름이 도착했을 때 보낸다. 대화 복원만으로는 보내지 않는다.
- **대화 저장**: 토큰이 든 원문 `lines`와 `refs`를 저장하고, 복원할 때 다시 치환한다.
- **한계**: 값 표기를 "작은 회색"으로 하라고 했지만, 인라인 FontString에서는 글자 크기를 바꿀 수 없어 회색 색상만 적용한다.

## v1.4 / v2.0 (계약 11·12절)
- **실행 아이콘**:
  - 기본 위치는 화면 좌측(`LEFT`, x=12, y=120)이고 크기는 40x40이다. 마우스를 올리면 툴팁 `와스크 Wow Ask (/wask)`가 뜬다.
  - 위치는 `WowAskDB.pos2`에 저장한다. 옛 `pos`(우측)가 있으면 첫 실행에서 한 번만 기본 위치로 옮긴다(`posMigrated=true`, `pos` 삭제).
- **창**:
  - 기본 860x720이고, 하단 오른쪽 손잡이로 크기를 조절한다(최소 640x520, 최대 UIParent의 90%). 크기는 `WowAskDB.size`에 저장한다.
  - **이동·크기조절은 엔진 `StartMoving`/`StartSizing` 을 쓰지 않고 와스크가 직접 한다**(`UI/Drag.lua`). 사용자 환경(UI 스케일 0.70)에서 "커서가 창 중앙을 지나야 창이 반응한다"는 증상이 이동·크기조절 모두에서 세 번 보고되었고(세 번째 보고는 2026-12-04, 앞선 수정 3c701aa 이후 재발), 엔진의 커서 오프셋 환산에 기대지 않는 방식으로 바꿨다.
    - 시작: 제목 줄·창 본체 `OnMouseDown`(왼쪽 버튼), 손잡이 `OnMouseDown`. 엔진 `OnDragStart` 는 이미 시작했으면 무시하고(기준 유지), 아니면 시작하는 보조 경로다. 그때 `GetCursorPosition`(원시)과 프레임의 `GetLeft/GetBottom/GetTop/GetWidth/GetHeight`, 프레임 유효 스케일(`f:GetEffectiveScale()`, 못 읽으면 UIParent 값)을 기록하고, 앵커를 UIParent `BOTTOMLEFT` 절대 좌표(이동) 또는 `TOPLEFT` 절대 좌표(크기조절)로 고정한다(눈에 보이는 위치는 그대로).
    - 갱신: 부모 없는 보조 프레임의 `OnUpdate`(드래그 중에만 걸고 끝나면 `nil`)가 매 프레임 `델타 = (현재 커서 - 시작 커서) / 유효 스케일`(프레임 좌표 단위)을 구해 이동은 `SetPoint("BOTTOMLEFT", UIParent, "BOTTOMLEFT", 시작 left + dx, 시작 bottom + dy)`, 크기조절은 `SetSize(w0 + dx, h0 - dy)`(`A.ClampSize` 로 최소 640x520/최대 90%, 화면 오른쪽·아래 끝을 넘지 않게)를 적용한다. 항상 시작 시점 기준 절대 델타라 오차가 쌓이지 않는다. 크기조절 중에는 앵커를 건드리지 않고 `A.OnResized`(재배치)만 부른다. 이동은 창 전체가 화면 안에 머물도록 `A.ClampPos` 로 보정하고, 엔진 `SetClampedToScreen` 은 쓰지 않는다(생성 때 켜지 않고 드래그 시작 때 끄며 끝나도 되돌리지 않는다. 엔진 클램프가 앵커와 어긋나 끼어드는 것이 원인 후보였다). 대신 창을 보일 때(`OnShow`)와 아이콘을 만들 때 `A.EnsureOnScreen` 이 화면 밖이면 안으로 옮긴다. Drag.lua 를 못 불러온 폴백 경로에서만 예전처럼 엔진 클램프를 켠다.
    - 종료: `OnMouseUp`, `OnDragStop`, 창 숨김(`OnHide`), 그리고 `OnUpdate` 에서 `IsMouseButtonDown("LeftButton")` 가 거짓이면 즉시(마우스 업을 놓쳐도 플래그가 고착되지 않는다. 이 API 가 없는 클라이언트에서는 자동 종료만 빠진다). 종료하면 저장 좌표는 마지막으로 직접 적용한 값(`GetLeft/GetBottom` 재조회로 덮어쓰지 않는다)이고, 크기조절의 앵커를 `BOTTOMLEFT` 로 되돌리고 위치를 `WowAskDB.pos = {x, y}`(`GetLeft/GetBottom`, BOTTOMLEFT 기준 프레임 단위), 크기를 `WowAskDB.size` 에 저장한다(움직이지 않았으면 저장하지 않는다). 복원 때는 현재 화면 크기로 `A.ClampPos` 보정해 해상도·UI 스케일이 바뀌어도 화면 밖에 걸리지 않는다.
    - 보장: 층(strata/level/Raise)과 `SetToplevel(false)` 는 그대로, 이동 중 `A.Layout`/`OnSizeChanged`/`A.Refresh` 는 창 앵커를 건드리지 않는다. 보호 프레임이 아니라 전투 중에도 동작한다. 투명 모드는 제목 줄 마우스만 남기므로 제목 줄 `OnMouseDown` 으로 이동한다. 실행 아이콘도 같은 헬퍼를 쓴다(`OnMouseDown` 에서 기준 커서를 잡고 엔진 `OnDragStart` 로 시작해 클릭과 구분; 종료 시 `pos2` 에 `GetPoint(1)` 로 저장).
    - 폴백: `GetCursorPosition`/유효 스케일/사각형을 읽지 못하면 엔진 방식(앵커를 `BOTTOMLEFT` 절대 좌표로 바꾼 뒤 `StartMoving`, 손잡이는 `StartSizing("BOTTOMRIGHT")`)으로 동작한다.
    - **`/wask dragdebug`**: 켜면(다시 입력하면 끔, `on`/`off` 지정 가능; 저장하지 않으므로 `/reload` 하면 꺼진다) 이동·크기조절 시작/끝과 드래그 중 0.1초 간격 샘플 5회가 채팅창에 `dragdebug [move 시작|move #1~#5|move 끝|size 시작|size #n|size 끝|… 폴백(…)] cursor=원시x,y uiEff=UIParent유효스케일 fEff=창유효스케일 fScale=창스케일 left= bottom= w= h= pt1=앵커/상대앵커 x,y ui=UIParent너비xUIParent높이` 한 줄씩 나온다. 샘플 줄은 끝에 `d=커서델타(프레임 단위) target=적용한 목표 좌표(이동: x,y / 크기: w,h)` 가 붙는다. 개인정보(캐릭터명·계정)는 출력하지 않는다. 모든 줄에 `clamped=`(엔진 `IsClampedToScreen`, 와스크 직접 구현 경로에서는 `false` 가 정상), `시작` 줄에는 시작한 핸들러 `by=bar|f|grip|launcher` 와 환경 값(`clampInsets=`, `physical=`, `uiScaleCVar=`, `screen=`; API 가 없으면 생략), 샘플 줄에는 `delta=`(실제 `GetLeft/GetBottom`(크기조절은 `GetWidth/GetHeight`) − 방금 적용한 target)과 `focus=`(마우스를 받는 프레임 이름)가 붙는다. 또 dragdebug 가 켜져 있는 동안은 와스크 드래그와 무관하게 왼쪽 버튼을 누를 때마다 `dragdebug [클릭] focus=… cursor=… win=left,bottom,w,h inWin=true|false` 한 줄이 나온다(누가 마우스를 받았는지 기록; 켜져 있을 때만 `OnUpdate` 를 건다). 증상이 재발하면 이 줄들을 붙여 넣는다. 해석은 세 갈래다: (1) 누를 때 `시작` 줄이 아예 안 나오면 마우스 이벤트가 제목 줄·창에 도달하지 않는 것(다른 프레임이 가로챔, 층·마우스 설정 문제; 좌표 문제 아님). 이때 `[클릭]` 줄의 `focus=` 가 와스크 프레임(`WowAskFrame` 등)이 아니면 그 프레임이 마우스를 받은 것이고, `inWin=true` 인데 와스크 프레임이 아니라면 창 위를 가린 다른 프레임이다. `focus=` 가 와스크 프레임인데 `시작` 줄이 없으면 핸들러가 안 불린 것, (2) `시작` 줄은 나오는데 샘플의 `left/bottom` 이 `target` 과 다르면 엔진 클램프나 다른 코드가 위치를 덮어쓰는 것, (3) `d` 가 실제 커서 이동과 안 맞거나 `uiEff`/`fEff` 가 예상(UI 스케일 0.7이면 0.700)과 다르면 스케일 문제. `시작` 줄의 `pt1` 은 앵커를 절대 좌표로 바꾸기 전의 원래 앵커다. **`UI/Drag.lua` 는 TOC 에 새로 추가된 파일이라 `/reload` 로는 로드되지 않고 클라이언트를 완전히 재시작해야 한다**(재시작 전에는 폴백 경로로 동작).
  - **창 크기 단계(소/중/대)**: 제목 줄 `설정` 버튼 바로 왼쪽(4px 간격, 폭 48)의 크기 버튼(문구는 단계 이름 없이 배율만: `90%` · `100%` · `125%`, 답변 팝업 제목 줄의 배율 버튼과 같은 모양·폭)을 누를 때마다 `소 -> 중 -> 대 -> 소` 순서로 바뀌고 바로 반영된다. 배율은 소 0.9, 중 1.0(기본), 대 1.25이며 `UI/Kit.lua` 의 `A.SCALE_STEPS` 표 한 곳에 있다. 배율 조정은 이 표만 바꾸면 된다. 구현은 메인 창 `WowAskFrame` 하나에 `SetScale` 을 거는 방식이다. 설정 창, 대화 목록, 삭제 확인 팝업, 가림막은 모두 이 창의 자식이라 같이 커지고, 실행 아이콘(UIParent 직속, `pos2` 는 아이콘 자신의 단위)은 제외한다. 저장값은 `WowAskDB.scaleStep`(`"s"` 또는 `"l"`, 중이면 없음, 그 밖의 값은 중으로 읽는다)이고 `/reload` 뒤에도 유지된다. 창을 만들 때 저장 크기·위치를 읽기 전에 배율을 먼저 적용하므로 `WowAskDB.pos/size`(프레임 단위)가 어긋나지 않는다. 단계를 바꾸면 크기 버튼의 오른쪽 끝(세로 가운데, `A.ScaleButtonAnchor()` 가 설정 버튼과 크기 버튼의 앵커·폭에서 계산)을 화면에서 제자리에 두고 앵커를 `BOTTOMLEFT` 로 다시 잡은 뒤 `A.ClampPos` 로 화면 안에 넣고 위치를 새 단위로 저장한다. `설정` 버튼이 크기 버튼 오른쪽에 있으므로 연달아 눌러도 커서가 `설정` 버튼으로 넘어가지 않는다. 확대(중→대)와 소→중은 버튼 안 어느 지점을 눌렀든 다음 클릭도 크기 버튼 위다. 대→소(0.72배)는 버튼 오른쪽 약 72% 구간만 크기 버튼에 남고 나머지는 왼쪽 빈 제목 줄로 간다. 한계: 화면 오른쪽 끝에 붙은 창을 키우면 화면 안 보정이 고정점보다 우선해 창이 안쪽으로 당겨지고 버튼 위치가 바뀐다. 이때 누르던 지점이 `설정` 버튼 위에 올 수 있다(오프라인 시험에서 확인한 계산 `[관찰]`, 코드로 보정하지 않는다). 최대 크기(`A.MaxSize`)는 UIParent 90% / 배율이다. 화면에 맞춰 줄이는 것은 표시만 하고 저장 크기(`size`)는 그대로 두며, 단계를 바꾸거나 다시 접속하면 저장 크기에서 다시 맞춘다(사용자가 손잡이로 바꾼 크기는 저장된다). 대에서 손잡이로 한 축만 바꿔도 화면에 맞춰 줄어 보이던 다른 축까지 그 값으로 저장된다. 저장을 막는 동안 오류가 나도 억제 상태는 반드시 풀린다. 드래그 중(직접 구현과 엔진 폴백 모두)에 바꾸면 드래그를 먼저 끝낸다. 이동·크기조절(`UI/Drag.lua`)은 프레임 유효 스케일을 이미 쓰므로 그대로 1:1 로 움직인다. 글꼴·종족 색 전환과는 서로 건드리지 않는다. 투명 모드 중에도 제목 줄 버튼이라 누를 수 있다. 배율 근거(픽셀 환산은 계산값이고 가독성은 인게임 확인 `[미검증]`): WoW UIParent 높이는 768 / UI 스케일 단위다(`docs/07-lua-external-ipc-research.md`, 이 모델은 `[미검증]`). 1080p·UI 스케일 0.7 이면 UIParent 약 1097 단위, 1단위 약 0.98px 이라 본문 16 은 중 약 15.7px, 대 약 19.7px, 보조 13 은 소 약 11.5px 다. 대의 최대 창 높이는 553 / UI 스케일 프레임 단위라 기본 높이 720 은 UI 스케일 약 0.77 이하에서 그대로 들어가고, 그보다 크면 대에서 표시 크기가 줄어든다. 1.5 는 UI 스케일 1.0 에서 최소 창(520 x 1.5 = 780)도 화면 90%(691)를 넘어 고르지 않았다. UI 스케일 0.7 에서는 1.5 의 최소 창(780)은 90%(987) 안에 들지만 기본 높이 720 x 1.5 = 1080 은 넘어 표시 크기가 줄어든다(계산). 소 0.9 가 UI 스케일 0.7 환경의 가독 하한인지는 인게임에서 확인할 `[미검증]` 이다. 갓존슨은 가방·은행·지도·상점 창에 `덜 노안 모드`와 `노안 모드`(최대 1.5, 화면에 맞춰 제한) 버튼을 따로 두고, 켜진 버튼을 다시 누르면 원래 크기로 돌아간다. 덜 노안 모드는 가방·은행에서 1.25(`ApplyBagZoom` 이 `ZoomFactor` 값을 그대로 씀)이고, 지도·상점 등은 원래 크기와 노안 모드 크기의 중간값 `(base+target)/2`(툴팁 "중간 크기로 확대합니다")라 1.25 는 근사다 `[관찰: GodJohnsonGoldBorder/BagQuickSettings.lua 491·1335행, MapQuickSettings.lua 770행]`. 와스크는 버튼 하나로 세 단계를 돈다. 계약 11.2.
  - 글꼴은 본문 16, 제목 18, 보조 13이다. 1080p·UI 스케일 0.70 이면 1단위가 약 0.98px 이라 본문은 약 15.7px 로 보인다(계산, `[미검증]`).
  - 모든 좌표는 창 크기에서 계산한다. 폭이 모자라면 버튼을 줄바꿈한다.
- **화면 구성(위에서 아래로)**:
  - 헤더: 왼쪽 위 모서리에 걸친 원형 로고(지름 60, 창 왼쪽·위 가장자리 밖으로 14 나옴), 그 오른쪽에 제목과 부제, 오른쪽에 닫기 X 와 제목 줄 버튼들(`설정`, `투명 모드` 등), `설정` 바로 왼쪽에 `100%` 형식의 크기 버튼(크기 단계), 아래 캐릭터·위치 줄(로고 오른쪽 `A.TITLE_X` 에서 시작)
  - **제목 줄 원형 로고(메달리온)**: `UI/Window.lua` `buildLogo` 가 제목 줄(`header` 층) 텍스처로 만든다. 동전처럼 겹친 원판 넷(`A.LOGO_DISCS`: 금색 바깥 테두리 지름 `A.LOGO_D` 60 색 `frameHi` > 어두운 홈 55 색 `bg` > 어두운 금색 안쪽 선 53 색 `border` > 바탕 50 색 `bar`) 위에 브랜드 아이콘(`A.BRAND_ICON`, 바탕과 같은 50). 전부 OVERLAY 텍스처(하위 1~5)라 제목 줄 밑줄(OVERLAY 하위 0)보다 위에 그려져 밑줄이 원을 가로지르지 않는다. 모두 창 `TOPLEFT` 에서 (16, -16) 만큼 떨어진 같은 중심이라 창 왼쪽·위 가장자리 밖으로 14 나오고 안으로 46 까지 들어온다. 다섯 조각 모두 게임 내장 원형 마스크 `Interface\CharacterFrame\TempPortraitAlphaMask`(`A.LOGO_MASK`)를 `CreateMaskTexture` + `AddMaskTexture` 로 걸어 원이 되고, 조각마다 마스크가 하나다. 이 마스크 그림과 API 는 같은 클라이언트의 갓존슨 애드온이 쓰는 것을 확인했다 `[관찰: GodJohnsonGoldBorder/Home404.lua, PortraitPreview.lua]`. 브랜드 아이콘(방패 말풍선)도 같은 마스크로 자르고 그림의 안쪽 범위(`A.LOGO_ART_COORD`)만 써서 파란 바탕과 W 가 원에 꽉 차게 보인다(말풍선의 모서리와 꼬리는 원 밖이라 잘린다). 새 Media 파일과 TOC 줄이 없어 `/reload` 만으로 적용된다. 색은 테마 토큰이라 종족·진영이 바뀌면 다시 칠해진다. 프레임이 아니라 텍스처라 마우스를 받지 않고 제목 줄 이동에 영향이 없으며, 투명 모드에서 제목 줄과 함께 그대로 보인다. 폴백: 마스크 API 나 마스크 그림을 읽지 못하면 원판을 모두 숨기고 마스크 없는 작은 아이콘(`A.LOGO_ICON` 44, 전체 그림)만 같은 자리에 둔다. 아이콘 그림을 읽지 못하면 조각을 모두 숨긴다. 제목 줄 아래로 로고가 46 까지 내려오므로 캐릭터·위치 줄을 오른쪽(`A.TITLE_X` = 54)으로 옮겼고 대화 목록(위쪽 64)과 접기 탭은 로고 아래다. 설정 창 가림막은 제목 줄 아래(33)를 덮으므로 설정 창이 열려 있는 동안 로고 아랫부분은 가림막 색으로 어두워진다. 화면 가장자리 보정(`A.ClampPos`)은 창 사각형 기준이라 창을 화면 위·왼쪽 끝에 붙이면 로고의 튀어나온 부분이 화면 밖으로 나갈 수 있다. 게임 안 실제 모양은 `[미검증]`. 시험: `--only logo`(조각 크기·앵커·걸침, 마스크, 겹침 없음, 폴백 3종, 테마, 투명 모드, 층, 크기 단계; 모의로만 확인).
  - 스크롤 대화 영역: 마우스 휠로 스크롤한다. 새 메시지가 오면 맨 아래로 자동 스크롤하고, 사용자가 위로 올려 둔 상태면 위치를 유지한 채 `↓ 새 답변` 버튼을 보인다.
  - 추천 버튼: `추천 사냥터`, `다음 레벨 성장`, 예시 버튼 2개(누르면 ask로 전송). **4개 모두 항상 표시**한다(사용자 검수로 계약 12.1의 "대화가 비었을 때만"을 바꿨다). 폭이 모자라면 버튼을 숨기지 않고 다음 줄로 넘기며, 늘어난 줄만큼 미리보기와 대화 영역을 위로 올린다.
  - 입력 줄: EditBox, `전송`, `i`(미리보기 펼치기/접기, 기본 접힘), 글자 수 `N/200`. 입력 줄 바로 아래가 상태 줄이다
  - 상태 줄: `슬롯 남음`, 슬롯 리로드 아이콘(새로고침 그림, 툴팁 `채팅 슬롯 소진: 클릭하면 게임을 리로드합니다 (남음 n/256)`, 슬롯이 부족할 때)
- **말풍선**:
  - 사용자는 오른쪽 파랑, 도우미는 왼쪽 회색에 와스크 로고 아바타(`A.BRAND_ICON`, 텍스처가 없으면 `WF` 글자)가 붙는다. 도우미 말풍선 아래에는 메타 줄(`신뢰도 높음 · 출처 · 캐시 · N초`)과, low일 때 노란 `근거가 약합니다`가 나온다.
  - 조회 중 말풍선은 `생각하는 중` + 점 순환(0.4초) + 경과 초를 보이고 `취소` 링크가 있다.
  - 오류 말풍선은 붉은 테두리이고 `다시 시도` 링크가 있다. 시간 초과와 취소도 오류 말풍선으로 남는다.
  - 최대 폭은 대화 영역의 78%(아바타 제외)다. 높이는 `SetWordWrap` + `GetStringHeight`로 재고, 0이면 다음 프레임에 다시 잰다(최대 3회).
  - 메모리에는 60개, SV에는 20개까지 둔다.
- **전송 변경**:
  - Q에 `turn`(sid 안 질문 순번)이 붙는다.
  - 대화 지우기는 제거됐다(스레드 삭제로 대체, 위 `대화 지우기 제거` 참고).
  - quests는 `id,lv,done,title` 항목을 `~`로 이은 형식이다(15개, 제목 30자, `,`·`~` 제거). 폴백 `GetQuestLogTitle`은 id가 없으면 0을 쓴다.
  - `ilvl`과 `items`(착용 아이템 ID 쉼표 연결)를 보낸다.
  - 3500바이트를 넘으면 items, quests 뒷부분, profs, text 순으로 줄인다.
  - 미리보기에 `장비 템렙 N`, `착용 N부위`가 추가된다.

## v1.3 API 우선순위와 시크릿 값 (계약 10절)
- **시크릿 값 처리**: 모든 게임 API 호출은 `A.CallG`/`A.CallP`/`A.Call`을 거친다. 이 함수들은 pcall 결과에서 `issecretvalue(v)`가 참이거나 `canaccessvalue(v)`가 거짓인 반환값을 nil로 바꾼다(두 함수가 없으면 통과). 테이블 필드는 `A.Field`로 읽는다. 위젯 메서드 반환값(`GetText`, `GetChecked`, `GetPoint`)도 같은 필터를 거친다. 읽을 수 없는 값은 사용·연결·비교하기 전에 버리고 해당 필드를 생략한다. Q 기본 필드(race/faction/class/level/locale)도 마찬가지다.
- **수집 API 우선순위**:
  - talents: `C_ClassTalents.HasUnspentTalentPoints()`의 classPoints+specPoints. 이 API가 있으면 값을 읽을 수 없어도 폴백하지 않고 생략한다. API가 없을 때만 `GetUnspentTalentPoints`, `UnitCharacterPoints` 순으로 쓴다.
  - spec: `C_SpecializationInfo.GetSpecialization()`으로 인덱스를 얻고 `GetSpecializationInfo(idx)`의 두 번째 값(이름)을 20자까지 쓴다.
  - quests: `C_QuestLog.GetInfo(i)` 표가 1순위다. `GetQuestLogTitle`은 `GetInfo`가 없을 때만 쓴다. 개수는 `C_QuestLog.GetNumQuestLogEntries`, 없으면 전역 `GetNumQuestLogEntries`.
  - profs: `GetProfessions` + `GetProfessionInfo`(name, _, rank)가 1순위이고, 스킬 라인 헤더 스캔은 폴백이다.
  - subzone: `GetSubZoneText`, 없으면 `GetMinimapZoneText`.
- **창 구성**:
  - 창은 `BackdropTemplate`에 `Interface\Buttons\WHITE8X8` 단색 배경과 테두리를 쓴다. 제목 줄은 자식 BackdropTemplate 프레임이고, 닫기는 `UIPanelCloseButton`이다.
  - 버튼은 `UIPanelButtonTemplate`, 입력 칸은 `InputBoxTemplate`, 체크박스는 `UICheckButtonTemplate`이다. `BasicFrameTemplateWithInset`은 쓰지 않는다.
  - 템플릿이 없으면 템플릿 없는 위젯으로 폴백한다.

## 슬롯 윈도우 / 적응형 폴링 (계약 4절 v1.2) — 폴링 시각과 종료 판정은 v11.0 절이 대체
- 폴링 시각은 `2`초, 그다음 `max(10, 0.8*medianMs/1000)`초(60초 상한, 소수 1자리)이고, 이후 5초 간격으로 60초까지 시도한다. `medianMs`는 `history` 중 성공 건의 ms 중앙값이며, 없으면 28000이다.
- 폴마다 `nextSlot` 슬롯 1개를 로드한다. `qid`가 일치하고 status가 ok/error이면 완료, 아니면 다음 시각에 다음 슬롯을 로드한다. 마지막 시각까지 실패하면 `GIVEUP timeout`과 "시간 초과"를 표시한다.
- 질의 중 슬롯이 65에 도달하면 `GIVEUP slots`를 보내고 "슬롯이 소진되었습니다. /reload 후 다시 시도하세요"를 표시한다. 소진 상태에서는 질의를 보내지 않는다.
- 시작할 때 256개 슬롯을 `IsAddOnLoaded`로 확인해 첫 미로드 슬롯을 `nextSlot`으로 정하고, 로드된 수를 `HELLO.slots_loaded`에 넣는다.
- `WowAskDB.reloadProbe = {before=<이 세션의 로드된 슬롯 수>, t}`를 슬롯을 로드할 때마다 갱신한다. 다음 시작 때 그 값과 현재 `slots_loaded`를 `reload_before`/`reload_after`로 보낸다. 리로드 뒤 로드 상태가 초기화되는지 측정하기 위해서다.

## UI 층 순서
모든 UI 프레임의 strata/level 기준은 `Core/Core.lua`의 표 `A.Z` 한 곳에서 정한다. 프레임 level = 층 level + offset이다. 정식(`WowAsk`)과 dev(`WowAsk-dev`)가 함께 로드되면 이 값에 애드온 묶음 기준이 더해진다(아래 "두 애드온이 함께 로드될 때").

| 층 (`A.Z` 키) | strata | level | 대상 |
|---|---|---|---|
| `launcher` | MEDIUM | 10 | 실행 아이콘(미확인 답변 배지 `+n` 은 이 프레임의 그림 칸이라 같은 층이다) |
| `window` | DIALOG | 10 | 메인 창 배경 (캐릭터 줄·미리보기·상태 글자는 이 프레임의 FontString) |
| `chat` | DIALOG | 20 | 대화 스크롤(+0), 스크롤 내용(+1), 말풍선·아바타·참조 버튼·`취소`/`다시 시도` 링크(+2), 그 하위(+3) |
| `controls` | DIALOG | 30 | 입력, `전송`, 추천 버튼, `i`, 대화 스크롤바(트랙 +0, 썸 +1), 좌측 대화 패널(+0)과 항목·`새 채팅`·이름 입력·접기 탭(+1) |
| `float` | DIALOG | 40 | `↓ 새 답변` (대화 영역 위에 뜬다) |
| `alert` | DIALOG | 42 | 슬롯 리로드 버튼 |
| `grip` | DIALOG | 44 | 크기 조절 손잡이 |
| `picker` | DIALOG | 46 | 퀘스트 고르기: 바깥 클릭 받이(+0), 목록 팝업(+1), 목록 줄(+2) |
| `header` | DIALOG | 50 | 제목 줄(+0, 원형 로고 텍스처 포함), `설정`·`크기`·`투명 모드`·X(+1) |
| `popup` | DIALOG | 60 | 답변 팝업: 바탕(+0), 스크롤(+1), 내용(+2), 말풍선(+3~), 제목 줄(+20), 제목 줄 버튼(투명 모드·배율·X, +21), 크기 조절 손잡이(+22) |
| `modal` | FULLSCREEN_DIALOG | 10 | 설정 창(기억 탭 포함) 가림막 (반투명, 제목 줄 아래 창 전체, 마우스·휠 흡수) |
| `overlay` | FULLSCREEN_DIALOG | 20 | 설정 창(+0, 불투명, 탭 본문과 기억 탭 포함)과 모든 자식(+1~). 닫기 버튼만 +4(`A.SETTINGS_CLOSE_OFFSET`): 탭 본문 위젯이 닫기 줄 자리를 덮어도 눌리도록 본문 하위 프레임(최대 +4)과 같거나 위에 두고, 확인 팝업(+5)보다는 아래 |
| `onboard` | FULLSCREEN_DIALOG | 40 | 시작 안내 창(+0)과 그 자식(+1~). `UI/OnboardDialog.lua` 가 로드될 때 층 표에 스스로 등록한다. 설정 창(overlay) 위 |
| `tooltip` | TOOLTIP | - | GameTooltip (클라이언트 기본값, 애드온이 바꾸지 않는다) |

규칙:
- **새 프레임은 반드시 층을 거친다.** UI/ 아래 파일에서는(`UI/Kit.lua`의 `A.ui.kit`) `makeFrame(ftype, name, parent, templates, layer, offset)`/`makeButton(..., layer, offset)`으로 만든다. `layer`를 주면 그 층에 두고, 생략하면 부모 층의 offset+1을 물려받는다(말풍선·참조 버튼·링크·패널 자식). 다른 경로로 만든 프레임은 생성 직후 `A.ApplyZ(frame, layer, offset)`을 호출한다. `SetFrameStrata`/`SetFrameLevel`을 직접 부르지 않는다.
- `A.ApplyZ`는 층이 없는 하위 프레임(템플릿이 만든 것 포함)을 `GetChildren` 재귀로 부모 level+1에 맞춘다. 부모의 `SetFrameLevel`은 자식에게 전파되지 않으므로 이 재귀가 필요하다. 자기 층이 있는 자식은 건너뛴다.
- `SetScrollChild`는 내용 프레임 level을 바꿀 수 있어서, 그 뒤에 `A.ApplyZ(U.content, "chat", 1)`로 다시 고정한다.
- 창, 설정 창(기억 탭 포함), 퀘스트 고르기, 구독·모델 선택 팝업, 확인 팝업이 열릴 때 `A.ReapplyZ()`가 이 애드온 묶음을 맨 위로 올리고 등록된 모든 프레임에 같은 순서로 다시 적용한다.
- 한 층의 최대 깊이(chat 층은 +3)는 같은 strata의 다음 층까지 간격(10)보다 작아야 한다. zorder 테스트가 이를 검사한다.
- 설정 창(기억 탭 포함)과 가림막은 strata를 FULLSCREEN_DIALOG로 한 단계 올렸다. 대화 영역의 level이 클라이언트 사정으로 바뀌어도 패널이 위에 남는다. 가림막은 제목 줄을 덮지 않아서 `기억` 재클릭과 X가 동작한다. 패널은 닫기 버튼, `기억` 재클릭, ESC(`UISpecialFrames`에 `WowAskSettingsPanel` 등록)로 닫히고, 닫히면 가림막도 함께 숨는다.

### 두 애드온이 함께 로드될 때 (정식 + dev)
두 애드온은 같은 층 표를 쓰므로 그대로 두면 같은 strata/level 에 겹쳐 한 애드온의 설정 창 위에 다른 애드온의 본문이 올라오는 식으로 섞인다. `Core/Core.lua`의 같은 구역이 애드온 단위로 묶고 묶음 안의 층 순서는 그대로 둔다.
- **등록부**: 두 애드온이 전역 `WaskZOrder`(`A.Z_GLOBAL`, 변형과 무관한 한 이름)에 자신을 등록한다. `order` = 애드온 이름(뒤 -> 앞, 마지막이 맨 위 묶음), `inst[이름].reapply` = 그 애드온이 자기 프레임에 층을 다시 적용하는 함수. 나중에 로드된 애드온이 맨 위로 시작한다. 등록부 판(`v`)이 다르면 덮어쓰지 않고 각자 혼자인 것처럼 동작한다.
- **묶음 기준**: 맨 뒤 묶음의 순위는 0, 한 칸 앞마다 1 증가한다. 프레임 level = 순위 x `A.Z_SPAN`(200) + 층 level + offset. 한 묶음의 모든 프레임(말풍선, 팝업, 설정 창, 가림막, 확인 팝업 포함)이 연속 구간에 모이므로 다른 애드온의 패널이 사이에 끼지 않는다.
- **strata 통일**: 두 묶음은 모두 DIALOG 와 FULLSCREEN_DIALOG 를 쓰므로 strata 로는 묶음을 가를 수 없다. 둘 이상이 로드된 동안에는 창 층(DIALOG, FULLSCREEN_DIALOG)을 FULLSCREEN_DIALOG 한 strata 로 모으고, 원래 FULLSCREEN_DIALOG 였던 층(`modal`, `overlay`)에 `A.Z_BIAS`(100)를 더해 안쪽 순서(설정 창 > 대화·팝업)를 그대로 둔다. 실행 아이콘(MEDIUM)과 GameTooltip(TOOLTIP)의 strata 는 그대로이고 실행 아이콘은 level 만 묶음을 따른다. 하나만 로드되면 이 규칙은 아무 일도 하지 않고 위 표의 값 그대로다.
- **맨 위로 올리기** (`A.ZRaise`): 이 애드온의 프레임을 마우스로 누를 때(처음 층을 받을 때 `HookScript("OnMouseDown")` 를 한 번 건다. 이미 `SetScript("OnMouseDown")` 를 쓰는 곳(제목 줄, 창 본체, 크기 손잡이, 팝업 제목 줄, 실행 아이콘, 스크롤바 트랙·썸)은 그 핸들러가 `A.ZRaise()` 를 직접 부른다), 창·설정 창·퀘스트 고르기·구독·모델 선택 팝업·확인 팝업이 열릴 때(`A.ReapplyZ`), 답변 팝업을 띄울 때(`A.PopupShow`), 끌기·크기 조절을 시작할 때(`A.DragBegin`). 이미 맨 위이거나 하나뿐이면 아무것도 다시 쓰지 않는다. 순서가 바뀌면 모든 애드온이 자기 프레임에 층을 다시 적용한다. 모든 `SetFrameStrata`/`SetFrameLevel` 호출은 `pcall` 로 감싼다. 애드온 프레임은 보호 프레임이 아니라서 전투 중에도 허용될 것으로 보지만 실제 클라이언트에서는 `[미검증]`이다.
- **설계 선택과 이유**: 더 단순한 안은 애드온마다 고정 오프셋(dev 가 항상 위)을 주는 것이다. 이 안은 "가장 최근에 만진 애드온이 위"를 만들 수 없고(정식을 누르는데 dev 창이 계속 위), strata 통일 없이는 한 애드온의 FULLSCREEN_DIALOG 설정 창이 다른 애드온의 DIALOG 본문 위에 남는 문제도 그대로다. 등록부와 올리기는 `Core/Core.lua` 의 한 구역에 모여 있고, 하나만 로드되면 동작이 같으므로 후자를 골랐다.
- **한계**: 묶음은 (10000 / 200 =) 50개까지 구별된다. 등록부가 없는 옛 판(이 구역이 없는 빌드)의 애드온과 함께 로드되면 그 애드온은 묶음에 들지 못해 예전처럼 섞이므로 두 애드온이 모두 이 빌드여야 한다. 새 TOC 파일이 없어 `/reload` 로 적재된다.

## SavedVariables `WowAskDB`
`pos`(런처 위치), `medianMs`, `history`(최근 20건 `{intent, ms, slotsUsed, ok}`), `last`(최근 결과 1건), `reloadProbe`, `lastError`, `raceTheme`(테마 선택: 진영 키 `Alliance`/`Horde`(진영 공통), 종족 키. 자동이면 없음, 예전 값 `"off"` 는 읽을 때 진영 공통), `font`(글꼴 선택: `"wask"`, 전체 공통 글꼴이면 없음), `scaleStep`(창 크기 단계: `"s"` 소, `"l"` 대, 중이면 없음). 질문 텍스트는 저장하지 않는다.

## 가정 / 계약과 다른 점
1. **PUMP 길이**: "payload 길이 합이 3900"을 줄마다 payload(`n=<i>;pad=…`)가 3900바이트인 것으로 해석했다.
2. **폴링 종료 시점**: 마지막 폴 시각(예: medianMs 없음 → 57.4초)에 실패하면 바로 시간 초과로 처리한다. 60초까지 따로 기다리지 않는다.
3. **슬롯 소진 시**: 질의 중 슬롯이 다 떨어지면 `GIVEUP reason=slots`를 보낸다(계약에 없는 reason 값).
4. **취소 경로**: 계약 UI에 취소 버튼이 없어 `/wask cancel`로만 취소한다.
5. **API 결손 시 Q 값**:
   - race/class/faction/locale은 빈 문자열, level은 0으로 보낸다. 백엔드 검증에 실패하면 시간 초과로 끝난다.
   - `C_Log` 또는 `LoadAddOn`이 없으면 질의 자체를 막고 안내 문구를 띄운다.
6. **전문기술 수집**: 클래식 스킬 라인은 헤더 이름(`전문 기술`, `보조 기술`, `Professions`, `Secondary Skills`) 아래 항목만 모은다. 다른 로캘에서는 profs가 생략된다.
7. **질문 텍스트 정리**: 제어문자는 `%c`가 아니라 명시 범위(`\0-\31`, `\127`)로 지운다. `%c`는 로캘에 따라 UTF-8 바이트를 지울 수 있다(mock에서 한글이 깨지는 것을 확인했다).
8. **CR 처리**: 이스케이프 시 CR은 `%0A`로 보낸다(PoC와 같다).

## 오프라인 테스트
```
<venv>\Scripts\python.exe -X utf8 dev\WowAsk\tests\run_tests.py [--flush-bytes 49152] [--only <이름>] [--keep <dir>]
```
- `mock_wow.py`(lupa Lua 5.1) 개요:
  - 가상 시계를 쓰고, `io/os/require/dofile/loadfile/package/debug`는 제거된 상태다.
  - `C_Log`는 버퍼링 모델(`--flush-bytes`, 0이면 즉시 기록)이다.
  - `LoadAddOn`은 슬롯 Data.lua를 처음 한 번만 실행한다.
  - 위젯 메서드는 명시 목록만 있다. 목록에 없는 메서드에 접근하면 기록하고 테스트가 실패한다(템플릿이 없을 때의 `SetBackdrop`만 허용).
  - 금지 API(`UnitName`, `SendChatMessage`, `GetMoney` 등)는 호출되면 기록한다.
- `fake_backend.py`: 버퍼에서 내려온 줄만 본다. HELLO에서 256슬롯을 리셋하고, Q 뒤 지연 시간이 지나면 윈도우 12개에 응답을 쓴다. 지연·ok/error·cached·conf·무응답 모드를 지원한다.
- 시나리오:
  - syntax, hello
  - hunt_growth(적응형 스케줄과 medianMs 반영, 이어쓰기)
  - cache(2초 적중), timeout, error
  - exhaust(GIVEUP slots, 슬롯 리로드 버튼, 전투 중 비활성, 팝업에서 확인할 때만 ReloadUI)
  - reload_confirm(10% 경계 25/26, 버튼 하나로 통합, 취소·확인, 전투·질문 중, 이중 팝업 방지, ESC, 언어 탭 경유, 투명 모드, 영문, 최소 창, 두 애드온 층)
  - reload(새 sid, reload_before/after, 슬롯 상태가 리셋되는 모델과 유지되는 모델)
  - combat, api_missing(템플릿·C_AddOns·C_Timer·메타 API 결손), ask(EditBox Enter, 200자, 미리보기=전송)
  - meta_always(체크박스 없음, 저장값 `includeMeta=false` 를 무시하고 지움, 미리보기와 Q 에 메타 포함), size(3500바이트 상한 줄이기), cancel
  - fallback(모던 API가 없을 때 폴백 경로), secret(감춘 값을 버리고 필드 생략, 감춘 값을 연결·비교하면 mock이 에러를 낸다)
  - widgets(BackdropTemplate, WHITE8X8, UIPanelCloseButton, 위젯 템플릿)
  - zorder_dual(정식+dev 동시 로드: 하나만 로드할 때 층 값 골든(`golden/zorder_single.txt`), 두 묶음이 연속 구간에 모여 끼어들지 않음, 묶음 안쪽 순서 유지, 누르기·열기·끌기·팝업 표시로 맨 위, 퀘스트 고르기·SEL 팝업·확인 팝업·답변 팝업의 층, 등록부 판 불일치)
  - zorder(UI 층 순서: 모든 프레임의 strata/level이 `A.Z`와 일치, 설정 창 > 말풍선·대화 영역, 패널 자식 > 패널, 패널이 열린 동안 늦게 생긴 말풍선도 아래, 가림막의 마우스·휠 흡수와 덮는 범위, 닫기 3경로, 창 크기·UIParent 크기 무관). mock은 strata 상속, 생성 시 부모 level+1, 부모 level 비전파, `SetScrollChild`의 level 상승, 템플릿 하위 프레임(`MOCK.templateSub`)을 흉내 낸다.
  - info_guide(v13.17 설정 > 정보 탭과 기본 탭의 서비스 연결: 탭 7개와 폭, 슬래시(`설치` 는 알 수 없는 탭), 정보 값과 읽기 전용 입력칸, 연결 확인 중/연결됨/연결 안 됨과 저절로 다시 그리기, 설치 방법 버튼과 주소 입력칸(선택, 읽기 전용, 상태가 바뀌어도 유지), 경로가 화면·메모리·저장값에 없음, 설치 탭 코드가 남지 않음, 연결 함수 오류). 서비스 쪽은 `python -X utf8 -m unittest tools.wowf_ask.test_info_paths`
  - license_tab(v13.14 설정 > 라이선스 탭: 항목 수와 생성 데이터 일치, 필수 항목 사실, 읽기 전용 출처 칸, 이전/다음과 휠 넘기기, 높이와 겹침, 두 글꼴 선택의 글자 폭, 확인 필요 표기, 툴팁, 슬래시와 별칭)
  - settings_tabs(v13.9 설정 창 탭(v13.17 에서 6개): 전환, 연동 내용 보존, 페르소나 연결 구멍, 기억 탭(제목 줄에 기억 버튼 없음), 슬래시 탭 지정, 설정 창 안 문구가 구역 제목 `테마 / 종족 색`·`글꼴`로 읽힘(경로 표기 `설정 >` 와 `화면`, `끄기` 없음), 높이, 재칠, 구역 목록), race_faction(종족 색 진영 제한: 진영별 버튼 목록, 반대 진영 거부, 공통 팔레트, 저장값 무시)
  - race_theme(v13.7 종족 색: 종족별 팔레트 선택, 진영·알 수 없는 종족·읽지 못함 폴백, 공통(저장된 off 포함)·직접 선택·저장값 검증, 설정 버튼과 슬래시, 열린 창 즉시 반영(투명 모드·창 크기 포함), 의미 색 불변, 대비비 4.5:1, 보라 계열 없음, `race-palettes.json` 이 Lua 표와 일치)
  - font(v13.8 글꼴: 기본 전체 공통 글꼴, 와스크 글꼴 선택·저장, 크기 보존, 기호 칸, `SetFont` 실패 대체와 재시도, 설정 구역, 슬래시, 저장값 방어)
  - indent, indent_plain, indent_guard(v13.2 들여쓰기·걸이식 줄바꿈), format, format_edge, format_growth, format_status(v13.4 답 서식: 목록·머리말·금액 색, 빈 줄 간격, 링크·버튼·투명 모드·창 크기 유지)

## 구독 사용량 줄 (계약 46절) — 새 파일 `UI/Usage.lua`
- **받기**: 서비스가 끝난 레코드(`ok`/`error`)에 얹는 `usage` 를 `Query.lua` poll 이 `A.NoteUsage(rec.usage)`(pcall)로 넘긴다. `A.UsageClean` 이 허용 필드만 이름으로 골라 읽고(문자열 40자·`|` 와 제어 문자 제거, 퍼센트 0~100, 창 6개 상한, 모르는 필드 버림) 받을 수 없는 모양이면 마지막 값을 그대로 둔다. 저장은 `S.usage` 와 `WowAskDB.usageLast`(재접속 복원).
- **줄**: 위치는 입력 줄 바로 아래, 상태 줄 위(`K.Y_USAGE`, `K.ROW_USAGE`; 입력·칩·미리보기 줄이 그만큼 올라갔다). 글이 모자라면 추론단계, 모델, 제공자 순으로 줄인다(`…`). 막대 색은 70% 이상 주의(`C.warn`), 90% 이상 위험(`C.errBorder`), 그 밖은 `C.ok`(`level` 이 없으면 퍼센트로 계산). 막대에 보이는 창(`binding`)은 서비스가 고른 값을 그대로 쓴다(리셋이 가장 이른 창, 한도에 닿은 창이 있으면 그 창. 애드온이 다시 고르지 않는다). 서비스가 `warn` 을 주면(다른 창이 90% 이상) 퍼센트 오른쪽에 위험 색 `!` 가 붙는다(그 칸만큼 글 칸이 줄어든다). 이벤트 값 30분, 명령형 값 15분이 지났거나 `stale`·기준 창 리셋 뒤면 흐리게 그린다. 값이 없거나 `empty`·`unsupported`·`not_ready` 면 막대 없이 회색 `사용량 정보 없음`(제공자·모델·추론단계를 알면 앞에 둔다). 추론단계를 모르면 `—`. 투명 모드에서는 숨긴다.
- **툴팁**: 창은 1~6개이고 라벨은 서비스가 준 문자열 그대로다(모르는 종류는 원문, 24자 상한). 창마다 `라벨  NN%  리셋까지 N시간 M분`(지났으면 `리셋됨(확인 전)`, 막대의 창에는 `기준`), `warn` 이면 `다른 창이 거의 찼습니다`, `N분 전 값`, 오래됨 안내, 이벤트 값이면 `다른 곳에서 쓴 사용량은 반영되지 않을 수 있습니다`.
- **번역**: 서비스가 한국어로 보내는 창·단계·추론 라벨은 `L(라벨)` 로 번역하고(`Locale/En_UI.lua`) 모르는 라벨은 그대로 통과한다. 단계·추론의 `기본` 은 설정 탭 `기본`(General)과 뜻이 달라 `기본 모델`·`기본 추론` 키로 보인다.
- `UI/Usage.lua` 가 로드되지 않아도 창은 만들어지고 이 줄만 빠진다(`Window.lua` 의 `usageCall`). 새 TOC 파일이라 /reload 만으로는 로드되지 않는다(클라이언트 재시작).

## 구독·모델 선택 (계약 47절, 설계 docs/36i) — 새 파일 `Query/Select.lua`, `UI/SelectMenu.lua`
- **트리거**: 사용량 줄의 이름 글(`제공자 / 모델 / 추론`)이 눌리는 투명 버튼이고 오른쪽에 `▼`(게임 글꼴 칸). 막대·퍼센트 쪽은 줄의 기존 툴팁 그대로다. 이름 글은 화살표 칸(14)만큼 좁혀 맞춘다.
- **공급사 아이콘**: 사용량 줄의 이름 글 앞에 경로의 공급사 아이콘(14x14)이 붙고 글 시작이 아이콘 폭 + 간격(18)만큼 밀린다. 팝업의 구독 행도 점 뒤, 이름 글 앞에 같은 아이콘을 둔다(이름 글이 같은 폭만큼 좁아질 뿐 행 크기·클릭 영역·팝업 크기는 그대로). 아이콘은 `usage.route` 가 정확히 아는 경로 id(`claude.cli`·`claude.oauth`=Claude, `codex.cli`·`openai.siwc`=OpenAI, `gemini.agy`=Gemini)일 때만 보이고, 모르는 경로·경로 없음·이름 없음·텍스처 읽기 실패면 숨기고 글이 원래 자리에서 시작한다(흰 네모 폴백 없음). 줄의 그림 칸(Texture)이라 마우스를 받지 않고 새 프레임이 없어 층(SPAN)은 그대로며, 트리거 버튼이 아이콘부터 덮어 아이콘을 눌러도 팝업이 열린다. 오래된 값(줄 글 알파 .55)과 꺼진 행(알파 .5)은 아이콘도 같이 흐려진다. 매핑·색·칠하기는 `UI/Usage.lua` 의 `A.RouteIcon`·`A.PaintRouteIcon` 한 곳이다.
- **새 파일 `Media/wask-vendor-claude.tga`·`wask-vendor-openai.tga`·`wask-vendor-gemini.tga`**(32x32 흰 실루엣 + 알파, `tools/brand/make_icons.py` 의 `vendor_tga_files()` 가 대시보드 `logo-*.svg` 에서 만든다, docs/brand.md, NOTICE.md "공급사 로고")는 TOC 파일이 아니다(배포된 TOC 는 그대로). 아이콘 텍스처 목록 캐시 때문에 클라이언트를 완전히 재시작하기 전에는 읽지 못할 수 있고, 그동안은 게임이 기본 표시(없는 파일)로 칠할 수 있다 `[미검증]`. 색은 게임에서 `SetVertexColor`(Claude `#D97757`, Gemini `#3186FF`, OpenAI 는 글자색)로 입힌다.
- **묻기**: 팝업을 열 때 `SEL op=get`(마지막 응답이 60초 안이면 건너뜀), 구독을 고를 때 `SEL op=set rt=<경로 id> tr=<그 구독의 기억된 단계 id>`(단계를 바꾸는 값이 아니라 기억된 단계를 되돌려 보내는 값이다. 단계 잠금 이전의 서비스와도 구독 바꾸기가 되게 한다). 프레임 1개 + 예약 슬롯 1~2칸(제목 수집 CP 와 같은 방식). 질문 중, 제목 수집 CP 진행 중, 진행 중 SEL, 남은 슬롯 24 미만이면 보내지 않는다. 응답이 없으면 60초 쉰다.
- **보이기**: 연결이 확인된 구독만 오고(서비스가 거른다), 애드온은 구독 이름·퍼센트(한도 도달·—)·모델 단계 4개(기본/라이트/미디엄/하이)와 해석된 모델 이름만 보인다. **구독만 고를 수 있고 모델 단계는 읽기 전용이다(잠금)**: 단계 줄은 현재 단계에 ● 만 붙고 눌러도 반응이 없으며, 단계는 대시보드 개발 모드에서만 바꾼다(서비스도 단계 변경을 `tier_locked` 로 거부). 로그인·안내 확인·차단·추론 깊이는 하지 않는다. 응답의 `usage` 로 사용량 줄이 바로 바뀐다. 마지막 응답은 `WowAskDB.selLast` 에 두고 재접속 뒤 흐리게(확인 전) 보인다.
- 새 TOC 파일이라 /reload 만으로는 로드되지 않는다(클라이언트 재시작). 없으면 창은 그대로 만들어지고 트리거만 빠진다(`Window.lua` 의 `usageCall`, `Usage.lua` 의 `A.SelectArrowReserve` 확인).
- 시험: `--only sel`(프레임·슬롯 읽기·보내기 전 확인·팝업 상태·고르기·툴팁·ESC/받이·투명 모드·최소 폭 640·영어·복원·모듈 없음·서비스 골든 `tests/golden/sel_*`), `--only vendor_icon`(공급사 아이콘: 경로별 텍스처·색, 모르는 경로 숨김, 글 시작 이동, 마우스 통과, 최소 폭, 읽기 실패, 흐림, 투명 모드, 영어, 팝업 행, 두 애드온 동시 로드).

## 답변 완료 알림 (계약 48절) — 새 파일 `Core/Notify.lua`, `UI/Popup.lua`
- **알림음**: 질문 하나가 `status ok` 로 끝날 때 한 번(와스크 창이 열려 있든 닫혀 있든). `PlaySoundFile(558127, "Master")`, 거짓을 돌려주면 `PlaySound(878, "Master")`. 번호와 채널은 `Core/Core.lua` 의 `A.SOUND` 한 곳이다. 진영·종족 분기와 오디오 파일은 없다. 오류·취소·무활동 종료, 중간 답, 제목 수집(CP), 구독 선택(SEL), 저장된 대화 복원, 이미 끝난 질의의 재수신에서는 나지 않는다(질의 ID 로 한 번만 처리). 전투 중에도 난다.
- **게임 소리가 꺼져 있을 때**: `Sound_EnableAllSound` 가 `0` 이면 재생을 시도하지 않고, 설정 > 알림에 한 줄 안내가 뜬다. `Sound_EnableSoundWhenGameIsInBackground` 가 `0` 이면 창이 활성 상태가 아닐 때 안 들린다는 한 줄 안내가 뜬다. CVar 는 읽기만 하고 바꾸지 않는다.
- **답변 팝업**: 질문이 끝난 순간 와스크 창이 닫혀 있으면 답변 전용 창(`UI/Popup.lua`, 이름 `WowAskAnswerPopup`)이 뜬다. 답 모양은 메인 창과 같다(`A.BubbleKit`: 같은 말풍선 렌더 함수, 테마, 글꼴, `{g:}{q:}{m:}` 링크, 참조 버튼). 대화 목록·입력줄·사용량 줄은 없고 입력칸이 없어 포커스를 빼앗지 않는다. 새 답이 오면 같은 팝업을 갱신한다. 오류로 끝나면 메인 창과 같은 오류 문구 한 줄과 `다시 시도` 링크를 보인다(소리 없음).
- **팝업 제목 줄**: 끌어서 이동(위치 `WowAskDB.popupPos = { x, top, s }` 저장: 프레임 단위 좌표와 그때의 배율, 화면 밖이면 안으로), 배율 버튼(`100%` 표시, 누를 때마다 80·90·100·115·130·150%), `투명 모드`(켜지면 `투명 해제`), 닫기 X. ESC 로는 닫지 않는다. 와스크 창을 열면 팝업은 닫힌다. 크기 단계(소·중·대)는 메인 창과 같고 팝업 배율(`WowAskDB.popupScale`)이 곱해진다.
- **팝업 크기**: 기본은 자동(내용 맞춤): 높이는 내용에 맞춘다(말풍선 + 참조 버튼 줄 + 여백 + 여유 `A.POPUP_SLACK` 8 + 제목 줄, 최소 `A.POPUP_MIN_H` 110, 최대 640 과 화면 70% 중 작은 값, 넘치면 휠). 폭은 기본 480이고 줄이지 않는다. 오른쪽 아래 손잡이(20x20, `UI/Drag.lua` 의 크기 끌기를 `bounds` 로 팝업 한계에 맞춰 쓴다)로 폭 300~화면 폭 90% 를 정하면 `WowAskDB.popupSize = { w, h }` 에 저장해 이후 답에도 쓴다(폭이 넓어지면 말풍선 글 폭도 팝업 폭까지 넓어진다, 메인 창의 38자 상한은 팝업에 없다). 높이는 8 이상 끌었을 때만 저장하며 **그 높이로 고정**한다(내용이 짧아도 그 높이, 더 길면 스크롤, 하한 110 ~ 상한 화면 높이 90%). 손잡이 오른쪽 클릭이나 설정 > 알림의 `팝업 크기·배율 기본으로` 버튼이 저장값을 지운다. 형식이 틀린 저장값은 `A.NotifyMigrate` 가 지운다.
- **팝업 투명 모드**: 메인 창 투명 모드(`UI/Ghost.lua`)의 도구(`A.MouseThrough`, `A.FadeFrame`)와 알파(`WowAskDB.ghostAlpha`)를 그대로 쓴다. 제목 줄 밖 모든 프레임의 마우스·휠·링크를 끄고(클릭이 게임 화면으로 통과) 바탕과 본문 알파를 낮춘다. 제목 줄(이동, 투명 해제, 배율, 닫기)만 상호작용이 남는다. 크기 조절 손잡이는 숨고 마우스가 꺼져 조절·기본으로가 되지 않는다. 켠 상태는 저장하지 않는다(새로 뜨는 팝업은 항상 불투명). 투명 중 새 답이 와도 투명 그대로 갱신한다.
- **설정 > 알림 탭**(`UI/Settings.lua`, 슬래시 `/wask 설정 알림`, 별칭 `notify`·`alerts`·`sound`): `답변 완료 알림음`(기본 켬)과 `미리 듣기` 버튼, `창을 닫았을 때 답변 팝업 표시`(기본 켬), `실행 아이콘에 새 답변 개수 표시`(기본 켬, 아래 배지 절). 저장값 `WowAskDB.notifySound`, `notifyPopup`, `notifyBadge`(없거나 불리언이 아니면 켬으로 채운다, `A.NotifyMigrate`). 미리 듣기는 알림음 설정과 상관없이 한 번 낸다(게임 소리가 꺼져 있으면 시도하지 않는다). 설정 창 탭은 7개가 됐다.
- **새 TOC 파일 둘**(`Core/Notify.lua`, `UI/Popup.lua`)이라 `/reload` 만으로는 로드되지 않는다. 클라이언트를 완전히 재시작해야 한다. 없으면 질의는 그대로 되고 알림만 빠진다(`A.NotifyQueryEnd` 가 없으면 부르지 않는다).
- 시험: `--only notify_sound`(소리 한 번, 진영 무관, 폴백, 설정, 실패·취소·중간 답·복원 무음, 게임 소리 꺼짐, 전투), `--only answer_popup`(뜨는 조건, 같은 렌더, 갱신, 투명 모드, 이동·위치, 닫기, 설정, 오류 한 줄, 전투, 크기 단계), `--only popup_size`(내용 높이·여유·하한·상한, 폭 조절·저장·복원, 높이 상한, 배율 단계·위치 유지, 투명 모드 조절 불가, 기본으로, 경계, 마이그레이션, 영어), `--only notify_settings`(알림 탭, 미리 듣기, 안내 줄, 기본값 이전, 영어).

## 실행 아이콘 미확인 답변 배지 — `Core/Notify.lua`(세기·해소), `UI/Launcher.lua`(그리기), `Media/wask-badge.tga`
- **미확인 = 정상 완료(`done`)한 답 한 건**(질문 한 건 = 1). 알림음과 같은 판정 지점(`A.NotifyQueryEnd` 의 `done` + 줄 있는 bot 말풍선, `A.BadgeAnswer(msg)` 한 곳)에서만 센다. 오류·취소·무활동 종료·시간 초과, 중간 답, 제목 수집(CP), 구독 선택(SEL), 복원된 대화, 이미 처리된 질의 ID 의 재수신은 세지 않는다.
- **세지 않는 경우(이미 봄)**: 답이 도착한 순간 메인 창이 열려 있고(투명 모드 포함), 설정 창이 대화를 가리지 않고, 그 답이 있는 대화가 지금 열린 대화이고, 대화가 맨 아래를 따라가는 상태(`A.AtBottom()`)이면 세지 않는다.
- **해소**: 창을 열었을 때(`Window.lua` OnShow), 맨 아래에 닿았을 때(`A.ScrollTo`: 휠·스크롤바·`↓ 새 답변`·대화 전환), 설정 창을 닫았을 때(`Settings.lua` OnHide)마다 `A.BadgeCheckSeen()` 이 지금 보이는 대화의 미확인을 지운다. 다른 스레드의 답은 그 스레드를 열어 맨 아래가 보일 때 지워진다. 지워진 메시지는 세지 않는다(`A.BadgeCount` 가 정리).
- **답변 팝업**: 팝업이 떠 있는 동안은 미확인으로 둔다. 팝업의 X 로 닫으면 팝업이 보인 그 답 하나만 해소한다(팝업은 새 답을 같은 자리에 갱신하므로 덮인 답은 그대로 센다). 설정을 꺼서 팝업이 숨겨지거나 메인 창이 열려 닫힐 때는 `A.BadgeCheckSeen()` 규칙만 따른다.
- **저장하지 않는다**: 미확인 목록 `A.badgeUnseen` 은 세션 메모리(`WowAskDB` 에 쓰지 않음). 재접속 뒤 복원된 대화는 이미 본 것으로 본다.
- **표시**: 실행 아이콘 오른쪽 위 모서리에 걸친 붉은 원(20x20, `A.BADGE_TEX` = 흰 원 32x32 TGA 에 붉은색 `SetVertexColor`, 못 읽으면 흰 네모 `WHITE8X8` 로 폴백)과 흰 글자 `+n`. 99 를 넘으면 `99+`. 원 폭은 글자 폭 + 8(최소 20, `+10` 이상 3자는 넓어진다. 글자 폭을 못 재면 3자 이상은 28). 0 이거나 설정이 꺼져 있으면 숨김. 배지는 아이콘 프레임의 텍스처·글자라서 자식 프레임이 없고 마우스를 받지 않으며(클릭은 아이콘으로 간다) 층은 아이콘(`launcher`)을 그대로 따른다. 툴팁에 `새 답변 n개` 한 줄(영문 `New answers: n`, n 은 실제 개수). 실행 아이콘이 없어도 세기·해소는 오류 없이 동작한다(`A.RefreshBadge` 가 0 을 돌려준다).
- **설정 > 알림 탭**: `실행 아이콘에 새 답변 개수 표시`(기본 켬). 저장값 `WowAskDB.notifyBadge`(없거나 불리언이 아니면 켬으로 채운다, `A.NotifyMigrate`). 끄면 세던 미확인을 버리고 끈 동안의 답은 세지 않는다.
- **새 파일 `Media/wask-badge.tga`**(`tools/brand/make_icons.py` 의 `badge_tga_bytes()` 가 만든다, docs/brand.md) 는 TOC 파일이 아니다(배포된 TOC 는 그대로). 아이콘 텍스처 목록 캐시 때문에 클라이언트를 완전히 재시작하기 전에는 읽지 못할 수 있고, 그동안은 흰 네모 폴백으로 같은 위치에 보인다.
- 시험: `--only badge`(정의·해소 규칙 전부, 99+, 설정, 복원, 마우스 통과, 영어, 폴백), `--only badge_dual`(정식+dev 각자 세기, 층·SPAN).

## 시작 안내 (계약 49절) — 새 파일 `Core/Onboard.lua`, `UI/OnboardDialog.lua`
- 확인은 로그인 20초 뒤 백그라운드로 한 번 해 두고(알리지 않는다) 결과를 연결 플래그 `A.onboard.link`(`not-check` → `off` → `on`)에 적는다. 안내는 시작 뒤 메인 창을 처음 수동으로 열 때(`A.OnboardFirstOpen`, 슬래시·런처·설정 슬래시 어느 쪽이든 세션당 한 번)와 설정 기본 탭 `연결 확인` 버튼에서만 한다. 처음 열 때 플래그가 `off` 면 바로 `연결 안 됨` 안내, `on` 이고 모델이 없으면 로그인 안내, `on` 이면 채팅 한 줄이다. `off` 라도 서비스가 나중에 응답하면 `on` 으로 바뀐다. 판정은 `SEL get` 1개로 한다: 응답이 없고 서비스가 응답한 적도 없으면 **서비스 미연결**, 응답이 있고 연결된 구독(`A.SelLinkedCount`)이 0 이고 확인 중인 구독(`A.SelCheckingCount`)도 0 이면 **연결된 모델 없음**.
- 안내 창(`WowAskOnboardDialog`, 층 `A.Z.onboard` = FULLSCREEN_DIALOG 40)은 하나뿐이다. 미연결은 사용자가 정한 문구 + 설치 안내 줄 + OS 별 실행 방법 줄(바탕화면 `와스크` 아이콘 또는 `wask app`), 복사용 읽기 전용 입력칸의 설치 안내 주소(`A.INFO.installUrl` = 랜딩 + `#start`), `확인` 버튼. 연결된 모델 없음은 서비스 창에서 구독을 고르고 로그인하는 3단계 문구(주소 없음).
- 세션당 종류별 1회(띄운 때 표시, `/reload` 는 새 세션), 질문 중·전투 중·다른 안내 열림이면 10초 뒤 다시 본다(최대 6번). 서비스가 나중에 연결돼도 닫거나 다시 띄우지 않는다. 다시 보지 않기 없음.
- 미연결은 두 번 확인한 뒤에만 안내한다: 첫 확인에서 응답이 없으면 HELLO 를 한 번 다시 보내고 8초 뒤 한 번 더 확인한다(서비스가 게임보다 늦게 켜져 HELLO 를 놓쳤을 수 있다, 계약 49.5a). dev 애드온(`WowAsk-dev`) 안내에는 dev 서비스와 짝이라는 줄이 더 붙는다.
- 설정 기본 탭의 `연결 확인` 버튼(`A.ServiceCheckNow`)이 `SEL get` 을 한 번 보내 연결됨·연결 안 됨을 바로 보여 준다.
- 새 TOC 파일이라 /reload 만으로는 로드되지 않는다(클라이언트 재시작). 없으면 안내만 빠진다.
- 시험: `--only onboard`. mock 은 기본으로 이 자동 확인을 끈다(`MockWoW(onboard=False)`, 기존 시나리오의 슬롯 번호 보존).
