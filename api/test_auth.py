"""Tes akun, sesi, undangan, dan tim."""

import unittest
from datetime import datetime, timedelta, timezone

import auth
from testlib import fresh_database, leave_empty

tearDownModule = leave_empty

PASSWORD = "rahasia-uji-123"


class AuthTest(unittest.TestCase):
    def setUp(self):
        self.conn = fresh_database()
        self.owner = auth.signup(self.conn, "PT Uji Satu", "Owner Satu", "owner@satu.test", PASSWORD)

    def tearDown(self):
        self.conn.close()

    def login(self, email, password=PASSWORD, ip="1.1.1.1"):
        return auth.authenticate(self.conn, email, password, ip=ip)

    def session_user(self, user):
        return auth.user_for(self.conn, auth.start_session(self.conn, user["id"]))

    def test_signup_creates_tenant_with_defaults(self):
        row = self.conn.execute(
            "SELECT t.name, s.sales_discount_max, s.manager_discount_max, s.min_margin_pct, "
            "(SELECT count(*) FROM price_tiers p WHERE p.tenant_id = t.id) AS tiers "
            "FROM tenants t JOIN tenant_settings s ON s.tenant_id = t.id WHERE t.id = %s",
            (self.owner["tenant_id"],),
        ).fetchone()
        self.assertEqual(row["name"], "PT Uji Satu")
        self.assertEqual((float(row["sales_discount_max"]), float(row["manager_discount_max"]),
                          float(row["min_margin_pct"])), (5.0, 12.0, 5.0))
        self.assertEqual(row["tiers"], 3)
        self.assertEqual(self.owner["role"], "owner")

    def test_signup_validation(self):
        cases = [
            ("P", "Nama", "a@b.test", PASSWORD, 400),  # nama perusahaan terlalu pendek
            ("PT Dua", "Nama", "bukan-email", PASSWORD, 400),
            ("PT Dua", "Nama", "dua@dua.test", "pendek", 400),
            ("PT Dua", "Nama", "OWNER@satu.test", PASSWORD, 409),  # email sudah dipakai
        ]
        for company, name, email, password, status in cases:
            with self.subTest(email=email):
                with self.assertRaises(auth.AuthError) as ctx:
                    auth.signup(self.conn, company, name, email, password)
                self.assertEqual(ctx.exception.status, status)
        # Pendaftaran yang gagal tidak meninggalkan tenant setengah jadi.
        self.assertEqual(self.conn.execute("SELECT count(*) AS n FROM tenants").fetchone()["n"], 1)

    def test_login_and_session(self):
        user = self.login(" Owner@Satu.test ")
        token = auth.start_session(self.conn, user["id"])
        me = auth.user_for(self.conn, token)
        self.assertEqual((me["email"], me["tenant_name"], me["plan"]), ("owner@satu.test", "PT Uji Satu", "free"))
        auth.end_session(self.conn, token)
        self.assertIsNone(auth.user_for(self.conn, token))
        self.assertIsNone(auth.user_for(self.conn, "token-palsu"))

    def test_session_expires(self):
        past = datetime.now(timezone.utc) - timedelta(days=auth.SESSION_DAYS + 1)
        token = auth.start_session(self.conn, self.owner["id"], now=past)
        self.assertIsNone(auth.user_for(self.conn, token))

    def test_wrong_password_and_lockout(self):
        for _ in range(auth.MAX_FAILURES_PER_USER_IP):
            with self.assertRaises(auth.AuthError) as ctx:
                self.login("owner@satu.test", "salah-salah-salah")
            self.assertEqual(ctx.exception.status, 401)
        with self.assertRaises(auth.AuthError) as ctx:
            self.login("owner@satu.test")  # password benar pun ditahan dari IP yang sama
        self.assertEqual(ctx.exception.status, 429)
        self.assertEqual(self.login("owner@satu.test", ip="2.2.2.2")["id"], self.owner["id"])

    def test_unknown_email_same_error(self):
        with self.assertRaises(auth.AuthError) as ctx:
            self.login("tidak-ada@satu.test")
        self.assertEqual((ctx.exception.status, ctx.exception.message), (401, "Email atau password salah"))

    def test_invite_flow(self):
        owner = self.session_user(self.owner)
        token = auth.create_invite(self.conn, owner, "sales")
        self.assertEqual(auth.invite_info(self.conn, token), {"tenant_name": "PT Uji Satu", "role": "sales"})
        member = auth.accept_invite(self.conn, token, "Sales Satu", "sales@satu.test", PASSWORD)
        self.assertEqual((member["tenant_id"], member["role"]), (self.owner["tenant_id"], "sales"))
        with self.assertRaises(auth.AuthError) as ctx:  # sekali pakai
            auth.accept_invite(self.conn, token, "Orang Lain", "lain@satu.test", PASSWORD)
        self.assertEqual(ctx.exception.status, 404)
        self.assertEqual(self.login("sales@satu.test")["role"], "sales")

    def test_invite_rules(self):
        owner = self.session_user(self.owner)
        with self.assertRaises(auth.AuthError) as ctx:
            auth.create_invite(self.conn, owner, "owner")
        self.assertEqual(ctx.exception.status, 400)
        token = auth.create_invite(self.conn, owner, "manager")
        manager = self.session_user(auth.accept_invite(self.conn, token, "Manajer", "m@satu.test", PASSWORD))
        with self.assertRaises(auth.AuthError) as ctx:
            auth.create_invite(self.conn, manager, "sales")
        self.assertEqual(ctx.exception.status, 403)

    def test_invite_expires(self):
        owner = self.session_user(self.owner)
        past = datetime.now(timezone.utc) - timedelta(days=auth.INVITE_DAYS + 1)
        token = auth.create_invite(self.conn, owner, "sales", now=past)
        with self.assertRaises(auth.AuthError):
            auth.invite_info(self.conn, token)

    def test_team_and_disable(self):
        owner = self.session_user(self.owner)
        token = auth.create_invite(self.conn, owner, "sales")
        sales = auth.accept_invite(self.conn, token, "Sales Satu", "sales@satu.test", PASSWORD)
        sales_token = auth.start_session(self.conn, sales["id"])
        self.assertEqual([m["role"] for m in auth.team(self.conn, owner)], ["owner", "sales"])
        with self.assertRaises(auth.AuthError) as ctx:
            auth.team(self.conn, auth.user_for(self.conn, sales_token))
        self.assertEqual(ctx.exception.status, 403)

        auth.set_disabled(self.conn, owner, sales["id"], True)
        self.assertIsNone(auth.user_for(self.conn, sales_token))  # sesi langsung berakhir
        with self.assertRaises(auth.AuthError):
            self.login("sales@satu.test")
        with self.assertRaises(auth.AuthError) as ctx:
            auth.set_disabled(self.conn, owner, owner["id"], True)
        self.assertEqual(ctx.exception.status, 400)
        action = self.conn.execute(
            "SELECT action FROM audit_log WHERE tenant_id = %s ORDER BY id DESC LIMIT 1",
            (self.owner["tenant_id"],),
        ).fetchone()["action"]
        self.assertEqual(action, "member.disabled")


if __name__ == "__main__":
    unittest.main()
