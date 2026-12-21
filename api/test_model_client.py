"""Klien Gemini tidak boleh menggantung saat kuota habis. Tanpa database dan tanpa jaringan."""

import os
import unittest
from unittest import mock

import httpx

import agent


class ModelClientTest(unittest.TestCase):
    def call(self, status: int, headers: dict):
        sent = []

        def send(_client, request, **_):
            sent.append(request)
            return httpx.Response(status, headers=headers, json={"error": {"message": "x", "code": "x"}}, request=request)

        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "uji"}), mock.patch.object(httpx.Client, "send", send), \
                mock.patch("time.sleep") as sleep:
            client = agent.create_client()
            with self.assertRaises(Exception) as ctx:
                client.interactions.create(model=agent.MODEL, input="Halo", store=False)
        return ctx.exception, sent, sleep

    def test_daily_quota_fails_at_once_instead_of_sleeping_for_hours(self):
        for status in (429, 503):
            error, sent, sleep = self.call(status, {"retry-after": "76982"})
            self.assertEqual(getattr(error, "status_code", None), status)
            self.assertEqual(len(sent), 1)
            sleep.assert_not_called()

    def test_short_server_errors_are_retried_once(self):
        _, sent, _ = self.call(500, {})
        self.assertEqual(len(sent), 2)


if __name__ == "__main__":
    unittest.main()
