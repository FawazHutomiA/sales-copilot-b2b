"""Login OAuth untuk server MCP: alur penuh seperti Claude, dan penyalahgunaan yang harus ditolak."""

import base64
import hashlib
import secrets
import unittest
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient

import auth
import oauth
from testlib import TEST_PASSWORD, add_member, fresh_database, leave_empty, new_company

tearDownModule = leave_empty
CLAUDE = "https://claude.ai/api/mcp/auth_callback"
COOKIE_HEADERS = {"x-niaga": "1"}


class OAuthTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.conn = fresh_database()
        cls.owner = new_company(cls.conn, "PT Satu", "owner@satu.test")
        cls.sales = add_member(cls.conn, cls.owner, "sales", "sales@satu.test")
        cls.other = new_company(cls.conn, "PT Dua", "owner@dua.test")
        import main

        cls.app = main.app
        cls.http = TestClient(main.app)
        cls.browsers = {}
        for user in (cls.owner, cls.sales, cls.other):
            browser = cls.browsers[user["email"]] = TestClient(main.app)
            browser.post("/api/auth/login", headers=COOKIE_HEADERS,
                         json={"email": user["email"], "password": TEST_PASSWORD}).raise_for_status()

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()

    def register(self, uris=(CLAUDE,), **extra):
        return self.http.post("/api/oauth/register", json={"client_name": "Claude", "redirect_uris": list(uris), **extra})

    def request(self, redirect=CLAUDE, uris=(CLAUDE,), **extra):
        verifier = secrets.token_urlsafe(48)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        params = {"client_id": self.register(uris).json()["client_id"], "redirect_uri": redirect,
                  "response_type": "code", "code_challenge": challenge, "code_challenge_method": "S256",
                  "state": "abc&x=1", "scope": "mcp", "resource": oauth.resource_url(), **extra}
        return params, verifier

    def decide(self, params, user=None, approve=True):
        return self.browsers[(user or self.owner)["email"]].post(
            "/api/oauth/decision", headers=COOKIE_HEADERS, json={"params": params, "approve": approve})

    def code(self, params, user=None):
        response = self.decide(params, user)
        self.assertEqual(response.status_code, 200, response.text)
        return parse_qs(urlsplit(response.json()["redirect"]).query)["code"][0]

    def exchange(self, params, verifier, code, /, **changes):
        form = {"grant_type": "authorization_code", "code": code, "client_id": params["client_id"],
                "redirect_uri": params["redirect_uri"], "code_verifier": verifier, **changes}
        return self.http.post("/api/oauth/token", data=form)

    def connect(self, user=None):
        params, verifier = self.request()
        response = self.exchange(params, verifier, self.code(params, user))
        self.assertEqual(response.status_code, 200, response.text)
        return params["client_id"], response.json()

    def refresh(self, client_id, token):
        return self.http.post("/api/oauth/token", data={
            "grant_type": "refresh_token", "refresh_token": token, "client_id": client_id})

    def me(self, access):
        return self.http.get("/api/me", headers={"Authorization": f"Bearer {access}"}, )

    # ------------------------------------------------------------ alur normal

    def test_metadata(self):
        resource = self.http.get("/api/oauth/protected-resource").json()
        server = self.http.get("/api/oauth/server-metadata").json()
        self.assertEqual(resource["resource"], oauth.resource_url())
        self.assertEqual(resource["authorization_servers"], [server["issuer"]])
        self.assertEqual(server["code_challenge_methods_supported"], ["S256"])
        # Header Host palsu tidak mengubah alamat login yang diumumkan.
        spoofed = self.http.get("/api/oauth/server-metadata", headers={"Host": "jahat.test", "X-Forwarded-Host": "jahat.test"})
        self.assertEqual(spoofed.json(), server)

    def test_full_flow_like_claude(self):
        params, verifier = self.request()
        info = self.browsers[self.sales["email"]].get("/api/oauth/request", params=params).json()
        self.assertEqual((info["client_name"], info["redirect_host"], info["local"]), ("Claude", "claude.ai", False))
        redirect = self.decide(params, self.sales).json()["redirect"]
        query = parse_qs(urlsplit(redirect).query)
        self.assertTrue(redirect.startswith(CLAUDE + "?"))
        self.assertEqual((query["state"], query["iss"]), (["abc&x=1"], [oauth.public_url()]))
        response = self.exchange(params, verifier, query["code"][0])
        self.assertEqual(response.headers["cache-control"], "no-store")
        tokens = response.json()
        self.assertEqual((tokens["token_type"], tokens["expires_in"]), ("Bearer", 3600))
        me = self.me(tokens["access_token"]).json()
        self.assertEqual((me["email"], me["role"]), (self.sales["email"], "sales"))
        rpc = self.http.post("/api/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                               "params": {"name": "profil_saya", "arguments": {}}},
                             headers={"Authorization": f"Bearer {tokens['access_token']}",
                                      "Accept": "application/json, text/event-stream"})
        self.assertIn("PT Satu", rpc.json()["result"]["content"][0]["text"])

    def test_owner_token_has_key_limits(self):
        _, tokens = self.connect()
        headers = {"Authorization": f"Bearer {tokens['access_token']}"}
        self.assertNotIn("approve", self.me(tokens["access_token"]).json()["permissions"])
        for method, path in (("GET", "/api/team"), ("POST", "/api/keys"), ("GET", "/api/oauth/connections"),
                             ("POST", "/api/oauth/decision"), ("GET", "/api/settings"), ("GET", "/api/approvals")):
            with self.subTest(path=path):
                self.assertEqual(self.http.request(method, path, headers=headers, json={}).status_code
                                 if method == "POST" else self.http.get(path, headers=headers).status_code, 403)

    def test_deny_gives_no_code(self):
        params, _ = self.request()
        query = parse_qs(urlsplit(self.decide(params, approve=False).json()["redirect"]).query)
        self.assertEqual(query["error"], ["access_denied"])
        self.assertNotIn("code", query)

    def test_claude_code_loopback_ignores_port(self):
        uris = ("http://localhost/callback", "http://127.0.0.1/callback")
        params, verifier = self.request("http://localhost:53118/callback", uris)
        info = self.browsers[self.owner["email"]].get("/api/oauth/request", params=params).json()
        self.assertTrue(info["local"])
        self.assertEqual(self.exchange(params, verifier, self.code(params)).status_code, 200)
        params, _ = self.request("http://localhost:53118/lain", uris)
        self.assertEqual(self.decide(params).status_code, 400)

    # ------------------------------------------------------------ penyalahgunaan

    def test_registration_rejects_other_redirects(self):
        for uri in ("https://jahat.test/callback", "https://claude.ai.jahat.test/api/mcp/auth_callback",
                    "https://claude.ai/api/mcp/auth_callback/../../x", "http://claude.ai/api/mcp/auth_callback",
                    "http://localhost@jahat.test/callback", "http://localhost\\@jahat.test/", "javascript:alert(1)",
                    "http://localhost:abc/callback", "http://localhost.jahat.test/", "https://claude.ai/api/mcp/auth_callback\n", 5):
            with self.subTest(uri=uri):
                response = self.register([uri])
                self.assertEqual((response.status_code, response.json().get("error")), (400, "invalid_redirect_uri"))
        self.assertEqual(self.http.post("/api/oauth/register", json={}).status_code, 400)

    def test_forged_client_id_cannot_add_redirect(self):
        raw = b'["Claude",["https://jahat.test/cb"]]'
        forged = oauth.CLIENT_PREFIX + base64.urlsafe_b64encode(raw).decode().rstrip("=")
        for client_id in (forged, "tnc_", "tnc_!!!", "", "tnc_" + "A" * 4000):
            params, _ = self.request("https://jahat.test/cb", client_id=client_id)
            self.assertEqual(self.decide(params).status_code, 400)
        params, _ = self.request("https://jahat.test/cb")
        response = self.decide(params)
        self.assertEqual(response.status_code, 400)
        self.assertNotIn("redirect", response.json())

    def test_request_requires_pkce_and_our_resource(self):
        for bad in ({"code_challenge_method": "plain"}, {"code_challenge": ""}, {"response_type": "token"},
                    {"resource": "https://lain.test/mcp"}):
            with self.subTest(bad=bad):
                self.assertEqual(self.decide(self.request(**bad)[0]).status_code, 400)

    def test_consent_needs_login_and_csrf_header(self):
        params, _ = self.request()
        body = {"params": params, "approve": True}
        self.assertEqual(self.http.post("/api/oauth/decision", headers=COOKIE_HEADERS, json=body).status_code, 401)
        self.assertEqual(self.browsers[self.owner["email"]].post("/api/oauth/decision", json=body).status_code, 403)

    def test_code_is_bound_and_single_use(self):
        params, verifier = self.request()
        code = self.code(params)
        other_client = self.register(("http://localhost/callback",)).json()["client_id"]
        for changes in ({"code_verifier": secrets.token_urlsafe(48)}, {"code_verifier": ""}, {"code": "salah"},
                        {"redirect_uri": "http://localhost/callback"}, {"client_id": other_client}):
            with self.subTest(changes=changes):
                response = self.exchange(params, verifier, code, **changes)
                self.assertEqual((response.status_code, response.json()["error"]), (400, "invalid_grant"))
        tokens = self.exchange(params, verifier, code).json()
        self.assertEqual(self.me(tokens["access_token"]).status_code, 200)
        self.assertEqual(self.exchange(params, verifier, code).status_code, 400)
        self.assertEqual(self.me(tokens["access_token"]).status_code, 401)  # pemakaian ulang mencabut koneksi

    def test_expired_code_and_access_token(self):
        params, verifier = self.request()
        form = {"grant_type": "authorization_code", "code": self.code(params), "client_id": params["client_id"],
                "redirect_uri": CLAUDE, "code_verifier": verifier}
        later = datetime.now(timezone.utc) + timedelta(minutes=6)
        with self.assertRaises(oauth.OAuthError):
            oauth.token(self.conn, form, later)
        access = oauth.token(self.conn, form)["access_token"]
        self.assertIsNotNone(oauth.user_for_token(self.conn, access))
        self.assertIsNone(oauth.user_for_token(self.conn, access, datetime.now(timezone.utc) + timedelta(minutes=61)))

    def test_refresh_rotates_and_detects_reuse(self):
        client_id, first = self.connect()
        second = self.refresh(client_id, first["refresh_token"]).json()
        self.assertNotEqual(first["refresh_token"], second["refresh_token"])
        self.assertEqual(self.me(second["access_token"]).status_code, 200)
        self.assertEqual(self.refresh(client_id, first["refresh_token"]).status_code, 200)  # ulang dalam 60 detik
        late = datetime.now(timezone.utc) + timedelta(minutes=2)
        with self.assertRaises(oauth.OAuthError):
            oauth.token(self.conn, {"grant_type": "refresh_token", "client_id": client_id,
                                    "refresh_token": first["refresh_token"]}, late)
        self.assertEqual(self.me(second["access_token"]).status_code, 401)
        self.assertEqual(self.refresh(client_id, second["refresh_token"]).json()["error"], "invalid_grant")

    def test_token_kinds_are_not_interchangeable(self):
        client_id, tokens = self.connect()
        self.assertEqual(self.me(tokens["refresh_token"]).status_code, 401)
        self.assertEqual(self.refresh(client_id, tokens["access_token"]).status_code, 400)
        self.assertEqual(self.refresh("tnc_lain", tokens["refresh_token"]).status_code, 400)
        response = self.http.post("/api/oauth/token", data={"grant_type": "client_credentials"})
        self.assertEqual(response.json()["error"], "unsupported_grant_type")
        response = self.http.post("/api/oauth/token", content="grant_type=a&grant_type=b",
                                  headers={"Content-Type": "application/x-www-form-urlencoded"})
        self.assertEqual(response.json()["error"], "invalid_request")

    def test_tokens_are_stored_hashed(self):
        _, tokens = self.connect()
        stored = {r["token_hash"] for r in self.conn.execute("SELECT token_hash FROM oauth_tokens")}
        self.assertFalse(stored & {tokens["access_token"], tokens["refresh_token"]})
        self.assertIn(hashlib.sha256(tokens["access_token"].encode()).hexdigest(), stored)

    # ------------------------------------------------------------ memutus akses

    def test_disconnect_disable_and_revoke(self):
        client_id, tokens = self.connect(self.sales)
        browser = self.browsers[self.sales["email"]]
        connection = browser.get("/api/oauth/connections").json()["connections"][0]
        path = f"/api/oauth/connections/{connection['id']}"
        for stranger in (self.owner, self.other):
            self.assertEqual(self.browsers[stranger["email"]].delete(path, headers=COOKIE_HEADERS).status_code, 404)
        self.assertEqual(browser.delete("/api/oauth/connections/bukan-uuid", headers=COOKIE_HEADERS).status_code, 404)
        self.assertEqual(browser.delete(path, headers=COOKIE_HEADERS).status_code, 200)
        self.assertEqual(self.me(tokens["access_token"]).status_code, 401)
        self.assertEqual(self.refresh(client_id, tokens["refresh_token"]).status_code, 400)

        client_id, tokens = self.connect(self.sales)
        self.conn.execute("UPDATE users SET disabled = true WHERE id = %s", (self.sales["id"],))
        try:
            self.assertEqual(self.me(tokens["access_token"]).status_code, 401)
            self.assertEqual(self.refresh(client_id, tokens["refresh_token"]).status_code, 400)
        finally:
            self.conn.execute("UPDATE users SET disabled = false WHERE id = %s", (self.sales["id"],))
        self.assertEqual(self.http.post("/api/oauth/revoke", data={"token": tokens["refresh_token"]}).status_code, 200)
        self.assertEqual(self.me(tokens["access_token"]).status_code, 401)
        self.assertEqual(self.http.post("/api/oauth/revoke", data={"token": "tidak-ada"}).status_code, 200)

    def test_limits(self):
        original = oauth.MAX_GRANTS_PER_USER, auth.MAX_KEY_REQUESTS_PER_HOUR
        oauth.MAX_GRANTS_PER_USER, auth.MAX_KEY_REQUESTS_PER_HOUR = 2, 2
        try:
            tokens = [self.connect(self.other)[1]["access_token"] for _ in range(3)]
            self.assertEqual([self.me(t).status_code for t in tokens], [401, 200, 200])
            self.assertEqual([self.me(tokens[2]).status_code for _ in range(2)], [200, 429])
        finally:
            oauth.MAX_GRANTS_PER_USER, auth.MAX_KEY_REQUESTS_PER_HOUR = original


if __name__ == "__main__":
    unittest.main()
