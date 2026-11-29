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

function createApiRuntime() {
  const request = async (method, payload = {}) => {
    const response = await readJson(apiUrl, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ method, payload })
    }, 'Python 服务请求')
    return response.data
  }
  return {
    initialize: () => request('initialize'),
    refresh: () => request('refresh'),
    parseIntent: text => request('parseIntent', { text }),
    runScreen: (conditions, previousConditions, expectedSnapshotId) =>
      request('runScreen', { conditions, previousConditions, expectedSnapshotId }),
    checkMonitor: conditions => request('checkMonitor', { conditions })
  }
}

function createWorkerRuntime() {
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
    parseIntent: text => request('parseIntent', { text }),
    runScreen: (conditions, previousConditions, expectedSnapshotId) =>
      request('runScreen', { conditions, previousConditions, expectedSnapshotId }),
    checkMonitor: conditions => request('checkMonitor', { conditions })
  }
}

export function createRuntime() {
  const mode = document.querySelector('meta[name="stocklens-runtime"]')?.content
  return mode === 'api' ? createApiRuntime() : createWorkerRuntime()
}
