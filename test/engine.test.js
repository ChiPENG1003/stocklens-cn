import test from 'node:test';
import assert from 'node:assert/strict';
import { diffScreens, inspectSnapshot, runScreen } from '../src/engine.js';

const date = '2026-11-27';
const evaluation = { asOf: '2026-11-29' };
const pe = (value, extra = {}) => ({
  value, asOf: date, unit: '倍', source: 'quotes', field: 'PE_TTM', raw: { PE_TTM: value }, ...extra,
});
const stock = (symbol, metrics) => ({ symbol, name: symbol, industry: '制造', metrics });
const rule = (metric, operator, threshold) => ({
  id: [metric, operator, threshold].join('-'), metric, operator, threshold, origin: 'manual',
});

function snapshot(stocks, extra = {}) {
  return {
    asOf: date,
    mode: 'archive',
    sources: { quotes: { provider: 'Provider', url: 'https://example.com/quotes' } },
    stocks,
    ...extra,
  };
}

test('strict and inclusive operators use unrounded values, with exact evidence and time', () => {
  const cohort = snapshot([
    stock('000001.SZ', { peTtm: pe(20) }),
    stock('000002.SZ', { peTtm: pe(20.0001) }),
  ]);
  const result = runScreen(cohort, [rule('peTtm', 'lte', 20)], evaluation);
  assert.equal(result.ok, true);
  assert.equal(result.historical, true);
  assert.equal(result.asOf, date);
  assert.equal(result.ageDays, 2);
  assert.deepEqual(result.counts, { matched: 1, excluded: 1, unknown: 0, total: 2 });
  assert.equal(result.rows[0].rules[0].evidence.raw.PE_TTM, 20);
  assert.equal(result.rows[0].rules[0].source.url, 'https://example.com/quotes');
  assert.equal(runScreen(cohort, [rule('peTtm', 'lt', 20)], evaluation).counts.matched, 0);
  assert.equal(runScreen(cohort, [rule('peTtm', 'eq', 20)], evaluation).counts.matched, 1);
  assert.equal(runScreen(cohort, [rule('peTtm', 'gte', 20)], evaluation).counts.matched, 2);
  assert.equal(runScreen(cohort, [rule('peTtm', 'gt', 20)], evaluation).counts.matched, 1);
});

test('false AND unknown excludes and keeps both rule explanations', () => {
  const result = runScreen(snapshot([
    stock('000001.SZ', { peTtm: pe(30) }),
    stock('000002.SZ', { peTtm: pe(15) }),
  ]), [rule('peTtm', 'lt', 25), rule('roe', 'gte', 8)], evaluation);
  assert.deepEqual(result.rows.map(({ status }) => status), ['excluded', 'unknown']);
  assert.deepEqual(result.rows[0].rules.map(({ reasonCode }) => reasonCode), ['fail', 'missing']);
  assert.deepEqual(result.rows[1].rules.map(({ reasonCode }) => reasonCode), ['pass', 'missing']);
});

test('never converts failed, conflicting, stale, incomplete, future, or negative PE evidence into a pass', () => {
  const evidence = [
    pe(2, { status: 'error', reason: '上游超时' }),
    pe(2, { status: 'conflict' }),
    pe(2, { asOf: '2026-11-26' }),
    pe(2, { asOf: '2026-11-28' }),
    pe(2, { raw: null }),
    pe(2, { source: 'absent' }),
    pe(2, { unit: '%' }),
    pe('2'),
    pe(-2),
    pe(null),
  ];
  const result = runScreen(snapshot(evidence.map((record, index) => (
    stock(String(index), { peTtm: record })
  ))), [rule('peTtm', 'lt', 25)], evaluation);
  assert.equal(result.counts.unknown, evidence.length);
  assert.equal(result.rows[0].rules[0].reason, '上游超时');
  assert.deepEqual(result.rows.map((row) => row.rules[0].reasonCode), [
    'source-error', 'conflict', 'stale', 'future', 'untraceable', 'untraceable', 'untraceable', 'untraceable',
    'missing', 'missing',
  ]);
});

test('requires financial disclosures to have been available at the archive cutoff', () => {
  const roe = { value: 12, asOf: '2026-09-30', unit: '%', raw: 12, source: 'quotes', field: 'ROE' };
  const result = runScreen(snapshot([
    stock('000001.SZ', { roe: { ...roe, availableAt: '2026-10-20' } }),
    stock('000002.SZ', { roe: { ...roe, availableAt: '2026-11-30' } }),
    stock('000003.SZ', { roe }),
    stock('000004.SZ', { roe: { ...roe, availableAt: '2026-10-20', maxAgeDays: 1 } }),
  ]), [rule('roe', 'gte', 8)], evaluation);

  assert.deepEqual(result.rows.map((row) => row.rules[0].reasonCode), [
    'pass', 'future', 'untraceable', 'stale',
  ]);
});

test('rejects missing/failed, future or corrupt snapshots and contradictory conditions', () => {
  const cohort = snapshot([stock('000001.SZ', { peTtm: pe(20) })]);
  assert.equal(inspectSnapshot(null, evaluation).code, 'snapshot-missing');
  assert.equal(inspectSnapshot({ ...cohort, status: 'error' }, evaluation).code, 'snapshot-error');
  assert.equal(inspectSnapshot({ ...cohort, asOf: '2026-12-01' }, evaluation).code, 'snapshot-future');
  assert.equal(inspectSnapshot({ ...cohort, asOf: '2026-11-31' }, evaluation).code, 'invalid-date');
  assert.equal(inspectSnapshot({ ...cohort, stocks: [] }, evaluation).code, 'empty-universe');
  assert.equal(inspectSnapshot({ ...cohort, stocks: [...cohort.stocks, ...cohort.stocks] }, evaluation).code, 'duplicate-symbol');
  assert.equal(runScreen(cohort, [], evaluation).code, 'invalid-conditions');
  assert.equal(runScreen(cohort, [rule('peTtm', 'lte', 15), rule('peTtm', 'gte', 20)], evaluation).code, 'invalid-conditions');
});

test('only attributes admissions and removals to conditions when data are identical', () => {
  const cohort = snapshot([
    stock('000001.SZ', { peTtm: pe(20) }),
    stock('000002.SZ', { peTtm: pe(30) }),
  ]);
  const before = runScreen(cohort, [rule('peTtm', 'lte', 25)], evaluation);
  const after = runScreen(structuredClone(cohort), [rule('peTtm', 'lte', 35)], evaluation);
  const change = diffScreens(before, after);
  assert.equal(change.baseline, true);
  assert.equal(change.changed, 1);
  assert.deepEqual(change.added, [
    { symbol: '000002.SZ', name: '000002.SZ', from: 'excluded', to: 'matched' },
  ]);
  assert.deepEqual(diffScreens(after, before).removed.map((row) => row.symbol), ['000002.SZ']);

  const refreshed = runScreen({ ...cohort, capturedAt: '2026-11-29T14:30:00Z' }, after.conditions, evaluation);
  assert.equal(diffScreens(before, refreshed).reason, 'snapshot-changed');
  assert.equal(diffScreens(undefined, after).baseline, false);
});
