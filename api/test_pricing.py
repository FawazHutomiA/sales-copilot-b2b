"""Tes mesin harga. Murni tanpa database, jadi aman dijalankan kapan saja."""

import unittest
from decimal import Decimal

from pricing import Rules, Tier, min_price, pick_tier, price_line, summarize

RULES = Rules(Decimal(5), Decimal(12), Decimal(5))
TIERS = [Tier("Eceran", 1, Decimal(0)), Tier("Grosir", 10, Decimal(3)), Tier("Partai", 50, Decimal(6))]


def line(qty=1, discount=0, base=100_000, cost=80_000, tiers=TIERS):
    return price_line(base_price=base, cost_price=cost, qty=qty, extra_discount_pct=discount,
                      tiers=tiers, rules=RULES)


class PricingTest(unittest.TestCase):
    def test_tier_follows_quantity(self):
        self.assertEqual(pick_tier(TIERS, 1).name, "Eceran")
        self.assertEqual(pick_tier(TIERS, 9).name, "Eceran")
        self.assertEqual(pick_tier(TIERS, 10).name, "Grosir")
        self.assertEqual(pick_tier(TIERS, 500).name, "Partai")
        self.assertIsNone(pick_tier([Tier("Partai", 50, Decimal(6))], 5))

    def test_tier_and_extra_discount_stack(self):
        result = line(qty=50, discount=2)
        self.assertEqual(result["tier_price"], 94_000)
        self.assertEqual(result["unit_price"], 92_120)
        self.assertEqual(result["line_total"], 92_120 * 50)
        self.assertEqual(result["status"], "ok")

    def test_discount_levels(self):
        self.assertEqual(line(discount=5)["status"], "ok")
        self.assertEqual(line(discount=5.01)["status"], "approval")
        self.assertEqual(line(discount=12)["status"], "approval")
        rejected = line(discount=12.5)
        self.assertEqual(rejected["status"], "rejected")
        self.assertEqual(rejected["reason"], "Diskon 12,5% melebihi batas maksimal 12%.")
        self.assertEqual(line(discount=8)["reason"], "Diskon 8% di atas batas sales 5%, perlu persetujuan manajer.")

    def test_margin_floor_rejects_even_small_discount(self):
        # Pokok 95.000 + margin 5% = 99.750; diskon 1% -> 99.000 sudah di bawah batas.
        result = line(discount=1, cost=95_000)
        self.assertEqual(result["status"], "rejected")
        self.assertIn("margin minimum", result["reason"])
        self.assertEqual(result["reason"], "Harga Rp99.000 di bawah batas margin minimum 5% (terendah Rp99.750).")
        self.assertEqual(line(discount=0, cost=95_000)["status"], "ok")

    def test_margin_beats_approval(self):
        # Diskon 8% butuh persetujuan, tapi harga di bawah batas margin -> tetap ditolak.
        self.assertEqual(line(discount=8, cost=90_000)["status"], "rejected")

    def test_min_price_rounds_up(self):
        self.assertEqual(min_price(10_001, RULES), 10_502)  # 10.501,05 dibulatkan ke atas

    def test_rounding_to_whole_rupiah(self):
        result = line(qty=10, discount=0, base=12_345)  # 3% dari 12.345 -> 11.974,65
        self.assertEqual(result["tier_price"], 11_975)

    def test_invalid_input(self):
        with self.assertRaises(ValueError):
            line(qty=0)
        with self.assertRaises(ValueError):
            line(discount=-1)

    def test_summary_takes_worst_status(self):
        lines = [
            {**line(qty=10), "unit_cost": 80_000},
            {**line(discount=8), "unit_cost": 80_000},
        ]
        summary = summarize(lines)
        self.assertEqual(summary["status"], "approval")
        self.assertEqual(summary["gross_total"], 1_100_000)
        self.assertEqual(summary["total"], 970_000 + 92_000)
        self.assertEqual(summary["discount_total"], 1_100_000 - 1_062_000)
        self.assertEqual(summarize([])["status"], "ok")


if __name__ == "__main__":
    unittest.main()
