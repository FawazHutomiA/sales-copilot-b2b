"""Tes HTTP: header CSRF, cookie sesi, dan alur daftar, undang, terima, tim."""

import os
import unittest
from unittest import mock

from fastapi.testclient import TestClient

from testlib import TEST_URL, fresh_database

PASSWORD = "rahasia-uji-123"
HEADERS = {"x-niaga": "1"}


class ApiTest(unittest.TestCase):
    def setUp(self):
        fresh_database().close()
        patcher = mock.patch.dict(os.environ, {"DATABASE_URL": TEST_URL})
        patcher.start()
        self.addCleanup(patcher.stop)
        import main

        self.client = TestClient(main.app)

    def signup(self, client, company="PT Satu", email="owner@satu.test"):
        return client.post("/api/auth/signup", headers=HEADERS,
                           json={"company": company, "name": "Owner", "email": email, "password": PASSWORD})

    def test_requires_client_header_for_changes(self):
        response = self.client.post("/api/auth/login", json={"email": "a@b.test", "password": "x"})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.client.get("/api/health").json(), {"ok": True})

    def test_signup_login_logout(self):
        response = self.signup(self.client)
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual((body["role"], body["tenant"]["name"]), ("owner", "PT Satu"))
        self.assertIn("manage_team", body["permissions"])
        self.assertEqual(self.client.get("/api/me").json()["email"], "owner@satu.test")

        self.client.post("/api/auth/logout", headers=HEADERS)
        self.assertEqual(self.client.get("/api/me").status_code, 401)
        bad = self.client.post("/api/auth/login", headers=HEADERS,
                               json={"email": "owner@satu.test", "password": "salah-salah"})
        self.assertEqual((bad.status_code, bad.json()["detail"]), (401, "Email atau password salah"))
        ok = self.client.post("/api/auth/login", headers=HEADERS,
                              json={"email": "owner@satu.test", "password": PASSWORD})
        self.assertEqual(ok.status_code, 200)

    def test_invite_and_team(self):
        self.signup(self.client)
        invite = self.client.post("/api/team/invites", headers=HEADERS, json={"role": "sales"}).json()
        guest = TestClient(self.client.app)
        info = guest.get(f"/api/invites/{invite['token']}").json()
        self.assertEqual(info, {"tenant_name": "PT Satu", "role": "sales"})
        joined = guest.post(f"/api/invites/{invite['token']}/accept", headers=HEADERS,
                            json={"name": "Sales Satu", "email": "sales@satu.test", "password": PASSWORD})
        self.assertEqual(joined.json()["role"], "sales")
        self.assertEqual(guest.get("/api/team").status_code, 403)  # sales tidak melihat tim
        self.assertEqual(guest.post("/api/team/invites", headers=HEADERS, json={"role": "sales"}).status_code, 403)

        members = self.client.get("/api/team").json()["members"]
        self.assertEqual([m["email"] for m in members], ["owner@satu.test", "sales@satu.test"])
        sales_id = members[1]["id"]
        self.assertEqual(self.client.patch(f"/api/team/{sales_id}", headers=HEADERS,
                                           json={"disabled": True}).status_code, 200)
        self.assertEqual(guest.get("/api/me").status_code, 401)

    def test_tenants_do_not_see_each_other(self):
        self.signup(self.client)
        other = TestClient(self.client.app)
        self.signup(other, "PT Dua", "owner@dua.test")
        mine = self.client.get("/api/team").json()["members"]
        theirs = other.get("/api/team").json()["members"]
        self.assertEqual([m["email"] for m in mine], ["owner@satu.test"])
        self.assertEqual([m["email"] for m in theirs], ["owner@dua.test"])
        # Owner PT Dua tidak bisa menonaktifkan anggota PT Satu walau tahu ID-nya.
        response = other.patch(f"/api/team/{mine[0]['id']}", headers=HEADERS, json={"disabled": True})
        self.assertEqual(response.status_code, 404)
        overview = other.get("/api/overview").json()
        self.assertEqual(overview["counts"]["members"], 1)
        self.assertEqual([t["name"] for t in overview["price_tiers"]], ["Eceran", "Grosir", "Partai"])


if __name__ == "__main__":
    unittest.main()
