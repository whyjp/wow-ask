"""창 크기·위치 저장과 복원(`window.json`, docs/36c 10절 "창 크기·위치"). 표준 라이브러리만(`ctypes` 는 함수 안에서 불러온다).

`pywebview` 에는 창 상태를 기억하는 기능이 없다 `[인용 PK 4.2]`. 창을 닫을 때(`events.closing`) `x`, `y`, `width`, `height` 를 읽어 저장하고
다음에 열 때 `create_window` 인자로 준다. 읽은 값은 그대로 믿지 않는다: 최소화된 창은 좌표가 -32000 이고, 모니터를 빼거나 해상도를 바꾸면
저장한 좌표가 화면 밖일 수 있다. 화면 밖이면 좌표를 버려 OS 가 놓게 하고 크기는 화면 안으로 줄인다.

저장 형식(스키마 1): `{"schema": 1, "x": int, "y": int, "width": int, "height": int}`. 최대화 여부는 저장하지 않는다(`pywebview` 에 읽는 방법이 없다).
"""
from __future__ import annotations

import json
import os
from pathlib import Path

SCHEMA = 1
DEFAULT_SIZE = (1180, 820)       # 저장한 값이 없을 때의 창 크기(대시보드 데스크톱 배치 기준)
MIN_SIZE = (640, 480)            # 이보다 작은 저장값은 쓰지 않는다
MIN_VISIBLE = (120, 60)          # 창의 이만큼은 화면 안에 있어야 한다(제목 줄을 잡을 수 있게)
MINIMIZED_BELOW = -30000         # 최소화된 창의 좌표는 -32000 근처다
MAX_ABS = 1_000_000              # 좌표·크기의 절댓값 상한(이보다 크거나 NaN·무한대면 값 오류로 보고 쓰지 않는다)
MAX_FILE_BYTES = 64 * 1024       # window.json 은 이보다 클 리 없다(더 크면 읽지 않고 기본 크기)

Bounds = "tuple[int, int, int, int]"      # (x, y, 너비, 높이): 모든 모니터를 합친 가상 화면


def virtual_screen() -> "tuple | None":
    """모든 모니터를 합친 화면 영역 (x, y, 너비, 높이). Windows 가 아니거나 읽지 못하면 None(보정을 건너뛴다)."""
    try:
        import ctypes
        u = ctypes.windll.user32
        x, y, w, h = (int(u.GetSystemMetrics(i)) for i in (76, 77, 78, 79))   # SM_X/Y/CX/CYVIRTUALSCREEN
    except (ImportError, AttributeError, OSError, ValueError):
        return None
    return (x, y, w, h) if w > 0 and h > 0 else None


def _int(v) -> "int | None":
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    try:
        if abs(v) > MAX_ABS:                 # inf, 1e999, 아주 큰 정수
            return None
        return int(v)                        # NaN 은 비교가 거짓이라 여기서 ValueError 가 난다
    except (ValueError, OverflowError):
        return None


def sanitize(raw, bounds: "tuple | None") -> "dict | None":
    """저장된(또는 읽은) 값을 창 인자로 쓸 수 있게 고친다. 크기를 알 수 없으면 None.
    - 너비·높이는 최소 크기 이상, 화면(`bounds`)이 있으면 그 크기 이하.
    - 좌표는 둘 다 정수이고 창이 화면과 `MIN_VISIBLE` 이상 겹칠 때만 남긴다(아니면 `x`, `y` 를 뺀다)."""
    if not isinstance(raw, dict):
        return None
    w, h = _int(raw.get("width")), _int(raw.get("height"))
    if w is None or h is None:
        return None
    w, h = max(w, MIN_SIZE[0]), max(h, MIN_SIZE[1])
    if bounds is not None:
        w, h = min(w, bounds[2]), min(h, bounds[3])
    out = {"width": w, "height": h}
    x, y = _int(raw.get("x")), _int(raw.get("y"))
    if x is None or y is None or x <= MINIMIZED_BELOW or y <= MINIMIZED_BELOW:
        return out
    if bounds is not None:
        bx, by, bw, bh = bounds
        overlap_w = min(x + w, bx + bw) - max(x, bx)
        overlap_h = min(y + h, by + bh) - max(y, by)
        if overlap_w < MIN_VISIBLE[0] or overlap_h < MIN_VISIBLE[1]:
            return out
    out["x"], out["y"] = x, y
    return out


def load(path: Path, bounds: "tuple | None" = None) -> "dict | None":
    """`window.json` 에서 창 인자(`width`, `height`[, `x`, `y`]). 파일이 없거나 깨졌으면 None."""
    try:
        with open(path, "rb") as fh:
            raw = fh.read(MAX_FILE_BYTES + 1)
        if len(raw) > MAX_FILE_BYTES:
            return None
        d = json.loads(raw.decode("utf-8"))
    except (OSError, ValueError, RecursionError):      # 형식 오류, 깊은 중첩, 값 오류(NaN 은 읽히지만 sanitize 가 버린다)
        return None
    if isinstance(d, dict) and d.get("schema") not in (None, SCHEMA):
        return None
    return sanitize(d, bounds)


def save(path: Path, geom: dict) -> bool:
    """창 상태를 임시 파일 후 교체로 쓴다. 성공 여부를 돌려준다(실패해도 닫는 흐름을 막지 않는다)."""
    path = Path(path)
    vals = {k: _int(geom.get(k)) for k in ("x", "y", "width", "height")}
    if vals["width"] is None or vals["height"] is None:      # 크기를 못 쓰면 저장하지 않는다(NaN, 무한대, 범위 밖)
        return False
    body = {"schema": SCHEMA, **{k: v for k, v in vals.items() if v is not None}}
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(body, indent=1) + "\n", encoding="utf-8")
        os.replace(tmp, path)
        return True
    except OSError:
        return False
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass


def read_window(window) -> "dict | None":
    """`pywebview` 창에서 현재 위치와 크기를 읽는다. 읽지 못하거나, 최소화된 값(좌표 -32000)이거나, 너무 작으면 None(저장하지 않는다)."""
    try:
        g = {"x": window.x, "y": window.y, "width": window.width, "height": window.height}
    except Exception:   # noqa: BLE001  (창이 이미 닫히는 중이면 속성 접근이 예외일 수 있다)
        return None
    vals = {k: _int(v) for k, v in g.items()}
    if any(v is None for v in vals.values()):
        return None
    if vals["x"] <= MINIMIZED_BELOW or vals["y"] <= MINIMIZED_BELOW:
        return None
    if vals["width"] < MIN_SIZE[0] or vals["height"] < MIN_SIZE[1]:
        return None
    return vals
