"""vault(docs/36e 3.3): DPAPI 사용자 범위로 암호화한 파일. DPAPI 를 쓸 수 없으면 `VaultUnavailable`(상태 policy_blocked)이고 평문으로 내려가지 않는다.

- 위치는 호출하는 쪽이 정한다(`paths.shell_dir / "vault"`: 설치 환경 `%LOCALAPPDATA%\\wask\\vault`, 개발 체크아웃은 `data/ask/vault`).
- 파일 이름은 키의 SHA-256 앞 16자 `.bin`. 내용은 JSON 레코드를 DPAPI 로 암호화한 바이트다. 임시 파일에 쓰고 `os.replace` 로 바꾼다.
- `protect`·`unprotect` 는 시험이 바꿀 수 있지만 운영 기본은 DPAPI 뿐이다(평문 함수가 기본값이 되는 길은 없다).
- 레코드 값(토큰)을 로그·예외 문구에 넣지 않는다.
"""
from __future__ import annotations

import ctypes
import hashlib
import json
import os
import sys
from pathlib import Path


class VaultUnavailable(RuntimeError):
    """DPAPI 를 쓸 수 없다(Windows 가 아니거나 호출 실패)."""


class _Blob(ctypes.Structure):
    _fields_ = [("cbData", ctypes.c_uint32), ("pbData", ctypes.POINTER(ctypes.c_char))]


_ENTROPY = b"wask-vault-v1"


def _dpapi(data: bytes, encrypt: bool) -> bytes:
    if sys.platform != "win32":
        raise VaultUnavailable("dpapi")
    crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32
    src = ctypes.create_string_buffer(data, len(data))
    ent = ctypes.create_string_buffer(_ENTROPY, len(_ENTROPY))
    blob_in = _Blob(len(data), ctypes.cast(src, ctypes.POINTER(ctypes.c_char)))
    blob_ent = _Blob(len(_ENTROPY), ctypes.cast(ent, ctypes.POINTER(ctypes.c_char)))
    blob_out = _Blob()
    fn = crypt32.CryptProtectData if encrypt else crypt32.CryptUnprotectData
    ok = fn(ctypes.byref(blob_in), None, ctypes.byref(blob_ent), None, None, 0x1, ctypes.byref(blob_out))   # CRYPTPROTECT_UI_FORBIDDEN
    if not ok:
        raise VaultUnavailable("dpapi call failed")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        kernel32.LocalFree(blob_out.pbData)


def dpapi_protect(data: bytes) -> bytes:
    return _dpapi(data, True)


def dpapi_unprotect(data: bytes) -> bytes:
    return _dpapi(data, False)


def available() -> bool:
    try:
        return dpapi_unprotect(dpapi_protect(b"x")) == b"x"
    except Exception:
        return False


class Vault:
    def __init__(self, root, *, protect=dpapi_protect, unprotect=dpapi_unprotect):
        self.root = Path(root)
        self.protect, self.unprotect = protect, unprotect

    def path(self, key: str) -> Path:
        return self.root / (hashlib.sha256(key.encode("utf-8")).hexdigest()[:16] + ".bin")

    def lock_path(self, key: str) -> Path:
        return self.path(key).with_suffix(".lock")

    def read(self, key: str) -> dict | None:
        """레코드. 파일이 없으면 None. 복호화·해석에 실패하면 VaultUnavailable(평문으로 읽지 않는다)."""
        p = self.path(key)
        try:
            raw = p.read_bytes()
        except FileNotFoundError:
            return None
        except OSError as e:
            raise VaultUnavailable(type(e).__name__) from None
        try:
            doc = json.loads(self.unprotect(raw).decode("utf-8"))
        except VaultUnavailable:
            raise
        except Exception:
            raise VaultUnavailable("decode") from None
        return doc if isinstance(doc, dict) else None

    def write(self, key: str, record: dict) -> None:
        data = self.protect(json.dumps(record, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        self.root.mkdir(parents=True, exist_ok=True)
        p = self.path(key)
        tmp = p.with_name(p.name + f".{os.getpid()}.tmp")
        with open(tmp, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, p)

    def delete(self, key: str) -> bool:
        try:
            self.path(key).unlink()
            return True
        except FileNotFoundError:
            return False
