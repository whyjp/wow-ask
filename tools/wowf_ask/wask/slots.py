"""WowAsk LoD 슬롯 풀 (docs/11 1·4절). 표준 라이브러리만.

    python -X utf8 -m wask.slots init                   # dev/WowAskSlots/WowAskSlot001..256 생성 (멱등, tools/wowf_ask 폴더에서. 설치 환경은 wask install)
    python -X utf8 -m wask.slots init --variant dev     # dev/WowAskDevSlots/WowAskDevSlot001..256
    python -X utf8 -m wask.slots reset   # Data.lua 전부 status="empty"
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

import wask.wask_paths as wask_paths

N_SLOTS = 256  # 계약 18.1: RPC 모드가 질의당 슬롯을 더 쓴다
WINDOW = 12
INTERFACE = 16001
REPO = wask_paths.DEV_REPO
DEFAULT_ROOT = wask_paths.Paths.dev(variant="prod").slots_root   # 개발 체크아웃의 정식 슬롯 폴더 dev/WowAskSlots. dev 변형은 default_root("dev")(설치 환경 배치는 Paths.slots_root)


def default_root(variant: str = "prod") -> Path:
    """개발 체크아웃에서 변형의 슬롯 폴더: 정식 `dev/WowAskSlots`, dev `dev/WowAskDevSlots`. 폴더와 슬롯 이름 접두가 같은 변형이다."""
    return wask_paths.Paths.dev(variant=variant).slots_root


# 레코드 키 출력 순서 (계약 4절)
_KEYS = ("status", "qid", "intent", "cid", "kind", "maps", "more", "again", "lines", "refs", "want", "calls", "answers", "total_ms", "tiers_pending",
         "src", "conf", "cached", "t", "ms", "err")
# refs 항목 키 순서 (계약 13.2)
_REF_KEYS = ("k", "id", "api", "args", "n", "tier", "lines", "refs", "conf", "ms",
             "lv", "min", "ic", "rk", "map", "x", "y", "zone", "ko", "loc", "nk", "cl", "lx", "sub", "dg", "dk")
DATA_MAX_BYTES = 24 * 1024  # 계약 16.1: Data.lua 전체 상한
# 변형(docs/36c 14.2): 슬롯 폴더 <전역>SlotNNN, Data.lua 의 전역 표 <전역>SlotData, TOC 아이콘은 그 변형의 애드온 폴더.
# 애드온 Core.lua 의 A.GLOBAL·A.SLOT_PREFIX·A.SLOT_DATA 와 같아야 한다(tools/test_addon_deploy.py 가 대조한다).
VARIANTS = {"prod": {"global": "WowAsk", "addon": "WowAsk", "label": ""},
            "dev": {"global": "WowAskDev", "addon": "WowAsk-dev", "label": " (dev)"}}


class SlotError(OSError):
    pass


_EXTRA = None   # 끝난 레코드에 덧붙일 값을 만드는 함수 하나(store, record) -> record. 연결 계층이 등록한다(구독 사용량, docs/36h 5절)


def set_extra(fn) -> None:
    """write_window 가 서비스의 decorate 뒤에 부르는 함수를 등록한다(None 이면 해제). 하나만 둔다(나중에 등록한 것이 이긴다)."""
    global _EXTRA
    _EXTRA = fn


def slot_key(n: int) -> str:
    if not isinstance(n, int) or isinstance(n, bool) or not 1 <= n <= N_SLOTS:
        raise ValueError(f"slot out of range: {n!r}")
    return f"{n:03d}"


def slot_name(n: int, variant: str = "prod") -> str:
    return f"{VARIANTS[variant]['global']}Slot{slot_key(n)}"


def lua_str(s) -> str:
    """Lua 문자열 리터럴. 바이트 단위: `\\`, `"`, `\\n`은 기호 이스케이프, 그 밖의 제어문자는 3자리 `\\ddd`.
    비ASCII(UTF-8 바이트)는 그대로 둔다."""
    b = s.encode("utf-8") if isinstance(s, str) else bytes(s)
    out = bytearray(b'"')
    for c in b:
        if c == 0x5C:
            out += b"\\\\"
        elif c == 0x22:
            out += b'\\"'
        elif c == 0x0A:
            out += b"\\n"
        elif c < 0x20 or c == 0x7F:
            out += b"\\%03d" % c
        else:
            out.append(c)
    out += b'"'
    return out.decode("utf-8", errors="replace")  # 입력이 str이면 항상 유효한 UTF-8


def _lua_val(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        return repr(round(v, 3))
    if isinstance(v, (list, tuple)):
        return "{ " + ", ".join(_lua_val(x) for x in v) + " }" if v else "{}"
    if isinstance(v, dict):  # 식별자 키만 (refs 항목 등)
        keys = [k for k in _REF_KEYS if k in v] + sorted(k for k in v if k not in _REF_KEYS)
        parts = [f"{k} = {_lua_val(v[k])}" for k in keys
                 if isinstance(k, str) and k.isidentifier() and v[k] is not None]
        return "{ " + ", ".join(parts) + " }" if parts else "{}"
    if v is None:
        return "nil"
    return lua_str(str(v))


def render_data(n: int, record: dict | None = None, variant: str = "prod") -> str:
    key = slot_key(n)
    rec = record or {"status": "empty"}
    g = VARIANTS[variant]["global"] + "SlotData"
    head = f"{g} = {g} or {{}}\n"
    if set(rec) == {"status"}:
        return head + f'{g}["{key}"] = {{ status = {lua_str(rec["status"])} }}\n'
    keys = [k for k in _KEYS if k in rec and rec[k] is not None] + \
        sorted(k for k in rec if k not in _KEYS and rec[k] is not None and str(k).isidentifier())
    body = "".join(f"  {k} = {_lua_val(rec[k])},\n" for k in keys)
    return head + f'{g}["{key}"] = {{\n{body}}}\n'


def fit_record(n: int, record: dict, limit: int = DATA_MAX_BYTES, variant: str = "prod") -> dict:
    """Data.lua 가 limit 바이트를 넘으면 refs 를 뒤에서부터, 그다음 뒤쪽 lines 를 줄인다(16.1)."""
    rec = dict(record)
    size = lambda r: len(render_data(n, r, variant).encode("utf-8"))  # noqa: E731
    if size(rec) <= limit:
        return rec
    if rec.get("answers"):  # 20.2: 앞선 답부터 refs → 줄 순으로 줄인다. 최신 답은 그대로
        ans = [dict(a) for a in rec["answers"]]
        rec["answers"] = ans
        for a in ans[:-1]:
            if size(rec) <= limit:
                return rec
            a.pop("refs", None)
        for a in ans[:-1]:
            lines = list(a.get("lines") or [])
            while len(lines) > 1 and size(rec) > limit:
                lines.pop()
                a["lines"] = lines
        if size(rec) <= limit:
            return rec
    for key in ("factrefs", "facts"):  # 계약 22 진행 레코드: 사실 칩, 사실 줄 순으로 뒤에서부터
        items = list(rec.get(key) or [])
        while items and size(rec) > limit:
            items.pop()
            rec[key] = items
        if not items:
            rec.pop(key, None)
    refs = list(rec.get("refs") or [])
    while refs and size(rec) > limit:
        refs.pop()
        rec["refs"] = refs
    if not refs:
        rec.pop("refs", None)
    lines = list(rec.get("lines") or [])
    while len(lines) > 1 and size(rec) > limit:
        lines.pop()
        rec["lines"] = lines
    return rec


def render_toc(n: int, variant: str = "prod") -> str:
    """슬롯 TOC. 폴더 이름(WowAskSlotNNN)과 프로토콜은 그대로 두고, 애드온 목록에 보이는 이름·설명·아이콘만 읽기 좋게 한다.
    Group/Category 는 목록 그룹화를 지원하는 클라이언트용이며, 지원하지 않으면 무시된다([미검증])."""
    num = slot_key(n)
    v = VARIANTS[variant]
    lb = v["label"]
    return (f"## Interface: {INTERFACE}\n"
            f"## Title: Wask Slot {num}{lb}\n"
            f"## Title-koKR: 와스크 슬롯 {num}{lb}\n"
            f"## Notes: Data slot Wask uses to deliver answers. Do not disable.\n"
            f"## Notes-koKR: 와스크가 답을 전달하는 데이터 슬롯입니다. 끄지 마세요.\n"
            f"## IconTexture: Interface\\AddOns\\{v['addon']}\\Media\\wask-icon\n"
            f"## Group: 와스크{lb}\n"
            f"## Category: 와스크{lb}\n"
            f"## LoadOnDemand: 1\nData.lua\n")


def _write_atomic(path: Path, text: str, retries: int = 50, delay: float = 0.01) -> None:
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:  # UTF-8, BOM 없음
        f.write(text)
    for i in range(retries):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:  # 클라이언트가 LoadAddOn 중 파일을 잠깐 쥔 경우
            if i == retries - 1:
                try:
                    os.remove(tmp)
                except OSError:
                    pass
                raise
            time.sleep(delay)


def _write_if_changed(path: Path, text: str) -> bool:
    try:
        if path.read_text(encoding="utf-8") == text:
            return False
    except OSError:
        pass
    _write_atomic(path, text)
    return True


class SlotStore:
    def __init__(self, root: Path | str | None = None, n_slots: int = N_SLOTS, variant: str = "prod"):
        if variant not in VARIANTS:
            raise ValueError(f"unknown variant: {variant!r}")
        self.root = Path(root) if root is not None else default_root(variant)    # 폴더와 이름 접두가 항상 같은 변형이다
        self.n = n_slots
        self.variant = variant   # 정식(prod) | dev, docs/36c 14.2
        self.decorate = None   # write_window 가 쓰기 직전에 적용하는 함수(record -> record). 없으면 그대로

    def dir(self, n: int) -> Path:
        return self.root / slot_name(n, self.variant)

    def init(self) -> int:
        """슬롯 폴더·TOC·Data.lua 를 만든다. 멱등: TOC는 내용이 다를 때만, Data.lua는 없을 때만 쓴다. 쓴 파일 수 반환."""
        changed = 0
        for n in range(1, self.n + 1):
            d = self.dir(n)
            d.mkdir(parents=True, exist_ok=True)
            changed += _write_if_changed(d / f"{slot_name(n, self.variant)}.toc", render_toc(n, self.variant))
            if not (d / "Data.lua").exists():
                _write_atomic(d / "Data.lua", render_data(n, variant=self.variant))
                changed += 1
        return changed

    def reset(self) -> int:
        """Data.lua만 status="empty"로. 폴더가 없는 슬롯은 건너뛴다(폴더 생성은 init만). 바뀐 파일 수 반환."""
        changed = 0
        for n in range(1, self.n + 1):
            d = self.dir(n)
            if d.is_dir():
                changed += _write_if_changed(d / "Data.lua", render_data(n, variant=self.variant))
        return changed

    def write(self, n: int, record: dict) -> Path:
        d = self.dir(n)
        if not d.is_dir():  # 실행 중 새 폴더는 클라이언트가 모른다. 만들지 않는다
            raise SlotError(f"slot folder missing: {slot_name(n, self.variant)}")
        p = d / "Data.lua"
        _write_atomic(p, render_data(n, fit_record(n, record, variant=self.variant), self.variant))
        return p

    def window(self, start: int, count: int = WINDOW) -> list[int]:
        slot_key(start)
        return list(range(start, min(start + count - 1, self.n) + 1))

    def write_window(self, start: int, count: int, record: dict) -> tuple[list[int], list[str]]:
        """start..min(start+count-1, n_slots)에 같은 레코드. (쓴 슬롯, 오류) 반환. 한 슬롯 실패해도 나머지는 계속.
        decorate(record)->record 가 있으면 쓰기 직전에 한 번 적용한다(서비스가 끝난 레코드에 덧붙일 값이 있을 때)."""
        if self.decorate is not None:
            record = self.decorate(record)
        if _EXTRA is not None:
            try:
                record = _EXTRA(self, record)
            except Exception:       # 덧붙이는 값의 오류가 답 쓰기를 막지 않는다
                pass
        ok, errs = [], []
        for n in self.window(start, count):
            try:
                self.write(n, record)
                ok.append(n)
            except OSError as e:
                errs.append(f"{slot_name(n, self.variant)}: {e}")
        return ok, errs


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="WowAsk 슬롯 풀")
    ap.add_argument("cmd", choices=["init", "reset"])
    ap.add_argument("--root", default=None, help="슬롯 폴더. 기본은 변형의 폴더(정식 dev/WowAskSlots, dev dev/WowAskDevSlots)")
    ap.add_argument("--variant", choices=sorted(VARIANTS), default="prod", help="슬롯 이름의 변형(정식 WowAskSlot, dev WowAskDevSlot)")
    a = ap.parse_args(argv)
    s = SlotStore(a.root, variant=a.variant)
    n = s.init() if a.cmd == "init" else s.reset()
    print(f"[slots] {a.cmd}: {n}개 파일 변경 ({s.root})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
