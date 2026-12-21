"""Paket langganan (simulasi, tanpa pembayaran) dan batasnya."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Plan:
    key: str
    name: str
    messages: int  # pesan agent per bulan kalender
    members: int  # anggota aktif, termasuk owner


PLANS = {p.key: p for p in (Plan("free", "Free", 200, 3), Plan("pro", "Pro", 2000, 20))}


def active_members(conn, tenant_id) -> int:
    return conn.execute(
        "SELECT count(*) AS n FROM users WHERE tenant_id = %s AND NOT disabled", (tenant_id,)
    ).fetchone()["n"]


def lock_plan(conn, tenant_id) -> Plan:
    """Kunci baris tenant agar cek batas dan perubahannya tidak didahului permintaan lain.

    NO KEY UPDATE, bukan UPDATE: menyimpan baris apa pun milik tenant memegang kunci KEY SHARE lewat
    foreign key, dan menaikkannya ke FOR UPDATE membuat dua pesan bersamaan saling mengunci.
    """
    row = conn.execute("SELECT plan FROM tenants WHERE id = %s FOR NO KEY UPDATE", (tenant_id,)).fetchone()
    return PLANS[row["plan"]]
