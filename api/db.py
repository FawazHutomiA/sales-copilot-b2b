"""Koneksi PostgreSQL, migrasi, dan transaksi atas nama satu tenant.

Dua cara memakai database:
  * Kode platform (migrasi, seed, login, sesi, undangan) memakai koneksi biasa. Role koneksi adalah
    pemilik tabel, jadi Row-Level Security tidak berlaku. Simpan kode seperti ini sesedikit mungkin.
  * Semua pekerjaan atas nama pengguna memakai `as_tenant()`. Transaksi itu berganti ke role
    app_rw (atau app_analytics) dan memasang app.tenant_id, sehingga RLS menyaring setiap query.
"""

import os
import uuid
from contextlib import contextmanager
from pathlib import Path

import psycopg
from psycopg import sql
from psycopg.rows import dict_row

MIGRATIONS = Path(__file__).parent / "migrations"
TENANT_ROLES = ("app_rw", "app_analytics")


def database_url() -> str:
    url = os.getenv("DATABASE_URL", "")
    if not url.startswith(("postgres://", "postgresql://")):
        raise RuntimeError("DATABASE_URL (PostgreSQL) wajib diisi. Lihat README.")
    return url


def connect(url: str | None = None) -> psycopg.Connection:
    """Koneksi autocommit; perubahan yang harus atomik dibungkus conn.transaction()."""
    return psycopg.connect(url or database_url(), row_factory=dict_row, autocommit=True)


@contextmanager
def as_tenant(conn: psycopg.Connection, tenant_id, role: str = "app_rw"):
    """Transaksi atas nama satu tenant. Role bukan pemilik tabel, jadi RLS selalu berlaku."""
    if role not in TENANT_ROLES:
        raise ValueError(f"Role tidak dikenal: {role}")
    tenant = str(uuid.UUID(str(tenant_id)))  # menolak nilai yang bukan UUID
    with conn.transaction():
        conn.execute(f"SET LOCAL ROLE {role}")
        conn.execute("SELECT set_config('app.tenant_id', %s, true)", (tenant,))
        yield conn


def refresh_stats(conn: psycopg.Connection, *tables: str) -> None:
    """Perbarui statistik tabel setelah banyak baris masuk.

    Tanpa ini Postgres memakai statistik lama sampai autovacuum berjalan, dan query dashboard bisa
    memilih rencana yang sangat lambat sampai melewati batas waktu. Dipanggil di luar as_tenant:
    hanya pemilik tabel yang boleh ANALYZE. Tabel yang sedang dikunci proses lain dilewati.
    """
    names = sql.SQL(", ").join(sql.Identifier(t) for t in tables)
    conn.execute(sql.SQL("ANALYZE (SKIP_LOCKED) {}").format(names))


def migrate(conn: psycopg.Connection) -> list[str]:
    """Jalankan file migrasi yang belum pernah dijalankan, berurutan. Kembalikan namanya."""
    applied = []
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(4210001)")  # dua proses migrasi tidak bentrok
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations "
            "(name text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())"
        )
        done = {r["name"] for r in conn.execute("SELECT name FROM schema_migrations")}
        for path in sorted(MIGRATIONS.glob("*.sql")):
            if path.name in done:
                continue
            conn.execute(path.read_text())
            conn.execute("INSERT INTO schema_migrations (name) VALUES (%s)", (path.name,))
            applied.append(path.name)
    return applied


if __name__ == "__main__":
    from dotenv import load_dotenv

    load_dotenv()
    with connect() as c:
        names = migrate(c)
    print("Migrasi dijalankan:", ", ".join(names) if names else "tidak ada (sudah terbaru)")
