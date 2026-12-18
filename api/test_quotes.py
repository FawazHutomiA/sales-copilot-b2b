"""Tes draf penawaran: harga, aturan diskon per peran, akses, nomor, ubah, dan hapus."""

import unittest
from datetime import date

import auth
import catalog
import quotes
from testlib import add_member, fresh_database, leave_empty, new_company

tearDownModule = leave_empty

TODAY = date(2026, 12, 18)
PRODUCTS = """sku,nama,kategori,satuan,harga_pokok,harga_dasar
SMN-50,Semen 50 kg,Semen,sak,80000,100000
TIPIS,Produk Margin Tipis,Lain,pcs,95000,100000
"""


class QuoteTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.conn = fresh_database()
        cls.owner = new_company(cls.conn, "PT Satu", "owner@satu.test")
        cls.manager = add_member(cls.conn, cls.owner, "manager", "manager@satu.test")
        cls.sales = add_member(cls.conn, cls.owner, "sales", "sales@satu.test")
        cls.sales2 = add_member(cls.conn, cls.owner, "sales", "sales2@satu.test")
        catalog.import_products(cls.conn, cls.owner, PRODUCTS)
        catalog.import_customers(
            cls.conn, cls.owner,
            "nama,tipe,kota,wilayah,email_sales\n"
            "TB Rejeki,toko,Bekasi,Barat,sales@satu.test\n"
            "TB Lain,toko,Bogor,Barat,sales2@satu.test\n",
        )
        cls.products = {p["sku"]: p["id"] for p in catalog.list_products(cls.conn, cls.owner)}
        cls.customers = {c["name"]: c["id"] for c in catalog.list_customers(cls.conn, cls.owner)}
        cls.other = new_company(cls.conn, "PT Dua", "owner@dua.test")

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()

    def lines(self, qty=1, discount=0, sku="SMN-50"):
        return [{"product_id": self.products[sku], "qty": qty, "discount_pct": discount}]

    def create(self, user, discount=0, customer="TB Rejeki", qty=1):
        return quotes.create(self.conn, user, self.customers[customer], self.lines(qty, discount), today=TODAY)

    def assert_error(self, status, fn, *args, **kwargs):
        with self.assertRaises(auth.AppError) as ctx:
            fn(*args, **kwargs)
        self.assertEqual(ctx.exception.status, status)
        return ctx.exception.message

    def test_preview_uses_tier_and_hides_cost_from_sales(self):
        result = quotes.preview(self.conn, self.sales, self.customers["TB Rejeki"], self.lines(qty=10, discount=2))
        line = result["lines"][0]
        self.assertEqual((line["tier_name"], line["tier_price"], line["unit_price"]), ("Grosir", 97_000, 95_060))
        self.assertEqual(result["summary"]["total"], 950_600)
        self.assertNotIn("unit_cost", line)
        self.assertNotIn("margin_pct", result["summary"])
        as_owner = quotes.preview(self.conn, self.owner, self.customers["TB Rejeki"], self.lines(qty=10))
        self.assertIn("unit_cost", as_owner["lines"][0])

    def test_sales_needs_approval_manager_does_not(self):
        self.assertTrue(quotes.preview(self.conn, self.sales, self.customers["TB Rejeki"], self.lines(discount=8))["needs_approval"])
        self.assertFalse(quotes.preview(self.conn, self.manager, self.customers["TB Rejeki"], self.lines(discount=8))["needs_approval"])
        saved = self.create(self.sales, discount=8)
        self.assertEqual((saved["status"], saved["check_status"], saved["needs_approval"]), ("draft", "approval", True))

    def test_rules_block_saving(self):
        message = self.assert_error(400, self.create, self.manager, 15)
        self.assertIn("melebihi batas", message)
        message = self.assert_error(400, quotes.create, self.conn, self.owner, self.customers["TB Rejeki"],
                                    self.lines(discount=1, sku="TIPIS"), today=TODAY)
        self.assertIn("margin minimum", message)

    def test_numbering_and_validity(self):
        first, second = self.create(self.owner), self.create(self.owner)
        self.assertRegex(first["number"], r"^PN-2612-\d{4}$")
        self.assertEqual(int(second["number"][-4:]), int(first["number"][-4:]) + 1)
        self.assertEqual(first["valid_until"], "2026-12-25")

    def test_sales_scope(self):
        mine = self.create(self.sales)
        self.assert_error(404, self.create, self.sales, 0, "TB Lain")  # pelanggan sales lain
        self.assert_error(404, quotes.get, self.conn, self.sales2, mine["id"])
        self.assertEqual(quotes.get(self.conn, self.manager, mine["id"])["number"], mine["number"])
        numbers = {q["number"] for q in quotes.list_quotes(self.conn, self.sales2)}
        self.assertNotIn(mine["number"], numbers)

    def test_update_and_delete_draft(self):
        quote = self.create(self.sales, qty=1)
        updated = quotes.update(self.conn, self.sales, quote["id"], self.customers["TB Rejeki"],
                                self.lines(qty=50), "Kirim minggu depan", today=TODAY)
        self.assertEqual((updated["lines"][0]["tier_name"], updated["total"]), ("Partai", 94_000 * 50))
        self.assertEqual(updated["note"], "Kirim minggu depan")
        self.assert_error(404, quotes.delete, self.conn, self.sales2, quote["id"])
        quotes.delete(self.conn, self.sales, quote["id"])
        self.assert_error(404, quotes.get, self.conn, self.sales, quote["id"])

    def test_only_drafts_can_change(self):
        quote = self.create(self.owner)
        self.conn.execute("UPDATE quotes SET status = 'sent' WHERE id = %s", (quote["id"],))
        self.assert_error(409, quotes.delete, self.conn, self.owner, quote["id"])

    def test_other_company_cannot_reach_quote_or_products(self):
        quote = self.create(self.owner)
        self.assert_error(404, quotes.get, self.conn, self.other, quote["id"])
        # Pelanggan dan produk PT Satu tidak terlihat dari PT Dua.
        self.assert_error(404, quotes.preview, self.conn, self.other, self.customers["TB Rejeki"], self.lines())

    def test_invalid_lines(self):
        customer = self.customers["TB Rejeki"]
        self.assert_error(400, quotes.preview, self.conn, self.owner, customer, [])
        self.assert_error(400, quotes.preview, self.conn, self.owner, customer, self.lines(qty=0))
        self.assert_error(400, quotes.preview, self.conn, self.owner, customer, self.lines(discount=1.234))
        self.assert_error(400, quotes.preview, self.conn, self.owner, customer,
                          [{"product_id": 999999, "qty": 1, "discount_pct": 0}])


if __name__ == "__main__":
    unittest.main()
