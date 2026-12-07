"""Lua 리터럴 파서가 돌려준 값을 읽는 작은 도우미(원천별 변환기가 함께 쓴다)."""
from __future__ import annotations


def at(row, idx: int):
    """1부터 세는 위치 값. 뒤쪽 nil 이 생략된 행도 안전하게."""
    if isinstance(row, list) and 1 <= idx <= len(row):
        return row[idx - 1]
    if isinstance(row, dict):   # nil 구멍 때문에 키가 섞인 행(드묾)
        if str(idx) in row:
            return row[str(idx)]
        arr = row.get("$array") or []
        return arr[idx - 1] if 1 <= idx <= len(arr) else None
    return None


def plain_int(v):
    """bool 이 아닌 int 만."""
    return v if isinstance(v, int) and not isinstance(v, bool) else None


def plain_num(v):
    """bool 이 아닌 int·float 만."""
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None
