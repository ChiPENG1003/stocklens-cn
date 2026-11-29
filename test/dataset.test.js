import assert from 'node:assert/strict'
import test from 'node:test'
import { fetchSnapshot } from '../src/dataset.js'

const URL = 'https://example.test/data/snapshot.json'

test('data loader uses a bounded uncached request and returns the received snapshot', async () => {
  const snapshot = { asOf: '2026-11-27', stocks: [{ symbol: 'example' }] }
  const loaded = await fetchSnapshot(URL, (url, options) => {
    assert.equal(url, URL)
    assert.equal(options.cache, 'no-store')
    assert.ok(options.signal instanceof AbortSignal)
    return new Response(JSON.stringify(snapshot))
  })
  assert.deepEqual(loaded, snapshot)
})

test('data loader exposes HTTP errors, invalid JSON and empty snapshots', async () => {
  await assert.rejects(fetchSnapshot(URL, () => new Response('', { status: 503 })), /HTTP 503/)
  await assert.rejects(fetchSnapshot(URL, () => new Response('<!doctype html>')), /JSON/)
  await assert.rejects(fetchSnapshot(URL, () => new Response('{"stocks":[]}')), /缺少有效股票样本/)
})

test('data loader preserves network and timeout errors for the caller', async () => {
  const timeout = new DOMException('Timed out', 'TimeoutError')
  await assert.rejects(fetchSnapshot(URL, () => { throw timeout }), error => error === timeout)
  await assert.rejects(fetchSnapshot(URL, () => Promise.reject(new TypeError('network error'))), /network error/)
})
