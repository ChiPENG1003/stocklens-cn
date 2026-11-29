import unittest

from stocklens.intent import check_compliance, parse_intent, validate_conditions


def criteria(result):
    return [(rule["metric"], rule["operator"], rule["threshold"]) for rule in result["conditions"]]


class IntentTests(unittest.TestCase):
    def test_fuzzy_conditions_require_confirmation(self):
        result = parse_intent("经营改善、估值合理、走势相对稳定")
        self.assertEqual(result["conditions"], [])
        self.assertEqual(result["unsupported"], [])
        self.assertEqual(
            [item["model"]["tag"] for item in result["clarifications"]],
            ["growth", "value", "stable"],
        )
        chosen = [rule for item in result["clarifications"] for rule in item["options"][0]["conditions"]]
        self.assertEqual(len(chosen), 5)
        self.assertTrue(validate_conditions(chosen)["valid"])

    def test_explicit_bounds_and_differing_conjunctions(self):
        result = parse_intent("营收同比至少5%，市盈率大于0且不超过30倍，净利润同比增长超过10%，近20日波动率不高于2%")
        self.assertEqual(criteria(result), [
            ("revenueGrowth", "gte", 5), ("peTtm", "gt", 0), ("peTtm", "lte", 30),
            ("profitGrowth", "gt", 10), ("volatility20d", "lte", 2),
        ])
        self.assertEqual(result["conditions"][3]["phrase"], "净利润同比增长超过10%")
        self.assertEqual(result["clarifications"], [])
        self.assertEqual(result["unsupported"], [])
        prefixed = parse_intent("低于30倍的市盈率且高于5%的净利润同比")
        self.assertEqual(criteria(prefixed), [("peTtm", "lt", 30), ("profitGrowth", "gt", 5)])
        self.assertEqual(prefixed["unsupported"], [])

    def test_range_and_units(self):
        result = parse_intent("市盈率从20到30倍,市值不低于1.5万亿元,ROE低于1,000%")
        self.assertEqual(criteria(result), [
            ("peTtm", "gte", 20), ("peTtm", "lte", 30), ("marketCap", "gte", 15000), ("roe", "lt", 1000),
        ])
        self.assertEqual(criteria(parse_intent("市盈率介于20倍和30倍")), [("peTtm", "gte", 20), ("peTtm", "lte", 30)])
        result = parse_intent("市值至少300000亿元")
        self.assertEqual(criteria(result), [("marketCap", "gte", 300000)])
        self.assertFalse(result["unsupported"])

    def test_negation_keeps_selection_scope_explicit(self):
        result = parse_intent("剔除ROE小于1%的股票，不太想要低波动")
        self.assertEqual(criteria(result), [("roe", "gte", 1)])
        self.assertEqual(result["clarifications"][0]["id"], "stability")
        self.assertEqual(result["clarifications"][0]["options"], [])

    def test_unsupported_metrics_are_not_matched_by_substring(self):
        result = parse_intent(
            "股价大于50元，动态市盈率低于20倍，近60日波动率小于2%，股息率至少3%，换手率高于2%，近20日平均振幅3%以内"
        )
        self.assertEqual(criteria(result), [("swing", "lte", 3)])
        self.assertEqual(len(result["unsupported"]), 5)
        self.assertTrue(any("近60日波动率" in warning for warning in result["unsupported"]))

    def test_rejects_wrong_units_and_invalid_numeric_expression(self):
        for malformed in ("市盈率低于10%", "市盈率低于12美元", "市盈率>1e3", "市盈率高于3.1.4", "市盈率低于1,00"):
            with self.subTest(malformed=malformed):
                result = parse_intent(f"{malformed}，营收同比大于5%")
                self.assertEqual(criteria(result), [("revenueGrowth", "gt", 5)])
                self.assertEqual(len(result["clarifications"]), 1)

    def test_requires_clarification_for_or(self):
        for text in ("营收同比大于10%或者市盈率小于20倍", "市盈率大于15倍或小于10倍", "估值合理或者走势相对稳定"):
            with self.subTest(text=text):
                result = parse_intent(text)
                self.assertEqual(result["conditions"], [])
                self.assertEqual(result["clarifications"][0]["id"], "disjunction")
        self.assertEqual(criteria(parse_intent("市盈率大于或等于30倍")), [("peTtm", "gte", 30)])

    def test_flags_unconsumed_universe_and_other_constraints(self):
        cases = [
            ("营收同比大于5%且只看半导体", [("revenueGrowth", "gt", 5)], "半导体"),
            ("估值合理且排除银行股", [], "排除银行股"),
            ("只看券商股且市盈率低于20倍", [("peTtm", "lt", 20)], "券商股"),
            ("用市盈率低于20倍的科技股", [("peTtm", "lt", 20)], "科技股"),
            ("营收同比高于5%且有政府补贴的股票", [("revenueGrowth", "gt", 5)], "政府补贴"),
        ]
        for text, expected, omitted in cases:
            with self.subTest(text=text):
                result = parse_intent(text)
                self.assertEqual(criteria(result), expected)
                self.assertTrue(any(omitted in warning for warning in result["unsupported"]))

    def test_supported_industries_preserve_other_explicit_and_fuzzy_conditions(self):
        bank = ("industry", "eq", "银行")
        cases = [
            ("营收同比大于 5% 且只看银行股", [("revenueGrowth", "gt", 5), bank]),
            ("只看银行股且市盈率低于20倍", [bank, ("peTtm", "lt", 20)]),
            ("用市盈率低于20倍的银行股", [("peTtm", "lt", 20), bank]),
            ("行业 = 银行", [bank]),
            ("限定银行行业", [bank]),
            ("仅限银行", [bank]),
            ("估值合理且只看银行股", [bank]),
        ]
        for text, expected in cases:
            with self.subTest(text=text):
                result = parse_intent(text)
                self.assertEqual(criteria(result), expected)
                self.assertFalse(result["unsupported"])
        self.assertEqual([c["id"] for c in result["clarifications"]], ["valuation"])

    def test_industry_negation_and_subclasses_do_not_become_positive_matches(self):
        for text in ("我不想要银行股", "不只看银行股", "不限于银行股", "银行股不是我想要的", "中小银行股"):
            with self.subTest(text=text):
                result = parse_intent(text)
                self.assertFalse(result["conditions"])
                self.assertTrue(result["unsupported"])

    def test_industry_validation_conflicts_and_or(self):
        result = parse_intent("银行股或保险股")
        self.assertFalse(result["conditions"])
        self.assertEqual(result["clarifications"][0]["id"], "disjunction")
        checked = validate_conditions(parse_intent("银行股且保险股")["conditions"])
        self.assertFalse(checked["valid"])
        self.assertIn("行业不能同时", checked["conflicts"][0]["message"])
        self.assertTrue(validate_conditions(parse_intent("银行股且只看银行")["conditions"])["valid"])
        for comparison, value, code in (("gt", "银行", "conditionSchema"),
                                        ("eq", "券商", "conditionThreshold"),
                                        ("eq", 0, "conditionThreshold")):
            with self.subTest(comparison=comparison, value=value):
                checked = validate_conditions([{"metric": "industry", "operator": comparison, "threshold": value}])
                self.assertFalse(checked["valid"])
                self.assertEqual(checked["errors"][0]["code"], code)

    def test_preserves_financial_period_constraint(self):
        for text in ("至少连续两季营收同比大于5%", "近三年每个季度营收同比大于5%", "营收同比大于5%且ROE过去三个季度超过10%"):
            with self.subTest(text=text):
                result = parse_intent(text)
                self.assertEqual(criteria(result), [("revenueGrowth", "gt", 5)] if "ROE" in text else [])
                self.assertTrue(any("期间限制" in warning for warning in result["unsupported"]))

    def test_conflicts_respect_strictness_and_precision(self):
        result = validate_conditions(parse_intent("市盈率≥30倍且小于30倍")["conditions"])
        self.assertFalse(result["valid"])
        self.assertEqual(result["conflicts"][0]["conditionIds"], ["explicit-1", "explicit-2"])
        self.assertTrue(validate_conditions(parse_intent("市盈率≥30倍且不超过30倍")["conditions"])["valid"])
        self.assertFalse(validate_conditions(parse_intent("市盈率等于20倍且大于30倍")["conditions"])["valid"])
        precise = validate_conditions(parse_intent("市盈率≥36.51349629倍且不超过36.51349倍")["conditions"])
        self.assertFalse(precise["valid"])
        self.assertIn("36.51349629", precise["conflicts"][0]["message"])
        self.assertIn("36.51349", precise["conflicts"][0]["message"])

    def test_invalid_manual_conditions(self):
        self.assertEqual(validate_conditions([])["errors"][0]["code"], "conditionCount")
        self.assertEqual(
            validate_conditions([{"metric": "unknown", "operator": "gt", "threshold": 0}])["errors"][0]["code"],
            "conditionSchema",
        )
        for invalid in (float("inf"), float("nan"), True, "3", 10**500):
            with self.subTest(invalid=invalid):
                invalid_rule = [{"metric": "roe", "operator": "gt", "threshold": invalid}]
                self.assertEqual(validate_conditions(invalid_rule)["errors"][0]["code"], "conditionThreshold")
        duplicate = {"id": "rule-1", "metric": "roe", "operator": "gt", "threshold": 0}
        self.assertEqual(validate_conditions([duplicate, duplicate])["errors"][0]["code"], "conditionId")

    def test_compliance_flags(self):
        requests = [
            ("买哪只股票，市盈率小于20倍", "investmentAdvice"),
            ("明天会上涨的股票", "prediction"),
            ("确保盈利并持续增长", "guarantee"),
            ("我的邮箱是person@example.test，市盈率<20", "privacy"),
        ]
        for text, code in requests:
            with self.subTest(text=text):
                result = parse_intent(text)
                self.assertEqual(result["conditions"], [])
                self.assertTrue(result["compliance"]["blocked"])
                self.assertTrue(any(item["code"] == code for item in result["compliance"]["flags"]))
        self.assertFalse(check_compliance("请不要买卖建议，筛选市盈率低于30倍")["blocked"])
