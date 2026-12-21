"""Tes alur setelah draf: ajukan, setujui (ubah diskon), tolak, revisi, bagikan, link pelanggan, PDF, audit."""

import unittest
from datetime import date

import auth
import catalog
import pdf
import quotes
import workflow
from testlib import add_member, fresh_database, leave_empty, new_company

tearDownModule = leave_empty

TODAY = date(2026, 12, 21)
PRODUCTS = """sku,nama,kategori,satuan,harga_pokok,harga_dasar
SMN-50,Semen 50 kg,Semen,sak,80000,100000
CAT-5,Cat Tembok 5 kg,Cat,galon,30000,50000
TIPIS,Produk Margin Tipis,Lain,pcs,95000,100000
"""


class WorkflowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.conn = fresh_database()
        cls.owner = new_company(cls.conn, "PT Satu", "owner@satu.test")
        cls.manager = add_member(cls.conn, cls.owner, "manager", "manager@satu.test")
        cls.sales = add_member(cls.conn, cls.owner, "sales", "sales@satu.test")
        cls.sales2 = add_member(cls.conn, cls.owner, "sales", "sales2@satu.test")
        catalog.import_products(cls.conn, cls.owner, PRODUCTS)
        catalog.import_customers(
            cls.conn, cls.owner,
            "nama,tipe,kota,wilayah,email_sales\nTB Rejeki,toko,Bekasi,Barat,sales@satu.test\n",
        )
        cls.products = {p["sku"]: p["id"] for p in catalog.list_products(cls.conn, cls.owner)}
        cls.customer = catalog.list_customers(cls.conn, cls.owner)[0]["id"]
        cls.other = new_company(cls.conn, "PT Dua", "owner@dua.test")
        cls.other_manager = add_member(cls.conn, cls.other, "manager", "manager@dua.test")

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()

    def draft(self, user=None, smn=0, cat=0):
        lines = [{"product_id": self.products["SMN-50"], "qty": 10, "discount_pct": smn},
                 {"product_id": self.products["CAT-5"], "qty": 4, "discount_pct": cat}]
        return quotes.create(self.conn, user or self.sales, self.customer, lines, "Tempo 14 hari", today=TODAY)

    def pending(self, smn=8):
        quote = self.draft(smn=smn)
        return workflow.submit(self.conn, self.sales, quote["id"], "Pelanggan order rutin", today=TODAY)

    def assert_error(self, status, fn, *args, **kwargs):
        with self.assertRaises(auth.AppError) as ctx:
            fn(*args, **kwargs)
        self.assertEqual(ctx.exception.status, status)
        return ctx.exception.message

    def actions(self, quote):
        return [h["action"] for h in quote["history"]]

    # ------------------------------------------------------------ ajukan

    def test_within_limit_is_finalized_directly(self):
        quote = self.draft(smn=3)
        done = workflow.submit(self.conn, self.sales, quote["id"], today=TODAY)
        self.assertEqual(done["status"], "approved")
        self.assertEqual(done["valid_until"], "2026-12-28")  # 7 hari sejak disetujui
        self.assertEqual(self.actions(done), ["quote.created", "quote.finalized"])
        self.assertTrue(done["can_share"])
        self.assertFalse(done["can_edit"])

    def test_over_limit_needs_reason_then_waits(self):
        quote = self.draft(smn=8)
        message = self.assert_error(400, workflow.submit, self.conn, self.sales, quote["id"], " ", today=TODAY)
        self.assertIn("Alasan diskon", message)
        waiting = workflow.submit(self.conn, self.sales, quote["id"], "Pelanggan order rutin", today=TODAY)
        self.assertEqual((waiting["status"], waiting["submit_note"]), ("pending_approval", "Pelanggan order rutin"))
        self.assertFalse(waiting["can_edit"] or waiting["can_delete"] or waiting["can_submit"] or waiting["can_decide"])
        self.assert_error(409, workflow.submit, self.conn, self.sales, quote["id"], "lagi dong", today=TODAY)
        self.assert_error(409, quotes.update, self.conn, self.sales, quote["id"], self.customer, [], today=TODAY)

    def test_only_creator_or_approver_submits(self):
        quote = self.draft(smn=3)
        self.assert_error(404, workflow.submit, self.conn, self.sales2, quote["id"], today=TODAY)
        self.assert_error(404, workflow.submit, self.conn, self.other, quote["id"], today=TODAY)

    # ------------------------------------------------------------ keputusan

    def test_queue_has_decision_material(self):
        quote = self.pending()
        queue = workflow.queue(self.conn, self.manager)
        item = next(q for q in queue if q["id"] == quote["id"])
        self.assertEqual(item["max_discount_pct"], 8)
        self.assertEqual(item["line_count"], 2)
        self.assertIsNotNone(item["margin_pct"])
        self.assertEqual(item["customer_history"]["invoices"], 0)
        self.assertTrue(item["can_decide"])
        self.assertGreaterEqual(workflow.pending_count(self.conn, self.owner), 1)
        self.assertEqual(workflow.pending_count(self.conn, self.sales), 0)
        self.assert_error(403, workflow.queue, self.conn, self.sales)
        self.assertNotIn(quote["id"], [q["id"] for q in workflow.queue(self.conn, self.other_manager)])

    def test_approve_as_is(self):
        quote = self.pending()
        approved = workflow.approve(self.conn, self.manager, quote["id"], note="Oke", today=TODAY)
        self.assertEqual((approved["status"], approved["decision_note"]), ("approved", "Oke"))
        self.assertEqual(approved["total"], quote["total"])
        self.assertEqual(self.actions(approved)[-2:], ["quote.submitted", "quote.approved"])
        self.assert_error(409, workflow.approve, self.conn, self.manager, quote["id"], today=TODAY)

    def test_approve_with_changed_discount_recalculates(self):
        quote = self.pending(smn=10)
        approved = workflow.approve(self.conn, self.manager, quote["id"], {"1": 7}, "Maksimal 7%", today=TODAY)
        smn = approved["lines"][0]
        self.assertEqual((smn["extra_discount_pct"], smn["unit_price"]), (7, 90_210))  # 100.000 −3% grosir −7%
        self.assertEqual(approved["total"], 90_210 * 10 + 50_000 * 4)
        changes = approved["history"][-1]["changes"]
        self.assertEqual(changes, [{"position": 1, "product": "Semen 50 kg", "from": 10.0, "to": 7.0}])

    def test_changed_discount_still_follows_rules(self):
        quote = self.pending()
        self.assertIn("melebihi batas", self.assert_error(400, workflow.approve, self.conn, self.manager, quote["id"],
                                                         {"1": 13}, today=TODAY))
        self.assert_error(400, workflow.approve, self.conn, self.manager, quote["id"], {"9": 1}, today=TODAY)
        self.assert_error(400, workflow.approve, self.conn, self.manager, quote["id"], {"1": "abc"}, today=TODAY)
        self.assertEqual(quotes.get(self.conn, self.manager, quote["id"])["status"], "pending_approval")

    def test_reject_needs_reason_and_allows_revision(self):
        quote = self.pending()
        self.assert_error(400, workflow.reject, self.conn, self.manager, quote["id"], "")
        rejected = workflow.reject(self.conn, self.manager, quote["id"], "Maksimal 5% untuk toko ini")
        self.assertEqual((rejected["status"], rejected["decided_by"]), ("rejected", "Manager"))
        seen = quotes.get(self.conn, self.sales, quote["id"])
        self.assertTrue(seen["can_edit"])
        self.assertFalse(seen["can_delete"])
        self.assert_error(409, quotes.delete, self.conn, self.sales, quote["id"])
        lines = [{"product_id": self.products["SMN-50"], "qty": 10, "discount_pct": 5}]
        revised = quotes.update(self.conn, self.sales, quote["id"], self.customer, lines, today=TODAY)
        self.assertEqual(revised["status"], "draft")
        self.assertIn("quote.revised", self.actions(revised))
        self.assertEqual(workflow.submit(self.conn, self.sales, quote["id"], today=TODAY)["status"], "approved")

    def test_sales_cannot_decide(self):
        quote = self.pending()
        self.assert_error(403, workflow.approve, self.conn, self.sales, quote["id"], today=TODAY)
        self.assert_error(403, workflow.reject, self.conn, self.sales, quote["id"], "tidak boleh")
        self.assert_error(404, workflow.approve, self.conn, self.other_manager, quote["id"], today=TODAY)

    # ------------------------------------------------------------ bagikan dan link pelanggan

    def test_share_and_public_link(self):
        quote = self.draft(smn=2)
        self.assert_error(409, workflow.share, self.conn, self.sales, quote["id"])
        workflow.submit(self.conn, self.sales, quote["id"], today=TODAY)
        shared = workflow.share(self.conn, self.sales, quote["id"])
        self.assertEqual(shared["status"], "sent")
        token = shared["share_path"].removeprefix("/p/")
        self.assertGreaterEqual(len(token), 40)
        again = workflow.share(self.conn, self.sales, quote["id"])
        self.assertEqual(again["share_path"], shared["share_path"])  # link tidak berubah

        public = workflow.public_quote(self.conn, token)
        self.assertEqual((public["company"], public["number"], public["total"]), ("PT Satu", quote["number"], quote["total"]))
        self.assertEqual(public["note"], "Tempo 14 hari")
        flat = repr(public)
        for secret in ("unit_cost", "margin", "check", "reason", "submit_note", "decision_note", "80000", "80_000"):
            self.assertNotIn(secret, flat)
        viewed = quotes.get(self.conn, self.sales, quote["id"])
        self.assertIsNotNone(viewed["viewed_at"])
        self.assertEqual(self.actions(viewed).count("quote.viewed"), 1)
        workflow.public_quote(self.conn, token)
        self.assertEqual(self.actions(quotes.get(self.conn, self.sales, quote["id"])).count("quote.viewed"), 1)

        self.assert_error(404, workflow.public_quote, self.conn, token[:-1] + ("A" if token[-1] != "A" else "B"))
        self.assert_error(404, workflow.public_quote, self.conn, "")

    def test_expired_quote(self):
        quote = self.draft(smn=2)
        workflow.submit(self.conn, self.sales, quote["id"], today=TODAY)
        token = workflow.share(self.conn, self.sales, quote["id"])["share_path"].removeprefix("/p/")
        self.conn.execute("UPDATE quotes SET valid_until = current_date - 1 WHERE id = %s", (quote["id"],))
        expired = quotes.get(self.conn, self.sales, quote["id"])
        self.assertEqual(expired["status"], "expired")
        self.assertFalse(expired["can_share"])
        self.assertNotIn("share_path", expired)
        self.assertEqual(workflow.public_quote(self.conn, token)["status"], "expired")

    # ------------------------------------------------------------ PDF dan harga pokok

    def test_pdf(self):
        quote = self.draft(smn=2)
        self.assert_error(409, workflow.internal_pdf_data, self.conn, self.sales, quote["id"])
        workflow.submit(self.conn, self.sales, quote["id"], today=TODAY)
        data = workflow.internal_pdf_data(self.conn, self.sales, quote["id"])
        body = pdf.render(data)
        self.assertTrue(body.startswith(b"%PDF"))
        self.assertGreater(len(body), 1500)
        self.assert_error(404, workflow.internal_pdf_data, self.conn, self.sales2, quote["id"])

    def test_sales_do_not_see_floor_price(self):
        lines = [{"product_id": self.products["TIPIS"], "qty": 1, "discount_pct": 1}]
        as_sales = quotes.preview(self.conn, self.sales, self.customer, lines)["lines"][0]
        self.assertEqual(as_sales["status"], "rejected")
        self.assertNotIn("Rp", as_sales["reason"])
        as_owner = quotes.preview(self.conn, self.owner, self.customer, lines)["lines"][0]
        self.assertIn("Rp", as_owner["reason"])


if __name__ == "__main__":
    unittest.main()
