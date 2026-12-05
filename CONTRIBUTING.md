# 기여 안내

와스크는 개인 실험 프로젝트다. 이슈와 PR은 환영하지만 답이 늦을 수 있다. 문서와 커밋 메시지는 한국어가 기본이며 영어도 받는다.

## 개발 환경

- Windows, Python 3.10 이상(3.13에서 확인). 런타임 코드는 필요한 라이브러리를 `pyproject.toml`의 `dependencies`에 추가해 쓸 수 있다(2026-12-05 방침 변경, `docs/33` D8). 표준 라이브러리로 충분하면 그대로 쓴다. 의존을 추가할 때는 이유, Windows 휠 유무, 라이선스, 없을 때의 동작을 PR에 적는다(기준은 `docs/33` 7.1절).
- 테스트용 선택 의존성: `python -m pip install lupa Pillow` (또는 `python -m pip install ".[dev]"`)
- 한글 출력이 깨지지 않도록 파이썬은 `-X utf8`로 실행한다.
- 실제 답변 확인에는 Claude Code CLI(`claude`), 로컬 DB 생성에는 `gh`가 필요하다. 테스트에는 둘 다 필요 없다.

## 테스트

```
python -X utf8 -m unittest discover -s tools/wowf_ask -p "test_*.py"
python -X utf8 -m unittest discover -s tools/wowf_db -p "test_*.py"
python -X utf8 dev/WowfAsk/tests/run_tests.py          # lupa 필요, 애드온 오프라인 mock
```

PR 전에 세 가지를 모두 돌린다. 게임, 네트워크, `claude`를 부르는 테스트는 만들지 않는다(가짜 runner와 mock을 쓴다).

## 규칙

- **게임 폴더와 CurseForge 폴더는 읽기 전용이다.** 코드가 게임 폴더에 쓰는 것은 `install.ps1`의 junction 생성뿐이다. WoW 실행 중에는 `WTF` 파일을 고치지 않는다(종료할 때 덮어쓴다).
- **개인정보를 커밋하지 않는다.** 계정 번호(WTF 하위 폴더명), 캐릭터명, 서버명, 길드명, GUID(`Player-...`), 채팅, SavedVariables 값, 사용자 홈 경로가 들어간 파일, 스크린숏, 로그를 올리지 않는다. 문서에는 구조와 키 이름만 적고, 경로는 상대 경로나 `<USER_HOME>`으로 쓴다.
- **생성 데이터를 커밋하지 않는다.** `data/`, `dev/WowfAskData/Data_*.lua`, `dev/WowfAskSlots/`, `docs/generated/`, `*.sqlite`는 `.gitignore`에 있다. 다른 애드온 파일을 저장소에 복사하지 않는다.
- **출처와 라이선스를 적는다.** 외부 자료를 쓰면 출처 URL과 라이선스를 문서에 남기고, 새 데이터 원천은 [`NOTICE.md`](NOTICE.md)와 `docs/14-local-db.md`에 추가한다. 공략 글은 사실만 자기 표현으로 요약하고 원문 문장을 옮기지 않는다([`wiki/README.md`](wiki/README.md)). 라이선스가 없는 저장소의 코드는 복사하지 않는다.
- 문서의 사실은 `[관찰]`(직접 확인)과 `[미검증]`(추정, 외부 확인 필요)으로 구분한다.
- 애드온 ↔ 백엔드 형식을 바꾸면 `docs/11-mvp-contract.md`에 계약 개정으로 적는다.

## 커밋 메시지

- 제목 한 줄: 무엇을 바꿨는지 한국어로 짧게(예: `백엔드: 슬롯 창 소진 시 재시도 간격 조정`). 앞에 영역(`애드온`, `백엔드`, `대시보드`, `DB`, `위키`, `문서`)을 붙이면 좋다.
- 본문: 왜 바꿨는지, 계약 절 번호, 테스트 결과.
- 한 커밋에는 한 가지 논리적 변경만 담는다.

## PR

[PR 템플릿](.github/PULL_REQUEST_TEMPLATE.md)의 개인정보 체크리스트를 채운다. 기여한 코드는 이 저장소의 라이선스(GPL-3.0)로 배포되는 데 동의한 것으로 본다.
