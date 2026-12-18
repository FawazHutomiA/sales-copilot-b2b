"""Tes data uji: akun, kelengkapan data, dan pembuatan ulang yang aman."""

import unittest
from datetime import date

import auth
import fixtures
from testlib import fresh_database, leave_empty

tearDownModule = leave_empty

PASSWORD = "rahasia-uji-123"
UNTIL = date(2026, 12, 18)


class SeedTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.conn = fresh_database()
        cls.customer = auth.signup(cls.conn, "PT Pelanggan Asli", "Owner", "owner@asli.test", PASSWORD)
        cls.first = fixtures.seed_demo(cls.conn, PASSWORD, UNTIL, scale=0.05)

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()

    def count(self, sql, *params):
        return self.conn.execute(sql, params).fetchone()["n"]

    def test_demo_accounts_can_log_in(self):
        for tenant in self.first:
            for email in tenant["login"]:
                with self.subTest(email=email):
                    user = auth.authenticate(self.conn, email, PASSWORD, ip=email)
                    self.assertEqual(user["tenant_id"], tenant["tenant_id"])

    def test_other_sales_accounts_cannot_log_in(self):
        with self.assertRaises(auth.AuthError):
            auth.authenticate(self.conn, "budi@nusa-niaga.test", PASSWORD, ip="x")

    def test_data_covers_twelve_months_with_targets(self):
        for tenant in self.first:
            tid = tenant["tenant_id"]
            with self.subTest(company=tenant["company"]):
                months = self.count(
                    "SELECT count(DISTINCT date_trunc('month', invoice_date)) AS n FROM invoices "
                    "WHERE tenant_id = %s", tid,
                )
                self.assertEqual(months, 12)
                self.assertEqual(self.count(
                    "SELECT max(invoice_date) <= %s AND min(invoice_date) >= %s AS n FROM invoices "
                    "WHERE tenant_id = %s", UNTIL, date(2026, 1, 1), tid), True)
                sales = self.count("SELECT count(*) AS n FROM users WHERE tenant_id = %s AND role = 'sales'", tid)
                targets = self.count("SELECT count(*) AS n FROM sales_targets WHERE tenant_id = %s", tid)
                self.assertEqual(targets, sales * 12)

    def test_invoice_totals_match_lines_and_prices_stay_above_cost(self):
        mismatched = self.count(
            "SELECT count(*) AS n FROM invoices i WHERE total <> "
            "(SELECT sum(line_total) FROM invoice_lines l WHERE l.tenant_id = i.tenant_id AND l.invoice_id = i.id)"
        )
        self.assertEqual(mismatched, 0)
        self.assertEqual(self.count("SELECT count(*) AS n FROM invoice_lines WHERE line_total < unit_cost * qty"), 0)

    def test_reseed_replaces_only_demo_tenants(self):
        again = fixtures.seed_demo(self.conn, PASSWORD, UNTIL, scale=0.05)
        self.assertEqual(self.count("SELECT count(*) AS n FROM tenants WHERE is_demo"), 2)
        self.assertEqual(self.count("SELECT count(*) AS n FROM tenants WHERE id = %s", self.customer["tenant_id"]), 1)
        self.assertEqual([t["invoices"] for t in again], [t["invoices"] for t in self.first])  # deterministik
        type(self).first = again


if __name__ == "__main__":
    unittest.main()
