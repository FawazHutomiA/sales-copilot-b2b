"""F9: kunci API dan server MCP. Kunci mewarisi peran, tetapi hanya bisa membaca dan membuat draf."""

import json
import unittest
from datetime import date

from fastapi.testclient import TestClient

import auth
import fixtures
from testlib import fresh_database, leave_empty, session_user

tearDownModule = leave_empty
PASSWORD = "rahasia-uji-123"
COOKIE_HEADERS = {"x-niaga": "1"}


class McpTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.conn = fresh_database()
        demo = fixtures.seed_demo(cls.conn, PASSWORD, date(2026, 12, 18), scale=0.05)
        cls.a, cls.b = demo[0]["tenant_id"], demo[1]["tenant_id"]
        cls.users = {
            (tenant, role): session_user(cls.conn, cls.conn.execute(
                "SELECT id FROM users WHERE tenant_id = %s AND email LIKE %s", (tenant, f"{role}@%")
            ).fetchone()["id"])
            for tenant in (cls.a, cls.b) for role in ("owner", "manager", "sales")
        }
        import main

        cls.app = main.app

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()

    def key(self, tenant, role, name="Uji"):
        return auth.create_key(self.conn, self.users[(tenant, role)], name)["key"]

    def client(self, key):
        return TestClient(self.app, headers={"Authorization": f"Bearer {key}"})

    def rpc(self, key, method, params=None):
        """Satu permintaan JSON-RPC ke endpoint MCP online."""
        response = self.client(key).post("/api/mcp", headers={"Accept": "application/json, text/event-stream"},
                                         json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["result"]

    def tool(self, key, name, **arguments):
        """(hasil, error) dari satu tool. Tepat satu yang terisi."""
        result = self.rpc(key, "tools/call", {"name": name, "arguments": arguments})
        text = result["content"][0]["text"]
        return (None, text) if result.get("isError") else (json.loads(text), None)

    def other_quote(self):
        """Satu draf milik perusahaan B, dibuat lewat aplikasi."""
        manager_b = self.users[(self.b, "manager")]
        customer = self.conn.execute("SELECT id FROM customers WHERE tenant_id = %s LIMIT 1", (self.b,)).fetchone()["id"]
        product = self.conn.execute("SELECT id FROM products WHERE tenant_id = %s LIMIT 1", (self.b,)).fetchone()["id"]
        import quotes

        return quotes.create(self.conn, manager_b, customer, [{"product_id": product, "qty": 1, "discount_pct": 0}])

    # ------------------------------------------------------------ wewenang

    def test_key_inherits_role_without_decisions(self):
        me = self.client(self.key(self.a, "manager")).get("/api/me").json()
        self.assertEqual(me["role"], "manager")
        self.assertIn("analytics", me["permissions"])
        for denied in ("approve", "manage_catalog", "manage_settings", "manage_team", "view_team"):
            self.assertNotIn(denied, me["permissions"])

    def test_key_only_reaches_read_and_draft_routes(self):
        client = self.client(self.key(self.a, "owner"))
        quote = self.other_quote()["id"]
        for method, path, body in (
            ("POST", f"/api/quotes/{quote}/approve", {}),
            ("POST", f"/api/quotes/{quote}/submit", {}),
            ("PUT", f"/api/quotes/{quote}", {"lines": []}),
            ("DELETE", f"/api/quotes/{quote}", None),
            ("PUT", "/api/settings/rules", {"sales_discount_max": 50, "manager_discount_max": 60,
                                             "min_margin_pct": 0, "quote_valid_days": 7}),
            ("PUT", "/api/plan", {"plan": "pro"}),
            ("POST", "/api/team/invites", {"role": "manager"}),
            ("GET", "/api/team", None),
            ("POST", "/api/products/import", {"csv": "x"}),
            ("POST", "/api/keys", {"name": "kunci dari kunci"}),
            ("GET", "/api/keys", None),
            ("POST", "/api/chat", {"message": "halo"}),
            ("GET", "/api/approvals", None),
            ("GET", f"/api/quotes/{quote}/pdf", None),
        ):
            with self.subTest(path=path, method=method):
                response = client.request(method, path, json=body)
                self.assertEqual(response.status_code, 403, response.text)

    def test_key_never_sees_cost_price(self):
        client = self.client(self.key(self.a, "owner"))
        products = client.get("/api/products").json()["products"]
        self.assertTrue(products)
        self.assertTrue(all(p["cost_price"] is None for p in products))
        customer = client.get("/api/customers").json()["customers"][0]["id"]
        preview = client.post("/api/quotes/preview", json={
            "customer_id": customer, "lines": [{"product_id": products[0]["id"], "qty": 1}]}).json()
        self.assertNotIn("margin_pct", preview["summary"])
        for line in preview["lines"]:
            for hidden in ("unit_cost", "margin_pct", "min_unit_price"):
                self.assertNotIn(hidden, line)

    # ------------------------------------------------------------ isolasi

    def test_key_is_locked_to_its_tenant(self):
        client = self.client(self.key(self.a, "owner"))
        theirs = self.other_quote()
        self.assertEqual(client.get(f"/api/quotes/{theirs['id']}").status_code, 404)
        own_products = self.conn.execute("SELECT count(*) AS n FROM products WHERE tenant_id = %s", (self.a,)).fetchone()["n"]
        self.assertEqual(len(client.get("/api/products").json()["products"]), own_products)
        names = {c["name"] for c in client.get("/api/customers").json()["customers"]}
        other = {r["name"] for r in self.conn.execute("SELECT name FROM customers WHERE tenant_id = %s", (self.b,))}
        self.assertFalse(names & other)
        # SQL tanpa filter perusahaan tetap hanya data sendiri.
        result = client.post("/api/analytics/sql", json={"sql": "SELECT count(*) AS n FROM customers"}).json()
        own_customers = self.conn.execute("SELECT count(*) AS n FROM customers WHERE tenant_id = %s", (self.a,)).fetchone()["n"]
        self.assertEqual(result["rows"], [[own_customers]])
        # Produk perusahaan lain tidak bisa dipakai di draf.
        foreign = theirs["lines"][0]["product_id"]
        own_customer = client.get("/api/customers").json()["customers"][0]["id"]
        response = client.post("/api/quotes", json={"customer_id": own_customer, "lines": [{"product_id": foreign, "qty": 1}]})
        self.assertEqual(response.status_code, 400)

    def test_sales_key_keeps_sales_limits(self):
        sales = self.users[(self.a, "sales")]
        client = self.client(self.key(self.a, "sales"))
        customers = client.get("/api/customers").json()["customers"]
        self.assertTrue(customers)
        self.assertTrue(all(c["sales_name"] == sales["name"] for c in customers))
        self.assertEqual(client.post("/api/analytics/sql", json={"sql": "SELECT 1"}).status_code, 403)
        self.assertEqual(client.get("/api/analytics/dashboard").status_code, 403)
        someone_else = self.conn.execute(
            "SELECT id FROM customers WHERE tenant_id = %s AND sales_id <> %s LIMIT 1", (self.a, sales["id"])
        ).fetchone()["id"]
        product = client.get("/api/products").json()["products"][0]["id"]
        response = client.post("/api/quotes", json={"customer_id": someone_else, "lines": [{"product_id": product, "qty": 1}]})
        self.assertIn(response.status_code, (400, 404))

    # ------------------------------------------------------------ draf

    def test_draft_via_key_stays_a_draft(self):
        client = self.client(self.key(self.a, "sales"))
        customer = client.get("/api/customers").json()["customers"][0]["id"]
        product = client.get("/api/products", params={"q": "mie"}).json()["products"][0]["id"]
        created = client.post("/api/quotes", json={
            "customer_id": customer, "lines": [{"product_id": product, "qty": 5, "discount_pct": 8}]})
        self.assertEqual(created.status_code, 200, created.text)
        quote = created.json()
        self.assertEqual((quote["status"], quote["needs_approval"]), ("draft", True))
        self.assertEqual(quote["history"][0]["note"], "Dibuat lewat kunci API (MCP)")
        self.assertEqual(client.post(f"/api/quotes/{quote['id']}/submit", json={"note": "tolong"}).status_code, 403)
        rejected = client.post("/api/quotes", json={
            "customer_id": customer, "lines": [{"product_id": product, "qty": 5, "discount_pct": 30}]})
        self.assertEqual(rejected.status_code, 400)

    # ------------------------------------------------------------ siklus kunci

    def test_revoked_or_disabled_key_stops_working(self):
        owner = self.users[(self.b, "owner")]
        created = auth.create_key(self.conn, owner, "Laptop")
        client = self.client(created["key"])
        self.assertEqual(client.get("/api/me").status_code, 200)
        self.assertEqual(auth.list_keys(self.conn, owner)[0]["last_used_at"] is not None, True)
        auth.revoke_key(self.conn, owner, created["id"])
        self.assertEqual(client.get("/api/me").status_code, 401)
        with self.assertRaises(auth.AuthError):
            auth.revoke_key(self.conn, owner, created["id"])

        sales = self.users[(self.b, "sales")]
        client = self.client(auth.create_key(self.conn, sales, "Sales")["key"])
        self.assertEqual(client.get("/api/me").status_code, 200)
        self.conn.execute("UPDATE users SET disabled = true WHERE id = %s", (sales["id"],))
        try:
            self.assertEqual(client.get("/api/me").status_code, 401)
        finally:
            self.conn.execute("UPDATE users SET disabled = false WHERE id = %s", (sales["id"],))
        self.assertEqual(self.client("tn_palsu").get("/api/me").status_code, 401)

    def test_key_is_stored_hashed_and_owned(self):
        manager = self.users[(self.b, "manager")]
        created = auth.create_key(self.conn, manager, "Hash")
        stored = self.conn.execute("SELECT key_hash, prefix FROM api_keys WHERE id = %s", (created["id"],)).fetchone()
        self.assertNotIn(created["key"], (stored["key_hash"], stored["prefix"]))
        self.assertTrue(created["key"].startswith(stored["prefix"]))
        # Pengguna lain, bahkan owner, tidak bisa mencabut kunci manajer.
        with self.assertRaises(auth.AuthError):
            auth.revoke_key(self.conn, self.users[(self.b, "owner")], created["id"])
        self.assertNotIn(created["id"], [k["id"] for k in auth.list_keys(self.conn, self.users[(self.b, "owner")])])

    def test_limits(self):
        owner = self.users[(self.a, "owner")]
        self.conn.execute("UPDATE api_keys SET revoked_at = now() WHERE user_id = %s", (owner["id"],))
        keys = [auth.create_key(self.conn, owner, f"Kunci {i}") for i in range(auth.MAX_KEYS_PER_USER)]
        with self.assertRaises(auth.AuthError) as raised:
            auth.create_key(self.conn, owner, "Satu lagi")
        self.assertEqual(raised.exception.status, 409)
        with self.assertRaises(auth.AuthError):
            auth.create_key(self.conn, owner, "   ")
        original = auth.MAX_KEY_REQUESTS_PER_HOUR
        auth.MAX_KEY_REQUESTS_PER_HOUR = 2
        try:
            client = self.client(keys[0]["key"])
            self.assertEqual([client.get("/api/me").status_code for _ in range(3)], [200, 200, 429])
        finally:
            auth.MAX_KEY_REQUESTS_PER_HOUR = original
            self.conn.execute("UPDATE api_keys SET revoked_at = now() WHERE user_id = %s", (owner["id"],))

    def test_bearer_header_never_falls_back_to_cookie(self):
        browser = TestClient(self.app)
        browser.post("/api/auth/login", headers=COOKIE_HEADERS, json={
            "email": self.users[(self.a, "owner")]["email"], "password": PASSWORD})
        self.assertEqual(browser.get("/api/keys").status_code, 200)
        # Header Bearer palsu melewati cek CSRF, jadi cookie tidak boleh ikut dipakai.
        response = browser.post("/api/keys", headers={"Authorization": "Bearer palsu"}, json={"name": "x"})
        self.assertEqual(response.status_code, 403)
        response = browser.post("/api/quotes/preview", headers={"Authorization": "Bearer palsu"}, json={"lines": []})
        self.assertEqual(response.status_code, 401)

    def test_keys_http_for_cookie_session(self):
        browser = TestClient(self.app)
        browser.post("/api/auth/login", headers=COOKIE_HEADERS, json={
            "email": self.users[(self.b, "sales")]["email"], "password": PASSWORD})
        created = browser.post("/api/keys", headers=COOKIE_HEADERS, json={"name": "Claude"}).json()
        self.assertTrue(created["key"].startswith("tn_"))
        listed = browser.get("/api/keys").json()["keys"]
        self.assertNotIn("key", listed[0])
        self.assertEqual(browser.delete(f"/api/keys/{created['id']}", headers=COOKIE_HEADERS).status_code, 200)
        self.assertEqual(browser.delete("/api/keys/bukan-uuid", headers=COOKIE_HEADERS).status_code, 404)

    # ------------------------------------------------------------ endpoint MCP

    def test_mcp_handshake_and_tool_list(self):
        key = self.key(self.a, "manager")
        info = self.rpc(key, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                            "clientInfo": {"name": "uji", "version": "1"}})
        self.assertEqual(info["serverInfo"]["name"], "Tom Niaga")
        tools = {t["name"]: t for t in self.rpc(key, "tools/list")["tools"]}
        self.assertEqual(set(tools), {
            "profil_saya", "cari_produk", "cari_pelanggan", "hitung_penawaran", "buat_draf_penawaran",
            "daftar_penawaran", "lihat_penawaran", "ringkasan_penjualan", "skema_data", "jalankan_sql"})
        writers = [n for n, t in tools.items() if not t["annotations"]["readOnlyHint"]]
        self.assertEqual(writers, ["buat_draf_penawaran"])

    def test_mcp_tools(self):
        key = self.key(self.a, "manager")
        ok = lambda name, **a: self.assertIsNone((r := self.tool(key, name, **a))[1]) or r[0]
        self.assertEqual(ok("profil_saya")["peran"], "manager")
        product = ok("cari_produk", kata="mie")["produk"][0]
        self.assertNotIn("harga_pokok", product)
        customer = ok("cari_pelanggan")["pelanggan"][0]
        preview = ok("hitung_penawaran", pelanggan_id=customer["id"],
                     baris=[{"produk_id": product["id"], "jumlah": 10, "diskon_persen": 3}])
        self.assertEqual(preview["status"], "ok")
        self.assertEqual(preview["baris"][0]["tingkat"], "Grosir")
        draft = ok("buat_draf_penawaran", pelanggan_id=customer["id"], catatan="dari Claude",
                   baris=[{"produk_id": product["id"], "jumlah": 10}])
        self.assertEqual(draft["status"], "draft")
        self.assertTrue(draft["link"].endswith(f"/penawaran/{draft['id']}"))
        self.assertNotIn("api.internal", draft["link"])
        self.assertIn(draft["id"], [q["id"] for q in ok("daftar_penawaran", status="draft")["penawaran"]])
        self.assertEqual(ok("lihat_penawaran", penawaran_id=draft["id"])["catatan"], "dari Claude")
        self.assertIn("sales_lines", ok("skema_data")["schema"])
        self.assertIn("month", ok("ringkasan_penjualan"))
        self.assertEqual(ok("jalankan_sql", sql="SELECT count(*) AS n FROM products")["jumlah_baris"], 1)
        self.assertIn("error", ok("jalankan_sql", sql="DELETE FROM invoices"))
        self.assertTrue(self.tool(key, "daftar_penawaran", status="bukan-status")[1])
        self.assertTrue(self.tool(key, "hitung_penawaran", pelanggan_id=customer["id"],
                                  baris=[{"produk_id": product["id"]}])[1])
        self.assertTrue(self.tool(self.key(self.a, "sales"), "jalankan_sql", sql="SELECT 1")[1])

    def test_mcp_isolates_tenants_between_requests(self):
        """Proses yang sama melayani semua perusahaan, jadi identitas tidak boleh terbawa antar permintaan."""
        theirs = self.other_quote()["id"]
        key_a, key_b = self.key(self.a, "owner", "A"), self.key(self.b, "owner", "B")
        names = {k: self.tool(k, "profil_saya")[0]["perusahaan"] for k in (key_a, key_b, key_a, key_b)}
        self.assertEqual(len(set(names.values())), 2)
        self.assertEqual(self.tool(key_b, "lihat_penawaran", penawaran_id=theirs)[0]["id"], theirs)
        self.assertTrue(self.tool(key_a, "lihat_penawaran", penawaran_id=theirs)[1])

    def test_mcp_requires_credentials(self):
        body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
        browser = TestClient(self.app)
        browser.post("/api/auth/login", headers=COOKIE_HEADERS, json={
            "email": self.users[(self.a, "owner")]["email"], "password": PASSWORD})
        for client in (TestClient(self.app), browser, self.client("tn_palsu"), self.client("tna_palsu")):
            response = client.post("/api/mcp", json=body)
            self.assertEqual(response.status_code, 401)
            self.assertIn("/.well-known/oauth-protected-resource/mcp", response.headers["www-authenticate"])
        self.assertEqual(self.client(self.key(self.b, "manager")).get("/api/mcp").status_code, 405)


if __name__ == "__main__":
    unittest.main()
