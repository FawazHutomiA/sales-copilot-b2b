"""Import data penjualan (faktur) dan target sales dari CSV, sumber angka untuk analitik.

Sama seperti import katalog: semua-atau-tidak-sama-sekali, dengan daftar baris yang salah.
Faktur dengan nomor yang sudah ada diganti seluruhnya, jadi file yang sama aman diimport ulang.
Harga pokok per baris diambil dari katalog saat import (dipakai untuk margin).
"""

import re
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from auth import AppError, normalize_email
from catalog import COLUMN_LABEL, _audit, _raise_if_errors, _require, _text, parse_money, read_csv
from db import as_tenant, refresh_stats

INVOICE_COLUMNS = {
    "number": ("nomor_faktur", "no_faktur", "faktur", "nomor"),
    "date": ("tanggal", "tgl", "tanggal_faktur"),
    "customer": ("pelanggan", "nama_pelanggan", "customer"),
    "city": ("kota",),
    "sales_email": ("email_sales", "sales"),
    "sku": ("sku", "kode", "kode_produk"),
    "qty": ("jumlah", "qty", "kuantitas"),
    "unit_price": ("harga_satuan", "harga"),
    "discount": ("diskon_persen", "diskon"),
}
INVOICE_REQUIRED = ("number", "date", "customer", "sku", "qty", "unit_price")

TARGET_COLUMNS = {
    "month": ("bulan", "periode"),
    "sales_email": ("email_sales", "sales", "email"),
    "amount": ("target", "nilai_target"),
}
TARGET_REQUIRED = ("month", "sales_email", "amount")

COLUMN_LABEL.update({"number": "nomor_faktur", "date": "tanggal", "customer": "pelanggan", "qty": "jumlah",
                     "unit_price": "harga_satuan", "month": "bulan", "sales_email": "email_sales",
                     "amount": "target"})

DATE_FORMATS = (
    (re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})$"), (1, 2, 3)),
    (re.compile(r"^(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})$"), (3, 2, 1)),
)
MONTH = re.compile(r"^(\d{4})-(\d{1,2})(?:-01)?$|^(\d{1,2})[/-](\d{4})$")


def parse_date(value: str) -> date | None:
    """'2026-11-05' atau '05/11/2026' (hari/bulan/tahun)."""
    for pattern, (y, m, d) in DATE_FORMATS:
        match = pattern.match(value.strip())
        if match:
            try:
                return date(int(match.group(y)), int(match.group(m)), int(match.group(d)))
            except ValueError:
                return None
    return None


def parse_month(value: str) -> date | None:
    """'2026-11', '2026-11-01', atau '11/2026' → tanggal 1 bulan itu."""
    match = MONTH.match(value.strip())
    if not match:
        return None
    year, month = (match.group(1), match.group(2)) if match.group(1) else (match.group(4), match.group(3))
    try:
        return date(int(year), int(month), 1)
    except ValueError:
        return None


def _members(conn) -> dict:
    return {r["email"]: r["id"] for r in conn.execute("SELECT id, email FROM users WHERE NOT disabled").fetchall()}


def import_invoices(conn, user: dict, text: str, today: date | None = None) -> dict:
    """Satu baris CSV = satu item faktur. Baris dengan nomor_faktur sama digabung jadi satu faktur."""
    _require(user, "manage_catalog", "Hanya owner atau manajer yang bisa mengimpor penjualan")
    today = today or date.today()
    rows = read_csv(text, INVOICE_COLUMNS, INVOICE_REQUIRED)
    with as_tenant(conn, user["tenant_id"]):
        members = _members(conn)
        products = {r["sku"].lower(): r for r in conn.execute("SELECT id, sku, cost_price FROM products").fetchall()}
        customers: dict = {}
        for r in conn.execute("SELECT id, name, city, sales_id FROM customers").fetchall():
            customers.setdefault(r["name"].lower(), []).append(r)

    errors, invoices = [], {}
    for row, v in rows:
        number = _text(v["number"], "Nomor faktur", errors, row, 40)
        day = parse_date(v["date"])
        if not day:
            errors.append({"row": row, "message": f"Tanggal '{v['date']}' tidak valid. Pakai 2026-11-05 atau 05/11/2026."})
        elif day > today:
            errors.append({"row": row, "message": "Tanggal faktur tidak boleh di masa depan."})
        customer = None
        matches = customers.get(v["customer"].lower(), [])
        city = v.get("city", "").lower()
        if city:
            matches = [c for c in matches if c["city"].lower() == city]
        if not v["customer"]:
            errors.append({"row": row, "message": "Pelanggan wajib diisi."})
        elif not matches:
            errors.append({"row": row, "message": f"Pelanggan {v['customer']} belum ada. Import pelanggan dulu."})
        elif len(matches) > 1:
            errors.append({"row": row, "message": f"Ada beberapa pelanggan bernama {v['customer']}; isi kolom kota."})
        else:
            customer = matches[0]
        product = products.get(v["sku"].lower())
        if not product:
            errors.append({"row": row, "message": f"SKU {v['sku'] or '(kosong)'} belum ada di katalog."})
        qty = int(v["qty"]) if v["qty"].isdigit() and 0 < int(v["qty"]) <= 1_000_000 else None
        if qty is None:
            errors.append({"row": row, "message": "Jumlah harus bilangan bulat positif."})
        price = parse_money(v["unit_price"])
        if price is None:
            errors.append({"row": row, "message": "harga_satuan harus angka rupiah."})
        try:
            discount = Decimal((v.get("discount") or "0").replace(",", ".").rstrip("%") or "0")
            if not Decimal(0) <= discount <= Decimal(100):
                raise InvalidOperation
        except InvalidOperation:
            discount = None
            errors.append({"row": row, "message": "diskon_persen harus 0 sampai 100."})
        sales_id = customer["sales_id"] if customer else None
        email = v.get("sales_email", "")
        if email:
            try:
                sales_id = members[normalize_email(email)]
            except (AppError, KeyError):
                errors.append({"row": row, "message": f"email_sales {email} bukan anggota aktif tim."})
        if not (number and day and customer and product and qty and price is not None and discount is not None):
            continue
        invoice = invoices.setdefault(number, {"date": day, "customer": customer["id"], "sales": sales_id,
                                               "lines": [], "row": row})
        if (invoice["date"], invoice["customer"]) != (day, customer["id"]):
            errors.append({"row": row, "message": f"Faktur {number} punya tanggal atau pelanggan berbeda dengan baris {invoice['row']}."})
            continue
        total = int((Decimal(price) * qty * (100 - discount) / 100).quantize(Decimal(1), ROUND_HALF_UP))
        invoice["lines"].append((product["id"], qty, price, product["cost_price"], discount, total))
    _raise_if_errors(errors)

    created = replaced = 0
    with as_tenant(conn, user["tenant_id"]):
        for number, inv in invoices.items():
            old = conn.execute("DELETE FROM invoices WHERE number = %s RETURNING id", (number,)).fetchone()
            replaced += 1 if old else 0
            created += 0 if old else 1
            invoice_id = conn.execute(
                "INSERT INTO invoices (tenant_id, number, customer_id, sales_id, invoice_date, total) "
                "VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
                (user["tenant_id"], number, inv["customer"], inv["sales"], inv["date"],
                 sum(line[-1] for line in inv["lines"])),
            ).fetchone()["id"]
            with conn.cursor() as cur:
                cur.executemany(
                    "INSERT INTO invoice_lines (tenant_id, invoice_id, product_id, qty, unit_price, unit_cost, "
                    "discount_pct, line_total) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                    [(user["tenant_id"], invoice_id, *line) for line in inv["lines"]],
                )
        _audit(conn, user, "invoices.imported", {"created": created, "replaced": replaced, "rows": len(rows)})
    refresh_stats(conn, "invoices", "invoice_lines")
    return {"created": created, "updated": replaced}


def import_targets(conn, user: dict, text: str) -> dict:
    """Target penjualan bulanan per sales. Bulan dan sales yang sama diperbarui."""
    _require(user, "manage_catalog", "Hanya owner atau manajer yang bisa mengimpor target")
    rows = read_csv(text, TARGET_COLUMNS, TARGET_REQUIRED)
    with as_tenant(conn, user["tenant_id"]):
        members = _members(conn)
    errors, clean, seen = [], [], {}
    for row, v in rows:
        month = parse_month(v["month"])
        if not month:
            errors.append({"row": row, "message": f"Bulan '{v['month']}' tidak valid. Pakai 2026-11 atau 11/2026."})
        sales_id = None
        try:
            sales_id = members[normalize_email(v["sales_email"])]
        except (AppError, KeyError):
            errors.append({"row": row, "message": f"email_sales {v['sales_email'] or '(kosong)'} bukan anggota aktif tim."})
        amount = parse_money(v["amount"])
        if amount is None:
            errors.append({"row": row, "message": "target harus angka rupiah."})
        if month and sales_id:
            key = (month, sales_id)
            if key in seen:
                errors.append({"row": row, "message": f"Target {v['sales_email']} bulan {month:%Y-%m} sudah ada di baris {seen[key]}."})
            seen[key] = row
        clean.append((month, sales_id, amount))
    _raise_if_errors(errors)

    created = updated = 0
    with as_tenant(conn, user["tenant_id"]):
        for month, sales_id, amount in clean:
            row = conn.execute(
                "INSERT INTO sales_targets (tenant_id, sales_id, month, amount) VALUES (%s, %s, %s, %s) "
                "ON CONFLICT (tenant_id, sales_id, month) DO UPDATE SET amount = EXCLUDED.amount "
                "RETURNING (xmax = 0) AS inserted",
                (user["tenant_id"], sales_id, month, amount),
            ).fetchone()
            created += 1 if row["inserted"] else 0
            updated += 0 if row["inserted"] else 1
        _audit(conn, user, "targets.imported", {"created": created, "updated": updated})
    refresh_stats(conn, "sales_targets")
    return {"created": created, "updated": updated}
