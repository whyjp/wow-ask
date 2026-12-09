# 37. CurseForge 릴리스 (애드온 `WowAsk`)

## 문서 정보
- 상위 문서: [36c-packaging](36c-packaging.md) 14절(정식·dev 이름). 작성 2026-12-06.
- 표기: `[관찰]` 이 PC 에서 확인, `[미검증]` 추정·외부 확인 필요, `[설계 판단]`.
- 범위: CurseForge 에 올리는 것은 정식 애드온 `WowAsk` 하나다. 서비스(PyPI `wow-ask`)와 dev 빌드 `WowAsk-dev`, 개발 도구 애드온 `WowAskDevTools`, 슬롯 애드온은 올리지 않는다.

## 1. 프로젝트 사실

| 항목 | 값 |
|---|---|
| Project ID | `1855158`(숫자, 비밀이 아니다). TOC 의 `## X-Curse-Project-ID` 와 같다 |
| 상태 | 등록됨, 모더레이션 승인됨. 실험(Experimental) 프로젝트 여부와 올라간 파일은 확인하지 못했다 `[미검증]` |
| 실험 프로젝트의 제약 | 파일이 CurseForge 네트워크(앱 포함)로 동기화되지 않는다. 첫 파일을 올린 뒤 프로젝트 페이지의 "Submit for approval as non-experimental" 을 눌러야 한다 `[Aside 보고]` |
| 게임 버전 | WoW Forever `1.60.1` = 게임 버전 id `17053`(apiVersion `16001`). TOC `## Interface: 16001` 과 맞는다 `[Aside 보고]` |
| 프로젝트 이름·슬러그 | 이름 `WowAsk`, 슬러그 `wowask` 로 변경 완료(이전 `wask-wow-ask` 는 새 주소로 넘겨준다). Project ID 는 그대로 `[관찰 2026-12-06, Aside 보고]` |
| 공개 주소 | `https://www.curseforge.com/wow/addons/wowask`. 모더레이션 승인됨 |
| 분류 | 주 Chat & Communication, 추가 Quests & Leveling·Tooltip·Miscellaneous. 실제 기능과 심사에 맞는지는 확인하지 않았다 `[미검증]` |
| 첫 업로드 시점 | 애드온과 서비스의 이름 변경(서비스 단계, 36c 14.5)이 끝난 뒤 |
| 등록 문안 | [curseforge-listing](curseforge-listing.md)(영어) |

## 2. 묶는 방식: 저장소 안 스크립트 `[설계 판단]`

`tools/build_addon_zip.py` 가 `dev/WowAsk/` 에서 zip 을 만들고, `tools/test_addon_zip.py` 가 그 zip 을 검사한다. BigWigs packager(`.pkgmeta`)는 쓰지 않는다.

| 비교 | 저장소 스크립트(채택) | BigWigs packager |
|---|---|---|
| 제외 규칙의 시험 | 같은 Python 시험이 로컬과 워크플로에서 돈다 | bash 스크립트라 Windows 로컬에서 같은 결과를 보기 어렵다 |
| 애드온 위치 | `dev/WowAsk/` 를 그대로 읽는다 | 저장소 루트를 애드온으로 보고 `move-folders` 로 옮겨야 한다 |
| 결과 | 같은 입력이면 같은 바이트(파일 순서·시각 고정) | 태그·커밋 정보로 치환과 변경 이력을 만든다 |
| 업로드 | `tools/curseforge_upload.py`(표준 라이브러리, `--dry-run` 시험) | packager 가 직접 올린다 |
| 서드파티 코드 | 없다 | 워크플로에 외부 액션 하나가 더 든다 |

zip 은 파일 45개, 1,191,336 바이트, sha256 `381cfd67814fba9247eca390545c0ed0fc37fdb5914077e2fb7e004ec7de65c2` 다(버전 0.0.1, 빌드 0e85d8a, 2026-12-07) `[관찰]`. 애드온 파일이 바뀌면 크기와 해시도 바뀐다. zip 내용:

| 들어간다 | 빠진다 |
|---|---|
| `WowAsk/` 아래 TOC 와 TOC 가 적재하는 Lua, `Media/`, `Fonts/`(글꼴, `OFL.txt`, `NOTICE.txt`), 저장소의 GPL-3.0 전문을 복사한 `WowAsk/LICENSE.txt` | `tests/`, `README.md`, `__pycache__`, `*.py`, `*.pyc`, 슬롯 애드온, `WowAsk-dev`, `WowAskDevTools` |

넣는 파일의 규칙: git 이 추적하는 파일만 넣고, 확장자는 허용 목록(`.lua`, `.toc`, `.tga`, `.blp`, `.ttf`, `.txt`, `.xml`)만이며, 링크(심볼릭 링크, junction)는 거부한다. 원본 폴더에 추적하지 않는 파일(예 `Media/Thumbs.db`)이나 허용하지 않는 형식이 있으면 빌드가 실패한다.

검사(`tools/test_addon_zip.py`): 최상위가 `WowAsk/` 하나, `WowAsk/WowAsk.toc` 있음, TOC 가 적재하는 파일 전부 있음, 제외 대상과 실행 파일(`.exe`, `.dll`, `.py`, `.bat`, `.ps1` 등) 없음, 크기 3,000,000 바이트 이하, `LICENSE.txt` 가 GPL-3.0 전문, `Fonts/OFL.txt`·`Fonts/NOTICE.txt` 있음, 개인정보 패턴(사용자 홈 경로, 계정 폴더 이름이 든 WTF 경로, 이메일 주소)과 `tools/wowf_db/forbidden.py` 의 금지 값 0건(예외는 사용자가 공개해도 된다고 정한 정보 탭의 개발자 연락처 하나다. 시험에는 값이 아니라 zip 안 경로와 sha256 으로 둔다, docs/11 41절), TOC 의 Project ID 가 숫자, Interface 가 알려진 게임 버전 id 로 대응됨, 토큰 모양(PyPI·GitHub 토큰, UUID, 개인 키 머리) 0건. 변이 시험: 추적하지 않는 파일, 링크, 허용하지 않는 형식이 빌드를 실패시키고, `tests` 제외 규칙을 지우면 검사가 잡고, 원본 시각을 바꿔 다시 빌드해도 같은 바이트다.

## 3. 워크플로 `.github/workflows/curseforge.yml`

| 항목 | 내용 |
|---|---|
| 트리거 | `v*` 태그 푸시, 수동 실행(`workflow_dispatch`, 입력 `dry_run` 기본 `true`). 수동 실행으로 올리는 것은 main 에서 `dry_run` 을 끈 때뿐이다 |
| 작업 | `package`: 체크아웃 → zip 빌드(sha256 기록) → zip 검사와 업로드 스크립트 시험 → 태그와 TOC 버전 대조(dry-run) → zip 을 실행 아티팩트로 보관. `upload`(`package` 뒤, 조건 `(push 이고 refs/tags/v…) 또는 (workflow_dispatch 이고 dry_run == false 이고 refs/heads/main)`): 같은 zip 을 다시 빌드해 sha256 이 `package` 와 같은지 대조 → 변경 이력 → 업로드 |
| 권한 | `permissions: contents: read` 만. 체크아웃은 `persist-credentials: false`(작업 토큰을 git 설정에 남기지 않는다). `upload` 작업의 태그 다시 받기(`git fetch … refs/tags/<태그>`)가 자격 증명 없이 되는 것은 저장소가 공개라는 전제다 `[미검증]`. 저장소가 비공개로 바뀌면 `persist-credentials` 를 켜거나 토큰을 넘기는 방식을 다시 정한다 |
| 비밀과 승인 | 환경 `curseforge` 의 시크릿 `CF_API_KEY` 하나(저장소 시크릿이 아니라 환경 시크릿이라 환경의 필수 검토자 승인 전에는 작업에 넘어가지 않는다). `upload` 작업의 업로드 단계 환경 변수로만 받고 `::add-mask::` 로 가린다. 값을 출력하지 않는다. `upload` 작업은 환경 `curseforge` 에서 돈다. 필수 검토자(사람의 승인)는 사용자가 GitHub 저장소 Settings > Environments > curseforge 에서 정한다. 정하지 않으면 승인 없이 돈다 |
| 서드파티 액션 | `actions/checkout`, `actions/setup-python`, `actions/upload-artifact` 를 커밋 SHA 로 고정한다(주석에 태그). `upload-artifact` 의 SHA 와 태그의 대응은 이 PC 에서 네트워크로 확인하지 않았다 `[미검증]`. 첫 실행 전에 확인한다 |
| 업로드 | `POST https://wow.curseforge.com/api/projects/1855158/upload-file`, 헤더 `X-Api-Token`, `multipart/form-data` 의 `metadata`(JSON)와 `file`(zip) |
| `metadata` | `changelog`(주석 태그의 제목과 본문, `git tag -l --format='%(contents:subject)%0a%0a%(contents:body)'` 라 서명은 빠진다. 없으면 기본 문장), `changelogType` `markdown`, `displayName` `WowAsk <버전>`, `releaseType`(꼬리 없는 태그 `vX.Y.Z` 는 `release`, `-beta` 는 `beta`, `-alpha` 는 `alpha`, 태그가 없으면 `alpha`), `gameVersions` `[17053]` |
| 게임 버전 확인 | TOC 의 `## Interface` 를 `tools/build_addon_zip.py` 의 대응표(`16001 → 17053`)로 바꾼다. 표에 없는 Interface 면 빌드가 실패한다. 게임이 패치되면 CurseForge 의 게임 버전 목록에서 새 id 를 찾아 표에 더한다 |

외부 사용자가 알파 파일을 기본으로 보지 못한다 `[관찰 2026-12-07, Aside 보고]`: 공개 Files 탭이 "Show alpha files" 를 끈 상태에서 "No Results" 였다. beta 의 기본 노출과 CurseForge 앱의 기본 필터는 `[미검증]`. 그래서 사용자에게 내보내는 파일은 꼬리 없는 태그로 올리고, `-alpha`·`-beta` 는 시험 업로드에만 쓴다.

워크플로는 파일만 올린다. 프로젝트 이름, 요약, 설명, 분류는 바꾸지 않고, 그 변경은 Aside 나 사용자가 CurseForge 화면에서 한다.

알려진 차이: zip 의 `WowAsk/LICENSE.txt` 는 CurseForge 설치에만 있다. 인게임 라이선스 탭은 와스크 항목의 전문을 저장소 경로(`LICENSE`)로 보인다. 이 차이는 받아들인다(36c 14.7).

## 4. 릴리스 절차

1. 제품 버전을 올린다: `python -X utf8 tools/bump_version.py <새 버전>`(예 `0.0.5`). 애드온 TOC `## Version` 과 `A.VERSION` 을 서비스·휠과 같은 값으로 올리고 `Core/BuildInfo.lua`(빌드 해시가 TOC 를 포함한다)와 `site/` 를 다시 만든다(36c 13절).
2. 로컬 확인: `python -X utf8 tools/build_addon_zip.py` 와 `python -X utf8 -m unittest tools.test_addon_zip`.
3. main 에 병합한 뒤 수동 실행(`dry_run` 그대로 `true`)으로 아티팩트의 zip 을 받아 내용을 본다.
4. 주석 태그를 만든다. 태그 이름은 `v<TOC Version>` 이고(예 `v0.0.2` 는 release 로 올라간다), 시험 업로드는 단계 꼬리 `-alpha`, `-alpha.N`, `-beta`, `-beta.N` 을 붙인다(예 `v0.0.2-beta`). 태그 메시지가 변경 이력(changelog)이 된다. 태그의 버전 부분과 TOC `## Version` 이 다르면 워크플로가 업로드 전에 실패한다.
5. 태그를 푸시하면 워크플로가 올린다. 태그 푸시는 사용자가 한다.
6. 첫 업로드 뒤: Aside 에 "Submit for approval as non-experimental" 을 요청한다. 모더레이터 검토가 끝나기 전에는 다른 사람에게 보이지 않는다. 결과는 Aside 에 확인을 요청한다.

## 5. 시크릿 등록과 토큰

- 사용자가 등록한다: 먼저 GitHub 저장소 Settings > Environments 에서 환경 `curseforge` 를 만들고 필수 검토자를 정한 뒤, 로컬의 토큰 파일을 표준 입력으로 넘겨 환경 시크릿으로 등록한다 `gh secret set CF_API_KEY --env curseforge < <토큰 파일>`(값을 명령줄 인자나 화면에 쓰지 않는다). 에이전트는 등록하지 않는다.
- 토큰 재발급(노출 의심 때 즉시): Aside 에 요청해 CurseForge 의 API 토큰 화면에서 새 토큰을 만들고 이전 토큰을 지운다. 새 값으로 시크릿을 다시 등록한다.

## 6. 롤백과 사용자·Aside 의 몫

| 일 | 하는 사람 |
|---|---|
| 잘못 올린 파일 | 고친 다음 버전을 먼저 올린다. 파일 삭제나 보관(archive)은 Aside 또는 사용자가 CurseForge 화면에서 한다 |
| 등록 문안 반영 | [curseforge-listing](curseforge-listing.md) 의 영어 문안을 Aside 가 프로젝트 설명에 넣는다. 설명의 최종 갱신은 서비스 설치 가이드와 PyPI 게시가 끝난 뒤다 |
| 시크릿 등록, 태그 푸시 | 사용자 |
