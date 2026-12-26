"""Akun, tenant, sesi, peran, dan undangan. Tidak bergantung pada FastAPI.

Fungsi di sini adalah kode platform: berjalan sebagai pemilik tabel karena login harus mencari akun
sebelum tenant-nya diketahui. Semua yang bisa dilakukan setelah login memakai db.as_tenant().
"""

import hashlib
import hmac
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone

import psycopg
from psycopg.types.json import Jsonb

from db import as_tenant
from plans import active_members, lock_plan

ROLES = ("owner", "manager", "sales")
PERMISSIONS = {
    "owner": {"quote", "approve", "analytics", "view_team", "manage_team", "manage_settings",
              "manage_catalog"},
    "manager": {"quote", "approve", "analytics", "view_team", "manage_catalog"},
    "sales": {"quote"},
}
INVITABLE = ("manager", "sales")
EMAIL = re.compile(r"[a-z0-9._%+-]{1,64}@[a-z0-9-]+(\.[a-z0-9-]+)*\.[a-z]{2,}")
MAX_EMAIL = 254
MIN_PASSWORD, MAX_PASSWORD = 8, 72
SESSION_DAYS = 7
INVITE_DAYS = 7
FAILURE_WINDOW = timedelta(minutes=15)
MAX_FAILURES_PER_USER_IP = 5  # satu email dari satu IP
MAX_FAILURES_PER_IP = 30  # satu IP ke banyak email
MAX_FAILURES_PER_USER = 30  # satu email dari banyak IP
MAX_SIGNUPS_PER_DAY = 50
SCRYPT = {"n": 2**14, "r": 8, "p": 1, "dklen": 32}

# Tingkat harga dan aturan bawaan untuk tenant baru; owner bisa mengubahnya.
DEFAULT_TIERS = (("Eceran", 1, 0), ("Grosir", 10, 3), ("Partai", 50, 6))


class AppError(Exception):
    """Kesalahan dengan status HTTP dan pesan yang aman ditampilkan ke pengguna."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


AuthError = AppError


# Lewat kunci API (MCP) pengguna hanya bisa membaca dan membuat draf: tanpa persetujuan, pengaturan,
# atau tim, apa pun perannya. Harga pokok hanya terbaca lewat analitik (owner dan manajer).
# Lapis kedua setelah daftar rute di main.KEY_ROUTES.
KEY_DENIED = {"approve", "manage_team", "manage_settings", "manage_catalog", "view_team"}


def permissions(user: dict) -> set[str]:
    granted = PERMISSIONS.get(user["role"], set())
    return granted - KEY_DENIED if user.get("via_key") else set(granted)


def allowed(user: dict | None, permission: str) -> bool:
    return bool(user) and permission in permissions(user)


def _now(now: datetime | None) -> datetime:
    return now or datetime.now(timezone.utc)


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, **SCRYPT)
    return f"scrypt${salt.hex()}${digest.hex()}"


def password_matches(password: str, stored: str) -> bool:
    _, salt, digest = stored.split("$")
    actual = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), **SCRYPT)
    return hmac.compare_digest(actual, bytes.fromhex(digest))


# Dipakai saat email tidak terdaftar agar waktu respons tidak membocorkan keberadaan akun.
_DUMMY_HASH = hash_password(secrets.token_hex(16))


def normalize_email(email: str) -> str:
    email = str(email).strip().lower()
    if len(email) > MAX_EMAIL or not EMAIL.fullmatch(email):
        raise AuthError(400, "Alamat email tidak valid")
    return email


def _clean_name(name: str, label: str, maximum: int = 80) -> str:
    name = " ".join(str(name).split())
    if not 2 <= len(name) <= maximum:
        raise AuthError(400, f"{label} 2 sampai {maximum} karakter")
    return name


def _check_password(password: str) -> None:
    if not MIN_PASSWORD <= len(str(password)) <= MAX_PASSWORD:
        raise AuthError(400, f"Password {MIN_PASSWORD} sampai {MAX_PASSWORD} karakter")


def _count(conn, kind: str, since: datetime, key: str | None = None) -> int:
    sql = "SELECT count(*) AS n FROM auth_events WHERE kind = %s AND created_at > %s"
    params: list = [kind, since]
    if key is not None:
        sql += " AND key = %s"
        params.append(key)
    return conn.execute(sql, params).fetchone()["n"]


def _record(conn, kind: str, key: str, now: datetime) -> None:
    conn.execute(
        "INSERT INTO auth_events (kind, key, created_at) VALUES (%s, %s, %s)", (kind, key, now)
    )


def _insert_user(conn, tenant_id, email: str, name: str, password: str, role: str, **extra) -> dict:
    try:
        row = conn.execute(
            "INSERT INTO users (tenant_id, email, name, password_hash, role, region_id) "
            "VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
            (tenant_id, email, name, hash_password(password), role, extra.get("region_id")),
        ).fetchone()
    except psycopg.errors.UniqueViolation as e:
        raise AuthError(409, "Email sudah terdaftar") from e
    return {"id": row["id"], "tenant_id": tenant_id, "email": email, "name": name, "role": role}


def create_tenant(conn, company: str, industry: str = "umum", *, demo: bool = False) -> str:
    """Tenant baru beserta aturan dan tingkat harga bawaan. Dipanggil di dalam transaksi."""
    tenant_id = conn.execute(
        "INSERT INTO tenants (name, industry, is_demo) VALUES (%s, %s, %s) RETURNING id",
        (company, industry, demo),
    ).fetchone()["id"]
    conn.execute("INSERT INTO tenant_settings (tenant_id) VALUES (%s)", (tenant_id,))
    for name, min_qty, pct in DEFAULT_TIERS:
        conn.execute(
            "INSERT INTO price_tiers (tenant_id, name, min_qty, discount_pct) VALUES (%s, %s, %s, %s)",
            (tenant_id, name, min_qty, pct),
        )
    return tenant_id


def signup(
    conn, company: str, name: str, email: str, password: str, now: datetime | None = None
) -> dict:
    """Pendaftaran perusahaan baru: tenant kosong dengan pendaftar sebagai owner."""
    now = _now(now)
    company = _clean_name(company, "Nama perusahaan")
    name = _clean_name(name, "Nama")
    email = normalize_email(email)
    _check_password(password)
    with conn.transaction():
        if _count(conn, "signup", now - timedelta(days=1)) >= MAX_SIGNUPS_PER_DAY:
            raise AuthError(429, "Pendaftaran hari ini sudah penuh. Coba lagi besok.")
        tenant_id = create_tenant(conn, company)
        user = _insert_user(conn, tenant_id, email, name, password, "owner")
        _record(conn, "signup", email, now)
        _audit(conn, tenant_id, user["id"], "tenant.created", {"company": company})
    return user


def _audit(conn, tenant_id, user_id, action: str, detail: dict) -> None:
    conn.execute(
        "INSERT INTO audit_log (tenant_id, user_id, action, detail) VALUES (%s, %s, %s, %s)",
        (tenant_id, user_id, action, Jsonb(detail)),
    )


def _failure_keys(email: str, ip: str) -> dict[str, tuple[str, int]]:
    return {
        "failure_pair": (f"{email}|{ip}", MAX_FAILURES_PER_USER_IP),
        "failure_ip": (ip, MAX_FAILURES_PER_IP),
        "failure": (email, MAX_FAILURES_PER_USER),
    }


def authenticate(conn, email: str, password: str, now: datetime | None = None, *, ip: str = "unknown") -> dict:
    """Cek email dan password dengan batas gagal login. ip berasal dari server, bukan dari body."""
    now = _now(now)
    email = str(email).strip().lower()[:MAX_EMAIL]
    ip = str(ip)[:64] or "unknown"
    keys = _failure_keys(email, ip)
    window = now - FAILURE_WINDOW
    if any(_count(conn, kind, window, key) >= limit for kind, (key, limit) in keys.items()):
        raise AuthError(429, "Terlalu banyak percobaan. Coba lagi dalam 15 menit.")
    row = conn.execute(
        "SELECT id, tenant_id, name, role, password_hash, disabled FROM users WHERE email = %s",
        (email,),
    ).fetchone()
    password = str(password)
    valid = password_matches(password[:MAX_PASSWORD], row["password_hash"] if row else _DUMMY_HASH)
    if not row or not valid or row["disabled"] or len(password) > MAX_PASSWORD:
        with conn.transaction():
            for kind, (key, _) in keys.items():
                _record(conn, kind, key, now)
        raise AuthError(401, "Email atau password salah")
    return {"id": row["id"], "tenant_id": row["tenant_id"], "email": email,
            "name": row["name"], "role": row["role"]}


def start_session(conn, user_id, now: datetime | None = None) -> str:
    """Kembalikan token untuk cookie; database hanya menyimpan hash-nya."""
    now = _now(now)
    token = secrets.token_urlsafe(32)
    with conn.transaction():
        conn.execute("DELETE FROM sessions WHERE expires_at <= %s", (now,))
        conn.execute(
            "INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (%s, %s, %s)",
            (_token_hash(token), user_id, now + timedelta(days=SESSION_DAYS)),
        )
    return token


def user_for(conn, token: str | None, now: datetime | None = None) -> dict | None:
    """Akun pemilik sesi, beserta tenant-nya. None jika sesi tidak berlaku."""
    if not token or len(token) > 100:
        return None
    row = conn.execute(
        "SELECT u.id, u.tenant_id, u.email, u.name, u.role, t.name AS tenant_name, t.plan "
        "FROM sessions s JOIN users u ON u.id = s.user_id JOIN tenants t ON t.id = u.tenant_id "
        "WHERE s.token_hash = %s AND s.expires_at > %s AND NOT u.disabled",
        (_token_hash(token), _now(now)),
    ).fetchone()
    return dict(row) if row else None


# ---------------------------------------------------------------- kunci API (MCP)

KEY_PREFIX = "tn_"
MAX_KEYS_PER_USER = 5
MAX_KEY_REQUESTS_PER_HOUR = 600


def create_key(conn, user: dict, name: str) -> dict:
    """Kunci baru untuk pengguna sendiri. Teks kunci hanya dikembalikan sekali; database menyimpan hash."""
    if user.get("via_key"):
        raise AuthError(403, "Kunci API tidak bisa membuat kunci lain")
    name = " ".join(str(name or "").split())
    if not 1 <= len(name) <= 60:
        raise AuthError(400, "Nama kunci 1 sampai 60 karakter")
    key = KEY_PREFIX + secrets.token_urlsafe(32)
    with conn.transaction():
        conn.execute("SELECT id FROM users WHERE id = %s FOR UPDATE", (user["id"],))  # dua permintaan bersamaan
        active = conn.execute("SELECT count(*) AS n FROM api_keys WHERE user_id = %s AND revoked_at IS NULL",
                              (user["id"],)).fetchone()["n"]
        if active >= MAX_KEYS_PER_USER:
            raise AuthError(409, f"Maksimal {MAX_KEYS_PER_USER} kunci aktif. Cabut kunci yang tidak dipakai dulu.")
        row = conn.execute(
            "INSERT INTO api_keys (tenant_id, user_id, name, prefix, key_hash) VALUES (%s, %s, %s, %s, %s) "
            "RETURNING id, name, prefix, created_at, last_used_at, revoked_at",
            (user["tenant_id"], user["id"], name, key[:10], _token_hash(key)),
        ).fetchone()
        _audit(conn, user["tenant_id"], user["id"], "api_key.created", {"key_id": str(row["id"]), "name": name})
    return {**_key_json(row), "key": key}


def _key_json(row: dict) -> dict:
    return {"id": str(row["id"]), "name": row["name"], "prefix": row["prefix"], "created_at": row["created_at"],
            "last_used_at": row["last_used_at"], "revoked_at": row["revoked_at"]}


def list_keys(conn, user: dict) -> list[dict]:
    rows = conn.execute(
        "SELECT id, name, prefix, created_at, last_used_at, revoked_at FROM api_keys WHERE user_id = %s "
        "ORDER BY revoked_at IS NOT NULL, created_at DESC LIMIT 20", (user["id"],)
    ).fetchall()
    return [_key_json(r) for r in rows]


def revoke_key(conn, user: dict, key_id) -> None:
    if user.get("via_key"):
        raise AuthError(403, "Kunci API tidak bisa mencabut kunci")
    try:
        key_id = uuid.UUID(str(key_id))
    except ValueError:
        raise AuthError(404, "Kunci tidak ditemukan") from None
    with conn.transaction():
        row = conn.execute(
            "UPDATE api_keys SET revoked_at = now() WHERE id = %s AND user_id = %s AND revoked_at IS NULL "
            "RETURNING id", (key_id, user["id"])
        ).fetchone()
        if not row:
            raise AuthError(404, "Kunci tidak ditemukan atau sudah dicabut")
        _audit(conn, user["tenant_id"], user["id"], "api_key.revoked", {"key_id": str(key_id)})


def count_request(conn, access_id, now: datetime) -> None:
    """Batas permintaan per jam untuk satu kunci atau koneksi MCP. Dipanggil di dalam transaksi."""
    if _count(conn, "api_key", now - timedelta(hours=1), str(access_id)) >= MAX_KEY_REQUESTS_PER_HOUR:
        raise AuthError(429, f"Akses ini sudah {MAX_KEY_REQUESTS_PER_HOUR} permintaan dalam satu jam. Coba lagi nanti.")
    _record(conn, "api_key", str(access_id), now)


def user_for_key(conn, key: str | None, now: datetime | None = None, *, count: bool = True) -> dict | None:
    """Pemilik kunci API yang masih berlaku. AuthError 429 jika kunci melewati batas per jam."""
    if not key or not key.startswith(KEY_PREFIX) or len(key) > 100:
        return None
    now = _now(now)
    row = conn.execute(
        "SELECT k.id AS key_id, u.id, u.tenant_id, u.email, u.name, u.role, t.name AS tenant_name, t.plan "
        "FROM api_keys k JOIN users u ON u.id = k.user_id JOIN tenants t ON t.id = u.tenant_id "
        "WHERE k.key_hash = %s AND k.revoked_at IS NULL AND NOT u.disabled",
        (_token_hash(key),),
    ).fetchone()
    if not row:
        return None
    if count:
        with conn.transaction():
            count_request(conn, row["key_id"], now)
            conn.execute("UPDATE api_keys SET last_used_at = %s WHERE id = %s", (now, row["key_id"]))
    return {**dict(row), "via_key": True, "via": "kunci API (MCP)"}


def end_session(conn, token: str | None) -> None:
    if token:
        conn.execute("DELETE FROM sessions WHERE token_hash = %s", (_token_hash(token),))


def _seat_available(conn, tenant_id) -> bool:
    """Masih ada tempat untuk satu anggota aktif lagi? Mengunci tenant sampai transaksi selesai."""
    plan = lock_plan(conn, tenant_id)  # kunci dulu, baru hitung
    return active_members(conn, tenant_id) < plan.members


def _team_full(conn, tenant_id) -> AuthError:
    plan = lock_plan(conn, tenant_id)
    return AuthError(409, f"Paket {plan.name} maksimal {plan.members} anggota aktif. "
                          "Naikkan paket atau nonaktifkan anggota lain dulu.")


def create_invite(conn, actor: dict, role: str, now: datetime | None = None) -> str:
    """Link undangan sekali pakai. Hanya owner; peran owner tidak bisa diundang."""
    if not allowed(actor, "manage_team"):
        raise AuthError(403, "Hanya owner yang bisa mengundang anggota")
    if role not in INVITABLE:
        raise AuthError(400, "Peran harus manager atau sales")
    now = _now(now)
    token = secrets.token_urlsafe(32)
    with conn.transaction():
        if not _seat_available(conn, actor["tenant_id"]):
            raise _team_full(conn, actor["tenant_id"])
        conn.execute(
            "INSERT INTO invites (token_hash, tenant_id, role, created_by, expires_at) "
            "VALUES (%s, %s, %s, %s, %s)",
            (_token_hash(token), actor["tenant_id"], role, actor["id"], now + timedelta(days=INVITE_DAYS)),
        )
        _audit(conn, actor["tenant_id"], actor["id"], "invite.created", {"role": role})
    return token


def _open_invite(conn, token: str, now: datetime):
    if not token or len(token) > 100:
        return None
    return conn.execute(
        "SELECT i.token_hash, i.tenant_id, i.role, t.name AS tenant_name FROM invites i "
        "JOIN tenants t ON t.id = i.tenant_id "
        "WHERE i.token_hash = %s AND i.used_at IS NULL AND i.expires_at > %s",
        (_token_hash(token), now),
    ).fetchone()


def invite_info(conn, token: str, now: datetime | None = None) -> dict:
    invite = _open_invite(conn, token, _now(now))
    if not invite:
        raise AuthError(404, "Undangan tidak berlaku atau sudah dipakai")
    return {"tenant_name": invite["tenant_name"], "role": invite["role"]}


def accept_invite(
    conn, token: str, name: str, email: str, password: str, now: datetime | None = None
) -> dict:
    now = _now(now)
    name = _clean_name(name, "Nama")
    email = normalize_email(email)
    _check_password(password)
    with conn.transaction():
        invite = _open_invite(conn, token, now)
        if not invite:
            raise AuthError(404, "Undangan tidak berlaku atau sudah dipakai")
        if not _seat_available(conn, invite["tenant_id"]):
            raise AuthError(409, "Tim perusahaan ini sudah penuh. Hubungi owner yang mengundang Anda.")
        user = _insert_user(conn, invite["tenant_id"], email, name, password, invite["role"])
        used = conn.execute(
            "UPDATE invites SET used_at = %s, used_by = %s WHERE token_hash = %s AND used_at IS NULL",
            (now, user["id"], invite["token_hash"]),
        )
        if used.rowcount != 1:  # dipakai bersamaan oleh permintaan lain
            raise AuthError(409, "Undangan sudah dipakai")
        _audit(conn, invite["tenant_id"], user["id"], "invite.accepted", {"role": invite["role"]})
    return user


def team(conn, actor: dict) -> list[dict]:
    """Anggota tenant sendiri. Berjalan di bawah RLS, jadi tenant lain tidak mungkin terbaca."""
    if not allowed(actor, "view_team"):
        raise AuthError(403, "Tidak punya akses ke daftar tim")
    with as_tenant(conn, actor["tenant_id"]):
        rows = conn.execute(
            "SELECT u.id, u.name, u.email, u.role, u.disabled, r.name AS region "
            "FROM users u LEFT JOIN regions r ON r.id = u.region_id "
            "ORDER BY CASE u.role WHEN 'owner' THEN 0 WHEN 'manager' THEN 1 ELSE 2 END, u.name"
        ).fetchall()
    return [dict(r) for r in rows]


def set_disabled(conn, actor: dict, user_id: str, disabled: bool) -> None:
    """Nonaktifkan atau aktifkan anggota tenant sendiri; sesi akun nonaktif langsung berakhir."""
    if not allowed(actor, "manage_team"):
        raise AuthError(403, "Hanya owner yang bisa mengubah anggota")
    try:
        user_id = str(uuid.UUID(str(user_id)))
    except ValueError as e:
        raise AuthError(404, "Anggota tidak ditemukan") from e
    if user_id == str(actor["id"]):
        raise AuthError(400, "Tidak bisa menonaktifkan akun sendiri")
    with as_tenant(conn, actor["tenant_id"]):
        if not disabled:
            current = conn.execute("SELECT disabled FROM users WHERE id = %s", (user_id,)).fetchone()
            if current and current["disabled"] and not _seat_available(conn, actor["tenant_id"]):
                raise _team_full(conn, actor["tenant_id"])
        changed = conn.execute(
            "UPDATE users SET disabled = %s WHERE id = %s AND role <> 'owner'", (disabled, user_id)
        )
        if changed.rowcount != 1:
            raise AuthError(404, "Anggota tidak ditemukan")
        conn.execute(
            "INSERT INTO audit_log (tenant_id, user_id, action, detail) VALUES (%s, %s, %s, %s)",
            (actor["tenant_id"], actor["id"], "member.disabled" if disabled else "member.enabled",
             Jsonb({"user_id": str(user_id)})),
        )
    if disabled:
        conn.execute("DELETE FROM sessions WHERE user_id = %s", (user_id,))
