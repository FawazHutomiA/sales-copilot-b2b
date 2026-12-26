"""Login OAuth 2.1 untuk server MCP: registrasi klien, izin, kode, token, dan koneksi.

Alurnya: klien mendaftar, pengguna login di Tom Niaga lalu menekan Izinkan, klien menukar kode (PKCE
S256) dengan access token 1 jam dan refresh token yang dirotasi. Token mewarisi peran pengguna dengan
pembatasan yang sama seperti kunci API (auth.KEY_DENIED dan main.KEY_ROUTES).
"""

import base64
import binascii
import hashlib
import hmac
import json
import os
import re
import secrets
import uuid
from datetime import datetime, timedelta
from urllib.parse import urlencode, urlsplit

import auth
from auth import AppError

ACCESS_PREFIX, REFRESH_PREFIX, CLIENT_PREFIX = "tna_", "tnr_", "tnc_"
CODE_TTL = timedelta(minutes=5)
ACCESS_TTL = timedelta(hours=1)
REFRESH_TTL = timedelta(days=30)
REUSE_GRACE = timedelta(seconds=60)  # klien boleh mengulang refresh yang jawabannya hilang di jaringan
MAX_GRANTS_PER_USER = 10
SCOPE = "mcp"
# Redirect dibatasi supaya kode tidak bisa dikirim ke situs sembarang. Klien lain memakai kunci API.
HOSTED_CALLBACKS = {"https://claude.ai/api/mcp/auth_callback", "https://claude.com/api/mcp/auth_callback"}
LOOPBACK = {"localhost", "127.0.0.1", "::1"}
CHALLENGE = re.compile(r"[A-Za-z0-9_-]{43}")
VERIFIER = re.compile(r"[A-Za-z0-9._~-]{43,128}")


class OAuthError(Exception):
    """Kesalahan dengan kode standar RFC 6749/7591 untuk klien OAuth."""

    def __init__(self, code: str, description: str, status: int = 400):
        super().__init__(description)
        self.code, self.description, self.status = code, description, status


def public_url() -> str:
    """Alamat web untuk metadata OAuth. Dari konfigurasi, bukan header Host yang bisa dipalsukan."""
    default = "https://tom-niaga.vercel.app" if os.getenv("VERCEL") else "http://localhost:3010"
    return (os.getenv("PUBLIC_URL") or default).rstrip("/")


def resource_url() -> str:
    return f"{public_url()}/mcp"


def protected_resource() -> dict:
    return {"resource": resource_url(), "authorization_servers": [public_url()],
            "scopes_supported": [SCOPE], "bearer_methods_supported": ["header"], "resource_name": "Tom Niaga"}


def server_metadata() -> dict:
    base = public_url()
    return {
        "issuer": base,
        "authorization_endpoint": f"{base}/otorisasi",
        "token_endpoint": f"{base}/api/oauth/token",
        "registration_endpoint": f"{base}/api/oauth/register",
        "revocation_endpoint": f"{base}/api/oauth/revoke",
        "scopes_supported": [SCOPE],
        "response_types_supported": ["code"],
        "grant_types_supported": ["authorization_code", "refresh_token"],
        "token_endpoint_auth_methods_supported": ["none"],
        "revocation_endpoint_auth_methods_supported": ["none"],
        "code_challenge_methods_supported": ["S256"],
        "authorization_response_iss_parameter_supported": True,
    }


# ---------------------------------------------------------------- klien

def _loopback(uri: str) -> tuple | None:
    """(host, path) untuk redirect ke komputer pengguna sendiri; port diabaikan (RFC 8252)."""
    try:
        parts = urlsplit(uri)
        parts.port  # port tidak valid melempar ValueError
    except ValueError:
        return None
    if parts.scheme != "http" or parts.hostname not in LOOPBACK or parts.username is not None or parts.fragment:
        return None
    return parts.hostname, parts.path, parts.query


def _redirect_allowed(uri) -> bool:
    return isinstance(uri, str) and len(uri) <= 300 and uri.isprintable() and (
        uri in HOSTED_CALLBACKS or _loopback(uri) is not None)


def register(body: dict) -> dict:
    """Dynamic Client Registration (RFC 7591) tanpa menyimpan apa pun.

    client_id berisi nama dan redirect URI klien. Isinya tidak dipercaya: redirect selalu diperiksa
    ulang terhadap daftar yang diizinkan, dan nama hanya ditampilkan di halaman izin.
    """
    uris = body.get("redirect_uris") if isinstance(body, dict) else None
    if not isinstance(uris, list) or not 1 <= len(uris) <= 5 or not all(_redirect_allowed(u) for u in uris):
        raise OAuthError("invalid_redirect_uri", "redirect_uris hanya boleh callback Claude atau localhost. "
                                                 "Klien lain bisa memakai kunci API.")
    if body.get("token_endpoint_auth_method", "none") != "none":
        raise OAuthError("invalid_client_metadata", "Hanya klien publik (token_endpoint_auth_method: none)")
    name = "".join(c for c in str(body.get("client_name") or "Klien MCP") if c.isprintable())
    name = " ".join(name.split())[:60] or "Klien MCP"
    raw = json.dumps([name, sorted(set(uris))], separators=(",", ":"), ensure_ascii=False).encode()
    return {
        "client_id": CLIENT_PREFIX + base64.urlsafe_b64encode(raw).decode().rstrip("="),
        "client_name": name, "redirect_uris": uris, "token_endpoint_auth_method": "none",
        "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"], "scope": SCOPE,
    }


def _client(client_id) -> tuple[str, list[str]]:
    try:
        if not isinstance(client_id, str) or not client_id.startswith(CLIENT_PREFIX) or len(client_id) > 3000:
            raise ValueError
        raw = client_id.removeprefix(CLIENT_PREFIX)
        name, uris = json.loads(base64.b64decode(raw + "=" * (-len(raw) % 4), altchars=b"-_", validate=True))
        # Harus sama persis dengan hasil register(), jadi nama dan URI sudah lolos pemeriksaan yang sama.
        if register({"client_name": name, "redirect_uris": uris})["client_id"] != client_id:
            raise ValueError
    except (ValueError, TypeError, binascii.Error, OAuthError) as error:
        raise AppError(400, "Klien tidak dikenal. Ulangi koneksi dari aplikasi asalnya.") from error
    return name, uris


def _matches(uri: str, registered: list[str]) -> bool:
    if uri in registered:
        return True
    loopback = _loopback(uri)
    return loopback is not None and loopback in [_loopback(r) for r in registered]


# ---------------------------------------------------------------- halaman izin

def check_request(params: dict) -> dict:
    """Validasi permintaan izin. Kesalahan ditampilkan di halaman, tidak pernah dialihkan ke klien."""
    name, uris = _client(params.get("client_id"))
    redirect = params.get("redirect_uri")
    if not _redirect_allowed(redirect) or not _matches(redirect, uris):
        raise AppError(400, "Alamat tujuan tidak cocok dengan yang didaftarkan klien.")
    if params.get("response_type") != "code":
        raise AppError(400, "Permintaan izin tidak didukung (response_type).")
    if params.get("code_challenge_method") != "S256" or not CHALLENGE.fullmatch(params.get("code_challenge") or ""):
        raise AppError(400, "Permintaan izin tidak aman (PKCE S256 wajib).")
    if params.get("resource") and params["resource"].rstrip("/") != resource_url():
        raise AppError(400, "Permintaan izin ini untuk server lain.")
    host = urlsplit(redirect).hostname
    return {"client_name": name, "redirect_host": host, "local": host in LOOPBACK}


def _redirect(params: dict, **result) -> str:
    if params.get("state"):
        result["state"] = params["state"]
    uri = params["redirect_uri"]
    return f"{uri}{'&' if '?' in uri else '?'}{urlencode({**result, 'iss': public_url()})}"


def decide(conn, user: dict, params: dict, approve: bool, now: datetime | None = None) -> str:
    """Keputusan pengguna di halaman izin. Mengembalikan alamat callback klien."""
    if user.get("via_key"):
        raise AppError(403, "Izin hanya bisa diberikan lewat aplikasi")
    check_request(params)
    if not approve:
        return _redirect(params, error="access_denied")
    now = auth._now(now)
    code = secrets.token_urlsafe(32)
    with conn.transaction():
        conn.execute("DELETE FROM oauth_codes WHERE expires_at < %s", (now - timedelta(days=1),))
        conn.execute(
            "INSERT INTO oauth_codes (code_hash, tenant_id, user_id, client_id, redirect_uri, code_challenge, "
            "expires_at) VALUES (%s, %s, %s, %s, %s, %s, %s)",
            (auth._token_hash(code), user["tenant_id"], user["id"], params["client_id"], params["redirect_uri"],
             params["code_challenge"], now + CODE_TTL),
        )
    return _redirect(params, code=code)


# ---------------------------------------------------------------- token

def _issue(conn, grant_id, now: datetime) -> dict:
    access, refresh = ACCESS_PREFIX + secrets.token_urlsafe(32), REFRESH_PREFIX + secrets.token_urlsafe(32)
    conn.execute("DELETE FROM oauth_tokens WHERE expires_at < %s", (now,))
    for token, kind, ttl in ((access, "access", ACCESS_TTL), (refresh, "refresh", REFRESH_TTL)):
        conn.execute("INSERT INTO oauth_tokens (token_hash, grant_id, kind, expires_at) VALUES (%s, %s, %s, %s)",
                     (auth._token_hash(token), grant_id, kind, now + ttl))
    return {"access_token": access, "token_type": "Bearer", "expires_in": int(ACCESS_TTL.total_seconds()),
            "refresh_token": refresh, "scope": SCOPE}


def _revoke(conn, grant_id, now: datetime) -> None:
    conn.execute("UPDATE oauth_grants SET revoked_at = %s WHERE id = %s AND revoked_at IS NULL", (now, grant_id))
    conn.execute("DELETE FROM oauth_tokens WHERE grant_id = %s", (grant_id,))


def token(conn, form: dict, now: datetime | None = None) -> dict:
    now = auth._now(now)
    if form.get("resource") and form["resource"].rstrip("/") != resource_url():
        raise OAuthError("invalid_target", "resource tidak dikenal")
    handler = {"authorization_code": _exchange, "refresh_token": _refresh}.get(form.get("grant_type"))
    if not handler:
        raise OAuthError("unsupported_grant_type", "Hanya authorization_code dan refresh_token")
    # Pencabutan karena token dipakai ulang harus tersimpan, jadi error dilempar setelah transaksi selesai.
    with conn.transaction():
        result = handler(conn, form, now)
    if result is None:
        raise OAuthError("invalid_grant", "Kode atau token tidak berlaku")
    return result


def _exchange(conn, form: dict, now: datetime) -> dict | None:
    row = conn.execute(
        "SELECT c.*, u.disabled FROM oauth_codes c JOIN users u ON u.id = c.user_id WHERE c.code_hash = %s "
        "FOR UPDATE OF c", (auth._token_hash(form.get("code") or ""),)).fetchone()
    if not row:
        return None
    if row["grant_id"]:  # kode dipakai dua kali: anggap bocor
        _revoke(conn, row["grant_id"], now)
        return None
    verifier = form.get("code_verifier") or ""
    digest = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    if (row["expires_at"] <= now or row["disabled"] or row["client_id"] != form.get("client_id")
            or row["redirect_uri"] != form.get("redirect_uri") or not VERIFIER.fullmatch(verifier)
            or not hmac.compare_digest(digest, row["code_challenge"])):
        return None
    conn.execute("SELECT id FROM users WHERE id = %s FOR UPDATE", (row["user_id"],))
    active = conn.execute("SELECT id FROM oauth_grants WHERE user_id = %s AND revoked_at IS NULL "
                          "ORDER BY COALESCE(last_used_at, created_at) DESC", (row["user_id"],)).fetchall()
    for old in active[MAX_GRANTS_PER_USER - 1:]:
        _revoke(conn, old["id"], now)
    name, _ = _client(row["client_id"])
    grant = conn.execute(
        "INSERT INTO oauth_grants (tenant_id, user_id, client_id, client_name) VALUES (%s, %s, %s, %s) RETURNING id",
        (row["tenant_id"], row["user_id"], row["client_id"], name)).fetchone()["id"]
    conn.execute("UPDATE oauth_codes SET grant_id = %s WHERE code_hash = %s", (grant, row["code_hash"]))
    auth._audit(conn, row["tenant_id"], row["user_id"], "mcp.connected", {"grant_id": str(grant), "client": name})
    return _issue(conn, grant, now)


def _refresh(conn, form: dict, now: datetime) -> dict | None:
    row = conn.execute(
        "SELECT t.token_hash, t.expires_at, t.used_at, g.id AS grant_id, g.client_id, g.revoked_at, u.disabled "
        "FROM oauth_tokens t JOIN oauth_grants g ON g.id = t.grant_id JOIN users u ON u.id = g.user_id "
        "WHERE t.token_hash = %s AND t.kind = 'refresh' FOR UPDATE OF t",
        (auth._token_hash(form.get("refresh_token") or ""),)).fetchone()
    if (not row or row["expires_at"] <= now or row["revoked_at"] or row["disabled"]
            or row["client_id"] != form.get("client_id")):
        return None
    if row["used_at"] and now - row["used_at"] > REUSE_GRACE:  # token lama dipakai lagi: anggap bocor
        _revoke(conn, row["grant_id"], now)
        return None
    if not row["used_at"]:
        conn.execute("UPDATE oauth_tokens SET used_at = %s WHERE token_hash = %s", (now, row["token_hash"]))
    return _issue(conn, row["grant_id"], now)


def revoke_token(conn, value: str | None, now: datetime | None = None) -> None:
    """RFC 7009: klien memutus koneksi. Token yang tidak dikenal diabaikan."""
    row = conn.execute("SELECT grant_id FROM oauth_tokens WHERE token_hash = %s",
                       (auth._token_hash(value or ""),)).fetchone()
    if row:
        with conn.transaction():
            _revoke(conn, row["grant_id"], auth._now(now))


def user_for_token(conn, value: str, now: datetime | None = None, *, count: bool = True) -> dict | None:
    """Pemilik access token yang masih berlaku, dengan wewenang yang dibatasi seperti kunci API."""
    if not value or not value.startswith(ACCESS_PREFIX) or len(value) > 100:
        return None
    now = auth._now(now)
    row = conn.execute(
        "SELECT g.id AS grant_id, g.client_name, u.id, u.tenant_id, u.email, u.name, u.role, t.name AS tenant_name, t.plan "
        "FROM oauth_tokens k JOIN oauth_grants g ON g.id = k.grant_id JOIN users u ON u.id = g.user_id "
        "JOIN tenants t ON t.id = u.tenant_id "
        "WHERE k.token_hash = %s AND k.kind = 'access' AND k.expires_at > %s AND g.revoked_at IS NULL "
        "AND NOT u.disabled", (auth._token_hash(value), now)).fetchone()
    if not row:
        return None
    if count:
        with conn.transaction():
            auth.count_request(conn, row["grant_id"], now)
            conn.execute("UPDATE oauth_grants SET last_used_at = %s WHERE id = %s", (now, row["grant_id"]))
    return {**dict(row), "via_key": True, "via": f"{row['client_name']} (MCP)"}


# ---------------------------------------------------------------- koneksi milik pengguna

def connections(conn, user: dict) -> list[dict]:
    rows = conn.execute(
        "SELECT id, client_name, created_at, last_used_at FROM oauth_grants WHERE user_id = %s AND revoked_at IS NULL "
        "AND EXISTS (SELECT 1 FROM oauth_tokens t WHERE t.grant_id = oauth_grants.id AND t.expires_at > now()) "
        "ORDER BY created_at DESC", (user["id"],)).fetchall()
    return [{**dict(r), "id": str(r["id"])} for r in rows]


def disconnect(conn, user: dict, grant_id) -> None:
    try:
        grant_id = uuid.UUID(str(grant_id))
    except ValueError:
        raise AppError(404, "Koneksi tidak ditemukan") from None
    with conn.transaction():
        row = conn.execute("SELECT id FROM oauth_grants WHERE id = %s AND user_id = %s AND revoked_at IS NULL "
                           "FOR UPDATE", (grant_id, user["id"])).fetchone()
        if not row:
            raise AppError(404, "Koneksi tidak ditemukan atau sudah diputus")
        _revoke(conn, grant_id, auth._now(None))
        auth._audit(conn, user["tenant_id"], user["id"], "mcp.disconnected", {"grant_id": str(grant_id)})
