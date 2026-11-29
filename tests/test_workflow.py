import json
from pathlib import Path
import unittest

from stocklens.engine import diff_screens, run_screen
from stocklens.intent import parse_intent, validate_conditions


SNAPSHOT = json.loads((Path(__file__).resolve().parents[1] / "data" / "snapshot.json").read_text(encoding="utf-8"))
CHECK_DATE = "2026-11-29"


class WorkflowTests(unittest.TestCase):
    def test_numeric_and_industry_conditions_select_only_banks(self):
        request = parse_intent("营收同比大于 5% 且只看银行股")
        self.assertFalse(request["unsupported"])
        result = run_screen(SNAPSHOT, request["conditions"], CHECK_DATE)
        self.assertTrue(result["ok"])
        self.assertEqual(result["counts"], {"matched": 2, "excluded": 10, "unknown": 0, "total": 12})
        self.assertEqual(
            [row["name"] for row in result["rows"] if row["status"] == "matched"],
            ["招商银行", "工商银行"],
        )
        excluded = next(row for row in result["rows"] if row["name"] == "宁德时代")
        self.assertEqual([decision["status"] for decision in excluded["rules"]], ["pass", "fail"])

    def test_clarified_intent_screens_the_archived_sample(self):
        parsed = parse_intent("经营改善、估值合理、走势相对稳定")
        self.assertFalse(parsed["compliance"]["blocked"])
        self.assertFalse(parsed["conditions"])
        self.assertEqual(len(parsed["clarifications"]), 3)
        confirmed = [
            condition for item in parsed["clarifications"]
            for condition in item["options"][0]["conditions"]
        ]
        self.assertTrue(validate_conditions(confirmed)["valid"])
        result = run_screen(SNAPSHOT, confirmed, CHECK_DATE)
        self.assertTrue(result["ok"])
        self.assertEqual(result["counts"]["total"], 12)
        self.assertGreater(result["counts"]["matched"], 0)
        self.assertGreater(result["counts"]["excluded"], 0)
        self.assertTrue(all(len(row["rules"]) == len(confirmed) for row in result["rows"]))

    def test_threshold_change_shows_the_specific_new_member(self):
        baseline = parse_intent("营收同比不低于5%，市盈率大于0倍且不超过35倍")
        self.assertFalse(baseline["unsupported"])
        self.assertEqual(len(baseline["conditions"]), 3)
        prior = run_screen(SNAPSHOT, baseline["conditions"], CHECK_DATE)
        adjusted = [
            {**rule, "threshold": 40} if rule["metric"] == "peTtm" and rule["operator"] == "lte" else rule
            for rule in baseline["conditions"]
        ]
        current = run_screen(SNAPSHOT, adjusted, CHECK_DATE)
        self.assertEqual(prior["counts"], {"matched": 3, "excluded": 9, "unknown": 0, "total": 12})
        self.assertEqual(current["counts"], {"matched": 4, "excluded": 8, "unknown": 0, "total": 12})
        self.assertEqual([row["name"] for row in diff_screens(prior, current)["added"]], ["恒瑞医药"])
        row = next(stock for stock in current["rows"] if stock["name"] == "恒瑞医药")
        evidence = next(record for record in row["rules"] if record["condition"]["threshold"] == 40)
        self.assertGreater(evidence["evidence"]["value"], 35)
        self.assertLess(evidence["evidence"]["value"], 40)
        self.assertGreater(evidence["evidence"]["raw"]["ttmProfitCny"], 0)
        self.assertTrue(evidence["source"]["url"].startswith("https://"))

    def test_valuation_only_distinguishes_missing_evidence(self):
        conditions = parse_intent("市盈率小于35倍")["conditions"]
        result = run_screen(SNAPSHOT, conditions, CHECK_DATE)
        row = next(stock for stock in result["rows"] if stock["name"] == "隆基绿能")
        self.assertEqual(row["status"], "unknown")
        self.assertEqual(row["rules"][0]["reasonCode"], "missing")
        self.assertLess(row["rules"][0]["evidence"]["raw"]["ttmProfitCny"], 0)

    def test_equal_looking_values_preserve_the_comparison_inputs(self):
        conditions = parse_intent("市盈率不超过36.51349倍")["conditions"]
        result = run_screen(SNAPSHOT, conditions, CHECK_DATE)
        row = next(stock for stock in result["rows"] if stock["name"] == "恒瑞医药")
        decision = row["rules"][0]
        self.assertEqual(row["status"], "excluded")
        self.assertEqual(decision["evidence"]["value"], 36.51349629)
        self.assertEqual(decision["condition"]["threshold"], 36.51349)
