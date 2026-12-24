"""Tes import CSV dan daftar produk/pelanggan."""

import unittest

import auth
import catalog
from testlib import add_member, fresh_database, leave_empty, new_company

tearDownModule = leave_empty

PRODUCTS = """sku;nama;kategori;satuan;isi;harga_pokok;harga_dasar;stok
SMN-50;Semen Portland 50 kg;Semen;sak;50 kg;Rp 58.000;65.000;120
CAT-5;Cat Tembok Putih 5 kg;Cat;galon;5 kg;98000;115000;
"""

CUSTOMERS = """nama,tipe,kota,wilayah,email_sales
TB Sumber Rejeki,toko bangunan,Bekasi,Jabodetabek,sales@satu.test
CV Karya Beton,kontraktor,Bogor,Jabodetabek,
"""


class CatalogTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.conn = fresh_database()
        cls.owner = new_company(cls.conn, "PT Satu", "owner@satu.test")
        cls.sales = add_member(cls.conn, cls.owner, "sales", "sales@satu.test")
        cls.other = new_company(cls.conn, "PT Dua", "owner@dua.test")

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()

    def test_1_import_products_then_update(self):
        self.assertEqual(catalog.import_products(self.conn, self.owner, PRODUCTS), {"created": 2, "updated": 0})
        changed = PRODUCTS.replace("65.000", "66.000")
        self.assertEqual(catalog.import_products(self.conn, self.owner, changed), {"created": 0, "updated": 2})
        products = {p["sku"]: p for p in catalog.list_products(self.conn, self.owner)}
        self.assertEqual(products["SMN-50"]["base_price"], 66_000)
        self.assertEqual(products["SMN-50"]["cost_price"], 58_000)
        self.assertEqual(products["CAT-5"]["stock"], 0)
        self.assertEqual(products["SMN-50"]["category"], "Semen")

    def test_2_bad_rows_save_nothing(self):
        bad = ("sku,nama,kategori,satuan,harga_pokok,harga_dasar\n"
               "BRU-1,Bata Ringan,Bata,pcs,9000,8000\n"
               "BRU-2,Bata Merah,Bata,pcs,abc,1500\n"
               "BRU-2,Bata Merah,Bata,pcs,1000,1500\n")
        with self.assertRaises(catalog.CsvImportError) as ctx:
            catalog.import_products(self.conn, self.owner, bad)
        messages = [(e["row"], e["message"]) for e in ctx.exception.errors]
        self.assertIn((2, "harga_dasar tidak boleh di bawah harga_pokok."), messages)
        self.assertTrue(any(row == 3 and "harga_pokok" in m for row, m in messages))
        self.assertTrue(any(row == 4 and "sudah ada di baris 3" in m for row, m in messages))
        skus = {p["sku"] for p in catalog.list_products(self.conn, self.owner)}
        self.assertNotIn("BRU-1", skus)

    def test_3_missing_columns(self):
        with self.assertRaises(catalog.CsvImportError) as ctx:
            catalog.import_products(self.conn, self.owner, "sku,nama\nA,B\n")
        self.assertIn("kategori", ctx.exception.message)

    def test_4_sales_cannot_import_and_cannot_see_cost(self):
        with self.assertRaises(auth.AppError) as ctx:
            catalog.import_products(self.conn, self.sales, PRODUCTS)
        self.assertEqual(ctx.exception.status, 403)
        self.assertTrue(all(p["cost_price"] is None for p in catalog.list_products(self.conn, self.sales)))

    def test_5_customers_and_sales_scope(self):
        result = catalog.import_customers(self.conn, self.owner, CUSTOMERS)
        self.assertEqual(result, {"created": 2, "updated": 0})
        everyone = {c["name"]: c for c in catalog.list_customers(self.conn, self.owner)}
        self.assertEqual(everyone["TB Sumber Rejeki"]["sales_name"], self.sales["name"])
        self.assertEqual(everyone["CV Karya Beton"]["sales_name"], self.owner["name"])
        own = [c["name"] for c in catalog.list_customers(self.conn, self.sales)]
        self.assertEqual(own, ["TB Sumber Rejeki"])

    def test_6_unknown_sales_email_rejected(self):
        with self.assertRaises(catalog.CsvImportError) as ctx:
            catalog.import_customers(self.conn, self.owner, "nama,tipe,wilayah,email_sales\nX,toko,Y,owner@dua.test\n")
        self.assertIn("bukan anggota aktif", ctx.exception.errors[0]["message"])

    def test_6b_search_matches_each_word(self):
        def skus(q):
            return [p["sku"] for p in catalog.list_products(self.conn, self.owner, q)]
        self.assertEqual(skus("semen 50"), ["SMN-50"])
        self.assertEqual(skus("portland semen"), ["SMN-50"])  # urutan kata bebas
        self.assertEqual(skus("cat semen"), [])  # semua kata harus cocok
        self.assertEqual(skus("50%"), [])  # % dicari sebagai huruf, bukan pola
        names = [c["name"] for c in catalog.list_customers(self.conn, self.owner, "rejeki bekasi")]
        self.assertEqual(names, ["TB Sumber Rejeki"])

    def test_7_other_company_sees_nothing(self):
        self.assertEqual(catalog.list_products(self.conn, self.other), [])
        self.assertEqual(catalog.list_customers(self.conn, self.other), [])

    def test_money_parsing(self):
        for text, value in [("12500", 12500), ("12.500", 12500), ("Rp12.500", 12500), ("1,250,000", 1250000)]:
            self.assertEqual(catalog.parse_money(text), value)
        for text in ("12,5", "abc", "-100", "1.2.3"):
            self.assertIsNone(catalog.parse_money(text))


if __name__ == "__main__":
    unittest.main()
