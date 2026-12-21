"""Alur penawaran setelah draf: ajukan, setujui (boleh ubah diskon), tolak, bagikan ke pelanggan.

Aturan:
  * Pembuat penawaran (atau owner/manajer) mengajukan draf. Jika ada diskon di atas wewenang sales,
    status menjadi pending_approval dan alasan wajib diisi; selain itu langsung approved.
  * Hanya peran dengan izin "approve" yang bisa memutuskan, dan hanya penawaran pending_approval.
    Mengubah diskon menghitung ulang harga dengan aturan yang sama; baris yang melanggar menggagalkan.
  * Masa berlaku dihitung sejak disetujui.
  * Membagikan membuat link acak untuk pelanggan (tanpa login) dan menandai penawaran terkirim.
  * Setiap langkah tercatat di audit_log.
"""

import secrets
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

import quotes
from auth import AppError, allowed
from db import as_tenant

MIN_REASON = 5
MAX_REASON = 500


audit = quotes.audit


def _reason(text: str | None, label: str, required: bool) -> str:
    text = (text or "").strip()
    if required and len(text) < MIN_REASON:
        raise AppError(400, f"{label} wajib diisi (minimal {MIN_REASON} karakter)")
    if len(text) > MAX_REASON:
        raise AppError(400, f"{label} maksimal {MAX_REASON} karakter")
    return text


def _valid_days(conn) -> int:
    return conn.execute("SELECT quote_valid_days FROM tenant_settings").fetchone()["quote_valid_days"]


def _locked(conn, user: dict, quote_id) -> dict:
    """Baca dan kunci baris penawaran supaya dua keputusan tidak bertabrakan."""
    row = quotes._find(conn, user, quote_id)
    conn.execute("SELECT id FROM quotes WHERE id = %s FOR UPDATE", (row["id"],))
    return quotes._find(conn, user, row["id"])


def submit(conn, user: dict, quote_id, note: str | None = None, today: date | None = None) -> dict:
    quotes._require_quote(user)
    today = today or date.today()
    with as_tenant(conn, user["tenant_id"]):
        row = _locked(conn, user, quote_id)
        if not quotes.actions(row, user)["can_submit"]:
            raise AppError(409, "Hanya draf milik Anda yang bisa diajukan")
        if row["check_status"] == "rejected":
            raise AppError(400, "Ada baris yang melanggar aturan. Ubah draf dulu.")
        needs_approval = row["check_status"] == "approval" and row["sales_role"] == "sales"
        note = _reason(note, "Alasan diskon", required=needs_approval)
        if needs_approval:
            conn.execute(
                "UPDATE quotes SET status = 'pending_approval', submitted_at = now(), submit_note = %s, "
                "decided_by = NULL, decided_at = NULL, decision_note = '', updated_at = now() WHERE id = %s",
                (note, row["id"]),
            )
            audit(conn, user["tenant_id"], user["id"], "quote.submitted", row["id"], note=note)
        else:
            conn.execute(
                "UPDATE quotes SET status = 'approved', submitted_at = now(), submit_note = %s, "
                "decided_by = %s, decided_at = now(), decision_note = '', valid_until = %s, "
                "updated_at = now() WHERE id = %s",
                (note, user["id"], today + timedelta(days=_valid_days(conn)), row["id"]),
            )
            audit(conn, user["tenant_id"], user["id"], "quote.finalized", row["id"], note=note)
    return quotes.get(conn, user, row["id"])


def _new_discounts(discounts: dict | None, lines: list[dict]) -> dict[int, Decimal]:
    """{posisi: diskon} dari manajer. Posisi yang tidak disebut memakai diskon lama."""
    changed = {}
    positions = {line["position"] for line in lines}
    for key, value in (discounts or {}).items():
        try:
            position, pct = int(key), Decimal(str(value))
        except (TypeError, ValueError, InvalidOperation) as e:
            raise AppError(400, "Diskon tidak valid") from e
        if position not in positions:
            raise AppError(400, f"Baris {position} tidak ada")
        if not Decimal(0) <= pct <= Decimal(100) or pct != pct.quantize(Decimal("0.01")):
            raise AppError(400, f"Baris {position}: diskon harus 0–100 dengan maksimal dua angka desimal")
        changed[position] = pct
    return changed


def approve(conn, user: dict, quote_id, discounts: dict | None = None, note: str | None = None,
            today: date | None = None) -> dict:
    if not allowed(user, "approve"):
        raise AppError(403, "Hanya manajer atau owner yang bisa menyetujui")
    today = today or date.today()
    note = _reason(note, "Catatan", required=False)
    with as_tenant(conn, user["tenant_id"]):
        row = _locked(conn, user, quote_id)
        if row["status"] != "pending_approval":
            raise AppError(409, "Penawaran ini tidak sedang menunggu persetujuan")
        lines = quotes.lines_for(conn, row["id"])
        changed = {p: d for p, d in _new_discounts(discounts, lines).items()
                   if d != Decimal(str(next(l for l in lines if l["position"] == p)["extra_discount_pct"]))}
        changes = []
        if not changed and row["check_status"] == "rejected":  # aturan berubah setelah diajukan
            raise AppError(400, "Aturan perusahaan berubah dan ada baris yang kini melanggar. "
                                "Kurangi diskonnya atau tolak penawaran ini.")
        if changed:
            new_lines = [{"product_id": l["product_id"], "qty": l["qty"],
                          "discount_pct": changed.get(l["position"], l["extra_discount_pct"])} for l in lines]
            # Dihitung ulang sebagai pemutus: batas manajer berlaku, harga produk terbaru dipakai.
            result = quotes._price(conn, user, row["customer_id"], new_lines)
            quotes._reject_if_blocked(result)
            s = result["summary"]
            quotes._write_lines(conn, user["tenant_id"], row["id"], result["lines"])
            conn.execute(
                "UPDATE quotes SET check_status = %s, gross_total = %s, discount_total = %s, total = %s "
                "WHERE id = %s",
                (s["status"], s["gross_total"], s["discount_total"], s["total"], row["id"]),
            )
            changes = [
                {"position": p, "product": next(l["name"] for l in lines if l["position"] == p),
                 "from": float(next(l["extra_discount_pct"] for l in lines if l["position"] == p)), "to": float(d)}
                for p, d in sorted(changed.items())
            ]
        conn.execute(
            "UPDATE quotes SET status = 'approved', decided_by = %s, decided_at = now(), decision_note = %s, "
            "valid_until = %s, updated_at = now() WHERE id = %s",
            (user["id"], note, today + timedelta(days=_valid_days(conn)), row["id"]),
        )
        audit(conn, user["tenant_id"], user["id"], "quote.approved", row["id"], note=note, changes=changes)
    return quotes.get(conn, user, row["id"])


def reject(conn, user: dict, quote_id, note: str | None) -> dict:
    if not allowed(user, "approve"):
        raise AppError(403, "Hanya manajer atau owner yang bisa menolak")
    note = _reason(note, "Alasan penolakan", required=True)
    with as_tenant(conn, user["tenant_id"]):
        row = _locked(conn, user, quote_id)
        if row["status"] != "pending_approval":
            raise AppError(409, "Penawaran ini tidak sedang menunggu persetujuan")
        conn.execute(
            "UPDATE quotes SET status = 'rejected', decided_by = %s, decided_at = now(), decision_note = %s, "
            "updated_at = now() WHERE id = %s",
            (user["id"], note, row["id"]),
        )
        audit(conn, user["tenant_id"], user["id"], "quote.rejected", row["id"], note=note)
    return quotes.get(conn, user, row["id"])


def share(conn, user: dict, quote_id) -> dict:
    """Buat (atau pakai ulang) link pelanggan dan tandai penawaran terkirim."""
    quotes._require_quote(user)
    with as_tenant(conn, user["tenant_id"]):
        row = _locked(conn, user, quote_id)
        if not quotes.actions(row, user)["can_share"]:
            raise AppError(409, "Hanya penawaran yang sudah disetujui yang bisa dibagikan")
        if not row["share_token"]:
            conn.execute(
                "UPDATE quotes SET share_token = %s, status = 'sent', sent_at = now(), updated_at = now() "
                "WHERE id = %s",
                (secrets.token_urlsafe(32), row["id"]),
            )
            audit(conn, user["tenant_id"], user["id"], "quote.shared", row["id"])
    return quotes.get(conn, user, row["id"])


# ---------------------------------------------------------------- antrian persetujuan

def queue(conn, user: dict) -> list[dict]:
    """Penawaran menunggu persetujuan, lengkap dengan bahan keputusan."""
    if not allowed(user, "approve"):
        raise AppError(403, "Hanya manajer atau owner yang bisa melihat antrian persetujuan")
    with as_tenant(conn, user["tenant_id"]):
        rows = conn.execute(
            "SELECT q.*, c.name AS customer_name, c.type AS customer_type, c.city AS customer_city, "
            "u.name AS sales_name, u.role AS sales_role FROM quotes q "
            "JOIN customers c ON c.id = q.customer_id JOIN users u ON u.id = q.sales_id "
            "WHERE q.status = 'pending_approval' ORDER BY q.submitted_at, q.id"
        ).fetchall()
        out = []
        for row in rows:
            lines = quotes.lines_for(conn, row["id"])
            history = conn.execute(
                "SELECT count(*) AS invoices, coalesce(sum(total), 0) AS total, max(invoice_date) AS last "
                "FROM invoices WHERE customer_id = %s AND invoice_date >= current_date - 365",
                (row["customer_id"],),
            ).fetchone()
            out.append({
                **quotes._quote_json(dict(row), user),
                "margin_pct": quotes.margin_pct(lines, row["total"]),
                "max_discount_pct": max((l["extra_discount_pct"] for l in lines), default=0),
                "line_count": len(lines),
                "customer_history": {
                    "invoices": history["invoices"], "total": history["total"],
                    "last_invoice": history["last"].isoformat() if history["last"] else None,
                },
            })
    return out


def pending_count(conn, user: dict) -> int:
    if not allowed(user, "approve"):
        return 0
    with as_tenant(conn, user["tenant_id"]):
        return conn.execute("SELECT count(*) AS n FROM quotes WHERE status = 'pending_approval'").fetchone()["n"]


# ---------------------------------------------------------------- link pelanggan

DOCUMENT_STATUSES = ("approved", "sent", "expired")


def _document(conn, quote_id) -> dict | None:
    """Isi dokumen penawaran untuk pelanggan. Dipanggil di dalam as_tenant.

    Hanya data yang pantas dilihat pelanggan: tanpa harga pokok, margin, status cek, atau catatan internal.
    """
    row = conn.execute(
        "SELECT q.number, q.status, q.valid_until, q.note, q.gross_total, q.discount_total, q.total, "
        "q.decided_at, q.viewed_at, c.name AS customer_name, c.city AS customer_city, "
        "u.name AS sales_name, u.email AS sales_email, t.name AS company FROM quotes q "
        "JOIN customers c ON c.id = q.customer_id JOIN users u ON u.id = q.sales_id "
        "JOIN tenants t ON t.id = q.tenant_id WHERE q.id = %s",
        (quote_id,),
    ).fetchone()
    if not row:
        return None
    lines = quotes.lines_for(conn, quote_id)
    return {
        "company": row["company"],
        "number": row["number"],
        "status": row["status"],
        "valid_until": row["valid_until"].isoformat(),
        "approved_at": row["decided_at"].date().isoformat() if row["decided_at"] else None,
        "viewed_at": row["viewed_at"],
        "customer": {"name": row["customer_name"], "city": row["customer_city"]},
        "sales": {"name": row["sales_name"], "email": row["sales_email"]},
        "note": row["note"],
        "gross_total": row["gross_total"],
        "discount_total": row["discount_total"],
        "total": row["total"],
        "lines": [
            {k: l[k] for k in ("sku", "name", "unit", "unit_content", "qty", "base_price", "tier_name",
                               "tier_discount_pct", "extra_discount_pct", "unit_price", "line_total")}
            for l in lines
        ],
    }


def internal_pdf_data(conn, user: dict, quote_id) -> dict:
    """PDF untuk diunduh tim. Hanya penawaran yang sudah disetujui."""
    quotes._require_quote(user)
    with as_tenant(conn, user["tenant_id"]):
        row = quotes._find(conn, user, quote_id)
        if row["status"] not in DOCUMENT_STATUSES:
            raise AppError(409, "PDF tersedia setelah penawaran disetujui")
        doc = _document(conn, row["id"])
    doc.pop("viewed_at")
    return doc


def public_quote(conn, token: str, count_view: bool = True) -> dict:
    """Penawaran untuk pelanggan lewat link, tanpa login."""
    if not token or len(token) > 64:
        raise AppError(404, "Penawaran tidak ditemukan")
    # Kode platform: tenant belum diketahui, jadi dicari dari token sebagai pemilik tabel.
    found = conn.execute("SELECT tenant_id, id FROM quotes WHERE share_token = %s", (token,)).fetchone()
    if not found:
        raise AppError(404, "Penawaran tidak ditemukan")
    with as_tenant(conn, found["tenant_id"]):
        quotes.expire(conn)
        doc = _document(conn, found["id"])
        if not doc or doc["status"] not in ("sent", "expired"):
            raise AppError(404, "Penawaran tidak ditemukan")
        if count_view and doc["viewed_at"] is None:
            conn.execute("UPDATE quotes SET viewed_at = now() WHERE id = %s", (found["id"],))
            audit(conn, found["tenant_id"], None, "quote.viewed", found["id"])
    doc.pop("viewed_at")
    return doc
