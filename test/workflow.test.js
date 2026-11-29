import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { diffScreens, runScreen } from '../src/engine.js'
import { parseIntent, validateConditions } from '../src/intent.js'

const snapshot = JSON.parse(readFileSync(new URL('../data/snapshot.json', import.meta.url), 'utf8'))
const checkDate = { asOf: '2026-11-29' }

test('qualitative intent can be clarified then screened on the archived sample', () => {
  const parsed = parseIntent('经营改善、估值合理、走势相对稳定')
  assert.equal(parsed.compliance.blocked, false)
  assert.equal(parsed.conditions.length, 0)
  assert.equal(parsed.clarifications.length, 3)
  const confirmed = parsed.clarifications.flatMap(question => question.options[0].conditions)
  assert.equal(validateConditions(confirmed).valid, true)
  const result = runScreen(snapshot, confirmed, checkDate)
  assert.equal(result.ok, true)
  assert.equal(result.counts.total, 12)
  assert.ok(result.counts.matched > 0)
  assert.ok(result.counts.excluded > 0)
  assert.ok(result.rows.every(stock => stock.rules.length === confirmed.length))
})

test('same-snapshot threshold change shows the specific new member and evidence', () => {
  const baseline = parseIntent('营收同比不低于5%，市盈率大于0倍且不超过35倍')
  assert.equal(baseline.unsupported.length, 0)
  assert.equal(baseline.conditions.length, 3)
  const previous = runScreen(snapshot, baseline.conditions, checkDate)
  const adjusted = baseline.conditions.map(rule =>
    rule.metric === 'peTtm' && rule.operator === 'lte' ? { ...rule, threshold: 40 } : rule)
  const next = runScreen(snapshot, adjusted, checkDate)
  assert.deepEqual(previous.counts, { matched: 3, excluded: 9, unknown: 0, total: 12 })
  assert.deepEqual(next.counts, { matched: 4, excluded: 8, unknown: 0, total: 12 })
  assert.deepEqual(diffScreens(previous, next).added.map(row => row.name), ['恒瑞医药'])
  const row = next.rows.find(stock => stock.name === '恒瑞医药')
  const pe = row.rules.find(rule => rule.condition.threshold === 40)
  assert.ok(pe.evidence.value > 35 && pe.evidence.value < 40)
  assert.ok(pe.evidence.raw.ttmProfitCny > 0)
  assert.ok(pe.source.url.startsWith('https://'))
})

test('valuation-only intent distinguishes insufficient evidence from exclusion', () => {
  const { conditions } = parseIntent('市盈率小于35倍')
  const result = runScreen(snapshot, conditions, checkDate)
  const row = result.rows.find(stock => stock.name === '隆基绿能')
  assert.equal(row.status, 'unknown')
  assert.equal(row.rules[0].reasonCode, 'missing')
  assert.ok(row.rules[0].evidence.raw.ttmProfitCny < 0)
})
