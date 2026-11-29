import json
import math
from pathlib import Path
import unittest
from urllib.parse import urlsplit


SNAPSHOT = json.loads((Path(__file__).resolve().parents[1] / "data" / "snapshot.json").read_text(encoding="utf-8"))


class SnapshotTests(unittest.TestCase):
    def test_links_and_availability(self):
        self.assertEqual(len(SNAPSHOT["stocks"]), 12)
        self.assertEqual(SNAPSHOT["mode"], "historical")
        for stock in SNAPSHOT["stocks"]:
            for metric in stock["metrics"].values():
                self.assertLessEqual(metric["asOf"], metric["availableAt"])
                self.assertLessEqual(metric["availableAt"], SNAPSHOT["asOf"])
                self.assertIn(metric["source"], metric["sourceIds"])
                for source_id in metric["sourceIds"]:
                    source = SNAPSHOT["sources"][source_id]
                    self.assertEqual(urlsplit(source["url"]).scheme, "https")
                    self.assertTrue(source["provider"])
                    self.assertGreaterEqual(source["retrievedAt"], SNAPSHOT["asOf"])

    def test_valuation_reconstructs_price_and_disclosure_inputs(self):
        for stock in SNAPSHOT["stocks"]:
            with self.subTest(stock=stock["symbol"]):
                metrics = stock["metrics"]
                cap = metrics["marketCap"]["raw"]
                market_value = cap["closeCny"] * cap["shares"]
                earnings = metrics["peTtm"]["raw"]
                profit = earnings["profit2025Cny"] + earnings["profit9m2026Cny"] - earnings["profit9m2025Cny"]
                self.assertAlmostEqual(metrics["marketCap"]["value"], market_value / 1e8, delta=1e-8)
                self.assertAlmostEqual(metrics["pb"]["value"], market_value / metrics["pb"]["raw"]["parentEquityCny"], delta=1e-8)
                if profit <= 0:
                    self.assertEqual(metrics["peTtm"]["status"], "missing")
                    self.assertIsNone(metrics["peTtm"]["value"])
                else:
                    self.assertAlmostEqual(metrics["peTtm"]["value"], market_value / profit, delta=1e-8)

    def test_price_metrics_and_source_conflicts(self):
        conflicts = []
        for stock in SNAPSHOT["stocks"]:
            with self.subTest(stock=stock["symbol"]):
                metrics = stock["metrics"]
                returns = metrics["return20d"]["raw"]
                stats = metrics["volatility20d"]["raw"]
                count = stats["returnObservations"]
                swing = metrics["swing"]
                inputs = swing["raw"]
                self.assertEqual(count, 20)
                self.assertEqual(stats["verifiedCloseObservations"], 21)
                self.assertEqual(returns["endCloseCny"], metrics["close"]["value"])
                change = (returns["endCloseCny"] / returns["startCloseCny"] - 1) * 100
                volatility = math.sqrt(
                    (stats["sumSquaredDailyReturn"] - stats["sumDailyReturn"] ** 2 / count) / (count - 1),
                ) * 100
                self.assertAlmostEqual(metrics["return20d"]["value"], change, delta=1e-8)
                self.assertAlmostEqual(metrics["volatility20d"]["value"], volatility, delta=1e-8)
                if inputs.get("disagreements"):
                    self.assertEqual(swing["status"], "conflict")
                    self.assertIsNone(swing["value"])
                    self.assertTrue(swing["reason"])
                    conflicts.append(stock["symbol"])
                else:
                    self.assertAlmostEqual(swing["value"], inputs["sumDailySwing"] / inputs["observations"] * 100, delta=1e-8)
        self.assertEqual(conflicts, ["002594.SZ", "300750.SZ"])
