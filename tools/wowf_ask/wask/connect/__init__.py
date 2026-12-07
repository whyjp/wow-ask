"""연결 계층(docs/36e): 제공자 경로(Route) 매니페스트, 모델 카탈로그, Policy Gate, 로그인 상태, 선택 적용, `/api/providers*`.

의존 방향(docs/36e 6.3): 대시보드 서버와 서비스가 이 패키지를 쓴다. 이 패키지는 서비스(`wask.service`)와 하네스 모듈
(`categories`, `grounding`, `prefetch`)을 import 하지 않는다. 실행기(`wask.executors`)와 `claude_runner` 도 이 패키지를 import 하지 않는다.
"""
