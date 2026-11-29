export async function fetchSnapshot(url, fetcher = fetch) {
  const response = await fetcher(url, {
    cache: 'no-store',
    signal: AbortSignal.timeout(8000)
  })
  if (!response.ok) throw new Error(`数据文件读取失败（HTTP ${response.status}）`)

  let snapshot
  try {
    snapshot = await response.json()
  } catch {
    throw new Error('数据接口返回的内容无法解析为 JSON')
  }
  if (!snapshot || typeof snapshot !== 'object' || !snapshot.stocks?.length) {
    throw new Error('数据文件缺少有效股票样本')
  }
  return snapshot
}
