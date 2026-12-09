-- WowAsk Info: 설정 창 '정보' 탭과 '기본' 탭의 설치 방법 버튼이 보여 주는 값의 한곳. 값을 바꿀 때는 이 파일만 고친다(화면 코드는 UI/InfoTab.lua, UI/Settings.lua).
-- 설치와 제거 방법은 게임 안에 두지 않고 랜딩 페이지(landingUrl) 한 곳에서 관리한다. 설치 단계의 원천은 저장소 tools/site/install_steps.json 이다.
-- 저장소와 CurseForge 주소는 정해졌다. 주소가 http 로 시작하는 문자열이면 화면이 복사용 입력칸으로 보이고, 아니면 저장소는 '준비 중', CurseForge 는 '아직 없음'으로 보인다.
-- 개발자 연락처는 사용자가 정보 탭에 표시하라고 직접 지시한 공개 연락처다.
local _, A = ...

A.INFO = {
  name = A.N("와스크 (Wow Ask, Wask)"),   -- 화면은 A.L(name)
  developer = "whyj.park@gmail.com",
  repoUrl = "https://github.com/whyjp/wow-ask",   -- GitHub 저장소 주소(바뀌면 이 한 줄만 바꾼다)
  curseUrl = "https://www.curseforge.com/wow/addons/wowask",   -- CurseForge 프로젝트 주소(설치 안내의 원천 tools/site/install_steps.json addon 단계 link.url 과 같아야 한다. 시험이 확인한다)
  landingUrl = "https://whyjp.github.io/wow-ask/",   -- 설치·제거 안내가 있는 랜딩 페이지(기본 탭의 설치 방법 버튼)
  installUrl = "https://whyjp.github.io/wow-ask/#start",   -- 랜딩 페이지의 `설치와 시작` 절(서비스 연결 안내 팝업의 복사용 주소, UI/OnboardDialog.lua). landingUrl 에 절 이름을 붙인 값이어야 한다(시험이 확인한다)
}

-- 정보 탭의 데이터 안내(보안 고지). 사실 근거와 전체 표는 저장소 docs/privacy.md. 문구를 바꾸면 landing(site/)과 docs/privacy.md, SECURITY.md 의 핵심 문장(개발자 서버 없음, 개발자나 분석·광고 서버로 보내지 않음, Anthropic 전달, 웹 조회 때 검색어, 내 PC 저장. 표현은 "웹 조회 때"로 통일)도 함께 맞춘다. 시험(sc_info_guide)이 이 문장들을 확인한다.
A.PRIVACY_NOTE = A.N("데이터 안내: 와스크는 개발자 서버를 운영하지 않으며 개발자나 분석·광고 서버로 데이터를 보내지 않습니다(텔레메트리, 분석, 계정 없음). 질문을 처리하려고 내 PC의 Claude(구독 로그인)가 질문과 캐릭터 정보 일부를 Anthropic으로 보내고, 웹 조회 때 검색어가 외부로 나갑니다. 캐릭터 상태와 기억은 내 PC에만 저장됩니다. 자세한 내용은 저장소의 docs/privacy.md 에 있습니다.")   -- 화면은 A.L(A.PRIVACY_NOTE)
