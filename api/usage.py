"""Pemakaian LLM per tenant: kuota pesan, biaya, laporan untuk owner, dan ganti paket (simulasi).

Kuota dihitung per pesan pengguna, karena itu yang dipahami pengguna. Biaya dihitung per panggilan
model, karena satu pesan bisa memicu beberapa panggilan. Bulan mengikuti waktu Jakarta.
"""

from datetime import date
from decimal import Decimal

from psycopg.types.json import Jsonb

from auth import AppError, allowed
from db import as_tenant
from plans import PLANS, active_members, lock_plan

# USD per 1 juta token: (input, output). Token berpikir ditagih dengan harga output.
# Sumber: https://ai.google.dev/gemini-api/docs/pricing (paket berbayar standar, dicek 2026-12-21).
PRICES = {"gemini-3.5-flash-lite": (Decimal("0.30"), Decimal("2.50"))}
MILLION = Decimal(1_000_000)
HISTORY_MONTHS = 6
MONTH_START = "(date_trunc('month', now() AT TIME ZONE 'Asia/Jakarta') AT TIME ZONE 'Asia/Jakarta')"
LOCAL = "AT TIME ZONE 'Asia/Jakarta'"
MONTH_NAMES = ("Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus", "September",
               "Oktober", "November", "Desember")


def cost_usd(model: str, input_tokens: int, output_tokens: int, thought_tokens: int) -> Decimal:
    """Perkiraan biaya. Model tanpa harga adalah kesalahan konfigurasi, bukan gratis."""
    price_in, price_out = PRICES[model]
    return (input_tokens * price_in + (output_tokens + thought_tokens) * price_out) / MILLION


def _period(conn) -> dict:
    row = conn.execute(
        f"SELECT (now() {LOCAL})::date AS today, date_trunc('month', now() {LOCAL})::date AS month, "
        f"(date_trunc('month', now() {LOCAL}) + interval '1 month')::date AS resets_on"
    ).fetchone()
    return dict(row)


def _used(conn) -> int:
    return conn.execute(
        f"SELECT count(*) AS n FROM agent_messages WHERE status <> 'failed' AND created_at >= {MONTH_START}"
    ).fetchone()["n"]


# ---------------------------------------------------------------- kuota

def reserve(conn, user: dict, feature: str) -> int:
    """Pakai satu jatah pesan sebelum model dipanggil. Dipanggil di dalam as_tenant.

    Baris tenant dikunci, jadi pesan yang datang bersamaan tidak bisa melewati batas.
    """
    plan = lock_plan(conn, user["tenant_id"])
    if _used(conn) >= plan.messages:
        resets: date = _period(conn)["resets_on"]
        if not allowed(user, "manage_settings"):
            hint = "Hubungi owner untuk menaikkan paket, atau tunggu"
        elif plan.key == "free":
            hint = "Aktifkan paket Pro di Pengaturan → Paket dan pemakaian, atau tunggu"
        else:
            hint = "Tunggu"
        limit = f"{plan.messages:,}".replace(",", ".")
        raise AppError(429, f"Kuota {limit} pesan bulan ini sudah habis. {hint} sampai {resets.day} "
                            f"{MONTH_NAMES[resets.month - 1]}. Form penawaran dan dashboard tetap bisa dipakai.")
    return conn.execute(
        "INSERT INTO agent_messages (tenant_id, user_id, feature) VALUES (%s, %s, %s) RETURNING id",
        (user["tenant_id"], user["id"], feature),
    ).fetchone()["id"]


def finish(conn, user: dict, message_id: int, feature: str, model: str, calls: list, ok: bool) -> None:
    """Catat setiap panggilan model dan tutup pesannya. Pesan gagal mengembalikan jatah."""
    with as_tenant(conn, user["tenant_id"]):
        for c in calls:
            tokens = [c.get(k, 0) for k in ("input_tokens", "output_tokens", "thought_tokens")]
            conn.execute(
                "INSERT INTO llm_calls (tenant_id, user_id, message_id, feature, model, input_tokens, output_tokens, "
                "thought_tokens, cost_usd, latency_ms, ok) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (user["tenant_id"], user["id"], message_id, feature, model, *tokens, cost_usd(model, *tokens),
                 c["latency_ms"], c["ok"]),
            )
        conn.execute("UPDATE agent_messages SET status = %s WHERE id = %s", ("ok" if ok else "failed", message_id))


def quota(conn, user: dict) -> dict:
    """Sisa jatah bulan ini, untuk semua peran yang memakai asisten."""
    with as_tenant(conn, user["tenant_id"]):
        plan = PLANS[conn.execute("SELECT plan FROM tenants").fetchone()["plan"]]
        return {"used": _used(conn), "limit": plan.messages, "resets_on": _period(conn)["resets_on"].isoformat()}


# ---------------------------------------------------------------- laporan dan paket (owner)

def _require(user: dict) -> None:
    if not allowed(user, "manage_settings"):
        raise AppError(403, "Hanya owner yang bisa melihat paket dan pemakaian")


def _totals(row: dict) -> dict:
    return {**row, "cost_usd": float(row["cost_usd"])}


def report(conn, user: dict) -> dict:
    """Pemakaian bulan berjalan dan riwayat beberapa bulan. Semua query di bawah RLS."""
    _require(user)
    with as_tenant(conn, user["tenant_id"]):
        period = _period(conn)
        plan = PLANS[conn.execute("SELECT plan FROM tenants").fetchone()["plan"]]
        used, members = _used(conn), active_members(conn, user["tenant_id"])
        sums = ("count(*) AS calls, coalesce(sum(input_tokens), 0) AS input_tokens, "
                "coalesce(sum(output_tokens + thought_tokens), 0) AS output_tokens, "
                "coalesce(sum(cost_usd), 0) AS cost_usd")
        totals = conn.execute(
            f"SELECT {sums}, count(*) FILTER (WHERE NOT ok) AS failed_calls, "
            f"coalesce(round(avg(latency_ms) FILTER (WHERE ok)), 0)::int AS avg_latency_ms "
            f"FROM llm_calls WHERE created_at >= {MONTH_START}"
        ).fetchone()

        # Pesan dan panggilan dijumlahkan terpisah lalu digabung, supaya pesan dengan beberapa
        # panggilan tidak terhitung berkali-kali.
        def grouped(key: str, since: str) -> str:
            return (
                f"WITH m AS (SELECT {key} AS key, count(*) FILTER (WHERE status <> 'failed') AS messages "
                f"FROM agent_messages WHERE created_at >= {since} GROUP BY 1), "
                f"c AS (SELECT {key} AS key, sum(input_tokens) AS input_tokens, "
                f"sum(output_tokens + thought_tokens) AS output_tokens, sum(cost_usd) AS cost_usd "
                f"FROM llm_calls WHERE created_at >= {since} GROUP BY 1) "
                "SELECT key, coalesce(messages, 0) AS messages, coalesce(input_tokens, 0) AS input_tokens, "
                "coalesce(output_tokens, 0) AS output_tokens, coalesce(cost_usd, 0) AS cost_usd "
                "FROM m FULL JOIN c USING (key)"
            )

        features = conn.execute(grouped("feature", MONTH_START) + " ORDER BY cost_usd DESC").fetchall()
        users = conn.execute(
            f"SELECT u.name, u.role, g.messages, g.input_tokens, g.output_tokens, g.cost_usd "
            f"FROM ({grouped('user_id', MONTH_START)}) g JOIN users u ON u.id = g.key "
            "ORDER BY g.messages DESC, u.name"
        ).fetchall()
        daily = conn.execute(
            "SELECT d::date AS date, count(a.id) AS messages "
            f"FROM generate_series(date_trunc('month', now() {LOCAL}), now() {LOCAL}, interval '1 day') d "
            f"LEFT JOIN agent_messages a ON (a.created_at {LOCAL})::date = d::date AND a.status <> 'failed' "
            f"AND a.created_at >= {MONTH_START} GROUP BY 1 ORDER BY 1"
        ).fetchall()
        since = (f"((date_trunc('month', now() {LOCAL}) - interval '{HISTORY_MONTHS - 1} months') {LOCAL})")
        months = conn.execute(
            grouped(f"date_trunc('month', created_at {LOCAL})::date", since) + " ORDER BY key DESC"
        ).fetchall()
    return {
        "plan": plan.key,
        "plans": [{"key": p.key, "name": p.name, "messages": p.messages, "members": p.members} for p in PLANS.values()],
        "month": period["month"].isoformat(),
        "resets_on": period["resets_on"].isoformat(),
        "messages": {"used": used, "limit": plan.messages},
        "members": {"used": members, "limit": plan.members},
        "totals": _totals(totals),
        "features": [_totals(r) for r in features],
        "users": [_totals(r) for r in users],
        "daily": [{"date": r["date"].isoformat(), "messages": r["messages"]} for r in daily],
        "months": [{**_totals(r), "key": r["key"].isoformat()} for r in months],
    }


def change_plan(conn, user: dict, key: str) -> dict:
    """Ganti paket. Simulasi: tidak ada pembayaran, langsung berlaku."""
    _require(user)
    if key not in PLANS:
        raise AppError(400, "Paket tidak dikenal")
    target = PLANS[key]
    with as_tenant(conn, user["tenant_id"]):
        current = lock_plan(conn, user["tenant_id"])
        members = active_members(conn, user["tenant_id"])
        if members > target.members:
            raise AppError(409, f"Paket {target.name} maksimal {target.members} anggota aktif, sekarang ada {members}. "
                                f"Nonaktifkan {members - target.members} anggota dulu di menu Tim.")
        if current.key != key:
            conn.execute("UPDATE tenants SET plan = %s", (key,))
            conn.execute(
                "INSERT INTO audit_log (tenant_id, user_id, action, detail) VALUES (%s, %s, 'plan.changed', %s)",
                (user["tenant_id"], user["id"], Jsonb({"from": current.key, "to": key})),
            )
    return report(conn, user)
