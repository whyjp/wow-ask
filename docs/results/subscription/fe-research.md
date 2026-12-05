# 프런트엔드 셸 조사: 기존 대시보드를 로컬 포트 없이 웹뷰에서 그대로 띄우기

접속·시험일: 2026-12-03. 범위: `tools/wowf_ask/dashboard`(바닐라 JS `app.js` 2,616줄, CSS 약 900줄, 웹폰트 WantedWow)를 **디자인과 코드를 바꾸지 않고** Rust 바이너리의 웹뷰에서 서빙하는 방법. 로컬 HTTP 서버는 쓰지 않는다(docs/22 S12). 후보는 Tauri v2와 bare wry+tao 둘이다. 네이티브 위젯 UI, JS 프레임워크 재작성, Electron·CEF는 범위 밖이다(사용자가 현재 웹 디자인을 유지하기로 했고, Electron·CEF는 Rust 단일 바이너리가 아니다).

**상태(2026-12-05)**: Tauri 셸 채택은 Rust 전환과 함께 **보류**됐다. 지금의 FE는 Python 서비스의 로컬 HTTP를 pywebview 창으로 열고 트레이를 두는 형태다(`--app` 창과 탭은 폴백, [docs/33](../../33-distribution-and-fe-shell.md) D3, D4, D7). 이 문서의 시험 결과는 Rust 이행을 재검토할 때 그대로 재사용한다.

태그: `[관찰]` 이 PC에서 직접 실행·측정, `[인용]` 소스 코드 또는 crates.io에서 확인, `[추정]` 근거를 붙인 판단, `[미검증]` 확인하지 못함.

## 0. 결론

1. **두 후보 모두 `app.js`·CSS를 한 줄도 바꾸지 않고** 실제 대시보드를 렌더한다. 콘솔 오류 0건, 실패한 요청 0건, 웹폰트 3종 로드 `[관찰]`. 로컬 포트는 열지 않는다.
2. 두 후보는 같은 wry 0.58.2 위에 있어 **기능 차이는 거의 없다**. 차이는 셸이 대신 해 주는 일의 양이다(4절).
3. **둘 다 응답 스트리밍이 안 된다.** 그래서 `EventSource('/api/stream')`는 셸이 주입하는 **JS 심**(진짜 EventSource와 같은 인터페이스)으로 대체해야 한다. 롱폴 에뮬레이션은 재연결마다 `onerror`가 떠서 `app.js`의 연결 배지가 계속 "끊김"이 되므로 쓸 수 없다 `[관찰]`.
4. 권고: **Tauri v2**. 이유는 5절. 셸 선택과 무관하게, 요청 처리 로직은 **셸 중립 크레이트**(`fn handle(Request) -> Response`와 이벤트 버스)에 둔다. 두 probe의 핸들러가 같은 모양이라 Tauri에서 bare wry로(또는 반대로) 바꾸는 비용이 작다 `[관찰]`.
5. macOS(WKWebView)는 시험하지 않았다. 사용자 지정 스킴의 POST 본문, localStorage 영속성, CSP `'self'`가 mac에서 같은지는 mac 착수 때 확인한다 `[미검증, docs/22 S13]`.

## 1. 시험 방법

- 공통 시험 페이지와 규약을 두 probe가 공유했다: `probe.html`, `probe.js`, `README.md`(규약). 시험 항목 11개를 페이지가 스스로 실행해 `/__report`로 결과를 보낸다. 저장소 파일은 읽기만 했고 복사·수정하지 않았다.
- 대시보드 모드: 같은 스킴이 `tools/wowf_ask/dashboard`를 디스크에서 서빙하고, `/api/*`는 시험 한정으로 `dev_mock.py`(HTTP)에 프록시했다. 이 프록시는 시험 장치일 뿐 제품 설계가 아니다. 화면은 WebView2 원격 디버깅(CDP)으로 캡처했다.
- 환경: Windows 11, WebView2 158.0.4370.45, rustc 1.100.0. probe 소스와 산출물은 `D:/scratch/fe-probe-tauri/`, `D:/scratch/fe-probe-wry/`(각 `out/`에 보고서 JSON과 스크린샷).
- **측정 오염**: 시험 중 같은 PC에서 다른 세션이 평가를 돌리고 있었고, 두 빌드는 기본 병렬도·보통 우선순위로 돌렸다. **빌드 시간과 지연(ms) 값은 오염됐을 수 있다.** exe 크기, 의존 수, 기능 결과는 영향이 없다.

## 2. 결과 비교

### 2.1 기능 (모두 `[관찰]`, Windows)

| 항목 | Tauri 2.13.0 | wry 0.58.2 + tao 0.38.0 |
| --- | --- | --- |
| 페이지 주소 | `http://probe.localhost/` | `http://wowf.localhost/` (`with_https_scheme(true)`면 https도 가능) |
| 상대 URL, `?view=`, CSP `'self'` | 통과, 위반 0건 | 통과, 위반 0건 |
| 한글 경로 GET | 통과 | 통과 |
| POST/PUT 16KB JSON, `Content-Type`, 커스텀 헤더 | 본문 16,031B 그대로 도달 | 같음 |
| 2MiB 응답 | 25ms(오염 가능) | 24~29ms(오염 가능) |
| `<img>`, CSS, 웹폰트 | 통과(`WantedWow` 3종 loaded) | 통과 |
| SSE A(스트리밍 시도) | 이벤트 5개가 5초 뒤 한꺼번에(간격 0) | 같음 |
| SSE B(롱폴, `retry: 50`) | 5개, `onerror` 4회, 배지가 150/150 표본 "끊김" | 5개, `onerror` 4회, 10초 내내 "끊김" |
| SSE C(JS 심) | 5개, 간격 1000ms, `onerror` 0, 배지 "연결됨" 150/150, 새 질의 실시간 도착 | 5개, 간격 1000ms, `onerror` 0, 배지 "연결됨", 콘솔 오류 0 |
| `window.open(…, 'popup,width=520,height=720')` | 앱 안 창으로 열림, 520x720 반영, `opener` 있음, localStorage 공유 | 앱 안 창으로 열림, `opener` 있음, localStorage 공유, 핸들러가 520x720을 받음. `Create` 경로의 실제 크기는 미측정 |
| localStorage 영속(두 번 이상 실행) | 유지됨. 데이터 `%LOCALAPPDATA%\dev.feprobe.tauri\EBWebView` | 유지됨. **기본 위치가 exe 옆이라 명시 지정 필요**(`WebContext::new(Some(path))`) |
| 트레이 | 생성, 위치 조회 가능 | 생성(menu는 muda 0.22.1) |
| 단일 인스턴스 | 두 번째 실행이 79ms에 종료, 첫 번째가 인자를 받음 | `interprocess` named pipe로 약 25줄 |
| 창 닫기 시 숨김 | `prevent_close` + `hide` 동작 | 동작 |
| 트레이 실제 클릭 | 미시험 `[미검증]` | 미시험 `[미검증]` |
| **`app.js` 수정 줄 수** | **0** | **0** |
| 대시보드 렌더 | 전체 렌더, 콘솔 오류 0, 실패 요청 0 (`out/dash-c/shot.png`) | 전체 렌더, 콘솔 오류 0, 실패 요청 0 (`out/dash-c/dashboard-c.png`) |

### 2.2 스트리밍이 안 되는 이유 `[인용]`

- wry 0.58.2 응답 타입은 `RequestAsyncResponder { responder: Box<dyn FnOnce(Response<Cow<'static,[u8]>>)> }`(`src/lib.rs:440`)다. `respond`는 한 번만 부를 수 있고 본문은 통째 버퍼다. 동기 변형도 반환형이 같다.
- Windows: `src/webview2/mod.rs:1239-1265`가 본문을 `SHCreateMemStream`(1261행)으로 메모리 스트림에 복사해 `CreateWebResourceResponse`에 넘긴다.
- macOS: `src/wkwebview/class/url_scheme_handler.rs`가 `didReceiveResponse`, `didReceiveData` 1회, `didFinish` 순서로 쓴다(160-162, 277-299행). 같은 구조다.
- Tauri는 이 wry 응답 타입 위에 있어 같은 한계를 가진다.
- 제약의 위치가 wry 쪽이라는 것은 소스로 확인했다. WebView2에 직접 만든 지연 `IStream`을 주면 증분 전달이 되는지, wry를 포크하면 가능한지, WKWebView가 다르게 동작하는지는 **확인하지 않았다** `[미검증]`.

### 2.3 JS 심(변형 C) 비교

| | Tauri | wry |
| --- | --- | --- |
| 주입 | `initialization_script`. `window.__TAURI__`(`withGlobalTauri`)로 `Channel` 사용 | `with_initialization_script_for_main_only` |
| 규모 | 심 JS와 Rust 측은 probe에서 따로 세지 않았다 `[미검증]` | JS 9줄 + Rust 약 70줄 |
| Rust → JS | `Channel`. 메시지에 인덱스가 붙어 JS가 순서를 맞춘다(`channel.rs:137-138`). 작은 페이로드(JSON 8,192B 미만)는 `webview.eval`, 큰 것은 대기 맵에 두고 JS가 가져간다(`channel.rs:295-319`) | `EventLoopProxy` → `evaluate_script`. FIFO라 순서 유지 |
| 역압(backpressure) | 없음(`send()`가 JS를 기다리지 않음, 큐 상한 없음) `[인용]`, 실측 안 함 | 없음. 1건/초와 접속 직후 약 30건 묶음까지만 시험 |
| 유실 | 페이지 새로고침 시 옛 채널 id가 사라져 `Couldn't find callback id` 경고, 전송 중 메시지 유실. 한 페이지 수명 안에서는 5/5 수신 | 새로고침 직전, 심이 만들어지기 전에 보낸 이벤트는 유실 가능 |
| **CSP 부작용** | 심이 `invoke`를 부르면 Tauri IPC가 `http://ipc.localhost/…`로 fetch → `connect-src 'self'`에 막혀 페이지 로드마다 위반 1건, 이후 postMessage로 폴백해 동작은 함. 응답 CSP에 `http://ipc.localhost`를 추가하면 0건 | 없음(`window.ipc.postMessage`) |
| 팝업 | 심을 메인 창 빌더에만 붙였다. 팝업에도 같은 스크립트를 주면 될 것으로 보이나 **미시험** `[미검증]` | 팝업에는 심과 ipc가 없고 이벤트가 메인에만 간다. 팝업 배지는 "끊김"이 됨 `[관찰]` |

### 2.4 비용

| | Tauri | wry |
| --- | --- | --- |
| release exe(기본) | 9,639,424B | 1,386,496B |
| release exe(strip, thin LTO, opt 3) | 9,928,192B (MSVC에서 strip 효과 없음) | 1,383,424B |
| release exe(opt z, fat LTO, cgu 1, panic abort) | 시험 안 함 | 658,432B |
| 콜드 빌드(오염 가능) | 2분 54초(기본), 1분 49초(빌드 스크립트 재사용) | 68초, 64초 |
| 의존 크레이트(`cargo tree`, 중복 제거) | 212(빌드 의존 포함 227). `Cargo.lock` 439항목 | 112 |
| 직접 의존 | `tauri` 2.13.0(`tray-icon`, `custom-protocol`), `tauri-plugin-single-instance` 2.5.5, `serde_json` 1.0.154, 빌드: `tauri-build` 2.8.0 | `wry` 0.58.2(`devtools`), `tao` 0.38.0, `tray-icon` 0.28.0, `interprocess` 2.4.11, `serde_json` 1.0.154 |
| 추가 도구 | Node, `tauri` CLI **불필요**: 최소 `tauri.conf.json`만으로 `cargo build --release` 성공. 단 `icons/icon.ico`가 있어야 빌드됨 | 없음 |
| 잃는 것 | 설치 프로그램 번들링, 아이콘 자동 생성(CLI 필요). `custom-protocol` 기능 없이 되는지는 미시험 `[미검증]` | 아래 3절 |

RR 5.5절의 기준(웹뷰 없는 단일 실행 파일 5.5MB)과는 구성이 달라 직접 더하지 않는다.

## 3. bare wry에서 직접 해야 하는 일 `[추정]`

| 항목 | 규모 |
| --- | --- |
| 단일 인스턴스, 트레이와 메뉴 | probe에서 각 약 25줄(구현함) |
| 팝업 `Create` 배선 | 약 20줄이나 이벤트 루프 대상의 원시 포인터를 `unsafe`로 보관해야 함(핸들러에 루프 핸들이 없음) |
| 창 상태 저장 | 50~80줄 |
| 자동 시작 | Windows 레지스트리 Run 키와 macOS LaunchAgent 각 약 40줄 |
| exe 아이콘, 매니페스트 | `build.rs`와 리소스 도구, 약 30줄(미시험) |
| **IPC 권한 모델** | 없음. `with_ipc_handler`는 문자열뿐이라 작업 허용 목록, 출처 검사, 인자 검증을 직접 설계(수백 줄까지 가능) |
| 업데이터 | 서명 검증, 다운로드, 교체, 재시작까지 직접. 가장 큼(수백 줄 이상) |
| 번들·설치 프로그램, 서명, notarize | 외부 도구 또는 스크립트 |
| WebView2 런타임 부트스트랩 | Win11에는 기본 설치. 없는 환경은 직접 처리(probe에서는 불필요) |

Tauri가 공짜로 주는 것: 권한 모델(capabilities, ACL), 플러그인(single-instance, autostart, updater, window-state 등), 팝업용 `on_new_window` 안전 API, 번들러(CLI 사용 시).

Tauri에서 확인한 규칙: 이벤트 `listen`/`emit`은 `capabilities/default.json`(`core:event:default`, windows `["main","popup-*"]`)이 없으면 `Command plugin:event|listen not allowed by ACL`로 거부된다. 사용자 지정 출처 `http://probe.localhost`는 `is_local_url`이 로컬로 취급해(`webview/mod.rs`) `remote.urls` 규칙은 필요 없었다.

## 4. 해석

- 대시보드가 **읽기 위주 GET + SSE 1개 + 쓰기 몇 개**라서, 두 셸 모두 "사용자 지정 스킴으로 모든 경로를 서빙"하는 방식이 가장 적합하다. 이러면 docs/22 4.3의 HTTP 형태 경로 표가 **프로세스 안에서 그대로** 쓰이고 `app.js`를 바꿀 필요가 없다. docs/22 5.5의 "전송 모듈로 감싼다(fetch 5곳, EventSource 1곳)", "`window.open`·CSP를 손본다"는 이번 시험으로 **불필요하다는 것이 확인됐다**(수정 0줄).
- 보안 면에서는 열린 포트가 없으므로 W1~W7(Host, Origin, CSRF 토큰)이 구조적으로 필요 없다. 대신 **IPC 경계**(어떤 작업을 어느 창에 허용하는지)가 남고, Tauri는 이를 capability로 선언한다.
- 이벤트 푸시(진행 상황, 로그인 기기 코드)는 **같은 채널 하나**로 보낸다. 기기 코드는 비밀이므로 메인 창에만 보내고, 로그·SSE 기록에는 남기지 않는다(I7).
- 남는 일: 심이 팝업에도 붙게 하고(Tauri는 같은 `initialization_script`를 팝업 빌더에도 지정), 새로고침 시 스냅샷을 다시 받는 `app.js`의 기존 동작(`bootstrap()`)에 이벤트 유실을 맡긴다. 실제 대시보드가 접속 직후 상태를 재조회하는 구조이므로 유실의 영향은 작다 `[추정]`.

## 5. 권고

**Tauri v2.**

| 근거 | 내용 |
| --- | --- |
| 기능 동등 | 두 후보 모두 0줄 수정, 같은 SSE 제약, 같은 팝업·저장소·트레이·단일 인스턴스 결과 |
| 비용은 감수 가능 | 9.6MB 대 1.4MB, 의존 212 대 112는 데스크톱 상주 앱에서 문제가 아니다 `[추정]`. Node·CLI 없이 빌드됨 |
| 앞으로 필요한 것을 이미 가짐 | docs/22가 요구하는 "쓰기 경계 보안"을 capability로 선언할 수 있고, 자동 시작, 창 상태, 업데이터, mac 번들·서명 경로(S13)를 플러그인과 번들러로 얻는다. bare wry는 이를 전부 직접 짜야 하고 팝업은 `unsafe`가 필요하다 |
| 되돌리기 쉬움 | Tauri는 wry 위에 있다. 요청 처리를 셸 중립 크레이트에 두면 bare wry로 내려가는 비용이 작다 |

bare wry가 이기는 경우: 바이너리 크기와 의존 수가 중요해지고, 권한 모델·업데이터를 어차피 쓰지 않기로 할 때. 현재 요구에는 해당하지 않는다.

**반영됨**: 사용자가 2026-12-03에 Tauri v2를 확정했고 docs/22 S12와 5.5에 반영했다(아래는 반영 전 제안 문구, 실제 문구는 docs/22를 따른다).

- S12: "셸 후보는 Tauri v2(권고, 근거 `fe-research.md`)와 bare wry. 둘 다 `app.js` 0줄 수정으로 동작함을 확인했다. 요청 처리는 셸 중립 크레이트로 분리한다. 채택 확정은 P10 시작 시."
- 5.5 프런트 표의 "전송 계층" 줄: "사용자 지정 스킴이 `/`, `/static`, `/api`를 모두 서빙한다. `EventSource`는 셸이 주입하는 심으로 대체한다(스트리밍 불가, `fe-research.md` 2.2). `app.js`는 수정하지 않는다."
- 5.5 프로세스·IPC 줄: "IPC 경계는 Tauri capability로 선언한다."

## 6. 확인하지 못한 것

| 항목 | 상태 |
| --- | --- |
| macOS WKWebView: 사용자 지정 스킴의 POST 본문 전달, localStorage 영속성, CSP `'self'`, 팝업 | 미시험 `[미검증]` (S13에 따라 mac 착수 때) |
| WebView2에서 지연 `IStream`으로 증분 응답이 되는지, wry 포크 가능성 | 미시험 `[미검증]` |
| 이벤트 심의 부하 한계(초당 수십 건 이상), 역압 | 1건/초와 약 30건 묶음까지만 `[미검증]` |
| Tauri에서 팝업에 심과 IPC가 붙는지, 팝업의 연결 배지 | 미시험 `[미검증]` |
| 트레이 실제 클릭, 자동 시작, 업데이터, 설치 프로그램, exe 아이콘 | 미시험 `[미검증]` |
| Tauri `custom-protocol` 기능 없이 빌드 가능 여부 | 미시험 `[미검증]` |
| 부하 없는 상태의 빌드 시간·지연 | 오염되어 재측정 필요 |
| 이 설계를 Rust 서비스(`wowf-ask`)와 합쳤을 때의 실제 크기·메모리 | 미측정(probe는 서비스 로직 없음) |
