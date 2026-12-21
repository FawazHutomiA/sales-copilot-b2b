"""Pengaturan perusahaan oleh owner: nama, aturan diskon, tingkat harga, kamus, dan template bidang.

Semua query berjalan di bawah RLS. Setiap perubahan tercatat di audit_log.

Perubahan aturan langsung berlaku untuk penawaran yang belum diputuskan: status cek draf, penawaran
ditolak, dan antrian persetujuan dihitung ulang, sehingga draf lama tidak bisa lolos dengan aturan
lama. Harga yang sudah tersimpan tidak berubah sampai penawarannya diubah. Penawaran yang sudah
disetujui atau terkirim tidak disentuh.
"""

from decimal import Decimal, InvalidOperation

import psycopg
from psycopg.types.json import Jsonb

import catalog
from auth import AppError, _clean_name, allowed
from db import as_tenant
from industry_templates import TEMPLATES
from pricing import LEVELS, Rules, check_line, min_price, tier_price

MAX_TIERS = 6
MAX_TIER_NAME = 30
MAX_QTY = 1_000_000
MAX_GLOSSARY = 150  # sama dengan batas yang masuk ke prompt agent
MAX_TERM, MAX_MEANING = 40, 120
RECHECKED = ("draft", "rejected", "pending_approval")
GLOSSARY_COLUMNS = {"term": ("istilah", "singkatan"), "meaning": ("arti", "maksud")}


def _require(user: dict) -> None:
    if not allowed(user, "manage_settings"):
        raise AppError(403, "Hanya owner yang bisa mengatur perusahaan")


def _audit(conn, user: dict, action: str, detail: dict) -> None:
    conn.execute(
        "INSERT INTO audit_log (tenant_id, user_id, action, detail) VALUES (%s, %s, %s, %s)",
        (user["tenant_id"], user["id"], action, Jsonb(detail)),
    )


def _percent(value, label: str, maximum: int = 90) -> Decimal:
    try:
        pct = Decimal(str(value))
        valid = pct.is_finite() and 0 <= pct <= maximum and pct == pct.quantize(Decimal("0.01"))
    except InvalidOperation:
        valid = False
    if not valid:
        raise AppError(400, f"{label} harus 0 sampai {maximum} persen, maksimal dua angka desimal")
    return pct


def _integer(value, label: str, low: int, high: int) -> int:
    try:
        number = int(value)
        valid = number == Decimal(str(value)) and low <= number <= high
    except (TypeError, ValueError, InvalidOperation, OverflowError):
        valid = False
    if not valid:
        raise AppError(400, f"{label} harus bilangan bulat {low} sampai {high:,}".replace(",", "."))
    return number


# ---------------------------------------------------------------- baca

def _rules_row(conn) -> dict:
    return conn.execute(
        "SELECT sales_discount_max, manager_discount_max, min_margin_pct, quote_valid_days FROM tenant_settings"
    ).fetchone()


def _tiers(conn) -> list[dict]:
    return conn.execute("SELECT name, min_qty, discount_pct FROM price_tiers ORDER BY min_qty").fetchall()


def _below_margin(conn, rules: dict, tiers: list[dict]) -> list[dict]:
    """Per tingkat: berapa produk aktif yang sudah di bawah margin minimum tanpa diskon tambahan."""
    limits = Rules(rules["sales_discount_max"], rules["manager_discount_max"], rules["min_margin_pct"])
    products = [
        (p["name"], p["base_price"], min_price(p["cost_price"], limits))
        for p in conn.execute("SELECT name, base_price, cost_price FROM products WHERE active ORDER BY name").fetchall()
    ]
    result = []
    for tier in tiers:
        names = [name for name, base, floor in products if tier_price(base, tier["discount_pct"]) < floor]
        if names:
            result.append({"tier": tier["name"], "count": len(names), "examples": names[:3]})
    return result


def _load(conn) -> dict:
    company = conn.execute("SELECT name, industry, template_applied_at FROM tenants").fetchone()
    rules, tiers = _rules_row(conn), _tiers(conn)
    glossary = conn.execute("SELECT id, term, meaning FROM glossary ORDER BY term").fetchall()
    return {
        "company": {"name": company["name"], "industry": company["industry"],
                    "template_applied": company["template_applied_at"] is not None},
        "rules": {k: float(v) for k, v in rules.items()},
        "tiers": [{**t, "discount_pct": float(t["discount_pct"])} for t in tiers],
        "glossary": [dict(g) for g in glossary],
        "glossary_max": MAX_GLOSSARY,
        "below_margin": _below_margin(conn, rules, tiers),
        "templates": [
            {"key": key, "name": t["name"], "description": t["description"], "rules": t["rules"],
             "tiers": [{"name": n, "min_qty": q, "discount_pct": d} for n, q, d in t["tiers"]],
             "glossary_count": len(t["glossary"])}
            for key, t in TEMPLATES.items()
        ],
    }


def get(conn, user: dict) -> dict:
    _require(user)
    with as_tenant(conn, user["tenant_id"]):
        return _load(conn)


# ---------------------------------------------------------------- nama dan aturan

def rename(conn, user: dict, name: str) -> dict:
    _require(user)
    name = _clean_name(name, "Nama perusahaan")
    with as_tenant(conn, user["tenant_id"]):
        old = conn.execute("SELECT name FROM tenants").fetchone()["name"]
        if name != old:
            conn.execute("UPDATE tenants SET name = %s", (name,))
            _audit(conn, user, "settings.renamed", {"from": old, "to": name})
        return _load(conn)


def _clean_rules(data: dict) -> dict:
    rules = {
        "sales_discount_max": _percent(data.get("sales_discount_max"), "Batas diskon sales"),
        "manager_discount_max": _percent(data.get("manager_discount_max"), "Batas diskon manajer"),
        "min_margin_pct": _percent(data.get("min_margin_pct"), "Margin minimum"),
        "quote_valid_days": _integer(data.get("quote_valid_days"), "Masa berlaku", 1, 90),
    }
    if rules["sales_discount_max"] > rules["manager_discount_max"]:
        raise AppError(400, "Batas diskon sales tidak boleh lebih besar dari batas manajer")
    return rules


def _recheck_open_quotes(conn, rules: dict) -> int:
    """Cek ulang penawaran yang belum diputuskan. Kembalikan jumlah yang statusnya berubah."""
    limits = Rules(rules["sales_discount_max"], rules["manager_discount_max"], rules["min_margin_pct"])
    # Dikunci supaya pengajuan yang sedang berjalan tidak memakai status lama.
    quotes = conn.execute(
        "SELECT id, check_status FROM quotes WHERE status = ANY(%s) ORDER BY id FOR UPDATE", (list(RECHECKED),)
    ).fetchall()
    worst = {q["id"]: "ok" for q in quotes}
    updates = []
    for line in conn.execute(
        "SELECT id, quote_id, unit_price, unit_cost, extra_discount_pct, check_status, check_reason "
        "FROM quote_lines WHERE quote_id = ANY(%s)", (list(worst),)
    ).fetchall():
        status, reason = check_line(line["unit_price"], line["unit_cost"], line["extra_discount_pct"], limits)
        worst[line["quote_id"]] = max(worst[line["quote_id"]], status, key=LEVELS.__getitem__)
        if (status, reason) != (line["check_status"], line["check_reason"]):
            updates.append((status, reason, line["id"]))
    changed = [(worst[q["id"]], q["id"]) for q in quotes if worst[q["id"]] != q["check_status"]]
    with conn.cursor() as cur:
        if updates:
            cur.executemany("UPDATE quote_lines SET check_status = %s, check_reason = %s WHERE id = %s", updates)
        if changed:
            cur.executemany("UPDATE quotes SET check_status = %s, updated_at = now() WHERE id = %s", changed)
    return len(changed)


def _write_rules(conn, rules: dict) -> int:
    conn.execute(
        "UPDATE tenant_settings SET sales_discount_max = %s, manager_discount_max = %s, min_margin_pct = %s, "
        "quote_valid_days = %s",
        (rules["sales_discount_max"], rules["manager_discount_max"], rules["min_margin_pct"],
         rules["quote_valid_days"]),
    )
    return _recheck_open_quotes(conn, rules)


def save_rules(conn, user: dict, data: dict) -> dict:
    _require(user)
    rules = _clean_rules(data)
    with as_tenant(conn, user["tenant_id"]):
        old = _rules_row(conn)
        changes = {k: [float(old[k]), float(v)] for k, v in rules.items() if old[k] != v}
        rechecked = _write_rules(conn, rules) if changes else 0
        # Menyimpan tanpa perubahan tetap dicatat: owner sudah memeriksa aturannya (langkah onboarding).
        _audit(conn, user, "settings.rules", {"changes": changes, "quotes_rechecked": rechecked})
        return {**_load(conn), "quotes_rechecked": rechecked}


# ---------------------------------------------------------------- tingkat harga

def _clean_tiers(tiers: list[dict]) -> list[tuple[str, int, Decimal]]:
    if not 1 <= len(tiers) <= MAX_TIERS:
        raise AppError(400, f"Isi 1 sampai {MAX_TIERS} tingkat harga")
    clean = []
    for number, tier in enumerate(tiers, start=1):
        name = " ".join(str(tier.get("name") or "").split())
        if not 1 <= len(name) <= MAX_TIER_NAME:
            raise AppError(400, f"Tingkat {number}: nama wajib diisi, maksimal {MAX_TIER_NAME} karakter")
        clean.append((name, _integer(tier.get("min_qty"), f"Tingkat {number}: jumlah minimal", 1, MAX_QTY),
                      _percent(tier.get("discount_pct"), f"Tingkat {number}: potongan")))
    clean.sort(key=lambda t: t[1])
    if clean[0][1] != 1:
        raise AppError(400, "Tingkat pertama harus mulai dari jumlah 1")
    if len({t[0].lower() for t in clean}) != len(clean):
        raise AppError(400, "Nama tingkat tidak boleh sama")
    for before, after in zip(clean, clean[1:]):
        if before[1] == after[1]:
            raise AppError(400, f"{before[0]} dan {after[0]} mulai dari jumlah yang sama")
        if after[2] < before[2]:
            raise AppError(400, f"Potongan {after[0]} tidak boleh lebih kecil dari {before[0]}")
    return clean


def _write_tiers(conn, tenant_id, tiers: list[tuple]) -> None:
    conn.execute("DELETE FROM price_tiers")
    with conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO price_tiers (tenant_id, name, min_qty, discount_pct) VALUES (%s, %s, %s, %s)",
            [(tenant_id, *t) for t in tiers],
        )


def _lock_config(conn) -> None:
    """Satu perubahan konfigurasi per tenant pada satu waktu."""
    conn.execute("SELECT tenant_id FROM tenant_settings FOR UPDATE")


def save_tiers(conn, user: dict, tiers: list[dict]) -> dict:
    _require(user)
    clean = _clean_tiers(tiers)
    with as_tenant(conn, user["tenant_id"]):
        _lock_config(conn)
        _write_tiers(conn, user["tenant_id"], clean)
        _audit(conn, user, "settings.tiers", {"tiers": [[n, q, float(d)] for n, q, d in clean]})
        return _load(conn)


# ---------------------------------------------------------------- kamus istilah

def _clean_entry(term, meaning) -> tuple[str, str]:
    # Spasi dan baris baru dirapikan karena isi kamus disisipkan per baris ke prompt agent.
    term, meaning = " ".join(str(term or "").lower().split()), " ".join(str(meaning or "").split())
    if not 1 <= len(term) <= MAX_TERM:
        raise AppError(400, f"Istilah wajib diisi, maksimal {MAX_TERM} karakter")
    if not 1 <= len(meaning) <= MAX_MEANING:
        raise AppError(400, f"Arti wajib diisi, maksimal {MAX_MEANING} karakter")
    return term, meaning


def _check_glossary_size(conn) -> None:
    if conn.execute("SELECT count(*) AS n FROM glossary").fetchone()["n"] > MAX_GLOSSARY:
        raise AppError(400, f"Kamus maksimal {MAX_GLOSSARY} istilah")


def add_term(conn, user: dict, term: str, meaning: str) -> dict:
    _require(user)
    term, meaning = _clean_entry(term, meaning)
    try:
        with as_tenant(conn, user["tenant_id"]):
            _lock_config(conn)
            conn.execute("INSERT INTO glossary (tenant_id, term, meaning) VALUES (%s, %s, %s)",
                         (user["tenant_id"], term, meaning))
            _check_glossary_size(conn)
            _audit(conn, user, "glossary.added", {"term": term, "meaning": meaning})
            return _load(conn)
    except psycopg.errors.UniqueViolation as e:
        raise AppError(409, f"Istilah “{term}” sudah ada di kamus") from e


def update_term(conn, user: dict, term_id: int, term: str, meaning: str) -> dict:
    _require(user)
    term, meaning = _clean_entry(term, meaning)
    try:
        with as_tenant(conn, user["tenant_id"]):
            changed = conn.execute("UPDATE glossary SET term = %s, meaning = %s WHERE id = %s", (term, meaning, term_id))
            if changed.rowcount != 1:
                raise AppError(404, "Istilah tidak ditemukan")
            _audit(conn, user, "glossary.updated", {"term": term, "meaning": meaning})
            return _load(conn)
    except psycopg.errors.UniqueViolation as e:
        raise AppError(409, f"Istilah “{term}” sudah ada di kamus") from e


def delete_term(conn, user: dict, term_id: int) -> dict:
    _require(user)
    with as_tenant(conn, user["tenant_id"]):
        row = conn.execute("DELETE FROM glossary WHERE id = %s RETURNING term", (term_id,)).fetchone()
        if not row:
            raise AppError(404, "Istilah tidak ditemukan")
        _audit(conn, user, "glossary.deleted", {"term": row["term"]})
        return _load(conn)


def import_glossary(conn, user: dict, text: str) -> dict:
    """CSV istilah,arti. Istilah yang sudah ada diperbarui; satu baris salah membatalkan semuanya."""
    _require(user)
    entries, errors, seen = [], [], {}
    for number, row in catalog.read_csv(text, GLOSSARY_COLUMNS, ("term", "meaning")):
        try:
            entry = _clean_entry(row["term"], row["meaning"])
        except AppError as e:
            errors.append({"row": number, "message": e.message + "."})
            continue
        if entry[0] in seen:
            errors.append({"row": number, "message": f"Istilah {entry[0]} sudah ada di baris {seen[entry[0]]}."})
        seen.setdefault(entry[0], number)
        entries.append(entry)
    catalog._raise_if_errors(errors)
    with as_tenant(conn, user["tenant_id"]):
        _lock_config(conn)
        known = {r["term"] for r in conn.execute("SELECT term FROM glossary").fetchall()}
        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO glossary (tenant_id, term, meaning) VALUES (%s, %s, %s) "
                "ON CONFLICT (tenant_id, term) DO UPDATE SET meaning = EXCLUDED.meaning",
                [(user["tenant_id"], *e) for e in entries],
            )
        _check_glossary_size(conn)
        updated = sum(1 for term, _ in entries if term in known)
        _audit(conn, user, "glossary.imported", {"created": len(entries) - updated, "updated": updated})
    return {"created": len(entries) - updated, "updated": updated}


# ---------------------------------------------------------------- template dan onboarding

def apply_template(conn, user: dict, key: str) -> dict:
    """Ganti aturan dan tingkat harga dengan isi template. Kamus hanya ditambah, tidak ditimpa."""
    _require(user)
    template = TEMPLATES.get(key)
    if not template:
        raise AppError(400, "Template bidang tidak dikenal")
    with as_tenant(conn, user["tenant_id"]):
        _lock_config(conn)
        rechecked = _write_rules(conn, _clean_rules(template["rules"]))
        _write_tiers(conn, user["tenant_id"], template["tiers"])
        with conn.cursor() as cur:
            if template["glossary"]:
                cur.executemany(
                    "INSERT INTO glossary (tenant_id, term, meaning) VALUES (%s, %s, %s) "
                    "ON CONFLICT (tenant_id, term) DO NOTHING",
                    [(user["tenant_id"], *g) for g in template["glossary"]],
                )
        _check_glossary_size(conn)
        conn.execute("UPDATE tenants SET industry = %s, template_applied_at = now()", (key,))
        _audit(conn, user, "settings.template", {"template": key, "quotes_rechecked": rechecked})
        return {**_load(conn), "quotes_rechecked": rechecked}


def onboarding(conn, user: dict) -> dict | None:
    """Langkah persiapan untuk beranda owner. None jika bukan owner, sudah ditutup, atau selesai."""
    if not allowed(user, "manage_settings"):
        return None
    with as_tenant(conn, user["tenant_id"]):
        row = conn.execute(
            "SELECT t.template_applied_at IS NOT NULL AS template, "
            "EXISTS (SELECT 1 FROM products) AS products, "
            "(SELECT count(*) FROM users) > 1 AS team, "
            "EXISTS (SELECT 1 FROM customers) AS customers, "
            "EXISTS (SELECT 1 FROM audit_log WHERE action IN ('settings.rules', 'settings.tiers')) AS rules, "
            "t.onboarding_closed_at IS NOT NULL AS closed FROM tenants t"
        ).fetchone()
    steps = {k: row[k] for k in ("template", "products", "rules", "team", "customers")}
    return None if row["closed"] or all(steps.values()) else steps


def close_onboarding(conn, user: dict) -> None:
    _require(user)
    with as_tenant(conn, user["tenant_id"]):
        conn.execute("UPDATE tenants SET onboarding_closed_at = now()")
