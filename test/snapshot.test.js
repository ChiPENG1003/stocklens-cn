import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';

const snapshot = JSON.parse(await readFile(
  new URL('../data/snapshot.json', import.meta.url),
  'utf8',
));

function assertClose(actual, expected) {
  assert.ok(Math.abs(actual - expected) < 0.00000001, `${actual} differs from ${expected}`);
}

test('snapshot evidence links and availability dates are valid', () => {
  assert.equal(snapshot.stocks.length, 12);
  assert.equal(snapshot.mode, 'historical');
  for (const stock of snapshot.stocks) {
    for (const metric of Object.values(stock.metrics)) {
      assert.ok(metric.asOf <= metric.availableAt);
      assert.ok(metric.availableAt <= snapshot.asOf);
      assert.ok(metric.sourceIds.includes(metric.source));
      for (const id of metric.sourceIds) {
        const source = snapshot.sources[id];
        assert.equal(new URL(source.url).protocol, 'https:');
        assert.ok(source.provider);
        assert.ok(source.retrievedAt >= snapshot.asOf);
      }
    }
  }
});

test('valuation can be recomputed for each stock from price and disclosure inputs', () => {
  for (const { metrics } of snapshot.stocks) {
    const cap = metrics.marketCap.raw;
    const marketValue = cap.closeCny * cap.shares;
    const earnings = metrics.peTtm.raw;
    const profit = earnings.profit2025Cny + earnings.profit9m2026Cny - earnings.profit9m2025Cny;

    assertClose(metrics.marketCap.value, marketValue / 1e8);
    assertClose(metrics.pb.value, marketValue / metrics.pb.raw.parentEquityCny);
    if (profit <= 0) {
      assert.equal(metrics.peTtm.status, 'missing');
      assert.equal(metrics.peTtm.value, null);
    } else {
      assertClose(metrics.peTtm.value, marketValue / profit);
    }
  }
});

test('price metrics can be recomputed and conflicting inputs remain unavailable', () => {
  for (const { metrics } of snapshot.stocks) {
    const { startCloseCny, endCloseCny } = metrics.return20d.raw;
    const {
      returnObservations: count,
      sumDailyReturn: sum,
      sumSquaredDailyReturn: squares,
      verifiedCloseObservations,
    } = metrics.volatility20d.raw;
    const swing = metrics.swing;
    const swingInputs = swing.raw;

    assert.equal(count, 20);
    assert.equal(verifiedCloseObservations, 21);
    assert.equal(endCloseCny, metrics.close.value);
    assertClose(metrics.return20d.value, (endCloseCny / startCloseCny - 1) * 100);
    assertClose(metrics.volatility20d.value, Math.sqrt((squares - sum ** 2 / count) / (count - 1)) * 100);

    if (swingInputs.disagreements) {
      assert.equal(swing.status, 'conflict');
      assert.equal(swing.value, null);
      assert.ok(swing.reason);
    } else {
      assertClose(swing.value, swingInputs.sumDailySwing / swingInputs.observations * 100);
    }
  }
  const conflicts = snapshot.stocks.filter(({ metrics }) => metrics.swing.status === 'conflict');
  assert.deepEqual(conflicts.map(({ symbol }) => symbol), ['002594.SZ', '300750.SZ']);
});

