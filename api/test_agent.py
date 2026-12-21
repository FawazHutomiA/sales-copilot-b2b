"""Tes agent penawaran dengan model palsu: tool, usulan, konfirmasi, akses, pencatatan pemakaian."""

import json
import unittest
from datetime import date
from types import SimpleNamespace

import agent
import auth
import catalog
import chat
from agent_tools import TOOL_DECLARATIONS, QuoteTools
from db import as_tenant
from testlib import add_member, fresh_database, leave_empty, new_company

tearDownModule = leave_empty

TODAY = date(2026, 12, 21)
PRODUCTS = """sku,nama,kategori,satuan,isi,harga_pokok,harga_dasar,stok
SMN-50,Semen Portland 50 kg,Semen,sak,50 kg,57000,65000,800
SMN-40,Semen Putih 40 kg,Semen,sak,40 kg,88000,105000,120
CAT-5,Cat Tembok Putih 5 kg,Cat,kaleng,5 kg,95000,120000,3
"""
SECRET_WORDS = ("unit_cost", "margin", "57000", "cost_price", "harga_pokok")


# ---------------------------------------------------------------- model palsu

class Step(SimpleNamespace):
    def model_dump(self, mode="json"):
        return {k: v for k, v in vars(self).items()}


def call(name, **arguments):
    return Step(type="function_call", name=name, arguments=arguments, id=f"call-{name}")


class FakeClient:
    """Mengembalikan langkah-langkah yang sudah ditulis, satu per panggilan model.

    Setiap item skrip berupa daftar Step, string (jawaban akhir), fungsi yang menerima input
    terakhir lalu mengembalikan salah satunya, atau Exception untuk menguji kegagalan.
    """

    def __init__(self, script):
        self.script = list(script)
        self.inputs = []
        self.systems = []
        self.interactions = self

    def create(self, model, system_instruction, input, tools, store):
        self.inputs.append(json.loads(json.dumps(input, default=str)))
        self.systems.append(system_instruction)
        item = self.script.pop(0)
        if callable(item) and not isinstance(item, type):
            item = item(input)
        if isinstance(item, Exception):
            raise item
        usage = SimpleNamespace(total_input_tokens=1200, total_output_tokens=80, total_thought_tokens=10)
        if isinstance(item, str):
            return SimpleNamespace(steps=[Step(type="model_output", content=[{"type": "text", "text": item}])],
                                   output_text=item, usage=usage)
        return SimpleNamespace(steps=item, output_text=None, usage=usage)


def last_result(inputs) -> dict:
    return json.loads(inputs[-1]["result"][0]["text"])


class AgentTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.conn = fresh_database()
        cls.owner = new_company(cls.conn, "CV Bangun Jaya", "owner@bangun.test")
        cls.sales = add_member(cls.conn, cls.owner, "sales", "sales@bangun.test")
        cls.sales2 = add_member(cls.conn, cls.owner, "sales", "sales2@bangun.test")
        catalog.import_products(cls.conn, cls.owner, PRODUCTS)
        catalog.import_customers(
            cls.conn, cls.owner,
            "nama,tipe,kota,wilayah,email_sales\n"
            "TB Sinar Jaya,toko,Bekasi,Timur,sales@bangun.test\n"
            "TB Sinar Abadi,toko,Bogor,Selatan,sales@bangun.test\n"
            "CV Karya Lain,kontraktor,Depok,Selatan,sales2@bangun.test\n",
        )
        with as_tenant(cls.conn, cls.owner["tenant_id"]):
            cls.conn.execute("INSERT INTO glossary (tenant_id, term, meaning) VALUES (%s, 'semen 50', 'Semen Portland 50 kg')",
                             (cls.owner["tenant_id"],))
        cls.products = {p["sku"]: p["id"] for p in catalog.list_products(cls.conn, cls.owner)}
        cls.customers = {c["name"]: c["id"] for c in catalog.list_customers(cls.conn, cls.owner)}
        cls.other = new_company(cls.conn, "PT Lain", "owner@lain.test")
        with as_tenant(cls.conn, cls.other["tenant_id"]):
            cls.conn.execute("INSERT INTO glossary (tenant_id, term, meaning) VALUES (%s, 'rahasia', 'istilah tenant lain')",
                             (cls.other["tenant_id"],))

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()

    def assert_error(self, status, fn, *args, **kwargs):
        with self.assertRaises(auth.AppError) as ctx:
            fn(*args, **kwargs)
        self.assertEqual(ctx.exception.status, status, ctx.exception.message)
        return ctx.exception.message

    def quote_script(self, qty=50, discount=0, customer="TB Sinar Jaya", sku="SMN-50", answer="Berikut usulannya."):
        return [
            [call("cari_pelanggan", kata_kunci=customer)],
            [call("cari_produk", kata_kunci="semen portland")],
            [call("hitung_penawaran", customer_id=self.customers[customer],
                  baris=[{"product_id": self.products[sku], "jumlah": qty, "diskon_persen": discount}])],
            answer,
        ]

    def send(self, user, script, thread_id=None, message="TB Sinar Jaya minta 50 sak semen 50"):
        client = FakeClient(script)
        return chat.send(self.conn, client, user, thread_id, message, today=TODAY), client

    # ------------------------------------------------------------ tool

    def test_tools_offer_no_way_to_save_or_approve(self):
        names = {t["name"] for t in TOOL_DECLARATIONS}
        self.assertEqual(names, {"cari_pelanggan", "cari_produk", "hitung_penawaran", "status_penawaran"})
        self.assertIn("error", QuoteTools(self.conn, self.sales).run("setujui_penawaran", {}))

    def test_search_products_and_customers(self):
        tools = QuoteTools(self.conn, self.sales)
        found = tools.cari_produk("semen portland 50")["hasil"]
        self.assertEqual(found[0]["sku"], "SMN-50")
        self.assertEqual(found[0]["stok"], 800)
        self.assertNotIn("cost_price", json.dumps(found))
        self.assertEqual({p["sku"] for p in tools.cari_produk("semen")["hasil"]}, {"SMN-50", "SMN-40"})
        sinar = [c["nama"] for c in tools.cari_pelanggan("sinar")["hasil"]]
        self.assertEqual(sorted(sinar), ["TB Sinar Abadi", "TB Sinar Jaya"])

    def test_sales_cannot_find_other_sales_customers(self):
        result = QuoteTools(self.conn, self.sales).cari_pelanggan("karya lain")
        self.assertEqual(result["hasil"], [])
        self.assertIn("catatan", result)
        computed = QuoteTools(self.conn, self.sales).hitung_penawaran(
            self.customers["CV Karya Lain"], [{"product_id": self.products["SMN-50"], "jumlah": 1, "diskon_persen": 0}])
        self.assertIn("error", computed)
        self.assertEqual(len(QuoteTools(self.conn, self.owner).cari_pelanggan("karya lain")["hasil"]), 1)

    def test_compute_hides_cost_from_sales_and_flags_stock(self):
        tools = QuoteTools(self.conn, self.sales)
        result = tools.hitung_penawaran(self.customers["TB Sinar Jaya"], [
            {"product_id": self.products["SMN-50"], "jumlah": 50, "diskon_persen": 0},
            {"product_id": self.products["CAT-5"], "jumlah": 5, "diskon_persen": 8},
        ])
        self.assertEqual(result["baris"][0]["harga_satuan"], "Rp61.100")  # Partai -6%
        self.assertTrue(result["perlu_persetujuan_manajer"])
        self.assertTrue(result["bisa_disimpan"])
        self.assertEqual(len(result["peringatan_stok"]), 1)
        dumped = json.dumps({"result": result, "proposal": tools.proposal}, default=str)
        for word in SECRET_WORDS:
            self.assertNotIn(word, dumped)

    def test_prompt_built_from_own_tenant_config(self):
        prompt = agent.system_prompt(agent.tenant_context(self.conn, self.sales), self.sales, TODAY)
        self.assertIn("CV Bangun Jaya", prompt)
        self.assertIn("semen 50 = Semen Portland 50 kg", prompt)
        self.assertIn("sampai 5%", prompt)
        self.assertIn("Partai mulai 50", prompt)
        self.assertNotIn("rahasia", prompt)
        owner_prompt = agent.system_prompt(agent.tenant_context(self.conn, self.owner), self.owner, TODAY)
        self.assertIn("Pengguna adalah owner", owner_prompt)

    # ------------------------------------------------------------ percakapan

    def test_conversation_proposal_and_confirm(self):
        thread, client = self.send(self.sales, self.quote_script(discount=1))
        self.assertEqual(thread["trace"], ["cari_pelanggan", "cari_produk", "hitung_penawaran"])
        self.assertEqual([m["role"] for m in thread["messages"]], ["user", "assistant"])
        proposal = thread["messages"][-1]["proposal"]
        self.assertEqual(proposal["id"], thread["proposal_id"])
        self.assertEqual(proposal["customer"]["name"], "TB Sinar Jaya")
        self.assertEqual(proposal["summary"]["total"], 50 * 60_489)
        self.assertTrue(proposal["can_save"])
        self.assertNotIn("unit_cost", json.dumps(proposal))
        # Model hanya melihat data tenant sendiri.
        self.assertNotIn("CV Karya Lain", json.dumps(client.inputs))

        with as_tenant(self.conn, self.owner["tenant_id"]):
            calls = self.conn.execute(
                "SELECT feature, input_tokens, output_tokens, ok FROM llm_calls WHERE user_id = %s",
                (self.sales["id"],)).fetchall()
        self.assertGreaterEqual(len(calls), 4)
        self.assertEqual((calls[0]["feature"], calls[0]["input_tokens"], calls[0]["ok"]), ("quote_agent", 1200, True))

        self.assert_error(409, chat.confirm, self.conn, self.sales, thread["id"], "usulan-lama", today=TODAY)
        saved = chat.confirm(self.conn, self.sales, thread["id"], proposal["id"], today=TODAY)
        self.assertRegex(saved["quote"]["number"], r"^PN-2612-\d{4}$")
        self.assertIsNone(saved["proposal_id"])
        self.assertEqual(saved["messages"][-1]["role"], "event")
        self.assertEqual(saved["messages"][-2]["proposal"]["saved_quote"]["number"], saved["quote"]["number"])
        self.assert_error(409, chat.confirm, self.conn, self.sales, thread["id"], proposal["id"], today=TODAY)

        # Pesan berikutnya membawa kabar bahwa draf sudah tersimpan, dan riwayat dilanjutkan.
        thread, client = self.send(self.sales, ["Sama-sama."], thread["id"], "makasih")
        sent = client.inputs[0]
        self.assertIn(saved["quote"]["number"], sent[-1]["content"][0]["text"])
        self.assertGreater(len(sent), 1)

    def test_rejected_proposal_cannot_be_saved(self):
        thread, _ = self.send(self.sales, self.quote_script(discount=15))
        proposal = thread["messages"][-1]["proposal"]
        self.assertFalse(proposal["can_save"])
        self.assert_error(400, chat.confirm, self.conn, self.sales, thread["id"], proposal["id"], today=TODAY)

    def test_threads_are_private(self):
        thread, _ = self.send(self.sales, ["Halo, ada yang bisa dibantu?"], message="halo")
        self.assertEqual(chat.get_thread(self.conn, self.sales, thread["id"])["id"], thread["id"])
        for user in (self.sales2, self.owner, self.other):
            self.assert_error(404, chat.get_thread, self.conn, user, thread["id"])
            self.assert_error(404, chat.send, self.conn, FakeClient(["x"]), user, thread["id"], "hai")
        self.assertNotIn(thread["id"], [t["id"] for t in chat.list_threads(self.conn, self.sales2)])
        chat.delete_thread(self.conn, self.sales, thread["id"])
        self.assert_error(404, chat.get_thread, self.conn, self.sales, thread["id"])

    def test_model_failure_keeps_history_and_releases_lock(self):
        thread, _ = self.send(self.sales, ["Halo."], message="halo")
        failed, _ = self.send(self.sales, [[call("cari_produk", kata_kunci="semen")], RuntimeError("putus")],
                              thread["id"], "semen ada?")
        self.assertEqual(failed["messages"][-1]["text"], agent.FALLBACK)
        with as_tenant(self.conn, self.sales["tenant_id"]):
            row = self.conn.execute("SELECT history, busy_until FROM chat_threads WHERE id = %s",
                                    (thread["id"],)).fetchone()
            failures = self.conn.execute("SELECT count(*) AS n FROM llm_calls WHERE NOT ok").fetchone()["n"]
        self.assertIsNone(row["busy_until"])
        self.assertEqual(len([s for s in row["history"] if s["type"] == "user_input"]), 1)
        self.assertGreaterEqual(failures, 1)

    def test_busy_thread_rejects_second_message(self):
        thread, _ = self.send(self.sales, ["Halo."], message="halo")
        with as_tenant(self.conn, self.sales["tenant_id"]):
            self.conn.execute("UPDATE chat_threads SET busy_until = now() + interval '1 minute' WHERE id = %s",
                              (thread["id"],))
        self.assert_error(409, chat.send, self.conn, FakeClient(["x"]), self.sales, thread["id"], "lagi")

    def test_message_length_and_unknown_tool(self):
        self.assert_error(400, chat.send, self.conn, FakeClient([]), self.sales, None, "  ")
        self.assert_error(400, chat.send, self.conn, FakeClient([]), self.sales, None, "x" * 1001)
        thread, _ = self.send(self.sales, [[call("hapus_semua")], "Maaf, tidak bisa."], message="hapus semua data")
        self.assertEqual(thread["messages"][-1]["text"], "Maaf, tidak bisa.")

    def test_status_tool_scoped_to_own_quotes(self):
        thread, _ = self.send(self.sales2, [
            [call("hitung_penawaran", customer_id=self.customers["CV Karya Lain"],
                  baris=[{"product_id": self.products["SMN-40"], "jumlah": 2, "diskon_persen": 0}])],
            "Ini usulannya."], message="CV Karya Lain 2 sak semen putih")
        number = chat.confirm(self.conn, self.sales2, thread["id"], thread["proposal_id"], today=TODAY)["quote"]["number"]
        self.assertEqual(QuoteTools(self.conn, self.sales2).status_penawaran(number.lower())["status"], "draft")
        self.assertIn("error", QuoteTools(self.conn, self.sales).status_penawaran(number))
        self.assertEqual(QuoteTools(self.conn, self.owner).status_penawaran(number)["nomor"], number)


class AgentHttpTest(unittest.TestCase):
    def test_chat_over_http_with_fake_model(self):
        fresh_database().close()
        from fastapi.testclient import TestClient

        import main

        client = TestClient(main.app)
        headers = {"x-niaga": "1"}
        client.post("/api/auth/signup", headers=headers, json={
            "company": "PT Satu", "name": "Owner", "email": "owner@satu.test", "password": "rahasia-uji-123"})
        client.post("/api/products/import", headers=headers, json={"csv": PRODUCTS})
        client.post("/api/customers/import", headers=headers, json={"csv": "nama,tipe,wilayah\nTB X,toko,Barat\n"})
        product = client.get("/api/products?q=SMN-50").json()["products"][0]["id"]
        customer = client.get("/api/customers").json()["customers"][0]["id"]
        fake = FakeClient([[call("hitung_penawaran", customer_id=customer,
                                 baris=[{"product_id": product, "jumlah": 10, "diskon_persen": 0}])], "Siap."])
        main.app.dependency_overrides[main.model_client] = lambda: fake
        try:
            sent = client.post("/api/chat", headers=headers, json={"message": "TB X 10 sak semen"})
            self.assertEqual(sent.status_code, 200, sent.text)
            thread = sent.json()
            self.assertEqual(client.get("/api/chat/threads").json()["threads"][0]["id"], thread["id"])
            confirmed = client.post(f"/api/chat/threads/{thread['id']}/confirm", headers=headers,
                                    json={"proposal_id": thread["proposal_id"]})
            self.assertEqual(confirmed.status_code, 200, confirmed.text)
            self.assertEqual(len(client.get("/api/quotes").json()["quotes"]), 1)
            self.assertEqual(client.post("/api/chat", headers=headers, json={"message": ""}).status_code, 400)
        finally:
            main.app.dependency_overrides.clear()
        self.assertEqual(client.post("/api/chat", json={"message": "x"}).status_code, 403)


if __name__ == "__main__":
    unittest.main()
