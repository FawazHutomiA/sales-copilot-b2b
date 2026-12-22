"""Tes analitik: import penjualan dan target, eksekusi SQL terkunci per tenant, dashboard, agent, HTTP."""

import json
import unittest
from datetime import date

import analytics
import auth
import catalog
import chat
import sales_data
from fastapi.testclient import TestClient
from test_agent import FakeClient, call, last_result
from testlib import TEST_PASSWORD, add_member, fresh_database, leave_empty, new_company

tearDownModule = leave_empty

TODAY = date(2026, 12, 21)
PRODUCTS = """sku,nama,kategori,satuan,harga_pokok,harga_dasar
SMN-50,Semen 50 kg,Semen,sak,52000,64000
CAT-5,Cat Tembok 5 kg,Cat,galon,30000,45000
"""
CUSTOMERS = """nama,tipe,kota,wilayah,email_sales
TB Rejeki,toko,Bekasi,Barat,sales@satu.test
TB Makmur,toko,Bogor,Selatan,sales@satu.test
"""
INVOICES = """nomor_faktur;tanggal;pelanggan;sku;jumlah;harga_satuan;diskon_persen
F-001;2026-11-03;TB Rejeki;SMN-50;100;64.000;5
F-001;2026-11-03;TB Rejeki;CAT-5;10;45000;
F-002;05/12/2026;TB Makmur;SMN-50;20;64000;0
"""
TARGETS = """bulan,email_sales,target
2026-12,sales@satu.test,10.000.000
11/2026,sales@satu.test,5000000
"""


class AnalyticsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.conn = fresh_database()
        cls.owner = new_company(cls.conn, "PT Satu", "owner@satu.test")
        cls.manager = add_member(cls.conn, cls.owner, "manager", "manager@satu.test")
        cls.sales = add_member(cls.conn, cls.owner, "sales", "sales@satu.test", "Rina Sales")
        catalog.import_products(cls.conn, cls.owner, PRODUCTS)
        catalog.import_customers(cls.conn, cls.owner, CUSTOMERS)
        cls.invoice_result = sales_data.import_invoices(cls.conn, cls.owner, INVOICES, today=TODAY)
        sales_data.import_targets(cls.conn, cls.owner, TARGETS)

        cls.other = new_company(cls.conn, "PT Dua", "owner@dua.test")
        catalog.import_products(cls.conn, cls.other, "sku,nama,kategori,satuan,harga_pokok,harga_dasar\n"
                                                     "RAHASIA,Produk Rahasia Dua,Lain,pcs,1,999999\n")
        catalog.import_customers(cls.conn, cls.other, "nama,tipe,wilayah\nPelanggan Rahasia Dua,toko,Timur\n")
        sales_data.import_invoices(cls.conn, cls.other,
                                   "nomor_faktur,tanggal,pelanggan,sku,jumlah,harga_satuan\n"
                                   "D-1,2026-12-01,Pelanggan Rahasia Dua,RAHASIA,7,999999\n", today=TODAY)

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()

    def sql(self, user, query):
        return analytics.run_sql(self.conn, user, query)

    # ------------------------------------------------------------ import

    def test_invoice_import_totals_and_margin(self):
        self.assertEqual(self.invoice_result, {"created": 2, "updated": 0})
        rows = self.sql(self.manager, "SELECT nomor_faktur, total FROM invoices ORDER BY 1")["rows"]
        self.assertEqual(rows, [["F-001", 64_000 * 100 * 95 // 100 + 450_000], ["F-002", 1_280_000]])
        margin = self.sql(self.manager, "SELECT sum(margin) FROM sales_lines WHERE nomor_faktur = 'F-002'")["rows"]
        self.assertEqual(margin, [[(64_000 - 52_000) * 20]])
        sales = self.sql(self.manager, "SELECT DISTINCT sales FROM invoices")["rows"]
        self.assertEqual(sales, [["Rina Sales"]])  # dari pemegang pelanggan

    def test_invoice_import_replaces_same_number_and_reports_rows(self):
        again = sales_data.import_invoices(self.conn, self.owner, INVOICES, today=TODAY)
        self.assertEqual(again, {"created": 0, "updated": 2})
        self.assertEqual(self.sql(self.manager, "SELECT count(*) FROM sales_lines")["rows"], [[3]])
        bad = ("nomor_faktur,tanggal,pelanggan,sku,jumlah,harga_satuan\n"
               "X-1,2027-01-01,TB Rejeki,SMN-50,1,64000\n"
               "X-2,2026-12-01,Tidak Ada,SMN-50,1,64000\n"
               "X-3,2026-12-01,TB Rejeki,ZZZ,0,abc\n")
        with self.assertRaises(catalog.CsvImportError) as ctx:
            sales_data.import_invoices(self.conn, self.owner, bad, today=TODAY)
        messages = " ".join(e["message"] for e in ctx.exception.errors)
        for expected in ("masa depan", "Tidak Ada belum ada", "SKU ZZZ", "Jumlah", "harga_satuan"):
            self.assertIn(expected, messages)
        with self.assertRaises(auth.AppError):
            sales_data.import_invoices(self.conn, self.sales, INVOICES, today=TODAY)

    def test_import_refreshes_table_statistics(self):
        """Statistik lama membuat query dashboard melewati batas waktu tepat setelah import besar."""
        for table in ("products", "customers", "invoices", "invoice_lines", "sales_targets"):
            row = self.conn.execute(
                f"SELECT (SELECT reltuples FROM pg_class WHERE oid = '{table}'::regclass) AS known, "
                f"(SELECT count(*) FROM {table}) AS actual").fetchone()
            self.assertEqual(int(row["known"]), row["actual"], table)

    def test_targets(self):
        rows = self.sql(self.manager, "SELECT to_char(bulan, 'YYYY-MM'), target, realisasi FROM sales_targets WHERE bulan >= '2026-11-01' ORDER BY 1")
        self.assertEqual(rows["rows"], [["2026-11", 5_000_000, 6_530_000], ["2026-12", 10_000_000, 1_280_000]])

    # ------------------------------------------------------------ keamanan eksekusi

    def test_like_with_percent_wildcards(self):
        """Tanpa parameter, % di LIKE tidak boleh dibaca psycopg sebagai penanda parameter."""
        result = self.sql(self.manager, "SELECT DISTINCT produk FROM sales_lines WHERE produk ILIKE '%semen%'")
        self.assertNotIn("error", result)
        self.assertEqual(result["rows"], [["Semen 50 kg"]])

    def test_only_own_tenant_rows_even_without_filter(self):
        for view in ("sales_lines", "invoices", "products", "customers", "sales_targets", "quotes"):
            result = self.sql(self.manager, f"SELECT * FROM {view}")
            self.assertNotIn("Rahasia", json.dumps(result), view)
            self.assertNotIn("RAHASIA", json.dumps(result), view)
        theirs = self.sql(self.other, "SELECT pelanggan, total FROM invoices")["rows"]
        self.assertEqual(theirs, [["Pelanggan Rahasia Dua", 6_999_993]])

    def test_rejections_are_returned_not_raised(self):
        result = self.sql(self.manager, "SELECT set_config('app.tenant_id', '%s', true)" % self.other["tenant_id"])
        self.assertTrue(result["rejected"])
        self.assertIn("error", self.sql(self.manager, "SELECT kolom_tidak_ada FROM invoices"))
        self.assertIn("users", self.sql(self.manager, "SELECT * FROM users")["error"])

    def test_database_layer_is_read_only_even_without_guard(self):
        import psycopg
        for raw in ("DELETE FROM analytics.invoices", "SELECT * FROM public.invoices",
                    "SELECT * FROM public.users", "SELECT 1 FROM analytics.invoices FOR UPDATE"):
            with self.assertRaises(psycopg.Error, msg=raw):
                analytics._execute(self.conn, self.manager["tenant_id"], raw)

    def test_sales_cannot_use_analytics(self):
        for fn in (lambda: self.sql(self.sales, "SELECT 1"), lambda: analytics.dashboard(self.conn, self.sales),
                   lambda: analytics.AnalyticsTools(self.conn, self.sales)):
            with self.assertRaises(auth.AppError) as ctx:
                fn()
            self.assertEqual(ctx.exception.status, 403)

    # ------------------------------------------------------------ dashboard

    def test_dashboard(self):
        d = analytics.dashboard(self.conn, self.manager)
        self.assertEqual(d["month"], "2026-12-01")
        self.assertEqual((d["kpi"]["revenue"], d["kpi"]["revenue_previous"]), (1_280_000, 6_530_000))
        self.assertEqual(d["kpi"]["target_pct"], 12.8)
        self.assertEqual([m["month"] for m in d["monthly"]], ["2026-11-01", "2026-12-01"])
        self.assertEqual(d["regions"], [{"region": "Selatan", "revenue": 1_280_000}])
        self.assertEqual(d["sales"], [{"name": "Rina Sales", "actual": 1_280_000, "target": 10_000_000}])
        self.assertEqual(d["top_products"][0]["name"], "Semen 50 kg")
        empty = new_company(self.conn, "PT Kosong", "owner@kosong.test")
        self.assertEqual(analytics.dashboard(self.conn, empty), {"month": None, "pipeline": {}})

    # ------------------------------------------------------------ agent

    def test_agent_runs_sql_and_keeps_result_for_screen(self):
        client = FakeClient([
            [call("jalankan_sql", sql="SELECT * FROM users", judul="Coba")],
            lambda inputs: [call("jalankan_sql", judul="Penjualan per bulan",
                                 sql="SELECT to_char(bulan,'YYYY-MM') AS bulan, sum(pendapatan) AS pendapatan "
                                     "FROM sales_lines GROUP BY 1 ORDER BY 1",
                                 grafik={"jenis": "garis", "x": "bulan", "y": "pendapatan"})],
            "Penjualan Desember Rp1,28 juta, turun dari Rp6,53 juta di November.",
        ])
        thread = chat.ask(self.conn, client, self.manager, None, "Penjualan per bulan gimana?", TODAY)
        answer = thread["messages"][-1]
        self.assertEqual(thread["trace"], ["jalankan_sql", "jalankan_sql"])
        self.assertIn("tidak ada", json.dumps(client.inputs[1][-1]))  # penolakan dikirim balik ke model
        self.assertEqual(len(answer["results"]), 1)
        result = answer["results"][0]
        self.assertEqual(result["rows"], [["2026-11", 6_530_000], ["2026-12", 1_280_000]])
        self.assertEqual(result["chart"], {"type": "line", "x": "bulan", "y": "pendapatan"})
        self.assertIn("LIMIT 500", result["sql"])
        self.assertIn("sales_lines", client.systems[0])
        with self.conn.transaction():
            feature = self.conn.execute(
                "SELECT feature FROM llm_calls WHERE user_id = %s ORDER BY id DESC LIMIT 1", (self.manager["id"],)
            ).fetchone()["feature"]
        self.assertEqual(feature, "analytics")
        # percakapan analitik tidak tercampur dengan asisten penawaran, dan pribadi
        self.assertEqual([t["id"] for t in chat.list_threads(self.conn, self.manager, "analytics")], [thread["id"]])
        self.assertNotIn(thread["id"], [t["id"] for t in chat.list_threads(self.conn, self.manager, "quote")])
        with self.assertRaises(auth.AppError):
            chat.get_thread(self.conn, self.owner, thread["id"], "analytics")

    def test_bad_chart_spec_is_dropped(self):
        tools = analytics.AnalyticsTools(self.conn, self.manager)
        tools.run("jalankan_sql", {"sql": "SELECT pelanggan, kota FROM customers", "judul": "x",
                                   "grafik": {"jenis": "batang", "x": "pelanggan", "y": "kota"}})
        self.assertIsNone(tools.results[0]["chart"])
        self.assertIn("error", tools.run("hapus_data", {}))

    def test_sales_cannot_ask(self):
        with self.assertRaises(auth.AppError):
            chat.ask(self.conn, FakeClient([]), self.sales, None, "omzet?", TODAY)

    # ------------------------------------------------------------ HTTP

    def test_http(self):
        import main
        client = TestClient(main.app)
        headers = {"x-niaga": "1"}
        login = client.post("/api/auth/login", headers=headers,
                            json={"email": "manager@satu.test", "password": TEST_PASSWORD})
        self.assertEqual(login.status_code, 200)
        self.assertEqual(client.get("/api/analytics/dashboard").json()["month"], "2026-12-01")
        csv = "bulan,email_sales,target\n2026-10,sales@satu.test,1000\n"
        self.assertEqual(client.post("/api/targets/import", headers=headers, json={"csv": csv}).json(),
                         {"created": 1, "updated": 0})
        guest = TestClient(main.app)
        self.assertEqual(guest.get("/api/analytics/dashboard").status_code, 401)
        guest.post("/api/auth/login", headers=headers, json={"email": "sales@satu.test", "password": TEST_PASSWORD})
        self.assertEqual(guest.get("/api/analytics/dashboard").status_code, 403)
        self.assertEqual(guest.get("/api/analytics/threads").status_code, 403)


if __name__ == "__main__":
    unittest.main()
