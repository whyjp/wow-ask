# Leatrix Maps 데이터 사용 허락 요청 문안 (초안)

상태: **초안. 아직 보내지 않았다.** 보내는 것은 사용자가 직접 한다(이 문서에는 이메일, 계정, 캐릭터 정보를 적지 않았다. 연락 방법은 보낼 때 사용자가 정한다). 사용자 결정(2026-12-03)에 따라 와스크는 이미 저작자 표기와 함께 최소 추출 데이터를 저장소에 포함하고 있다. 이 문안은 그 사실을 알리고, 허락 또는 제거 요청에 응답하겠다는 내용이다.

관련: `NOTICE.md`(Leatrix Maps 항목), `tools/wowf_db/vendor/leatrix/README.md`(포함 범위와 제거 방법), `docs/release-audit.md` 4절 11항(공개 전환 전 확인).

## 한국어

제목: Leatrix Maps 데이터 사용 알림과 허락 요청

안녕하세요, Leatrix님.

저는 WoW Forever 클라이언트용 질문 도우미 "와스크(Wow Ask)"를 만들고 있습니다. 게임 안 채팅창에서 질문하면 로컬 PC의 백엔드가 게임 데이터를 조회해 한국어로 답하는 개인 프로젝트이고, 코드는 GPL-3.0으로 공개할 예정입니다. 영리 목적이 아닙니다.

Leatrix Maps가 정리해 둔 지역 레벨과 지도 지점 정보가 사냥터, 던전 입구, 영혼의 치유사, 포털과 이동 수단 질문에 매우 유용해서, 설치한 Leatrix Maps(버전 1.60.39)에서 아래 값만 읽어 프로젝트에 포함했습니다. 먼저 알리고 허락을 구하는 순서가 맞았는데 순서가 바뀐 점 양해 부탁드립니다.

포함한 것(값만):
- 지역 레벨 범위(지도 번호별 최소/최대 레벨)
- 던전/레이드 입구와 레벨 범위, 영혼의 치유사, 포털, 이동 수단(배, 비행선, 지하철)의 지도 번호, 좌표, 영문 이름, 대상 지도

포함하지 않은 것: Lua 코드와 주석, 번역 사전, 그림 파일, 발견 타일, 그 밖의 모든 데이터.

표기 방식:
- 저장소의 `NOTICE.md`와 추출 파일 맨 앞에 작성자(Leatrix), CurseForge 주소, 라이선스(All Rights Reserved로 표기되어 있음), 허락 상태를 적었습니다.
- 답에 Leatrix 값이 쓰이면 게임 말풍선 하단과 대시보드 출처에 "리트릭스맵 (Leatrix)"를 표시합니다.

요청드리는 것:
1. 위와 같은 최소 추출 값을 표기와 함께 프로젝트(소스 저장소)에 포함해 공개하는 것을 허락해 주실 수 있는지.
2. 허락이 어렵다면 알려 주세요. 추출 파일이 들어 있는 폴더를 바로 삭제하고, 로컬에서 설치본을 읽는 방식(데이터를 저장소에 넣지 않고 사용자 PC에서만 읽기)으로 바꾸겠습니다.
3. 원하시는 표기 문구나 링크 형식이 있으면 그대로 따르겠습니다.

답변이나 제거 요청이 오면 바로 따르겠습니다. 시간 내 주셔서 감사합니다.

(보내는 사람 이름과 연락처는 보낼 때 사용자가 채운다)

## English

Subject: Notice of data use and request for permission (Leatrix Maps)

Hello Leatrix,

I am building "Wow Ask", a personal question-answering helper for the WoW Forever client. A player asks in the in-game chat and a local backend answers in Korean from game data. It is a non-commercial hobby project and the code will be published under GPL-3.0.

The zone level ranges and map points that Leatrix Maps collects are very useful for questions about leveling zones, dungeon entrances, spirit healers, portals and transport. I read the following values only from my installed copy of Leatrix Maps (version 1.60.39) and included them in the project. I should have asked first, and I apologize for the order.

Included (values only):
- Zone level ranges (min/max level per map id)
- Dungeon/raid entrances with level ranges, spirit healers, portals and transports (boats, zeppelins, trams): map id, coordinates, English name and target map

Not included: Lua code and comments, the translation dictionary, images, discovery tiles, or any other data.

Attribution:
- `NOTICE.md` and the header of the extract file name the author (Leatrix), the CurseForge URL, the license (listed as All Rights Reserved) and the permission status.
- When an answer uses a Leatrix value, the in-game bubble footer and the dashboard sources show "리트릭스맵 (Leatrix)" (Leatrix Maps).

What I am asking:
1. May I include this minimal extract, with attribution, in the public source repository?
2. If not, please tell me. I will delete the folder that holds the extract right away and switch to reading the user's own installed copy locally, without putting any data in the repository.
3. If you prefer a particular credit line or link, I will use it.

I will act on your reply or on a removal request immediately. Thank you for your time.

(Sender name and contact are filled in by the user when sending.)
