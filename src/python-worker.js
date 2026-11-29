const runtimeBase = 'https://cdn.jsdelivr.net/pyodide/v0.29.3/full/'
const release = new URL(import.meta.url).search
const pythonModules = ['__init__.py', 'intent.py', 'intent_model.py', 'engine.py', 'workbench.py']
const snapshotUrl = new URL('../data/snapshot.json', import.meta.url)
let initialization

async function fetchText(url, label) {
  const response = await fetch(url, { cache: 'no-cache' })
  if (!response.ok) throw new Error(`${label}读取失败（HTTP ${response.status}）。`)
  return response.text()
}

async function startPython() {
  // Download app files and the runtime at the same time.
  const [python, modules, snapshot] = await Promise.all([
    import(`${runtimeBase}pyodide.mjs`).then(({ loadPyodide }) => loadPyodide({ indexURL: runtimeBase })),
    Promise.all(pythonModules.map(name => fetchText(new URL(`../stocklens/${name}${release}`, import.meta.url), 'Python 模块'))),
    fetchText(snapshotUrl, '历史快照')
  ])
  python.FS.mkdir('/home/pyodide/stocklens')
  for (const [index, name] of pythonModules.entries()) {
    python.FS.writeFile(`/home/pyodide/stocklens/${name}`, modules[index], { encoding: 'utf8' })
  }
  python.runPython(`
import sys
sys.path.insert(0, "/home/pyodide")
from stocklens.workbench import browser_invoke, browser_load
`)
  const load = python.globals.get('browser_load')
  load(snapshot)
  return { load, invoke: python.globals.get('browser_invoke') }
}

function getPython() {
  initialization ??= startPython().catch(error => {
    initialization = undefined
    throw error
  })
  return initialization
}

self.addEventListener('message', async ({ data: { id, method, payload } }) => {
  let python
  try {
    python = await getPython()
  } catch (error) {
    const detail = String(error?.message ?? '').split('\n', 1)[0]
    self.postMessage({ id, startupError: true, error: `Python 运行时加载失败，请重试。${detail ? ' ' + detail : ''}` })
    return
  }
  try {
    if (method === 'warmup') {
      self.postMessage({ id, data: true })
      return
    }
    const action = method === 'refresh' ? 'initialize' : method
    if (method === 'refresh' || method === 'checkMonitor') {
      const snapshot = await fetchText(snapshotUrl, '历史快照')
      python.load(snapshot)
    }
    const reply = JSON.parse(python.invoke(action, JSON.stringify(payload)))
    self.postMessage(reply.ok ? { id, data: reply.data } : { id, error: reply.error })
  } catch (error) {
    const detail = String(error?.message ?? '').split('\n', 1)[0]
    self.postMessage({ id, error: `Python 运行失败。请重试。${detail ? ' ' + detail : ''}` })
  }
})
