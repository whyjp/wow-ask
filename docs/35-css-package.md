# 35. 와스크 CSS 패키지 (`css/`)

대시보드와 랜딩(사용 가이드)이 쓰는 CSS를 저장소 루트의 `css/` 한 폴더에서 관리합니다.
대시보드 서버는 이 폴더를 그대로 서빙하고, 랜딩 사본(`site/css/`)은 `tools/build_site.py`가 만듭니다.
손으로 유지하는 CSS 사본은 없습니다.
와스크 CSS는 비공식·비영리 팬메이드 CSS이며 MIT로 배포합니다.
글꼴(Wanted Sans)은 OFL 그대로이고, 저장소의 나머지는 GPL-3.0입니다.

사용자 결정(2026-12-05): 프로젝트의 모든 CSS를 한 폴더로 모아 파편화 없이 관리합니다.
블리자드 자산(글꼴, 텍스처, 아이콘, 로고)을 넣지 않고, 글꼴은 Wanted Sans(OFL)만 씁니다.
CSS 패키지는 MIT로 확정했고, 비제휴·비영리 문구를 패키지에 둡니다.
이유는 대시보드, 랜딩, 아티팩트가 같은 CSS를 복사해 쓰면서 스크롤바와 페이지별 규칙이 어긋났기 때문입니다.

## 1. 통일 규칙

대시보드와 랜딩이 같은 원천 `css/`를 읽도록 아래 규칙을 지킵니다.
`tools/wowf_ask/bench/eval_artifact_page/index.html`, `tools/wowf_ask/bench/eval_report_html.py`의 인라인 `<style>`은 와스크 토큰(`--gold`, `WantedWow`, 스크롤바)을 쓰지 않는 독립 보고서 페이지라 범위 밖입니다. `wowf_io.py`의 `<style>`은 외부 페이지를 파싱하는 코드이며 CSS가 아닙니다.

| 항목 | 규칙 |
|---|---|
| 스크롤바 | `wow.css`의 스크롤바 구획이 정합니다. webkit 계열은 금속 스크롤바(`::-webkit-scrollbar`, 페이지 스크롤바 16px, 손잡이 최소 56px), Firefox는 표준 속성을 씁니다. |
| 글꼴 굵기 | `css/fonts.css` 하나가 400 Regular, 700 Bold, 800 ExtraBold 세 개를 정의합니다. 랜딩만 빌더가 woff2를 data URI로 바꿉니다. |
| `url()` 경로 | 모두 CSS 파일 기준 상대 경로입니다. 대시보드는 `/static/assets/`, 랜딩은 `css/assets/`로 풀립니다. |
| 대시보드 전용 규칙 | 상단 줄 고정 폭(`#conn`, `#running`, `#clock`)과 보기 전환(`@view-transition`, `.head`)은 `dashboard.css`에 둡니다. 랜딩에도 `.head`가 있어서, 보기 전환을 공용 파일에 두면 언어 전환 이동이 바뀝니다. |
| 아이콘 버튼 | 랜딩 템플릿의 테마 버튼은 `class="btn icon-btn icon-only"`로 공용 `.btn` 규칙을 그대로 씁니다. |
| 테마 세그먼트(`.seg`, `.seg-btn` 등) | 공용 `wow.css`, `faction-horde.css`에 둡니다. `.seg-btn`, `.mode-btn`은 랜딩에 해당 요소가 없습니다. `.seg`는 랜딩 상단의 언어·테마 버튼 묶음(`span.seg`)에도 걸려 1px 테두리와 그림자가 생기고 `.langbox` 높이가 24px에서 26px로 늘어납니다. 그래서 `landing.css`의 `.seg` 규칙이 테두리, 그림자, 반경, `overflow`를 되돌립니다(`border:0; border-radius:0; box-shadow:none; overflow:visible`). |
| 영문 페이지 | 한국어와 영어 페이지는 같은 다섯 파일을 같은 순서로 읽고(영어는 `../css/`), 시험이 이를 지킵니다. 내용의 파편화는 `build_site.py`의 단일 원천이 막습니다. |

## 2. 구조

```
css/
  README.md            사용법, 파일 구성, 변수 목록, 라이선스 구조
  LICENSE              MIT (CSS 와 assets/*.svg)
  NOTICE.md            비제휴·비영리 고지(한국어·영어), 블리자드 자산 없음
  fonts.css            @font-face 세 개(WantedWow 400/700/800)
  wow.css              토큰(다크 기본, 양피지 라이트)과 공용 틀(기본 요소, 스크롤바, 상단 바, 탭, 버튼, 토글, 패널, 라벨)
  faction-horde.css    호드 진영 토큰과 색 덮어쓰기
  dashboard.css        대시보드 전용
  landing.css          랜딩 전용
  landing-reset.css    랜딩 바탕 초기화
  assets/*.svg         직접 그린 SVG (tools/brand/make_ui_assets.py, ic-copy.svg 는 손으로 그림)
  assets/fonts/        Wanted Sans 서브셋 woff2 세 개와 OFL.txt (tools/brand/make_ui_fonts.py)
```

폴더 이름은 `css/`입니다.
CSS가 가리키는 SVG와 글꼴까지 들어 있어 이 폴더만 복사하면 다른 페이지에서 바로 쓸 수 있고, 저장소 루트에 두어 대시보드(`tools/`)와 랜딩(`site/`) 어느 쪽에도 속하지 않게 했습니다.
`wow.css`와 `faction-horde.css`는 대시보드 URL(`/static/wow.css`)과 시험이 쓰는 이름입니다.
사용자 제안의 "공통 토큰" 파일은 `wow.css`의 `:root` 블록과 `faction-horde.css`의 진영 블록이 맡습니다.
토큰과 틀을 더 나누면 진영 시험(`FactionThemeTests`)이 기대는 캐스케이드 순서(기본 -> 얼라이언스 라이트 -> 호드)를 파일 사이로 옮겨야 해서 나누지 않았습니다.

읽는 순서는 다음과 같습니다.

| 화면 | 순서 |
|---|---|
| 대시보드 | `fonts.css` -> `wow.css` -> `dashboard.css` -> `faction-horde.css` |
| 랜딩 | `landing-reset.css` -> `fonts.css` -> `wow.css` -> `landing.css` -> `faction-horde.css` |

## 3. 대시보드 서빙

서버가 원천 폴더를 그대로 서빙합니다.
`dashboard_server.CSS_DIR`(저장소 `css/`)에서 `*.css`와 `assets/`, `assets/fonts/`를 내주고, 나머지(`index.html`, `app.js`, 로고)는 `dashboard/`에서 내줍니다.
`dev_mock.py`도 같은 폴더를 읽습니다.
이름 규칙, 한 단계 하위 폴더, 경로 탈출 검사, 캐시 규칙(화면 코드는 ETag 재검증, 에셋·글꼴은 1시간)은 그대로입니다.

빌드 때 `dashboard/`로 복사하는 방법보다 이쪽을 골랐습니다.
복사하면 서비스를 띄우기 전에 빌드 단계를 잊을 수 있고, 커밋된 사본이 하나 더 생겨 검사할 대상이 늘어납니다.
서버가 읽으면 고친 원천이 다음 새로고침에 바로 보이고 어긋날 사본이 없습니다.

## 4. 랜딩 빌드

`python -X utf8 tools/build_site.py`가 HTML과 함께 `site/css/`와 `site/OFL.txt`를 만듭니다.

- `landing-reset.css`, `wow.css`, `landing.css`, `faction-horde.css`는 원천과 바이트가 같은 사본입니다.
- CSS가 `url()`로 가리키는 SVG만 `site/css/assets/`로 옮깁니다(고아 파일 검사 때문에 쓰지 않는 파일은 옮기지 않습니다).
- `fonts.css`만 woff2를 data URI로 넣은 변환본입니다. Pages 공개 허용 목록(`publish_pages.ALLOWED_SUFFIXES`)에 woff2가 없기 때문입니다. 세 글꼴을 넣어 약 785KB이고 텍스트 상한(1MB) 안입니다.
- `OFL.txt`는 `css/assets/fonts/OFL.txt`의 사본이며 사이트 루트에만 둡니다(`ALLOWED_NAMES`).
- `LICENSE`, `README.md`, `NOTICE.md`, woff2는 사이트로 옮기지 않습니다(허용 목록 밖).
- `--check`는 사본이 원천과 다르거나, 원천에 없는 파일이 `site/css/`에 남아 있거나, CSS가 패키지 밖을 가리키면 1을 돌려줍니다.

`site/`는 직접 고치지 않습니다.
`.github/workflows/pages.yml`은 `css/**`가 바뀌어도 검사와 배포를 돌립니다.

## 5. 패키징 (uv 배포)

wheel은 `css/`를 `wask/resources/css/`로 옮겨 담습니다(`pyproject.toml`의 `sources`). 대시보드 서버는 `wask_paths.Paths.css_dir`을 읽으므로 개발 체크아웃은 저장소 `css/`, 설치 환경은 패키지 안의 사본을 서빙합니다(docs/36c 3.2, 5절).

## 6. 라이선스와 고지

| 대상 | 라이선스 |
|---|---|
| `css/`의 CSS와 `css/assets/*.svg` | MIT (`css/LICENSE`) |
| `css/assets/fonts/`의 Wanted Sans 서브셋 | SIL OFL 1.1 (`css/assets/fonts/OFL.txt`) |
| 그 밖의 저장소 | GPL-3.0 (루트 `LICENSE`) |

MIT 저작권 표기는 루트 README의 표기(`Copyright (C) 2026 whyjp`)를 따릅니다.
비제휴·비영리 문구(한국어·영어)는 `css/NOTICE.md`에 있습니다.
루트 `README.md`, `README.en.md`, `NOTICE.md`(머리말과 "Wanted Sans" 절의 마지막 항목)에도 이 이중 구조를 적었습니다.
`NOTICE.md`의 `##` 절은 인게임 라이선스 탭 항목과 하나씩 대응하므로(`tools/gen_addon_licenses.py`) 와스크 CSS는 새 절을 만들지 않고 Wanted Sans 절에 둡니다.

## 7. 블리자드 자산 점검

CSS가 가리키는 대상을 모두 확인했습니다 `[관찰]`.

| 종류 | 대상 | 결과 |
|---|---|---|
| 파일 `url()` | `assets/corner-{tl,tr,bl,br}.svg`, `divider.svg`, `tex-leather.svg`, `tex-parchment.svg`, `ic-check.svg`, `ic-dot.svg`, `ic-chev.svg`, `ic-copy.svg`, `ic-warn.svg`, `ic-npc*.svg` 7개 | 직접 그린 `rect`·`path`·`feTurbulence` 도형입니다. `<image>`, 외부 참조가 없습니다. |
| 글꼴 `url()` | `assets/fonts/WantedSans-{Regular,Bold,ExtraBold}.subset.woff2` | Wanted Sans 서브셋입니다(NOTICE.md의 sha256과 같음). |
| data URI | `faction-horde.css`의 구리색 모서리·구분선·질감 SVG 8개 | 위 SVG를 색만 바꿔 넣은 것입니다. |
| 글꼴 이름 | `WantedWow`, `Malgun Gothic`, `Apple SD Gothic Neo`, `Noto Sans KR`, `Consolas`, `D2Coding`, 일반 이름 | 게임 글꼴(Friz Quadrata, Morpheus, Skurri 등)이 없습니다. |
| 로고 | 패키지에 없음 | 대시보드·랜딩 로고(`wask-icon*.svg`)는 패키지 밖이며 직접 그린 말풍선·W·? 도형입니다(docs/brand.md). 호드 로고도 같은 도형에 색만 바꿨고 진영 문장은 쓰지 않습니다. |

블리자드 자산은 없습니다.
`tools/test_css_package.py`가 이 상태를 지킵니다.

## 8. 검사와 시험

| 시험 | 지키는 것 |
|---|---|
| `tools/test_css_package.py` `PackageContentsTest` | 패키지 파일 허용 목록(그림·다른 글꼴 금지), MIT·고지 문구, `url()`은 패키지 SVG·Wanted Sans·내장 SVG만, `@import`·외부 주소 금지, 글꼴 이름 허용 목록, 게임 자산 이름 금지, SVG에 `<image>`·외부 참조 금지. 검사 함수가 외부 그림, png data URI, 게임 글꼴, `@import`를 잡는지 변이로 확인합니다. |
| `SameSourceTest` | 한국어·영어 페이지가 같은 다섯 파일을 같은 순서로 읽고, 사본의 sha256이 원천과 같습니다(fonts.css는 변환본과 같고, 넣은 글꼴은 패키지 woff2와 같음). 대시보드 `index.html`도 원천 파일만 읽고 `dashboard/`에 CSS 사본이 없습니다. |
| `BuildCheckTest` | 임시 복사본에서 사이트 사본 한 바이트, 원천 CSS, 글꼴, 남은 파일, 패키지 밖 `url()`을 바꾸면 `--check`가 1을 돌려줍니다. |
| `DashboardServesSourceTest` | 기본 설정의 서버가 `/static/*.css`, 에셋, 글꼴을 원천과 같은 바이트로 내주고 패키지 문서는 내주지 않습니다. |
| `tools/wowf_ask/test_dashboard.py` | 서빙 폴더 분리(원천 CSS 200, `dashboard/`의 CSS 404), 링크와 상대 `url()` 해석, 진영 토큰 누락·대비 검사(원천 파일을 읽음). |
| `tools/publish_pages.py` | 사이트 사본의 허용 파일 종류, CSS `@import`·외부 URL 금지, 고아 파일. |

## 9. 고치는 방법

1. `css/`의 파일을 고칩니다(`site/css/`나 `dashboard/`에 CSS를 두지 않습니다).
2. `python -X utf8 tools/build_site.py`로 랜딩 사본을 다시 만듭니다.
3. `python -X utf8 tools/build_site.py --check`, `python -X utf8 tools/publish_pages.py`, `python -X utf8 -m unittest tools.test_css_package tools.test_site_sync tools.test_publish_pages`를 돌립니다.
4. 대시보드는 새로고침하면 바뀐 원천을 읽습니다(서버가 요청마다 파일을 읽으므로 CSS만 고칠 때 서비스를 다시 시작하지 않아도 됩니다).

에셋은 `python -X utf8 tools/brand/make_ui_assets.py`, 글꼴은 `python -X utf8 tools/brand/make_ui_fonts.py`가 `css/assets/`에 다시 만듭니다.
새 토큰을 `wow.css`에 더하면 `faction-horde.css`에도 더합니다(`FactionThemeTests`가 누락을 잡습니다).
