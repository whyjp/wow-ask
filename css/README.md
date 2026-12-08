# 와스크 CSS (Wask CSS)

와스크 대시보드와 랜딩(사용 가이드)이 함께 쓰는 CSS 원천입니다.
와우 UI의 분위기(어두운 가죽 면, 금색 이중 테두리, 모서리 장식, 빨간 버튼, 양피지 라이트)를 직접 그린 도형과 색 토큰으로 냅니다.
비공식 팬메이드이며 블리자드와 제휴하지 않았습니다(`NOTICE.md`).
이 폴더만 가져가 다른 페이지에 써도 됩니다.

## 라이선스

| 대상 | 라이선스 | 파일 |
|---|---|---|
| 이 폴더의 CSS와 `assets/*.svg` | MIT | `LICENSE` |
| `assets/fonts/*.woff2` (Wanted Sans 서브셋) | SIL Open Font License 1.1 | `assets/fonts/OFL.txt` |
| 이 폴더 밖의 와스크 저장소(애드온, 서비스, 문서) | GPL-3.0 | 저장소 루트 `LICENSE` |

CSS를 MIT로 가져다 쓸 때도 글꼴은 OFL 조건을 따릅니다.
글꼴을 함께 옮길 때는 `assets/fonts/OFL.txt`를 같이 둡니다.

## 파일

| 파일 | 내용 | 대시보드 | 랜딩 |
|---|---|---|---|
| `fonts.css` | `@font-face` 세 개(WantedWow 400 Regular, 700 Bold, 800 ExtraBold). `assets/fonts/`의 woff2를 읽습니다. | 읽음 | 읽음(글꼴을 data URI로 넣은 변환본) |
| `wow.css` | 색·글꼴·치수 토큰(다크 기본, 라이트는 양피지)과 공용 틀: 기본 요소, 금속 스크롤바, 상단 바, 탭 줄, 버튼, 토글, 패널, 라벨, 신뢰도 표지 | 읽음 | 읽음 |
| `faction-horde.css` | 호드 진영 색. `<html data-faction="horde">`일 때만 걸립니다. 토큰 덮어쓰기와 토큰으로 못 닿는 색 몇 개뿐입니다. | 읽음 | 읽음 |
| `dashboard.css` | 대시보드 보기(질문 상세, 이력, 통계, 콘솔, 메모리, 파이프라인)와 상단 줄 고정 폭, 보기 전환 | 읽음 | - |
| `dashboard-providers.css` | 모델 선택 보기(카드 2x2, 안내 대화상자, 로그인 진행 칸)와 상단 `모델 선택 필요` 배지 | 읽음 | - |
| `dashboard-usage.css` | 구독 사용량 표시(상단 요약 줄, 제공자 카드의 사용량 블록과 모든 창, 기준 표시와 경고 표시, 한도 도달 문구, 소진 예상 표시, playground 선택 줄의 작은 막대) | 읽음 | - |
| `dashboard-playground.css` | playground 채팅 보기(경로·모델 선택 바, 대화 열, 하단 입력창, 로컬 데이터 스위치) | 읽음 | - |
| `landing.css` | 랜딩 소개, 절 패널, 표, 그림, 설치 명령 복사 줄, 언어 전환, 탭 줄 반응형 | - | 읽음 |
| `landing-reset.css` | 랜딩 바탕 초기화(가장 먼저 읽음) | - | 읽음 |
| `assets/*.svg` | 모서리 장식, 구분선, 가죽·양피지 질감, 12x12 도트 아이콘. 직접 그린 도형입니다(`ic-copy.svg`는 손으로 그렸고, 나머지는 `tools/brand/make_ui_assets.py`로 다시 만듦). | 서버가 서빙 | 쓰는 것만 사이트로 복사 |
| `assets/fonts/` | Wanted Sans 서브셋 woff2 세 개와 `OFL.txt` | 서버가 서빙 | `fonts.css` 변환본에 들어감 |

읽는 순서가 중요합니다.
`fonts.css` -> `wow.css` -> 페이지 전용 파일(`dashboard.css`와 `dashboard-providers.css`와 `dashboard-playground.css`와 `dashboard-usage.css`, 또는 `landing.css`) -> `faction-horde.css` 순서입니다.
랜딩은 맨 앞에 `landing-reset.css`를 더 읽습니다.

## 다른 페이지에서 쓰기

폴더를 통째로 복사하고 다음처럼 읽습니다.
CSS 안의 `url()`은 모두 CSS 파일 기준 상대 경로(`assets/...`)라 폴더 구조만 유지하면 됩니다.

```html
<link rel="stylesheet" href="css/fonts.css">
<link rel="stylesheet" href="css/wow.css">
<link rel="stylesheet" href="css/faction-horde.css">
```

틀은 클래스로 고릅니다.
`.topbar`(상단 바), `.views`와 `.view-link`(탭 줄), `.panel`과 `.panel-head`, `.panel-title`(패널), `.btn`과 `.btn-ghost`, `.btn-sm`(버튼), `.toggle`(켜고 끄는 버튼), `.chip`(각진 라벨), `.badge`(상태 표지)가 있습니다.
테마는 `<html>` 속성으로 정합니다.
`data-theme="light"` 또는 `"dark"`가 없으면 시스템 설정(`prefers-color-scheme`)을 따릅니다.
`data-faction="horde"`를 달면 호드 색이 됩니다.

## 변수(토큰)

색은 모두 `wow.css`의 `:root` 토큰에서 정합니다.
값의 근거는 저장소 `docs/brand.md`의 "UI 팔레트"입니다.

| 묶음 | 변수 |
|---|---|
| 바탕과 면 | `--bg`, `--surface`, `--surface-2`, `--surface-3`, `--tip-bg`, `--tip-edge`, `--head-bg`, `--sel-bg`, `--edge`, `--main-bg`, `--active-bg`, `--head-shadow`, `--drop`, `--tab-bg`, `--tab-ink`, `--tab-edge` |
| 글자 | `--ink`, `--muted`, `--head-ink`, `--bar-ok`, `--title`, `--link`, `--text-shadow` |
| 금속 | `--gold-hi`, `--gold`, `--gold-lo`, `--gold-dim`, `--line`, `--accent`, `--accent-soft`, `--focus` |
| 품질 색(게임 아이템 등급 색 값) | `--q-poor`, `--q-common`, `--q-uncommon`, `--q-rare`, `--q-epic`, `--q-legend`, `--q-rare-t`, `--q-epic-t` |
| 의미 색 | `--high`, `--high-bg`, `--mid`, `--mid-bg`, `--low`, `--low-bg`, `--err`, `--err-bg`, `--warn`, `--warn-bg`, `--warn-line`, `--hunt`, `--growth`, `--ask`, `--ref-s`, `--ref-q`, `--ref-i`, `--ref-g`, `--ref-m`(각 `-bg` 포함) |
| 게임 상자(테마와 무관) | `--game-bg`, `--game-edge`, `--game-ink`, `--game-num` |
| 상단 바 | `--top-title`, `--top-hi`, `--top-lo`, `--top-ink`, `--top-muted` |
| 빨간 버튼 | `--btn-hi`, `--btn-lo`, `--btn-edge`, `--btn-ink` |
| 질감과 선 | `--tex`(면 질감), `--divider`(구분선) |
| 치수와 글꼴 | `--radius-s`, `--radius-m`, `--inset-shade`, `--font-title`, `--font`, `--font-mono`, `--top-h` |

`faction-horde.css`는 위 토큰 대부분을 덮고, 버튼 호버와 토글처럼 `wow.css`에 색이 직접 적힌 곳을 위해 `--btn-hov-hi`, `--ghost-hi`, `--tog-hi`, `--sb-hover` 같은 호드 전용 토큰을 더 둡니다.
`landing.css`는 위 토큰의 별칭(`--panel`, `--ok`, `--unk`, `--block`, `--skip`, `--out`, `--in`, `--log`, `--test`와 각 `-bg`, `--page-w`)만 더합니다.

## 규칙

- 블리자드의 글꼴, 텍스처, 아이콘, 로고, 진영 문장은 넣지 않습니다.
- `url()`은 이 폴더의 `assets/` 안 SVG와 Wanted Sans woff2, 또는 `data:image/svg+xml` 만 가리킵니다.
- 외부 주소, `@import`, CDN을 쓰지 않습니다.
- 글꼴 이름은 `WantedWow`와 운영체제 기본 글꼴만 씁니다.

이 규칙은 저장소의 `tools/test_css_package.py`가 지킵니다.
와스크 저장소에서 고칠 때는 이 폴더만 고칩니다.
대시보드 서버는 이 폴더를 그대로 서빙하고, 랜딩 사본(`site/css/`)은 `python -X utf8 tools/build_site.py`가 만듭니다.
자세한 구조는 `docs/35-css-package.md`에 있습니다.
