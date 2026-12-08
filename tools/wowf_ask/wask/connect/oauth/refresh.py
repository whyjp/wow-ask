"""갱신 coordinator(docs/36e 3.4, 36b 10.2): 만료 5분 전 갱신, 프로세스 안 단일 실행, 잠금 파일 직렬화, 잠금 뒤 다시 읽기, invalid_grant 는 expired.

- `Coordinator(vault, key, exchange, clock)`. `exchange(record) -> dict`(새 토큰 응답: access_token, refresh_token?, expires_in, scope?, id_token?)는
  어댑터별 갱신 요청이다. 거부는 `GrantError(code)`(갱신 토큰을 다시 쓸 수 없다), 일시 실패는 그 밖의 예외.
- `fresh()`: 만료까지 `SKEW_S`(5분) 넘게 남았으면 그대로, 아니면 갱신. `force(stale_access)`: 401 뒤. 잠금 뒤 다시 읽은 레코드의 access 가 이미
  바뀌었으면(다른 실행이 갱신) 그것을 쓴다(CAS).
- 갱신 토큰은 돌려받을 때마다 바뀐다(rotating): **새 레코드를 vault 에 쓴 뒤에** 돌려준다. 거부면 토큰을 지우고 상태를 `expired` 로 쓴다(되풀이하지 않는다).
- 잠금 파일: `msvcrt.locking`(Windows) 또는 `fcntl.flock`. `LOCK_TIMEOUT_S` 안에 못 얻으면 `LockTimeout`.
"""
from __future__ import annotations

import os
import threading
import time

SKEW_S = 300.0
LOCK_TIMEOUT_S = 30.0
EXPIRED = "expired"
TOKEN_FIELDS = ("access_token", "refresh_token", "id_token")


class GrantError(Exception):
    """갱신 토큰을 다시 쓸 수 없다(invalid_grant 등). code 는 OAuth 오류 코드."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class Expired(Exception):
    """레코드가 expired 상태다(다시 로그인)."""


class NoRecord(Exception):
    pass


class LockTimeout(Exception):
    pass


class FileLock:
    def __init__(self, path, timeout_s: float = LOCK_TIMEOUT_S):
        self.path, self.timeout_s, self.fd = path, timeout_s, None

    def __enter__(self):
        os.makedirs(os.path.dirname(str(self.path)) or ".", exist_ok=True)
        self.fd = os.open(str(self.path), os.O_RDWR | os.O_CREAT, 0o600)
        t0 = time.monotonic()
        while True:
            try:
                if os.name == "nt":
                    import msvcrt
                    os.lseek(self.fd, 0, 0)
                    msvcrt.locking(self.fd, msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return self
            except OSError:
                if time.monotonic() - t0 > self.timeout_s:
                    os.close(self.fd)
                    self.fd = None
                    raise LockTimeout(str(self.timeout_s)) from None
                time.sleep(0.05)

    def __exit__(self, *exc):
        if self.fd is None:
            return False
        try:
            if os.name == "nt":
                import msvcrt
                os.lseek(self.fd, 0, 0)
                msvcrt.locking(self.fd, msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.fd, fcntl.LOCK_UN)
        finally:
            os.close(self.fd)
            self.fd = None
        return False


def apply_tokens(record: dict, tok: dict, now: float) -> dict:
    """토큰 응답을 레코드에 반영한 새 레코드. access·만료·scope·(있으면) 갱신 토큰·id 토큰을 함께 바꾼다."""
    new = dict(record)
    new["access_token"] = str(tok["access_token"])
    if isinstance(tok.get("refresh_token"), str) and tok["refresh_token"]:
        new["refresh_token"] = tok["refresh_token"]
    if isinstance(tok.get("id_token"), str) and tok["id_token"]:
        new["id_token"] = tok["id_token"]
    exp = tok.get("expires_in")
    new["expires_at"] = int(now + (exp if isinstance(exp, (int, float)) and not isinstance(exp, bool) and exp > 0 else 3600))
    if isinstance(tok.get("scope"), str):
        new["scopes"] = sorted(set(tok["scope"].split()))
    new["state"] = "ok"
    new["saved_at"] = int(now)
    return new


class Coordinator:
    def __init__(self, vault, key: str, exchange, clock=time.time, skew_s: float = SKEW_S):
        self.vault, self.key, self.exchange, self.clock, self.skew_s = vault, key, exchange, clock, skew_s
        self._lock = threading.Lock()          # 프로세스 안 단일 실행

    def _load(self) -> dict:
        rec = self.vault.read(self.key)
        if not rec or not rec.get("access_token"):
            if rec and rec.get("state") == EXPIRED:
                raise Expired()
            raise NoRecord()
        if rec.get("state") == EXPIRED:
            raise Expired()
        return rec

    def _due(self, rec: dict) -> bool:
        exp = rec.get("expires_at")
        return not isinstance(exp, (int, float)) or exp - self.clock() <= self.skew_s

    def fresh(self) -> dict:
        rec = self._load()
        if not self._due(rec):
            return rec
        return self._refresh(lambda r: self._due(r))

    def force(self, stale_access: str | None) -> dict:
        """401 뒤: 다시 읽은 레코드의 access 가 실패한 것과 다르면 이미 갱신됐다(그것을 쓴다). 실패한 access 를 모르면(None) 갱신한다."""
        return self._refresh(lambda r: stale_access is None or r.get("access_token") == stale_access)

    def _refresh(self, still_needed) -> dict:
        with self._lock, FileLock(self.vault.lock_path(self.key)):
            rec = self._load()                        # 잠금 뒤 다시 읽기
            if not still_needed(rec):
                return rec
            if not rec.get("refresh_token"):
                self._expire(rec)
                raise Expired()
            try:
                tok = self.exchange(rec)
            except GrantError:
                self._expire(rec)
                raise Expired() from None
            if not isinstance(tok, dict) or not isinstance(tok.get("access_token"), str) or not tok["access_token"]:
                raise RuntimeError("bad token response")
            new = apply_tokens(rec, tok, self.clock())
            self.vault.write(self.key, new)          # 저장을 마친 뒤에 돌려준다(갱신 토큰이 바뀌었다)
            return new

    def _expire(self, rec: dict) -> None:
        new = {k: v for k, v in rec.items() if k not in TOKEN_FIELDS}
        new["state"] = EXPIRED
        self.vault.write(self.key, new)
