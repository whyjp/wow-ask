"""서비스 확장 지점: 바깥 실행기(launcher)가 서비스에 프레임 처리기·상태 보기·주기 작업을 붙이는 작은 틀. 표준 라이브러리만.

확장은 아래 속성과 메서드를 **선택적으로** 가진 임의의 객체다(없는 것은 건너뛴다). 서비스는 확장이 무엇을 하는지 모르고, 어떤 확장도 없을 때의 동작은
확장 지점이 없던 서비스와 같다.

    ext.frame_handlers : {프레임 종류: handler(fr) -> bool}   종류는 service.KINDS 의 것(PUMP 제외). 서비스의 해당 종류 처리기보다 먼저, 붙인 순서대로 부른다.
                                                             참(True)을 돌려주면 그 프레임을 먹은 것이라 뒤 확장과 서비스의 처리기는 건너뛴다.
                                                             HELLO 는 먹을 수 없다(세션 시작은 늘 서비스가 처리하고, 모든 확장이 받는다).
                                                             처리기가 예외를 내면 오류로 세고(stats["errors"]) 먹은 것으로 본다(HELLO 는 먹지 않은 것으로 본다).
    ext.status()       : dict                                `AskService.collect_status()` 에 합쳐진다(상태 보기 제공자).
    ext.tick()         : 서비스 실행 루프가 부른다(0.1초 안팎마다).
    ext.close()        : 서비스가 끝날 때 한 번 부른다.

처리기는 부를 때마다 `ext.frame_handlers[kind]` 로 다시 찾는다(등록 때 사본을 잡지 않는다). `status`·`tick`·`close` 의 예외는 서비스를 멈추지 않고 한 번만 알린다.

붙이는 법: `AskService.add_extension(ext)`. 바깥 실행기는 서비스를 만들기 전에 `wask.service.EXTENSIONS` 에 시작 훅 `hook(svc, paths, channel, db_path)` 를 넣고,
서비스가 시작할 때(`_serve`, 서비스 객체·경로·수집 채널·로컬 DB 경로가 준비된 뒤) 훅이 차례로 불려 `svc.add_extension(...)` 을 한다.
수집 채널이 없는 배치(`--no-collect`, 설치 환경 배치)에서는 `channel` 이 None 이다. 훅은 서비스 시작 실패로 이어질 수 있게 예외를 그대로 낸다.
"""
from __future__ import annotations

# 먹을 수 없는 종류: 서비스가 늘 처리해야 하는 프레임(세션 시작)
NEVER_CONSUMED = frozenset({"HELLO"})


class ExtensionHost:
    """한 서비스에 붙은 확장 목록과 호출 규칙. kinds 는 붙일 수 있는 프레임 종류, on_error(ext, where, exc) 는 확장의 예외를 서비스가 세고 적는 곳이다."""

    def __init__(self, kinds, on_error):
        self.kinds = frozenset(kinds)
        self.on_error = on_error
        self._exts: list = []
        self._by_kind: dict = {}
        self._reported: set = set()

    def __len__(self) -> int:
        return len(self._exts)

    def add(self, ext) -> None:
        handlers = getattr(ext, "frame_handlers", None) or {}
        bad = sorted(k for k in handlers if k not in self.kinds)
        if bad:
            raise ValueError(f"붙일 수 없는 프레임 종류 {bad} (가능: {sorted(self.kinds)})")
        if any(ext is e for e in self._exts):
            raise ValueError("이미 붙은 확장")
        self._exts.append(ext)
        for k in handlers:
            self._by_kind.setdefault(k, []).append(ext)

    def handle_frame(self, fr) -> bool:
        """fr 를 확장이 먹었으면 True. 먹지 않았으면 서비스의 처리기가 이어서 처리한다."""
        exts = self._by_kind.get(fr.kind)
        if not exts:
            return False
        consumed = False
        for ext in exts:
            try:
                taken = bool(ext.frame_handlers[fr.kind](fr))
            except Exception as e:  # noqa: BLE001  (확장 하나의 오류가 서비스 루프를 멈추지 않는다)
                self.on_error(ext, fr.kind, e)
                taken = True
            if taken and fr.kind not in NEVER_CONSUMED:
                consumed = True
                break
        return consumed

    def status(self) -> dict:
        out: dict = {}
        for ext in self._exts:
            fn = getattr(ext, "status", None)
            if fn is None:
                continue
            try:
                out.update(fn() or {})
            except Exception as e:  # noqa: BLE001
                self._report_once(ext, "status", e)
        return out

    def tick(self) -> None:
        for ext in self._exts:
            fn = getattr(ext, "tick", None)
            if fn is None:
                continue
            try:
                fn()
            except Exception as e:  # noqa: BLE001
                self._report_once(ext, "tick", e)

    def close(self) -> None:
        for ext in self._exts:
            fn = getattr(ext, "close", None)
            if fn is None:
                continue
            try:
                fn()
            except Exception as e:  # noqa: BLE001
                self.on_error(ext, "close", e)

    def _report_once(self, ext, where: str, exc: Exception) -> None:
        key = (id(ext), where)
        if key not in self._reported:
            self._reported.add(key)
            self.on_error(ext, where, exc)
