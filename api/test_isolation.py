"""Tes isolasi tenant: RLS, hak role database, foreign key, dan view analitik.

Dua tenant demo (versi kecil) dan satu tenant hasil pendaftaran. Setiap tes memastikan data satu
tenant tidak bisa dibaca, diubah, atau dianalisis dari tenant lain.
"""

import unittest
from datetime import date

import psycopg

import auth
import fixtures
from db import as_tenant
from testlib import fresh_database, leave_empty

tearDownModule = leave_empty

PASSWORD = "rahasia-uji-123"
TENANT_TABLES = [
    "users", "tenant_settings", "price_tiers", "glossary", "regions", "categories", "products",
    "customers", "sales_targets", "invoices", "invoice_lines", "audit_log", "quotes", "quote_lines",
    "chat_threads", "llm_calls",
]
EMPTY_IN_FIXTURES = {"audit_log", "quotes", "quote_lines", "chat_threads", "llm_calls"}
ANALYTICS_VIEWS = ["sales_lines", "invoices", "sales_targets", "products", "customers"]


class IsolationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.conn = fresh_database()
        demo = fixtures.seed_demo(cls.conn, PASSWORD, date(2026, 12, 18), scale=0.05)
        cls.a, cls.b = demo[0]["tenant_id"], demo[1]["tenant_id"]
        cls.c = auth.signup(cls.conn, "PT Kosong", "Owner Kosong", "owner@kosong.test", PASSWORD)["tenant_id"]

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()

    def rows(self, tenant, sql, role="app_rw", params=()):
        with as_tenant(self.conn, tenant, role):
            return self.conn.execute(sql, params).fetchall()

    def assert_denied(self, tenant, sql, role="app_rw", params=()):
        with self.assertRaises(psycopg.errors.InsufficientPrivilege):
            self.rows(tenant, sql, role, params)

    def test_every_table_only_shows_own_tenant(self):
        for table in TENANT_TABLES:
            for tenant in (self.a, self.b):
                with self.subTest(table=table, tenant=str(tenant)):
                    rows = self.rows(tenant, f"SELECT DISTINCT tenant_id FROM {table}")
                    seen = {r["tenant_id"] for r in rows}
                    self.assertLessEqual(seen, {tenant})
                    if table not in EMPTY_IN_FIXTURES:  # data uji tidak membuat audit atau penawaran
                        self.assertEqual(seen, {tenant})
        self.assertEqual([r["id"] for r in self.rows(self.a, "SELECT id FROM tenants")], [self.a])

    def test_new_tenant_sees_no_demo_data(self):
        for table in ("products", "customers", "invoices", "invoice_lines", "regions"):
            with self.subTest(table=table):
                self.assertEqual(self.rows(self.c, f"SELECT count(*) AS n FROM {table}")[0]["n"], 0)

    def test_no_tenant_set_means_no_rows(self):
        with self.conn.transaction():
            self.conn.execute("SET LOCAL ROLE app_rw")
            for table in TENANT_TABLES + ["tenants"]:
                with self.subTest(table=table):
                    n = self.conn.execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"]
                    self.assertEqual(n, 0)

    def test_cannot_write_into_other_tenant(self):
        with self.assertRaises(psycopg.errors.InsufficientPrivilege):  # WITH CHECK dari RLS
            with as_tenant(self.conn, self.a):
                self.conn.execute(
                    "INSERT INTO glossary (tenant_id, term, meaning) VALUES (%s, 'x', 'y')", (self.b,)
                )
        with as_tenant(self.conn, self.a):
            changed = self.conn.execute(
                "UPDATE products SET base_price = 1 WHERE tenant_id = %s", (self.b,)
            ).rowcount
            deleted = self.conn.execute("DELETE FROM glossary WHERE tenant_id = %s", (self.b,)).rowcount
        self.assertEqual((changed, deleted), (0, 0))
        with self.assertRaises(psycopg.errors.InsufficientPrivilege):  # tidak bisa memindahkan baris
            with as_tenant(self.conn, self.a):
                self.conn.execute("UPDATE glossary SET tenant_id = %s", (self.b,))

    def test_foreign_keys_cannot_cross_tenants(self):
        region_b = self.conn.execute(
            "SELECT id FROM regions WHERE tenant_id = %s LIMIT 1", (self.b,)
        ).fetchone()["id"]
        sales_a = self.conn.execute(
            "SELECT id FROM users WHERE tenant_id = %s AND role = 'sales' LIMIT 1", (self.a,)
        ).fetchone()["id"]
        with self.assertRaises(psycopg.errors.ForeignKeyViolation):
            with as_tenant(self.conn, self.a):
                self.conn.execute(
                    "INSERT INTO customers (tenant_id, name, type, region_id, sales_id) "
                    "VALUES (%s, 'Toko Nyasar', 'kelontong', %s, %s)", (self.a, region_b, sales_a),
                )

    def test_app_role_cannot_read_secrets(self):
        self.assert_denied(self.a, "SELECT password_hash FROM users")
        for table in ("sessions", "invites", "auth_events", "api_keys"):
            with self.subTest(table=table):
                self.assert_denied(self.a, f"SELECT * FROM {table}")
        self.assert_denied(self.a, "INSERT INTO users (tenant_id, email, name, password_hash, role) "
                                   "VALUES (current_tenant(), 'x@x.test', 'X', 'h', 'owner')")
        self.assert_denied(self.a, "UPDATE tenants SET plan = 'pro', is_demo = false")

    def test_analytics_views_are_tenant_scoped(self):
        for view in ANALYTICS_VIEWS:
            with self.subTest(view=view):
                a = self.rows(self.a, f"SELECT count(*) AS n FROM analytics.{view}", "app_analytics")[0]["n"]
                b = self.rows(self.b, f"SELECT count(*) AS n FROM analytics.{view}", "app_analytics")[0]["n"]
                c = self.rows(self.c, f"SELECT count(*) AS n FROM analytics.{view}", "app_analytics")[0]["n"]
                self.assertGreater(a, 0)
                self.assertGreater(b, 0)
                self.assertEqual(c, 0)
        # Nama produk tenant B tidak muncul di analitik tenant A.
        names_a = {r["produk"] for r in self.rows(self.a, "SELECT produk FROM analytics.products", "app_analytics")}
        self.assertNotIn("Semen Portland 50 kg", names_a)
        self.assertIn("Mie Instan Goreng", names_a)

    def test_analytics_totals_match_base_tables(self):
        via_view = self.rows(self.a, "SELECT sum(pendapatan) AS s FROM analytics.sales_lines", "app_analytics")[0]["s"]
        direct = self.conn.execute(
            "SELECT sum(line_total) AS s FROM invoice_lines WHERE tenant_id = %s", (self.a,)
        ).fetchone()["s"]
        self.assertEqual(via_view, direct)

    def test_analytics_role_is_read_only_and_view_only(self):
        for sql in (
            "SELECT * FROM invoices",
            "SELECT * FROM public.users",
            "SELECT * FROM sessions",
            "CREATE TABLE analytics.x (id int)",
        ):
            with self.subTest(sql=sql):
                # Tanpa hak atas skema public, tabel bahkan tidak terlihat (UndefinedTable).
                with self.assertRaises(
                    (psycopg.errors.InsufficientPrivilege, psycopg.errors.UndefinedTable)
                ):
                    self.rows(self.a, sql, "app_analytics")
        for view in ANALYTICS_VIEWS:
            for privilege in ("INSERT", "UPDATE", "DELETE", "TRUNCATE"):
                with self.subTest(view=view, privilege=privilege):
                    granted = self.conn.execute(
                        "SELECT has_table_privilege('app_analytics', %s, %s) AS ok",
                        (f"analytics.{view}", privilege),
                    ).fetchone()["ok"]
                    self.assertFalse(granted)

    def test_as_tenant_rejects_bad_input(self):
        with self.assertRaises(ValueError):
            with as_tenant(self.conn, "1 OR 1=1"):
                pass
        with self.assertRaises(ValueError):
            with as_tenant(self.conn, self.a, role="postgres"):
                pass

    def test_owner_cannot_manage_other_tenant_members(self):
        owner_a = self.conn.execute(
            "SELECT id FROM users WHERE tenant_id = %s AND role = 'owner'", (self.a,)
        ).fetchone()["id"]
        sales_b = self.conn.execute(
            "SELECT id FROM users WHERE tenant_id = %s AND role = 'sales' LIMIT 1", (self.b,)
        ).fetchone()["id"]
        actor = auth.user_for(self.conn, auth.start_session(self.conn, owner_a))
        with self.assertRaises(auth.AuthError) as ctx:
            auth.set_disabled(self.conn, actor, sales_b, True)
        self.assertEqual(ctx.exception.status, 404)
        disabled = self.conn.execute("SELECT disabled FROM users WHERE id = %s", (sales_b,)).fetchone()
        self.assertFalse(disabled["disabled"])
        self.assertNotIn(str(sales_b), {str(m["id"]) for m in auth.team(self.conn, actor)})


if __name__ == "__main__":
    unittest.main()
