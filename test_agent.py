import tempfile, unittest
from datetime import datetime, timezone
import agent as A

NOW = datetime(2026, 12, 23, 15, tzinfo=timezone.utc)
UP = [100 + i * 0.1 + (0.5 if i % 2 else -0.5) for i in range(80)]


class Rules(unittest.TestCase):
    def new(self):
        return A.Agent(tempfile.mkdtemp())

    def test_signal(self):
        self.assertTrue(A.buy_signal(UP))

    def test_budget_and_no_duplicate(self):
        a = self.new()
        a.step("SPY", UP, 108, NOW)
        self.assertAlmostEqual(a.s["cash"], 95)
        a.step("SPY", UP, 108 * 1.07, NOW)   # hedefte sat
        self.assertIsNone(a.s["position"])
        self.assertGreater(a.s["cash"], 100)
        a.step("SPY", UP, 108, NOW)          # aynı gün ikinci emir yok
        self.assertIsNone(a.s["position"])

    def test_floor_blocks(self):
        a = self.new()
        a.s["cash"] = 95.0
        a.step("SPY", UP, 108, NOW)
        self.assertIsNone(a.s["position"])

    def test_stop_and_persistence(self):
        a = self.new()
        a.step("SPY", UP, 108, NOW)
        b = A.Agent(__import__("os").path.dirname(a.state_file))
        b.step("SPY", UP, 100, NOW)
        self.assertIsNone(b.s["position"])
        self.assertGreater(b.s["day_loss"], 0)

    def test_parse_excludes_today(self):
        d = 86400
        data = {"chart": {"result": [{"meta": {"regularMarketPrice": 1.01, "regularMarketTime": 100 * d + 50},
                "timestamp": [i * d for i in range(40, 101)],
                "indicators": {"quote": [{"close": [1.0] * 61}]}}]}}
        self.assertEqual(len(A.parse(data)[0]), 60)


    def test_books_and_ids(self):
        a = self.new()
        a.step("SPY", UP, 108, NOW)
        a.step("SPY", UP, 100, NOW)
        import csv
        rows = list(csv.DictReader(open(a.log_file)))
        self.assertEqual([r["islem_no"] for r in rows], ["1", "2"])
        self.assertAlmostEqual(a.s["cash"], 100 + float(rows[1]["net_kz"]), 3)
        self.assertLess(float(rows[1]["ana_sermaye"]), 100)
        self.assertEqual(float(rows[0]["kullanilabilir_kar"]), 0)
        a.s["cash"] += 1
        with self.assertRaises(A.SafeStop):
            a.save()


unittest.main()
