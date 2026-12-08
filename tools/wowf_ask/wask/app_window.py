"""pywebview 창(docs/36c 10절 "창"). `pywebview` 는 이 모듈 안에서 **지연 import** 한다: 없어도 `wask` 의 다른 명령과 시험이 돈다.

창의 약속: 제목은 호출한 쪽이 정하고(정식 `와스크`), `private_mode=False` 와 `storage_path`(쓰기 위치 아래 `webview/`)로 `localStorage` 가 실행 사이에 이어지며
(포트가 같을 때만 이어진다 `[관찰 P4-0]`), 아이콘 `.ico` 는 있을 때만 준다. 크기와 위치는 `window.json` 으로 닫을 때 저장하고 열 때 복원한다.
`window.open` 과 `target=_blank` 는 pywebview 의 기본 동작(기본 브라우저로 열기)에 맡기고 `OPEN_EXTERNAL_LINKS_IN_BROWSER` 는 건드리지 않는다
(`False` 로 두면 대시보드 창 자체가 팝업 주소로 이동한다 `[관찰 P4-0]`). `app.js` 는 고치지 않는다(docs/33 D3).

창을 쓸 수 없으면 `Unavailable` 을 낸다: 호출한 쪽(`app`)이 다음 폴백으로 간다. 창이 뜬 **뒤** 오류로 끝나면 `ShownError` 다(폴백하지 않는다).
"""
from __future__ import annotations

import os
from pathlib import Path

import wask.webview2 as webview2
import wask.window_state as window_state
from wask.host import host_for


class Unavailable(Exception):
    """이 방식으로는 창을 열 수 없다(이유는 메시지). 호출한 쪽이 폴백으로 간다."""


class ShownError(Exception):
    """창이 표시된 뒤에 pywebview 가 오류로 끝났다(이미 사용자 화면에 창이 떴으므로 호출한 쪽은 다른 창으로 폴백하지 않는다)."""


def import_webview():
    """`pywebview` 를 불러온다. 없으면 `Unavailable`. 시험은 가짜 모듈을 `webview` 인자로 직접 준다."""
    try:
        import webview
    except ImportError as ex:
        raise Unavailable(f"pywebview 를 불러오지 못했습니다({ex})") from ex
    return webview


def open_window(url: str, *, title: str, state_file: Path, storage_path: Path, icon: "Path | None" = None,
                webview=None, reg=webview2.read_registry, bounds="auto", host=None) -> None:
    """pywebview 창에 `url` 을 열고 창이 닫힐 때까지 돌아오지 않는다(메인 스레드에서 불러야 한다).
    WebView2 가 없거나(Windows) pywebview 가 없거나 창이 뜨지 못하면 `Unavailable`.

    - `webview` 를 주면(시험) 그 모듈을 쓴다. 안 주면 지연 import 한다. WebView2 확인은 **pywebview 를 부르기 전에** 한다.
      macOS 의 pywebview 는 시스템 WKWebView 를 써서 확인하지 않는다(`Host.needs_webview2`). `host` 는 시험이 OS 를 고르는 자리다.
    - `bounds` 는 화면 영역(`window_state.virtual_screen()`). 기본(`"auto"`)은 읽어 오고 시험은 값이나 None 을 준다."""
    if (host or host_for()).needs_webview2():
        why = webview2.unavailable_reason(reg)
        if why:
            raise Unavailable(why)
    wv = webview if webview is not None else import_webview()
    area = window_state.virtual_screen() if bounds == "auto" else bounds
    geom = window_state.load(state_file, area) or {"width": window_state.DEFAULT_SIZE[0], "height": window_state.DEFAULT_SIZE[1]}
    shown = []
    try:
        window = wv.create_window(title, url, min_size=window_state.MIN_SIZE, **geom)

        def on_shown(*_a):
            shown.append(True)

        def on_closing(*_a):
            # 저장 실패가 창을 닫는 흐름을 막으면 안 된다(예외를 삼키고 None 을 돌려 닫기를 막지 않는다).
            try:
                g = window_state.read_window(window)
                if g:
                    window_state.save(state_file, g)
            except Exception:   # noqa: BLE001
                pass

        window.events.shown += on_shown
        window.events.closing += on_closing
        kw = {"private_mode": False, "storage_path": str(storage_path)}
        if icon is not None and os.path.isfile(icon):
            kw["icon"] = str(icon)
        Path(storage_path).mkdir(parents=True, exist_ok=True)
        wv.start(**kw)
    except Unavailable:
        raise
    except Exception as ex:   # noqa: BLE001  (pythonnet 불러오기 실패, WebViewException 등)
        if shown:                                     # 창이 이미 떴으면 폴백은 같은 대시보드 창을 하나 더 연다
            raise ShownError(f"창을 연 뒤 pywebview 가 오류로 끝났습니다({type(ex).__name__}: {ex})") from ex
        raise Unavailable(f"pywebview 창을 열지 못했습니다({type(ex).__name__}: {ex})") from ex
    if not shown:
        raise Unavailable("pywebview 가 창을 표시하지 않고 끝났습니다")
