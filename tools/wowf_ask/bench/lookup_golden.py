"""조회 정답 세트 러너(결정적, 모델 호출 없음, 네트워크 없음).

    python -X utf8 tools/wowf_ask/bench/lookup_golden.py [--db local.sqlite] [--only ID,...] [-v]

`lookup_golden.json` 의 항목마다 wowlocal 도구(local_mcp.LocalServer)를 프로세스 안에서 부르고, 결과가 기대와 맞는지 본다.
항목: {id, trap, tool, args, server:{faction,race,class,level}, expect:[검사...], error?}.
- server 는 평가가 서버에 넘기는 인자(--faction/--race/--class/--level)와 같다.
- error: true 이면 도구가 ToolError 를 내야 하고(error_contains 가 있으면 그 문구 포함), 그 외 항목은 정상 결과여야 한다.
- 검사(expect)는 [연산, 경로, 값?] 목록이고 경로는 `a.b[].c`(리스트 펼침), `a[0].b`(인덱스) 문법이다.
  eq(첫 값 같음) · has(값 중 하나가 같음) · hasall(리스트의 모든 값 있음) · absent(값이 하나도 같지 않음) · exists · nokey ·
  ge/le(첫 값 숫자 비교, 리스트면 길이) · len_eq · contains(문자열 포함) · sorted(값이 오름차순) · first_has(첫 값이 목록 안에 있음)
- 실패 메시지에 항목 id, 함정(trap), 검사, 실제 값을 담아 DB 재빌드로 깨졌을 때 원인을 바로 볼 수 있게 한다.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ASK = HERE.parent
sys.path.insert(0, str(ASK))
sys.path.insert(0, str(HERE))

import wask.local_mcp as LM  # noqa: E402

GOLDEN = HERE / "lookup_golden.json"
_STEP = re.compile(r"([^.\[\]]+)|\[(\d*)\]")
MISSING = object()


def default_db() -> Path:
    import eval_common as C
    return C.default_db()


def load_golden(path: Path = GOLDEN) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))["items"]


def values(obj, path: str) -> list:
    """경로가 가리키는 값들(리스트 펼침 `[]`, 인덱스 `[n]`). 없으면 빈 리스트."""
    cur = [obj]
    for m in _STEP.finditer(path):
        key, idx = m.group(1), m.group(2)
        nxt = []
        for c in cur:
            if key is not None:
                if isinstance(c, dict) and key in c:
                    nxt.append(c[key])
            elif idx == "":
                if isinstance(c, list):
                    nxt.extend(c)
            elif isinstance(c, list) and int(idx) < len(c):
                nxt.append(c[int(idx)])
        cur = nxt
    return cur


def _num(v):
    return len(v) if isinstance(v, (list, dict, str)) else v


def check(body: dict, chk: list) -> str | None:
    """검사 하나를 평가해 실패 사유(문자열) 또는 None."""
    op, path = chk[0], chk[1]
    want = chk[2] if len(chk) > 2 else None
    vals = values(body, path)
    got = vals[:6] if len(vals) > 6 else vals
    if op == "eq":
        ok = bool(vals) and vals[0] == want
    elif op == "has":
        ok = want in vals
    elif op == "hasall":
        ok = all(w in vals for w in want)
    elif op == "absent":
        ok = want not in vals
    elif op == "exists":
        ok = bool(vals)
    elif op == "nokey":
        ok = not vals
    elif op in ("ge", "le"):
        ok = bool(vals) and isinstance(_num(vals[0]), (int, float)) and (_num(vals[0]) >= want if op == "ge" else _num(vals[0]) <= want)
    elif op == "len_eq":
        ok = len(vals) == want
    elif op == "contains":
        ok = any(isinstance(v, str) and want in v for v in vals)
    elif op == "sorted":
        ok = vals == sorted(vals)
    elif op == "first_has":
        ok = bool(vals) and vals[0] in want
    else:
        return f"알 수 없는 연산 {op}"
    return None if ok else f"[{op} {path} {want!r}] 실제 값: {got!r}"


def run_item(item: dict, db: Path) -> list[str]:
    """항목 하나를 실행해 실패 사유 목록을 돌려준다(통과면 빈 목록)."""
    srv = item.get("server") or {}
    s = LM.LocalServer(db, faction=srv.get("faction"), race=srv.get("race"), klass=srv.get("class"), level=srv.get("level"))
    args = dict(item.get("args") or {})
    head = f"{item['id']} ({item.get('trap', '')})"
    try:
        s._begin(args)
        body = json.loads(getattr(s, item["tool"])(args))
    except LM.ToolError as e:
        if item.get("error"):
            need = item.get("error_contains")
            return [] if not need or need in str(e) else [f"{head}: 오류 문구에 {need!r} 없음: {e}"]
        return [f"{head}: 도구가 오류를 냈다(기대 아님): {e}"]
    if item.get("error"):
        return [f"{head}: 오류가 나야 하는데 정상 결과가 왔다"]
    return [f"{head}: {r}" for r in (check(body, c) for c in item.get("expect") or []) if r]


def run_all(db: Path, only: set | None = None) -> tuple[int, list[str]]:
    items = [i for i in load_golden() if not only or i["id"] in only]
    fails: list[str] = []
    for it in items:
        fails += run_item(it, db)
    return len(items), fails


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--db", type=Path, default=None)
    ap.add_argument("--only", default="")
    ap.add_argument("-v", action="store_true")
    a = ap.parse_args(argv)
    db = a.db or default_db()
    n, fails = run_all(db, set(filter(None, a.only.split(","))) or None)
    for f in fails:
        print("FAIL", f)
    print(f"{n - len({f.split(' ')[0] for f in fails})}/{n} 통과 (DB {db})")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
