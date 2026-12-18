"""Bantuan tes: database PostgreSQL khusus tes yang dikosongkan ulang.

Tes butuh PostgreSQL asli karena Row-Level Security tidak ada di SQLite. Isi TEST_DATABASE_URL
dengan database KHUSUS TES (isinya dihapus setiap tes berjalan), jangan database dev atau produksi.
"""

import os
import unittest

from db import connect, migrate

TEST_URL = os.getenv("TEST_DATABASE_URL", "")


def fresh_database():
    """Kosongkan database tes, jalankan migrasi, dan kembalikan koneksi baru."""
    if not TEST_URL:
        raise unittest.SkipTest("TEST_DATABASE_URL belum diisi (lihat README, bagian Tes)")
    if TEST_URL == os.getenv("DATABASE_URL"):
        raise RuntimeError("TEST_DATABASE_URL tidak boleh sama dengan DATABASE_URL")
    conn = connect(TEST_URL)
    conn.execute(
        "DROP SCHEMA IF EXISTS analytics CASCADE; DROP SCHEMA IF EXISTS public CASCADE; "
        "CREATE SCHEMA public;"
    )
    migrate(conn)
    return conn
