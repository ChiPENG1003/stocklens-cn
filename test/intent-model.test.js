import assert from 'node:assert/strict';
import test from 'node:test';
import {classifyFuzzyIntent, INTENT_MODEL} from '../src/intent-model.js';

// These inputs are absent from the training corpus. Abstentions cost coverage.
const heldOut = {
  growth: [
    '这家企业的主营业务增长不错', '利润增长情况比之前好',
    '公司收入和净利润都增长了一点', '企业最近赚钱能力回升了',
  ],
  value: [
    '估值便宜些比较合适', '想找估值合理一些的票',
    '相比公司的盈利价格不高', '股票定价比市场低一点',
  ],
  stable: [
    '股价的波动率要低一点', '这只股走势稳稳当当',
    '少点大起大落的行情', '走势最近比较平缓',
  ],
  momentum: [
    '近一个月股价涨得比别的多', '股价过去一月一直走高',
    '近期价格有上行动量', '过去几周价格稳步上涨',
  ],
  roe: [
    '希望自有资本的回报率高', '股东的钱赚得更多',
    '净资产的获利能力好些', '公司的净资产收益率比较高',
  ],
  size: [
    '总市值靠前的大公司', '市值规模明显较大',
    '更偏向市值大的股票', '企业规模要大一截',
  ],
};

test('classifies held-out paraphrases with abstention and no wrong tag in the fixture set', (t) => {
  let classified = 0;
  let total = 0;
  for (const [tag, phrases] of Object.entries(heldOut)) {
    for (const phrase of phrases) {
      const result = classifyFuzzyIntent(phrase);
      total += 1;
      if (!result.tag) continue;
      assert.equal(result.tag, tag, phrase);
      assert.notEqual(result.example, phrase, 'hold-out phrase cannot be its own training prototype');
      assert.ok(result.score >= INTENT_MODEL.minimumScore && result.score <= 1);
      assert.ok(result.margin >= INTENT_MODEL.minimumMargin && result.margin <= 1);
      assert.equal('threshold' in result || 'conditions' in result, false);
      classified += 1;
    }
  }
  assert.ok(classified >= 16, `expected at least 16 matching suggestions, received ${classified}`);
  t.diagnostic(`${classified}/${total} classified correctly, ${total - classified} abstained`);
});

test('abstains on unsupported, conflicting, low-evidence and out-of-scope phrases', (t) => {
  const unsupported = [
    '问分析师人数', '我爱成熟公司的老板', '资产负债率要低', '明年一定涨十倍',
    '近五日成交额突然放大', '看资产负债表上的总资产收益率', '希望股价剧烈波动',
    '公司经营规模有多小', '喜欢小盘股票', '股价近期涨得多同时估值便宜',
    '股价忽上忽下的刺激', '股价最近走得稳一点 也偏好大盘股',
  ];
  for (const phrase of unsupported) assert.equal(classifyFuzzyIntent(phrase).tag, null, phrase);
  t.diagnostic(`${unsupported.length}/${unsupported.length} abstentions on this edge-case fixture set`);
});

test('recognizes the example clauses and only returns interpretation metadata', () => {
  const example = {'经营改善': 'growth', '估值合理': 'value', '走势相对稳定': 'stable'};
  for (const [phrase, tag] of Object.entries(example)) {
    assert.equal(classifyFuzzyIntent(`${phrase}。`).tag, tag);
  }
  assert.equal(classifyFuzzyIntent('最近股价走得很稳').tag, 'stable');
  assert.equal(classifyFuzzyIntent('ＲＯＡ较高').reason, 'out-of-scope');
  assert.equal(classifyFuzzyIntent('  ２０２６ ').reason, 'empty');
  assert.equal(classifyFuzzyIntent('经营改善'.repeat(21)).reason, 'too-long');
});
