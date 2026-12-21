"""Mesin harga penawaran: tingkat harga, diskon tambahan, dan batas margin.

Fungsi murni tanpa database, dipakai API dan nanti oleh agent (F2), sehingga angka di layar, di
chat, dan di PDF selalu dihitung oleh kode yang sama. Semua uang dalam rupiah bulat.

Urutan hitung per baris:
  1. Tingkat harga dipilih dari jumlah (tingkat dengan min_qty terbesar yang <= jumlah).
  2. Harga tingkat = harga dasar dikurangi potongan tingkat.
  3. Harga akhir = harga tingkat dikurangi diskon tambahan yang diminta sales.
  4. Diskon tambahan dibandingkan dengan aturan tenant:
       <= batas sales            -> "ok"
       <= batas manajer          -> "approval" (perlu persetujuan manajer)
       >  batas manajer          -> "rejected"
     Harga akhir di bawah harga pokok + margin minimum juga "rejected", berapa pun diskonnya.
"""

from dataclasses import dataclass
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal

LEVELS = {"ok": 0, "approval": 1, "rejected": 2}


@dataclass(frozen=True)
class Rules:
    sales_discount_max: Decimal
    manager_discount_max: Decimal
    min_margin_pct: Decimal


@dataclass(frozen=True)
class Tier:
    name: str
    min_qty: int
    discount_pct: Decimal


def _dec(value) -> Decimal:
    return value if isinstance(value, Decimal) else Decimal(str(value))


def _rupiah(value: Decimal) -> int:
    return int(value.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def _pct(value: Decimal) -> float:
    return float(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def fmt_pct(value) -> str:
    """Persen untuk dibaca orang: 8 -> "8", 7.5 -> "7,5"."""
    text = f"{_dec(value).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP):f}".rstrip("0").rstrip(".")
    return text.replace(".", ",")


def fmt_rupiah(value: int) -> str:
    return f"Rp{value:,}".replace(",", ".")


def pick_tier(tiers: list[Tier], qty: int) -> Tier | None:
    eligible = [t for t in tiers if t.min_qty <= qty]
    return max(eligible, key=lambda t: t.min_qty) if eligible else None


def min_price(cost_price: int, rules: Rules) -> int:
    """Harga terendah yang masih memenuhi margin minimum (dibulatkan ke atas)."""
    floor = _dec(cost_price) * (1 + _dec(rules.min_margin_pct) / 100)
    return int(floor.to_integral_value(rounding=ROUND_CEILING))


def tier_price(base_price: int, tier_pct) -> int:
    return _rupiah(_dec(base_price) * (1 - _dec(tier_pct) / 100))


def check_line(unit_price: int, cost_price: int, extra_discount_pct, rules: Rules) -> tuple[str, str]:
    """Bandingkan harga akhir dan diskon tambahan dengan aturan: (status, alasan)."""
    extra, floor = _dec(extra_discount_pct), min_price(cost_price, rules)
    if extra > _dec(rules.manager_discount_max):
        return "rejected", f"Diskon {fmt_pct(extra)}% melebihi batas maksimal {fmt_pct(rules.manager_discount_max)}%."
    if unit_price < floor:
        return "rejected", (
            f"Harga Rp{unit_price:,} di bawah batas margin minimum {{margin}}% "
            f"(terendah Rp{floor:,})."
        ).replace(",", ".").replace("{margin}", fmt_pct(rules.min_margin_pct))
    if extra > _dec(rules.sales_discount_max):
        return "approval", (
            f"Diskon {fmt_pct(extra)}% di atas batas sales {fmt_pct(rules.sales_discount_max)}%, "
            "perlu persetujuan manajer."
        )
    return "ok", ""


def price_line(*, base_price: int, cost_price: int, qty: int, extra_discount_pct, tiers: list[Tier],
               rules: Rules) -> dict:
    """Hitung satu baris penawaran beserta hasil pemeriksaan aturan."""
    if qty < 1:
        raise ValueError("Jumlah minimal 1")
    extra = _dec(extra_discount_pct)
    if extra < 0 or extra > 100:
        raise ValueError("Diskon harus antara 0 dan 100 persen")
    tier = pick_tier(tiers, qty)
    tier_pct = _dec(tier.discount_pct) if tier else Decimal(0)
    after_tier = tier_price(base_price, tier_pct)
    unit_price = _rupiah(_dec(after_tier) * (1 - extra / 100))
    floor = min_price(cost_price, rules)
    status, reason = check_line(unit_price, cost_price, extra, rules)

    margin = (unit_price - cost_price) / unit_price * 100 if unit_price else 0.0
    return {
        "qty": qty,
        "base_price": base_price,
        "tier_name": tier.name if tier else None,
        "tier_discount_pct": _pct(tier_pct),
        "tier_price": after_tier,
        "extra_discount_pct": _pct(extra),
        "unit_price": unit_price,
        "line_total": unit_price * qty,
        "margin_pct": round(margin, 2),
        "min_unit_price": floor,
        "status": status,
        "reason": reason,
    }


def summarize(lines: list[dict]) -> dict:
    """Ringkasan penawaran: total sebelum dan sesudah potongan, margin, dan status terburuk."""
    gross = sum(line["base_price"] * line["qty"] for line in lines)
    total = sum(line["line_total"] for line in lines)
    cost = sum(line["unit_cost"] * line["qty"] for line in lines if "unit_cost" in line)
    worst = max((line["status"] for line in lines), key=LEVELS.__getitem__, default="ok")
    return {
        "gross_total": gross,
        "discount_total": gross - total,
        "total": total,
        "margin_pct": round((total - cost) / total * 100, 2) if total and cost else None,
        "status": worst,
    }
