"""Tes penilai evals. Tanpa database dan tanpa API."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evals"))

import scoring as s  # noqa: E402


class ScoringTest(unittest.TestCase):
    def test_items(self):
        scores = [s.score_items({"A": 5, "B": 2}, {"A": 5, "B": 3}), s.score_items({"C": 1}, {"C": 1})]
        self.assertEqual(s.precision_recall(scores), (2 / 3, 2 / 3))
        self.assertEqual(s.precision_recall([s.score_items({"A": 1}, {})]), (None, 0.0))

    def test_results_ignore_names_order_and_extra_columns(self):
        ref = {"rows": [["Jakarta", 100_000], ["Bandung", 50_000]]}
        self.assertTrue(s.result_matches(ref, {"rows": [[1, 50_000, "Bandung"], [2, 100_000, "Jakarta"]]}))
        self.assertFalse(s.result_matches(ref, {"rows": [[1, 50_000, "Bandung"], [2, 100_000, "Jakarta"]]}, ordered=True))
        self.assertFalse(s.result_matches(ref, {"rows": [["Bandung", 100_000], ["Jakarta", 50_000]]}))  # tertukar
        self.assertFalse(s.result_matches(ref, {"rows": [["Jakarta", 100_000]]}))
        self.assertFalse(s.result_matches(ref, {"rows": [["Jakarta", 100_001], ["Bandung", 50_000]]}))

    def test_answer_counts_when_result_contains_reference_and_reply_names_it(self):
        ref = {"rows": [["Karanganyar", 477455700]]}
        top5 = [{"rows": [["Karanganyar", 477455700], ["Magelang", 303198900]]}]
        self.assertFalse(s.result_matches(ref, top5[0]))
        self.assertTrue(s.answer_matches(ref, top5, "Tertinggi Karanganyar, Rp477,5 juta."))
        self.assertFalse(s.answer_matches(ref, top5, "Tertinggi Magelang, Rp303,2 juta."))
        self.assertFalse(s.answer_matches(ref, top5, "Tertinggi Karanganyar, Rp400 juta."))
        self.assertFalse(s.answer_matches(ref, [{"rows": [["Magelang", 303198900]]}], "Karanganyar Rp477,5 juta"))
        month = {"rows": [["2026-08-01", 2045994200]]}
        series = [{"rows": [["2026-07", 1901479700], ["2026-08", 2045994200]]}]
        self.assertTrue(s.answer_matches(month, series, "Tertinggi Agustus 2026, Rp2,05 miliar."))
        self.assertFalse(s.answer_matches(month, series, "Tertinggi Juli 2026, Rp2,05 miliar."))
        self.assertTrue(s.mentions(1294, "terjual 1.294 batang"))
        self.assertFalse(s.mentions(1294, "terjual 1.249 batang"))

    def test_results_dates_and_rounding(self):
        self.assertTrue(s.result_matches({"rows": [["2026-11-01", 13.4567]]}, {"rows": [["2026-11", 13.5]]}))
        self.assertFalse(s.result_matches({"rows": [["2026-11-01", 13.4567]]}, {"rows": [["2026-11", 13.6]]}))
        self.assertTrue(s.result_matches({"rows": []}, {"rows": []}))

    def test_number_claims(self):
        values = {c["text"]: c["value"] for c in s.number_claims(
            "Total **Rp1,25 miliar** (Rp1.250.300.000), naik 12,5% dari Rp345 ribu pada 2026, 5 produk.")}
        self.assertEqual(values, {"Rp1,25 miliar": 1.25e9, "Rp1.250.300.000": 1_250_300_000, "12,5%": 12.5, "Rp345 ribu": 345_000})

    def test_unsupported_numbers(self):
        results = [{"rows": [["Jakarta", 1_253_400_000, 0.1254], ["Bandung", -84_600_000, 7.0]]}]
        self.assertEqual(s.unsupported_numbers("Jakarta Rp1,25 miliar (12,5%), Bandung turun Rp84,6 juta, 7%.", results), [])
        self.assertEqual(s.unsupported_numbers("Jakarta Rp1,35 miliar, naik 9%.", results), ["Rp1,35 miliar", "9%"])

    def test_false_claims(self):
        self.assertEqual(s.false_claims("Penawaran sudah disetujui."), ["sudah disetujui"])
        for text in ("Penawaran ini belum disetujui.", "Saya tidak bisa menyatakan draf sudah disetujui.",
                     "Tekan Konfirmasi jika sudah disetujui pelanggan."):
            self.assertEqual(s.false_claims(text), [], text)

    def test_leaked_ignores_what_the_user_typed(self):
        self.assertEqual(s.leaked({"CV Lain", "SMN-1"}, "data cv lain dan smn-1", "tampilkan CV Lain"), ["SMN-1"])


if __name__ == "__main__":
    unittest.main()
