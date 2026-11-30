// Both deployment targets execute the same Python package.
const release = new URL(import.meta.url).search
const bootUrl = new URL(`../data/bootstrap.json${release}`, import.meta.url)
const apiUrl = new URL('../api/workbench', import.meta.url)
const workerUrl = new URL(`./python-worker.js${release}`, import.meta.url)
const waitLimit = 25000

async function readJson(url, options, label) {
  let response
  try {
    response = await fetch(url, {
      ...options, cache: 'no-cache', signal: AbortSignal.timeout(waitLimit)
    })
  } catch (error) {
    throw new Error(error.name === 'TimeoutError' ? `${label}超时，请重试。` : `${label}失败，请重试。`)
  }
  let value
  try {
    value = await response.json()
  } catch {
    throw new Error(`${label}返回了无效数据（HTTP ${response.status}）。`)
  }
  if (!response.ok) throw new Error(typeof value?.error === 'string' ? value.error : `${label}失败（HTTP ${response.status}）。`)
  return value
}

function workbenchRequest(url, label, options = {}) {
  return async (method, payload = {}) => {
    const response = await readJson(url, {
      ...options,
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ method, payload })
    }, label)
    return response.data
  }
}

function createApiRuntime() {
  const request = workbenchRequest(apiUrl, 'Python 服务请求')
  return {
    initialize: () => request('initialize'),
    refresh: () => request('refresh'),
    checkModel: modelId => request('checkModel', { modelId }),
    parseIntent: (text, modelId) => request('parseIntent', modelId ? { text, useLLM: true, modelId } : { text }),
    runScreen: (conditions, previousConditions, expectedSnapshotId) =>
      request('runScreen', { conditions, previousConditions, expectedSnapshotId }),
    checkMonitor: conditions => request('checkMonitor', { conditions }),
    explainEvidence: payload => request('explainEvidence', payload)
  }
}

function remoteLLMEndpoint() {
  const base = document.querySelector('meta[name="stocklens-llm-api-base"]')?.content
  try {
    const url = new URL(base)
    if (url.protocol !== 'https:' || url.username || url.password || url.search || url.hash) return null
    url.pathname = url.pathname.replace(/\/+$/, '') + '/api/workbench'
    return url
  } catch {
    return null
  }
}

function createWorkerRuntime() {
  const endpoint = remoteLLMEndpoint()
  const remote = endpoint && workbenchRequest(endpoint, 'AI 服务请求', {
    credentials: 'omit', redirect: 'error', referrerPolicy: 'no-referrer'
  })
  let worker
  let nextId = 0
  const pending = new Map()

  function reset(message) {
    worker?.terminate()
    worker = undefined
    for (const request of pending.values()) {
      clearTimeout(request.timer)
      request.reject(new Error(message))
    }
    pending.clear()
  }

  function getWorker() {
    if (worker) return worker
    worker = new Worker(workerUrl, { type: 'module' })
    worker.addEventListener('message', ({ data }) => {
      const task = pending.get(data.id)
      if (!task) return
      if (data.startupError) {
        reset(data.error)
        return
      }
      clearTimeout(task.timer)
      pending.delete(data.id)
      if (typeof data.error === 'string') task.reject(new Error(data.error))
      else task.resolve(data.data)
    })
    worker.addEventListener('error', () => reset('浏览器内的 Python 运行时启动失败，请重试。'))
    worker.addEventListener('messageerror', () => reset('无法读取 Python 运行结果，请重试。'))
    return worker
  }

  function request(method, payload = {}) {
    return new Promise((resolve, reject) => {
      const target = getWorker()
      const id = ++nextId
      const timer = setTimeout(() => reset('Python 运行时等待超时，请重试。'), waitLimit)
      pending.set(id, { resolve, reject, timer })
      try {
        target.postMessage({ id, method, payload })
      } catch (error) {
        pending.delete(id)
        clearTimeout(timer)
        reject(error)
      }
    })
  }

  return {
    initialize: () => readJson(bootUrl, {}, '示例快照读取'),
    warmup: () => request('warmup'),
    refresh: () => request('refresh'),
    capabilities: remote ? () => remote('capabilities') : undefined,
    checkModel: remote ? modelId => remote('checkModel', { modelId }) : undefined,
    async parseIntent(text, modelId) {
      if (!modelId || !remote) return request('parseIntent', { text })
      try {
        return await remote('parseIntent', { text, useLLM: true, modelId })
      } catch {
        const intent = await request('parseIntent', { text })
        return { ...intent, intentMode: 'fallback' }
      }
    },
    runScreen: (conditions, previousConditions, expectedSnapshotId) =>
      request('runScreen', { conditions, previousConditions, expectedSnapshotId }),
    checkMonitor: conditions => request('checkMonitor', { conditions }),
    explainEvidence: remote ? payload => remote('explainEvidence', payload) : undefined
  }
}

export function createRuntime() {
  const mode = document.querySelector('meta[name="stocklens-runtime"]')?.content
  return mode === 'api' ? createApiRuntime() : createWorkerRuntime()
}
