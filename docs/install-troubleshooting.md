# 설치 상세와 문제 해결

설치의 짧은 안내는 [README](../README.md)와 [랜딩 페이지](https://whyjp.github.io/wow-ask/)에 있다. 이 문서는 그 안내의 요구 사항, 명령 상세, 문제 해결을 모은다. 저장소를 받아 개발용으로 설치하는 방법은 [CONTRIBUTING.md](../CONTRIBUTING.md)의 "개발 체크아웃 설치"에 있다.

태그: `[관찰]` 이 PC에서 확인, `[미검증]` 추정이거나 외부 확인이 필요.

## 1. 요구 사항

| 항목 | 내용 |
|---|---|
| 운영체제 | Windows. 베타의 구현과 시험은 Windows만이다(docs/36c 6.1) |
| 게임 | WoW Forever 한국어 클라이언트(koKR). 기본 경로 `C:\World of Warcraft\_forever_` |
| 답변 생성 | Claude Code(`claude`) 설치와 구독 로그인. 설치는 PowerShell에서 `irm https://claude.ai/install.ps1 \| iex`, 로그인은 새 PowerShell에서 `claude` 실행 |
| 서비스 설치 | [uv](https://docs.astral.sh/uv/getting-started/installation/). 설치는 `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 \| iex"`, winget을 쓰면 `winget install --id=astral-sh.uv  -e` |
| Python | 패키지는 3.11 이상을 요구한다(`requires-python`). uv가 맞는 Python을 직접 받아 쓰는지는 이 PC에서 확인하지 않았다 `[미검증]` |
| 애드온 | CurseForge의 `WowAsk`(CurseForge 앱 또는 사이트) |

git, `gh`, Pillow, 로컬 DB 만들기는 필요 없다. 정식 설치 패키지(`wow-ask`)에 코드, 애드온, 데이터 팩, 게임 API 사전이 들어 있다. 이것들이 필요한 경우는 개발 체크아웃뿐이다.

## 2. 설치 순서가 중요한 이유

`wask install`은 AddOns 폴더에 진짜 `WowAsk` 폴더가 이미 있는지 먼저 본다.

- CurseForge로 설치한 `WowAsk` 폴더(링크가 아닌 폴더)가 있으면 그대로 두고 슬롯 연결 256개만 만든다.
- 없으면 패키지 안의 애드온 폴더를 가리키는 `WowAsk` 연결과 슬롯 연결 256개, 모두 257개를 만든다.

그래서 애드온(CurseForge)을 먼저 설치하고 `wask install`을 실행하는 순서를 안내한다. `wask install`이 `WowAsk` 연결을 이미 만든 뒤 CurseForge가 같은 폴더에 설치하면 어떻게 되는지는 확인하지 못했다 `[미검증]`. 이 경우 `wask uninstall`로 연결을 지우고 CurseForge로 설치한 뒤 `wask install`을 다시 실행한다.

CurseForge 단계를 건너뛰어도 된다. 그러면 `wask install`이 패키지에 들어 있는 애드온을 직접 연결한다.

## 3. `wask install` 상세

게임을 끈 상태에서 실행한다.

1. `Wow.exe`가 실행 중이면 멈춘다.
2. AddOns 폴더를 찾는다. 순서는 `--game-root`, 이전 설치가 기록한 값, 환경 변수 `WOWF_GAME_ROOT`, 기본 경로다. 드라이브를 뒤지거나 레지스트리를 읽지 않는다. 경로 끝은 `Interface\AddOns`여야 한다. 못 찾으면 오류로 끝나며 `--game-root`를 쓰라고 안내한다(경로를 물어보지 않는다).
3. 할 일을 보여 주고 `[y/N]`로 묻는다. 문구는 "`<AddOns 폴더>` 에 연결 N개를 만듭니다. 파일은 복사하지 않습니다. 계속할까요?"이고 N은 새로 만들 연결 수다(처음이면 257, CurseForge가 애드온을 이미 깔았으면 256). `y`, `yes`, `예`만 승인으로 보고 입력이 없으면 중단한다.
4. 데이터를 `%LOCALAPPDATA%\wask`에 풀고 슬롯 256개를 만든다.
5. AddOns에 연결(Windows junction)을 만든다. 같은 대상이면 건너뛰고, 다른 폴더나 연결이 있으면 아무것도 만들지 않고 이름과 대상을 보이며 멈춘다(덮어쓰지 않는다).
6. 만든 연결은 `%LOCALAPPDATA%\wask\addon-links.json`에 기록한다. `wask uninstall`은 이 기록에 있는 연결만 지운다.
7. 서비스를 한 번 시작한다(창 없이 백그라운드로, 이미 떠 있으면 건너뜀). 시작하지 못해도 설치는 되돌리지 않고, 사실 문장과 로그(`%LOCALAPPDATA%\wask\logs\service.log`)의 마지막 줄만 알린다. 이 단계를 끄려면 `--no-start`를 붙인다.

| 옵션 | 하는 일 |
|---|---|
| `--game-root <경로>` | 게임 폴더가 기본 경로가 아닐 때 지정한다 |
| `--dry-run` | 아무것도 쓰지 않고 할 일만 보여 준다 |
| `--yes`, `-y` | 확인 질문에 예로 답한다 |
| `--no-start` | 설치 뒤 서비스를 자동으로 시작하지 않는다(`--dry-run`은 어차피 시작하지 않는다) |

종료 코드는 0이 정상(`--dry-run` 포함), 1이 겹치는 것이 있어 멈춤·기록과 다른 AddOns 폴더·취소·실패, 2가 게임 실행 중이거나 AddOns 폴더를 못 찾음, 130이 Ctrl+C다. Ctrl+C로 멈춰도 그때까지 만든 연결은 기록하므로 `wask uninstall`이 지울 수 있다.

이전에 기록한 AddOns 폴더와 다른 게임 폴더(`--game-root`)로 설치하려면 먼저 `wask uninstall`로 이전 연결을 지운 뒤 다시 실행한다. 그러지 않으면 `wask install`이 기록과 다른 폴더라며 멈춘다(`--dry-run`도 같다). 기록된 AddOns 폴더가 이미 없으면 이 확인은 걸리지 않으므로 재설치가 막히지 않는다. 패키지 폴더가 옮겨져 연결이 낡았을 때는 `wask install`이 기록에 있는 우리 연결을 다시 연결한다.

설치 뒤에 게임을 시작한다. 이미 켜 둔 게임은 새 슬롯 TOC를 `/reload`로 읽지 못하므로 완전히 다시 시작한다. 애드온 목록에서 와스크(`WowAsk`)가 켜져 있는지 본다.

## 4. `wask uninstall` 상세

게임을 끈 상태에서 실행한다. `addon-links.json`에 적힌 이름 가운데, 지금도 그 연결이 기록한 대상을 가리키는 것만 지운다. 같은 이름이어도 다른 곳을 가리키는 연결, 연결이 아닌 폴더(CurseForge로 설치한 `WowAsk` 포함), 기록에 없는 이름은 건드리지 않는다. 패키지 폴더와 사용자 데이터 폴더(`%LOCALAPPDATA%\wask`의 데이터와 슬롯)도 지우지 않으므로 필요 없으면 직접 지운다. 삭제 전에 "연결 A개를 지웁니다(원본 폴더는 그대로). 계속할까요? [y/N]"를 묻는다. AddOns 폴더는 연결 기록에 적힌 값을 쓰므로 보통 `--game-root`가 필요 없다. `--dry-run`, `--game-root`, `--yes`를 받는다. 기록이 없으면 지울 것이 없다고 알리고 끝난다(종료 코드 0). 기록에 있는 `WowAsk`가 연결이 아닌 폴더로 바뀌었으면(CurseForge로 설치된 경우) 폴더는 두고 기록에서만 뺀다. 종료 코드는 0이 정상·기록 없음, 1이 취소·실패·기록 손상, 2가 게임 실행 중이거나 AddOns 폴더 문제다. `wask uninstall --help`로 옵션을 본다.

순서는 `wask uninstall`, `uv tool uninstall wow-ask`, 그리고 CurseForge에서 애드온 제거다. `wask uninstall`을 먼저 실행하지 않고 프로그램만 지우면 AddOns에 대상이 없는 연결이 남는다 `[시험]`(docs/36c 6.1). 그런 연결은 `wask doctor`가 끊긴 것으로 알려 준다. 이미 프로그램을 지웠다면 `wask`가 없으므로 AddOns의 `WowAsk`와 `WowAskSlot001`~`256` 연결을 탐색기에서 직접 지우거나, 연결 하나마다 `cmd /c rmdir "<AddOns 경로>\WowAskSlot001"`처럼 지운다(`rmdir`은 연결만 지우고 대상은 지우지 않는다 `[미검증]`: 이 PC에서 직접 시험하지 않았다).

## 5. 서비스 실행과 옵션

`wask serve`는 서비스(`WowAskService`)를 시작한다. 게임을 하는 동안 켜 두어야 하고, 꺼져 있으면 질문을 보내도 답이 오지 않는다.

`wask install`(3절 7번)이 이미 서비스를 백그라운드로 시작해 두므로 설치 직후에는 `wask serve`가 필요 없다. 서비스가 떠 있을 때 `wask serve`를 실행하면 같은 서비스가 이미 실행 중이라고 알리고 끝난다(종료 코드 3). `--no-start`로 설치했거나 시작에 실패했거나 서비스를 끈 뒤에 다시 켤 때 `wask serve`(콘솔에 로그가 보임) 또는 `waskw`(트레이)로 시작한다.

- 대시보드 주소는 시작할 때 `대시보드: http://127.0.0.1:<포트>/` 줄로 출력되고, 서비스가 떠 있는 동안 `wask doctor`에도 나온다. 포트는 18000부터 비어 있는 첫 포트를 쓰므로 실행마다 바뀌는 것이 정상이다. 고정 포트는 없다.
- `--game-root "<경로>"`: 게임 폴더가 기본 경로가 아닐 때. 서비스는 `Logs\General.log`를 읽는 데 쓴다. `wask serve`는 `wask install`이 저장한 게임 폴더를 읽지 않으므로, `wask install --game-root`로 설치했다면 `wask serve`에도 같은 옵션을 붙인다(환경 변수 `WOWF_GAME_ROOT`로 정해 둘 수도 있다).
- `--no-claude --fake-delay 3`: `claude` 없이 가짜 응답으로 연결만 확인한다.
- `--daily-usd`: 하루 비용 상한.
- 나머지 옵션은 `wask serve --help`로 본다. 서비스 옵션 전체 설명은 [`tools/wowf_ask/README.md`](../tools/wowf_ask/README.md)에 있다.
- 서비스는 동시에 하나만 뜬다(단일 실행 락). 정식(`WowAskService`)과 개발용(`WowAskService-dev`)은 함께 뜰 수 있다(docs/36c 14.6).

## 6. 문제 해결

| 증상 | 확인과 해결 |
|---|---|
| `wask`를 찾지 못한다 | `uv tool install` 직후에는 PATH에 없을 수 있다. `uv tool update-shell`을 실행하고 새 PowerShell을 연다 `[시험 PK 1.3]` |
| `wask install`이 "Wow.exe 가 실행 중"이라며 멈춘다 | 게임 클라이언트(`Wow.exe`)를 끈 뒤 다시 실행한다(종료 코드 2) |
| `wask install`이 AddOns 폴더를 못 찾는다 | `--game-root "<게임 폴더>"`를 붙인다. 게임 폴더는 `Interface\AddOns`를 품은 폴더다 |
| `wask install`이 기록된 AddOns 폴더와 다르다며 멈춘다 | 이전 설치와 다른 게임 폴더를 지정한 경우다. 이전 폴더로 `wask uninstall`을 먼저 실행한 뒤 다시 설치한다(3절) |
| `wask install`이 겹치는 것이 있다며 멈춘다 | 이름과 대상이 출력된다. AddOns의 같은 이름 폴더나 연결을 직접 정리한 뒤 다시 실행한다. 아무것도 만들지 않고 멈춘 것이다(종료 코드 1) |
| 게임의 애드온 목록에 와스크가 없다 | 클라이언트를 완전히 다시 시작한다. 그래도 없으면 `wask doctor`로 연결 상태(끊긴 것, 다른 곳을 가리키는 것, 일부만 있음)를 본다 |
| 창을 열었더니 "서비스가 시작하지 못하고 끝났습니다" 상자가 뜬다 | 상자 아래의 "서비스 로그의 마지막 줄"이 원인이다. 전체는 `%LOCALAPPDATA%\wask\logs\service.log`에 있다. 환경 변수 `SSLKEYLOGFILE`가 설정돼 있어도 `wask`와 `waskw`는 이 변수를 지우고 실행하므로 그 때문에 시작하지 못하는 일은 없다(이 변수가 있으면 uv의 Python이 `OPENSSL_Applink` 오류로 죽는다 `[관찰]`) |
| 질문을 보내도 답이 안 온다 | `wask serve`가 켜져 있는지 본다. 설정 > 기본 탭의 서비스 연결 상태와 `wask doctor`로 확인한다 |
| 서비스는 떴는데 답이 오지 않고 오류가 난다 | 새 PowerShell에서 `claude`를 실행해 구독 로그인이 되어 있는지 본다. 연결만 확인하려면 `wask serve --no-claude --fake-delay 3` |
| CurseForge에서 `WowAsk`를 찾지 못한다 | 건너뛰고 `wask install`을 실행하면 패키지의 애드온이 연결된다(2절) |
| 설치는 됐는데 `wask`가 실행되지 않고 Windows 보안 알림이 뜬다 | Smart App Control이나 보안 제품이 uv의 서명 없는 시작 파일과 Python을 막는 경우가 보고되어 있다(uv 이슈 #22869, #7324). 확인은 Windows 보안 > 앱 및 브라우저 컨트롤 > 스마트 앱 컨트롤. 우회로는 python.org의 공식 설치판 Python을 깔고 uv가 그 Python을 쓰게 해서 다시 설치하는 것이다. uv의 정확한 옵션과 이 PC에서의 실제 차단 여부는 확인하지 않았다 `[미검증]`. 스마트 앱 컨트롤을 끄라고 안내하지 않는다(docs/36c 12절) |
| `wask doctor`가 끊긴 연결을 알린다 | 프로그램이 남아 있으면 게임을 끄고 `wask install`로 다시 연결하거나 `wask uninstall`로 걷어낸다. 프로그램을 이미 지웠다면 4절의 직접 지우기를 따른다. "연결 기록" 점검이 기록 없음을 알리면 그 연결은 `wask uninstall`이 지우지 못한다 |
| 대시보드 주소를 모르겠다 | 서비스가 떠 있으면 `wask doctor`가 보여 주고, 꺼져 있으면 `wask serve`의 시작 로그에 나온다. 포트는 실행마다 바뀐다 |

`wask doctor`는 읽기만 하며 문제마다 고치는 명령을 보여 준다. 출력에 사용자 폴더 경로가 들어 있을 수 있으니 다른 곳에 붙여 넣기 전에 확인한다.

## 7. 확인하지 못한 것

- `wask install`이 만든 `WowAsk` 연결 위에 CurseForge가 설치할 때의 동작 `[미검증]`.
- uv가 Python을 직접 받는지, Smart App Control 환경에서의 실제 동작 `[미검증]`.
