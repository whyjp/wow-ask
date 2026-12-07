"""서비스 상태 파일(발견 계약, docs/36c 14.8). 표준 라이브러리 + `single_instance` 만.

대시보드 포트는 실행마다 바뀌므로(`ports`) FE(대시보드·창·트레이·`wask doctor`·`wask.report`)는 이 파일로 지금 떠 있는 서비스의 주소를 안다.
`<쓰기 루트>/service.json`(개발 체크아웃은 `data/ask/service.json`, 단일 실행 락 파일 옆)에 서비스가 시작할 때 원자적으로(임시 파일 후 교체) 쓰고
정상 종료할 때 지운다. 강제 종료로 남은 낡은 파일은 락으로 무효 판정한다: 락을 쥔 서비스가 있고 파일의 `started` 가 락 정보의 `started` 와
같을 때만 유효하다(pid 를 묻지 않는다). 락을 쥔 서비스가 없거나 다른 실행의 파일이면 `read` 는 None 이다.

스키마 1: schema, service, variant, pid, started, version, port(대시보드를 끄면 None), url(같음).
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import wask.single_instance as single_instance

SCHEMA = 1
FILE_NAME = "service.json"


def info_path(paths) -> Path:
    """상태 파일 위치: 락 파일 옆(`Paths.lock` 과 같은 폴더)."""
    return Path(paths.lock).with_name(FILE_NAME)


def url_for(port: "int | None", host: str = "127.0.0.1") -> "str | None":
    return None if not port else f"http://{host}:{port}/"


def write(paths, *, started: float, port: "int | None", version: str, pid: "int | None" = None) -> Path:
    """상태 파일을 원자적으로 쓴다. `started` 는 락 정보의 `started`(`InstanceLock.started`)여야 읽는 쪽이 유효로 본다."""
    path = info_path(paths)
    body = {"schema": SCHEMA, "service": paths.service_name, "variant": paths.variant, "pid": pid if pid is not None else os.getpid(),
            "started": started, "version": version, "port": port or None, "url": url_for(port)}
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{FILE_NAME}.{os.getpid()}.tmp")
    try:
        tmp.write_text(json.dumps(body, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        os.replace(tmp, path)
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass
    return path


def remove(paths, started: "float | None" = None) -> None:
    """상태 파일을 지운다. started 를 주면 그 실행이 쓴 파일일 때만(다른 서비스의 파일을 지우지 않는다)."""
    path = info_path(paths)
    try:
        if started is not None:
            cur = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(cur, dict) or cur.get("started") != started:
                return
        path.unlink()
    except (OSError, ValueError, RecursionError, OverflowError):
        pass


def read(paths) -> "dict | None":
    """지금 떠 있는 서비스의 상태. 서비스가 없거나, 아직 쓰기 전이거나, 낡은 파일이면 None."""
    held = single_instance.held_by(paths.lock)
    if held is None:
        return None
    try:
        d = json.loads(info_path(paths).read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError, OverflowError):      # 깊이 중첩된 JSON 은 RecursionError 다
        return None
    if not isinstance(d, dict) or d.get("schema") != SCHEMA or d.get("started") != held.get("started"):
        return None
    return d
