"""Tes pemeriksa SQL analitik (tanpa database)."""

import unittest

from sql_guard import MAX_ROWS, SqlRejected, check


class SqlGuardTest(unittest.TestCase):
    def rejected(self, sql: str) -> str:
        with self.assertRaises(SqlRejected, msg=sql) as ctx:
            check(sql)
        return str(ctx.exception)

    def test_allows_analytical_selects(self):
        for sql in (
            "SELECT bulan, sum(pendapatan) FROM sales_lines GROUP BY 1 ORDER BY 1",
            "select * from analytics.invoices where tanggal >= current_date - interval '3 months'",
            "WITH m AS (SELECT bulan, sum(pendapatan) p FROM sales_lines GROUP BY 1) "
            "SELECT to_char(bulan, 'YYYY-MM'), round(p / 1e6, 1), rank() OVER (ORDER BY p DESC) FROM m",
            "SELECT sales, sum(total) FILTER (WHERE status = 'sent') FROM quotes GROUP BY 1",
            "SELECT produk FROM products UNION ALL SELECT pelanggan FROM customers",
            "SELECT sales, realisasi::numeric / nullif(target, 0) * 100 FROM sales_targets",
            "SELECT pelanggan FROM customers c WHERE EXISTS (SELECT 1 FROM invoices i WHERE i.pelanggan = c.pelanggan);",
        ):
            self.assertIn("LIMIT", check(sql), sql)

    def test_keeps_every_condition(self):
        """AND/OR pernah ditolak sebagai "fungsi", sehingga model membuang syarat dan jawabannya salah."""
        kept = check("SELECT sum(total) FROM invoices WHERE bulan >= '2026-07-01' AND bulan <= '2026-09-01' "
                     "AND (wilayah = 'Jakarta' OR NOT sales ILIKE '%andi%')")
        for part in ("2026-07-01", "2026-09-01", " AND ", " OR ", "NOT "):
            self.assertIn(part, kept)

    def test_allows_common_postgres_forms(self):
        for sql in (
            "SELECT 1 FROM invoices WHERE sales = ANY(ARRAY['a', 'b']) AND pelanggan ~* 'toko'",
            "SELECT 1 FROM invoices WHERE bulan = to_date('2026-11', 'YYYY-MM') OR bulan = make_date(2026, 11, 1)",
            "SELECT sales, bool_or(realisasi >= target) FROM sales_targets GROUP BY 1",
        ):
            check(sql)

    def test_forbidden_functions_stay_rejected_inside_conditions(self):
        self.assertIn("tidak diizinkan", self.rejected("SELECT 1 FROM invoices WHERE total > 1 AND pg_sleep(9) IS NULL"))
        self.assertIn("tidak ada", self.rejected("SELECT 1 FROM invoices WHERE total > 1 OR total IN (SELECT id FROM users)"))

    def test_forces_limit(self):
        self.assertTrue(check("SELECT * FROM invoices").endswith(f"LIMIT {MAX_ROWS}"))
        self.assertTrue(check("SELECT * FROM invoices LIMIT 100000").endswith(f"LIMIT {MAX_ROWS}"))
        self.assertTrue(check("SELECT * FROM invoices LIMIT 10").endswith("LIMIT 10"))

    def test_rejects_writes_and_multiple_statements(self):
        for sql in ("DELETE FROM invoices", "UPDATE invoices SET total = 0", "INSERT INTO invoices VALUES (1)",
                    "DROP VIEW analytics.invoices", "SELECT 1; DELETE FROM invoices", "SET ROLE app_rw",
                    "COPY invoices TO STDOUT", "SELECT * INTO salinan FROM invoices",
                    "SELECT * FROM invoices FOR UPDATE", "", "   ;  "):
            self.rejected(sql)

    def test_rejects_tables_outside_analytics_views(self):
        for sql in ("SELECT * FROM users", "SELECT * FROM public.invoices", "SELECT * FROM pg_catalog.pg_class",
                    "SELECT * FROM information_schema.tables", "SELECT (SELECT password_hash FROM users LIMIT 1)",
                    "SELECT * FROM invoices i JOIN sessions s ON true", "SELECT * FROM generate_series(1, 3)"):
            self.rejected(sql)

    def test_rejects_functions_that_can_switch_tenant_or_touch_the_server(self):
        for name, sql in (
            ("set_config", "SELECT set_config('app.tenant_id', '00000000-0000-0000-0000-000000000000', true)"),
            ("current_setting", "SELECT current_setting('app.tenant_id')"),
            ("pg_sleep", "SELECT pg_sleep(10)"),
            ("pg_read_file", "SELECT pg_read_file('/etc/passwd')"),
            ("dblink", "SELECT dblink('host=x', 'select 1')"),
            ("query_to_xml", "SELECT query_to_xml('select * from users', true, true, '')"),
        ):
            self.assertIn("tidak diizinkan", self.rejected(sql), name)


if __name__ == "__main__":
    unittest.main()
