"""개발 수집기 둘(NPC 이름 수집 계약 43, 한국어 이름 워머 계약 52)을 제품 서비스의 확장 지점(`wask.extensions`)에 붙이는 확장.

프레임 처리 순서는 계약이 정한다(docs/11 52.2, 43.4). 한 확장이 두 수집기를 갖고 순서를 여기서 정한다(붙인 순서에 기대지 않는다).
- CP: NPC 이름 수집기(`nn=1`) → 워머(대기열이 있고 질문 중이 아닐 때) → (서비스의) 제목 수집 관리자
- QS, NAMES: 워머 → NPC 이름 수집기 → (서비스의) 기본 처리. 워머 묶음은 `nc` 로 가려 워머만 받는다(NPC 수집기가 모든 `nc` 프레임을 먹으므로 워머를 먼저 묻는다).
- HELLO: 두 수집기 모두(서비스의 세션 시작 처리는 확장 뒤에도 늘 실행된다).

`attach` 가 단일 배선이다. 실행기의 시작 훅(`start_hook`)과 시험이 같은 함수를 부른다.
"""
from __future__ import annotations

from pathlib import Path

import wask.wask_paths as wask_paths
from wask_dev.npc_names import NpcNameCollector
from wask_dev.warm_names import WarmCollector


class DevExtension:
    """npcn(NpcNameCollector)·warm(WarmCollector) 중 있는 것만 다룬다. 두 속성은 시험이 호출을 감시하려고 인스턴스 메서드를 바꿔도 되도록 부를 때마다 읽는다."""
    name = "wask_dev"

    def __init__(self, npcn: NpcNameCollector | None = None, warm: WarmCollector | None = None):
        self.npcn, self.warm = npcn, warm
        self.names_import: dict | None = None      # 서비스 시작 때 이름 사전의 g:<id> 를 사이드카로 옮긴 결과(attach 가 채운다)
        self.frame_handlers = {"HELLO": self._on_hello, "CP": self._on_cp, "QS": self._on_qs, "NAMES": self._on_names}

    def _on_hello(self, fr) -> bool:
        if self.npcn is not None:
            self.npcn.on_hello(fr.sid)
        if self.warm is not None:
            self.warm.on_hello(fr.sid)
        return False

    def _on_cp(self, fr) -> bool:
        if self.npcn is not None and self.npcn.on_cp(fr.sid, fr.payload) is not None:
            return True
        return self.warm is not None and self.warm.on_cp(fr.sid, fr.payload) is not None

    def _on_qs(self, fr) -> bool:
        if self.warm is not None and self.warm.on_qs(fr.sid, fr.payload):
            return True
        return self.npcn is not None and bool(self.npcn.on_qs(fr.sid, fr.payload))

    def _on_names(self, fr) -> bool:
        if self.warm is not None and self.warm.on_names(fr.sid, fr.payload):
            return True
        return self.npcn is not None and bool(self.npcn.on_names(fr.sid, fr.payload))

    def status(self) -> dict:
        out = {}
        if self.npcn is not None:
            out["npc_names"] = self.npcn.status_view()
        if self.warm is not None:
            out["warm"] = self.warm.status_view()
        return out

    def tick(self) -> None:
        if self.npcn is not None:
            self.npcn.tick()
        if self.warm is not None:
            self.warm.tick()

    def close(self) -> None:
        if self.npcn is not None:
            self.npcn.close()       # 받은 NPC 이름을 사이드카에 쓰고 끝낸다
        if self.warm is not None:
            self.warm.close()       # 받은 워머 이름을 사이드카에 쓰고 상태를 저장한다


def attach(svc, paths: "wask_paths.Paths | Path | str", channel, db_path: Path | None) -> DevExtension | None:
    """두 수집기를 만들어 서비스에 확장으로 붙이고(`svc.add_extension`) 이름 사전의 g:<id> 를 사이드카로 옮긴다(한 번). 수집 채널이 없으면 아무것도 하지 않고 None."""
    if channel is None:
        return None
    say = lambda m: svc._say(m)  # noqa: E731
    ext = DevExtension(npcn=NpcNameCollector(paths, channel=channel, say=say, db_path=db_path),
                       warm=WarmCollector(paths, channel=channel, say=say, db_path=db_path))
    ext.names_import = ext.npcn.import_names_ko(svc.names.snapshot())
    svc.add_extension(ext)
    return ext


def start_hook(svc, paths, channel, db_path) -> None:
    """`wask.service.EXTENSIONS` 의 시작 훅(서비스 객체·경로·수집 채널·로컬 DB 경로가 준비된 뒤 `_serve` 가 부른다)."""
    ext = attach(svc, paths, channel, db_path)
    if ext is None:
        print("[ask] 개발 모드: 수집 채널이 없어(--no-collect 또는 설치 환경 배치) 개발 수집기를 붙이지 않는다")
        return
    print(f"[ask] 개발 모드: NPC 이름 수집 (사이드카 data/db/collected/npc_names_ko.json, "
          f"이름 사전에서 옮김 새 {(ext.names_import or {}).get('added', 0)})")
    print("[ask] 개발 모드: 한국어 이름 워머 (요청 data/ask/collect/warm_request.json 또는 python -X utf8 -m wask_dev.warm_names --request items,spells,quests, "
          "사이드카 data/db/collected/warm_names_ko.json)")
