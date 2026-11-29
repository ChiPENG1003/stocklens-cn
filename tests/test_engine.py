from copy import deepcopy
import json
from pathlib import Path
import unittest

from stocklens.engine import INDUSTRY_SOURCE_ID, diff_screens, inspect_snapshot, run_screen, snapshot_key


DATA_DATE = "2026-11-27"
CHECK_DATE = "2026-11-29"
PROJECT = Path(__file__).resolve().parents[1]


def pe(value, **extra):
    return {
        "value": value, "asOf": DATA_DATE, "unit": "倍", "source": "quotes",
        "field": "PE_TTM", "raw": {"PE_TTM": value}, **extra,
    }


def stock(symbol, **metrics):
    return {"symbol": symbol, "name": symbol, "industry": "制造", "metrics": metrics}


def rule(metric, comparison, threshold):
    return {
        "id": f"{metric}-{comparison}-{threshold}",
        "metric": metric, "operator": comparison, "threshold": threshold, "origin": "manual",
    }


def snapshot(*stocks, **extra):
    return {
        "asOf": DATA_DATE,
        "mode": "archive",
        "sources": {"quotes": {"provider": "Provider", "url": "https://example.com/quotes"}},
        "stocks": list(stocks),
        **extra,
    }


class EngineTests(unittest.TestCase):
    def test_industry_labels_carry_traceable_evidence_and_missing_states(self):
        matched = {**stock("000001.SZ"), "industry": "银行"}
        excluded = {**stock("000002.SZ"), "industry": "家电"}
        missing = {**stock("000003.SZ"), "industry": None}
        invalid = {**stock("000004.SZ"), "industry": "样本外类别"}
        cohort = snapshot(matched, excluded, missing, invalid)
        rows = run_screen(cohort, [rule("industry", "eq", "银行")], CHECK_DATE)["rows"]
        decisions = [row["rules"][0] for row in rows]
        self.assertEqual([row["status"] for row in rows], ["matched", "excluded", "unknown", "unknown"])
        self.assertEqual([item["reasonCode"] for item in decisions], ["pass", "fail", "missing", "untraceable"])
        self.assertEqual(decisions[0]["evidence"]["source"], INDUSTRY_SOURCE_ID)
        self.assertIn("SOURCES.md", decisions[0]["source"]["url"])
        self.assertEqual(decisions[0]["evidence"]["raw"], {"symbol": "000001.SZ", "label": "银行"})

    def test_comparisons_use_unrounded_values_and_preserve_evidence(self):
        cohort = snapshot(
            stock("000001.SZ", peTtm=pe(20)),
            stock("000002.SZ", peTtm=pe(20.0001)),
        )
        result = run_screen(cohort, [rule("peTtm", "lte", 20)], CHECK_DATE)
        self.assertTrue(result["ok"])
        self.assertTrue(result["historical"])
        self.assertEqual(result["asOf"], DATA_DATE)
        self.assertEqual(result["ageDays"], 2)
        self.assertEqual(result["counts"], {"matched": 1, "excluded": 1, "unknown": 0, "total": 2})
        self.assertEqual(result["rows"][0]["rules"][0]["evidence"]["raw"]["PE_TTM"], 20)
        self.assertEqual(result["rows"][0]["rules"][0]["source"]["url"], "https://example.com/quotes")
        for comparison, expected in [("lt", 0), ("eq", 1), ("gte", 2), ("gt", 1)]:
            with self.subTest(comparison=comparison):
                screened = run_screen(cohort, [rule("peTtm", comparison, 20)], CHECK_DATE)
                self.assertEqual(screened["counts"]["matched"], expected)

    def test_failed_and_unknown_condition_remain_visible(self):
        result = run_screen(
            snapshot(stock("000001.SZ", peTtm=pe(30)), stock("000002.SZ", peTtm=pe(15))),
            [rule("peTtm", "lt", 25), rule("roe", "gte", 8)], CHECK_DATE,
        )
        self.assertEqual([row["status"] for row in result["rows"]], ["excluded", "unknown"])
        self.assertEqual(
            [[entry["reasonCode"] for entry in row["rules"]] for row in result["rows"]],
            [["fail", "missing"], ["pass", "missing"]],
        )

    def test_evidence_anomalies_cannot_pass(self):
        records = [
            pe(2, status="error", reason="上游超时"), pe(2, status="conflict"),
            pe(2, asOf="2026-11-26"), pe(2, asOf="2026-11-28"), pe(2, raw=None),
            pe(2, source="absent"), pe(2, unit="%"), pe("2"), pe(True),
            pe(float("inf")), pe(-2), pe(None),
        ]
        result = run_screen(
            snapshot(*(stock(str(index), peTtm=record) for index, record in enumerate(records))),
            [rule("peTtm", "lt", 25)], CHECK_DATE,
        )
        self.assertEqual(result["counts"]["unknown"], len(records))
        self.assertEqual(result["rows"][0]["rules"][0]["reason"], "上游超时")
        self.assertEqual(
            [row["rules"][0]["reasonCode"] for row in result["rows"]],
            ["source-error", "conflict", "stale", "future", *["untraceable"] * 6, "missing", "missing"],
        )

    def test_financial_disclosures_respect_archive_cutoff(self):
        roe = {"value": 12, "asOf": "2026-09-30", "unit": "%", "raw": 12, "source": "quotes", "field": "ROE"}
        records = [
            {**roe, "availableAt": "2026-10-20"},
            {**roe, "availableAt": "2026-11-30"},
            roe,
            {**roe, "availableAt": "2026-10-20", "maxAgeDays": 1},
        ]
        result = run_screen(
            snapshot(*(stock(str(index), roe=record) for index, record in enumerate(records))),
            [rule("roe", "gte", 8)], CHECK_DATE,
        )
        self.assertEqual(
            [row["rules"][0]["reasonCode"] for row in result["rows"]],
            ["pass", "future", "untraceable", "stale"],
        )

    def test_invalid_snapshots_and_conditions_are_rejected(self):
        row = stock("000001.SZ", peTtm=pe(20))
        cohort = snapshot(row)
        failures = [
            (None, "snapshot-missing"),
            ({**cohort, "status": "error"}, "snapshot-error"),
            ({**cohort, "asOf": "2026-12-01"}, "snapshot-future"),
            ({**cohort, "asOf": "2026-11-31"}, "invalid-date"),
            ({**cohort, "stocks": []}, "empty-universe"),
            ({**cohort, "stocks": [row, row]}, "duplicate-symbol"),
        ]
        for failure, code in failures:
            with self.subTest(code=code):
                self.assertEqual(inspect_snapshot(failure, CHECK_DATE)["code"], code)
        self.assertEqual(run_screen(cohort, [], CHECK_DATE)["code"], "invalid-conditions")
        conflicting = [rule("peTtm", "lte", 15), rule("peTtm", "gte", 20)]
        self.assertEqual(run_screen(cohort, conflicting, CHECK_DATE)["code"], "invalid-conditions")

    def test_snapshot_fingerprint_and_condition_changes(self):
        cohort = snapshot(stock("000001.SZ", peTtm=pe(20)), stock("000002.SZ", peTtm=pe(30)))
        before = run_screen(cohort, [rule("peTtm", "lte", 25)], CHECK_DATE)
        other_order = dict(reversed(list(deepcopy(cohort).items())))
        after = run_screen(other_order, [rule("peTtm", "lte", 35)], CHECK_DATE)
        self.assertRegex(before["snapshotKey"], r"^[a-f0-9]{64}$")
        self.assertEqual(before["snapshotKey"], snapshot_key(other_order))
        change = diff_screens(before, after)
        self.assertTrue(change["baseline"])
        self.assertEqual(change["changed"], 1)
        self.assertEqual(change["added"], [
            {"symbol": "000002.SZ", "name": "000002.SZ", "from": "excluded", "to": "matched"},
        ])
        self.assertEqual([row["symbol"] for row in diff_screens(after, before)["removed"]], ["000002.SZ"])
        refreshed = run_screen({**cohort, "capturedAt": "2026-11-29T14:30:00Z"}, after["conditions"], CHECK_DATE)
        self.assertEqual(diff_screens(before, refreshed)["reason"], "snapshot-changed")
        self.assertFalse(diff_screens(None, after)["baseline"])

    def test_hengrui_valuation_with_failed_annual_source(self):
        dataset = json.loads((PROJECT / "data" / "snapshot.json").read_text(encoding="utf-8"))
        hengrui = next(row for row in dataset["stocks"] if row["symbol"] == "600276.SH")
        evidence = hengrui["metrics"]["peTtm"]
        annual_id = next(source_id for source_id in evidence["sourceIds"] if source_id.endswith("-annual"))
        dataset["sources"][annual_id]["status"] = "error"
        self.assertEqual(dataset["sources"][evidence["source"]]["status"], "ok")
        screened = run_screen(dataset, [rule("peTtm", "lte", 40)], CHECK_DATE)
        row = next(item for item in screened["rows"] if item["symbol"] == hengrui["symbol"])
        self.assertEqual(row["status"], "unknown")
        self.assertEqual(row["rules"][0]["reasonCode"], "source-error")
        self.assertIn("年度报告", row["rules"][0]["reason"])
        self.assertEqual(row["rules"][0]["evidence"]["value"], evidence["value"])

    def test_required_link_rejects_missing_unsafe_and_future_sources(self):
        cohort = snapshot(stock("000001.SZ", peTtm=pe(20, sourceIds=["quotes", "filing"])))
        failures = [
            (None, "untraceable"),
            ({"url": "https://name:secret@example.com/filing"}, "untraceable"),
            ({"url": "https://example.com/filing", "status": "conflict"}, "conflict"),
            ({"url": "https://example.com/filing", "availableAt": "2026-11-28"}, "future"),
            ({"url": "https://example.com/filing", "availableAt": "2026-11-31"}, "untraceable"),
        ]
        for source, reason_code in failures:
            with self.subTest(source=source):
                cohort["sources"]["filing"] = source
                result = run_screen(cohort, [rule("peTtm", "lte", 40)], CHECK_DATE)
                self.assertEqual(result["rows"][0]["status"], "unknown")
                self.assertEqual(result["rows"][0]["rules"][0]["reasonCode"], reason_code)
