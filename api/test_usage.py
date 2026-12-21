"""Tes pemakaian LLM: biaya, kuota pesan, batas anggota, ganti paket, laporan owner, isolasi tenant."""

import threading
import unittest
from decimal import Decimal

import agent
import auth
import chat
import psycopg
import usage
from db import as_tenant, connect
from plans import PLANS
from test_agent import FakeClient, call
from testlib import TEST_PASSWORD, add_member, fresh_database, leave_empty, new_company

tearDownModule = leave_empty

FREE = PLANS["free"]
# FakeClient melaporkan 1.200 token input, 80 output, 10 berpikir per panggilan.
CALL_COST = Decimal("0.000585")


class CostTest(unittest.TestCase):
    def test_thought_tokens_billed_as_output(self):
        self.assertEqual(usage.cost_usd(agent.MODEL, 1200, 80, 10), CALL_COST)
        self.assertEqual(usage.cost_usd(agent.MODEL, 1_000_000, 1_000_000, 0), Decimal("2.80"))

    def test_current_model_has_a_price(self):
        self.assertIn(agent.MODEL, usage.PRICES)
        with self.assertRaises(KeyError):
            usage.cost_usd("model-tanpa-harga", 1, 1, 1)


class UsageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.conn = fresh_database()

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()

    def setUp(self):
        self.conn.execute("TRUNCATE tenants CASCADE")
        self.owner = new_company(self.conn, "PT Satu", "owner@satu.test", plan="free")
        self.sales = add_member(self.conn, self.owner, "sales", "sales@satu.test")

    def assert_error(self, status, fn, *args, **kwargs):
        with self.assertRaises(auth.AppError) as ctx:
            fn(*args, **kwargs)
        self.assertEqual(ctx.exception.status, status, ctx.exception.message)
        return ctx.exception.message

    def spend(self, user, count, status="ok", created="now()"):
        self.conn.execute(
            f"INSERT INTO agent_messages (tenant_id, user_id, feature, status, created_at) "
            f"SELECT %s, %s, 'quote_agent', %s, {created} FROM generate_series(1, %s)",
            (user["tenant_id"], user["id"], status, count))

    def send(self, user, script, thread_id=None):
        return chat.send(self.conn, FakeClient(script), user, thread_id, "halo")

    # ------------------------------------------------------------ pencatatan

    def test_one_message_with_two_model_calls(self):
        self.send(self.sales, [[call("cari_produk", kata_kunci="semen")], "Tidak ada."])
        report = usage.report(self.conn, self.owner)
        self.assertEqual(report["messages"], {"used": 1, "limit": 200})
        self.assertEqual((report["totals"]["calls"], report["totals"]["input_tokens"],
                          report["totals"]["output_tokens"]), (2, 2400, 180))
        self.assertAlmostEqual(report["totals"]["cost_usd"], float(CALL_COST * 2))
        linked = self.conn.execute("SELECT count(DISTINCT message_id) AS n, count(message_id) AS c FROM llm_calls").fetchone()
        self.assertEqual((linked["n"], linked["c"]), (1, 2))

    def test_failed_answer_returns_the_quota_but_cost_stays(self):
        self.send(self.sales, [[call("cari_produk", kata_kunci="semen")], RuntimeError("putus")])
        report = usage.report(self.conn, self.owner)
        self.assertEqual(report["messages"]["used"], 0)
        self.assertEqual((report["totals"]["calls"], report["totals"]["failed_calls"]), (2, 1))
        self.assertAlmostEqual(report["totals"]["cost_usd"], float(CALL_COST))

    def test_rejected_message_uses_no_quota(self):
        self.assert_error(400, self.send_text, "  ")
        self.assert_error(404, self.send, self.sales, ["x"], 999_999)
        self.assertEqual(usage.quota(self.conn, self.sales)["used"], 0)

    def send_text(self, text):
        return chat.send(self.conn, FakeClient(["x"]), self.sales, None, text)

    def test_deleting_thread_keeps_usage(self):
        thread = self.send(self.sales, ["Halo."])
        chat.delete_thread(self.conn, self.sales, thread["id"])
        self.assertEqual(usage.quota(self.conn, self.sales)["used"], 1)

    # ------------------------------------------------------------ kuota

    def test_quota_exhausted_is_refused_without_calling_model(self):
        self.spend(self.sales, FREE.messages - 1)
        thread = self.send(self.sales, ["Pesan terakhir."])
        client = FakeClient(["tidak boleh terpanggil"])
        message = self.assert_error(429, chat.send, self.conn, client, self.sales, None, "lagi")
        self.assertIn("Kuota 200 pesan bulan ini sudah habis", message)
        self.assertIn("Hubungi owner", message)
        self.assertEqual(client.inputs, [])
        # Tidak ada percakapan kosong yang tertinggal, dan percakapan lama tidak terkunci.
        self.assertEqual(len(chat.list_threads(self.conn, self.sales)), 1)
        self.assert_error(429, chat.send, self.conn, client, self.sales, thread["id"], "lagi")
        with as_tenant(self.conn, self.sales["tenant_id"]):
            busy = self.conn.execute("SELECT busy_until FROM chat_threads").fetchone()["busy_until"]
        self.assertIsNone(busy)
        # Analitik memakai kuota yang sama.
        self.assertIn("paket Pro", self.assert_error(429, chat.ask, self.conn, client, self.owner, None, "omzet?"))

    def test_pro_unlocks_and_failed_or_old_messages_do_not_count(self):
        self.spend(self.sales, FREE.messages)
        self.assert_error(429, self.send, self.sales, ["x"])
        usage.change_plan(self.conn, self.owner, "pro")
        self.assertEqual(self.send(self.sales, ["Halo."])["messages"][-1]["text"], "Halo.")
        self.assertEqual(usage.quota(self.conn, self.sales)["limit"], 2000)

        other = new_company(self.conn, "PT Dua", "owner@dua.test", plan="free")
        self.spend(other, FREE.messages, status="failed")
        self.spend(other, FREE.messages, created=f"{usage.MONTH_START} - interval '1 second'")
        self.spend(other, 1, created=usage.MONTH_START)
        self.assertEqual(usage.quota(self.conn, other)["used"], 1)

    def test_two_messages_at_once_cannot_pass_the_limit(self):
        self.spend(self.sales, FREE.messages - 1)
        barrier, results = threading.Barrier(2), []

        def attempt(user):
            with connect() as conn:
                barrier.wait()
                try:
                    chat.send(conn, FakeClient(["ok"]), user, None, "halo")
                    results.append("ok")
                except auth.AppError as e:
                    results.append(e.status)

        threads = [threading.Thread(target=attempt, args=(u,)) for u in (self.owner, self.sales)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(sorted(map(str, results)), ["429", "ok"])
        self.assertEqual(usage.quota(self.conn, self.sales)["used"], FREE.messages)

    # ------------------------------------------------------------ anggota dan paket

    def test_member_limit(self):
        spare = auth.create_invite(self.conn, self.owner, "sales")
        third = add_member(self.conn, self.owner, "manager", "manager@satu.test")
        self.assertIn("maksimal 3 anggota", self.assert_error(409, auth.create_invite, self.conn, self.owner, "sales"))
        self.assert_error(409, auth.accept_invite, self.conn, spare, "Budi", "budi@satu.test", TEST_PASSWORD)
        # Menonaktifkan anggota mengosongkan tempat; undangan yang tadi ditolak masih berlaku.
        auth.set_disabled(self.conn, self.owner, third["id"], True)
        auth.accept_invite(self.conn, spare, "Budi", "budi@satu.test", TEST_PASSWORD)
        self.assert_error(409, auth.set_disabled, self.conn, self.owner, third["id"], False)
        auth.set_disabled(self.conn, self.owner, self.sales["id"], False)  # sudah aktif: tidak memakai tempat baru

    def test_change_plan(self):
        for user in (self.sales, add_member(self.conn, self.owner, "manager", "manager@satu.test")):
            self.assert_error(403, usage.change_plan, self.conn, user, "pro")
            self.assert_error(403, usage.report, self.conn, user)
            self.assertEqual(usage.quota(self.conn, user)["limit"], 200)
        self.assert_error(400, usage.change_plan, self.conn, self.owner, "gratis-selamanya")
        self.assertEqual(usage.change_plan(self.conn, self.owner, "pro")["plan"], "pro")
        usage.change_plan(self.conn, self.owner, "pro")  # tidak berubah, tidak dicatat lagi
        add_member(self.conn, self.owner, "sales", "sales4@satu.test")
        self.assertIn("Nonaktifkan 1 anggota", self.assert_error(409, usage.change_plan, self.conn, self.owner, "free"))
        changes = self.conn.execute("SELECT detail FROM audit_log WHERE action = 'plan.changed'").fetchall()
        self.assertEqual([c["detail"] for c in changes], [{"from": "free", "to": "pro"}])

    # ------------------------------------------------------------ laporan dan isolasi

    def test_report_breakdown(self):
        self.send(self.sales, ["Halo."])
        self.send(self.sales, ["Halo."])
        chat.ask(self.conn, FakeClient(["Belum ada data."]), self.owner, None, "omzet?")
        self.spend(self.sales, 5, created=f"{usage.MONTH_START} - interval '1 day'")
        report = usage.report(self.conn, self.owner)
        self.assertEqual({f["key"]: f["messages"] for f in report["features"]}, {"quote_agent": 2, "analytics": 1})
        self.assertEqual([(u["role"], u["messages"]) for u in report["users"]], [("sales", 2), ("owner", 1)])
        self.assertEqual(sum(d["messages"] for d in report["daily"]), 3)
        self.assertEqual(report["daily"][0]["date"], report["month"])
        self.assertEqual([m["messages"] for m in report["months"]], [3, 5])
        self.assertAlmostEqual(sum(f["cost_usd"] for f in report["features"]), report["totals"]["cost_usd"])
        self.assertEqual(report["members"], {"used": 2, "limit": 3})

    def test_empty_report(self):
        report = usage.report(self.conn, self.owner)
        self.assertEqual((report["totals"]["calls"], report["totals"]["cost_usd"], report["months"]), (0, 0.0, []))

    def test_tenants_do_not_share_usage(self):
        other = new_company(self.conn, "PT Dua", "owner@dua.test", plan="free")
        self.spend(other, FREE.messages)
        self.send(other_user := self.sales, ["Halo."])
        self.assertEqual(usage.quota(self.conn, other_user)["used"], 1)
        self.assertEqual([u["name"] for u in usage.report(self.conn, self.owner)["users"]], [self.sales["name"]])
        with as_tenant(self.conn, self.owner["tenant_id"]):
            seen = self.conn.execute("SELECT count(*) AS n FROM agent_messages").fetchone()["n"]
        self.assertEqual(seen, 1)

    def test_app_role_cannot_rewrite_usage(self):
        self.send(self.sales, ["Halo."])
        for sql in ("DELETE FROM agent_messages", "UPDATE agent_messages SET created_at = now() - interval '1 year'",
                    "DELETE FROM llm_calls", "UPDATE llm_calls SET cost_usd = 0"):
            with self.assertRaises(psycopg.errors.InsufficientPrivilege), as_tenant(self.conn, self.owner["tenant_id"]):
                self.conn.execute(sql)

    def test_http(self):
        from fastapi.testclient import TestClient

        import main

        client, headers = TestClient(main.app), {"x-niaga": "1"}
        self.assertEqual([client.get(p).status_code for p in ("/api/usage", "/api/quota")], [401, 401])
        client.post("/api/auth/login", headers=headers, json={"email": "owner@satu.test", "password": TEST_PASSWORD})
        self.assertEqual(client.get("/api/quota").json()["limit"], 200)
        self.assertEqual(client.put("/api/plan", json={"plan": "pro"}).status_code, 403)
        self.assertEqual(client.put("/api/plan", headers=headers, json={"plan": "pro"}).json()["messages"]["limit"], 2000)
        self.assertEqual(client.get("/api/me").json()["tenant"]["plan"], "pro")
        self.assertEqual(client.get("/api/usage").json()["plan"], "pro")


if __name__ == "__main__":
    unittest.main()
