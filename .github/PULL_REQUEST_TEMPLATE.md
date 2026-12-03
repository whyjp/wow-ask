## 변경 내용

<!-- 무엇을, 왜. 관련 이슈와 계약 절(docs/11 등) -->

## 테스트

- [ ] `python -X utf8 -m unittest discover -s tools/wowf_ask -p "test_*.py"`
- [ ] `python -X utf8 -m unittest discover -s tools/wowf_db -p "test_*.py"`
- [ ] `python -X utf8 dev/WowfAsk/tests/run_tests.py` (lupa)

## 개인정보와 출처 체크리스트

- [ ] 캐릭터명, 서버명, 길드명, 계정 번호(WTF 폴더명), GUID(`Player-...`), 채팅, SavedVariables 값이 없다
- [ ] 사용자 홈 경로(`C:\Users\<이름>`)나 임시 폴더 절대 경로가 없다
- [ ] API 키, 토큰, 비밀번호, 개인 이메일이 없다
- [ ] 생성 데이터(`data/`, `Data_*.lua`, `dev/WowfAskSlots/`, `*.sqlite`, `docs/generated/`)를 올리지 않았다
- [ ] 새 스크린숏은 `docs/img/`에만 있고 이름표, 채팅, 서버명을 가렸다
- [ ] 외부 자료를 썼다면 출처와 라이선스를 적었다(`NOTICE.md`)
- [ ] 게임 폴더나 CurseForge 폴더에 쓰는 코드를 추가하지 않았다
