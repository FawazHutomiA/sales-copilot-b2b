"""Bantuan tes: memakai database utama (DATABASE_URL) dan mengosongkannya.

PERINGATAN: setiap tes menghapus SEMUA data di DATABASE_URL (tenant, akun, produk, faktur), lalu
membangun ulang skema dari nol. Setelah tiap modul tes selesai, database dikosongkan lagi sehingga
akun uji dengan password yang tertulis di kode tidak tertinggal.

Pengaman: tes menolak berjalan jika database berisi tabel yang bukan milik Tom Niaga, supaya
database aplikasi lain tidak ikut terhapus karena salah isi .env.
"""

import re
import unittest
from pathlib import Path

from dotenv import load_dotenv

from db import connect, database_url, migrate

load_dotenv(Path(__file__).with_name(".env"))

MIGRATIONS = Path(__file__).with_name("migrations")


def _own_tables() -> set[str]:
    names = {"schema_migrations"}
    for sql in MIGRATIONS.glob("*.sql"):
        names |= set(re.findall(r"CREATE TABLE (?:IF NOT EXISTS )?(\w+)", sql.read_text(), re.I))
    return names


def check_not_foreign(conn) -> None:
    """Gagal jika database berisi tabel di luar skema Tom Niaga."""
    rows = conn.execute(
        "SELECT table_schema, table_name FROM information_schema.tables "
        "WHERE table_schema NOT IN ('pg_catalog', 'information_schema', 'analytics') "
        "AND table_schema NOT LIKE 'pg\\_%'"
    ).fetchall()
    own = _own_tables()
    foreign = sorted(
        f"{r['table_schema']}.{r['table_name']}" for r in rows
        if r["table_schema"] != "public" or r["table_name"] not in own
    )
    if foreign:
        raise RuntimeError(
            "Tes dibatalkan: DATABASE_URL berisi tabel yang bukan milik Tom Niaga "
            f"({', '.join(foreign[:5])}{'…' if len(foreign) > 5 else ''}). "
            "Pastikan .env menunjuk database Tom Niaga, bukan database aplikasi lain."
        )


def _wipe(conn) -> None:
    check_not_foreign(conn)
    conn.execute(
        "DROP SCHEMA IF EXISTS analytics CASCADE; DROP SCHEMA IF EXISTS public CASCADE; "
        "CREATE SCHEMA public;"
    )
    migrate(conn)


def fresh_database():
    """Kosongkan database utama, jalankan migrasi, dan kembalikan koneksi baru."""
    try:
        database_url()
    except RuntimeError as error:
        raise unittest.SkipTest(str(error)) from error
    conn = connect()
    _wipe(conn)
    return conn


def leave_empty() -> None:
    """Dipakai sebagai tearDownModule: kosongkan lagi database setelah modul tes selesai."""
    with connect() as conn:
        _wipe(conn)


TEST_PASSWORD = "rahasia-uji-123"


def session_user(conn, user_id) -> dict:
    """Akun lengkap seperti yang diterima API setelah login."""
    import auth

    return auth.user_for(conn, auth.start_session(conn, user_id))


def new_company(conn, company: str, email: str, plan: str = "pro") -> dict:
    """Perusahaan uji. Paket Pro secara bawaan supaya batas anggota Free tidak mengganggu tes lain."""
    import auth

    owner = auth.signup(conn, company, f"Owner {company}", email, TEST_PASSWORD)
    conn.execute("UPDATE tenants SET plan = %s WHERE id = %s", (plan, owner["tenant_id"]))
    return session_user(conn, owner["id"])


def add_member(conn, owner: dict, role: str, email: str, name: str | None = None) -> dict:
    import auth

    token = auth.create_invite(conn, owner, role)
    user = auth.accept_invite(conn, token, name or email.split("@")[0].title(), email, TEST_PASSWORD)
    return session_user(conn, user["id"])
