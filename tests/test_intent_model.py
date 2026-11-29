import unittest

from stocklens.intent_model import INTENT_MODEL, classify_fuzzy_intent


class IntentModelTests(unittest.TestCase):
    def test_held_out_phrases(self):
        held_out = {
            "growth": [
                "这家企业的主营业务增长不错", "利润增长情况比之前好",
                "公司收入和净利润都增长了一点", "企业最近赚钱能力回升了",
            ],
            "value": [
                "估值便宜些比较合适", "想找估值合理一些的票",
                "相比公司的盈利价格不高", "股票定价比市场低一点",
            ],
            "stable": [
                "股价的波动率要低一点", "这只股走势稳稳当当",
                "少点大起大落的行情", "走势最近比较平缓",
            ],
            "momentum": [
                "近一个月股价涨得比别的多", "股价过去一月一直走高",
                "近期价格有上行动量", "过去几周价格稳步上涨",
            ],
            "roe": [
                "希望自有资本的回报率高", "股东的钱赚得更多",
                "净资产的获利能力好些", "公司的净资产收益率比较高",
            ],
            "size": [
                "总市值靠前的大公司", "市值规模明显较大",
                "更偏向市值大的股票", "企业规模要大一截",
            ],
        }
        classified = 0
        for label, phrases in held_out.items():
            for phrase in phrases:
                with self.subTest(phrase=phrase):
                    result = classify_fuzzy_intent(phrase)
                    if result["tag"] is None:
                        continue
                    self.assertEqual(result["tag"], label)
                    self.assertNotEqual(result["example"], phrase)
                    self.assertGreaterEqual(result["score"], INTENT_MODEL["minimumScore"])
                    self.assertLessEqual(result["score"], 1)
                    self.assertGreaterEqual(result["margin"], INTENT_MODEL["minimumMargin"])
                    self.assertNotIn("conditions", result)
                    self.assertNotIn("threshold", result)
                    classified += 1
        self.assertGreaterEqual(classified, 16)

    def test_abstains_on_ambiguous_or_unsupported_phrases(self):
        phrases = [
            "问分析师人数", "我爱成熟公司的老板", "资产负债率要低", "明年一定涨十倍",
            "近五日成交额突然放大", "看资产负债表上的总资产收益率", "希望股价剧烈波动",
            "公司经营规模有多小", "喜欢小盘股票", "股价近期涨得多同时估值便宜",
            "股价忽上忽下的刺激", "股价最近走得稳一点 也偏好大盘股",
        ]
        for phrase in phrases:
            with self.subTest(phrase=phrase):
                self.assertIsNone(classify_fuzzy_intent(phrase)["tag"])

    def test_example_phrases_and_edge_inputs(self):
        cases = {"经营改善": "growth", "估值合理": "value", "走势相对稳定": "stable", "最近股价走得很稳": "stable"}
        for phrase, category in cases.items():
            self.assertEqual(classify_fuzzy_intent(f"{phrase}。")["tag"], category)
        self.assertEqual(classify_fuzzy_intent("ＲＯＡ较高")["reason"], "out-of-scope")
        self.assertEqual(classify_fuzzy_intent("  ２０２６ ")["reason"], "empty")
        self.assertEqual(classify_fuzzy_intent("经营改善" * 21)["reason"], "too-long")
