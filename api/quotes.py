"""Draf penawaran: hitung, simpan, ubah, hapus. Semua angka berasal dari pricing.py.

Aturan akses:
  * Sales hanya bisa memakai pelanggannya sendiri dan melihat penawarannya sendiri.
  * Owner dan manajer melihat semua penawaran tenant. Diskon sampai batas manajer masih dalam
    wewenang mereka, jadi penawaran yang mereka buat tidak perlu persetujuan.
  * Baris yang melanggar aturan (diskon di atas batas manajer atau di bawah margin minimum)
    tidak bisa disimpan sama sekali.
"""

from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from auth import AppError, allowed
from catalog import customer_scope
from db import as_tenant
from psycopg.types.json import Jsonb
from pricing import Rules, Tier, price_line, summarize

MAX_LINES = 100
MAX_QTY = 1_000_000
MAX_NOTE = 1000
APPROVER_ROLES = ("owner", "manager")
EDITABLE = ("draft", "rejected")


def audit(conn, tenant_id, user_id, action: str, quote_id: int, **detail) -> None:
    """Catat satu langkah penawaran. Dipanggil di dalam as_tenant."""
    conn.execute(
        "INSERT INTO audit_log (tenant_id, user_id, action, detail) VALUES (%s, %s, %s, %s)",
        (tenant_id, user_id, action, Jsonb({"quote_id": quote_id, **detail})),
    )


def expire(conn) -> None:
    """Penawaran disetujui atau terkirim yang lewat masa berlaku menjadi kedaluwarsa.

    Dipanggil di dalam as_tenant sebelum membaca, jadi tidak perlu tugas terjadwal.
    """
    conn.execute(
        "UPDATE quotes SET status = 'expired', updated_at = now() "
        "WHERE status IN ('approved', 'sent') AND valid_until < current_date"
    )


def _require_quote(user: dict) -> None:
    if not allowed(user, "quote"):
        raise AppError(403, "Tidak punya akses ke penawaran")


def _context(conn) -> tuple[Rules, list[Tier], int]:
    settings = conn.execute(
        "SELECT sales_discount_max, manager_discount_max, min_margin_pct, quote_valid_days "
        "FROM tenant_settings"
    ).fetchone()
    if not settings:
        raise AppError(500, "Pengaturan perusahaan belum lengkap")
    tiers = [
        Tier(t["name"], t["min_qty"], t["discount_pct"])
        for t in conn.execute("SELECT name, min_qty, discount_pct FROM price_tiers").fetchall()
    ]
    rules = Rules(settings["sales_discount_max"], settings["manager_discount_max"], settings["min_margin_pct"])
    return rules, tiers, settings["quote_valid_days"]


def _clean_lines(lines: list[dict]) -> list[tuple[int, int, Decimal]]:
    if not lines:
        raise AppError(400, "Tambahkan minimal satu produk")
    if len(lines) > MAX_LINES:
        raise AppError(400, f"Maksimal {MAX_LINES} baris per penawaran")
    clean = []
    for number, line in enumerate(lines, start=1):
        try:
            product_id = int(line["product_id"])
            qty = int(line["qty"])
            discount = Decimal(str(line.get("discount_pct") or 0))
        except (KeyError, TypeError, ValueError, InvalidOperation) as e:
            raise AppError(400, f"Baris {number}: produk, jumlah, atau diskon tidak valid") from e
        if not 1 <= qty <= MAX_QTY:
            raise AppError(400, f"Baris {number}: jumlah harus 1 sampai {MAX_QTY:,}".replace(",", "."))
        if not Decimal(0) <= discount <= Decimal(100) or discount != discount.quantize(Decimal("0.01")):
            raise AppError(400, f"Baris {number}: diskon harus 0–100 dengan maksimal dua angka desimal")
        clean.append((product_id, qty, discount))
    return clean


def _customer(conn, user: dict, customer_id) -> dict:
    scope, params = customer_scope(user)
    try:
        customer_id = int(customer_id)
    except (TypeError, ValueError) as e:
        raise AppError(400, "Pilih pelanggan") from e
    row = conn.execute(
        "SELECT c.id, c.name, c.type, c.city FROM customers c "
        f"WHERE {scope} AND c.id = %s",
        (*params, customer_id),
    ).fetchone()
    if not row:
        raise AppError(404, "Pelanggan tidak ditemukan")
    return dict(row)


def _price(conn, user: dict, customer_id, lines: list[dict]) -> dict:
    """Hitung penawaran di dalam transaksi as_tenant yang sudah terbuka."""
    clean = _clean_lines(lines)
    customer = _customer(conn, user, customer_id)
    rules, tiers, valid_days = _context(conn)
    ids = sorted({product_id for product_id, _, _ in clean})
    products = {
        r["id"]: r for r in conn.execute(
            "SELECT id, sku, name, unit, unit_content, cost_price, base_price, active "
            "FROM products WHERE id = ANY(%s)", (ids,)
        ).fetchall()
    }
    priced = []
    for number, (product_id, qty, discount) in enumerate(clean, start=1):
        product = products.get(product_id)
        if not product or not product["active"]:
            raise AppError(400, f"Baris {number}: produk tidak ditemukan atau tidak aktif")
        result = price_line(
            base_price=product["base_price"], cost_price=product["cost_price"], qty=qty,
            extra_discount_pct=discount, tiers=tiers, rules=rules,
        )
        priced.append({
            **result,
            "product_id": product_id,
            "sku": product["sku"],
            "name": product["name"],
            "unit": product["unit"],
            "unit_content": product["unit_content"],
            "unit_cost": product["cost_price"],
        })
    summary = summarize(priced)
    return {
        "customer": customer,
        "lines": priced,
        "summary": summary,
        "needs_approval": summary["status"] == "approval" and user["role"] not in APPROVER_ROLES,
        "valid_days": valid_days,
    }


MARGIN_REASON_FOR_SALES = "Harga setelah diskon di bawah batas harga minimum perusahaan. Kurangi diskonnya."


def _hide_floor(line: dict) -> dict:
    """Alasan "di bawah margin" menyebut harga terendah, yang bisa dipakai menebak harga pokok."""
    if line["status"] == "rejected" and "margin" in line.get("reason", ""):
        return {**line, "reason": MARGIN_REASON_FOR_SALES}
    return line


def _public(result: dict, user: dict) -> dict:
    """Harga pokok, margin, dan harga terendah hanya untuk owner dan manajer."""
    if allowed(user, "manage_catalog"):
        return result
    lines = [_hide_floor({k: v for k, v in line.items() if k not in ("unit_cost", "margin_pct", "min_unit_price")})
             for line in result["lines"]]
    summary = {k: v for k, v in result["summary"].items() if k != "margin_pct"}
    return {**result, "lines": lines, "summary": summary}


def preview(conn, user: dict, customer_id, lines: list[dict]) -> dict:
    _require_quote(user)
    with as_tenant(conn, user["tenant_id"]):
        return _public(_price(conn, user, customer_id, lines), user)


def _reject_if_blocked(result: dict) -> None:
    blocked = [f"Baris {i}: {line['reason']}" for i, line in enumerate(result["lines"], start=1)
               if line["status"] == "rejected"]
    if blocked:
        raise AppError(400, "Penawaran belum bisa disimpan. " + " ".join(blocked))


def _clean_note(note: str | None) -> str:
    note = (note or "").strip()
    if len(note) > MAX_NOTE:
        raise AppError(400, f"Catatan maksimal {MAX_NOTE} karakter")
    return note


def _next_number(conn, tenant_id, today: date) -> str:
    # Kunci per tenant supaya dua penawaran yang dibuat bersamaan tidak mendapat nomor sama.
    conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"quote-number:{tenant_id}",))
    prefix = f"PN-{today:%y%m}-"
    count = conn.execute(
        "SELECT count(*) AS n FROM quotes WHERE number LIKE %s", (prefix + "%",)
    ).fetchone()["n"]
    return f"{prefix}{count + 1:04d}"


def _write_lines(conn, tenant_id, quote_id, lines: list[dict]) -> None:
    conn.execute("DELETE FROM quote_lines WHERE quote_id = %s", (quote_id,))
    with conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO quote_lines (tenant_id, quote_id, position, product_id, qty, base_price, "
            "unit_cost, tier_name, tier_discount_pct, extra_discount_pct, unit_price, line_total, "
            "check_status, check_reason) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            [
                (tenant_id, quote_id, position, l["product_id"], l["qty"], l["base_price"], l["unit_cost"],
                 l["tier_name"], l["tier_discount_pct"], l["extra_discount_pct"], l["unit_price"],
                 l["line_total"], l["status"], l["reason"])
                for position, l in enumerate(lines, start=1)
            ],
        )


def create(conn, user: dict, customer_id, lines: list[dict], note: str | None = None,
           today: date | None = None) -> dict:
    """Simpan draf baru. Baris yang melanggar aturan menggagalkan penyimpanan."""
    _require_quote(user)
    today = today or date.today()
    note = _clean_note(note)
    with as_tenant(conn, user["tenant_id"]):
        result = _price(conn, user, customer_id, lines)
        _reject_if_blocked(result)
        s = result["summary"]
        quote_id = conn.execute(
            "INSERT INTO quotes (tenant_id, number, customer_id, sales_id, check_status, note, "
            "valid_until, gross_total, discount_total, total) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (user["tenant_id"], _next_number(conn, user["tenant_id"], today), result["customer"]["id"],
             user["id"], s["status"], note, today + timedelta(days=result["valid_days"]),
             s["gross_total"], s["discount_total"], s["total"]),
        ).fetchone()["id"]
        _write_lines(conn, user["tenant_id"], quote_id, result["lines"])
        via = {"note": "Dibuat lewat kunci API (MCP)"} if user.get("via_key") else {}
        audit(conn, user["tenant_id"], user["id"], "quote.created", quote_id, **via)
    return get(conn, user, quote_id)


def _editable(conn, user: dict, quote_id) -> dict:
    row = _find(conn, user, quote_id)
    if row["status"] not in EDITABLE:
        raise AppError(409, "Hanya draf atau penawaran yang ditolak yang bisa diubah")
    if user["role"] == "sales" and str(row["sales_id"]) != str(user["id"]):
        raise AppError(404, "Penawaran tidak ditemukan")
    return row


def update(conn, user: dict, quote_id, customer_id, lines: list[dict], note: str | None = None,
           today: date | None = None) -> dict:
    """Ganti isi draf. Harga dihitung ulang dari harga produk saat ini."""
    _require_quote(user)
    today = today or date.today()
    note = _clean_note(note)
    with as_tenant(conn, user["tenant_id"]):
        row = _editable(conn, user, quote_id)
        result = _price(conn, user, customer_id, lines)
        _reject_if_blocked(result)
        s = result["summary"]
        conn.execute(
            "UPDATE quotes SET customer_id = %s, check_status = %s, note = %s, valid_until = %s, "
            "gross_total = %s, discount_total = %s, total = %s, status = 'draft', submitted_at = NULL, "
            "updated_at = now() WHERE id = %s",
            (result["customer"]["id"], s["status"], note, today + timedelta(days=result["valid_days"]),
             s["gross_total"], s["discount_total"], s["total"], row["id"]),
        )
        _write_lines(conn, user["tenant_id"], row["id"], result["lines"])
        audit(conn, user["tenant_id"], user["id"],
              "quote.revised" if row["status"] == "rejected" else "quote.updated", row["id"])
    return get(conn, user, row["id"])


def delete(conn, user: dict, quote_id) -> None:
    _require_quote(user)
    with as_tenant(conn, user["tenant_id"]):
        row = _editable(conn, user, quote_id)
        if row["status"] != "draft":
            raise AppError(409, "Hanya draf yang bisa dihapus")
        conn.execute("DELETE FROM quotes WHERE id = %s", (row["id"],))


def _scope(user: dict) -> tuple[str, tuple]:
    if user["role"] == "sales":
        return "q.sales_id = %s", (user["id"],)
    return "true", ()


def _find(conn, user: dict, quote_id) -> dict:
    scope, params = _scope(user)
    try:
        quote_id = int(quote_id)
    except (TypeError, ValueError) as e:
        raise AppError(404, "Penawaran tidak ditemukan") from e
    expire(conn)
    row = conn.execute(
        "SELECT q.*, c.name AS customer_name, c.type AS customer_type, c.city AS customer_city, "
        "u.name AS sales_name, u.role AS sales_role, d.name AS decided_by_name "
        "FROM quotes q JOIN customers c ON c.id = q.customer_id "
        "JOIN users u ON u.id = q.sales_id LEFT JOIN users d ON d.id = q.decided_by "
        f"WHERE {scope} AND q.id = %s",
        (*params, quote_id),
    ).fetchone()
    if not row:
        raise AppError(404, "Penawaran tidak ditemukan")
    return dict(row)


def _iso(value):
    return value.isoformat() if value else None


def actions(row: dict, user: dict) -> dict:
    """Tombol yang boleh ditampilkan. Server tetap memeriksa ulang setiap aksi."""
    mine = str(row["sales_id"]) == str(user["id"])
    owner_of = mine or user["role"] in APPROVER_ROLES
    status = row["status"]
    return {
        "can_edit": status in EDITABLE and owner_of,
        "can_delete": status == "draft" and owner_of,
        "can_submit": status == "draft" and owner_of,
        "can_decide": status == "pending_approval" and allowed(user, "approve"),
        "can_share": status in ("approved", "sent") and owner_of,
    }


def _quote_json(row: dict, user: dict) -> dict:
    needs_approval = row["check_status"] == "approval" and row.get("sales_role", "sales") == "sales"
    quote = {
        "id": row["id"],
        "number": row["number"],
        "status": row["status"],
        "check_status": row["check_status"],
        "needs_approval": needs_approval,
        "customer": {"id": row["customer_id"], "name": row["customer_name"],
                     "type": row.get("customer_type"), "city": row.get("customer_city")},
        "sales": {"id": str(row["sales_id"]), "name": row["sales_name"]},
        "note": row.get("note", ""),
        "valid_until": row["valid_until"].isoformat(),
        "gross_total": row["gross_total"],
        "discount_total": row["discount_total"],
        "total": row["total"],
        "created_at": row["created_at"].isoformat(),
        "submitted_at": _iso(row.get("submitted_at")),
        "submit_note": row.get("submit_note", ""),
        "decided_at": _iso(row.get("decided_at")),
        "decided_by": row.get("decided_by_name"),
        "decision_note": row.get("decision_note", ""),
        "sent_at": _iso(row.get("sent_at")),
        "viewed_at": _iso(row.get("viewed_at")),
        **actions(row, user),
    }
    if row.get("share_token") and quote["can_share"]:
        quote["share_path"] = f"/p/{row['share_token']}"
    return quote


def lines_for(conn, quote_id) -> list[dict]:
    """Baris penawaran tersimpan. Dipanggil di dalam as_tenant."""
    rows = conn.execute(
        "SELECT l.position, l.product_id, p.sku, p.name, p.unit, p.unit_content, l.qty, l.base_price, "
        "l.unit_cost, l.tier_name, l.tier_discount_pct, l.extra_discount_pct, l.unit_price, "
        "l.line_total, l.check_status AS status, l.check_reason AS reason "
        "FROM quote_lines l JOIN products p ON p.id = l.product_id "
        "WHERE l.quote_id = %s ORDER BY l.position",
        (quote_id,),
    ).fetchall()
    return [{**r, "tier_discount_pct": float(r["tier_discount_pct"]),
             "extra_discount_pct": float(r["extra_discount_pct"])} for r in rows]


def margin_pct(lines: list[dict], total: int) -> float | None:
    if not total:
        return None
    cost = sum(line["unit_cost"] * line["qty"] for line in lines)
    return round((total - cost) / total * 100, 2)


def get(conn, user: dict, quote_id) -> dict:
    _require_quote(user)
    show_cost = allowed(user, "manage_catalog")
    with as_tenant(conn, user["tenant_id"]):
        row = _find(conn, user, quote_id)
        lines = lines_for(conn, row["id"])
        history = conn.execute(
            "SELECT a.action, a.detail, a.created_at, u.name AS user_name FROM audit_log a "
            "LEFT JOIN users u ON u.id = a.user_id "
            "WHERE a.action LIKE 'quote.%%' AND a.detail->>'quote_id' = %s ORDER BY a.created_at, a.id",
            (str(row["id"]),),
        ).fetchall()
    quote = _quote_json(row, user)
    if show_cost:
        quote["margin_pct"] = margin_pct(lines, row["total"])
    else:
        lines = [_hide_floor({k: v for k, v in line.items() if k != "unit_cost"}) for line in lines]
    quote["history"] = [
        {"action": h["action"], "user": h["user_name"], "at": h["created_at"].isoformat(),
         "note": (h["detail"] or {}).get("note", ""), "changes": (h["detail"] or {}).get("changes", [])}
        for h in history
    ]
    return {**quote, "lines": lines}


def list_quotes(conn, user: dict, limit: int = 200) -> list[dict]:
    _require_quote(user)
    scope, params = _scope(user)
    with as_tenant(conn, user["tenant_id"]):
        expire(conn)
        rows = conn.execute(
            "SELECT q.*, c.name AS customer_name, c.type AS customer_type, c.city AS customer_city, "
            "u.name AS sales_name, u.role AS sales_role FROM quotes q "
            "JOIN customers c ON c.id = q.customer_id JOIN users u ON u.id = q.sales_id "
            f"WHERE {scope} ORDER BY q.created_at DESC, q.id DESC LIMIT %s",
            (*params, max(1, min(limit, 500))),
        ).fetchall()
    return [_quote_json(dict(r), user) for r in rows]
