"""`openai.siwc` 인증 공급자(docs/36g 2.1·5.2-5, 36e 3.2~3.4): Sign in with ChatGPT 로그인·상태·로그아웃·자격 증명 공급.

흐름(공식 문서 "Registration and sign-in"):
1. 설치별 호스트 id(`urn:uuid:…`)를 `<shell_dir>/siwc_host.json` 에 한 번 만들고 늘 같은 값을 보낸다(로그에 쓰지 않는다).
2. 루프백 리스너(`127.0.0.1`, 경로 `/auth/callback`)를 먼저 띄우고 시스템 브라우저로 승인 주소를 연다. 첫 등록은 `client_id=dynamic_agent_client` 와
   `agent_name_hint`, 재로그인은 저장한 발급 client_id(앱 이름 없음). PKCE S256, state·nonce 는 시도마다 새로.
3. 콜백: state 를 먼저 확인한다(다르면 교환하지 않는다). 첫 등록 콜백에 발급 client_id 가 없거나 진입점 값이면 등록 미완료. 재로그인 콜백의 client_id 가
   보낸 값과 다르면 거부. 발급 client_id 는 **코드 교환 전에** vault 에 저장한다(코드가 만료돼도 다시 등록하지 않는다).
4. 코드 교환(발급 client_id, verifier, 같은 redirect_uri, resource). id 토큰의 발급자·대상·만료·nonce 를 확인하고, 재로그인이면 계정(sub)이 같아야 한다.
   받은 scope 에 플랜 사용 권한(`chatgpt.tokens.use.direct`)이 없으면 로그인은 남기되 추론하지 않는다(상태 expired, 사유 plan_usage_disabled).
5. 저장: DPAPI vault 레코드 하나(발급 client_id, 계정 sub·이메일, 토큰, 만료, scope). 평문 폴백은 없다(DPAPI 실패면 policy_blocked).
- 갱신: 만료 5분 전부터 `oauth.refresh.Coordinator`(발급 client_id, resource, scope 없음). 거부 코드(`REFRESH_DENIED`)는 토큰을 지우고 expired.
- 로그아웃: 폐기 주소에 갱신 토큰을 보낸다(빈 200 이 성공, 5xx·네트워크는 한 번 더). 실패해도 로컬 토큰은 지우고 `revoked: false`.
  발급 client_id·계정 대응은 남긴다(다음 로그인이 같은 등록을 쓴다).
- 모델 목록: `list_models` 가 `GET /v1/models` 본문을 돌려준다(runtime 이 `model_tiers` 로 해석한다).
- HTTP 는 https(시험은 http://127.0.0.1)만 보내고 리다이렉트를 따르지 않는다. 토큰·코드·콜백 쿼리·응답 본문을 로그·예외 문구에 넣지 않는다.
"""
from __future__ import annotations

import base64
import hmac
import http.client
import json
import secrets
import threading
import time
import uuid
from pathlib import Path
from urllib.parse import urlencode, urlsplit

from wask.connect import errors
from wask.connect.errors import ConnectError
from wask.connect.oauth import pkce
from wask.connect.oauth.adapters import SIWC
from wask.connect.oauth.receive import LoopbackReceiver, PortUnavailable
from wask.connect.oauth.refresh import SKEW_S, Coordinator, Expired, GrantError, NoRecord, apply_tokens
from wask.connect.oauth.vault import Vault, VaultUnavailable
from wask.connect.status import BaseAuth, RouteStatus

ROUTE = "openai.siwc"
VAULT_KEY = ROUTE
HOST_FILE = "siwc_host.json"
HTTP_TIMEOUT_S = 20.0
MAX_BODY = 1 << 20
REFRESH_DENIED = frozenset({"invalid_grant", "invalid_refresh_token", "token_expired", "refresh_token_expired",
                            "refresh_token_invalidated", "refresh_token_reused", "invalid_client"})
ACTIVE = ("awaiting_browser", "exchanging")
MESSAGES = {
    "vault_unavailable": "이 PC 에서 토큰 보관소(DPAPI)를 쓸 수 없어 ChatGPT 로그인을 할 수 없습니다.",
    "plan_usage_disabled": "ChatGPT 플랜 사용 권한이 허용되지 않았습니다. 다시 로그인하며 'ChatGPT 플랜 사용'을 허용하세요.",
    "refresh_failed": "ChatGPT 로그인이 만료되었습니다. 다시 로그인하세요.",
}


class HttpError(Exception):
    pass


def _allowed(url: str) -> bool:
    u = urlsplit(url)
    return (u.scheme == "https" and bool(u.hostname)) or (u.scheme == "http" and u.hostname == "127.0.0.1")


def http_call(method: str, url: str, *, form: dict | None = None, headers: dict | None = None, timeout: float = HTTP_TIMEOUT_S) -> tuple:
    """(상태, 본문 바이트). 허용 밖 주소는 보내지 않는다. 리다이렉트는 따르지 않는다(3xx 를 그대로 돌려준다). 연결 실패는 OSError."""
    if not _allowed(url):
        raise HttpError("origin_refused")
    u = urlsplit(url)
    conn = (http.client.HTTPSConnection(u.hostname, u.port or 443, timeout=timeout) if u.scheme == "https"
            else http.client.HTTPConnection(u.hostname, u.port or 80, timeout=timeout))
    body = urlencode(form).encode("ascii") if form is not None else None
    h = {"accept": "application/json", **(headers or {})}
    if body is not None:
        h["content-type"] = "application/x-www-form-urlencoded"
    try:
        conn.request(method, (u.path or "/") + (("?" + u.query) if u.query else ""), body=body, headers=h)
        resp = conn.getresponse()
        return resp.status, resp.read(MAX_BODY)
    finally:
        conn.close()


def _json(raw: bytes):
    try:
        return json.loads(raw.decode("utf-8")) if raw else None
    except (ValueError, UnicodeDecodeError):
        return None


def jwt_claims(tok) -> dict | None:
    """JWT 본문(서명 검증 없음). 모양이 틀리면 None."""
    if not isinstance(tok, str) or tok.count(".") != 2:
        return None
    part = tok.split(".")[1]
    try:
        doc = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    return doc if isinstance(doc, dict) else None


def check_id_token(tok, *, issuer: str, client_id: str, nonce: str, now: float) -> dict | None:
    """발급자·대상·만료·nonce 확인. 통과하면 클레임, 아니면 None. 서명(JWKS)은 보지 않는다 `[미검증: 결정 대기]`."""
    c = jwt_claims(tok)
    if c is None:
        return None
    aud = c.get("aud")
    auds = aud if isinstance(aud, list) else [aud]
    exp = c.get("exp")
    if (c.get("iss") != issuer or client_id not in auds or not isinstance(exp, (int, float)) or exp <= now
            or not isinstance(c.get("nonce"), str) or not hmac.compare_digest(c["nonce"], nonce) or not isinstance(c.get("sub"), str)):
        return None
    return c


class _Flow:
    def __init__(self, login_id, state, verifier, nonce, client_id, new, receiver, expires_at, url):
        self.login_id, self.state, self.verifier, self.nonce = login_id, state, verifier, nonce
        self.client_id, self.new, self.receiver, self.expires_at, self.url = client_id, new, receiver, expires_at, url
        self.status, self.error_code = "awaiting_browser", None
        self.stop = threading.Event()
        self.thread = None


class SiwcAuth(BaseAuth):
    route_id = ROUTE

    def __init__(self, ctx, *, adapter=SIWC, vault=None, http=http_call, receiver_factory=None, receive_timeout_s: float = 300.0,
                 open_browser=None):
        super().__init__(ctx)
        self.adapter = adapter
        self.http = http
        self.receiver_factory = receiver_factory or (lambda: LoopbackReceiver(adapter.redirect_path, adapter.ports, receive_timeout_s))
        self.receive_timeout_s = receive_timeout_s
        self._open = open_browser or getattr(ctx, "open_browser", None)
        self.root = self._root(ctx)
        self.vault = vault if vault is not None else (Vault(self.root / "vault") if self.root is not None else None)
        self._lock = threading.Lock()
        self._flow: _Flow | None = None
        self._flows: dict = {}
        self.coord = Coordinator(self.vault, VAULT_KEY, self._refresh_exchange, clock=self._now) if self.vault is not None else None

    # ---- 공통
    @staticmethod
    def _root(ctx) -> Path | None:
        p = getattr(ctx, "paths", None)
        for attr in ("shell_dir", "write_root"):
            v = getattr(p, attr, None)
            if v is not None:
                return Path(v)
        return None

    def _now(self) -> float:
        c = getattr(self.ctx, "clock", None)
        return float(c()) if callable(c) else time.time()

    def host_id(self) -> str:
        """설치별 호스트 id. 없으면 만들어 저장한다(같은 설치에서는 늘 같은 값)."""
        if self.root is None:
            raise VaultUnavailable("no root")
        p = self.root / HOST_FILE
        try:
            v = json.loads(p.read_text(encoding="utf-8")).get("ext_agent_host_id")
            if isinstance(v, str) and v.startswith("urn:uuid:"):
                return v
        except (OSError, ValueError, AttributeError):
            pass
        v = "urn:uuid:" + str(uuid.uuid4())
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(json.dumps({"ext_agent_host_id": v}), encoding="utf-8")
        tmp.replace(p)
        return v

    def _read(self) -> dict:
        if self.vault is None:
            raise VaultUnavailable("no vault")
        return self.vault.read(VAULT_KEY) or {}

    def _set_status(self) -> None:
        sc = getattr(self.ctx, "status_cache", None)
        if sc is not None:
            try:
                sc.set(ROUTE, self.status())
            except Exception:
                pass

    # ---- 상태
    def status(self) -> RouteStatus:
        now = self._now()
        try:
            rec = self._read()
        except VaultUnavailable:
            return RouteStatus("policy_blocked", checked_at=now, reason="vault_unavailable", message=MESSAGES["vault_unavailable"])
        if rec.get("state") == "expired":
            return RouteStatus("expired", checked_at=now, reason="refresh_failed", message=MESSAGES["refresh_failed"])
        if not rec.get("access_token"):
            return RouteStatus("logged_out", checked_at=now)
        if not rec.get("plan"):
            return RouteStatus("expired", checked_at=now, reason="plan_usage_disabled", message=MESSAGES["plan_usage_disabled"])
        exp = rec.get("expires_at")
        exp = int(exp) if isinstance(exp, (int, float)) else None
        if exp is None or exp - now <= SKEW_S:
            return RouteStatus("expiring" if rec.get("refresh_token") else "expired", expires_at=exp, checked_at=now)
        return RouteStatus("logged_in", expires_at=exp, checked_at=now)

    # ---- 로그인
    def in_progress(self) -> bool:
        f = self._flow
        return f is not None and f.status in ACTIVE

    def login(self) -> dict:
        try:
            rec = self._read()
            host = self.host_id()
        except VaultUnavailable:
            raise ConnectError(409, "policy_blocked") from None
        with self._lock:
            if self.in_progress():
                raise ConnectError(409, "login_in_progress")
            issued = rec.get("client_id") if isinstance(rec.get("client_id"), str) and rec.get("client_id") != self.adapter.register_client_id else None
            try:
                receiver = self.receiver_factory()
            except PortUnavailable:
                raise ConnectError(503, "port_unavailable") from None
            state, verifier, nonce = pkce.token(), pkce.verifier(), pkce.token()
            a = self.adapter
            params = {"response_type": "code", "client_id": issued or a.register_client_id, "redirect_uri": receiver.redirect_uri,
                      "scope": " ".join(a.scopes), "resource": a.resource, "state": state, "nonce": nonce,
                      "code_challenge": pkce.challenge(verifier), "code_challenge_method": "S256", "ext_agent_host_id": host,
                      "agent_name_hint": None if issued else a.agent_name_hint}
            url = pkce.authorize_url(a.authorize_url, params)
            login_id = secrets.token_hex(8)
            flow = _Flow(login_id, state, verifier, nonce, issued or a.register_client_id, issued is None, receiver,
                         int(self._now() + self.receive_timeout_s), url)
            self._flow = self._flows[login_id] = flow
            flow.thread = threading.Thread(target=self._run, args=(flow,), daemon=True, name="wask-siwc-login")
            flow.thread.start()
        opener = self._open
        if opener is None:
            import webbrowser
            opener = webbrowser.open
        try:
            opener(url)
        except Exception:
            pass
        return {"kind": "browser", "login_id": login_id, "receive": "loopback", "expires_at": flow.expires_at, "url": url}

    def login_state(self, login_id: str) -> dict | None:
        f = self._flows.get(login_id)
        if f is None:
            return None
        out = {"state": f.status}
        if f.error_code:
            out["error_code"] = f.error_code
        return out

    def login_cancel(self, login_id: str) -> dict:
        f = self._flows.get(login_id)
        if f is None:
            raise ConnectError(404, "not_found")
        if f.status in ACTIVE:
            f.stop.set()
            f.receiver.close()
            f.status, f.error_code = "cancelled", errors.LOGIN_CANCELLED
        return {"state": f.status}

    def _fail(self, f: _Flow, code: str) -> None:
        f.status, f.error_code = "failed", code

    def _blocked_now(self) -> bool:
        """교환 전 Gate(36e 2.4 시점 셋): 그 사이 차단 스위치가 켜졌는가."""
        from wask.connect import gate
        st = getattr(self.ctx, "settings", None)
        try:
            doc = st.snapshot() if st is not None else {}
        except Exception:
            doc = {}
        return ROUTE in gate.disabled_routes(doc, getattr(self.ctx, "environ", None) or {})

    def _run(self, f: _Flow) -> None:
        try:
            self._run_inner(f)
        except Exception:                  # 원인 문구는 남기지 않는다(토큰·본문이 섞일 수 있다)
            if f.status in ACTIVE:
                self._fail(f, "login_failed")
        finally:
            f.verifier = f.state = f.nonce = ""
            self._set_status()

    def _run_inner(self, f: _Flow) -> None:
        a = self.adapter
        q = f.receiver.wait(f.stop)
        if f.status not in ACTIVE:
            return
        if q is None:
            f.status, f.error_code = ("cancelled", errors.LOGIN_CANCELLED) if f.stop.is_set() else ("timeout", errors.LOGIN_TIMEOUT)
            return
        if not isinstance(q.get("state"), str) or not hmac.compare_digest(q["state"], f.state):
            return self._fail(f, errors.LOGIN_STATE_MISMATCH)
        if q.get("error"):
            return self._fail(f, "access_denied" if q.get("error") == "access_denied" else "oauth_error")
        cb_client = q.get("client_id")
        if f.new:
            if not isinstance(cb_client, str) or not cb_client or cb_client == a.register_client_id:
                return self._fail(f, "registration_incomplete")
            client_id = cb_client
            rec = self._read()
            keep = {k: v for k, v in rec.items() if k in ("v", "route")}
            self.vault.write(VAULT_KEY, {**keep, "v": 1, "route": ROUTE, "client_id": client_id, "state": "registered",
                                         "saved_at": int(self._now())})          # 교환 전에 발급 client_id 를 남긴다
        else:
            if cb_client and cb_client != f.client_id:
                return self._fail(f, "client_mismatch")
            client_id = f.client_id
        code = q.get("code")
        if not isinstance(code, str) or not code:
            return self._fail(f, "no_code")
        if self._blocked_now():
            return self._fail(f, "policy_blocked")
        f.status = "exchanging"
        status, raw = self.http("POST", a.token_url, form={"grant_type": "authorization_code", "client_id": client_id, "code": code,
                                                          "code_verifier": f.verifier, "redirect_uri": f.receiver.redirect_uri,
                                                          "resource": a.resource})
        tok = _json(raw)
        if status != 200 or not isinstance(tok, dict) or not isinstance(tok.get("access_token"), str):
            err = tok.get("error") if isinstance(tok, dict) else None
            return self._fail(f, "code_expired" if err == "invalid_grant" else "exchange_failed")
        claims = check_id_token(tok.get("id_token"), issuer=a.issuer, client_id=client_id, nonce=f.nonce, now=self._now())
        if claims is None:
            return self._fail(f, "id_token_invalid")
        prev = self._read()
        if not f.new and prev.get("subject") and prev.get("subject") != claims["sub"]:
            return self._fail(f, "account_mismatch")
        base = {"v": 1, "route": ROUTE, "client_id": client_id, "subject": claims["sub"],
                "email": claims.get("email") if isinstance(claims.get("email"), str) else None}
        rec = apply_tokens(base, tok, self._now())
        rec["plan"] = a.plan_scope in (rec.get("scopes") or ())
        self.vault.write(VAULT_KEY, rec)
        if not rec["plan"]:
            return self._fail(f, "plan_usage_disabled")
        f.status = "succeeded"

    # ---- 로그아웃
    def logout(self) -> dict:
        f = self._flow
        if f is not None and f.status in ACTIVE:
            self.login_cancel(f.login_id)
        try:
            rec = self._read()
        except VaultUnavailable:
            raise ConnectError(409, "policy_blocked") from None
        if not rec:
            return {"revoked": None, "deleted": False}
        revoked = None
        if rec.get("refresh_token") and rec.get("client_id"):
            revoked = False
            for _ in range(2):
                try:
                    status, _raw = self.http("POST", self.adapter.revoke_url, form={"token": rec["refresh_token"],
                                                                                     "token_type_hint": "refresh_token",
                                                                                     "client_id": rec["client_id"]})
                except (OSError, http.client.HTTPException, HttpError):
                    continue
                if status == 200:
                    revoked = True
                    break
                if status < 500:
                    break
        keep = {k: v for k, v in rec.items() if k in ("v", "route", "client_id", "subject", "email")}
        self.vault.write(VAULT_KEY, {**keep, "state": "logged_out", "saved_at": int(self._now())})
        return {"revoked": revoked, "deleted": True}

    # ---- 자격 증명(실행기)
    def _refresh_exchange(self, rec: dict) -> dict:
        status, raw = self.http("POST", self.adapter.token_url, form={"grant_type": "refresh_token", "client_id": rec.get("client_id"),
                                                                      "refresh_token": rec.get("refresh_token"),
                                                                      "resource": self.adapter.resource})
        doc = _json(raw)
        if status == 200 and isinstance(doc, dict):
            return doc
        err = (doc.get("error") if isinstance(doc, dict) else None) or ""
        if isinstance(err, dict):
            err = err.get("code") or ""
        if 400 <= status < 500 and err in REFRESH_DENIED:
            raise GrantError(err)
        raise RuntimeError(f"refresh failed ({status})")

    def credential_provider(self):
        """(credentials, refresh). credentials 는 만료 5분 전이면 갱신한 뒤 Bearer 헤더를, refresh 는 401 뒤 한 번 갱신해 참·거짓을 준다."""
        if self.coord is None:
            raise VaultUnavailable("no vault")
        seen = {"access": None}

        def credentials() -> dict:
            try:
                rec = self.coord.fresh()
            except (Expired, NoRecord):
                self._set_status()
                raise
            if not rec.get("plan"):
                raise PermissionError("plan usage disabled")
            seen["access"] = rec["access_token"]
            return {"Authorization": "Bearer " + rec["access_token"]}

        def refresh() -> bool:
            try:
                self.coord.force(seen["access"])
                return True
            except Exception:
                self._set_status()
                return False
        return credentials, refresh

    def list_models(self, timeout: float) -> str | None:
        try:
            credentials, refresh = self.credential_provider()
            for attempt in range(2):
                status, raw = self.http("GET", self.adapter.models_url, headers=credentials(), timeout=float(timeout))
                if status == 200:
                    return raw.decode("utf-8", "replace")
                if status == 401 and attempt == 0 and refresh():
                    continue
                return None
        except Exception:
            return None
        return None
