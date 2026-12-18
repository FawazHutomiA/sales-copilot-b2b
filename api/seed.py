"""Isi dua tenant demo dengan data fiktif 12 bulan.

    DEMO_PASSWORD=... python seed.py            # buat ulang tenant demo (data demo lama dihapus)
    DEMO_PASSWORD=... python seed.py --small    # versi kecil untuk tes

Data dibangkitkan dengan seed acak tetap, jadi hasilnya sama untuk tanggal akhir yang sama.
Hanya tenant bertanda is_demo yang dihapus; tenant hasil pendaftaran tidak tersentuh.
Akun demo (owner, manager, dan sales pertama di tiap tenant) memakai DEMO_PASSWORD; akun sales lain
diberi password acak sehingga tidak bisa dipakai masuk.
"""

import argparse
import calendar
import os
import random
import secrets
from datetime import date, timedelta

import auth
from db import connect, migrate
from seed_data import NAME_SUFFIX, NAME_WORDS, TENANTS

SEED = 20261218


def _round(value: float, step: int = 100) -> int:
    return int(round(value / step) * step)


def _months(until: date) -> list[date]:
    """12 tanggal awal bulan, berakhir di bulan `until`."""
    first = until.replace(day=1)
    out = []
    for i in range(11, -1, -1):
        y, m = first.year, first.month - i
        while m < 1:
            y, m = y - 1, m + 12
        out.append(date(y, m, 1))
    return out


def _days(month: date, until: date) -> list[date]:
    """Hari kerja (Senin–Sabtu) dalam satu bulan, tidak melewati `until`."""
    d, days = month, []
    while d.month == month.month and d <= until:
        if d.weekday() != 6:
            days.append(d)
        d += timedelta(days=1)
    return days


def _customer_names(rng: random.Random, spec: dict) -> list[tuple[str, str]]:
    types, weights = zip(*spec["customer_types"])
    names, out = set(), []
    while len(out) < spec["customers"]:
        kind = rng.choices(types, weights)[0]
        name = f"{rng.choice(spec['name_prefix'][kind])} {rng.choice(NAME_WORDS)}{rng.choice(NAME_SUFFIX)}"
        if name not in names:
            names.add(name)
            out.append((name, kind))
    return out


def _tier_pct(tiers: list[tuple[int, float]], qty: int) -> float:
    pct = 0.0
    for min_qty, discount in tiers:
        if qty >= min_qty:
            pct = discount
    return pct


def seed_tenant(conn, spec: dict, password: str, until: date, *, scale: float = 1.0) -> dict:
    """Buat satu tenant demo lengkap. Dipanggil di dalam transaksi."""
    rng = random.Random(f"{SEED}-{spec['industry']}")
    tenant_id = auth.create_tenant(conn, spec["company"], spec["industry"], demo=True)
    q = conn.execute

    region_ids = {}
    for name in spec["regions"]:
        region_ids[name] = q(
            "INSERT INTO regions (tenant_id, name) VALUES (%s, %s) RETURNING id", (tenant_id, name)
        ).fetchone()["id"]

    def user(email_local: str, name: str, role: str, region: str | None, can_login: bool):
        email = f"{email_local}@{spec['domain']}"
        secret = password if can_login else secrets.token_urlsafe(24)
        return auth._insert_user(conn, tenant_id, email, name, secret, role,
                                 region_id=region_ids.get(region))["id"]

    user("owner", spec["owner"], "owner", None, True)
    user("manager", spec["manager"], "manager", None, True)
    sales = []
    for i, (name, region) in enumerate(spec["sales"]):
        local = "sales" if i == 0 else name.split()[0].lower()
        sales.append({"id": user(local, name, "sales", region, i == 0), "region": region})

    category_ids = {}
    products = []
    for sku, name, category, unit, content, cost, price in spec["products"]:
        if category not in category_ids:
            category_ids[category] = q(
                "INSERT INTO categories (tenant_id, name) VALUES (%s, %s) RETURNING id",
                (tenant_id, category),
            ).fetchone()["id"]
        pid = q(
            "INSERT INTO products (tenant_id, sku, name, category_id, unit, unit_content, "
            "cost_price, base_price, stock) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (tenant_id, sku, name, category_ids[category], unit, content, cost, price,
             rng.choice([0, 15, 40, 80, 120, 200, 350, 600]) if rng.random() > 0.05 else 0),
        ).fetchone()["id"]
        # Produk murah dan pokok lebih sering dibeli.
        products.append({"id": pid, "cost": cost, "price": price, "weight": rng.uniform(0.4, 2.0)})

    for term, meaning in spec["glossary"]:
        q("INSERT INTO glossary (tenant_id, term, meaning) VALUES (%s, %s, %s)", (tenant_id, term, meaning))

    customers = []
    for i, (name, kind) in enumerate(_customer_names(rng, spec)):
        rep = sales[i % len(sales)]
        city = rng.choice(spec["regions"][rep["region"]])
        cid = q(
            "INSERT INTO customers (tenant_id, name, type, city, region_id, sales_id) "
            "VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
            (tenant_id, name, kind, city, region_ids[rep["region"]], rep["id"]),
        ).fetchone()["id"]
        size = {"minimarket": 2.5, "horeca": 1.5, "kontraktor": 2.0}.get(kind, 1.0)
        customers.append({"id": cid, "type": kind, "sales": rep["id"], "weight": size * rng.uniform(0.5, 1.5)})

    tiers = [(r["min_qty"], float(r["discount_pct"]) / 100) for r in q(
        "SELECT min_qty, discount_pct FROM price_tiers WHERE tenant_id = %s ORDER BY min_qty", (tenant_id,)
    )]

    months = _months(until)
    weights = [spec["season"][m.month - 1] * (1 + 0.01 * i) for i, m in enumerate(months)]
    total_invoices = max(12, int(spec["invoices"] * scale))
    per_month = [round(total_invoices * w / sum(weights)) for w in weights]
    if months[-1].month == until.month:  # bulan berjalan baru sebagian
        days_in_month = calendar.monthrange(until.year, until.month)[1]
        per_month[-1] = round(per_month[-1] * until.day / days_in_month)

    invoice_rows, line_rows, actual = [], [], {}
    number = 0
    for month, count in zip(months, per_month):
        days = _days(month, until)
        for _ in range(count):
            number += 1
            cust = rng.choices(customers, [c["weight"] for c in customers])[0]
            day = rng.choice(days)
            lines, total = [], 0
            for prod in rng.sample(products, k=rng.choices([1, 2, 3, 4, 5], [25, 30, 25, 12, 8])[0]):
                lo, hi = spec["qty"][cust["type"]]
                qty = max(1, int(rng.triangular(lo, hi, lo + (hi - lo) * 0.3)))
                unit_price = _round(prod["price"] * (1 - _tier_pct(tiers, qty)))
                disc = rng.choices([0, 2, 3, 5, 8], [70, 10, 8, 9, 3])[0]
                # Diskon tidak boleh membuat harga di bawah harga pokok + 2%.
                while disc and unit_price * (1 - disc / 100) < prod["cost"] * 1.02:
                    disc -= 1
                line_total = _round(qty * unit_price * (1 - disc / 100))
                lines.append((prod["id"], qty, unit_price, prod["cost"], disc, line_total))
                total += line_total
            invoice_rows.append((f"INV-{month:%y%m}-{number:05d}", cust["id"], cust["sales"], day, total))
            line_rows.append(lines)
            key = (cust["sales"], month)
            actual[key] = actual.get(key, 0) + total

    with conn.cursor() as cur:
        ids = []
        for row in invoice_rows:
            cur.execute(
                "INSERT INTO invoices (tenant_id, number, customer_id, sales_id, invoice_date, total) "
                "VALUES (%s, %s, %s, %s, %s, %s) RETURNING id", (tenant_id, *row),
            )
            ids.append(cur.fetchone()["id"])
        with cur.copy(
            "COPY invoice_lines (tenant_id, invoice_id, product_id, qty, unit_price, unit_cost, "
            "discount_pct, line_total) FROM STDIN"
        ) as copy:
            for invoice_id, lines in zip(ids, line_rows):
                for line in lines:
                    copy.write_row((tenant_id, invoice_id, *line))

    # Target: rata-rata realisasi bulanan × musim × variasi, jadi ada yang tercapai dan ada yang tidak.
    for rep in sales:
        mean = sum(actual.get((rep["id"], m), 0) for m in months[:-1]) / max(1, len(months) - 1)
        avg_season = sum(weights[:-1]) / max(1, len(weights) - 1)
        for m, w in zip(months, weights):
            target = _round(mean * w / avg_season * rng.uniform(0.95, 1.15), 1_000_000)
            q("INSERT INTO sales_targets (tenant_id, sales_id, month, amount) VALUES (%s, %s, %s, %s)",
              (tenant_id, rep["id"], m, target))

    return {"tenant_id": tenant_id, "company": spec["company"], "invoices": len(invoice_rows),
            "lines": sum(len(x) for x in line_rows), "login": [f"owner@{spec['domain']}",
            f"manager@{spec['domain']}", f"sales@{spec['domain']}"]}


def seed_demo(conn, password: str, until: date | None = None, *, scale: float = 1.0) -> list[dict]:
    auth._check_password(password)
    until = until or date.today()
    with conn.transaction():
        conn.execute("DELETE FROM tenants WHERE is_demo")
        return [seed_tenant(conn, spec, password, until, scale=scale) for spec in TENANTS]


def main() -> None:
    from dotenv import load_dotenv

    load_dotenv()
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--small", action="store_true", help="data kecil (5%%) untuk tes cepat")
    parser.add_argument("--until", type=date.fromisoformat, help="tanggal akhir data (YYYY-MM-DD)")
    args = parser.parse_args()
    password = os.getenv("DEMO_PASSWORD", "")
    if not password:
        raise SystemExit("Isi DEMO_PASSWORD (password akun demo) di .env atau terminal.")
    with connect() as conn:
        migrate(conn)
        for t in seed_demo(conn, password, args.until, scale=0.05 if args.small else 1.0):
            print(f"{t['company']}: {t['invoices']} faktur, {t['lines']} baris. Akun: {', '.join(t['login'])}")


if __name__ == "__main__":
    main()
