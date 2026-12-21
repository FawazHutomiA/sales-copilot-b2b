"""Tes pengaturan owner: aturan, tingkat harga, kamus, template bidang, onboarding, isolasi, HTTP."""

import unittest
from datetime import date

import agent
import auth
import catalog
import quotes
import settings
import workflow
from fastapi.testclient import TestClient
from industry_templates import TEMPLATES
from testlib import TEST_PASSWORD, add_member, fresh_database, leave_empty, new_company

tearDownModule = leave_empty

TODAY = date(2026, 12, 21)
DEFAULT_RULES = {"sales_discount_max": 5, "manager_discount_max": 12, "min_margin_pct": 5, "quote_valid_days": 7}
DEFAULT_TIERS = [{"name": n, "min_qty": q, "discount_pct": d} for n, q, d in auth.DEFAULT_TIERS]
PRODUCTS = """sku,nama,kategori,satuan,harga_pokok,harga_dasar
SMN-50,Semen 50 kg,Semen,sak,80000,100000
TIPIS,Produk Margin Tipis,Lain,pcs,94000,100000
"""


class SettingsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.conn = fresh_database()
        cls.owner = new_company(cls.conn, "PT Satu", "owner@satu.test")
        cls.manager = add_member(cls.conn, cls.owner, "manager", "manager@satu.test")
        cls.sales = add_member(cls.conn, cls.owner, "sales", "sales@satu.test")
        catalog.import_products(cls.conn, cls.owner, PRODUCTS)
        catalog.import_customers(cls.conn, cls.owner,
                                 "nama,tipe,wilayah,email_sales\nTB Rejeki,toko,Barat,sales@satu.test\n")
        cls.products = {p["sku"]: p["id"] for p in catalog.list_products(cls.conn, cls.owner)}
        cls.customer = catalog.list_customers(cls.conn, cls.owner)[0]["id"]
        cls.other = new_company(cls.conn, "PT Dua", "owner@dua.test")

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()

    def setUp(self):
        self.conn.execute("DELETE FROM glossary")
        settings.save_rules(self.conn, self.owner, DEFAULT_RULES)
        settings.save_tiers(self.conn, self.owner, DEFAULT_TIERS)

    def assert_error(self, status, fn, *args, **kwargs):
        with self.assertRaises(auth.AppError) as ctx:
            fn(*args, **kwargs)
        self.assertEqual(ctx.exception.status, status, ctx.exception.message)
        return ctx.exception.message

    def draft(self, pct, qty=5):
        return quotes.create(self.conn, self.sales, self.customer,
                             [{"product_id": self.products["SMN-50"], "qty": qty, "discount_pct": pct}], today=TODAY)

    def rules(self, **changes):
        return settings.save_rules(self.conn, self.owner, {**DEFAULT_RULES, **changes})

    # ------------------------------------------------------------ akses

    def test_only_owner(self):
        for user in (self.manager, self.sales):
            self.assert_error(403, settings.get, self.conn, user)
            self.assert_error(403, settings.save_rules, self.conn, user, DEFAULT_RULES)
            self.assert_error(403, settings.save_tiers, self.conn, user, DEFAULT_TIERS)
            self.assert_error(403, settings.add_term, self.conn, user, "a", "b")
            self.assert_error(403, settings.update_term, self.conn, user, 1, "a", "b")
            self.assert_error(403, settings.delete_term, self.conn, user, 1)
            self.assert_error(403, settings.import_glossary, self.conn, user, "istilah,arti\na,b\n")
            self.assert_error(403, settings.apply_template, self.conn, user, "fmcg")
            self.assert_error(403, settings.rename, self.conn, user, "Nama Baru")
            self.assert_error(403, settings.close_onboarding, self.conn, user)
            self.assertIsNone(settings.onboarding(self.conn, user))

    def test_other_tenant_is_untouched(self):
        before = settings.get(self.conn, self.other)
        mine = settings.add_term(self.conn, self.owner, "zak", "sak")["glossary"][0]
        self.assert_error(404, settings.update_term, self.conn, self.other, mine["id"], "zak", "diubah")
        self.assert_error(404, settings.delete_term, self.conn, self.other, mine["id"])
        self.rules(sales_discount_max=1)
        settings.save_tiers(self.conn, self.owner, [{"name": "Semua", "min_qty": 1, "discount_pct": 0}])
        settings.apply_template(self.conn, self.owner, "bahan-bangunan")
        settings.rename(self.conn, self.owner, "PT Satu Jaya")
        self.assertEqual(settings.get(self.conn, self.other), before)
        settings.rename(self.conn, self.owner, "PT Satu")

    # ------------------------------------------------------------ aturan

    def test_rules_validation(self):
        for changes in ({"sales_discount_max": 13}, {"manager_discount_max": 91}, {"min_margin_pct": -1},
                        {"min_margin_pct": 5.123}, {"quote_valid_days": 0}, {"quote_valid_days": 91},
                        {"quote_valid_days": 1.5}, {"sales_discount_max": float("nan")},
                        {"manager_discount_max": float("inf")}, {"sales_discount_max": None}):
            with self.subTest(changes):
                self.assert_error(400, settings.save_rules, self.conn, self.owner, {**DEFAULT_RULES, **changes})
        self.assertEqual(settings.get(self.conn, self.owner)["rules"], DEFAULT_RULES)

    def test_new_rules_apply_to_new_quotes(self):
        self.rules(sales_discount_max=7.5, quote_valid_days=30)
        quote = self.draft(7.5)
        self.assertEqual(quote["check_status"], "ok")
        self.assertEqual(quote["valid_until"], "2027-01-20")

    def test_stricter_rules_reach_existing_drafts(self):
        quote = self.draft(4)
        self.assertEqual(quote["check_status"], "ok")
        self.assertEqual(self.rules(sales_discount_max=2)["quotes_rechecked"], 1)
        self.assertEqual(quotes.get(self.conn, self.sales, quote["id"])["check_status"], "approval")
        self.assert_error(400, workflow.submit, self.conn, self.sales, quote["id"], today=TODAY)  # alasan wajib
        self.rules(sales_discount_max=2, manager_discount_max=3)
        message = self.assert_error(400, workflow.submit, self.conn, self.sales, quote["id"], "tolong ya", today=TODAY)
        self.assertIn("melanggar", message)
        self.assertEqual(quotes.get(self.conn, self.sales, quote["id"])["total"], quote["total"])

    def test_stricter_rules_block_pending_approval(self):
        quote = self.draft(8)
        workflow.submit(self.conn, self.sales, quote["id"], "Pelanggan lama", today=TODAY)
        self.rules(manager_discount_max=6)
        self.assert_error(400, workflow.approve, self.conn, self.manager, quote["id"], today=TODAY)
        done = workflow.approve(self.conn, self.manager, quote["id"], {"1": 6}, today=TODAY)
        self.assertEqual(done["status"], "approved")

    def test_decided_quotes_keep_their_result(self):
        quote = self.draft(4)
        workflow.submit(self.conn, self.sales, quote["id"], today=TODAY)
        self.assertEqual(self.rules(sales_discount_max=0, manager_discount_max=0)["quotes_rechecked"], 0)
        after = quotes.get(self.conn, self.sales, quote["id"])
        self.assertEqual((after["status"], after["check_status"]), ("approved", "ok"))

    # ------------------------------------------------------------ tingkat harga

    def test_tiers_replace_and_price(self):
        saved = settings.save_tiers(self.conn, self.owner, [
            {"name": "Proyek", "min_qty": 100, "discount_pct": 7.5}, {"name": " Biasa ", "min_qty": 1, "discount_pct": 0}])
        self.assertEqual([t["name"] for t in saved["tiers"]], ["Biasa", "Proyek"])
        self.assertEqual(self.draft(0, qty=100)["total"], 9_250_000)

    def test_tiers_validation(self):
        t = lambda name, qty, pct: {"name": name, "min_qty": qty, "discount_pct": pct}
        for tiers in ([], [t("A", 2, 0)], [t("A", 1, 0), t("a", 5, 1)], [t("A", 1, 0), t("B", 1, 1)],
                      [t("A", 1, 5), t("B", 10, 3)], [t("", 1, 0)], [t("A", 1, 91)],
                      [t(f"T{i}", i, 0) for i in range(1, 8)]):
            with self.subTest(tiers):
                self.assert_error(400, settings.save_tiers, self.conn, self.owner, tiers)
        self.assertEqual(settings.get(self.conn, self.owner)["tiers"], DEFAULT_TIERS)

    def test_warns_when_tier_is_below_margin(self):
        # TIPIS: pokok 94.000, batas margin 5% = 98.700; Grosir -3% dan Partai -6% sudah di bawahnya.
        warning = settings.get(self.conn, self.owner)["below_margin"]
        self.assertEqual([(w["tier"], w["count"]) for w in warning], [("Grosir", 1), ("Partai", 1)])
        self.assertEqual(warning[0]["examples"], ["Produk Margin Tipis"])
        self.assertEqual(self.rules(min_margin_pct=0)["below_margin"], [])

    # ------------------------------------------------------------ kamus

    def test_glossary_crud_reaches_agent(self):
        saved = settings.add_term(self.conn, self.owner, "  Semen\n 50 ", "Semen Portland\n50 kg")
        entry = saved["glossary"][0]
        self.assertEqual((entry["term"], entry["meaning"]), ("semen 50", "Semen Portland 50 kg"))
        self.assertIn("- semen 50 = Semen Portland 50 kg\n",
                      agent.system_prompt(agent.tenant_context(self.conn, self.sales), self.sales, TODAY))
        self.assert_error(409, settings.add_term, self.conn, self.owner, "SEMEN 50", "lain")
        settings.add_term(self.conn, self.owner, "zak", "sak")
        self.assert_error(409, settings.update_term, self.conn, self.owner, entry["id"], "zak", "x")
        settings.update_term(self.conn, self.owner, entry["id"], "semen 50", "Semen 50 kg")
        left = settings.delete_term(self.conn, self.owner, entry["id"])["glossary"]
        self.assertEqual([g["term"] for g in left], ["zak"])
        for term, meaning in (("", "x"), ("x", " "), ("x" * 41, "x"), ("x", "x" * 121)):
            self.assert_error(400, settings.add_term, self.conn, self.owner, term, meaning)

    def test_glossary_import(self):
        settings.add_term(self.conn, self.owner, "zak", "lama")
        self.assertEqual(settings.import_glossary(self.conn, self.owner, "istilah;arti\nzak;sak\nbtg;batang\n"),
                         {"created": 1, "updated": 1})
        with self.assertRaises(catalog.CsvImportError) as ctx:
            settings.import_glossary(self.conn, self.owner, "istilah,arti\nlbr,lembar\nLBR,lagi\nrol,\n")
        self.assertEqual([e["row"] for e in ctx.exception.errors], [3, 4])
        many = "istilah,arti\n" + "".join(f"t{i},arti\n" for i in range(settings.MAX_GLOSSARY))
        self.assert_error(400, settings.import_glossary, self.conn, self.owner, many)
        glossary = settings.get(self.conn, self.owner)["glossary"]
        self.assertEqual([(g["term"], g["meaning"]) for g in glossary], [("btg", "batang"), ("zak", "sak")])

    # ------------------------------------------------------------ template dan onboarding

    def test_templates_are_valid_and_keep_own_terms(self):
        settings.add_term(self.conn, self.owner, "zak", "karung kecil")
        for key, template in TEMPLATES.items():
            with self.subTest(key):
                saved = settings.apply_template(self.conn, self.owner, key)
                self.assertEqual(saved["rules"], template["rules"])
                self.assertEqual([(t["name"], t["min_qty"], t["discount_pct"]) for t in saved["tiers"]], template["tiers"])
                self.assertEqual(settings._clean_tiers(saved["tiers"]), template["tiers"])
                self.assertEqual(saved["company"]["industry"], key)
                self.assertIn(("zak", "karung kecil"), [(g["term"], g["meaning"]) for g in saved["glossary"]])
        self.assert_error(400, settings.apply_template, self.conn, self.owner, "tidak-ada")

    def test_onboarding_steps(self):
        owner = new_company(self.conn, "PT Tiga", "owner@tiga.test")
        self.assertEqual(set(settings.onboarding(self.conn, owner).values()), {False})
        settings.apply_template(self.conn, owner, "fmcg")
        settings.save_rules(self.conn, owner, DEFAULT_RULES)
        catalog.import_products(self.conn, owner, PRODUCTS)
        steps = settings.onboarding(self.conn, owner)
        self.assertEqual({k for k, done in steps.items() if done}, {"template", "products", "rules"})
        settings.close_onboarding(self.conn, owner)
        self.assertIsNone(settings.onboarding(self.conn, owner))

    def test_changes_are_audited(self):
        self.rules(sales_discount_max=3)
        row = self.conn.execute(
            "SELECT user_id, detail FROM audit_log WHERE action = 'settings.rules' ORDER BY id DESC LIMIT 1").fetchone()
        self.assertEqual((row["user_id"], row["detail"]["changes"]), (self.owner["id"], {"sales_discount_max": [5, 3]}))

    # ------------------------------------------------------------ HTTP

    def test_http(self):
        import main
        headers = {"x-niaga": "1"}
        owner, sales = TestClient(main.app), TestClient(main.app)
        self.assertEqual(owner.get("/api/settings").status_code, 401)
        for client, email in ((owner, "owner@satu.test"), (sales, "sales@satu.test")):
            client.post("/api/auth/login", headers=headers, json={"email": email, "password": TEST_PASSWORD})
        self.assertEqual(sales.get("/api/settings").status_code, 403)
        self.assertIsNone(sales.get("/api/overview").json()["onboarding"])
        self.assertIn("template", owner.get("/api/overview").json()["onboarding"])
        put = lambda path, body: owner.put(path, headers=headers, json=body)
        self.assertEqual(put("/api/settings/rules", {**DEFAULT_RULES, "min_margin_pct": 4}).json()["rules"]["min_margin_pct"], 4)
        self.assertEqual(put("/api/settings/tiers", {"tiers": DEFAULT_TIERS}).json()["tiers"], DEFAULT_TIERS)
        self.assertEqual(put("/api/settings/company", {"name": "x"}).status_code, 400)
        entry = owner.post("/api/settings/glossary", headers=headers, json={"term": "lbr", "meaning": "lembar"}).json()["glossary"][0]
        self.assertEqual(put(f"/api/settings/glossary/{entry['id']}", {"term": "lbr", "meaning": "lembaran"}).status_code, 200)
        self.assertEqual(owner.delete(f"/api/settings/glossary/{entry['id']}", headers=headers).json()["glossary"], [])
        self.assertEqual(owner.post("/api/settings/glossary/import", headers=headers, json={"csv": "istilah,arti\na,b\n"}).json()["created"], 1)
        self.assertEqual(owner.post("/api/settings/template", headers=headers, json={"template": "umum"}).status_code, 200)


if __name__ == "__main__":
    unittest.main()
