"""트레이 아이콘: `pystray` 를 쓰는 곳은 이 모듈 하나다(docs/36c 11.3, 36 의 R24: 유지가 느린 라이브러리라 바꿀 수 있게 가둔다).

`pystray`(LGPL-3.0)와 `Pillow` 는 `Tray.run` 이 처음 쓸 때 **지연 import** 한다: 없어도 `wask` 의 다른 명령과 시험이 돈다. 불러오지 못하면 `TrayUnavailable`
이고 호출한 쪽(`tray_app`)이 트레이 없이 창만 여는 쪽으로 간다. 시험은 `pystray`·`imaging` 인자로 같은 모양의 가짜를 준다(실제 트레이 아이콘을 띄우지 않는다).

이 모듈은 라이브러리에 닿는 부분만 안다: 아이콘 이미지 읽기, 메뉴 항목 번역, 실행 루프(메인 스레드), 풍선 알림, 툴팁. 메뉴의 내용과 동작은 `tray_app` 이 정한다.
서비스 실행 경로와 답 경로가 import 하지 않는다.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from wask.host import DARWIN, host_for

NOTIFY_TITLE_MAX = 63         # Windows 풍선 알림의 제목·본문 길이 한도(NOTIFYICONDATA: szInfoTitle 64, szInfo 256 칸, 끝 NUL 포함)
NOTIFY_TEXT_MAX = 255
FALLBACK_SIZE = 64


class TrayUnavailable(Exception):
    """트레이 아이콘을 쓸 수 없다(라이브러리 없음, 이 OS 에서 지원하지 않음, 시작 실패). 메시지는 로그에 남는다."""


@dataclass
class Item:
    """메뉴 한 항목(라이브러리 독립). `text` 와 `enabled` 는 값이나 호출 가능한 값(메뉴가 만들어질 때마다 읽는다)이다."""
    text: "str | Callable[[], str]" = ""
    action: "Callable[[], None] | None" = None
    default: bool = False                     # 아이콘 클릭이 부르는 항목
    enabled: "bool | Callable[[], bool]" = True
    separator: bool = False


SEPARATOR = Item(separator=True)


def import_pystray():
    """`pystray` 를 불러온다. 없거나 이 환경에서 쓸 수 없으면 `TrayUnavailable`."""
    try:
        import pystray
    except ImportError as ex:
        raise TrayUnavailable(f"pystray 를 불러오지 못했습니다({ex})") from ex
    except Exception as ex:  # (백엔드 초기화 오류 등)
        raise TrayUnavailable(f"pystray 를 시작하지 못했습니다({type(ex).__name__}: {ex})") from ex
    return pystray


def import_imaging():
    """`Pillow` 의 `Image`·`ImageDraw` 를 불러온다. 없으면 `TrayUnavailable`."""
    try:
        from PIL import Image, ImageDraw
    except ImportError as ex:
        raise TrayUnavailable(f"Pillow 를 불러오지 못했습니다({ex})") from ex
    return Image, ImageDraw


def load_image(path: "Path | None", imaging=None):
    """트레이 아이콘 이미지(RGBA). `path`(`.ico`)를 열고, 없거나 못 읽으면 단색 사각형으로 대신한다(아이콘이 없어도 트레이는 뜬다)."""
    Image, ImageDraw = imaging if imaging is not None else import_imaging()
    if path is not None:
        try:
            with Image.open(str(path)) as im:
                return im.convert("RGBA")
        except (OSError, ValueError):
            pass
    img = Image.new("RGBA", (FALLBACK_SIZE, FALLBACK_SIZE), (40, 90, 160, 255))
    ImageDraw.Draw(img).rectangle((16, 16, FALLBACK_SIZE - 17, FALLBACK_SIZE - 17), fill=(240, 240, 240, 255))
    return img


def clip(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _value(v):
    return v() if callable(v) else v


def _bind(it: Item):
    """항목을 라이브러리가 부르는 모양(글자 `f(item)`, 동작 `f(icon, item)`, 사용 가능 `f(item)`)의 함수 셋으로 옮긴다.
    pystray 는 동작 함수의 인자 수를 `__code__.co_argcount` 로 세므로 기본값 인자를 쓰지 않는다."""
    def text(_item):
        return str(_value(it.text))

    def action(_icon, _item):
        if it.action is not None:
            it.action()

    def enabled(_item):
        return bool(_value(it.enabled))

    return text, action, enabled


class Tray:
    """아이콘 하나. `run` 은 메인 스레드에서 불러 `stop` 이 불릴 때까지 돌아오지 않는다."""

    def __init__(self, name: str, title: str, image_path: "Path | None", items: "list[Item]", *, pystray=None, imaging=None):
        self.name, self._title, self.image_path, self.items = name, title, image_path, items
        self._pystray, self._imaging = pystray, imaging
        self._icon = None

    def _menu(self, ps):
        built = []
        for it in self.items:
            if it.separator:
                built.append(ps.Menu.SEPARATOR)
                continue
            text, action, enabled = _bind(it)
            built.append(ps.MenuItem(text, action, default=it.default, enabled=enabled))
        return ps.Menu(*built)

    def run(self, on_ready: "Callable[[Tray], None] | None" = None) -> None:
        """아이콘을 보이고 메시지 루프를 돈다(메인 스레드). `on_ready` 는 아이콘이 보인 뒤 라이브러리가 따로 만든 스레드에서 한 번 불린다."""
        ps = self._pystray if self._pystray is not None else import_pystray()
        image = load_image(self.image_path, self._imaging)
        try:
            icon = ps.Icon(self.name, image, self._title, self._menu(ps))
        except Exception as ex:
            raise TrayUnavailable(f"트레이 아이콘을 만들지 못했습니다({type(ex).__name__}: {ex})") from ex
        self._icon = icon
        darwin = host_for().id == DARWIN

        def setup(ic):
            if not darwin:
                ic.visible = True
            if on_ready is not None:
                on_ready(self)

        try:
            if darwin:
                icon.visible = True        # AppKit 은 설정 스레드가 아닌 메인 스레드에서 아이콘을 보인다.
            icon.run(setup)
        except Exception as ex:
            raise TrayUnavailable(f"트레이 아이콘을 실행하지 못했습니다({type(ex).__name__}: {ex})") from ex
        finally:
            self._icon = None
            if darwin:
                try:
                    icon.visible = False   # pystray 의 소멸자가 다른 스레드에서 아이콘을 숨기지 않게 한다.
                except Exception:   # noqa: BLE001
                    pass

    def _on_icon(self, update):
        icon = self._icon
        if icon is None:
            return

        def apply():
            if self._icon is icon:         # 루프가 끝난 뒤 예약된 갱신은 버린다.
                update(icon)

        if host_for().id == DARWIN and threading.current_thread() is not threading.main_thread():
            from PyObjCTools.AppHelper import callAfter
            callAfter(apply)
        else:
            apply()

    def stop(self) -> None:
        """메시지 루프를 끝낸다(아무 스레드에서나, 이미 끝났으면 아무 일도 없다). 아이콘은 라이브러리가 지운다."""
        def stop_icon(icon):
            if host_for().id == DARWIN:
                icon.visible = False
            icon.stop()

        self._on_icon(stop_icon)

    def notify(self, message: str, title: str = "") -> bool:
        """풍선 알림. 아이콘이 없거나 라이브러리가 못 보이면 False."""
        icon = self._icon
        if icon is None:
            return False
        try:
            icon.notify(clip(message, NOTIFY_TEXT_MAX), clip(title or self._title, NOTIFY_TITLE_MAX))
        except Exception:   # noqa: BLE001
            return False
        return True

    def set_title(self, title: str) -> None:
        self._title = title

        def update(icon):
            try:
                icon.title = clip(self._title, 127)    # 툴팁 길이 한도(szTip 128 칸)
            except Exception:   # noqa: BLE001
                pass

        self._on_icon(update)

    def refresh(self) -> None:
        """동적 항목(글자, 사용 가능 여부)이 바뀐 뒤 메뉴를 다시 만든다."""
        def update(icon):
            try:
                icon.update_menu()
            except Exception:   # noqa: BLE001
                pass

        self._on_icon(update)
