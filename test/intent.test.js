import assert from 'node:assert/strict';
import test from 'node:test';
import { checkCompliance, parseIntent, validateConditions } from '../src/intent.js';

const criteria = ({ conditions }) => conditions.map(({ metric, operator, threshold }) => [metric, operator, threshold]);

test('matched fuzzy phrases offer model-grounded choices without creating executable rules', () => {
  const result = parseIntent('经营改善、估值合理、走势相对稳定');
  assert.deepEqual(result.conditions, []);
  assert.deepEqual(result.clarifications.map(({ model }) => model.tag), ['growth', 'value', 'stable']);
  assert.equal(result.clarifications[0].options[0].conditions.length, 2);
  const chosen = result.clarifications.flatMap(({ options }) => options[0].conditions);
  assert.equal(validateConditions(chosen).valid, true);
});

test('parses inclusive bounds, multiple bounds, financial aliases, and percentages', () => {
  const result = parseIntent('营收同比至少5%，市盈率大于0且不超过30倍，净利润同比增长超过10%，近20日波动率不高于2%');
  assert.deepEqual(criteria(result), [
    ['revenueGrowth', 'gte', 5], ['peTtm', 'gt', 0], ['peTtm', 'lte', 30],
    ['profitGrowth', 'gt', 10], ['volatility20d', 'lte', 2],
  ]);
  assert.equal(result.conditions[3].phrase, '净利润同比增长超过10%');
  assert.deepEqual(result.clarifications, []);
});

test('normalizes range limits, thousand separators, and market cap units', () => {
  assert.deepEqual(criteria(parseIntent('市盈率从20到30倍,市值不低于1.5万亿元,ROE低于1,000%')), [
    ['peTtm', 'gte', 20], ['peTtm', 'lte', 30], ['marketCap', 'gte', 15000], ['roe', 'lt', 1000],
  ]);
});

test('preserves single-bound exclusions and sends negated fuzzy preference for clarification', () => {
  const result = parseIntent('剔除ROE小于1%的股票，不太想要低波动');
  assert.deepEqual(criteria(result), [['roe', 'gte', 1]]);
  assert.equal(result.clarifications[0].id, 'stability');
  assert.deepEqual(result.clarifications[0].options, []);
});

test('flags unavailable data and scope instead of matching misleading substring metrics', () => {
  const result = parseIntent('股价大于50元，动态市盈率低于20倍，近60日波动率小于2%，股息率至少3%，换手率高于2%，近20日平均振幅3%以内');
  assert.deepEqual(criteria(result), [['swing', 'lte', 3]]);
  assert.equal(result.unsupported.length, 5);
  assert.ok(result.unsupported.some(message => message.includes('近60日波动率')));
});

test('clarifies unsupported units or ambiguous numbers while retaining supported sibling conditions', () => {
  for (const malformed of ['市盈率低于10%', '市盈率低于12美元', '市盈率>1e3', '市盈率高于3.1.4', '市盈率低于1,00']) {
    const result = parseIntent(`${malformed}，营收同比大于5%`);
    assert.deepEqual(criteria(result), [['revenueGrowth', 'gt', 5]], malformed);
    assert.equal(result.clarifications.length, 1, malformed);
  }
});

test('asks before converting OR semantics into editable conditions', () => {
  for (const disjunction of ['营收同比大于10%或者市盈率小于20倍', '市盈率大于15倍或小于10倍', '估值合理或者走势相对稳定']) {
    const result = parseIntent(disjunction);
    assert.deepEqual(result.conditions, []);
    assert.equal(result.clarifications[0].id, 'disjunction');
  }
  assert.deepEqual(criteria(parseIntent('市盈率大于或等于30倍')), [['peTtm', 'gte', 30]]);
});

test('validates strict endpoints, closed endpoints and equality conflicts', () => {
  const conflict = validateConditions(parseIntent('市盈率≥30倍且小于30倍').conditions);
  assert.equal(conflict.valid, false);
  assert.deepEqual(conflict.conflicts[0].conditionIds, ['explicit-1', 'explicit-2']);
  assert.equal(validateConditions(parseIntent('市盈率≥30倍且不超过30倍').conditions).valid, true);
  assert.equal(validateConditions(parseIntent('市盈率等于20倍且大于30倍').conditions).valid, false);
});

test('rejects empty, unsupported, duplicate, or nonfinite manual conditions', () => {
  assert.equal(validateConditions([]).errors[0].code, 'conditionCount');
  assert.equal(validateConditions([{ metric: 'unknown', operator: 'gt', threshold: 0 }]).errors[0].code, 'conditionSchema');
  assert.equal(validateConditions([{ metric: 'roe', operator: 'gt', threshold: Infinity }]).errors[0].code, 'conditionThreshold');
  const repeated = { id: 'rule-1', metric: 'roe', operator: 'gt', threshold: 0 };
  assert.equal(validateConditions([repeated, repeated]).errors[0].code, 'conditionId');
});

test('blocks personalized order advice, sure-fire predictions, guarantees, and identifiable input', () => {
  const requests = [
    ['买哪只股票，市盈率小于20倍', 'investmentAdvice'],
    ['明天会上涨的股票', 'prediction'],
    ['确保盈利并持续增长', 'guarantee'],
    ['我的邮箱是 person@example.test，市盈率<20', 'privacy'],
  ];
  for (const [request, code] of requests) {
    const result = parseIntent(request);
    assert.deepEqual(result.conditions, []);
    assert.equal(result.compliance.blocked, true);
    assert.ok(result.compliance.flags.some(flag => flag.code === code));
  }
  assert.equal(checkCompliance('请不要买卖建议，筛选市盈率低于30倍').blocked, false);
});
