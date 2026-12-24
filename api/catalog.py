"""Katalog produk dan pelanggan: daftar dan import CSV. Semua query berjalan di bawah RLS.

Import bersifat semua-atau-tidak-sama-sekali: jika ada satu baris salah, tidak ada yang disimpan
dan pengguna menerima daftar baris yang perlu diperbaiki. File dari Excel berbahasa Indonesia
biasanya memakai titik koma, jadi pemisah koma dan titik koma sama-sama diterima.
"""

import csv
import io
import re

from psycopg.types.json import Jsonb

from auth import AppError, allowed, normalize_email
from db import as_tenant, refresh_stats

MAX_CSV_BYTES = 2_000_000
MAX_ROWS = 5000
MAX_ERRORS = 50
MONEY = re.compile(r"^\d{1,3}([.,]\d{3})+$|^\d+$")

PRODUCT_COLUMNS = {
    "sku": ("sku", "kode", "kode_produk"),
    "name": ("nama", "nama_produk", "produk"),
    "category": ("kategori",),
    "unit": ("satuan",),
    "unit_content": ("isi", "isi_satuan"),
    "cost_price": ("harga_pokok", "hpp", "modal"),
    "base_price": ("harga_dasar", "harga", "harga_jual"),
    "stock": ("stok",),
}
PRODUCT_REQUIRED = ("sku", "name", "category", "unit", "cost_price", "base_price")

CUSTOMER_COLUMNS = {
    "name": ("nama", "nama_pelanggan", "pelanggan"),
    "type": ("tipe", "jenis", "tipe_pelanggan"),
    "city": ("kota",),
    "region": ("wilayah", "area"),
    "sales_email": ("email_sales", "sales"),
}
CUSTOMER_REQUIRED = ("name", "type", "region")

COLUMN_LABEL = {
    "sku": "sku", "name": "nama", "category": "kategori", "unit": "satuan", "cost_price": "harga_pokok",
    "base_price": "harga_dasar", "term": "istilah", "meaning": "arti", "type": "tipe", "region": "wilayah",
}


class CsvImportError(AppError):
    """Import ditolak; `errors` berisi daftar {row, message}."""

    def __init__(self, message: str, errors: list[dict] | None = None):
        super().__init__(400, message)
        self.errors = errors or []


def _require(user: dict, permission: str, message: str) -> None:
    if not allowed(user, permission):
        raise AppError(403, message)


# ---------------------------------------------------------------- pembacaan CSV

def _header_key(text: str) -> str:
    return re.sub(r"[\s\-]+", "_", text.strip().lower().lstrip("﻿"))


def read_csv(text: str, columns: dict, required: tuple) -> list[tuple[int, dict]]:
    """Baca CSV menjadi [(nomor_baris, {kolom: nilai})]. Nomor baris mengikuti spreadsheet."""
    if len(text.encode()) > MAX_CSV_BYTES:
        raise CsvImportError("File terlalu besar (maksimal 2 MB).")
    text = text.lstrip("﻿").strip()
    if not text:
        raise CsvImportError("File kosong.")
    first = text.splitlines()[0]
    delimiter = ";" if first.count(";") > first.count(",") else ","
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    header = [_header_key(h) for h in next(reader)]
    positions = {}
    for field, aliases in columns.items():
        for alias in aliases:
            if alias in header:
                positions[field] = header.index(alias)
                break
    missing = [COLUMN_LABEL.get(f, f) for f in required if f not in positions]
    if missing:
        raise CsvImportError(f"Kolom wajib belum ada: {', '.join(missing)}.")
    rows = []
    for number, raw in enumerate(reader, start=2):
        if not any(cell.strip() for cell in raw):
            continue
        values = {f: (raw[i].strip() if i < len(raw) else "") for f, i in positions.items()}
        rows.append((number, values))
        if len(rows) > MAX_ROWS:
            raise CsvImportError(f"Terlalu banyak baris (maksimal {MAX_ROWS}).")
    if not rows:
        raise CsvImportError("Tidak ada baris data di bawah judul kolom.")
    return rows


def parse_money(value: str) -> int | None:
    """'12500', '12.500', '12,500', 'Rp 12.500' -> 12500. Selain itu None."""
    cleaned = re.sub(r"^rp\.?\s*", "", value.strip().lower()).replace(" ", "")
    if not MONEY.match(cleaned):
        return None
    return int(re.sub(r"[.,]", "", cleaned))


def _text(value: str, label: str, errors: list, row: int, maximum: int = 120) -> str:
    if not value:
        errors.append({"row": row, "message": f"{label} wajib diisi."})
    elif len(value) > maximum:
        errors.append({"row": row, "message": f"{label} maksimal {maximum} karakter."})
    return value


def _raise_if_errors(errors: list[dict]) -> None:
    if errors:
        more = len(errors) - MAX_ERRORS
        message = f"{len(errors)} masalah ditemukan; tidak ada data yang disimpan."
        if more > 0:
            message += f" Ditampilkan {MAX_ERRORS} pertama."
        raise CsvImportError(message, errors[:MAX_ERRORS])


def _get_or_create(conn, table: str, tenant_id, name: str, cache: dict) -> int:
    key = name.lower()
    if key not in cache:
        row = conn.execute(
            f"SELECT id FROM {table} WHERE lower(name) = %s", (key,)
        ).fetchone() or conn.execute(
            f"INSERT INTO {table} (tenant_id, name) VALUES (%s, %s) RETURNING id", (tenant_id, name)
        ).fetchone()
        cache[key] = row["id"]
    return cache[key]


def _audit(conn, user: dict, action: str, detail: dict) -> None:
    conn.execute(
        "INSERT INTO audit_log (tenant_id, user_id, action, detail) VALUES (%s, %s, %s, %s)",
        (user["tenant_id"], user["id"], action, Jsonb(detail)),
    )


# ---------------------------------------------------------------- produk

def import_products(conn, user: dict, text: str) -> dict:
    """Tambah atau perbarui produk berdasarkan SKU. Kategori baru dibuat otomatis."""
    _require(user, "manage_catalog", "Hanya owner atau manajer yang bisa mengimpor produk")
    rows = read_csv(text, PRODUCT_COLUMNS, PRODUCT_REQUIRED)
    errors, clean, seen = [], [], {}
    for row, v in rows:
        sku = _text(v["sku"], "SKU", errors, row, 40)
        name = _text(v["name"], "Nama", errors, row)
        category = _text(v["category"], "Kategori", errors, row, 60)
        unit = _text(v["unit"], "Satuan", errors, row, 30)
        cost, price = parse_money(v["cost_price"]), parse_money(v["base_price"])
        if cost is None:
            errors.append({"row": row, "message": "harga_pokok harus angka rupiah bulat, contoh 12500."})
        if price is None:
            errors.append({"row": row, "message": "harga_dasar harus angka rupiah bulat, contoh 15000."})
        if cost is not None and price is not None and price < cost:
            errors.append({"row": row, "message": "harga_dasar tidak boleh di bawah harga_pokok."})
        stock_text = v.get("stock", "")
        stock = parse_money(stock_text) if stock_text else 0
        if stock is None:
            errors.append({"row": row, "message": "stok harus angka bulat."})
        if sku and sku.lower() in seen:
            errors.append({"row": row, "message": f"SKU {sku} sudah ada di baris {seen[sku.lower()]}."})
        elif sku:
            seen[sku.lower()] = row
        clean.append((sku, name, category, unit, v.get("unit_content", "")[:60], cost, price, stock))
    _raise_if_errors(errors)

    created = updated = 0
    with as_tenant(conn, user["tenant_id"]):
        categories: dict = {}
        for sku, name, category, unit, content, cost, price, stock in clean:
            category_id = _get_or_create(conn, "categories", user["tenant_id"], category, categories)
            inserted = conn.execute(
                "INSERT INTO products (tenant_id, sku, name, category_id, unit, unit_content, "
                "cost_price, base_price, stock) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) "
                "ON CONFLICT (tenant_id, sku) DO UPDATE SET name = EXCLUDED.name, "
                "category_id = EXCLUDED.category_id, unit = EXCLUDED.unit, "
                "unit_content = EXCLUDED.unit_content, cost_price = EXCLUDED.cost_price, "
                "base_price = EXCLUDED.base_price, stock = EXCLUDED.stock, active = true "
                "RETURNING (xmax = 0) AS inserted",
                (user["tenant_id"], sku, name, category_id, unit, content, cost, price, stock),
            ).fetchone()["inserted"]
            created, updated = created + inserted, updated + (not inserted)
        _audit(conn, user, "products.imported", {"created": created, "updated": updated})
    refresh_stats(conn, "products", "categories")
    return {"created": created, "updated": updated}


def _words_match(query: str, columns: tuple[str, ...]) -> tuple[str, list[str]]:
    """Setiap kata harus muncul di salah satu kolom: "mie goreng" menemukan "Mie Instan Goreng"."""
    words = query.lower().split()[:8] or [""]
    escaped = [w.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") for w in words]
    any_column = "(" + " OR ".join(f"lower({c}) LIKE %s" for c in columns) + ")"
    return " AND ".join([any_column] * len(words)), [f"%{w}%" for w in escaped for _ in columns]


def list_products(conn, user: dict, query: str = "", limit: int = 500) -> list[dict]:
    """Produk tenant sendiri. Harga pokok hanya terlihat oleh owner dan manajer."""
    show_cost = allowed(user, "manage_catalog")
    where, params = _words_match(query, ("p.sku", "p.name", "c.name"))
    with as_tenant(conn, user["tenant_id"]):
        rows = conn.execute(
            "SELECT p.id, p.sku, p.name, c.name AS category, p.unit, p.unit_content, p.cost_price, "
            "p.base_price, p.stock, p.active FROM products p JOIN categories c ON c.id = p.category_id "
            f"WHERE {where} ORDER BY c.name, p.name LIMIT %s",
            (*params, max(1, min(limit, 1000))),
        ).fetchall()
    return [{**r, "cost_price": r["cost_price"] if show_cost else None} for r in rows]


# ---------------------------------------------------------------- pelanggan

def import_customers(conn, user: dict, text: str) -> dict:
    """Tambah atau perbarui pelanggan (dicocokkan dari nama + kota). Wilayah baru dibuat otomatis.

    Kolom email_sales menentukan sales penanggung jawab; jika kosong, pelanggan dipegang pengimpor.
    """
    _require(user, "manage_catalog", "Hanya owner atau manajer yang bisa mengimpor pelanggan")
    rows = read_csv(text, CUSTOMER_COLUMNS, CUSTOMER_REQUIRED)
    with as_tenant(conn, user["tenant_id"]):
        members = {
            r["email"]: r["id"]
            for r in conn.execute("SELECT id, email FROM users WHERE NOT disabled").fetchall()
        }
    errors, clean, seen = [], [], {}
    for row, v in rows:
        name = _text(v["name"], "Nama", errors, row)
        kind = _text(v["type"], "Tipe", errors, row, 40)
        region = _text(v["region"], "Wilayah", errors, row, 60)
        city = v.get("city", "")[:60]
        sales_id = user["id"]
        email = v.get("sales_email", "")
        if email:
            try:
                sales_id = members[normalize_email(email)]
            except (AppError, KeyError):
                errors.append({"row": row, "message": f"email_sales {email} bukan anggota aktif tim."})
        key = (name.lower(), city.lower())
        if name and key in seen:
            errors.append({"row": row, "message": f"Pelanggan {name} ({city or 'tanpa kota'}) sudah ada di baris {seen[key]}."})
        elif name:
            seen[key] = row
        clean.append((name, kind, city, region, sales_id))
    _raise_if_errors(errors)

    created = updated = 0
    with as_tenant(conn, user["tenant_id"]):
        regions: dict = {}
        for name, kind, city, region, sales_id in clean:
            region_id = _get_or_create(conn, "regions", user["tenant_id"], region, regions)
            existing = conn.execute(
                "SELECT id FROM customers WHERE lower(name) = %s AND lower(city) = %s",
                (name.lower(), city.lower()),
            ).fetchone()
            if existing:
                conn.execute(
                    "UPDATE customers SET name = %s, type = %s, city = %s, region_id = %s, sales_id = %s "
                    "WHERE id = %s",
                    (name, kind, city, region_id, sales_id, existing["id"]),
                )
                updated += 1
            else:
                conn.execute(
                    "INSERT INTO customers (tenant_id, name, type, city, region_id, sales_id) "
                    "VALUES (%s, %s, %s, %s, %s, %s)",
                    (user["tenant_id"], name, kind, city, region_id, sales_id),
                )
                created += 1
        _audit(conn, user, "customers.imported", {"created": created, "updated": updated})
    refresh_stats(conn, "customers", "regions")
    return {"created": created, "updated": updated}


def customer_scope(user: dict) -> tuple[str, tuple]:
    """Sales hanya melihat pelanggannya sendiri; owner dan manajer melihat semua."""
    if user["role"] == "sales":
        return "c.sales_id = %s", (user["id"],)
    return "true", ()


def list_customers(conn, user: dict, query: str = "", limit: int = 500) -> list[dict]:
    scope, params = customer_scope(user)
    where, words = _words_match(query, ("c.name", "c.city", "r.name"))
    with as_tenant(conn, user["tenant_id"]):
        rows = conn.execute(
            "SELECT c.id, c.name, c.type, c.city, r.name AS region, u.name AS sales_name "
            "FROM customers c JOIN regions r ON r.id = c.region_id JOIN users u ON u.id = c.sales_id "
            f"WHERE {scope} AND {where} ORDER BY c.name LIMIT %s",
            (*params, *words, max(1, min(limit, 1000))),
        ).fetchall()
    return [dict(r) for r in rows]
