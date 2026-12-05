-- WowfAsk Info: 설정 창 '정보'와 '설치' 탭이 보여 주는 값의 한곳. 값을 바꿀 때는 이 파일만 고친다(화면 코드는 UI/InfoTab.lua, UI/GuideTab.lua).
-- 저장소 주소는 정해졌고 CurseForge 경로는 아직 없어 비워 둔다. 주소가 http 로 시작하는 문자열이면 화면이 복사용 입력칸으로 보이고, 아니면 저장소는 '준비 중', CurseForge 는 '아직 없음'으로 보인다.
-- 개발자 연락처는 사용자가 정보 탭에 표시하라고 직접 지시한 공개 연락처다.
local A = WowfAsk

A.INFO = {
  name = "와스크 (Wow Ask, Wask)",
  developer = "whyj.park@gmail.com",
  repoUrl = "https://github.com/whyjp/wow-ask",   -- GitHub 저장소 주소(바뀌면 이 한 줄만 바꾼다)
  curseUrl = "",        -- CurseForge 경로: 아직 없음(정해지면 이 한 줄만 바꾼다)
}

-- 정보 탭의 데이터 안내(보안 고지). 사실 근거와 전체 표는 저장소 docs/privacy.md. 문구를 바꾸면 landing(site/)과 docs/privacy.md, SECURITY.md 의 핵심 문장(개발자 서버 없음, 개발자나 분석·광고 서버로 보내지 않음, Anthropic 전달, 웹 조회 때 검색어, 내 PC 저장. 표현은 "웹 조회 때"로 통일)도 함께 맞춘다. 시험(sc_info_guide)이 이 문장들을 확인한다.
A.PRIVACY_NOTE = "데이터 안내: 와스크는 개발자 서버를 운영하지 않으며 개발자나 분석·광고 서버로 데이터를 보내지 않습니다(텔레메트리, 분석, 계정 없음). 질문을 처리하려고 내 PC의 Claude(구독 로그인)가 질문과 캐릭터 정보 일부를 Anthropic으로 보내고, 웹 조회 때 검색어가 외부로 나갑니다. 캐릭터 상태와 기억은 내 PC에만 저장됩니다. 자세한 내용은 저장소의 docs/privacy.md 에 있습니다."

-- 설치 탭의 안내 카드(위에서 아래 순서). state: "now" = 지금 되는 방법, "soon" = 준비 중(docs/33 의 R 번호는 doc 에 적는다).
-- cmd 가 있으면 읽기 전용 입력칸으로 보여 주고(복사), 없으면 설명만 보인다. 확인하지 못한 명령은 cmd 에 쓰지 않는다.
-- 명령 원문의 근거: uv = https://docs.astral.sh/uv/getting-started/installation/ , claude = https://code.claude.com/docs/en/setup , 와스크 = README.md 의 설치와 실행
A.GUIDE_STEPS = {
  { id = "uv", state = "now", title = "1. uv 설치 (선택, Windows PowerShell)",
    desc = "준비 중인 uv tool install 방식에 쓰입니다. 지금 방식에서는 건너뛰어도 됩니다.",
    cmd = 'powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"' },
  { id = "uv-winget", state = "now", title = "1. uv 설치 (선택, winget 으로 대신)",
    desc = "winget 을 쓰는 경우의 대안입니다. uv 공식 설치 문서에 있는 명령입니다.",
    cmd = "winget install --id=astral-sh.uv  -e" },
  { id = "claude", state = "now", title = "2. claude 설치",
    desc = "와스크는 Claude Code 구독 로그인을 씁니다(API 키는 쓰지 않습니다). PowerShell 에 한 줄입니다.",
    cmd = "irm https://claude.ai/install.ps1 | iex" },
  { id = "claude-login", state = "now", title = "2. claude 구독 로그인",
    desc = "설치 뒤 새 PowerShell 에서 아래를 실행하고 브라우저 안내대로 로그인합니다.",
    cmd = "claude" },
  { id = "python", state = "now", title = "3-0. Python 3.10 이상 설치 (지금 방식에 필요)",
    desc = "아래 설치 페이지에서 3.10 이상(3.13에서 확인)을 설치합니다. 이 방식의 설치 명령은 확인하지 못했습니다.",
    cmd = "https://www.python.org/downloads/" },
  { id = "gh", state = "now", title = "3-0. GitHub CLI(gh) 설치 (로컬 DB 만들기에 필요)",
    desc = "gh 공식 설치 문서(Windows, WinGet)에 있는 명령입니다.",
    cmd = "winget install --id GitHub.cli --source winget" },
  { id = "gh-login", state = "now", title = "3-0. gh 로그인",
    desc = "설치 뒤 새 PowerShell 에서 실행하고 안내대로 GitHub 에 로그인합니다.",
    cmd = "gh auth login" },
  { id = "repo", state = "now", title = "3-0. 저장소 받기",
    desc = "저장소를 받습니다. git 이 없으면 git-scm.com 에서 설치합니다. 받은 wow-ask 폴더의 PowerShell 에서 아래 단계를 합니다.",
    cmd = "git clone https://github.com/whyjp/wow-ask.git" },
  { id = "slots", state = "now", title = "3-1. 슬롯 만들기",
    desc = "저장소 폴더에서 실행합니다. 응답 전달용 슬롯 256개를 만듭니다.",
    cmd = "python -X utf8 tools\\wowf_ask\\slots.py init" },
  { id = "db", state = "now", title = "3-2. 로컬 DB 만들기",
    desc = "같은 폴더에서 실행합니다. gh 로그인이 되어 있어야 합니다. 데이터 팩 내려받기는 준비 중입니다.",
    cmd = "python -X utf8 tools\\wowf_db\\build.py build" },
  { id = "link", state = "now", title = "3-3. 애드온 연결 (게임을 끈 상태)",
    desc = "AddOns 폴더에 연결 258개를 만듭니다(복사 없음). 게임 폴더가 기본 경로가 아니면 끝에 -GameRoot <경로> 를 붙입니다.",
    cmd = "powershell -ExecutionPolicy Bypass -File tools\\wowf_ask\\install.ps1" },
  { id = "run", state = "now", title = "4. 서비스 실행",
    desc = "게임 폴더가 다르면 경로를 바꿉니다. 실행 중 대시보드는 http://127.0.0.1:8777 에서 봅니다.",
    cmd = 'python -X utf8 tools\\wowf_ask\\service.py --game-root "C:\\World of Warcraft\\_forever_"' },
  { id = "uv-tool", state = "soon", title = "uv tool install 로 서비스 설치",
    desc = "uv 로 한 번에 설치하는 방식입니다. 설치할 패키지가 아직 없어 명령이 정해지지 않았습니다." },
  { id = "wask", state = "soon", title = "wask 명령으로 실행",
    desc = "설치 뒤 wask 명령 하나로 서비스와 창을 띄우는 방식입니다. 명령 이름은 가칭입니다." },
  { id = "shortcut", state = "soon", title = "바탕화면 바로가기 (권장)",
    desc = "서비스 실행 바로가기를 바탕화면에 두길 권합니다. 바로가기 만들기까지 wask install 이 맡을 예정입니다(준비 중)." },
  { id = "uninstall", state = "now", title = "제거 1. 연결 끊기 (게임을 끈 상태)",
    desc = "AddOns 의 연결 258개를 제거합니다. 저장소 원본은 지우지 않습니다. 게임 폴더가 다르면 끝에 -GameRoot <경로> 를 붙입니다.",
    cmd = "powershell -ExecutionPolicy Bypass -File tools\\wowf_ask\\uninstall.ps1" },
  { id = "remove", state = "now", title = "제거 2. 폴더와 DB 파일 지우기",
    desc = "연결을 끊은 뒤, 위 '설치 경로' 폴더와 'DB 경로' 파일을 지웁니다(서비스를 끈 상태에서)." },
}
