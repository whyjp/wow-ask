# 브랜딩 (와스크 / 와우 애스크 / Wask / Wow Ask)

제품명은 **와스크(WASK)**. 아이콘은 말풍선(질문) 모양 배경에 금색 **W** 와 윗봉우리 위 **?** 를 얹은 것이다. 직접 그린 도형이며 Blizzard 의 로고, 에셋, 글꼴, 상징을 쓰지 않는다.

## 이름 표
| 표기 | 쓰는 곳 |
|---|---|
| `와스크` | 게임 안 한국어 UI 에서 사용자에게 보이는 모든 곳(창 제목, 안내, 알림, 툴팁, 상태 줄, 런처 툴팁), 한국어 본문의 기본 호칭, TOC `## Title-koKR` |
| `와우 애스크` | 한국어 정식 풀네임. README 첫 문단과 문서의 첫 언급(`와스크(와우 애스크)`), TOC `## Notes-koKR`, 대시보드 `<title>` 의 한국어 부제 |
| `Wask` | 로고 워드마크, 파비콘/이미지 alt, 짧은 영문 라벨, 슬래시 도움말의 별칭 안내, 파일명, 커밋/PR 짧은 표기 |
| `Wow Ask` | 영문 풀네임. TOC `## Title`(기본), README 영문 요약 제목, 창 제목 줄의 작은 부제, 대시보드 영문 부제, NOTICE/LICENSE 류 헤더의 프로젝트명, GitHub 저장소 설명 |

GitHub 저장소 설명 문구 초안(제안만, 실제 변경은 하지 않았다): `Wow Ask (Wask) - ask questions in-game about your WoW Forever character. Lua addon + local claude -p backend.`

## 금지: 내부 이름은 바꾸지 않는다
폴더 `WowfAsk`, SavedVariables `WowfAskDB`, 슬롯 애드온 `WowfAskSlotNNN`, 프로토콜 `WFA`, 슬래시 `/wask` `/wfa` `/wowfask` `/와스크`, 저장소 이름 `wow-ask`. 인용된 이력 문장과 사용자 정정 날짜 기록도 그대로 둔다(`docs/11` 의 v1 계약 본문에 남은 `포에버 도우미` 는 당시 명세 인용이다).

## 로고 파일 (`docs/brand/`)
| 파일 | 용도 |
|---|---|
| `wask-icon.svg` | 마스터(정사각 viewBox 256, 컬러) |
| `wask-icon-mono.svg` | 단색(검정, W 와 ? 는 투명으로 뚫림). 인쇄, 한 색 배경 |
| `wask-logo.svg`, `wask-logo.png` | 가로 워드마크: 아이콘 + `Wask`(글자는 직접 그린 path, 글꼴 의존 없음) |
| `wask-icon-512.png` | 래스터 마스터 |
| `../../dev/WowfAsk/Media/wask-icon.tga` (64x64), `wask-icon-128.tga` | 게임 텍스처(32비트 비압축 TGA, 알파, 하단 원점) |
| `../../tools/wowf_ask/dashboard/wask-icon.svg` | 대시보드 파비콘/헤더(마스터 사본) |

재생성: `python -X utf8 tools/brand/make_icons.py` (SVG 는 표준 라이브러리, PNG/TGA 는 Pillow 가 있을 때).

## 여백, 최소 크기
- 아이콘 둘레 여백은 아이콘 너비의 1/8 이상. 로고에서 아이콘과 글자 사이는 아이콘 너비의 1/8.
- 최소 크기: 아이콘 24px(제목 줄 로고), 가로 로고 높이 32px. 32px 에서도 W 와 말풍선이 구분되는지 확인했다. 그보다 작게는 쓰지 않는다.
- 늘이거나 색을 바꾸지 않는다. 한 색이 필요하면 단색 변형을 쓴다.

## 색상
| 이름 | 값 |
|---|---|
| 남색 배경(위 -> 아래) | `#1d3470` -> `#0b1534` |
| 금색 테두리 | `#e0b043` |
| W 금색(위 -> 아래) | `#f6d77f` -> `#b9852a` |
| 물음표 크림 | `#fbefc4` |
| 워드마크 글자 / 외곽선 | `#f6d77f` / `#14224a` (어두운 UI 와 밝은 배경 모두에서 읽히도록 외곽선을 둔다) |
