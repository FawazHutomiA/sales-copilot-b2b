"""Tes HTTP: header CSRF, cookie sesi, dan alur daftar, undang, terima, tim."""

import unittest

from fastapi.testclient import TestClient

from testlib import fresh_database, leave_empty

tearDownModule = leave_empty

PASSWORD = "rahasia-uji-123"
HEADERS = {"x-niaga": "1"}


class ApiTest(unittest.TestCase):
    def setUp(self):
        fresh_database().close()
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


    def test_catalog_and_quote_over_http(self):
        client = self.client
        self.signup(client)
        bad = client.post("/api/products/import", headers=HEADERS,
                          json={"csv": "sku,nama,kategori,satuan,harga_pokok,harga_dasar\nA,B,C,pcs,10,5\n"})
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(bad.json()["errors"], [{"row": 2, "message": "harga_dasar tidak boleh di bawah harga_pokok."}])
        ok = client.post("/api/products/import", headers=HEADERS,
                         json={"csv": "sku;nama;kategori;satuan;harga_pokok;harga_dasar\nA;Barang;C;pcs;80.000;100.000\n"})
        self.assertEqual(ok.json(), {"created": 1, "updated": 0})
        client.post("/api/customers/import", headers=HEADERS, json={"csv": "nama,tipe,wilayah\nTB X,toko,Barat\n"})
        product = client.get("/api/products").json()["products"][0]["id"]
        customer = client.get("/api/customers").json()["customers"][0]["id"]
        body = {"customer_id": customer, "lines": [{"product_id": product, "qty": 10, "discount_pct": 0}]}
        self.assertEqual(client.post("/api/quotes/preview", headers=HEADERS, json=body).json()["summary"]["total"], 970_000)
        quote = client.post("/api/quotes", headers=HEADERS, json=body).json()
        self.assertEqual([q["id"] for q in client.get("/api/quotes").json()["quotes"]], [quote["id"]])
        rejected = client.post("/api/quotes", headers=HEADERS,
                               json={**body, "lines": [{"product_id": product, "qty": 1, "discount_pct": 20}]})
        self.assertEqual(rejected.status_code, 400)
        self.assertEqual(client.delete(f"/api/quotes/{quote['id']}", headers=HEADERS).json(), {"ok": True})

        # Finalkan, bagikan, lalu buka link dan PDF tanpa login.
        quote = client.post("/api/quotes", headers=HEADERS, json=body).json()
        self.assertEqual(client.get(f"/api/quotes/{quote['id']}/pdf").status_code, 409)  # belum disetujui
        self.assertEqual(client.post(f"/api/quotes/{quote['id']}/submit", json={}).status_code, 403)  # tanpa header CSRF
        self.assertEqual(client.post(f"/api/quotes/{quote['id']}/submit", headers=HEADERS, json={}).json()["status"], "approved")
        document = client.get(f"/api/quotes/{quote['id']}/pdf")
        self.assertEqual(document.headers["content-type"], "application/pdf")
        self.assertIn("attachment", document.headers["content-disposition"])
        share_path = client.post(f"/api/quotes/{quote['id']}/share", headers=HEADERS).json()["share_path"]
        token = share_path.removeprefix("/p/")
        guest = TestClient(client.app)
        self.assertEqual(guest.get(f"/api/quotes/{quote['id']}/pdf").status_code, 401)
        self.assertEqual(guest.get(f"/api/public/quotes/{token}").json()["total"], 970_000)
        public_pdf = guest.get(f"/api/public/quotes/{token}/pdf")
        self.assertEqual((public_pdf.status_code, public_pdf.content[:4]), (200, b"%PDF"))
        self.assertIn("inline", public_pdf.headers["content-disposition"])
        self.assertEqual(guest.get("/api/public/quotes/bukan-token/pdf").status_code, 404)
        self.assertEqual(client.get("/api/approvals/count").json(), {"count": 0})


if __name__ == "__main__":
    unittest.main()
